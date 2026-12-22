"""ChilledDVS EVO property: houses, businesses and crew headquarters on the real map (2026-12-22). Pure, stdlib only.

What a driver gets:
  * a house (one each): a plot on a real village street. Its garage does quick repairs and services at the garage price
    (evo_condition's "urgent" and "service"; a full repair still needs a garage).
  * a business (a fuel station, a garage): a small share of what OTHER drivers really paid there, with a limit per day.
  * a crew headquarters (one per crew, bought by the Founder): a small bonus on every paid job of the crew's members.
Every place has one owner. It can only be sold back to the bank, for less than it cost; never to another driver. Every
Monday 00:00 the owner pays the upkeep. No money for it: the place closes until it is paid; after `unpaid_max` Mondays
the bank takes it back. An owner who stays away too long loses it too (for the same sell-back price).

Who does what: the career (evo_career.py) builds a Book over the ledger and pays through its own pay(); check() decides
prices and refusals; everything a purchase needs later is stored in its entry, so the fold never reads the place list.
The list itself is eifel_property.json (made by evo_property_data.py from the map). The website serves it with who owns
what (site_doc) to /evo/property and the live map.

Money: income and crew bonus are added up during the day and paid as one line just after midnight. A share is always a
part of what somebody else paid, so two friends together only lose money.

Config "property" (off by default): {"enabled": true, "start": "YYYY-MM-DD HH:MM:SS", ...DEFAULTS..., "changes":
[{"from": ts, <the same keys>}]}. A dated row changes the rules from then on; {"from": ts, "open": false} stops sales,
upkeep, income and bonus, and everybody keeps what they own. Do not edit past rows: the ledger is folded again with them.
"""
import datetime
import json
import math
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = "eifel_property.json"
KINDS = ("prop_buy", "prop_sell", "prop_show")
TYPES = ("house", "fuel", "garage", "hq")
NOUN = {"house": "house", "fuel": "fuel station", "garage": "garage", "hq": "crew headquarters"}
ROUTE = "Property"
DEFAULTS = {
    "enabled": False, "start": "", "open": True,
    "house_price": [60000, 120000, 250000], "house_upkeep": [300, 600, 1200],      # by how close to the Ring
    "fuel_price": 150000, "fuel_upkeep": 350, "garage_price": 120000, "garage_upkeep": 300,
    "biz_max": 2, "biz_per_kind": 1, "biz_min_xp": 300, "share_pct": 10, "share_day_max": 1500,
    "hq_price": 250000, "hq_upkeep": 1500, "hq_bonus_pct": 4, "hq_day_max": 300, "hq_min_members": 3,
    "sell_pct": 60, "unpaid_max": 3, "away_biz_days": 30, "away_days": 90,
    "changes": [],
}
BOUNDS = {"fuel_price": (0, 10 ** 8), "fuel_upkeep": (0, 10 ** 6), "garage_price": (0, 10 ** 8), "garage_upkeep": (0, 10 ** 6),
          "biz_max": (0, 10), "biz_per_kind": (0, 10), "biz_min_xp": (0, 10 ** 7), "share_pct": (0, 25),
          "share_day_max": (0, 10000), "hq_price": (0, 10 ** 8), "hq_upkeep": (0, 10 ** 6), "hq_bonus_pct": (0, 10),
          "hq_day_max": (0, 2000), "hq_min_members": (1, 50), "sell_pct": (0, 90), "unpaid_max": (1, 20),
          "away_biz_days": (7, 1000), "away_days": (7, 1000)}
GARAGE_M = 80                       # this close to a place counts as being there (as evo_condition.garage_m)
KEEP_DAYS = 7                       # days of income kept per place
DROVE = ("run", "activity", "drag", "car_use", "rp_job", "rp_fuel", "rp_cells", "drift")      # entries that mean: was here


# ------------------------------------------------------------------------------------------------ small parts
def _num(v, default=None):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else default


def _int(v, default=0):
    n = _num(v)
    return default if n is None else int(n)


