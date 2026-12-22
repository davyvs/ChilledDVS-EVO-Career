"""Special jobs (evo_newjobs.py, 2026-12-22): the board on the real world file, pay against the taxi, the running job of
every trade, the career's checks (check_action + fold), the app from accept to the claim, the drawn pages, Spanish.
No game, no network, no window. Run: python run_test.py test_evo_newjobs"""
import json
import math
import re
import sys
import unittest
from unittest import mock

import evo_rp as R
import evo_newjobs as N
import test_evo_rp_career as TC          # its Career builder (made-up people)
import test_evo_rp_app as TA             # its core, clock and hidden menu
import evo_rp_app as A
import evo_actions as EA
import evo_i18n as I
import evo_i18n_es

ec = TC.ec
ON = {"enabled": True, "from": "2026-12-01"}
DAY = "2026-12-20"


def setUpModule():
    TA.setUpModule()


def tearDownModule():
    TA.tearDownModule()


def cfg(**nj):
    c = TC.rp_cfg()
    c["newjobs"] = dict(ON, **nj)
    return c


def world():
    return ec.rp_world(cfg())


def trades(c=None, day=DAY, dk="ab12", kind=None):
    return [j for j in R.make_jobs(world(), c or cfg(), day, dk) if j.get("trade") and kind in (None, j["kind"])]


def path_of(job):
    """Road points per leg of the job."""
    stops, out = [job["pickup"]] + job["drops"], []
    for a, b in zip(stops, stops[1:]):
        pts = [tuple(p[:2]) for p in world().route((a["x"], a["z"]), (b["x"], b["z"])).points]
        out.append(pts + [(b["x"], b["z"])])
    return out


def walk(pts, step):
    """Points every `step` metres along pts."""
    left = step
    for (ax, az), (bx, bz) in zip(pts, pts[1:]):
        d = math.hypot(bx - ax, bz - az)
        while d >= left > 0:
            u = left / d
            ax, az = ax + (bx - ax) * u, az + (bz - az) * u
            d -= left
            left = step
            yield ax, az
        left -= d
    yield pts[-1]


def drive(run, kmh=45.0, t=1000.0, jerk=False, hold=4.0):
    """Drives a whole job along the roads -> all events. jerk: hits the brakes hard every 20 s."""
    evs, p = [], run.job["pickup"]
    x, z = p["x"], p["z"]

    def stand(t):
        for _ in range(int(hold / 0.5) + 1):
            t += 0.5
            evs.extend(run.feed(t, x, z, 0.0, None))
        return t
    t, n = stand(t), 0
    for leg in path_of(run.job):
        for x, z in walk(leg, kmh / 3.6 * 0.5):
            t, n = t + 0.5, n + 1
            v = kmh if not (jerk and n % 40 == 0) else 0.0 + kmh / 4
            evs.extend(run.feed(t, x, z, v, None))
            if run.finished:
                return evs, t
        t = stand(t)
    return evs, t


