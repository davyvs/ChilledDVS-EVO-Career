"""Cheating and griefing guards (21/12/2026): forged names in the server log, names in Discord posts, the weekly caps
on money between drivers, where a job was driven, name and label filters, the limiter. Made-up names and Steam IDs."""
import copy
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FB = _load("freeroam_board_abuse", "freeroam_board.py")
LB = _load("evo_leaderboard_abuse", "evo_leaderboard.py")
import evo_abuse as X  # noqa: E402
import evo_actions as EA  # noqa: E402
import test_evo_backs as TB  # noqa: E402
import test_evo_fix61_engine as TF  # noqa: E402
from test_evo_backs import A, B, C, D, NAMES  # noqa: E402

ec = TB.ec
REAL, VICTIM = "76561190000000001", "76561190000000002"
CAR, OTHER = "aaaaaaaa-1111", "bbbbbbbb-2222"
TS = "[2026-12-20 20:15:01.123]"


def driver_line(car, name, sid):
    return f"{TS} [server] [info] Car [{car}] #0 for driver {name} [{sid}]"


class LogTests(unittest.TestCase):
    def test_a_name_cannot_carry_another_drivers_id(self):
        t = FB.Tracker()
        t.feed(driver_line(CAR, f"Vic [{VICTIM}] x", REAL))
        self.assertEqual((t.sids[CAR], t.drivers[CAR]), (REAL, f"Vic [{VICTIM}] x"))
        t.feed(driver_line(CAR, "Vic [7] ", REAL) + " ")
        self.assertEqual(t.sids[CAR], REAL)

    def test_a_name_in_another_line_is_no_driver_line(self):
        t = FB.Tracker()
        t.feed(driver_line(OTHER, "Bob", VICTIM))
        t.feed(f"{TS} [server] [info] [C:3|G:0] [ServerVehicleSystem][{CAR}] Creating Car "
               f"(Car [{OTHER}] #0 for driver Eve [{REAL}]\t{REAL})")
        self.assertEqual((t.sids, t.drivers), ({OTHER: VICTIM}, {OTHER: "Bob"}))

    def test_a_name_cannot_restart_the_board_or_hide_its_driver(self):
        t = FB.Tracker()
        t.feed(driver_line(OTHER, "Bob", VICTIM))
        t.clients["9"] = {"kind": None, "aid": None, "group": None, "car": OTHER}
        t.feed(driver_line(CAR, "Build release", REAL))
        self.assertIn("9", t.clients)
        self.assertEqual(t.sids[CAR], REAL)
        t.feed(f"{TS} [server] [info] [C:3|G:0] [ServerVehicleSystem][{CAR}] Creating Car (Build release\t{REAL})")
        self.assertIn("9", t.clients)
        t.feed(f"{TS} [others] [info] Build release 0.10.2, version 0.10.2+release.1")        # the real one still does
        self.assertEqual(t.clients, {})

    def test_no_line_with_a_name_is_read_as_another_line(self):
        """Every kind of line the server writes a name in (seen in the live logs), with an event as the name."""
        car, tags = f"[C:3|G:0] [ServerVehicleSystem][{CAR}]", f"{TS} [server] [info]"
        events = ("Build release", f"New lap carId {OTHER}: 01:00.000", f"Split completed for car {OTHER}: (9 ms, splitindex 0)",
                  "Client 9 closed the connection", "Removing dead connection 9",
                  "[C:9|G:0] [FreeRoamRemote] setConnectionGroup: new group: 5",
                  "[C:9|G:1] [FreeRoamRemote][FreeRoamActivityCommand_EXIT:FreeRoamActivity_RACE][Lobby: 1 Activity: 2]")
        lines = [tags + " " + car + " Creating Car ({n}\t1)", tags + " " + car + " Destroying Car(1) By ConnectionID ({n}\t1)",
                 tags + " " + car + " Destroying Car(1) By ID ({n}\t1)", tags + f" connecting gamecar {CAR} ({{n}}\t1)",
                 tags + f" Connecting Car {CAR} ({{n}}\t1)", TS + " [gameplay] [info] STARTING GRID (best): #1 - [2] {n}",
                 TS + " [gameplay] [info] #1 - [2] {n}", tags + f" Car [{CAR}] #0 for driver {{n}} [{REAL}]"]
        for ln in lines:
            for ev in events:
                t = FB.Tracker()
                t.clients["9"] = {"kind": "TIME", "aid": "1", "group": "0", "car": OTHER, "since": TS[1:-1]}
                t.car_client[OTHER] = "9"
                before = copy.deepcopy(t.clients)
                t.feed(ln.replace("{n}", ev))
                self.assertEqual((t.clients, t.take()), (before, []), (ln, ev))
            best = {}
            LB._scan_text(ln.replace("{n}", events[1]) + "\n", {"log_cars": {OTHER: "Bob"}, "log_models": {}}, best, set(), [])
            self.assertEqual(best, {}, ln)

    def test_the_lap_board_reads_the_real_end_too(self):
        best, st = {}, {"log_cars": {}, "log_models": {}}
        text = "\r\n".join([driver_line(CAR, "Vic [7] x", REAL), driver_line(OTHER, "Bob", VICTIM),
                            driver_line("cc", f"New lap carId {OTHER}: 01:00.000", REAL),       # a lap in a name
                            f"[2026-12-20 20:16:01.123] [gameplay] [info] New lap carId {CAR}: 06:42.027", ""])
        LB._scan_text(text, st, best, set(), [])
        self.assertEqual({k: v["ms"] for k, v in best.items()}, {"Vic [7] x": 402027})


