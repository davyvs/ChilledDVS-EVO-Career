"""Group jobs and convoys for 2 to 4 cars (2026-12-22). One module for the engine, the website and the app; stdlib + evo_rp.

  taxi      Group transfer: everybody picks up at the same place, everybody brings their guests to the same hotel.
  convoy    Cargo convoy: load together, stay together, arrive together.
  delivery  Big delivery: one depot, two drops per car; each car gets drops of its own.
  vip       VIP escort: one car is the VIP, the others stay close to it.
  cruise    No pay: a meeting point, a leader and a destination.

WHO DECIDES WHAT
  Website (Hub): who is in a team, where everybody is, who loaded, who arrived, how long they were together. Only from
    its own position feed (POST /api/evo-app/pos); an app can ask to make / join / start / leave, never report a result.
  Career (engine_check): makes the same job again from its id, checks every part, the Nords log of every team mate, the
    daily caps, and decides the money. The entry stores the amount, so a later config never changes old pay.
  App (evo_groups_app.py): shows it.

A PARKED SECOND ACCOUNT EARNS NOTHING AND ADDS NOTHING: each car has to load, drive its own road km without a jump and
arrive (VIP escorts also have to stay close). The team bonus counts only cars that did that and were on the server.
A CAR THAT DROPS OUT RUINS NOTHING: its drops go to the others or fall away, a new leader / VIP is picked, the rest is
paid; the last one left still gets the plain pay without the team bonus.

CONFIG: one top-level key of career_config.json, OFF by default (roleplay jobs have to be on too):
  "group_jobs": {"enabled": true, "from": "2026-12-24", "changes": [{"from": "...", "pay": {"per_km": 80}}]}
  Everything in DEFAULTS can be overridden. daily_cap = paid group jobs a day, inside the normal roleplay.jobs.daily_cap.
"""
import copy
import hashlib
import json
import math
import os
import re
import threading
import time

try:
    import evo_rp as R
except ImportError:                              # the engine loads modules by path
    import importlib.util as _iu
    _s = _iu.spec_from_file_location("evo_rp", os.path.join(os.path.dirname(os.path.abspath(__file__)), "evo_rp.py"))
    R = _iu.module_from_spec(_s)
    _s.loader.exec_module(R)

ACTION = "rp_group"                              # the website's own item, one per paid driver
CODE = {"taxi": "T", "convoy": "C", "delivery": "D", "vip": "V"}
KINDS = tuple(CODE)                              # the paid ones
NAMES = {"taxi": "Group transfer", "convoy": "Cargo convoy", "delivery": "Big delivery", "vip": "VIP escort",
         "cruise": "Drive together"}
OPEN = ("near", "crew", "code")                  # who sees the team before it starts
ID_RE = re.compile(r"^gj1-(\d{8})-([TCDV])(\d{2})-([0-9a-f]{4})$")
RUN_RE = re.compile(r"^[0-9a-f]{12}$")
_PK = re.compile(r"^[0-9a-f]{32}$")
OVERLAP_S = 60                                   # as RP_JOB_OVERLAP_S
KEEP_S = 2 * 86400                               # a payout that waited longer than this is judged as this old

DEFAULTS = {
    "enabled": False, "from": "",
    "per_day": {"taxi": 4, "convoy": 3, "delivery": 3, "vip": 3},           # the day's board, the same for everybody
    "leg_km": {"taxi": [3.0, 9.0], "convoy": [3.0, 9.0], "delivery": [1.0, 5.0], "vip": [4.0, 10.0]},   # straight line
    "max_cars": 4, "drops_each": 2,
    "pay": {"per_km": 90, "per_drop": 60},       # = a normal delivery; the best solo job (taxi, 5 stars, chain) pays more
    "team_pct": {"2": 15, "3": 20, "4": 25},     # by cars that really finished; put in one pot and shared equally
    "crew_pct": 10,                              # on top when they are all of one crew
    "daily_cap": 6,
    "stop_m": 60, "stop_kmh": 5, "stop_s": 1.5,  # wider than a solo stop: four cars have to fit
    "near_m": 250, "vip_m": 200, "near_pct": 60,
    "gather_s": 1200, "window_s": 180, "away_s": 60, "lost_s": 300,
    "min_km_ratio": 0.6, "join_m": 5000, "max_avg_kmh": 160,
}


# ------------------------------------------------------------------------------------------------ rules
def rules(cfg, day=None):
    """DEFAULTS <- group_jobs <- its dated changes. cfg: the career config, or the block itself."""
    b = cfg.get("group_jobs") if isinstance(cfg, dict) and "group_jobs" in cfg else cfg
    b = b if isinstance(b, dict) else {}
    r = R._merge(copy.deepcopy(DEFAULTS), b)
    r["enabled"], r["from"] = b.get("enabled") is True, str(b.get("from") or "")
    if day:
        rows = [x for x in b.get("changes") or [] if isinstance(x, dict) and str(x.get("from") or "9999") <= day]
        for x in sorted(rows, key=lambda x: str(x["from"])):
            R._merge(r, x)
    return r