class BoardTest(unittest.TestCase):
    def test_off_changes_nothing(self):
        base = R.make_jobs(world(), TC.rp_cfg(), DAY, "ab12")
        self.assertFalse([j for j in base if j.get("trade")])
        for blk in ({}, {"enabled": False, "from": "2026-12-01"}, {"enabled": True}, {"enabled": True, "from": "2026-12-21"}):
            self.assertEqual(R.make_jobs(world(), dict(TC.rp_cfg(), newjobs=blk), DAY, "ab12"), base, blk)
        on = R.make_jobs(world(), cfg(), DAY, "ab12")
        self.assertEqual(on[:len(base)], base)                          # the old board stays as it was
        jid = trades()[0]["id"]
        self.assertIsNone(R.job_by_id(world(), TC.rp_cfg(), jid, "ab12"))
        self.assertEqual(trades(TC.rp_cfg() | {"newjobs": ON, "roleplay": dict(TC.rp_cfg()["roleplay"], jobs={"enabled": False})}), [])

    def test_the_board(self):
        for day in ("2026-12-20", "2026-12-21", "2026-12-24"):
            js = trades(day=day)
            self.assertEqual([j["kind"] for j in js], [k for k in N.KINDS for _ in range(3)])
            self.assertEqual(js, trades(day=day))
            self.assertEqual(len({j["id"] for j in js}), 15)
            for j in js:
                for rx in (EA._RP_JOB, A.JOB_ID_RE):
                    self.assertRegex(j["id"], rx)
                self.assertRegex(j["kind"], TA.JOB_KIND_RE)
                self.assertEqual(R.job_by_id(world(), cfg(), j["id"], "ab12"), j)
                self.assertTrue(all(R.on_driven_road(world(), s["x"], s["z"]) for s in [j["pickup"]] + j["drops"]), j["title"])
                self.assertTrue(j["pickup"]["label"].startswith(N.OFFICE[j["kind"]]))
                self.assertGreater(j["route_km"], 1.0)
                need = j["route_km"] / (j["time_limit_s"] / 3600.0)
                self.assertLess(need, 50, j)                            # the time limit never asks for racing
            self.assertEqual(js[12]["title"], f"Treasure hunt: {len(js[12]['drops'])} clues")
            self.assertEqual(js[9]["drops"][-1]["id"], js[9]["pickup"]["id"])        # the lesson ends at the school
        self.assertNotEqual([j["id"] for j in trades()], [j["id"] for j in trades(dk="cd34")])

    def test_ids_that_are_not_ours(self):
        good = trades()[0]["id"]
        for bad in ("nj1-", "nj1-20261220-tow-00-abcd", "nj1-20261340-tow-01-abcd", "nj1-20261220-bus-01-abcd", good + "0",
                    good.replace("nj1", "nj2"), None, 7):
            self.assertIsNone(R.parse_job_id(bad), bad)
            self.assertIsNone(R.job_by_id(world(), cfg(), bad, "ab12"))
        self.assertIsNone(R.job_by_id(world(), cfg(), good[:-4] + ("0000" if good[-4:] != "0000" else "1111"), "ab12"))
        self.assertIsNone(R.job_by_id(world(), cfg(), re.sub(r"-01-", "-09-", good), "ab12"))
        self.assertEqual(R.parse_job_id("rp1-20261219-D03-7f2a")["kind"], "delivery")

    def test_a_broken_block_leaves_the_other_jobs(self):
        base = R.make_jobs(world(), TC.rp_cfg(), DAY, "ab12")
        for bad in ({"tow": 5}, {"levels": "x", "vip": {"leg_km": 3}}, {"per_day": [1]}, {"from": 5}):
            self.assertEqual(R.make_jobs(world(), cfg(**bad), DAY, "ab12")[:len(base)], base, bad)

    def test_wrong_values_fall_back_to_the_defaults(self):
        for bad in ({"tow": 5}, {"levels": "x", "vip": {"leg_km": 3}}, {"per_day": [1]}, {"changes": 7}, {"changes": [3]},
                    {"vip": {"stars_pct": [1], "time": None, "comfort": 1, "offices": [[1]]}}, {"daily_cap": "ten"},
                    {"treasure": {"clues": [2], "per_km": -5}}, {"level_pct": float("inf")}, {"levels": []}):
            c = cfg(**bad)
            self.assertEqual(N.settings(c, DAY), N.settings(cfg(), DAY), bad)
            self.assertEqual(trades(c), trades(), bad)
        w = TC.Career(cfg=cfg(tow=5, levels="x", changes=7))        # and the career's exports still come out
        self.assertEqual(w.rp(TC.A)["trades"]["tow"], {"n": 0, "level": 1, "next": 5})
        ec.export_doc(w.result(), w.c)
        self.assertEqual(N.settings(cfg(levels=[0, 2], vip={"per_km": 50}), DAY)["levels"], [0, 2])
        self.assertEqual(N.settings(cfg(vip={"per_km": 50}), DAY)["vip"]["per_km"], 50)

    def test_a_world_without_offices_or_baked_cells(self):
        self.assertEqual(N.make_jobs({"roads": [], "places": [], "pois": []}, cfg(), DAY), [])
        raw = json.load(open("eifel_world.json", encoding="utf-8"))
        raw.pop("game_cells")
        js = N.make_jobs(raw, cfg(), DAY, "x", routes=False)
        self.assertEqual({j["kind"] for j in js}, set(N.KINDS))

    def test_dated_changes(self):
        c = cfg(changes=[{"from": "2026-12-21", "tow": {"per_km": 50}, "per_day": {"vip": 0}}])
        self.assertEqual(N.settings(c, DAY)["tow"]["per_km"], 95)
        self.assertEqual(N.settings(c, "2026-12-21")["tow"]["per_km"], 50)
        self.assertEqual(len(trades(c, day="2026-12-21")), 12)
        self.assertEqual(N.settings(R.rules(R.rules(c, DAY), "2026-12-21"))["tow"]["per_km"], 50)     # Rules re-dated


class LoadTest(unittest.TestCase):
    def test_the_career_loads_the_special_jobs_by_itself(self):
        """Without evo_newjobs evo_rp has none; the engine's first roleplay use brings them in."""
        with mock.patch.object(R, "NJ", None), mock.patch.dict("sys.modules"), mock.patch.dict(ec._RP_MODS, clear=True):
            sys.modules.pop("evo_newjobs")
            self.assertIsNone(R.parse_job_id(trades_id := "nj1-20261220-tow-01-abcd"))
            self.assertIs(ec._rp_mod(), R)
            self.assertEqual(R.NJ.PREFIX, N.PREFIX)
            self.assertEqual(R.parse_job_id(trades_id)["kind"], "tow")
        self.assertIs(R.NJ, N)


