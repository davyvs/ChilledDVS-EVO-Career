"""2026-12-20 (6.2) B1 engine: challenges 2.0 in the career (CHALLENGES2 10.5 hooks 1-18; INTEGRATION_62 2.2, 2.4,
K18) against the real evo_challenges.py: the C2 kinds go to the module's check (refused without a live Book), the
exports (board "challenges", me.challenges) only while C2 is live, c2_health, the bet counters with C2's staked
duels (hook 15), vs_sid in drag_entries (hook 17) and the seen stamp on drag extras in _update (hook 18).
Steam IDs below are made up. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_engine62_challenges -q
"""
import copy
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E = _load("evo_career_b1_c2", os.path.join(HERE, "evo_career.py"))
with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as _f:
    RAW = json.load(_f)                 # never printed

P, Q = "76561190000000501", "76561190000000502"
NAMES = {P: "Alpha", Q: "Bravo"}
START = "2026-12-21 00:00:00"
T0 = "2026-12-21 12:00:00"


def cfg(enabled=True, start=START):
    raw = copy.deepcopy(RAW)
    raw["challenges"] = {"enabled": enabled, "start": start, "salt": "0123456789abcdef0123456789abcdef"}
    raw["progress"] = {"enabled": False, "start": ""}
    raw["rent"] = {"enabled": False, "start": ""}
    raw["police2"] = {"changes": []}
    c = E.merged_config(raw)
    c["new_route"] = {"money": 50000, "xp": 400}
    return c


def _quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


class Career:
    def __init__(self, c, start=T0):
        self.c, self.t = c, E._epoch(start) - 3600
        self.entries = [{"sig": f"run|c2|{i}", "type": "run", "ts": E.now_ts(self.t + i), "kind": "TIMEATTACK",
                         "aid": str(5500 + i), "sid": sid, "driver": NAMES[sid], "ms": 100000 + i}
                        for i, sid in enumerate((P, Q), 1)]
        self.t = E._epoch(start)

    def result(self, at=None):
        return _quiet(E.compute, self.entries, self.c, None, at or self.t)

    def check(self, sid, action, params, dt=60):
        self.t += dt
        try:
            return _quiet(E.check_action, self.result(), self.c, sid, action, params, self.t)
        except ValueError as ex:
            return str(ex)


class TestDispatch(unittest.TestCase):
    def test_refused_without_a_live_book(self):
        for c in (cfg(enabled=False, start=""), cfg(start="")):
            k = Career(c)
            r = k.result()
            self.assertIsNone(r["c2_book"])
            self.assertNotIn("c2_health", r)
            for action in ("ch_prefs", "ch_create", "ch_att"):
                self.assertEqual(k.check(P, action, {"prefs": {"len": "short"}}), "challenges are not open yet")

    def test_prefs_go_to_the_module(self):
        k = Career(cfg())
        r = k.result()
        self.assertIsNotNone(r["c2_book"])
        self.assertEqual(sorted(r["c2_health"]), ["faults", "ignored", "warnings"])
        out = k.check(P, "ch_prefs", {"prefs": {"len": "short"}})
        self.assertIsInstance(out, tuple, out)
        self.assertEqual(out[0]["type"], "ch_prefs")
        self.assertEqual(k.check(P, "ch_prefs", {"prefs": {"len": "long"}}), "length is short or any")

    def test_exports_only_while_live(self):
        k = Career(cfg())
        r = k.result()
        board = E.export_doc(r, k.c)
        me = E.private_doc(r, k.c)["players"][E.private_key(P)]
        live_pub = r["c2_book"].public(r, r["now"])
        self.assertEqual("challenges" in board, live_pub is not None)
        self.assertEqual("challenges" in me, r["c2_book"].private(P, r, r["now"]) is not None)
        k2 = Career(cfg(start="2027-04-01 20:00:00"))
        r2 = k2.result()
        self.assertNotIn("challenges", E.export_doc(r2, k2.c))
        self.assertNotIn("challenges", E.private_doc(r2, k2.c)["players"][E.private_key(P)])
        self.assertNotIn("ch_events", E.private_doc(r2, k2.c))


