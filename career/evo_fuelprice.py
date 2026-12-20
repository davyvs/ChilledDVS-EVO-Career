"""evo_fuelprice.py - real German petrol prices for EVO Roleplay refuels (2026-12-20, the owner: "Per-station prices").

Source: Tankerkoenig (creativecommons.tankerkoenig.de), the live prices every German station reports to the
Markttransparenzstelle fuer Kraftstoffe (MTS-K). Licence CC BY 4.0: show ATTRIBUTION wherever a price is shown.

Their fair-use rules, kept here:
  * the free key is personal: it lives in tankerkoenig.key next to this file (the owner saves it himself) and is only
    ever put in the request URL to their API. It is never logged, printed, exported or sent anywhere else.
  * requests on demand, not round the clock: prices are only fetched while somebody is playing roleplay (an rp_*
    action came in within DEMAND_S; evo_career touches the demand file), at most every REFRESH_S plus a random
    0-5 min, never more than one request a minute (one request per tick of the board loop, which runs every 60 s).
  * the station list (list.php, radius <= 25 km) once a week; prices with prices.php, at most 10 stations a call.

Pure parts (tested without network): station_rows(), price_near(), the state files. The board calls tick() every
loop; evo_career calls price_near() when it books an rp_fuel and touch_demand() on every rp_* action.
"""
import json
import math
import os
import random
import time
import urllib.parse
import urllib.request

API = "https://creativecommons.tankerkoenig.de/json/"
ATTRIBUTION = "Fuel prices: Tankerkoenig.de / MTS-K (CC BY 4.0)"
KEY_FILE = "tankerkoenig.key"
STATIONS_FILE = "fuel_real_stations.json"       # the real stations around the map (list.php), refreshed weekly
PRICES_FILE = "fuel_real_prices.json"           # {"at": epoch, "prices": {id: {"status", "e5", "e10", "diesel"}}}
DEMAND_FILE = "fuel_real_demand"                # touched on every rp_* action: somebody is playing roleplay
DEMAND_S = 3600                                 # fetch only within an hour after a roleplay action
REFRESH_S = 1800                                # prices at most every 30 min (+ 0-5 min at random)
STATIONS_S = 7 * 86400
FRESH_S = 6 * 3600                              # a price older than this is not used: the fixed price is
MAX_KM = 3.0                                    # a refuel pays the nearest real station within this
MAX_STATIONS = 20                               # nearest to the map centre (2 prices.php calls)
TIMEOUT_S = 8
FUELS = ("e5", "e10", "diesel")


def _dir(base=None):
    return base or os.path.dirname(os.path.abspath(__file__))


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def read_key(base=None):
    """The personal API key (a UUID) or "" when there is none. Never print what this returns."""
    try:
        with open(os.path.join(_dir(base), KEY_FILE), encoding="utf-8") as f:
            k = f.read().strip()
    except OSError:
        return ""
    ok = len(k) == 36 and all(ch in "0123456789abcdefABCDEF-" for ch in k)
    return k if ok else ""


def touch_demand(base=None, now=None):
    """evo_career calls this on every rp_* action (cheap; errors swallowed). Without a key nothing is written."""
    if not read_key(base):
        return
    try:
        p = os.path.join(_dir(base), DEMAND_FILE)
        with open(p, "a", encoding="utf-8"):
            pass
        t = time.time() if now is None else now
        os.utime(p, (t, t))
    except OSError:
        pass


def _get(endpoint, params, key):
    """One GET to the API -> parsed JSON (ok checked by the caller). The key only goes into this URL."""
    q = dict(params, apikey=key)
    url = API + endpoint + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"User-Agent": "ChilledDVS-EVO-roleplay/6.0 (game fuel prices)"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read(2_000_000).decode("utf-8"))


def station_rows(stations, world, centre_xz, max_n=MAX_STATIONS):
    """list.php stations -> [{id, name, brand, street, place, lat, lng, x, z}] in game metres (world.from_latlon),
    the max_n nearest to centre_xz. Pure."""
    out = []
    for s in stations or []:
        try:
            lat, lng = float(s["lat"]), float(s["lng"])
            sid = str(s["id"])
        except (KeyError, TypeError, ValueError):
            continue
        x, z = world.from_latlon(lat, lng)
        street = " ".join(str(v) for v in (s.get("street"), s.get("houseNumber")) if v and str(v).strip())
        out.append({"id": sid[:40], "name": str(s.get("name") or "")[:60], "brand": str(s.get("brand") or "")[:30],
                    "street": street[:60], "place": str(s.get("place") or "")[:40], "lat": lat, "lng": lng,
                    "x": round(x, 1), "z": round(z, 1)})
    out.sort(key=lambda r: math.hypot(r["x"] - centre_xz[0], r["z"] - centre_xz[1]))
    return out[:max_n]


