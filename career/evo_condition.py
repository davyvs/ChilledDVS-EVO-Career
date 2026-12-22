"""ChilledDVS EVO car condition: own cars wear with the km they drive, a garage repairs them (2026-12-21).

What the game really gives (checked on the 19/12 probe, EVO 0.10.2):
  * km per car        RELIABLE. Not from the app: the website measures them itself from the position feed (car_use pieces).
                      Only while config "rent" and "progress" (realism) are on: without them no car wears.
  * fuel in litres    RELIABLE, charged already (rp_fuel): nothing here.
  * engine revs, gear RELIABLE, but they say nothing about engine health: not used.
  * car damage, tyre wear, engine health: NOT there (car_damage stayed 0 through the probe's bump). Never shown or used.
  * hard hits         can only be guessed from the speed vector (HitWatch). NOT tried in the game yet, so config "hits"
                      is a switch of its own, off by default, also when the rest is on.
So the condition is the career's own book-keeping. A reset, a return to the pits or a repair in the game changes nothing
here: it costs nothing and it repairs nothing.

Rules: only cars you own wear (a borrowed or rented car never does: there is always a car to work with). Below low_pct a
job in that car pays less; at stop_pct the app takes no new job in it, and a job an older app does anyway pays much
less. The condition at the START of a job counts. No bill is ever booked by itself: the driver picks a repair, a service or
insurance and sees the price first.

One file for both sides: rules() ... Fold and the check functions run in the engine (evo_career.py, by _mod62), HitWatch and
AppSide in the app (evo_rp_app.py). Stdlib only, no clock and no files of its own.
"""
import bisect
import datetime
import math
import time

KINDS = ("car_repair", "car_insure")
DEFAULTS = {"enabled": False, "start": "", "on": True, "full_km": 500, "repair_pct": 3, "min_value": 5000,
            "max_value": 100000, "low_pct": 40, "low_cut": 15, "stop_pct": 10, "stop_cut": 50, "urgent_pct": 60,
            "callout_pct": 25, "garage_m": 80, "service_km": 500, "service_pct": 0.5, "late_wear_pct": 50,
            "insure_pct": 0.5, "insure_days": 7, "insure_cover": 50, "hits": False,
            "hit_steps": [[25, 1], [40, 3], [80, 6]], "hit_day_max": 15, "changes": []}
_BOUNDS = {"full_km": (50, 100000), "repair_pct": (0, 50), "min_value": (0, 10 ** 7), "max_value": (0, 10 ** 8),
           "low_pct": (0, 95), "low_cut": (0, 90), "stop_pct": (0, 90), "stop_cut": (0, 90), "urgent_pct": (1, 100),
           "callout_pct": (0, 200), "garage_m": (20, 500), "service_km": (50, 100000), "service_pct": (0, 50),
           "late_wear_pct": (0, 300), "insure_pct": (0, 50), "insure_days": (2, 60), "insure_cover": (0, 100),
           "hit_day_max": (0, 100)}
GARAGE_KINDS = ("garage", "parts shop", "car dealer")
UNIT = 1_000_000                       # a car's condition: 100 % = UNIT
SPOT_KMH = 10
HITS_MAX = 10                          # hits in one report
HIT_GAP_S = 5                          # two hits closer than this are one
HIT_AGE_S = 36 * 3600
WHATS = ("full", "urgent", "service")


def _num(v):
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    return v if ok else None


def _int(v, d=0):
    n = _num(v)
    return d if n is None else int(n)


def _epoch(ts):
    """Local "YYYY-MM-DD[ HH:MM:SS]" -> epoch, else None (the engine's clock)."""
    s = ts.strip() if isinstance(ts, str) else ""
    try:
        d = datetime.datetime.strptime(s if len(s) > 10 else s + " 00:00:00", "%Y-%m-%d %H:%M:%S")
        return time.mktime(d.timetuple())
    except (ValueError, OverflowError):
        return None


def cash(n):
    return "€" + f"{max(0, int(n)):,}"


# ------------------------------------------------------------------------------------------------------------- rules
def _steps(v):
    """[[km/h lost at once, % condition], ...] ascending, or None."""
    out = []
    for r in v if isinstance(v, (list, tuple)) else ():
        if not (isinstance(r, (list, tuple)) and len(r) == 2 and _num(r[0]) is not None and _num(r[1]) is not None
                and 10 <= r[0] <= 400 and 0 <= r[1] <= 100):
            return None
        out.append((float(r[0]), float(r[1])))
    return sorted(out) or None


