"""The first day in the career engine (evo_firstday.py): only new drivers, all three steps, once, inside the days;
off = the same career byte for byte. Runs through check_action on the real world file. Steam IDs are made up."""
import json
import unittest

import evo_firstday as F
import test_evo_rp_career as T

ec, A, B = T.ec, T.A, T.B


def cfg(**over):
    c = T.rp_cfg()
    c["first_day"] = dict({"enabled": True, "from": "2026-12-20", "reward": 300, "days": 14}, **over)
    return c


def block(k, sid=A):
    return ec.private_doc(k.result(), k.c)["players"][ec.private_key(sid)].get("first_day")


def rewards(k, sid=A):
    return [h["money"] for h in k.result()["people"][sid]["history"] if h["route"] == "First day"]


def drive(k, sid, kind):
    done = (k.result()["people"][sid].get("rp") or {}).get("jobs") or {}
    job = next(j for j in k.jobs(sid, kind) if not j.get("night") and j["id"] not in done)
    k.act(sid, "rp_job", k.drive(job, stars=5 if kind == "taxi" else None), dt=job["time_limit_s"] + 120)


class EngineTest(unittest.TestCase):
    def test_three_steps_pay_once(self):
        k = T.Career(cfg())
        self.assertEqual({s: block(k)[s] for s in F.STEPS}, dict.fromkeys(F.STEPS, False))
        self.assertEqual((block(k)["reward"], block(k)["paid"], block(k)["until"]), (300, "", "2027-01-02"))
        drive(k, A, "taxi")
        self.assertEqual((block(k)["taxi"], block(k)["delivery"], rewards(k)), (True, False, []))
        drive(k, A, "delivery")
        self.assertEqual(rewards(k), [])
        k.act(A, "rp_fuel", {"litres": 10, "at_station": True})
        self.assertEqual(rewards(k), [300])
        self.assertTrue(block(k)["paid"])
        k.act(A, "rp_fuel", {"litres": 10, "at_station": True})
        drive(k, A, "delivery")
        self.assertEqual(rewards(k), [300])
        self.assertEqual(rewards(k, B), [])                              # the other driver did nothing

    def test_the_only_money_is_the_reward(self):
        k = T.Career(cfg())
        for kind in ("taxi", "delivery"):
            drive(k, A, kind)
        k.act(A, "rp_fuel", {"litres": 10, "at_station": True})
        on = k.money(A)
        k.c["first_day"]["enabled"] = False
        self.assertEqual(on - k.money(A), 300)
        self.assertIsNone(block(k))

    def test_a_driver_with_an_older_career_never_gets_it(self):
        k = T.Career(cfg(**{"from": "2026-12-21"}))                      # their first finish was the day before
        self.assertIsNone(block(k))
        for kind in ("taxi", "delivery"):
            drive(k, A, kind)
        k.act(A, "rp_fuel", {"litres": 10, "at_station": True})
        self.assertEqual(rewards(k), [])

    def test_off_or_broken_block_changes_nothing(self):
        k = T.Career(T.rp_cfg())
        drive(k, A, "taxi")
        r = k.result()
        want = json.dumps([ec.private_doc(r, k.c)["players"], ec.export_doc(r, k.c)["drivers"]], sort_keys=True, default=str)
        self.assertNotIn("first_day", want)
        for bad in ({"enabled": False}, {"enabled": True}, {"enabled": True, "from": "soon"}, {"enabled": True, "from": 5}, "x"):
            self.assertIsNone(F.settings({"first_day": bad}))
            k.c["first_day"] = bad if isinstance(bad, dict) else {}
            r = k.result()
            self.assertEqual(json.dumps([ec.private_doc(r, k.c)["players"], ec.export_doc(r, k.c)["drivers"]],
                                        sort_keys=True, default=str), want)

    def test_the_days_run_out(self):
        b = F.book({"first_day": {"enabled": True, "from": "2026-12-20", "days": 2}})
        b.see({"sid": A, "type": "activity", "ts": "2026-12-01 10:00:00"})      # a log row is no career
        b.see({"sid": A, "type": "run", "ts": "2026-12-20 10:00:00"})
        self.assertEqual([b.note(A, s, "2026-12-21 10:00:00") for s in ("taxi", "delivery", "convoy")], [0, 0, 0])
        self.assertEqual(b.note(A, "fuel", "2026-12-22 00:00:01"), 0)
        self.assertIsNotNone(b.private(A, "2026-12-21"))
        self.assertIsNone(b.private(A, "2026-12-22"))

    def test_a_race_before_the_date_is_a_career(self):
        b = F.book({"first_day": {"enabled": True, "from": "2026-12-20"}})
        b.see({"type": "race", "ts": "2026-12-19 10:00:00", "players": [{"sid": A}, {"sid": None}, "x"]})
        b.see({"sid": A, "type": "run", "ts": "2026-12-20 10:00:00"})
        self.assertIsNone(b.private(A, "2026-12-20"))

    def test_odd_data_never_stops_the_career(self):
        b = F.book({"first_day": {"enabled": True, "from": "2026-12-20", "days": float("inf"), "reward": float("inf")}})
        for sid, day in ((A, "2026-13-45"), (B, "9999-12-31")):
            b.see({"sid": sid, "type": "run", "ts": day + " 10:00:00"})
            self.assertEqual((b.note(sid, "taxi", day + " 10:00:00"), b.private(sid, day)), (0, None))
        k = T.Career(T.rp_cfg())
        for bad in ("x", 5, None, [1]):
            k.c["first_day"] = bad
            self.assertIsNone(block(k))

    def test_the_numbers_are_bounded(self):
        st = F.settings({"first_day": {"enabled": True, "from": "2026-12-20", "reward": 10 ** 9, "days": -5}})
        self.assertEqual((st["reward"], st["days"]), (F.REWARD_MAX, 1))


if __name__ == "__main__":
    unittest.main()
