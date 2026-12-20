"""2026-12-20 (6.2) freeroam_board.py on EVO 0.10 log lines + the car_lines health counter (CARS_RENT 3.4 / 4,
PHYSICS_PACKS 5.9 and 6.1 test 5, INTEGRATION_62 2.4) + mods / shared_errors in freeroam_health.json (K49).

- car_lines counts a 0.9 "RequestPlayerCar preset_..." line, "RequestPlayerCar ks_caterham_485_csr_mech_2" and a
  "connected (true) on car" line; refusals ("was rejected", "incorrect car content") and "Allowed Cars:" count 0;
- an invented "Spawned preset_supramkiv_mech_2" counts in car_lines_new_shape (the preset is in the server's
  cars.json, dirname(dirname(log_path))/cars.json); without that file the key is null;
- 0.10 lines (Creating Car, Car [guid] #N for driver, garage START + Destroying Car By ID, By ConnectionID, Build
  release) count 0 and the Tracker turns them into no new entry type;
- nothing of a line (no id, no name) is stored in the health dict.
Synthetic lines only; Steam IDs below are made up. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_board_010 -q
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FB = _load("freeroam_board_b1_010", os.path.join(HERE, "freeroam_board.py"))
_PACKS = os.path.join(HERE, "fixtures62", "fixtures_packs62.json")
if not os.path.exists(_PACKS):
    _PACKS = os.path.join(HERE, "..", "release62", "packs", "fixtures_packs62.json")
with open(_PACKS, encoding="utf-8") as _f:
    CARS_JSON = json.load(_f)["cars_json_0102"]
SID = "76561190000000777"
TS = "[2026-12-20 20:15:01.123]"

LINES_09 = [f"{TS} [C:3|G:0] RequestPlayerCar preset_supramkiv_mech_1",
            f"{TS} [C:4|G:0] RequestPlayerCar ks_caterham_485_csr_mech_2",
            f"{TS} [C:3|G:0] {SID} connected (true) on car ks_toyota_supra_mkiv"]
LINES_SKIP = [f"{TS} [C:5|G:0] connection {SID} was rejected: incorrect car content preset_supramkiv_mech_2",
              f"{TS} incorrect car content preset_ae86_mech_2",
              f"{TS} Allowed Cars: preset_supramkiv_mech_1, preset_ae86_mech_2"]
LINES_010 = [f"{TS} [ServerVehicleSystem][1f2e3d4c5b6a] Creating Car (Driver Seven\t{SID})",
             f"{TS} Car [1f2e3d4c5b6a] #0 for driver Driver Seven [{SID}]",
             f"{TS} [C:3|G:0] [FreeRoamRemote][FreeRoamActivityCommand_START:FreeRoamActivity_GARAGE][Lobby: 0 Activity: 1]",
             f"{TS} [ServerVehicleSystem] Destroying Car(0) By ID",
             f"{TS} [ServerVehicleSystem][9a8b7c6d5e4f] Creating Car (Driver Seven\t{SID})",
             f"{TS} Car [9a8b7c6d5e4f] #0 for driver Driver Seven [{SID}]",
             f"{TS} [ServerVehicleSystem] Destroying Car(0) By ConnectionID (3)",
             f"{TS} Build release 0.10.2"]
NEW_SHAPE = f"{TS} [C:3|G:0] Spawned preset_supramkiv_mech_2"


class TestCarLines(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="b1_board_")
        self.addCleanup(shutil.rmtree, self.root, True)
        os.makedirs(os.path.join(self.root, "serverConfig"))
        self.log = os.path.join(self.root, "serverConfig", "nssm-service.log")
        with open(self.log, "w", encoding="utf-8") as f:
            f.write("")

    def _cars(self):
        with open(os.path.join(self.root, "cars.json"), "w", encoding="utf-8") as f:
            json.dump(CARS_JSON, f)

    def _scan(self, lines, presets="auto"):
        can = FB.Canary(FB.presets_of(self.log) if presets == "auto" else presets)
        for ln in lines:
            can.line(ln)
        return can

    def test_counts(self):
        self._cars()
        can = self._scan(LINES_09 + LINES_SKIP + LINES_010 + [NEW_SHAPE])
        self.assertEqual(can.cars["car_lines"], 3)
        self.assertEqual(can.cars["car_lines_new_shape"], 1)

    def test_each_line_alone(self):
        self._cars()
        for ln in LINES_09:
            self.assertEqual(self._scan([ln]).cars, {"car_lines": 1, "car_lines_new_shape": 0}, ln)
        for ln in LINES_SKIP + LINES_010:
            self.assertEqual(self._scan([ln]).cars, {"car_lines": 0, "car_lines_new_shape": 0}, ln)
        self.assertEqual(self._scan([NEW_SHAPE]).cars, {"car_lines": 0, "car_lines_new_shape": 1})
        # an exact name only: a longer token is no preset
        self.assertEqual(self._scan([f"{TS} Spawned preset_supramkiv_mech_21"]).cars["car_lines_new_shape"], 0)
        # a RequestPlayerCar id outside [A-Za-z0-9_]{1,60} is no car line
        self.assertEqual(self._scan([f"{TS} RequestPlayerCar bad-id!"]).cars["car_lines"], 0)

    def test_no_cars_json_new_shape_null(self):
        can = self._scan(LINES_09 + [NEW_SHAPE])
        self.assertEqual(can.cars, {"car_lines": 3, "car_lines_new_shape": None})
        h = FB.health_update({}, can, [], "2026-12-20 20:16:00", log=lambda m: None)
        self.assertIsNone(h["car_lines_new_shape"])
        self.assertIn("car_lines_new_shape", h)
        self.assertEqual(h["car_lines"], 3)

    def test_presets_reload_on_mtime(self):
        self._cars()
        a = FB.presets_of(self.log)
        self.assertIn("preset_supramkiv_mech_2", a)
        with open(os.path.join(self.root, "cars.json"), "w", encoding="utf-8") as f:
            json.dump({"cars": [{"name": "preset_new_mech_1"}]}, f)
        st = os.stat(os.path.join(self.root, "cars.json"))
        os.utime(os.path.join(self.root, "cars.json"), ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        b = FB.presets_of(self.log)
        self.assertEqual(b, frozenset({"preset_new_mech_1"}))
        os.remove(os.path.join(self.root, "cars.json"))
        self.assertIsNone(FB.presets_of(self.log))

    def test_health_totals_and_times_no_ids(self):
        self._cars()
        h = {}
        h = FB.health_update(h, self._scan(LINES_09 + [NEW_SHAPE]), [], "2026-12-20 20:16:00", log=lambda m: None)
        self.assertEqual((h["car_lines"], h["car_lines_last_at"]), (3, "2026-12-20 20:16:00"))
        self.assertEqual((h["car_lines_new_shape"], h["car_lines_new_shape_last_at"]), (1, "2026-12-20 20:16:00"))
        h = FB.health_update(h, self._scan(LINES_010), [{"type": "run", "ts": "2026-12-20 20:17:00"}],
                             "2026-12-20 20:17:00", log=lambda m: None)
        self.assertEqual((h["car_lines"], h["car_lines_last_at"]), (3, "2026-12-20 20:16:00"))   # kept, not re-stamped
        self.assertEqual(h["car_lines_new_shape"], 1)
        text = json.dumps(h)
        for bad in ("preset_", "ks_", SID, "Driver Seven", "1f2e3d4c5b6a"):
            self.assertNotIn(bad, text)

    def test_health_keys_start_empty(self):
        h = FB.health_update({}, FB.Canary(), [], "2026-12-20 20:00:00", log=lambda m: None)
        self.assertEqual(h["car_lines"], 0)
        self.assertIsNone(h["car_lines_last_at"])
        self.assertIsNone(h["car_lines_new_shape"])

    def test_tracker_makes_no_car_entry_on_010_lines(self):
        tr = FB.Tracker({}, log=lambda m: None, sids={})
        for ln in LINES_010:
            tr.feed(ln)
        out = tr.take()
        self.assertTrue(all(e.get("type") in ("run", "launch", "race", "activity") for e in out), out)
        self.assertFalse(any("car" in e and e["car"] for e in out))


class TestCareerHealth(unittest.TestCase):
    def test_mods_and_shared_errors_from_the_last_recompute(self):
        fake = types.SimpleNamespace(LAST_HEALTH={"mods": {"evo_cars": "0123456789abcdef"}, "shared_errors": 2})
        h = FB.career_health({}, fake)
        self.assertEqual(h["mods"], {"evo_cars": "0123456789ab"})
        self.assertEqual(h["shared_errors"], 2)

    def test_no_recompute_yet_keeps_the_file_values(self):
        h = FB.career_health({"mods": {"evo_crews": "aaaaaaaaaaaa"}, "shared_errors": 1},
                             types.SimpleNamespace(LAST_HEALTH=None))
        self.assertEqual(h, {"mods": {"evo_crews": "aaaaaaaaaaaa"}, "shared_errors": 1})
        self.assertEqual(FB.career_health({}, None), {"mods": {}, "shared_errors": 0})


if __name__ == "__main__":
    unittest.main()
