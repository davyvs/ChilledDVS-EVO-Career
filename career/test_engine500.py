"""The fast engine (2026-12-21): the same answers as the engine before it, byte for byte, with and without
checkpoints (evo_ckpt.py). The old engine comes out of git into a temp folder; without git those tests are skipped.

python run_test.py test_engine500"""
import importlib.util
import io
import json
import os
import random
import re
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import evo_actions as A
import evo_batch
import evo_career as E
import evo_ckpt as K
import synth500 as S

HERE = os.path.dirname(os.path.abspath(__file__))
OLD = "98d12a7"                         # the last engine before this change
FIX = os.path.join(HERE, "fixtures_20261216")


def old_engine(folder):
    try:
        r = subprocess.run(["git", "-C", HERE, "archive", OLD], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return None
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        t.extractall(folder, [m for m in t.getmembers() if m.isfile() and "/" not in m.name
                              and m.name.endswith((".py", ".json"))])
    path = os.path.join(folder, "evo_career.py")
    if not os.path.isfile(path):
        return None
    s = importlib.util.spec_from_file_location("evo_career_old500", path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def docs(eng, r, c):
    """Everything that leaves the engine, as the bytes that are written."""
    out = [eng.export_doc(r, c, "x"), eng.private_doc(r, c), eng.shop_doc_ext(c, r),
           {k: r.get(k) for k in ("skipped", "next_clock", "max_seq", "max_ledger_ts", "c2_health", "pg_health", "shared_errors")}]
    return [re.sub(r'"updated": "[^"]*"', "", json.dumps(d, ensure_ascii=False)) for d in out]


def entries_in(v):
    """Every journal or ledger entry anywhere in a fixture document."""
    if isinstance(v, dict) and all(isinstance(v.get(k), str) for k in ("type", "ts", "sid")):
        return [v]
    return [e for x in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else ()) for e in entries_in(x)]


def lines(rows):
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows).encode("utf-8")


class Base(unittest.TestCase):
    maxDiff = None

    def same(self, a, b, msg=""):
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                k = next((k for k in range(min(len(x), len(y))) if x[k] != y[k]), min(len(x), len(y)))
                self.fail(f"{msg}: document {i} differs at {k}: {x[max(0, k - 150):k + 80]} <> {y[max(0, k - 150):k + 80]}")


class TestParity(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="engine500_")
        cls.old = old_engine(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        if self.old is None:
            self.skipTest("the old engine is not in this git")

    def both(self, entries, raw, now, msg):
        c1, c2 = self.old.merged_config(raw), E.merged_config(raw)
        a = docs(self.old, self.old.compute(entries, c1, {}, now), c1)
        self.same(a, docs(E, E.compute(entries, c2, {}, now), c2), msg)
        self.assertEqual(self.old.learn_route_points(entries), E.learn_route_points(entries))

    def test_fixture_career(self):
        raw = json.load(open(os.path.join(FIX, "career_config.json"), encoding="utf-8"))
        rows = E.read_jsonl(os.path.join(FIX, "career_journal.jsonl")) + E.read_jsonl(os.path.join(FIX, "career_ledger.jsonl"))
        self.assertEqual(len(rows), 6)
        last = max(E._epoch(e["ts"]) for e in rows if E._epoch(e.get("ts")))
        for now in (last + 60, last + 5 * 86400):
            self.both(rows, raw, now, "fixture")
            self.both(rows, S.config_on(), now, "fixture, every part on")

    def test_fixture_parts(self):
        for part in ("challenges", "police2", "progress"):     # (the crews examples carry no ts and sid)
            with open(os.path.join(HERE, "fixtures62", part + "_entries.json"), encoding="utf-8") as f:
                doc = json.load(f)
            rows = entries_in(doc)
            self.assertTrue(rows, part)
            last = max(E._epoch(e.get("ts")) for e in rows)
            for now in (last + 60, last + 3 * 86400):
                self.both(rows, S.config_on(), now, part)

    def test_random_play(self):
        for seed, n, days, kw in ((11, 12, 8, {"chaos": .05, "late": .1}), (12, 30, 4, {"clicks": 4})):
            rows = S.play(n, days, seed, **kw)
            j, l = S.files(rows)
            for raw in (S.config_on(), {}):
                self.both(j + l, raw, rows[-1][0] + 100, f"seed {seed}")


class Folder(Base):
    """A career folder of its own, every part on, checkpoints from the first line."""
    LV = [[3 * 3600, 1], [30 * 3600, 300], [4 * 86400, 600]]

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="engine500_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        p = patch.multiple(E, JOURNAL=os.path.join(self.dir, "j.jsonl"), LEDGER=os.path.join(self.dir, "l.jsonl"),
                           EXPORT=os.path.join(self.dir, "career_board.json"))
        p.start()
        self.addCleanup(p.stop)
        self.raw = S.config_on()
        self.raw["engine"] = {"min_entries": 0, "levels": self.LV}
        self.forget()

    def forget(self):
        """As a new process would find it."""
        k = E._ckpt_mod()
        k._FILES.clear()
        k._MEM.clear()

    def add(self, rows):
        for p, f in ((E.JOURNAL, "journal"), (E.LEDGER, "ledger")):
            with open(p, "ab") as h:
                h.write(lines([e for _t, w, e in rows if w == f]))

    def drive(self, sid, t, secs=600):
        ts, end = S.stamp(t), S.stamp(t + secs)
        return (t, "journal", {"sig": f"act|{sid}|{ts}|1", "type": "activity", "ts": ts, "end": end, "sid": sid,
                               "driver": "Driver", "kind": "RACE", "aid": "1", "seen": end})

    def run_both(self, now, msg="", raw=None, c2=None):
        """The compute with checkpoints equals a full fold of the same lines. -> LAST_CKPT."""
        c = E.merged_config(raw or self.raw)
        got = docs(E, E.compute(E.all_entries(), c, {}, now), c)
        info = dict(E.LAST_CKPT)
        full = E.compute.__wrapped__(list(E.all_entries()), c, {}, now)
        self.same(docs(E, full, c), got, f"{msg} {info}")
        self.assertEqual(info.get("error"), "", msg)
        return info


