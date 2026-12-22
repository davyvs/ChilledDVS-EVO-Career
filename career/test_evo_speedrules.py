"""Tests for evo_speedrules (2026-12-21): the cruise switch in the engine, the app and the website, the road signs, the
stricter average checks and the honest camera list. Made-up drivers and worlds only."""
import json
import math
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_actions as ea            # noqa: E402
import evo_career as ec             # noqa: E402
import evo_rp as R                  # noqa: E402
import evo_rp_app as A              # noqa: E402
import evo_speedrules as SR         # noqa: E402
import evo_world as W               # noqa: E402
import test_evo_rp_app as TA        # noqa: E402
import test_evo_rp_career as TC     # noqa: E402

setUpModule, tearDownModule = TA.setUpModule, TA.tearDownModule
S1, S2 = list(TC.NAMES)[:2]
A_MENU_H = TA.ed.MENU_H


def career(**cruise):
    c = TC.Career()
    c.c["speed_rules"] = {"cruise": dict({"enabled": True}, **cruise)}
    return c


def spanish():
    """evo_i18n with this module's own texts in (on a branch without evo_i18n.add they are put in here)."""
    import evo_i18n
    import evo_i18n_es
    if not hasattr(evo_i18n, "add"):
        t = evo_i18n_es.TABLE
        evo_i18n.load({"exact": {**{k: v for k, v in SR.ES.items() if "{" not in k}, **t["exact"]},
                       "templates": {**{k: v for k, v in SR.ES.items() if "{" in k}, **t["templates"]}})
    return evo_i18n


def road(pts, sp, cls=3, **kw):
    return dict({"pts": pts, "sp": sp, "c": cls}, **kw)


class RulesTest(unittest.TestCase):
    def test_off_until_switched_on_and_dated(self):
        self.assertFalse(SR.cruise_rules(None)["enabled"])
        self.assertFalse(SR.cruise_rules({"cruise": {"enabled": "yes"}})["enabled"])
        blk = {"cruise": {"enabled": True, "from": "2026-12-22", "max_minutes": 1, "cooldown_s": "x"}}
        self.assertFalse(SR.cruise_rules(blk, ec._epoch("2026-12-21 23:59:59"))["enabled"])
        r = SR.cruise_rules(blk, ec._epoch("2026-12-22 00:00:00"))
        self.assertEqual((r["enabled"], r["max_minutes"], r["cooldown_s"]), (True, 10, 60))
        blk["cruise"]["from"] = "soon"
        self.assertFalse(SR.cruise_rules(blk, 1.8e9)["enabled"])
        self.assertIsNone(SR.rules_doc({}, 1.8e9))

    def test_windows(self):
        w = SR.Windows([("a", 100, True, 1800, 60, "d"), ("a", 1000, True, 1800, 60, "d"), ("a", 2000, False, 0, 60, "d"),
                        ("a", 2100, False, 0, 60, "d"), ("a", 5000, True, 600, 30, "d")])
        self.assertEqual(w.spans["a"], [[100, 2000, 2060], [5000, 5600, 5630]])
        self.assertEqual(w.days[("a", "d")], 5)
        self.assertTrue(w.job_blocked("a", 2029, 2500))
        self.assertFalse(w.job_blocked("a", 2030, 2500))                 # half of the minute is slack for the way there
        self.assertTrue(w.job_blocked("a", 50, 101))
        self.assertFalse(w.job_blocked("a", 50, 100))
        self.assertTrue(w.job_blocked("a", 1500, 9999))
        self.assertEqual([w.overlaps("a", *x) for x in ((0, 100), (0, 101), (1999, 2100), (2000, 5000), (2000, 9000))],
                         [False, True, True, False, True])
        self.assertEqual([bool(w.at("a", t)) for t in (99, 100, 1999, 2000, 5000, 5600)],
                         [False, True, True, False, True, False])
        self.assertIsNone(w.at("b", 150))


