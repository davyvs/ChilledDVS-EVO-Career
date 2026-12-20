"""2026-12-20 (6.2) Tests of evo_cars.py: own, rent or borrow (CARS_RENT 1.2-1.6, 2.3, 3.1; INTEGRATION_62 2.6, F3,
K36, K37, K52). Pure: no file is written. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_cars62 -q
"""
import calendar
import importlib.util
import json
import os
import random
import re
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures62")


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_t62", os.path.join(HERE, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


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
ALIAS = {"Mercedes 190E 2.5-16 Evo II": "ks_mercedes_190e_evo_ii"}
START = "2026-12-27 20:00:00"
RULES = EC.rent_rules({"rent": {"enabled": True, "start": START}})
T0 = local(START)
CMAP = EC.car_map(SHOP, ALIAS)


def person(**kw):
    p = {"money": 100000, "cars": {}, "starter": None, "rent": {}, "impounded": {}}
    p.update(kw)
    return p


def pass_row(day, cid, t, price=150, used=False, until=None):
    return {day: {cid: {"price": price, "t": t, "until": until if until is not None else EC.day_end_epoch(day),
                        "name": CARS[cid]["name"], "cls": CARS[cid]["class"], "used": used}}}


class TestRules(unittest.TestCase):
    def test_defaults_and_bounds(self):
        r = EC.rent_rules({})
        self.assertEqual((r["enabled"], r["start"], r["start_t"], r["pct"], r["grace_s"], r["gap_s"], r["piece_s"],
                          r["min_app"], r["servers"]), (False, "", None, 1, 60, 120, 600, "6.0", ["nords"]))
        self.assertEqual(EC.RENT_DEFAULTS, {"enabled": False, "start": "", "pct": 1, "grace_s": 60, "gap_s": 120,
                                            "piece_s": 600, "min_app": "6.0", "servers": ["nords"], "texts": {}})
        r = EC.rent_rules({"rent": {"enabled": 1, "start": "2026-13-45 99:00:00", "pct": 99, "grace_s": 1,
                                    "gap_s": 9999, "piece_s": 5, "min_app": "six", "servers": [],
                                    "texts": {"garage_note": "x" * 201, "banner": "Hi", "nope": "z"}}})
        self.assertEqual((r["enabled"], r["start"], r["start_t"], r["pct"], r["grace_s"], r["gap_s"], r["piece_s"],
                          r["min_app"], r["servers"]), (False, "", None, 10, 10, 600, 120, "6.0", ["nords"]))
        self.assertEqual(r["texts"]["garage_note"], EC.RENT_TEXTS["garage_note"])
        self.assertEqual(r["texts"]["banner"], "Hi")
        self.assertNotIn("nope", r["texts"])
        for bad in (None, [], "x", {"rent": "x"}, {"rent": {"pct": True, "servers": ["a"] * 9}}):
            r = EC.rent_rules(bad)
            self.assertEqual((r["pct"], r["servers"]), (1, ["nords"]))
        self.assertIs(EC.rent_rules(RULES), RULES)                       # already bounded: passes through

    def test_live(self):
        c = {"rent": {"enabled": True, "start": START}}
        self.assertFalse(EC.rent_live(c, T0 - 1))
        self.assertTrue(EC.rent_live(c, T0))
        self.assertTrue(EC.rent_live(RULES, T0 + 5))
        self.assertFalse(EC.rent_live({"rent": {"enabled": False, "start": START}}, T0 + 5))
        self.assertFalse(EC.rent_live({"rent": {"enabled": True, "start": ""}}, T0 + 5))
        self.assertFalse(EC.rent_live(c, None))

    def test_texts(self):
        for k, v in EC.RENT_TEXTS.items():
            self.assertIsInstance(v, str, k)
            self.assertLessEqual(len(v), 230, k)
            for word in ("upgrade", "guarantee"):
                self.assertNotIn(word, v.lower(), k)
        need = ("garage_note", "dealer_line", "dealer_foot", "rent_note", "buy_note", "buy_note_credit", "sell_note",
                "starter_note", "settings_rp_off", "update_note", "banner", "pill_own", "pill_rented",
                "pill_borrowed", "pill_borrowed_starter", "pill_unknown", "toast_borrowed", "toast_rented")
        for k in need:
            self.assertIn(k, EC.RENT_TEXTS)
        self.assertEqual(EC.RENT_TEXTS["pill_borrowed"], "BORROWED · standard pay · rent it for €{rent} today")
        self.assertEqual(EC.RENT_TEXTS["pill_own"], "YOUR CAR · {name} · REALISM +{total} %")
        self.assertEqual(SHOP_FX["shop_doc_rent"]["texts"], EC.RENT_TEXTS)


