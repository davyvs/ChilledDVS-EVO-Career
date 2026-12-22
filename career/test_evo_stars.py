"""Wanted stars (2026-12-21): the fade times, the rules and the station list (evo_stars), and paying them off in the
career engine: money, limits, refusals, the exports, an old ledger unchanged, a payment kept after a price change; my page's line (Node).
Made-up drivers, no network, nothing written. Run: python run_test.py test_evo_stars"""
import copy
import json
import math
import os
import random
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_rp as R                          # noqa: E402
import evo_stars as S                       # noqa: E402
import evo_world                            # noqa: E402
import test_evo_me62_page as MP             # noqa: E402
import test_evo_rp_career as T              # noqa: E402

ec, A, B = T.ec, T.A, T.B
ON = {"enabled": True, "from": "2026-12-20 00:00:00"}
CAM = {"kind": "fixed", "limit": 50}


def career(money=20000, stars=ON, **kw):
    c = T.rp_cfg(**kw)
    if stars is not None:
        c["stars"] = copy.deepcopy(stars)
    return T.Career(cfg=c, money=money)


def flash(w, cam=None, speed=95.0, sid=A, dt=60):
    return w.act(sid, "rp_fine", dict(CAM, cam_id=cam or T.CAM0, speed=speed), dt=dt)


class FadeTest(unittest.TestCase):
    CFG = R.rules({})

    def test_one_fine_two_stars(self):
        f = [{"t": 1000.0, "wanted": 2}]
        self.assertEqual(S.fades(f, 1000.0, self.CFG, None, R.wanted_level), [1600, 2200])
        self.assertEqual(S.fades(f, 1700.0, self.CFG, None, R.wanted_level), [2200])
        self.assertEqual(S.fades(f, 2200.0, self.CFG, None, R.wanted_level), [])
        self.assertEqual(S.fades(f, 1100.0, self.CFG, 1000.0, R.wanted_level), [])       # busted or paid since

    def test_always_the_same_as_wanted_level(self):
        """Random fines, also over the maximum of 3 and with the repeat star: the count of fades to come is the level at
        any moment."""
        rnd = random.Random(4)
        for _ in range(150):
            fines = [{"t": 5000.0 + rnd.uniform(0, 1500), "wanted": rnd.choice((0, 0, 1, 2))} for _ in range(rnd.randint(1, 7))]
            now = max(f["t"] for f in fines) + rnd.uniform(0, 300)
            since = rnd.choice((None, 5400.0))
            fd = S.fades(fines, now, self.CFG, since, R.wanted_level)
            self.assertEqual(fd, sorted(fd))
            for k in range(60):
                t = now + k * 41.7
                if all(abs(t - x) > 1.1 for x in fd):               # (fade times are whole seconds, rounded up)
                    self.assertEqual(sum(x > t for x in fd), R.wanted_level(fines, t, self.CFG, since=since), (fines, t, fd))

    def test_merge_is_the_higher_count_at_every_moment(self):
        for a, b in (([10, 20], [15]), ([], [5, 9]), ([10], [10]), ([1, 2, 3], [2, 30])):
            m = S.merge(a, b)
            for t in range(0, 32):
                self.assertEqual(sum(x > t for x in m), max(sum(x > t for x in a), sum(x > t for x in b)), (a, b, t))


class RuleTest(unittest.TestCase):
    def test_off_until_the_switch_and_the_date(self):
        now = ec._epoch("2026-12-20 12:00:00")
        for b in (None, {}, {"enabled": True}, {"enabled": 1, "from": "2026-12-20"}, dict(ON, enabled=False), dict(ON, **{"from": "x"}),
                  dict(ON, **{"from": "2026-12-20 12:00:01"}), "x"):
            self.assertIsNone(S.rules({"stars": b}, now), b)
        r = S.rules({"stars": ON}, now)
        self.assertEqual((r["prices"], r["per_day"], [s["id"] for s in r["stations"]]), ([200, 450, 800], 3, ["adenau"]))
        self.assertEqual(S.clean_rules(json.loads(json.dumps(r))), r)
        self.assertEqual(S.rules({"stars": dict(ON, prices=[1, "2", 3], per_day=-1)}, now)["prices"], [200, 450, 800])
        self.assertEqual(S.starts_at({"stars": dict(ON, **{"from": "2026-12-20 12:00:01"})}, now), now + 1)

    def test_the_shipped_config_is_off(self):
        with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as f:
            c = json.load(f)
        self.assertIs(c["stars"]["enabled"], False)
        self.assertIsNone(S.rules(c, 4e9))

    def test_paying_is_cheaper_than_a_bust(self):
        for i, p in enumerate(S.DEFAULTS["prices"], 1):
            self.assertLess(p, R.bust_amounts(i, T.rp_cfg())["fine"])

    @unittest.skipUnless(T.HAVE_WORLD, "no world file")
    def test_the_stations_against_the_world_file(self):
        """A station that is offered lies on road players drove in EVO; the other one does not (yet)."""
        w = evo_world.load_world(os.path.join(HERE, "eifel_world.json"))
        for s in S.STATIONS:
            snap = w.snap(s["x"], s["z"], max_d=30)
            self.assertIsNotNone(snap, s["id"])
            near = any(R.on_driven_road(w, s["x"] + dx, s["z"] + dz) for dx in range(-60, 61, 20) for dz in range(-60, 61, 20))
            self.assertEqual(near, s["driven"], s["id"])
            if s["driven"]:
                self.assertTrue(R.on_driven_road(w, s["x"], s["z"]))
                self.assertLess(math.hypot(snap["x"] - s["x"], snap["z"] - s["z"]), 5)


