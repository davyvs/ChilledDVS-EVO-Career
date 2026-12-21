"""2026-12-20 (6.2) B1 engine: progression 2.0 in the career (PROGRESSION2 9.3 hooks 2, 5, 13, 14, 16-23; INTEGRATION
_62 2.2, 2.4, K19, K29, K46) against the real evo_progress.py and rp_world_62.json next to this file.

- Off (no start): no P2 key in the result or any export, prog_show refused, licence locks as in 6.1.
- On: pg_health, doc["progress"], the drivers' scenes only when the card is not empty, me.progress, the shop doc's
  progress_rules, prog_show through PG.check_show, the levels hook after ach_check with the touched sids, the see
  rows paid privately with their real detail, money_in for positive pays only (src passed through), the
  config_diff rows, the rp_job stamps (villages, tb) only once progress has a start.
- Rule 10: a config change mid-day in one process is seen by the next compute.
Steam IDs below are made up. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_engine62_progress -q
"""
import copy
import importlib.util
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E = _load("evo_career_b1_progress", os.path.join(HERE, "evo_career.py"))
with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as _f:
    RAW = json.load(_f)                 # never printed
PROP = os.path.join(HERE, "PROPOSED_ROLEPLAY.json")

S1, S2 = "76561190000000701", "76561190000000702"
NAMES = {S1: "Prog One", S2: "Prog Two"}
FROM = "2026-12-21 00:00:00"
T0 = E._epoch("2026-12-21 10:00:00")


def cfg(on=True, roleplay=False, extra=None):
    raw = copy.deepcopy(RAW)
    raw["rent"] = {"enabled": False, "start": ""}
    raw["challenges"] = {"enabled": False, "start": ""}
    raw["police2"] = {"changes": []}
    raw["progress"] = {"enabled": True, "realism": True, "start": FROM,
                       "changes": [{"from": FROM, "gates": {"licence_locks": False}}]} if on else \
        {"enabled": False, "start": ""}
    if extra:
        raw["progress"].update(extra)
    if roleplay:
        with open(PROP, encoding="utf-8") as f:
            raw["roleplay"] = json.load(f)["roleplay"]
    return E.merged_config(raw)


def _quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


def runs():
    return [{"sig": f"run|pg|{i}", "type": "run", "ts": E.now_ts(T0 + 60 * i), "kind": "TIMEATTACK",
             "aid": str(3300 + i), "sid": (S1, S2)[i % 2], "driver": NAMES[(S1, S2)[i % 2]], "ms": 100000 + i}
            for i in range(4)]


PG = _quiet(E._mod62, "evo_progress")


class TestOff(unittest.TestCase):
    def test_nothing_of_p2_while_off(self):
        c = cfg(on=False)
        r = _quiet(E.compute, runs(), c, None, T0 + 3600)
        self.assertNotIn("progress", r)
        self.assertNotIn("pg_health", r)
        board = E.export_doc(r, c)
        self.assertNotIn("progress", board)
        self.assertFalse(any("scenes" in d for d in board["drivers"]))
        me = E.private_doc(r, c)["players"][E.private_key(S1)]
        self.assertNotIn("progress", me)
        self.assertNotIn("progress_rules", E.shop_doc_ext(c, r))
        with self.assertRaises(ValueError) as cm:
            _quiet(E.check_action, r, c, S1, "prog_show", {"scenes": []}, T0 + 3700)
        self.assertEqual(str(cm.exception), "your profile opens later")
        self.assertTrue(E._locks62(c, "2026-12-21"))


