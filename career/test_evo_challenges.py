"""EVO Challenges 2.0 (6.2, 2026-12-20): module tests of evo_challenges.py (CHALLENGES2_SPEC 12.2, INTEGRATION_62 F8,
F10, K48 b, K50, REVIEW_62 #31). The Book is driven the way the engine's main loop drives it (advance before each entry,
the fold hooks, seen after it, advance(now) after the loop) with a stub ctx whose pay() takes everything after xp BY
KEYWORD ONLY (F10): a positional call raises inside the Book and shows up as a fault, which every scenario checks is 0.
Runs against the stage copy NEXT TO THIS FILE; Steam IDs below are made up; nothing is read from or written to disk.
Run: python -B -m unittest test_evo_challenges -q"""
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import unittest
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ch = _load("evo_challenges", os.path.join(HERE, "evo_challenges.py"))
A, B, C, D, E, F = ("7656119" + str(9000000000 + i) for i in range(1, 7))
R1, R2, R3 = "TIMEATTACK:aaaa", "TIMEATTACK:bbbb", "SPRINT:cccc"
STEAM = re.compile(r"7656119\d{10}")
START = "2027-01-04 00:00:00"                   # a Monday, winter time (no DST inside the tests)


def ep(ts):
    return datetime.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").timestamp()


def cfg(**blk):
    base = {"enabled": True, "start": START, "generated": True, "emergent": {"on": True}, "player": {"on": True},
            "community": {"on": True}, "events": {"on": True}}
    for k, v in blk.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = dict(base[k], **v)
        else:
            base[k] = v
    return {"challenges": base}


class Crews:
    """A CrewBook stand-in: crew of a driver, rights, and on_result paying 200 to each checked-in attendee. It reads
    the rows as B3's CrewBook does (fixtures62/crews_c2.json row_keys_read): att, result, sid, accepted, ev."""

    def __init__(self, members, rights=True):
        self.members = dict(members)             # sid -> crew id
        self.crews = {cid: {"id": cid, "prize_share": "split", "tag": cid.upper()} for cid in set(members.values())}
        self.rights = rights
        self.results, self.notes, self.views = [], [], []

    def scope_of(self, sid, t):
        cid = self.members.get(sid)
        return {"crew": cid, "tag": cid.upper()[:4], "c1": 1, "c2": 2} if cid else None

    def can_create(self, sid, row, t, live):
        return None if self.members.get(sid) else "join a crew first"

    def can(self, cr, sid, perm):
        return self.rights

    def rank(self, cr, sid):
        return 1

    def on_challenge(self, row, t):
        self.notes.append((row["id"], row["state"]))
        self.views.append(row)

    def record_target(self, crew, rk, t):
        return {"ms": 250000, "sid": A}

    def on_result(self, row, t):                 # attendance money only for open meets, drifts and cruises (C6)
        self.results.append(row)
        money = 200 if row["fmt"] in ("meet", "drift", "cruise") and row["scope"] == "open" else 0
        return sorted((s, money, "attend") for s, f in row["att"].items() if f["attended"])

    def outcome(self, iid):
        return None

    def rules_v2(self, t):
        return {"pay": {"attend": 200}}


class Ctx:
    """The F10 C2 ctx of the engine, recorded."""

    def __init__(self, people, crews=None, act=False):
        self.people = people
        self.crews = crews
        self.pays, self.awards, self.events, self.pairs, self.acts = [], [], [], [], []
        self.low = set()                         # (sid, level) below the level
        self.weights = {}
        self.contracts = {}
        self.medals = {}
        if act:
            self.act = self._act

    def pay(self, p, ts, what, route, money, xp, *, public=True, src=None):    # keyword-only after xp (F10)
        self.pays.append({"sid": p["sid"], "ts": ts, "what": what, "route": route, "money": money, "xp": xp,
                          "public": public, "src": src})
        p["money"] += money

    def award(self, sid, kind, key, at, what, money, xp):
        self.awards.append((sid, kind, key, money))

    def _act(self, p, kind, t, day, money, xp, info):
        self.acts.append((p["sid"], kind, money, info))
        self.pay(p, info["ts"], info["what"], info["route"], money, xp, public=False, src=info.get("src", "event"))

    def established(self, sid, day, level, t):
        return (sid, level) not in self.low and (sid, "any") not in self.low

    def pair_weight(self, a, b, t, kind):
        return self.weights.get((a, b), Fraction(1))

    def pair_event(self, a, b, t, kind):
        self.pairs.append((a, b, kind))

    def funded(self, payer, recv, t):
        pass

    def event_done(self, ev):
        self.events.append(ev)

    def route_name(self, kind, aid):
        return {"aaaa": "Adenau Bergab", "bbbb": "Wimbach", "cccc": "Breidscheid"}.get(aid)

    def contracts_of(self, day):
        return self.contracts.get(day, [])

    def medal_times(self, day):
        return self.medals

    def job_ok(self, sid, day):
        return False

    def learned_points(self):
        return {R1: {"kind": "TIMEATTACK", "start": [100.4, -200.6]}}


def person(sid, name, money=50000):
    return {"sid": sid, "driver": name, "money": money, "name_ts": "2026-11-01 10:00:00", "xp": 0}


def people(*sids):
    names = {A: "alpha", B: "bravo", C: "charlie", D: "delta", E: "echo", F: "foxtrot"}
    return {s: person(s, names[s]) for s in sids}


class Feed:
    """Entries in the engine's fold order, through the hooks the engine calls."""

    def __init__(self, c, ctx):
        self.cs = ch.settings(c)
        self.ctx = ctx
        self.book = ch.Book(self.cs, ctx)
        self.n = 0

    def _base(self, typ, ts, **kw):
        self.n += 1
        e = {"type": typ, "ts": ts, "seq": self.n, "sig": f"{typ}|{ts}|{self.n}"}
        e.update(kw)
        return e

    def step(self, e):
        b = self.book
        t = ch._t_of(e)
        b.advance(t)
        typ = e["type"]
        if typ == "run":
            pre = b.before_run(f'{e["kind"]}:{e["aid"]}', e["sid"], e["ms"])
            b.on_run(e, self.ctx.people.get(e["sid"]), pre, False)
        elif typ == "race":
            b.on_race(e, e["players"], e.get("counted", True))
        elif typ == "drag":
            b.on_drag(e)
        elif typ in ch.KINDS or typ in ch.SYSTEM_KINDS:
            b.fold(e)
        b.seen(e)
        self.no_faults()
        return e

    def no_faults(self):
        """A positional pay() call (F10), or any other fault, would show here: every scenario has none."""
        if self.book.faults()[0]:
            raise AssertionError("C2 fault: " + self.book.faults()[1])

    def run(self, sid, rk, ms, ts, seen=None):
        kind, aid = rk.split(":")
        e = self._base("run", ts, sid=sid, kind=kind, aid=aid, ms=ms)
        if seen:
            e["seen"] = seen
        return self.step(e)

    def race(self, ts, order, counted=True, dnf=()):
        players = [{"sid": s, "pos": i + 1, "status": "dnf" if s in dnf else "finished"} for i, s in enumerate(order)]
        return self.step(self._base("race", ts, kind="RACE", aid="rrrr", players=players, counted=counted))

    def act(self, sid, action, params, ts):
        """check() then the fold, the way the engine's apply_once does it."""
        t = ep(ts)
        self.book.advance(t)
        self.n += 1
        base = {"ts": ts, "t": t, "sid": sid, "driver": self.ctx.people[sid]["driver"], "sig": f"{action}|{sid}|{ts}",
                "seq": self.n}
        result = {"people": self.ctx.people, "best": {}, "bets": {}, "crew_book": self.ctx.crews}
        entry, msg = ch.check(self.book, {}, sid, self.ctx.people[sid], action, params, base, t, result)
        self.step(entry)
        return entry, msg

    def ledger(self, typ, sid, ts, **kw):
        e = self._base(typ, ts, sid=sid, t=ep(ts), **kw)
        return self.step(e)

    def until(self, ts):
        self.book.advance(ep(ts))
        self.no_faults()


def history(f, sids, rk=R1, base_ms=250000, day="2026-12-20"):
    """Old journal lines (before start): every driver has a time on the route and 3 driving days."""
    for i, s in enumerate(sids):
        for d in range(3):
            f.run(s, rk, base_ms + 1000 * i + 10 * d, f"{ch._day_add(day, d)} 1{i}:00:00")


