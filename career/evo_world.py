"""evo_world.py - EVO Roleplay 6.0 shared world module (agent WORLD, 2026-12-19/20, DESIGN.md section 3.1).

Pure stdlib (array, bisect, collections, heapq, json, math, os, re, threading, zlib: all already in the app exe or
built into python.dll), no Tk, no network. Used by the app (evo_drift / evo_rp_app), the rules (evo_rp), the career engine and the website.
Map data (c) OpenStreetMap contributors, ODbL. The world file holds no business names (kind + street/village only).

Coordinates: game metres, x = EAST, z = SOUTH (north-up drawing: screen_x = x, screen_y = z, no flip).

HEADING CONVENTION used everywhere in this module: the travel direction in radians = atan2(dz, dx) in game x/z
(0 = east, +pi/2 = south, +-pi = west, -pi/2 = north). From telemetry use heading_from_velocity(vx, vz) when the car
moves (> 5 km/h), else heading_from_game(physics_heading) (= physics @208 heading + pi/2, DESIGN.md section 1).

Public API (other agents code against these names):
  load_world(path) -> World                  World.from_dict(d)           make_test_world(roads, places, ...)
  to_latlon(x, z, cal=None)                  from_latlon(lat, lon, cal=None)
  cell_id(x, z, cell_m=50)                   counted_cells(world) -> set   cells_between(x0, z0, x1, z1)
  World.snap(x, z, heading=None, max_d=20) -> {road_index, seg, t, dist, limit, name, ref, cls, x, z, id, ow, rb}|None
  World.limit_at(x, z, heading=None) -> int | None
  World.route(from_xz, to_xz, heading=None) -> Route | None      World.route_km(from_xz, to_xz) (cached) -> float|None
  Route.points [[x, z]], .length_m, .eta_s, .steps [...], .start_gap_m/.end_gap_m, Route.progress(x, z, t=None),
  Route.to_dict()                            World.road_length(i)          World.roads_in_box(x0, z0, x1, z1)
  World.find(query, limit=20, near=None) -> [{type, id, name, kind, x, z, village, ...}]
  World.near(x, z, kind, radius, limit=None) -> [item copies + {type, dist}] sorted by distance
  OffRouteTimer(limit_m=40, hold_s=3).update(off_route_m, t) -> bool  (Route.progress(..., t=now) uses one)

Run `python evo_world.py eifel_world.json route X0 Z0 X1 Z1 | snap X Z | find TEXT` for a quick look.
"""
import bisect
import collections
import heapq
import json
import math
import os
import re
import threading
import zlib
from array import array

__all__ = ["load_world", "World", "Route", "OffRouteTimer", "make_test_world", "to_latlon", "from_latlon", "cell_id",
           "counted_cells", "cells_between", "heading_from_game", "heading_from_velocity", "road_label", "fold_text",
           "DEFAULT_CAL", "CLASS_KMH", "COUNTED_CLASSES", "OFFROAD_CLASSES", "TURN_KINDS"]

# calibration of the owner's probe 19/12 (same numbers as eifel_world.json "calibration"; the file wins when loaded)
DEFAULT_CAL = {"lat0": 50.35, "lon0": 6.95, "kx": 70953.15221802087, "ky": 111195.08023353292,
               "cx": 2928.354458598725, "cz": 5511.945541401272, "tx": 78.71614894558479, "ty": -1061.9464600317906}
GRID_M = 200.0                          # spatial index cell (road segments)
CELL_M = 50                             # % map driven cells
# routing speed per road class (km/h), capped by the road's limit. 1 motorway/trunk .. 8 service, 9 track, 10 raceway
CLASS_KMH = {1: 110, 2: 90, 3: 80, 4: 70, 5: 60, 6: 40, 7: 15, 8: 25, 9: 20, 10: 80}
DEFAULT_LIMIT = {1: 130, 2: 100, 3: 100, 4: 100, 5: 100, 6: 50, 7: 10, 8: 30, 9: 30, 10: None}  # build_world.py
COUNTED_CLASSES = frozenset((1, 2, 3, 4, 5, 6, 7))     # public roads (% map driven)
PUBLIC_CLASSES = frozenset((1, 2, 3, 4, 5, 6, 7, 8))   # drivable for routing (service included)
OFFROAD_CLASSES = frozenset((9, 10))                   # track, raceway: excluded unless start/destination is on them
OFFROAD_PENALTY = 3.0                   # cost factor for 9/10 when they are allowed (leave/reach them by the shortest bit)
OFFROAD_REACH_M = 5000.0                # ... and only this close to the start/destination that is on one
DIST_WEIGHT_S_PER_M = 0.01              # +10 s per km on top of the drive time: near-ties go to the shorter road (fuel)
FIRST_STEP_M = 15.0                     # no turn instruction this close to the start (start direction is unknown)
MAIN_RESNAP_M = 1500.0                  # an endpoint on an unconnected piece moves to the main network only this far
UTURN_PENALTY_S = 30.0                  # route(heading=...): starting against the travel direction costs this much
ON_OFFROAD_M = 25.0                     # a point counts as "on" a track/raceway within this distance ...
ON_OFFROAD_MARGIN = 10.0                # ... and when the nearest public road is this much farther away
SNAP_TIE_M = 10.0                       # heading breaks ties between roads within best distance + this
SNAP_HEADING_W = 15.0                   # metres of score per unit of misalignment (1 - cos)
ENDPOINT_RADII = (25.0, 100.0, 400.0, 1600.0, 6400.0)
TURN_LOOK_M = 20.0                      # direction sampled this far before/after a junction
REROUTE_M = 40.0
REROUTE_S = 3.0
TURN_KINDS = ("turn_left", "turn_right", "slight_left", "slight_right", "keep", "roundabout", "arrive")
_INF = float("inf")


# ----------------------------------------------------------------------------------------------- small helpers
def to_latlon(x, z, cal=None):
    """Game (x east, z south) -> (lat, lon). cal = a world's calibration dict (default: the probe fit)."""
    c = cal or DEFAULT_CAL
    lx, ly = x - c["cx"] + c["tx"], -(z - c["cz"]) + c["ty"]
    return (c["lat0"] + ly / c["ky"], c["lon0"] + lx / c["kx"])


def from_latlon(lat, lon, cal=None):
    """(lat, lon) -> game (x, z)."""
    c = cal or DEFAULT_CAL
    lx, ly = (lon - c["lon0"]) * c["kx"], (lat - c["lat0"]) * c["ky"]
    return (lx - c["tx"] + c["cx"], -(ly - c["ty"]) + c["cz"])


def cell_id(x, z, cell_m=CELL_M):
    """'%d:%d' % (floor(x/50), floor(z/50)) - the % map driven cell id (same as eifel_cells.json)."""
    return "%d:%d" % (math.floor(x / cell_m), math.floor(z / cell_m))


def cells_between(x0, z0, x1, z1, cell_m=CELL_M, step_m=10.0):
    """Cell ids touched by the straight line from (x0, z0) to (x1, z1), sampled every step_m (as build_world does).
    Use it when telemetry samples are farther apart than a cell. Returns a list without duplicates, in order."""
    n = max(1, int(math.hypot(x1 - x0, z1 - z0) / step_m))
    out, seen = [], set()
    for i in range(n + 1):
        c = cell_id(x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * i / n, cell_m)
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def heading_from_game(physics_heading):
    """Physics @208 heading (rad) -> travel direction atan2(dz, dx) (DESIGN.md 1: heading + pi/2), wrapped to +-pi."""
    return _wrap(physics_heading + math.pi / 2)


