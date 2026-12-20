"""Tester release gate (the owner 2026-12-20): roleplay.testers = career display names. While it is set only those drivers
can use roleplay, and nothing that would show or change for anybody else is on: crew weekly goals, crew stats, crew job
counts and every roleplay export stay exactly as with roleplay off. Steam IDs are made up. Run: python -B test_evo_rp_testers.py"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_evo_rp_career as T  # noqa: E402

ec, R, Career, rp_cfg, A, B = T.ec, T.R, T.Career, T.rp_cfg, T.A, T.B
WEEKLY = {"enabled": True, "start": "2026-12-14", "per_week": 1, "slots": [["deliveries_week", "medal_week"]],
          "types": {"deliveries_week": {"name": "Do {count} deliveries this week", "tag": "Courier", "money": 1000,
                                        "xp": 10, "weight": 1, "count": 2},
                    "medal_week": {"name": "Win {count} medals", "tag": "Medals", "money": 1000, "xp": 10, "weight": 1,
                                   "count": 2}}}


def testers_career(names=("anna ",), money=20000):
    w = Career(cfg=rp_cfg(testers=list(names)), money=money)
    w.c["crews"] = dict(w.c["crews"], enabled=True)
    return w


@unittest.skipUnless(T.HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class TestersTest(unittest.TestCase):
    def test_only_testers_can_use_roleplay(self):
        w = testers_career()
        w.assertion_ctx = self.assertRaises
        self.assertIn("for", w.act(A, "rp_fuel", {"litres": 10, "at_station": True}))      # Anna (case/space-insensitive)
        self.assertIn("testers only", w.refused(B, "rp_fuel", {"litres": 10, "at_station": True}))
        self.assertIn("testers only", w.refused(B, "rp_cells", {"cells": ["0:0"]}))
        self.assertIn("testers only", w.refused(B, "rp_job", w.drive(w.jobs(B, "delivery")[0])))
        self.assertEqual(w.money(B), 20000)

    def test_bust_target_must_be_a_tester(self):
        w = testers_career(names=("Anna", "Bert"))
        w.assertion_ctx = self.assertRaises
        why = w.refused(A, "rp_bust", {"target": "Cleo", "target_pk": ec.private_key(T.C), "stars": 2})
        self.assertTrue("does not take part" in why or "not wanted" in why or "duty" in why or "XP" in why, why)

    def test_exports_have_nothing_for_others(self):
        w = testers_career()
        w.act(A, "rp_fuel", {"litres": 10, "at_station": True})
        r = w.result()
        priv = ec.private_doc(r, w.c)["players"]
        self.assertIn("roleplay", priv[ec.private_key(A)])
        self.assertNotIn("roleplay", priv[ec.private_key(B)])
        board = ec.export_doc(r, w.c)
        with_rp = [d["driver"] if "driver" in d else d.get("name") for d in board["drivers"] if "roleplay" in d]
        self.assertEqual(with_rp, ["Anna"])
        for d in board["drivers"]:
            if "roleplay" not in d:
                self.assertNotIn("map_pct", d)

    def test_crews_and_weekly_goals_as_with_roleplay_off(self):
        w = testers_career()
        off = Career(cfg=rp_cfg(enabled=False), money=20000)
        for c in (w.c, off.c):
            c["weekly"] = dict(c["weekly"], **WEEKLY)
            c["crews"] = dict(c["crews"], enabled=True)
        for week in ("2026-12-14", "2026-12-21"):
            self.assertEqual(ec.week_challenges(week, {}, {}, {}, w.c), ec.week_challenges(week, {}, {}, {}, off.c))
        self.assertNotIn("deliveries_week", [k["type"] for k in ec.week_challenges("2026-12-21", {}, {}, {}, w.c)])
        w.act(A, "crew_create", {"name": "Night Owls", "tag": "NO"})
        cid = w.entries[-1]["crew"]
        r = w.result()
        pub = ec.crews_public(r, w.c)
        self.assertFalse(set(x["id"] for x in pub["rules"]["stats"]) & set(ec.RP_CREW_STATS))
        self.assertNotIn("crew_jobs_week", [x for x in pub["list"] if x["id"] == cid][0])
        self.assertNotIn("crew_jobs_week", ec.crews_private(r, w.c, A)["mine"])
        w.assertion_ctx = self.assertRaises
        self.assertIn("not open yet", w.refused(A, "crew_rules", {"mode": "test", "gate": "all", "reqs": ["stat:deliveries:1"]}))

    def test_no_testers_list_is_open_to_all(self):
        w = Career(money=20000)
        self.assertEqual(ec.rp_testers(w.c), [])
        self.assertTrue(ec.rp_tester_ok(w.c, {"driver": "Bert"}))
        w.act(B, "rp_fuel", {"litres": 10, "at_station": True})
        self.assertEqual(w.entries[-1]["type"], "rp_fuel")


if __name__ == "__main__":
    unittest.main()
