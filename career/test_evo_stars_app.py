"""Wanted stars in the app (2026-12-21): the countdown (HUD and F7), the payment button and its answers, an older website,
the PC clock, the texts inside their boxes, Spanish. Hidden Tk, no network, no game.
Run: python run_test.py test_evo_stars_app"""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_drift as ed                      # noqa: E402
import evo_i18n                             # noqa: E402
import evo_rp_app as A                      # noqa: E402
import evo_stars_app as SA                  # noqa: E402
import test_evo_rp_app as T                 # noqa: E402
import test_rp62_app as P62                 # noqa: E402

setUpModule, tearDownModule = P62.setUpModule, P62.tearDownModule
STATION = {"id": "adenau", "name": "Adenau", "x": 300.0, "z": 0.0}
RULES = {"enabled": True, "prices": [200, 450, 800], "per_day": 3, "radius_m": 60, "chase_m": 300, "stations": [STATION]}


def me(t, fades=(432, 1032), stars=None, rules=RULES, money=5000, pending=(), today=0, on=True):
    mine = {"wanted_stars": len(fades) if stars is None else stars, "stars": {"fades": [int(t + s) for s in fades], "today": today}}
    blk = json.loads(json.dumps(A.LOCAL_RULES))
    blk["enabled"] = on
    if rules:
        blk["stars"] = rules
    return {"ok": True, "known": True, "pending": list(pending), "private": {"money": money, "xp": 900, "roleplay": mine},
            "features": {"roleplay": {"enabled": on, "rules": blk}}}


def spanish(case):
    """The app in Spanish for one test. evo_i18n.add belongs to another branch: this feature's words go in here."""
    import evo_i18n_es
    table = {"exact": dict(evo_i18n_es.TABLE["exact"]), "templates": dict(evo_i18n_es.TABLE["templates"])}
    for en, es in SA.ES.items():
        table["templates" if "{0}" in en else "exact"].setdefault(en, es)
    old = evo_i18n.LANG
    evo_i18n.load(table)
    evo_i18n.LANG = "es"

    def back():
        evo_i18n.LANG = old
        evo_i18n.load(evo_i18n_es.TABLE)
    case.addCleanup(back)


def core_at(x=300.0, kmh=0.0, **kw):
    core, sent, clock = T.make_core()
    core.update_me(me(clock.t, **kw))
    core.feed(T.sample(clock.t, x, 0.0, kmh=kmh), True)
    return core, clock


