"""EVO Roleplay 6.2 (2026-12-20, release62/INTEGRATION_62.md 5.3 B8): the roleplay app's 6.2 half (evo_rp_app.py).

The position answer's car link, realism bonus and live event (me.car, me.real, me.ch_live: CARS 2.4.3, P2 8.4, C2 10.10)
and the HUD bar's car and live pills (plan 4.2); F7 > Settings "Share my drive" / "Realism rules" / "Send my position
at events I joined" (plan 4.3: the rules flag, rules-off mode, the event-only mode of crews2 E8); check-in through
ch_rsvp without a confirm box; jobs and police duty lock only on the career's answer (P2 G1); police2: the warning and
unread-plate toasts (4.6), the plate check (op "plate"), the plate-check results; fine reports carry no car (K54, a pin);
D8g still holds through the roleplay path (pins); a 6.0 / 6.1 answer without the new keys changes nothing.
No game, no network (urlopen fails the test), no process, no Tk window shown; files only in a temp folder.
Run (from this folder): python -m unittest test_rp62_app -q"""
import io
import json
import math
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_drift as ed          # noqa: E402
import evo_rp as R              # noqa: E402
import evo_rp_app as A          # noqa: E402
import test_evo_rp_app as T     # noqa: E402  (Clock, cfg, sample, make_core, Feeder, world, pos_ok; temp APP_HOME)

FIX = os.path.join(HERE, "fixtures62")
TOKEN = "a1b2c3d4" * 8                       # made up: 64 characters like a real one
OTHER = "f0e1d2c3" * 8
ME_URL = "https://chilleddvs.com/api/evo-app/me"
ACT_URL = "https://chilleddvs.com/api/evo-app/action"
_P = []


def setUpModule():
    T.setUpModule()             # urlopen and Popen fail the test; APP_HOME is a temp folder
    _P.append(tempfile.TemporaryDirectory())
    for p in (mock.patch.object(ed, "RP_OUTBOX_FILE", None),
              mock.patch.object(ed, "builtin_cfg", lambda: {})):        # never the real built-in settings
        p.start()
        _P.append(p)


def tearDownModule():
    for p in reversed(_P[1:]):
        p.stop()
    _P[0].cleanup()
    del _P[:]
    T.tearDownModule()


def fx(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def bx(t):
    """An epoch as the career writes it (Brussels, minutes)."""
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(t + R.brussels_offset_s(t)))


def bxs(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t + R.brussels_offset_s(t)))


class ActNet:
    """The menu's MenuNet face for RPMode: signed, act() records."""
    signed = True

    def __init__(self):
        self.calls = []

    def act(self, action, params, label=None):
        self.calls.append((action, dict(params), label))
        return "%016x" % len(self.calls)

    def snapshot(self):
        return {"version": 1, "me": None, "sent": []}


def rp(clock, act=True, **c):
    w, counted, src = T.world()
    m = A.RPMode(T.cfg(**c), ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0)], t0=clock())), menu=None, root=None,
                 net=A.DemoRPNet(clock), act_net=ActNet() if act else None, clock=clock, demo=True,
                 loader=A.DemoLoader(w, counted, src), hud=False, voice=A.Voice(False))
    m.core.feed(T.sample(clock.t, 0.0, 0.0), True)
    return m


CARS = fx("cars_me.json")
REAL = fx("progress_me_real.json")
LIVE = fx("challenges_live.json")["ch_live"]


