"""Tests for freeroam_board.py races + launch (2026-12-15). Run: python test_freeroam_races.py [-v]
Log lines are copied from the real 0.10 Nords log format (ids and names made up)."""
import importlib.util
import json
import os
import tempfile
import unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "freeroam_board.py")  # stage copy (2026-12-16)
spec = importlib.util.spec_from_file_location("freeroam_board", SRC)
fb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fb)

RACE = "11103879873535265581"
TA = "18335403421119708122"
CFG = {"activity_names": {}, "server_label": "test", "top_n": 10}


class Log:
    """Builds log lines with a running clock (seconds from 2026-12-20 20:00:00)."""

    def __init__(self):
        self.t = 0.0
        self.lines = []

    def at(self, t):
        self.t = t
        return self

    def ts(self):
        s = int(self.t)
        ms = int(round((self.t - s) * 1000))
        return f"2026-12-20 {20 + s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}.{ms:03d}"

    def add(self, cat, text):
        self.lines.append(f"[{self.ts()}] [{cat}] [info] {text}")
        return self

    def join(self, conn, car, name, sid="76561190000000001"):
        self.add("server", f"[C:{conn}|G:0] [ServerVehicleSystem][{car}] Creating Car ({name}\t{sid})")
        return self.add("server", f"Car [{car}] #0 for driver {name} [{sid}]")

    def cmd(self, conn, grp, cmd, kind, lobby, aid):
        return self.add("server", f"[C:{conn}|G:{grp}] [FreeRoamRemote][FreeRoamActivityCommand_{cmd}:FreeRoamActivity_{kind}]"
                                  f"[Lobby: {lobby:>8} Activity:  {aid}]")

    def group(self, conn, old, new, car):
        self.add("server", f"[C:{conn}|G:{old}] [FreeRoamRemote] setConnectionGroup: new group: {new}")
        return self.add("server", f"[C:{conn}|G:{old}] [ServerVehicleSystem][{car}] setCarConnectionGroupId {new}")

    def stage(self, conn, grp, old, new):
        return self.add("server", f"[C:{conn}|G:{grp}] [FreeRoamRemote] Participant stage ParticipantStage_{old} -> ParticipantStage_{new}")

    def split(self, car, ms, idx):
        return self.add("gameplay", f"[TimelineMessage] Split completed for car {car}: ({ms} ms, splitindex {idx}) lap:0")

    def lap(self, car, txt):
        return self.add("gameplay", f"New lap carId {car}: {txt}")

    def gone(self, conn):
        return self.add("server", f"Client {conn} closed the connection")

    def noise(self):
        return self.add("traffic", "Viewer 72 joined: spawn boost for 20s")


def events(log):
    tr = fb.Tracker()
    for line in log.lines:
        tr.feed(line)
    return tr.take(), tr