def rules(c, t=None):
    """The bounded "condition" block at epoch t, with its dated rows ("changes": [{"from": "...", ...}]) applied.
    on = the part counts at t. Never raises."""
    blk = c.get("condition") if isinstance(c, dict) else None
    blk = blk if isinstance(blk, dict) else {}
    raw = {k: blk.get(k, v) for k, v in DEFAULTS.items()}
    start = _epoch(blk.get("start"))
    rows = blk.get("changes") if isinstance(blk.get("changes"), list) else []
    if t is not None:
        dated = [(f, i, r) for i, r in enumerate(rows) if isinstance(r, dict)
                 for f in [_epoch(r.get("from"))] if f is not None and f <= t]
        for _f, _i, r in sorted(dated, key=lambda x: x[:2]):
            raw.update({k: v for k, v in r.items() if k in DEFAULTS and k not in ("enabled", "start", "changes")})
    out = {}
    for k, (lo, hi) in _BOUNDS.items():
        n = _num(raw[k])
        out[k] = min(hi, max(lo, DEFAULTS[k] if n is None else n))
    out["max_value"] = max(out["min_value"], out["max_value"])
    out["stop_pct"] = min(out["stop_pct"], out["low_pct"])
    out["urgent_pct"] = max(out["urgent_pct"], out["low_pct"])
    out["hit_steps"] = _steps(raw["hit_steps"]) or _steps(DEFAULTS["hit_steps"])
    out["hits"] = raw["hits"] is True
    out["start_t"] = start
    out["on"] = blk.get("enabled") is True and start is not None and raw["on"] is not False \
        and (t is None or t >= start)
    return out


def started(c, t):
    """The engine needs this file at t (a missing one pauses the career, like the other parts)."""
    blk = c.get("condition") if isinstance(c, dict) else None
    s = _epoch(blk.get("start")) if isinstance(blk, dict) and blk.get("enabled") is True else None
    return s is not None and s <= t


def value_of(price, r):
    return min(r["max_value"], max(r["min_value"], _int(price)))


def _up(x):
    return int(math.ceil(round(x, 6)))


def pct_of(st):
    """The condition in whole %: 100 only for a car without wear, 0 only for a car that is done."""
    left = max(0, UNIT - st["lost"] - st["cov"]) * 100 / UNIT
    return 100 if left >= 100 else max(1, min(99, int(round(left)))) if left > 0 else 0


def bill(st, r, value, what, garage=True):
    """What a repair costs now. The part of the wear that came while insured is insure_cover % cheaper."""
    if what == "service":
        cost = value * r["service_pct"] / 100.0 if st["svc"] > 0 else 0.0
    else:
        lost, cov = _fixed(st, r, what)
        cost = value * r["repair_pct"] / 100.0 * (lost + cov * (100 - r["insure_cover"]) / 100.0) / UNIT
    return _up(cost * (1 if garage else (100 + r["callout_pct"]) / 100.0))


def _fixed(st, r, what):
    """(uninsured, insured) wear a repair takes away. Urgent = back to urgent_pct, the cheap insured part first."""
    if what == "full":
        return st["lost"], st["cov"]
    need = max(0, st["lost"] + st["cov"] - int(UNIT * (100 - r["urgent_pct"]) / 100))
    cov = min(st["cov"], need)
    return need - cov, cov


# ------------------------------------------------------------------------------------------------------ the engine's book
def _new():
    return {"lost": 0, "cov": 0, "svc": 0, "km": 0, "low_t": None, "stop_t": None, "ins": [], "hits": {}, "hit_t": []}