class CoreTest(unittest.TestCase):
    def test_the_count_drops_by_itself_at_the_careers_second(self):
        core, clock = core_at()
        box = core.star_box
        self.assertEqual((core.wanted(), box.hud(clock.t), box.line()),
                         (2, "-1 in 7:12", "Next star gone in 8 min, all gone in 18 min"))
        clock.t += 431
        self.assertEqual((core.wanted(), box.hud(clock.t)), (2, "-1 in 0:01"))
        clock.t += 1
        self.assertEqual((core.wanted(), box.hud(clock.t), box.line()), (1, "-1 in 10:00", "Next star gone in 10 min"))
        clock.t += 600
        self.assertEqual((core.wanted(), box.hud(clock.t)), (0, ""))            # no new answer of the website needed

    def test_a_wrong_pc_clock(self):
        core, clock = core_at()
        core.update_me(me(clock.t + 300))                                       # this PC is 5 minutes behind
        core.on_pos(200, dict(T.pos_ok(), server_time=int(clock.t + 300)), [])
        self.assertEqual(core.star_box.hud(clock.t), "-1 in 7:12")

    def test_own_fresh_fine_and_an_older_website(self):
        core, clock = core_at(fades=())
        core._fine({"cam_id": "C1", "kind": "fixed", "speed": 95.0, "limit": 50, "over": 45}, clock.t)
        self.assertEqual((core.wanted(), core.star_box.hud(clock.t)), (2, "-1 in 10:00"))
        core, _, clock = T.make_core()
        core.mine = {"wanted_stars": 1}                                         # no fade times: the old line, no guess
        self.assertEqual((core.wanted(), core.star_box.hud(clock.t), core.star_box.line()),
                         (1, "", "Wanted: a star fades every 10 min"))
        self.assertIsNone(core.star_box.view())

    def test_when_the_button_works(self):
        def view(**kw):
            v = core_at(**kw)[0].star_box.view()
            return v and (v["can"], v["text"])
        self.assertEqual(view(), (True, "You are at the Adenau police station"))
        self.assertEqual(view(kmh=20.0), (False, "Stand still to pay"))
        self.assertEqual(view(x=800.0), (False, "Or pay \u20ac450 at the Adenau police station (500 m away)"))
        self.assertEqual(view(money=449), (False, "You need \u20ac450 to pay them off"))
        self.assertEqual(view(today=3), (False, "You paid 3 times today: wait until they fade"))
        self.assertIsNone(view(rules=None))
        self.assertIsNone(view(rules=dict(RULES, enabled=False)))
        self.assertIsNone(view(on=False))                                       # practice
        self.assertIsNone(view(fades=()))

    def test_paying_and_the_answers(self):
        core, clock = core_at()
        sent = []
        self.assertTrue(core.star_box.pay(lambda n: sent.append(n) or True))
        self.assertFalse(core.star_box.pay(lambda n: sent.append(n) or True))   # one at a time
        self.assertEqual((sent, core.star_box.view()["text"]), ([2], "Payment sent, one moment"))
        core.star_box.on_answer(200, {"ok": True, "item": {"id": 7, "status": "queued"}})
        core.toasts.clear()
        core.update_me(me(clock.t, pending=[{"id": 7, "status": "sent"}, {"id": 6, "status": "failed", "result": "old"}]))
        self.assertFalse(core.toasts)
        core.update_me(me(clock.t, fades=(), pending=[{"id": 7, "status": "done", "result": "\u20ac450 paid"}]))
        self.assertEqual((core.toasts[-1], core.wanted()), (("ok", "Stars paid off: \u20ac450 paid"), 0))
        for status, j, want in ((400, {"error": "park at a police station first"}, "Stars not paid off: park at a police station first"),
                                (None, None, "Stars not paid off: chilleddvs.com unreachable"),
                                (200, {"ok": True, "item": {"status": "failed", "result": "x"}}, "Stars not paid off: x")):
            core.star_box.on_answer(status, j)
            self.assertEqual(core.toasts[-1], ("err", want))
            self.assertIsNone(core.star_box.wait)
        core, clock = core_at()
        core.star_box.pay(lambda n: True)
        clock.t += SA.WAIT_S + 1                                                # an answer that never came
        core.star_box.feed(clock.t)
        self.assertTrue(core.star_box.view()["can"])

    def test_said_once_on_arrival_and_f7_follows(self):
        core, clock = core_at(x=800.0)
        self.assertFalse(core.toasts62)
        for _ in range(3):
            clock.t += 1
            core.feed(T.sample(clock.t, 300.0, 0.0), True)
        self.assertEqual([t[1] for t in core.toasts62], ["Police station: pay \u20ac450 to lose your stars (F7 > Police)"])
        v = core.version
        core.star_box.feed(clock.t)
        self.assertEqual(core.version, v)                                       # nothing changed: F7 is not drawn again
        core.star_box.feed(clock.t + 60)
        self.assertGreater(core.version, v)

    def test_junk_from_the_network(self):
        core, clock = core_at()
        for v in (5, {"fades": "x"}, {"fades": [None, "a", True, float("nan")]}, {"fades": [1e12] * 50}):
            core.mine = {"stars": v, "wanted_stars": 1}
            core.wanted(), core.star_box.hud(clock.t), core.star_box.line(), core.star_box.view()
        for r in ({}, {"stations": []}, {"prices": [1]}, {"stations": [{"id": "../x", "name": "a", "x": 1, "z": 1}]}):
            core.rules_block["stars"] = dict(RULES, **r) if r else 5
            self.assertIsNone(core.star_box.view())

    def test_the_request(self):
        got = []
        net = A.RPNet(T.POS_URL, T.POLICE_URL, T.TOKEN, ed)
        net._post = lambda url, payload: got.append((url, payload)) or (200, {"ok": True}, None)
        self.assertTrue(net.payoff(2))
        net.do_bust(*net.jobs.get()[1:], "payoff")
        self.assertEqual(got, [(T.POLICE_URL, {"op": "payoff", "stars": 2})])
        self.assertEqual(net.results(), [("payoff", 200, {"ok": True}, None)])


