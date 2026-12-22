"""The app's half of playing together (evo_social_app): what goes into the position posts, what the answers do, the
Nearby page in English and Spanish at 1920x1080 and 1280x720, and the strip next to the HUD. No game, no network, no
window on the screen. Run: python run_test.py test_social_app"""
import json
import os
import re
import tempfile
import unittest
from unittest import mock

import evo_drift as ed
import evo_i18n
import evo_rp_app as A
import evo_social as so
import evo_social_app as SA
import test_evo_rp_app as T


def setUpModule():
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()


def ans(**kw):
    return {"ok": True, "soc": dict({"v": 1, "near": 2, "crew": True, "ev": [], "res": [], "calls": [], "help": None,
                                     "vote": None}, **kw)}


def say(i, name="Bert", w="b" * 12, **kw):
    return dict({"id": i, "kind": "say", "ch": "near", "name": name, "w": w, "age": 0}, **kw)


CALL = {"id": "0123456789", "name": "Cleo", "w": "c" * 12, "x": 500.0, "z": 0.0, "d": 1800, "mine": False}
VOTE = {"id": "0123456789", "in": False, "mine": None, "left_s": 60, "voted": 1,
        "cars": [{"name": f"Driver {i}", "car": f"Porsche 911 GT3 RS number {i}", "own": i == 1} for i in range(10)]}
SEND = {"shop": {"social": {"send": {"min": 100, "max": 5000, "fee_pct": 5}, "help": {"pay": 200, "litres": 10}}},
        "social": {"send_max": 5000, "why": ""}}


