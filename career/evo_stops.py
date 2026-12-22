"""ChilledDVS EVO police stops between players (2026-12-21): pull over, papers, warning, fine, let go, arrest.

Two halves, both pure (stdlib only, no file or network I/O, no wall clock: every call takes the time it decides for):
- the career's half (evo_career.py): dated rules, what a stop may cost or pay, the counters behind the daily caps;
- the website's half (server.py): class Stops, the live state of every stop and checkpoint. It works on the website's
  own live tracks (server._EVO_RP_LIVE). The website decides distance, speed and time; from an app come only wishes
  ("stop the driver ahead", "fine level 1") and "I show the countdown now".

Fair play, in one place: only drivers with roleplay on whose app shows stops (it says so in every position post); new
drivers are left alone (shield_xp); a break after every stop (per pair and per driver) and caps per day; a fine needs
a speed the website saw itself on a road with a known limit (or a suspended licence); the officer earns the same small
amount for a warning, a fine and letting go; a stop nobody's app showed never counts as driving off.

settings(c) is None while police_stops.changes holds no row: then nothing of this exists.
A row: {"from": "YYYY-MM-DD HH:MM:SS" (local), "enabled": true, ...only the keys it changes}. DEFAULTS never change
after release: a change is a new dated row.
"""
import datetime
import json
import math
import re

DEFAULTS = {
    "enabled": False,
    # the stop, seconds and metres
    "signal_m": 150, "near_m": 40, "slow_kmh": 10, "slow_s": 5, "seen_s": 25, "pull_s": 40, "arrive_s": 60,
    "decide_s": 180, "chase_s": 300, "lost_m": 1500, "lost_s": 20,
    # fines by level 1..3: how far over the limit the website saw the driver, money, licence points
    "over": [10, 30, 60], "fine": [60, 150, 300], "points": [0, 0, 1],
    "flee_stars": 1, "flee_day": 3,
    # the officer: a flat amount per finished stop, at most reward_day a day, once a day per driver
    "reward": 60, "reward_day": 8, "stops_day": 25,
    # the driver's protection
    "pair_day": 2, "pair_gap_min": 30, "target_day": 5, "target_gap_min": 10, "shield_xp": 300,
    "rate_min": 10, "turnin_pct": 60,
    # checkpoints
    "cp_radius": 100, "cp_min": 15, "cp_gap_m": 1000, "cp_warn_m": 800, "cp_limit": 50, "cp_rest_min": 5,
}
BOUNDS = {
    "signal_m": (50, 300), "near_m": (10, 100), "slow_kmh": (3, 20), "slow_s": (2, 30), "seen_s": (12, 60),
    "pull_s": (15, 120), "arrive_s": (20, 180), "decide_s": (60, 600), "chase_s": (60, 900), "lost_m": (300, 5000),
    "lost_s": (5, 120), "over": (5, 200), "fine": (0, 2000), "points": (0, 3), "flee_stars": (0, 3),
    "flee_day": (0, 10), "reward": (0, 200), "reward_day": (0, 20), "stops_day": (1, 60), "pair_day": (1, 5),
    "pair_gap_min": (5, 1440), "target_day": (1, 20), "target_gap_min": (0, 240), "shield_xp": (0, 5000),
    "rate_min": (1, 60), "turnin_pct": (10, 100), "cp_radius": (30, 200), "cp_min": (2, 60), "cp_gap_m": (200, 5000),
    "cp_warn_m": (300, 2000), "cp_limit": (30, 130), "cp_rest_min": (0, 60)}
ACTS = ("warn", "fine", "letgo", "fled", "turnin", "rate")       # rp_stop acts; an arrest is the career's own rp_bust
REPLIES = ("sorry", "hurry", "not_me", "okay", "thanks")         # the driver's answers: a list, never free text
KEEP_LOG = 10
KEEP_DAYS = 7
RATINGS_KEEP = 50
RATINGS_SHOWN = 3                       # an average shows from this many ratings on, so nobody can tell who gave it
STALE_S = 20.0                          # = the website's live time to live
OVER_S = 12.0                           # a finished stop stays in both answers this long
NEAR_MAX = 12
CELL = 30.0                             # limit_grid: metres per cell
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_ID_RE = re.compile(r"^[a-z0-9]{1,16}$")


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def _int(v, default=0):
    n = _num(v)
    return default if n is None else int(n)


def _epoch_of(ts):
    if not isinstance(ts, str) or not _TS_RE.match(ts):
        return None
    try:
        return datetime.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").timestamp()
    except (ValueError, OverflowError, OSError):
        return None


