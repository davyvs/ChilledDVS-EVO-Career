"""Group jobs (2026-12-22): evo_groups.Hub fed with made-up drives, the career's own check of every payout on the real
eifel_world.json, the fold, the export. Made-up drivers; no network, no live file.
Run: python run_test.py test_evo_groups"""
import copy
import json
import math
import os
import tempfile
import unittest
from unittest.mock import patch

import evo_actions as EA
import evo_groups as G
import evo_rp as R
import test_evo_rp_career as TC
from test_evo_rp_career import A, B, C, D, ec

T0 = 1_800_000_000.0
PK = {s: ec.private_key(s) for s in (A, B, C, D)}
NAME = {A: "Anna", B: "Bert", C: "Cleo", D: "Dirk"}


def stop(i, x, z, km=None):
    out = {"id": "s%d" % i, "label": "Stop %d" % i, "x": float(x), "z": float(z)}
    return dict(out, km=km) if km is not None else out


def job(kind, n=1, no=1):
    pick = stop(0, 0, 0)
    drops = [stop(1, 6000, 0, 6.0)] if kind != "delivery" else [stop(i + 1, 2000 + 400 * i, 1000 * (-1) ** i, 2.3) for i in range(n)]
    return {"id": f"gj1-20270115-{G.CODE[kind]}{no:02d}-abcd", "kind": kind, "day": "2027-01-15", "title": G.NAMES[kind], "pickup": pick,
            "drops": drops, "km": 6.0, "src": "road"}


class Road:
    """A Hub and cars that drive straight lines, one post every 2 s each."""

    def __init__(self, *kinds, who=None):
        self.hub, self.t = G.Hub(), T0
        self.jobs = {k: job(k, 8) for k in ("taxi", "convoy", "delivery", "vip")}
        self.hub.config({"rules": copy.deepcopy(G.DEFAULTS), "board": list(self.jobs.values())})
        self.car, self.who, self.ans, self.quiet = {}, {}, {}, set()

    def add(self, sid, x=0.0, z=0.0, **who):
        self.car[sid] = [float(x), float(z)]
        self.who[sid] = dict({"name": NAME[sid], "crew": "", "bar": "", "why": "", "done": []}, **who)
        self.post(sid)

    def post(self, sid, v=0.0, h=0.0, job=False):
        x, z = self.car[sid]
        self.ans[sid] = self.hub.feed(PK[sid], self.who[sid], {"x": x, "z": z, "v": v, "h": h, "job": job}, self.t)
        return self.ans[sid]

    def op(self, sid, op, **kw):
        return self.hub.op(PK[sid], self.who[sid], dict(kw, op=op), self.t)

    def step(self, goals, kmh=90.0):
        """2 s: every car in goals moves towards its goal, the others stand still; cars in quiet send nothing."""
        self.t += 2
        for s in self.car:
            if s in self.quiet:
                continue
            v = h = 0.0
            if s in goals:
                gx, gz = goals[s]
                x, z = self.car[s]
                d, step = math.hypot(gx - x, gz - z), kmh / 3.6 * 2
                if d > 0.01:
                    h, v = math.atan2(gz - z, gx - x), kmh if d > step else 0.0
                    f = min(1.0, step / d)
                    self.car[s] = [x + (gx - x) * f, z + (gz - z) * f]
            self.post(s, v, h)

    def run(self, goals, n=400, kmh=90.0):
        for _ in range(n):
            if all(math.hypot(self.car[s][0] - g[0], self.car[s][1] - g[1]) < 1 for s, g in goals.items()):
                break
            self.step(goals, kmh)
        self.wait(3)

    def wait(self, n):
        for _ in range(n):
            self.step({})

    def team(self, sid):
        return self.ans[sid].get("team")

    def form(self, kind, *sids, **kw):
        v = self.op(sids[0], "make", kind=kind, job_id=self.jobs[kind]["id"], **kw)
        for s in sids[1:]:
            self.op(s, "join", code=v["code"])
        return v["code"]

    def pays(self):
        return {k: p for _i, k, p in self.hub.take(self.t)}


