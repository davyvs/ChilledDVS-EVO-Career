"""2026-12-20 (6.2) B1 engine: ship dark, order and loading (INTEGRATION_62 R0, R1, K29, K47, K49, D8f, K19).

- R0: the 6.2 engine on the 6.1 config gives career_board.json, evo_private.json and the shop doc byte for byte as the
  frozen 6.1 engine (../stage/evo_career.py) on the stage fixtures (journal + ledger next to this file).
- R1: the deploy config (the six 6.2 blocks present, every part off, starts empty, the challenges salt, an alias in
  shop.car_names) gives the same bytes; recompute() into temp files writes the same files and no cars_unknown.json.
- Shuffled entries give the same bytes (off, and with every part on against the real modules).
- D8f pin: the 6.1 officer row "police bust (N stars)" stays in the public feed, the 6.2 engine's board equals 6.1's.
- pay() takes real/src as keywords only; a positive pay calls P2's money_in, a refund passes src="refund".
- _mod62 loads by path, never caches a failed load, reloads a changed file; paused() never raises; a required module
  missing or raising after its start pauses compute() (RuntimeError "career paused: <module>").
Steam IDs below are made up; the fixture IDs are never printed. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_engine62_order -q
"""
import copy
import importlib.util
import io
import json
import os
import random
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.join(os.path.dirname(HERE), "stage")
FIX = os.path.join(HERE, "fixtures62")
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E62 = _load("evo_career_b1_order62", os.path.join(HERE, "evo_career.py"))
E61 = _load("evo_career_b1_order61", os.path.join(STAGE, "evo_career.py")) \
    if os.path.isfile(os.path.join(STAGE, "evo_career.py")) else None

NOW = E62._epoch("2026-12-21 12:00:00")
ON_FROM = "2026-12-10 00:00:00"         # every part on before the fixture entries (the "all on" runs)


def read_jsonl(path):
    out = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    out.append(json.loads(line))
    return out


ENTRIES = read_jsonl(os.path.join(HERE, "career_journal.jsonl")) + read_jsonl(os.path.join(HERE, "career_ledger.jsonl"))
with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as _f:
    RAW = json.load(_f)                 # the 6.1 config of the stage (never printed)


def deploy_cfg(raw=None):
    """make_config62's shape: the six blocks off, starts empty, a challenges salt, one alias (R1)."""
    c = copy.deepcopy(raw if raw is not None else RAW)
    c["rent"] = {"enabled": False, "start": "", "pct": 1, "grace_s": 60, "gap_s": 120, "piece_s": 600, "min_app": "6.0",
                 "servers": ["nords"], "texts": {}}
    c["progress"] = {"enabled": False, "start": ""}
    c["challenges"] = {"enabled": False, "start": "", "salt": "0123456789abcdef0123456789abcdef"}
    c["shared"] = {"established": {"days": 3, "km_day": 5}, "pair_days": 30, "pair_weights": [1, 0.5, 0.25], "changes": []}
    c["police2"] = {"changes": []}
    c.setdefault("crews", {})["v2"] = {"changes": [], "mod": {}}
    c["shop"] = dict(c["shop"], car_names={"Toyota Supra MKIV (b1 test)": "ks_toyota_supra_mkiv"})
    return c


def on_cfg(raw=None):
    """Every 6.2 part on from ON_FROM (the dated rows of each part's first steps), for the order runs."""
    c = deploy_cfg(raw)
    c["rent"].update(enabled=True, start=ON_FROM)
    c["progress"] = {"enabled": True, "realism": True, "start": ON_FROM,
                     "changes": [{"from": ON_FROM, "gates": {"licence_locks": False}}]}
    c["challenges"].update(enabled=True, start=ON_FROM)
    c["police2"] = {"changes": [{"from": ON_FROM, "warning": True, "plates": True}]}
    c["crews"]["v2"] = {"changes": [{"from": ON_FROM, "enabled": True, "profile": True, "roles": True}], "mod": {}}
    c["shared"]["changes"] = []
    return c


