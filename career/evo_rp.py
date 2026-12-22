"""EVO Roleplay 6.1 rules (2026-12-19, 6.1 2026-12-20): jobs, pay, speed cameras, fines, licence points, wanted level,
virtual fuel, police checks and map driven, for the AC EVO Eifel free roam.

Pure and deterministic: no Tk, no network, no clock reads (every time is passed in), stdlib only. Shared by the drift
app (evo_rp_app.py), the career engine (evo_career.py) and the website (bust checks): copy it next to each of them.

CONFIG
  Every number comes from `cfg` = the career config's "roleplay" block (the whole career config works too: its
  "roleplay" key is taken). rules(cfg, day) = DEFAULTS <- block <- every dated "changes" row with from <= day, merged
  per key like the career's contracts block. EVERY "enabled" FLAG IN DEFAULTS IS False: nothing runs until
  career_config.json switches it on ("roleplay": {"enabled": true, "jobs": {"enabled": true}, ...}). The numbers in
  DEFAULTS are the proposal waiting for the owner (PROPOSED_ROLEPLAY.json has the same numbers with a "why" per block).

WORLD
  `world` = an evo_world.World (design 3.1) or the raw eifel_world.json dict. Only these are used: roads, places,
  fuel, pois, cameras, playable_estimate (as attributes, or keys of the dict, or of world.data / world.raw), plus
  world.route(from_xz, to_xz) -> Route with length_m (optional: without it a job's km = straight line x road_factor)
  and world.limit_at(x, z, heading) -> int|None (optional: speeding checks need it). evo_world is never imported here.

THE PLAYABLE GAME MAP (2026-12-20 (6.1): jobs, the licence course and the cameras keep to roads players drove)
  The OSM map has roads the game does not have (or keeps closed). The world file's BAKED data["game_cells"]
  (50 m cells where cars really drove in EVO) decide what is reachable, never the cells an app learned
  while driving (World.set_game_cells): the career server builds every job and the course from its own copy of the same
  file, so app and server must see the same cells. No baked cells = every road counts (as in 6.0).
  on_driven_road(world, x, z) -> bool    the point is within DRIVEN_TOL_M of a driven cell (own cell or the edge of a
      neighbour). Jobs, the course and the cameras also want "deep" road: driven DEEP_M along the road both ways, so a
      stop never sits on the first metres of an undriven side street or just in front of a barrier.
  active_cameras(world, cfg) -> [camera]  the cameras the app watches and draws (cameras.active rules): on deep
      driven road, at most max_per_village_road per village and road, max_per_village per village, min_gap_m apart,
      village entries (limit drops from >= 70 to 50) and B/L roads first. The career still takes a fine from ANY camera
      of its world, so 6.0 apps (all cameras) keep working.
  Jobs plan 2 (PLAN_VERSION): only reachable stops (pois/villages moved to the nearest deep driven road within snap_m;
      classes 1-6, no service roads). make_jobs offers plan 2; job_by_id takes plan 2 first, then plan 1 (the stops of
      the 6.0 apps, which cannot change). Same id format; the check of a plan 2 id is salted, so an id always names
      the plan it came from (job["plan"]).
  place_spot(world, x, z, reach_m) -> (x, z) | None   (2026-12-20, 6.1 review) a place / poi / fuel station beside
      driven road: itself on driven road, else the nearest stop spot within reach_m (where the GPS goes), else None.
  warm(world, cfg)   builds the caches above (road index, driven road chains, stop spots, cameras, course) on the
      caller's thread: the app's world loader, so the first CameraWatch never builds them on the Tk thread.

HEADINGS AND SAMPLES
  A telemetry sample is (t, x, z, speed_kmh, heading, fuel) or a dict with those keys (t in seconds, any clock that
  only goes forward; x east, z south in game metres). heading = travel direction in the map plane, radians, with
  direction vector (cos h, sin h) in (x, z), i.e. atan2(vz, vx). From the game: heading_from_game(physics @208) or,
  when moving > 5 km/h, heading_from_velocity(vx, vz). Camera direction checks use the movement between samples
  first, so a wrong heading convention does not give false fines. fuel = the VIRTUAL tank's litres (FuelTank), or None.

ENGINE CONTRACT (server side money; needs no app state)
  driver_key_for(private_key) -> 16 hex chars. The server hands this to the app (never a Steam ID); "" = one shared
      board for everybody.
  make_jobs(world, cfg, day, driver_key, routes=True) -> [job]
      day = "YYYY-MM-DD" (the career's local day). Same inputs -> same jobs, in the same order. [] while
      roleplay.enabled or jobs.enabled is off. Convoy jobs ignore driver_key: every driver gets the same convoy ids.
      routes=False skips routing (km = straight line x road_factor): fast, for a quick board. Plan 2 (6.1).
  job = {"id", "kind" delivery|taxi|convoy, "day", "index", "cargo", "title", "line", "pickup": stop, "drops": [stop],
         "route_km", "route_src" "road"|"line", "base_pay", "time_limit_s", "night", "passengers", "shared", "plan"}
      stop = {"id", "kind", "label", "village", "x", "z"} (x, z = a point ON a road; a stop is reached by standing
      still there, see JobRun)
  parse_job_id(job_id) -> {"day", "kind", "index", "check"} | None        e.g. "rp1-20261219-D03-7f2a"
      D = delivery, T = taxi, C = convoy; check = 4 hex of the job's stops, so a changed world/config is detected.
  job_by_id(world, cfg, job_id, driver_key, routes=True) -> job | None
      None = malformed id, roleplay/jobs off, index not offered that day, or the stops no longer match the check.
      Only that one job is routed (stop selection for the day is cheap and has no routing in it). Plan 2, then plan 1.
  pay_for(job, result, cfg) -> int euros (0 unless result["status"] is "done" or absent)
  pay_breakdown(job, result, cfg) -> {"base", "time_bonus", "stars", "chain", "convoy", "total", "pcts": {...}}
      result = {"status": "done", "secs", "km", "stars" (taxi 1-5), "chain": n jobs chained right before this one
      (chain_count), "convoy_finishers": n drivers who finished the same convoy id + code (convoy_finishers)}.
      The engine fills chain/convoy_finishers from its own ledger: client claims never decide money.
  check_result(job, result, cfg) -> (ok, why)   plausibility: average speed, time limit, km driven, stars range.
  job_open(job, epoch, cfg, slack_s=0) -> bool   taxi day fares 06:00-20:00, night fares 20:00-06:00 Brussels time.
  chain_count(done [(t_start, t_end)], t_start, cfg); convoy_finishers(done_times, t_mine, cfg); daily cap: jobs.daily_cap.
  fine_for(over_kmh, cfg) -> (money, points); fine_info(over, cfg) -> {"money", "points", "wanted", "over"}
  wanted_level(fines [{"t", "over"} or {"t", "wanted"}], now, cfg, since=None) -> 0..3
  Licence.from_events([{"day", "kind": "fine"|"bust"|"course", "points"}], cfg, today) -> points / suspended
  fuel_cost(litres, cfg) -> int euros; tow_offer(cfg) -> (fee, litres); find_station(world, station_id)
  bust_amounts(stars, cfg) -> {"fine", "points", "officer_pay"}; bust_allowed(busts_today, same_target_today, cfg)
  pullover_check(officer_track, target_track, cfg) -> (ok, why)   (the box re-checks busts with this)
  course_for(world, cfg) -> course | None; check_course(course, result, cfg) -> (ok, why)
      config checkpoints win; else an automatic loop on deep driven road (6.1: never undriven road; the course village,
      else the towns, else the places with the most driven road nearby; None when no place has driven road around it)
  map_pct(cells, counted) -> float; map_tier(pct, cfg) -> dict; tiers_reached(pct, cfg) -> [tier]

APP SIDE (state machines fed with samples; each feed()/visit() returns small event dicts, never raises on odd input)
  run = JobRun(job, cfg, t0=now, world=world); run.feed(t, x, z, kmh, heading, fuel=tank.litres) -> events;
      run.tick(t) without telemetry; run.cancel(t); run.result() -> job_action(job, result, group) = rp_job payload
  cams = CameraWatch(world, cfg); cams.feed(t, x, z, kmh, heading) -> fine events (send each as rp_fine);
      cams.ahead(x, z, heading) -> camera warning; cams.average_status(t) -> running average checks
      (6.1: only active_cameras(world, cfg), see THE PLAYABLE GAME MAP)
  tank = FuelTank.from_dict(saved, cfg); tank.set_car(name); tank.read(game_litres, game_fraction);
      station_near(world, x, z, kmh, cfg) -> station for rp_fuel; tank.quote(l) / tank.add(l) after the career paid
  duty = PoliceDuty(cfg); duty.request(on, suspended, wanted, xp); duty.check(...) each status update
  cells = CellTracker(counted_cells(world), mine=cells_from_server); cells.visit(x, z); cells.take(200)
      (6.1: cells.held(taken, t) after the website took them; cells.confirm(...) / cells.release(...) by the career)
  run.gap() / CourseRun.gap(): a telemetry break that is no drive (6.1: the game left the Eifel free roam and came back)
  course = course_for(world, cfg); CourseRun(course, cfg, t0, world).feed(...) -> result() = rp_course payload

All texts here are our own (cargo, passengers, flavour lines); stops are labelled by kind + village only, never by a
business name. Map data (c) OpenStreetMap contributors, ODbL (the world file).
"""
import calendar
import copy
from array import array
import datetime
import hashlib
import json
import math

VERSION = "6.1"
ID_PREFIX = "rp1"
KIND_CODE = {"delivery": "D", "taxi": "T", "convoy": "C"}
CODE_KIND = {v: k for k, v in KIND_CODE.items()}
GROUP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"        # no 0/O, 1/I: codes are read out on voice chat
CELL_M = 50.0
# 2026-12-20 (6.1) the playable game map (see the module doc). Numbers from the real world (722 baked cells, 27 places
# where a driven road runs on into undriven road for >= 150 m), road points every 5 m: a point within 10 m of a
# driven cell takes back 84 of the 126 points of driven stretches that fall just outside their cells (probably
# where the OSM line and the driven line differ a little) and lets through 63 of the 486 points up to 100 m past
# a driven road's end, none more than 30 m past it. The rule "within one cell and the road piece is known"
# (World.piece_known) took 339 of those 486, up to 100 m past the end: too loose.
DRIVEN_TOL_M = 10.0
DEEP_M = 50.0                     # stops / checkpoints / cameras: driven road this far along the road, both ways
DEEP_STEP_M = 5.0                 # road sampling step for the above
STOP_CLASSES = (1, 2, 3, 4, 5, 6)  # plan 2 stops: public streets, not service roads / living streets / tracks
PLAN_VERSION = 2                  # jobs plan of this module; job_by_id also takes plan 1 (6.0 apps)
# 2026-12-20 (6.1, review nit): plan 2 job ids follow from DRIVEN_TOL_M, DEEP_M, DEEP_STEP_M, STOP_CLASSES, the stop
# snapping (_stop_pool / _nearest_spot) and the baked game_cells of the world file. Change any of them = a new plan:
# bump PLAN_VERSION and keep 2 in job_by_id's list of plans, or the engine refuses every claim of the 6.1 apps
# ("that job is not on your board"). Engine, website and app copies of this file must change together.
PLACE_REACH_M = 60.0              # place_spot: a poi / fuel station this close to driven road counts (6.1 review)

# ------------------------------------------------------------------------------------------------ config
DEFAULTS = {
    "_note": "EVO Roleplay 6.0. Every enabled flag is false: nothing runs until career_config.json switches it on. "
             "The numbers are the proposal in PROPOSED_ROLEPLAY.json (waiting for the owner).",
    "enabled": False,
    "salt": "",                         # change to reshuffle every job board from that day on (use a dated change)
    "jobs": {
        "enabled": False,
        "per_day": {"delivery": 12, "taxi_day": 6, "taxi_night": 6, "convoy": 3},
        "daily_cap": 25,                # paid jobs per driver per day (engine)
        "accept_days": 2,               # a job id of today or yesterday is accepted (engine)
        "drops": [1, 3],                # deliveries: 1 to 3 drops
        "convoy_drops": [1, 2],
        "leg_km": {"delivery": [1.0, 4.5], "taxi": [1.5, 7.0], "convoy": [2.5, 8.0]},   # straight line per leg
        "road_factor": 1.5,             # straight line -> road km when there is no route (Eifel roads: 1.5-2x)
        "snap_m": 150,                  # a poi / village further than this from a road is never a stop
        "stop_radius_m": 25, "stop_kmh": 5, "stop_secs": 3,
        "time": {"base_s": 120, "kmh": 45, "per_stop_s": 45},
        "goto_pickup_s": 1200,          # delivery / convoy: reach the pickup within this, else abandoned
        "abandon_idle_s": 600,          # no telemetry for this long = abandoned (game closed)
        "teleport_m": 300,              # a jump this big within teleport_s fails the job
        "teleport_s": 2.0,
        "max_avg_kmh": 160,             # plausibility (engine): route km / secs
        "min_km_ratio": 0.6,            # km driven pickup->done must be at least this x route km
        "min_feed_ratio": 0.5,          # review 20/12: km the WEBSITE saw of the job (its position feed) >= this x route km
        "delivery": {"per_km": 90, "per_drop": 60},
        "taxi": {"per_km": 110, "start_fare": 0, "night_pct": 30, "patience_s": 600,
                 "stars_pct": [-20, -10, 0, 10, 25]},          # 1..5 stars: pay change (5 stars = 25 % tip)
        "convoy": {"per_km": 90, "per_drop": 60, "bonus_pct": 20, "window_min": 15, "min_finishers": 2,
                   "max_drivers": 3, "crew_bonus_pct": 10},     # design 5b: all finishers in one crew, on top
        "time_bonus": {"under_pct": 70, "bonus_pct": 10},      # done within 70 % of the time limit: +10 %
        "chain": {"gap_min": 15, "pct_per_job": 5, "max_pct": 25},      # gap = last drop -> next pickup
        "night": {"from_h": 20, "to_h": 6},                    # Europe/Brussels
        "speeding_tolerance_kmh": 20, "speeding_secs": 4.0,   # 22/12: normal quick driving is fine
        "comfort": {"accel": 5.0, "brake": 8.0, "lateral": 7.5, "min_kmh": 15, "debounce_s": 4.0,
                    "harsh_penalty": 4, "speeding_penalty": 5, "stars_at": [90, 75, 55, 35],
                    "sick_below": 30, "dirty_max_stars": 2},          # 20/12 taxi 2.0: sick passenger, dirty car
        "cargo_weights": {"food": 3, "pastries": 2, "medicine": 1, "flowers": 1, "groceries": 3, "parts": 2},
    },
    "cameras": {
        "enabled": False,
        "radius_m": 12, "min_dot": 0.5, "tolerance_kmh": 5, "rearm_m": 40,
        "average": {"enabled": False, "sections": [], "auto": 3, "min_km": 1.5, "max_km": 5.0, "min_limit": 70,
                    "gate_m": 20, "off_road_m": 60, "tolerance_kmh": 5, "max_minutes": 30},
        # 2026-12-20 (6.1) the cameras the app watches and draws (active_cameras): on driven road, thinned out;
        # 0 = no limit, driven_only false + all 0 = every camera of the world (as in 6.0)
        "active": {"driven_only": True, "max_per_village_road": 1, "max_per_village": 2, "min_gap_m": 300},
    },
    "fines": {
        "brackets": [  # km/h over the limit (after the tolerance let it through): money, licence points, wanted stars
            {"max_over": 10, "money": 40, "points": 0, "wanted": 0},
            {"max_over": 20, "money": 90, "points": 1, "wanted": 0},
            {"max_over": 30, "money": 180, "points": 1, "wanted": 0},
            {"max_over": 40, "money": 320, "points": 2, "wanted": 1},
            {"max_over": None, "money": 550, "points": 3, "wanted": 2},
        ],
    },
    "wanted": {"max": 3, "decay_min": 10, "repeat_fines": 3, "repeat_window_min": 15},
    "licence": {
        "enabled": False,
        "points": 12, "regen_per_clean_day": 1, "course_fee": 600, "course_restore": 6,
        "course": {"village": "", "checkpoints": [], "radius_m": 20, "limit_kmh": 50, "tolerance_kmh": 3,
                   "speeding_secs": 1.0, "max_events": 0, "time_limit_s": 600, "min_avg_kmh": 0,
                   "max_avg_kmh": 70},
    },
    "fuel": {
        "enabled": False,
        "price_per_l": 1.89, "station_radius_m": 25, "stop_kmh": 5, "tow_fee": 180, "tow_litres": 15,
        "default_tank_l": 60, "burn_multiplier": 1.0, "max_drop_l": 3.0, "max_refuel_l": 200,
    },
    "police": {
        "enabled": False,
        "min_xp": 300,                  # career XP (300 = rank "Local" in the 5.2 ranks)
        "pullover_m": 40, "near_m": 15, "stop_kmh": 10, "stop_secs": 5, "fresh_s": 5,
        "bust_fine": [300, 700, 1200],  # by wanted stars 1..3
        "bust_points": [0, 1, 2],
        "officer_pct": 50, "busts_per_day": 10, "same_target_per_day": 2,
    },
    "map": {
        "enabled": False,
        "tiers": [
            {"pct": 10, "pay": 500, "title": "Local"},
            {"pct": 25, "pay": 1500, "title": "Regular"},
            {"pct": 50, "pay": 4000, "title": "Pathfinder"},
            {"pct": 75, "pay": 8000, "title": "Road Scholar"},
            {"pct": 90, "pay": 15000, "title": "Eifel Atlas"},
        ],
    },
}