class PayTest(unittest.TestCase):
    def test_never_better_than_a_day_taxi(self):
        """Best case of every trade (5 stars, fast, top level, full chain) against the taxi's best case by day, per km:
        the paid clock of a special job also covers more stops per km than a taxi ride."""
        c = cfg()
        r = R.rules(c, DAY)
        t = r["jobs"]["taxi"]
        taxi = t["per_km"] * (1 + (max(t["stars_pct"]) + r["jobs"]["time_bonus"]["bonus_pct"] + r["jobs"]["chain"]["max_pct"]) / 100)
        for j in trades(c):
            best = {"secs": 1, "stars": 5 if j["kind"] in N.RATED else None, "chain": 99, "trade_done": 999}
            pay = R.pay_for(j, best, c)
            self.assertLess(pay / j["route_km"], taxi * 0.9, j["title"])
            self.assertGreater(j["base_pay"] / j["route_km"], t["per_km"] * 0.7)     # and worth doing
        rich = cfg(tow={"per_km": 5000})
        self.assertAlmostEqual(trades(rich, kind="tow")[0]["base_pay"], trades(rich, kind="tow")[0]["route_km"] * t["per_km"], delta=1)

    def test_no_trade_beats_the_day_taxi_per_hour(self):
        """One trade after the other, always the nearest open job, all bonuses, 60 km/h average, the drive to the next
        start included (straight line x 1.5): a full evening of any special job pays less than day taxi rides."""
        c, sums = cfg(), {}
        for d in range(10, 18):
            js = [j for j in R.make_jobs(world(), c, f"2026-12-{d}", f"k{d}") if not j["night"]]
            for kind in ("taxi",) + N.KINDS:
                left, pos = [j for j in js if j["kind"] == kind], None
                while left:
                    far = lambda j: 0 if pos is None else R._dist(pos["x"], pos["z"], j["pickup"]["x"], j["pickup"]["z"])  # noqa: E731
                    j = min(left, key=far)
                    left.remove(j)
                    secs = j["route_km"] * 60 + 15 * len(j["drops"])
                    pay = R.pay_for(j, {"secs": secs, "stars": None if kind == "parcel" else 5, "chain": 5, "trade_done": 99}, c)
                    q = sums.setdefault(kind, [0, 0.0])
                    q[0], q[1] = q[0] + pay, q[1] + secs + far(j) * 1.5 / 1000 * 60 + 15
                    pos = j["drops"][-1]
        hour = {k: p / s * 3600 for k, (p, s) in sums.items()}
        self.assertEqual(max(hour, key=hour.get), "taxi", hour)

    def test_parts_and_levels(self):
        c, s = cfg(), N.settings(cfg(), DAY)
        self.assertEqual([N.level_of(n, s) for n in (0, 4, 5, 15, 30, 50, 500)],
                         [(1, 5), (1, 5), (2, 15), (3, 30), (4, 50), (5, None), (5, None)])
        j = trades(kind="parcel")[0]
        bd = R.pay_breakdown(j, {"secs": int(j["time_limit_s"] * .7), "chain": 2, "trade_done": 15}, c)
        self.assertEqual(bd["pcts"], {"time": 15, "stars": 0, "chain": 10, "convoy": 0, "level": 4})
        self.assertEqual(bd["total"], bd["base"] + bd["time_bonus"] + bd["chain"] + bd["level"])
        self.assertEqual(R.pay_for(j, {"status": "failed", "secs": 100}, c), 0)
        v = trades(kind="vip")[0]
        self.assertLess(R.pay_for(v, {"secs": 900, "stars": 1}, c), R.pay_for(v, {"secs": 900, "stars": 5}, c))

    def test_checks(self):
        c = cfg()
        for j in trades(c):
            st = 5 if j["kind"] in N.RATED else None
            ok = {"secs": int(j["time_limit_s"] * .95), "km": j["route_km"], "stars": st, "events": 0}
            self.assertEqual(R.check_result(j, ok, c), (True, ""), j["title"])
            top = N.settings(c, DAY)[j["kind"]]["max_avg_kmh"]
            self.assertIn("too fast", R.check_result(j, dict(ok, secs=int(j["route_km"] / (top + 5) * 3600)), c)[1])
            for bad in ({"secs": j["time_limit_s"] + 40}, {"km": j["route_km"] * .5}, {"km": j["route_km"] * 7 + 6},
                        {"events": -1}, {"stars": 3 if st is None else None}, {"stars": 6}, {"stars": True}):
                self.assertFalse(R.check_result(j, dict(ok, **bad), c)[0], (j["kind"], bad))
        lesson = trades(kind="lesson")[0]
        res = {"secs": int(lesson["time_limit_s"] * .95), "km": lesson["route_km"], "events": 4}
        self.assertFalse(R.check_result(lesson, dict(res, stars=5), c)[0])
        self.assertTrue(R.check_result(lesson, dict(res, stars=2), c)[0])


