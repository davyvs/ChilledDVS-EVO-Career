"""Tests for evo_rp.py (EVO Roleplay 6.0 rules). Small fake worlds; the real-world block runs only when evo_world.py
and eifel_world.json sit next to this file.  python -B test_evo_rp.py"""
import ast
import copy
import json
import math
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_rp as R  # noqa: E402

DAY = "2026-12-20"
ON = {"enabled": True, "jobs": {"enabled": True}, "cameras": {"enabled": True, "average": {"enabled": True}},
      "licence": {"enabled": True}, "fuel": {"enabled": True}, "police": {"enabled": True}, "map": {"enabled": True}}


# ------------------------------------------------------------------------------------------------ fake world
def fake_world_dict():
    roads, nid, rid = [], 1000, 1
    for k in range(9):                                   # residential grid every 500 m, 0..4000
        v = float(k * 500)
        for horiz in (True, False):
            pts = [[float(x), v] if horiz else [v, float(x)] for x in range(0, 4001, 250)]
            roads.append({"id": rid, "c": 6, "sp": 50, "sps": "v", "ow": 0, "pts": pts,
                          "n": list(range(nid, nid + len(pts)))})
            rid += 1
            nid += len(pts)
    # B 1: two ways joined at node 5008 along z = 4500 (4 km, 100 km/h) -> one chained average section
    a = [[float(x), 4500.0] for x in range(0, 2001, 250)]
    b = [[float(x), 4500.0] for x in range(2000, 4001, 250)]
    roads.append({"id": 900, "c": 2, "sp": 100, "sps": "o", "ow": 0, "pts": a, "n": list(range(5000, 5009)),
                  "ref": "B 1"})
    roads.append({"id": 901, "c": 2, "sp": 100, "sps": "o", "ow": 0, "pts": b, "n": list(range(5008, 5017)),
                  "ref": "B 1"})
    # L 2: 2 km at 70 along x = 4500
    roads.append({"id": 902, "c": 3, "sp": 70, "sps": "o", "ow": 0,
                  "pts": [[4500.0, float(z)] for z in range(0, 2001, 250)], "n": list(range(6000, 6009)),
                  "ref": "L 2"})
    # too slow / oneway / too short: never a section
    roads.append({"id": 903, "c": 3, "sp": 50, "ow": 0, "pts": [[4700.0, 0.0], [4700.0, 3000.0]], "n": [7000, 7001],
                  "ref": "L 3"})
    roads.append({"id": 904, "c": 2, "sp": 100, "ow": 1, "pts": [[4600.0, 0.0], [4600.0, 3000.0]], "n": [7100, 7101],
                  "ref": "B 4"})
    roads.append({"id": 905, "c": 3, "sp": 100, "ow": 0, "pts": [[4300.0, 0.0], [4300.0, 1000.0]], "n": [7200, 7201],
                  "ref": "L 5"})
    places = [{"name": "Alpha", "kind": "village", "x": 500.0, "z": 500.0},
              {"name": "Bravo", "kind": "village", "x": 2000.0, "z": 2000.0},
              {"name": "Charlie", "kind": "village", "x": 3500.0, "z": 1000.0},
              {"name": "Delta", "kind": "village", "x": 1000.0, "z": 3500.0},
              {"name": "Echo", "kind": "hamlet", "x": 3500.0, "z": 3500.0},
              {"name": "Townsend", "kind": "town", "x": 2000.0, "z": 1000.0},
              {"name": "Faraway", "kind": "village", "x": 9000.0, "z": 9000.0}]
    kinds = ["bakery", "restaurant", "pharmacy", "hotel", "guest house", "garage", "parts shop", "shop",
             "supermarket", "florist", "viewpoint", "attraction", "snack bar", "cafe", "pub", "car wash"]
    pois = []
    for i, kind in enumerate(kinds):                     # 30 m off a grid road
        x, z = 500.0 + (i % 4) * 1000.0, 1000.0 * (i // 4) + 30.0
        pois.append({"id": f"P{i}", "kind": kind, "x": x, "z": z, "village": "Alpha",
                     "label": f"{kind.capitalize()} in Alpha"})
    pois.append({"id": "Pfar", "kind": "bakery", "x": 9000.0, "z": 100.0, "village": "Faraway", "label": "x"})
    pois.append({"id": "Pwood", "kind": "viewpoint", "x": 250.0, "z": 250.0, "village": "Alpha", "label": "y"})
    return {"version": 1, "attribution": "test", "cell_m": 50,
            "playable_estimate": {"game_x": [-200.0, 4800.0], "game_z": [-200.0, 4800.0]},
            "roads": roads, "places": places, "pois": pois,
            "fuel": [{"id": "F1", "name": "Fuel station Bravo", "x": 2000.0, "z": 2020.0, "village": "Bravo"}],
            "cameras": [{"id": "C1", "x": 1500.0, "z": 1000.0, "limit": 50, "dir": [1.0, 0.0], "village": "Townsend",
                         "road": "K 1"}]}


class FakeWorld:
    """The 3.1 interface bits evo_rp uses: attributes + route_km (manhattan) + limit_at."""

    def __init__(self, d):
        self.data = d
        self.roads, self.places, self.pois = d["roads"], d["places"], d["pois"]
        self.fuel, self.cameras = d["fuel"], d["cameras"]
        self.route_calls = 0

    def route_km(self, a, b):
        self.route_calls += 1
        return (abs(a[0] - b[0]) + abs(a[1] - b[1])) / 1000.0

    def limit_at(self, x, z, heading=None):
        return 100 if abs(z - 4500) < 20 else 50


def drive(pts, kmh, t0, dt=0.1):
    """Samples (t, x, z, kmh, heading) along a polyline at constant speed; returns (samples, t_end)."""
    out, t = [], t0
    step = kmh / 3.6 * dt
    for (ax, az), (bx, bz) in zip(pts, pts[1:]):
        n = max(1, int(math.hypot(bx - ax, bz - az) / step))
        h = math.atan2(bz - az, bx - ax)
        for i in range(n):
            u = i / n
            out.append((t, ax + u * (bx - ax), az + u * (bz - az), kmh, h))
            t += dt
    out.append((t, pts[-1][0], pts[-1][1], kmh, out[-1][4] if out else 0.0))
    return out, t + dt


def smooth(x0, x1, z, kmh, t0, acc=2.0, dt=0.1):
    """Eastward from x0 to x1 starting and ending at 0 km/h, accelerating/braking at acc m/s^2."""
    out, t, x, v, vmax = [], t0, float(x0), 0.0, kmh / 3.6
    while x < x1 - 0.05:
        brake_d = v * v / (2 * acc)
        v = max(0.3, v - acc * dt) if x1 - x <= brake_d else min(vmax, v + acc * dt)
        x = min(float(x1), x + v * dt)
        t += dt
        out.append((t, x, z, v * 3.6, 0.0))
    out.append((t + dt, float(x1), z, 0.0, 0.0))
    return out, t + 2 * dt


def stand(x, z, secs, t0, dt=0.1, h=0.0):
    n = int(round(secs / dt))
    return [(t0 + i * dt, x, z, 0.0, h) for i in range(n + 1)], t0 + (n + 1) * dt


def walk(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, f"{path}.{k}")
            yield path + "." + k, v
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, f"{path}[{i}]")