def block_of(cfg):
    """The roleplay block: cfg itself, or cfg["roleplay"] when cfg is the whole career config."""
    if isinstance(cfg, dict) and isinstance(cfg.get("roleplay"), dict):
        return cfg["roleplay"]
    if not isinstance(cfg, dict) or any(k in cfg for k in ("routes_total", "ranks", "shop", "contracts")):
        return {}                         # a career config without a roleplay block: everything stays off
    return cfg


def _merge(base, over):
    for k, v in over.items():
        if k in ("changes", "from") or str(k).startswith("_"):
            continue
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = copy.deepcopy(v)
    return base


class Rules(dict):
    """A merged rules dict (what rules() returns). Passing one back to any function here costs nothing; a different
    day re-merges from the raw block it remembers."""
    raw = None
    day = None


def rules(cfg=None, day=None):
    """DEFAULTS <- the roleplay block <- its dated changes with from <= day (all of them sorted by from). Lists are
    replaced whole, dicts merge per key. cfg = the raw block, the whole career config, or an earlier rules() result."""
    nj = cfg.get("newjobs") if isinstance(cfg, dict) else None      # -- newjobs -- its own top-level config key
    if isinstance(cfg, Rules):
        if day is None or day == cfg.day:
            return cfg
        cfg = cfg.raw
    blk = block_of(cfg)
    r = Rules(_merge(copy.deepcopy(DEFAULTS), blk))
    if day:
        rows = [x for x in (blk.get("changes") or []) if isinstance(x, dict) and str(x.get("from") or "9999") <= day]
        for row in sorted(rows, key=lambda x: str(x["from"])):
            _merge(r, row)
    if isinstance(nj, dict) and nj.get("enabled") is True:
        r["newjobs"] = nj               # -- newjobs -- switched off: as if it were not there
    r.raw, r.day = blk, day
    return r


def _on(r, part=None):
    return bool(r.get("enabled")) and (part is None or bool((r.get(part) or {}).get("enabled")))


def is_on(cfg, part=None, day=None):
    """roleplay.enabled (and the part's own switch, e.g. "jobs", "cameras", "licence", "fuel", "police", "map")."""
    return _on(rules(cfg, day), part)


# ------------------------------------------------------------------------------------------------ small helpers
def _num(v, default=0.0):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _h(*parts):
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12], 16)


def _dist(ax, az, bx, bz):
    return math.hypot(bx - ax, bz - az)


def _seg_closest(px, pz, ax, az, bx, bz):
    """(distance, u, qx, qz): closest point q = a + u (b - a) on segment a-b to p."""
    dx, dz = bx - ax, bz - az
    ll = dx * dx + dz * dz
    u = 0.0 if ll <= 1e-12 else max(0.0, min(1.0, ((px - ax) * dx + (pz - az) * dz) / ll))
    qx, qz = ax + u * dx, az + u * dz
    return math.hypot(px - qx, pz - qz), u, qx, qz


def _plen(pts):
    return sum(_dist(a[0], a[1], b[0], b[1]) for a, b in zip(pts, pts[1:]))


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def heading_from_game(h_game):
    """physics @208 -> our heading (travel direction atan2(dz, dx) = game heading + pi/2, fit 19/12)."""
    return _wrap(_num(h_game) + math.pi / 2)


def heading_from_velocity(vx, vz):
    return math.atan2(_num(vz), _num(vx))


def _sample(s):
    """(t, x, z, speed, heading|None, fuel|None) from a tuple/list or a dict."""
    if isinstance(s, dict):
        return (_num(s.get("t")), _num(s.get("x")), _num(s.get("z")), _num(s.get("speed", s.get("v"))),
                s.get("heading", s.get("h")), s.get("fuel"))
    s = list(s) + [None] * 6
    return _num(s[0]), _num(s[1]), _num(s[2]), _num(s[3]), s[4], s[5]


def cell_id(x, z, cell_m=CELL_M):
    """Same formula as evo_world.cell_id: "%d:%d" % (floor(x/50), floor(z/50))."""
    return "%d:%d" % (math.floor(x / cell_m), math.floor(z / cell_m))


# ------------------------------------------------------------------------------------------------ Brussels time
def _last_sunday_utc(year, month):
    last = calendar.monthrange(year, month)[1]
    d = datetime.date(year, month, last)
    d -= datetime.timedelta(days=(d.weekday() - 6) % 7)
    return calendar.timegm((d.year, d.month, d.day, 1, 0, 0))          # EU switch: 01:00 UTC


def brussels_offset_s(epoch):
    """CET/CEST without tzdata (zoneinfo has no data on a bare Windows Python): +2 h from the last Sunday of March
    01:00 UTC to the last Sunday of October 01:00 UTC, else +1 h."""
    y = (datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=_num(epoch))).year
    return 7200 if _last_sunday_utc(y, 3) <= epoch < _last_sunday_utc(y, 10) else 3600


def brussels_time(epoch):
    """(day "YYYY-MM-DD", hour float) in Europe/Brussels for a Unix time."""
    e = _num(epoch)
    t = datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=e + brussels_offset_s(e))
    return t.strftime("%Y-%m-%d"), t.hour + t.minute / 60.0 + t.second / 3600.0


def is_night(epoch, cfg=None):
    n = rules(cfg)["jobs"]["night"]
    hour = brussels_time(epoch)[1]
    a, b = _num(n.get("from_h"), 20), _num(n.get("to_h"), 6)
    return (hour >= a or hour < b) if a > b else (a <= hour < b)


# ------------------------------------------------------------------------------------------------ world access
def _w(world, key, default=None):
    if world is None:
        return default
    if isinstance(world, dict):
        v = world.get(key)
        return default if v is None else v
    v = getattr(world, key, None)
    if v is not None and not callable(v):
        return v
    for attr in ("data", "raw", "doc", "json", "world"):
        d = getattr(world, attr, None)
        if isinstance(d, dict) and d.get(key) is not None:
            return d[key]
    return default


def _box(world):
    """Playable estimate as (x0, x1, z0, z1), or None = everything counts."""
    pe = _w(world, "playable_estimate") or {}
    try:
        (x0, x1), (z0, z1) = pe["game_x"], pe["game_z"]
        return min(x0, x1), max(x0, x1), min(z0, z1), max(z0, z1)
    except (KeyError, TypeError, ValueError):
        return None


def _inside(box, x, z):
    return box is None or (box[0] <= x <= box[1] and box[2] <= z <= box[3])


_CACHE = {}          # id(world) -> (world, {}) : the world is kept so its id cannot be reused while cached


def _cache(world):
    k = id(world)
    hit = _CACHE.get(k)
    if hit is None or hit[0] is not world:
        if len(_CACHE) >= 4:
            try:                          # two threads (job board + telemetry) may race here: harmless
                _CACHE.pop(next(iter(_CACHE)))
            except (StopIteration, KeyError, RuntimeError):
                pass
        hit = _CACHE[k] = (world, {})
    return hit[1]


class _SegIndex:
    """Grid (200 m) of road segments for nearest-road-point lookups. Deterministic tie-break by segment order."""

    def __init__(self, roads, classes, cell=200.0):
        self.cell, self.grid, self.segs, self.segk = cell, {}, [], []
        for ri, r in enumerate(roads or []):
            if r.get("c") not in classes:
                continue
            pts = r.get("pts") or []
            for k, (a, b) in enumerate(zip(pts, pts[1:])):
                si = len(self.segs)
                self.segs.append((float(a[0]), float(a[1]), float(b[0]), float(b[1]), ri))
                self.segk.append(k)                 # 6.1: the segment's index within its road
                for gx in range(math.floor(min(a[0], b[0]) / cell), math.floor(max(a[0], b[0]) / cell) + 1):
                    for gz in range(math.floor(min(a[1], b[1]) / cell), math.floor(max(a[1], b[1]) / cell) + 1):
                        self.grid.setdefault((gx, gz), []).append(si)

    def nearest(self, x, z, max_d):
        n = max(1, math.ceil(max_d / self.cell))
        gx, gz = math.floor(x / self.cell), math.floor(z / self.cell)
        best = None
        for dx in range(-n, n + 1):
            for dz in range(-n, n + 1):
                for si in self.grid.get((gx + dx, gz + dz), ()):
                    ax, az, bx, bz, ri = self.segs[si]
                    d, _u, qx, qz = _seg_closest(x, z, ax, az, bx, bz)
                    if d <= max_d and (best is None or (d, si) < (best[0], best[1])):
                        best = (d, si, qx, qz, ri)
        return best


def _road_index(world):
    c = _cache(world)
    if "roads" not in c:
        c["roads"] = _SegIndex(_w(world, "roads", []), (1, 2, 3, 4, 5, 6, 7, 8))
    return c["roads"]


# ------------------------------------------------------------------------------------------------ the game map (6.1)
def _baked(world):
    """The driven cells BAKED into the world file (data["game_cells"] of a World, or of the raw dict) as a frozenset;
    empty = no data. Never World.game_cells / set_game_cells: an app may add what it learned while driving there."""
    data = world if isinstance(world, dict) else getattr(world, "data", None)
    raw = data.get("game_cells") if isinstance(data, dict) else None
    if not raw or not isinstance(raw, (list, tuple, set, frozenset)):
        return frozenset()
    c = _cache(world)
    hit = c.get("baked")
    if hit is None or hit[0] is not raw or hit[1] != len(raw):     # the list itself is kept: its id cannot be reused
        hit = c["baked"] = (raw, len(raw), frozenset(str(x) for x in raw))
    return hit[2]


def _cell_m(world):
    return _num(_w(world, "cell_m", CELL_M), CELL_M) or CELL_M


def _driven_test(cells, cm, tol=DRIVEN_TOL_M):
    """f(x, z) -> bool: within tol metres of one of `cells` (own cell, or a neighbour's edge / corner)."""
    tol2 = tol * tol
    floor = math.floor

    def f(x, z):
        ix, iz = floor(x / cm), floor(z / cm)
        if "%d:%d" % (ix, iz) in cells:
            return True
        fx, fz = x - ix * cm, z - iz * cm                 # 0..cm inside the own cell
        w_, e_, n_, s_ = fx <= tol, cm - fx <= tol, fz <= tol, cm - fz <= tol
        if not (w_ or e_ or n_ or s_):
            return False
        if (w_ and "%d:%d" % (ix - 1, iz) in cells) or (e_ and "%d:%d" % (ix + 1, iz) in cells) or \
                (n_ and "%d:%d" % (ix, iz - 1) in cells) or (s_ and "%d:%d" % (ix, iz + 1) in cells):
            return True
        for dx, ex in ((-1, fx), (1, cm - fx)):
            for dz, ez in ((-1, fz), (1, cm - fz)):
                if ex * ex + ez * ez <= tol2 and "%d:%d" % (ix + dx, iz + dz) in cells:
                    return True
        return False
    return f


def _driven(world):
    """on_driven_road bound to one world (None = no baked cells: every road counts)."""
    cells = _baked(world)
    if not cells:
        return None
    c = _cache(world)
    hit = c.get("driven")
    if hit is None or hit[0] is not cells:
        hit = c["driven"] = (cells, _driven_test(cells, _cell_m(world)))
    return hit[1]


def on_driven_road(world, x, z):
    """Contract 1 (6.1): is (x, z) on road players really drove? True within DRIVEN_TOL_M of a cell of the world's
    BAKED game_cells (own cell, or the edge of a neighbour cell); True for any point when the world has no baked
    cells; False for a point that is not a number. Cheap (a few set lookups), fine per frame. Only cells are checked:
    give it a road point (a stop, a checkpoint, a snapped position)."""
    f = _driven(world)
    if f is None:
        return True
    x, z = _num(x, None), _num(z, None)
    if x is None or z is None:
        return False
    return f(x, z)


def _nodes(r):
    pts = r.get("pts") or []
    ns = r.get("n")
    if isinstance(ns, list) and len(ns) == len(pts):
        return ns
    return [(round(_num(p[0]), 1), round(_num(p[1]), 1)) for p in pts]      # hand-made worlds: equal points connect


