"""Drift & drag app 6.1 (2026-12-20): the HUD bar (design B), the drag timer that arms on revs, the F7 card placement,
the sponsor cards' grey Sign button, the HUD / drag settings and the demo's route names.
Synthetic telemetry and pure functions first; the Tk parts draw into hidden windows (nothing appears on screen:
deiconify and the click-through style are patched out). No game, no network (urlopen fails the test).
Run (from this folder): python -m unittest test_evo_hud61 -q"""
import contextlib
import io
import json
import os
import queue
import random
import re
import struct
import sys
import tempfile
import time
import unittest
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_drift as ed  # noqa: E402

_real_urlopen = urllib.request.urlopen
_TK = []


def _no_network(*a, **kw):
    raise AssertionError("a test tried to use the real network")


def setUpModule():
    urllib.request.urlopen = _no_network


def tearDownModule():
    urllib.request.urlopen = _real_urlopen
    while _TK:
        _TK.pop().destroy()


def tk_root():
    if not _TK:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        _TK.append(root)
    return _TK[0]


def no_windows():
    """Patches so a HudBar / the F7 card never appear on screen during a test."""
    import tkinter
    return contextlib.ExitStack(), [mock.patch.object(tkinter.Wm, "deiconify", lambda self: None),
                                    mock.patch.object(ed.HudBar, "_click_through", lambda self: None),
                                    mock.patch.object(ed, "_click_through", lambda win, alpha=235: None)]


class Hidden:
    """with Hidden(): ... -> no Tk window is shown."""
    def __enter__(self):
        self.stack, patches = no_windows()
        for p in patches:
            self.stack.enter_context(p)
        return self

    def __exit__(self, *exc):
        self.stack.close()


class Trace:
    """Feeds a DragTimer 50 samples a second: hold(seconds, kmh, rpm), accel(seconds, km/h per s, rpm).
    2026-12-20 (6.1 round 2): the timer arms only with the brake down or a gear in. hold() stands on the brake (brake,
    default 0.7) in neutral; accel() drives off the brake in 1st (gear 2): the old tests keep their meaning."""
    def __init__(self, timer, t=1000.0, hz=50, brake=0.7):
        self.timer, self.t, self.dt, self.runs, self.kmh, self.brake = timer, t, 1.0 / hz, [], 0.0, brake

    def step(self, kmh, rpm, brake=None, gear=1):
        self.t += self.dt
        self.kmh = kmh
        r = self.timer.step(kmh, self.t, rpm, brake, gear)
        if r is not None:
            self.runs.append(r)
        return r

    def hold(self, seconds, kmh, rpm, brake=None, gear=1):
        for _ in range(int(round(seconds / self.dt))):
            self.step(kmh, rpm, self.brake if brake is None else brake, gear)
        return self

    def accel(self, seconds, a, rpm):
        for _ in range(int(round(seconds / self.dt))):
            self.step(max(0.0, self.kmh + a * self.dt), rpm, 0.0, 2)
        return self


def revs_timer():
    return ed.DragTimer(ed.M_QUARTER, auto="revs")


