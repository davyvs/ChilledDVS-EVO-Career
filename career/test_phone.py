"""The phone (evo_phone), wheel buttons (evo_pad) and movable HUD cards (evo_cards). No window ever shows, no game, no network,
no real pads: every Windows call is a stand-in."""
import json
import os
import re
import tempfile
import unittest
from unittest import mock

import evo_cards as C
import evo_i18n
import evo_pad as D
import evo_phone as P
import evo_rp_app as A
import test_evo_fix61_app as F
import test_evo_rp_app as T
from test_evo_fix61_app import ed

setUpModule, tearDownModule = F.setUpModule, F.tearDownModule


class FakePads:
    """evo_pad.PadReader without devices: the test puts the presses in."""

    def __init__(self):
        self.mode, self.learning, self.learned, self.binds, self.ev, self.down, self.vec = None, None, None, {}, [], False, None

    def want(self, m):
        self.mode = m

    def events(self):
        ev, self.ev = self.ev, []
        return ev

    def learn(self, a):
        self.learned, self.learning = None, a

    def holding(self, _a):
        return self.down

    def vector(self):
        return self.vec


class FakeUI:
    sw = 1920

    def __init__(self):
        self.drawn, self.on, self.wheels, self.at, self.focused = [], False, [], (500, 500), 0

    def draw(self, v):
        self.drawn.append(v)

    def show(self):
        self.on = True

    def hide(self):
        self.on = False

    def take_focus(self):
        self.focused += 1
        return 77

    def mouse(self):
        return self.at

    def wheel(self, items, pick):
        self.wheels.append((items, pick))


class FakeKey:
    def __init__(self):
        self.hit, self.held, self.closed = False, False, False

    def pressed(self):
        h, self.hit = self.hit, False
        return h

    def down(self):
        return self.held

    def close(self):
        self.closed = True


class FakeRP:
    hud = None

    def __init__(self, core):
        self.core, self.net, self.hits = core, self, []

    def bust(self, name):
        self.hits.append(("bust", name))
        return True

    def plate(self, name):
        self.hits.append(("plate", name))
        return True

    def map_view(self):
        return "heading"


def rig(path=None, core=True, signed=True, **cfg):
    clock = F.Clock()
    net = ed._DemoMenuNet(signed, clock=clock)
    net.act = mock.Mock(return_value="cid1")
    net.want = mock.Mock()
    mode = F.make_mode(net=net, clock=clock, **cfg)
    mode.close = mock.Mock(side_effect=lambda: setattr(mode, "state", "closed"))
    rp = None
    if core:
        k, _, _ = T.make_core(clock=clock)
        k.share = True
        k.net = {"status": "ok", "error": ""}
        k.sample = T.sample(clock.t, 10.0, 0.0)
        rp = FakeRP(k)
    ph = P.Phone(mode.c, ed, mode, rp, path, pads=FakePads(), ui=FakeUI(), clock=clock)
    ph.key = FakeKey()
    ph.st["told"] = True
    return ph, clock, net