def _net(world):
    """The roads near the baked cells (their box + 200 m) as chains: ways joined end to end where exactly two of
    them meet (an OSM way split, not a junction), so "along the road" runs on through way splits and stops at
    junctions and dead ends. Each chain is sampled every DEEP_STEP_M with on_driven_road. Cached per world and cell
    set; None without baked cells. {"chains": [chain], "where": {road index: (chain, first point, +1|-1, n points)}}
    chain = {"cum", "segri", "sx", "sz", "sseg", "bad" (prefix count of undriven samples)}, compact arrays."""
    cells = _baked(world)
    if not cells:
        return None
    c = _cache(world)
    hit = c.get("net")
    if hit is not None and hit[0] is cells:
        return hit[1]
    cm = _cell_m(world)
    ix, iz = [], []
    for s in cells:
        try:
            a, b = s.split(":")
            ix.append(int(a))
            iz.append(int(b))
        except ValueError:
            continue
    roads = _w(world, "roads", []) or []
    region = []
    if ix:
        x0, x1 = min(ix) * cm - 200.0, (max(ix) + 1) * cm + 200.0
        z0, z1 = min(iz) * cm - 200.0, (max(iz) + 1) * cm + 200.0
        for ri, r in enumerate(roads):
            pts = r.get("pts") or []
            if len(pts) < 2:
                continue
            xs, zs = [p[0] for p in pts], [p[1] for p in pts]
            if max(xs) >= x0 and min(xs) <= x1 and max(zs) >= z0 and min(zs) <= z1:
                region.append(ri)
    nodes, deg, ends = {}, {}, {}
    for ri in region:
        ns = nodes[ri] = _nodes(roads[ri])
        last = len(ns) - 1
        for k, nd in enumerate(ns):
            deg[nd] = deg.get(nd, 0) + (1 if k == 0 or k == last else 2)
        ends.setdefault(ns[0], []).append(ri)
        ends.setdefault(ns[-1], []).append(ri)

    def other(nd, cur):
        lst = ends.get(nd) or ()
        if deg.get(nd) != 2 or len(lst) != 2:
            return None
        o = lst[1] if lst[0] == cur else lst[0] if lst[1] == cur else None
        return None if o is None or o == cur else o

    driven = _driven(world)
    chains, where, used = [], {}, set()
    for ri0 in region:
        if ri0 in used:
            continue
        used.add(ri0)
        seq = [(ri0, 1)]
        while True:                                        # on at the end ...
            ri, d = seq[-1]
            nd = nodes[ri][-1] if d > 0 else nodes[ri][0]
            o = other(nd, ri)
            if o is None or o in used:
                break
            used.add(o)
            seq.append((o, 1 if nodes[o][0] == nd else -1))
        while True:                                        # ... and back at the start
            ri, d = seq[0]
            nd = nodes[ri][0] if d > 0 else nodes[ri][-1]
            o = other(nd, ri)
            if o is None or o in used:
                break
            used.add(o)
            seq.insert(0, (o, 1 if nodes[o][-1] == nd else -1))
        pts, segri = [], []
        for ri, d in seq:
            rp = roads[ri]["pts"] if d > 0 else roads[ri]["pts"][::-1]
            first = len(pts) - 1 if pts else 0
            where[ri] = (len(chains), first, d, len(rp))
            for p in (rp[1:] if pts else rp):
                if pts:
                    segri.append(ri)
                pts.append((_num(p[0]), _num(p[1])))
        cum = [0.0]
        for (ax, az), (bx, bz) in zip(pts, pts[1:]):
            cum.append(cum[-1] + math.hypot(bx - ax, bz - az))
        sx, sz, sseg, bad = array("d"), array("d"), array("i"), array("i", [0])
        i, n_seg, s = 0, len(pts) - 1, 0.0
        while n_seg > 0 and s <= cum[-1] + 1e-9:
            while i < n_seg - 1 and cum[i + 1] < s:
                i += 1
            seg = cum[i + 1] - cum[i]
            u = 0.0 if seg <= 0 else max(0.0, min(1.0, (s - cum[i]) / seg))
            x = pts[i][0] + u * (pts[i + 1][0] - pts[i][0])
            z = pts[i][1] + u * (pts[i + 1][1] - pts[i][1])
            sx.append(x)
            sz.append(z)
            sseg.append(i)
            bad.append(bad[-1] + (0 if driven(x, z) else 1))
            s = len(sx) * DEEP_STEP_M
        chains.append({"cum": array("d", cum), "segri": array("i", segri), "sx": sx, "sz": sz, "sseg": sseg,
                       "bad": bad})
    net = {"chains": chains, "where": where}
    c["net"] = (cells, net)
    return net


def _deep_span(ch, s0, s1):
    """No undriven sample in chain positions [s0, s1] (metres, clipped to the chain)."""
    n = len(ch["sx"])
    if not n:
        return False
    a = max(0, int(math.floor(s0 / DEEP_STEP_M)))
    b = min(n - 1, int(math.ceil(s1 / DEEP_STEP_M)))
    return a <= b and ch["bad"][b + 1] - ch["bad"][a] == 0


def _deep_at(world, ri, k, u=0.0):
    """Is road ri at point k (+ u of segment k) on deep driven road: driven DEEP_M along the road both ways (through
    way splits, clipped at junctions and dead ends)? True without baked cells. False for a road outside the cells'
    box."""
    net = _net(world)
    if net is None:
        return True
    hit = net["where"].get(ri)
    if hit is None:
        return False
    ch_i, first, d, n = hit
    ch = net["chains"][ch_i]
    i0 = first + (k if d > 0 else n - 1 - k)
    s = ch["cum"][i0]
    if u > 0 and 0 <= k < n - 1:
        i1 = first + (k + 1 if d > 0 else n - 2 - k)
        s += u * (ch["cum"][i1] - ch["cum"][i0])
    return _deep_span(ch, s - DEEP_M, s + DEEP_M)


def _deep_xz(world, x, z, max_d=15.0):
    """_deep_at for the road point nearest to (x, z) (classes 1-8, within max_d); False when no road is that near."""
    if _driven(world) is None:
        return True
    idx = _road_index(world)
    hit = idx.nearest(_num(x), _num(z), max_d)
    if not hit:
        return False
    ax, az, bx, bz, ri = idx.segs[hit[1]]
    u = _seg_closest(_num(x), _num(z), ax, az, bx, bz)[1]
    return _deep_at(world, ri, idx.segk[hit[1]], u)


def _stop_spots(world):
    """Plan 2 stop spots: every DEEP_STEP_M of deep driven road of STOP_CLASSES, in a 50 m grid of (x, z).
    None without baked cells."""
    net = _net(world)
    if net is None:
        return None
    c = _cache(world)
    hit = c.get("spots")
    if hit is not None and hit[0] is net:
        return hit[1]
    roads, grid = _w(world, "roads", []) or [], {}
    w = int(round(DEEP_M / DEEP_STEP_M))
    for ch in net["chains"]:
        n, bad = len(ch["sx"]), ch["bad"]
        for k in range(n):
            if bad[min(n, k + w + 1)] - bad[max(0, k - w)]:
                continue
            if roads[ch["segri"][ch["sseg"][k]]].get("c") not in STOP_CLASSES:
                continue
            x, z = ch["sx"][k], ch["sz"][k]
            grid.setdefault((math.floor(x / 50.0), math.floor(z / 50.0)), []).append((x, z))
    c["spots"] = (net, grid)
    return grid


def _nearest_spot(grid, x, z, max_d):
    """(d, x, z) of the nearest spot within max_d (ties: smaller x, then z), else None."""
    n = max(1, int(math.ceil(max_d / 50.0)))
    gx, gz = math.floor(x / 50.0), math.floor(z / 50.0)
    best = None
    for dx in range(-n, n + 1):
        for dz in range(-n, n + 1):
            for sx, sz in grid.get((gx + dx, gz + dz), ()):
                d = math.hypot(sx - x, sz - z)
                if d <= max_d and (best is None or (d, sx, sz) < best):
                    best = (d, sx, sz)
    return best


def place_spot(world, x, z, reach_m=PLACE_REACH_M):
    """2026-12-20 (6.1, review: on_driven_road was asked about raw place centres, pois and fuel stations, and dropped
    every one more than 10 m off a driven cell): (x, z) itself when it is on driven road (or the world has no baked
    cells: every road counts), else the nearest stop spot (deep driven road of STOP_CLASSES, the plan 2 stop points)
    within reach_m of it, else None. The spot is where the GPS should go: a road point players really drove."""
    x, z = _num(x, None), _num(z, None)
    if x is None or z is None:
        return None
    if on_driven_road(world, x, z):
        return (x, z)
    grid = _stop_spots(world)
    hit = _nearest_spot(grid, x, z, max(1.0, _num(reach_m, PLACE_REACH_M))) if grid else None
    return (hit[1], hit[2]) if hit else None


def warm(world, cfg=None):
    """2026-12-20 (6.1, review: the first CameraWatch on the real world built the road chains on the app's Tk thread,
    ~0.5 s): build now, on the caller's thread (the app's world loader), what a first CameraWatch, course_for, job
    board and place_spot need: the road index, the driven road chains, the stop spots, the watched cameras and the
    licence course for cfg. The same caches the first use would fill, so every result is the same; only earlier."""
    _road_index(world)
    _net(world)
    _stop_spots(world)
    active_cameras(world, cfg)
    course_for(world, cfg)
    return True


# ------------------------------------------------------------------------------------------------ job texts (our own)
CARGO = {
    "food": {"name": "Hot meals", "from": ("restaurant", "snack bar", "pub", "bar", "cafe"),
             "to": ("hotel", "guest house", "place", "attraction"),
             "lines": ("Dinner orders, still warm. Smooth on the brakes.",
                       "A stack of lunch boxes for people who forgot theirs.",
                       "Soup in the boot. Corners are the enemy.")},
    "pastries": {"name": "Fresh pastries", "from": ("bakery", "cafe"),
                 "to": ("hotel", "guest house", "cafe", "restaurant", "place"),
                 "lines": ("Trays of morning pastries. Nobody wants a squashed one.",
                           "Bread rolls for the breakfast tables.",
                           "Cake boxes stacked two high. Drive like it matters.")},
    "medicine": {"name": "Pharmacy order", "from": ("pharmacy",), "to": ("place", "hotel", "guest house"),
                 "lines": ("Prescriptions for patients who cannot drive themselves.",
                           "A cool box with medicine. Quick, but keep it steady.")},
    "flowers": {"name": "Flowers", "from": ("florist", "shop"),
                "to": ("place", "hotel", "restaurant", "guest house"),
                "lines": ("Bouquets for a birthday party.", "Table flowers for a wedding dinner.",
                          "Plants in pots, sliding around if you let them.")},
    "groceries": {"name": "Groceries", "from": ("supermarket", "shop", "corner shop", "drinks shop", "butcher"),
                  "to": ("place", "hotel", "guest house", "restaurant", "snack bar"),
                  "lines": ("Weekly shopping for a few households.", "Crates of drinks for the weekend.",
                            "Fresh produce for a busy kitchen.")},
    "parts": {"name": "Car parts", "from": ("parts shop", "garage", "car dealer"),
              "to": ("garage", "car wash", "car dealer", "place"),
              "lines": ("Brake pads and a gearbox mount, needed yesterday.",
                        "A set of wheels for a car stuck on a lift.",
                        "Filters, oil and a box of bolts for the workshop.")},
}
CONVOY_CARGO = {
    "fair": {"name": "Village fair gear", "lines": ("Tents, benches and a sound system for the village fair.",)},
    "tyres": {"name": "Tyre stack", "lines": ("A full load of tyres for a track day. Stay together.",)},
    "timber": {"name": "Timber", "lines": ("Cut timber for a barn repair. Slow and steady as a group.",)},
    "stage": {"name": "Stage parts", "lines": ("Lights and stage parts for an open-air concert.",)},
}
CONVOY_FROM = ("garage", "parts shop", "supermarket", "shop", "attraction", "car dealer", "place")
TAXI_FROM = ("place", "hotel", "guest house", "restaurant", "pub", "bar", "cafe", "attraction", "viewpoint", "museum")
TAXI_LINES_DAY = (
    "A hiker with muddy boots who missed the last bus.",
    "A track-day fan who talks about lap times the whole way.",
    "A couple on a weekend trip, two suitcases in the boot.",
    "A mechanic whose own car is still on the lift.",
    "A photographer chasing the light over the hills.",
    "A grandmother visiting family, in no hurry at all.",
)
TAXI_LINES_NIGHT = (
    "Last guests leaving the pub. Please, no hard braking.",
    "A chef going home after closing time.",
    "A nurse after a late shift, half asleep in the back.",
    "Two friends after a long dinner, singing quietly.",
    "A musician with a guitar case after a village gig.",
)


# ------------------------------------------------------------------------------------------------ job generation
def driver_key_for(private_key):
    """The jobs key of one driver, from the career's private_key(steam id): a hash the server can give the app."""
    return hashlib.sha256(("evo-rp-jobs:" + str(private_key or "")).encode("utf-8")).hexdigest()[:16]


def _stop_pool(world, snap_m, plan=1):
    """Every possible stop: pois and villages inside the playable estimate, moved onto a road within snap_m. Sorted by
    id. Cached per world.
    plan 1 (6.0, unchanged: the 6.0 apps still build their boards with it): the nearest road point, classes 1-8.
    plan 2 (6.1): the nearest DEEP driven road point of a public street (STOP_CLASSES), sampled every DEEP_STEP_M, so
    every stop is reachable in the game (a poi on a closed side street gets the driven street next to it, a poi with
    no driven street within snap_m is no stop). Without baked cells the plan 1 stops."""
    c = _cache(world)
    spots = _stop_spots(world) if plan >= 2 else None
    if plan >= 2 and spots is None:
        plan = 1
    key = ("stops", float(snap_m)) if plan < 2 else ("stops2", float(snap_m), _baked(world))
    if key in c:
        return c[key]
    box, idx, out = _box(world), _road_index(world), []

    def snap(x, z):
        if spots is None:
            hit = idx.nearest(x, z, snap_m)
            return (hit[2], hit[3]) if hit else None
        hit = _nearest_spot(spots, x, z, snap_m)
        return (hit[1], hit[2]) if hit else None
    for p in _w(world, "pois", []) or []:
        x, z = _num(p.get("x"), None), _num(p.get("z"), None)
        if x is None or z is None or not _inside(box, x, z) or not p.get("id"):
            continue
        hit = snap(x, z)
        if not hit or not _inside(box, hit[0], hit[1]):
            continue
        kind = str(p.get("kind") or "place")
        village = str(p.get("village") or "")
        label = str(p.get("label") or (kind.capitalize() + (" in " + village if village else "")))
        out.append({"id": str(p["id"]), "kind": kind, "label": label, "village": village,
                    "x": round(hit[0], 1), "z": round(hit[1], 1)})
    for p in _w(world, "places", []) or []:
        x, z = _num(p.get("x"), None), _num(p.get("z"), None)
        name = str(p.get("name") or "")
        if x is None or z is None or not name or not _inside(box, x, z):
            continue
        hit = snap(x, z)
        if not hit or not _inside(box, hit[0], hit[1]):
            continue
        out.append({"id": "V:" + name, "kind": "place", "label": name + " centre", "village": name,
                    "x": round(hit[0], 1), "z": round(hit[1], 1)})
    out.sort(key=lambda s: s["id"])
    seen, uniq = set(), []
    for s in out:
        if s["id"] not in seen:
            seen.add(s["id"])
            uniq.append(s)
    c[key] = uniq
    return uniq


def _ranked(cands, *seed):
    return sorted(cands, key=lambda s: (_h(*seed, s["id"]), s["id"]))


def _pick_weighted(weights, *seed):
    items = [(k, _int(w)) for k, w in sorted(weights.items()) if _int(w) > 0]
    if not items:
        return None
    x = _h(*seed) % sum(w for _k, w in items)
    for k, w in items:
        if x < w:
            return k
        x -= w
    return items[-1][0]


def _pick_next(pool, prev, kinds, leg, used, *seed):
    """The next stop after `prev`: kind in kinds, straight-line distance within leg [lo, hi] km, not used yet.
    Falls back to any kind, then to the nearest unused stop at least 300 m away."""
    lo, hi = leg[0] * 1000.0, leg[1] * 1000.0
    free = [s for s in pool if s["id"] not in used]

    def d(s):
        return _dist(prev["x"], prev["z"], s["x"], s["z"])

    for group in ([s for s in free if s["kind"] in kinds], free):
        ok = [s for s in group if lo <= d(s) <= hi]
        if ok:
            return _ranked(ok, *seed)[0]
    far = [s for s in free if d(s) >= 300.0]
    return min(far, key=lambda s: (d(s), s["id"])) if far else None


def _check(kind, night, pickup, drops, plan=1):
    """4 hex of the job's stops. Plan 2 salts it ("p2"), so the same stops give another id than in plan 1 and an id
    always names the plan it came from (a plan 1 id still re-derives from the 6.0 stops)."""
    head = [kind, "n" if night else "d"] if plan < 2 else ["p%d" % plan, kind, "n" if night else "d"]
    return hashlib.sha256("|".join(head + [pickup["id"]] + [s["id"] for s in drops])
                          .encode("utf-8")).hexdigest()[:4]


def _job_id(day, kind, index, check):
    return f"{ID_PREFIX}-{day.replace('-', '')}-{KIND_CODE[kind]}{index:02d}-{check}"


