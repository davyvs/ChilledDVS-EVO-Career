"""evo_mapedit.py (2026-12-22): the owner's map edits on top of eifel_world.json, for the editor page, the career, the
website and the app. Pure stdlib, no Tk, no network.

What can be edited: speed limits and closed roads per road section, speed cameras (place, limit, direction, hours, off,
own ones), fuel station hours, job destinations (never / first) and own points for the GPS.

THE RULE THAT KEEPS EVERYTHING SAFE: the world file itself never changes. Jobs, their road km and pay, and the licence
course always come from the plain world file, in the app and in the career alike, so an edit can never make the career
refuse a job. An edit changes only: the limit shown, the GPS line, which cameras fine, what the GPS search lists and
which of the driver's own jobs the app offers. A closed road is a very expensive road, never a missing one, so the GPS
always finds a way. A broken edit is left out; a broken file means the last good copy, else no edits.

FILES (next to evo_career.py, home only)
  map_edits.json      {"v": 1, "rev": N, "next": n, "items": [...], "history": [...]}, + map_edits.json.bak
  career_config.json  "map_edits": {"enabled": false} switches every edit off (missing = on; no file = no edits)
WAY OUT: evo_career.private_doc puts public_doc() in evo_private.json (pushed to the box as ever), the website serves
  it at /evo/map-edits.json, the app asks for it every few minutes. "rev" goes up by one with every change.

ITEMS  every item: {"id": "e12", "kind", "rev": the change that wrote it, "note": only the editor sees it}
  limit   {"parts": [part], "limit": km/h}
  closed  {"parts": [part]}                part = {"r": OSM road id, "p": [from, to], "a": [x, z], "b": [x, z]}
                                           (p = point index + fraction along the road; a, b = the same two places)
  camera  {"cam": id, "on", "x", "z", "limit", "dir": [dx, dz], "hours", "village", "road"}   cam "M3" = an own one
  fuel    {"st": station id, "on", "hours"}                                  hours = ["06:00", "22:00"] or None
  dest    {"rule": "forbid" | "prefer", "x", "z", "r", "name"}               a circle: every job stop in it
  point   {"name", "icon", "x", "z"}
Hours are Europe/Brussels, may run past midnight, and from = to means all day.
"""
import collections
import copy
import datetime
import json
import math
import os
import re
import threading
import time

import evo_world as W

FILE = "map_edits.json"
KINDS = ("limit", "closed", "camera", "fuel", "dest", "point")
ICONS = ("meet", "parking", "viewpoint", "garage", "food", "shop", "start", "other")
MAX_ITEMS, MAX_PARTS, MAX_HISTORY = 400, 60, 300
MAX_SECTION_M = 15000.0          # one limit or closure
PART_FIT_M = 15.0                # a section end this far from its road no longer fits the map: left out
CLOSED_S = 3600.0                # a closed stretch costs an hour: every real way round is shorter
MAX_BYTES = 1_000_000            # all edits together, as the apps get them (Client.SMALL is twice this)
MAX_CUT_PCT = 25                 # a closure may cut off at most this share of the villages
MAX_FORBID_PCT = 50              # at least this share of the job stops stays open
DETOUR_X, DETOUR_M = 1.4, 500.0  # a job whose way round a closed road is longer than this is not offered
_ID = re.compile(r"^e\d{1,7}$")
_CAM = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
_HM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
EMPTY = {"v": 1, "rev": 0, "next": 1, "items": [], "history": []}

# player texts (the app), Spanish next to them; evo_i18n.add takes the dict
ES = {"open until {0}": "abierto hasta las {0}", "closed until {0}": "cerrado hasta las {0}",
      "Road closed ahead": "Carretera cortada", "Road closed ahead.": "Carretera cortada más adelante.",
      "Your place": "Tu sitio", "meeting point": "punto de encuentro", "parking": "aparcamiento",
      "viewpoint": "mirador", "garage": "garaje", "food": "comida", "shop": "tienda", "start line": "salida",
      "place": "lugar"}
ICON_NAMES = {"meet": "meeting point", "parking": "parking", "viewpoint": "viewpoint", "garage": "garage",
              "food": "food", "shop": "shop", "start": "start line", "other": "place"}


class Conflict(ValueError):
    """The edits changed since the page was loaded."""


# ----------------------------------------------------------------------------------------------- time
def _last_sunday(y, m):
    d = datetime.date(y, m, 31)
    return d - datetime.timedelta(days=(d.weekday() + 1) % 7)


def brussels_minute(epoch):
    """Minute of the day in Europe/Brussels (summer time: last Sunday of March to last of October, 01:00 UTC)."""
    u = datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=float(epoch))
    a, b = (datetime.datetime.combine(_last_sunday(u.year, m), datetime.time(1)) for m in (3, 10))
    u += datetime.timedelta(hours=2 if a <= u < b else 1)
    return u.hour * 60 + u.minute


def _minute(hm):
    m = _HM.match(hm)
    return int(m.group(1)) * 60 + int(m.group(2))


def is_open(hours, minute):
    """hours None = always. The closing minute itself is closed."""
    if not hours or minute is None:
        return True
    a, b = _minute(hours[0]), _minute(hours[1])
    if a == b:
        return True
    return a <= minute < b if a < b else (minute >= a or minute < b)