class Fold:
    """One compute's condition book. resolve(app car name) -> dealer id or ""; car_at(sid, t) -> {"id"} or None (the one
    car the website saw near t)."""

    def __init__(self, c, resolve, car_at):
        self.c, self.resolve, self.car_at = c, resolve, car_at
        self.S, self.last, self.seen = {}, {}, {}      # sid -> {car: state}; sid -> (car, piece end); sid -> {(from, to)}
        blk = c.get("condition") if isinstance(c, dict) and isinstance(c.get("condition"), dict) else {}
        rows = blk.get("changes") if isinstance(blk.get("changes"), list) else []
        self._from = sorted(f for f in [_epoch(blk.get("start"))] + [_epoch(x.get("from")) for x in rows if isinstance(x, dict)]
                            if f is not None)
        self._r = {}

    def rules(self, t):
        k = bisect.bisect_right(self._from, t)         # the same between two dated rows
        if k not in self._r:
            self._r[k] = rules(self.c, t)
        return self._r[k]

    def state(self, sid, cid):
        return self.S.setdefault(sid, {}).setdefault(cid, _new())

    def peek(self, sid, cid):
        return (self.S.get(sid) or {}).get(cid) or _new()

    @staticmethod
    def _owned(p, cid):
        return bool(cid) and cid in (p.get("cars") or {}) and cid not in (p.get("impounded") or {})

    @staticmethod
    def _marks(st, r, t):
        """When the car went under the two lines; a repair above a line clears it."""
        gone = st["lost"] + st["cov"]
        for key, line in (("low_t", r["low_pct"]), ("stop_t", r["stop_pct"])):
            if gone > UNIT * (100 - line) / 100:
                st[key] = t if st[key] is None else min(st[key], t)
            else:
                st[key] = None

    def _wear(self, st, r, units, t):
        units = max(0, min(int(units), UNIT - st["lost"] - st["cov"]))
        st["cov" if any(a <= t < b for a, b in st["ins"]) else "lost"] += units
        return units

    def see(self, e, p, t):
        """One ledger entry after the engine folded it."""
        typ, sid = e.get("type"), e.get("sid")
        if typ not in ("car_use", "rp_hit", "sell_car") + KINDS or not isinstance(p, dict):
            return
        if typ == "sell_car":                          # sold: a car bought later starts new
            if e.get("car") not in p["cars"]:
                (self.S.get(sid) or {}).pop(e.get("car"), None)
        elif typ == "car_use":
            for x in sorted((x for x in e["pieces"] if isinstance(x, dict)), key=lambda x: _int(x.get("from"))):
                self._piece(sid, p, x)
        elif typ == "rp_hit":
            for row in sorted(e["hits"])[:HITS_MAX]:
                self._hit(sid, p, row)
        elif self._owned(p, e.get("car")):
            st = self.state(sid, e["car"])
            r = self.rules(t)
            if typ == "car_insure":
                a = max([t] + [b for _a, b in st["ins"]])
                st["ins"] = (st["ins"] + [[a, a + _int(e["days"]) * 86400]])[-8:]
            elif e["what"] == "service":
                st["svc"] = 0
            else:
                lost, cov = _fixed(st, dict(r, urgent_pct=_num(e.get("to")) or r["urgent_pct"]), e["what"])
                st["lost"] -= lost
                st["cov"] -= cov
                self._marks(st, r, t)

    def _piece(self, sid, p, x):
        f, to, km = _num(x.get("from")), _num(x.get("to")), _num(x.get("km"))
        if f is None or to is None:
            return
        cid = self.resolve(x.get("car")) or ""
        if to >= self.last.get(sid, ("", 0))[1]:
            self.last[sid] = (cid, to)
        done = self.seen.setdefault(sid, set())        # a piece handed over twice counts once
        r = self.rules(f)
        if (f, to) in done or not r["on"] or not km or km <= 0 or not self._owned(p, cid):
            return
        done.add((f, to))
        if len(done) > 2000:
            self.seen[sid] = set(sorted(done)[-1000:])
        st = self.state(sid, cid)
        kc = int(round(km * 100))
        late = max(0, min(kc, st["svc"] + kc - int(r["service_km"] * 100)))      # driven past the service: wears faster
        st["svc"] += kc
        st["km"] += kc
        self._wear(st, r, (kc + late * r["late_wear_pct"] / 100.0) * UNIT / (r["full_km"] * 100), f)
        self._marks(st, r, to)

    def _hit(self, sid, p, row):
        t, dv = _num(row[0]), _num(row[1])
        if t is None or dv is None:
            return
        r = self.rules(t)
        car = self.car_at(sid, t) or {}
        cid = car.get("id")
        if not (r["on"] and r["hits"] and self._owned(p, cid)):
            return
        st = self.state(sid, cid)
        if any(abs(t - o) < HIT_GAP_S for o in st["hit_t"]):
            return
        pct = max([q for lim, q in r["hit_steps"] if dv >= lim] or [0])
        day = time.strftime("%Y-%m-%d", time.localtime(t))
        room = min(r["hit_day_max"] * UNIT / 100 - st["hits"].get(day, 0),             # a bad evening has an end, and
                   UNIT * (99 - r["stop_pct"]) / 100 - st["lost"] - st["cov"])         # hits alone never stop the jobs
        units = max(0, min(pct * UNIT / 100, room))
        st["hit_t"] = (st["hit_t"] + [t])[-50:]
        if units > 0:
            st["hits"] = {k: v for k, v in list(st["hits"].items())[-6:]}
            st["hits"][day] = st["hits"].get(day, 0) + self._wear(st, r, units, t)
            self._marks(st, r, t)

    def job_cut(self, sid, p, t_end, t_start):
        """(% off, "low" | "stop" | "") for a job driven from t_start to t_end: by the car's condition at the START."""
        r = self.rules(t_end)
        if not r["on"]:
            return 0, ""
        cid = (self.car_at(sid, t_end) or {}).get("id")
        if not self._owned(p, cid):
            return 0, ""
        st = self.peek(sid, cid)
        if st["stop_t"] is not None and st["stop_t"] <= t_start:
            return r["stop_cut"], "stop"
        if st["low_t"] is not None and st["low_t"] <= t_start:
            return r["low_cut"], "low"
        return 0, ""

    # ------------------------------------------------------------------------------------------ what the driver sees
    def private(self, sid, p, shop_cars, t):
        """me.condition of one driver, or None while the part is off."""
        r = self.rules(t)
        if not r["on"]:
            return None
        cars = []
        for cid in p["cars"]:
            if not self._owned(p, cid):
                continue
            st, row = self.peek(sid, cid), shop_cars.get(cid) or {}
            v = value_of(row.get("price"), r)
            until = max([b for _a, b in st["ins"]] or [0])
            cars.append({"car": cid, "name": str(row.get("name") or cid), "pct": pct_of(st),
                         "state": "stop" if st["stop_t"] is not None else "low" if st["low_t"] is not None else "ok",
                         "km": st["km"] // 100, "service_left": int(r["service_km"]) - st["svc"] // 100,
                         "insured": int(until) if until > t else 0, "insure": insure_price(r, v),
                         "garage": {w: bill(st, r, v, w) for w in WHATS},
                         "callout": {w: bill(st, r, v, w, False) for w in WHATS}})
        return {"on": True, "hits": r["hits"], "now": self.last.get(sid, ("", 0))[0], "cars": cars,
                "rules": {k: r[k] for k in ("low_pct", "low_cut", "stop_pct", "stop_cut", "urgent_pct", "callout_pct",
                                            "garage_m", "service_km", "insure_days", "insure_cover")}}