def parse_job_id(job_id):
    """{"day", "kind", "index", "check"} or None. Format rp1-YYYYMMDD-K##-xxxx."""
    s = str(job_id or "")
    if NJ is not None and s.startswith(NJ.PREFIX):
        return NJ.parse_job_id(s)       # -- newjobs --
    parts = s.split("-")
    if len(parts) != 4 or parts[0] != ID_PREFIX:
        return None
    d, k, chk = parts[1], parts[2], parts[3]
    if len(d) != 8 or not d.isdigit() or len(k) != 3 or k[0] not in CODE_KIND or not k[1:].isdigit():
        return None
    if len(chk) != 4 or any(ch not in "0123456789abcdef" for ch in chk):
        return None
    day = f"{d[0:4]}-{d[4:6]}-{d[6:8]}"
    try:
        datetime.date.fromisoformat(day)
    except ValueError:
        return None
    index = int(k[1:])
    if index < 1:
        return None
    return {"day": day, "kind": CODE_KIND[k[0]], "index": index, "check": chk}


def _day_plan(world, r, day, driver_key, pv=1):
    """Stops of every job of the day (no routing): [(kind, index, night, cargo, pickup, drops, extra)].
    pv = the jobs plan (1 = the 6.0 stops, kept for the 6.0 apps; 2 = reachable stops only, and a delivery's cargo
    is drawn only among the cargos with a pickup kind in the pool, so "Car parts" never come from a supermarket)."""
    j = r["jobs"]
    pool = _stop_pool(world, _num(j.get("snap_m"), 150), pv)
    if len(pool) < 2:
        return []
    weights = j.get("cargo_weights") or {}
    if pv >= 2:          # a cargo without a pickup of its kind in the pool gives its share to the others
        kinds = {s["kind"] for s in pool}
        weights = {k: v for k, v in weights.items()
                   if k in CARGO and _int(v) > 0 and kinds & set(CARGO[k]["from"])} or weights
    salt = str(r.get("salt") or "")
    per = j.get("per_day") or {}
    legs = j.get("leg_km") or {}
    plan = []

    def leg_of(kind):
        v = legs.get(kind) or [1.0, 6.0]
        return (_num(v[0], 1.0), _num(v[1], 6.0))

    def drops_n(rng, *seed):
        lo, hi = _int(rng[0], 1), _int(rng[1], 1)
        lo, hi = max(1, min(lo, hi)), max(1, max(lo, hi))
        return lo + _h(*seed, "drops") % (hi - lo + 1)

    # deliveries: per driver
    used_pick = set()
    for i in range(1, _int(per.get("delivery")) + 1):
        seed = ("evo-rp", salt, day, driver_key, "D", i)
        cargo = _pick_weighted(weights, *seed, "cargo")
        if cargo not in CARGO:
            cargo = "groceries"
        cg = CARGO[cargo]
        froms = [s for s in pool if s["kind"] in cg["from"]] or [s for s in pool if s["kind"] != "place"] or pool
        pickup = _ranked([s for s in froms if s["id"] not in used_pick] or froms, *seed, "pickup")[0]
        used_pick.add(pickup["id"])
        used, drops, prev = {pickup["id"]}, [], pickup
        for k in range(drops_n(j.get("drops") or [1, 3], *seed)):
            nxt = _pick_next(pool, prev, cg["to"], leg_of("delivery"), used, *seed, "drop", k)
            if not nxt:
                break
            drops.append(nxt)
            used.add(nxt["id"])
            prev = nxt
        if drops:
            plan.append(("delivery", i, False, cargo, pickup, drops,
                         {"line": cg["lines"][_h(*seed, "line") % len(cg["lines"])]}))
    # taxi: per driver; day fares first, then night fares
    n_day, n_night = _int(per.get("taxi_day")), _int(per.get("taxi_night"))
    used_pick = set()
    for i in range(1, n_day + n_night + 1):
        night = i > n_day
        seed = ("evo-rp", salt, day, driver_key, "T", i)
        froms = [s for s in pool if s["kind"] in TAXI_FROM] or pool
        pickup = _ranked([s for s in froms if s["id"] not in used_pick] or froms, *seed, "pickup")[0]
        used_pick.add(pickup["id"])
        drop = _pick_next(pool, pickup, TAXI_FROM, leg_of("taxi"), {pickup["id"]}, *seed, "drop", 0)
        if drop:
            lines = TAXI_LINES_NIGHT if night else TAXI_LINES_DAY
            plan.append(("taxi", i, night, "passengers", pickup, [drop],
                         {"line": lines[_h(*seed, "line") % len(lines)],
                          "passengers": 1 + _h(*seed, "pax") % 3}))
    # convoys: shared by everybody (no driver key in the seed)
    used_pick = set()
    for i in range(1, _int(per.get("convoy")) + 1):
        seed = ("evo-rp", salt, day, "", "C", i)
        cargo = sorted(CONVOY_CARGO)[_h(*seed, "cargo") % len(CONVOY_CARGO)]
        cg = CONVOY_CARGO[cargo]
        froms = [s for s in pool if s["kind"] in CONVOY_FROM] or pool
        pickup = _ranked([s for s in froms if s["id"] not in used_pick] or froms, *seed, "pickup")[0]
        used_pick.add(pickup["id"])
        used, drops, prev = {pickup["id"]}, [], pickup
        for k in range(drops_n(j.get("convoy_drops") or [1, 2], *seed)):
            nxt = _pick_next(pool, prev, CONVOY_FROM, leg_of("convoy"), used, *seed, "drop", k)
            if not nxt:
                break
            drops.append(nxt)
            used.add(nxt["id"])
            prev = nxt
        if drops:
            plan.append(("convoy", i, False, cargo, pickup, drops,
                         {"line": cg["lines"][_h(*seed, "line") % len(cg["lines"])]}))
    return plan


def _route_m(world, a, b, road_factor):
    """Road metres a -> b via world.route (cached), else straight line x road_factor. (metres, "road"|"line")."""
    line = _dist(a[0], a[1], b[0], b[1])
    fn_km = getattr(world, "route_km", None) if not isinstance(world, dict) else None
    fn = getattr(world, "route", None) if not isinstance(world, dict) else None
    if not callable(fn_km) and not callable(fn):
        return line * road_factor, "line"
    c = _cache(world).setdefault("routes", {})
    key = (round(a[0], 1), round(a[1], 1), round(b[0], 1), round(b[1], 1))
    if key not in c:
        try:
            if callable(fn_km):                 # evo_world: cached, km or None
                km = fn_km((a[0], a[1]), (b[0], b[1]))
                m = _num(km, -1.0) * 1000.0 if km is not None else -1.0
            else:
                rt = fn((a[0], a[1]), (b[0], b[1]))
                m = rt.get("length_m") if isinstance(rt, dict) else getattr(rt, "length_m", None)
                m = _num(m, -1.0) if rt is not None else -1.0
        except Exception:           # a routing bug must never take a job board (or the engine) down
            m = -1.0
        if len(c) > 5000:
            c.clear()
        c[key] = (m, "road") if m > 0 else (line * road_factor, "line")
    return c[key]


def time_limit_s(route_km, stops, cfg=None):
    r = rules(cfg)
    t = r["jobs"]["time"]
    s = _num(t.get("base_s"), 120) + route_km / max(1.0, _num(t.get("kmh"), 45)) * 3600 + \
        _num(t.get("per_stop_s"), 45) * stops
    return int(math.ceil(s / 10.0) * 10)


def base_pay(kind, route_km, drops, night, cfg=None):
    r = rules(cfg)
    j = r["jobs"]
    if kind == "taxi":
        t = j["taxi"]
        v = _num(t.get("start_fare")) + route_km * _num(t.get("per_km"))
        if night:
            v *= 1 + _num(t.get("night_pct")) / 100.0
    else:
        b = j["convoy"] if kind == "convoy" else j["delivery"]
        v = route_km * _num(b.get("per_km")) + drops * _num(b.get("per_drop"))
    return int(round(v))


def _build_job(world, r, day, item, routes, pv=1):
    kind, index, night, cargo, pickup, drops, extra = item
    rf = _num(r["jobs"].get("road_factor"), 1.3)
    total, src, prev = 0.0, "road", pickup
    for s in drops:
        if routes:
            m, how = _route_m(world, (prev["x"], prev["z"]), (s["x"], s["z"]), rf)
        else:
            m, how = _dist(prev["x"], prev["z"], s["x"], s["z"]) * rf, "line"
        total += m
        if how == "line":
            src = "line"
        prev = s
    km = round(total / 1000.0, 1)
    if kind == "taxi":
        title = ("Night fare" if night else "Taxi") + f": {pickup['label']} to {drops[0]['label']}"
        name = "Passengers"
    elif kind == "convoy":
        name = CONVOY_CARGO[cargo]["name"]
        title = f"Convoy, {name}: {pickup['label']}, {len(drops)} stop{'s' if len(drops) != 1 else ''}"
    else:
        name = CARGO[cargo]["name"]
        title = f"{name}: {pickup['label']}, {len(drops)} drop{'s' if len(drops) != 1 else ''}"
    return {
        "id": _job_id(day, kind, index, _check(kind, night, pickup, drops, pv)),
        "kind": kind, "day": day, "index": index, "cargo": cargo, "cargo_name": name, "title": title,
        "line": extra.get("line", ""), "pickup": dict(pickup), "drops": [dict(s) for s in drops],
        "route_km": km, "route_src": src, "base_pay": base_pay(kind, km, len(drops), night, r),
        "time_limit_s": time_limit_s(km, 1 + len(drops), r), "night": bool(night),
        "passengers": extra.get("passengers", 0), "shared": kind == "convoy", "plan": pv,
    }


def make_jobs(world, cfg, day, driver_key="", routes=True):
    """Today's job board for one driver (see the module doc). Deterministic; [] while roleplay or jobs is off.
    6.1: plan 2 (reachable stops only)."""
    r = rules(cfg, day)
    if not _on(r, "jobs") or not _valid_day(day):
        return []
    dk = str(driver_key or "")
    out = [_build_job(world, r, day, it, routes, PLAN_VERSION) for it in _day_plan(world, r, day, dk, PLAN_VERSION)]
    # -- newjobs --
    if NJ is not None:
        try:
            out += NJ.make_jobs(world, r, day, dk, routes)
        except Exception:           # a bad number in their block must never take the other jobs off the board
            pass
    # -- newjobs --
    return out


def job_by_id(world, cfg, job_id, driver_key="", routes=True):
    """Re-derive one job from its id (engine). None when it is not a job this driver was offered that day.
    6.1: a plan 2 id (6.1 apps) first, then a plan 1 id (the boards of the 6.0 apps, which run the old module)."""
    p = parse_job_id(job_id)
    if not p:
        return None
    if p["kind"] not in KIND_CODE:
        return NJ.job_by_id(world, cfg, job_id, driver_key, routes)      # -- newjobs --
    r = rules(cfg, p["day"])
    if not _on(r, "jobs"):
        return None
    dk = str(driver_key or "")
    for pv in (PLAN_VERSION, 1):
        for it in _day_plan(world, r, p["day"], dk, pv):
            if it[0] == p["kind"] and it[1] == p["index"]:
                if _check(it[0], it[2], it[4], it[5], pv) == p["check"]:
                    return _build_job(world, r, p["day"], it, routes, pv)
                break
    return None


def _valid_day(day):
    try:
        datetime.date.fromisoformat(str(day))
        return len(str(day)) == 10
    except ValueError:
        return False


def job_open(job, epoch, cfg=None, slack_s=0):
    """Can this job be started at `epoch`? Taxi day fares only by day, night fares only at night (Brussels),
    with slack_s seconds of grace either side (the engine uses some for a start right at the switch)."""
    if job.get("kind") != "taxi":
        return True
    want = bool(job.get("night"))
    if is_night(epoch, cfg) == want:
        return True
    return slack_s > 0 and (is_night(epoch - slack_s, cfg) == want or is_night(epoch + slack_s, cfg) == want)


def job_text(job):
    """One line for a board: title, km, pay, time."""
    m, s = divmod(int(job.get("time_limit_s") or 0), 60)
    return f"{job.get('title', '')} | {job.get('route_km', 0):.1f} km | EUR {int(job.get('base_pay') or 0):,} | " \
           f"{m}:{s:02d}"


# ------------------------------------------------------------------------------------------------ pay
def chain_count(done, t_start, cfg=None):
    """How many completed jobs chain right before a job picked up at t_start: walking back, each job's end must be
    within jobs.chain.gap_min of the next one's start. done = [(t_start, t_end)] of completed (paid) jobs, where
    t_start = the pickup (claim time - secs) and t_end = the last drop: the gap includes driving to the next pickup."""
    gap = _num(rules(cfg)["jobs"]["chain"].get("gap_min"), 15) * 60
    cur, n = _num(t_start), 0
    for s, e in sorted(((_num(a), _num(b)) for a, b in done), key=lambda x: x[1], reverse=True):
        if e > cur + 1e-6:
            continue
        if cur - e > gap:
            break
        n += 1
        cur = s
    return n


def convoy_finishers(done_times, t_mine, cfg=None):
    """Drivers (mine included when in the list) who finished the same convoy job id with the same group code within
    convoy.window_min of my finish; capped at convoy.max_drivers."""
    cv = rules(cfg)["jobs"]["convoy"]
    win = _num(cv.get("window_min"), 15) * 60
    n = sum(1 for t in done_times if abs(_num(t) - _num(t_mine)) <= win)
    return min(n, max(1, _int(cv.get("max_drivers"), 3)))


def pay_breakdown(job, result, cfg=None):
    """Every part of a job's pay. Percentages add up on the base (no compounding)."""
    if NJ is not None and NJ.is_trade(job):
        return NJ.pay_breakdown(job, result, cfg)       # -- newjobs --
    r = rules(cfg, job.get("day"))
    j = r["jobs"]
    res = result or {}
    out = {"base": 0, "time_bonus": 0, "stars": 0, "chain": 0, "convoy": 0, "total": 0,
           "pcts": {"time": 0, "stars": 0, "chain": 0, "convoy": 0}}
    if res.get("status", "done") != "done":
        return out
    kind = job.get("kind")
    base = base_pay(kind, _num(job.get("route_km")), len(job.get("drops") or []), bool(job.get("night")), r)
    pct = out["pcts"]
    secs, limit = _num(res.get("secs"), -1), _num(job.get("time_limit_s"))
    tb = j["time_bonus"]
    if 0 < secs <= limit * _num(tb.get("under_pct"), 70) / 100.0:
        pct["time"] = _num(tb.get("bonus_pct"))
    if kind == "taxi":
        table = j["taxi"].get("stars_pct") or [0, 0, 0, 0, 0]
        st = _int(res.get("stars"), 3)
        if 1 <= st <= len(table):
            pct["stars"] = _num(table[st - 1])
    ch = j["chain"]
    pct["chain"] = min(_num(ch.get("max_pct"), 25), _num(ch.get("pct_per_job"), 5) * max(0, _int(res.get("chain"))))
    if kind == "convoy":
        cv = j["convoy"]
        if _int(res.get("convoy_finishers"), 1) >= max(2, _int(cv.get("min_finishers"), 2)):
            pct["convoy"] = _num(cv.get("bonus_pct"))
    out["base"] = base
    for k, name in (("time", "time_bonus"), ("stars", "stars"), ("chain", "chain"), ("convoy", "convoy")):
        out[name] = int(round(base * pct[k] / 100.0))
    out["total"] = max(0, base + out["time_bonus"] + out["stars"] + out["chain"] + out["convoy"])
    return out


def pay_for(job, result, cfg=None):
    """Money for a finished job (int euros). The engine calls this with its OWN chain/convoy counts."""
    return pay_breakdown(job, result, cfg)["total"]


