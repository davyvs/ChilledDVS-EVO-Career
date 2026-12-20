"""2026-12-20 (6.2) B1 engine: the CARS hooks in the career (CARS_RENT 1.2-1.6, 2.4, 3.1; INTEGRATION_62 2.2, 2.4,
2.7, K36, K37) against the real evo_cars.py: rent_car (check + fold, private row), the pass credit on buy_car, the
rp_car_use system item (car_use_action, refused while off), car_mark after a paid finish (car_stats, rent_days,
garage finishes), the exports (me.rent, me.car_stats, the shop doc's rent fields, rent_rules, car_names, texts),
cars_unknown, the sponsor texts after the start, and nothing of it while rent is off. Steam IDs below are made up.
Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_engine62_cars -q
"""
import copy
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E = _load("evo_career_b1_cars", os.path.join(HERE, "evo_career.py"))
with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as _f:
    RAW = json.load(_f)                 # never printed

B, D = "76561190000000302", "76561190000000304"
NAMES = {B: "Driver B", D: "Driver D"}
START = "2026-12-21 00:00:00"
T0 = "2026-12-21 10:00:00"
SUPRA, LIVE, DEALER = "ks_toyota_supra_mkiv", "Toyota Supra MKIV", "Toyota Supra (Mk IV)"


def cfg(enabled=True, start=START, aliases=None, progress=True):
    """Rent as given; P2's realism on from START (a day pass needs the realism bonus: CARS 1.2)."""
    raw = copy.deepcopy(RAW)
    raw["rent"] = {"enabled": enabled, "start": start}
    raw["progress"] = {"enabled": True, "realism": True, "start": START} if progress else {"enabled": False, "start": ""}
    raw["challenges"] = {"enabled": False, "start": ""}
    raw["police2"] = {"changes": []}
    if aliases:
        raw["shop"] = dict(raw["shop"], car_names=aliases)
    c = E.merged_config(raw)
    c["new_route"] = {"money": 100000, "xp": 50}
    return c


def _quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


class Career:
    def __init__(self, c, start=T0):
        self.c, self.t = c, E._epoch(start)
        self.entries = [{"sig": "run|cars|0", "type": "run", "ts": E.now_ts(self.t - 7200), "kind": "TIMEATTACK",
                         "aid": "8800", "sid": B, "driver": NAMES[B], "ms": 100000}]

    def result(self, at=None):
        return _quiet(E.compute, self.entries, self.c, None, at or self.t)

    def act(self, sid, action, params, dt=60):
        self.t += dt
        entry, msg = _quiet(E.check_action, self.result(), self.c, sid, action, params, self.t)
        self.entries.append(entry)
        return entry, msg

    def refused(self, sid, action, params, dt=60):
        self.t += dt
        try:
            _quiet(E.check_action, self.result(), self.c, sid, action, params, self.t)
        except ValueError as ex:
            return str(ex)
        raise AssertionError(f"{action} was not refused")

    def run(self, sid, aid, at, ms=100000):
        self.entries.append({"sig": f"run|cars|{aid}|{at}", "type": "run", "ts": E.now_ts(at), "kind": "TIMEATTACK",
                             "aid": str(aid), "sid": sid, "driver": NAMES[sid], "ms": ms})

    def me(self, sid, at=None):
        return E.private_doc(self.result(at), self.c)["players"][E.private_key(sid)]