def price_near(x, z, now, base=None, fuel="e5", max_km=MAX_KM, fresh_s=FRESH_S, stations=None, prices=None):
    """The live price (EUR a litre) of the nearest real station within max_km of game position (x, z) that has a
    fresh open price for `fuel`: (price, {"id", "name", "brand", "place", "km", "at"}) or None (use the fixed price)."""
    base = _dir(base)
    stations = stations if stations is not None else _load(os.path.join(base, STATIONS_FILE), {}).get("stations") or []
    prices = prices if prices is not None else _load(os.path.join(base, PRICES_FILE), {})
    at = prices.get("at") or 0
    if not stations or now - at > fresh_s:
        return None
    pr = prices.get("prices") or {}
    best = None
    for s in stations:
        p = pr.get(s.get("id")) or {}
        v = p.get(fuel)
        if p.get("status") != "open" or isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.5 <= v <= 5.0:
            continue
        km = math.hypot(s["x"] - x, s["z"] - z) / 1000.0
        if km <= max_km and (best is None or km < best[0]):
            best = (km, float(v), s)
    if best is None:
        return None
    km, v, s = best
    return v, {"id": s["id"], "name": s.get("name") or s.get("brand") or "", "brand": s.get("brand") or "",
               "place": s.get("place") or "", "km": round(km, 2), "at": int(at)}


def table(now, base=None, fuel="e5", fresh_s=FRESH_S):
    """For the app (the testers' private block): [{x, z, name, brand, place, price}] of the fresh open prices, plus
    when and the attribution; None when there is nothing fresh."""
    base = _dir(base)
    stations = _load(os.path.join(base, STATIONS_FILE), {}).get("stations") or []
    prices = _load(os.path.join(base, PRICES_FILE), {})
    if not stations or now - (prices.get("at") or 0) > fresh_s:
        return None
    pr = prices.get("prices") or {}
    rows = []
    for s in stations:
        p = pr.get(s["id"]) or {}
        v = p.get(fuel)
        if p.get("status") == "open" and isinstance(v, (int, float)) and not isinstance(v, bool) and 0.5 <= v <= 5.0:
            rows.append({"x": s["x"], "z": s["z"], "name": s.get("name") or s.get("brand") or "", "brand": s.get("brand") or "",
                         "place": s.get("place") or "", "price": round(float(v), 3)})
    return {"fuel": fuel, "at": int(prices["at"]), "stations": rows, "attribution": ATTRIBUTION} if rows else None


class Geo:
    """What the fetcher needs of the world, without its roads: the probe's calibration (game metres <-> lat/lon) and
    the playable estimate, read once from eifel_world.json (the board keeps no road map in memory)."""

    def __init__(self, path):
        import evo_world as W
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        self.cal = dict(W.DEFAULT_CAL)
        self.cal.update({k: v for k, v in (d.get("calibration") or {}).items() if k in W.DEFAULT_CAL})
        pe = d.get("playable_estimate") or {}
        gx, gz = pe.get("game_x"), pe.get("game_z")
        self.playable = (min(gx), min(gz), max(gx), max(gz)) if gx and gz else None
        self._W = W
        del d

    def to_latlon(self, x, z):
        return self._W.to_latlon(x, z, self.cal)

    def from_latlon(self, lat, lon):
        return self._W.from_latlon(lat, lon, self.cal)


def board_tick(state, base=None, now=None, log=print, get=None):
    """freeroam_board.py's loop calls this every 60 s: at most one request; nothing at all without a key. Errors are
    printed once (no key, no URL in them) and never reach the loop."""
    try:
        base = _dir(base)
        if not read_key(base):
            return ""
        if "f" not in state:
            state["f"] = Fetcher(base, get=get)
            p = os.path.join(base, "eifel_world.json")
            state["geo"] = Geo(p) if os.path.isfile(p) else None
        got = state["f"].tick(time.time() if now is None else now, state["geo"])
        if got:
            log(f"fuel prices: {got} updated (request {state['f'].requests})")
        err = state["f"].last_error
        if err and err != state.get("err"):
            log(f"fuel prices: {err} (trying again in 15 min)")
        state["err"] = err
        return got
    except Exception as e:  # noqa: BLE001
        if state.get("err") != repr(e)[:80]:
            state["err"] = repr(e)[:80]
            log(f"fuel prices: {type(e).__name__}")
        return ""


