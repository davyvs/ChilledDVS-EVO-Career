"""Special jobs for EVO Roleplay (2026-12-22): tow truck, urgent parcel, VIP drive, driving lesson, treasure hunt.

Solo jobs on evo_rp's machinery: the same job dict, stops, paid clock (from the office on), website km check and rp_job
action. Pure like evo_rp (no Tk, network or clock), next to it at home and in the app: evo_rp hands every "nj1-" job id and
every job with job["trade"] over to this module (its `# -- newjobs --` lines), so career, website and app need few hooks.

  tow       tow yard -> a broken-down car beside a driven road -> a garage. With the car on: under tow_kmh, no hard
            braking; the care gives 1-5 stars.
  parcel    parcel depot -> one address far away, a short time limit, a bonus for being fast.
  vip       chauffeur office -> the guest -> where they want to go. Stars for smooth driving.
  lesson    driving school -> 2 practice stops -> back. A learner sits next to you and copies you: stars for keeping to
            the limit. The learner's story goes on with every lesson done (texts only, in the app).
  treasure  treasure office -> 2-3 hidden places of the world data, found by a clue (what it is, how far, which way).
            A hint (button, or by itself after a while) costs one star: first the village, then the spot on the map.
Nothing of this is visible in the game (no mod API): car, guest and learner exist in the app only.

CONFIG: its own top-level key of career_config.json, "newjobs": {"enabled": false, "from": "YYYY-MM-DD", ...} over
DEFAULTS, + dated "changes" rows as in roleplay ("from" is the start date; a row cannot switch it on). Works only while roleplay.jobs is on. evo_rp.rules() carries the block.
MONEY: re-derived by the career from the job id. per_km is never above the taxi's; all bonuses together stay under a day
taxi's best (test_evo_newjobs). Level = PAID jobs of that trade, + level_pct % per level. daily_cap = paid special jobs a
day, inside jobs.daily_cap. Stars come from the app, exactly like the taxi's.
IDS: nj1-YYYYMMDD-<kind>-NN-xxxx (xxxx = a check of the stops). Changing how stops are picked needs a new prefix.
"""
import copy
import hashlib
import math
import re
import sys

import evo_rp as R

R.NJ = sys.modules[__name__]            # evo_rp hands every special job over to this module from now on

PREFIX = "nj1-"
KINDS = ("tow", "parcel", "vip", "lesson", "treasure")
WORDS = {"tow": "Tow truck", "parcel": "Urgent parcel", "vip": "VIP drive", "lesson": "Driving lesson",
         "treasure": "Treasure hunt"}
RATED = ("tow", "vip", "lesson", "treasure")            # jobs with stars
_ID = re.compile(r"^nj1-(\d{4})(\d{2})(\d{2})-(tow|parcel|vip|lesson|treasure)-(\d{2})-([0-9a-f]{4})$")

DEFAULTS = {
    "enabled": False, "from": "9999-12-31",
    "per_day": {"tow": 3, "parcel": 3, "vip": 3, "lesson": 3, "treasure": 3},
    "daily_cap": 10,                    # paid special jobs per driver per day (inside jobs.daily_cap)
    "levels": [0, 5, 15, 30, 50],       # paid jobs of the trade for level 1..5
    "level_pct": 2,                     # + this % per level above 1
    "tow": {"per_km": 95, "stars_pct": [-30, -15, 0, 5, 10], "max_avg_kmh": 100, "tow_kmh": 80,
            "leg_km": [1.0, 5.0], "time": {"base_s": 180, "kmh": 40, "per_stop_s": 45},
            "comfort": {"accel": 3.0, "brake": 4.5, "lateral": 4.0, "harsh_penalty": 6, "speeding_penalty": 10},
            "offices": ["P948590128"]},
    "parcel": {"per_km": 95, "max_avg_kmh": 140, "leg_km": [2.5, 7.0], "fast_under_pct": 75, "fast_pct": 15,
               "time": {"base_s": 90, "kmh": 55, "per_stop_s": 20}, "offices": ["P304344598"]},
    "vip": {"per_km": 95, "stars_pct": [-30, -15, 0, 10, 20], "max_avg_kmh": 120, "leg_km": [1.5, 7.0],
            "time": {"base_s": 180, "kmh": 42, "per_stop_s": 45},
            "comfort": {"accel": 3.2, "brake": 5.0, "lateral": 4.2, "harsh_penalty": 7, "speeding_penalty": 10},
            "offices": ["P3099023603"]},
    "lesson": {"per_km": 80, "stars_pct": [-20, -10, 0, 5, 15], "max_avg_kmh": 90, "leg_km": [1.0, 4.5],
               "time": {"base_s": 180, "kmh": 38, "per_stop_s": 45},
               "comfort": {"harsh_penalty": 5, "speeding_penalty": 15}, "offices": ["V:Adenau"]},
    "treasure": {"per_km": 85, "stars_pct": [-20, -10, 0, 5, 15], "max_avg_kmh": 120, "leg_km": [0.8, 7.0],
                 "clues": [2, 3], "radius_m": 70, "hint_s": 240, "show_s": 540,
                 "time": {"base_s": 600, "kmh": 25, "per_stop_s": 180}, "offices": ["P64685984"]},
}
OFFICE = {"tow": "Tow yard", "parcel": "Parcel depot", "vip": "Chauffeur office", "lesson": "Driving school",
          "treasure": "Treasure office"}
OFFICE_KINDS = {"tow": ("garage", "parts shop"), "parcel": ("supermarket", "shop"), "vip": ("hotel",),
                "lesson": ("place",), "treasure": ("attraction", "viewpoint", "museum")}      # no listed office here
GARAGES = ("garage", "car dealer")
PARCEL_TO = ("hotel", "guest house", "place", "restaurant", "attraction", "garage", "viewpoint", "car wash")
VIP_FROM = ("hotel", "guest house", "restaurant", "attraction", "place")
VIP_TO = ("hotel", "restaurant", "attraction", "viewpoint", "car dealer", "place")
CARE_FROM = {"tow": 2, "vip": 2, "lesson": 1}       # stop index from which careful driving counts
SNAP_MAX_M = 50.0                                   # treasure: a place this close to the road point players stop at