class Core(unittest.TestCase):
    def setUp(self):
        self.core, _s, self.clock = T.make_core(with_world=False)
        self.core.feed(T.sample(self.clock.t, 0.0, 0.0), True)
        self.soc = self.core.soc

    def body(self):
        return self.core.pos_body()[0].get("soc")

    def test_a_post_carries_it_and_off_carries_nothing(self):
        self.assertEqual(self.body(), {"v": 1, "mode": "quick", "ack": 0, "ops": []})
        self.core.c["rp_social"] = "off"
        self.assertIsNone(self.body())
        self.core.c["rp_social"] = "nonsense"
        self.assertEqual(self.body()["mode"], "quick")
        self.core.share = False
        self.assertIsNone(self.core.pos_body()[0])

    def test_a_full_post_stays_under_4_kb(self):
        self.core.c["rp_social"] = "chat"
        for i in range(6):
            self.soc.say("near", text=str(i) + "\u00f1" * 118)
        b = self.core.pos_body()[0]
        self.assertGreaterEqual(len(b["soc"]["ops"]), 1)
        self.assertLess(len(json.dumps(b)), 4000)

    def test_an_own_message_goes_again_until_it_is_answered(self):
        self.soc.say("near", q="hello")
        a, b = self.body()["ops"], self.body()["ops"]
        self.assertEqual(a, b)
        self.core.on_pos(200, ans(res=[{"k": a[0]["k"], "ok": True, "msg": ""}]), [])
        self.assertEqual(self.body()["ops"], [])
        self.soc.say("near", q="hello")
        self.clock.t += SA.OP_WAIT_S + 1
        self.assertEqual(self.body()["ops"], [])
        self.assertIn("Not sent: no contact", [t for _k, t in self.core.toasts])

    def test_words_are_checked_before_they_go(self):
        for bad in ("discord.gg/x", "faggot", "  "):
            with self.assertRaises(ValueError):
                self.soc.say("near", text=bad)
        self.assertEqual(self.body()["ops"], [])

    def test_answers(self):
        self.core.on_pos(200, ans(ev=[say(5, q="follow"), say(6, text="hi"), say(7, q="unknown"), {"id": 8, "kind": "new"}]), [])
        self.assertEqual([r.get("q") or r["text"] for r in self.soc.rows], ["follow", "hi"])
        self.assertEqual(self.body()["ack"], 8)
        self.core.on_pos(200, ans(ev=[say(6, text="hi")]), [])
        self.assertEqual(len(self.soc.rows), 2)
        for junk in (5, [], {"v": 2}, {"v": 1, "near": "x", "ev": 5, "res": {}, "calls": [1, {}], "help": 3, "vote": {"cars": 1}},
                     {"v": 1, "ev": [None, {"id": "x"}], "res": [None, {"k": 5}], "vote": {"cars": [5, {}]}}):
            self.core.on_pos(200, {"ok": True, "soc": junk}, [])
        self.core.on_pos(200, {"ok": True}, [])                             # a website without it
        self.assertEqual((self.soc.near, self.soc.calls), (0, []))

    def test_mute_is_kept_on_this_pc(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x", SA.FILE)
            s = SA.Social(self.core, p)
            s.on_answer(ans(ev=[say(5, text="noise"), say(6, "Cleo", "c" * 12, text="hello")]))
            s.mute("b" * 12, "Bert")
            s.on_answer(ans(ev=[say(7, text="more noise")]))
            self.assertEqual([r["text"] for r in s.rows], ["hello"])
            with open(p, encoding="utf-8") as f:
                self.assertNotIn("noise", f.read())
            s2 = SA.Social(self.core, p)
            s2.on_answer(ans(ev=[say(8, text="noise again")]))
            self.assertEqual(len(s2.rows), 0)
            s2.unmute_all()
            self.assertEqual(SA.Social(self.core, p).muted, {})

    def test_the_route_to_a_call_goes_with_the_help(self):
        self.soc.on_answer(ans(calls=[CALL]))
        self.soc.go_help(self.soc.calls[0])
        self.assertEqual(self.core.gps["x"], 500.0)
        self.assertEqual(self.body()["ops"][0]["op"], "help_go")
        self.soc.on_answer(ans(calls=[dict(CALL, mine=True)]))
        self.soc.after_help()
        self.soc.on_answer(ans(ev=[{"id": 9, "kind": "helped", "name": "Cleo", "paid": True}]))
        self.assertIsNone(self.core.gps)
        self.assertEqual(self.soc.rows[-1]["text"], "You helped Cleo. Thank you!")          # no reward promised while it is off
        self.soc.me(SEND)
        self.assertIn("reward", SA.event_text({"kind": "helped", "name": "Cleo", "paid": True}, True))

    def test_a_whole_talk_with_the_real_hub(self):
        hub = so.Hub(b"k", clock=self.clock)
        ctx = {"name": "Anna", "crew": None, "x": 0.0, "z": 0.0, "v": 0.0, "fuel": 1.0, "show": False, "car": "A"}
        hub.step("b", {"v": 1, "mode": "quick"}, dict(ctx, name="Bert"), self.clock.t)
        self.soc.say("near", q="hello")
        self.soc.on_answer({"soc": hub.step("a", self.body(), ctx, self.clock.t)})
        self.assertEqual([(r["q"], r["me"]) for r in self.soc.rows], [("hello", True)])
        self.assertEqual(self.soc.strip_rows(self.clock.t), [])                         # the own one is not shown while driving
        self.assertEqual(hub.step("b", {"v": 1, "mode": "quick"}, dict(ctx, name="Bert"), self.clock.t)["ev"][0]["name"], "Anna")


class Words(unittest.TestCase):
    def test_every_phrase_is_there_in_both_languages(self):
        self.assertEqual(set(SA.TEXTS), set(so.PHRASES))
        self.assertEqual(set(SA.ES_TEXTS), set(so.PHRASES))
        self.assertTrue(set(SA.KEYS) <= set(so.PHRASES))

    def test_spanish_keeps_the_places(self):
        for en, es in SA.ES.items():
            self.assertEqual(sorted(re.findall(r"\{\d\}", en)), sorted(re.findall(r"\{\d\}", es)), en)

    def test_every_answer_has_spanish(self):
        """Each reason evo_social can give (read from its source) and the career's own answers."""
        src = open(so.__file__, encoding="utf-8").read()
        said = re.findall(r'raise ValueError\(f?"([^"]+)"', src) + re.findall(r'return 0, f?"([^"]+)"', src)
        self.assertGreater(len(said), 40)
        said = [re.sub(r"\{[^{}]*\}", "7", t) for t in said]
        said += ["\u20ac500 sent to Bob (\u20ac25 fee)", "you helped Bob: \u20ac200", "this is not open yet", "pick how much to send",
                 "You cannot write for 7 min"]
        with spanish():
            self.assertEqual([t for t in said if evo_i18n.tr(t) == t], [])

    def test_a_spanish_text_is_not_translated_again(self):
        """The menu and the Tk hook both ask for the translation: a Spanish text has to stay what it is."""
        with spanish():
            for es in [v for v in SA.ES.values() if v not in SA.ES_TEXTS.values()]:         # the phrases are drawn raw
                t = re.sub(r"\{(\d)\}", lambda m: "7%s" % m.group(1), es)
                for x in (t, t.upper()):
                    self.assertEqual(evo_i18n.tr(x), x, es)

    def test_a_players_words_are_drawn_as_written(self):
        with spanish():
            for t in ("Yes", "Fuel", "1 driver near you", "sent X to Y"):
                self.assertEqual(evo_i18n.tr(SA.raw(t)), SA.raw(t))
            self.assertEqual(evo_i18n.tr("12 drivers near you"), "12 pilotos cerca")
            self.assertEqual(SA.phrase("yes"), "S\u00ed")

    def test_long_lines_are_cut(self):
        f = len
        self.assertEqual([x.strip("\u200b").replace("\u00a0", " ") for x in SA.split_lines(f, "aaa bbb ccc", 7, 2)], ["aaa bbb", "ccc"])
        out = SA.split_lines(f, "x" * 50, 10, 2)
        self.assertEqual(len(out), 2)
        self.assertTrue(out[1].endswith("\u2026"))


class spanish:
    """Spanish with this module's texts in it (evo_i18n.add does that in the app; without it they are loaded here)."""

    def __enter__(self):
        import evo_i18n_es
        t = {k: dict(v) for k, v in evo_i18n_es.TABLE.items()}
        for en, es in SA.ES.items():
            t.setdefault("templates" if "{0}" in en else "exact", {}).setdefault(en, es)
        evo_i18n.load(t)
        self.was = evo_i18n.LANG
        evo_i18n.LANG = "es"
        evo_i18n._CACHE.clear()

    def __exit__(self, *a):
        evo_i18n.LANG = self.was
        evo_i18n._CACHE.clear()


class Pages(unittest.TestCase):
    SIZE = (1920, 1080)

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = T.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")
        evo_i18n.hook_tk()

    def setUp(self):
        self.saved = (dict(ed.MENU_SCREENS), dict(ed.MENU_ART))
        self.clock = T.Clock()
        real = ed.MenuUI
        with mock.patch.object(ed, "MenuUI", lambda m, r, screen=None: real(m, r, screen=self.SIZE)):
            self.mode, mnet = T.demo_menu(self.root, self.clock)
        self.rp = T.rp_mode(self.mode, mnet, self.clock)
        for _ in range(30):
            self.clock.t += 0.1
            self.rp.tick(self.clock.t)
        self.soc, self.pg = self.rp.core.soc, self.rp.page.social
        self.rp.net.post_pos = lambda *a: None                              # from here on only what a test feeds
        self.rp.net._out.clear()

    def tearDown(self):
        ed.MENU_SCREENS.clear()
        ed.MENU_SCREENS.update(self.saved[0])
        ed.MENU_ART.clear()
        ed.MENU_ART.update(self.saved[1])

    def feed(self, **kw):
        self.soc.on_answer(ans(**kw))

    def page(self, tab="msg", target="rp_social"):
        self.pg._tab(tab)
        mode = self.mode
        mode.go(target)
        mode._data_key = None
        mode.ui.render()
        ui = mode.ui
        cv, S = ui.cv, ui.S
        texts, boxes = [], []
        for i in cv.find_all():
            b = cv.bbox(i)
            if not b or b[0] < (ed.MENU_RAIL + 20) * S or b[1] < (ui.CY - 1) * S:
                continue
            t = cv.itemcget(i, "text") if cv.type(i) == "text" else ""
            self.assertLessEqual(b[2], (ui.CX + ui.CW + 2) * S, (tab, t))
            self.assertLessEqual(b[3], (ui.CY + 620 + 2) * S, (tab, t))
            if t.strip():
                self.assertNotIn("could not be drawn", t)
                texts.append(t.replace("\u00a0", " ").replace("\u200b", ""))
                boxes.append((b, t))
        for n, (a, ta) in enumerate(boxes):                                 # no text over another text
            for b, tb in boxes[n + 1:]:
                w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
                self.assertFalse(w > 3 and h > 5 * S, (tab, ta, tb, a, b))
        return texts

    def up(self, *a):
        return [t.upper() for t in self.page(*a)]

    def full(self):
        self.soc.me(SEND)
        self.rp.core.c["rp_social"] = "chat"
        self.rp.core.others = [{"name": "Bert the very long name", "d": 40}, {"name": "Cleo", "d": 90}]
        long = "This is a rather long message with many words in it, up to the last allowed letter of the whole hundred and twenty."
        a = self.soc.ack + 1
        self.feed(ev=[say(a + i, q=so.PHRASES[i]) for i in range(3)]
                  + [say(a + 10 + i, "A driver with a long name", text=long) for i in range(6)],
                  calls=[dict(CALL, id=f"{i:010x}", mine=i == 0, name=f"A driver with a long name {i}") for i in range(6)], vote=VOTE)
        self.soc.muted = {"x" * 12: "Somebody"}

    def test_a_closed_mouth_is_explained(self):
        self.feed(quiet_s=600)
        self.assertTrue(any("You cannot write for" in t for t in self.page("msg")))
        self.assertFalse(any("You cannot write for" in t for t in self.page("help")))

    def test_a_fault_never_stops_the_position_posts(self):
        core = self.rp.core
        with mock.patch.object(self.soc, "on_answer", side_effect=KeyError("x")), mock.patch("builtins.print"):
            core.on_pos(200, {"ok": True, "me": {"driver_key": "ab"}, "soc": {}}, [])
        self.assertEqual(core.driver_key, "ab")
        with mock.patch.object(self.soc, "body", side_effect=KeyError("x")):
            body = core.pos_body()[0]
        self.assertIn("x", body)
        self.assertNotIn("soc", body)

    def test_every_tab_fits(self):
        self.full()
        for tab, _l in SA.TABS:
            self.page(tab)
        self.assertIn("MUTE", self.up())
        self.pg.rep = self.soc.rows[-1]["id"]
        self.mode.ui.render()
        self.feed(help={"left_s": 600, "helper": "Bert", "d": 2300}, vote=dict(VOTE, result=[{"name": "Driver 3"}]))
        self.assertIn("Bert is coming: 2.3 km away", self.page("help"))
        self.assertIn("WINNER", self.up("vote"))
        self.feed()
        self.assertIn("START A VOTE", self.up("vote"))
        self.assertIn("NOBODY NEEDS HELP", self.up("help"))
        self.page(target="sec-driver")

    def test_every_tab_fits_in_spanish(self):
        self.full()
        with spanish():
            for tab, _l in SA.TABS:
                texts = self.page(tab)
            self.assertIn("ENVIAR DINERO", [t.upper() for t in texts])
            m = self.page("msg")
            self.assertIn("S\u00cdGUEME", [t.upper() for t in m])
            self.assertTrue(any("rather long message" in t for t in m))        # a player's words stay as written
            self.feed()
            self.page("vote")
            self.page("help")
            self.page(target="sec-driver")
        self.mode.ui.render()

    def test_no_button_text_is_cut(self):
        self.full()
        for lang in (None, spanish()):
            if lang:
                lang.__enter__()
            try:
                t = [x for x in self.page("msg")[:40] if x.isupper() and x.endswith("\u2026")]
                self.assertEqual(t, [])
            finally:
                if lang:
                    lang.__exit__()

    def test_the_states(self):
        self.soc.at = None
        self.soc.asked = None
        self.assertIn("NO CONTACT WITH THE WEBSITE", self.up())
        self.soc.on_answer({"ok": True})
        self.assertIn("NOT OPEN YET", self.up())
        self.rp.core.c["rp_social"] = "off"
        self.assertIn("MESSAGES ARE OFF", self.up())
        self.assertIn("SENDING MONEY IS NOT OPEN YET", self.up("send"))
        self.soc.me(dict(SEND, social={"send_max": 0, "why": "pay your fines first"}))
        self.assertIn("Pay your fines first", self.page("send"))

    def test_sending_opens_a_confirm_box(self):
        self.soc.me(SEND)
        self.page("send")
        self.pg._ask(self.mode.ui, self.mode.ui.data if hasattr(self.mode.ui, "data") else {}, "Bert", "1000", 5000)
        box = self.mode.nav.modal
        self.assertEqual((box["action"], box["params"]), ("soc_send", {"to": "Bert", "amount": 1000}))
        self.assertIn(("You pay", "\u20ac1,050"), box["rows"])
        self.mode.nav.modal = None
        for to, n in (("", "1000"), ("Bert", ""), ("Bert", "50"), ("Bert", "9000")):
            self.pg._ask(self.mode.ui, {}, to, n, 5000)
            self.assertIsNone(self.mode.nav.modal)

    def test_a_waiting_message_makes_the_next_post_come_sooner(self):
        self.rp.net.next_at = self.clock.t + 10
        self.soc.look = -1e9
        self.soc.rows.clear()
        self.feed()
        self.rp.social.tick(self.clock.t)
        self.assertEqual(self.rp.net.next_at, self.clock.t + 10)
        self.soc.say("near", q="hello")
        self.rp.social.tick(self.clock.t)
        self.assertLessEqual(self.rp.net.next_at, self.clock.t + 1)

    def test_the_keys(self):
        down = set()
        with mock.patch.object(ed, "_key_is_down", lambda vk: vk in down):
            tick = lambda: (setattr(self.clock, "t", self.clock.t + 0.1), self.rp.social.tick(self.clock.t))      # noqa: E731
            down |= {0x11, 0x10, 0x32}
            tick()
            self.assertEqual(len(self.soc.out), 0)                          # off until it is switched on
            self.rp.core.c["rp_social_keys"] = True
            tick()
            tick()
            self.assertEqual([o["op"]["q"] for o in self.soc.out.values()], ["thanks"])
            down.discard(0x10)
            tick()
            down.add(0x10)
            down.discard(0x11)
            tick()
            self.assertEqual(len(self.soc.out), 1)

    def test_the_strip(self):
        hud = A.RPHud(self.root, self.rp.core, self.rp.core.c, ed, screen=self.SIZE)
        try:
            st = SA.Strip(hud)
            for w, corner in ((False, "top-left"), (True, "bottom-right")):
                self.rp.core.c["rp_hud_corner"] = corner
                hud.place()
                self.soc.pop.clear()
                self.feed(ev=[say(self.soc.ack + 1 + i, "A driver with a long name", text="word " * 23) for i in range(3)])
                st.draw(self.soc.strip_rows(self.clock.t), show=False)
                x, y, sw, sh = st.geo
                hx, hy, hw, hh = hud.geo
                self.assertTrue(0 <= y and y + sh <= self.SIZE[1], st.geo)
                self.assertTrue(y >= hy + hh if not w else y + sh <= hy, (st.geo, hud.geo))
                for i in st.cv.find_all():
                    b = st.cv.bbox(i)
                    self.assertTrue(b[2] <= sw + 2 and b[3] <= sh + 2, (b, st.geo))
            self.assertIsNone(st.rect())
            self.clock.t += SA.STRIP_S + 1
            self.assertEqual(self.soc.strip_rows(self.clock.t), [])
            self.rp.social.strip = st
            st.shown = True
            self.assertEqual(self.rp.social.rect((x, y + sh + 6, sw, 100)), (x, y, sw, sh + 106))
            st.shown = False
        finally:
            self.rp.core.c["rp_hud_corner"] = "top-left"
            if st.win is not None:
                st.win.destroy()
            hud.destroy()

    def test_the_demo_answers(self):
        d = SA.Demo(self.clock)
        for _ in range(2):
            r = d.answer({"x": 0.0, "z": 0.0, "soc": {"v": 1, "mode": "chat", "ops": []}})
        self.assertEqual((r["near"], len(r["ev"])), (3, 1))


class Pages720(Pages):
    SIZE = (1280, 720)


if __name__ == "__main__":
    unittest.main()
