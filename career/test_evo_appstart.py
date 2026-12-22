"""The guided first day, help and "what is new" (evo_appstart.py) on the real RPCore, MenuUI and engine shapes, with a
made-up village and driver. No game, no network, hidden Tk."""
import json
import os
import tempfile
import types
import unittest
import zipfile
from unittest import mock

import evo_appstart as S
import evo_i18n as I
import evo_i18n_es as ES
import evo_report
import evo_rp as R
import test_evo_rp_app as T
import test_menu2 as TM

ed, A = T.ed, T.A


def setUpModule():
    TM.setUpModule()
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()
    TM.tearDownModule()


def known(xp=20, first_day=None, **kw):
    pv = dict({"driver": "Max Eifel", "xp": xp, "money": 500}, **kw)
    if first_day is not None:
        pv["first_day"] = dict({"taxi": False, "delivery": False, "fuel": False, "reward": 300, "paid": ""}, **first_day)
    return {"ok": True, "known": True, "private": pv}


class HealthTest(unittest.TestCase):
    def codes(self, **f):
        return [p[0] for p in S.health(f)]

    def test_all_good(self):
        self.assertEqual(self.codes(status="ok", rp_status="ok", live=True, place="eifel", fullscreen=False, share=True,
                                    map="ready", unseen_s=0), [])
        self.assertEqual(S.health({}), [])                               # nothing known: nothing claimed

    def test_each_problem(self):
        for want, f in (("fullscreen", {"fullscreen": True}), ("no_game", {"live": False}), ("away", {"live": True, "place": "away"}),
                        ("signed_out", {"status": "signed_out"}), ("bad_key", {"status": "bad_key"}),
                        ("bad_key", {"status": "ok", "rp_status": "bad_key"}), ("offline", {"status": "offline"}),
                        ("site_off", {"status": "off"}), ("no_career", {"status": "unknown"}), ("map", {"map": "failed"}),
                        ("unseen", {"live": True, "place": "eifel", "unseen_s": 999}), ("share_off", {"share": False}),
                        ("update", {"update": True})):
            self.assertEqual(self.codes(**f), [want], f)
        self.assertEqual(self.codes(status="offline", live=True, place="eifel", unseen_s=999), ["offline"])   # one cause
        self.assertEqual(set(self.codes(status="signed_out", fullscreen=True)), {"fullscreen", "signed_out"})

    def test_every_text_has_spanish_and_is_short(self):
        for what, todo in S.PROBLEMS.values():
            for t in (what, todo):
                self.assertIn(t, S.ES)
                self.assertLessEqual(len(t), 80)
        for t in list(S.TITLES.values()) + list(S.ABOUT.values()) + list(S.SAY.values()) + list(S.NEWS[0][1]):
            self.assertIn(t, S.ES)
        for en, es in S.ES.items():
            self.assertEqual(sorted(S.evo_i18n._PH.findall(en)), sorted(S.evo_i18n._PH.findall(es)), en)


