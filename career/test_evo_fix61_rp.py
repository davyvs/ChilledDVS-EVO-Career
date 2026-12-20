"""EVO Roleplay 6.1 round 2 (2026-12-20): the roleplay app's fixes (evo_rp_app.py, evo_rp.py).

ZC-01 (app half): roleplay runs only while the game is on the Eifel free roam online (the static page: track name at
136, online at 86); another track or single player pauses it (one toast, the tank's baseline read again, the map
squares and the job start a new stretch, the job never fails for it); an unreadable page never pauses anything.
F3 (contract 1): "retry" waits like "sent"; only "done" or a definitive refusal ends a claim, with the career's words.
F1 (contract 3): squares the website took wait for the career's count (cells.hold), the oldest confirmed as it grows,
released a day later when it never did. ZC-11: the job nudge says metres under a kilometre, never "0 kilometres".
Review 20/12: the road chains built off the Tk thread (R.warm), places beside driven road in the GPS lists
(R.place_spot), Ctrl+F7 keeps the 2D choice, active_cameras never raises on "active": true, the HUD's names, off-map
dots and the S map's banner. No game, no network (urlopen fails the test), no process started, no Tk window shown.
Round 3 (2026-12-20, 6.1 r3): ZC-07 the refused sign-in words, ZC-06 the roleplay files in APP_HOME (a temp folder
here: test_evo_rp_app.setUpModule; 6.0's files read while the new ones are missing, failed saves said), ZC-05 the
game texts UTF-8 then ANSI (the host's readers when it has them), the static page "1.0" + plausible only, unknown not
sticky (45 s), the paused panel, contract D ("update the app" once a session) and contract B (cells_refused).
Run (from this folder): python -m unittest test_evo_fix61_rp -q"""
import base64
import contextlib
import gzip
import hashlib
import importlib.util
import inspect
import io
import json
import math
import os
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_drift as ed          # noqa: E402
import evo_rp as R              # noqa: E402
import evo_rp_app as A          # noqa: E402
import evo_world as W           # noqa: E402
import test_evo_rp_app as T     # noqa: E402  (the shared helpers: Clock, cfg, sample, make_core, Feeder, world, ...)

Clock, cfg, sample, make_core, Feeder, world, fill = T.Clock, T.cfg, T.sample, T.make_core, T.Feeder, T.world, T.fill


def setUpModule():
    T.setUpModule()             # urlopen and Popen fail the test


def tearDownModule():
    T.tearDownModule()


class View:
    """A stand-in for evo_drift's _ShmView of the static page."""

    def __init__(self, data):
        self.data, self.closed, self.reads = data, False, 0

    def read(self, size):
        self.reads += 1
        if isinstance(self.data, Exception):
            raise self.data
        return bytes(self.data[:size])

    def close(self):
        self.closed = True


class Voice:
    def __init__(self):
        self.said, self.enabled = [], True

    def say(self, text, key=None, every=0.0, now=None):
        self.said.append(text)

    def set_enabled(self, on):
        self.enabled = bool(on)

    def stop(self):
        pass


def probe_page():
    """The static page exactly as the 19/12 probe read it on the Nords server (EVO 0.10.2), written by hand."""
    b = bytearray(4096)
    for off, s in ((0, b"1.0"), (15, b"0.10.2"), (36, b"Free Roam"), (92, b"DEU"), (136, b"Eifel"), (169, b"Freeroam")):
        b[off:off + len(s)] = s
    b[32:36] = (3).to_bytes(4, "little")        # 6.1 r3: the probe's session type (r2 wrote 8 here: not what it read)
    b[84], b[86], b[88] = 1, 1, 1               # static weather, online, one session; track length @204 stays 0.0
    return bytes(b)


def me_map(k, age=0, lst=None, **more):
    mp = dict({"cells": k}, **({"list": lst} if lst is not None else {}))
    return {"known": True, "data_age_s": age, "private": {"roleplay": dict({"map": mp}, **more)}}


def me_kept(core, kept_cells, k=None, kept=None, of=None, age=0):
    """/api/evo-app/me with the 6.1 engine's map block (review of round 2): "kept" = the kept counted cells as a bitmap
    over sorted(counted) (evo_career.rp_kept_bits), "kept_of" = which counted set (evo_career.rp_kept_of)."""
    order = sorted(core.counted)
    ix = {x: i for i, x in enumerate(order)}
    b = bytearray((len(order) + 7) >> 3)
    for c in kept_cells:
        b[ix[c] >> 3] |= 1 << (ix[c] & 7)
    bits = base64.b64encode(bytes(b)).decode("ascii") if kept_cells else ""
    mp = {"cells": len(kept_cells) if k is None else k, "kept": bits if kept is None else kept,
          "kept_of": hashlib.sha256("\n".join(order).encode("utf-8")).hexdigest()[:12] if of is None else of}
    return {"known": True, "data_age_s": age, "private": {"roleplay": {"map": mp}}}


def do_delivery(core, clock, kind="delivery"):
    """Accept the board's first one-drop delivery and drive it (as test_evo_rp_app's whole delivery). -> the job."""
    core.refresh_board()
    core._drain()
    job = next(j for j in core.board if j["kind"] == kind and len(j["drops"]) == 1 and j["id"] not in core.done_today())
    pk, d = job["pickup"], job["drops"][0]
    to_pick = [tuple(p) for p in core.world.route((d["x"], d["z"]), (pk["x"], pk["z"])).points]
    f = Feeder(core, clock, d["x"], d["z"])
    assert core.accept(job["id"], clock.t) == (True, ""), core.toasts
    f.path(to_pick[1:] + [(pk["x"], pk["z"])])
    f.stop()
    f.path([tuple(p) for p in core.world.route((pk["x"], pk["z"]), (d["x"], d["z"])).points[1:]] + [(d["x"], d["z"])])
    f.stop()
    assert core.run is None and core.last_job[1]["status"] == "done", core.toasts
    return job


# ---------------------------------------------------------------------------------------------------- ZC-01: the page
class StaticPageTest(unittest.TestCase):
    def test_the_probe_page(self):
        st = A.parse_static(probe_page())
        self.assertEqual(st, {"track": "Eifel", "layout": "Freeroam", "session": "Free Roam", "online": True,
                              "game": "0.10.2"})
        self.assertEqual(A.static_place(st), "eifel")
        self.assertEqual(A.parse_static(A.static_page()), st)                       # the demo's page is the same
        self.assertEqual(len(A.static_page()), A.S_SIZE)

    def test_nothing_usable_is_unknown_never_away(self):
        z = bytes(4096)
        other = bytearray(probe_page())
        other[0:3] = b"2.0"                                                         # another page format
        junk = bytes((i * 37 + 11) % 256 for i in range(4096))
        notrack = bytearray(probe_page())
        notrack[136:141] = bytes(5)
        for b in (None, b"", probe_page()[:100], z, bytes(other), junk, bytes(notrack), "text", 42):
            self.assertIsNone(A.parse_static(b), b if not isinstance(b, (bytes, bytearray)) else b[:8])
            self.assertIsNone(A.static_place(A.parse_static(b)))

    def test_another_track_or_single_player_is_away(self):
        self.assertEqual(A.static_place(A.parse_static(A.static_page("Spa", layout="GP", session="Practice"))), "away")
        self.assertEqual(A.static_place(A.parse_static(A.static_page("Monza"))), "away")
        self.assertEqual(A.static_place(A.parse_static(A.static_page("Eifel", online=False))), "away")
        odd = bytearray(probe_page())
        odd[86] = 7                                                                 # online not readable: not away
        self.assertIsNone(A.parse_static(bytes(odd)))                               # 6.1 r3: not a page it knows
        self.assertIsNone(A.static_place(A.parse_static(bytes(odd))))
        for name in ("eifel_freeroam", "EIFEL", "N\u00fcrburgring Nordschleife", "Nurburgring Nords"):
            self.assertEqual(A.static_place(A.parse_static(A.static_page(name))), "eifel", name)

    def test_the_gate_opens_the_page_again_and_never_pauses_on_doubt(self):
        self.assertEqual(A.EifelGate(None).read(0.0), "unknown")
        calls, got = [], [(None, None)]

        def opener():
            calls.append(1)
            return got[0]
        g = A.EifelGate(opener)
        self.assertEqual(g.read(100.0), "unknown")                                  # no game yet
        self.assertEqual(g.read(101.0), "unknown")
        self.assertEqual(len(calls), 1)                                             # looked for every STATIC_OPEN_S
        v = View(A.static_page("Spa"))
        got[0] = (v, "Local\\acevo_pmf_static")
        self.assertEqual(g.read(100.0 + A.STATIC_OPEN_S), "away")
        self.assertEqual(len(calls), 2)
        self.assertEqual(g.info["track"], "Spa")
        v.data = probe_page()
        self.assertEqual(g.read(106.0), "eifel")                                    # read every sample
        v.data = bytes(4096)
        self.assertEqual(g.read(106.1), "eifel")                # 6.1 r3: a session being set up keeps the last place
        v.data = OSError("gone")
        self.assertEqual(g.read(106.2), "eifel")
        self.assertEqual(g.read(106.0 + A.STATIC_STICKY_S), "eifel")
        self.assertEqual(g.read(106.1 + A.STATIC_STICKY_S), "unknown")              # ... for 45 s, then unknown
        self.assertEqual(len(calls), 2)
        g.close()
        self.assertTrue(v.closed)

        def boom():
            raise OSError("no access")
        self.assertEqual(A.EifelGate(boom).read(0.0), "unknown")


