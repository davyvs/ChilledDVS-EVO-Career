"""ChilledDVS EVO 6.2 police 2.0 (2026-12-20 (6.2)): the first camera flash of a session is a warning (D7 pick 5);
fake plates, plate checks and the impound (D5).

The rules of INTEGRATION_62 2.10 (W, F, P, I, S) as pure functions (2.6, F5, K46, K51-K54). The engine keeps the
state (in the person dict and the roleplay state) and writes the rows; this module decides.

- Pure, stdlib only, no file or network I/O, no wall clock: every function takes the time it decides for.
- settings(c) is None while police2.changes holds no row: the engine is then 6.1 byte for byte.
- Dated rows: {"from": "YYYY-MM-DD HH:MM:SS" (local), ...only the keys they change}; nested objects merge key by key.
- DEFAULTS never change after release: a change is a new dated row.
"""
import datetime
import json
import re
import unicodedata

DEFAULTS = {"warning": False, "plates": False,
            "warn": {"gap_h": 2, "per_day": 3},
            "plate": {"price": 2500, "fine_stars": 3, "release_pct": 20, "release_min": 500,
                      "checks_per_day": 10, "same_target_per_day": 1, "checked_per_day": 3}}
BOUNDS = {"warn": {"gap_h": (1, 24), "per_day": (0, 10)},
          "plate": {"price": (0, 100000), "fine_stars": (1, 3), "release_pct": (0, 100), "release_min": (0, 100000),
                    "checks_per_day": (0, 50), "same_target_per_day": (0, 50), "checked_per_day": (0, 50)}}
WARN_KEEP = 20                         # warn["sess"] and warn["last"] keep the last 20 (2.10 F5 state)
WARN_DAYS_KEEP = 14                    # warn["days"] keeps the 14 newest local days (the cap is per day)
SPANS_KEEP = 20                        # p["fake_spans"] keeps the last 20 rows
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_CAR_ID = re.compile(r"^[A-Za-z0-9_]{1,60}$")


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return default


def _epoch_of(ts):
    """Local "YYYY-MM-DD HH:MM:SS" -> epoch (the engine's _epoch rule), else None."""
    if not isinstance(ts, str) or not _TS_RE.match(ts):
        return None
    try:
        return datetime.datetime(int(ts[0:4]), int(ts[5:7]), int(ts[8:10]), int(ts[11:13]), int(ts[14:16]),
                                 int(ts[17:19])).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def money(n):
    return "€" + f"{max(0, int(n)):,}"


def car_key(name):
    """A copy of evo_cars.car_key (test_police62 pins the two equal): this module loads by path, never imports."""
    s = unicodedata.normalize("NFKD", name if isinstance(name, str) else str(name or ""))
    return "".join(ch for ch in "".join(ch for ch in s if not unicodedata.combining(ch)).casefold() if ch.isalnum())


def _merge(base, row):
    """A dated row onto the rules: booleans replace when bool; nested numbers replace key by key."""
    out = {"warning": base["warning"], "plates": base["plates"], "warn": dict(base["warn"]),
           "plate": dict(base["plate"])}
    for k in ("warning", "plates"):
        if isinstance(row.get(k), bool):
            out[k] = row[k]
    for blk in ("warn", "plate"):
        sub = row.get(blk)
        if isinstance(sub, dict):
            for k, v in sub.items():
                if k in out[blk] and _num(v) is not None and v == int(v):
                    out[blk][k] = int(v)
    return out


def _bounded(r):
    for blk, keys in BOUNDS.items():
        for k, (lo, hi) in keys.items():
            r[blk][k] = max(lo, min(hi, _int(r[blk][k], DEFAULTS[blk][k])))
    return r


# ---------------------------------------------------------------------------------------------- rules (2.3, 2.10 S)
def settings(c):
    """The police2 settings for one compute, or None while police2.changes holds no valid row (off = 6.1).
    Rows with a bad "from" are skipped. Build it once per compute (2.8 rule 10): it holds the merged rules after
    each row, so at() is a short walk over the (few) rows."""
    blk = c.get("police2") if isinstance(c, dict) else None
    rows = blk.get("changes") if isinstance(blk, dict) else None
    good = []
    for i, row in enumerate(rows if isinstance(rows, list) else []):
        if isinstance(row, dict):
            f = _epoch_of(row.get("from"))
            if f is not None:
                good.append((f, i, row))
    if not good:
        return None
    good.sort(key=lambda g: (g[0], g[1]))
    steps, cur = [], _bounded(_merge(DEFAULTS, {}))
    for f, _i, row in good:
        cur = _bounded(_merge(cur, row))
        steps.append((f, row.get("from"), cur))
    return {"froms": [g[0] for g in steps], "steps": steps, "base": _bounded(_merge(DEFAULTS, {}))}


