"""R24 (2026-12-17) engine tests: the race / drag daily contracts take the weekly rivals gate from a dated changes
row on (no day before it changes), and a bet or club entry gets "missed" when its drivers raced in a lobby that was
open before the accept / the entry (EVO-02). Runs against the evo_career.py NEXT TO THIS FILE. Steam IDs are made up.
Run: python test_evo_career_r24.py [-v]"""
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("evo_career", os.path.join(HERE, "evo_career.py"))
ec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ec)

A, B, C, D = ("7656119" + str(n).zfill(10) for n in (901, 902, 903, 904))
NAMES = {A: "Alice", B: "Bob", C: "Carl", D: "Dan"}
R1, R2, R3 = "TIMEATTACK:1111", "TIMEATTACK:2222", "SPRINT:3333"
T0 = ec._epoch("2026-12-20 20:00:00")
GATE = {"race_win": {"min_racers": 3}, "drag_win": {"min_draggers": 3}}


def at(sec):
    return ec.now_ts(T0 + sec)


def cfg(changes=(), **contracts):
    c = json.loads(json.dumps(ec.DEFAULTS))
    c["contracts"].update(enabled=True, start="2026-12-01", **contracts)
    c["contracts"]["changes"] = list(changes)
    return c


def run(sid, ms, ts, route=R1):
    kind, aid = route.split(":")
    return {"sig": f"{ts}|{sid}|{ms}|{aid}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid,
            "driver": NAMES[sid], "ms": ms}


def race(ts, players, aid="9999", opened=None, seen=None):
    """Like the Tracker: sig begins with the lobby-open time, ts = the last finisher's line; finishers first."""
    e = {"sig": f"{opened or ts}.000|R|{aid}|37", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
         "players": [{"sid": s, "driver": NAMES[s], "pos": i + 1, "status": st} for i, (s, st) in enumerate(players)]}
    if seen:
        e["seen"] = seen
    return e


def rich(sid, n, start="2026-12-20 10:00:00"):
    base = ec._epoch(start)
    return [run(sid, 60000, ec.now_ts(base + i), route=f"TIMEATTACK:r{sid[-3:]}{i}") for i in range(n)]


class K:
    """Entries + a clock; act() validates like the relay (check_action) and appends."""

    def __init__(self, entries, c, now=T0):
        self.entries, self.c, self.now = list(entries), c, now

    def result(self, now=None):
        return ec.compute(self.entries, self.c, now=now or self.now)

    def act(self, sid, action, params, now=None):
        entry, _msg = ec.check_action(self.result(now), self.c, sid, action, params, now or self.now)
        self.entries.append(entry)
        return entry

    def mine(self, sid, now=None):
        return ec.private_doc(self.result(now), self.c)["players"][ec.private_key(sid)]


def types(items):
    return [k["type"] for k in items]


