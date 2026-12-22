"""2026-12-22 Tests of evo_ring.py and its engine hooks: the track, the lap timer (app and website), tickets, school,
records. Pure: no file is written, made-up drivers. Run: python run_test.py test_ring"""
import copy
import json
import math
import os
import random
import time
import unittest
import unittest.mock

import evo_actions as EA
import evo_career as ec
import evo_ring as R

HERE = os.path.dirname(os.path.abspath(__file__))
A, B = "76561190000000001", "76561190000000002"
T0 = time.mktime(time.strptime("2027-01-05 12:00:00", "%Y-%m-%d %H:%M:%S"))


def drive(key, v=50.0, s0=-300.0, s1=None, off=0.0, t0=0.0, dt=0.1, jitter=0.0, seed=1, off_from=None, off_to=None):
    """[(t, x, z, kmh)] of a car at v m/s. off: metres beside the line (off_from..off_to only, when given). jitter: the
    position read is up to this old. The true lap time is track.lap / v."""
    tr, rnd, out, i = R.track(key), random.Random(seed), [], 0
    s1 = tr.lap + 200 if s1 is None else s1
    while True:
        t = i * dt
        s = s0 + v * (t - (rnd.random() * jitter if jitter else 0.0))
        if s > s1:
            return out
        (ax, az), (bx, bz) = tr.at(s - .5), tr.at(s + .5)
        L = math.hypot(bx - ax, bz - az) or 1.0
        o = off if off_from is None or off_from <= s <= off_to else 0.0
        x, z = tr.at(s)
        out.append((t0 + t, x - (bz - az) / L * o, z + (bx - ax) / L * o, v * 3.6))
        i += 1


def run(key, rows, coarse=False, car="Test Car", tyres=None):
    tm, evs = R.LapTimer(key, coarse), []
    for i, (t, x, z, v) in enumerate(rows):
        evs += tm.feed(t, x, z, v, car, tyres(i) if tyres else None)
    return evs


def aborts(evs):
    return [e["why"] for e in evs if e["ev"] == "abort"]


def laps(evs):
    return [e for e in evs if e["ev"] == "lap"]


class TrackTest(unittest.TestCase):
    def test_lengths(self):
        self.assertAlmostEqual(R.track("nords").length, 20750, delta=30)
        self.assertAlmostEqual(R.track("gp").length, 5114, delta=20)
        for k in R.ORDER:
            tr = R.track(k)
            self.assertLess(max(math.dist(a, b) for a, b in zip(tr.pts, tr.pts[1:])), 1000)
            self.assertEqual(tr.gates, sorted(tr.gates))

    def test_project_round_trip(self):
        for k in R.ORDER:
            tr = R.track(k)
            for s in range(-200, int(tr.lap), 137):
                x, z = tr.at(s)
                got, d = tr.project(x, z, s - 50, s + 50)
                self.assertAlmostEqual(got, s, delta=.01)
                self.assertLess(d, .01)