def two_player_race(finish_b=True, b_exits_at=None, joiner_cmd=True):
    """A owns the race, B joins; lights out at t=30; A finishes in 1:00.000, B 1.234 s later (or B leaves)."""
    L = Log()
    L.join(11, "aaaa-1111", "Alice").join(12, "bbbb-2222", "Bob")
    L.at(10).cmd(11, 0, "CREATE", "RACE", 0, RACE).stage(11, 0, "NONE", "LOBBY")
    if joiner_cmd:
        L.at(14).cmd(12, 0, "JOIN", "RACE", 37, RACE).stage(12, 0, "NONE", "LOBBY")
    L.at(15).cmd(11, 0, "START", "RACE", 37, RACE)
    L.at(20).stage(11, 0, "LOBBY", "ACTIVE").group(11, 0, 37, "aaaa-1111")
    L.at(20.1).stage(12, 0, "LOBBY", "ACTIVE").group(12, 0, 37, "bbbb-2222")
    L.at(30).split("aaaa-1111", 3393871, 0).split("bbbb-2222", 3393875, 0).noise()
    L.at(41).split("aaaa-1111", 11000, 1)
    L.at(41.5).split("bbbb-2222", 11500, 1)
    L.at(70).split("aaaa-1111", 29000, 2)
    if b_exits_at is not None:
        L.at(b_exits_at).cmd(12, 37, "EXIT", "RACE", 37, RACE).group(12, 37, 0, "bbbb-2222")
    else:
        L.at(70.2).split("bbbb-2222", 28734, 2)
    L.at(90).split("aaaa-1111", 20000, 3).add("gameplay", "On Split end with all splits, id 3, 1").lap("aaaa-1111", "01:00.000")
    L.stage(11, 37, "ACTIVE", "RESULTS")
    if b_exits_at is None:
        L.at(91.234).split("bbbb-2222", 21000, 3)
        if finish_b:
            L.lap("bbbb-2222", "01:01.234")
        L.stage(12, 37, "ACTIVE", "RESULTS")
    L.at(100).cmd(11, 37, "EXIT", "RACE", 37, RACE).group(11, 37, 0, "aaaa-1111")
    if b_exits_at is None:
        L.at(101).cmd(12, 37, "EXIT", "RACE", 37, RACE).group(12, 37, 0, "bbbb-2222")
    return L


