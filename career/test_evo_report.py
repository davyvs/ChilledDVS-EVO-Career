"""The app's log and the "Something is wrong" zip (evo_report.py): nothing private gets into the zip. Made-up data."""
import io
import os
import re
import tempfile
import time
import unittest
import zipfile

import evo_report as R

SID = "7656119" + "0000000042"
TOKEN = "abc123" * 8
RELAY = "relay-pass-1"
DIRTY = (f"driver Max Eifel ({SID}) from 203.0.113.7:9700 and 2001:db8:0:0:0:0:0:7 or fe80::1, mail max@example.com, "
         f"Authorization {TOKEN}, relay {RELAY}, C:\\Users\\maxe\\AppData\\x.json, "
         "https://example.com/a?token=zz&id=1, type this code on the page: QK7P2 now")


class ScrubTest(unittest.TestCase):
    def test_everything_private_goes(self):
        out = R.scrub(DIRTY, [RELAY, TOKEN], ["Max Eifel"])
        for bad in (SID, TOKEN, RELAY, "Max Eifel", "203.0.113.7", "2001:db8", "fe80", "max@example", "maxe", "token=zz", "QK7P2"):
            self.assertNotIn(bad, out)
        self.assertFalse(R.leaks(out, [RELAY, TOKEN], ["Max Eifel"]))

    def test_plain_log_lines_stay_readable(self):
        for s in ("Waiting for AC EVO: start the game and join a ChilledDVS EVO server.", "12:34:56 lap 4:20.123 +1.2",
                  "EVO app 6.3.0", "job taxi done: 4.2 km in 312 s", 'File "evo_drift.py", line 9067, in _live_loop'):
            self.assertEqual(R.scrub(s), s)

    def test_a_windows_name_with_a_space(self):
        self.assertNotIn("Eifel", R.scrub(r"C:\Users\Max Eifel\Documents\a.txt"))

    def test_a_driver_called_driver_does_not_empty_the_zip(self):
        s = R.scrub(f"driver Max {SID}", (), ["driver", "Max"])
        self.assertEqual(s, "driver <driver> <id>")
        self.assertFalse(R.leaks(s, (), ["driver", "Max"]))

    def test_many_names_do_not_hold_up_a_log_line(self):
        names = {f"{chr(97 + i % 26)}{i * 7919 % 9973}x{i}" for i in range(3000)}
        t = time.perf_counter()
        for i in range(20):
            R.scrub(f"job {i} done by {sorted(names)[i]}", (), names)
        self.assertLess(time.perf_counter() - t, 0.5)

    def test_secrets_of_the_settings(self):
        got = R.secrets_of({"relay_secret": RELAY, "drag_token": TOKEN, "menu_key": "F7F7F7", "driver_name": "Max", "x_fp": "abcdef"})
        self.assertEqual(sorted(got), sorted([RELAY, TOKEN, "abcdef"]))


class LogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = self.tmp.name

    def read(self, name=R.LOG_NAME):
        with open(os.path.join(self.home, name), encoding="utf-8") as f:
            return f.read()

    def test_whole_lines_repeats_and_the_drift_line(self):
        log = R.Log(self.home)
        self.addCleanup(log.close)
        out = io.StringIO()
        t = R.Tee(out, log)
        t.write("hel")
        t.write("lo\n")
        for _ in range(3):
            t.write("same error\n")
        t.write("\r  drifting: 100\r  drifting: 200\n")
        t.write(f"id {SID}\n")
        text = self.read()
        self.assertEqual(len(re.findall("same error", text)), 1)
        self.assertIn("came 2 more times", text)
        self.assertIn("hello", text)
        self.assertNotIn("drifting", text)
        self.assertNotIn(SID, text)
        self.assertIn(SID, out.getvalue())                    # the console itself is as before

    def test_it_never_grows_past_two_files(self):
        log = R.Log(self.home)
        self.addCleanup(log.close)
        for i in range(3000):
            log.line(f"line {i} " + "x " * 200)
        self.assertEqual(sorted(os.listdir(self.home)), [R.LOG_NAME, R.LOG_PREV])
        for n in (R.LOG_NAME, R.LOG_PREV):
            self.assertLessEqual(os.path.getsize(os.path.join(self.home, n)), R.LOG_MAX + 4000)

    def test_no_console_and_a_dead_log_do_not_raise(self):
        log = R.Log(self.home)
        t = R.Tee(None, log)
        self.assertEqual(t.write("a\n"), 2)
        t.flush()
        log.close()
        t.write("b\n")

    def test_the_zip(self):
        log = R.Log(self.home)
        log.line("before")
        log.f.write(DIRTY + "\n")                             # as if the log had missed it: the zip still scrubs
        log.close()
        path = R.make_report(self.home, "ok " + DIRTY, {"menu_key": "F7", "relay_secret": RELAY, "drag_token": TOKEN,
                                                        "rp_voice": True, "names": ["x"]}, [RELAY, TOKEN], ["Max Eifel"], now=0)
        with zipfile.ZipFile(path) as z:
            self.assertEqual(sorted(z.namelist()), sorted(["report.txt", "settings.txt", R.LOG_NAME]))
            data = "\n".join(z.read(n).decode("utf-8") for n in z.namelist())
        for bad in (SID, TOKEN, RELAY, "Max Eifel", "203.0.113.7", "maxe", "relay_secret", "drag_token", "QK7P2"):
            self.assertNotIn(bad, data)
        for good in ("menu_key = F7", "rp_voice = True", "before"):
            self.assertIn(good, data)
        for i in range(1, 9):
            R.make_report(self.home, "x", now=i * 60)
        self.assertEqual(len(os.listdir(os.path.dirname(path))), R.KEEP_REPORTS)


if __name__ == "__main__":
    unittest.main()
