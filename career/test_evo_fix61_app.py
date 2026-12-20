"""EVO app 6.1 round 2 (2026-12-20), Builder APP: a test for every round-2 fix in evo_drift.py.

* Drag arming (ROUND1_OPEN a): a cut of the real 19/12 EVO probe (194 samples at 10 Hz; numbers only: seconds from the
  probe start, km/h @28, rpm @20, gear @16, brake @8; no name, no position) proves that the three brisk pull-aways and
  an engine-off creep never arm the solo timer, and that car B's brake-held launch arms at 183.73 s and is timed.
* ZC-03 / LINK-4 sign-in order and Sign out, ZC-04 one copy at a time (a real named mutex; a child Python holds it),
  ZC-05 the name from AC EVO, ZC-06 menu settings in APP_HOME, ZC-07 refused texts, ZC-08 the Settings buttons, ZC-09
  wait_for_game's console, ZC-10 saving before the end, contract 1 (F3) the roleplay outbox, contract 2 (LINK-1 /
  LINK-5) the typed check code and the last polls, D3 the garage note, ROUND1_OPEN b the HUD bar lifts itself.
* Round 3 (2026-12-20): D8c (in gear without the brake the revs are held a full second; a slow clutch never arms),
  the Pay-history trim that dropped a new purchase behind 10 waiting roleplay actions, no outbox re-sends while the
  sign-in is refused (401), "for this Windows user", logging off / shutting down through the hidden session window,
  the sign-in texts that ask for the typed code, all 110 badges of 6.1 (6.0 cut them at 40).

No network (urlopen is blocked), no game, nothing of this PC's app folder (APP_HOME and every file in it point into a
temporary folder for the whole module), no window on screen. Run from the stage folder:
    python -m unittest test_evo_fix61_app -q
"""
import contextlib
import inspect
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_drift as ed  # noqa: E402

_real_urlopen = urllib.request.urlopen
ORIG = {k: getattr(ed, k) for k in ("APP_HOME", "SIGNIN_FILE", "CONFIG_TOKEN_OFF", "MENU_SETTINGS", "OLD_MENU_SETTINGS")}
RELAY = "https://chilleddvs.com/webhook/drift"
ME_URL = "https://chilleddvs.com/api/evo-app/me"
ACT_URL = "https://chilleddvs.com/api/evo-app/action"
TOKEN = "a1b2c3d4" * 8                       # made up: 64 characters like a real one
OTHER = "f0e1d2c3" * 8
CONF_TOKEN = "c0ffee00" * 8
_HOME, _TK = {}, []


def _no_network(*a, **kw):
    raise AssertionError("a test tried to use the real network")


def setUpModule():
    urllib.request.urlopen = _no_network
    _HOME["dir"] = tempfile.TemporaryDirectory()
    root = _HOME["dir"].name
    home = _HOME["home"] = os.path.join(root, "EVO-App")
    _HOME["patches"] = [mock.patch.object(ed, "APP_HOME", home),
                        mock.patch.object(ed, "CONFIG", os.path.join(root, "config.json")),
                        mock.patch.object(ed, "SIGNIN_FILE", os.path.join(home, "signin.json")),
                        mock.patch.object(ed, "CONFIG_TOKEN_OFF", os.path.join(home, "config_token_off.json")),
                        mock.patch.object(ed, "MENU_SETTINGS", os.path.join(home, "menu_settings.json")),
                        mock.patch.object(ed, "OLD_MENU_SETTINGS", os.path.join(root, "next_to_the_exe", "menu_settings.json")),
                        mock.patch.object(ed, "RP_OUTBOX_FILE", None),
                        mock.patch.object(ed, "builtin_cfg", lambda: {"relay_url": RELAY, "relay_secret": "S3CRET-test"})]
    for p in _HOME["patches"]:
        p.start()


def tearDownModule():
    urllib.request.urlopen = _real_urlopen
    while _TK:
        _TK.pop().destroy()
    for p in reversed(_HOME.pop("patches", [])):
        p.stop()
    if "dir" in _HOME:
        _HOME.pop("dir").cleanup()


def tk_root():
    if not _TK:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        _TK.append(root)
    return _TK[0]


