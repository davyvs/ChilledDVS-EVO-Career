"""2026-12-20 (6.2) B1 engine: crews 2.0 in the career (CREWS2 F2 hooks 1-15, E4; INTEGRATION_62 2.2, 2.4, K29,
K48, REVIEW_62 #28) against the real evo_crews.py.

- Degraded mode (a crews.v2 row on, evo_crews.py missing): every driver career kind is refused with the pause
  answer (K48 a), roleplay and system kinds still go to their own checks; recompute() exports nothing, writes
  .dirty and answers False; _update keeps .dirty; config_diff prints the DEGRADED line.
- On: crews_public rows and rules carry v2, crews_private carries mine.v2, the members' rank keys and pref; the
  finder rows keep their 1.0 keys; a crews 2.0 kind goes to the module's check.
- A row whose from is still ahead gives the 6.1 crew blocks byte for byte.
Steam IDs below are made up. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_engine62_crews -q
"""
import copy
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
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


E = _load("evo_career_b1_crews", os.path.join(HERE, "evo_career.py"))
with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as _f:
    RAW = json.load(_f)                 # never printed

X, Y, Z = "76561190000000401", "76561190000000402", "76561190000000403"
NAMES = {X: "Founder X", Y: "Member Y", Z: "Loner Z"}
FROM = "2026-12-21 00:00:00"
T0 = "2026-12-21 12:00:00"
ON = [{"from": FROM, "enabled": True, "profile": True, "roles": True}]


def cfg(v2=None):
    raw = copy.deepcopy(RAW)
    raw["crews"] = dict(raw["crews"], v2={"changes": list(v2 or []), "mod": {}})
    for k in ("progress", "challenges"):
        raw[k] = {"enabled": False, "start": ""}
    raw["rent"] = {"enabled": False, "start": ""}
    raw["police2"] = {"changes": []}
    c = E.merged_config(raw)
    c["new_route"] = {"money": 100000, "xp": 400}
    return c


def _quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


class Career:
    def __init__(self, c, start=T0):
        self.c, self.t = c, E._epoch(start) - 3600
        self.entries = [{"sig": f"run|cr|{i}", "type": "run", "ts": E.now_ts(self.t + i), "kind": "TIMEATTACK",
                         "aid": str(6600 + i), "sid": sid, "driver": NAMES[sid], "ms": 100000 + i}
                        for i, sid in enumerate((X, Y, Z), 1)]
        self.t = E._epoch(start)

    def result(self, at=None):
        return _quiet(E.compute, self.entries, self.c, None, at or self.t)

    def act(self, sid, action, params, dt=60):
        self.t += dt
        entry, msg = _quiet(E.check_action, self.result(), self.c, sid, action, params, self.t)
        self.entries.append(entry)
        return entry, msg

    def check(self, sid, action, params, dt=60):
        self.t += dt
        try:
            return _quiet(E.check_action, self.result(), self.c, sid, action, params, self.t)
        except ValueError as ex:
            return str(ex)


def with_crew(c):
    k = Career(c)
    e, _ = k.act(X, "crew_create", {"name": "Night Shift", "tag": "NS"})
    k.act(Y, "crew_join", {"crew": e["crew"]})
    return k, e["crew"]