class GatePureTest(unittest.TestCase):
    BEST = {R1: {A: 60000, B: 65000}, R2: {A: 90500}, R3: {A: 100000, B: 140000}}
    LAST = {R1: "2026-12-19", R2: "2026-12-19", R3: "2026-12-19"}

    def slot3(self, c, day, active):
        only = {"slots": [["race_win"]], "per_day": 1}
        c["contracts"].update(only)
        return types(ec.day_contracts(day, self.BEST, self.LAST, c, None, active))

    def test_no_gate_key_no_gate(self):
        """The defaults set no gate: race / drag contracts as before, whatever the rivals (every shown day stays)."""
        for t in ("race_win", "drag_win"):
            c = cfg(slots=[[t]], per_day=1)
            self.assertEqual(types(ec.day_contracts("2026-12-20", self.BEST, self.LAST, c)), [t])
            self.assertEqual(types(ec.day_contracts("2026-12-20", self.BEST, self.LAST, c, None, {"racers": 0, "draggers": 0})), [t])

    def test_race_gate_needs_the_rivals(self):
        c = cfg(changes=[{"from": "2026-12-20", "types": GATE}])
        got = self.slot3(c, "2026-12-20", {"racers": 2, "draggers": 9})
        self.assertEqual(len(got), 1)                                       # the slot falls back to another type
        self.assertNotIn("race_win", got)
        self.assertEqual(self.slot3(cfg(changes=[{"from": "2026-12-20", "types": GATE}]), "2026-12-20",
                                    {"racers": 3, "draggers": 0}), ["race_win"])

    def test_drag_gate_needs_the_draggers(self):
        c = cfg(slots=[["drag_win"]], per_day=1, changes=[{"from": "2026-12-20", "types": GATE}])
        self.assertNotIn("drag_win", types(ec.day_contracts("2026-12-20", self.BEST, self.LAST, c, None, {"racers": 9, "draggers": 2})))
        self.assertEqual(types(ec.day_contracts("2026-12-20", self.BEST, self.LAST, c, None, {"racers": 0, "draggers": 3})), ["drag_win"])

    def test_gate_of_one_still_needs_two(self):
        """Like the weekly goals: a race or a duel needs a rival, so a gate below 2 counts as 2."""
        c = cfg(slots=[["race_win"]], per_day=1, changes=[{"from": "2026-12-20", "types": {"race_win": {"min_racers": 1}}}])
        self.assertNotIn("race_win", types(ec.day_contracts("2026-12-20", self.BEST, self.LAST, c, None, {"racers": 1})))

    def test_the_row_only_counts_from_its_date(self):
        c = cfg(slots=[["race_win"]], per_day=1, changes=[{"from": "2026-12-21", "types": GATE}])
        self.assertEqual(types(ec.day_contracts("2026-12-20", self.BEST, self.LAST, c, None, {"racers": 0})), ["race_win"])
        self.assertNotIn("race_win", types(ec.day_contracts("2026-12-21", self.BEST, self.LAST, c, None, {"racers": 0})))

    def test_recent_days_come_from_the_weekly_block(self):
        c = cfg()
        self.assertEqual(ec.contract_recent_days(c, "2026-12-20"), 28)
        c["weekly"]["recent_days"] = 14
        self.assertEqual(ec.contract_recent_days(c, "2026-12-20"), 14)
        c["contracts"]["recent_days"] = 7
        self.assertEqual(ec.contract_recent_days(c, "2026-12-20"), 7)


class GateComputeTest(unittest.TestCase):
    """compute(): rivals counted from the career itself; days before the row's date are exactly what they were."""

    def entries(self):
        e = [run(A, 60000, "2026-12-18 10:00:00", R1), run(B, 65000, "2026-12-18 10:01:00", R2),
             run(A, 61000, "2026-12-18 10:02:00", R3)]
        e += [race("2026-12-18 12:00:00", [(A, "finished"), (B, "finished")])]      # 2 racers seen: below the gate
        for day in ("2026-12-19", "2026-12-20", "2026-12-21"):
            e.append(run(A, 59000, day + " 09:00:00", R1))
        return e

    def days(self, c):
        r = ec.compute(self.entries(), c, now=ec._epoch("2026-12-21 23:00:00"))
        return r

    def test_days_before_the_row_are_unchanged_and_later_days_skip_race_without_rivals(self):
        plain = cfg(slots=[["race_win"]], per_day=1)
        gated = cfg(slots=[["race_win"]], per_day=1, changes=[{"from": "2026-12-21", "types": GATE}])
        a, b = ec.compute(self.entries(), plain, now=ec._epoch("2026-12-20 23:00:00")), \
            ec.compute(self.entries(), gated, now=ec._epoch("2026-12-20 23:00:00"))
        self.assertEqual(json.dumps(ec.export_doc(a, plain), sort_keys=True, default=str).replace(a["contracts"].get("date", ""), ""),
                         json.dumps(ec.export_doc(b, gated), sort_keys=True, default=str).replace(b["contracts"].get("date", ""), ""))
        self.assertEqual(types(a["contracts"]["items"]), ["race_win"])
        self.assertEqual(types(b["contracts"]["items"]), ["race_win"])                       # the 20th: before the row
        c = ec.compute(self.entries(), gated, now=ec._epoch("2026-12-21 23:00:00"))
        self.assertEqual(len(c["contracts"]["items"]), 1)                                   # the 21st: only 2 racers seen
        self.assertNotIn("race_win", types(c["contracts"]["items"]))

    def test_three_racers_seen_keep_the_race_contract(self):
        gated = cfg(slots=[["race_win"]], per_day=1, changes=[{"from": "2026-12-21", "types": GATE}])
        e = self.entries() + [run(C, 70000, "2026-12-19 08:00:00", R2),
                              race("2026-12-19 12:00:00", [(C, "finished"), (A, "finished")], aid="9998")]
        e.sort(key=lambda x: x["ts"])
        r = ec.compute(e, gated, now=ec._epoch("2026-12-21 23:00:00"))
        self.assertEqual(types(r["contracts"]["items"]), ["race_win"])