class EngineTest(unittest.TestCase):
    def test_action_shape(self):
        self.assertTrue(ea.is_rp("rp_cruise"))
        self.assertEqual(ea.validate("rp_cruise", {"on": True, "secs": 9})[1], {"on": True})
        with self.assertRaises(ValueError):
            ea.validate("rp_cruise", {"on": 1})

    def test_refused_while_the_server_has_it_off(self):
        c = TC.Career()
        self.assertIn("not allowed", c.refused(S1, "rp_cruise", {"on": True}))
        self.assertNotIn("speed_rules", ec.shop_doc_ext(c.c, c.result()).get("roleplay") or {})
        c = career()
        self.assertEqual(ec.shop_doc_ext(c.c, c.result())["roleplay"]["speed_rules"],
                         {"cruise": {"enabled": True, "cooldown_s": 60, "max_minutes": 30}})

    def run_row(self, c, sid, ms, aid):
        c.entries.append({"sig": f"run|x{aid}", "type": "run", "ts": ec.now_ts(c.t), "kind": "TIMEATTACK", "aid": aid,
                          "sid": sid, "driver": TC.NAMES[sid], "ms": ms})

    def test_routes_and_jobs_do_not_count_while_cruising(self):
        c = career()
        job = c.jobs(S1, "delivery")[0]
        m0 = c.money(S1)
        c.act(S1, "rp_cruise", {"on": True})
        c.tick(300)
        self.run_row(c, S1, 200000, "77")
        self.run_row(c, S2, 200000, "78")
        self.assertEqual(c.money(S1), m0)
        self.assertGreater(c.money(S2), m0)
        r = c.result()["people"][S1]
        self.assertEqual(r["finishes"], 1)
        self.assertIn("cruise was on", c.refused(S1, "rp_job", c.drive(job)))
        c.act(S1, "rp_cruise", {"on": False})
        self.assertIn("off already", c.refused(S1, "rp_cruise", {"on": False}))
        # the drive must start after the minute without jobs
        secs = c.drive(job)["secs"]
        self.assertIn("cruise was on", c.refused(S1, "rp_job", c.drive(job), dt=int(secs) - 40))         # 20 s after the switch
        c.tick(200)
        c.act(S1, "rp_job", c.drive(job))
        self.assertGreater(c.money(S1), m0)
        # a run that began before the end of the cruise and one after it
        c.tick(3600)
        self.run_row(c, S1, 100000, "79")
        self.assertEqual(c.result()["people"][S1]["finishes"], 2)

    def test_switches_that_waited_in_the_queue_count_from_when_they_were_queued(self):
        """Home was away for 40 minutes: "off" still finds its cruise, and the jobs after it are paid."""
        c = career()
        t0 = int(c.t)
        c.tick(2400)
        for on, at in ((True, t0), (False, t0 + 600)):
            res = c.result()
            entry, _msg = ec.check_action(res, c.c, S1, "rp_cruise", {"on": on, "at": at}, c.t)
            c.entries.append(dict(entry, ref=f"box|x{at}|{at}"))
        self.assertEqual(c.result()["cruise"].spans[S1], [[t0, t0 + 600, t0 + 660]])
        with self.assertRaisesRegex(ValueError, "cruise was on"):
            ec.check_action(c.result(), c.c, S1, "rp_course", {"secs": 300, "events": 0, "at": t0 + 300}, c.t)

    def test_the_app_cannot_say_when(self):
        self.assertEqual(ea.validate("rp_cruise", {"on": False, "at": 5})[1], {"on": False})
        self.assertNotIn("at", ea.validate("rp_course", {"secs": 300, "events": 0, "at": 5})[1])

    def test_it_ends_by_itself(self):
        c = career(max_minutes=10)
        c.act(S1, "rp_cruise", {"on": True})
        c.tick(599)
        self.assertIsNotNone(c.result()["cruise"].at(S1, c.t))
        c.tick(2)
        self.assertIsNone(c.result()["cruise"].at(S1, c.t))

    def test_a_fine_from_just_before_still_counts_and_wanted_drivers_cannot(self):
        c = career()
        cam = R.active_cameras(c.world(), c.c)[0]
        hit = {"cam_id": str(cam["id"]), "kind": "fixed", "speed": cam["limit"] + 60.0, "limit": cam["limit"]}
        c.act(S1, "rp_fine", hit)
        self.assertIn("wanted", c.refused(S1, "rp_cruise", {"on": True}))
        c.act(S2, "rp_cruise", {"on": True})
        m0 = c.money(S2)
        c.act(S2, "rp_fine", hit, dt=2)
        self.assertLess(c.money(S2), m0)

    def test_daily_cap(self):
        c = career(per_day=2)
        c.act(S1, "rp_cruise", {"on": True})
        c.act(S1, "rp_cruise", {"on": False})
        self.assertIn("enough", c.refused(S1, "rp_cruise", {"on": True}))

    def test_a_race_started_while_cruising_is_folded_without_that_driver(self):
        w = SR.Windows([(S1, 1000, True, 1800, 60, "d")])
        e = {"type": "race", "players": [{"sid": S1, "pos": 1}, {"sid": S2, "pos": 2}]}
        out = w.strip(e, 1500, 1200)
        self.assertEqual([p["sid"] for p in out["players"]], [None, S2])
        self.assertEqual(e["players"][0]["sid"], S1)                     # the ledger row itself never changes
        self.assertIs(w.strip(e, 1500, 900), e)                          # switched on during the race: it counts
        self.assertIsNone(w.strip({"type": "drag", "sid": S1}, 1500, 1500))
        self.assertIsNotNone(w.strip({"type": "drag", "sid": S2}, 1500, 1500))

    def test_a_race_through_the_engine(self):
        c = career()
        c.act(S1, "rp_cruise", {"on": True})
        c.tick(120)
        before = c.result()["people"]
        players = [{"sid": s, "driver": TC.NAMES[s], "ms": 60000 + n, "pos": n + 1} for n, s in enumerate((S1, S2))]
        c.entries.append({"sig": "race|1", "type": "race", "ts": ec.now_ts(c.t), "rid": "r1", "kind": "RACE",
                          "start": ec.now_ts(c.t - 60), "players": players})
        after = c.result()["people"]
        self.assertEqual(after[S1]["races"], before[S1]["races"])
        self.assertEqual(after[S1]["money"], before[S1]["money"])

    def test_nobody_cruising_folds_the_same(self):
        a, b = TC.Career(), career()
        for c in (a, b):
            c.act(S1, "rp_job", c.drive(c.jobs(S1, "delivery")[0]))
        self.assertIsNone(b.result()["cruise"])
        self.assertEqual({s: (p["money"], p["xp"]) for s, p in a.result()["people"].items()},
                         {s: (p["money"], p["xp"]) for s, p in b.result()["people"].items()})