# ---------------------------------------------------------------------------------------------------- the answer keys
class CleanTest(unittest.TestCase):
    def test_the_version(self):
        self.assertEqual(A.RP_VERSION, "7.1.0")

    def test_every_car_state_of_the_fixture(self):
        for k, v in CARS["me_car"].items():
            c = A._clean_car(v)
            self.assertEqual((c["state"], c["name"]), (v["state"], v["name"]), k)
            self.assertEqual({x: c[x] for x in ("until", "rent", "price", "starter_free", "pct")},
                             {x: v[x] for x in ("until", "rent", "price", "starter_free", "pct")}, k)
        self.assertIsNone(A._clean_car(dict(CARS["me_car"]["own"], state="stolen")))
        self.assertIsNone(A._clean_car(dict(CARS["me_car"]["own"], name="")))
        for junk in (None, [], "own", 3, {"state": None}):
            self.assertIsNone(A._clean_car(junk))
        c = A._clean_car(dict(CARS["me_car"]["borrowed"], rent=True, price=-5, pct=float("nan"), id="../x", name="A\nB"))
        self.assertEqual((c["rent"], c["price"], c["pct"], c["id"], c["name"]), (None, None, None, None, "A B"))

    def test_the_realism_block(self):
        r = A._clean_real(REAL["real"])
        self.assertEqual(r, {"pct": REAL["real"]["pct"], "parts": REAL["real"]["parts"], "full": REAL["real"]["full"],
                             "rules": True})
        self.assertFalse(A._clean_real(REAL["real_rules_off"])["rules"])
        for junk in (None, {"pct": "15"}, {"pct": True}, {"pct": -1}, {"parts": ["car"]}):
            self.assertIsNone(A._clean_real(junk))
        self.assertEqual(A._clean_real({"pct": 5, "parts": ["car", 3, "Bad Part", None]})["parts"], ["car"])

    def test_the_live_event(self):
        self.assertEqual(A._clean_ch_live(LIVE), {"id": "5d02aa91c3", "tag": "2F4U", "fmt": "meet", "have": 7, "need": 10,
                                                  "in": True})
        crews2 = {"id": "0f1e2d3c4b", "tag": "NS", "fmt": "meet", "have": 7, "need": 10}      # crews2 E8: no "in"
        self.assertFalse(A._clean_ch_live(crews2)["in"])
        self.assertEqual(A._clean_ch_live(dict(LIVE, id="em_3f9a1c22d0"))["id"], "em_3f9a1c22d0")
        for bad in (dict(LIVE, id="5D02AA91C3"), dict(LIVE, id="5d02aa91c"), dict(LIVE, fmt="rave"), None, "x"):
            self.assertIsNone(A._clean_ch_live(bad))
        self.assertEqual(A._clean_ch_live(dict(LIVE, tag="<b>", have="7", need=-3))["tag"], "")
        self.assertEqual(A._clean_ch_live(dict(LIVE, have="7", need=-3))[("have")], 0)

    def test_on_pos_keeps_them_and_a_6_1_answer_has_none(self):
        core, _, clock = T.make_core()
        core.on_pos(200, T.pos_ok(car=CARS["me_car"]["own"], real=REAL["real"], ch_live=LIVE), [])
        self.assertEqual((core.car["name"], core.real["pct"], core.ch_live["id"]), ("BMW M4 GT3 Evo", REAL["real"]["pct"],
                                                                                    "5d02aa91c3"))
        self.assertEqual(core.car_t, clock.t)
        core.on_pos(200, T.pos_ok(), [])                                        # a 6.0 / 6.1 website: nothing of 6.2
        self.assertEqual((core.car, core.real, core.ch_live), (None, None, None))
        core.on_pos(200, {"ok": True, "ch_live": LIVE}, [])                    # the event-only answer (crews2 E8)
        self.assertEqual(core.ch_live["tag"], "2F4U")
        core.on_pos(None, None, [])                                             # no answer: the last one stays
        self.assertEqual(core.ch_live["tag"], "2F4U")
        core.on_pos(200, {"ok": True, "me": {"car": "x", "real": [], "ch_live": 5}}, [])
        self.assertEqual((core.car, core.real, core.ch_live), (None, None, None))

    def test_game_texts_strict_utf8_else_ansi(self):
        name = "Lamborghini Hurac\u00e1n STO"
        for enc in ("utf-8", "cp1252"):
            b = bytearray(64)
            raw = name.encode(enc)
            b[8:8 + len(raw)] = raw
            self.assertEqual(A._cstr(bytes(b), 8, A.G_TEXT_N, ed), name, enc)
            self.assertEqual(A._cstr(bytes(b), 8, A.G_TEXT_N), name, enc)        # the local copy (no host)


