"""FuelWatch = the game's own tank linked to the career (the owner 2026-12-20). Run: python test_evo_rp_fuelwatch.py"""
import math, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evo_rp as r

CFG = {"roleplay": {"enabled": True, "fuel": {"enabled": True, "price_per_l": 1.89}}}
WORLD = {"fuel": [{"id": "F1", "x": 100.0, "z": 200.0}]}
CAR = "Toyota Supra MKIV"


def drive(fw, t, rows):
    out = []
    for litres, speed, car, x, z, dt in rows:
        out += fw.feed(t, litres, speed, car, x, z); t += dt
    return out, t


class FuelWatchTest(unittest.TestCase):
    def test_refuel_at_station_charged(self):
        fw = r.FuelWatch(CFG, WORLD)
        ev, t = drive(fw, 0.0, [(30 - i * 0.01, 60, CAR, 0, 0, 0.1) for i in range(50)])
        self.assertEqual(ev, [])
        ev, t = drive(fw, t, [(29.5 + i * 0.5, 0, CAR, 101, 199, 0.25) for i in range(40)] + [(49.0, 0, CAR, 101, 199, 0.25)] * 20)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["litres"], 19.5)
        self.assertTrue(ev[0]["at_station"]); self.assertEqual(ev[0]["station_id"], "F1")
        self.assertEqual(r.refuel_cost(19.5, True, CFG), math.ceil(19.5 * 1.89))

    def test_burning_never_charged(self):
        fw = r.FuelWatch(CFG, WORLD)
        ev, _ = drive(fw, 0.0, [(40 - i * 0.02 + (0.005 if i % 2 else 0), 80, CAR, i, 0, 0.1) for i in range(500)])
        self.assertEqual(ev, [])

    def test_car_change_not_charged(self):
        fw = r.FuelWatch(CFG, WORLD)
        ev, _ = drive(fw, 0.0, [(10, 0, CAR, 0, 0, 0.5)] * 5 + [(70, 0, "KTM X Bow GT2", 0, 0, 0.5)] * 10)
        self.assertEqual(ev, [])

    def test_remote_refill_charged_and_flush(self):
        fw = r.FuelWatch(CFG, WORLD)
        ev, t = drive(fw, 0.0, [(20, 0, CAR, 5000, 5000, 0.5)] + [(20 + i * 0.4, 0, CAR, 5000, 5000, 0.5) for i in range(1, 5)])
        ev += fw.flush(t)
        self.assertEqual(len(ev), 1); self.assertFalse(ev[0]["at_station"]); self.assertIsNone(ev[0]["station_id"])
        self.assertAlmostEqual(ev[0]["litres"], 1.6, places=2)

    def test_odd_input_ignored(self):
        fw = r.FuelWatch(CFG, WORLD)
        for bad in (None, "x", float("nan"), float("inf"), -5, 5000):
            self.assertEqual(fw.feed(1.0, bad, 0, CAR), [])
        ev, _ = drive(fw, 2.0, [(10, 0, CAR, 101, 199, 0.5)] + [(10 + i, 0, CAR, 101, 199, 0.5) for i in range(1, 6)] + [(15, 0, CAR, 101, 199, 0.5)] * 10)
        self.assertEqual(len(ev), 1); self.assertEqual(ev[0]["litres"], 5.0)

    def test_capped_at_tank(self):
        fw = r.FuelWatch(CFG, WORLD)
        fw.feed(0, 7.0, 0, CAR, 0, 0, 0.1)          # 70 L tank
        ev, t = drive(fw, 1.0, [(7 + i * 10, 0, CAR, 0, 0, 0.5) for i in range(1, 30)] + [(297, 0, CAR, 0, 0, 0.5)] * 10)
        self.assertEqual(len(ev), 1); self.assertLessEqual(ev[0]["litres"], 71.0)


if __name__ == "__main__":
    unittest.main()
