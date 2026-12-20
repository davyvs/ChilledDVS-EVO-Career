"""Taxi passenger 2.0 (2026-12-20): a passenger who gets sick (1 star, dirty car), a dirty car caps the stars until a
free car wash (stand still at a fuel station), and the passenger's lines on rough driving."""
import copy
import unittest
from unittest import mock

import evo_rp as R
import test_evo_rp as TR
import test_evo_rp_app as TA


def sick_cfg():
    c = copy.deepcopy(TR.ON)
    c.setdefault("jobs", {})["comfort"] = {"harsh_penalty": 30}        # three hard brakes: 100 -> 10, below 30
    return c


class SickTest(unittest.TestCase):
    def setUp(self):
        self.h = TR.TestJobRun("test_full_delivery")

    def test_rough_ride_makes_the_passenger_sick(self):
        with mock.patch.object(TR, "ON", sick_cfg()):
            res = self.h.taxi_run(True)
        self.assertEqual((res["status"], res["sick"], res["stars"]), ("done", True, 1))

    def test_default_rough_ride_is_not_sick(self):
        res = self.h.taxi_run(True)
        self.assertFalse(res["sick"])
        self.assertGreater(res["stars"], 1)

    def test_star_cap(self):
        job = self.h.job("taxi", limit=900)
        run = R.JobRun(job, TR.ON, t0=0.0)
        self.assertEqual(run.stars(), 5)
        run.star_cap = 2
        self.assertEqual(run.stars(), 2)
        run.comfort = 0.0
        self.assertEqual(run.stars(), 1)


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TA.setUpModule()

    def test_sick_event_dirties_the_car_and_status_says_wash(self):
        core, _sent, clock = TA.make_core()
        core.job = {"kind": "taxi", "id": "x", "title": "Taxi"}
        core.run = mock.Mock(harsh=0)
        core._job_events([{"ev": "sick"}], clock.t)
        self.assertTrue(core.car_dirty)
        self.assertTrue(any("sick" in t[1] for t in core.toasts), core.toasts)

    def test_dirty_car_caps_the_stars_at_pickup(self):
        core, _sent, clock = TA.make_core()
        core.car_dirty = True
        core.job = {"kind": "taxi", "id": "x", "title": "Taxi"}
        core.run = mock.Mock(harsh=0, star_cap=5)
        core.run.target.return_value = {"label": "Adenau"}
        core._job_events([{"ev": "picked_up"}], clock.t)
        self.assertEqual(core.run.star_cap, 2)

    def test_wash_after_twenty_seconds_at_a_station(self):
        core, _sent, clock = TA.make_core()
        core.car_dirty = True
        with mock.patch.object(TA.A.R, "station_near", return_value={"id": "s1"}):
            core._wash(100.0, 0, 0, 0)
            self.assertTrue(core.car_dirty)
            core._wash(110.0, 0, 0, 0)
            self.assertTrue(core.car_dirty)
            core._wash(120.5, 0, 0, 0)
        self.assertFalse(core.car_dirty)
        self.assertTrue(any("washed" in t[1] for t in core.toasts), core.toasts)

    def test_harsh_lines_vary(self):
        core, _sent, clock = TA.make_core()
        core.job = {"kind": "taxi", "id": "x", "title": "Taxi"}
        seen = set()
        for i in range(3):
            core.run = mock.Mock(harsh=i)
            core._harsh_t = -1e9
            core._job_events([{"ev": "harsh", "kind": "brake"}], clock.t + i)
            seen.add(core.toasts[-1][1])
        self.assertEqual(len(seen), 3)


if __name__ == "__main__":
    unittest.main()