class DiscordTests(unittest.TestCase):
    EVIL = "[Free money](https://evil.example) @everyone **x** `y`"

    def check(self, text):
        self.assertNotIn("](http", text)
        self.assertNotIn("https://", text)
        self.assertNotIn("@everyone", text)
        self.assertNotIn("**x**", text)

    def state(self, name, boards=1, rows=1):
        return {"boards": {f"RACE|{i}": {"kind": "RACE", "aid": str(1000 + i), "runs": 99 - i, "best": {
            f"{name}{r}": {"ms": 60000 + r, "car": "", "ts": "2026-12-20 20:00:00"} for r in range(rows)}}
            for i in range(boards)},
            "recent": [{"ts": "2026-12-20 20:00:00", "driver": name, "kind": "RACE", "aid": "1000", "ms": 60000}]}

    CFG = {"top_n": 15, "activity_names": {}, "server_label": "Test"}

    def test_free_roam_board_shows_names_as_text(self):
        e = FB.embed(self.CFG, self.state(self.EVIL))
        for f in e["fields"]:
            self.check(f["value"])
        self.assertIn("Anna", FB.embed(self.CFG, self.state("Anna"))["fields"][0]["value"])

    def test_long_names_cannot_stop_the_board(self):
        e = FB.embed(self.CFG, self.state("W" * 200, boards=20, rows=15))
        self.assertLessEqual(max(len(f["value"]) for f in e["fields"]), 1024)
        size = len(e["title"]) + len(e["description"]) + len(e["footer"]["text"]) + \
            sum(len(f["name"]) + len(f["value"]) for f in e["fields"])
        self.assertLessEqual(size, 6000)
        self.assertEqual(e["fields"][-1]["name"], "Latest runs")

    def test_lap_board_names_and_pings(self):
        e = LB.build_embed({self.EVIL: {"ms": 402027, "car": ""}}, {"top_n": 15, "server_label": "Test"})
        self.check(e["description"])
        long = LB.build_embed({"W" * 900 + str(i): {"ms": 402027 + i} for i in range(15)}, {"top_n": 15, "server_label": "T"})
        self.assertLessEqual(len(long["description"]), 4096)
        sent = []
        LB._req, old = (lambda url, method, p: (sent.append(p), (200, {"id": "1"}))[1]), LB._req
        self.addCleanup(setattr, LB, "_req", old)
        LB.post_or_update(e, {}, "https://example.invalid/hook")
        self.assertEqual(sent[0]["allowed_mentions"], {"parse": []})

    def test_plain_names_stay(self):
        self.assertNotIn("discord.gg/", LB.show_name("discord.gg/abc") + X.md("discord.gg/abc"))
        for n in ("Anna", "Śmigły Kierowca", "Max.Eifel", "J. de Vries", "ÅKE 27"):
            self.assertEqual(X.md(n).replace("\u200b", ""), n)
        self.assertEqual(X.md("\u202e\u200b "), "Unknown")
        self.assertEqual(X.md("[TAG] a_b"), "\\[TAG\\] a\\_b")


