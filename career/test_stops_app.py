"""2026-12-21 police stops in the app (evo_stops_app): the position post, the banner, the key, F7 > Police in every state
in English and Spanish inside its box, and that nothing shows while the career has them off. Windows stay withdrawn.
    python run_test.py test_stops_app"""
import collections
import re
import unittest
from unittest import mock

import evo_drift as ed
import evo_i18n as I
import evo_i18n_es as IES
import evo_rp_app as A
import evo_stops as S
import evo_stops_app as SA
import test_evo_rp_app as T
from test_rp62_app import RPPagesTest as _Pages

RULES = S.rules_of({"enabled": True})
ID = "1abc"


def setUpModule():
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()


class FakeBanner:
    def __init__(self):
        self.m, self.shown = None, False

    def draw(self, m):
        self.m, self.shown = m, True

    def hide(self):
        self.shown = False


class Net(A.DemoRPNet):
    """The demo net, plus what was sent to the police route."""

    def __init__(self, clock):
        super().__init__(clock)
        self.ops, self.bodies = [], []

    def stops(self, body):
        self.ops.append(body)
        return True

    def post_pos(self, body, cells, moving):
        self.bodies.append((body, moving))
        super().post_pos(body, cells, moving)
        kind, status, ans, cells = self._out.pop()
        self._out.append((kind, status, dict(ans, stops=self.view) if self.view else ans, cells))

    view = None


def drv(phase="pull", **kw):
    return dict({"id": ID, "role": "driver", "phase": phase, "cp": False, "name": "Officer Ronny", "there": False, "stars": 0,
                 "left_s": 30, "kmh": None, "limit": None, "papers": None, "reply": ""}, **kw)


def off(phase="stopped", **kw):
    return dict(drv(phase), role="officer", name="Lotte_88", level=2, d=20, x=10.0, z=0.0, v=0, wanted=0, can=True, kmh=87,
                limit=50, **kw)


class _Base(_Pages):
    def setUp(self):
        super().setUp()
        self.net = self.rp.net = Net(self.clock)
        self.st = self.rp.stops = SA.StopsApp(self.rp, banner=FakeBanner())
        self.rp.core.stop_rules = dict(RULES)
        self.rp.core.update_me = lambda me: None               # the demo career knows no police stops
        self.mode.state = "closed"

    def go(self, view=None, secs=2.4, **kw):
        self.net.view = view
        self.net.next_at = 0.0
        for _ in range(int(secs / 0.1)):
            self.clock.t += 0.1
            self.rp.tick(self.clock.t)
        return self.st.banner


for _n in [n for n in dir(_Pages) if n.startswith("test_")]:
    setattr(_Base, _n, None)                                    # only the page helper is wanted, not the 6.2 tests


class PostTests(_Base):
    def test_the_position_post(self):
        self.go()
        body, _ = self.net.bodies[-1]
        self.assertEqual((body["stops"], "stop_seen" in body), (1, False))
        self.go({"stop": drv("signal")}, 4.4)
        self.assertEqual(self.net.bodies[-1][0]["stop_seen"], ID)
        self.assertTrue(self.net.bodies[-1][1])                 # every 2 s while a stop is going on
        for change in (lambda: self.rp.c.update(rp_stops=False), lambda: setattr(self.rp.core, "stop_rules", {}),
                       lambda: setattr(self.st, "banner", None)):
            self.rp.c["rp_stops"], self.rp.core.stop_rules = True, dict(RULES)
            change()
            self.assertNotIn("stops", self.st.body({"x": 1}))
        self.assertEqual(self.st.body({"mode": "event"}), {"mode": "event"})
        self.assertIsNone(self.st.body(None))

    def test_never_seen_while_nothing_can_show(self):
        self.go({"stop": drv("stopped")})
        self.mode.state = "menu"
        self.go({"stop": drv("stopped")})
        self.assertEqual((self.st.banner.shown, self.st.seen), (False, ""))       # the F7 page shows it
        self.go({"stop": drv("pull")})
        self.assertEqual((self.st.banner.shown, self.st.seen), (True, ID))

    def test_junk_answers(self):
        for v in ([], {"stop": 5}, {"stop": {"phase": "pull", "role": "driver", "left_s": "x"}}, {"cps": 4}, {"cps": [1]},
                  {"rate": 1, "near": "x"}, {"stop": {"role": "officer", "phase": "chase", "x": None}}):
            self.st.on_pos(200, {"ok": True, "stops": v})
            self.st.model()
            self.st.tick(self.clock.t + 1)
        self.assertEqual(self.rp.err, {})


