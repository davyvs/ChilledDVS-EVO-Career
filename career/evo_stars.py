"""Wanted stars: when they fade, and paying them off at a police station (2026-12-21). Pure stdlib, no I/O; shared by the
career engine (evo_career), the website (server.py) and the app (evo_stars_app, evo_rp_app).

Fading was always there (evo_rp.wanted_level: each fine loses a star every wanted.decay_min minutes, the repeat star goes
after repeat_window_min), but nobody could see it. fades() turns the same rule into the moments the shown number drops:
[epoch the first star goes, ..., epoch the last one goes]. It adds no rule and needs no switch.

Paying off is a new rule with a switch, career_config.json:
    "stars": {"enabled": false, "from": "2026-12-28 20:00:00", "prices": [200, 450, 800], "per_day": 3}
  * off until enabled is true AND from (local time) has passed; the amount paid is stored in the ledger entry, so a later
    price change never touches an old payment, and a ledger without rp_stars entries folds exactly as before;
  * it only takes money: prices by stars (each below the bust fine 300 / 700 / 1,200, so paying is worth the drive), the
    whole price must be in the wallet (no debt), per_day a driver a day;
  * the website checks the drive on its live positions (site_check): standing still for STOP_S within radius_m of a
    station, and no police player on duty within chase_m in the last CHASE_S seconds;
  * the engine decides at home: the driver's own stars, the price, the day's limit. A star more than the driver agreed to
    pay for is refused, a star less costs less.

STATIONS: the world file (eifel_world.json) has no police kind (checked: pois and places). These are the only two
amenity=police objects OpenStreetMap has around the open area (looked up 2026-12-21, box 50.28-50.45 N, 6.80-7.10 E;
(c) OpenStreetMap contributors, ODbL), turned into game metres with the world file's own calibration:
  * Polizeiinspektion Adenau, way 533642856, building at 1979.9 / 981.7. x, z is the nearest point of driven road:
    Im Strassenpesch, 42 m from the building.
  * Polizeiwache Nuerburgring, node 542157660, 2886.6 / 6018.5: the nearest road any player drove in EVO is over 1 km
    away, so it is "driven": False and never offered. test_evo_stars.py checks both flags against the world file, so a
    larger learned map shows that this one can be switched on.
config "stations" (rows {id, name, x, z}) replaces the list.
"""
import math
import time

DEFAULTS = {"prices": (200, 450, 800), "per_day": 3, "radius_m": 60, "chase_m": 300}
STATIONS = ({"id": "adenau", "name": "Adenau", "x": 2003.1, "z": 946.4, "driven": True},
            {"id": "ring", "name": "N\u00fcrburgring", "x": 2886.6, "z": 6018.5, "driven": False})
STOP_KMH, STOP_S = 5.0, 5.0             # parked = this slow for this long
FRESH_S, FRESH_PARKED_S = 5.0, 12.0     # as a bust: a parked car posts its position only every 10 s
CHASE_S = 30.0


