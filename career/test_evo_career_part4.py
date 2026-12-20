"""EVO Career part 4 (2026-12-16, label build-engine): the five part-4 features of the merged engine, each OFF by
default: medal times per route, story chapters (+ the club voucher), weekly challenges, sponsor deals, club races.
Runs against the stage copy NEXT TO THIS FILE. Steam IDs below are made up (7656119 + a counter); the real stage
journal and ledger are read (never written: the byte-for-byte proofs use copies in a temp dir) and their IDs are
never printed.
  * PORTED 1-3: the three design prototypes' reference suites (26 + 40 + 39 tests), names prefixed per suite.
  * PART 4 MERGE: byte-for-byte equality with the pre-part-4 engine while every switch is off, a synthetic multi-day
    journal with every switch on (expected medals, chapters, weekly challenges, sponsor pay and club pot), the
    cross-feature hooks, the stage config and the --check-config dry run.
Run: python -B test_evo_career_part4.py [-v]"""
import contextlib
import importlib.util
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile
import types
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
# 20/12 (Roleplay FIX): the stage's own career_*.json(l) are the live snapshot since 19/12; the release tests below
# were pinned to the 16/12 stage data, kept as fixtures_20261216 (else the stage files, as before)
PINNED = (os.path.join(HERE, "fixtures_20261216") if os.path.isdir(os.path.join(HERE, "fixtures_20261216")) else HERE)
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ec = _load("evo_career", os.path.join(HERE, "evo_career.py"))
# the engine and config as they were before part 4 (stage2 of 2026-12-16 19:23), kept by the build in scratch
PRE_ENGINE = os.path.join(HERE, "scratch", "build-engine", "evo_career.pre-part4.py")
PRE_CONFIG = os.path.join(HERE, "scratch", "build-engine", "career_config.pre-part4.json")
PART4_BLOCKS = ("medals", "chapters", "weekly", "sponsors", "club")


def _shape(ea, action, params):
    """evo_actions.validate when the box module knows the action, else the payload as its validate() gives it."""
    if action in getattr(ea, "ACTIONS", {}):
        return ea.validate(action, params)
    return action, dict(params)


# ====================================================================================================================
# PORTED 1/3: story chapters + medal times (scratch/chapters-medals/proto/test_chapters_medals.py, 26 tests)
# ====================================================================================================================
cm_A, cm_B, cm_C = ("7656119" + str(i).zfill(10) for i in (1, 2, 3))
cm_R1, cm_R2, cm_R3, cm_RR, cm_RD = "TIMEATTACK:1111", "TIMEATTACK:2222", "TIMEATTACK:3333", "RACE:5555", "DRIFT:7777"
cm__n = [0]


def cm_run(sid, driver, ms, ts, route=cm_R1):
    kind, aid = route.split(":")
    cm__n[0] += 1
    return {"sig": f"{ts}|{sid}|{ms}|{aid}|{cm__n[0]}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid,
            "driver": driver, "ms": ms}


def cm_race(ts, players, aid="5555"):
    return {"sig": f"{ts}|R|{aid}", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
            "players": [{"sid": s, "driver": d, "pos": i + 1, "status": st} for i, (s, d, st) in enumerate(players)]}


def cm_led(sid, ts, typ, **kw):
    cm__n[0] += 1
    return dict({"sig": f"web|{typ}|{sid}|{ts}|{cm__n[0]}", "ts": ts, "seq": cm__n[0], "sid": sid, "type": typ}, **kw)


def cm_cfg(medals=None, chapters=None, contracts=False):
    c = json.loads(json.dumps(ec.DEFAULTS))
    if medals is not None:
        c["medals"].update(enabled=True, **medals)
    if chapters is not None:
        c["chapters"].update(enabled=True, **chapters)
    if contracts:
        c["contracts"].update(enabled=True, start="2026-12-01")
    return c


cm_SET = {"1111": {"gold": "1:00", "silver": "1:05", "bronze": "1:15"}}      # 60 / 65 / 75 s


def cm_comp(entries, c, now="2026-12-28 12:00:00"):
    return ec.compute(entries, c, now=ec._epoch(now))


def cm_pays(r, sid, word):
    return [(h["money"], h["xp"], h["what"]) for h in r["people"][sid]["history"] if word in h["what"]]


# ==================================================================== medals
class CmMedalParseTest(unittest.TestCase):
    def test_parse_ms(self):
        P = ec.parse_ms
        self.assertEqual([P(105000), P("1:45"), P("1:45.5"), P("105.25"), P("0:59.999"), P(" 2:13 ")],
                         [105000, 105000, 105500, 105250, 59999, 133000])
        for bad in (0, -5, True, 1.5, "1:60", "abc", "", None, "1:2:3", [], "1:45.1234"):
            self.assertIsNone(P(bad), bad)

    def test_rules_merge_per_tier_and_bad_rows(self):
        c = cm_cfg(medals={"pay": {"gold": {"money": 1200}}, "auto": {"min_drivers": 1},
                        "routes": {"TIMEATTACK:1111": {"gold": 60000, "silver": "1:05", "bronze": "1:15"},
                                   "2222": [{"gold": "1:10", "silver": "1:05", "bronze": "1:20"},          # gold > silver
                                            {"gold": "1:00", "silver": "1:05", "bronze": "1:20", "from": "12/20/2026"}],
                                   "3333": [{"gold": "1:00", "silver": "1:05", "bronze": "1:20", "from": "2026-12-20"},
                                            {"gold": "0:58", "silver": "1:04", "bronze": "1:19"}]}})
        mr = ec.medal_rules(c)
        self.assertEqual(mr["pay"], {"bronze": (250, 5), "silver": (500, 10), "gold": (1200, 20)})
        self.assertEqual(mr["min_drivers"], 2)                    # never 1: a lone driver must not set own times
        self.assertEqual(set(mr["routes"]), {"1111", "3333"})
        self.assertEqual(ec.set_times(mr, "3333", "2026-12-19"), (58000, 64000, 79000))
        self.assertEqual(ec.set_times(mr, "3333", "2026-12-20"), (60000, 65000, 80000))
        self.assertIsNone(ec.set_times(mr, "9999", "2026-12-20"))

    def test_needs(self):
        mr = ec.medal_rules(cm_cfg(medals={}))
        self.assertEqual([ec._needs(mr, (1, 2, 3), "DRIFT", 0), ec._needs(mr, None, "TIMEATTACK", 1),
                          ec._needs(mr, None, "TIMEATTACK", 2), ec._needs(mr, None, "DRIFT", 5)], [0, 1, 0, None])
        self.assertIsNone(ec._needs(ec.medal_rules(cm_cfg(medals={"auto": {"enabled": False}})), None, "TIMEATTACK", 1))

    def test_bad_auto_pcts_switch_auto_off(self):
        self.assertFalse(ec.medal_rules(cm_cfg(medals={"auto": {"gold_pct": 120, "silver_pct": 110}}))["auto"])
        self.assertFalse(ec.medal_rules(cm_cfg(medals={"auto": {"gold_pct": 95}}))["auto"])


class CmMedalPayTest(unittest.TestCase):
    def test_off_by_default_changes_nothing(self):
        e = [cm_run(cm_A, "Alice", 59000, "2026-12-20 10:00:00"), cm_run(cm_B, "Bob", 70000, "2026-12-20 10:01:00")]
        c = json.loads(json.dumps(ec.DEFAULTS))
        c["medals"]["routes"] = cm_SET
        r = cm_comp(e, c)
        self.assertEqual([(d["driver"], d["money"], d["xp"]) for d in r["drivers"]], [("Alice", 650, 20), ("Bob", 650, 20)])
        self.assertNotIn("medals", ec.export_doc(r, c))
        self.assertNotIn("medals", r["drivers"][0])
        self.assertNotIn("medals", ec.private_doc(r, c)["players"][ec.private_key(cm_A)])

    def test_straight_gold_pays_all_three_once(self):
        c = cm_cfg(medals={"routes": cm_SET})
        r = cm_comp([cm_run(cm_A, "Alice", 59000, "2026-12-20 10:00:00"), cm_run(cm_A, "Alice", 58000, "2026-12-20 10:05:00")], c)
        self.assertEqual(cm_pays(r, cm_A, "medal"), [(1750, 35, "gold medal (+ silver + bronze)")])
        self.assertEqual(r["people"][cm_A]["medals"][cm_R1]["tier"], 3)
        self.assertEqual(r["drivers"][0]["medals"], {"bronze": 0, "silver": 0, "gold": 1})

    def test_upgrades_pay_only_the_new_tiers_and_equal_counts(self):
        c = cm_cfg(medals={"routes": cm_SET})
        e = [cm_run(cm_A, "Alice", 75000, "2026-12-20 10:00:00"), cm_run(cm_A, "Alice", 74000, "2026-12-20 10:01:00"),
             cm_run(cm_A, "Alice", 65000, "2026-12-20 10:02:00"), cm_run(cm_A, "Alice", 90000, "2026-12-20 10:03:00"),
             cm_run(cm_A, "Alice", 60000, "2026-12-20 10:04:00")]
        r = cm_comp(e, c)
        self.assertEqual(cm_pays(r, cm_A, "medal"), [(250, 5, "bronze medal"), (500, 10, "silver medal"), (1000, 20, "gold medal")])
        m = r["people"][cm_A]["medals"][cm_R1]
        self.assertEqual((m["bronze"], m["silver"], m["gold"]), ("2026-12-20 10:00:00", "2026-12-20 10:02:00", "2026-12-20 10:04:00"))

    def test_medal_is_paid_past_the_daily_finish_cap(self):
        c = cm_cfg(medals={"routes": cm_SET})
        e = [cm_run(cm_A, "Alice", 80000 - i, f"2026-12-20 10:0{i}:00") for i in range(6)] + [cm_run(cm_A, "Alice", 64000, "2026-12-20 10:07:00")]
        r = cm_comp(e, c)
        self.assertEqual(r["people"][cm_A]["history"][-1]["what"], "silver medal (+ bronze)")
        self.assertEqual(r["people"][cm_A]["history"][-2]["what"], "personal best")      # finish no longer paid, PB still

    def test_times_do_not_move_under_an_earned_medal(self):
        rows = [{"gold": "1:00", "silver": "1:05", "bronze": "1:15"},
                {"from": "2026-12-22", "gold": "0:55", "silver": "1:00", "bronze": "1:10"}]
        c = cm_cfg(medals={"routes": {"1111": rows}})
        e = [cm_run(cm_A, "Alice", 59000, "2026-12-20 10:00:00"),            # gold under the old times: stays gold
             cm_run(cm_B, "Bob", 64000, "2026-12-20 10:00:00"),              # silver under the old times
             cm_run(cm_B, "Bob", 58000, "2026-12-22 10:00:00")]              # day 22: 58 s is silver now, not gold
        r = cm_comp(e, c)
        self.assertEqual(r["people"][cm_A]["medals"][cm_R1]["tier"], 3)
        self.assertEqual(r["people"][cm_B]["medals"][cm_R1]["tier"], 2)
        self.assertEqual(cm_pays(r, cm_B, "medal"), [(750, 15, "silver medal (+ bronze)")])

    def test_auto_times_need_two_drivers_and_freeze_per_day(self):
        c = cm_cfg(medals={})
        e = [cm_run(cm_A, "Alice", 100000, "2026-12-20 10:00:00"), cm_run(cm_A, "Alice", 99000, "2026-12-20 11:00:00"),
             cm_run(cm_B, "Bob", 120000, "2026-12-20 12:00:00"),            # 2 drivers now, but day 20's times were frozen at 0
             cm_run(cm_B, "Bob", 125000, "2026-12-21 10:00:00"),            # day 21: record 99 s -> 102 / 111 / 129 s
             cm_run(cm_A, "Alice", 90000, "2026-12-21 11:00:00"),           # new record mid-day: day 21's times stay
             cm_run(cm_B, "Bob", 110000, "2026-12-21 12:00:00")]            # 110 <= 111: silver
        r = cm_comp(e, c, now="2026-12-22 12:00:00")
        self.assertEqual(cm_pays(r, cm_A, "medal"), [(1750, 35, "gold medal (+ silver + bronze)")])
        self.assertEqual(cm_pays(r, cm_B, "medal"), [(250, 5, "bronze medal"), (500, 10, "silver medal")])
        self.assertEqual(r["medal_today"][cm_R1], (93000, 101000, 117000))   # day 22: record 90 s
        r1 = cm_comp(e[:1], c, now="2026-12-22 12:00:00")
        self.assertEqual(r1["medal_today"], {})                           # one driver: no automatic times ever

    def test_auto_only_for_listed_kinds_set_times_for_any(self):
        c = cm_cfg(medals={"routes": {"7777": {"gold": "1:00", "silver": "1:05", "bronze": "1:15"}}})
        e = [cm_run(cm_A, "Alice", 60000, "2026-12-20 10:00:00", cm_R2), cm_run(cm_B, "Bob", 61000, "2026-12-20 10:00:00", cm_R2),
             cm_run(cm_A, "Alice", 30000, "2026-12-20 10:00:00", "DRIFT:8888"), cm_run(cm_B, "Bob", 31000, "2026-12-20 10:00:00", "DRIFT:8888"),
             cm_run(cm_A, "Alice", 60000, "2026-12-20 10:00:00", cm_RD)]
        r = cm_comp(e, c)
        self.assertIn(cm_R2, r["medal_today"])
        self.assertNotIn("DRIFT:8888", r["medal_today"])
        self.assertEqual(r["people"][cm_A]["medals"][cm_RD]["tier"], 3)

    def test_race_route_runs_count_and_start_date(self):
        c = cm_cfg(medals={"start": "2026-12-21", "routes": {"5555": {"gold": "1:00", "silver": "1:05", "bronze": "1:15"}}})
        e = [cm_run(cm_A, "Alice", 59000, "2026-12-20 10:00:00", cm_RR), cm_run(cm_B, "Bob", 64000, "2026-12-21 10:00:00", cm_RR)]
        r = cm_comp(e, c)
        self.assertEqual(r["people"][cm_A]["medals"], {})                   # before start: not judged
        self.assertEqual(r["people"][cm_B]["medals"][cm_RR]["tier"], 2)

    def test_pure_and_order_free(self):
        c = cm_cfg(medals={"routes": cm_SET})
        e = [cm_run(cm_A, "Alice", 75000 - 1000 * i, f"2026-12-2{i} 10:00:00") for i in range(5)] + \
            [cm_run(cm_B, "Bob", 66000, "2026-12-21 09:00:00")]
        a, b = cm_comp(e, c), cm_comp(list(reversed(e)), c)
        self.assertEqual(ec.export_doc(a, c)["medals"], ec.export_doc(b, c)["medals"])
        self.assertEqual([(d["driver"], d["money"]) for d in a["drivers"]], [(d["driver"], d["money"]) for d in b["drivers"]])

    def test_exports(self):
        c = cm_cfg(medals={"routes": {"1111": {"gold": "1:00", "silver": "1:05", "bronze": "1:15"},
                                   "4444": {"gold": "2:00", "silver": "2:10", "bronze": "2:30"}}})
        e = [cm_run(cm_A, "Alice", 59000, "2026-12-20 10:00:00"), cm_run(cm_B, "Bob", 70000, "2026-12-20 10:00:00"),
             cm_run(cm_A, "Alice", 50000, "2026-12-20 10:00:00", cm_R2)]
        r = cm_comp(e, c)
        pub, priv = ec.export_doc(r, c), ec.private_doc(r, c)
        rows = {x["route"]: x for x in pub["medals"]["routes"]}
        self.assertEqual(set(rows), {"Time Attack #1111", "Time Attack #2222", "Route #4444"})
        self.assertEqual((rows["Time Attack #1111"]["src"], rows["Time Attack #1111"]["gold_ms"],
                          rows["Time Attack #1111"]["counts"], [g["driver"] for g in rows["Time Attack #1111"]["gold_by"]]),
                         ("set", 60000, {"bronze": 1, "silver": 0, "gold": 1}, ["Alice"]))
        self.assertEqual((rows["Time Attack #2222"]["src"], rows["Time Attack #2222"]["gold_ms"], rows["Time Attack #2222"]["needs"]),
                         ("", None, 1))
        bob = {x["route"]: x for x in priv["players"][ec.private_key(cm_B)]["medals"]["routes"]}
        self.assertEqual(set(bob), {"Time Attack #1111", "Route #4444"})   # not R2: never driven, no set times
        self.assertEqual((bob["Time Attack #1111"]["tier"], bob["Time Attack #1111"]["next"], bob["Time Attack #1111"]["gap_ms"]),
                         ("bronze", "silver", 5000))
        self.assertEqual(priv["players"][ec.private_key(cm_A)]["medals"]["earned"], 1750)
        self.assertTrue(any(x["what"].startswith("Gold medal") for x in pub["earn"]))
        text = json.dumps(pub) + json.dumps(priv)
        for leak in ("7656", "route_key", '"sid"', "TIMEATTACK:"):
            self.assertNotIn(leak, text)


# ==================================================================== chapters
def cm_chap(*goals, cid="c1", money=1000, xp=10, title=None):
    return {"id": cid, "name": cid.upper(), "money": money, "xp": xp, "text": "t", "title": title,
            "goals": [{"metric": m, "target": t} for m, t in goals]}


class CmChapterDefsTest(unittest.TestCase):
    def test_off_by_default(self):
        c = json.loads(json.dumps(ec.DEFAULTS))
        self.assertEqual(ec.chapter_defs(c, {"medals": True, "contracts": True}), [])
        r = cm_comp([cm_run(cm_A, "Alice", 60000, "2026-12-20 10:00:00")], c)
        self.assertNotIn("chapters", ec.export_doc(r, c))
        self.assertNotIn("chapter_n", r["drivers"][0])

    def test_defaults_are_valid(self):
        c = cm_cfg(chapters={})
        full = ec.chapter_defs(c, {"medals": True, "contracts": True})
        self.assertEqual([(d["id"], len(d["goals"])) for d in full],
                         [("arrival", 3), ("roads", 4), ("valley", 4), ("clock", 4), ("club_night", 3)])
        self.assertEqual((sum(d["money"] for d in full), sum(d["xp"] for d in full)), (15000, 155))
        self.assertFalse([g for d in full for g in d["goals"] if "waits" in g])
        # review 2026-12-16: medals + contracts off -> their goals STAY and wait (left out, a later switch reopened chapters)
        bare = ec.chapter_defs(c, {})
        self.assertEqual([len(d["goals"]) for d in bare], [3, 4, 4, 4, 3])
        waiting = [(d["id"], g["metric"], g["waits"], g["text"]) for d in bare for g in d["goals"] if "waits" in g]
        self.assertEqual(waiting, [("roads", "medals_bronze", "medals", "Earn a bronze medal on any route (comes with medal times)"),
                                   ("valley", "contracts", "contracts", "Complete 3 daily contracts (comes with daily contracts)"),
                                   ("valley", "medals_silver", "medals", "Earn a silver medal on any route (comes with medal times)"),
                                   ("clock", "medals_bronze", "medals", "Earn a medal on 3 different routes (comes with medal times)"),
                                   ("clock", "medals_silver", "medals", "Earn silver or better on 2 routes (comes with medal times)")])
        long = ec.chapter_defs(cm_cfg(chapters={"list": [cm_chap(("medals_gold", 1))]}), {})
        long_txt = ec.chapter_defs(cm_cfg(chapters={"list": [dict(cm_chap(("medals_gold", 1)), goals=[
            {"metric": "medals_gold", "target": 1, "text": "g" * 100}])]}), {})[0]["goals"][0]["text"]
        self.assertEqual(long[0]["goals"][0]["text"], "1 routes with gold (comes with medal times)")
        self.assertEqual((len(long_txt), long_txt[-25:]), (80, " (comes with medal times)"))   # the tail is never cut off

    def test_bad_rows(self):
        lst = [cm_chap(("routes", 1), cid="ok", title={"id": "rookie", "name": "Shop clash"}),
               cm_chap(("routes", 1), cid="ok"), cm_chap(("routes", 1), cid="Bad Id"), cm_chap(("nope", 1), cid="nometric"),
               cm_chap(("routes", 0), ("rank", "Local"), ("rank", "Nope"), cid="ranky", title={"id": "story_x", "name": "X"}),
               cm_chap(("pbs", 1), cid="dup_title", title={"id": "story_x", "name": "Again"})]
        d = ec.chapter_defs(cm_cfg(chapters={"list": lst}), {})
        self.assertEqual([(x["id"], x["n"]) for x in d], [("ok", 1), ("ranky", 2), ("dup_title", 3)])
        self.assertIsNone(d[0]["title"])                       # a shop title id is never a story title
        self.assertEqual(d[1]["goals"], [{"metric": "rank", "target": 300, "unit": "XP", "text": "300 XP"}])
        self.assertEqual(d[1]["title"], {"id": "story_x", "name": "X"})
        self.assertIsNone(d[2]["title"])