# ----------------------------------------------------------------------------------------------- shape checks
def _f(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(what)
    return float(v)


def _xz(d, what="pick a place on the map"):
    return round(_f(d.get("x"), -1e5, 1e5, what), 1), round(_f(d.get("z"), -1e5, 1e5, what), 1)


def _pair(v, what):
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise ValueError(what)
    return [round(_f(v[0], -1e5, 1e5, what), 4), round(_f(v[1], -1e5, 1e5, what), 4)]


def _text(v, n, what=None):
    s = " ".join(str(v or "").split())
    if (what and not s) or len(s) > n or not s.isprintable():
        raise ValueError(what or "that text is too long (%d characters at most)" % n)
    return s


def _limit(v):
    n = _f(v, 5, 130, "a speed limit is 5 to 130 km/h, in steps of 5")
    if n % 5:
        raise ValueError("a speed limit is 5 to 130 km/h, in steps of 5")
    return int(n)


def _hours(v):
    if v in (None, "", []):
        return None
    if not isinstance(v, (list, tuple)) or len(v) != 2 or not all(isinstance(x, str) and _HM.match(x) for x in v):
        raise ValueError("hours look like 06:00 to 22:00")
    return None if v[0] == v[1] else [v[0], v[1]]


def _bool(v):
    if not isinstance(v, bool):
        raise ValueError("on or off?")
    return v


def _parts(v):
    if not isinstance(v, list) or not v:
        raise ValueError("pick a road section first")
    if len(v) > MAX_PARTS:
        raise ValueError("that section is too long: split it up")
    out = []
    for p in v:
        if not isinstance(p, dict) or isinstance(p.get("r"), bool) or not isinstance(p.get("r"), int):
            raise ValueError("that road section is not valid")
        q = _pair(p.get("p"), "that road section is not valid")
        if not 0 <= q[0] < q[1]:
            raise ValueError("that road section is not valid")
        row = {"r": p["r"], "p": q}
        for k in ("a", "b"):
            if p.get(k) is not None:
                row[k] = [round(c, 1) for c in _pair(p[k], "that road section is not valid")]
        out.append(row)
    return out


def clean_item(raw):
    """The item with only the known fields, each checked for shape (no map needed). ValueError with a plain reason."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        raise ValueError("unknown kind of edit")
    k = raw["kind"]
    out = {"id": "", "kind": k, "rev": 0}
    if raw.get("id"):
        if not isinstance(raw["id"], str) or not _ID.match(raw["id"]):
            raise ValueError("bad edit id")
        out["id"] = raw["id"]
    r = raw.get("rev")
    if isinstance(r, int) and not isinstance(r, bool) and r > 0:
        out["rev"] = r
    if k in ("limit", "closed"):
        out["parts"] = _parts(raw.get("parts"))
        if k == "limit":
            out["limit"] = _limit(raw.get("limit"))
    elif k == "camera":
        cam = str(raw.get("cam") or "")
        if cam and not _CAM.match(cam):
            raise ValueError("unknown camera")
        out["cam"], out["on"] = cam, _bool(raw.get("on", True))
        out["x"], out["z"] = _xz(raw, "put the camera on the map")
        out["limit"] = _limit(raw.get("limit"))
        d = _pair(raw.get("dir"), "the camera needs a direction")
        n = math.hypot(d[0], d[1])
        if n < 1e-3:
            raise ValueError("the camera needs a direction")
        out["dir"] = [round(d[0] / n, 3), round(d[1] / n, 3)]
        out["hours"] = _hours(raw.get("hours"))
        out["village"], out["road"] = _text(raw.get("village"), 60), _text(raw.get("road"), 60)
    elif k == "fuel":
        out["st"] = str(raw.get("st") or "")
        if not _CAM.match(out["st"]):
            raise ValueError("unknown fuel station")
        out["on"], out["hours"] = _bool(raw.get("on", True)), _hours(raw.get("hours"))
    elif k == "dest":
        if raw.get("rule") not in ("forbid", "prefer"):
            raise ValueError("never or first?")
        out["rule"] = raw["rule"]
        out["x"], out["z"] = _xz(raw)
        out["r"] = int(round(_f(raw.get("r"), 30, 3000, "the circle is 30 to 3000 m")))
        out["name"] = _text(raw.get("name"), 40)
    else:
        out["name"] = _text(raw.get("name"), 40, "give the point a name (40 characters at most)")
        out["icon"] = raw.get("icon") if raw.get("icon") in ICONS else "other"
        out["x"], out["z"] = _xz(raw)
    note = _text(raw.get("note"), 80)
    if note:
        out["note"] = note
    return out


def clean_doc(raw):
    """(doc, number of items left out). A bad item is left out, never the whole file; not a document = ValueError."""
    if not isinstance(raw, dict) or raw.get("v") != 1 or not isinstance(raw.get("items"), list):
        raise ValueError("that is not a map edits file")
    rev = raw.get("rev")
    if isinstance(rev, bool) or not isinstance(rev, int) or not 0 <= rev < 10 ** 9:
        raise ValueError("that is not a map edits file")
    items, bad, seen = [], 0, set()
    for x in raw["items"][:MAX_ITEMS]:
        try:
            it = clean_item(x)
            if not it["id"] or it["id"] in seen or (it["kind"] == "camera" and not it["cam"]):
                raise ValueError("no id")
        except (ValueError, TypeError, OverflowError):
            bad += 1
            continue
        seen.add(it["id"])
        items.append(it)
    items.sort(key=lambda i: (i["rev"], int(i["id"][1:])))              # the newest edit wins where two overlap
    nxt = raw.get("next")
    nxt = nxt if isinstance(nxt, int) and not isinstance(nxt, bool) and nxt > 0 else 1
    used = [int(i["id"][1:]) for i in items] + [int(i["cam"][1:]) for i in items
                                               if i["kind"] == "camera" and re.match(r"^M\d{1,7}$", i["cam"])]
    hist = [h for h in raw.get("history") or [] if isinstance(h, dict) and isinstance(h.get("rev"), int)] \
        if isinstance(raw.get("history"), list) else []
    return {"v": 1, "rev": rev, "next": max([nxt] + [n + 1 for n in used]), "items": items,
            "history": hist[-MAX_HISTORY:]}, bad


# ----------------------------------------------------------------------------------------------- the file
_FILES = {}                       # path -> (stat key, doc, problem)


def _read(path):
    for n in range(4):                     # Windows: it may be changing hands right now (os.replace in _write)
        try:
            with open(path, encoding="utf-8") as f:
                return clean_doc(json.load(f))
        except PermissionError:
            if n == 3:
                raise
            time.sleep(0.05)


def load(folder):
    """(doc, problem text or ""). Never raises: a broken file gives its .bak, else no edits. Cached by file time.
    The answer is shared: do not change it."""
    path = os.path.join(folder, FILE)
    try:
        st = os.stat(path)
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    hit = _FILES.get(path)
    if hit is not None and hit[0] == key:
        return hit[1], hit[2]
    doc, why = EMPTY, ""
    if key is not None or os.path.isfile(path + ".bak"):
        try:
            doc, bad = _read(path)
            why = "%d edits in the file are not valid and were left out" % bad if bad else ""
        except (OSError, ValueError, RecursionError) as e:
            if isinstance(e, PermissionError):       # locked, not broken: what we had, and look again next time
                key = None
                if hit is not None:
                    return hit[1], hit[2]
            try:
                doc, _bad = _read(path + ".bak")
                why = "the edits file could not be read: this is the copy from before the last change"
            except (OSError, ValueError, RecursionError):
                doc, why = EMPTY, "BROKEN"
    if key is not None or not os.path.isfile(path):
        _FILES[path] = (key, doc, why)
    return doc, why


def _write(folder, doc):
    path = os.path.join(folder, FILE)
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    try:                                   # keep the last good one, only when it is good
        _read(path)
        with open(path, "rb") as f:
            old = f.read()
        with open(path + ".bak.tmp", "wb") as f:
            f.write(old)
        os.replace(path + ".bak.tmp", path + ".bak")
    except (OSError, ValueError, RecursionError):
        pass
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    for n in range(10):                    # Windows: somebody may be reading it right now
        try:
            os.replace(path + ".tmp", path)
            break
        except PermissionError:
            if n == 9:
                raise
            time.sleep(0.05)
    _FILES.pop(path, None)


def enabled(cfg):
    b = cfg.get("map_edits") if isinstance(cfg, dict) else None
    return not (isinstance(b, dict) and b.get("enabled") is False)


def public_doc(doc):
    """What the apps and the map page get: the items without notes, no history."""
    return {"v": 1, "rev": doc["rev"], "items": [{k: v for k, v in i.items() if k != "note"} for i in doc["items"]]}


def export(folder, cfg):
    """evo_private.json "map_edits", or None while nothing was ever edited. Switched off: an empty list, so the apps
    drop what they had."""
    doc, _why = load(folder)
    if not doc["rev"]:
        return None
    return public_doc(doc) if enabled(cfg) else {"v": 1, "rev": doc["rev"], "items": []}


# ----------------------------------------------------------------------------------------------- sections on the map
def _road_ix(world):
    ix = getattr(world, "_mapedit_ix", None)
    if ix is None:
        ix = world._mapedit_ix = {r.get("id"): i for i, r in enumerate(world.roads)}
    return ix


def _near_pos(world, ri, xz):
    """(distance, position) of the point of road ri nearest to xz."""
    best, pts = None, world.roads[ri]["pts"]
    for i in range(len(pts) - 1):
        (x0, z0), (x1, z1) = pts[i][:2], pts[i + 1][:2]
        dx, dz = x1 - x0, z1 - z0
        l2 = dx * dx + dz * dz
        t = max(0.0, min(1.0, ((xz[0] - x0) * dx + (xz[1] - z0) * dz) / l2)) if l2 else 0.0
        d = math.hypot(x0 + dx * t - xz[0], z0 + dz * t - xz[1])
        if best is None or d < best[0]:
            best = (d, i + t)
    return best


def locate(world, part):
    """A part -> (road index, from, to) on this world, or None when it does not fit (any more). The positions count
    while they still are where the edit was made; after a new map file the two places are looked up again."""
    ri = _road_ix(world).get(part["r"])
    if ri is None or len(world.roads[ri]["pts"]) < 2:
        return None
    top, ends = len(world.roads[ri]["pts"]) - 1, []
    for q, k in zip(part["p"], ("a", "b")):
        xz = part.get(k)
        if xz is not None:
            at = world._pos_xy(ri, q) if q <= top else None
            if at is None or math.hypot(at[0] - xz[0], at[1] - xz[1]) > 1.5:
                hit = _near_pos(world, ri, xz)
                if hit is None or hit[0] > PART_FIT_M:
                    return None
                q = hit[1]
        elif q > top:
            return None
        ends.append(float(q))
    lo, hi = min(ends), max(ends)
    return (ri, lo, hi) if world._pos_len(ri, hi) - world._pos_len(ri, lo) >= 1.0 else None


def line_of(world, part):
    """The drawn line of a part, [] when it does not fit."""
    loc = locate(world, part)
    return [[round(p[0], 1), round(p[1], 1)] for p in world._slice(*loc)] if loc else []


def _part(world, ri, lo, hi):
    a, b = world._pos_xy(ri, lo), world._pos_xy(ri, hi)
    return {"r": world.roads[ri]["id"], "p": [round(lo, 4), round(hi, 4)],
            "a": [round(a[0], 1), round(a[1], 1)], "b": [round(b[0], 1), round(b[1], 1)]}


def road_at(world, x, z):
    """The whole road nearest to (x, z) as one part."""
    s = world.snap(x, z, max_d=60)
    if not s:
        raise ValueError("there is no road there")
    ri = s["road_index"]
    return [_part(world, ri, 0.0, float(len(world.roads[ri]["pts"]) - 1))]


def section(world, a, b):
    """The road from a to b (two clicks) -> (parts, metres, warning)."""
    if not all(world.snap(p[0], p[1], max_d=60) for p in (a, b)):
        raise ValueError("click on a road for both ends")
    rt = getattr(world, "base", world).route(a, b)
    if rt is None or rt.start_gap_m > 60 or rt.end_gap_m > 60:
        raise ValueError("there is no road between those two places")
    if rt.length_m > MAX_SECTION_M:
        raise ValueError("that is %.1f km: a section is %d km at most" % (rt.length_m / 1000, MAX_SECTION_M / 1000))
    out = []
    for ri, p, q in rt.edges:
        lo, hi = min(p, q), max(p, q)
        if out and out[-1][0] == ri and (abs(out[-1][2] - lo) < 1e-6 or abs(out[-1][1] - hi) < 1e-6):
            out[-1] = (ri, min(lo, out[-1][1]), max(hi, out[-1][2]))
        elif world._pos_len(ri, hi) - world._pos_len(ri, lo) >= 1.0:
            out.append((ri, lo, hi))
    if not out:
        raise ValueError("click two places further apart")
    if len(out) > MAX_PARTS:
        raise ValueError("that section is too long: split it up")
    line = math.hypot(a[0] - b[0], a[1] - b[1])
    warn = "The line takes a long way round (one-way road?): check it on the map." \
        if rt.length_m > 2.5 * line + 300 else ""
    return [_part(world, *p) for p in out], rt.length_m, warn


# ----------------------------------------------------------------------------------------------- the edited world
def _overlap(lo, hi, p, q):
    a, b = (p, q) if p <= q else (q, p)
    return max(a, lo), min(b, hi)


class EditedWorld(W.World):
    """The world as the driver sees it: everything of the plain world (`base`, shared, never changed) with the edits on
    top. route(), limit_at(), snap(), find() and near() know them; route_km() is the plain world's (job pay)."""

    def __init__(self, base, doc, minute=None):              # no super().__init__: the base's index is shared
        base = getattr(base, "base", base)
        self.__dict__.update(base.__dict__)
        self.base = base
        self._lock, self._search, self._graph = threading.Lock(), None, None
        self._route_cache = collections.OrderedDict()
        self.rev, self.skipped = doc["rev"], []
        self.limits, self.closed, self.points, self.dests, self.closed_lines = {}, {}, [], [], []
        self._skips = {}
        fuel, drop, add = {str(f.get("id")): f for f in base.fuel}, set(), []
        for it in doc["items"]:
            try:
                self._take(it, fuel, drop, add, minute)
            except Exception:              # noqa: BLE001 - one odd edit never costs the driver the map
                self.skipped.append(it.get("id"))
        self.fuel = [fuel[str(f.get("id"))] for f in base.fuel if str(f.get("id")) in fuel]
        self._touched = [(ri, lo, hi, lim) for ri, rows in self.limits.items() for lo, hi, lim in rows] \
            + [(ri, lo, hi, None) for ri, rows in self.closed.items() for lo, hi in rows]
        self.closed_boxes = [(min(p[0] for p in ln), min(p[1] for p in ln), max(p[0] for p in ln), max(p[1] for p in ln))
                             for ln in self.closed_lines]
        self.data = dict(base.data, cam_edits={"drop": drop, "add": add},
                         section_skip=self._skip_section if self._touched else None)

    def _ensure_graph(self):
        if self._graph is None:
            self.base._ensure_graph()
            with self._lock:
                if self._graph is None:
                    self._graph = self._edit_graph(self.base._graph)
        return self._graph

    def _take(self, it, fuel, drop, add, minute):
        k = it["kind"]
        if k in ("limit", "closed"):
            locs = [loc for loc in (locate(self.base, p) for p in it["parts"]) if loc]
            if len(locs) < len(it["parts"]):
                self.skipped.append(it["id"])
            for ri, lo, hi in locs:
                if k == "limit":
                    self.limits.setdefault(ri, []).append((lo, hi, it["limit"]))
                else:
                    self.closed.setdefault(ri, []).append((lo, hi))
                    self.closed_lines.append(self.base._slice(ri, lo, hi))
        elif k == "camera":
            drop.add(it["cam"])
            if it["on"] and is_open(it["hours"], minute):
                add.append(camera_of(it))
        elif k == "fuel":
            if not it["on"]:
                fuel.pop(it["st"], None)
            elif it["st"] in fuel and it["hours"]:
                fuel[it["st"]] = dict(fuel[it["st"]], hours=list(it["hours"]), open=is_open(it["hours"], minute))
        elif k == "dest":
            self.dests.append(it)
        else:
            near = min(self.places, key=lambda p: math.hypot(p["x"] - it["x"], p["z"] - it["z"]), default=None)
            self.points.append({"id": it["id"], "kind": ICON_NAMES[it["icon"]], "label": it["name"], "name": it["name"],
                                "x": it["x"], "z": it["z"], "village": (near or {}).get("name", ""), "own": True})

    # -- limits and closures
    def _limit_on(self, ri, pos):
        for lo, hi, lim in reversed(self.limits.get(ri, ())):
            if lo <= pos <= hi:
                return lim
        return self.roads[ri].get("sp")

    def snap(self, *a, **kw):
        s = W.World.snap(self, *a, **kw)
        if s and s["road_index"] in self.limits:
            s["limit"] = self._limit_on(s["road_index"], s["pos"])
        return s

    def _closed_s(self, ri, p, q):
        n = 0.0
        for lo, hi in self.closed.get(ri, ()):
            a, b = _overlap(lo, hi, p, q)
            if b > a and self._pos_len(ri, b) - self._pos_len(ri, a) > 0.5:
                n += CLOSED_S
        return n

    def _pieces(self, ri, p, q):
        """(metres, m/s) stretches of road ri between p and q, cut where an edited limit starts or ends."""
        a, b = min(p, q), max(p, q)
        cuts = sorted({a, b} | {v for lo, hi, _l in self.limits[ri] for v in (lo, hi) if a < v < b})
        rd = self.roads[ri]
        return [(self._pos_len(ri, v) - self._pos_len(ri, u),
                 W._edge_speed({"c": rd.get("c"), "sp": self._limit_on(ri, (u + v) / 2)})) for u, v in zip(cuts, cuts[1:])]

    def _drive_s(self, ri, p, q):
        if ri not in self.limits:
            return W.World._drive_s(self, ri, p, q)
        return sum(m / v for m, v in self._pieces(ri, p, q))

    def _edit_graph(self, g):
        """The base's graph with other costs on the edited roads; everything else is shared."""
        roads = set(self.limits) | set(self.closed)
        if not roads:
            return g
        adj, vmax = dict(g["adj"]), g["vmax"]
        for node in {self.roads[ri]["n"][i] for ri in roads for i in g["cuts"][ri]}:
            out = []
            for e in adj.get(node, ()):
                v, cost, L, ri, a, b, c = e
                if ri in roads:
                    if ri in self.limits:
                        ps = self._pieces(ri, a, b)
                        cost = sum(W._edge_cost(m, s) for m, s in ps)
                        vmax = max([vmax] + [s for _m, s in ps])
                    e = (v, cost + self._closed_s(ri, a, b), L, ri, a, b, c)
                out.append(e)
            if node in adj:
                adj[node] = out
        return dict(g, adj=adj, vmax=vmax)

    def route_km(self, from_xz, to_xz):
        """Job pay: the plain map's road km, the same number the career works out."""
        return self.base.route_km(from_xz, to_xz)

    def uses_closed(self, rt):
        return any(self._closed_s(ri, p, q) for ri, p, q in rt.edges)

    def closed_ahead(self, x, z, heading, max_m=350.0):
        """Metres to a closed road right ahead on the road being driven, or None."""
        if not self.closed or heading is None:
            return None
        s = self.snap(x, z, heading, 20)
        if not s or s["road_index"] not in self.closed:
            return None
        ri, pos = s["road_index"], s["pos"]
        pts = self.roads[ri]["pts"]
        i = min(int(pos), len(pts) - 2)
        fwd = (pts[i + 1][0] - pts[i][0]) * math.cos(heading) + (pts[i + 1][1] - pts[i][1]) * math.sin(heading) >= 0
        at, best = self._pos_len(ri, pos), None
        for lo, hi in self.closed[ri]:
            d = (self._pos_len(ri, lo) - at) if fwd else (at - self._pos_len(ri, hi))
            if 0 < d <= max_m and (best is None or d < best):
                best = d
        return best

    def _skip_section(self, sec):
        """An average check over a closed or differently limited road is off. Remembered: the website asks per driver."""
        key = (str(sec.get("id")), sec.get("limit"), sec.get("length_m"))
        if key not in self._skips:
            self._skips[key] = self._section_touched(sec)
        return self._skips[key]

    def _section_touched(self, sec):
        pts = sec.get("pts") or []
        x0, x1 = min(p[0] for p in pts) - 5, max(p[0] for p in pts) + 5
        z0, z1 = min(p[1] for p in pts) - 5, max(p[1] for p in pts) + 5
        for ri, lo, hi, lim in self._touched:
            if lim is not None and lim == sec.get("limit"):
                continue
            a, b = self._pos_len(ri, lo), self._pos_len(ri, hi)
            for i in range(1, max(2, int((b - a) / 25.0)) + 1):               # inside the stretch, never its two ends
                x, z = self._pos_xy(ri, self._pos_at_len(ri, a + (b - a) * (i - 0.5) / max(2, int((b - a) / 25.0))))
                if x0 <= x <= x1 and z0 <= z <= z1 and any(
                        _seg_d(x, z, p, q) <= 3.0 for p, q in zip(pts, pts[1:])):
                    return True
        return False

    # -- destinations, own points, search
    def rule_at(self, x, z):
        """"forbid", "prefer" or None for a place. Never wins over first."""
        got = {d["rule"] for d in self.dests if math.hypot(d["x"] - x, d["z"] - z) <= d["r"]}
        return "forbid" if "forbid" in got else "prefer" if got else None

    def _build_search(self):
        tmp = object.__new__(W.World)
        tmp.__dict__.update(self.__dict__)
        tmp.pois = self.points + list(self.pois)
        return W.World._build_search(tmp)

    def find(self, query, limit=20, near=None):
        hits = W.World.find(self, query, limit=100000, near=near)
        own = {p["id"] for p in self.points}
        out = []
        for h in hits:
            h["own"] = h["id"] in own
            rule = self.rule_at(h["x"], h["z"]) if self.dests and not h["own"] else None
            if rule != "forbid":
                out.append((h["rank"], 0 if h["own"] or rule == "prefer" else 1, h))
        out.sort(key=lambda t: t[:2])
        return [h for _r, _p, h in out[:limit]]

    def near(self, x, z, kind, radius, limit=None):
        if kind == "own":
            out = [dict(p, type="poi", dist=math.hypot(p["x"] - x, p["z"] - z)) for p in self.points]
            out = sorted((p for p in out if p["dist"] <= radius), key=lambda p: p["dist"])
            return out[:limit] if limit else out
        out = W.World.near(self, x, z, kind, radius)
        if self.dests and str(kind).lower().startswith(("place", "poi")):
            out = [h for h in out if self.rule_at(h["x"], h["z"]) != "forbid"]
        return out[:limit] if limit else out


def _seg_d(x, z, p, q):
    dx, dz = q[0] - p[0], q[1] - p[1]
    l2 = dx * dx + dz * dz
    t = max(0.0, min(1.0, ((x - p[0]) * dx + (z - p[1]) * dz) / l2)) if l2 else 0.0
    return math.hypot(p[0] + dx * t - x, p[1] + dz * t - z)


def camera_of(it):
    return {"id": it["cam"], "x": it["x"], "z": it["z"], "limit": it["limit"], "dir": list(it["dir"]),
            "village": it["village"], "road": it["road"], "edited": True}


def signature(doc, epoch):
    """Changes when the edits, or what is open at this minute, change: then build the world again."""
    m = brussels_minute(epoch)
    return (doc["rev"],) + tuple(is_open(i["hours"], m) for i in doc["items"] if i.get("hours"))


def apply(base, doc, epoch, rules_mod=None, old=None):
    """The world to use now: an EditedWorld, or the plain one without edits. rules_mod = evo_rp: the new world shares
    the plain one's caches (road index, job stops, cameras), so nothing heavy is built again."""
    base = getattr(base, "base", base)
    if not doc["items"]:
        w = base
    else:
        w = EditedWorld(base, doc, brussels_minute(epoch))
        _share(rules_mod, base, w)
    if old is not None and old is not base and old is not w:
        getattr(rules_mod, "_CACHE", {}).pop(id(old), None)
    return w


def _share(R, base, new):
    try:
        R._CACHE[id(new)] = (new, R._cache(base))
    except (AttributeError, TypeError):
        pass                               # an evo_rp without it: it builds its own


def filter_jobs(world, jobs):
    """The driver's own board without jobs to a "never" place and without jobs a closed road makes much longer; jobs to
    a "first" place come first. Only leaves out and sorts: every job left is one the career knows."""
    if not isinstance(world, EditedWorld):
        return jobs
    out = []
    for j in jobs:
        stops = [j["pickup"]] + list(j["drops"])
        rules = [world.rule_at(s["x"], s["z"]) for s in stops] if world.dests else []
        if "forbid" in rules or (world.closed and not _ways_open(world, stops)):
            continue
        out.append((0 if "prefer" in rules else 1, j))
    out.sort(key=lambda t: t[0])
    return [j for _k, j in out]


def _ways_open(world, stops):
    for a, b in zip(stops, stops[1:]):
        rt = world.route((a["x"], a["z"]), (b["x"], b["z"]))
        if rt is None:                     # no road on the plain map either: as before
            continue
        km = world.route_km((a["x"], a["z"]), (b["x"], b["z"]))
        if world.uses_closed(rt) or (km and rt.length_m > km * 1000 * DETOUR_X + DETOUR_M):
            return False
    return True


def hours_text(st):
    """"open until 22:00" / "closed until 06:00" of a fuel station, "" without hours."""
    h = st.get("hours") if isinstance(st, dict) else None
    return "" if not h else "open until %s" % h[1] if st.get("open", True) else "closed until %s" % h[0]


# ----------------------------------------------------------------------------------------------- fines (the career)
def fine_camera(doc, cam_id, rev, base_cam, epoch):
    """The camera that decides a fixed fine, as the owner has it now -> (camera, the limit the driver's app shows), or
    ValueError: no fine. Without an edit: base_cam (may be None). rev = the edits the driver's app had (0: an app that knows none). Never dearer than what that
    app showed: with two limits the higher one counts."""
    it = next((i for i in doc["items"] if i["kind"] == "camera" and i["cam"] == cam_id), None)
    if it is None:
        return base_cam, (base_cam or {}).get("limit")
    if not it["on"]:
        raise ValueError("that camera is switched off: no fine")
    cam = camera_of(it)
    if rev >= it["rev"]:
        return cam, cam["limit"]
    if rev or base_cam is None:
        raise ValueError("that camera changed a moment ago: no fine")
    d = base_cam.get("dir") or [0, 0]
    n = math.hypot(d[0], d[1]) or 1.0
    if math.hypot(base_cam["x"] - cam["x"], base_cam["z"] - cam["z"]) > 15 or \
            (d[0] * cam["dir"][0] + d[1] * cam["dir"][1]) / n < 0.7:
        raise ValueError("that camera was moved: no fine")
    if not is_open(it["hours"], brussels_minute(epoch)):
        raise ValueError("that camera is off at this hour: no fine")
    shown = base_cam.get("limit")
    cam["limit"] = max(shown or 0, it["limit"])
    return cam, shown


def section_off(world, doc, sec):
    """Is this average check over a closed or changed road?"""
    if not any(i["kind"] in ("limit", "closed") for i in doc["items"]):
        return False
    return EditedWorld(world, doc)._skip_section(sec)


def agreed(rules_mod, raw, doc):
    """For the website's own look at the cameras: a world dict with only the cameras and average checks that nobody
    edited, so an old and a new app are both right. raw = the world file's dict; no road index is built for it."""
    if not doc["items"]:
        return raw
    ids = {p["r"] for i in doc["items"] for p in i.get("parts", ())}
    w = EditedWorld(W.World({"roads": [r for r in raw.get("roads") or [] if r.get("id") in ids]}), doc)
    out = dict(raw, cam_edits={"drop": {i["cam"] for i in doc["items"] if i["kind"] == "camera"}, "add": []},
               section_skip=w.data["section_skip"])
    _share(rules_mod, raw, out)
    return out


# ----------------------------------------------------------------------------------------------- checks with the map
def _village(world, x, z):
    p = min(world.places, key=lambda p: math.hypot(p["x"] - x, p["z"] - z), default=None)
    return p["name"] if p else ""


def _all_stops(world):
    return [p for p in list(world.pois) + list(world.places) if world.in_playable(p["x"], p["z"])]


def check_item(world, it, doc, course=None):
    """A clean item against the plain map and the other edits -> (item as it is saved, [warnings]). ValueError = no."""
    world, warn, k = getattr(world, "base", world), [], it["kind"]
    it = copy.deepcopy(it)
    if k in ("limit", "closed"):
        locs = [locate(world, p) for p in it["parts"]]
        if not all(locs):
            raise ValueError("that road section is not on the map")
        m = sum(world._pos_len(r, hi) - world._pos_len(r, lo) for r, lo, hi in locs)
        if m < 5:
            raise ValueError("that section is too short")
        if m > 2 * MAX_SECTION_M:
            raise ValueError("that section is too long: split it up")
        it["parts"] = [_part(world, *loc) for loc in locs]
        if k == "closed":
            warn += _check_closed(world, it, doc, course)
    elif k == "camera":
        s = world.snap(it["x"], it["z"], max_d=25, classes=W.PUBLIC_CLASSES | {10})
        if not s:
            raise ValueError("put the camera on a road (25 m at most)")
        if it["cam"] and not re.match(r"^M\d{1,7}$", it["cam"]) and \
                not any(str(c.get("id")) == it["cam"] for c in world.cameras):
            raise ValueError("unknown camera")
        dx, dz = world._dir_along(s["road_index"], s["pos"], float(len(world.roads[s["road_index"]]["pts"]) - 1))
        if not (dx or dz):
            dx, dz = world._dir_along(s["road_index"], s["pos"], 0.0)
            dx, dz = -dx, -dz
        n = math.hypot(dx, dz) or 1.0
        dx, dz = dx / n, dz / n
        if dx * it["dir"][0] + dz * it["dir"][1] < 0:
            if s["ow"]:
                warn.append("This road is one way: the camera now looks at the cars that drive the right way.")
            else:
                dx, dz = -dx, -dz
        it.update(x=round(s["x"], 1), z=round(s["z"], 1), dir=[round(dx, 3), round(dz, 3)],
                  village=_village(world, s["x"], s["z"])[:60],
                  road=str(s["ref"] or s["name"] or "").split(";")[0][:60])
        lim = EditedWorld(world, doc).limit_at(it["x"], it["z"])
        if lim != it["limit"]:
            warn.append("The road says %s, this camera fines above %d." % ("%d km/h" % lim if lim else "no limit", it["limit"]))
    elif k == "fuel":
        if not any(str(f.get("id")) == it["st"] for f in world.fuel):
            raise ValueError("unknown fuel station")
    elif k == "dest":
        stops = _all_stops(world)
        rows = [i for i in doc["items"] if i["kind"] == "dest" and i["id"] != it["id"] and i["rule"] == "forbid"]
        rows = rows + [it] if it["rule"] == "forbid" else rows
        hit = [s for s in stops if math.hypot(s["x"] - it["x"], s["z"] - it["z"]) <= it["r"]]
        gone = sum(1 for s in stops if any(math.hypot(s["x"] - d["x"], s["z"] - d["z"]) <= d["r"] for d in rows))
        if it["rule"] == "forbid" and gone * 100 > MAX_FORBID_PCT * max(1, len(stops)):
            raise ValueError("that leaves too few places for jobs (%d of %d gone)" % (gone, len(stops)))
        warn.append("%d places in this circle." % len(hit) if hit else "No job goes to this circle: it changes nothing.")
    else:
        if not world.snap(it["x"], it["z"], max_d=300):
            raise ValueError("put the point within 300 m of a road")
        if not world.snap(it["x"], it["z"], max_d=60, classes=W.PUBLIC_CLASSES):
            warn.append("Not next to a road: the GPS stops at the nearest one.")
    return it, warn


def _comp(world, w=None):
    """Node -> network number over the public roads that are open in w."""
    g, und = world._graph, collections.defaultdict(list)
    for u, es in g["adj"].items():
        for v, _c, _l, ri, a, b, c in es:
            if c not in W.OFFROAD_CLASSES and not (w is not None and ri in w.closed and w._closed_s(ri, a, b)):
                und[u].append(v)
                und[v].append(u)
    comp, n = {}, 0
    for s in list(und):
        if s in comp:
            continue
        n += 1
        comp[s], stack = n, [s]
        while stack:
            for v in und[stack.pop()]:
                if v not in comp:
                    comp[v] = n
                    stack.append(v)
    return comp


def _check_closed(world, it, doc, course):
    world._ensure_graph()
    locs = [locate(world, p) for p in it["parts"]]
    for cp in (course or {}).get("checkpoints") or ():
        s = world.snap(cp[0], cp[1], max_d=30)
        if s and any(ri == s["road_index"] and lo - 0.01 <= s["pos"] <= hi + 0.01 for ri, lo, hi in locs):
            raise ValueError("the licence course drives here: nobody could get a licence back")
    rest = [i for i in doc["items"] if i["id"] != it["id"]]
    w = EditedWorld(world, dict(EMPTY, items=rest + [it]))
    was, now = _comp(world), _comp(world, w)
    places = [p for p in world.places if world.in_playable(p["x"], p["z"])]
    if not was or not places:
        return []
    big = collections.Counter(was.values()).most_common(1)[0][0]
    left = collections.Counter(c for n, c in now.items() if was.get(n) == big).most_common(1)
    cut = []
    for p in places:
        s = world.snap(p["x"], p["z"], max_d=400, classes=W.PUBLIC_CLASSES)
        if not s:
            continue
        ri = s["road_index"]
        ns = [(world.roads[ri]["n"][i], not w._closed_s(ri, s["pos"], i)) for i in world._piece(ri, s["pos"])]
        if any(was.get(n) == big for n, _o in ns) and not any(o and left and now.get(n) == left[0][0] for n, o in ns):
            cut.append(p["name"])
    if len(cut) * 100 > MAX_CUT_PCT * len(places):
        raise ValueError("that cuts off %d of %d villages: close less" % (len(cut), len(places)))
    if cut:
        return ["No other road to: %s. Jobs there are left out; the GPS still goes there." % ", ".join(sorted(cut)[:8])]
    return []


def _course_s(w, course):
    """Seconds round the licence course at the limits of w, None when there is no way round."""
    cps, n = (course or {}).get("checkpoints") or [], 0.0
    for a, b in zip(cps, cps[1:]):
        rt = w.route((a[0], a[1]), (b[0], b[1]))
        if rt is None:
            return None
        n += sum(w._drive_s(ri, p, q) for ri, p, q in rt.edges)
    return n


def _self_test(world, doc, course=None):
    """The whole set of edits once more, as the apps will read it: every route the plain map has must still be there,
    and the licence course can still be driven in time."""
    raw = json.dumps(public_doc(doc), ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_BYTES:
        raise ValueError("all edits together are too big for the apps: remove some first")
    again, bad = clean_doc(json.loads(raw))
    if bad or len(again["items"]) != len(doc["items"]):
        raise ValueError("the edits do not read back the way they were written: nothing was saved")
    w = EditedWorld(world, again)
    towns = [p for p in world.places if world.in_playable(p["x"], p["z"])]
    towns = towns[::max(1, len(towns) // 4)][:4]
    for a, b in zip(towns, towns[1:]):
        fr, to = (a["x"], a["z"]), (b["x"], b["z"])
        if world.route(fr, to) is not None and w.route(fr, to) is None:
            raise ValueError("the GPS would lose a route with this edit: nothing was saved")
    was, now = _course_s(world, course), _course_s(w, course)
    top = 0.8 * float((course or {}).get("time_limit_s") or 0)
    if was is not None and top and (now is None or now > max(top, was + 1)):
        raise ValueError("the licence course could not be driven in time any more: nobody could get a licence back")
    return w


# ----------------------------------------------------------------------------------------------- changes
def label(it):
    """One line for the history."""
    k = it["kind"]
    if k == "limit":
        return "Limit %d" % it["limit"]
    if k == "closed":
        return "Closed road"
    if k == "camera":
        what = "off" if not it["on"] else "%d km/h" % it["limit"] + (", %s to %s" % tuple(it["hours"]) if it["hours"] else "")
        return "Camera %s %s: %s" % (it["cam"], it["village"], what)
    if k == "fuel":
        return "Fuel station: %s" % ("gone" if not it["on"] else "%s to %s" % tuple(it["hours"]) if it["hours"] else "always open")
    if k == "dest":
        return "%s: %s (%d m)" % ("Never" if it["rule"] == "forbid" else "First", it["name"] or "place", it["r"])
    return "Point: %s" % it["name"]


def _same(a, b):
    def bare(i):
        return None if i is None else {k: v for k, v in i.items() if k != "rev"}
    return bare(a) == bare(b)


def _commit(folder, doc, op, iid, before, after, now, of=None):
    rev = doc["rev"] + 1
    items = [i for i in doc["items"] if i["id"] != iid]
    if after is not None:
        after = dict(after, id=iid, rev=rev)
        items.append(after)
    hist = [dict(h) for h in doc["history"]]
    row = {"rev": rev, "t": int(now), "op": op, "id": iid, "what": label(before if of is not None and before else after or before),
           "before": before, "after": after}
    if of is not None:
        row["of"] = of
        by, done = {h["rev"]: h for h in hist}, True
        while of in by:                                      # undo of an undo: the first change stands again, and so on
            by[of]["undone"], of, done = done, by[of].get("of"), not done
    new = dict(doc, rev=rev, items=items, history=(hist + [row])[-MAX_HISTORY:])
    _write(folder, new)
    return row


def _open_for_change(folder, rev):
    doc, why = load(folder)
    if why == "BROKEN":
        raise ValueError("map_edits.json and its copy cannot be read: put a good one back first")
    if rev != doc["rev"]:
        raise Conflict("the map changed in another window: it was loaded again, check and save once more")
    return doc


def save(folder, world, raw, rev, now, course=None):
    """Add or change one item (call it under the career's lock) -> (history row, warnings). ValueError = not saved."""
    doc = _open_for_change(folder, rev)
    it = clean_item(raw)
    same = None                                              # one row per camera and per station
    if it["kind"] == "camera" and it["cam"]:
        same = next((i for i in doc["items"] if i["kind"] == "camera" and i["cam"] == it["cam"]), None)
    elif it["kind"] == "fuel":
        same = next((i for i in doc["items"] if i["kind"] == "fuel" and i["st"] == it["st"]), None)
    if same is not None:
        it["id"] = same["id"]
    old = next((i for i in doc["items"] if i["id"] == it["id"]), None)
    if it["id"] and (old is None or old["kind"] != it["kind"]):
        raise ValueError("that edit is gone: load the page again")
    if old is None and len(doc["items"]) >= MAX_ITEMS:
        raise ValueError("%d edits is the most: remove one first" % MAX_ITEMS)
    if it["kind"] == "camera":
        if old is not None and old["cam"] != it["cam"]:
            raise ValueError("that edit is another camera")
        if re.match(r"^M\d", it["cam"]) and old is None:
            raise ValueError("unknown camera")
    doc = copy.deepcopy(doc)
    if old is None:
        it["id"], doc["next"] = "e%d" % doc["next"], doc["next"] + 1
        if it["kind"] == "camera" and not it["cam"]:
            it["cam"] = "M" + it["id"][1:]
    it, warn = check_item(world, it, doc, course)
    if _same(it, old):
        raise ValueError("nothing changed")
    it["rev"] = doc["rev"] + 1
    _self_test(world, dict(doc, items=[i for i in doc["items"] if i["id"] != it["id"]] + [it]), course)
    return _commit(folder, doc, "change" if old else "add", it["id"], copy.deepcopy(old), it, now), warn


def remove(folder, iid, rev, now):
    doc = _open_for_change(folder, rev)
    old = next((i for i in doc["items"] if i["id"] == iid), None)
    if old is None:
        raise ValueError("that edit is gone already")
    return _commit(folder, copy.deepcopy(doc), "remove", iid, copy.deepcopy(old), None, now)


def undo(folder, world, rev, now, of=None, course=None):
    """Take one change back (of = its rev; None = the newest one that still stands). An undo can be undone too."""
    doc = _open_for_change(folder, rev)
    rows = [h for h in doc["history"] if not h.get("undone")]
    if of is None:
        row = next((h for h in reversed(rows) if h.get("op") != "undo"), None)
    else:
        row = next((h for h in rows if h["rev"] == of), None)
    if row is None:
        raise ValueError("there is nothing to undo")
    cur = next((i for i in doc["items"] if i["id"] == row["id"]), None)
    if not _same(cur, row.get("after")):
        raise ValueError("this was changed again later: undo that one first")
    back = row.get("before")
    if back is not None:                                     # what comes back is checked like a new edit
        try:
            back = clean_item(back)
        except ValueError:
            raise ValueError("the old edit cannot be read any more")
        rest = [i for i in doc["items"] if i["id"] != row["id"]]
        if back["kind"] in ("camera", "fuel") and any(
                i["kind"] == back["kind"] and i.get("cam") == back.get("cam") and i.get("st") == back.get("st") for i in rest):
            raise ValueError("there is a newer edit of the same thing: remove that first")
        if len(rest) >= MAX_ITEMS:
            raise ValueError("%d edits is the most: remove one first" % MAX_ITEMS)
        back, _warn = check_item(world, back, doc, course)
        _self_test(world, dict(doc, items=rest + [dict(back, rev=doc["rev"] + 1)]), course)
    return _commit(folder, copy.deepcopy(doc), "redo" if row["op"] == "undo" else "undo", row["id"], copy.deepcopy(cur), back, now, of=row["rev"])


# ----------------------------------------------------------------------------------------------- the editor page
_MAP = {"key": None, "raw": b""}


def map_json(world):
    """The plain map for the editor's canvas, as JSON bytes (one per loaded world)."""
    if _MAP["key"] is not world:
        doc = {"roads": [[r["id"], r["c"], r.get("sp") or 0, 1 if r.get("ow") else 0, W.road_label(r),
                          [c for p in r["pts"] for c in (p[0], p[1])]] for r in world.roads if len(r["pts"]) > 1],
               "places": [[p["name"], p["kind"], p["x"], p["z"]] for p in world.places],
               "stops": [[p["id"], p.get("label") or p.get("kind") or "", p["x"], p["z"]] for p in world.pois],
               "fuel": [{k: f.get(k) for k in ("id", "name", "x", "z")} for f in world.fuel],
               "cams": [{k: c.get(k) for k in ("id", "x", "z", "limit", "dir", "village", "road")} for c in world.cameras],
               "playable": world.playable, "attribution": world.attribution}
        _MAP.update(raw=json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), key=world)
    return _MAP["raw"]


def state(folder, cfg, world, rules_mod):
    """Everything the page shows besides the map itself."""
    doc, why = load(folder)
    items = []
    w = EditedWorld(world, doc)
    for i in doc["items"]:
        row = dict(i, what=label(i))
        if "parts" in i:
            row["lines"] = [ln for ln in (line_of(w.base, p) for p in i["parts"]) if ln]
        items.append(row)
    try:
        on = [str(c["id"]) for c in rules_mod.active_cameras(w.base, cfg)]
    except Exception:                      # noqa: BLE001 - only a colour on the page
        on = None
    return {"rev": doc["rev"], "enabled": enabled(cfg), "items": items, "watched": on, "icons": ICON_NAMES,
            "problem": "map_edits.json and its copy cannot be read. Nothing can be saved until a good one is back."
                       if why == "BROKEN" else why,
            "stale": sorted(set(w.skipped)),
            "history": [{k: h.get(k) for k in ("rev", "t", "op", "what", "of", "undone")} for h in reversed(doc["history"])]}


def admin(career, body, now=None):
    """One POST of the page: {"action": section | road | save | remove | undo, "rev", ...} -> the answer. career = the
    evo_career module: its folder, lock, config, world and rules. ValueError = a plain reason for the owner."""
    now = time.time() if now is None else now
    cfg, act = career.config(), body.get("action")
    world, R = career.rp_world(cfg), career._rp_mod()
    if world is None or isinstance(world, dict):
        raise ValueError("the map file is not here (eifel_world.json next to evo_career.py)")
    if act == "section":
        a, b = _pair(body.get("a"), "click the start on the map"), _pair(body.get("b"), "click the end on the map")
        parts, m, warn = section(world, a, b)
        return {"ok": True, "parts": parts, "lines": [line_of(world, p) for p in parts], "m": round(m), "warn": [warn] if warn else []}
    if act == "road":
        a = _pair(body.get("a"), "click a road")
        parts = road_at(world, a[0], a[1])
        loc = locate(world, parts[0])
        return {"ok": True, "parts": parts, "lines": [line_of(world, parts[0])], "m": round(world.road_length(loc[0])), "warn": []}
    rev = body.get("rev")
    if act not in ("save", "remove", "undo") or isinstance(rev, bool) or not isinstance(rev, int):
        raise ValueError("unknown action")
    try:
        course = R.course_for(world, R.rules(cfg, career.local_day(now)))
    except Exception:                      # noqa: BLE001 - no roleplay rules here: no course to protect
        course = None
    warn = []
    with career.locked():
        if act == "save":
            row, warn = save(career.HERE, world, body.get("item"), rev, now, course)
        elif act == "remove":
            row = remove(career.HERE, str(body.get("id") or ""), rev, now)
        else:
            of = body.get("of")
            if of is not None and (isinstance(of, bool) or not isinstance(of, int)):
                raise ValueError("unknown change")
            row = undo(career.HERE, world, rev, now, of, course)
        with open(career._dirty_path(), "a", encoding="utf-8"):
            pass                           # the board exports the edits within a minute
    return {"ok": True, "rev": row["rev"], "id": row["id"], "message": {"add": "Saved", "change": "Saved", "remove": "Removed",
            "undo": "Undone", "redo": "Put back"}[row["op"]] + ": " + row["what"], "warn": warn}


# ----------------------------------------------------------------------------------------------- the app's copy
class Client:
    """The app side: asks the website for the edits every few minutes on a thread, keeps the last good ones in a file
    and builds the edited world there too. poll(now) -> (world, rev) when there is a new one for the main thread."""
    EVERY_S, RETRY_S, SMALL = 300.0, 120.0, 2_000_000

    def __init__(self, url, path, rules_mod, bg, opener=None, ua="ChilledDVS-EVO-Drift"):
        self.url, self.path, self.R, self.bg, self.ua = url, path, rules_mod, bg, ua
        if opener is None:
            import urllib.request
            opener = urllib.request.urlopen
        self.opener = opener
        self.doc, self.etag, self.next_at, self.busy = dict(EMPTY), "", 0.0, False
        self.sig, self.ready, self.base, self.world = None, None, None, None
        self.look_at = 0.0
        try:
            with open(path, encoding="utf-8") as f:
                self.doc = clean_doc(json.load(f))[0]
        except (OSError, ValueError, TypeError, RecursionError):
            pass

    def poll(self, base, now):
        got, self.ready = self.ready, None
        if not self.busy and base is not None and now >= self.look_at:
            self.look_at = now + 5.0
            ask = bool(self.url) and now >= self.next_at
            if ask or base is not self.base or self.sig != signature(self.doc, now):
                self.busy = True
                self.bg(lambda: self._work(base, now, ask))
        return got

    def _work(self, base, now, ask):
        try:
            if ask:
                self.next_at = now + (self.EVERY_S if self._fetch() else self.RETRY_S)
            sig = signature(self.doc, now)
            if base is not self.base or sig != self.sig:
                w = apply(base, self.doc, now, self.R, self.world)
                w._ensure_graph()          # here, not at the first GPS line
                self.base, self.sig, self.world = base, sig, w
                self.ready = (w, self.doc["rev"])
        except Exception:                  # noqa: BLE001 - the driver keeps the map that works
            self.next_at = now + self.RETRY_S
        finally:
            self.busy = False

    def _fetch(self):
        import urllib.error
        import urllib.request
        h = {"User-Agent": self.ua, "Accept": "application/json"}
        if self.etag:
            h["If-None-Match"] = self.etag
        try:
            with self.opener(urllib.request.Request(self.url, headers=h), timeout=15) as r:
                raw, etag = r.read(self.SMALL + 1), r.headers.get("ETag") or ""
        except urllib.error.HTTPError as e:
            return e.code == 304
        except (OSError, ValueError):
            return False
        if len(raw) > self.SMALL:
            return False
        try:
            self.doc = clean_doc(json.loads(raw.decode("utf-8")))[0]
        except (ValueError, TypeError, RecursionError):
            return False                   # nonsense: keep the last good edits
        self.etag = etag
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(public_doc(self.doc), f)
            os.replace(self.path + ".tmp", self.path)
        except OSError:
            pass
        return True