def check_result(job, result, cfg=None):
    """(ok, why): is a claimed result plausible for this job? (the engine refuses money when not)"""
    if NJ is not None and NJ.is_trade(job):
        return NJ.check_result(job, result, cfg)        # -- newjobs --
    j = rules(cfg, job.get("day"))["jobs"]
    res = result or {}
    secs = _num(res.get("secs"), -1)
    km_route = _num(job.get("route_km"))
    if secs <= 0:
        return False, "no time"
    if km_route / (secs / 3600.0) > _num(j.get("max_avg_kmh"), 160):
        return False, f"average {km_route / (secs / 3600.0):.0f} km/h is not possible"
    if secs > _num(job.get("time_limit_s")) + 30:
        return False, "over the time limit"
    if res.get("km") is not None:
        km = _num(res.get("km"), -1)
        if km < km_route * _num(j.get("min_km_ratio"), 0.6):
            return False, "the route was not driven"
        if km > km_route * 6 + 5:
            return False, "far too many km"
    st = res.get("stars")
    if job.get("kind") == "taxi":
        if not isinstance(st, int) or isinstance(st, bool) or not 1 <= st <= 5:
            return False, "taxi needs 1-5 stars"
    elif st not in (None, 0):
        return False, "stars are for taxi jobs"
    ev = res.get("events", 0)
    if not isinstance(ev, int) or isinstance(ev, bool) or ev < 0:
        return False, "bad events"
    return True, ""


def make_group_code(entropy):
    """A 4-character convoy code from caller-supplied random bytes (the app passes os.urandom(4))."""
    b = bytes(entropy or b"\0\0\0\0")[:4].ljust(4, b"\0")
    return "".join(GROUP_ALPHABET[x % len(GROUP_ALPHABET)] for x in b)


def valid_group_code(code):
    s = str(code or "")
    return len(s) == 4 and all(ch in GROUP_ALPHABET for ch in s)


def job_action(job, result, group=None):
    """The rp_job action payload the app sends (design 4): {job_id, group?, secs, km, stars, events}."""
    out = {"job_id": job["id"], "secs": int(round(_num(result.get("secs")))),
           "km": round(_num(result.get("km")), 2), "stars": result.get("stars"),
           "events": _int(result.get("speeding_events"))}
    if group and valid_group_code(group):
        out["group"] = group
    return out


# ------------------------------------------------------------------------------------------------ JobRun
class JobRun:
    """One accepted job, fed with telemetry. States: goto_pickup -> (wait at the pickup: standing <= stop_kmh within
    stop_radius_m for stop_secs) -> goto_drop (each drop the same) -> done | failed. The paid clock runs from the
    pickup. Taxi: the passenger waits patience_s for the pickup; comfort 0-100 from longitudinal/lateral
    acceleration and speeding -> stars 1-5. feed() returns a list of events (dicts with "ev")."""

    def __init__(self, job, cfg=None, t0=0.0, world=None):
        self.job = job
        self.r = rules(cfg, job.get("day"))
        self.j = self.r["jobs"]
        self.world = world
        self.stops = [job["pickup"]] + list(job.get("drops") or [])
        self.next = 0                       # index into stops
        self.state = "goto_pickup"
        self.reason = ""
        self.t0 = _num(t0)
        self.t_pick = None
        self.t_end = None
        self.wait_since = None
        self.km_total = 0.0                 # from the accept
        self.km_job = 0.0                   # from the pickup
        self.comfort = 100.0
        self.sick = False                   # 20/12 taxi 2.0: comfort fell below sick_below once: 1 star
        self.star_cap = 5                   # the app lowers it for a dirty car (dirty_max_stars)
        self.harsh = 0
        self.speeding_events = 0
        self._last = None
        self._eval = None                   # last sample used for acceleration
        self._last_harsh = {}
        self._speed_since = None
        self._speeding = False
        self._under_since = None
        self._limit_t = -1e9
        self._limit = None
        self._h_prev = None

    # -- properties
    @property
    def taxi(self):
        return self.job.get("kind") == "taxi"

    @property
    def finished(self):
        return self.state in ("done", "failed")

    def target(self):
        return None if self.finished else self.stops[self.next]

    def stage(self):
        """"pickup" / "drop 2 of 3" / "done" / "failed"."""
        if self.finished:
            return self.state
        if self.next == 0:
            return "pickup"
        return f"drop {self.next} of {len(self.stops) - 1}"

    def stars(self):
        if self.sick:
            return 1
        at = self.j["comfort"].get("stars_at") or [90, 75, 55, 35]
        for i, v in enumerate(at):
            if self.comfort >= _num(v):
                return max(1, min(self.star_cap, 5 - i))
        return 1

    def _sick_check(self, out):
        if self.taxi and not self.sick and self.t_pick is not None \
                and self.comfort < _num(self.j["comfort"].get("sick_below"), 30):
            self.sick = True
            out.append({"ev": "sick"})

    def time_left(self, t):
        if self.t_pick is None:
            return None
        return _num(self.job.get("time_limit_s")) - (_num(t) - self.t_pick)

    # -- driving
    def _fail(self, t, reason):
        self.state, self.reason, self.t_end = "failed", reason, _num(t)
        return [{"ev": "failed", "reason": reason}]

    def cancel(self, t):
        return [] if self.finished else self._fail(t, "abandoned")

    def gap(self):
        """2026-12-20 (6.1, ZC-01): the telemetry had a break that is no drive (the game left the Eifel free roam and
        came back): the next sample starts a new stretch, so no teleport, no km and no harsh-driving reading across
        it, and no "abandoned" for the time away. The clocks (time limit, patience) keep running: the career checks
        a claim against the wall clock."""
        self._last = self._eval = self._h_prev = None
        self.wait_since = self._speed_since = self._under_since = None
        self._speeding = False

    def tick(self, t):
        """Clock-only checks (no position): time limit, patience, pickup time, idle."""
        if self.finished:
            return []
        t = _num(t)
        if self.t_pick is not None and t - self.t_pick > _num(self.job.get("time_limit_s")):
            return self._fail(t, "time")
        if self.t_pick is None:
            if self.taxi and t - self.t0 > _num(self.j["taxi"].get("patience_s"), 600):
                return self._fail(t, "passenger left")
            if not self.taxi and t - self.t0 > _num(self.j.get("goto_pickup_s"), 1200):
                return self._fail(t, "abandoned")
        if self._last is not None and t - self._last[0] > _num(self.j.get("abandon_idle_s"), 600):
            return self._fail(t, "abandoned")
        return []

    def feed(self, t, x, z, speed, heading=None, fuel=None):
        if self.finished:
            return []
        t, x, z, speed = _num(t), _num(x), _num(z), max(0.0, _num(speed))
        ev = self.tick(t)
        if ev:
            return ev
        if fuel is not None and _num(fuel, 1.0) <= 0.0:
            return self._fail(t, "out of fuel")
        last = self._last
        if last is not None:
            dt = t - last[0]
            if dt < 0:
                return []                    # an old sample
            jump = _dist(last[1], last[2], x, z)
            if jump > _num(self.j.get("teleport_m"), 300) and dt <= _num(self.j.get("teleport_s"), 2.0):
                return self._fail(t, "teleport")
            self.km_total += jump / 1000.0
            if self.t_pick is not None:
                self.km_job += jump / 1000.0
        self._last = (t, x, z, speed, heading)
        if self.t_pick is not None:
            ev += self._comfort(t, x, z, speed, heading)
        # stop handling
        s = self.stops[self.next]
        near = _dist(x, z, _num(s["x"]), _num(s["z"])) <= _num(self.j.get("stop_radius_m"), 25)
        if near and speed <= _num(self.j.get("stop_kmh"), 5):
            if self.wait_since is None:
                self.wait_since = t
                ev.append({"ev": "waiting", "stop": self.next})
            if t - self.wait_since >= _num(self.j.get("stop_secs"), 3) - 1e-9:
                self.wait_since = None
                if self.next == 0:
                    self.t_pick = t
                    self.state = "goto_drop"
                    ev.append({"ev": "picked_up"})
                else:
                    ev.append({"ev": "dropped", "stop": self.next})
                self.next += 1
                if self.next >= len(self.stops):
                    self.state, self.t_end = "done", t
                    ev.append({"ev": "done"})
        else:
            self.wait_since = None
        return ev

    def _comfort(self, t, x, z, speed, heading):
        out = []
        c = self.j["comfort"]
        # speeding (needs world.limit_at)
        lim_fn = getattr(self.world, "limit_at", None) if self.world is not None else None
        if callable(lim_fn) and t - self._limit_t >= 0.5:
            self._limit_t = t
            try:
                self._limit = lim_fn(x, z, heading)
            except Exception:
                self._limit = None
        if self._limit:
            over = speed > _num(self._limit) + _num(self.j.get("speeding_tolerance_kmh"), 10)
            secs = _num(self.j.get("speeding_secs"), 2.0)
            if over:
                self._under_since = None
                if self._speed_since is None:
                    self._speed_since = t
                if not self._speeding and t - self._speed_since >= secs:
                    self._speeding = True
                    self.speeding_events += 1
                    if self.taxi:
                        self.comfort = max(0.0, self.comfort - _num(c.get("speeding_penalty"), 10))
                    out.append({"ev": "speeding", "limit": int(self._limit), "speed": int(speed)})
                    self._sick_check(out)
            else:
                self._speed_since = None
                if self._speeding:
                    self._under_since = self._under_since if self._under_since is not None else t
                    if t - self._under_since >= secs:
                        self._speeding, self._under_since = False, None
        # harsh driving (taxi comfort)
        if not self.taxi:
            return out
        e = self._eval
        if e is None or t - e[0] < 0.25:
            if e is None:
                self._eval = (t, x, z, speed, heading)
            return out
        dt = t - e[0]
        self._eval = (t, x, z, speed, heading)
        if dt > 2.0:
            return out
        v0, v1 = e[3] / 3.6, speed / 3.6
        lon = (v1 - v0) / dt
        h0, h1 = e[4], heading
        if h0 is None or h1 is None:
            h1 = math.atan2(z - e[2], x - e[1]) if _dist(e[1], e[2], x, z) > 1.0 else None
            h0 = self._h_prev
            self._h_prev = h1
        lat = 0.0
        if h0 is not None and h1 is not None and speed >= _num(c.get("min_kmh"), 15):
            lat = abs(_wrap(_num(h1) - _num(h0)) / dt) * (v0 + v1) / 2
        hits = []
        if lon > _num(c.get("accel"), 3.5):
            hits.append("accel")
        if -lon > _num(c.get("brake"), 5.5):
            hits.append("brake")
        if lat > _num(c.get("lateral"), 4.5):
            hits.append("corner")
        for kind in hits:
            if t - self._last_harsh.get(kind, -1e9) >= _num(c.get("debounce_s"), 2.0):
                self._last_harsh[kind] = t
                self.harsh += 1
                self.comfort = max(0.0, self.comfort - _num(c.get("harsh_penalty"), 5))
                out.append({"ev": "harsh", "kind": kind})
        self._sick_check(out)
        return out

    def result(self):
        """{status, reason, secs, km_driven, km_total, stars, comfort, speeding_events, harsh, job_id} once finished
        (secs counts from the pickup)."""
        secs = (self.t_end - self.t_pick) if (self.t_end is not None and self.t_pick is not None) else 0.0
        return {"job_id": self.job.get("id"), "status": self.state if self.finished else "running",
                "reason": self.reason, "secs": round(secs, 1), "km_driven": round(self.km_job, 3),
                "km": round(self.km_job, 3), "km_total": round(self.km_total, 3),
                "stars": self.stars() if self.taxi else None, "comfort": int(round(self.comfort)),
                "speeding_events": self.speeding_events, "harsh": self.harsh, "sick": self.sick}


# ------------------------------------------------------------------------------------------------ fines + wanted
def _brackets(cfg):
    return rules(cfg)["fines"].get("brackets") or []


def fine_info(over_kmh, cfg=None):
    """{"over", "money", "points", "wanted"} for a speed over the limit (km/h; <= 0 = nothing)."""
    over = int(math.floor(_num(over_kmh)))
    if over <= 0:
        return {"over": 0, "money": 0, "points": 0, "wanted": 0}
    for b in _brackets(cfg):
        mx = b.get("max_over")
        if mx is None or over <= _num(mx):
            return {"over": over, "money": _int(b.get("money")), "points": _int(b.get("points")),
                    "wanted": _int(b.get("wanted"))}
    return {"over": over, "money": 0, "points": 0, "wanted": 0}


def fine_for(over_kmh, cfg=None):
    """(money, licence points) for a speed over the limit."""
    f = fine_info(over_kmh, cfg)
    return f["money"], f["points"]


