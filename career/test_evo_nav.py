"""evo_nav (22/12/2026): search, hidden places, nearest by road, following a player, two quick turns, faster
recalculating, the brake warning and the big map page (Tk root withdrawn, a made-up village, made-up names)."""
import json
import math
import os
import re
import tempfile
import unittest
from unittest import mock

import evo_i18n as I
import evo_i18n_es as ESBIG
import evo_nav as N
import evo_nav_data
import evo_rp as R
import evo_rp_app as A
import evo_world as W
import test_evo_rp_app as T

HERE = os.path.dirname(os.path.abspath(__file__))


class Say:
    enabled, failed = True, ""

    def __init__(self):
        self.said = []

    def say(self, text, key=None, every=0.0, now=None):
        self.said.append((now, text))
        return True

    def stop(self):
        pass

    def texts(self):
        return [t for _n, t in self.said]


def core_on(world, folder=None, voice=None):
    clock = T.Clock()
    core = A.RPCore(T.cfg(), act=lambda *a: "cid", clock=clock, voice=voice or Say(), bg=lambda fn: fn(),
                    state_path=os.path.join(folder, "rp_state.json") if folder else None)
    core.net = {"status": "ok", "error": ""}
    core.set_world(world, frozenset(W.counted_cells(world)), "test")
    core.driver_key = ""
    return core, clock


def toasts(core):
    return [t[1] for t in core.toasts]


def town(**kw):
    """B 257 west-east, two streets north, a garage that is near in a straight line but far by road."""
    roads = [{"pts": [[0, 0], [500, 0], [1000, 0], [1500, 0], [2000, 0]], "c": 2, "sp": 70, "ref": "B 257;B 410"},
             {"pts": [[500, 0], [500, 400], [500, 800]], "c": 5, "sp": 50, "name": "M\u00fchlenstra\u00dfe"},
             {"pts": [[2000, 0], [2000, 300], [0, 300]], "c": 5, "sp": 50, "name": "Umweg"}]
    return W.make_test_world(roads, places=[("N\u00fcrdorf", 500, 60), ("Weitweg", 9000, 9000)],
                             fuel=[(1500, 5, "N\u00fcrdorf")],
                             pois=[("garage", 100, 300, "N\u00fcrdorf"), ("garage", 700, 0, "N\u00fcrdorf"),
                                   ("hotel", 500, 700, "N\u00fcrdorf"), ("parking", 900, 0, "N\u00fcrdorf")], **kw)


def names(hits):
    return [h["name"] for h in hits]


class SearchTest(unittest.TestCase):
    def test_accents_road_numbers_streets_and_groups(self):
        core, clock = core_on(town())
        core.feed(T.sample(clock.t, 0, 0), True)
        find = lambda q: names(core.nav.find(q)[0])                                 # noqa: E731
        for q in ("nurdorf", "NUERDORF", "N\u00fcrdorf"):
            self.assertEqual(find(q)[0], "N\u00fcrdorf", q)
        for q in ("muhlenstrasse", "M\u00fchlenstra\u00dfe", "muehlen"):
            self.assertEqual(find(q), ["M\u00fchlenstra\u00dfe"], q)
        for q in ("B 257", "b257", "257"):
            self.assertEqual(find(q), ["B 257"], q)
        self.assertEqual(find("b410"), ["B 410"])
        self.assertEqual(find("tanken"), ["Fuel station N\u00fcrdorf"])
        self.assertEqual(find("gasolinera"), ["Fuel station N\u00fcrdorf"])
        self.assertEqual(find("schlafen"), ["Hotel in N\u00fcrdorf"])
        self.assertEqual(find("parkplatz"), ["Parking in N\u00fcrdorf"])
        self.assertEqual(find("werkstatt nurdorf"), ["Garage in N\u00fcrdorf"] * 2)
        self.assertNotIn("Umweg", find("nurdorf"))                                  # a village is not all its streets
        self.assertEqual(core.nav.find("  "), ([], False))
        self.assertEqual(core.nav.find("qqq"), ([], False))
        core.nav.save_point("Tre\u00f1po", 500, 100)
        self.assertEqual(find("trenpo"), ["Tre\u00f1po"])

    def test_only_driven_roads_and_it_says_so(self):
        core, clock = core_on(town(game_cells=sorted(set(W.cells_between(0, 0, 2000, 0)))))
        core.feed(T.sample(clock.t, 0, 0), True)
        self.assertEqual(core.nav.find("Umweg"), ([], True))
        self.assertEqual(core.nav.find("hotel"), ([], True))
        self.assertEqual(core.nav.find("muhlen"), ([], True))                       # only its corner is on the B 257
        self.assertEqual(names(core.nav.find("257")[0]), ["B 257"])

    def test_a_road_number_goes_to_its_nearest_point(self):
        core, clock = core_on(town())
        core.feed(T.sample(clock.t, 1450, 40), True)
        hit = core.nav.find("b257")[0][0]
        self.assertEqual((hit["x"], hit["z"]), (1500, 0))
        self.assertTrue(core.nav.go(hit))
        self.assertEqual((core.gps["name"], core.gps["x"]), ("B 257", 1500))

    def test_real_map(self):
        w = W.load_world(os.path.join(HERE, "eifel_world.json"))
        on = [min(c[0] for c in w._candidates(x, z, 30) or [(1e9,)]) for _i, x, z, _v in evo_nav_data.PARKING]
        self.assertLess(max(on), 4.0)                                               # every car park lies on a road
        core, clock = core_on(w)
        core.feed(T.sample(clock.t, 1537.0, 779.0), True)
        nav = core.nav
        for q in ("Adenau", "b257", "hauptstrasse", "fuel", "garage", "parking", "hotel", "food"):
            hits = nav.find(q)[0]
            self.assertTrue(hits, q)
            for h in hits:
                self.assertTrue(R.place_spot(w, h["x"], h["z"], 150), h)            # offered = beside driven road
        for cat in N.BY_ROAD:
            self.assertTrue(nav.nearest(cat))
            core._drain()
            best = w.route((1537.0, 779.0), (core.gps["x"], core.gps["z"])).length_m
            for h in nav.category(cat):
                p = core.place_at(h["x"], h["z"], 60)
                self.assertGreaterEqual(w.route((1537.0, 779.0), p).length_m + 1, best, (cat, h["name"]))