class TestResolver(unittest.TestCase):
    def test_exact_and_accents(self):
        self.assertEqual(EC.resolve(CMAP, SHOP, "BMW M4 GT3 Evo")["id"], "ks_bmw_m4_gt3")
        sto = next(c for c in CARS.values() if c["id"] == "ks_lamborghini_huracan_sto")
        self.assertIn("á", sto["name"])
        self.assertEqual(EC.resolve(CMAP, SHOP, sto["name"].replace("á", "a"))["id"], sto["id"])
        self.assertEqual(EC.resolve(CMAP, SHOP, sto["name"].upper())["id"], sto["id"])
        self.assertEqual(EC.car_key("KTM X Bow GT2"), EC.car_key("KTM X-Bow GT2"))
        self.assertEqual(EC.resolve(CMAP, SHOP, "KTM X Bow GT2")["id"], "ks_ktm_x_bow_gt2")
        self.assertEqual(EC.resolve(CMAP, SHOP, "Audi RS 3 Sportback")["id"], "ks_audi_rs_3_sportback")
        self.assertEqual(EC.car_key("Huracán"), "huracan")
        self.assertEqual(EC.car_key("e\u0301"), "e")

    def test_alias(self):
        self.assertIsNone(EC.resolve(EC.car_map(SHOP, {}), SHOP, "Mercedes 190E 2.5-16 Evo II"))
        r = EC.resolve(CMAP, SHOP, "Mercedes 190E 2.5-16 Evo II")
        self.assertEqual(r, {"id": "ks_mercedes_190e_evo_ii", "name": "Mercedes-Benz 190E 2.5-16 Evo II",
                             "cls": "street", "variant": None})
        # an alias wins over a dealer name with the same key
        m = EC.car_map(SHOP, {"BMW M4 GT3 Evo": "ks_bmw_m4_csl"})
        self.assertEqual(EC.resolve(m, SHOP, "BMW M4 GT3 Evo")["id"], "ks_bmw_m4_csl")
        # an alias to an unknown id is ignored (the dealer name still maps)
        m = EC.car_map(SHOP, {"BMW M4 GT3 Evo": "ks_not_a_car", "Junk": 5, 7: "ks_bmw_m4_gt3"})
        self.assertEqual(EC.resolve(m, SHOP, "BMW M4 GT3 Evo")["id"], "ks_bmw_m4_gt3")
        self.assertIsNone(EC.resolve(m, SHOP, "Junk"))
        # two aliases with one key and different ids: neither
        m = EC.car_map(SHOP, {"Car X": "ks_bmw_m4_gt3", "car-x": "ks_bmw_m4_csl"})
        self.assertIsNone(EC.resolve(m, SHOP, "Car X"))

    def test_unknown_and_never_fuzzy(self):
        for name in ("", "BMW M4", "BMW M4 GT3", "BMW M4 GT3 Evo II", "M4 GT3 Evo", "Porsche", "Some Mod Car GT",
                     "BMW  M4 GT3 Evo Evo", None, 5):
            self.assertIsNone(EC.resolve(CMAP, SHOP, name), name)

    def test_no_collision_among_the_77(self):
        self.assertEqual(len(CARS), 77)
        keys = [EC.car_key(c["name"]) for c in CARS.values()]
        self.assertEqual(len(set(keys)), 77)
        self.assertEqual(len(EC.car_map(SHOP, {})), 77)
        for c in CARS.values():
            self.assertEqual(EC.resolve(CMAP, SHOP, c["name"])["id"], c["id"])
        self.assertEqual(SHOP_FX["shop_doc_rent"]["car_names"], CMAP)

    def test_colliding_dealer_names_map_to_nothing(self):
        shop = {"classes": CLASSES, "cars": dict(CARS, ks_dup={"id": "ks_dup", "name": "BMW M4-GT3 Evo",
                                                               "class": "race", "price": 60000})}
        m = EC.car_map(shop, {})
        self.assertIsNone(EC.resolve(m, shop, "BMW M4 GT3 Evo"))
        m = EC.car_map(shop, {"BMW M4 GT3 Evo": "ks_bmw_m4_gt3"})      # an alias settles it
        self.assertEqual(EC.resolve(m, shop, "BMW M4 GT3 Evo")["id"], "ks_bmw_m4_gt3")

    def test_config_shop_list_form_and_variant_hook(self):
        shop = {"classes": [{"id": "sports", "name": "Sports", "price": 15000}],
                "cars": [{"id": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV", "class": "sports",
                          "variants": [{"key": "preset_supramkiv_mech_1", "presets": ["preset_supramkiv_mech_1"]},
                                       {"key": "preset_supramkiv_mech_2", "presets": ["preset_supramkiv_mech_2"]}]}]}
        m = EC.car_map(shop, {})
        self.assertEqual(EC.resolve(m, shop, "Toyota Supra MKIV", "preset_supramkiv_mech_2")["variant"],
                         "preset_supramkiv_mech_2")
        self.assertIsNone(EC.resolve(m, shop, "Toyota Supra MKIV", "preset_other")["variant"])
        self.assertIsNone(EC.resolve(m, shop, "Nope", "preset_supramkiv_mech_2"))       # an id alone never resolves
        self.assertEqual(EC.pass_price(shop, "ks_toyota_supra_mkiv", RULES), 150)


