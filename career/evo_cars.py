"""ChilledDVS EVO 6.2 car link (2026-12-20 (6.2)): own, rent or borrow a car (D1).

The rules of CARS_RENT_SPEC 1.2-1.6, 2.3 and 3.1 as pure functions (INTEGRATION_62 2.6, F3, K25, K36, K37, K52).
The engine (evo_career.py) loads this file with _mod62("evo_cars"), keeps the state in the person dict (rent,
car_paid, rent_days, car_last) and writes the rows; this module decides.

- Pure, stdlib only, no file or network I/O, no wall clock: every function takes the time it decides for.
- `shop` is the engine's shop(c) ({"classes": {id: {...}}, "cars": {id: {...}}}); the config form (lists) works too.
- Player texts are plain short English and never promise what the server cannot see (EVO 0.10 logs name no car).
"""
import bisect
import datetime
import re
import unicodedata

RENT_DEFAULTS = {"enabled": False, "start": "", "pct": 1, "grace_s": 60, "gap_s": 120, "piece_s": 600,
                 "min_app": "6.0", "servers": ["nords"], "texts": {}}

# CARS 4 (served as shop.texts, K25) with P2 5.7's car-pill and borrowed-toast texts merged in. {name} is the dealer
# name when the car resolved, else the app's name; {total} is me.real.pct; {pct} the registered-car %.
RENT_TEXTS = {
    # HUD car pill (P2 5.7 amends CARS 4.1). Colours: green for own/starter/rented, fg for borrowed, muted unknown.
    "pill_own": "YOUR CAR · {name} · REALISM +{total} %",
    "pill_rented": "RENTED · {name} · REALISM +{total} %",
    "pill_own_full": "YOUR CAR · {name} · REALISM COMPLETE",
    "pill_rented_full": "RENTED · {name} · REALISM COMPLETE",
    "pill_borrowed": "BORROWED · standard pay · rent it for €{rent} today",
    "pill_borrowed_starter": "BORROWED · standard pay · free starter: F7",
    "pill_unknown": "CAR NOT RECOGNISED · standard pay",
    "pill_own_off": "YOUR CAR · {name} · realism rules off",
    "pill_rented_off": "RENTED · {name} · realism rules off",
    "pill_borrowed_off": "BORROWED · {name} · realism rules off",
    # CARS 4.1's own pill texts: the fallback when a dated P2 row sets every realism part to 0 (P2 5.7)
    "pill_own_plain": "YOUR CAR · {name} · +{pct} %",
    "pill_own_nopct": "YOUR CAR · {name} · realism bonus",
    "pill_rented_plain": "RENTED · {name} · +{pct} % until midnight",
    # toasts (the borrowed toast as P2 5.7 amends it)
    "toast_borrowed": "Borrowed car: standard pay. Rent the {name} until midnight for €{rent} (F7 > Garage) for the "
                      "realism bonus, or buy it for €{price}.",
    "toast_borrowed_starter": "Borrowed car: standard pay. Take it as your free starter car (F7 > Garage) and drive "
                              "with the realism bonus.",
    "toast_rented": "Rented: {name} until midnight · +{pct} %",
    # CARS 4.2: garage, dealer, confirms (F7 and /evo/me)
    "garage_note": "Your car is linked while the app runs with roleplay on. Cars you own (your free starter too) or "
                   "rent for the day earn the realism bonus; any other car is borrowed: free to drive, standard pay.",
    "dealer_line": "€{price} · or rent today €{rent}",
    "dealer_foot": "A day pass costs 1 % of the price and lasts until midnight (a drive you start before midnight "
                   "counts to its finish). Sell back for {sell_back} % of what you paid. One free starter car per "
                   "driver ({starter_class} class).",
    "rent_note": "Earns the realism bonus (+{pct} %) on driving pay in the {name} until midnight. Not refunded. The "
                 "app (roleplay on) has to see your car.",
    "buy_note": "Yours for good: every drive in it earns the realism bonus. Sells back for {sell_back} % ({back}).",
    "buy_note_credit": "Today's day pass (€{rent}) is taken off the price.",
    "sell_note": "After selling, the {name} is borrowed (standard pay) unless you rent it. Buying it back costs the "
                 "full price.",
    "starter_note": "Your one free starter car: yours for good, earns the realism bonus, cannot be sold.",
    "settings_rp_off": "With roleplay off the server cannot see your car: every car pays standard (no realism bonus).",
    "update_note": "Cars are linked from {date}: own or rent a car for +{pct} % pay. Update the app: "
                   "chilleddvs.com/evo",
    "banner": "From {date} {time}: own it or rent it. Every car stays free to drive; cars you own or rent for the day "
              "earn +{pct} % on driving pay. How it works",
    "starter_confirm": "Take the {name} as your free starter car? It is yours for good, earns the realism bonus "
                       "whenever you drive it, and cannot be sold. You can only pick one.",
    "garage_count": "{n} car(s) in your garage",
    "dealer_count": "{n} EVO cars in {k} classes · buy or rent",
    "garage_hint": "Cars you own or rent earn the realism bonus while the app sees you drive them; every other car is "
                   "free to drive (standard pay).",
    "shop_hint": "Buy or rent cars, titles and a number plate, bet on a race or back a driver: here (signed in) or on "
                 "chilleddvs.com/evo/me.",
    # CARS 4.3 private history rows and 4.4 sponsor texts
    "row_pass": "day pass: {name} (until midnight)",
    "row_buy_credit": " (today's €{rent} day pass taken off)",
    "sponsor_rental": " (a rental does not count)",
}
TEXT_MAX = 200                         # an override in rent.texts longer than this is ignored (CARS 2.3)
REGISTERED = ("own", "starter", "rented")
STATES = ("own", "starter", "rented", "borrowed", "unknown", "off")
CAR_PIECES_MAX = 6
PIECE_ID_RE = r"^[A-Za-z0-9_]{1,60}$"
_PIECE_ID = re.compile(PIECE_ID_RE)
_SQ_RE = re.compile(r"^-?\d{1,3}:-?\d{1,3}$")
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_APP_RE = re.compile(r"^\d{1,3}\.\d{1,3}$")
PIECE_SPAN_MAX = 1800                  # K37: to <= from + 1800
PIECE_KM_PER_S = 0.09                  # K37: km <= (to - from) * 0.09 (324 km/h)
PIECE_MV_MAX = 1830
PIECE_SQ_MAX = 30
PIECE_SIL_MAX = 86400
PIECE_UNC_MAX = 5
PIECE_EPOCH_MIN = 1.7e9
PIECE_LOOKBACK_S = 36 * 3600           # CARS 3.1: from >= max(start_t, t - 36 h)
PIECE_FUTURE_S = 120                   # CARS 3.1: to <= t + 120
PIECE_NAME_MAX = 48
UNKNOWN_MAX = 200                      # cars_unknown.json rows (CARS 2.4.5)


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return default