# ---------------------------------------------------------------------------------------------------- ZC-01: the core
class AwayTest(unittest.TestCase):
    def test_away_runs_nothing_and_says_it_once(self):
        core, sent, clock = make_core()
        f = Feeder(core, clock, 0.0, 0.0, fuel=20.0)
        f.to(100.0, 0.0, kmh=40.0)
        mine, n = set(core.cells.mine), len(sent)
        core.others = [{"name": "Kai.R", "x": 120.0, "z": 0.0}]                    # the last pos answer
        core.wanted_list = [{"name": "Kai.R", "d": 20.0, "v": 0.0}]
        self.assertTrue(core.set_away(True, clock.t))
        self.assertEqual((core.others, core.wanted_list, core.bust_targets()), ([], [], []))   # nobody to show or bust
        self.assertFalse(core.set_away(True, clock.t))
        self.assertEqual([t for _k, t in core.toasts if t == A.AWAY_TEXT], [A.AWAY_TEXT])
        self.assertEqual(core.status_line(), ("warn", A.AWAY_TEXT))
        self.assertTrue(A.AWAY_TEXT.lower().startswith("roleplay paused: not on the chilleddvs eifel free roam"))
        f.to(800.0, 0.0, kmh=130.0)                                                 # past the camera at x 600 (limit 50)
        fill(core, clock, f, f.fuel, f.fuel + 25.0)                                 # the other session's tank rises
        self.assertEqual(len(sent), n)                                              # no fine, no refuel
        self.assertEqual(core.cells.mine, mine)                                     # no map squares
        self.assertEqual(core.cells.pending, [c for c in core.cells.pending if c in mine])
        self.assertIsNone(core.sample)
        self.assertFalse(core.live)
        self.assertEqual(core.pos_body(clock.t), (None, []))                        # nothing posted
        self.assertFalse(core.accept("x", clock.t)[0])
        self.assertIn("paused", core.toasts[-1][1])
        self.assertTrue(core.set_away(False, clock.t))
        self.assertNotEqual(core.status_line()[1], A.AWAY_TEXT)
        self.assertEqual([t for _k, t in core.toasts if t == A.AWAY_TEXT], [A.AWAY_TEXT])   # coming back: no toast

    def test_the_tank_is_read_again_after_a_session_change(self):
        for away in (True, False):
            core, sent, clock = make_core()
            f = Feeder(core, clock, 100.0, 0.0, fuel=20.0)
            f.stop(5.0)
            if away:
                core.set_away(True, clock.t)
            f.fuel = 45.0                                                           # the other session's tank
            f.stop(5.0)
            if away:
                core.set_away(False, clock.t)
            f.stop(10.0)                                                            # back on the Eifel, 45 L
            fuel = [p for a, p, _l in sent if a == "rp_fuel"]
            if away:
                self.assertEqual(fuel, [])                                          # never a refill
            else:                                                                   # (without the gate: 25 L charged)
                self.assertEqual([p["litres"] for p in fuel], [25.0])

    def test_the_map_squares_start_a_new_stretch(self):
        core, sent, clock = make_core()
        f = Feeder(core, clock, 0.0, 0.0)
        f.to(100.0, 0.0, kmh=40.0)
        core.set_away(True, clock.t)
        clock.t += 1.0
        core.set_away(False, clock.t)
        f.x = 400.0                                                                 # 300 m on: no squares between
        f.stop(1.0)
        between = {R.cell_id(x, 0.0, R.CELL_M) for x in range(160, 360, 10)}
        self.assertFalse(between & core.cells.mine, sorted(between & core.cells.mine))
        self.assertIn(R.cell_id(400.0, 0.0, R.CELL_M), core.cells.mine)

    def test_the_job_is_paused_never_failed(self):
        core, sent, clock = make_core()
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")
        f = Feeder(core, clock, 0.0, 0.0)
        self.assertTrue(core.accept(job["id"], clock.t)[0])
        f.to(100.0, 0.0, kmh=50.0)
        km = core.run.km_total
        core.set_away(True, clock.t)                                                # a short hop to another session
        clock.t += 1.0
        core.feed(sample(clock.t, 5000.0, 5000.0, 80.0), True)
        core.set_away(False, clock.t)
        f.x = 550.0                                                                 # 450 m on within 2 s: no teleport
        f.stop(1.0)
        self.assertFalse(core.run.finished, core.run.reason)
        self.assertLess(core.run.km_total - km, 0.05)                               # the jump is no km
        core.set_away(True, clock.t)                                                # 700 s away (idle limit 600 s)
        for _ in range(70):
            clock.t += 10.0
            core.feed(sample(clock.t, 5000.0, 5000.0, 80.0), True)
        self.assertFalse(core.run.finished, core.run.reason)
        core.set_away(False, clock.t)
        f.stop(1.0)
        self.assertFalse(core.run.finished, core.run.reason)                        # not "abandoned" for the time away
        self.assertFalse([t for _k, t in core.toasts if "failed" in t.lower() or "ended" in t.lower()], core.toasts)
        self.assertNotIn("rp_job", [a for a, _p, _l in sent])

    def test_the_course_and_a_job_cannot_start_while_away(self):
        core, sent, clock = make_core()
        Feeder(core, clock, 0.0, 0.0)
        core.refresh_board()
        core._drain()
        core.set_away(True, clock.t)
        job = next(j for j in core.board if j["kind"] == "delivery")
        ok, why = core.accept(job["id"], clock.t)
        self.assertFalse(ok)
        self.assertIn("Eifel free roam", why)
        if core.course_info():
            ok, why = core.start_course(clock.t)
            self.assertFalse(ok)
            self.assertIn("paused", why)

    def test_the_mode_reads_the_gate_before_each_sample(self):
        clock = Clock()
        w, counted, src = world()
        v = View(probe_page())
        gate = A.EifelGate(lambda: (v, "acevo_pmf_static"))
        mode = A.RPMode(cfg(), ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0)], t0=clock())), net=A.DemoRPNet(clock),
                        clock=clock, demo=True, loader=A.DemoLoader(w, counted, src), hud=False, voice=A.Voice(False),
                        gate=gate)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            for i in range(40):
                clock.t += 0.15
                if i == 10:
                    v.data = A.static_page("Spa")
                if i == 25:
                    v.data = bytes(4096)                    # loading: 6.1 r3: the last place (away) holds for 45 s
                mode.tick(clock.t, 50.0)
                if i == 15:
                    self.assertTrue(mode.core.away)
                    self.assertIsNone(mode.core.sample)
            self.assertTrue(mode.core.away)
            clock.t += A.STATIC_STICKY_S                                            # unknown for longer: runs again
            for i in range(5):
                clock.t += 0.15
                mode.tick(clock.t, 50.0)
            self.assertFalse(mode.core.away)
            self.assertIsNotNone(mode.core.sample)
            mode.close()
        self.assertTrue(v.closed)
        self.assertEqual(T.NET_CALLS, [])

    def test_make_opens_the_static_page_read_only(self):
        names = []
        v = View(A.static_page("Spa"))

        def open_named(ns):
            names.append(list(ns))
            return v, ns[0]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ed, "HERE", tmp), \
                mock.patch.object(ed, "open_named", open_named), contextlib.redirect_stdout(out):
            c = {"roleplay": True, "rp_overlay": False, "rp_world_url": "http://example.invalid/world.json"}
            mode = A.make(c, ed, T.FakeShm())
            self.assertIsInstance(mode.gate, A.EifelGate)
            self.assertEqual(mode.gate.read(1000.0), "away")
            self.assertEqual(names, [A.STATIC_SHM_NAMES])
            self.assertNotIn("acpmf_static", A.STATIC_SHM_NAMES)                    # AC1's page is UTF-16: not ours
            mode.close()
            self.assertTrue(v.closed)
        with mock.patch.object(ed, "open_named", lambda ns: (None, None)):          # no game: never paused
            self.assertEqual(A.EifelGate(lambda: ed.open_named(A.STATIC_SHM_NAMES)).read(0.0), "unknown")
        self.assertEqual(T.NET_CALLS, [])

    def test_the_demo_goes_away(self):
        clock = Clock()

        def sleep(s):
            clock.t += s
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mode = A.run_demo({}, ed, tk_ui=False, clock=clock, sleep=sleep, steps=300, world=world(), away_after=12.0)
        core = mode.core
        self.assertTrue(core.away)
        self.assertEqual(core.status_line(), ("warn", A.AWAY_TEXT))
        self.assertTrue(core.run is not None and not core.run.finished or core.done_today(), out.getvalue()[-1500:])
        self.assertEqual(mode.gate.info["track"], "Spa")
        self.assertEqual(T.NET_CALLS, [])


