"""All features of 22/12 switched on at once: a career from saved states equals a full fold, line by line as it grows."""
import random
import unittest

import evo_career as E
import synth500 as S
from test_engine500 import Folder

F, D = S.FROM, S.FIRST
ALL_ON = {
    "condition": {"enabled": True, "start": F, "hits": True, "changes": []},
    "first_day": {"enabled": True, "from": D, "reward": 300, "days": 14},
    "story": {"enabled": True, "start": S.FIRST[:8] + "22 00:00:00", "pay": {}},
    "property": {"enabled": True, "start": F, "changes": []},
    "social": {"send": {"enabled": True, "from": D}, "help": {"enabled": True, "from": D}},
    "police_stops": {"changes": [{"from": F, "enabled": True}]},
    "missions": {"changes": [{"from": D, "repeat": {"on": True}, "daily": {"on": True}, "clean": {"on": True}, "first_flash": True}]},
    "group_jobs": {"enabled": True, "from": D},
    "speed_rules": {"cruise": {"enabled": True, "from": D}},
}


def config():
    raw = S.config_on()
    raw.update(ALL_ON)
    for k in ("ring", "showcase", "newjobs", "stars"):
        raw[k] = dict(raw[k], enabled=True)
    raw["ring"]["from"] = raw["newjobs"]["from"] = D
    raw["stars"]["from"] = F
    return raw