class CmChapterFoldTest(unittest.TestCase):
    def test_in_order_and_earlier_work_counts_when_you_get_there(self):
        lst = [cm_chap(("cars_got", 1), cid="one", money=1000, xp=10), cm_chap(("routes", 2), cid="two", money=2000, xp=20)]
        c = cm_cfg(chapters={"list": lst})
        e = [cm_run(cm_A, "Alice", 60000, "2026-12-20 10:00:00", cm_R1), cm_run(cm_A, "Alice", 60000, "2026-12-20 10:01:00", cm_R2),
             cm_led(cm_A, "2026-12-21 09:00:00", "starter_car", car="ks_mazda_rx7_fd", name="Mazda RX-7 (FD)")]
        r = cm_comp(e, c)
        p = r["people"][cm_A]
        self.assertEqual(p["chapters"], {"one": "2026-12-21 09:00:00", "two": "2026-12-21 09:00:00"})
        self.assertEqual([h["what"] for h in p["history"][-2:]], ["story chapter 1 done: ONE", "story chapter 2 done: TWO"])
        self.assertEqual((r["drivers"][0]["chapter_n"], r["drivers"][0]["chapter"]), (2, ""))
        r0 = cm_comp(e[:2], c)
        self.assertEqual(r0["people"][cm_A]["chapters"], {})          # "two" met but "one" not: nothing yet

    def test_sold_car_still_counts_and_story_title_is_free_and_not_for_sale(self):
        lst = [cm_chap(("cars_got", 1), ("style", 1), cid="one", money=20000, title={"id": "story_t", "name": "Story T"})]
        c = cm_cfg(chapters={"list": lst})
        e = [cm_run(cm_A, "Alice", 60000, f"2026-12-20 10:0{i}:00", cm_R1) for i in range(5)] + \
            [cm_run(cm_A, "Alice", 60000, f"2026-12-20 11:0{i}:00", cm_R2) for i in range(5)] + \
            [cm_led(cm_A, "2026-12-20 12:00:00", "buy_car", car="ks_alpine_a290_b", name="Alpine A290", price=5000),
             cm_led(cm_A, "2026-12-20 12:01:00", "sell_car", car="ks_alpine_a290_b", name="Alpine A290", refund=3000)]
        r = cm_comp(e, c)
        self.assertEqual(r["people"][cm_A]["chapters"], {})            # style 0: no title, no plate yet
        e.append(cm_led(cm_A, "2026-12-20 12:02:00", "plate", text="DVS 1", price=2000))
        r = cm_comp(e, c)
        p = r["people"][cm_A]
        self.assertEqual((p["chapters"], p["titles"]), ({"one": "2026-12-20 12:02:00"}, ["story_t"]))
        with self.assertRaises(ValueError):
            ec.check_action(r, c, cm_A, "buy_title", {"title": "story_t"})
        entry, _ = ec.check_action(r, c, cm_A, "set_title", {"title": "story_t"})
        r = cm_comp(e + [entry], c)
        self.assertEqual(r["drivers"][0]["title"], "Story T")
        self.assertEqual(r["ch_stat"](cm_A, "style"), 1)              # the story title does not count as "style"

    def test_chapter_xp_can_complete_a_rank_achievement_in_the_same_entry(self):
        lst = [cm_chap(("routes", 1), cid="one", money=0, xp=400)]
        c = cm_cfg(chapters={"list": lst})
        c["achievements"]["enabled"] = True
        r = cm_comp([cm_run(cm_A, "Alice", 60000, "2026-12-20 10:00:00")], c)
        self.assertEqual(r["people"][cm_A]["ach"].get("rank_local"), "2026-12-20 10:00:00")

    def test_medal_and_contract_goals(self):
        lst = [cm_chap(("medals_silver", 1), ("contracts", 1), cid="one")]
        e = [cm_run(cm_A, "Alice", 64000, "2026-12-20 10:00:00")]
        r = cm_comp(e, cm_cfg(medals={"routes": cm_SET}, chapters={"list": lst}))
        self.assertEqual(r["people"][cm_A]["chapters"], {})            # contracts off: that goal waits (review 2026-12-16)
        self.assertEqual([g.get("waits", "") for g in r["ch_defs"][0]["goals"]], ["", "contracts"])
        r = cm_comp(e, cm_cfg(medals={"routes": cm_SET}, chapters={"list": lst}, contracts=True))
        self.assertEqual(r["people"][cm_A]["chapters"], {})            # on, but no contract done yet
        self.assertEqual(r["ch_stat"](cm_A, "medals_silver"), 1)
        r = cm_comp(e, cm_cfg(chapters={"list": lst}))                    # both features off: the chapter stays, both goals wait
        self.assertEqual([(d["id"], [g["waits"] for g in d["goals"]]) for d in r["ch_defs"]], [("one", ["medals", "contracts"])])
        self.assertEqual((r["people"][cm_A]["chapters"], r["drivers"][0]["chapter_goals"]), ({}, {"done": 0, "of": 2}))

    def test_pure_retroactive_and_no_ids(self):
        c = cm_cfg(chapters={}, medals={"routes": cm_SET})
        e = [cm_run(cm_A, "Alice", 59000, "2026-12-20 10:00:00"), cm_run(cm_A, "Alice", 59000, "2026-12-20 10:01:00"),
             cm_run(cm_A, "Alice", 58000, "2026-12-20 10:02:00", cm_R2), cm_run(cm_B, "Bob", 70000, "2026-12-20 10:03:00"),
             cm_led(cm_A, "2026-12-20 10:05:00", "starter_car", car="ks_mazda_rx7_fd", name="Mazda RX-7 (FD)")]
        a, b = cm_comp(e, c), cm_comp(list(reversed(e)), c)
        self.assertEqual(a["people"][cm_A]["chapters"], b["people"][cm_A]["chapters"])
        self.assertEqual(a["people"][cm_A]["chapters"], {"arrival": "2026-12-20 10:05:00"})
        row = {d["driver"]: d for d in a["drivers"]}["Alice"]
        self.assertEqual((row["chapter_n"], row["chapters_total"], row["chapter"], row["chapter_goals"]),
                         (1, 5, "Reading the Roads", {"done": 1, "of": 4}))
        pub, priv = ec.export_doc(a, c), ec.private_doc(a, c)
        self.assertEqual([(x["n"], x["done_by"], [f["driver"] for f in x["first"]]) for x in pub["chapters"]["items"]][:2],
                         [(1, 1, ["Alice"]), (2, 0, [])])
        me = priv["players"][ec.private_key(cm_A)]["chapters"]
        self.assertEqual((me["done"], me["current"], [x["state"] for x in me["items"]]),
                         (1, 2, ["done", "current", "locked", "locked", "locked"]))
        self.assertEqual([(g["metric"], g["progress"], g["done"]) for g in me["items"][1]["goals"]],
                         [("routes", 2, False), ("pbs", 0, False), ("medals_bronze", 1, True), ("days", 1, False)])   # equal time: no PB
        self.assertEqual([t["id"] for t in priv["shop"]["story_titles"]], ["story_pumps", "story_clock", "story_club"])
        text = json.dumps(pub) + json.dumps(priv)
        for leak in ("7656", '"sid"', "route_key"):
            self.assertNotIn(leak, text)


class CmVoucherTest(unittest.TestCase):
    LST = [cm_chap(("routes", 1), cid="club_night", money=30000, xp=0)]

    def career(self, voucher):
        c = cm_cfg(chapters={"list": self.LST, "voucher": dict(ec.DEFAULTS["chapters"]["voucher"], enabled=voucher)})
        return c, [cm_run(cm_A, "Alice", 60000, "2026-12-20 10:00:00")]

    def test_off_by_default_full_price(self):
        c, e = self.career(False)
        r = cm_comp(e, c)
        entry, _ = ec.check_action(r, c, cm_A, "buy_car", {"car": "ks_bmw_m2_coupe"})
        self.assertEqual((entry["price"], "voucher" in entry), (15000, False))
        self.assertIsNone(ec.private_doc(r, c)["players"][ec.private_key(cm_A)]["chapters"]["voucher"])

    def test_one_car_of_the_listed_classes_then_full_price(self):
        c, e = self.career(True)
        r = cm_comp(e, c)
        st, _ = ec.check_action(r, c, cm_A, "buy_car", {"car": "ks_alpine_a290_b"})      # street: not a voucher class
        self.assertEqual((st["price"], "voucher" in st), (5000, False))
        entry, msg = ec.check_action(r, c, cm_A, "buy_car", {"car": "ks_bmw_m2_coupe"})
        self.assertEqual((entry["price"], entry["list_price"], entry["voucher"]), (12000, 15000, "club_night"))
        self.assertIn("20% club voucher", msg)
        r = cm_comp(e + [entry], c)
        self.assertEqual(r["people"][cm_A]["money"], 30650 - 12000)
        v = ec.private_doc(r, c)["players"][ec.private_key(cm_A)]["chapters"]["voucher"]
        self.assertEqual((v["state"], v["saved"]), ("used", 3000))
        again, _ = ec.check_action(r, c, cm_A, "buy_car", {"car": "ks_bmw_m3_e46_csl"})
        self.assertEqual((again["price"], "voucher" in again), (15000, False))
        sell, _ = ec.check_action(r, c, cm_A, "sell_car", {"car": "ks_bmw_m2_coupe"})
        self.assertEqual(sell["refund"], 7200)                         # 60% of the price PAID: no profit from a voucher


class CmCheckConfigTest(unittest.TestCase):
    def test_in_place_edit_shows_the_lost_medal(self):
        old = cm_cfg(medals={"routes": cm_SET})
        new = cm_cfg(medals={"routes": {"1111": {"gold": "0:55", "silver": "1:00", "bronze": "1:10"}}})
        lines = ec.config_diff([cm_run(cm_A, "Alice", 59000, "2026-12-20 10:00:00")], old, new)
        self.assertEqual(lines, ["Alice: money -1,000  xp -20   <- WALLET GOES DOWN",
                                 "  medal Time Attack #1111: gold -> silver   <- LOST",
                                 "TAKEN BACK: 1 item marked LOST / LESS above (to change something from a date on, add a dated "
                                 "row instead of editing in place)"])
        added = cm_cfg(medals={"routes": {"1111": [cm_SET["1111"], {"from": "2026-12-21", "gold": "0:55", "silver": "1:00", "bronze": "1:10"}]}})
        self.assertEqual(ec.config_diff([cm_run(cm_A, "Alice", 59000, "2026-12-20 10:00:00")], old, added), ["no career changes"])


# ==================================================================== the real stage journal (names only)
class CmStageJournalTest(unittest.TestCase):
    JOURNAL, LEDGER, CONFIG = (os.path.join(PINNED, n) for n in ("career_journal.jsonl", "career_ledger.jsonl", "career_config.json"))
    PROPOSED = {"18335403421119708122": {"gold": "1:45", "silver": "1:54", "bronze": "2:13"},
                "6831132587020722815": {"gold": "1:53", "silver": "2:03", "bronze": "2:23"},
                "7058693981942357548": {"gold": "2:15", "silver": "2:27", "bronze": "2:51"}}

    @unittest.skipUnless(all(os.path.exists(p) for p in (JOURNAL, LEDGER, CONFIG)), "no stage files next to this file")
    def test_switch_on_with_the_proposed_times(self):
        saved = ec.CONFIG
        ec.CONFIG = self.CONFIG
        try:
            c = ec.config()
        finally:
            ec.CONFIG = saved
        entries = ec.read_jsonl(self.JOURNAL) + ec.read_jsonl(self.LEDGER)
        now = "2026-12-16 20:00:00"
        base = {d["driver"]: (d["money"], d["xp"]) for d in cm_comp(entries, c, now)["drivers"]}
        self.assertEqual(base, {"Chilled DVS": (950, 60), "Test Driver 3": (650, 20)})
        self.assertEqual(ec.medal_rules(c)["routes"], ec.medal_rules({"medals": {"routes": self.PROPOSED}})["routes"])   # = defaults
        c["medals"] = dict(c.get("medals") or {}, enabled=True)
        c["chapters"] = dict(c.get("chapters") or {}, enabled=True)
        r = cm_comp(entries, c, now)
        got = {d["driver"]: (d["money"], d["xp"], d["medals"], d["chapter_n"], d["chapter"]) for d in r["drivers"]}
        self.assertEqual(got["Chilled DVS"], (950 + 3 * 1750 + 1000, 60 + 3 * 35 + 15, {"bronze": 0, "silver": 0, "gold": 3}, 1,
                                              "Reading the Roads"))
        self.assertEqual(got["Test Driver 3"], (650 + 250, 20 + 5, {"bronze": 1, "silver": 0, "gold": 0}, 0, "Arrival"))
        self.assertEqual(r["medal_today"], {"TIMEATTACK:18335403421119708122": (105000, 114000, 133000)})


# ====================================================================================================================
# PORTED 2/3: weekly challenges + sponsor deals (scratch/weekly-sponsors/proto/test_weekly_sponsors.py, 40 tests)
# ====================================================================================================================
ws_A, ws_B, ws_C, ws_D = "76561190000000001", "76561190000000002", "76561190000000003", "76561190000000004"
ws_R1, ws_R2, ws_R3, ws_R4 = "TIMEATTACK:1111", "TIMEATTACK:2222", "SPRINT:3333", "TIMEATTACK:4444"