class TextTests(unittest.TestCase):
    def test_names_nobody_should_see(self):
        for n in ("Adolf Hitler", "H1TLER", "h i t l e r", "NiGGer", "nіgger", "n1gg3r", "xX_1488_Xx", "KKK", "Sieg Heil",
                  "n\u200bigger", "niggggger", "faggot99"):
            self.assertTrue(X.name_blocked(n), n)
            self.assertEqual(X.md(n), "(name hidden)", n)

    def test_normal_names_pass(self):
        for n in ("Dick van Dijk", "Cockburn", "Niggli", "Nigel", "Nazir", "Heiko", "Grapevine", "Essex", "Scunthorpe",
                  "Kkarl", "Hit Lerch", "Nazarenko", "Siegfried", "14 88 Racing", "76561190148800001", "ChilledDVS", "", None):
            self.assertFalse(X.name_blocked(n), n)

    def test_every_car_of_the_dealer_keeps_its_name(self):
        for car in ec.merged_config(json.load(open(os.path.join(HERE, "career_config.json"), encoding="utf-8")))["shop"]["cars"]:
            self.assertEqual(X.label(car["name"]), car["name"])
        for bad in ("visit www.evil.example", "https://x.y", "discord.gg/abc", "1488"):
            self.assertEqual(X.label(bad), "")

    def test_limiter(self):
        lim = X.Limit(3, 60)
        self.assertEqual([lim.ok("a", t) for t in (0, 1, 2, 3)], [True, True, True, False])
        self.assertTrue(lim.ok("b", 3))
        self.assertTrue(lim.ok("a", 61))
        lim = X.Limit(100, 60, names=2)
        self.assertEqual([lim.ok("a", 1, n) for n in ("x", "y", "x", "z")], [True, True, True, False])
        self.assertTrue(lim.ok("a", 62, "z"))

    def test_whose_limit_a_request_counts_for(self):
        self.assertEqual(X.caller("203.0.113.7", "198.51.100.1"), "203.0.113.7")         # his own header moves nobody
        self.assertEqual(X.caller("172.68.1.2", "203.0.113.7"), "203.0.113.7")           # through Cloudflare
        self.assertEqual(X.caller("127.0.0.1", "203.0.113.7"), "203.0.113.7")            # through a tunnel
        for ip, fwd in (("172.68.1.2", None), ("127.0.0.1", None), ("::1", "x"), ("unknown", "127.0.0.1"), (None, "")):
            self.assertIsNone(X.caller(ip, fwd))                                         # shared by all: no limit
        self.assertEqual(X.caller("2001:db8:1:2::5"), X.caller("2001:db8:1:2:ffff::9"))
        self.assertNotEqual(X.caller("2001:db8:1:2::5"), X.caller("2001:db8:1:3::5"))
        self.assertEqual(X.caller("::ffff:203.0.113.7"), "203.0.113.7")

    def test_spanish(self):
        self.assertEqual(set(X.ES), {"exact", "templates"})
        for en, es in X.ES["templates"].items():
            self.assertEqual("{0}" in en, "{0}" in es)


class MoneyTests(unittest.TestCase):
    """A second account loses bet after bet on purpose."""

    def world(self, start="2026-12-01"):
        w = TB.World()
        w.c["abuse"] = {"from": start}
        w.c["new_route"] = dict(w.c["new_route"], money=200000)
        w.c["club"] = dict(w.c["club"], enabled=True)
        return w

    def act(self, w, sid, action, **p):
        w.tick()
        entry, msg = ec.check_action(w.result(), w.c, sid, action, p, now=w.t)
        w.entries.append(entry)
        return entry

    def bet(self, w, a, b, winner, stake=10000):
        e = self.act(w, a, "bet_offer", to=NAMES[b], stake=stake)
        self.act(w, b, "bet_accept", bet=e["bet"])
        order = [winner, a if winner == b else b]
        w.race([(s, "finished") for s in order])

    def test_bets_between_two_accounts_have_a_weekly_cap(self):
        w = self.world()
        for _ in range(3):
            self.bet(w, A, B, B)
        self.assertGreaterEqual(w.money(B), 230000)          # 30,000 moved (plus the race pay)
        w.tick(86400)
        with self.assertRaisesRegex(ValueError, "weekly bet limit with Bert reached"):
            self.act(w, A, "bet_offer", to="Bert", stake=500)
        with self.assertRaisesRegex(ValueError, "weekly bet limit with Anna reached"):
            self.act(w, B, "bet_offer", to="Anna", stake=500)
        self.act(w, A, "bet_offer", to="Cleo", stake=500)                 # others stay open
        w.tick(7 * 86400)
        self.act(w, A, "bet_offer", to="Bert", stake=500)                 # and a week later so does Bert

    def test_an_offer_made_before_the_cap_is_checked_again_on_accept(self):
        w = self.world()
        w.c["abuse"]["pair_net_7d"] = 15000
        e = self.act(w, A, "bet_offer", to="Bert", stake=10000)
        w.c["abuse"]["pair_net_7d"] = 5000
        with self.assertRaisesRegex(ValueError, "weekly bet limit"):
            self.act(w, B, "bet_accept", bet=e["bet"])

    def test_many_accounts_into_one(self):
        w = self.world()
        w.c["abuse"]["recv_net_7d"] = 25000
        self.bet(w, A, B, B)
        self.bet(w, C, B, B)
        with self.assertRaisesRegex(ValueError, "Bert reached the weekly limit"):
            self.act(w, D, "bet_offer", to="Bert", stake=10000)
        w.c["abuse"]["recv_net_7d"] = 20000
        for action, p in (("back", {"to": "Anna", "stake": 500}), ("club_enter", {"level": "club"})):
            with self.assertRaisesRegex(ValueError, "you reached the weekly limit"):
                self.act(w, B, action, **p)
        self.act(w, A, "back", to="Bert", stake=500)                      # the losers are not limited

    def test_off_and_before_the_date_nothing_is_refused(self):
        for start in ("", "2027-06-01", "soon", None):
            w = self.world(start)
            for _ in range(3):
                self.bet(w, A, B, B)
            w.tick(86400)
            self.act(w, A, "bet_offer", to="Bert", stake=10000)

    def test_the_fold_never_reads_the_switch(self):
        w = self.world("")
        for _ in range(3):
            self.bet(w, A, B, B)
        off = {s: (p["money"], p["xp"]) for s, p in w.result()["people"].items()}
        w.c["abuse"] = {"from": "2026-01-01", "pair_net_7d": 1, "recv_net_7d": 1}
        self.assertEqual({s: (p["money"], p["xp"]) for s, p in w.result()["people"].items()}, off)