class HubTest(unittest.TestCase):
    def start(self, kind, *sids, road=None, **who):
        r = road or Road()
        for i, s in enumerate(sids):
            r.add(s, x=5 * i, **who.get(NAME[s], {}))
        r.form(kind, *sids)
        r.op(sids[0], "start")
        return r

    def test_a_convoy_together_pays_both_with_the_bonus(self):
        r = self.start("convoy", A, B)
        r.wait(3)
        self.assertEqual(r.team(A)["state"], "drive")
        r.run({A: (6000, 0), B: (5990, 0)})
        self.assertEqual(r.team(A)["state"], "done")
        p = r.pays()
        self.assertEqual(set(p), {PK[A], PK[B]})
        row = p[PK[A]]["team"][p[PK[A]]["me"]]
        self.assertGreater(row["near"], 95)
        self.assertAlmostEqual(row["km"], 6.0, delta=0.1)
        self.assertEqual(r.team(A)["res"]["pay"], 600 + 90)          # 6 km x 90 + 60, 15 % each
        self.assertEqual(G.clean_payload(p[PK[A]]), json.loads(json.dumps(G.clean_payload(p[PK[A]]))))
        r.wait(50)                                                   # the team stays together for the next job
        self.assertEqual((r.team(A)["state"], len(r.team(A)["mates"])), ("lobby", 1))

    def test_a_parked_second_account_gets_nothing_and_adds_nothing(self):
        r = self.start("convoy", A, B)
        r.wait(3)                                                    # both loaded, then only Anna drives
        r.run({A: (6000, 0)})
        r.wait(100)
        self.assertEqual(set(r.pays()), {PK[A]})
        self.assertEqual((r.team(A)["res"]["bonus"], r.team(A)["res"]["pay"]), (0, 600))
        self.assertFalse(r.team(B)["res"]["ok"])

    def test_a_teleport_loses_the_load(self):
        r = self.start("taxi", A, B)
        r.wait(3)
        r.step({A: (6000, 0), B: (6000, 0)})
        r.car[B] = [6000.0, 0.0]
        r.step({A: (6000, 0)})
        self.assertEqual((r.team(B)["me"]["st"], r.team(B)["me"]["why"]), ("out", "jump"))
        r.run({A: (6000, 0)})
        self.assertEqual(set(r.pays()), {PK[A]})

    def test_escorts_have_to_stay_close(self):
        r = self.start("vip", A, B, C)
        r.wait(3)
        self.assertTrue(r.team(A)["me"]["vip"])
        for _ in range(60):
            r.step({A: (6000, 0), B: (6000, 0)})                     # Cleo comes 3 km later
        r.run({A: (6000, 0), B: (6000, 0), C: (6000, 0)})
        self.assertEqual(set(r.pays()), {PK[A], PK[B]})
        self.assertEqual(r.team(C)["res"]["why"], "not close enough to the VIP")

    def test_the_vip_leaves_and_the_rest_goes_on(self):
        r = self.start("vip", A, B, C)
        r.wait(3)
        for _ in range(20):
            r.step({s: (6000, 0) for s in (A, B, C)})
        r.op(A, "leave")
        r.step({B: (6000, 0), C: (6000, 0)})
        self.assertTrue(r.team(B)["me"]["vip"] and r.team(B)["lead"])
        r.run({B: (6000, 0), C: (6000, 0)})
        self.assertEqual(set(r.pays()), {PK[B], PK[C]})
        self.assertGreater(r.team(B)["res"]["bonus"], 0)

    def deliver(self, r, sids, n=1500):
        for _ in range(n):
            goals = {s: (r.team(s)["to"]["x"], r.team(s)["to"]["z"]) for s in sids if r.team(s) and r.team(s).get("to")}
            if not goals:
                break
            r.step(goals)
        r.wait(2)                                                    # the end is noticed at the next tick

    def test_a_big_delivery_gives_everybody_drops_of_their_own(self):
        r = self.start("delivery", A, B, C)
        r.wait(3)
        to = [r.team(s)["to"]["label"] for s in (A, B, C)]
        self.assertEqual(len(set(to)), 3)
        self.assertEqual(r.team(A)["drops"], [0, 6])
        self.deliver(r, (A, B, C))
        p = r.pays()
        self.assertEqual(len(p), 3)
        done = [i for x in p[PK[A]]["team"] for i in x["drops"]]
        self.assertEqual(sorted(done), list(range(6)))
        self.assertTrue(all(x["drops"] for x in p[PK[A]]["team"]))

    def test_dropping_out_of_a_delivery_leaves_less_work_not_a_failure(self):
        r = self.start("delivery", A, B)
        r.wait(3)
        r.quiet.add(B)                                               # Bert's game is gone
        self.deliver(r, (A,), 40)
        for _ in range(3):
            self.deliver(r, (A,))
            r.wait(60)
        self.assertEqual(r.team(A)["state"] in ("done", "lobby"), True)
        p = r.pays()
        self.assertEqual(set(p), {PK[A]})
        self.assertLessEqual(len(p[PK[A]]["team"][0]["drops"]), 4)

    def test_own_drops_done_then_the_pits_or_leaving_is_still_paid(self):
        for how in ("pits", "leave", "alone"):
            r = self.start("delivery", A, B)
            r.wait(3)
            for _ in range(600):                                     # only Anna works; Bert is parked with a drop of his own
                to = r.team(A).get("to")
                if len(r.hub.teams[r.team(A)["code"]]["m"][PK[A]]["drops"]) >= 2 or not to:
                    break
                r.step({A: (to["x"], to["z"])})
            if how == "pits":
                r.car[A] = [90000.0, 0.0]
                r.wait(1)
                self.assertEqual(r.team(A)["me"]["st"], "there", how)
                r.op(B, "leave")
            else:
                if how == "alone":
                    r.op(B, "leave")
                if r.team(A)["state"] == "drive":
                    r.op(A, "leave")
                if how == "leave":
                    r.op(B, "leave")
            r.wait(3)
            p = r.pays()
            self.assertEqual(set(p), {PK[A]}, how)
            self.assertGreaterEqual(len(p[PK[A]]["team"][0]["drops"]), 2)

    def test_the_last_one_in_the_team_leaves_with_his_drops_done(self):
        r = self.start("delivery", A, B)
        r.wait(3)
        t = r.hub.teams[r.team(A)["code"]]
        t["m"][PK[A]]["drops"], t["m"][PK[A]]["t1"], t["m"][PK[A]]["km"] = [0, 1], r.t, 5.0
        for i in (0, 1):
            t["drops"][i].update(done=True, **{"for": PK[A]})
        t["m"][PK[A]]["t0"] -= 600
        del t["m"][PK[B]], r.hub.of[PK[B]]
        r.op(A, "leave")
        self.assertEqual(set(r.pays()), {PK[A]})
        r.wait(1)
        self.assertEqual(r.hub.teams, {})

    def test_an_unreadable_export_throws_nobody_out(self):
        r = self.start("convoy", A, B)
        r.wait(3)
        r.run({A: (3000, 0), B: (2990, 0)})
        who, r.who = r.who, {A: None, B: None}
        r.wait(3)
        r.add(C, x=3000)
        r.who[C] = None
        r.wait(1)
        self.assertEqual(r.ans[C], {})
        r.who = dict(who, **{C: dict(who[A], name="Cleo")})
        self.assertEqual(r.team(A)["me"]["st"], "in")
        r.run({A: (6000, 0), B: (5990, 0)})
        self.assertEqual(set(r.pays()), {PK[A], PK[B]})

    def test_a_few_seconds_together_are_no_escort(self):
        r = self.start("vip", A, B)
        r.wait(3)
        for _ in range(8):
            r.step({A: (6000, 0), B: (6000, 0)})
        r.quiet.add(B)                                               # the app off, on again at the end
        r.run({A: (6000, 0)})
        r.quiet.clear()
        r.car[B] = [4000.0, 0.0]
        r.run({A: (6000, 0), B: (6000, 0)})
        self.assertEqual(set(r.pays()), {PK[A]})

    def test_one_broken_team_does_not_stop_the_others(self):
        r = self.start("convoy", A, B)
        r.wait(3)
        r.hub.teams["ZZZZ"] = {"code": "ZZZZ", "m": {PK[C]: {"last": "x"}}, "state": "drive", "kind": "convoy"}
        r.hub.of[PK[C]] = "ZZZZ"
        r.wait(2)
        self.assertNotIn("ZZZZ", r.hub.teams)
        self.assertEqual(r.team(A)["state"], "drive")

    def test_a_short_silence_is_forgiven(self):
        r = self.start("convoy", A, B)
        r.wait(3)
        r.run({A: (3000, 0), B: (2990, 0)})
        r.quiet.add(B)
        r.wait(40)                                                   # 80 s without a post, then back at the same place
        self.assertTrue(r.team(A)["mates"][0]["away"])
        r.quiet.clear()
        r.run({A: (6000, 0), B: (5990, 0)})
        self.assertEqual(set(r.pays()), {PK[A], PK[B]})

    def test_arrived_and_gone_is_still_paid(self):
        r = self.start("taxi", A, B)
        r.wait(3)
        r.run({A: (6000, 0), B: (3000, 0)}, n=125)
        self.assertEqual(r.team(A)["me"]["st"], "there")
        r.op(A, "leave")
        r.run({B: (6000, 0)})
        self.assertEqual(set(r.pays()), {PK[A], PK[B]})
        r.wait(2)
        self.assertEqual(r.team(B)["mates"], [])

    def test_who_sees_a_team_and_who_may_join(self):
        r = Road()
        r.add(A, crew="c1")
        r.add(B, x=3000)
        r.add(C, x=30000, crew="c1")
        r.add(D, x=30000)
        code = r.op(A, "make", kind="taxi", job_id=r.jobs["taxi"]["id"])["code"]
        r.wait(1)
        self.assertEqual([("teams" in r.ans[s]) for s in (B, C, D)], [True, True, False])
        self.assertNotIn("x", r.ans[B]["teams"][0])
        for sid, kw, why in ((B, {"code": "ZZZZ"}, "no team"), (A, {"code": code}, "leave your team")):
            with self.assertRaisesRegex(ValueError, why):
                r.op(sid, "join", **kw)
        with self.assertRaisesRegex(ValueError, "at least 2"):
            r.op(A, "start")
        r.op(D, "join", code=code.lower())
        with self.assertRaisesRegex(ValueError, "only the leader"):
            r.op(D, "start")
        r.op(A, "kick", name="Dirk")
        with self.assertRaisesRegex(ValueError, "no team"):
            r.op(D, "join", code=code)
        r.op(B, "join", code=code)
        r.post(B, job=True)
        with self.assertRaisesRegex(ValueError, "Bert still has another job"):
            r.op(A, "start")
        r.post(B)
        r.op(A, "start")
        with self.assertRaisesRegex(ValueError, "on its way"):
            r.op(C, "join", code=code)

    def test_no_licence_no_career_no_paid_job_but_a_drive_together(self):
        r = Road()
        r.add(A, why="your licence is suspended")
        r.add(B, x=10)
        r.add(C, bar="you need an EVO career first")
        with self.assertRaisesRegex(ValueError, "suspended"):
            r.op(A, "make", kind="taxi", job_id=r.jobs["taxi"]["id"])
        with self.assertRaisesRegex(ValueError, "career first"):
            r.op(C, "make", kind="cruise", meet=[0, 0], dest=[900, 0])
        with self.assertRaisesRegex(ValueError, "destination"):
            r.op(A, "make", kind="cruise", meet=[0, 0], dest=[float("nan"), 0])
        code = r.op(A, "make", kind="cruise", meet=[0, 0], dest=[2000, 0])["code"]
        r.op(B, "join", code=code)
        self.assertEqual(r.op(A, "start")["to"]["act"], "dest")
        r.run({A: (2000, 0), B: (2000, 0)})
        self.assertEqual((r.team(B)["state"], r.pays()), ("done", {}))

    def test_a_restart_keeps_teams_and_payouts(self):
        r = self.start("convoy", A, B)
        r.wait(3)
        r.run({A: (3000, 0), B: (2990, 0)})
        doc, old = json.loads(json.dumps(r.hub.doc())), r.hub
        r.hub = G.Hub()
        r.hub.config({"rules": copy.deepcopy(G.DEFAULTS), "board": list(r.jobs.values())})
        r.hub.load(doc, r.t)
        r.hub.load({"teams": [{"code": "AAAA"}, 3], "out": [{}]}, r.t)          # junk is left out
        r.run({A: (6000, 0), B: (5990, 0)})
        self.assertEqual(len(r.pays()), 2)
        again = G.Hub()
        again.load(r.hub.doc(), r.t)
        self.assertEqual(len(again.take(r.t)), 2)
        again.paid(again.take(r.t)[0][0])
        self.assertEqual(len(again.take(r.t)), 1)
        self.assertEqual(old.take(r.t), [])


