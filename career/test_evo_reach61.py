"""Tests for the EVO Roleplay 6.1 game map rules in evo_rp.py (2026-12-20 (6.1), builder LOGIC): on_driven_road,
jobs plan 2 (reachable stops only, plan 1 ids of the 6.0 apps still re-derive), the licence course on driven road
and active_cameras. Small worlds from evo_world.make_test_world; the real-world block runs only when eifel_world.json
sits next to this file.  python -B test_evo_reach61.py"""
import math
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_rp as R  # noqa: E402
import evo_world as ew  # noqa: E402

WORLD_FILE = os.path.join(HERE, "eifel_world.json")
DAY = "2026-12-21"
ON = {"enabled": True, "jobs": {"enabled": True}, "cameras": {"enabled": True, "average": {"enabled": True}},
      "licence": {"enabled": True}, "fuel": {"enabled": True}, "police": {"enabled": True}, "map": {"enabled": True}}
ID_RE = re.compile(r"^rp1-\d{8}-[DTC]\d{2}-[0-9a-f]{4}$")
# the explicit course proposed for the live config (roleplay.licence.course): Adenau, Hauptstrasse (B 257) east to
# the Im Broel loop and back, 2.0 km of 50 km/h road, all on driven cells (see course61.png)
RECOMMENDED = {"village": "Adenau",
               "checkpoints": [[1863.3, 927.3], [2587.1, 1039.2], [2566.5, 1199.6], [2402.3, 1002.6], [1863.3, 927.3]]}


def cells_along(*lines):
    out = set()
    for pts in lines:
        for (x0, z0), (x1, z1) in zip(pts[:-1], pts[1:]):
            out |= set(ew.cells_between(x0, z0, x1, z1))
    return out


def ring(cx, cz, r, c=6, name="Ring"):
    pts = [(round(cx + r * math.cos(a * math.pi / 8), 1), round(cz + r * math.sin(a * math.pi / 8), 1))
           for a in range(17)]
    return {"pts": pts, "c": c, "sp": 50, "name": name}


def drive(pts, kmh, t0=0.0, dt=0.1):
    """Samples (t, x, z, kmh, heading) along a polyline at a constant speed."""
    out, t, step = [], t0, kmh / 3.6 * dt
    for (ax, az), (bx, bz) in zip(pts, pts[1:]):
        n = max(1, int(math.hypot(bx - ax, bz - az) / step))
        h = math.atan2(bz - az, bx - ax)
        for i in range(n):
            u = i / n
            out.append((t, ax + u * (bx - ax), az + u * (bz - az), kmh, h))
            t += dt
    return out