class SettingsTest(unittest.TestCase):
    def test_defaults_are_off_and_never_raise(self):
        for c in ({}, None, {"challenges": "x"}, {"challenges": {"start": "soon"}}, {"challenges": {"changes": 5}}):
            s = ch.settings(c)
            self.assertFalse(s["live"])
            self.assertIsNone(s["start_t"])
            self.assertFalse(any(s["on"](p, ep("2030-01-01 00:00:00")) for p in ch.PARTS))
        self.assertIn("start is not a local time", " ".join(ch.settings({"challenges": {"start": "soon"}})["warnings"]))

    def test_later_keys_forced_off_with_a_warning(self):
        s = ch.settings(cfg(later={"fees": True, "with_me": True}))
        self.assertFalse(any(s["later"].values()))
        self.assertTrue(any("later keys" in w for w in s["warnings"]))
        self.assertFalse(any(s["rules"](ep("2027-02-01 00:00:00"))["later"].values()))

    def test_bool_part_switch_rows_and_bounds(self):
        c = cfg(grace_s=99999, changes=[{"from": "2027-01-10 12:00:00", "player": False},
                                        {"from": "bad", "money": False},
                                        {"from": "2027-01-12 00:00:00", "enabled": False, "money": False}])
        s = ch.settings(c)
        self.assertEqual(s["grace_s"], 3600)
        self.assertTrue(s["on"]("player", ep("2027-01-10 11:59:59")))
        self.assertFalse(s["on"]("player", ep("2027-01-10 12:00:00")))
        self.assertTrue(s["on"]("emergent", ep("2027-01-10 12:00:00")))      # the block's numbers stay
        self.assertEqual(s["at"]("player.open_max", ep("2027-01-11 00:00:00")), 2)
        self.assertFalse(s["on"]("money", ep("2027-01-12 00:00:00")))
        self.assertTrue(s["enabled"])                                          # enabled/start are not dated
        w = " ".join(s["warnings"])
        self.assertIn("row 2 has no valid from", w)
        self.assertIn("sets enabled/start", w)
        self.assertEqual(s["part_start"]["player"], ep(START))

    def test_enabled_false_after_start_warns_and_the_fold_still_runs(self):
        s = ch.settings(cfg(enabled=False))
        self.assertTrue(s["live"])
        self.assertIn("challenges: switch parts off with a dated row", s["warnings"])

    def test_no_module_level_cache_by_day(self):
        a = ch.settings(cfg())
        b = ch.settings(cfg(emergent={"on": False}))
        t = ep("2027-01-05 00:00:00")
        self.assertTrue(a["on"]("emergent", t))
        self.assertFalse(b["on"]("emergent", t))

    def test_config_rows_flags_undated_salt_change_without_printing_it(self):
        old = cfg(salt="s3cret-a")
        new = cfg(salt="s3cret-b")
        rows = ch.config_rows(old, new)
        self.assertTrue(any("SALT CHANGED" in r for r in rows))
        self.assertFalse(any("s3cret" in r for r in rows))


class TextsAndIdsTest(unittest.TestCase):
    def test_titles(self):
        self.assertEqual(ch.clean_title("  Beat   my  time "), "Beat my time")
        for bad in ("ab", "x" * 41, "visit www.spam.com", "join discord.gg/abc", "f.u.c.k this", "mail me @ home"):
            with self.assertRaises(ValueError):
                ch.clean_title(bad)

        def cleaner(t, field):
            if "nope" in t:
                raise ValueError("x")
            return t
        with self.assertRaises(ValueError):
            ch.clean_title("nope nope", cleaner)

    def test_ids(self):
        self.assertRegex(ch.ch_id("sig"), r"^[0-9a-f]{10}$")
        self.assertRegex(ch.em_id("record", R1, "s"), r"^em_[0-9a-f]{10}$")
        self.assertTrue(ch.CH_RE.match(ch.em_id("record", R1, "s")))
        self.assertNotEqual(ch.pick_id("2027-01-05", A, 1), ch.pick_id("2027-01-05", A, 2))


class OffTest(unittest.TestCase):
    def test_before_start_nothing_happens(self):
        ctx = Ctx(people(A, B, C))
        f = Feed(cfg(start="2027-06-01 00:00:00"), ctx)
        history(f, [A, B, C])
        f.run(B, R1, 240000, "2027-01-05 10:00:00")
        f.race("2027-01-05 11:00:00", [A, B, C])
        f.until("2027-01-06 00:00:00")
        now = ep("2027-01-06 00:00:00")
        self.assertEqual(ctx.pays, [])
        self.assertEqual(ctx.awards, [])
        self.assertIsNone(f.book.public({}, now))
        self.assertIsNone(f.book.private(A, {}, now))
        self.assertIsNone(f.book.site_events(now))
        self.assertEqual(f.book.deadlines(now), [])
        self.assertEqual(f.book.person_facts(A), {k: 0 for k in ch.FACT_IDS})
        with self.assertRaisesRegex(ValueError, "challenges are not open yet"):
            f.act(A, "ch_prefs", {"like": ["social"]}, "2027-01-05 12:00:00")

    def test_no_start_no_book_effects(self):
        ctx = Ctx(people(A, B, C))
        f = Feed({}, ctx)
        history(f, [A, B, C])
        f.run(B, R1, 200000, "2027-01-05 10:00:00")
        f.until("2027-02-01 00:00:00")
        self.assertEqual((ctx.pays, ctx.awards), ([], []))
        self.assertEqual(f.book.deadlines(ep("2027-02-01 00:00:00")), [])

    def test_no_start_keeps_no_state(self):
        # 2026-12-20 (6.2): ship dark costs nothing: without a start the Book folds no line at all (2.9)
        ctx = Ctx(people(A, B, C))
        f = Feed({}, ctx)
        history(f, [A, B, C])
        f.run(B, R1, 200000, "2027-01-05 10:00:00")
        f.until("2027-02-01 00:00:00")
        self.assertTrue(f.book.dark)
        self.assertEqual((f.book.bests, f.book.rec, f.book.rv, f.book.heap), ({}, {}, {}, []))
        self.assertEqual(f.book.rivals(B, ep("2027-02-01 00:00:00")), [])

    def test_exports_need_enabled(self):
        ctx = Ctx(people(A, B, C))
        f = Feed(cfg(enabled=False), ctx)
        history(f, [A, B, C])
        f.until("2027-01-05 00:00:00")
        self.assertIsNone(f.book.public({}, ep("2027-01-05 00:00:00")))