# ---------------------------------------------------------------------------------------------------- the pills
class PillTest(unittest.TestCase):
    def pill(self, key, real=None, rules=True):
        return A.car_pill_text(A._clean_car(CARS["me_car"][key]), A._clean_real(real), rules)

    def test_the_fixture_texts(self):
        p = CARS["pill"]
        self.assertEqual(self.pill("own", {"pct": 15}), (p["own"], "ok"))
        self.assertEqual(self.pill("rented", {"pct": 10}), (p["rented"], "ok"))
        self.assertEqual(self.pill("own", {"pct": 30, "full": True}), (p["own_full"], "ok"))
        self.assertEqual(self.pill("borrowed", {"pct": 5}), (p["borrowed"], "fg"))
        self.assertEqual(self.pill("borrowed_street_no_starter", {"pct": 5}), (p["borrowed_street_no_starter"], "fg"))
        self.assertEqual(self.pill("unknown"), (p["unknown"], "muted"))
        self.assertEqual(self.pill("own", {"pct": 15}, rules=False), (p["own_rules_off"], "muted"))
        self.assertEqual(self.pill("own", {"pct": 15, "rules": False}), (p["own_rules_off"], "muted"))

    def test_a_long_name_is_cut_to_24_characters(self):
        # plan 4.2 (the plan wins over the fixture, which shows the whole AE86 name)
        text, col = self.pill("starter", {"pct": 15})
        self.assertEqual(text, "YOUR CAR \u00b7 Toyota Sprinter Trueno 1\u2026 \u00b7 REALISM +15 %")
        self.assertEqual(CARS["pill"]["starter"].replace("Toyota Sprinter Trueno 1600GT-Apex (AE86)", A.pill_name(
            "Toyota Sprinter Trueno 1600GT-Apex (AE86)")), text)
        self.assertEqual(col, "ok")

    def test_never_amber_or_red_and_honest_without_a_number(self):
        for k in CARS["me_car"]:
            for real in (None, {"pct": 0}, {"pct": 15}, {"pct": 15, "full": True}, {"pct": 5, "rules": False}):
                for rules in (True, False):
                    self.assertIn(self.pill(k, real, rules)[1], ("ok", "fg", "muted"))
        self.assertEqual(self.pill("own", {"pct": 0})[0], "YOUR CAR \u00b7 BMW M4 GT3 Evo")    # no part counts now
        self.assertEqual(self.pill("own")[0], "YOUR CAR \u00b7 BMW M4 GT3 Evo \u00b7 +5 %")      # no me.real (CARS 4.1)
        self.assertEqual(self.pill("rented")[0], "RENTED \u00b7 Toyota Supra MKIV \u00b7 +5 % until midnight")

    def test_the_website_words_win_and_bad_ones_fall_back(self):
        car = A._clean_car(CARS["me_car"]["own"])
        self.assertEqual(A.car_pill_text(car, {"pct": 15}, True, {"pill_own": "MINE \u00b7 {name} +{total}"})[0],
                         "MINE \u00b7 BMW M4 GT3 Evo +15")
        self.assertEqual(A.car_pill_text(car, {"pct": 15}, True, {"pill_own": "{nope} {0}"})[0], CARS["pill"]["own"])

    def test_the_mode_hides_it(self):
        clock = T.Clock()
        m = rp(clock)
        self.assertIsNone(m.car_pill())                                         # no answer yet
        m.core.on_pos(200, T.pos_ok(car=CARS["me_car"]["own"], real={"pct": 15}), [])
        self.assertEqual(m.car_pill(), (CARS["pill"]["own"], "ok"))
        clock.t += A.PILL_FRESH_S + 1
        self.assertIsNone(m.car_pill())                                         # no fresh answer
        m.core.on_pos(200, T.pos_ok(car=CARS["me_car"]["own"], real={"pct": 15}), [])
        m.core.away = True
        self.assertIsNone(m.car_pill())                                         # not on the Eifel free roam
        m.core.away = False
        m.c["realism_rules"] = False
        m.apply_settings()
        self.assertEqual(m.car_pill(), (CARS["pill"]["own_rules_off"], "muted"))
        m.c["share_drive"] = False
        m.apply_settings()
        self.assertIsNone(m.car_pill())                                         # Share off: forgotten
        self.assertIsNone(m.core.car)
        self.assertIsNone(rp(clock, act=False).car_pill())                      # not signed in

    def test_the_live_pill(self):
        lv = A._clean_ch_live(LIVE)
        self.assertEqual(A.live_pill_text(lv), ("IN [2F4U] MEET \u00b7 7/10 min", "ok"))
        out = dict(lv, **{"in": False})
        self.assertEqual(A.live_pill_text(out), ("[2F4U] MEET \u00b7 F7: check in", "accent"))
        self.assertIsNone(A.live_pill_text(out, "off"))
        self.assertIsNone(A.live_pill_text(out, "mine"))                        # not mine: hidden with "mine"
        self.assertIsNotNone(A.live_pill_text(out, "mine", [("5d02aa91c3", False)]))     # I said going
        self.assertEqual(A.live_pill_text(out, "mine", [("5d02aa91c3", True)])[0], "IN [2F4U] MEET \u00b7 7/10 min")
        self.assertIsNotNone(A.live_pill_text(out, "mine", (), "2F4U"))         # my crew's
        self.assertEqual(A.live_pill_text(dict(out, tag=""))[0], "MEET \u00b7 F7: check in")
        clock = T.Clock()
        m = rp(clock)
        self.assertIsNone(m.live_pill())
        m.core.on_pos(200, T.pos_ok(ch_live=LIVE), [])
        self.assertEqual(m.live_pill(), ("IN [2F4U] MEET \u00b7 7/10 min", "ok"))
        m.c["events"] = "off"
        m.apply_settings()
        self.assertIsNone(m.live_pill())


# ---------------------------------------------------------------------------------------------------- the switches
def going_me(t0, t1, x=0.0, z=0.0, ch="5d02aa91c3", where="private"):
    blk = {"going": [{"id": ch, "x": x, "z": z, "r": 100, "start": bx(t0), "end": bx(t1), "in": False}],
           "points": [{"id": "em_3f9a1c22d0", "x": 300, "z": 40, "label": "Bounty \u20ac300"}]}
    if where == "features":
        return {"known": True, "features": {"challenges": dict(blk, enabled=True)}, "private": {}}
    return {"known": True, "private": {"challenges": blk}}


