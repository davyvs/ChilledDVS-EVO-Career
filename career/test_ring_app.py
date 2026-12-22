"""2026-12-22 Tests of evo_ring_app.py inside the real RPMode and F7 menu: laps, sending, the display, the page, the
Spanish. No game, no network, no window shown. Run: python run_test.py test_ring_app"""
import os
import tempfile
import time
import unittest
import unittest.mock

import evo_i18n as I
import evo_ring as R
import evo_ring_app as RA
import evo_rp_app as A
import test_evo_rp_app as T
from test_ring import drive


def setUpModule():
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()


def block(ticket="season", lic=0, open_="", done=(), best=()):
    """me.ring as the engine writes it (the shape is made by the engine itself in test_ring)."""
    st = R.settings({"ring": {"enabled": True, "from": "2027-01-01"}})
    return {"season": {"id": "2027-1", "last": "2027-03-31"}, "ticket": ticket, "day": "2027-01-05",
            "prices": R.prices(st, lic, "2027-01-05"), "lic": lic, "open": open_, "done": list(done),
            "school": R._school_doc(st), "laps": 3, "best": list(best), "last": []}


BEST = [{"layout": k, "group": g, "ms": 540300 + i, "at": "2027-01-05 12:00:00", "car": "A Rather Long Car Name RS Evo", "sectors": []}
        for i, (k, g) in enumerate([(k, g) for k in R.ORDER for g in RA.GROUPS])]


class Core:
    away, share, rules_on, version = False, True, True, 0

    def __init__(self):
        self.toasts, self.sent, self.claim = [], [], True

    def toast(self, kind, text, *a, **k):
        self.toasts.append((kind, text))

    def can_claim(self):
        return self.claim

    def clock(self):
        return time.mktime((2027, 1, 5, 12, 0, 0, 0, 0, -1))

    def send(self, action, params, label, meta):
        self.sent.append((action, params, label, meta))
        return "0123456789abcdef"


class Rp:
    page = menu = hud = root = None

    def __init__(self):
        self.core, self.c = Core(), {}