class RunTest(unittest.TestCase):
    def shortest(self, kind):
        return min((j for d in range(20, 28) for j in trades(day=f"2026-12-{d}", kind=kind)), key=lambda j: j["route_km"])

    def test_every_trade_from_start_to_done(self):
        for kind in N.KINDS:
            job = self.shortest(kind)
            run = N.run_for(job, cfg(), t0=990.0, world=None)
            evs, _t = drive(run)
            names = [e["ev"] for e in evs]
            self.assertEqual((run.state, names.count("picked_up"), names.count("dropped")), ("done", 1, len(job["drops"])),
                             (kind, run.reason, names[-5:]))
            p = R.job_action(job, run.result())
            self.assertEqual(EA._rp_validate("rp_job", p)["job_id"], job["id"])
            self.assertEqual(R.check_result(job, p, cfg()), (True, ""))
            self.assertEqual(p["stars"] is None, kind == "parcel")
        self.assertIs(type(N.run_for(R.make_jobs(world(), cfg(), DAY, "a")[0], cfg())), R.JobRun)

    def test_care_counts_only_with_the_load_on(self):
        job = self.shortest("tow")
        got = []
        for nxt, jerk in ((2, False), (2, True), (1, True)):            # with the car on: smooth, rough; empty truck: rough
            run = N.run_for(job, cfg(), t0=0.0)
            run.next, run.t_pick, run.state = nxt, 0.0, "goto_drop"
            x, v = 5000.0, 0.0
            for i in range(1, 400):
                v = min(16.0, v + 0.8) if not (jerk and i % 60 < 4) else max(0.0, v - 4.0)       # m/s per half second
                x += v * .5
                run.feed(i * .5, x, 0.0, v * 3.6, 0.0)
            got.append(run.stars())
        self.assertEqual((got[0], got[2]), (5, 5), got)
        self.assertLess(got[1], 4)
        run = N.run_for(job, cfg(), t0=0.0)
        self.assertFalse(run.taxi)
        run.next = 1
        self.assertFalse(run.taxi)                                       # still an empty truck
        run.next = 2
        self.assertTrue(run.taxi)

    def test_towing_has_its_own_speed_limit(self):
        class Fast:
            def limit_at(self, x, z, h):
                return 130
        run = N.run_for(self.shortest("tow"), cfg(), t0=0.0, world=Fast())
        run.next, run.t_pick, run.state = 2, 0.0, "goto_drop"
        out = []
        for i in range(12):
            out += run.feed(1 + i * .5, 5000.0 + i * 15.3, 0.0, 110.0, 0.0)
        self.assertEqual([(e["ev"], e["limit"]) for e in out if e["ev"] == "speeding"], [("speeding", 80)])

    def test_too_fast_ends_as_failed_not_as_a_refused_claim(self):
        job = max(trades(kind="lesson"), key=lambda j: j["route_km"])
        run = N.run_for(job, cfg(), t0=990.0)
        evs, _t = drive(run, 140.0, hold=3.0)
        self.assertEqual((run.state, run.reason), ("failed", "driven too fast for this job"))
        self.assertNotIn("done", [e["ev"] for e in evs])

    def test_treasure_hides_the_place_until_the_second_hint(self):
        job = self.shortest("treasure")
        run = N.run_for(job, cfg(), t0=0.0)
        self.assertEqual((run.hidden(), run.hint(1.0)), (False, []))       # the office is no secret
        p = job["pickup"]
        for i in range(9):
            run.feed(i * .5, p["x"], p["z"], 0.0)
        self.assertTrue(run.hidden())
        self.assertEqual(run.stars(), 5)
        self.assertEqual(run.hint(10.0), [{"ev": "hint", "n": 1}])
        self.assertTrue(run.hidden())
        self.assertIn(job["drops"][0]["village"], N.hint_text(run))
        run.hint(11.0)
        self.assertEqual((run.hidden(), run.stars(), run.hint(12.0)), (False, 3, []))
        auto = N.run_for(job, cfg(), t0=0.0)
        for i in range(9):
            auto.feed(i * .5, p["x"], p["z"], 0.0)
        got = [(t, e["n"]) for t in range(5, 700) for e in auto.feed(float(t), p["x"] + 200, p["z"], 0.0) if e["ev"] == "hint"]
        self.assertEqual([n for _t, n in got], [1, 2])
        self.assertTrue(240 < got[0][0] < 250 and 540 < got[1][0] < 550, got)

    def test_the_map_never_marks_a_later_hiding_place(self):
        core, _s, clock, _w = AppTest.core(self)
        job = next(j for j in core.board if j["kind"] == "treasure")
        core.job, core.run = job, N.run_for(job, core.rules, t0=clock.t)
        self.assertEqual([m[3] for m in core.job_view(clock.t)["stops"]], [0])         # on the way to the office
        core.run.next, core.run.t_pick, core.run.state = 1, clock.t, "goto_drop"
        self.assertEqual(core.job_view(clock.t)["stops"], [])
        core.run.hint_n = 2
        self.assertEqual([m[3] for m in core.job_view(clock.t)["stops"]], [1])

    def test_clues_never_name_the_place(self):
        for d in range(20, 28):
            for j in trades(day=f"2026-12-{d}", kind="treasure"):
                for i, s in enumerate(j["drops"], 1):
                    c = N.clue(j, i)
                    self.assertNotIn(s["village"], c)
                    self.assertNotIn(s["label"], c + j["title"] + N.stops_line(j) + j["line"])
        j = {"pickup": {"x": 0, "z": 0}, "drops": [{"x": 0, "z": -3000, "kind": "florist"}]}
        self.assertEqual(N.clue(j, 1), "Flowers all year. About 3 km to the north.")      # z grows to the south