class EmergentTest(unittest.TestCase):
    def world(self, **kw):
        ctx = Ctx(people(A, B, C, D, E), **kw)
        f = Feed(cfg(), ctx)
        history(f, [A, B, C, D])
        return ctx, f

    def item(self, f, rk=R1):
        iid = f.book.em_route.get(rk)
        return f.book.rows.get(iid) if iid else None

    def test_cold_start_opens_one_item_per_route(self):
        ctx, f = self.world()
        f.until("2027-01-04 00:00:01")
        it = self.item(f)
        self.assertIsNotNone(it)
        self.assertEqual((it["by"], it["terms"]["target_ms"]), (A, 250000))
        pub = f.book.public({}, ep("2027-01-04 00:01:00"))
        self.assertEqual(pub["records"][0]["item"], it["id"])
        self.assertEqual(pub["open"][0]["fmt"], "bounty")
        self.assertEqual(pub["open"][0]["point"], [100, -201])

    def test_take_pays_the_pair_weighted_bounty_and_chains(self):
        ctx, f = self.world()
        f.run(D, R1, 251500, "2027-01-04 10:00:00")         # a try (slower than the target)
        f.run(C, R1, 250500, "2027-01-04 10:05:00")         # a try
        f.run(C, R1, 250400, "2027-01-04 10:06:00")         # the same driver counts once
        ctx.weights[(C, B)] = Fraction(1, 2)
        iid = self.item(f)["id"]
        f.run(B, R1, 249700, "2027-01-04 11:00:00")         # 250000 - max(100, 250) = 249750: taken
        f.until("2027-01-04 11:00:01")
        paid = [p for p in ctx.pays if p["sid"] == B]
        self.assertEqual(len(paid), 1)
        self.assertEqual(paid[0]["money"], 200 + 50 + 25)
        self.assertEqual((paid[0]["public"], paid[0]["src"], paid[0]["route"]), (False, "challenge", "Challenge"))
        self.assertIn((B, "challenge", f"{iid}|mint|{B}", 275), ctx.awards)
        self.assertIn((B, A, "mint"), ctx.pairs)
        self.assertEqual(f.book.person_facts(B)["ch_retaken"], 1)
        self.assertEqual([x["kind"] for x in f.book.laurels(B)], ["retaken"])
        nxt = self.item(f)
        self.assertEqual((nxt["by"], nxt["terms"]["target_ms"]), (B, 249700))
        self.assertEqual(f.book.faults(), (0, ""))
        self.assertIn(B, f.book.drain_changed())
        self.assertEqual(f.book.drain_changed(), [])

    def test_a_record_below_the_margin_pays_nothing(self):
        ctx, f = self.world()
        old = self.item(f) or None
        f.until("2027-01-04 00:00:01")
        old = self.item(f)
        f.run(B, R1, 249900, "2027-01-04 11:00:00")         # a new record, but inside the margin
        f.until("2027-01-04 11:00:01")
        self.assertEqual([p for p in ctx.pays if p["sid"] == B], [])
        self.assertEqual(f.book.closed[old["id"]]["result"]["why"], "beaten by less than the margin: no bounty")
        self.assertEqual(self.item(f)["by"], B)               # the next item opens on the new record

    def test_a_late_run_changes_nothing(self):
        ctx, f = self.world()
        f.run(B, R1, 240000, "2027-01-04 11:00:00", seen="2027-01-04 11:20:00")     # seen - ts > grace (600 s)
        f.until("2027-01-04 12:00:00")
        self.assertEqual(ctx.pays, [])
        self.assertEqual(self.item(f)["by"], A)

    def test_due_inside_grace_still_takes(self):
        ctx, f = self.world()
        f.run(B, R1, 240000, "2027-01-04 11:00:00", seen="2027-01-04 11:09:00")
        f.until("2027-01-04 11:08:59")
        self.assertEqual(ctx.pays, [])                       # effects at due, not at ts
        f.until("2027-01-04 11:09:00")
        self.assertEqual(sum(p["money"] for p in ctx.pays if p["sid"] == B), 200)

    def test_defended_pays_the_holder_at_the_close(self):
        ctx, f = self.world()
        f.run(C, R1, 251000, "2027-01-05 10:00:00")
        f.run(D, R1, 252000, "2027-01-05 11:00:00")
        it = self.item(f)
        f.until(ch._ts_of(it["to"] + 599))
        self.assertEqual(ctx.pays, [])
        f.until(ch._ts_of(it["to"] + 600))
        self.assertEqual([(p["sid"], p["money"]) for p in ctx.pays], [(A, 100)])
        self.assertEqual(f.book.person_facts(A)["ch_defended"], 1)
        self.assertIn(f.book.deadlines(ep("2027-01-05 12:00:00"))[0] % 60, (0,))

    def test_top_ups_go_to_the_taker_or_back(self):
        ctx, f = self.world()
        iid = self.item(f)["id"] if self.item(f) else None
        f.until("2027-01-04 09:00:00")
        iid = self.item(f)["id"]
        f.act(E, "ch_fund", {"ch": iid, "amount": 1000}, "2027-01-04 09:30:00")
        self.assertEqual(ctx.people[E]["money"], 50000 - 1000)
        self.assertIn((E, "challenge", f"{iid}|pot|{E}", -1000), ctx.awards)
        with self.assertRaisesRegex(ValueError, "added to this bounty already"):
            f.act(E, "ch_fund", {"ch": iid, "amount": 1000}, "2027-01-04 09:31:00")
        f.run(B, R1, 249000, "2027-01-04 11:00:00")
        f.until("2027-01-04 11:00:01")
        self.assertEqual(ctx.people[B]["money"], 50000 + 200 + 1000)
        self.assertIn((B, "challenge", f"{iid}|win|{B}", 1000), ctx.awards)
        self.assertEqual(f.book.money_facts(E)["funded_paid"], 1000)

    def test_a_funder_who_takes_gets_the_pot_back_whole(self):
        ctx, f = self.world()
        f.until("2027-01-04 09:00:00")
        iid = self.item(f)["id"]
        f.act(B, "ch_fund", {"ch": iid, "amount": 1000}, "2027-01-04 09:30:00")
        f.act(E, "ch_fund", {"ch": iid, "amount": 2000}, "2027-01-04 09:31:00")
        f.run(B, R1, 249000, "2027-01-04 11:00:00")
        f.until("2027-01-04 11:00:01")
        self.assertEqual(ctx.people[B]["money"], 50000 + 200)
        self.assertEqual(ctx.people[E]["money"], 50000)

    def test_pioneer_after_the_part_start(self):
        ctx, f = self.world()
        f.run(E, R3, 300000, "2027-01-05 10:00:00")
        f.until("2027-01-05 10:00:01")
        self.assertEqual(f.book.person_facts(E)["ch_pioneer"], 1)
        self.assertEqual(f.book.person_facts(A)["ch_pioneer"], 0)      # R1 was pioneered before start
        pub = f.book.public({}, ep("2027-01-05 10:01:00"))
        self.assertEqual(pub["pioneers"][0]["driver"], "echo")
        self.assertIn(("Adenau Bergab", "alpha"), [(x["route"], x["driver"]) for x in pub["pioneers"]])  # before start

    def test_answer_back_for_a_rival(self):
        ctx, f = self.world()
        for i in range(2):                                   # 2 counted races = rival score 4
            f.race(f"2027-01-04 1{i}:00:00", [B, A])
        f.run(B, R2, 260000, "2027-01-04 15:00:00")
        f.run(A, R2, 261000, "2027-01-04 15:10:00")
        f.run(B, R2, 259000, "2027-01-04 16:00:00")          # B's old best 260000 -> no pass of A (A slower)
        f.run(A, R2, 258000, "2027-01-04 16:10:00")          # A passes B's 259000
        f.until("2027-01-04 16:10:01")
        mine = [r for r in f.book.rows.values() if r["fmt"] == "answer"]
        self.assertEqual([(r["for"], r["terms"]["target_ms"]) for r in mine], [(B, 258000)])
        doc = f.book.private(B, {}, ep("2027-01-04 16:11:00"))
        self.assertEqual(doc["personal"][0]["fmt"], "answer")
        f.run(B, R2, 257000, "2027-01-04 17:00:00")
        f.until("2027-01-04 17:00:01")
        self.assertEqual(f.book.person_facts(B)["ch_answered"], 1)
        self.assertEqual(ctx.pays, [])                       # recognition only


class GeneratedTest(unittest.TestCase):
    def snap(self, **kw):
        s = {"routes": [R1, R2, R3], "names": {R1: "Adenau", R2: "Wimbach", R3: "Breidscheid"},
             "recent": {R1: "2027-01-04", R2: "2027-01-04", R3: "2027-01-04"}, "records": {R1: 240000, R2: 250000},
             "holders": {R1: B, R2: B}, "mine": {R1: 250000, R2: 260000}, "medals": {}, "contract_routes": [R2],
             "mix": {"individual": 5}, "rivals": [], "events": [], "crew_act": None, "rp": False, "jobs_ok": False,
             "goal": None, "drift_on": False, "popular": [(3, R1), (2, R3)]}
        s.update(kw)
        return s

    def test_picks_are_pure_distinct_and_avoid_contract_routes(self):
        cs = ch.settings(cfg())
        for day in ("2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08"):
            a = ch.pick_rows(self.snap(), day, A, {}, cs)
            b = ch.pick_rows(self.snap(), day, A, {}, cs)
            self.assertEqual(a, b)
            self.assertLessEqual(len(a), 2)
            rks = [p["route_key"] for p in a if p["route_key"]]
            self.assertEqual(len(rks), len(set(rks)))
            self.assertNotIn(R2, rks)
            for p in a:
                self.assertIn(p["cat"], ch.CATS)
                self.assertLessEqual(len(p["title"]), 60)

    def test_pb_target_is_harder_than_my_best_and_easier_than_the_record(self):
        cs = ch.settings(cfg(picks={"weights": {"pb": 1, "medal": 0, "fresh": 0, "routes": 0, "race": 0}}))
        rows = ch.pick_rows(self.snap(), "2027-01-05", A, {}, cs)
        pb = [p for p in rows if p["tpl"] == "pb"]
        self.assertTrue(pb)
        self.assertEqual(pb[0]["target_ms"], 247500)        # ceil to 100 ms of 250000 x 99 %, above the record

    def test_hide_keeps_two_categories(self):
        self.assertEqual(len(ch._visible({"hide": ["individual", "social", "crew"]})), 2)

    def test_starter_picks(self):
        cs = ch.settings(cfg())
        rows = ch.starter_picks(self.snap(contract_routes=[R1]), "2027-01-05", E, cs)
        self.assertEqual([p["tpl"] for p in rows], ["fresh", "race"])
        self.assertEqual(rows[0]["route_key"], R3)          # the most popular route that is not a contract route

    def test_route_of_the_day_laurel(self):
        ctx = Ctx(people(A, B, C))
        f = Feed(cfg(), ctx)
        history(f, [A, B, C])
        ctx.contracts["2027-01-05"] = [{"slot": 1, "type": "finish_route", "route_key": R1, "route": "Adenau Bergab",
                                        "money": 400, "xp": 50, "done": {}}]
        f.run(B, R1, 251000, "2027-01-05 10:00:00")
        f.run(C, R1, 250500, "2027-01-05 11:00:00")
        f.run(B, R1, 250900, "2027-01-05 12:00:00")
        pub = f.book.public({}, ep("2027-01-05 12:01:00"))
        self.assertEqual([r["driver"] for r in pub["rotd"]["board"]], ["charlie", "bravo"])
        self.assertTrue(pub["rotd"]["laurel"])
        f.until("2027-01-06 00:09:59")
        self.assertEqual(f.book.person_facts(C)["ch_day_fastest"], 0)
        f.until("2027-01-06 00:10:00")
        self.assertEqual(f.book.person_facts(C)["ch_day_fastest"], 1)
        self.assertEqual(f.book.laurels(C)[0]["kind"], "day_fastest")
        me = f.book.private(B, {}, ep("2027-01-05 12:01:00"))
        self.assertIsNotNone(me)

    def test_prefs_from_the_next_day(self):
        ctx = Ctx(people(A, B, C))
        f = Feed(cfg(), ctx)
        history(f, [A, B, C])
        f.act(A, "ch_prefs", {"like": ["social"], "public": False}, "2027-01-05 10:00:00")
        self.assertEqual(f.book._pref(A, "like", ep("2027-01-05 23:00:00")), [])
        self.assertEqual(f.book._pref(A, "like", ep("2027-01-06 00:00:00")), ["social"])
        self.assertFalse(f.book._pref(A, "public", ep("2027-01-05 10:00:00")))
        with self.assertRaisesRegex(ValueError, "pick a route from the list"):
            f.act(A, "ch_prefs", {"fav": ["TIMEATTACK:zzzz"]}, "2027-01-05 10:01:00")