class SwitchTest(unittest.TestCase):
    def test_the_settings_and_the_old_roleplay_off(self):
        d = A.settings62({})
        self.assertEqual(d, {"share": True, "rules": True, "events": "all", "crew_rings": True, "event_positions": True})
        self.assertEqual(A.settings62({"roleplay_off": True})["share"], False)
        self.assertEqual(A.settings62({"roleplay_off": True})["rules"], False)
        self.assertEqual(A.settings62({"share_drive": False, "realism_rules": True})["rules"], False)   # needs Share
        self.assertEqual(A.settings62({"realism_rules": False}), dict(d, rules=False))
        self.assertEqual(A.settings62({"events": "mine", "crew_rings": False, "event_positions": False}),
                         dict(d, events="mine", crew_rings=False, event_positions=False))
        self.assertEqual(A.settings62({"events": "some"})["events"], "all")

    def test_rules_on_posts_exactly_the_6_1_keys(self):
        core, _, clock = T.make_core()
        T.Feeder(core, clock, 0.0, 0.0).to(100.0, 0.0)
        body, _cells = core.pos_body(clock.t)
        self.assertEqual(body.pop("soc")["ops"], [])              # 2026-12-22: messages; nothing at all while they are off
        self.assertEqual(set(body), {"x", "z", "y", "h", "v", "car", "fuel_pct", "duty", "show", "wanted", "job", "cells"})
        core.c["rp_social"] = "off"
        self.assertNotIn("soc", core.pos_body()[0])
        self.assertNotIn("car_id", body)                                        # probe P1 did not prove app ids

    def test_rules_off_is_presence_squares_and_the_car_name(self):
        core, sent, clock = T.make_core()
        core.rules_on = False
        core.rules_changed()
        f = T.Feeder(core, clock, 300.0, 0.0)
        f.to(700.0, 0.0, kmh=90.0)                                              # through the demo camera, far too fast
        self.assertEqual((sent, core.fines), ([], []))                          # no camera
        self.assertFalse(core.on("fuel") or core.on("cameras") or core.on("jobs") or core.on("police"))
        self.assertTrue(core.on("map"))
        body, cells = core.pos_body(clock.t)
        self.assertEqual((body["rules"], body["fuel_pct"], body["duty"], body["wanted"], body["job"]), (False, None, False, 0, None))
        self.assertEqual(body["car"], "Test Car")
        self.assertTrue(cells)                                                  # map squares still count
        core.refresh_board()
        core._drain()
        self.assertFalse(core.accept((core.board or [{"id": "x"}])[0]["id"], clock.t)[0])
        self.assertEqual(core.set_duty(True), (False, "realism rules are off"))
        self.assertEqual(core.status_line(), ("info", "Realism rules off (F7 > Settings)"))

    def test_switching_rules_off_ends_the_job_and_duty(self):
        core, _, clock = T.make_core()
        T.Feeder(core, clock, 0.0, 0.0)
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")
        self.assertTrue(core.accept(job["id"], clock.t)[0])
        core.duty.on = True
        core.rules_on = False
        core.rules_changed()
        self.assertTrue(core.run is None and not core.duty.on)
        self.assertEqual(core.cam_list, [])

    def test_share_off_posts_only_near_a_joined_event_in_its_window(self):
        core, _, clock = T.make_core()
        f = T.Feeder(core, clock, 0.0, 0.0)                                     # its first sample: still shared
        core.share = False
        core.rules_changed()
        held = list(core.cells.pending)                                         # driven while shared: kept
        self.assertEqual(core.pos_body(clock.t), (None, []))                    # no event: nothing at all
        t = clock.t
        core.update_me(going_me(t + 600, t + 3600, x=500.0))                    # starts in 10 min, 500 m away
        body, cells = core.pos_body(clock.t)
        self.assertEqual(cells, [])
        self.assertEqual(set(body), {"x", "z", "y", "h", "v", "car", "mode", "ch"})
        self.assertEqual((body["mode"], body["ch"]), ("event", "5d02aa91c3"))
        core.update_me(going_me(t + 1200, t + 3600, x=500.0))                   # 20 min before: not yet
        self.assertEqual(core.pos_body(clock.t), (None, []))
        core.update_me(going_me(t - 3600, t - 60, x=500.0))                     # over
        self.assertEqual(core.pos_body(clock.t), (None, []))
        core.update_me(going_me(t - 60, t + 3600, x=1200.0))                    # 1.2 km away
        self.assertEqual(core.pos_body(clock.t), (None, []))
        core.update_me(going_me(t - 60, t + 3600, x=900.0, where="features"))   # features.challenges works too
        self.assertEqual(core.pos_body(clock.t)[0]["ch"], "5d02aa91c3")
        core.event_pos = False                                                  # "Send my position at events I joined"
        self.assertEqual(core.pos_body(clock.t), (None, []))
        f.to(200.0, 0.0, kmh=90.0)                                              # nothing of roleplay runs
        self.assertEqual((core.fines, core.cells.pending), ([], held))          # no new square, no camera

    def test_share_off_through_the_settings_hides_the_overlay_and_keeps_the_feed_quiet(self):
        clock = T.Clock()
        m = rp(clock, share_drive=False)
        self.assertFalse(m.core.share)
        self.assertEqual(m.core.pos_body(clock.t), (None, []))
        self.assertEqual(m.core.status_line(), ("info", "Share my drive is off (F7 > Settings)"))

    def test_check_in_sends_ch_rsvp_without_a_box(self):
        clock = T.Clock()
        m = rp(clock)
        self.assertEqual(m.check_in("5d02aa91c3", "Check in: Sunday meet"), "0000000000000001")
        self.assertEqual(m.act_net.calls, [("ch_rsvp", {"ch": "5d02aa91c3", "going": True}, "Check in: Sunday meet")])
        self.assertIsNone(m.check_in("not-an-id"))
        self.assertIsNone(rp(clock, act=False).check_in("5d02aa91c3"))

    def test_minimap_marks_k26(self):
        core, _, clock = T.make_core()
        T.Feeder(core, clock, 0.0, 0.0)
        t = clock.t
        me = going_me(t + 1800, t + 5400, x=100.0)
        me["private"]["challenges"]["going"].append({"id": "77ab01c5e9", "x": 50, "z": 0, "r": 80, "start": bx(t + 600),
                                                     "end": bx(t + 4000), "in": False})
        me["private"]["challenges"]["going"].append({"id": "0f1e2d3c4b", "x": 10, "z": 0, "r": 80, "start": bx(t + 7200),
                                                     "end": bx(t + 9000), "in": False})       # 2 h away: not yet
        core.update_me(me)
        self.assertEqual([g["id"] for g in core.event_marks(t)], ["77ab01c5e9", "5d02aa91c3"])   # nearest first, <= 2
        self.assertEqual(len(core.ch_points), 1)
        core.on_pos(200, T.pos_ok(ch_live=dict(LIVE, **{"in": False})), [])
        self.assertEqual([g["label"] for g in core.event_marks(t)], ["", "[2F4U]"])