LINES = {
    "tow": ("Engine dead, family on the grass. Bring the car in gently.", "A flat battery and a very long face.",
            "It rolled to a stop and never woke up again.", "Smoke, then silence. The owner is waiting."),
    "parcel": ("It has to be there today. No excuses.", "A spare key for people locked out of their house.",
               "Papers that must be signed within the hour.", "A birthday present somebody forgot."),
    "vip": ("A singer who wants to arrive rested, not shaken.", "A business guest with a phone call to finish.",
            "A racing driver on a day off. They notice everything.", "A guest with a full glass. Good luck."),
    "lesson": ("Your learner copies how you drive. Keep to the limits.",),
    "treasure": ("Clues lead to real places. Read, think, drive.",),
}
# treasure: what the clue says about each kind of place (only kinds listed here are hidden)
RIDDLES = {
    "place": "The middle of a village.", "cafe": "Coffee and cake.", "florist": "Flowers all year.",
    "butcher": "Sausages in the window.", "hairdresser": "You leave with less hair.",
    "car wash": "Cars leave it shining.", "car dealer": "New owners for cars.", "hotel": "Many beds, one front desk.",
    "viewpoint": "Stop and look far.", "restaurant": "The kitchen is hot.", "guest house": "Sleep at somebody's home.",
    "shop": "A small shop.", "pharmacy": "Help for a headache.", "bakery": "It smells of fresh bread.",
    "garage": "Oil on the floor.", "supermarket": "Trolleys at the door.", "parts shop": "Pieces for your car.",
    "attraction": "Visitors take photos here.", "snack bar": "Quick food, no tablecloth.", "museum": "Old things on show.",
    "pub": "Cold beer, warm room.", "bar": "Open late.", "drinks shop": "Crates of bottles.",
    "clothes shop": "Try it on first.",
}
WAYS = ("to the east", "to the south-east", "to the south", "to the south-west", "to the west", "to the north-west",
        "to the north", "to the north-east")
# the lesson story: (learner, ((start, on the way, end), ...)); the end line comes with 3 stars or more
STORY = (
    ("Lotte", (
        ("My first time in a car like this. I am nervous.", "You brake before the bend. Clever.",
         "I did not scream once! Same time next week?"),
        ("I practised with a chair and a plate as the wheel.", "Is that sign for us? Fifty. Got it.",
         "My brother says I will never pass. We will see."),
        ("Today I want to learn the big road.", "You always look so far ahead. I will try that.",
         "I drove home in my head three times already."),
        ("I dreamed I hit a cow. Can we go slowly?", "No cows. Good.", "I feel calm now. That is new."),
        ("Exam tomorrow. Show me one perfect drive.", "Smooth, slow, look, go. I will remember.",
         "I passed! My brother has to wash my car for a year."))),
    ("Emil", (
        ("I am 71. My wife drove us for forty years.", "She always took this bend slower. You are both right.",
         "Not bad for an old man, is it?"),
        ("I brought coffee. Please do not spill it.", "Still full. You are a real driver.",
         "Next time I bring cake."),
        ("I want to visit my sister on my own again.", "She lives over there, behind those hills.",
         "One day soon I will drive there myself."),
        ("The young ones hoot at me. What do I do?", "Nothing at all. I like that answer.",
         "I will stay calm and let them hoot."),
        ("My last lesson. I put on a tie for it.", "I know this road now. It feels like mine.",
         "I drove to my sister today. She cried. So did I."))),
)
STORY_WEAK = "That was a bit wild. Let us try it calmer next time."
HARSH = {"tow": ("The car on the back is moving. Easy!", "Gently. The straps are tight enough."),
         "vip": ("Your guest looks up. Smoother, please.", "That was a sharp one. Your guest noticed."),
         "lesson": ("Your learner holds on tight.", "Your learner writes down: not like that.")}
SPEEDING = {"tow": "Too fast with a car on the back", "vip": "Your guest asks you to slow down",
            "lesson": "Too fast: your learner copies you"}


# ------------------------------------------------------------------------------------------------ config
def _sane(v, d):
    """v where it has the shape of the default d, else d: a typing error in the config must not stop the career."""
    if isinstance(d, dict):
        return {**v, **{k: _sane(v.get(k, x), x) for k, x in d.items()}} if isinstance(v, dict) else copy.deepcopy(d)
    if isinstance(d, list):
        ok = isinstance(v, list) and v and all(isinstance(x, str) if isinstance(d[0], str) else _is_num(x) for x in v)
        return v if ok and (isinstance(d[0], str) or d[0] == 0 or len(v) == len(d)) else copy.deepcopy(d)
    if isinstance(d, bool) or isinstance(d, str):
        return v if isinstance(v, type(d)) else d
    return v if _is_num(v) and v >= 0 else d


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _changes(blk):
    return [x for x in blk["changes"] if isinstance(x, dict)] if isinstance(blk.get("changes"), list) else []


def settings(cfg, day=None):
    """DEFAULTS <- the newjobs block <- its changes with from <= day. cfg = anything evo_rp.rules takes."""
    r = R.rules(cfg, day)
    blk = r.get("newjobs") if isinstance(r.get("newjobs"), dict) else {}
    day = day or r.day
    out = R._merge(copy.deepcopy(DEFAULTS), blk)
    out["from"] = str(blk.get("from") or DEFAULTS["from"])        # _merge skips "from"
    rows = [x for x in _changes(blk) if day and str(x.get("from") or "9999") <= day]
    for row in sorted(rows, key=lambda x: str(x["from"])):
        R._merge(out, row)
    return _sane(out, DEFAULTS)


def is_on(cfg, day=None):
    r = R.rules(cfg, day)
    day = day or r.day
    s = settings(r)
    return bool(R._on(r, "jobs") and s.get("enabled") is True and day and s["from"] <= day)


def public(cfg, day=None):
    """The block for the app (inside the public roleplay rules): every number, so app and career agree."""
    r = R.rules(cfg, day)
    blk = r.get("newjobs") if isinstance(r.get("newjobs"), dict) else {}
    out = R._merge(copy.deepcopy(DEFAULTS), blk)
    out["from"] = str(blk.get("from") or DEFAULTS["from"])
    if _changes(blk):
        out["changes"] = copy.deepcopy(_changes(blk))
    return out


def is_trade(job):
    return isinstance(job, dict) and job.get("trade") is True and job.get("kind") in KINDS