class CareerTest(unittest.TestCase):
    def jobs(self, w, kind=None):
        return [j for j in w.jobs(TC.A) if j.get("trade") and kind in (None, j["kind"])]

    def pay(self, w, job, frac=.8, stars=None):
        return w.drive(job, frac=frac, stars=stars if job["kind"] in N.RATED else None)

    def test_paid_once_by_the_career(self):
        w = TC.Career(cfg=cfg())
        for kind in N.KINDS:
            job = self.jobs(w, kind)[0]
            before = w.money(TC.A)
            p = dict(self.pay(w, job, stars=4), pay=999999)
            msg = w.act(TC.A, "rp_job", p, dt=5400)
            e = w.entries[-1]
            self.assertEqual(e["pay"], R.pay_for(job, p, w.c), kind)      # 90 min apart: no chain
            self.assertEqual((e["kind"], w.money(TC.A) - before), (kind, e["pay"]))
            self.assertIn(job["title"], msg)
            self.assertIn("you already did that job", w.refused(TC.A, "rp_job", p))
        rp = w.rp(TC.A)
        self.assertEqual([rp["trades"][k]["n"] for k in N.KINDS], [1] * 5)
        self.assertEqual((rp["trades"]["today"], rp["trades"]["cap"]), (5, 10))
        self.assertEqual(rp["jobs"]["total"], 5)

    def test_refusals(self):
        w = TC.Career(cfg=cfg())
        job = self.jobs(w, "tow")[0]
        self.assertIn("needs 1-5 stars", w.refused(TC.A, "rp_job", self.pay(w, job)))
        self.assertIn("too fast", w.refused(TC.A, "rp_job", dict(self.pay(w, job, stars=5), secs=int(job["route_km"] / 120 * 3600))))
        self.assertIn("not on your board", w.refused(TC.B, "rp_job", self.pay(w, job, stars=5)))
        p = dict(self.pay(w, job, stars=5), site={"at": int(w.t), "km": 0.1, "secs": 10})
        self.assertIn("the app sent", w.refused(TC.A, "rp_job", p))
        w.c["newjobs"] = {"enabled": False}
        self.assertIn("not on your board", w.refused(TC.A, "rp_job", self.pay(w, job, stars=5)))

    def test_daily_cap_and_level(self):
        w = TC.Career(cfg=cfg(daily_cap=2, levels=[0, 1, 2]))
        a, b, c = self.jobs(w, "parcel")
        self.assertIn("Urgent parcel level 2 reached", w.act(TC.A, "rp_job", self.pay(w, a), dt=3600))
        w.act(TC.A, "rp_job", self.pay(w, b), dt=3600)
        self.assertIn("level 2 ", w.entries[-1]["note"])
        self.assertEqual(w.entries[-1]["pay"], R.pay_for(b, dict(self.pay(w, b), trade_done=1), w.c))
        self.assertIn("2 paid special jobs today", w.act(TC.A, "rp_job", self.pay(w, c), dt=3600))
        self.assertEqual(w.entries[-1]["pay"], 0)
        d = w.jobs(TC.A, "delivery")[0]
        w.act(TC.A, "rp_job", w.drive(d), dt=3600)
        self.assertGreater(w.entries[-1]["pay"], 0)                        # other jobs still pay

    def test_over_the_special_cap_there_is_no_xp_either(self):
        w = TC.Career(cfg=cfg(daily_cap=1))
        w.c["progress"] = {"start": "2026-12-01"}
        a, b, _c = self.jobs(w, "parcel")
        w.act(TC.A, "rp_job", self.pay(w, a), dt=3600)
        self.assertNotIn("nj_cap", w.entries[-1])
        w.act(TC.A, "rp_job", self.pay(w, b), dt=3600)
        self.assertIs(w.entries[-1]["nj_cap"], True)
        asked, fold = [], ec._mod62("evo_progress").Fold               # who gets XP for a job
        real = fold.xp_for

        def xp_for(self, what, day):
            asked.append(what)
            return real(self, what, day)
        with mock.patch.object(fold, "xp_for", xp_for):
            w.result()
        self.assertEqual(asked.count("job"), 1, asked)

    def test_the_fold_keeps_its_money_when_switched_off_later(self):
        w = TC.Career(cfg=cfg())
        w.act(TC.A, "rp_job", self.pay(w, self.jobs(w, "vip")[0], stars=5), dt=3600)
        money = w.money(TC.A)
        w.c["newjobs"] = dict(ON, vip={"per_km": 1})
        self.assertEqual(w.money(TC.A), money)
        w.c.pop("newjobs")
        self.assertEqual(w.money(TC.A), money)
        self.assertNotIn("trades", w.rp(TC.A))

    def test_off_exports_have_nothing_of_it(self):
        out = []
        for c in (TC.rp_cfg(), dict(TC.rp_cfg(), newjobs={"enabled": False})):
            w = TC.Career(cfg=c)
            r = w.result()
            a, b = ec.export_doc(r, c), ec.private_doc(r, c)
            for doc in (a, b):
                doc.pop("updated", None)
            out.append(json.dumps([a, b], sort_keys=True, default=str))
        self.assertEqual(*out)
        self.assertNotIn("newjobs", out[0])