class AverageTest(unittest.TestCase):
    """The stretch runs from (0, 0) to (2000, 0) on one straight road."""

    def setUp(self):
        w = W.make_test_world([road([(x, 0) for x in range(-1000, 3001, 100)], 100, 2)])
        self.cw = R.CameraWatch(w, {"enabled": True, "cameras": {"enabled": True}})
        self.cw.on = True
        self.cw.sections = [{"id": "A1", "name": "B 1", "limit": 100, "length_m": 2000.0,
                             "pts": [(x, 0.0) for x in range(0, 2001, 100)]}]

    def drive(self, x0, x1, kmh, t=0.0, z=0.0):
        out, step = [], kmh / 3.6 * 0.5 * (1 if x1 > x0 else -1)
        n = int(abs(x1 - x0) / abs(step))
        for i in range(n + 1):
            out += self.cw.feed(t + i * 0.5, x0 + i * step, z, kmh, 0.0 if step > 0 else math.pi)
        return out, t + n * 0.5

    def test_both_directions_from_end_to_end(self):
        for a, b in ((-100, 2100), (2100, -100)):
            self.cw.reset()
            out, _t = self.drive(a, b, 130)
            self.assertEqual([(e["kind"], round(e["speed"])) for e in out], [("average", 130)])
            self.cw.reset()
            self.assertEqual(self.drive(a, b, 104)[0], [])

    def test_joining_halfway_never_starts_one(self):
        out, t = self.drive(1000, 2100, 130)
        self.assertEqual(out, [])
        self.assertEqual(self.cw.average_status(t), [])

    def test_out_through_the_entrance_ends_it(self):
        """In, round, out again and in at the far end: the drive from there is a check of its own."""
        _o, t = self.drive(-100, 300, 90)
        _o, t = self.drive(300, -100, 90, t + 1)
        self.assertEqual(self.cw.average_status(t), [])
        self.cw._prev = None
        out, _t = self.drive(2100, -100, 130, t + 60)
        self.assertEqual([round(e["speed"]) for e in out], [130])

    def test_status_says_how_far(self):
        _out, t = self.drive(-100, 500, 90)
        s = self.cw.average_status(t)[0]
        self.assertAlmostEqual(s["left_m"], 1500, delta=30)
        self.assertAlmostEqual(s["avg_kmh"], 90, delta=2)