# ------------------------------------------------------------------------------------------------ levels
def level_of(n, s):
    """Level 1.. for n paid jobs of a trade; -> (level, jobs for the next level or None)."""
    steps = [R._int(x) for x in s.get("levels") or [0]]
    lv = max(1, sum(1 for x in steps if R._int(n) >= x))
    return lv, (steps[lv] if lv < len(steps) else None)


def paid_count(jobs, kind):
    """Paid jobs of one trade in the career's own job state (its s["jobs"])."""
    return sum(1 for j in jobs.values() if j.get("kind") == kind and R._int(j.get("pay")) > 0)


def paid_today(jobs, day):
    return sum(1 for j in jobs.values() if j.get("kind") in KINDS and R._int(j.get("pay")) > 0
               and str(j.get("at") or "")[:10] == day)


def card(jobs, s, day):
    """The driver's private block: {"today", "cap", kind: {"n", "level", "next"}}. s = settings() of the day, made once
    for all drivers."""
    out = {"today": paid_today(jobs, day), "cap": R._int(s.get("daily_cap"))}
    for k in KINDS:
        n = paid_count(jobs, k)
        lv, nxt = level_of(n, s)
        out[k] = {"n": n, "level": lv, "next": nxt}
    return out


# ------------------------------------------------------------------------------------------------ the board
def _office(pool, kind, s):
    by = {x["id"]: x for x in pool}
    hit = next((by[i] for i in s[kind].get("offices") or [] if i in by), None)
    if hit is None:
        near = [x for x in pool if x["kind"] in OFFICE_KINDS[kind]]
        hit = min(near, key=lambda x: (R._h("nj-office", kind, x["id"]), x["id"])) if near else None
    if hit is None:
        return None
    return dict(hit, kind="office", label=OFFICE[kind] + (f" in {hit['village']}" if hit["village"] else ""))


def _roadside(world):
    """Every point of deep driven road (evo_rp's stop spots), in a fixed order; [] without baked cells."""
    c = R._cache(world)
    if "nj_spots" not in c:
        grid = R._stop_spots(world) or {}
        c["nj_spots"] = sorted({(round(x, 1), round(z, 1)) for v in grid.values() for x, z in v})
    return c["nj_spots"]


def _village_at(world, x, z):
    best = None
    for p in R._w(world, "places", []) or []:
        if p.get("name") and p.get("kind") in ("village", "town", "hamlet", "suburb", None):
            d = R._dist(x, z, R._num(p.get("x")), R._num(p.get("z")))
            if best is None or (d, p["name"]) < best:
                best = (d, p["name"])
    return best[1] if best else ""


def _hideouts(world, pool):
    """Pool stops a clue can lead to: a kind with a riddle, the only one of its kind in its village, close to its road
    point (so searching the place in the GPS leads there)."""
    c = R._cache(world)
    if "nj_hide" in c and c["nj_hide"][0] is pool:
        return c["nj_hide"][1]
    raw = {str(p.get("id")): p for p in R._w(world, "pois", []) or []}
    raw.update({"V:" + str(p.get("name")): p for p in R._w(world, "places", []) or []})
    n = {}
    for s in pool:
        n[(s["kind"], s["village"])] = n.get((s["kind"], s["village"]), 0) + 1
    out = [s for s in pool if s["kind"] in RIDDLES and n[(s["kind"], s["village"])] == 1 and s["id"] in raw
           and R._dist(s["x"], s["z"], R._num(raw[s["id"]].get("x")), R._num(raw[s["id"]].get("z"))) <= SNAP_MAX_M]
    c["nj_hide"] = (pool, out)
    return out


def _within(stops, prev, leg, used=()):
    lo, hi = R._num(leg[0]) * 1000.0, R._num(leg[1]) * 1000.0
    return [s for s in stops if s["id"] not in used and lo <= R._dist(prev["x"], prev["z"], s["x"], s["z"]) <= hi]


def _stops(world, pool, kind, office, s, used_first, *seed):
    """The stops after the office, or None. used_first: first stops the day's earlier jobs of this trade have."""
    leg = s[kind]["leg_km"]

    def first(cands):
        return R._ranked([x for x in cands if x["id"] not in used_first] or cands, *seed, "a")[0] if cands else None
    if kind == "tow":
        lo, hi = R._num(leg[0]) * 1000.0, R._num(leg[1]) * 1000.0
        spots = [q for q in _roadside(world) if lo <= R._dist(office["x"], office["z"], q[0], q[1]) <= hi]
        if spots:
            x, z = spots[R._h(*seed, "spot") % len(spots)]
            v = _village_at(world, x, z)
            car = {"id": f"S:{x}:{z}", "kind": "breakdown", "label": "Broken-down car" + (f" near {v}" if v else ""),
                   "village": v, "x": x, "z": z}
        else:
            hit = first([x for x in _within(pool, office, leg, {office["id"]}) if x["kind"] not in GARAGES])
            if not hit:
                return None
            car = dict(hit, kind="breakdown", label="Broken-down car" + (f" near {hit['village']}" if hit["village"] else ""))
        ends = _within([x for x in pool if x["kind"] in GARAGES], car, [0.5, leg[1] * 1.5], {car["id"]})
        return [car, R._ranked(ends, *seed, "b")[0]] if ends else None
    if kind == "parcel":
        far = _within(pool, office, leg, {office["id"]})
        hit = first([x for x in far if x["kind"] in PARCEL_TO] or far)
        return [hit] if hit else None
    if kind == "vip":
        guest = first(_within([x for x in pool if x["kind"] in VIP_FROM], office, [0.3, leg[1]], {office["id"]}))
        to = _within([x for x in pool if x["kind"] in VIP_TO], guest, leg, {office["id"], guest["id"]}) if guest else []
        return [guest, R._ranked(to, *seed, "b")[0]] if to else None
    if kind == "lesson":
        a = first(_within(pool, office, leg, {office["id"]}))
        b = _within(pool, a, leg, {office["id"], a["id"]}) if a else []
        if not b:
            return None
        return [a, R._ranked(b, *seed, "b")[0], dict(office)]
    lo, hi = (R._int(v, 2) for v in s[kind].get("clues") or [2, 3])
    want, hide = lo + R._h(*seed, "n") % (max(lo, hi) - lo + 1), _hideouts(world, pool)
    out, prev = [], office
    for k in range(want):
        c = [x for x in _within(hide, prev, leg, {office["id"]})
             if all(R._dist(x["x"], x["z"], y["x"], y["z"]) > 300 for y in out + [office])]
        if not c:
            break
        prev = first(c) if k == 0 else R._ranked(c, *seed, "c", k)[0]
        out.append(prev)
    return out if len(out) >= max(1, lo) else None