# ---------------------------------------------------------------------------------------------------- locks, fines
class LockTest(unittest.TestCase):
    def test_the_apps_own_estimate_never_locks(self):
        core, _, clock = T.make_core()
        T.Feeder(core, clock, 0.0, 0.0)
        core.fines = [{"t": clock.t - 60, "cam": "C0", "kind": "fixed", "speed": 140, "limit": 50, "over": 90,
                       "money": 2000, "points": 12, "wanted": 3, "sent": True}]
        self.assertTrue(core.suspended())                                       # the estimate says suspended ...
        self.assertFalse(core.locked())                                         # ... and locks nothing (P2 G1)
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")
        self.assertNotIn("licence", str(core.accept(job["id"], clock.t)[1]))

    def test_the_careers_answer_locks(self):
        core, _, clock = T.make_core()
        T.Feeder(core, clock, 0.0, 0.0)
        core.update_me({"known": True, "private": {"roleplay": {"licence": {"points": 0, "max": 12, "suspended": True}}}})
        self.assertTrue(core.locked())
        core.refresh_board()
        core._drain()
        job = next(j for j in core.board if j["kind"] == "delivery")
        self.assertEqual(core.accept(job["id"], clock.t), (False, "your licence is suspended: pass the course first (Licence)"))
        core.update_me({"known": True, "private": {"roleplay": {"licence": {"points": 0, "max": 12, "suspended": False,
                                                                             "zero": True, "locks": False}}}})
        self.assertFalse(core.locked())                                         # P2 step A: the locks are off
        self.assertTrue(core.lic_zero)
        self.assertTrue(core.accept(job["id"], clock.t)[0])


class FineTest(unittest.TestCase):
    def flash(self):
        core, sent, clock = T.make_core()
        f = T.Feeder(core, clock, 300.0, 0.0)
        f.to(700.0, 0.0, kmh=90.0)
        return core, sent, clock

    def test_a_fine_report_carries_no_car(self):
        # K54 (a pin: 6.1 already sent only these four; the site stamps the car from the live position)
        core, sent, clock = self.flash()
        fines = [s for s in sent if s[0] == "rp_fine"]
        self.assertEqual(len(fines), 1)
        self.assertEqual(set(fines[0][1]), {"cam_id", "kind", "speed", "limit"})

    def recent(self, core, why, **more):
        f = core.fines[-1]
        return {"known": True, "private": {"roleplay": {"fines": {"recent": [dict(
            {"at": bxs(f["t"] + 20), "cam": f["cam"], "kind": "fixed", "speed": 87.4, "limit": 70, "money": 0, "points": 0,
             "debt": 0, "voided": why}, **more)]}}}}

    def test_a_warning(self):
        core, _, clock = self.flash()
        self.assertGreater(core.wanted(clock.t) + (12 - core.local_licence().points_on(core.day)), 0)
        core.update_me(self.recent(core, "warning", would={"money": 550, "points": 3, "wanted": 1}))
        self.assertEqual(core.fines[-1]["voided"], "warning")
        self.assertEqual(core.wanted(clock.t), 0)
        self.assertEqual(core.local_licence().points_on(core.day), 12)
        self.assertEqual(list(core.toasts62), [("money", "WARNING \u00b7 87 in a 70 \u00b7 first flash: no fine this time",
                                                "pol:warn:%d" % int(core.fines[-1]["t"]))])
        core.update_me(self.recent(core, "warning"))
        self.assertEqual(len(core.toasts62), 1)                                 # once

    def test_an_unread_plate(self):
        core, _, clock = self.flash()
        core.update_me(self.recent(core, "plate"))
        self.assertEqual(core.fines[-1]["voided"], "plate")
        self.assertEqual(core.toasts62[-1][:2], ("money", "PLATE NOT READ \u00b7 87 in a 70 \u00b7 no fine"))

    def test_an_event_as_in_6_1(self):
        core, _, clock = self.flash()
        core.update_me(self.recent(core, "event"))
        self.assertIs(core.fines[-1]["voided"], True)
        self.assertIn(A.EVENT_VOID_TOAST, [t for _k, t in core.toasts])
        self.assertEqual(list(core.toasts62), [])

    def test_another_camera_or_a_real_fine_changes_nothing(self):
        core, _, clock = self.flash()
        core.update_me(self.recent(core, "warning", cam="C9"))
        core.update_me(self.recent(core, None, money=550))
        self.assertFalse(core.fines[-1].get("voided"))
        self.assertEqual(list(core.toasts62), [])