def _num(v, d=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return d
    return v if math.isfinite(v) else d


def _whole(v, lo, hi, d):
    n = _num(v)
    return int(n) if n is not None and n == int(n) and lo <= n <= hi else d


def _epoch(ts):
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return time.mktime(time.strptime(ts, f))
        except (ValueError, TypeError, OverflowError):
            continue
    return None


# ---------------------------------------------------------------------------------------------- fading
def fades(fines, now, cfg, since, wanted_level):
    """When the shown stars drop: [epoch, ...] rising, one per star now (the last one = all gone). wanted_level =
    evo_rp.wanted_level, asked itself at every moment something can change, so the two can never disagree."""
    w = cfg.get("wanted") if isinstance(cfg.get("wanted"), dict) else {}
    decay = max(1.0, _num(w.get("decay_min"), 10)) * 60
    win = _num(w.get("repeat_window_min"), 15) * 60
    most = int(_num(w.get("max"), 3))
    level = wanted_level(fines, now, cfg, since=since)
    if level <= 0:
        return []
    moments = set()
    for f in fines:
        t = _num(f.get("t"))
        if t is not None and (since is None or t > since):
            moments.update(t + k * decay for k in range(1, most + 3))
            moments.add(t + win)
    out = []
    for t in sorted(m for m in moments if m > now):
        after = wanted_level(fines, t + 0.01, cfg, since=since)
        while level > after:
            out.append(int(math.ceil(t)))
            level -= 1
        if level <= 0:
            break
    return out


def clean_fades(v):
    """A fades list from the network -> up to 3 rising numbers."""
    return sorted(x for x in (v if isinstance(v, list) else [])[:3] if _num(x) is not None)


def merge(a, b):
    """The fades of max(stars a, stars b) at every moment (the app's own fresh fines and the career's count)."""
    a, b = sorted(a, reverse=True), sorted(b, reverse=True)
    n = max(len(a), len(b))
    a, b = a + [0] * (n - len(a)), b + [0] * (n - len(b))
    return sorted(max(x, y) for x, y in zip(a, b))


# ---------------------------------------------------------------------------------------------- paying off
def rules(c, now):
    """The public rules {"enabled", "prices", "per_day", "radius_m", "chase_m", "stations"}, None while it is off."""
    b = c.get("stars") if isinstance(c, dict) else None
    if not isinstance(b, dict) or b.get("enabled") is not True:
        return None
    start = _epoch(b.get("from"))
    if start is None or start > now:
        return None
    p = b.get("prices")
    ok = isinstance(p, list) and len(p) == 3 and all(_whole(x, 1, 100000, None) is not None for x in p)
    out = {"enabled": True, "prices": [int(x) for x in (p if ok else DEFAULTS["prices"])],
           "per_day": _whole(b.get("per_day"), 1, 50, DEFAULTS["per_day"]),
           "radius_m": _whole(b.get("radius_m"), 10, 300, DEFAULTS["radius_m"]),
           "chase_m": _whole(b.get("chase_m"), 0, 2000, DEFAULTS["chase_m"])}
    out["stations"] = clean_stations(b.get("stations")) or \
        [{k: s[k] for k in ("id", "name", "x", "z")} for s in STATIONS if s["driven"]]
    return out


def starts_at(c, now):
    """The switch-on moment still to come (the engine re-exports then), else None."""
    b = c.get("stars") if isinstance(c, dict) else None
    t = _epoch(b.get("from")) if isinstance(b, dict) and b.get("enabled") is True else None
    return t if t is not None and t > now else None


def clean_stations(v):
    out = []
    for s in (v if isinstance(v, list) else [])[:20]:
        if isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"].isalnum() and len(s["id"]) <= 32 \
                and s["id"].isascii() and isinstance(s.get("name"), str) and s["name"].strip() \
                and _num(s.get("x")) is not None and _num(s.get("z")) is not None:
            out.append({"id": s["id"], "name": " ".join(s["name"].split())[:30], "x": float(s["x"]), "z": float(s["z"])})
    return out


def clean_rules(v):
    """The rules as the app or the website got them, None when they are off or out of shape."""
    if not isinstance(v, dict) or v.get("enabled") is not True:
        return None
    p, st = v.get("prices"), clean_stations(v.get("stations"))
    if not st or not isinstance(p, list) or len(p) != 3 or any(_whole(x, 1, 100000, None) is None for x in p):
        return None
    return {"enabled": True, "prices": [int(x) for x in p], "per_day": _whole(v.get("per_day"), 1, 50, DEFAULTS["per_day"]),
            "radius_m": _whole(v.get("radius_m"), 10, 300, DEFAULTS["radius_m"]),
            "chase_m": _whole(v.get("chase_m"), 0, 2000, DEFAULTS["chase_m"]), "stations": st}


def price(r, stars):
    return r["prices"][max(1, min(3, int(stars))) - 1]


def nearest(r, x, z):
    """(station, metres) of the nearest one."""
    s = min(r["stations"], key=lambda s: math.hypot(s["x"] - x, s["z"] - z))
    return s, math.hypot(s["x"] - x, s["z"] - z)


def _where(track, t):
    """The track sample nearest in time to t."""
    return min(track, key=lambda p: abs(p[0] - t))


def chased(track, officers, chase_m, now):
    """A police player on duty was within chase_m in the last CHASE_S seconds. Tracks: [(t, x, z, km/h, ...)]."""
    for ot in officers:
        for p in ot:
            if now - p[0] <= CHASE_S:
                q = _where(track, p[0])
                if math.hypot(p[1] - q[1], p[2] - q[2]) <= chase_m:
                    return True
    return False


def site_check(me, officers, r, stars, now):
    """The website's checks on its live positions -> the rp_stars payload {"station", "stars"}, or ValueError.
    me = the driver's live entry (t, x, z, v, track, cwanted) or None; officers = the tracks of police on duty."""
    if r is None:
        raise ValueError("paying off stars is not open yet")
    n = _whole(stars, 1, 3, None)
    if n is None:
        raise ValueError("stars must be 1 to 3")
    if not me or now - me["t"] > FRESH_PARKED_S or (now - me["t"] > FRESH_S and me["v"] > STOP_KMH):
        raise ValueError("your app is not sending your position: drive with it running")
    if me.get("cwanted", 0) < 1:        # just faded, or the camera's report is still on its way to the career
        raise ValueError("the career has no stars for you right now: try again in a few seconds")
    st, d = nearest(r, me["x"], me["z"])
    if d > r["radius_m"]:
        raise ValueError("park at a police station first")
    slow = None
    for p in reversed(me["track"]):
        if p[3] > STOP_KMH:
            break
        slow = p[0]
    if slow is None or now - slow < STOP_S:
        raise ValueError(f"stand still for {STOP_S:g} seconds first")
    if chased(me["track"], officers, r["chase_m"], now):
        raise ValueError("the police are close: get away from them first")
    return {"station": st["id"], "stars": n}


def decide(r, agreed, stars, station, paid_today, wallet, money):
    """The engine's decision -> (fee, station row), or ValueError. agreed = the stars the driver saw when he pressed."""
    if r is None:
        raise ValueError("paying off stars is not open yet")
    st = next((s for s in r["stations"] if s["id"] == station), None)
    if st is None:
        raise ValueError("that is not a police station")
    if stars < 1:
        raise ValueError("your stars are gone already: nothing to pay")
    if stars > agreed:
        raise ValueError(f"you have {stars} stars now: look at the new price and pay again")
    if paid_today >= r["per_day"]:
        raise ValueError(f"you can pay off stars {r['per_day']} times a day: wait until they fade")
    fee = price(r, stars)
    if wallet < fee:
        raise ValueError(f"not enough money: {money(fee)} for {stars} star{'' if stars == 1 else 's'}")
    return fee, st