class PagesTest(P62.RPPagesTest):
    """The base's page() also fails on anything outside the 1280x720 content area."""
    test_the_plate_card_and_three_fines = test_check_plate_beside_bust = None
    test_the_switch_notices_and_the_zero_points_line = None

    def test_the_card(self):
        core = self.rp.core
        core.update_me(me(self.clock.t))
        s = core.sample
        core.rules_block["stars"] = dict(RULES, stations=[dict(STATION, x=s["x"] + 2500.0, z=s["z"])])
        texts = [t.upper() for t in self.page("rp_police")]
        self.assertIn("YOUR STARS", texts)
        self.assertIn("NEXT STAR GONE IN 8 MIN, ALL GONE IN 18 MIN", texts)
        self.assertIn("ROUTE TO STATION", texts)
        core.star_box.route()
        self.assertEqual(core.gps["name"], "Police station Adenau")
        core.rules_block["stars"] = dict(RULES, stations=[dict(STATION, x=s["x"], z=s["z"])])
        self.assertIn("PAY \u20ac450", [t.upper() for t in self.page("rp_police")])
        self.assertIn("Next star gone in 8 min, all gone in 18 min", self.page("rp_licence"))
        core.rules_block.pop("stars")
        self.assertIn("Stars go away by themselves if you get no new fines.", self.page("rp_police"))
        core.update_me(me(self.clock.t, fades=()))
        self.assertNotIn("YOUR STARS", [t.upper() for t in self.page("rp_police")])

    def test_the_card_in_spanish_is_not_cut(self):
        core = self.rp.core
        s = core.sample
        spanish(self)
        for kw, x in (({}, 2500.0), ({}, 0.0), ({"today": 3}, 0.0), ({"money": 1}, 0.0), ({"fades": (400, 900, 1700)}, 12500.0)):
            core.update_me(me(self.clock.t, **kw))
            core.rules_block["stars"] = dict(RULES, stations=[dict(STATION, x=s["x"] + x, z=s["z"])])
            texts = self.page("rp_police")
            self.assertIn("TUS ESTRELLAS", [t.upper() for t in texts])
            mine = [t for t in texts if "estrella" in t.lower() or "comisar" in t.lower()]
            self.assertTrue(len(mine) >= 2 and not [t for t in mine if t.endswith("\u2026")], mine)


class HudTest(unittest.TestCase):
    def test_the_countdown_fits_on_every_screen(self):
        root = T.tk_root()
        core, clock = core_at(kmh=188.0, fades=(599, 900, 1199))
        for scr in ((900, 1440), (1024, 768), (1280, 720), (1920, 1080)):
            for ms in ("S", "M", "L"):
                hud = A.RPHud(root, core, T.cfg(rp_map_size=ms), ed, None, screen=scr)
                try:
                    hud.render(clock.t)
                    cv, (W_, H_) = hud.cv, hud.size()
                    items = [(cv.itemcget(i, "text"), cv.bbox(i)) for i in cv.find_withtag("panel") if cv.type(i) == "text"]
                    fade = [b for t, b in items if t in ("-1 in 9:59", "9:59")]
                    self.assertEqual(len(fade), 1, (scr, ms, items))
                    f = fade[0]
                    if scr[0] >= 1280:
                        self.assertIn("-1 in 9:59", [t for t, _b in items], (scr, ms))
                    self.assertTrue(f[0] >= 0 and f[2] <= W_ + 1 and f[3] <= H_ + 1, (scr, ms, f))
                    for t, b in items:
                        if t and b != f:
                            over = min(f[2], b[2]) - max(f[0], b[0]) > 1 and min(f[3], b[3]) - max(f[1], b[1]) > 4
                            self.assertFalse(over, (scr, ms, t, b, f))
                finally:
                    hud.destroy()


class SpanishTest(unittest.TestCase):
    def test_every_text_has_spanish_with_the_same_blanks(self):
        for en, es in SA.ES.items():
            self.assertTrue(es and es != en, en)
            self.assertEqual(sorted(re.findall(r"\{\d\}", en)), sorted(re.findall(r"\{\d\}", es)), en)

    def test_the_texts_that_are_drawn_are_in_the_list(self):
        rx = [re.compile("(.+?)".join(re.escape(p) for p in re.split(r"\{\d\}", en)) + r"\Z") for en in SA.ES]
        seen = set()
        for kw in ({}, {"kmh": 20.0}, {"x": 800.0}, {"money": 1}, {"today": 3}, {"fades": (30,)}, {"rules": None}):
            core, clock = core_at(**kw)
            seen |= {core.star_box.line(), core.star_box.hud(clock.t), (core.star_box.view() or {}).get("text")}
            seen |= {t[1] for t in core.toasts62}
        for t in sorted(seen - {None}):
            self.assertTrue(any(r.match(t) for r in rx), t)

    def test_through_the_apps_lookup(self):
        spanish(self)
        self.assertEqual(evo_i18n.tr("Next star gone in 8 min, all gone in 18 min"),
                         "La pr\u00f3xima estrella se va en 8 min, todas en 18 min")
        self.assertEqual(evo_i18n.tr("Pay \u20ac450"), "Pagar 450 \u20ac")
        self.assertEqual(evo_i18n.tr("Stars not paid off: park at a police station first"),
                         "Estrellas sin pagar: aparca primero en una comisar\u00eda")


if __name__ == "__main__":
    unittest.main()