def ws_run(sid, driver, ms, ts, route=ws_R1, seen=None):
    kind, aid = route.split(":")
    e = {"sig": f"{ts}|{sid}|{ms}|{aid}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid, "driver": driver, "ms": ms}
    if seen:
        e["seen"] = seen
    return e


def ws_race(ts, players, aid="9999", seen=None):
    e = {"sig": f"{ts}|R|{aid}", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
         "players": [{"sid": s, "driver": d, "pos": i + 1, "status": st} for i, (s, d, st) in enumerate(players)]}
    if seen:
        e["seen"] = seen
    return e


def ws_drag(sid, driver, ts, vs="Bob"):
    return {"sig": f"drag|{ts}|{driver}|{vs}", "type": "drag", "ts": ts, "sid": sid, "driver": driver, "vs": [vs]}


ws__SEQ = [0]


def ws_act(sid, ts, typ, **kw):
    ws__SEQ[0] += 1
    return dict({"sig": f"web|{typ}|{sid}|{ts}|{ws__SEQ[0]}", "ts": ts, "seq": ws__SEQ[0], "sid": sid, "type": typ}, **kw)


def ws_at(ts):
    return ec._epoch(ts)


def ws_cfg(weekly=None, sponsors=None, **top):
    c = json.loads(json.dumps(ec.DEFAULTS))
    if weekly is not None:
        c["weekly"].update(dict({"enabled": True, "start": "2026-11-30"}, **weekly))
    if sponsors is not None:
        c["sponsors"].update(dict({"enabled": True, "start": "2026-11-30"}, **sponsors))
    c.update(top)
    return c


def ws_comp(entries, ts, c):
    return ec.compute(entries, c, now=ws_at(ts))


def ws_who(r, name):
    return next(s for s, p in r["people"].items() if p["driver"] == name)


def ws_hist(r, sid, word):
    return [h for h in r["people"][sid]["history"] if word in h["what"]]


# three routes known before 2026-12-21 (a Monday): R1 60.000 (A) / 65.000 (B), R2 90.500 (A), R3 100/140/150 s (A, B, C)
ws_HIST = [ws_run(ws_A, "Alice", 60000, "2026-12-19 10:00:00", ws_R1), ws_run(ws_B, "Bob", 65000, "2026-12-19 10:01:00", ws_R1),
        ws_run(ws_A, "Alice", 90500, "2026-12-19 10:02:00", ws_R2),
        ws_run(ws_A, "Alice", 100000, "2026-12-19 10:03:00", ws_R3), ws_run(ws_B, "Bob", 140000, "2026-12-19 10:04:00", ws_R3),
        ws_run(ws_C, "Carl", 150000, "2026-12-19 10:05:00", ws_R3)]
ws_BEST = {ws_R1: {ws_A: 60000, ws_B: 65000}, ws_R2: {ws_A: 90500}, ws_R3: {ws_A: 100000, ws_B: 140000, ws_C: 150000}}
ws_LAST = {ws_R1: "2026-12-19", ws_R2: "2026-12-19", ws_R3: "2026-12-19"}
ws_QUIET = {"racers": 0, "draggers": 0}
ws_GOLDEN = {   # (type, route_key, target_ms, count) per slot: pins the pick so a refactor cannot reshuffle past weeks
    "2026-12-21": [("routes_week", None, None, 3), ("improve_week", None, None, 3)],
    "2026-12-28": [("improve_week", None, None, 3), ("routes_week", None, None, 3)],
    "2027-01-04": [("routes_week", None, None, 3), ("route_week", ws_R3, 115000, 1)],
}


def ws_shape(items):
    return [(k["type"], k["route_key"], k["target_ms"], k["count"]) for k in items]


# ==================================================================== W. weekly challenges
class WsWeekMathTest(unittest.TestCase):
    def test_weeks_start_monday_and_iso_labels(self):
        self.assertEqual(ec.week_of("2026-12-27"), "2026-12-21")        # Sunday belongs to the week before
        self.assertEqual(ec.week_of("2026-12-28"), "2026-12-28")
        self.assertEqual(ec.week_label("2026-12-28"), "2026-W53")          # 2026 has 53 ISO weeks
        self.assertEqual(ec.week_label("2027-01-04"), "2027-W01")
        self.assertEqual(ec.week_stamp("2026-12-21"), "2026-12-27 23:59:59")

    def test_week_end_is_local_midnight_across_dst(self):
        for w in ("2027-03-22", "2026-10-19", "2026-12-21"):          # spring forward, fall back, plain
            self.assertEqual(ec.week_end_epoch(w), ec.day_end_epoch(ec.week_sunday(w)))
            length = ec.week_end_epoch(w) - ec.week_end_epoch(ec.week_add(w, -1))
            self.assertIn(length, (167 * 3600, 168 * 3600, 169 * 3600))


class WsWeeklyPickTest(unittest.TestCase):
    def test_off_by_default_changes_nothing(self):
        c = json.loads(json.dumps(ec.DEFAULTS))
        r = ws_comp(ws_HIST + [ws_run(ws_A, "Alice", 59000, "2026-12-22 10:00:00")], "2026-12-22 12:00:00", c)
        self.assertFalse(r["weekly"]["on"])
        self.assertEqual(r["weekly"]["items"], [])
        doc = ec.export_doc(r, c)
        self.assertNotIn("weekly", doc)
        self.assertNotIn("sponsors", doc)
        self.assertFalse({"weekly", "weekly_now", "sponsor"} & set(doc["drivers"][0]))
        self.assertNotIn("weekly", ec.private_doc(r, c)["players"][ec.private_key(ws_A)])

    def test_golden_pick_per_week(self):
        c = ws_cfg(weekly={})
        for w, want in ws_GOLDEN.items():
            self.assertEqual(ws_shape(ec.week_challenges(w, ws_BEST, ws_LAST, ws_QUIET, c)), want, w)

    def test_same_all_week_even_when_a_new_route_shows_up(self):
        c = ws_cfg(weekly={})
        e = ws_HIST + [ws_run(ws_D, "Dora", 70000, "2026-12-21 09:00:00", ws_R4)]
        mon = ws_comp(e, "2026-12-21 10:00:00", c)["weekly"]["items"]
        sun = ws_comp(e, "2026-12-27 22:00:00", c)["weekly"]["items"]
        self.assertEqual(ws_shape(mon), ws_GOLDEN["2026-12-21"])
        self.assertEqual(ws_shape(sun), ws_GOLDEN["2026-12-21"])

    def test_start_on_a_weekday_begins_the_next_monday(self):
        c = ws_cfg(weekly={"start": "2026-12-23"})
        self.assertEqual(ec.week_challenges("2026-12-21", ws_BEST, ws_LAST, ws_QUIET, c), [])
        self.assertTrue(ec.week_challenges("2026-12-28", ws_BEST, ws_LAST, ws_QUIET, c))
        self.assertFalse(ec.weekly_on(c, "2026-12-21"))
        self.assertTrue(ec.weekly_on(c, "2026-12-28"))

    def test_degrades_with_no_routes_and_no_rivals(self):
        c = ws_cfg(weekly={})
        self.assertEqual(ws_shape(ec.week_challenges("2026-12-21", {}, {}, ws_QUIET, c)), [("days_week", None, None, 4)])

    def test_race_and_drag_goals_need_rivals(self):
        c = ws_cfg(weekly={"slots": [["race_wins_week"], ["drag_wins_week"]]})
        none = [k["type"] for k in ec.week_challenges("2026-12-21", ws_BEST, ws_LAST, {"racers": 2, "draggers": 2}, c)]
        self.assertNotIn("race_wins_week", none)
        self.assertNotIn("drag_wins_week", none)
        both = [k["type"] for k in ec.week_challenges("2026-12-21", ws_BEST, ws_LAST, {"racers": 3, "draggers": 3}, c)]
        self.assertEqual(both, ["race_wins_week", "drag_wins_week"])

    def test_rivals_are_counted_from_the_28_days_before_the_week(self):
        c = ws_cfg(weekly={"slots": [["race_wins_week"]], "per_week": 1})
        trio = [ws_race("2026-12-01 20:00:00", [(ws_A, "Alice", "finished"), (ws_B, "Bob", "finished"), (ws_C, "Carl", "finished")])]
        self.assertEqual([k["type"] for k in ws_comp(ws_HIST + trio, "2026-12-22 10:00:00", c)["weekly"]["items"]], ["race_wins_week"])
        old = [ws_race("2026-11-01 20:00:00", [(ws_A, "Alice", "finished"), (ws_B, "Bob", "finished"), (ws_C, "Carl", "finished")])]
        self.assertNotEqual([k["type"] for k in ws_comp(ws_HIST + old, "2026-12-22 10:00:00", c)["weekly"]["items"]], ["race_wins_week"])

    def test_contracts_goal_only_with_contracts_and_clamped_to_contract_days(self):
        c = ws_cfg(weekly={"slots": [["contracts_week"]], "per_week": 1})
        self.assertNotEqual(ec.week_challenges("2026-12-21", ws_BEST, ws_LAST, ws_QUIET, c)[0]["type"], "contracts_week")   # fallback
        c["contracts"].update(enabled=True, start="2026-12-26")            # Saturday: 2 days x 3 contracts
        k = ec.week_challenges("2026-12-21", ws_BEST, ws_LAST, ws_QUIET, c)[0]
        self.assertEqual((k["type"], k["count"]), ("contracts_week", 6))

    def test_changes_apply_forward_only(self):
        c = ws_cfg(weekly={"changes": [{"from": "2026-12-28", "salt": "2", "types": {"routes_week": {"money": 9999}}}]})
        self.assertEqual(ws_shape(ec.week_challenges("2026-12-21", ws_BEST, ws_LAST, ws_QUIET, c)), ws_GOLDEN["2026-12-21"])
        later = ec.week_challenges("2026-12-28", ws_BEST, ws_LAST, ws_QUIET, c)
        self.assertTrue(all(k["money"] == 9999 for k in later if k["type"] == "routes_week"))


class WsWeeklyPayTest(unittest.TestCase):
    def setUp(self):
        self.c = ws_cfg(weekly={"slots": [["routes_week"], ["days_week"]]})

    def test_routes_goal_pays_once_at_the_third_route(self):
        e = ws_HIST + [ws_run(ws_B, "Bob", 64000, "2026-12-22 10:00:00", ws_R1), ws_run(ws_B, "Bob", 99999, "2026-12-22 10:05:00", ws_R2),
                    ws_run(ws_B, "Bob", 64500, "2026-12-23 10:00:00", ws_R1), ws_run(ws_B, "Bob", 141000, "2026-12-24 10:00:00", ws_R3),
                    ws_run(ws_B, "Bob", 139000, "2026-12-24 10:05:00", ws_R3)]
        r = ws_comp(e, "2026-12-24 12:00:00", self.c)
        rows = ws_hist(r, ws_B, "weekly challenge: Finish 3 different routes")
        self.assertEqual([(h["at"], h["money"], h["xp"]) for h in rows], [("2026-12-24 10:00:00", 2500, 50)])
        self.assertEqual(r["people"][ws_B]["weekly"], 1)
        k = r["weekly"]["items"][0]
        self.assertEqual(list(k["done"]), [ws_B])

    def test_days_goal_counts_race_days_too_and_resets_on_monday(self):
        e = ws_HIST + [ws_run(ws_B, "Bob", 64000, f"2026-12-{d} 10:00:00", ws_R1) for d in (21, 22, 23)]
        e += [ws_race("2026-12-27 23:59:00", [(ws_A, "Alice", "finished"), (ws_B, "Bob", "dnf")])]
        r = ws_comp(e, "2026-12-27 23:59:30", self.c)
        self.assertEqual(len(ws_hist(r, ws_B, "weekly challenge: Drive on 4 different days")), 1)
        r2 = ws_comp(e + [ws_run(ws_B, "Bob", 64000, "2026-12-28 00:00:00", ws_R1)], "2026-12-28 01:00:00", self.c)
        mine = ec.weekly_private(r2, ws_B)
        self.assertEqual(mine["week"], "2026-12-28")
        self.assertEqual(next(x["progress"] for x in mine["items"] if x["type"] == "days_week"), 1)

    def test_improve_counts_only_beating_the_best_from_before_the_week(self):
        c = ws_cfg(weekly={"slots": [["improve_week"]], "per_week": 1, "types": {"improve_week": {"count": 2}}})
        e = ws_HIST + [ws_run(ws_B, "Bob", 70000, "2026-12-22 10:00:00", ws_R1),        # slower: no
                    ws_run(ws_B, "Bob", 66000, "2026-12-22 10:05:00", ws_R1),        # a PB of this week, still slower than 65.000: no
                    ws_run(ws_B, "Bob", 64000, "2026-12-22 10:10:00", ws_R1),        # beats 65.000 from before the week: yes
                    ws_run(ws_B, "Bob", 99000, "2026-12-22 10:20:00", ws_R2)]        # new route for Bob: no
        r = ws_comp(e, "2026-12-22 12:00:00", c)
        self.assertEqual(ec.weekly_private(r, ws_B)["items"][0]["progress"], 1)
        r = ws_comp(e + [ws_run(ws_B, "Bob", 139000, "2026-12-23 10:00:00", ws_R3)], "2026-12-23 12:00:00", c)
        self.assertTrue(ec.weekly_private(r, ws_B)["items"][0]["done"])

    def test_route_of_the_week_target(self):
        c = ws_cfg(weekly={"slots": [["route_week"]], "per_week": 1, "salt": "x"})
        k = ec.week_challenges("2026-12-21", ws_BEST, ws_LAST, ws_QUIET, c)[0]
        rk, target = k["route_key"], k["target_ms"]
        kind, aid = rk.split(":")
        slow = ws_run(ws_C, "Carl", target + 1, "2026-12-22 10:00:00", rk)
        ok = ws_run(ws_C, "Carl", target, "2026-12-22 10:10:00", rk)
        self.assertFalse(ws_hist(ws_comp(ws_HIST + [slow], "2026-12-22 12:00:00", c), ws_C, "weekly challenge"))
        r = ws_comp(ws_HIST + [slow, ok], "2026-12-22 12:00:00", c)
        self.assertEqual(len(ws_hist(r, ws_C, "weekly challenge: Route of the week")), 1)
        self.assertEqual(ec.weekly_private(r, ws_C)["items"][0]["best_week_ms"], target)

    def test_race_and_drag_goals_need_different_rivals(self):
        c = ws_cfg(weekly={"slots": [["race_wins_week"], ["drag_wins_week"]], "types": {"drag_wins_week": {"count": 2}}})
        rivals = [ws_race(f"2026-12-0{i} 20:00:00", [(ws_A, "Alice", "finished"), (ws_B, "Bob", "finished"), (ws_C, "Carl", "finished")],
                       aid=str(i)) for i in (1, 2)]
        rivals += [ws_drag(ws_A, "Alice", "2026-12-01 20:00:00", "Bob"), ws_drag(ws_B, "Bob", "2026-12-02 20:00:00", "Carl"),
                   ws_drag(ws_C, "Carl", "2026-12-03 20:00:00", "Alice")]
        same = [ws_race(f"2026-12-2{i} 20:00:00", [(ws_A, "Alice", "finished"), (ws_B, "Bob", "finished")], aid=f"x{i}") for i in (2, 3)]
        r = ws_comp(ws_HIST + rivals + same, "2026-12-24 12:00:00", c)
        self.assertEqual([k["type"] for k in r["weekly"]["items"]], ["race_wins_week", "drag_wins_week"])
        self.assertEqual(ec.weekly_private(r, ws_A)["items"][0]["progress"], 1)          # 2 wins, 1 rival
        r = ws_comp(ws_HIST + rivals + same + [ws_race("2026-12-24 20:00:00", [(ws_A, "Alice", "finished"), (ws_C, "Carl", "finished")], aid="y")],
                 "2026-12-24 21:00:00", c)
        self.assertTrue(ec.weekly_private(r, ws_A)["items"][0]["done"])
        d2 = [ws_drag(ws_A, "Alice", "2026-12-22 21:00:00", "Bob"), ws_drag(ws_A, "Alice", "2026-12-22 21:05:00", "B o b")]
        self.assertEqual(ec.weekly_private(ws_comp(ws_HIST + rivals + d2, "2026-12-23 10:00:00", c), ws_A)["items"][1]["progress"], 1)

    def test_contracts_goal_counts_daily_contracts(self):
        c = ws_cfg(weekly={"slots": [["contracts_week"]], "per_week": 1, "types": {"contracts_week": {"count": 2}}})
        c["contracts"].update(enabled=True, start="2026-12-01")
        e = list(ws_HIST)
        for d in (22, 23):
            items = ws_comp(e, f"2026-12-{d} 00:30:00", c)["contracts"]["items"]
            fin = next(k for k in items if k["type"] == "finish_route")
            e.append(ws_run(ws_B, "Bob", 200000, f"2026-12-{d} 10:00:00", fin["route_key"]))
        r = ws_comp(e, "2026-12-23 12:00:00", c)
        self.assertEqual(r["people"][ws_B]["contracts"], 2)
        self.assertEqual(len(ws_hist(r, ws_B, "weekly challenge: Complete 2 daily contracts")), 1)

    def test_order_and_duplicates_do_not_matter(self):
        e = ws_HIST + [ws_run(ws_B, "Bob", 64000 - i, f"2026-12-2{2 + i % 3} 1{i}:00:00", (ws_R1, ws_R2, ws_R3)[i % 3]) for i in range(6)]
        want = ws_comp(e, "2026-12-26 12:00:00", self.c)
        mixed = e + e[3:5]
        random.Random(4).shuffle(mixed)
        got = ws_comp(mixed, "2026-12-26 12:00:00", self.c)
        self.assertEqual([d["money"] for d in got["drivers"]], [d["money"] for d in want["drivers"]])
        self.assertEqual(ec.weekly_public(got), ec.weekly_public(want))

    def test_exports_names_only(self):
        e = ws_HIST + [ws_run(ws_B, "Bob", 64000, "2026-12-22 10:00:00", ws_R1), ws_run(ws_B, "Bob", 99999, "2026-12-22 10:05:00", ws_R2),
                    ws_run(ws_B, "Bob", 141000, "2026-12-24 10:00:00", ws_R3)]
        r = ws_comp(e, "2026-12-24 12:00:00", self.c)
        doc = ec.export_doc(r, self.c)
        self.assertEqual(doc["weekly"]["label"], "2026-W52")
        self.assertEqual(doc["weekly"]["items"][0]["done"], [{"driver": "Bob", "at": "2026-12-24 10:00:00"}])
        bob = next(d for d in doc["drivers"] if d["driver"] == "Bob")
        self.assertEqual((bob["weekly"], bob["weekly_now"]), (1, {"done": [1], "progress": [3, 2]}))
        blob = json.dumps(doc) + json.dumps(ec.private_doc(r, self.c)["players"])
        self.assertNotRegex(blob, r"7656119\d{10}")
        me = ec.private_doc(r, self.c)["players"][ec.private_key(ws_B)]["weekly"]
        self.assertEqual((me["done_week"], me["earned_week"], me["total"]), (1, 2500, 1))


# ==================================================================== S. sponsor deals
def ws_sp_cfg(**over):
    return ws_cfg(sponsors=over)


ws_RICH = [ws_run(s, n, 60000 + i, f"2026-12-1{i % 5} 1{i % 10}:00:00", (ws_R1, ws_R2, ws_R3, ws_R4)[i % 4]) for s, n in ((ws_A, "Alice"), (ws_B, "Bob"))
        for i in range(40)]           # 40 runs each before 2026-12-21: enough XP for the Ring Regular rank


class WsSponsorBookTest(unittest.TestCase):
    def test_defaults_valid_and_off(self):
        self.assertFalse(ec.sponsor_book(json.loads(json.dumps(ec.DEFAULTS)), "2026-12-21")["deals"])
        b = ec.sponsor_book(ws_sp_cfg(), "2026-12-21")
        self.assertEqual(sorted(b["deals"]), ["funkenflug", "graufalke", "kurvenkind", "nachtschicht", "schotterfrei", "steilhang"])
        names = [d["name"] for d in b["deals"].values()]
        self.assertEqual(len(set(names)), 6)

    def test_bad_deals_are_skipped(self):
        c = ws_sp_cfg(deals={"free": {"name": "Free Money", "weekly": {"money": 99999}},
                          "typo": {"name": "Typo", "requires": {"rank": "Ring Legnd"}, "terms": {"routes": 1}},
                          "Bad Id": {"name": "x", "terms": {"routes": 1}},
                          "dnfonly": {"name": "x", "terms": {"max_dnf": 0}},
                          "kurvenkind": {"enabled": False}})
        self.assertEqual(sorted(ec.sponsor_book(c, "2026-12-21")["deals"]),
                         ["funkenflug", "graufalke", "nachtschicht", "schotterfrei", "steilhang"])


class WsSponsorActionTest(unittest.TestCase):
    def setUp(self):
        self.c = ws_sp_cfg()

    def check(self, e, ts, sid, action, **params):
        r = ws_comp(e, ts, self.c)
        return ec.check_action(r, self.c, sid, action, params, now=ws_at(ts))

    def test_off_or_before_start(self):
        c = json.loads(json.dumps(ec.DEFAULTS))
        r = ws_comp(ws_HIST, "2026-12-22 10:00:00", c)
        with self.assertRaisesRegex(ValueError, "not open yet"):
            ec.check_action(r, c, ws_A, "sponsor_sign", {"sponsor": "kurvenkind"}, now=ws_at("2026-12-22 10:00:00"))
        c = ws_sp_cfg(start="2026-12-24")
        r = ws_comp(ws_HIST, "2026-12-22 10:00:00", c)
        with self.assertRaisesRegex(ValueError, "not open yet"):
            ec.check_action(r, c, ws_A, "sponsor_sign", {"sponsor": "kurvenkind"}, now=ws_at("2026-12-22 10:00:00"))

    def test_sign_refusals(self):
        ts = "2026-12-22 10:00:00"
        with self.assertRaisesRegex(ValueError, "pick a sponsor"):
            self.check(ws_HIST, ts, ws_C, "sponsor_sign", sponsor="nope")
        with self.assertRaisesRegex(ValueError, "from the rank Ring Regular on"):
            self.check(ws_HIST, ts, ws_C, "sponsor_sign", sponsor="nachtschicht")
        entry, msg = self.check(ws_HIST, ts, ws_C, "sponsor_sign", sponsor="kurvenkind")
        self.assertEqual((entry["type"], entry["sponsor"]), ("sponsor_sign", "kurvenkind"))
        self.assertTrue(ec._entry_ok(entry))
        self.assertEqual(msg, "you now drive for Kurvenkind Coffee: €1,500 every week you finish 3 different routes a week")
        e = ws_HIST + [entry]
        with self.assertRaisesRegex(ValueError, "you already drive for Kurvenkind Coffee"):
            self.check(e, "2026-12-22 10:01:00", ws_C, "sponsor_sign", sponsor="kurvenkind")
        with self.assertRaisesRegex(ValueError, "end your deal with Kurvenkind Coffee first"):
            self.check(e, "2026-12-22 10:01:00", ws_C, "sponsor_sign", sponsor="funkenflug")

    def test_two_signings_a_week(self):
        e = list(ws_RICH)
        for i, (sp, t) in enumerate((("kurvenkind", "sponsor_sign"), ("kurvenkind", "sponsor_quit"),
                                     ("graufalke", "sponsor_sign"), ("graufalke", "sponsor_quit"))):
            entry, msg = self.check(e, f"2026-12-22 10:0{i}:00", ws_A, t, sponsor=sp)
            e.append(entry)
        self.assertIn("you can sign a new one on Monday", msg)
        with self.assertRaisesRegex(ValueError, "2 sponsor deals a week: try again on Monday"):
            self.check(e, "2026-12-22 10:09:00", ws_A, "sponsor_sign", sponsor="steilhang")
        self.check(e, "2026-12-28 00:00:01", ws_A, "sponsor_sign", sponsor="steilhang")
        with self.assertRaisesRegex(ValueError, "no sponsor deal"):
            self.check(e, "2026-12-22 10:09:00", ws_A, "sponsor_quit", sponsor="graufalke")

    def test_quit_needs_the_current_deal(self):
        entry, _ = self.check(ws_HIST, "2026-12-22 10:00:00", ws_C, "sponsor_sign", sponsor="kurvenkind")
        with self.assertRaisesRegex(ValueError, "already ended"):
            self.check(ws_HIST + [entry], "2026-12-22 10:01:00", ws_C, "sponsor_quit", sponsor="graufalke")

    def test_garage_and_chapter_conditions(self):
        c = ws_sp_cfg(deals={"schotterfrei": {"requires": {"chapter": 3}}})          # no rank: only chapter + garage
        r = ws_comp(ws_RICH, "2026-12-22 10:00:00", c)
        with self.assertRaisesRegex(ValueError, "Sports, Super, Race or Formula and prototype car in your garage first"):
            ec.check_action(r, c, ws_A, "sponsor_sign", {"sponsor": "schotterfrei"}, now=ws_at("2026-12-22 10:00:00"))
        car = ws_act(ws_A, "2026-12-21 09:00:00", "buy_car", car="ks_bmw_m2_coupe", name="BMW M2 Coupe", price=0)
        r = ws_comp(ws_RICH + [car], "2026-12-22 10:00:00", c)
        ec.check_action(r, c, ws_A, "sponsor_sign", {"sponsor": "schotterfrei"}, now=ws_at("2026-12-22 10:00:00"))   # chapters off
        c["chapters"] = {"enabled": True}
        with self.assertRaisesRegex(ValueError, "finished story chapter 3"):
            ec.check_action(r, c, ws_A, "sponsor_sign", {"sponsor": "schotterfrei"}, now=ws_at("2026-12-22 10:00:00"))
        r["people"][ws_A]["chapter_n"] = 3                   # the chapters fold keeps this (part 4 merge)
        ec.check_action(r, c, ws_A, "sponsor_sign", {"sponsor": "schotterfrei"}, now=ws_at("2026-12-22 10:00:00"))


class WsSponsorFoldTest(unittest.TestCase):
    def setUp(self):
        self.c = ws_sp_cfg()

    def test_weekly_bonus_at_sunday_and_only_after_signing(self):
        e = ws_HIST + [ws_run(ws_C, "Carl", 151000, "2026-12-21 09:00:00", ws_R3),          # before the signing: not counted
                    ws_act(ws_C, "2026-12-21 10:00:00", "sponsor_sign", sponsor="kurvenkind"),
                    ws_run(ws_C, "Carl", 70000, "2026-12-22 10:00:00", ws_R1), ws_run(ws_C, "Carl", 95000, "2026-12-23 10:00:00", ws_R2)]
        r = ws_comp(e, "2026-12-28 08:00:00", self.c)
        self.assertFalse(ws_hist(r, ws_C, "weekly bonus"))
        self.assertTrue(ws_hist(r, ws_C, "terms not met in your first week"))
        e.append(ws_run(ws_C, "Carl", 152000, "2026-12-27 23:59:00", ws_R3))
        late = ws_comp(e, "2026-12-28 08:00:00", self.c)                         # the clock alone settles the week ...
        rows = [(h["at"], h["money"], h["xp"]) for h in ws_hist(late, ws_C, "weekly bonus")]
        self.assertEqual(rows, [("2026-12-27 23:59:59", 1500, 20)])
        nxt = ws_comp(e + [ws_run(ws_D, "Dora", 70000, "2026-12-29 10:00:00", ws_R4)], "2026-12-29 12:00:00", self.c)
        self.assertEqual(nxt["people"][ws_C]["money"], late["people"][ws_C]["money"])  # ... exactly like a later entry does

    def test_per_event_bonus_merged_and_capped(self):
        e = ws_HIST + [ws_act(ws_C, "2026-12-21 10:00:00", "sponsor_sign", sponsor="kurvenkind")]
        e += [ws_run(ws_C, "Carl", 200000 - i, f"2026-12-22 1{i // 5}:{i % 5}0:00", (ws_R1, ws_R2, ws_R3, ws_R4)[i // 5]) for i in range(20)]
        r = ws_comp(e, "2026-12-22 20:00:00", self.c)
        rows = ws_hist(r, ws_C, "Kurvenkind Coffee bonus")
        self.assertEqual(len(rows), 10)                          # EUR 500 a day / EUR 50 per paid finish
        self.assertIn("finish + new route + Kurvenkind Coffee bonus", rows[0]["what"])
        self.assertEqual(r["people"][ws_C]["sponsor_money"], 500)

    def test_first_week_grace_then_two_misses_drop_with_cooldown(self):
        e = ws_RICH + [ws_act(ws_A, "2026-12-26 10:00:00", "sponsor_sign", sponsor="kurvenkind")]
        r = ws_comp(e, "2027-01-12 10:00:00", self.c)               # silent weeks: W52 grace, W53 miss 1, W01 miss 2 -> dropped
        p = r["people"][ws_A]
        self.assertTrue(ws_hist(r, ws_A, "first week"))
        self.assertEqual([h["at"] for h in ws_hist(r, ws_A, "terms missed this week")], ["2027-01-03 23:59:59"])
        self.assertEqual([h["at"] for h in ws_hist(r, ws_A, "ended your deal")], ["2027-01-10 23:59:59"])
        self.assertNotIn(ws_A, r["deals"])
        self.assertEqual(r["sp_cool"][(ws_A, "kurvenkind")], "2027-01-18")
        self.assertEqual(r["sp_past"][ws_A][-1]["end"], "dropped")
        self.assertEqual(p["money"], ws_comp(ws_RICH, "2027-01-12 10:00:00", self.c)["people"][ws_A]["money"])   # nothing taken
        with self.assertRaisesRegex(ValueError, "dropped you: they sign you again from 2027-01-18"):
            ec.check_action(r, self.c, ws_A, "sponsor_sign", {"sponsor": "kurvenkind"}, now=ws_at("2027-01-12 10:00:00"))
        r = ws_comp(e, "2027-01-18 10:00:00", self.c)
        ec.check_action(r, self.c, ws_A, "sponsor_sign", {"sponsor": "kurvenkind"}, now=ws_at("2027-01-18 10:00:00"))

    def test_loyalty_steps_up_to_the_cap(self):
        c = ws_sp_cfg(loyalty_step_pct=10, loyalty_max_pct=20)
        e = ws_HIST + [ws_act(ws_C, "2026-12-21 08:00:00", "sponsor_sign", sponsor="kurvenkind")]
        for w in range(4):
            mon = ec.week_add("2026-12-21", w)
            e += [ws_run(ws_C, "Carl", 200000, f"{mon} 1{i}:00:00", (ws_R1, ws_R2, ws_R3)[i]) for i in range(3)]
        r = ws_comp(e, "2027-01-18 10:00:00", c)
        self.assertEqual([h["money"] for h in ws_hist(r, ws_C, "weekly bonus")], [1500, 1650, 1800, 1800])

    def test_dnf_term_and_a_late_race_never_changes_a_settled_week(self):
        e = ws_RICH + [ws_act(ws_A, "2026-12-21 08:00:00", "sponsor_sign", sponsor="graufalke")]
        e += [ws_run(ws_A, "Alice", 59000 + d, f"2026-12-2{d} 10:00:00", ws_R1) for d in (1, 2, 3)]
        ok = ws_comp(e, "2026-12-28 00:01:00", self.c)
        self.assertEqual(len(ws_hist(ok, ws_A, "Graufalke Insurance weekly bonus")), 1)
        late = ws_race("2026-12-27 23:59:30", [(ws_B, "Bob", "finished"), (ws_A, "Alice", "dnf")], seen="2026-12-28 00:01:30")
        self.assertEqual(ws_comp(e + [late], "2026-12-28 00:02:00", self.c)["people"][ws_A]["money"], ok["people"][ws_A]["money"])
        on_time = dict(late, seen="2026-12-27 23:59:50")
        r = ws_comp(e + [on_time], "2026-12-28 00:02:00", self.c)
        self.assertFalse(ws_hist(r, ws_A, "Graufalke Insurance weekly bonus"))

    def test_race_sponsor_pays_per_counted_finish(self):
        e = ws_RICH + [ws_act(ws_A, "2026-12-21 08:00:00", "sponsor_sign", sponsor="nachtschicht"),
                    ws_race("2026-12-22 20:00:00", [(ws_B, "Bob", "finished"), (ws_A, "Alice", "finished")])]
        r = ws_comp(e, "2026-12-22 21:00:00", self.c)
        row = ws_hist(r, ws_A, "in a race")[0]
        self.assertEqual((row["what"], row["money"]), ("P2 of 2 in a race + Nachtschicht Motor Oil bonus", 150))

    def test_quit_and_switch_count_only_from_the_new_signing(self):
        e = ws_RICH + [ws_act(ws_A, "2026-12-21 08:00:00", "sponsor_sign", sponsor="kurvenkind")]
        e += [ws_run(ws_A, "Alice", 59000, f"2026-12-21 1{i}:00:00", (ws_R1, ws_R2, ws_R3)[i]) for i in range(3)]
        e += [ws_act(ws_A, "2026-12-22 08:00:00", "sponsor_quit", sponsor="kurvenkind"),
              ws_act(ws_A, "2026-12-22 08:01:00", "sponsor_sign", sponsor="steilhang"),
              ws_run(ws_A, "Alice", 58000, "2026-12-23 10:00:00", ws_R1)]
        r = ws_comp(e, "2026-12-28 10:00:00", self.c)
        self.assertFalse(ws_hist(r, ws_A, "Kurvenkind Coffee weekly bonus"))
        self.assertTrue(ws_hist(r, ws_A, "Steilhang Energy: terms not met in your first week"))
        self.assertEqual([x["end"] for x in r["sp_past"][ws_A]], ["quit"])

    def test_a_signing_while_a_deal_runs_replaces_it(self):
        e = ws_RICH + [ws_act(ws_A, "2026-12-21 08:00:00", "sponsor_sign", sponsor="kurvenkind"),
                    ws_act(ws_A, "2026-12-21 09:00:00", "sponsor_sign", sponsor="graufalke")]
        r = ws_comp(e, "2026-12-21 10:00:00", self.c)
        self.assertEqual(r["deals"][ws_A]["id"], "graufalke")
        self.assertEqual(r["sp_past"][ws_A][-1]["end"], "switched")

    def test_withdrawn_sponsor_ends_the_deal_at_the_week_end(self):
        e = ws_HIST + [ws_act(ws_C, "2026-12-21 10:00:00", "sponsor_sign", sponsor="kurvenkind")]
        c = ws_sp_cfg(changes=[{"from": "2026-12-28", "deals": {"kurvenkind": {"enabled": False}}}])
        r = ws_comp(e, "2027-01-05 10:00:00", c)
        self.assertEqual([h["at"] for h in ws_hist(r, ws_C, "no longer in the career")], ["2027-01-03 23:59:59"])
        self.assertEqual(r["sp_past"][ws_C][-1]["end"], "withdrawn")

    def test_garage_term_is_checked_at_the_week_end(self):
        c = ws_sp_cfg(deals={"schotterfrei": {"requires": {}}})
        car = ws_act(ws_A, "2026-12-20 09:00:00", "buy_car", car="ks_bmw_m2_coupe", name="BMW M2 Coupe", price=0)
        e = ws_RICH + [car, ws_act(ws_A, "2026-12-21 08:00:00", "sponsor_sign", sponsor="schotterfrei")]
        e += [ws_run(ws_A, "Alice", 59000, f"2026-12-21 1{i}:00:00", (ws_R1, ws_R2, ws_R3, ws_R4)[i % 4], ) for i in range(4)]
        e += [ws_run(ws_A, "Alice", 59000, "2026-12-22 10:00:00", "TIMEATTACK:5555")]
        self.assertEqual(len(ws_hist(ws_comp(e, "2026-12-28 10:00:00", c), ws_A, "Schotterfrei Tyres weekly bonus")), 1)
        sold = ws_act(ws_A, "2026-12-27 20:00:00", "sell_car", car="ks_bmw_m2_coupe", name="BMW M2 Coupe", refund=0)
        r = ws_comp(e + [sold], "2026-12-28 10:00:00", c)
        self.assertFalse(ws_hist(r, ws_A, "Schotterfrei Tyres weekly bonus"))

    def test_sponsor_xp_can_complete_a_rank_achievement_stamped_at_the_week_end(self):
        c = ws_sp_cfg(deals={"kurvenkind": {"weekly": {"money": 0, "xp": 300}}})
        c["achievements"]["enabled"] = True
        e = ws_HIST + [ws_act(ws_C, "2026-12-21 10:00:00", "sponsor_sign", sponsor="kurvenkind")]
        e += [ws_run(ws_C, "Carl", 200000, f"2026-12-22 1{i}:00:00", (ws_R1, ws_R2, ws_R4)[i]) for i in range(3)]
        r = ws_comp(e, "2026-12-28 10:00:00", c)
        self.assertEqual(r["people"][ws_C]["ach"].get("rank_local"), "2026-12-27 23:59:59")

    def test_exports(self):
        e = ws_HIST + [ws_act(ws_C, "2026-12-21 10:00:00", "sponsor_sign", sponsor="kurvenkind"),
                    ws_run(ws_C, "Carl", 70000, "2026-12-22 10:00:00", ws_R1)]
        r = ws_comp(e, "2026-12-22 12:00:00", self.c)
        doc = ec.export_doc(r, self.c)
        self.assertTrue(doc["sponsors"]["open"])
        self.assertEqual({x["id"]: x["drivers"] for x in doc["sponsors"]["list"]}["kurvenkind"], 1)
        carl = next(d for d in doc["drivers"] if d["driver"] == "Carl")
        self.assertEqual((carl["sponsor"], carl["sponsor_terms"]), ("Kurvenkind Coffee", [{"term": "routes", "have": 1, "need": 3, "ok": False}]))
        priv = ec.private_doc(r, self.c)
        me = priv["players"][ec.private_key(ws_C)]["sponsorship"]
        self.assertEqual((me["deal"]["name"], me["deal"]["next_bonus"], me["signs_left"], me["deal"]["first_week"]),
                         ("Kurvenkind Coffee", 1500, 1, True))
        self.assertEqual(me["deal"]["terms"][0]["text"], "finish 3 different routes a week")
        self.assertEqual(next(o for o in me["offers"] if o["id"] == "graufalke")["why"], "end your deal with Kurvenkind Coffee first")
        self.assertEqual([x["id"] for x in priv["shop"]["sponsors"]][:2], ["kurvenkind", "graufalke"])
        self.assertNotRegex(json.dumps(doc) + json.dumps(priv["players"]), r"7656119\d{10}")
        self.assertEqual(r["recent"][1]["what"], "signed with Kurvenkind Coffee")


class WsApplyOnceTest(unittest.TestCase):
    """The website / relay path: evo_actions.validate -> apply_once -> check_action -> ledger -> exports (temp files)."""

    def test_sign_and_quit_through_apply_once(self):
        import shutil
        import tempfile
        ea_spec = importlib.util.spec_from_file_location("evo_actions_ws", os.path.join(HERE, "evo_actions.py"))
        ea = importlib.util.module_from_spec(ea_spec)
        ea_spec.loader.exec_module(ea)
        tmp = tempfile.mkdtemp()
        saved = ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN
        try:
            ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK = (
                os.path.join(tmp, n) for n in ("j.jsonl", "l.jsonl", "board.json", "private.json", "cfg.json", "lock"))
            ec._SEEN = None
            with open(ec.CONFIG, "w", encoding="utf-8") as f:
                json.dump({"sponsors": {"enabled": True, "start": "2026-11-30"}}, f)
            ec.append_jsonl(ec.JOURNAL, ws_HIST)
            now = ws_at("2026-12-22 10:00:00")
            op, payload = _shape(ea, "sponsor_sign", {"sponsor": "kurvenkind"})
            msg = ea.apply_once(ec, ws_C, op, payload, ref="box|7|1", now=now)
            self.assertIn("Kurvenkind Coffee", msg)
            self.assertEqual(ea.apply_once(ec, ws_C, op, payload, ref="box|7|1", now=now), msg)     # a resent item: once
            led = ec.read_jsonl(ec.LEDGER)
            self.assertEqual([(x["type"], x["sponsor"]) for x in led], [("sponsor_sign", "kurvenkind")])
            with open(ec.PRIVATE, encoding="utf-8") as f:
                me = json.load(f)["players"][ec.private_key(ws_C)]
            self.assertEqual(me["sponsorship"]["deal"]["id"], "kurvenkind")
            with self.assertRaisesRegex(ValueError, "already ended"):
                ea.apply_once(ec, ws_C, "sponsor_quit", {"sponsor": "graufalke"}, now=now + 60)
            ea.apply_once(ec, ws_C, "sponsor_quit", {"sponsor": "kurvenkind"}, now=now + 60)
            self.assertNotIn(ws_C, ec.compute(ec.all_entries(), ec.config(), now=now + 120)["deals"])
        finally:
            ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN = saved
            shutil.rmtree(tmp, ignore_errors=True)


class WsBothTogetherTest(unittest.TestCase):
    def test_real_stage_journal_with_everything_on(self):
        """The real stage files (Steam IDs never printed): turning both on changes no wallet before the start."""
        stage = HERE
        entries = ec.read_jsonl(os.path.join(stage, "career_journal.jsonl")) + ec.read_jsonl(os.path.join(stage, "career_ledger.jsonl"))
        if not entries:
            self.skipTest("no stage journal")
        off = ec.compute(entries, json.loads(json.dumps(ec.DEFAULTS)), now=ws_at("2026-12-16 20:00:00"))
        on = ec.compute(entries, ws_cfg(weekly={"start": "2026-12-21"}, sponsors={"start": "2026-12-21"}), now=ws_at("2026-12-16 20:00:00"))
        self.assertEqual([(d["driver"], d["money"], d["xp"]) for d in on["drivers"]], [(d["driver"], d["money"], d["xp"]) for d in off["drivers"]])
        later = ec.compute(entries, ws_cfg(weekly={"start": "2026-12-21"}, sponsors={"start": "2026-12-21"}), now=ws_at("2026-12-22 20:00:00"))
        self.assertEqual(len(later["weekly"]["items"]), 2)


# ====================================================================================================================
# PORTED 3/3: club races (scratch/club-races/test_club_races.py, 39 tests)
# ====================================================================================================================
cl_A, cl_B, cl_C, cl_D, cl_E = ("76561190000000201", "76561190000000202", "76561190000000203", "76561190000000204",
                                 "76561190000000205")
cl_NAMES = {cl_A: "Alice", cl_B: "Bob", cl_C: "Carl", cl_D: "Dan", cl_E: "Eve"}
cl_T0 = ec._epoch("2026-12-20 20:00:00")


def cl_cfg(**club):
    c = json.loads(json.dumps(ec.DEFAULTS))
    c["club"].update({"enabled": True, **club})
    return c


def cl_at(sec):
    return ec.now_ts(cl_T0 + sec)


def cl_run(sid, ms, ts, aid="1111"):
    return {"sig": f"{ts}|{sid}|{ms}|{aid}", "type": "run", "ts": ts, "kind": "TIMEATTACK", "aid": aid, "sid": sid,
            "driver": cl_NAMES.get(sid, "Guest"), "ms": ms}


def cl_race(ts, players, aid="9999", opened=None, seen=None, start=None, group="37"):
    """Like the Tracker: sig begins with the lobby-open time, ts = the last finisher's line; finishers first."""
    e = {"sig": f"{opened or ts}.000|R|{aid}|{group}", "type": "race", "ts": ts, "kind": "RACE", "aid": aid,
         "players": [{"sid": s, "driver": cl_NAMES.get(s, "Guest"), "pos": i + 1, "status": st}
                     for i, (s, st) in enumerate(players)]}
    if seen:
        e["seen"] = seen
    if start:
        e["start"] = start
    return e


def cl_rich(sid, n, start="2026-12-20 10:00:00"):
    """n first finishes on different routes: 650 each."""
    base = ec._epoch(start)
    return [cl_run(sid, 60000, ec.now_ts(base + i), aid=f"c{sid[-3:]}{i}") for i in range(n)]


class ClK:
    """Entries + a clock; act() validates like the relay (check_action) and appends."""

    def __init__(self, entries, c=None, now=cl_T0):
        self.entries, self.c, self.now = list(entries), c or cl_cfg(), now

    def result(self, now=None):
        return ec.compute(self.entries, self.c, now=now or self.now)

    def act(self, sid, action, params, now=None):
        entry, msg = ec.check_action(self.result(now), self.c, sid, action, params, now or self.now)
        self.entries.append(entry)
        return entry, msg

    def enter(self, sid, level="pro", now=None):
        return self.act(sid, "club_enter", {"level": level}, now)[0]["entry"]

    def money(self, sid, now=None):
        return self.result(now)["people"][sid]["money"]

    def entry(self, eid, now=None):
        return self.result(now)["club"][eid]


def cl_wallets(n=10, who=(cl_A, cl_B, cl_C, cl_D, cl_E)):
    out = []
    for s in who:
        out += cl_rich(s, n)
    return out                                       # 6,500 each with n=10


# ============================================================ A. rules helpers
class ClRulesTest(unittest.TestCase):
    def test_defaults_are_off_and_proposed(self):
        cr = ec.club_rules(json.loads(json.dumps(ec.DEFAULTS)), "2026-12-20")
        self.assertFalse(cr["enabled"])
        self.assertEqual([(x["id"], x["fee"]) for x in ec.club_levels(cr).values()], [("club", 500), ("pro", 2000), ("elite", 5000)])
        self.assertEqual((cr["window_minutes"], cr["min_starters"], cr["entries_per_day"], cr["house_pct"]), (120, 2, 6, 0))

    def test_dated_change_applies_from_its_day_and_bonus_merges_per_key(self):
        c = cl_cfg(changes=[{"from": "2026-12-21", "split": {"2": [70, 30]}, "finish_bonus": {"money": 400}}])
        self.assertEqual(ec.club_split(ec.club_rules(c, "2026-12-20"), 2), [100])
        cr = ec.club_rules(c, "2026-12-21")
        self.assertEqual(ec.club_split(cr, 2), [70, 30])
        self.assertEqual((cr["finish_bonus"]["money"], cr["finish_bonus"]["paid_per_day"]), (400, 3))

    def test_levels_skip_bad_rows(self):
        cr = {"levels": [{"id": "a", "fee": 100}, {"id": "a", "fee": 200}, {"id": "Bad Id", "fee": 100}, {"id": "z", "fee": 0}, "x",
                         {"id": "b", "name": "B" * 50, "fee": "300"}]}
        self.assertEqual([(x["id"], x["fee"], len(x["name"])) for x in ec.club_levels(cr).values()], [("a", 100, 1), ("b", 300, 30)])

    def test_split_picks_the_largest_table_that_fits(self):
        cr = ec.club_rules(cl_cfg(), "2026-12-20")
        self.assertEqual([ec.club_split(cr, n) for n in (1, 2, 3, 4, 5, 6, 9)],
                         [[100], [100], [65, 35], [50, 30, 20], [45, 30, 25], [40, 25, 20, 15], [40, 25, 20, 15]])
        self.assertEqual(ec.club_split({"split": {"3": [0, 0], "2": [True], "4": "x"}}, 4), [100])

    def test_payouts_always_add_up(self):
        self.assertEqual(ec.club_payouts(6000, [65, 35], 2), [3900, 2100])
        self.assertEqual(ec.club_payouts(8000, [50, 30, 20], 2), [5000, 3000])          # 2 of 4 finished: 62.5/37.5
        self.assertEqual(ec.club_payouts(1001, [50, 30, 20], 3), [501, 300, 200])        # the rest goes to the winner
        self.assertEqual(ec.club_payouts(900, [0, 100], 1), [900])
        self.assertEqual(ec.club_payouts(900, [100], 3), [900, 0, 0])
        rnd = random.Random(5)
        for _ in range(500):
            total, sh = rnd.randrange(0, 10 ** 6), [rnd.randrange(0, 60) for _ in range(rnd.randrange(1, 6))]
            f = rnd.randrange(1, 8)
            out = ec.club_payouts(total, sh, f)
            self.assertEqual((sum(out), len(out)), (total, max(f, len(out))))
            self.assertTrue(all(x >= 0 for x in out))


# ============================================================ B. website actions
class ClEnterLeaveTest(unittest.TestCase):
    def setUp(self):
        self.k = ClK(cl_wallets())

    def test_refused_while_off(self):
        k = ClK(cl_wallets(), c=json.loads(json.dumps(ec.DEFAULTS)))
        with self.assertRaisesRegex(ValueError, "not open yet"):
            k.enter(cl_A)

    def test_enter_charges_the_fee_and_shows_publicly(self):
        eid = self.k.enter(cl_A, "pro")
        r = self.k.result()
        self.assertEqual(r["people"][cl_A]["money"], 6500 - 2000)
        self.assertEqual(r["recent"][0]["what"], "entered the Pro club race (€2,000)")
        self.assertEqual(r["recent"][0]["money"], 0)
        x = r["club"][eid]
        self.assertEqual((x["state"], x["level"], x["fee"], x["entered"]), ("open", "pro", 2000, cl_at(0)))
        self.assertEqual(r["next_clock"], int(cl_T0 + 120 * 60) + 1)

    def test_enter_rules(self):
        with self.assertRaisesRegex(ValueError, "pick a fee level"):
            self.k.enter(cl_A, "gold")
        poor = ClK(cl_rich(cl_A, 1) + cl_rich(cl_B, 1))                                           # 650 each
        with self.assertRaisesRegex(ValueError, "not enough money: the Pro entry fee is €2,000"):
            poor.enter(cl_A, "pro")
        poor.enter(cl_A, "club")
        self.k.enter(cl_A)
        with self.assertRaisesRegex(ValueError, "one club race at a time"):
            self.k.enter(cl_A, "club")

    def test_daily_entry_cap_counts_left_entries(self):
        for i in range(6):
            eid = self.k.enter(cl_A, "club", now=cl_T0 + 10 * i)
            self.k.act(cl_A, "club_leave", {"entry": eid}, now=cl_T0 + 10 * i + 5)
        with self.assertRaisesRegex(ValueError, "6 club races a day"):
            self.k.enter(cl_A, "club", now=cl_T0 + 100)
        self.assertEqual(self.k.money(cl_A, cl_T0 + 100), 6500)                             # every fee came back
        self.k.enter(cl_A, "club", now=cl_T0 + 86400)                                       # tomorrow

    def test_leave_alone_gets_the_fee_back(self):
        eid = self.k.enter(cl_A)
        _, msg = self.k.act(cl_A, "club_leave", {"entry": eid}, now=cl_T0 + 60)
        self.assertEqual(msg, "left the Pro club race: €2,000 back")
        self.assertEqual((self.k.money(cl_A), self.k.entry(eid)["state"]), (6500, "left"))
        with self.assertRaisesRegex(ValueError, "no longer open"):
            self.k.act(cl_A, "club_leave", {"entry": eid})

    def test_leave_refused_once_somebody_else_entered_your_level(self):
        eid = self.k.enter(cl_A, "pro")
        self.k.enter(cl_C, "club", now=cl_T0 + 10)                                          # another level: no block
        self.k.act(cl_A, "club_leave", {"entry": eid}, now=cl_T0 + 20)
        eid = self.k.enter(cl_A, "pro", now=cl_T0 + 30)
        self.k.enter(cl_B, "pro", now=cl_T0 + 40)
        with self.assertRaisesRegex(ValueError, r"others are entered: you cannot leave now. Your entry ends at 22:00"):
            self.k.act(cl_A, "club_leave", {"entry": eid}, now=cl_T0 + 50)
        with self.assertRaisesRegex(ValueError, "not your entry"):
            self.k.act(cl_B, "club_leave", {"entry": eid}, now=cl_T0 + 50)

    def test_fold_ignores_a_hand_made_leave_that_check_action_would_refuse(self):
        eid = self.k.enter(cl_A, "pro")
        self.k.enter(cl_B, "pro", now=cl_T0 + 10)
        self.k.entries.append({"sig": "hand|leave", "type": "club_leave", "ts": cl_at(20), "sid": cl_A, "entry": eid})
        r = self.k.result(cl_T0 + 30)
        self.assertEqual((r["club"][eid]["state"], r["people"][cl_A]["money"]), ("open", 4500))

    def test_fold_ignores_a_second_open_entry(self):
        self.k.enter(cl_A, "pro")
        self.k.entries.append({"sig": "hand|enter", "type": "club_enter", "ts": cl_at(5), "sid": cl_A, "entry": "ffffffffff",
                               "level": "club", "fee": 500})
        r = self.k.result(cl_T0 + 10)
        self.assertNotIn("ffffffffff", r["club"])
        self.assertEqual(r["people"][cl_A]["money"], 4500)

    def test_bad_ledger_rows_are_skipped(self):
        self.k.entries.append({"sig": "bad1", "type": "club_enter", "ts": cl_at(5), "sid": cl_A, "entry": "x", "level": "pro", "fee": "lots"})
        self.k.entries.append({"sig": "bad2", "type": "club_leave", "ts": cl_at(5), "sid": cl_A})
        r = self.k.result(cl_T0 + 10)
        self.assertEqual((r["skipped"], r["people"][cl_A]["money"]), (2, 6500))


# ============================================================ C. the fold: which race decides, and the pay
class ClDecideTest(unittest.TestCase):
    def setUp(self):
        self.k = ClK(cl_wallets())
        self.base = {s: self.k.money(s) for s in cl_NAMES}

    def pay(self, ev, c=None):
        """Wallet change of each driver caused by the club entries alone (normal race pay taken out)."""
        no_club = [e for e in ev if not str(e.get("type", "")).startswith("club_")]
        r1, r0 = ec.compute(ev, c or self.k.c, now=self.k.now + 9000), ec.compute(no_club, c or self.k.c, now=self.k.now + 9000)
        return {s: r1["people"][s]["money"] - r0["people"][s]["money"] for s in r1["people"] if s in r0["people"]}

    def test_two_entered_winner_takes_both_fees_and_race_pay_is_unchanged(self):
        ea, eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        self.k.entries.append(cl_race(cl_at(600), [(cl_B, "finished"), (cl_A, "finished")], opened=cl_at(60)))
        r = self.k.result(cl_T0 + 700)
        self.assertEqual((r["club"][eb]["result"], r["club"][ea]["result"]), ("won", "lost"))
        self.assertEqual(self.pay(self.k.entries), {cl_A: -2000, cl_B: 2000, cl_C: 0, cl_D: 0, cl_E: 0})
        self.assertEqual(r["people"][cl_B]["money"], 6500 + 2000 + 500)                 # + normal race pay 300 + 200
        self.assertEqual(r["people"][cl_B]["history"][-1]["what"], "won the Pro club race (€4,000 pot, 2 entered)")
        self.assertEqual(r["people"][cl_A]["history"][-1]["what"], "P2 of 2 in the Pro club race: entry fee lost")
        self.assertEqual((r["people"][cl_B]["club_wins"], r["people"][cl_A]["club_races"]), (1, 1))
        self.assertIsNone(r["next_clock"])

    def test_three_entered_65_35(self):
        for i, s in enumerate((cl_A, cl_B, cl_C)):
            self.k.enter(s, "elite", now=cl_T0 + i)
        self.k.entries.append(cl_race(cl_at(600), [(cl_C, "finished"), (cl_A, "finished"), (cl_B, "finished")], opened=cl_at(60)))
        bonus = 250                                                                   # 3 entered finishers
        self.assertEqual(self.pay(self.k.entries), {cl_A: 5250 - 5000 + bonus, cl_B: -5000 + bonus, cl_C: 9750 - 5000 + bonus, cl_D: 0, cl_E: 0})

    def test_dnf_loses_and_shares_reweight(self):
        for i, s in enumerate((cl_A, cl_B, cl_C, cl_D)):
            self.k.enter(s, "club", now=cl_T0 + i)
        self.k.entries.append(cl_race(cl_at(600), [(cl_D, "finished"), (cl_B, "finished"), (cl_A, "dnf"), (cl_C, "dnf")], opened=cl_at(60)))
        r = self.k.result(cl_T0 + 700)
        self.assertEqual(self.pay(self.k.entries), {cl_A: -500, cl_B: 750 - 500, cl_C: -500, cl_D: 1250 - 500, cl_E: 0})
        self.assertEqual([r["people"][s]["history"][-1]["what"] for s in (cl_A, cl_C)],
                         ["did not finish in the Club club race: entry fee lost"] * 2)

    def test_one_entered_driver_in_a_race_keeps_the_entry_open(self):
        ea, eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        self.k.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_C, "finished")], opened=cl_at(60)))   # Bob not there
        r = self.k.result(cl_T0 + 700)
        self.assertEqual((r["club"][ea]["state"], r["people"][cl_A]["money"]), ("open", 4500 + 500))
        self.k.entries.append(cl_race(cl_at(1500), [(cl_A, "finished"), (cl_B, "finished")], aid="9998", opened=cl_at(900)))
        self.assertEqual(self.k.result(cl_T0 + 1600)["club"][ea]["result"], "won")

    def test_drivers_without_an_entry_are_ignored(self):
        ea, eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        self.k.entries.append(cl_race(cl_at(600), [(cl_C, "finished"), (cl_B, "finished"), (cl_D, "finished"), (cl_A, "finished")], opened=cl_at(60)))
        r = self.k.result(cl_T0 + 700)
        self.assertEqual((r["club"][eb]["pos"], r["club"][eb]["of"], r["club"][eb]["payout"]), (1, 2, 4000))
        self.assertEqual(self.pay(self.k.entries)[cl_C], 0)

    def test_each_level_is_its_own_pot(self):
        self.k.enter(cl_A, "club"), self.k.enter(cl_B, "club", now=cl_T0 + 1)
        ec_ = self.k.enter(cl_C, "pro", now=cl_T0 + 2)
        self.k.entries.append(cl_race(cl_at(600), [(cl_C, "finished"), (cl_B, "finished"), (cl_A, "finished")], opened=cl_at(60)))
        r = self.k.result(cl_T0 + 700)
        self.assertEqual(r["club"][ec_]["state"], "open")                             # alone at Pro: stays open
        self.assertEqual(self.pay(self.k.entries), {cl_A: -500, cl_B: 500, cl_C: 0, cl_D: 0, cl_E: 0})       # ... and runs out: fee back

    def test_nobody_entered_finished_gives_the_fees_back(self):
        ea, eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        self.k.entries.append(cl_race(cl_at(600), [(cl_C, "finished"), (cl_A, "dnf"), (cl_B, "dnf")], opened=cl_at(60)))
        r = self.k.result(cl_T0 + 700)
        self.assertEqual((r["club"][ea]["result"], r["club"][eb]["state"]), ("refunded", "done"))
        self.assertEqual(self.pay(self.k.entries), {cl_A: 0, cl_B: 0, cl_C: 0, cl_D: 0, cl_E: 0})

    def test_race_that_started_before_the_entry_never_decides(self):
        ea = self.k.enter(cl_A, now=cl_T0 + 100)
        self.k.enter(cl_B, now=cl_T0 + 110)
        self.k.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished")], opened=cl_at(100)))   # same second: no
        self.k.entries.append(cl_race(cl_at(700), [(cl_A, "finished"), (cl_B, "finished")], aid="9997", opened=cl_at(50)))
        self.assertEqual(self.k.result(cl_T0 + 800)["club"][ea]["state"], "open")
        self.k.entries.append(cl_race(cl_at(900), [(cl_B, "finished"), (cl_A, "finished")], aid="9996", opened=cl_at(60), start=cl_at(120)))
        self.assertEqual(self.k.result(cl_T0 + 1000)["club"][ea]["result"], "lost")      # lights out after both entries

    def test_late_race_leaves_the_refund(self):
        ea, eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        end = cl_T0 + 120 * 60
        self.k.now = end + 60
        self.assertEqual(self.k.entry(ea)["state"], "expired")
        self.k.act(cl_A, "buy_car", {"car": "ks_alpine_a290_b"})                         # spends the refund: 6,500 -> 1,500
        late = cl_race(ec.now_ts(end - 30), [(cl_B, "finished"), (cl_A, "finished")], opened=ec.now_ts(end - 600), seen=ec.now_ts(end + 120))
        self.k.entries.append(late)
        r = self.k.result(end + 300)
        self.assertEqual((r["club"][ea]["state"], r["club"][eb]["state"]), ("expired", "expired"))
        self.assertGreaterEqual(min(p["money"] for p in r["people"].values()), 0)

    def test_race_seen_in_time_decides(self):
        ea, eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        end = cl_T0 + 120 * 60
        self.k.entries.append(cl_race(ec.now_ts(end - 30), [(cl_B, "finished"), (cl_A, "finished")], opened=ec.now_ts(end - 600),
                                   seen=ec.now_ts(end - 10)))
        self.assertEqual(self.k.result(end + 300)["club"][eb]["result"], "won")

    def test_expiry_refund_and_next_clock(self):
        ea = self.k.enter(cl_A)
        self.assertEqual(self.k.result(cl_T0 + 7199)["next_clock"], int(cl_T0 + 7200) + 1)
        r = self.k.result(cl_T0 + 7201)
        self.assertEqual((r["club"][ea]["state"], r["club"][ea]["ended"], r["people"][cl_A]["money"]), ("expired", cl_at(7200), 6500))
        self.assertEqual(r["people"][cl_A]["history"][-1]["what"], "no Pro club race in time: entry fee back")
        self.assertIsNone(r["next_clock"])

    def test_rejoin_lists_a_driver_once(self):
        ea, eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        self.k.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished"), (cl_A, "dnf")], opened=cl_at(60)))
        r = self.k.result(cl_T0 + 700)
        self.assertEqual((r["club"][ea]["result"], r["club"][ea]["of"]), ("won", 2))

    def test_finish_bonus_needs_three_entered_finishers_and_is_capped(self):
        k = ClK(cl_wallets(), c=cl_cfg(levels=[{"id": "club", "name": "Club", "fee": 500}]))
        t = cl_T0
        for i in range(5):
            for s in (cl_A, cl_B, cl_C):
                k.enter(s, "club", now=t)
                t += 1
            k.entries.append(cl_race(ec.now_ts(t + 300), [(cl_A, "finished"), (cl_B, "finished"), (cl_C, "finished")], aid=f"8{i}", opened=ec.now_ts(t + 10)))
            t += 400
        r = k.result(t)
        bonus = [h for h in r["people"][cl_C]["history"] if h["what"].startswith("club race finish bonus")]
        self.assertEqual([(h["money"], h["xp"]) for h in bonus], [(250, 10)] * 3)
        k2 = ClK(cl_wallets())
        k2.enter(cl_A), k2.enter(cl_B, now=cl_T0 + 1)
        k2.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished")], opened=cl_at(60)))
        self.assertFalse([h for h in k2.result(cl_T0 + 700)["people"][cl_A]["history"] if "bonus" in h["what"]])

    def test_house_money_only_with_three_entered_finishers_and_capped(self):
        k = ClK(cl_wallets(), c=cl_cfg(house_pct=20, house_max=2000, finish_bonus={"money": 0, "xp": 0}))
        for i, s in enumerate((cl_A, cl_B, cl_C)):
            k.enter(s, "elite", now=cl_T0 + i)
        k.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished"), (cl_C, "finished")], opened=cl_at(60)))
        r = k.result(cl_T0 + 700)
        self.assertEqual(r["club_results"][-1]["house"], 2000)                       # 20% of 15,000 = 3,000 -> cap 2,000
        self.assertEqual(sum(q["money"] for q in r["club_results"][-1]["places"]), 17000)
        k = ClK(cl_wallets(), c=cl_cfg(house_pct=20))
        k.enter(cl_A), k.enter(cl_B, now=cl_T0 + 1), k.enter(cl_C, now=cl_T0 + 2)
        k.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished"), (cl_C, "dnf")], opened=cl_at(60)))
        self.assertEqual(k.result(cl_T0 + 700)["club_results"][-1]["house"], 0)

    def test_dated_split_change_keeps_past_races(self):
        k = ClK(cl_wallets(), c=cl_cfg(changes=[{"from": "2026-12-21", "split": {"2": [60, 40]}}]))
        ea, eb = k.enter(cl_A), k.enter(cl_B, now=cl_T0 + 1)
        k.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished")], opened=cl_at(60)))
        self.assertEqual(k.result(cl_T0 + 700)["club"][ea]["payout"], 4000)
        k.now = ec._epoch("2026-12-21 20:00:00")
        ea, eb = k.enter(cl_A), k.enter(cl_B, now=k.now + 1)
        k.entries.append(cl_race(ec.now_ts(k.now + 600), [(cl_A, "finished"), (cl_B, "finished")], aid="7", opened=ec.now_ts(k.now + 60)))
        r = k.result(k.now + 700)
        self.assertEqual((r["club"][ea]["payout"], r["club"][eb]["payout"]), (2400, 1600))

    def test_bet_and_club_race_settle_on_the_same_race(self):
        self.k.act(cl_A, "bet_offer", {"to": "Bob", "stake": 1000})
        bet = list(self.k.result()["bets"])[-1]
        self.k.act(cl_B, "bet_accept", {"bet": bet}, now=cl_T0 + 10)
        ea, eb = self.k.enter(cl_A, now=cl_T0 + 20), self.k.enter(cl_B, now=cl_T0 + 30)
        self.k.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished")], opened=cl_at(60)))
        r = self.k.result(cl_T0 + 700)
        self.assertEqual((r["bets"][bet]["winner"], r["club"][ea]["result"]), (cl_A, "won"))
        self.assertEqual(r["people"][cl_A]["money"] - r["people"][cl_B]["money"], 2000 + 4000 + 500)

    def test_switching_off_keeps_open_entries_settling(self):
        ea, eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        self.k.c = json.loads(json.dumps(ec.DEFAULTS))                                 # club off again
        with self.assertRaisesRegex(ValueError, "not open yet"):
            self.k.enter(cl_C, now=cl_T0 + 10)
        self.k.entries.append(cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished")], opened=cl_at(60)))
        self.assertEqual(self.k.result(cl_T0 + 700)["club"][ea]["result"], "won")

    def test_second_accounts_create_no_money(self):
        """Main + alt (2 accounts): with house_pct 0 and the finish bonus needing 3 entered finishers, the pot only
        moves the alt's own money to the main, like a lost bet does today."""
        for i in range(3):                                                           # Eve (the alt) can pay 3 Pro fees
            self.k.enter(cl_A, "pro", now=cl_T0 + 1000 * i)
            self.k.enter(cl_E, "pro", now=cl_T0 + 1000 * i + 1)
            self.k.entries.append(cl_race(cl_at(1000 * i + 600), [(cl_A, "finished"), (cl_E, "finished")], aid=f"6{i}", opened=cl_at(1000 * i + 60)))
        club_pay = self.pay(self.k.entries)
        self.assertEqual(sum(club_pay.values()), 0)
        self.assertEqual((club_pay[cl_A], club_pay[cl_E]), (3 * 2000, -3 * 2000))
        with self.assertRaisesRegex(ValueError, "not enough money"):
            self.k.enter(cl_E, "pro", now=cl_T0 + 5000)


class ClFuzzTest(unittest.TestCase):
    """Random enters, leaves and races through check_action: money is conserved (house 0, bonus 0), no wallet goes
    below 0, nobody ever has 2 open entries, every entry is in one known state."""

    def test_random_days(self):
        rnd = random.Random(16)
        c = cl_cfg(finish_bonus={"money": 0, "xp": 0})
        for trial in range(25):
            k = ClK(cl_wallets(n=rnd.choice((2, 5, 10))), c=c)
            t, ids = cl_T0, []
            for step in range(60):
                t += rnd.randrange(5, 900)
                sid = rnd.choice(list(cl_NAMES))
                try:
                    if rnd.random() < 0.45:
                        ids.append(k.enter(sid, rnd.choice(("club", "pro", "elite")), now=t))
                    elif rnd.random() < 0.3 and ids:
                        k.act(sid, "club_leave", {"entry": rnd.choice(ids)}, now=t)
                    else:
                        field = rnd.sample(list(cl_NAMES), rnd.randrange(2, 6))
                        rows = [(s, "finished" if rnd.random() < 0.75 else "dnf") for s in field]
                        rows.sort(key=lambda r: r[1] != "finished")
                        if not any(st == "finished" for _, st in rows):
                            continue
                        opened = t - rnd.randrange(0, 400)
                        k.entries.append(cl_race(ec.now_ts(t), rows, aid=f"{trial}-{step}", opened=ec.now_ts(opened),
                                              seen=ec.now_ts(t + rnd.choice((0, 30, 9000)))))
                except ValueError:
                    pass
            end = t + 10
            r1 = k.result(end)
            r0 = ec.compute([e for e in k.entries if not str(e.get("type", "")).startswith("club_")], c, now=end)
            held = sum(x["fee"] for x in r1["club"].values() if x["state"] == "open")
            self.assertEqual(sum(p["money"] for p in r1["people"].values()) + held, sum(p["money"] for p in r0["people"].values()))
            self.assertGreaterEqual(min(p["money"] for p in r1["people"].values()), 0)
            opened = [x["sid"] for x in r1["club"].values() if x["state"] == "open"]
            self.assertEqual(len(opened), len(set(opened)))
            self.assertTrue(all(x["state"] in ("open", "done", "left", "expired") for x in r1["club"].values()))
            for x in r1["club"].values():
                if x["state"] == "done" and x["result"] != "refunded":
                    self.assertEqual(x["pot"], sum(y["fee"] for y in r1["club"].values()
                                                   if y.get("ended") == x["ended"] and y["race"] == x["race"]
                                                   and y["level"] == x["level"] and y["state"] == "done"))


# ============================================================ D. exports
class ClExportTest(unittest.TestCase):
    def setUp(self):
        self.k = ClK(cl_wallets(n=20, who=(cl_A, cl_B, cl_C)))                                   # 13,000 each
        self.ea, self.eb = self.k.enter(cl_A), self.k.enter(cl_B, now=cl_T0 + 5)
        self.ec_ = self.k.enter(cl_C, "club", now=cl_T0 + 6)
        self.k.entries.append(cl_race(cl_at(600), [(cl_B, "finished"), (cl_A, "finished")], opened=cl_at(60)))
        self.k.enter(cl_A, "elite", now=cl_T0 + 700)
        self.r = self.k.result(cl_T0 + 800)

    def test_public_doc_names_only(self):
        doc = ec.export_doc(self.r, self.k.c)
        club = doc["club"]
        self.assertNotIn("7656", json.dumps(doc))
        self.assertEqual([(lv["id"], [x["driver"] for x in lv["entered"]]) for lv in club["levels"]],
                         [("club", ["Carl"]), ("pro", []), ("elite", ["Alice"])])
        self.assertEqual(club["levels"][2]["entered"][0], {"driver": "Alice", "at": cl_at(700), "until": cl_at(700 + 7200)})
        self.assertEqual(club["results"], [{"at": cl_at(600), "route": "Race #9999", "level": "pro", "name": "Pro", "fee": 2000,
                                            "pot": 4000, "house": 0,
                                            "places": [{"driver": "Bob", "pos": 1, "status": "finished", "money": 4000},
                                                       {"driver": "Alice", "pos": 2, "status": "finished", "money": 0}]}])
        self.assertEqual(club["split"][:3], [{"field": 2, "shares": [100]}, {"field": 3, "shares": [65, 35]},
                                             {"field": 4, "shares": [50, 30, 20]}])
        self.assertEqual((club["enabled"], club["window_minutes"], club["finish_bonus"]["min_finishers"]), (True, 120, 3))

    def test_private_doc(self):
        doc = ec.private_doc(self.r, self.k.c)
        self.assertNotIn("7656", json.dumps(doc))
        a = doc["players"][ec.private_key(cl_A)]["club"]
        self.assertEqual((a["open"]["level"], a["open"]["rivals"], a["open"]["can_leave"], a["open"]["expires"]),
                         ("elite", 0, True, cl_at(700 + 7200)))
        self.assertEqual([(x["level"], x["state"], x["result"]) for x in a["entries"]], [("elite", "open", ""), ("pro", "done", "lost")])
        self.assertEqual((a["today"], a["races"], a["wins"]), ({"entries": 2, "entries_max": 6, "bonus": 0, "bonus_max": 3}, 1, 0))
        b = doc["players"][ec.private_key(cl_B)]["club"]
        self.assertEqual((b["open"], b["entries"][0]["payout"], b["wins"]), (None, 4000, 1))
        self.assertEqual([x["fee"] for x in doc["shop"]["club"]["levels"]], [500, 2000, 5000])

    def test_off_and_unused_changes_nothing(self):
        """With club races off and no club entry the exports are the original engine's, key for key."""
        if not os.path.exists(PRE_ENGINE):
            self.skipTest("no pre-part-4 engine copy")
        orig = _load("evo_career_orig", PRE_ENGINE)
        ev = cl_wallets(n=3) + [cl_race(cl_at(600), [(cl_A, "finished"), (cl_B, "finished")], opened=cl_at(60))]
        c0 = json.loads(json.dumps(ec.DEFAULTS))
        c1 = json.loads(json.dumps(orig.DEFAULTS))
        new, old = ec.compute(ev, c0, now=cl_T0 + 700), orig.compute(ev, c1, now=cl_T0 + 700)
        strip = lambda d: {k: v for k, v in d.items() if k != "updated"}             # noqa: E731
        self.assertEqual(strip(ec.export_doc(new, c0)), strip(orig.export_doc(old, c1)))
        self.assertEqual(strip(ec.private_doc(new, c0)), strip(orig.private_doc(old, c1)))

    def test_stage_journal_wallets_unchanged_with_club_on(self):
        path = os.path.join(PINNED, "career_journal.jsonl")                                     # stage2's copy (read only)
        if not os.path.exists(path):
            self.skipTest("no stage journal copy")
        r = ec.compute(ec.read_jsonl(path), cl_cfg(), now=ec._epoch("2026-12-16 12:00:00"))
        self.assertEqual(sorted((d["driver"], d["money"], d["xp"]) for d in r["drivers"]),
                         [("Chilled DVS", 1950, 60), ("Test Driver 3", 650, 20)])


class ClApplyOnceTest(unittest.TestCase):
    """The relay / home website path: evo_actions.apply_once -> check_action -> ledger -> both exports (temp files)."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.old = ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK = (os.path.join(self.tmp, n) for n in ("j", "l", "e", "p", "c", "k"))
        ec._SEEN = None
        with open(ec.CONFIG, "w", encoding="utf-8") as f:
            json.dump({"club": {"enabled": True}}, f)                               # the go-live switch
        ec.append_jsonl(ec.JOURNAL, cl_wallets(n=10, who=(cl_A, cl_B)))
        self.ea = _load("evo_actions", os.path.join(HERE, "evo_actions.py"))

    def tearDown(self):
        ec.JOURNAL, ec.LEDGER, ec.EXPORT, ec.PRIVATE, ec.CONFIG, ec.LOCK, ec._SEEN = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_enter_race_and_exports(self):
        op, payload = _shape(self.ea, "club_enter", {"level": "pro"})
        msg = self.ea.apply_once(ec, cl_A, op, payload, ref="box|1|", now=cl_T0)
        self.assertEqual(msg, "entered the Pro club race for €2,000: races that start from now on count")
        self.assertEqual(self.ea.apply_once(ec, cl_A, op, payload, ref="box|1|", now=cl_T0 + 5), msg)    # a lost verdict: not twice
        self.ea.apply_once(ec, cl_B, *_shape(self.ea, "club_enter", {"level": "pro"}), ref="box|2|", now=cl_T0 + 10)
        self.assertEqual(sum(1 for e in ec.read_jsonl(ec.LEDGER) if e["type"] == "club_enter"), 2)
        # update() reads the real clock: pin it to just after the race, or the entries have run out by then
        with unittest.mock.patch.object(ec.time, "time", lambda: cl_T0 + 700):
            ec.update([cl_race(cl_at(600), [(cl_B, "finished"), (cl_A, "finished")], opened=cl_at(60))], log=lambda m: None)
        with open(ec.EXPORT, encoding="utf-8") as f:
            pub = json.load(f)
        with open(ec.PRIVATE, encoding="utf-8") as f:
            priv = json.load(f)
        self.assertNotIn("7656", json.dumps(pub) + json.dumps(priv))
        self.assertEqual(pub["club"]["results"][0]["places"][0], {"driver": "Bob", "pos": 1, "status": "finished", "money": 4000})
        self.assertEqual(priv["players"][ec.private_key(cl_A)]["club"]["entries"][0]["result"], "lost")
        self.assertEqual(priv["shop"]["club"]["levels"][1], {"id": "pro", "name": "Pro", "fee": 2000, "entered": []})
        self.assertEqual(priv["shop"]["club"]["results"], pub["club"]["results"])  # the own page gets the public block

    def test_open_entry_sets_next_clock_for_the_minute_update(self):
        self.ea.apply_once(ec, cl_A, "club_enter", {"level": "club"}, now=cl_T0)
        with open(ec.EXPORT, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["next_clock"], int(cl_T0 + 7200) + 1)
        self.assertTrue(ec.clock_due(now=cl_T0 + 7300))


# ====================================================================================================================
# PART 4 MERGE: the five features in one engine (label build-engine)
# ====================================================================================================================
P4A, P4B, P4C = ("7656119" + str(900 + i).zfill(10) for i in (1, 2, 3))
P4_NAMES = {P4A: "Alice", P4B: "Bob", P4C: "Carl"}
P4_T1, P4_T2, P4_T3 = "TIMEATTACK:1111", "TIMEATTACK:2222", "TIMEATTACK:3333"
P4_SET = {"1111": {"gold": "1:00", "silver": "1:05", "bronze": "1:15"}}          # 60 / 65 / 75 s
P4_SID_RE = re.compile(r"7656119\d{10}")
_P4N = [0]


def p4_run(sid, ms, ts, route):
    kind, aid = route.split(":")
    return {"sig": f"{ts}|{sid}|{ms}|{aid}", "type": "run", "ts": ts, "kind": kind, "aid": aid, "sid": sid,
            "driver": P4_NAMES[sid], "ms": ms}


def p4_race(ts, opened, rows, aid="9999"):
    """Like the Tracker: the sig begins with the lobby-open time, ts = the end; seen = when the career learned it."""
    return {"sig": f"{opened}.000|R|{aid}|37", "type": "race", "ts": ts, "kind": "RACE", "aid": aid, "seen": ts,
            "players": [{"sid": s, "driver": P4_NAMES[s], "pos": i + 1, "status": st} for i, (s, st) in enumerate(rows)]}


def p4_led(sid, ts, typ, **kw):
    _P4N[0] += 1
    return dict({"sig": f"web|{typ}|{sid}|{ts}|p4-{_P4N[0]}", "ts": ts, "seq": _P4N[0], "sid": sid, "type": typ}, **kw)


def p4_cfg(on=True, achievements=True):
    """Daily contracts on (start 2026-12-21), achievements as asked, and with on=True every part-4 switch on (the club
    voucher too), medal set times on route 1111 only and the weekly slots pinned so the week's two goals are known."""
    c = json.loads(json.dumps(ec.DEFAULTS))
    c["contracts"].update(enabled=True, start="2026-12-21")
    c["achievements"]["enabled"] = achievements
    if on:
        c["medals"].update(enabled=True, routes=P4_SET)
        c["chapters"].update(enabled=True, voucher=dict(c["chapters"]["voucher"], enabled=True))
        c["weekly"].update(enabled=True, start="2026-12-21", slots=[["routes_week"], ["medal_week"]],
                           types={"routes_week": {"count": 3}, "medal_week": {"count": 3, "weight": 2}})   # medal_week: weight 0 by default
        c["sponsors"].update(enabled=True, start="2026-12-21")
        c["club"]["enabled"] = True
    return c


def p4_act(entries, c, sid, action, params, ts):
    """A website action the way the relay applies it: check_action against the career at that moment, then the ledger."""
    t = ec._epoch(ts)
    entry, msg = ec.check_action(ec.compute(entries, c, now=t), c, sid, action, params, now=t)
    entries.append(entry)
    return entry, msg


def p4_scenario(c):
    """The days before week 2026-W52 and the week itself (Mon 21 to Sun 27 Dec). -> journal + ledger, oldest first."""
    e = [p4_run(P4A, 70000, "2026-12-19 10:00:00", P4_T1),       # A: bronze on 1111 (set times)
         p4_run(P4A, 95000, "2026-12-19 10:01:00", P4_T2),
         p4_run(P4B, 90000, "2026-12-19 10:03:00", P4_T2),       # B: record on 2222 (no medal times that day yet)
         p4_run(P4A, 100000, "2026-12-19 10:04:00", P4_T3),
         p4_run(P4B, 80000, "2026-12-19 10:05:00", P4_T1),       # B: slower than bronze
         p4_run(P4C, 120000, "2026-12-19 10:06:00", P4_T3)]
    p4_act(e, c, P4A, "starter_car", {"car": "ks_mazda_rx7_fd"}, "2026-12-20 09:00:00")       # A: story chapter 1
    p4_act(e, c, P4C, "sponsor_sign", {"sponsor": "kurvenkind"}, "2026-12-21 10:00:00")       # C: 3 routes a week
    e += [p4_run(P4A, 59000, "2026-12-22 10:00:00", P4_T1),      # A: PB, silver + gold on 1111 (2 new medals)
          p4_run(P4B, 100000, "2026-12-22 10:10:00", P4_T2),     # B: automatic 93 / 101 / 117 s -> silver + bronze
          p4_run(P4C, 74500, "2026-12-22 11:00:00", P4_T1),      # C: bronze on 1111, sponsor finish bonus
          p4_run(P4C, 118000, "2026-12-22 11:10:00", P4_T2),     # C: one second over bronze
          p4_run(P4A, 92000, "2026-12-23 10:00:00", P4_T2),      # A: PB, straight gold on 2222 -> chapter 2, medal week
          p4_run(P4C, 125000, "2026-12-23 11:00:00", P4_T3),     # C: bronze on 3333 (automatic 103 / 112 / 130 s), route 3
          p4_run(P4A, 99000, "2026-12-24 10:00:00", P4_T3)]      # A: PB, straight gold on 3333, route 3 of the week
    p4_act(e, c, P4A, "club_enter", {"level": "pro"}, "2026-12-24 19:00:00")
    p4_act(e, c, P4B, "club_enter", {"level": "pro"}, "2026-12-24 19:00:30")
    e.append(p4_race("2026-12-24 20:05:00", "2026-12-24 20:01:00", [(P4B, "finished"), (P4A, "finished"), (P4C, "finished")]))
    return e


def p4_no_updated(blob):
    return re.sub(rb'"updated": "[^"]*"', b'"updated": ""', blob)


def p4_strip(doc):
    return {k: v for k, v in doc.items() if k != "updated"}


class P4AllOnScenarioTest(unittest.TestCase):
    """Every switch on (contracts, achievements, medals, chapters + voucher, weekly, sponsors, club): a synthetic
    multi-day journal gives the expected medals, chapters, weekly challenges, sponsor pay and club pot."""
    NOW = "2026-12-28 12:00:00"                  # Monday of 2026-W53: W52 is settled by the clock alone

    @classmethod
    def setUpClass(cls):
        cls.c = p4_cfg()
        cls.e = p4_scenario(cls.c)
        saved = ec.KEEP_HISTORY
        ec.KEEP_HISTORY = 10 ** 6                # keep every pay row: the wallet check adds them all up
        try:
            cls.r = ec.compute(cls.e, cls.c, now=ec._epoch(cls.NOW))
            cls.sunday = ec.compute(cls.e, cls.c, now=ec._epoch("2026-12-27 22:00:00"))
        finally:
            ec.KEEP_HISTORY = saved
        cls.row = {d["driver"]: d for d in cls.r["drivers"]}

    def rows(self, sid, pattern, r=None):
        return [(h["at"], h["money"], h["xp"], h["what"]) for h in (r or self.r)["people"][sid]["history"]
                if re.search(pattern, h["what"])]

    def test_medals(self):
        M = r"^(bronze|silver|gold) medal"
        self.assertEqual(self.rows(P4A, M), [("2026-12-19 10:00:00", 250, 5, "bronze medal"),
                                             ("2026-12-22 10:00:00", 1500, 30, "gold medal (+ silver)"),
                                             ("2026-12-23 10:00:00", 1750, 35, "gold medal (+ silver + bronze)"),
                                             ("2026-12-24 10:00:00", 1750, 35, "gold medal (+ silver + bronze)")])
        self.assertEqual(self.rows(P4B, M), [("2026-12-22 10:10:00", 750, 15, "silver medal (+ bronze)")])
        self.assertEqual(self.rows(P4C, M), [("2026-12-22 11:00:00", 250, 5, "bronze medal"),
                                             ("2026-12-23 11:00:00", 250, 5, "bronze medal")])
        self.assertEqual([self.row[n]["medals"] for n in ("Alice", "Bob", "Carl")],
                         [{"bronze": 0, "silver": 0, "gold": 3}, {"bronze": 0, "silver": 1, "gold": 0},
                          {"bronze": 2, "silver": 0, "gold": 0}])
        self.assertEqual((self.r["medal_today"][P4_T2], self.r["medal_today"][P4_T3]),
                         ((93000, 101000, 117000), (102000, 111000, 129000)))       # records 90 s and 99 s
        pub = {x["route"]: x for x in ec.export_doc(self.r, self.c)["medals"]["routes"]}
        self.assertEqual([(n, pub[n]["src"], pub[n]["gold_ms"], pub[n]["counts"]) for n in sorted(pub)],
                         [("Time Attack #1111", "set", 60000, {"bronze": 1, "silver": 0, "gold": 1}),
                          ("Time Attack #2222", "auto", 93000, {"bronze": 0, "silver": 1, "gold": 1}),
                          ("Time Attack #3333", "auto", 102000, {"bronze": 1, "silver": 0, "gold": 1})])
        self.assertEqual(pub["Time Attack #1111"]["gold_by"], [{"driver": "Alice", "at": "2026-12-22 10:00:00"}])

    def test_chapters(self):
        self.assertEqual(self.r["people"][P4A]["chapters"], {"arrival": "2026-12-20 09:00:00", "roads": "2026-12-23 10:00:00"})
        self.assertEqual(self.rows(P4A, "^story chapter"),
                         [("2026-12-20 09:00:00", 1000, 15, "story chapter 1 done: Arrival"),
                          ("2026-12-23 10:00:00", 2000, 20, "story chapter 2 done: Reading the Roads")])
        self.assertEqual([(self.row[n]["chapter_n"], self.row[n]["chapters_total"], self.row[n]["chapter"]) for n in ("Alice", "Bob", "Carl")],
                         [(2, 5, "A Name in the Valley"), (0, 5, "Arrival"), (0, 5, "Arrival")])   # B and C have no car
        me = ec.private_doc(self.r, self.c)["players"][ec.private_key(P4A)]["chapters"]
        self.assertEqual([x["state"] for x in me["items"]], ["done", "done", "current", "locked", "locked"])
        valley = {g["metric"]: g for g in me["items"][2]["goals"]}
        self.assertEqual((valley["routes"]["progress"], valley["style"]["done"], valley["medals_silver"]["done"]), (3, False, True))
        self.assertEqual((me["voucher"]["state"], me["voucher"]["pct"]), ("", 20))                # voucher on, chapter 5 not reached

    def test_weekly_challenges(self):
        self.assertEqual(self.rows(P4A, "^weekly challenge"),
                         [("2026-12-23 10:00:00", 3000, 50, "weekly challenge: Earn 3 route medals this week"),
                          ("2026-12-24 10:00:00", 2500, 50, "weekly challenge: Finish 3 different routes this week")])
        self.assertEqual(self.rows(P4C, "^weekly challenge"),
                         [("2026-12-23 11:00:00", 2500, 50, "weekly challenge: Finish 3 different routes this week")])
        self.assertEqual(self.rows(P4B, "^weekly challenge"), [])     # 1 route, 2 medals
        w = ec.export_doc(self.sunday, self.c)["weekly"]
        self.assertEqual((w["label"], [(x["type"], x["count"], [d["driver"] for d in x["done"]]) for x in w["items"]]),
                         ("2026-W52", [("routes_week", 3, ["Carl", "Alice"]), ("medal_week", 3, ["Alice"])]))
        b = ec.weekly_private(self.sunday, P4B)
        self.assertEqual([x["progress"] for x in b["items"]], [1, 2])
        self.assertEqual((self.row["Alice"]["weekly"], self.row["Alice"]["weekly_now"]), (2, {"done": [], "progress": [0, 0]}))
        self.assertEqual(self.r["weekly"]["label"], "2026-W53")

    def test_sponsor_deal(self):
        self.assertEqual(self.rows(P4C, "Kurvenkind"),
                         [("2026-12-21 10:00:00", 0, 0, "signed a sponsor deal with Kurvenkind Coffee"),
                          ("2026-12-22 11:00:00", 700, 20, "finish + new route + Kurvenkind Coffee bonus"),
                          ("2026-12-22 11:10:00", 700, 20, "finish + new route + Kurvenkind Coffee bonus"),
                          ("2026-12-23 11:00:00", 450, 10, "finish + Kurvenkind Coffee bonus"),
                          ("2026-12-27 23:59:59", 1500, 20, "Kurvenkind Coffee weekly bonus")])
        p, d = self.r["people"][P4C], self.r["deals"][P4C]
        self.assertEqual((p["sponsor_money"], d["paid_weeks"], d["misses"], d["week"]), (1650, 1, 0, "2026-12-28"))
        self.assertEqual((self.row["Carl"]["sponsor"], self.row["Carl"]["sponsor_weeks"], self.row["Carl"]["sponsor_terms"]),
                         ("Kurvenkind Coffee", 1, [{"term": "routes", "have": 0, "need": 3, "ok": False}]))
        me = ec.private_doc(self.r, self.c)["players"][ec.private_key(P4C)]["sponsorship"]
        self.assertEqual((me["deal"]["next_bonus"], me["deal"]["loyalty_pct"], me["signs_left"]), (1650, 10, 2))

    def test_club_race(self):
        self.assertEqual(self.rows(P4B, "club race"), [("2026-12-24 19:00:30", -2000, 0, "entered the Pro club race"),
                                                       ("2026-12-24 20:05:00", 4000, 0, "won the Pro club race (€4,000 pot, 2 entered)")])
        self.assertEqual(self.rows(P4A, "club race"), [("2026-12-24 19:00:00", -2000, 0, "entered the Pro club race"),
                                                       ("2026-12-24 20:05:00", 0, 0, "P2 of 2 in the Pro club race: entry fee lost")])
        self.assertEqual(self.rows(P4C, "club race"), [])         # in the race without an entry: ignored
        res = ec.export_doc(self.r, self.c)["club"]["results"]
        self.assertEqual(res, [{"at": "2026-12-24 20:05:00", "route": "Race #9999", "level": "pro", "name": "Pro", "fee": 2000,
                                "pot": 4000, "house": 0,
                                "places": [{"driver": "Bob", "pos": 1, "status": "finished", "money": 4000},
                                           {"driver": "Alice", "pos": 2, "status": "finished", "money": 0}]}])
        self.assertEqual(self.rows(P4B, "^won a race"), [("2026-12-24 20:05:00", 700, 30, "won a race against 2 drivers")])

    def test_every_wallet_is_the_sum_of_its_pay_rows(self):
        for sid, p in self.r["people"].items():
            if p["name_ts"]:
                self.assertEqual((p["money"], p["xp"]), (sum(h["money"] for h in p["history"]), sum(h["xp"] for h in p["history"])))
                self.assertGreaterEqual(p["money"], 0)

    def test_part4_pays_exactly_the_expected_extra(self):
        """Achievements off (their rank badges would follow the extra XP), contracts on in both: switching part 4 on
        changes each wallet by exactly the medal + chapter + weekly + sponsor + club rows above."""
        new_types = ("sponsor_sign", "sponsor_quit", "club_enter", "club_leave")
        off = ec.compute([x for x in self.e if x["type"] not in new_types], p4_cfg(on=False, achievements=False), now=ec._epoch(self.NOW))
        on = ec.compute(self.e, p4_cfg(on=True, achievements=False), now=ec._epoch(self.NOW))
        diff = {d["driver"]: (d["money"] - o["money"], d["xp"] - o["xp"])
                for d in on["drivers"] for o in off["drivers"] if o["driver"] == d["driver"]}
        self.assertEqual(diff, {"Alice": (5250 + 3000 + 5500 - 2000, 105 + 35 + 100),     # medals, story, weekly, club fee
                                "Bob": (750 + 4000 - 2000, 15),                           # medal, club pot
                                "Carl": (500 + 2500 + 150 + 1500, 10 + 50 + 20)})         # medals, weekly, sponsor

    def test_order_free_and_pure(self):
        mixed = list(self.e)
        random.Random(52).shuffle(mixed)
        r = ec.compute(mixed + self.e[:4], self.c, now=ec._epoch(self.NOW))      # shuffled, some entries twice
        self.assertEqual(p4_strip(ec.export_doc(r, self.c)), p4_strip(ec.export_doc(self.r, self.c)))
        self.assertEqual(p4_strip(ec.private_doc(r, self.c)), p4_strip(ec.private_doc(self.r, self.c)))

    def test_exports_carry_every_new_key_and_no_steam_ids(self):
        pub, priv = ec.export_doc(self.r, self.c), ec.private_doc(self.r, self.c)
        self.assertTrue({"medals", "chapters", "weekly", "sponsors", "club"} <= set(pub))
        self.assertTrue({"medals", "chapter_n", "chapters_total", "chapter", "chapter_goals", "weekly", "weekly_now",
                         "sponsor", "sponsor_weeks", "sponsor_terms"} <= set(self.row["Carl"]))
        me = priv["players"][ec.private_key(P4A)]
        self.assertTrue({"medals", "chapters", "weekly", "sponsorship", "club"} <= set(me))
        self.assertTrue({"story_titles", "sponsors", "sponsor_rules", "club"} <= set(priv["shop"]))
        self.assertTrue(any(x["what"].startswith("Story chapters (5)") for x in pub["earn"]))
        text = json.dumps(pub, ensure_ascii=False) + json.dumps(priv, ensure_ascii=False)
        self.assertIsNone(P4_SID_RE.search(text))
        for leak in ('"sid"', "route_key", "name_since", "entered_t", "signed_week"):
            self.assertNotIn(leak, text)


class P4OffIdenticalTest(unittest.TestCase):
    """Every part-4 switch off = the engine before part 4, byte for byte (exports) and euro for euro (wallets)."""
    SERVER = "ChilledDvs - Nords Free Roam (Eifel)"

    def export(self, mod, cfg, now):
        """recompute() of `mod` on COPIES of stage2's journal + ledger in a temp dir -> (career_board.json,
        evo_private.json) bytes with the "updated" stamp blanked. Stage2's own files are only read."""
        tmp = tempfile.mkdtemp()
        names = ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "_SEEN")
        saved = {n: getattr(mod, n) for n in names}
        try:
            for n in ("career_journal.jsonl", "career_ledger.jsonl"):
                if os.path.exists(os.path.join(HERE, n)):
                    shutil.copyfile(os.path.join(HERE, n), os.path.join(tmp, n))
            mod.JOURNAL, mod.LEDGER, mod.CONFIG, mod.EXPORT, mod.PRIVATE, mod.LOCK = (os.path.join(tmp, n) for n in (
                "career_journal.jsonl", "career_ledger.jsonl", "career_config.json", "career_board.json",
                "evo_private.json", "career.lock"))
            mod._SEEN = None
            with open(mod.CONFIG, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            result, _ = mod.recompute(None, self.SERVER, ec._epoch(now))
            out = []
            for path in (mod.EXPORT, mod.PRIVATE):
                with open(path, "rb") as f:
                    out.append(p4_no_updated(f.read()))
            return out, sorted((d["driver"], d["money"], d["xp"]) for d in result["drivers"])
        finally:
            for n, v in saved.items():
                setattr(mod, n, v)
            shutil.rmtree(tmp, ignore_errors=True)

    @staticmethod
    def live_like(cfg):
        """The live config of 16/12 19:25 has part 3 on: contracts + achievements."""
        return dict(cfg, contracts=dict(cfg["contracts"], enabled=True, start="2026-12-16"),
                    achievements=dict(cfg["achievements"], enabled=True))

    @unittest.skipUnless(os.path.exists(PRE_ENGINE), "no pre-part-4 engine copy")
    def test_stage_files_byte_for_byte_with_every_part4_switch_off(self):
        pre = _load("evo_career_pre_part4", PRE_ENGINE)
        with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as f:
            new_cfg = json.load(f)
        old_cfg = new_cfg
        if os.path.exists(PRE_CONFIG):
            with open(PRE_CONFIG, encoding="utf-8") as f:
                old_cfg = json.load(f)
        for variant in ("stage", "live-like"):
            for now in ("2026-12-16 20:00:00", "2026-12-22 12:00:00", "2027-01-05 09:00:00"):
                a = self.export(pre, self.live_like(old_cfg) if variant == "live-like" else old_cfg, now)
                b = self.export(ec, self.live_like(new_cfg) if variant == "live-like" else new_cfg, now)
                self.assertEqual(a[0][0], b[0][0], ("career_board.json", variant, now))
                self.assertEqual(a[0][1], b[0][1], ("evo_private.json", variant, now))
                self.assertEqual(a[1], b[1], ("wallets", variant, now))
                self.assertIsNone(P4_SID_RE.search(b[0][0].decode("utf-8") + b[0][1].decode("utf-8")))

    @unittest.skipUnless(os.path.exists(PRE_ENGINE), "no pre-part-4 engine copy")
    def test_synthetic_journal_identical_with_every_part4_switch_off(self):
        """Runs, races, bets, drags, purchases, contracts and achievements, everything part 1-3 has: same docs."""
        pre = _load("evo_career_pre_part4_b", PRE_ENGINE)
        e = [x for x in p4_scenario(p4_cfg()) if x["type"] not in ("sponsor_sign", "club_enter")]
        e += [{"sig": "drag|1", "type": "drag", "ts": "2026-12-22 21:00:00", "sid": P4B, "driver": "Bob", "vs": ["Alice"]},
              p4_led(P4A, "2026-12-22 12:00:00", "buy_title", title="rookie", name="Ring Rookie", price=1000),
              p4_led(P4A, "2026-12-22 12:01:00", "plate", text="DVS 1", price=2000),
              p4_led(P4A, "2026-12-23 18:00:00", "bet_offer", bet="b000000001", to=P4B, stake=500, t=ec._epoch("2026-12-23 18:00:00")),
              p4_led(P4B, "2026-12-23 18:01:00", "bet_accept", bet="b000000001", t=ec._epoch("2026-12-23 18:01:00")),
              p4_race("2026-12-23 18:20:00", "2026-12-23 18:10:00", [(P4A, "finished"), (P4B, "dnf")], aid="7777")]
        for ach in (False, True):
            c = p4_cfg(on=False, achievements=ach)
            c0 = json.loads(json.dumps(c))
            for k in PART4_BLOCKS:
                c0.pop(k)                                    # the old engine never had these blocks
            for now in ("2026-12-22 12:30:00", "2026-12-24 23:00:00", "2026-12-28 12:00:00"):
                new, old = ec.compute(e, c, now=ec._epoch(now)), pre.compute(e, c0, now=ec._epoch(now))
                self.assertEqual(json.dumps(p4_strip(ec.export_doc(new, c)), ensure_ascii=False),
                                 json.dumps(p4_strip(pre.export_doc(old, c0)), ensure_ascii=False), (ach, now))
                self.assertEqual(json.dumps(p4_strip(ec.private_doc(new, c)), ensure_ascii=False),
                                 json.dumps(p4_strip(pre.private_doc(old, c0)), ensure_ascii=False), (ach, now))

    def test_stage_wallets_with_part4_off(self):
        entries = ec.read_jsonl(os.path.join(PINNED, "career_journal.jsonl")) + ec.read_jsonl(os.path.join(PINNED, "career_ledger.jsonl"))
        if not entries:
            self.skipTest("no stage journal")
        with open(os.path.join(PINNED, "career_config.json"), encoding="utf-8") as f:
            c = ec.merged_config(json.load(f))
        now = ec._epoch("2026-12-16 20:00:00")
        got = {d["driver"]: (d["money"], d["xp"]) for d in ec.compute(entries, c, now=now)["drivers"]}
        self.assertEqual(got, {"Chilled DVS": (950, 60), "Test Driver 3": (650, 20)})      # the part-3 numbers


class P4CheckConfigTest(unittest.TestCase):
    def stage(self):
        entries = ec.read_jsonl(os.path.join(PINNED, "career_journal.jsonl")) + ec.read_jsonl(os.path.join(PINNED, "career_ledger.jsonl"))
        with open(os.path.join(PINNED, "career_config.json"), encoding="utf-8") as f:
            user = json.load(f)
        cand = json.loads(json.dumps(user))
        cand["medals"]["enabled"] = cand["chapters"]["enabled"] = True
        return entries, user, cand

    def test_go_live_dry_run_on_the_stage_files(self):
        entries, user, cand = self.stage()
        if not entries:
            self.skipTest("no stage journal")
        lines = ec.config_diff(entries, ec.merged_config(user), ec.merged_config(cand), now=ec._epoch("2026-12-16 20:00:00"))
        self.assertIn("Chilled DVS: money +6,250  xp +120", lines)
        self.assertIn("Test Driver 3: money +250  xp +5", lines)
        self.assertFalse([x for x in lines if "LOST" in x or "GOES DOWN" in x])
        self.assertIsNone(P4_SID_RE.search("\n".join(lines)))

    def test_cli_prints_the_dry_run_and_writes_nothing(self):
        entries, user, cand = self.stage()
        if not entries:
            self.skipTest("no stage journal")
        tmp = tempfile.mkdtemp()
        names = ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "_SEEN")
        saved = {n: getattr(ec, n) for n in names}
        saved_fb, saved_out = sys.modules.get("freeroam_board"), sys.stdout
        try:
            for n in ("career_journal.jsonl", "career_ledger.jsonl", "career_config.json"):
                shutil.copyfile(os.path.join(PINNED, n), os.path.join(tmp, n))
            with open(os.path.join(tmp, "candidate.json"), "w", encoding="utf-8") as f:
                json.dump(cand, f)
            ec.JOURNAL, ec.LEDGER, ec.CONFIG, ec.EXPORT, ec.PRIVATE, ec.LOCK = (os.path.join(tmp, n) for n in (
                "career_journal.jsonl", "career_ledger.jsonl", "career_config.json", "career_board.json",
                "evo_private.json", "career.lock"))
            before = {n: os.path.getmtime(os.path.join(tmp, n)) for n in os.listdir(tmp)}
            fake = types.ModuleType("freeroam_board")
            fake.cfg = lambda: {"activity_names": {}, "server_label": "test"}       # the board config is home only
            sys.modules["freeroam_board"] = fake
            sys.stdout = out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            ec.main(["--check-config", os.path.join(tmp, "candidate.json")])
            out.flush()
            text = out.buffer.getvalue().decode("utf-8")
        finally:
            sys.stdout = saved_out
            if saved_fb is None:
                sys.modules.pop("freeroam_board", None)
            else:
                sys.modules["freeroam_board"] = saved_fb
            for n, v in saved.items():
                setattr(ec, n, v)
        try:
            self.assertIn("Chilled DVS: money +6,250  xp +120", text)
            self.assertEqual({n: os.path.getmtime(os.path.join(tmp, n)) for n in os.listdir(tmp)}, before)   # nothing written
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class P4HooksTest(unittest.TestCase):
    """Where the five designs meet: the weekly medal goal, the sponsor story condition, a week-end XP that finishes a
    chapter, a club race win as a story goal, and the new actions while their feature is off."""

    @staticmethod
    def base():
        return json.loads(json.dumps(ec.DEFAULTS))

    def test_medal_week_counts_every_new_medal_tier(self):
        c = self.base()
        c["medals"].update(enabled=True, routes=P4_SET)
        c["weekly"].update(enabled=True, start="2026-12-21", slots=[["medal_week"]], per_week=1,
                           types={"medal_week": {"weight": 2}})                       # weight 0 by default
        e = [p4_run(P4A, 74000, "2026-12-22 10:00:00", P4_T1)]                         # bronze: 1 medal
        k = ec.weekly_private(ec.compute(e, c, now=ec._epoch("2026-12-22 12:00:00")), P4A)["items"][0]
        self.assertEqual((k["type"], k["goal"], k["progress"], k["done"]), ("medal_week", 3, 1, False))
        e.append(p4_run(P4A, 59000, "2026-12-23 10:00:00", P4_T1))                     # silver + gold: 3 medals
        r = ec.compute(e, c, now=ec._epoch("2026-12-23 12:00:00"))
        k = ec.weekly_private(r, P4A)["items"][0]
        self.assertEqual((k["done"], k["at"]), (True, "2026-12-23 10:00:00"))
        self.assertEqual([(h["money"], h["xp"]) for h in r["people"][P4A]["history"] if h["what"].startswith("weekly")], [(3000, 50)])
        # review 2026-12-16: the medals switch / start never changes a week's picks (it used to drop medal_week and
        # with it the week's other picks and pay); medals not judged that week: the goal stays, nobody completes it
        for medals in ({"start": "2027-01-01"}, {"enabled": False}):
            c2 = json.loads(json.dumps(c))
            c2["medals"].update(medals)
            r2 = ec.compute(e, c2, now=ec._epoch("2026-12-23 12:00:00"))
            self.assertEqual([(x["id"], x["count"]) for x in r2["weekly"]["items"]], [(x["id"], x["count"]) for x in r["weekly"]["items"]])
            self.assertEqual(ec.weekly_private(r2, P4A)["items"][0]["progress"], 0)
            self.assertTrue(any("medal_week can come up" in x for x in ec.config_warnings(c2, ec._epoch("2026-12-23 12:00:00"))))
        self.assertEqual(ec.config_warnings(c, ec._epoch("2026-12-23 12:00:00")), [])

    def test_sponsor_story_condition_reads_the_chapters_fold(self):
        c = self.base()
        c["chapters"].update(enabled=True, list=[{"id": f"c{i}", "name": f"C{i}", "money": 0, "xp": 0,
                                                  "goals": [{"metric": "routes", "target": i}]} for i in (1, 2, 3)])
        c["sponsors"].update(enabled=True, start="2026-12-21",
                             deals={"schotterfrei": {"requires": {"chapter": 3}, "terms": {"routes": 5}}})   # no rank, no garage
        e = [p4_run(P4A, 60000, "2026-12-19 10:00:00", P4_T1), p4_run(P4A, 60000, "2026-12-19 10:01:00", P4_T2)]
        t = ec._epoch("2026-12-22 10:00:00")
        r = ec.compute(e, c, now=t)
        self.assertEqual(r["people"][P4A]["chapter_n"], 2)
        with self.assertRaisesRegex(ValueError, "signs drivers who finished story chapter 3"):
            ec.check_action(r, c, P4A, "sponsor_sign", {"sponsor": "schotterfrei"}, now=t)
        e.append(p4_run(P4A, 60000, "2026-12-21 10:00:00", P4_T3))
        r = ec.compute(e, c, now=t)
        entry, msg = ec.check_action(r, c, P4A, "sponsor_sign", {"sponsor": "schotterfrei"}, now=t)
        self.assertTrue(msg.startswith("you now drive for Schotterfrei Tyres"))
        c["chapters"]["enabled"] = False                                               # story off: no story condition
        ec.check_action(ec.compute(e[:-1], c, now=t), c, P4A, "sponsor_sign", {"sponsor": "schotterfrei"}, now=t)

    def test_sponsor_week_end_xp_can_finish_a_story_chapter(self):
        c = self.base()
        c["chapters"].update(enabled=True, list=[{"id": "regular", "name": "Regular", "money": 0, "xp": 0,
                                                  "goals": [{"metric": "rank", "target": "Weekend Driver"}]}])
        c["sponsors"].update(enabled=True, start="2026-12-21", deals={"kurvenkind": {"weekly": {"money": 0, "xp": 300}}})
        e = [p4_run(P4C, 60000, f"2026-12-19 10:0{i}:00", r) for i, r in enumerate((P4_T1, P4_T2, P4_T3))]   # 60 XP
        p4_act(e, c, P4C, "sponsor_sign", {"sponsor": "kurvenkind"}, "2026-12-21 10:00:00")
        e += [p4_run(P4C, 60000, f"2026-12-22 10:0{i}:00", r) for i, r in enumerate((P4_T1, P4_T2, P4_T3))]  # 90 XP
        self.assertEqual(ec.compute(e, c, now=ec._epoch("2026-12-27 12:00:00"))["people"][P4C]["chapters"], {})
        r = ec.compute(e, c, now=ec._epoch("2026-12-28 00:00:01"))                    # the clock settles the week
        self.assertEqual(r["people"][P4C]["chapters"], {"regular": "2026-12-27 23:59:59"})

    def test_a_club_race_win_counts_for_the_story(self):
        c = self.base()
        c["club"]["enabled"] = True
        c["chapters"].update(enabled=True, list=[{"id": "winner", "name": "Winner", "money": 100, "xp": 0,
                                                  "goals": [{"metric": "wins", "target": 1}]}])
        e = [p4_run(s, 60000, f"2026-12-19 1{i}:00:00", r) for s in (P4A, P4B) for i, r in enumerate((P4_T1, P4_T2, P4_T3, "TIMEATTACK:4444"))]
        p4_act(e, c, P4A, "club_enter", {"level": "club"}, "2026-12-20 19:00:00")
        p4_act(e, c, P4B, "club_enter", {"level": "club"}, "2026-12-20 19:00:10")
        e.append(p4_race("2026-12-20 19:10:00", "2026-12-20 19:05:00", [(P4B, "finished"), (P4A, "finished")]))
        r = ec.compute(e, c, now=ec._epoch("2026-12-20 20:00:00"))
        self.assertEqual(r["people"][P4B]["chapters"], {"winner": "2026-12-20 19:10:00"})
        self.assertEqual(r["club_results"][-1]["places"][0]["money"], 1000)

    def test_new_actions_while_their_feature_is_off_and_entry_shapes(self):
        c = self.base()
        r = ec.compute([p4_run(P4A, 60000, "2026-12-22 10:00:00", P4_T1)], c, now=ec._epoch("2026-12-22 11:00:00"))
        t = ec._epoch("2026-12-22 11:00:00")
        for action, params, msg in (("sponsor_sign", {"sponsor": "kurvenkind"}, "sponsor deals are not open yet"),
                                    ("sponsor_quit", {"sponsor": "kurvenkind"}, "you have no sponsor deal"),
                                    ("club_enter", {"level": "pro"}, "club races are not open yet"),
                                    ("club_leave", {"entry": "0123456789"}, "that entry is no longer open")):
            with self.assertRaisesRegex(ValueError, msg):
                ec.check_action(r, c, P4A, action, params, now=t)
        for a in ("sponsor_sign", "sponsor_quit", "club_enter", "club_leave"):
            self.assertIn(a, ec.LEDGER_ACTIONS)
        ok = {"sig": "x", "ts": "2026-12-22 10:00:00", "sid": P4A}
        self.assertTrue(ec._entry_ok(dict(ok, type="sponsor_sign", sponsor="kurvenkind")))
        self.assertTrue(ec._entry_ok(dict(ok, type="club_enter", entry="0123456789", level="pro", fee=2000)))
        for bad in (dict(ok, type="sponsor_sign", sponsor=["kurvenkind"]), dict(ok, type="sponsor_quit"),
                    dict(ok, type="club_enter", entry="0123456789", level="pro", fee="lots"), dict(ok, type="club_leave", entry=5)):
            self.assertFalse(ec._entry_ok(bad), bad)