class PadTest(unittest.TestCase):
    J = "j046dc24f"

    class Api:
        JOYS = 2

        def __init__(self):
            self.x, self.j, self.scans = {}, {}, 0

        def xinput(self, i):
            self.scans += 1
            return self.x.get(i)

        def joy(self, i):
            return self.j.get(i)

        def joy_id(self, i):
            return PadTest.J if i in self.j else None

    def reader(self, api, binds=None):
        r = D.PadReader(D.Pads(api), binds, thread=False)
        r.want("open")
        r.step(0.0)
        return r

    def test_pad_and_dpad_work_at_once(self):
        api = self.Api()
        api.x[0] = (0, 0.0, 0.0)
        api.j[1] = (0, 65535)
        r = self.reader(api)
        api.x[0] = (0x1000, 0.0, 0.0)
        r.step(0.1)
        self.assertEqual(r.events(), [("ok", False)])
        api.x[0] = (0, 0.0, 0.0)
        api.j[1] = (0, 9000)
        r.step(0.3)
        self.assertEqual(r.events(), [("right", False)])

    def test_a_joysticks_button_1_does_nothing_until_picked(self):
        api = self.Api()
        api.j[0] = (0, 65535)
        r = self.reader(api)
        api.j[0] = (1, 65535)
        r.step(0.1)
        self.assertEqual(r.events(), [])
        api.j[0] = (0, 65535)
        r.step(0.2)
        r.learn("ok")
        api.j[0] = (0x80, 65535)
        r.step(0.3)
        self.assertEqual(r.learned, ("ok", self.J + ":b8"))
        self.assertEqual(r.events(), [])                       # the learned press is not an OK too

    def test_a_button_held_before_we_looked_is_no_press(self):
        api = self.Api()
        api.x[0] = (0x1000, 0.0, 0.0)
        r = self.reader(api)
        r.step(0.1)
        self.assertEqual(r.events(), [])
        r.want(None)
        api.x[0] = (0x2000, 0.0, 0.0)
        r.want("open")
        r.step(9.0)
        self.assertEqual(r.events(), [])

    def test_one_press_seen_by_both_apis_counts_once(self):
        api = self.Api()
        api.x[0], api.j[0] = (0, 0.0, 0.0), (0, 65535)
        r = self.reader(api, {"ok": self.J + ":b1"})
        api.x[0], api.j[0] = (0x1000, 0.0, 0.0), (1, 65535)
        r.step(0.1)
        self.assertEqual(len(r.events()), 1)

    def test_held_direction_repeats_ok_does_not(self):
        api = self.Api()
        api.x[0] = (0, 0.0, 0.0)
        r = self.reader(api)
        api.x[0] = (0x1002, 0.0, 0.0)
        got = []
        for i in range(1, 11):
            r.step(i * 0.1)
            got += r.events()
        self.assertEqual(sum(a == "ok" for a, _ in got), 1)
        self.assertGreater(sum(a == "down" for a, _ in got), 3)

    def test_no_devices_are_looked_for_only_now_and_then(self):
        api = self.Api()
        r = self.reader(api)
        n = api.scans
        for i in range(1, 30):
            r.step(i * 0.1)
        self.assertEqual(api.scans, n)

    def test_binds(self):
        b = D.bind({"ok": "x:a"}, "back", "x:a")
        self.assertEqual(b, {"back": "x:a"})
        self.assertEqual(D.clean_binds({"ok": "nonsense", "x": "x:a", "up": 3}), {})
        self.assertEqual(D.action_of("x:a", {"ok": "x:y"}), (None, False))
        self.assertEqual(D.action_of("x:y", {"ok": "x:y"}), ("ok", True))
        self.assertIsNone(D.pov_dir(4500))
        self.assertEqual(D.pov_dir(65535), None)

    def test_the_windows_structs_have_the_sizes_windows_wants(self):
        import ctypes
        self.assertEqual((ctypes.sizeof(D._XPAD), ctypes.sizeof(D._JOYINFOEX), ctypes.sizeof(D._JOYCAPS)), (16, 52, 728))