class AppTest(unittest.TestCase):
    def core(self, mine=None):
        """The app fed with what the career really exports."""
        c = cfg()
        w = TC.Career(cfg=c)
        blk = ec.private_doc(w.result(), c)["shop"]["roleplay"]
        self.assertEqual(blk["newjobs"]["vip"]["per_km"], 95)
        core, sent, clock = TA.make_core(with_world=False)
        core.set_world(world(), ec.rp_counted(c), "test")
        core.update_me({"known": True, "features": {"roleplay": {"enabled": True, "rules": json.loads(json.dumps(blk))}},
                        "private": {"money": 5000, "roleplay": mine or {}}})
        core.driver_key = "ab12"
        core.refresh_board()
        core._drain()
        return core, sent, clock, w

    def test_same_board_as_the_career(self):
        core, _s, _c, w = self.core()
        self.assertEqual(core.board, R.make_jobs(world(), w.c, DAY, "ab12"))
        self.assertEqual(sum(1 for j in core.board if j.get("trade")), 15)

    def play(self, core, clock, job, check=None):
        self.assertEqual(core.accept(job["id"], clock.t), (True, ""))
        p = job["pickup"]
        f = TA.Feeder(core, clock, p["x"] - 40, p["z"])
        f.to(p["x"], p["z"], 20.0)
        f.stop(5.0)
        self.assertEqual(core.run.next, 1)
        for leg in path_of(job):
            if check:
                check(core)
            f.path(list(walk(leg, 40.0)), 45.0)
            if check and core.run is not None:
                check(core)
            f.stop(5.0)

    def test_every_trade_in_the_app(self):
        core, sent, clock, w = self.core()
        seen, said, toast = set(), [], core.toast
        core.toast = lambda kind, text, *a, **kw: (said.append(text), toast(kind, text, *a, **kw))
        for kind in N.KINDS:
            job = min((j for j in core.board if j["kind"] == kind), key=lambda j: j["route_km"])
            stages = []

            def check(co, kind=kind, job=job, stages=stages):
                body = co.pos_body(clock.t)[0] if hasattr(co, "pos_body") else None
                v = co.job_view(clock.t)
                seen.update((v["head"], v["main"], v["info"], v["prompt"] or ""))
                stages.append(v["head"])
                if N.hidden(co.run):
                    st = co.run.stops[co.run.next]
                    self.assertIsNone(co.target())
                    self.assertEqual(v["stops"], [])
                    self.assertNotIn(st["label"], json.dumps([v, N.where(co.run)], ensure_ascii=False))
                    if body:
                        self.assertIsNone(body["job"]["to"])
                elif body:
                    self.assertEqual(body["job"]["id"], job["id"])
                    self.assertRegex(body["job"]["stage"], TA.JOB_STAGE_RE)
            self.play(core, clock, job, check)
            self.assertIsNone(core.run, (kind, list(core.toasts)[-3:]))
            act, p, _label = sent[-1]
            self.assertEqual((act, p["job_id"]), ("rp_job", job["id"]), list(core.toasts)[-3:])
            self.assertEqual(R.check_result(job, p, w.c), (True, ""))
            self.assertIn(f"STOP 1 OF {len(job['drops'])}", stages[0])
            seen.update(said)
        I.load({"exact": {**{k: v for k, v in N.ES.items() if "{" not in k}, **evo_i18n_es.TABLE["exact"]},
                "templates": {**{k: v for k, v in N.ES.items() if "{" in k}, **evo_i18n_es.TABLE["templates"]}})
        I.LANG = "es"
        try:
            english = re.compile(r"\b(the|your|you|and|with|under|drive|next|stop|of|about|left|hold|to)\b", re.I)
            bad = sorted((t, I.tr(t)) for t in seen if english.search(I.tr(t)))
        finally:
            I.LANG = "en"
            I.load(evo_i18n_es.TABLE)
        self.assertEqual(bad, [])

    def test_the_lesson_story_goes_on(self):
        self.assertEqual([N.lesson_part(n)[0::2] for n in (0, 4, 5, 9, 10)],
                         [("Lotte", 1), ("Lotte", 5), ("Emil", 1), ("Emil", 5), ("Lotte", 1)])
        core, _s, clock, _w = self.core(mine={"trades": {"lesson": {"n": 6, "level": 2}}})
        job = min((j for j in core.board if j["kind"] == "lesson"), key=lambda j: j["route_km"])
        said, toast = [], core.toast
        core.toast = lambda kind, text, *a, **kw: (said.append(text), toast(kind, text, *a, **kw))
        self.play(core, clock, job)
        said = " ".join(said)
        self.assertIn("Lesson 2 with Emil", said)
        self.assertEqual(N.done_n(core.mine, "lesson"), 6)
        for junk in (None, [], {"trades": 3}, {"trades": {"lesson": "x"}}, {"trades": {"lesson": {"n": "a"}}}):
            self.assertEqual(N.done_n(junk, "lesson"), 0)

    def test_pages_fit(self):
        try:
            root = TA.tk_root()
        except Exception as e:
            self.skipTest(f"no Tk: {e}")
        saved = (dict(TA.ed.MENU_SCREENS), dict(TA.ed.MENU_ART))
        try:
            core0, _s, _c, _w = self.core()
            for lang in ("en", "es"):
                clock = TA.Clock()
                mode, mnet = TA.demo_menu(root, clock)
                rp = TA.rp_mode(mode, mnet, clock)
                rp.tick(clock.t)
                co = rp.core
                co.world, co.rules, co.board = core0.world, core0.rules, core0.board
                co.board_wanted = lambda: None
                co.refresh_board = lambda: None
                texts = []
                I.load({"exact": {**evo_i18n_es.TABLE["exact"], **{k: v for k, v in N.ES.items() if "{" not in k}},
                        "templates": {**evo_i18n_es.TABLE["templates"], **{k: v for k, v in N.ES.items() if "{" in k}}})
                I.LANG = lang
                mode.nav.tab["rp_jobs"] = "trades"

                def drawn():
                    mode._data_key = None
                    mode.ui.render()
                    cv, S = mode.ui.cv, mode.ui.S
                    out = []
                    for i in cv.find_all():
                        if cv.type(i) == "text":
                            out.append(cv.itemcget(i, "text"))
                            b = cv.bbox(i)
                            if b and b[0] / S > TA.ed.MENU_RAIL:
                                self.assertLessEqual(b[2] / S, mode.ui.CX + mode.ui.CW + 6, out[-1])
                    self.assertFalse([t for t in out if "could not be drawn" in t], out)
                    return out
                mode.go("rp_jobs")
                for pg in range(3):
                    mode.nav.page["rp_jobs:trades"] = pg
                    texts += drawn()
                chips = "Special jobs" if lang == "en" else "Especiales"
                self.assertTrue([t for t in texts if chips.upper() in t.upper()], texts[:60])
                self.assertTrue([t for t in texts if ("level 1" if lang == "en" else "nivel 1") in t.lower()])
                job = next(j for j in co.board if j["kind"] == "treasure")
                co.away = False
                co.job, co.run = job, N.run_for(job, co.rules, t0=clock.t)
                co.run.next, co.run.t_pick, co.run.state = 1, clock.t, "goto_drop"
                texts = drawn()
                self.assertTrue([t for t in texts if t.upper().startswith("HINT" if lang == "en" else "PISTA")], texts)
                self.assertFalse([t for t in texts if t == job["drops"][0]["label"]])
        finally:
            I.LANG = "en"
            I.load(evo_i18n_es.TABLE)
            for d, s in zip((TA.ed.MENU_SCREENS, TA.ed.MENU_ART), saved):
                d.clear()
                d.update(s)