class TimerTest(unittest.TestCase):
    def test_time_and_sectors(self):
        for k, v in (("nords", 47.3), ("nords", 80.0), ("gp", 41.7)):
            ev = run(k, drive(k, v))
            self.assertEqual(ev[0]["ev"], "start")
            lap = laps(ev)[0]
            true = R.track(k).lap / v * 1000
            self.assertAlmostEqual(lap["ms"], true, delta=3)
            self.assertTrue(lap["valid"], lap)
            self.assertEqual(sum(lap["sectors"]), lap["ms"])
            self.assertEqual(len(lap["sectors"]), len(R.LAYOUTS[k]["gates"]) + 1)

    def test_accuracy_with_old_positions(self):
        """Every read is up to one 60 Hz frame old: the lap stays within 0.05 s (what the docs promise)."""
        worst = 0.0
        for seed in range(12):
            lap = laps(run("gp", drive("gp", 45.0 + seed, jitter=1 / 60, seed=seed)))[0]
            worst = max(worst, abs(lap["ms"] - R.track("gp").lap / (45.0 + seed) * 1000))
        self.assertLess(worst, 50)

    def test_gp_laps_follow_each_other(self):
        L = R.track("gp").length
        got = laps(run("gp", drive("gp", 50.0, s1=3 * L + 100)))
        self.assertEqual(len(got), 3)
        for x in got:
            self.assertAlmostEqual(x["ms"], L / 50 * 1000, delta=5)

    def test_racing_line_is_clean_and_off_track_is_not(self):
        for side in (-6, 6):
            self.assertTrue(laps(run("nords", drive("nords", 50, off=side)))[0]["valid"])
        ev = run("nords", drive("nords", 50, off=22, off_from=8000, off_to=8100))
        self.assertEqual((laps(ev)[0]["valid"], laps(ev)[0]["why"]), (False, "off_track"))
        self.assertEqual(sum(e["ev"] == "invalid" for e in ev), 1)

    def test_no_lap(self):
        rows = drive("gp", 50)
        n = len(rows) // 2
        cut = rows[:n] + [(t, x + 700, z, v) for t, x, z, v in rows[n:n + 3]] + rows[n + 3:]
        self.assertEqual((aborts(run("gp", cut)), laps(run("gp", cut))), (["teleport"], []))
        gap = rows[:n] + rows[n + 60:]
        self.assertEqual((aborts(run("gp", gap)), laps(run("gp", gap))), (["signal"], []))
        self.assertEqual([e["ev"] for e in run("gp", [(i * .1, x, z, v) for i, (_t, x, z, v) in enumerate(rows[::-1])])], [])
        back = rows[:200] + [(rows[199][0] + .1 * (i + 1), x, z, v) for i, (_t, x, z, v) in enumerate(rows[:200][::-1])]
        self.assertEqual(aborts(run("gp", back)), ["turned"])
        tm = R.LapTimer("gp")
        evs = [e for i, (t, x, z, v) in enumerate(rows) for e in tm.feed(t, x, z, v, "A" if i < n else "B")]
        self.assertEqual((aborts(evs), laps(evs)), (["car"], []))

    def test_a_cut_past_the_hairpin_is_no_clean_lap(self):
        """Straight across the infield from 2300 m to 3500 m: far off the line, so no clean lap comes out."""
        tr, rows = R.track("gp"), []
        a = drive("gp", 40, s1=2300)
        (x0, z0), (x1, z1) = tr.at(2300), tr.at(3500)
        d = math.dist((x0, z0), (x1, z1))
        n = max(2, int(d / 4))
        rows += a + [(a[-1][0] + .1 * (i + 1), x0 + (x1 - x0) * i / n, z0 + (z1 - z0) * i / n, 144) for i in range(1, n + 1)]
        t = rows[-1][0]
        rows += [(t + .1 + q[0], q[1], q[2], q[3]) for q in drive("gp", 40, s0=3500)]
        self.assertFalse([x for x in laps(run("gp", rows)) if x["valid"]])

    def test_tyres(self):
        rows = drive("gp", 50)
        self.assertTrue(laps(run("gp", rows, tyres=lambda i: 4 if 500 <= i < 505 else 0))[0]["valid"])
        lap = laps(run("gp", rows, tyres=lambda i: 4 if 500 <= i < 520 else 0))[0]
        self.assertEqual((lap["valid"], lap["why"]), (False, "off_track"))
        self.assertTrue(laps(run("gp", rows, tyres=lambda i: 4))[0]["valid"], "a field that is always 4 says nothing")

    def test_the_same_position_twice_is_one_sample(self):
        rows = drive("gp", 50)
        twice = [r for t, x, z, v in rows for r in ((t, x, z, v), (t + .05, x, z, v))]
        self.assertAlmostEqual(laps(run("gp", twice))[0]["ms"], R.track("gp").lap / 50 * 1000, delta=60)

    def test_website_sees_the_same_lap(self):
        rnd = random.Random(5)
        for k, v in (("nords", 45.0), ("nords", 75.0), ("gp", 38.0), ("gp", 55.0)):
            fine, coarse, nxt = drive(k, v), [], 0.0
            for r in fine:
                if r[0] >= nxt:
                    coarse.append(r)
                    nxt = r[0] + rnd.choice((2.0, 2.1, 2.3, 4.2))
            lap, site = laps(run(k, fine))[0], laps(run(k, coarse, coarse=True))
            self.assertEqual(len(site), 1, (k, v))
            self.assertTrue(site[0]["valid"], (k, v, site[0]))
            self.assertLess(abs(site[0]["ms"] - lap["ms"]), R.site_slack_ms(site[0]["gap"]), (k, v))

    def test_watch(self):
        w = R.Watch()
        for t, x, z, v in drive("gp", 50, dt=2.0, t0=T0):
            w.see("pk", t, x, z, v, "BMW")
        st = w.stamp("pk", "gp", 102300, T0 + 200)
        self.assertEqual((st["clean"], st["car"]), (True, "BMW"))
        self.assertAlmostEqual(st["ms"], 102273, delta=1700)
        self.assertEqual(w.stamp("pk", "nords", 102300, T0 + 200)["ms"], 0)
        self.assertEqual(w.stamp("nobody", "gp", 102300, T0 + 200)["ms"], 0)
        # two equally fast laps in a row: each claim gets its own, a re-sent claim gets the same one again
        for t, x, z, v in drive("gp", 50, dt=2.0, t0=T0, s1=2 * R.track("gp").length + 100):
            w.see("two", t, x, z, v, "BMW")
        a = w.stamp("two", "gp", 102300, T0 + 115, "a" * 16)          # (both are there already: a late first claim)
        b = w.stamp("two", "gp", 102300, T0 + 220, "b" * 16)
        self.assertGreater(abs(a["at"] - b["at"]), 90)
        self.assertEqual(w.stamp("two", "gp", 102300, T0 + 230, "a" * 16), a)
        self.assertEqual(w.stamp("two", "gp", 102300, T0 + 230, "c" * 16)["ms"], a["ms"], "a third gets a used lap: refused")
        w.purge(T0 + 3 * 86400)
        self.assertEqual(w.who, {})