class TestDegraded(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="b1_crews_deg_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.saved = dict(E._MOD62)
        self.addCleanup(lambda: (E._MOD62.clear(), E._MOD62.update(self.saved)))

    def _degraded_career(self):
        k, cid = with_crew(cfg())                            # built while crews 2.0 is off
        k.c = cfg(ON)
        return k, cid

    def test_k48a_every_driver_kind_refused_rp_and_system_go_on(self):
        k, cid = self._degraded_career()
        with mock.patch.object(E, "HERE", self.tmp):
            E._MOD62.pop("evo_crews", None)
            r = k.result()
            self.assertEqual(r["degraded"], "crews")
            self.assertEqual(r["degraded_why"], "evo_crews.py missing or broken")
            self.assertIsNone(r["crew_book"])
            for action, params in (("buy_car", {"car": "ks_toyota_supra_mkiv"}), ("crew_leave", {"crew": cid}),
                                   ("crew_pref", {"named": True}), ("rent_car", {"car": "ks_toyota_supra_mkiv"}),
                                   ("ch_create", {"fmt": "time"}), ("prog_show", {"scenes": []}),
                                   ("fake_plate", {"car": "x", "on": True}), ("plate", {"text": "AB 12"})):
                self.assertEqual(k.check(Y, action, params), E.PAUSE_ANSWER, action)
            self.assertNotEqual(k.check(Y, "rp_cells", {"cells": ["1:1"]}), E.PAUSE_ANSWER)
            self.assertNotEqual(k.check(Y, "ch_att", {"ch": "0f1e2d3c4b", "mins": 5}), E.PAUSE_ANSWER)

    def _paths(self, tmp):
        names = ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "_SEEN")
        saved = {n: getattr(E, n) for n in names}
        self.addCleanup(lambda: [setattr(E, n, v) for n, v in saved.items()])
        E.JOURNAL, E.LEDGER, E.CONFIG, E.EXPORT, E.PRIVATE, E.LOCK = (os.path.join(tmp, n) for n in (
            "career_journal.jsonl", "career_ledger.jsonl", "career_config.json", "career_board.json",
            "evo_private.json", "career.lock"))
        E._SEEN = None

    def test_recompute_degraded_exports_nothing_and_marks_dirty(self):
        k, _cid = self._degraded_career()
        out = tempfile.mkdtemp(prefix="b1_crews_out_")
        self.addCleanup(shutil.rmtree, out, True)
        self._paths(out)
        E.append_jsonl(E.LEDGER, k.entries)
        raw = copy.deepcopy(RAW)
        raw["crews"] = dict(raw["crews"], v2={"changes": ON, "mod": {}})
        with open(E.CONFIG, "w", encoding="utf-8") as f:
            json.dump(raw, f)
        buf = io.StringIO()
        with mock.patch.object(E, "HERE", self.tmp), redirect_stdout(buf):
            E._MOD62.pop("evo_crews", None)
            ret = E.recompute(None, "test", k.t)
            self.assertIs(ret, False)
            self.assertIn("career: NOT EXPORTED, crews 2.0 degraded", buf.getvalue())
            self.assertTrue(os.path.exists(E._dirty_path()))
            self.assertFalse(os.path.exists(E.EXPORT))
            self.assertFalse(os.path.exists(E.PRIVATE))
            E._update([], None, "test", lambda m: None, None)     # the board pass: .dirty stays while degraded
            self.assertTrue(os.path.exists(E._dirty_path()))
        # the fix (the module back): the next pass exports and removes .dirty
        with redirect_stdout(io.StringIO()):
            E._update([], None, "test", lambda m: None, None)
        self.assertTrue(os.path.exists(E.EXPORT))
        self.assertFalse(os.path.exists(E._dirty_path()))

    def test_config_diff_prints_the_degraded_line(self):
        k, _cid = self._degraded_career()
        with mock.patch.object(E, "HERE", self.tmp):
            E._MOD62.pop("evo_crews", None)
            lines = _quiet(E.config_diff, k.entries, cfg(), cfg(ON), None, k.t)
        self.assertIn("CREWS 2.0 DEGRADED: evo_crews.py missing or broken", lines)
        self.assertIn("CREWS ROWS: could not compare (evo_crews.py missing or broken)", lines)


class TestOn(unittest.TestCase):
    def test_v2_blocks_when_on(self):
        k, cid = with_crew(cfg(ON))
        r = k.result()
        self.assertIsNotNone(r["crew_book"])
        pub = E.crews_public(r, k.c)
        self.assertTrue(pub["rules"]["v2"]["on"])
        row = [x for x in pub["list"] if x["id"] == cid][0]
        self.assertIn("emblem", row["v2"])
        self.assertNotIn(X, json.dumps(pub))                 # no Steam ID in the public block
        mine = E.crews_private(r, k.c, X)
        self.assertIn("rank", mine["mine"]["v2"])
        self.assertTrue(all("rank" in m for m in mine["mine"]["members"]))
        self.assertIn("pref", mine)
        fz = E.crews_private(r, k.c, Z)["finder"]
        self.assertTrue(fz)
        self.assertTrue({"id", "name", "tag", "leader", "size", "max", "mode", "gate", "invited", "can", "reqs"}
                        <= set(fz[0]))
        self.assertNotIn("v2", fz[0])

    def test_crews2_kind_goes_to_the_module(self):
        k, cid = with_crew(cfg(ON))
        e, msg = k.act(Y, "crew_pref", {"named": True})
        self.assertEqual((e["type"], e["crew"], e["named"]), ("crew_pref", cid, True))
        self.assertEqual(msg, "crew settings saved")
        k2, _ = with_crew(cfg())
        self.assertEqual(k2.check(Y, "crew_pref", {"named": True}), "crew settings are not open yet")

    def test_row_ahead_gives_the_61_blocks(self):
        k_off, _ = with_crew(cfg())
        k_ahead = Career(cfg([{"from": "2027-02-01 20:00:00", "enabled": True, "profile": True}]))
        k_ahead.entries, k_ahead.t = list(k_off.entries), k_off.t      # the same ledger (crew ids come from sigs)
        r_off, r_ahead = k_off.result(), k_ahead.result()
        self.assertEqual(json.dumps(E.crews_public(r_off, k_off.c)), json.dumps(E.crews_public(r_ahead, k_ahead.c)))
        for sid in (X, Y, Z):
            self.assertEqual(json.dumps(E.crews_private(r_off, k_off.c, sid)),
                             json.dumps(E.crews_private(r_ahead, k_ahead.c, sid)))
        self.assertEqual(json.dumps(E.export_doc(r_off, k_off.c)["crews"] if "crews" in E.export_doc(r_off, k_off.c)
                                    else None),
                         json.dumps(E.export_doc(r_ahead, k_ahead.c)["crews"] if "crews" in E.export_doc(r_ahead, k_ahead.c)
                                    else None))


if __name__ == "__main__":
    unittest.main()
