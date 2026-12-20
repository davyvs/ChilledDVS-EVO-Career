"""EVO Career part 3 engine tests (2026-12-16): daily contracts (A), achievements (B), the 16/12 audit fixes (C) and
both features together plus the real stage journal (D). Runs against the evo_career.py NEXT TO THIS FILE.
A and B are the reference suites of the two design specs (helpers renamed so they share one module; one assertion
in A changed on purpose, see test_race_win_contract_even_past_the_race_cap). Steam IDs below are made up.
Run: python test_evo_career_part3.py [-v]"""
import datetime
import hashlib
import importlib.util
import json
import os
import random
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
# 20/12 (Roleplay FIX): the stage's own career_*.json(l) are the live snapshot since 19/12; the release tests below
# were pinned to the 16/12 stage data, kept as fixtures_20261216 (else the stage files, as before)
PINNED = (os.path.join(HERE, "fixtures_20261216") if os.path.isdir(os.path.join(HERE, "fixtures_20261216")) else HERE)
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("evo_career", os.path.join(HERE, "evo_career.py"))
ec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ec)


class TempCareer:
    """Point the module's files at a temp folder (journal, ledger, config, exports, lock) for one test."""

    def __enter__(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK = (
            os.path.join(self.tmp, n) for n in ("j.jsonl", "l.jsonl", "board.json", "private.json", "cfg.json", "lock"))
        ec._SEEN = None
        return self

    def __exit__(self, *a):
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN = self.saved


# ==================================================================== A. daily contracts (spec 2026-12-16)
KA, KB, KC = "76561190000000001", "76561190000000002", "76561190000000003"
R1, R2, R3, R4 = "TIMEATTACK:1111", "TIMEATTACK:2222", "SPRINT:3333", "TIMEATTACK:4444"


def kcfg(**over):
    c = json.loads(json.dumps(ec.DEFAULTS))
    c["contracts"].update(enabled=True, start="2026-12-01")
    c["contracts"].update(over)
    return c


KCFG = kcfg()


def krun(sid, driver, ms, ts, route=R1):
    kind, aid = route.split(":")
    return {"sig": f"{ts}|{sid}|{ms}|{aid}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid, "driver": driver, "ms": ms}


def krace(ts, players, aid="9999"):
    return {"sig": f"{ts}|R|{aid}", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
            "players": [{"sid": s, "driver": d, "pos": i + 1, "status": st} for i, (s, d, st) in enumerate(players)]}


def kdrag(sid, driver, ts):
    return {"sig": f"drag|{ts}|{driver}", "type": "drag", "ts": ts, "sid": sid, "driver": driver, "vs": ["Someone"]}


def at(ts):
    return ec._epoch(ts)


# three routes known before 2026-12-20: R1 bests 60.000 (Alice) / 65.000 (Bob), R2 90.500 (Alice),
# R3 100.000 / 140.000 / 150.000 (Alice, Bob, Carl)
HIST = [krun(KA, "Alice", 60000, "2026-12-19 10:00:00", R1), krun(KB, "Bob", 65000, "2026-12-19 10:01:00", R1),
        krun(KA, "Alice", 90500, "2026-12-19 10:02:00", R2),
        krun(KA, "Alice", 100000, "2026-12-19 10:03:00", R3), krun(KB, "Bob", 140000, "2026-12-19 10:04:00", R3),
        krun(KC, "Carl", 150000, "2026-12-19 10:05:00", R3)]
BEST = {R1: {KA: 60000, KB: 65000}, R2: {KA: 90500}, R3: {KA: 100000, KB: 140000, KC: 150000}}
LAST = {R1: "2026-12-19", R2: "2026-12-19", R3: "2026-12-19"}
GOLDEN = {   # (type, route_key, target_ms, count) per slot: pins the pick so a refactor cannot reshuffle past days
    "2026-12-20": [("finish_route", R2, None, None), ("beat_time", R1, 66000, None), ("race_win", None, None, None)],
    "2026-12-21": [("finish_route", R1, None, None), ("beat_time", R3, 125000, None), ("drag_win", None, None, None)],
    "2026-12-22": [("finish_route", R2, None, None), ("beat_time", R3, 125000, None), ("routes_count", None, None, 3)],
}


def shape(items):
    return [(k["type"], k["route_key"], k["target_ms"], k["count"]) for k in items]


def items(entries, ts, c=KCFG):
    return ec.compute(entries, c, now=at(ts))["contracts"]["items"]


def person(entries, name, ts, c=KCFG):
    r = ec.compute(entries, c, now=at(ts))
    return next(p for p in r["people"].values() if p["driver"] == name)


class ContractPickTest(unittest.TestCase):
    def test_golden_pick_per_day(self):
        for day, want in GOLDEN.items():
            self.assertEqual(shape(ec.day_contracts(day, BEST, LAST, KCFG)), want, day)
            self.assertEqual(shape(items(HIST, day + " 12:00:00")), want, day)
        k = items(HIST, "2026-12-20 12:00:00")
        self.assertEqual([x["title"] for x in k], ["Finish Time Attack #2222", "Finish Time Attack #1111 in 1:06 or faster",
                                                   "Win a race against another player"])
        self.assertEqual([(x["money"], x["xp"], x["tag"]) for x in k], [(250, 10, "Route"), (400, 15, "Time"), (500, 20, "Race")])

    def test_same_contracts_all_day_even_when_a_new_route_shows_up(self):
        morning = shape(items(HIST, "2026-12-20 00:00:30"))
        day = HIST + [krun(KA, "Alice", 70000, "2026-12-20 10:00:00", R4), krun(KB, "Bob", 50000, "2026-12-20 11:00:00", R1)]
        self.assertEqual(shape(items(day, "2026-12-20 23:59:59")), morning)
        self.assertNotIn(R4, [k["route_key"] for k in items(day, "2026-12-20 23:59:59")])
        later = [(datetime.date(2026, 12, 21) + datetime.timedelta(days=i)).isoformat() for i in range(30)]
        picked = [k["route_key"] for d in later for k in items(day, d + " 12:00:00")]
        self.assertIn(R4, picked)                                    # known from the next day on

    def test_before_start_or_disabled_nothing(self):
        self.assertEqual(items(HIST, "2026-12-20 12:00:00", kcfg(start="2026-12-21")), [])
        off = json.loads(json.dumps(ec.DEFAULTS))
        self.assertEqual(items(HIST, "2026-12-20 12:00:00", off), [])
        day = HIST + [krun(KB, "Bob", 95000, "2026-12-20 10:00:00", R2)]
        self.assertEqual(person(day, "Bob", "2026-12-20 12:00:00", off)["money"],
                         person(day, "Bob", "2026-12-20 12:00:00")["money"] - 250)

    def test_degrades_with_few_routes(self):
        d = "2026-12-20"
        self.assertEqual(shape(ec.day_contracts(d, {}, {}, KCFG)),
                         [("drag_win", None, None, None), ("race_win", None, None, None)])
        self.assertEqual(shape(ec.day_contracts(d, {R1: BEST[R1]}, LAST, KCFG)),
                         [("finish_route", R1, None, None), ("beat_time", R1, 66000, None), ("race_win", None, None, None)])
        self.assertEqual(shape(ec.day_contracts(d, {R1: BEST[R1], R2: BEST[R2]}, LAST, KCFG)),
                         [("finish_route", R2, None, None), ("beat_time", R1, 66000, None), ("race_win", None, None, None)])
        self.assertEqual(len(ec.day_contracts(d, BEST, LAST, kcfg(per_day=2))), 2)
        tour = kcfg(types={"race_win": {"weight": 0}, "drag_win": {"weight": 0}})
        self.assertEqual(ec.day_contracts(d, {R1: BEST[R1], R2: BEST[R2]}, LAST, tour)[2]["count"], 2)

    def test_beat_target(self):
        def target(bests):
            return ec.day_contracts("2026-12-20", {R1: dict(enumerate(bests))}, LAST, KCFG)[1]["target_ms"]
        self.assertEqual(target([101630]), 112000)                 # record + 10 %, up to the whole second
        self.assertEqual(target([100000, 105000, 140000]), 110000)  # median faster than record + 10 %: + 10 % wins
        self.assertEqual(target([100000, 115000, 140000]), 115000)  # median slower: the median
        self.assertEqual(target([100000, 140000, 150000]), 125000)  # never more than record + 25 %
        faster = HIST + [krun(KA, "Alice", 50000, "2026-12-20 08:00:00", R1)]   # today's record does not move today's target
        self.assertEqual(items(faster, "2026-12-20 12:00:00")[1]["target_ms"], 66000)

    def test_window_exclude_and_weights(self):
        d = "2026-12-20"
        old = {**LAST, R2: "2026-10-01"}
        self.assertEqual(shape(ec.day_contracts(d, BEST, old, KCFG))[:2], [("finish_route", R1, None, None), ("beat_time", R3, 125000, None)])
        self.assertNotIn(R2, [k["route_key"] for k in ec.day_contracts(d, BEST, LAST, kcfg(exclude_routes=["2222"]))])
        allold = {r: "2026-01-01" for r in BEST}                   # nothing in the window: all known routes again
        self.assertEqual(shape(ec.day_contracts(d, BEST, allold, KCFG)), GOLDEN[d])


class ContractPayTest(unittest.TestCase):
    def base(self, name, ts="2026-12-20 23:00:00", entries=HIST, c=KCFG):
        return person(entries, name, ts, c)

    def test_finish_contract_pays_once(self):
        day = HIST + [krun(KB, "Bob", 95000, "2026-12-20 10:00:00", R2), krun(KB, "Bob", 94000, "2026-12-20 10:10:00", R2)]
        b0, b = self.base("Bob"), person(day, "Bob", "2026-12-20 23:00:00")
        self.assertEqual(b["money"] - b0["money"], (400 + 250 + 250) + (400 + 150))
        self.assertEqual(b["xp"] - b0["xp"], (10 + 10 + 10) + (10 + 5))
        self.assertEqual(b["contracts"], 1)
        rows = [h for h in b["history"] if h["what"].startswith("daily contract")]
        self.assertEqual([(h["what"], h["route"], h["money"]) for h in rows],
                         [("daily contract: Finish Time Attack #2222", "Time Attack #2222", 250)])
        nxt = day + [krun(KB, "Bob", 64000, "2026-12-21 09:00:00", R1)]      # 21st: finish R1 is a new contract
        self.assertEqual(person(nxt, "Bob", "2026-12-21 23:00:00")["contracts"], 2)

    def test_beat_time_only_at_or_under_target(self):
        day = HIST + [krun(KB, "Bob", 67000, "2026-12-20 10:00:00"), krun(KB, "Bob", 66000, "2026-12-20 10:05:00"),
                      krun(KB, "Bob", 65500, "2026-12-20 10:10:00")]
        b0, b = self.base("Bob"), person(day, "Bob", "2026-12-20 23:00:00")
        self.assertEqual(b["money"] - b0["money"], 3 * 400 + 400)
        self.assertEqual(b["contracts"], 1)

    def test_routes_count_counts_routes_new_today(self):
        day = HIST + [krun(KC, "Carl", 70000, "2026-12-22 10:00:00", R1), krun(KC, "Carl", 99000, "2026-12-22 10:10:00", R2),
                      krun(KC, "Carl", 80000, "2026-12-22 10:20:00", R4)]
        c = person(day, "Carl", "2026-12-22 23:00:00")
        self.assertEqual(c["contracts"], 2)                         # finish R2 + three different routes
        what = [h["what"] for h in c["history"] if h["what"].startswith("daily contract")]
        self.assertEqual(what, ["daily contract: Finish Time Attack #2222", "daily contract: Finish 3 different routes"])
        two = HIST + [krun(KC, "Carl", 70000, "2026-12-22 10:00:00", R1), krun(KC, "Carl", 71000, "2026-12-22 10:05:00", R1)]
        self.assertEqual(person(two, "Carl", "2026-12-22 23:00:00")["contracts"], 0)

    def test_race_win_contract_even_past_the_race_cap(self):
        races = [krace(f"2026-12-20 21:{i:02d}:00", [(KA, "Alice", "finished"), (KB, "Bob", "finished")]) for i in range(3)]
        a0, a = self.base("Alice"), person(HIST + races, "Alice", "2026-12-20 23:00:00")
        self.assertEqual(a["money"] - a0["money"], 3 * 500 + 500)
        self.assertEqual((a["contracts"], person(HIST + races, "Bob", "2026-12-20 23:00:00")["contracts"]), (1, 0))
        capped = kcfg(races_paid_per_day=0)
        capped["races_paid_per_day"] = 0
        a = person(HIST + races, "Alice", "2026-12-20 23:00:00", capped)
        self.assertEqual(a["money"] - self.base("Alice", c=capped)["money"], 500)
        # 16/12 fix economy-5: race pay, wins and the race contract need race_min_finishers (2) drivers to finish,
        # so a second account that starts and quits cannot hand out "win a race" (the spec's DNF case changed here)
        dnf = HIST + [krace("2026-12-20 21:00:00", [(KB, "Bob", "finished"), (KA, "Alice", "dnf")])]
        self.assertEqual(person(dnf, "Bob", "2026-12-20 23:00:00")["contracts"], 0)
        dnf3 = HIST + [krace("2026-12-20 21:00:00", [(KB, "Bob", "finished"), (KC, "Carl", "finished"), (KA, "Alice", "dnf")])]
        self.assertEqual(person(dnf3, "Bob", "2026-12-20 23:00:00")["contracts"], 1)
        old = dict(KCFG, race_min_finishers=1)
        self.assertEqual(person(dnf, "Bob", "2026-12-20 23:00:00", old)["contracts"], 1)

    def test_drag_win_contract_even_past_the_drag_cap(self):
        drags = [kdrag(KA, "Alice", f"2026-12-21 20:0{i}:00") for i in range(6)]
        a0, a = self.base("Alice", "2026-12-21 23:00:00"), person(HIST + drags, "Alice", "2026-12-21 23:00:00")
        self.assertEqual(a["money"] - a0["money"], 5 * 150 + 300)
        self.assertEqual(a["contracts"], 1)

    def test_midnight_boundary(self):
        day = HIST + [krun(KB, "Bob", 95000, "2026-12-20 23:59:59", R2), krun(KB, "Bob", 64000, "2026-12-21 00:00:00", R1)]
        b = person(day, "Bob", "2026-12-21 12:00:00")
        rows = [(h["at"], h["what"]) for h in b["history"] if h["what"].startswith("daily contract")]
        self.assertEqual(rows, [("2026-12-20 23:59:59", "daily contract: Finish Time Attack #2222"),
                                ("2026-12-21 00:00:00", "daily contract: Finish Time Attack #1111")])

    def test_changes_apply_forward_only(self):
        c = kcfg(changes=[{"from": "2026-12-21", "types": {"finish_route": {"money": 999}}}])
        self.assertEqual(items(HIST, "2026-12-20 12:00:00", c)[0]["money"], 250)
        self.assertEqual(items(HIST, "2026-12-21 12:00:00", c)[0]["money"], 999)
        self.assertEqual(shape(items(HIST, "2026-12-21 12:00:00", c)), GOLDEN["2026-12-21"])

    def test_order_and_duplicates_do_not_matter(self):
        day = HIST + [krun(KB, "Bob", 95000, "2026-12-20 10:00:00", R2), kdrag(KA, "Alice", "2026-12-21 20:00:00"),
                      krace("2026-12-20 21:00:00", [(KA, "Alice", "finished"), (KB, "Bob", "finished")])]
        mixed = day + [dict(e) for e in day[:4]]
        random.Random(7).shuffle(mixed)
        r1, r2 = ec.compute(day, KCFG, now=at("2026-12-21 23:00:00")), ec.compute(mixed, KCFG, now=at("2026-12-21 23:00:00"))
        self.assertEqual([(d["driver"], d["money"], d["xp"], d["contracts"]) for d in r1["drivers"]],
                         [(d["driver"], d["money"], d["xp"], d["contracts"]) for d in r2["drivers"]])


class ContractExportTest(unittest.TestCase):
    def test_public_and_private_exports(self):
        day = HIST + [krun(KB, "Bob", 95000, "2026-12-22 10:00:00", R2), krun(KB, "Bob", 64000, "2026-12-22 10:05:00", R1)]
        r = ec.compute(day, KCFG, now=at("2026-12-22 12:00:00"))
        pub = ec.export_doc(r, KCFG)["contracts"]
        self.assertEqual((pub["date"], pub["ends_epoch"]),
                         ("2026-12-22", int(datetime.datetime(2026, 12, 23).timestamp())))
        self.assertEqual([(k["type"], k["done_total"], [d["driver"] for d in k["done"]]) for k in pub["items"]],
                         [("finish_route", 1, ["Bob"]), ("beat_time", 0, []), ("routes_count", 0, [])])
        self.assertEqual(sorted(pub["items"][0]), ["count", "done", "done_total", "money", "route", "slot", "tag",
                                                   "target_ms", "title", "type", "xp"])
        self.assertEqual(next(d for d in ec.export_doc(r, KCFG)["drivers"] if d["driver"] == "Bob")["contracts"], 1)
        priv = ec.private_doc(r, KCFG)["players"][ec.private_key(KB)]["contracts"]
        self.assertEqual([(k["done"], k["progress"], k["goal"]) for k in priv["items"]], [(True, 1, 1), (False, 0, 1), (False, 2, 3)])
        self.assertEqual((priv["items"][1]["best_today_ms"], priv["items"][1]["my_best_ms"], priv["items"][1]["target_ms"]),
                         (None, 140000, 125000))
        self.assertEqual((priv["items"][0]["at"], priv["done_today"], priv["earned_today"], priv["total"]),
                         ("2026-12-22 10:00:00", 1, 250, 1))
        for doc in (ec.export_doc(r, KCFG), ec.private_doc(r, KCFG)):
            self.assertNotIn("7656", json.dumps(doc))
            self.assertNotIn("route_key", json.dumps(doc))


class ContractLiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK = (
            os.path.join(self.tmp, n) for n in ("j.jsonl", "l.jsonl", "board.json", "private.json", "cfg.json", "lock"))
        ec._SEEN = None

    def tearDown(self):
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN = self.saved

    def test_first_update_after_midnight_recomputes(self):
        ec.update([krun(KA, "Alice", 60000, "2026-12-20 20:00:00")], log=lambda m: None)
        self.assertFalse(ec.contracts_stale())
        with open(ec.EXPORT, encoding="utf-8") as f:
            doc = json.load(f)
        doc["contracts"]["date"] = "2000-01-01"                     # yesterday's export
        with open(ec.EXPORT, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        self.assertTrue(ec.contracts_stale())
        ec.update([], log=lambda m: None)
        with open(ec.EXPORT, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["contracts"]["date"], ec.local_day())
        self.assertFalse(ec.contracts_stale())


# ==================================================================== B. achievements (spec 2026-12-16)
SA, SB, SC, SD = "76561190000000011", "76561190000000022", "76561190000000033", "76561190000000044"
AOFF = json.loads(json.dumps(ec.DEFAULTS))
ACFG = json.loads(json.dumps(ec.DEFAULTS))
ACFG["achievements"]["enabled"] = True
T0 = ec._epoch("2026-12-20 20:00:00")
_n = [0]


def arun(sid, driver, ms, ts, aid="1111", kind="TIMEATTACK"):
    _n[0] += 1
    return {"sig": f"{ts}|{sid}|{ms}|{aid}|{_n[0]}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid,
            "driver": driver, "ms": ms}


def arace(ts, players, aid="9999"):
    _n[0] += 1
    return {"sig": f"{ts}|R|{aid}|{_n[0]}", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
            "players": [{"sid": s, "driver": d, "pos": i + 1, "status": st} for i, (s, d, st) in enumerate(players)]}


def adrag(sid, driver, ts, vs="Bob"):
    _n[0] += 1
    return {"sig": f"drag|{ts}|{_n[0]}", "type": "drag", "ts": ts, "sid": sid, "driver": driver, "vs": [vs]}


def routes(sid, name, n, start="2026-12-20 10:00:00", ms=60000):
    base = ec._epoch(start)
    return [arun(sid, name, ms, ec.now_ts(base + i * 60), aid=f"r{i}") for i in range(n)]


def acfg(**over):
    c = json.loads(json.dumps(ACFG))
    c.update(over)
    return c


def only(*ids, c=None, **over):
    """ACFG with just these default achievements (keeps sums in tests readable)."""
    c = json.loads(json.dumps(c or ACFG))
    c["achievements"]["list"] = [a for a in c["achievements"]["list"] if a["id"] in ids]
    for k, v in over.items():
        for a in c["achievements"]["list"]:
            if a["id"] == k:
                a.update(v)
    return c


class Career:
    def __init__(self, entries, c=ACFG, now=T0):
        self.entries, self.c, self.now = list(entries), c, now

    def result(self, now=None):
        return ec.compute(self.entries, self.c, now=now or self.now)

    def act(self, sid, action, params, now=None):
        entry, _ = ec.check_action(self.result(now), self.c, sid, action, params, now or self.now)
        self.entries.append(entry)
        return entry

    def p(self, sid, now=None):
        return self.result(now)["people"][sid]


class AchDefsTest(unittest.TestCase):
    def test_off_by_default_changes_nothing(self):
        ev = routes(SA, "Alice", 5)
        r = ec.compute(ev, AOFF)
        self.assertEqual((r["people"][SA]["ach"], r["drivers"][0]["money"], r["drivers"][0]["badges"]), ({}, 5 * 650, 0))
        self.assertNotIn("achievements", ec.export_doc(r, AOFF))
        self.assertEqual(ec.private_doc(r, AOFF)["players"][ec.private_key(SA)]["achievements"], [])

    def test_defaults_are_valid_and_ordered(self):
        d = ec.ach_defs(ACFG)
        self.assertEqual(len(d), 25)
        self.assertEqual(len({a["id"] for a in d}), 25)
        self.assertEqual([a["order"] for a in d], sorted(a["order"] for a in d))
        t = {a["id"]: a["target"] for a in d}
        self.assertEqual((t["routes_all"], t["garage_classes"], t["rank_local"], t["rank_legend"]), (17, 5, 300, 6000))
        self.assertEqual(sum(a["money"] for a in d), 107500)
        self.assertEqual(sum(a["xp"] for a in d), 575)

    def test_bad_rows_are_skipped(self):
        c = acfg(achievements={"enabled": True, "list": [
            {"id": "ok", "metric": "routes", "target": 2, "money": 10},
            {"id": "ok", "metric": "routes", "target": 3},             # repeated id
            {"id": "Bad Id", "metric": "routes", "target": 1},
            {"id": "nometric", "metric": "car_model", "target": 1},     # EVO does not log the car: no such metric
            {"id": "norank", "metric": "rank", "target": "Space Cadet"},
            {"id": "zero", "metric": "wins", "target": 0},
            {"id": "neg", "metric": "wins", "target": 1, "money": -50, "xp": "x"},
            "junk"]})
        d = ec.ach_defs(c)
        self.assertEqual([a["id"] for a in d], ["ok", "neg"])
        self.assertEqual((d[1]["money"], d[1]["xp"], d[0]["name"]), (0, 0, "ok"))
        self.assertEqual(ec.ach_defs(acfg(achievements="yes")), [])


class AchAwardTest(unittest.TestCase):
    def test_first_finish_once_with_the_entry_timestamp(self):
        c = only("first_route")
        ev = [arun(SA, "Alice", 60000, "2026-12-20 20:00:00"), arun(SA, "Alice", 59000, "2026-12-20 20:05:00")]
        r = ec.compute(ev, c)
        a = r["people"][SA]
        self.assertEqual(a["ach"], {"first_route": "2026-12-20 20:00:00"})
        self.assertEqual((a["money"], a["xp"]), (650 + 500 + 400 + 150, 20 + 10 + 15))
        self.assertEqual([h["what"] for h in a["history"]], ["finish + new route", "achievement: First Finish", "finish + personal best"])
        self.assertEqual(a["history"][1]["route"], "Achievement")
        self.assertEqual([x["what"] for x in r["recent"]][-1], "finish + new route")      # newest first
        self.assertIn("achievement: First Finish", [x["what"] for x in r["recent"]])

    def test_pure_and_idempotent(self):
        ev = routes(SA, "Alice", 6) + routes(SB, "Bob", 2, ms=50000) + [arace("2026-12-20 21:00:00", [(SA, "Alice", "finished"), (SB, "Bob", "dnf")])]
        r1 = ec.compute(ev, ACFG)
        shuffled = ev[:] + [dict(ev[0])]          # same entries in another order, plus a duplicate signature
        random.Random(5).shuffle(shuffled)
        r2 = ec.compute(shuffled, ACFG)
        for s in (SA, SB):
            self.assertEqual(r1["people"][s]["ach"], r2["people"][s]["ach"])
            self.assertEqual(r1["people"][s]["money"], r2["people"][s]["money"])
        self.assertEqual(ec.compute(ev, ACFG)["people"][SA]["ach"], r1["people"][SA]["ach"])

    def test_routes_progress_then_earned_on_the_5th(self):
        c = only("routes_5")
        ev = routes(SA, "Alice", 3)
        r = ec.compute(ev, c)
        row = ec.ach_rows(r, SA)[0]
        self.assertEqual(row, {"id": "routes_5", "earned": None, "progress": 3})
        ev += routes(SA, "Alice", 5)[3:]
        r = ec.compute(ev, c)
        self.assertEqual(r["people"][SA]["ach"], {"routes_5": ev[-1]["ts"]})
        self.assertEqual(ec.ach_rows(r, SA)[0]["progress"], 5)

    def test_every_route_follows_routes_total(self):
        c = only("routes_all", c=acfg(routes_total=3))
        self.assertEqual(ec.compute(routes(SA, "Alice", 2), c)["people"][SA]["ach"], {})
        self.assertIn("routes_all", ec.compute(routes(SA, "Alice", 3), c)["people"][SA]["ach"])

    def test_personal_bests(self):
        c = only("pbs_10")
        ev = [arun(SA, "Alice", 60000 - i, f"2026-12-20 20:{i:02d}:00") for i in range(11)]
        self.assertEqual(ec.compute(ev[:10], c)["people"][SA]["ach"], {})
        self.assertEqual(ec.compute(ev, c)["people"][SA]["ach"], {"pbs_10": "2026-12-20 20:10:00"})

    def test_record_taken_and_records_held(self):
        c = only("record_1", "records_held_3")
        ev = routes(SA, "Alice", 3, ms=60000)                                      # alone: holds nothing over anyone
        self.assertEqual(ec.compute(ev, c)["people"][SA]["ach"], {})
        ev += routes(SB, "Bob", 3, start="2026-12-20 11:00:00", ms=70000)          # Bob slower on all 3
        r = ec.compute(ev, c)
        self.assertEqual(r["people"][SA]["ach"], {"records_held_3": ev[-1]["ts"]})  # stamped with Bob's run
        self.assertEqual(r["people"][SB]["ach"], {})
        ev.append(arun(SB, "Bob", 50000, "2026-12-20 12:00:00", aid="r0"))          # Bob takes one: Alice keeps her badge
        r = ec.compute(ev, c)
        self.assertEqual(r["people"][SB]["ach"], {"record_1": "2026-12-20 12:00:00"})
        self.assertIn("records_held_3", r["people"][SA]["ach"])
        self.assertEqual(r["ach_value"](SA, ec.ach_defs(c)[1]), 2)

    def test_tie_is_not_a_record(self):
        c = only("records_held_3", records_held_3={"target": 1})
        r = ec.compute([arun(SA, "Alice", 60000, "2026-12-20 10:00:00"), arun(SB, "Bob", 60000, "2026-12-20 10:01:00")], c)
        self.assertEqual((r["people"][SA]["ach"], r["people"][SB]["ach"]), ({}, {}))


class AchRaceTest(unittest.TestCase):
    def test_finish_win_and_beat_the_pack(self):
        c = only("race_finish_1", "race_win_1", "race_beat_3")
        r = ec.compute([arace("2026-12-20 21:00:00", [(SA, "Alice", "finished"), (SB, "Bob", "finished"), (SC, "Carl", "dnf")])], c)
        self.assertEqual(set(r["people"][SA]["ach"]), {"race_finish_1", "race_win_1"})
        self.assertEqual(set(r["people"][SB]["ach"]), {"race_finish_1"})
        self.assertEqual(r["people"][SC]["ach"], {})
        four = arace("2026-12-20 22:00:00", [(SB, "Bob", "finished"), (SA, "Alice", "finished"), (SC, "Carl", "dnf"), (SD, "Dan", "dnf")])
        r = ec.compute([four], c)
        self.assertEqual(set(r["people"][SB]["ach"]), {"race_finish_1", "race_win_1", "race_beat_3"})

    def test_counts_go_on_past_the_daily_pay_cap(self):
        c = only("race_win_10", race_win_10={"target": 11})
        ev = [arace(f"2026-12-20 21:{i:02d}:00", [(SA, "Alice", "finished"), (SB, "Bob", "finished")]) for i in range(12)]
        self.assertEqual(ec.compute(ev, c)["people"][SA]["ach"], {"race_win_10": "2026-12-20 21:10:00"})

    def test_drag_wins(self):
        c = only("drag_1", "drag_25", drag_25={"target": 7})
        ev = [adrag(SA, "Alice", f"2026-12-20 20:0{i}:00") for i in range(7)]   # 5 paid, all 7 count
        a = ec.compute(ev, c)["people"][SA]
        self.assertEqual(a["ach"], {"drag_1": "2026-12-20 20:00:00", "drag_25": "2026-12-20 20:06:00"})
        self.assertEqual(a["money"], 5 * 150 + 500 + 3000)

    def test_bet_won(self):
        c = only("bet_won_1")
        k = Career(routes(SA, "Alice", 4) + routes(SB, "Bob", 4, start="2026-12-20 11:00:00"), c)
        k.act(SA, "bet_offer", {"to": "Bob", "stake": 1000})
        bet = next(iter(k.result()["bets"]))
        k.now = T0 + 60
        k.act(SB, "bet_accept", {"bet": bet})
        k.entries.append(arace(ec.now_ts(T0 + 600), [(SB, "Bob", "finished"), (SA, "Alice", "finished")]))
        r = k.result(T0 + 700)
        self.assertEqual(r["people"][SB]["ach"], {"bet_won_1": ec.now_ts(T0 + 600)})
        self.assertEqual(r["people"][SA]["ach"], {})


class AchGarageRankDaysTest(unittest.TestCase):
    def test_starter_and_garage_at_the_same_time(self):
        c = only("garage_1", "garage_5", "garage_classes")
        k = Career(routes(SA, "Alice", 17), c)                          # 11,050
        e = k.act(SA, "starter_car", {"car": "ks_alpine_a290_b"})
        self.assertEqual(k.p(SA)["ach"], {"garage_1": e["ts"]})
        self.assertEqual(k.p(SA)["money"], 17 * 650 + 500)
        k.act(SA, "buy_car", {"car": "ks_mazda_rx7_fd"})
        k.act(SA, "sell_car", {"car": "ks_mazda_rx7_fd"})               # never 5 at once
        for car in ("ks_toyota_ae86_sprinter_trueno",):
            k.act(SA, "buy_car", {"car": car})
        self.assertNotIn("garage_5", k.p(SA)["ach"])
        rows = {x["id"]: x for x in ec.ach_rows(k.result(), SA)}
        self.assertEqual(rows["garage_5"]["progress"], 2)
        self.assertEqual(rows["garage_classes"], {"id": "garage_classes", "earned": None, "progress": None})

    def test_rank_bonus_xp_can_complete_a_rank(self):
        c = only("first_route", "rank_local", c=acfg(ranks=[[0, "Tourist"], [30, "Local"]]))
        a = ec.compute([arun(SA, "Alice", 60000, "2026-12-20 20:00:00")], c)["people"][SA]
        self.assertEqual(a["ach"], {"first_route": "2026-12-20 20:00:00", "rank_local": "2026-12-20 20:00:00"})
        self.assertEqual((a["xp"], a["money"]), (30, 650 + 500 + 1000))

    def test_days_count_distinct_dates_from_runs_and_races(self):
        c = only("days_3")
        ev = [arun(SA, "Alice", 60000, "2026-12-20 10:00:00"), arun(SA, "Alice", 59000, "2026-12-20 23:59:00"),
              adrag(SA, "Alice", "2026-12-21 10:00:00"),                                       # drag does not count
              arace("2026-12-22 10:00:00", [(SA, "Alice", "dnf"), (SB, "Bob", "finished")])]   # a DNF race does
        self.assertEqual(ec.compute(ev, c)["people"][SA]["ach"], {})
        ev.append(arun(SA, "Alice", 59000, "2026-12-23 00:00:01"))
        self.assertEqual(ec.compute(ev, c)["people"][SA]["ach"], {"days_3": "2026-12-23 00:00:01"})

    def test_clean_week(self):
        c = only("clean_week")
        days = [f"2026-12-{d:02d} 20:00:00" for d in range(1, 12)]
        ev = [arun(SA, "Alice", 60000 - i, ts) for i, ts in enumerate(days[:7])]
        self.assertEqual(ec.compute(ev, c)["people"][SA]["ach"], {"clean_week": days[6]})
        broken = [arun(SA, "Alice", 60000 - i, ts) for i, ts in enumerate(days)]
        broken.append(arace("2026-12-04 21:00:00", [(SB, "Bob", "finished"), (SA, "Alice", "dnf")]))   # DNF on day 4
        r = ec.compute(broken, c)
        self.assertEqual(r["people"][SA]["ach"], {"clean_week": days[10]})                          # days 5..11
        gap = [arun(SA, "Alice", 60000 - i, ts) for i, ts in enumerate(days) if i != 3]
        self.assertEqual(ec.compute(gap, c)["people"][SA]["ach"], {"clean_week": days[10]})

    def test_streak_progress_shows_zero_once_broken_but_awards_ignore_the_clock(self):
        c = only("clean_week", "days_3")
        ev = [arun(SA, "Alice", 60000 - i, f"2026-12-0{d} 20:00:00") for i, d in enumerate((1, 2, 3))]
        on = ec.compute(ev, c, now=ec._epoch("2026-12-04 12:00:00"))
        late = ec.compute(ev, c, now=ec._epoch("2026-12-09 12:00:00"))
        self.assertEqual(on["ach_value"](SA, ec.ach_defs(c)[1]), 3)
        self.assertEqual(late["ach_value"](SA, ec.ach_defs(c)[1]), 0)
        self.assertEqual(on["people"][SA]["ach"], late["people"][SA]["ach"])

    def test_bonus_money_is_spendable(self):
        c = only("first_route")
        k = Career(routes(SA, "Alice", 3), c)                     # 1,950 + 500
        k.act(SA, "plate", {"text": "DVS 1"})                     # 2,000: only possible with the bonus
        with self.assertRaises(ValueError):
            Career(routes(SA, "Alice", 3), AOFF).act(SA, "plate", {"text": "DVS 1"})


class AchExportTest(unittest.TestCase):
    def setUp(self):
        ev = routes(SA, "Alice", 6) + routes(SB, "Bob", 1, start="2026-12-20 11:00:00")
        ev.append(arace("2026-12-20 21:00:00", [(SA, "Alice", "finished"), (SB, "Bob", "finished"), (SC, "Carl", "finished"),
                                               (SD, "Dan", "dnf")]))
        self.r = ec.compute(ev, ACFG)

    def test_public_catalog_badges_and_no_ids(self):
        doc = ec.export_doc(self.r, ACFG)
        cat = {a["id"]: a for a in doc["achievements"]}
        self.assertEqual(doc["achievements_total"], 25)
        self.assertEqual(cat["first_route"]["earned_by"], 2)          # Carl and Dan only raced (no run entry here)
        self.assertEqual(cat["race_beat_3"]["desc"], "")               # hidden, earned by Alice: name shown, no condition
        self.assertNotIn("clean_week", cat)
        self.assertEqual(doc["achievements_hidden"], 3)
        alice = next(d for d in doc["drivers"] if d["driver"] == "Alice")
        self.assertEqual(alice["badges"], len(self.r["people"][SA]["ach"]))
        self.assertEqual(alice["badge_latest"][0], "Beat the Pack")
        self.assertLessEqual(len(alice["badge_latest"]), 3)
        self.assertNotIn("7656", json.dumps(doc))

    def test_private_rows_and_catalog(self):
        doc = ec.private_doc(self.r, ACFG)
        cat = {a["id"]: a for a in doc["shop"]["achievements"]}
        self.assertEqual(len(cat), 25)
        self.assertEqual((cat["routes_10"]["target"], cat["routes_10"]["unit"], cat["rank_local"]["unit"]), (10, "routes", "XP"))
        self.assertEqual(cat["clean_week"], {"id": "clean_week", "group": "Loyalty", "money": 5000, "xp": 50, "hidden": True,
                                             "name": "", "desc": "", "target": None, "unit": ""})
        me = doc["players"][ec.private_key(SA)]
        rows = {x["id"]: x for x in me["achievements"]}
        self.assertEqual([x["id"] for x in me["achievements"]], list(cat))           # same order as the catalog
        self.assertEqual((rows["routes_5"]["earned"] is not None, rows["routes_5"]["progress"]), (True, 5))
        self.assertEqual(rows["routes_10"], {"id": "routes_10", "earned": None, "progress": 6})
        self.assertEqual(rows["clean_week"], {"id": "clean_week", "earned": None, "progress": None})
        self.assertEqual((rows["race_beat_3"]["name"], rows["race_beat_3"]["desc"][:3]), ("Beat the Pack", "Win"))
        self.assertEqual(me["badges"], len(self.r["people"][SA]["ach"]))
        bob = {x["id"]: x for x in doc["players"][ec.private_key(SB)]["achievements"]}
        self.assertNotIn("name", bob["race_beat_3"])                                   # not his: stays hidden
        self.assertNotIn("7656", json.dumps(doc))

    def test_recompute_writes_both_files(self):
        tmp = tempfile.mkdtemp()
        old = ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK = (os.path.join(tmp, n) for n in ("j", "l", "e", "p", "c", "k"))
        ec._SEEN = None
        try:
            with open(ec.CONFIG, "w", encoding="utf-8") as f:
                json.dump({"achievements": {"enabled": True}}, f)           # the go-live switch: default list
            ec.update([arun(SA, "Alice", 60000, "2026-12-20 10:00:00")], log=lambda m: None)
            with open(ec.EXPORT, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["drivers"][0]["badge_latest"], ["First Finish"])
            with open(ec.PRIVATE, encoding="utf-8") as f:
                rows = json.load(f)["players"][ec.private_key(SA)]["achievements"]
            self.assertEqual(rows[0]["earned"], "2026-12-20 10:00:00")
        finally:
            ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN = old


# ==================================================================== C. the 16/12 audit fixes
FA, FB, FC, FD = "76561190000000101", "76561190000000102", "76561190000000103", "76561190000000104"
FCFG = json.loads(json.dumps(ec.DEFAULTS))
FT0 = ec._epoch("2026-12-20 20:00:00")


def fat(sec):
    return ec.now_ts(FT0 + sec)


def frun(sid, driver, ms, ts, aid="1111", kind="TIMEATTACK"):
    return {"sig": f"{ts}|{sid}|{ms}|{aid}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid, "driver": driver, "ms": ms}


def frace(ts, players, aid="9999", opened=None, seen=None, start=None):
    """A race like the Tracker writes it: sig begins with the lobby-open time, ts = the last finisher's line."""
    e = {"sig": f"{opened or ts}.000|R|{aid}|37", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
         "players": [{"sid": s, "driver": d, "pos": i + 1, "status": st} for i, (s, d, st) in enumerate(players)]}
    if seen:
        e["seen"] = seen
    if start:
        e["start"] = start
    return e


def frich(sid, name, n, start="2026-12-20 10:00:00"):
    """n first finishes on different routes: 650 each."""
    base = ec._epoch(start)
    return [frun(sid, name, 60000, ec.now_ts(base + i), aid=f"f{sid[-3:]}{i}") for i in range(n)]


class FCareer:
    """Entries + a clock; act() validates like the relay and appends."""

    def __init__(self, entries, c=FCFG, now=FT0):
        self.entries, self.c, self.now = list(entries), c, now

    def result(self, now=None):
        return ec.compute(self.entries, self.c, now=now or self.now)

    def act(self, sid, action, params, now=None):
        entry, msg = ec.check_action(self.result(now), self.c, sid, action, params, now or self.now)
        self.entries.append(entry)
        return entry

    def p(self, sid, now=None):
        return self.result(now)["people"][sid]

    def bet(self):
        return [b for b in self.result()["bets"].values()][-1]["id"]


class FixBetRaceTimingTest(unittest.TestCase):
    """economy-1 / correctness-1: a bet is decided only by a race that STARTED after the accept."""

    def setUp(self):
        self.k = FCareer(frich(FA, "Alice", 4) + frich(FB, "Bob", 4))          # 2,600 each
        self.k.act(FA, "bet_offer", {"to": "Bob", "stake": 1000})
        self.bet = self.k.bet()
        self.k.now = FT0 + 300
        self.k.act(FB, "bet_accept", {"bet": self.bet})

    def test_race_that_started_before_the_accept_does_not_decide(self):
        self.k.entries.append(frace(fat(600), [(FB, "Bob", "finished"), (FA, "Alice", "finished")], opened=fat(100)))
        r = self.k.result(FT0 + 700)
        self.assertEqual(r["bets"][self.bet]["state"], "active")                   # Bob accepted while leading: no
        self.assertEqual((r["people"][FB]["money"], r["people"][FA]["money"]), (1600 + 500, 1600))
        self.k.entries.append(frace(fat(1500), [(FA, "Alice", "finished"), (FB, "Bob", "finished")], aid="9998", opened=fat(1000)))
        r = self.k.result(FT0 + 1600)
        self.assertEqual((r["bets"][self.bet]["state"], r["bets"][self.bet]["winner"]), ("won", FA))

    def test_lights_out_after_the_accept_counts_even_if_the_lobby_opened_before(self):
        self.k.entries.append(frace(fat(600), [(FB, "Bob", "finished"), (FA, "Alice", "finished")], opened=fat(100), start=fat(400)))
        self.assertEqual(self.k.result(FT0 + 700)["bets"][self.bet]["winner"], FB)

    def test_journal_entry_keeps_a_start_time(self):
        ev = frace(fat(600), [(FB, "Bob", "finished"), (FA, "Alice", "finished")], start=fat(400))
        self.assertEqual(ec.journal_entry(ev)["start"], fat(400))
        self.assertNotIn("start", ec.journal_entry(frace(fat(600), [(FB, "Bob", "finished"), (FA, "Alice", "dnf")])))


class FixLateRaceTest(unittest.TestCase):
    """web-security-3 / economy-4 / correctness-11: a race that reaches the journal after the bet's refund was shown
    cannot decide the bet any more, so a spent refund never turns into a negative wallet."""

    def setUp(self):
        self.k = FCareer(frich(FA, "Alice", 10) + frich(FB, "Bob", 10))        # 6,500 each
        self.k.act(FA, "bet_offer", {"to": "Bob", "stake": 5000})
        self.bet = self.k.bet()
        self.k.now = FT0 + 60
        self.k.act(FB, "bet_accept", {"bet": self.bet})
        self.end = FT0 + 60 + 120 * 60                                          # the race window ends here
        self.k.now = self.end + 30
        self.assertEqual(self.k.result()["bets"][self.bet]["state"], "refunded")
        self.k.act(FB, "buy_car", {"car": "ks_alpine_a290_b"})                 # Bob spends the refunded stake

    def race(self, seen):
        return frace(ec.now_ts(self.end - 10), [(FA, "Alice", "finished"), (FB, "Bob", "finished")],
                     opened=ec.now_ts(self.end - 300), seen=seen)

    def test_late_race_leaves_the_refund(self):
        self.k.entries.append(self.race(seen=ec.now_ts(self.end + 300)))
        r = self.k.result(self.end + 400)
        self.assertEqual(r["bets"][self.bet]["state"], "refunded")
        self.assertEqual(r["people"][FB]["money"], 6500 - 5000)                  # car bought with the refund; P2 pays 0
        self.assertGreaterEqual(min(p["money"] for p in r["people"].values()), 0)

    def test_without_the_stamp_the_old_rule_would_go_negative(self):
        self.k.entries.append(self.race(seen=None))                             # old entries: seen = ts
        r = self.k.result(self.end + 400)
        self.assertEqual(r["bets"][self.bet]["state"], "won")
        self.assertLess(r["people"][FB]["money"], 0)

    def test_race_seen_in_time_decides(self):
        self.k.entries.append(self.race(seen=ec.now_ts(self.end - 5)))
        self.assertEqual(self.k.result(self.end + 400)["bets"][self.bet]["winner"], FA)

    def test_update_stamps_seen(self):
        with TempCareer():
            ec.update([frun(FA, "Alice", 60000, "2026-12-20 10:00:00")], log=lambda m: None)
            (row,) = ec.read_jsonl(ec.JOURNAL)
            self.assertRegex(row["seen"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")


class FixPayCapsTest(unittest.TestCase):
    """economy-2: personal best and route record bonuses get a per-route daily cap (counters keep counting)."""

    def test_pb_ladder_is_capped(self):
        ev = [frun(FA, "Alice", 180000 - 1000 * i, ec.now_ts(ec._epoch("2026-12-20 08:00:00") + 120 * i)) for i in range(61)]
        a = ec.compute(ev, FCFG)["people"][FA]
        self.assertEqual((a["money"], a["xp"], a["pbs"]), (5 * 400 + 250 + 6 * 150, 5 * 10 + 10 + 6 * 5, 60))
        nxt = ev + [frun(FA, "Alice", 100000, "2026-12-21 08:00:00")]
        self.assertEqual(ec.compute(nxt, FCFG)["people"][FA]["money"], a["money"] + 400 + 150)

    def test_record_ping_pong_pays_once_per_route_per_day(self):
        ev, ms = [], 200000
        for i in range(21):
            for sid, name in ((FA, "Alice"), (FB, "Bob")):
                ev.append(frun(sid, name, ms, ec.now_ts(ec._epoch("2026-12-20 08:00:00") + 60 * len(ev))))
                ms -= 1000
        r = ec.compute(ev, FCFG)
        a, b = r["people"][FA], r["people"][FB]
        self.assertEqual((a["money"], b["money"]), (3650, 3650))
        self.assertEqual((a["records"], b["records"]), (20, 21))

    def test_earn_notes_show_the_caps(self):
        earn = ec.rules(FCFG)["earn"]
        self.assertEqual(len(earn), 7)
        self.assertEqual([earn[2]["note"], earn[3]["note"], earn[4]["note"]],
                         ["6x per route per day", "1x per route per day", "2 drivers must finish"])


class FixRaceRulesTest(unittest.TestCase):
    def test_one_finisher_race_pays_nothing(self):
        """economy-5: a second account that starts and quits no longer pays the winner."""
        ev = [frace(fat(0), [(FA, "Alice", "finished"), (FB, "Bob", "dnf")])]
        a = ec.compute(ev, FCFG)["people"][FA]
        self.assertEqual((a["money"], a["wins"], a["races"], a["race_finishes"]), (0, 0, 1, 0))
        self.assertEqual(a["history"][-1]["what"], "race not paid: only 1 of 2 drivers finished")
        old = dict(FCFG, race_min_finishers=1)
        self.assertEqual(ec.compute(ev, old)["people"][FA]["money"], 500)

    def test_dnf_drivers_count_as_beaten_once_two_finish(self):
        ev = [frace(fat(0), [(FA, "Alice", "finished"), (FB, "Bob", "finished"), (FC, "Carl", "dnf"), (FD, "Dan", "dnf")])]
        self.assertEqual(ec.compute(ev, FCFG)["people"][FA]["money"], 300 + 3 * 200)

    def test_same_steam_id_twice_in_one_race(self):
        """economy-8 / correctness-14: a rejoin lists Alice twice (finished + DNF): one row, her best place."""
        k = FCareer(frich(FA, "Alice", 4) + frich(FB, "Bob", 4))
        k.act(FA, "bet_offer", {"to": "Bob", "stake": 1000})
        bet = k.bet()
        k.now = FT0 + 60
        k.act(FB, "bet_accept", {"bet": bet})
        k.entries.append(frace(fat(600), [(FA, "Alice", "finished"), (FB, "Bob", "finished"), (FA, "Alice", "dnf")], opened=fat(120)))
        r = k.result(FT0 + 700)
        self.assertEqual((r["people"][FA]["races"], r["bets"][bet]["winner"]), (1, FA))
        self.assertEqual(r["people"][FA]["money"], 2600 - 1000 + 2000 + 300 + 200)


class FixDragTest(unittest.TestCase):
    def duel(self, t, winner, other):
        return {"ts": FT0 + t, "winner": winner, "distance": 402, "margin": 0.1, "drivers": [{"name": winner}, {"name": other}]}

    def test_both_names_need_one_career_each(self):
        """economy-3: no pay against a name without a career, or against yourself under another spelling."""
        m = {"alice": {FA}, "bob": {FB}}
        self.assertEqual(ec.drag_entries([self.duel(0, "Alice", "Nobody")], m, set()), [])
        self.assertEqual(ec.drag_entries([self.duel(1, "Alice", "alice")], m, set()), [])
        self.assertEqual(len(ec.drag_entries([self.duel(2, "Alice", "Bob")], m, set())), 1)
        twins = {"alice": {FA}, "bob": {FB}, "b o b": {FC}}                       # 'Bob' is ambiguous: refused
        self.assertEqual(ec.drag_entries([self.duel(3, "Alice", "Bob")], twins, set()), [])

    def test_names_match_like_the_hub_and_never_rename(self):
        """economy-7: the app's 'ChilledDVS' is the career 'Chilled DVS' (hub norm), and the career keeps its name."""
        out = ec.drag_entries([self.duel(0, "ChilledDVS", "Bob")], {"chilled dvs": {FA}, "bob": {FB}}, set())
        self.assertEqual([(e["sid"], e["driver"]) for e in out], [(FA, "ChilledDVS")])
        r = ec.compute([frun(FA, "Chilled DVS", 60000, "2026-12-20 10:00:00"), frun(FB, "Bob", 61000, "2026-12-20 10:01:00")] + out, FCFG)
        a = r["people"][FA]
        self.assertEqual((a["driver"], a["drag_wins"], a["money"]), ("Chilled DVS", 1, 650 + 150))

    def test_per_opponent_cap(self):
        drags = [{"sig": f"d{i}", "type": "drag", "ts": fat(i), "sid": FA, "driver": "Alice", "vs": [vs]}
                 for i, vs in enumerate(("Bob", "bob", "Bob", "Carl"))]
        self.assertEqual(ec.compute(drags, FCFG)["people"][FA]["money"], 4 * 150)           # default: no extra limit
        a = ec.compute(drags, dict(FCFG, drag_paid_per_opponent_per_day=1))["people"][FA]
        self.assertEqual((a["money"], a["drag_wins"]), (2 * 150, 4))

    def test_name_taken_over_later_does_not_collect_old_duels(self):
        """correctness-13: with the relay's result, the winner must have had the name when the duel was raced."""
        ev = [frun(FA, "Alice", 60000, fat(-7200)), frun(FB, "Bob", 61000, fat(-7200 + 60)),
              frun(FB, "Speedy", 59000, fat(3600))]                                 # Bob renames an hour after the duel
        r = ec.compute(ev, FCFG, now=FT0 + 7200)
        old = self.duel(0, "Speedy", "Alice")
        self.assertEqual(ec.drag_entries([old], None, set(), result=r), [])
        later = self.duel(4000, "Speedy", "Alice")
        self.assertEqual([e["sid"] for e in ec.drag_entries([later], None, set(), result=r)], [FB])
        # the loser must also have had the name then: Bob was not "Speedy" yet, so this duel is not paid either
        self.assertEqual(ec.drag_entries([self.duel(1, "Alice", "Speedy")], None, set(), result=r), [])


class FixBetOfferRulesTest(unittest.TestCase):
    def setUp(self):
        self.k = FCareer(frich(FA, "Alice", 4) + frich(FB, "Bob", 4) + frich(FC, "Carl", 4) + frich(FD, "Dan", 4))

    def test_being_offered_a_bet_does_not_block_your_own_offers(self):
        """web-security-4: an offer to Bob no longer locks Bob out of offering; one accepted bet at a time."""
        self.k.act(FA, "bet_offer", {"to": "Bob", "stake": 500})
        from_alice = self.k.bet()
        self.k.act(FB, "bet_offer", {"to": "Carl", "stake": 500})
        with self.assertRaises(ValueError) as e:
            self.k.act(FB, "bet_accept", {"bet": from_alice})                       # his own offer is still open
        self.assertIn("finish or cancel", str(e.exception))
        with self.assertRaises(ValueError) as e:
            self.k.act(FD, "bet_offer", {"to": "Bob", "stake": 500})               # the target lock stays (part 2 test)
        self.assertIn("already has an open bet", str(e.exception))

    def test_offer_limits_per_pair_and_per_day(self):
        for _ in range(3):
            self.k.act(FA, "bet_offer", {"to": "Bob", "stake": 500})
            self.k.act(FA, "bet_cancel", {"bet": self.k.bet()})
        with self.assertRaises(ValueError) as e:
            self.k.act(FA, "bet_offer", {"to": "Bob", "stake": 500})
        self.assertIn("already offered Bob 3 bets today", str(e.exception))
        self.k.act(FA, "bet_offer", {"to": "Carl", "stake": 500})                    # another driver is fine
        self.k.act(FA, "bet_cancel", {"bet": self.k.bet()})
        self.k.now = FT0 + 86400
        self.k.act(FA, "bet_offer", {"to": "Bob", "stake": 500})                     # next day: fine again
        c = json.loads(json.dumps(FCFG))
        c["shop"]["bet"]["offers_per_day"] = 1
        k = FCareer(self.k.entries[:16], c)
        k.act(FB, "bet_offer", {"to": "Carl", "stake": 500})
        k.act(FB, "bet_cancel", {"bet": k.bet()})
        with self.assertRaises(ValueError) as e:
            k.act(FB, "bet_offer", {"to": "Dan", "stake": 500})
        self.assertIn("you can offer 1 bet a day", str(e.exception))

    def test_bet_target_name_ignores_extra_spaces(self):
        k = FCareer(frich(FA, "Alice", 4) + frich(FB, "Foo  Bar", 4))
        k.act(FA, "bet_offer", {"to": "foo bar", "stake": 500})
        self.assertEqual(k.result()["bets"][k.bet()]["to"], FB)


class FixClockTest(unittest.TestCase):
    def test_clock_step_back_keeps_buy_then_sell(self):
        """correctness-9: a DST fall-back / NTP step back must not put the sell before the buy."""
        k = FCareer(frich(FA, "Alice", 10))                                          # 6,500
        buy = k.act(FA, "buy_car", {"car": "ks_alpine_a290_b"}, now=FT0 + 3000)
        sell = k.act(FA, "sell_car", {"car": "ks_alpine_a290_b"}, now=FT0 + 600)     # the clock went back 40 min
        self.assertEqual(sell["ts"], buy["ts"])
        self.assertEqual((sell["t"], buy["t"]), (FT0 + 600, FT0 + 3000))
        a = k.p(FA)
        self.assertEqual((a["cars"], a["money"]), ({}, 6500 - 5000 + 3000))


class FixFilesTest(unittest.TestCase):
    def test_torn_last_line_does_not_swallow_the_next_entry(self):
        """correctness-5: a half-written or NUL-filled tail."""
        for tail in ('{"b": ', "\x00" * 64):
            path = os.path.join(tempfile.mkdtemp(), "x.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"a": 1}\n' + tail)
            ec.append_jsonl(path, [{"c": 3}], sync=True)
            self.assertEqual(ec.read_jsonl(path), [{"a": 1}, {"c": 3}])
        self.assertEqual(ec.SKIPPED[path], 0)                      # NULs are dropped, not counted as junk
        path = os.path.join(tempfile.mkdtemp(), "y.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"a": 1}\n{"b": \n[1]\n')
        ec.read_jsonl(path)
        self.assertEqual(ec.SKIPPED[path], 2)

    def test_malformed_entries_are_skipped_not_fatal(self):
        """correctness-14"""
        good = frun(FA, "Alice", 60000, "2026-12-20 10:00:00")
        bad = [dict(good, sig="b1", ts=None), {k: v for k, v in dict(good, sig="b2").items() if k != "kind"},
               {"sig": "b3", "type": "plate", "ts": "2026-12-20 11:00:00", "text": "X"},
               {"sig": "b4", "type": "race", "ts": "2026-12-20 12:00:00", "kind": "RACE", "aid": "1",
                "players": [{"sid": FA, "driver": "Alice", "status": "finished"}, {"sid": FB, "driver": "Bob", "pos": 2, "status": "finished"}]},
               "junk", dict(good, sig="b5", seq="x", ts="2026-12-20 10:00:00")]
        r = ec.compute([good] + bad, FCFG)
        self.assertEqual(r["skipped"], 5)
        self.assertEqual(r["people"][FA]["money"], 650 + 400)                        # b5 is a valid (second) finish

    def test_export_failure_after_the_ledger_write_is_not_an_error(self):
        """correctness-2: the plate is in the ledger, so the answer is "done"; the export is redone next update."""
        with TempCareer():
            ec.update(frich(FA, "Alice", 4), log=lambda m: None)
            real = ec._save

            def broken(path, obj, private=False):
                if path == ec.PRIVATE:
                    raise PermissionError("held open")
                return real(path, obj, private)
            ec._save = broken
            try:
                self.assertEqual(ec.apply_action(FA, "plate", {"text": "dvs 1"}), "plate DVS 1 made")
            finally:
                ec._save = real
            self.assertTrue(os.path.exists(ec.EXPORT + ".dirty"))
            self.assertEqual(len(ec.read_jsonl(ec.LEDGER)), 1)
            with self.assertRaises(ValueError) as e:
                ec.apply_action(FA, "plate", {"text": "DVS 1"})                       # a retry does not charge twice
            self.assertIn("already your plate", str(e.exception))
            self.assertEqual(ec.update([], log=lambda m: None), 0)
            self.assertFalse(os.path.exists(ec.EXPORT + ".dirty"))
            with open(ec.PRIVATE, encoding="utf-8") as f:
                me = json.load(f)["players"][ec.private_key(FA)]
            self.assertEqual((me["plate"], me["money"]), ("DVS 1", 600))


class FixIdleExportTest(unittest.TestCase):
    """web-security-6 / correctness-8: after the first bet ever, an idle minute no longer recomputes and rewrites
    evo_private.json (the relay pushed it to the box every minute); a bet deadline still triggers one recompute."""

    def digest(self):
        with open(ec.PRIVATE, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_closed_bet_idle_and_open_bet_deadline(self):
        with TempCareer():
            ec.update(frich(FA, "Alice", 4, start=ec.now_ts(time.time() - 7200)) +
                      frich(FB, "Bob", 4, start=ec.now_ts(time.time() - 7100)), log=lambda m: None)
            ec.apply_action(FA, "bet_offer", {"to": "Bob", "stake": 500})
            bet = next(iter(ec.compute(ec.all_entries(), ec.config())["bets"]))
            with open(ec.EXPORT, encoding="utf-8") as f:
                nc = json.load(f)["next_clock"]
            off = ec.compute(ec.all_entries(), ec.config())["bets"][bet]["offered_t"]
            self.assertEqual(nc, int(off + 1800) + 1)
            self.assertFalse(ec.clock_due())
            self.assertTrue(ec.clock_due(nc))
            ec.apply_action(FA, "bet_cancel", {"bet": bet})
            before = self.digest()
            time.sleep(1.1)                                     # a new "updated" second
            self.assertEqual(ec.update([], log=lambda m: None), 0)
            self.assertEqual(self.digest(), before)
            ec.recompute()
            self.assertEqual(self.digest(), before)             # nothing but "updated" changed: not rewritten
            with open(ec.EXPORT, encoding="utf-8") as f:
                doc = json.load(f)
            self.assertIsNone(doc["next_clock"])
            del doc["next_clock"]                               # an export from before 16/12: one recompute
            with open(ec.EXPORT, "w", encoding="utf-8") as f:
                json.dump(doc, f)
            self.assertTrue(ec.clock_due())
            ec.update([], log=lambda m: None)
            self.assertFalse(ec.clock_due())


class FixRebuildTest(unittest.TestCase):
    def test_merge_keeps_older_entries_and_seen(self):
        """correctness-6: a trimmed log keeps the older journal; seen carries over; entries found only now get the
        rebuild time, so they cannot decide bets whose refund was shown long ago."""
        r_old = frun(FA, "Alice", 60000, "2026-08-01 10:00:00")
        r_seen = dict(frun(FA, "Alice", 59000, "2026-12-10 10:00:00"), seen="2026-12-10 10:00:05")
        race_old = frace("2026-12-11 20:00:00", [(FA, "Alice", "finished"), (FB, "Bob", "finished")])
        race_new = frace("2026-12-12 20:00:00", [(FA, "Alice", "finished"), (FB, "Bob", "finished")], aid="7777")
        fresh = [{k: v for k, v in r_seen.items() if k != "seen"}, dict(race_old), race_new]
        out = ec.rebuild_merge([r_old, r_seen, race_old], fresh, "2026-12-16 12:00:00")
        self.assertEqual([e["sig"] for e in out], [r_old["sig"], r_seen["sig"], race_old["sig"], race_new["sig"]])
        self.assertEqual([e.get("seen") for e in out], [None, "2026-12-10 10:00:05", None, "2026-12-16 12:00:00"])
        self.assertEqual(len(ec.rebuild_merge([r_old], [], "x")), 1)                  # an empty parse loses nothing


# ==================================================================== D. both features together + the real stage files
class BothFeaturesTest(unittest.TestCase):
    def cfg(self):
        c = json.loads(json.dumps(ec.DEFAULTS))
        c["contracts"].update(enabled=True, start="2026-12-01")
        c["achievements"].update(enabled=True)
        c["achievements"]["list"] = [a for a in c["achievements"]["list"] if a["id"] == "rank_local"]
        c["ranks"] = [[0, "Tourist"], [70, "Local"]]
        return c

    def test_contract_xp_completes_a_rank_achievement_in_the_same_entry(self):
        day = HIST + [krun(KB, "Bob", 95000, "2026-12-20 10:00:00", R2)]           # 40 + 20 run + 10 contract XP
        b = ec.compute(day, self.cfg(), now=at("2026-12-20 23:00:00"))["people"][KB]
        self.assertEqual(b["ach"], {"rank_local": "2026-12-20 10:00:00"})
        self.assertEqual([h["what"] for h in b["history"][-3:]],
                         ["finish + new route", "daily contract: Finish Time Attack #2222", "achievement: Rank: Local"])
        off = self.cfg()
        off["contracts"]["enabled"] = False
        self.assertEqual(ec.compute(day, off, now=at("2026-12-20 23:00:00"))["people"][KB]["ach"], {})

    def test_exports_carry_both_and_nothing_internal(self):
        c = self.cfg()
        day = HIST + [krun(KB, "Bob", 95000, "2026-12-20 10:00:00", R2)]
        r = ec.compute(day, c, now=at("2026-12-20 23:00:00"))
        pub, priv = ec.export_doc(r, c), ec.private_doc(r, c)
        self.assertTrue({"contracts", "achievements", "achievements_hidden", "achievements_total", "next_clock"} <= set(pub))
        me = priv["players"][ec.private_key(KB)]
        self.assertEqual((type(me["contracts"]), type(me["achievements"]), me["badges"]), (dict, list, 1))
        text = json.dumps(pub) + json.dumps(priv)
        for leak in ("7656", "route_key", "name_since", "offered_t", "streak_day", '"sid"'):
            self.assertNotIn(leak, text)


class StageFilesTest(unittest.TestCase):
    CONFIG = os.path.join(PINNED, "career_config.json")
    JOURNAL = os.path.join(PINNED, "career_journal.jsonl")

    def stage_cfg(self):
        saved = ec.CONFIG
        ec.CONFIG = self.CONFIG
        try:
            return ec.config()
        finally:
            ec.CONFIG = saved

    @unittest.skipUnless(os.path.exists(CONFIG), "no career_config.json next to this file")
    def test_stage_config_carries_the_new_keys_with_the_default_values(self):
        with open(self.CONFIG, encoding="utf-8") as f:
            user = json.load(f)
        d = ec.DEFAULTS
        self.assertEqual(user["personal_best"], d["personal_best"])
        self.assertEqual(user["route_record"], d["route_record"])
        for k in ("race_min_finishers", "drag_paid_per_opponent_per_day", "contracts", "achievements"):
            self.assertEqual(user[k], d[k], k)
        self.assertEqual(user["shop"]["bet"], d["shop"]["bet"])
        self.assertFalse(user["contracts"]["enabled"] or user["achievements"]["enabled"])

    @unittest.skipUnless(os.path.exists(CONFIG) and os.path.exists(JOURNAL), "no stage career files next to this file")
    def test_real_journal_wallets_unchanged_and_todays_contracts(self):
        c = self.stage_cfg()
        entries = ec.read_jsonl(self.JOURNAL)
        r = ec.compute(entries, c, now=ec._epoch("2026-12-16 12:00:00"))
        self.assertEqual(sorted((d["driver"], d["money"], d["xp"]) for d in r["drivers"]),
                         [("Chilled DVS", 1950, 60), ("Test Driver 3", 650, 20)])
        self.assertEqual(r["contracts"]["items"], [])                              # off: nothing changes
        c["contracts"].update(enabled=True, start="2026-12-16")
        r = ec.compute(entries, c, now=ec._epoch("2026-12-16 12:00:00"))
        self.assertEqual([(k["title"], k["money"]) for k in r["contracts"]["items"]],
                         [("Finish Time Attack #2815", 250), ("Finish Time Attack #8122 in 1:52 or faster", 400),
                          ("Win a drag duel in the drift & drag app", 300)])


if __name__ == "__main__":
    unittest.main()