class GoTest(unittest.TestCase):
    def test_nearest_is_by_road_and_cant_get_there_takes_the_next(self):
        core, clock = core_on(town())
        core.feed(T.sample(clock.t, 100, 0, 0, 0.0), True)
        nav = core.nav
        self.assertEqual(nav.category("garage")[0]["x"], 100)                       # 300 m away, but 4 km by road
        self.assertTrue(nav.nearest("garage"))
        core._drain()
        self.assertEqual(core.gps["x"], 700)
        nav.cant()                                                                  # goes on with the next one
        core._drain()
        self.assertEqual(core.gps["x"], 100)
        nav.cant()
        core._drain()
        self.assertIsNone(core.gps)
        self.assertIn("No place left that you can reach.", toasts(core))
        self.assertEqual(nav.category("garage"), [])
        self.assertEqual(nav.find("garage")[0], [])

    def test_a_hidden_place_is_never_offered_again_and_can_come_back(self):
        with tempfile.TemporaryDirectory() as d:
            core, clock = core_on(town(), d)
            core.feed(T.sample(clock.t, 0, 0), True)
            core.board = [{"id": "a", "pickup": {"x": 1500, "z": 0}, "drops": []},
                          {"id": "b", "pickup": {"x": 0, "z": 0}, "drops": [{"x": 1490, "z": 3}]},
                          {"id": "c", "pickup": {"x": 0, "z": 0}, "drops": [{"x": 700, "z": 0}]}]
            core.nav.go(core.nav.find("fuel")[0][0])
            core.nav.cant()
            self.assertIsNone(core.gps)
            self.assertEqual([j["id"] for j in core.board], ["c"])
            self.assertIsNone(core.nearest_station())                               # the low fuel line too
            core.nav.save_point("Treff", 500, 100)
            again, clock = core_on(town(), d)                                       # the next start of the app
            again.feed(T.sample(clock.t, 0, 0), True)
            self.assertEqual(again.nav.find("fuel")[0], [])
            self.assertEqual(names(again.nav.find("treff")[0]), ["Treff"])
            again.nav.show_again(0)
            self.assertEqual(len(again.nav.find("fuel")[0]), 1)

    def test_a_broken_file_and_a_full_list(self):
        for bad in ("{", "[]", '{"points": 5, "hidden": [1, {"x": "a", "z": 2}, {"x": NaN, "z": 1}]}',
                    '{"points": [{"name": "A\\u0007B", "x": 1, "z": 2}]}',
                    '{"hidden": [{"x": 1%s, "z": 1}, {"x": 1e300, "z": 1}]}' % ("0" * 400), "[" * 100000):
            with tempfile.TemporaryDirectory() as d:
                with open(os.path.join(d, N.SAVE_FILE), "w") as f:
                    f.write(bad)
                core, _c = core_on(town(), d)
                self.assertEqual(core.nav.hidden, [])
                self.assertEqual(names(core.nav.points), ["A B"] if "A" in bad else [])
        core, _c = core_on(town())
        for i in range(N.MAX_POINTS):
            self.assertTrue(core.nav.save_point("", i, i))
        self.assertFalse(core.nav.save_point("one more", 0, 0))

    def test_no_car_and_no_road(self):
        core, clock = core_on(town())
        self.assertFalse(core.nav.nearest("fuel"))
        self.assertIn("Start driving first: the route starts at your car.", toasts(core))
        core.feed(T.sample(clock.t, 0, 0), True)
        core.world.route = lambda *a, **k: None
        core.nav.go({"type": "spot", "name": "Nowhere", "x": 5000, "z": 5000})
        for _ in range(3):
            clock.t += 0.1
            core.feed(T.sample(clock.t, 0, 0), True)
        self.assertIsNone(core.gps)
        self.assertIn("No road to Nowhere", toasts(core))

    def test_one_show_again_brings_a_place_beside_the_road_back(self):
        with tempfile.TemporaryDirectory() as d:
            core, clock = core_on(town(), d)
            core.feed(T.sample(clock.t, 0, 0), True)
            hit = core.nav.find("hotel")[0][0]
            core.nav.go(hit)
            core.gps.update(x=core.gps["x"], z=core.gps["z"] - 60.0)                # the road point is 60 m from it
            core.nav.cant()
            self.assertEqual(len(core.nav.hidden), 1)
            again, clock = core_on(town(), d)
            for z in (hit["z"], hit["z"] - 60.0):
                self.assertTrue(again.nav.is_hidden(hit["x"], z))
            again.nav.show_again(0)
            self.assertFalse(again.nav.is_hidden(hit["x"], hit["z"]))

    def test_no_road_to_the_old_target_leaves_the_new_one(self):
        core, clock = core_on(town())
        core.feed(T.sample(clock.t, 0, 0), True)
        waiting, route = [], core.world.route
        core.bg = waiting.append
        core.world.route = lambda *a, **k: None
        core.nav.go({"type": "spot", "name": "Nowhere", "x": 5000, "z": 5000})
        clock.t += 0.1
        core.feed(T.sample(clock.t, 0, 0), True)
        waiting.pop()()
        core.world.route = route
        core.nav.go({"type": "spot", "name": "Ziel", "x": 1900, "z": 0})
        clock.t += 0.1
        core.feed(T.sample(clock.t, 0, 0), True)
        self.assertEqual(core.gps["name"], "Ziel")
        self.assertEqual([t for t in toasts(core) if t.startswith("No road")], [])

    def test_a_new_pick_beats_a_search_that_still_runs(self):
        core, clock = core_on(town())
        core.feed(T.sample(clock.t, 0, 0), True)
        waiting = []
        core.bg = waiting.append
        core.nav.nearest("garage")
        core.nav.go(core.nav.find("hotel")[0][0])
        waiting[0]()
        core._drain()
        self.assertEqual(core.gps["name"], "Hotel in N\u00fcrdorf")


