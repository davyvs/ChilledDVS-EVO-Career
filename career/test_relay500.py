"""21/12 (500 drivers): evo_bulk.py. The queue in memory (same file, merged hand-over, nothing waiting is lost, handed out
again when an answer got lost), waves on the real engine giving the same answers and wallets as one item at a time, and the
relay's round (killed, paused, busy, offline). Made-up drivers, temp files, no network."""
import contextlib
import importlib.util
import json
import os
import random
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_actions as E  # noqa: E402
import evo_bulk as B  # noqa: E402
import sdc_actions as S  # noqa: E402
import test_relay62 as T62  # noqa: E402  (its fake engine and relay loader)

SIDS = ["7656119" + str(8300000001 + i) for i in range(12)]
PK = [E.private_key(s) for s in SIDS]
WHO = [E.app_ref(k) for k in PK]
NOW = time.time()


def piece(k, car="Toyota Supra MKIV"):
    t = int(NOW) - 5000 + k * 100
    return {"car": car, "from": t, "to": t + 60, "mv": 50, "id": ""}


class Queue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "q.json")
        self.q = E.queue(self.path)

    def file(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def test_the_file_is_what_the_memory_holds_and_the_old_queue_reads_it(self):
        self.q.submit(SIDS[0], "plate", {"text": "E 1"}, now=NOW)
        self.q.submit(WHO[1], "rp_fuel", {"litres": 5}, now=NOW, cid="0123456789abcdef")
        self.q.submit_system(WHO[1], "rp_cars", {"cars": ["Citroën"]}, now=NOW)
        self.q.pull(now=NOW + 1)
        self.q.result(2, "done", "ok", now=NOW + 2)
        self.assertEqual(self.file(), json.loads(json.dumps(self.q._load())))
        old = E._queue_class()(self.path, validate_fn=E.validate_user, describe_fn=E.describe)
        self.assertEqual(old.mine_owner(PK[1]), self.q.mine_owner(PK[1]))
        self.assertEqual(old.submit(SIDS[2], "plate", {"text": "B"}, now=NOW + 3)["id"], 4)       # and may write it
        self.assertEqual(len(self.q.mine_owner(PK[2])), 1)                       # changed by another: read again
        self.assertEqual(self.q.submit(SIDS[3], "plate", {"text": "C"}, now=NOW + 3)["id"], 5)

    def test_bulk_is_one_write_and_merges_only_what_still_waits(self):
        saves, real = [], type(self.q)._save
        with patch.object(type(self.q), "_save", lambda s, d: (saves.append(1), real(s, d))[1]):
            with self.q.bulk():
                a = self.q.submit_system(WHO[0], "rp_cells", {"cells": ["1:1", "1:2"]}, now=NOW)
                self.q.submit_system(WHO[0], "rp_car_use", {"pieces": [piece(1)]}, now=NOW)
                b = self.q.submit_system(WHO[0], "rp_cells", {"cells": ["1:2", "1:3"]}, now=NOW + 60)
                c = self.q.submit_system(WHO[0], "rp_car_use", {"pieces": [piece(2)]}, now=NOW + 60)
                self.q.submit_system(WHO[1], "rp_cells", {"cells": ["9:9"]}, now=NOW)
        self.assertEqual(len(saves), 1)
        self.assertEqual((a["id"], a["at"]), (b["id"], b["at"]))                  # the ledger's ref stays the item's
        got = {i["id"]: i for i in self.q.pull(now=NOW + 61)}
        self.assertEqual(got[a["id"]]["payload"], {"cells": ["1:1", "1:2", "1:3"]})
        self.assertEqual(got[c["id"]]["payload"], {"pieces": [piece(1), piece(2)]})
        self.assertEqual(len(got), 3)
        with self.q.bulk():                                                      # the relay has seen it: a new item
            d = self.q.submit_system(WHO[0], "rp_cells", {"cells": ["2:2"]}, now=NOW + 120)
        self.assertNotEqual(d["id"], a["id"])
        self.q.submit(WHO[0], "rp_fuel", {"litres": 9}, now=NOW + 121)             # his own action after it: order stays
        with self.q.bulk():
            e = self.q.submit_system(WHO[0], "rp_cells", {"cells": ["2:3"]}, now=NOW + 180)
        self.assertNotEqual(e["id"], d["id"])
        self.assertEqual(self.file(), json.loads(json.dumps(self.q._load())))

    def test_a_merge_never_goes_over_the_items_size(self):
        with self.q.bulk():
            ids = [self.q.submit_system(WHO[0], "rp_car_use", {"pieces": [piece(k)]}, now=NOW)["id"] for k in range(8)]
        self.assertEqual(ids, [1] * E.CAR_PIECES_MAX + [2] * 2)
        with self.q.bulk():
            for n in range(3):
                self.q.submit_system(WHO[1], "rp_cells", {"cells": ["%d:%d" % (n, k) for k in range(900)]}, now=NOW)
        cells = [i["payload"]["cells"] for i in self.q.pull(now=NOW) if i["action"] == "rp_cells"]
        self.assertEqual([len(c) for c in cells], [1800, 900])

    def test_an_hour_without_the_relay_stays_small_and_loses_nothing(self):
        want = set()
        for m in range(60):
            with self.q.bulk():
                for k, w in enumerate(WHO):
                    cells = ["%d:%d" % (m, k * 10 + n) for n in range(5)]
                    want |= {(w, c) for c in cells}
                    self.q.submit_system(w, "rp_cells", {"cells": cells}, now=NOW + m * 60)
        items = self.q.pull(now=NOW + 3600)
        self.assertEqual(len(items), len(WHO))
        self.assertEqual({(i["steam"], c) for i in items for c in i["payload"]["cells"]}, want)

    def test_a_failed_write_loses_nothing_and_takes_nothing_back(self):
        self.q.submit(SIDS[0], "plate", {"text": "A"}, now=NOW)
        with patch("os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.q.submit(SIDS[1], "plate", {"text": "B"}, now=NOW)            # the driver hears "unavailable" ...
            with self.assertRaises(OSError):
                with self.q.bulk():
                    self.q.submit_system(WHO[2], "rp_cells", {"cells": ["1:1"]}, now=NOW)
        self.assertEqual(self.q.mine_owner(PK[1]), [])                            # ... and it is not queued
        self.assertEqual([i["action"] for i in self.q.pull(now=NOW)], ["plate", "rp_cells"])   # the site's own waits on
        self.assertEqual(len(self.file()["items"]), 2)

    def test_handed_out_again_only_what_the_relay_does_not_hold(self):
        a = self.q.submit(SIDS[0], "plate", {"text": "A"}, now=NOW)
        b = self.q.submit_system(WHO[1], "rp_cells", {"cells": ["1:1"]}, now=NOW)
        self.assertEqual(len(self.q.pull(now=NOW, holding=[])), 2)                # this answer gets lost
        self.assertEqual([i["id"] for i in self.q.pull(now=NOW + 4, holding=[[a["id"], a["at"]]])], [b["id"]])
        self.assertEqual(self.q.pull(now=NOW + 8), [])                            # an older relay: never again
        self.assertEqual(self.q.pull(now=NOW + 8, holding=[[a["id"], a["at"]], [b["id"], b["at"]]]), [])
        self.q.results([[a["id"], "done", "ok", a["at"]]], now=NOW + 9)
        self.assertEqual([i["id"] for i in self.q.pull(now=NOW + 12, holding=[])], [b["id"]])

    def test_a_lost_purchase_is_not_handed_out_after_the_slot_is_free(self):
        a = self.q.submit(SIDS[0], "plate", {"text": "A"}, now=NOW)
        r = self.q.submit(WHO[1], "rp_fuel", {"litres": 5}, now=NOW)
        self.q.pull(now=NOW)
        self.q.pull(now=NOW + S.SENT_TIMEOUT + 1)                                 # both time out for the page
        self.assertEqual(self.q.mine_owner(PK[0])[0]["result"], S.TIMED_OUT_TEXT)
        self.assertEqual([i["id"] for i in self.q.pull(now=NOW + S.LATE_VERDICT + 5, holding=[])], [r["id"]])
        self.q.submit(SIDS[0], "plate", {"text": "B"}, now=NOW + S.LATE_VERDICT + 6)
        self.assertTrue(self.q.result(a["id"], "done", "late", at=a["at"], now=NOW + 900))        # a real verdict lands

    def test_an_old_relay_gets_an_answer_it_can_read(self):
        with self.q.bulk():
            for k in range(300):
                self.q.submit_system("pk:%032x" % k, "rp_cells", {"cells": ["%d:%d" % (k, n) for n in range(150)]}, now=NOW)
        n, seen = 0, []
        while True:
            got = self.q.pull(now=NOW)
            if not got:
                break
            self.assertLess(len(json.dumps({"items": got}, ensure_ascii=False).encode()), 200_000)
            seen += [i["id"] for i in got]
            n += 1
        self.assertGreater(n, 1)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(len(seen), 300)

    def test_a_drivers_verdict_stays_whatever_the_others_send(self):
        a = self.q.submit(WHO[0], "rp_fuel", {"litres": 5}, now=time.time())
        self.q.pull()
        self.q.result(a["id"], "done", "5.0 L", at=a["at"])
        for n in range(4):
            with self.q.bulk():
                for k in range(1000):
                    self.q.submit_system("pk:%032x" % (k + n * 1000), "rp_cells", {"cells": ["1:%d" % k]})
            self.q.results([[i["id"], "done", "ok", i["at"]] for i in self.q.pull(holding=[])])
        self.assertEqual(self.q.mine_owner(PK[0])[0]["result"], "5.0 L")

    def test_a_stop_in_the_middle_of_a_hand_over_is_written(self):
        with self.q.bulk():
            self.q.submit_system(WHO[0], "rp_cells", {"cells": ["1:1"]}, now=NOW)
            self.assertFalse(os.path.exists(self.path))
            self.assertTrue(self.q.save_now())
            self.assertEqual(len(self.file()["items"]), 1)
        self.assertFalse(self.q.save_now())

    def test_bad_rows_from_the_relay(self):
        a = self.q.submit(SIDS[0], "plate", {"text": "A"}, now=NOW)
        self.assertEqual(self.q.results([None, [], [a["id"], "maybe", "x", a["at"]], [[1], "done", "x", 1],
                                         [a["id"], "done", "x", 1]]), 0)
        self.assertEqual(self.q.results([[a["id"], "failed", None, a["at"]]]), 1)

    def test_day_times_of_others_are_kept_and_pruned(self):
        self.q.submit(SIDS[0], "plate", {"text": "A"}, now=NOW)
        self.q.submit(SIDS[1], "plate", {"text": "A"}, now=NOW + 700)
        self.assertEqual(set(self.file()["days"]), {PK[0], PK[1]})
        self.q.submit(SIDS[2], "plate", {"text": "A"}, now=NOW + 86500)
        self.assertEqual(set(self.file()["days"]), {PK[1], PK[2]})


def engine(d):
    spec = importlib.util.spec_from_file_location("evo_career_r500", os.path.join(HERE, "evo_career.py"))
    ec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ec)
    for k in ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "RP_SEEN", "RP_SPOTS"):
        setattr(ec, k, os.path.join(d, os.path.basename(getattr(ec, k))))
    with open(os.path.join(HERE, "PROPOSED_ROLEPLAY.json"), encoding="utf-8") as f:
        cfg = {"roleplay": json.load(f)["roleplay"]}
    cfg["roleplay"]["fuel"] = dict(cfg["roleplay"].get("fuel") or {}, real_prices=False)
    cfg["roleplay"]["police"] = dict(cfg["roleplay"]["police"], min_xp=0)
    cfg["new_route"] = dict(ec.DEFAULTS["new_route"], money=9000)
    with open(ec.CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    ec.append_jsonl(ec.JOURNAL, [{"sig": f"run|{i}", "type": "run", "ts": ec.now_ts(NOW - 3 * 86400 + i), "kind": "TIMEATTACK",
                                  "aid": "1001", "sid": s, "driver": "Load%02d" % i, "ms": 200000 + i} for i, s in enumerate(SIDS)])
    return ec


class Waves(unittest.TestCase):
    """The same items one by one (apply_once, as before) and in waves, on the real engine."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.ec = []
        for n in ("a", "b"):
            os.mkdir(os.path.join(self.tmp.name, n))
            self.ec.append(engine(os.path.join(self.tmp.name, n)))
        for ec in self.ec:
            p = patch.object(ec._rp_mod("evo_fuelprice"), "touch_demand", lambda *a, **k: None)
            p.start()
            self.addCleanup(p.stop)

    def one_by_one(self, items):
        out = []
        for it in items:
            try:
                op, p = E.validate(it["action"], it["payload"])
                out.append(("done", E.apply_once(self.ec[0], it["steam"], op, p, names={}, ref=f"box|{it['id']}|{it['at']}",
                                                 now=NOW, export=False)))
            except ValueError as e:
                out.append(("failed", str(e)[:200]))
        return out

    def waves(self, items):
        got, n = {}, 0
        for rows, _left in B.apply_waves(self.ec[1], E, items, {}, "", now=NOW):
            n += 1
            got.update({it["id"]: (s, m) for it, s, m in rows})
        return [got[it["id"]] for it in items], n

    def doc(self, ec):
        r = ec.compute(ec.all_entries(), ec.config(), {}, NOW + 5)
        d = ec.private_doc(r, ec.config())
        return {k: {x: json.loads(json.dumps(v.get(x))) for x in ("money", "xp", "garage", "plate", "title_id", "roleplay")}
                for k, v in d["players"].items()}, sorted((e["type"], e["sid"], e.get("ref")) for e in ec.read_jsonl(ec.LEDGER))

    def mixed(self, seed, n):
        rnd, ec = random.Random(seed), self.ec[0]
        sh = ec.shop(ec.config())
        cars = list(sh["cars"])
        with open(os.path.join(HERE, "eifel_cells.json"), encoding="utf-8") as f:
            cells = json.load(f)
        cells = cells if isinstance(cells, list) else cells["cells"]
        with open(os.path.join(HERE, "eifel_world.json"), encoding="utf-8") as f:
            cams = [c for c in json.load(f)["cameras"] if c.get("limit") == 50][:5]
        out = []
        for i in range(1, n + 1):
            k = rnd.randrange(len(SIDS))
            o = rnd.choice([j for j in range(len(SIDS)) if j != k])
            a = rnd.randrange(len(cells) - 40)
            op, p = rnd.choice([
                ("rp_cells", {"cells": cells[a:a + 30]}), ("rp_cells", {"cells": cells[a:a + 30]}),
                ("rp_cars", {"cars": [rnd.choice(("A1", "B2", "C3"))]}),
                ("rp_fuel", {"litres": rnd.randint(5, 200), "at_station": True, "cid": "%016x" % rnd.randrange(60)}),
                ("rp_fine", {"cam_id": rnd.choice(cams)["id"], "speed": rnd.randint(60, 140), "limit": 50}),
                ("rp_bust", {"target": "Load%02d" % o, "target_pk": PK[o], "stars": 1}),
                ("buy_car", {"car": rnd.choice(cars)}), ("sell_car", {"car": rnd.choice(cars)}),
                ("starter_car", {"car": rnd.choice(cars)}), ("plate", {"text": "P%d" % rnd.randrange(9)}),
                ("set_title", {"title": ""}), ("bet_offer", {"to": "Load%02d" % o, "stake": 500}),
                ("nope", {})])
            out.append({"id": i, "steam": rnd.choice((WHO[k], SIDS[k])), "op": op, "payload": p, "action": op, "at": int(NOW)})
        return out

    def test_same_answers_same_wallets(self):
        kinds = set()
        for seed in (1, 2, 3, 4):
            items = self.mixed(seed, 70)
            for i in items:
                i["id"] += seed * 1000
            a, (b, folds) = self.one_by_one(items), self.waves(items)
            self.assertEqual(a, b)
            kinds |= {it["action"] for it, r in zip(items, a) if r[0] == "done"}
            self.assertLess(folds, 30)
            da, db = self.doc(self.ec[0]), self.doc(self.ec[1])
            self.assertEqual(da[1], db[1])
            self.assertEqual(da[0], db[0])
        self.assertLessEqual({"rp_cells", "rp_cars", "rp_fuel", "rp_fine", "plate", "bet_offer", "rp_bust"}, kinds)

    def test_jobs_and_convoys_pay_the_same(self):
        ec = self.ec[0]
        R, c = ec._rp_mod(), ec.config()
        day, items, n = ec.now_ts(NOW)[:10], [], 0

        def drive(job, **more):
            nonlocal n
            n += 1
            return dict({"job_id": job["id"], "secs": int(job["time_limit_s"] * 0.8), "km": round(job["route_km"], 2), "stars": None,
                         "events": 0, "cid": "%016x" % n}, **more)
        for rnd in range(2):                                                    # the second one overlaps: refused
            for w, pk in zip(WHO, PK):
                jobs = [j for j in R.make_jobs(ec.rp_world(c), c, day, R.driver_key_for(pk)) if j["kind"] not in ("taxi", "convoy")]
                items += [(w, drive(jobs[rnd])), (w, drive(jobs[0]))]             # and the same job claimed again
        convoy = next(j for j in R.make_jobs(ec.rp_world(c), c, day, R.driver_key_for(PK[0])) if j["kind"] == "convoy")
        items = [(w, drive(convoy, group=g)) for w, g in zip(WHO[:3], ("K7QZ", "k7qz", "K7QZ"))] + items[len(WHO[:3]) * 2:]
        items = [{"id": i, "steam": w, "action": "rp_job", "payload": p, "at": int(NOW)} for i, (w, p) in enumerate(items, 1)]
        a, (b, folds) = self.one_by_one(items), self.waves(items)
        self.assertEqual(a, b)
        self.assertGreaterEqual([s for s, _m in a].count("done"), 9)
        self.assertIn("(3 drivers with code K7QZ)", a[2][1])
        self.assertIn("failed", {s for s, _m in a})
        self.assertLess(folds, 9)
        self.assertEqual(self.doc(self.ec[0]), self.doc(self.ec[1]))

    def test_many_drivers_take_one_fold_and_a_second_hand_out_changes_nothing(self):
        items = [{"id": n + 1, "steam": w, "op": "x", "action": "rp_cells", "payload": {"cells": ["%d:%d" % (n, k) for k in range(9)]},
                  "at": 5} for n, w in enumerate(WHO)]
        items += [{"id": 100 + n, "steam": w, "op": "x", "action": "rp_cars", "payload": {"cars": ["Z"]}, "at": 5} for n, w in enumerate(WHO)]
        first, folds = self.waves(items)
        self.assertEqual((folds, {s for s, _m in first}), (1, {"done"}))
        self.assertTrue(os.path.exists(self.ec[1]._dirty_path()))
        lines = self.ec[1].read_jsonl(self.ec[1].LEDGER)
        self.assertEqual(self.waves(items), (first, 1))
        self.assertEqual(self.ec[1].read_jsonl(self.ec[1].LEDGER), lines)
        self.assertEqual(len({(e["sid"], e["seq"]) for e in lines}), len(lines))
        self.assertEqual([e["seq"] for e in lines], sorted({e["seq"] for e in lines}))             # in order, no two alike

    def test_a_purchase_is_never_paid_twice_with_the_same_money(self):
        ec = self.ec[1]
        sh = ec.shop(ec.config())
        money = ec.compute(ec.all_entries(), ec.config(), {}, NOW)["people"][SIDS[0]]["money"]
        fit = [(c, v["price"]) for c, v in sh["cars"].items() if v["price"] <= money]
        two = next([a, b] for a, x in fit for b, y in fit if a != b and x + y > money)      # each alone, not both
        items = [{"id": n, "steam": WHO[0], "action": "buy_car", "payload": {"car": c}, "at": 1} for n, c in enumerate(two, 1)]
        got, _ = self.waves(items)
        self.assertEqual([s for s, _m in got], ["done", "failed"])
        self.assertIn("not enough money", got[1][1])


class Box:
    """A box with the batch calls, on a real queue. lose = answers that get lost on the way."""

    def __init__(self, q):
        self.q, self.down, self.lose_pull, self.lose_results = q, False, False, False

    def pull_bulk(self, holding):
        if self.down:
            raise OSError("offline")
        got = self.q.pull(holding=json.loads(json.dumps(holding)))
        if self.lose_pull:
            raise OSError("answer lost")
        return json.loads(json.dumps(got))

    def results(self, rows):
        if self.down:
            raise OSError("offline")
        self.q.results(json.loads(json.dumps([list(r) for r in rows])))
        if self.lose_results:
            raise OSError("answer lost")


class Relay(T62.RelayTests):
    """One round of evo-relay.py with the batch calls (the 6.2 tests above run too: a source without them works as before)."""

    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.d, "q.json")
        self.q = E.queue(self.path)
        self.box = Box(self.q)

    def fill(self):
        who = [E.app_ref(E.private_key(s)) for s in (T62.SID, T62.OTHER)]
        for n, w in enumerate(who):
            self.q.submit_system(w, "rp_cells", {"cells": ["%d:1" % n]})
            self.q.submit(w, "rp_fuel", {"litres": 5 + n})
        self.q.submit(T62.SID, "plate", {"text": "A"})

    def status(self):
        return [i["status"] for i in self.q._load()["items"]]

    def test_bulk_round(self):
        self.fill()
        self.assertEqual(self.r.work(self.box, {}, "t"), 5)
        self.assertEqual(self.status(), ["done"] * 5)
        self.assertEqual((len(self.ec.entries), self.ec.recomputes, self.dirty()), (5, 1, False))
        self.assertEqual((self.r.RETRY, self.r.UNSENT), ([], []))
        self.assertLess(self.ec.computes, 4)
        self.assertEqual(self.r.work(self.box, {}, "t"), 0)
        self.assertEqual(self.ec.recomputes, 1)

    def test_a_lost_pull_answer_comes_again(self):
        self.fill()
        self.box.lose_pull = True
        with self.assertRaises(OSError):
            self.r.work(self.box, {}, "t")
        self.assertEqual((self.ec.entries, set(self.status())), ([], {"sent"}))
        self.box.lose_pull = False
        self.assertEqual(self.r.work(self.box, {}, "t"), 5)
        self.assertEqual(len(self.ec.entries), 5)

    def test_verdicts_wait_when_the_box_is_away(self):
        self.fill()
        self.box.lose_results = True
        self.r.work(self.box, {}, "t")
        self.box.lose_results, self.box.down = False, True
        self.r = self.load()                                                    # the next minute's run
        self.assertEqual(len(self.r.UNSENT), 5)
        with self.assertRaises(OSError):
            self.r.work(self.box, {}, "t")
        self.box.down = False
        self.r.work(self.box, {}, "t")
        self.assertEqual((self.status(), self.r.UNSENT, len(self.ec.entries)), (["done"] * 5, [], 5))

    def test_killed_after_the_ledger_before_the_verdicts(self):
        self.fill()

        with patch.object(self.r, "save_state", side_effect=[None, KeyboardInterrupt]), self.assertRaises(KeyboardInterrupt):
            self.r.work(self.box, {}, "t")
        n = len(self.ec.entries)
        self.assertGreater(n, 0)
        self.r = self.load()                                                    # nothing in the state file: the box has it
        self.r.work(self.box, {}, "t")
        self.assertEqual((len(self.ec.entries), len({e["ref"] for e in self.ec.entries}), self.status()), (5, 5, ["done"] * 5))

    def test_pause_keeps_roleplay_and_answers_the_driver(self):
        self.fill()
        self.ec.pause_from = 1
        self.assertEqual(self.r.work(self.box, {}, "t"), 0)
        self.assertEqual(self.status(), ["sent"] * 4 + ["failed"])
        self.assertEqual(len(self.state()["retry"]), 4)
        self.assertEqual(self.q.mine_owner(E.private_key(T62.SID))[0]["result"], T62.PAUSE_TEXT)
        self.ec.pause_from = None
        self.r = self.load()
        self.assertEqual(self.r.work(self.box, {}, "t"), 4)
        self.assertEqual(self.status(), ["done"] * 4 + ["failed"])

    def test_a_busy_career_keeps_everything(self):
        self.fill()

        @contextlib.contextmanager
        def busy():
            raise OSError("locked")
            yield
        with patch.object(self.ec, "locked", busy):
            self.assertEqual(self.r.work(self.box, {}, "t"), 0)
        self.assertEqual((len(self.r.RETRY), len(self.state()["retry"]), set(self.status())), (5, 5, {"sent"}))
        self.assertEqual(self.r.work(self.box, {}, "t"), 5)

    def test_a_purchase_held_too_long_is_refused_but_an_applied_one_keeps_its_answer(self):
        self.fill()
        with patch.object(self.r, "paused", return_value=None), patch.object(self.ec, "locked", side_effect=OSError("locked")):
            self.r.work(self.box, {}, "t")
        for i in self.r.RETRY:
            i["got"] -= B.STALE_S + 60
        plate = dict(self.r.RETRY[-1])
        self.assertEqual(self.r.work(self.box, {}, "t"), 4)                      # roleplay still counts
        self.assertEqual(self.status(), ["done"] * 4 + ["failed"])
        fresh = dict(plate, got=time.time())
        list(B.apply_waves(self.ec, E, [fresh], {}, "t"))
        rows = [r for rs, _l in B.apply_waves(self.ec, E, [plate], {}, "t") for r in rs]
        self.assertEqual([r[1] for r in rows], ["done"])

    def test_a_broken_fold_is_tried_once_a_wave(self):
        self.fill()
        calls = []

        def compute(*a, **k):
            calls.append(1)
            raise KeyError("broken")
        with patch.object(self.ec, "compute", compute):
            self.assertEqual(self.r.work(self.box, {}, "t"), 0)
        self.assertEqual((len(calls), self.status()), (1, ["failed"] * 5))

    def test_a_dead_site_is_asked_once_a_round(self):
        self.fill()
        calls, real = [], self.box.results

        def dead(rows):
            calls.append(1)
            raise OSError("timed out")
        self.box.results = dead
        self.r.work(self.box, {}, "t")
        self.assertEqual((len(calls), len(self.r.UNSENT)), (1, 5))
        self.box.results = real
        self.r.work(self.box, {}, "t")
        self.assertEqual(self.status(), ["done"] * 5)

    def test_a_failed_push_counts_as_a_push(self):
        with open(self.ec.PRIVATE, "wb") as f:
            f.write(b"x" * 5_000_000)
        n = []

        def run(*a, **k):
            n.append(1)
            raise self.r.subprocess.TimeoutExpired("scp", 60)
        st = {}
        with patch.object(self.r.subprocess, "run", run):
            with self.assertRaises(self.r.subprocess.TimeoutExpired):
                self.r.push_private("b", "k", st)
            self.assertFalse(self.r.push_private("b", "k", st))
        self.assertEqual(len(n), 1)

    def test_one_crash_does_not_stop_the_rest(self):
        self.fill()
        self.ec.crash_on = "rp_cells"
        self.assertEqual(self.r.work(self.box, {}, "t"), 3)
        self.assertEqual(self.status(), ["failed", "done", "failed", "done", "done"])

    def test_the_push_waits_only_when_the_file_is_big(self):
        self.assertEqual(B.push_wait({}, 9e6, now=1000), 0)
        self.assertEqual(B.push_wait({"push_at": 998, "push_s": 1.5}, 300_000, now=1000), 0)
        self.assertEqual(B.push_wait({"push_at": 998, "push_s": 1.5}, 5_000_000, now=1000), 13)
        self.assertEqual(B.push_wait({"push_at": 998, "push_s": 40}, 5_000_000, now=1000), 58)
        self.assertEqual(B.push_wait({"push_at": 5000, "push_s": 40}, 5_000_000, now=1000), 0)      # the clock went back


if __name__ == "__main__":
    unittest.main()