def live(cfg, day):
    """On for this day? The top-level key has to be there, enabled, with a "from" date that has come."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("group_jobs"), dict):
        return False
    r = rules(cfg, day)
    return r["enabled"] is True and R._valid_day(r["from"]) and r["from"] <= day and R.is_on(cfg, "jobs", day)


# ------------------------------------------------------------------------------------------------ the day's board
def _stop(s, km=None):
    out = {"id": s["id"], "label": str(s["label"])[:60], "x": s["x"], "z": s["z"]}
    if km is not None:
        out["km"] = km
    return out


def _froms(kind):
    return {"convoy": R.CONVOY_FROM, "delivery": R.CONVOY_FROM}.get(kind, R.TAXI_FROM)


def _plan(world, rp, g, day, kind, i):
    """(pickup, [drop]) of one job of the day, from evo_rp's reachable stops (jobs plan 2); None when none fits."""
    pool = R._stop_pool(world, R._num(rp["jobs"].get("snap_m"), 150), R.PLAN_VERSION)
    if len(pool) < 3:
        return None
    seed = ("evo-group", str(rp.get("salt") or ""), day, kind, i)
    lo, hi = [float(v) for v in g["leg_km"][kind]]
    pickup = R._ranked([s for s in pool if s["kind"] in _froms(kind)] or pool, *seed, "pickup")[0]
    if kind != "delivery":
        d = R._pick_next(pool, pickup, _froms(kind), (lo, hi), {pickup["id"]}, *seed, "drop")
        return (pickup, [d]) if d else None
    want, drops = int(g["max_cars"]) * int(g["drops_each"]), []
    near = [s for s in pool if lo * 1000 <= R._dist(pickup["x"], pickup["z"], s["x"], s["z"]) <= hi * 1000]
    for s in R._ranked(near, *seed, "drops"):
        if all(R._dist(s["x"], s["z"], d["x"], d["z"]) >= 300 for d in drops):
            drops.append(s)
            if len(drops) == want:
                break
    return (pickup, drops) if len(drops) >= 4 else None


def _check(kind, pickup, drops):
    return hashlib.sha256("|".join(["g1", kind, pickup["id"]] + [d["id"] for d in drops]).encode("utf-8")).hexdigest()[:4]


def _build(world, rp, g, day, kind, i):
    p = _plan(world, rp, g, day, kind, i)
    if p is None:
        return None
    pickup, raw = p
    rf, src, drops = R._num(rp["jobs"].get("road_factor"), 1.5), "road", []
    for s in raw:
        m, how = R._route_m(world, (pickup["x"], pickup["z"]), (s["x"], s["z"]), rf)
        src = "line" if how == "line" else src
        drops.append(_stop(s, round(m / 1000.0, 1)))
    km = drops[0]["km"] if kind != "delivery" else round(sum(d["km"] for d in drops[:2 * int(g["drops_each"])]), 1)
    title = f"{NAMES[kind]}: {pickup['label']}" + (f" to {drops[0]['label']}" if kind != "delivery" else "")
    return {"id": f"gj1-{day.replace('-', '')}-{CODE[kind]}{i:02d}-{_check(kind, pickup, raw)}", "kind": kind, "day": day,
            "title": title[:130], "pickup": _stop(pickup), "drops": drops, "km": km, "src": src}


def make_board(world, cfg, day):
    """The day's group jobs, the same for everybody. [] while off. Routing takes a moment: board_doc keeps the answer."""
    if world is None or not live(cfg, day):
        return []
    rp, g = R.rules(cfg, day), rules(cfg, day)
    out = [_build(world, rp, g, day, k, i) for k in KINDS for i in range(1, max(0, int(g["per_day"].get(k, 0))) + 1)]
    return [j for j in out if j]


def parse_id(job_id):
    m = ID_RE.match(str(job_id or ""))
    if not m:
        return None
    day = f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:]}"
    kind = next(k for k, v in CODE.items() if v == m.group(2))
    return {"day": day, "kind": kind, "i": int(m.group(3))} if R._valid_day(day) else None


def job_by_id(world, cfg, job_id):
    """The career's own copy of a job, or None when it was not on that day's board."""
    p = parse_id(job_id)
    if p is None or world is None or not live(cfg, p["day"]):
        return None
    g = rules(cfg, p["day"])
    if not 1 <= p["i"] <= int(g["per_day"].get(p["kind"], 0)):
        return None
    j = _build(world, R.rules(cfg, p["day"]), g, p["day"], p["kind"], p["i"])
    return j if j and j["id"] == job_id else None


def board_doc(cfg, day, world_fn, world_key, path):
    """What the career exports for the website and the app: {"rules", "board"} or None while off. The board is worked
    out once per day / config / world file and kept in `path`, so the relay's every-minute runs never load the map."""
    if not live(cfg, day):
        return None
    g = rules(cfg, day)
    raw = json.dumps([day, g, R.rules(cfg, day)["jobs"], str(world_key)], sort_keys=True, default=str)
    key = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("key") == key and isinstance(old.get("board"), list):
            return {"rules": g, "board": old["board"]}
    except (OSError, ValueError, AttributeError):
        pass
    board = make_board(world_fn(), cfg, day)
    if board:                                    # no map yet: try again with the next export
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"key": key, "day": day, "board": board}, f)
            os.replace(tmp, path)
        except OSError:
            pass
    return {"rules": g, "board": board}


# ------------------------------------------------------------------------------------------------ parts and money
def row_check(job, row, g):
    """(ok, why): did this car do a real part of the job? row = {"km", "drops": [index], "near", "role", "secs"}."""
    slack = 1.0 if job["src"] == "road" else 1 / 1.5         # a straight-line estimate can be too long
    ratio = float(g["min_km_ratio"]) * slack
    if job["kind"] == "delivery":
        if not row["drops"]:
            return False, "no drop of your own"
        need = min(job["drops"][i]["km"] for i in row["drops"]) * ratio
    else:
        need = job["drops"][0]["km"] * ratio
    if row["km"] < need:
        return False, "the road was not driven"
    km = min(row["km"], job["drops"][0]["km"] if job["kind"] != "delivery" else sum(job["drops"][i]["km"] for i in row["drops"]))
    if row["secs"] <= 0 or km / (row["secs"] / 3600.0) > float(g["max_avg_kmh"]):      # the paid km, as for a solo job
        return False, "too fast to be real"
    if job["kind"] == "vip" and row["role"] != "vip" and row["near"] < float(g["near_pct"]):
        return False, "not close enough to the VIP"
    return True, ""