class TestBets(unittest.TestCase):
    def test_c2_busy_and_offers_helpers(self):
        book = types.SimpleNamespace(busy=lambda sid: sid == P, offers=lambda sid, day: (2, {Q: 1}))
        self.assertTrue(E._c2_busy({"c2_book": book}, P))
        self.assertFalse(E._c2_busy({"c2_book": book}, Q))
        self.assertEqual(E._c2_offers({"c2_book": book}, P, "2026-12-21"), (2, {Q: 1}))
        self.assertEqual(E._c2_offers({}, P, "2026-12-21"), (0, {}))
        bad = types.SimpleNamespace(busy=lambda sid: 1 / 0, offers=lambda sid, day: 1 / 0)
        self.assertFalse(E._c2_busy({"c2_book": bad}, P))
        self.assertEqual(E._c2_offers({"c2_book": bad}, P, "2026-12-21"), (0, {}))

    def test_a_staked_duel_blocks_a_bet(self):
        k = Career(cfg())
        r = k.result()
        r["c2_book"] = types.SimpleNamespace(busy=lambda sid: sid == P, offers=lambda sid, day: (0, {}))
        k.t += 60
        with self.assertRaises(ValueError) as cm:
            _quiet(E.check_action, r, k.c, P, "bet_offer", {"to": "Bravo", "stake": 500}, k.t)
        self.assertEqual(str(cm.exception), "finish or cancel your open bet first")


class TestDrag(unittest.TestCase):
    def test_vs_sid_on_drag_entries(self):
        duels = [{"ts": E._epoch(T0), "winner": "Alpha", "drivers": [{"name": "Alpha"}, {"name": "Bravo"}],
                  "distance": 400, "margin": 0.1}]
        out = E.drag_entries(duels, {"alpha": [P], "bravo": [Q]}, set())
        self.assertEqual(out[0]["vs"], ["Bravo"])
        self.assertEqual(out[0]["vs_sid"], [Q])
        self.assertEqual(out[0]["sid"], P)

    def test_seen_stamp_on_drag_extras(self):
        tmp = tempfile.mkdtemp(prefix="b1_drag_")
        self.addCleanup(shutil.rmtree, tmp, True)
        names = ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "_SEEN")
        saved = {n: getattr(E, n) for n in names}
        try:
            E.JOURNAL, E.LEDGER, E.CONFIG, E.EXPORT, E.PRIVATE, E.LOCK = (os.path.join(tmp, n) for n in (
                "career_journal.jsonl", "career_ledger.jsonl", "career_config.json", "career_board.json",
                "evo_private.json", "career.lock"))
            E._SEEN = None
            raw = copy.deepcopy(RAW)
            with open(E.CONFIG, "w", encoding="utf-8") as f:
                json.dump(raw, f)
            drag = {"sig": "drag|1|Alpha|Bravo", "type": "drag", "ts": T0, "sid": P, "driver": "Alpha", "vs": ["Bravo"],
                    "vs_sid": [Q], "distance": 400, "margin": 0.1}
            other = {"sig": "other|1", "type": "admin_money", "ts": T0, "sid": P, "money": 1}
            _quiet(E._update, [], None, "test", lambda m: None, [drag, other])
            rows = E.read_jsonl(E.LEDGER)
            by = {x["sig"]: x for x in rows}
            self.assertRegex(by["drag|1|Alpha|Bravo"]["seen"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
            self.assertNotIn("seen", by["other|1"])
            _quiet(E._update, [], None, "test", lambda m: None, [dict(drag)])     # known sig: not written again
            self.assertEqual(len(E.read_jsonl(E.LEDGER)), 2)
        finally:
            for n, v in saved.items():
                setattr(E, n, v)


if __name__ == "__main__":
    unittest.main()