def _copy(r):
    return {"warning": r["warning"], "plates": r["plates"], "warn": dict(r["warn"]), "plate": dict(r["plate"])}


def at(s, t):
    """DEFAULTS <- every row with from <= t, in from order, bounded. A fresh dict each call."""
    if not isinstance(s, dict) or not s.get("steps"):
        return _copy(_bounded(_merge(DEFAULTS, {})))
    n = _num(t)
    cur = s["base"]
    if n is not None:
        for f, _ts, r in s["steps"]:
            if f > n:
                break
            cur = r
    return _copy(cur)


def stamps(s, t_hit, join_t, live_car_id):
    """The rp_fine stamps (2.10 W.5, F.2): {} when no row is on at t_hit. With warning on: wc True and join_t (int
    or None); with plates on: plate_car (the dealer id of the driver's live car name, or "")."""
    if s is None:
        return {}
    r = at(s, t_hit)
    out = {}
    if r["warning"]:
        j = _num(join_t)
        out["wc"] = True
        out["join_t"] = int(j) if j is not None and j > 0 else None
    if r["plates"]:
        out["plate_car"] = live_car_id if isinstance(live_car_id, str) and _CAR_ID.match(live_car_id) else ""
    return out


# ------------------------------------------------------------------------------------------------- W: the warning
def warn_take(w, join_t, t_hit, day, r):
    """Rule W in the fold (K46: after the event void, before the plate void and the money), for a flash stamped wc.
    w = the driver's warn state {"days": {day: n}, "sess": [warned session starts], "last": [folded hit times]},
    updated in place (this flash's hit time is always recorded). True = this flash is the session's warning:
    - with join_t: no warning yet in this session (a warned start s with join_t <= s <= t_hit), and the day cap;
    - without join_t: no earlier-folded flash within gap_h on either side, and the day cap (at most per_day warnings
      per local day of the hit). A flash folded later never takes the warning from one folded earlier."""
    if not isinstance(w, dict):
        return False
    days = w.get("days") if isinstance(w.get("days"), dict) else {}
    sess = w.get("sess") if isinstance(w.get("sess"), list) else []
    last = w.get("last") if isinstance(w.get("last"), list) else []
    w["days"], w["sess"], w["last"] = days, sess, last
    th = _num(t_hit)
    if th is None:
        return False
    rr = r if isinstance(r, dict) and isinstance(r.get("warn"), dict) else at(None, 0)
    gap = max(1, min(24, _int(rr["warn"].get("gap_h"), 2))) * 3600
    per_day = max(0, min(10, _int(rr["warn"].get("per_day"), 3)))
    j = _num(join_t)
    j = int(j) if j is not None and j > 0 else None
    if j is not None:
        free = not any(_num(x) is not None and j <= x <= th for x in sess)
    else:
        free = not any(_num(x) is not None and abs(x - th) <= gap for x in last)
    took = bool(free and isinstance(day, str) and days.get(day, 0) < per_day)
    last.append(th if th != int(th) else int(th))
    del last[:-WARN_KEEP]
    if took:
        days[day] = days.get(day, 0) + 1
        for k in sorted(days)[:-WARN_DAYS_KEEP]:
            del days[k]
        sess.append(j if j is not None else int(th))
        del sess[:-WARN_KEEP]
    return took


# ------------------------------------------------------------------------------------------------ F: fake plates
def _spans(p):
    sp = p.get("fake_spans") if isinstance(p, dict) else None
    return sp if isinstance(sp, list) else []


def plate_void(p, plate_car, t_hit):
    """F.2: a fake_spans row [car, t_on, t_off] with car == plate_car and t_on <= t_hit < t_off (open: t_off None).
    2026-12-20 (6.2) review: an open row voids only while that car is in p["cars"] and not impounded. A plate left
    on a car that was sold must not make every later flash in it free (decide_plate can never catch it there)."""
    th = _num(t_hit)
    if not plate_car or not isinstance(plate_car, str) or th is None:
        return False
    cars = p.get("cars") if isinstance(p, dict) else None
    imp = p.get("impounded") if isinstance(p, dict) and isinstance(p.get("impounded"), dict) else {}
    held = isinstance(cars, dict) and plate_car in cars and plate_car not in imp
    for row in _spans(p):
        if isinstance(row, (list, tuple)) and len(row) == 3 and row[0] == plate_car:
            on, off = _num(row[1]), _num(row[2])
            if on is not None and on <= th and ((row[2] is None and held) or (off is not None and th < off)):
                return True
    return False


def fake_at(p, t):
    """P2's ctx.fake_plate (K33): is a fake plate fitted at t, on any car?"""
    n = _num(t)
    if n is None:
        return False
    for row in _spans(p):
        if isinstance(row, (list, tuple)) and len(row) == 3:
            on, off = _num(row[1]), _num(row[2])
            if on is not None and on <= n and (row[2] is None or (off is not None and n < off)):
                return True
    return False