class RingTest(unittest.TestCase):
    def mode(self, home=None, **kw):
        rm = RA.RingMode(Rp(), home, clock=lambda: 0.0)
        rm.update({"known": True, "private": {"ring": block(**kw)}})
        return rm

    def go(self, rm, rows, car="Test Car", tyres=None):
        views = []
        for t, x, z, v in rows:
            rm.sample({"x": x, "z": z, "kmh": v, "car": car}, True, t, tyres)
            rm.tick(t)
            views.append(rm.view())
        return views

    def test_nothing_without_the_careers_block(self):
        for me in (None, {}, {"known": True, "private": {}}, {"known": True, "private": {"ring": 5}},
                   {"known": True, "private": {"ring": {"prices": 1}}}):
            rm = RA.RingMode(Rp())
            rm.update(me)
            self.assertFalse(rm.on)
            self.assertEqual(set(self.go(rm, drive("gp", 50)[:200])), {None})
            self.assertEqual(rm.rp.core.toasts, [])

    def test_a_clean_lap_is_sent_after_the_wait(self):
        rm = self.mode()
        rows = drive("gp", 50, s1=R.track("gp").lap + 200)      # 4 s after the finish
        self.go(rm, rows, tyres=0)
        core = rm.rp.core
        self.assertEqual(core.sent, [])
        self.assertIn("GP track 1:42.3: clean lap", [t for _k, t in core.toasts])
        rm.tick(rows[-1][0] + 5)
        (action, p, _label, meta), = core.sent
        self.assertEqual((action, meta), ("rp_lap", {"kind": "ring"}))
        self.assertEqual(R.validate("rp_lap", p), p)
        self.assertAlmostEqual(p["ms"], R.track("gp").lap * 20, delta=5)

    def test_closing_the_app_does_not_lose_the_lap(self):
        rm = self.mode()
        self.go(rm, drive("gp", 50))
        rm.close()
        rm.close()
        self.assertEqual(len(rm.rp.core.sent), 1)

    def test_why_a_lap_is_not_sent(self):
        for change, text in ((lambda m: m.me.update(ticket=""), "buy a ring ticket"),
                             (lambda m: m.me.update(ticket="day", day="2027-01-04"), "buy a ring ticket"),
                             (lambda m: setattr(m.rp.core, "claim", False), "sign in with Steam"),
                             (lambda m: setattr(m.rp.core, "share", False), "Share my drive")):
            rm = self.mode()
            change(rm)
            self.go(rm, drive("gp", 50))
            rm.tick(1e6)
            self.assertEqual(rm.rp.core.sent, [])
            self.assertTrue(any(text in t for _k, t in rm.rp.core.toasts), text)
        rm = self.mode()
        self.go(rm, drive("gp", 50, off=26, off_from=1000, off_to=1100))
        rm.tick(1e6)
        self.assertEqual(rm.rp.core.sent, [])
        self.assertEqual(rm.best, {})

    def test_a_ticket_bought_a_moment_ago_counts(self):
        rm = self.mode(ticket="")
        now = rm.rp.core.clock()
        for row, want in ((dict(state="done", at=now - 60), "day"), (dict(state="sent", at=now - 5), "day"),
                          (dict(state="failed", at=now - 5), ""), (dict(state="done", at=now - 4000), "")):
            rm.rp.core.sent_fn = lambda r=row: [dict(r, action="ring_ticket", cid="x")]
            self.assertEqual(rm.ticket(), want, row)

    def test_the_live_difference(self):
        with tempfile.TemporaryDirectory() as home:
            rm = self.mode(home)
            self.go(rm, drive("gp", 50))
            rm = self.mode(home)                 # a new start reads the file
            self.assertEqual(len(rm.best), 1)
            views = self.go(rm, drive("gp", 52, s1=2600))
            want = (2600 / 50 - 2600 / 52) * -1000
            self.assertAlmostEqual(rm.lap["delta"], want, delta=40)
            self.assertEqual(views[-1][2:4], (RA.fmt_delta(want), "ok"))
            self.assertEqual(views[-1][0], "GP track")
            self.assertIn("Sector 2", views[-1][4])
            self.go(rm, drive("gp", 50, s1=1500, t0=1000), car="Another Car")
            self.assertIsNone(rm.lap["delta"], "another car has its own best")

    def test_a_broken_state_file(self):
        with tempfile.TemporaryDirectory() as home:
            for text in ("", "[]", '{"best": 5}', '{"best": {"gp|x": {"ms": 5}, "zz|x": {}, "gp|y": {"ms": 1, "sectors": [1], "grid": []}}}'):
                with open(os.path.join(home, RA.STATE_FILE), "w") as f:
                    f.write(text)
                self.assertEqual(RA.RingMode(Rp(), home).best, {})

    def test_the_display_keeps_off_the_map(self):
        root = T.tk_root()
        h = RA.RingHud(root, None, (1280, 720))
        self.addCleanup(h.win.destroy)
        x, y = h.place(None)
        self.assertLess(x, 40)
        x2, _y = h.place((0, y - 50, 300, 300))
        self.assertGreater(x2, 900)
        for v in (("Nordschleife", "12:34.5", "+123.4", "bad", "Sector 4 \u00b7 to Pflanzgarten", "muted"),
                  ("GP track", "2:12.3", "-0.4", "ok", "This lap does not count", "bad")):
            h.draw(v)
            for i in h.cv.find_all():
                b = h.cv.bbox(i)
                self.assertTrue(b[0] >= -2 and b[2] <= h.w + 2 and b[3] <= h.h + 2, (v, b, h.w, h.h))