# ------------------------------------------------------------------------------------------------ tests
class TestConfig(unittest.TestCase):
    def test_every_enabled_flag_is_off(self):
        flags = [(p, v) for p, v in walk(R.DEFAULTS) if p.endswith(".enabled")]
        self.assertGreaterEqual(len(flags), 8)
        self.assertTrue(all(v is False for _p, v in flags), flags)
        self.assertFalse(R.is_on({}))
        self.assertFalse(R.is_on(None, "jobs"))

    def test_proposed_matches_defaults(self):
        with open(os.path.join(HERE, "PROPOSED_ROLEPLAY.json"), encoding="utf-8") as f:
            doc = json.load(f)
        blk = doc["roleplay"]
        self.assertTrue(blk["_why"])
        for k in ("jobs", "cameras", "fines", "wanted", "licence", "fuel", "police", "map"):
            self.assertTrue(blk[k].get("_why"), k)

        def strip(o):
            if isinstance(o, dict):
                return {k: strip(v) for k, v in o.items() if not k.startswith("_") and k != "enabled"}
            if isinstance(o, list):
                return [strip(v) for v in o]
            return o
        want = strip(R.DEFAULTS)
        if "active" not in blk["cameras"]:      # 2026-12-20 (6.1) new in the code; goes into the proposal with 6.1
            want["cameras"].pop("active")
        for k in ("sick_below", "dirty_max_stars"):     # 2026-12-20 taxi 2.0: new in the code, not in the old proposal
            if k not in blk["jobs"].get("comfort", {}):
                want["jobs"]["comfort"].pop(k)
        self.assertEqual(strip(blk), want)                       # the proposal IS the code default (numbers)
        r = R.rules(blk)
        self.assertTrue(all(v is True for p, v in walk(r) if p.endswith(".enabled")))
        self.assertNotIn("_why", r["jobs"])

    def test_rules_merge_and_changes(self):
        career = {"currency": "EUR", "roleplay": {"enabled": True, "fuel": {"price_per_l": 2.0},
                                                  "changes": [{"from": "2026-12-25", "fuel": {"price_per_l": 2.5}},
                                                              {"from": "2026-12-22", "jobs": {"daily_cap": 10}}]}}
        r = R.rules(career)
        self.assertTrue(r["enabled"])
        self.assertEqual(r["fuel"]["price_per_l"], 2.0)
        self.assertEqual(r["fuel"]["tow_fee"], 180)              # untouched keys keep the default
        self.assertEqual(r["jobs"]["daily_cap"], 25)
        self.assertEqual(R.rules(career, "2026-12-22")["jobs"]["daily_cap"], 10)
        self.assertEqual(R.rules(career, "2026-12-24")["fuel"]["price_per_l"], 2.0)
        self.assertEqual(R.rules(career, "2026-12-25")["fuel"]["price_per_l"], 2.5)
        self.assertIs(R.rules(r), r)                             # a Rules passes straight through
        r25 = R.rules(r, "2026-12-25")                           # ... or re-merges for another day
        self.assertEqual(r25["fuel"]["price_per_l"], 2.5)
        self.assertEqual(R.DEFAULTS["fuel"]["price_per_l"], 1.89)        # DEFAULTS never mutated
        self.assertEqual(R.fuel_cost(10, career), 20)
        real = {"routes_total": 17, "ranks": [], "enabled": True, "map": {"enabled": True}}   # no roleplay block
        self.assertFalse(R.is_on(real))
        self.assertFalse(R.is_on(real, "map"))

    def test_module_is_pure_stdlib(self):
        with open(os.path.join(HERE, "evo_rp.py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        mods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                mods.add((node.module or "").split(".")[0])
        # 2026-12-20 (6.1) + array (built into the interpreter): compact samples of the driven road chains
        self.assertLessEqual(mods, {"array", "calendar", "copy", "datetime", "hashlib", "json", "math"}, mods)


class TestJobs(unittest.TestCase):
    def setUp(self):
        self.d = fake_world_dict()
        self.w = FakeWorld(self.d)

    def test_off_means_no_jobs(self):
        self.assertEqual(R.make_jobs(self.w, {}, DAY, "k"), [])
        self.assertEqual(R.make_jobs(self.w, {"enabled": True}, DAY, "k"), [])
        self.assertEqual(R.make_jobs(self.w, {"jobs": {"enabled": True}}, DAY, "k"), [])
        jobs = R.make_jobs(self.w, ON, DAY, "k")
        self.assertIsNone(R.job_by_id(self.w, {}, jobs[0]["id"], "k"))

    def test_board_shape_and_determinism(self):
        jobs = R.make_jobs(self.w, ON, DAY, "k1")
        self.assertEqual(jobs, R.make_jobs(FakeWorld(fake_world_dict()), ON, DAY, "k1"))   # fresh world, same jobs
        kinds = [j["kind"] for j in jobs]
        self.assertEqual(kinds.count("delivery"), 12)
        self.assertEqual(kinds.count("taxi"), 12)
        self.assertEqual(kinds.count("convoy"), 3)
        self.assertEqual(len({j["id"] for j in jobs}), len(jobs))
        taxis = [j for j in jobs if j["kind"] == "taxi"]
        self.assertEqual([j["night"] for j in taxis], [False] * 6 + [True] * 6)
        box = (-200, 4800)
        stop_ids = {p["id"] for p in self.d["pois"]} | {"V:" + p["name"] for p in self.d["places"]}
        for j in jobs:
            json.dumps(j)
            self.assertEqual(j["day"], DAY)
            p = R.parse_job_id(j["id"])
            self.assertEqual((p["day"], p["kind"], p["index"]), (DAY, j["kind"], j["index"]))
            self.assertTrue(1 <= len(j["drops"]) <= (3 if j["kind"] == "delivery" else 2 if j["kind"] == "convoy"
                                                     else 1))
            ids = [j["pickup"]["id"]] + [s["id"] for s in j["drops"]]
            self.assertEqual(len(ids), len(set(ids)))
            for s in [j["pickup"]] + j["drops"]:
                self.assertIn(s["id"], stop_ids)
                self.assertNotIn(s["id"], ("Pfar", "Pwood", "V:Faraway"))          # outside / off-road
                self.assertTrue(box[0] <= s["x"] <= box[1] and box[0] <= s["z"] <= box[1])
                on_road = (abs(s["x"] / 500 - round(s["x"] / 500)) < 1e-6 or abs(s["z"] / 500 - round(s["z"] / 500))
                           < 1e-6 or abs(s["z"] - 4500) < 1e-6 or abs(s["x"] - 4500) < 1e-6)
                self.assertTrue(on_road, s)                                         # snapped onto a road
            self.assertEqual(j["route_src"], "road")
            self.assertGreater(j["route_km"], 0)
            self.assertGreater(j["base_pay"], 0)
            self.assertGreater(j["time_limit_s"], 120)
            self.assertTrue(j["title"] and j["line"])
            self.assertIn("EUR", R.job_text(j))
        pick = [j for j in jobs if j["kind"] == "delivery"][0]
        self.assertTrue(pick["pickup"]["kind"] in R.CARGO[pick["cargo"]]["from"])

    def test_drivers_differ_but_convoys_are_shared(self):
        a, b = R.make_jobs(self.w, ON, DAY, "driverA"), R.make_jobs(self.w, ON, DAY, "driverB")
        conv = lambda js: [j for j in js if j["kind"] == "convoy"]          # noqa: E731
        self.assertEqual(conv(a), conv(b))
        self.assertNotEqual([j["id"] for j in a if j["kind"] != "convoy"], [j["id"] for j in b if j["kind"] != "convoy"])
        self.assertNotEqual([j["id"] for j in a], [j["id"] for j in R.make_jobs(self.w, ON, "2026-12-21", "driverA")])

    def test_job_by_id_round_trip_and_rejects(self):
        jobs = R.make_jobs(self.w, ON, DAY, "kk")
        for j in jobs:
            self.assertEqual(R.job_by_id(FakeWorld(fake_world_dict()), ON, j["id"], "kk"), j)
        dj = [j for j in jobs if j["kind"] == "delivery"][0]
        self.assertIsNone(R.job_by_id(self.w, ON, dj["id"], "someone-else"))       # not offered to that driver
        cj = [j for j in jobs if j["kind"] == "convoy"][0]
        self.assertEqual(R.job_by_id(self.w, ON, cj["id"], "someone-else"), cj)    # convoys are for everybody
        bad = dj["id"][:-4] + ("0000" if not dj["id"].endswith("0000") else "1111")
        self.assertIsNone(R.job_by_id(self.w, ON, bad, "kk"))                       # check does not match
        self.assertIsNone(R.job_by_id(self.w, ON, R._job_id(DAY, "delivery", 99, "abcd"), "kk"))
        salted = copy.deepcopy(ON)
        salted["salt"] = "new"
        self.assertIsNone(R.job_by_id(self.w, salted, dj["id"], "kk"))             # reshuffled board
        fast = R.job_by_id(self.w, ON, dj["id"], "kk", routes=False)
        self.assertEqual(fast["route_src"], "line")

    def test_parse_job_id(self):
        self.assertEqual(R.parse_job_id("rp1-20261220-D03-7f2a"),
                         {"day": "2026-12-20", "kind": "delivery", "index": 3, "check": "7f2a"})
        self.assertEqual(R.parse_job_id("rp1-20261220-T12-0000")["kind"], "taxi")
        self.assertEqual(R.parse_job_id("rp1-20261220-C01-ffff")["kind"], "convoy")
        for bad in (None, "", "rp1-20261220-D03", "rp2-20261220-D03-7f2a", "rp1-20261320-D03-7f2a",
                    "rp1-2026122-D03-7f2a", "rp1-20261220-X03-7f2a", "rp1-20261220-D3-7f2a", "rp1-20261220-D00-7f2a",
                    "rp1-20261220-D03-7F2A", "rp1-20261220-D03-7f2", "rp1-20261220-Dxx-7f2a", 12345):
            self.assertIsNone(R.parse_job_id(bad), bad)

    def test_no_route_world_uses_line(self):
        jobs = R.make_jobs(self.d, ON, DAY, "k")                   # a raw dict has no route_km
        self.assertTrue(jobs and all(j["route_src"] == "line" for j in jobs))

    def test_driver_key(self):
        k = R.driver_key_for("a" * 32)
        self.assertEqual(len(k), 16)
        self.assertEqual(k, R.driver_key_for("a" * 32))
        self.assertNotEqual(k, R.driver_key_for("b" * 32))

    def test_job_open_day_night(self):
        winter_21h = 1766260800 + 0            # 2025-12-20 20:00 UTC = 21:00 Brussels
        day_job, night_job = {"kind": "taxi", "night": False}, {"kind": "taxi", "night": True}
        self.assertTrue(R.job_open(night_job, winter_21h))
        self.assertFalse(R.job_open(day_job, winter_21h))
        self.assertTrue(R.job_open({"kind": "delivery"}, winter_21h))
        noon = winter_21h - 9 * 3600
        self.assertTrue(R.job_open(day_job, noon))
        self.assertFalse(R.job_open(night_job, noon))
        at_2005 = winter_21h - 55 * 60           # 20:05 Brussels: night, but a day fare gets 15 min of slack
        self.assertTrue(R.job_open(day_job, at_2005, slack_s=900))
        self.assertFalse(R.job_open(day_job, at_2005))


class TestTime(unittest.TestCase):
    def test_brussels_dst(self):
        # 2026: CEST from Sun 29 March 01:00 UTC to Sun 25 October 01:00 UTC
        import calendar
        start = calendar.timegm((2026, 3, 29, 1, 0, 0))
        end = calendar.timegm((2026, 10, 25, 1, 0, 0))
        self.assertEqual(R.brussels_offset_s(start - 1), 3600)
        self.assertEqual(R.brussels_offset_s(start), 7200)
        self.assertEqual(R.brussels_offset_s(end - 1), 7200)
        self.assertEqual(R.brussels_offset_s(end), 3600)
        self.assertEqual(R.brussels_time(calendar.timegm((2026, 7, 1, 18, 0, 0))), ("2026-07-01", 20.0))
        self.assertEqual(R.brussels_time(calendar.timegm((2026, 12, 31, 23, 30, 0))), ("2027-01-01", 0.5))
        self.assertTrue(R.is_night(calendar.timegm((2026, 7, 1, 18, 0, 0))))       # 20:00 CEST
        self.assertFalse(R.is_night(calendar.timegm((2026, 7, 1, 17, 59, 0))))     # 19:59 CEST
        self.assertTrue(R.is_night(calendar.timegm((2026, 12, 20, 4, 59, 0))))     # 05:59 CET
        self.assertFalse(R.is_night(calendar.timegm((2026, 12, 20, 5, 0, 0))))     # 06:00 CET


class TestPay(unittest.TestCase):
    def job(self, kind="delivery", km=10.0, drops=2, night=False, limit=1000):
        return {"id": "rp1-20261220-D01-abcd", "kind": kind, "day": DAY, "route_km": km, "night": night,
                "drops": [{}] * drops, "time_limit_s": limit}

    def test_delivery_base_and_bonuses(self):
        j = self.job()
        self.assertEqual(R.pay_for(j, {"secs": 900}, ON), 10 * 90 + 2 * 60)
        b = R.pay_breakdown(j, {"secs": 600, "chain": 2}, ON)            # 600 <= 70 % of 1000 -> +10 %
        self.assertEqual((b["base"], b["time_bonus"], b["chain"]), (1020, 102, 102))
        self.assertEqual(b["total"], 1020 + 102 + 102)
        self.assertEqual(R.pay_breakdown(j, {"secs": 900, "chain": 99}, ON)["chain"], 255)     # capped at 25 %
        for st in ("failed", "running", "abandoned"):
            self.assertEqual(R.pay_for(j, {"status": st, "secs": 300}, ON), 0)

    def test_taxi_night_and_stars(self):
        day = self.job("taxi", km=8.0, drops=1)
        self.assertEqual(R.pay_for(day, {"secs": 900, "stars": 3}, ON), 880)
        self.assertEqual(R.pay_for(day, {"secs": 900, "stars": 5}, ON), 880 + 220)
        self.assertEqual(R.pay_for(day, {"secs": 900, "stars": 1}, ON), 880 - 176)
        night = self.job("taxi", km=8.0, drops=1, night=True)
        self.assertEqual(R.pay_breakdown(night, {"secs": 900, "stars": 3}, ON)["base"], 1144)

    def test_convoy_bonus_needs_two(self):
        c = self.job("convoy", km=10.0, drops=1)
        self.assertEqual(R.pay_for(c, {"secs": 900, "convoy_finishers": 1}, ON), 960)
        self.assertEqual(R.pay_for(c, {"secs": 900, "convoy_finishers": 2}, ON), 960 + 192)

    def test_chain_count(self):
        done = [(0, 600), (700, 1300), (1400, 2000)]
        self.assertEqual(R.chain_count(done, 2100, ON), 3)
        self.assertEqual(R.chain_count(done, 2000 + 899, ON), 3)
        self.assertEqual(R.chain_count(done, 2000 + 15 * 60 + 1, ON), 0)            # gap > 15 min
        self.assertEqual(R.chain_count([(0, 600), (1600, 1800)], 1900, ON), 1)    # 600 -> 1600 breaks
        self.assertEqual(R.chain_count([], 100, ON), 0)
        self.assertEqual(R.chain_count([(3000, 3500)], 2000, ON), 0)               # later jobs never count

    def test_convoy_finishers(self):
        self.assertEqual(R.convoy_finishers([1000, 1500, 1900], 1000, ON), 3)
        self.assertEqual(R.convoy_finishers([1000, 1000 + 16 * 60], 1000, ON), 1)
        self.assertEqual(R.convoy_finishers([1, 2, 3, 4, 5], 3, ON), 3)            # max_drivers

    def test_check_result(self):
        j = self.job(km=10.0, limit=1000)
        self.assertEqual(R.check_result(j, {"secs": 600, "km": 11, "events": 0}, ON), (True, ""))
        self.assertFalse(R.check_result(j, {"secs": 200, "km": 11}, ON)[0])          # 180 km/h
        self.assertFalse(R.check_result(j, {"secs": 1100, "km": 11}, ON)[0])         # over time
        self.assertFalse(R.check_result(j, {"secs": 600, "km": 3}, ON)[0])           # not driven
        self.assertFalse(R.check_result(j, {"secs": 600, "stars": 5}, ON)[0])        # stars on a delivery
        self.assertFalse(R.check_result(j, {"secs": 0}, ON)[0])
        self.assertFalse(R.check_result(j, {"secs": 600, "events": -1}, ON)[0])
        t = self.job("taxi", km=5.0, drops=1, limit=1000)
        self.assertTrue(R.check_result(t, {"secs": 600, "stars": 4}, ON)[0])
        self.assertFalse(R.check_result(t, {"secs": 600, "stars": 6}, ON)[0])
        self.assertFalse(R.check_result(t, {"secs": 600}, ON)[0])

    def test_group_codes_and_action(self):
        code = R.make_group_code(b"\x00\x01\xfe\xff")
        self.assertTrue(R.valid_group_code(code))
        self.assertEqual(code, R.make_group_code(b"\x00\x01\xfe\xff"))
        for bad in ("", "ABC", "ABCDE", "AB0D", "abcd", None):
            self.assertFalse(R.valid_group_code(bad))
        a = R.job_action({"id": "rp1-20261220-C01-abcd"}, {"secs": 612.4, "km": 9.876, "stars": None,
                                                            "speeding_events": 2}, code)
        self.assertEqual(a, {"job_id": "rp1-20261220-C01-abcd", "secs": 612, "km": 9.88, "stars": None, "events": 2,
                             "group": code})
        self.assertNotIn("group", R.job_action({"id": "x"}, {"secs": 1}, "bad!"))


class TestJobRun(unittest.TestCase):
    def job(self, kind="delivery", limit=600):
        return {"id": "rp1-20261220-D01-abcd", "kind": kind, "day": DAY, "route_km": 1.0, "night": False,
                "time_limit_s": limit, "pickup": {"id": "P", "x": 0.0, "z": 0.0},
                "drops": [{"id": "A", "x": 1000.0, "z": 0.0}, {"id": "B", "x": 1000.0, "z": 500.0}]}

    def run_samples(self, run, samples, fuel=None):
        evs = []
        for s in samples:
            evs += run.feed(*s, fuel=fuel)
        return evs

    def test_full_delivery(self):
        run = R.JobRun(self.job(), ON, t0=0.0)
        self.assertEqual(run.stage(), "pickup")
        s, t = drive([[-300, 0], [0, 0]], 50, 0.0)
        ev = self.run_samples(run, s)
        self.assertNotIn("picked_up", [e["ev"] for e in ev])      # rolled through: no stop yet
        s, t = stand(0, 0, 3.2, t)
        ev = self.run_samples(run, s)
        self.assertIn("picked_up", [e["ev"] for e in ev])
        self.assertEqual(run.stage(), "drop 1 of 2")
        s, t = drive([[0, 0], [1000, 0]], 60, t)
        self.run_samples(run, s)
        s, t = stand(1000, 0, 3.2, t)
        self.assertIn("dropped", [e["ev"] for e in self.run_samples(run, s)])
        s, t = drive([[1000, 0], [1000, 500]], 60, t)
        self.run_samples(run, s)
        self.assertLess(run.time_left(t), 600)
        s, t = stand(1000, 495, 3.2, t)                          # within 25 m is enough
        self.assertIn("done", [e["ev"] for e in self.run_samples(run, s)])
        res = run.result()
        self.assertEqual(res["status"], "done")
        self.assertAlmostEqual(res["km"], 1.5, delta=0.02)
        self.assertAlmostEqual(res["km_total"], 1.8, delta=0.02)
        self.assertTrue(90 < res["secs"] < 100, res["secs"])     # 60 s + 3 s stop + 30 s + 3 s
        self.assertIsNone(res["stars"])
        self.assertEqual(run.feed(t + 1, 0, 0, 0), [])            # finished: ignores input

    def test_fail_reasons(self):
        run = R.JobRun(self.job(limit=60), ON, t0=0.0)
        s, t = stand(0, 0, 3.2, 0.0)
        self.run_samples(run, s)
        ev = run.feed(t + 61, 10, 0, 50)
        self.assertEqual(ev, [{"ev": "failed", "reason": "time"}])
        run = R.JobRun(self.job(), ON, t0=0.0)
        self.assertEqual(run.feed(1, 0, 0, 0, fuel=0.0), [{"ev": "failed", "reason": "out of fuel"}])
        run = R.JobRun(self.job(), ON, t0=0.0)
        run.feed(1.0, 0, 0, 50)
        self.assertEqual(run.feed(1.1, 900, 0, 50)[0]["reason"], "teleport")
        run = R.JobRun(self.job(), ON, t0=0.0)
        self.assertEqual(run.tick(1201)[0]["reason"], "abandoned")      # never reached the pickup
        run = R.JobRun(self.job("taxi"), ON, t0=0.0)
        self.assertEqual(run.tick(601)[0]["reason"], "passenger left")
        run = R.JobRun(self.job(), ON, t0=0.0)
        run.feed(1.0, 0, 0, 50)
        self.assertEqual(run.feed(700.0, 0, 0, 50)[0]["reason"], "abandoned")     # game closed for 10+ min
        run = R.JobRun(self.job(), ON, t0=0.0)
        self.assertEqual(run.cancel(5)[0]["reason"], "abandoned")
        self.assertEqual(run.result()["status"], "failed")

    def taxi_run(self, harsh):
        job = self.job("taxi", limit=900)
        job["drops"] = [{"id": "A", "x": 1000.0, "z": 0.0}]
        run = R.JobRun(job, ON, t0=0.0)
        s, t = stand(0, 0, 3.2, 0.0)
        self.run_samples(run, s)
        if harsh:                                             # brake 80 -> 0 in 1 s, three times
            for k in range(3):
                x0 = 100 + 300 * k
                s, t = drive([[x0 - 100, 0], [x0, 0]], 80, t)
                self.run_samples(run, s)
                for i in range(1, 11):
                    run.feed(t + i * 0.1, x0 + i, 0, 80 - 8 * i, 0.0)
                t += 3.5
        s, t = smooth(run._last[1], 1000, 0, 40, t)          # 2 m/s^2 up and down: comfortable
        self.run_samples(run, s)
        s, t = stand(1000, 0, 3.2, t)
        self.run_samples(run, s)
        return run.result()

    def test_taxi_comfort_stars(self):
        smooth = self.taxi_run(False)
        self.assertEqual((smooth["status"], smooth["stars"], smooth["comfort"]), ("done", 5, 100))
        rough = self.taxi_run(True)
        self.assertEqual(rough["status"], "done")
        self.assertLess(rough["comfort"], 100)
        self.assertLess(rough["stars"], 5)
        self.assertGreaterEqual(rough["harsh"], 3)

    def test_taxi_lateral_without_heading(self):
        job = self.job("taxi", limit=900)
        job["drops"] = [{"id": "A", "x": 5000.0, "z": 0.0}]
        run = R.JobRun(job, ON, t0=0.0)
        s, t = stand(0, 0, 3.2, 0.0)
        self.run_samples(run, s)
        # a tight circle (r = 20 m) at 60 km/h: ~14 m/s^2 sideways, no heading in the samples
        v, rr = 60 / 3.6, 20.0
        for i in range(60):
            a = v / rr * i * 0.1
            run.feed(t + i * 0.1, rr * math.sin(a), rr - rr * math.cos(a), 60, None)
        self.assertGreaterEqual(run.harsh, 1)

    def test_speeding_events_with_world_limit(self):
        world = FakeWorld(fake_world_dict())                  # 50 km/h off the B road
        run = R.JobRun(self.job(), ON, t0=0.0, world=world)
        s, t = stand(0, 0, 3.2, 0.0)
        self.run_samples(run, s)
        s, t = drive([[0, 0], [600, 0]], 75, t)               # 75 > 50 + 10 for ~29 s: one event
        ev = self.run_samples(run, s)
        self.assertEqual([e["ev"] for e in ev].count("speeding"), 1)
        s, t = drive([[600, 0], [700, 0]], 40, t)             # back under for > 2 s
        self.run_samples(run, s)
        s, t = drive([[700, 0], [1000, 0]], 90, t)
        self.run_samples(run, s)
        self.assertEqual(run.result()["speeding_events"], 2)


class TestCameras(unittest.TestCase):
    def setUp(self):
        self.w = FakeWorld(fake_world_dict())

    def feed(self, cw, samples):
        out = []
        for s in samples:
            out += cw.feed(*s)
        return out

    def test_off(self):
        cw = R.CameraWatch(self.w, {})
        s, _t = drive([[1000, 1000], [2000, 1000]], 120, 0.0)
        self.assertEqual(self.feed(cw, s), [])
        self.assertEqual(R.average_sections(self.w, {}), [])

    def test_fixed_camera(self):
        cw = R.CameraWatch(self.w, ON)
        s, t = drive([[1000, 1000], [2000, 1000]], 80, 0.0)      # eastward = the camera's inbound dir
        ev = self.feed(cw, s)
        self.assertEqual(len(ev), 1)
        e = ev[0]
        self.assertEqual((e["cam_id"], e["kind"], e["limit"], e["speed"], e["over"]), ("C1", "fixed", 50, 80, 30))
        self.assertEqual(R.fine_for(e["over"], ON), (180, 1))
        s, t = drive([[2000, 1000], [1000, 1000]], 80, t)        # westward: not measured
        self.assertEqual(self.feed(cw, s), [])
        s, t = drive([[1000, 1000], [2000, 1000]], 54, t)        # within the 5 km/h tolerance
        self.assertEqual(self.feed(cw, s), [])
        s, t = drive([[1000, 1005], [2000, 1005]], 70, t, dt=2.0)   # 39 m between samples: still caught
        self.assertEqual(len(self.feed(cw, s)), 1)
        s, t = drive([[1000, 1030], [2000, 1030]], 120, t)       # 30 m beside it: outside 12 m
        self.assertEqual(self.feed(cw, s), [])

    def test_speed_sent_with_one_decimal(self):
        """Review 20/12 (finding 13): the camera decides on the value it sends (1 decimal), so the career (speed >
        limit + tolerance) agrees with every flash the app shows: 55.3 is a fine, 55.04 (55.0 sent) is not."""
        cw = R.CameraWatch(self.w, ON)
        s, t = drive([[1000, 1000], [2000, 1000]], 55.3, 0.0)
        ev = self.feed(cw, s)
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["speed"], ev[0]["over"]), (55.3, 5))
        self.assertIsInstance(ev[0]["speed"], float)
        s, t = drive([[1000, 1000], [2000, 1000]], 55.04, t + 100)
        self.assertEqual(self.feed(cw, s), [])

    def test_one_decision_per_pass(self):
        cw = R.CameraWatch(self.w, ON)
        t = 0.0
        for x in (1490, 1495, 1499, 1499.5, 1501, 1503, 1505, 1510):     # creeping, many samples in 12 m
            cw.feed(t, x, 1000, 80)
            t += 0.1
        s, t = drive([[1510, 1000], [1530, 1000], [1495, 1000], [1520, 1000]], 80, t)   # wiggle without re-arming
        self.assertEqual(self.feed(cw, s), [])
        s, t = drive([[1520, 1000], [1600, 1000], [1400, 1000]], 80, t)   # > 40 m away re-arms (westward = no)
        self.assertEqual(self.feed(cw, s), [])
        s, t = drive([[1400, 1000], [1600, 1000]], 80, t)
        self.assertEqual(len(self.feed(cw, s)), 1)

    def test_teleport_no_fine(self):
        cw = R.CameraWatch(self.w, ON)
        cw.feed(0.0, 0, 1000, 200)
        self.assertEqual(cw.feed(0.1, 3000, 1000, 200), [])        # jumped across the camera

    def test_ahead(self):
        cw = R.CameraWatch(self.w, ON)
        a = cw.ahead(1300, 1000, 0.0)
        self.assertEqual((a["cam_id"], a["dist"], a["limit"]), ("C1", 200, 50))
        self.assertIsNone(cw.ahead(1300, 1000, math.pi))         # driving away
        self.assertIsNone(cw.ahead(1700, 1000, math.pi))         # towards it but against its direction
        self.assertIsNone(cw.ahead(1000, 1000, 0.0))             # 500 m: too far

    def test_auto_average_sections(self):
        secs = R.average_sections(self.w, ON)
        self.assertEqual([(s["id"], s["limit"], round(s["length_m"])) for s in secs],
                         [("A900", 100, 4000), ("A902", 70, 2000)])           # B 1 joined; slow/oneway/short not
        self.assertEqual(secs[0]["pts"][0], [0.0, 4500.0])
        self.assertEqual(secs[0]["pts"][-1], [4000.0, 4500.0])
        two = copy.deepcopy(ON)
        two["cameras"]["average"].update(auto=1)
        self.assertEqual(len(R.average_sections(self.w, two)), 1)
        cut = copy.deepcopy(ON)
        cut["cameras"]["average"].update(max_km=3.0)
        self.assertEqual(round(R.average_sections(self.w, cut)[0]["length_m"]), 3000)
        own = copy.deepcopy(ON)
        own["cameras"]["average"]["sections"] = [{"id": "S9", "pts": [[0, 0], [1000, 0]], "limit": 50}]
        self.assertEqual(R.average_sections(self.w, own)[0]["length_m"], 1000.0)
        noavg = copy.deepcopy(ON)
        noavg["cameras"]["average"]["enabled"] = False
        self.assertEqual(R.average_sections(self.w, noavg), [])

    def test_average_speed_fine(self):
        cw = R.CameraWatch(self.w, ON)
        s, t = drive([[-100, 4500], [4100, 4500]], 150, 0.0)
        ev = [e for e in self.feed(cw, s) if e["kind"] == "average"]
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["cam_id"], ev[0]["limit"]), ("A900", 100))
        self.assertAlmostEqual(ev[0]["speed"], 150, delta=2)
        s, t = drive([[4100, 4500], [-100, 4500]], 100, t + 60)  # back the other way at the limit: fine-free
        self.assertEqual([e for e in self.feed(cw, s) if e["kind"] == "average"], [])
        # speed up in the middle, average still under: no fine
        s1, t = drive([[-100, 4500], [2000, 4500]], 80, t + 60)
        s2, t = drive([[2000, 4500], [4100, 4500]], 115, t)
        self.assertEqual([e for e in self.feed(cw, s1 + s2) if e["kind"] == "average"], [])

    def test_average_cancelled_off_road(self):
        cw = R.CameraWatch(self.w, ON)
        s, t = drive([[-100, 4500], [1000, 4500], [1000, 4000], [3000, 4000], [3000, 4500], [4100, 4500]], 200, 0.)
        ev = []
        for smp in s:
            ev += cw.feed(*smp)
            if 1000 < smp[1] < 3000 and smp[2] == 4000:
                self.assertEqual(cw.average_status(smp[0]), [])
        self.assertEqual([e for e in ev if e["kind"] == "average"], [])
        s, t = drive([[-100, 4500], [1500, 4500]], 120, t + 60)
        self.feed(cw, s)
        st = cw.average_status(t)
        self.assertEqual(st[0]["id"], "A900")
        self.assertAlmostEqual(st[0]["avg_kmh"], 120, delta=3)