class PayTest(unittest.TestCase):
    def test_no_group_job_pays_more_than_the_best_solo_job(self):
        g, rp = G.DEFAULTS, R.rules({"enabled": True, "jobs": {"enabled": True}})
        best = R.pay_for({"kind": "taxi", "route_km": 6.0, "drops": [1], "time_limit_s": 1000, "day": "2027-01-15"},
                         {"status": "done", "secs": 300, "stars": 5, "chain": 5}, rp)
        rows = [{"km": 6.0, "drops": [], "near": 100, "role": "car", "secs": 300}] * 4
        for kind in ("taxi", "convoy", "vip"):
            top = max(o["base"] + o["bonus"] for o in G.split(job(kind), rows, g, True))
            self.assertLess(top, best, kind)

    def test_payload_shape(self):
        r = Road()
        ok = {"job_id": job("taxi")["id"], "run": "a" * 12, "me": 0, "pks": [PK[A]], "t0": T0, "t1": T0 + 300,
              "team": [{"km": 6, "drops": [], "near": 0, "role": "car", "secs": 300}]}
        self.assertEqual(EA.validate("rp_group", ok)[1], EA.validate("rp_group", EA.validate("rp_group", ok)[1])[1])
        for bad in ({"me": 1}, {"me": True}, {"pks": [PK[A], PK[A]]}, {"run": "x"}, {"t1": T0 - 1}, {"job_id": "rp1-x"},
                    {"team": [dict(ok["team"][0], km=float("nan"))]}, {"team": [dict(ok["team"][0], role="boss")]}):
            with self.assertRaises(ValueError):
                EA.validate("rp_group", dict(ok, **bad))
        with self.assertRaises(ValueError):
            EA.validate_user("rp_group", ok)                          # no page and no app can send one


