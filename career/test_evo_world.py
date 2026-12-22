"""Tests for evo_world.py (EVO Roleplay 6.0, agent WORLD, 2026-12-20).
Run: python test_evo_world.py [-v]. Synthetic worlds come from make_test_world; the real-data tests use the
eifel_world.json next to this file (skipped when it is missing). Runs itself at below-normal priority on Windows."""
import gzip
import json
import math
import os
import random
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
if os.name == "nt":                                   # DESIGN.md 0: tests at below-normal priority
    import ctypes
    ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)

import evo_world as ew  # noqa: E402

WORLD_FILE = os.path.join(HERE, "eifel_world.json")
CELLS_FILE = os.path.join(HERE, "eifel_cells.json")
_REAL = {}


def real_world():
    if "w" not in _REAL:
        _REAL["w"] = ew.load_world(WORLD_FILE)
    return _REAL["w"]


def kinds(route):
    return [s["kind"] for s in route.steps]


# --------------------------------------------------------------------------------------------- synthetic worlds
def t_junction():
    """Main road W-E along z=0 (junction at x=0), side road going NORTH (z negative) from the junction."""
    return ew.make_test_world([
        {"pts": [(-300, 0), (-100, 0), (0, 0), (100, 0), (300, 0)], "name": "Hauptstrasse", "c": 4, "sp": 50},
        {"pts": [(0, 0), (0, -100), (0, -300)], "name": "Bergweg", "c": 6},
    ], places=[("Nürburg", 0, 10), ("Adenau", 0, -290, "town")])


def roundabout_world():
    """Counter-clockwise (north-up map, right-hand traffic) roundabout radius 20 at the origin, 4 two-way arms.
    Ring order S -> E -> N -> W (z grows south)."""
    ring = []
    for i in range(17):                                # 0 = south (0, 20), then towards east, north, west
        a = math.pi / 2 - 2 * math.pi * i / 16         # angle in x/z: pi/2 = +z = south; decreasing = towards +x
        ring.append((round(20 * math.cos(a), 3), round(20 * math.sin(a), 3)))
    ring[-1] = ring[0]
    S, E, N, W = ring[0], ring[4], ring[8], ring[12]
    return ew.make_test_world([
        {"pts": ring, "rb": 1, "name": "Kreisel", "c": 3, "sp": 50},
        {"pts": [S, (S[0], 300)], "name": "Suedstrasse", "c": 3},
        {"pts": [E, (300, E[1])], "name": "Oststrasse", "c": 3},
        {"pts": [N, (N[0], -300)], "name": "Nordstrasse", "c": 3},
        {"pts": [W, (-300, W[1])], "name": "Weststrasse", "c": 3},
    ])


class Helpers(unittest.TestCase):
    def test_latlon_roundtrip_and_cells(self):
        for x, z in ((0, 0), (4021, 4804), (-2826.6, 10009.7)):
            la, lo = ew.to_latlon(x, z)
            x2, z2 = ew.from_latlon(la, lo)
            self.assertAlmostEqual(x, x2, places=6)
            self.assertAlmostEqual(z, z2, places=6)
        # z grows south => latitude falls; x grows east => longitude grows
        self.assertLess(ew.to_latlon(0, 1000)[0], ew.to_latlon(0, 0)[0])
        self.assertGreater(ew.to_latlon(1000, 0)[1], ew.to_latlon(0, 0)[1])
        self.assertEqual(ew.cell_id(49.9, 50.0), "0:1")
        self.assertEqual(ew.cell_id(-0.1, -50.1), "-1:-2")
        cs = ew.cells_between(0, 0, 120, 0)
        self.assertEqual(cs, ["0:0", "1:0", "2:0"])

    def test_heading_helpers(self):
        self.assertAlmostEqual(ew.heading_from_velocity(1, 0), 0.0)
        self.assertAlmostEqual(ew.heading_from_velocity(0, 1), math.pi / 2)   # south
        self.assertAlmostEqual(ew.heading_from_game(0.0), math.pi / 2)
        self.assertAlmostEqual(ew.heading_from_game(math.pi), -math.pi / 2)     # wrapped

    def test_fold_text(self):
        self.assertEqual(ew.fold_text("Nürburg"), "nurburg")
        self.assertEqual(ew.fold_text("Nürburg", True), "nuerburg")
        self.assertEqual(ew.fold_text("Mayener Straße"), "mayener strasse")
        self.assertEqual(ew.fold_text("  Café-Bar!! "), "cafe bar")
        self.assertEqual(ew.road_label({"ref": "B 257;B 410"}), "B 257 / B 410")
        self.assertEqual(ew.road_label({"name": "Hauptstraße", "ref": "B 257"}), "Hauptstraße")
        self.assertEqual(ew.road_label(None), "")

    def test_off_route_timer(self):
        tm = ew.OffRouteTimer()
        self.assertFalse(tm.update(50, 0.0))
        self.assertFalse(tm.update(50, 2.9))
        self.assertTrue(tm.update(50, 3.0))
        self.assertFalse(tm.update(10, 3.1))           # back on the route resets
        self.assertFalse(tm.update(50, 4.0))