class BannerTests(_Base):
    def test_what_it_says(self):
        def text(view):
            b = self.go(view)
            return (b.m["title"], b.m["tone"]) if b.shown else None
        self.assertIsNone(text(None))
        self.assertEqual(text({"stop": drv("pull")}), ("PULL OVER", "police"))
        self.assertLessEqual(self.st.banner.m["left"], 30)
        self.assertGreater(self.st.banner.m["left"], 24)
        self.assertEqual(text({"stop": drv("chase")}), ("POLICE CHASE", "danger"))
        self.assertEqual(text({"stop": drv("over", code="fined", fine=150)}), ("FINE \u20ac150", "warn"))
        self.assertIsNone(text({"stop": drv("over", code="left")}))
        self.assertEqual(text({"stop": off("chase", )}), ("CHASE Lotte_88", "danger"))
        self.assertEqual(text({"cps": [{"x": 300.0, "z": 0.0, "d": 300, "mine": False, "limit": 50, "r": 100, "left_s": 60}]})[0],
                         "CHECKPOINT")
        self.assertRegex(self.st.banner.m["sub"], r"^\d+ m: slow down to 50 km/h$")
        self.assertIsNone(text({"cps": [{"x": 300.0, "z": 0.0, "mine": True}]}))
        self.go({"stop": drv("pull")})
        self.clock.t += 60                                      # no answers any more: nothing stays on the screen
        self.assertIsNone(self.st.model())

    def test_where(self):
        s = {"x": 0.0, "z": 0.0, "h": 0.0}
        self.assertEqual([SA.where(s, x, z, 100) for x, z in ((9, 1), (-9, 1), (1, 9), (1, -9))],
                         ["100 m ahead", "100 m behind you", "100 m to the right", "100 m to the left"])

    def test_the_real_window(self):
        with mock.patch.object(self.root.__class__, "deiconify", lambda w: None), \
                mock.patch("tkinter.Toplevel.deiconify", lambda w: None):
            for screen in ((1280, 720), (1920, 1080), (3840, 2160)):
                b = SA.Banner(self.root, ed, screen)
                for lang in ("en", "es"):
                    with _lang(lang):
                        for m in (("PULL OVER", "A_Very_Long_Driver_Name wants you to stop. Park at the side.", "police", 40),
                                  ("WAITING FOR A_Very_Long_Driver_Name", "They have to stop now", "police", 180),
                                  ("CHECKPOINT", "500 m: slow down to 50 km/h", "warn", None)):
                            b.draw(dict(zip(("title", "sub", "tone", "left"), m)))
                            for i in b.cv.find_all():
                                x0, y0, x1, y1 = b.cv.bbox(i)
                                self.assertTrue(x0 >= -3 and y0 >= -3 and x1 <= b.w + 3 and y1 <= b.h + 3, (screen, m, lang))
                            texts = [i for i in b.cv.find_all() if b.cv.type(i) == "text"]
                            if m[3]:                            # the countdown never runs into the words
                                self.assertLess(max(b.cv.bbox(i)[2] for i in texts[:2]), b.cv.bbox(texts[2])[0], (screen, m, lang))
                b.hide()
                b.win.destroy()