class TogetherTest(unittest.TestCase):
    def test_goal_formula(self):
        cs = ch.settings(cfg(community={"metrics": {"finishes": {"weight": 1, "per_head": 5, "min": 3},
                                                    "routes": {"weight": 0}, "races": {"weight": 0},
                                                    "pbs": {"weight": 0}}}))
        g = ch.goal_of_week("2027-01-11", {"active": 5, "last": {"finishes": 100}}, cs)
        self.assertEqual((g["metric"], g["target"], g["money"]), ("finishes", 50, 500))
        g = ch.goal_of_week("2027-01-11", {"active": 1, "last": {"finishes": 16}}, cs)
        self.assertEqual(g["target"], 18)                    # ceil(16 x 1.1), inside [15, 30]

    def test_reached_pays_journal_level_contributors_once(self):
        ctx = Ctx(people(A, B, C, D))
        c = cfg(community={"metrics": {"finishes": {"weight": 1, "per_head": 1, "min": 1}, "routes": {"weight": 0},
                                       "races": {"weight": 0}, "pbs": {"weight": 0}}})
        f = Feed(c, ctx)
        history(f, [A, B, C])
        ctx.low.add((D, "journal"))
        f.run(D, R1, 260000, "2027-01-04 09:00:00")
        f.run(A, R1, 255000, "2027-01-04 10:00:00")
        f.run(B, R1, 255000, "2027-01-04 11:00:00")
        self.assertEqual(ctx.pays, [])
        f.run(C, R1, 255000, "2027-01-04 12:00:00")
        f.until("2027-01-04 12:00:01")
        paid = sorted((p["sid"], p["money"]) for p in ctx.pays if "Together" in p["what"])
        self.assertEqual(paid, [(A, 500), (B, 500), (C, 500)])
        f.run(A, R1, 255000, "2027-01-04 13:00:00")
        ctx.low.discard((D, "journal"))
        f.run(D, R1, 255000, "2027-01-05 13:00:00")          # D reaches the level: paid at the next counted line
        f.until("2027-01-05 13:00:01")
        paid = sorted((p["sid"], p["money"]) for p in ctx.pays if "Together" in p["what"])
        self.assertEqual(paid, [(A, 500), (B, 500), (C, 500), (D, 500)])
        week = "2027-W01"
        self.assertIn((D, "challenge", f"together|{week}|{D}", 500), ctx.awards)
        self.assertEqual(f.book.person_facts(D)["ch_together"], 1)
        pub = f.book.public({}, ep("2027-01-05 14:00:00"))
        self.assertEqual(pub["together"]["state"], "done")


class PlayerTest(unittest.TestCase):
    def world(self):
        ctx = Ctx(people(A, B, C, D, E))
        f = Feed(cfg(emergent={"on": False}), ctx)
        history(f, [A, B, C, D])
        return ctx, f

    def test_time_challenge_escrow_first_mode(self):
        ctx, f = self.world()
        entry, msg = f.act(A, "ch_create", {"fmt": "time", "route": R1, "target": 250050, "mins": 120, "prize": 1000},
                           "2027-01-05 10:00:00")
        iid = entry["ch"]
        self.assertEqual(entry["terms"]["target_ms"], 250000)              # whole 100 ms
        self.assertEqual(ctx.people[A]["money"], 49000)
        self.assertIn((A, "challenge", f"{iid}|hold", -1000), ctx.awards)
        f.act(B, "ch_enter", {"ch": iid}, "2027-01-05 10:05:00")
        f.run(B, R1, 249900, "2027-01-05 10:30:00")
        f.until("2027-01-05 10:30:01")
        self.assertEqual(ctx.people[B]["money"], 51000)
        self.assertIn((B, "challenge", f"{iid}|win|{B}", 1000), ctx.awards)
        self.assertEqual(f.book.person_facts(A)["ch_played_mine"], 1)
        self.assertEqual(f.book.faults(), (0, ""))

    def test_unclaimed_prize_back_and_cancel_rules(self):
        ctx, f = self.world()
        entry, _ = f.act(A, "ch_create", {"fmt": "route", "route": R1, "mins": 60, "prize": 600}, "2027-01-05 10:00:00")
        f.act(B, "ch_enter", {"ch": entry["ch"]}, "2027-01-05 10:05:00")
        with self.assertRaisesRegex(ValueError, "somebody entered already"):
            f.act(A, "ch_cancel", {"ch": entry["ch"]}, "2027-01-05 10:06:00")
        f.until("2027-01-05 11:10:00")
        self.assertEqual(ctx.people[A]["money"], 50000)
        self.assertIn((A, "challenge", f'{entry["ch"]}|back|{A}', 600), ctx.awards)

    def test_check_messages(self):
        ctx, f = self.world()
        with self.assertRaisesRegex(ValueError, "drive it yourself first"):
            f.act(E, "ch_create", {"fmt": "time", "route": R1, "target": 300000, "mins": 60}, "2027-01-05 10:00:00")
        with self.assertRaisesRegex(ValueError, "set a time you have driven"):
            f.act(A, "ch_create", {"fmt": "time", "route": R1, "target": 200000, "mins": 60}, "2027-01-05 10:00:00")
        with self.assertRaisesRegex(ValueError, "pick another title"):
            f.act(A, "ch_create", {"fmt": "route", "route": R1, "mins": 60, "title": "go to www.x.com"},
                  "2027-01-05 10:00:00")
        with self.assertRaisesRegex(ValueError, "coming in a later update"):
            f.act(A, "ch_create", {"fmt": "route", "route": R1, "mins": 60, "fee": 100}, "2027-01-05 10:00:00")
        with self.assertRaisesRegex(ValueError, "a challenge runs 30 minutes to 7 days"):
            f.act(A, "ch_create", {"fmt": "route", "route": R1, "mins": 10}, "2027-01-05 10:00:00")
        ctx.low.add((E, "drive"))
        with self.assertRaisesRegex(ValueError, "3rd driving day"):
            f.act(E, "ch_create", {"fmt": "route", "route": R1, "mins": 60}, "2027-01-05 10:00:00")

    def test_staked_duel_and_one_counted_duel_per_pair_per_day(self):
        ctx, f = self.world()
        for k, (h0, ma, mb) in enumerate(((10, 249000, 249500), (13, 249100, 249600))):
            entry, msg = f.act(A, "ch_create", {"fmt": "duel", "to": "bravo", "route": R1, "mins": 60, "stake": 1000},
                               f"2027-01-05 {h0}:00:00")
            iid = entry["ch"]
            self.assertTrue(f.book.busy(A))
            with self.assertRaisesRegex(ValueError, "finish or cancel your open bet or duel first"):
                f.act(A, "ch_create", {"fmt": "duel", "to": "charlie", "route": R1, "mins": 60, "stake": 500},
                      f"2027-01-05 {h0}:01:00")
            f.act(B, "ch_accept", {"ch": iid}, f"2027-01-05 {h0}:05:00")
            f.run(A, R1, ma, f"2027-01-05 {h0}:20:00")
            f.run(B, R1, mb, f"2027-01-05 {h0}:25:00")
            f.until(f"2027-01-05 {h0 + 1}:10:00")
            self.assertIn((A, "challenge", f"{iid}|win|{A}", 1000), ctx.awards)
            self.assertIn((A, "challenge", f"{iid}|back|{A}", 1000), ctx.awards)
        self.assertEqual(ctx.people[A]["money"], 52000)
        self.assertEqual(ctx.people[B]["money"], 48000)
        self.assertEqual(f.book.person_facts(A)["ch_duels_won"], 1)          # REVIEW_62 #31
        key = (A, B) if A < B else (B, A)
        self.assertEqual(sum(1 for x in f.book.rv[key]["ev"] if x[1] == "duel"), 1)
        self.assertEqual(f.book.offers(A, "2027-01-05"), (2, {B: 2}))
        self.assertEqual(f.book.faults(), (0, ""))

    def test_duel_lapses_and_one_driver_only(self):
        ctx, f = self.world()
        entry, _ = f.act(A, "ch_create", {"fmt": "duel", "to": "bravo", "route": R1, "mins": 60, "stake": 700},
                         "2027-01-05 10:00:00")
        f.until("2027-01-05 10:30:00")                       # accept_by = end - 30 min
        self.assertEqual(ctx.people[A]["money"], 50000)
        entry, _ = f.act(A, "ch_create", {"fmt": "duel", "to": "bravo", "route": R1, "mins": 60, "stake": 700},
                         "2027-01-05 12:00:00")
        f.act(B, "ch_accept", {"ch": entry["ch"]}, "2027-01-05 12:01:00")
        f.run(A, R1, 249000, "2027-01-05 12:20:00")
        f.until("2027-01-05 13:10:00")
        self.assertEqual((ctx.people[A]["money"], ctx.people[B]["money"]), (50000, 50000))
        self.assertEqual(f.book.person_facts(A)["ch_duels_won"], 0)

    def test_money_off_row_returns_holds_and_mod_void(self):
        ctx = Ctx(people(A, B, C, D))
        f = Feed(cfg(emergent={"on": False}, changes=[{"from": "2027-01-05 12:00:00", "money": False}]), ctx)
        history(f, [A, B, C, D])
        entry, _ = f.act(A, "ch_create", {"fmt": "route", "route": R1, "mins": 600, "prize": 800},
                         "2027-01-05 10:00:00")
        f.until("2027-01-05 12:00:00")
        self.assertEqual(ctx.people[A]["money"], 50000)
        with self.assertRaisesRegex(ValueError, "challenge prizes are paused"):
            f.act(A, "ch_create", {"fmt": "route", "route": R1, "mins": 60, "prize": 800}, "2027-01-05 12:30:00")