class TestFinesWantedLicence(unittest.TestCase):
    def test_fine_brackets(self):
        cases = {0: (0, 0), -5: (0, 0), 1: (40, 0), 10: (40, 0), 10.9: (40, 0), 11: (90, 1), 20: (90, 1),
                 21: (180, 1), 30: (180, 1), 31: (320, 2), 40: (320, 2), 41: (550, 3), 120: (550, 3)}
        for over, want in cases.items():
            self.assertEqual(R.fine_for(over, ON), want, over)
        self.assertEqual(R.fine_info(45, ON)["wanted"], 2)
        self.assertEqual(R.fine_info(35, ON)["wanted"], 1)
        self.assertEqual(R.fine_info(25, ON)["wanted"], 0)

    def test_wanted_level(self):
        t0 = 10000.0
        self.assertEqual(R.wanted_level([], t0, ON), 0)
        f = [{"t": t0, "over": 45}]
        self.assertEqual(R.wanted_level(f, t0, ON), 2)
        self.assertEqual(R.wanted_level(f, t0 + 599, ON), 2)
        self.assertEqual(R.wanted_level(f, t0 + 600, ON), 1)
        self.assertEqual(R.wanted_level(f, t0 + 1200, ON), 0)
        small = [(t0, 5), (t0 + 60, 8), (t0 + 120, 12)]           # 3 fines within 15 min: +1
        self.assertEqual(R.wanted_level(small, t0 + 130, ON), 1)
        self.assertEqual(R.wanted_level(small, t0 + 60 + 15 * 60 + 1, ON), 0)
        many = [{"t": t0, "over": 50}, {"t": t0 + 10, "over": 50}, {"t": t0 + 20, "speed": 100, "limit": 50}]
        self.assertEqual(R.wanted_level(many, t0 + 30, ON), 3)     # capped
        self.assertEqual(R.wanted_level(many, t0 + 30, ON, since=t0 + 20), 0)   # busted at t0+20: cleared
        self.assertEqual(R.wanted_level([{"t": t0 + 100, "wanted": 2}], t0, ON), 0)  # future fine ignored

    def test_licence(self):
        lic = R.Licence(ON)
        self.assertEqual(lic.points_on("2026-12-20"), 12)
        self.assertEqual(lic.fine(3, "2026-12-20"), 9)
        self.assertEqual(lic.points_on("2026-12-20"), 9)
        self.assertEqual(lic.points_on("2026-12-21"), 9)         # the 21st is not over yet
        self.assertEqual(lic.points_on("2026-12-23"), 11)        # 21st + 22nd clean
        self.assertEqual(lic.points_on("2027-01-30"), 12)        # capped
        self.assertEqual(lic.fine(0, "2026-12-23"), 11)          # a 0-point fine changes nothing
        self.assertEqual(lic.fine(11, "2026-12-23"), 0)
        self.assertTrue(lic.suspended)
        self.assertEqual(lic.points_on("2027-02-01"), 0)          # no clean days while suspended
        self.assertEqual(lic.fine(3, "2027-02-01"), 0)
        self.assertEqual(lic.course_passed("2027-02-01"), 6)
        self.assertFalse(lic.suspended)
        self.assertEqual(lic.points_on("2027-02-03"), 7)
        ev = [{"day": "2026-12-20", "kind": "fine", "points": 3}, {"day": "2026-12-20", "kind": "bust", "points": 2},
              {"day": "2026-12-22", "kind": "fine", "points": 7}, {"day": "bad", "kind": "fine", "points": 5}]
        lic = R.Licence.from_events(ev, ON, "2026-12-22")
        self.assertEqual(lic.points_on("2026-12-22"), 1)          # 12-3-2=7, +1 clean day (21st) = 8, -7 = 1
        self.assertFalse(lic.suspended)
        lic = R.Licence.from_events(ev + [{"day": "2026-12-22", "kind": "fine", "points": 1}], ON)
        self.assertTrue(lic.suspended)
        self.assertEqual(lic.to_dict("2026-12-25")["points"], 0)