class PhoneTest(unittest.TestCase):
    def test_key_opens_and_closes(self):
        ph, clock, net = rig()
        ph.key.hit = True
        ph.tick(clock(), 0.0)
        self.assertTrue(ph.open_ and ph.ui.on)
        self.assertEqual(ph.ui.focused, 1)
        ph.key.hit = True
        ph.tick(clock(), 0.0)
        self.assertFalse(ph.open_ or ph.ui.on)
        net.want.assert_called_with(False)

    def test_driving_never_takes_the_keyboard_and_gives_it_back(self):
        ph, clock, _ = rig()
        ph.key.hit = True
        ph.tick(clock(), 80.0)
        self.assertTrue(ph.open_)
        self.assertEqual(ph.ui.focused, 0)
        ph.hide()
        ph.tick(clock(), 0.0)
        ph.show("key")
        with mock.patch.object(ed, "give_focus") as gf:
            ph.tick(clock(), 30.0)
        gf.assert_called_once_with(77)
        self.assertTrue(ph.open_)

    def test_no_redraw_while_nothing_changes(self):
        ph, clock, _ = rig()
        ph.show("pad")
        clock.t = clock.t // 60 * 60 + 5                      # the phone's clock shows minutes
        ph.redraw()
        n = len(ph.ui.drawn)
        for _ in range(200):
            clock.t += 0.02
            ph.tick(clock(), 0.0)
        self.assertEqual(len(ph.ui.drawn), n)

    def test_closed_it_builds_nothing(self):
        ph, clock, _ = rig()
        with mock.patch.object(ph, "view", side_effect=AssertionError):
            for _ in range(20):
                ph.tick(clock(), 100.0)
        self.assertIsNone(ph.pads.mode)

    def test_every_page_draws_signed_in_and_out_and_without_roleplay(self):
        for signed, core in ((True, True), (False, True), (True, False)):
            ph, clock, _ = rig(signed=signed, core=core)
            for a in [a[0] for a in P.APPS] + ["contracts", "titles", "buttons", "class:street", "buy:nope", "car:nope", "crewfind",
                                               "bet:x", "chal:x"] + (["fuel", "places", "events", "job:x", "cop:Max"] if core else []):
                ph.stack = ["home", a]
                rows = ph.view()["rows"]
                self.assertTrue(rows, a)
                self.assertFalse([r["text"] for r in rows if "could not be drawn" in r["text"]], (a, signed, core))

    def test_locked_things_say_why(self):
        ph, clock, net = rig(signed=False, core=False)
        self.assertIn("Sign in", ph.lock("garage"))
        self.assertIn("Share my drive", ph.lock("jobs"))
        ph, clock, net = rig()
        d = ph.mode.data()
        dear = next(c for c in d["cars"] if c["price"] > d["money"])
        ph.show("pad", "buy:" + dear["id"])
        buy = next(r for r in ph.rows() if r["text"] == "Buy")
        self.assertRegex(buy["why"], r"^You need .+ more$")
        ph.press(buy)
        net.act.assert_not_called()
        self.assertEqual(ph.toast[1], buy["why"])

    def cheap(self, ph):
        d = ph.mode.data()
        own = {g["id"] for g in d["garage"]}
        return next(c for c in d["cars"] if c["price"] <= d["money"] and c["id"] not in own)["id"]

    def test_buying_goes_through_the_confirm_box_once(self):
        ph, clock, net = rig()
        cid = self.cheap(ph)
        ph.show("pad", "buy:" + cid)
        ph.press(next(r for r in ph.rows() if r["text"] == "Buy"))
        self.assertEqual(ph.page, "box")
        ph.nav("ok")                                           # a bounced button
        net.act.assert_not_called()
        clock.t += 1.0
        ph.nav("ok")
        ph.nav("ok") if ph.page == "box" else None
        net.act.assert_called_once()
        self.assertEqual(net.act.call_args[0][:2], ("buy_car", {"car": cid}))

    def test_no_money_moves_while_driving(self):
        ph, clock, net = rig()
        cid = self.cheap(ph)
        ph.tick(clock(), 60.0)
        ph.show("pad", "buy:" + cid)
        buy = next(r for r in ph.rows() if r["text"] == "Buy")
        self.assertEqual(buy["why"], P.STOP)
        ph.ask("buy_car", {"car": cid})
        self.assertEqual(ph.page, "buy:" + cid)
        ph.moving = False
        ph.ask("buy_car", {"car": cid})
        ph.moving = True                                       # drove off with the box open
        clock.t += 2
        ph.box_ok()
        net.act.assert_not_called()

    def test_take_and_cancel_a_job(self):
        ph, clock, _ = rig()
        core = ph.core
        core.board = A.R.make_jobs(core.world, core.rules, A.R.brussels_time(clock())[0], "de30", routes=False)
        core.board_key = core.board_wanted()
        job = next(j for j in core.board if not P.job_lock(core, j, clock()))
        ph.show("pad", "jobs")
        ph.push("job:" + job["id"])
        ph.press(next(r for r in ph.rows() if r["text"] == "Take the job"))
        self.assertEqual(core.job["id"], job["id"])
        self.assertEqual(ph.page, "home")
        self.assertEqual(ph.now_card()[2], "jobs")
        self.assertIn("job first", P.job_lock(core, core.board[-1], clock()))
        ph.push("jobs")
        ph.press(next(r for r in ph.rows() if r["text"] == "Cancel the job"))
        clock.t += 1
        ph.box_ok()
        self.assertTrue(core.run is None or core.run.finished)

    def test_job_lock_is_what_accept_says(self):
        """Every job the phone shows as open can be taken, every locked one is refused."""
        for shift in (0, 12 * 3600):
            ph, clock, _ = rig()
            clock.t += shift
            core = ph.core
            core.board = A.R.make_jobs(core.world, core.rules, A.R.brussels_time(clock())[0], "de30", routes=False)
            core.board_key = core.board_wanted()
            for j in list(core.board):
                why = P.job_lock(core, j, clock())
                ok, said = core.accept(j["id"])
                self.assertEqual(ok, not why, (j.get("kind"), why, said))
                if ok:
                    core.cancel_job()

    def test_gps(self):
        ph, clock, _ = rig()
        ph.show("pad", "map")
        ph.press(next(r for r in ph.rows() if r["text"] == "Nearest fuel"))
        self.assertIsNotNone(ph.core.gps)
        ph.press(next(r for r in ph.rows() if r["text"] == "Clear route"))
        self.assertIsNone(ph.core.gps)

    def test_ready_made_ok_does_nothing_while_driving(self):
        ph, clock, _ = rig()
        ph.show("pad")
        ph.pads.ev = [("ok", False)]
        ph.tick(clock(), 50.0)
        self.assertEqual(ph.page, "home")
        ph.pads.ev = [("ok", True)]
        ph.tick(clock(), 50.0)
        self.assertEqual(ph.page, "jobs")

    def test_walking_with_the_dpad(self):
        ph, clock, _ = rig()
        ph.show("pad")
        for a in ("right", "down", "ok"):
            ph.nav(a)
        self.assertEqual(ph.page, "shop")
        ph.nav("back")
        ph.nav("back")
        self.assertFalse(ph.open_)
        ph.show("pad", "settings")
        for _ in range(40):                                    # goes round, never onto a headline
            ph.nav("down")
            self.assertFalse(ph.rows()[ph.sel["settings"]]["head"])

    def test_f7_and_the_phone_are_never_both_open(self):
        ph, clock, _ = rig()
        ph.show("pad")
        ph.mode.state = "menu"
        ph.tick(clock(), 0.0)
        self.assertFalse(ph.open_)
        ph.key.hit = True
        ph.tick(clock(), 0.0)
        ph.mode.close.assert_called_once()
        self.assertTrue(ph.open_)

    def test_f7_gives_the_keyboard_back_to_the_game(self):
        """Not to the phone's window, which is gone by then."""
        ph, clock, _ = rig()
        ph.mode.ui = mock.Mock(prev_fg=5)                      # F7 took it from the phone's window (5)
        ph.show("key")
        ph.mode.state = "menu"
        with mock.patch.object(ed, "give_focus") as gf:
            ph.tick(clock(), 0.0)
        self.assertEqual((ph.open_, ph.mode.ui.prev_fg), (False, 77))
        gf.assert_not_called()                                 # F7 has it now
        ph.mode.state = "closed"
        ph.show("key")
        with mock.patch.object(ed, "give_focus") as gf, mock.patch.object(ph.mode, "go"), \
                mock.patch.object(ph.mode, "open_menu", side_effect=lambda: gf.assert_called_once_with(77)) as om:
            ph.f7("settings", "All settings")["do"]()
        om.assert_called_once()

    def test_f7_while_the_quick_wheel_is_up(self):
        ph, clock, _ = rig()
        ph.set("quick", True)
        ph.key.hit = ph.key.held = True
        ph.tick(clock(), 0.0)
        clock.t += P.HOLD_S + 0.1
        ph.tick(clock(), 0.0)
        ph.pads.vec = (1.0, 0.0)
        ph.tick(clock(), 0.0)
        ph.mode.state = "menu"
        ph.tick(clock(), 0.0)
        self.assertIsNone(ph.wheel)
        self.assertEqual(ph.ui.wheels[-1], (None, None))
        ph.mode.state, ph.key.held = "closed", False
        ph.tick(clock(), 0.0)
        self.assertFalse(ph.open_)

    def test_an_old_confirm_box_does_not_come_back(self):
        ph, clock, net = rig()
        ph.show("pad", "titles")
        ph.ask("buy_title", {"title": "x"})
        self.assertEqual(ph.page, "box")
        ph.hide()
        clock.t += 3600
        ph.show("pad")
        self.assertEqual((ph.page, ph.box), ("titles", None))
        net.act.assert_not_called()

    def test_the_phone_key_is_never_another_key_of_the_app(self):
        ph, _, _ = rig()
        self.assertEqual(P.free_key(ph)[1], "F6")
        ph.mode.key, ph.c["drag_accept_key"] = "F6", "f5"
        keys, key = P.free_key(ph)
        self.assertEqual(key, "F4")
        self.assertFalse({"F5", "F6"} & set(keys))
        ph.c["some_talk_key"] = "k:115"                        # F4 by its Windows number
        self.assertEqual(P.free_key(ph)[1], "F3")
        ph.st["key"], ph.c["other_key"] = "off", "off"
        self.assertEqual(P.free_key(ph)[1], "off")

    def test_quick_wheel(self):
        ph, clock, _ = rig()
        ph.set("quick", True)
        ph.key.hit = ph.key.held = True
        ph.tick(clock(), 0.0)
        self.assertFalse(ph.open_)
        ph.key.held = False                                    # a short press is the phone
        ph.tick(clock(), 0.0)
        self.assertTrue(ph.open_)
        ph.hide()
        ph.key.hit = ph.key.held = True
        ph.tick(clock(), 0.0)
        clock.t += P.HOLD_S + 0.1
        ph.tick(clock(), 0.0)
        self.assertIsNotNone(ph.wheel)
        ph.pads.vec = (1.0, 0.0)                               # right = the third of eight
        ph.tick(clock(), 0.0)
        ph.key.held = False
        ph.tick(clock(), 0.0)
        self.assertIsNone(ph.wheel)
        self.assertEqual((ph.open_, ph.page), (True, "map"))

    def test_quick_wheel_off_opens_at_once(self):
        ph, clock, _ = rig()
        self.assertFalse(ph.st["quick"])
        ph.key.hit = ph.key.held = True
        ph.tick(clock(), 0.0)
        self.assertTrue(ph.open_)

    def test_wheel_pick(self):
        self.assertEqual([P.wheel_pick(v, None, None, 8) for v in ((0, -1), (1, 0), (0, 1), (-1, 0), None)], [0, 2, 4, 6, None])
        self.assertIsNone(P.wheel_pick(None, (510, 500), (500, 500), 8))
        self.assertEqual(P.wheel_pick(None, (600, 500), (500, 500), 8), 2)

    def test_messages_and_unread(self):
        ph, clock, _ = rig()
        ph.watch()
        base = ph.unread()
        clock.t += 1
        ph.core.toast("warn", "Speed camera ahead")
        self.assertEqual(ph.unread(), base + 1)
        self.assertIn("Speed camera ahead", [t for _k, t in ph.core.toasts])
        clock.t += 1
        ph.show("pad")
        ph.push("messages")
        self.assertIn("Speed camera ahead", [r["text"] for r in ph.rows()])
        self.assertEqual(ph.unread(), base)
        ph.close()
        self.assertNotIn("toast", vars(ph.core))

    def test_bet_offer_is_answered_from_messages(self):
        ph, clock, net = rig()
        b = ph.mode.data()["offers"][0]
        ph.show("pad", "bet:" + b["id"])
        ph.press(next(r for r in ph.rows() if r["text"] == "Decline"))
        clock.t += 1
        ph.box_ok()
        self.assertEqual(net.act.call_args[0][:2], ("bet_decline", {"bet": b["id"]}))

    def test_police(self):
        ph, clock, _ = rig()
        near = [{"name": "Kim", "stars": 2, "d": 30.0, "v": 0.0, "car": "Test", "can": True}]
        ph.core.duty.on = True
        with mock.patch.object(ph.core, "bust_targets", lambda: near), mock.patch.object(ph.core, "plate_targets", lambda: []):
            ph.show("pad", "police")
            self.assertIn("Kim", [r["text"] for r in ph.rows()])
            ph.push("cop:Kim")
            ph.press(next(r for r in ph.rows() if r["text"] == "Bust"))
        self.assertEqual(ph.rp.hits, [("bust", "Kim")])

    def test_add_rows_of_another_module(self):
        with mock.patch.dict(P.EXTRA, {}, clear=True):
            hit = []
            P.add_rows("bank", lambda ph: [P.row("Loan", do=lambda: hit.append(1))])
            ph, _, _ = rig()
            ph.show("pad", "bank")
            ph.press(ph.rows()[-1])
            self.assertEqual(hit, [1])
            P.add_rows("bank", lambda ph: 1 / 0)               # a broken one costs its own rows, not the page
            self.assertEqual((ph.rows()[0]["text"], ph.rows()[-1]["text"]), ("Wallet", "Loan"))
            with mock.patch.object(ph, "p_bank", side_effect=KeyError("x")):
                self.assertIn("could not be drawn", ph.rows()[0]["text"])

    def test_a_list_that_changed_under_the_finger_does_nothing(self):
        ph, _, _ = rig()
        hit = []
        with mock.patch.object(ph, "rows", lambda: [P.row(names[0], do=lambda: hit.append(names[0]))]):
            names = ["A"]
            ph.show("pad", "bank")
            names[0] = "B"
            ph.click_row(0)
            self.assertEqual(hit, [])
            ph.redraw()
            ph.click_row(0)
            self.assertEqual(hit, ["B"])

    def test_learn_a_button_and_keep_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "phone.json")
            ph, clock, _ = rig(path)
            ph.show("pad", "buttons")
            ph.press(next(r for r in ph.rows() if r["text"] == "Open the phone"))
            self.assertEqual(ph.pads.learning, "open")
            ph.pads.learning, ph.pads.learned = None, ("open", "x:lb")
            ph.tick(clock(), 0.0)
            ph.set("text", 130)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["binds"], {"open": "x:lb"})
            ph2, _, _ = rig(path)
            self.assertEqual((ph2.st["text"], ph2.pads.binds), (130, {"open": "x:lb"}))
            ph2.tick(clock(), 0.0)
            self.assertEqual(ph2.pads.mode, "idle")            # listens for the open button only

    def test_junk_settings(self):
        for v in (None, [], {"key": 5, "text": "big", "binds": [], "layouts": {"all": 3, "../x": {}}, "quick": 1, "by": ["all"]}):
            s = P.clean(v)
            self.assertEqual({k: s[k] for k in ("key", "text", "quick", "by", "binds")},
                             {"key": "F6", "text": 100, "quick": False, "by": "all", "binds": {}})

    def test_a_broken_tick_never_gets_out(self):
        ph, clock, _ = rig()
        with mock.patch.object(ph, "tick", side_effect=RuntimeError("x")), mock.patch.object(ed, "_say"):
            ph.safe_tick(clock(), 0.0)

    def test_off_in_config_and_without_menu(self):
        self.assertIsNone(ed.make_phone({"phone": False}, object()))
        self.assertIsNone(ed.make_phone({}, None))