@unittest.skipUnless(T.HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class EngineTest(unittest.TestCase):
    PAY = {"station": "adenau", "stars": 2}

    def test_pay_and_everything_is_gone(self):
        w = career(police={"min_xp": 0})
        flash(w)
        t = w.entries[-1]["t"]
        self.assertEqual(w.rp(A)["stars"], {"fades": [int(t + 600), int(t + 1200)], "today": 0})
        before = w.money(A)
        self.assertEqual(w.act(A, "rp_stars", self.PAY), "\u20ac450 paid at the Adenau police station: your stars are gone")
        rp = w.rp(A)
        self.assertEqual((w.money(A), rp["wanted_stars"], rp["debt"]), (before - 450, 0, 0))
        self.assertEqual(rp["stars"], {"today": 1, "last": {"at": w.entries[-1]["ts"][:19], "t": int(w.t), "stars": 2, "fee": 450}})
        self.assertEqual(rp["police"]["busted_last"], int(w.t))                 # what a 6.1-6.3 app forgets its fines by
        self.assertEqual((rp["police"]["busted"], rp["licence"]["points"]), (0, 9))      # no bust; the points stay lost
        self.assertTrue(rp["police"]["eligible"])
        self.assertIn("stars paid off at the Adenau police station", [h["what"] for h in w.result()["people"][A]["history"]])
        self.assertEqual(w.refused(A, "rp_stars", self.PAY), "your stars are gone already: nothing to pay")
        flash(w, T.CAM1)                                                        # a new fine gives new stars
        self.assertEqual(w.rp(A)["wanted_stars"], 2)

    def test_the_price_follows_the_stars_the_career_has(self):
        w = career()
        flash(w)
        w.tick(600)                                                             # one star faded on the way
        self.assertIn("\u20ac200 paid", w.act(A, "rp_stars", self.PAY))
        flash(w)
        flash(w, T.CAM1)
        self.assertEqual(w.refused(A, "rp_stars", self.PAY), "you have 3 stars now: look at the new price and pay again")
        self.assertIn("\u20ac800 paid", w.act(A, "rp_stars", dict(self.PAY, stars=3)))

    def test_refusals(self):
        w = career(money=560)
        self.assertEqual(w.refused(A, "rp_stars", self.PAY), "your stars are gone already: nothing to pay")
        flash(w)
        self.assertEqual(w.refused(A, "rp_stars", self.PAY), "not enough money: \u20ac450 for 2 stars")
        self.assertEqual(w.rp(A)["debt"], 0)
        self.assertEqual(w.refused(A, "rp_stars", dict(self.PAY, station="ring")), "that is not a police station")
        for cfg in (None, dict(ON, enabled=False), dict(ON, **{"from": "2027-01-01 00:00:00"})):
            w = career(stars=cfg)
            flash(w)
            self.assertEqual(w.refused(A, "rp_stars", self.PAY), "paying off stars is not open yet")

    def test_three_times_a_day(self):
        w = career()
        for i in range(3):
            flash(w)
            w.act(A, "rp_stars", self.PAY)
        flash(w)
        self.assertEqual(w.refused(A, "rp_stars", self.PAY), "you can pay off stars 3 times a day: wait until they fade")
        w.tick(86400)
        flash(w)
        w.act(A, "rp_stars", self.PAY)
        self.assertEqual(w.rp(A)["stars"]["today"], 1)

    def test_a_bust_after_paying_needs_new_stars(self):
        w = career(police={"min_xp": 0})
        flash(w)
        w.act(A, "rp_stars", self.PAY)
        self.assertEqual(w.refused(B, "rp_bust", {"target": "Anna", "target_pk": ec.private_key(A), "stars": 2}),
                         "that driver is not wanted")

    def test_a_payment_survives_every_config_change(self):
        w = career()
        flash(w)
        w.act(A, "rp_stars", self.PAY)
        money = w.money(A)
        for cfg in (dict(ON, prices=[1000, 2000, 3000]), dict(ON, enabled=False), None):
            w.c.pop("stars", None)
            if cfg:
                w.c["stars"] = cfg
            self.assertEqual((w.money(A), w.rp(A)["wanted_stars"]), (money, 0), cfg)

    def test_a_ledger_without_payments_is_the_same_with_the_switch_on_or_off(self):
        def run(cfg):
            w = career(stars=cfg)
            flash(w)
            flash(w, T.CAM1, 85, sid=B)
            w.act(A, "rp_fuel", {"litres": 20, "at_station": True})
            return {s: {k: v for k, v in p.items() if k in ("money", "xp")} for s, p in w.result()["people"].items()}
        self.assertEqual(run(None), run(ON))
        w = career(stars=None)
        self.assertNotIn("stars", w.rp(A))                                      # nobody wanted: no new key at all
        flash(w)
        self.assertEqual(list(w.rp(A)["stars"]), ["fades"])                     # the fade times need no switch
        self.assertNotIn("stars", w.board())
        self.assertNotIn("stars", ec.private_doc(w.result(), w.c)["shop"]["roleplay"])

    def test_a_failing_countdown_never_stops_the_export(self):
        w = career()
        flash(w)
        ST = ec._mod62("evo_stars")
        old, ST.fades = ST.fades, None
        try:
            self.assertEqual((w.rp(A)["wanted_stars"], w.rp(A)["stars"]), (2, {"today": 0}))
        finally:
            ST.fades = old

    def test_the_exports_and_the_clock(self):
        w = career()
        want = S.rules({"stars": ON}, w.t)
        self.assertEqual(w.board()["stars"], want)
        self.assertEqual(ec.private_doc(w.result(), w.c)["shop"]["roleplay"]["stars"], want)
        flash(w)
        self.assertNotIn(A, json.dumps(w.board()["stars"]))
        w = career()
        w.c["stars"]["from"] = ec.now_ts(w.t + 500)
        self.assertLessEqual(w.result()["next_clock"], int(w.t + 502))          # exports again when it switches on

    def test_a_bad_ledger_line_is_skipped(self):
        w = career()
        flash(w)
        good = dict(w.entries[-1], type="rp_stars", sig="x1", station="adenau", fee=200)
        for bad in ({"fee": -5}, {"fee": "5"}, {"station": None}, {"fee": True}):
            self.assertFalse(ec._entry_ok(dict(good, **bad)), bad)
        self.assertTrue(ec._entry_ok(good))


@unittest.skipUnless(MP.NODE, "node is not installed")
class MyPageTest(unittest.TestCase):
    JS = r"""
const fs=require('fs');const html=fs.readFileSync(process.argv[2],'utf8');
const src=html.slice(html.indexOf('// -- stars -- (2026-12-21)'));const fn=src.slice(0,src.indexOf('// -- stars --\nfunction rpHtml'));
const pick=n=>{const i=html.indexOf('function '+n+'(');return html.slice(i,html.indexOf('\n',i));};
const D={shop:{roleplay:{stars:JSON.parse(process.argv[3])}}};const skew=0;
const esc=s=>String(s),cash=n=>'EUR'+n;
eval(pick('obj62')+pick('arr62')+pick('left')+fn+';globalThis.out=[starsHtml({stars:{fades:[Date.now()/1000+400,Date.now()/1000+1000]}}),starsHtml({}),starsHtml({stars:{fades:"x"}}),starsHtml({stars:{fades:[5]}})]');
D.shop={};out.push(eval('('+fn.slice(fn.indexOf('function starsHtml'))+')')({stars:{fades:[Date.now()/1000+30]}}));
console.log(JSON.stringify(out));
"""

    def test_the_line(self):
        rules = {"prices": [200, 450, 800], "stations": [{"id": "adenau", "name": "Adenau"}]}
        out = MP.run_node(self.JS, MP.PAGE, json.dumps(rules))
        text = re.sub(r"<[^>]+>", "", out[0])
        for part in ("\u2605\u2605\u2606", "Next star gone in 7 min", "All gone in 17 min", "Adenau, EUR450"):
            self.assertIn(part, text)
        self.assertEqual(out[1:4], ["", "", ""])
        self.assertIn("Next star gone in</span> <b>1 min", out[4])
        self.assertNotIn("Adenau", out[4])                                      # paying is off: only the clock


if __name__ == "__main__":
    unittest.main()