class TestRent(unittest.TestCase):
    def test_rent_check_fold_and_private_row(self):
        k = Career(cfg())
        m = k.result()["people"][B]["money"]
        e, msg = k.act(B, "rent_car", {"car": SUPRA})
        self.assertEqual((e["car"], e["price"], e["day"]), (SUPRA, 150, "2026-12-21"))
        self.assertIn(DEALER, msg)
        self.assertIn("€150", msg)
        p = k.result()["people"][B]
        self.assertEqual(p["money"], m - 150)
        self.assertEqual(p["history"][-1]["what"], f"day pass: {DEALER} (until midnight)")
        self.assertNotIn("day pass", json.dumps(k.result()["recent"]))
        me = k.me(B)
        self.assertEqual([x["car"] for x in me["rent"]["passes"]], [SUPRA])
        self.assertEqual(k.refused(B, "rent_car", {"car": SUPRA}) != "", True)

    def test_pass_credit_on_buy_the_same_day(self):
        k = Career(cfg())
        m = k.result()["people"][B]["money"]
        k.act(B, "rent_car", {"car": SUPRA})
        e, msg = k.act(B, "buy_car", {"car": SUPRA})
        self.assertEqual(e["pass_credit"], 150)
        self.assertEqual(e["price"], 15000 - 150)
        self.assertIn("(today's €150 day pass taken off)", msg)
        p = k.result()["people"][B]
        rows = [h["money"] for h in p["history"] if h["what"].startswith(("day pass: ", "bought a "))]
        self.assertEqual(rows, [-150, -14850])                    # the pass and the car: 15,000 in all
        later = sum(h["money"] for h in p["history"] if h["at"] >= E.now_ts(E._epoch(T0) + 1)
                    and not h["what"].startswith(("day pass: ", "bought a ")))      # a badge for the first car
        self.assertEqual(p["money"], m - 15000 + later)
        self.assertIn(SUPRA, p["cars"])
        self.assertEqual(k.me(B)["rent"]["passes"], [])           # the pass is used

    def test_off_refuses_and_exports_nothing(self):
        for c, why in ((cfg(enabled=False), "day passes are not open yet"), (cfg(start=""), "day passes are not open yet"),
                       (cfg(start="2027-03-01 00:00:00"), "renting opens on 2027-03-01 00:00")):
            k = Career(c)
            self.assertEqual(k.refused(B, "rent_car", {"car": SUPRA}), why)
            self.assertEqual(k.refused(B, "rp_car_use", {"pieces": [{"car": LIVE, "from": int(k.t - 600),
                                                                     "to": int(k.t - 60), "mv": 300}]}),
                             "the car link is not open yet")
            me = k.me(B)
            self.assertNotIn("rent", me)
            self.assertNotIn("car_stats", me)
            r = k.result()
            self.assertNotIn("cars_unknown", r)
        shop_off = E.shop_doc_ext(cfg(enabled=False), Career(cfg(enabled=False)).result())
        self.assertNotIn("rent_rules", shop_off)
        self.assertNotIn("rent", shop_off["classes"][0])
        k = Career(cfg(progress=False))                 # rent on without the realism bonus: no day pass
        self.assertEqual(k.refused(B, "rent_car", {"car": SUPRA}), "day passes open with the realism bonus")

    def test_a_car_use_entry_changes_no_wallet_history_or_export(self):
        k = Career(cfg())
        t = k.t
        before_entries = list(k.entries)
        k.act(B, "rp_car_use", {"pieces": [{"car": LIVE, "from": int(t + 30), "to": int(t + 560), "mv": 500}]}, dt=600)
        now = k.t + 60
        r0 = _quiet(E.compute, before_entries, k.c, None, now)
        r1 = _quiet(E.compute, k.entries, k.c, None, now)
        p0, p1 = r0["people"][B], r1["people"][B]
        self.assertEqual((p0["money"], p0["xp"], p0["history"], p0["last"]),
                         (p1["money"], p1["xp"], p1["history"], p1["last"]))
        self.assertEqual(json.dumps(E.export_doc(r0, k.c)["drivers"]), json.dumps(E.export_doc(r1, k.c)["drivers"]))

    def test_shop_doc_rent_fields_while_enabled(self):
        c = cfg(start="2027-03-01 00:00:00", aliases={"Toyota Supra MKIV Drift": SUPRA})
        doc = E.shop_doc_ext(c, Career(c).result())
        self.assertEqual({x["id"]: x["rent"] for x in doc["classes"]}["sports"], 150)
        self.assertEqual({x["id"]: x["rent"] for x in doc["cars"]}[SUPRA], 150)
        rr = doc["rent_rules"]
        self.assertEqual((rr["pct"], rr["start"]), (1, "2027-03-01 00:00:00"))
        self.assertLessEqual(len(doc["car_names"]), 300)
        self.assertEqual(doc["car_names"].get(E.car_key("Toyota Supra MKIV Drift")), SUPRA)
        self.assertIsInstance(doc["texts"], dict)


