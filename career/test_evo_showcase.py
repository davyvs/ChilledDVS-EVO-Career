"""Driver pages (evo_showcase.py), the engine side: off = the same exports and an unknown action; nobody has a page
until they ask; what a page and the weekly lists hold; what never gets on them; the shape check; the texts of the link
preview. Made-up Steam IDs. Run: python run_test.py test_evo_showcase"""
import contextlib
import copy
import io
import json
import sys
import unittest
from unittest.mock import patch

import evo_actions
import evo_cars
import evo_showcase as S
from test_evo_rp_career import A, B, C, CAM0, D, NAMES, STEAM, Career, ec, rp_cfg


def cfg(on=True, **over):
    c = rp_cfg()
    c["showcase"] = dict({"enabled": on, "taxi_min_rides": 2, "clean_min_km": 5}, **over)
    c["crews"] = dict(c["crews"], enabled=True)
    c["achievements"] = {"enabled": True, "list": [
        {"id": "first", "name": "First Finish", "group": "Routes", "metric": "routes", "target": 1, "money": 0, "xp": 0},
        {"id": "speedy", "name": "Speed Demon", "group": "Police", "metric": "fines", "target": 3, "money": 0, "xp": 0}]}
    return c


def strip(doc):
    return json.dumps({k: v for k, v in doc.items() if k != "updated"}, ensure_ascii=False, sort_keys=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.k = Career(cfg())

    def on(self, sid, **p):
        return self.k.act(sid, "page_set", dict({"on": True}, **p))

    def refuse(self, sid, **p):
        with self.assertRaises(ValueError) as cm:
            self.k.act(sid, "page_set", p)
        return str(cm.exception)

    def doc(self, at=None):
        r = self.k.result(at)
        return ec.private_doc(r, self.k.c)

    def page(self, sid, at=None):
        d = self.doc(at)
        return d["showcase"]["pages"].get(d["players"][ec.private_key(sid)]["showcase"]["id"])

    def job(self, sid, kind="delivery", stars=0, km=10.0, title="Bread to Adenau", days_ago=0):
        """A done job straight into the ledger (what check_action would have stored)."""
        self.k.tick()
        t = self.k.t - days_ago * 86400
        n = len(self.k.entries)
        self.k.entries.append({"sig": f"j{n}", "seq": n, "type": "rp_job", "ts": ec.now_ts(t), "t": t, "sid": sid, "secs": 60,
                               "job_id": f"j{n}", "pay": 100, "kind": kind, "stars": stars, "route_km": km, "title": title})

    def car(self, sid, car, km, ago=600, secs=600, sig=None):
        n = len(self.k.entries)
        to = int(self.k.t - ago)
        self.k.entries.append({"sig": sig or f"c{n}", "seq": n, "type": "car_use", "ts": ec.now_ts(self.k.t), "sid": sid,
                               "pieces": [{"car": car, "from": to - secs, "to": to, "mv": secs, "id": "", "km": km}]})


class SwitchTests(Base):
    def test_off_changes_nothing(self):
        c = cfg()
        del c["showcase"]
        off, none = Career(cfg(False)), Career(c)
        self.assertNotIn("showcase", off.result())
        for f in (ec.export_doc, ec.private_doc):
            self.assertEqual(strip(f(off.result(), off.c)), strip(f(none.result(), none.c)))
        with self.assertRaisesRegex(ValueError, "not open yet"):
            off.act(A, "page_set", {"on": True})

    def test_an_entry_never_moves_money_or_xp(self):
        self.job(A)
        r0 = self.k.result()
        before = strip(ec.export_doc(r0, self.k.c))
        self.on(A)
        self.assertEqual(strip(ec.export_doc(self.k.result(), self.k.c)), before)
        off = copy.deepcopy(self.k.c)
        off["showcase"]["enabled"] = False      # an engine that does not know the pages folds the ledger the same
        self.assertEqual(strip(ec.export_doc(ec.compute(self.k.entries, off, now=self.k.t), off)),
                         strip(ec.export_doc(ec.compute(self.k.entries[:-1], off, now=self.k.t), off)))
        self.assertEqual(ec.export_doc(self.k.result(), self.k.c)["showcase"], {"on": True})

    def test_nobody_has_a_page_until_they_ask_and_the_link_stays(self):
        self.assertEqual(self.doc()["showcase"]["pages"], {})
        self.assertEqual(self.refuse(A, on=False), "nothing changed")
        self.assertEqual(self.on(A), "your page is public")
        d = self.doc()
        (pid, pg), = d["showcase"]["pages"].items()
        self.assertRegex(pid, r"^[0-9a-f]{10}$")
        self.assertEqual((pg["driver"], d["players"][ec.private_key(A)]["showcase"]["on"],
                          d["players"][ec.private_key(B)]["showcase"]["on"]), ("Anna", True, False))
        self.assertEqual(self.refuse(A, on=True), "nothing changed")
        self.assertEqual(self.k.act(A, "page_set", {"on": False}), "your page is private")
        d = self.doc()
        self.assertEqual((d["showcase"]["pages"], d["showcase"]["week"]["km"]), ({}, []))
        self.on(A)
        self.assertEqual(list(self.doc()["showcase"]["pages"]), [pid])
        self.on(B)
        self.assertEqual(len(self.doc()["showcase"]["pages"]), 2)


class PageTests(Base):
    def test_what_is_on_it_and_what_never_is(self):
        self.k.act(A, "starter_car", {"car": next(i for i, x in ec.shop(self.k.c)["cars"].items() if x["class"] == "street")})
        self.k.act(A, "crew_create", {"name": "Night Shift", "tag": "NS"})
        self.on(A)
        self.job(A, "taxi", 5, 12)
        self.job(A, "taxi", 4, 12)
        self.car(A, "BMW M4", 30, ago=5000)
        self.car(A, "Audi RS3", 9, ago=900)
        self.k.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 120, "limit": 50})
        pg = self.page(A)
        self.assertEqual((pg["crew"]["name"], pg["crew"]["tag"], pg["rp"]["jobs"], pg["rp"]["taxi"]), ("Night Shift", "NS", 2, 4.5))
        self.assertEqual((pg["km"], pg["fav"]), (39, {"name": "BMW M4", "km": 30}))      # 39 seen by the app > 24 of jobs
        self.assertEqual((len(pg["garage"]), pg["of"], pg["since"]), (1, 4, "2026-12-20"))
        self.assertEqual((pg["laps"][0]["ms"], pg["laps"][0]["pos"], pg["laps"][0]["of"]), (100001, 1, 1))
        self.assertGreaterEqual(pg["badges"]["n"], 1)
        text = json.dumps(self.doc()["showcase"])
        self.assertIsNone(STEAM.search(text))
        for sid in NAMES:
            self.assertNotIn(ec.private_key(sid), text)
        self.assertNotIn("Bert", text)
        self.assertNotRegex(text.lower(), r'"(money|wallet|fines?|busted|debt|last_seen)"')

    def test_police_badges_stay_off(self):
        self.on(A)
        r = self.k.result()
        bad = [a for a in r["ach_defs"] if a["metric"] in ec.ACH_POLICE_METRICS]
        self.assertTrue(bad)
        n = self.page(A)["badges"]["n"]
        r["people"][A]["ach"][bad[0]["id"]] = "2026-12-20 15:00:00"
        pg = next(iter(ec.private_doc(r, self.k.c)["showcase"]["pages"].values()))
        self.assertEqual(pg["badges"]["n"], n)
        self.assertNotIn(bad[0]["name"], json.dumps(pg))

    def test_an_impounded_car_does_not_tell(self):
        self.on(A)
        r = self.k.result()
        car = next(iter(ec.shop(self.k.c)["cars"]))
        r["people"][A]["impounded"][car] = {"name": "x"}
        self.assertEqual(len(next(iter(ec.private_doc(r, self.k.c)["showcase"]["pages"].values()))["garage"]), 1)

    def test_garage_off_and_the_own_pick(self):
        cars = ec.shop(self.k.c)["cars"]
        cid = next(i for i, x in cars.items() if x["class"] == "street")
        self.assertEqual(self.refuse(A, on=True, car=cid), "pick a car from your own garage")
        self.k.act(A, "starter_car", {"car": cid})
        self.on(A, car=cid, garage=False)
        pg = self.page(A)
        self.assertEqual((pg["fav"]["name"], "garage" in pg), (cars[cid]["name"], False))

    def test_going_private_never_fails_on_a_lost_car(self):
        cars = ec.shop(self.k.c)["cars"]
        cid, other = [i for i, x in cars.items() if x["class"] == "street"][:2]
        self.k.act(A, "starter_car", {"car": cid})
        self.on(A, car=cid)
        self.assertEqual(self.k.act(A, "page_set", {"on": False, "car": other}), "your page is private")
        self.assertEqual(self.doc()["showcase"]["pages"], {})

    def test_an_impounded_favourite_stays(self):
        cid = next(i for i, x in ec.shop(self.k.c)["cars"].items() if x["class"] == "street")
        self.k.act(A, "starter_car", {"car": cid})
        self.on(A, car=cid)
        before = self.page(A)
        r = self.k.result()
        r["people"][A]["cars"].pop(cid)
        r["people"][A]["impounded"][cid] = {"name": "x"}
        self.assertEqual(next(iter(ec.private_doc(r, self.k.c)["showcase"]["pages"].values())), before)

    def test_one_odd_career_costs_one_page(self):
        self.on(A)
        self.on(B)
        self.job(B, km=30)
        r = self.k.result()
        with contextlib.redirect_stdout(io.StringIO()) as said:
            r["people"][A]["history"] = [{"what": "won a race against 2 drivers"}]
            d = S.pages(r, self.k.c, self.helpers(r))
        self.assertEqual([p["driver"] for p in d["pages"].values()], ["Bert"])
        self.assertEqual([x["driver"] for x in d["week"]["km"]], ["Bert"])
        self.assertIsNone(STEAM.search(said.getvalue()))

    def helpers(self, r):
        got = {}
        with patch.object(S, "pages", lambda *a: got.update(E=a[2])), patch.object(ec, "_mod62", lambda n, f=ec._mod62: S if n == "evo_showcase" else f(n)):
            ec._showcase_pages(r, self.k.c, ec.shop(self.k.c), {"public": {}})
        return got["E"]

    def test_the_same_minutes_twice_count_once(self):
        self.on(A)
        self.car(A, "BMW M4", 10, ago=900, sig="x1")
        self.car(A, "BMW M4", 10, ago=900, sig="x1")
        self.car(A, "BMW M4", 10, ago=890, sig="x2")
        self.car(B, "BMW M4", 10)
        self.assertEqual(self.page(A)["km"], 10)
        self.assertNotIn(B, self.k.result()["showcase"]["km"])

    def test_highlights(self):
        self.on(B)
        self.k.tick()
        n = len(self.k.entries)
        self.k.entries.append({"sig": "rec", "type": "run", "ts": ec.now_ts(self.k.t), "kind": "TIMEATTACK", "aid": "1001",
                               "sid": B, "driver": "Bert", "ms": 90000})
        self.k.tick()
        self.k.entries.append({"sig": f"race{n}", "type": "race", "ts": ec.now_ts(self.k.t), "kind": "RACE", "aid": "7",
                               "players": [{"sid": s, "driver": NAMES[s], "pos": i, "status": "finished"}
                                           for i, s in enumerate((B, A, C), 1)]})
        hi = self.page(B)["high"]
        self.assertLessEqual(len(hi), S.HIGHLIGHTS)
        self.assertIn(("win", "2"), [(x["k"], x["what"]) for x in hi])
        self.assertIn("record", [x["k"] for x in hi])
        self.assertTrue(all(x["k"] in S.HIGH_KINDS and len(x["at"]) == 10 for x in hi))