def heading_from_velocity(vx, vz):
    """Velocity (m/s, game x/z) -> travel direction atan2(dz, dx). Use when moving > 5 km/h."""
    return math.atan2(vz, vx)


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def road_label(road):
    """Display/voice name of a road dict: its name, else its ref ('B 257;B 410' -> 'B 257 / B 410'), else ''."""
    if not road:
        return ""
    n = road.get("name")
    if n:
        return n
    r = road.get("ref")
    return r.replace(";", " / ") if r else ""


_ACCENTS = {}
for _src, _dst in (("aàáâãäåāăą", "a"), ("cçćĉċč", "c"), ("dďđ", "d"), ("eèéêëēĕėęě", "e"), ("gĝğġģ", "g"),
                   ("hĥħ", "h"), ("iìíîïĩīĭįı", "i"), ("jĵ", "j"), ("kķ", "k"), ("lĺļľŀł", "l"), ("nñńņňŉ", "n"),
                   ("oòóôõöøōŏő", "o"), ("rŕŗř", "r"), ("sśŝşš", "s"), ("tţťŧ", "t"), ("uùúûüũūŭůűų", "u"),
                   ("wŵ", "w"), ("yýÿŷ", "y"), ("zźżž", "z")):
    for _ch in _src[1:]:
        _ACCENTS[ord(_ch)] = _dst
_ACCENTS.update({ord("ß"): "ss", ord("æ"): "ae", ord("œ"): "oe", ord("þ"): "th"})
_UMLAUT = {ord("ä"): "ae", ord("ö"): "oe", ord("ü"): "ue"}
_NONWORD = re.compile(r"[^a-z0-9]+")


def fold_text(s, umlaut_e=False):
    """Lower case, accents removed ('Nürburg' -> 'nurburg'; umlaut_e=True -> 'nuerburg'), punctuation -> spaces."""
    s = (s or "").lower()
    if umlaut_e:
        s = s.translate(_UMLAUT)
    s = s.translate(_ACCENTS)
    return _NONWORD.sub(" ", s).strip()


# search words that mean "fuel station" (the GPS box takes English, Dutch and German)
_FUEL_WORDS = "fuel station petrol gas tank tanken tankstelle benzine benzin pomp tankstation"


# ----------------------------------------------------------------------------------------------- loading
def load_world(path):
    """Load eifel_world.json (plain or gzip, e.g. the cached /evo/world.json download) -> World."""
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:2] == b"\x1f\x8b":
        raw = zlib.decompress(raw, 16 + zlib.MAX_WBITS)
    return World(json.loads(raw.decode("utf-8")), path=path)


def counted_cells(world, recompute=False):
    """Set of counted cell ids (public road cells 1-7 inside the playable estimate). Reads the eifel_cells.json that
    sits next to the loaded world file when there is one, else derives them from the roads like build_world.py.
    recompute=True always derives from the roads (not cached; for checks)."""
    if recompute:
        return world._compute_cells()
    if world._counted is None:
        cells = None
        if world.path:
            p = world.path
            cand = [p.replace("_world.json", "_cells.json")] if p.endswith("_world.json") else []
            cand.append(os.path.join(os.path.dirname(os.path.abspath(p)), "eifel_cells.json"))
            for c in cand:
                if c != p and os.path.isfile(c):
                    try:
                        with open(c, encoding="utf-8") as f:
                            cells = set(json.load(f))
                        break
                    except (OSError, ValueError):
                        cells = None
        if cells is None:
            cells = world._compute_cells()
        world._counted = frozenset(cells)
    return set(world._counted)