# ------------------------------------------------------------------------------------------------- the dated rules
def _merge(base, row):
    out = {k: list(v) if isinstance(v, list) else v for k, v in base.items()}
    if not isinstance(row, dict):
        return out
    if isinstance(row.get("enabled"), bool):
        out["enabled"] = row["enabled"]
    for k, (lo, hi) in BOUNDS.items():
        v = row.get(k)
        if isinstance(DEFAULTS[k], list):
            if isinstance(v, list) and len(v) == 3 and all(_num(x) is not None for x in v):
                out[k] = [max(lo, min(hi, int(x))) for x in v]
        elif _num(v) is not None:
            out[k] = max(lo, min(hi, int(v)))
    return out


def settings(c):
    """[(from epoch, rules)] in time order, or None without a valid row."""
    blk = c.get("police_stops") if isinstance(c, dict) else None
    rows = blk.get("changes") if isinstance(blk, dict) else None
    good = []
    for i, row in enumerate(rows if isinstance(rows, list) else []):
        f = _epoch_of(row.get("from")) if isinstance(row, dict) else None
        if f is not None:
            good.append((f, i, row))
    if not good:
        return None
    out, cur = [], _merge(DEFAULTS, None)
    for f, _i, row in sorted(good, key=lambda g: g[:2]):
        cur = _merge(cur, row)
        out.append((f, cur))
    return out


def at(s, t):
    cur = DEFAULTS
    for f, r in s or ():
        if f > t:
            break
        cur = r
    return _merge(cur, None)


def rules_doc(s, t):
    """The shop doc's police_stops block (the website and the app read it): the rules in effect; None while off."""
    r = at(s, t)
    return r if r["enabled"] else None


def rules_of(doc):
    """The website's side: a shop doc's police_stops block, bounded again; None when it is missing or off."""
    r = _merge(DEFAULTS, doc) if isinstance(doc, dict) else None
    return r if r and r["enabled"] else None


def config_rows(old_c, new_c):
    """--check-config lines: a row is never edited or removed once written."""
    def rows(c):
        b = c.get("police_stops") if isinstance(c, dict) else None
        r = b.get("changes") if isinstance(b, dict) else None
        return r if isinstance(r, list) else []
    old, new, out = rows(old_c), rows(new_c), []
    for i, row in enumerate(old):
        label = row.get("from") if isinstance(row, dict) else f"row {i + 1}"
        if i >= len(new):
            out.append(f"POLICE STOPS ROW REMOVED: {label}")
        elif json.dumps(row, sort_keys=True) != json.dumps(new[i], sort_keys=True):
            out.append(f"POLICE STOPS ROW EDITED: {label}")
    return out


# ------------------------------------------------------------------------------------------------ the career's half
def _st(s):
    """The stop counters inside one driver's roleplay state (made on first use)."""
    return s.setdefault("stops", {"made": 0, "days": {}, "paid": {}, "pairs": {}, "fled": {}, "log": [], "ratings": [],
                                  "last": None})


def _seen(s):
    return (s or {}).get("stops") or {"made": 0, "days": {}, "paid": {}, "pairs": {}, "fled": {}, "log": [],
                                       "ratings": [], "last": None}


def check(r, act, params, day, t, s, qs, target, target_xp, stars, bust):
    """What one rp_stop does -> the entry's own fields; ValueError(player text) when refused. s = the sender's
    roleplay state (the officer; the driver for turnin and rate), qs = the other one's. stars = the sender's wanted
    stars (turnin). bust(stars) -> evo_rp.bust_amounts."""
    if not r["enabled"]:
        raise ValueError("police stops are not open yet")
    a, b = _seen(s), _seen(qs)
    if act == "turnin":
        if stars < 1:
            raise ValueError("you are not wanted")
        am = bust(stars)
        return {"stars": stars, "fine": max(0, _int(am.get("fine"))) * r["turnin_pct"] // 100,
                "points": max(0, _int(am.get("points")) - 1)}
    if act == "rate":
        n, last = _int(params.get("stars")), a["last"]
        if not 1 <= n <= 5:
            raise ValueError("give 1 to 5 stars")
        # a little room over the website's own limit: the item may wait in a queue
        if not last or last[0] != target or last[2] or t - last[1] > r["rate_min"] * 60 + 600:
            raise ValueError("there is no stop to rate")
        return {"stars": n}
    if act not in ACTS:
        raise ValueError("unknown action")
    if target_xp < r["shield_xp"]:
        raise ValueError("this driver is new here: no police stops yet")
    if act == "fled":
        if b["fled"].get(day, 0) >= r["flee_day"]:
            raise ValueError("no more stars for driving off today")
        return {"stars": r["flee_stars"]}
    if a["days"].get(day, 0) >= r["stops_day"]:
        raise ValueError(f"you made {r['stops_day']} stops today: that is the limit")
    pair = a["pairs"].get(f"{day}|{target}", 0)
    pay = r["reward"] if not pair and a["paid"].get(day, 0) < r["reward_day"] else 0
    out = {"level": 0, "fine": 0, "points": 0, "pay": pay}
    if act == "fine":
        level = _int(params.get("level"))
        if not 1 <= level <= 3:
            raise ValueError("pick a fine: 1, 2 or 3")
        if pair >= r["pair_day"]:
            raise ValueError("you stopped this driver enough today: no more fines")
        out.update(level=level, fine=r["fine"][level - 1], points=r["points"][level - 1])
    return out