class TestCourse(unittest.TestCase):
    def setUp(self):
        self.w = FakeWorld(fake_world_dict())

    def test_auto_course(self):
        c = R.course_for(self.w, ON)
        self.assertEqual(c["village"], "Townsend")
        self.assertGreaterEqual(len(c["checkpoints"]), 4)
        self.assertEqual(c["checkpoints"][0], c["checkpoints"][-1])
        for p in c["checkpoints"][:-1]:
            self.assertTrue(200 <= math.hypot(p[0] - 2000, p[1] - 1000) <= 700)
        self.assertEqual(c, R.course_for(FakeWorld(fake_world_dict()), ON))
        own = copy.deepcopy(ON)
        own["licence"]["course"] = {"checkpoints": [[0, 0], [500, 0], [500, 500]], "village": "Alpha"}
        c2 = R.course_for(self.w, own)
        self.assertEqual((c2["village"], c2["length_m"]), ("Alpha", 1000.0))
        named = copy.deepcopy(ON)
        named["licence"]["course"] = {"village": "Delta"}
        self.assertEqual(R.course_for(self.w, named)["village"], "Delta")

    def course(self):
        return {"id": "c", "checkpoints": [[0, 0], [500, 0], [500, 500]], "length_m": 1000.0, "limit_kmh": 50,
                "time_limit_s": 600, "radius_m": 20}

    def test_course_run(self):
        run = R.CourseRun(self.course(), ON, t0=0.0, world=self.w)
        s, t = drive([[-50, 0], [500, 0], [500, 500]], 45, 0.0)
        ev = []
        for smp in s:
            ev += run.feed(*smp)
        self.assertEqual([e["ev"] for e in ev], ["checkpoint", "checkpoint", "checkpoint", "done"])
        res = run.result()
        self.assertEqual((res["status"], res["events"]), ("done", 0))
        self.assertTrue(R.check_course(self.course(), res, ON)[0])
        run = R.CourseRun(self.course(), ON, t0=0.0, world=self.w)
        s, t = drive([[-50, 0], [500, 0]], 60, 0.0)                # 60 > 50 + 3 km/h
        for smp in s:
            run.feed(*smp)
        self.assertEqual((run.result()["status"], run.result()["reason"]), ("failed", "speeding"))
        run = R.CourseRun(self.course(), ON, t0=0.0)
        self.assertEqual(run.feed(601, 0, 0, 10)[0]["reason"], "time")
        self.assertFalse(R.check_course(self.course(), {"secs": 30, "events": 0}, ON)[0])    # 120 km/h average
        self.assertFalse(R.check_course(self.course(), {"secs": 100, "events": 1}, ON)[0])
        self.assertFalse(R.check_course(self.course(), {"secs": 700, "events": 0}, ON)[0])