class HudTest(unittest.TestCase):
    def test_every_trade_fits_the_hud(self):
        """The HUD on 1280x720 and 1920x1080, English and Spanish: the whole text of each step, never cut."""
        try:
            root = TA.tk_root()
        except Exception as e:
            self.skipTest(f"no Tk: {e}")
        core, _s, clock, _w = AppTest.core(self)
        cut = []
        try:
            for lang in ("en", "es"):
                I.load({"exact": {**{k: v for k, v in N.ES.items() if "{" not in k}, **evo_i18n_es.TABLE["exact"]},
                        "templates": {**{k: v for k, v in N.ES.items() if "{" in k}, **evo_i18n_es.TABLE["templates"]}})
                I.LANG = lang
                for screen in ((1280, 720), (1920, 1080)):
                    hud = A.RPHud(root, core, TA.cfg(), TA.ed, None, screen=screen)
                    for job in [j for j in core.board if j.get("trade")]:
                        core.job, core.run = job, N.run_for(job, core.rules, t0=clock.t)
                        s = job["pickup"]
                        core.feed(TA.sample(clock.t, s["x"] + 300, s["z"], 0.0), True)
                        for step in range(len(job["drops"]) + 1):
                            run = core.run
                            run.next = step
                            if step:
                                run.t_pick, run.state = clock.t, "goto_drop"
                            for hint in (0, 1, 2) if job["kind"] == "treasure" and step else (0,):
                                run.hint_n = hint
                                hud._panel = None
                                hud.render(clock.t)
                                texts = [hud.cv.itemcget(i, "text") for i in hud.cv.find_all() if hud.cv.type(i) == "text"]
                                want = I.tr(core.job_view(clock.t)["main"]).split()
                                if " ".join(want) not in " ".join(" ".join(texts).split()):
                                    cut.append((lang, screen[0], " ".join(want), texts))
                    hud.destroy()
        finally:
            core.job = core.run = None
            I.LANG = "en"
            I.load(evo_i18n_es.TABLE)
        self.assertEqual(cut[:3], [], len(cut))