class CrewTest(unittest.TestCase):
    def meet(self, crews, act=False):
        ctx = Ctx(people(A, B, C, D), crews=crews, act=act)
        f = Feed(cfg(emergent={"on": False}), ctx)
        history(f, [A, B, C, D])
        start = ep("2027-01-05 20:00:00")
        f.ledger("ch_create", A, "2027-01-05 10:00:00", ch="0123456789", fmt="meet", scope="open", crew="c1",
                 crews=[], vs="", terms={"x": 10, "z": 20, "r": 100, "pay": 200, "need_min": 10},
                 prize=0, stake=0, title="Friday meet", **{"from": start, "to": start + 3600})
        return ctx, f, start

    def test_meet_check_in_attendance_and_pay_through_act(self):
        crews = Crews({A: "c1", B: "c1", C: "c2"})
        ctx, f, start = self.meet(crews, act=True)
        f.ledger("ch_rsvp", B, "2027-01-05 18:00:00", ch="0123456789", going=True)     # too early: no check-in
        f.ledger("ch_rsvp", C, "2027-01-05 19:50:00", ch="0123456789", going=True)
        f.ledger("ch_att", C, "2027-01-05 20:40:00", ch="0123456789", mins=30, active=0, first=start - 60,
                 last=start + 1800, wp=0, done=0)
        f.ledger("ch_att", B, "2027-01-05 20:40:00", ch="0123456789", mins=30, active=0, first=start - 60,
                 last=start + 1800, wp=0, done=0)
        ev = f.book.site_events(start + 60)
        self.assertEqual(ev[0]["in"], [ch._pk(C)])
        self.assertIsNone(STEAM.search(json.dumps(ev)))
        f.until("2027-01-05 21:09:59")
        self.assertEqual(ctx.acts, [])
        f.until("2027-01-05 21:10:00")
        self.assertEqual([(s, k, m) for s, k, m, _ in ctx.acts], [(C, "event", 200)])
        info = ctx.acts[0][3]
        self.assertEqual((info["route"], info["src"], info["kind"], info["seen"]), ("Crew event", "crew_event", "attend",
                                                                                     True))
        self.assertEqual(ctx.events[0]["attendees"], [C])
        self.assertIn((C, "challenge", f"0123456789|crew|{C}", 200), ctx.awards)

    def test_meet_pay_without_act(self):
        crews = Crews({A: "c1", C: "c2"})
        ctx, f, start = self.meet(crews)
        f.ledger("ch_rsvp", C, "2027-01-05 19:50:00", ch="0123456789", going=True)
        f.ledger("ch_att", C, "2027-01-05 20:40:00", ch="0123456789", mins=30, active=0, first=start - 60,
                 last=start + 1800, wp=0, done=0)
        f.until("2027-01-05 21:10:00")
        self.assertEqual([(p["sid"], p["money"], p["route"], p["src"], p["public"]) for p in ctx.pays],
                         [(C, 200, "Crew event", "crew_event", False)])

    def test_k48b_crew_holds_fold_without_the_crewbook(self):
        ctx = Ctx(people(A, B, C, D))
        f = Feed(cfg(emergent={"on": False}), ctx)
        history(f, [A, B, C, D])
        start = ep("2027-01-05 20:00:00")
        f.ledger("ch_create", A, "2027-01-05 10:00:00", ch="aaaaaaaaaa", fmt="race", scope="open", crew="c1", crews=[],
                 vs="", terms={"route": R1}, prize=1500, stake=0, title="Club race",
                 **{"from": start, "to": start + 1800})
        self.assertEqual(ctx.people[A]["money"], 48500)
        f.until("2027-01-06 12:00:00")
        self.assertEqual(ctx.people[A]["money"], 48500)                      # held: the decision waits
        self.assertEqual(f.book.money_facts(A)["held"], 1500)
        self.assertTrue(f.book.rows["aaaaaaaaaa"]["waiting"])
        self.assertEqual(f.book.faults(), (0, ""))

    def test_crew_race_prize_with_the_crewbook(self):
        crews = Crews({A: "c1", B: "c1", C: "c1"})
        ctx = Ctx(people(A, B, C, D), crews=crews)
        f = Feed(cfg(emergent={"on": False}), ctx)
        history(f, [A, B, C, D])
        start = ep("2027-01-05 20:00:00")
        f.ledger("ch_create", A, "2027-01-05 10:00:00", ch="aaaaaaaaaa", fmt="race", scope="open", crew="c1", crews=[],
                 vs="", terms={"route": R1}, prize=1500, stake=0, title="Club race",
                 **{"from": start, "to": start + 1800})
        f.ledger("ch_enter", B, "2027-01-05 11:00:00", ch="aaaaaaaaaa")
        f.ledger("ch_enter", C, "2027-01-05 11:01:00", ch="aaaaaaaaaa")
        f.race("2027-01-05 20:10:00", [C, B, D])
        f.until("2027-01-05 21:20:00")                       # end + race_after (30 min) + decide_s (10 min)
        self.assertEqual(ctx.people[C]["money"], 51500)
        self.assertIn((C, "challenge", f"aaaaaaaaaa|win|{C}", 1500), ctx.awards)
        self.assertEqual(crews.results[0]["result"]["by"], [C, B])