class TrackerTest(unittest.TestCase):
    def test_time_attack_launch_and_run(self):
        L = Log()
        L.join(5, "cccc-3333", "Carla")
        L.at(1).cmd(5, 0, "START", "TIMEATTACK", 0, TA).stage(5, 0, "NONE", "ACTIVE").group(5, 0, 2, "cccc-3333")
        L.at(9).split("cccc-3333", 3136255, 0)
        L.at(20.264).split("cccc-3333", 11264, 1)
        L.at(39).split("cccc-3333", 18936, 2)
        L.at(45).cmd(5, 2, "RESTART", "TIMEATTACK", 0, TA)              # restart: a new lights out
        L.at(53).split("cccc-3333", 60921, 0)
        L.at(63.5).split("cccc-3333", 10500, 1)
        L.at(80).split("cccc-3333", 16000, 2).lap("cccc-3333", "00:26.500").stage(5, 2, "ACTIVE", "RESULTS")
        ev, tr = events(L)
        launches = [e for e in ev if e["type"] == "launch"]
        runs = [e for e in ev if e["type"] == "run"]
        self.assertEqual([e["ms"] for e in launches], [11264, 10500])
        self.assertEqual({(e["kind"], e["aid"], e["driver"]) for e in launches}, {("TIMEATTACK", TA, "Carla")})
        self.assertEqual([(r["driver"], r["ms"], r["aid"]) for r in runs], [("Carla", 26500, TA)])
        self.assertEqual(runs[0]["sig"], f"{L.lines[-2][1:24]}|cccc-3333|00:26.500")   # same signature as the old script
        self.assertFalse([e for e in ev if e["type"] == "race"])
        self.assertEqual(tr.races, {})

    def test_split_without_seen_start_is_not_a_launch(self):
        L = Log()
        L.join(5, "cccc-3333", "Carla")
        L.at(1).cmd(5, 0, "START", "TIMEATTACK", 0, TA).group(5, 0, 2, "cccc-3333")
        L.at(20).split("cccc-3333", 11264, 1)                          # log picked up mid-run
        ev, _ = events(L)
        self.assertEqual(ev, [])

    def test_free_drive_splits_ignored(self):
        L = Log()
        L.join(5, "cccc-3333", "Carla")
        L.at(1).cmd(5, 0, "START", "GARAGE", 0, "123").group(5, 0, 3, "cccc-3333")
        L.at(2).split("cccc-3333", 0, 0).at(9).split("cccc-3333", 5000, 1)
        ev, _ = events(L)
        self.assertEqual(ev, [])

    def test_two_player_race(self):
        ev, tr = events(two_player_race())
        races = [e for e in ev if e["type"] == "race"]
        self.assertEqual(len(races), 1)
        r = races[0]
        self.assertEqual([(p["driver"], p["pos"], p["ms"], p["status"]) for p in r["players"]],
                         [("Alice", 1, 60000, "finished"), ("Bob", 2, 61234, "finished")])
        self.assertEqual(r["margin"], 1234)
        self.assertEqual(r["aid"], RACE)
        self.assertEqual(r["ts"], "2026-12-20 20:01:31")                 # when the last one finished
        self.assertEqual(sorted(e["ms"] for e in ev if e["type"] == "launch"), [11000, 11500])
        self.assertEqual(tr.races, {})
        self.assertEqual(tr.group_race, {})

    def test_finish_without_new_lap_uses_results_stage(self):
        ev, _ = events(two_player_race(finish_b=False))
        r = [e for e in ev if e["type"] == "race"][0]
        self.assertEqual([(p["driver"], p["ms"]) for p in r["players"]], [("Alice", 60000), ("Bob", 61234)])

    def test_leaver_is_dnf(self):
        ev, _ = events(two_player_race(b_exits_at=60))
        r = [e for e in ev if e["type"] == "race"][0]
        self.assertEqual([(p["driver"], p["pos"], p["status"], p["splits"]) for p in r["players"]],
                         [("Alice", 1, "finished", 3), ("Bob", 2, "dnf", 1)])
        self.assertIsNone(r["margin"])

    def test_disconnect_is_dnf(self):
        L = two_player_race(b_exits_at=None)
        cut = next(i for i, x in enumerate(L.lines) if "28734 ms" in x)
        L.lines = L.lines[:cut] + [L.lines[cut].split("]")[0] + "] [server] [info] Client 12 closed the connection"] + \
            [x for x in L.lines[cut + 1:] if "bbbb-2222" not in x and "C:12|" not in x]
        ev, _ = events(L)
        r = [e for e in ev if e["type"] == "race"][0]
        self.assertEqual([(p["driver"], p["status"]) for p in r["players"]], [("Alice", "finished"), ("Bob", "dnf")])

    def test_joiner_without_command_line_is_adopted(self):
        ev, _ = events(two_player_race(joiner_cmd=False))
        r = [e for e in ev if e["type"] == "race"][0]
        self.assertEqual([p["driver"] for p in r["players"]], ["Alice", "Bob"])

    def test_solo_race_is_no_result_but_counts_launch_and_run(self):
        L = Log()
        L.join(11, "aaaa-1111", "Alice")
        L.at(10).cmd(11, 0, "CREATE", "RACE", 0, RACE).at(15).cmd(11, 0, "START", "RACE", 37, RACE)
        L.at(20).group(11, 0, 37, "aaaa-1111").at(30).split("aaaa-1111", 3393871, 0).at(44).split("aaaa-1111", 14039, 1)
        L.at(90).lap("aaaa-1111", "01:00.000").stage(11, 37, "ACTIVE", "RESULTS")
        L.at(95).cmd(11, 37, "EXIT", "RACE", 37, RACE).group(11, 37, 0, "aaaa-1111")
        msgs = []
        tr = fb.Tracker(log=msgs.append)
        for line in L.lines:
            tr.feed(line)
        ev = tr.take()
        self.assertEqual([e["type"] for e in ev if e["type"] != "activity"], ["launch", "run"])
        self.assertEqual(ev[0]["ms"], 14039)
        self.assertTrue(any("without a result: 1 started" in m for m in msgs), msgs)

    def test_nobody_finished_no_result(self):
        L = two_player_race(b_exits_at=60)
        L.lines = [x for x in L.lines if "New lap" not in x and "RESULTS" not in x]
        ev, _ = events(L)
        self.assertFalse([e for e in ev if e["type"] == "race"])

    def test_idle_race_expires(self):
        L = two_player_race()
        L.lines = [x for x in L.lines if "EXIT" not in x and "New lap carId bbbb" not in x and "C:12|G:37] [FreeRoamRemote] Participant" not in x]
        L.join(13, "dddd-4444", "Dave").at(90 + fb.RACE_IDLE_S + 5).cmd(13, 0, "START", "TIMEATTACK", 0, TA)
        ev, tr = events(L)
        r = [e for e in ev if e["type"] == "race"]
        self.assertEqual(len(r), 1)
        self.assertEqual([(p["driver"], p["status"]) for p in r[0]["players"]], [("Alice", "finished"), ("Bob", "dnf")])
        self.assertEqual(tr.races, {})

    def test_server_restart_resets(self):
        L = two_player_race()
        cut = next(i for i, x in enumerate(L.lines) if "29000 ms" in x)
        L.lines = L.lines[:cut] + ["[2026-12-20 20:01:10.000] [server] [info] Build release"]
        ev, tr = events(L)
        self.assertFalse([e for e in ev if e["type"] == "race"])      # nobody finished before the restart
        self.assertEqual((tr.clients, tr.races, tr.car_client), ({}, {}, {}))
        self.assertIn("aaaa-1111", tr.drivers)                         # names survive