class WeekTests(Base):
    def test_lists(self):
        for sid in (A, B, C):
            self.on(sid, clean=sid != C)
        for sid, stars in ((A, 4), (A, 4), (B, 5), (B, 5), (C, 5), (D, 5), (D, 5)):
            self.job(sid, "taxi", stars, 8)
        self.job(A, km=30)
        self.k.act(B, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 120, "limit": 50})
        w = self.doc()["showcase"]["week"]
        self.assertEqual([(x["driver"], x["km"]) for x in w["km"]], [("Anna", 46.0), ("Bert", 16.0), ("Cleo", 8.0)])
        self.assertEqual([(x["driver"], x["stars"], x["rides"]) for x in w["taxi"]], [("Bert", 5.0, 2), ("Anna", 4.0, 2)])
        self.assertEqual([x["driver"] for x in w["clean"]], ["Anna"])       # Bert has a fine, Cleo did not tick the box
        self.assertNotIn("Dirk", json.dumps(w))                            # no page, no list

    def test_a_fake_plate_is_not_clean(self):
        p = {"rp": {"fines": [], "busted": []}, "fake_spans": [["m4", 50, 80]]}
        self.assertFalse(S._was_clean(p, 60, 100))
        self.assertTrue(S._was_clean(p, 80, 100))
        self.assertFalse(S._was_clean({"rp": {"fines": [{"t": 60}]}}, 60, 100))
        self.assertFalse(S._was_clean({"rp": {"busted": [70]}}, 60, 100))
        self.assertTrue(S._was_clean({}, 60, 100))

    def test_a_new_week_and_the_winners_of_the_last(self):
        self.on(A)                      # Sunday 20 December
        self.job(A, km=30)
        later = self.k.t + 2 * 86400
        d = self.doc(later)["showcase"]
        self.assertEqual((d["week"]["from"], d["week"]["km"], d["last"]["km"][0]["km"]), ("2026-12-21", [], 30.0))

    def test_best_crew(self):
        self.k.act(A, "crew_create", {"name": "Night Shift", "tag": "NS"})
        self.k.act(B, "crew_create", {"name": "Day Shift", "tag": "DS"})
        for sid in (A, B, B):
            self.job(sid)
        self.assertEqual([(x["name"], x["jobs"]) for x in self.doc()["showcase"]["week"]["crew"]], [("Day Shift", 2), ("Night Shift", 1)])