class DrawTest(unittest.TestCase):
    """Real Tk canvases, never shown."""

    def setUp(self):
        self.hide = F.hidden()
        self.addCleanup(self.hide.close)
        self.root = F.tk_root()

    def test_nothing_runs_off_the_phone(self):
        P._spanish()
        self.addCleanup(evo_i18n.set_lang, evo_i18n.LANG)
        evo_i18n.hook_tk()
        for lang in ("en", "es"):
            evo_i18n.set_lang(lang)
            for screen in ((1280, 720), (1920, 1080), (2560, 1440)):
                for text in (100, 150):
                    ph, clock, _ = rig()
                    ph.ui = P.PhoneUI(ph, self.root, screen)
                    ph.st["text"] = text
                    ph.core.set_duty(True)
                    for page in [None] + [a[0] for a in P.APPS] + ["contracts", "titles", "buttons", "class:street", "crewfind"]:
                        ph.stack = ["home"] + ([page] if page else [])
                        v = ph.view()
                        for pg in ([None] if not page else ph.ui.pages(v["rows"]) if ph.ui.win else [None]):
                            if pg:
                                ph.sel[page] = pg[0][0]
                            ph.ui.draw(ph.view())
                            w, h, x, y = map(int, re.split(r"[x+]", ph.ui.geo))
                            self.assertTrue(x >= 0 and y >= 0 and x + w <= screen[0] and y + h <= screen[1])
                            for i in ph.ui.cv.find_all():
                                if ph.ui.cv.type(i) == "text":
                                    a, b, c, d = ph.ui.cv.bbox(i)
                                    s = ph.ui.cv.itemcget(i, "text")
                                    self.assertTrue(a >= 0 and c <= w + 1 and b >= 0 and d <= h, (lang, screen, text, page, s))
                    ph.ui.win.destroy()

    def test_all_texts_have_spanish(self):
        P._spanish()
        import evo_i18n_es
        self.assertFalse([k for k, v in P.ES.items() if evo_i18n._PH.findall(k) and set(evo_i18n._PH.findall(k)) != set(evo_i18n._PH.findall(v))])
        with open(P.__file__, encoding="utf-8") as f:
            src = f.read().split("\nES = {")[0]
        known = {**evo_i18n_es.TABLE["exact"], **evo_i18n_es.TABLE["templates"], **P.ES}
        # a text over two lines of code is checked by its first line
        texts = set(re.findall(r'(?<!_)(?:row|say|f7)\((?:"(?:err|warn|ok)", )?"([A-Z][^"{}\\]+)"', src)) | set(re.findall(r'return "([A-Z][^"]+)"', src))
        texts |= {a[1] for a in P.APPS} | {q[1] for q in P.QUICK} | set(P.Phone.TITLES.values()) | {b[1] for b in P.Phone.BUTTONS}
        texts |= set(C.NAMES.values())
        self.assertGreater(len(texts), 100)
        self.assertEqual(sorted(t for t in texts if not any(k.startswith(t) for k in known)), [])

    def test_quick_wheel_draws(self):
        ph, _, _ = rig()
        ui = P.PhoneUI(ph, self.root, (1280, 720))
        with mock.patch.object(P, "_pass_clicks"):
            ui.wheel(ph.quick_items(), None)
            ui.wheel(ph.quick_items(), 3)
            self.assertGreater(len(ui.wcv.find_all()), 16)
            ui.wheel(None, None)
        ui.wwin.destroy()


