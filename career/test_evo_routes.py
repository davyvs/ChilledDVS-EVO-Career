"""evo_routes.py (2026-12-22): route names from one sample, the marks of a lap, the car on the boards, the admin's list.
Made-up drivers and ids, temp folders only. Run: python run_test.py test_evo_routes"""
import json
import os
import re
import sys
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evo_career as ec             # noqa: E402
import evo_i18n                     # noqa: E402
import evo_leaderboard as lb        # noqa: E402
import evo_routes as R              # noqa: E402
import freeroam_board as fb         # noqa: E402
from test_evo_names61 import (RACE, SID_A, SID_B, SID_C, T0, TA, TA2, TA3, _Temp, act, at, run, ta_session, tp,   # noqa: E402
                              ts)

ON = {"route_names": {"enabled": True}}


def marks(t_finish, secs, pts):
    return [(t_finish - secs + f * secs, x, z, t_finish - secs + f * secs, x, z) for f, (x, z) in zip(R.MARKS, pts)]


class _On(_Temp):
    def setUp(self):
        super().setUp()
        with open(ec.CONFIG, "w", encoding="utf-8") as f:
            json.dump(dict(ON, finish={"money": 400, "xp": 10}), f)

    def world(self):
        return ec.rp_world(ec.config())

    def along(self, a, b):
        """Five points along the road from a to b, as a car driving it evenly would give them, and its length in km."""
        r = self.world().route(a, b)
        d, out, want = 0.0, [r.points[0]], [r.length_m * f for f in R.MARKS[1:-1]]
        for p, q in zip(r.points, r.points[1:]):
            step = ((q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2) ** 0.5
            while want and d + step >= want[0]:
                u = (want[0] - d) / step
                out.append([p[0] + u * (q[0] - p[0]), p[1] + u * (q[1] - p[1])])
                want.pop(0)
            d += step
        return [tuple(p) for p in out + [r.points[-1]]], r.length_m / 1000.0

    def lap(self, sid, aid, kind, t, secs, pts):
        return [act(sid, aid, kind, t - secs - 20, t + 5), run(sid, aid, kind, t, secs), tp(sid, marks(t, secs, pts), t + 60)]


class NameTests(_On):
    def one(self, start, kind="TIMEATTACK", aid=TA, sid=SID_A, t=T0):
        e, rows = ta_session(sid, aid, t, start, at("Wirft"), restart=False, kind=kind)
        return e + [tp(sid, rows, t + 900)]

    def test_one_start_names_a_route_only_when_one_official_route_starts_there(self):
        self.assertEqual(ec.learn_route_names(self.one(at("Honerath", 30, 20))), {TA: "Honerath-Wirft Bergab"})
        self.assertEqual(self.auto()["routes"][TA]["how"], "official")
        self.assertEqual(ec.learn_route_names(self.one(at("Meuspath", -20, 15))), {TA: "Time Attack from Meuspath"})
        self.assertEqual(ec.learn_route_names(self.one(at("Adenau"), kind="RACE")), {TA: "Adenau Rennen"})

    def test_a_start_no_source_confirms_gets_no_official_name(self):
        """Only one Time Attack in the table starts in Adenau, but no source says where it starts: its finish decides."""
        self.assertEqual(ec.learn_route_names(self.one(at("Adenau", 20, 10))), {TA: "Time Attack from Adenau"})
        pts, km = self.along(at("Adenau", 20, 10), at("Meuspath"))
        self.assertEqual(ec.learn_route_names(self.lap(SID_A, TA2, "TIMEATTACK", T0, km * 40, pts)),
                         {TA2: "Adenau-Meuspath Bergauf"})

    def test_a_clock_a_few_seconds_off_does_not_take_the_name_away(self):
        """The lap's first mark is 300 m down the road: where the game put the car still says where the route starts."""
        pts, km = self.along(at("Honerath", 30, 20), at("Wirft"))
        e = self.lap(SID_A, TA, "TIMEATTACK", T0, 200, [(pts[0][0] + 300, pts[0][1])] + pts[1:])
        jump = tp(SID_A, [(T0 - 221, 9000.0, 9000.0, T0 - 219) + at("Honerath", 30, 20)], T0 + 61)
        self.assertEqual(ec.learn_route_names(e + [jump]), {TA: "Honerath-Wirft Bergab"})
        self.assertEqual(self.auto()["routes"][TA]["start_n"], 1)

    def test_switched_off_nothing_changes(self):
        with open(ec.CONFIG, "w", encoding="utf-8") as f:
            json.dump({"route_names": {"enabled": False}}, f)
        self.assertEqual(ec.learn_route_names(self.one(at("Honerath", 30, 20))), {})

    def test_samples_that_disagree_give_no_name(self):
        e = self.one(at("Honerath", 30, 20)) + self.one(at("Meuspath"), sid=SID_B, t=T0 + 9000)
        self.assertEqual(ec.learn_route_names(e), {})
        e += self.one(at("Honerath", 34, 22), sid=SID_C, t=T0 + 20000)              # two against one
        self.assertEqual(ec.learn_route_names(e), {TA: "Honerath-Wirft Bergab"})

    def test_a_race_lobby_or_the_route_before_is_no_start(self):
        rows = [(T0 - 1, 9000.0, 9000.0, T0 + 1) + at("Adenau")]
        self.assertEqual(ec.learn_route_names([act(SID_A, RACE, "RACE", T0, T0 + 300), tp(SID_A, rows, T0 + 900)]), {})
        e = [act(SID_A, TA2, "TIMEATTACK", T0 - 200, T0 - 5), act(SID_A, TA, "TIMEATTACK", T0, T0 + 300)]
        self.assertEqual(ec.learn_route_names(e + [tp(SID_A, rows, T0 + 900)]), {})

    def test_marks_give_the_finish_and_the_length_that_was_driven(self):
        pts, km = self.along(at("Adenau"), at("Nürburg"))
        self.assertGreater(km, 5)
        names = ec.learn_route_names(self.lap(SID_A, TA3, "SPRINT", T0, km * 40, pts))
        m = re.fullmatch(r"Adenau to Nürburg, (\d+\.\d) km", names[TA3])
        self.assertTrue(m, names)
        self.assertAlmostEqual(float(m.group(1)), km, delta=0.4)
        doc = self.auto()
        self.assertEqual((doc["routes"][TA3]["start_near"], doc["routes"][TA3]["finish_near"]), ("Adenau", "Nürburg"))
        self.assertNotIn(SID_A, json.dumps(doc))

    def test_a_length_the_lap_time_cannot_be_is_left_out(self):
        pts, km = self.along(at("Adenau"), at("Nürburg"))
        names = ec.learn_route_names(self.lap(SID_A, TA3, "SPRINT", T0, 30, pts))          # over 700 km/h
        self.assertEqual(names, {TA3: "Race from Adenau to Nürburg"})

    def test_a_finish_somewhere_else_takes_the_official_name_away(self):
        pts, km = self.along(at("Honerath", 30, 20), at("Adenau"))
        names = ec.learn_route_names(self.lap(SID_A, TA, "TIMEATTACK", T0, km * 40, pts))
        self.assertRegex(names[TA], r"^Honerath to Adenau, \d+\.\d km$")

    def test_two_routes_never_share_a_name_and_keep_theirs(self):
        pts, km = self.along(at("Adenau"), at("Nürburg"))
        e = self.lap(SID_A, TA3, "SPRINT", T0, km * 40, pts) + self.lap(SID_B, TA2, "TIMEATTACK", T0 + 5000, km * 40, pts)
        names = ec.learn_route_names(e)
        self.assertEqual({n[-13:] for n in names.values()}, {f"{names[TA3][-13:]}", "(Time Attack)"})
        self.assertTrue(names[TA3].endswith("km (Race)"), names)
        old = {"b": "Time Attack from Meuspath"}
        got = R.unique({"a": "Time Attack from Meuspath", "b": "Time Attack from Meuspath"}, {"a": "TIMEATTACK", "b": "TIMEATTACK"}, (), old)
        self.assertEqual(got, {"b": "Time Attack from Meuspath", "a": "Time Attack from Meuspath (2)"})

    def test_an_admin_name_wins_and_the_list_says_who_named_it(self):
        e = self.one(at("Honerath", 30, 20)) + self.one(at("Meuspath"), aid=TA2, sid=SID_B, t=T0 + 9000)
        ec.append_jsonl(ec.JOURNAL, [x for x in e if x["type"] != "rp_tp"])
        ec.append_jsonl(ec.LEDGER, [x for x in e if x["type"] == "rp_tp"])
        ec.recompute({}, "t")
        rows = {r["id"]: r for r in ec.load_routes()}
        self.assertEqual((rows[TA]["how"], rows[TA2]["how"], rows[TA2]["kind"]), ("official", "own", "TIMEATTACK"))
        ec.assign_route(TA2, "My Road")
        ec.recompute({}, "t")
        self.assertEqual(ec.route_names_map({}), {TA: "Honerath-Wirft Bergab", TA2: "My Road"})
        self.assertNotIn("how", {r["id"]: r for r in ec.load_routes()}[TA2])
        ec.unassign_route(TA2)
        ec.recompute({}, "t")
        self.assertEqual(ec.route_names_map({})[TA2], "Time Attack from Meuspath")

    def test_marks_change_no_learned_point_of_before(self):
        e, rows = ta_session(SID_A, TA, T0, at("Honerath"), at("Wirft"))
        e2, r2 = ta_session(SID_B, TA, T0 + 5000, at("Honerath"), at("Wirft"))
        base = e + e2 + [tp(SID_A, rows, T0 + 900), tp(SID_B, r2, T0 + 5900)]
        extra = [tp(SID_A, marks(T0 + 180, 150, [at("Kelberg")] * 5), T0 + 901)]
        self.assertEqual(ec.learn_route_points(base + extra), ec.learn_route_points(base))


class SpanishTests(unittest.TestCase):
    def tearDown(self):
        evo_i18n.load({})
        evo_i18n.set_lang("en")

    def test_every_shape_has_spanish_and_no_other_text_changes(self):
        import evo_i18n_es
        with open(os.path.join(HERE, "i18n", "web", "out_routes.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), R.ES)
        texts = list(evo_i18n_es.TABLE["exact"])
        evo_i18n.load(evo_i18n_es.TABLE)
        evo_i18n.set_lang("es")
        before = [evo_i18n.tr(x) for x in texts]
        add = getattr(evo_i18n, "add", None)
        if add:
            add(R.ES)
        else:                           # this copy has no add() yet: the same table by hand
            t = evo_i18n_es.TABLE
            evo_i18n.load({"exact": t["exact"], "templates": dict(R.ES, **t["templates"])})
        self.assertEqual([evo_i18n.tr(x) for x in texts], before)
        for en, es in (("Adenau to Nürburg, 6.2 km", "De Adenau a Nürburg, 6[.,]2 km"),
                       ("Adenau to Nürburg, 6.2 km (Time Attack)", r"De Adenau a Nürburg, 6[.,]2 km \(contrarreloj\)"),
                       ("Around Adenau, 4.1 km", "Alrededor de Adenau, 4[.,]1 km"),
                       ("Time Attack from Meuspath", "Contrarreloj desde Meuspath"),
                       ("Checkpoint from Adenau", "Puntos de control desde Adenau"),
                       ("Drift from Adenau to Wirft", "Drift de Adenau a Wirft"),
                       ("Race from Adenau to Nürburg", "Carrera de Adenau a Nürburg")):
            self.assertRegex(evo_i18n.tr(en), "^" + es + "$")


class TrailTests(unittest.TestCase):
    def feed(self, tr, pk="p1", name="Alice", t0=1000.0, secs=200, v=30.0, jump=None):
        for i in range(0, secs + 1, 2):
            tr.note(pk, name, t0 + i, i * v + (5000 if jump and i > jump else 0), 7.0)

    def board(self, at_, ms=100000, driver="Alice"):
        return [{"id": "77", "rows": [{"driver": driver, "at": str(at_), "ms": ms}]}]

    def take(self, tr, at_=1150.0, now=1200.0, **kw):
        return tr.take(self.board(at_, **kw), float, now)

    def test_five_marks_once_from_the_feed(self):
        tr = R.Trail()
        self.feed(tr)
        (pk, rows), = self.take(tr)
        self.assertEqual(pk, "p1")
        self.assertEqual([(r[0], r[1]) for r in rows], [(1050.0, 1500.0), (1075.0, 2250.0), (1100.0, 3000.0), (1125.0, 3750.0),
                                                        (1150.0, 4500.0)])
        self.assertTrue(all(R.is_mark(r) for r in rows))
        self.assertEqual(self.take(tr), [])

    def test_no_marks_when_it_is_not_sure(self):
        for kw, take in ((dict(jump=100), {}), ({}, dict(driver="Bob")), ({}, dict(at_=900.0)), ({}, dict(at_=1199.0, ms=250000)),
                         ({}, dict(ms="x"))):
            tr = R.Trail()
            self.feed(tr, **kw)
            self.assertEqual(self.take(tr, **take), [], (kw, take))
        tr = R.Trail()
        self.feed(tr)
        self.feed(tr, pk="p2", name="alice")                    # two drivers with one name
        self.assertEqual(self.take(tr), [])

    def test_waits_for_the_next_post_and_forgets_old_drivers(self):
        tr = R.Trail()
        self.feed(tr, secs=149)
        self.assertEqual(self.take(tr), [])
        tr.note("p1", "Alice", 1152.0, 152 * 30.0, 7.0)
        self.assertEqual(len(self.take(tr)), 1)
        tr.take([], float, 1152.0 + R.Trail.KEEP_S + 1)
        self.assertEqual(tr.by, {})

    def test_stamps_on_a_utc_box(self):
        import evo_rp
        t = 1766221200.0                                        # 20 Dec 2025, 09:00 UTC = 10:00 in Brussels
        self.assertEqual(R.stamp_epoch("2025-12-20 10:00:00", evo_rp.brussels_offset_s), t)
        self.assertEqual(R.stamp_epoch("junk"), 0.0)


class _Cars(_Temp):
    def setUp(self):
        super().setUp()
        self.now = time.time()
        self.car = next(iter(ec.shop(ec.config())["cars"].values()))["name"]
        self.other = [x["name"] for x in ec.shop(ec.config())["cars"].values() if x["name"] != self.car][0]

    def use(self, sid, *pieces):
        ec.append_jsonl(ec.LEDGER, [{"type": "car_use", "sig": f"u{time.time_ns()}", "ts": ts(self.now), "sid": sid,
                                     "pieces": [{"car": c, "from": int(a), "to": int(b), "mv": 1, "id": ""} for a, b, c in pieces]}])

    def ev(self, sid, driver, tf, ms, typ="run"):
        return {"type": typ, "sig": f"{typ}{driver}{tf}{ms}", "ts": ts(tf), "kind": "TIMEATTACK", "aid": TA, "driver": driver,
                "sid": sid, "car": "", "ms": ms}


class CarTests(_Cars):
    def test_one_car_over_the_whole_run_or_nothing(self):
        f = R.car_of_run
        self.assertEqual(f([(0, 200, "A")], 50, 150), "A")
        self.assertEqual(f([(0, 100, "A"), (100, 200, "a")], 50, 150), "a")
        for p in ([], [(0, 100, "A"), (100, 200, "B")], [(80, 200, "A")], [(0, 120, "A")], [(0, 80, "A"), (120, 200, "A")]):
            self.assertEqual(f(p, 50, 150), "", p)

    def step(self, state, events=()):
        fb.build({"activity_names": {}}, state, list(events))
        return R.fill_cars(state, list(events), ec, self.now)

    def test_the_car_comes_minutes_later_and_never_from_an_older_run(self):
        st, t = {}, self.now - 600
        self.assertEqual(self.step(st, [self.ev(SID_A, "Alice", t, 100000), self.ev(SID_A, "Alice", t - 60, 9000, "launch"),
                                        self.ev(SID_B, "Bob", t, 101000)]), 0)
        self.use(SID_A, (t - 200, t + 100, self.car))
        self.use(SID_B, (t - 200, t + 100, "Some Text"))                    # the dealer list does not know it
        self.assertEqual(self.step(st), 2)
        doc = fb.export_doc({"activity_names": {}, "server_label": "x"}, st)["boards"][0]
        self.assertEqual([(r["driver"], r["car"]) for r in doc["rows"]], [("Alice", self.car), ("Bob", "")])
        self.assertEqual(doc["launch"][0]["car"], self.car)
        self.step(st, [self.ev(SID_A, "Alice", t + 300, 99000)])            # faster, car not seen: empty again
        best = st["boards"]["TIMEATTACK:" + TA]["best"]
        self.assertEqual(best["Alice"]["car"], "")
        self.use(SID_A, (t + 100, t + 400, self.other))
        self.assertEqual(self.step(st), 1)
        self.assertEqual(best["Alice"]["car"], self.other)
        self.assertEqual(json.loads(json.dumps(st)), st)

    def test_the_first_look_fills_times_that_were_there_already(self):
        t, st = self.now - 5 * 86400, {}
        ev = self.ev(SID_A, "Alice", t, 100000)
        fb.build({"activity_names": {}}, st, [ev])
        ec.append_jsonl(ec.JOURNAL, [ec.journal_entry(ev)])
        self.use(SID_A, (t - 200, t + 100, self.car))
        self.assertEqual(self.step(st), 1)
        self.assertEqual((st["car_link"]["wait"], st["car_link"]["pieces"]), ([], {}))

    def test_the_lap_board(self):
        t = float(int(self.now - 600))
        with open(os.path.join(self.d, "freeroam_state.json"), "w", encoding="utf-8") as f:
            json.dump({"driver_ids": {"c1": SID_A, "c2": SID_B}}, f)
        st = {"best": {"Alice": {"ms": 400123, "car": "", "ts": 1}, "Bob": {"ms": 500000, "car": "", "ts": 1}},
              "log_cars": {"c1": "Alice", "c2": "Bob"}, "processed_laps": [ts(t) + ".250|c1|06:40.123", ts(t) + ".250|c2|08:21.000"]}
        self.use(SID_A, (t - 500, t + 60, self.car))
        self.assertEqual(R.fill_timing(st, self.d, ec), 1)
        self.assertEqual((st["best"]["Alice"]["car"], st["best"]["Bob"]["car"]), (self.car, ""))
        self.assertEqual(R.fill_timing(st, self.d, ec), 0)

    def test_a_new_best_lap_never_takes_the_old_laps_car(self):
        best, st = {"Alice": {"ms": 500000, "car": "old_car", "ts": 1}}, {"log_cars": {"c1": "Alice"}, "log_models": {}}
        lb._scan_text("[2026-12-20 20:00:00.000] [gameplay] [info] New lap carId c1: 06:40.123\n", st, best, set(), [])
        self.assertEqual((best["Alice"]["ms"], best["Alice"]["car"]), (400123, ""))


class RegistryTests(unittest.TestCase):
    def test_routes_seen(self):
        st = {"boards": {"RACE:5": {"kind": "RACE", "aid": "5", "runs": 2, "best": {"Alice": {"ms": 9000, "ts": "2026-12-20 10:00:00"}}}}}
        R.registry(st, [], {"GARAGE"})
        R.registry(st, [{"type": "activity", "aid": "6", "kind": "TIMEATTACK", "ts": "2026-12-21 10:00:00"},
                        {"type": "run", "aid": "5", "kind": "RACE", "ts": "2026-12-21 11:00:00", "ms": 8000},
                        {"type": "activity", "aid": "7", "kind": "GARAGE", "ts": "2026-12-21 10:00:00"}], {"GARAGE"})
        reg = st["activities"]
        self.assertEqual(sorted(reg), ["5", "6"])
        self.assertEqual((reg["5"]["finishes"], reg["5"]["best_ms"], reg["5"]["last"]), (3, 8000, "2026-12-21 11:00:00"))
        self.assertEqual((reg["6"]["starts"], reg["6"]["finishes"]), (1, 0))
        self.assertNotIn("Alice", json.dumps(reg))


if __name__ == "__main__":
    unittest.main()