class TestWorldHelper(unittest.TestCase):
    def test_make_test_world_connects_shared_points(self):
        w = t_junction()
        self.assertEqual(len(w.roads), 2)
        self.assertEqual(w.roads[0]["n"][2], w.roads[1]["n"][0])          # junction shares a node id
        self.assertEqual(w.roads[1]["sp"], 50)                              # class 6 default limit
        self.assertTrue(w.attribution.startswith("Map data"))
        self.assertEqual(w.bounds, (-300.0, -300.0, 300.0, 0.0))

    def test_make_test_world_items_and_gzip_load(self):
        w = ew.make_test_world([[(0, 0), (100, 0)]], places=[("Dorf", 0, 0)], fuel=[(10, 5)], pois=[("bakery", 50, 5)],
                               cameras=[(60, 0, 50, (1, 0))])
        self.assertEqual(w.fuel[0]["name"], "Fuel station Dorf")
        self.assertEqual(w.pois[0]["label"], "Bakery in Dorf")
        self.assertEqual(w.cameras[0]["limit"], 50)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "w.json.gz")
            with gzip.open(p, "wt", encoding="utf-8") as f:
                json.dump(w.data, f)
            w2 = ew.load_world(p)
        self.assertEqual(len(w2.roads), 1)
        self.assertEqual(w2.snap(50, 3)["road_index"], 0)
        self.assertEqual(len(ew.counted_cells(w2)), 3)                       # no cells file there: derived

    def test_road_length_and_box(self):
        w = t_junction()
        self.assertAlmostEqual(w.road_length(0), 600)
        self.assertAlmostEqual(w.road_length(1), 300)
        self.assertEqual(w.roads_in_box(-50, -50, 50, 50), [0, 1])
        self.assertEqual(w.roads_in_box(-50, -50, 50, 50, classes={6}), [1])
        self.assertEqual(w.roads_in_box(5000, 5000, 5100, 5100), [])

    def test_counted_cells_rules(self):
        w = ew.make_test_world([
            {"pts": [(0, 0), (200, 0)], "c": 4},                     # public: counted
            {"pts": [(0, 500), (200, 500)], "c": 8},                 # service: not counted
            {"pts": [(0, 1000), (200, 1000)], "c": 9},               # track: not counted
            {"pts": [(1000, 0), (1200, 0)], "c": 4},                 # public but outside the playable box
        ], playable=(-10, -10, 600, 1100))
        cells = ew.counted_cells(w)
        self.assertEqual(cells, {"0:0", "1:0", "2:0", "3:0", "4:0"})
        cells.add("x")                                               # callers get their own copy
        self.assertNotIn("x", ew.counted_cells(w))
        self.assertTrue(w.in_playable(5, 5))
        self.assertFalse(w.in_playable(1100, 0))


class TestSnap(unittest.TestCase):
    def test_snap_fields_and_limits(self):
        w = t_junction()
        s = w.snap(-150, 4)
        for k in ("road_index", "seg", "t", "dist", "limit", "name", "ref", "cls"):
            self.assertIn(k, s)
        self.assertEqual((s["road_index"], s["seg"], s["name"], s["limit"], s["cls"]), (0, 0, "Hauptstrasse", 50, 4))
        self.assertAlmostEqual(s["t"], 0.75)
        self.assertAlmostEqual(s["dist"], 4.0)
        self.assertEqual((s["x"], s["z"]), (-150, 0))
        self.assertIsNone(w.snap(-150, 30))                          # max_d 20 default
        self.assertIsNotNone(w.snap(-150, 30, max_d=40))
        self.assertEqual(w.limit_at(3, -200), 50)
        self.assertIsNone(w.limit_at(150, -150))

    def test_heading_breaks_ties_at_a_crossing(self):
        w = ew.make_test_world([
            {"pts": [(-200, 0), (0, 0), (200, 0)], "name": "EastWest", "sp": 70},
            {"pts": [(0, -200), (0, 0), (0, 200)], "name": "NorthSouth", "sp": 30},
        ])
        self.assertEqual(w.snap(1, 1, heading=0.0)["name"], "EastWest")              # driving east
        self.assertEqual(w.snap(1, 1, heading=math.pi)["name"], "EastWest")          # west: two-way road
        self.assertEqual(w.snap(1, 1, heading=math.pi / 2)["name"], "NorthSouth")    # driving south
        self.assertEqual(w.limit_at(1, 1, -math.pi / 2), 30)
        self.assertEqual(w.limit_at(1, 1, 0.1), 70)

    def test_heading_picks_the_carriageway(self):
        w = ew.make_test_world([
            {"pts": [(-500, 0), (500, 0)], "ow": 1, "name": "Eastbound", "c": 1, "sp": 130},
            {"pts": [(500, 8), (-500, 8)], "ow": 1, "name": "Westbound", "c": 1, "sp": 120},
        ])
        self.assertEqual(w.snap(0, 5, heading=0.0)["name"], "Eastbound")             # nearer to westbound, but east
        self.assertEqual(w.snap(0, 3, heading=math.pi)["name"], "Westbound")
        self.assertEqual(w.snap(0, 5)["name"], "Westbound")                          # no heading: nearest
        self.assertEqual(w.snap(0, 3, heading=math.pi / 2)["name"], "Eastbound")     # perpendicular: nearest