class Fetcher:
    """Driven by the board loop: tick(now, world) does at most ONE request, and only when there is a key, demand and
    something due. Errors become self.last_error (no key, no URL in it) and a back-off; never raises."""

    def __init__(self, base=None, get=None, rand=None):
        self.base = _dir(base)
        self.get = get or _get
        self.rand = rand or random.random
        self.next_prices = 0.0
        self.batch = 0
        self.backoff_until = 0.0
        self.last_error = ""
        self.requests = 0

    def _path(self, name):
        return os.path.join(self.base, name)

    def demand(self, now):
        try:
            return now - os.path.getmtime(self._path(DEMAND_FILE)) <= DEMAND_S
        except OSError:
            return False

    def tick(self, now, world):
        """-> "stations" | "prices" | "" (what it fetched)."""
        if now < self.backoff_until or world is None:
            return ""
        key = read_key(self.base)
        if not key or not self.demand(now):
            return ""
        try:
            st = _load(self._path(STATIONS_FILE), {})
            if not st.get("stations") or now - (st.get("at") or 0) > STATIONS_S:
                return self._stations(now, world, key)
            if now >= self.next_prices:
                return self._prices(now, st["stations"], key)
        except Exception as e:                  # network, JSON, API refusal: wait 15 min, keep the old prices
            self.last_error = type(e).__name__ + (": " + str(e)[:80] if isinstance(e, ValueError) else "")
            self.backoff_until = now + 900
        return ""

    def _centre(self, world):
        pl = getattr(world, "playable", None)
        if pl:
            return ((pl[0] + pl[2]) / 2.0, (pl[1] + pl[3]) / 2.0)
        return (0.0, 0.0)

    def _stations(self, now, world, key):
        cx, cz = self._centre(world)
        lat, lng = world.to_latlon(cx, cz)
        pl = getattr(world, "playable", None)
        half = math.hypot(pl[2] - pl[0], pl[3] - pl[1]) / 2000.0 if pl else 10.0
        rad = round(min(25.0, half + MAX_KM), 1)
        self.requests += 1
        d = self.get("list.php", {"lat": round(lat, 5), "lng": round(lng, 5), "rad": rad, "sort": "dist", "type": "all"}, key)
        if not isinstance(d, dict) or d.get("ok") is not True:
            raise ValueError(str((d or {}).get("message") or "list.php refused")[:60] if isinstance(d, dict) else "bad answer")
        rows = station_rows(d.get("stations"), world, (cx, cz))
        _save(self._path(STATIONS_FILE), {"at": int(now), "rad_km": rad, "stations": rows, "attribution": ATTRIBUTION})
        # list.php carries prices too: keep them as the first price table
        pr = {}
        for s in d.get("stations") or []:
            if str(s.get("id")) in {r["id"] for r in rows}:
                pr[str(s["id"])] = {"status": "open" if s.get("isOpen") else "closed",
                                    **{f: s.get(f) for f in FUELS if f in s}}
        _save(self._path(PRICES_FILE), {"at": int(now), "prices": pr, "attribution": ATTRIBUTION})
        self.next_prices = now + REFRESH_S + self.rand() * 300
        self.last_error = ""
        return "stations"

    def _prices(self, now, stations, key):
        ids = [s["id"] for s in stations]
        batches = [ids[i:i + 10] for i in range(0, len(ids), 10)] or [[]]
        b = batches[self.batch % len(batches)]
        self.requests += 1
        d = self.get("prices.php", {"ids": ",".join(b)}, key)
        if not isinstance(d, dict) or d.get("ok") is not True:
            raise ValueError(str((d or {}).get("message") or "prices.php refused")[:60] if isinstance(d, dict) else "bad answer")
        old = _load(self._path(PRICES_FILE), {})
        pr = dict(old.get("prices") or {})
        for sid, p in (d.get("prices") or {}).items():
            if sid in b and isinstance(p, dict):
                pr[sid] = {"status": str(p.get("status") or "")[:12], **{f: p.get(f) for f in FUELS if f in p}}
        self.batch += 1
        last = self.batch % len(batches) == 0
        _save(self._path(PRICES_FILE), {"at": int(now) if last else int(old.get("at") or now), "prices": pr,
                                        "attribution": ATTRIBUTION})
        # the next batch on the next tick (a minute later), the next full round in 30-35 min
        self.next_prices = now + (REFRESH_S + self.rand() * 300 if last else 61)
        self.last_error = ""
        return "prices"
