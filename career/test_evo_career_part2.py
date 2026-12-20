"""EVO Career part 2 engine tests (2026-12-15): garage, starter, titles, plate, bets, drag pay, private export.
Run: python test_evo_career_part2.py [-v]"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

BOARD_DIR = os.path.dirname(os.path.abspath(__file__))  # stage copy (2026-12-16)
sys.path.insert(0, BOARD_DIR)
spec = importlib.util.spec_from_file_location("evo_career", os.path.join(BOARD_DIR, "evo_career.py"))
ec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ec)

SA, SB, SC = "76561190000000011", "76561190000000022", "76561190000000033"
CFG = json.loads(json.dumps(ec.DEFAULTS))
T0 = ec._epoch("2026-12-20 20:00:00")


def run(sid, driver, ms, ts, aid="1111", kind="TIMEATTACK"):
    return {"sig": f"{ts}|{sid}|{ms}|{aid}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid, "driver": driver, "ms": ms}


def race(ts, players, aid="9999"):
    return {"sig": f"{ts}|R|{aid}", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
            "players": [{"sid": s, "driver": d, "pos": i + 1, "status": st} for i, (s, d, st) in enumerate(players)]}


def rich(sid, name, n, start="2026-12-20 10:00:00"):
    """n first finishes on different routes: 650 each."""
    base = ec._epoch(start)
    return [run(sid, name, 60000, ec.now_ts(base + i), aid=f"r{sid[-2:]}{i}") for i in range(n)]


class Career:
    """Entries + a clock; act() validates like the relay and appends."""

    def __init__(self, entries, now=T0):
        self.entries, self.now = list(entries), now

    def result(self, now=None):
        return ec.compute(self.entries, CFG, now=now or self.now)

    def act(self, sid, action, params, now=None):
        entry, msg = ec.check_action(self.result(now), CFG, sid, action, params, now or self.now)
        self.entries.append(entry)
        return msg

    def who(self, name, now=None):
        r = self.result(now)
        return next(p for p in r["people"].values() if p["driver"] == name)


class GarageTest(unittest.TestCase):
    def test_buy_needs_money_and_deducts(self):
        k = Career(rich(SA, "Alice", 10))                       # 6,500
        with self.assertRaises(ValueError) as e:
            k.act(SA, "buy_car", {"car": "ks_toyota_supra_mkiv"})   # 15,000
        self.assertIn("not enough money", str(e.exception))
        k.act(SA, "buy_car", {"car": "ks_alpine_a290_b"})        # 5,000
        a = k.who("Alice")
        self.assertEqual((a["money"], a["cars"]), (1500, {"ks_alpine_a290_b": 5000}))
        with self.assertRaises(ValueError):
            k.act(SA, "buy_car", {"car": "ks_alpine_a290_b"})    # already owned
        with self.assertRaises(ValueError):
            k.act(SA, "buy_car", {"car": "nope"})
        self.assertEqual(k.result()["recent"][0]["what"], "bought a Alpine A290")

    def test_starter_once_street_only_and_not_sellable(self):
        k = Career(rich(SA, "Alice", 1))
        with self.assertRaises(ValueError):
            k.act(SA, "starter_car", {"car": "ks_bmw_m4_gt3"})
        k.act(SA, "starter_car", {"car": "ks_honda_s2000_ap1"})
        self.assertEqual(k.who("Alice")["money"], 650)
        with self.assertRaises(ValueError):
            k.act(SA, "starter_car", {"car": "ks_mazda_rx7_fd"})
        with self.assertRaises(ValueError):
            k.act(SA, "sell_car", {"car": "ks_honda_s2000_ap1"})

    def test_sell_gives_back_part_of_the_price_paid(self):
        k = Career(rich(SA, "Alice", 10))
        k.act(SA, "buy_car", {"car": "ks_alpine_a290_b"})
        k.act(SA, "sell_car", {"car": "ks_alpine_a290_b"})
        a = k.who("Alice")
        self.assertEqual((a["money"], a["cars"]), (1500 + 3000, {}))

    def test_no_career_no_action(self):
        with self.assertRaises(ValueError) as e:
            Career([]).act(SA, "buy_car", {"car": "ks_alpine_a290_b"})
        self.assertIn("no career", str(e.exception))
        with self.assertRaises(ValueError):
            Career([]).act("123", "buy_car", {})


class TitlePlateTest(unittest.TestCase):
    def test_title_buy_show_hide(self):
        k = Career(rich(SA, "Alice", 4))                        # 2,600
        k.act(SA, "buy_title", {"title": "rookie"})
        d = k.result()["drivers"][0]
        self.assertEqual((d["title"], d["money"]), ("Ring Rookie", 1600))
        k.act(SA, "set_title", {"title": ""})
        self.assertEqual(k.result()["drivers"][0]["title"], "")
        with self.assertRaises(ValueError):
            k.act(SA, "set_title", {"title": "spender"})
        k.act(SA, "set_title", {"title": "rookie"})
        self.assertEqual(k.result()["drivers"][0]["title"], "Ring Rookie")

    def test_plate_rules(self):
        self.assertEqual(ec.clean_plate("  ab 12-x "), "AB 12-X")
        for bad in ("", "TOOLONG123", "ÄÖ", "f u c k", "<b>", "HEIL"):
            with self.assertRaises(ValueError):
                ec.clean_plate(bad)
        k = Career(rich(SA, "Alice", 4))
        k.act(SA, "plate", {"text": "dvs 420"})
        a = k.who("Alice")
        self.assertEqual((a["plate"], a["money"]), ("DVS 420", 600))
        with self.assertRaises(ValueError):
            k.act(SA, "plate", {"text": "AGAIN"})               # 600 left, plate costs 2,000


class BetTest(unittest.TestCase):
    def setUp(self):
        self.k = Career(rich(SA, "Alice", 4) + rich(SB, "Bob", 4) + rich(SC, "Carl", 1))   # 2,600 / 2,600 / 650

    def offer(self, stake=1000):
        self.k.act(SA, "bet_offer", {"to": "bob", "stake": stake})
        return next(iter(self.k.result()["bets"]))

    def test_win_pays_double_stake(self):
        bet = self.offer()
        self.assertEqual(self.k.who("Alice")["money"], 1600)
        self.k.now = T0 + 60
        self.k.act(SB, "bet_accept", {"bet": bet})
        self.assertEqual(self.k.who("Bob")["money"], 1600)
        self.k.entries.append(race(ec.now_ts(T0 + 600), [(SB, "Bob", "finished"), (SA, "Alice", "finished")]))
        r = self.k.result(T0 + 700)
        self.assertEqual(r["bets"][bet]["state"], "won")
        self.assertEqual(r["bets"][bet]["winner"], SB)
        bob = r["people"][SB]
        self.assertEqual(bob["money"], 1600 + 2000 + 300 + 200)    # stake back x2 + race win + 1 beaten
        self.assertEqual(r["people"][SA]["money"], 1600)
        self.assertIn("lost a", r["people"][SA]["history"][-1]["what"])

    def test_dnf_loses_and_both_dnf_refunds(self):
        bet = self.offer()
        self.k.now = T0 + 60
        self.k.act(SB, "bet_accept", {"bet": bet})
        self.k.entries.append(race(ec.now_ts(T0 + 600), [(SC, "Carl", "finished"), (SA, "Alice", "dnf"), (SB, "Bob", "dnf")]))
        r = self.k.result(T0 + 700)
        self.assertEqual(r["bets"][bet]["state"], "refunded")
        self.assertEqual((r["people"][SA]["money"], r["people"][SB]["money"]), (2600, 2600))

    def test_offer_expires_and_active_bet_times_out(self):
        bet = self.offer()
        r = self.k.result(T0 + 31 * 60)
        self.assertEqual((r["bets"][bet]["state"], r["people"][SA]["money"]), ("expired", 2600))
        k2 = Career(self.k.entries[:])
        k2.now = T0 + 60
        k2.act(SB, "bet_accept", {"bet": bet})
        r = k2.result(T0 + 60 + 121 * 60)
        self.assertEqual(r["bets"][bet]["state"], "refunded")
        self.assertEqual((r["people"][SA]["money"], r["people"][SB]["money"]), (2600, 2600))

    def test_race_before_accept_does_not_count(self):
        bet = self.offer()
        self.k.entries.append(race(ec.now_ts(T0 + 30), [(SB, "Bob", "finished"), (SA, "Alice", "finished")]))
        self.k.now = T0 + 60
        self.k.act(SB, "bet_accept", {"bet": bet})
        self.assertEqual(self.k.result(T0 + 100)["bets"][bet]["state"], "active")

    def test_decline_cancel_and_rules(self):
        bet = self.offer()
        with self.assertRaises(ValueError):
            self.k.act(SA, "bet_offer", {"to": "Carl", "stake": 500})      # one open bet at a time
        with self.assertRaises(ValueError):
            self.k.act(SC, "bet_accept", {"bet": bet})                     # not offered to Carl
        with self.assertRaises(ValueError):
            self.k.act(SB, "bet_cancel", {"bet": bet})                     # only Alice can cancel
        self.k.act(SB, "bet_decline", {"bet": bet})
        self.assertEqual(self.k.who("Alice")["money"], 2600)
        with self.assertRaises(ValueError):
            self.k.act(SB, "bet_accept", {"bet": bet})                     # gone
        bet2 = None
        self.k.act(SA, "bet_offer", {"to": "Bob", "stake": 500})
        bet2 = [b for b, v in self.k.result()["bets"].items() if v["state"] == "offered"][0]
        self.k.act(SA, "bet_cancel", {"bet": bet2})
        self.assertEqual(self.k.who("Alice")["money"], 2600)
        for params, msg in (({"to": "Alice", "stake": 500}, "yourself"), ({"to": "Nobody", "stake": 500}, "no career"),
                            ({"to": "Bob", "stake": 100}, "stake is"), ({"to": "Bob", "stake": 5000}, "not enough")):
            with self.assertRaises(ValueError) as e:
                self.k.act(SA, "bet_offer", params)
            self.assertIn(msg, str(e.exception))

    def test_target_with_open_bet_and_ambiguous_name(self):
        self.offer()
        with self.assertRaises(ValueError) as e:
            self.k.act(SC, "bet_offer", {"to": "Bob", "stake": 500})
        self.assertIn("already has an open bet", str(e.exception))
        twin = Career(rich(SA, "Alice", 2) + rich(SB, "Same", 2) + rich(SC, "Same", 2))
        with self.assertRaises(ValueError) as e:
            twin.act(SA, "bet_offer", {"to": "same", "stake": 500})
        self.assertIn("more than one", str(e.exception))


class DragTest(unittest.TestCase):
    def test_drag_entries_and_daily_cap(self):
        duels = [{"ts": T0 + i, "winner": "Alice", "distance": 402, "margin": 0.1,
                  "drivers": [{"name": "Alice"}, {"name": "Bob"}]} for i in range(7)]
        duels += [{"ts": T0, "winner": None, "drivers": [{"name": "Alice"}, {"name": "Bob"}]},        # dead heat
                  {"ts": T0 + 1, "winner": "Ghost", "drivers": [{"name": "Ghost"}, {"name": "Bob"}]},  # unknown name
                  "junk"]
        names = {"alice": {SA}, "bob": {SB}}
        out = ec.drag_entries(duels, names, set())
        self.assertEqual(len(out), 7)
        self.assertEqual(out[0]["vs"], ["Bob"])
        self.assertEqual(ec.drag_entries(duels, names, {e["sig"] for e in out}), [])
        a = Career(out).who("Alice")
        self.assertEqual((a["money"], a["xp"], a["drag_wins"]), (5 * 150, 5 * 5, 7))


class ExportTest(unittest.TestCase):
    def test_private_doc_is_keyed_and_has_no_raw_ids(self):
        k = Career(rich(SA, "Alice", 10) + rich(SB, "Bob", 2))
        k.act(SA, "starter_car", {"car": "ks_alpine_a290_b"})
        k.act(SA, "bet_offer", {"to": "Bob", "stake": 500})
        doc = ec.private_doc(k.result(), CFG)
        me = doc["players"][ec.private_key(SA)]
        self.assertEqual(me["driver"], "Alice")
        self.assertEqual([g["id"] for g in me["garage"]], ["ks_alpine_a290_b"])
        self.assertTrue(me["garage"][0]["starter"] and me["starter_claimed"])
        self.assertEqual((me["bets"][0]["role"], me["bets"][0]["other"], me["bets"][0]["state"]), ("from", "Bob", "offered"))
        self.assertEqual(len(me["routes_done"]), 10)
        bob = doc["players"][ec.private_key(SB)]
        self.assertEqual(bob["bets"][0]["role"], "to")
        self.assertNotIn("7656", json.dumps(doc))
        self.assertEqual(sorted(doc["drivers"]), ["Alice", "Bob"])
        self.assertEqual(len(doc["shop"]["cars"]), 26)
        self.assertNotIn("7656", json.dumps(ec.export_doc(k.result(), CFG)))

    def test_recompute_writes_both_files_and_ledger_survives(self):
        tmp = tempfile.mkdtemp()
        old = ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK = (os.path.join(tmp, n) for n in ("j", "l", "e", "p", "c", "k"))
        ec._SEEN = None
        try:
            ec.update([{**run(SA, "Alice", 60000, "2026-12-20 10:00:00"), "type": "run"}], log=lambda m: None)
            msg = ec.apply_action(SA, "starter_car", {"car": "ks_alpine_a290_b"})
            self.assertIn("Alpine A290", msg)
            with open(ec.PRIVATE, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["players"][ec.private_key(SA)]["garage"][0]["id"], "ks_alpine_a290_b")
            self.assertEqual(len(ec.read_jsonl(ec.LEDGER)), 1)
            with self.assertRaises(ValueError):
                ec.apply_action(SA, "starter_car", {"car": "ks_mazda_rx7_fd"})
            self.assertEqual(len(ec.read_jsonl(ec.LEDGER)), 1)
        finally:
            ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN = old


if __name__ == "__main__":
    unittest.main()
