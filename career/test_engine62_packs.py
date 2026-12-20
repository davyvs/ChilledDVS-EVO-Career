"""2026-12-20 (6.2) B1 engine: the packs core (PHYSICS_PACKS 5.5 "core", review finding 2; INTEGRATION_62 2.4).

The private garage row is a whitelist: {id, name, class, price, paid, starter} in that order (6.1's keys and order),
plus `finishes` while rent is live. Whatever else a shop row carries (CARS's rent, a later release's variants,
presets or proof) never reaches evo_private.json. The 6.1 bytes themselves are pinned by test_engine62_order (R0).
Steam IDs below are made up. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_engine62_packs -q
"""
import copy
import importlib.util
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.join(os.path.dirname(HERE), "stage")
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E = _load("evo_career_b1_packs", os.path.join(HERE, "evo_career.py"))
with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as _f:
    RAW = json.load(_f)                 # never printed

S1 = "76561190000000801"
T0 = E._epoch("2026-12-21 10:00:00")
SUPRA = "ks_toyota_supra_mkiv"
KEYS61 = ["id", "name", "class", "price", "paid", "starter"]


def cfg(rent=False):
    raw = copy.deepcopy(RAW)
    raw["rent"] = {"enabled": rent, "start": "2026-12-21 00:00:00" if rent else ""}
    raw["progress"] = {"enabled": False, "start": ""}
    raw["challenges"] = {"enabled": False, "start": ""}
    raw["police2"] = {"changes": []}
    c = E.merged_config(raw)
    c["new_route"] = {"money": 100000, "xp": 10}
    return c


def _quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


def garage(c, shop_patch=None):
    entries = [{"sig": "run|pk|0", "type": "run", "ts": E.now_ts(T0 - 600), "kind": "TIMEATTACK", "aid": "2200",
                "sid": S1, "driver": "Pack One", "ms": 100000}]
    r = _quiet(E.compute, entries, c, None, T0)
    entry, _ = _quiet(E.check_action, r, c, S1, "buy_car", {"car": SUPRA}, T0 + 60)
    entries.append(entry)
    if shop_patch is None:
        r = _quiet(E.compute, entries, c, None, T0 + 120)
        return E.private_doc(r, c)["players"][E.private_key(S1)]["garage"]
    real = E.shop

    def fat_shop(c_):
        sh = copy.deepcopy(real(c_))
        for x in sh["cars"].values():
            x.update(shop_patch)
        return sh

    with mock.patch.object(E, "shop", side_effect=fat_shop):
        r = _quiet(E.compute, entries, c, None, T0 + 120)
        return E.private_doc(r, c)["players"][E.private_key(S1)]["garage"]


class TestGarageRows(unittest.TestCase):
    def test_whitelist_order_and_values(self):
        g = garage(cfg())
        self.assertEqual([list(x) for x in g], [KEYS61])
        self.assertEqual((g[0]["id"], g[0]["name"], g[0]["class"], g[0]["price"], g[0]["starter"]),
                         (SUPRA, "Toyota Supra (Mk IV)", "sports", 15000, False))

    def test_extra_shop_keys_never_reach_the_row(self):
        g = garage(cfg(), {"rent": 150, "variants": [{"key": "drift"}], "presets": ["x"], "proof": {"log": 1}})
        self.assertEqual([list(x) for x in g], [KEYS61])

    def test_rent_on_adds_only_finishes(self):
        g = garage(cfg(rent=True))
        self.assertEqual([list(x) for x in g], [KEYS61 + ["finishes"]])
        self.assertNotIn("rent", g[0])

    def test_unknown_car_row(self):
        sh = E.shop(cfg())
        row = E._garage_row(sh, "gone_car_1", 999, {"starter": None})
        self.assertEqual(row, {"id": "gone_car_1", "name": "gone_car_1", "class": "", "price": 0, "paid": 999,
                               "starter": False})

    @unittest.skipUnless(os.path.isfile(os.path.join(STAGE, "evo_career.py")), "no frozen 6.1 engine")
    def test_same_row_as_61_today(self):
        E61 = _load("evo_career_b1_packs61", os.path.join(STAGE, "evo_career.py"))
        c61 = E61.merged_config(copy.deepcopy(RAW))
        c61["new_route"] = {"money": 100000, "xp": 10}
        entries = [{"sig": "run|pk|0", "type": "run", "ts": E.now_ts(T0 - 600), "kind": "TIMEATTACK", "aid": "2200",
                    "sid": S1, "driver": "Pack One", "ms": 100000}]
        r = _quiet(E61.compute, entries, c61, None, T0)
        entry, _ = _quiet(E61.check_action, r, c61, S1, "buy_car", {"car": SUPRA}, T0 + 60)
        r = _quiet(E61.compute, entries + [entry], c61, None, T0 + 120)
        g61 = E61.private_doc(r, c61)["players"][E61.private_key(S1)]["garage"]
        self.assertEqual(json.dumps(g61), json.dumps(garage(cfg())))


if __name__ == "__main__":
    unittest.main()
