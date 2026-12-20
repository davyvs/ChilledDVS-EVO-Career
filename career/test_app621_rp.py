"""App 6.2.1 (2026-12-20, issues 5 + 6): the licence course says before the drive when it cannot help, and the wanted
line says how the stars go away."""
import unittest

import test_evo_rp_app as T


def setUpModule():
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()


class CourseGateTest(unittest.TestCase):
    def test_full_licence_is_told_before_the_drive(self):
        core, sent, clock = T.make_core()
        core.mine = {"licence": {"points": 10, "max": 12, "suspended": False}}
        ok, why = core.start_course(clock.t)
        self.assertFalse(ok)
        self.assertIn("only helps below 6 points", why)
        self.assertFalse(core.course_armed)

    def test_low_or_suspended_licence_may_start(self):
        for lic in ({"points": 4, "max": 12, "suspended": False}, {"points": 0, "max": 12, "suspended": True}):
            core, _sent, clock = T.make_core()
            core.mine = {"licence": lic}
            self.assertEqual(core.start_course(clock.t), (True, ""), lic)

    def test_no_career_numbers_no_gate(self):
        core, _sent, clock = T.make_core()
        self.assertEqual(core.start_course(clock.t), (True, ""))


class WantedLineTest(unittest.TestCase):
    def test_rule_value(self):
        core = T.make_core()[0]
        self.assertEqual(core.rules["wanted"].get("decay_min"), 10)


if __name__ == "__main__":
    unittest.main()
