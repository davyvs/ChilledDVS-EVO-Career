"""R35 (2026-12-17): the free-roam canary in freeroam_board.py. Client-minutes from the raw log, "silent" after 30 of
them without one run / launch / race (one log line, until events come again), swallowed career / Discord / scan
errors in freeroam_health.json (never a URL), and run() writing the file next to the board. Log lines in the real
0.10 format (made-up ids and names, built with test_freeroam_races.Log). Run: python test_freeroam_canary.py [-v]"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("freeroam_board", os.path.join(HERE, "freeroam_board.py"))
fb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fb)
from test_freeroam_races import TA, Log, two_player_race   # noqa: E402  the same log builder

NOW = "2026-12-20 21:00:00"


def idle(clients=3, minutes=10, start=0):
    """Clients that do something (lobby, groups) every minute but never finish anything."""
    L = Log()
    for m in range(minutes):
        for c in range(clients):
            L.at(start + m * 60 + c).cmd(20 + c, 0, "JOIN", "RACE", 37, "999").stage(20 + c, 0, "NONE", "LOBBY")
    return L


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def scan(lines):
    can, tr = fb.Canary(), fb.Tracker()
    for ln in lines:
        tr.feed(ln)
        can.line(ln)
    return can, tr.take()


class CanaryCountTest(unittest.TestCase):
    def test_client_minutes_are_distinct_clients_per_log_minute(self):
        can, ev = scan(idle(clients=3, minutes=4).lines)
        self.assertEqual(len(can.pairs), 12)
        self.assertEqual(ev, [])

    def test_raw_lines_are_counted_even_when_nothing_is_understood(self):
        L = Log()
        L.split("zzzz-9999", 1000, 0).lap("zzzz-9999", "01:00.000").cmd(5, 0, "START", "TIMEATTACK", 0, TA)
        can, _ = scan(L.lines)
        self.assertEqual(can.raw, {"laps": 1, "splits": 1, "starts": 1})

    def test_lines_without_a_client_tag_do_not_count(self):
        L = Log()
        L.noise().split("zzzz-9999", 1000, 0).gone(5)
        self.assertEqual(scan(L.lines)[0].pairs, set())


class HealthTest(unittest.TestCase):
    def test_thirty_client_minutes_without_events_is_silent_once(self):
        said, h = [], {}
        can, ev = scan(idle(clients=3, minutes=9).lines)            # 27: not yet
        fb.health_update(h, can, ev, NOW, log=said.append)
        self.assertFalse(h["silent"])
        can, ev = scan(idle(clients=3, minutes=1, start=600).lines)  # 30
        fb.health_update(h, can, ev, NOW, log=said.append)
        self.assertTrue(h["silent"])
        self.assertEqual(h["silent_since"], NOW)
        self.assertEqual(len(said), 1)
        self.assertIn("canary: SILENT: 30 client-minutes", said[0])
        self.assertIn("nobody finished a route", said[0])            # no raw lap / split lines either
        can, ev = scan(idle(clients=3, minutes=5, start=700).lines)
        fb.health_update(h, can, ev, NOW, log=said.append)
        self.assertEqual(len(said), 1)                                # said once, not every minute
        self.assertEqual(h["since_event"]["client_minutes"], 45)

    def test_raw_laps_without_events_point_at_the_parser(self):
        said, h = [], {}
        L = idle(clients=6, minutes=5)
        L.split("zzzz-9999", 1000, 0).lap("zzzz-9999", "01:00.000")   # a lap line for a car the Tracker never saw
        can, ev = scan(L.lines)
        self.assertEqual(ev, [])
        fb.health_update(h, can, ev, NOW, log=said.append)
        self.assertTrue(h["silent"])
        self.assertIn("the parser may no longer match the log", said[0])

    def test_events_end_silence_and_reset_the_window(self):
        said, h = [], {}
        can, ev = scan(idle(clients=5, minutes=6).lines)
        fb.health_update(h, can, ev, NOW, log=said.append)
        self.assertTrue(h["silent"])
        can, ev = scan(two_player_race().lines)
        self.assertTrue(ev)
        fb.health_update(h, can, ev, "2026-12-20 21:05:00", log=said.append)
        self.assertFalse(h["silent"])
        self.assertIsNone(h["silent_since"])
        self.assertEqual(h["since_event"]["client_minutes"], 0)
        self.assertEqual(h["last_event"][:10], "2026-12-20")
        self.assertEqual(h["totals"]["races"], 1)
        self.assertGreaterEqual(h["totals"]["runs"], 2)
        self.assertEqual(len(said), 2)
        self.assertIn("runs again", said[1])

    def test_errors_keep_no_url(self):
        h = fb.health_error({}, "career", ValueError("unknown url type: 'https://discord.example/api/webhooks/1/abc'"), NOW)
        fb.health_error(h, "career", KeyError("x"), NOW)
        self.assertEqual(h["errors"], {"career": 2})
        h = fb.health_error(h, "discord", ValueError("post to https://discord.example/api/webhooks/1/abc failed"), NOW)
        self.assertNotIn("discord.example", json.dumps(h))
        self.assertIn("<url>", h["last_error"]["error"])
        self.assertEqual(h["last_error"]["where"], "discord")


class RunWritesHealthTest(unittest.TestCase):
    """run() end to end in a temp folder: dry (no Discord), a career module that throws, the health file next to it."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.log = os.path.join(self.tmp, "nssm-service.log")
        with open(self.log, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(idle(clients=4, minutes=8).lines) + "\n")
        cfgp = os.path.join(self.tmp, "config.json")
        with open(cfgp, "w", encoding="utf-8") as f:
            json.dump({"webhook_url": "https://discord.example/api/webhooks/0/test", "server_label": "test", "log_path": self.log}, f)
        self.p = [mock.patch.object(fb, n, os.path.join(self.tmp, v)) for n, v in
                  (("CONFIG", "config.json"), ("STATE", "state.json"), ("EXPORT", "board.json"), ("HEALTH", "health.json"))]
        for x in self.p:
            x.start()
        fb._FOLLOWER = fb._TRACKER = None
        boom = types.ModuleType("evo_career")
        boom.update = mock.Mock(side_effect=RuntimeError("career exploded"))
        self.mods = mock.patch.dict(sys.modules, {"evo_career": boom})
        self.mods.start()

    def tearDown(self):
        self.mods.stop()
        for x in self.p:
            x.stop()
        fb._FOLLOWER = fb._TRACKER = None
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_health_file(self):
        with mock.patch("builtins.print") as said:
            fb.run(dry=True)
        h = read(os.path.join(self.tmp, "health.json"))
        self.assertEqual(sum("canary: SILENT" in str(c.args[0]) for c in said.call_args_list), 1)   # the one service-log line
        self.assertTrue(h["silent"])                                   # 32 client-minutes, nothing finished
        self.assertEqual(h["since_event"]["client_minutes"], 32)
        self.assertEqual(h["errors"], {"career": 1})
        self.assertIn("career exploded", h["last_error"]["error"])
        self.assertEqual(h["log_offset"], os.path.getsize(self.log))
        self.assertEqual(h["scans"], 1)
        with mock.patch("builtins.print"):
            fb.run(dry=True)                                           # nothing new in the log
        h = read(os.path.join(self.tmp, "health.json"))
        self.assertEqual((h["scans"], h["since_event"]["client_minutes"]), (2, 32))


if __name__ == "__main__":
    unittest.main()