class MissedBetTest(unittest.TestCase):
    """EVO-02: a race in a lobby opened before the accept does not decide the bet; the own page says so."""

    def setUp(self):
        self.k = K(rich(A, 4) + rich(B, 4), json.loads(json.dumps(ec.DEFAULTS)))
        self.k.act(A, "bet_offer", {"to": "Bob", "stake": 1000})
        self.bet = list(self.k.result()["bets"])[-1]
        self.k.now = T0 + 300
        self.k.act(B, "bet_accept", {"bet": self.bet})

    def row(self, sid, now):
        return next(b for b in self.k.mine(sid, now)["bets"] if b["id"] == self.bet)

    def test_lobby_before_the_accept_is_named(self):
        self.k.entries.append(race(at(600), [(B, "finished"), (A, "finished")], opened=at(100)))
        for sid in (A, B):
            row = self.row(sid, T0 + 700)
            self.assertEqual(row["state"], "active")
            self.assertEqual(row["missed"], {"at": at(600), "start": at(100), "route": row["missed"]["route"]})
            self.assertTrue(row["missed"]["route"])

    def test_a_counted_race_decides_and_the_note_goes(self):
        self.k.entries.append(race(at(600), [(B, "finished"), (A, "finished")], opened=at(100)))
        self.k.entries.append(race(at(1500), [(A, "finished"), (B, "finished")], aid="9998", opened=at(1000)))
        row = self.row(A, T0 + 1600)
        self.assertEqual((row["state"], row["result"]), ("won", "won"))
        self.assertNotIn("missed", row)

    def test_the_note_stays_on_a_bet_that_ran_out(self):
        self.k.entries.append(race(at(600), [(B, "finished"), (A, "finished")], opened=at(100)))
        row = self.row(B, T0 + 300 + 121 * 60)
        self.assertEqual(row["state"], "refunded")
        self.assertEqual(row["missed"]["start"], at(100))

    def test_a_race_that_ended_before_the_accept_is_not_a_miss(self):
        self.k.entries.append(race(at(200), [(B, "finished"), (A, "finished")], opened=at(50)))
        self.k.entries.sort(key=lambda x: x["ts"])
        self.assertNotIn("missed", self.row(A, T0 + 400))

    def test_no_money_moves(self):
        before = {s: self.k.result(T0 + 400)["people"][s]["money"] for s in (A, B)}
        self.k.entries.append(race(at(600), [(B, "finished"), (A, "finished")], opened=at(100)))
        plain = json.loads(json.dumps(self.k.entries))
        r = self.k.result(T0 + 700)
        self.assertEqual({s: r["people"][s]["money"] - before[s] for s in (A, B)}, {A: 0, B: 500})   # race pay only (P1 of 2)
        self.assertEqual(plain, self.k.entries)


class MissedClubTest(unittest.TestCase):
    """EVO-02 for club races: an entry made after the lobby opened is too late for that race; it stays open."""

    def setUp(self):
        c = json.loads(json.dumps(ec.DEFAULTS))
        c["club"].update(enabled=True)
        self.k = K(rich(A, 10) + rich(B, 10), c)

    def test_entry_after_the_lobby_opened(self):
        self.k.now = T0 + 120
        ea = self.k.act(A, "club_enter", {"level": "pro"})["entry"]
        eb = self.k.act(B, "club_enter", {"level": "pro"})["entry"]
        self.k.entries.append(race(at(600), [(A, "finished"), (B, "finished")], opened=at(60)))
        r = self.k.result(T0 + 700)
        self.assertEqual((r["club"][ea]["state"], r["club"][eb]["state"]), ("open", "open"))
        row = self.k.mine(A, T0 + 700)["club"]["entries"][0]
        self.assertEqual((row["id"], row["missed"]["start"], row["missed"]["at"]), (ea, at(60), at(600)))

    def test_entry_before_the_lobby_decides_without_a_note(self):
        self.k.now = T0 + 10
        ea = self.k.act(A, "club_enter", {"level": "pro"})["entry"]
        self.k.act(B, "club_enter", {"level": "pro"})
        self.k.entries.append(race(at(600), [(A, "finished"), (B, "finished")], opened=at(60)))
        row = next(x for x in self.k.mine(A, T0 + 700)["club"]["entries"] if x["id"] == ea)
        self.assertEqual(row["state"], "done")
        self.assertNotIn("missed", row)


if __name__ == "__main__":
    unittest.main()
