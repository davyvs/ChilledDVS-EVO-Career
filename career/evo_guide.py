"""evo_guide.py (2026-12-21): the roleplay prices the public career board passes on to /evo/guide.

The engine's career_board.json has a "roleplay" block (evo_career.rp_rules_doc: what the live config pays and charges).
pay() keeps the few numbers the guide's short tables show, checked and in the same shape, so the box can filter its
pushed copy again and get the same answer. No names, no positions, nothing about a driver."""

_JOBS = {"delivery": ("per_km", "per_drop"), "taxi": ("per_km", "night_pct")}


def _d(x):
    return x if isinstance(x, dict) else {}


def _pick(src, keys):
    out = {}
    for k in keys:
        v = _d(src).get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1e6:
            out[k] = v
    return out


def pay(v):
    """{"jobs": {delivery, taxi, daily_cap}, "fines": [{money, points}], "fuel": {price_per_l}, "police": {bust_fine},
    "licence": {points, course_fee}}, only the numbers that are there. Never raises."""
    v = _d(v)
    jobs = _d(v.get("jobs"))
    out = {"jobs": {**{k: _pick(jobs.get(k), keys) for k, keys in _JOBS.items()}, **_pick(jobs, ("daily_cap",))},
           "fuel": _pick(v.get("fuel"), ("price_per_l",)), "licence": _pick(v.get("licence"), ("points", "course_fee"))}
    fines = v.get("fines") if isinstance(v.get("fines"), list) else []
    out["fines"] = [_pick(b, ("money", "points")) for b in fines[:10]]
    bust = _d(v.get("police")).get("bust_fine")
    bust = [_pick({"n": x}, ("n",)).get("n") for x in (bust if isinstance(bust, list) else [])[:5]]
    out["police"] = {"bust_fine": bust} if bust and None not in bust else {}
    return out