# ----------------------------------------------------------------------------------------------- the world
class World:
    """Roads + places + fuel + pois + cameras in game coordinates, with a 200 m grid index of road segments and a
    lazily built routing graph (OSM node ids). Read-only after construction; safe to share between threads."""

    def __init__(self, data, path=None):
        self.data = data
        self.path = path
        self.version = data.get("version")
        self.attribution = data.get("attribution") or "Map data (c) OpenStreetMap contributors, ODbL"
        cal = dict(DEFAULT_CAL)
        cal.update({k: v for k, v in (data.get("calibration") or {}).items() if k in DEFAULT_CAL})
        self.calibration = cal
        self.cell_m = data.get("cell_m") or CELL_M
        self.roads = data.get("roads") or []
        self.places = data.get("places") or []
        self.fuel = data.get("fuel") or []
        self.pois = data.get("pois") or []
        self.cameras = data.get("cameras") or []
        pe = data.get("playable_estimate") or {}
        gx, gz = pe.get("game_x"), pe.get("game_z")
        self.playable = (min(gx), min(gz), max(gx), max(gz)) if gx and gz else None
        self._counted = None
        self._graph = None
        self._search = None
        self._route_cache = collections.OrderedDict()
        self._lock = threading.Lock()
        self._game = None                    # learned game map: frozenset of driven cells, None = every road counts
        self._known = {}                     # (road, a, b) -> bool, for the cells in self._game
        self._fill_node_ids()
        self._build_index()
        if data.get("game_cells"):
            self.set_game_cells(data["game_cells"])

    # ------------------------------------------------------------ the real game map, learned from driving
    def set_game_cells(self, cells):
        """Tester 2 (the owner 20/12 "use the real game map"): the 50 m cells where cars have really driven in EVO. The OSM
        map has roads the game never built; a road piece with less than half its points within one cell of a driven
        cell is 'unknown': the GPS avoids it when it can, the course, stations and searches prefer known spots, the
        minimap draws it faint. Empty / None = no data: every road counts, as before. True when it changed."""
        new = frozenset(str(c) for c in (cells or ())) or None
        if new == self._game:
            return False
        self._game, self._known = new, {}
        self._route_cache.clear()
        return True

    @property
    def game_cells(self):
        return self._game or frozenset()

    def point_known(self, x, z, reach=1):
        """True when (x, z) is within `reach` cells of a driven cell (or there is no driven data at all)."""
        g = self._game
        if not g:
            return True
        cx, cz = math.floor(x / self.cell_m), math.floor(z / self.cell_m)
        rng = range(-reach, reach + 1)
        return any("%d:%d" % (cx + dx, cz + dz) in g for dx in rng for dz in rng)

    def piece_known(self, ri, a=0, b=None):
        """Is the road piece pts[a..b] (whole road when b is None) in the game? Half its sampled points near driven
        cells. Cached per cell set."""
        g = self._game
        if not g:
            return True
        key = (ri, a, b)
        hit = self._known.get(key)
        if hit is None:
            pts = self.roads[ri]["pts"]
            lo, hi = (a, b) if b is not None else (0, len(pts) - 1)
            lo, hi = min(lo, hi), max(lo, hi)
            seg = pts[lo:hi + 1] or pts[:1]
            step = max(1, len(seg) // 10)
            s = seg[::step]
            hit = sum(1 for p in s if self.point_known(p[0], p[1])) * 2 >= len(s)
            self._known[key] = hit
        return hit

    @classmethod
    def from_dict(cls, data, path=None):
        return cls(data, path=path)

    # -------------------------------------------------------------------- build
    def _fill_node_ids(self):
        """Roads without 'n' (hand-made test worlds) get node ids from their coordinates: equal points connect."""
        ids = {}
        for r in self.roads:
            if not r.get("n") or len(r["n"]) != len(r["pts"]):
                r["n"] = [ids.setdefault((round(p[0], 1), round(p[1], 1)), -1 - len(ids)) for p in r["pts"]]

    def _build_index(self):
        g = GRID_M
        sx, sz, sdx, sdz, sil = array("d"), array("d"), array("d"), array("d"), array("d")
        sri, ssi = array("i"), array("i")
        grid, cums = {}, []
        floor = math.floor
        bounds = [_INF, _INF, -_INF, -_INF]
        for ri, r in enumerate(self.roads):
            pts = r["pts"]
            cum = [0.0]
            acc = 0.0
            for si in range(len(pts) - 1):
                x0, z0 = pts[si][0], pts[si][1]
                x1, z1 = pts[si + 1][0], pts[si + 1][1]
                dx, dz = x1 - x0, z1 - z0
                l2 = dx * dx + dz * dz
                acc += math.sqrt(l2)
                cum.append(acc)
                k = len(sri)
                sx.append(x0)
                sz.append(z0)
                sdx.append(dx)
                sdz.append(dz)
                sil.append((1.0 / l2) if l2 > 0 else 0.0)
                sri.append(ri)
                ssi.append(si)
                ax0, ax1 = (x0, x1) if x0 <= x1 else (x1, x0)
                az0, az1 = (z0, z1) if z0 <= z1 else (z1, z0)
                for ix in range(int(floor(ax0 / g)), int(floor(ax1 / g)) + 1):
                    for iz in range(int(floor(az0 / g)), int(floor(az1 / g)) + 1):
                        lst = grid.get((ix, iz))
                        if lst is None:
                            grid[(ix, iz)] = [k]
                        else:
                            lst.append(k)
            for p in pts:
                if p[0] < bounds[0]:
                    bounds[0] = p[0]
                if p[0] > bounds[2]:
                    bounds[2] = p[0]
                if p[1] < bounds[1]:
                    bounds[1] = p[1]
                if p[1] > bounds[3]:
                    bounds[3] = p[1]
            cums.append(cum)
        for key, lst in grid.items():                  # int arrays: ~4x smaller than lists of int objects
            grid[key] = array("i", lst)
        self._segs = (sx, sz, sdx, sdz, sil, sri, ssi)
        self._grid, self._cum = grid, cums
        self.bounds = tuple(bounds) if self.roads else (0.0, 0.0, 0.0, 0.0)

    def _compute_cells(self):
        cells = set()
        pb = self.playable
        cm = self.cell_m
        for r in self.roads:
            if r["c"] not in COUNTED_CLASSES:
                continue
            pts = r["pts"]
            for (x0, z0), (x1, z1) in zip(pts[:-1], pts[1:]):
                n = max(1, int(math.hypot(x1 - x0, z1 - z0) / 10))
                for i in range(n + 1):
                    x, z = x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * i / n
                    if pb is None or (pb[0] <= x <= pb[2] and pb[1] <= z <= pb[3]):
                        cells.add("%d:%d" % (math.floor(x / cm), math.floor(z / cm)))
        return cells

    # -------------------------------------------------------------------- geometry helpers
    def to_latlon(self, x, z):
        return to_latlon(x, z, self.calibration)

    def from_latlon(self, lat, lon):
        return from_latlon(lat, lon, self.calibration)

    def in_playable(self, x, z):
        """Inside the playable ESTIMATE (bbox in game coordinates; True when the world has none)."""
        pb = self.playable
        return pb is None or (pb[0] <= x <= pb[2] and pb[1] <= z <= pb[3])

    def road_label(self, road_index):
        return road_label(self.roads[road_index])

    def road_length(self, road_index):
        """Length of a road (way) in metres."""
        return self._cum[road_index][-1]

    def roads_in_box(self, x0, z0, x1, z1, classes=None):
        """Sorted road indexes with a segment in the 200 m grid cells touching the box (minimap drawing; may include
        roads up to one grid cell outside the box). classes: optional set of road classes."""
        g = GRID_M
        floor = math.floor
        sri = self._segs[5]
        out = set()
        for ix in range(int(floor(min(x0, x1) / g)), int(floor(max(x0, x1) / g)) + 1):
            for iz in range(int(floor(min(z0, z1) / g)), int(floor(max(z0, z1) / g)) + 1):
                lst = self._grid.get((ix, iz))
                if lst:
                    out.update(sri[k] for k in lst)
        if classes is not None:
            out = {ri for ri in out if self.roads[ri]["c"] in classes}
        return sorted(out)

    def _pos_xy(self, ri, p):
        pts = self.roads[ri]["pts"]
        i = int(math.floor(p))
        if i >= len(pts) - 1:
            return [pts[-1][0], pts[-1][1]]
        if i < 0:
            return [pts[0][0], pts[0][1]]
        t = p - i
        a, b = pts[i], pts[i + 1]
        if t <= 0:
            return [a[0], a[1]]
        return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]

    def _pos_len(self, ri, p):
        cum = self._cum[ri]
        i = int(math.floor(p))
        if i >= len(cum) - 1:
            return cum[-1]
        if i < 0:
            return 0.0
        return cum[i] + (cum[i + 1] - cum[i]) * (p - i)

    def _slice(self, ri, a, b):
        """Polyline of road ri from position a to position b (position = point index + t), either direction."""
        pts = self.roads[ri]["pts"]
        out = [self._pos_xy(ri, a)]
        if b >= a:
            rng = range(int(math.floor(a)) + 1, int(math.ceil(b)))
        else:
            rng = range(int(math.ceil(a)) - 1, int(math.floor(b)), -1)
        for i in rng:
            out.append([pts[i][0], pts[i][1]])
        out.append(self._pos_xy(ri, b))
        ded = [out[0]]
        for p in out[1:]:
            if p[0] != ded[-1][0] or p[1] != ded[-1][1]:
                ded.append(p)
        return ded

    def _dir_along(self, ri, a, b, look=TURN_LOOK_M):
        """Unit-less direction vector from position a towards b along road ri, sampled `look` metres in."""
        la = self._pos_len(ri, a)
        lb = self._pos_len(ri, b)
        target = la + look if lb >= la else la - look
        if (lb >= la and target > lb) or (lb < la and target < lb):
            target = lb
        p0 = self._pos_xy(ri, a)
        p1 = self._pos_xy(ri, self._pos_at_len(ri, target))
        return (p1[0] - p0[0], p1[1] - p0[1])

    def _pos_at_len(self, ri, L):
        cum = self._cum[ri]
        if L <= 0:
            return 0.0
        if L >= cum[-1]:
            return float(len(cum) - 1)
        i = bisect.bisect_right(cum, L) - 1
        seg = cum[i + 1] - cum[i]
        return i + ((L - cum[i]) / seg if seg > 0 else 0.0)

    # -------------------------------------------------------------------- snapping
    def _candidates(self, x, z, max_d, classes=None, rfilter=None):
        g = GRID_M
        floor = math.floor
        ix0, ix1 = int(floor((x - max_d) / g)), int(floor((x + max_d) / g))
        iz0, iz1 = int(floor((z - max_d) / g)), int(floor((z + max_d) / g))
        grid, roads = self._grid, self.roads
        sx, sz, sdx, sdz, sil, sri, _ = self._segs
        md2 = max_d * max_d
        out = []
        seen = set() if (ix1 > ix0 or iz1 > iz0) else None
        for ix in range(ix0, ix1 + 1):
            for iz in range(iz0, iz1 + 1):
                lst = grid.get((ix, iz))
                if not lst:
                    continue
                for k in lst:
                    if seen is not None:
                        if k in seen:
                            continue
                        seen.add(k)
                    dx, dz = sdx[k], sdz[k]
                    rx, rz = x - sx[k], z - sz[k]
                    t = (rx * dx + rz * dz) * sil[k]
                    if t < 0.0:
                        t = 0.0
                    elif t > 1.0:
                        t = 1.0
                    ex, ez = rx - dx * t, rz - dz * t
                    d2 = ex * ex + ez * ez
                    if d2 <= md2 and (classes is None or roads[sri[k]]["c"] in classes) and (
                            rfilter is None or rfilter[sri[k]]):
                        out.append((d2, k, t))
        return out

    def snap(self, x, z, heading=None, max_d=20, classes=None, rfilter=None):
        """Nearest road point within max_d metres -> {road_index, seg, t, dist, limit, name, ref, cls, x, z, id, ow,
        rb, pos} or None. heading (rad, atan2(dz, dx)) only breaks ties between roads that are about equally near
        (within 10 m of the best): the best-aligned one wins; for oneway roads the travel direction counts too.
        classes: optional set of road classes to consider (default all). rfilter: optional sequence indexed by road
        index, roads with a falsy entry are skipped."""
        cands = self._candidates(x, z, max_d, classes, rfilter)
        if not cands:
            return None
        best = min(cands)
        if heading is not None and len(cands) > 1:
            limit = (math.sqrt(best[0]) + SNAP_TIE_M) ** 2
            hx, hz = math.cos(heading), math.sin(heading)
            _, _, sdx, sdz, sil, sri, _ = self._segs
            roads = self.roads
            score_best = None
            for c in cands:
                if c[0] > limit:
                    continue
                k = c[1]
                dx, dz, il2, ri = sdx[k], sdz[k], sil[k], sri[k]
                if il2:
                    al = (dx * hx + dz * hz) * math.sqrt(il2)
                    if not roads[ri].get("ow"):
                        al = abs(al)
                else:
                    al = 0.0
                sc = (math.sqrt(c[0]) + SNAP_HEADING_W * (1.0 - al), c[0], c[1])
                if score_best is None or sc < score_best[0]:
                    score_best = (sc, c)
            best = score_best[1]
        d2, k, t = best
        sx, sz, sdx, sdz, _, sri, ssi = self._segs
        x0, z0, dx, dz, ri, si = sx[k], sz[k], sdx[k], sdz[k], sri[k], ssi[k]
        r = self.roads[ri]
        return {"road_index": ri, "seg": si, "t": t, "dist": math.sqrt(d2), "limit": r.get("sp"),
                "name": r.get("name"), "ref": r.get("ref"), "cls": r["c"], "x": x0 + dx * t, "z": z0 + dz * t,
                "id": r.get("id"), "ow": r.get("ow", 0), "rb": r.get("rb", 0), "pos": si + t}

    def limit_at(self, x, z, heading=None, max_d=20):
        """Speed limit (km/h) of the snapped road, or None (no road within max_d or no limit, e.g. a raceway)."""
        s = self.snap(x, z, heading, max_d)
        return s["limit"] if s else None

    def _snap_expanding(self, x, z, classes=None, heading=None, rfilter=None):
        for rad in ENDPOINT_RADII:
            s = self.snap(x, z, heading, rad, classes, rfilter)
            if s:
                return s
        return None

    def _snap_endpoint(self, xz, heading=None):
        """Route start/end: nearest public drivable road; a track/raceway only when the point is clearly on it."""
        x, z = float(xz[0]), float(xz[1])
        pub = self._snap_expanding(x, z, PUBLIC_CLASSES, heading)
        anyr = self.snap(x, z, heading, ON_OFFROAD_M)
        if anyr and anyr["cls"] in OFFROAD_CLASSES and (pub is None or anyr["dist"] + ON_OFFROAD_MARGIN < pub["dist"]):
            return anyr
        if pub is None:
            return self._snap_expanding(x, z, None, heading)
        return pub

    # -------------------------------------------------------------------- routing graph
    def _ensure_graph(self):
        if self._graph is None:
            with self._lock:
                if self._graph is None:
                    self._graph = self._build_graph()
        return self._graph

    def build_graph(self):
        """Build the routing graph now (it is built on the first route() otherwise)."""
        self._ensure_graph()

    def _build_graph(self):
        roads = self.roads
        use = collections.Counter()
        for r in roads:
            ns = r["n"]
            use.update(ns)
            use[ns[0]] += 1
            use[ns[-1]] += 1
        adj, node_xy, cuts = {}, {}, []
        vmax = 1.0
        for ri, r in enumerate(roads):
            ns, pts, cum = r["n"], r["pts"], self._cum[ri]
            last = len(ns) - 1
            cut = [i for i, n in enumerate(ns) if i == 0 or i == last or use[n] > 1]
            if len(cut) == 1:                       # single-point road
                cut.append(cut[0])
            cuts.append(cut)
            v = _edge_speed(r)
            vmax = max(vmax, v)
            c, ow = r["c"], r.get("ow", 0)
            for a, b in zip(cut[:-1], cut[1:]):
                L = cum[b] - cum[a]
                cost = _edge_cost(L, v)
                na, nb = ns[a], ns[b]
                adj.setdefault(na, []).append((nb, cost, L, ri, a, b, c))
                if not ow:
                    adj.setdefault(nb, []).append((na, cost, L, ri, b, a, c))
            for i in cut:
                if ns[i] not in node_xy:
                    node_xy[ns[i]] = (pts[i][0], pts[i][1])
        # undirected connected components: a route that fails is retried from/to the main network
        und = collections.defaultdict(list)
        for u, es in adj.items():
            for e in es:
                und[u].append(e[0])
                und[e[0]].append(u)
        comp, sizes = {}, []
        for start in node_xy:
            if start in comp:
                continue
            cid = len(sizes)
            comp[start] = cid
            stack, n = [start], 0
            while stack:
                u = stack.pop()
                n += 1
                for v in und.get(u, ()):
                    if v not in comp:
                        comp[v] = cid
                        stack.append(v)
            sizes.append(n)
        main = max(range(len(sizes)), key=sizes.__getitem__) if sizes else 0
        road_main = bytearray(1 if comp.get(r["n"][0]) == main else 0 for r in roads)
        return {"adj": adj, "xy": node_xy, "cuts": cuts, "vmax": vmax, "road_main": road_main,
                "components": len(sizes)}

    def _piece(self, ri, pos):
        cut = self._graph["cuts"][ri]
        j = bisect.bisect_right(cut, pos)
        if j <= 0:
            j = 1
        if j >= len(cut):
            j = len(cut) - 1
        return cut[j - 1], cut[j]

    # -- map editor --
    # 2026-12-22: evo_mapedit.EditedWorld answers these two with the owner's closed roads and speed limits.
    def _closed_s(self, ri, p, q):
        """Extra A* seconds for driving road ri from position p to q (closed roads); never below 0."""
        return 0.0

    def _drive_s(self, ri, p, q):
        """Drive time in seconds on road ri from position p to q."""
        return abs(self._pos_len(ri, q) - self._pos_len(ri, p)) / _edge_speed(self.roads[ri])
    # -- map editor --

    # -------------------------------------------------------------------- routing
    def route(self, from_xz, to_xz, heading=None, mode="fast"):
        """A* over the road graph (OSM node ids), cost = length / class speed (capped by the limit), oneway
        respected. Start/end snap to the nearest public drivable road (classes 1-8); tracks (9) and raceways (10)
        are only used when the start or the destination is on one (penalised so the route leaves/reaches them by
        the shortest bit). heading (rad, travel direction) helps the start snap pick the right carriageway and adds
        UTURN_PENALTY_S to starting backwards on a two-way road (a moving driver is not sent back on a near-tie).
        mode: "fast" | "short" (the fewest metres) | "small" (keeps off the big roads, classes 1-3).
        -> Route or None."""
        g = self._ensure_graph()
        src = self._snap_endpoint(from_xz, heading)
        tgt = self._snap_endpoint(to_xz)
        if not src or not tgt:
            return None
        res, off = self._astar_both(g, src, tgt, heading, mode)
        if res is None:                             # an endpoint sits on a road piece that connects to nothing:
            rm = g["road_main"]                     # use the nearest road of the main network instead
            src2 = src if rm[src["road_index"]] else self._snap_main(from_xz, heading)
            tgt2 = tgt if rm[tgt["road_index"]] else self._snap_main(to_xz, None)
            if src2 and tgt2 and (src2 is not src or tgt2 is not tgt):
                src, tgt = src2, tgt2
                res, off = self._astar_both(g, src, tgt, heading, mode)
        if res is None:
            return None
        edges, joints = res
        rt = Route(self, edges, joints, (float(from_xz[0]), float(from_xz[1])), (float(to_xz[0]), float(to_xz[1])),
                   src, tgt, off)
        return rt

    def _astar_both(self, g, src, tgt, heading, mode="fast"):
        """Public roads (+ tracks near an endpoint that is on one); else tracks anywhere. -> (res, offroad)"""
        centres = [(s["x"], s["z"]) for s in (src, tgt) if s["cls"] in OFFROAD_CLASSES]
        res = self._astar(g, src, tgt, centres or None, heading, mode)
        if res is not None:
            return res, bool(centres)
        res = self._astar(g, src, tgt, "all", heading, mode)      # public roads don't connect (island at the map edge)
        return res, res is not None

    def _snap_main(self, xz, heading=None):
        """Nearest road of the main (largest) network: public first, any class if no public road is near."""
        rm = self._graph["road_main"]
        x, z = float(xz[0]), float(xz[1])
        s = (self._snap_expanding(x, z, PUBLIC_CLASSES, heading, rm)
             or self._snap_expanding(x, z, None, heading, rm))
        return s if s and s["dist"] <= MAIN_RESNAP_M else None

    def route_km(self, from_xz, to_xz):
        """Route length in km (cached per 1 m rounded endpoints, up to 2048 pairs) or None. For job pricing."""
        key = (round(from_xz[0]), round(from_xz[1]), round(to_xz[0]), round(to_xz[1]))
        with self._lock:
            if key in self._route_cache:
                self._route_cache.move_to_end(key)
                return self._route_cache[key]
        rt = self.route(from_xz, to_xz)
        km = round(rt.length_m / 1000.0, 3) if rt else None
        with self._lock:
            self._route_cache[key] = km
            while len(self._route_cache) > 2048:
                self._route_cache.popitem(last=False)
        return km

    def _astar(self, g, src, tgt, allow_off, heading=None, mode="fast"):
        """allow_off: None (no tracks/raceways), 'all', or a list of (x, z) centres: 9/10 edges allowed within
        OFFROAD_REACH_M of one of them. Returns (edges [(road, pos_a, pos_b)], joint node ids) or None."""
        adj, xy, vmax = g["adj"], g["xy"], g["vmax"]
        hk = 1.0 / vmax + DIST_WEIGHT_S_PER_M        # admissible: every metre costs at least this
        reach2 = OFFROAD_REACH_M * OFFROAD_REACH_M
        game = self._game                            # learned game map: unknown pieces cost GAME_UNKNOWN_COST (>= 1: still admissible)
        centres = allow_off if isinstance(allow_off, list) else None
        off_ok_cache = {}

        def off_ok(node):
            if allow_off is None:
                return False
            if centres is None:
                return True
            r = off_ok_cache.get(node)
            if r is None:
                x, z = xy[node]
                r = any((x - cx) ** 2 + (z - cz) ** 2 <= reach2 for cx, cz in centres)
                off_ok_cache[node] = r
            return r
        roads = self.roads
        tx, tz = tgt["x"], tgt["z"]
        si, ti = src["road_index"], tgt["road_index"]
        spos, tpos = src["pos"], tgt["pos"]
        sa, sb = self._piece(si, spos)
        ta, tb = self._piece(ti, tpos)
        s_road, t_road = roads[si], roads[ti]
        sv, tv = _edge_speed(s_road), _edge_speed(t_road)
        s_len, t_len = self._pos_len(si, spos), self._pos_len(ti, tpos)
        pen_s = OFFROAD_PENALTY if s_road["c"] in OFFROAD_CLASSES else 1.0
        pen_t = OFFROAD_PENALTY if t_road["c"] in OFFROAD_CLASSES else 1.0
        if game is not None:                          # the start / end pieces (and the same-road shortcut) too
            pen_s *= 1.0 if self.piece_known(si, sa, sb) else GAME_UNKNOWN_COST
            pen_t *= 1.0 if self.piece_known(ti, ta, tb) else GAME_UNKNOWN_COST
        pen_fwd = pen_back = 0.0                      # U-turn penalty when the start direction opposes the heading
        if heading is not None and not s_road.get("ow"):
            spts = s_road["pts"]
            k = max(0, min(int(spos), len(spts) - 2))
            dot = ((spts[k + 1][0] - spts[k][0]) * math.cos(heading) + (spts[k + 1][1] - spts[k][1]) * math.sin(heading))
            if dot > 0:
                pen_back = UTURN_PENALTY_S
            elif dot < 0:
                pen_fwd = UTURN_PENALTY_S
        START = ("S",)
        best_g, parent = {}, {}
        heap = []
        cnt = 0
        T_best, T_par = _INF, None

        def push_start(node, cost, edge):
            nonlocal cnt
            if cost < best_g.get(node, _INF):
                best_g[node] = cost
                parent[node] = (START, edge)
                x, z = xy[node]
                cnt += 1
                heapq.heappush(heap, (cost + math.hypot(x - tx, z - tz) * hk, cnt, cost, node))

        sns = s_road["n"]
        shut = self._closed_s                         # map editor: closed roads
        push_start(sns[sb], _edge_cost(self._pos_len(si, sb) - s_len, sv) * pen_s + pen_fwd + shut(si, spos, float(sb)),
                   (si, spos, float(sb)))
        if not s_road.get("ow"):
            push_start(sns[sa], _edge_cost(s_len - self._pos_len(si, sa), sv) * pen_s + pen_back + shut(si, spos, float(sa)),
                       (si, spos, float(sa)))
        tns = t_road["n"]
        tlinks = {}
        tlinks.setdefault(tns[ta], []).append((_edge_cost(t_len - self._pos_len(ti, ta), tv) * pen_t + shut(ti, float(ta), tpos),
                                               (ti, float(ta), tpos)))
        if not t_road.get("ow"):
            tlinks.setdefault(tns[tb], []).append((_edge_cost(self._pos_len(ti, tb) - t_len, tv) * pen_t + shut(ti, float(tb), tpos),
                                                   (ti, float(tb), tpos)))
        if si == ti and (sa, sb) == (ta, tb) and (tpos >= spos or not s_road.get("ow")):
            T_best = (_edge_cost(abs(t_len - s_len), sv) * pen_s + (pen_fwd if tpos >= spos else pen_back)
                      + shut(si, spos, tpos))
            T_par = (START, (si, spos, tpos))
        off = OFFROAD_CLASSES
        heappop, heappush, hypot = heapq.heappop, heapq.heappush, math.hypot
        while heap:
            f, _, gc, u = heappop(heap)
            if f >= T_best:
                break
            if gc > best_g[u]:
                continue
            tl = tlinks.get(u)
            if tl:
                for cost, edge in tl:
                    if gc + cost < T_best:
                        T_best, T_par = gc + cost, (u, edge)
            for v, cost, L, ri, a, b, c in adj.get(u, ()):
                if mode == "short":                   # (a closed road's extra seconds stay on top)
                    cost = L * hk + max(0.0, cost - _edge_cost(L, _edge_speed(roads[ri])))
                elif mode == "small" and c <= 3:
                    cost *= BIG_ROAD_COST
                if c in off:
                    if not off_ok(u):
                        continue
                    cost *= OFFROAD_PENALTY
                if game is not None and not self.piece_known(ri, a, b):
                    cost *= GAME_UNKNOWN_COST if mode == "fast" else MODE_UNKNOWN_COST
                ng = gc + cost
                if ng < best_g.get(v, _INF):
                    best_g[v] = ng
                    parent[v] = (u, (ri, float(a), float(b)))
                    x, z = xy[v]
                    cnt += 1
                    heappush(heap, (ng + hypot(x - tx, z - tz) * hk, cnt, ng, v))
        if T_par is None:
            return None
        edges, joints = [T_par[1]], []
        u = T_par[0]
        while u != START:
            joints.append(u)
            pu, edge = parent[u]
            edges.append(edge)
            u = pu
        edges.reverse()
        joints.reverse()
        return edges, joints

    # -------------------------------------------------------------------- search / near
    def _build_search(self):
        idx = []
        prio = {"town": 0, "village": 1, "suburb": 1, "hamlet": 2}
        for i, p in enumerate(self.places):
            idx.append(("place", p, "L%d" % i, p.get("name", ""), p.get("kind", ""), prio.get(p.get("kind"), 2)))
        for f in self.fuel:
            idx.append(("fuel", f, f.get("id"), f.get("name", ""), _FUEL_WORDS + " " + (f.get("village") or ""), 1))
        for p in self.pois:
            idx.append(("poi", p, p.get("id"), p.get("label", ""), (p.get("kind") or "") + " " + (p.get("village") or ""),
                        3))
        out = []
        for typ, item, iid, name, extra, pr in idx:
            nf = fold_text(name)
            ne = fold_text(name, True)
            hay_name = nf + (" " + ne if ne != nf else "")
            ef = fold_text(extra)
            ee = fold_text(extra, True)
            hay_extra = ef + (" " + ee if ee != ef else "")
            out.append((typ, item, iid, name, (nf, ne), " " + hay_name + " ", " " + hay_extra + " ", pr))
        return out

    def find(self, query, limit=20, near=None):
        """GPS search over places, fuel stations and pois. Accent-insensitive ('nurburg'/'nuerburg' find Nürburg),
        every query word must match (name, kind or village). Ranked: exact name > name starts with > word prefix >
        substring > kind/village match; then towns/villages before fuel before pois; then distance to `near`
        (x, z) when given. -> [{type place|fuel|poi, id, name, kind, x, z, village, rank}]"""
        if self._search is None:
            self._search = self._build_search()
        qf = fold_text(query)
        words = qf.split()
        if not words:
            return []
        hits = []
        for typ, item, iid, name, nf, hay_name, hay_extra, pr in self._search:
            rank = 0
            ok = True
            for w in words:
                if (" " + w) in hay_name:
                    r = 2
                elif w in hay_name:
                    r = 3
                elif (" " + w) in hay_extra:
                    r = 4
                elif len(w) >= 3 and w in hay_extra:
                    r = 5
                else:
                    ok = False
                    break
                rank = max(rank, r)
            if not ok:
                continue
            if qf in nf:                               # nf = (folded name, folded name with ae/oe/ue)
                rank = 0
            elif nf[0].startswith(qf) or nf[1].startswith(qf):
                rank = min(rank, 1)
            d = math.hypot(item["x"] - near[0], item["z"] - near[1]) if near else 0.0
            hits.append(((rank, pr, d, len(name), name), typ, iid, name, item))
        hits.sort(key=lambda h: h[0])
        out = []
        for key, typ, iid, name, item in hits[:limit]:
            hit = {"type": typ, "id": iid, "name": name, "kind": item.get("kind") or ("fuel" if typ == "fuel" else ""),
                   "x": item["x"], "z": item["z"], "village": item.get("village") or (name if typ == "place" else ""),
                   "rank": key[0]}
            if near:
                hit["dist"] = round(key[2], 1)
            out.append(hit)
        return out

    def near(self, x, z, kind, radius, limit=None):
        """Items within radius metres of (x, z), nearest first, as copies with 'type' and 'dist' added.
        kind: 'fuel' | 'camera(s)' | 'poi(s)' | 'place(s)' | a poi kind such as 'bakery' or 'hotel'."""
        k = (kind or "").lower()
        if k in ("fuel", "fuels", "fuel_station", "station"):
            src, typ, filt = self.fuel, "fuel", None
        elif k in ("camera", "cameras", "cam"):
            src, typ, filt = self.cameras, "camera", None
        elif k in ("poi", "pois"):
            src, typ, filt = self.pois, "poi", None
        elif k in ("place", "places"):
            src, typ, filt = self.places, "place", None
        else:
            src, typ, filt = self.pois, "poi", k
        r2 = radius * radius
        out = []
        for it in src:
            if filt is not None and (it.get("kind") or "").lower() != filt:
                continue
            dx, dz = it["x"] - x, it["z"] - z
            d2 = dx * dx + dz * dz
            if d2 <= r2:
                c = dict(it)
                c["type"] = typ
                c["dist"] = math.sqrt(d2)
                out.append(c)
        out.sort(key=lambda c: c["dist"])
        return out[:limit] if limit else out


