"""evo_leaderboard.py (2026-12-17): a driver name the console code page lacks can no longer freeze a board
(Suzuka, 24 Oct), state is saved before anything is printed, the live log is read incrementally (offset +
carId map in state, a rotated or shrunk log is read from the top, the rest of a rotated file is finished),
a failed Discord post is retried, and a board fed by the live log does not claim "clean" laps.
Synthetic logs in a temp folder, no network. Run (from this folder): python test_evo_leaderboard_unicode.py [-v]"""
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))


def _load():
    spec = importlib.util.spec_from_file_location("evo_leaderboard_t", os.path.join(HERE, "evo_leaderboard.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A, B, C = ("7656119" + str(i).zfill(10) for i in (1, 2, 3))      # fake ids
CA, CB, CC = "aaaaaaaaaaaaaaa1-bbbbbbbbbbbbbbb1", "aaaaaaaaaaaaaaa2-bbbbbbbbbbbbbbb2", "aaaaaaaaaaaaaaa3-bbbbbbbbbbbbbbb3"
POLISH = "Śmigły Kierowca"        # 'Ś' broke the cp1252 console


def head(stamp="2026-08-22 16:27:02.132"):
    return f"[{stamp}] [others] [info] Build release 0.10.0, version 0.10.0+release.1, revision abc\r\n"


def car(cid, name, sid, n=0, stamp="2026-12-17 14:11:58.593"):
    return f"[{stamp}] [server] [info] Car [{cid}] #{n} for driver {name} [{sid}]\r\n"


def lap(cid, t, stamp):
    return f"[{stamp}] [gameplay] [info] New lap carId {cid}: {t}\r\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.lb = _load()
        self.d = tempfile.mkdtemp(prefix="evo_lb_test_")
        self.log = os.path.join(self.d, "nssm-service.log")
        self.lb.STATE = os.path.join(self.d, "state.json")
        self.lb.CONFIG = os.path.join(self.d, "config.json")
        with open(self.lb.CONFIG, "w", encoding="utf-8") as f:
            json.dump({"webhook_url": "https://example.invalid/hook", "track_filter": "Suzuka", "server_label": "Test",
                       "count_invalid_laps": True, "log_path": self.log, "result_globs": [os.path.join(self.d, "none", "*.json")]}, f)
        self.posts = []
        self.lb.post_or_update = lambda embed, state, hook: (self.posts.append(embed), "111")[1]

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def write(self, text, mode="ab"):
        with open(self.log, mode) as f:
            f.write(text.encode("utf-8"))

    def state(self):
        with open(self.lb.STATE, encoding="utf-8") as f:
            return json.load(f)

    def quiet_run(self, **kw):
        with mock.patch("sys.stdout", io.StringIO()):
            return self.lb.run(**kw)


class UnicodeTests(Base):
    def test_cp1252_console_no_longer_freezes_the_board(self):
        """the Suzuka failure: a PB print for a name with 'Ś' on a cp1252 stdout; with safe_stdio it prints '?'."""
        self.write(head() + car(CA, POLISH, A) + lap(CA, "02:05.685", "2026-12-17 14:13:17.970"), "wb")
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", io.TextIOWrapper(io.BytesIO(), encoding="cp1252")):
            self.lb.safe_stdio()
            self.lb.run()
            out.flush()
        self.assertIn(POLISH, self.state()["best"])
        self.assertEqual(self.state()["best"][POLISH]["ms"], 125685)
        self.assertIn(b"LIVE LAP PB: ?mig?y Kierowca 2:05.685", raw.getvalue())

    def test_state_is_saved_before_any_print(self):
        """even WITHOUT safe_stdio a failing print can no longer lose the scan: state.json is written first."""
        self.write(head() + car(CA, POLISH, A) + lap(CA, "02:05.685", "2026-12-17 14:13:17.970"), "wb")
        out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
        with mock.patch("sys.stdout", out):
            with self.assertRaises(UnicodeEncodeError):
                self.lb.run()
        st = self.state()
        self.assertEqual(st["best"][POLISH]["ms"], 125685)
        self.assertTrue(st["post_pending"])            # and the Discord post is still owed
        self.assertGreater(st["log_offset"], 0)


class IncrementalTests(Base):
    def test_reads_only_the_new_part_and_keeps_the_car_map(self):
        self.write(head() + car(CA, "Alpha", A) + lap(CA, "02:10.000", "2026-12-17 10:00:00.000"), "wb")
        self.quiet_run()
        st = self.state()
        self.assertEqual(st["log_offset"], os.path.getsize(self.log))
        self.assertEqual(st["log_cars"], {CA: "Alpha"})
        first = st["log_offset"]
        # the next lap comes in a later scan; its carId was learned in the first one (kept in state.json)
        self.write(lap(CA, "02:05.000", "2026-12-17 10:02:10.000"))
        reads = []
        real = self.lb._log_blocks

        def spy(f, start, budget):
            reads.append(start)
            return real(f, start, budget)
        with mock.patch.object(self.lb, "_log_blocks", spy):
            self.quiet_run()
        self.assertEqual(reads, [first])               # started where the last scan stopped, not at 0
        self.assertEqual(self.state()["best"]["Alpha"]["ms"], 125000)

    def test_partial_last_line_waits_for_its_newline(self):
        self.write(head() + car(CA, "Alpha", A), "wb")
        self.quiet_run()
        before = self.state()["log_offset"]
        self.write("[2026-12-17 10:00:00.000] [gameplay] [info] New lap carId " + CA + ": 02:0")
        self.quiet_run()
        self.assertEqual(self.state()["log_offset"], before)
        self.assertNotIn("Alpha", self.state()["best"])
        self.write("1.500\r\n")
        self.quiet_run()
        self.assertEqual(self.state()["best"]["Alpha"]["ms"], 121500)
        self.assertEqual(self.state()["log_offset"], os.path.getsize(self.log))

    def test_shrunk_log_is_read_from_the_top(self):
        self.write(head() + car(CA, "Alpha", A) + lap(CA, "02:10.000", "2026-12-17 10:00:00.000") * 3, "wb")
        self.quiet_run()
        # replaced by a new, smaller file (deleted + restarted): other first line, size below the offset
        self.write(head("2026-12-18 05:10:00.001") + car(CB, "Bravo", B) + lap(CB, "02:20.000", "2026-12-18 05:20:00.000"), "wb")
        self.assertLess(os.path.getsize(self.log), self.state()["log_offset"])
        self.quiet_run()
        self.assertEqual(self.state()["best"]["Bravo"]["ms"], 140000)
        self.assertEqual(self.state()["log_offset"], os.path.getsize(self.log))

    def test_new_file_bigger_than_the_offset_is_still_noticed(self):
        """a log replaced while the board was down can already be bigger than the old offset: the first bytes tell."""
        self.write(head() + car(CA, "Alpha", A), "wb")
        self.quiet_run()
        self.write(head("2026-12-18 05:10:00.001") + car(CB, "Bravo", B) + lap(CB, "02:20.000", "2026-12-18 05:20:00.000")
                   + "[2026-12-18 05:20:01.000] [network] [info] padding line\r\n" * 20, "wb")
        self.assertGreater(os.path.getsize(self.log), self.state()["log_offset"])
        self.quiet_run()
        self.assertEqual(self.state()["best"]["Bravo"]["ms"], 140000)

    def test_rotation_finishes_the_old_file_then_reads_the_new_one(self):
        self.write(head() + car(CA, "Alpha", A) + lap(CA, "02:10.000", "2026-12-17 10:00:00.000"), "wb")
        self.quiet_run()
        # one more lap lands in the old file, then nssm rotates it at the service start
        self.write(lap(CA, "02:01.000", "2026-12-18 05:09:00.000"))
        os.replace(self.log, os.path.join(self.d, "nssm-service-20261218T051000.123.log"))
        self.write(head("2026-12-18 05:10:00.500") + car(CB, "Bravo", B) + lap(CB, "02:20.000", "2026-12-18 05:20:00.000"), "wb")
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.lb.run()
        best = self.state()["best"]
        self.assertEqual(best["Alpha"]["ms"], 121000)      # the lap from the rotated file is not lost
        self.assertEqual(best["Bravo"]["ms"], 140000)
        self.assertIn("log rotated", buf.getvalue())

    def test_small_chunks_and_budget_catch_up_over_scans_with_the_same_result(self):
        body = head()
        for i, (cid, name, sid) in enumerate(((CA, "Alpha", A), (CB, POLISH, B), (CC, "Charlie", C))):
            body += car(cid, name, sid, i)
        for k in range(40):
            cid = (CA, CB, CC)[k % 3]
            body += lap(cid, f"02:{10 + k % 17:02d}.{k:03d}", f"2026-12-17 11:{k:02d}:00.000")
        self.write(body, "wb")
        ref = {}
        self.lb.scan_log({"log_path": self.log}, ref, set(), {}, [])        # one go, default sizes
        self.lb.LOG_CHUNK, self.lb.LOG_MAX_PER_SCAN = 97, 1000              # odd sizes: lines split across reads
        scans = 0
        while True:
            scans += 1
            self.quiet_run()
            if self.state()["log_offset"] == os.path.getsize(self.log):
                break
            self.assertLess(scans, 50)
        self.assertGreater(scans, 3)
        best = self.state()["best"]
        self.assertEqual({k: v["ms"] for k, v in best.items()}, {k: v["ms"] for k, v in ref.items()})

    def test_budget_ending_inside_a_long_line_does_not_skip_it(self):
        """the budget can end right after a big carry: that is a partial line, not junk, and must be read next scan."""
        pad = "[2026-12-17 09:00:00.000] [network] [info] " + "x" * 300 + "\r\n"
        self.write(head() + car(CA, "Alpha", A) + pad + lap(CA, "02:04.000", "2026-12-17 10:00:00.000"), "wb")
        self.lb.LOG_CHUNK = 256
        self.lb.LOG_MAX_PER_SCAN = len((head() + car(CA, "Alpha", A)).encode()) + 200    # ends inside the pad line
        for _ in range(6):
            self.quiet_run()
        self.assertEqual(self.state()["best"]["Alpha"]["ms"], 124000)

    def test_absurd_line_without_newline_is_skipped_not_stalled_on(self):
        self.lb.LOG_LINE_MAX, self.lb.LOG_CHUNK = 500, 128
        self.write(head() + car(CA, "Alpha", A) + "z" * 2000 + "\r\n" + lap(CA, "02:04.000", "2026-12-17 10:00:00.000"), "wb")
        for _ in range(3):
            self.quiet_run()
        self.assertEqual(self.state()["best"]["Alpha"]["ms"], 124000)
        self.assertEqual(self.state()["log_offset"], os.path.getsize(self.log))

    def test_nul_padding_and_bad_bytes_are_harmless(self):
        self.write(head() + car(CA, "Alpha", A), "wb")
        with open(self.log, "ab") as f:
            f.write(b"\x00\x00\x00" + b"\xff\xfe junk\r\n" + lap(CA, "02:03.000", "2026-12-17 10:00:00.000").encode())
        self.quiet_run()
        self.assertEqual(self.state()["best"]["Alpha"]["ms"], 123000)

    def test_car_map_is_capped_newest_kept(self):
        self.lb.LOG_CARS_MAX = 5
        body = head() + "".join(car(f"{i:016x}-{i:016x}", f"D{i}", A, i) for i in range(12))
        self.write(body, "wb")
        self.quiet_run()
        cars = self.state()["log_cars"]
        self.assertEqual(list(cars.values()), [f"D{i}" for i in range(7, 12)])

    def test_processed_laps_cap_keeps_the_newest(self):
        old = [f"2026-12-{d:02d} 10:00:{s:02d}.000|x|02:00.000" for d in range(1, 11) for s in range(60)]       # 600
        new = [f"2026-12-17 23:{i // 60:02d}:{i % 60:02d}.{i:03d}|y|02:00.000" for i in range(3000)]           # 3000 newest
        mid = [f"2026-12-15 12:{i // 60:02d}:{i % 60:02d}.000|z|02:00.000" for i in range(1500)]               # 1500
        st = {"processed": [], "best": {}, "message_id": "111", "processed_laps": new + old + mid}           # 5100, unsorted
        with open(self.lb.STATE, "w", encoding="utf-8") as f:
            json.dump(st, f)
        self.write(head(), "wb")
        self.quiet_run()
        kept = self.state()["processed_laps"]
        self.assertEqual(len(kept), 3000)
        self.assertTrue(all(s.startswith("2026-12-17 23:") for s in kept))

    def test_log_off_when_count_invalid_laps_is_false(self):
        with open(self.lb.CONFIG, encoding="utf-8") as f:
            c = json.load(f)
        c["count_invalid_laps"] = False
        with open(self.lb.CONFIG, "w", encoding="utf-8") as f:
            json.dump(c, f)
        self.write(head() + car(CA, "Alpha", A) + lap(CA, "02:10.000", "2026-12-17 10:00:00.000"), "wb")
        self.quiet_run()
        self.assertEqual(self.state()["best"], {})
        self.assertNotIn("log_offset", self.state())


class DiscordAndLabelTests(Base):
    def test_failed_post_is_retried_next_scan(self):
        self.write(head() + car(CA, "Alpha", A) + lap(CA, "02:10.000", "2026-12-17 10:00:00.000"), "wb")
        calls = []

        def down(embed, state, hook):
            calls.append(1)
            raise urllib.error.URLError("network down")
        self.lb.post_or_update = down
        self.quiet_run()
        self.assertTrue(self.state()["post_pending"])
        self.lb.post_or_update = lambda embed, state, hook: (self.posts.append(embed), "222")[1]
        self.quiet_run()                                   # nothing new in the log, but the post was owed
        self.assertEqual(len(self.posts), 1)
        self.assertFalse(self.state()["post_pending"])
        self.assertEqual(self.state()["message_id"], "222")
        self.quiet_run()
        self.assertEqual(len(self.posts), 1)               # and not again

    def test_refused_post_is_not_retried_every_scan(self):
        self.write(head() + car(CA, "Alpha", A) + lap(CA, "02:10.000", "2026-12-17 10:00:00.000"), "wb")
        with open(self.lb.STATE, "w", encoding="utf-8") as f:
            json.dump({"processed": [], "best": {}, "message_id": "111"}, f)

        def refused(embed, state, hook):
            raise urllib.error.HTTPError(hook, 401, "Unauthorized", {}, io.BytesIO(b"{}"))
        self.lb.post_or_update = refused
        self.quiet_run()
        self.assertFalse(self.state()["post_pending"])

    def test_live_log_board_says_cuts_not_checked(self):
        c = {"top_n": 15, "server_label": "Suzuka", "track_filter": "Suzuka", "count_invalid_laps": True}
        best = {"Alpha": {"ms": 125000, "car": ""}}
        self.assertIn("cuts not checked", self.lb.build_embed(best, c)["footer"]["text"])
        self.assertNotIn("clean", self.lb.build_embed(best, c)["footer"]["text"])
        self.assertNotIn("clean", self.lb.build_embed({}, c)["description"])
        c["count_invalid_laps"] = False
        self.assertIn("best clean lap", self.lb.build_embed(best, c)["footer"]["text"])

    def test_first_post_after_the_update_carries_the_whole_board(self):
        self.write(head() + car(CA, POLISH, A) + car(CB, "Bravo", B, 1)
                   + lap(CA, "02:05.685", "2026-12-17 14:13:17.970") + lap(CB, "02:13.011", "2026-12-17 14:13:27.164"), "wb")
        with open(self.lb.STATE, "w", encoding="utf-8") as f:       # a pre-update state: no log keys yet
            json.dump({"processed": [], "best": {"Old": {"ms": 130000, "car": "", "ts": 1}}, "message_id": "111",
                       "processed_laps": []}, f)
        self.quiet_run()
        self.assertEqual(len(self.posts), 1)
        self.assertIn(POLISH, self.posts[0]["description"])
        self.assertEqual(sorted(self.state()["best"]), sorted(["Old", POLISH, "Bravo"]))


if __name__ == "__main__":
    unittest.main()