class TestCarUse(unittest.TestCase):
    def test_car_use_and_car_mark_after_a_paid_finish(self):
        k = Career(cfg())
        k.act(B, "rent_car", {"car": SUPRA})
        t = k.t
        e, msg = k.act(B, "rp_car_use", {"pieces": [{"car": LIVE, "from": int(t + 30), "to": int(t + 560), "mv": 500}]},
                       dt=600)
        self.assertEqual(msg, "car time noted (1 piece)")
        self.assertEqual(e["type"], "car_use")
        k.run(B, 8801, t + 500)                              # a new route finished in the rented Supra
        me = k.me(B, k.t + 60)
        st = me["car_stats"]
        self.assertEqual((st["driven"], st["rent_days"]), (1, 1))
        self.assertEqual(st["classes"], ["sports"])
        self.assertEqual(st["last"]["car"], SUPRA)

    def test_garage_rows_whitelist_and_finishes(self):
        k = Career(cfg())
        k.act(B, "buy_car", {"car": SUPRA})
        t = k.t
        k.act(B, "rp_car_use", {"pieces": [{"car": LIVE, "from": int(t + 30), "to": int(t + 560), "mv": 500}]}, dt=600)
        k.run(B, 8802, t + 500)
        g = k.me(B, k.t + 60)["garage"]
        self.assertEqual(list(g[0]), ["id", "name", "class", "price", "paid", "starter", "finishes"])
        self.assertEqual(g[0]["finishes"], 1)
        k2 = Career(cfg(enabled=False))
        k2.act(B, "buy_car", {"car": SUPRA})
        self.assertEqual(list(k2.me(B)["garage"][0]), ["id", "name", "class", "price", "paid", "starter"])

    def test_cars_unknown_rows_and_file(self):
        k = Career(cfg())
        t = k.t
        k.act(B, "rp_car_use", {"pieces": [{"car": "Mystery Car 9000", "from": int(t + 30), "to": int(t + 560),
                                            "mv": 500}]}, dt=600)
        r = k.result()
        names = [x["name"] for x in r["cars_unknown"]]
        self.assertIn("Mystery Car 9000", names)
        tmp = tempfile.mkdtemp(prefix="b1_cu_")
        self.addCleanup(shutil.rmtree, tmp, True)
        saved = E.EXPORT
        try:
            E.EXPORT = os.path.join(tmp, "career_board.json")
            E._write_cars_unknown(r)
            with open(os.path.join(tmp, "cars_unknown.json"), encoding="utf-8") as f:
                doc = json.load(f)
            self.assertEqual(sorted(doc), ["names", "updated"])
            self.assertIn("Mystery Car 9000", [x["name"] for x in doc["names"]])
            E._write_cars_unknown({})                        # rent off: no key, nothing written or removed
        finally:
            E.EXPORT = saved

    def test_sponsor_garage_text_after_the_start_only(self):
        self.assertEqual(E._rent_note(cfg(), E._epoch(T0)), " (a rental does not count)")
        self.assertEqual(E._rent_note(cfg(start="2027-03-01 00:00:00"), E._epoch(T0)), "")
        self.assertEqual(E._rent_note(cfg(enabled=False), E._epoch(T0)), "")
        deal = {"terms": {"garage": ["sports"]}}
        txt = E.sponsor_terms_text(cfg(), deal, E._epoch(T0))
        self.assertTrue(txt[0].endswith("in your garage (a rental does not count)"), txt)
        txt = E.sponsor_terms_text(cfg(enabled=False), deal, E._epoch(T0))
        self.assertTrue(txt[0].endswith("in your garage"), txt)


if __name__ == "__main__":
    unittest.main()