class P4StageConfigTest(unittest.TestCase):
    CONFIG = os.path.join(PINNED, "career_config.json")

    @unittest.skipUnless(os.path.exists(CONFIG), "no career_config.json next to this file")
    def test_stage_config_has_every_part4_block_off_with_the_default_values(self):
        with open(self.CONFIG, encoding="utf-8") as f:
            user = json.load(f)
        for k in PART4_BLOCKS:
            self.assertEqual(user[k], ec.DEFAULTS[k], k)
            self.assertIs(user[k]["enabled"], False, k)
        self.assertIs(user["chapters"]["voucher"]["enabled"], False)
        c = ec.merged_config(user)
        self.assertFalse(ec.medal_rules(c)["enabled"])
        self.assertEqual(ec.chapter_defs(c, {"medals": True, "contracts": True}), [])
        self.assertFalse(ec.weekly_on(c, "2026-12-28") or ec.sponsor_book(c, "2026-12-28")["on"])
        self.assertFalse(ec.club_rules(c, "2026-12-28")["enabled"])
        on = dict(c, chapters=dict(c["chapters"], enabled=True))
        self.assertIsNone(ec.voucher_rules(on, ec.chapter_defs(on)))                  # the voucher has its own switch

    @unittest.skipUnless(os.path.exists(CONFIG) and os.path.exists(PRE_CONFIG) and os.path.exists(PRE_ENGINE),
                         "no pre-part-4 copies")
    def test_no_part1_to_3_number_changed(self):
        with open(self.CONFIG, encoding="utf-8") as f:
            new = json.load(f)
        with open(PRE_CONFIG, encoding="utf-8") as f:
            old = json.load(f)
        self.assertEqual({k: v for k, v in new.items() if k not in PART4_BLOCKS + ("_note",)},
                         {k: v for k, v in old.items() if k != "_note"})
        pre = _load("evo_career_pre_part4_c", PRE_ENGINE)
        self.assertEqual({k: v for k, v in ec.DEFAULTS.items() if k not in PART4_BLOCKS + ("_note",)},
                         {k: v for k, v in pre.DEFAULTS.items() if k != "_note"})
        self.assertTrue(new["_note"].startswith(old["_note"]))