class TestRouting(unittest.TestCase):
    def test_turn_left_and_right_at_a_t_junction(self):
        w = t_junction()
        r = w.route((-250, 2), (0, -250))                # east along the main road, then north = LEFT
        self.assertEqual(kinds(r), ["turn_left", "arrive"])
        st = r.steps[0]
        self.assertEqual(st["road_name"], "Bergweg")
        self.assertAlmostEqual(st["dist_from_start"], 250, delta=0.5)
        self.assertEqual(r.points[st["at_index"]], [0.0, 0.0])
        self.assertAlmostEqual(r.length_m, 500, delta=0.5)
        r2 = w.route((250, 0), (0, -250))                # west, then north = RIGHT
        self.assertEqual(kinds(r2), ["turn_right", "arrive"])
        r3 = w.route((0, -250), (250, 0))                # south, then east = LEFT
        self.assertEqual(kinds(r3), ["turn_left", "arrive"])
        r4 = w.route((-250, 0), (250, 0))                # straight through: no instruction
        self.assertEqual(kinds(r4), ["arrive"])
        self.assertEqual(r.steps[-1]["at_index"], len(r.points) - 1)
        self.assertAlmostEqual(r.steps[-1]["dist_from_start"], r.length_m, delta=0.2)

    def test_eta_and_to_dict(self):
        w = t_junction()
        r = w.route((-250, 0), (250, 0))                 # 500 m at min(70 class 4, 50 limit) km/h = 36 s
        self.assertAlmostEqual(r.eta_s, 500 / (50 / 3.6), delta=0.1)
        d = r.to_dict()
        json.dumps(d)
        self.assertEqual(set(d), {"points", "length_m", "eta_s", "steps"})

    def test_keep_and_slight_and_bend(self):
        fork = ew.make_test_world([
            {"pts": [(0, 300), (0, 0)], "name": "Stamm"},
            {"pts": [(0, 0), (-60, -200)], "name": "Links"},
            {"pts": [(0, 0), (60, -200)], "name": "Rechts"},
        ])
        r = fork.route((0, 290), (-58, -195))
        self.assertEqual(kinds(r), ["keep", "arrive"])
        self.assertEqual(r.steps[0]["side"], "left")
        self.assertEqual(r.steps[0]["road_name"], "Links")
        r = fork.route((0, 290), (58, -195))
        self.assertEqual(r.steps[0]["side"], "right")
        slight = ew.make_test_world([
            {"pts": [(0, 300), (0, 0)], "name": "A"},
            {"pts": [(0, 0), (0, -300)], "name": "A"},
            {"pts": [(0, 0), (-170, -200)], "name": "B"},
        ])
        self.assertEqual(kinds(slight.route((0, 290), (-165, -195))), ["slight_left", "arrive"])
        bend = ew.make_test_world([
            {"pts": [(0, 300), (0, 0), (-100, -170)], "name": "Main"},
            {"pts": [(0, 0), (200, 0)], "name": "Side"},
        ])
        self.assertEqual(kinds(bend.route((0, 290), (-95, -160))), ["arrive"])      # just follow the bend
        self.assertEqual(kinds(bend.route((0, 290), (190, 0))), ["turn_right", "arrive"])

    def test_roundabout_exit_numbers(self):
        w = roundabout_world()
        cases = {(300.0, 0.0): (1, "Oststrasse"), (0.0, -300.0): (2, "Nordstrasse"), (-300.0, 0.0): (3, "Weststrasse")}
        for dest, (n, name) in cases.items():
            r = w.route((0, 290), (dest[0] * 0.95, dest[1] * 0.95))
            self.assertEqual(kinds(r), ["roundabout", "arrive"], dest)
            self.assertEqual(r.steps[0]["exit"], n, dest)
            self.assertEqual(r.steps[0]["road_name"], name)
            self.assertAlmostEqual(r.steps[0]["dist_from_start"], 270, delta=1)
        # the ring is one-way S -> E -> N -> W: from the west arm to the east arm passes S (exit 1), leaves at E (2)
        r = w.route((-290, 0), (290, 0))
        self.assertEqual((r.steps[0]["kind"], r.steps[0]["exit"]), ("roundabout", 2))

    def test_oneway_and_same_road(self):
        w = ew.make_test_world([{"pts": [(0, 0), (500, 0), (1000, 0)], "ow": 1}])
        r = w.route((100, 0), (600, 0))
        self.assertAlmostEqual(r.length_m, 500, delta=0.01)
        self.assertIsNone(w.route((600, 0), (100, 0)))                # against the one-way, no way round
        two = ew.make_test_world([{"pts": [(0, 0), (500, 0), (1000, 0)]}])
        self.assertAlmostEqual(two.route((600, 0), (100, 0)).length_m, 500, delta=0.01)
        self.assertAlmostEqual(two.route((100, 0), (100, 0)).length_m, 0, delta=0.01)
        # a loop makes the one-way case possible: around the block
        loop = ew.make_test_world([
            {"pts": [(0, 0), (500, 0), (1000, 0)], "ow": 1},
            {"pts": [(1000, 0), (1000, 200), (0, 200), (0, 0)]},
        ])
        r = loop.route((600, 0), (100, 0))
        self.assertAlmostEqual(r.length_m, 400 + 200 + 1000 + 200 + 100, delta=0.5)

    def test_heading_avoids_starting_backwards(self):
        w = ew.make_test_world([                          # two-way block; destination on the far side, 40 m nearer
            {"pts": [(0, 0), (1000, 0)], "name": "Unten"},     # when going back (west) than going on (east)
            {"pts": [(1000, 0), (1000, 200)], "name": "Ost"},
            {"pts": [(1000, 200), (0, 200)], "name": "Oben"},
            {"pts": [(0, 200), (0, 0)], "name": "West"},
        ])
        back = w.route((500, 0), (480, 200))
        self.assertAlmostEqual(back.length_m, 500 + 200 + 480, delta=0.5)
        self.assertEqual(w.roads[back.seg_road[1]]["name"], "West")
        fwd = w.route((500, 0), (480, 200), heading=0.0)      # driving east: carry on round the block
        self.assertAlmostEqual(fwd.length_m, 500 + 200 + 520, delta=0.5)
        self.assertEqual(w.roads[fwd.seg_road[1]]["name"], "Ost")
        self.assertAlmostEqual(w.route((500, 0), (480, 200), heading=math.pi).length_m, 1180, delta=0.5)
        self.assertLess(fwd.eta_s, 1220 / (70 / 3.6) + 0.1)  # the penalty is routing cost only, never in the ETA
        self.assertAlmostEqual(w.route((500, 0), (300, 0), heading=0.0).length_m, 200, delta=0.5)  # real U-turn

    def test_fastest_not_shortest(self):
        w = ew.make_test_world([
            {"pts": [(0, 0), (1000, 0)], "c": 6, "sp": 30, "name": "Dorfstrasse"},       # 1000 m @30 = 120 s
            {"pts": [(0, 0), (500, -500), (1000, 0)], "c": 2, "sp": 100, "name": "B 1"},  # 1414 m @90 = 57 s
        ])
        r = w.route((5, 0), (995, 0))
        self.assertGreater(r.length_m, 1350)
        self.assertIn("B 1", {w.roads[i]["name"] for i in r.seg_road})

    def test_tracks_only_when_destination_is_on_them(self):
        w = ew.make_test_world([
            {"pts": [(0, 0), (1000, 0)], "c": 9},                                     # straight farm track
            {"pts": [(0, 0), (500, 800), (1000, 0)], "c": 5, "name": "Landstrasse"},  # public detour 1887 m
            {"pts": [(1000, 0), (1000, 900)], "c": 9, "name": "Feldweg"},             # dead-end track
        ])
        r = w.route((0, 0), (1000, 0))
        self.assertTrue(all(w.roads[i]["c"] != 9 for i in r.seg_road))
        self.assertFalse(r.offroad)
        self.assertAlmostEqual(r.length_m, 2 * math.hypot(500, 800), delta=1)
        r = w.route((0, 0), (1003, 850))                                               # destination on the track
        self.assertTrue(r.offroad)
        self.assertEqual(w.roads[r.seg_road[-1]]["name"], "Feldweg")
        self.assertAlmostEqual(r.length_m, 2 * math.hypot(500, 800) + 850, delta=1)   # public, then the track

    def test_isolated_piece_routes_to_the_main_network(self):
        w = ew.make_test_world([
            {"pts": [(0, 0), (1000, 0), (2000, 0)], "name": "Hauptstrasse"},
            {"pts": [(1000, 0), (1000, 500)], "name": "Stich"},
            {"pts": [(1000, 560), (1000, 900)], "c": 9, "name": "Insel"},       # track piece connected to nothing
        ])
        r = w.route((10, 0), (1003, 700))                                     # destination on the island track
        self.assertIsNotNone(r)
        self.assertEqual(r.points[-1], [1000.0, 500.0])                       # nearest point of the main network
        self.assertAlmostEqual(r.end_gap_m, math.hypot(3, 200), delta=0.01)
        self.assertAlmostEqual(r.start_gap_m, 0, delta=0.01)
        self.assertEqual(w._graph["components"], 2)
        self.assertIsNotNone(w.route((1000, 700), (1990, 0)))                 # and back out of it

    def test_no_keep_when_staying_on_the_straightest_road(self):
        w = ew.make_test_world([
            {"pts": [(0, 300), (0, 0)], "name": "Hauptstrasse"},
            {"pts": [(0, 0), (0, -300)], "name": "Hauptstrasse"},
            {"pts": [(0, 0), (-100, -260)], "name": "Nebenweg", "c": 6},       # side street 21 deg to the left
        ])
        self.assertEqual(kinds(w.route((0, 290), (0, -290))), ["arrive"])
        r = w.route((0, 290), (-95, -250))
        self.assertEqual((r.steps[0]["kind"], r.steps[0]["side"]), ("keep", "left"))

    def test_unreachable_is_none(self):
        w = ew.make_test_world([[(0, 0), (100, 0)], [(5000, 0), (5100, 0)]])
        self.assertIsNone(w.route((10, 0), (5050, 0)))
        self.assertIsNone(w.route_km((10, 0), (5050, 0)))
        self.assertAlmostEqual(w.route_km((10, 0), (90, 0)), 0.08)

    def test_progress_and_reroute(self):
        w = ew.make_test_world([
            {"pts": [(0, 0), (500, 0), (1000, 0)], "name": "Hauptstrasse"},
            {"pts": [(500, 0), (500, -500)], "name": "Kirchweg"},
        ])
        r = w.route((10, 0), (500, -490))
        self.assertEqual(kinds(r), ["turn_left", "arrive"])
        p = r.progress(250, 3)
        self.assertAlmostEqual(p["dist_done"], 240, delta=0.5)
        self.assertAlmostEqual(p["dist_left"], r.length_m - 240, delta=0.5)
        self.assertEqual(p["next_step"]["kind"], "turn_left")
        self.assertAlmostEqual(p["dist_to_next"], 250, delta=0.5)
        self.assertAlmostEqual(p["off_route_m"], 3, delta=0.01)
        self.assertEqual(p["road_name"], "Hauptstrasse")
        p = r.progress(500, -200)
        self.assertEqual(p["next_step"]["kind"], "arrive")
        self.assertAlmostEqual(p["dist_to_next"], 290, delta=0.5)
        self.assertEqual(p["road_name"], "Kirchweg")
        self.assertFalse(r.progress(300, 60, t=10.0)["reroute"])
        self.assertAlmostEqual(r.progress(300, 60, t=11.0)["off_route_m"], 60, delta=0.01)
        self.assertTrue(r.progress(300, 70, t=13.0)["reroute"])
        self.assertFalse(r.progress(300, 1, t=13.5)["reroute"])
        end = r.progress(500, -490)
        self.assertAlmostEqual(end["dist_left"], 0, delta=0.01)
        self.assertEqual(end["next_step"]["kind"], "arrive")