def _num(v):
    """A finite int or float that is not a bool, else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def _whole(v):
    """An int (not bool), or a float with no fraction, as int; else None."""
    n = _num(v)
    if n is None or n != int(n):
        return None
    return int(n)


def _clamp(v, lo, hi, default):
    n = _whole(v)
    return default if n is None else max(lo, min(hi, n))


def _epoch_of(ts):
    """Local "YYYY-MM-DD HH:MM:SS" -> epoch (naive datetimes are local time, as the engine's _epoch), else None."""
    if not isinstance(ts, str) or not _TS_RE.match(ts):
        return None
    try:
        return datetime.datetime(int(ts[0:4]), int(ts[5:7]), int(ts[8:10]), int(ts[11:13]), int(ts[14:16]),
                                 int(ts[17:19])).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def day_end_epoch(day):
    """Unix time of the local midnight that ends `day` (the engine's day_end_epoch; DST-safe). None for a bad day."""
    if not isinstance(day, str) or not _DAY_RE.match(day):
        return None
    try:
        d = datetime.date.fromisoformat(day) + datetime.timedelta(days=1)
        return int(datetime.datetime.combine(d, datetime.time()).timestamp())
    except (ValueError, OverflowError, OSError):
        return None


def _cars(shop):
    """{dealer id: row} from the engine's shop(c) (a dict) or a config shop (a list of rows)."""
    cars = (shop or {}).get("cars") if isinstance(shop, dict) else None
    if isinstance(cars, dict):
        return {k: v for k, v in cars.items() if isinstance(k, str) and isinstance(v, dict)}
    out = {}
    for x in cars if isinstance(cars, list) else []:
        if isinstance(x, dict) and isinstance(x.get("id"), str) and x["id"]:
            out[x["id"]] = x
    return out


def _classes(shop):
    cl = (shop or {}).get("classes") if isinstance(shop, dict) else None
    if isinstance(cl, dict):
        return {k: v for k, v in cl.items() if isinstance(v, dict)}
    out = {}
    for x in cl if isinstance(cl, list) else []:
        if isinstance(x, dict) and isinstance(x.get("id"), str):
            out[x["id"]] = x
    return out


def _cls_of(row):
    return row.get("class") if isinstance(row.get("class"), str) else row.get("cls")


def list_price(shop, cid):
    """The dealer list price of a car: its own price, else its class price; 0 when unknown."""
    row = _cars(shop).get(cid)
    if row is None:
        return 0
    cls = _classes(shop).get(_cls_of(row)) or {}
    return max(0, _int(row.get("price"), _int(cls.get("price"))))


def money(n):
    return "€" + f"{max(0, int(n)):,}"


# ------------------------------------------------------------------------------------------------ rules (CARS 2.3)
def rent_rules(c):
    """The bounded rent block: enabled, start, start_t (epoch or None), pct, grace_s, gap_s, piece_s, min_app,
    servers, texts (RENT_TEXTS with the valid overrides). Never raises. An already bounded dict passes through."""
    if isinstance(c, dict) and "start_t" in c and "piece_s" in c and "texts" in c:
        return c
    blk = c.get("rent") if isinstance(c, dict) else None
    if not isinstance(blk, dict):
        blk = {}
    start = blk.get("start") if isinstance(blk.get("start"), str) else ""
    start_t = _epoch_of(start)
    if start_t is None:
        start = ""
    app = blk.get("min_app")
    servers = blk.get("servers")
    if not (isinstance(servers, list) and 1 <= len(servers) <= 8
            and all(isinstance(x, str) and 1 <= len(x) <= 32 for x in servers)):
        servers = list(RENT_DEFAULTS["servers"])
    texts = dict(RENT_TEXTS)
    over = blk.get("texts")
    if isinstance(over, dict):
        for k, v in over.items():
            if k in RENT_TEXTS and isinstance(v, str) and len(v) <= TEXT_MAX:
                texts[k] = v
    return {"enabled": blk.get("enabled") is True, "start": start, "start_t": start_t,
            "pct": _clamp(blk.get("pct"), 0, 10, RENT_DEFAULTS["pct"]),
            "grace_s": _clamp(blk.get("grace_s"), 10, 600, RENT_DEFAULTS["grace_s"]),
            "gap_s": _clamp(blk.get("gap_s"), 30, 600, RENT_DEFAULTS["gap_s"]),
            "piece_s": _clamp(blk.get("piece_s"), 120, 1800, RENT_DEFAULTS["piece_s"]),
            "min_app": app if isinstance(app, str) and _APP_RE.match(app) else RENT_DEFAULTS["min_app"],
            "servers": list(servers), "texts": texts}


def rent_live(c, t):
    """True when rent is enabled, has a start and t >= start (CARS 1.9). `c` is the config or rent_rules(c)."""
    r = rent_rules(c)
    n = _num(t)
    return bool(r["enabled"] and r["start_t"] is not None and n is not None and n >= r["start_t"])


# --------------------------------------------------------------------------------------------- resolver (CARS 1.5)
def car_key(name):
    """NFKD, drop combining marks, casefold, keep letters and digits: "KTM X Bow GT2" == "KTM X-Bow GT2"."""
    s = unicodedata.normalize("NFKD", name if isinstance(name, str) else str(name or ""))
    return "".join(ch for ch in "".join(ch for ch in s if not unicodedata.combining(ch)).casefold() if ch.isalnum())


def car_map(shop, aliases):
    """{car_key: dealer id} for every dealer name plus the aliases {app name: dealer id} (shop.car_names, K36).
    An alias wins over a dealer name; an alias to an id that is not a dealer car is ignored; two dealer cars (or two
    aliases) with the same key and different ids map to nothing."""
    cars = _cars(shop)
    out, bad = {}, set()
    for cid in sorted(cars):
        k = car_key(cars[cid].get("name") or cid)
        if not k:
            continue
        if k in out and out[k] != cid:
            bad.add(k)
        out[k] = cid
    for k in bad:
        del out[k]
    al, abad = {}, set()
    for name in sorted(k for k in aliases if isinstance(k, str)) if isinstance(aliases, dict) else []:
        cid = aliases[name]
        if not isinstance(cid, str) or cid not in cars:
            continue
        k = car_key(name)
        if not k:
            continue
        if k in al and al[k] != cid:
            abad.add(k)
        al[k] = cid
    for k in abad:
        del al[k]
    out.update(al)
    return out


def _variant(row, car_id):
    """The variant key whose presets list holds car_id exactly (the packs hook, CARS 1.10), else None."""
    if not car_id or not isinstance(car_id, str) or not isinstance(row.get("variants"), list):
        return None
    hit = None
    for v in row["variants"]:
        if isinstance(v, dict) and isinstance(v.get("key"), str):
            presets = v.get("presets") if isinstance(v.get("presets"), list) else [v["key"]]
            if car_id in presets:
                if hit is not None:
                    return None
                hit = v["key"]
    return hit


def resolve(cmap, shop, name, car_id=""):
    """{"id", "name", "cls", "variant"} for an app car name, else None. Exact keys only: never a prefix, a token
    similarity or a cross-class guess. car_id (the packs hook) only names the variant of the resolved car."""
    if not isinstance(name, str) or not isinstance(cmap, dict):
        return None
    cid = cmap.get(car_key(name))
    row = _cars(shop).get(cid) if cid else None
    if row is None:
        return None
    return {"id": cid, "name": str(row.get("name") or cid), "cls": _cls_of(row), "variant": _variant(row, car_id)}


# ------------------------------------------------------------------------------------------- day pass (CARS 1.2)
def pass_price(shop, cid, rules):
    """The day pass price: a car with its own price -> price * pct // 100; else the class override
    (shop.classes[cls].rent), else the class price * pct // 100. 0 for an unknown car."""
    r = rent_rules(rules)
    row = _cars(shop).get(cid)
    if row is None:
        return 0
    cls = _classes(shop).get(_cls_of(row)) or {}
    cprice = max(0, _int(cls.get("price")))
    price = max(0, _int(row.get("price"), cprice))
    if price != cprice:
        return price * r["pct"] // 100
    over = cls.get("rent")
    if _whole(over) is not None and over >= 0:
        return int(over)
    return price * r["pct"] // 100


def _owned(cars, impounded, cid):
    """Owned = in the garage and not in the impound (2.10 I.2: an impounded car is not owned)."""
    if not cid or isinstance(impounded, dict) and cid in impounded:
        return False
    return isinstance(cars, (dict, list, set, tuple)) and cid in cars


def check_rent(p, shop, rules, cid, day, t, realism_car_on):
    """The rent_car entry fields {car, name, cls, price, day, until}; ValueError(player message) when refused.
    `day` is the local day of t (the engine's local_day); `until` is the local midnight that ends it."""
    r = rent_rules(rules)
    if not r["enabled"] or r["start_t"] is None:
        raise ValueError("day passes are not open yet")
    if _num(t) is None or t < r["start_t"]:
        raise ValueError(f"renting opens on {r['start'][:16]}")
    if not realism_car_on:
        raise ValueError("day passes open with the realism bonus")
    cid = cid if isinstance(cid, str) else ""
    row = _cars(shop).get(cid)
    until = day_end_epoch(day)
    if row is None or until is None:
        raise ValueError("pick a car from the list")
    name = str(row.get("name") or cid)
    if _owned(p.get("cars"), p.get("impounded"), cid):
        raise ValueError(f"the {name} is yours already: it earns the bonus without a pass")
    rent = p.get("rent") if isinstance(p.get("rent"), dict) else {}
    if isinstance(rent.get(day), dict) and cid in rent[day]:
        raise ValueError(f"you rented the {name} for today already (until midnight)")
    price = pass_price(shop, cid, r)
    if _int(p.get("money")) < price:
        raise ValueError(f"not enough money: a day pass for the {name} costs {money(price)}")
    return {"car": cid, "name": name, "cls": _cls_of(row), "price": price, "day": day, "until": until}


def pass_credit(p, cid, day, price):
    """buy_car on a day the car was rented: min(price after the voucher, today's unused pass price); else 0."""
    rent = p.get("rent") if isinstance(p, dict) and isinstance(p.get("rent"), dict) else {}
    ps = rent.get(day) if isinstance(rent.get(day), dict) else {}
    q = ps.get(cid) if isinstance(ps.get(cid), dict) else None
    if q is None or q.get("used"):
        return 0
    return max(0, min(_int(price), _int(q.get("price"))))


# ------------------------------------------------------------------------------- pieces (CARS 3.1, P2 8.2, K37)
def _clean_name(v):
    """evo_actions.clean_name (NFKC, each run of whitespace one space, stripped), then 1-48 printable characters."""
    if not isinstance(v, str):
        return None
    s = " ".join(unicodedata.normalize("NFKC", v).split())
    if not 1 <= len(s) <= PIECE_NAME_MAX or not s.isprintable():
        return None
    return s


def clean_piece(x, rules=None, t=None, start_t=None):
    """One piece with all 11 fields checked (K37), else None. With rules / t / start_t also CARS 3.1's bounds:
    to - from <= piece_s + 120, to <= t + 120, from >= max(start_t, t - 36 h). Keeps only the fields given
    (car, from, to, mv, id always), in a fixed order; km is rounded to 2 decimals; missing mv counts 0."""
    if not isinstance(x, dict):
        return None
    car = _clean_name(x.get("car"))
    f, to = _whole(x.get("from")), _whole(x.get("to"))
    if car is None or f is None or to is None or not (PIECE_EPOCH_MIN < f < to <= f + PIECE_SPAN_MAX):
        return None
    span = to - f
    mv = _whole(x.get("mv", 0))
    if mv is None or not 0 <= mv <= PIECE_MV_MAX or mv > span + 30:
        return None
    cid = x.get("id", "")
    if cid is None:
        cid = ""
    if not isinstance(cid, str) or (cid and not _PIECE_ID.match(cid)):
        return None
    if rules is not None and span > rent_rules(rules)["piece_s"] + 120:
        return None
    if t is not None and (_num(t) is None or to > t + PIECE_FUTURE_S or f < t - PIECE_LOOKBACK_S):
        return None
    if start_t is not None and (_num(start_t) is None or f < start_t):
        return None
    out = {"car": car, "from": f, "to": to, "mv": mv, "id": cid}
    if "km" in x:
        km = _num(x["km"])
        if km is None or not 0 <= km <= span * PIECE_KM_PER_S:
            return None
        out["km"] = round(km, 2)
    if "duty" in x:
        d = _num(x["duty"])
        if d is None or not 0 <= d <= span + 30:
            return None
        out["duty"] = int(round(d))
    if "rules" in x:
        if not isinstance(x["rules"], bool):
            return None
        out["rules"] = x["rules"]
    if "sq" in x:
        sq = x["sq"]
        if not isinstance(sq, list) or len(sq) > PIECE_SQ_MAX or \
                not all(isinstance(s, str) and _SQ_RE.match(s) for s in sq):
            return None
        out["sq"] = list(sq)
    if "sil" in x:
        sil = _num(x["sil"])
        if sil is None or not 0 <= sil <= PIECE_SIL_MAX:
            return None
        out["sil"] = int(round(sil))
    if "unc" in x:
        unc = x["unc"]
        if not isinstance(unc, list) or len(unc) > PIECE_UNC_MAX:
            return None
        vals = [_whole(u) for u in unc]
        if any(u is None or not f - 60 <= u <= to for u in vals):
            return None
        out["unc"] = vals
    return out


def clean_pieces(pieces, rules, t, start_t, on_nords):
    """car_use_action's pieces (CARS 3.1 + P2 8.2 bounds, K37): [] unless 1-6 pieces came; a piece failing any bound
    is dropped; then a piece whose on_nords(to) is False is dropped (None keeps it, as the ZC-01b gate does).
    on_nords is a callable taking the piece's `to` (the engine binds the Steam ID), or None for no check.
    start_t None (rent not started) keeps nothing. The caller raises "no car time to record" on []."""
    if not isinstance(pieces, list) or not 1 <= len(pieces) <= CAR_PIECES_MAX or start_t is None:
        return []
    out = []
    for x in pieces:
        q = clean_piece(x, rules, t, start_t)
        if q is None:
            continue
        if on_nords is not None and on_nords(q["to"]) is False:
            continue
        out.append(q)
    return out


class Pieces:
    """The car pre-pass (CARS 3.1, like _activity_intervals): every piece of the valid car_use entries, deduped by
    sig, per Steam ID sorted by "from". `entries` is the ledger, `t_of(e)` the entry clock, `ok(e)` _entry_ok."""

    def __init__(self, entries, t_of, ok):
        seen, rows, good = set(), {}, []
        for e in entries or []:
            if not isinstance(e, dict) or e.get("type") != "car_use":
                continue
            try:
                if not ok(e):
                    continue
                te = _num(t_of(e))
            except Exception:
                continue
            good.append((te if te is not None else 0, _int(e.get("seq")), str(e.get("sig", "")), e))
        good.sort(key=lambda g: g[:3])
        for _te, _seq, sig, e in good:
            if sig in seen:
                continue
            seen.add(sig)
            sid = e.get("sid")
            if not isinstance(sid, str) or not isinstance(e.get("pieces"), list):
                continue
            for x in e["pieces"][:CAR_PIECES_MAX]:
                q = clean_piece(x)
                if q is not None:
                    rows.setdefault(sid, []).append((q["from"], q["to"], q["car"], q["id"]))
        self._rows, self._froms, self._keys = {}, {}, {}
        self.n = 0
        for sid, lst in rows.items():
            lst.sort()
            self._rows[sid] = lst
            self._froms[sid] = [g[0] for g in lst]
            self.n += len(lst)

    def _key(self, name):
        k = self._keys.get(name)
        if k is None:
            k = self._keys[name] = car_key(name)
        return k

    def near(self, sid, t, grace):
        """The pieces (from, to, car, id) of sid overlapping [t - grace, t + grace]."""
        lst, fr = self._rows.get(sid), self._froms.get(sid)
        n = _num(t)
        if not lst or n is None:
            return []
        g = max(0, _int(grace))
        lo = bisect.bisect_left(fr, n - g - PIECE_SPAN_MAX)
        hi = bisect.bisect_right(fr, n + g)
        return [g2 for g2 in lst[lo:hi] if g2[1] >= n - g]

    def at(self, sid, t, grace, cmap, shop):
        """car_at (CARS 1.4): exactly one resolved dealer car among the pieces near t, else None (no piece, an
        unresolved name or two different cars). The answer is resolve()'s dict."""
        rows = self.near(sid, t, grace)
        if not rows or not isinstance(cmap, dict):
            return None
        cid, ids = None, set()
        for _f, _to, name, pid in rows:
            hit = cmap.get(self._key(name))
            if hit is None or (cid is not None and hit != cid):
                return None
            cid = hit
            ids.add(pid)
        row = _cars(shop).get(cid)
        if row is None:
            return None
        return {"id": cid, "name": str(row.get("name") or cid), "cls": _cls_of(row),
                "variant": _variant(row, next(iter(ids))) if len(ids) == 1 else None}

    def names(self):
        """{raw app name: {"n": pieces, "last": the latest piece end (epoch)}}, for the unknown-names list."""
        out = {}
        for lst in self._rows.values():
            for _f, to, name, _pid in lst:
                d = out.setdefault(name, {"n": 0, "last": 0})
                d["n"] += 1
                d["last"] = max(d["last"], to)
        return out


# ------------------------------------------------------------------------------------- state (CARS 1.1, 1.2, 1.6)
def _covers(q, day, t_pay, t_start):
    """Does the pass q (a person "rent" row of `day`) cover a pay at t_pay of a drive started at t_start?
    Valid from its own time until the local midnight ending its day; a drive started before that midnight is
    covered to its finish; a pass bought after a pay never covers it; a used pass (the car was bought that day) no
    longer covers: used = the buy's epoch (pays before the buy stay covered) or True (never)."""
    if not isinstance(q, dict):
        return False
    pt = _num(q.get("t"))
    if pt is None or t_pay < pt:
        return False
    used = q.get("used")
    if used is True or (_num(used) is not None and used > 0 and t_pay >= used):
        return False
    until = _num(q.get("until"))
    if until is None:
        until = day_end_epoch(day)
        if until is None:
            return False
    return t_pay < until or (_num(t_start) is not None and t_start < until)


def _pass_day(passes, cid, t_pay, t_start):
    """The day of the (latest) pass that covers cid at t_pay, else None."""
    if not isinstance(passes, dict):
        return None
    best = None
    for day, ps in passes.items():
        if isinstance(ps, dict) and cid in ps and _covers(ps[cid], day, t_pay, t_start):
            if best is None or day > best:
                best = day
    return best


def state(cars, impounded, starter, passes, car, t_pay, t_start, rules):
    """CARS 1.6: {"state", "registered", "car", "name", "cls", "variant"} for a pay at t_pay.
    cars = p["cars"], impounded = p["impounded"] (not owned), starter = p["starter"], passes = p["rent"],
    car = Pieces.at(...) (or None), t_start = the drive's start (or None), rules = rent_rules."""
    r = rent_rules(rules)
    n = _num(t_pay)
    if not r["enabled"] or r["start_t"] is None or n is None or n < r["start_t"]:
        return {"state": "off", "registered": False, "car": None, "name": "", "cls": None, "variant": None}
    if not isinstance(car, dict) or not isinstance(car.get("id"), str):
        return {"state": "unknown", "registered": False, "car": None, "name": "", "cls": None, "variant": None}
    cid = car["id"]
    if _owned(cars, impounded, cid):
        st = "starter" if cid == starter else "own"
    elif _pass_day(passes, cid, n, t_start) is not None:
        st = "rented"
    else:
        st = "borrowed"
    return {"state": st, "registered": st in REGISTERED, "car": cid, "name": str(car.get("name") or cid),
            "cls": car.get("cls"), "variant": car.get("variant")}


def registered_ids(cars, impounded, starter, passes, t, t_start=None):
    """The dealer ids registered at t (owned and not impounded, the starter, a covering pass): P2's note snapshot."""
    out = set()
    imp = impounded if isinstance(impounded, dict) else {}
    garage = cars if isinstance(cars, (dict, list, set, tuple)) else ()
    for cid in garage:
        if isinstance(cid, str) and cid not in imp:
            out.add(cid)
    if isinstance(starter, str) and starter in garage and starter not in imp:
        out.add(starter)
    n = _num(t)
    if n is not None and isinstance(passes, dict):
        for day, ps in passes.items():
            if isinstance(ps, dict):
                for cid, q in ps.items():
                    if isinstance(cid, str) and _covers(q, day, n, t_start):
                        out.add(cid)
    return out


def mark(stats, cs, t_pay, paid, start_t, t_start=None):
    """car_mark (CARS 3.1, 5): after a paid finish (money or XP > 0) on or after the rent start, in a resolved car:
    car_paid[id] + 1, rent_days gets the covering pass's day when rented, car_last = {car, name, cls, state, at}.
    `stats` is the person dict (it holds rent, car_paid, rent_days and car_last); `at` is the pay's epoch (int).
    t_start (optional, the same one car_state got): without it a drive that crossed midnight in a rented car is
    credited to the latest unused pass of that car bought before the pay (the one car_state found)."""
    n = _num(t_pay)
    if not paid or not isinstance(stats, dict) or not isinstance(cs, dict) or not isinstance(cs.get("car"), str):
        return None
    if _num(start_t) is None or n is None or n < start_t:
        return None
    if cs.get("state") not in ("own", "starter", "rented", "borrowed"):
        return None
    cid = cs["car"]
    cp = stats.get("car_paid")
    if not isinstance(cp, dict):
        cp = stats["car_paid"] = {}
    cp[cid] = _int(cp.get(cid)) + 1
    if cs["state"] == "rented":
        ts = _num(t_start)
        day = _pass_day(stats.get("rent"), cid, n, n if ts is None else ts)
        if day is None:                             # covered through the drive's start: the latest earlier pass
            day = _pass_day(stats.get("rent"), cid, n, 0)
        if day is not None:
            rd = stats.get("rent_days")
            if not isinstance(rd, set):
                rd = stats["rent_days"] = set(rd or ())
            rd.add(day)
    stats["car_last"] = {"car": cid, "name": cs.get("name") or cid, "cls": cs.get("cls"), "state": cs["state"],
                         "at": int(n)}
    return None


# ---------------------------------------------------------------------------- admin list and config (CARS 2.3, 2.4)
def _words(name):
    s = unicodedata.normalize("NFKD", name if isinstance(name, str) else "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()
    return [w for w in re.split(r"[^0-9a-z]+", s) if w]


def suggest(name, shop):
    """The dealer car sharing the most words with an unknown name, its first word (the make) included; at least 2
    shared words; a tie or no match -> None. A suggestion only: never applied automatically (CARS 1.5.3)."""
    ws = _words(name)
    if not ws:
        return None
    best, top, tie = None, 1, False
    for cid, row in sorted(_cars(shop).items()):
        dw = _words(row.get("name") or cid)
        if not dw or dw[0] != ws[0]:
            continue
        score = len(set(ws) & set(dw))
        if score > top:
            best, top, tie = cid, score, False
        elif score == top and best is not None:
            tie = True
    return None if tie else best


def unknown_rows(names, shop):
    """cars_unknown.json rows [{name, n, last, suggest}] (at most 200, most seen first). `names` maps each
    unresolved app name to {"n", "last"} (or a count); the caller has already left out the names that resolve."""
    rows = []
    for name, v in names.items() if isinstance(names, dict) else []:
        if not isinstance(name, str) or not name:
            continue
        if isinstance(v, dict):
            n, last = _int(v.get("n")), v.get("last")
        else:
            n, last = _int(v), None
        rows.append({"name": name[:PIECE_NAME_MAX], "n": max(0, n), "last": last, "suggest": suggest(name, shop)})
    rows.sort(key=lambda r: (-r["n"], r["name"]))
    return rows[:UNKNOWN_MAX]


def config_rows(old_c, new_c):
    """config_diff lines (CARS 2.3): "CAR NAMES REMOVED: n (pays in those cars lose the registered-car bonus)" when
    alias keys of shop.car_names disappear."""
    def names(c):
        s = c.get("shop") if isinstance(c, dict) else None
        cn = s.get("car_names") if isinstance(s, dict) else None
        return cn if isinstance(cn, dict) else {}
    gone = sorted(k for k in names(old_c) if k not in names(new_c))
    if not gone:
        return []
    return [f"CAR NAMES REMOVED: {len(gone)} (pays in those cars lose the registered-car bonus)"]