class StateTest(unittest.TestCase):
    def day(self, saved=None):
        d = S.FirstDay(saved)
        d.offered = S.STEPS
        return d

    def test_only_new_drivers(self):
        for status, me, want in (("unknown", None, "new"), ("ok", known(), "old"), ("ok", known(5000), "old"),
                                 ("ok", known(5000, {}), "old"), ("ok", known(20, {}), "new"),
                                 ("ok", known(60, {"paid": "2026-12-21 10:00:00"}), "old"),
                                 ("signed_out", None, ""), ("offline", None, ""), ("starting", None, "")):
            d = self.day()
            d.look(status, me, 5.0)
            self.assertEqual(d.state, want, (status, me))

    def test_from_no_career_to_the_career(self):
        d = self.day()
        d.look("unknown", None, 1.0)
        d.look("ok", known(20), 2.0)                                     # the reward is off: still the first day
        self.assertEqual((d.state, d.step(), d.reward()), ("new", "taxi", 0))
        d.look("ok", known(40, {"taxi": True}), 3.0)
        self.assertEqual((d.step(), d.reward()), ("delivery", 300))
        self.assertTrue(d.did("fuel", 4.0))
        self.assertFalse(d.did("fuel", 5.0))
        self.assertEqual(d.step(), "delivery")
        d.offered = ("fuel",)                                            # jobs are off on the server: no promise
        self.assertEqual(d.reward(), 0)
        again = self.day(json.loads(json.dumps(d.saved())))              # the app was closed
        self.assertEqual((again.step(), sorted(again.steps)), ("delivery", ["fuel", "taxi"]))

    def test_a_hidden_old_career_is_not_new(self):
        d = self.day()
        d.look("unknown", None, 1.0)
        d.look("ok", known(9000), 2.0)
        self.assertEqual(d.state, "old")

    def test_junk_file(self):
        for junk in (None, 5, [], {"state": 3, "steps": [1], "since": "x", "told": 5}, {"state": "new", "steps": {"x": 1}}):
            self.assertIsInstance(S.FirstDay(junk).saved(), dict)

    def test_news(self):
        rows = (("7.0.0", ("b",)), ("6.3.0", ("a",)))
        self.assertEqual([v for v, _ in S.news_for("6.2.1", "6.3.0", rows)], ["6.3.0"])
        self.assertEqual([v for v, _ in S.news_for("0", "7.0.0", rows)], ["7.0.0", "6.3.0"])
        self.assertEqual(S.news_for("6.3.0", "6.3.0", rows), [])
        self.assertLessEqual(S.ver(S.NEWS[0][0]), S.ver(ed.APP_VERSION))

    def test_names(self):
        got = S.names_in({"driver": "Max Eifel", "route": {"name": "Wimbach"}, "online": [{"name": "Lotte_88"}], "drivers": ["Kai.R"]})
        self.assertEqual(got, {"Max Eifel", "Lotte_88", "Kai.R"})


class App(unittest.TestCase):
    SCREEN = (1280, 720)

    def setUp(self):
        self.root = T.tk_root()
        saved = dict(ed.MENU_SCREENS), dict(ed.MENU_ART)
        self.addCleanup(lambda: (ed.MENU_SCREENS.clear(), ed.MENU_SCREENS.update(saved[0]), ed.MENU_ART.clear(),
                                 ed.MENU_ART.update(saved[1])))
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.said, self.revealed = [], []

    def app(self, status="unknown", me=None, clock=None, version="6.3.0", taxis=True):
        self.clock = clock or T.Clock()
        menu, net = T.demo_menu(self.root, self.clock)
        self.menu, self.net = menu, net
        menu.ui = ed.MenuUI(menu, self.root, screen=self.SCREEN)
        menu.ui._build()
        menu.state = "closed"
        net.status, net.me, net.next_at, net.ofp = status, me, self.clock() + 300, "aa11"
        rp = self.rp = T.rp_mode(menu, net, self.clock)
        rp.demo = True
        w, counted, src = T.world()
        rp.core.set_world(w, counted, src)
        rp.core.board = R.make_jobs(w, rp.core.rules, T.DAY, "", routes=False)
        rp.core.practice = False
        host = types.SimpleNamespace(APP_HOME=self.tmp.name, APP_VERSION=version, _say=self.said.append, _click_through=lambda w: None)
        st = S.AppStart(menu.c, host, menu, rp, None, None, clock=self.clock, fullscreen=lambda: False, reveal=self.revealed.append)
        st.card = None
        menu.start = st
        return st

    def tick(self, st, n=1, dt=2.5, kmh=0.0):
        for _ in range(n):
            self.clock.t += dt
            st.tick(self.clock.t, kmh)
        self.assertEqual([s for s in self.said if "error" in s], [])

    def career(self, me):
        self.net.status, self.net.me = "ok", me

    def buttons(self, target):
        got, btn = {}, self.menu.ui.paint.button

        def spy(x, y, w, h, label, cb=None, *a, **k):
            got[label] = (cb, k.get("enabled", True))
            return btn(x, y, w, h, label, cb, *a, **k)
        self.menu.state = "menu"
        self.menu.nav.go(target)
        with mock.patch.object(self.menu.ui.paint, "button", spy):
            self.menu.ui.render()
        return got