class TestPass(unittest.TestCase):
    def test_prices(self):
        want = {"street": 50, "sports": 150, "super": 400, "race": 600, "formula": 1000}
        for c in CARS.values():
            self.assertEqual(EC.pass_price(SHOP, c["id"], RULES), want[c["class"]], c["id"])
        self.assertEqual(SHOP_FX["pass_prices"], want)
        shop = {"classes": dict(CLASSES, race={"name": "Race", "price": 60000, "rent": 450}),
                "cars": dict(CARS, ks_own={"id": "ks_own", "name": "Own Price", "class": "race", "price": 80000})}
        self.assertEqual(EC.pass_price(shop, "ks_bmw_m4_gt3", RULES), 450)         # class override
        self.assertEqual(EC.pass_price(shop, "ks_own", RULES), 800)                # own price -> price * pct // 100
        self.assertEqual(EC.pass_price(SHOP, "ks_nope", RULES), 0)
        r2 = EC.rent_rules({"rent": {"enabled": True, "start": START, "pct": 3}})
        self.assertEqual(EC.pass_price(SHOP, "ks_bmw_m4_gt3", r2), 1800)

    def test_check_rent(self):
        day, t = "2026-12-28", local("2026-12-28 20:15:02")
        p = person()
        e = EC.check_rent(p, SHOP, RULES, "ks_toyota_supra_mkiv", day, t, True)
        self.assertEqual(e, {"car": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV", "cls": "sports",
                             "price": 150, "day": day, "until": int(local("2026-12-29 00:00:00"))})
        fxe = fx("cars_pieces.json")["rent_car_entry"]
        self.assertEqual({k: fxe[k] for k in e}, e)

    def test_check_rent_refusals(self):
        day, t = "2026-12-28", local("2026-12-28 20:15:02")
        cases = [
            (EC.rent_rules({"rent": {"enabled": False, "start": START}}), person(), "ks_bmw_m4_gt3", t, True,
             "day passes are not open yet"),
            (RULES, person(), "ks_bmw_m4_gt3", T0 - 60, True, "renting opens on 2026-12-27 20:00"),
            (RULES, person(), "ks_bmw_m4_gt3", t, False, "day passes open with the realism bonus"),
            (RULES, person(), "ks_nope", t, True, "pick a car from the list"),
            (RULES, person(cars={"ks_bmw_m4_gt3": 60000}), "ks_bmw_m4_gt3", t, True,
             "the BMW M4 GT3 Evo is yours already: it earns the bonus without a pass"),
            (RULES, person(rent=pass_row(day, "ks_bmw_m4_gt3", t - 100)), "ks_bmw_m4_gt3", t, True,
             "you rented the BMW M4 GT3 Evo for today already (until midnight)"),
            (RULES, person(money=599), "ks_bmw_m4_gt3", t, True,
             "not enough money: a day pass for the BMW M4 GT3 Evo costs €600"),
        ]
        for rules, p, cid, tt, real, msg in cases:
            with self.assertRaises(ValueError) as cm:
                EC.check_rent(p, SHOP, rules, cid, day, tt, real)
            self.assertEqual(str(cm.exception), msg)
        # an impounded car is not owned: a pass is allowed (2.10 I.2)
        p = person(cars={}, impounded={"ks_bmw_m4_gt3": {"paid": 60000, "fee": 12000}})
        self.assertEqual(EC.check_rent(p, SHOP, RULES, "ks_bmw_m4_gt3", day, t, True)["price"], 600)
        # exactly the price is enough
        self.assertEqual(EC.check_rent(person(money=600), SHOP, RULES, "ks_bmw_m4_gt3", day, t, True)["price"], 600)

    def test_credit(self):
        day, t = "2026-12-28", local("2026-12-28 20:15:02")
        p = person(rent=pass_row(day, "ks_toyota_supra_mkiv", t))
        self.assertEqual(EC.pass_credit(p, "ks_toyota_supra_mkiv", day, 15000), 150)
        self.assertEqual(EC.pass_credit(p, "ks_toyota_supra_mkiv", day, 100), 100)       # never above the price
        self.assertEqual(EC.pass_credit(p, "ks_toyota_supra_mkiv", "2026-12-29", 15000), 0)
        self.assertEqual(EC.pass_credit(p, "ks_bmw_m4_gt3", day, 60000), 0)
        p = person(rent=pass_row(day, "ks_toyota_supra_mkiv", t, used=True))
        self.assertEqual(EC.pass_credit(p, "ks_toyota_supra_mkiv", day, 15000), 0)
        self.assertEqual(EC.pass_credit({}, "x", day, 5), 0)