# ---------------------------------------------------------------------------------------------------- F3 (contract 1)
class OutboxTest(unittest.TestCase):
    def test_retry_waits_like_sent_and_done_pays(self):
        core, sent, clock = make_core()
        job = do_delivery(core, clock)
        cid = "cid%d" % len(sent)
        self.assertEqual(sent[-1][0], "rp_job")
        self.assertEqual(core.pending[cid]["day"], core.day)
        for state in ("sending", "queued", "sent", "retry", "retry"):
            clock.t += 30.0
            core.settle([{"cid": cid, "state": state, "result": "chilleddvs.com unreachable"}])
            self.assertIn(cid, core.pending, state)
            self.assertIn(job["id"], core.done_today())
            self.assertTrue(core.claim_waiting(job["id"]))
        self.assertFalse([t for _k, t in core.toasts if "not paid" in t.lower() or "refused" in t.lower()])
        core.settle([{"cid": cid, "state": "done", "result": "paid"}])
        self.assertNotIn(cid, core.pending)
        self.assertFalse(core.claim_waiting(job["id"]))
        self.assertIn(job["id"], core.done_today())

    def test_a_refusal_shows_the_careers_words_and_opens_the_job_again(self):
        core, sent, clock = make_core()
        job = do_delivery(core, clock)
        cid = "cid%d" % len(sent)
        core.settle([{"cid": cid, "state": "failed",
                      "result": "job not paid: the drive took longer than the time that was sent"}])
        self.assertNotIn(cid, core.pending)
        self.assertIn(("err", "Job not paid: the drive took longer than the time that was sent"), list(core.toasts))
        self.assertNotIn(job["id"], core.done_today())                              # open again
        job2 = do_delivery(core, clock)
        cid2 = "cid%d" % len(sent)
        core.settle([{"cid": cid2, "state": "failed", "result": "you already did that job"}])
        self.assertIn(job2["id"], core.done_today())                                # paid before: stays done
        self.assertIn(("err", "Job not paid: you already did that job"), list(core.toasts))

    def test_a_refused_fine_stops_counting(self):
        core, sent, clock = make_core()
        f = Feeder(core, clock, 300.0, 0.0)
        f.to(700.0, 0.0, kmh=90.0)                                                  # the camera at x 600, limit 50
        cid = "cid%d" % len(sent)
        self.assertEqual(sent[-1][0], "rp_fine")
        self.assertEqual(core.fines[-1]["cid"], cid)
        self.assertGreater(core.own_wanted(clock.t), 0)
        core.settle([{"cid": cid, "state": "retry", "result": ""}])
        self.assertGreater(core.own_wanted(clock.t), 0)
        core.settle([{"cid": cid, "state": "failed", "result": "refused: roleplay only counts on the ChilledDVS Eifel "
                                                               "free roam (the Nords server)"}])
        self.assertTrue(core.fines[-1]["voided"])
        self.assertEqual(core.own_wanted(clock.t), 0)
        self.assertTrue(any(t.startswith("Speed camera fine not booked: roleplay only counts") for _k, t in core.toasts))

    def test_a_waiting_claim_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rp_state.json")
            core, sent, clock = make_core(state_path=path)
            job = do_delivery(core, clock)
            cid = "cid%d" % len(sent)
            core.save()
            with open(path, encoding="utf-8") as fh:
                st = json.load(fh)
            self.assertEqual(st["wait"][cid]["job_id"], job["id"])
            self.assertNotIn("at", st["wait"][cid])
            core2, _, _ = make_core(state_path=path, clock=clock)
            self.assertEqual(core2.pending[cid]["kind"], "job")
            self.assertTrue(core2.claim_waiting(job["id"]))
            core2.settle([{"cid": cid, "state": "retry"}])
            self.assertTrue(core2.claim_waiting(job["id"]))
            core2.settle([{"cid": cid, "state": "failed", "result": "job not paid: the website saw 0.2 km"}])
            self.assertNotIn(job["id"], core2.done_today())
            clock.t += 1.0
            core2.save()
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["wait"], {})

    def test_a_claim_the_menu_no_longer_lists_is_forgotten_late(self):
        core, sent, clock = make_core()
        core.pending["cidX"] = {"kind": "job", "job_id": "j1", "day": core.day, "at": clock.t}
        clock.t += A.PENDING_LOST_S - 5
        core.settle([])
        self.assertIn("cidX", core.pending)
        clock.t += 10
        core.settle([])
        self.assertNotIn("cidX", core.pending)

    def test_the_jobs_page_says_waiting(self):
        try:
            root = T.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")
        saved = (dict(ed.MENU_SCREENS), dict(ed.MENU_ART))
        try:
            clock = Clock()
            mode, mnet = T.demo_menu(root, clock)
            rp = T.rp_mode(mode, mnet, clock)
            rp.tick(clock.t)
            core = rp.core
            core.board = R.make_jobs(core.world, core.rules, core.day, "", routes=False)
            job = next(j for j in core.board if j["kind"] == "delivery")
            core.done.setdefault(core.day, set()).add(job["id"])
            core.pending["cidW"] = {"kind": "job", "job_id": job["id"], "day": core.day, "at": clock.t}

            def texts():
                mode.go("rp_jobs")
                mode.ui.render()
                cv = mode.ui.cv
                return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
            self.assertIn("WAITING", texts())
            core.settle([{"cid": "cidW", "state": "done", "result": "paid"}])
            got = texts()
            self.assertNotIn("WAITING", got)
            self.assertIn("DONE", got)
        finally:
            ed.MENU_SCREENS.clear()
            ed.MENU_SCREENS.update(saved[0])
            ed.MENU_ART.clear()
            ed.MENU_ART.update(saved[1])