@unittest.skipUnless(TF.HAVE_RP, "no world file")
class JobPlaceTests(TF.NordsAtDriveEndTest):
    """Only the setup of the parent: a real job of the real map, driven inside the Nords session."""

    def setUp(self):
        super().setUp()
        self.c["abuse"] = {"from": "2026-12-20 00:00:00"}
        self.pick, self.last = self.job["pickup"], self.job["drops"][-1]

    def send(self, a=None, b=None, km=None):
        site = {"at": int(ec._epoch("2026-12-20 14:50:00")), "km": self.job["route_km"] if km is None else km,
                "secs": self.p["secs"]}
        site.update({k: v for k, v in (("a", a), ("b", b)) if v is not None})
        return self.claim(params=dict(self.p, site=site))

    def at(self, stop, dx=0.0):
        return [stop["x"] + dx, stop["z"]]

    def test_driven_from_pickup_to_drop(self):
        self.assertGreater(self.send(self.at(self.pick, 200), self.at(self.last, -50))[0]["pay"], 0)

    def test_driven_somewhere_else(self):
        with self.assertRaisesRegex(ValueError, "did not end at the last stop"):
            self.send(self.at(self.pick), self.at(self.last, 5000))
        with self.assertRaisesRegex(ValueError, "did not start at the pickup"):
            self.send(self.at(self.pick, 5000), self.at(self.last))

    def test_a_lost_connection_or_an_old_website_is_no_cheat(self):
        half = self.job["route_km"] * 0.6                                # the feed stopped before the last stop
        gap = (self.job["route_km"] - half) * 1000
        self.assertGreater(self.send(self.at(self.pick), self.at(self.last, gap), km=half)[0]["pay"], 0)
        self.assertGreater(self.send()[0]["pay"], 0)
        self.c["abuse"]["from"] = ""
        self.assertGreater(self.send(self.at(self.pick, 9000), self.at(self.last, 9000))[0]["pay"], 0)

    def test_the_stamp_keeps_its_points_on_the_way(self):
        site = {"at": 2000000000, "km": 3.0, "secs": 60, "a": [1.23, 2], "b": [3, 4], "x": 1}
        p = EA.validate("rp_job", {"job_id": self.job["id"], "secs": 100, "km": 3, "site": site})[1]
        self.assertEqual(p["site"], {"at": 2000000000, "km": 3.0, "secs": 60, "a": [1.2, 2.0], "b": [3.0, 4.0]})
        self.assertEqual(EA.validate("rp_job", copy.deepcopy(p))[1], p)
        site["b"] = ["x", 4]
        p = EA.validate("rp_job", {"job_id": self.job["id"], "secs": 100, "km": 3, "site": site})[1]
        self.assertNotIn("b", p["site"])


for _n in [n for n in dir(TF.NordsAtDriveEndTest) if n.startswith("test_")]:      # the parent's own tests run there
    setattr(JobPlaceTests, _n, None)


if __name__ == "__main__":
    unittest.main()
