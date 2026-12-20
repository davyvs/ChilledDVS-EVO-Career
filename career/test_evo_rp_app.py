"""EVO Roleplay 6.0 in the drift & career app (evo_rp_app.py + the hooks in evo_drift.py), 2026-12-20.

Telemetry parsing, the position feed (token only in the header, https only, every answer), the pos body against the
website's own shape rules, every roleplay action against evo_actions.validate_user, a whole delivery, cameras and
fines, the GAME's own tank (FuelWatch: a refill in the game is charged as rp_fuel, a car change never), map cells given back,
the voice (nothing started while it is off), every F7 > Roleplay page and the HUD drawn into hidden Tk windows,
roleplay off = the 5.2 menu and run_live, a broken roleplay never stops the scorer, the headless --rp-demo, the
world loader (app folder, cached download, download). No game, no network (urlopen fails the test), no process
started (Popen fails the test), no Tk window on screen.
Run (from this folder): python test_evo_rp_app.py [-v]"""
import calendar
import contextlib
import gzip
import io
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_drift as ed          # noqa: E402
import evo_rp as R              # noqa: E402
import evo_rp_app as A          # noqa: E402
import evo_world as W           # noqa: E402
try:
    import evo_actions as EA    # noqa: E402
except ImportError:             # an app-only folder: the action shape tests skip
    EA = None

TOKEN = "0123456789abcdef" * 4
POS_URL = "https://chilleddvs.com/api/evo-app/pos"
POLICE_URL = "https://chilleddvs.com/api/evo-app/police"
T0 = float(calendar.timegm((2026, 12, 20, 11, 0, 0)))      # 12:00 in Brussels: day fares open
DAY = "2026-12-20"
JOB_KIND_RE = re.compile(r"^[a-z_]{1,16}$")                 # server.py _EVO_RP_JOB_KIND
JOB_STAGE_RE = re.compile(r"^[A-Za-z0-9_ \-]{0,24}$")       # server.py _EVO_RP_JOB_STAGE
CELL_RE = re.compile(r"^-?\d{1,6}:-?\d{1,6}$")              # evo_actions.CELL_RE
SID_RE = re.compile(r"7656119\d{10}")

_real_urlopen = urllib.request.urlopen
_real_popen = subprocess.Popen
NET_CALLS, PROCS = [], []


def _no_network(*a, **kw):
    NET_CALLS.append(a)
    raise AssertionError("a test tried to use the real network")


def _no_process(*a, **kw):
    PROCS.append(a)
    raise AssertionError("a test tried to start a process")


_TK = []


def tk_root():
    if not _TK:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        _TK.append(root)
    return _TK[0]


_HOME = {}


def setUpModule():
    urllib.request.urlopen = _no_network
    subprocess.Popen = _no_process
    # 2026-12-20 (6.1 r3, ZC-06): the roleplay files live in host.APP_HOME: a temp folder here, never %LOCALAPPDATA%
    if "patch" not in _HOME:
        _HOME["dir"] = tempfile.TemporaryDirectory()
        _HOME["patch"] = mock.patch.object(ed, "APP_HOME", os.path.join(_HOME["dir"].name, "EVO-App"))
        _HOME["patch"].start()


def tearDownModule():
    urllib.request.urlopen = _real_urlopen
    subprocess.Popen = _real_popen
    while _TK:
        _TK.pop().destroy()
    if "patch" in _HOME:
        _HOME.pop("patch").stop()
        _HOME.pop("dir").cleanup()


_WORLD = []


def world():
    """The made-up demo village (3 roads, 2 places, a fuel station, a bakery, a hotel, one camera on the main road)."""
    if not _WORLD:
        _WORLD.append(A.demo_world(os.path.join(HERE, "no-such-folder")))
    return _WORLD[0]


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def cfg(**kw):
    return A.rp_defaults(dict({"roleplay": True}, **kw), ed)


def sample(t, x, z, kmh=0.0, h=0.0, fuel=50.0, frac=0.5, car="Test Car"):
    return {"t": t, "x": x, "y": 400.0, "z": z, "kmh": kmh, "h": h, "fuel_l": fuel, "fuel_frac": frac, "car": car,
            "driver": "Max"}


def make_core(act=True, with_world=True, clock=None, state_path=None, voice=None):
    clock = clock or Clock()
    sent = []

    def act_fn(action, params, label):
        sent.append((action, dict(params), label))
        return "cid%d" % len(sent)

    core = A.RPCore(cfg(), act=act_fn if act else None, clock=clock, state_path=state_path, voice=voice,
                    bg=lambda fn: fn())
    core.net = {"status": "ok" if act else "signed_out", "error": ""}
    if with_world:
        w, counted, src = world()
        core.set_world(w, counted, src)
    core.driver_key = ""
    return core, sent, clock


class Feeder:
    """Feeds RPCore a car that drives straight lines at kmh (0.5 s samples) and stops."""

    def __init__(self, core, clock, x, z, fuel=50.0):
        self.core, self.clock, self.x, self.z, self.fuel = core, clock, x, z, fuel
        self.h = 0.0
        core.feed(sample(clock.t, x, z, 0.0, 0.0, fuel), True)

    def to(self, tx, tz, kmh=40.0, burn=0.0):
        d = math.hypot(tx - self.x, tz - self.z)
        n = max(1, int(math.ceil(d / (kmh / 3.6 * 0.5))))
        h = math.atan2(tz - self.z, tx - self.x)
        x0, z0 = self.x, self.z
        for i in range(1, n + 1):
            self.clock.t += 0.5
            self.fuel = max(0.0, self.fuel - burn)
            self.core.feed(sample(self.clock.t, x0 + (tx - x0) * i / n, z0 + (tz - z0) * i / n, kmh, h, self.fuel), True)
        self.x, self.z, self.h = tx, tz, h

    def path(self, pts, kmh=40.0, burn=0.0):
        for p in pts:
            self.to(p[0], p[1], kmh, burn)

    def stop(self, secs=4.0):
        for _ in range(int(secs / 0.5)):
            self.clock.t += 0.5
            self.core.feed(sample(self.clock.t, self.x, self.z, 0.0, self.h, self.fuel), True)

    def fill(self, litres, rate=2.0):
        """The game's pump: the tank rises by rate L per 0.5 s while the car stands, then 5 s of nothing."""
        goal = self.fuel + litres
        while self.fuel < goal - 1e-9:
            self.clock.t += 0.5
            self.fuel = min(goal, self.fuel + rate)
            self.core.feed(sample(self.clock.t, self.x, self.z, 0.0, self.h, self.fuel), True)
        self.stop(5.0)


def fill(core, clock, f, frm, to, step=0.5):
    """The game fills the tank where the Feeder's car stands (frm -> to litres, 0.25 s samples), then it settles."""
    lit = frm
    while lit < to - 1e-9:
        lit = min(to, lit + step)
        clock.t += 0.25
        core.feed(sample(clock.t, f.x, f.z, 0.0, f.h, lit, 0.5), True)
    for _ in range(16):
        clock.t += 0.25
        core.feed(sample(clock.t, f.x, f.z, 0.0, f.h, lit, 0.5), True)
    f.fuel = lit


# ---------------------------------------------------------------------------------------------------- telemetry
def physics_bytes(pos=(100.0, 5.0, 200.0), kmh=72.0, vel=(0.0, 0.0, 20.0), h_game=0.0, fuel=40.0, pid=1):
    b = bytearray(A.P_SIZE)
    struct.pack_into("<i", b, 0, pid)
    struct.pack_into("<f", b, A.P_FUEL, fuel)
    struct.pack_into("<f", b, A.P_SPEED, kmh)
    struct.pack_into("<3f", b, A.P_VEL, *vel)
    struct.pack_into("<f", b, A.P_HEADING, h_game)
    for i, off in enumerate(A.P_CONTACTS):           # 4 contacts around pos: their mean is pos
        dx, dz = ((-1, -2), (1, -2), (-1, 2), (1, 2))[i]
        struct.pack_into("<3f", b, off, pos[0] + dx, pos[1], pos[2] + dz)
    return bytes(b)


def graphics_bytes(fuel=30.0, frac=0.5, car="Porsche 911 GT3", driver="Max", pos=(101.0, 5.0, 201.0)):
    b = bytearray(A.G_SIZE)
    struct.pack_into("<f", b, A.G_FUEL_L, fuel)
    struct.pack_into("<f", b, A.G_FUEL_FRAC, frac)
    b[A.G_DRIVER:A.G_DRIVER + len(driver)] = driver.encode()
    b[A.G_CAR:A.G_CAR + len(car)] = car.encode()
    struct.pack_into("<3f", b, A.G_POS, *pos)
    return bytes(b)


class TelemetryTest(unittest.TestCase):
    def test_position_is_the_mean_of_the_four_contacts(self):
        p = A.parse_physics(physics_bytes())
        self.assertEqual([round(v, 3) for v in p["pos"]], [100.0, 5.0, 200.0])
        self.assertAlmostEqual(p["kmh"], 72.0, 3)

    def test_heading_from_velocity_when_moving_else_from_the_game(self):
        s = A.make_sample(1.0, A.parse_physics(physics_bytes(vel=(0.0, 0.0, 20.0))))
        self.assertAlmostEqual(s["h"], math.pi / 2, 5)                    # moving south (+z)
        s = A.make_sample(1.0, A.parse_physics(physics_bytes(kmh=0.0, vel=(0, 0, 0), h_game=0.3)))
        self.assertAlmostEqual(s["h"], W.heading_from_game(0.3), 5)

    def test_graphics_fuel_pair_and_names_win(self):
        s = A.make_sample(1.0, A.parse_physics(physics_bytes(fuel=40.0)), A.parse_graphics(graphics_bytes()))
        self.assertEqual((s["fuel_l"], s["fuel_frac"], s["car"], s["driver"]), (30.0, 0.5, "Porsche 911 GT3", "Max"))
        s = A.make_sample(1.0, A.parse_physics(physics_bytes(fuel=40.0)))
        self.assertEqual((s["fuel_l"], s["fuel_frac"]), (40.0, None))

    def test_no_position_no_sample_and_the_graphics_fallback(self):
        zero = A.parse_physics(bytes(A.P_SIZE))
        self.assertIsNone(zero["pos"])
        self.assertIsNone(A.make_sample(1.0, zero))
        s = A.make_sample(1.0, zero, A.parse_graphics(graphics_bytes()))
        self.assertEqual((round(s["x"]), round(s["z"])), (101, 201))
        junk = A.parse_physics(b"\xff" * A.P_SIZE)                      # NaNs everywhere: nothing, no exception
        self.assertIsNone(A.make_sample(1.0, junk))

    def test_live_only_while_the_packet_id_moves(self):
        class View:
            def __init__(self):
                self.pid = 0

            def read(self, n):
                return physics_bytes(pid=self.pid)[:n]

        v = View()
        tel = A.Telemetry(v, None)
        s, live = tel.read(100.0)
        self.assertIsNotNone(s)
        self.assertFalse(live)
        v.pid = 1
        self.assertTrue(tel.read(101.0)[1])
        self.assertTrue(tel.read(120.0)[1])
        self.assertFalse(tel.read(140.0)[1])                             # paused / menu: not live after 30 s


# ---------------------------------------------------------------------------------------------------- RPNet
class Web:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, req, timeout=None):
        self.calls.append({"url": req.full_url, "headers": dict(req.header_items()), "data": req.data})
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        status, body, headers = a
        raw = json.dumps(body).encode() if body is not None else b""
        if status != 200:
            raise urllib.error.HTTPError(req.full_url, status, "x", headers or {}, io.BytesIO(raw))
        return Resp(raw)


