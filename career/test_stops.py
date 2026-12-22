"""2026-12-21 police stops between players: evo_stops.py (rules, the live stops, road limits) and the career's half
through check_action and compute() with the real evo_rp.py. Steam IDs and names are made up.
    python run_test.py test_stops"""

import json

import unittest

import evo_actions as EA
import evo_stops as S
import test_engine62_police2 as P2

E, A, B, C3 = P2.E, P2.A, P2.B, P2.C3
ROW = {"from": P2.FROM, "enabled": True, "shield_xp": 0}
T0 = 1_800_000_000.0
ON = S.rules_of(dict(ROW))


def car(name, **kw):
    return dict({"name": name, "known": True, "hidden": False, "duty": False, "cwanted": 0, "suspended": False, "x": 0.0,
                 "z": 0.0, "h": 0.0, "v": 0.0, "t": T0, "since": T0 - 500, "track": [], "car": "Test Car"}, **kw)


def ok(_o):
    return True, ""


class World:
    """Two or more cars on a straight road (z = 0), each with an app that posts like the real one."""

    def __init__(self, r=None):
        self.r, self.t = r or ON, T0
        self.book, self.live, self.xp, self.seen = S.Stops(), {}, {}, {}
        self.add("off", "Officer A", duty=True)
        self.add("tgt", "Driver B", x=60.0)

    def add(self, pk, name, **kw):
        self.live[pk], self.xp[pk] = car(name, t=self.t, **kw), 1000

    def post(self, pk, x=None, v=0.0, stops=1, ack=True, **kw):
        o = self.live[pk]
        o.update(t=self.t, v=float(v), **kw)
        if x is not None:
            o["x"] = float(x)
        o["track"] = (o["track"] + [(self.t, o["x"], o["z"], o["v"], o["h"])])[-60:]
        body = {"stops": stops} if stops else {}
        if ack and self.seen.get(pk):
            body["stop_seen"] = self.seen[pk]
        ans = self.book.post(pk, body, self.live, self.t, self.r, ok, self.xp.get)
        st = ans.get("stop")
        self.seen[pk] = st["id"] if st and st["role"] == "driver" else None
        return ans

    def go(self, secs, off=(None, 0.0), tgt=(None, 0.0), step=2.0, **kw):
        """Both cars for `secs`: (x or None, km/h); a moving car really moves along x."""
        a = b = None
        for _ in range(int(secs / step)):
            self.t += step
            for pk, (x, v) in (("off", off), ("tgt", tgt)):
                nx = self.live[pk]["x"] + v / 3.6 * step if x is None else x
                got = self.post(pk, nx, v, **kw)
                a, b = (got, b) if pk == "off" else (a, got)
        return a, b

    def signal(self, who="tgt", key=""):
        return self.book.signal("off", key, self.live, self.t, self.r, ok, self.xp.get, EA.name_key)

    def decide(self, act, level=None):
        return self.book.decide("off", act, level, self.live, self.t, self.r, ok)

    def stopped(self):
        """A stop that has come to a standstill with the officer 20 m behind."""
        self.go(20, (None, 0), (None, 0))
        self.signal()
        self.go(4, (40, 0))
        self.go(8, (40, 0))
        return self.book.of("off")