def split(job, rows, g, same_crew=False, valid=None):
    """The money of every car: [{"ok", "why", "base", "bonus", "team"}]. Base = the car's own part. The team bonus is
    a % of everybody's base, by the number of cars that really finished, shared equally. A convoy car that did not
    stay with the others gets its base only and counts for no bonus. valid: a list of bool (the career's own checks)."""
    pay, out = g["pay"], []
    for n, row in enumerate(rows):
        ok, why = row_check(job, row, g)
        if ok and valid is not None and not valid[n]:
            ok, why = False, "not on the server"
        if job["kind"] == "delivery":
            km, drops = min(row["km"], sum(job["drops"][i]["km"] for i in row["drops"])), len(row["drops"])
        else:
            km, drops = job["drops"][0]["km"], 1
        base = int(round(km * float(pay["per_km"]) + drops * float(pay["per_drop"]))) if ok else 0
        team = ok and (job["kind"] != "convoy" or row["near"] >= float(g["near_pct"]))
        out.append({"ok": ok, "why": why, "base": base, "bonus": 0, "team": team})
    who = [o for o in out if o["team"]]
    if len(who) >= 2:
        pct = float(g["team_pct"].get(str(min(4, len(who))), 0)) + (float(g["crew_pct"]) if same_crew else 0)
        share = int(sum(o["base"] for o in who) * max(0.0, pct) / 100.0 / len(who))
        for o in who:
            o["bonus"] = share
    return out


def estimate(job, g, cars=2):
    """About what one car earns when `cars` cars finish it (the board and the HUD; the career decides the real pay)."""
    n = max(1, min(4, int(cars)))
    each = int(g["drops_each"])
    rows = []
    for i in range(n):
        drops = list(range(len(job["drops"])))[i * each:(i + 1) * each] if job["kind"] == "delivery" else []
        km = sum(job["drops"][d]["km"] for d in drops) if drops else job["drops"][0]["km"]
        rows.append({"km": km, "drops": drops, "near": 100, "role": "car", "secs": 86400 if not km else int(km * 60) + 60})
    out = split(job, rows, g)
    return int(sum(o["base"] + o["bonus"] for o in out) / n)


def clean_payload(p):
    """The shape of an rp_group item (evo_actions.validate). ValueError when it is not one."""
    bad = ValueError("bad group job")
    if not isinstance(p, dict) or parse_id(p.get("job_id")) is None or not RUN_RE.match(str(p.get("run") or "")):
        raise bad
    team, pks, me = p.get("team"), p.get("pks"), p.get("me")
    if not isinstance(team, list) or not isinstance(pks, list) or not 1 <= len(team) <= 4 or len(pks) != len(team):
        raise bad
    if isinstance(me, bool) or not isinstance(me, int) or not 0 <= me < len(team):
        raise bad
    if not all(isinstance(k, str) and _PK.match(k) for k in pks) or len(set(pks)) != len(pks):
        raise bad

    def num(v, hi):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= hi:
            raise bad
        return v
    rows = []
    for r in team:
        if not isinstance(r, dict) or r.get("role") not in ("car", "vip") or not isinstance(r.get("drops"), list):
            raise bad
        d = r["drops"]
        if len(d) > 16 or not all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < 16 for i in d) or len(set(d)) != len(d):
            raise bad
        rows.append({"km": round(num(r.get("km"), 1000), 2), "drops": sorted(d), "near": int(num(r.get("near"), 100)),
                     "role": r["role"], "secs": int(num(r.get("secs"), 86400))})
    t0, t1 = num(p.get("t0"), 4e9), num(p.get("t1"), 4e9)
    if not 1e9 <= t0 <= t1 <= t0 + 86400:
        raise bad
    return {"job_id": p["job_id"], "run": p["run"], "me": me, "team": rows, "pks": list(pks), "t0": int(t0), "t1": int(t1)}


# ------------------------------------------------------------------------------------------------ the career's side
def drive_end(params, t_now):
    """When this car's part ended (the website's clock), at most KEEP_S back, never in the future."""
    v = params.get("t1") if isinstance(params, dict) else None
    v = v if isinstance(v, (int, float)) and not isinstance(v, bool) else t_now
    return min(t_now, max(t_now - KEEP_S, v))


def engine_check(api, result, c, sid, params, base, state):
    """evo_career.rp_action for rp_group -> (entry, message). api: the few engine functions it needs (money(c, n),
    on_nords(sid, t), world(c), key(sid), locked). Roleplay on, tester and the driver's own Nords gate: checked before."""
    p, day = clean_payload(params), base["ts"][:10]
    jid = p["job_id"]
    d = parse_id(jid)
    if not live(c, day):
        raise ValueError("group jobs are not open yet")
    if api["locked"]:
        raise ValueError("your licence is suspended: pass the driving course to take jobs again")
    if not 0 <= (R.datetime.date.fromisoformat(day) - R.datetime.date.fromisoformat(d["day"])).days <= 2:
        raise ValueError("that job is from another day")
    if jid in state["jobs"]:
        raise ValueError("you already did that job")
    if p["pks"][p["me"]] != api["key"](sid):
        raise ValueError("that job is not yours")
    job = job_by_id(api["world"](c), c, jid)
    if job is None:
        raise ValueError("that job was not on the board")
    if any(i >= len(job["drops"]) for r in p["team"] for i in r["drops"]):
        raise ValueError("that drop is not part of the job")
    drops = [i for r in p["team"] for i in r["drops"]]
    if len(drops) != len(set(drops)):
        raise ValueError("one drop counts once")
    t1 = drive_end(p, base["t"])
    t0 = t1 - (p["t1"] - p["t0"])
    for o in state["jobs"].values():
        if min(t1, o["t_end"]) - max(t0, o["t_start"]) > OVERLAP_S:
            raise ValueError("job not paid: it overlaps another job of yours (one job at a time)")
    g, by = rules(c, d["day"]), {api["key"](s): s for s in result["people"]}
    sids = [by.get(k) for k in p["pks"]]
    valid = [s is not None and (s == sid or api["on_nords"](s, t1) is not False) for s in sids]
    first = split(job, p["team"], g, False, valid)
    crews = {result["people"][s].get("crew") or "" for s, o in zip(sids, first) if o["team"]}
    out = split(job, p["team"], g, len(crews) == 1 and "" not in crews, valid)
    mine = out[p["me"]]
    if not mine["ok"]:
        raise ValueError(f"job not paid: {mine['why']}")
    n = sum(1 for o in out if o["team"]) if mine["team"] else 1
    done = sum(1 for o in state["jobs"].values() if o["kind"] == "group" and o["pay"] > 0 and str(o["at"])[:10] == day)
    cap, all_cap = int(g["daily_cap"]), int(R.rules(c, day)["jobs"].get("daily_cap", 25))
    capped = done >= cap or state["job_days"].get(day, 0) >= all_cap
    total = 0 if capped else mine["base"] + mine["bonus"]
    entry = dict(base, type=ACTION, job_id=jid, run=p["run"], kind=job["kind"], day=job["day"], title=job["title"][:90],
                 pay=total, base=mine["base"], bonus=0 if capped else mine["bonus"], cars=n,
                 route_km=job["drops"][0]["km"] if job["kind"] != "delivery" else round(p["team"][p["me"]]["km"], 1),
                 t_start=round(t0, 3), t_end=round(t1, 3), mates=[s for s in sids if s and s != sid])
    if capped:
        return entry, "group job done, but you reached today's paid jobs: no pay for this one"
    return entry, f"{job['title']}: {api['money'](c, total)}" + \
        (f" (team bonus {api['money'](c, mine['bonus'])}, {n} cars)" if mine["bonus"] else "")