# ---------------------------------------------------------------------------------------------------- police2 plates
PLATES = fx("police2_me.json")
SHOP = fx("police2_shop.json")["shop_doc_police2"]


def plates_me(rows, plates=None, recent=()):
    return {"known": True, "private": {"plates": plates if plates is not None else PLATES["me_plates_after_catch"],
                                       "shop": {"police2": SHOP},
                                       "roleplay": {"police": {"plates": rows, "recent": list(recent)}}}}


class PlateTest(unittest.TestCase):
    def test_the_check_goes_to_the_police_url_with_op_plate(self):
        web = T.Web([(200, {"ok": True, "item": {"id": 7, "status": "queued"}}, None)])
        net = A.RPNet(T.POS_URL, T.POLICE_URL, T.TOKEN, ed, clock=T.Clock(), opener=web)
        self.assertTrue(net.plate("Driver B"))
        net.do_bust(*net.jobs.get_nowait()[1:], "plate")
        self.assertEqual(web.calls[0]["url"], T.POLICE_URL)
        self.assertEqual(json.loads(web.calls[0]["data"]), {"op": "plate", "target": "Driver B"})
        self.assertEqual(net.results()[0][0], "plate")
        self.assertFalse(A.RPNet(T.POS_URL, T.POLICE_URL, "", ed).plate("Driver B"))     # signed out

    def test_the_answers(self):
        core, _, _ = T.make_core()
        core.on_plate(200, {"ok": True, "item": {"status": "queued"}}, "Driver B")
        core.on_plate(400, {"ok": False, "error": "you checked this driver's plate today already"}, "Driver B")
        core.on_plate(None, None, "Driver B")
        self.assertEqual([t for _k, t in core.toasts], [
            "Plate check Driver B: sent, the career decides in a moment",
            "Plate check refused: you checked this driver's plate today already",
            "Plate check: chilleddvs.com unreachable"])

    def test_the_results_are_told_once_with_the_4_6_texts(self):
        core, _, clock = T.make_core()
        now = clock.t
        rows = [{"at": bxs(now - 60), "role": "target", "driver": "Officer C", "car": "Toyota Supra MKIV", "caught": True},
                {"at": bxs(now - 120), "role": "officer", "driver": "Driver B", "car": "BMW M4 GT3 Evo", "caught": True},
                {"at": bxs(now - 180), "role": "target", "driver": "Officer C", "car": "Audi RS 3", "caught": False},
                {"at": bxs(now - 240), "role": "officer", "driver": "Driver D", "car": "Audi RS 3", "caught": False},
                {"at": bxs(now - 300), "role": "removed", "driver": "", "car": "Audi RS 3", "caught": False},
                {"at": bxs(now - 3600), "role": "target", "driver": "Officer C", "car": "Old Car", "caught": True}]
        bust = [{"at": bxs(now - 120), "driver": "Driver B", "stars": 3, "pay": 600}]
        core.update_me(plates_me(rows, recent=bust))
        self.assertEqual([t for _k, t, _key in core.toasts62], [
            "Plate check: Driver D's plate is real.",
            "The police checked your plate: all fine.",
            "Plate check: Driver B's plate was fake. Car impounded. Your share: \u20ac600.",
            "Plate check: fake plate on the Toyota Supra MKIV. Car impounded, fine \u20ac1,200, 2 licence points. Get it "
            "back in F7 > Garage for \u20ac3,000. An impounded car does not count for sponsor deals."])
        self.assertTrue(all(k == "money" for k, _t, _key in core.toasts62))
        core.update_me(plates_me(rows, recent=bust))
        self.assertEqual(len(core.toasts62), 4)                                 # each once
        core2, _, _ = T.make_core(clock=clock)
        core2.update_me(plates_me(rows[1:2]))                                   # no bust row: no amount named
        self.assertEqual(core2.toasts62[0][1], "Plate check: Driver B's plate was fake. Car impounded.")

    def test_targets_need_duty_and_a_stop_and_the_plates_part(self):
        core, _, _ = T.make_core()
        core.others = [{"name": "Driver B", "d": 20, "v": 0, "car": "Supra"}, {"name": "Far", "d": 500, "v": 0},
                       {"name": "Cop", "d": 10, "v": 0, "duty": True}]
        self.assertEqual(core.plate_targets(), [])                              # plates are off
        core.update_me(plates_me([]))
        rows = core.plate_targets()
        self.assertEqual([r["name"] for r in rows], ["Driver B"])
        self.assertFalse(rows[0]["can"])                                        # off duty
        core.duty.on = True
        self.assertTrue(core.plate_targets()[0]["can"])
        core.others[0]["v"] = 40
        self.assertFalse(core.plate_targets()[0]["can"])                        # not stopped

    def test_the_plates_block(self):
        core, _, _ = T.make_core()
        core.update_me(plates_me([], plates=PLATES["me_plates_fitted"]))
        self.assertEqual(core.plates["fake"]["name"], "Toyota Supra MKIV")
        core.update_me(plates_me([]))
        self.assertEqual(core.plates, {"fake": None, "impounded": [{"name": "Toyota Supra MKIV", "fee": 3000,
                                                                    "at": "2027-01-10 21:05"}]})
        core.update_me({"known": True, "private": {}})                          # 6.1: no block
        self.assertEqual((core.plates, core.police2, core.plates_on()), ({}, {}, False))


