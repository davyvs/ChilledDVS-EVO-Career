"""evo_mapdata.py - what the public live map (/evo/map) shows besides the drivers: today's fuel prices (2026-12-21).

GET /api/evo-map answers map_doc(): {"ok", "server_time", "fuel": null or {"at", "attribution", "fixed", "currency",
"stations": [{"x", "z", "price", "name", "place"}]}}. Nothing here is about a driver. The career puts the same table of
real prices (evo_fuelprice.table) into every player's own block; this takes it out of the newest one. "fixed" is what a
refuel costs where no real price is near (evo_career rp_fuel: the nearest real price within NEAR_M, else the fixed one).
Pure: no files, no network. server.py keeps the answer for a minute.
"""
import math

NEAR_M = 3000                       # = evo_fuelprice.MAX_KM: the page looks this far for a real price
FRESH_S = 6 * 3600                  # = evo_fuelprice.FRESH_S: older prices are not charged, so not shown
MAX_STATIONS = 40
ATTRIBUTION = "Fuel prices: Tankerkoenig.de / MTS-K (CC BY 4.0)"


def _num(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        return None
    return float(v)


def _text(v, n):
    return " ".join("".join(c if c.isprintable() else " " for c in v).split())[:n] if isinstance(v, str) else ""


def newest_real(players, now):
    """(when, table) of the freshest price table in the players' own blocks, or (0, None)."""
    best = (0.0, None)
    for p in (players or {}).values() if isinstance(players, dict) else ():
        rp = p.get("roleplay", p.get("rp")) if isinstance(p, dict) else None
        fuel = rp.get("fuel") if isinstance(rp, dict) else None
        real = fuel.get("real") if isinstance(fuel, dict) else None
        at = _num(real.get("at"), 1, 1e11) if isinstance(real, dict) else None
        if at is not None and at > best[0] and -300 <= now - at <= FRESH_S:
            best = (at, real)
    return best


def fuel_doc(players, rules, now):
    """The fuel block, or None while refuelling costs nothing in the career (fuel off, or no rules yet)."""
    rules = rules if isinstance(rules, dict) else {}
    on = rules.get("on")
    if not isinstance(on, dict) or on.get("fuel") is not True:
        return None
    f = rules.get("fuel") if isinstance(rules.get("fuel"), dict) else {}
    fixed = _num(f.get("price_per_l"), 0.01, 100)
    at, real = newest_real(players, now)
    rows = []
    for s in (real or {}).get("stations") or [] if isinstance((real or {}).get("stations"), list) else []:
        if not isinstance(s, dict):
            continue
        x, z, price = _num(s.get("x"), -1e5, 1e5), _num(s.get("z"), -1e5, 1e5), _num(s.get("price"), 0.5, 5.0)
        if x is None or z is None or price is None:
            continue
        rows.append({"x": round(x), "z": round(z), "price": round(price, 3),
                     "name": _text(s.get("brand"), 30) or _text(s.get("name"), 30), "place": _text(s.get("place"), 40)})
    if fixed is None and not rows:
        return None
    return {"at": int(at) if rows else 0, "attribution": ATTRIBUTION if rows else "", "near_m": NEAR_M,
            "fixed": None if fixed is None else round(fixed, 3), "currency": _text(rules.get("currency"), 3) or "EUR",
            "stations": rows[:MAX_STATIONS]}


def map_doc(players, rules, now):
    return {"ok": True, "server_time": int(now), "fuel": fuel_doc(players, rules, now)}