class TestPieces(unittest.TestCase):
    def setUp(self):
        self.fx = fx("cars_pieces.json")
        self.t = self.fx["car_use_entry"]["t"]

    def test_fixture_pieces(self):
        for pc in (self.fx["piece_full"], self.fx["piece_cars_only"]):
            self.assertEqual(EC.clean_piece(pc, RULES, self.t, RULES["start_t"]), pc)
        for b in self.fx["bad"]:
            self.assertIsNone(EC.clean_piece(b["piece"], RULES, self.t, RULES["start_t"]), b["why"])

    def test_all_11_fields(self):
        base = dict(self.fx["piece_full"])
        f, to = base["from"], base["to"]
        span = to - f
        ok = [("car", "A" * 48), ("car", "  Supra  "), ("mv", 0), ("mv", span + 30), ("id", "preset_x_1"),
              ("km", 0), ("km", round(span * 0.09, 2)), ("duty", span + 30), ("rules", False), ("sq", []),
              ("sq", ["-999:999"] * 30), ("sil", 86400), ("unc", []), ("unc", [f - 60, to])]
        bad = [("car", "A" * 49), ("car", "   "), ("car", "bad\x00name"), ("car", 5), ("from", 1700000000),
               ("from", f + 0.5), ("to", f), ("to", f + 1801), ("to", True), ("mv", -1), ("mv", span + 31),
               ("mv", 1831), ("mv", 1.5), ("id", "has space"), ("id", "x" * 61), ("id", 5), ("km", -0.01),
               ("km", span * 0.09 + 0.01), ("km", "3"), ("km", True), ("duty", -1), ("duty", span + 31),
               ("rules", 1), ("rules", None), ("sq", "1:1"), ("sq", ["1:1"] * 31), ("sq", ["1000:1"]),
               ("sq", [5]), ("sil", -1), ("sil", 86401), ("unc", [f] * 6), ("unc", [f - 61]), ("unc", [to + 1]),
               ("unc", ["x"])]
        for k, v in ok:
            self.assertIsNotNone(EC.clean_piece(dict(base, **{k: v}), RULES, self.t, RULES["start_t"]), (k, v))
        for k, v in bad:
            self.assertIsNone(EC.clean_piece(dict(base, **{k: v}), RULES, self.t, RULES["start_t"]), (k, v))
        q = EC.clean_piece(dict(base, km=1.23456, duty=10.6, sil=3.2), RULES, self.t, RULES["start_t"])
        self.assertEqual((q["km"], q["duty"], q["sil"]), (1.23, 11, 3))
        q = EC.clean_piece({"car": "X", "from": f, "to": to}, RULES, self.t, RULES["start_t"])
        self.assertEqual(q, {"car": "X", "from": f, "to": to, "mv": 0, "id": ""})        # CARS fields only
        self.assertEqual(list(EC.clean_piece(base)), ["car", "from", "to", "mv", "id", "km", "duty", "rules", "sq",
                                                     "sil", "unc"])

    def test_time_bounds(self):
        pc = dict(self.fx["piece_cars_only"])
        f, to = pc["from"], pc["to"]
        self.assertIsNone(EC.clean_piece(pc, RULES, to - 121, RULES["start_t"]))        # to > t + 120
        self.assertIsNotNone(EC.clean_piece(pc, RULES, to - 120, RULES["start_t"]))
        self.assertIsNone(EC.clean_piece(pc, RULES, f + 36 * 3600 + 1, RULES["start_t"]))  # from < t - 36 h
        self.assertIsNone(EC.clean_piece(pc, RULES, self.t, f + 1))                     # from < start_t
        long = dict(pc, to=f + 721)
        self.assertIsNone(EC.clean_piece(long, RULES, f + 800, RULES["start_t"]))         # > piece_s + 120
        r = EC.rent_rules({"rent": {"enabled": True, "start": START, "piece_s": 1800}})
        self.assertIsNotNone(EC.clean_piece(long, r, f + 800, RULES["start_t"]))

    def test_clean_pieces(self):
        p1, p2 = self.fx["piece_full"], self.fx["piece_cars_only"]
        self.assertEqual(EC.clean_pieces([p1, p2], RULES, self.t, RULES["start_t"], None), [p1, p2])
        self.assertEqual(EC.clean_pieces([p1] * 7, RULES, self.t, RULES["start_t"], None), [])
        self.assertEqual(EC.clean_pieces([], RULES, self.t, RULES["start_t"], None), [])
        self.assertEqual(EC.clean_pieces("x", RULES, self.t, RULES["start_t"], None), [])
        self.assertEqual(EC.clean_pieces([p1], RULES, self.t, None, None), [])          # rent not started
        bad = dict(p2, mv=99999)
        self.assertEqual(EC.clean_pieces([p1, bad], RULES, self.t, RULES["start_t"], None), [p1])
        seen = []

        def on_nords(to):
            seen.append(to)
            return {p1["to"]: False, p2["to"]: None}.get(to)
        self.assertEqual(EC.clean_pieces([p1, p2], RULES, self.t, RULES["start_t"], on_nords), [p2])
        self.assertEqual(seen, [p1["to"], p2["to"]])
        self.assertEqual(EC.clean_pieces([p1, p2], RULES, self.t, RULES["start_t"], lambda to: True), [p1, p2])