# ------------------------------------------------------------------------------------------------ the drag timer arming
class RevArmingTest(unittest.TestCase):
    def test_every_stop_in_traffic_never_arms(self):
        tr = Trace(revs_timer())
        for _ in range(3):                                   # stop at a light, idle, pull away like a normal driver
            tr.hold(4.0, 0.0, 850).accel(1.0, 2, 1400).accel(5.0, 20, 2600)
            self.assertEqual(tr.timer.state, "idle")
            tr.accel(4.0, -30, 1200).hold(0.5, 0.0, 900)
        tr.accel(12.0, 25, 6000)                             # even a flat-out pull from a rolling start is not a run
        self.assertEqual(tr.runs, [])
        self.assertNotEqual(tr.timer.state, "running")

    def test_held_revs_arm_after_half_a_second_without_a_break(self):
        tr = Trace(revs_timer()).hold(1.0, 0.0, 900)
        tr.hold(0.4, 0.0, 5200)
        self.assertEqual(tr.timer.state, "idle")
        tr.hold(0.1, 0.0, 5200)
        self.assertEqual(tr.timer.state, "armed")

    def test_in_gear_off_the_brake_the_hold_is_a_full_second(self):
        # 2026-12-20 (6.1 r3, D8c): a clutch launch (1st in, brake off) arms after 1.0 s; the half second is the brake's
        tr = Trace(revs_timer()).hold(1.0, 0.0, 900, brake=0.0)
        tr.hold(0.9, 0.0, 5200, brake=0.0, gear=2)
        self.assertEqual(tr.timer.state, "idle")
        tr.hold(0.12, 0.0, 5200, brake=0.0, gear=2)
        self.assertEqual(tr.timer.state, "armed")

    def test_a_break_in_the_revs_starts_the_half_second_again(self):
        tr = Trace(revs_timer()).hold(1.0, 0.0, 900)
        tr.hold(0.3, 0.0, 5200).hold(0.04, 0.0, 2100).hold(0.3, 0.0, 5200)
        self.assertEqual(tr.timer.state, "idle")
        tr.hold(0.2, 0.0, 5200)
        self.assertEqual(tr.timer.state, "armed")

    def test_the_floor_is_3000_or_2_5_times_the_idle_of_this_standstill(self):
        tr = Trace(revs_timer()).hold(1.0, 0.0, 900).hold(1.0, 0.0, 2900)
        self.assertEqual(tr.timer.state, "idle")             # under 3000
        race = Trace(revs_timer()).hold(1.0, 0.0, 1600).hold(1.0, 0.0, 3900)
        self.assertEqual(race.timer.state, "idle")           # a high idle (1600) needs 4000
        race.hold(0.6, 0.0, 4100)
        self.assertEqual(race.timer.state, "armed")

    def test_an_engine_still_spinning_down_at_the_stop_does_not_arm(self):
        tr = Trace(revs_timer()).hold(2.0, 60.0, 3600)
        for k in range(40):                                  # stopped on the brake, the revs still falling to idle
            tr.hold(0.02, 0.0, 3600 - k * 70)                # (round 2: falling revs are no idle, and over 3000
        self.assertEqual(tr.timer.state, "idle")             # for only ~0.17 s)
        self.assertIsNone(tr.timer.low_rpm)
        tr.hold(1.0, 0.0, 850).hold(0.6, 0.0, 5000)          # idle, then a real rev-up
        self.assertEqual(tr.timer.low_rpm, 850)
        self.assertEqual(tr.timer.state, "armed")

    def test_no_rpm_never_arms(self):
        tr = Trace(revs_timer()).hold(5.0, 0.0, None).accel(10.0, 30, None)
        self.assertEqual((tr.timer.state, tr.runs), ("idle", []))
        tr = Trace(revs_timer()).hold(2.0, 0.0, 0).hold(2.0, 0.0, 99999)   # junk numbers are no rpm either
        self.assertEqual(tr.timer.state, "idle")

    def test_rolling_away_without_the_revs_disarms(self):
        tr = Trace(revs_timer()).hold(1.0, 0.0, 900).hold(0.6, 0.0, 5000)
        self.assertEqual(tr.timer.state, "armed")
        tr.hold(0.2, 0.0, 950).hold(0.1, 1.2, 950)          # off the brake, off the throttle
        self.assertEqual((tr.timer.state, tr.timer.disarmed), ("idle", "rolled away"))
        tr.accel(10.0, 30, 6000)
        self.assertEqual(tr.runs, [])

    def test_revs_down_for_2_s_disarm(self):
        tr = Trace(revs_timer()).hold(1.0, 0.0, 900).hold(0.6, 0.0, 5000)
        tr.hold(1.9, 0.0, 900)
        self.assertEqual(tr.timer.state, "armed")
        tr.hold(0.2, 0.0, 900)
        self.assertEqual((tr.timer.state, tr.timer.disarmed), ("idle", "revs dropped"))

    def test_30_s_armed_disarms_and_the_revs_must_fall_before_it_arms_again(self):
        tr = Trace(revs_timer()).hold(1.0, 0.0, 900).hold(0.6, 0.0, 5000)
        tr.hold(30.2, 0.0, 5000)
        self.assertEqual((tr.timer.state, tr.timer.disarmed), ("idle", "timeout"))
        tr.hold(3.0, 0.0, 5000)                              # still on the limiter: stays off
        self.assertEqual(tr.timer.state, "idle")
        tr.hold(0.3, 0.0, 900).hold(0.6, 0.0, 5000)          # let go, rev again: armed
        self.assertEqual(tr.timer.state, "armed")

    def test_a_hang_does_not_count_as_held_revs(self):
        tr = Trace(revs_timer()).hold(1.0, 0.0, 900).hold(0.3, 0.0, 5000)
        tr.t += 2.0                                          # the game hung
        tr.hold(0.3, 0.0, 5000)
        self.assertEqual(tr.timer.state, "idle")
        tr.hold(0.3, 0.0, 5000)
        self.assertEqual(tr.timer.state, "armed")

    def test_a_launch_times_the_same_run_as_the_old_rule(self):
        """Arming changed, timing did not: the same launch gives the same numbers as 6.0 (auto="still")."""
        runs = []
        for auto in ("revs", "still"):
            tr = Trace(ed.DragTimer(ed.M_QUARTER, auto=auto)).hold(1.5, 0.0, 900).hold(1.0, 0.0, 5200)
            self.assertEqual(tr.timer.state, "armed")
            tr.accel(12.0, 30, 6500)
            self.assertEqual(len(tr.runs), 1)
            runs.append(tr.runs[0])
        self.assertEqual(runs[0], runs[1])
        self.assertTrue(runs[0]["et_402"] and runs[0]["t_100"] and runs[0]["et_201"])
        self.assertAlmostEqual(runs[0]["t_100"] / 1000, 98.5 / 30, delta=0.05)   # 1.5 -> 100 km/h at 30 km/h/s

    def test_off_never_arms_by_itself(self):
        tr = Trace(ed.DragTimer(ed.M_QUARTER, auto="off")).hold(3.0, 0.0, 900).hold(2.0, 0.0, 6000).accel(12, 30, 6500)
        self.assertEqual(tr.runs, [])

    def test_the_duel_timer_keeps_its_own_arming(self):
        self.assertEqual(ed.Duel("m", 402, 1000.0, "Rival").timer.auto, "still")
        tr = Trace(ed.DragTimer(ed.M_QUARTER)).hold(1.1, 0.0, None)          # the 3.0 rule: 1 s still, no rpm needed
        self.assertEqual(tr.timer.state, "armed")


class FakeDragNet:
    def __init__(self):
        import threading
        self.lock = threading.Lock()
        self.state, self.error, self.error_at = {}, "", 0.0
        self.staged = self.fast = False
        self.auth, self.refused, self.sent = None, "", []

    def send(self, action, **fields):
        self.sent.append((action, fields))

    def snapshot(self):
        return self.state

    def server_to_local(self, ms):
        return ms / 1000.0


def drag_cfg(**kw):
    return ed.menu_defaults(dict({"driver_name": "Chilled DVS", "relay_url": "https://chilleddvs.com/webhook/drift",
                                  "relay_secret": "x"}, **kw))