class ShapeTests(unittest.TestCase):
    def test_validate(self):
        ok = {"on": True, "clean": False, "garage": True, "car": ""}
        self.assertEqual(evo_actions.validate_user("page_set", {"on": True, "id": "x"}), ("page_set", ok))
        self.assertEqual(evo_actions.validate("page_set", ok), ("page_set", ok))
        self.assertEqual(evo_actions.describe("page_set", ok), "Public driver page: on")
        for bad in ({}, {"on": 1}, {"on": True, "clean": "yes"}, {"on": True, "car": "../x"}, {"on": True, "car": 5}, None):
            with self.assertRaises(ValueError):
                evo_actions.validate("page_set", bad)

    def test_a_missing_module_is_a_refusal(self):
        with patch.dict(sys.modules, {"evo_showcase": None}), self.assertRaisesRegex(ValueError, "not open yet"):
            evo_actions.validate("page_set", {"on": True})

    def test_rules_and_torn_entries(self):
        self.assertEqual(S.rules({"showcase": {"enabled": 1, "top": 999, "clean_min_km": True}}), S.DEFAULTS)
        self.assertEqual(S.state([None, {"type": "page_set"}, {"type": "page_set", "sid": A, "ts": "x", "on": True, "page": "zz"}],
                                 str, evo_cars.clean_piece), {"sets": {}, "km": {}})


if __name__ == "__main__":
    unittest.main()