def car_use(sid, sig, pieces, t=None, seq=1):
    return {"sig": sig, "ts": "2026-12-28 21:00:00", "seq": seq, "sid": sid, "t": t or local("2026-12-28 21:00:00"),
            "type": "car_use", "pieces": pieces}


def pc(name, f, to, cid=""):
    return {"car": name, "from": int(f), "to": int(to), "mv": 0, "id": cid}


def ok(e):
    return isinstance(e, dict) and isinstance(e.get("ts"), str)


def t_of(e):
    return e["t"]


class TestCarAt(unittest.TestCase):
    def setUp(self):
        self.f = local("2026-12-28 20:00:00")
        self.to = self.f + 600

    def test_grace_edge(self):
        P = EC.Pieces([car_use("A", "s1", [pc("BMW M4 GT3 Evo", self.f, self.to)])], t_of, ok)
        g = RULES["grace_s"]
        self.assertEqual(P.at("A", self.to + g, g, CMAP, SHOP)["id"], "ks_bmw_m4_gt3")
        self.assertIsNone(P.at("A", self.to + g + 1, g, CMAP, SHOP))
        self.assertEqual(P.at("A", self.f - g, g, CMAP, SHOP)["id"], "ks_bmw_m4_gt3")
        self.assertIsNone(P.at("A", self.f - g - 1, g, CMAP, SHOP))
        self.assertIsNone(P.at("B", self.f + 10, g, CMAP, SHOP))
        self.assertEqual(P.n, 1)

    def test_two_cars_or_unresolved_is_unknown(self):
        P = EC.Pieces([car_use("A", "s1", [pc("BMW M4 GT3 Evo", self.f, self.to),
                                           pc("Toyota Supra MKIV", self.to, self.to + 300)]),
                       car_use("B", "s2", [pc("BMW M4 GT3 Evo", self.f, self.to),
                                           pc("Some Mod Car", self.to, self.to + 300)]),
                       car_use("C", "s3", [pc("BMW M4 GT3 Evo", self.f, self.to),
                                           pc("bmw m4-gt3 evo", self.to, self.to + 300)])], t_of, ok)
        self.assertIsNone(P.at("A", self.to, 60, CMAP, SHOP))
        self.assertEqual(P.at("A", self.f + 100, 60, CMAP, SHOP)["id"], "ks_bmw_m4_gt3")
        self.assertEqual(P.at("A", self.to + 200, 60, CMAP, SHOP)["id"], "ks_toyota_supra_mkiv")
        self.assertIsNone(P.at("B", self.to, 60, CMAP, SHOP))
        self.assertEqual(P.at("C", self.to, 60, CMAP, SHOP)["id"], "ks_bmw_m4_gt3")   # same car, two spellings
        self.assertEqual(P.names()["Some Mod Car"], {"n": 1, "last": int(self.to + 300)})

    def test_dedupe_by_sig_and_order(self):
        a = car_use("A", "s1", [pc("BMW M4 GT3 Evo", self.f, self.to)], seq=1)
        b = car_use("A", "s1", [pc("Toyota Supra MKIV", self.f, self.to)], seq=2)     # same sig: first one wins
        P = EC.Pieces([b, a], t_of, ok)
        self.assertEqual(P.at("A", self.f + 10, 60, CMAP, SHOP)["id"], "ks_bmw_m4_gt3")
        self.assertEqual(P.n, 1)
        ents = [car_use("A", f"s{i}", [pc("BMW M4 GT3 Evo", self.f + 900 * i, self.f + 900 * i + 600)], seq=i)
                for i in range(30)]
        want = [EC.Pieces(ents, t_of, ok).at("A", self.f + 900 * i + 300, 60, CMAP, SHOP) for i in range(30)]
        rnd = random.Random(7)
        for _ in range(5):
            rnd.shuffle(ents)
            P = EC.Pieces(ents, t_of, ok)
            self.assertEqual([P.at("A", self.f + 900 * i + 300, 60, CMAP, SHOP) for i in range(30)], want)

    def test_bad_entries_ignored(self):
        ents = [None, {"type": "car_use"}, car_use("A", "s1", "x"), car_use(5, "s2", []),
                car_use("A", "s3", [{"car": "BMW M4 GT3 Evo", "from": 5, "to": 10}, None,
                                    pc("BMW M4 GT3 Evo", self.f, self.to)]),
                dict(car_use("A", "s4", [pc("Toyota Supra MKIV", self.f, self.to)]), ts=None)]
        P = EC.Pieces(ents, t_of, ok)
        self.assertEqual(P.n, 1)
        self.assertEqual(P.at("A", self.f, 60, CMAP, SHOP)["id"], "ks_bmw_m4_gt3")