class Resp:
    def __init__(self, raw):
        self.raw, self.status = raw, 200

    def read(self, n=-1):
        return self.raw if n is None or n < 0 else self.raw[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def pos_ok(**me):
    return {"ok": True, "server_time": int(T0), "cells_taken": 0, "live": [], "me": dict({"name": "Max", "known": True}, **me)}


class RPNetTest(unittest.TestCase):
    def _net(self, answers, token=TOKEN, pos_url=POS_URL, police_url=POLICE_URL, clock=None):
        web = Web(answers)
        net = A.RPNet(pos_url, police_url, token, ed, clock=clock or Clock(), opener=web)
        return net, web

    def test_the_token_goes_only_in_the_header(self):
        net, web = self._net([(200, pos_ok(), None)])
        self.assertTrue(net.signed)
        net.do_pos({"x": 1.0, "z": 2.0, "v": 0.0}, [], False)
        call = web.calls[0]
        self.assertEqual(call["url"], POS_URL)
        self.assertEqual(call["headers"].get("X-evo-token"), TOKEN)
        self.assertNotIn(TOKEN, call["url"] + call["data"].decode())
        self.assertNotIn(TOKEN, repr(net))
        self.assertEqual(net.status, "ok")

    def test_no_https_no_token_no_thread(self):
        before = threading.active_count()
        net, web = self._net([], pos_url="http://chilleddvs.com/api/evo-app/pos")
        net.start()
        self.assertFalse(net.signed)
        self.assertIn("https", net.why_off)
        self.assertFalse(net.due(1e12))
        self.assertFalse(net.bust("TurboTim"))
        self.assertEqual(threading.active_count(), before)
        net, _ = self._net([], token="")
        self.assertEqual((net.signed, net.status, net.why_off), (False, "signed_out", ""))
        net, _ = self._net([], token="x" * 129)                           # longer than any drag token: not sent
        self.assertFalse(net.signed)

    def test_every_answer(self):
        clock = Clock(1000.0)
        cases = [((200, pos_ok(), None), True, "ok", A.POS_MOVING_S),
                 ((200, pos_ok(), None), False, "ok", A.POS_PARKED_S),
                 ((401, {"error": "bad key"}, None), True, "bad_key", 10 ** 9),
                 ((404, {"error": "off"}, None), True, "site_off", A.POS_SITE_OFF_S),
                 ((403, None, None), True, "site_off", A.POS_SITE_OFF_S),
                 ((429, {"error": "slow"}, {"Retry-After": "7"}), True, "slow", 7),
                 ((400, {"error": "bad cell id"}, None), True, "refused", A.POS_PARKED_S),
                 ((503, None, None), True, "busy", A.POS_RETRY_S[0]),
                 (urllib.error.URLError("down"), True, "offline", A.POS_RETRY_S[0])]
        for answer, moving, status, gap in cases:
            net, _ = self._net([answer], clock=clock)
            net.do_pos({"x": 1.0, "z": 2.0, "v": 0.0}, ["1:2"], moving)
            self.assertEqual(net.status, status, answer)
            self.assertAlmostEqual(net.next_at - clock.t, gap, 3, msg=str(answer))
            self.assertFalse(net.inflight)
            res = net.results()
            self.assertEqual(res[0][0], "pos")
            self.assertEqual(res[0][3], ["1:2"])
            self.assertNotIn(TOKEN, json.dumps([net.error, str(res)]))
        net, _ = self._net([], clock=clock)
        net.status = "bad_key"
        self.assertFalse(net.due(1e12))

    def test_offline_backs_off(self):
        clock = Clock(0.0)
        net, _ = self._net([urllib.error.URLError("x")] * 3, clock=clock)
        gaps = []
        for _ in range(3):
            net.do_pos({"x": 1.0, "z": 2.0}, [], True)
            gaps.append(net.next_at - clock.t)
        self.assertEqual(gaps, list(A.POS_RETRY_S[:3]))

    def test_bust_post(self):
        net, web = self._net([(200, {"ok": True, "item": {"status": "queued"}}, None)])
        net.do_bust({"op": "bust", "target": "TurboTim"})
        self.assertEqual(web.calls[0]["url"], POLICE_URL)
        self.assertEqual(json.loads(web.calls[0]["data"]), {"op": "bust", "target": "TurboTim"})
        self.assertEqual(net.results()[0][:2], ("bust", 200))


# ---------------------------------------------------------------------------------------------------- the rules glue
class PosBodyTest(unittest.TestCase):
    def test_body_has_the_websites_shape_and_stays_under_4_kb(self):
        core, _, clock = make_core()
        f = Feeder(core, clock, 0.0, 0.0)
        f.to(780.0, 0.0, kmh=40.0)
        core.cells.pending = ["%d:%d" % (-99999 + i, 99999 - i) for i in range(400)]     # the longest cell ids
        body, cells = core.pos_body(clock.t)
        raw = json.dumps(body)
        self.assertLessEqual(len(raw.encode()), A.POS_BODY_MAX)
        self.assertLessEqual(len(cells), A.CELLS_PER_POST)
        self.assertTrue(all(CELL_RE.match(c) for c in body["cells"]))
        self.assertEqual(len(core.cells.pending) + len(cells), 400)               # nothing lost: the rest waits
        for k in ("x", "z", "v"):
            self.assertIsInstance(body[k], float)
        self.assertTrue(0 <= body["v"] <= 600 and -math.pi - 0.01 <= body["h"] <= math.pi + 0.01)
        self.assertIs(body["show"], False)                                          # private unless the driver says so
        self.assertIs(body["duty"], False)
        self.assertEqual(body["wanted"], 0)
        self.assertIsNone(body["job"])
        self.assertFalse(SID_RE.search(raw))
        self.assertNotIn("token", raw)

    def test_job_part_and_show(self):
        core, _, clock = make_core()
        core.c["rp_show_on_map"] = True
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")       # 6.1: any delivery (job plan 2 stops)
        d = job["drops"][0]
        f = Feeder(core, clock, d["x"], d["z"])
        self.assertEqual(core.accept(job["id"], clock.t), (True, ""))
        f.to(d["x"], d["z"] - 50.0)
        body, _ = core.pos_body(clock.t)
        self.assertIs(body["show"], True)
        self.assertTrue(JOB_KIND_RE.match(body["job"]["kind"]))
        self.assertTrue(JOB_STAGE_RE.match(body["job"]["stage"]))
        self.assertEqual(len(body["job"]["to"]), 2)
        self.assertEqual(body["job"]["id"], job["id"])                              # the website's odometer of the job

    def test_nothing_without_the_game(self):
        core, _, clock = make_core()
        self.assertEqual(core.pos_body(clock.t), (None, []))
        core.feed(sample(clock.t, 1.0, 1.0), False)                                 # a sample, but the game is paused
        self.assertEqual(core.pos_body(clock.t), (None, []))

    def test_cells_back_after_a_failed_post_dropped_after_a_400(self):
        core, _, clock = make_core()
        core.on_pos(None, None, ["1:1", "2:2"])
        self.assertEqual(core.cells.pending[:2], ["1:1", "2:2"])
        core.cells.pending = []
        core.on_pos(429, None, ["3:3"])
        self.assertEqual(core.cells.pending, ["3:3"])
        core.cells.pending = []
        core.on_pos(400, {"error": "bad cell id"}, ["4:4"])
        self.assertEqual(core.cells.pending, [])
        core.on_pos(200, pos_ok(driver_key="00ff00ff00ff00ff", wanted_stars=2), ["5:5"])
        self.assertEqual(core.cells.pending, [])
        self.assertEqual(core.driver_key, "00ff00ff00ff00ff")
        core.on_pos(200, pos_ok(driver_key="<script>"), [])                         # junk: keeps the good one
        self.assertEqual(core.driver_key, "00ff00ff00ff00ff")

    def test_squares_the_website_did_not_take_are_not_kept(self):
        """Review 20/12 (finding 7): refused (cells_refused), out of shape (400) or too old to send (CELL_FRESH_S)
        squares leave the app's own map too, so they are driven and sent again instead of being lost."""
        core, _, clock = make_core()
        core.cells.mine |= {"1:1", "2:2", "3:3", "4:4"}
        core.on_pos(200, dict(pos_ok(), cells_refused=["2:2", "9:9"]), ["1:1", "2:2"])
        self.assertIn("1:1", core.cells.mine)
        self.assertNotIn("2:2", core.cells.mine)
        core.on_pos(400, {"error": "bad cell id"}, ["3:3"])
        self.assertNotIn("3:3", core.cells.mine)
        self.assertIn("4:4", core.cells.mine)
        f = Feeder(core, clock, 0.0, 0.0)
        f.to(300.0, 0.0, kmh=40.0)
        waiting = set(core.cells.pending)
        self.assertTrue(waiting)
        clock.t += A.CELL_FRESH_S + 5                                               # offline for a minute
        body, cells = core.pos_body(clock.t)
        self.assertEqual((cells, core.cells.pending), ([], []))
        self.assertFalse(waiting & core.cells.mine)
        f.to(300.0, 50.0, kmh=40.0)                                                 # fresh ones go out
        body, cells = core.pos_body(clock.t)
        self.assertTrue(cells)

    def test_wanted_is_the_apps_own_or_the_careers(self):
        """Review 20/12 (finding 4): the stars the website echoes never come back into the app's own number (they
        would never fade); fines before the career's last bust do not count."""
        core, _, clock = make_core()
        core.on_pos(200, pos_ok(wanted_stars=3), [])
        self.assertEqual((core.wanted(clock.t), core.own_wanted(clock.t)), (0, 0))
        core._fine({"cam_id": "C1", "kind": "fixed", "speed": 95.4, "limit": 50, "over": 45}, clock.t)
        self.assertEqual(core.fines[-1]["speed"], 95.4)                              # the camera's decimal goes out
        self.assertEqual(core.own_wanted(clock.t), 2)
        core.mine = {"police": {"busted_last": int(clock.t) + 1}}
        self.assertEqual(core.own_wanted(clock.t + 2), 0)                            # busted after that fine
        core.mine = {"wanted_stars": 1, "police": {"busted_last": int(clock.t) + 1}}
        self.assertEqual(core.wanted(clock.t + 2), 1)                                # the career's own stars

    def test_map_percent_is_the_careers_when_signed_in(self):
        core, _, _ = make_core()
        self.assertEqual(core.map_pct(), core.cells.pct())
        core.mine = {"map": {"pct": 12.5}}
        self.assertEqual(core.map_pct(), 12.5)


@unittest.skipIf(EA is None, "evo_actions.py is not in this folder")
class ActionShapeTest(unittest.TestCase):
    """Every action the app sends passes the website's own check (evo_actions.validate_user)."""

    def test_a_whole_delivery(self):
        core, sent, clock = make_core()
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery" and len(j["drops"]) == 1)
        pk, d = job["pickup"], job["drops"][0]                      # 6.1: driven along the roads (job plan 2 stops)
        to_pick = [tuple(p) for p in core.world.route((d["x"], d["z"]), (pk["x"], pk["z"])).points]
        f = Feeder(core, clock, d["x"], d["z"])
        self.assertEqual(core.accept(job["id"], clock.t), (True, ""))
        self.assertEqual(core.target()["kind"], "job")
        (ax, az), (bx, bz) = to_pick[0], to_pick[1]
        u = 20.0 / max(1.0, math.hypot(bx - ax, bz - az))
        f.to(ax + (bx - ax) * u, az + (bz - az) * u)
        self.assertIsNotNone(core.route)                                            # routed to the pickup
        f.path(to_pick[1:] + [(pk["x"], pk["z"])])
        f.stop()
        self.assertEqual(core.run.stage(), "drop 1 of 1")
        f.path([tuple(p) for p in core.world.route((pk["x"], pk["z"]), (d["x"], d["z"])).points[1:]] + [(d["x"], d["z"])])
        f.stop()
        self.assertIsNone(core.run)
        self.assertEqual(core.last_job[1]["status"], "done")
        action, params, label = sent[-1]
        self.assertEqual(action, "rp_job")
        self.assertEqual(EA.validate_user(action, params)[1]["job_id"], job["id"])
        self.assertIn(job["id"], core.done_today())
        self.assertEqual(core.accept(job["id"], clock.t)[0], False)                # once a day
        self.assertEqual(core.pending["cid%d" % len(sent)]["kind"], "job")

    def test_a_refused_sign_in_still_sends_what_was_driven(self):
        # 6.1 r3 follow-up (re-check): the position feed usually sees the 401 first (core.net bad_key). What was already
        # driven still goes to the menu's outbox, which holds it for the next sign-in of the same driver (D8g): a job,
        # the licence course, a speed camera and a refill alike (a refused token never makes fines or fuel free). New
        # work is not handed out while refused.
        refused = {"status": "bad_key", "error": "the website refused this PC's sign-in"}
        core, sent, clock = make_core()
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery" and len(j["drops"]) == 1)
        pk, d = job["pickup"], job["drops"][0]
        to_pick = [tuple(p) for p in core.world.route((d["x"], d["z"]), (pk["x"], pk["z"])).points]
        f = Feeder(core, clock, d["x"], d["z"])
        self.assertEqual(core.accept(job["id"], clock.t), (True, ""))
        (ax, az), (bx, bz) = to_pick[0], to_pick[1]
        u = 20.0 / max(1.0, math.hypot(bx - ax, bz - az))
        f.to(ax + (bx - ax) * u, az + (bz - az) * u)
        f.path(to_pick[1:] + [(pk["x"], pk["z"])])
        f.stop()
        self.assertEqual(core.run.stage(), "drop 1 of 1")
        core.net = dict(refused)                                                    # the feed's own 401
        self.assertFalse(core.can_send())                                           # no new work while refused
        self.assertTrue(core.can_claim())
        core.toasts.clear()
        f.path([tuple(p) for p in core.world.route((pk["x"], pk["z"]), (d["x"], d["z"])).points[1:]] + [(d["x"], d["z"])])
        f.stop()
        self.assertIsNone(core.run)
        jobs = [s for s in sent if s[0] == "rp_job"]
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0][1]["job_id"], job["id"])
        done = [t[1] for t in core.toasts if t[1].startswith("Job done")]
        self.assertEqual(len(done), 1)
        self.assertTrue(done[0].endswith("(held: sign in again, F7 > Settings)"), done[0])
        self.assertIn("cid%d" % (sent.index(jobs[0]) + 1), core.pending)            # waits for the answer
        core, sent, clock = make_core()                                             # a camera and a refill
        core.net = dict(refused)
        f = Feeder(core, clock, 300.0, 0.0)
        f.to(700.0, 0.0, kmh=90.0)                                                  # the camera at x 600, limit 50
        self.assertEqual(len([s for s in sent if s[0] == "rp_fine"]), 1)
        self.assertTrue(core.fines[-1]["sent"])
        f.to(410.0, 2.0, kmh=40.0)
        f.stop(1.0)
        fill(core, clock, f, 50.0, 70.0)
        self.assertEqual(len([s for s in sent if s[0] == "rp_fuel"]), 1)
        self.assertEqual((core.refuels[-1]["practice"], core.refuels[-1]["sent"]), (False, True))
        self.assertTrue(any("Refuelled" in t[1] and t[1].endswith("(held: sign in again, F7 > Settings)")
                            for t in core.toasts), core.toasts)
        core.net = {"status": "ok", "error": ""}                                    # the course: started signed in
        self.assertEqual(core.start_course(clock.t), (True, ""))
        co = core.course
        f.to(co["checkpoints"][0][0], co["checkpoints"][0][1], kmh=40)
        core.net = dict(refused)                                                    # refused on the way
        for cp in co["checkpoints"][1:]:
            f.to(cp[0], cp[1], kmh=40)
        self.assertEqual(len([s for s in sent if s[0] == "rp_course"]), 1, core.toasts)
        self.assertTrue(any(t[1].startswith("Course finished: the career checks it") and t[1].endswith(
            "(held: sign in again, F7 > Settings)") for t in core.toasts), core.toasts)
        core, sent, clock = make_core()                                             # the website's roleplay off: practice
        core.net = {"status": "site_off", "error": ""}
        f = Feeder(core, clock, 300.0, 0.0)
        f.to(700.0, 0.0, kmh=90.0)
        self.assertEqual(sent, [])
        self.assertFalse(core.can_claim())

    def test_fine_refuel_course(self):
        core, sent, clock = make_core()
        f = Feeder(core, clock, 300.0, 0.0)
        f.to(700.0, 0.0, kmh=90.0)                                                  # the camera at x 600, limit 50
        fines = [s for s in sent if s[0] == "rp_fine"]
        self.assertEqual(len(fines), 1)
        self.assertEqual(EA.validate_user("rp_fine", fines[0][1])[1]["cam_id"], "C0")
        f.to(410.0, 2.0, kmh=40.0)                                                  # the game's pump (station F1)
        f.stop(1.0)
        fill(core, clock, f, 50.0, 70.0)                                            # the GAME's tank +20 L
        fuel = [s for s in sent if s[0] == "rp_fuel"]
        self.assertEqual(len(fuel), 1)
        self.assertEqual(EA.validate_user("rp_fuel", fuel[0][1])[1],
                         {"litres": 20.0, "at_station": True, "station_id": "F1", "x": 410.0, "z": 2.0})
        f.to(400.0, 600.0, kmh=40.0)                                                # nowhere near a station: charged too
        fill(core, clock, f, 70.0, 75.0)
        fuel = [s for s in sent if s[0] == "rp_fuel"]
        self.assertEqual(len(fuel), 2)
        self.assertEqual(EA.validate_user("rp_fuel", fuel[1][1])[1], {"litres": 5.0, "at_station": False, "x": 400.0, "z": 600.0})
        for i in range(10):                                                         # another car with a full tank: never
            clock.t += 0.5
            core.feed(sample(clock.t, f.x, f.z, 0.0, 0.0, 80.0, 0.9, car="Other Car"), True)
        self.assertEqual(len([s for s in sent if s[0] == "rp_fuel"]), 2)
        self.assertEqual([r["sent"] for r in core.refuels], [True, True])
        self.assertEqual(core.course_info()["village"], "Testdorf")
        self.assertEqual(core.start_course(clock.t), (True, ""))
        co = core.course
        f.to(co["checkpoints"][0][0], co["checkpoints"][0][1], kmh=40)
        for cp in co["checkpoints"][1:]:
            f.to(cp[0], cp[1], kmh=40)
        course = [s for s in sent if s[0] == "rp_course"]
        self.assertEqual(len(course), 1, core.toasts)
        self.assertEqual(EA.validate_user("rp_course", course[0][1])[0], "rp_course")
        self.assertIsNone(core.course_run)

    def test_fine_fuel_tow_course(self):
        core, sent, clock = make_core()
        f = Feeder(core, clock, 300.0, 0.0)
        f.to(700.0, 0.0, kmh=90.0)                                                  # the camera at x 600, limit 50
        fines = [s for s in sent if s[0] == "rp_fine"]
        self.assertEqual(len(fines), 1)
        self.assertEqual(EA.validate_user("rp_fine", fines[0][1])[1]["cam_id"], "C0")
        f.to(410.0, 2.0, kmh=40.0)
        f.stop(1.0)
        f.fill(20.0)                                                                # the game's pump at F1: +20 L
        fuel = [s for s in sent if s[0] == "rp_fuel"]
        self.assertEqual(len(fuel), 1, core.toasts)
        ok = EA.validate_user("rp_fuel", fuel[0][1])[1]
        self.assertEqual((ok["litres"], ok["at_station"], ok.get("station_id")), (20.0, True, "F1"))
        self.assertNotIn("rp_tow", EA.RP_ACTIONS)                                   # no tow (the owner 2026-12-20)
        self.assertEqual(core.course_info()["village"], "Testdorf")
        self.assertEqual(core.start_course(clock.t), (True, ""))
        co = core.course
        f.to(co["checkpoints"][0][0], co["checkpoints"][0][1], kmh=40)
        for cp in co["checkpoints"][1:]:
            f.to(cp[0], cp[1], kmh=40)
        course = [s for s in sent if s[0] == "rp_course"]
        self.assertEqual(len(course), 1, core.toasts)
        self.assertEqual(EA.validate_user("rp_course", course[0][1])[0], "rp_course")
        self.assertIsNone(core.course_run)


