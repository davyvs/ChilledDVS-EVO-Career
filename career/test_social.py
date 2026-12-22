"""Playing together (evo_social): the word filter, the hub (messages, mute tags, reports, roadside help, best car) and
the career's money rules (soc_send, soc_help). Made-up drivers. Run: python run_test.py test_social"""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_actions as ea  # noqa: E402
import evo_career as ec  # noqa: E402
import evo_social as so  # noqa: E402

T0 = 1798000000.0
A, B, C, D = ("7656119" + str(8300000000 + i) for i in range(1, 5))
NAMES = {A: "Anna", B: "Bert", C: "Cleo", D: "Dirk"}


class Filter(unittest.TestCase):
    def test_bad_words_are_caught_also_when_dressed_up(self):
        for t in ("n i g g e r", "f4gg0t", "niiiigger", "you RETARD", "go kill yourself", "hijo de puta", "maric\u00f3n",
                  "p.u.t.a", "Hurensohn!", "n\u0456gg\u0435r"):
            self.assertTrue(so.bad_word(t), t)

    def test_normal_talk_passes(self):
        for t in ("I am from Nigeria", "hit the gas the road is free", "my therapist drives", "un coche negro", "cooool",
                  "grapefruit", "nice drift!", "shit, that corner", "Scunthorpe", "a wall", "te espero"):
            self.assertFalse(so.bad_word(t), t)
            self.assertEqual(so.clean_text(t), t)

    def test_links_numbers_and_odd_characters_are_refused(self):
        for t in ("join discord.gg/abc", "www.x.y", "see my-site . com", "a@b.cd", "call 0612 345 678", "a\u202eb", "", "   ",
                  "x" * 121, 5, None):
            with self.assertRaises(ValueError, msg=repr(t)):
                so.clean_text(t)
        self.assertEqual(so.clean_text("wait. me  too\n"), "wait. me too")
        self.assertEqual(so.clean_text("\u00bfd\u00f3nde est\u00e1s?"), "\u00bfd\u00f3nde est\u00e1s?")


class HubCase(unittest.TestCase):
    def setUp(self):
        self.now, self.n = T0, 0
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "reports.json")
        self.hub = so.Hub(b"secret", self.path, clock=lambda: self.now)
        self.at = {}
        for i, (pk, name) in enumerate((("a", "Anna"), ("b", "Bert"), ("c", "Cleo"), ("d", "Dirk"))):
            self.at[pk] = {"name": name, "crew": None, "x": 10.0 * i, "z": 0.0, "v": 0.0, "fuel": 50.0, "show": False,
                           "car": "Car " + name}
        self.ack = {}

    def tearDown(self):
        self.dir.cleanup()

    def post(self, pk, *ops, mode="chat", ack=None, **ctx):
        self.at[pk].update(ctx)
        out = []
        for op in ops:
            self.n += 1
            out.append(dict({"k": f"{self.n:08x}"}, **op))
        r = self.hub.step(pk, {"v": 1, "mode": mode, "ack": self.ack.get(pk, 0) if ack is None else ack, "ops": out},
                          dict(self.at[pk]), self.now)
        if r and r["ev"]:
            self.ack[pk] = r["ev"][-1]["id"]
        return r

    def all(self, *pks):
        return {p: self.post(p) for p in pks or "abcd"}

    def ok(self, pk, op, **ctx):
        r = self.post(pk, op, **ctx)["res"][0]
        self.assertTrue(r["ok"], r)
        return r["msg"]

    def no(self, pk, op, **ctx):
        r = self.post(pk, op, **ctx)["res"][0]
        self.assertFalse(r["ok"], r)
        return r["msg"]