# ---------------------------------------------------------------------------------------------------- F1 (contract 3)
class CellHoldTest(unittest.TestCase):
    def drive_and_post(self, core, clock, x0=0.0, x1=400.0):
        f = Feeder(core, clock, x0, 0.0)
        f.to(x1, 0.0, kmh=50.0)
        body, cells = core.pos_body(clock.t)
        self.assertTrue(cells)
        core.on_pos(200, {"ok": True, "cells_taken": len(cells), "cells_refused": []}, cells)
        return f, [c for c in cells if c in core.counted]

    def test_taken_squares_wait_for_the_career_and_are_never_sent_twice(self):
        core, sent, clock = make_core()
        f, held = self.drive_and_post(core, clock)
        self.assertGreater(len(held), 3)
        for c in held:
            self.assertIn(c, core.cells.hold)
            self.assertNotIn(c, core.cells.mine)
        f.to(0.0, 0.0, kmh=50.0)                                                    # the same road again
        self.assertFalse(set(core.cells.pending) & set(held))
        self.assertGreater(core.map_pct(), core.cells.pct())                         # shown as driven meanwhile

    def test_the_count_confirms_the_oldest_and_a_day_releases_the_rest(self):
        core, sent, clock = make_core()
        core.update_me(me_map(0))
        self.assertEqual(core._kc, 0)
        f, held = self.drive_and_post(core, clock)
        t_take = clock.t
        clock.t += 120.0
        core.update_me(me_map(3, age=30))                                           # the career kept 3 by its export
        got = [c for c in held if c in core.cells.mine]
        self.assertEqual(len(got), 3)
        self.assertEqual(len(core.cells.hold), len(held) - 3)
        core.update_me(me_map(3, age=30))                                           # the same count: nothing more
        self.assertEqual(len(core.cells.hold), len(held) - 3)
        clock.t = t_take + A.CELL_CONFIRM_S + 20.0                                  # a day on, but the export is old
        core.update_me(me_map(3, age=3600))
        self.assertEqual(len(core.cells.hold), len(held) - 3)
        core.update_me(me_map(3, age=10))                                           # a fresh export a day later
        self.assertEqual(core.cells.hold, {})
        rest = [c for c in held if c not in got]
        self.assertTrue(any(f"{len(rest)} map squares the career did not keep" in t for _k, t in core.toasts), core.toasts)
        for c in rest:
            self.assertNotIn(c, core.cells.mine)
        f.path([(420.0, 0.0), (0.0, 0.0)], kmh=50.0)                                # driven again: sent again
        self.assertTrue(set(rest) <= set(core.cells.pending), (rest, core.cells.pending))

    def test_the_careers_list_decides_when_it_is_sent(self):
        core, sent, clock = make_core()
        core.update_me(me_map(0))
        f, held = self.drive_and_post(core, clock)
        clock.t += 60.0
        core.update_me(me_map(1, lst=[held[-1], "999:999"]))
        self.assertIn(held[-1], core.cells.mine)
        self.assertEqual(set(core.cells.hold), set(held[:-1]))

    def test_the_engines_kept_bitmap_decides_like_the_list(self):
        """Review of round 2: the 6.1 engine sends its list as "kept" over the counted set; the app uses it when that
        set is its own (kept_of), so the cut at the daily cap confirms the right square, not the oldest one."""
        core, sent, clock = make_core()
        core.update_me(me_map(0))
        f, held = self.drive_and_post(core, clock)
        last = max(held)                                                            # the count would confirm min(held)
        clock.t += 60.0
        core.update_me(me_kept(core, [last]))
        self.assertIn(last, core.cells.mine)
        self.assertEqual(set(core.cells.hold), set(held) - {last})
        core.update_me(me_kept(core, [last], k=5000))                               # the list, not the count, decides
        self.assertEqual(set(core.cells.hold), set(held) - {last})
        clock.t += A.CELL_CONFIRM_S + 120.0
        core.update_me(me_kept(core, [last], age=5))                                # a day on: the rest drive again
        self.assertEqual(core.cells.hold, {})
        self.assertFalse((set(held) - {last}) & core.cells.mine)
        path = os.path.join(HERE, "evo_career.py")                                  # the engine's own encoder
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("evo_career_fix61_rp", path)
            ec = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ec)
            order = sorted(core.counted)
            mp = me_kept(core, [last, held[0]])["private"]["roleplay"]["map"]
            self.assertEqual(mp["kept_of"], ec.rp_kept_of(order))
            self.assertEqual(mp["kept"], ec.rp_kept_bits([last, held[0]], {x: i for i, x in enumerate(order)},
                                                         len(order)))
            self.assertEqual(core._career_cells(mp), ec.rp_kept_cells(mp["kept"], order))

    def test_a_bitmap_over_another_set_or_broken_leaves_it_to_the_count(self):
        for bad in ({"of": "0123456789ab"}, {"kept": "%%%not base64"}, {"kept": "AAAA"}, {"of": ""}, {"kept": 7}):
            core, sent, clock = make_core()
            core.update_me(me_map(0))
            f, held = self.drive_and_post(core, clock)
            clock.t += 60.0
            core.update_me(me_kept(core, [max(held)], **bad))
            self.assertIn(min(held), core.cells.mine, bad)                          # the count: the oldest (ties: id)
            self.assertIn(max(held), core.cells.hold, bad)
        core, sent, clock = make_core()
        core.update_me(me_map(0))
        f, held = self.drive_and_post(core, clock)
        core.update_me(me_kept(core, [], k=0))                                      # the career has none of them yet
        self.assertEqual(set(core.cells.hold), set(held))
        core2, _, _ = make_core(with_world=False)
        self.assertIsNone(core2._career_cells(me_kept(core, [held[0]])["private"]["roleplay"]["map"]))   # no map

    def test_a_refusal_frees_a_held_square(self):
        core, sent, clock = make_core()
        f, held = self.drive_and_post(core, clock)
        core.on_pos(200, {"ok": True, "cells_taken": 0, "cells_refused": [held[0], "5:5"]}, [])
        self.assertNotIn(held[0], core.cells.hold)
        self.assertNotIn(held[0], core.cells.mine)
        self.assertNotIn("5:5", core.cells.mine)

    def test_a_career_with_all_of_ours_confirms_at_once(self):
        core, sent, clock = make_core()
        core.update_me(me_map(0))
        f, held = self.drive_and_post(core, clock)
        clock.t += 60.0
        core.update_me(me_map(5000, age=5))                                         # a new PC: the career has far more
        self.assertEqual(core.cells.hold, {})
        self.assertTrue(set(held) <= core.cells.mine)

    def test_hold_and_count_survive_a_restart_and_wait_for_the_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rp_state.json")
            core, sent, clock = make_core(state_path=path)
            core.update_me(me_map(100))
            f, held = self.drive_and_post(core, clock)
            self.assertLess(len(held), 100)
            core.save()
            core2, _, _ = make_core(state_path=path, clock=clock, with_world=False)
            self.assertEqual(set(core2.cells.hold), set(held))
            self.assertFalse(set(held) & core2.cells.mine)
            self.assertEqual(core2._kc, 100)
            clock.t += 60.0
            core2.update_me(me_map(100, age=5))                                     # no map yet: no judgement at all
            self.assertEqual(set(core2.cells.hold), set(held))
            w, counted, src = world()
            core2.set_world(w, counted, src)
            self.assertEqual(set(core2.cells.hold), set(held))                      # kept over the new tracker
            core2.update_me(me_map(100, age=5))                                     # the career has more than ours
            self.assertEqual(core2.cells.hold, {})
            self.assertTrue(set(held) <= core2.cells.mine)

    def test_the_map_page_draws_waiting_squares(self):
        try:
            root = T.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")
        saved = (dict(ed.MENU_SCREENS), dict(ed.MENU_ART))
        try:
            clock = Clock()
            mode, mnet = T.demo_menu(root, clock)
            rp = T.rp_mode(mode, mnet, clock)
            rp.tick(clock.t)
            core = rp.core
            held = sorted(core.counted)[:4]
            core.cells.held(held, clock.t)
            mode.go("rp_map")
            mode.ui.render()
            cv = mode.ui.cv
            texts = " ".join(cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text")
            self.assertIn("+4 waiting for the career", texts.replace("\n", " "))
        finally:
            ed.MENU_SCREENS.clear()
            ed.MENU_SCREENS.update(saved[0])
            ed.MENU_ART.clear()
            ed.MENU_ART.update(saved[1])


# ---------------------------------------------------------------------------------------------------- ZC-11
class NudgeVoiceTest(unittest.TestCase):
    def test_say_far(self):
        for m, want in ((0, "about 100 metres"), (49, "about 100 metres"), (260, "about 300 metres"),
                        (949, "about 900 metres"), (950, "about 1 kilometre"), (1499, "about 1 kilometre"),
                        (1500, "about 2 kilometres"), (4200, "about 4 kilometres"), (-5, "about 100 metres"),
                        (None, "about 100 metres")):
            self.assertEqual(A.say_far(m), want, m)
            self.assertNotIn("0 kilometres", A.say_far(m))

    def test_the_nudge_says_metres_near_by(self):
        for px, words, km in ((300.0, "about 300 metres away", "0.3 km"), (780.0, "about 800 metres away", "0.8 km"),
                              (4200.0, "about 4 kilometres away", "4.2 km")):
            voice = Voice()
            core, sent, clock = make_core(voice=voice)
            core.board = [{"id": "j-1", "kind": "delivery", "title": "Bakery run", "base_pay": 100,
                           "pickup": {"x": px, "z": 0.0, "label": "Hauptstrasse"},
                           "drops": [{"x": 100.0, "z": 0.0, "label": "Testdorf"}]}]
            Feeder(core, clock, 0.0, 0.0).stop(A.NUDGE_AFTER_S + 5.0)
            said = [t for t in voice.said if "open today" in t]
            self.assertEqual(said, [f"1 job open today. The nearest is {words}."], voice.said)
            shown = [t for _k, t in core.toasts if "open today" in t]
            self.assertIn(f"about {km} from you", shown[0])


# ---------------------------------------------------------------------------------------------------- review: warm
def eifel_like(seed_cells=True):
    roads = [{"pts": [[0, 0], [400, 0], [800, 0]], "c": 3, "sp": 70, "name": "Hauptstrasse"},
             {"pts": [[300, 0], [300, 200], [300, 400]], "c": 4, "sp": 50, "name": "Seitenweg"},
             {"pts": [[800, 0], [800, 400]], "c": 5, "sp": 50, "name": "Bachweg"}]
    baked = sorted(set(W.cells_between(0, 0, 800, 0))) if seed_cells else None
    return W.make_test_world(roads, places=[("Seitendorf", 300, 120, "town"), ("Fernhof", 300, 380, "village"),
                                            ("Nulldorf", 100, 0, "village")],
                             fuel=[(500, 45, "Nulldorf"), (650, 90, "Seitendorf")],
                             pois=[("bakery", 200, 30), ("hotel", 600, 200)],
                             cameras=[(600, 0, 50, (1, 0)), (200, 0, 50, (-1, 0))], game_cells=baked)


class WarmTest(unittest.TestCase):
    def test_the_loader_warms_off_the_tk_thread(self):
        seen = []

        def warm(w, rules=None):
            seen.append((ld.status, rules is A.LOCAL_RULES, w))
            return True
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, A.WORLD_FILE), "w", encoding="utf-8") as fh:
                json.dump(world()[0].data, fh)
            ld = A.WorldLoader(cfg(), tmp, ed, opener=T._no_network, bg=lambda fn: fn())
            with mock.patch.object(R, "warm", warm):
                ld.start()
            self.assertEqual(ld.status, "ready")
            self.assertEqual([(s, r) for s, r, _w in seen], [("loading", True)])    # before the map is handed over
            self.assertIs(seen[0][2], ld.world)

            def boom(w, rules=None):
                raise MemoryError("no")
            ld2 = A.WorldLoader(cfg(), tmp, ed, opener=T._no_network, bg=lambda fn: fn())
            with mock.patch.object(R, "warm", boom):
                ld2.start()
            self.assertEqual(ld2.status, "ready")                                   # never a failed map for it
            with mock.patch.object(R, "warm", None):                                # an older evo_rp
                self.assertEqual(A.WorldLoader(cfg(), tmp, ed, opener=T._no_network, bg=lambda fn: fn()).start().status,
                                 "ready")

    def test_warm_gives_the_same_results_and_the_tk_thread_builds_nothing(self):
        cold, hot = eifel_like(), eifel_like()
        R.warm(hot, A.LOCAL_RULES)

        def boom(*a, **k):
            raise AssertionError("built on the Tk thread")
        with mock.patch.object(R, "_nodes", boom):
            with self.assertRaises(AssertionError):                                 # (cold: the chains are built here)
                R.active_cameras(cold, A.LOCAL_RULES)
            core = A.RPCore(cfg(), clock=Clock(), bg=lambda fn: fn())
            core.set_world(hot, frozenset(W.counted_cells(hot)), "test")            # CameraWatch, course: from the caches
            got = (R.active_cameras(hot, A.LOCAL_RULES), R.course_for(hot, A.LOCAL_RULES),
                   R.place_spot(hot, 300, 120, 150))
        want = (R.active_cameras(cold, A.LOCAL_RULES), R.course_for(cold, A.LOCAL_RULES),
                R.place_spot(cold, 300, 120, 150))
        self.assertEqual(got, want)
        self.assertEqual(len(R._net(hot)["chains"]), len(R._net(cold)["chains"]))
        self.assertEqual(R._stop_spots(hot), R._stop_spots(cold))


