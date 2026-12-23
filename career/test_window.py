import os
import sys
import tempfile
import types
import unittest
from unittest import mock

os.environ["EVO_WINDOW_HIDDEN"] = "1"
import evo_drift as D
import evo_i18n
import evo_window as WN


class Net:
    signed, auth, refused, staged, fast = True, None, "", False, False
    me = {"label": "Nordschleife", "server": "nords"}

    def snapshot(self):
        return {"status": "ok", "me": self.me, "online": []}


class RowsTest(unittest.TestCase):
    def test_each_line_is_green_or_says_what_to_do(self):
        r = {n: (k, t) for n, k, t in WN.rows({})}
        self.assertEqual(r["Game"], ("wait", "Start AC EVO"))
        self.assertEqual(r["Account"][0], "bad")
        good = {"started": True, "live": True, "server": "Suzuka", "signed": True, "rp": True, "map": "ready"}
        self.assertEqual({k for _n, k, _t in WN.rows(good)}, {"ok"})
        for ch, line in (({"server": None, "ours": False}, "Server"), ({"bad_key": True}, "Account"), ({"map": "failed"}, "Map")):
            self.assertEqual({n for n, k, _t in WN.rows(dict(good, **ch)) if k == "bad"}, {line})

    def test_every_text_has_spanish(self):
        seen = set()
        for f in ({}, {"started": True}, {"started": True, "live": True, "ours": False, "rp": True},
                  {"started": True, "live": True, "signed": True, "rp": True, "map": "ready"}, {"bad_key": True, "started": True,
                                                                                                "rp": True, "map": "failed"}):
            seen |= {x for n, _k, t in WN.rows(f) for x in (n, t)}
        old = evo_i18n.LANG
        try:
            evo_i18n.set_lang("es")
            self.assertEqual([t for t in seen if evo_i18n.tr(t) == t], [])
        finally:
            evo_i18n.set_lang(old)


class WindowTest(unittest.TestCase):
    def setUp(self):
        try:
            import tkinter as tk
            self.hud = None
            self.d = tempfile.mkdtemp()
            p = os.path.join(self.d, "signin.json")
            D.save_signin("tok", "Max Eifel", p)
            with mock.patch.object(D, "SIGNIN_FILE", p):
                self.w = WN.Window({"driver_name": "", "drag_token": "tok"}, D)
            self.hud = tk.Tk()
            self.hud.withdraw()
        except Exception as e:
            self.skipTest(repr(e))
        self.addCleanup(self.hud.destroy)
        self.addCleanup(self.w.root.destroy)
        self.addCleanup(D._CLOSING.clear)

    def test_from_the_wait_to_the_game(self):
        import tkinter as tk
        w = self.w
        self.assertIs(tk._default_root, self.hud)                                 # the HUD's root, as before 7.2
        self.assertEqual(w.who["text"], "Max Eifel")
        self.assertEqual(w.b_sign.winfo_manager(), "")                            # signed in: no sign-in button
        w.settings()
        self.assertEqual(w.msg["text"], "Start the game first")
        w.note = ""
        drag = types.SimpleNamespace(net=Net(), last_t=None, banner_until=0, respond=None, cancel=None, challenge=None, hud=None)
        with mock.patch.object(D, "WINDOW", w):
            ui = D.DragUI(self.hud, {"driver_name": "Max Eifel", "drag_overlay": False}, drag)
        self.assertIs(ui.win, w.pages["drag"])
        core = types.SimpleNamespace(live=True, elsewhere=False, world_status="ready", net={})
        menu = types.SimpleNamespace(net=Net(), link=types.SimpleNamespace(state="idle", error=""), start=None, state="closed",
                                     data=lambda: {"driver": "Max Eifel", "rank": "Club Racer", "money": 12450, "known": True})
        w.attach(menu, types.SimpleNamespace(core=core), drag)
        self.assertIn("12,450", w.rank["text"])
        self.assertIn("Everything works", w.msg["text"])
        ui.update({"detail": "", "title": ""}, drag.net.snapshot())
        w.tick(1e9)

    def test_a_sign_in_before_the_game_goes_to_the_menu(self):
        w = self.w
        w.c["drag_token"] = ""
        w.link = types.SimpleNamespace(state="waiting", check="ABCD-1234", error="")
        w.look()
        self.assertIn("ABCD-1234", w.msg["text"])
        self.assertEqual(w.b_sign.winfo_manager(), "pack")
        menu = types.SimpleNamespace(net=Net(), link=None, start=None, state="closed", data=lambda: {})
        w.attach(menu, None, None)
        self.assertIs(menu.link, w.link)

    def test_the_news_starts_with_this_version_and_has_spanish(self):
        self.assertEqual(WN.CHANGES[0][0], D.APP_VERSION)
        self.w.show("news")
        text = self.w.news.get("1.0", "end")
        for v, _d, lines in WN.CHANGES:
            self.assertIn(v, text)
            for en, es in lines:
                self.assertIn(en, text)
                self.assertTrue(es and es != en)

    def test_the_update_bar_waits_for_the_job(self):
        w = self.w
        w.look_update()
        self.assertEqual(w.b_up.winfo_manager(), "")
        w.up.info, w.up.state = {"version": "9.0", "news": [("Hi", "Hola")]}, "found"
        w.look_update()
        self.assertEqual((w.b_up["text"], w.b_up.winfo_manager()), ("Update to 9.0", "pack"))
        self.assertIn("Hi", w.up_news["text"])
        w.up.state, w.rp = "ready", types.SimpleNamespace(core=types.SimpleNamespace(job={"id": 1}))
        with mock.patch.object(w.up, "apply", return_value=True) as ap, mock.patch.object(D, "restart_app") as again:
            w._update_tick(0)
            self.assertIn("Finish your job", w.b_up["text"])
            ap.assert_not_called()
            w.rp.core.job = None
            w._update_tick(0)
            ap.assert_called_once()
            again.assert_called_once()

    def test_closing_ends_the_wait_and_the_loop(self):
        self.w.close()
        self.assertTrue(D._CLOSING.is_set())
        self.w.sleep(60)                                                          # comes back at once
        with self.assertRaises(SystemExit):
            D._closing_while_waiting()
        D._CLOSED.clear()


if __name__ == "__main__":
    unittest.main()