class CrewFlowTest(unittest.TestCase):
    """Crew rows made through check() (the website path), with the CrewBook stand-in."""

    def world(self, members):
        crews = Crews(members)
        ctx = Ctx(people(A, B, C, D, E), crews=crews)
        f = Feed(cfg(emergent={"on": False}), ctx)
        history(f, [A, B, C, D])
        return crews, ctx, f

    def test_meet_made_checked_in_and_attended_through_check(self):
        crews, ctx, f = self.world({A: "c1", B: "c1", C: "c2"})
        start = ep("2027-01-05 20:00:00")
        entry, msg = f.act(A, "ch_create", {"fmt": "meet", "scope": "open", "start": start, "mins": 60, "x": 10,
                                            "z": 20, "title": "Friday meet"}, "2027-01-05 10:00:00")
        iid = entry["ch"]
        self.assertEqual((entry["terms"]["pay"], entry["terms"]["need_min"]), (200, 10))
        _, msg = f.act(C, "ch_rsvp", {"ch": iid, "going": True}, "2027-01-05 19:50:00")
        self.assertIn("checked in", msg)
        with self.assertRaisesRegex(ValueError, "no check-in for that event"):
            f.act(B, "ch_att", {"ch": iid, "mins": 5, "first": start, "last": start + 600}, "2027-01-05 20:20:00")
        f.act(C, "ch_att", {"ch": iid, "mins": 25, "active": 0, "first": start - 60, "last": start + 1500, "wp": 0},
              "2027-01-05 20:30:00")
        with self.assertRaisesRegex(ValueError, "nothing new"):
            f.act(C, "ch_att", {"ch": iid, "mins": 25, "first": start - 60, "last": start + 1500},
                  "2027-01-05 20:31:00")
        pub = f.book.public({}, start + 1800)
        self.assertEqual([(e["id"], e["going"]) for e in pub["events"]], [(iid, 1)])
        me = f.book.private(C, {}, start + 1800)
        self.assertEqual([g["id"] for g in me["going"]], [iid])
        self.assertTrue(me["going"][0]["in"])
        self.assertIsNone(STEAM.search(json.dumps([pub, me])))
        f.until("2027-01-05 21:10:00")
        self.assertEqual([(p["sid"], p["money"], p["src"]) for p in ctx.pays], [(C, 200, "crew_event")])
        self.assertEqual(f.book.closed[iid]["state"], "held")

    def test_versus_time_stakes_split_by_the_winning_roster(self):
        crews, ctx, f = self.world({A: "c1", B: "c1", C: "c2", D: "c2"})
        start = ep("2027-01-05 20:00:00")
        entry, _ = f.act(A, "ch_create", {"fmt": "vs", "vs": "c2", "kind": "time", "route": R1, "start": start,
                                          "mins": 60, "n": 2, "stake": 1000}, "2027-01-05 10:00:00")
        iid = entry["ch"]
        with self.assertRaisesRegex(ValueError, "not offered to your crew"):
            f.act(B, "ch_accept", {"ch": iid}, "2027-01-05 10:01:00")
        f.act(C, "ch_accept", {"ch": iid}, "2027-01-05 11:00:00")
        f.act(A, "ch_roster", {"ch": iid, "names": ["alpha", "bravo"]}, "2027-01-05 12:00:00")
        with self.assertRaisesRegex(ValueError, "is not in your crew"):
            f.act(C, "ch_roster", {"ch": iid, "names": ["charlie", "alpha"]}, "2027-01-05 12:01:00")
        f.act(C, "ch_roster", {"ch": iid, "names": ["charlie", "delta"]}, "2027-01-05 12:02:00")
        for sid, ms, mm in ((A, 249000, 10), (C, 250000, 20), (B, 251000, 30), (D, 252000, 40)):
            f.run(sid, R1, ms, f"2027-01-05 20:{mm}:00")
        f.until("2027-01-05 21:10:00")
        row = f.book.closed[iid]
        self.assertEqual((row["state"], row["points"]), ("won", {"a": 16, "b": 13}))
        money = {s: ctx.people[s]["money"] for s in (A, B, C, D)}
        self.assertEqual(money, {A: 50000, B: 51000, C: 49000, D: 50000})
        self.assertIn((A, "challenge", f"{iid}|back|{A}", 500), ctx.awards)
        self.assertIn((B, "challenge", f"{iid}|win|{B}", 1000), ctx.awards)

    def test_versus_walkover_returns_the_stakes(self):
        crews, ctx, f = self.world({A: "c1", B: "c1", C: "c2", D: "c2"})
        ctx.low.add((D, "drive"))
        start = ep("2027-01-05 20:00:00")
        entry, _ = f.act(A, "ch_create", {"fmt": "vs", "vs": "c2", "kind": "time", "route": R1, "start": start,
                                          "mins": 60, "n": 2, "stake": 1000}, "2027-01-05 10:00:00")
        f.act(C, "ch_accept", {"ch": entry["ch"]}, "2027-01-05 11:00:00")
        f.act(A, "ch_roster", {"ch": entry["ch"], "names": ["alpha", "bravo"]}, "2027-01-05 12:00:00")
        f.act(C, "ch_roster", {"ch": entry["ch"], "names": ["charlie", "delta"]}, "2027-01-05 12:02:00")
        f.until("2027-01-05 20:00:00")
        row = f.book.closed[entry["ch"]]
        self.assertEqual((row["state"], row["result"]["by"]), ("walkover", ["c1"]))
        self.assertEqual({s: ctx.people[s]["money"] for s in (A, C)}, {A: 50000, C: 50000})

    def test_crew_goal_snapshot_and_completion(self):
        crews, ctx, f = self.world({A: "c1", B: "c1", C: "c2"})
        start = ep("2027-01-05 20:00:00")
        entry, _ = f.act(A, "ch_create", {"fmt": "goal", "metric": "finishes", "per_head": 5, "start": start,
                                          "days": 1}, "2027-01-05 10:00:00")
        with self.assertRaisesRegex(ValueError, "at least 5 route finishes per driver"):
            f.act(A, "ch_create", {"fmt": "goal", "metric": "finishes", "per_head": 2, "start": start, "days": 1},
                  "2027-01-05 10:01:00")
        f.until("2027-01-05 20:00:00")
        row = f.book.rows[entry["ch"]]
        self.assertEqual((row["members"], row["terms"]["target"]), ([A, B], 10))
        for i in range(5):
            f.run(A, R1, 255000, f"2027-01-05 21:{i:02d}:00")
            f.run(B, R1, 255000, f"2027-01-05 22:{i:02d}:00")
            f.run(C, R1, 255000, f"2027-01-05 23:{i:02d}:00")
        f.until("2027-01-06 20:10:00")
        self.assertTrue(crews.results[-1]["completed"])
        self.assertEqual(crews.results[-1]["tally"], {A: 5, B: 5})
        self.assertEqual((crews.results[-1]["result"]["ok"], crews.results[-1]["result"]["by"]), (True, [A, B]))

    def test_rows_reach_the_crewbook_in_its_shape(self):
        """B3's fixtures62/crews_c2.json row_keys_read: the maker in sid (by is the crew id), att with the check-in,
        result.by, accepted, ev; on_result once per row."""
        crews, ctx, f = self.world({A: "c1", B: "c1", C: "c2"})
        start = ep("2027-01-05 20:00:00")
        entry, _ = f.act(A, "ch_create", {"fmt": "meet", "scope": "open", "start": start, "mins": 60, "x": 10,
                                          "z": 20, "title": "Friday meet"}, "2027-01-05 10:00:00")
        iid = entry["ch"]
        v = crews.views[0]
        self.assertEqual((v["id"], v["by"], v["sid"], v["ev"], v["accepted"], v["declined"], v["state"]),
                         (iid, "c1", A, "create", [], [], "upcoming"))
        self.assertNotIn("held", v)
        f.act(C, "ch_rsvp", {"ch": iid, "going": True}, "2027-01-05 19:50:00")
        f.act(C, "ch_att", {"ch": iid, "mins": 25, "active": 0, "first": start - 60, "last": start + 1500, "wp": 0},
              "2027-01-05 20:30:00")
        f.until("2027-01-05 23:00:00")
        self.assertEqual(len(crews.results), 1)
        r = crews.results[0]
        self.assertEqual((r["sid"], r["ev"], r["result"]["by"]), (A, "result", [C]))
        self.assertEqual(r["att"][C]["checkin"], ep("2027-01-05 19:50:00"))
        self.assertTrue(r["att"][C]["attended"])
        json.dumps(r)                                    # no sets: crews2 may copy or store it

    def test_joint_event_named_crew_accepts_before_its_members_count(self):
        """crews scope (crews2 C-scopes, X18): a named crew sees and joins only after a member with the events right
        accepted by start - 30 min; the answer reaches the CrewBook as accepted."""
        crews, ctx, f = self.world({A: "c1", B: "c1", C: "c2", D: "c2", E: "c3"})
        start = ep("2027-01-05 20:00:00")
        entry, _ = f.act(A, "ch_create", {"fmt": "meet", "scope": "crews", "crews": ["c2", "c3"], "start": start,
                                          "mins": 60, "x": 10, "z": 20, "title": "Joint meet"}, "2027-01-05 10:00:00")
        iid = entry["ch"]
        with self.assertRaisesRegex(ValueError, "not open to you"):
            f.act(D, "ch_rsvp", {"ch": iid, "going": True}, "2027-01-05 11:00:00")
        self.assertEqual([i["id"] for i in f.book.private(D, {}, ep("2027-01-05 11:00:00"))["invites"]], [iid])
        self.assertEqual(f.book.private(D, {}, ep("2027-01-05 11:00:00"))["invites"][0]["by"], "C1")
        self.assertEqual(f.book.private(D, {}, ep("2027-01-05 11:00:00"))["crew_events"], [])
        with self.assertRaisesRegex(ValueError, "not offered to your crew"):
            f.act(B, "ch_accept", {"ch": iid}, "2027-01-05 11:00:00")
        _, msg = f.act(C, "ch_accept", {"ch": iid}, "2027-01-05 12:00:00")
        self.assertIn("joint event accepted", msg)
        with self.assertRaisesRegex(ValueError, "answered already"):
            f.act(D, "ch_accept", {"ch": iid}, "2027-01-05 12:01:00")
        f.act(E, "ch_decline", {"ch": iid}, "2027-01-05 12:02:00")
        self.assertEqual((f.book.rows[iid]["acc"], f.book.rows[iid]["dec"]), (["c2"], ["c3"]))
        self.assertEqual([(v["ev"], v["accepted"], v["declined"]) for v in crews.views[1:]],
                         [("accept", ["c2"], []), ("decline", ["c2"], ["c3"])])
        _, msg = f.act(D, "ch_rsvp", {"ch": iid, "going": True}, "2027-01-05 19:50:00")
        self.assertIn("checked in", msg)
        with self.assertRaisesRegex(ValueError, "not open to you"):
            f.act(E, "ch_rsvp", {"ch": iid, "going": True}, "2027-01-05 19:51:00")
        self.assertEqual([e["title"] for e in f.book.private(D, {}, start)["crew_events"]], ["Joint meet"])
        self.assertEqual(f.book.private(D, {}, start)["invites"], [])

    def test_joint_event_answers_close_30_minutes_before_the_start(self):
        crews, ctx, f = self.world({A: "c1", C: "c2"})
        start = ep("2027-01-05 20:00:00")
        entry, _ = f.act(A, "ch_create", {"fmt": "meet", "scope": "crews", "crews": ["c2"], "start": start, "mins": 60,
                                          "x": 10, "z": 20}, "2027-01-05 10:00:00")
        with self.assertRaisesRegex(ValueError, "30 minutes before the start"):
            f.act(C, "ch_accept", {"ch": entry["ch"]}, "2027-01-05 19:31:00")
        crews.rights = False
        with self.assertRaisesRegex(ValueError, "events right"):
            f.act(C, "ch_accept", {"ch": entry["ch"]}, "2027-01-05 19:00:00")
        f.ledger("ch_accept", C, "2027-01-05 19:00:00", ch=entry["ch"], stake=0)     # an old app's entry: the fold
        self.assertEqual(f.book.rows[entry["ch"]]["acc"], [])                         # re-checks the right

    def test_versus_answers_and_points_reach_the_crewbook(self):
        crews, ctx, f = self.world({A: "c1", B: "c1", C: "c2", D: "c2"})
        start = ep("2027-01-05 20:00:00")
        entry, _ = f.act(A, "ch_create", {"fmt": "vs", "vs": "c2", "kind": "time", "route": R1, "start": start,
                                          "mins": 60, "n": 2}, "2027-01-05 10:00:00")
        iid = entry["ch"]
        inv = f.book.private(C, {}, ep("2027-01-05 10:30:00"))["invites"]
        self.assertEqual([(i["id"], i["fmt"], i["by"]) for i in inv], [(iid, "vs", "C1")])
        f.act(C, "ch_accept", {"ch": iid}, "2027-01-05 11:00:00")
        f.act(A, "ch_roster", {"ch": iid, "names": ["alpha", "bravo"]}, "2027-01-05 12:00:00")
        f.act(C, "ch_roster", {"ch": iid, "names": ["charlie", "delta"]}, "2027-01-05 12:02:00")
        self.assertEqual([(v["ev"], v["accepted"]) for v in crews.views], [("create", []), ("accept", ["c2"]),
                                                                           ("roster", ["c2"]), ("roster", ["c2"])])
        self.assertEqual(crews.views[-1]["rosters"], {"c1": [A, B], "c2": [C, D]})
        ce = f.book.private(C, {}, ep("2027-01-05 12:30:00"))["crew_events"]
        self.assertEqual([(e["vs"], e["roster"]) for e in ce], [("C1", ["charlie", "delta"])])
        for sid, ms, mm in ((A, 249000, 10), (C, 250000, 20), (B, 251000, 30), (D, 252000, 40)):
            f.run(sid, R1, ms, f"2027-01-05 20:{mm}:00")
        f.until("2027-01-05 21:10:00")
        self.assertEqual(len(crews.results), 1)
        self.assertEqual(crews.results[0]["result"]["points"], {"c1": 16, "c2": 13})

    def test_versus_lapse_and_walkover_reach_the_crewbook_once(self):
        crews, ctx, f = self.world({A: "c1", B: "c1", C: "c2", D: "c2"})
        start = ep("2027-01-05 20:00:00")
        lapse, _ = f.act(A, "ch_create", {"fmt": "vs", "vs": "c2", "kind": "time", "route": R1, "start": start,
                                          "mins": 60, "n": 2}, "2027-01-05 10:00:00")
        ctx.low.add((D, "drive"))
        wo, _ = f.act(B, "ch_create", {"fmt": "vs", "vs": "c2", "kind": "time", "route": R1, "start": start + 7200,
                                       "mins": 60, "n": 2}, "2027-01-05 10:05:00")
        f.act(C, "ch_accept", {"ch": wo["ch"]}, "2027-01-05 11:00:00")
        f.act(A, "ch_roster", {"ch": wo["ch"], "names": ["alpha", "bravo"]}, "2027-01-05 12:00:00")
        f.act(C, "ch_roster", {"ch": wo["ch"], "names": ["charlie", "delta"]}, "2027-01-05 12:02:00")
        f.until("2027-01-06 12:00:00")
        got = sorted((r["id"], r["result"]["why"], r["accepted"]) for r in crews.results)
        self.assertEqual(got, sorted([(lapse["ch"], "not accepted in time", []), (wo["ch"], "walkover", ["c2"])]))

    def test_report_counts_only(self):
        crews, ctx, f = self.world({A: "c1"})
        f.run(A, R1, 255000, "2027-01-05 10:00:00")
        lines = ch.report({"c2_book": f.book, "now": ep("2027-01-05 12:00:00")})
        self.assertTrue(lines[0].startswith("challenges report"))
        self.assertIsNone(STEAM.search("\n".join(lines)))