class DragModeTest(unittest.TestCase):
    def run_mode(self, mode, seconds, kmh, rpm, t, brake=0.7, gear=1):
        for _ in range(int(round(seconds * 50))):
            t += 0.02
            with contextlib.redirect_stdout(io.StringIO()):
                mode.tick(kmh, t, rpm, brake=brake, gear=gear)
        return t

    def test_drag_timer_off_in_the_settings_stops_solo_arming_live(self):
        c = drag_cfg(drag_timer="off")
        mode = ed.DragMode(c, root=None, net=FakeDragNet())
        t = self.run_mode(mode, 1.0, 0.0, 900, 1000.0)
        t = self.run_mode(mode, 1.0, 0.0, 6000, t)
        self.assertEqual(mode.solo.state, "idle")
        self.assertIsNone(mode.hud(t)["pill"])
        c["drag_timer"] = "auto"                                     # F7 > Settings > Drag timer: auto
        t = self.run_mode(mode, 0.7, 0.0, 6000, t, brake=0.0)
        self.assertEqual(mode.solo.state, "idle")                    # round 2: revs off the brake in neutral: never
        t = self.run_mode(mode, 0.5, 0.0, 900, t)
        t = self.run_mode(mode, 0.7, 0.0, 6000, t)                   # on the brake: armed
        self.assertEqual(mode.solo.state, "armed")
        c["drag_timer"] = "off"                                      # and off again while armed: disarmed at once
        t = self.run_mode(mode, 0.1, 0.0, 6000, t)
        self.assertEqual((mode.solo.state, mode.solo.auto), ("idle", "off"))

    def test_hud_pill_only_while_armed_running_or_showing_a_result(self):
        mode = ed.DragMode(drag_cfg(), root=None, net=FakeDragNet())
        t = self.run_mode(mode, 1.0, 0.0, 900, 1000.0)
        self.assertEqual(mode.hud(t), {"pill": None, "toasts": []})       # idle: nothing on the bar
        t = self.run_mode(mode, 0.6, 0.0, 5200, t)
        v = mode.hud(t)
        self.assertEqual((v["pill"]["head"], v["pill"]["lights"]), ("DRAG", [True, True, True, False, False]))
        self.assertIn("armed", v["pill"]["text"])
        kmh = 0.0
        for _ in range(50):
            t += 0.02
            kmh += 0.6
            with contextlib.redirect_stdout(io.StringIO()):
                mode.tick(kmh, t, 6500)
        v = mode.hud(t)
        self.assertEqual((v["pill"]["head"], v["pill"]["lights"][3]), ("1/4", True))
        self.assertRegex(v["pill"]["text"], r"^\d+ m +\d+\.\d\d s +\d+ km/h$")

    def test_a_solo_result_is_a_pill_plus_a_toast_and_a_pb_is_gold(self):
        mode = ed.DragMode(drag_cfg(), root=None, net=FakeDragNet())
        with contextlib.redirect_stdout(io.StringIO()):
            mode._solo_done({"et_402": 11842, "trap_402": 196.4, "et_201": 7512, "trap_201": 158.0, "t_60ft": 1912,
                             "t_100": 3840, "t_200": None})
        v = mode.hud(time.time())
        self.assertEqual(v["pill"]["text"], "1/4 11.842 s @ 196 km/h")
        self.assertEqual(v["toasts"], [("60ft 1.912 · 1/8 7.512 · 0-100 3.840 · SESSION PB", "#ffd24a")])
        self.assertIn("SESSION PB", mode.banner)                      # the control window / console keep the whole line
        later = mode.hud(time.time() + ed.SHOW_RESULT_S + 1)
        self.assertEqual(later, {"pill": None, "toasts": []})

    def test_challenges_duel_ends_and_relay_messages_are_toasts(self):
        net = FakeDragNet()
        mode = ed.DragMode(drag_cfg(), root=None, net=net)
        net.state = {"invite": {"id": "m1", "from": "Rival Racer", "distance": 201, "expires_in": 24.6}, "match": None}
        v = mode.hud(1000.0)
        self.assertIsNone(v["pill"])
        self.assertEqual(v["toasts"], [("CHALLENGE from Rival Racer · 1/8 mile · F9 accept · F10 decline (25 s)", "#ffd24a")])
        net.state = {"match": {"id": "m1", "state": "done", "opponent": "Rival Racer", "you_won": True, "margin": 187}}
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(0.0, time.time(), 900)
        v = mode.hud(time.time())
        self.assertIn(("YOU WIN vs Rival Racer by 0.187 s", "#3cff6e"), v["toasts"])
        net.state, net.error, net.error_at = {}, "relay unreachable", time.time()
        with contextlib.redirect_stdout(io.StringIO()):
            for _ in range(5):
                mode.tick(0.0, time.time(), 900)
        self.assertIn(("relay unreachable", "#ff8c1a"), mode.hud(time.time())["toasts"])
        mode.err_toast = None
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(0.0, time.time(), 900)
        self.assertNotIn(("relay unreachable", "#ff8c1a"), mode.hud(time.time())["toasts"])   # once per message

    def test_duel_states_are_on_the_drag_pill(self):
        net = FakeDragNet()
        mode = ed.DragMode(drag_cfg(), root=None, net=net)
        net.state = {"match": {"id": "m2", "state": "staging", "opponent": "Kai.R", "me_staged": True, "them_staged": False,
                               "stage_left": 41}}
        v = mode.hud(1000.0)
        self.assertEqual((v["pill"]["head"], v["pill"]["lights"][:3]), ("DUEL vs Kai.R", [True, True, True]))
        go = time.time() + 1.2
        net.state = {"match": {"id": "m2", "state": "racing", "distance": 402, "opponent": "Kai.R",
                               "go": int(go * 1000), "reported": False}}
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(0.0, go - 1.2, None)
        v = mode.hud(go - 0.7)                                        # 0.7 s before green: 2 ambers on
        self.assertEqual(v["pill"]["lights"], [True, True, False, False, False])
        v = mode.hud(go + 0.1)
        self.assertEqual((v["pill"]["head"], v["pill"]["lights"][3]), ("GO", True))


class ReadEngineTest(unittest.TestCase):
    class Shm:
        def __init__(self, gear, rpm):
            self.b = bytearray(512)
            struct.pack_into("<ii", self.b, ed.OFF_GEAR, gear, rpm)

        def read(self, n):
            return bytes(self.b[:n])

    def test_rpm_and_gear_from_the_physics_page(self):
        self.assertEqual((ed.OFF_GEAR, ed.OFF_RPM, ed.OFF_BRAKE), (16, 20, 8))
        self.assertEqual(ed.read_engine(self.Shm(3, 5400)), (5400, 3))
        self.assertEqual(ed.read_engine(self.Shm(1, 0))[0], None)
        self.assertEqual(ed.read_engine(self.Shm(1, 123456))[0], None)
        self.assertEqual(ed.read_engine(self.Shm(1, 589))[0], None)       # round 2: cranking / engine off is no rpm
        self.assertEqual(ed.read_engine(self.Shm(1, 600))[0], 600)

    def test_read_launch_adds_the_brake(self):
        shm = self.Shm(1, 7480)
        struct.pack_into("<f", shm.b, ed.OFF_BRAKE, 0.68)
        rpm, gear, brake = ed.read_launch(shm)
        self.assertEqual((rpm, gear), (7480, 1))
        self.assertAlmostEqual(brake, 0.68, places=5)
        for junk in (float("nan"), float("inf"), -3.0, 7.5):
            struct.pack_into("<f", shm.b, ed.OFF_BRAKE, junk)
            self.assertIsNone(ed.read_launch(shm)[2], junk)

    def test_run_live_passes_the_rpm_to_the_drag_timer(self):
        got = []

        class Drag:
            def __init__(self):
                self.net = FakeDragNet()
                self.net.state = {"me": {"server": "nords"}}

            def tick(self, kmh, now, rpm=None, brake=None, gear=None):
                got.append((rpm, gear, brake))

        calls = {"n": 0}

        class Stop(Exception):
            pass

        def sleep(_):
            calls["n"] += 1
            if calls["n"] >= 5:
                raise Stop()

        c = ed.career_defaults(dict(drag_cfg(), career=False, overlay=False, invert_angle=False, per_lap=False, menu=False))
        with mock.patch.object(ed, "open_shm", lambda: (self.Shm(2, 4321), "fake")), \
                mock.patch.object(ed, "open_graphics", lambda: (None, None)), \
                mock.patch.object(ed, "make_drag", lambda c, ov: (Drag(), None)), \
                mock.patch.object(ed.time, "sleep", sleep), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(Stop):
                ed.run_live(c)
        self.assertEqual(got, [(4321, 2, 0.0)] * 5)                   # the Shm's brake bytes are 0