def hidden():
    """No Tk window on screen and no focus taken from whatever has it (the game, the desktop)."""
    import tkinter
    stack = contextlib.ExitStack()
    for p in (mock.patch.object(tkinter.Wm, "deiconify", lambda self: None),
              mock.patch.object(ed.HudBar, "_click_through", lambda self: None),
              mock.patch.object(ed, "_click_through", lambda win, alpha=235: None),
              mock.patch.object(ed, "take_focus", lambda hwnd: 0),
              mock.patch.object(ed, "give_focus", lambda prev: None)):
        stack.enter_context(p)
    return stack


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def raw(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class HomeTest(unittest.TestCase):
    """Every test starts with an empty app folder and no config.json."""

    def setUp(self):
        for p in (ed.CONFIG, ed.OLD_MENU_SETTINGS):
            if os.path.exists(p):
                os.remove(p)
        home = _HOME["home"]
        if os.path.isdir(home):
            for n in os.listdir(home):
                os.remove(os.path.join(home, n))


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Resp:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def read(self, n=-1):
        return self.body if n is None or n < 0 else self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeWeb:
    """chilleddvs.com: answers from a script (dict = JSON 200, bytes = a raw 200, exception = raised)."""

    def __init__(self, *script):
        self.script, self.calls = list(script), []

    def __call__(self, req, timeout=None):
        self.calls.append({"url": req.full_url, "headers": {k.lower(): v for k, v in req.header_items()},
                           "body": json.loads(req.data.decode("utf-8")) if req.data else None, "raw": req.data or b""})
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return Resp(item if isinstance(item, bytes) else json.dumps(item).encode())


def http_error(code, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else b""
    return urllib.error.HTTPError(ACT_URL, code, "x", headers or {}, io.BytesIO(data))


class StatusNet:
    """MenuNet's face for the pages: a fixed status (ok, bad_key...), signed or not, rows in "sent"."""

    def __init__(self, status="ok", signed=True, me=None, sent=()):
        self.status, self.signed, self.me, self.sent = status, signed, me, list(sent)
        self.version, self.why_off, self.error = 1, "", ""

    def want(self, on):
        pass

    def act(self, *a, **kw):
        return "0" * 16

    def snapshot(self):
        return {"version": self.version, "status": self.status, "error": self.error, "me": self.me, "me_at": 0.0,
                "actions": "on" if self.me else "unknown", "signed": self.signed, "sent": [dict(s) for s in self.sent]}

    def pop_events(self):
        return []


class CareerStub:
    def __init__(self):
        self.net = self

    def snapshot(self):
        return (1, ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", []), 0.0, "ok", "")


def menu_cfg(**kw):
    c = ed.menu_defaults(ed.career_defaults({"driver_name": "Chilled DVS", "relay_url": RELAY, "relay_secret": "x"}))
    c.update(kw)
    return c


def make_mode(net=None, clock=None, ui=None, **cfg):
    return ed.MenuMode(menu_cfg(**cfg), CareerStub(), net=net or StatusNet(), hotkey=ed._NoHotkey(), ui=ui,
                       clock=clock or Clock())


# ------------------------------------------------------------------------------------- the 19/12 probe (masked)
# (t s from the probe start, km/h @28, rpm @20, gear @16 (0 R, 1 N, 2 1st), brake @8 (0..1)); 10 Hz as recorded.
# Cut by scratchpad app61r2/gen_fixture.py from _probe_frames-20261219-2328.bin.gz (physics page only).
# neutral, brake off, gas flat: 1,100 -> 7,870 rpm at 0 km/h, 1st at 1.41 s (30 samples)
PULL_AWAY_1 = (
    (0.00, 0.00, 1096, 1, 0.00), (0.10, 0.00, 1156, 1, 0.00), (0.20, 0.00, 1208, 1, 0.00),
    (0.30, 0.00, 1477, 1, 0.00), (0.40, 0.00, 1992, 1, 0.00), (0.50, 0.00, 2718, 1, 0.00),
    (0.60, 0.00, 3477, 1, 0.00), (0.70, 0.00, 4459, 1, 0.00), (0.80, 0.00, 5619, 1, 0.00),
    (0.90, 0.00, 6782, 1, 0.00), (1.01, 0.00, 7807, 1, 0.00), (1.11, 0.00, 7874, 1, 0.00),
    (1.21, 0.00, 7580, 1, 0.00), (1.31, 0.00, 7312, 1, 0.00), (1.41, 0.55, 6558, 2, 0.00),
    (1.51, 2.79, 6499, 2, 0.00), (1.61, 5.16, 6525, 2, 0.00), (1.71, 7.54, 5994, 2, 0.00),
    (1.81, 9.72, 4964, 2, 0.00), (1.91, 12.00, 3920, 2, 0.00), (2.01, 14.03, 2957, 2, 0.00),
    (2.11, 16.27, 2111, 2, 0.00), (2.21, 17.85, 1576, 2, 0.00), (2.31, 17.08, 1954, 2, 0.00),
    (2.41, 16.45, 2134, 2, 0.00), (2.51, 16.65, 1950, 2, 0.00), (2.61, 16.89, 1866, 2, 0.00),
    (2.71, 16.53, 1978, 2, 0.00), (2.81, 16.49, 2015, 2, 0.00), (2.91, 16.60, 2001, 2, 0.00),
)
# engine off (rpm -65..60) rolling at under 1 km/h with the brake on and off (22 samples)
ENGINE_OFF_CREEP = (
    (8.04, 1.09, 59, 2, 1.00), (8.14, 0.19, 26, 2, 1.00), (8.24, 0.58, 1, 2, 1.00), (8.34, 0.61, -24, 2, 1.00),
    (8.44, 0.20, -65, 2, 0.52), (8.54, 0.03, -42, 2, 0.01), (8.65, 0.03, -11, 2, 0.00), (8.75, 0.03, 10, 2, 0.00),
    (8.85, 0.06, 18, 2, 0.00), (8.95, 0.12, 17, 2, 0.00), (9.05, 0.19, 16, 2, 0.00), (9.15, 0.24, 21, 2, 0.00),
    (9.25, 0.27, 28, 2, 0.00), (9.35, 0.31, 36, 2, 0.00), (9.45, 0.34, 41, 2, 0.00), (9.55, 0.38, 44, 2, 0.00),
    (9.65, 0.42, 47, 2, 0.00), (9.75, 0.46, 51, 2, 0.00), (9.85, 0.49, 56, 2, 0.00), (9.95, 0.53, 60, 2, 0.00),
    (10.39, 0.00, 1, 2, 0.01), (10.49, 0.00, 1, 2, 0.28),
)
# crank (115-497 rpm), then 1,340 -> 7,970 rpm in neutral, brake off; 1st at 17.13 s (30 samples)
PULL_AWAY_2 = (
    (15.52, 0.00, 0, 1, 0.00), (15.62, 0.00, 0, 1, 0.00), (15.72, 0.00, 0, 1, 0.00), (15.82, 0.00, 115, 1, 0.00),
    (15.92, 0.00, 241, 1, 0.00), (16.02, 0.00, 371, 1, 0.00), (16.12, 0.00, 497, 1, 0.00),
    (16.22, 0.00, 1340, 1, 0.00), (16.32, 0.00, 2151, 1, 0.00), (16.42, 0.00, 2906, 1, 0.00),
    (16.52, 0.00, 3713, 1, 0.00), (16.63, 0.00, 4764, 1, 0.00), (16.73, 0.00, 5959, 1, 0.00),
    (16.83, 0.00, 7069, 1, 0.00), (16.93, 0.00, 7969, 1, 0.00), (17.03, 0.00, 7924, 1, 0.00),
    (17.13, 1.44, 6570, 2, 0.00), (17.23, 3.74, 6744, 2, 0.00), (17.33, 6.23, 6709, 2, 0.00),
    (17.43, 8.48, 6733, 2, 0.00), (17.53, 10.65, 6584, 2, 0.00), (17.63, 12.76, 6259, 2, 0.00),
    (17.73, 15.00, 5843, 2, 0.00), (17.83, 17.21, 5380, 2, 0.00), (17.93, 19.47, 4861, 2, 0.00),
    (18.03, 21.63, 4328, 2, 0.00), (18.13, 23.87, 3661, 2, 0.00), (18.23, 25.92, 2958, 2, 0.00),
    (18.34, 26.55, 2800, 2, 0.00), (18.44, 25.82, 3150, 2, 0.00),
)
# crank, revs to 7,950 in neutral, brake off; 1st in at 124.25 s, 0.3 s before 1 km/h (40 samples)
PULL_AWAY_3 = (
    (121.54, 0.00, -2, 1, 0.00), (121.64, 0.00, -2, 1, 0.00), (121.74, 0.00, -1, 1, 0.00),
    (121.84, 0.00, -1, 1, 0.00), (121.94, 0.00, -1, 1, 0.00), (122.04, 0.00, 117, 1, 0.00),
    (122.14, 0.00, 243, 1, 0.00), (122.24, 0.00, 373, 1, 0.00), (122.34, 0.00, 500, 1, 0.00),
    (122.44, 0.00, 1341, 1, 0.00), (122.54, 0.00, 2153, 1, 0.00), (122.64, 0.00, 2910, 1, 0.00),
    (122.74, 0.00, 3715, 1, 0.00), (122.84, 0.00, 4611, 1, 0.00), (122.95, 0.00, 4668, 1, 0.00),
    (123.05, 0.00, 4383, 1, 0.00), (123.15, 0.00, 4126, 1, 0.00), (123.25, 0.00, 4254, 1, 0.00),
    (123.35, 0.00, 5109, 1, 0.00), (123.45, 0.00, 6135, 1, 0.00), (123.55, 0.00, 7178, 1, 0.00),
    (123.65, 0.00, 7957, 1, 0.00), (123.75, 0.00, 7683, 1, 0.00), (123.85, 0.00, 7520, 1, 0.00),
    (123.95, 0.00, 7594, 1, 0.00), (124.05, 0.00, 7936, 1, 0.00), (124.15, 0.00, 7905, 1, 0.00),
    (124.25, 0.01, 7873, 2, 0.00), (124.35, 0.05, 7688, 2, 0.00), (124.45, 0.70, 6697, 2, 0.00),
    (124.55, 1.41, 7202, 2, 0.00), (124.65, 2.10, 7126, 2, 0.00), (124.75, 2.83, 7083, 2, 0.00),
    (124.86, 3.80, 7280, 2, 0.00), (124.96, 5.02, 7443, 2, 0.00), (125.06, 6.52, 7515, 2, 0.00),
    (125.16, 8.05, 7594, 2, 0.00), (125.26, 9.61, 7723, 2, 0.00), (125.36, 11.08, 7845, 2, 0.00),
    (125.46, 12.61, 7797, 2, 0.00),
)
# car B: engine off in R on the brake (0.65-0.90), crank, revs to the limiter on the brake (0.68), off the brake, N, 1st at 185.74 s, launch at 186.14 s (72 samples)
BRAKE_HELD_LAUNCH = (
    (179.01, 0.00, 0, 1, 0.71), (179.11, 0.00, 0, 1, 0.71), (179.21, 0.00, 0, 1, 0.71), (179.31, 0.00, 0, 1, 0.65),
    (179.41, 0.00, 0, 0, 0.65), (179.51, 0.03, 0, 0, 0.65), (179.61, 0.02, 0, 0, 0.65), (179.71, 0.01, 0, 0, 0.64),
    (179.82, 0.01, 0, 0, 0.65), (179.92, 0.01, 0, 0, 0.81), (180.02, 0.02, 0, 0, 0.90), (180.12, 0.02, 0, 0, 0.89),
    (180.22, 0.01, 0, 0, 0.86), (180.32, 0.01, 0, 0, 0.82), (180.42, 0.01, 0, 0, 0.81), (180.52, 0.00, 0, 0, 0.80),
    (180.62, 0.00, 0, 0, 0.77), (180.72, 0.00, 0, 0, 0.75), (180.82, 0.00, 0, 0, 0.73), (180.92, 0.00, 0, 0, 0.72),
    (181.02, 0.00, 0, 0, 0.71), (181.12, 0.01, 0, 0, 0.71), (181.22, 0.01, 0, 0, 0.71), (181.32, 0.01, 0, 0, 0.70),
    (181.42, 0.01, 0, 0, 0.70), (181.52, 0.01, 0, 0, 0.70), (181.62, 0.01, 0, 0, 0.70), (181.72, 0.01, 0, 0, 0.70),
    (181.82, 0.01, 0, 0, 0.70), (181.92, 0.01, 1, 0, 0.70), (182.03, 0.01, 59, 0, 0.70), (182.13, 0.01, 119, 0, 0.70),
    (182.23, 0.01, 177, 0, 0.70), (182.33, 0.01, 236, 0, 0.70), (182.43, 0.01, 294, 0, 0.70),
    (182.53, 0.01, 354, 0, 0.70), (182.63, 0.01, 412, 0, 0.70), (182.73, 0.01, 471, 0, 0.70),
    (182.83, 0.01, 529, 0, 0.70), (182.93, 0.06, 589, 0, 0.70), (183.03, 0.04, 647, 0, 0.69),
    (183.13, 0.01, 810, 0, 0.69), (183.23, 0.00, 2105, 0, 0.69), (183.33, 0.00, 4420, 0, 0.68),
    (183.43, 0.00, 7164, 0, 0.68), (183.53, 0.00, 7451, 0, 0.68), (183.63, 0.00, 7480, 0, 0.68),
    (183.73, 0.00, 7432, 0, 0.68), (183.83, 0.00, 7395, 0, 0.68), (183.94, 0.00, 7288, 0, 0.62),
    (184.04, 0.03, 6919, 0, 0.56), (184.14, 0.04, 6665, 0, 0.49), (184.24, 0.03, 7334, 1, 0.41),
    (184.34, 0.01, 7512, 1, 0.30), (184.44, 0.00, 7484, 1, 0.11), (184.54, 0.00, 7421, 1, 0.00),
    (184.64, 0.00, 7368, 1, 0.00), (184.74, 0.00, 7325, 1, 0.00), (184.84, 0.00, 7350, 1, 0.00),
    (184.94, 0.00, 7418, 1, 0.00), (185.04, 0.00, 7399, 1, 0.00), (185.14, 0.00, 7358, 1, 0.00),
    (185.24, 0.00, 7290, 1, 0.00), (185.34, 0.00, 6913, 1, 0.00), (185.44, 0.00, 6562, 1, 0.00),
    (185.54, 0.00, 6230, 1, 0.00), (185.64, 0.00, 5918, 1, 0.00), (185.74, 0.00, 5646, 2, 0.00),
    (185.84, 0.02, 6170, 2, 0.00), (185.94, 0.18, 7352, 2, 0.00), (186.04, 0.68, 6993, 2, 0.00),
    (186.14, 1.68, 7179, 2, 0.00),
)

PULL_AWAYS = (("pull-away 1", PULL_AWAY_1), ("pull-away 2", PULL_AWAY_2), ("pull-away 3", PULL_AWAY_3))


def feed(rows, timer=None, brake=None):
    """Probe rows through a solo DragTimer ("revs"). brake: this pedal value instead of the recorded one.
    -> (timer, [(t, state) at every change], [finished runs])"""
    timer = timer or ed.DragTimer(ed.M_QUARTER, auto="revs")
    changes, runs, prev = [], [], timer.state
    for t, kmh, rpm, gear, b in rows:
        r = timer.step(kmh, t, rpm, b if brake is None else brake, gear)
        if timer.state != prev:
            changes.append((t, timer.state))
            prev = timer.state
        if r is not None:
            runs.append(r)
    return timer, changes, runs


class ProbeArmingTest(unittest.TestCase):
    """ROUND1_OPEN (a): "why every time I start to drive the drag starts?" on real EVO telemetry."""

    def test_the_fixture_holds_the_trap_of_round_1(self):
        self.assertEqual(sum(len(r) for r in (PULL_AWAY_1, ENGINE_OFF_CREEP, PULL_AWAY_2, PULL_AWAY_3, BRAKE_HELD_LAUNCH)),
                         194)
        for name, rows in PULL_AWAYS:                # >= 3,000 rpm at a standstill for >= 0.5 s, brake off, in neutral
            longest, run_t, prev = 0.0, 0.0, None
            for t, kmh, rpm, gear, brake in rows:
                dt = t - prev if prev is not None else 0.0
                prev = t
                run_t = run_t + dt if kmh < 1.0 and rpm >= 3000 else 0.0
                longest = max(longest, run_t)
            self.assertGreaterEqual(longest, 0.5, name)
            self.assertTrue(all(r[4] == 0.0 for r in rows), name)

    def test_brisk_pull_aways_and_an_engine_off_creep_never_arm(self):
        for name, rows in PULL_AWAYS + (("engine-off creep", ENGINE_OFF_CREEP),):
            timer, changes, runs = feed(rows)
            self.assertEqual((changes, runs), ([], []), name)

    def test_the_same_revs_with_the_brake_down_would_arm(self):
        # the brake / gear condition is what keeps them idle, not the rpm part of the rule
        for name, rows in PULL_AWAYS:
            _, changes, _ = feed(rows, brake=0.7)
            self.assertIn("armed", [s for _, s in changes], name)

    def test_the_brake_held_launch_arms_and_its_run_is_timed(self):
        timer, changes, runs = feed(BRAKE_HELD_LAUNCH)
        self.assertEqual([s for _, s in changes], ["armed", "running"])
        (t_arm, _), (t_go, _) = changes
        self.assertAlmostEqual(t_arm, 183.73, places=2)     # 4,420 -> 7,480 rpm on the brake (0.68) for 0.5 s
        self.assertAlmostEqual(t_go, 186.14, places=2)      # 1st in at 185.74, moving at 186.14
        self.assertIsNone(timer.low_rpm)                     # engine off (0-1 rpm) and the crank (59-589) are no idle
        t, kmh = t_go, 1.68                                  # then a pull like a real launch: 25 km/h a second
        while not runs and t < t_go + 30:
            t, kmh = round(t + 0.1, 2), min(250.0, kmh + 2.5)
            r = timer.step(kmh, t, 7000, 0.0, 4)
            if r is not None:
                runs.append(r)
        self.assertEqual(len(runs), 1)
        run = runs[0]
        self.assertTrue(10.0 < run["et_402"] / 1000 < 11.5, run)
        self.assertTrue(3.5 < run["t_100"] / 1000 < 4.5, run)
        self.assertIsNotNone(run["t_60ft"])
        self.assertEqual(timer.state, "idle")

    def test_armed_with_an_unknown_idle_the_revs_dropped_rule_still_works(self):
        rows = [r for r in BRAKE_HELD_LAUNCH if r[0] <= 183.73]
        timer, changes, _ = feed(rows)
        self.assertEqual(changes[-1][1], "armed")
        t = rows[-1][0]
        for _ in range(22):                                  # back to 1,200 rpm (< 1.5 x the 1,000 guess) for 2.2 s
            t = round(t + 0.1, 2)
            timer.step(0.0, t, 1200, 0.68, 0)
        self.assertEqual((timer.state, timer.disarmed), ("idle", "revs dropped"))


class Steps:
    """50 Hz synthetic samples: go(seconds, rpm (number or f(t)), kmh, brake, gear)."""

    def __init__(self, timer=None):
        self.timer, self.t = timer or ed.DragTimer(ed.M_QUARTER, auto="revs"), 100.0

    def go(self, seconds, rpm, kmh=0.0, brake=0.0, gear=1):
        for _ in range(int(round(seconds * 50))):
            self.t += 0.02
            self.timer.step(kmh, self.t, rpm(self.t) if callable(rpm) else rpm, brake, gear)
        return self.timer


class EngineSpeedTest(unittest.TestCase):
    def test_under_600_rpm_is_no_engine_speed(self):
        for v in (None, True, False, 0, 1, 37, 589, 599.9, 30000, 123456, -5, "7000", float("nan")):
            self.assertIsNone(ed.engine_rpm(v), v)
        self.assertEqual((ed.engine_rpm(600), ed.engine_rpm(7480.5)), (600, 7480.5))
        self.assertEqual((ed.DRAG_RPM_MIN, ed.DRAG_REV_BRAKE, ed.DRAG_REV_GEAR, ed.DRAG_REV_HOLD_S,
                          ed.DRAG_REV_GEAR_HOLD_S), (600, 0.2, 2, 0.5, 1.0))           # r3 (D8c): 1.0 s in gear

    def test_the_idle_is_learned_from_settled_revs_only(self):
        s = Steps()
        s.go(0.5, 20, brake=1.0)                              # engine off: EVO says 1-37 rpm
        s.go(0.4, lambda t: 120 + (t * 1000) % 450, brake=1.0)   # the starter: under 600
        self.assertIsNone(s.timer.low_rpm)
        s.go(0.26, 1500, brake=1.0)                           # caught: not settled for 0.3 s yet
        self.assertIsNone(s.timer.low_rpm)
        s.go(0.1, 1500, brake=1.0)
        self.assertEqual(s.timer.low_rpm, 1500)
        s.go(0.6, 7400, brake=1.0)                            # the limiter on the brake: over 3,000, never the idle
        self.assertEqual((s.timer.low_rpm, s.timer.state), (1500, "armed"))

    def test_after_a_stall_and_a_restart_the_disarm_rules_still_work(self):
        # review defect 2: round 1 took 1-29 rpm as the idle after a stall, so "revs dropped" could never fire
        s = Steps()
        s.go(1.0, 900, brake=1.0)
        s.go(0.5, 12, brake=1.0)                              # stalled
        s.go(0.3, lambda t: 150 + (t * 1000) % 400, brake=1.0)
        s.go(0.6, 900, brake=1.0)
        self.assertEqual(s.timer.low_rpm, 900)
        s.go(0.6, 4500, brake=1.0)
        self.assertEqual(s.timer.state, "armed")
        s.go(2.1, 900, brake=1.0)                             # never launched: the revs dropped
        self.assertEqual((s.timer.state, s.timer.disarmed), ("idle", "revs dropped"))

    def test_a_gear_in_with_the_brake_off_arms_after_a_full_second_but_neutral_off_the_brake_never_does(self):
        s = Steps()
        s.go(1.0, 900)
        s.go(5.0, 6500)                                       # neutral, brake off, revving for 5 s: never
        self.assertEqual((s.timer.state, s.timer.rev_t), ("idle", 0.0))
        s.go(0.9, 6500, gear=2)                               # 1st in (clutch down), the brake off: not yet (r3, D8c)
        self.assertEqual((s.timer.state, s.timer.brake_t), ("idle", 0.0))
        self.assertAlmostEqual(s.timer.rev_t, 0.9, 6)
        s.go(0.12, 6500, gear=2)                              # ... held a full second: a launch
        self.assertEqual(s.timer.state, "armed")
        s2 = Steps()
        s2.go(1.0, 900)
        s2.go(1.2, 6500, brake=None, gear=None)               # brake and gear unknown: never
        self.assertEqual(s2.timer.state, "idle")

    def test_the_half_second_is_for_the_brake_only(self):
        # 6.1 r3 (D8c): on the brake (in neutral or in gear) 0.5 s; the brake let go in gear: the full second counts
        for gear in (1, 2):
            s = Steps()
            s.go(1.0, 900)
            s.go(0.52, 6500, brake=0.7, gear=gear)
            self.assertEqual(s.timer.state, "armed", gear)
        s = Steps()
        s.go(1.0, 900)
        s.go(0.3, 6500, brake=0.7, gear=2)                    # on the brake in 1st for 0.3 s ...
        s.go(0.4, 6500, gear=2)                               # ... then off it: 0.7 s of revs, the brake's 0.3 s gone
        self.assertEqual((s.timer.state, s.timer.brake_t), ("idle", 0.0))
        s.go(0.32, 6500, gear=2)                              # 1.02 s of staged revs: armed
        self.assertEqual(s.timer.state, "armed")
        s = Steps()
        s.go(1.0, 900)
        s.go(0.4, 6500, brake=0.7)                            # neutral on the brake 0.4 s, then off the brake: unstaged
        s.go(0.2, 6500)
        self.assertEqual((s.timer.state, s.timer.rev_t, s.timer.brake_t), ("idle", 0.0, 0.0))

    def test_a_slow_clutch_pull_away_in_gear_never_arms(self):
        # 6.1 r3 (D8c): pull-away 3 of the probe had 0.3 s of 1st-gear revs under 1 km/h before it rolled; one three
        # times as slow (0.9 s) is still no launch. With round 2's 0.5 s in gear it armed and was timed as a run.
        rows = [(round(100 + i * 0.02, 2), 0.0, 900, 1, 0.0) for i in range(50)]                  # idle, neutral
        rows += [(round(101 + i * 0.02, 2), 0.0, 6500, 2, 0.0) for i in range(45)]                # 1st in: 0.9 s
        rows += [(round(101.9 + i * 0.02, 2), 1.0 + i * 0.5, 6500, 2, 0.0) for i in range(100)]   # rolling away
        _, changes, runs = feed(rows)
        self.assertEqual((changes, runs), ([], []))
        with mock.patch.object(ed, "DRAG_REV_GEAR_HOLD_S", ed.DRAG_REV_HOLD_S):                  # the round-2 rule
            _, changes, _ = feed(rows)
        self.assertEqual([s for _, s in changes][:2], ["armed", "running"])

    def test_read_launch_takes_the_brake_from_the_physics_page(self):
        import struct

        class Shm:
            def __init__(self):
                self.b = bytearray(ed.OFF_RPM + 4)

            def read(self, n):
                return bytes(self.b[:n])
        shm = Shm()
        struct.pack_into("<f", shm.b, ed.OFF_BRAKE, 0.68)
        struct.pack_into("<i", shm.b, ed.OFF_GEAR, 0)
        struct.pack_into("<i", shm.b, ed.OFF_RPM, 7480)
        rpm, gear, brake = ed.read_launch(shm)
        self.assertEqual((rpm, gear, round(brake, 2)), (7480, 0, 0.68))
        struct.pack_into("<i", shm.b, ed.OFF_RPM, 589)
        self.assertIsNone(ed.read_launch(shm)[0])


# ------------------------------------------------------------------------------------- ZC-03 / LINK-4: which token
class SignInOrderTest(HomeTest):
    def test_steam_wins_over_config_and_sign_out_switches_the_config_token_off(self):
        write(ed.CONFIG, {"drag_token": f"  {CONF_TOKEN}\n"})
        c = ed.cfg()
        self.assertEqual((c["drag_token"], c["signed_via"], c["config_token_off"]), (CONF_TOKEN, "config", False))
        self.assertEqual(c["config_token_fp"], ed.token_fp(CONF_TOKEN))
        self.assertRegex(c["config_token_fp"], r"^[0-9a-f]{16}$")
        ed.save_signin(TOKEN, "Chilled DVS")
        c = ed.cfg()
        self.assertEqual((c["drag_token"], c["signed_via"]), (TOKEN, "steam"))
        clock = Clock()
        mode = make_mode(clock=clock, **{k: c[k] for k in ("drag_token", "signed_via", "config_token_fp", "config_token_off")})
        with contextlib.redirect_stdout(io.StringIO()) as out:
            mode.sign_out()
        self.assertEqual(ed.read_signin(), "")
        # 6.1 r3: the switch-off is in APP_HOME (%LOCALAPPDATA%), so it holds for this Windows user, not the whole PC
        self.assertEqual(mode.toast[:2], ("info", "Signed out. The drag_token in config.json is ignored for this "
                                                  "Windows user: the app restarts"))
        self.assertEqual(mode.restart_at, clock.t + 2.5)
        self.assertIn("ignored for this Windows user from now on (other Windows users on this PC still use it",
                      out.getvalue())
        self.assertNotIn("on this PC from now on", out.getvalue())
        self.assertEqual(read(ed.CONFIG_TOKEN_OFF)["off"], [ed.token_fp(CONF_TOKEN)])
        text = raw(ed.CONFIG_TOKEN_OFF)
        self.assertNotIn(CONF_TOKEN, text)
        self.assertNotIn(TOKEN, text)
        self.assertEqual(read(ed.CONFIG)["drag_token"], f"  {CONF_TOKEN}\n")        # config.json is never rewritten
        c = ed.cfg()                                                                 # the restarted app: signed out
        self.assertEqual((c["drag_token"], c["signed_via"], c["config_token_off"]), ("", "", True))
        write(ed.CONFIG, {"drag_token": OTHER})                                      # a new token there counts again
        self.assertEqual((ed.cfg()["drag_token"], ed.cfg()["signed_via"]), (OTHER, "config"))

    def test_signed_in_with_steam_only_sign_out_restarts_as_before(self):
        ed.save_signin(TOKEN, "Chilled DVS")
        c = ed.cfg()
        clock = Clock()
        mode = make_mode(clock=clock, **{k: c[k] for k in ("drag_token", "signed_via", "config_token_fp", "config_token_off")})
        mode.sign_out()
        self.assertEqual((mode.toast[:2], mode.restart_at), (("info", "Signed out: the app restarts"), clock.t + 1.0))
        self.assertFalse(os.path.exists(ed.CONFIG_TOKEN_OFF))

    def test_a_sign_out_that_cannot_be_saved_says_so_and_does_not_restart(self):
        write(ed.CONFIG, {"drag_token": CONF_TOKEN})
        c = ed.cfg()
        mode = make_mode(**{k: c[k] for k in ("drag_token", "signed_via", "config_token_fp", "config_token_off")})
        with mock.patch.object(ed, "switch_off_config_token", lambda fp: False):
            mode.sign_out()
        self.assertEqual(mode.toast[:2], ("err", "Could not sign out: delete \"drag_token\" from config.json next to the "
                                                 "app, then restart it"))
        self.assertIsNone(mode.restart_at)
        ed.save_signin(TOKEN)
        mode = make_mode(drag_token=TOKEN, signed_via="steam")
        with mock.patch.object(ed, "forget_signin", lambda path=None: False):        # the file stays (locked, read-only)
            mode.sign_out()
        self.assertEqual(mode.toast[:2], ("err", "Could not sign out: this PC's sign-in file could not be deleted"))
        self.assertIsNone(mode.restart_at)

    def test_the_switched_off_list_keeps_the_last_20_fingerprints(self):
        fps = [ed.token_fp(f"tok{i}") for i in range(25)]
        for fp in fps + fps[-1:]:
            self.assertTrue(ed.switch_off_config_token(fp))
        off = read(ed.CONFIG_TOKEN_OFF)["off"]
        self.assertEqual(off, fps[-20:])
        self.assertTrue(ed.config_token_is_off(fps[-1]) and not ed.config_token_is_off(fps[0]))
        self.assertFalse(ed.config_token_is_off(""))


# ------------------------------------------------------------------------------------- ZC-04: one copy at a time
CHILD = r"""
import ctypes, sys
from ctypes import wintypes as w
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateMutexW.restype, k.CreateMutexW.argtypes = w.HANDLE, [ctypes.c_void_p, w.BOOL, w.LPCWSTR]
h = k.CreateMutexW(None, True, sys.argv[1])
print("held" if h and ctypes.get_last_error() != 183 else "no", flush=True)
sys.stdin.readline()            # until the test closes this pipe; then it ends WITHOUT ReleaseMutex (abandoned)
"""


@unittest.skipUnless(sys.platform == "win32", "a Windows named mutex")
class OneCopyTest(unittest.TestCase):
    def setUp(self):
        self.saved_inst, self.saved_hooks = dict(ed._INSTANCE), list(ed._EXIT_HOOKS)
        ed._INSTANCE.clear()
        del ed._EXIT_HOOKS[:]
        self.addCleanup(self.restore)
        self.name = f"Local\\ChilledDVS-EVO-App-test-{os.getpid()}-{os.urandom(4).hex()}"

    def restore(self):
        ed.release_instance()
        ed._INSTANCE.clear()
        ed._INSTANCE.update(self.saved_inst)
        ed._EXIT_HOOKS[:] = self.saved_hooks

    def child(self):
        p = subprocess.Popen([sys.executable, "-c", CHILD, self.name], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(self.stop, p)
        self.assertEqual(p.stdout.readline().strip(), "held")
        return p

    def stop(self, p):                                    # only the process this test started, by its handle
        with contextlib.suppress(Exception):
            p.stdin.close()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(5)
        with contextlib.suppress(Exception):
            p.stdout.close()

    def test_a_second_copy_is_refused_and_a_restarted_copy_waits_for_the_old_one(self):
        p = self.child()
        self.assertFalse(ed.single_instance(self.name, 0.0))
        t0 = time.monotonic()
        self.assertFalse(ed.single_instance(self.name, 0.3))
        self.assertGreaterEqual(time.monotonic() - t0, 0.25)
        self.assertNotIn("h", ed._INSTANCE)
        threading.Timer(0.5, p.stdin.close).start()          # the old copy ends (os._exit: the mutex is abandoned)
        t0 = time.monotonic()
        self.assertTrue(ed.single_instance(self.name, 10.0))
        self.assertLess(time.monotonic() - t0, 8.0)
        self.assertIn("h", ed._INSTANCE)
        ed.release_instance()
        self.assertNotIn("h", ed._INSTANCE)

    def test_restart_saves_first_lets_the_mutex_go_and_marks_the_new_copy(self):
        self.assertTrue(ed.single_instance(self.name, 0.0))
        saved, calls = [], {}
        ed.on_exit(lambda: saved.append("roleplay state"))
        ed.on_exit(lambda: saved.append("outbox"))

        class Exit(Exception):
            pass

        def popen(cmd, cwd=None, env=None, creationflags=0):
            calls.update(cmd=cmd, env=env, held="h" in ed._INSTANCE, saved=list(saved))

        def exit_(code):
            raise Exit(code)
        with self.assertRaises(Exit) as e:
            ed.restart_app(popen=popen, hold=lambda s: self.fail("held a window"), exit_=exit_)
        self.assertEqual(e.exception.args, (0,))
        self.assertEqual(calls["saved"], ["outbox", "roleplay state"])     # saved before the new copy starts
        self.assertFalse(calls["held"])                                     # ... and the mutex is free for it
        self.assertEqual((calls["env"][ed.RESTART_ENV], calls["env"]["PYINSTALLER_RESET_ENVIRONMENT"]), ("1", "1"))
        self.assertEqual(ed._EXIT_HOOKS, [])

    def test_a_restart_that_cannot_start_the_new_copy_keeps_the_window_open(self):
        held = []

        class Exit(Exception):
            pass

        def popen(*a, **kw):
            raise FileNotFoundError(2, "gone")

        def exit_(code):
            raise Exit(code)
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(Exit):
            ed.restart_app(popen=popen, hold=held.append, exit_=exit_)
        self.assertEqual(held, [10.0])
        self.assertIn("could not restart by itself (FileNotFoundError): start the app again", out.getvalue())
        self.assertIn("This window closes in 10 s, or press Enter", out.getvalue())

    def test_start_live_refuses_a_second_copy(self):
        holds, runs = [], []
        with mock.patch.object(ed, "single_instance", lambda name, wait_s: False), \
                mock.patch.object(ed, "hold_window", holds.append), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ed.start_live(run=runs.append), 1)
        self.assertEqual((holds, runs), ([10.0], []))
        self.assertIn("ChilledDVS Drift is already running", out.getvalue())

    def test_start_live_waits_only_after_a_restart_and_keeps_the_outbox_in_app_home(self):
        for env, wait in (({ed.RESTART_ENV: "1"}, ed.APP_MUTEX_WAIT_S), ({}, 0.0)):
            got = {}

            def single(name, wait_s):
                got["args"] = (name, wait_s)
                return True
            with mock.patch.dict(os.environ, env), mock.patch.object(ed, "single_instance", single), \
                    mock.patch.object(ed, "watch_console_close", lambda: got.setdefault("watch", True)), \
                    mock.patch.object(ed, "watch_session_end", lambda: got.setdefault("session", True)), \
                    mock.patch.object(ed, "RP_OUTBOX_FILE", None), mock.patch.object(ed, "cfg", lambda: {"c": 1}):
                self.assertEqual(ed.start_live(run=lambda c: got.update(c=c, outbox=ed.RP_OUTBOX_FILE)), 0)
                self.assertNotIn(ed.RESTART_ENV, os.environ)
            self.assertEqual(got["args"], (ed.APP_MUTEX, wait))
            self.assertEqual(got["outbox"], os.path.join(ed.APP_HOME, "rp_outbox.json"))
            self.assertEqual((got["watch"], got["session"], got["c"]), (True, True, {"c": 1}))   # r3: the session window
        self.assertEqual(ed.APP_MUTEX, "Local\\ChilledDVS-EVO-App")

    def test_hold_window_ends_on_enter_or_after_its_time(self):
        clock, keys = Clock(0.0), iter(["x", "\r"])

        def sleep(s):
            clock.t += s
        ed.hold_window(10.0, kbhit=lambda: True, getch=lambda: next(keys), sleep=sleep, clock=clock)
        self.assertLess(clock.t, 1.0)
        clock.t = 0.0
        ed.hold_window(10.0, kbhit=lambda: False, getch=None, sleep=sleep, clock=clock)
        self.assertGreaterEqual(clock.t, 10.0)


# ------------------------------------------------------------------------------------- ZC-05: the name from AC EVO
def gpage(first=b"", last=b""):
    b = bytearray(ed.G_LAST_NAME + ed.G_NAME_LEN)
    b[ed.G_FIRST_NAME:ed.G_FIRST_NAME + len(first)] = first
    b[ed.G_LAST_NAME:ed.G_LAST_NAME + len(last)] = last
    return bytes(b)


def ansi(b):
    for enc in ("mbcs", "cp1252"):
        try:
            return b.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return None


class NameTest(unittest.TestCase):
    def test_utf8_names_are_read_as_utf8_without_a_note(self):
        said = []
        self.assertEqual(ed.name_from_graphics(gpage("Jürgen".encode(), "Müller-Łukasz".encode()), say=said.append),
                         "Jürgen Müller-Łukasz")
        self.assertEqual(said, [])
        self.assertEqual(ed.name_from_graphics(gpage(b"Chilled", b"DVS")), "Chilled DVS")

    def test_a_name_cut_inside_a_letter_keeps_the_whole_letters_and_says_so(self):
        first = ("a" + "Ö" * 15).encode() + "Ö".encode()[:1]               # 32 bytes, the last letter cut in half
        self.assertEqual(len(first), ed.G_NAME_LEN - 1)
        said = []
        name = ed.name_from_graphics(gpage(first, b"Smith"), say=said.append)
        self.assertEqual(name, "a" + "Ö" * 15 + " Smith")
        self.assertEqual(len(said), 1)
        self.assertIn("AC EVO cut it at 32 bytes", said[0])
        self.assertIn('read as "a', said[0])

    def test_windows_text_is_read_as_windows_text_not_dropped(self):
        said = []
        name = ed.name_from_graphics(gpage(b"Ren\xe9", b"Dupont"), say=said.append)
        self.assertEqual(name, ansi(b"Ren\xe9") + " Dupont")
        if ansi(b"\xe9") == "é":                                              # this PC (cp1252)
            self.assertEqual(name, "René Dupont")
        self.assertEqual(len(said), 1)
        self.assertIn("it is not UTF-8, so it was read as Windows text", said[0])
        self.assertIn("tell us on Discord", said[0])
        self.assertEqual(ed._cname(gpage(b"Ab\xc3", b""), ed.G_FIRST_NAME)[1] in ("mbcs", "cp1252"), True)  # short: no cut

    def test_wait_for_the_game_says_it_on_the_console_by_default(self):
        class GM:
            def read(self, n):
                return gpage(b"Ren\xe9", b"Dupont")[:n]
        said = []
        c = {"driver_name": ""}
        with mock.patch.object(ed, "_say", said.append):
            m, _ = ed.wait_for_game(c, opener=lambda: ("shm", "fake"), gfx=lambda: (GM(), "g"), sleep=lambda s: None, tries=3)
        self.assertEqual(m, "shm")
        self.assertEqual(c["driver_name"], ansi(b"Ren\xe9") + " Dupont")
        self.assertTrue(any(s.startswith("Note: your name in AC EVO is read as") for s in said), said)
        self.assertTrue(any(s.startswith("Driver: ") for s in said), said)


# ------------------------------------------------------------------------------------- ZC-06: settings in APP_HOME
class MenuSettingsHomeTest(HomeTest):
    def test_the_files_live_in_app_home(self):
        self.assertEqual(os.path.dirname(ORIG["MENU_SETTINGS"]), ORIG["APP_HOME"])
        self.assertEqual(os.path.dirname(ORIG["CONFIG_TOKEN_OFF"]), ORIG["APP_HOME"])
        self.assertEqual(os.path.dirname(ORIG["SIGNIN_FILE"]), ORIG["APP_HOME"])
        self.assertEqual(os.path.dirname(ORIG["OLD_MENU_SETTINGS"]), ed.HERE)

    def test_the_old_file_next_to_the_app_is_read_until_a_new_one_exists(self):
        write(ed.OLD_MENU_SETTINGS, {"menu_accent": "red", "roleplay_off": True})
        self.assertEqual(ed.read_menu_settings()["menu_accent"], "red")
        c = ed.cfg()
        self.assertEqual((c["menu_accent"], c["roleplay"]), ("red", False))
        self.assertTrue(ed.save_menu_setting("hud_pos", "bottom"))
        self.assertEqual(read(ed.MENU_SETTINGS), {"menu_accent": "red", "roleplay_off": True, "hud_pos": "bottom"})
        self.assertEqual(read(ed.OLD_MENU_SETTINGS), {"menu_accent": "red", "roleplay_off": True})   # untouched
        write(ed.OLD_MENU_SETTINGS, {"menu_accent": "amber"})
        self.assertEqual(ed.read_menu_settings()["menu_accent"], "red")                             # the new one wins

    def test_roleplay_on_off_saves_in_app_home_and_restarts(self):
        clock = Clock()
        mode = make_mode(clock=clock)
        mode.set_roleplay(False)
        self.assertEqual(read(ed.MENU_SETTINGS), {"roleplay_off": True})
        self.assertEqual((mode.toast[:2], mode.restart_at), (("info", "Roleplay off: the app restarts"), clock.t + 1.0))
        self.assertFalse(ed.cfg()["roleplay"])

    def test_a_setting_that_cannot_be_saved_says_so(self):
        clock = Clock()
        mode = make_mode(clock=clock)
        with mock.patch.object(ed, "save_json", mock.Mock(side_effect=PermissionError(13, "denied"))):
            mode.set_setting("hud_pos", "bottom")
            self.assertEqual(mode.c["hud_pos"], "bottom")                        # works until the app ends
            self.assertEqual(mode.toast[:2], ("err", "Could not save the setting: it is back to before at the next start"))
            mode.toast = None
            mode.set_roleplay(False)
        self.assertEqual(mode.toast[:2], ("err", "Could not save the setting: roleplay stays on"))
        self.assertIsNone(mode.restart_at)

    def test_a_folder_that_cannot_be_made_is_a_false_not_a_crash(self):
        blocker = os.path.join(_HOME["dir"].name, "a_file")
        with open(blocker, "w") as f:
            f.write("x")
        self.addCleanup(os.remove, blocker)
        self.assertFalse(ed.write_menu_settings({"a": 1}, os.path.join(blocker, "sub", "menu_settings.json")))
        self.assertFalse(ed.switch_off_config_token("0" * 16, os.path.join(blocker, "sub", "off.json")))


# ------------------------------------------------------------------------------------- ZC-07: the refused words
class RefusedWordsTest(HomeTest):
    def test_a_refused_sign_in_points_at_sign_in_with_steam(self):
        clock = Clock()
        net = ed.MenuNet(ME_URL, ACT_URL, TOKEN, clock=clock, opener=FakeWeb(http_error(401)), sleep=lambda s: None)
        net.poll()
        snap = net.snapshot()
        self.assertEqual((snap["status"], snap["error"]), ("bad_key", ed.MENU_SIGNIN_REFUSED))
        self.assertEqual(ed.MENU_SIGNIN_REFUSED, "the website refused this PC's sign-in: F7 > Settings > Sign in with Steam")
        net = ed.MenuNet(ME_URL, ACT_URL, TOKEN, clock=clock, opener=FakeWeb(http_error(401)), sleep=lambda s: None)
        cid = net.act("buy_car", {"car": "x"})
        net.send(*net.jobs.get_nowait())
        s = net.snapshot()["sent"][0]
        self.assertEqual((s["cid"], s["state"], s["result"]),
                         (cid, "failed", "your sign-in was refused: F7 > Settings > Sign in with Steam"))

    def test_no_player_text_asks_for_a_config_json_token_any_more(self):
        self.assertNotIn("config", ed.DRAG_RELAY_REFUSED)
        self.assertEqual(inspect.getsource(ed.DragNet._loop).count("DRAG_RELAY_REFUSED"), 2)
        for auth in ("no_token", "bad_token", "name_mismatch", "refused"):
            self.assertNotIn("config.json", ed.drag_auth_text(auth, "Chilled DVS", "x"))
            self.assertIn("F7 > Settings", ed.drag_auth_text(auth, "Chilled DVS", "x"))


# ------------------------------------------------------------------------------------- the F7 pages (hidden Tk)
class PagesTest(HomeTest):
    def setUp(self):
        super().setUp()
        self.stack = hidden()
        self.addCleanup(self.stack.close)
        self.root = tk_root()

    def mode(self, net, **cfg):
        mode = make_mode(net=net, ui=lambda m: ed.MenuUI(m, self.root, screen=(1920, 1080)), **cfg)
        self.addCleanup(mode.close)
        return mode

    def page(self, mode, target):
        mode.open_menu()
        mode.go(target)
        mode.ui.render()
        cv = mode.ui.cv
        texts = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
        mode.close()
        return texts

    def test_settings_offers_sign_in_with_steam_again_when_the_sign_in_is_refused(self):
        # ZC-08: 6.0 showed only Sign out + My page while the website refused the token
        texts = self.page(self.mode(StatusNet("bad_key"), drag_token=TOKEN, signed_via="steam"), "settings")
        up = [t.upper() for t in texts]
        self.assertIn("SIGN IN WITH STEAM", up)
        self.assertIn("SIGN OUT", up)
        self.assertIn("Sign-in refused", texts)
        self.assertIn("The website did not take this PC's sign-in: press Sign in with Steam again.", " ".join(texts))
        conf = self.page(self.mode(StatusNet("bad_key"), drag_token=CONF_TOKEN, signed_via="config"), "settings")
        self.assertIn("did not take the drag_token in config.json", " ".join(conf))
        ok = [t.upper() for t in self.page(self.mode(StatusNet("ok", me=ed._demo_private()), drag_token=TOKEN,
                                                     signed_via="steam"), "settings")]
        self.assertNotIn("SIGN IN WITH STEAM", ok)
        self.assertIn("SIGN OUT", ok)
        self.assertEqual(ok.count("MY PAGE ON CHILLEDDVS.COM"), up.count("MY PAGE ON CHILLEDDVS.COM") + 1)

    def test_signed_out_after_switching_the_config_token_off_says_so(self):
        texts = self.page(self.mode(StatusNet("signed_out", signed=False), config_token_off=True), "settings")
        self.assertIn("The drag_token in config.json is switched off for this Windows user.", " ".join(texts))   # r3
        self.assertIn("SIGN IN WITH STEAM", [t.upper() for t in texts])

    def test_the_sign_in_texts_ask_for_the_code_not_one_click(self):
        # 6.1 r3: since LINK-1 the page asks for the app's code; 6.0's "one click / one button" was no longer true
        refused = " ".join(self.page(self.mode(StatusNet("bad_key"), drag_token=TOKEN, signed_via="steam"), "history"))
        self.assertIn("type the code the app shows", refused)
        out = " ".join(self.page(self.mode(StatusNet("signed_out", signed=False)), "history"))
        self.assertIn("you type the code the app shows, done", out)
        self.assertIn("type the code the app shows", ed.drag_auth_text("no_token", "Chilled DVS", "x"))
        for t in (refused, out, ed.drag_auth_text("no_token", "Chilled DVS", "x")):
            self.assertNotIn("one click", t)
            self.assertNotIn("one button", t)
        src = inspect.getsource(ed)
        self.assertNotIn("(one click, nothing to copy)", src)

    def test_the_check_code_is_big_on_both_pages_while_a_sign_in_waits(self):
        # contract 2 (LINK-1): the page asks the player to TYPE the code, so the app shows it the whole time
        mode = self.mode(StatusNet("signed_out", signed=False))
        mode.link.code, mode.link.state = "abcd1234" + "0" * 24, "waiting"
        for target in ("settings", "history"):           # history needs a sign-in: it shows the sign-in page
            texts = self.page(mode, target)
            self.assertIn("ABCD-1234", texts, target)
            up = [t.upper() for t in texts]
            self.assertIn("TYPE THIS CODE ON THE PAGE", up, target)
            self.assertIn("OPEN THE PAGE AGAIN", up, target)
            self.assertIn("Do not type it anywhere", " ".join(texts), target)
            self.assertEqual("LOOK" in up, target == "settings")                     # really the page asked for
            self.assertEqual("YOUR CODE" in up, target == "settings")
        for target, tall in (("history", 45), ("settings", 30)):           # 64 and 44 design px fonts at 1080p
            mode.open_menu()
            mode.go(target)
            mode.ui.render()
            cv = mode.ui.cv
            code = [i for i in cv.find_all() if cv.type(i) == "text" and cv.itemcget(i, "text") == "ABCD-1234"]
            self.assertEqual(len(code), 1, target)
            x0, y0, x1, y1 = cv.bbox(code[0])
            self.assertGreaterEqual(y1 - y0, tall, target)
            mode.close()

    def test_no_sign_in_text_is_cut_in_any_state(self):
        states = (("ok", dict(drag_token=TOKEN, signed_via="steam"), True, None),
                  ("ok", dict(drag_token=CONF_TOKEN, signed_via="config"), True, None),
                  ("bad_key", dict(drag_token=TOKEN, signed_via="steam"), False, "YOUR SIGN-IN WAS REFUSED"),
                  ("bad_key", dict(drag_token=CONF_TOKEN, signed_via="config"), False, "YOUR SIGN-IN WAS REFUSED"),
                  ("off", dict(drag_token=TOKEN, signed_via="steam"), False, "SIGNED IN, BUT NO ANSWER"),
                  ("unknown", dict(drag_token=TOKEN, signed_via="steam"), False, "NO CAREER YET"),
                  ("starting", dict(drag_token=TOKEN, signed_via="steam"), False, "SIGNED IN, BUT NO ANSWER"),
                  ("signed_out", dict(config_token_off=True), False, "THIS PAGE IS YOURS ONLY"),
                  ("signed_out", dict(), False, "THIS PAGE IS YOURS ONLY"),
                  ("waiting", dict(), False, "TYPE THIS CODE ON THE PAGE"))
        for st, cfg, private, kick in states:
            net = StatusNet("signed_out" if st == "waiting" else st, signed=st not in ("signed_out", "waiting"),
                            me=ed._demo_private() if private else None)
            mode = self.mode(net, **cfg)
            if st == "waiting":
                mode.link.code, mode.link.state = "abcd1234" + "0" * 24, "waiting"
            for target in ("settings",) + (("history",) if kick else ()):     # history signed out = the sign-in page
                texts = self.page(mode, target)
                if target == "history":
                    self.assertIn(kick, [t.upper() for t in texts], st)
                cut = [t for t in texts if t.endswith("…") and t.upper() != "SIGNING IN…"]
                self.assertEqual(cut, [], (st, cfg, target))

    def test_the_garage_note_says_what_6_2_brings(self):
        texts = self.page(self.mode(StatusNet("ok", me=ed._demo_private()), drag_token=TOKEN, signed_via="steam"),
                          "garage:cars")
        self.assertTrue(any(t.startswith("Your garage is your collection for now. From 6.2 the server links the car you "
                                         "drive") for t in texts), texts)
        self.assertFalse(any("does not tell our server" in t or "changes nothing" in t for t in texts))
        d = ed.menu_data(ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", []), ed._demo_private(), time.time(),
                         token=True)
        note = ed.confirm_for("buy_car", {"car": d["cars"][0]["id"]}, d)["note"]
        self.assertIn("Your garage is your collection for now: from 6.2 the server links the car you drive.", note)

    def test_all_110_badges_of_6_1_come_through_25_a_page(self):
        # 6.1 r3: 6.0 cut the catalogue at 40 badges; 6.1 has 110 (the site sends up to 400: _EVO_ACH_MAX)
        me = ed._demo_private()
        me["private"]["shop"]["achievements"] = [{"id": f"b{i:03d}", "group": "Drive", "name": f"Badge {i}",
                                                  "desc": "made up", "target": 1} for i in range(110)]
        me["private"]["achievements"] = [{"id": "b107", "earned": "2026-12-20T10:00:00", "progress": 1}]
        d = ed.menu_data(ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", []), me, time.time(), token=True)
        self.assertEqual((len(d["badges"]), ed.MENU_BADGES_MAX), (110, 400))
        self.assertEqual([b["id"] for b in d["badges"] if b["earned"]], ["b107"])
        self.assertEqual(ed.page_slice(d["badges"], 25, 4)[1:], (4, 5))
        mode = self.mode(StatusNet("ok", me=me), drag_token=TOKEN, signed_via="steam")
        mode.nav.page["badges"] = 4                                          # the last page: 10 badges, b107 earned
        texts = self.page(mode, "badges")
        self.assertIn("Badge 109", texts)
        self.assertIn("1 of 110 earned", texts)
        self.assertIn("Page 5 / 5", texts)
        out = [t.upper() for t in self.page(self.mode(StatusNet("signed_out", signed=False)), "badges")]
        self.assertIn("SIGN IN TO SEE ALL YOUR BADGES", out)                # 6.0 said "all 25 badges"

    def test_pay_history_shows_a_roleplay_retry_as_waiting_with_its_reason(self):
        row = {"cid": "1" * 16, "label": "Delivery D-17", "action": "rp_job_done", "at": time.time() - 30,
               "state": "retry", "result": "no answer from chilleddvs.com: trying again", "id": None}
        texts = self.page(self.mode(StatusNet("ok", me=ed._demo_private(), sent=[row]), drag_token=TOKEN,
                                    signed_via="steam"), "history")
        self.assertIn("waiting", texts)
        self.assertNotIn("retry", texts)
        self.assertIn("no answer from chilleddvs.com: trying again", texts)          # whole, not cut


class StillWaitingTest(unittest.TestCase):
    def test_a_long_retry_toasts_that_the_app_keeps_sending_it(self):
        clock = Clock()
        row = {"cid": "2" * 16, "label": "Refuel", "action": "rp_refuel", "at": clock.t - ed.MENU_WAIT_LONG_S - 1,
               "state": "retry", "result": "x", "id": None}
        mode = make_mode(net=StatusNet("ok", sent=[row]), clock=clock)
        mode._still_waiting(clock.t)
        self.assertEqual(mode.toast[:2], ("warn", "Refuel: chilleddvs.com did not take it yet: the app keeps sending it"))

    def test_while_the_sign_in_is_refused_it_says_the_action_is_held(self):
        # 6.1 r3 (A4): after a 401 nothing more is sent, so "the app keeps sending it" would not be true
        clock = Clock()
        row = {"cid": "3" * 16, "label": "Refuel", "action": "rp_refuel", "at": clock.t - ed.MENU_WAIT_LONG_S - 1,
               "state": "retry", "result": ed.RP_HELD_SIGNIN, "id": None}
        mode = make_mode(net=StatusNet("bad_key", sent=[row]), clock=clock)
        mode._still_waiting(clock.t)
        self.assertEqual(mode.toast[:2], ("warn", "Refuel: held until you sign in again (F7 > Settings)"))


# ------------------------------------------------------------------------------------- ZC-10: save before the end
# 6.1 r3: the hidden session window for real, in a child Python (argv[1]: the stage folder). It sends the window what
# Windows sends at a logoff (from another thread, as Windows would) and prints one JSON line.
SESSION_CHILD = r"""
import ctypes, json, sys, threading
from ctypes import wintypes as w
sys.path.insert(0, sys.argv[1])
import evo_drift as ed
u = ctypes.WinDLL("user32", use_last_error=True)
u.SendMessageW.restype, u.SendMessageW.argtypes = ctypes.c_ssize_t, [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u.IsWindowVisible.restype, u.IsWindowVisible.argtypes = w.BOOL, [w.HWND]
hwnd = ed.watch_session_end()
out = {"hwnd": bool(hwnd), "once": ed.watch_session_end() == hwnd, "visible": bool(u.IsWindowVisible(hwnd))}
out["query"] = u.SendMessageW(hwnd, ed.WM_QUERYENDSESSION, 0, 0)
out["called_off"] = u.SendMessageW(hwnd, ed.WM_ENDSESSION, 0, 0)
out["closing_after_called_off"] = ed._CLOSING.is_set()
saved = []
def game_loop():                    # sees _CLOSING at its next turn, saves, says so
    if ed._CLOSING.wait(10):
        saved.append(1)
        ed._CLOSED.set()
threading.Thread(target=game_loop, daemon=True).start()
out["end"] = u.SendMessageW(hwnd, ed.WM_ENDSESSION, 1, 0)
out["saved_before_the_answer"] = saved == [1]
print(json.dumps(out), flush=True)
"""


class SaveBeforeEndTest(unittest.TestCase):
    def setUp(self):
        self.saved_hooks = list(ed._EXIT_HOOKS)
        del ed._EXIT_HOOKS[:]
        ed._CLOSING.clear()
        ed._CLOSED.clear()
        self.addCleanup(self.restore)

    def restore(self):
        ed._EXIT_HOOKS[:] = self.saved_hooks
        ed._CLOSING.clear()
        ed._CLOSED.clear()

    def test_a_session_end_while_waiting_for_the_game_ends_the_app_at_once(self):
        """6.1 r3 follow-up (review nit): the close flag set while the app waits for EVO (no game, or no name yet) ends
        the wait and tells the handler (_CLOSED), instead of quitting later at the first game-loop turn."""
        naps = []
        ed._CLOSING.set()
        with self.assertRaises(SystemExit):
            ed.wait_for_game({}, opener=lambda: (None, None), sleep=naps.append, said=lambda s: None, tries=5)
        self.assertTrue(ed._CLOSED.is_set())
        self.assertEqual(naps, [])
        ed._CLOSED.clear()
        with self.assertRaises(SystemExit):     # game found, still waiting for the driver name
            ed.wait_for_game({}, opener=lambda: (object(), "shm"), gfx=lambda: (None, None), sleep=naps.append,
                             said=lambda s: None, tries=5)
        self.assertTrue(ed._CLOSED.is_set())
        ed._CLOSING.clear()
        ed._CLOSED.clear()
        m, name = ed.wait_for_game({"driver_name": "X"}, opener=lambda: ("m", "shm"), sleep=naps.append,
                                   said=lambda s: None, tries=5)
        self.assertEqual((m, name), ("m", "shm"))                # no flag: as before
        self.assertFalse(ed._CLOSED.is_set())

    def test_hooks_run_last_first_and_one_failure_does_not_stop_the_rest(self):
        order = []
        ed.on_exit(lambda: order.append("registered first"))
        ed.on_exit(lambda: 1 / 0)
        ed.on_exit(lambda: order.append("registered last"))
        ed.on_exit(None)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ed.run_exit_hooks()
        self.assertEqual(order, ["registered last", "registered first"])
        self.assertIn("could not save before closing: ZeroDivisionError", out.getvalue())
        self.assertEqual(ed._EXIT_HOOKS, [])

    def test_closing_the_window_waits_for_the_save(self):
        got = {}
        th = threading.Thread(target=lambda: got.setdefault("r", ed._console_event(2, wait_s=5.0)), daemon=True)
        th.start()
        self.assertTrue(ed._CLOSING.wait(2.0))
        time.sleep(0.05)
        self.assertTrue(th.is_alive())                       # Windows would end the process now: it waits for the save
        with self.assertRaises(SystemExit):                  # the game loop sees it at its next turn
            ed._live_loop(*[None] * 12)
        ed._CLOSED.set()
        th.join(2.0)
        self.assertFalse(th.is_alive())
        self.assertIs(got["r"], False)

    def test_ctrl_c_stays_pythons(self):
        self.assertIs(ed._console_event(0, wait_s=0.01), False)
        self.assertIs(ed._console_event(1, wait_s=0.01), False)
        self.assertFalse(ed._CLOSING.is_set())

    def test_the_end_of_the_session_waits_for_the_save_and_a_called_off_one_changes_nothing(self):
        # 6.1 r3 (A3): with user32 / gdi32 loaded Windows sends no CTRL_LOGOFF / CTRL_SHUTDOWN to the console handler;
        # logging off and shutting down come to a top-level window as WM_QUERYENDSESSION / WM_ENDSESSION
        self.assertEqual(ed._session_message(ed.WM_QUERYENDSESSION, 0), 1)          # yes, it may end: never blocked
        self.assertEqual(ed._session_message(ed.WM_ENDSESSION, 0, wait_s=0.01), 0)  # called off: nothing happens
        self.assertFalse(ed._CLOSING.is_set())
        self.assertIsNone(ed._session_message(0x0010, 0))                            # WM_CLOSE: DefWindowProcW's
        got = {}
        th = threading.Thread(target=lambda: got.setdefault("r", ed._session_message(ed.WM_ENDSESSION, 1, wait_s=5.0)),
                              daemon=True)
        th.start()
        self.assertTrue(ed._CLOSING.wait(2.0))
        time.sleep(0.05)
        self.assertTrue(th.is_alive())                       # the session ends when this returns: it waits for the save
        ed._CLOSED.set()
        th.join(2.0)
        self.assertEqual(got["r"], 0)

    @unittest.skipUnless(sys.platform == "win32", "a Windows window")
    def test_the_hidden_session_window_gets_the_messages(self):
        # in a child Python (the window lives as long as its process): the real class, window and message loop
        p = subprocess.Popen([sys.executable, "-c", SESSION_CHILD, HERE], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            out, err = p.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            p.kill()                                         # only the process this test started, by its handle
            out, err = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 0, err[-2000:])
        got = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(got, {"hwnd": True, "once": True, "visible": False, "query": 1, "called_off": 0,
                               "closing_after_called_off": False, "end": 0, "saved_before_the_answer": True})

    def run_live(self, loop, menu_on=True):
        calls = []

        class Net:
            signed, why_off = True, ""

            def __init__(self, what):
                self.what = what

            def flush(self):
                calls.append(self.what)

        class Menu:
            key, net = "F7", Net("outbox saved")

        class RP:
            act_net = Menu.net if menu_on else Net("roleplay outbox saved")   # menu off: roleplay's own MenuNet

            def close(self):
                calls.append("roleplay saved")
        c = ed.career_defaults(menu_cfg(overlay=False, per_lap=False, invert_angle=False))
        with mock.patch.object(ed, "open_shm", lambda: ("shm", "fake")), \
                mock.patch.object(ed, "open_graphics", lambda: (None, None)), \
                mock.patch.object(ed, "make_drag", lambda c, ov: (None, None)), \
                mock.patch.object(ed, "make_career", lambda *a: (None, None)), \
                mock.patch.object(ed, "make_menu", lambda *a: (Menu() if menu_on else None, None)), \
                mock.patch.object(ed, "make_rp", lambda *a: RP()), \
                mock.patch.object(ed, "wire_hud", lambda *a: None), \
                mock.patch.object(ed, "_live_loop", loop), contextlib.redirect_stdout(io.StringIO()):
            try:
                ed.run_live(c)
            except BaseException as e:
                calls.append(type(e).__name__)
        return calls

    def test_run_live_saves_whatever_ends_it(self):
        for exc in (SystemExit(0), RuntimeError("boom"), KeyboardInterrupt()):    # the window closing, a bug, Ctrl-C
            def loop(*a, exc=exc):
                raise exc
            ed._CLOSED.clear()
            self.assertEqual(self.run_live(loop), ["roleplay saved", "outbox saved", type(exc).__name__])
            self.assertTrue(ed._CLOSED.is_set())
        self.assertEqual(self.run_live(loop, menu_on=False), ["roleplay saved", "roleplay outbox saved", "KeyboardInterrupt"])


# ------------------------------------------------------------------------------------- contract 2: the last polls
class LinkPollTest(HomeTest):
    def link(self, *script):
        web, clock, opened = FakeWeb(*script), Clock(), []
        lk = ed.AppLink({"relay_url": RELAY}, opener=web, clock=clock, browser=opened.append, sleep=lambda s: None,
                        path=ed.SIGNIN_FILE)
        lk.start(thread=False)
        return lk, web, clock, opened

    def test_the_check_code_is_the_first_8_of_the_link_code(self):
        lk, web, clock, opened = self.link()
        self.assertRegex(lk.code, r"^[0-9a-f]{32}$")
        self.assertEqual(lk.check, (lk.code[:4] + "-" + lk.code[4:8]).upper())
        self.assertEqual(opened, ["https://chilleddvs.com/evo/link#" + lk.code])
        lk.code = "abcd1234" + "e" * 24
        self.assertEqual(lk.check, "ABCD-1234")

    def test_after_the_10_minutes_it_asks_once_more_and_a_late_link_still_counts(self):
        lk, web, clock, _ = self.link({"ok": True, "state": "waiting"},
                                      {"ok": True, "state": "done", "token": TOKEN, "name": "Chilled DVS"})
        self.assertEqual(lk.step(), ed.APP_LINK_EVERY_S)
        clock.t += ed.APP_LINK_TTL_S + 1
        self.assertEqual(lk.step(), 0)
        self.assertEqual((lk.state, ed.read_signin()), ("done", TOKEN))
        self.assertEqual([c["body"] for c in web.calls], [{"code": lk.code}] * 2)

    def test_a_lost_answer_keeps_it_asking_for_a_minute_even_past_the_10_minutes(self):
        lk, web, clock, _ = self.link(TimeoutError("lost"), {"ok": True, "state": "waiting"},
                                      {"ok": True, "state": "waiting"},
                                      {"ok": True, "state": "done", "token": TOKEN, "name": ""})
        clock.t += ed.APP_LINK_TTL_S - 10
        self.assertEqual(lk.step(), ed.APP_LINK_EVERY_S * 2)                 # lost: maybe the token was in it
        clock.t += 20                                                         # 10 s past the 10 minutes
        lk.step()
        clock.t += 39                                                         # 49 s past: still in the minute
        lk.step()
        self.assertEqual((lk.state, len(web.calls)), ("waiting", 3))
        clock.t += 2                                                          # 61 s after the lost answer: the last ask
        lk.step()
        self.assertEqual((lk.state, len(web.calls)), ("done", 4))

    def test_the_minute_never_runs_on_for_ever(self):
        lk, web, clock, _ = self.link(*[OSError("down") for _ in range(200)])
        n = 0
        while lk.state == "waiting" and n < 200:
            clock.t += 8
            lk.step()
            n += 1
        self.assertEqual(lk.state, "failed")
        self.assertIn("ran out", lk.error)
        self.assertLessEqual(clock.t - lk.started, ed.APP_LINK_TTL_S + ed.APP_LINK_GRACE_S + 30 + 16)


# ------------------------------------------------------------------------------------- contract 1 (F3): the outbox
class OutboxTest(HomeTest):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(_HOME["home"], "rp_outbox.json")
        self.clock = Clock()

    def net(self, *script, token=TOKEN, path=None):
        web = FakeWeb(*script)
        return ed.MenuNet(ME_URL, ACT_URL, token, clock=self.clock, opener=web, sleep=lambda s: None,
                          outbox=self.path if path is None else path), web

    def row(self, net, cid):
        return next(s for s in net.snapshot()["sent"] if s["cid"] == cid)

    def test_a_transport_failure_never_fails_a_roleplay_action(self):
        net, web = self.net(OSError("no network"), http_error(503), http_error(429, {"ok": False, "error": "slow"}),
                            http_error(400, {"ok": False, "error": "wait for your last roleplay actions to finish"}),
                            {"ok": True, "item": {"id": 7, "status": "queued"}})
        cid = net.act("rp_job_done", {"job": "D-17", "km": 12.4}, "Delivery D-17")
        net.send(*net.jobs.get_nowait())
        r = self.row(net, cid)
        self.assertEqual((r["state"], r["result"]), ("retry", "no answer from chilleddvs.com: trying again"))
        self.assertEqual(net.pop_events(), [("wait", "Delivery D-17: no answer from chilleddvs.com, the app sends it "
                                                     "again by itself")])
        self.assertEqual(net.outbox[cid]["next_at"], self.clock.t + 5)
        disk = read(self.path)["items"]
        self.assertEqual([(i["cid"], i["action"], i["params"], i["fp"], i["tries"]) for i in disk],
                         [(cid, "rp_job_done", {"job": "D-17", "km": 12.4}, ed.token_fp(TOKEN), 1)])
        self.assertNotIn(TOKEN, raw(self.path))
        self.assertFalse(net._resend_due())                                   # not before 5 s
        self.clock.t += 5
        self.assertTrue(net._resend_due())                                    # 503
        self.assertEqual((self.row(net, cid)["state"], net.outbox[cid]["next_at"] - self.clock.t), ("retry", 10))
        self.clock.t += 12
        self.assertTrue(net._resend_due())                                    # 429: nothing for a minute
        self.assertEqual(net.hold_until, self.clock.t + ed.RP_HOLD_429_S)
        self.clock.t += 30
        self.assertFalse(net._resend_due())
        self.clock.t += 31
        self.assertTrue(net._resend_due())                                    # the career queue is busy (400)
        self.assertEqual(self.row(net, cid)["result"], "the career is busy: trying again")
        self.clock.t += 40
        self.assertTrue(net._resend_due())                                    # taken: waits on the career server
        r = self.row(net, cid)
        self.assertEqual((r["state"], r["id"]), ("queued", 7))
        self.assertIn(cid, net.outbox)                                         # still not final: kept
        self.assertIsNone(net.outbox[cid]["next_at"])
        self.assertEqual([c["body"]["cid"] for c in web.calls], [cid] * 5)      # the same id every time
        self.assertTrue(all(c["headers"].get("x-evo-token") == TOKEN for c in web.calls))
        self.assertTrue(all(TOKEN.encode() not in c["raw"] for c in web.calls))
        web.script.append({"ok": True, "known": True, "v": "a", "actions": True,
                           "pending": [{"id": 7, "status": "done", "result": "paid EUR 120"}]})
        net.poll()
        r = self.row(net, cid)
        self.assertEqual((r["state"], r["result"]), ("done", "paid EUR 120"))
        self.assertEqual((dict(net.outbox), read(self.path)["items"]), ({}, []))

    def test_the_backoff_doubles_up_to_five_minutes(self):
        net, _ = self.net(path="")
        cid = net.act("rp_refuel", {"litres": 40})
        waits = []
        for _ in range(9):
            net._retry(cid, "x")
            waits.append(net.outbox[cid]["next_at"] - self.clock.t)
        self.assertEqual(waits, [5, 10, 20, 40, 80, 160, 300, 300, 300])
        self.assertEqual(len([e for e in net.pop_events() if e[0] == "wait"]), 1)   # said once, not every time

    def test_a_definite_no_is_final_with_the_websites_words(self):
        net, _ = self.net(http_error(400, {"ok": False, "error": "daily roleplay limit reached"}), http_error(413),
                          http_error(403, {"ok": False, "error": "roleplay is off on the website"}))
        got = []
        for action in ("rp_job_done", "rp_cells", "rp_fine"):
            cid = net.act(action, {})
            net.send(*net.jobs.get_nowait())
            r = self.row(net, cid)
            got.append((r["state"], r["result"]))
        self.assertEqual(got, [("failed", "daily roleplay limit reached"), ("failed", "refused by chilleddvs.com (413)"),
                               ("failed", "roleplay is off on the website")])
        self.assertEqual((dict(net.outbox), read(self.path)["items"]), ({}, []))

    def test_a_refused_sign_in_holds_a_roleplay_action_instead_of_failing_it(self):
        # 6.1 r3 follow-up (review): a 401 on the action's own POST holds it for the next sign-in of this driver
        net, web = self.net(http_error(401))
        cid = net.act("rp_refuel", {"litres": 20.0}, "Refuel 20.0 L")
        net.send(*net.jobs.get_nowait())
        r = self.row(net, cid)
        self.assertEqual((r["state"], r["result"]), ("retry", ed.RP_HELD_SIGNIN))
        self.assertEqual((net.status, net.error), ("bad_key", ed.MENU_SIGNIN_REFUSED))
        self.assertEqual(net.pop_events(), [("wait", "Refuel 20.0 L: your sign-in was refused, held until you sign in "
                                                     "again (F7 > Settings)")])
        self.assertEqual([i["cid"] for i in read(self.path)["items"]], [cid])
        self.clock.t += 3600
        self.assertFalse(net._resend_due())                                   # nothing goes while refused
        self.assertEqual(len(web.calls), 1)
        net2, web2 = self.net({"ok": True, "item": {"id": 9, "status": "done", "result": "refuelled"}},
                              token=TOKEN[:32] + "9" * 32)                   # Sign in with Steam again: same driver
        self.assertIn(cid, net2.outbox)
        self.clock.t += ed.RP_RESTART_DELAY_S + 1
        self.assertTrue(net2._resend_due())
        self.assertEqual(web2.calls[0]["body"]["cid"], cid)
        self.assertEqual(self.row(net2, cid)["state"], "done")
        self.assertEqual(read(self.path)["items"], [])

    def test_other_actions_are_never_re_sent(self):
        slept = []
        net = ed.MenuNet(ME_URL, ACT_URL, TOKEN, clock=self.clock, opener=FakeWeb(OSError("x"), OSError("x"), http_error(503)),
                         sleep=slept.append, outbox=self.path)
        a = net.act("buy_car", {"car": "bmw_m2"})
        net.send(*net.jobs.get_nowait())
        b = net.act("bet_offer", {"to": "Kai.R", "stake": 1000})
        net.send(*net.jobs.get_nowait())
        self.assertEqual((self.row(net, a)["state"], self.row(net, a)["result"]),
                         ("failed", "chilleddvs.com unreachable: check Pay history before you try again"))
        self.assertEqual((self.row(net, b)["state"], self.row(net, b)["result"]),
                         ("failed", "the website is busy: try again in a minute"))
        self.assertEqual((slept, dict(net.outbox)), ([3], {}))
        self.assertFalse(os.path.exists(self.path))
        self.assertFalse(net._resend_due())

    def test_after_a_restart_the_outbox_goes_again_with_the_same_id(self):
        net1, _ = self.net(OSError("down"))
        cid = net1.act("rp_fine", {"cam": "K-3"}, "Speed camera K-3")
        net1.send(*net1.jobs.get_nowait())
        net1.flush()
        self.clock.t += 3600                                                  # the app ran out of battery; a new start
        net2, web = self.net({"ok": True, "item": {"id": 9, "status": "done", "result": "fine paid"}})
        r = self.row(net2, cid)
        self.assertEqual((r["state"], r["result"], r["label"]),
                         ("retry", "app closed before an answer: trying again", "Speed camera K-3"))
        self.assertFalse(net2._resend_due())
        self.clock.t += ed.RP_RESTART_DELAY_S
        self.assertTrue(net2._resend_due())
        self.assertEqual(web.calls[0]["body"], {"action": "rp_fine", "params": {"cam": "K-3"}, "cid": cid})
        self.assertEqual(self.row(net2, cid)["state"], "done")
        self.assertEqual((dict(net2.outbox), read(self.path)["items"]), ({}, []))

    def test_an_action_the_website_took_is_not_sent_again_after_a_restart(self):
        # 2026-12-20 (6.1 review): the box queue keeps only the last RP_KEEP roleplay items of all drivers; after a
        # restart it may no longer hold the cid and would take it as a new item (a second refuel or fine)
        net1, _ = self.net(OSError("down"), {"ok": True, "item": {"id": 7, "status": "queued"}})
        lost = net1.act("rp_fine", {"cam_id": "K-3"}, "Speed camera K-3")
        net1.send(*net1.jobs.get_nowait())
        taken = net1.act("rp_fuel", {"litres": 40.0}, "Refuel 40 L")
        net1.send(*net1.jobs.get_nowait())
        self.assertEqual((self.row(net1, lost)["state"], self.row(net1, taken)["state"]), ("retry", "queued"))
        self.assertEqual(list(net1.outbox), [lost, taken])                  # both wait for their answer while it runs
        net1.flush()
        self.assertEqual([i["cid"] for i in read(self.path)["items"]], [lost])   # on disk: only the one not taken
        self.clock.t += 20 * 3600                                             # the next evening
        net2, web2 = self.net({"ok": True, "item": {"id": 602, "status": "done", "result": "fine paid"}})
        self.assertEqual(list(net2.outbox), [lost])
        self.assertNotIn(taken, [s["cid"] for s in net2.snapshot()["sent"]])
        self.clock.t += ed.RP_RESTART_DELAY_S
        self.assertTrue(net2._resend_due())
        self.clock.t += ed.RP_RESEND_GAP_S
        self.assertFalse(net2._resend_due())
        self.assertEqual([c["body"]["cid"] for c in web2.calls], [lost])
        self.assertEqual((dict(net2.outbox), read(self.path)["items"]), ({}, []))

    def test_only_the_sign_in_that_made_it_sends_it(self):
        net1, _ = self.net(OSError("down"))
        mine = net1.act("rp_cells", {"cells": [1, 2]})
        net1.send(*net1.jobs.get_nowait())
        net2, web2 = self.net(OSError("down"), token=OTHER)                   # another Windows user? no: another sign-in
        self.assertEqual((net2.snapshot()["sent"], dict(net2.outbox)), ([], {}))
        theirs = net2.act("rp_cells", {"cells": [3]})
        net2.send(*net2.jobs.get_nowait())
        fps = sorted(i["fp"] for i in read(self.path)["items"])
        self.assertEqual(fps, sorted([ed.token_fp(TOKEN), ed.token_fp(OTHER)]))   # both kept in the file
        net3, _ = self.net()
        self.assertEqual(list(net3.outbox), [mine])
        self.assertNotIn(theirs, net3.outbox)

    def test_old_and_junk_entries_are_dropped(self):
        fp, now = ed.token_fp(TOKEN), self.clock.t
        good = "abcdef0123456789"
        write(self.path, {"items": [
            {"cid": "1" * 16, "action": "rp_a", "params": {}, "label": "old", "at": now - 3 * 86400, "tries": 1, "fp": fp},
            {"cid": "xyz", "action": "rp_b", "params": {}, "at": now, "fp": fp},
            {"cid": "2" * 16, "action": "buy_car", "params": {}, "at": now, "fp": fp},
            "junk", None,
            {"cid": good, "action": "rp_c", "params": "not a dict", "label": "x" * 200, "at": now - 60, "tries": 999,
             "fp": fp}]})
        net, _ = self.net()
        self.assertEqual(list(net.outbox), [good])
        self.assertEqual((net.outbox[good]["params"], net.outbox[good]["tries"]), ({}, 50))
        self.assertLessEqual(len(self.row(net, good)["label"]), 60)
        write(self.path, ["not", "a", "dict"])
        self.assertEqual(dict(self.net()[0].outbox), {})

    def test_ten_waiting_roleplay_actions_never_push_out_a_new_purchase(self):
        # 6.1 r3 (A1): round 2 counted the waiting roleplay rows against MENU_KEEP_SENT, so with 10 of them waiting a
        # new purchase was deleted in its own act(): no Pay-history row and no toast
        n = ed.MENU_KEEP_SENT
        net, _ = self.net(*[OSError("down")] * n, {"ok": True, "item": {"id": 5, "status": "done", "result": "M2 is yours"}},
                          path="")
        rps = []
        for i in range(n):
            rps.append(net.act("rp_cells", {"n": i}))
            net.send(*net.jobs.get_nowait())
        self.assertEqual([self.row(net, c)["state"] for c in rps], ["retry"] * n)
        net.pop_events()
        mode = make_mode(net=net, clock=self.clock)
        buy = net.act("buy_car", {"car": "bmw_m2"}, "Buy BMW M2")
        self.assertEqual(self.row(net, buy)["state"], "sending")              # listed at once
        net.send(*net.jobs.get_nowait())
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(self.clock.t, 0.0)
        self.assertEqual((self.row(net, buy)["state"], self.row(net, buy)["result"]), ("done", "M2 is yours"))
        self.assertEqual(mode.toast[:2], ("ok", "Buy BMW M2: M2 is yours"))
        more = [net.act("set_title", {"title": f"t{i}"}) for i in range(n)]
        cids = [s["cid"] for s in net.snapshot()["sent"]]
        self.assertNotIn(buy, cids)                                           # the oldest other row goes first ...
        self.assertEqual(set(cids), set(rps) | set(more))                      # ... the newest 10 stay, and all waiting

    def test_a_refused_sign_in_sends_nothing_more_from_the_outbox(self):
        # 6.1 r3 (A4): after a 401 every re-send would carry the refused token: the outbox holds, the entries stay (on
        # disk too) and run out as before; the next start sends them only under the sign-in that made them
        net, web = self.net(OSError("down"), OSError("down"), http_error(401), OSError("down"))
        a = net.act("rp_fine", {"cam_id": "K-3"}, "Speed camera K-3")
        net.send(*net.jobs.get_nowait())
        b = net.act("rp_fuel", {"litres": 40.0}, "Refuel 40 L")
        net.send(*net.jobs.get_nowait())
        net.poll()                                                            # the website refuses this sign-in
        self.assertEqual((net.status, net.error), ("bad_key", ed.MENU_SIGNIN_REFUSED))
        for cid in (a, b):                                                    # roleplay keeps waiting on "retry"
            r = self.row(net, cid)
            self.assertEqual((r["state"], r["result"]), ("retry", ed.RP_HELD_SIGNIN))
        net.pop_events()
        c = net.act("rp_cells", {"cells": ["1:2"]}, "Map squares")           # a new one is still tried once ...
        net.send(*net.jobs.get_nowait())
        self.assertEqual((self.row(net, c)["state"], self.row(net, c)["result"]), ("retry", ed.RP_HELD_SIGNIN))
        self.assertEqual(net.pop_events(), [("wait", "Map squares: no answer from chilleddvs.com, held until you sign "
                                                     "in again (F7 > Settings)")])
        for _ in range(3):                                                    # ... and then held like the others
            self.clock.t += ed.RP_RETRY_S[-1] + ed.RP_RESEND_GAP_S
            self.assertFalse(net._resend_due())
        self.assertFalse(net.due())
        self.assertEqual(len(web.calls), 4)                                    # no re-send after the 401
        self.assertEqual(list(net.outbox), [a, b, c])
        self.assertEqual([i["cid"] for i in read(self.path)["items"]], [a, b, c])
        again, _ = self.net(token=OTHER)                                      # signed in again: another token
        self.assertEqual(dict(again.outbox), {})
        self.assertFalse(again._resend_due())
        self.assertEqual(list(self.net()[0].outbox), [a, b, c])               # (the same token at a start: sent then)
        self.clock.t += ed.RP_OUTBOX_KEEP_S + 1                               # two days on: given up
        self.assertEqual(dict(self.net()[0].outbox), {})

    def test_a_refusal_after_a_transport_failure_says_held_once(self):
        # 6.1 r3 follow-up (re-check): the player last read "the app sends it again by itself"; a 401 on the re-send,
        # or one seen by a poll, says the action is held now (once, not on every refusal)
        net, _ = self.net(OSError("down"), http_error(401))
        a = net.act("rp_fuel", {"litres": 10.0}, "Refuel 10.0 L")
        net.send(*net.jobs.get_nowait())
        self.assertEqual(net.pop_events(), [("wait", "Refuel 10.0 L: no answer from chilleddvs.com, the app sends it again "
                                                     "by itself")])
        self.clock.t += 5
        self.assertTrue(net._resend_due())                                    # the 401 comes on the re-send
        self.assertEqual(net.pop_events(), [("wait", "Refuel 10.0 L: your sign-in was refused, held until you sign in "
                                                     "again (F7 > Settings)")])
        self.assertEqual(self.row(net, a)["result"], ed.RP_HELD_SIGNIN)
        net, _ = self.net(OSError("down"), http_error(401), path=self.path + ".2")
        b = net.act("rp_job_done", {"job": "D-17"}, "Delivery D-17")
        net.send(*net.jobs.get_nowait())
        net.pop_events()
        net.poll()                                                            # a poll sees the 401 first
        self.assertEqual(net.pop_events(), [("wait", "1 roleplay action waiting: held until you sign in again "
                                                     "(F7 > Settings)")])
        self.assertEqual(self.row(net, b)["result"], ed.RP_HELD_SIGNIN)
        net.poll()
        self.assertEqual(net.pop_events(), [])                                # said once

    def test_a_new_token_of_the_same_driver_sends_what_the_old_one_held(self):
        # 6.1 r3 follow-up (review A4, low): "Make a new token" ends the old token but keeps its driver part (the first
        # 32 hex). What waited under the old token goes out under the new one with the same cid (the career answers a
        # repeat once, D8d) instead of being lost; another driver's new sign-in still sends none of it
        net, _ = self.net(OSError("down"), http_error(401))
        a = net.act("rp_job_done", {"job": "D-17", "km": 12.4}, "Delivery D-17")
        net.send(*net.jobs.get_nowait())                                  # no network: waits for a re-send
        net.poll()                                                        # then the old token is refused
        self.assertEqual((net.status, self.row(net, a)["state"], self.row(net, a)["result"]),
                         ("bad_key", "retry", ed.RP_HELD_SIGNIN))
        net.flush()
        item = read(self.path)["items"][0]
        self.assertEqual((item["cid"], item["fp"], item["ofp"]), (a, ed.token_fp(TOKEN), ed.token_owner_fp(TOKEN)))
        self.assertNotIn(TOKEN[:32], json.dumps(read(self.path)))                # never the token or its driver part
        renewed = TOKEN[:32] + "9" * 32
        self.assertEqual(ed.token_owner_fp(renewed), ed.token_owner_fp(TOKEN))
        self.assertNotEqual(ed.token_fp(renewed), ed.token_fp(TOKEN))
        self.assertEqual(dict(self.net(token=OTHER)[0].outbox), {})              # another driver: not sent
        again, web = self.net({"ok": True, "item": {"id": 9, "status": "queued"}}, token=renewed)
        self.assertEqual(list(again.outbox), [a])
        self.assertEqual(self.row(again, a)["state"], "retry")
        self.clock.t += ed.RP_RESTART_DELAY_S + 1
        self.assertTrue(again._resend_due())
        self.assertEqual(web.calls[-1]["body"]["cid"], a)                       # the same cid: answered once
        self.assertEqual(web.calls[-1]["body"]["action"], "rp_job_done")
        self.assertTrue(again.outbox[a].get("taken"))                           # the website has it now
        for bad in ("", "abc", TOKEN[:63], TOKEN + "0", "g" * 64):
            self.assertEqual(ed.token_owner_fp(bad), "")

    def test_at_most_100_wait_and_the_oldest_is_given_up(self):
        net, _ = self.net(path="")
        cids = [net.act("rp_cells", {"n": i}) for i in range(ed.RP_OUTBOX_MAX + 1)]
        self.assertEqual(len(net.outbox), ed.RP_OUTBOX_MAX)
        self.assertNotIn(cids[0], net.outbox)
        self.assertEqual(list(net.outbox)[0], cids[1])
        first = [s for s in net.snapshot()["sent"] if s["cid"] == cids[0]]
        self.assertTrue(not first or first[0]["state"] == "failed")

    def test_a_crash_right_after_the_tap_still_sends_it_after_a_start(self):
        net1, _ = self.net()
        cid = net1.act("rp_job_done", {"job": "T-4"})
        self.assertTrue(net1._dirty)
        with mock.patch.object(net1, "_post", side_effect=KeyboardInterrupt()):     # Ctrl-C while it was sent
            with contextlib.suppress(KeyboardInterrupt):
                net1.send(*net1.jobs.get_nowait())
        self.assertEqual([i["cid"] for i in read(self.path)["items"]], [cid])   # on disk before it left

    def test_nothing_on_disk_unless_live_mode_set_the_file(self):
        self.assertIsNone(ed.RP_OUTBOX_FILE)                 # live mode sets it (start_live); tests and demos: never
        net = ed.MenuNet(ME_URL, ACT_URL, TOKEN, clock=self.clock, opener=FakeWeb(OSError("x")), sleep=lambda s: None)
        cid = net.act("rp_fine", {})
        net.send(*net.jobs.get_nowait())
        self.assertEqual(self.row(net, cid)["state"], "retry")
        net.flush()
        self.assertEqual(os.listdir(_HOME["home"]) if os.path.isdir(_HOME["home"]) else [], [])

    def test_the_loop_resends_between_polls(self):
        src = inspect.getsource(ed.MenuNet._loop)
        self.assertLess(src.index("self.send(*job)"), src.index("self._resend_due()"))
        self.assertLess(src.index("self._resend_due()"), src.index("self.poll()"))


# ------------------------------------------------------------------------------------- ROUND1_OPEN (b): the HUD bar
class HudLiftTest(unittest.TestCase):
    def test_the_bar_puts_itself_back_on_top_twice_a_second(self):
        with hidden():
            hb = ed.HudBar(tk_root(), ed.menu_defaults({"driver_name": "Chilled DVS"}), screen=(1920, 1080))
            self.addCleanup(hb.close)
            lifts = []
            hb.win.lift = lambda *a: lifts.append(1)          # closing the F7 menu gives the focus back: a topmost
            t = 5000.0                                         # window may cover the bar until it lifts itself
            hb.tick(t)
            hb.tick(t + 0.1)
            hb.tick(t + ed.HUD_PLACE_S + 0.01)
            hb.tick(t + 2 * ed.HUD_PLACE_S + 0.02)
        self.assertEqual(len(lifts), 3)


if __name__ == "__main__":
    unittest.main()