class ExportTest(unittest.TestCase):
    def busy_world(self):
        ctx = Ctx(people(A, B, C, D, E, F))
        f = Feed(cfg(), ctx)
        history(f, [A, B, C, D, E])
        for i in range(2):
            f.act([A, B][i], "ch_create", {"fmt": "route", "route": R1, "mins": 600, "prize": 500,
                                           "title": f"Long title number {i} for the list"}, f"2027-01-05 08:0{i}:00")
        for i in range(30):
            f.run([A, B, C, D, E][i % 5], R1 if i % 2 else R2, 252000 + i,
                  f"2027-01-05 {10 + i // 6:02d}:{(i % 6) * 10:02d}:00")
        return ctx, f

    def test_no_steam_id_and_sizes(self):
        ctx, f = self.busy_world()
        now = ep("2027-01-05 20:00:00")
        pub = f.book.public({}, now)
        raw = json.dumps(pub)
        self.assertIsNone(STEAM.search(raw))
        self.assertLessEqual(len(ch._dumps(pub).encode()), ch.PUBLIC_MAX_BYTES)
        for s in (A, B, F):
            me = f.book.private(s, {}, now)
            self.assertLessEqual(len(ch._dumps(me).encode()), ch.PRIVATE_MAX_BYTES)
            self.assertIsNone(STEAM.search(json.dumps(me)))
        self.assertEqual(sorted(f.book.person_facts(A)), sorted(ch.FACT_IDS))

    def test_deadlines_whole_minutes_never_a_row_from(self):
        ctx = Ctx(people(A, B, C, D))
        f = Feed(cfg(emergent={"on": False}, changes=[{"from": "2027-01-05 10:00:30", "money": True}]), ctx)
        history(f, [A, B, C, D])
        entry, _ = f.act(A, "ch_create", {"fmt": "route", "route": R1, "mins": 30}, "2027-01-05 09:00:00")
        d = f.book.deadlines(ep("2027-01-05 09:00:00"))
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0] % 60, 0)
        self.assertEqual(d[0], int(ep("2027-01-05 09:40:00")))              # to + grace, not the 10:00:30 row

    def test_same_inputs_same_bytes(self):
        out = []
        for _ in range(2):
            ctx, f = self.busy_world()
            now = ep("2027-01-05 20:00:00")
            out.append(ch._dumps([f.book.public({}, now), f.book.private(A, {}, now), ctx.pays, ctx.awards]))
        self.assertEqual(out[0], out[1])

    def test_hash_seed_independent(self):
        code = ("import importlib.util,sys,json;sys.path.insert(0,{h!r});"
                "import test_evo_challenges as t;"
                "c,f=t.ExportTest('test_same_inputs_same_bytes').busy_world();n=t.ep('2027-01-05 20:00:00');"
                "print(t.ch._dumps([f.book.public({{}},n),f.book.private(t.A,{{}},n)]))").format(h=HERE)
        outs = []
        for seed in ("1", "2"):
            env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONUTF8="1")
            outs.append(subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, env=env, cwd=HERE,
                                       timeout=120).stdout)
        self.assertTrue(outs[0])
        self.assertEqual(outs[0], outs[1])

    def test_old_apps_ignore_new_keys_shape(self):
        ctx, f = self.busy_world()
        pub = f.book.public({}, ep("2027-01-05 20:00:00"))
        for k in ("v", "parts", "rules", "rotd", "open", "list", "records", "together", "events", "recent", "pioneers"):
            self.assertIn(k, pub)
        self.assertEqual(pub["v"], 1)