def _check(kind, office, drops):
    return hashlib.sha256("|".join([PREFIX, kind, office["id"]] + [x["id"] for x in drops]).encode("utf-8")).hexdigest()[:4]


def _plan(world, r, s, day, dk, only=None):
    pool = R._stop_pool(world, R._num(r["jobs"].get("snap_m"), 150), R.PLAN_VERSION)
    out = []
    for kind in KINDS if only is None else (only,):
        office = _office(pool, kind, s)
        if office is None:
            continue
        used = set()
        for i in range(1, min(99, R._int((s.get("per_day") or {}).get(kind))) + 1):
            seed = ("evo-nj", str(r.get("salt") or ""), day, dk, kind, i)
            drops = _stops(world, pool, kind, office, s, used, *seed)
            if drops:
                used.add(drops[0]["id"])
                out.append((kind, i, office, drops, LINES[kind][R._h(*seed, "line") % len(LINES[kind])]))
    return out


def _title(kind, office, drops):
    if kind == "tow":
        return f"Tow truck: {drops[0]['label']} to {drops[1]['label']}"
    if kind == "parcel":
        return f"Urgent parcel: to {drops[0]['label']}"
    if kind == "vip":
        return f"VIP drive: {drops[0]['label']} to {drops[1]['label']}"
    if kind == "lesson":
        return f"Driving lesson: {office['village'] or 'the school'}, 2 stops and back"
    return f"Treasure hunt: {len(drops)} clues"


def _build(world, r, s, day, item, routes):
    kind, i, office, drops, line = item
    m, src, prev = 0.0, "road", office
    rf = R._num(r["jobs"].get("road_factor"), 1.5)
    for d in drops:
        if routes:
            leg, how = R._route_m(world, (prev["x"], prev["z"]), (d["x"], d["z"]), rf)
        else:
            leg, how = R._dist(prev["x"], prev["z"], d["x"], d["z"]) * rf, "line"
        m += leg
        src = "line" if how == "line" else src
        prev = d
    km = round(m / 1000.0, 1)
    t = s[kind]["time"]
    secs = R._num(t.get("base_s")) + km / max(1.0, R._num(t.get("kmh"), 45)) * 3600 + R._num(t.get("per_stop_s")) * len(drops)
    return {"id": f"{PREFIX}{day.replace('-', '')}-{kind}-{i:02d}-{_check(kind, office, drops)}", "kind": kind,
            "trade": True, "day": day, "index": i, "cargo": kind, "cargo_name": WORDS[kind],
            "title": _title(kind, office, drops), "line": line, "pickup": dict(office), "drops": [dict(d) for d in drops],
            "route_km": km, "route_src": src, "base_pay": _base(kind, km, r, s),
            "time_limit_s": int(math.ceil(secs / 10.0) * 10), "night": False, "passengers": 0, "shared": False,
            "plan": R.PLAN_VERSION}


def make_jobs(world, cfg, day, driver_key="", routes=True):
    """The special jobs of one driver's day; [] while off."""
    r = R.rules(cfg, day)
    if not is_on(r):
        return []
    s = settings(r)
    return [_build(world, r, s, day, it, routes) for it in _plan(world, r, s, day, str(driver_key or ""))]


def parse_job_id(job_id):
    m = _ID.match(str(job_id or ""))
    if not m:
        return None
    day = "-".join(m.group(1, 2, 3))
    if not R._valid_day(day) or int(m.group(5)) < 1:
        return None
    return {"day": day, "kind": m.group(4), "index": int(m.group(5)), "check": m.group(6)}


def job_by_id(world, cfg, job_id, driver_key="", routes=True):
    p = parse_job_id(job_id)
    r = R.rules(cfg, p["day"]) if p else None
    if not p or not is_on(r):
        return None
    s = settings(r)
    for it in _plan(world, r, s, p["day"], str(driver_key or ""), p["kind"]):
        if it[1] == p["index"]:
            return _build(world, r, s, p["day"], it, routes) if _check(it[0], it[2], it[3]) == p["check"] else None
    return None


# ------------------------------------------------------------------------------------------------ pay and checks
def _base(kind, km, r, s):
    per = min(R._num(s[kind].get("per_km")), R._num(r["jobs"]["taxi"].get("per_km"), 110))     # never above the taxi's
    return int(round(km * per))


def pay_breakdown(job, result, cfg=None):
    """evo_rp.pay_breakdown for a special job, + "level". result["trade_done"] = paid jobs of this trade before it (the
    career's own count)."""
    r = R.rules(cfg, job.get("day"))
    s, res, kind = settings(r), result or {}, job["kind"]
    out = {"base": 0, "time_bonus": 0, "stars": 0, "chain": 0, "convoy": 0, "level": 0, "total": 0,
           "pcts": {"time": 0, "stars": 0, "chain": 0, "convoy": 0, "level": 0}}
    if res.get("status", "done") != "done":
        return out
    base, pct, t = _base(kind, R._num(job.get("route_km")), r, s), out["pcts"], s[kind]
    if 0 < R._num(res.get("secs"), -1) <= R._num(job.get("time_limit_s")) * R._num(t.get("fast_under_pct")) / 100.0:
        pct["time"] = R._num(t.get("fast_pct"))
    table = t.get("stars_pct") or []
    if kind in RATED and 1 <= R._int(res.get("stars"), 3) <= len(table):
        pct["stars"] = R._num(table[R._int(res.get("stars"), 3) - 1])
    ch = r["jobs"]["chain"]
    pct["chain"] = min(R._num(ch.get("max_pct"), 25), R._num(ch.get("pct_per_job"), 5) * max(0, R._int(res.get("chain"))))
    pct["level"] = (level_of(res.get("trade_done"), s)[0] - 1) * max(0.0, R._num(s.get("level_pct")))
    out["base"] = base
    for k, name in (("time", "time_bonus"), ("stars", "stars"), ("chain", "chain"), ("level", "level")):
        out[name] = int(round(base * pct[k] / 100.0))
    out["total"] = max(0, base + out["time_bonus"] + out["stars"] + out["chain"] + out["level"])
    return out


