"""evo_fuelprice.py (real station prices for EVO Roleplay refuels), 2026-12-20. No network: a fake API."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evo_fuelprice as F  # noqa: E402

KEY = "12345678-90ab-cdef-1234-567890abcdef"     # made up


class FakeWorld:
    playable = (0.0, 0.0, 10000.0, 10000.0)

    @staticmethod
    def from_latlon(lat, lng):
        return ((lng - 6.95) * 70000.0, -(lat - 50.35) * 111000.0)

    @staticmethod
    def to_latlon(x, z):
        return (50.35 - z / 111000.0, 6.95 + x / 70000.0)


def st(i, x, z, open_=True, e5=1.799):
    lat, lng = FakeWorld.to_latlon(x, z)
    return {"id": f"id-{i:03d}", "name": f"Station {i}", "brand": "BRAND", "street": "Hauptstr.", "houseNumber": str(i),
            "place": "Dorf", "lat": lat, "lng": lng, "isOpen": open_, "e5": e5, "e10": 1.739, "diesel": 1.659}


class FakeApi:
    def __init__(self, stations):
        self.stations = stations
        self.calls = []
        self.fail = None

    def __call__(self, endpoint, params, key):
        self.calls.append((endpoint, dict(params), key))
        if self.fail:
            raise self.fail
        if endpoint == "list.php":
            return {"ok": True, "license": "CC BY 4.0", "status": "ok", "stations": self.stations}
        if endpoint == "prices.php":
            ids = params["ids"].split(",")
            return {"ok": True, "prices": {i: {"status": "open", "e5": 1.899, "e10": 1.839, "diesel": 1.759} for i in ids}}
        return {"ok": False, "message": "parameter error"}


class FuelPriceTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="fuelprice-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def key(self, k=KEY):
        with open(os.path.join(self.dir, F.KEY_FILE), "w", encoding="utf-8") as f:
            f.write(k + "\n")

    def fetcher(self, api):
        return F.Fetcher(self.dir, get=api, rand=lambda: 0.5)

    def test_no_key_or_no_demand_means_no_request(self):
        api = FakeApi([st(1, 5000, 5000)])
        f = self.fetcher(api)
        F.touch_demand(self.dir, now=1000)
        self.assertEqual(f.tick(1000, FakeWorld()), "")                  # no key
        self.key("not-a-key")
        self.assertEqual(F.read_key(self.dir), "")
        self.assertEqual(f.tick(1000, FakeWorld()), "")
        self.key()
        self.assertEqual(f.tick(1000 + F.DEMAND_S + 1, FakeWorld()), "")  # nobody played roleplay for an hour
        self.assertEqual(api.calls, [])

    def test_stations_once_then_prices_on_demand_and_never_too_often(self):
        stations = [st(i, 5000 + i * 100, 5000) for i in range(25)]
        api = FakeApi(stations)
        f = self.fetcher(api)
        self.key()
        F.touch_demand(self.dir, now=1000)
        self.assertEqual(f.tick(1000, FakeWorld()), "stations")
        self.assertEqual(api.calls[0][0], "list.php")
        self.assertLessEqual(api.calls[0][1]["rad"], 25)
        rows = F._load(os.path.join(self.dir, F.STATIONS_FILE), {})["stations"]
        self.assertEqual(len(rows), F.MAX_STATIONS)
        self.assertEqual(f.tick(1060, FakeWorld()), "")                  # prices not due yet
        t = 1000 + F.REFRESH_S + 300
        F.touch_demand(self.dir, now=t)
        got = [f.tick(t + i * 61, FakeWorld()) for i in range(3)]
        self.assertEqual(got, ["prices", "prices", ""])                  # 20 stations = 2 calls a minute apart
        pcalls = [c for c in api.calls if c[0] == "prices.php"]
        self.assertTrue(all(len(c[1]["ids"].split(",")) <= 10 for c in pcalls))
        self.assertEqual(len({i for c in pcalls for i in c[1]["ids"].split(",")}), 20)
        prices = F._load(os.path.join(self.dir, F.PRICES_FILE), {})
        self.assertEqual(prices["at"], t + 61)
        self.assertEqual(prices["prices"]["id-000"]["e5"], 1.899)

    def test_the_key_stays_out_of_files_and_errors(self):
        api = FakeApi([st(1, 5000, 5000)])
        f = self.fetcher(api)
        self.key()
        F.touch_demand(self.dir, now=1000)
        f.tick(1000, FakeWorld())
        api.fail = OSError("boom " + "x" * 10)
        t = 1000 + F.REFRESH_S + 400
        F.touch_demand(self.dir, now=t)
        self.assertEqual(f.tick(t, FakeWorld()), "")
        self.assertTrue(f.last_error)
        self.assertNotIn(KEY, f.last_error)
        self.assertEqual(f.tick(t + 60, FakeWorld()), "")                # backing off: no request
        self.assertEqual(len(api.calls), 2)
        for name in os.listdir(self.dir):
            if name != F.KEY_FILE:
                with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
                    self.assertNotIn(KEY, fh.read(), name)

    def test_price_near_takes_the_nearest_open_fresh_price(self):
        stations = F.station_rows([st(1, 1000, 0, e5=1.799), st(2, 2500, 0, e5=1.699), st(3, 300, 0, open_=False, e5=1.5),
                                   dict(st(4, 200, 0), e5=False)], FakeWorld(), (0, 0))
        prices = {"at": 10000, "prices": {s["id"]: {"status": "closed" if s["id"] == "id-003" else "open",
                                                     "e5": {"id-001": 1.799, "id-002": 1.699, "id-003": 1.5}.get(s["id"], False)}
                                           for s in stations}}
        v, info = F.price_near(0, 0, 10100, stations=stations, prices=prices)
        self.assertEqual((v, info["id"]), (1.799, "id-001"))            # closed and no-E5 stations skipped
        self.assertAlmostEqual(info["km"], 1.0, places=1)
        self.assertIsNone(F.price_near(9000, 0, 10100, stations=stations, prices=prices))     # nothing within 3 km
        self.assertIsNone(F.price_near(0, 0, 10000 + F.FRESH_S + 1, stations=stations, prices=prices))  # too old

    def test_table_for_the_app(self):
        api = FakeApi([st(1, 5000, 5000), st(2, 6000, 5000, open_=False)])
        f = self.fetcher(api)
        self.key()
        F.touch_demand(self.dir, now=1000)
        f.tick(1000, FakeWorld())
        tb = F.table(1100, self.dir)
        self.assertEqual([r["name"] for r in tb["stations"]], ["Station 1"])
        self.assertEqual(tb["attribution"], F.ATTRIBUTION)
        self.assertIsNone(F.table(1000 + F.FRESH_S + 1, self.dir))
        self.assertNotIn("lat", tb["stations"][0])


    def test_board_tick_reads_the_world_file_and_says_what_it_did(self):
        import json
        with open(os.path.join(self.dir, "eifel_world.json"), "w", encoding="utf-8") as f:
            json.dump({"calibration": {}, "playable_estimate": {"game_x": [0, 10000], "game_z": [0, 10000]}, "roads": []}, f)
        lines, state = [], {}
        api = FakeApi([st(1, 5000, 5000)])
        self.assertEqual(F.board_tick(state, self.dir, now=1000, log=lines.append, get=api), "")   # no key: nothing
        self.assertEqual(state, {})
        self.key()
        F.touch_demand(self.dir, now=1000)
        self.assertEqual(F.board_tick(state, self.dir, now=1000, log=lines.append, get=api), "stations")
        self.assertEqual(state["geo"].playable, (0, 0, 10000, 10000))
        self.assertEqual(lines, ["fuel prices: stations updated (request 1)"])
        api.fail = ValueError("Invalid API key")
        F.touch_demand(self.dir, now=1000 + F.REFRESH_S + 400)
        F.board_tick(state, self.dir, now=1000 + F.REFRESH_S + 400, log=lines.append, get=api)
        self.assertTrue(lines[-1].startswith("fuel prices: ValueError"))
        self.assertTrue(all(KEY not in ln for ln in lines))


if __name__ == "__main__":
    unittest.main()