class CardsTest(unittest.TestCase):
    PILLS = [("main", [("t", "€12,450", "num", 16, "#ffffff")]), ("toast", [("t", "New rank", "text", 13, "#ffffff")])]

    def setUp(self):
        self.hide = F.hidden()
        self.addCleanup(self.hide.close)
        self.root = F.tk_root()
        self.hb = ed.HudBar(self.root, {})
        self.addCleanup(self.hb.win.destroy)
        self.saved = 0
        self.st = P.clean({})
        self.cards = C.Cards(ed, {}, self.st, self.save, self.root, clock=F.Clock())
        self.addCleanup(self.cards.close)

    def save(self):
        self.saved += 1

    def test_nothing_moved_nothing_changes(self):
        S = self.hb.S
        self.cards.apply()
        self.assertEqual(self.hb.S, S)
        self.assertIs(self.cards.take(self.hb, self.PILLS), self.PILLS)
        self.assertEqual(self.cards.wins, {})

    def test_a_moved_card_leaves_the_bar_and_redraws_only_on_change(self):
        self.st["layouts"]["all"] = {"cards": {"main": [0.2, 0.8, 1.5]}}
        self.cards.apply()
        left = self.cards.take(self.hb, self.PILLS)
        self.assertEqual([p[0] for p in left], ["toast"])
        w = self.cards.wins["main"]
        for _ in range(50):
            self.cards.take(self.hb, self.PILLS)
        self.assertEqual(w.draws, 1)
        W, H, x, y = map(int, re.split(r"[x+]", w.geo))
        self.assertAlmostEqual(x + W / 2, 0.2 * self.hb.sw, delta=2)
        self.assertAlmostEqual(y + H / 2, 0.8 * self.hb.sh, delta=3)
        self.cards.take(self.hb, self.PILLS[1:])               # nothing to say: the window goes
        self.assertFalse(w.shown)

    def test_a_card_never_leaves_the_screen(self):
        for spot in ([0, 0, 2.0], [1, 1, 2.0]):
            self.st["layouts"]["all"] = {"cards": {"main": spot}}
            self.cards.apply()
            self.cards.take(self.hb, self.PILLS)
            W, H, x, y = map(int, re.split(r"[x+]", self.cards.wins["main"].geo))
            self.assertTrue(0 <= x and x + W <= self.hb.sw and 0 <= y and y + H <= self.hb.sh)

    def test_text_size_grows_the_bar_and_goes_back(self):
        S = self.hb.S
        self.st["text"] = 150
        self.cards.apply()
        self.assertGreaterEqual(self.hb.S, S)
        self.assertAlmostEqual(self.hb.S, S * C.text_cap(ed, self.hb.sw, self.hb.sh, 1.5))
        self.st["text"] = 100
        self.cards.apply()
        self.assertEqual(self.hb.S, S)
        self.assertGreater(C.text_cap(ed, 1920, 1080, 1.5), 1.3)

    def test_layout_per_car(self):
        self.st["by"] = "car"
        self.st["layouts"] = {"all": {"cards": {"main": [0.5, 0.5, 1.0]}}, "car:test_car": {"cards": {"main": [0.1, 0.1, 1.0]}}}
        car = ["Test Car"]
        self.cards.car_name = lambda: car[0]
        self.cards.tick(10.0)
        self.assertEqual((self.cards.key, self.cards.layout["cards"]["main"][0]), ("car:test_car", 0.1))
        car[0] = "Other"
        self.cards.tick(12.0)
        self.assertEqual((self.cards.key, self.cards.layout["cards"]["main"][0]), ("car:other", 0.5))
        self.assertEqual(C.layout_key("job", "", ""), "all")

    def test_edit_drag_resize_done(self):
        ed_ = self.cards.edit()
        self.assertEqual(self.cards.take(self.hb, self.PILLS), [])
        x, y, w, h = ed_.box("main")
        ed_.press("main", x + 5, y + 5, 5, 5)
        ed_.move(x - 195, y + 305)
        ed_.release()
        ed_.press("main", x + w, y + h, w - 2, h - 2)
        ed_.move(x + w + 40, y + h)
        ed_.release()
        self.assertGreater(ed_.spots["main"][2], 1.0)
        self.assertEqual(self.saved, 0)
        ed_.end(True)
        self.assertEqual(self.saved, 1)
        self.assertEqual(list(self.st["layouts"]["all"]["cards"]), ["main"])
        self.assertIsNone(self.cards.editor)
        self.cards.reset()
        self.assertEqual(self.st["layouts"], {})

    def test_cancel_keeps_nothing(self):
        ed_ = self.cards.edit()
        ed_.resize("next", 1.4)
        ed_.end(False)
        self.assertEqual((self.saved, self.st["layouts"]), (0, {}))

    def test_junk_layouts(self):
        self.assertEqual(C.clean_layout({"cards": {"main": [2, 0, 1], "x": [0, 0, 1], "next": [True, 0, 1]}, "map": "x"}), {"cards": {}})
        self.assertEqual(C.snap(955, 100, 1920), 960)
        self.assertEqual(C.snap(63, 100, 1920), 60)

    def test_roleplay_overlay_zoom(self):
        a, b = A.hud_layout(1920, 1080), A.hud_layout(1920, 1080, zoom=1.0)
        self.assertEqual(a, b)
        big = A.hud_layout(1920, 1080, zoom=1.5)
        self.assertGreater(big["W"], a["W"] * 1.3)
        for sw, sh in ((1280, 720), (1920, 1080), (2560, 1440)):
            lay = A.hud_layout(sw, sh, "large", "L", 2.0)
            x, y = A.clamp_xy(sw, sh, lay["W"], lay["H"], sw // 2, sh)
            self.assertTrue(x >= 0 and x + lay["W"] <= sw and y >= 0 and y + lay["H"] <= sh)


class MapCardTest(unittest.TestCase):
    """The roleplay overlay (the real RPHud) as a card."""

    def setUp(self):
        self.hide = F.hidden()
        self.addCleanup(self.hide.close)
        root = F.tk_root()
        clock = F.Clock()
        self.c = ed.menu_defaults(ed.career_defaults({}))
        A.rp_defaults(self.c, ed)
        self.c["roleplay"] = True
        w, counted, src = T.world()
        drive = A.DemoDrive(w, [(0, 0), (400, 0), (800, 0)], t0=clock())
        gate = A.EifelGate(lambda: (A.DemoStatic(clock, None), "demo"))
        self.rp = A.RPMode(self.c, ed, A.DemoTele(drive), root=root, own_root=False, net=A.DemoRPNet(clock), clock=clock, demo=True,
                           loader=A.DemoLoader(w, counted, src), hud=True, gate=gate)
        self.addCleanup(self.rp.voice.stop)
        for _ in range(5):
            clock.t += 0.1
            self.rp.tick(clock(), 30.0)
        self.assertIsNotNone(self.rp.hud)
        self.hb = ed.HudBar(root, {})
        self.addCleanup(self.hb.win.destroy)
        self.st = P.clean({})
        self.cards = C.Cards(ed, self.c, self.st, lambda: None, root, rp=lambda: self.rp, clock=clock)
        self.addCleanup(self.cards.close)

    def middle(self):
        x, y, w, h = self.rp.hud.geo
        return (x + w / 2.0) / self.rp.hud.sw, (y + h / 2.0) / self.rp.hud.sh

    def test_without_a_layout_it_stays(self):
        geo = self.rp.hud.geo
        self.cards.apply()
        self.assertEqual(self.rp.hud.geo, geo)

    def test_move_resize_and_put_back(self):
        home, pos = self.rp.hud.geo, self.c.get("rp_hud_pos")
        e = self.cards.edit()
        x, y, w, h = e.box("map")
        self.assertEqual((x, y, w, h), home)
        e.press("map", x + 9, y + 9, 9, 9)
        e.move(x + 9, y + 9 - 150 if y > 200 else y + 159)
        e.release()
        e.resize("map", 0.7)
        want = e.box("map")
        e.end(True)
        got = self.rp.hud.geo
        self.assertLess(got[2], home[2])
        self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(got, want)), (got, want))
        self.cards.tick(100.0)
        self.assertEqual(self.rp.hud.geo, got)                 # it stays there
        e = self.cards.edit()
        e.put_back()
        e.end(True)
        self.assertEqual((self.rp.hud.geo, self.c.get("rp_hud_pos") or ""), (home, pos or ""))

    def test_f7s_own_map_setting_wins_after_that(self):
        self.st["layouts"]["all"] = {"cards": {}, "map": [0.05, 0.4, 1.0]}
        self.cards.tick(10.0)
        self.assertAlmostEqual(self.middle()[1], 0.4, delta=0.01)
        self.c["rp_hud_pos"] = ""
        self.cards.tick(20.0)
        self.assertNotIn("map", self.st["layouts"]["all"])
        self.assertEqual(self.c["rp_hud_pos"], "")