class SignsTest(unittest.TestCase):
    def test_the_next_limit_and_village_along_the_road(self):
        w = W.make_test_world([road([(0, 0), (500, 0)], 100, 2, n=[1, 2], ref="B 1"),
                               road([(500, 0), (900, 0)], 50, 2, n=[2, 3], ref="B 1"),
                               road([(500, 0), (500, 400)], 30, 5, n=[2, 4])],
                              places=[{"name": "Testdorf", "kind": "village", "x": 800, "z": 50}])
        ra = SR.RoadAhead(w)
        a = ra.look(200, 0, 0.0)
        self.assertEqual((a["limit"], a["dist"], a["village"], a["here"]), (50, 300, "Testdorf", None))
        self.assertIsNone(ra.look(200, 0, math.pi)["limit"])             # the other way: nothing ahead
        self.assertEqual(ra.look(700, 0, 0.0)["here"], "Testdorf")
        self.assertEqual(ra.look(700, 0, math.pi)["limit"], 100)
        self.assertIsNone(ra.look(5000, 5000, 0.0)["limit"])

    def test_a_fork_says_nothing_but_the_route_knows(self):
        w = W.make_test_world([road([(0, 0), (300, 0)], 100, 3, n=[1, 2]),
                               road([(300, 0), (700, 100)], 50, 3, n=[2, 3]),
                               road([(300, 0), (700, -100)], 70, 3, n=[2, 4])])
        ra = SR.RoadAhead(w)
        self.assertIsNone(ra.look(100, 0, 0.0)["limit"])
        self.assertEqual(ra.look(100, 0, 0.0, [(0, 0), (300, 0), (700, 100)], 0)["limit"], 50)
        self.assertEqual(ra.look(100, 0, 0.0, [(0, 0), (300, 0), (700, -100)], 0)["limit"], 70)

    def test_oneway_is_not_entered_backwards(self):
        w = W.make_test_world([road([(0, 0), (300, 0)], 100, 3, n=[1, 2]),
                               road([(700, 0), (300, 0)], 50, 3, n=[3, 2], ow=1)])
        self.assertIsNone(SR.RoadAhead(w).look(100, 0, 0.0)["limit"])