def job_note(cut, why):
    return "" if not cut else (f"{cut:g} % less pay: the car was too damaged" if why == "stop" else
                               f"{cut:g} % less pay: the car needs a repair")


# ---------------------------------------------------------------------------------------------------- the engine's checks
def insure_price(r, value):
    return max(1, _up(value * r["insure_pct"] / 100.0))


def at_garage(pois, x, z, m):
    """The nearest garage within m metres of (x, z), else None. A garage is a garage, parts shop or car dealer of the map."""
    best = None
    for q in pois or ():
        if q.get("kind") in GARAGE_KINDS:
            d = math.hypot(q["x"] - x, q["z"] - z)
            if d <= m and (best is None or d < best[0]):
                best = (d, q)
    return best[1] if best else None


def spot_garage(spot, pois, r, t):
    """The garage the website saw this driver standing at (its own stamp {x, z, v, at}), else None."""
    if not isinstance(spot, dict):
        return None
    x, z, v, at = (_num(spot.get(k)) for k in ("x", "z", "v", "at"))
    if None in (x, z, v, at) or v > SPOT_KMH:
        return None
    return at_garage(pois, x, z, r["garage_m"])


def check(fold, action, sid, p, shop_cars, params, t, pois):
    """car_repair {car, what, quote} / car_insure {car, quote} -> (the entry's fields, message); ValueError with the
    player's text. The price is decided here; above the price the driver agreed to nothing is charged."""
    r = fold.rules(t) if fold is not None else None
    if r is None or not r["on"]:
        raise ValueError("car repairs are not open yet")
    cid = str(params.get("car") or "")
    if cid in (p.get("impounded") or {}):
        raise ValueError("that car is in the impound")
    if not fold._owned(p, cid):
        raise ValueError("that car is not in your garage")
    row = shop_cars.get(cid) or {}
    name, value, st = str(row.get("name") or cid), value_of(row.get("price"), r), fold.peek(sid, cid)
    quote = _int(params.get("quote"), -1)
    if action == "car_insure":
        if max([b for _a, b in st["ins"]] or [0]) - t > 86400:
            raise ValueError(f"the {name} is insured already")
        price, days = insure_price(r, value), int(r["insure_days"])
        out = {"car": cid, "name": name, "price": price, "days": days, "note": f"insured the {name} for {days} days"}
        msg = f"the {name} is insured for {days} days ({cash(price)})"
    else:
        what = params.get("what")
        if what not in WHATS:
            raise ValueError("pick a repair")
        gar = spot_garage(params.get("spot"), pois, r, t)
        price = bill(st, r, value, what, gar is not None)
        if price <= 0:
            raise ValueError(f"the {name} does not need that now")
        verb = {"full": "repaired the", "urgent": "quick repair of the", "service": "serviced the"}[what]
        out = {"car": cid, "name": name, "price": price, "what": what, "garage": gar is not None, "note": f"{verb} {name}"}
        if what == "urgent":
            out["to"] = r["urgent_pct"]
        msg = f"{verb} {name}: {cash(price)}" + ("" if gar else ", mechanic came to you")
        if price > quote >= 0 and gar is None and bill(st, r, value, what) <= quote:
            raise ValueError(f"you are not at a garage: here it costs {cash(price)}")
    if price > quote:
        raise ValueError(f"the price is now {cash(price)}: look again and confirm")
    if _int(p.get("money")) < price:
        raise ValueError(f"not enough money: it costs {cash(price)}")
    return out, msg


def check_hits(fold, params, t):
    """rp_hit's rows the career takes: the last 36 h, from the start on."""
    r = fold.rules(t) if fold is not None else None
    if r is None or not r["on"] or not r["hits"]:
        raise ValueError("hits do not count")
    rows = clean_hits(params.get("hits"))
    rows = [h for h in rows if t - HIT_AGE_S <= h[0] <= t + 120 and h[0] >= r["start_t"]]
    if not rows:
        raise ValueError("no hits to note")
    return rows


def clean_hits(v):
    """[[epoch, km/h lost at once], ...] in shape, else ValueError."""
    if not isinstance(v, list) or not 1 <= len(v) <= HITS_MAX:
        raise ValueError(f"1 to {HITS_MAX} hits")
    out = []
    for h in v:
        if not isinstance(h, (list, tuple)) or len(h) != 2 or _num(h[0]) is None or _num(h[1]) is None \
                or not 1.7e9 < h[0] < 4e9 or not 20 <= h[1] <= 500:
            raise ValueError("a hit is a time and a speed")
        out.append([int(h[0]), int(round(h[1]))])
    return sorted(out)