class RPPagesTest(unittest.TestCase):
    """The 6.2 parts of the roleplay pages through the real MenuUI (withdrawn window, 1080p): the Plate card on Licence,
    "Check plate" on Police, the Share / Rules notices, the 0-point line; inside the content area, never an error."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = T.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")

    def setUp(self):                                     # the RP screens are registered on the host: undo it
        self.saved = (dict(ed.MENU_SCREENS), dict(ed.MENU_ART))
        self.clock = T.Clock()
        self.mode, mnet = T.demo_menu(self.root, self.clock)
        self.rp = T.rp_mode(self.mode, mnet, self.clock)
        for _ in range(30):
            self.clock.t += 0.1
            self.rp.tick(self.clock.t)

    def tearDown(self):
        ed.MENU_SCREENS.clear()
        ed.MENU_SCREENS.update(self.saved[0])
        ed.MENU_ART.clear()
        ed.MENU_ART.update(self.saved[1])

    def page(self, target):
        mode = self.mode
        mode.go(target)
        mode._data_key = None
        mode.ui.render()
        ui = mode.ui
        cv, S = ui.cv, ui.S
        texts = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
        self.assertFalse([t for t in texts if "could not be drawn" in t], target)
        out = []
        for i in cv.find_all():
            b = cv.bbox(i)
            if not b or b[0] < (ed.MENU_RAIL + 20) * S or b[1] < (ui.CY - 1) * S:
                continue
            if b[2] > (ui.CX + ui.CW + 2) * S or b[3] > (ui.CY + 620 + 2) * S:
                out.append((cv.type(i), cv.itemcget(i, "text") if cv.type(i) == "text" else "", [round(v / S) for v in b]))
        self.assertEqual(out, [], target)
        return texts

    def test_the_plate_card_and_three_fines(self):
        core = self.rp.core
        core.update_me(plates_me([], plates=PLATES["me_plates_fitted"]))
        for i in range(5):
            core.fines.append({"t": self.clock.t - 60 * i, "cam": f"C{i}", "kind": "fixed", "speed": 90, "limit": 50,
                               "over": 40, "money": 320, "points": 2, "wanted": 1, "sent": True})
        core.fines[-1]["voided"] = "plate"
        texts = self.page("rp_licence")
        self.assertIn("PLATE", texts)
        self.assertIn("Fake plate on the Toyota Supra MKIV", texts)
        self.assertEqual(sum(1 for t in texts if t.endswith(" zone (fixed)")), 3)          # 3 fines with the card
        self.assertIn("plate not read", texts)
        core.update_me(plates_me([]))                                           # caught: the impound line
        self.assertIn("In the impound: Toyota Supra MKIV (\u20ac3,000). Release in F7 > Garage.", self.page("rp_licence"))

    def test_check_plate_beside_bust(self):
        core = self.rp.core
        core.update_me(plates_me([]))
        core.duty.on = True
        core.others = [{"name": "Driver B", "d": 20, "v": 0, "car": "Supra"}]
        core.wanted_list = [{"name": "TurboTim", "d": 30, "v": 4, "stars": 2, "car": "Porsche"}]
        texts = self.page("rp_police")
        up = [t.upper() for t in texts]
        self.assertIn("DRIVERS NEAR YOU", up)
        self.assertEqual(up.count("CHECK PLATE"), 2)
        self.assertEqual(up.count("BUST"), 1)                                   # only the wanted one
        core.duty.on = False
        self.assertIn("GO ON DUTY FIRST", self.page("rp_police"))              # MenuUI.notice: upper-case titles

    def test_the_switch_notices_and_the_zero_points_line(self):
        core = self.rp.core
        core.update_me({"known": True, "private": {"roleplay": {"licence": {"points": 0, "max": 12, "suspended": False,
                                                                             "zero": True, "locks": False}}}})
        self.assertIn(A.ZERO_POINTS_TEXT, self.page("rp_licence"))
        core.rules_on = False
        self.assertIn("REALISM RULES ARE OFF", self.page("rp_jobs"))
        self.assertNotIn("REALISM RULES ARE OFF", self.page("rp_map"))         # the map squares still count
        core.share = False
        self.assertIn("SHARE MY DRIVE IS OFF", self.page("rp_licence"))
        self.assertIn("SHARE MY DRIVE IS OFF", self.page("rp_map"))


# ---------------------------------------------------------------------------------------------------- the app's queue
class ToastQueueTest(unittest.TestCase):
    def test_the_app_gets_them_else_6_1s_way(self):
        clock = T.Clock()
        m = rp(clock)
        got = []

        class App:
            def toast(self, kind, text, key=None):
                got.append((kind, text, key))
        m.core.toast62("money", "WARNING \u00b7 87 in a 70 \u00b7 first flash: no fine this time", "pol:warn:1")
        m.core.toast62("money", "again", "pol:warn:1")                          # the same key: once
        m.app = App()
        m._toasts(clock.t)
        self.assertEqual(got, [("money", "WARNING \u00b7 87 in a 70 \u00b7 first flash: no fine this time", "pol:warn:1")])
        said = []
        m.app = None
        m.host = type("H", (), {"_say": staticmethod(said.append)})()
        m.core.toast62("money", "PLATE NOT READ", "pol:plate:2")
        m._toasts(clock.t)
        self.assertEqual(said, ["\n  [roleplay] PLATE NOT READ"])


# ---------------------------------------------------------------------------------------------------- D8g (pins)
class FakeWeb:
    def __init__(self, *script):
        self.script, self.calls = list(script), []

    def __call__(self, req, timeout=None):
        self.calls.append(json.loads(req.data.decode("utf-8")) if req.data else None)
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return T.Resp(json.dumps(item).encode())


def http_error(code):
    return urllib.error.HTTPError(ACT_URL, code, "x", {}, io.BytesIO(b""))


class HeldClaimTest(unittest.TestCase):
    """D8g through the roleplay path (pins: 6.1's evo_drift outbox; this release must keep them)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "rp_outbox.json")
        self.clock = T.Clock(1_800_000_000.0)

    def tearDown(self):
        self.dir.cleanup()

    def net(self, *script, token=TOKEN):
        web = FakeWeb(*script)
        return ed.MenuNet(ME_URL, ACT_URL, token, clock=self.clock, opener=web, sleep=lambda s: None, outbox=self.path), web

    def core(self, net):
        core, _, _ = T.make_core(clock=self.clock)
        core.act = net.act
        return core

    def test_held_claims_carry_the_driver_fingerprint_not_the_token(self):
        net, _ = self.net(OSError("down"))
        core = self.core(net)
        cid = core.send("rp_fine", {"cam_id": "C0", "kind": "fixed", "speed": 87.4, "limit": 70}, "Speed camera 70 km/h",
                        {"kind": "fine", "t": self.clock.t})
        net.send(*net.jobs.get_nowait())
        net.flush()
        with open(self.path, encoding="utf-8") as f:
            disk = json.load(f)
        item = disk["items"][0]
        self.assertEqual((item["cid"], item["fp"], item["ofp"]), (cid, ed.token_fp(TOKEN), ed.token_owner_fp(TOKEN)))
        self.assertNotIn(TOKEN[:32], json.dumps(disk))

    def test_a_401_on_the_actions_own_send_holds_it(self):
        net, web = self.net(http_error(401))
        core = self.core(net)
        core.net = {"status": "bad_key", "error": ""}
        self.assertTrue(core.can_claim())                                       # driven claims still go to the outbox
        cid = core.send("rp_fuel", {"litres": 10.0}, "Refuel 10.0 L", {"kind": "fuel", "t": self.clock.t})
        net.send(*net.jobs.get_nowait())
        row = next(s for s in net.snapshot()["sent"] if s["cid"] == cid)
        self.assertEqual((row["state"], row["result"]), ("retry", ed.RP_HELD_SIGNIN))
        for _ in range(3):
            self.clock.t += ed.RP_RETRY_S[-1] + ed.RP_RESEND_GAP_S
            self.assertFalse(net._resend_due())                                 # held: never sent again with that token
        self.assertEqual(len(web.calls), 1)
        self.assertIn(cid, net.outbox)

    def test_another_drivers_sign_in_never_sends_them(self):
        net, _ = self.net(OSError("down"))
        core = self.core(net)
        cid = core.send("rp_job_done", {"job": "D-17", "km": 12.4}, "Delivery D-17", {"kind": "job", "t": self.clock.t})
        net.send(*net.jobs.get_nowait())
        net.flush()
        other, _ = self.net(token=OTHER)
        self.assertEqual(dict(other.outbox), {})
        same, web = self.net({"ok": True, "item": {"id": 9, "status": "queued"}}, token=TOKEN[:32] + "9" * 32)
        self.assertEqual(list(same.outbox), [cid])                              # the same driver's new token: sent
        self.clock.t += ed.RP_RESTART_DELAY_S + 1
        self.assertTrue(same._resend_due())
        self.assertEqual(web.calls[-1]["cid"], cid)


if __name__ == "__main__":
    unittest.main()