class CoreTest(unittest.TestCase):
    def test_practice_without_a_token_sends_nothing(self):
        core, sent, clock = make_core(act=False)
        f = Feeder(core, clock, 300.0, 0.0)
        f.to(700.0, 0.0, kmh=90.0)
        self.assertEqual(sent, [])
        self.assertEqual(len(core.fines), 1)
        self.assertFalse(core.fines[0]["sent"])
        self.assertEqual(core.status_line()[0], "warn")

    def test_website_rules_win_and_off_means_practice(self):
        core, sent, clock = make_core()
        me = {"known": True, "features": {"roleplay": {"enabled": True, "rules": {"enabled": True, "fuel": {"enabled": True, "price_per_l": 2.5}}}},
              "private": {"money": 5000, "xp": 400, "roleplay": {"licence": {"points": 9, "max": 12}, "wanted_stars": 1}}}
        core.update_me(me)
        self.assertEqual(core.rules_src, "website")
        self.assertTrue(core.on("fuel"))
        self.assertFalse(core.on("jobs"))                                           # the website did not switch jobs on
        self.assertEqual(core.rules["fuel"]["price_per_l"], 2.5)
        self.assertEqual(core.licence(), {"points": 9, "max": 12, "suspended": False, "src": "career"})
        self.assertEqual(core.wanted(), 1)
        self.assertEqual((core.money, core.xp), (5000, 400))
        self.assertTrue(core.can_send())
        core.update_me({"known": True, "features": {"roleplay": {"enabled": False}}, "private": {}})
        self.assertTrue(core.practice)
        self.assertFalse(core.can_send())
        self.assertTrue(core.on("jobs"))                                            # practice: every part, nothing sent

    def test_junk_from_the_network(self):
        for me in (None, [], "x", {"known": "yes"}, {"known": True, "features": [], "private": None},
                   {"known": True, "features": {"roleplay": "on"}, "private": {"roleplay": [1], "money": True}},
                   {"known": True, "features": {"roleplay": {"rules": {"enabled": "yes"}}}, "private": {"rp": {"licence": "x"}}}):
            core, _, _ = make_core()
            core.update_me(me)
            core.licence()
            core.wanted()
            self.assertIn(core.rules_src, ("app", "website"))
        core, _, _ = make_core()
        core.on_pos(200, {"ok": True, "live": "x", "wanted": [None, 3], "me": []}, [])
        core.on_bust(200, {"ok": True, "item": "x"}, "T")
        core.on_bust(None, None, "T")
        core.settle([None, {"cid": None}, "x"])

    def test_the_game_tank_low_fuel_and_jobs_stay_open(self):
        core, sent, clock = make_core()
        f = Feeder(core, clock, 0.0, 0.0, fuel=10.0)
        self.assertEqual(core.tank.capacity, 20.0)                                 # 10 L at 50 %
        f.to(400.0, 0.0, kmh=60.0, burn=0.5)                                        # the game burns it to 0
        self.assertEqual(core.tank.litres, 0.0)
        self.assertTrue(any("Low fuel" in t for _k, t in core.toasts))
        self.assertEqual(sent, [])                                                  # burning is never charged
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")
        self.assertTrue(core.accept(job["id"], clock.t)[0])                         # empty = the time limit decides

    def test_the_session_starts_with_the_nearest_open_job(self):
        core, sent, clock = make_core()
        f = Feeder(core, clock, 0.0, 0.0, fuel=40.0)
        core.refresh_board()
        core._drain()
        self.assertTrue(core.board)
        f.stop(10.0)
        self.assertFalse([t for _k, t in core.toasts if "open today" in t])           # not in the first seconds
        f.stop(15.0)
        got = [t for _k, t in core.toasts if "open today" in t]
        self.assertEqual(len(got), 1, got)
        self.assertRegex(got[0], r"^\d+ jobs? open today\. Nearest: .+, .+, about \d+\.\d km from you\. F7 > Drive > Jobs$")
        f.stop(60.0)
        self.assertEqual(len([t for _k, t in core.toasts if "open today" in t]), 1)    # once per app start
        core2, _, clock2 = make_core()
        core2.refresh_board()
        core2._drain()
        job = next(j for j in core2.board if j["kind"] == "delivery")
        self.assertTrue(core2.accept(job["id"], clock2.t)[0])
        Feeder(core2, clock2, 0.0, 0.0, fuel=40.0).stop(40.0)
        self.assertFalse([t for _k, t in core2.toasts if "open today" in t])          # never while a job runs

    def test_settle_a_refuel_is_only_the_bill(self):
        core, sent, clock = make_core()
        Feeder(core, clock, 0.0, 0.0, fuel=10.0)
        core.pending["a"] = {"kind": "fuel", "litres": 10.0, "at": clock.t, "action": "rp_fuel"}
        core.pending["b"] = {"kind": "fuel", "litres": 3.0, "at": clock.t, "action": "rp_fuel"}
        core.settle([{"cid": "a", "state": "queued"}, {"cid": "b", "state": "failed", "result": "fuel is not on"}])
        self.assertEqual(list(core.pending), ["a"])
        self.assertTrue(any("Refuel not charged: fuel is not on" in t for _k, t in core.toasts))
        core.settle([{"cid": "a", "state": "done", "result": "10.0 L for EUR19"}])
        self.assertEqual(core.tank.litres, 10.0)                                    # the game's tank: untouched
        self.assertTrue(any("Refuel charged: 10.0 L for EUR19" in t for _k, t in core.toasts))
        self.assertEqual(core.pending, {})

    def test_police_duty_needs_xp_and_a_clean_record(self):
        core, _, _ = make_core()
        self.assertFalse(core.set_duty(True)[0])                                   # 0 XP
        core.xp = 1000
        self.assertTrue(core.set_duty(True)[0])
        core.wanted_list = [{"name": "TurboTim", "d": 30, "v": 4, "stars": 2}, {"name": "Far", "d": 500, "v": 0, "stars": 1}]
        self.assertEqual([o["can"] for o in core.bust_targets()], [True, False])

    def test_a_camera_ahead_shows_its_own_limit(self):
        core, _, clock = make_core()                                                # E2E 20/12: the map often says more
        f = Feeder(core, clock, 100.0, 0.0)
        f.to(250.0, 0.0, kmh=40.0)                                                  # Hauptstrasse (70), camera 50 at x 600
        self.assertIsNone(core.cam_ahead)
        self.assertEqual(core.limit, 70)
        f.to(420.0, 0.0, kmh=40.0)                                                  # 180 m before it, driving at it
        self.assertEqual(core.cam_ahead["limit"], 50)
        self.assertEqual(core.limit, 50)

    def test_state_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rp_state.json")
            core, _, clock = make_core(state_path=path)
            f = Feeder(core, clock, 0.0, 0.0, fuel=30.0)
            f.to(390.0, 0.0, kmh=50.0, burn=0.05)
            core.make_group()
            core.save()
            with open(path, encoding="utf-8") as fh:
                raw = fh.read()
            self.assertFalse(SID_RE.search(raw))
            core2, _, _ = make_core(state_path=path, clock=clock)
            self.assertEqual(core2.group, core.group)
            self.assertTrue(core.cells.pending)
            # review 20/12: squares not sent before the close are too old for the website: not kept, driven again
            self.assertEqual(core2.cells.mine, core.cells.mine - set(core.cells.pending))
            self.assertEqual(core2.cells.pending, [])
            core.refuels.append({"t": clock.t, "litres": 12.5, "cost": 24, "at_station": True, "sent": True})
            core.save()
            core3, _, _ = make_core(state_path=path, clock=clock)
            self.assertEqual(core3.refuels, core.refuels)
            self.assertIsNone(core3.tank.litres)                                    # the game's tank: read again

    def test_gps_route_and_voice_lines(self):
        said = []

        class V:
            enabled = True
            failed = ""

            def say(self, text, key=None, every=0.0, now=None):
                said.append(text)
                return True

            def stop(self):
                pass

        core, _, clock = make_core(voice=V())
        f = Feeder(core, clock, 0.0, 0.0)
        hit = core.world.find("bakery", near=(0.0, 0.0))[0]                       # (395, 790): right at the junction
        self.assertTrue(core.set_gps(hit))
        f.to(10.0, 0.0)
        self.assertIsNotNone(core.route)
        f.path([(400.0, 0.0), (400.0, 770.0)], kmh=40.0)
        self.assertTrue([t for t in said if re.match(r"^In \d+ metres, turn right onto Ringweg\.$", t)], said)
        self.assertIn("Now turn right onto Ringweg.", said)
        f.to(hit["x"], hit["z"])
        self.assertIsNone(core.gps)                                                # arrived
        self.assertIn("You have arrived.", said)

    def test_the_tank_follows_the_game_and_empties(self):
        core, _, clock = make_core()
        f = Feeder(core, clock, 0.0, 0.0, fuel=10.0)
        self.assertEqual(core.tank.capacity, 20.0)                                 # 10 L at 50 %
        f.to(400.0, 0.0, kmh=60.0, burn=0.5)
        self.assertTrue(core.tank.empty)
        self.assertTrue(any("Out of fuel" in t for _k, t in core.toasts))
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")
        self.assertTrue(core.accept(job["id"], clock.t)[0])                         # empty: the time limit decides

    def test_game_tank_refill_is_sent_once_and_settles(self):
        core, sent, clock = make_core()
        f = Feeder(core, clock, 0.0, 0.0, fuel=10.0)
        f.fill(15.0)                                                                # far from F1: still paid
        fuel = [s for s in sent if s[0] == "rp_fuel"]
        self.assertEqual(len(fuel), 1)
        self.assertEqual((fuel[0][1]["litres"], fuel[0][1]["at_station"]), (15.0, False))
        self.assertTrue(core.refuels[-1]["sent"])
        cid = next(iter(core.pending))
        core.settle([{"cid": cid, "state": "done", "result": "15.0 L for EUR 29"}])
        self.assertEqual(core.pending, {})
        self.assertTrue(any("Refuel charged" in t for _k, t in core.toasts))
        for _ in range(10):                                                         # another car, fuller tank: never paid
            clock.t += 0.5
            core.feed(sample(clock.t, 0.0, 0.0, 0.0, 0.0, 60.0, 0.9, car="Other Car"), True)
        f.stop(5.0)                                                                 # and back: never paid either
        self.assertEqual(len([s for s in sent if s[0] == "rp_fuel"]), 1)

    def test_refill_practice_and_retry(self):
        core, sent, clock = make_core(act=False)                                    # not signed in: practice
        f = Feeder(core, clock, 0.0, 0.0, fuel=10.0)
        f.fill(5.0)
        f.stop(40.0)
        self.assertEqual(sent, [])
        self.assertTrue(core.refuels[-1]["practice"])
        core, sent, clock = make_core()
        real = core.act
        core.act = lambda *a: None                                                  # the queue did not take it
        f = Feeder(core, clock, 0.0, 0.0, fuel=10.0)
        f.fill(5.0)
        self.assertFalse(core.refuels[-1]["sent"])
        core.act = real
        f.stop(31.0)                                                                # sent again within 30 s
        self.assertTrue(core.refuels[-1]["sent"])
        self.assertEqual(len([s for s in sent if s[0] == "rp_fuel"]), 1)

    def test_job_rows_know_the_stops_and_the_km_from_the_car(self):
        core, _, clock = make_core()
        f = Feeder(core, clock, 0.0, 0.0)
        core.refresh_board()
        core._drain()
        self.assertTrue(core.board)
        job = core.board[0]
        line = A.job_stops_line(job)
        self.assertTrue(line.startswith("From " + job["pickup"]["label"]), line)
        self.assertIn(job["drops"][-1]["label"], line)
        self.assertEqual(A.job_stops_line({}), "")
        self.assertIsNone(core.pickup_km(job))
        core.refresh_pickups()
        core._drain()
        km = core.pickup_km(job)
        self.assertIsNotNone(km)
        straight = math.hypot(job["pickup"]["x"], job["pickup"]["z"]) / 1000.0
        self.assertGreaterEqual(km + 0.05, straight)                                   # a road is never shorter
        calls = []
        core.bg = lambda fn: calls.append(fn)
        core.refresh_pickups()                                                         # same spot: not again
        self.assertEqual(calls, [])
        f.to(600.0, 0.0, kmh=60.0)                                                     # 600 m on: again
        core.refresh_pickups()
        self.assertEqual(len(calls), 1)