class P4ReviewFixTest(unittest.TestCase):
    """Review 2026-12-16 (label fix-engine): switching medals on AFTER weekly challenges or story chapters are live must
    not change a week's picks, take back a weekly row, reopen a chapter or take a title; --check-config lists every
    payout that would disappear even when the wallet still goes up."""
    NOW = "2027-02-12 12:00:00"
    BAD = ("LOST", "LESS", "TAKEN BACK", "GOES DOWN", "CHANGES")

    @staticmethod
    def live_cfg():
        """Contracts and weekly challenges live from 2026-12-21, every other part-4 block as in DEFAULTS (medals off)."""
        c = json.loads(json.dumps(ec.DEFAULTS))
        c["contracts"].update(enabled=True, start="2026-12-21")
        c["weekly"].update(enabled=True, start="2026-12-21")
        return c

    @staticmethod
    def with_medals(c, **kw):
        on = json.loads(json.dumps(c))
        on["medals"].update(enabled=True, **kw)
        return on

    def bad_lines(self, lines):
        return [x for x in lines if any(w in x for w in self.BAD)]

    def test_medals_switch_never_changes_the_weekly_picks(self):
        c = self.live_cfg()
        variants = [self.with_medals(c), self.with_medals(c, start="2027-01-20"), self.with_medals(c, start="2026-12-23")]
        best, last = {P4_T1: {P4A: 80000}, P4_T2: {P4A: 90000, P4B: 95000}}, {P4_T1: "2026-12-20", P4_T2: "2026-12-20"}
        w, seen = "2026-12-21", set()
        for _ in range(40):
            for b, l in (({}, {}), (best, last)):
                base = [(k["id"], k["title"], k["money"]) for k in ec.week_challenges(w, b, l, {}, c)]
                seen |= {x[0].split("|")[2] for x in base}
                for on in variants:
                    self.assertEqual([(k["id"], k["title"], k["money"]) for k in ec.week_challenges(w, b, l, {}, on)], base, w)
            w = ec.week_add(w)
        self.assertNotIn("medal_week", seen)                           # weight 0 by default
        for w in ("2027-01-18", "2027-01-25", "2027-02-01", "2027-02-08"):      # the weeks the review saw flip
            self.assertEqual(ec.week_challenges(w, {}, {}, {}, variants[0])[1]["type"], "contracts_week", w)

    def test_medals_on_mid_week_keeps_every_weekly_row(self):
        c = self.live_cfg()
        c["weekly"]["types"] = {"contracts_week": {"count": 2}}       # 2 contracts a week: reachable in one evening
        e = [p4_run(P4A, 80000, "2026-12-20 10:00:00", P4_T1)]         # a route known before the first week
        day = "2026-12-23"
        while day <= "2027-02-10":                                     # every Wednesday: finish + beat-time contract
            e += [p4_run(P4A, 80000, f"{day} 10:00:00", P4_T1), p4_run(P4A, 80000, f"{day} 10:05:00", P4_T1)]
            day = ec.week_add(day)
        now = ec._epoch(self.NOW)
        old_t = []
        old = ec.compute(e, c, now=now, trace=old_t)
        old_rows = {(x["key"], x["money"], x["xp"]) for x in old_t if x["kind"] == "weekly"}
        self.assertIn(("2027-01-18|2|contracts_week", 3000, 50), old_rows)    # the row the review saw disappear
        self.assertGreaterEqual(len([k for k, _, _ in old_rows if "contracts_week" in k]), 8)
        medal_set = {"1111": {"gold": "1:10", "silver": "1:15", "bronze": "1:25"}}      # 80 s = bronze
        for on in (self.with_medals(c, routes=medal_set), self.with_medals(c, routes=medal_set, start="2027-01-20")):
            new_t = []
            new = ec.compute(e, on, now=now, trace=new_t)
            self.assertEqual({(x["key"], x["money"], x["xp"]) for x in new_t if x["kind"] == "weekly"}, old_rows)
            self.assertEqual(new["people"][P4A]["weekly"], old["people"][P4A]["weekly"])
            self.assertEqual(new["people"][P4A]["money"] - old["people"][P4A]["money"], 250)      # the bronze, nothing else
            lines = ec.config_diff(e, c, on, now=now)
            self.assertEqual(lines, ["Alice: money +250  xp +5", "  medal Time Attack #1111: none -> bronze"])
            self.assertEqual(self.bad_lines(lines), [])

    def test_check_config_flags_a_row_dated_into_the_current_week(self):
        """The review's case, now caused only by a badly dated row: medal_week offered from the Monday of the running
        week flips its slot 2 and takes back the contracts row done on Wednesday. --check-config shows both."""
        c = self.with_medals(self.live_cfg(), routes={"1111": {"gold": "1:10", "silver": "1:15", "bronze": "1:25"}})
        c["weekly"]["types"] = {"contracts_week": {"count": 2}}
        e = [p4_run(P4A, 80000, "2026-12-20 10:00:00", P4_T1)]
        day = "2026-12-23"
        while day <= "2027-01-20":
            e += [p4_run(P4A, 80000, f"{day} 10:00:00", P4_T1), p4_run(P4A, 80000, f"{day} 10:05:00", P4_T1)]
            day = ec.week_add(day)
        now = ec._epoch("2027-01-20 12:00:00")
        late = json.loads(json.dumps(c))
        late["weekly"]["changes"] = [{"from": "2027-01-18", "types": {"medal_week": {"weight": 2}}}]
        lines = ec.config_diff(e, c, late, now=now)
        self.assertEqual(lines[:2], ["Alice: money -3,000  xp -50   <- WALLET GOES DOWN",
                                     "  weekly 2027-01-20 10:00:00: 2027-W03 Complete 2 daily contracts this week (€3,000, 50 XP)   <- LOST"])
        self.assertTrue(lines[2].startswith("weekly challenges of 2027-W03 change: ") and lines[2].endswith(
            " / Earn 3 route medals this week (€3,000)   <- CHANGES MID-WEEK"), lines[2])
        self.assertTrue(lines[3].startswith("TAKEN BACK: 1 item"))
        right = json.loads(json.dumps(c))
        right["weekly"]["changes"] = [{"from": "2027-01-25", "types": {"medal_week": {"weight": 2}}}]   # the next Monday
        self.assertEqual(ec.config_diff(e, c, right, now=now), ["no career changes"])
        money = json.loads(json.dumps(c))                                      # nobody paid this week yet: no pay
        money["weekly"]["changes"] = [{"from": "2027-01-18", "types": {"contracts_week": {"money": 2500}}}]   # row changes
        lines = ec.config_diff(e[:-2], c, money, now=now)                      # ... but the week players already see
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("weekly challenges of 2027-W03 change: ") and lines[0].endswith(
            " / Complete 2 daily contracts this week (€2,500)   <- CHANGES MID-WEEK"), lines[0])

    def test_medal_week_comes_with_a_dated_row_from_a_later_monday(self):
        c = self.with_medals(self.live_cfg())
        row = {"from": "2027-02-15", "types": {"medal_week": {"weight": 2}}}
        on = json.loads(json.dumps(c))
        on["weekly"]["changes"] = [row]
        e = [p4_run(P4A, 80000, "2026-12-20 10:00:00", P4_T1), p4_run(P4A, 79000, "2027-01-20 10:00:00", P4_T1)]
        self.assertEqual(ec.config_diff(e, c, on, now=ec._epoch(self.NOW)), ["no career changes"])   # weeks so far unchanged
        before, after, w = set(), set(), "2026-12-21"
        for _ in range(60):
            types = {k["type"] for k in ec.week_challenges(w, {}, {}, {}, on)}
            (after if w >= "2027-02-15" else before).update(types)
            w = ec.week_add(w)
        self.assertNotIn("medal_week", before)
        self.assertIn("medal_week", after)
        self.assertEqual(ec.config_warnings(on, ec._epoch(self.NOW)), [])
        off = json.loads(json.dumps(on))
        off["medals"]["enabled"] = False                             # the row without medals: --check-config says so
        self.assertEqual([x[:50] for x in ec.config_warnings(off, ec._epoch(self.NOW))],
                         ["check: weekly challenge medal_week can come up fro"])

    def test_chapters_first_medals_later_loses_no_chapter_or_title(self):
        c = json.loads(json.dumps(ec.DEFAULTS))
        c["chapters"].update(enabled=True, voucher=dict(c["chapters"]["voucher"], enabled=True))
        c["contracts"].update(enabled=True, start="2026-12-21")         # live since part 3
        e = [p4_run(P4A, 200000, "2026-12-19 10:00:00", P4_T1), p4_run(P4A, 200000, "2026-12-19 10:01:00", P4_T2),
             p4_run(P4A, 200000, "2026-12-19 10:02:00", P4_T3), p4_run(P4B, 100000, "2026-12-19 11:00:00", P4_T1),
             p4_run(P4B, 100000, "2026-12-19 11:01:00", P4_T2), p4_run(P4B, 100000, "2026-12-19 11:02:00", P4_T3),
             p4_led(P4A, "2026-12-19 12:00:00", "starter_car", car="ks_mazda_rx7_fd", name="Mazda RX-7 (FD)"),
             p4_run(P4A, 199000, "2026-12-20 10:00:00", P4_T1), p4_run(P4A, 198000, "2026-12-20 10:01:00", P4_T2),
             p4_run(P4B, 101000, "2026-12-21 10:00:00", P4_T1)]       # Bob: gold on the automatic times (103 s)
        now = ec._epoch("2026-12-22 12:00:00")
        old = ec.compute(e, c, now=now)
        a = old["people"][P4A]
        self.assertEqual(a["chapters"], {"arrival": "2026-12-19 12:00:00"})        # "Reading the Roads" waits for medals
        roads = {g["metric"]: g for g in old["ch_defs"][1]["goals"]}
        self.assertEqual((roads["medals_bronze"]["waits"], roads["medals_bronze"]["text"][-25:]), ("medals", " (comes with medal times)"))
        self.assertEqual(old["drivers"][0]["chapter_goals"] if old["drivers"][0]["driver"] == "Alice" else
                         old["drivers"][1]["chapter_goals"], {"done": 3, "of": 4})
        self.assertEqual([x.startswith("check: story chapter 2 (Reading the Roads) waits for medals") for x in ec.config_warnings(c, now)], [True])
        on = self.with_medals(c)
        new = ec.compute(e, on, now=now)
        self.assertEqual(new["people"][P4A]["chapters"], a["chapters"])
        self.assertEqual(new["people"][P4B]["medals"][P4_T1]["tier"], 3)
        lines = ec.config_diff(e, c, on, now=now)
        self.assertEqual(self.bad_lines(lines), [])
        self.assertIn("  medal Time Attack #1111: none -> gold", lines)
        self.assertNotIn("waits", json.dumps(ec.chapter_defs(on, {"medals": True, "contracts": True})))
        self.assertEqual(ec.config_warnings(on, now), [])

    def test_a_story_title_earned_before_medals_stays(self):
        lst = [cm_chap(("routes", 1), cid="one", title={"id": "story_a", "name": "Story A"}),
               cm_chap(("medals_bronze", 1), cid="two", title={"id": "story_b", "name": "Story B"}),
               cm_chap(("contracts", 1), cid="three", money=500, title={"id": "story_c", "name": "Story C"})]
        c = json.loads(json.dumps(ec.DEFAULTS))
        c["chapters"].update(enabled=True, list=lst)
        e = [p4_run(P4A, 70000, "2026-12-19 10:00:00", P4_T1), p4_led(P4A, "2026-12-19 11:00:00", "set_title", title="story_a"),
             p4_run(P4A, 70000, "2026-12-22 10:00:00", P4_T1), p4_run(P4A, 70000, "2026-12-22 10:05:00", P4_T1)]
        now = ec._epoch("2026-12-23 12:00:00")
        steps = [c, self.with_medals(c, routes=P4_SET)]                # medals later (bronze at 70 s) ...
        steps.append(json.loads(json.dumps(steps[1])))
        steps[2]["contracts"].update(enabled=True, start="2026-12-21")  # ... and contracts after that
        got = [ec.compute(e, s, now=now) for s in steps]
        self.assertEqual([sorted(r["people"][P4A]["chapters"]) for r in got], [["one"], ["one", "two"], ["one", "three", "two"]])
        self.assertEqual([r["people"][P4A]["titles"] for r in got], [["story_a"], ["story_a", "story_b"], ["story_a", "story_b", "story_c"]])
        self.assertEqual({r["drivers"][0]["title"] for r in got}, {"Story A"})
        for x, y in ((steps[0], steps[1]), (steps[1], steps[2]), (steps[0], steps[2])):
            self.assertEqual(self.bad_lines(ec.config_diff(e, x, y, now=now)), [])
        self.assertIn("  new payouts: 1 story", ec.config_diff(e, steps[0], steps[1], now=now))

    def test_check_config_lists_a_lost_weekly_row_when_the_wallet_goes_up(self):
        c = json.loads(json.dumps(ec.DEFAULTS))
        c["weekly"].update(enabled=True, start="2026-12-21", slots=[["routes_week"]], per_week=1,
                           types={"routes_week": {"count": 1, "min_routes": 3}})
        e = [p4_run(P4A, 90000, "2026-12-19 10:00:00", P4_T1), p4_run(P4A, 90000, "2026-12-19 10:01:00", P4_T2),
             p4_run(P4A, 90000, "2026-12-19 10:02:00", P4_T3), p4_run(P4A, 59000, "2026-12-22 10:00:00", P4_T1)]
        new = self.with_medals(c, routes=P4_SET, pay={"gold": {"money": 5000, "xp": 100}})
        new["weekly"]["types"]["routes_week"]["count"] = 2            # an in-place edit: the week is redone
        lines = ec.config_diff(e, c, new, now=ec._epoch("2026-12-28 12:00:00"))
        self.assertEqual(lines, ["Alice: money +3,250  xp +65   <- PAY TAKEN BACK",
                                 "  medal Time Attack #1111: none -> gold",
                                 "  weekly 2026-12-22 10:00:00: 2026-W52 Finish 1 different routes this week (€2,500, 50 XP)   <- LOST",
                                 "weekly challenges of 2026-W53 change: Finish 1 different routes this week (€2,500) -> "
                                 "Finish 2 different routes this week (€2,500)   <- CHANGES MID-WEEK",
                                 "TAKEN BACK: 1 item marked LOST / LESS above (to change something from a date on, add a dated "
                                 "row instead of editing in place)"])

    def test_check_config_lists_a_reopened_chapter_title_voucher_and_less_pay(self):
        lst = [cm_chap(("medals_bronze", 1), cid="club_night", money=1000, xp=10, title={"id": "story_x", "name": "Story X"})]
        old = cm_cfg(medals={"routes": cm_SET}, chapters={"list": lst, "voucher": dict(ec.DEFAULTS["chapters"]["voucher"], enabled=True)})
        e = [cm_run(cm_A, "Alice", 70000, "2026-12-20 10:00:00"), cm_led(cm_A, "2026-12-20 11:00:00", "set_title", title="story_x")]
        off = json.loads(json.dumps(old))
        off["medals"]["enabled"] = False                             # medals switched off again: everything it gave goes
        lines = ec.config_diff(e, old, off, now=ec._epoch("2026-12-28 12:00:00"))
        self.assertEqual(lines, ["Alice: money -1,250  xp -15   <- WALLET GOES DOWN",
                                 "  medal Time Attack #1111: bronze -> none   <- LOST",
                                 "  chapter club_night: 2026-12-20 10:00:00 -> open (chapter pay €1,000, 10 XP)   <- LOST",
                                 "  title Story X (the one shown on the board)   <- LOST",
                                 "  club voucher   <- LOST",
                                 "TAKEN BACK: 4 items marked LOST / LESS above (to change something from a date on, add a dated "
                                 "row instead of editing in place)"])
        less = json.loads(json.dumps(old))
        less["chapters"]["list"][0]["money"] = 600
        self.assertEqual(ec.config_diff(e, old, less, now=ec._epoch("2026-12-28 12:00:00"))[:2],
                         ["Alice: money -400  xp +0   <- WALLET GOES DOWN",
                          "  story 2026-12-20 10:00:00: chapter 1 CLUB_NIGHT €1,000, 10 XP -> €600, 10 XP   <- LESS"])

    def test_check_config_lists_a_lost_sponsor_bonus(self):
        c = json.loads(json.dumps(ec.DEFAULTS))
        c["sponsors"].update(enabled=True, start="2026-12-21")
        e = [p4_run(P4C, 90000, f"2026-12-19 10:0{i}:00", r) for i, r in enumerate((P4_T1, P4_T2, P4_T3))]
        p4_act(e, c, P4C, "sponsor_sign", {"sponsor": "kurvenkind"}, "2026-12-21 10:00:00")
        e += [p4_run(P4C, 90000, f"2026-12-22 10:0{i}:00", r) for i, r in enumerate((P4_T1, P4_T2, P4_T3))]
        new = json.loads(json.dumps(c))
        new["sponsors"]["deals"] = {"kurvenkind": {"terms": {"routes": 4}}}      # terms edited in place
        lines = ec.config_diff(e, c, new, now=ec._epoch("2026-12-28 12:00:00"))
        self.assertIn("  sponsor 2026-12-27 23:59:59: Kurvenkind Coffee weekly bonus 2026-W52 (€1,500, 20 XP)   <- LOST", lines)
        self.assertTrue(lines[0].startswith("Carl: money -1,500  xp -20"), lines[0])
        self.assertIsNone(P4_SID_RE.search("\n".join(lines)))


if __name__ == "__main__":
    unittest.main()