class FollowTest(unittest.TestCase):
    def test_the_target_moves_along(self):
        core, clock = core_on(town())
        say = core.voice
        f = T.Feeder(core, clock, 0.0, 0.0)
        core.others = [{"name": "Lena", "x": 500.0, "z": 300.0, "car": "Test GT"}]
        me = core.nav.players()[0]
        self.assertEqual((me["name"], round(me["dist"])), ("Lena", 583))
        self.assertTrue(core.nav.go(me))
        f.to(40, 0)
        first, key = core.route, core.route_key
        self.assertAlmostEqual(first.points[-1][1], 300, delta=1)
        for z in (400.0, 500.0, 600.0, 700.0):                                      # she drives on, I come closer
            core.others = [{"name": "Lena", "x": 500.0, "z": z}]
            f.to(f.x + 90, 0)
            self.assertIsNotNone(core.route)                                        # never without a line
        self.assertIsNot(core.route, first)
        self.assertEqual(core.route_key, key)
        self.assertAlmostEqual(core.route.points[-1][1], 700, delta=60)
        for to in ((400, 0), (500, 0), (500, 150), (500, 300), (500, 450), (500, 600)):
            core.others = [{"name": "Lena", "x": 500.0, "z": 700.0}]                # every answer is a new list
            f.to(*to)
        turns = [t for t in say.texts() if t.startswith("Now ")]
        self.assertEqual(turns, ["Now turn right onto M\u00fchlenstra\u00dfe."])    # once, however often it is routed
        f.to(500, 680)
        self.assertIsNone(core.gps)
        self.assertIn("You reached Lena.", say.texts())

    def test_a_player_who_goes_off_the_map(self):
        core, clock = core_on(town())
        f = T.Feeder(core, clock, 0.0, 0.0)
        core.others = [{"name": "Lena", "x": 500.0, "z": 700.0}]
        hit = core.nav.players()[0]
        core.nav.go(hit)
        f.stop(2)
        core.others = []
        f.stop(40)
        self.assertEqual(len([t for t in toasts(core) if t.startswith("Lena no longer shows")]), 1)
        self.assertEqual((core.gps["x"], core.gps["z"]), (500, 700))
        core.clear_gps()
        self.assertFalse(core.nav.go(hit))
        self.assertIsNone(core.gps)

    def test_an_old_list_is_not_a_player_who_is_still_there(self):
        core, clock = core_on(town())
        f = T.Feeder(core, clock, 0.0, 0.0)
        core.others = [{"name": "Lena", "x": 500.0, "z": 700.0}]
        core.nav.go(core.nav.players()[0])
        f.stop(40)                                                                  # the website does not answer
        self.assertEqual(len([t for t in toasts(core) if t.startswith("Lena no longer shows")]), 1)
        f.path([(500, 0), (500, 690)])
        self.assertIsNone(core.gps)
        self.assertNotIn("You reached Lena.", core.voice.texts())
        self.assertIn("You have arrived.", core.voice.texts())