class AppTest(unittest.TestCase):
    def core(self, **kw):
        core, sent, clock = TA.make_core(**kw)
        core.rules_block = {"enabled": True, **{p: {"enabled": True} for p in A.PARTS},
                            "speed_rules": {"cruise": {"enabled": True, "cooldown_s": 60, "max_minutes": 30}}}
        core._set_rules()
        cam = core.cam_list[0]
        f = TA.Feeder(core, clock, cam["x"] - 200 * cam["dir"][0], cam["z"] - 200 * cam["dir"][1])
        return core, sent, clock, f, cam

    def test_no_fines_no_jobs_no_squares_while_on(self):
        core, sent, clock, f, cam = self.core()
        self.assertEqual(core.rules_src, "website")
        self.assertEqual(core.cruise.set(core, True, clock.t), (True, ""))
        self.assertEqual(sent[-1][:2], ("rp_cruise", {"on": True}))
        core.cells.pending = []
        f.to(cam["x"] + 100 * cam["dir"][0], cam["z"] + 100 * cam["dir"][1], 150)
        self.assertEqual([s for s in sent if s[0] == "rp_fine"], [])
        self.assertEqual((core.fines, core.cells.pending, core.cam_ahead), ([], [], None))
        self.assertIn("cruise is on", core.accept("x")[1])
        self.assertIn("cruise is on", core.start_course()[1])
        self.assertIn("cruise is on", core.set_duty(True)[1])
        body = core.pos_body()[0]
        self.assertEqual((body["cruise"], body["rules"], body["job"], body["duty"]), (True, False, None, False))
        self.assertIsNotNone(body["fuel_pct"])
        self.assertEqual(core.status_line()[1], "Cruise is on: no jobs, no pay, no camera fines")
        core.cruise.set(core, False, clock.t)
        self.assertEqual(sent[-1][:2], ("rp_cruise", {"on": False}))
        self.assertIn("jobs again in 60 s", core.accept("x")[1])
        self.assertNotIn("cruise", core.pos_body()[0])
        clock.t += 61
        self.assertIn("not on today's board", core.accept("x")[1])

    def test_with_cruise_off_the_same_drive_is_fined(self):
        core, sent, clock, f, cam = self.core()
        f.to(cam["x"] + 100 * cam["dir"][0], cam["z"] + 100 * cam["dir"][1], 150)
        self.assertEqual(len([s for s in sent if s[0] == "rp_fine"]), 1)
        self.assertIn("wanted", core.cruise.set(core, True, clock.t)[1])

    def test_not_right_before_a_camera_while_too_fast(self):
        core, _sent, clock, f, cam = self.core()
        f.to(cam["x"] - 100 * cam["dir"][0], cam["z"] - 100 * cam["dir"][1], 120)
        self.assertIsNotNone(core.cam_ahead)
        self.assertIn("slow down", core.cruise.set(core, True, clock.t)[1])

    def test_the_server_can_forbid_it_and_refuse_it(self):
        core, sent, clock, f, _cam = self.core()
        core.cruise.set(core, True, clock.t)
        cid = "cid%d" % len(sent)
        core.settle([{"cid": cid, "state": "failed", "result": "refused: cruise is not allowed on this server"}])
        self.assertFalse(core.cruise.on)
        self.assertEqual(core.cruise.blocks_jobs(core, clock.t), "")
        core.cruise.set(core, True, clock.t)
        core.rules_block = dict(core.rules_block, speed_rules=None)
        core._set_rules()
        f.stop(1)
        self.assertFalse(core.cruise.on)
        self.assertIn("not allowed", core.cruise.set(core, True, clock.t)[1])

    def test_renewed_before_it_runs_out(self):
        core, sent, clock, f, _cam = self.core()
        core.cruise.set(core, True, clock.t)
        clock.t += 25 * 60
        f.stop(1)
        self.assertEqual([s[1] for s in sent if s[0] == "rp_cruise"], [{"on": True}, {"on": True}])

    def test_a_closed_app_switches_it_off_on_the_next_start(self):
        core, sent, clock, f, _cam = self.core()
        core.cruise = SR.Cruise(True)
        f.stop(1)
        self.assertEqual([s[1] for s in sent if s[0] == "rp_cruise"], [{"on": False}])
        self.assertFalse(core.cruise.on)
        self.assertIn("jobs again in", core.cruise.blocks_jobs(core, clock.t))      # the career counts that minute too

    def test_the_minute_without_jobs_survives_a_restart(self):
        core = self.core()[0]
        self.assertIn("in 40 s", SR.Cruise(False, 1040.0, 1000.0).blocks_jobs(core, 1000.0))
        for bad in (None, "x", 9e12, 900.0, float("nan")):
            self.assertEqual(SR.Cruise(False, bad, 1000.0).blocks_jobs(core, 1000.0), "", bad)

    def test_a_refused_renewal_or_off_never_leads_to_an_unpaid_job(self):
        core, sent, clock, f, _cam = self.core()
        core.cruise.set(core, True, clock.t)
        clock.t += 25 * 60
        f.stop(1)
        core.settle([{"cid": "cid%d" % len(sent), "state": "failed", "result": "that is enough cruise switching for one day"}])
        self.assertFalse(core.cruise.on)
        self.assertEqual(sent[-1][:2], ("rp_cruise", {"on": False}))
        self.assertIn("in 60 s", core.cruise.blocks_jobs(core, clock.t))
        core.settle([{"cid": "cid%d" % len(sent), "state": "failed", "result": "daily roleplay limit reached"}])
        clock.t += 25 * 60
        self.assertIn("jobs again in", core.cruise.blocks_jobs(core, clock.t))
        clock.t += 6 * 60
        self.assertEqual(core.cruise.blocks_jobs(core, clock.t), "")

    def test_a_broken_sign_never_breaks_the_hud(self):
        SR.draw_signs(None, 0.0, {}, None)

    def test_the_lines_say_what_is_free(self):
        core, _sent, _clock, f, cam = self.core()
        f.to(cam["x"] - 150 * cam["dir"][0], cam["z"] - 150 * cam["dir"][1], 40)
        lines = SR.cam_lines(core)
        self.assertRegex(lines[0][0], rf"^CAMERA {cam['limit']} \u00b7 \d+ m$")
        self.assertEqual(lines[1][0], f"no fine up to {int(cam['limit']) + 5} km/h")
        self.assertEqual(SR.model(core)["limit"], core.limit)

    def test_the_card_draws_and_fits_every_map_size(self):
        evo_i18n = spanish()
        root = TA.tk_root()
        import tkinter as tk
        import tkinter.font as tkfont
        core, _s, _c, f, cam = self.core()
        f.to(cam["x"] - 150 * cam["dir"][0], cam["z"] - 150 * cam["dir"][1], 90)
        core.signs.ahead = {"limit": 100, "dist": 740, "village": "Bad Neuenahr-Ahrweiler", "here": None}
        core.avg = [{"id": "a", "limit": 100, "avg_kmh": 118, "left_m": 3100}]
        core.signs.avg_ahead = {"limit": 70, "dist": 480}
        for M in (182, 260, 338):
            for lang in ("en", "es"):
                cv = tk.Canvas(root, width=M, height=M)

                class Hud:
                    COND = HEAD = TEXT = "Arial"
                    k, lay, mv = 1.0, {"M": M}, cv

                    def font(self, fam, px, bold=False):
                        return tkfont.Font(root=root, family=fam, size=-max(7, int(round(px))))
                    fit = A.RPHud.fit
                hud = Hud()
                hud.core = core
                try:
                    evo_i18n.set_lang(lang)
                    SR._draw_signs(hud, 1.0, A.HUD_PAL, A._rr)
                finally:
                    evo_i18n.set_lang("en")
                x0, y0, x1, y1 = cv.bbox("dyn")
                self.assertGreaterEqual(x0, 0)
                self.assertLessEqual(x1, M + 1, (M, lang))
                self.assertLess(y1, 165)
                cv.destroy()