class TestFuel(unittest.TestCase):
    def test_tank(self):
        tank = R.FuelTank(ON)
        self.assertIsNone(tank.pct)
        self.assertEqual(tank.read(35.0, 0.5), 0.0)              # first read: full, capacity 70
        self.assertEqual((tank.capacity, tank.litres), (70.0, 70.0))
        self.assertAlmostEqual(tank.read(34.5, 0.49), 0.5)
        self.assertAlmostEqual(tank.litres, 69.5)
        tank.read(60.0)                                           # game refill: ignored
        self.assertAlmostEqual(tank.litres, 69.5)
        tank.read(20.0)                                           # 40 L jump: a session reset, ignored
        self.assertAlmostEqual(tank.litres, 69.5)
        tank.read(19.0)
        self.assertAlmostEqual(tank.litres, 68.5)
        self.assertEqual(tank.quote(100), (1.5, 3))               # only room for 1.5 L: 2.835 -> EUR 3
        tank.add(50)
        self.assertEqual(tank.litres, 70.0)
        for g in range(19, -60, -1):                              # burn it dry
            tank.read(max(0, g))
        tank.read(0.0)
        self.assertGreater(tank.litres, 0)
        for _ in range(60):                                      # game keeps dropping (another session)...
            tank._last = 3.0
            tank.read(0.0)
        self.assertTrue(tank.empty)
        self.assertEqual(tank.tow(), 15.0)
        self.assertFalse(tank.empty)
        d = tank.to_dict()
        t2 = R.FuelTank.from_dict(json.loads(json.dumps(d)), ON)
        self.assertEqual((t2.capacity, t2.litres, t2.car), (70.0, 15.0, ""))

    def test_multiplier_default_and_car_change(self):
        cfg = copy.deepcopy(ON)
        cfg["fuel"]["burn_multiplier"] = 2.0
        tank = R.FuelTank(cfg, car="Supra")
        tank.read(60.0)                                           # no fraction: default tank 60 L
        self.assertEqual(tank.capacity, 60.0)
        tank.read(59.0)
        self.assertAlmostEqual(tank.litres, 58.0)
        tank.set_car("X-Bow")                                     # 58/60 full stays 96.7 % full
        tank.read(40.0, 0.8)
        self.assertEqual(tank.capacity, 50.0)
        self.assertAlmostEqual(tank.litres, 50.0 * 58 / 60)
        self.assertAlmostEqual(tank.pct, 96.666, places=2)

    def test_costs_and_station(self):
        w = FakeWorld(fake_world_dict())
        self.assertEqual(R.fuel_cost(10, ON), 19)                 # 18.90 -> 19
        self.assertEqual(R.fuel_cost(0, ON), 0)
        self.assertEqual(R.fuel_cost(100, ON), 189)
        self.assertEqual(R.tow_offer(ON), (180, 15))
        self.assertEqual(R.station_near(w, 2005, 2000, 0, ON)["id"], "F1")       # on the road beside it
        self.assertEqual(R.station_near(w, 2000, 2020, 3, ON)["id"], "F1")
        self.assertIsNone(R.station_near(w, 2000, 2000, 30, ON))                  # moving
        self.assertIsNone(R.station_near(w, 2100, 2000, 0, ON))                   # too far
        self.assertEqual(R.find_station(w, "F1")["name"], "Fuel station Bravo")
        self.assertIsNone(R.find_station(w, "F404"))


