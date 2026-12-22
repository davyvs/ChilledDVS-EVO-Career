"""Group jobs in the app (2026-12-22): the answers of the website, the HUD's lines, the F7 page, Ctrl + J, Spanish.
Everything is drawn on a withdrawn root. Run: python run_test.py test_evo_groups_app"""
import copy
import json
import re
import unittest

import evo_groups as G
import evo_groups_app as EG
import evo_rp_app as A
import test_evo_rp_app as TA
from test_evo_groups import A as ANNA, B as BERT, Road, job
from test_evo_rp_app import Clock, cfg, demo_menu, ed, make_core, rp_mode, sample, tk_root

setUpModule = TA.setUpModule
SHOP = {"group_jobs": {"rules": copy.deepcopy(G.DEFAULTS), "board": [job(k, 8, n) for k in G.KINDS for n in (1, 2, 3, 4)]}}


def views():
    """Real answers of the website's Hub for Anna, one of every state."""
    out, r = {}, Road()
    r.add(ANNA)
    r.add(BERT, x=900)
    out["offer"] = json.loads(json.dumps({"teams": []}))
    r.form("convoy", BERT)
    r.wait(1)
    out["offer"] = r.ans[ANNA]
    r.op(BERT, "leave")
    r.form("convoy", ANNA, BERT)
    r.wait(1)
    out["lobby"] = r.ans[ANNA]
    r.op(ANNA, "start")
    r.wait(3)
    out["pickup"] = r.ans[ANNA]
    r.run({BERT: (0, 0)})
    r.run({ANNA: (3000, 0), BERT: (2990, 0)})
    out["drive"] = r.ans[ANNA]
    r.run({ANNA: (6000, 0), BERT: (5990, 0)})
    out["done"] = r.ans[ANNA]
    r2 = Road()
    r2.add(ANNA)
    r2.add(BERT, x=9)
    r2.form("delivery", ANNA, BERT)
    r2.op(ANNA, "start")
    r2.wait(4)
    out["delivery"] = r2.ans[ANNA]
    r3 = Road()
    r3.add(ANNA)
    r3.op(ANNA, "make", kind="cruise", meet=[0, 0], dest=[5000, 0])
    r3.wait(1)
    out["cruise"] = r3.ans[ANNA]
    return json.loads(json.dumps(out))


VIEWS = views()


class CoreTest(unittest.TestCase):
    def core(self, name=None):
        core, _sent, clock = make_core()
        core.feed(sample(clock.t, 0.0, 0.0), True)
        core.team.on_me(SHOP)
        if name:
            core.team.on_pos(VIEWS[name], clock())
        return core, clock

    def test_off_without_the_careers_block_or_with_junk(self):
        core, _s, _c = make_core()
        self.assertFalse(core.team.on)
        for junk in (None, {}, {"group_jobs": 3}, {"group_jobs": {"rules": {}, "board": [{"id": job("vip")["id"]}]}}):
            core.team.on_me(junk)
            self.assertEqual(core.team.board, [])
        core.team.on_pos({"team": 5, "teams": [1, {"code": "!!"}]}, 0.0)
        self.assertEqual((core.team.view, core.team.near), (None, []))

    def test_every_state_says_what_to_do(self):
        want = {"lobby": "Pickup: Stop 0", "pickup": "Loaded. Waiting for Bert", "drive": "Stay together: to Stop 1",
                "done": "Team job done: about", "delivery": "Bring it to Stop", "cruise": "Meet at"}
        for name, text in want.items():
            core, clock = self.core(name)
            jv = core.job_view(clock())
            self.assertIn(text, jv["main"], name)
            self.assertLess(len(jv["main"]), 90)
        core, clock = self.core("drive")
        self.assertEqual(core.target()["name"], "Stop 1")
        self.assertIn("close together", core.job_view(clock())["extra"])
        self.assertIn("team job", core.team.block())
        clock.t += 60
        self.assertIsNone(core.job_view(clock()))                    # no answer for a minute: nothing old is shown

    def test_the_offer_and_the_key(self):
        core, clock = self.core("offer")
        self.assertEqual(core.team.offer_model()[1], "TEAM NEAR YOU")
        sent = []
        core.team.send = lambda p: sent.append(p) or True
        core.team.keys(lambda vk: vk == EG.VK_J)
        self.assertEqual(sent, [])
        core.team.keys(lambda vk: True)
        core.team.keys(lambda vk: True)
        self.assertEqual([s["op"] for s in sent], ["join"])
        core.team.on_op(400, {"ok": False, "error": "that team is full"})
        self.assertFalse(core.team.busy)
        core.team.on_op(None, None)
        self.assertIsNone(core.team.view)

    def test_offers_come_now_and_then_and_never_during_a_job(self):
        core, clock = self.core()
        def row(code, crew=False):
            return {"teams": [{"code": code, "host": "Bert", "kind": "taxi", "cars": 1, "crew": crew, "d": 100}]}
        core.course_armed = True
        core.team.on_pos(row("AAAA"), clock())
        self.assertIsNone(core.team.offer)
        core.course_armed = False
        core.team.on_pos(row("AAAA"), clock())
        self.assertEqual(core.team.offer["code"], "AAAA")
        clock.t += 10
        core.team.on_pos(row("BBBB"), clock())
        self.assertIsNone(core.team.offer)
        core.team.on_pos(row("CCCC", True), clock())                  # my own crew always
        self.assertEqual(core.team.offer["code"], "CCCC")
        clock.t += EG.OFFER_EVERY_S
        core.team.on_pos(row("BBBB"), clock())
        self.assertEqual(core.team.offer["code"], "BBBB")

    def test_junk_and_silence_never_break_the_hud(self):
        core, clock = self.core()
        for v in ({"me": {}, "mates": []}, {"me": {}, "mates": [3], "state": "drive", "kind": "vip", "to": {"x": "a"}},
                  {"me": {"st": "in"}, "mates": [{}], "state": "pickup", "kind": "convoy", "say": 5}):
            core.team.on_pos({"team": v}, clock())
            core.job_view(clock()), core.target(), core.team.block(), core.team.mates(), core.team.offer_model()
        core.team.send = lambda p: True
        self.assertTrue(core.team.ask("leave"))
        self.assertTrue(core.team.busy)
        clock.t += EG.BUSY_S + 1
        self.assertFalse(core.team.busy)

    def test_the_request_goes_out_with_the_token_in_the_header(self):
        web = TA.Web([(200, {"ok": True, "team": None}, None)])
        net = A.RPNet(TA.POS_URL, TA.POLICE_URL, TA.TOKEN, ed, clock=Clock(), opener=web)
        net.do_team({"op": "leave"})
        self.assertEqual(net._out[-1][:2], ("team", 200))

    def test_every_answer_of_the_website_has_spanish(self):
        with open(G.__file__, encoding="utf-8") as f:
            src = f.read()
        hub = src[src.index("class Hub"):]
        texts = re.findall(r'ValueError\(f?"([^"]+)"\)', hub)
        self.assertGreater(len(texts), 15)
        for t in texts:
            t = re.sub(r"\{[^}]+\}", "{0}", t[:1].upper() + t[1:])
            if t != "Unknown request":
                self.assertIn(t, EG.ES)
        for en, es in EG.ES.items():
            self.assertEqual(sorted(re.findall(r"\{\d\}", en)), sorted(re.findall(r"\{\d\}", es)), en)


class DrawTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")

    def setUp(self):
        saved = dict(ed.MENU_SCREENS), dict(ed.MENU_ART)
        self.addCleanup(lambda: (ed.MENU_SCREENS.clear(), ed.MENU_SCREENS.update(saved[0]),
                                 ed.MENU_ART.clear(), ed.MENU_ART.update(saved[1])))

    def test_the_page_in_every_state(self):
        clock = Clock()
        mode, mnet = demo_menu(self.root, clock)
        rp = rp_mode(mode, mnet, clock)
        for _ in range(30):
            clock.t += 0.1
            rp.tick(clock.t)
        core = rp.core
        core.team.on_me(SHOP)
        for name in [None] + list(VIEWS):
            for tab, _label in EG.TABS:
                mode.nav.tab["rp_team"] = tab
                core.team.on_pos(VIEWS[name] if name else {}, clock())
                mode.go("rp_team")
                mode._data_key = None
                mode.ui.render()
                cv, S = mode.ui.cv, mode.ui.S
                boxes = []
                for i in cv.find_all():
                    if cv.type(i) == "text" and cv.itemcget(i, "text"):
                        t, b = cv.itemcget(i, "text"), [v / S for v in cv.bbox(i)]
                        self.assertNotIn("could not be drawn", t, (name, tab))
                        self.assertLessEqual(b[2], 1281, (name, tab, t))
                        self.assertLessEqual(b[3], 721, (name, tab, t))
                        if b[0] >= ed.MENU_RAIL and b[1] > mode.ui.CY:
                            boxes.append((b, t))
                seen = [t.upper() for _b, t in boxes]
                self.assertIn("LEAVE TEAM" if name not in (None, "offer") else "JOIN WITH A CODE", seen, (name, tab))
                for n, (a, t) in enumerate(boxes):
                    for b, u in boxes[n + 1:]:
                        over = min(a[2], b[2]) - max(a[0], b[0]) > 2 and min(a[3], b[3]) - max(a[1], b[1]) > 5
                        self.assertFalse(over, (name, tab, t, u))
        core.team.on_pos({}, clock())
        mode.go("rp_jobs")
        mode._data_key = None
        mode.ui.render()
        cv = mode.ui.cv
        self.assertIn("TEAM, 2-4 CARS", [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"])

    def test_the_hud_draws_team_and_mates(self):
        for name in VIEWS:
            for view in ("2d", "3d"):
                core, _sent, clock = make_core()
                core.feed(sample(clock.t, 0.0, 0.0), True)
                core.team.on_me(SHOP)
                core.team.on_pos(VIEWS[name], clock())
                hud = A.RPHud(self.root, core, cfg(rp_map_view=view), ed, None, screen=(1280, 720))
                self.addCleanup(hud.destroy)
                hud.render(clock())
                texts = [hud.mv.itemcget(i, "text") for i in hud.mv.find_all() if hud.mv.type(i) == "text"]
                if name not in ("offer", "cruise"):
                    self.assertTrue(any(t.startswith("Bert") for t in texts), (name, view, texts))


if __name__ == "__main__":
    unittest.main()