def _stars_at(comfort, r):
    for i, v in enumerate(r["jobs"]["comfort"].get("stars_at") or [90, 75, 55, 35]):
        if comfort >= R._num(v):
            return max(1, 5 - i)
    return 1


def check_result(job, result, cfg=None):
    """(ok, why): evo_rp's own checks (time, km, average, events), then this trade's: its lower top speed, its stars."""
    r = R.rules(cfg, job.get("day"))
    s, res, kind = settings(r), dict(result or {}), job["kind"]
    st = res.pop("stars", None)
    ok, why = R.check_result(dict(job, kind="delivery", trade=False), res, r)
    if not ok:
        return ok, why
    avg = R._num(job.get("route_km")) / (R._num(res.get("secs")) / 3600.0)
    if avg > R._num(s[kind].get("max_avg_kmh"), 120):
        return False, "driven too fast for this job"
    if kind not in RATED:
        return (True, "") if st in (None, 0) else (False, "this job has no stars")
    if not isinstance(st, int) or isinstance(st, bool) or not 1 <= st <= 5:
        return False, "this job needs 1-5 stars"
    if kind == "lesson":                # every speeding event of a lesson costs comfort: 5 stars and 6 events do not fit
        pen = R._num(s[kind]["comfort"].get("speeding_penalty"))
        if st > _stars_at(100 - pen * R._int(res.get("events")), r):
            return False, "the stars do not fit the drive"
    return True, ""


# ------------------------------------------------------------------------------------------------ the running job
class _Slow:
    """The world's speed limit, never above `top` (a car on the back)."""

    def __init__(self, world, top):
        self.world, self.top = world, top

    def limit_at(self, x, z, heading):
        fn = getattr(self.world, "limit_at", None)
        lim = fn(x, z, heading) if callable(fn) else None
        return min(self.top, R._num(lim)) if lim else self.top


class TradeRun(R.JobRun):
    """evo_rp.JobRun for a special job: careful driving counts from CARE_FROM on; the treasure hunt has hints; a drive
    the career would refuse ends as failed here, with the reason."""

    def __init__(self, job, cfg=None, t0=0.0, world=None):
        super().__init__(job, cfg, t0, world)
        self.s = settings(self.r)
        self.kind = job["kind"]
        t = self.s[self.kind]
        self.j = dict(self.j, comfort=dict(self.j["comfort"], **(t.get("comfort") or {})))
        if t.get("radius_m"):
            self.j["stop_radius_m"] = t["radius_m"]
        self.hints = 0                  # used in this job: one star each
        self.hint_n = 0                 # for the clue being searched: 1 = the village, 2 = the spot on the map
        self.clue_t = None              # when this clue was given

    @property
    def taxi(self):                     # JobRun's word for "careful driving counts now"
        return self.next >= CARE_FROM.get(self.kind, 99)

    def _sick_check(self, out):
        pass

    def stars(self):
        return max(1, 5 - self.hints) if self.kind == "treasure" else super().stars()

    def hidden(self):
        """The next stop must not be shown (a clue still to solve)."""
        return self.kind == "treasure" and not self.finished and self.next >= 1 and self.hint_n < 2

    def hint(self, t):
        """The next hint for this clue -> events."""
        if not self.hidden():
            return []
        self.hint_n += 1
        self.hints += 1
        return [{"ev": "hint", "n": self.hint_n}]

    def tick(self, t):
        ev = super().tick(t)
        if not ev and self.hidden() and self.clue_t is not None:
            waited = R._num(t) - self.clue_t
            if waited > R._num(self.s["treasure"].get(("hint_s", "show_s")[self.hint_n]), 600):
                ev = self.hint(t)
        return ev

    def feed(self, t, x, z, speed, heading=None, fuel=None):
        hint = [] if self.finished else self.tick(t)        # super().feed returns at once on any tick event
        if self.finished:
            return hint
        if self.kind == "tow" and self.taxi and not isinstance(self.world, _Slow):
            self.world = _Slow(self.world, R._num(self.s["tow"].get("tow_kmh"), 80))
        ev = hint + super().feed(t, x, z, speed, heading, fuel)
        if any(e["ev"] in ("picked_up", "dropped") for e in ev):
            self.clue_t, self.hint_n = R._num(t), 0
        if self.state == "done":
            p = R.job_action(self.job, self.result())
            ok, why = check_result(self.job, p, self.r)
            if not ok:
                ev = [e for e in ev if e["ev"] != "done"] + self._fail(t, why)
        return ev

    def result(self):
        out = super().result()
        out["stars"] = self.stars() if self.kind in RATED else None
        return out


def run_for(job, cfg=None, t0=0.0, world=None):
    return (TradeRun if is_trade(job) else R.JobRun)(job, cfg, t0=t0, world=world)


# ------------------------------------------------------------------------------------------------ texts for the app
def clue(job, n):
    """Clue n (1..) in words: what it is, how far and which way from the stop before it."""
    stops = [job["pickup"]] + job["drops"]
    a, b = stops[n - 1], stops[n]
    d = R._dist(a["x"], a["z"], b["x"], b["z"])
    way = WAYS[int(round(math.atan2(b["z"] - a["z"], b["x"] - a["x"]) / (math.pi / 4))) % 8]
    far = "Less than 1 km" if d < 950 else f"About {d / 1000.0:.0f} km"
    return f"{RIDDLES.get(b['kind'], 'A hidden place.')} {far} {way}."


def hint_text(run):
    if run.hint_n < 1:
        return ""
    v = run.stops[run.next].get("village")
    return f"Hint: {v}" if v else "Hint: near the road"