class TestPolice(unittest.TestCase):
    def test_eligible_and_duty(self):
        self.assertFalse(R.police_eligible({}, xp=9999)[0])
        self.assertEqual(R.police_eligible(ON, xp=300), (True, ""))
        self.assertIn("suspended", R.police_eligible(ON, suspended=True, xp=999)[1])
        self.assertIn("wanted", R.police_eligible(ON, wanted=1, xp=999)[1])
        self.assertIn("300", R.police_eligible(ON, xp=299)[1])
        duty = R.PoliceDuty(ON)
        self.assertEqual(duty.request(True, xp=100)[0], False)
        self.assertFalse(duty.on)
        self.assertEqual(duty.request(True, xp=500), (True, ""))
        self.assertEqual(duty.check(xp=500), [])
        self.assertEqual(duty.check(wanted=2, xp=500)[0]["ev"], "duty_off")
        self.assertFalse(duty.on)
        duty.request(True, xp=500)
        self.assertEqual(duty.request(False), (False, "off duty"))

    def tracks(self, officer_xz, stop_secs=6.0, target_moving=False):
        tgt = [(t * 0.5, t * 0.5 * 15, 0.0, 54.0, 0.0) for t in range(10)]          # driving east at 54 km/h
        x_stop, t_stop = tgt[-1][1], tgt[-1][0]
        n = int(stop_secs / 0.5)
        tgt += [(t_stop + (k + 1) * 0.5, x_stop, 0.0, 30.0 if target_moving else 2.0, 0.0) for k in range(n)]
        T = tgt[-1][0]
        off = [(T - 1 + k * 0.5, officer_xz[0], officer_xz[1], 0.0, 0.0) for k in range(3)]
        return off, tgt, x_stop

    def test_pullover(self):
        off, tgt, xs = self.tracks((0, 0))
        off = [(s[0], xs - 25, 0.0, 0.0, 0.0) for s in off]                         # 25 m behind
        self.assertEqual(R.pullover_check(off, tgt, ON), (True, ""))
        self.assertTrue(R.pullover_ok(off, tgt))
        front = [(s[0], xs + 25, 0.0, 0.0, 0.0) for s in off]                       # 25 m in front: no
        self.assertEqual(R.pullover_check(front, tgt, ON)[1], "pull up behind the car")
        near = [(s[0], xs + 10, 0.0, 0.0, 0.0) for s in off]                        # in front but within 15 m
        self.assertTrue(R.pullover_ok(near, tgt, ON))
        far = [(s[0], xs - 45, 0.0, 0.0, 0.0) for s in off]
        self.assertIn("too far", R.pullover_check(far, tgt, ON)[1])
        _o, short, xs2 = self.tracks((0, 0), stop_secs=3.0)
        self.assertIn("stopped for", R.pullover_check([(short[-1][0], xs2 - 20, 0, 0, 0)], short, ON)[1])
        _o, moving, xs3 = self.tracks((0, 0), target_moving=True)
        self.assertEqual(R.pullover_check([(moving[-1][0], xs3 - 20, 0, 0, 0)], moving, ON)[1],
                         "the car is still moving")
        stale = [(tgt[-1][0] - 10, xs - 20, 0.0, 0.0, 0.0)]
        self.assertIn("same moment", R.pullover_check(stale, tgt, ON)[1])
        self.assertFalse(R.pullover_ok([], tgt))
        dicts = [{"t": s[0], "x": s[1], "z": s[2], "speed": s[3]} for s in tgt]   # dict samples work too
        self.assertTrue(R.pullover_ok([{"t": tgt[-1][0], "x": xs - 20, "z": 0, "speed": 0}], dicts, ON))

    def test_bust_amounts(self):
        self.assertEqual(R.bust_amounts(0, ON), {"fine": 0, "points": 0, "officer_pay": 0})
        self.assertEqual(R.bust_amounts(1, ON), {"fine": 300, "points": 0, "officer_pay": 150})
        self.assertEqual(R.bust_amounts(2, ON), {"fine": 700, "points": 1, "officer_pay": 350})
        self.assertEqual(R.bust_amounts(3, ON), {"fine": 1200, "points": 2, "officer_pay": 600})
        self.assertEqual(R.bust_amounts(7, ON)["fine"], 1200)
        self.assertEqual(R.bust_allowed(9, 1, ON), (True, ""))
        self.assertFalse(R.bust_allowed(10, 0, ON)[0])
        self.assertFalse(R.bust_allowed(0, 2, ON)[0])