def extra(rows, seed, late=False):
    """Lines of every new kind, mixed into made-up play."""
    rnd = random.Random(seed)
    sids = sorted({e["sid"] for _t, _w, e in rows if isinstance(e.get("sid"), str)})
    t0, t1 = rows[0][0], rows[-1][0]
    cars = {}
    for _t, _w, e in rows:
        if e.get("type") in ("buy_car", "starter_car") and isinstance(e.get("sid"), str) and isinstance(e.get("car"), str):
            cars.setdefault(e["sid"], []).append(e["car"])
    out, props, crews = [], [], [e["crew"] for _t, _w, e in rows if e.get("type") == "crew_create" and isinstance(e.get("crew"), str)]
    for n in range(len(rows) // 3):
        t, sid, o = rnd.uniform(t0, t1), rnd.choice(sids), rnd.choice(sids)
        ts, day = S.stamp(t), S.stamp(t)[:10]
        k, e = rnd.randrange(15), None
        if k == 0 and cars.get(sid):
            e = {"type": "car_repair", "car": rnd.choice(cars[sid]), "price": rnd.randint(1, 400), "garage": rnd.random() < .7,
                 "what": rnd.choice(("full", "urgent", "service")), "at_prop": rnd.choice(props) if props else None}
        elif k == 1 and cars.get(sid):
            e = {"type": "car_insure", "car": rnd.choice(cars[sid]), "price": 200, "days": 7}
        elif k in (2, 3):
            e = {"type": "rp_hit", "hits": [[int(t - rnd.randint(5, 300)), rnd.randint(20, 120)] for _ in range(rnd.randint(1, 4))]}
        elif k == 4:
            e = {"type": "rp_stop", "act": rnd.choice(("warn", "fine", "letgo", "fled", "rate")), "target": o, "level": 1, "fine": 100,
                 "points": 1, "pay": 50, "stars": rnd.randint(1, 5)}
        elif k == 5:
            e = {"type": "rp_stars", "station": "adenau", "fee": rnd.choice((200, 450)), "stars": 1}
        elif k == 6:
            e = rnd.choice(({"type": "ring_ticket", "price": 750, "kind": "day", "day": day, "season": "2026-4"},
                            {"type": "ring_school", "price": 1500, "level": "c"}))
        elif k in (7, 8):
            ms = rnd.randint(110000, 200000)
            e = {"type": "rp_lap", "ms": ms, "layout": "gp", "sectors": [ms // 3] * 3, "cls": "street", "car": "x", "season": "2026-4",
                 "t0": t - ms / 1000, "t1": t, "passed": ["c2"] if rnd.random() < .2 else [], "lic": rnd.choice((None, 1))}
        elif k == 9 and o != sid:
            e = rnd.choice(({"type": "soc_send", "to": o, "amount": 100, "fee": 5},
                            {"type": "soc_help", "to": o, "pay": 80, "gift": 10, "help": "h%d" % n}))
        elif k == 10:
            e = {"type": "rp_group", "job_id": "gj1-%s-C01-%04d" % (day, n), "pay": rnd.choice((0, 700)), "bonus": 50, "title": "Team run",
                 "t_end": t, "t_start": t - 600, "route_km": 9.0, "day": day}
        elif k == 11:
            i = "p%d" % rnd.randrange(9)
            props.append(i)
            hq = bool(crews) and rnd.random() < .3
            e = {"type": "prop_buy", "prop": i, "price": 5000, "show": True, "crew": rnd.choice(crews) if hq else "",
                 "place": {"k": "hq" if hq else rnd.choice(("house", "fuel", "garage")), "t": 0, "n": "Place " + i, "v": "Adenau", "x": 1.0,
                           "z": 2.0, "ids": ["st" + i]}}
        elif k == 12 and props:
            e = rnd.choice(({"type": "prop_sell", "prop": rnd.choice(props)}, {"type": "prop_show", "prop": rnd.choice(props), "on": False},
                            {"type": "rp_fuel", "litres": 30.0, "at_station": True, "cost": 80, "x": 1, "z": 2, "station_id": "st" + rnd.choice(props)}))
        elif k == 13:
            hit = t - (rnd.uniform(0, 7200) if late else rnd.uniform(0, 40))
            e = {"type": "rp_cruise", "on": rnd.random() < .6, "secs": 1800, "wait": 60, "ref": "box|%d|%d" % (n, int(hit))}
        elif k == 14:
            e = {"type": "page_set", "on": True, "show": {}}
        if e is not None:
            e = dict(e, sig="x|%d|%d" % (seed, n), ts=ts, seq=int(t * 1000) * 1000 + n % 1000, sid=sid, t=round(t, 3))
            out.append((t, "ledger", e))
    return sorted(rows + out, key=lambda r: r[0])


class TestAllOn(Folder):
    def setUp(self):
        super().setUp()
        self.raw = dict(config(), engine=self.raw["engine"])

    def grow(self, seed, behind, **kw):
        rows, rnd = extra(S.play(9, 8, seed, **kw), seed, behind), random.Random(seed)
        i = used = steps = 0
        kinds = {}
        for _t, _w, e in rows:
            kinds[e.get("type")] = kinds.get(e.get("type"), 0) + 1
        while i < len(rows):
            k = i + rnd.choice((1, 5, 20, 60, 150)) if i else len(rows) // 4
            self.add(rows[i:k])
            i = min(k, len(rows))
            if rnd.random() < .3:
                self.forget()
            info = self.run_both(rows[i - 1][0] + rnd.choice((1, 60, 4000)), f"seed {seed} line {i}")
            steps, used = steps + 1, used + (info["level"] is not None)
        c = E.merged_config(self.raw)
        r = E.compute(E.all_entries(), c, {}, rows[-1][0] + 60)
        return steps, used, kinds, r

    def test_every_feature(self):
        steps, used, kinds, r = self.grow(51, False, chaos=0, late=0)
        print("steps", steps, "from a saved state", used, "shared errors", r.get("shared_errors"))
        for k in ("rp_hit", "rp_lap", "prop_buy", "rp_cruise", "soc_send", "rp_group", "rp_stop", "rp_stars", "car_repair", "page_set"):
            self.assertGreater(kinds.get(k, 0), 0, k)
        for k in ("condition", "first_day", "ring_book", "property", "cruise"):
            self.assertIsNotNone(r.get(k), k)
        for k, v in (("condition", r["condition"].S), ("first day", r["first_day"].got), ("ring", r["ring_book"].who),
                     ("property", r["property"].s["own"])):
            self.assertTrue(v, k)
        self.assertEqual(r.get("shared_errors") or 0, 0)
        self.assertEqual(r["skipped"], 0)       # a line whose booking fails is only counted: none may in clean play
        self.assertGreater(used, steps * .5)

    def test_late_and_damaged_lines(self):
        self.grow(52, True, chaos=.03, late=.05)
        self.grow(53, True, chaos=.01, late=.01, clicks=4)


if __name__ == "__main__":
    unittest.main()