def _trim(d, day):
    for k in sorted({k[:10] for k in d if k[:10] < day})[:-KEEP_DAYS]:
        for x in [x for x in d if x[:10] == k]:
            del d[x]


def fold(e, s, qs, names, day, tt):
    """The counters and logs of one stop (the engine moves the money, points and stars). names = (sender, target)."""
    act, a = e["act"], _st(s)
    if act == "turnin":
        return
    b = _st(qs)
    if act == "rate":
        b["ratings"].append(_int(e.get("stars")))
        del b["ratings"][:-RATINGS_KEEP]
        if a["last"]:
            a["last"][2] = True
        return
    if act == "fled":
        b["fled"][day] = b["fled"].get(day, 0) + 1
        _trim(b["fled"], day)
    else:
        a["made"] += 1
        a["days"][day] = a["days"].get(day, 0) + 1
        key = f"{day}|{e['target']}"
        a["pairs"][key] = a["pairs"].get(key, 0) + 1
        if _int(e.get("pay")):
            a["paid"][day] = a["paid"].get(day, 0) + 1
        for k in ("days", "pairs", "paid"):
            _trim(a[k], day)
        b["last"] = [e["sid"], tt, False]
    for who, role, name in ((a, "officer", names[1]), (b, "driver", names[0])):
        who["log"].append({"at": str(e["ts"])[:19], "role": role, "driver": name, "act": act,
                           "fine": _int(e.get("fine")), "pay": _int(e.get("pay")) if role == "officer" else 0})
        del who["log"][:-KEEP_LOG]


def busted(qs, officer, tt):
    """An arrest (rp_bust) can be rated like any other stop."""
    _st(qs)["last"] = [officer, tt, False]


def mine(s, day, r):
    """The own page's and app's police.stops block (private)."""
    a = _seen(s)
    n = len(a["ratings"])
    return {"made": a["made"], "today": a["days"].get(day, 0), "paid_today": a["paid"].get(day, 0),
            "paid_max": r["reward_day"], "ratings": n,
            "rating": round(sum(a["ratings"]) / n, 1) if n >= RATINGS_SHOWN else None,
            "recent": [dict(x) for x in a["log"][::-1]]}