class TestMap(unittest.TestCase):
    def test_tracker(self):
        counted = {R.cell_id(x, 0) for x in range(0, 1000, 50)}          # 20 cells along z = 0
        ct = R.CellTracker(counted)
        self.assertEqual(ct.visit(10, 10), ["0:0"])
        new = ct.visit(260, 10)                                           # 250 m: filled in between
        self.assertEqual(new, ["1:0", "2:0", "3:0", "4:0", "5:0"])
        self.assertEqual(ct.visit(270, 10), [])
        self.assertEqual(ct.pct(), 30.0)
        ct.visit(5000, 5000)                                              # teleport: no fill, cell outside counted
        self.assertEqual(ct.pct(), 30.0)
        self.assertIn("100:100", ct.mine)
        ct.lift()
        self.assertEqual(ct.visit(990, 10), ["19:0"])                     # lifted: not joined
        got = ct.take(3)
        self.assertEqual(got, ["0:0", "1:0", "2:0"])
        ct.give_back(got)
        self.assertEqual(len(ct.take()), 8)
        self.assertEqual(ct.take(), [])
        ct.add(["6:0", "7:0"])
        self.assertEqual(ct.counted_mine(), 9)
        self.assertEqual(ct.visit(-1, -1), ["-1:-1"])
        self.assertEqual(R.cell_id(-0.1, 49.9), "-1:0")
        self.assertEqual(ct.tier(ON)["tier"], 2)                          # 45 %: Local + Regular

    def test_tiers(self):
        self.assertEqual(R.map_tier(0, ON), {"pct": 0.0, "tier": 0, "title": "",
                                             "next": {"pct": 10, "pay": 500, "title": "Local"}})
        t = R.map_tier(50, ON)
        self.assertEqual((t["tier"], t["title"], t["next"]["pay"]), (3, "Pathfinder", 8000))
        self.assertIsNone(R.map_tier(95, ON)["next"])
        self.assertEqual(sum(x["pay"] for x in R.tiers_reached(100, ON)), 500 + 1500 + 4000 + 8000 + 15000)
        self.assertEqual([x["n"] for x in R.tiers_reached(25, ON)], [1, 2])
        self.assertEqual(R.map_pct({"a", "b", "x"}, ["a", "b", "c", "d"]), 50.0)
        self.assertEqual(R.map_pct({"a"}, []), 0.0)