class VoiceTest(unittest.TestCase):
    def drive(self, world, target, path, kmh=40.0):
        core, clock = core_on(world)
        f = T.Feeder(core, clock, *path[0])
        core.set_gps({"type": "spot", "name": "Ziel", "x": target[0], "z": target[1]})
        f.path(path[1:], kmh)
        return core, core.voice.texts()

    def test_two_quick_turns_are_one_line(self):
        w = W.make_test_world([{"pts": [[0, 0], [400, 0], [800, 0]], "name": "Alpha"},
                               {"pts": [[400, 0], [400, 60], [400, 400]], "name": "Beta"},
                               {"pts": [[400, 60], [900, 60]], "name": "Gamma"}])
        core, said = self.drive(w, (880, 60), [(0, 0), (400, 0), (400, 60), (880, 60)])
        self.assertIn("Now turn right onto Beta, then turn left.", said)
        self.assertTrue([t for t in said if re.match(r"In \d+ metres, turn right onto Beta, then turn left\.$", t)], said)
        self.assertIn("Now turn left onto Gamma.", said)
        self.assertLess(said.index("Now turn right onto Beta, then turn left."), said.index("Now turn left onto Gamma."))
        core, said = self.drive(w, (400, 390), [(0, 0), (400, 0), (400, 390)])      # no second turn: one turn only
        self.assertIn("Now turn right onto Beta.", said)

    def test_a_wide_junction_is_one_turn(self):
        core, _said = self.drive(town(), (1900, 0), [(0, 0), (10, 0)])
        a = {"kind": "turn_right", "road_name": "Beta", "dist_from_start": 400.0, "at_index": 1}
        b, c = dict(a, dist_from_start=410.0, at_index=2), dict(a, dist_from_start=460.0, at_index=3, road_name="Delta")
        core.route.steps[:] = [a, b, c, {"kind": "arrive", "dist_from_start": 700.0, "at_index": 4}]
        self.assertEqual(core.nav.words(a), "Turn right onto Beta, then turn right")
        self.assertEqual(core.nav.then(a), c)
        self.assertEqual(core.nav.step_id(b), core.nav.step_id(a))                  # not said a second time
        self.assertNotEqual(core.nav.step_id(c), core.nav.step_id(a))

    def test_the_roundabout_exit_and_the_turn_behind_it(self):
        ring = [(400 + 20 * math.cos(math.radians(a)), 20 * math.sin(math.radians(a))) for a in (180, 90, 0, -90, -180)]
        w = W.make_test_world([{"pts": [[0, 0], ring[0]], "name": "Alpha"}, {"pts": ring, "rb": 1, "ow": 1, "c": 4},
                               {"pts": [ring[1], [400, 300]], "name": "South"},
                               {"pts": [ring[2], [480, 0], [900, 0]], "name": "East"},
                               {"pts": [[480, 0], [480, -300]], "name": "Hill"}])
        _core, said = self.drive(w, (480, -290), [(0, 0)] + ring[:3] + [(480, 0), (480, -290)])
        self.assertIn("Now at the roundabout, take the second exit onto East, then turn left.", said)
        self.assertIn("Now turn left onto Hill.", said)