class TestState(unittest.TestCase):
    BMW = {"id": "ks_bmw_m4_gt3", "name": "BMW M4 GT3 Evo", "cls": "race", "variant": None}
    AE86 = {"id": "ks_toyota_ae86_sprinter_trueno", "name": "Toyota Sprinter Trueno 1600GT-Apex (AE86)",
            "cls": "street", "variant": None}

    def st(self, p, car, t, t_start=None, rules=RULES):
        return EC.state(p["cars"], p.get("impounded"), p["starter"], p["rent"], car, t, t_start, rules)

    def test_states(self):
        t = local("2026-12-28 21:00:00")
        self.assertEqual(self.st(person(cars={"ks_bmw_m4_gt3": 60000}), self.BMW, t),
                         {"state": "own", "registered": True, "car": "ks_bmw_m4_gt3", "name": "BMW M4 GT3 Evo",
                          "cls": "race", "variant": None})
        p = person(cars={self.AE86["id"]: 0}, starter=self.AE86["id"])
        self.assertEqual(self.st(p, self.AE86, t)["state"], "starter")
        self.assertEqual(self.st(person(), self.BMW, t)["state"], "borrowed")
        self.assertFalse(self.st(person(), self.BMW, t)["registered"])
        self.assertEqual(self.st(person(), None, t),
                         {"state": "unknown", "registered": False, "car": None, "name": "", "cls": None,
                          "variant": None})
        self.assertEqual(self.st(person(cars={"ks_bmw_m4_gt3": 1}), self.BMW, T0 - 1)["state"], "off")
        off = EC.rent_rules({"rent": {"enabled": False, "start": START}})
        self.assertEqual(self.st(person(cars={"ks_bmw_m4_gt3": 1}), self.BMW, t, rules=off)["state"], "off")
        for fx_state in fx("cars_me.json")["car_state_examples"]:
            self.assertEqual(set(fx_state) - {"_note"}, {"state", "registered", "car", "name", "cls", "variant"})

    def test_rented_and_pass_after_pay(self):
        day = "2026-12-28"
        t_pass = local("2026-12-28 20:15:00")
        p = person(rent=pass_row(day, "ks_bmw_m4_gt3", t_pass, price=600))
        self.assertEqual(self.st(p, self.BMW, t_pass + 60)["state"], "rented")
        self.assertTrue(self.st(p, self.BMW, t_pass + 60)["registered"])
        self.assertEqual(self.st(p, self.BMW, t_pass - 1)["state"], "borrowed")       # a pass after a pay
        self.assertEqual(self.st(p, self.BMW, t_pass)["state"], "rented")

    def test_midnight(self):
        day = "2026-12-28"
        p = person(rent=pass_row(day, "ks_bmw_m4_gt3", local("2026-12-28 20:00:00"), price=600))
        fin, start = local("2026-12-29 00:03:00"), local("2026-12-28 23:58:00")
        self.assertEqual(self.st(p, self.BMW, fin, start)["state"], "rented")          # started before midnight
        self.assertEqual(self.st(p, self.BMW, fin, local("2026-12-29 00:00:00"))["state"], "borrowed")
        self.assertEqual(self.st(p, self.BMW, fin, None)["state"], "borrowed")
        self.assertEqual(self.st(p, self.BMW, local("2026-12-28 23:59:59"))["state"], "rented")
        # the until stored in the row wins; without it the day's midnight is used
        p2 = person(rent={day: {"ks_bmw_m4_gt3": {"price": 600, "t": local("2026-12-28 20:00:00")}}})
        self.assertEqual(self.st(p2, self.BMW, local("2026-12-28 23:59:59"))["state"], "rented")
        self.assertEqual(self.st(p2, self.BMW, fin)["state"], "borrowed")

    def test_used_pass_after_buy_and_sell(self):
        day = "2026-12-28"
        t_pass, t_buy = local("2026-12-28 20:00:00"), local("2026-12-28 21:00:00")
        p = person(rent=pass_row(day, "ks_bmw_m4_gt3", t_pass, price=600, used=t_buy))
        self.assertEqual(self.st(p, self.BMW, t_buy - 10)["state"], "rented")          # pays before the buy
        self.assertEqual(self.st(p, self.BMW, t_buy + 600)["state"], "borrowed")       # sold again: borrowed
        p = person(rent=pass_row(day, "ks_bmw_m4_gt3", t_pass, price=600, used=True))
        self.assertEqual(self.st(p, self.BMW, t_buy - 10)["state"], "borrowed")

    def test_impounded_is_not_owned(self):
        t = local("2026-12-28 21:00:00")
        imp = {"ks_bmw_m4_gt3": {"paid": 60000, "at": "2026-12-28 20:00:00", "fee": 12000, "name": "BMW M4 GT3 Evo"}}
        p = person(cars={}, impounded=imp)
        self.assertEqual(self.st(p, self.BMW, t)["state"], "borrowed")
        p = person(cars={"ks_bmw_m4_gt3": 60000}, impounded=imp)                          # somehow in both places
        self.assertEqual(self.st(p, self.BMW, t)["state"], "borrowed")
        p = person(cars={}, impounded=imp, rent=pass_row("2026-12-28", "ks_bmw_m4_gt3", t - 60, price=600))
        self.assertEqual(self.st(p, self.BMW, t)["state"], "rented")

    def test_registered_ids(self):
        day = "2026-12-28"
        t = local("2026-12-28 21:00:00")
        p = person(cars={"ks_bmw_m4_gt3": 60000, self.AE86["id"]: 0, "ks_audi_rs_3_sportback": 15000},
                   starter=self.AE86["id"], impounded={"ks_audi_rs_3_sportback": {"fee": 3000}},
                   rent=pass_row(day, "ks_toyota_supra_mkiv", t - 100))
        got = EC.registered_ids(p["cars"], p["impounded"], p["starter"], p["rent"], t)
        self.assertEqual(got, {"ks_bmw_m4_gt3", self.AE86["id"], "ks_toyota_supra_mkiv"})
        self.assertEqual(EC.registered_ids(p["cars"], p["impounded"], p["starter"], p["rent"], t - 200),
                         {"ks_bmw_m4_gt3", self.AE86["id"]})
        late = local("2026-12-29 00:10:00")
        self.assertNotIn("ks_toyota_supra_mkiv", EC.registered_ids(p["cars"], {}, None, p["rent"], late))
        self.assertIn("ks_toyota_supra_mkiv", EC.registered_ids(p["cars"], {}, None, p["rent"], late,
                                                                local("2026-12-28 23:50:00")))
        self.assertEqual(EC.registered_ids(None, None, None, None, t), set())