class MenuTest(TA.MenuTest):
    """The switch in F7: on Driver, and instead of the jobs while it is on."""
    for _n in [n for n in dir(TA.MenuTest) if n.startswith("test_")]:
        locals()[_n] = None                              # only the set-up is shared
    del _n

    def texts(self, mode, page):
        self.assertEqual(self._broken(mode, [page]), [])
        cv = mode.ui.cv
        self.boxes = [cv.bbox(i) for i in cv.find_all() if cv.type(i) == "text"]
        return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]

    def test_the_card(self):
        clock = TA.Clock()
        mode, mnet = TA.demo_menu(self.root, clock)
        rp = TA.rp_mode(mode, mnet, clock)
        for _ in range(30):
            clock.t += 0.1
            rp.tick(clock.t)
        core = rp.core
        core.rules_src = "website"
        self.assertFalse(any("cruise" in x.lower() for x in self.texts(mode, "sec-driver")))   # the server does not offer it
        core.rules_src = "app"                           # practice
        self.assertTrue(any("cruise on" in x.lower() for x in self.texts(mode, "sec-driver")), self.texts(mode, "sec-driver"))
        core.cruise.on = True
        for page in ("sec-driver", "rp_jobs", "rp_licence"):
            t = self.texts(mode, page)
            self.assertTrue(any("cruise off" in x.lower() for x in t), (page, t))
            self.assertLess(max(b[3] for b in self.boxes if b), A_MENU_H)
        self.assertFalse(any("cruise off" in x.lower() for x in self.texts(mode, "rp_gps")))


