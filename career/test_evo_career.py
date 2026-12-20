"""Tests for evo_career.py + the Steam ID plumbing in freeroam_board.py (2026-12-15).
Run: python test_evo_career.py [-v]. Log lines come from the races test's Log builder (real 0.10 format, made-up ids)."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

BOARD_DIR = os.path.dirname(os.path.abspath(__file__))  # stage copy (2026-12-16)
sys.path.insert(0, BOARD_DIR)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # stage copy


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fb = _load("freeroam_board", os.path.join(BOARD_DIR, "freeroam_board.py"))
ec = _load("evo_career", os.path.join(BOARD_DIR, "evo_career.py"))
from test_freeroam_races import Log, RACE, TA  # noqa: E402

SA, SB, SC = "76561190000000011", "76561190000000022", "76561190000000033"
CFG = json.loads(json.dumps(ec.DEFAULTS))


def run(sid, driver, ms, ts, aid=TA, kind="TIMEATTACK"):
    return {"sig": f"{ts}|{sid}|{ms}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid, "driver": driver, "ms": ms}


def race(ts, players, aid=RACE):
    return {"sig": f"{ts}|R|{aid}", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
            "players": [{"sid": s, "driver": d, "pos": i + 1, "status": st} for i, (s, d, st) in enumerate(players)]}


def read_export():
    with open(ec.EXPORT, encoding="utf-8") as f:
        return json.load(f)


def who(result, name):
    return next(d for d in result["drivers"] if d["driver"] == name)


class RulesTest(unittest.TestCase):
    def test_first_finish_then_slower_then_faster(self):
        r = ec.compute([run(SA, "Alice", 60000, "2026-12-20 20:00:00"),
                        run(SA, "Alice", 61000, "2026-12-20 20:05:00"),
                        run(SA, "Alice", 59000, "2026-12-20 20:10:00")], CFG)
        a = who(r, "Alice")
        self.assertEqual(a["money"], (400 + 250) + 400 + (400 + 150))
        self.assertEqual(a["xp"], (10 + 10) + 10 + (10 + 5))
        self.assertEqual((a["finishes"], a["routes"], a["pbs"], a["records"]), (3, 1, 1, 0))
        self.assertEqual([x["what"] for x in r["recent"]], ["finish + personal best", "finish", "finish + new route"])

    def test_daily_cap_on_the_finish_but_not_on_a_best(self):
        ev = [run(SA, "Alice", 60000 - i, f"2026-12-20 20:{i:02d}:00") for i in range(7)]   # 7 runs, each a PB after the 1st
        a = who(ec.compute(ev, CFG), "Alice")
        self.assertEqual(a["money"], 5 * 400 + 250 + 6 * 150)
        nextday = ev + [run(SA, "Alice", 50000, "2026-12-21 10:00:00")]
        self.assertEqual(who(ec.compute(nextday, CFG), "Alice")["money"], a["money"] + 400 + 150)

    def test_route_record_only_when_taken_from_someone_else(self):
        r = ec.compute([run(SA, "Alice", 60000, "2026-12-20 20:00:00"),     # first ever: no record bonus
                        run(SB, "Bob", 59000, "2026-12-20 20:01:00"),       # takes it
                        run(SA, "Alice", 58000, "2026-12-20 20:02:00"),     # takes it back
                        run(SA, "Alice", 57000, "2026-12-20 20:03:00")], CFG)   # already hers: PB only
        a, b = who(r, "Alice"), who(r, "Bob")
        self.assertEqual(b["records"], 1)
        self.assertEqual(b["money"], 400 + 250 + 500)
        self.assertEqual(a["records"], 1)
        self.assertEqual(a["money"], (400 + 250) + (400 + 150 + 500) + (400 + 150))

    def test_race_pay_and_dnf(self):
        r = ec.compute([race("2026-12-20 21:00:00", [(SA, "Alice", "finished"), (SB, "Bob", "finished"), (SC, "Carl", "dnf")])], CFG)
        self.assertEqual((who(r, "Alice")["money"], who(r, "Alice")["xp"], who(r, "Alice")["wins"]), (300 + 2 * 200, 10 + 2 * 10, 1))
        self.assertEqual((who(r, "Bob")["money"], who(r, "Bob")["xp"], who(r, "Bob")["wins"]), (200, 10, 0))
        self.assertEqual((who(r, "Carl")["money"], who(r, "Carl")["races"]), (0, 1))

    def test_race_daily_cap(self):
        ev = [race(f"2026-12-20 21:{i:02d}:00", [(SA, "Alice", "finished"), (SB, "Bob", "finished")]) for i in range(12)]
        a = who(ec.compute(ev, CFG), "Alice")
        self.assertEqual(a["money"], 10 * 500)
        self.assertEqual(a["races"], 12)

    def test_rank_and_next_rank(self):
        ev = [run(SA, "Alice", 60000, "2026-12-20 20:00:00")]
        a = who(ec.compute(ev, CFG), "Alice")
        self.assertEqual((a["rank"], a["next_rank"], a["next_xp"]), ("Tourist", "Weekend Driver", 100))
        big = dict(CFG, ranks=[[0, "Tourist"], [20, "Local"]])
        a = who(ec.compute(ev, big), "Alice")
        self.assertEqual((a["rank"], a["next_rank"], a["next_xp"]), ("Local", None, None))

    def test_same_steam_id_new_name_is_one_driver(self):
        r = ec.compute([run(SA, "Alice", 60000, "2026-12-20 20:00:00"),
                        run(SA, "Alice B.", 59000, "2026-12-21 20:00:00")], CFG)
        self.assertEqual([d["driver"] for d in r["drivers"]], ["Alice B."])

    def test_duplicate_signature_counts_once(self):
        e = run(SA, "Alice", 60000, "2026-12-20 20:00:00")
        self.assertEqual(who(ec.compute([e, dict(e)], CFG), "Alice")["money"], 650)

    def test_journal_entry_filters(self):
        self.assertIsNone(ec.journal_entry({"type": "run", "sig": "x", "ts": "t", "kind": "K", "aid": "1", "driver": "A", "sid": None, "ms": 1}))
        self.assertIsNone(ec.journal_entry({"type": "launch", "sig": "x", "sid": SA}))
        solo = race("2026-12-20 21:00:00", [(SA, "Alice", "finished")])
        self.assertIsNone(ec.journal_entry(solo))
        self.assertEqual(ec.journal_entry(race("2026-12-20 21:00:00", [(SA, "A", "finished"), (SB, "B", "dnf")]))["type"], "race")


class LiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK = (
            os.path.join(self.tmp, n) for n in ("j.jsonl", "l.jsonl", "board.json", "private.json", "cfg.json", "lock"))
        ec._SEEN = None

    def tearDown(self):
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK = self.saved
        ec._SEEN = None

    def test_tracker_to_export_end_to_end(self):
        L = Log()
        L.join(5, "cccc-3333", "Carla", sid=SC)
        L.at(1).cmd(5, 0, "START", "TIMEATTACK", 0, TA).stage(5, 0, "NONE", "ACTIVE").group(5, 0, 2, "cccc-3333")
        L.at(9).split("cccc-3333", 3136255, 0)
        L.at(20.264).split("cccc-3333", 11264, 1)
        L.at(39).split("cccc-3333", 18936, 2).lap("cccc-3333", "00:30.200").stage(5, 2, "ACTIVE", "RESULTS")
        tr = fb.Tracker()
        for line in L.lines:
            tr.feed(line)
        events = tr.take()
        self.assertEqual({e.get("sid") for e in events}, {SC})
        self.assertEqual(tr.sids, {"cccc-3333": SC})
        self.assertEqual(ec.update(events, log=lambda m: None), 1)
        self.assertEqual(ec.update(events, log=lambda m: None), 0)          # same events again: nothing new
        with open(ec.JOURNAL, encoding="utf-8") as f:
            self.assertEqual(len(f.read().splitlines()), 1)
        doc = read_export()
        self.assertEqual([(d["pos"], d["driver"], d["money"], d["xp"], d["rank"]) for d in doc["drivers"]],
                         [(1, "Carla", 650, 20, "Tourist")])
        self.assertNotIn("7656", json.dumps(doc))
        self.assertTrue(os.path.exists(ec.CONFIG))                           # written with the defaults
        self.assertEqual(len(doc["earn"]), 7)                  # part 2: + drag duel row

    def test_config_change_recomputes(self):
        ec.update([run(SA, "Alice", 60000, "2026-12-20 20:00:00")], log=lambda m: None)
        with open(ec.CONFIG, "w", encoding="utf-8") as f:
            json.dump({"finish": {"money": 1000}}, f)
        ec._SEEN = None
        ec.update([run(SB, "Bob", 61000, "2026-12-20 20:05:00")], log=lambda m: None)
        doc = read_export()
        self.assertEqual({d["driver"]: d["money"] for d in doc["drivers"]}, {"Alice": 1250, "Bob": 1250})
        self.assertEqual(doc["earn"][0]["note"], "5x per route per day")        # merged over the defaults

    def test_race_players_lose_their_sid_in_board_state(self):
        L = Log()
        L.join(11, "aaaa-1111", "Alice", sid=SA).join(12, "bbbb-2222", "Bob", sid=SB)
        L.at(10).cmd(11, 0, "CREATE", "RACE", 0, RACE).at(14).cmd(12, 0, "JOIN", "RACE", 37, RACE)
        L.at(20).stage(11, 0, "LOBBY", "ACTIVE").group(11, 0, 37, "aaaa-1111")
        L.at(20.1).stage(12, 0, "LOBBY", "ACTIVE").group(12, 0, 37, "bbbb-2222")
        L.at(30).split("aaaa-1111", 3393871, 0).split("bbbb-2222", 3393875, 0)
        L.at(41).split("aaaa-1111", 11000, 1).at(41.5).split("bbbb-2222", 11500, 1)
        L.at(90).split("aaaa-1111", 49000, 2).lap("aaaa-1111", "01:00.000").stage(11, 37, "ACTIVE", "RESULTS")
        L.at(91).split("bbbb-2222", 49500, 2).lap("bbbb-2222", "01:01.000").stage(12, 37, "ACTIVE", "RESULTS")
        tr = fb.Tracker()
        for line in L.lines:
            tr.feed(line)
        events = tr.take()
        rc = [e for e in events if e["type"] == "race"]
        self.assertEqual([p["sid"] for p in rc[0]["players"]], [SA, SB])
        state = {}
        fb.build({"activity_names": {}, "server_label": "t", "top_n": 10}, state, events)
        doc = fb.export_doc({"activity_names": {}, "server_label": "t", "top_n": 10}, state)
        self.assertNotIn("7656", json.dumps(state["races"]) + json.dumps(doc))
        ec.update(events, log=lambda m: None)
        out = {d["driver"]: (d["money"], d["wins"]) for d in read_export()["drivers"]}
        self.assertEqual(out["Alice"], (650 + 300 + 200, 1))                 # run (finish + new route) + win + 1 beaten
        self.assertEqual(out["Bob"], (650, 0))


if __name__ == "__main__":
    unittest.main()