class ShapeTest(unittest.TestCase):
    LAP = {"layout": "gp", "ms": 150000, "sectors": [50000, 50000, 50000]}

    def test_shapes(self):
        op, p = EA.validate("rp_lap", dict(self.LAP, junk=1, cid="0123456789abcdef"))
        self.assertEqual(p, dict(self.LAP, cid="0123456789abcdef"))
        self.assertEqual(EA.validate(op, p)[1], p)
        site = {"at": T0, "ms": 150400, "gap": 4.0, "clean": True, "car": "BMW M4"}
        self.assertEqual(EA.validate("rp_lap", dict(self.LAP, site=site))[1]["site"], site)
        for bad in ({"layout": "x"}, {"ms": True}, {"ms": float("nan")}, {"sectors": [1, 2]}, {"sectors": [1, 2, 3]},
                    {"sectors": None}, {"site": 5}, {"site": {}}):
            with self.assertRaises(ValueError):
                EA.validate("rp_lap", dict(self.LAP, **bad))
        self.assertEqual(EA.validate_user("ring_ticket", {"kind": "day", "price": 1}), ("ring_ticket", {"kind": "day"}))
        self.assertEqual(EA.validate_user("ring_school", {"level": "c"})[1], {"level": "c"})
        for a, p in (("ring_ticket", {}), ("ring_school", {"level": "z"})):
            with self.assertRaises(ValueError):
                EA.validate_user(a, p)
        self.assertEqual((EA.bucket("rp_lap"), EA.bucket("ring_ticket")), ("rp", "main"))
        self.assertIn("2:30.0", EA.describe("rp_lap", self.LAP))


def base_config(**ring):
    with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as f:
        c = json.load(f)
    c.pop("ring", None)
    for k in ("sponsors", "weekly", "contracts", "backs", "crews", "challenges", "progress", "police2"):
        c.pop(k, None)
    if ring is not None:
        c["ring"] = dict({"enabled": True, "from": "2027-01-01"}, **ring)
    return c


def money_entry(sid, n, i):
    return {"sig": f"adm|{i}", "type": "admin_money", "ts": "2027-01-02 10:00:00", "seq": i, "sid": sid, "money": n,
            "why": "test"}


def run_entry(sid, name, i):
    return {"sig": f"run|{i}", "type": "run", "ts": "2027-01-02 09:00:00", "sid": sid, "driver": name, "kind": "ta",
            "aid": "A1", "ms": 60000 + i}


