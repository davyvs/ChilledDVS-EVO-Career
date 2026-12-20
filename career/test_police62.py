"""2026-12-20 (6.2) Tests of evo_police2.py: the first flash of a session is a warning, fake plates, plate checks and
the impound (INTEGRATION_62 2.10 W, F, P, I, S; 2.6; K46, K51-K54). Pure: no file is written. Run single, at low
priority:
    python lowprio.py <stage62> python -m unittest test_police62 -q
"""
import copy
import importlib.util
import json
import os
import re
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures62")


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_tp62", os.path.join(HERE, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PO = _load("evo_police2")
EC = _load("evo_cars")


def fx(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def local(ts):
    return time.mktime(time.strptime(ts, "%Y-%m-%d %H:%M:%S"))


SHOP_FX = fx("cars_shop.json")
CLASSES = {k: {"name": v["name"], "price": v["price"]} for k, v in SHOP_FX["shop_classes"].items()}
CARS = {x["id"]: {"id": x["id"], "name": x["name"], "class": x["class"], "price": CLASSES[x["class"]]["price"]}
        for x in SHOP_FX["shop_cars_77"]}
SHOP = {"classes": CLASSES, "cars": CARS}
CMAP = EC.car_map(SHOP, {})
SHOP_P = fx("police2_shop.json")
ENT = fx("police2_entries.json")
CFG = SHOP_P["config"]
S = PO.settings(CFG)
T_WARN = local("2027-01-03 20:00:00")
T_PLATES = local("2027-01-10 20:00:00")
R_ON = PO.at(S, T_PLATES + 60)
SUPRA, BMW, AUDI = "ks_toyota_supra_mkiv", "ks_bmw_m4_gt3", "ks_audi_rs_3_sportback"


def bust(stars):
    """evo_rp.bust_amounts with the 6.1 police defaults (3 stars: €1,200, 2 points, €600 share)."""
    return {1: {"fine": 300, "points": 0, "officer_pay": 150}, 2: {"fine": 600, "points": 1, "officer_pay": 300},
            3: {"fine": 1200, "points": 2, "officer_pay": 600}}[stars]


def driver(**kw):
    p = {"money": 10000, "cars": {SUPRA: 15000, AUDI: 15000}, "starter": None, "fake": None, "fake_spans": [],
         "impounded": {}, "rules": True}
    p.update(kw)
    return p


H = 3600


class TestSettings(unittest.TestCase):
    def test_off_is_none(self):
        for c in ({}, None, [], {"police2": {}}, {"police2": {"changes": []}}, {"police2": {"changes": "x"}},
                  {"police2": {"changes": [{"from": "soon", "warning": True}, 5, None, {"warning": True}]}}):
            self.assertIsNone(PO.settings(c), c)
            self.assertEqual(PO.stamps(PO.settings(c), 2e9, 2e9 - 60, SUPRA), {})
            self.assertIsNone(PO.rules_doc(PO.settings(c), 2e9))
            self.assertEqual(PO.closing(PO.settings(c), 0, 3e9), [])

    def test_defaults_frozen(self):
        self.assertEqual(PO.DEFAULTS, SHOP_P["defaults"])
        self.assertEqual(PO.DEFAULTS, {"warning": False, "plates": False, "warn": {"gap_h": 2, "per_day": 3},
                                       "plate": {"price": 2500, "fine_stars": 3, "release_pct": 20,
                                                 "release_min": 500, "checks_per_day": 10,
                                                 "same_target_per_day": 1, "checked_per_day": 3}})

    def test_at_dated_rows(self):
        self.assertEqual(PO.at(S, T_WARN - 1), PO.DEFAULTS)
        self.assertEqual((PO.at(S, T_WARN)["warning"], PO.at(S, T_WARN)["plates"]), (True, False))
        self.assertEqual((PO.at(S, T_PLATES)["warning"], PO.at(S, T_PLATES)["plates"]), (True, True))
        a = PO.at(S, T_PLATES)
        a["plate"]["price"] = 1
        self.assertEqual(PO.at(S, T_PLATES)["plate"]["price"], 2500)          # a fresh dict each call
        self.assertEqual(PO.at(None, 5), PO.DEFAULTS)
        self.assertEqual(PO.at(S, None), PO.DEFAULTS)

    def test_bounds_and_merge(self):
        s = PO.settings({"police2": {"changes": [
            {"from": "2027-01-01 00:00:00", "warning": 1, "plates": "yes",
             "warn": {"gap_h": 0, "per_day": 99, "nope": 5},
             "plate": {"price": 10 ** 9, "fine_stars": 0, "release_pct": 101, "release_min": -5,
                       "checks_per_day": 2.5, "same_target_per_day": True, "checked_per_day": 51}}]}})
        r = PO.at(s, local("2027-01-02 00:00:00"))
        self.assertEqual((r["warning"], r["plates"]), (False, False))           # only real booleans switch
        self.assertEqual(r["warn"], {"gap_h": 1, "per_day": 10})
        self.assertEqual(r["plate"], {"price": 100000, "fine_stars": 1, "release_pct": 100, "release_min": 0,
                                      "checks_per_day": 10, "same_target_per_day": 1, "checked_per_day": 50})

    def test_row_order(self):
        s = PO.settings({"police2": {"changes": [
            {"from": "2027-01-05 00:00:00", "plate": {"price": 3000}},
            {"from": "2027-01-01 00:00:00", "plates": True, "plate": {"price": 2000}},
            {"from": "2027-01-05 00:00:00", "plate": {"price": 4000}}]}})
        self.assertEqual(PO.at(s, local("2027-01-02 00:00:00"))["plate"]["price"], 2000)
        self.assertEqual(PO.at(s, local("2027-01-05 00:00:00"))["plate"]["price"], 4000)   # same from: list order
        self.assertTrue(PO.at(s, local("2027-01-06 00:00:00"))["plates"])                  # earlier keys stay


class TestStamps(unittest.TestCase):
    def test_stamps(self):
        self.assertEqual(PO.stamps(S, T_WARN - 1, T_WARN - 600, SUPRA), {})
        self.assertEqual(PO.stamps(S, T_WARN + 10, T_WARN - 600, SUPRA), {"wc": True, "join_t": int(T_WARN - 600)})
        self.assertEqual(PO.stamps(S, T_WARN + 10, None, SUPRA), {"wc": True, "join_t": None})
        self.assertEqual(PO.stamps(S, T_WARN + 10, 0, SUPRA), {"wc": True, "join_t": None})
        self.assertEqual(PO.stamps(S, T_PLATES + 5, T_PLATES - 1.5, SUPRA),
                         {"wc": True, "join_t": int(T_PLATES - 1.5), "plate_car": SUPRA})
        for bad in (None, "", "has space", 5, "x" * 61):
            self.assertEqual(PO.stamps(S, T_PLATES + 5, None, bad)["plate_car"], "")
        e = ENT["rp_fine_plate"]
        self.assertEqual({k: e[k] for k in ("wc", "join_t", "plate_car")},
                         PO.stamps(S, e["t"] - 1, e["join_t"], SUPRA))
        e = ENT["rp_fine_no_join"]
        self.assertEqual(e["join_t"], None)
        self.assertNotIn("plate_car", e)                                     # plates were not on yet

    def test_later_rows_off(self):
        c = copy.deepcopy(CFG)
        c["police2"]["changes"] += SHOP_P["config_rows_later_off"]
        s = PO.settings(c)
        off = local("2027-02-01 20:00:00")
        self.assertEqual(PO.stamps(s, off - 1, None, SUPRA), {"wc": True, "join_t": None, "plate_car": SUPRA})
        self.assertEqual(PO.stamps(s, off, None, SUPRA), {})
        self.assertEqual(PO.closing(s, T_PLATES, off), [off])
        self.assertEqual(PO.closing(s, off, off + 9), [])                     # (t_old, t_new]
        self.assertEqual(PO.closing(s, None, off), [off])
        self.assertEqual(PO.closing(s, T_PLATES, off - 1), [])
        self.assertEqual(PO.closing(S, 0, 3e9), [])                           # never closed
        # releases stay open after plates close
        p = driver(impounded={SUPRA: {"paid": 15000, "at": "2027-01-10 21:05:00", "fee": 3000,
                                      "name": "Toyota Supra MKIV"}})
        self.assertEqual(PO.check_release(p, PO.at(s, off + 60), SUPRA)["fee"], 3000)
        with self.assertRaises(ValueError):
            PO.check_fit(driver(), SHOP, PO.at(s, off + 60), SUPRA, True, off + 60)
        with self.assertRaises(ValueError):
            PO.decide_plate(driver(), CMAP, SHOP, "Toyota Supra MKIV", off + 60, PO.at(s, off + 60), {}, bust, 0)

    def test_closing_twice(self):
        s = PO.settings({"police2": {"changes": [
            {"from": "2027-01-01 00:00:00", "plates": True}, {"from": "2027-01-02 00:00:00", "plates": False},
            {"from": "2027-01-03 00:00:00", "plates": True}, {"from": "2027-01-04 00:00:00", "plates": False},
            {"from": "2027-01-05 00:00:00", "plates": False}]}})
        self.assertEqual(PO.closing(s, 0, 3e9), [local("2027-01-02 00:00:00"), local("2027-01-04 00:00:00")])


class TestWarning(unittest.TestCase):
    def setUp(self):
        self.r = PO.at(S, T_PLATES)
        self.w = {}
        self.day = "2027-01-10"
        self.j1 = local("2027-01-10 19:58:02")

    def take(self, join, t, day=None):
        return PO.warn_take(self.w, join, t, day or self.day, self.r)

    def test_first_flash_of_a_session(self):
        self.assertTrue(self.take(self.j1, self.j1 + 500))
        self.assertFalse(self.take(self.j1, self.j1 + 900))                  # same session
        self.assertFalse(self.take(self.j1, self.j1 + 4 * H))                # still the same session, hours later
        j2 = self.j1 + 5 * H
        self.assertTrue(self.take(j2, j2 + 60))                              # a new session
        self.assertEqual(self.w["days"], {self.day: 2})
        self.assertEqual(self.w["sess"], [int(self.j1), int(j2)])
        self.assertEqual(len(self.w["last"]), 4)                             # every folded flash is recorded

    def test_garage_swap_is_one_session(self):
        # joins in a row with no leave between them give the same join_t (rp_nords_join_before), so no second warning
        self.assertTrue(self.take(self.j1, self.j1 + 100))
        self.assertFalse(self.take(self.j1, self.j1 + 400))

    def test_session_check_is_inclusive(self):
        self.assertTrue(self.take(self.j1, self.j1))                         # a flash at the join second
        self.assertFalse(self.take(self.j1, self.j1 + 1))

    def test_three_a_day(self):
        for i in range(3):
            j = self.j1 + i * 600
            self.assertTrue(self.take(j, j + 30), i)
        self.assertFalse(self.take(self.j1 + 4000, self.j1 + 4030))
        self.assertTrue(self.take(self.j1 + 86400, self.j1 + 86430, "2027-01-11"))   # a new local day
        r0 = PO.at(PO.settings({"police2": {"changes": [{"from": "2027-01-01 00:00:00", "warning": True,
                                                         "warn": {"per_day": 0}}]}}), T_PLATES)
        self.assertFalse(PO.warn_take({}, self.j1, self.j1 + 5, self.day, r0))

    def test_gap_rule_without_join_both_sides(self):
        t = local("2027-01-10 21:00:00")
        self.assertTrue(self.take(None, t))                                  # no earlier flash: the warning
        self.assertFalse(self.take(None, t + 2 * H))                         # within 2 h after
        w2 = {}
        self.assertTrue(PO.warn_take(w2, None, t, self.day, self.r))
        self.assertFalse(PO.warn_take(w2, None, t - 2 * H, self.day, self.r))   # folded later, 2 h before
        w4 = {}
        self.assertTrue(PO.warn_take(w4, None, t, self.day, self.r))
        self.assertTrue(PO.warn_take(w4, None, t - 2 * H - 1, self.day, self.r))   # more than 2 h before
        w3 = {}
        self.assertTrue(PO.warn_take(w3, None, t, self.day, self.r))
        self.assertTrue(PO.warn_take(w3, None, t + 2 * H + 1, self.day, self.r))   # outside the gap

    def test_charged_flashes_count_for_the_gap(self):
        # the per-day cap is used up; the 4th flash is charged but still recorded for the gap rule
        for i in range(3):
            self.assertTrue(self.take(self.j1 + i * 3 * H, self.j1 + i * 3 * H + 10))
        t = self.j1 + 9 * H + 10
        self.assertFalse(self.take(self.j1 + 9 * H, t))
        self.assertIn(int(t), self.w["last"])
        self.assertFalse(PO.warn_take(self.w, None, t + H, "2027-01-11", self.r))      # next day, but within 2 h

    def test_join_then_null_join(self):
        self.assertTrue(self.take(None, self.j1 + 100))                       # pseudo-start int(t_hit)
        self.assertEqual(self.w["sess"], [int(self.j1 + 100)])
        self.assertFalse(self.take(self.j1, self.j1 + 300))                  # a session start before it: same session
        self.assertTrue(self.take(self.j1 + 200, self.j1 + 300))             # a session that started after it

    def test_folded_later_never_takes_it_away(self):
        a = self.j1 + 600
        self.assertTrue(self.take(self.j1, a))
        self.assertFalse(self.take(self.j1, a - 300))                        # an earlier hit folded later
        self.assertEqual(self.w["days"], {self.day: 1})
        self.assertEqual(self.w["sess"], [int(self.j1)])

    def test_late_event_void_moves_the_warning(self):
        # the engine folds from the start each compute: when an event voids the first flash, warn_take is never
        # called for it, so the next flash of that session takes the warning
        flashes = [self.j1 + 100, self.j1 + 700]
        w = {}
        got = [PO.warn_take(w, self.j1, t, self.day, self.r) for t in flashes[1:]]
        self.assertEqual(got, [True])

    def test_bad_state_repaired(self):
        w = {"days": "x", "sess": None, "last": 5}
        self.assertTrue(PO.warn_take(w, self.j1, self.j1 + 5, self.day, self.r))
        self.assertEqual(w["days"], {self.day: 1})
        for bad in (None, [], "x"):
            self.assertFalse(PO.warn_take(bad, self.j1, self.j1 + 5, self.day, self.r))
        self.assertFalse(PO.warn_take({}, self.j1, None, self.day, self.r))
        self.assertFalse(PO.warn_take({}, self.j1, float("nan"), self.day, self.r))
        self.assertFalse(PO.warn_take({}, self.j1, self.j1 + 5, None, self.r))       # no day: no warning
        self.assertTrue(PO.warn_take({}, self.j1, self.j1 + 5, self.day, None))       # r None: defaults
        w = {"sess": ["x", None], "last": ["y"]}
        self.assertTrue(PO.warn_take(w, None, self.j1, self.day, self.r))

    def test_trims(self):
        for i in range(30):
            j = self.j1 + i * 86400
            PO.warn_take(self.w, j, j + 5, time.strftime("%Y-%m-%d", time.localtime(j)), self.r)
        self.assertEqual(len(self.w["sess"]), PO.WARN_KEEP)
        self.assertEqual(len(self.w["last"]), PO.WARN_KEEP)
        self.assertEqual(len(self.w["days"]), PO.WARN_DAYS_KEEP)
        self.assertEqual(self.w["sess"][-1], int(self.j1 + 29 * 86400))

    def test_fixture_state(self):
        ws = fx("police2_me.json")["warn_state"]
        self.assertEqual(set(ws) - {"_note"}, {"days", "sess", "last"})
        e = ENT["rp_fine_warning"]
        w = {}
        self.assertTrue(PO.warn_take(w, e["join_t"], e["t"] - 1, self.day, self.r))
        self.assertFalse(PO.warn_take(w, ENT["rp_fine_plate"]["join_t"], ENT["rp_fine_plate"]["t"] - 1, self.day,
                                      self.r))
        self.assertEqual(w["sess"], ws["sess"])


class TestPlates(unittest.TestCase):
    def test_check_fit(self):
        t = T_PLATES + 600
        e = PO.check_fit(driver(), SHOP, R_ON, SUPRA, True, t)
        self.assertEqual(e, {"car": SUPRA, "name": "Toyota Supra MKIV", "on": True, "price": 2500})
        self.assertEqual({k: ENT["fake_plate_entry_on"][k] for k in e}, e)
        self.assertEqual(PO.check_fit(driver(money=2500), SHOP, R_ON, SUPRA, True, t)["price"], 2500)
        fitted = {"car": SUPRA, "name": "Toyota Supra MKIV", "since": "2027-01-10 20:30:00", "price": 2500}
        imp = {BMW: {"paid": 60000, "at": "2027-01-10 21:05:00", "fee": 12000, "name": "BMW M4 GT3 Evo"}}
        cases = [
            (driver(), None, SUPRA, True, "fake plates are not open yet"),
            (driver(), PO.at(S, T_WARN + 5), SUPRA, True, "fake plates are not open yet"),
            (driver(fake=fitted), R_ON, AUDI, True, "you already have a fake plate on the Toyota Supra MKIV"),
            (driver(impounded=imp), R_ON, BMW, True, "the BMW M4 GT3 Evo is in the impound: release it for €12,000"),
            (driver(), R_ON, BMW, True, "fit it to a car you own"),                 # borrowed or rented
            (driver(), R_ON, "ks_nope", True, "fit it to a car you own"),
            (driver(money=2499), R_ON, SUPRA, True, "not enough money: a fake plate costs €2,500"),
            (driver(), R_ON, SUPRA, False, "there is no fake plate on the Toyota Supra MKIV"),
            (driver(fake=fitted), R_ON, AUDI, False, "there is no fake plate on the Audi RS 3 Sportback"),
            (driver(), R_ON, SUPRA, "yes", "fit or remove the plate"),
            (driver(), R_ON, SUPRA, None, "fit or remove the plate"),
        ]
        for p, r, car, on, msg in cases:
            with self.assertRaises(ValueError) as cm:
                PO.check_fit(p, SHOP, r, car, on, t)
            self.assertEqual(str(cm.exception), msg)
        self.assertEqual(PO.check_fit(driver(fake=fitted), SHOP, R_ON, SUPRA, False, t),
                         {"car": SUPRA, "name": "Toyota Supra MKIV", "on": False, "price": 0})
        # removing works after plates close too (the plate is destroyed, no refund)
        self.assertEqual(PO.check_fit(driver(fake=fitted), SHOP, None, SUPRA, False, t)["price"], 0)
        s = PO.settings({"police2": {"changes": [{"from": "2027-01-01 00:00:00", "plates": True,
                                                  "plate": {"price": 4000}}]}})
        self.assertEqual(PO.check_fit(driver(), SHOP, PO.at(s, t), SUPRA, True, t)["price"], 4000)
        with self.assertRaises(ValueError) as cm:
            PO.check_fit(driver(money=3999), SHOP, PO.at(s, t), SUPRA, True, t)
        self.assertEqual(str(cm.exception), "not enough money: a fake plate costs €4,000")
        for msg in ENT["refusals"][:1]:
            self.assertEqual(msg, "fake plates are not open yet")

    def test_plate_void_spans(self):
        t_on, t_off = local("2027-01-10 20:30:00"), local("2027-01-10 21:05:00")
        p = driver(cars={SUPRA: 15000, AUDI: 15000, BMW: 30000},
                   fake_spans=[[AUDI, t_on - 3000, t_on - 2000], [SUPRA, t_on, t_off], [BMW, t_off, None],
                               "junk", [SUPRA], [None, 1, 2], [SUPRA, "x", None]])
        self.assertTrue(PO.plate_void(p, SUPRA, t_on))                      # t_on inclusive
        self.assertTrue(PO.plate_void(p, SUPRA, t_off - 1))
        self.assertFalse(PO.plate_void(p, SUPRA, t_off))                    # t_off exclusive
        self.assertFalse(PO.plate_void(p, SUPRA, t_on - 1))
        self.assertTrue(PO.plate_void(p, BMW, t_off + 10 ** 6))             # open span
        self.assertFalse(PO.plate_void(p, AUDI, t_on))                      # another car's span
        self.assertTrue(PO.plate_void(p, AUDI, t_on - 2500))
        for car in ("", None, 5):
            self.assertFalse(PO.plate_void(p, car, t_on))
        self.assertFalse(PO.plate_void(p, SUPRA, None))
        self.assertFalse(PO.plate_void({}, SUPRA, t_on))
        self.assertFalse(PO.plate_void(None, SUPRA, t_on))
        self.assertTrue(PO.fake_at(p, t_on + 5))
        self.assertTrue(PO.fake_at(p, t_off + 5))
        self.assertFalse(PO.fake_at(p, t_on - 100))
        self.assertFalse(PO.fake_at(driver(), t_on))
        self.assertFalse(PO.fake_at(p, None))
        st = dict(fx("police2_me.json")["person_state"]["fitted"], cars={SUPRA: 15000})   # the engine's person
        spans = st["fake_spans"]
        self.assertTrue(PO.fake_at(st, spans[-1][1]))
        e = ENT["rp_fine_plate"]
        self.assertTrue(PO.plate_void(st, e["plate_car"], e["t"] - 1))

    def test_open_span_needs_the_car(self):
        """2026-12-20 (6.2) review: fit, then sell (or lose to the impound) -> no free flashes in that car."""
        t_on = local("2027-01-10 20:30:00")
        fitted = {"car": SUPRA, "name": "Toyota Supra MKIV", "since": "2027-01-10 20:30:00", "price": 2500}
        spans = [[AUDI, t_on - 3000, t_on - 2000], [SUPRA, t_on, None]]
        self.assertTrue(PO.plate_void(driver(fake=fitted, fake_spans=spans), SUPRA, t_on + 60))
        sold = driver(cars={AUDI: 15000}, fake=fitted, fake_spans=spans)                 # the plate is still "on"
        for t in (t_on + 60, t_on + 10 ** 6):
            self.assertFalse(PO.plate_void(sold, SUPRA, t))
        self.assertTrue(PO.plate_void(sold, AUDI, t_on - 2500))                         # closed rows stay exact
        self.assertFalse(PO.plate_void(sold, AUDI, t_on - 2000))
        held = driver(fake=fitted, fake_spans=spans, impounded={SUPRA: {"paid": 15000, "fee": 3000}})
        self.assertFalse(PO.plate_void(held, SUPRA, t_on + 60))
        for bad in (dict(driver(fake_spans=spans), cars=None), {"fake_spans": spans}):
            self.assertFalse(PO.plate_void(bad, SUPRA, t_on + 60))
        self.assertTrue(PO.plate_void(driver(fake_spans=spans, impounded=None), SUPRA, t_on + 60))
        # the plate check cannot catch a sold car either: neither side may give a free pass
        q = dict(sold, rules=True)
        got = PO.decide_plate(q, CMAP, SHOP, "Toyota Supra MKIV", t_on + 60, R_ON,
                              {"officer_day": 0, "pair_day": 0, "target_day": 0}, bust, 0)
        self.assertFalse(got["caught"])


class TestPlateCheck(unittest.TestCase):
    def setUp(self):
        self.t = local("2027-01-10 21:05:00")
        self.fitted = {"car": SUPRA, "name": "Toyota Supra MKIV", "since": "2027-01-10 20:30:00", "price": 2500}
        self.q = driver(fake=self.fitted)

    def decide(self, q=None, name="Toyota Supra MKIV", r=None, counts=None):
        return PO.decide_plate(self.q if q is None else q, CMAP, SHOP, name, self.t, R_ON if r is None else r,
                               counts or {}, bust, 0)

    def test_caught(self):
        got = self.decide()
        self.assertEqual(got, {"caught": True, "car": SUPRA, "name": "Toyota Supra MKIV", "fine": 1200, "points": 2,
                               "officer_pay": 600, "fee": 3000})
        e = ENT["rp_plate_entry_caught"]
        self.assertEqual({k: e[k] for k in got}, got)
        self.assertEqual(self.decide(name="  toyota supra mk-iv  ")["caught"], True)     # car_key match
        self.assertEqual(self.decide(q=dict(self.q, money=0))["officer_pay"], 600)       # the full share; the
        # fold pays rp_bust_share of what the target could pay
        self.assertEqual(PO.decide_plate(self.q, CMAP, SHOP, "Toyota Supra MKIV", self.t, R_ON, {}, None, 0),
                         dict(got, fine=0, points=0, officer_pay=0))

    def test_real_bust_amounts(self):
        path = os.path.join(HERE, "evo_rp.py")
        if not os.path.exists(path):
            self.skipTest("no evo_rp.py")
        R = _load("evo_rp")
        got = PO.decide_plate(self.q, CMAP, SHOP, "Toyota Supra MKIV", self.t, R_ON, {},
                              lambda s: R.bust_amounts(s, None), 0)
        self.assertEqual((got["fine"], got["points"], got["officer_pay"]), (1200, 2, 600))

    def test_clean(self):
        e = ENT["rp_plate_entry_clean"]
        got = self.decide(q=driver())
        self.assertEqual(got, {"caught": False, "car": SUPRA, "name": "Toyota Supra MKIV", "fine": 0, "points": 0,
                               "officer_pay": 0, "fee": 0})
        self.assertEqual({k: e[k] for k in got}, got)
        self.assertFalse(self.decide(name="Audi RS 3 Sportback")["caught"])          # plate on another car
        self.assertEqual(self.decide(name="Some Mod Car")["car"], "")                 # unknown live name
        self.assertEqual(self.decide(name="")["car"], "")
        self.assertEqual(self.decide(name=None)["name"], "")
        self.assertEqual(self.decide(name="x" * 80)["name"], "x" * 48)
        q = driver(fake=self.fitted, cars={AUDI: 15000})                              # in a borrowed Supra
        self.assertFalse(self.decide(q=q)["caught"])
        q = driver(fake=self.fitted, impounded={SUPRA: {"fee": 3000}})
        self.assertFalse(self.decide(q=q)["caught"])

    def test_refusals(self):
        want = ENT["refusals"]
        cases = [
            (dict(r=PO.at(S, T_WARN + 5)), want[0]),
            (dict(r={"plates": False}), want[0]),
            (dict(q=False), want[1]),
            (dict(q=driver(rules=False)), want[1]),
            (dict(counts={"officer_day": 10}), want[2]),
            (dict(counts={"pair_day": 1}), want[3]),
            (dict(counts={"target_day": 3}), want[4]),
            (dict(counts={"near": False}), want[5]),
        ]
        for kw, msg in cases:
            if kw.get("q") is False:
                with self.assertRaises(ValueError) as cm:
                    PO.decide_plate(None, CMAP, SHOP, "Toyota Supra MKIV", self.t, R_ON, {}, bust, 0)
            else:
                with self.assertRaises(ValueError) as cm:
                    self.decide(**kw)
            self.assertEqual(str(cm.exception), msg)
        self.assertEqual(want, ["fake plates are not open yet", "this driver is not in roleplay",
                                "you checked 10 plates today", "you checked this driver's plate today already",
                                "this driver's plate was checked 3 times today already",
                                "stop next to the driver first"])
        ok = self.decide(counts={"officer_day": 9, "pair_day": 0, "target_day": 2, "near": True})
        self.assertTrue(ok["caught"])
        s = PO.settings({"police2": {"changes": [{"from": "2027-01-01 00:00:00", "plates": True,
                                                  "plate": {"checks_per_day": 4, "checked_per_day": 2}}]}})
        with self.assertRaises(ValueError) as cm:
            self.decide(r=PO.at(s, self.t), counts={"officer_day": 4})
        self.assertEqual(str(cm.exception), "you checked 4 plates today")
        with self.assertRaises(ValueError) as cm:
            self.decide(r=PO.at(s, self.t), counts={"target_day": 2})
        self.assertEqual(str(cm.exception), "this driver's plate was checked 2 times today already")


class TestImpound(unittest.TestCase):
    def test_release_fee(self):
        self.assertEqual(PO.release_fee(15000, R_ON), 3000)
        self.assertEqual(PO.release_fee(60000, R_ON), 12000)
        self.assertEqual(PO.release_fee(2000, R_ON), 500)                    # at least release_min
        self.assertEqual(PO.release_fee(0, R_ON), 500)
        self.assertEqual(PO.release_fee(-5, None), 500)
        self.assertEqual(PO.release_fee("x", {}), 500)
        r = PO.at(PO.settings({"police2": {"changes": [{"from": "2027-01-01 00:00:00", "plates": True,
                                                         "plate": {"release_pct": 0, "release_min": 0}}]}}), 2e9)
        self.assertEqual(PO.release_fee(60000, r), 0)
        # a starter car's fee comes from its class list price at the catch (the caller passes the list price)
        self.assertEqual(PO.release_fee(CLASSES["street"]["price"], R_ON), 1000)

    def test_check_release_uses_the_stored_fee(self):
        imp = {SUPRA: {"paid": 15000, "at": "2027-01-10 21:05:00", "fee": 3000, "name": "Toyota Supra MKIV"}}
        p = driver(cars={AUDI: 15000}, impounded=imp)
        e = PO.check_release(p, R_ON, SUPRA)
        self.assertEqual(e, {"car": SUPRA, "name": "Toyota Supra MKIV", "fee": 3000})
        self.assertEqual({k: ENT["impound_release_entry"][k] for k in e}, e)
        dear = PO.at(PO.settings({"police2": {"changes": [{"from": "2027-01-01 00:00:00", "plates": True,
                                                            "plate": {"release_pct": 90}}]}}), 2e9)
        self.assertEqual(PO.check_release(p, dear, SUPRA)["fee"], 3000)      # stored at the catch (K52)
        self.assertEqual(PO.check_release(p, None, SUPRA)["fee"], 3000)
        with self.assertRaises(ValueError) as cm:
            PO.check_release(dict(p, money=2999), R_ON, SUPRA)
        self.assertEqual(str(cm.exception), "not enough money: the release fee is €3,000")
        self.assertEqual(PO.check_release(dict(p, money=3000), R_ON, SUPRA)["fee"], 3000)
        for car in (AUDI, "ks_nope", None, 5):
            with self.assertRaises(ValueError) as cm:
                PO.check_release(p, R_ON, car)
            self.assertEqual(str(cm.exception), "that car is not in the impound")


class TestDocs(unittest.TestCase):
    def test_rules_doc(self):
        self.assertEqual(PO.rules_doc(S, T_PLATES + 1, bust), SHOP_P["shop_doc_police2"])
        self.assertEqual(PO.rules_doc(S, T_WARN + 1, bust), SHOP_P["shop_doc_police2_warning_only"])
        doc = PO.rules_doc(S, T_PLATES + 1)
        self.assertEqual((doc["fine"], doc["points"]), (None, None))
        self.assertNotIn("min_app", doc)
        self.assertEqual(PO.rules_doc(S, T_WARN - 1, bust)["warning"], False)     # a row exists: the block is there

    def test_config_rows(self):
        old = copy.deepcopy(CFG)
        self.assertEqual(PO.config_rows(old, copy.deepcopy(CFG)), [])
        new = copy.deepcopy(CFG)
        new["police2"]["changes"][1]["plates"] = False
        self.assertEqual(PO.config_rows(old, new), ["POLICE2 ROW EDITED: 2027-01-10 20:00:00"])
        new = copy.deepcopy(CFG)
        del new["police2"]["changes"][1]
        self.assertEqual(PO.config_rows(old, new), ["POLICE2 ROW REMOVED: 2027-01-10 20:00:00"])
        new = copy.deepcopy(CFG)
        new["police2"]["changes"].append({"from": "2027-02-01 20:00:00", "plates": False})
        self.assertEqual(PO.config_rows(old, new), [])                         # a new row is fine
        self.assertEqual(PO.config_rows(old, {}), ["POLICE2 ROW REMOVED: 2027-01-03 20:00:00",
                                                   "POLICE2 ROW REMOVED: 2027-01-10 20:00:00"])
        self.assertEqual(PO.config_rows({"police2": {"changes": [5]}}, {}), ["POLICE2 ROW REMOVED: row 1"])

    def test_car_key_pinned(self):
        names = [c["name"] for c in CARS.values()] + ["Huracán STO", "KTM X-Bow", "  a\u0301b  ", "", None, 5,
                                                      "Mercedes-AMG GT3 Evo", "ŠKODA", "ß", "ﬁ", "Ａ１"]
        for n in names:
            self.assertEqual(PO.car_key(n), EC.car_key(n), n)

    def test_pure_module(self):
        with open(os.path.join(HERE, "evo_police2.py"), "rb") as f:
            raw = f.read()
        self.assertNotIn(b"\r\n", raw)
        src = raw.decode("utf-8")
        for bad in (r"\bopen\(", r"(?<![\w.])time\.time\(", r"^import (os|sys|socket|urllib|time)", r"\.now\(",
                    r"\.today\(", r"^import evo_", r"^from evo_"):
            self.assertIsNone(re.search(bad, src, re.M), bad)


if __name__ == "__main__":
    unittest.main()
