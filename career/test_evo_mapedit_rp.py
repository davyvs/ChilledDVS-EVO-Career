"""The owner's map edits (2026-12-22) in the career engine and in the roleplay app. Made-up data on the real map file and
on the demo village; no network. Run: python run_test.py test_evo_mapedit_rp"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_mapedit as M         # noqa: E402
import evo_actions as E         # noqa: E402
import test_evo_rp_app as T     # noqa: E402
import test_evo_rp_career as C  # noqa: E402

A = T.A


def setUpModule():
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()


def doc(*items):
    d, bad = M.clean_doc({"v": 1, "rev": len(items), "items": [dict(i, id="e%d" % n, rev=n) for n, i in enumerate(items, 1)]})
    assert not bad
    return d


def cam_item(at, **kw):
    return dict({"kind": "camera", "cam": str(at["id"]), "on": True, "x": at["x"], "z": at["z"], "limit": at["limit"],
                 "dir": at["dir"], "hours": None}, **kw)


class EngineTests(unittest.TestCase):
    def use(self, d):
        p = mock.patch.object(M, "load", lambda folder: (d, ""))
        p.start()
        self.addCleanup(p.stop)

    def setUp(self):
        self.w = C.Career()
        self.cam = next(c for c in self.w.world().cameras if c["id"] == C.CAM0)

    def fine(self, speed=95, limit=50, sid=C.A, **kw):
        return self.w.act(sid, "rp_fine", dict({"cam_id": C.CAM0, "kind": "fixed", "speed": speed, "limit": limit}, **kw))

    def test_no_edits_and_switched_off_fine_as_before(self):
        self.fine()
        first = self.w.entries[-1]["money"]
        self.use(doc(cam_item(self.cam, on=False)))
        self.w.c["map_edits"] = {"enabled": False}
        self.fine(sid=C.B)
        self.assertEqual(self.w.entries[-1]["money"], first)

    def test_off_new_limit_and_own_camera(self):
        self.use(doc(cam_item(self.cam, on=False)))
        self.assertIn("switched off", self.w.refused(C.A, "rp_fine", {"cam_id": C.CAM0, "kind": "fixed", "speed": 95, "limit": 50}))
        self.use(doc(cam_item(self.cam, limit=80), cam_item(self.cam, cam="M7", limit=30)))
        self.fine(speed=95, limit=80, rev=2)
        self.assertEqual(self.w.entries[-1]["over"], 15)
        self.fine(speed=95, limit=50, sid=C.B)                                 # an old app: judged at the higher limit
        self.assertEqual(self.w.entries[-1]["over"], 15)
        self.w.act(C.C, "rp_fine", {"cam_id": "M7", "kind": "fixed", "speed": 60, "limit": 30, "rev": 2})
        self.assertEqual(self.w.entries[-1]["over"], 30)
        for p in ({"cam_id": "M7", "limit": 30}, {"cam_id": "M8", "limit": 30, "rev": 2}, {"cam_id": C.CAM0, "limit": 50, "rev": 2}):
            self.assertTrue(self.w.refused(C.D, "rp_fine", dict({"kind": "fixed", "speed": 120}, **p)))
        before = self.w.money(C.A)
        self.use(M.EMPTY)                                                      # taken back later: written fines stay
        self.assertEqual(self.w.money(C.A), before)

    def test_average_check_over_a_changed_road(self):
        sec = C.R.average_sections(self.w.world(), self.w.c)[0]
        p = {"cam_id": sec["id"], "kind": "average", "speed": sec["limit"] + 25, "limit": sec["limit"]}
        mid = sec["pts"][len(sec["pts"]) // 2]
        self.use(doc({"kind": "limit", "limit": 5, "parts": M.road_at(self.w.world(), mid[0], mid[1])}))
        self.assertIn("average check is off", self.w.refused(C.A, "rp_fine", p))
        self.use(doc({"kind": "point", "name": "Meet", "x": 0, "z": 0}))
        self.w.act(C.A, "rp_fine", p)

    def test_jobs_pay_the_same_with_edits(self):
        job = self.w.jobs(C.A)[0]
        s = job["drops"][0]
        self.use(doc({"kind": "dest", "rule": "forbid", "x": s["x"], "z": s["z"], "r": 3000, "name": ""},
                     {"kind": "closed", "parts": M.road_at(self.w.world(), s["x"], s["z"])}))
        self.w.act(C.A, "rp_job", self.w.drive(job))                            # an old app still offers it: paid
        self.assertGreater(self.w.entries[-1]["pay"], 0)

    def test_the_export(self):
        r = self.w.result()
        plain = C.ec.private_doc(r, self.w.c)
        self.assertNotIn("map_edits", plain)
        self.use(doc(cam_item(self.cam, note="mine")))
        got = C.ec.private_doc(r, self.w.c)
        self.assertEqual((got["map_edits"]["rev"], "mine" in json.dumps(got)), (1, False))
        del got["map_edits"]
        self.assertEqual(json.dumps(got, sort_keys=True), json.dumps(plain, sort_keys=True))

    def test_broken_edits_never_stop_the_export(self):
        with mock.patch.object(M, "export", side_effect=RuntimeError("boom")):
            got = C.ec.private_doc(self.w.result(), self.w.c)
        self.assertNotIn("map_edits", got)
        self.assertIn("players", got)

    def test_the_action_gate_takes_rev(self):
        p = {"cam_id": "C1", "kind": "fixed", "speed": 90, "limit": 50}
        self.assertNotIn("rev", E._rp_validate("rp_fine", dict(p)))
        self.assertEqual(E._rp_validate("rp_fine", dict(p, rev=3))["rev"], 3)
        for bad in (-1, "x", True, 10 ** 12):
            with self.assertRaises(ValueError):
                E._rp_validate("rp_fine", dict(p, rev=bad))


class AppTests(unittest.TestCase):
    def core(self, *items, at=None, keep=None):
        core, sent, clock = keep or T.make_core()
        w = M.apply(core.world, doc(*items), at or clock.t, A.R, core.world)
        core.set_edits(w, len(items))
        return core, sent, clock

    def fines(self, core, sent, clock):
        T.Feeder(core, clock, 300.0, 0.0).to(700.0, 0.0, kmh=90.0)
        return [s[1] for s in sent if s[0] == "rp_fine"]

    def cam(self):
        return T.world()[0].cameras[0]

    def test_a_changed_camera_fines_with_the_new_limit_and_says_which_edits(self):
        got = self.fines(*self.core(cam_item(self.cam(), limit=30)))
        self.assertEqual([(f["limit"], f["rev"]) for f in got], [(30, 1)])

    def test_a_switched_off_camera_is_gone(self):
        core, sent, clock = self.core(cam_item(self.cam(), on=False))
        self.assertEqual(core.cams_near(self.cam()["x"], self.cam()["z"], 500), [])
        self.assertEqual(self.fines(core, sent, clock), [])

    def test_limit_board_gps_and_fuel(self):
        plain, _s, clock = T.make_core()
        w = plain.world
        plain.feed(T.sample(clock.t, 100.0, 0.0), True)
        core, _s, clock = self.core({"kind": "limit", "limit": 20, "parts": M.road_at(w, 100, 0)},
                                    {"kind": "point", "name": "Night meet", "x": 60, "z": 0},
                                    {"kind": "fuel", "st": str(w.fuel[0]["id"]), "on": True, "hours": ["03:00", "03:01"]})
        core.feed(T.sample(clock.t, 100.0, 0.0), True)
        self.assertEqual(core.world.limit_at(100, 0), 20)
        self.assertTrue(core.place_ok(core.world.find("night meet")[0]))
        st = core.nearest_station()
        self.assertEqual((st["open"], M.hours_text(st)), (False, "closed until 03:00"))
        self.assertIs(core.tank.world, w)                                      # prices never see the hours

    def test_a_station_the_owner_took_out_still_costs_the_station_price(self):
        plain, _s, clock = T.make_core()
        w = plain.world
        f = w.fuel[0]
        core, _s, clock = self.core({"kind": "fuel", "st": str(f["id"]), "on": False, "hours": None})
        self.assertNotIn(f["id"], [x["id"] for x in core.world.fuel])
        core.set_away(True)                                                     # another track and back: a new tank
        core.set_away(False)
        self.assertEqual(core.tank._station(f["x"], f["z"])["id"], f["id"])
        A.R._CACHE.clear()
        self.assertEqual(A.R.station_near(core.world, f["x"], f["z"], 0, core.rules)["id"], f["id"])

    def test_switching_the_edits_off_and_on_makes_the_board_again(self):
        core, _s, clock = T.make_core()
        w, d = core.world, doc({"kind": "point", "name": "x", "x": 0, "z": 0})
        on = M.apply(w, d, clock.t, A.R)
        for world, again in ((on, True), (on, False), (w, True), (on, True)):   # the switch does not change rev
            core.board_key = "made"
            core.set_edits(world, 1)
            self.assertEqual(core.board_key is None, again)

    def test_a_running_average_check_and_lock_survive_new_edits(self):
        core, _s, clock = T.make_core()
        core.cams._locked.add(self.cam()["id"])
        core.cams._locked.add("gone")
        self.core({"kind": "point", "name": "x", "x": 0, "z": 0}, keep=(core, _s, clock))
        self.assertEqual(core.cams._locked, {self.cam()["id"]})

    def test_closed_road_is_said_once(self):
        w = T.world()[0]
        core, _s, clock = self.core({"kind": "closed", "parts": M.section(w, (300, 0), (500, 0))[0]})
        for _ in range(8):
            clock.t += 1
            core.feed(T.sample(clock.t, 100.0 + _, 0.0, kmh=50.0), True)
        self.assertEqual([t for _k, t in core.toasts].count("Road closed ahead"), 1)

    def test_the_app_picks_edits_up_without_a_restart(self):
        w, counted, src = T.world()
        clock = T.Clock()
        mode = A.RPMode(T.cfg(), T.ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0)], t0=clock())), net=A.DemoRPNet(clock),
                        clock=clock, demo=True, loader=A.DemoLoader(w, counted, src), hud=False, voice=A.Voice(False))
        self.assertIsNone(mode.edits)                                          # demo and tests never ask the website
        docs = [doc({"kind": "limit", "limit": 20, "parts": M.road_at(w, 100, 0)}), dict(M.EMPTY, rev=9)]

        class Ans:
            headers = {}

            def __init__(self, d):
                self.d = json.dumps(M.public_doc(d)).encode()

            def read(self, n):
                return self.d

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        with tempfile.TemporaryDirectory() as d:
            mode.edits = M.Client("https://x.test/evo/map-edits.json", os.path.join(d, "e.json"), A.R, lambda fn: fn(),
                                  lambda req, timeout=0: Ans(docs.pop(0)))
            seen = []
            for _ in range(8):
                mode.tick(clock.t)
                seen.append((mode.core.world.limit_at(100, 0), mode.core.edits_rev))
                clock.t += 60
            self.assertIn((20, 1), seen)
            self.assertEqual((mode.core.world, mode.core.edits_rev), (w, 9))


class PageTests(unittest.TestCase):
    def test_minimap_gps_and_fuel_pages_show_the_edits(self):
        saved = dict(T.ed.MENU_SCREENS), dict(T.ed.MENU_ART)
        root, clock = T.tk_root(), T.Clock()
        try:
            menu, mnet = T.demo_menu(root, clock)
            mode = T.rp_mode(menu, mnet, clock, root=root, hud=True)
            for _ in range(5):
                clock.t += 1
                mode.tick(clock.t)
            w = mode.core.world
            items = [{"kind": "closed", "parts": M.section(w, (50, 0), (400, 0))[0]},
                     {"kind": "point", "name": "Night meet", "x": 60, "z": 30}] \
                + [{"kind": "fuel", "st": str(f["id"]), "on": True, "hours": ["03:00", "03:01"]} for f in w.fuel]
            mode.core.set_edits(M.apply(w, doc(*items), clock.t, A.R), 3)
            seen = {}
            for page in ("rp_gps", "rp_fuel"):
                menu.go(page)
                menu._data_key = None
                menu.ui.render()
                cv = menu.ui.cv
                seen[page] = " | ".join(cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text")
                self.assertNotIn("could not be drawn", seen[page])
                self.assertIn("closed until 03:00", seen[page])
            self.assertIn("Night meet", seen["rp_gps"])
            drawn, hud = [], mode.hud
            with mock.patch.object(hud.mv, "create_line", side_effect=lambda *a, **k: drawn.append(k.get("dash"))), \
                    mock.patch.object(hud.mv, "create_text", side_effect=lambda *a, **k: drawn.append(k.get("text"))):
                hud._marks_edits(lambda x, z, m=0: (x, z, 1.0), 900.0)
            self.assertIn((5, 4), drawn)
            self.assertIn("Night meet", drawn)
        finally:
            for have, was in zip((T.ed.MENU_SCREENS, T.ed.MENU_ART), saved):
                have.clear()
                have.update(was)


if __name__ == "__main__":
    unittest.main()