MODE_UNKNOWN_COST = 12.0     # ... and "short" / "small" keep off roads nobody has driven: they may not be in the game
BIG_ROAD_COST = 2.5          # GPS "small roads": a metre on a big road (classes 1-3) counts this much more
GAME_UNKNOWN_COST = 3.0      # tester 2: a road piece nobody has driven in EVO yet costs 3x in the GPS


def _edge_speed(road):
    """Routing speed in m/s: class speed capped by the road's limit (min 5 km/h)."""
    kmh = CLASS_KMH.get(road.get("c"), 40)
    sp = road.get("sp")
    if sp:
        kmh = min(kmh, sp)
    return max(kmh, 5) / 3.6


def _edge_cost(length_m, speed_ms):
    """A* cost in seconds: drive time + a small distance term (DIST_WEIGHT_S_PER_M). ETA uses the drive time only."""
    return length_m / speed_ms + length_m * DIST_WEIGHT_S_PER_M


# ----------------------------------------------------------------------------------------------- route
class OffRouteTimer:
    """True once off_route_m stayed above limit_m for hold_s seconds (then keeps True until back on the route)."""

    def __init__(self, limit_m=REROUTE_M, hold_s=REROUTE_S):
        self.limit_m, self.hold_s = limit_m, hold_s
        self.since = None

    def update(self, off_route_m, t):
        if off_route_m is None or off_route_m <= self.limit_m:
            self.since = None
            return False
        if self.since is None:
            self.since = t
        return t - self.since >= self.hold_s

    def reset(self):
        self.since = None