# --------------------------------------------------------------------------------------- the road's limit, roughly
def limit_grid(world):
    """{cell: the highest limit of the public roads there, 0 near a race track} from the world file, only for the part
    of the map that is open in the game. The highest one counts, so a doubt is always the driver's."""
    grid = {}
    if not isinstance(world, dict):
        return grid
    pe = world.get("playable_estimate") if isinstance(world.get("playable_estimate"), dict) else {}
    gx, gz = pe.get("game_x"), pe.get("game_z")
    box = (min(gx), min(gz), max(gx), max(gz)) if gx and gz else None
    for road in world.get("roads") or ():
        c, sp, pts = road.get("c"), road.get("sp"), road.get("pts") or ()
        if c == 9 or (c != 10 and not _num(sp)):
            continue
        for p, q in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / (CELL / 2)))
            for i in range(n + 1):
                x, z = p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n
                if box and not (box[0] <= x <= box[2] and box[1] <= z <= box[3]):
                    continue
                k = (int(x // CELL), int(z // CELL))
                if c == 10:
                    grid[k] = 0
                elif grid.get(k) != 0:
                    grid[k] = max(grid.get(k) or 0, int(sp))
    return grid


def limit_near(grid, x, z):
    """The limit at a place: the highest one within a cell, None off the known roads and on or beside a race track."""
    cx, cz, best = int(x // CELL), int(z // CELL), 0
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            v = (grid or {}).get((cx + dx, cz + dz))
            if v == 0:
                return None
            best = max(best, v or 0)
    return best or None


def on_track(grid, x, z):
    """True on a race track itself (its line within ~8 m of the car)."""
    return any((grid or {}).get((int((x + dx) // CELL), int((z + dz) // CELL))) == 0
               for dx, dz in ((0, 0), (8, 0), (-8, 0), (0, 8), (0, -8)))


def level_for(over, r):
    return sum(1 for x in r["over"] if over >= x)


# ----------------------------------------------------------------------------------------------- the website's half
def _pos_at(o, now):
    """Where a car is now: its last point carried on along its last stretch (posts are 2 s apart while driving)."""
    dt, tr = min(5.0, max(0.0, now - o["t"])), o["track"]
    if len(tr) < 2 or o["v"] <= 10 or not dt:
        return o["x"], o["z"]
    a, b = tr[-2], tr[-1]
    d = math.hypot(b[1] - a[1], b[2] - a[2])
    if d < 1:
        return o["x"], o["z"]
    step = o["v"] / 3.6 * dt
    return o["x"] + (b[1] - a[1]) / d * step, o["z"] + (b[2] - a[2]) / d * step


def _dist(a, b, now):
    (ax, az), (bx, bz) = _pos_at(a, now), _pos_at(b, now)
    return math.hypot(ax - bx, az - bz)


def _still_since(o, slow):
    since = None
    for p in reversed(o["track"]):
        if p[3] > slow:
            break
        since = p[0]
    return since


def _stands(o, now, r):
    """Standing for slow_s by now: the car's own posts say so (a parked car posts only every ~10 s)."""
    s = _still_since(o, r["slow_kmh"])
    return s is not None and now - s >= r["slow_s"] and now - o["t"] <= 12


class Stops:
    """Every live stop and checkpoint of this process. The caller holds the lock of its live tracks around each call.
    live = {private key: state} of the website (name, known, hidden, rules, duty, wanted stars, x, z, h, v, t, since,
    track [(t, x, z, km/h, heading)])."""

    def __init__(self):
        self.apps, self.stops, self.by, self.cps = {}, {}, {}, {}
        self.last, self.day, self.rates, self.cp_end, self.turnins = {}, {}, {}, {}, {}
        self.grid, self.n, self.out, self.swept = {}, 0, [], 0.0

    # -- helpers
    def _over(self, st, code, now):
        if st["phase"] == "over":
            return
        st.update(phase="over", code=code, ended=now)
        for k in ("off", "tgt"):
            self.by.pop(st[k], None)
        self.last[(st["off"], st["tgt"])] = self.last[st["tgt"]] = now

    def _times(self, key, now):
        rows = [t for t in self.day.get(key, ()) if now - t < 86400]
        if rows:
            self.day[key] = rows
        else:
            self.day.pop(key, None)
        return rows

    def _sweep(self, now):
        if now - self.swept < 60:
            return
        self.swept = now
        for k in [k for k, v in self.apps.items() if now - v > 60]:
            del self.apps[k]
        for d, keep in ((self.last, 86400), (self.cp_end, 3600), (self.turnins, 3600)):
            for k in [k for k, t in d.items() if now - t > keep]:
                del d[k]
        for k in list(self.day):
            self._times(k, now)
        for k in [k for k, v in self.rates.items() if now > v["until"]]:
            del self.rates[k]

    def of(self, pk):
        return self.stops.get(self.by.get(pk))

    # -- who may be stopped
    def shield(self, off_pk, tpk, tgt, now, r, xp):
        """"" when this officer may stop this driver now, else why not (the officer's text)."""
        if now - self.apps.get(tpk, -1e9) > STALE_S or not tgt.get("known") or tgt.get("rules") is False:
            return "this driver does not take part in police stops"
        if tgt.get("duty"):
            return "that is a colleague on duty"
        if tpk in self.by:
            return "another officer has this driver"
        if xp(tpk) < r["shield_xp"]:
            return "this driver is new here: no police stops yet"
        wanted = tgt.get("cwanted", 0) >= 1                 # a wanted driver has a shorter break
        if not wanted and on_track(self.grid, tgt["x"], tgt["z"]):
            return "this driver is on the race track: leave them alone"
        gap = 180 if wanted else r["pair_gap_min"] * 60
        if now - self.last.get((off_pk, tpk), -1e9) < gap:
            return "you just stopped this driver: leave them alone for a while"
        if not wanted and now - self.last.get(tpk, -1e9) < r["target_gap_min"] * 60:
            return "this driver was just stopped: leave them alone for a while"
        if not wanted and len(self._times(("t", tpk), now)) >= r["target_day"]:
            return "this driver was stopped enough today"
        return ""

    def _officer(self, pk, live, now, officer_ok, min_s=15):
        off = live.get(pk)
        if not off or now - off["t"] > (12 if off["v"] <= 10 else 6):
            raise ValueError("your app is not sending your position: drive with it running")
        if not off.get("duty"):
            raise ValueError("go on police duty first")
        ok, why = officer_ok(off)
        if not ok:
            raise ValueError(why)
        if now - off.get("since", now) < min_s:
            raise ValueError("drive on duty a little first")
        return off

    # -- the officer's signal
    def signal(self, pk, name_key, live, now, r, officer_ok, xp, keyfn):
        """The officer signals a driver: by name, or (name_key "") the nearest one ahead / at the checkpoint."""
        self.tick(live, now, r)
        off = self._officer(pk, live, now, officer_ok)
        if pk in self.by:
            raise ValueError("finish your stop first")
        cp = self.cps.get(pk)
        rows = [(k, o) for k, o in live.items() if k != pk and o.get("name") and not o.get("hidden")
                and now - o["t"] <= (12 if o["v"] <= 10 else 6)]
        if name_key:
            rows = [x for x in rows if keyfn(x[1]["name"]) == name_key]
            if len(rows) > 1:
                raise ValueError("more than one driver uses that name")
            if not rows:
                raise ValueError("that driver is not on the road right now")
        else:
            rows = [x for x in rows if _dist(off, x[1], now) <= r["signal_m"] and (cp or self._ahead(off, x[1], now))
                    and now - self.apps.get(x[0], -1e9) <= STALE_S and not x[1].get("duty")]
            rows.sort(key=lambda x: (bool(self.shield(pk, x[0], x[1], now, r, xp)), _dist(off, x[1], now)))
            if not rows:
                raise ValueError("nobody close ahead of you")
        tpk, tgt = rows[0]
        if _dist(off, tgt, now) > r["signal_m"]:
            raise ValueError(f"get closer: within {r['signal_m']} m")
        why = self.shield(pk, tpk, tgt, now, r, xp)
        if why:
            raise ValueError(why)
        if len(self._times(("o", pk), now)) >= r["stops_day"]:
            raise ValueError(f"you made {r['stops_day']} stops today: that is the limit")
        kmh, limit, level = self._evidence(tpk, tgt, cp, now, r)
        self.n += 1
        sid = f"{self.n:x}{int(now) % 0xfffff:05x}"
        st = {"id": sid, "off": pk, "tgt": tpk, "off_name": off["name"], "tgt_name": tgt["name"], "at": now,
              "phase": "signal", "cp": bool(cp), "kmh": kmh, "limit": limit, "level": level, "there": False,
              "papers": None, "reply": "", "star": 0, "wanted": tgt.get("cwanted", 0), "far": None, "code": "",
              "until": now + r["seen_s"], "sent": True, "fine": 0}
        self.stops[sid] = st
        self.by[pk] = self.by[tpk] = sid
        for k in (("t", tpk), ("o", pk)):
            self.day.setdefault(k, []).append(now)
        return st

    @staticmethod
    def _ahead(off, tgt, now):
        (ox, oz), (tx, tz) = _pos_at(off, now), _pos_at(tgt, now)
        d, h = math.hypot(tx - ox, tz - oz), off.get("h")
        if h is None or d < 20:
            return True
        return (tx - ox) * math.cos(h) + (tz - oz) * math.sin(h) >= 0.5 * d

    def _evidence(self, tpk, tgt, cp, now, r):
        """(km/h, limit, fine level) of the worst speed the website saw in the last minute; (None, None, 0) = none.
        At a checkpoint its own limit counts inside the circle, from 8 s after the driver's app showed it."""
        best = (None, None, 0)
        worst = 0
        told = cp["told"].get(tpk) if cp else None
        for p in tgt["track"]:
            if now - p[0] > 60 or p[0] < tgt.get("since", 0):
                continue
            if on_track(self.grid, p[1], p[2]):
                continue
            lim = limit_near(self.grid, p[1], p[2])
            if told is not None and p[0] - told >= 8 and math.hypot(p[1] - cp["x"], p[2] - cp["z"]) <= r["cp_radius"]:
                lim = min(lim or r["cp_limit"], r["cp_limit"])
            if lim is None:
                continue
            over = p[3] - lim
            if over > worst and level_for(over, r):
                worst, best = over, (int(round(p[3])), int(lim), level_for(over, r))
        return best

    # -- what the officer does at the stop
    def _at_stop(self, pk, live, now, r, officer_ok):
        self.tick(live, now, r)
        off = self._officer(pk, live, now, officer_ok, 0)
        st = self.of(pk)
        if st is None or st["off"] != pk:
            raise ValueError("there is no stop going on")
        return st, off, live[st["tgt"]]

    def _beside(self, st, off, tgt, now, r):
        if _dist(off, tgt, now) > r["near_m"]:
            raise ValueError(f"get closer: within {r['near_m']} m")
        if off["v"] > r["slow_kmh"]:
            raise ValueError("stop your own car first")
        if not _stands(tgt, now, r):
            raise ValueError("the driver has to stop first")

    def papers(self, pk, live, now, r, officer_ok):
        """Licence, wanted stars; the plate is the career's own check (the caller hands it over)."""
        st, off, tgt = self._at_stop(pk, live, now, r, officer_ok)
        if st["phase"] != "stopped":
            raise ValueError("the driver has to stop first")
        self._beside(st, off, tgt, now, r)
        first = st["papers"] is None
        st["papers"] = {"licence": "suspended" if tgt.get("suspended") else "ok",
                        "wanted": max(tgt.get("cwanted", 0), st["star"])}
        if tgt.get("suspended"):
            st["level"] = max(st["level"], 2)
        return st, first

    def decide(self, pk, act, level, live, now, r, officer_ok):
        """-> (the stop, (career action, payload)). undo() when the hand-over fails."""
        st, off, tgt = self._at_stop(pk, live, now, r, officer_ok)
        if st["phase"] not in ("stopped", "chase"):
            raise ValueError("the driver has to stop first")
        if st["phase"] == "chase" and act != "arrest":
            raise ValueError("this driver drove off: only an arrest now")
        self._beside(st, off, tgt, now, r)
        who = {"target": st["tgt_name"], "target_pk": st["tgt"]}
        old = dict(st)
        if act == "arrest":
            stars = max(tgt.get("cwanted", 0), st["star"])
            if stars < 1:
                raise ValueError("this driver is not wanted: warn, fine or let go")
            if not st["sent"]:
                raise ValueError("one moment: the station is still writing down that they drove off")
            item = ("rp_bust", dict(who, stars=min(3, stars)))
            code = "arrested"
        elif act == "fine":
            level = _int(level)
            if not 1 <= level <= 3:
                raise ValueError("pick a fine: 1, 2 or 3")
            if not st["level"]:
                raise ValueError("no proof for a fine: warn or let go")
            if level > st["level"]:
                raise ValueError(f"the proof is only enough for a level {st['level']} fine")
            item, code = ("rp_stop", dict(who, act="fine", level=level)), "fined"
            st["fine"] = r["fine"][level - 1]
        elif act in ("warn", "letgo"):
            item, code = ("rp_stop", dict(who, act=act)), "warned" if act == "warn" else "free"
        else:
            raise ValueError("unknown op")
        self._over(st, code, now)
        self.rates[st["tgt"]] = {"id": st["id"], "off": pk, "name": st["off_name"], "until": now + r["rate_min"] * 60}
        return old, item

    def undo(self, old):
        """The hand-over failed: the stop is as it was before decide(), unless one of the two is in a new one by now."""
        st = self.stops.get(old["id"])
        if st is not None and st["off"] not in self.by and st["tgt"] not in self.by:
            st.update(old)
            self.by[st["off"]] = self.by[st["tgt"]] = st["id"]
            self.rates.pop(st["tgt"], None)

    def cancel(self, pk, now):
        """The officer drops the stop. In a chase the star stays; the driver is simply no longer followed."""
        st = self.of(pk)
        if st is None or st["off"] != pk:
            raise ValueError("there is no stop going on")
        self._over(st, "cancelled", now)

    # -- the driver
    def reply(self, pk, key):
        st = self.of(pk)
        if st is None or st["tgt"] != pk or st["phase"] not in ("pull", "stopped"):
            raise ValueError("there is no stop going on")
        if key not in REPLIES:
            raise ValueError("pick an answer from the list")
        st["reply"] = key

    def turnin(self, pk, live, now, r):
        """A wanted driver turns himself in: standing still, no stop going on -> the rp_stop payload."""
        o = live.get(pk)
        if not o or now - o["t"] > 12:
            raise ValueError("your app is not sending your position: drive with it running")
        if pk in self.by:
            raise ValueError("an officer already wants you to stop: pull over")
        if o.get("cwanted", 0) < 1:
            raise ValueError("you are not wanted")
        if not _stands(o, now, r):
            raise ValueError("stop your car first")
        if now - self.turnins.get(pk, -1e9) < 60:
            raise ValueError("sent already: one moment")
        self.turnins[pk] = now
        return {"act": "turnin"}

    def rate(self, pk, sid, stars, now):
        """-> (payload, the open rating: put it back in self.rates when the hand-over fails)."""
        row = self.rates.get(pk)
        if row is None or row["id"] != sid or now > row["until"]:
            raise ValueError("there is no stop to rate")
        if not 1 <= _int(stars) <= 5:
            raise ValueError("give 1 to 5 stars")
        del self.rates[pk]
        return {"act": "rate", "target": row["name"], "target_pk": row["off"], "stars": _int(stars)}, row

    # -- checkpoints
    def checkpoint(self, pk, on, live, now, r, officer_ok):
        if on is not True:
            if self.cps.pop(pk, None) is None:
                raise ValueError("you have no checkpoint")
            self.cp_end[pk] = now
            return None
        off = self._officer(pk, live, now, officer_ok)
        if pk in self.cps:
            raise ValueError("you already have a checkpoint")
        if pk in self.by:
            raise ValueError("finish your stop first")
        if not _stands(off, now, r):
            raise ValueError("stop your car where you want the checkpoint")
        if on_track(self.grid, off["x"], off["z"]):
            raise ValueError("no checkpoints on the race track")
        if now - self.cp_end.get(pk, -1e9) < r["cp_rest_min"] * 60:
            raise ValueError(f"wait {r['cp_rest_min']} minutes between checkpoints")
        if any(math.hypot(c["x"] - off["x"], c["z"] - off["z"]) < r["cp_gap_m"] for c in self.cps.values()):
            raise ValueError("there is another checkpoint close by")
        self.cps[pk] = {"x": off["x"], "z": off["z"], "name": off["name"], "until": now + r["cp_min"] * 60, "told": {}}
        return self.cps[pk]

    # -- time
    def _flee(self, st, now, r):
        st.update(phase="chase", until=now + r["chase_s"], star=min(3, st["wanted"] + r["flee_stars"]), far=None)
        if r["flee_stars"]:
            st["sent"] = False
            self.out.append({"pk": st["off"], "id": st["id"], "tries": 0,
                             "payload": {"act": "fled", "target": st["tgt_name"], "target_pk": st["tgt"]}})

    def tick(self, live, now, r):
        """Moves every stop and checkpoint on to `now`. Run with each position post; costs only the open ones."""
        self._sweep(now)
        for sid, st in list(self.stops.items()):
            if st["phase"] == "over":
                if now - st["ended"] > OVER_S and st["sent"]:
                    del self.stops[sid]
                continue
            off, tgt = live.get(st["off"]), live.get(st["tgt"])
            if not tgt or now - tgt["t"] > STALE_S or tgt.get("rules") is False or tgt.get("since", 0) > st["at"] \
                    or st["tgt"] not in self.apps:
                self._over(st, "left", now)             # gone, put somewhere else by the game, or stops off: no star
                continue
            if not off or now - off["t"] > STALE_S or not off.get("duty"):
                self._over(st, "cancelled", now)
                continue
            d, slow = _dist(off, tgt, now), tgt["v"] <= r["slow_kmh"]
            if st["phase"] == "signal":
                if now > st["until"]:
                    self._over(st, "noanswer", now)     # their app never showed it: nothing happened
            elif st["phase"] == "pull":
                if _stands(tgt, now, r):
                    st.update(phase="stopped", x=tgt["x"], z=tgt["z"], until=now + r["arrive_s"])
                elif tgt["t"] >= st["until"] + (12 if slow else 0):
                    self._flee(st, now, r)
            elif st["phase"] == "stopped":
                if not st["there"] and d <= r["near_m"]:
                    st.update(there=True, until=now + r["decide_s"])
                if now > st["until"] or (st["there"] and d > 4 * r["near_m"] and slow):
                    self._over(st, "late", now)         # the officer never came, never decided or drove away
                else:
                    gone = math.hypot(tgt["x"] - st["x"], tgt["z"] - st["z"])
                    if gone > r["near_m"] and (tgt["v"] > 2 * r["slow_kmh"] or gone > 3 * r["near_m"]):
                        self._flee(st, now, r)
            elif st["phase"] == "chase":
                st["far"] = (st["far"] or now) if d > r["lost_m"] else None
                if now > st["until"] or (st["far"] and now - st["far"] >= r["lost_s"]):
                    self._over(st, "lost", now)
        for pk, c in list(self.cps.items()):
            o = live.get(pk)
            if now > c["until"] or not o or now - o["t"] > STALE_S or not o.get("duty") \
                    or (pk not in self.by and math.hypot(o["x"] - c["x"], o["z"] - c["z"]) > 2 * r["cp_radius"]):
                del self.cps[pk]
                self.cp_end[pk] = now

    def due(self):
        """The rp_stop items the clock made (driving off), to hand over outside the lock."""
        out, self.out = self.out, []
        return out

    def handed(self, item, done=True):
        """done False: the career did not write it down, so there is no star from it either."""
        st = self.stops.get(item["id"])
        if st is not None:
            st["sent"] = True
            if not done:
                st["star"] = 0

    # -- one position post
    def post(self, pk, body, live, now, r, officer_ok, xp):
        """After every position post: what this app shows, the clock, and the app's "stops" block ({} = nothing)."""
        me = live.get(pk)
        if body.get("stops") == 1 and me is not None and me.get("rules") is not False:
            self.apps[pk] = now
        else:
            self.apps.pop(pk, None)
        st, seen = self.of(pk), body.get("stop_seen")
        if st is not None and st["tgt"] == pk and st["phase"] == "signal" and isinstance(seen, str) \
                and _ID_RE.match(seen) and seen == st["id"]:
            st.update(phase="pull", until=now + r["pull_s"])        # the countdown is on the driver's screen now
        self.tick(live, now, r)
        if me is None or pk not in self.apps:
            return {}
        out = {}
        st = self.of(pk) or next((s for s in sorted(self.stops.values(), key=lambda s: -s.get("ended", 0))
                                  if s["phase"] == "over" and pk in (s["off"], s["tgt"]) and now - s["ended"] <= OVER_S), None)
        if st is not None:
            out["stop"] = self._view(st, pk, live, now, r)
        row = self.rates.get(pk)
        if row and now <= row["until"]:
            out["rate"] = {"id": row["id"], "name": row["name"], "left_s": int(row["until"] - now)}
        cps = []
        for cpk, c in self.cps.items():
            if cpk != pk and on_track(self.grid, me["x"], me["z"]):
                continue                                # nobody has to slow down in the middle of a lap
            d = math.hypot(c["x"] - me["x"], c["z"] - me["z"])
            if d <= r["cp_warn_m"] or cpk == pk:
                if cpk != pk:
                    c["told"].setdefault(pk, now)
                cps.append({"x": round(c["x"], 1), "z": round(c["z"], 1), "d": int(d), "mine": cpk == pk,
                            "limit": r["cp_limit"], "r": r["cp_radius"], "left_s": max(0, int(c["until"] - now))})
        if cps:
            out["cps"] = sorted(cps, key=lambda c: c["d"])[:3]
        if me.get("duty") and pk not in self.by and officer_ok(me)[0]:
            near = []
            for k, o in live.items():
                if k == pk or k not in self.apps or not o.get("name") or o.get("hidden") or o.get("duty") or now - o["t"] > 12:
                    continue
                if abs(o["x"] - me["x"]) > 400 or abs(o["z"] - me["z"]) > 400:      # cheap first: 500 drivers
                    continue
                d = _dist(me, o, now)
                if d <= r["signal_m"]:
                    near.append({"name": o["name"], "d": int(d), "v": int(round(o["v"])), "car": str(o.get("car") or "")[:48],
                                 "stars": o.get("cwanted", 0), "why": self.shield(pk, k, o, now, r, xp)})
            out["near"] = sorted(near, key=lambda n: n["d"])[:NEAR_MAX]
        return out

    def _view(self, st, pk, live, now, r):
        """One stop as its officer or its driver sees it. The other one's key never leaves the website."""
        mine = st["off"] == pk
        off, tgt = live.get(st["off"]), live.get(st["tgt"])
        out = {"id": st["id"], "role": "officer" if mine else "driver", "phase": st["phase"], "cp": st["cp"],
               "name": st["tgt_name"] if mine else st["off_name"], "there": st["there"], "stars": st["star"],
               "left_s": max(0, int(st["until"] - now)) if st["phase"] != "over" else 0,
               "kmh": st["kmh"], "limit": st["limit"], "papers": st["papers"], "reply": st["reply"]}
        if st["phase"] == "over":
            out.update(code=st["code"], fine=st["fine"])
        elif off and tgt:
            d = _dist(off, tgt, now)
            out["d"] = int(d)
            if mine:
                stars = max(tgt.get("cwanted", 0), st["star"])
                out.update(level=st["level"], x=round(tgt["x"], 1), z=round(tgt["z"], 1), v=int(round(tgt["v"])),
                           wanted=stars, can=d <= r["near_m"] and _stands(tgt, now, r) and st["phase"] in ("stopped", "chase"))
        return out