def _epoch(s):
    """"YYYY-MM-DD[ HH:MM:SS]" local time -> epoch, None when it is not one."""
    if not isinstance(s, str) or not s.strip():
        return None
    s = s.strip()
    try:
        return time.mktime(time.strptime(s if len(s) > 10 else s + " 00:00:00", "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return None


def _ts(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def _midnight(t):
    """The first local midnight after t."""
    d = datetime.date.fromtimestamp(t) + datetime.timedelta(days=1)
    return time.mktime(d.timetuple())


def _pct(n, pct):
    return int(n * pct // 100)


# ------------------------------------------------------------------------------------------------ the rules
def _clean(row, base):
    out = dict(base)
    for k, (lo, hi) in BOUNDS.items():
        v = _num(row.get(k))
        if v is not None:
            out[k] = min(hi, max(lo, v if k.endswith("_pct") else int(v)))
    for k, hi in (("house_price", 10 ** 8), ("house_upkeep", 10 ** 6)):
        v = row.get(k)
        if isinstance(v, list) and len(v) == 3 and all(_num(x) is not None for x in v):
            out[k] = [min(hi, max(0, int(x))) for x in v]
    if isinstance(row.get("open"), bool):
        out["open"] = row["open"]
    return out


def _changes(b):
    """The dated rows of a config block; a wrong value there means none (never a paused career)."""
    v = b.get("changes")
    return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []


def rows(c):
    """The rules by time [(from epoch, rules)], [] while the feature is off."""
    b = c.get("property") if isinstance(c, dict) else None
    if not isinstance(b, dict) or b.get("enabled") is not True:
        return []
    t0 = _epoch(b.get("start"))
    if t0 is None:
        return []
    cur = _clean(b, {k: v for k, v in DEFAULTS.items() if k not in ("enabled", "start", "changes")})
    out = [(t0, cur)]
    ch = [(t, r) for t, r in ((_epoch(r.get("from")), r) for r in _changes(b)) if t is not None]
    for t, r in sorted(ch, key=lambda x: x[0]):
        cur = _clean(r, cur)
        out.append((max(t, t0), cur))
    return out


def at(rr, t):
    """The rules at t, None before the start."""
    got = None
    for t0, r in rr:
        if t0 <= t:
            got = r
    return got


def price_of(r, k, tier=0):
    return r["house_price"][min(2, max(0, _int(tier)))] if k == "house" else r[k + "_price"]


def upkeep_of(r, k, tier=0):
    return r["house_upkeep"][min(2, max(0, _int(tier)))] if k == "house" else r[k + "_upkeep"]


def condition_on(c, t):
    """Car damage (evo_condition) runs: only then does anybody pay a garage."""
    b = c.get("condition") if isinstance(c, dict) else None
    if not isinstance(b, dict) or b.get("enabled") is not True:
        return False
    t0, on = _epoch(b.get("start")), True
    if t0 is None or t0 > t:
        return False
    for f, r in sorted(((_epoch(x.get("from")), x) for x in _changes(b)
                        if _epoch(x.get("from")) is not None), key=lambda x: x[0]):
        if f <= t and isinstance(r.get("on"), bool):
            on = r["on"]
    return on


# ------------------------------------------------------------------------------------------------ the place list
_PLACES = {"key": None, "d": {}}


def places(path=None):
    """{id: row} of eifel_property.json (read again when it changes); {} when it is missing."""
    path = path or os.path.join(HERE, DATA)
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
        if _PLACES["key"] != key:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            _PLACES.update(key=key, d={p["id"]: p for p in doc["places"] if p.get("k") in TYPES})
        return _PLACES["d"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def title(o):
    return f'{o["n"]}, {o["v"]}'


def entry_ok(e):
    """The shape of a ledger entry (evo_career._entry_ok)."""
    t = e.get("type")
    if not isinstance(e.get("prop"), str):
        return False
    if t == "prop_show":
        return isinstance(e.get("on"), bool)
    if t == "prop_sell":
        return True
    q = e.get("place")
    return (type(e.get("price")) is int and e["price"] >= 0 and isinstance(q, dict) and q.get("k") in TYPES
            and isinstance(q.get("n"), str) and isinstance(q.get("v"), str) and _num(q.get("x")) is not None
            and _num(q.get("z")) is not None and isinstance(q.get("ids", []), list)
            and (q["k"] != "hq" or isinstance(e.get("crew"), str)))


# ------------------------------------------------------------------------------------------------ the fold
class Book:
    """Who owns what. s = plain data only (a checkpoint can store it); x = the career's own live objects and functions:
    people, crews ({id: crew}), pay(p, ts, what, money, src), money(n) -> text."""

    def __init__(self, c, people, crews, pay, money):
        self.x = {"rows": rows(c), "people": people, "crews": crews, "pay": pay, "money": money}
        t0 = self.x["rows"][0][0]
        self.s = {"own": {}, "drove": {}, "till": {}, "bonus": {}, "got": {}, "ids": {}, "next": _midnight(t0 - 1), "t0": t0,
                  "gone": {}}

    # own: place id -> {"sid", "crew", "k", "t", "n", "v", "x", "z", "ids", "paid", "at", "t0", "show", "owed", "miss",
    #                   "earned", "days": {day: cents}}
    # till: sid -> cents earned today at own businesses; bonus: sid -> cents of the crew bonus today
    # got: sid -> [income ever, bonus ever]; ids: map id -> place id; gone: sid -> the last place lost {n, at, why}
    def rules(self, t):
        return at(self.x["rows"], t)

    def owner(self, o):
        """Who runs a place now: the driver, or for a headquarters the crew's Founder (None: no such crew any more)."""
        if o["k"] != "hq":
            return o["sid"]
        cr = self.x["crews"].get(o["crew"])
        return None if not cr or cr.get("closed") else cr["owner"]

    def payer(self, o):
        """The name of the driver who paid for a place."""
        return str((self.x["people"].get(o["sid"]) or {}).get("driver") or "the driver who bought it")

    def of(self, sid, kinds=TYPES):
        return [i for i, o in self.s["own"].items() if o["k"] in kinds and o["k"] != "hq" and o["sid"] == sid]

    def hq(self, crew):
        return next((i for i, o in self.s["own"].items() if o["k"] == "hq" and o["crew"] == crew), None) if crew else None

    def hq_works(self, crew, r):
        """The crew's headquarters gives its bonus now -> its place id, else None."""
        i = self.hq(crew)
        if i is None or self.s["own"][i]["owed"]:
            return None
        cr = self.x["crews"].get(crew)
        return i if cr and not cr.get("closed") and len(cr["members"]) >= r["hq_min_members"] else None

    # -- the career's calls
    def fold(self, e, t):
        r, i, own = self.rules(t), e["prop"], self.s["own"]
        p = self.x["people"].get(e["sid"])
        if r is None or p is None:
            return
        if e["type"] == "prop_buy":
            q = e["place"]
            if i in own:
                return
            own[i] = {"sid": e["sid"], "crew": e["crew"] if q["k"] == "hq" else "", "k": q["k"], "t": _int(q.get("t")), "n": q["n"][:60],
                      "v": q["v"][:40], "x": q["x"], "z": q["z"], "ids": [str(x) for x in q.get("ids") or []][:5],
                      "paid": e["price"], "at": e["ts"], "t0": t, "show": e.get("show") is True, "owed": 0, "miss": 0,
                      "earned": 0, "days": {}}
            for x in own[i]["ids"]:
                self.s["ids"][x] = i
            self.x["pay"](p, e["ts"], f'bought the {NOUN[q["k"]]}: {title(own[i])}', -e["price"], None)
        elif i in own and self.owner(own[i]) == e["sid"]:
            if e["type"] == "prop_sell":
                self.close(i, e["ts"], r, "sold the {0}: {1}")
            else:
                own[i]["show"] = e["on"]

    def close(self, i, ts, r, what):
        """The bank takes a place back: the sell-back price less what is owed goes to whoever bought it."""
        o = self.s["own"].pop(i)
        for x in o["ids"]:
            self.s["ids"].pop(x, None)
        back, p = max(0, _pct(o["paid"], r["sell_pct"]) - o["owed"]), self.x["people"].get(o["sid"])
        if p is not None:
            self.x["pay"](p, ts, what.format(NOUN[o["k"]], title(o)), back, "refund")

    def see(self, e, t):
        """Every entry, after the career folded it: shares, the crew bonus, who still drives."""
        s, typ = self.s, e.get("type")
        if t < s["t0"]:
            return
        if typ in DROVE:
            s["drove"][e["sid"]] = max(t, s["drove"].get(e["sid"], 0))
        elif typ == "race":
            for q in e["players"]:
                if q.get("sid"):
                    s["drove"][q["sid"]] = max(t, s["drove"].get(q["sid"], 0))
        if not s["own"]:
            return
        if typ == "rp_fuel" and e.get("at_station") is True:
            p = self.x["people"].get(e["sid"]) or {}
            log = (p.get("rp") or {}).get("fuel_log") or []
            if log:                                       # what the wallet really paid: a fuel debt pays nobody
                self.share(s["ids"].get(str(e.get("station_id") or "")), e["sid"], log[-1]["cost"] - log[-1]["debt"], t)
        elif typ == "car_repair" and e.get("garage") is True:
            self.share(e.get("at_prop"), e["sid"], _int(e.get("price")), t)
        elif typ == "rp_job":
            p = self.x["people"].get(e["sid"]) or {}
            row = ((p.get("rp") or {}).get("jobs") or {}).get(e["job_id"]) or {}
            r = self.rules(t)
            if r["open"] and row.get("at") == e["ts"] and _int(row.get("pay")) > 0 and self.hq_works(p.get("crew"), r):
                top = r["hq_day_max"] * 100
                s["bonus"][e["sid"]] = min(top, s["bonus"].get(e["sid"], 0) + int(row["pay"] * r["hq_bonus_pct"]))

    def share(self, i, payer, paid, t):
        """`paid` euros another driver left at place i: the owner's share, in cents, up to the day's limit."""
        o, r = self.s["own"].get(i), self.rules(t)
        if o is None or o["k"] not in ("fuel", "garage") or o["owed"] or o["sid"] == payer or paid <= 0 or not r["open"]:
            return
        day = _ts(t)[:10]
        have = o["days"].get(day, 0)
        add = min(int(paid * r["share_pct"]), r["share_day_max"] * 100 - have)
        if add > 0:
            o["days"][day] = have + add
            o["earned"] += add
            self.s["till"][o["sid"]] = self.s["till"].get(o["sid"], 0) + add
            for d in sorted(o["days"])[:-KEEP_DAYS]:
                del o["days"][d]

    def advance(self, t):
        """Every local midnight up to t: yesterday's money, the Monday bill, who stayed away too long."""
        while self.s["next"] <= t:
            m = self.s["next"]
            self.s["next"] = _midnight(m)
            r = self.rules(m)
            if r is not None:
                self._night(m, r)

    def _night(self, m, r):
        s, ts, people, pay = self.s, _ts(m), self.x["people"], self.x["pay"]
        for key, n, what in (("till", 0, "yesterday at your business"), ("bonus", 1, "crew headquarters: yesterday's job bonus")):
            for sid in sorted(s[key]):
                got = s[key][sid] // 100
                if got > 0 and sid in people:
                    s["got"].setdefault(sid, [0, 0])[n] += got
                    pay(people[sid], ts, what, got, None)
            s[key] = {}
        if not r["open"]:                     # closed for everybody: nobody pays, nobody loses a place
            for o in s["own"].values():
                o["t0"] = m
            return
        monday = time.localtime(m).tm_wday == 0
        for i in sorted(s["own"]):
            o = s["own"][i]
            sid, k = self.owner(o), NOUN[o["k"]]
            if sid is None or sid not in people:
                self.close(i, ts, r, "the crew is gone, the {0} went back to the bank: {1}")
                continue
            who = [sid] if o["k"] != "hq" else list(self.x["crews"][o["crew"]]["members"])
            away = r["away_biz_days"] if o["k"] in ("fuel", "garage") else r["away_days"]
            if m - max([o["t0"]] + [s["drove"].get(x, 0) for x in who]) > away * 86400:
                s["gone"][sid] = {"n": title(o), "at": ts, "why": "away"}
                self.close(i, ts, r, f"{away} days away: the bank took the {{0}} back: {{1}}")
                continue
            if not monday or m - o["t0"] < 86400:         # a place bought on Sunday pays the week after
                continue
            due, p = o["owed"] + upkeep_of(r, o["k"], o["t"]), people[sid]
            if due <= 0 or p["money"] >= due:
                o["owed"] = o["miss"] = 0
                if due > 0:
                    pay(p, ts, f"weekly upkeep of the {k}: {title(o)}", -due, None)
                continue
            o["owed"], o["miss"] = due, o["miss"] + 1
            if o["miss"] >= r["unpaid_max"]:
                s["gone"][sid] = {"n": title(o), "at": ts, "why": "unpaid"}
                self.close(i, ts, r, "upkeep not paid: the bank took the {0} back: {1}")

    # -- what the pages show
    def next_bill(self, t):
        m = _midnight(t)
        while time.localtime(m).tm_wday != 0:
            m = _midnight(m)
        return m

    def private(self, sid, c, now):
        """me.property: the own places, the crew's headquarters and why something can not be bought (None before the start)."""
        r = self.rules(now)
        p = self.x["people"].get(sid)
        if r is None or p is None:
            return None
        crew = p.get("crew") or ""
        mine = self.of(sid)
        hq = self.hq(crew)
        run = hq is not None and self.owner(self.s["own"][hq]) == sid
        out = {"open": r["open"], "mine": [self._row(i, r, now) for i in mine], "hq": None, "can": {}, "bill": 0,
               "bill_t": int(self.next_bill(now)), "today": (self.s["till"].get(sid, 0) + self.s["bonus"].get(sid, 0)) // 100,
               "got": list(self.s["got"].get(sid, [0, 0]))}
        if hq is not None:
            out["hq"] = dict(self._row(hq, r, now), run=run, works=self.hq_works(crew, r) is not None)
            if self.s["own"][hq]["sid"] != sid:           # an earlier Founder paid for it: the money goes back to him
                out["hq"]["payer"] = self.payer(self.s["own"][hq])
        own = [self.s["own"][i] for i in mine + ([hq] if run else [])]
        out["bill"] = sum(upkeep_of(r, o["k"], o["t"]) + o["owed"] for o in own)
        for k in TYPES:
            out["can"][k] = refuse(self, c, sid, p, k, r, now) or ""
        g = self.s["gone"].get(sid)
        if g and now - (_epoch(g["at"]) or 0) < 14 * 86400:
            out["gone"] = dict(g)
        return out

    def _row(self, i, r, now):
        o = self.s["own"][i]
        away = r["away_biz_days"] if o["k"] in ("fuel", "garage") else r["away_days"]
        out = {"id": i, "k": o["k"], "n": o["n"], "v": o["v"], "x": o["x"], "z": o["z"], "paid": o["paid"], "at": o["at"],
               "sell": max(0, _pct(o["paid"], r["sell_pct"]) - o["owed"]), "upkeep": upkeep_of(r, o["k"], o["t"]),
               "owed": o["owed"], "left": max(0, r["unpaid_max"] - o["miss"]) if o["owed"] else 0, "show": o["show"], "away": away}
        if o["k"] in ("fuel", "garage"):
            out["week"], out["earned"] = sum(o["days"].values()) // 100, o["earned"] // 100
        return out

    def public(self, c, now):
        """The public block: the rules, the ids that are taken, and the places whose owner shows them. No Steam IDs."""
        r = self.rules(now)
        if r is None:
            return None
        shown = []
        for i, o in self.s["own"].items():
            sid = self.owner(o)
            p = self.x["people"].get(sid)
            if o["show"] and p is not None:
                row = {"id": i, "driver": p["driver"]}
                if o["k"] == "hq":
                    cr = self.x["crews"][o["crew"]]
                    row.update(crew=cr["name"], tag=cr.get("tag") or "")
                shown.append(row)
        return {"open": r["open"], "garages": condition_on(c, now),
                "rules": {k: r[k] for k in DEFAULTS if k not in ("enabled", "start", "open", "changes")},
                "taken": sorted(self.s["own"]), "shown": sorted(shown, key=lambda x: x["id"])}


# ------------------------------------------------------------------------------------------------ buying and selling
def refuse(book, c, sid, p, k, r, t):
    """Why this driver can not buy a place of kind k now ("" = he can; the price is not looked at)."""
    if not r["open"]:
        return "no places are for sale right now"
    if k == "house":
        return "you have a house already: sell it first" if book.of(sid, ("house",)) else ""
    if k == "hq":
        cr = book.x["crews"].get(p.get("crew") or "")
        if not cr or cr.get("closed"):
            return "you need a crew first"
        if cr["owner"] != sid:
            return "only the Founder can buy the crew headquarters"
        return "your crew has a headquarters already" if book.hq(p["crew"]) else ""
    if k == "garage" and not condition_on(c, t):
        return "garages come up for sale when car damage starts"
    if _int(p.get("xp")) < r["biz_min_xp"]:
        return f'you need {r["biz_min_xp"]} XP for a business'
    if len(book.of(sid, ("fuel", "garage"))) >= r["biz_max"]:
        n = r["biz_max"]
        return f'you can own {n} business{"" if n == 1 else "es"} at most'
    if len(book.of(sid, (k,))) >= r["biz_per_kind"]:
        return f"you have a {NOUN[k]} already"
    return ""


def check(book, c, sid, p, action, params, now, catalogue=None):
    """An action from the page -> (the entry's fields, message); ValueError with the player's text."""
    r = book.rules(now) if book is not None else None
    if r is None:
        raise ValueError("houses and businesses are not open yet")
    i, own, money = str(params.get("prop") or ""), book.s["own"], book.x["money"]
    if action == "prop_buy":
        q = (places() if catalogue is None else catalogue).get(i)
        if q is None:
            raise ValueError("pick a place on the map")
        if i in own:
            raise ValueError("this place has an owner already")
        why = refuse(book, c, sid, p, q["k"], r, now)
        if why:
            raise ValueError(why)
        price = price_of(r, q["k"], q.get("t"))
        if price > _int(params.get("quote"), -1):
            raise ValueError(f"the price is now {money(price)}: look again")
        if _int(p.get("money")) < price:
            raise ValueError(f"you do not have enough money: {money(price)}")
        out = {"prop": i, "price": price, "show": params.get("show") is True,
               "place": {k: q[k] for k in ("k", "t", "n", "v", "x", "z", "ids") if k in q}}
        if q["k"] == "hq":
            out["crew"] = p["crew"]
        return out, f"{title(q)} is yours for {money(price)}"
    if i not in own or book.owner(own[i]) != sid:
        raise ValueError("that is not your place")
    o = own[i]
    if action == "prop_show":
        on = params.get("on") is True
        return {"prop": i, "on": on}, f'{title(o)}: {"shown on" if on else "off"} the live map'
    back = max(0, _pct(o["paid"], r["sell_pct"]) - o["owed"])
    return {"prop": i}, f"sold {title(o)}: {money(back)} back" + (f' to {book.payer(o)}, who bought it' if o["sid"] != sid else "")


# -- car damage (evo_condition): the website stamps where a driver stands ("spot") into a repair
def repair_spot(book, sid, params):
    """A repair before it is checked -> (params, the owned garage it happens at or None). At the own house a quick repair
    or a service counts as at a garage: the spot is set to one. (evo_condition only asks "is there a garage here".)"""
    sp = params.get("spot")
    if not isinstance(sp, dict) or _num(sp.get("x")) is None or _num(sp.get("z")) is None:
        return params, None
    best = None
    for i, o in book.s["own"].items():
        d = math.hypot(o["x"] - sp["x"], o["z"] - sp["z"])
        if o["k"] == "garage" and d <= GARAGE_M and (best is None or d < best[0]):
            best = (d, i)
    if best:
        return params, best[1]
    if params.get("what") in ("urgent", "service"):
        for i in book.of(sid, ("house",)):
            o = book.s["own"][i]
            g = next((q for q in places().values() if q["k"] == "garage"), None)
            if g and not o["owed"] and math.hypot(o["x"] - sp["x"], o["z"] - sp["z"]) <= GARAGE_M:
                return dict(params, spot=dict(sp, x=g["x"], z=g["z"])), None
    return params, None


# ------------------------------------------------------------------------------------------------ the website
def site_doc(pub, hidden, catalogue=None):
    """GET /api/evo-property from the career's public block -> the places with price, upkeep, taken, and the name for a
    place its owner shows. hidden(name) -> True: that name never appears (the place is just taken)."""
    if not isinstance(pub, dict) or not isinstance(pub.get("rules"), dict):
        return {"on": False, "places": []}
    r = _clean(pub["rules"], {k: v for k, v in DEFAULTS.items() if k not in ("enabled", "start", "changes")})
    taken, names = set(pub.get("taken") or ()), {}
    for x in pub.get("shown") or ():
        crew = str(x.get("crew") or "")
        if not hidden(x.get("driver")) and not (crew and hidden(crew)):
            tag = str(x.get("tag") or "")
            names[x.get("id")] = ((f"[{tag}] " if tag else "") + crew if crew else str(x.get("driver") or ""))[:60]
    out = []
    for i, q in (places() if catalogue is None else catalogue).items():
        row = {k: q[k] for k in ("id", "k", "n", "v", "x", "z", "g") if k in q}
        row.update(price=price_of(r, q["k"], q.get("t")), upkeep=upkeep_of(r, q["k"], q.get("t")), taken=i in taken)
        if i in names:
            row["owner"] = names[i]
        out.append(row)
    return {"on": True, "open": pub.get("open") is True, "garages": pub.get("garages") is True, "rules": r, "places": out}


# ------------------------------------------------------------------------------------------------ Spanish (evo_i18n.add)
ES = {
    # history lines and answers (evo_property, shown by the page and the app)
    "bought the {0}: {1}": "compraste {0}: {1}", "sold the {0}: {1}": "vendiste {0}: {1}",
    "weekly upkeep of the {0}: {1}": "gastos semanales de {0}: {1}",
    "yesterday at your business": "ayer en tu negocio",
    "crew headquarters: yesterday's job bonus": "sede de la banda: bono de trabajos de ayer",
    "{0} days away: the bank took the {1} back: {2}": "{0} días fuera: el banco recuperó {1}: {2}",
    "upkeep not paid: the bank took the {0} back: {1}": "gastos sin pagar: el banco recuperó {0}: {1}",
    "the crew is gone, the {0} went back to the bank: {1}": "la banda ya no existe, {0} volvió al banco: {1}",
    "house": "casa", "fuel station": "gasolinera", "crew headquarters": "sede de la banda",
    "{0} is yours for {1}": "{0} es tuyo por {1}", "sold {0}: {1} back": "vendido {0}: recibes {1}",
    "sold {0}: {1} back to {2}, who bought it": "vendido {0}: {1} para {2}, que lo compró",
    "{0}: shown on the live map": "{0}: visible en el mapa en vivo", "{0}: off the live map": "{0}: oculto en el mapa en vivo",
    "houses and businesses are not open yet": "las casas y los negocios aún no están abiertos",
    "pick a place on the map": "elige un lugar en el mapa",
    "this place has an owner already": "este lugar ya tiene dueño",
    "that is not your place": "ese lugar no es tuyo",
    "no places are for sale right now": "ahora no hay lugares en venta",
    "you have a house already: sell it first": "ya tienes una casa: véndela primero",
    "you need a crew first": "primero necesitas una banda",
    "only the Founder can buy the crew headquarters": "solo el fundador puede comprar la sede de la banda",
    "your crew has a headquarters already": "tu banda ya tiene una sede",
    "garages come up for sale when car damage starts": "los talleres saldrán a la venta cuando empiecen los daños del coche",
    "you need {0} XP for a business": "necesitas {0} XP para un negocio",
    "you can own {0} businesses at most": "puedes tener {0} negocios como máximo",
    "you can own {0} business at most": "puedes tener {0} negocio como máximo",
    "you have a fuel station already": "ya tienes una gasolinera", "you have a garage already": "ya tienes un taller",
    "the price is now {0}: look again": "el precio ahora es {0}: mira otra vez",
    "you do not have enough money: {0}": "no te alcanza el dinero: {0}",
    # labels
    "Buy a place": "Comprar un lugar", "Sell a place": "Vender un lugar", "Place on the map": "Lugar en el mapa",
    "Property": "Propiedades", "home": "casa", "business": "negocio", "crew base": "sede",
}