class RedoTest(unittest.TestCase):
    def test_another_road_recalculates_within_two_seconds(self):
        core, clock = core_on(town())
        f = T.Feeder(core, clock, 300.0, 0.0)
        core.nav.go({"type": "spot", "name": "Ziel", "x": 500, "z": 700})
        f.to(520, 0, 50)
        first = core.route
        x, t_off = 520.0, None
        while core.route is first and x < 900:                                      # straight on past the turn
            x += 1.4
            clock.t += 0.1
            core.feed(T.sample(clock.t, x, 0.0, 50.0, 0.0), True)
            if t_off is None and core.prog and core.prog["off_route_m"] > N.OFF_M:
                t_off = clock.t
        self.assertIsNot(core.route, first)
        self.assertLess(clock.t - t_off, 1.6)                                       # was: 40 m off, then 3 s
        self.assertIn("Recalculating.", core.voice.texts())

    def test_driving_back_says_turn_around_once(self):
        core, clock = core_on(W.make_test_world([{"pts": [[0, 0], [3000, 0]], "name": "Alpha"}]))
        f = T.Feeder(core, clock, 1000.0, 0.0)
        core.nav.go({"type": "spot", "name": "Ziel", "x": 2900, "z": 0})
        f.to(700, 0, 50)
        self.assertEqual(core.voice.texts().count("Turn around when it is safe."), 1)
        self.assertTrue(core.nav.turn_back)
        f.to(900, 0, 50)
        self.assertFalse(core.nav.turn_back)
        f.to(600, 0, 50)
        self.assertTrue(core.nav.turn_back)
        f.stop(2)
        core.nav.go({"type": "spot", "name": "Hinten", "x": 100, "z": 0})           # that way: no "turn around" there
        f.stop(2)
        self.assertFalse(core.nav.turn_back)

    def test_standing_or_a_little_off_changes_nothing(self):
        core, clock = core_on(town())
        f = T.Feeder(core, clock, 0.0, 0.0)
        core.nav.go({"type": "spot", "name": "Ziel", "x": 1900, "z": 0})
        f.to(100, 0)
        first = core.route
        f.to(300, 15)
        f.stop(5)
        self.assertIs(core.route, first)


class BrakeTest(unittest.TestCase):
    def world(self):
        return W.make_test_world([{"pts": [[0, 0], [1500, 0], [3000, 0]], "c": 3, "sp": 100, "ref": "L 10"},
                                  {"pts": [[1500, 0], [1500, 900]], "c": 5, "sp": 100, "name": "Seitenweg"}],
                                 places=[("Testdorf", 2100, 0)],
                                 cameras=[{"id": "C1", "x": 2000.0, "z": 0.0, "limit": 50, "dir": [1, 0],
                                           "village": "Testdorf", "road": "L 10"}])

    def run_at(self, kmh, gps=None):
        core, clock = core_on(self.world())
        self.assertEqual(len(core.cam_list), 1)
        f = T.Feeder(core, clock, 0.0, 0.0)
        if gps:
            core.nav.go({"type": "spot", "name": "Ziel", "x": gps[0], "z": gps[1]})
        hit, x = [], 0.0
        while x < 1990:
            x += kmh / 36.0
            clock.t += 0.1
            core.feed(T.sample(clock.t, x, 0.0, kmh, 0.0), True)
            if core.nav.brake_now(clock.t):
                hit.append(2000 - x)
        return core, hit, [t for t in core.voice.texts() if "amera" in t]

    def test_there_is_room_to_brake_with_and_without_a_route(self):
        for gps in (None, (2900, 0)):
            for kmh in (80.0, 130.0, 200.0):
                _core, hit, said = self.run_at(kmh, gps)
                v, vl = kmh / 3.6, 50 / 3.6
                self.assertGreater(hit[0], v * 1.0 + (v * v - vl * vl) / (2 * 4.0), (kmh, gps))    # 1 s + 4 m/s2
                self.assertLess(hit[0], 700)
                self.assertEqual(said.count("Brake! Camera, limit 50."), 1, said)
                self.assertLessEqual(len(said), 2)

    def test_no_brake_line_when_slow_enough_or_turning_off_before_it(self):
        _core, hit, said = self.run_at(54.0)
        self.assertEqual((hit, said), ([], ["Speed camera ahead. Limit 50."]))
        core, clock = core_on(self.world())
        T.Feeder(core, clock, 0.0, 0.0)
        core.nav.go({"type": "spot", "name": "Ziel", "x": 1500, "z": 800})           # the route leaves the road before it
        x = 0.0
        while x < 1480:
            x += 5.0
            clock.t += 0.1
            core.feed(T.sample(clock.t, x, 0.0, 180.0, 0.0), True)
            self.assertIsNone(core.nav.brake_now(clock.t))

    def test_a_new_route_never_uses_the_cameras_of_the_old_one(self):
        core, clock = core_on(self.world())
        T.Feeder(core, clock, 0.0, 0.0)
        for to, n in (((2900, 0), 1), ((1500, 800), 0)) * 20:
            core.route = None
            core.route = core.world.route((0.0, 0.0), to)
            self.assertEqual(len(core.nav._route_cams()), n)

    def test_a_brake_check_that_fails_stops_nothing(self):
        core, clock = core_on(self.world())
        core.nav._next_cam = lambda *a: 1 / 0
        core.feed(T.sample(clock.t, 1800.0, 0.0, 130.0, 0.0), True)
        self.assertIsNone(core.nav.brake)
        self.assertIsNotNone(core.cam_ahead)

    def test_realism_rules_off(self):
        core, hit, _said = self.run_at(130.0)
        core.rules_on = False
        core.nav.brake = {"t": 5.0}
        self.assertIsNone(core.nav.brake_now(5.0))