class TestGameMap(unittest.TestCase):
    """Tester 2 (the owner 20/12 "use the real game map as gps"): roads where cars really drove in EVO win."""

    @staticmethod
    def two_ways():
        """A -> B along a short straight road (z = 0, 1.0 km) or a longer bend north (about 1.25 km)."""
        return ew.make_test_world([
            {"pts": [(0, 0), (250, 0), (500, 0), (750, 0), (1000, 0)], "name": "Kurz", "c": 4, "sp": 50},
            {"pts": [(0, 0), (150, -300), (500, -380), (850, -300), (1000, 0)], "name": "Lang", "c": 4, "sp": 50},
        ])

    @staticmethod
    def cells_along(pts):
        out = set()
        for (x0, z0), (x1, z1) in zip(pts[:-1], pts[1:]):
            out |= set(ew.cells_between(x0, z0, x1, z1))
        return out

    def test_no_data_means_every_road_counts(self):
        w = self.two_ways()
        self.assertEqual(w.game_cells, frozenset())
        self.assertTrue(w.point_known(5000, 5000))
        self.assertTrue(w.piece_known(0))
        self.assertIn("Kurz", [w.road_label(e[0]) for e in w.route((0, 0), (1000, 0)).edges])

    def test_the_gps_keeps_to_driven_roads_when_it_can(self):
        w = self.two_ways()
        lang = w.roads[1]["pts"]
        self.assertTrue(w.set_game_cells(self.cells_along(lang)))
        self.assertFalse(w.set_game_cells(self.cells_along(lang)))                # same cells: nothing to do
        self.assertTrue(w.piece_known(1))
        self.assertFalse(w.piece_known(0))
        self.assertFalse(w.point_known(500, 0))
        self.assertTrue(w.point_known(500, -380))
        r = w.route((0, 0), (1000, 0))
        self.assertEqual({w.road_label(e[0]) for e in r.edges if e[1] != e[2]}, {"Lang"})   # 39 % longer, but in the game
        self.assertGreater(r.length_m, 1300)
        w.set_game_cells(None)
        self.assertEqual({w.road_label(e[0]) for e in w.route((0, 0), (1000, 0)).edges}, {"Kurz"})

    def test_a_much_shorter_unknown_road_still_wins(self):
        w = ew.make_test_world([
            {"pts": [(0, 0), (500, 0), (1000, 0)], "name": "Kurz", "c": 4, "sp": 50},
            {"pts": [(0, 0), (0, -1500), (1000, -1500), (1000, 0)], "name": "Umweg", "c": 4, "sp": 50},
        ])
        w.set_game_cells(self.cells_along(w.roads[1]["pts"]))
        self.assertEqual({w.road_label(e[0]) for e in w.route((0, 0), (1000, 0)).edges}, {"Kurz"})   # 4 km vs 1 km

    def test_the_world_file_can_carry_the_cells(self):
        w = ew.World.from_dict({"roads": [], "game_cells": ["1:1", "2:1"]})
        self.assertEqual(w.game_cells, frozenset({"1:1", "2:1"}))
        self.assertTrue(w.point_known(75, 75))
        self.assertFalse(w.point_known(1000, 1000))

    def test_test_worlds_can_bake_cells(self):
        """2026-12-20 (6.1): make_test_world(game_cells=...) bakes the cells into the data like a real world file."""
        cells = self.cells_along([(0, 0), (1000, 0)])
        w = ew.make_test_world([{"pts": [(0, 0), (1000, 0)], "c": 4}], game_cells=cells)
        self.assertEqual(w.data["game_cells"], sorted(cells))
        self.assertEqual(w.game_cells, frozenset(cells))
        w.set_game_cells(cells | {"99:99"})                   # learned while driving: the baked list stays as it was
        self.assertEqual(w.data["game_cells"], sorted(cells))
        self.assertNotIn("game_cells", self.two_ways().data)  # no cells given: no key, every road counts


