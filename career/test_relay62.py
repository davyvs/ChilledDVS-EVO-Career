"""2026-12-20 (6.2) Tests of evo-relay.py for 6.2 (INTEGRATION_62 K47, 2.9, C-9): the pause before each pull, the
kept items (STATE "retry") applied in order once the pause ends, the pause answer for driver kinds, one export per
round with apply_once(..., export=False), and .dirty removed only after recompute() exported.
A fake engine module in a temp folder (the real evo_actions.py and sdc_actions.py of this folder); no network (the
relay URL points at a closed local port and is never called), no main() (its mutex would stop the real relay).
Run single, at low priority:  python lowprio.py <stage62> python -m unittest test_relay62 -q
"""
import contextlib
import importlib.util
import json
import os
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
RELAY = os.path.join(HERE, "evo-relay.py")
if HERE not in sys.path:
    sys.path.insert(0, HERE)                      # sdc_actions.py (the relay imports it) sits next to it
SID = "7656119" + "8000000001"                    # synthetic ids, built here so no file holds one
OTHER = "7656119" + "8000000002"
PAUSE_TEXT = "the career is paused for a moment: nothing was done, try again in a few minutes"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


EA = _load(os.path.join(HERE, "evo_actions.py"), "evo_actions_tr62")


def fake_engine(d):
    """The parts of evo_career the relay and apply_once use. pause_from: the compute call number (1-based) from
    which compute raises the K29 pause; reason: what paused() answers."""
    ec = types.ModuleType("evo_career_fake62")
    ec.LEDGER, ec.JOURNAL = os.path.join(d, "l.jsonl"), os.path.join(d, "j.jsonl")
    ec.EXPORT, ec.PRIVATE = os.path.join(d, "b.json"), os.path.join(d, "p.json")
    ec.entries, ec.computes, ec.recomputes, ec.reason, ec.pause_from, ec.answer = [], 0, 0, None, None, True
    ec.holding, ec.crash_on = False, None
    ec._SEEN = None

    @contextlib.contextmanager
    def locked():
        if ec.holding:
            raise AssertionError("the lock is not re-entrant")
        ec.holding = True
        try:
            yield
        finally:
            ec.holding = False

    def compute(entries, c, names=None, now=None):
        ec.computes += 1
        if ec.pause_from is not None and ec.computes >= ec.pause_from:
            raise RuntimeError("career paused: evo_crews")
        return {"people": {SID: {"driver": "Alice", "name_ts": "x"}, OTHER: {"driver": "Bob", "name_ts": "x"}}}

    def check_action(result, c, sid, op, payload, now=None):
        if ec.crash_on == op:
            raise RuntimeError("boom")
        if op == "starter_car" and payload.get("car") == "degraded":
            raise ValueError(PAUSE_TEXT)                  # crews2 degraded: check_action answers driver kinds so
        return {"sig": f"t|{op}|{len(ec.entries)}", "type": op, "sid": sid, "ts": "2026-12-20 12:00:00"}, f"ok {op}"

    def append_jsonl(path, entries, sync=False):
        ec.entries.extend(entries)

    def recompute(names=None, server="", now=None):
        assert ec.holding, "recompute runs under the lock"
        ec.recomputes += 1
        if isinstance(ec.answer, Exception):
            raise ec.answer
        return ec.answer

    def paused(c=None, now=None):
        return ec.reason

    def read_jsonl(path):
        return list(ec.entries) if path == ec.LEDGER else []

    ec.locked, ec.compute, ec.check_action, ec.append_jsonl, ec.recompute = locked, compute, check_action, append_jsonl, recompute
    ec.paused, ec.read_jsonl = paused, read_jsonl
    ec.all_entries = lambda: list(ec.entries)
    ec.config = lambda: {}
    ec.private_key = EA.private_key
    ec._dirty_path = lambda: ec.EXPORT + ".dirty"
    return ec