class SpanishTest(unittest.TestCase):
    def setUp(self):
        ex, tp = dict(ESBIG.TABLE["exact"]), dict(ESBIG.TABLE["templates"])
        for k, v in N.ES.items():
            (tp if "{0}" in k else ex).setdefault(k, v)
        I.load({"exact": ex, "templates": tp})
        self.addCleanup(I.load, ESBIG.TABLE)

    def test_spoken_lines(self):
        I.LANG = "es"
        self.addCleanup(setattr, I, "LANG", "en")
        ph = re.compile(r"\{\d\}")
        for en, es in N.ES.items():
            self.assertEqual(sorted(ph.findall(en)), sorted(ph.findall(es)), en)
        self.assertEqual(I.tr("Now turn left onto Bachweg, then turn right.").lower(),
                         "ahora gira a la izquierda hacia bachweg, luego gira a la derecha.")
        self.assertEqual(I.tr("In 300 metres, at the roundabout, take the second exit, then turn right.").lower(),
                         "en 300 metros, en la rotonda, toma la segunda salida, luego gira a la derecha.")
        self.assertEqual(I.tr("Brake! Camera, limit 50."), "\u00a1Frena! Radar, l\u00edmite 50.")
        self.assertEqual(I.tr("BRAKE 50 \u00b7 320 m"), "FRENA 50 \u00b7 320 m")