def wanted_level(fines, now, cfg=None, since=None):
    """0..wanted.max stars from recent fines. Each fine adds its bracket's stars, losing one per decay_min; and
    repeat_fines fines within repeat_window_min add one more. Fines at or before `since` (a bust) do not count.
    fines = [{"t", "over"}] or [{"t", "wanted"}] or [(t, over)]."""
    r = rules(cfg)
    w = r["wanted"]
    decay = max(1.0, _num(w.get("decay_min"), 10)) * 60
    win = _num(w.get("repeat_window_min"), 15) * 60
    now = _num(now)
    stars, recent = 0, 0
    for f in fines or []:
        if isinstance(f, dict):
            t = _num(f.get("t"), None)
            if "wanted" in f:
                s = _int(f.get("wanted"))
            else:
                over = f.get("over")
                if over is None and f.get("speed") is not None:
                    over = _num(f.get("speed")) - _num(f.get("limit"))
                s = fine_info(over, r)["wanted"]
        else:
            t, s = _num(f[0], None), fine_info(f[1], r)["wanted"]
        if t is None or t > now + 1 or (since is not None and t <= _num(since)):
            continue
        age = now - t
        stars += max(0, s - int(age // decay))
        if age <= win:
            recent += 1
    if _int(w.get("repeat_fines")) > 0 and recent >= _int(w.get("repeat_fines")):
        stars += 1
    return max(0, min(_int(w.get("max"), 3), stars))


# ------------------------------------------------------------------------------------------------ cameras
def _norm_section(s, i):
    pts = [[_num(p[0]), _num(p[1])] for p in (s.get("pts") or []) if isinstance(p, (list, tuple)) and len(p) >= 2]
    if len(pts) < 2 and s.get("a") and s.get("b"):
        pts = [[_num(s["a"][0]), _num(s["a"][1])], [_num(s["b"][0]), _num(s["b"][1])]]
    if len(pts) < 2 or not _num(s.get("limit")):
        return None
    length = _num(s.get("length_m")) or _plen(pts)
    return {"id": str(s.get("id") or f"S{i}"), "name": str(s.get("name") or "Average speed check"),
            "limit": _int(s.get("limit")), "length_m": round(length, 1), "pts": pts}


def average_sections(world, cfg=None):
    """Average-speed sections: cameras.average.sections from the config, else (auto = n > 0) the n longest stretches
    of class 2-3 two-way roads with limit >= min_limit inside the playable estimate, longer than min_km (same-ref
    ways joined end to end where the road does not fork), cut to max_km, one per road ref. [] while off."""
    r = rules(cfg)
    a = r["cameras"]["average"]
    if not (_on(r, "cameras") and a.get("enabled")):
        return []
    own = [x for x in (_norm_section(s, i) for i, s in enumerate(a.get("sections") or [], 1)) if x]
    if own:
        return own
    n = _int(a.get("auto"))
    if n <= 0:
        return []
    key = ("avg", n, _num(a.get("min_km")), _num(a.get("max_km")), _int(a.get("min_limit")))
    c = _cache(world)
    if key in c:
        return copy.deepcopy(c[key])
    roads = _w(world, "roads", []) or []
    box = _box(world)
    min_lim = _int(a.get("min_limit"), 70)
    cand = [i for i, rd in enumerate(roads)
            if rd.get("c") in (2, 3) and not rd.get("ow") and _int(rd.get("sp")) >= min_lim
            and len(rd.get("n") or []) == len(rd.get("pts") or []) >= 2
            and all(_inside(box, p[0], p[1]) for p in rd["pts"])]
    ends = {}
    for i in cand:
        nn = roads[i]["n"]
        ends.setdefault(nn[0], []).append(i)
        ends.setdefault(nn[-1], []).append(i)

    def rkey(i):
        rd = roads[i]
        return (str(rd.get("ref") or rd.get("name") or ""), _int(rd.get("sp")))

    used, chains = set(), []
    for i in sorted(cand, key=lambda i: (-_plen(roads[i]["pts"]), _int(roads[i].get("id")))):
        if i in used:
            continue
        used.add(i)
        pts, nodes = [list(p) for p in roads[i]["pts"]], list(roads[i]["n"])
        k = rkey(i)
        if k[0]:
            for side in (1, 0):                # extend at the end, then at the start
                while True:
                    node = nodes[-1] if side else nodes[0]
                    nxt = [j for j in ends.get(node, []) if j != i and j not in used and rkey(j) == k]
                    others = [j for j in ends.get(node, []) if j not in used and j != i]
                    if len(nxt) != 1 or len(others) != 1:
                        break
                    j = nxt[0]
                    used.add(j)
                    jp, jn = [list(p) for p in roads[j]["pts"]], list(roads[j]["n"])
                    if side:
                        if jn[0] != node:
                            jp, jn = jp[::-1], jn[::-1]
                        pts, nodes = pts + jp[1:], nodes + jn[1:]
                    else:
                        if jn[-1] != node:
                            jp, jn = jp[::-1], jn[::-1]
                        pts, nodes = jp[:-1] + pts, jn[:-1] + nodes
        # cut to max_km
        mx = _num(a.get("max_km"), 5.0) * 1000
        cut, acc = [pts[0]], 0.0
        for p, q in zip(pts, pts[1:]):
            d = _dist(p[0], p[1], q[0], q[1])
            if acc + d > mx:
                u = (mx - acc) / d if d > 0 else 0
                cut.append([round(p[0] + u * (q[0] - p[0]), 1), round(p[1] + u * (q[1] - p[1]), 1)])
                acc = mx
                break
            cut.append(q)
            acc += d
        if acc >= _num(a.get("min_km"), 1.5) * 1000:
            chains.append((acc, _int(roads[i].get("id")), k, cut))
    chains.sort(key=lambda x: (-x[0], x[1]))
    out, refs = [], set()
    for length, rid, k, pts in chains:
        if k[0] and k[0] in refs:
            continue
        refs.add(k[0])
        out.append({"id": f"A{rid}", "name": f"Average speed check {k[0]}".strip(), "limit": k[1],
                    "length_m": round(length, 1), "pts": pts})
        if len(out) >= n:
            break
    c[key] = out
    return copy.deepcopy(out)


def _cam_entry(cam, idx, roads):
    """A village entry: the camera's limit is <= 50 and the road 60-150 m before it (against its inbound dir) has
    a limit >= 70."""
    if _int(cam.get("limit")) > 50:
        return False
    d = cam.get("dir") or [0, 0]
    try:
        n = math.hypot(_num(d[0]), _num(d[1]))
    except (TypeError, IndexError):
        return False
    if n <= 0:
        return False
    ux, uz = _num(d[0]) / n, _num(d[1]) / n
    for back in (60.0, 100.0, 150.0):
        hit = idx.nearest(_num(cam.get("x")) - ux * back, _num(cam.get("z")) - uz * back, 25.0)
        if hit and _int(roads[hit[4]].get("sp")) >= 70:
            return True
    return False


def _cam_main(cam):
    """On a B or L road (Bundesstrasse / Landesstrasse: "B 257", "L 10")."""
    road = str(cam.get("road") or "").strip()
    return road[:1] in ("B", "L") and road[1:].strip()[:1].isdigit()


# -- map editor --
def _cam_edits(world, cams):
    """2026-12-22: the owner's camera edits (evo_mapedit) on top of the choice above, so an edit never moves another
    camera: world.data["cam_edits"] = {"drop": {ids}, "add": [cameras]}. Without it nothing changes."""
    e = _w(world, "cam_edits")
    if not isinstance(e, dict):
        return cams
    return [c for c in cams if str(c.get("id")) not in e["drop"]] + copy.deepcopy(e["add"])
# -- map editor --


def active_cameras(world, cfg=None):
    """Contract 1 (6.1): the cameras the app watches and draws, a deterministic subset of the world's cameras (copies,
    in world order). Rules cameras.active: driven_only = on deep driven road (no baked cells: every camera passes);
    then, ranked village entries first (limit drops from >= 70 to <= 50), then B/L roads, then by id: at most
    max_per_village_road per village and road, max_per_village per village, min_gap_m from the ones already taken
    (0 = no limit). Only the choice: whether they fine is cameras.enabled (CameraWatch); the career takes a fine from
    any camera of its world. Cached per world, cells and rules."""
    r = rules(cfg)
    a = r.get("cameras") if isinstance(r.get("cameras"), dict) else {}
    a = a.get("active") if isinstance(a.get("active"), dict) else {}     # 2026-12-20 (6.1, review nit): "active":
    #                                                                      true / "all" = the defaults, never a raise
    only = bool(a.get("driven_only", True))
    per_road = max(0, _int(a.get("max_per_village_road"), 1))
    per_village = max(0, _int(a.get("max_per_village"), 2))
    gap = max(0.0, _num(a.get("min_gap_m"), 300.0))
    cams = [cam for cam in (_w(world, "cameras", []) or []) if isinstance(cam, dict) and cam.get("id") is not None]
    cells = _baked(world) if only else frozenset()
    key = ("active", only, per_road, per_village, gap, cells, len(cams))
    c = _cache(world)
    if key in c:
        return _cam_edits(world, copy.deepcopy(c[key]))
    idx, roads = _road_index(world), _w(world, "roads", []) or []
    cand = []
    for i, cam in enumerate(cams):
        x, z = _num(cam.get("x"), None), _num(cam.get("z"), None)
        if x is None or z is None:
            continue
        if cells and not (on_driven_road(world, x, z) and _deep_xz(world, x, z)):
            continue
        cand.append((0 if _cam_entry(cam, idx, roads) else 1, 0 if _cam_main(cam) else 1, str(cam["id"]), i, x, z))
    taken, n_v, n_vr = [], {}, {}
    for _e, _m, cid, i, x, z in sorted(cand):
        cam = cams[i]
        v = str(cam.get("village") or "") or "#" + cid          # no village: no village cap
        vr = (v, str(cam.get("road") or ""))
        if per_village and n_v.get(v, 0) >= per_village:
            continue
        if per_road and n_vr.get(vr, 0) >= per_road:
            continue
        if gap and any(_dist(x, z, tx, tz) < gap for _i, tx, tz in taken):
            continue
        taken.append((i, x, z))
        n_v[v] = n_v.get(v, 0) + 1
        n_vr[vr] = n_vr.get(vr, 0) + 1
    keep = {i for i, _x, _z in taken}
    out = [dict(cam) for i, cam in enumerate(cams) if i in keep]
    c[key] = out
    return _cam_edits(world, copy.deepcopy(out))


class CameraWatch:
    """Fixed cameras (pass within radius_m, moving along the camera's inbound dir with dot > min_dot, speed over
    limit + tolerance) and average-speed sections. feed() returns fine events
    {"cam_id", "kind": "fixed"|"average", "speed", "limit", "over", "t"}; "over" = speed - limit (the fine bracket).
    One decision per pass: a camera is re-armed once the car is rearm_m away. Off (no events) while cameras is off.
    6.1: the fixed cameras are active_cameras(world, cfg), not every camera of the world."""

    def __init__(self, world, cfg=None):
        self.r = rules(cfg)
        self.c = self.r["cameras"]
        self.on = _on(self.r, "cameras")
        self.cams = []
        for cam in active_cameras(world, self.r) if self.on else []:
            try:
                d = cam.get("dir") or [0, 0]
                n = math.hypot(_num(d[0]), _num(d[1])) or 1.0
                self.cams.append({"id": str(cam["id"]), "x": _num(cam["x"]), "z": _num(cam["z"]),
                                  "limit": _int(cam.get("limit")), "dir": (_num(d[0]) / n, _num(d[1]) / n),
                                  "village": cam.get("village", ""), "road": cam.get("road", "")})
            except (KeyError, TypeError, IndexError):
                continue
        self.by_id = {cam["id"]: cam for cam in self.cams}
        self.grid = {}
        for i, cam in enumerate(self.cams):
            self.grid.setdefault((math.floor(cam["x"] / 200), math.floor(cam["z"] / 200)), []).append(i)
        self.sections = average_sections(world, cfg) if self.on else []
        # -- map editor --
        skip = _w(world, "section_skip")    # evo_mapedit: no average check over a closed or changed road
        if skip:
            self.sections = [s for s in self.sections if not skip(s)]
        # -- map editor --
        self._locked = set()
        self._gate_locked = set()
        self._avg = {}                      # section id -> {"gate": 0|1, "t": t_in, "km": driven}
        self._prev = None

    def reset(self):
        self._locked.clear()
        self._gate_locked.clear()
        self._avg.clear()
        self._prev = None

    def _near(self, x, z, r):
        g = math.floor(x / 200), math.floor(z / 200)
        n = max(1, math.ceil(r / 200))
        for dx in range(-n, n + 1):
            for dz in range(-n, n + 1):
                for i in self.grid.get((g[0] + dx, g[1] + dz), ()):
                    yield self.cams[i]

    def feed(self, t, x, z, speed, heading=None):
        if not self.on:
            return []
        t, x, z, speed = _num(t), _num(x), _num(z), max(0.0, _num(speed))
        prev, self._prev = self._prev, (t, x, z, speed, heading)
        if prev is None or t <= prev[0]:
            return []
        if _dist(prev[1], prev[2], x, z) > 500:          # teleport: no fines across it
            self._avg.clear()
            self._locked.clear()
            self._gate_locked.clear()
            return []
        out = []
        rad = _num(self.c.get("radius_m"), 12)
        tol = _num(self.c.get("tolerance_kmh"), 5)
        rearm = _num(self.c.get("rearm_m"), 40)
        mv = (x - prev[1], z - prev[2])
        ml = math.hypot(*mv)
        if ml > 0.5:
            dvec = (mv[0] / ml, mv[1] / ml)
        elif heading is not None:
            dvec = (math.cos(_num(heading)), math.sin(_num(heading)))
        else:
            dvec = None
        for cid in [c for c in self._locked if _dist(x, z, self.by_id[c]["x"], self.by_id[c]["z"]) > rearm]:
            self._locked.discard(cid)
        for cam in self._near(x, z, ml + rad):
            cid = cam["id"]
            if cid in self._locked:
                continue
            if ml < 0.1:
                continue
            d, u, _qx, _qz = _seg_closest(cam["x"], cam["z"], prev[1], prev[2], x, z)
            if d > rad or u >= 1.0:
                continue                      # not there yet, or still closing in: decide at the closest point
            self._locked.add(cid)
            if dvec is None or dvec[0] * cam["dir"][0] + dvec[1] * cam["dir"][1] <= _num(self.c.get("min_dot"), .5):
                continue
            v = round(prev[3] + u * (speed - prev[3]), 1)       # review 20/12: decided on the value that is sent (1
            if cam["limit"] and v > cam["limit"] + tol:         # decimal), the engine's own "over limit + tolerance"
                out.append({"cam_id": cid, "kind": "fixed", "speed": v, "limit": cam["limit"],
                            "over": int(math.floor(v - cam["limit"])), "t": round(prev[0] + u * (t - prev[0]), 2)})
        out += self._average(prev, t, x, z, ml, mv)
        return out

    # -- speed rules --
    def inward(self, s, g):
        """The direction into section s at its end g (0 = first point, 1 = last): towards the point ~30 m inside."""
        pts = s["pts"] if g == 0 else s["pts"][::-1]
        ax, az = pts[0][0], pts[0][1]
        q = next((p for p in pts[1:] if _dist(ax, az, p[0], p[1]) >= 30.0), pts[-1])
        n = _dist(ax, az, q[0], q[1]) or 1.0
        return (q[0] - ax) / n, (q[1] - az) / n
    # -- speed rules --

    def _average(self, prev, t, x, z, ml, mv):
        out = []
        a = self.c["average"]
        gate = _num(a.get("gate_m"), 20)
        tol = _num(a.get("tolerance_kmh"), 5)
        for s in self.sections:
            sid = s["id"]
            run = self._avg.get(sid)
            if run is not None:
                run["km"] += ml / 1000.0
                off = min(_seg_closest(x, z, p[0], p[1], q[0], q[1])[0] for p, q in zip(s["pts"], s["pts"][1:]))
                if off > _num(a.get("off_road_m"), 60) or t - run["t"] > _num(a.get("max_minutes"), 30) * 60:
                    del self._avg[sid]
                    run = None
            for g, (gx, gz) in enumerate((s["pts"][0], s["pts"][-1])):
                gk = (sid, g)
                if gk in self._gate_locked:
                    if _dist(x, z, gx, gz) > gate * 2:
                        self._gate_locked.discard(gk)
                    continue
                d, u, _qx, _qz = _seg_closest(gx, gz, prev[1], prev[2], x, z)
                if d > gate or ml < 0.1:
                    continue
                run = self._avg.get(sid)
                # -- speed rules -- 2026-12-21: a check starts only when you drive INTO it through one of its ends:
                # joining halfway from a side road and leaving over an end never starts one
                if run is None or run["gate"] == g:
                    ix, iz = self.inward(s, g)
                    if (mv[0] * ix + mv[1] * iz) / ml <= 0.2:
                        self._avg.pop(sid, None)        # turned round and left where it came in: that check is over
                        continue
                # -- speed rules --
                self._gate_locked.add(gk)
                tc = prev[0] + u * (t - prev[0])
                if run is not None and run["gate"] != g:
                    dt = tc - run["t"]
                    del self._avg[sid]
                    # -- speed rules -- a jump or a short cut inside it is no drive over the whole stretch
                    if dt > 0 and run["km"] * 1000.0 >= s["length_m"] * 0.8 - 2 * gate:
                        avg = round(s["length_m"] / dt * 3.6, 1)
                        if avg > s["limit"] + tol:
                            out.append({"cam_id": sid, "kind": "average", "speed": avg,
                                        "limit": s["limit"], "over": int(math.floor(avg - s["limit"])),
                                        "t": round(tc, 2)})
                else:
                    self._avg[sid] = {"gate": g, "t": tc, "km": 0.0}
        return out

    def ahead(self, x, z, heading, max_m=300.0, cone_deg=35.0):
        """The nearest fixed camera ahead that would measure us: {"cam_id", "dist", "limit", "kind"} or None."""
        if not self.on or heading is None:
            return None
        hx, hz = math.cos(_num(heading)), math.sin(_num(heading))
        cos_cone = math.cos(math.radians(cone_deg))
        best = None
        for cam in self._near(x, z, max_m):
            dx, dz = cam["x"] - x, cam["z"] - z
            d = math.hypot(dx, dz)
            if d > max_m or d < 1:
                continue
            if (dx * hx + dz * hz) / d < cos_cone:
                continue
            if hx * cam["dir"][0] + hz * cam["dir"][1] <= _num(self.c.get("min_dot"), .5):
                continue
            if best is None or d < best["dist"]:
                best = {"cam_id": cam["id"], "dist": int(round(d)), "limit": cam["limit"], "kind": "fixed"}
        return best

    def average_status(self, t):
        """Running average checks: [{"id", "name", "limit", "secs", "avg_kmh"}] (avg from km driven so far)."""
        out = []
        for s in self.sections:
            run = self._avg.get(s["id"])
            if run is None:
                continue
            secs = max(0.0, _num(t) - run["t"])
            avg = run["km"] / (secs / 3600.0) if secs > 1 else 0.0
            out.append({"id": s["id"], "name": s["name"], "limit": s["limit"], "secs": round(secs, 1),
                        "avg_kmh": int(round(avg)),
                        "left_m": int(max(0.0, s["length_m"] - run["km"] * 1000.0))})      # 2026-12-21 speed rules
        return out


# ------------------------------------------------------------------------------------------------ licence
def _days_between(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


class Licence:
    """Licence points (max licence.points). A fine or bust takes points; at 0 the licence is suspended: jobs and police
    duty are locked until a course is passed (fee), which gives course_restore points back. While not suspended,
    every clean day (a whole day without a fine, after the last change) gives regen_per_clean_day back."""

    def __init__(self, cfg=None, points=None, suspended=False, anchor_day=None):
        self.r = rules(cfg)
        lc = self.r["licence"]
        self.max = max(1, _int(lc.get("points"), 12))
        self.regen = max(0, _int(lc.get("regen_per_clean_day"), 1))
        self.restore = max(1, min(self.max, _int(lc.get("course_restore"), 6)))
        self.anchor_points = self.max if points is None else max(0, min(self.max, _int(points)))
        self.anchor_day = anchor_day
        self.suspended = bool(suspended) or self.anchor_points <= 0

    def points_on(self, day):
        if self.suspended:
            return 0
        if not self.anchor_day or not day:
            return self.anchor_points
        clean = max(0, _days_between(self.anchor_day, day) - 1)
        return min(self.max, self.anchor_points + clean * self.regen)

    def fine(self, points, day):
        """Take points (a fine / bust on `day`); returns the points left."""
        p = max(0, _int(points))
        if self.suspended:
            return 0
        if p == 0:
            return self.points_on(day)
        left = max(0, self.points_on(day) - p)
        self.anchor_points, self.anchor_day = left, day
        self.suspended = left <= 0
        return left

    def course_passed(self, day):
        base = 0 if self.suspended else self.points_on(day)     # no clean-day points while suspended
        self.suspended = False
        self.anchor_points, self.anchor_day = max(self.restore, base), day
        return self.anchor_points

    def to_dict(self, day=None):
        return {"points": self.points_on(day), "max": self.max, "suspended": self.suspended,
                "anchor_day": self.anchor_day, "anchor_points": self.anchor_points}

    @classmethod
    def from_events(cls, events, cfg=None, today=None):
        """Fold [{"day", "kind": "fine"|"bust"|"course", "points"}] in day order (stable)."""
        lic = cls(cfg)
        for e in sorted((e for e in events or [] if isinstance(e, dict) and _valid_day(e.get("day"))),
                        key=lambda e: str(e["day"])):
            if e.get("kind") == "course":
                lic.course_passed(e["day"])
            else:
                lic.fine(e.get("points"), e["day"])
        return lic


def _course_pts(world):
    """Road points (vertices) of classes 2-8 in a 500 m grid: (x, z, road index, point index, class). Not cached:
    course_for keeps its result instead."""
    grid = {}
    for ri, rd in enumerate(_w(world, "roads", []) or []):
        cls = rd.get("c")
        if cls not in (2, 3, 4, 5, 6, 7, 8):
            continue
        for k, p in enumerate(rd.get("pts") or []):
            try:
                x, z = float(p[0]), float(p[1])
            except (TypeError, ValueError, IndexError):
                continue
            grid.setdefault((math.floor(x / 500.0), math.floor(z / 500.0)), []).append((x, z, ri, k, cls))
    return grid


def _course_loop(world, grid, cx, cz, deep):
    """Four road points 200-700 m from (cx, cz), one per quadrant (the one nearest to 400 m), back to the first:
    classes 4-7 first, then 2-8. deep = only deep driven road points (the game map), else any road. None when fewer
    than 3 quadrants have a point. (The 6.0 auto course, plus the driven-road filter.)"""
    best = {}
    gx0, gx1 = math.floor((cx - 700) / 500.0), math.floor((cx + 700) / 500.0)
    gz0, gz1 = math.floor((cz - 700) / 500.0), math.floor((cz + 700) / 500.0)
    near = [p for gx in range(gx0, gx1 + 1) for gz in range(gz0, gz1 + 1) for p in grid.get((gx, gz), ())]
    for classes in ((4, 5, 6, 7), (2, 3, 4, 5, 6, 7, 8)):
        for x, z, ri, k, cls in near:
            if cls not in classes:
                continue
            d = _dist(cx, cz, x, z)
            if not 200 <= d <= 700:
                continue
            q = int((math.atan2(z - cz, x - cx) + math.pi) // (math.pi / 2)) % 4
            key = (abs(d - 400), x, z)
            if q in best and not key < best[q][0]:
                continue
            if deep and not _deep_at(world, ri, k):          # tester 2: only roads driven in the game
                continue
            best[q] = (key, [round(x, 1), round(z, 1)])
        if len(best) >= 3:
            break
    if len(best) < 3:
        return None
    cps = [best[q][1] for q in sorted(best)]
    cps.append(list(cps[0]))
    return cps


def course_for(world, cfg=None):
    """The licence course: licence.course.checkpoints from the config, else an automatic loop through the course
    village (licence.course.village, else the town in the playable estimate, else the first village by name): four
    road points 200-700 m from its centre, one per quadrant, back to the first one.
    2026-12-20 (6.1) with baked game cells the automatic loop uses deep driven road only (never undriven road): when
    the course village has no such loop, the towns are tried (by name), then the other places by the driven cells
    within 700 m of them (most first, then by name); None when no place has one (6.0 fell back to any road).
    {"id", "village", "checkpoints" [[x, z]...], "length_m", "limit_kmh", "time_limit_s", "fee", "radius_m"} or None."""
    r = rules(cfg)
    lc = r["licence"]
    cc = lc["course"]
    village = str(cc.get("village") or "")
    cps = [[_num(p[0]), _num(p[1])] for p in (cc.get("checkpoints") or [])
           if isinstance(p, (list, tuple)) and len(p) >= 2]
    if len(cps) < 2:
        box = _box(world)
        places = [p for p in (_w(world, "places", []) or []) if p.get("name") and _inside(box, _num(p.get("x")),
                                                                                         _num(p.get("z")))]
        if not places:
            return None
        # only the cells BAKED into the world file (data["game_cells"]), never what this app learned while driving:
        # the career server checks the course with its own copy of the same file, so both must pick the same course
        cells = _baked(world)
        cache, key = _cache(world), ("course", village, cells)
        if key in cache:
            village, cps = cache[key]
            cps = [list(p) for p in cps] if cps else None
        elif not cells:
            pick = [p for p in places if p["name"] == village] or [p for p in places if p.get("kind") == "town"] or \
                sorted(places, key=lambda p: p["name"])
            order = sorted(pick, key=lambda p: p["name"])[:1]
        else:
            cm, ctrs = _cell_m(world), []
            for s in cells:
                try:
                    a, b = s.split(":")
                    ctrs.append(((int(a) + 0.5) * cm, (int(b) + 0.5) * cm))
                except ValueError:
                    continue

            def driven_near(p):
                px, pz = _num(p["x"]), _num(p["z"])
                return sum(1 for x, z in ctrs if (x - px) ** 2 + (z - pz) ** 2 <= 490000.0)
            count = {p["name"]: driven_near(p) for p in places}
            order = sorted((p for p in places if p["name"] == village), key=lambda p: p["name"])[:1]
            order += sorted((p for p in places if p.get("kind") == "town" and p not in order), key=lambda p: p["name"])
            order += sorted((p for p in places if p not in order), key=lambda p: (-count[p["name"]], p["name"]))
            order = [p for p in order if count[p["name"]] > 0]
        if key not in cache:
            cps, grid = None, _course_pts(world) if order else {}
            for ctr in order:
                cps = _course_loop(world, grid, _num(ctr["x"]), _num(ctr["z"]), bool(cells))
                if cps:
                    village = ctr["name"]
                    break
            cache[key] = (village, [list(p) for p in cps] if cps else None)
        if not cps:
            return None
    length = _plen(cps)
    cid = "course-" + hashlib.sha256(json.dumps(cps).encode("utf-8")).hexdigest()[:6]
    return {"id": cid, "village": village, "checkpoints": cps, "length_m": round(length, 1),
            "limit_kmh": _int(cc.get("limit_kmh"), 50), "time_limit_s": _int(cc.get("time_limit_s"), 600),
            "fee": _int(lc.get("course_fee"), 600), "radius_m": _num(cc.get("radius_m"), 20)}


class CourseRun:
    """Drive the course checkpoints in order without speeding (world.limit_at, else the course limit_kmh)."""

    def __init__(self, course, cfg=None, t0=0.0, world=None):
        self.course = course
        self.cc = rules(cfg)["licence"]["course"]
        self.world = world
        self.t0 = _num(t0)
        self.next = 0
        self.state = "running"
        self.reason = ""
        self.events = 0
        self.t_end = None
        self._prev = None
        self._since = None
        self._speeding = False

    def gap(self):
        """2026-12-20 (6.1, ZC-01): a break in the telemetry that is no drive: no checkpoint is passed across it (its
        time limit keeps running, like the career's)."""
        self._prev = self._since = None
        self._speeding = False

    def feed(self, t, x, z, speed, heading=None):
        if self.state != "running":
            return []
        t, x, z, speed = _num(t), _num(x), _num(z), max(0.0, _num(speed))
        out = []
        if t - self.t0 > _num(self.course.get("time_limit_s"), 600):
            self.state, self.reason, self.t_end = "failed", "time", t
            return [{"ev": "failed", "reason": "time"}]
        lim = None
        fn = getattr(self.world, "limit_at", None) if self.world is not None else None
        if callable(fn):
            try:
                lim = fn(x, z, heading)
            except Exception:
                lim = None
        lim = _num(lim) or _num(self.course.get("limit_kmh"), 50)
        if speed > lim + _num(self.cc.get("tolerance_kmh"), 3):
            self._since = t if self._since is None else self._since
            if not self._speeding and t - self._since >= _num(self.cc.get("speeding_secs"), 1.0):
                self._speeding = True
                self.events += 1
                out.append({"ev": "speeding", "limit": int(lim), "speed": int(speed)})
                if self.events > _int(self.cc.get("max_events")):
                    self.state, self.reason, self.t_end = "failed", "speeding", t
                    out.append({"ev": "failed", "reason": "speeding"})
                    return out
        else:
            self._since, self._speeding = None, False
        prev, self._prev = self._prev, (x, z)
        cp = self.course["checkpoints"][self.next]
        rad = _num(self.course.get("radius_m"), 20)
        d = _seg_closest(cp[0], cp[1], prev[0], prev[1], x, z)[0] if prev else _dist(x, z, cp[0], cp[1])
        if d <= rad:
            self.next += 1
            out.append({"ev": "checkpoint", "n": self.next})
            if self.next >= len(self.course["checkpoints"]):
                self.state, self.t_end = "done", t
                out.append({"ev": "done"})
        return out

    def result(self):
        secs = (self.t_end - self.t0) if self.t_end is not None else 0.0
        return {"status": self.state, "reason": self.reason, "secs": round(secs, 1), "events": self.events,
                "course_id": self.course.get("id")}


def check_course(course, result, cfg=None):
    """(ok, why) for an rp_course claim {secs, events} (engine)."""
    cc = rules(cfg)["licence"]["course"]
    secs, ev = _num((result or {}).get("secs"), -1), (result or {}).get("events")
    if not isinstance(ev, int) or isinstance(ev, bool) or ev < 0:
        return False, "bad events"
    if ev > _int(cc.get("max_events")):
        return False, "speeding on the course"
    if secs <= 0 or secs > _num(course.get("time_limit_s"), 600) + 5:
        return False, "time"
    avg = _num(course.get("length_m")) / 1000.0 / (secs / 3600.0)
    if avg > _num(cc.get("max_avg_kmh"), 70):
        return False, f"average {avg:.0f} km/h is not possible without speeding"
    if avg < _num(cc.get("min_avg_kmh"), 0):
        return False, "too slow"
    return True, ""


# ------------------------------------------------------------------------------------------------ fuel
def fuel_cost(litres, cfg=None):
    """Whole euros for litres at fuel.price_per_l (rounded up)."""
    p = _num(rules(cfg)["fuel"].get("price_per_l"), 1.89)
    return int(math.ceil(round(max(0.0, _num(litres)) * p, 6)))


def tow_offer(cfg=None):
    f = rules(cfg)["fuel"]
    return _int(f.get("tow_fee"), 180), _num(f.get("tow_litres"), 15)


def find_station(world, station_id):
    for s in _w(world, "fuel", []) or []:
        if str(s.get("id")) == str(station_id):
            return s
    return None


def station_near(world, x, z, speed, cfg=None):
    """The fuel station we are stopped at (speed <= stop_kmh within station_radius_m of the station or of its
    nearest road point), else None."""
    f = rules(cfg)["fuel"]
    world = getattr(world, "base", world)       # map editor: the plain map's stations, the owner's edits never count here
    if _num(speed) > _num(f.get("stop_kmh"), 5):
        return None
    rad = _num(f.get("station_radius_m"), 25)
    c = _cache(world)
    if "fuel_pts" not in c:
        idx, pts = _road_index(world), []
        for s in _w(world, "fuel", []) or []:
            sx, sz = _num(s.get("x")), _num(s.get("z"))
            hit = idx.nearest(sx, sz, 80)
            pts.append((s, sx, sz) + ((hit[2], hit[3]) if hit else (sx, sz)))
        c["fuel_pts"] = pts
    best = None
    for s, sx, sz, rx, rz in c["fuel_pts"]:
        d = min(_dist(x, z, sx, sz), _dist(x, z, rx, rz))
        if d <= rad and (best is None or d < best[0]):
            best = (d, s)
    return best[1] if best else None


class FuelTank:
    """The virtual tank. Starts full at the first read (capacity = game litres / game fraction, else default_tank_l),
    goes down by the game's fuel DROPS x burn_multiplier (game refills and big jumps are ignored), up only by add()
    after the career paid for it (refuel at a station / tow). Keep it across app restarts with to_dict/from_dict."""

    def __init__(self, cfg=None, capacity=None, litres=None, car=""):
        self.f = rules(cfg)["fuel"]
        self.capacity = _num(capacity, 0.0) or None
        self.litres = None if litres is None else max(0.0, _num(litres))
        self.car = str(car or "")
        self._last = None
        self._pending_frac = None

    @property
    def empty(self):
        return self.litres is not None and self.litres <= 1e-6

    @property
    def pct(self):
        if not self.capacity or self.litres is None:
            return None
        return max(0.0, min(100.0, self.litres / self.capacity * 100.0))

    def set_car(self, name):
        """Another car: keep the tank's fill fraction (capacity is read again from the game)."""
        name = str(name or "")
        if name == self.car:
            return
        if self.car and self.capacity and self.litres is not None:
            self._pending_frac = self.litres / self.capacity
        self.car, self.capacity, self._last = name, None, None

    def read(self, game_litres, game_fraction=None):
        """Feed the game's fuel (litres, fraction 0-1). Returns the litres the virtual tank lost."""
        if game_litres is None:
            return 0.0
        g = _num(game_litres, -1.0)
        if g < 0:
            return 0.0
        if not self.capacity:
            fr = _num(game_fraction, 0.0)
            cap = g / fr if fr > 0.02 and g > 0 else _num(self.f.get("default_tank_l"), 60)
            self.capacity = round(max(10.0, min(200.0, cap)), 1)
            if self._pending_frac is not None:
                self.litres = self._pending_frac * self.capacity
                self._pending_frac = None
        if self.litres is None:
            self.litres = self.capacity
        self.litres = min(self.litres, self.capacity)
        used = 0.0
        if self._last is not None:
            drop = self._last - g
            if 0 < drop <= _num(self.f.get("max_drop_l"), 3.0):
                used = min(self.litres, drop * _num(self.f.get("burn_multiplier"), 1.0))
                self.litres -= used
        self._last = g
        return used

    def room(self):
        return max(0.0, (self.capacity or _num(self.f.get("default_tank_l"), 60)) - (self.litres or 0.0))

    def quote(self, litres):
        """(litres that fit, cost in euros) for a refuel."""
        lit = round(max(0.0, min(_num(litres), self.room())), 1)
        p = _num(self.f.get("price_per_l"), 1.89)
        return lit, int(math.ceil(round(lit * p, 6)))

    def add(self, litres):
        if self.litres is None:
            self.litres = 0.0
        cap = self.capacity or _num(self.f.get("default_tank_l"), 60)
        self.litres = min(cap, self.litres + max(0.0, _num(litres)))
        return self.litres

    def tow(self):
        """Roadside assistance after the career took the fee: tow_litres into the tank."""
        return self.add(_num(self.f.get("tow_litres"), 15))

    def to_dict(self):
        return {"capacity": self.capacity, "litres": None if self.litres is None else round(self.litres, 3),
                "car": self.car}

    @classmethod
    def from_dict(cls, d, cfg=None):
        d = d if isinstance(d, dict) else {}
        return cls(cfg, d.get("capacity"), d.get("litres"), d.get("car", ""))



def refuel_cost(litres, at_station=True, cfg=None):
    """Whole euros for a refill of the GAME tank: litres x fuel.price_per_l, + fuel.remote_pct % when it did not
    happen at a known station (default 0: the owner 2026-12-20, you refuel at the game's own petrol stations, whose spots
    may not match the OSM ones). Litres are capped at fuel.max_refuel_l."""
    f = rules(cfg)["fuel"]
    lit = max(0.0, min(_num(litres), _num(f.get("max_refuel_l"), 200)))
    pct = 0.0 if at_station else max(0.0, _num(f.get("remote_pct"), 0))
    return int(math.ceil(round(lit * _num(f.get("price_per_l"), 1.89) * (1 + pct / 100.0), 6)))


class FuelWatch:
    """THE GAME'S OWN TANK, linked to the career (the owner 2026-12-20: "in game there is already the fuel tank, link it to
    the economy, not a virtual one"; you refuel at an in-game petrol station). Feed every telemetry sample; a refill =
    the game fuel RISING by >= min_rise_l with the same car; it is finished when it has not risen for settle_s seconds,
    and feed() then returns one event {"kind": "refuel", "litres", "at_station", "station_id", "x", "z", "t"} = the
    rp_fuel payload (the career charges refuel_cost). Another car (name change) = a new baseline, never charged.
    Never reads the clock (t comes in) and never raises on odd input."""

    MIN_RISE_L = 0.3
    SETTLE_S = 3.0
    STATION_M = 40.0

    def __init__(self, cfg=None, world=None):
        self.cfg, self.world = cfg, world
        self.car, self.last, self.capacity = None, None, None
        self._start = self._peak = self._t_rise = None
        self._where = None

    @property
    def litres(self):
        return self.last

    @property
    def pct(self):
        if not self.capacity or self.last is None:
            return None
        return max(0.0, min(100.0, self.last / self.capacity * 100.0))

    @property
    def refuelling(self):
        return self._start is not None

    @property
    def empty(self):
        return self.last is not None and self.last < 0.3

    def _station(self, x, z):
        if self.world is None or x is None or z is None:
            return None
        best = None
        for s in _w(self.world, "fuel", []) or []:
            d = _dist(_num(x), _num(z), _num(s.get("x")), _num(s.get("z")))
            if d <= self.STATION_M and (best is None or d < best[0]):
                best = (d, s)
        return best[1] if best else None

    def _finish(self, t):
        added = round((self._peak or 0.0) - (self._start or 0.0), 2)
        cap = _num(rules(self.cfg)["fuel"].get("max_refuel_l"), 200)
        if self.capacity:
            cap = min(cap, self.capacity + 1.0)
        x, z = self._where or (None, None)
        self._start = self._peak = self._t_rise = None
        if added < self.MIN_RISE_L:
            return []
        st = self._station(x, z)
        return [{"kind": "refuel", "litres": round(min(added, cap), 2), "at_station": bool(st),
                 "station_id": st.get("id") if st else None,
                 "x": None if x is None else round(_num(x)), "z": None if z is None else round(_num(z)), "t": t}]

    def feed(self, t, litres, speed=0.0, car="", x=None, z=None, fraction=None):
        try:
            g = _num(litres, -1.0)
            if not math.isfinite(g) or g < 0 or g > 1000:
                return []
            fr = _num(fraction, 0.0)
            if math.isfinite(fr) and fr > 0.02 and g > 0:
                self.capacity = round(max(10.0, min(200.0, g / fr)), 1)
            car = str(car or "")
            if car != self.car:                     # another car: new baseline, a fill-up in progress is dropped
                self.car, self.last = car, g
                self._start = self._peak = self._t_rise = None
                return []
            out = []
            if self.last is not None and g > self.last + 0.02:                    # rising
                if self._start is None:
                    self._start, self._peak = self.last, g
                self._peak, self._t_rise, self._where = max(self._peak, g), t, (x, z)
            elif self._start is not None and self._t_rise is not None and _num(t) - _num(self._t_rise) >= self.SETTLE_S:
                out = self._finish(t)
            self.last = g
            return out
        except Exception:
            return []

    def flush(self, t):
        """App closing / leaving the server during a refill: report what was added so far."""
        return self._finish(t) if self._start is not None else []


# ------------------------------------------------------------------------------------------------ police
def police_eligible(cfg=None, suspended=False, wanted=0, xp=0):
    """(ok, reason) for going on police duty."""
    r = rules(cfg)
    p = r["police"]
    if not _on(r, "police"):
        return False, "police duty is not open on this server"
    if suspended:
        return False, "your licence is suspended"
    if _int(wanted) > 0:
        return False, "you are wanted yourself"
    if _num(xp) < _num(p.get("min_xp"), 300):
        return False, f"needs {_int(p.get('min_xp'), 300)} career XP"
    return True, ""


class PoliceDuty:
    """Duty on/off with the reason it is off. check() drops duty the moment the driver stops being eligible."""

    def __init__(self, cfg=None):
        self.cfg = cfg
        self.on = False
        self.reason = "off duty"

    def request(self, on, suspended=False, wanted=0, xp=0):
        if not on:
            self.on, self.reason = False, "off duty"
            return False, self.reason
        ok, why = police_eligible(self.cfg, suspended, wanted, xp)
        self.on, self.reason = ok, ("on duty" if ok else why)
        return ok, ("" if ok else why)

    def check(self, suspended=False, wanted=0, xp=0):
        """[] or [{"ev": "duty_off", "reason"}] when an on-duty officer lost eligibility."""
        if not self.on:
            return []
        ok, why = police_eligible(self.cfg, suspended, wanted, xp)
        if ok:
            return []
        self.on, self.reason = False, why
        return [{"ev": "duty_off", "reason": why}]


def _track(tr):
    out = sorted((_sample(s) for s in tr or []), key=lambda s: s[0])
    return out


def _at(track, t):
    """(x, z) of a track at time t (linear between samples, clamped to its ends)."""
    if t <= track[0][0]:
        return track[0][1], track[0][2]
    for a, b in zip(track, track[1:]):
        if a[0] <= t <= b[0]:
            u = 0.0 if b[0] == a[0] else (t - a[0]) / (b[0] - a[0])
            return a[1] + u * (b[1] - a[1]), a[2] + u * (b[2] - a[2])
    return track[-1][1], track[-1][2]


def pullover_check(officer_track, target_track, cfg=None):
    """(ok, why): the target stood still (<= stop_kmh) for stop_secs with the officer within pullover_m, either
    near (near_m) or behind it (relative to the target's last travel direction). Tracks = samples (t, x, z, speed
    [, heading]) on the same clock, last ones within fresh_s of each other."""
    p = rules(cfg)["police"]
    o, g = _track(officer_track), _track(target_track)
    if not o or not g:
        return False, "no position"
    T = g[-1][0]
    if abs(o[-1][0] - T) > _num(p.get("fresh_s"), 5):
        return False, "positions are not from the same moment"
    stop = _num(p.get("stop_kmh"), 10)
    i = len(g) - 1
    while i >= 0 and g[i][3] <= stop:
        i -= 1
    if i == len(g) - 1:
        return False, "the car is still moving"
    since = g[i + 1][0]
    if T - since < _num(p.get("stop_secs"), 5) - 0.25:
        return False, f"stopped for {T - since:.0f} s, needs {_num(p.get('stop_secs'), 5):.0f} s"
    ox, oz = _at(o, T)
    tx, tz = g[-1][1], g[-1][2]
    d = _dist(ox, oz, tx, tz)
    if d > _num(p.get("pullover_m"), 40):
        return False, f"too far away ({d:.0f} m)"
    if d <= _num(p.get("near_m"), 15):
        return True, ""
    dirv = None
    for a, b in zip(reversed(g[:i + 2]), reversed(g[:i + 1])):      # last movement before the stop
        if _dist(a[1], a[2], b[1], b[2]) > 1.0:
            dirv = (a[1] - b[1], a[2] - b[2])
            break
    if dirv is None and g[-1][4] is not None:
        dirv = (math.cos(_num(g[-1][4])), math.sin(_num(g[-1][4])))
    if dirv is None:
        return False, "get closer"
    if (ox - tx) * dirv[0] + (oz - tz) * dirv[1] < 0:
        return True, ""
    return False, "pull up behind the car"


def pullover_ok(officer_track, target_track, cfg=None):
    return pullover_check(officer_track, target_track, cfg)[0]


def bust_amounts(stars, cfg=None):
    """{"fine", "points", "officer_pay"} for busting a target with `stars` wanted stars (1-3; 0 = no bust)."""
    p = rules(cfg)["police"]
    s = _int(stars)
    fines, pts = p.get("bust_fine") or [], p.get("bust_points") or []
    if s <= 0 or not fines:
        return {"fine": 0, "points": 0, "officer_pay": 0}
    fine = _int(fines[min(s, len(fines)) - 1])
    points = _int(pts[min(s, len(pts)) - 1]) if pts else 0
    return {"fine": fine, "points": points, "officer_pay": fine * _int(p.get("officer_pct"), 50) // 100}


def bust_allowed(busts_today, same_target_today, cfg=None):
    """(ok, why) for paying one more bust to an officer today (engine/box)."""
    p = rules(cfg)["police"]
    if _int(busts_today) >= _int(p.get("busts_per_day"), 10):
        return False, "daily bust limit reached"
    if _int(same_target_today) >= _int(p.get("same_target_per_day"), 2):
        return False, "this driver was busted by you enough today"
    return True, ""


# ------------------------------------------------------------------------------------------------ map driven
def map_pct(cells, counted):
    counted = counted if isinstance(counted, (set, frozenset)) else set(counted or ())
    if not counted:
        return 0.0
    mine = cells if isinstance(cells, (set, frozenset)) else set(cells or ())
    return round(len(mine & counted) * 100.0 / len(counted), 2)


def _tiers(cfg):
    t = rules(cfg)["map"].get("tiers") or []
    out = [x for x in t if isinstance(x, dict) and _num(x.get("pct")) > 0]
    return sorted(out, key=lambda x: _num(x["pct"]))


def tiers_reached(pct, cfg=None):
    return [dict(x, n=i) for i, x in enumerate(_tiers(cfg), 1) if _num(pct) >= _num(x["pct"])]


def map_tier(pct, cfg=None):
    """{"pct", "tier" 0..n, "title", "next": {"pct", "pay", "title"} | None}."""
    ts = _tiers(cfg)
    got = tiers_reached(pct, cfg)
    cur = got[-1] if got else None
    nxt = ts[len(got)] if len(got) < len(ts) else None
    return {"pct": round(_num(pct), 2), "tier": len(got), "title": cur["title"] if cur else "",
            "next": {"pct": nxt["pct"], "pay": _int(nxt.get("pay")), "title": nxt.get("title", "")} if nxt else None}


class CellTracker:
    """Map driven. visit(x, z) records the 50 m cells the car drives through (filled in between samples up to
    max_fill_m; a bigger jump is a teleport and is not filled). take(n) hands out new cells to send (<= 200 per pos
    post); give_back() returns them after a failed send. pct() counts only cells in the counted set.
    2026-12-20 (6.1, contract 3 / review F1): a counted cell the website took waits in `hold` (cell -> when it was
    taken), out of `mine` and never sent again, until the career's count confirms it (confirm: into mine) or a day
    passes without that (release: it can be driven and sent again)."""

    def __init__(self, counted, mine=(), cell_m=CELL_M, max_fill_m=400.0):
        self.counted = counted if isinstance(counted, (set, frozenset)) else set(counted or ())
        self.cell_m = float(cell_m)
        self.max_fill = float(max_fill_m)
        self.mine = set(mine or ())
        self.pending = []
        self.hold = {}
        self._last = None

    def lift(self):
        """Forget the last position (session change / teleport): the next visit is not joined to it."""
        self._last = None

    def _add(self, cid, out):
        if cid not in self.mine and cid not in self.hold:
            self.mine.add(cid)
            self.pending.append(cid)
            out.append(cid)

    def held(self, cells, t):
        """6.1: the website took these cells at t: the counted ones wait for the career (out of mine, in hold); the
        others stay mine (the career's count never shows them). -> the cells now held."""
        out = []
        for c in cells or ():
            if c in self.counted and c not in self.hold:
                self.mine.discard(c)
                self.hold[c] = _num(t)
                out.append(c)
        return out

    def confirm(self, n=None, upto=None, cells=None):
        """6.1: held cells the career has: `cells` (its own list), else the n oldest taken at or before `upto` (its
        count grew by n; the career keeps the first cells of a day, so the oldest go first) -> into mine. -> them."""
        if cells is not None:
            got = [c for c in cells if c in self.hold]
        else:
            lim = float("inf") if upto is None else _num(upto)
            old = sorted((t, c) for c, t in self.hold.items() if t <= lim)
            got = [c for _t, c in old[:max(0, _int(n))]]
        for c in got:
            del self.hold[c]
            self.mine.add(c)
        return got

    def release(self, before):
        """6.1: held cells taken before `before` that the career never confirmed: not ours, drive them again."""
        gone = [c for c, t in self.hold.items() if t < _num(before)]
        for c in gone:
            del self.hold[c]
        return gone

    def drop(self, cells):
        """Not ours (refused, out of shape, too old to send): out of mine and hold, they can be driven again."""
        for c in cells or ():
            self.mine.discard(c)
            self.hold.pop(c, None)

    def visit(self, x, z):
        x, z = _num(x), _num(z)
        out = []
        last, self._last = self._last, (x, z)
        if last is not None:
            d = _dist(last[0], last[1], x, z)
            if 0 < d <= self.max_fill:
                n = int(math.ceil(d / (self.cell_m / 2)))
                for k in range(1, n):
                    u = k / n
                    self._add(cell_id(last[0] + u * (x - last[0]), last[1] + u * (z - last[1]), self.cell_m), out)
        self._add(cell_id(x, z, self.cell_m), out)
        return out

    def add(self, cells):
        """Cells the server already has (no re-send)."""
        for c in cells or ():
            self.mine.add(str(c))

    def take(self, n=200):
        out, self.pending = self.pending[:n], self.pending[n:]
        return out

    def give_back(self, cells):
        self.pending = list(cells or []) + self.pending

    def counted_mine(self):
        return len(self.mine & self.counted)

    def pct(self):
        return map_pct(self.mine, self.counted)

    def tier(self, cfg=None):
        return map_tier(self.pct(), cfg)


# -- newjobs --
# the special jobs (tow, parcel, VIP, lesson, treasure): evo_newjobs sets this to itself when the career or the app
# imports it. None = there are none.
NJ = None
# -- newjobs --