class ActivityTest(unittest.TestCase):
    """2026-12-20 (a tester): who was in an EVO event (roads closed) from when to when, for the career."""

    def test_exit_switch_disconnect_and_restart_close_an_event(self):
        L = Log()
        L.join(5, "cccc-3333", "Carla", sid="76561190000000005").join(6, "dddd-4444", "Dora", sid="76561190000000006")
        L.at(10).cmd(5, 0, "START", "TIMEATTACK", 0, TA).group(5, 0, 2, "cccc-3333")
        L.at(70).cmd(5, 2, "EXIT", "TIMEATTACK", 0, TA).group(5, 2, 0, "cccc-3333")         # exit
        L.at(80).cmd(5, 0, "START", "TIMEATTACK", 0, TA).group(5, 0, 2, "cccc-3333")
        L.at(90).cmd(5, 2, "CREATE", "RACE", 0, RACE)                                     # switches: closes the TA
        L.at(95).cmd(6, 0, "START", "TIMEATTACK", 0, TA).group(6, 0, 3, "dddd-4444")
        L.at(120).gone(6)                                                                  # disconnect
        L.at(130).add("server", "Build release 0.10 started")                              # restart closes Carla's race
        ev, tr = events(L)
        acts = [(e["driver"], e["ts"][11:19], e["end"][11:19], e["kind"]) for e in ev if e["type"] == "activity"]
        self.assertEqual(acts, [("Carla", "20:00:10", "20:01:10", "TIMEATTACK"), ("Carla", "20:01:20", "20:01:30", "TIMEATTACK"),
                                ("Dora", "20:01:35", "20:02:00", "TIMEATTACK"), ("Carla", "20:01:30", "20:02:10", "RACE")])
        a = next(e for e in ev if e["type"] == "activity")
        self.assertEqual(a["sid"], "76561190000000005")
        self.assertEqual(len({e["sig"] for e in ev if e["type"] == "activity"}), 4)
        state = {"processed": [], "boards": {}, "recent": []}
        fb.build(CFG, state, ev)                                                          # the boards skip them
        self.assertFalse([s for s in state["processed"] if s.startswith("act|")])

    def test_the_garage_is_no_event(self):
        L = Log()
        L.join(5, "cccc-3333", "Carla", sid="76561190000000005")
        L.at(10).cmd(5, 0, "START", "GARAGE", 0, TA)
        L.at(300).cmd(5, 0, "EXIT", "GARAGE", 0, TA)
        ev, _tr = events(L)
        self.assertFalse([e for e in ev if e["type"] == "activity"])

    def test_no_steam_id_no_interval(self):
        L = Log()
        L.add("server", "[C:7|G:0] [ServerVehicleSystem][eeee-5555] Creating Car (Eve)")
        L.at(10).cmd(7, 0, "START", "TIMEATTACK", 0, TA).group(7, 0, 2, "eeee-5555")
        L.at(20).cmd(7, 2, "EXIT", "TIMEATTACK", 0, TA)
        ev, _tr = events(L)
        self.assertFalse([e for e in ev if e["type"] == "activity"])