class Route:
    """A computed route. points [[x, z]], length_m, eta_s, steps (see _build_steps), seg_road (road index per
    polyline segment), cum (distance at each point), offroad (tracks/raceways were allowed), start_snap / end_snap
    (snap dicts), start_gap_m / end_gap_m (asked point -> first/last route point: a job drop with end_gap_m > 25 cannot
    be reached by car; use points[-1] as the stop point).
    steps: [{at_index, dist_from_start, kind, road_name, ref, x, z} + exit (roundabout, 1 = first exit) | side
    ('left'/'right', keep) | angle (deg, + = right)], kind in TURN_KINDS, always ending with 'arrive'."""

    def __init__(self, world, edges, joints, from_xz, to_xz, src, tgt, offroad=False):
        self.world = world
        self.from_xz, self.to_xz = from_xz, to_xz
        self.start_snap, self.end_snap = src, tgt
        self.offroad = offroad
        pts, seg_road, joint_idx = [], [], []
        eta = 0.0
        for k, (ri, a, b) in enumerate(edges):
            sl = world._slice(ri, a, b)
            if pts:
                if sl and sl[0][0] == pts[-1][0] and sl[0][1] == pts[-1][1]:
                    sl = sl[1:]
            for p in sl:
                if pts:
                    seg_road.append(ri)
                pts.append(p)
            eta += world._drive_s(ri, a, b)
            if k < len(edges) - 1:
                joint_idx.append(len(pts) - 1)
        if not pts:
            pts = [[src["x"], src["z"]]]
        if len(pts) == 1:                            # start == end: a zero-length route keeps 2 points
            pts.append([pts[0][0], pts[0][1]])
            seg_road.append(edges[0][0] if edges else src["road_index"])
        cum = [0.0]
        for (x0, z0), (x1, z1) in zip(pts[:-1], pts[1:]):
            cum.append(cum[-1] + math.hypot(x1 - x0, z1 - z0))
        self.points = pts
        self.seg_road = seg_road
        self.cum = cum
        self.length_m = cum[-1]
        self.eta_s = eta
        self.edges = edges
        self._joints = list(zip(joint_idx, joints))
        self.steps = self._build_steps()
        self.start_gap_m = math.hypot(from_xz[0] - pts[0][0], from_xz[1] - pts[0][1])  # asked point -> route
        self.end_gap_m = math.hypot(to_xz[0] - pts[-1][0], to_xz[1] - pts[-1][1])
        self._hint = None
        self._timer = OffRouteTimer()

    # -------------------------------------------------------------------- steps
    def _point_back(self, idx, look=TURN_LOOK_M):
        pts, cum = self.points, self.cum
        j = idx
        while j > 0 and cum[idx] - cum[j] < look:
            j -= 1
        return pts[j]

    def _point_fwd(self, idx, look=TURN_LOOK_M):
        pts, cum = self.points, self.cum
        j = idx
        while j < len(pts) - 1 and cum[j] - cum[idx] < look:
            j += 1
        return pts[j]

    def _build_steps(self):
        w = self.world
        roads = w.roads
        adj = w._graph["adj"] if w._graph else {}
        edges, joints = self.edges, self._joints
        steps = []
        E = len(edges)

        def outs(node, ein):
            """Usable out-edges at a node except the U-turn back along the incoming edge."""
            res = []
            for e in adj.get(node, ()):
                ri, a, b = e[3], e[4], e[5]
                if e[6] in OFFROAD_CLASSES and not self.offroad:
                    continue
                if ri == ein[0] and a == int(round(ein[2])) and (b - a) * (ein[2] - ein[1]) < 0:
                    continue
                res.append(e)
            return res

        def is_mine(e, eout):
            return e[3] == eout[0] and e[4] == int(round(eout[1])) and (e[5] - e[4]) * (eout[2] - eout[1]) > 0

        k = 0
        while k < E - 1:
            idx, node = joints[k]
            ein, eout = edges[k], edges[k + 1]
            rin, rout = roads[ein[0]], roads[eout[0]]
            if rin.get("rb"):                          # route starts inside a roundabout: no entry instruction
                k += 1
                continue
            if rout.get("rb"):
                n, m, exit_ri = 0, k + 1, None
                while m < E - 1 and roads[edges[m][0]].get("rb"):
                    nidx, nnode = joints[m]
                    nxt = edges[m + 1]
                    if roads[nxt[0]].get("rb"):
                        n += sum(1 for e in outs(nnode, edges[m]) if not roads[e[3]].get("rb")
                                 and e[6] in PUBLIC_CLASSES)
                    else:
                        n += 1
                        exit_ri = nxt[0]
                        break
                    m += 1
                if exit_ri is not None:
                    steps.append(self._step(idx, "roundabout", exit_ri, exit=n))
                    k = m + 1
                    continue
                k = E                                  # destination inside the roundabout: only 'arrive'
                break
            if self.cum[idx] < FIRST_STEP_M:
                k += 1
                continue
            alts = [e for e in outs(node, ein) if not is_mine(e, eout)
                    and (e[6] != 8 or rout["c"] == 8 or rin["c"] == 8)]
            if not alts:
                k += 1
                continue
            p_in, p_j, p_out = self._point_back(idx), self.points[idx], self._point_fwd(idx)
            vin = (p_j[0] - p_in[0], p_j[1] - p_in[1])
            vout = (p_out[0] - p_j[0], p_out[1] - p_j[1])
            if (vin[0] == 0 and vin[1] == 0) or (vout[0] == 0 and vout[1] == 0):
                k += 1
                continue
            a_out = _turn_deg(vin, vout)
            a_alts = []
            for e in alts:
                d = w._dir_along(e[3], float(e[4]), float(e[5]))
                if d[0] or d[1]:
                    a_alts.append(_turn_deg(vin, d))
            if not a_alts:
                k += 1
                continue
            ab = abs(a_out)
            same = (ein[0] == eout[0] or (road_label(rin) and road_label(rin) == road_label(rout))
                    or (rin.get("ref") and rin.get("ref") == rout.get("ref")))
            straightest = all(abs(a) >= ab for a in a_alts)
            if ab < 25:
                fork = [a for a in a_alts if abs(a) < 45]
                if fork and not (same and all(abs(a) >= ab for a in fork)):   # staying on the straightest same road
                    other = min(fork, key=abs)
                    steps.append(self._step(idx, "keep", eout[0], side="left" if other > a_out else "right",
                                            angle=a_out))
            elif ab < 55:
                near_alt = any(abs(a - a_out) < 40 for a in a_alts)
                if not (straightest and same and not near_alt):
                    steps.append(self._step(idx, "slight_right" if a_out > 0 else "slight_left", eout[0], angle=a_out))
            else:
                steps.append(self._step(idx, "turn_right" if a_out > 0 else "turn_left", eout[0], angle=a_out))
            k += 1
        last_ri = edges[-1][0] if edges else self.end_snap["road_index"]
        steps.append(self._step(len(self.points) - 1, "arrive", last_ri))
        return steps

    def _step(self, idx, kind, ri, **extra):
        road = self.world.roads[ri]
        s = {"at_index": idx, "dist_from_start": round(self.cum[idx], 1), "kind": kind, "road_name": road_label(road),
             "ref": road.get("ref") or "", "x": round(self.points[idx][0], 1), "z": round(self.points[idx][1], 1)}
        for key, v in extra.items():
            s[key] = round(v) if key == "angle" else v
        return s

    # -------------------------------------------------------------------- progress
    def _project_range(self, x, z, i0, i1):
        pts = self.points
        best = None
        for i in range(max(0, i0), min(len(pts) - 1, i1)):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            dx, dz = x1 - x0, z1 - z0
            l2 = dx * dx + dz * dz
            t = ((x - x0) * dx + (z - z0) * dz) / l2 if l2 > 0 else 0.0
            t = 0.0 if t < 0 else (1.0 if t > 1 else t)
            ex, ez = x - (x0 + dx * t), z - (z0 + dz * t)
            d2 = ex * ex + ez * ez
            if best is None or d2 < best[0]:
                best = (d2, i, t)
        return best

    def project(self, x, z):
        """(segment index, t, distance) of the nearest route point, searching near the last position first."""
        n = len(self.points) - 1
        best = None
        if self._hint is not None:
            best = self._project_range(x, z, self._hint - 3, self._hint + 80)
        if best is None or best[0] > 30.0 ** 2:
            full = self._project_range(x, z, 0, n)
            if best is None or (full and math.sqrt(full[0]) < math.sqrt(best[0]) - 5.0):
                best = full
        if best is None:
            return 0, 0.0, math.hypot(x - self.points[0][0], z - self.points[0][1])
        self._hint = best[1]
        return best[1], best[2], math.sqrt(best[0])

    def progress(self, x, z, t=None):
        """Where (x, z) is on the route -> {dist_done, dist_left, next_step, dist_to_next, off_route_m, seg,
        road_name} (+ 'reroute': True once off_route_m > 40 m for 3 s, when the clock t in seconds is given)."""
        i, tt, off = self.project(x, z)
        cum = self.cum
        done = cum[i] + (cum[i + 1] - cum[i]) * tt if i + 1 < len(cum) else cum[-1]
        nxt = None
        for s in self.steps:
            if s["dist_from_start"] > done or s["kind"] == "arrive":
                nxt = s
                break
        ri = self.seg_road[i] if i < len(self.seg_road) else (self.seg_road[-1] if self.seg_road else None)
        res = {"dist_done": done, "dist_left": max(0.0, self.length_m - done), "next_step": nxt,
               "dist_to_next": max(0.0, nxt["dist_from_start"] - done) if nxt else 0.0, "off_route_m": off,
               "seg": i, "road_name": road_label(self.world.roads[ri]) if ri is not None else ""}
        if t is not None:
            res["reroute"] = self._timer.update(off, t)
        return res

    def to_dict(self, decimals=1):
        """JSON-ready {points, length_m, eta_s, steps}."""
        return {"points": [[round(p[0], decimals), round(p[1], decimals)] for p in self.points],
                "length_m": round(self.length_m, 1), "eta_s": round(self.eta_s, 1), "steps": [dict(s) for s in self.steps]}


