"""2026-12-20 (6.2) B1 engine: the badges of 6.2 (INTEGRATION_62 K42, K50).

- The 15 book metrics (crews2 E10: 6, C2 8.5: 9) are in ACH_METRICS and ACH_UNITS; ach_defs keeps a badge on each.
- Each one stamps at the entry that settles it: the books report the sids whose facts changed (drain_changed) and
  ach_check runs for them at that entry, not at a later one and not at the end. The books are not drained after the
  loop (INTEGRATION_62 2.7): a fact the catch-up advance(now) settles stamps at the first later entry, so every new
  stamp is an entry's ts.
- A P2 top-up pay that completes a rank badge stamps it at the paying entry (the paid sids are checked).
- With every part on and the stage fixtures, no 6.2 badge appears at once (the books count from their part's start).
- The book badges pay no money (K42: the config's money on such a row is still paid as written, so the test rows
  carry none) and the CARS ones stamp after a paid finish.
The real evo_crews.py / evo_challenges.py are used; only their seen/person_facts/drain_changed are wrapped to drive
the facts from the test. Steam IDs below are made up. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_engine62_badges -q
"""
import copy
import importlib.util
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E = _load("evo_career_b1_badges", os.path.join(HERE, "evo_career.py"))
with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as _f:
    RAW = json.load(_f)                 # never printed

S1, S2 = "76561190000000601", "76561190000000602"
NAMES = {S1: "Badge One", S2: "Badge Two"}
FROM = "2026-12-21 00:00:00"
T0 = E._epoch("2026-12-21 10:00:00")
BOOK_METRICS = E.ACH_CREW2_METRICS + E.ACH_C2_METRICS


def cfg(extra_defs=(), on=True):
    raw = copy.deepcopy(RAW)
    raw["rent"] = {"enabled": False, "start": ""}
    raw["progress"] = {"enabled": False, "start": ""}
    raw["police2"] = {"changes": []}
    raw["challenges"] = {"enabled": on, "start": FROM if on else "", "salt": "0123456789abcdef0123456789abcdef"}
    raw["crews"] = dict(raw["crews"], v2={"changes": [{"from": FROM, "enabled": True, "profile": True}] if on else [],
                                          "mod": {}})
    ach = dict(raw.get("achievements") or {}, enabled=True)
    ach["list"] = list(ach.get("list") or []) + [
        {"id": f"b62_{m}", "name": f"B62 {m}", "metric": m, "target": 1, "group": "b62"} for m in BOOK_METRICS
    ] + list(extra_defs)
    raw["achievements"] = ach
    return E.merged_config(raw)


def _quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


def runs(n=2):
    return [{"sig": f"run|bd|{i}", "type": "run", "ts": E.now_ts(T0 + 60 * i), "kind": "TIMEATTACK",
             "aid": str(4400 + i), "sid": (S1, S2)[i % 2], "driver": NAMES[(S1, S2)[i % 2]], "ms": 100000 + i}
            for i in range(n)]


class Facts:
    """Drives person_facts / drain_changed of both books from entries with a "b62" key: {sid, m}."""

    def __init__(self):
        self.facts, self.changed = {}, {"crews": [], "c2": []}

    def patches(self, CM, C2M):
        me = self
        real_cs, real_c2s = CM.CrewBook.seen, C2M.Book.seen
        real_ca, real_c2a = CM.CrewBook.advance, C2M.Book.advance

        def mk_seen(real, book):
            def seen(self, e):
                out = real(self, e)
                x = e.get("b62") if isinstance(e, dict) else None
                if isinstance(x, dict) and (x["m"] in E.ACH_CREW2_METRICS) == (book == "crews"):
                    me.facts.setdefault(x["sid"], {})[x["m"]] = me.facts.get(x["sid"], {}).get(x["m"], 0) + 1
                    me.changed[book].append(x["sid"])
                return out
            return seen

        def mk_adv(real, book):
            def advance(self, t):
                out = real(self, t)
                for sid, m, t_from in list(me.at_now):
                    if (m in E.ACH_CREW2_METRICS) == (book == "crews") and t >= t_from:
                        me.facts.setdefault(sid, {})[m] = 1
                        me.changed[book].append(sid)
                        me.at_now.remove((sid, m, t_from))
                return out
            return advance

        def mk_drain(book):
            def drain_changed(self):
                out, me.changed[book] = sorted(set(me.changed[book])), []
                return out
            return drain_changed

        def facts(self, sid):
            return dict(me.facts.get(sid, {}))

        self.at_now = []
        return [mock.patch.object(CM.CrewBook, "seen", mk_seen(real_cs, "crews")),
                mock.patch.object(C2M.Book, "seen", mk_seen(real_c2s, "c2")),
                mock.patch.object(CM.CrewBook, "advance", mk_adv(real_ca, "crews")),
                mock.patch.object(C2M.Book, "advance", mk_adv(real_c2a, "c2")),
                mock.patch.object(CM.CrewBook, "drain_changed", mk_drain("crews")),
                mock.patch.object(C2M.Book, "drain_changed", mk_drain("c2")),
                mock.patch.object(CM.CrewBook, "person_facts", facts),
                mock.patch.object(C2M.Book, "person_facts", facts)]