class TestHelpers(unittest.TestCase):
    def test_headings(self):
        self.assertAlmostEqual(R.heading_from_game(0.0), math.pi / 2)
        self.assertAlmostEqual(R.heading_from_velocity(0, 5), math.pi / 2)        # moving south
        self.assertAlmostEqual(R.heading_from_game(math.pi), -math.pi / 2)

    def test_texts_have_no_ids_or_secrets(self):
        import re
        blob = json.dumps([R.CARGO, R.CONVOY_CARGO, R.TAXI_LINES_DAY, R.TAXI_LINES_NIGHT, R.DEFAULTS])
        self.assertIsNone(re.search(r"7656119\d{10}", blob))
        self.assertIsNone(re.search(r"https?://", blob))


@unittest.skipUnless(os.path.isfile(os.path.join(HERE, "evo_world.py"))
                     and os.path.isfile(os.path.join(HERE, "eifel_world.json")), "evo_world.py / world file missing")
class TestRealWorld(unittest.TestCase):
    """The real Eifel world through evo_world.World (agent WORLD's module)."""

    @classmethod
    def setUpClass(cls):
        import evo_world
        cls.ew = evo_world
        cls.w = evo_world.load_world(os.path.join(HERE, "eifel_world.json"))

    def test_board_and_engine_rederive(self):
        t = time.time()
        jobs = R.make_jobs(self.w, ON, DAY, R.driver_key_for("x" * 32))
        took = time.time() - t
        self.assertEqual(len(jobs), 27)
        self.assertLess(took, 20)
        pe = self.w.data["playable_estimate"]
        for j in jobs:
            for s in [j["pickup"]] + j["drops"]:
                self.assertTrue(pe["game_x"][0] <= s["x"] <= pe["game_x"][1])
                self.assertTrue(pe["game_z"][0] <= s["z"] <= pe["game_z"][1])
            self.assertTrue(0.5 < j["route_km"] < 40, j["route_km"])
        engine_world = self.ew.load_world(os.path.join(HERE, "eifel_world.json"))
        j = jobs[4]
        self.assertEqual(R.job_by_id(engine_world, {"roleplay": ON}, j["id"], R.driver_key_for("x" * 32)), j)

    def test_drive_a_real_job(self):
        job = [j for j in R.make_jobs(self.w, ON, DAY, "real") if j["kind"] == "delivery"][0]
        stops = [job["pickup"]] + job["drops"]
        run = R.JobRun(job, ON, t0=0.0, world=self.w)
        t, x, z = 0.0, stops[0]["x"] - 100, stops[0]["z"]
        for s in stops:
            rt = self.w.route((x, z), (s["x"], s["z"]))
            self.assertIsNotNone(rt)
            smp, t = drive(rt.points + [[s["x"], s["z"]]], 60, t, dt=0.2)
            for p in smp:
                run.feed(*p)
            smp, t = stand(s["x"], s["z"], 3.4, t)
            for p in smp:
                run.feed(*p)
            x, z = s["x"], s["z"]
        res = run.result()
        self.assertEqual(res["status"], "done", res)
        ok, why = R.check_result(job, dict(res, stars=None, events=res["speeding_events"]), ON)
        self.assertTrue(ok, why)
        self.assertGreaterEqual(R.pay_for(job, res, ON), job["base_pay"])

    def test_real_cameras_course_and_cells(self):
        secs = R.average_sections(self.w, ON)
        self.assertEqual(len(secs), 3)
        self.assertTrue(all(1500 <= s["length_m"] <= 5000 and s["limit"] >= 70 for s in secs))
        c = R.course_for(self.w, ON)                 # 6.1: Adenau has no automatic loop on driven road (2 quadrants)
        self.assertIsNotNone(c)
        self.assertTrue(all(R.on_driven_road(self.w, x, z) for x, z in c["checkpoints"]), c)
        counted = self.ew.counted_cells(self.w)
        self.assertEqual(len(counted), 4703)
        some = sorted(counted)[0]
        cx, cz = (int(v) for v in some.split(":"))
        ct = R.CellTracker(counted)
        ct.visit(cx * 50 + 25, cz * 50 + 25)
        self.assertEqual(ct.counted_mine(), 1)
        self.assertEqual(R.cell_id(1234.5, -77.7), self.ew.cell_id(1234.5, -77.7))
        cw = R.CameraWatch(self.w, ON)                # 6.1: only the active cameras (on driven road, thinned out)
        self.assertEqual([cam["id"] for cam in cw.cams], [cam["id"] for cam in R.active_cameras(self.w, ON)])
        self.assertTrue(0 < len(cw.cams) < len(self.w.cameras))
        self.assertIsNotNone(R.station_near(self.w, self.w.fuel[0]["x"], self.w.fuel[0]["z"], 0, ON))



class TestGameMapCourse(unittest.TestCase):
    """Tester 2 (the owner 20/12): the licence course keeps to roads driven in EVO when there are enough of them."""

    def test_course_uses_driven_roads_and_falls_back(self):
        import evo_world as ew

        def ring(r, c, name):
            pts = [(round(r * math.cos(a * math.pi / 8), 1), round(r * math.sin(a * math.pi / 8), 1)) for a in range(17)]
            return {"pts": pts, "name": name, "c": c, "sp": 50}

        def radii(c):
            return {round(math.hypot(p[0], p[1])) for p in c["checkpoints"]}

        w = ew.make_test_world([ring(400, 6, "Innen"), ring(600, 5, "Aussen")], places=[("Dorf", 0, 0, "town")])
        self.assertEqual(radii(R.course_for(w, None)), {400})                 # no driven data: as before
        pts, cells = w.roads[1]["pts"], set()
        for (a, b), (x, y) in zip(pts[:-1], pts[1:]):
            cells |= set(ew.cells_between(a, b, x, y))
        w.set_game_cells(cells)                                               # learned while driving (this app only)
        self.assertEqual(radii(R.course_for(w, None)), {400})                 # ... does not move the course
        w.data["game_cells"] = sorted(cells)                                  # baked into the file (server has it too)
        self.assertEqual(radii(R.course_for(w, None)), {600})                 # only the driven ring
        w.data["game_cells"] = ["9999:9999"]                                  # nothing driven near the village
        self.assertIsNone(R.course_for(w, None))                              # 6.1: no course on undriven road


if __name__ == "__main__":
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        except Exception:
            pass
    unittest.main(verbosity=1)