def _turn_deg(vin, vout):
    """Signed turn angle in degrees from vin to vout; positive = RIGHT (x east, z south: cross > 0 is clockwise)."""
    cross = vin[0] * vout[1] - vin[1] * vout[0]
    dot = vin[0] * vout[0] + vin[1] * vout[1]
    return math.degrees(math.atan2(cross, dot))


# ----------------------------------------------------------------------------------------------- tests helper
def make_test_world(roads, places=None, fuel=None, pois=None, cameras=None, playable=None, calibration=None,
                    game_cells=None):
    """Small in-memory World for unit tests (no 5 MB file).
    roads: list of dicts {pts: [[x, z], ...], c=4, sp=<class default>, ow=0, name?, ref?, rb?, id?, n?} or plain point
      lists. Roads connect where they share an identical point (node ids come from the coordinates unless 'n' given).
    places: dicts {name, kind, x, z} or tuples (name, x, z[, kind]).  fuel: dicts or (x, z[, village]).
    pois: dicts or (kind, x, z[, village]).  cameras: dicts or (x, z, limit, (dx, dz)[, village]).
    playable: (x0, z0, x1, z1) bbox for counted cells (default: all roads).
    game_cells: 2026-12-20 (6.1) cell ids ("ix:iz") baked into the data, like the game_cells of a real world file
      (World.set_game_cells then starts with them; evo_rp reads only these baked cells)."""
    rs = []
    for i, r in enumerate(roads):
        if not isinstance(r, dict):
            r = {"pts": r}
        c = r.get("c", 4)
        d = {"id": r.get("id", 1000 + i), "c": c, "sp": r.get("sp", DEFAULT_LIMIT.get(c)), "sps": r.get("sps", "o"),
             "ow": 1 if r.get("ow") else 0, "pts": [[float(p[0]), float(p[1])] for p in r["pts"]]}
        if r.get("n"):
            d["n"] = list(r["n"])
        for key in ("name", "ref", "rb"):
            if r.get(key):
                d[key] = r[key]
        if d.get("rb"):
            d["ow"] = 1
        rs.append(d)

    def _places():
        out = []
        for p in places or ():
            if isinstance(p, dict):
                out.append(dict(p))
            else:
                out.append({"name": p[0], "kind": p[3] if len(p) > 3 else "village", "x": float(p[1]), "z": float(p[2])})
        return out

    pl = _places()

    def _vill(x, z):
        return min(pl, key=lambda p: (p["x"] - x) ** 2 + (p["z"] - z) ** 2)["name"] if pl else "Testdorf"

    fu = []
    for i, f in enumerate(fuel or ()):
        if isinstance(f, dict):
            fu.append(dict(f))
        else:
            v = f[2] if len(f) > 2 else _vill(f[0], f[1])
            fu.append({"id": "F%d" % (i + 1), "name": "Fuel station %s" % v, "x": float(f[0]), "z": float(f[1]),
                       "village": v})
    po = []
    for i, p in enumerate(pois or ()):
        if isinstance(p, dict):
            po.append(dict(p))
        else:
            v = p[3] if len(p) > 3 else _vill(p[1], p[2])
            po.append({"id": "P%d" % (i + 1), "kind": p[0], "x": float(p[1]), "z": float(p[2]), "village": v,
                       "label": "%s in %s" % (p[0].capitalize(), v)})
    ca = []
    for i, c in enumerate(cameras or ()):
        if isinstance(c, dict):
            ca.append(dict(c))
        else:
            v = c[4] if len(c) > 4 else _vill(c[0], c[1])
            ca.append({"id": "C%d" % i, "x": float(c[0]), "z": float(c[1]), "limit": c[2], "dir": list(c[3]),
                       "village": v, "road": ""})
    data = {"version": 1, "attribution": "Map data (c) OpenStreetMap contributors, ODbL", "cell_m": CELL_M,
            "roads": rs, "places": pl, "fuel": fu, "pois": po, "cameras": ca}
    if calibration:
        data["calibration"] = dict(calibration)
    if playable:
        data["playable_estimate"] = {"game_x": [playable[0], playable[2]], "game_z": [playable[1], playable[3]]}
    if game_cells:
        data["game_cells"] = sorted(str(c) for c in game_cells)
    return World(data)