class Src:
    """The box: pull() hands out its items once; result() records the verdicts."""

    def __init__(self, items=()):
        self.items, self.results, self.pulls, self.switch_reads = list(items), [], 0, 0

    def pull(self):
        self.pulls += 1
        out, self.items = self.items, []
        return out

    def result(self, *v):
        self.results.append(v)

    def drag_verified(self):
        self.switch_reads += 1
        return {"duels": [], "verified_pay": True}

    def drag_board(self):
        return []


def item(i, action, payload, steam=SID):
    return {"id": i, "steam": steam, "op": None, "payload": payload, "action": action, "at": 1799990000 + i}


def rp(i, cid=None):
    p = {"job_id": f"taxi:{i}", "secs": 300, "km": 4.5}
    if cid:
        p["cid"] = cid
    return item(i, "rp_job", p)


def cells(i):
    return item(i, "rp_cells", {"cells": [f"{i}:1"]})


def buy(i):
    return item(i, "starter_car", {"car": f"ks_car_{i}"})


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.d = self.tmp.name
        self.ec = fake_engine(self.d)
        self.r = self.load()

    def load(self):
        """A fresh relay module (a new run), with the fake engine and this folder's evo_actions and sdc_actions."""
        d = self.d
        env = {"EVO_BOARD_DIR": d, "EVO_RELAY_STATE": os.path.join(d, "state.json"),
               "EVO_RELAY_LOG": os.path.join(d, "relay.log"), "SDC_RELAY_KEY_FILE": os.path.join(d, "none.key"),
               "EVO_RELAY_URL": "http://127.0.0.1:9"}
        old_path = list(sys.path)
        old = {k: sys.modules.get(k) for k in ("evo_career", "evo_actions")}
        sys.modules["evo_career"], sys.modules["evo_actions"] = self.ec, EA
        try:
            with patch.dict(os.environ, env):
                r = _load(RELAY, "evo_relay_t62")
        finally:
            sys.path[:] = old_path
            for k, v in old.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        r.STATE_REF["state"] = r.load_state()
        r.restore(r.STATE_REF["state"])
        return r

    def state(self):
        with open(self.r.STATE, encoding="utf-8") as f:
            return json.load(f)

    def dirty(self):
        return os.path.exists(self.ec._dirty_path())

    def refs(self):
        return [e.get("ref") for e in self.ec.entries]

    def test_the_6_2_parts_are_used(self):
        self.assertTrue(self.r.BATCH)                                # this folder's evo_actions takes export=False
        self.assertEqual(self.r.PAUSED, PAUSE_TEXT)
        with open(RELAY, encoding="utf-8") as f:
            self.assertIn('evo_actions.apply_once(evo_career, it.get("steam"), op, payload', f.read())   # 6.1 pin

    def test_paused_skips_the_round(self):
        self.ec.reason = "career paused: evo_cars"
        self.r.UNSENT.append((9, "done", "ok", 1))                   # a verdict still owed is delivered all the same
        src = Src([rp(1), buy(2)])
        self.assertEqual(self.r.work(src, {}, "t"), 0)
        self.assertEqual((src.pulls, self.ec.computes, self.ec.recomputes), (0, 0, 0))
        self.assertEqual(src.results, [(9, "done", "ok", 1)])
        self.assertEqual(self.r.drag_pay(src, {}, "t"), 0)
        self.assertEqual(src.switch_reads, 0)                        # drag pay waits too
        with open(self.ec._dirty_path(), "w") as f:
            f.write("x")
        self.assertFalse(self.r.refresh_if_stale({}, "t"))
        self.assertEqual(self.ec.recomputes, 0)
        self.ec.reason = None
        self.assertEqual(self.r.work(src, {}, "t"), 2)
        self.assertEqual(src.pulls, 1)

    def test_a_pause_in_the_middle_keeps_roleplay_items_and_answers_drivers(self):
        self.ec.pause_from = 2                                       # the second item meets the pause
        items = [rp(1), buy(2), rp(3, cid="0123456789abcdef"), buy(4), cells(5), buy(6)]
        src = Src(items)
        self.assertEqual(self.r.work(src, {}, "t"), 1)
        self.assertEqual(src.results, [(1, "done", "ok rp_job", items[0]["at"]),
                                       (2, "failed", PAUSE_TEXT, items[1]["at"]),
                                       (4, "failed", PAUSE_TEXT, items[3]["at"]),
                                       (6, "failed", PAUSE_TEXT, items[5]["at"])])
        self.assertEqual([i["id"] for i in self.r.RETRY], [3, 5])
        self.assertEqual(self.state()["retry"], [items[2], items[4]])            # saved at once, whole (ref, cid)
        self.assertEqual(self.ec.recomputes, 0)                      # no export while paused: .dirty stays
        self.assertTrue(self.dirty())
        self.assertEqual(self.refs(), [f"box|1|{items[0]['at']}"])
        # the pause ends: the kept items first, in order, then the next pull; one export; the mark goes
        self.ec.pause_from = None
        src2 = Src([rp(7)])
        self.assertEqual(self.r.work(src2, {}, "t"), 3)
        self.assertEqual([v[0] for v in src2.results], [3, 5, 7])
        self.assertEqual(self.refs(), [f"box|{i}|{1799990000 + i}" for i in (1, 3, 5, 7)])
        self.assertEqual(self.ec.entries[1].get("cid"), "0123456789abcdef")
        self.assertEqual(self.ec.recomputes, 1)
        self.assertFalse(self.dirty())
        self.assertEqual(self.r.RETRY, [])
        self.assertNotIn("retry", self.state())

    def test_twenty_kept_items_apply_in_order_after_a_restart(self):
        self.ec.pause_from = 1
        items = [rp(i) if i % 3 else cells(i) for i in range(1, 21)]
        self.assertEqual(self.r.work(Src(items), {}, "t"), 0)
        self.assertEqual(len(self.state()["retry"]), 20)
        self.r = self.load()                                         # the next minute's run reads the state file
        self.assertEqual([i["id"] for i in self.r.RETRY], list(range(1, 21)))
        self.ec.reason = "career paused: evo_crews"
        src = Src([rp(21)])
        self.assertEqual(self.r.work(src, {}, "t"), 0)               # still paused: nothing, nothing pulled
        self.assertEqual((src.pulls, len(self.r.RETRY)), (0, 20))
        self.ec.reason, self.ec.pause_from = None, None
        self.assertEqual(self.r.work(src, {}, "t"), 21)
        self.assertEqual([v[0] for v in src.results], list(range(1, 22)))
        self.assertEqual(self.refs(), [f"box|{i}|{1799990000 + i}" for i in range(1, 22)])
        self.assertEqual(self.ec.recomputes, 1)
        self.r = self.load()
        self.assertEqual(self.r.RETRY, [])

    def test_kept_items_stop_at_the_first_pause(self):
        self.r.RETRY.extend([rp(1), cells(2), rp(3)])
        self.r.save_retry()
        self.ec.pause_from = 2
        src = Src([rp(4)])
        self.assertEqual(self.r.work(src, {}, "t"), 1)
        self.assertEqual([i["id"] for i in self.r.RETRY], [2, 3])
        self.assertEqual([i["id"] for i in self.state()["retry"]], [2, 3])
        self.assertEqual((src.pulls, self.ec.recomputes), (0, 0))   # no pull and no export in a paused round
        self.assertTrue(self.dirty())

    def test_a_kept_item_applies_once(self):
        it = rp(1, cid="0123456789abcdef")
        self.r.RETRY.append(dict(it))
        src = Src([dict(it), dict(it, id=2, at=1799990002)])         # the box sends it again, then a new copy
        self.assertEqual(self.r.work(src, {}, "t"), 3)
        self.assertEqual(len(self.ec.entries), 1)                    # ref, then cid: answered from the ledger
        self.assertEqual([v[1:3] for v in src.results], [("done", "ok rp_job")] * 3)

    def test_one_export_per_round(self):
        items = [rp(1), buy(2), cells(3), item(4, "plate", {"text": "AB 12"}), rp(5)]
        self.assertEqual(self.r.work(Src(items), {}, "t"), 5)
        self.assertEqual((self.ec.computes, self.ec.recomputes), (5, 1))    # one check each, one export
        self.assertFalse(self.dirty())
        self.assertEqual(self.r.work(Src([]), {}, "t"), 0)
        self.assertEqual(self.ec.recomputes, 1)                      # an empty round exports nothing

    def test_dirty_goes_only_after_an_export(self):
        for answer, gone in ((False, False), (None, False), (OSError("disk full"), False), (({}, {}), True),
                             (True, True)):
            self.ec.answer = answer
            self.r.QUIET["until"] = 0
            self.r.work(Src([rp(len(self.ec.entries) + 1)]), {}, "t")
            self.assertEqual(self.dirty(), not gone, answer)
            if not gone:
                os.remove(self.ec._dirty_path())

    def test_refresh_if_stale_removes_dirty_only_after_true(self):
        for p in (self.ec.EXPORT, self.ec.PRIVATE, self.ec.LEDGER):
            with open(p, "w") as f:
                f.write("{}")
        with open(self.ec._dirty_path(), "w") as f:
            f.write("x")
        self.ec.answer = False                                       # crews2 degraded: the engine keeps the mark
        self.assertFalse(self.r.refresh_if_stale({}, "t"))
        self.assertTrue(self.dirty())
        self.assertFalse(self.r.refresh_if_stale({}, "t"))           # not again within the minute
        self.assertEqual(self.ec.recomputes, 1)
        self.r.QUIET["until"] = time.time() - 1
        self.ec.answer = True
        self.assertTrue(self.r.refresh_if_stale({}, "t"))
        self.assertFalse(self.dirty())
        self.assertEqual(self.ec.recomputes, 2)

    def test_refusals_and_crashes_do_not_stop_the_round(self):
        self.ec.crash_on = "rp_fuel"
        items = [item(1, "nope", {}), item(2, "rp_fuel", {"litres": 5}), item(3, "starter_car", {"car": "degraded"}),
                 rp(4), item(5, "rp_car_use", {"pieces": [{"car": "Toyota Supra MKIV", "from": 1799609400,
                                                           "to": 1799610000, "mv": 540, "id": ""}]})]
        src = Src(items)
        self.assertEqual(self.r.work(src, {}, "t"), 2)
        self.assertEqual([v[1:3] for v in src.results],
                         [("failed", "unknown action"), ("failed", "the career server hit an error; try again"),
                          ("failed", PAUSE_TEXT), ("done", "ok rp_job"), ("done", "ok rp_car_use")])
        self.assertEqual(self.r.RETRY, [])
        self.assertEqual(self.ec.recomputes, 1)

    def test_an_engine_without_paused_never_pauses(self):
        del self.ec.paused
        self.assertIsNone(self.r.paused())
        self.assertEqual(self.r.work(Src([rp(1)]), {}, "t"), 1)

    def test_a_failing_paused_counts_as_paused(self):
        def broken(c=None, now=None):
            raise OSError("config unreadable")
        self.ec.paused = broken
        src = Src([rp(1)])
        self.assertEqual(self.r.work(src, {}, "t"), 0)
        self.assertEqual(src.pulls, 0)

    def test_a_lost_pull_still_exports_the_kept_items(self):
        self.r.RETRY.append(rp(1))

        class Down(Src):
            def pull(self):
                raise OSError("box unreachable")
        with self.assertRaises(OSError):
            self.r.work(Down(), {}, "t")
        self.assertEqual((self.ec.recomputes, self.r.RETRY), (1, []))
        self.assertFalse(self.dirty())

    def test_old_evo_actions_exports_per_item(self):
        self.r.BATCH = False
        self.assertEqual(self.r.work(Src([rp(1), rp(2)]), {}, "t"), 2)
        self.assertEqual(self.ec.recomputes, 2)                      # 6.1 behaviour: apply_once exports each


if __name__ == "__main__":
    unittest.main()