class TestMetrics(unittest.TestCase):
    def test_ids_units_and_defs(self):
        for m in BOOK_METRICS + ("cars_driven", "classes_driven", "rent_days"):
            self.assertIn(m, E.ACH_METRICS)
            self.assertIn(m, E.ACH_UNITS)
        self.assertEqual(len(BOOK_METRICS), 15)
        ids = {a["id"] for a in E.ach_defs(cfg())}
        for m in BOOK_METRICS:
            self.assertIn(f"b62_{m}", ids)
        alls = {a["metric"]: a["target"] for a in E.ach_defs(cfg([{"id": "b62_all", "metric": "classes_driven",
                                                                    "target": "all"}]))}
        self.assertEqual(alls["classes_driven"], len(E.shop(cfg())["classes"]))


class TestStamps(unittest.TestCase):
    def setUp(self):
        self.CM = _quiet(E._mod62, "evo_crews")
        self.C2M = _quiet(E._mod62, "evo_challenges")
        if self.CM is None or self.C2M is None:
            self.skipTest("evo_crews.py / evo_challenges.py do not load")

    def test_each_book_metric_stamps_at_its_settling_entry(self):
        c = cfg()
        entries = runs()
        stamp = {}
        for i, m in enumerate(BOOK_METRICS):
            ts = E.now_ts(T0 + 3600 + 60 * i)
            entries.append({"sig": f"note|bd|{m}", "type": "admin_money", "ts": ts, "sid": S1, "driver": NAMES[S1],
                            "money": 0, "why": "b62", "b62": {"sid": S1, "m": m}})
            entries.append({"sig": f"run|bd|after|{m}", "type": "run", "ts": E.now_ts(T0 + 3600 + 60 * i + 30),
                            "kind": "TIMEATTACK", "aid": "4499", "sid": S2, "driver": NAMES[S2], "ms": 90000 + i})
            stamp[m] = ts
        f = Facts()
        ps = f.patches(self.CM, self.C2M)
        for p in ps:
            p.start()
        try:
            r = _quiet(E.compute, entries, c, None, T0 + 86400 - 7200)
        finally:
            for p in ps:
                p.stop()
        self.assertNotIn("degraded", r)
        got = r["people"][S1]["ach"]
        for m in BOOK_METRICS:
            self.assertEqual(got.get(f"b62_{m}"), stamp[m], m)
        self.assertFalse(any(k.startswith("b62_") for k in r["people"][S2]["ach"]))
        hist = [h for h in r["people"][S1]["history"] if h["what"].startswith("B62 ") or "B62" in h["what"]]
        self.assertTrue(all(h["money"] == 0 for h in hist), hist)

    def test_catch_up_facts_stamp_at_the_next_entry(self):
        c = cfg()
        f = Facts()
        ps = f.patches(self.CM, self.C2M)
        now = T0 + 7200
        for p in ps:
            p.start()
        try:
            f.at_now.extend([(S1, "crew_goals", now), (S2, "ch_picks", now)])
            r = _quiet(E.compute, runs(), c, None, now)
            self.assertNotIn("b62_crew_goals", r["people"][S1]["ach"])      # not drained after the loop
            self.assertNotIn("b62_ch_picks", r["people"][S2]["ach"])
            f.facts, f.changed = {}, {"crews": [], "c2": []}                  # the next compute starts fresh
            f.at_now[:] = [(S1, "crew_goals", now), (S2, "ch_picks", now)]
            later = E.now_ts(now + 600)
            entries = runs() + [{"sig": "note|bd|later", "type": "admin_money", "ts": later, "sid": S1,
                                 "driver": NAMES[S1], "money": 0, "why": "b62"}]
            r2 = _quiet(E.compute, entries, c, None, now + 1200)
        finally:
            for p in ps:
                p.stop()
        self.assertEqual(r2["people"][S1]["ach"].get("b62_crew_goals"), later)
        self.assertEqual(r2["people"][S2]["ach"].get("b62_ch_picks"), later)

    @unittest.skipUnless(all(os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), _n)) for _n in ("career_journal.jsonl", "career_ledger.jsonl")), 'needs the real (private) career books')
    def test_no_burst_at_the_start_with_the_real_books(self):
        entries = []
        for n in ("career_journal.jsonl", "career_ledger.jsonl"):
            with open(os.path.join(HERE, n), encoding="utf-8") as fh:
                entries += [json.loads(x) for x in fh if x.strip()]
        raw_from = "2026-12-19 00:00:00"          # after the last fixture entry: nothing before it may count
        c = cfg()
        c["challenges"]["start"] = raw_from
        c["crews"]["v2"]["changes"][0]["from"] = raw_from
        r = _quiet(E.compute, entries, c, None, E._epoch("2026-12-21 12:00:00"))
        for p in r["people"].values():
            self.assertFalse([k for k in p["ach"] if k.startswith("b62_")])

    def test_book_badges_are_zero_while_the_parts_are_off(self):
        c = cfg(on=False)
        entries = runs() + [{"sig": "note|bd|off", "type": "admin_money", "ts": E.now_ts(T0 + 600), "sid": S1,
                             "driver": NAMES[S1], "money": 0, "why": "b62", "b62": {"sid": S1, "m": "crew_hosted"}}]
        r = _quiet(E.compute, entries, c, None, T0 + 3600)
        self.assertIsNone(r["crew_book"])
        self.assertIsNone(r["c2_book"])
        self.assertFalse([k for k in r["people"][S1]["ach"] if k.startswith("b62_")])