@unittest.skipIf(PG is None, "evo_progress.py does not load")
class TestOn(unittest.TestCase):
    def test_exports_and_health(self):
        c = cfg()
        r = _quiet(E.compute, runs(), c, None, T0 + 3600)
        self.assertEqual(sorted(r["pg_health"]), ["errors", "warnings"])
        board = E.export_doc(r, c)
        pub = PG.public_doc(r, c, r["now"])
        self.assertEqual("progress" in board, pub is not None)
        rules = E.shop_doc_ext(c, r).get("progress_rules")
        self.assertIsInstance(rules, dict)
        self.assertEqual(rules["start"], FROM)
        self.assertFalse(E._locks62(c, "2026-12-21"))            # the dated row: licence_locks false
        self.assertTrue(E._locks62(c, "2026-12-20"))             # before it: 6.1

    def test_scenes_only_when_the_card_is_not_empty(self):
        c = cfg()
        with mock.patch.object(PG, "public_card", side_effect=lambda r, c_, sid: {"top": "x"} if sid == S1 else None), \
                mock.patch.object(PG, "public_doc", return_value={"b1": 1}):
            r = _quiet(E.compute, runs(), c, None, T0 + 3600)
            board = E.export_doc(r, c)
        self.assertEqual(board["progress"], {"b1": 1})
        by = {d["driver"]: d for d in board["drivers"]}
        self.assertEqual(by["Prog One"]["scenes"], {"top": "x"})
        self.assertNotIn("scenes", by["Prog Two"])

    def test_prog_show_goes_to_the_module(self):
        c = cfg()
        r = _quiet(E.compute, runs(), c, None, T0 + 3600)
        seen = {}

        def fake(c_, sid, p, params, base, result, t):
            seen["args"] = (sid, params, t)
            return dict(base, type="prog_show", scenes=["ta"]), "profile saved"

        with mock.patch.object(PG, "check_show", side_effect=fake):
            entry, msg = _quiet(E.check_action, r, c, S1, "prog_show", {"scenes": ["ta"]}, T0 + 3700)
        self.assertEqual(msg, "profile saved")
        self.assertEqual(entry["type"], "prog_show")
        self.assertEqual(seen["args"][0], S1)

    def test_levels_hook_after_ach_check(self):
        c = cfg()
        calls = []
        real = PG.Fold.levels

        def levels(self, sids, ts):
            calls.append((list(sids), ts))
            return real(self, sids, ts)

        with mock.patch.object(PG.Fold, "levels", levels):
            _quiet(E.compute, runs(), c, None, T0 + 3600)
        self.assertIn(([S1], E.now_ts(T0)), calls)
        self.assertIn(([S2], E.now_ts(T0 + 60)), calls)

    def test_see_rows_are_private_with_their_detail(self):
        c = cfg()
        real = PG.Fold.see

        def see(self, e, day, p):
            out = list(real(self, e, day, p) or [])
            if e.get("sig") == "run|pg|0":
                out.append({"sid": S1, "what": "realism top-up (b1)", "route": "Realism", "money": 75, "xp": 2,
                            "src": "realism", "real": {"car": 25, "licence": 50}})
            return out

        with mock.patch.object(PG.Fold, "see", see):
            r = _quiet(E.compute, runs(), c, None, T0 + 3600)
        rows = [h for h in r["people"][S1]["history"] if h["what"] == "realism top-up (b1)"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["real"], {"car": 25, "licence": 50})
        self.assertNotIn("src", rows[0])
        self.assertFalse([x for x in r["recent"] if x["what"] == "realism top-up (b1)"])

    def test_review_flush_after_the_loop_is_paid(self):
        """Review progression #1 (21/12): realism decided by the clock-only steps after the last entry (a crew
        event the advance decides) is paid in the same compute, not left in Fold.out until a later one."""
        c = cfg()
        real = PG.Fold.see

        def see(self, e, day, p):
            out = list(real(self, e, day, p) or [])
            if e is None:
                out.append({"sid": S1, "what": "realism top-up (flush)", "route": "Realism", "money": 40, "xp": 1,
                            "src": "realism", "real": {"car": 40}})
            return out

        with mock.patch.object(PG.Fold, "see", see):
            r = _quiet(E.compute, runs(), c, None, T0 + 3600)
        rows = [h for h in r["people"][S1]["history"] if h["what"] == "realism top-up (flush)"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["money"], 40)

    def test_money_in_for_positive_pays_with_src(self):
        c = cfg()
        got = []
        real = PG.Fold.money_in

        def money_in(self, p, ts, route, money, src):
            got.append((p["sid"], route, money, src))
            return real(self, p, ts, route, money, src)

        entries = runs() + [{"sig": "adm|pg|neg", "type": "admin_money", "ts": E.now_ts(T0 + 900), "sid": S1,
                             "money": -50}]
        with mock.patch.object(PG.Fold, "money_in", money_in):
            _quiet(E.compute, entries, c, None, T0 + 3600)
        self.assertTrue(got)
        self.assertTrue(all(m > 0 for _s, _r, m, _src in got))
        self.assertFalse([g for g in got if g[2] == -50])

    def test_config_diff_rows(self):
        c = cfg()
        with mock.patch.object(PG, "config_diff_rows", return_value=["LEVEL LOST: Prog One, ta 1"]):
            lines = _quiet(E.config_diff, runs(), c, c, None, T0 + 3600)
        self.assertIn("LEVEL LOST: Prog One, ta 1", lines)
        with mock.patch.object(PG, "config_diff_rows", side_effect=ValueError("bad")):
            lines = _quiet(E.config_diff, runs(), c, c, None, T0 + 3600)
        self.assertIn("PROGRESS ROWS: could not compare (ValueError: bad)", lines)

    def test_rule_10_a_change_mid_day_is_seen_by_the_next_compute(self):
        c = cfg()
        r = _quiet(E.compute, runs(), c, None, T0 + 3600)
        a = E.shop_doc_ext(c, r)["progress_rules"]["realism"]["max_money_day"]
        c2 = cfg(extra={"real": {"max_money_day": a // 2}})
        r2 = _quiet(E.compute, runs(), c2, None, T0 + 3600)
        b = E.shop_doc_ext(c2, r2)["progress_rules"]["realism"]["max_money_day"]
        self.assertEqual(b, a // 2)
        r3 = _quiet(E.compute, runs(), c, None, T0 + 3600)       # and back: no stale cache by the day
        self.assertEqual(E.shop_doc_ext(c, r3)["progress_rules"]["realism"]["max_money_day"], a)


@unittest.skipIf(PG is None or not os.path.isfile(PROP), "no evo_progress.py or roleplay fixture")
class TestJobStamps(unittest.TestCase):
    def _job(self, c):
        R = E._rp_mod()
        if R is None:
            self.skipTest("evo_rp.py does not load")
        day = E.local_day(T0 + 3600)
        jobs = R.make_jobs(E.rp_world(c), c, day, R.driver_key_for(E.private_key(S1)))
        if not jobs:
            self.skipTest("no jobs today")
        job = jobs[0]
        return {"job_id": job["id"], "secs": max(1, int(job["time_limit_s"] * 0.5)),
                "km": round(job["route_km"] * 1.05, 2), "stars": None, "events": 0}

    def _entry(self, c):
        r = _quiet(E.compute, runs(), c, None, T0 + 3600)
        entry, _msg = _quiet(E.check_action, r, c, S1, "rp_job", self._job(c), T0 + 3600)
        return entry

    def test_villages_and_tb_only_with_a_start(self):
        e_on = self._entry(cfg(roleplay=True))
        self.assertIn("villages", e_on)
        self.assertIsInstance(e_on["villages"], list)
        self.assertLessEqual(len(e_on["villages"]), 12)
        self.assertIn("tb", e_on)
        e_off = self._entry(cfg(on=False, roleplay=True))
        self.assertNotIn("villages", e_off)
        self.assertNotIn("tb", e_off)


if __name__ == "__main__":
    unittest.main()