class Eng:
    def __init__(self, c=None, money=100000):
        self.c = c or base_config()
        self.e = [run_entry(A, "Alice", 1), run_entry(B, "Bob", 2), money_entry(A, money, 3), money_entry(B, money, 4)]
        self.cid = 0

    def res(self, t):
        return ec.compute(copy.deepcopy(self.e), self.c, now=t)

    def act(self, sid, action, params, t):
        entry, msg = ec.check_action(self.res(t), self.c, sid, action, EA.validate(action, params)[1], t)
        json.dumps(entry)
        self.e.append(entry)
        return msg

    def lap(self, sid, layout, s, t, car="", **site):
        """A lap of s seconds that ended at t, as the website stamped it."""
        n, ms = len(R.LAYOUTS[layout]["gates"]) + 1, int(s * 1000)
        cuts = [ms // n] * (n - 1)
        st = dict({"at": t, "ms": ms + 300, "gap": 4.0, "clean": True, "car": car}, **site)
        return self.act(sid, "rp_lap", {"layout": layout, "ms": ms, "sectors": cuts + [ms - sum(cuts)], "site": st}, t + 10)

    def me(self, sid, t):
        return self._me(sid, t)

    def _me(self, sid, t):
        doc = ec.private_doc(self.res(t), self.c)
        return (doc.get("players") or doc)[ec.private_key(sid)]


class EngineTest(unittest.TestCase):
    def setUp(self):
        p = unittest.mock.patch.object(ec, "rp_on_nords", lambda *a, **k: None)
        p.start()
        self.addCleanup(p.stop)
        self.x = Eng()

    def no(self, text, fn, *a, **kw):
        n = len(self.x.e)
        with self.assertRaises(ValueError) as r:
            fn(*a, **kw)
        self.assertIn(text, str(r.exception))
        self.assertEqual(len(self.x.e), n)

    def test_off_changes_nothing(self):
        e = self.x.e
        for off in ({}, {"ring": {"enabled": False, "from": "2027-01-01"}}, {"ring": {"enabled": True}},
                    {"ring": {"enabled": True, "from": "2027-06-01"}}, {"ring": "x"}):
            c0 = base_config()
            del c0["ring"]
            c1 = dict(copy.deepcopy(c0), **off)
            r0, r1 = ec.compute(copy.deepcopy(e), c0, now=T0), ec.compute(copy.deepcopy(e), c1, now=T0)
            self.assertEqual(ec.export_doc(r0, c0), ec.export_doc(r1, c1), off)
            self.assertEqual(ec.private_doc(r0, c0), ec.private_doc(r1, c1), off)
            with self.assertRaisesRegex(ValueError, "not open"):
                ec.check_action(r1, c1, A, "ring_ticket", {"kind": "day"}, T0)

    def test_tickets_cost_money(self):
        x, m0 = self.x, self.x.res(T0)["people"][A]["money"]
        self.no("ring ticket first", x.lap, A, "gp", 150, T0)
        x.act(A, "ring_ticket", {"kind": "day"}, T0)
        self.assertEqual(x.res(T0)["people"][A]["money"], m0 - 750)
        self.no("already have a ticket", x.act, A, "ring_ticket", {"kind": "day"}, T0 + 5)
        self.assertEqual(x._me(A, T0)["ring"]["ticket"], "day")
        self.assertIn("counted", x.lap(A, "gp", 150, T0 + 200))
        self.assertEqual(x.res(T0 + 300)["people"][A]["money"], m0 - 750, "a lap pays nothing")
        self.no("ring ticket first", x.lap, A, "gp", 150, T0 + 86400)
        cost = R.prices(R.settings(x.c), 0, "2027-01-06")["season"]
        x.act(A, "ring_ticket", {"kind": "season"}, T0 + 86400)
        self.assertEqual(x.res(T0 + 86400)["people"][A]["money"], m0 - 750 - cost)
        x.lap(A, "gp", 151, T0 + 86400 * 20)
        self.no("season ticket", x.act, A, "ring_ticket", {"kind": "day"}, T0 + 86400 * 21)
        # switched off again: what was paid stays paid
        paid = x.res(T0 + 86400 * 22)["people"][A]["money"]
        off = dict(x.c, ring={"enabled": False})
        self.assertEqual(ec.compute(copy.deepcopy(x.e), off, now=T0 + 86400 * 22)["people"][A]["money"], paid)
        poor = Eng(money=0)
        poor.c = x.c
        with self.assertRaisesRegex(ValueError, "not enough money"):
            poor.act(A, "ring_ticket", {"kind": "season"}, T0)

    def test_season_price_falls(self):
        st = R.settings(self.x.c)
        got = [R.prices(st, 0, d)["season"] for d in ("2027-01-01", "2027-02-15", "2027-03-31")]
        self.assertEqual(got[0], 9000)
        self.assertEqual(got, sorted(got, reverse=True))
        self.assertGreaterEqual(got[2], 750)

    def test_the_website_must_have_seen_it(self):
        x = self.x
        x.act(A, "ring_ticket", {"kind": "day"}, T0)
        t = T0 + 1000
        self.no("did not see", x.lap, A, "gp", 150, t, ms=0)
        self.no("does not fit", x.lap, A, "gp", 150, t, ms=160000)
        self.no("off the track", x.lap, A, "gp", 150, t, clean=False)
        self.no("too fast", x.lap, A, "gp", 60, t)
        with self.assertRaisesRegex(ValueError, "did not see"):
            ec.check_action(x.res(t), x.c, A, "rp_lap", {"layout": "gp", "ms": 150000, "sectors": [50000] * 3}, t)
        x.lap(A, "gp", 150, t)
        self.no("already counted", x.lap, A, "gp", 150.4, t + 20)
        x.lap(A, "gp", 150, t + 151)
        with unittest.mock.patch.object(ec, "rp_on_nords", lambda *a, **k: False):
            self.no("free roam", x.lap, A, "gp", 150, t + 400)

    def test_daily_cap(self):
        x = self.x = Eng(base_config(laps_per_day=2))
        x.act(A, "ring_ticket", {"kind": "day"}, T0)
        x.lap(A, "gp", 150, T0 + 200)
        x.lap(A, "gp", 150, T0 + 400)
        self.no("2 laps today", x.lap, A, "gp", 150, T0 + 600)

    def test_school(self):
        x, m0 = self.x, self.x.res(T0)["people"][A]["money"]
        self.no("licence C first", x.act, A, "ring_school", {"level": "b"}, T0)
        x.act(A, "ring_ticket", {"kind": "season"}, T0)
        x.lap(A, "nords", 560, T0 + 600)                    # before the school: teaches nothing
        x.act(A, "ring_school", {"level": "c"}, T0 + 700)
        self.no("already paid", x.act, A, "ring_school", {"level": "c"}, T0 + 701)
        self.assertEqual(x._me(A, T0 + 702)["ring"]["done"], [])
        self.assertIn("1 lesson done", x.lap(A, "nords", 560, T0 + 1400))
        self.assertIn("1 lesson done", x.lap(A, "gp", 170, T0 + 1600))
        self.assertNotIn("lesson", x.lap(A, "gp", 160, T0 + 1800))
        self.assertIn("licence C!", x.lap(A, "gp", 163, T0 + 2000))
        me = x._me(A, T0 + 2100)["ring"]
        self.assertEqual((me["lic"], me["open"], me["prices"]["off_pct"]), (1, "", 5))
        self.no("already have", x.act, A, "ring_school", {"level": "c"}, T0 + 2100)
        x.act(A, "ring_school", {"level": "b"}, T0 + 2100)
        x.lap(A, "nords", 530, T0 + 3000)
        for i, s in enumerate((154, 153, 153.5)):
            msg = x.lap(A, "gp", s, T0 + 3200 + 200 * i)
        self.assertIn("licence B!", msg)
        x.act(A, "ring_school", {"level": "a"}, T0 + 4000)
        x.lap(A, "gp", 131, T0 + 4200)
        cars = {k["class"]: k["name"] for k in ec.shop(x.c)["cars"].values()}
        names = [cars[k] for k in ("street", "sports", "super")]
        for i, n in enumerate(names):
            msg = x.lap(A, "nords", 460, T0 + 5000 + 600 * i, car=n)
        self.assertIn("licence A!", msg)
        season = R.prices(R.settings(x.c), 0, "2027-01-05")["season"]
        self.assertEqual(x.res(T0 + 9000)["people"][A]["money"], m0 - season - 1500 - 5000 - 15000)

    def test_records(self):
        x = self.x
        for s in (A, B):
            x.act(s, "ring_ticket", {"kind": "season"}, T0)
        car = next(k for k in ec.shop(x.c)["cars"].values() if k["class"] == "race")
        x.lap(A, "gp", 130.04, T0 + 200, car=car["name"])
        x.lap(B, "gp", 129.96, T0 + 201, car=car["name"])   # the same tenth: a tie
        x.lap(B, "gp", 120.0, T0 + 500, car="Some Unknown Car")
        x.lap(A, "gp", 128.0, T0 + 700, car=car["name"])
        doc = ec.export_doc(x.res(T0 + 800), x.c)
        text = json.dumps(doc)
        self.assertNotIn(A, text)
        ring = doc["ring"]
        rows = {b["group"]: b["rows"] for b in ring["records"]}
        self.assertEqual([(r["driver"], r["ms"], r["pos"]) for r in rows["race"]], [("Alice", 128000, 1), ("Bob", 130000, 2)])
        self.assertEqual(rows["other"][0]["ms"], 120000)
        self.assertEqual(ring["season"], {"id": "2027-1", "last": "2027-03-31"})
        later = ec.export_doc(x.res(T0 + 100 * 86400), x.c)["ring"]
        self.assertEqual(later["records"], [])
        self.assertEqual({e["group"]: e["ms"] for e in later["ever"]}, {"race": 128000, "other": 120000})

    def test_torn_entries(self):
        x = self.x
        x.act(A, "ring_ticket", {"kind": "day"}, T0)
        x.lap(A, "gp", 150, T0 + 200)
        want = x.res(T0 + 300)["people"][A]["money"]
        for i, e in enumerate(list(x.e[-2:])):
            for k in list(e):
                if k not in ("sig", "ts", "type", "seq", "t"):
                    x.e.append(dict(e, sig=f"bad{i}{k}", **{k: None}))
        x.e.append(dict(x.e[4 + 1], sig="bad list", passed=[["x"]]))
        self.assertEqual(x.res(T0 + 300)["people"][A]["money"], want)

    def test_laps_in_a_row_with_a_coarse_website_clock(self):
        x = self.x
        x.act(A, "ring_ticket", {"kind": "day"}, T0)
        x.lap(A, "gp", 150, T0 + 1004)
        x.lap(A, "gp", 150, T0 + 1150)                      # 4 s of overlap from two rough stamps: still two laps
        self.no("already counted", x.lap, A, "gp", 150, T0 + 1151)

    def test_many_laps_do_not_open_the_door_for_an_old_one(self):
        x = self.x
        x.act(A, "ring_ticket", {"kind": "season"}, T0)
        x.lap(A, "gp", 100, T0 + 200)
        e = x.e[-1]
        for i in range(1, 121):
            x.e.append(dict(e, sig=f"l{i}", seq=1000 + i, ts="2027-01-05 13:00:00", t0=e["t0"] + 110 * i, t1=e["t1"] + 110 * i))
        with self.assertRaisesRegex(ValueError, "already counted"):
            x.lap(A, "gp", 100, T0 + 200)

    def test_a_dropped_lesson_never_locks_the_licence(self):
        x = self.x
        x.act(A, "ring_ticket", {"kind": "day"}, T0)
        x.act(A, "ring_school", {"level": "c"}, T0)
        x.lap(A, "nords", 560, T0 + 1000)
        x.c = base_config(school={"c": {"lessons": [{"id": "c1", "kind": "clean", "layout": "nords"}]}})
        self.assertIn("licence C!", x.lap(A, "gp", 150, T0 + 1300))

    def test_a_broken_ring_module_keeps_the_career_running(self):
        x = self.x
        x.act(A, "ring_ticket", {"kind": "day"}, T0)
        want = x.res(T0)["people"][A]["money"]
        rg = ec._mod62("evo_ring")
        boom = unittest.mock.Mock(side_effect=RuntimeError)
        with unittest.mock.patch.object(rg.Book, "fold", boom), unittest.mock.patch.object(rg, "public_doc", boom), \
                unittest.mock.patch.object(rg, "private_doc", boom):
            r = x.res(T0)
            self.assertEqual(r["people"][A]["money"], want)
            self.assertNotIn("ring", ec.export_doc(r, x.c))
            self.assertNotIn("ring", x._me(A, T0))
        with unittest.mock.patch.object(EA, "_ring", unittest.mock.Mock(side_effect=ValueError)):
            self.assertEqual(EA.describe("ring_ticket", {"kind": "day"}), "Ring ticket")

    def test_settings_survive_junk(self):
        for b in (5, [], {"enabled": True, "from": 5}, {"enabled": True, "from": "2027-99-99"}):
            self.assertIsNone(R.settings({"ring": b})["from_t"])
        st = R.settings({"ring": {"enabled": True, "from": "2027-01-01", "tickets": {"day": "x", "season": -5},
                                  "school": {"c": {"lessons": [{"id": "x", "kind": "time", "layout": "gp"}, 5]}}}})
        self.assertEqual(st["tickets"], R.DEFAULTS["tickets"])
        self.assertEqual(st["school"]["c"]["lessons"], R.DEFAULTS["school"]["c"]["lessons"])


if __name__ == "__main__":
    unittest.main()