class RulesTests(unittest.TestCase):
    def test_off_without_a_row_and_bounded(self):
        self.assertIsNone(S.settings({}))
        self.assertIsNone(S.settings({"police_stops": {"changes": [{"from": "tomorrow", "enabled": True}]}}))
        s = S.settings({"police_stops": {"changes": [{"from": "2027-01-02 00:00:00", "fine": [1, 2, 99999], "reward": 9999},
                                                    {"from": "2027-01-01 00:00:00", "enabled": True, "pull_s": True}]}})
        t1, t2 = S._epoch_of("2027-01-01 00:00:00"), S._epoch_of("2027-01-02 00:00:00")
        self.assertIsNone(S.rules_doc(s, t1 - 1))
        r1, r2 = S.rules_doc(s, t1), S.rules_doc(s, t2)
        self.assertEqual((r1["fine"], r1["pull_s"], r1["reward"]), ([60, 150, 300], 40, 60))
        self.assertEqual((r2["fine"], r2["reward"]), ([1, 2, 2000], 200))
        self.assertEqual(S.rules_of(json.loads(json.dumps(r2))), r2)            # the website gets the same rules
        self.assertIsNone(S.rules_of({"enabled": False}))
        self.assertIsNone(S.rules_of(None))

    def test_the_road_limit(self):
        g = S.limit_grid({"roads": [{"c": 4, "sp": 50, "pts": [[0, 0], [500, 0]]}, {"c": 4, "sp": 100, "pts": [[300, 0], [300, 400]]},
                                    {"c": 10, "sp": None, "pts": [[0, 900], [500, 900]]}, {"c": 4, "sp": 50, "pts": [[0, 920], [500, 920]]},
                                    {"c": 9, "sp": 30, "pts": [[0, 2000], [500, 2000]]}]})
        self.assertEqual(S.limit_near(g, 100, 0), 50)
        self.assertEqual(S.limit_near(g, 310, 10), 100)                        # a doubt is the driver's
        self.assertIsNone(S.limit_near(g, 100, 915))                           # beside the race track: no limit
        self.assertIsNone(S.limit_near(g, 100, 2000))                          # a field track is no road
        self.assertIsNone(S.limit_near(g, 5000, 5000))
        self.assertIsNone(S.limit_near({}, 0, 0))