def _name(shop, cid):
    cars = shop.get("cars") if isinstance(shop, dict) else None
    if isinstance(cars, dict):
        row = cars.get(cid)
    else:
        row = next((x for x in cars or [] if isinstance(x, dict) and x.get("id") == cid), None)
    return (str(row.get("name") or cid), row) if isinstance(row, dict) else (cid, None)


def _list_price(shop, row):
    if not isinstance(row, dict):
        return 0
    cls = (shop.get("classes") or {}) if isinstance(shop, dict) else {}
    if isinstance(cls, list):
        cls = {x.get("id"): x for x in cls if isinstance(x, dict)}
    c = cls.get(row.get("class")) if isinstance(cls, dict) else None
    return max(0, _int(row.get("price"), _int((c or {}).get("price"))))


def check_fit(p, shop, r, car, on, t):
    """The fake_plate entry fields {car, name, on, price}; ValueError(player message) when refused (2.10 F.1, F.3).
    r = at(s, t) (None while police2 is off). Fitting: plates open, one plate at a time, a car you own that is not
    in the impound, money for the price (no debt). Removing is free; the plate is destroyed, no refund."""
    cid = car if isinstance(car, str) else ""
    name, row = _name(shop, cid)
    if on is True:
        if not isinstance(r, dict) or not r.get("plates"):
            raise ValueError("fake plates are not open yet")
        fake = p.get("fake") if isinstance(p.get("fake"), dict) else None
        if fake is not None:
            raise ValueError(f"you already have a fake plate on the {fake.get('name') or fake.get('car')}")
        imp = p.get("impounded") if isinstance(p.get("impounded"), dict) else {}
        if cid in imp:
            fee = _int((imp[cid] or {}).get("fee")) if isinstance(imp[cid], dict) else 0
            raise ValueError(f"the {name} is in the impound: release it for {money(fee)}")
        cars = p.get("cars")
        if row is None or not isinstance(cars, dict) or cid not in cars:
            raise ValueError("fit it to a car you own")
        price = _int(r["plate"].get("price"), DEFAULTS["plate"]["price"])
        if _int(p.get("money")) < price:
            raise ValueError(f"not enough money: a fake plate costs {money(price)}")
        return {"car": cid, "name": name, "on": True, "price": price}
    if on is False:
        fake = p.get("fake") if isinstance(p.get("fake"), dict) else None
        if fake is None or fake.get("car") != cid:
            raise ValueError(f"there is no fake plate on the {name}")
        return {"car": cid, "name": fake.get("name") or name, "on": False, "price": 0}
    raise ValueError("fit or remove the plate")


