"""2026-12-16: a career_config.json edit alone (a switch, a number, a route name) must recompute within a minute, once,
also when the export does not change, and also across fresh imports (the relay imports the engine every minute).
Before this, part 4's switch-on waited for the next run or midnight. Run: python -B test_evo_config_recompute.py"""
import importlib.util
import json
import os
import shutil
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SID = "76561190000000101"           # made-up test id


def load_engine(d):
    spec = importlib.util.spec_from_file_location(f"ec_cfg_{time.time_ns()}", os.path.join(HERE, "evo_career.py"))
    ec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ec)
    for k, n in (("JOURNAL", "j.jsonl"), ("LEDGER", "l.jsonl"), ("CONFIG", "career_config.json"),
                 ("EXPORT", "b.json"), ("PRIVATE", "p.json"), ("LOCK", "lock")):
        setattr(ec, k, os.path.join(d, n))
    calls = []
    real = ec.recompute

    def counted(*a, **kw):
        calls.append(1)
        return real(*a, **kw)
    ec.recompute = counted
    return ec, calls


class ConfigRecomputeTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="cfgrecompute-")
        self.cfg = os.path.join(self.d, "career_config.json")
        with open(self.cfg, "w", encoding="utf-8") as f:
            json.dump({"finish": {"money": 400, "xp": 10}}, f)
        self.ec, self.calls = load_engine(self.d)
        run = {"sig": "t1", "type": "run", "ts": self.ec.now_ts(time.time() - 600), "kind": "TIMEATTACK",
               "aid": "r1", "sid": SID, "driver": "Test Driver", "ms": 300000}
        self.ec.update([run], log=lambda m: None)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def edit_config(self, doc):
        with open(self.cfg, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        t = os.path.getmtime(self.cfg) + 5
        os.utime(self.cfg, (t, t))

    def money(self):
        with open(self.ec.EXPORT, encoding="utf-8") as f:
            return json.load(f)["drivers"][0]["money"]

    def test_first_export_marks_the_config_as_seen(self):
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(os.path.exists(self.ec.EXPORT + ".config-seen"))
        self.assertFalse(self.ec.config_changed())

    def test_nothing_new_means_no_recompute(self):
        self.ec.update([], log=lambda m: None)
        self.ec.update([], log=lambda m: None)
        self.assertEqual(len(self.calls), 1)

    def test_a_config_edit_recomputes_once_and_the_pay_follows(self):
        before = self.money()
        self.edit_config({"finish": {"money": 500, "xp": 10}})
        self.assertTrue(self.ec.config_changed())
        self.ec.update([], log=lambda m: None)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.money(), before + 100)
        self.ec.update([], log=lambda m: None)
        self.assertEqual(len(self.calls), 2, "recomputed again although the config did not change")

    def test_an_edit_that_changes_nothing_still_recomputes_only_once(self):
        self.edit_config({"finish": {"money": 400, "xp": 10}, "_note": "only a note"})
        self.ec.update([], log=lambda m: None)
        self.ec.update([], log=lambda m: None)
        self.assertEqual(len(self.calls), 2)

    def test_a_fresh_import_like_the_relay_does_not_recompute_again(self):
        self.edit_config({"finish": {"money": 450, "xp": 10}})
        self.ec.update([], log=lambda m: None)
        ec2, calls2 = load_engine(self.d)
        ec2.update([], log=lambda m: None)
        self.assertEqual(calls2, [], "a fresh import recomputed although the export already used this config")

    def test_a_fresh_import_sees_an_edit_made_after_the_last_export(self):
        self.edit_config({"finish": {"money": 600, "xp": 10}})
        ec2, calls2 = load_engine(self.d)
        ec2.update([], log=lambda m: None)
        self.assertEqual(len(calls2), 1)

    def test_no_mark_file_counts_as_changed_once(self):
        os.remove(self.ec.EXPORT + ".config-seen")
        self.ec.update([], log=lambda m: None)
        self.ec.update([], log=lambda m: None)
        self.assertEqual(len(self.calls), 2)


if __name__ == "__main__":
    unittest.main()