class BuildExportTest(unittest.TestCase):
    def test_build_and_export(self):
        state = {"processed": [], "boards": {}, "recent": [], "message_id": 1}
        ev, _ = events(two_player_race())
        ev2, _ = events(two_player_race(b_exits_at=60))
        for e in ev2:
            if e["type"] == "race":
                e["sig"] += "x"
        changed = fb.build(CFG, state, ev + ev2)
        self.assertTrue(changed)                                        # Alice's and Bob's finished runs
        changed_again = fb.build(CFG, state, ev)                         # same events again: nothing new
        self.assertFalse(changed_again)
        self.assertEqual(len(state["races"]), 2)
        self.assertEqual(state["racers"]["Alice"], {"wins": 2, "losses": 0, "races": 2, "last": "2026-12-20 20:01:31"})
        self.assertEqual(state["racers"]["Bob"]["losses"], 2)
        doc = fb.export_doc(CFG, state)
        b = [x for x in doc["boards"] if x["id"] == RACE][0]
        self.assertEqual(b["name"], "Race #5581")
        self.assertEqual([(r["driver"], r["time"]) for r in b["rows"]], [("Alice", "1:00.000"), ("Bob", "1:01.234")])
        self.assertEqual([(r["driver"], r["time"]) for r in b["launch"]], [("Alice", "11.000 s"), ("Bob", "11.500 s")])
        self.assertEqual(doc["races"][0]["players"][1]["time"], "DNF")      # newest first
        self.assertEqual(doc["races"][1]["margin"], 1234)
        self.assertEqual([r["driver"] for r in doc["racers"]], ["Alice", "Bob"])
        json.dumps(doc)
        # the Discord embed only shows run boards, never launches or races
        e = fb.embed(CFG, state)
        self.assertNotIn("11.000", json.dumps(e))

    def test_launch_only_activity_is_exported(self):
        state = {"processed": [], "boards": {}, "recent": []}
        fb.build(CFG, state, [{"type": "launch", "sig": "s1", "ts": "2026-12-20 20:00:00", "kind": "TIMEATTACK", "aid": TA,
                               "driver": "Carla", "ms": 12000}])
        doc = fb.export_doc(CFG, state)
        self.assertEqual(doc["boards"][0]["runs"], 0)
        self.assertEqual(doc["boards"][0]["rows"], [])
        self.assertEqual(doc["boards"][0]["launch"][0]["time"], "12.000 s")
        self.assertEqual(fb.embed(CFG, state)["fields"][0]["name"], "Nobody yet")


class FollowerTest(unittest.TestCase):
    def test_partial_lines_and_shrink(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "x.log")
        with open(p, "wb") as f:
            f.write(b"one\r\ntwo\r\nthr")
        fl = fb.LogFollower(p)
        self.assertEqual(list(fl.lines()), ["one", "two"])
        self.assertEqual(fl.offset, 10)
        self.assertEqual(list(fl.lines()), [])
        with open(p, "ab") as f:
            f.write(b"ee\r\n\x00four\r\n")
        self.assertEqual(list(fl.lines()), ["three", "four"])
        with open(p, "wb") as f:
            f.write(b"new\n")
        self.assertEqual(list(fl.lines()), ["new"])                     # shrank: starts over

    def test_chunks(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "x.log")
        lines = [f"line {i} " + "x" * (i % 50) for i in range(5000)]
        with open(p, "w", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        old = fb.CHUNK
        fb.CHUNK = 1000
        try:
            self.assertEqual(list(fb.LogFollower(p).lines()), lines)
        finally:
            fb.CHUNK = old


if __name__ == "__main__":
    unittest.main()