# ------------------------------------------------------------------------------------------------ the website's side
def _new_member(who, now):
    return {"who": who, "name": who["name"], "st": "go", "last": None, "km": 0.0, "near_s": 0.0, "all_s": 0.0, "t0": 0.0,
            "t1": 0.0, "drops": [], "hold": None, "why": "", "res": None, "join": now, "away": False}


class Hub:
    """Every team on the website. who = {"name", "crew" (id or ""), "why" (not allowed to do paid jobs, or ""),
    "bar" (not allowed at all, or ""), "done" [job ids]}. Times are the website's clock. Thread safe."""
    MAX_TEAMS = 300

    def __init__(self):
        self.lock = threading.RLock()
        self.g, self.board, self.on = copy.deepcopy(DEFAULTS), {}, False
        self.teams, self.of, self.last, self.out = {}, {}, {}, []
        self._tick_at, self._doc = 0.0, None

    def config(self, doc):
        """doc = shop.group_jobs of the career's export ({"rules", "board"}), None = off."""
        with self.lock:
            if doc is self._doc:                             # every position post asks: the same export costs nothing
                return
            self._doc = doc
            self.on = isinstance(doc, dict) and isinstance(doc.get("rules"), dict)
            if self.on:
                self.g = R._merge(copy.deepcopy(DEFAULTS), doc["rules"])
                self.board = {j["id"]: j for j in doc.get("board") or [] if isinstance(j, dict) and parse_id(j.get("id"))}

    # -- requests of an app
    def op(self, pk, who, body, now):
        """One request -> the driver's view (None = in no team). ValueError = why not (shown to the player)."""
        with self.lock:
            self._tick(now, force=True)
            op, t = body.get("op"), self._team(pk)
            if op == "leave":
                if t:
                    self._leave(t, pk, now)
                return None
            if not self.on:
                raise ValueError("group jobs are not open yet")
            if who.get("bar"):
                raise ValueError(who["bar"])
            here = self.last.get(pk)
            if here is None or now - here["t"] > 30:
                raise ValueError("your app is not sending your position: drive with it running")
            if op == "make":
                if t:
                    raise ValueError("leave your team first")
                if len(self.teams) >= self.MAX_TEAMS:
                    raise ValueError("too many teams right now: try again later")
                t = self._make(pk, who, body, here, now)
            elif op == "join":
                if t:
                    raise ValueError("leave your team first")
                t = self._join(pk, who, body, here, now)
            elif t is None:
                raise ValueError("you are not in a team")
            elif op in ("pick", "start", "go", "kick", "lead"):
                if t["host"] != pk:
                    raise ValueError("only the leader can do that")
                getattr(self, "_op_" + op)(t, body, now)
            else:
                raise ValueError("unknown request")
            self._tick(now, force=True)
            return self._view(t, pk, now) if pk in t["m"] and t["code"] in self.teams else None

    def _task(self, body, who):
        """(kind, job, meet, dest) of a make / pick request."""
        kind = body.get("kind")
        if kind == "cruise":
            pts = []
            for k in ("meet", "dest"):
                v = body.get(k)
                if not isinstance(v, list) or len(v) != 2 or not all(
                        isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) and abs(n) <= 100000 for n in v):
                    raise ValueError("pick a destination on the map first")
                pts.append([round(float(n), 1) for n in v])
            return "cruise", None, pts[0], pts[1]
        job = self.board.get(str(body.get("job_id") or ""))
        if job is None:
            raise ValueError("that job is not on today's board")
        if who.get("why"):
            raise ValueError(who["why"])
        if job["id"] in who.get("done", ()):
            raise ValueError("you already did that job today")
        return job["kind"], job, None, None

    def _make(self, pk, who, body, here, now):
        kind, job, meet, dest = self._task(body, who)
        code = None
        while code is None or code in self.teams:
            code = R.make_group_code(os.urandom(4))
        t = {"code": code, "host": pk, "open": body.get("open") if body.get("open") in OPEN else "near", "kind": kind, "job": job,
             "meet": meet, "dest": dest, "state": "lobby", "made": now, "m": {pk: _new_member(who, now)}, "kicked": [],
             "vip": None, "drops": [], "run": "", "t0": 0.0, "end": 0.0, "first": 0.0, "done_at": 0.0, "say": [], "n": 0}
        self.teams[code], self.of[pk] = t, code
        t["m"][pk]["last"] = [here["t"], here["x"], here["z"], here["v"], here["h"]]
        return t

    def _join(self, pk, who, body, here, now):
        t = self.teams.get(re.sub(r"\s+", "", str(body.get("code") or "")).upper()[:8])
        if t is None or pk in t["kicked"]:
            raise ValueError("no team with that code")
        if len(t["m"]) >= int(self.g["max_cars"]):
            raise ValueError("that team is full")
        if t["kind"] != "cruise":
            if t["state"] in ("pickup", "drive"):
                raise ValueError("that team is already on its way")
            if who.get("why"):
                raise ValueError(who["why"])
        m = t["m"][pk] = _new_member(who, now)
        m["last"] = [here["t"], here["x"], here["z"], here["v"], here["h"]]
        if t["state"] == "drive":
            m["st"] = "in"
        self.of[pk] = t["code"]
        self._say(t, "join", who["name"])
        return t

    def _op_pick(self, t, body, now):
        if t["state"] not in ("lobby", "done"):
            raise ValueError("finish this job first")
        kind, job, meet, dest = self._task(body, t["m"][t["host"]]["who"])
        self._lobby(t, now)
        t.update(kind=kind, job=job, meet=meet, dest=dest)

    def _op_start(self, t, body, now):
        if t["state"] != "lobby":
            raise ValueError("you already started")
        if t["kind"] != "cruise" and t["job"] is None:
            raise ValueError("pick a job first")
        act = [k for k, m in t["m"].items() if not m["away"]]
        if len(act) < 2:
            raise ValueError("you need at least 2 cars")
        if t["kind"] == "cruise":
            for m in t["m"].values():
                m["st"] = "in"
            t.update(state="drive", t0=now, first=0.0)
            return self._say(t, "go", "")
        for k in act:
            m, here = t["m"][k], self.last.get(k) or {}
            if m["who"].get("why"):
                raise ValueError(f"{m['name']} cannot do this job now")
            if t["job"]["id"] in m["who"].get("done", ()):
                raise ValueError(f"{m['name']} already did this job today")
            if here.get("job"):
                raise ValueError(f"{m['name']} still has another job")
        want = body.get("vip")
        t["vip"] = next((k for k in act if t["m"][k]["name"] == want), t["host"]) if t["kind"] == "vip" else None
        t.update(state="pickup", run=os.urandom(6).hex(), t0=now, end=now + float(self.g["gather_s"]), first=0.0)
        self._say(t, "start", "")

    def _op_go(self, t, body, now):
        if t["state"] != "pickup" or t["m"][t["host"]]["st"] != "in":
            raise ValueError("load your own car first")
        self._depart(t, now)

    def _named(self, t, body):
        pk = next((k for k, m in t["m"].items() if m["name"] == body.get("name") and k != t["host"] and not m.get("gone")), None)
        if pk is None:
            raise ValueError("that driver is not in your team")
        return pk

    def _op_kick(self, t, body, now):
        pk = self._named(t, body)
        t["kicked"] = (t["kicked"] + [pk])[-20:]
        self._leave(t, pk, now)

    def _op_lead(self, t, body, now):
        t["host"] = self._named(t, body)
        self._say(t, "leader", t["m"][t["host"]]["name"])

    # -- the position feed
    def feed(self, pk, who, s, now):
        """One accepted position post. s = {"x", "z", "v", "h", "job": bool (a solo job runs)}. -> what goes into the
        post's answer: {"team": view} or {"teams": [nearby teams]} or {}. who None = the export cannot be read right
        now: what was known of the driver stays (a hiccup must not throw every team out of its job)."""
        with self.lock:
            self.last[pk] = {"t": now, "x": s["x"], "z": s["z"], "v": s["v"], "h": s.get("h"), "job": bool(s.get("job"))}
            t = self._team(pk)
            if t is not None:
                m = t["m"][pk]
                prev, m["last"] = m["last"], [now, s["x"], s["z"], s["v"], s.get("h")]
                m["who"], m["away"] = who or m["who"], False
                if t["state"] in ("pickup", "drive"):
                    self._step(t, pk, m, prev, now, bool(s.get("job")))
            self._tick(now)
            t = self._team(pk)
            if t is not None:
                return {"team": self._view(t, pk, now)}
            rows = self._near(pk, who, now) if self.on and who and not who.get("bar") else []
            return {"teams": rows} if rows else {}

    def _near(self, pk, who, now):
        here, rows = self.last[pk], []
        for t in self.teams.values():
            if t["state"] != "lobby" or t["open"] == "code" or pk in t["kicked"] or len(t["m"]) >= int(self.g["max_cars"]):
                continue
            if t["kind"] != "cruise" and (t["job"] is None or who.get("why") or t["job"]["id"] in who.get("done", ())):
                continue
            h = t["m"][t["host"]]
            crew = bool(who.get("crew")) and who["crew"] == h["who"].get("crew")
            if h["away"] or not h["last"] or not (crew or t["open"] == "near"):
                continue
            d = math.hypot(h["last"][1] - here["x"], h["last"][2] - here["z"])
            if not crew and d > float(self.g["join_m"]):
                continue
            rows.append({"code": t["code"], "host": h["name"], "kind": t["kind"], "cars": len(t["m"]), "crew": crew,
                         "d": int(math.ceil(d / 100.0) * 100)})     # rounded: a team is no exact position leak
        rows.sort(key=lambda r: (not r["crew"], r["d"], r["code"]))
        return rows[:5]

    def _step(self, t, pk, m, prev, now, solo):
        if m["st"] in ("out", "there") or prev is None:
            return
        x, z, v = m["last"][1:4]
        dt, seg = max(0.0, now - prev[0]), math.hypot(x - prev[1], z - prev[2])
        jump = seg > (100.0 * dt + 50 if dt <= 20 else 60.0 * dt + 750)
        if t["kind"] == "cruise":
            if math.hypot(x - t["dest"][0], z - t["dest"][1]) <= 100:
                m["st"], m["t1"] = "there", now
                self._say(t, "there", m["name"])
            return
        if solo or m["who"].get("why"):
            return self._drop_out(t, pk, "solo" if solo else "rules", now)
        g, pick = self.g, t["job"]["pickup"]
        if t["state"] == "pickup":
            if m["st"] == "go" and self._stood(m, pick, now):
                m["st"] = "in"
                self._say(t, "in", m["name"])
            elif m["st"] == "in" and math.hypot(x - pick["x"], z - pick["z"]) > 150:
                m["st"], m["hold"] = "go", None              # drove off before the others were loaded
            return
        if m["st"] != "in":
            return
        if jump:                                             # back to the pits, a race, a teleport: the load is gone
            return self._drop_out(t, pk, "jump", now)
        m["km"] += seg / 1000.0
        self._together(t, pk, m, min(dt, 10.0), now)
        if t["kind"] == "delivery":
            i = next((i for i, d in enumerate(t["drops"]) if d["for"] == pk and not d["done"]), None)
            if i is not None and self._stood(m, t["job"]["drops"][i], now):
                t["drops"][i]["done"] = True
                m["drops"].append(i)
                m["t1"], m["hold"] = now, None
                self._say(t, "drop", m["name"])
                self._assign(t)
        elif self._stood(m, t["job"]["drops"][0], now):
            m["st"], m["t1"] = "there", now
            if not t["first"] and (t["kind"] != "vip" or pk == t["vip"]):
                t["first"] = now
            self._say(t, "there", m["name"])

    def _stood(self, m, stop, now):
        """Standing at the stop for stop_s, over at least two posts."""
        _t, x, z, v, _h = m["last"]
        if v > float(self.g["stop_kmh"]) or math.hypot(x - stop["x"], z - stop["z"]) > float(self.g["stop_m"]):
            m["hold"] = None
            return False
        if m["hold"] is None:
            m["hold"] = now
            return False
        return now - m["hold"] >= float(self.g["stop_s"])

    def _together(self, t, pk, m, dt, now):
        """Counts the seconds this car was with the others: a convoy = one chain of cars with near_m gaps, VIP = close
        to the VIP. Standing still together counts for nothing, and neither does a car the site does not see."""
        if t["kind"] not in ("convoy", "vip") or dt <= 0:
            return
        pts = {}
        for k, o in t["m"].items():
            la = o["last"]
            if o["st"] == "in" and la and now - la[0] <= 10:
                ago, d = min(5.0, now - la[0]), 0.0
                if la[4] is not None:
                    d = la[3] / 3.6 * ago                    # posts are 2 s apart: move the other car on
                pts[k] = (la[1] + math.cos(la[4] or 0) * d, la[2] + math.sin(la[4] or 0) * d, la[3])
        if len(pts) < 2 or pk not in pts:
            return
        def gap(a, b):
            return math.hypot(pts[a][0] - pts[b][0], pts[a][1] - pts[b][1])
        if t["kind"] == "vip":
            if pk == t["vip"] or t["vip"] not in pts or max(pts[pk][2], pts[t["vip"]][2]) < 10:
                return
            ok = gap(pk, t["vip"]) <= float(self.g["vip_m"])
        else:
            if max(p[2] for p in pts.values()) < 10:
                return
            seen, todo = {pk}, [pk]
            while todo:
                a = todo.pop()
                for b in pts:
                    if b not in seen and gap(a, b) <= float(self.g["near_m"]):
                        seen.add(b)
                        todo.append(b)
            ok = len(seen) * 2 > len(pts)                    # with more than half of the cars still driving
        m["all_s"] += dt
        m["near_s"] += dt if ok else 0.0

    # -- the run
    def _depart(self, t, now):
        for k in [k for k, m in t["m"].items() if m["st"] == "go"]:
            self._drop_out(t, k, "late", now, check=False)
        act = self._active(t)
        if not act:
            return self._finish(t, now)
        job = t["job"]
        for k in act:
            t["m"][k].update(t0=now, km=0.0, near_s=0.0, all_s=0.0, hold=None)
        if t["kind"] == "delivery":
            n = min(len(job["drops"]), len(act) * int(self.g["drops_each"]))
            t["drops"] = [{"for": None, "done": False} for _ in job["drops"][:n]]
            self._assign(t)
            km = 2.0 * sum(d["km"] for d in job["drops"][:n]) / len(act)
            limit = R.time_limit_s(km, int(self.g["drops_each"]) + 1) + 600
        else:
            limit = R.time_limit_s(job["drops"][0]["km"], 2) + 300
        self._new_vip(t)
        t.update(state="drive", end=now + limit)
        self._say(t, "go", "")

    def _active(self, t):
        return [k for k, m in t["m"].items() if m["st"] in ("go", "in", "there")]

    def _assign(self, t):
        """Delivery: every car with a load and no drop gets the nearest free one, so each car has its own and nobody
        drives to a drop somebody else is about to do. Cars without a drop done yet come first."""
        todo = [k for k, m in t["m"].items() if m["st"] == "in" and not m["away"]
                and not any(d["for"] == k and not d["done"] for d in t["drops"])]
        for k in sorted(todo, key=lambda k: len(t["m"][k]["drops"])):
            la = t["m"][k]["last"]
            free = [i for i, d in enumerate(t["drops"]) if d["for"] is None and not d["done"]]
            if free:
                stops = t["job"]["drops"]
                t["drops"][min(free, key=lambda i: math.hypot(stops[i]["x"] - la[1], stops[i]["z"] - la[2]))]["for"] = k

    def _release(self, t, pk):
        for d in t["drops"]:
            if d["for"] == pk and not d["done"]:
                d["for"] = None

    def _new_vip(self, t):
        if t["kind"] == "vip" and (t["vip"] not in t["m"] or t["m"][t["vip"]]["st"] == "out"):
            t["vip"] = next((k for k, m in t["m"].items() if m["st"] in ("in", "go")), None)
            if t["vip"]:
                self._say(t, "vip", t["m"][t["vip"]]["name"])

    def _drop_out(self, t, pk, why, now, check=True):
        """This car is out of the run (still in the team). The others go on with what is left."""
        m = t["m"][pk]
        if m["st"] in ("out", "there"):
            return
        mine = any(d["for"] == pk and not d["done"] for d in t["drops"])
        self._release(t, pk)
        if m["drops"] and (not mine or len(m["drops"]) >= int(self.g["drops_each"])):
            m["st"] = "there"                                # its own drops are done: back to the pits is fine, still paid
        else:
            m["st"], m["why"] = "out", why
            self._say(t, "out", m["name"])
        if t["state"] == "drive" and t["kind"] == "delivery":   # fewer cars, fewer drops
            act = self._active(t)
            keep = sum(max(0, int(self.g["drops_each"]) - len(t["m"][k]["drops"])) for k in act)
            open_ = [i for i, d in enumerate(t["drops"]) if not d["done"]]
            for i in [i for i in reversed(open_) if t["drops"][i]["for"] is None][:max(0, len(open_) - keep)]:
                t["drops"][i].update(done=True, off=True)
            self._assign(t)
        self._new_vip(t)
        if check:
            self._check_end(t, now)

    def _check_end(self, t, now):
        if t["state"] == "pickup":
            ready = [m for m in t["m"].values() if m["st"] == "in"]
            wait = [m for m in t["m"].values() if m["st"] == "go" and not m["away"]]
            if not self._active(t):
                self._finish(t, now)
            elif ready and not wait or now >= t["end"]:
                self._depart(t, now)
        elif t["state"] == "drive" and t["kind"] == "cruise":
            left = [m for m in t["m"].values() if m["st"] != "there"]
            lead = t["m"][t["host"]]
            if not left or (lead["st"] == "there" and now - lead["t1"] > 300) or now - t["t0"] > 3 * 3600:
                self._finish(t, now)
        elif t["state"] == "drive":
            driving = [m for m in t["m"].values() if m["st"] == "in"]
            if t["kind"] == "delivery":
                over = all(d["done"] for d in t["drops"])
            else:
                over = t["first"] and now >= t["first"] + float(self.g["window_s"])
            if not driving or over or now >= t["end"]:
                self._finish(t, now)

    @staticmethod
    def _near_pct(m):
        """How much of the drive this car was with the others. A few seconds together and then no signal is not enough:
        at least 30 % of the drive has to be seen."""
        seen = max(m["all_s"], 0.3 * (m["t1"] - m["t0"]))
        return int(round(100 * m["near_s"] / seen)) if seen > 0 else 0

    def _finish(self, t, now):
        """The run is over: work out who did a real part and hand each of them to the career (self.out)."""
        rows, pks = [], []
        if t["kind"] != "cruise":
            for k, m in t["m"].items():
                there = m["st"] == "there" or (t["kind"] == "delivery" and m["drops"] and m["st"] == "in")
                if there:
                    pks.append(k)
                    rows.append({"km": round(m["km"], 2), "drops": sorted(m["drops"]), "role": "vip" if k == t["vip"] else "car",
                                 "near": self._near_pct(m), "secs": int(max(1, m["t1"] - m["t0"]))})
                else:
                    m["res"] = {"ok": False, "why": m["why"] or ("nodrop" if t["kind"] == "delivery" else "late")}
            crews = {t["m"][k]["who"].get("crew") or "" for k in pks}
            good = split(t["job"], rows, self.g, len(crews) == 1 and "" not in crews)
            for n, (k, o) in enumerate(zip(pks, good)):
                m = t["m"][k]
                m["res"] = {"ok": o["ok"], "why": o["why"], "pay": o["base"] + o["bonus"], "bonus": o["bonus"]}
                if o["ok"]:
                    self.out.append({"id": t["run"] + str(n), "pk": k, "at": now, "pay": {
                        "job_id": t["job"]["id"], "run": t["run"], "me": n, "team": rows, "pks": pks,
                        "t0": int(m["t0"]), "t1": int(m["t1"])}})
        t.update(state="done", done_at=now)
        self._say(t, "end", "")

    def _lobby(self, t, now):
        for m in t["m"].values():
            m.update(st="go", km=0.0, drops=[], hold=None, why="", res=None, near_s=0.0, all_s=0.0)
        t.update(state="lobby", job=None if t["kind"] != "cruise" else t["job"], drops=[], vip=None, first=0.0, end=0.0, made=now)

    # -- members and time
    def _team(self, pk):
        t = self.teams.get(self.of.get(pk))
        return t if t is not None and pk in t["m"] else None

    def _say(self, t, ev, name):
        t["n"] += 1
        t["say"] = (t["say"] + [[t["n"], ev, name]])[-8:]

    def _leave(self, t, pk, now):
        if t["state"] in ("pickup", "drive") and t["kind"] != "cruise":
            self._drop_out(t, pk, "left", now, check=False)
        m = t["m"].pop(pk)
        self.of.pop(pk, None)
        if not t["m"] and not (m["st"] == "there" and t["state"] == "drive" and t["kind"] != "cruise"):
            self.teams.pop(t["code"], None)
            return
        if m["st"] == "there" and t["state"] == "drive" and t["kind"] != "cruise":
            t["m"][pk] = m                                   # arrived and gone: still paid with the others at the end
            m["gone"] = True
        else:
            self._say(t, "left", m["name"])
        if t["host"] == pk:
            nxt = [k for k, o in t["m"].items() if not o.get("gone")]
            nxt.sort(key=lambda k: t["m"][k]["away"])
            if nxt:
                t["host"] = nxt[0]
                self._say(t, "leader", t["m"][nxt[0]]["name"])
        self._new_vip(t)
        self._check_end(t, now)

    def tick(self, now):
        with self.lock:
            self._tick(now, force=True)

    def _tick(self, now, force=False):
        if not force and 0 <= now - self._tick_at < 1.0:
            return
        self._tick_at = now
        for k in [k for k, v in self.last.items() if now - v["t"] > 120]:
            del self.last[k]
        for code, t in list(self.teams.items()):
            try:
                self._tick_team(t, now)
            except Exception:                                # one broken team (a damaged state file) must not stop the rest
                self.teams.pop(code, None)
                for k in [k for k, c in self.of.items() if c == code]:
                    del self.of[k]

    def _tick_team(self, t, now):
        for k in list(t["m"]):
            m = t["m"].get(k)
            if m is None or m.get("gone"):
                continue
            quiet = now - (m["last"][0] if m["last"] else m["join"])
            if quiet > float(self.g["lost_s"]):
                self._leave(t, k, now)
            elif quiet > float(self.g["away_s"]) and not m["away"]:
                m["away"] = True                             # its drop goes to the others; it may still come back
                self._release(t, k)
                if t["state"] == "drive" and t["kind"] == "delivery":
                    self._assign(t)
        if t["code"] not in self.teams:
            return
        if t["state"] == "drive" and t["kind"] == "delivery":
            self._assign(t)                                  # a car that came back gets a free drop again
        if t["state"] in ("pickup", "drive"):
            self._check_end(t, now)
        if t["state"] == "done":
            for k in [k for k, m in t["m"].items() if m.get("gone")]:
                del t["m"][k]
            if not t["m"]:
                self.teams.pop(t["code"], None)
            elif now - t["done_at"] > 90:
                if t["kind"] == "cruise":
                    t["kind"], t["dest"], t["meet"] = "", None, None
                self._lobby(t, now)

    # -- what an app sees
    def _view(self, t, pk, now):
        m, job = t["m"][pk], t["job"]
        v = {"code": t["code"], "state": t["state"], "kind": t["kind"], "open": t["open"], "lead": t["host"] == pk,
             "leader": t["m"][t["host"]]["name"], "say": t["say"], "max": int(self.g["max_cars"]),
             "me": {"st": m["st"], "why": m["why"], "vip": t["vip"] == pk, "hold": m["hold"] is not None,
                    "near": int(round(100 * m["near_s"] / m["all_s"])) if m["all_s"] >= 5 else None, "drops": len(m["drops"])},
             "mates": []}
        for k, o in t["m"].items():
            if k == pk or o.get("gone"):
                continue
            la = o["last"] or [0, 0, 0, 0, None]
            v["mates"].append({"name": o["name"], "x": round(la[1], 1), "z": round(la[2], 1), "v": int(la[3]),
                               "h": None if la[4] is None else round(la[4], 2), "st": o["st"], "away": o["away"],
                               "vip": t["vip"] == k, "lead": t["host"] == k})
        if job:
            v["job"] = {"id": job["id"], "title": job["title"], "km": job["km"]}
        if t["state"] in ("pickup", "drive") and t["kind"] != "cruise":
            v["left"] = int(max(0, t["end"] - now))
        to = None
        if t["kind"] == "cruise":
            to = (t["meet"], "meet") if t["state"] == "lobby" else (t["dest"], "dest") if m["st"] == "in" else None
            to = to and {"x": to[0][0], "z": to[0][1], "label": "", "act": to[1]}
        elif job and t["state"] in ("lobby", "pickup") and m["st"] != "out":
            to = dict(job["pickup"], act="load")
        elif job and t["state"] == "drive" and m["st"] == "in":
            if t["kind"] == "delivery":
                i = next((i for i, d in enumerate(t["drops"]) if d["for"] == pk and not d["done"]), None)
                to = dict(job["drops"][i], act="drop") if i is not None else None
            else:
                to = dict(job["drops"][0], act="drop")
        if to:
            v["to"] = {k: to[k] for k in ("x", "z", "label", "act")}
        if t["drops"]:
            real = [d for d in t["drops"] if not d.get("off")]
            v["drops"] = [sum(1 for d in real if d["done"]), len(real)]
        if t["state"] == "done" and m["res"]:
            v["res"] = m["res"]
        return v

    # -- payouts for the career, and the state over a restart
    def take(self, now):
        """The payouts not handed over yet: [(id, private key, payload)]; paid(id) once the career has one."""
        with self.lock:
            self.out = [o for o in self.out if now - o["at"] < KEEP_S]
            return [(o["id"], o["pk"], copy.deepcopy(o["pay"])) for o in self.out]

    def paid(self, oid):
        with self.lock:
            self.out = [o for o in self.out if o["id"] != oid]

    def doc(self):
        with self.lock:
            return json.loads(json.dumps({"teams": list(self.teams.values()), "out": self.out}))

    def load(self, doc, now):
        """What the last run saved. Anything out of shape is left out; teams quiet for lost_s end by themselves."""
        if not isinstance(doc, dict):
            return
        with self.lock:
            for o in doc.get("out") if isinstance(doc.get("out"), list) else []:
                try:
                    if _PK.match(o["pk"]) and now - float(o["at"]) < KEEP_S and all(x["id"] != o["id"] for x in self.out):
                        self.out.append({"id": str(o["id"]), "pk": o["pk"], "at": float(o["at"]), "pay": clean_payload(o["pay"])})
                except (KeyError, TypeError, ValueError):
                    continue
            keys = set(_new_member({"name": ""}, 0))
            for t in doc.get("teams") if isinstance(doc.get("teams"), list) else []:
                try:
                    ok = (R.valid_group_code(t["code"]) and t["code"] not in self.teams and t["host"] in t["m"]
                          and t["state"] in ("lobby", "pickup", "drive", "done") and {"vip", "drops", "run", "end", "say", "n",
                          "first", "done_at", "t0", "kicked", "open", "kind", "job", "meet", "dest", "made"} <= set(t)
                          and all(_PK.match(k) and keys <= set(m) and k not in self.of for k, m in t["m"].items()))
                except (KeyError, TypeError, AttributeError):
                    ok = False
                if ok:
                    self.teams[t["code"]] = t
                    self.of.update({k: t["code"] for k, m in t["m"].items() if not m.get("gone")})