class TestMark(unittest.TestCase):
    def test_mark(self):
        day = "2026-12-28"
        t = local("2026-12-28 21:00:00")
        p = person(rent=pass_row(day, "ks_toyota_supra_mkiv", t - 100), car_paid={}, rent_days=set(), car_last=None)
        cs = EC.state(p["cars"], {}, None, p["rent"], {"id": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV",
                                                       "cls": "sports", "variant": None}, t, None, RULES)
        EC.mark(p, cs, t, True, RULES["start_t"])
        self.assertEqual(p["car_paid"], {"ks_toyota_supra_mkiv": 1})
        self.assertEqual(p["rent_days"], {day})
        self.assertEqual(p["car_last"], {"car": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV", "cls": "sports",
                                         "state": "rented", "at": int(t)})
        EC.mark(p, cs, t + 5, 0, RULES["start_t"])                                  # not paid: nothing
        EC.mark(p, cs, T0 - 1, True, RULES["start_t"])                              # before start: nothing
        EC.mark(p, dict(cs, state="unknown", car=None), t, True, RULES["start_t"])  # no car: nothing
        EC.mark(p, cs, t, True, None)                                               # rent never started
        self.assertEqual(p["car_paid"], {"ks_toyota_supra_mkiv": 1})
        own = dict(cs, state="own", car="ks_bmw_m4_gt3", name="BMW M4 GT3 Evo", cls="race")
        EC.mark(p, own, t + 60, True, RULES["start_t"])
        self.assertEqual(p["car_paid"], {"ks_toyota_supra_mkiv": 1, "ks_bmw_m4_gt3": 1})
        self.assertEqual(p["rent_days"], {day})
        self.assertEqual(p["car_last"]["state"], "own")
        q = {}
        EC.mark(q, own, t, True, RULES["start_t"])                                    # creates the keys
        self.assertEqual(q["car_paid"], {"ks_bmw_m4_gt3": 1})

    def test_rent_day_is_the_pass_day_across_midnight(self):
        p = person(rent=pass_row("2026-12-28", "ks_toyota_supra_mkiv", local("2026-12-28 23:00:00")),
                   rent_days=set())
        cs = {"state": "rented", "registered": True, "car": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV",
              "cls": "sports", "variant": None}
        EC.mark(p, cs, local("2026-12-29 00:05:00"), True, RULES["start_t"])
        self.assertEqual(p["rent_days"], {"2026-12-28"})
        q = person(rent=dict(pass_row("2026-12-28", "ks_toyota_supra_mkiv", local("2026-12-28 23:00:00")),
                             **pass_row("2026-12-29", "ks_toyota_supra_mkiv", local("2026-12-29 00:01:00"))),
                   rent_days=set())
        EC.mark(q, cs, local("2026-12-29 00:05:00"), True, RULES["start_t"], local("2026-12-28 23:50:00"))
        self.assertEqual(q["rent_days"], {"2026-12-29"})                   # both cover: the latest pass
        EC.mark(q, cs, local("2026-12-29 00:00:30"), True, RULES["start_t"], local("2026-12-28 23:50:00"))
        self.assertEqual(q["rent_days"], {"2026-12-29", "2026-12-28"})     # the new pass was not bought yet