class LiveMakeTest(unittest.TestCase):
    """evo_drift.make_phone with the real menu and HUD bar, as run_live does it."""

    def test_make_tick_close(self):
        with F.hidden():
            root = F.tk_root()
            hb = ed.HudBar(root, {})
            clock = F.Clock()
            mode = F.make_mode(net=ed._DemoMenuNet(True, clock=clock), clock=clock, ui=lambda m: ed.MenuUI(m, root))
            mode.demo = True                                   # no phone.json
            with mock.patch.object(P, "make_key", lambda host, key: FakeKey()), mock.patch.object(ed, "_say"), \
                    mock.patch.object(D, "Pads", side_effect=AssertionError):
                ph = ed.make_phone(mode.c, mode)
                self.assertIsNotNone(ph)
                try:
                    ph.key.hit = True
                    with mock.patch.object(ph.pads, "want"):
                        ph.tick(clock(), 0.0)
                        self.assertTrue(ph.open_)
                        self.assertIs(hb.cards, ph.cards)
                        ph.stack = ["home", "settings"]
                        ph.move_cards()
                        self.assertIsNotNone(ph.cards.editor)
                        ph.tick(clock(), 60.0)                 # driving off ends it
                        self.assertIsNone(ph.cards.editor)
                finally:
                    ph.close()
                    hb.win.destroy()


if __name__ == "__main__":
    unittest.main()