class StopTests(unittest.TestCase):
    def test_a_whole_stop(self):
        w = World()
        w.go(20)
        st = w.signal()
        self.assertEqual(st["phase"], "signal")
        w.t += 2
        v = w.post("tgt", 60, 50)["stop"]
        self.assertEqual((v["role"], v["phase"], v["name"]), ("driver", "signal", "Officer A"))
        w.t += 2
        v = w.post("tgt", 90, 50)["stop"]                                       # his app says it shows the countdown
        self.assertEqual((v["phase"], v["left_s"]), ("pull", 40))
        w.go(10, (75, 0), (90, 0))
        v = w.post("off")["stop"]
        self.assertEqual((v["phase"], v["there"], v["can"], v["role"]), ("stopped", True, True, "officer"))
        w.book.reply("tgt", "sorry")
        self.assertEqual(w.post("off")["stop"]["reply"], "sorry")
        with self.assertRaisesRegex(ValueError, "no proof"):
            w.decide("fine", 1)
        with self.assertRaisesRegex(ValueError, "not wanted"):
            w.decide("arrest")
        _old, item = w.decide("warn")
        self.assertEqual(item, ("rp_stop", {"target": "Driver B", "target_pk": "tgt", "act": "warn"}))
        d, o = w.post("tgt"), w.post("off")
        self.assertEqual((d["stop"]["phase"], d["stop"]["code"], d["rate"]["name"]), ("over", "warned", "Officer A"))
        self.assertNotIn("rate", o)
        with self.assertRaises(ValueError):
            w.book.rate("tgt", d["rate"]["id"], 6, w.t)
        pay, _row = w.book.rate("tgt", d["rate"]["id"], 4, w.t)
        self.assertEqual(pay, {"act": "rate", "target": "Officer A", "target_pk": "off", "stars": 4})
        with self.assertRaises(ValueError):
            w.book.rate("tgt", d["rate"]["id"], 4, w.t)                        # once
        with self.assertRaisesRegex(ValueError, "just stopped"):
            w.signal()
        w.go(14, (75, 0), (90, 0))
        self.assertNotIn("stop", w.post("tgt"))

    def test_keys_never_leave(self):
        w = World()
        w.live["SECRETKEY"] = w.live.pop("tgt")
        w.xp["SECRETKEY"] = 1000
        w.t += 2
        w.post("SECRETKEY")
        w.go(0)
        w.t += 1
        w.post("off")
        w.signal()
        self.assertNotIn("SECRETKEY", json.dumps(w.post("off")))

    def test_an_app_that_never_showed_it_is_never_fleeing(self):
        w = World()
        w.go(20)
        w.signal()
        off, _ = w.go(30, (None, 60), (None, 60), ack=False)
        self.assertEqual((off["stop"]["code"], w.book.due()), ("noanswer", []))

    def test_driving_on_is_a_chase_with_a_star_then_an_arrest(self):
        w = World()
        w.go(20)
        w.signal()
        off, tgt = w.go(38, (None, 70), (None, 70))
        self.assertEqual(off["stop"]["phase"], "pull")
        off, tgt = w.go(10, (None, 70), (None, 70))
        self.assertEqual((off["stop"]["phase"], tgt["stop"]["stars"]), ("chase", 1))
        items = w.book.due()
        self.assertEqual([i["payload"]["act"] for i in items], ["fled"])
        x = w.live["tgt"]["x"]
        w.go(8, (x - 15, 0), (x, 0))
        with self.assertRaisesRegex(ValueError, "only an arrest"):
            w.decide("warn")
        with self.assertRaisesRegex(ValueError, "one moment"):
            w.decide("arrest")                                                  # the star is not handed over yet
        w.book.handed(items[0])
        old, item = w.decide("arrest")
        self.assertEqual(item, ("rp_bust", {"target": "Driver B", "target_pk": "tgt", "stars": 1}))
        w.book.undo(old)                                                        # the hand-over failed
        self.assertEqual(w.book.of("tgt")["phase"], "chase")
        self.assertNotIn("tgt", w.book.rates)
        w.decide("arrest")

    def test_stopping_late_or_slowly_is_no_chase(self):
        w = World()
        w.go(20)
        w.signal()
        w.go(38, (None, 60), (None, 60))
        off, _ = w.go(12, (None, 5), (None, 5))
        self.assertEqual(off["stop"]["phase"], "stopped")
        self.assertEqual(w.book.due(), [])

    def test_getting_away_and_leaving(self):
        w = World()
        w.go(20)
        w.signal()
        w.go(48, (None, 60), (None, 60))
        off, _ = w.go(60, (None, 0), (None, 200))
        self.assertEqual(off["stop"]["code"] if "stop" in off else "gone", "gone")
        self.assertTrue(any(s["code"] == "lost" for s in w.book.stops.values()))
        w = World()                                                             # the game closed: no star
        w.stopped()
        for _ in range(12):
            w.t += 2
            w.post("off")
        self.assertEqual((w.post("off")["stop"]["code"], w.book.due()), ("left", []))

    def test_driving_off_after_stopping(self):
        w = World()
        self.assertEqual(w.stopped()["phase"], "stopped")
        off, _ = w.go(8, (40, 0), (None, 60))
        self.assertEqual(off["stop"]["phase"], "chase")

    def test_an_officer_who_never_comes_or_never_decides(self):
        w = World()
        w.go(20)
        w.signal()
        off, tgt = w.go(72, (-60, 0), (60, 0))
        self.assertTrue(any(s["code"] == "late" for s in w.book.stops.values()))
        self.assertIsNone(w.book.of("tgt"))
        w = World()
        w.stopped()
        w.go(190, (40, 0))
        self.assertIsNone(w.book.of("tgt"))
        self.assertEqual(w.book.due(), [])

    def test_the_website_measures_everything(self):
        w = World()
        w.go(20)
        w.live["tgt"]["x"] = 400.0
        with self.assertRaisesRegex(ValueError, "get closer"):
            w.signal(key=EA.name_key("Driver B"))
        with self.assertRaisesRegex(ValueError, "nobody close"):
            w.signal()
        w.live["tgt"]["x"] = -60.0                                              # behind the officer: not "ahead"
        with self.assertRaisesRegex(ValueError, "nobody close"):
            w.signal()
        w.signal(key=EA.name_key("Driver B"))
        w = World()
        w.stopped()
        w.post("off", -60)
        with self.assertRaisesRegex(ValueError, "get closer"):
            w.decide("warn")
        w.post("off", 40, 30)
        with self.assertRaisesRegex(ValueError, "stop your own car"):
            w.decide("warn")

    def test_a_fine_needs_proof(self):
        def scene(kmh, limit=50):
            w = World()
            w.book.grid = {(i, j): limit for i in range(-40, 60) for j in range(-2, 3)} if limit else {}
            w.live["off"]["x"], w.live["tgt"]["x"] = 0.0, 60.0
            w.go(10, (None, kmh), (None, kmh))
            w.signal()
            x = w.live["tgt"]["x"]
            w.go(12, (x - 20, 0), (x, 0))
            return w
        w = scene(55)
        self.assertEqual(w.book.of("off")["level"], 0)
        w = scene(85)
        st = w.post("off")["stop"]
        self.assertEqual((st["kmh"], st["limit"], st["level"]), (85, 50, 2))
        with self.assertRaisesRegex(ValueError, "level 2"):
            w.decide("fine", 3)
        with self.assertRaisesRegex(ValueError, "pick a fine"):
            w.decide("fine", None)
        self.assertEqual(w.decide("fine", 1)[1][1]["level"], 1)
        self.assertEqual(scene(200, None).book.of("off")["level"], 0)           # no known limit (the race track)
        w = World()
        w.live["tgt"]["suspended"] = True
        w.stopped()
        st, first = w.book.papers("off", w.live, w.t, w.r, ok)
        self.assertEqual((st["papers"], st["level"], first), ({"licence": "suspended", "wanted": 0}, 2, True))

    def test_who_is_left_alone(self):
        for change, why in ((lambda w: w.xp.update(tgt=10), "new here"), (lambda w: w.live["tgt"].update(duty=True), "colleague"),
                            (lambda w: w.live["tgt"].update(rules=False), "take part"),
                            (lambda w: w.book.apps.pop("tgt"), "take part"), (lambda w: w.live["tgt"].update(known=False), "take part")):
            w = World(S.rules_of(dict(ROW, shield_xp=300)))
            w.go(20)
            change(w)
            with self.assertRaisesRegex(ValueError, why):
                w.signal(key=EA.name_key("Driver B"))
            self.assertIsNone(w.book.of("tgt"))
        w = World()
        w.live["tgt"]["hidden"] = True
        w.go(20)
        with self.assertRaisesRegex(ValueError, "not on the road"):
            w.signal(key=EA.name_key("Driver B"))
        self.assertEqual(w.post("off")["near"], [])

    def test_the_breaks_between_stops(self):
        w = World()
        w.stopped()
        w.decide("letgo")
        w.add("off2", "Officer C", duty=True)
        for _ in range(12):
            w.go(2, (40, 0))
            w.post("off2", 40)
        near = w.post("off")["near"]
        self.assertEqual((near[0]["name"], "just stopped" in near[0]["why"]), ("Driver B", True))

        def second():
            return w.book.signal("off2", "", w.live, w.t, w.r, ok, w.xp.get, EA.name_key)
        with self.assertRaisesRegex(ValueError, "just stopped"):
            second()                                                            # any officer
        w.live["tgt"]["cwanted"] = 2                                            # a wanted driver: another officer may
        self.assertEqual(second()["wanted"], 2)
        with self.assertRaisesRegex(ValueError, "finish your stop"):
            second()

    def test_the_day_limit(self):
        w = World()
        w.go(20)
        w.book.day[("t", "tgt")] = [w.t - 5000 - i for i in range(5)]
        with self.assertRaisesRegex(ValueError, "enough today"):
            w.signal()
        w.book.day[("t", "tgt")] = [w.t - 90000]
        w.signal()

    def test_checkpoints(self):
        w = World()
        w.live["tgt"]["x"] = 900.0
        w.go(20)
        w.book.checkpoint("off", True, w.live, w.t, w.r, ok)
        w.t += 2
        self.assertNotIn("cps", w.post("tgt"))                                  # 900 m away: not yet
        for x in range(700, 100, -20):
            w.t += 1
            w.post("off")
            ans = w.post("tgt", x, 72)
        cp = ans["cps"][0]
        self.assertEqual((cp["limit"], cp["mine"], w.post("off")["cps"][0]["mine"]), (50, False, True))
        for x in range(100, 40, -20):
            w.t += 1
            w.post("off")
            w.post("tgt", x, 72)
        st = w.signal()                                                         # no need to be in front at a checkpoint
        self.assertEqual((st["cp"], st["kmh"], st["limit"], st["level"]), (True, 72, 50, 1))
        w.book.cancel("off", w.t)
        w.add("off2", "Officer C", duty=True, x=500.0)
        for _ in range(12):
            w.t += 2
            w.post("off")
            w.post("off2", 500)
        with self.assertRaisesRegex(ValueError, "close by"):
            w.book.checkpoint("off2", True, w.live, w.t, w.r, ok)
        for i in range(8):                                                      # driving away ends it
            w.t += 2
            w.post("off", i * 40, 72)
        self.assertEqual(w.book.cps, {})
        w.go(20, (0, 0))
        with self.assertRaisesRegex(ValueError, "wait 5 minutes"):
            w.book.checkpoint("off", True, w.live, w.t, w.r, ok)

    def test_turning_yourself_in(self):
        w = World()
        w.go(20)
        with self.assertRaisesRegex(ValueError, "not wanted"):
            w.book.turnin("tgt", w.live, w.t, w.r)
        w.live["tgt"]["cwanted"] = 2
        self.assertEqual(w.book.turnin("tgt", w.live, w.t, w.r), {"act": "turnin"})
        with self.assertRaisesRegex(ValueError, "sent already"):
            w.book.turnin("tgt", w.live, w.t, w.r)
        w.t += 100
        w.go(20)
        w.signal()
        with self.assertRaisesRegex(ValueError, "pull over"):
            w.book.turnin("tgt", w.live, w.t, w.r)

    def test_the_race_track_is_left_alone(self):
        w = World()
        w.go(20)
        w.book.grid = {(int(x // S.CELL), z): 0 for x in range(-90, 300, 30) for z in (-1, 0)}
        with self.assertRaisesRegex(ValueError, "race track"):
            w.signal(key=EA.name_key("Driver B"))
        with self.assertRaisesRegex(ValueError, "race track"):
            w.book.checkpoint("off", True, w.live, w.t, w.r, ok)
        w.live["tgt"]["cwanted"] = 1                                            # wanted: no hiding on the track
        self.assertEqual(w.signal()["phase"], "signal")
        w = World()
        w.go(20)
        w.book.checkpoint("off", True, w.live, w.t, w.r, ok)
        self.assertIn("cps", w.post("tgt"))
        w.book.grid = {(2, 0): 0, (2, -1): 0}                                   # the driver at x = 60 is on it, the officer not
        self.assertNotIn("cps", w.post("tgt"))
        w.book.cps["off"]["told"]["tgt"] = w.t - 30
        w.t += 2
        w.post("tgt", 60, 200)
        self.assertEqual(w.book._evidence("tgt", w.live["tgt"], w.book.cps["off"], w.t, w.r), (None, None, 0))

    def test_a_late_undo_leaves_a_new_stop_alone(self):
        w = World()
        w.stopped()
        old, _ = w.decide("warn")
        new = {"id": "new", "off": "off2", "tgt": "tgt", "phase": "signal"}
        w.book.stops["new"], w.book.by["tgt"] = new, "new"
        w.book.undo(old)
        self.assertEqual((w.book.by["tgt"], w.book.stops[old["id"]]["phase"], "off" in w.book.by), ("new", "over", False))

    def test_a_refused_star_is_no_star(self):
        w = World()
        w.stopped()
        w.go(4, (40, 0), (None, 90))
        item = w.book.due()[0]
        w.book.handed(item, False)
        w.t += 2
        v = w.post("off")["stop"]
        self.assertEqual((v["phase"], v["wanted"], v["stars"]), ("chase", 0, 0))

    def test_500_drivers_stay_cheap(self):
        import time
        w = World()
        for i in range(500):
            w.add("p%d" % i, "Driver %d" % i, x=float(i * 40), z=float((i % 7) * 30))
            w.book.apps["p%d" % i] = w.t
        t = time.perf_counter()
        for i in range(500):
            w.post("p%d" % i)
            if i % 10 == 0:
                w.post("off")
        self.assertLess(time.perf_counter() - t, 1.5)


class ShapeTests(unittest.TestCase):
    def test_the_item(self):
        pk = "0" * 32
        ok_ = {"act": "fine", "target": "Driver B", "target_pk": pk, "level": 2, "pay": 999}
        self.assertEqual(EA.validate("rp_stop", ok_)[1], {"act": "fine", "target": "Driver B", "target_pk": pk, "level": 2})
        self.assertEqual(EA.validate("rp_stop", {"act": "turnin", "target": "x"})[1], {"act": "turnin"})
        self.assertEqual(EA.describe("rp_stop", ok_), "Police stop: Driver B, fine")
        self.assertEqual(EA.describe("rp_stop", {"act": "turnin"}), "Police stop: turned in")
        for bad in ({}, {"act": "rob"}, {"act": ["fine"]}, dict(ok_, level=4), dict(ok_, target_pk="x"), {"act": "warn"},
                    {"act": "rate", "target": "A", "target_pk": pk, "stars": 6}):
            with self.assertRaises(ValueError):
                EA.validate("rp_stop", bad)
        with self.assertRaises(ValueError):
            EA.validate_user("rp_stop", ok_)                                    # never from an app or a page


def cfg(rows=None):
    c = P2.cfg(rows=[])
    c["police_stops"] = {"changes": [dict(ROW)] if rows is None else rows}
    return c


class CareerTests(unittest.TestCase):
    def stop(self, c, act, who=A, to=B, **kw):
        p = dict({"act": act}, **kw)
        if to:
            p.update(target=P2.NAMES[to], target_pk=E.private_key(to))
        return c.act(who, "rp_stop", p)

    def test_off_nothing_changes(self):
        c = P2.Career(cfg([]))
        self.assertEqual(c.refused(A, "rp_stop", {"act": "warn", "target_pk": E.private_key(B)}), "police stops are not open yet")
        r = c.result()
        self.assertNotIn("stops", c.rp(A)["police"])
        self.assertNotIn("police_stops", E.private_doc(r, c.c)["shop"])
        c2 = P2.Career(P2.cfg(rows=[]))
        c2.c.pop("police_stops", None)
        self.assertEqual(json.dumps(E.private_doc(c2.result(c.t), c2.c), sort_keys=True, default=str),
                         json.dumps(E.private_doc(r, c.c), sort_keys=True, default=str))

    def test_a_warning_a_fine_and_the_reward(self):
        c = P2.Career(cfg())
        a0, b0 = c.p(A)["money"], c.p(B)["money"]
        e, msg = self.stop(c, "warn")
        self.assertEqual((e["pay"], msg), (60, "Police stop: Driver B got a warning. \u20ac60 for you."))
        e, _ = self.stop(c, "fine", level=3)
        self.assertEqual((e["fine"], e["points"], e["pay"]), (300, 1, 0))       # paid once a day for the same driver
        self.assertEqual((c.p(A)["money"] - a0, c.p(B)["money"] - b0), (60, -300))
        self.assertEqual(c.rp(B)["licence"]["points"], 11)
        self.assertIn("no more fines", c.refused(A, "rp_stop", {"act": "fine", "level": 1, "target": "Driver B",
                                                                "target_pk": E.private_key(B)}))
        self.stop(c, "letgo")                                                   # always possible
        s = c.rp(A)["police"]["stops"]
        self.assertEqual((s["made"], s["today"], s["paid_today"], s["recent"][0]["act"]), (3, 3, 1, "letgo"))
        self.assertEqual(c.rp(B)["police"]["stops"]["recent"][1], {"at": s["recent"][1]["at"], "role": "driver",
                                                                   "driver": "Officer A", "act": "fine", "fine": 300, "pay": 0})
        doc = E.private_doc(c.result(), c.c)["shop"]["police_stops"]
        self.assertEqual((doc["enabled"], doc["reward"]), (True, 60))
        self.assertNotIn("police stop", json.dumps(E.export_doc(c.result(), c.c)))     # nobody else reads about it

    def test_the_daily_pay_cap(self):
        c = P2.Career(cfg([dict(ROW, reward_day=1, stops_day=2)]), who=(A, B, C3))
        self.assertEqual(self.stop(c, "warn")[0]["pay"], 60)
        self.assertEqual(self.stop(c, "warn", to=C3)[0]["pay"], 0)
        self.assertIn("that is the limit", c.refused(A, "rp_stop", {"act": "warn", "target": "x", "target_pk": E.private_key(B)}))

    def test_driving_off_gives_a_star_and_an_arrest_clears_it(self):
        c = P2.Career(cfg())
        self.assertEqual(c.rp(B)["wanted_stars"], 0)
        _, msg = self.stop(c, "fled")
        self.assertEqual((msg, c.rp(B)["wanted_stars"]), ("Driver B drove off: 1 more star.", 1))
        c.act(A, "rp_bust", {"target": "Driver B", "target_pk": E.private_key(B), "stars": 3})
        self.assertEqual(c.rp(B)["wanted_stars"], 0)
        e, _ = self.stop(c, "rate", who=B, to=A, stars=5)                       # an arrest can be rated
        self.assertEqual(e["stars"], 5)
        self.stop(c, "fled")
        self.stop(c, "fled")
        self.assertIn("no more stars", c.refused(A, "rp_stop", {"act": "fled", "target": "x", "target_pk": E.private_key(B)}))

    def test_driving_off_during_an_evo_event_is_nothing(self):
        c = P2.Career(cfg())
        self.stop(c, "fled")
        t = c.t
        c.entries.append({"sig": "act|1", "type": "activity", "ts": E.now_ts(t - 60), "end": E.now_ts(t + 60), "sid": B,
                          "driver": "Driver B", "kind": "RACE", "aid": "1"})
        self.assertEqual(c.rp(B)["wanted_stars"], 0)

    def test_a_fine_during_an_evo_event_is_void(self):
        c = P2.Career(cfg())
        m = c.p(B)["money"]
        self.stop(c, "fine", level=3)
        self.assertEqual(m - c.p(B)["money"], 300)
        t = c.t
        c.entries.append({"sig": "act|1", "type": "activity", "ts": E.now_ts(t - 60), "end": E.now_ts(t + 60), "sid": B,
                          "driver": "Driver B", "kind": "RACE", "aid": "1"})
        self.assertGreaterEqual(c.p(B)["money"], m)
        s = c.rp(B)["police"]["stops"]["recent"][0]
        self.assertEqual((s["act"], s["fine"]), ("letgo", 0))

    def test_a_mistyped_block_is_off_not_a_crash(self):
        for bad in ("x", 5, [], None, {"changes": "x"}, {"changes": [None, 5, {"from": 1}]}):
            c = P2.Career(dict(cfg([]), police_stops=bad))
            self.assertEqual(c.refused(A, "rp_stop", {"act": "turnin"}), "police stops are not open yet", bad)
            self.assertNotIn("police_stops", E.private_doc(c.result(), c.c)["shop"])

    def test_turning_yourself_in(self):
        c = P2.Career(cfg())
        self.assertEqual(c.refused(B, "rp_stop", {"act": "turnin"}), "you are not wanted")
        self.stop(c, "fled")
        m = c.p(B)["money"]
        e, _ = self.stop(c, "turnin", who=B, to=None)
        self.assertEqual((e["fine"], m - c.p(B)["money"], c.rp(B)["wanted_stars"]), (180, 180, 0))
        self.assertEqual(c.rp(B)["police"]["busted"], 0)                        # it is no bust

    def test_ratings(self):
        c = P2.Career(cfg())
        self.assertIn("no stop to rate", c.refused(B, "rp_stop", {"act": "rate", "stars": 5, "target": "x",
                                                                  "target_pk": E.private_key(A)}))
        for n in (5, 4, 2):
            self.stop(c, "warn")
            self.stop(c, "rate", who=B, to=A, stars=n)
            self.assertIn("no stop to rate", c.refused(B, "rp_stop", {"act": "rate", "stars": 5, "target": "x",
                                                                      "target_pk": E.private_key(A)}))
            s = c.rp(A)["police"]["stops"]
            self.assertEqual(s["rating"], None if n != 2 else 3.7)
        self.assertNotIn("Driver B gave", json.dumps(c.rp(A)))

    def test_the_officer_and_the_new_driver(self):
        c = P2.Career(cfg([dict(ROW, shield_xp=5000)]))
        self.assertIn("new here", c.refused(A, "rp_stop", {"act": "warn", "target": "x", "target_pk": E.private_key(B)}))
        c = P2.Career(cfg())
        self.assertEqual(c.refused(A, "rp_stop", {"act": "warn", "target": "x", "target_pk": E.private_key(A)}),
                         "this driver is not in roleplay")
        self.stop(c, "fled", who=B, to=A)                                       # a wanted officer cannot work
        self.assertEqual(c.refused(A, "rp_stop", {"act": "warn", "target": "x", "target_pk": E.private_key(B)}),
                         "you are wanted yourself")

    def test_the_same_ledger_folds_the_same(self):
        c = P2.Career(cfg())
        for act, kw in (("warn", {}), ("fled", {}), ("fine", {"level": 1})):
            self.stop(c, act, **kw)
        one = json.dumps(E.private_doc(c.result(), c.c), sort_keys=True, default=str)
        c.entries = json.loads(json.dumps(c.entries))
        self.assertEqual(one, json.dumps(E.private_doc(c.result(), c.c), sort_keys=True, default=str))
        for bad in ({"act": "rob"}, {"fine": -5}, {"target": 7}, {"pay": 1.5}):
            self.assertFalse(E._entry_ok(dict(c.entries[-1], **bad)), bad)

    def test_a_missing_module_is_the_pause(self):
        c = cfg()
        self.assertIn("evo_stops", E._required62(c, E._epoch(P2.T0)))
        self.assertNotIn("evo_stops", E._required62(cfg([]), E._epoch(P2.T0)))

    def test_config_rows(self):
        a, b = {"police_stops": {"changes": [ROW]}}, {"police_stops": {"changes": [dict(ROW, reward=1)]}}
        self.assertEqual(S.config_rows(a, a), [])
        self.assertEqual(S.config_rows(a, b), [f"POLICE STOPS ROW EDITED: {P2.FROM}"])
        self.assertEqual(S.config_rows(a, {}), [f"POLICE STOPS ROW REMOVED: {P2.FROM}"])


if __name__ == "__main__":
    unittest.main()