def route_samples(world, a, b, step=5.0):
    rt = world.route(a, b)
    out = []
    for (x0, z0), (x1, z1) in zip(rt.points, rt.points[1:]):
        n = max(1, int(math.hypot(x1 - x0, z1 - z0) // step))
        out += [(x0 + i / n * (x1 - x0), z0 + i / n * (z1 - z0)) for i in range(n + 1)]
    return rt, out


# ------------------------------------------------------------------------------------------------ test worlds
def street_world(baked=True):
    """Hauptstrasse (B 1, 50) z = 0 from x 0 to 3000, driven only to x 2000 (cells 0:0 .. 39:0); an undriven dead-end
    side street north at x 1000 (z 0 -> 600). Pois near the driven part, near the side street and past the end."""
    roads = [{"pts": [(0, 0), (500, 0), (1000, 0), (1500, 0), (2000, 0), (2500, 0), (3000, 0)], "c": 2, "sp": 50,
              "name": "Hauptstrasse", "ref": "B 1"},
             {"pts": [(1000, 0), (1000, 300), (1000, 600)], "c": 6, "sp": 30, "name": "Seitenweg"}]
    pois = [("bakery", 500, 60), ("guest house", 700, -30), ("restaurant", 1200, -40), ("shop", 1000, 400),
            ("garage", 1000, 450), ("hotel", 2010, 30), ("pharmacy", 2500, 40)]
    places = [("Dorf", 1500, 100, "village"), ("Weit", 2800, 50, "village")]
    cells = {"%d:0" % k for k in range(40)} if baked else None
    return ew.make_test_world(roads, places=places, pois=pois, game_cells=cells)


def course_world(baked=True):
    """Town Stadt (undriven ring), village Dorf (driven ring 400 m), village Gross (driven rings 400 + 600 m)."""
    roads = [ring(0, 0, 400, name="Stadtring"), ring(5000, 0, 400, name="Dorfring"),
             ring(10000, 0, 400, name="Grossring"), ring(10000, 0, 600, c=5, name="Aussenring")]
    places = [("Stadt", 0, 0, "town"), ("Dorf", 5000, 0, "village"), ("Gross", 10000, 0, "village")]
    cells = cells_along(*(r["pts"] for r in roads[1:])) if baked else None
    return ew.make_test_world(roads, places=places, game_cells=cells)


def camera_world():
    """B 1: 100 km/h approach from the west to x 0, then 50 through Dorf to x 1000; K 5 south at x 500; L 7 north at
    x 1000 (on to Nord and Nord2); K 9 far south, undriven."""
    roads = [{"pts": [(-1000, 0), (-500, 0), (0, 0)], "c": 2, "sp": 100, "ref": "B 1"},
             {"pts": [(0, 0), (500, 0), (1000, 0)], "c": 2, "sp": 50, "ref": "B 1", "name": "Hauptstrasse"},
             {"pts": [(500, 0), (500, 400), (500, 800)], "c": 4, "sp": 50, "ref": "K 5"},
             {"pts": [(1000, 0), (1000, -400), (1000, -800)], "c": 3, "sp": 50, "ref": "L 7"},
             {"pts": [(-500, 2000), (0, 2000), (500, 2000)], "c": 4, "sp": 50, "ref": "K 9"}]
    cams = [{"id": "C1", "x": 300.0, "z": 0.0, "limit": 50, "dir": [1, 0], "village": "Dorf", "road": "B 1"},
            {"id": "C2", "x": 500.0, "z": 400.0, "limit": 50, "dir": [0, 1], "village": "Dorf", "road": "K 5"},
            {"id": "C3", "x": 1000.0, "z": -300.0, "limit": 50, "dir": [0, -1], "village": "Dorf", "road": "L 7"},
            {"id": "C4", "x": 0.0, "z": 2000.0, "limit": 50, "dir": [1, 0], "village": "Feld", "road": "K 9"},
            {"id": "C5", "x": 1000.0, "z": -750.0, "limit": 50, "dir": [0, 1], "village": "Nord", "road": "L 7"},
            {"id": "C6", "x": 1000.0, "z": -600.0, "limit": 50, "dir": [0, 1], "village": "Nord2", "road": "L 7"},
            {"id": "C9", "x": 20.0, "z": 0.0, "limit": 50, "dir": [1, 0], "village": "Dorf", "road": "B 1"}]
    cells = cells_along(*(r["pts"] for r in roads[:4]))
    return ew.make_test_world(roads, places=[("Dorf", 500, 0, "village")], cameras=cams, game_cells=cells)


# ------------------------------------------------------------------------------------------------ tests
class TestOnDrivenRoad(unittest.TestCase):
    def test_no_baked_cells_means_every_point(self):
        w = street_world(baked=False)
        self.assertTrue(R.on_driven_road(w, 1000, 500))
        self.assertTrue(R.on_driven_road(w, 99999, -99999))
        self.assertTrue(R.on_driven_road(w, None, "x"))          # no data: nothing to say no with
        self.assertTrue(R.on_driven_road(None, 0, 0))

    def test_within_ten_metres_of_a_driven_cell(self):
        w = street_world()
        self.assertTrue(R.on_driven_road(w, 1000, 0))
        self.assertTrue(R.on_driven_road(w, 1000, 49.9))         # own cell
        self.assertTrue(R.on_driven_road(w, 1000, 59.0))         # 9 m past the cell edge
        self.assertFalse(R.on_driven_road(w, 1000, 61.0))        # 11 m
        self.assertTrue(R.on_driven_road(w, 1000, -10.0))        # north of z = 0 (cell row -1 is not driven)
        self.assertFalse(R.on_driven_road(w, 1000, -10.5))
        self.assertTrue(R.on_driven_road(w, 2009.0, 0))          # just past the last driven cell (x 1950-2000)
        self.assertFalse(R.on_driven_road(w, 2011.0, 0))
        self.assertTrue(R.on_driven_road(w, 2007.0, 57.0))       # corner: 9.9 m away
        self.assertFalse(R.on_driven_road(w, 2008.0, 58.0))      # corner: 11.3 m away
        self.assertFalse(R.on_driven_road(w, "a", 0))            # with data: a bad point is not on the road
        self.assertFalse(R.on_driven_road(w, float("nan"), 0))

    def test_only_the_baked_cells_count(self):
        w = street_world()
        w.set_game_cells(cells_along([(0, 0), (3000, 0)], [(1000, 0), (1000, 600)]))   # learned while driving
        self.assertFalse(R.on_driven_road(w, 1000, 300))
        self.assertFalse(R.on_driven_road(w, 2500, 0))
        w.data["game_cells"] = sorted(cells_along([(0, 0), (3000, 0)]))                 # a new world file
        self.assertTrue(R.on_driven_road(w, 2500, 0))
        self.assertFalse(R.on_driven_road(w, 1000, 300))

    def test_a_raw_dict_world_works_too(self):
        d = {"roads": [], "game_cells": ["0:0"]}
        self.assertTrue(R.on_driven_road(d, 25, 25))
        self.assertFalse(R.on_driven_road(d, 125, 25))
        self.assertTrue(R.on_driven_road({"roads": []}, 125, 25))


class TestStopsPlan2(unittest.TestCase):
    def test_only_reachable_stops(self):
        w = street_world()
        p1 = {s["id"]: s for s in R._stop_pool(w, 150, 1)}
        p2 = {s["id"]: s for s in R._stop_pool(w, 150, 2)}
        kinds = {s["id"]: s["kind"] for s in p1.values()}
        self.assertEqual(len(p1), 9)                              # 7 pois + 2 villages, as in 6.0
        self.assertEqual(sorted(kinds[i] for i in p2),
                         sorted(["bakery", "guest house", "restaurant", "hotel", "place"]))
        self.assertEqual(sorted(i for i in p2 if i.startswith("V:")), ["V:Dorf"])
        for s in p2.values():
            self.assertTrue(R.on_driven_road(w, s["x"], s["z"]), s)
            self.assertAlmostEqual(s["z"], 0.0, delta=0.05)       # on the Hauptstrasse, not the side street
        hotel = [s for s in p2.values() if s["kind"] == "hotel"][0]
        self.assertTrue(1900 <= hotel["x"] <= 1965, hotel)       # 50 m back from where the driven road ends
        self.assertEqual(p1[hotel["id"]]["x"], 2010.0)          # plan 1: straight in front of the poi, undriven
        self.assertEqual(p1[hotel["id"]]["label"], hotel["label"])
        for s in p1.values():                                    # plan 1 = 6.0 (nearest road point, any road)
            if s["kind"] in ("shop", "garage"):
                self.assertEqual(s["x"], 1000.0)

    def test_without_baked_cells_plan_2_is_plan_1(self):
        w = street_world(baked=False)
        self.assertEqual(R._stop_pool(w, 150, 2), R._stop_pool(w, 150, 1))

    def test_a_cargo_without_a_reachable_pickup_is_not_offered(self):
        w = street_world()
        weights = {"food": 0, "pastries": 1, "medicine": 0, "flowers": 0, "groceries": 0, "parts": 5}
        cfg = dict(ON, jobs={"enabled": True, "cargo_weights": weights,
                             "per_day": {"delivery": 12, "taxi_day": 3, "taxi_night": 3, "convoy": 2}})
        r = R.rules(cfg, DAY)
        plan1 = R._day_plan(w, r, DAY, "k1", 1)
        plan2 = R._day_plan(w, r, DAY, "k1", 2)
        self.assertIn("parts", [it[3] for it in plan1 if it[0] == "delivery"])     # the garage up the side street
        d2 = [it for it in plan2 if it[0] == "delivery"]
        self.assertEqual(len(d2), 12)
        for _k, _i, _n, cargo, pickup, _d, _x in d2:
            self.assertEqual(cargo, "pastries")
            self.assertIn(pickup["kind"], R.CARGO[cargo]["from"])
        pool2 = {s["id"] for s in R._stop_pool(w, 150, 2)}
        for _k, _i, _n, _c, pickup, drops, _x in plan2:
            for s in [pickup] + drops:
                self.assertIn(s["id"], pool2)
                self.assertTrue(R.on_driven_road(w, s["x"], s["z"]))


class TestJobIdsBothPlans(unittest.TestCase):
    def setUp(self):
        self.w = street_world()
        self.r = R.rules(ON, DAY)

    def plan1_ids(self, dk):
        return [(R._job_id(DAY, it[0], it[1], R._check(it[0], it[2], it[4], it[5], 1)), it)
                for it in R._day_plan(self.w, self.r, DAY, dk, 1)]

    def test_board_is_plan_2_and_rederives(self):
        jobs = R.make_jobs(self.w, ON, DAY, "k1", routes=False)
        self.assertEqual(len(jobs), 27)
        pool2 = {s["id"] for s in R._stop_pool(self.w, 150, 2)}
        for j in jobs:
            self.assertRegex(j["id"], ID_RE)
            self.assertEqual(j["plan"], 2)
            self.assertTrue({j["pickup"]["id"]} | {s["id"] for s in j["drops"]} <= pool2, j["id"])
            self.assertEqual(R.job_by_id(self.w, ON, j["id"], "k1", routes=False), j)
        self.assertEqual(R.make_jobs(self.w, ON, DAY, "k1", routes=False), jobs)        # deterministic

    def test_plan_1_ids_of_the_60_apps_still_rederive(self):
        old = self.plan1_ids("k1")
        new = {j["id"] for j in R.make_jobs(self.w, ON, DAY, "k1", routes=False)}
        self.assertEqual(len(old), 27)
        self.assertFalse({jid for jid, _it in old} & new)                          # an id names its plan
        for jid, it in old:
            self.assertRegex(jid, ID_RE)
            j = R.job_by_id(self.w, ON, jid, "k1", routes=False)
            self.assertIsNotNone(j, jid)
            self.assertEqual((j["id"], j["plan"], j["pickup"], j["drops"]), (jid, 1, it[4], it[5]))
        bad = old[0][0][:-4] + ("0000" if not old[0][0].endswith("0000") else "ffff")
        self.assertIsNone(R.job_by_id(self.w, ON, bad, "k1", routes=False))

    def test_convoys_are_shared_within_a_plan_only(self):
        c2 = [j["id"] for j in R.make_jobs(self.w, ON, DAY, "k1", routes=False) if j["kind"] == "convoy"]
        k2 = R.make_jobs(self.w, ON, DAY, "k2", routes=False)
        self.assertEqual(c2, [j["id"] for j in k2 if j["kind"] == "convoy"])
        c1 = [jid for jid, it in self.plan1_ids("k1") if it[0] == "convoy"]
        self.assertEqual(len(c1), len(c2))
        self.assertFalse(set(c1) & set(c2))            # 6.0 and 6.1 drivers never meet in one convoy
        for jid in c1 + c2:
            self.assertIsNotNone(R.job_by_id(self.w, ON, jid, "anybody", routes=False))

    def test_without_baked_cells(self):
        w = street_world(baked=False)
        for j in R.make_jobs(w, ON, DAY, "k1", routes=False):
            self.assertEqual(R.job_by_id(w, ON, j["id"], "k1", routes=False), j)
        r = R.rules(ON, DAY)
        for it in R._day_plan(w, r, DAY, "k1", 1):
            jid = R._job_id(DAY, it[0], it[1], R._check(it[0], it[2], it[4], it[5], 1))
            self.assertEqual(R.job_by_id(w, ON, jid, "k1", routes=False)["plan"], 1)


class TestCoursePlan2(unittest.TestCase):
    @staticmethod
    def radii(c, cx):
        return {round(math.hypot(p[0] - cx, p[1])) for p in c["checkpoints"]}

    def test_no_baked_cells_as_in_60(self):
        c = R.course_for(course_world(baked=False), None)
        self.assertEqual((c["village"], self.radii(c, 0)), ("Stadt", {400}))

    def test_the_town_without_driven_road_gives_way(self):
        w = course_world()
        c = R.course_for(w, None)
        self.assertEqual(c["village"], "Gross")               # most driven road around it (town Stadt: none)
        self.assertEqual(self.radii(c, 10000), {400})
        self.assertEqual(len(c["checkpoints"]), 5)
        self.assertEqual(c["checkpoints"][0], c["checkpoints"][-1])
        for x, z in c["checkpoints"]:
            self.assertTrue(R.on_driven_road(w, x, z))
        cfg = {"enabled": True, "licence": {"enabled": True, "course": {"village": "Dorf"}}}
        self.assertEqual(R.course_for(w, cfg)["village"], "Dorf")                 # the course village first
        cfg["licence"]["course"]["village"] = "Stadt"
        self.assertEqual(R.course_for(w, cfg)["village"], "Gross")                # ... when it has driven road

    def test_a_town_with_driven_road_comes_first(self):
        w = course_world()
        w.data["game_cells"] = sorted(set(w.data["game_cells"]) | cells_along(w.roads[0]["pts"]))
        self.assertEqual(R.course_for(w, None)["village"], "Stadt")

    def test_config_checkpoints_still_win(self):
        w = course_world()
        own = [[0.0, 400.0], [400.0, 0.0], [0.0, -400.0]]      # on the undriven ring: the admin's choice
        cfg = {"enabled": True, "licence": {"enabled": True, "course": {"village": "Stadt", "checkpoints": own}}}
        c = R.course_for(w, cfg)
        self.assertEqual((c["village"], c["checkpoints"]), ("Stadt", own))

    def test_nothing_driven_near_any_place(self):
        w = course_world()
        w.data["game_cells"] = ["9999:9999"]
        self.assertIsNone(R.course_for(w, None))


class TestActiveCameras(unittest.TestCase):
    def test_driven_entries_first_capped_per_village_and_road(self):
        w = camera_world()
        got = R.active_cameras(w, ON)
        # C9 (entry from the 100 km/h road) beats C1 on the same road; C3 (L road) beats C2 (K road) for the second
        # place of Dorf; C4 is on undriven road; C5 is Nord's camera; C6 (Nord2) is only 150 m from C5
        self.assertEqual([c["id"] for c in got], ["C3", "C5", "C9"])
        self.assertEqual(got[-1], w.cameras[-1])                 # copies of the world's own camera dicts
        got[0]["x"] = -1.0
        self.assertEqual(R.active_cameras(w, ON)[0]["x"], 1000.0)  # the cache is not touched
        for c in R.active_cameras(w, ON):
            self.assertTrue(R.on_driven_road(w, c["x"], c["z"]))
        self.assertEqual(R.active_cameras(camera_world(), ON), R.active_cameras(w, None))  # deterministic, no flags

    def test_rules_tune_it(self):
        w = camera_world()
        every = {"cameras": {"active": {"driven_only": False, "max_per_village_road": 0, "max_per_village": 0,
                                        "min_gap_m": 0}}}
        self.assertEqual([c["id"] for c in R.active_cameras(w, every)], [c["id"] for c in w.cameras])
        driven = {"cameras": {"active": {"max_per_village_road": 0, "max_per_village": 0, "min_gap_m": 0}}}
        self.assertEqual([c["id"] for c in R.active_cameras(w, driven)], ["C1", "C2", "C3", "C5", "C6", "C9"])
        three = {"cameras": {"active": {"max_per_village": 3, "min_gap_m": 0}}}
        self.assertEqual([c["id"] for c in R.active_cameras(w, three)], ["C2", "C3", "C5", "C6", "C9"])

    def test_main_roads_before_others(self):
        roads = [{"pts": [(0, 0), (500, 0), (1000, 0)], "c": 2, "sp": 50, "ref": "B 2"},
                 {"pts": [(500, 0), (500, 250), (500, 500)], "c": 4, "sp": 50, "ref": "K 3"}]
        cams = [{"id": "A1", "x": 500.0, "z": 100.0, "limit": 50, "dir": [0, 1], "village": "Dorf", "road": "K 3"},
                {"id": "Z9", "x": 600.0, "z": 0.0, "limit": 50, "dir": [1, 0], "village": "Dorf", "road": "B 2"}]
        w = ew.make_test_world(roads, cameras=cams, game_cells=cells_along(*(r["pts"] for r in roads)))
        self.assertEqual([c["id"] for c in R.active_cameras(w, ON)], ["Z9"])      # 141 m apart: one of them
        self.assertEqual(len(R.active_cameras(w, {"cameras": {"active": {"min_gap_m": 0}}})), 2)

    def test_camera_watch_watches_the_active_ones_only(self):
        w = camera_world()
        cw = R.CameraWatch(w, ON)
        self.assertEqual(sorted(cw.by_id), ["C3", "C5", "C9"])
        fines = []
        for s in drive([(-400, 0), (900, 0)], 90):               # past C9 (active) and C1 (left out) at 90 km/h
            fines += [e["cam_id"] for e in cw.feed(*s) if e.get("kind") == "fixed"]
        self.assertEqual(fines, ["C9"])
        off = R.CameraWatch(w, dict(ON, cameras={"enabled": False}))
        self.assertEqual(off.cams, [])

    def test_no_baked_cells_every_camera_can_be_picked(self):
        w = camera_world()
        del w.data["game_cells"]
        self.assertIn("C4", [c["id"] for c in R.active_cameras(w, ON)])


@unittest.skipUnless(os.path.isfile(WORLD_FILE), "eifel_world.json not next to the test")
class TestRealWorld61(unittest.TestCase):
    """The real Eifel world with its baked game cells."""

    @classmethod
    def setUpClass(cls):
        cls.w = ew.load_world(WORLD_FILE)
        if not cls.w.data.get("game_cells"):
            raise unittest.SkipTest("the world file has no baked game_cells")

    def test_every_plan_2_stop_is_on_driven_road(self):
        pool = R._stop_pool(self.w, 150, 2)
        self.assertGreaterEqual(len(pool), 50)
        for s in pool:
            self.assertTrue(R.on_driven_road(self.w, s["x"], s["z"]), s["id"])
        kinds = {s["kind"] for s in pool}
        for cargo, cg in R.CARGO.items():                    # every cargo still has a pickup somewhere
            self.assertTrue(kinds & set(cg["from"]), cargo)
        self.assertTrue(kinds & set(R.TAXI_FROM) and kinds & set(R.CONVOY_FROM))

    def test_every_job_stop_is_on_driven_road_and_plan_1_ids_rederive(self):
        r = R.rules(ON, DAY)
        for day in ("2026-12-21", "2026-12-24", "2027-01-02"):
            for dk in ("de30de30de30de30", R.driver_key_for("x" * 32)):
                jobs = R.make_jobs(self.w, ON, day, dk, routes=False)
                self.assertEqual(len(jobs), 27)
                for j in jobs:
                    for s in [j["pickup"]] + j["drops"]:
                        self.assertTrue(R.on_driven_road(self.w, s["x"], s["z"]), (j["id"], s["id"]))
                r = R.rules(ON, day)
                for it in R._day_plan(self.w, r, day, dk, 1):
                    jid = R._job_id(day, it[0], it[1], R._check(it[0], it[2], it[4], it[5], 1))
                    j = R.job_by_id(self.w, ON, jid, dk, routes=False)
                    self.assertIsNotNone(j, jid)
                    self.assertEqual((j["plan"], j["pickup"]["id"]), (1, it[4]["id"]))

    def test_auto_course_is_on_driven_road(self):
        c = R.course_for(self.w, ON)
        self.assertIsNotNone(c)
        for x, z in c["checkpoints"]:
            self.assertTrue(R.on_driven_road(self.w, x, z), (x, z))
        for a, b in zip(c["checkpoints"], c["checkpoints"][1:]):
            _rt, pts = route_samples(self.w, a, b)
            self.assertTrue(all(R.on_driven_road(self.w, x, z) for x, z in pts), (a, b))

    def test_recommended_course(self):
        cps = RECOMMENDED["checkpoints"]
        self.assertEqual(cps[0], cps[-1])
        self.assertTrue(4 <= len(cps) - 1 <= 6)
        total = 0.0
        for x, z in cps:
            self.assertTrue(R.on_driven_road(self.w, x, z) and R._deep_xz(self.w, x, z), (x, z))
        for a, b in zip(cps, cps[1:]):
            rt, pts = route_samples(self.w, a, b)
            self.assertTrue(all(R.on_driven_road(self.w, x, z) for x, z in pts), (a, b))
            self.assertTrue(all(self.w.roads[ri].get("sp") == 50 for ri in rt.seg_road), (a, b))
            total += rt.length_m
        self.assertTrue(1200 <= total <= 3000, total)
        cfg = dict(ON, licence={"enabled": True, "course": dict(RECOMMENDED)})
        c = R.course_for(self.w, cfg)
        self.assertEqual((c["village"], c["checkpoints"]), ("Adenau", cps))
        secs = int(total / (50 / 3.6)) + 1                    # the whole loop at a 50 km/h average
        self.assertLessEqual(secs, c["time_limit_s"])
        self.assertEqual(R.check_course(c, {"secs": secs, "events": 0}, cfg), (True, ""))
        self.assertEqual(R.check_course(c, {"secs": 590, "events": 0}, cfg), (True, ""))

    def test_active_cameras_on_driven_road(self):
        cams = R.active_cameras(self.w, ON)
        driven = [c for c in self.w.cameras if R.on_driven_road(self.w, c["x"], c["z"])]
        self.assertTrue(0 < len(cams) <= len(driven) < len(self.w.cameras))
        for c in cams:
            self.assertTrue(R.on_driven_road(self.w, c["x"], c["z"]), c["id"])
        per = {}
        for c in cams:
            per[(c["village"], c["road"])] = per.get((c["village"], c["road"]), 0) + 1
        self.assertEqual(max(per.values()), 1)
        self.assertEqual([c["id"] for c in R.CameraWatch(self.w, ON).cams], [c["id"] for c in cams])


if __name__ == "__main__":
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        except Exception:
            pass
    unittest.main(verbosity=1)
