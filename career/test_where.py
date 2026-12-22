import unittest
from unittest import mock

import evo_where as WH
from test_evo_fix61_rp import make_core


class Net:
    def __init__(self):
        self.st = {}

    def snapshot(self):
        return self.st

    def server_to_local(self, ms):
        return ms / 1000.0


def status(ts, named=1, clients=1):
    return {"who": {"ts": ts, "nords": named}, "servers": [{"key": "nords", "clients": clients}]}


class WhereTest(unittest.TestCase):
    def run_for(self, secs, me=None, lag=20, named=1, clients=1, driving=True, relay=True, who=True):
        """A list a minute, read `lag` s later. -> what the check said, second by second"""
        out = []
        for _ in range(secs):
            self.t += 1
            if relay:
                self.net.st = {"now": self.t * 1000, "me": me}
            if self.want:
                self.want = False
                s = status((self.t - lag) // 60 * 60, named, clients)
                if not who:
                    del s["who"]
                self.w.answers.append((s, 0.0))
            out.append(self.w.tick(self.t, driving))
        return out

    def setUp(self):
        self.t, self.want, self.net = 6000, False, Net()
        self.w = WH.Where(self.net, clock=lambda: self.t, fetch=lambda: setattr(self, "want", True))

    def test_ours_at_once_and_elsewhere_only_after_two_lists(self):
        self.assertEqual(set(self.run_for(300, {"server": "nords"})), {True})
        out = self.run_for(400)
        self.assertNotIn(False, out[:100])
        self.assertIs(out[-1], False)
        self.assertIs(self.run_for(1, {"server": "nords"})[0], True)              # joined ours: at once

    def test_a_join_of_ours_is_never_called_elsewhere(self):
        self.assertNotIn(False, self.run_for(100) + self.run_for(300, {"server": "nords"}))

    def test_doubt_says_nothing(self):
        for kw in ({"lag": 400}, {"named": 1, "clients": 2}, {"who": False}, {"driving": False}, {"relay": False}):
            self.setUp()
            self.net.st = {"now": self.t * 1000, "me": None}
            self.assertEqual(set(self.run_for(500, **kw)), {None}, kw)

    def test_the_job_is_stopped_only_when_the_names_agree(self):
        core, sent, clock = make_core()
        core.set_elsewhere(True)
        core.set_elsewhere(True)
        self.assertEqual([t for _k, t in core.toasts].count(WH.TEXT), 1)
        self.assertEqual(core.status_line(), ("warn", WH.TEXT))
        for me, game, stop in (({"known": True, "name": "Kai R"}, "Kai.R", True), ({"known": True, "name": "Kai R"}, "Bob", False),
                               ({"known": False, "name": "Kai R"}, "Kai.R", False), ({}, "", False)):
            core.server_me, core.c["driver_name"] = me, game
            self.assertEqual(core.pays_nowhere(), stop)
            self.assertEqual("only pay" in core.accept("x", clock.t)[1], stop)
        core.server_me, core.c["driver_name"] = {"known": True, "name": "Kai R"}, "Kai.R"
        core.set_elsewhere(False)
        self.assertFalse(core.pays_nowhere())


if __name__ == "__main__":
    unittest.main()
