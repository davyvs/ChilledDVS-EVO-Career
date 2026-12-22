"""The owner's map edits (evo_mapedit, 2026-12-22): the file and its history, the checks, the edited world (limits, closed
roads, cameras, hours, destinations, own points), the career's fines, the app's client and board. Made-up data; the last
class uses the real eifel_world.json. Run: python run_test.py test_evo_mapedit"""
import copy
import json
import math
import os
import random
import shutil
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_mapedit as M     # noqa: E402
import evo_rp as R          # noqa: E402
import evo_world as W       # noqa: E402

NOON = 1766404800.0          # 2025-12-22 12:00 UTC = 13:00 in Brussels
NIGHT = NOON + 10 * 3600     # 23:00 in Brussels


def world():
    """A 2 x 1 grid: the short way 0,0 -> 1000,0 is road 1 (2 halves), the way round goes over z = 400 (roads 3, 4, 5)."""
    return W.make_test_world(
        [{"id": 1, "pts": [[0, 0], [500, 0], [1000, 0]], "sp": 50, "c": 3, "ref": "L 1"},
         {"id": 2, "pts": [[1000, 0], [2000, 0]], "sp": 100, "c": 3, "ref": "L 1"},
         {"id": 3, "pts": [[0, 0], [0, 400]], "sp": 50, "c": 4}, {"id": 4, "pts": [[0, 400], [1000, 400]], "sp": 50, "c": 4},
         {"id": 5, "pts": [[1000, 400], [1000, 0]], "sp": 50, "c": 4},
         {"id": 6, "pts": [[2000, 0], [2000, 900]], "sp": 50, "c": 4, "ow": 1}],
        places=[("Adorf", 0, 0), ("Bedorf", 1000, 400), ("Cedorf", 2000, 0), ("Dedorf", 0, 400), ("Edorf", 1000, 0)],
        fuel=[(990, 5, "Edorf"), (10, 395, "Dedorf")], pois=[("bakery", 1005, 390, "Bedorf"), ("hotel", 1990, 5, "Cedorf")],
        cameras=[(200, 0, 50, (1, 0), "Adorf"), (1500, 0, 100, (1, 0), "Cedorf")])


def item(kind, **kw):
    base = {"limit": {"limit": 30, "parts": [{"r": 1, "p": [0.5, 1.5]}]}, "closed": {"parts": [{"r": 1, "p": [0.2, 0.8]}]},
            "camera": {"cam": "C0", "on": True, "x": 200, "z": 0, "limit": 50, "dir": [1, 0], "hours": None},
            "fuel": {"st": "F1", "on": True, "hours": ["06:00", "22:00"]},
            "dest": {"rule": "forbid", "x": 1000, "z": 400, "r": 60, "name": "Bedorf"},
            "point": {"name": "Meet", "icon": "meet", "x": 500, "z": 10}}[kind]
    return dict({"kind": kind}, **dict(base, **kw))


def doc(*items):
    return M.clean_doc({"v": 1, "rev": len(items), "items": [dict(i, id="e%d" % n, rev=n) for n, i in enumerate(items, 1)]})[0]


class FileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d, self.w = self.tmp.name, world()

    def tearDown(self):
        self.tmp.cleanup()

    def doc(self):
        return M.load(self.d)[0]

    def save(self, it, rev=None):
        return M.save(self.d, self.w, it, self.doc()["rev"] if rev is None else rev, NOON)

    def test_every_kind_saves_reads_back_and_goes_out_without_notes(self):
        for k in M.KINDS:
            row, _w = self.save(item(k, note="mine"))
            self.assertEqual(row["op"], "add")
        d = self.doc()
        self.assertEqual((d["rev"], [i["kind"] for i in d["items"]]), (6, list(M.KINDS)))
        out = M.export(self.d, {})
        self.assertNotIn("mine", json.dumps(out))
        self.assertEqual(M.clean_doc(out)[1], 0)
        self.assertEqual(M.export(self.d, {"map_edits": {"enabled": False}}), {"v": 1, "rev": 6, "items": []})

    def test_no_file_is_no_edits(self):
        self.assertEqual((M.load(self.d), M.export(self.d, {})), ((M.EMPTY, ""), None))

    def test_undo_redo_and_undo_of_an_older_change(self):
        self.save(item("limit"))
        self.save(item("point"))
        it = self.doc()["items"][0]
        self.save(dict(it, limit=70))
        self.assertEqual(M.undo(self.d, self.w, 3, NOON)["what"], "Limit 70")
        self.assertEqual(self.doc()["items"][-1]["limit"], 30)
        M.undo(self.d, self.w, 4, NOON, of=4)                                   # undo the undo
        self.assertEqual(self.doc()["items"][-1]["limit"], 70)
        with self.assertRaisesRegex(ValueError, "changed again later"):
            M.undo(self.d, self.w, 5, NOON, of=1)
        M.undo(self.d, self.w, 5, NOON, of=2)                                   # the point, in the middle
        self.assertEqual([i["kind"] for i in self.doc()["items"]], ["limit"])
        for _ in range(2):
            M.undo(self.d, self.w, self.doc()["rev"], NOON)
        self.assertEqual(self.doc()["items"], [])
        with self.assertRaisesRegex(ValueError, "nothing to undo"):
            M.undo(self.d, self.w, self.doc()["rev"], NOON)

    def test_undo_redo_undo_leaves_the_right_rows_standing(self):
        self.save(item("point"))
        self.save(item("limit"))
        M.undo(self.d, self.w, 2, NOON)
        self.assertEqual(M.undo(self.d, self.w, 3, NOON, of=3)["op"], "redo")
        M.undo(self.d, self.w, 4, NOON)                                         # the newest: the redo
        self.assertEqual([(h["op"], bool(h.get("undone"))) for h in self.doc()["history"]],
                         [("add", False), ("add", True), ("undo", False), ("redo", True), ("undo", False)])
        M.undo(self.d, self.w, 5, NOON)                                         # then the point
        self.assertEqual(self.doc()["items"], [])

    def test_a_removed_edit_comes_back_and_ids_are_never_used_twice(self):
        self.save(item("camera", cam=""))
        cam = self.doc()["items"][0]["cam"]
        M.remove(self.d, "e1", 1, NOON)
        self.save(item("camera", cam="", x=700))
        self.assertNotEqual(self.doc()["items"][0]["cam"], cam)
        M.undo(self.d, self.w, 3, NOON, of=2)
        self.assertEqual(len({i["cam"] for i in self.doc()["items"]}), 2)

    def test_two_windows(self):
        self.save(item("limit"))
        for fn in (lambda: self.save(item("point"), rev=0), lambda: M.remove(self.d, "e1", 0, NOON),
                   lambda: M.undo(self.d, self.w, 0, NOON)):
            with self.assertRaises(M.Conflict):
                fn()
        self.assertEqual(self.doc()["rev"], 1)

    def test_one_edit_per_camera_and_station(self):
        self.save(item("camera"))
        self.assertEqual(self.save(item("camera", limit=70))[0]["op"], "change")
        self.save(item("fuel"))
        self.save(item("fuel", hours=None))
        self.assertEqual(len(self.doc()["items"]), 2)
        with self.assertRaisesRegex(ValueError, "nothing changed"):
            self.save(item("fuel", hours=None))

    def test_broken_file_gives_the_copy_and_never_loses_it(self):
        self.save(item("limit"))
        self.save(item("point"))
        p = os.path.join(self.d, M.FILE)
        with open(p, "w") as f:
            f.write('{"v": 1, "rev": 2, "items": [')
        d, why = M.load(self.d)
        self.assertEqual(([i["kind"] for i in d["items"]], bool(why)), (["limit"], True))
        self.save(item("dest"))
        self.assertEqual((M.load(self.d)[1], self.doc()["rev"]), ("", 2))
        for q in (p, p + ".bak"):
            with open(q, "w") as f:
                f.write("[]")
        self.assertEqual(M.load(self.d)[0], M.EMPTY)
        with self.assertRaisesRegex(ValueError, "cannot be read"):
            self.save(item("dest"))

    def test_a_bad_item_in_the_file_costs_only_itself(self):
        self.save(item("limit"))
        p = os.path.join(self.d, M.FILE)
        with open(p) as f:
            raw = json.load(f)
        raw["items"] += [{"id": "e9", "kind": "camera", "x": "NaN"}, None, dict(raw["items"][0])]
        with open(p, "w") as f:
            json.dump(raw, f)
        d, why = M.load(self.d)
        self.assertEqual(len(d["items"]), 1)
        self.assertIn("3 edits", why)


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.w = world()

    def bad(self, it, text="", d=None, course=None):
        with self.assertRaisesRegex(ValueError, text):
            M.check_item(self.w, M.clean_item(it), d or M.EMPTY, course)

    def test_shapes(self):
        nan, inf = float("nan"), float("inf")
        for it in (None, [], {}, {"kind": "x"}, item("limit", limit=33), item("limit", limit=True), item("limit", limit="50"),
                   item("limit", limit=0), item("limit", limit=nan), item("limit", parts=[]), item("limit", parts=[{"r": 1}]),
                   item("limit", parts=[{"r": "1", "p": [0, 1]}]), item("limit", parts=[{"r": 1, "p": [1, 0]}]),
                   item("limit", parts=[{"r": 1, "p": [0, inf]}]), item("limit", parts=[{"r": 1, "p": [0, 1]}] * 61),
                   item("camera", dir=[0, 0]), item("camera", dir=[nan, 1]), item("camera", dir=None), item("camera", x=nan),
                   item("camera", on="yes"), item("camera", hours=["25:00", "06:00"]), item("camera", hours=["6", "7"]),
                   item("camera", hours="06:00"), item("camera", cam="a b"), item("fuel", st=""), item("dest", r=5),
                   item("dest", r=99999), item("dest", rule="maybe"), item("point", name=""), item("point", name="x" * 41),
                   item("point", name="a\u0000b"), item("point", x=1e9), item("limit", id="e1;")):
            with self.subTest(it=str(it)[:80]), self.assertRaises(ValueError):
                M.clean_item(it)

    def test_against_the_map(self):
        self.bad(item("limit", parts=[{"r": 99, "p": [0, 1]}]), "not on the map")
        self.bad(item("limit", parts=[{"r": 1, "p": [0, 7]}]), "not on the map")
        self.bad(item("camera", x=200, z=90), "on a road")
        self.bad(item("camera", cam="C99"), "unknown camera")
        self.bad(item("fuel", st="F99"), "unknown fuel")
        self.bad(item("point", x=500, z=9000), "300 m")
        self.bad(item("dest", x=1000, z=200, r=1500), "too few places")

    def test_a_locked_file_keeps_what_was_read_and_is_read_again(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        M.save(self.d, self.w, item("limit"), 0, NOON)
        M.save(self.d, self.w, item("point"), 1, NOON)
        M._FILES.clear()                                                        # a fresh process: only the .bak opens
        real, p = open, os.path.join(self.d, M.FILE)

        def locked(path, *a, **kw):
            if path == p:
                raise PermissionError(13, "in use")
            return real(path, *a, **kw)
        with mock.patch.object(M, "open", locked, create=True), mock.patch.object(M.time, "sleep"):
            self.assertEqual(M.load(self.d)[0]["rev"], 1)
        self.assertEqual((M.load(self.d)[0]["rev"], M.load(self.d)[1]), (2, ""))
        os.utime(p, (NOON, NOON))
        with mock.patch.object(M, "open", locked, create=True), mock.patch.object(M.time, "sleep"):
            self.assertEqual(M.load(self.d)[0]["rev"], 2)                       # what it had, not the older copy

    def test_the_licence_course_stays_possible_and_the_edits_stay_small(self):
        course = {"checkpoints": [[100, 0], [900, 0], [100, 0]], "time_limit_s": 600}
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        slow = item("limit", limit=5, parts=[{"r": 1, "p": [0, 2]}])
        with self.assertRaisesRegex(ValueError, "licence course"):
            M.save(d, self.w, slow, 0, NOON, course)
        self.assertEqual(M.load(d)[0], M.EMPTY)
        M.save(d, self.w, dict(slow, limit=30), 0, NOON, course)
        with mock.patch.object(M, "MAX_BYTES", 150), self.assertRaisesRegex(ValueError, "too big"):
            M.save(d, self.w, item("point", name="n" * 40), 1, NOON, course)

    def test_the_camera_goes_on_the_road_and_looks_along_it(self):
        it, warn = M.check_item(self.w, M.clean_item(item("camera", cam="", x=300, z=12, dir=[-0.5, 0.6])), M.EMPTY)
        self.assertEqual((it["x"], it["z"], it["dir"], it["village"], it["road"]), (300.0, 0.0, [-1.0, 0.0], "Adorf", "L 1"))
        self.assertEqual(warn, [])
        it, warn = M.check_item(self.w, M.clean_item(item("camera", cam="", x=2000, z=300, dir=[0, -1], limit=30)), M.EMPTY)
        self.assertEqual((it["dir"], len(warn)), ([0.0, 1.0], 2))               # one way; and another limit than the road

    def test_closing(self):
        _it, warn = M.check_item(self.w, M.clean_item(item("closed")), M.EMPTY)
        self.assertEqual(warn, [])                                              # there is a way round
        _it, warn = M.check_item(self.w, M.clean_item(item("closed", parts=[{"r": 2, "p": [0.2, 0.8]}])), M.EMPTY)
        self.assertIn("Cedorf", warn[0])
        self.bad(item("closed", parts=[{"r": 1, "p": [0, 2]}, {"r": 4, "p": [0, 1]}, {"r": 5, "p": [0, 1]}]), "cuts off")
        self.bad(item("closed"), "licence course", course={"checkpoints": [[200, 0], [900, 0]]})

    def test_two_clicks_make_a_section(self):
        parts, m, warn = M.section(self.w, (250, 5), (1500, -5))
        self.assertEqual(([(p["r"], p["p"]) for p in parts], m, warn), ([(1, [0.5, 2.0]), (2, [0.0, 0.5])], 1250.0, ""))
        self.assertEqual(M.road_at(self.w, 100, 3)[0]["p"], [0.0, 2.0])
        for a, b in (((0, 9000), (0, 0)), ((100, 0), (100, 0))):
            with self.assertRaises(ValueError):
                M.section(self.w, a, b)

    def test_a_section_finds_its_road_again_after_a_new_map_file(self):
        part = M.section(self.w, (250, 0), (750, 0))[0][0]
        new = W.make_test_world([{"id": 1, "pts": [[-100, 0], [0, 0], [200, 0], [500, 0], [1000, 0]]}])
        ri, lo, hi = M.locate(new, part)
        self.assertEqual([round(new._pos_xy(ri, p)[0], 6) for p in (lo, hi)], [250, 750])
        gone = W.make_test_world([{"id": 1, "pts": [[0, 500], [1000, 500], [1500, 500]]}])
        self.assertIsNone(M.locate(gone, part))
        self.assertEqual(M.EditedWorld(gone, doc(item("closed", parts=[part]))).skipped, ["e1"])


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.w = world()

    def on(self, *items, at=NOON):
        return M.apply(self.w, doc(*items), at, R)

    def test_limits(self):
        e = self.on(item("limit"), item("limit", limit=70, parts=[{"r": 1, "p": [1.0, 1.2]}]))
        self.assertEqual([e.limit_at(x, 0) for x in (100, 300, 550, 700, 900, 1500)], [50, 30, 70, 30, 50, 100])
        self.assertEqual([self.w.limit_at(x, 0) for x in (100, 300)], [50, 50])
        a, b = self.w.route((0, 0), (1000, 0)), e.route((0, 0), (1000, 0))
        self.assertAlmostEqual(a.eta_s, 72.0, 3)
        self.assertAlmostEqual(b.eta_s, 500 / (50 / 3.6) + 400 / (30 / 3.6) + 100 / (70 / 3.6), 3)

    def test_closed_road_goes_round_and_never_breaks_a_route(self):
        e = self.on(item("closed"))
        self.assertEqual(e.route((0, 0), (1000, 0)).length_m, 1800.0)
        self.assertEqual(e.route((450, 0), (0, 0)).length_m, 2350.0)            # already past it: round, not through
        self.assertEqual(e.route((50, 0), (480, 0)).length_m, 50 + 1800 + 520)  # start and end on the same road
        self.assertAlmostEqual(e.route((0, 0), (250, 0)).length_m, 250)         # the destination is inside
        self.assertEqual(self.w.route((0, 0), (1000, 0)).length_m, 1000.0)
        e = self.on(item("closed", parts=[{"r": 2, "p": [0.2, 0.8]}]))          # the only road to Cedorf
        rt = e.route((0, 0), (2000, 0))
        self.assertEqual((rt.length_m, e.uses_closed(rt)), (2000.0, True))
        self.assertEqual((e.closed_ahead(1010, 0, 0.0), e.closed_ahead(1010, 0, math.pi)), (190.0, None))
        self.assertAlmostEqual(e.closed_ahead(1900, 0, math.pi), 100.0, 3)

    def test_random_edits_never_lose_a_route(self):
        rnd = random.Random(5)
        for _ in range(60):
            its = []
            for _k in range(rnd.randint(1, 6)):
                ri = rnd.randint(1, 6)
                a, b = sorted(rnd.uniform(0, 2 if ri == 1 else 1) for _i in (0, 1))
                if b - a > 0.01:
                    its.append(item(rnd.choice(("limit", "closed")), limit=rnd.randrange(5, 135, 5), parts=[{"r": ri, "p": [a, b]}]))
            e = self.on(*its)
            for _k in range(6):
                p, q = ((rnd.uniform(-50, 2050), rnd.uniform(-50, 900)) for _i in (0, 1))
                base, got = self.w.route(p, q), e.route(p, q)
                self.assertEqual(base is None, got is None)
                self.assertEqual(self.w.route_km(p, q), e.route_km(p, q))

    def test_cameras_and_hours(self):
        def fine(e, x0, x1, z=0):
            cw = R.CameraWatch(e, {"enabled": True, "cameras": {"enabled": True, "active": {"driven_only": False}}})
            got = [cw.feed(t, x0 + (x1 - x0) * t / 10, z, 90, None) for t in range(11)]
            return [(f["cam_id"], f["limit"]) for g in got for f in g]
        self.assertEqual(fine(self.w, 100, 400), [("C0", 50)])
        self.assertEqual(fine(self.on(item("camera", limit=70)), 100, 400), [("C0", 70)])
        self.assertEqual(fine(self.on(item("camera", on=False)), 100, 400), [])
        self.assertEqual(fine(self.on(item("camera", dir=[-1, 0])), 100, 400), [])
        self.assertEqual(fine(self.on(item("camera", dir=[-1, 0])), 400, 100), [("C0", 50)])
        self.assertEqual(fine(self.on(item("camera", cam="M9", x=700)), 100, 900), [("C0", 50), ("M9", 50)])
        h = item("camera", hours=["22:00", "06:00"])
        self.assertEqual((fine(self.on(h), 100, 400), fine(self.on(h, at=NIGHT), 100, 400)), ([], [("C0", 50)]))
        self.assertNotEqual(M.signature(doc(h), NOON), M.signature(doc(h), NIGHT))

    def test_opening_hours(self):
        self.assertEqual(M.brussels_minute(NOON), 13 * 60)
        for t in (NOON, NOON + 86400 * 100, NOON + 86400 * 200, 1774745999, 1774746000, 1792889999, 1792890000):
            self.assertEqual(M.brussels_minute(t), int((t + R.brussels_offset_s(t)) % 86400 // 60))
        for hrs, m, want in ((None, 0, True), (["06:00", "22:00"], 359, False), (["06:00", "22:00"], 360, True),
                             (["06:00", "22:00"], 1320, False), (["22:00", "06:00"], 10, True), (["22:00", "06:00"], 700, False)):
            self.assertEqual(M.is_open(hrs, m), want)
        day, night = self.on(item("fuel")).near(0, 0, "fuel", 5000)[1], self.on(item("fuel"), at=NIGHT).near(0, 0, "fuel", 5000)[1]
        self.assertEqual((M.hours_text(day), M.hours_text(night)), ("open until 22:00", "closed until 06:00"))
        self.assertEqual(len(self.on(item("fuel", on=False)).near(0, 0, "fuel", 5000)), 1)

    def test_search_and_places(self):
        e = self.on(item("dest"), item("point", name="Bedorf meet"), item("dest", rule="prefer", x=1990, z=0, r=100))
        self.assertEqual([h["name"] for h in e.find("bedorf")], ["Bedorf meet"])
        self.assertTrue(e.find("bedorf")[0]["own"])
        self.assertNotIn("Bedorf", [p["name"] for p in e.near(0, 0, "place", 9000)])
        self.assertEqual([p["name"] for p in e.near(0, 0, "own", 9000)], ["Bedorf meet"])
        self.assertIn("Bedorf", [h["name"] for h in self.w.find("bedorf")])

    def test_jobs_are_the_same_jobs(self):
        cfg = {"enabled": True, "jobs": {"enabled": True, "leg_km": {k: [0.1, 9] for k in ("delivery", "taxi", "convoy")}}}
        e = self.on(item("limit"), item("closed"), item("point"), item("dest"), item("camera"))
        for day in ("2026-12-22", "2026-12-23"):
            jobs = R.make_jobs(self.w, cfg, day, "aa")
            self.assertTrue(jobs)
            self.assertEqual(R.make_jobs(e, cfg, day, "aa"), jobs)              # ids, km, pay: the career's numbers
            kept = M.filter_jobs(e, copy.deepcopy(jobs))
            self.assertTrue(all(j in jobs for j in kept))
            self.assertFalse([j for j in kept for s in [j["pickup"]] + j["drops"] if s["village"] == "Bedorf"])
        self.assertIs(M.filter_jobs(self.w, jobs), jobs)
        e = self.on(item("dest", rule="prefer", x=2000, z=0))
        kept = M.filter_jobs(e, jobs)
        there = [any(s["village"] == "Cedorf" for s in [j["pickup"]] + j["drops"]) for j in kept]
        self.assertEqual((there, len(kept)), (sorted(there, reverse=True), len(jobs)))

    def test_average_checks_over_an_edited_road_are_off(self):
        cfg = {"enabled": True, "cameras": {"enabled": True, "average": {"enabled": True, "auto": 1, "min_km": 0.5}}}
        self.assertEqual(len(R.CameraWatch(self.w, cfg).sections), 1)
        sec = R.average_sections(self.w, cfg)[0]
        for it, off in ((item("limit", parts=[{"r": 2, "p": [0.4, 0.5]}]), True), (item("closed", parts=[{"r": 2, "p": [0.4, 0.5]}]), True),
                        (item("limit", limit=100, parts=[{"r": 2, "p": [0, 1]}]), False), (item("closed"), False), (item("point"), False)):
            self.assertEqual(M.section_off(self.w, doc(it), sec), off, it)
            self.assertEqual(len(R.CameraWatch(self.on(it), cfg).sections), 0 if off else 1)
            self.assertEqual(len(R.CameraWatch(M.agreed(R, self.w.data, doc(it)), cfg).sections), 0 if off else 1)

    def test_the_websites_own_watch_leaves_edited_cameras_out(self):
        got = M.agreed(R, self.w.data, doc(item("camera", limit=30), item("camera", cam="M4", x=700)))
        cfg = {"enabled": True, "cameras": {"enabled": True, "active": {"driven_only": False}}}
        self.assertEqual([c["id"] for c in R.active_cameras(got, cfg)], ["C1"])


class FineTests(unittest.TestCase):
    BASE = {"id": "C0", "x": 200.0, "z": 0.0, "limit": 50, "dir": [1, 0]}

    def go(self, it, rev=0, base=BASE, at=NOON):
        cam, shown = M.fine_camera(doc(it), it["cam"], rev, base, at)
        return cam["limit"], shown

    def test_rules(self):
        self.assertEqual(M.fine_camera(M.EMPTY, "C0", 0, self.BASE, NOON), (self.BASE, 50))
        self.assertEqual(M.fine_camera(M.EMPTY, "C9", 0, None, NOON), (None, None))
        self.assertEqual(self.go(item("camera", limit=30), 1), (30, 30))
        self.assertEqual(self.go(item("camera", limit=30), 0), (50, 50))         # an old app shows 50: judged at 50
        self.assertEqual(self.go(item("camera", limit=70), 0), (70, 50))
        self.assertEqual(self.go(item("camera", hours=["22:00", "06:00"]), 1), (50, 50))   # that app knows the hours
        self.assertEqual(self.go(item("camera", cam="M9"), 1, None), (50, 50))
        for it, rev, base in ((item("camera", on=False), 1, self.BASE), (item("camera", on=False), 0, self.BASE),
                              (item("camera", hours=["22:00", "06:00"]), 0, self.BASE), (item("camera", x=400), 0, self.BASE),
                              (item("camera", dir=[-1, 0]), 0, self.BASE), (item("camera", cam="M9"), 0, None)):
            with self.assertRaisesRegex(ValueError, "no fine"):
                self.go(it, rev, base)
        d = doc(item("point"), item("camera"))
        with self.assertRaisesRegex(ValueError, "a moment ago"):
            M.fine_camera(d, "C0", 1, self.BASE, NOON)


class Answer:
    def __init__(self, d, etag='"m1"'):
        self.raw, self.headers = d if isinstance(d, bytes) else json.dumps(d).encode(), {"ETag": etag}

    def read(self, n):
        return self.raw[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path, self.w, self.asked, self.answers = os.path.join(self.tmp.name, "e.json"), world(), [], []

    def tearDown(self):
        self.tmp.cleanup()

    def opener(self, req, timeout=0):
        self.asked.append(req.get_header("If-none-match"))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    def client(self):
        return M.Client("https://x.test/evo/map-edits.json", self.path, R, lambda fn: fn(), self.opener)

    def test_edits_come_in_change_and_survive_trouble(self):
        c = self.client()
        self.assertIsNone(c.poll(None, NOON))
        self.answers = [Answer(M.public_doc(doc(item("limit")))), urllib.error.HTTPError("u", 304, "", {}, None), Answer(b"<html>"),
                        OSError("down"), Answer(M.public_doc(M.EMPTY))]
        c.poll(self.w, NOON)
        got, rev = c.poll(self.w, NOON + 1)
        self.assertEqual((got.limit_at(300, 0), rev), (30, 1))
        for t in (301, 602, 723):                                               # not changed, nonsense, offline
            self.assertIsNone(c.poll(self.w, NOON + t))
            self.assertIsNone(c.poll(self.w, NOON + t + 1))
        self.assertEqual(self.asked, [None, '"m1"', '"m1"', '"m1"'])
        off = M.Client("", self.path, R, lambda fn: fn(), self.opener)          # started offline: the saved copy
        off.poll(self.w, NOON)
        self.assertEqual(off.poll(self.w, NOON + 1)[0].limit_at(300, 0), 30)
        c.poll(self.w, NOON + 900)
        self.assertEqual(c.poll(self.w, NOON + 901), (self.w, 0))               # all edits gone: the plain map

    def test_hours_change_without_the_website(self):
        c = self.client()
        self.answers = [Answer(M.public_doc(doc(item("fuel"))))] + [OSError()] * 9
        c.poll(self.w, NOON)
        self.assertTrue(c.poll(self.w, NOON + 1)[0].fuel[0]["open"])
        c.poll(self.w, NIGHT)
        self.assertFalse(c.poll(self.w, NIGHT + 1)[0].fuel[0]["open"])


class AdminTests(unittest.TestCase):
    def test_the_page_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            w, dirty, lock = world(), os.path.join(d, "x.dirty"), threading.Lock()
            c = types.SimpleNamespace(HERE=d, config=lambda: {}, rp_world=lambda cfg: w, _rp_mod=lambda n="evo_rp": R,
                                      local_day=lambda t: "2026-12-22", locked=lambda: lock, _dirty_path=lambda: dirty)
            got = M.admin(c, {"action": "section", "a": [100, 0], "b": [900, 0]})
            self.assertEqual((got["m"], got["lines"][0][0]), (800, [100.0, 0.0]))
            self.assertFalse(os.path.exists(dirty))
            r = M.admin(c, {"action": "save", "rev": 0, "item": {"kind": "limit", "limit": 30, "parts": got["parts"]}})
            self.assertEqual((r["rev"], r["message"], os.path.exists(dirty)), (1, "Saved: Limit 30", True))
            st = M.state(d, {}, w, R)
            self.assertEqual((st["rev"], st["items"][0]["lines"], st["stale"], len(st["history"])),
                             (1, [[[100.0, 0.0], [500.0, 0.0], [900.0, 0.0]]], [], 1))
            self.assertEqual(M.admin(c, {"action": "undo", "rev": 1})["rev"], 2)
            for body in ({}, {"action": "save"}, {"action": "save", "rev": True}, {"action": "drop", "rev": 2},
                         {"action": "remove", "rev": 2, "id": "e1"}, {"action": "undo", "rev": 2, "of": "1"},
                         {"action": "section", "a": [1], "b": None}, {"action": "road", "a": ["x", "y"]}):
                with self.assertRaises(ValueError):
                    M.admin(c, body)
            json.loads(M.map_json(w))


class SpanishTests(unittest.TestCase):
    def test_every_player_text_has_spanish(self):
        for t in list(M.ICON_NAMES.values()) + ["Road closed ahead", "open until {0}", "closed until {0}"]:
            self.assertTrue(M.ES.get(t), t)


@unittest.skipUnless(os.path.isfile(os.path.join(HERE, "eifel_world.json")), "no world file")
class RealMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = W.load_world(os.path.join(HERE, "eifel_world.json"))
        with open(os.path.join(HERE, "PROPOSED_ROLEPLAY.json"), encoding="utf-8") as f:
            cls.cfg = json.load(f)["roleplay"]

    def test_close_a_main_road(self):
        w = self.w
        towns = {p["name"]: (p["x"], p["z"]) for p in w.places}
        a, b = towns["Adenau"], towns["Meuspath"]
        plain = w.route(a, b)
        mid = plain.edges[len(plain.edges) // 2]
        part = M._part(w, mid[0], *sorted(mid[1:]))
        with tempfile.TemporaryDirectory() as d:
            M.save(d, w, {"kind": "closed", "parts": [part]}, 0, NOON, R.course_for(w, self.cfg))
            e = M.apply(w, M.load(d)[0], NOON, R)
        got = e.route(a, b)
        self.assertIsNotNone(got)
        self.assertTrue(e.uses_closed(plain))
        jobs = R.make_jobs(w, self.cfg, "2026-12-22", "aa")
        self.assertEqual(R.make_jobs(e, self.cfg, "2026-12-22", "aa"), jobs)
        self.assertTrue(M.filter_jobs(e, jobs))
        self.assertEqual(R.course_for(e, self.cfg), R.course_for(w, self.cfg))

    def test_the_real_licence_course_can_be_slow_but_not_impossible(self):
        co = R.course_for(self.w, self.cfg)
        cps = co["checkpoints"]
        parts = [M._part(self.w, ri, *sorted((p, q))) for a, b in zip(cps, cps[1:]) for ri, p, q in self.w.route(a, b).edges
                 if self.w._pos_len(ri, max(p, q)) - self.w._pos_len(ri, min(p, q)) > 1]
        with tempfile.TemporaryDirectory() as d:
            M.save(d, self.w, {"kind": "limit", "limit": 30, "parts": parts}, 0, NOON, co)
            with self.assertRaisesRegex(ValueError, "licence course"):
                M.save(d, self.w, {"kind": "limit", "limit": 5, "parts": parts}, 1, NOON, co)

    def test_an_edit_leaves_every_other_camera_alone(self):
        base = {c["id"] for c in R.active_cameras(self.w, self.cfg)}
        cam = next(c for c in self.w.cameras if c["id"] in base)
        it = {"kind": "camera", "cam": cam["id"], "x": cam["x"], "z": cam["z"], "limit": cam["limit"], "dir": cam["dir"], "on": False}
        e = M.apply(self.w, doc(it), NOON, R)
        self.assertEqual({c["id"] for c in R.active_cameras(e, self.cfg)}, base - {cam["id"]})


if __name__ == "__main__":
    unittest.main()