class KeyAndWishTests(_Base):
    def test_ctrl_f8_only_on_duty(self):
        keys = set()
        with mock.patch.object(ed, "_key_is_down", lambda vk: vk in keys):
            keys.update((0x11, ed.VK_CODES["F8"]))
            self.go(secs=0.5)
            self.assertEqual(self.net.ops, [])
            self.rp.core.duty.on = True
            self.go(secs=0.5)
            self.assertEqual(self.net.ops, [{"op": "stop"}])    # once per press
            self.st.sent.clear()
            keys.clear()
            self.go({"stop": off("pull")})
            keys.update((0x11, ed.VK_CODES["F8"]))
            self.go({"stop": off("pull")})
            self.assertEqual(len(self.net.ops), 1)              # not during a stop

    def test_answers(self):
        toasts = []
        self.st._toast = lambda k, t: toasts.append((k, t))
        for status, j in ((200, {"ok": True, "item": {"status": "done", "result": "Police stop: B got a warning."}}),
                          (200, {"ok": True, "item": {"status": "queued", "result": ""}}),
                          (200, {"ok": True, "item": {"status": "failed", "result": "not today"}}),
                          (400, {"ok": False, "error": "get closer: within 40 m"}), (None, None), (503, None)):
            self.st.send("warn")
            self.st.on_answer(status, j)
        self.assertEqual(toasts, [("ok", "Police stop: B got a warning."), ("ok", "Warning given"), ("err", "not today"),
                                  ("err", "get closer: within 40 m"), ("err", "chilleddvs.com unreachable"), ("err", "503")])
        self.st.send("warn")
        self.st.send("warn")                                    # one at a time
        self.assertEqual((len(self.net.ops), toasts[-1]), (7, ("wait", "One moment")))
        self.st.on_answer(200, {"ok": True})
        self.st.on_answer(200, {"ok": True})                    # an answer nobody waits for

    def test_the_real_net_sends_it(self):
        net = A.RPNet("https://chilleddvs.com/a", "https://chilleddvs.com/b", "tok", ed)
        got = []
        net._post = lambda url, body: got.append((url, body)) or (200, {"ok": True}, None)
        self.assertTrue(net.stops({"op": "warn"}))
        job = net.jobs.get()
        net.do_bust(job[1], job[0])
        self.assertEqual((got, net.results()), ([("https://chilleddvs.com/b", {"op": "warn"})], [("stops", 200, {"ok": True}, None)]))

    def test_f7_opens_the_stop_once(self):
        self.mode.go("home")
        self.go({"stop": drv("stopped")})
        self.mode.state = "menu"
        self.go({"stop": drv("stopped")})
        self.assertEqual(self.mode.nav.screen, "rp_police")
        self.mode.go("home")
        self.go({"stop": drv("stopped")})
        self.assertEqual(self.mode.nav.screen, "home")


class _lang:
    def __init__(self, lang):
        self.lang = lang

    def __enter__(self):
        if self.lang == "es":
            both = {"exact": dict(IES.TABLE["exact"]), "templates": dict(IES.TABLE["templates"])}
            for en, es in SA.ES.items():
                both["templates" if "{" in en else "exact"].setdefault(en, es)
            I.load(both)
            I.LANG = "es"

    def __exit__(self, *a):
        I.LANG = "en"
        I.load({})