class Messages(HubCase):
    def test_a_phrase_reaches_near_drivers_once_and_no_position_goes_along(self):
        self.all()
        self.at["d"]["x"] = 5000.0
        self.post("d")
        self.ok("a", {"op": "say", "to": "near", "q": "follow"})
        ev = self.post("b")["ev"]
        self.assertEqual([(e["name"], e["q"], e["ch"]) for e in ev], [("Anna", "follow", "near")])
        self.assertEqual(set(ev[0]), {"kind", "ch", "name", "w", "q", "id", "age"})
        self.assertNotIn('"a"', json.dumps(ev))                 # never the private key
        self.assertEqual(self.post("b")["ev"], [])
        self.assertEqual(self.post("d")["ev"], [])

    def test_text_only_reaches_drivers_who_switched_the_chat_on(self):
        self.all("a", "b")
        self.post("c", mode="quick")
        self.ok("a", {"op": "say", "to": "near", "text": "hello there"})
        self.assertEqual(self.post("b")["ev"][0]["text"], "hello there")
        self.assertEqual(self.post("c", mode="quick")["ev"], [])
        r = self.post("c", {"op": "say", "to": "near", "text": "hey"}, mode="quick")["res"][0]
        self.assertEqual((r["ok"], r["msg"]), (False, "switch the chat on first"))

    def test_the_crew_hears_it_anywhere_and_nobody_else(self):
        self.at["b"].update(x=9000.0, crew="aaaaaaaaaa")
        self.at["a"]["crew"] = "aaaaaaaaaa"
        self.all()
        self.ok("a", {"op": "say", "to": "crew", "text": "meet at the ring"})
        self.assertEqual(self.post("b")["ev"][0]["ch"], "crew")
        self.assertEqual(self.post("c")["ev"], [])
        self.assertIn("not in a crew", self.no("c", {"op": "say", "to": "crew", "q": "hello"}))

    def test_limits(self):
        self.all("a", "b")
        self.ok("a", {"op": "say", "to": "near", "q": "hello"})
        self.assertIn("slow down", self.no("a", {"op": "say", "to": "near", "q": "bye"}))
        self.now += 3
        self.assertIn("just said", self.no("a", {"op": "say", "to": "near", "q": "hello"}))
        n = 1
        for i in range(12):
            self.now += 3
            self.post("b")
            n += self.post("a", {"op": "say", "to": "near", "text": f"line {i}"})["res"][0]["ok"]
        self.assertEqual(n, so.SAY_MIN)

    def test_three_bad_words_close_the_mouth_for_a_while(self):
        self.all("a", "b")
        for _ in range(3):
            self.now += 3
            self.assertIn("not allowed", self.no("a", {"op": "say", "to": "near", "text": "faggot"}))
        self.now += 3
        self.assertIn("no messages for you", self.no("a", {"op": "say", "to": "near", "q": "hello"}))
        self.assertGreater(self.post("a")["quiet_s"], 800)
        self.assertEqual(self.post("b")["ev"], [])
        self.now += so.BAD_QUIET_S
        self.all("a", "b")
        self.ok("a", {"op": "say", "to": "near", "q": "hello"})

    def test_a_lost_answer_does_not_say_it_twice(self):
        self.all("a", "b")
        soc = {"v": 1, "mode": "chat", "ack": 0, "ops": [{"k": "abcdef01", "op": "say", "to": "near", "q": "hello"}]}
        for _ in range(2):
            self.assertTrue(self.hub.step("a", soc, dict(self.at["a"]), self.now)["res"][0]["ok"])
        self.assertEqual(len(self.post("b")["ev"]), 1)

    def test_nothing_is_kept_and_nothing_is_written(self):
        self.all("a", "b")
        self.ok("a", {"op": "say", "to": "near", "text": "secret plan"})
        self.now += so.MSG_KEEP_S + 1
        self.hub.step("c", {"v": 1, "mode": "chat"}, dict(self.at["c"]), self.now)
        self.assertNotIn("secret", repr(self.hub.who))
        self.assertFalse(os.path.exists(self.path))

    def test_garbage_never_raises(self):
        for soc in (None, 5, {}, {"v": 2, "mode": "chat"}, {"v": 1, "mode": "x"}):
            self.assertIsNone(self.hub.step("a", soc, dict(self.at["a"]), self.now))
        self.assertIsNone(self.hub.step("a", {"v": 1, "mode": "chat"}, dict(self.at["a"], name=None), self.now))
        bad = [5, None, {"k": "zz", "op": "say"}, {"k": "00000001", "op": []}, {"k": "00000002", "op": "say", "to": []},
               {"k": "00000003", "op": "help_go", "id": {}}, {"k": "00000004", "op": "say", "to": "near", "q": []}]
        for op in bad:
            r = self.hub.step("a", {"v": 1, "mode": "chat", "ack": "x", "ops": [op]}, dict(self.at["a"]), self.now)
            self.assertFalse(any(x["ok"] for x in r["res"]))
        self.hub.step("a", {"v": 1, "mode": "chat", "ops": {}}, dict(self.at["a"], fuel=None), self.now)