class TestTopUps(unittest.TestCase):
    def test_p2_top_up_sids_are_checked_at_the_paying_entry(self):
        PG = _quiet(E._mod62, "evo_progress")
        if PG is None:
            self.skipTest("evo_progress.py does not load")
        c0 = cfg(on=False)
        ranks = sorted((_int(r_[0]), str(r_[1])) for r_ in c0.get("ranks") or []
                       if isinstance(r_, (list, tuple)) and len(r_) >= 2 and _int(r_[0]) > 0)
        rank_xp = ranks[-1] if ranks else None      # the top rank: the runs' own XP never reaches it
        if rank_xp is None:
            self.skipTest("no rank in the config")
        c = cfg([{"id": "b62_rank", "name": "B62 rank", "metric": "rank", "target": rank_xp[1]}], on=False)
        c["progress"] = {"enabled": True, "realism": True, "start": FROM}
        entries = runs()
        pay_ts = E.now_ts(T0 + 1800)
        entries.append({"sig": "note|bd|topup", "type": "admin_money", "ts": pay_ts, "sid": S1, "driver": NAMES[S1],
                        "money": 0, "why": "b62"})
        real_see = PG.Fold.see

        def see(self, e, day, p):
            out = list(real_see(self, e, day, p) or [])
            if e.get("sig") == "note|bd|topup":
                out.append({"sid": S1, "what": "realism top-up (b62)", "route": "Realism", "money": 0,
                            "xp": rank_xp[0] + 10, "src": "realism", "real": {"car": 0}})
            return out

        with mock.patch.object(PG.Fold, "see", see):
            r = _quiet(E.compute, entries, c, None, T0 + 3600)
        self.assertEqual(r["people"][S1]["ach"].get("b62_rank"), pay_ts)


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


if __name__ == "__main__":
    unittest.main()