class PageTest(unittest.TestCase):
    SCREEN = (1280, 720)

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = T.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")

    def setUp(self):
        self.saved = (dict(T.ed.MENU_SCREENS), dict(T.ed.MENU_ART))
        clock = T.Clock()
        mode, mnet = T.demo_menu(self.root, clock)
        mode.ui = T.ed.MenuUI(mode, self.root, screen=self.SCREEN)
        mode.ui._build()
        w = town()
        self.rp = A.RPMode(T.cfg(), T.ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (1000, 0)], t0=clock())), menu=mode,
                           root=None, net=A.DemoRPNet(clock), act_net=mnet, clock=clock, demo=True,
                           loader=A.DemoLoader(w, frozenset(W.counted_cells(w)), "test"), hud=False, voice=A.Voice(False))
        self.rp.core.bg = lambda fn: fn()
        for _ in range(5):
            clock.t += 0.1
            self.rp.tick(clock.t)
        self.mode, self.ui, self.core = mode, mode.ui, self.rp.core
        self.page, self.nav = self.rp.page.navpage, self.core.nav
        self.core.others = [{"name": "Lena", "x": 900.0, "z": 300.0, "car": "Test GT"}]
        mode.go("rp_gps")

    def tearDown(self):
        for d, s in zip((T.ed.MENU_SCREENS, T.ed.MENU_ART), self.saved):
            d.clear()
            d.update(s)
        self.ui.win.destroy()

    def texts(self):
        cv, S = self.ui.cv, self.ui.S
        out = []
        for i in cv.find_all():
            if cv.type(i) == "text":
                t, b = cv.itemcget(i, "text"), cv.bbox(i)
                self.assertNotIn("could not be drawn", t)
                if t and b:
                    self.assertLessEqual(b[2], (T.ed.MENU_W - 10) * S, t)
                    self.assertLessEqual(b[3], T.ed.MENU_H * S, t)
                out.append(t)
        return out

    def screens(self):
        self.ui.render()
        yield "home"
        for what in [("cat", c[0]) for c in N.CATS] + [("players", None), ("points", None), ("hidden", None)]:
            self.page.show(self.ui, what)
            yield what
        self.nav.save_point("Treff", 500, 100)
        self.page.show(self.ui, ("points", None))
        self.page.choose(self.ui, self.nav.point_item(0))
        yield "a point"
        self.nav.go(self.nav.find("hotel")[0][0])
        self.page.choose(self.ui, self.nav.find("hotel")[0][0])
        yield "a route"
        self.nav.cant()
        self.page.show(self.ui, ("hidden", None))
        yield "a hidden one"
        self.nav.go(self.nav.players()[0])
        self.page.choose(self.ui, self.nav.players()[0])
        yield "a player"
        self.rp.page._search("zzz", self.ui)
        yield "nothing found"
        self.page.show(self.ui, ("official", None))
        yield "the game's places"
        for h in (next(o for o in self.nav.official() if o["official"] == k) for k in ("start", "attack")):
            self.page.choose(self.ui, h)
            yield h["name"]
        self.page.full(self.ui, True)
        yield "full screen"
        self.page.full(self.ui, False)

    def test_full_screen_and_back(self):
        self.ui.render()
        small = (int(self.page.mc["width"]), int(self.page.mc["height"]))
        self.page.full(self.ui, True)
        S = self.ui.S
        self.assertEqual((int(self.page.mc["width"]), int(self.page.mc["height"])), (int(N.BIG_W * S), int(N.BIG_H * S)))
        v = self.page._view()
        self.page.pick(self.ui, N.BIG_W * S / 2, N.BIG_H * S / 2)       # the middle of the map is the view's middle
        self.assertLess(math.hypot(self.page.sel["x"] - v[0], self.page.sel["z"] - v[1]), 60)
        self.assertTrue(self.nav.go(self.page.sel))
        self.page.full(self.ui, False)
        self.assertEqual((int(self.page.mc["width"]), int(self.page.mc["height"])), small)

    def test_the_games_places(self):
        rows = self.nav.official()
        self.assertEqual(len(rows), len({r["name"] for r in rows}))
        o = next(r for r in rows if r["name"] == "Barweiler")
        self.assertFalse(o["exact"])
        self.assertTrue(self.nav.go(o))
        self.core.sample = dict(self.core.sample, kmh=40.0)
        self.assertFalse(self.nav.set_spot("Barweiler"))                 # not while driving
        self.core.sample = dict(self.core.sample, kmh=0.0, x=12.0, z=34.0)
        self.assertTrue(self.nav.set_spot("Barweiler"))
        o = next(r for r in self.nav.official() if r["name"] == "Barweiler")
        self.assertEqual((o["x"], o["z"], o["exact"]), (12.0, 34.0, True))
        import tempfile
        with tempfile.TemporaryDirectory() as d:                         # kept on this PC
            self.nav.path = os.path.join(d, "rp_nav.json")
            self.nav._save()
            self.nav.spots = {}
            self.nav._load()
            self.assertEqual(self.nav.spots["Barweiler"], (12.0, 34.0))
            self.nav.path = None

    def test_the_games_teleport(self):
        nav, core = self.nav, self.core
        core.world.fuel[:] = []
        s = dict(core.sample, x=0.0, z=0.0, kmh=0.0)
        core.sample = s
        far = {"type": "spot", "name": "X", "x": 9000.0, "z": 0.0}
        core.prev_xz = (0.0, 0.0)
        core.share = True
        for x in (8600.0, 8610.0, 0.0):                                  # a jump there, a metre on, and back
            s = dict(s, t=s["t"] + 0.1, x=x)
            core.feed(s, True)
        self.assertEqual(nav.lands, [(8600.0, 0.0), (0.0, 0.0)])
        core.sample = dict(s, x=0.0)
        self.assertEqual(round(nav.tele_tip(far)[1]), 400)
        self.assertIsNone(nav.tele_tip(dict(far, x=900.0)))              # near enough to drive
        self.page.choose(self.ui, dict(far, id="", kind="spot", village="", known=True, dist=9000.0))
        self.assertTrue(any(t.startswith("Teleport in the game to") for t in self.texts()))
        self.page.full(self.ui, True)
        self.assertTrue(any(t.startswith("Teleport in the game to") for t in self.texts()))
        core.run = mock.Mock(finished=False)
        self.assertIsNone(nav.tele_tip(far))                             # a jump ends the job
        core.run = None

    def test_the_way_is_a_setting(self):
        self.rp.set_setting("rp_route", "small")
        self.assertEqual(self.rp.c["rp_route"], "small")
        self.assertIsNone(self.core.route_key)
        self.rp.set_setting("rp_route", "nonsense")
        self.assertEqual(self.rp.c["rp_route"], "small")

    def test_every_list_draws_and_is_in_spanish(self):
        ex, tp = dict(ESBIG.TABLE["exact"]), dict(ESBIG.TABLE["templates"])
        for k, v in N.ES.items():
            (tp if "{0}" in k else ex).setdefault(k, v)
        I.load({"exact": ex, "templates": tp})
        self.addCleanup(I.load, ESBIG.TABLE)
        self.addCleanup(setattr, I, "LANG", "en")
        for lang in ("en", "es"):
            I.LANG = lang
            I._CACHE.clear()
            for where in self.screens():
                got = self.texts()
                self.assertTrue(got, where)
                if lang == "es":
                    left = [t for t in got if any(re.search(r"\b%s\b" % w, t) for w in (
                        "you", "here", "route", "Route", "ROUTE", "the", "point", "Save", "SAVE", "STOP", "Drag", "player",
                        "parking lot", "Nobody", "road", "reach"))]
                    self.assertEqual(left, [], where)
            self.nav.points, self.nav.hidden, self.core.gps, self.page.sel, self.rp.page.found = [], [], None, None, None
            self.page.lst = ("home", None)
            self.ui.render()

    def ev(self, x, z):
        """The pixel of a game position on the map."""
        import types
        v, k, S = self.page._view(), self.page._scale(self.ui.S), self.ui.S
        return types.SimpleNamespace(x=N.MAP_W * S / 2 + (x - v[0]) * k, y=N.MAP_H * S / 2 + (z - v[1]) * k, delta=0)

    def test_click_go_save_and_delete(self):
        self.page._press(self.ev(1200, 8))
        self.page._release(self.ui, self.ev(1200, 8))
        self.assertEqual((self.page.sel["type"], self.page.sel["name"]), ("spot", "B 257 / B 410"))
        self.assertAlmostEqual(self.page.sel["x"], 1200, delta=5)
        self.assertEqual(self.page.sel["z"], 0)                                     # on the road, not beside it
        self.page._keep(self.ui, "Treff am Berg")
        self.assertEqual(names(self.nav.points), ["Treff am Berg"])
        self.assertIn("Treff am Berg", self.texts())
        self.page.pick(self.ui, *[getattr(self.ev(900, 300), a) for a in "xy"])      # a click on a player
        self.assertEqual(self.page.sel["type"], "player")
        self.nav.go(self.page.sel)
        self.assertEqual(self.core.gps["player"], "Lena")
        self.nav.del_point(0)
        self.assertEqual(self.nav.points, [])

    def test_drag_keeps_the_map_through_a_redraw_and_zoom_keeps_the_spot(self):
        v = self.page._view()
        x0, mc = v[0], self.page.mc
        a, k = self.ev(v[0], v[1]), self.page._scale(self.ui.S)
        self.page._press(a)
        a.x += 100
        self.page._move(a)
        self.assertTrue(self.page.drag)
        self.page._release(self.ui, a)
        self.assertAlmostEqual(v[0], x0 - 100 / k, places=3)
        self.ui.render()
        self.assertIs(self.page.mc, mc)
        b = self.ev(v[0], v[1])                                                     # the menu closes while dragging
        self.page._press(b)
        b.y += 50
        self.page._move(b)
        z0 = v[1]
        self.ui.render()
        self.assertIsNone(self.page.drag)
        self.assertAlmostEqual(v[1], z0 - 50 / k, places=3)
        at = (120.0, -60.0)
        spot = v[0] + at[0] / self.page._scale(self.ui.S)
        self.page.zoom(self.ui, -1, at)
        self.assertAlmostEqual(v[0] + at[0] / self.page._scale(self.ui.S), spot, places=3)
        for _ in range(20):
            self.page.zoom(self.ui, 1)
        self.assertEqual(v[2], len(N.ZOOMS) - 1)

    def test_search_results_follow_a_hidden_place_and_a_deleted_point(self):
        self.page.page._search("hotel", self.ui)
        hit = self.rp.page.found[1][0]
        self.page.choose(self.ui, hit)
        self.page._act(self.ui, self.nav.go, hit)
        self.page._act(self.ui, self.nav.cant)
        self.assertEqual(self.rp.page.found[1], [])
        self.assertIsNone(self.page.sel)
        for n, x in (("Treff A", 100), ("Treff B", 300), ("Treff C", 900)):
            self.nav.save_point(n, x, 0)
        self.page.page._search("treff", self.ui)
        self.nav.del_point(0)
        self.ui.render()
        self.assertEqual(sorted((h["id"], h["name"]) for h in self.rp.page.found[1]), [("M0", "Treff B"), ("M1", "Treff C")])

    def test_the_file_is_plain_json(self):
        with tempfile.TemporaryDirectory() as d:
            self.nav.path = os.path.join(d, "deeper", N.SAVE_FILE)
            self.nav.save_point("Treff", 1, 2)
            with open(self.nav.path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["points"], [{"name": "Treff", "x": 1.0, "z": 2.0}])


class PageTest1080(PageTest):
    SCREEN = (1920, 1080)


if __name__ == "__main__":
    unittest.main()