class PageTests(_Base):
    NEAR = [{"name": f"A_Very_Long_Driver_Name_{i}", "d": 40 * i, "v": 80, "car": "Porsche 911 GT3 RS (992)", "stars": i % 4,
             "why": "you just stopped this driver: leave them alone for a while" if i % 2 else ""} for i in range(7)]
    CP = {"x": 0.0, "z": 0.0, "d": 0, "mine": True, "limit": 50, "r": 100, "left_s": 600}
    LOG = {"police": {"stops": {"today": 3, "paid_today": 2, "paid_max": 8, "rating": 4.3, "ratings": 9, "recent": [
        {"at": "2027-01-10 20:50:00", "role": r, "driver": "Lotte_88", "act": a, "fine": 150, "pay": 60}
        for r, a in (("officer", "warn"), ("driver", "fine"), ("driver", "fled"), ("officer", "letgo"), ("x", "junk"))]}}}

    def states(self):
        rate = {"id": ID, "name": "Officer Ronny", "left_s": 300}
        core = self.rp.core

        def duty(on):
            core.duty.on = on
        yield "driver, log, rating", {"rate": rate}, lambda: (duty(False), setattr(core, "mine", self.LOG))
        yield "driver, wanted", {"rate": rate}, lambda: (duty(False), setattr(core, "mine", dict(self.LOG, wanted_stars=2)))
        for ph in ("pull", "stopped", "chase"):
            yield "driver " + ph, {"stop": drv(ph, reply="okay")}, lambda: duty(False)
        yield "officer, nobody", {"near": []}, lambda: (duty(True), setattr(core, "mine", self.LOG))
        yield "officer, many", {"near": self.NEAR, "cps": [self.CP], "rate": rate}, lambda: (
            duty(True), setattr(core, "police2", {"plates": True}))
        for ph in ("signal", "pull", "stopped", "chase"):
            yield "officer " + ph, {"stop": dict(off(ph), wanted=1, reply="hurry", papers={"licence": "suspended", "wanted": 1})}, \
                lambda: duty(True)
        yield "officer far", {"stop": dict(off("stopped"), can=False, kmh=None)}, lambda: duty(True)

    def test_every_state_fits_in_both_languages(self):
        english = re.compile(r"\b(the|your|stop|driver|warning|papers|wanted)\b", re.I)
        for lang in ("en", "es"):
            for label, view, prep in self.states():
                prep()
                self.st.on_pos(200, {"ok": True, "stops": view})
                with _lang(lang):
                    texts = self.page("rp_police")
                    drawn = [I.tr(t) for t in texts]
                self.assertTrue(texts, label)
                if lang == "es":
                    mine = {I_low for I_low in (k.lower() for k in SA.ES)}
                    left = [t for t in drawn if t.lower() in mine and english.search(t)]
                    self.assertEqual(left, [], label)

    def test_the_buttons(self):
        self.rp.core.duty.on = True
        self.st.on_pos(200, {"ok": True, "stops": {"stop": off("stopped")}})
        up = [t.upper() for t in self.page("rp_police")]
        for t in ("CHECK PAPERS", "WARNING", "LET GO", "ARREST", "FINE \u20ac60", "FINE \u20ac150", "FINE \u20ac300", "END STOP",
                  "TOO FAST: 87 KM/H WHERE 50 IS ALLOWED"):
            self.assertIn(t, up)
        live = collections.Counter()
        with mock.patch.object(ed._Paint, "button", lambda p, x, y, w, h, label, cb=None, *a, **k: live.update(
                {label: 1 if cb else 0})):
            self.page("rp_police")
        self.assertEqual({k for k, v in live.items() if v}, {"Check papers", "Warning", "Let go", "Fine \u20ac60", "Fine \u20ac150",
                                                              "End stop"})        # no arrest, no level 3 without proof

    def test_turning_yourself_in_needs_two_presses(self):
        self.rp.core.mine = {"wanted_stars": 1}
        self.st.on_pos(200, {"ok": True, "stops": {}})
        for want in ([], [{"op": "turnin"}]):
            cbs = {}
            with mock.patch.object(ed._Paint, "button", lambda p, x, y, w, h, label, cb=None, *a, **k: cbs.update({label: cb})):
                self.page("rp_police")
            next(cb for k, cb in cbs.items() if k in ("Turn yourself in", "Sure? Press again"))()
            self.assertEqual(self.net.ops, want)

    def test_an_officer_with_stops_off_sees_why(self):
        self.rp.core.duty.on = True
        self.rp.c["rp_stops"] = False
        for cps in (True, [], None):
            self.st.on_pos(200, {"ok": True, "stops": {"cps": cps}})
            texts = [t.upper() for t in self.page("rp_police")]
            self.assertIn("OFF: NO STOPS, NO CHECKPOINTS.", texts)
        self.rp.c["rp_stops"] = True
        self.assertNotIn("POLICE MAY STOP ME", [t.upper() for t in self.page("rp_police")])

    def test_off_the_page_is_as_before(self):
        self.rp.core.stop_rules = {}
        texts = [t.upper() for t in self.page("rp_police")]
        self.assertIn("WANTED DRIVERS", texts)
        self.assertNotIn("POLICE MAY STOP ME", texts)


class SpanishTests(unittest.TestCase):
    def test_the_texts(self):
        ph = re.compile(r"\{\d+\}")
        for en, es in SA.ES.items():
            self.assertEqual(sorted(ph.findall(en)), sorted(ph.findall(es)), en)
            self.assertTrue(es.strip(), en)
        with _lang("es"):
            self.assertEqual(I.tr("Officer Ronny wants you to stop. Park at the side."), "Officer Ronny quiere que pares. Aparca a un lado.")
            self.assertEqual(I.tr("PULL OVER"), "PARA A UN LADO")
            self.assertEqual(I.tr("Lotte_88 says: Thank you"), "Lotte_88 dice: Gracias")

    def test_every_refusal_of_the_website_has_spanish(self):
        with open(S.__file__, encoding="utf-8") as f:
            src = f.read().split("class Stops:")[1]
        said = re.findall(r'(?:raise ValueError\(|return )(f?)"([^"]{12,})"', src)
        self.assertGreater(len(said), 20)
        with _lang("es"):
            for is_f, t in said:
                t = re.sub(r"\{[^{}]*\}", "3", t) if is_f else t
                if t.startswith("pick ") or t.startswith("give "):       # an app never sends those
                    continue
                self.assertNotEqual(I.tr(t), t)


if __name__ == "__main__":
    unittest.main()