class Reports(HubCase):
    def test_a_report_is_kept_for_the_owner_and_goes_away(self):
        self.all("a", "b")
        self.ok("a", {"op": "say", "to": "near", "text": "you drive badly"})
        i = self.post("b")["ev"][0]["id"]
        self.ok("b", {"op": "report", "id": i, "why": "insult"})
        self.ok("b", {"op": "report", "id": i, "why": "insult"})
        rows = json.load(open(self.path, encoding="utf-8"))["rows"]
        self.assertEqual([(r["name"], r["text"], r["why"]) for r in rows], [("Anna", "you drive badly", "insult")])
        self.assertEqual(len(so.Hub(b"secret", self.path, clock=lambda: self.now).reports), 1)
        self.assertIn("gone", self.no("b", {"op": "report", "id": 12345, "why": "insult"}))
        self.now += so.REPORT_DAYS * 86400 + 1
        self.hub.tidy()
        self.assertEqual(json.load(open(self.path, encoding="utf-8"))["rows"], [])

    def test_old_reports_leave_the_file_after_a_restart_too(self):
        self.all("a", "b")
        self.ok("a", {"op": "say", "to": "near", "text": "you drive badly"})
        self.ok("b", {"op": "report", "id": self.post("b")["ev"][0]["id"], "why": "insult"})
        self.now += so.REPORT_DAYS * 86400 + 1
        so.Hub(b"secret", self.path, clock=lambda: self.now).tidy()
        self.assertEqual(json.load(open(self.path, encoding="utf-8"))["rows"], [])

    def test_three_different_drivers_silence_somebody_one_alone_cannot(self):
        self.all()
        self.ok("a", {"op": "say", "to": "near", "text": "rude thing"})
        for n, pk in enumerate("bcd"):
            self.assertNotIn("quiet_s", self.post("a"))
            self.ok(pk, {"op": "report", "id": self.post(pk)["ev"][0]["id"], "why": "insult"})
        self.assertGreater(self.post("a")["quiet_s"], 3000)

    def test_own_messages_and_phrases_cannot_be_reported(self):
        self.all("a", "b")
        self.ok("a", {"op": "say", "to": "near", "q": "hello"})
        self.no("a", {"op": "report", "id": self.ack["a"], "why": "spam"})
        i = self.post("b")["ev"][0]["id"]
        self.assertIn("mute", self.no("b", {"op": "report", "id": i, "why": "spam"}))