# ---------------------------------------------------------------------------------------------------- voice
class FakePipe:
    def __init__(self, proc):
        self.proc, self.buf = proc, io.BytesIO()

    def write(self, b):
        return self.buf.write(b)

    def flush(self):
        pass

    def close(self):
        self.proc.closed = True

    def getvalue(self):
        return self.buf.getvalue()


class FakeProc:
    def __init__(self, *a, **kw):
        self.args, self.kw = a, kw
        self.stdin = FakePipe(self)
        self.closed = False

    def poll(self):
        return None

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


class VoiceTest(unittest.TestCase):
    def test_off_starts_nothing(self):
        calls = []
        before = threading.active_count()
        v = A.Voice(False, popen=lambda *a, **k: calls.append(a))
        self.assertFalse(v.say("Turn left"))
        v.stop()
        self.assertEqual(calls, [])
        self.assertEqual(threading.active_count(), before)
        self.assertIsNone(v.proc)

    def test_on_one_hidden_child_fed_through_stdin(self):
        procs = []

        def popen(*a, **kw):
            procs.append(FakeProc(*a, **kw))
            return procs[-1]

        v = A.Voice(True, popen=popen)
        with mock.patch.object(A.os, "name", "nt"):
            self.assertTrue(v.say("In 300 metres,\nturn left\x01 now"))
            self.assertTrue(v.say("Speed camera ahead"))
            self.assertFalse(v.say("Speed camera ahead", key="cam", every=10, now=5.0) and
                             v.say("Speed camera ahead", key="cam", every=10, now=6.0))
            for _ in range(200):
                if v.q.empty() and procs and b"camera" in procs[0].stdin.getvalue():
                    break
                time.sleep(0.01)
        self.assertEqual(len(procs), 1)
        args, kw = procs[0].args, procs[0].kw
        self.assertEqual(args[0][0], "powershell.exe")
        self.assertIn("System.Speech", args[0][-1])
        self.assertEqual(kw["creationflags"] & A.CREATE_NO_WINDOW, A.CREATE_NO_WINDOW)
        lines = procs[0].stdin.getvalue().decode().splitlines()
        self.assertEqual(lines[0], "In 300 metres, turn left now")              # one line: no control characters
        v.set_enabled(False)
        self.assertTrue(procs[0].closed)
        self.assertFalse(v.say("again"))


# ---------------------------------------------------------------------------------------------------- settings
class SettingsTest(unittest.TestCase):
    def test_defaults_are_off_and_private(self):
        c = A.rp_defaults({}, ed)
        self.assertIs(c["roleplay"], False)
        self.assertIs(c["rp_voice"], False)
        self.assertIs(c["rp_show_on_map"], False)
        self.assertTrue(c["rp_pos_url"].startswith("https://"))

    def test_example_config_has_roleplay_off(self):
        with open(os.path.join(HERE, "config.example.json"), encoding="utf-8") as fh:
            ex = json.load(fh)
        self.assertIs(ex["roleplay"], False)
        self.assertIs(ex["rp_voice"], False)
        self.assertIs(ex["rp_show_on_map"], False)
        self.assertFalse([k for k in ex if k.startswith("rp_") and k.endswith("_url")])   # they follow relay_url

    def test_only_known_keys_and_values_are_saved_or_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rp_settings.json")
            self.assertTrue(A.save_rp_setting("rp_voice", True, path))
            self.assertFalse(A.save_rp_setting("drag_token", TOKEN, path))
            self.assertFalse(A.save_rp_setting("rp_voice", "yes", path))
            self.assertTrue(A.save_rp_setting("rp_overlay_pos", "+100-20", path))
            self.assertFalse(A.save_rp_setting("rp_overlay_pos", "+1+1; rm", path))
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"rp_voice": True, "rp_minimap": "sideways", "relay_secret": "x", "rp_overlay_size": "large"}, fh)
            c = A.load_rp_settings(A.rp_defaults({}, ed), path)
            self.assertEqual((c["rp_voice"], c["rp_minimap"], c["rp_overlay_size"]), (True, "north", "large"))
            self.assertNotIn("relay_secret", c)

    def test_the_61_hud_settings_have_defaults_and_only_known_values(self):
        c = A.rp_defaults({}, ed)                                  # 6.1: corner, dragged spot, minimap size, 2D / 3D
        self.assertEqual((c["rp_hud_corner"], c["rp_hud_pos"], c["rp_map_size"], c["rp_map_view"]), ("top-left", "", "M", "2d"))
        for key, good, bad in (("rp_hud_corner", "bottom-right", "middle"), ("rp_map_size", "L", "XL"),
                               ("rp_map_view", "3d", "4d"), ("rp_hud_pos", "+1440+492", "+1+1; rm")):
            self.assertTrue(A.set_ok(key, good), key)
            self.assertFalse(A.set_ok(key, bad), key)
        self.assertTrue(A.set_ok("rp_hud_pos", ""))                                # "" = back in its corner
        self.assertFalse(A.set_ok("rp_map_size", 2))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rp_settings.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"rp_hud_corner": "bottom-left", "rp_map_size": "S", "rp_map_view": "3d", "rp_hud_pos": "+5+700",
                           "rp_map_zoom": 3}, fh)
            c = A.load_rp_settings(A.rp_defaults({}, ed), path)
            self.assertEqual((c["rp_hud_corner"], c["rp_map_size"], c["rp_map_view"], c["rp_hud_pos"]),
                             ("bottom-left", "S", "3d", "+5+700"))
            self.assertNotIn("rp_map_zoom", c)


# ---------------------------------------------------------------------------------------------------- world loader
class LoaderTest(unittest.TestCase):
    def _doc(self):
        return world()[0].data

    def test_app_folder_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, A.WORLD_FILE), "w", encoding="utf-8") as fh:
                json.dump(self._doc(), fh)
            ld = A.WorldLoader(cfg(), tmp, ed, opener=_no_network, bg=lambda fn: fn()).start()
            self.assertEqual((ld.status, ld.src), ("ready", "app folder"))
            self.assertGreater(len(ld.counted), 10)

    def test_download_once_then_the_cache(self):
        raw = gzip.compress(json.dumps(self._doc()).encode())
        calls = []

        def opener(req, timeout=None):
            calls.append(req)
            return Resp(raw)

        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.join(tmp, "home")                        # 6.1 r3 (ZC-06): the app's own folder (APP_HOME)
            c = cfg(rp_world_url="https://chilleddvs.com/evo/world.json", drag_token=TOKEN)
            with mock.patch.object(ed, "APP_HOME", home):
                ld = A.WorldLoader(c, tmp, ed, opener=opener, bg=lambda fn: fn()).start()
                self.assertEqual((ld.status, ld.src, ld.cache_saved), ("ready", "downloaded", True), ld.error)
                self.assertEqual(len(calls), 1)
                hdr = dict(calls[0].header_items())
                self.assertNotIn(TOKEN, json.dumps(hdr) + calls[0].full_url)
                self.assertTrue(os.path.isfile(os.path.join(home, A.WORLD_CACHE)))     # made there, not next to the app
                self.assertFalse(os.path.exists(os.path.join(tmp, A.WORLD_CACHE)))
                ld = A.WorldLoader(c, tmp, ed, opener=opener, bg=lambda fn: fn()).start()
                self.assertEqual((ld.status, ld.src), ("ready", "downloaded copy"))
                self.assertEqual(len(calls), 1)

    def test_no_file_and_no_https_fails_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            ld = A.WorldLoader(cfg(rp_world_url="http://example.com/w.json"), tmp, ed, opener=_no_network,
                               bg=lambda fn: fn()).start()
            self.assertEqual(ld.status, "failed")
            self.assertNotIn(tmp, ld.error)
        core, _, _ = make_core(with_world=False)
        core.world_status = "failed"
        self.assertIn("eifel_world.json", core.status_line()[1])


# ---------------------------------------------------------------------------------------------------- the menu + HUD
class Hot:
    mode = "hotkey"

    def pressed(self):
        return False


def demo_menu(root, clock, signed=True):
    cnet = ed._DemoCareerNet()
    cnet.put(ed._demo_card("Max Eifel", 12450, 1720, "Local", []), "ok", "", clock())
    career = types.SimpleNamespace(net=cnet)
    mnet = ed._DemoMenuNet(signed, clock=clock)
    mode = ed.MenuMode(ed.menu_defaults(ed.career_defaults({"driver_name": "Max Eifel"})), career, net=mnet, hotkey=Hot(),
                       ui=lambda m: ed.MenuUI(m, root, screen=(1920, 1080)), demo=True, clock=clock)
    mode.ui = mode._ui()
    mode.ui._build()                                     # withdrawn: never shown
    mode.state = "menu"
    return mode, mnet


def rp_mode(menu, mnet, clock, root=None, hud=False):
    w, counted, src = world()
    c = cfg()
    return A.RPMode(c, ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0), (800, 400)], t0=clock())), menu=menu, root=root,
                    net=A.DemoRPNet(clock), act_net=mnet, clock=clock, demo=True, loader=A.DemoLoader(w, counted, src),
                    hud=hud, voice=A.Voice(False))


class MenuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")

    def setUp(self):
        self.saved = (dict(ed.MENU_SCREENS), dict(ed.MENU_ART))

    def tearDown(self):                                  # the RP screens are registered on the host: undo it
        ed.MENU_SCREENS.clear()
        ed.MENU_SCREENS.update(self.saved[0])
        ed.MENU_ART.clear()
        ed.MENU_ART.update(self.saved[1])

    def _broken(self, mode, targets):
        out = []
        for t in targets:
            mode.go(t)
            mode._data_key = None
            mode.ui.render()
            for i in mode.ui.cv.find_all():
                if mode.ui.cv.type(i) == "text" and "could not be drawn" in mode.ui.cv.itemcget(i, "text"):
                    try:                                       # say why: draw it again without the menu's guard
                        mode.rp.draw(mode.ui, mode.data(), mode.nav.screen)
                        why = "?"
                    except Exception as e:
                        why = repr(e)
                    out.append((t, why))
        return out

    def test_every_roleplay_page(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        for _ in range(30):
            clock.t += 0.1
            rp.tick(clock.t)
        self.assertIsNotNone(rp.core.world)
        targets = ["home", "sec-rp"] + [p[0] for p in A.RP_PAGES]
        self.assertEqual(self._broken(mode, targets), [])
        rp.core.board = R.make_jobs(rp.core.world, rp.core.rules, DAY, "", routes=False)
        job = next(j for j in rp.core.board if j["kind"] == "delivery")
        rp.core.accept(job["id"], T0)
        rp.core.fines.append({"t": clock.t, "cam": "C0", "kind": "fixed", "speed": 90, "limit": 50, "over": 40, "money": 320,
                              "points": 2, "wanted": 1, "sent": True})
        rp.core.duty.on = True
        rp.core.wanted_list = [{"name": "TurboTim", "d": 30, "v": 4, "stars": 2, "car": "Porsche"}]
        self.assertEqual(self._broken(mode, targets), [])
        self.assertEqual(self._broken(demo_menu(self.root, clock, signed=False)[0], ["home"]), [])

    def test_the_rail_fits_and_the_section_is_last(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp_mode(mode, mnet, clock)
        secs = ed.menu_sections(mode)                                              # a tester 20/12: Driver + Police
        self.assertEqual([s[0] for s in secs if s[0] in ("driver", "police")], ["driver", "police"])
        self.assertEqual([s for s in secs if s[0] not in ("driver", "police")][0][0], ed.MENU_SECTIONS[0][0])
        mode.go("rp_jobs")
        mode.ui.render()
        cv, S = mode.ui.cv, mode.ui.S
        at = {cv.itemcget(i, "text"): cv.coords(i)[1] / S for i in cv.find_all()
              if cv.type(i) == "text" and cv.coords(i)[0] / S < ed.MENU_RAIL}
        last_section = secs[-1][1].upper()
        last_page = "Crew"                                                         # Drive: ..., Jobs, GPS, Crew
        self.assertLess(at[last_section], 556, at)                                 # above the rail's bottom line
        self.assertLess(at[last_page], at[last_section], at)                       # Drive's open pages fit too

    def test_a_refill_in_the_game_is_charged_without_a_box(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        rp.tick(clock.t)
        core = rp.core
        for i in range(60):                                                         # stopped at the pump, the game fills 10 -> 30 L
            clock.t += 0.25
            core.feed(sample(clock.t, 410.0, 2.0, 0.0, 0.0, min(30.0, 10.0 + i * 0.5), min(30.0, 10.0 + i * 0.5) / 40.0), True)
        mode.go("rp_fuel")
        mode.ui.render()
        self.assertFalse(mode.nav.modal)                                            # no confirm box: the fuel is already in
        cid = next(iter(core.pending))
        sent = mnet.snapshot()["sent"][0]
        self.assertEqual((sent["cid"], sent["action"]), (cid, "rp_fuel"))
        self.assertEqual(core.tank.litres, 30.0)
        self.assertEqual(len(core.refuels), 1)

    def test_idle_poll_follows_pending_actions(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        mode._idle_poll()
        self.assertEqual(mnet.idle_s, 60)
        rp.core.pending["x"] = {"kind": "fuel", "at": clock.t, "litres": 1.0}
        mode._idle_poll()
        self.assertEqual(mnet.idle_s, 10)

    def test_roleplay_off_is_the_52_menu(self):
        clock = Clock()
        mode, _ = demo_menu(self.root, clock)
        self.assertIsNone(mode.rp)
        self.assertIs(ed.menu_sections(mode), ed.MENU_SECTIONS)
        self.assertEqual(ed.menu_pages({}, "drive", None), ed.menu_pages({}, "drive"))
        mode.go("home")
        mode.ui.render()
        texts = [mode.ui.cv.itemcget(i, "text") for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text"]
        self.assertNotIn("ROLEPLAY", texts)
        self.assertFalse(mode.nav.go("rp_jobs"))
        box = {"title": "T", "action": "buy_car", "params": {"car": "x"}, "rows": []}
        mode.nav.modal = box
        mode.confirm()                                                              # no "then": exactly as 5.2
        self.assertEqual(len(mode.net.sent), 1)

    def test_the_hud_draws(self):
        clock = Clock()
        core, _, _ = make_core(clock=clock)
        f = Feeder(core, clock, 0.0, 0.0)
        core.set_gps({"name": "Hotel", "x": 800.0, "z": 395.0})
        f.to(300.0, 0.0, kmh=60.0)
        core.others = [{"name": "Lotte", "x": 350.0, "z": 20.0, "v": 50, "duty": False, "wanted_stars": 0},
                       {"name": "x" * 80, "x": None, "z": 1}]
        core.wanted_list = [{"name": "TurboTim", "x": 320.0, "z": -10.0, "stars": 2}]
        c = cfg(rp_minimap="heading")
        hud = A.RPHud(self.root, core, c, ed, None, screen=(1920, 1080))
        mv, cv = hud.mv, hud.cv

        def items():
            return len(mv.find_all()) + len(cv.find_all())
        try:
            hud.render(clock.t)
            n = items()
            self.assertGreater(n, 30)
            texts = [mv.itemcget(i, "text") for i in mv.find_all() if mv.type(i) == "text"]
            self.assertTrue(any("Lotte" in t for t in texts))
            # review 20/12 (finding 10) + 6.1: the road layer is drawn once and moved; a rebuild reuses its lines
            builds, roads = hud.road_builds, hud.roads.count()
            self.assertGreater(roads, 0)
            hud.render(clock.t + 0.08)
            self.assertEqual((hud.road_builds, hud.roads.count()), (builds, roads))
            self.assertEqual(items(), n)                                            # nothing piles up
            self.assertEqual(hud.panel_draws, 1)                                    # the panel: only when it changed
            c["rp_minimap"] = "north"
            hud.render(clock.t + 0.16)
            self.assertEqual(hud.road_builds, builds + 1)                           # turned: drawn again
            pooled = len(mv.find_withtag("rp_roads"))
            f.to(310.0, 0.0, kmh=60.0)
            hud.render(clock.t)
            self.assertEqual(hud.road_builds, builds + 1)                           # 10 m on: moved only
            order = mv.find_all()                                                   # lowest first
            road_at = [order.index(i) for i in mv.find_withtag("rp_roads")]
            dyn_at = [order.index(i) for i in mv.find_withtag("dyn")]
            self.assertLess(max(road_at), min(dyn_at))                              # roads under everything else
            f.to(1200.0, 0.0, kmh=60.0)
            hud.render(clock.t)
            self.assertEqual(hud.road_builds, builds + 2)                           # out of the drawn square: again
            self.assertLessEqual(len(mv.find_withtag("rp_roads")), max(pooled, 64) * 2)     # lines reused, not piled
            hud.set_size("large")
            hud.render(clock.t)
            self.assertFalse(hud.shown)                                             # drawn, never shown in a test
            self.assertIsNone(hud.rect())                                           # contract 2: None while hidden
            core2, _, _ = make_core(with_world=False)
            h2 = A.RPHud(self.root, core2, cfg(), ed, None, screen=(1920, 1080))
            h2.render(clock.t)
            self.assertIn("MAP LOADING", [h2.mv.itemcget(i, "text") for i in h2.mv.find_all() if h2.mv.type(i) == "text"])
            h2.destroy()
        finally:
            hud.destroy()

    def test_the_panel_text_fits_down_to_half_scale(self):
        """6.1: on small screens the overlay shrinks into its 25 % column (k about 0.45 on a 900 px wide screen); the
        7 px minimum font is then wider than planned: the rows measure it, nothing leaves the overlay or overlaps."""
        clock = Clock()
        core, _, _ = make_core(clock=clock)
        f = Feeder(core, clock, 0.0, 0.0)
        f.to(300.0, 0.0, kmh=60.0)
        for scr in ((900, 1440), (1024, 768), (1280, 720), (1920, 1080)):
            for ms in ("S", "M", "L"):
                hud = A.RPHud(self.root, core, cfg(rp_map_size=ms), ed, None, screen=scr)
                try:
                    hud.render(clock.t)
                    cv, (W_, H_) = hud.cv, hud.size()
                    boxes = [cv.bbox(i) for i in cv.find_withtag("panel") if cv.type(i) == "text" and cv.itemcget(i, "text")]
                    self.assertTrue(boxes, (scr, ms))
                    for b in boxes:
                        self.assertTrue(-1 <= b[0] and b[2] <= W_ + 1 and -1 <= b[1] and b[3] <= H_ + 1, (scr, ms, b, W_, H_))
                    low = sorted(b for b in boxes if b[1] > H_ * 0.6)                  # the fuel / licence rows
                    for a_, b_ in zip(low, low[1:]):
                        same_row = min(a_[3], b_[3]) - max(a_[1], b_[1]) > 3
                        self.assertFalse(same_row and b_[0] < a_[2] - 1, (scr, ms, a_, b_))
                finally:
                    hud.destroy()

    def test_the_3d_view_draws_and_keeps_its_layer(self):
        """6.1 (the owner: "maybe also 3d switch for the map"): heading up and tilted; the road layer is kept while the car
        moves a few metres and turns a little, drawn again after a real move or turn, the sky stays under it."""
        clock = Clock()
        core, _, _ = make_core(clock=clock)
        f = Feeder(core, clock, 0.0, 0.0)
        core.set_gps({"name": "Hotel", "x": 800.0, "z": 395.0})
        f.to(300.0, 0.0, kmh=60.0)
        c = cfg(rp_map_view="3d")
        hud = A.RPHud(self.root, core, c, ed, None, screen=(1920, 1080))
        mv = hud.mv
        try:
            hud.render(clock.t)
            self.assertEqual(hud.road_builds, 1)
            self.assertGreater(hud.roads.count(), 0)
            self.assertTrue(mv.find_withtag("sky"))
            order = mv.find_all()
            self.assertLess(max(order.index(i) for i in mv.find_withtag("sky")),
                            min(order.index(i) for i in mv.find_withtag("rp_roads")))
            n = len(mv.find_all())
            f.to(303.0, 0.0, kmh=60.0)                                              # 3 m: the layer only moves
            hud.render(clock.t)
            self.assertEqual(hud.road_builds, 1)
            self.assertEqual(len(mv.find_all()), n)
            f.to(400.0, 0.0, kmh=60.0)                                              # 100 m: drawn again
            hud.render(clock.t + 0.2)
            self.assertEqual(hud.road_builds, 2)
            f.to(400.0, 100.0, kmh=60.0)                                            # a right turn: drawn again
            hud.render(clock.t + 0.2)
            self.assertEqual(hud.road_builds, 3)
            c["rp_map_view"] = "2d"                                                 # back to 2D: the sky goes
            hud.render(clock.t + 0.4)
            self.assertFalse(mv.find_withtag("sky"))
            self.assertEqual(hud.road_builds, 4)
        finally:
            hud.destroy()

    def test_jobs_sit_under_drive_and_driver_police_are_sections(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        self.assertEqual(ed.menu_sections(mode), ed.MENU_SECTIONS)                  # roleplay off: the 5.2 rail
        rp_mode(mode, mnet, clock)
        secs = ed.menu_sections(mode)
        self.assertEqual([s[0] for s in secs], ["drive", "vehicles", "story", "driver", "police", "plus"])
        self.assertEqual([s[1] for s in secs[3:5]], ["Driver", "Police"])
        drive = [p[0] for p in ed.menu_pages(mode.data(), "drive", secs)]
        self.assertEqual([p for p in drive if p.startswith("rp_")], ["rp_jobs", "rp_gps"])          # (Crew after them)
        self.assertEqual(drive[:3], ["contracts", "medals", "club"])
        self.assertEqual([p[0] for p in ed.menu_pages(mode.data(), "driver", secs)], ["rp_fuel", "rp_licence", "rp_map", "rp_settings"])
        for scr, sec in [("rp_jobs", "drive"), ("rp_gps", "drive"), ("rp_fuel", "driver"), ("rp_police", "police")]:
            mode.go(scr)
            self.assertEqual(mode.nav.section(), sec)
        mode.go("rp_jobs")
        mode.ui.render()
        texts = [mode.ui.cv.itemcget(i, "text") for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text"]
        self.assertIn("DRIVE", texts)                                               # the breadcrumb: Drive / Jobs
        self.assertNotIn("ROLEPLAY", texts)
        for scr, last in [("rp_fuel", "Settings"), ("rp_jobs", "GPS")]:             # the open section's last row
            mode.go(scr)
            mode.ui.render()
            ys = [mode.ui.cv.coords(i)[1] / mode.ui.S for i in mode.ui.cv.find_all()
                  if mode.ui.cv.type(i) == "text" and mode.ui.cv.itemcget(i, "text") == last
                  and mode.ui.cv.coords(i)[0] / mode.ui.S < ed.MENU_RAIL]
            self.assertTrue(ys and max(ys) < 556, (scr, ys))                        # above the rail's bottom line

    def test_the_hud_stays_on_the_screen(self):
        """6.1 (contract 3): in its corner, or where it was dragged, but always wholly left of 25 % or right of 75 % of
        the screen width (the app's HUD bar is in the middle) and on the screen."""
        clock = Clock()
        c = cfg()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        hud = A.RPHud(self.root, rp.core, c, ed, None, screen=(1920, 1080))
        try:
            for size in ("small", "normal", "large"):
                for ms in ("S", "M", "L"):
                    c["rp_overlay_size"], c["rp_map_size"] = size, ms
                    hud.set_size(size)
                    w, h = hud.size()
                    for saved, want in [("", (12, 12)), ("+1800+1000", (1920 - w, 1080 - h)), ("-300-50", (0, 0)),
                                        ("+100+200", (min(100, 480 - w), 200)), ("+900+300", (1440, 300)), ("+600+300", (480 - w, 300)),
                                        ("junk", (12, 12))]:
                        c["rp_hud_pos"] = saved
                        self.assertEqual(hud.screen_pos(w, h), "+%d+%d" % want, (size, ms, saved))
                    c["rp_hud_pos"] = ""
                    for corner, want in [("top-left", (12, 12)), ("top-right", (1920 - 12 - w, 12)),
                                         ("bottom-left", (12, 1080 - 12 - h)), ("bottom-right", (1920 - 12 - w, 1080 - 12 - h))]:
                        c["rp_hud_corner"] = corner
                        hud.place()
                        x, y, w2, h2 = hud.geo
                        self.assertEqual((x, y, w2, h2), want + (w, h), (size, ms, corner))
                        self.assertTrue(x + w <= 480 or x >= 1440, (size, ms, corner))     # never in the middle half
                        self.assertEqual(hud.lay["right"], corner.endswith("right"))       # the map at the screen edge
                    c["rp_hud_corner"] = "top-left"
        finally:
            hud.destroy()

    def test_hud_rect_and_settings_go_through_rp_mode(self):
        """Contract 2: RPMode.hud_rect() = the overlay's screen rect, None while hidden; the corner, minimap size and
        view are roleplay settings (rp_settings.json) that move / redraw the HUD at once; Ctrl + the menu key = 2D/3D."""
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        self.assertIsNone(rp.hud_rect())                                            # no HUD in this RPMode
        rp.hud = A.RPHud(self.root, rp.core, rp.c, ed, None, screen=(1920, 1080))
        try:
            self.assertIsNone(rp.hud_rect())                                        # hidden
            rp.hud.shown = True                                                     # (never really shown in a test)
            x, y, w, h = rp.hud_rect()
            self.assertEqual((x, y), (12, 12))
            rp.set_setting("rp_hud_corner", "bottom-right")
            self.assertEqual(rp.hud_rect(), (1920 - 12 - w, 1080 - 12 - h, w, h))
            rp.c["rp_hud_pos"] = "+1500+100"
            rp.set_setting("rp_hud_corner", "top-right")                            # a corner forgets the dragged spot
            self.assertEqual(rp.c["rp_hud_pos"], "")
            self.assertEqual(rp.hud_rect(), (1920 - 12 - w, 12, w, h))
            rp.set_setting("rp_map_size", "S")
            self.assertLess(rp.hud_rect()[2], w)
            rp.set_setting("rp_map_size", "huge")                                   # unknown: ignored
            self.assertEqual(rp.c["rp_map_size"], "S")
            self.assertEqual(rp.map_view(), "north")
            rp.set_map_view("3d")
            self.assertEqual((rp.c["rp_map_view"], rp.map_view()), ("3d", "3d"))
            rp.set_map_view("heading")
            self.assertEqual((rp.c["rp_map_view"], rp.c["rp_minimap"], rp.map_view()), ("2d", "heading", "heading"))
            down = set()
            with mock.patch.object(ed, "_key_is_down", lambda vk: vk in down):
                down.update({0x11, ed.VK_CODES["F7"]})                              # Ctrl+F7
                rp._keys()
                self.assertEqual(rp.map_view(), "3d")
                rp._keys()                                                          # still held: once per press
                self.assertEqual(rp.map_view(), "3d")
                down.clear()
                rp._keys()
                down.add(ed.VK_CODES["F7"])                                         # F7 alone: the menu's, not ours
                rp._keys()
                self.assertEqual(rp.map_view(), "3d")
                down.add(0x11)
                rp._keys()
                # 2026-12-20 (6.1, review): back to the 2D choice made before (heading), rp_minimap not overwritten
                self.assertEqual((rp.map_view(), rp.c["rp_minimap"], rp.c["rp_map_view"]), ("heading", "heading", "2d"))
            rp.core.sample = sample(clock.t, 0.0, 0.0, 0.0)
            self.assertEqual(rp.hud_every(), A.HUD_PARKED_S)
            rp.core.sample = sample(clock.t, 0.0, 0.0, 80.0)
            self.assertEqual(rp.hud_every(), A.HUD_S)
            self.assertLessEqual(1.0 / A.HUD_S, 15.0)
            self.assertGreaterEqual(1.0 / A.HUD_S, 10.0)
        finally:
            rp.hud.destroy()

    def test_a_drag_is_kept_in_a_corner_column_and_saved(self):
        clock = Clock()
        core, _, _ = make_core(clock=clock)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rp_settings.json")
            c = cfg()
            hud = A.RPHud(self.root, core, c, ed, path, screen=(1920, 1080))
            try:
                w, h = hud.size()
                hud.locked = False
                ev = types.SimpleNamespace
                hud._press(ev(x_root=20, y_root=20))
                hud._move(ev(x_root=600, y_root=500))                               # into the middle: stopped at 25 %
                self.assertEqual(hud.geo[:2], (480 - w, 492))
                hud._move(ev(x_root=1300, y_root=500))                              # past the middle: the right column
                self.assertEqual(hud.geo[:2], (1440, 492))
                hud._release(ev(x_root=1300, y_root=500))
                self.assertTrue(hud.lay["right"])                                   # the map moved to the screen edge
                hud._save_pos()                                                     # (what locking does)
                with open(path, encoding="utf-8") as fh:
                    saved = json.load(fh)
                self.assertEqual(saved, {"rp_hud_pos": "+1440+492", "rp_hud_corner": "bottom-right"})
                c2 = A.load_rp_settings(cfg(), path)
                self.assertEqual(A.hud_xy(1920, 1080, w, h, c2["rp_hud_corner"], c2["rp_hud_pos"]), (1440, 492))
            finally:
                hud.destroy()

    def test_the_game_map_is_the_one_shipped_with_the_map(self):
        """20/12: the app routes with the map file's driven cells only, like the career server (same file), so job
        km, time limits and the course match; a session's own driving still counts for map driven %."""
        import evo_world as ew
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        rp.tick(clock.t)
        core, w = rp.core, rp.core.world
        x0, z0 = w.fuel[0]["x"] - 300, w.fuel[0]["z"]
        shipped = set(ew.cells_between(x0, z0, x0 + 300, z0))
        w.data["game_cells"] = sorted(shipped)                                      # "shipped with the map"
        try:
            far = max(w.fuel, key=lambda f: math.hypot(f["x"] - x0, f["z"] - z0))
            for i in range(31):                                                     # drive 300 m somewhere else
                clock.t += 1.0
                core.feed(sample(clock.t, far["x"] - 300 + i * 10, far["z"], 36.0, 0.0, 30.0, 0.75), True)
            self.assertEqual(w.game_cells, shipped)
            self.assertTrue(w.point_known(x0 + 150, z0))
            self.assertFalse(w.point_known(x0 + 3000, z0 + 3000, 2))                # far from the shipped cells
            mode.go("rp_gps")
            mode.ui.render()                                                        # the lists draw with the map on
        finally:                                                                    # 6.1: the shared test world again
            w.data.pop("game_cells", None)
            w.set_game_cells(None)

    def test_a_fine_the_career_voided_for_an_event_stops_counting(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        core = rp.core
        t0 = time.time()
        core.fines = [{"t": t0 - 60, "cam": "C7", "kind": "fixed", "speed": 95, "limit": 50, "over": 45, "money": 550,
                       "points": 3, "wanted": 2, "sent": True}]
        clock.t = t0
        self.assertGreater(core.wanted(t0), 0)
        at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0 - 20))
        core.update_me({"known": True, "rp": {"fines": {"recent": [{"at": at, "cam": "C7", "money": 0, "points": 0,
                                                                     "voided": "event"}]}}})
        core.mine = {"fines": {"recent": [{"at": at, "cam": "C7", "money": 0, "points": 0, "voided": "event"}]}}
        core._match_voided_fines()
        self.assertTrue(core.fines[0].get("voided"))
        self.assertEqual(core.wanted(t0), 0)
        self.assertEqual(core.local_licence().points_on(core.day), 12)
        self.assertIn("Fine paid back: you were in an event (roads closed)", [x[1] for x in core.toasts])

    def test_real_station_prices_show_and_price_the_refill(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        rp.tick(clock.t)
        core = rp.core
        self.assertIsNone(core.real_price(410.0, 2.0))                              # nothing from the career: fixed price
        core.mine = {"fuel": {"real": {"fuel": "e5", "at": time.time(), "attribution": "Fuel prices: test (CC BY 4.0)",
                                       "stations": [{"x": 900, "z": 2, "name": "Aral", "brand": "ARAL", "place": "Adenau",
                                                     "price": 1.659},
                                                    {"x": 9000, "z": 2, "name": "Far", "brand": "FAR", "place": "Away",
                                                     "price": 1.2}]}}}
        price, row = core.real_price(410.0, 2.0)
        self.assertEqual((price, row["brand"]), (1.659, "ARAL"))
        self.assertIsNone(core.real_price(20000.0, 2.0))                            # nothing within 3 km
        core.feed(sample(clock.t, 410.0, 2.0, 0.0, 0.0, 10.0, 0.25), True)
        for i in range(1, 41):
            clock.t += 0.25
            core.feed(sample(clock.t, 410.0, 2.0, 0.0, 0.0, 10.0 + i * 0.5, (10.0 + i * 0.5) / 40), True)
        for _ in range(16):
            clock.t += 0.25
            core.feed(sample(clock.t, 410.0, 2.0, 0.0, 0.0, 30.0, 0.75), True)
        self.assertEqual(core.refuels[-1]["cost"], 34)                              # 20 L x 1.659 = 33.18, up
        mode.go("rp_fuel")
        mode.ui.render()
        texts = " ".join(mode.ui.cv.itemcget(i, "text") for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text")
        self.assertIn("1.659", texts)
        self.assertIn("Fuel prices: test", texts)
        core.mine["fuel"]["real"]["at"] = time.time() - 7 * 3600                    # stale: back to the fixed price
        self.assertIsNone(core.real_price(410.0, 2.0))

    def test_game_pump_refill_is_paid_without_a_box_and_the_page_draws(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        rp.tick(clock.t)
        core = rp.core
        core.feed(sample(clock.t, 410.0, 2.0, 0.0, 0.0, 10.0, 0.25), True)        # stopped at the pump, 25 % of 40 L
        mode.go("rp_fuel")
        mode.ui.render()
        for i in range(1, 41):                                                      # the game's pump: +20 L in 10 s
            clock.t += 0.25
            core.feed(sample(clock.t, 410.0, 2.0, 0.0, 0.0, 10.0 + i * 0.5, (10.0 + i * 0.5) / 40), True)
        for _ in range(16):
            clock.t += 0.25
            core.feed(sample(clock.t, 410.0, 2.0, 0.0, 0.0, 30.0, 0.75), True)
        self.assertIsNone(mode.nav.modal)                                           # no confirm box: the game sold it
        self.assertEqual([s["action"] for s in mnet.snapshot()["sent"]], ["rp_fuel"])
        mode.ui.render()
        texts = [mode.ui.cv.itemcget(i, "text") for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text"]
        self.assertIn("RECENT REFUELS", texts)
        self.assertIn("20.0 L", texts)
        self.assertIn("30.0 of 40 L", texts)
        core.driver_key = ""                                                        # as after the website's first answer
        core.refresh_board()
        mode.go("rp_jobs")
        texts = []
        for _ in range(200):                                                        # board + pickup routes on threads
            time.sleep(0.02)
            core._drain()
            mode.ui.render()
            texts = [mode.ui.cv.itemcget(i, "text") for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text"]
            if any(t.endswith("km to pickup") for t in texts):
                break
        self.assertTrue(any(t.startswith("From ") for t in texts), [t for t in texts if "km" in t or "From" in t][:30])
        self.assertTrue(any(t.endswith("km to pickup") for t in texts), texts[:40])
        self.assertTrue(any(t.endswith("km total") for t in texts), texts[:40])

    def test_gps_fuel_and_search_offer_only_places_on_driven_roads(self):
        """6.1: the map file's baked cells cover only the main road: the GPS list, the search and the fuel page offer
        only what lies on it (no "driven first, then the rest"), even when an undriven station is nearer."""
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        w = driven_world(W.cells_between(0, 0, 800, 0))
        rp = A.RPMode(cfg(), ed, A.DemoTele(A.DemoDrive(w, [(400, 650), (400, 700)], t0=clock())), menu=mode, root=None,
                      net=A.DemoRPNet(clock), act_net=mnet, clock=clock, demo=True,
                      loader=A.DemoLoader(w, frozenset(W.counted_cells(w)), "test"), hud=False, voice=A.Voice(False))
        for _ in range(30):
            clock.t += 0.1
            rp.tick(clock.t)
        core = rp.core
        self.assertIs(core.world, w)
        self.assertIsNotNone(core.sample)

        def texts():
            cv = mode.ui.cv
            return {cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"}
        mode.go("rp_gps")
        mode._data_key = None
        mode.ui.render()
        got = texts()
        self.assertIn("Fuel station Nulldorf", got)
        self.assertIn("Nulldorf", got)
        for name in ("Fuel station Hinterdorf", "Testdorf", "Neudorf"):                # nearer, but not driven
            self.assertNotIn(name, got)
        rp.page._search("dorf", mode.ui)
        names = sorted(h.get("name") for h in rp.page.found[1])
        self.assertEqual(names, ["Fuel station Nulldorf", "Nulldorf"])
        rp.page._search("Testdorf", mode.ui)
        self.assertEqual(rp.page.found[1], [])
        mode.ui.render()
        self.assertTrue([t for t in texts() if t.startswith("Only places on roads drivers have driven in EVO")])
        rp.page._search("", mode.ui)
        self.assertIsNone(rp.page.found)
        mode.go("rp_fuel")
        mode._data_key = None
        mode.ui.render()
        got = texts()
        self.assertIn("Fuel station Nulldorf", got)
        self.assertNotIn("Fuel station Hinterdorf", got)


# ---------------------------------------------------------------------------------------------------- 6.1 HUD
def driven_world(baked):
    """The made-up village plus Nulldorf on the main road and a second station on the Ringweg, with `baked` game
    cells (the map file's driven cells). A fresh world per call: the shared one stays without baked cells."""
    roads = [{"pts": [[0, 0], [400, 0], [800, 0]], "c": 3, "sp": 70, "name": "Hauptstrasse"},
             {"pts": [[400, 0], [400, 400], [400, 800]], "c": 4, "sp": 50, "name": "Ringweg"},
             {"pts": [[800, 0], [800, 400], [400, 400]], "c": 5, "sp": 50, "name": "Bachweg"}]
    return W.make_test_world(roads, places=[("Testdorf", 400, 200, "town"), ("Neudorf", 800, 400), ("Nulldorf", 100, 0)],
                             fuel=[(410, 10, "Nulldorf"), (395, 600, "Hinterdorf")], pois=[("bakery", 395, 790)],
                             cameras=[(600, 0, 50, (1, 0))], game_cells=sorted(set(baked)))


def cut_short(pts, m):
    """The polyline pts without its last m metres."""
    pts = [tuple(p) for p in pts]
    while len(pts) >= 2:
        (ax, az), (bx, bz) = pts[-2], pts[-1]
        seg = math.hypot(bx - ax, bz - az)
        if seg > m:
            u = (seg - m) / seg
            pts[-1] = (ax + (bx - ax) * u, az + (bz - az) * u)
            return pts
        m -= seg
        pts.pop()
    return pts


class HudLayoutTest(unittest.TestCase):
    """6.1 contract 3: the overlay sits in a corner column (wholly left of 25 % or right of 75 % of the screen width,
    at most half the screen high), never over the app's HUD bar in the centre 50 %."""
    SCREENS = ((1920, 1080), (2560, 1440), (1280, 720), (3840, 2160), (1366, 768), (1024, 768), (3440, 1440), (900, 1440))

    def test_the_sizes_at_1080p(self):
        got = {ms: A.hud_layout(1920, 1080, "normal", ms) for ms in ("S", "M", "L")}
        self.assertEqual((got["M"]["W"], got["M"]["H"], got["M"]["k"], got["M"]["mode"]), (468, 282, 1.0, "side"))
        self.assertEqual((got["S"]["W"], got["S"]["H"], got["S"]["mode"]), (390, 204, "side"))
        self.assertEqual((got["L"]["W"], got["L"]["H"], got["L"]["k"], got["L"]["mode"]), (340, 494, 1.0, "stack"))
        self.assertTrue(got["S"]["M"] < got["M"]["M"] < got["L"]["M"])                # the minimap S < M < L
        small = A.hud_layout(1280, 720, "normal", "M")
        self.assertAlmostEqual(small["k"], (1280 * 0.25 - 8) / 468.0, places=6)      # shrunk into its column
        self.assertLessEqual(small["W"], 1280 * 0.25 - 8)

    def test_every_screen_size_and_corner_stays_in_a_corner_column(self):
        for sw, sh in self.SCREENS:
            for size in ("small", "normal", "large"):
                for ms in ("S", "M", "L"):
                    lay = A.hud_layout(sw, sh, size, ms)
                    W_, H_ = lay["W"], lay["H"]
                    self.assertLessEqual(H_, sh * 0.5, (sw, sh, size, ms))
                    for corner in A.CORNERS:
                        x, y = A.hud_xy(sw, sh, W_, H_, corner, "")
                        where = (sw, sh, size, ms, corner, x, y, W_, H_)
                        self.assertTrue(0 <= x and x + W_ <= sw and 0 <= y and y + H_ <= sh, where)
                        if corner.endswith("left"):
                            self.assertLessEqual(x + W_, sw * 0.25, where)
                        else:
                            self.assertGreaterEqual(x, sw * 0.75, where)
                        self.assertEqual(A.nearest_corner(sw, sh, x, y, W_, H_), corner, where)

    def test_a_spot_is_clamped_into_its_column(self):
        self.assertEqual(A.clamp_xy(1920, 1080, 468, 282, 300, 100), (12, 100))
        self.assertEqual(A.clamp_xy(1920, 1080, 468, 282, 800, 300), (1440, 300))     # its middle is right of centre
        self.assertEqual(A.clamp_xy(1920, 1080, 468, 282, 1500, 900), (1452, 798))
        self.assertEqual(A.clamp_xy(1920, 1080, 468, 282, -50, -50), (0, 0))
        self.assertEqual(A.hud_xy(1920, 1080, 468, 282, "top-right", "+100+200"), (12, 200))   # a saved spot wins
        self.assertEqual(A.hud_xy(1920, 1080, 468, 282, "bottom-right", "junk"), (1440, 786))
        self.assertEqual(A.hud_xy(1920, 1080, 468, 282, "middle", ""), (12, 12))
        self.assertEqual(A.hud_margin(1080), 12)
        self.assertEqual(A.hud_margin(480), 6)


class View3DTest(unittest.TestCase):
    """6.1 (the owner: "maybe also 3d switch for the map"): the tilted heading-up view."""

    def view(self):
        return A.View3D(260, 200.0, 0.0, 0.0, 0.0)                                   # a car at 0,0 driving east

    def test_the_car_sits_low_the_road_ahead_runs_to_the_horizon(self):
        v = self.view()
        sx, sy, f = v.project(0.0, 0.0)
        self.assertAlmostEqual(sx, 130.0)
        self.assertAlmostEqual(sy, v.yc)
        self.assertAlmostEqual(f, 1.0)
        self.assertAlmostEqual(v.scale(0.0), 130.0 / 200.0)                          # 2 x half metres across at the car
        ys = [v.project(d, 0.0)[1] for d in (50.0, 200.0, 800.0)]
        self.assertTrue(v.yc > ys[0] > ys[1] > ys[2] > v.yh, ys)                      # further = nearer the horizon
        self.assertGreater(v.project(100.0, 50.0)[0], 130.0)                          # south of an eastbound car: right
        self.assertLess(v.project(100.0, -50.0)[0], 130.0)
        self.assertGreater(v.scale(0.0), v.scale(500.0))
        self.assertIsNone(v.project(v.v_far + 10.0, 0.0))                             # past the far clip
        self.assertIsNone(v.project(-1000.0, 0.0))                                    # behind the car
        self.assertIsNone(v.project(100.0, 3000.0))                                   # far beside the view
        self.assertEqual([v.band(x) for x in (10.0, 300.0, 1000.0)], [0, 1, 2])

    def test_runs_are_clipped_and_cut_at_the_band_edges(self):
        v = self.view()
        runs = A.runs_3d(v, [(-100.0, 0.0), (5000.0, 0.0)])                           # one long segment straight ahead
        self.assertEqual([b for b, _xy in runs], [0, 1, 2])
        for (_b, xy), (_b2, xy2) in zip(runs, runs[1:]):
            self.assertAlmostEqual(xy[-2], xy2[0])                                     # the pieces join up
            self.assertAlmostEqual(xy[-1], xy2[1])
        self.assertAlmostEqual(runs[-1][1][-1], v.y_far)                              # cut at the far clip
        ys = [y for _b, xy in runs for y in xy[1::2]]
        self.assertEqual(ys, sorted(ys, reverse=True))
        dense = A.runs_3d(v, [(x, 0.0) for x in range(-100, 2000, 5)])
        self.assertEqual([b for b, _xy in dense], [0, 1, 2])
        self.assertLess(sum(len(xy) for _b, xy in dense), 2 * 400)                     # near points merged (1.5 px)
        self.assertEqual(A.runs_3d(v, [(-500.0, 0.0), (-400.0, 0.0)]), [])           # wholly behind
        self.assertEqual(A.runs_3d(v, [(100.0, 2000.0), (300.0, 2000.0)]), [])       # wholly beside
        part = A.runs_3d(v, [(0.0, 0.0), (5000.0, 0.0)], lo=100.0, hi=300.0)
        ys = [y for _b, xy in part for y in xy[1::2]]
        self.assertAlmostEqual(max(ys), v.screen(0.0, 100.0)[1])
        self.assertAlmostEqual(min(ys), v.screen(0.0, 300.0)[1])


class JobViewTest(unittest.TestCase):
    """6.1 taxi clarity: the running job in plain words (RPCore.job_view) for the HUD's banner and panel."""

    def test_stop_side_right_left_behind(self):
        east, north = 0.0, -math.pi / 2                                              # x east, z south
        self.assertEqual(A.stop_side(0, 0, east, 100, 20), "right")
        self.assertEqual(A.stop_side(0, 0, east, 100, -20), "left")
        self.assertEqual(A.stop_side(0, 0, east, 100, 5), "right")                    # on the road ahead: the kerb
        self.assertEqual(A.stop_side(0, 0, east, -50, 0), "behind")
        self.assertEqual(A.stop_side(0, 0, east, -10, 20), "right")                   # alongside, just passed
        self.assertEqual(A.stop_side(0, 0, north, 20, -100), "right")
        self.assertEqual(A.stop_side(0, 0, north, -20, -100), "left")
        self.assertEqual(A.stop_side(0, 0, None, -20, -100), "right")

    def start(self, kind, drops=1):
        core, sent, clock = make_core()
        core.refresh_board()
        core._drain()
        self.assertIsNone(core.job_view(clock.t))
        job = next(j for j in core.board if j["kind"] == kind and len(j["drops"]) >= drops)
        pk = job["pickup"]
        start = job["drops"][0]
        self.assertGreater(math.hypot(start["x"] - pk["x"], start["z"] - pk["z"]), A.NEAR_STOP_M)
        f = Feeder(core, clock, start["x"], start["z"])
        self.assertEqual(core.accept(job["id"], clock.t), (True, ""))
        full = [tuple(p) for p in core.world.route((start["x"], start["z"]), (pk["x"], pk["z"])).points]
        return core, clock, f, job, full + [(pk["x"], pk["z"])]

    def test_a_taxi_in_plain_words(self):
        core, clock, f, job, to_pick = self.start("taxi")
        pk, d, n = job["pickup"], job["drops"][0], max(1, int(job.get("passengers") or 1))
        who = "Passenger" if n == 1 else "Passengers"
        jv = core.job_view(clock.t)
        self.assertEqual((jv["kind"], jv["taxi"], jv["head"]), ("taxi", True, "TAXI \u00b7 PICK UP"))
        self.assertRegex(jv["main"], r"^Pick up %d passengers? at %s \u00b7 [\d.,]+ k?m$" % (n, re.escape(pk["label"])))
        self.assertEqual(jv["main"].startswith("Pick up 1 passenger "), n == 1)
        self.assertRegex(jv["info"], r"^they wait \d+:\d\d more \u00b7 \u2248 \S+")
        self.assertIsNone(jv["prompt"])
        self.assertFalse(jv["near"] or jv["at"])
        self.assertIsNone(jv["stars"])
        self.assertEqual([m[2:] for m in jv["stops"]], [("pickup", 0), ("later", 1)])
        near = cut_short(to_pick, 100.0)                                                # 100 m before them, on the road
        f.path(near[1:])
        jv = core.job_view(clock.t)
        self.assertTrue(jv["near"])
        self.assertEqual(jv["prompt"], f"{who} waiting on your right \u00b7 slow down and stop")   # village roads are straight
        (ax, az), (bx, bz) = near[-2], near[-1]
        u = 20.0 / math.hypot(bx - ax, bz - az)
        f.to(bx - (bx - ax) * u, bz - (bz - az) * u)                                  # turned round: they are behind
        self.assertEqual(core.job_view(clock.t)["prompt"], f"{who} waiting behind you \u00b7 turn back and stop")
        f.to(pk["x"], pk["z"])
        jv = core.job_view(clock.t)
        rule = "Stop next to them (under 5 km/h for 3 s)"
        self.assertTrue(jv["at"])
        self.assertEqual((jv["info"], jv["prompt"]), (rule, rule))
        self.assertNotIn("\u00b7", jv["main"])                                        # no distance at the stop
        f.stop(1.0)
        jv = core.job_view(clock.t)
        self.assertEqual(jv["prompt"], "Hold still")
        self.assertTrue(0.0 < jv["hold"] < 1.0, jv["hold"])
        f.stop(4.0)
        jv = core.job_view(clock.t)
        self.assertEqual(jv["head"], "TAXI \u00b7 DROP 1 OF 1")
        self.assertTrue(jv["main"].startswith(f"{who} on board \u2192 drop at {d['label']} \u00b7 "), jv["main"])
        self.assertRegex(jv["info"], r"^\d+:\d\d left \u00b7 \u2248 \S+")
        stars, comfort = jv["stars"]
        self.assertTrue(1 <= stars <= 5 and 0 <= comfort <= 100, jv["stars"])
        self.assertEqual(jv["stops"], [(d["x"], d["z"], "drop", 1)])
        self.assertFalse(jv["late"])
        core.job["passengers"] = 1                                                     # one or more: the words follow
        self.assertTrue(core.job_view(clock.t)["main"].startswith("Passenger on board \u2192 drop at "))
        core.job["passengers"] = 3
        self.assertTrue(core.job_view(clock.t)["main"].startswith("Passengers on board \u2192 drop at "))

    def test_a_delivery_in_plain_words(self):
        core, clock, f, job, to_pick = self.start("delivery", drops=2)
        pk, drops = job["pickup"], job["drops"]
        cargo = job.get("cargo_name") or "The load"
        jv = core.job_view(clock.t)
        self.assertEqual((jv["taxi"], jv["head"]), (False, "DELIVERY \u00b7 PICK UP"))
        self.assertTrue(jv["main"].startswith(f"Load {cargo[0].lower() + cargo[1:]} at {pk['label']} \u00b7 "), jv["main"])
        self.assertRegex(jv["info"], r"^pick up within \d+:\d\d \u00b7 \u2248 \S+")
        f.path(cut_short(to_pick, 100.0)[1:])
        self.assertEqual(core.job_view(clock.t)["prompt"], "Pickup on your right \u00b7 slow down and stop")
        f.to(pk["x"], pk["z"])
        self.assertEqual(core.job_view(clock.t)["info"], "Stop here to load (under 5 km/h for 3 s)")
        f.stop(4.0)
        jv = core.job_view(clock.t)
        self.assertEqual(jv["head"], f"DELIVERY \u00b7 DROP 1 OF {len(drops)}")
        self.assertTrue(jv["main"].startswith(f"{cargo} on board \u2192 deliver to {drops[0]['label']}"), jv["main"])
        self.assertIsNone(jv["stars"])
        self.assertEqual([m[2:] for m in jv["stops"]], [("drop", 1)] + [("later", i) for i in range(2, len(drops) + 1)])
        f.path([tuple(p) for p in core.world.route((pk["x"], pk["z"]), (drops[0]["x"], drops[0]["z"])).points[1:]]
               + [(drops[0]["x"], drops[0]["z"])])
        self.assertEqual(core.job_view(clock.t)["info"], "Stop here to unload (under 5 km/h for 3 s)")
        f.stop(4.0)
        self.assertEqual(core.job_view(clock.t)["head"], f"DELIVERY \u00b7 DROP 2 OF {len(drops)}")

    def test_the_stop_prompt_follows_the_route_round_bends_and_hairpins(self):
        """Review 2026-12-20 (6.1): a stop is a road point. Following the route to it, the prompt says "on your right"
        (the kerb) and only within NEAR_STOP_M by road: never "behind you, turn back" before a hairpin that leads to
        it, never "on your left" because the road bends left (on the real Eifel board the straight line alone said
        "left" on 29 of 45 approaches). Off the route (turned round) it still says "behind you"."""
        roads = [{"pts": [[0, 0], [200, 0], [230, 10], [240, 40], [230, 70], [200, 80], [0, 80], [-100, 80], [-200, 180]],
                  "c": 4, "sp": 50, "name": "Kehre"}]
        w = W.make_test_world(roads, places=[("Kehrdorf", 0, 40, "village")])
        clock = Clock()
        core = A.RPCore(cfg(), act=None, clock=clock, bg=lambda fn: fn())
        core.set_world(w, frozenset(W.counted_cells(w)), "test")
        core.net = {"status": "ok", "error": ""}
        job = {"id": "rp1-T-hairpin", "kind": "taxi", "title": "Hairpin fare", "base_pay": 100, "time_limit_s": 900,
               "day": DAY, "night": False, "passengers": 2, "pickup": {"x": 100.0, "z": 80.0, "label": "Kehre"},
               "drops": [{"x": -200.0, "z": 180.0, "label": "Linksweg"}]}
        core.board = [job]
        f = Feeder(core, clock, 0.0, 0.0)
        self.assertEqual(core.accept(job["id"], clock.t), (True, ""))
        seen = []

        def drive(pts):
            for p in pts:
                d = math.hypot(p[0] - f.x, p[1] - f.z)
                for _ in range(max(1, int(d // 10))):
                    u = 10.0 / max(10.0, math.hypot(p[0] - f.x, p[1] - f.z))
                    f.to(f.x + (p[0] - f.x) * u, f.z + (p[1] - f.z) * u)
                    jv = core.job_view(clock.t)
                    if jv and jv["prompt"] and not jv["at"]:
                        seen.append((jv["prompt"], round((core.prog or {}).get("dist_left", -1))))
        drive([(200, 0), (230, 10), (240, 40), (230, 70), (200, 80), (100, 80)])
        self.assertTrue(seen, "no prompt before the pickup")
        for prompt, road in seen:
            self.assertEqual(prompt, "Passengers waiting on your right \u00b7 slow down and stop", seen)
            self.assertLessEqual(road, A.NEAR_STOP_M + 10, seen)
        f.stop(4.0)
        self.assertEqual(core.job_view(clock.t)["head"], "TAXI \u00b7 DROP 1 OF 1")
        seen.clear()
        drive([(0, 80), (-100, 80), (-170, 150)])                                       # into the left bend
        self.assertTrue(seen, "no prompt before the drop")
        self.assertEqual({p for p, _r in seen}, {"Drop-off on your right \u00b7 slow down and stop"}, seen)
        f.to(-100, 80)                                                                  # turned round: behind
        self.assertEqual(core.job_view(clock.t)["prompt"], "Drop-off behind you \u00b7 turn back and stop")


class DrivenOnlyTest(unittest.TestCase):
    """6.1: places, stations, jobs and cameras only on roads drivers really drove in EVO (contract 1)."""

    def core(self, w):
        clock = Clock()
        core = A.RPCore(cfg(), clock=clock, bg=lambda fn: fn())
        core.set_world(w, frozenset(W.counted_cells(w)), "test")
        return core, clock

    def test_on_driven_with_and_without_evo_rp(self):
        w = driven_world(W.cells_between(0, 0, 800, 0))
        self.assertTrue(w.data.get("game_cells"))
        self.assertTrue(A.on_driven(w, 410, 10))
        self.assertFalse(A.on_driven(w, 395, 600))
        self.assertTrue(A.on_driven(world()[0], 395, 790))                              # no baked cells: all of it
        with mock.patch.object(R, "on_driven_road", None):                              # an older evo_rp: the cells
            self.assertTrue(A.on_driven(w, 410, 10))
            self.assertFalse(A.on_driven(w, 395, 600))
            self.assertTrue(A.on_driven(world()[0], 395, 790))

    def test_stations_and_jobs_only_on_driven_road(self):
        w = driven_world(W.cells_between(0, 0, 800, 0))
        core, clock = self.core(w)
        core.feed(sample(clock.t, 400.0, 650.0), True)                                  # on the undriven Ringweg
        self.assertEqual([h["name"] for h in core.stations_near(400.0, 650.0)], ["Fuel station Nulldorf"])
        self.assertEqual(core.nearest_station()["name"], "Fuel station Nulldorf")       # not the nearer one
        self.assertTrue(core.job_driven({"pickup": {"x": 100, "z": 0}, "drops": [{"x": 700, "z": 0}]}))
        self.assertFalse(core.job_driven({"pickup": {"x": 100, "z": 0}, "drops": [{"x": 400, "z": 200}]}))
        self.assertFalse(core.job_driven({"pickup": None, "drops": []}))
        w.data["game_cells"] = sorted(set(W.cells_between(0, 0, 800, 0)) | set(W.cells_between(400, 0, 400, 800)))
        self.assertTrue(core.driven(395, 600))                                          # new cells: asked again
        self.assertEqual(len(core.stations_near(400.0, 650.0)), 2)
        core2, clock2 = self.core(driven_world(W.cells_between(0, 0, 100, 0)))
        core2.feed(sample(clock2.t, 400.0, 650.0), True)
        self.assertIsNone(core2.nearest_station())                                      # none driven: none at all
        self.assertEqual(core2.stations_near(400.0, 650.0), [])

    def test_the_nudge_names_only_a_job_on_driven_road(self):
        w = driven_world(W.cells_between(0, 0, 800, 0))
        core, clock = self.core(w)
        core.net = {"status": "ok", "error": ""}
        bad = {"id": "j-bad", "kind": "delivery", "title": "Undriven job", "base_pay": 100,
               "pickup": {"x": 400, "z": 600, "label": "Ringweg"}, "drops": [{"x": 100, "z": 0, "label": "Nulldorf"}]}
        ok = {"id": "j-ok", "kind": "delivery", "title": "Main road job", "base_pay": 100,
              "pickup": {"x": 700, "z": 0, "label": "Hauptstrasse"}, "drops": [{"x": 100, "z": 0, "label": "Nulldorf"}]}
        core.board = [bad, ok]
        f = Feeder(core, clock, 400.0, 640.0)
        f.stop(A.NUDGE_AFTER_S + 5.0)
        got = [t for _k, t in core.toasts if "open today" in t]
        self.assertEqual(len(got), 1, core.toasts)
        self.assertTrue(got[0].startswith("1 job open today. Nearest: Main road job"), got[0])

    def test_the_hud_watches_the_active_cameras_and_warns_earlier_at_speed(self):
        core, _, clock = make_core()
        self.assertEqual([(c["x"], c["z"]) for c in core.cam_list], [(600.0, 0.0)])
        self.assertEqual([round(d) for d, _c in core.cams_near(400.0, 0.0, 800.0)], [200])
        self.assertEqual(core.cams_near(400.0, 0.0, 150.0), [])
        self.assertEqual(core.cam_warn_m(0), 300.0)
        self.assertEqual(core.cam_warn_m(50), 300.0)                                   # 10 s at 50 km/h is 139 m
        self.assertAlmostEqual(core.cam_warn_m(150), 150 / 3.6 * 10)
        self.assertEqual(core.cam_warn_m(300), 500.0)
        with mock.patch.object(R, "active_cameras", lambda w, rules=None: []):
            self.assertEqual(A.watched_cameras(core.world, core.rules), [])
        with mock.patch.object(R, "active_cameras", None):                              # an older evo_rp: all of them
            self.assertEqual(len(A.watched_cameras(core.world, core.rules)), len(core.world.cameras))

        def boom(w, rules=None):
            raise ValueError("broken rules")
        with mock.patch.object(R, "active_cameras", boom):
            self.assertEqual(len(A.watched_cameras(core.world, core.rules)), len(core.world.cameras))


# ---------------------------------------------------------------------------------------------------- run_live + make
class FakeShm:
    def __init__(self):
        self.pid = 0

    def read(self, size):
        self.pid += 1
        b = bytearray(size)
        b[0:4] = self.pid.to_bytes(4, "little")
        return bytes(b)


class _Stop(Exception):
    pass


BASE = {"relay_url": "https://chilleddvs.com/webhook/drift", "relay_secret": "S3CRET", "driver_name": "Max",
        "invert_angle": False, "overlay": False, "drag": False, "career": False}


class RunLiveTest(unittest.TestCase):
    def _run(self, c, loops=40, rp_module=None):
        calls = {"n": 0}

        def sleep(_):
            calls["n"] += 1
            if calls["n"] >= loops:
                raise _Stop()

        out = io.StringIO()
        mods = {"evo_rp_app": rp_module} if rp_module is not None else {}
        with mock.patch.object(ed, "open_shm", lambda: (FakeShm(), "fake")), \
                mock.patch.object(ed, "open_graphics", lambda: (None, None)), \
                mock.patch.object(ed, "make_overlay", lambda c: None), \
                mock.patch.object(ed, "make_drag", lambda c, ov: (None, None)), \
                mock.patch.object(ed, "make_menu", lambda *a, **k: (None, None)), \
                mock.patch.dict(sys.modules, mods), \
                mock.patch.object(ed.time, "sleep", sleep), contextlib.redirect_stdout(out):
            with self.assertRaises(_Stop):
                ed.run_live(c)
        return calls["n"], out.getvalue()

    def test_off_never_touches_the_module(self):
        made = []
        fake = types.SimpleNamespace(make=lambda *a: made.append(a))
        for extra in ({}, {"roleplay": False}, {"roleplay": "true"}, {"roleplay": 1}):
            n, out = self._run(dict(BASE, **extra), rp_module=fake)
            self.assertEqual(n, 40)
            self.assertNotIn("ROLEPLAY", out)
            self.assertNotIn("roleplay", out)
        self.assertEqual(made, [])

    def test_a_broken_module_is_one_line(self):
        def boom(*a):
            raise RuntimeError("no world")

        n, out = self._run(dict(BASE, roleplay=True), rp_module=types.SimpleNamespace(make=boom))
        self.assertEqual(n, 40)
        self.assertIn("roleplay disabled: RuntimeError('no world')", out)
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"evo_rp_app": None}), contextlib.redirect_stdout(out):   # missing from the exe
            self.assertIsNone(ed.make_rp({"roleplay": True}, FakeShm()))
        self.assertIn("roleplay disabled", out.getvalue())

    def test_a_crashing_tick_never_stops_the_scorer(self):
        class RP:
            def tick(self, now, kmh):
                raise ValueError("bad sample")

        n, out = self._run(dict(BASE, roleplay=True), loops=60, rp_module=types.SimpleNamespace(make=lambda *a: RP()))
        self.assertEqual(n, 60)
        self.assertEqual(out.count("[roleplay] error: ValueError('bad sample')"), 1)

    def test_the_real_module_without_game_data(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as home:
            c = dict(BASE, roleplay=True, rp_overlay=False, rp_world_url="http://example.invalid/world.json")
            with mock.patch.object(ed, "HERE", tmp), mock.patch.object(ed, "APP_HOME", home):
                n, out = self._run(c, loops=30)
            self.assertEqual(n, 30)
            self.assertIn("ROLEPLAY ON", out)
            self.assertIn("Practice only", out)
            self.assertNotIn("[roleplay] ", out.replace("[roleplay] the map could not load", ""))
            self.assertEqual(os.listdir(tmp), [])                                  # nothing written without a drive
            self.assertEqual(os.listdir(home), [])                                 # 6.1 r3: nor in the app's folder
        self.assertEqual(NET_CALLS, [])


class DemoTest(unittest.TestCase):
    def test_headless_demo_drives_a_delivery(self):
        clock = Clock()

        def sleep(s):
            clock.t += s

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mode = A.run_demo({}, ed, tk_ui=False, clock=clock, sleep=sleep, steps=6000, world=world())
        core = mode.core
        self.assertEqual(core.world_src, "made-up demo village")
        self.assertTrue(core.done_today() or core.run is not None, out.getvalue()[-2000:])
        # 2026-12-20 (6.1, contract 3): squares the (demo) website took wait for the career's count (cells.hold)
        self.assertGreater(len(core.cells.mine) + len(core.cells.hold), 5)
        self.assertEqual(len(core.others), 3)
        self.assertIn("Job accepted", out.getvalue())
        self.assertEqual(NET_CALLS, [])
        self.assertEqual(PROCS, [])

    def test_going_on_duty_reaches_the_website_within_a_second(self):
        clock = Clock()                                                             # E2E 20/12: a bust checks the duty there
        w, counted, src = world()
        net = A.DemoRPNet(clock)
        mode = A.RPMode(cfg(), ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0)], t0=clock())), net=net, clock=clock,
                        demo=True, loader=A.DemoLoader(w, counted, src), hud=False, voice=A.Voice(False))
        posted = []
        real = net.post_pos
        net.post_pos = lambda body, cells, moving: (posted.append((clock.t, body["duty"])), real(body, cells, moving))
        for _ in range(40):
            clock.t += 0.25
            mode.tick(clock.t)
        self.assertTrue(posted)
        mode.core.xp = 1000
        net.next_at = clock.t + 9.0                                                 # as if parked: next post 9 s away
        t_on = clock.t
        self.assertTrue(mode.core.set_duty(True)[0])
        for _ in range(8):
            clock.t += 0.25
            mode.tick(clock.t)
        on = [t for t, duty in posted if duty]
        self.assertTrue(on and on[0] - t_on <= 1.3, posted[-4:])


if __name__ == "__main__":
    unittest.main()