# ---------------------------------------------------------------------------------------------------- review: places
class PlaceReachTest(unittest.TestCase):
    def test_place_spot(self):
        w = eifel_like()
        self.assertEqual(R.place_spot(w, 100, 0), (100.0, 0.0))                     # on driven road: itself
        sx, sz = R.place_spot(w, 300, 120, 150)
        self.assertTrue(R.on_driven_road(w, sx, sz))
        self.assertLessEqual(math.hypot(sx - 300, sz - 120), 150)
        self.assertIsNone(R.place_spot(w, 300, 120, 60))                            # 120 m: too far for a poi
        self.assertIsNone(R.place_spot(w, 300, 380, 150))                           # Fernhof: 380 m off
        self.assertIsNotNone(R.place_spot(w, 500, 45))                              # PLACE_REACH_M (60)
        self.assertIsNone(R.place_spot(w, 650, 90))
        self.assertIsNone(R.place_spot(w, None, 5))
        self.assertEqual(R.place_spot(eifel_like(seed_cells=False), 300, 380), (300.0, 380.0))   # no baked cells

    def test_lists_and_the_route_take_places_beside_driven_road(self):
        w = eifel_like()
        core = A.RPCore(cfg(), clock=Clock(), bg=lambda fn: fn())
        core.set_world(w, frozenset(W.counted_cells(w)), "test")
        self.assertTrue(core.place_ok({"type": "place", "x": 300, "z": 120}))      # 120 m beside the main road
        self.assertFalse(core.place_ok({"type": "poi", "x": 300, "z": 120}))
        self.assertFalse(core.place_ok({"type": "place", "x": 300, "z": 380}))
        self.assertTrue(core.place_ok({"type": "poi", "x": 200, "z": 30}))
        self.assertFalse(core.place_ok({"type": "place", "x": None, "z": 1}))
        self.assertEqual([h["name"] for h in core.stations_near(0, 0)], ["Fuel station Nulldorf"])
        hits = [h for q in ("Seitendorf", "Fernhof") for h in w.find(q, limit=100) if h["type"] == "place"]
        self.assertEqual({h["name"] for h in hits}, {"Seitendorf", "Fernhof"})      # the index has both ...
        self.assertEqual({h["name"] for h in hits if core.place_ok(h)}, {"Seitendorf"})   # ... the GPS lists one
        self.assertTrue(core.set_gps({"type": "place", "name": "Seitendorf", "x": 300, "z": 120}))
        self.assertTrue(R.on_driven_road(w, core.gps["x"], core.gps["z"]))         # the route ends on driven road
        self.assertEqual(core.gps["name"], "Seitendorf")
        self.assertTrue(core.job_driven({"pickup": {"x": 100, "z": 0}, "drops": [{"x": 700, "z": 0}]}))
        self.assertFalse(core.job_driven({"pickup": {"x": 100, "z": 0}, "drops": [{"x": 300, "z": 120}]}))   # stops: exact
        with mock.patch.object(R, "place_spot", None):                              # an older evo_rp: the point itself
            self.assertIsNone(A.place_point(w, 300, 120, 150))
            self.assertEqual(A.place_point(w, 100, 0, 150), (100.0, 0.0))


# ---------------------------------------------------------------------------------------------------- review: smaller
class SmallFixesTest(unittest.TestCase):
    def test_active_cameras_take_any_active_value(self):
        w = eifel_like()
        want = R.active_cameras(w, None)
        for v in (True, "all", 1, None, [], {"driven_only": True}):
            self.assertEqual(R.active_cameras(w, {"cameras": {"active": v}}), want, v)
        self.assertEqual(R.active_cameras(w, {"cameras": True}), want)

    def test_gap_starts_a_new_stretch(self):
        w = eifel_like()
        job = {"id": "j", "kind": "delivery", "pickup": {"x": 700, "z": 0}, "drops": [{"x": 100, "z": 0}],
               "time_limit_s": 900, "base_pay": 100}
        for gap in (False, True):
            run = R.JobRun(job, None, t0=0.0, world=w)
            run.feed(1.0, 0.0, 0.0, 50.0, 0.0)
            run.feed(1.5, 5.0, 0.0, 50.0, 0.0)
            if gap:
                run.gap()
            ev = run.feed(2.0, 500.0, 0.0, 50.0, 0.0)                               # 495 m in 0.5 s
            if gap:
                self.assertEqual(ev, [])
                self.assertFalse(run.finished)
                self.assertLess(run.km_total, 0.01)
            else:
                self.assertEqual(run.reason, "teleport")
        co = R.course_for(w, A.LOCAL_RULES)
        if co:
            cr = R.CourseRun(co, A.LOCAL_RULES, t0=0.0, world=w)
            cr.feed(1.0, 0.0, 0.0, 50.0, 0.0)
            cr.gap()
            self.assertIsNone(cr._prev)

    def test_plan_version_note(self):
        self.assertEqual(R.PLAN_VERSION, 2)                                         # ids: see the note at PLAN_VERSION

    def test_ctrl_f7_keeps_the_2d_choice(self):
        clock = Clock()
        w, counted, src = world()
        mode = A.RPMode(cfg(rp_minimap="heading"), ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0)], t0=clock())),
                        net=A.DemoRPNet(clock), clock=clock, demo=True, loader=A.DemoLoader(w, counted, src),
                        hud=False, voice=A.Voice(False))
        mode.hud = mock.Mock()                                                      # _keys only runs with a HUD
        down = set()
        out = io.StringIO()
        with mock.patch.object(ed, "_key_is_down", lambda vk: vk in down), contextlib.redirect_stdout(out):
            for want in ("3d", "heading", "3d", "heading"):
                down.update({0x11, ed.VK_CODES["F7"]})
                mode._keys()
                down.clear()
                mode._keys()
                self.assertEqual(mode.map_view(), want)
                self.assertEqual(mode.c["rp_minimap"], "heading")

    def near(self, got, want):
        self.assertAlmostEqual(got[0], want[0], places=6, msg=(got, want))
        self.assertAlmostEqual(got[1], want[1], places=6, msg=(got, want))

    def test_edge_dots_point_from_my_car(self):
        M, inset = 260.0, 12.0
        self.near(A.edge_spot((M / 2 + 500, M / 2), M, inset), (M - inset, M / 2))  # 2D: on the circle, to the right
        car = (M / 2, M * 0.74)
        self.near(A.edge_spot((car[0] + 80, car[1]), M, inset, car, M * 0.14), (M - inset, car[1]))   # 3D: level
        self.near(A.edge_spot((car[0], car[1] - 5000), M, inset, car, M * 0.14), (car[0], M * 0.14))  # ahead: horizon
        self.near(A.edge_spot((car[0], car[1] + 900), M, inset, car, M * 0.14), (car[0], M - inset))  # behind: bottom
        old = A.edge_spot((car[0] + 80, car[1]), M, inset)                          # (6.0: from the middle, too low)
        self.assertGreater(old[1], car[1] + 5)
        x, y = A.edge_spot(car, M, inset, car)
        self.assertTrue(inset <= x <= M - inset and inset <= y <= M - inset)

    def test_names_keep_off_my_car(self):
        me = (130.0, 130.0)
        self.assertEqual(A.label_spot(60, 40, 8, 60, 7, me)[2], "w")                # far away: right of the dot
        self.assertEqual(A.label_spot(110, 130, 8, 60, 7, me)[2], "e")              # left of me: the name goes left
        self.assertEqual(A.label_spot(150, 130, 8, 60, 7, me)[2], "w")              # right of me: it stays right
        self.assertEqual(A.label_spot(90, 160, 8, 60, 7, None)[2], "w")


class HudTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = T.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")

    def test_the_paused_map(self):
        clock = Clock()
        core, _, _ = make_core(clock=clock)
        Feeder(core, clock, 0.0, 0.0).to(300.0, 0.0, kmh=60.0)
        for view in ("2d", "3d"):
            hud = A.RPHud(self.root, core, cfg(rp_map_view=view), ed, None, screen=(1920, 1080))
            try:
                core.set_away(True, clock.t)
                hud.render(clock.t)
                texts = [hud.mv.itemcget(i, "text") for i in hud.mv.find_all() if hud.mv.type(i) == "text"]
                self.assertIn("ROLEPLAY PAUSED", texts)
                self.assertIn("not on the Eifel free roam", texts)
                core.set_away(False, clock.t)
                Feeder(core, clock, 300.0, 0.0).to(320.0, 0.0, kmh=60.0)
                hud.render(clock.t)
                texts = [hud.mv.itemcget(i, "text") for i in hud.mv.find_all() if hud.mv.type(i) == "text"]
                self.assertNotIn("ROLEPLAY PAUSED", texts)
            finally:
                hud.destroy()

    def test_the_s_maps_banner_keeps_off_my_car(self):
        clock = Clock()
        core, _, _ = make_core(clock=clock)
        Feeder(core, clock, 0.0, 0.0).to(300.0, 0.0, kmh=60.0)
        for size, room in (("S", True), ("M", False)):
            hud = A.RPHud(self.root, core, cfg(rp_map_view="3d", rp_map_size=size), ed, None, screen=(1920, 1080))
            try:
                hud.render(clock.t)
                k, M = hud.k, hud.lay["M"]
                hud.jv = {"prompt": "Stop at the pickup \u00b7 the passenger gets in", "hold": None, "near": False,
                          "at": False, "side": None}
                hud.mv.delete("dyn")
                hud._banners(clock.t)
                acc = [i for i in hud.mv.find_withtag("dyn") if hud.mv.type(i) == "polygon"
                       and hud.mv.itemcget(i, "fill") == A.HUD_PAL["accent"]]
                self.assertTrue(acc)
                top = min(min(hud.mv.coords(i)[1::2]) for i in acc)
                self.assertGreaterEqual(top, hud._car_y + 1.5 * k, (size, top, hud._car_y))
                if not room:                                                        # M: exactly as before
                    self.assertAlmostEqual(top, M - 6 * k - 40 * k, places=3)
            finally:
                hud.destroy()


# ==================================================================================================== 6.1 round 3
SITE_UPDATE = ("update the app: this version sends no job id, so the website cannot see your jobs and none can be "
               "paid. Download the ChilledDVS Drift app 6.1 from chilleddvs.com/evo/guide#drag")   # _EVO_RP_NOID_TEXT


def text_field(s, n=33, raw=None):
    """A char[n] text field of a game page (zero padded)."""
    b = bytearray(n)
    data = (raw if raw is not None else s.encode("utf-8"))[:n]
    b[:len(data)] = data
    return bytes(b)


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


class R3WordsTest(unittest.TestCase):
    """ZC-07: a refused sign-in points at Sign in with Steam, never at a token to copy or a config file."""

    def test_the_refused_sign_in_line(self):
        core, sent, clock = make_core()
        core.net = {"status": "bad_key", "error": ""}
        self.assertEqual(core.status_line(), ("err", "Sign-in refused: F7 > Settings > Sign in with Steam"))
        src = inspect.getsource(A)
        for gone in ("Drag token refused", "copy it again"):
            self.assertNotIn(gone, src)
        for st in ("ok", "bad_key", "signed_out", "site_off", "offline"):
            core.net = {"status": st, "error": ""}
            line = core.status_line()[1].lower()
            self.assertNotIn("token", line, st)
            self.assertNotIn("config", line, st)


class R3FilesTest(unittest.TestCase):
    """ZC-06: rp_settings.json, rp_state.json and rp_world_cache.json.gz in the app's own folder (host.APP_HOME)."""

    def mode(self, here, clock, demo=False):
        w, counted, src = world()
        return A.RPMode(cfg(), ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0)], t0=clock())), net=A.DemoRPNet(clock),
                        clock=clock, demo=demo, loader=A.DemoLoader(w, counted, src), hud=False, voice=A.Voice(False),
                        here=here)

    def test_the_new_folder_and_60s_files_while_it_has_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            here, home = os.path.join(tmp, "app"), os.path.join(tmp, "home")
            os.makedirs(here)
            old_cells = ["1:1", "2:2"]
            for name, doc in ((A.SETTINGS_FILE, {"rp_voice": True, "rp_map_size": "L"}),
                              (A.STATE_FILE, {"v": 1, "cells": old_cells})):
                with open(os.path.join(here, name), "w", encoding="utf-8") as fh:
                    json.dump(doc, fh)
            before = {n: read_bytes(os.path.join(here, n)) for n in (A.SETTINGS_FILE, A.STATE_FILE)}
            new_set, old_set = os.path.join(home, A.SETTINGS_FILE), os.path.join(here, A.SETTINGS_FILE)
            clock = Clock()
            with mock.patch.object(ed, "APP_HOME", home), mock.patch.object(ed, "HERE", here), \
                    mock.patch.object(ed, "open_named", lambda ns: (None, None)):
                self.assertEqual(A.rp_home(ed, here), home)
                self.assertEqual(A.rp_home(types.SimpleNamespace(), here), here)    # a host without APP_HOME
                c = A.load_rp_settings(cfg(), new_set, old_set)
                self.assertEqual((c["rp_voice"], c["rp_map_size"]), (True, "L"))  # 6.0's, while the new one is missing
                mode = self.mode(here, clock)
                self.assertEqual((mode.settings_path, mode.core.state_path),
                                 (new_set, os.path.join(home, A.STATE_FILE)))
                self.assertTrue(set(old_cells) <= mode.core.cells.mine)            # 6.0's state is read
                self.assertFalse(os.path.exists(home))                             # nothing written yet
                mode.set_setting("rp_map_size", "S")                               # the first save makes the folder
                with open(new_set, encoding="utf-8") as fh:
                    self.assertEqual(json.load(fh), {"rp_voice": True, "rp_map_size": "S"})   # 6.0's others came along
                mode.core.dirty = True
                mode.close()
                with open(os.path.join(home, A.STATE_FILE), encoding="utf-8") as fh:
                    self.assertTrue(set(old_cells) <= set(json.load(fh)["cells"]))
                self.assertEqual({n: read_bytes(os.path.join(here, n)) for n in before}, before)   # never changed
                with open(old_set, "w", encoding="utf-8") as fh:
                    json.dump({"rp_voice": False, "rp_map_size": "M"}, fh)        # now an old file is not read
                c2 = A.load_rp_settings(cfg(), new_set, old_set)
                self.assertEqual((c2["rp_voice"], c2["rp_map_size"]), (True, "S"))
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    m2 = A.make({"roleplay": True, "rp_overlay": False,
                                 "rp_world_url": "http://example.invalid/w.json"}, ed, T.FakeShm())
                self.assertEqual((m2.c["rp_voice"], m2.c["rp_map_size"]), (True, "S"))   # make() reads the new one
                self.assertEqual(m2.settings_path, new_set)
                m2.close()
        self.assertEqual(T.NET_CALLS, [])

    def test_a_failed_save_is_said_once_and_never_lands_next_to_the_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = os.path.join(tmp, "a_file")
            with open(blocker, "w") as fh:
                fh.write("x")
            here = os.path.join(tmp, "app")
            os.makedirs(here)
            clock = Clock()
            with mock.patch.object(ed, "APP_HOME", os.path.join(blocker, "EVO-App")):   # a folder that cannot be made
                mode = self.mode(here, clock)
                mode.set_setting("rp_map_size", "L")
                self.assertEqual(mode.c["rp_map_size"], "L")                       # this session has it
                self.assertIn(("err", A.SETTING_SAVE_FAILED), list(mode.core.toasts))
                self.assertFalse(A.save_rp_setting("rp_voice", True, mode.settings_path, mode.settings_old))
                core = mode.core
                for _ in range(3):
                    core.dirty = True
                    core._save_maybe(clock.t, force=True)
                self.assertEqual([t for _k, t in core.toasts if t == A.STATE_SAVE_FAILED], [A.STATE_SAVE_FAILED])
                self.assertEqual(os.listdir(here), [])                             # nothing next to the app instead
            demo = self.mode(here, clock, demo=True)                               # the demo saves nothing at all
            demo.set_setting("rp_map_size", "S")
            self.assertNotIn(("err", A.SETTING_SAVE_FAILED), list(demo.core.toasts))
            self.assertEqual(os.listdir(here), [])

    def test_the_world_cache(self):
        doc = world()[0].data
        raw = gzip.compress(json.dumps(doc).encode())
        calls = []

        def opener(req, timeout=None):
            calls.append(req)
            return T.Resp(raw)
        c = cfg(rp_world_url="https://chilleddvs.com/evo/world.json")
        load = lambda here: A.WorldLoader(c, here, ed, opener=opener, bg=lambda fn: fn()).start()   # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            here, home = os.path.join(tmp, "app"), os.path.join(tmp, "home")
            os.makedirs(here)
            old = os.path.join(here, A.WORLD_CACHE)
            with open(old, "wb") as fh:                                            # 6.0's copy next to the app
                fh.write(raw)
            with mock.patch.object(ed, "APP_HOME", home):
                ld = load(here)
                self.assertEqual((ld.status, ld.src, len(calls)), ("ready", "downloaded copy", 0))
                self.assertFalse(os.path.exists(home))                             # read, not moved
                with open(old, "wb") as fh:
                    fh.write(b"junk")                                              # 6.0's copy broken: downloaded
                ld = load(here)
                self.assertEqual((ld.status, ld.src, ld.cache_saved, len(calls)), ("ready", "downloaded", True, 1))
                self.assertTrue(os.path.isfile(os.path.join(home, A.WORLD_CACHE)))
                self.assertEqual(read_bytes(old), b"junk")                         # 6.0's file is never touched
                ld = load(here)                                                    # the new copy is the one read now
                self.assertEqual((ld.status, ld.src, len(calls)), ("ready", "downloaded copy", 1))
            os.remove(old)
            blocker = os.path.join(tmp, "a_file")
            with open(blocker, "w") as fh:
                fh.write("x")
            with mock.patch.object(ed, "APP_HOME", os.path.join(blocker, "EVO-App")):   # the copy cannot be saved
                ld = load(here)
                self.assertEqual((ld.status, ld.src, ld.cache_saved, len(calls)), ("ready", "downloaded", False, 2))
                self.assertGreater(len(ld.world.roads), 0)                         # the map works from memory
                self.assertEqual(ld.counted, frozenset(W.counted_cells(W.World(doc))))
                five = sorted(ld.counted)[:5]
                with open(os.path.join(here, "eifel_cells.json"), "w", encoding="utf-8") as fh:
                    json.dump(five, fh)                                            # the zip's list next to the app
                ld = load(here)                                                    # (6.0 found it next to its cache)
                self.assertEqual((ld.status, ld.counted), ("ready", frozenset(five)))
        self.assertEqual(T.NET_CALLS, [])


    def test_a_map_that_could_not_be_saved_is_said(self):
        w, counted, src = world()
        clock = Clock()
        for saved, said in ((False, True), (True, False), (None, False)):
            ld = A.DemoLoader(w, counted, "downloaded")
            ld.cache_saved = saved
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                mode = A.RPMode(cfg(), ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0)], t0=clock())),
                                net=A.DemoRPNet(clock), clock=clock, demo=True, loader=ld, hud=False,
                                voice=A.Voice(False))
                mode._world()
                mode._world()                                                      # said once, with the map
            self.assertIsNotNone(mode.core.world)
            self.assertEqual(out.getvalue().count(A.MAP_NOT_SAVED), 1 if said else 0, saved)