def docs(ec, entries, c, now=NOW):
    """(board, private, shop) as JSON text in the engine's key order, "updated" blanked; and the result."""
    r = ec.compute(copy.deepcopy(entries), c, {}, now)
    board = ec.export_doc(r, c, "test")
    board["updated"] = ""
    priv = ec.private_doc(r, c)
    priv["updated"] = ""
    shop = ec.shop_doc_ext(c, r)
    return tuple(json.dumps(x, ensure_ascii=False) for x in (board, priv, shop)), r


def _quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


@unittest.skipIf(E61 is None, "the frozen 6.1 engine (../stage) is not there")
class TestShipDark(unittest.TestCase):
    def test_r0_live_config_byte_identical(self):
        a, _ = docs(E61, ENTRIES, E61.merged_config(RAW))
        b, r = docs(E62, ENTRIES, E62.merged_config(RAW))
        for name, x, y in zip(("career_board", "evo_private", "shop doc"), a, b):
            self.assertEqual(x, y, name)
        self.assertNotIn("cars_unknown", r)
        self.assertNotIn("degraded", r)
        self.assertEqual(r["shared_errors"], 0)
        self.assertNotIn("progress", r)

    def test_r1_deploy_config_byte_identical(self):
        a, _ = docs(E61, ENTRIES, E61.merged_config(RAW))
        b, r = docs(E62, ENTRIES, E62.merged_config(deploy_cfg()))
        for name, x, y in zip(("career_board", "evo_private", "shop doc"), a, b):
            self.assertEqual(x, y, name)
        self.assertNotIn("cars_unknown", r)
        self.assertIsNone(r["crew_book"])
        self.assertIsNone(r["c2_book"])
        self.assertIsNone(E62.paused(E62.merged_config(deploy_cfg()), NOW))

    def _recompute_files(self, ec, cfg):
        tmp = tempfile.mkdtemp(prefix="b1_r1_")
        self.addCleanup(shutil.rmtree, tmp, True)
        names = ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "_SEEN")
        saved = {n: getattr(ec, n) for n in names}
        try:
            for n in ("career_journal.jsonl", "career_ledger.jsonl"):
                shutil.copyfile(os.path.join(HERE, n), os.path.join(tmp, n))
            ec.JOURNAL, ec.LEDGER, ec.CONFIG, ec.EXPORT, ec.PRIVATE, ec.LOCK = (os.path.join(tmp, n) for n in (
                "career_journal.jsonl", "career_ledger.jsonl", "career_config.json", "career_board.json",
                "evo_private.json", "career.lock"))
            ec._SEEN = None
            with open(ec.CONFIG, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            ret = _quiet(ec.recompute, None, "test", NOW)
            out = []
            for n in ("career_board.json", "evo_private.json"):
                with open(os.path.join(tmp, n), encoding="utf-8") as f:
                    doc = json.load(f)
                doc["updated"] = ""
                out.append(json.dumps(doc, ensure_ascii=False))
            return ret, out, sorted(os.listdir(tmp))
        finally:
            for n, v in saved.items():
                setattr(ec, n, v)

    def test_r1_recompute_files_and_answer(self):
        r61, f61, _ = self._recompute_files(E61, RAW)
        r62, f62, files = self._recompute_files(E62, deploy_cfg())
        self.assertEqual(f61, f62)
        self.assertNotIn("cars_unknown.json", files)
        self.assertTrue(r62)                            # exported: truthy, (result, c) as 6.1 (evo-relay exported())
        self.assertIsInstance(r62, tuple)
        self.assertEqual(len(r62), 2)
        self.assertIsInstance(E62.LAST_HEALTH, dict)
        self.assertEqual(E62.LAST_HEALTH["shared_errors"], 0)

    def test_d8f_officer_row_and_board_equal_with_roleplay_on(self):
        """6.1 r3 D8f pin: the public feed's officer row is "police bust (N stars)" with no names, in both engines."""
        prop = os.path.join(HERE, "PROPOSED_ROLEPLAY.json")
        if not (os.path.isfile(prop) and os.path.isfile(os.path.join(HERE, "eifel_world.json"))):
            self.skipTest("no roleplay fixtures")
        with open(prop, encoding="utf-8") as f:
            rp = json.load(f)["roleplay"]
        raw = dict(copy.deepcopy(RAW), roleplay=rp)
        A, B = "76561190000000101", "76561190000000102"
        t0 = E62._epoch("2026-12-20 14:00:00")
        entries = [{"sig": f"run|b1|{i}", "type": "run", "ts": E62.now_ts(t0 + i), "kind": "TIMEATTACK",
                    "aid": str(9100 + i), "sid": sid, "driver": nm, "ms": 100000 + i}
                   for i, (sid, nm) in enumerate(((A, "Officer A"), (B, "Driver B")), 1)]
        ts = E62.now_ts(t0 + 600)
        entries.append({"sig": "rp|b1|fine", "type": "rp_fine", "ts": E62.now_ts(t0 + 300), "seq": 1, "sid": B,
                        "t": t0 + 300, "cam_id": "cam_b1", "kind": "fixed", "speed": 99.0, "limit": 50, "over": 49,
                        "money": 800, "points": 2, "wanted": 2})
        entries.append({"sig": "rp|b1|bust", "type": "rp_bust", "ts": ts, "seq": 2, "sid": A, "t": t0 + 600,
                        "target": B, "target_name": "Driver B", "stars": 2, "fine": 1000, "points": 0, "officer_pay": 500})
        a, ra = docs(E61, entries, E61.merged_config(raw), t0 + 700)
        b, rb = docs(E62, entries, E62.merged_config(deploy_cfg(raw)), t0 + 700)
        self.assertEqual(a, b)
        rows = [x["what"] for x in rb["recent"]]
        self.assertTrue(any(w.startswith("police bust (") for w in rows), rows)
        self.assertNotIn("Driver B", " ".join(w for w in rows if w.startswith("police bust")))


class TestOrder(unittest.TestCase):
    def test_shuffled_entries_same_bytes_off(self):
        c = E62.merged_config(deploy_cfg())
        a, _ = docs(E62, ENTRIES, c)
        for seed in (1, 2, 3):
            ent = copy.deepcopy(ENTRIES)
            random.Random(seed).shuffle(ent)
            b, _ = docs(E62, ent, c)
            self.assertEqual(a, b, seed)

    def test_shuffled_entries_same_bytes_all_on(self):
        """Every part on (real modules): the fold is a pure function of the entries; order does not matter."""
        c = E62.merged_config(on_cfg())
        a, r = _quiet(docs, E62, ENTRIES, c)
        self.assertNotIn("degraded", r)
        self.assertIsNotNone(r["crew_book"])
        self.assertIsNotNone(r["c2_book"])
        self.assertIn("progress", r)
        self.assertEqual(sorted(set(r["mods"]) - {"evo_ring"}), sorted(E62.MOD62_NAMES))
        for seed in (4, 5):
            ent = copy.deepcopy(ENTRIES)
            random.Random(seed).shuffle(ent)
            b, _ = _quiet(docs, E62, ent, c)
            self.assertEqual(a, b, seed)

    def test_compute_reads_no_wall_clock(self):
        c = E62.merged_config(on_cfg())
        a, _ = _quiet(docs, E62, ENTRIES, c)
        with mock.patch.object(E62.time, "time", return_value=NOW + 86400 * 3):
            b, _ = _quiet(docs, E62, ENTRIES, c)
        self.assertEqual(json.loads(a[0])["drivers"], json.loads(b[0])["drivers"])
        self.assertEqual(json.loads(a[1])["players"], json.loads(b[1])["players"])


@unittest.skipIf(E61 is None, "the frozen 6.1 engine (../stage) is not there")
class TestCapsAndPublic(unittest.TestCase):
    def test_per_route_day_caps_unchanged_with_every_part_on(self):
        """D7 pick 4: the finish / personal best / record caps per route and day pay as in 6.1, every part on."""
        A, B = "76561190000000111", "76561190000000112"
        t0 = E62._epoch("2026-12-21 09:00:00")
        entries = [{"sig": "run|cap|b", "type": "run", "ts": E62.now_ts(t0), "kind": "TIMEATTACK", "aid": "9900",
                    "sid": B, "driver": "Cap B", "ms": 99250}]      # A's third run (99,000) beats it: one record
        for i in range(9):
            entries.append({"sig": f"run|cap|{i}", "type": "run", "ts": E62.now_ts(t0 + 600 * (i + 1)),
                            "kind": "TIMEATTACK", "aid": "9900", "sid": A, "driver": "Cap A", "ms": 100000 - 500 * i})
        r61 = _quiet(E61.compute, copy.deepcopy(entries), E61.merged_config(RAW), {}, NOW)
        r62 = _quiet(E62.compute, copy.deepcopy(entries), E62.merged_config(on_cfg()), {}, NOW)
        route = r61["people"][A]["history"][0]["route"]

        def rows(r):
            return [(h["at"], h["what"], h["money"], h["xp"]) for h in r["people"][A]["history"]
                    if h["route"] == route and "real" not in h]

        self.assertEqual(rows(r61), rows(r62))
        whats = [w for _a, w, _m, _x in rows(r62)]
        self.assertEqual(sum("finish" in w.split(" + ") for w in whats), 5)
        self.assertEqual(sum("personal best" in w for w in whats), 6)
        self.assertEqual(sum("route record" in w for w in whats), 1)

    def test_d8h_no_wanted_stars_in_a_new_public_block(self):
        prop = os.path.join(HERE, "PROPOSED_ROLEPLAY.json")
        if not os.path.isfile(prop):
            self.skipTest("no roleplay fixture")
        with open(prop, encoding="utf-8") as f:
            rp = json.load(f)["roleplay"]
        c = E62.merged_config(dict(on_cfg(), roleplay=rp))
        B = "76561190000000113"
        t0 = E62._epoch("2026-12-21 10:00:00")
        entries = copy.deepcopy(ENTRIES) + [
            {"sig": "run|d8h|0", "type": "run", "ts": E62.now_ts(t0), "kind": "TIMEATTACK", "aid": "9901", "sid": B,
             "driver": "Wanted B", "ms": 100000},
            {"sig": "rp|d8h|fine", "type": "rp_fine", "ts": E62.now_ts(t0 + 300), "seq": 1, "sid": B, "t": t0 + 300,
             "cam_id": "cam_d8h", "kind": "fixed", "speed": 99.0, "limit": 50, "over": 49, "money": 800, "points": 2,
             "wanted": 2}]
        r = _quiet(E62.compute, entries, c, {}, t0 + 600)
        board = E62.export_doc(r, c, "test")
        new = {k: board.get(k) for k in ("challenges", "progress")}
        new["scenes"] = [d.get("scenes") for d in board["drivers"]]
        crews = board.get("crews") or {}
        new["crews_v2"] = [x.get("v2") for x in (crews.get("list") or []) if isinstance(x, dict)]
        new["crews_extra"] = {k: crews.get(k) for k in ("cotm", "pages")}
        text = json.dumps(new, ensure_ascii=False)
        self.assertNotIn('"wanted', text)
        self.assertNotIn('"stars"', text)
        self.assertNotIn("Wanted B", json.dumps(new["scenes"], ensure_ascii=False))


class TestPay(unittest.TestCase):
    def test_real_and_src_are_keyword_only_and_money_in(self):
        import inspect
        src = inspect.getsource(E62.compute)
        self.assertIn("def pay(p, ts, what, route, money, xp, public=True, public_what=None, real=None, src=None):", src)
        c = E62.merged_config(on_cfg())
        r = _quiet(E62.compute, copy.deepcopy(ENTRIES), c, {}, NOW)
        for p in r["people"].values():
            for row in p["history"]:
                self.assertNotIn("src", row)            # src is P2's argument, never a history key
        for row in r["recent"]:
            self.assertNotIn("real", row)               # the public feed never carries the realism split


class TestLoading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="b1_mod62_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = (dict(E62._MOD62), dict(E62._MOD62_LOGGED))
        self.addCleanup(self._restore)

    def _restore(self):
        E62._MOD62.clear()
        E62._MOD62.update(self._saved[0])
        E62._MOD62_LOGGED.clear()
        E62._MOD62_LOGGED.update(self._saved[1])

    def _write(self, name, text):
        with open(os.path.join(self.tmp, name + ".py"), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def test_never_caches_a_failed_load_and_reloads_a_change(self):
        with mock.patch.object(E62, "HERE", self.tmp):
            E62._MOD62.pop("evo_cars", None)
            self.assertIsNone(_quiet(E62._mod62, "evo_cars"))            # missing
            self.assertNotIn("evo_cars", E62._MOD62)
            self._write("evo_cars", "raise ImportError('broken copy')\n")
            self.assertIsNone(_quiet(E62._mod62, "evo_cars"))            # broken
            self.assertNotIn("evo_cars", E62._MOD62)
            self._write("evo_cars", "X = 1\n")
            m = _quiet(E62._mod62, "evo_cars")                           # fixed: loads at once
            self.assertEqual(m.X, 1)
            self.assertIs(_quiet(E62._mod62, "evo_cars"), m)             # cached while unchanged
            self._write("evo_cars", "X = 22\n")                          # another size: loaded again
            self.assertEqual(_quiet(E62._mod62, "evo_cars").X, 22)
            self.assertIn("evo_cars", E62._mod62_shas())

    def test_failed_load_logged_once_per_key(self):
        with mock.patch.object(E62, "HERE", self.tmp):
            E62._MOD62_LOGGED.pop("evo_police2", None)
            buf = io.StringIO()
            with redirect_stdout(buf):
                for _ in range(3):
                    E62._mod62("evo_police2")
            self.assertEqual(buf.getvalue().count("evo_police2.py is missing"), 1)

    def test_paused_never_raises(self):
        for c in (None, {}, {"rent": "x"}, {"police2": {"changes": "x"}}, {"rent": {"start": 5}}, [1, 2], "x"):
            with mock.patch.object(E62, "config", side_effect=OSError("no config")):
                v = E62.paused(c, NOW)
            self.assertTrue(v is None or v.startswith("career paused"), v)

    def test_required_module_missing_or_raising_pauses_compute(self):
        c = E62.merged_config(deploy_cfg())
        c["rent"].update(enabled=True, start=ON_FROM)
        with mock.patch.object(E62, "HERE", self.tmp):
            E62._MOD62.pop("evo_cars", None)
            self.assertEqual(_quiet(E62.paused, c, NOW), "career paused: evo_cars")
            with self.assertRaises(RuntimeError) as cm:
                _quiet(E62.compute, copy.deepcopy(ENTRIES), c, {}, NOW)
            self.assertTrue(str(cm.exception).startswith("career paused: evo_cars"))
            self._write("evo_cars", "def rent_rules(c):\n    raise ValueError('bad row')\n")
            with self.assertRaises(RuntimeError) as cm:
                _quiet(E62.compute, copy.deepcopy(ENTRIES), c, {}, NOW)
            self.assertTrue(str(cm.exception).startswith("career paused: evo_cars"))
        # before its start nothing is required: the same broken folder is no pause
        c["rent"]["start"] = "2027-06-01 20:00:00"
        with mock.patch.object(E62, "HERE", self.tmp):
            self.assertIsNone(_quiet(E62.paused, c, NOW))

    def test_progress_needs_its_world_file(self):
        c = E62.merged_config(deploy_cfg())
        c["progress"] = {"enabled": True, "start": ON_FROM}
        for n in ("evo_progress",):
            shutil.copyfile(os.path.join(HERE, n + ".py"), os.path.join(self.tmp, n + ".py"))
        with mock.patch.object(E62, "HERE", self.tmp):
            E62._MOD62.pop("evo_progress", None)
            self.assertEqual(_quiet(E62.paused, c, NOW), "career paused: rp_world_62.json")

    def test_check_action_pause_answer_is_the_k47_text(self):
        self.assertEqual(E62.PAUSE_ANSWER,
                         "the career is paused for a moment: nothing was done, try again in a few minutes")


if __name__ == "__main__":
    unittest.main()