class TestSearch(unittest.TestCase):
    def world(self):
        return ew.make_test_world(
            [[(0, 0), (1000, 0)]],
            places=[("Nürburg", 0, 0), ("Nürburgring Süd", 900, 0, "hamlet"), ("Adenau", 500, 0, "town")],
            fuel=[(20, 0, "Nürburg"), (480, 0, "Adenau")],
            pois=[("bakery", 510, 2, "Adenau"), ("bakery", 30, 2, "Nürburg"), ("hotel", 40, 0, "Nürburg")],
            cameras=[(100, 0, 50, (1, 0)), (700, 0, 50, (-1, 0))])

    def test_find_accent_insensitive_and_ranked(self):
        w = self.world()
        for q in ("nurburg", "Nürburg", "NUERBURG", " nürburg "):
            hits = w.find(q)
            self.assertEqual(hits[0]["name"], "Nürburg", q)
            self.assertEqual(hits[0]["type"], "place")
        names = [h["name"] for h in w.find("nurburg")]
        self.assertLess(names.index("Nürburgring Süd"), names.index("Fuel station Nürburg"))   # name before village
        self.assertEqual(w.find("bakery adenau")[0]["village"], "Adenau")
        self.assertEqual(len(w.find("bakery adenau")), 1)
        self.assertEqual({h["type"] for h in w.find("tankstelle")}, {"fuel"})
        self.assertEqual([h["village"] for h in w.find("fuel", near=(470, 0))], ["Adenau", "Nürburg"])
        self.assertEqual(w.find(""), [])
        self.assertEqual(w.find("zzzz"), [])
        self.assertEqual(len(w.find("a", limit=2)), 2)

    def test_near(self):
        w = self.world()
        f = w.near(0, 0, "fuel", 1000)
        self.assertEqual([x["village"] for x in f], ["Nürburg", "Adenau"])
        self.assertAlmostEqual(f[0]["dist"], 20)
        self.assertEqual(f[0]["type"], "fuel")
        self.assertNotIn("dist", w.fuel[0])                                   # copies, the world is not touched
        self.assertEqual(len(w.near(0, 0, "fuel", 100)), 1)
        self.assertEqual([c["id"] for c in w.near(650, 0, "cameras", 100)], ["C1"])
        self.assertEqual([p["village"] for p in w.near(0, 0, "bakery", 2000)], ["Nürburg", "Adenau"])
        self.assertEqual(len(w.near(0, 0, "pois", 100)), 2)
        self.assertEqual(w.near(0, 0, "places", 600, limit=1)[0]["name"], "Nürburg")