class R3NamesTest(unittest.TestCase):
    """ZC-05: the game's text fields strict UTF-8 first, then the Windows ANSI code page; the host's own readers."""

    def test_utf8_a_cut_letter_and_ansi_are_never_dropped(self):
        self.assertEqual(A._cstr(text_field("J\u00fcrgen \u00c5se"), 0, 33), "J\u00fcrgen \u00c5se")
        cut = ("a" * 31).encode() + "\u00e9".encode("utf-8")[:1]                  # 32 bytes: the last letter cut
        self.assertEqual(A._cname(text_field("", raw=cut), 0, 33), ("a" * 31, "cut"))
        ansi = text_field("", raw=b"J\xfcrgen")                                    # Windows text, not UTF-8
        got, how = A._cname(ansi, 0, 33)
        self.assertIn(how, ("mbcs", "cp1252"))
        self.assertEqual(got, b"J\xfcrgen".decode(how))
        self.assertEqual(len(got), 6)                                              # 6.0 read "Jrgen"
        self.assertEqual(A._cstr(ansi, 0, 33), got)
        self.assertEqual(A._cstr(text_field("x" * 60), 0, 33), "x" * 33)           # a char[33] is never more
        self.assertEqual(A._cstr(text_field("x" * 60), 0, 33, ed), "x" * 33)

    def test_the_hosts_readers_when_it_has_them(self):
        b = bytearray(T.graphics_bytes(car="Ferrari 296 GT3"))
        b[A.G_DRIVER:A.G_DRIVER + 33] = text_field("Chilled")
        b[A.G_DRIVER + 33:A.G_DRIVER + 66] = text_field("", raw=b"D\xfcVS")
        b = bytes(b)
        local = A.parse_graphics(b)
        g = A.parse_graphics(b, ed)
        self.assertEqual(g["driver"], ed.name_from_graphics(b))                    # exactly the app's own name
        self.assertEqual((local["driver"], local["car"]), (g["driver"], g["car"]))     # the local copy agrees
        self.assertEqual((g["car"], len(g["driver"])), ("Ferrari 296 GT3", 12))
        seen = []
        host = types.SimpleNamespace(G_NAME_LEN=33, _cname=lambda bb, off: (seen.append(off), ("HOST", ""))[1],
                                     name_from_graphics=lambda bb: "Host Name")
        self.assertEqual((A.parse_graphics(b, host)["driver"], A.parse_graphics(b, host)["car"]), ("Host Name", "HOST"))
        self.assertIn(A.G_CAR, seen)
        broken = types.SimpleNamespace(G_NAME_LEN=33, _cname=lambda bb, off: 1 / 0, name_from_graphics=lambda bb: 1 / 0)
        self.assertEqual(A.parse_graphics(b, broken), local)                       # a broken host: the local copy

        class Pv:
            def read(self, n):
                return T.physics_bytes()[:n]

        class Gv:
            def read(self, n):
                return b[:n]
        s, _live = A.Telemetry(Pv(), Gv(), ed).read(1.0)
        self.assertEqual((s["driver"], s["car"]), (g["driver"], "Ferrari 296 GT3"))

    def test_the_car_is_its_own_33_bytes(self):
        b = bytearray(T.graphics_bytes(car="x"))
        b[A.G_CAR:A.G_CAR + 38] = b"C" * 33 + b"XYZ\x00\x00"                     # a name that fills its field
        self.assertEqual(A.G_TEXT_N, 33)
        self.assertEqual(A.parse_graphics(bytes(b))["car"], "C" * 33)              # 6.1 r2 read 38: "C" * 33 + "XYZ"
        self.assertEqual(A.parse_graphics(bytes(b), ed)["car"], "C" * 33)


class R3StaticTest(unittest.TestCase):
    """The static page: format "1.0" only and a plausible page; any doubt is unknown, never away."""

    def test_only_1_0_and_a_plausible_page(self):
        good = probe_page()
        self.assertEqual(A.static_place(A.parse_static(good)), "eifel")
        self.assertEqual(struct.unpack_from("<f", good, A.S_LENGTH)[0], 0.0)      # the probe's Eifel says 0 m

        def edit(fn):
            b = bytearray(good)
            fn(b)
            return bytes(b)

        def put_text(off, n, raw):
            return lambda b: b.__setitem__(slice(off, off + n), raw.ljust(n, b"\0")[:n])

        def put(fmt, off, v):
            return lambda b: struct.pack_into(fmt, b, off, v)
        bad = {"format 1.1": put_text(0, 15, b"1.1"), "format 1.0.1": put_text(0, 15, b"1.0.1"),
               "format 1": put_text(0, 15, b"1"), "session type 8": put("<i", 32, 8),
               "session type -2": put("<i", 32, -2), "online 2": lambda b: b.__setitem__(86, 2),
               "length NaN": put("<f", 204, float("nan")), "length inf": put("<f", 204, float("inf")),
               "length -1": put("<f", 204, -1.0), "length 1e7": put("<f", 204, 1e7),
               "layout control": put_text(169, 33, b"Free\x07roam"), "track not UTF-8": put_text(136, 33, b"Eif\xffel"),
               "session cut in a letter": put_text(36, 33, b"Free \xc3")}
        for name, fn in bad.items():
            b = edit(fn)
            self.assertIsNone(A.parse_static(b), name)
            self.assertEqual(A.EifelGate(lambda b=b: (View(b), "x")).read(0.0), "unknown", name)   # never "away"
        ok = {"session type -1": put("<i", 32, -1), "session type 0": put("<i", 32, 0),
              "a real length": put("<f", 204, 20832.0), "no layout": put_text(169, 33, b"")}
        for name, fn in ok.items():
            self.assertEqual(A.static_place(A.parse_static(edit(fn))), "eifel", name)
        self.assertEqual(A.parse_static(A.static_page()), A.parse_static(good))
        self.assertEqual(struct.unpack_from("<i", A.static_page(), A.S_TYPE)[0], 3)
        self.assertEqual(A.static_place(A.parse_static(A.static_page("Spa", stype=1, length=7004.0))), "away")