# ----------------------------------------------------------------------------------------------- I: the impound
def release_fee(list_price, r):
    """max(release_min, list_price * release_pct // 100), decided at the catch and stored (K52)."""
    pl = r.get("plate") if isinstance(r, dict) and isinstance(r.get("plate"), dict) else DEFAULTS["plate"]
    pct = max(0, min(100, _int(pl.get("release_pct"), DEFAULTS["plate"]["release_pct"])))
    low = max(0, min(100000, _int(pl.get("release_min"), DEFAULTS["plate"]["release_min"])))
    return max(low, max(0, _int(list_price)) * pct // 100)


def check_release(p, r, car):
    """The impound_release entry fields {car, name, fee}, with the fee stored at the catch (K52); ValueError when
    refused. Releases stay open after plates close (2.10 S); paid from the wallet, refused when short (no debt)."""
    cid = car if isinstance(car, str) else ""
    imp = p.get("impounded") if isinstance(p.get("impounded"), dict) else {}
    row = imp.get(cid)
    if not isinstance(row, dict):
        raise ValueError("that car is not in the impound")
    fee = max(0, _int(row.get("fee")))
    name = str(row.get("name") or cid)
    if _int(p.get("money")) < fee:
        raise ValueError(f"not enough money: the release fee is {money(fee)}")
    return {"car": cid, "name": name, "fee": fee}


# ------------------------------------------------------------------------------------------- P: the plate check
def decide_plate(q, cmap, shop, live_name, t, r, counts, bust_amounts, target_money):
    """The rp_plate decision (2.10 P, K53): {"caught", "car", "name", "fine", "points", "officer_pay", "fee"}.
    q = the target's person dict (None: no career); q["rules"] False = realism rules off (the caller copies it from
    the target's last position post). cmap = evo_cars.car_map, live_name = the target's live car name (<= 30 s old,
    K54). counts = {"officer_day", "pair_day", "target_day"} (checks so far today) and optionally "near" (False when
    the site saw the two cars apart). bust_amounts(stars) -> {"fine", "points", "officer_pay"} (evo_rp). Caught:
    the target's fake plate is fitted to the car whose live name resolves to it. officer_pay is the full share, as
    rp_bust stores it: the fold pays rp_bust_share of what the target could pay (target_money only informs the
    answer the caller writes). Refusals raise ValueError with the 4.6 texts."""
    if not isinstance(r, dict) or not r.get("plates"):
        raise ValueError("fake plates are not open yet")
    if not isinstance(q, dict) or q.get("rules") is False:
        raise ValueError("this driver is not in roleplay")
    cn = counts if isinstance(counts, dict) else {}
    pl = r["plate"]
    if cn.get("near") is False:
        raise ValueError("stop next to the driver first")
    if _int(cn.get("officer_day")) >= _int(pl.get("checks_per_day")):
        raise ValueError(f"you checked {_int(pl.get('checks_per_day'))} plates today")
    if _int(cn.get("pair_day")) >= _int(pl.get("same_target_per_day")):
        raise ValueError("you checked this driver's plate today already")
    if _int(cn.get("target_day")) >= _int(pl.get("checked_per_day")):
        raise ValueError(f"this driver's plate was checked {_int(pl.get('checked_per_day'))} times today already")
    name = live_name.strip()[:48] if isinstance(live_name, str) else ""
    cid = cmap.get(car_key(name)) if name and isinstance(cmap, dict) else None
    _dn, row = _name(shop, cid) if cid else ("", None)
    if row is None:
        cid = None
    fake = q.get("fake") if isinstance(q.get("fake"), dict) else None
    cars = q.get("cars") if isinstance(q.get("cars"), dict) else {}
    imp = q.get("impounded") if isinstance(q.get("impounded"), dict) else {}
    caught = bool(cid and fake is not None and fake.get("car") == cid and cid in cars and cid not in imp)
    if not caught:
        return {"caught": False, "car": cid or "", "name": name, "fine": 0, "points": 0, "officer_pay": 0, "fee": 0}
    am = bust_amounts(_int(pl.get("fine_stars"), 3)) if callable(bust_amounts) else None
    am = am if isinstance(am, dict) else {}
    return {"caught": True, "car": cid, "name": name, "fine": max(0, _int(am.get("fine"))),
            "points": max(0, _int(am.get("points"))), "officer_pay": max(0, _int(am.get("officer_pay"))),
            "fee": release_fee(_list_price(shop, row), r)}


# ------------------------------------------------------------------------------------------ S: switches and docs
def closing(s, t_old, t_new):
    """The from times (epochs) in (t_old, t_new] where plates goes from on to off: the engine refunds each fitted
    plate's stored price at that moment (police2_closing, src="refund", a private row)."""
    if not isinstance(s, dict) or not s.get("steps"):
        return []
    lo, hi = _num(t_old), _num(t_new)
    if hi is None:
        return []
    out, prev = [], s["base"]["plates"]
    for f, _ts, r in s["steps"]:
        if prev and not r["plates"] and (lo is None or f > lo) and f <= hi:
            out.append(f)
        prev = r["plates"]
    return out


def rules_doc(s, t, bust_amounts=None):
    """The shop doc police2 block {warning, plates, price, release_pct, release_min, fine, points} (no min_app,
    K54); None while police2 is off. fine and points come from bust_amounts(fine_stars) when given, else None."""
    if not isinstance(s, dict) or not s.get("steps"):
        return None
    r = at(s, t)
    am = bust_amounts(r["plate"]["fine_stars"]) if callable(bust_amounts) else None
    am = am if isinstance(am, dict) else {}
    return {"warning": r["warning"], "plates": r["plates"], "price": r["plate"]["price"],
            "release_pct": r["plate"]["release_pct"], "release_min": r["plate"]["release_min"],
            "fine": _int(am["fine"]) if "fine" in am else None,
            "points": _int(am["points"]) if "points" in am else None}


def config_rows(old_c, new_c):
    """config_diff lines: "POLICE2 ROW EDITED: <from>" / "POLICE2 ROW REMOVED: <from>" (a row is never edited or
    removed once written, 2.3); rows are compared by position."""
    def rows(c):
        b = c.get("police2") if isinstance(c, dict) else None
        r = b.get("changes") if isinstance(b, dict) else None
        return r if isinstance(r, list) else []
    old, new = rows(old_c), rows(new_c)
    out = []
    for i, row in enumerate(old):
        label = row.get("from") if isinstance(row, dict) else f"row {i + 1}"
        if i >= len(new):
            out.append(f"POLICE2 ROW REMOVED: {label}")
        elif json.dumps(row, sort_keys=True, ensure_ascii=False) != json.dumps(new[i], sort_keys=True,
                                                                               ensure_ascii=False):
            out.append(f"POLICE2 ROW EDITED: {label}")
    return out