class PerfShapeTest(unittest.TestCase):
    """2026-12-20 (6.2): the 2.9 shortcuts give the same answers as the plain definitions."""

    def test_rival_table_matches_a_scan_of_the_events(self):
        import random
        rnd = random.Random(7)
        b = ch.Book(ch.settings(cfg()), Ctx(people(A, B, C, D, E)))
        sids = [A, B, C, D, E]
        t = ep("2027-01-04 08:00:00")
        b.advance(t)
        r = b.R(t)["rivals"]
        kinds = (("race", 2), ("duel", 2), ("record", 3), ("drag", 1), ("pass", 1))
        for step in range(1500):
            t += rnd.choice((60, 600, 3600, 4 * 3600, 20 * 3600))
            x, y = rnd.sample(sids, 2)
            kind, w = rnd.choice(kinds)
            b._rival(x, y, t, kind, rnd.choice((x, y, None)), w)
            if step % 7 == 0:
                q = rnd.choice(sids)
                self.assertEqual(b.rivals(q, t), b._rivals_scan(q, t, r), step)
            if step % 50 == 0:                  # a query before the table's time takes the scan
                q, back = rnd.choice(sids), t - rnd.choice((3600, 5 * 86400))
                self.assertEqual(b.rivals(q, back), b._rivals_scan(q, back, r), step)
        later = t + 40 * 86400                  # everything left the 30-day window
        self.assertEqual([b.rivals(q, later) for q in sids], [[] for _ in sids])

    def test_fast_timestamps_match_the_engine_epoch(self):
        b = ch.Book(ch.settings(cfg()), Ctx({}))
        t = ep("2027-01-01 00:00:00")
        for i in range(0, 366 * 24 * 4):        # every 15 minutes of a year, both clock changes included
            ts = ch._ts_of(t + i * 900 + 7)
            self.assertEqual(b._tse(ts), ch._ts_epoch(ts), ts)
        for ts in ("2027-03-28 02:30:00", "2027-10-31 02:30:00", "2027-02-30 10:00:00", "2027-01-04 24:00:00",
                   "2027-01-04 10:00", "2027-01-04T10:00:00", "garbage", "2027-01-04 10:00:00.250"):
            self.assertEqual(b._tse(ts), ch._ts_epoch(ts), ts)

    def test_r10_bench_runs_without_faults_on_a_small_year(self):
        runs, secs, faults = ch.r10_bench(days=9, drivers=6, per_day=5, routes=7)
        self.assertEqual((runs, faults), (9 * 6 * 5, 0))

    def test_switch_table_follows_the_dated_rows_and_part_starts(self):
        c = cfg(community={"on": True, "start": "2027-01-11"})
        c["challenges"]["changes"] = [{"from": "2027-02-01 12:00:00", "emergent": {"on": False}},
                                      {"from": "2027-03-01 00:00:00", "emergent": {"on": True, "start": "2027-03-08"}}]
        s = ch.settings(c)
        on = s["on"]
        self.assertFalse(on("emergent", ep("2027-01-03 23:59:59")))       # before start
        self.assertTrue(on("emergent", ep("2027-01-04 00:00:00")))
        self.assertFalse(on("community", ep("2027-01-10 23:59:59")))      # the block's own start
        self.assertTrue(on("community", ep("2027-01-11 00:00:00")))
        self.assertTrue(on("emergent", ep("2027-02-01 11:59:59")))
        self.assertFalse(on("emergent", ep("2027-02-01 12:00:00")))       # a dated row switches it off
        self.assertFalse(on("emergent", ep("2027-03-07 23:59:59")))       # on again, from its new start
        self.assertTrue(on("emergent", ep("2027-03-08 00:00:00")))
        self.assertFalse(on("nosuchpart", ep("2027-03-08 00:00:00")))
        self.assertEqual(s["part_start"]["community"], ep("2027-01-11 00:00:00"))


class ReviewFixTest(unittest.TestCase):
    """2026-12-20 (6.2) review of B5: check() refuses what the fold would drop (a player must never read "done" for
    an entry the Book ignores), money:false keeps first-mode rows running, and no public row carries a raw Steam ID."""

    def bounty(self):
        ctx = Ctx(people(A, B, C, D, E, F))
        f = Feed(cfg(), ctx)
        history(f, [A, B, C, D])
        f.until("2027-01-04 09:00:00")
        iid = f.book.em_route[R1]
        return ctx, f, iid

    def test_fund_refused_in_check_when_the_fold_would_drop_it(self):
        ctx, f, iid = self.bounty()
        for k, (s, amount) in enumerate(((C, 600), (D, 4500), (E, 4500))):
            f.act(s, "ch_fund", {"ch": iid, "amount": amount}, f"2027-01-04 09:3{k}:00")
        with self.assertRaisesRegex(ValueError, "the pot is full"):    # 9,600 - 600 + 5,000 is over 10,000
            f.act(F, "ch_fund", {"ch": iid, "amount": 5000}, "2027-01-04 09:40:00")
        self.assertEqual(ctx.people[F]["money"], 50000)
        f.act(F, "ch_fund", {"ch": iid, "amount": 1000}, "2027-01-04 09:41:00")   # takes the 600's place: 10,000
        self.assertEqual((ctx.people[F]["money"], ctx.people[C]["money"]), (49000, 50000))
        self.assertIn(f"pot|{F}", f.book.rows[iid]["held"])

    def test_fund_refused_in_check_after_the_end(self):
        ctx, f, iid = self.bounty()
        end = f.book.rows[iid]["to"]
        with self.assertRaisesRegex(ValueError, "that bounty has ended"):     # still open until end + grace
            f.act(E, "ch_fund", {"ch": iid, "amount": 1000}, ch._ts_of(end + 60))
        self.assertEqual(ctx.people[E]["money"], 50000)

    def test_staked_duel_to_a_busy_driver_refused_in_check(self):
        ctx = Ctx(people(A, B, C, D, E))
        f = Feed(cfg(emergent={"on": False}), ctx)
        history(f, [A, B, C, D])
        f.act(B, "ch_create", {"fmt": "duel", "to": "charlie", "route": R1, "mins": 60, "stake": 500},
              "2027-01-05 10:00:00")
        with self.assertRaisesRegex(ValueError, "bravo already has an open bet or duel"):
            f.act(A, "ch_create", {"fmt": "duel", "to": "bravo", "route": R1, "mins": 60, "stake": 1000},
                  "2027-01-05 10:05:00")
        self.assertEqual(ctx.people[A]["money"], 50000)
        entry, _ = f.act(A, "ch_create", {"fmt": "duel", "to": "bravo", "route": R1, "mins": 60},
                         "2027-01-05 10:06:00")                   # a free duel: the fold takes it
        self.assertEqual(f.book.rows[entry["ch"]]["state"], "offered")

    def test_leaving_a_crew_race_after_its_start_refused_in_check(self):
        crews = Crews({A: "c1", B: "c1", C: "c1"})
        ctx = Ctx(people(A, B, C, D), crews=crews)
        f = Feed(cfg(emergent={"on": False}), ctx)
        history(f, [A, B, C, D])
        start = ep("2027-01-05 20:00:00")
        f.ledger("ch_create", A, "2027-01-05 10:00:00", ch="aaaaaaaaaa", fmt="race", scope="open", crew="c1", crews=[],
                 vs="", terms={"route": R1}, prize=0, stake=0, title="Club race", **{"from": start, "to": start + 1800})
        f.ledger("ch_enter", B, "2027-01-05 11:00:00", ch="aaaaaaaaaa")
        f.ledger("ch_enter", C, "2027-01-05 11:01:00", ch="aaaaaaaaaa")
        _, msg = f.act(C, "ch_leave", {"ch": "aaaaaaaaaa"}, "2027-01-05 19:00:00")      # before the start: fine
        self.assertEqual(msg, "you left the challenge")
        self.assertNotIn(C, f.book.rows["aaaaaaaaaa"]["entrants"])
        with self.assertRaisesRegex(ValueError, "the race started"):
            f.act(B, "ch_leave", {"ch": "aaaaaaaaaa"}, "2027-01-05 20:05:00")
        self.assertIn(B, f.book.rows["aaaaaaaaaa"]["entrants"])

    def test_first_mode_row_runs_on_with_results_only_after_money_off(self):
        ctx = Ctx(people(A, B, C, D))
        f = Feed(cfg(emergent={"on": False}, changes=[{"from": "2027-01-05 12:00:00", "money": False}]), ctx)
        history(f, [A, B, C, D])
        entry, _ = f.act(A, "ch_create", {"fmt": "route", "route": R1, "mins": 600, "prize": 800},
                         "2027-01-05 10:00:00")
        iid = entry["ch"]
        f.act(B, "ch_enter", {"ch": iid}, "2027-01-05 12:10:00")
        f.run(B, R1, 251000, "2027-01-05 12:30:00")
        f.until("2027-01-05 12:31:00")
        self.assertIn(iid, f.book.rows)                       # spec 5.7: the rows run on with results only
        f.act(C, "ch_enter", {"ch": iid}, "2027-01-05 13:00:00")
        f.until("2027-01-05 20:10:00")
        self.assertNotIn(iid, f.book.rows)
        self.assertEqual((ctx.people[A]["money"], ctx.people[B]["money"]), (50000, 50000))

    def test_public_records_never_show_an_unknown_legend_id(self):
        ctx, f, iid = self.bounty()
        ctx.legend = lambda rk: "7656119" + str(9000000099)      # a made-up driver the ctx has no person for
        pub = f.book.public({}, ep("2027-01-04 09:01:00"))
        self.assertEqual(pub["records"][0]["legend"], "")
        self.assertIsNone(STEAM.search(json.dumps(pub)))
        ctx.legend = lambda rk: B
        self.assertEqual(f.book.public({}, ep("2027-01-04 09:02:00"))["records"][0]["legend"], "bravo")

    def test_pair_day_cap_says_what_it_is(self):
        ctx, f, iid = self.bounty()
        f.book.cap[("wins_p", A, B, "2027-01-05")] = 3
        self.assertEqual(f.book._player_ok(A, B, 500, ep("2027-01-05 12:00:00")),
                         (False, "already won 3 prizes from this driver today"))


if __name__ == "__main__":
    unittest.main()