# ----------------------------------------------------------------------------------------------- CLI
def _main(argv):
    import sys
    import time
    if len(argv) < 2:
        print(__doc__)
        return 2
    t0 = time.perf_counter()
    w = load_world(argv[1])
    print("loaded %d roads in %.2f s" % (len(w.roads), time.perf_counter() - t0))
    cmd = argv[2] if len(argv) > 2 else ""
    out = sys.stdout
    if cmd == "snap":
        print(json.dumps(w.snap(float(argv[3]), float(argv[4]), max_d=200), ensure_ascii=False), file=out)
    elif cmd == "route":
        t0 = time.perf_counter()
        r = w.route((float(argv[3]), float(argv[4])), (float(argv[5]), float(argv[6])))
        if not r:
            print("no route")
            return 1
        print("%.0f m, eta %.0f s, %d points, %d steps (%.3f s)" % (r.length_m, r.eta_s, len(r.points), len(r.steps),
                                                                   time.perf_counter() - t0))
        for s in r.steps:
            print("  %7.0f m  %-12s %s %s" % (s["dist_from_start"], s["kind"], s.get("exit", ""), s["road_name"]))
    elif cmd == "find":
        for h in w.find(" ".join(argv[3:])):
            print(json.dumps(h, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(_main(sys.argv))