@unittest.skipUnless(TC.HAVE_WORLD, "no world file")
class CareerTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()                             # the board is kept next to the ledger
        self.addCleanup(d.cleanup)
        led = patch.object(ec, "LEDGER", os.path.join(d.name, "l.jsonl"))
        led.start()
        self.addCleanup(led.stop)
        c = TC.rp_cfg()
        c["group_jobs"] = {"enabled": True, "from": "2026-12-01"}
        self.k = TC.Career(c)
        self.day = ec.local_day(self.k.t)
        self.board = G.make_board(self.k.world(), c, self.day)

    def item(self, j, sids, me=0, **row):
        rows = []
        for i, _s in enumerate(sids):
            dr = [i] if j["kind"] == "delivery" else []
            km = j["drops"][i if dr else 0]["km"]
            rows.append(dict({"km": km, "drops": dr, "near": 90, "role": "vip" if j["kind"] == "vip" and i == 0 else "car",
                              "secs": int(km * 60)}, **row))
        return {"job_id": j["id"], "run": "ab" * 6, "me": me, "team": rows, "pks": [PK[s] for s in sids],
                "t0": self.k.t - rows[me]["secs"], "t1": self.k.t}

    def refused(self, sid, p):
        self.k.tick()
        with self.assertRaises(ValueError) as cm:
            ec.check_action(self.k.result(), self.k.c, sid, "rp_group", p, now=self.k.t)
        return str(cm.exception)

    def test_the_board_and_its_ids(self):
        self.assertEqual({k: sum(j["kind"] == k for j in self.board) for k in G.KINDS}, G.DEFAULTS["per_day"])
        for j in self.board:
            self.assertEqual(G.job_by_id(self.k.world(), self.k.c, j["id"]), j)
            self.assertTrue(all(d["km"] > 0 for d in j["drops"]))
        self.assertIsNone(G.job_by_id(self.k.world(), self.k.c, self.board[0]["id"][:-4] + "0000"))
        self.assertLess(len(json.dumps(self.board)), 20000)

    def test_both_are_paid_once(self):
        j = next(j for j in self.board if j["kind"] == "convoy")
        before = {s: self.k.money(s) for s in (A, B)}
        pa, pb = self.item(j, (A, B)), self.item(j, (A, B), 1)
        self.k.act(A, "rp_group", pa)
        msg = self.k.act(B, "rp_group", pb)
        self.assertIn("team bonus", msg)
        base = int(round(j["km"] * 90 + 60))
        for s in (A, B):
            self.assertEqual(self.k.money(s) - before[s], base + int(base * 0.15), s)
        self.assertIn("already", self.refused(A, pa))
        jobs = self.k.rp(A)["jobs"]
        self.assertEqual((jobs["today"], j["id"] in jobs["done"]), (1, True))

    def test_a_mate_who_was_not_on_the_server_adds_no_bonus(self):
        j = next(j for j in self.board if j["kind"] == "convoy")
        with patch.object(ec, "rp_on_nords", lambda sid, t, path=None: sid == A):
            before = self.k.money(A)
            self.k.act(A, "rp_group", self.item(j, (A, B)))
            self.assertEqual(self.k.money(A) - before, int(round(j["km"] * 90 + 60)))
            self.assertIn("Nords server", self.refused(B, self.item(j, (A, B), 1)))

    def test_what_the_career_refuses(self):
        j = next(j for j in self.board if j["kind"] == "vip")
        self.assertIn("not driven", self.refused(A, self.item(j, (A, B), km=0.4)))
        self.assertIn("too fast", self.refused(A, self.item(j, (A, B), secs=20)))
        self.assertIn("too fast", self.refused(A, self.item(j, (A, B), secs=int(j["km"] * 3600 / 200))))   # 200 km/h on average
        self.assertIn("VIP", self.refused(B, self.item(j, (A, B), 1, near=20)))
        self.assertIn("not yours", self.refused(C, self.item(j, (A, B))))
        dl = self.item(next(j for j in self.board if j["kind"] == "delivery"), (A, B))
        dl["team"][1]["drops"] = [0]
        self.assertIn("counts once", self.refused(A, dl))
        old = self.k.c["group_jobs"]
        self.k.c["group_jobs"] = dict(old, enabled=False)
        self.assertIn("not open", self.refused(A, self.item(j, (A, B))))
        self.k.c["group_jobs"] = dict(old, **{"from": "2099-01-01"})
        self.assertIn("not open", self.refused(A, self.item(j, (A, B))))

    def test_one_job_at_a_time_and_the_daily_cap(self):
        j1, j2 = self.board[0], self.board[1]
        p1 = self.item(j1, (A, B))
        p2 = dict(self.item(j2, (A, B)), t0=p1["t0"], t1=p1["t1"])
        self.k.act(A, "rp_group", p1)
        self.assertIn("overlaps", self.refused(A, p2))
        self.k.c["group_jobs"]["daily_cap"] = 1
        self.k.tick(3600)
        before = self.k.money(A)
        self.assertIn("no pay", self.k.act(A, "rp_group", self.item(j2, (A, B))))
        self.assertEqual(self.k.money(A), before)

    def test_off_changes_nothing_and_the_board_is_worked_out_once(self):
        off = copy.deepcopy(self.k.c)
        del off["group_jobs"]
        with tempfile.TemporaryDirectory() as d, patch.object(ec, "LEDGER", os.path.join(d, "l.jsonl")):
            res = self.k.result()
            self.assertNotIn("group_jobs", ec.shop_doc_ext(off, res))
            one = ec.shop_doc_ext(self.k.c, res)["group_jobs"]
            bad = copy.deepcopy(self.k.c)
            bad["group_jobs"]["leg_km"] = {"taxi": "far"}             # a typing error in the config: no board, but an export
            self.assertNotIn("group_jobs", ec.shop_doc_ext(bad, res))
            self.assertEqual(one["board"], self.board)
            with patch.object(ec, "rp_world", side_effect=AssertionError("the map was loaded again")):
                self.assertEqual(ec.shop_doc_ext(self.k.c, res)["group_jobs"], one)


if __name__ == "__main__":
    unittest.main()