def lesson_part(n_done):
    """(learner, (start, on the way, end), lesson number) of the lesson after n_done lessons."""
    per = len(STORY[0][1])
    who, parts = STORY[(n_done // per) % len(STORY)]
    return who, parts[n_done % per], n_done % per + 1


def hidden(run):
    return isinstance(run, TradeRun) and run.hidden()


def stops_line(job):
    if job["kind"] == "treasure":
        return f"From {job['pickup']['label']} \u2192 to {len(job['drops'])} hidden places"
    if job["kind"] == "lesson":
        return f"{job['drops'][0]['label']}, {job['drops'][1]['label']} and back to the school"
    return ""


def where(run):
    """The running stop in words for the jobs page (never gives a hidden place away)."""
    if hidden(run):
        h = hint_text(run)
        return clue(run.job, run.next) + (f" {h}." if h else "")
    tg = run.target()
    return tg["label"] if tg else ""


def done_n(mine, kind):
    """Paid jobs of a trade in the career's answer (the driver's "trades" block)."""
    b = mine.get("trades") if isinstance(mine, dict) else None
    b = b.get(kind) if isinstance(b, dict) else None
    return max(0, R._int(b.get("n"))) if isinstance(b, dict) else 0


def on_event(core, ev, now):
    """RPCore._job_events' line for a special job. True = said here, nothing more to say."""
    run, k = core.run, ev.get("ev")
    if not isinstance(run, TradeRun):
        return False
    kind, n = run.kind, run.next

    def say(text, how="ok", **kw):
        core.toast(how, text, voice=text, **kw)
    if k == "waiting" and kind == "treasure" and n >= 1:
        say("You found something: hold still", "info")
    elif k in ("picked_up", "dropped") and not (k == "dropped" and run.finished):
        nxt = run.stops[ev["stop"] + 1 if k == "dropped" else 1]["label"]
        if kind == "vip" and k == "picked_up" and getattr(core, "car_dirty", False):
            run.star_cap = max(1, R._int(run.j["comfort"].get("dirty_max_stars"), 2))
            core.toast("warn", f"The car is dirty: max {run.star_cap} stars. Wash it at a fuel station")
        if kind == "treasure":
            say(("Found it! " if k == "dropped" else "") + f"Clue {n} of {len(run.stops) - 1}: {clue(run.job, n)}")
        elif kind == "lesson":
            who, part, nr = lesson_part(done_n(core.mine, "lesson"))
            if k == "picked_up":
                say(f"Lesson {nr} with {who}: \u201c{part[0]}\u201d")
            elif ev["stop"] == 1:
                say(f"{who}: \u201c{part[1]}\u201d")
            else:
                say(f"Stop {ev['stop']} done. Next: {nxt}")
        elif kind == "tow":
            say(f"Fetch the car. Next: {nxt}" if k == "picked_up" else
                f"Car loaded. Stay under {R._num(run.s['tow'].get('tow_kmh'), 80):.0f} km/h, brake softly. Next: {nxt}")
        elif kind == "vip":
            say(f"Pick up your guest. Next: {nxt}" if k == "picked_up" else f"Your guest is in. Drive smoothly. Next: {nxt}")
        else:
            say(f"Parcel loaded. Be quick. Next: {nxt}")
    elif k == "hint":
        say(hint_text(run) if run.hint_n == 1 else "The place is on your map now", "info")
    elif k == "speeding":
        if run.taxi:
            say(SPEEDING[kind], "warn", key="trade-speed", every=20)
    elif k == "harsh":
        if now - core._harsh_t > 15:
            core._harsh_t = now
            say(HARSH[kind][run.harsh % len(HARSH[kind])], "warn")
    elif k == "done" and kind == "lesson":
        who, part, _nr = lesson_part(done_n(core.mine, "lesson"))
        core.toast("info", f"{who}: \u201c{part[2] if run.stars() >= 3 else STORY_WEAK}\u201d")
        return False
    else:
        return False
    return True


def view(core, v, now):
    """RPCore.job_view's answer in this trade's words."""
    run = core.run
    if v is None or not isinstance(run, TradeRun):
        return v
    kind, i, last = run.kind, max(0, min(run.next, len(run.stops) - 1)), len(run.stops) - 1
    label = run.stops[i]["label"]
    far = v["main"][v["main"].rfind(" \u00b7 "):] if " \u00b7 " in v["main"] else ""
    v["head"] = f"{WORDS[kind].upper()} \u00b7 " + (f"STOP {i} OF {last}" if i else "START")
    main, who = {
        ("tow", 1): (f"Fetch the car: {label}", "The car"), ("tow", 2): (f"Bring the car to {label}", "The garage"),
        ("parcel", 1): (f"Parcel to {label}", "The address"),
        ("vip", 1): (f"Pick up your guest: {label}", "Your guest"), ("vip", 2): (f"Guest to {label}", "The address"),
        ("treasure", i): ("The place is on your map now", "The place"),
    }.get((kind, i), (f"Drive to {label}", "The stop")) if i else (f"Drive to {label}", "The office")
    v["main"] = main + far
    if v["at"]:
        rule = f"Stop here (under {R._num(run.j.get('stop_kmh'), 5):g} km/h for {R._num(run.j.get('stop_secs'), 3):g} s)"
        v["info"] = rule if v["info"].startswith("Stop") else v["info"]
        v["prompt"] = rule if str(v["prompt"]).startswith("Stop") else v["prompt"]
    elif v["prompt"]:
        v["prompt"] = re.sub(r"^\w[\w\-]* (?=on your|behind you)", who + " ", v["prompt"])
    v["taxi"] = kind in ("vip", "lesson")
    v["stars"] = (run.stars(), int(round(run.comfort))) if run.taxi else None
    v["care_word"] = "care" if kind == "tow" else "comfort"
    if kind == "treasure":              # the map never marks the places still to be found
        v["stops"] = [m for m in v["stops"] if m[3] == i]
    if hidden(run):
        h = hint_text(run)
        v.update(main=f"Clue {i} of {last}: {clue(run.job, i)}", side=None, dist=None, near=False, at=False, stops=[],
                 prompt=None, hold=None)
        left = run.time_left(now)
        if left is not None and not core.away:
            v["info"] = f"{max(0, int(left)) // 60}:{max(0, int(left)) % 60:02d} left"
        if h:
            v["info"] += " \u00b7 " + h
    if kind == "treasure" and i and run.wait_since is not None:
        v.update(prompt="Hold still", near=True, at=True,
                 hold=max(0.0, min(1.0, (now - run.wait_since) / max(0.1, R._num(run.j.get("stop_secs"), 3)))))
    return v


# ------------------------------------------------------------------------------------------------ Spanish (evo_i18n.add)
ES = {
    "Tow truck": "Grúa", "Urgent parcel": "Paquete urgente", "VIP drive": "Viaje VIP", "Driving lesson": "Clase de conducir",
    "Treasure hunt": "Búsqueda del tesoro", "Special jobs": "Especiales", "Hint (-1 star)": "Pista (-1 estrella)",
    "{0}  care {1}": "{0}  cuidado {1}", "level {0}": "nivel {0}", "level {0} {1}": "nivel {0} {1}", "START": "INICIO",
    "{0} \u00b7 STOP {1} OF {2}": "{0} \u00b7 PARADA {1} DE {2}",
    "{0} special today \u00b7 {1} paid a day": "{0} especiales hoy \u00b7 {1} pagados al día",
    "Tow yard in {0}": "Base de grúas en {0}", "Parcel depot in {0}": "Almacén de paquetes en {0}",
    "Chauffeur office in {0}": "Oficina de chóferes en {0}", "Driving school in {0}": "Autoescuela en {0}",
    "Treasure office in {0}": "Oficina del tesoro en {0}", "Broken-down car near {0}": "Coche averiado cerca de {0}",
    "Broken-down car": "Coche averiado", "Tow yard": "Base de grúas", "Parcel depot": "Almacén de paquetes",
    "Chauffeur office": "Oficina de chóferes", "Driving school": "Autoescuela", "Treasure office": "Oficina del tesoro",
    "Tow truck: {0} to {1}": "Grúa: {0} a {1}", "Urgent parcel: to {0}": "Paquete urgente: a {0}",
    "VIP drive: {0} to {1}": "Viaje VIP: {0} a {1}",
    "Driving lesson: {0}, 2 stops and back": "Clase de conducir: {0}, 2 paradas y vuelta",
    "Treasure hunt: {0} clues": "Búsqueda del tesoro: {0} pistas",
    "From {0} \u2192 to {1} hidden places": "De {0} \u2192 a {1} lugares ocultos",
    "{0}, {1} and back to the school": "{0}, {1} y vuelta a la autoescuela",
    "Engine dead, family on the grass. Bring the car in gently.": "Motor muerto, la familia en la hierba. Trae el coche con cuidado.",
    "A flat battery and a very long face.": "Una batería muerta y una cara muy larga.",
    "It rolled to a stop and never woke up again.": "Se paró rodando y no volvió a despertar.",
    "Smoke, then silence. The owner is waiting.": "Humo y luego silencio. El dueño espera.",
    "It has to be there today. No excuses.": "Tiene que llegar hoy. Sin excusas.",
    "A spare key for people locked out of their house.": "Una llave de repuesto para gente que se quedó fuera de casa.",
    "Papers that must be signed within the hour.": "Papeles que hay que firmar en menos de una hora.",
    "A birthday present somebody forgot.": "Un regalo de cumpleaños que alguien olvidó.",
    "A singer who wants to arrive rested, not shaken.": "Un cantante que quiere llegar descansado, no agitado.",
    "A business guest with a phone call to finish.": "Un cliente de negocios con una llamada por terminar.",
    "A racing driver on a day off. They notice everything.": "Un piloto en su día libre. Se da cuenta de todo.",
    "A guest with a full glass. Good luck.": "Un cliente con la copa llena. Suerte.",
    "Your learner copies how you drive. Keep to the limits.": "Tu alumno copia cómo conduces. Respeta los límites.",
    "Clues lead to real places. Read, think, drive.": "Las pistas llevan a lugares reales. Lee, piensa, conduce.",
    "The middle of a village.": "El centro de un pueblo.", "Coffee and cake.": "Café y tarta.",
    "Flowers all year.": "Flores todo el año.", "Sausages in the window.": "Salchichas en el escaparate.",
    "You leave with less hair.": "Sales con menos pelo.", "Cars leave it shining.": "Los coches salen brillando.",
    "New owners for cars.": "Nuevos dueños para coches.", "Many beds, one front desk.": "Muchas camas, una recepción.",
    "Stop and look far.": "Para y mira a lo lejos.", "The kitchen is hot.": "La cocina está caliente.",
    "Sleep at somebody's home.": "Dormir en casa de alguien.", "A small shop.": "Una tienda pequeña.",
    "Help for a headache.": "Ayuda para el dolor de cabeza.", "It smells of fresh bread.": "Huele a pan recién hecho.",
    "Oil on the floor.": "Aceite en el suelo.", "Trolleys at the door.": "Carritos en la puerta.",
    "Pieces for your car.": "Piezas para tu coche.", "Visitors take photos here.": "Los visitantes hacen fotos aquí.",
    "Quick food, no tablecloth.": "Comida rápida, sin mantel.", "Old things on show.": "Cosas antiguas a la vista.",
    "Cold beer, warm room.": "Cerveza fría, sala cálida.", "Open late.": "Abierto hasta tarde.",
    "Crates of bottles.": "Cajas de botellas.", "Try it on first.": "Pruébatelo antes.", "A hidden place.": "Un lugar oculto.",
    "to the east": "al este", "to the south-east": "al sureste", "to the south": "al sur", "to the south-west": "al suroeste",
    "to the west": "al oeste", "to the north-west": "al noroeste", "to the north": "al norte",
    "to the north-east": "al noreste",
    "{0} About {1} km {2}.": "{0} A unos {1} km {2}.", "{0} Less than 1 km {1}.": "{0} A menos de 1 km {1}.",
    "{0} About {1} km {2}. Hint: {3}.": "{0} A unos {1} km {2}. Pista: {3}.",
    "{0} Less than 1 km {1}. Hint: {2}.": "{0} A menos de 1 km {1}. Pista: {2}.",
    "Clue {0} of {1}: {2}": "Pista {0} de {1}: {2}", "Found it! Clue {0} of {1}: {2}": "¡Encontrado! Pista {0} de {1}: {2}",
    "Hint: {0}": "Pista: {0}", "Hint: near the road": "Pista: cerca de la carretera",
    "The place is on your map now": "El lugar ya está en tu mapa",
    "You found something: hold still": "Has encontrado algo: no te muevas",
    "Lesson {0} with {1}: \u201c{2}\u201d": "Clase {0} con {1}: «{2}»",
    "Fetch the car. Next: {0}": "Ve a por el coche. Siguiente: {0}",
    "Car loaded. Stay under {0} km/h, brake softly. Next: {1}": "Coche cargado. Máx. {0} km/h, frena suave. Siguiente: {1}",
    "Pick up your guest. Next: {0}": "Recoge a tu cliente. Siguiente: {0}",
    "Your guest is in. Drive smoothly. Next: {0}": "Tu cliente está a bordo. Conduce suave. Siguiente: {0}",
    "Parcel loaded. Be quick. Next: {0}": "Paquete cargado. Date prisa. Siguiente: {0}",
    "Fetch the car: {0}": "Ve a por el coche: {0}", "Bring the car to {0}": "Lleva el coche a {0}",
    "Parcel to {0}": "Paquete a {0}", "Pick up your guest: {0}": "Recoge a tu cliente: {0}", "Guest to {0}": "Cliente a {0}",
    "Drive to {0}": "Conduce a {0}",
    "The office": "La oficina", "The car": "El coche", "The garage": "El taller", "The address": "La dirección",
    "Your guest": "Tu cliente", "The place": "El lugar", "The stop": "La parada",
    "Stop here (under {0} km/h for {1} s)": "Para aquí (menos de {0} km/h durante {1} s)",
    "The car on the back is moving. Easy!": "El coche de atrás se mueve. ¡Suave!",
    "Gently. The straps are tight enough.": "Con cuidado. Las correas ya van justas.",
    "Your guest looks up. Smoother, please.": "Tu cliente levanta la vista. Más suave, por favor.",
    "That was a sharp one. Your guest noticed.": "Eso fue brusco. Tu cliente lo ha notado.",
    "Your learner holds on tight.": "Tu alumno se agarra fuerte.",
    "Your learner writes down: not like that.": "Tu alumno apunta: así no.",
    "Too fast with a car on the back": "Demasiado rápido con un coche detrás",
    "Your guest asks you to slow down": "Tu cliente te pide ir más despacio",
    "Too fast: your learner copies you": "Demasiado rápido: tu alumno te copia",
    "driven too fast for this job": "demasiado rápido para este trabajo",
    "this job has no stars": "este trabajo no tiene estrellas", "this job needs 1-5 stars": "este trabajo necesita 1-5 estrellas",
    "the stars do not fit the drive": "las estrellas no encajan con el viaje",
    "job done, but that is {0} paid special jobs today: no pay for this one":
        "trabajo hecho, pero ya van {0} trabajos especiales pagados hoy: este no se paga",
    "{0}; {1} level {2} reached": "{0}; {1}: nivel {2} alcanzado",
    "That was a bit wild. Let us try it calmer next time.": "Ha sido un poco salvaje. La próxima vez, con más calma.",
    "My first time in a car like this. I am nervous.": "Mi primera vez en un coche así. Estoy nerviosa.",
    "You brake before the bend. Clever.": "Frenas antes de la curva. Qué listo.",
    "I did not scream once! Same time next week?": "¡No he gritado ni una vez! ¿La semana que viene a la misma hora?",
    "I practised with a chair and a plate as the wheel.": "He practicado con una silla y un plato de volante.",
    "Is that sign for us? Fifty. Got it.": "¿Esa señal es para nosotros? Cincuenta. Entendido.",
    "My brother says I will never pass. We will see.": "Mi hermano dice que nunca aprobaré. Ya veremos.",
    "Today I want to learn the big road.": "Hoy quiero aprender la carretera grande.",
    "You always look so far ahead. I will try that.": "Siempre miras muy lejos. Voy a probarlo.",
    "I drove home in my head three times already.": "Ya he conducido a casa tres veces en mi cabeza.",
    "I dreamed I hit a cow. Can we go slowly?": "Soñé que chocaba con una vaca. ¿Vamos despacio?",
    "No cows. Good.": "Ni una vaca. Bien.", "I feel calm now. That is new.": "Ahora estoy tranquila. Eso es nuevo.",
    "Exam tomorrow. Show me one perfect drive.": "Mañana es el examen. Enséñame un viaje perfecto.",
    "Smooth, slow, look, go. I will remember.": "Suave, despacio, mira, sigue. Me acordaré.",
    "I passed! My brother has to wash my car for a year.": "¡He aprobado! Mi hermano me lavará el coche un año.",
    "I am 71. My wife drove us for forty years.": "Tengo 71 años. Mi mujer condujo cuarenta años por los dos.",
    "She always took this bend slower. You are both right.": "Ella tomaba esta curva más despacio. Los dos tenéis razón.",
    "Not bad for an old man, is it?": "No está mal para un viejo, ¿verdad?",
    "I brought coffee. Please do not spill it.": "He traído café. No lo derrames, por favor.",
    "Still full. You are a real driver.": "Sigue lleno. Eres un piloto de verdad.",
    "Next time I bring cake.": "La próxima vez traigo tarta.",
    "I want to visit my sister on my own again.": "Quiero volver a visitar a mi hermana yo solo.",
    "She lives over there, behind those hills.": "Vive allí, detrás de esas colinas.",
    "One day soon I will drive there myself.": "Pronto conduciré hasta allí yo mismo.",
    "The young ones hoot at me. What do I do?": "Los jóvenes me pitan. ¿Qué hago?",
    "Nothing at all. I like that answer.": "Nada de nada. Me gusta esa respuesta.",
    "I will stay calm and let them hoot.": "Estaré tranquilo y que piten.",
    "My last lesson. I put on a tie for it.": "Mi última clase. Me he puesto corbata.",
    "I know this road now. It feels like mine.": "Ya conozco esta carretera. La siento mía.",
    "I drove to my sister today. She cried. So did I.": "Hoy conduje hasta mi hermana. Ella lloró. Yo también.",
}
for _who, _parts in STORY:              # "Lotte: "...""  as whole texts: a general template must not take them apart
    for _x in [x for part in _parts for x in part] + [STORY_WEAK]:
        ES[f"{_who}: \u201c{_x}\u201d"] = f"{_who}: \u00ab{ES[_x]}\u00bb"
for _en, _es in {"Garage": "Taller", "Hotel": "Hotel", "Guest house": "Pensión", "Restaurant": "Restaurante", "Shop": "Tienda",
                 "Supermarket": "Supermercado", "Car dealer": "Concesionario", "Car wash": "Lavado de coches",
                 "Attraction": "Atracción", "Viewpoint": "Mirador", "Cafe": "Café", "Bakery": "Panadería",
                 "Pharmacy": "Farmacia", "Florist": "Floristería", "Butcher": "Carnicería", "Snack bar": "Cafetería",
                 "Drinks shop": "Tienda de bebidas", "Parts shop": "Tienda de recambios", "Hairdresser": "Peluquería",
                 "Clothes shop": "Tienda de ropa"}.items():      # the world data's stop names: "Hotel in Adenau", "Shop, <street>"
    ES[_en + " in {0}"], ES[_en + ", {0}"] = _es + " en {0}", _es + ", {0}"