class CameraListTest(unittest.TestCase):
    def test_only_the_cameras_that_fine_on_the_real_map(self):
        with open(os.path.join(HERE, "eifel_world.json"), encoding="utf-8") as f:
            world = json.load(f)
        cfg = {"enabled": True, "cameras": {"enabled": True, "average": {"enabled": True}}}
        doc = SR.public_cameras(world, R, cfg)
        self.assertEqual(sorted(doc["cameras"]), sorted(str(c["id"]) for c in R.active_cameras(world, R.rules(cfg))))
        self.assertLess(len(doc["cameras"]), len(world["cameras"]))
        self.assertEqual(len(doc["average"]), 3)
        self.assertLess(len(json.dumps(doc)), 20000)
        self.assertEqual(SR.public_cameras(world, R, {})["on"], False)

    def test_the_pages_ask_for_it(self):
        for page in ("evo-map.html", "evo-phone.html"):
            with open(os.path.join(HERE, page), encoding="utf-8") as f:
                self.assertIn("/evo/roads.json", f.read())


class SpanishTest(unittest.TestCase):
    def test_every_text_has_its_places(self):
        for en, es in SR.ES.items():
            self.assertTrue(es.strip())
            self.assertEqual(sorted(re.findall(r"\{\d\}", en)), sorted(re.findall(r"\{\d\}", es)), en)

    def test_the_drawn_lines_are_spanish(self):
        i = spanish()
        i.set_lang("es")
        try:
            for en, es in (("CAMERA 50 \u00b7 280 m", "RADAR 50 \u00b7 280 m"),
                           ("no fine up to 55 km/h", "sin multa hasta 55 km/h"),
                           ("3.1 km left \u00b7 no fine up to 105 km/h", "quedan 3,1 km \u00b7 sin multa hasta 105 km/h"),
                           ("AVERAGE CHECK 70 \u00b7 480 m", "RADAR DE TRAMO 70 \u00b7 480 m"),
                           ("AVERAGE 90 / 100 km/h", "MEDIA 90 / 100 km/h"),
                           ("Jobs again in 42 s (cruise was on)", "Trabajos de nuevo en 42 s (paseo activado hace poco)"),
                           ("Job not paid: cruise was on", "Trabajo no pagado: el paseo estaba activado"),
                           ("Cruise is off: you are wanted", "Paseo desactivado: te busca la polic\u00eda")):
                self.assertEqual(i.tr(en), es)
        finally:
            i.set_lang("en")


if __name__ == "__main__":
    unittest.main()