class FirstDayTest(App):
    def feeder(self, x=None, z=None):
        w = T.world()[0]
        st = next(iter(w.near(0, 0, "fuel", 1e6)))
        return T.Feeder(self.rp.core, self.clock, st["x"] if x is None else x, st["z"] if z is None else z)

    def test_the_whole_day(self):
        st = self.app()
        core = self.rp.core
        voice = []
        self.rp.voice = types.SimpleNamespace(enabled=True, say=lambda t, key=None, **k: voice.append(key), set_enabled=lambda v: None)
        self.feeder()
        with mock.patch.object(type(core), "can_claim", lambda s: st.menu.net.status == "ok"):
            self.tick(st)
            self.assertEqual(st.day.state, "new")
            self.assertIn("Finish one timed route", st.card_now(self.clock.t))
            self.assertLessEqual(self.net.next_at - self.clock.t, S.UNKNOWN_POLL_S)
            self.assertEqual(voice, [])
            self.career(known(20, {}))
            self.tick(st)
            self.assertEqual(st.card_now(self.clock.t)[2], "Drive one taxi")
            self.assertEqual(voice, ["firstday-taxi"])
            for kind, nxt in (("taxi", "delivery"), ("delivery", "fuel")):
                with mock.patch.object(R, "job_open", lambda *a, **k: True):
                    job = st.suggest(kind)
                self.assertEqual(job["kind"], kind)
                core.last_job = (job, {"status": "failed"}, self.clock.t + 1)
                self.tick(st)
                self.assertEqual(st.day.step(), kind)
                self.assertIn("did not work out", st.card_now(self.clock.t)[3][0])
                core.last_job = (job, {"status": "done"}, self.clock.t + 1)
                self.tick(st)
                self.assertEqual(st.day.step(), nxt)
            self.assertIsNotNone(core.gps)                               # the way to the pumps is set
            f = T.Feeder(core, self.clock, core.gps["x"], core.gps["z"])
            f.stop(3)
            f.fill(8)
            self.assertEqual(len(core.refuels), 1)
            self.tick(st)
        self.assertEqual(st.day.state, "done")
        self.assertEqual(voice[-1], "firstday-done")
        self.assertIn("All done!", st.card_now(self.clock.t))
        self.assertIn("300", st.card_now(self.clock.t)[3][0])
        self.tick(st, 20)
        self.assertNotEqual((st.card_now(self.clock.t) or ("",) * 3)[1], "YOUR FIRST DAY")
        self.assertEqual(self.app(status="ok", me=known(90, {}), clock=self.clock).day.state, "done")     # and never again

    def test_a_real_delivery_counts(self):
        st = self.app("ok", known(20, {"taxi": True}))
        core = self.rp.core
        job = next(j for j in core.board if j["kind"] == "delivery" and len(j["drops"]) == 1)
        self.tick(st)
        self.assertEqual(st.day.step(), "delivery")
        p, d = job["pickup"], job["drops"][0]
        way = lambda a, b: [tuple(q) for q in core.world.route((a["x"], a["z"]), (b["x"], b["z"])).points[1:]] + [(b["x"], b["z"])]   # noqa: E731
        f = T.Feeder(core, self.clock, d["x"], d["z"])
        with mock.patch.object(st, "suggest", lambda k: job):
            st.take("delivery")
        self.assertIsNotNone(core.run)
        self.assertEqual(self.menu.state, "closed")
        self.tick(st)
        self.assertIn(p["label"], st.card_now(self.clock.t)[3][0])
        f.path(way(d, p))
        f.stop()
        self.tick(st)
        self.assertIn(d["label"], st.card_now(self.clock.t)[3][0])
        f.path(way(p, d))
        f.stop()
        self.assertEqual(core.last_job[1]["status"], "done")
        self.tick(st)
        self.assertIn("delivery", st.day.steps)

    def test_never_for_a_career_that_exists(self):
        st = self.app("ok", known(4000))
        self.tick(st, 3)
        self.assertEqual((st.day.state, st.day.step(), st.card_now(self.clock.t, 50)), ("old", None, None))
        self.assertNotIn("Skip my first day", self.buttons("firstday"))

    def test_skip_resume_restart(self):
        st = self.app("ok", known(20, {}))
        self.tick(st)
        self.buttons("firstday")["Skip my first day"][0]()
        self.tick(st)
        self.assertIsNone(st.day.step())
        st = self.app("ok", known(20, {}), clock=self.clock)             # restarted: still skipped
        self.tick(st)
        self.assertEqual(st.day.state, "skipped")
        self.buttons("help")["Start again"][0]()
        self.assertEqual((st.day.step(), self.menu.nav.screen), ("taxi", "firstday"))

    def test_f7_opens_on_it_once_per_step(self):
        st = self.app("ok", known(20, {}))
        self.tick(st)
        self.menu.state = "menu"
        self.tick(st)
        self.assertEqual(self.menu.nav.screen, "firstday")
        self.menu.nav.go("home")
        self.tick(st)
        self.menu.state = "closed"
        self.tick(st)
        self.menu.state = "menu"
        self.tick(st)
        self.assertEqual(self.menu.nav.screen, "home")

    def test_signed_out_and_practice_do_not_start_it(self):
        st = self.app("signed_out")
        self.net.ofp = ""
        st.who = ""
        self.tick(st, 6)
        self.assertEqual(st.day.state, "")
        self.assertEqual(st.card_now(self.clock.t)[2], S.PROBLEMS["signed_out"][0])
        st = self.app("ok", known(20, {}))
        with mock.patch.object(type(self.rp.core), "can_claim", lambda s: False):
            self.tick(st)
            self.assertIsNone(st.day.step())

    def test_the_file_holds_no_name_or_id(self):
        st = self.app("ok", known(20, {}))
        self.tick(st)
        with open(os.path.join(self.tmp.name, S.STATE_FILE), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("aa11", text)
        self.assertNotIn("Max", text)


class HelpTest(App):
    def test_a_problem_shows_a_while_and_not_all_the_time(self):
        st = self.app("ok", known(4000))
        self.tick(st)
        self.net.status = "offline"
        self.tick(st)
        self.assertIsNone(st.card_now(self.clock.t, 50))                 # a hiccup says nothing
        self.tick(st, 5)
        self.assertEqual(st.card_now(self.clock.t)[1:3], ("CHECK THIS", "Our website does not answer."))
        self.tick(st, 12)
        self.assertIsNone(st.card_now(self.clock.t, 50))
        self.assertEqual(sum("does not answer" in s for s in self.said), 1)
        self.tick(st, 1, S.AGAIN_S)
        self.assertIsNotNone(st.card_now(self.clock.t))
        self.net.status = "ok"
        self.tick(st)
        self.assertIsNone(st.card_now(self.clock.t, 50))

    def test_the_button_makes_a_clean_zip(self):
        st = self.app("ok", known(4000))
        st.c.update(relay_secret="relay-pass-1", drag_token="ab" * 32, driver_name="Max Eifel")
        with open(os.path.join(self.tmp.name, evo_report.LOG_NAME), "w", encoding="utf-8") as f:
            f.write("Driver: Max Eifel\nrelay-pass-1 " + "ab" * 32 + " 76561190000000042\nplain line\n")
        self.tick(st)
        self.buttons("help")["Something is wrong"][0]()
        self.assertEqual(self.revealed, [st.last_report])
        with zipfile.ZipFile(st.last_report) as z:
            data = {n: z.read(n).decode("utf-8") for n in z.namelist()}
        text = "\n".join(data.values())
        for bad in ("Max Eifel", "relay-pass-1", "ab" * 32, "76561190000000042", "aa11"):
            self.assertNotIn(bad, text)
        self.assertIn("plain line", data[evo_report.LOG_NAME])
        self.assertIn("ChilledDVS EVO app 6.3.0", data["report.txt"])
        self.assertIn("- website: ok", data["report.txt"])

    def test_driving_elsewhere_is_said_once(self):
        st = self.app("ok", known(4000))
        with mock.patch.object(st, "facts", lambda now, ns: {"status": "ok", "live": True, "place": "away"}):
            self.tick(st, 6)
            self.assertEqual(st.card_now(self.clock.t)[2], "You are not on our Eifel server.")
            for _ in range(3):
                self.tick(st, 12, S.AGAIN_S / 4)
        self.assertEqual(sum("Eifel server" in s for s in self.said), 1)

    def test_a_broken_file_and_an_odd_disk(self):
        st = self.app("ok", known(4000))
        for junk in ({"drivers": [1]}, {"drivers": {"aa11": 5}, "version": 3}, {"drivers": "x"}):
            with open(st.path, "w", encoding="utf-8") as f:
                json.dump(junk, f)
            st = self.app("ok", known(20, {}), clock=self.clock)
            self.tick(st)
            self.assertEqual(st.day.state, "new")
        host = types.SimpleNamespace(APP_HOME=self.tmp.name, APP_VERSION="6.3.0", _say=self.said.append)
        with mock.patch.object(evo_report, "make_report", side_effect=OSError("no")):
            self.assertEqual(S.report_only(host, {}), "")

    def test_the_names_of_others_are_known(self):
        st = self.app("ok", known(4000))
        self.rp.core.others = [{"name": "Lotte_88"}]
        self.tick(st)
        self.assertLessEqual({"Lotte_88", "Max Eifel"}, st.names)

    def test_no_disk(self):
        st = self.app("ok", known(4000))
        with mock.patch.object(evo_report, "make_report", side_effect=OSError("no")):
            self.assertEqual(st.make_report(), "")
        self.assertIn("could not be saved", self.menu.toast[1])

    def test_news_once_after_an_update_never_on_a_first_install(self):
        st = self.app("ok", known(4000))
        self.assertEqual(st.news, [])                                    # first start ever
        with open(st.path, "w", encoding="utf-8") as f:
            json.dump({"version": "6.2.1"}, f)
        st = self.app("ok", known(4000), clock=self.clock)
        self.tick(st)
        self.assertIsNone(st.card_now(self.clock.t, 80))                 # not while driving
        self.assertEqual(st.card_now(self.clock.t)[1], "NEW IN 6.3.0")
        self.clock.t += S.NEWS_S
        self.assertIsNone(st.card_now(self.clock.t))
        self.assertEqual(self.app("ok", known(4000), clock=self.clock).news, [])
        os.remove(st.path)
        with open(os.path.join(self.tmp.name, "menu_settings.json"), "w") as f:
            f.write("{}")
        self.assertTrue(self.app("ok", known(4000)).news)                # used before this file existed

    def test_an_error_never_leaves_tick(self):
        st = self.app()
        with mock.patch.object(st, "_look", side_effect=RuntimeError("x")):
            st.tick(self.clock.t + 5, 0)
        self.assertIn("[start] error", self.said[-1])

    def test_make_wires_the_menu(self):
        self.app()
        host = types.SimpleNamespace(APP_HOME=self.tmp.name, APP_VERSION="6.3.0", _say=self.said.append)
        st = S.make(self.menu.c, host, self.menu, self.rp)
        self.assertIs(self.menu.start, st)
        self.assertEqual(self.rp.hud_rect, st.rect)
        self.assertIsNone(self.menu.rp_rect())
        self.assertIsNone(S.make({}, host))
        self.assertIsInstance(S.exclusive_fullscreen(), (bool, type(None)))

    def test_report_without_the_game(self):
        host = types.SimpleNamespace(APP_HOME=self.tmp.name, APP_VERSION="6.3.0", _say=self.said.append)
        self.assertTrue(os.path.isfile(S.report_only(host, {"driver_name": "Max Eifel", "relay_secret": "relay-pass-1"})))


class PagesTest(App):
    def check(self, st, target):
        self.buttons(target)
        ui = self.menu.ui
        cv, k = ui.cv, ui.S
        for i in cv.find_all():
            text = cv.itemcget(i, "text") if cv.type(i) == "text" else ""
            self.assertNotIn("could not be drawn", text)
            b = cv.bbox(i)
            if b and b[0] >= (ed.MENU_RAIL + 20) * k and b[1] >= (ui.CY - 1) * k:
                self.assertFalse(text.endswith("…") and target != "sec-plus", (target, text))      # nothing cut off
                self.assertLessEqual(b[2], (ui.CX + ui.CW + 2) * k, (target, text))
                self.assertLessEqual(b[3], (ui.CY + 622) * k, (target, text))
        return " ".join(cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text")

    def test_pages_in_both_languages(self):
        I.load(ES.TABLE)
        self.addCleanup(setattr, I, "LANG", "en")
        for lang, words in (("en", ("DRIVE ONE TAXI", "WHAT IS NEW")), ("es", ("HAZ UN TAXI", "NOVEDADES"))):
            I.LANG = lang
            for status, me in (("unknown", None), ("ok", known(20, {})), ("ok", known(20, {"taxi": True, "delivery": True})),
                               ("ok", known(9000)), ("signed_out", None)):
                st = self.app(status, me)
                T.Feeder(self.rp.core, self.clock, 0.0, 0.0)
                self.tick(st, 5)
                st.problems = S.health({"status": status, "fullscreen": True, "live": True, "place": "away", "map": "failed"})
                self.assertIn(words[0], self.check(st, "firstday"))
                self.assertIn(words[1], self.check(st, "help"))
                self.check(st, "sec-plus")

    def test_the_card_stays_in_its_corner_column(self):
        card = S.Card(self.root, types.SimpleNamespace(_click_through=lambda w: None), screen=self.SCREEN)
        self.addCleanup(card.win.destroy)
        sw, sh = self.SCREEN
        I.load(ES.TABLE)
        self.addCleanup(setattr, I, "LANG", "en")
        with mock.patch.object(card.win, "deiconify"), mock.patch.object(card.win, "lift"):
            for lang in ("en", "es"):
                I.LANG = lang
                for rp in (None, (8, 8, 300, 200), (sw - 308, sh - 208, 300, 200), (8, sh - 208, 300, 200)):
                    for what, todo in S.PROBLEMS.values():
                        card.show(("warn", "CHECK THIS", what, [todo]), rp)
                        x, y, w, h = card.rect()
                        self.assertTrue(x >= 0 and y >= 0 and x + w <= sw and y + h <= sh, card.rect())
                        self.assertTrue(x + w <= sw * 0.25 + 1 or x >= sw * 0.75 - 1, card.rect())
                        if rp:
                            self.assertFalse(x < rp[0] + rp[2] and rp[0] < x + w and y < rp[1] + rp[3] and rp[1] < y + h)
                        texts = [card.cv.itemcget(i, "text") for i in card.cv.find_all() if card.cv.type(i) == "text"]
                        self.assertFalse([t for t in texts if t.endswith("…")], texts)


class PagesTest1080(PagesTest):
    SCREEN = (1920, 1080)


if __name__ == "__main__":
    unittest.main()