# ---------------------------------------------------------------------------------------------- the app: hard hits
class HitWatch:
    """Hard hits from the 10 Hz telemetry: the car loses speed far quicker than any brake can take it (HIT_G). Made to miss
    a hit rather than invent one:
      * a reset, a return to the pits, a teleport: the position jumps. Not a hit, and a hit less than CONFIRM_S before it
        is forgotten (the driver undid the crash);
      * a pause, a stutter, a frozen page: a gap between two readings, or a car that moved more than its speed allows;
      * only speed LOST counts: being pushed from behind, or hit while parked, costs nothing.
    feed(t, x, z, kmh, h) -> None or [t, km/h lost]. h = the travel direction atan2(dz, dx)."""
    HIT_G, MIN_KMH, WINDOW_S, GAP_S, CONFIRM_S, QUIET_S = 8.0, 25.0, 0.25, 0.25, 1.5, 5.0

    def __init__(self):
        self.reset()

    def reset(self, quiet_until=0.0):
        self.rows, self.pend, self.quiet = [], None, quiet_until

    def feed(self, t, x, z, kmh, h):
        if None in (x, z, kmh, h):
            self.reset(self.quiet)
            return None
        v = kmh / 3.6
        row = (t, x, z, v, v * math.cos(h), v * math.sin(h))
        prev = self.rows[-1] if self.rows else None
        if prev is not None:
            dt, moved = t - prev[0], math.hypot(x - prev[1], z - prev[2])
            if moved > max(prev[3], v) * max(dt, 0.0) * 1.6 + 3.0:           # a jump (reset) or a lag spike
                self.reset(t + 3.0)
                self.rows = [row]
                return None
            if moved < 1e-6 and v == prev[3] and v > 1.0:                    # the same reading again: a frozen page
                return None
            if not 0 < dt <= self.GAP_S:
                self.rows = [row]
                return self._ripe(t)
        self.rows = [r for r in self.rows if t - r[0] <= self.WINDOW_S] + [row]
        if t >= self.quiet:
            best = 0.0
            for a in self.rows[:-1]:
                dv = math.hypot(row[4] - a[4], row[5] - a[5])
                if a[3] > v and dv * 3.6 >= self.MIN_KMH and dv / max(t - a[0], 0.05) >= self.HIT_G * 9.81:
                    best = max(best, dv * 3.6)
            if best:
                if self.pend is None:
                    self.pend = [t, best]
                elif t - self.pend[0] < 1.0:
                    self.pend[1] = max(self.pend[1], best)
        return self._ripe(t)

    def _ripe(self, t):
        if self.pend is None or t - self.pend[0] < self.CONFIRM_S:
            return None
        got, self.pend = self.pend, None
        self.quiet = got[0] + self.QUIET_S
        return [int(got[0]), int(round(got[1]))]


# ------------------------------------------------------------------------------------------------- the app: the driver's side
STATE_TEXT = {"ok": "Good", "low": "Needs a repair: jobs pay less", "stop": "Too damaged for jobs"}
WHAT_TEXT = {"full": "Full repair", "urgent": "Quick repair", "service": "Service"}
PAGE = ("rp_condition", "Car condition", "rp_condition")
ART = {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "0,104 200,104 200,120 0,120", "h2"], ["rect", 40, 62, 120, 34, "r", 8],
             ["rect", 70, 44, 60, 22, "r", 6], ["circ", 72, 98, 11, "k"], ["circ", 130, 98, 11, "k"],
             ["pl", "104,16 122,34", "a", 7], ["circ", 100, 14, 9, "a"], ["circ", 98, 10, 5, "sky"]]}