class Help(HubCase):
    def setUp(self):
        super().setUp()
        self.at["b"].update(x=3000.0, v=60.0)
        self.at["c"]["x"] = 40000.0
        self.all("a", "b", "c")

    def call(self):
        return self.ok("a", {"op": "help_call"}, fuel=1.0)

    def drive(self, pk, to, kmh=90.0):
        while abs(self.at[pk]["x"] - to) > 60:
            self.now += 2
            step = 50.0 if to > self.at[pk]["x"] else -50.0
            self.post(pk, x=self.at[pk]["x"] + step, v=kmh)
            self.post("a")

    def test_the_whole_way(self):
        self.assertEqual(self.call(), "1 driver asked")                 # c is too far away
        r = self.post("b")
        self.assertEqual((r["ev"][0]["kind"], r["ev"][0]["name"]), ("call", "Anna"))
        c = r["calls"][0]
        self.assertEqual((c["x"], c["z"], c["d"]), (0.0, 0.0, 3000))
        self.assertEqual(self.post("c")["calls"], [])
        self.ok("b", {"op": "help_go", "id": c["id"]})
        a = self.post("a")
        self.assertEqual((a["ev"][-1]["kind"], a["help"]["helper"], a["help"]["d"]), ("coming", "Bert", 3000))
        self.drive("b", 0)
        for _ in range(6):
            self.now += 2
            self.post("b", x=10.0, v=0.0)
            self.post("a")
        rows = self.hub.take()
        self.assertEqual([(x["helper"], x["payload"]["target_pk"], x["payload"]["help"]) for x in rows], [("b", "a", c["id"])])
        self.assertGreater(rows[0]["payload"]["km"], 2.5)
        self.assertEqual(self.hub.take(), [])
        self.assertIsNone(self.post("a")["help"])
        self.hub.back(rows[0])
        self.assertEqual(self.hub.take(), [])
        self.now += 31
        self.assertEqual(self.hub.take()[0]["tries"], 1)

    def test_no_call_with_fuel_or_while_driving(self):
        self.assertIn("still have fuel", self.no("a", {"op": "help_call"}, fuel=40.0))
        self.assertIn("still have fuel", self.no("a", {"op": "help_call"}, fuel=None))
        self.assertIn("stop the car", self.no("a", {"op": "help_call"}, fuel=1.0, v=80.0))

    def test_a_friend_next_door_or_a_teleport_earns_nothing(self):
        self.call()
        cid = self.post("b", x=200.0, v=0.0)["calls"][0]["id"]
        self.assertIn("too close", self.ok("b", {"op": "help_go", "id": cid}))
        for _ in range(6):
            self.now += 2
            self.post("b", x=5.0)
            self.post("a")
        self.assertEqual(self.hub.take(), [])
        self.now += so.CALL_AGAIN_S + 1
        self.all("a", "b")
        self.post("b", x=9000.0)
        self.call()
        cid = self.post("b")["calls"][0]["id"]
        self.ok("b", {"op": "help_go", "id": cid})
        for _ in range(6):                                              # reset to the pits next to it
            self.now += 2
            self.post("b", x=5.0)
            self.post("a")
        self.assertEqual(self.hub.take(), [])

    def test_one_helper_and_the_call_ends(self):
        self.call()
        cid = self.post("b")["calls"][0]["id"]
        self.ok("b", {"op": "help_go", "id": cid})
        self.assertIn("already on the way", self.no("c", {"op": "help_go", "id": cid}, x=5000.0))
        self.ok("b", {"op": "help_leave"})
        self.assertEqual(self.post("a")["help"]["helper"], "")
        self.post("a", fuel=60.0)
        self.assertEqual(self.post("b")["calls"], [])


class Vote(HubCase):
    def test_a_vote(self):
        self.all()
        self.at["b"]["show"] = True
        self.post("b")
        self.ok("a", {"op": "vote_start"})
        v = self.post("c")["vote"]
        self.assertEqual([x["name"] for x in v["cars"]], ["Anna", "Bert"])        # Cleo is only in it when she joins
        self.ok("c", {"op": "vote_join"})
        self.assertIn("own car", self.no("a", {"op": "vote", "n": 0}))
        self.ok("a", {"op": "vote", "n": 1})
        self.ok("c", {"op": "vote", "n": 0})
        self.ok("c", {"op": "vote", "n": 1})                                    # changed: one vote each
        self.assertNotIn("result", self.post("a")["vote"])
        self.no("c", {"op": "vote", "n": 9})
        self.now += so.VOTE_S - 10
        self.all()
        self.now += 11
        r = self.all()
        self.assertEqual(r["a"]["vote"]["result"], [{"name": "Bert", "car": "Car Bert"}])
        self.assertEqual(r["d"]["ev"][-1]["kind"], "voted")
        self.assertEqual(r["d"]["ev"][-1]["n"], 2)
        self.now += so.VOTE_SHOW_S + 6
        self.assertIsNone(self.post("a")["vote"])

    def test_a_car_name_passes_the_word_filter(self):
        self.at["a"]["car"], self.at["b"]["car"] = "f4ggot mobile", "see my-site.com"
        self.all()
        self.post("b", show=True)
        self.ok("a", {"op": "vote_start"})
        self.assertEqual([c["car"] for c in self.post("a")["vote"]["cars"]], ["Car", "Car"])

    def test_not_alone(self):
        self.all("a", "b")
        self.assertIn("3 drivers", self.no("a", {"op": "vote_start"}))