# --------------------------------------------------------------------------------------------- the real Eifel world
@unittest.skipUnless(os.path.isfile(WORLD_FILE), "eifel_world.json not next to the test")
class TestRealWorld(unittest.TestCase):
    def test_every_camera_is_on_a_road_and_never_below_the_hud_limit(self):
        """the owner 2026-12-20 "Fix the cameras" (fix_cameras.py): a camera stands on a road (within the 12 m it fires
        at) and never asks for less than the limit the HUD shows on that spot."""
        w = real_world()
        self.assertGreater(len(w.cameras), 200)
        self.assertEqual(len({c["id"] for c in w.cameras}), len(w.cameras))
        for c in w.cameras:
            s = w.snap(c["x"], c["z"], heading=math.atan2(c["dir"][1], c["dir"][0]), max_d=12)
            self.assertIsNotNone(s, c["id"])
            if s["limit"] is not None:
                self.assertGreaterEqual(c["limit"], s["limit"], c["id"])

    @classmethod
    def setUpClass(cls):
        cls.w = real_world()
        cls.P = {p["name"]: p for p in cls.w.places}

    def test_loaded(self):
        w = self.w
        self.assertGreater(len(w.roads), 10000)
        self.assertIn("OpenStreetMap", w.attribution)
        self.assertEqual(w.calibration["kx"], w.data["calibration"]["kx"])
        self.assertIn("Nürburg", self.P)
        la, lo = w.to_latlon(self.P["Nürburg"]["x"], self.P["Nürburg"]["z"])
        self.assertAlmostEqual(la, 50.343, delta=0.01)                       # Nürburg is at about 50.34 N 6.95 E
        self.assertAlmostEqual(lo, 6.953, delta=0.01)

    def test_probe_start_snaps(self):
        s = self.w.snap(4021, 4804)
        self.assertIsNotNone(s)
        self.assertLess(s["dist"], 15)

    def test_snap_speed(self):
        rnd = random.Random(7)
        pts = []
        for _ in range(3000):
            r = rnd.choice(self.w.roads)
            p = rnd.choice(r["pts"])
            pts.append((p[0] + rnd.uniform(-15, 15), p[1] + rnd.uniform(-15, 15), rnd.uniform(-3, 3)))
        t0 = time.perf_counter()
        hit = sum(1 for x, z, h in pts if self.w.snap(x, z, h))
        avg_ms = (time.perf_counter() - t0) / len(pts) * 1000
        self.assertGreater(hit, 2900)
        self.assertLess(avg_ms, 1.0, "snap %.3f ms" % avg_ms)

    def test_nurburg_to_adenau(self):
        a, b = self.P["Nürburg"], self.P["Adenau"]
        r = self.w.route((a["x"], a["z"]), (b["x"], b["z"]))
        straight = math.hypot(a["x"] - b["x"], a["z"] - b["z"])
        self.assertGreater(r.length_m, 2000)
        self.assertLess(r.length_m, 15000)
        self.assertTrue(1.1 <= r.length_m / straight <= 2.0, r.length_m / straight)
        kmh = r.length_m / r.eta_s * 3.6
        self.assertTrue(30 <= kmh <= 110, kmh)
        self.assertFalse(r.offroad)
        self.assertTrue(all(self.w.roads[i]["c"] in ew.PUBLIC_CLASSES for i in r.seg_road))
        self.assertEqual(r.steps[-1]["kind"], "arrive")
        self.assertTrue(all(s["kind"] in ew.TURN_KINDS for s in r.steps))
        self.assertEqual([s["at_index"] for s in r.steps], sorted(s["at_index"] for s in r.steps))
        self.assertTrue(any(s["road_name"] for s in r.steps[:-1]))
        for s in r.steps:
            if s["kind"] == "roundabout":
                self.assertGreaterEqual(s["exit"], 1)
        # drive it: progress is monotonic and stays on the route
        last = -1
        for p in r.points[::5]:
            pr = r.progress(p[0] + 2, p[1] - 2)
            self.assertLess(pr["off_route_m"], 3)
            self.assertGreaterEqual(pr["dist_done"], last - 0.5)
            last = pr["dist_done"]
        self.assertGreater(r.progress(-3000, 3000)["off_route_m"], 1000)               # far west of the route

    def test_cross_map_route_speed(self):
        w = self.w
        w.build_graph()
        pb = w.playable
        inside = [p for p in w.places if w.in_playable(p["x"], p["z"])]
        nw = min(inside, key=lambda p: p["x"] + p["z"])
        se = max(inside, key=lambda p: p["x"] + p["z"])
        best = 9.0
        r = None
        for _ in range(3):
            t0 = time.perf_counter()
            r = w.route((nw["x"], nw["z"]), (se["x"], se["z"]))
            best = min(best, time.perf_counter() - t0)
        self.assertIsNotNone(r)
        self.assertGreater(r.length_m, 0.5 * math.hypot(se["x"] - nw["x"], se["z"] - nw["z"]))
        self.assertGreater(math.hypot(se["x"] - nw["x"], se["z"] - nw["z"]), 0.5 * math.hypot(pb[2] - pb[0], pb[3] - pb[1]))
        self.assertLess(best, 0.5, "cross-map route %.3f s" % best)

    def test_find_and_near(self):
        w = self.w
        for q in ("nurburg", "nuerburg", "Nürburg"):
            self.assertEqual(w.find(q)[0]["name"], "Nürburg")
        self.assertEqual(w.find("adenau")[0]["name"], "Adenau")
        fuel = w.find("fuel", near=(self.P["Nürburg"]["x"], self.P["Nürburg"]["z"]))
        self.assertEqual(fuel[0]["village"], "Nürburg")
        n = w.near(self.P["Nürburg"]["x"], self.P["Nürburg"]["z"], "fuel", 2000)
        self.assertTrue(n and n[0]["village"] == "Nürburg")
        cams = w.near(self.P["Adenau"]["x"], self.P["Adenau"]["z"], "camera", 1500)
        self.assertTrue(all(c["dist"] <= 1500 for c in cams))

    def test_counted_cells_match_the_file(self):
        w = self.w
        cells = ew.counted_cells(w)
        with open(CELLS_FILE, encoding="utf-8") as f:
            want = set(json.load(f))
        self.assertEqual(cells, want)
        self.assertEqual(len(cells), w.data["counted_cells"])
        derived = ew.counted_cells(w, recompute=True)                    # rebuilt from the roads: nearly the same
        self.assertGreater(len(derived & want) / len(derived | want), 0.995)
        ew.counted_cells(w, recompute=False)

    def test_threads_share_one_world(self):
        w = self.w
        a, b = self.P["Nürburg"], self.P["Adenau"]
        out = []

        def job():
            out.append(round(w.route((a["x"], a["z"]), (b["x"], b["z"])).length_m, 3))
        ts = [threading.Thread(target=job) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(len(set(out)), 1)



class RouteModeTest(unittest.TestCase):
    """GPS: fast, short and small roads on the real map."""

    def test_modes(self):
        import json
        import os
        import evo_world
        here = os.path.dirname(os.path.abspath(__file__))
        w = evo_world.World(json.load(open(os.path.join(here, "eifel_world.json"), encoding="utf-8")))
        pl = {p["name"]: (p["x"], p["z"]) for p in w.places}

        def big(rt):
            return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b, r in zip(rt.points, rt.points[1:], rt.seg_road)
                       if w.roads[r]["c"] <= 3)
        def unknown(rt):
            return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b, r in zip(rt.points, rt.points[1:], rt.seg_road)
                       if not w.piece_known(r))
        less = 0
        names = ("Adenau", "Barweiler", "Drees", "Welcherath", "Honerath", "Quiddelbach", "Wirft", "Meuspath")
        for a in names:
            for b in names:
                if a == b:
                    continue
                f, s, q = (w.route(pl[a], pl[b], mode=m) for m in ("fast", "short", "small"))
                for rt in (s, q):                                   # never onto roads that may not exist
                    self.assertLessEqual(unknown(rt), unknown(f) * 1.2 + 150, (a, b))
                if unknown(f) < 1 and unknown(s) < 1 and unknown(q) < 1:
                    self.assertLessEqual(s.length_m, min(f.length_m, q.length_m) + 60, (a, b))
                    self.assertLessEqual(big(q), big(f) + 60, (a, b))
                less += big(q) < big(f) - 200
        self.assertTrue(less, "small roads never made a difference")

if __name__ == "__main__":
    unittest.main()