class R3StickyTest(unittest.TestCase):
    """Unknown is not sticky: a blank page between two "away" readings changes nothing."""

    def test_a_blank_page_between_away_samples_changes_nothing(self):
        core, sent, clock = make_core()
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")
        f = Feeder(core, clock, 0.0, 0.0)
        self.assertTrue(core.accept(job["id"], clock.t)[0])
        f.to(100.0, 0.0, kmh=50.0)
        v = View(probe_page())
        gate = A.EifelGate(lambda: (v, "acevo_pmf_static"))
        self.assertEqual(gate.read(clock.t), "eifel")
        changes, gaps, lifts = [], [], []
        set_away, gap, lift = core.set_away, core.run.gap, core.cells.lift

        def spy(away, now=None):
            r = set_away(away, now)
            if r:
                changes.append(away)
            return r
        core.set_away = spy
        core.run.gap = lambda: (gaps.append(1), gap())[1]
        core.cells.lift = lambda: (lifts.append(1), lift())[1]
        spa = A.static_page("Spa", layout="GP", session="Practice", stype=0, length=7004.0)
        v.data = spa
        tank = None
        for i in range(60):                    # 3 s away, 20 s of a blank page (a session set up), 7 s away again
            clock.t += 0.5
            if i == 6:
                v.data = bytes(4096)
            if i == 46:
                v.data = spa
            core.set_away(gate.read(clock.t) == "away", clock.t)                  # = RPMode._read before each sample
            core.feed(sample(clock.t, 5000.0, 5000.0, 80.0, fuel=10.0 + i), True)    # the other session's car + tank
            if i == 0:
                tank = core.tank
        self.assertEqual(changes, [True])                                          # no flip, so no second toast ...
        self.assertIs(core.tank, tank)                                             # ... no new tank baseline ...
        self.assertEqual((gaps, lifts), ([1], [1]))                                # ... no second job gap or stretch
        self.assertEqual([t for _k, t in core.toasts if t == A.AWAY_TEXT], [A.AWAY_TEXT])
        self.assertFalse(core.run.finished, core.run.reason)
        self.assertNotIn("rp_fuel", [a for a, _p, _l in sent])
        self.assertEqual(A.EifelGate(lambda: (View(bytes(4096)), "x")).read(0.0), "unknown")   # never read: unknown


class R3UpdateTest(unittest.TestCase):
    """Contract D: the website's "update the app": its words once a session, the status line while it says so."""

    def test_update_the_app_once_a_session(self):
        core, sent, clock = make_core()
        ans = {"ok": True, "cells_taken": 0, "status": "update the app", "update": SITE_UPDATE}
        is_update = lambda t: t.lower().startswith("update the app")              # noqa: E731
        core.on_pos(200, dict(ans), [])
        said = [t for _k, t in core.toasts if is_update(t)]
        self.assertEqual(said, ["U" + SITE_UPDATE[1:]])                            # the website's words, whole
        self.assertGreater(len(said[0]), 160)
        self.assertEqual(core.status_line(), ("err", A.UPDATE_LINE))
        for _ in range(5):
            core.on_pos(200, dict(ans), [])                                        # the website keeps sending it
        self.assertEqual(len([t for _k, t in core.toasts if is_update(t)]), 1)
        core.on_pos(200, {"ok": True, "cells_taken": 0}, [])                       # an answer without it
        self.assertNotEqual(core.status_line()[1], A.UPDATE_LINE)
        core.on_pos(200, dict(ans, update=None), [])                               # later again: the line, no toast
        self.assertEqual(core.status_line(), ("err", A.UPDATE_LINE))
        self.assertEqual(len([t for _k, t in core.toasts if is_update(t)]), 1)
        core2, _, _ = make_core()
        core2.on_pos(200, dict(ans, update={"x": 1}), [])                          # no words: the app's own line
        self.assertIn(("err", A.UPDATE_LINE), list(core2.toasts))
        core3, _, _ = make_core()
        n0 = len(core3.toasts)
        core3.on_pos(500, {"status": "update the app", "update": SITE_UPDATE}, [])  # only a 200 ok answer counts
        core3.on_pos(200, {"ok": False, "status": "update the app"}, [])
        self.assertEqual((core3.update_text, len(core3.toasts)), ("", n0))
        self.assertLessEqual(len(A.UPDATE_LINE), 70)


class R3CellsRefusedTest(unittest.TestCase):
    """Contract B: every square the website names in cells_refused is free at once (driven again, sent again)."""

    def test_every_named_square_is_free_at_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rp_state.json")
            core, sent, clock = make_core(state_path=path)
            core.update_me(me_map(0))
            f = Feeder(core, clock, 0.0, 0.0)
            f.to(400.0, 0.0, kmh=50.0)
            body, cells = core.pos_body(clock.t)
            core.on_pos(200, {"ok": True, "cells_taken": len(cells), "cells_refused": []}, cells)
            held = sorted(c for c in cells if c in core.counted)
            self.assertGreater(len(held), 4)
            clock.t += 60.0
            core.update_me(me_map(2, age=5))                                       # the count moves 2 into mine
            confirmed = sorted(c for c in held if c in core.cells.mine)
            self.assertEqual(len(confirmed), 2)
            waiting = sorted(core.cells.hold)
            uncounted = "9999:9999"
            core.cells.mine.add(uncounted)                                         # an uncounted square sent before
            queued = waiting[-1]                                                   # released and driven again since
            core.cells.drop([queued])
            core.cells.mine.add(queued)
            core.cells.pending.append(queued)
            core.dirty = False
            named = [waiting[0], confirmed[0], uncounted, queued, 7, None, "not-a-cell", waiting[0]]
            core.on_pos(200, {"ok": True, "cells_taken": 0, "cells_refused": named}, [])
            for c in (waiting[0], confirmed[0]):                                   # free at once (a confirmed one too)
                self.assertNotIn(c, core.cells.hold)
                self.assertNotIn(c, core.cells.mine)
            self.assertIn(uncounted, core.cells.mine)                              # never counts: not sent again for it
            self.assertEqual((queued in core.cells.mine, core.cells.pending.count(queued)), (True, 1))   # its own post
            self.assertFalse(set(core.cells.hold) & core.cells.mine)               # the ledger stays consistent
            self.assertEqual(set(core.cells.hold), set(waiting[1:]) - {queued})
            self.assertTrue(core.dirty)
            core.save()
            with open(path, encoding="utf-8") as fh:
                st = json.load(fh)
            kept = set(st["cells"]) | {r[0] for r in st["hold"]}
            self.assertFalse({waiting[0], confirmed[0]} & kept)
            f.to(0.0, 0.0, kmh=50.0)                                               # the same road again
            body, cells = core.pos_body(clock.t)
            self.assertTrue({waiting[0], confirmed[0]} <= set(cells), (waiting[0], confirmed[0], cells))


class R3HudTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = T.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")

    @staticmethod
    def texts(cv):
        return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]

    def test_the_paused_panel_has_no_turn_and_no_countdown(self):
        clock = Clock()
        core, _, _ = make_core(clock=clock)
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")
        f = Feeder(core, clock, 0.0, 0.0)
        self.assertTrue(core.accept(job["id"], clock.t)[0])
        f.to(60.0, 0.0, kmh=40.0)
        countdown = lambda t: t.startswith(("they wait ", "pick up within ")) or " left \u00b7 " in t   # noqa: E731
        hud = A.RPHud(self.root, core, cfg(), ed, None, screen=(1920, 1080))
        try:
            hud.render(clock.t)
            self.assertTrue([t for t in self.texts(hud.cv) if countdown(t)], self.texts(hud.cv))
            core.set_away(True, clock.t)
            hud.render(clock.t)
            paused = self.texts(hud.cv)
            self.assertIn("GPS paused", paused)
            self.assertIn(A.JOB_PAUSED_TEXT, paused)
            self.assertFalse([t for t in paused if countdown(t)], paused)
            jv = core.job_view(clock.t)
            self.assertEqual((jv["info"], jv["late"], jv["prompt"]), (A.JOB_PAUSED_TEXT, False, None))
            core.set_away(False, clock.t)
            f.to(80.0, 0.0, kmh=40.0)
            hud.render(clock.t)
            self.assertNotIn("GPS paused", self.texts(hud.cv))
            self.assertNotIn(A.JOB_PAUSED_TEXT, self.texts(hud.cv))
        finally:
            hud.destroy()

    def test_a_hud_spot_that_cannot_be_saved_is_said(self):
        clock = Clock()
        core, _, _ = make_core(clock=clock)
        with tempfile.TemporaryDirectory() as tmp:
            blocker = os.path.join(tmp, "a_file")
            with open(blocker, "w") as fh:
                fh.write("x")
            for path, said in ((os.path.join(blocker, "EVO-App", A.SETTINGS_FILE), True), (None, False)):
                c = cfg()
                hud = A.RPHud(self.root, core, c, ed, path, screen=(1920, 1080))
                try:
                    core.toasts.clear()
                    hud._dragged = True
                    hud._save_pos()
                    self.assertEqual(("err", A.SETTING_SAVE_FAILED) in list(core.toasts), said, path)
                    self.assertTrue(c["rp_hud_pos"])                               # this session keeps the spot
                finally:
                    hud.destroy()


if __name__ == "__main__":
    unittest.main()