class AppSide:
    """What the app knows of the condition: the career's block (me.private.condition), the hit watch, one toast a state."""
    SEND_S, KEEP_S, DAY_MAX = 60.0, 1800.0, 30

    def __init__(self):
        self.block, self.cars, self.said, self.watch, self.queue = None, {}, {}, HitWatch(), []
        self.sent_at, self.sent_n, self.day = 0.0, 0, None

    @property
    def on(self):
        return self.block is not None

    def update(self, core, me):
        """The menu's answer changed. Junk in the block switches the part off, never the rest of the app."""
        try:
            self._update(core, me)
        except Exception:                          # noqa: BLE001
            self.block, self.cars = None, {}

    def _update(self, core, me):
        pv = me.get("private") if isinstance(me, dict) and me.get("known") is True else None
        b = pv.get("condition") if isinstance(pv, dict) else None
        ok = isinstance(b, dict) and b.get("on") is True and isinstance(b.get("cars"), list) and isinstance(b.get("rules"), dict)
        self.block = b if ok else None
        self.cars = {x["car"]: x for x in b["cars"] if _row_ok(x)} if ok else {}
        if not ok:
            return
        for cid, x in self.cars.items():
            due = x["service_left"] <= 0
            now, was = (x["state"], due), self.said.get(cid, ("ok", False))
            if x["state"] != was[0] and x["state"] == "low":
                core.toast("warn", f"Your {x['name']} needs a repair: jobs pay {b['rules'].get('low_cut', 0):g} % less (F7 > Driver)")
            elif x["state"] != was[0] and x["state"] == "stop":
                core.toast("err", f"Your {x['name']} is too damaged for jobs: repair it (F7 > Driver)")
            elif due and not was[1]:
                core.toast("info", f"Your {x['name']} is due for a service: it wears faster now (F7 > Driver)")
            self.said[cid] = now

    def driving(self, core):
        """The row of the own car driven right now (the website's answer of the last 90 s), else None."""
        car = getattr(core, "car", None)
        if not self.on or not car or car.get("state") not in ("own", "starter") or core.clock() - core.car_t > 90:
            return None
        return self.cars.get(car.get("id"))

    def refuse(self, core):
        """Why no job can be taken in this car ("" = fine)."""
        x = self.driving(core)
        return f"your {x['name']} is too damaged for jobs: repair it, or take another car" if x and x["state"] == "stop" else ""

    def feed(self, core, s, now):
        """One telemetry sample. A fault here never stops the jobs, fuel and cameras that come after it."""
        try:
            self._feed(core, s, now)
        except Exception:                          # noqa: BLE001
            self.watch, self.queue = HitWatch(), []

    def _feed(self, core, s, now):
        if not (self.on and self.block.get("hits") is True and core.rules_on):
            self.watch.reset()
            return
        if self.day != core.day:
            self.day, self.sent_n = core.day, 0
        hit = self.watch.feed(s["t"], s["x"], s["z"], s["kmh"], s["h"])
        x = self.driving(core) if hit else None
        if x:
            self.queue = (self.queue + [hit])[-HITS_MAX:]
            core.toast("warn", f"Hard hit: your {x['name']} is damaged", key="hit", every=20)
        if self.queue and now - self.sent_at >= self.SEND_S and self.sent_n < self.DAY_MAX:
            self.sent_at = now
            self.queue = [h for h in self.queue if now - h[0] < self.KEEP_S]
            if self.queue and core.send("rp_hit", {"hits": self.queue}, "Car damage", {"kind": "hit"}):
                self.queue, self.sent_n = [], self.sent_n + 1

    def garage(self, core):
        """The garage the car stands at now, else None."""
        s = core.sample
        if not self.on or s is None or not core.live or core.world is None or s["kmh"] > SPOT_KMH:
            return None
        return at_garage(getattr(core.world, "pois", None), s["x"], s["z"], _num(self.block["rules"].get("garage_m")) or 80)

    def nearest(self, core):
        """(the nearest garage, metres) or None. Only garages beside driven road (core.place_ok, like the fuel stations):
        most villages of the map cannot be reached in the game."""
        s = core.sample
        if s is None or core.world is None:
            return None
        rows = [(math.hypot(q["x"] - s["x"], q["z"] - s["z"]), i, q)
                for i, q in enumerate(getattr(core.world, "pois", None) or ()) if q.get("kind") in GARAGE_KINDS and core.place_ok(dict(q, type="poi"))]
        return (min(rows)[2], min(rows)[0]) if rows else None

    def line(self):
        """The tile's line."""
        bad = sorted((x for x in self.cars.values()), key=lambda x: x["pct"])
        return "No cars yet" if not bad else f"{bad[0]['name']}: {bad[0]['pct']} %"


def _row_ok(x):
    return (isinstance(x, dict) and isinstance(x.get("car"), str) and isinstance(x.get("name"), str)
            and x.get("state") in STATE_TEXT and all(_num(x.get(k)) is not None for k in ("pct", "service_left", "insured", "insure"))
            and all(isinstance(x.get(k), dict) and all(_num(x[k].get(w)) is not None for w in WHATS) for k in ("garage", "callout")))


def confirm_box(x, action, what, price, money, at, rules, cur):
    """The confirm box (evo_drift's shape + action, params) of one repair, service or insurance."""
    if action == "car_insure":
        days = _int(rules.get("insure_days"), 7)
        title, params = f"Insure the {x['name']}", {"car": x["car"], "quote": price}
        note = f"{days} days. Wear in that time costs {rules.get('insure_cover', 0):g} % less to repair. It does not renew by itself."
    else:
        title, params = f"{WHAT_TEXT[what]}: {x['name']}", {"car": x["car"], "what": what, "quote": price}
        note = {"full": "The car is as good as new.",
                "urgent": f"Back to {rules.get('urgent_pct', 0):g} %: enough for full pay.",
                "service": f"The next one is due in {_int(rules.get('service_km'))} km."}[what]
        if not at:
            note += f" The mechanic comes to you: {rules.get('callout_pct', 0):g} % extra. Cheaper at a garage."
    return {"title": title, "rows": [("Price", cur(price)), ("Wallet now", cur(money)), ("Wallet after", cur(money - price))],
            "note": note, "ok": f"Pay · {cur(price)}", "bad": False, "action": action, "params": params}