# ------------------------------------------------------------------------------------------------ settings
class SettingsTest(unittest.TestCase):
    def test_the_two_new_settings_live_with_the_menu_settings(self):
        self.assertEqual(ed.MENU_SET_KEYS["hud_pos"], ("top", "bottom"))
        self.assertEqual(ed.MENU_SET_KEYS["drag_timer"], ("auto", "off"))
        c = ed.menu_defaults({})
        self.assertEqual((c["hud_pos"], c["drag_timer"]), ("top", "auto"))
        self.assertEqual(ed.drag_auto(c), "revs")
        self.assertEqual(ed.drag_auto(dict(c, drag_timer="off")), "off")
        self.assertEqual(ed.drag_auto({}), "revs")

    def test_saved_and_loaded_and_junk_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "menu_settings.json")
            self.assertTrue(ed.save_menu_setting("hud_pos", "bottom", p))
            self.assertTrue(ed.save_menu_setting("drag_timer", "off", p))
            self.assertFalse(ed.save_menu_setting("hud_pos", "middle", p))
            self.assertFalse(ed.save_menu_setting("drag_timer", True, p))
            c = ed.load_menu_settings(ed.menu_defaults({}), p)
            self.assertEqual((c["hud_pos"], c["drag_timer"]), ("bottom", "off"))
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"hud_pos": "left", "drag_timer": 0}, f)
            c = ed.load_menu_settings(ed.menu_defaults({}), p)
            self.assertEqual((c["hud_pos"], c["drag_timer"]), ("top", "auto"))

    def test_cfg_applies_them_before_the_hud_and_the_drag_timer_start(self):
        with tempfile.TemporaryDirectory() as d:
            settings = os.path.join(d, "menu_settings.json")
            with open(settings, "w", encoding="utf-8") as f:
                json.dump({"hud_pos": "bottom", "drag_timer": "off"}, f)
            with mock.patch.object(ed, "CONFIG", os.path.join(d, "config.json")), \
                    mock.patch.object(ed, "SIGNIN_FILE", os.path.join(d, "signin.json")), \
                    mock.patch.object(ed, "MENU_SETTINGS", settings), \
                    mock.patch.object(ed, "builtin_cfg", lambda: {"relay_url": "https://chilleddvs.com/webhook/drift",
                                                                  "relay_secret": "x"}):
                c = ed.cfg()
        self.assertEqual((c["hud_pos"], c["drag_timer"]), ("bottom", "off"))

    def test_the_menu_switch_changes_them_and_a_demo_saves_nothing(self):
        mode = ed.MenuMode(ed.menu_defaults({"driver_name": "Chilled DVS"}), None, net=ed._DemoMenuNet(True),
                           hotkey=ed._NoHotkey(), ui=None, demo=True)
        with mock.patch.object(ed, "save_menu_setting", lambda *a, **k: self.fail("a demo saved a setting")):
            mode.set_setting("hud_pos", "bottom")
            mode.set_setting("drag_timer", "off")
            mode.set_setting("hud_pos", "sideways")                  # not a value the Settings page offers: ignored
            mode.set_setting("drag_timer", 0)
        self.assertEqual((mode.c["hud_pos"], mode.c["drag_timer"]), ("bottom", "off"))


# ------------------------------------------------------------------------------------------------ the HUD bar (pure)
def fake_measure(S):
    """~ a proportional font: 0.56 em per character."""
    return lambda font, px, text: len(text) * px * S * (0.62 if font == "num" else 0.56)


def demo_career_hud(**kw):
    view = ed.CareerView("Chilled DVS")
    card = ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", [])
    view.feed(card, 1000.0)
    return view.hud(1000.0, card, 1000.0, "ok", "", **kw), card, view