class TestAdmin(unittest.TestCase):
    def test_unknown_rows(self):
        rows = EC.unknown_rows({"Some Mod Car GT": {"n": 14, "last": 5}, "Mercedes 190E 2.5-16 Evo II Custom": 3,
                                "Porsche 911": {"n": 2}, "": 9, 7: 1}, SHOP)
        self.assertEqual([r["name"] for r in rows], ["Some Mod Car GT", "Mercedes 190E 2.5-16 Evo II Custom",
                                                     "Porsche 911"])
        self.assertEqual([r["suggest"] for r in rows], [None, "ks_mercedes_190e_evo_ii", None])   # a tie -> None
        self.assertEqual(rows[0], {"name": "Some Mod Car GT", "n": 14, "last": 5, "suggest": None})
        many = {f"Car {i}": i for i in range(300)}
        self.assertEqual(len(EC.unknown_rows(many, SHOP)), 200)
        self.assertEqual(fx("cars_unknown.json")["cars_unknown"]["names"][1]["suggest"], "ks_mercedes_190e_evo_ii")

    def test_config_rows(self):
        old = {"shop": {"car_names": {"A": "ks_bmw_m4_gt3", "B": "ks_bmw_m4_gt3"}}}
        self.assertEqual(EC.config_rows(old, old), [])
        self.assertEqual(EC.config_rows(old, {"shop": {"car_names": {"A": "ks_bmw_m4_gt3"}}}),
                         ["CAR NAMES REMOVED: 1 (pays in those cars lose the registered-car bonus)"])
        self.assertEqual(EC.config_rows(old, {}),
                         ["CAR NAMES REMOVED: 2 (pays in those cars lose the registered-car bonus)"])
        self.assertEqual(EC.config_rows({}, old), [])

    def test_pure_module(self):
        with open(os.path.join(HERE, "evo_cars.py"), "rb") as f:
            raw = f.read()
        self.assertNotIn(b"\r\n", raw)
        src = raw.decode("utf-8")
        for bad in (r"\bopen\(", r"(?<![\w.])time\.time\(", r"^import (os|sys|socket|urllib)", r"\.now\(",
                    r"\.today\(", r"^import time"):
            self.assertIsNone(re.search(bad, src, re.M), bad)


if __name__ == "__main__":
    unittest.main()