class PageTest(unittest.TestCase):
    """F7 > Driver > Ring in the real menu and the real RPMode."""

    def mode(self, **kw):
        clock = T.Clock()
        menu, net = T.demo_menu(T.tk_root(), clock)
        rp = T.rp_mode(menu, net, clock)
        self.addCleanup(rp.close)
        rp._me = lambda: None                # the demo menu's own answer has no ring block
        rp.ring.update({"known": True, "private": {"ring": block(**kw)}})
        return menu, rp

    def draw(self, menu):
        menu.nav.modal = None
        menu.go("rp_ring")
        menu.ui.render()
        cv, S, out, boxes = menu.ui.cv, menu.ui.S, [], []
        for i in cv.find_all():
            if cv.type(i) == "text":
                b = cv.bbox(i)
                out.append(cv.itemcget(i, "text"))
                if b and b[0] / S > 230:
                    self.assertLessEqual(b[2] / S, 1262, out[-1])
                    self.assertLessEqual(b[3] / S, 702, out[-1])
                    for o, t in boxes:                   # no text on another one (3 px of line spacing allowed)
                        self.assertFalse(b[0] < o[2] - 3 and o[0] < b[2] - 3 and b[1] < o[3] - 3 and o[1] < b[3] - 3, (out[-1], t))
                    boxes.append((b, out[-1]))
        self.assertFalse([t for t in out if "could not be drawn" in t], out)
        return out

    def test_page_states(self):
        menu, rp = self.mode()
        states = (dict(ticket=""), dict(ticket="day"), dict(), dict(open_="c", done=["c1"]), dict(lic=1), dict(lic=2, open_="a"),
                  dict(lic=3, best=BEST))
        for kw in states:
            rp.ring.update({"known": True, "private": {"ring": block(**kw)}})
            words = " ".join(self.draw(menu))
            self.assertIn("RACING SCHOOL", words)
            self.assertNotIn("\u2026", words.split("YOUR BEST TIMES")[0], kw)      # nothing cut short
        self.assertIn("9:00.3", words)

    def test_the_page_comes_and_goes(self):
        menu, rp = self.mode()
        ids = lambda: [p[0] for s in rp.page.SECTIONS if s[0] == "driver" for p in s[4]]       # noqa: E731
        self.assertIn("rp_ring", ids())
        rp.ring.update({"known": True, "private": {}})
        self.assertNotIn("rp_ring", ids())
        self.assertIn("NOT OPEN YET", " ".join(self.draw(menu)))

    def test_buttons_ask_first(self):
        menu, rp = self.mode(ticket="")
        d = dict(menu.data(), money=100000)
        RA.ask_ticket(rp.page, d, "day")
        self.assertEqual((menu.nav.modal["action"], menu.nav.modal["params"]), ("ring_ticket", {"kind": "day"}))
        menu.ui.render()
        RA.ask_school(rp.page, d, "c")
        self.assertEqual((menu.nav.modal["action"], menu.nav.modal["params"]), ("ring_school", {"level": "c"}))
        menu.ui.render()

    def test_the_hooks_feed_the_lap_clock(self):
        menu, rp = self.mode()
        rows, i = drive("gp", 50, s1=100), [0]

        class Tele:
            def read(self, now):
                _t, x, z, v = rows[min(i[0], len(rows) - 1)]
                return T.sample(now, x, z, v), True
        rp.tele = Tele()
        t0 = time.perf_counter()
        with unittest.mock.patch.object(A.time, "perf_counter", lambda: t0 + i[0] * .1):
            for i[0] in range(len(rows)):
                rp.tick(T.T0 + 10 + i[0] * .11)
        self.assertTrue(rp.ring.timers["gp"].on)
        self.assertEqual(rp.ring.view()[0], "GP track")

    def test_every_text_is_in_spanish(self):
        keep = {k: getattr(I, k) for k in ("LANG",)}
        import evo_i18n_es as ES
        old = ES.TABLE
        exact = dict(old["exact"], **{k: v for k, v in RA.ES.items() if "{" not in k})
        tpl = dict(old["templates"], **{k: v for k, v in RA.ES.items() if "{" in k})
        self.addCleanup(lambda: (setattr(I, "LANG", keep["LANG"]), I.load(old)))
        for k, v in RA.ES.items():
            self.assertEqual(sorted(I._PH.findall(k)), sorted(I._PH.findall(v)), k)
        menu, rp = self.mode()
        for kw in (dict(ticket=""), dict(ticket="day"), dict(open_="c", done=["c1"]), dict(lic=1), dict(lic=3, best=BEST)):
            I.LANG = "es"
            I.load({"exact": exact, "templates": tpl})
            rp.ring.update({"known": True, "private": {"ring": block(**kw)}})
            es = " ".join(self.draw(menu)).lower()
            for word in ("racing school", "lap ", "ticket", "licence", "start line", "season", "best times", "buy", "today"):
                self.assertNotIn(word, es, kw)
        for text in ("GP track 1:42.3: clean lap", "Nordschleife: lap stopped, the car was moved", "GP track 1:42.3 counted, 1 lesson done",
                     "Nordschleife 8:12.0: buy a ring ticket to make it count"):
            self.assertNotEqual(I.tr(text), text)


if __name__ == "__main__":
    unittest.main()