class TestCheckpoint(Folder):
    def grow(self, seed, n=10, days=7, cold=.3, **kw):
        rows, rnd, i, used, folded = S.play(n, days, seed, **kw), random.Random(seed), 0, 0, []
        steps = 0
        while i < len(rows):
            k = i + rnd.choice((1, 3, 40, 150, 300)) if i else len(rows) // 3
            self.add(rows[i:k])
            i = min(k, len(rows))
            if rnd.random() < cold:
                self.forget()
            info = self.run_both(rows[i - 1][0] + rnd.choice((1, 60, 4000)), f"seed {seed} line {i}")
            steps += 1
            used += info["level"] is not None
            folded.append(info["folded"] / i)
        return steps, used, folded

    def test_growing_files(self):
        steps, used, _f = self.grow(21, chaos=0, late=0)
        self.assertGreater(used, steps * .8)
        self.grow(22, chaos=.03, late=.05)
        self.grow(23, n=8, days=9, clicks=5)


    def start(self, seed=31, n=10, days=6):
        rows = S.play(n, days, seed, chaos=0, late=0)
        self.add(rows)
        now = rows[-1][0] + 60
        self.assertEqual(self.run_both(now)["level"], None)
        self.assertEqual(self.run_both(now)["level"], 0)
        return rows, now

    def test_config_names_and_modules(self):
        rows, now = self.start()
        c = E.merged_config(self.raw)
        raw = dict(self.raw, race_win={"money": 77, "xp": 7})
        self.assertIsNone(self.run_both(now, raw=raw)["level"])         # another price: everything again
        self.assertEqual(self.run_both(now, raw=raw)["level"], 0)
        self.assertEqual(self.run_both(now)["level"], 0)                # the set of the config before is still there
        E.compute(E.all_entries(), c, {"9000000000": "New name"}, now)
        self.assertIsNone(E.LAST_CKPT["level"])
        self.assertLessEqual(len({n.split("_")[2] for n in os.listdir(os.path.join(self.dir, "career_ckpt"))}), 2)
        with patch.object(E, "HERE", self.dir):                         # other module files, no module at all
            for n in os.listdir(HERE):
                if n.endswith((".py", ".json")) and n.startswith(("evo_", "rp_", "eifel_")):
                    shutil.copy(os.path.join(HERE, n), self.dir)        # (copy: a new time)
            E.compute(E.all_entries(), c, {}, now)
            self.assertIsNone(E.LAST_CKPT["level"])
        off = dict(self.raw, engine={"checkpoints": False, "min_entries": 0})
        E.compute(E.all_entries(), E.merged_config(off), {}, now)
        self.assertEqual(E.LAST_CKPT, {})

    def test_an_edited_old_line(self):
        rows, now = self.start()
        for path in (E.JOURNAL, E.LEDGER):
            with open(path, "rb") as f:
                data = f.read()
            i = data.index(b'"ms": 1') if path == E.JOURNAL else data.index(b'"pay": ') + 7
            for bad in (data[:i] + b"9" + data[i + 1:] if path == E.LEDGER else data[:i] + b'"ms": 2' + data[i + 7:],
                        data[data.index(b"\n") + 1:], data[:len(data) // 2].rsplit(b"\n", 1)[0] + b"\n"):
                st = os.stat(path)
                with open(path, "wb") as f:
                    f.write(bad)
                os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
                for cold in (False, True):
                    if cold:
                        self.forget()
                        shutil.rmtree(os.path.join(self.dir, "career_ckpt"))
                        with open(path, "wb") as f:                    # checkpoints of the good file, then the bad one
                            f.write(data)
                        self.run_both(now)
                        with open(path, "wb") as f:
                            f.write(bad)
                        self.forget()
                    self.assertIsNone(self.run_both(now, f"{path} cold={cold}")["level"])
                with open(path, "wb") as f:
                    f.write(data)
                self.forget()
                self.run_both(now)

    def test_damaged_checkpoints(self):
        rows, now = self.start()
        d = os.path.join(self.dir, "career_ckpt")
        for how in (lambda b: b[:-5], lambda b: b[:len(b) // 2] + bytes([b[len(b) // 2] ^ 1]) + b[len(b) // 2 + 1:],
                    lambda b: b"", lambda b: b"x" * len(b)):
            for n in os.listdir(d):
                with open(os.path.join(d, n), "rb") as f:
                    b = f.read()
                with open(os.path.join(d, n), "wb") as f:
                    f.write(how(b))
            self.forget()
            c = E.merged_config(self.raw)
            got = docs(E, E.compute(E.all_entries(), c, {}, now), c)
            self.assertIsNone(E.LAST_CKPT["level"])
            self.same(docs(E, E.compute.__wrapped__(list(E.all_entries()), c, {}, now), c), got)
            self.assertEqual(self.run_both(now)["level"], 0)            # the bad files are gone: fast again
            shutil.rmtree(d, True)
            self.forget()
            self.run_both(now)
        with self.assertRaises(Exception):
            K.loads(b"cos\nsystem\n(S'echo'\ntR.")

    def test_a_checkpoint_that_fails_in_the_fold(self):
        rows, now = self.start()
        c, log = E.merged_config(self.raw), E.all_entries()
        k = E._ckpt_mod()
        with patch.object(k.Run, "seen_sigs", side_effect=RuntimeError("no")):
            got = docs(E, E.compute(log, c, {}, now), c)
        self.assertIn("RuntimeError", E.LAST_CKPT["error"])
        self.same(docs(E, E.compute.__wrapped__(list(log), c, {}, now), c), got)
        self.assertIsNone(self.run_both(now)["level"])                  # thrown away, made again ...
        self.assertEqual(self.run_both(now)["level"], 0)                # ... and used again
        with patch.object(k.os, "replace", side_effect=PermissionError("in use")):
            shutil.rmtree(os.path.join(self.dir, "career_ckpt"))
            self.forget()
            E.compute(E.all_entries(), c, {}, now)
        self.assertEqual(os.listdir(os.path.join(self.dir, "career_ckpt")), [])     # no half files left

    def test_state_nobody_registered(self):
        """A merged feature with its own state in compute(): no checkpoint until it is in state_get() and CKPT_NAMES.
        If the first line fails after a merge: put the new state into state_get() / state_set(), then the name in."""
        self.assertEqual(E._ckpt_new_names(), [])
        rows, now = self.start()
        c = E.merged_config(self.raw)
        with patch.object(E, "CKPT_NAMES", E.CKPT_NAMES - {"wlogs"}):
            got = docs(E, E.compute(E.all_entries(), c, {}, now), c)
            self.assertIsNone(E.LAST_CKPT["level"])
            self.assertIn("wlogs", E.LAST_CKPT["error"])
        self.same(docs(E, E.compute.__wrapped__(list(E.all_entries()), c, {}, now), c), got)
        with patch.object(E, "CKPT_FOLD_KEYS", E.CKPT_FOLD_KEYS - {"spots"}):
            shutil.rmtree(os.path.join(self.dir, "career_ckpt"))
            self.forget()
            E.compute(E.all_entries(), c, {}, now)
            self.assertEqual(E.LAST_CKPT["saved"], [])

    def test_lines_that_look_back(self):
        """A late line, a car_use and an EVO event that explain an old pay or fine, a torn last line."""
        rows, now = self.start()
        level = lambda msg: self.run_both(now, msg)["level"]            # noqa: E731
        job = next(e for _t, _w, e in reversed(rows[:-400]) if e["type"] == "rp_job")
        t = job["t_end"]
        use = {"sig": "late|use", "ts": S.stamp(now - 5), "seq": 1, "sid": job["sid"], "t": now - 5, "type": "car_use",
               "pieces": [{"car": "Unknown Kit Car", "from": int(t) - 30, "to": int(t) + 30, "mv": 50, "id": "", "km": 1.0,
                           "duty": 0, "rules": True, "sq": [], "sil": 0, "unc": []}]}
        self.add([(now, "ledger", use)])
        self.assertNotEqual(level("car_use over an old pay"), 0)
        self.assertEqual(level("again"), 0)
        self.add([(now, "ledger", dict(use, sig="new|use", pieces=[dict(use["pieces"][0], **{"from": int(now) - 60, "to": int(now) - 6})]))])
        self.assertEqual(level("car_use of now"), 0)
        self.add([(now, "ledger", dict(use))])                          # the same sig again
        level("a doubled line")
        self.add([self.drive(job["sid"], t - 3600)])
        self.assertNotEqual(level("a late event"), 0)
        with open(E.LEDGER, "ab") as f:
            f.write(b'{"sig": "torn')
        level("torn")
        with open(E.LEDGER, "ab") as f:
            f.write(b'", "ts": "2026-11-20 10:00:00"}\n\x00\x00[1]\nnot json\n')
        level("whole again, and damaged lines")
        self.assertEqual(E.SKIPPED[E.LEDGER], 2)

    def test_one_more_entry(self):
        """apply_action: compute(entries), then compute(entries + [the new one]) from the same checkpoint."""
        rows, now = self.start()
        c, log = E.merged_config(self.raw), E.all_entries()
        e = {"sig": "web|new", "ts": S.stamp(now), "seq": 9, "sid": rows[0][2]["sid"], "t": now, "type": "admin_money", "money": 55,
             "note": "test"}
        r = E.compute(log + [e], c, {}, now)
        self.assertEqual((E.LAST_CKPT["level"], E.LAST_CKPT["saved"]), (0, []))
        self.same(docs(E, E.compute.__wrapped__(list(log) + [e], c, {}, now), c), docs(E, r, c))
        self.assertEqual(len(E.all_entries()), len(log))

    def test_check_by_hand(self):
        rows, now = self.start()
        with patch.object(E, "config", lambda: E.merged_config(self.raw)):
            ok, text = K.check(E, {}, now)
            self.assertTrue(ok and text.startswith("same"), text)
            with patch.object(E, "export_doc", side_effect=[{"a": 1}, {"a": 2}]):
                self.assertFalse(K.check(E, {}, now)[0])
        self.assertIsNone(E.LAST_CKPT.get("level"))
        self.assertEqual(E.compute(E.all_entries(), E.merged_config(self.raw), {}, now)["skipped"], 0)
        self.assertEqual(E.LAST_CKPT, {})                               # BAD: no checkpoint is used


class TestBatch(Folder):
    """evo_batch: a relay round writes the same ledger with one compute as with one compute per item."""

    def round(self, rows, now, batched, items):
        for p in (E.JOURNAL, E.LEDGER):
            if os.path.exists(p):
                os.remove(p)
        self.add(rows)
        evo_batch._LAST.clear()
        ns, computes, real, out = iter(range(10**18, 10**19)), [], E.compute, []

        def compute(*a, **k):
            computes.append(1)
            return real(*a, **k)
        with patch.object(A, "evo_batch", evo_batch if batched else None), patch.object(E, "compute", compute), \
                patch.object(E, "config", lambda: E.merged_config(self.raw)), patch.object(E, "rp_on_nords", lambda *a: None), \
                patch.object(E, "LOCK", os.path.join(self.dir, "l.lock")), patch.object(E.time, "time_ns", lambda: next(ns)), \
                patch.object(E, "CONFIG", os.path.join(self.dir, "c.json")):
            for i, (sid, op, payload) in enumerate(items):
                try:
                    out.append(A.apply_once(E, sid, op, dict(payload), names={}, ref=f"box|{i}|1", now=now + i, export=False))
                except ValueError as ex:
                    out.append("no: " + str(ex))
        with open(E.LEDGER, "rb") as f:
            return out, f.read(), len(computes)

    def test_round(self):
        rows = S.play(12, 5, 41, chaos=0, late=0)
        now = rows[-1][0] + 60
        r = E.compute([e for _t, _w, e in rows], E.merged_config(self.raw), {}, now)
        sids = [s for s, p in r["people"].items() if p["name_ts"]][:8]
        self.assertGreater(len(sids), 5)
        cells = S._shop()[2]
        items = []
        for i, s in enumerate(sids):
            use = {"car": "Unknown Kit Car", "from": int(now) - 90, "to": int(now) - 5, "mv": 50, "id": "", "km": 1.0, "duty": 0,
                   "rules": True, "sq": [], "sil": 0, "unc": []}
            items += [(s, "rp_cells", {"cells": cells[i * 40:i * 40 + 900]}), (s, "rp_cars", {"cars": ["Kit %d" % i]}),
                      (s, "rp_tp", {"tps": [[now - 9, 0.0, 0.0, now - 8, 5.0, 5.0]]}), (s, "rp_car_use", {"pieces": [use]}),
                      ("pk:" + A.private_key(s), "rp_cars", {"cars": ["Kit %d" % i]})]      # again: nothing new now
            if i == 3:
                items += [(s, "plate", {"text": "AB 1"}), (s, "rp_cells", {"cells": cells[5000:5010]})]
        items.append(("76561190000000001", "rp_cells", {"cells": cells[:5]}))
        one, many = self.round(rows, now, False, items), self.round(rows, now, True, items)
        self.assertEqual(one[0], many[0])
        self.assertEqual(one[1], many[1])
        self.assertGreater(sum(not x.startswith("no: ") for x in one[0]), 20, one[0])
        self.assertEqual(one[2], len(items))
        self.assertLess(many[2], len(items) // 3)

    def test_a_stand_in_engine_finds_its_own_lines(self):
        """An engine stand-in that keeps the lines back (many items under one lock) shows each item its own old lines:
        a ref that was applied before is answered, not applied again."""
        rows = S.play(6, 3, 43, chaos=0, late=0)
        now, sid = rows[-1][0] + 60, S.sid_of(0)
        self.assertTrue(evo_batch.serves(E))
        old = {"ref": "box|7|1", "msg": "before"}
        result, wrote, look = E.compute([e for _t, _w, e in rows], E.merged_config(self.raw), {}, now), [], []

        class Fold:
            LEDGER, _SEEN = E.LEDGER, None
            locked = staticmethod(E.contextlib.nullcontext)
            all_entries = staticmethod(lambda: look[0])
            config = staticmethod(lambda: E.merged_config(self.raw))
            compute = staticmethod(lambda *a: result)
            check_action = staticmethod(E.check_action)
            append_jsonl = staticmethod(lambda path, rows: wrote.extend(rows))
            recompute = staticmethod(lambda *a: None)
            JOURNAL, CONFIG = E.JOURNAL, os.path.join(self.dir, "c.json")
        evo_batch._LAST.clear()
        tps = {"tps": [[now - 9, 0.0, 0.0, now - 8, 5.0, 5.0]]}
        look[:] = [[]]
        A.apply_once(Fold, sid, "rp_tp", dict(tps), names={}, ref="box|6|1", now=now, export=False)
        look[:] = [[old]]
        self.assertEqual(A.apply_once(Fold, S.sid_of(1), "rp_tp", dict(tps), names={}, ref="box|7|1", now=now, export=False),
                         "before")
        self.assertEqual(len(wrote), 1)

    def test_somebody_else_wrote(self):
        rows = S.play(6, 3, 42, chaos=0, late=0)
        now = rows[-1][0] + 60
        self.add(rows)
        with patch.object(E, "CONFIG", os.path.join(self.dir, "c.json")):
            evo_batch.keep(E, "rp_tp", [], {"max_ledger_ts": "", "max_seq": 0}, {"a": "b"}, now, evo_batch.marks(E))
            self.assertIsNotNone(evo_batch.entries(E, {"a": "b"}, now))
            self.assertIsNone(evo_batch.result("x", "plate"))
            self.assertIsNotNone(evo_batch.result("x", "rp_tp"))
            for change in (lambda: self.add([self.drive(S.sid_of(0), now)]), lambda: open(E.CONFIG, "w").close()):
                evo_batch.keep(E, "rp_tp", [], {"max_ledger_ts": "", "max_seq": 0}, {}, now, evo_batch.marks(E))
                self.assertIsNotNone(evo_batch.entries(E, {}, now))
                change()
                self.assertIsNone(evo_batch.entries(E, {}, now))
            evo_batch.keep(E, "rp_tp", [], {"max_ledger_ts": "", "max_seq": 0}, {}, now, evo_batch.marks(E))
            self.assertIsNone(evo_batch.entries(E, {"new": "name"}, now))
            evo_batch.keep(E, "rp_tp", [], {"max_ledger_ts": "", "max_seq": 0}, {}, now, evo_batch.marks(E))
            self.assertIsNone(evo_batch.entries(E, {}, now + 86400))


if __name__ == "__main__":
    unittest.main()