class Money(unittest.TestCase):
    """Through check_action and the fold, the way the relay does it."""

    def setUp(self):
        self.t = ec._epoch("2026-12-20 14:00:00")
        self.c = ec.merged_config({"social": {"send": {"enabled": True, "from": "2026-12-10"},
                                              "help": {"enabled": True, "from": "2026-12-10"}}})
        self.c["new_route"] = dict(self.c["new_route"], money=6000)
        for k in ("finish", "personal_best", "route_record"):
            self.c[k] = dict(self.c[k], money=0)
        self.entries, n = [], 0
        for sid, name in NAMES.items():                             # 6 driving days each, Dirk only one
            for d in range(1 if sid == D else 6):
                n += 1
                self.entries.append({"sig": f"run|{n}", "type": "run", "ts": ec.now_ts(self.t - (6 - d) * 86400 + n),
                                     "kind": "TIMEATTACK", "aid": f"r{d}", "sid": sid, "driver": name, "ms": 60000 + n})

    def result(self):
        return ec.compute(self.entries, self.c, now=self.t)

    def act(self, sid, action, **params):
        self.t += 5
        op, p = ea.validate(action, params)
        e, msg = ec.check_action(self.result(), self.c, sid, op, p, now=self.t)
        self.entries.append(json.loads(json.dumps(e)))
        return e, msg

    def no(self, sid, action, **params):
        n = len(self.entries)
        with self.assertRaises(ValueError) as x:
            self.act(sid, action, **params)
        self.assertEqual(len(self.entries), n)
        return str(x.exception)

    def money(self, sid):
        return self.result()["people"][sid]["money"]

    def test_send(self):
        a, b, xp = self.money(A), self.money(B), self.result()["people"][B]["xp"]
        e, msg = self.act(A, "soc_send", to="bert", amount=1000)
        self.assertEqual((e["to"], e["amount"], e["fee"]), (B, 1000, 50))
        self.assertEqual(msg, "\u20ac1,000 sent to Bert (\u20ac50 fee)")
        r = self.result()
        self.assertEqual((self.money(A), self.money(B), r["people"][B]["xp"]), (a - 1050, b + 1000, xp))
        self.assertEqual(r["people"][B]["history"][-1]["what"], "got \u20ac1,000 from Anna")
        self.assertFalse(any("Bert" in str(x.get("what")) for x in r["recent"]))         # nothing public

    def test_the_number_is_fixed_in_the_entry(self):
        self.act(A, "soc_send", to="Bert", amount=1000)
        m = self.money(A), self.money(B)
        self.c["social"] = {"send": {"enabled": True, "from": "2026-12-10", "fee_pct": 50, "max": 200}}
        self.assertEqual((self.money(A), self.money(B)), m)
        self.c["social"] = {"send": {"enabled": False, "from": "2026-12-10"}}
        self.assertEqual((self.money(A), self.money(B)), m)

    def test_limits(self):
        self.assertIn("at a time", self.no(A, "soc_send", to="Bert", amount=99))
        self.assertIn("at a time", self.no(A, "soc_send", to="Bert", amount=5001))
        self.assertIn("yourself", self.no(A, "soc_send", to="Anna", amount=500))
        self.assertIn("too new", self.no(A, "soc_send", to="Dirk", amount=500))
        self.assertIn("5 different days", self.no(D, "soc_send", to="Anna", amount=500))
        self.assertIn("no career", self.no(A, "soc_send", to="Nobody", amount=500))
        for bad in (1.5, "x", True, -5, None):
            with self.assertRaises(ValueError):
                ea.validate("soc_send", {"to": "Bert", "amount": bad})
        self.act(A, "soc_send", to="Bert", amount=5000)
        self.act(A, "soc_send", to="Bert", amount=5000)
        self.assertIn("10,000 a day", self.no(A, "soc_send", to="Cleo", amount=500))
        self.t += 86400
        self.assertIn("a week", self.no(A, "soc_send", to="Bert", amount=500))
        self.act(A, "soc_send", to="Cleo", amount=500)

    def test_money_is_not_passed_round(self):
        self.act(A, "soc_send", to="Bert", amount=5000)
        self.assertIn("send it back", self.no(B, "soc_send", to="Anna", amount=500))
        self.c["new_route"] = dict(self.c["new_route"], money=1000)     # Bert earned 6,000 himself, got 5,000
        r = self.result()
        self.assertEqual(r["people"][B]["money"], 11000)
        most, _ = so.can_send(r["people"][B], so.rules(self.c, "send", self.t), self.t, "2026-12-20")
        self.assertLessEqual(most * 1.05, 6000)
        self.act(B, "soc_send", to="Cleo", amount=5000)
        self.assertIn("at most right now", self.no(B, "soc_send", to="Cleo", amount=1000))
        self.act(B, "soc_send", to="Cleo", amount=714)
        self.assertIn("earned yourself", self.no(B, "soc_send", to="Cleo", amount=100))

    def test_received_money_has_a_cap(self):
        self.act(A, "soc_send", to="Cleo", amount=5000)
        self.act(B, "soc_send", to="Cleo", amount=5000)
        self.assertIn("more money right now", self.no(A, "soc_send", to="Cleo", amount=100))

    def test_many_small_gifts_do_not_push_a_limit_out(self):
        r = {k: dict(v) for k, v in so.DEFAULTS.items()}["send"]
        p, q = ({"sid": s, "driver": NAMES[s], "money": 10 ** 6, "days": set(range(9))} for s in (A, B))
        for i in range(260):
            so.fold({"type": "soc_send", "ts": "2026-12-20 14:00:00", "amount": 100, "fee": 5}, p, q, self.t + i, lambda *a, **k: None)
        self.assertEqual(so._sum(q["soc"]["in"], self.t + 300), 26000)
        with self.assertRaisesRegex(ValueError, "cannot get more"):
            so.check_send(self.c, dict(p, soc={}), q, 100, self.t + 300, "2026-12-21")
        so.fold({"type": "soc_send", "ts": "2027-03-20 14:00:00", "amount": 100, "fee": 5}, p, q, self.t + 90 * 86400, lambda *a, **k: None)
        self.assertEqual(len(q["soc"]["in"]), 1)
        self.assertLessEqual(so.can_send(p, r, self.t, "x")[0], r["max"])

    def test_a_fault_in_what_the_app_shows_never_stops_the_export(self):
        r, so2 = self.result(), ec._mod62("evo_social")
        was = so2.can_send
        so2.can_send = lambda *a: 1 / 0
        try:
            me = ec.private_doc(r, self.c)["players"][ec.private_key(A)]
        finally:
            so2.can_send = was
        self.assertNotIn("social", me)
        self.assertIn("money", me)

    def test_off_means_off(self):
        for blk in ({}, {"send": {"enabled": False, "from": "2026-12-10"}}, {"send": {"enabled": True, "from": ""}},
                    {"send": {"enabled": True, "from": "2027-01-01"}}):
            self.c["social"] = blk
            self.assertIn("not open yet", self.no(A, "soc_send", to="Bert", amount=500))
            r = self.result()
            self.assertNotIn("social", ec.shop_doc_ext(self.c, r))
            self.assertNotIn("social", ec.private_doc(r, self.c)["players"][ec.private_key(A)])

    def test_the_app_gets_the_limits(self):
        r = self.result()
        self.assertEqual(ec.shop_doc_ext(self.c, r)["social"]["send"]["max"], 5000)
        me = ec.private_doc(r, self.c)["players"]
        self.assertEqual(me[ec.private_key(A)]["social"], {"send_max": 5000, "why": ""})
        self.assertIn("5 different days", me[ec.private_key(D)]["social"]["why"])
        json.dumps(ec.private_doc(r, self.c))

    def help(self, n=1, who=A, to=B):
        return dict(help=f"{n:010x}", target=NAMES[to], target_pk=ec.private_key(to), km=3.2)

    def test_help_pays_once_and_is_capped(self):
        a, b = self.money(A), self.money(B)
        e, _ = self.act(A, "soc_help", **self.help())
        self.assertEqual((e["pay"], e["gift"]), (200, 0))               # roleplay fuel is off: no fuel money
        self.assertEqual((self.money(A), self.money(B)), (a + 200, b))
        self.no(A, "soc_help", **self.help())
        self.assertIn("each other", self.no(A, "soc_help", **self.help(2)))
        self.assertIn("each other", self.no(B, "soc_help", **self.help(3, B, A)))
        self.assertIn("yourself", self.no(A, "soc_help", **self.help(4, A, A)))
        self.act(A, "soc_help", **self.help(5, A, C))
        self.act(A, "soc_help", **self.help(6, A, D))
        self.t += 8 * 86400
        self.act(A, "soc_help", **self.help(7))
        rows = [x for x in self.entries if x["type"] == "soc_help"]
        rows.append(dict(rows[0], sig="copy", seq=rows[-1]["seq"] + 1))                 # the same help twice: booked once
        m = self.money(A)
        self.entries.append(rows[-1])
        self.assertEqual(self.money(A), m)

    def test_fuel_money_is_todays_price(self):
        p = {"sid": A, "money": 0, "days": set()}
        e = so.check_help(self.c, p, {"sid": B, "days": set()}, {"help": "0123456789", "km": 2}, self.t, "2026-12-20", 1.89)
        self.assertEqual(e, {"help": "0123456789", "km": 2.0, "pay": 200, "gift": 19})

    def test_only_the_website_reports_a_help(self):
        self.assertIn("soc_help", ea.SYSTEM_ACTIONS)
        self.assertNotIn("soc_help", ea.ACTIONS)
        self.assertTrue(ea.is_rp("soc_help"))

    def test_an_old_ledger_is_the_same_with_it_on_and_off(self):
        def view(c):
            r = ec.compute(copy.deepcopy(self.entries), c, now=self.t)
            return {s: (p["money"], p["xp"], p["history"]) for s, p in r["people"].items()}
        on = view(self.c)
        self.c.pop("social")
        self.assertEqual(view(self.c), on)

    def test_broken_entries_are_skipped(self):
        m = self.money(B)
        for i, bad in enumerate(({"amount": -5}, {"amount": True}, {"to": 5}, {"fee": "1"}, {"to": A}, {"to": "x"})):
            self.entries.append(dict({"sig": f"x{i}", "type": "soc_send", "ts": ec.now_ts(self.t), "t": self.t, "seq": i, "sid": A,
                                      "to": B, "amount": 500, "fee": 0}, **bad))
        self.assertEqual(self.money(B), m)

    def test_the_career_waits_when_the_module_is_missing(self):
        self.assertIn("evo_social", ec._required62(self.c, self.t))
        self.assertNotIn("evo_social", ec._required62(ec.merged_config({}), self.t))


if __name__ == "__main__":
    unittest.main()