def draw_page(menu, ui, d):
    """F7 > Driver > Car condition (menu = evo_rp_app.RPMenu)."""
    core, P, p = menu.rp.core, ui.pal, ui.paint
    side = core.cond
    x, y, w = ui.CX, ui.CY, ui.CW
    if not core.share or not core.rules_on:
        return ui.notice(x, y, w, 160, "Car condition is paused", "Switch on Share my drive and Realism rules in F7 > Settings.", "lock")
    if not side.on:
        return ui.notice(x, y, w, 160, "Car condition is not switched on yet",
                         "The career on chilleddvs.com switches each roleplay part on by itself.", "lock")
    y = menu._note(ui, d, y)
    can, _why = menu._can(d)
    r, at = side.block["rules"], side.garage(core)
    cur = lambda n: menu.rp.host.fmt_money(core.currency, n)                    # noqa: E731
    money = core.money if core.money is not None else 0
    ui.card(x, y, w, 78, accent=True)
    p.text(x + 20, y + 14, "YOU ARE AT A GARAGE" if at else "NO GARAGE HERE", ui.COND, 20, P["money"] if at else P["fg"])
    p.text(x + 20, y + 46, "Repairs at the normal price." if at else
           f"A mechanic comes to you for {r.get('callout_pct', 0):g} % extra. A garage is cheaper.", ui.TEXT, 13, P["muted"], maxw=w - 260)
    near = None if at else side.nearest(core)
    if near:
        g = dict(near[0], type="poi", name=near[0].get("label") or "Garage")
        p.button(x + w - 220, y + 20, 200, 38, "Route to a garage", lambda: (core.set_gps(g), ui.render()), "ghost", 12)
    y += 90
    here = side.driving(core)
    first = here["car"] if here else side.block.get("now")
    cars = sorted(side.cars.values(), key=lambda c: (c["car"] != first, c["pct"], c["name"]))
    if not cars:
        return ui.notice(x, y, w, 120, "No car of your own yet", "Only your own cars wear. Borrowed and rented cars never do.", "car")
    per, rh, key = 3, 122, "rp_condition"
    pages = -(-len(cars) // per)
    pg = max(0, min(pages - 1, ui.mode.nav.page.get(key, 0)))
    for i, c in enumerate(cars[pg * per:pg * per + per]):
        cy = y + i * (rh + 8)
        ui.card(x, cy, w, rh)
        col = {"ok": P["money"], "low": P["warn"], "stop": P["danger"]}[c["state"]]
        p.text(x + 20, cy + 12, c["name"], ui.COND, 20, P["fg"], maxw=w - 420)
        p.text(x + w - 20, cy + 12, f"{c['pct']} %", ui.COND, 24, col, anchor="ne")
        p.text(x + w - 100, cy + 18, STATE_TEXT[c["state"]], ui.TEXT, 13, col, anchor="ne", maxw=300)
        p.bar(x + 20, cy + 46, w - 40, 8, c["pct"] / 100.0, col)
        left = _int(c["service_left"])
        days = max(1, _up((c["insured"] - core.clock()) / 86400.0)) if c["insured"] > core.clock() else 0
        p.text(x + 20, cy + 62, f"Service in {left} km" if left > 0 else "Service due: wears faster", ui.TEXT, 12.5,
               P["muted"] if left > 0 else P["warn"])
        p.text(x + w - 20, cy + 62, ("Insured: last day" if days == 1 else f"Insured: {days} days left") if days else "Not insured", ui.TEXT, 12.5, P["muted"], anchor="ne")
        prices = c["garage" if at else "callout"]
        bw = (w - 40 - 36) / 4
        for k, what in enumerate(WHATS + ("insure",)):
            n = c["insure"] if what == "insure" else _int(prices[what])
            action = "car_insure" if what == "insure" else "car_repair"
            need = n > 0 and not (what == "insure" and days > 1)
            label = f"{WHAT_TEXT.get(what, 'Insurance')} · {cur(n)}" if n > 0 else WHAT_TEXT[what]
            cb = (lambda c=c, a=action, wh=what, n=n: menu._confirm(confirm_box(c, a, wh, n, money, at, r, cur))) \
                if can and need and money >= n else None
            p.button(x + 20 + k * (bw + 12), cy + 82, bw, 30, label, cb,
                     "primary" if what == "urgent" and c["state"] != "ok" else "ghost", 11)
    fy = y + per * (rh + 8) + 2
    ui.pager(x, fy, w, key, pg, pages)
    p.text(x + 20, fy + 38, f"Below {r.get('low_pct', 0):g} %: {r.get('low_cut', 0):g} % less pay. At {r.get('stop_pct', 0):g} %: "
           "no jobs in that car. Borrowed cars never wear.", ui.TEXT, 12.5, P["muted"], maxw=w - 40)


# ------------------------------------------------------------------------------------------------------------- Spanish
ES = {
    "Car condition": "Estado del coche",
    "Car condition is paused": "El estado del coche está en pausa",
    "Switch on Share my drive and Realism rules in F7 > Settings.": "Activa Compartir mi ruta y Normas de realismo en F7 > Ajustes.",
    "Car condition is not switched on yet": "El estado del coche aún no está activado",
    "You are at a garage": "Estás en un taller",
    "No garage here": "Aquí no hay taller",
    "Repairs at the normal price.": "Reparaciones al precio normal.",
    "A mechanic comes to you for {0} % extra. A garage is cheaper.": "Un mecánico va hasta ti por un {0} % más. El taller sale más barato.",
    "Route to a garage": "Ruta a un taller",
    "No car of your own yet": "Aún no tienes coche propio",
    "Only your own cars wear. Borrowed and rented cars never do.": "Solo se desgastan tus coches. Los prestados y alquilados, nunca.",
    "Good": "Bien",
    "Needs a repair: jobs pay less": "Necesita reparación: los trabajos pagan menos",
    "Too damaged for jobs": "Demasiado dañado para trabajar",
    "Service in {0} km": "Revisión en {0} km",
    "Service due: wears faster": "Toca revisión: se desgasta más rápido",
    "Insured: {0} days left": "Asegurado: quedan {0} días",
    "Insured: last day": "Asegurado: último día",
    "Not insured": "Sin seguro",
    "Full repair": "Reparación completa",
    "Quick repair": "Reparación rápida",
    "Service": "Revisión",
    "Insurance": "Seguro",
    "Full repair · {0}": "Reparar todo · {0}",
    "Quick repair · {0}": "Rápida · {0}",
    "Service · {0}": "Revisión · {0}",
    "Insurance · {0}": "Seguro · {0}",
    "Below {0} %: {1} % less pay. At {2} %: no jobs in that car. Borrowed cars never wear.":
        "Por debajo del {0} %: {1} % menos de pago. Al {2} %: sin trabajos con ese coche. Los prestados no se desgastan.",
    "No cars yet": "Aún no hay coches",
    "Insure the {0}": "Asegurar el {0}",
    "{0} days. Wear in that time costs {1} % less to repair. It does not renew by itself.":
        "{0} días. Reparar el desgaste de ese tiempo cuesta un {1} % menos. No se renueva solo.",
    "The car is as good as new.": "El coche queda como nuevo.",
    "Back to {0} %: enough for full pay.": "Vuelve al {0} %: suficiente para cobrar todo.",
    "The next one is due in {0} km.": "La próxima toca en {0} km.",
    "The car is as good as new. The mechanic comes to you: {0} % extra. Cheaper at a garage.":
        "El coche queda como nuevo. El mecánico va hasta ti: {0} % más. En un taller es más barato.",
    "Back to {0} %: enough for full pay. The mechanic comes to you: {1} % extra. Cheaper at a garage.":
        "Vuelve al {0} %: suficiente para cobrar todo. El mecánico va hasta ti: {1} % más. En un taller es más barato.",
    "The next one is due in {0} km. The mechanic comes to you: {1} % extra. Cheaper at a garage.":
        "La próxima toca en {0} km. El mecánico va hasta ti: {1} % más. En un taller es más barato.",
    "Pay · {0}": "Pagar · {0}",
    "Your {0} needs a repair: jobs pay {1} % less (F7 > Driver)": "Tu {0} necesita reparación: los trabajos pagan un {1} % menos (F7 > Piloto)",
    "Your {0} is too damaged for jobs: repair it (F7 > Driver)": "Tu {0} está demasiado dañado para trabajar: repáralo (F7 > Piloto)",
    "Your {0} is due for a service: it wears faster now (F7 > Driver)": "A tu {0} le toca revisión: ahora se desgasta más rápido (F7 > Piloto)",
    "Your {0} is too damaged for jobs: repair it, or take another car": "Tu {0} está demasiado dañado para trabajar: repáralo o usa otro coche",
    "Hard hit: your {0} is damaged": "Golpe fuerte: tu {0} está dañado",
    # the career's answers and pay history
    "Repair car": "Reparar coche",
    "Insure car": "Asegurar coche",
    "Car damage": "Daños del coche",
    "repaired the {0}": "reparaste el {0}",
    "quick repair of the {0}": "reparación rápida del {0}",
    "serviced the {0}": "revisión del {0}",
    "insured the {0} for {1} days": "aseguraste el {0} por {1} días",
    "repaired the {0}: {1}": "reparaste el {0}: {1}",
    "quick repair of the {0}: {1}": "reparación rápida del {0}: {1}",
    "serviced the {0}: {1}": "revisión del {0}: {1}",
    "repaired the {0}: {1}, mechanic came to you": "reparaste el {0}: {1}, el mecánico fue hasta ti",
    "quick repair of the {0}: {1}, mechanic came to you": "reparación rápida del {0}: {1}, el mecánico fue hasta ti",
    "serviced the {0}: {1}, mechanic came to you": "revisión del {0}: {1}, el mecánico fue hasta ti",
    "the {0} is insured for {1} days ({2})": "el {0} está asegurado {1} días ({2})",
    "{0} % less pay: the car needs a repair": "{0} % menos de pago: el coche necesita reparación",
    "{0} % less pay: the car was too damaged": "{0} % menos de pago: el coche estaba demasiado dañado",
    "{0} ({1} % less pay: the car needs a repair)": "{0} ({1} % menos de pago: el coche necesita reparación)",
    "{0} ({1} % less pay: the car was too damaged)": "{0} ({1} % menos de pago: el coche estaba demasiado dañado)",
    "car repairs are not open yet": "las reparaciones aún no están abiertas",
    "that car is in the impound": "ese coche está en el depósito",
    "the {0} is insured already": "el {0} ya está asegurado",
    "the {0} does not need that now": "el {0} no necesita eso ahora",
    "you are not at a garage: here it costs {0}": "no estás en un taller: aquí cuesta {0}",
    "the price is now {0}: look again and confirm": "el precio ahora es {0}: míralo otra vez y confirma",
    "not enough money: it costs {0}": "no hay dinero suficiente: cuesta {0}",
    "pick a repair": "elige una reparación",
}