class HudPureTest(unittest.TestCase):
    def test_scale_like_the_menu_and_always_fits_the_centre_half(self):
        self.assertEqual(ed.hud_scale(1920, 1080), 1.0)
        self.assertAlmostEqual(ed.hud_scale(2560, 1440), 4 / 3, places=3)
        self.assertEqual(ed.hud_scale(3840, 2160), 2.0)
        self.assertEqual(ed.hud_scale(1280, 720), 0.75)
        for sw, sh in ((900, 1440), (1024, 768), (1366, 768), (3440, 1440), (5120, 1440)):
            S = ed.hud_scale(sw, sh)
            self.assertLessEqual((ed.HUD_MAX_W["toast"] + 8) * S, sw / 2 + 0.01, (sw, sh))

    def test_the_band_is_the_centre_half_at_most_150_design_px_tall(self):
        for sw, sh in ((1920, 1080), (2560, 1440), (3840, 2160), (1280, 720)):
            S = ed.hud_scale(sw, sh)
            for pos in ("top", "bottom"):
                x, y, w, h = ed.hud_band(sw, sh, S, pos)
                self.assertEqual((x, w), (sw // 4, sw // 2))
                self.assertLessEqual(h, 150 * S + 1)
                self.assertEqual(y, 0 if pos == "top" else sh - h)

    def test_pills_main_next_drag_toast_in_that_order(self):
        career, _, _ = demo_career_hud()
        self.assertEqual((career["money"], career["pos"], career["next"]),
                         ("€5,150", "P2/9", ("Next", "Finish Adenau Bergab", "0/3", ed.C_NEXT)))
        drift = {"active": True, "score": 8240, "mult": 1.4, "best": 12450}
        drag = {"pill": {"head": "DRAG", "hcol": "#00e0ff", "text": "armed · launch when you want", "tcol": "#dddddd",
                         "lights": [True, True, True, False, False]}, "toasts": [("CHALLENGE from X", "#ffd24a")]}
        pills = ed.hud_pills(drift, career, drag)
        self.assertEqual([k for k, _ in pills], ["main", "next", "drag", "toast"])
        main = pills[0][1]
        texts = [p[1] for p in main if p[0] == "t"]
        self.assertEqual(texts, ["8,240", "x1.4", "€5,150", "P2/9"])
        self.assertEqual([p[0] for p in main].count("sep"), 2)
        self.assertEqual([p for p in main if p[0] == "bar"][0][1:4], (38, 4, 0.3))
        idle = ed.hud_pills({"active": False, "score": 0, "mult": 1.0, "best": 0}, None, None)
        self.assertEqual([p[1] for p in idle[0][1] if p[0] == "t"], ["0", "ready"])
        self.assertEqual(ed.hud_pills(None, None, {"pill": None, "toasts": []}), [])

    def test_every_pill_fits_its_width_and_the_cut_text_ends_with_an_ellipsis(self):
        long = "Finish " + "Hohe Acht Hillclimb and back " * 20
        for S in (0.75, 1.0, 4 / 3, 2.0):
            m = fake_measure(S)
            career, _, _ = demo_career_hud()
            career["next"] = ("Next", long, "12/40", ed.C_NEXT)
            career["toasts"] = [("RANK UP → Ring Regular", ed.C_GOLD), ("+€650  +20 XP  " + long, ed.C_PAY)]
            drag = {"pill": {"head": "DUEL vs Somebody With A Long Name", "hcol": "#ffd24a", "text": long, "tcol": "#ddd",
                             "lights": [False] * 5}, "toasts": [("x" * 300, "#fff")]}
            for kind, parts in ed.hud_pills({"active": True, "score": 9876543, "mult": 2.5, "best": 0}, career, drag):
                fitted, w = ed.hud_fit(kind, parts, S, m, room=1920 / 2 - 8)
                self.assertLessEqual(w, ed.HUD_MAX_W[kind] * S + 0.01, kind)
                real = 2 * ed.HUD_PAD[kind] * S + sum(ed.hud_part_w(p, S, m) for p in fitted)
                self.assertLessEqual(real, ed.HUD_MAX_W[kind] * S + 0.01, kind)
                if kind == "next":
                    cut = [p for p in fitted if p[0] == "cut"][0][1]
                    self.assertTrue(cut.endswith("…"), cut)
                    self.assertIn(("t", "12/40", "text", 12, ed.HUD_DIM), fitted)      # the progress is never cut
                    self.assertLessEqual(w, 420 * S + 0.01)

    def test_short_texts_are_not_cut(self):
        career, _, _ = demo_career_hud()
        parts = ed.hud_pills(None, career, None)[1][1]
        fitted, w = ed.hud_fit("next", parts, 1.0, fake_measure(1.0))
        self.assertEqual(fitted, parts)

    def test_layout_top_and_bottom_stay_inside_the_band(self):
        sizes = [("main", 380), ("next", 420), ("drag", 300), ("toast", 560)]
        for S in (0.75, 1.0, 4 / 3, 2.0):
            sz = [(k, w * S) for k, w in sizes]
            bw, bh = 1920 * S / 2, round(150 * S)
            top = ed.hud_layout(sz, S, bw, bh, "top")
            bottom = ed.hud_layout(sz, S, bw, bh, "bottom")
            for boxes in (top, bottom):
                for x, y, w, h in boxes:
                    self.assertTrue(0 <= x and x + w <= bw + 1 and 0 <= y and y + h <= bh + 1, (S, x, y, w, h))
                for a, b in zip(boxes, boxes[1:]):
                    self.assertFalse(ed._rects_meet(a, b))
                self.assertLessEqual(max(b[3] for b in boxes), 34 * S + 1)
            self.assertLess(top[0][1], top[1][1])                    # top: main pill nearest the top edge
            self.assertGreater(bottom[0][1], bottom[1][1])           # bottom: nearest the bottom edge
            self.assertEqual(top[0][1], round(ed.HUD_EDGE * S))
            self.assertAlmostEqual(bh - (bottom[0][1] + bottom[0][3]), ed.HUD_EDGE * S, delta=1.0)


class CareerHudTest(unittest.TestCase):
    def test_contracts_then_medal_then_done(self):
        v, card, view = demo_career_hud()
        self.assertAlmostEqual(v["xp"], 0.3)
        self.assertFalse(v["dim"])
        for i in card["contracts"]["items"]:
            i["done"] = True
        card["contracts"]["done"] = 3
        v = view.hud(1000.0, card, 1000.0, "ok", "", {"text": "Gold on Adenau Bergab", "prog": "0.412 s to find"})
        self.assertEqual(v["next"], ("Next", "Gold on Adenau Bergab", "0.412 s to find", ed.C_NEXT))
        v = view.hud(1000.0, card, 1000.0, "ok", "")
        self.assertEqual(v["next"][:2], ("Done", "Contracts 3/3"))
        self.assertTrue(v["next"][2].startswith("new in "))

    def test_offline_dims_the_last_values_and_says_why(self):
        _, card, view = demo_career_hud()
        v = view.hud(1060.0, card, 1000.0, "offline", "website unreachable")
        self.assertEqual(v["next"], ("Offline", "website unreachable", "last 1 m ago", ed.C_WARN))
        self.assertTrue(v["dim"])
        self.assertEqual(v["money"], "€5,150")
        pills = ed.hud_pills(None, v, None)
        self.assertIn(("t", "€5,150", "num", 14, ed.HUD_DIM), pills[0][1])

    def test_no_career_yet_and_connecting(self):
        view = ed.CareerView("Chilled DVS")
        v = view.hud(1000.0, {"ok": True, "found": False, "reason": "unknown"}, 1000.0, "missing", "")
        self.assertEqual(v["next"], ("Career", "No career yet: finish a route on Nords", "", ed.C_RANK))
        self.assertEqual((v["money"], v["xp"]), ("", None))
        v = view.hud(1000.0, None, 0.0, "starting", "")
        self.assertEqual(v["next"][0], "Career")
        self.assertEqual(ed.hud_pills(None, v, None)[0][0], "next")      # no main pill without numbers

    def test_flashes_become_toasts_rank_first(self):
        view = ed.CareerView("Chilled DVS")
        p1 = {"at": "2026-12-20 16:40:00", "what": "finish", "money": 400, "xp": 10}
        view.feed(ed._demo_card("Chilled DVS", 5150, 290, "Weekend Driver", [p1]), 1000.0)
        p2 = {"at": "2026-12-20 16:58:01", "what": "finish + new route", "money": 650, "xp": 20}
        card = ed._demo_card("Chilled DVS", 5800, 310, "Local", [p2, p1])
        view.feed(card, 1060.0)
        v = view.hud(1061.0, card, 1060.0, "ok", "")
        self.assertEqual(v["toasts"], [("RANK UP → Local", ed.C_GOLD), ("+€650  +20 XP  finish + new route", ed.C_PAY)])
        v = view.hud(1060.0 + ed.FLASH_PAY_S + 0.5, card, 1060.0, "ok", "")
        self.assertEqual(v["toasts"], [("RANK UP → Local", ed.C_GOLD)])

    def test_career_mode_sends_the_hud_part_and_asks_the_menu_for_the_medal(self):
        class Net:
            def __init__(self):
                card = ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", [])
                self.state = (1, card, 1000.0, "ok", "")

            def set_connected(self, on):
                pass

            def snapshot(self):
                return self.state

        got = []

        class Hud:
            def update(self, v):
                got.append(v)

        mode = ed.CareerMode(ed.career_defaults({"driver_name": "Chilled DVS"}), root=None, net=Net())
        mode.hud, mode.medal = Hud(), lambda: {"text": "Silver on Breidscheid Run", "prog": "1.200 s to find"}
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(1000.0, True)
        self.assertEqual(got[-1]["hud"]["next"][1], "Finish Adenau Bergab")      # contracts first
        self.assertEqual(got[-1]["l3"], "Contracts 0/3 · Finish Adenau Bergab")   # the 4.0 lines are still there
        mode.medal = lambda: 1 / 0                                                # a broken hook never stops the tick
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(1001.0, True)
        self.assertIn("hud", got[-1])


# ------------------------------------------------------------------------------------------------ the F7 card's spot
class PeekSpotTest(unittest.TestCase):
    def test_without_roleplay_the_5_0_spot(self):
        band = ed.hud_band(1920, 1080, 1.0, "top")
        self.assertEqual(ed.peek_spot(1920, 1080, 400, 330, "right", 1.0, None, band), (1920 - 400 - 40, 290))
        self.assertEqual(ed.peek_spot(1920, 1080, 400, 330, "left", 1.0, None, band), (40, 440))

    def test_never_on_the_roleplay_overlay_nor_the_hud_band(self):
        rng = random.Random(61)
        for sw, sh in ((1920, 1080), (2560, 1440), (3840, 2160), (1280, 720), (1366, 768), (3440, 1440)):
            S = ed.menu_scale(sw, sh)
            hs = ed.hud_scale(sw, sh)
            W, H = int(400 * S), int(rng.randint(220, 360) * S)
            for pos in ("top", "bottom"):
                band = ed.hud_band(sw, sh, hs, pos)
                for corner in ("tl", "tr", "bl", "br"):
                    for _ in range(25):
                        w, h = int(sw * rng.uniform(0.15, 0.34)), int(sh * rng.uniform(0.2, 0.5))
                        x = 40 if corner[1] == "l" else sw - w - 40
                        y = 40 if corner[0] == "t" else sh - h - 40
                        rp = (x, y, w, h)
                        for side in ("right", "left"):
                            px, py = ed.peek_spot(sw, sh, W, H, side, S, rp, band)
                            box = (px, py, W, H)
                            self.assertFalse(ed._rects_meet(box, rp), (sw, sh, rp, box, side))
                            self.assertFalse(ed._rects_meet(box, band), (sw, sh, band, box, side))
                            self.assertTrue(0 <= px and px + W <= sw and 0 <= py and py + H <= sh)

    def test_a_top_right_roleplay_overlay_sends_the_card_to_the_other_side_centred(self):
        rp = (1920 - 500 - 40, 40, 500, 540)                          # top right, half the screen tall
        x, y = ed.peek_spot(1920, 1080, 400, 330, "right", 1.0, rp, ed.hud_band(1920, 1080, 1.0))
        self.assertEqual((x, y), (40, (1080 - 330) // 2))

    def test_roleplay_in_its_default_corner_keeps_the_card_where_it_always_was(self):
        band = ed.hud_band(1920, 1080, 1.0)
        rp = (12, 12, 468, 282)                                       # evo_rp_app 6.1 default: top left, M minimap
        self.assertEqual(ed.peek_spot(1920, 1080, 400, 330, "right", 1.0, rp, band), (1920 - 400 - 40, 290))
        self.assertEqual(ed.peek_spot(1920, 1080, 400, 330, "left", 1.0, rp, band), (40, 440))
        rp = (1920 - 12 - 340, 12, 340, 494)                          # moved top right with the L minimap
        self.assertEqual(ed.peek_spot(1920, 1080, 400, 330, "right", 1.0, rp, band), (40, (1080 - 330) // 2))

    def test_the_roleplay_overlay_of_evo_rp_app_never_reaches_the_hud_bar(self):
        """Contract 3 checked against evo_rp_app itself (its corner column), skipped if it has no such helpers."""
        try:
            import evo_rp_app as ra
        except Exception as e:                                        # pragma: no cover - a broken sibling module
            self.skipTest(f"evo_rp_app: {e!r}")
        lay_fn, xy_fn = getattr(ra, "hud_layout", None), getattr(ra, "hud_xy", None)
        if not (callable(lay_fn) and callable(xy_fn)):
            self.skipTest("evo_rp_app has no hud_layout / hud_xy")
        rng = random.Random(613)
        for sw, sh in ((1920, 1080), (2560, 1440), (3840, 2160), (1280, 720), (1366, 768), (900, 1440), (3440, 1440)):
            hs = ed.hud_scale(sw, sh)
            hb = type("HB", (), {"sw": sw, "sh": sh, "S": hs})()     # HudBar.envelope without a window
            for size in ("small", "normal", "large"):
                for msize in ("S", "M", "L"):
                    lay = lay_fn(sw, sh, size, msize)
                    W, H = lay["W"], lay["H"]
                    spots = [xy_fn(sw, sh, W, H, corner, "") for corner in ("top-left", "top-right", "bottom-left", "bottom-right")]
                    spots += [xy_fn(sw, sh, W, H, "top-left", f"+{rng.randint(0, sw)}+{rng.randint(0, sh)}") for _ in range(20)]
                    for x, y in spots:
                        rect = (x, y, W, H)
                        for pos in ("top", "bottom"):
                            self.assertFalse(ed._rects_meet(rect, ed.HudBar.envelope(hb, pos)), (sw, sh, size, msize, rect, pos))
                            self.assertFalse(ed._rects_meet(rect, ed.hud_band(sw, sh, hs, pos)), (sw, sh, size, msize, rect, pos))

    def test_menu_rp_rect_reads_the_roleplay_contract_defensively(self):
        mode = ed.MenuMode(ed.menu_defaults({"driver_name": "x"}), None, net=ed._DemoMenuNet(True), hotkey=ed._NoHotkey(),
                           ui=None, demo=True)
        self.assertIsNone(mode.rp_rect())
        mode.rp_mode = type("RP", (), {"hud_rect": lambda self: (10, 20, 300, 200)})()
        self.assertEqual(mode.rp_rect(), (10, 20, 300, 200))
        mode.rp_mode = type("RP", (), {"hud_rect": lambda self: None})()          # hidden
        self.assertIsNone(mode.rp_rect())
        mode.rp_mode = type("RP", (), {"hud_rect": lambda self: 1 / 0})()         # broken
        self.assertIsNone(mode.rp_rect())
        mode.rp_mode = None
        mode.rp = type("Page", (), {"rp": type("RP", (), {"hud_rect": lambda self: [1, 2, 3, 4]})()})()   # via the page
        self.assertEqual(mode.rp_rect(), (1, 2, 3, 4))


class MenuKeyCtrlTest(unittest.TestCase):
    """6.1: Ctrl + F7 switches the roleplay minimap 2D / 3D (evo_rp_app); key polling must not open the menu then."""

    def poller(self):
        hk = ed.MenuHotkey.__new__(ed.MenuHotkey)       # no thread, no RegisterHotKey on this PC
        hk.vk, hk.q, hk.mode, hk._down = ed.VK_CODES["F7"], queue.Queue(), "poll", False
        return hk

    def test_plain_f7_opens_ctrl_f7_does_not(self):
        held = set()
        with mock.patch.object(ed, "_key_is_down", lambda vk: vk in held):
            hk = self.poller()
            held |= {ed.VK_CODES["F7"]}
            self.assertTrue(hk.pressed())                # F7 down: once
            self.assertFalse(hk.pressed())               # still down: no repeat
            held.clear()
            self.assertFalse(hk.pressed())
            held |= {0x11, ed.VK_CODES["F7"]}            # Ctrl + F7: the map switch, not the menu
            self.assertFalse(hk.pressed())
            held.discard(0x11)                           # Ctrl let go first, F7 still down: still not a press
            self.assertFalse(hk.pressed())
            held.clear()
            self.assertFalse(hk.pressed())
            held |= {ed.VK_CODES["F7"]}
            self.assertTrue(hk.pressed())

    def test_the_hotkey_thread_presses_still_count(self):
        with mock.patch.object(ed, "_key_is_down", lambda vk: False):
            hk = self.poller()
            hk.mode = "hotkey"
            hk.q.put(time.time())
            self.assertTrue(hk.pressed())
            self.assertFalse(hk.pressed())


# ------------------------------------------------------------------------------------------------ demo names
class DemoNamesTest(unittest.TestCase):
    def test_the_demo_shows_route_names_not_numbers(self):
        blob = json.dumps([ed._demo_private(), ed._demo_private(crew="lead"), ed._demo_private(crew=False),
                           ed._demo_card("Max", 1, 1, "Local", []), list(ed._career_demo_steps("Max"))], ensure_ascii=False)
        self.assertEqual(re.findall(r"[A-Za-z]+ #\d{3,}", blob), [])
        self.assertIn("Adenau Bergab", blob)
        self.assertIn("TIMEATTACK:8122", blob)                       # the route codes stay what the server uses

    def test_sponsor_reasons_in_the_demo(self):
        d = ed.menu_data(ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", []), ed._demo_private(), now=1000.0, token=True)
        offers = d["sponsor"]["offers"]
        self.assertEqual(offers.get("nightshift"), (False, "Opens Monday 21 Dec"))
        self.assertEqual(offers.get("torque"), (False, "From rank Local: 230/300 XP"))


# ------------------------------------------------------------------------------------------------ Tk, hidden
class FakeCareerNet:
    def __init__(self, card):
        self.state = (1, card, 1000.0, "ok", "")

    def snapshot(self):
        return self.state


class TkTest(unittest.TestCase):
    def setUp(self):
        self.root = tk_root()
        self.hidden = Hidden().__enter__()
        self.addCleanup(self.hidden.__exit__)

    def menu(self, screen=(1920, 1080)):
        career = type("Career", (), {})()
        career.net = FakeCareerNet(ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", []))
        mode = ed.MenuMode(ed.menu_defaults(ed.career_defaults({"driver_name": "Chilled DVS"})), career,
                           net=ed._DemoMenuNet(True), hotkey=ed._NoHotkey(),
                           ui=lambda m: ed.MenuUI(m, self.root, screen=screen), demo=True)
        mode.ui = mode._ui()
        mode.ui._build()
        mode.state = "menu"
        return mode

    def texts(self, cv):
        return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]

    def test_hud_bar_draws_every_pill_inside_its_band(self):
        c = ed.menu_defaults({"driver_name": "Chilled DVS"})
        hb = ed.HudBar(self.root, c, screen=(1920, 1080))
        self.addCleanup(hb.close)
        career, _, _ = demo_career_hud()
        hb.set_drift(True, 8240, 1.4, 12450)
        hb.set_career(career)
        hb.set_drag({"pill": {"head": "DRAG", "hcol": "#00e0ff", "text": "armed · launch when you want", "tcol": "#ddd",
                              "lights": [True, True, True, False, False]},
                     "toasts": [("CHALLENGE from Rival Racer · 1/4 mile · F9 accept · F10 decline (25 s)", "#ffd24a")]})
        hb.draw()
        t = self.texts(hb.cv)
        for want in ("8,240", "x1.4", "€5,150", "P2/9", "Next", "Finish Adenau Bergab", "0/3", "DRAG"):
            self.assertIn(want, t)
        self.assertEqual(len(hb.boxes), 4)
        band = hb.band()
        self.assertEqual(band, (480, 0, 960, 150))
        for x, y, w, h in hb.boxes:
            self.assertTrue(band[0] <= x and x + w <= band[0] + band[2] and 0 <= y and y + h <= band[3], (x, y, w, h))
        self.assertLessEqual(hb.boxes[1][2], 420)                       # the Next pill: at most ~420 px at 1080p
        c["hud_pos"] = "bottom"                                          # F7 > Settings > HUD position: bottom
        hb.restyle()
        hb.draw()
        self.assertEqual(hb.band(), (480, 930, 960, 150))
        self.assertGreater(hb.boxes[0][1], hb.boxes[1][1])               # main pill nearest the bottom edge

    def test_hud_bar_stays_empty_while_the_menu_is_open_and_off_the_roleplay_overlay(self):
        c = ed.menu_defaults({"driver_name": "Chilled DVS"})
        hb = ed.HudBar(self.root, c, screen=(1920, 1080))
        self.addCleanup(hb.close)
        career, _, _ = demo_career_hud()
        hb.set_drift(False, 0, 1.0, 12450)
        hb.set_career(career)
        open_menu = {"on": True}
        hb.hide_when = lambda: open_menu["on"]
        hb.draw()
        self.assertEqual(hb.cv.find_all(), ())
        open_menu["on"] = False
        hb.draw()
        self.assertGreater(len(hb.cv.find_all()), 5)
        main = hb.boxes[0]
        hb.rp_rect = lambda: (main[0] - 50, 20, 300, 200)                 # a player dragged the overlay onto the bar
        hb.restyle()
        self.assertEqual(hb.pos, "bottom")
        hb.rp_rect = lambda: (40, 40, 600, 500)                          # in its corner: the player's pick again
        hb.restyle()
        self.assertEqual(hb.pos, "top")
        hb.rp_rect = lambda: "junk"
        hb.restyle()
        self.assertEqual(hb.pos, "top")

    def test_the_edge_is_judged_by_the_most_the_pills_can_cover_so_it_never_jumps(self):
        c = ed.menu_defaults({"driver_name": "Chilled DVS"})
        hb = ed.HudBar(self.root, c, screen=(1920, 1080))
        self.addCleanup(hb.close)
        self.assertEqual(hb.envelope("top"), (680, 10, 560, 134))
        self.assertEqual(hb.envelope("bottom"), (680, 1080 - 10 - 134, 560, 134))
        career, _, _ = demo_career_hud()
        hb.set_career(career)
        hb.rp_rect = lambda: (1200, 60, 400, 300)                        # only a wide toast would reach it
        hb.restyle()
        self.assertEqual(hb.pos, "bottom")
        hb.set_career(dict(career, toasts=[("+€650  +20 XP  finish + new route", ed.C_PAY)]))
        hb.restyle()
        self.assertEqual(hb.pos, "bottom")                               # same with or without the toast
        hb.rp_rect = lambda: (1250, 40, 600, 500)                        # the default corner on a 1080p screen
        hb.restyle()
        self.assertEqual(hb.pos, "top")

    def test_hud_for_shares_one_bar_per_root_and_the_old_parts_feed_it(self):
        import tkinter as tk
        top = tk.Toplevel(self.root)                                     # a root of its own for this test
        top.withdraw()
        self.addCleanup(top.destroy)
        c = ed.menu_defaults(ed.career_defaults({"driver_name": "Chilled DVS"}))
        a = ed.hud_for(top, c)
        self.addCleanup(a.close)
        self.assertIs(ed.hud_for(top, c), a)
        self.assertIs(ed.CareerHUD(top, c).ov, a)
        drag = ed.DragMode(dict(c, drag_window=False), top, net=FakeDragNet())
        self.assertIs(drag.ui.ov, a)
        with contextlib.redirect_stdout(io.StringIO()):
            drag.tick(0.0, time.time(), 900)
        self.assertEqual(a.drag, {"pill": None, "toasts": []})
        ov = {"root": top, "hud": a}
        ed.wire_hud(ov, drag, None, None, type("RP", (), {"hud_rect": lambda self: (1, 2, 3, 4)})())
        self.assertEqual(a.rp_rect(), (1, 2, 3, 4))

    def test_sponsor_cards_show_the_reason_over_a_grey_sign_button(self):
        mode = self.menu()
        mode.go("club:sponsors")
        mode._data_key = None
        mode.ui.render()
        cv = mode.ui.cv
        t = self.texts(cv)
        for why in ("Opens Monday 21 Dec", "From rank Local: 230/300 XP", "end your deal with Ridgeline Tyres first"):
            self.assertIn(why, t)
        signs = [i for i in cv.find_all() if cv.type(i) == "text" and cv.itemcget(i, "text") == "SIGN FOR THIS WEEK"]
        live = [i for i in signs if any(cv.tag_bind(tag) for tag in cv.gettags(i) if tag.startswith("t"))]
        self.assertEqual((len(signs), len(live)), (5, 2))                # 6 sponsors: yours, 3 refused (grey), 2 open
        for why in ("Opens Monday 21 Dec", "From rank Local: 230/300 XP"):
            wi = next(i for i in cv.find_all() if cv.type(i) == "text" and cv.itemcget(i, "text") == why)
            wx, wy = cv.coords(wi)
            below = [i for i in signs if 0 < cv.coords(i)[0] - wx < 200 and 0 < cv.coords(i)[1] - wy < 40]
            self.assertEqual(len(below), 1, why)                         # right above its own button...
            self.assertNotIn(below[0], live)                             # ...which does nothing

    def test_settings_page_has_the_hud_position_and_drag_timer_rows(self):
        mode = self.menu()
        mode.go("settings")
        mode._data_key = None
        mode.ui.render()
        t = self.texts(mode.ui.cv)
        for want in ("HUD position", "Drag timer", "TOP", "BOTTOM", "AUTO", "OFF"):
            self.assertIn(want, t)
        self.assertNotIn("Career strip on screen", t)
        self.assertFalse(any("could not be drawn" in x for x in t))

    def test_the_small_card_keeps_off_the_roleplay_overlay(self):
        mode = self.menu(screen=(1920, 1080))
        mode.close()
        rp = (1920 - 540, 40, 500, 540)
        mode.rp_mode = type("RP", (), {"hud_rect": lambda self: rp})()
        mode.open_peek()
        geo = mode.ui._peek_geo
        w, h, x, y = (int(v) for v in re.match(r"(\d+)x(\d+)\+(\d+)\+(\d+)", geo).groups())
        self.assertFalse(ed._rects_meet((x, y, w, h), rp), geo)
        self.assertFalse(ed._rects_meet((x, y, w, h), ed.hud_band(1920, 1080, 1.0)), geo)
        mode.rp_mode = None                                              # roleplay gone: back to the 5.0 spot
        mode.peek_at = 0.0
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(time.time(), 80.0)
        w, h, x, y = (int(v) for v in re.match(r"(\d+)x(\d+)\+(\d+)\+(\d+)", mode.ui._peek_geo).groups())
        self.assertEqual((x, y), (1920 - w - 40, 290))
        mode.close()


if __name__ == "__main__":
    unittest.main()