class SpanishTest(unittest.TestCase):
    def setUp(self):
        t = evo_i18n_es.TABLE
        clash = {k for k in N.ES if (t["exact"].get(k) or t["templates"].get(k) or N.ES[k]) != N.ES[k]}
        self.assertEqual(clash, set())                                  # never another word for a text that has one
        I.load({"exact": {**{k: v for k, v in N.ES.items() if "{" not in k}, **t["exact"]},
                "templates": {**{k: v for k, v in N.ES.items() if "{" in k}, **t["templates"]}})
        I.LANG = "es"

    def tearDown(self):
        I.LANG = "en"
        I.load(evo_i18n_es.TABLE)

    def test_every_fixed_text_has_spanish(self):
        ph = re.compile(r"\{\d\}")
        for en, es in N.ES.items():
            self.assertEqual(sorted(ph.findall(en)), sorted(ph.findall(es)), en)
        fixed = [x for v in N.LINES.values() for x in v] + list(N.RIDDLES.values()) + list(N.WAYS) + list(N.WORDS.values()) + \
            [x for v in N.HARSH.values() for x in v] + list(N.SPEEDING.values()) + [N.STORY_WEAK] + \
            [x for _w, parts in N.STORY for p in parts for x in p] + list(N.OFFICE.values())
        self.assertEqual([x for x in fixed if x not in N.ES], [])

    def test_every_spoken_line_as_the_app_says_it(self):
        for who, parts in N.STORY:
            for a, b, c in parts:
                self.assertEqual(I.tr(f"Lesson 2 with {who}: \u201c{a}\u201d"), f"Clase 2 con {who}: \u00ab{N.ES[a]}\u00bb")
                for x in (b, c, N.STORY_WEAK):
                    self.assertEqual(I.tr(f"{who}: \u201c{x}\u201d"), f"{who}: \u00ab{N.ES[x]}\u00bb")
        for r in N.RIDDLES.values():
            for w in N.WAYS:
                es = f"{N.ES[r]} A unos 3 km {N.ES[w]}."
                self.assertEqual(I.tr(f"{r} About 3 km {w}."), es)
                self.assertEqual(I.tr(f"{r} About 3 km {w}. Hint: Adenau."), es + " Pista: Adenau.")
                self.assertEqual(I.tr(f"Clue 2 of 3: {r} About 3 km {w}."), "Pista 2 de 3: " + es)
                self.assertEqual(I.tr(f"Found it! Clue 2 of 3: {r} Less than 1 km {w}."),
                                 f"\u00a1Encontrado! Pista 2 de 3: {N.ES[r]} A menos de 1 km {N.ES[w]}.")

    def test_made_up_texts(self):
        for en, es in {
            "Clue 1 of 3: Flowers all year. About 3 km to the north.": "Pista 1 de 3: Flores todo el año. A unos 3 km al norte.",
            "Found it! Clue 2 of 3: Coffee and cake. Less than 1 km to the west.":
                "¡Encontrado! Pista 2 de 3: Café y tarta. A menos de 1 km al oeste.",
            "TOW TRUCK \u00b7 STOP 1 OF 2": "GRÚA \u00b7 PARADA 1 DE 2",
            "Lotte: \u201cNo cows. Good.\u201d": "Lotte: «Ni una vaca. Bien.»",
            "Treasure hunt: 3 clues": "Búsqueda del tesoro: 3 pistas",
            "The car on your right \u00b7 slow down and stop": "El coche a tu derecha \u00b7 frena y para",
            "Stop here (under 5 km/h for 3 s)": "Para aquí (menos de 5 km/h durante 3 s)",
            "4:05 left \u00b7 Hint: Adenau": "Quedan 4:05 \u00b7 Pista: Adenau",
            "Tow truck: Broken-down car near Adenau to Garage in Breidscheid": "Grúa: Coche averiado cerca de Adenau a Taller en Breidscheid",
        }.items():
            self.assertEqual(I.tr(en).lower(), es.lower())      # two features word "{0} left": the first letter may differ


if __name__ == "__main__":
    unittest.main()
