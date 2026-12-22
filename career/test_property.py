"""Houses, businesses and crew headquarters (evo_property.py) in the real career: buying, one owner, selling back, the
share of what others pay, the crew bonus, the Monday bill, too long away, the exports, the repair at home. Made-up IDs.
    python run_test.py test_property
"""
import copy
import io
import json
import os
import pickle
import sys
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_actions as A  # noqa: E402
import evo_career as E  # noqa: E402
import evo_property as P  # noqa: E402

AA, BB, CC, DD = ("7656119000000040" + str(i) for i in range(1, 5))
NAMES = {AA: "Driver A", BB: "Driver B", CC: "Driver C", DD: "Driver D"}
START = "2026-12-21 00:00:00"           # a Monday
T0 = E._epoch("2026-12-22 10:00:00")
DAY = 86400
CAT = P.places()
HOUSE = {t: [i for i, q in CAT.items() if q["k"] == "house" and q["t"] == t] for t in (0, 1, 2)}
FUEL = [i for i, q in CAT.items() if q["k"] == "fuel"]
GAR = [i for i, q in CAT.items() if q["k"] == "garage"]
HQ = [i for i, q in CAT.items() if q["k"] == "hq"]


def cfg(on=True, damage=False, **kw):
    raw = {"property": dict({"enabled": on, "start": START}, **kw), "crews": {"enabled": True}}
    if damage:
        raw["condition"] = {"enabled": True, "start": START, "changes": []}
    c = E.merged_config(raw)
    c["new_route"] = {"money": 0, "xp": 50}
    c["finish"] = dict(c["finish"], money=0, xp=0)
    return c


class World:
    def __init__(self, c, money=1_000_000):
        self.c, self.t, self.n, self.entries = c, T0, 0, []
        for s in NAMES:
            self.drive(s, T0 - 7200)
            self.add(T0 - 7000, type="admin_money", sid=s, money=money)

    def add(self, at, **e):
        self.n += 1
        self.entries.append(dict({"sig": f"x{self.n}", "seq": self.n, "ts": E.now_ts(at), "t": at}, **e))

    def drive(self, sid, at):
        self.add(at, type="run", kind="TIMEATTACK", aid=str(8800 + self.n), sid=sid, driver=NAMES[sid], ms=100000)

    def fuel(self, sid, cost, at, station=None, **kw):
        self.add(at, **dict(dict(type="rp_fuel", sid=sid, litres=40.0, cost=cost, at_station=True,
                                 station_id=station or CAT[FUEL[0]]["ids"][0]), **kw))

    def job(self, sid, pay, at):
        self.add(at, type="rp_job", sid=sid, job_id=f"j{self.n}", pay=pay, kind="delivery", title="Boxes", secs=60)

    def result(self, at=None):
        with redirect_stdout(io.StringIO()):
            return E.compute(self.entries, self.c, None, at or self.t)

    def act(self, sid, action, dt=60, **params):
        self.t += dt
        kind, payload = A.validate(action, params)
        with redirect_stdout(io.StringIO()):
            entry, msg = E.check_action(self.result(), self.c, sid, kind, payload, self.t)
        self.entries.append(entry)
        return msg

    def buy(self, sid, i, show=False):
        q = CAT[i]
        r = P.at(P.rows(self.c), self.t)
        return self.act(sid, "prop_buy", prop=i, quote=P.price_of(r, q["k"], q["t"]), show=show)

    def crew(self, *sids):
        self.act(sids[0], "crew_create", name="Night Shift", tag="NS", mode="open", gate="all", reqs=[])
        cid = self.entries[-1]["crew"]
        for s in sids[1:]:
            self.act(s, "crew_join", crew=cid)
        return cid

    def money(self, sid, at=None):
        return self.result(at)["people"][sid]["money"]

    def me(self, sid, at=None):
        return E.private_doc(self.result(at), self.c)["players"][E.private_key(sid)]


class Base(unittest.TestCase):
    def no(self, text, fn, *a, **kw):
        with self.assertRaises(ValueError) as x:
            fn(*a, **kw)
        self.assertIn(text, str(x.exception))


class Places(Base):
    def test_the_list(self):
        self.assertGreaterEqual(len(CAT), 100)
        for i, q in CAT.items():
            self.assertRegex(i, r"^[A-Za-z0-9_]{2,40}\Z")
            self.assertLess(((q["x"] - q["g"][0]) ** 2 + (q["z"] - q["g"][1]) ** 2) ** 0.5, 100)
            self.assertTrue(P.entry_ok({"type": "prop_buy", "prop": i, "price": 1, "place": q, "crew": "c"}))
            if q["k"] == "house":
                self.assertIn(", plot ", q["n"])        # never a real address
        self.assertEqual(len({q["n"] + q["v"] for q in CAT.values()}), len(CAT))
        self.assertTrue(HOUSE[0] and HOUSE[1] and HOUSE[2] and len(FUEL) >= 2 and GAR and len(HQ) >= 10)

    def test_the_list_is_what_the_map_gives(self):
        import evo_property_data as D
        import evo_rp
        import evo_world
        rows = D.build(evo_world.load_world(os.path.join(HERE, "eifel_world.json")), evo_rp)
        self.assertEqual({r["id"]: r for r in rows}, CAT)


class Off(Base):
    def test_off_changes_nothing(self):
        w = World(cfg(False))
        w.fuel(BB, 100, T0)
        plain = copy.deepcopy(w.c)
        plain.pop("property")
        r1, r2 = w.result(), None
        c, w.c = w.c, plain
        r2 = w.result()
        for doc in (lambda r, k: E.export_doc(r, k, ""), E.private_doc):
            a, b = doc(r1, c), doc(r2, plain)
            a.pop("updated"), b.pop("updated")
            self.assertEqual(json.dumps(a), json.dumps(b))
        self.assertNotIn("property", r1)
        w.c = c
        self.no("not open yet", w.act, AA, "prop_buy", prop=HOUSE[0][0], quote=10 ** 6)

    def test_before_the_start(self):
        w = World(cfg(start="2026-12-30 00:00:00"))
        self.no("not open yet", w.act, AA, "prop_buy", prop=HOUSE[0][0], quote=10 ** 6)
        self.assertNotIn("property", w.me(AA))

    def test_turning_it_on_later_keeps_the_old_money(self):
        w = World(cfg(False))
        w.fuel(BB, 100, T0)
        w.job(CC, 500, T0)
        old = {s: (w.money(s), w.result()["people"][s]["xp"]) for s in NAMES}
        w.c = cfg()
        self.assertEqual({s: (w.money(s), w.result()["people"][s]["xp"]) for s in NAMES}, old)


class Buying(Base):
    def test_buy_one_owner_sell(self):
        w = World(cfg())
        i = HOUSE[1][0]
        self.assertIn("is yours for", w.buy(AA, i))
        self.assertEqual(w.money(AA), 880_000)
        self.no("owner already", w.buy, BB, i)
        self.no("a house already", w.buy, AA, HOUSE[0][0])
        self.no("not your place", w.act, BB, "prop_sell", prop=i)
        me = w.me(AA)["property"]
        self.assertEqual([q["id"] for q in me["mine"]], [i])
        self.assertEqual((me["mine"][0]["sell"], me["bill"]), (72_000, 600))
        self.assertIn("back", w.act(AA, "prop_sell", prop=i))
        self.assertEqual(w.money(AA), 952_000)
        w.buy(BB, i)                                       # free again

    def test_refusals(self):
        w = World(cfg(), money=50_000)
        self.no("not have enough money", w.buy, AA, HOUSE[0][0])
        self.no("price is now", w.act, AA, "prop_buy", prop=HOUSE[0][0], quote=5)
        self.no("pick a place", w.act, AA, "prop_buy", prop="H1_1", quote=5)
        self.no("look at the price", w.act, AA, "prop_buy", prop=HOUSE[0][0])
        self.no("pick a place", w.act, AA, "prop_sell", prop="../x")
        self.no("need a crew", w.buy, AA, HQ[0])
        w = World(cfg(biz_min_xp=300))
        self.no("300 XP", w.buy, AA, FUEL[0])

    def test_business_limits(self):
        w = World(cfg(biz_min_xp=0))
        w.buy(AA, FUEL[0])
        self.no("a fuel station already", w.buy, AA, FUEL[1])
        self.no("when car damage starts", w.buy, AA, GAR[0])
        w = World(cfg(damage=True, biz_min_xp=0, biz_per_kind=5))
        w.c["condition"] = {"enabled": True, "start": START}
        with patched_required():
            w.buy(AA, FUEL[0])
            w.buy(AA, GAR[0])
            self.no("2 businesses at most", w.buy, AA, GAR[1])

    def test_closed_for_sale(self):
        w = World(cfg(changes=[{"from": "2026-12-22 12:00:00", "open": False}]))
        w.buy(AA, HOUSE[0][0])
        w.t = T0 + 3 * 3600
        self.no("no places are for sale", w.buy, BB, HOUSE[0][1])
        at = T0 + 200 * DAY
        self.assertEqual(w.money(AA, at), 940_000)          # no bill, nothing lost
        self.assertEqual(len(w.me(AA, at)["property"]["mine"]), 1)


class patched_required:
    """The damage part lives in another branch: its switch is read here, its module is not needed."""
    def __enter__(self):
        self.f = E._required62
        E._required62 = lambda c, now: [m for m in self.f(c, now) if m != "evo_condition"]

    def __exit__(self, *a):
        E._required62 = self.f


class Income(Base):
    def setUp(self):
        self.w = World(cfg(biz_min_xp=0))
        self.w.buy(AA, FUEL[0])
        self.have = self.w.money(AA)

    def test_a_share_of_what_others_pay(self):
        w = self.w
        w.fuel(BB, 105, w.t + 10)
        w.fuel(CC, 100, w.t + 20)
        w.fuel(AA, 500, w.t + 30)                           # the owner's own fuel pays him nothing
        w.fuel(BB, 900, w.t + 40, at_station=False)         # not at a station
        w.fuel(BB, 900, w.t + 50, station=CAT[FUEL[1]]["ids"][0])     # another station
        self.assertEqual(w.money(AA, w.t + 60), self.have - 500)      # paid at midnight, not before
        self.assertEqual(w.me(AA, w.t + 60)["property"]["today"], 20)
        r = w.result(w.t + DAY)
        self.assertEqual(r["people"][AA]["money"], self.have - 500 + 20)
        row = r["people"][AA]["history"][-1]
        self.assertEqual((row["what"], row["at"], row["xp"]), ("yesterday at your business", "2026-12-23 00:00:00", 0))
        q = w.me(AA, w.t + DAY)["property"]["mine"][0]
        self.assertEqual((q["week"], q["earned"]), (20, 20))

    def test_every_id_of_one_station_counts(self):
        two = next(i for i in FUEL if len(CAT[i]["ids"]) == 2)
        w = World(cfg(biz_min_xp=0))
        w.buy(AA, two)
        for x in CAT[two]["ids"]:
            w.fuel(BB, 100, w.t + 5, station=x)
        self.assertEqual(w.money(AA, w.t + DAY), 850_000 + 20)

    def test_day_limit(self):
        for k in range(5):
            self.w.fuel(BB, 10_000, self.w.t + 10 + k)
        self.assertEqual(self.w.money(AA, self.w.t + DAY), self.have + 1500)

    def test_a_fuel_debt_pays_nobody(self):
        w = World(cfg(biz_min_xp=0), money=150_000)
        w.buy(AA, FUEL[0])
        w.add(w.t + 1, type="admin_money", sid=BB, money=-149_950)
        w.fuel(BB, 1000, w.t + 10)                          # only 50 in the wallet, 950 becomes debt
        self.assertEqual(w.money(AA, w.t + DAY), 5)

    def test_friends_never_gain(self):
        w = self.w
        before = w.money(AA) + w.money(BB)
        for k in range(20):
            w.fuel(BB, 100, w.t + k)
        self.assertLess(w.money(AA, w.t + DAY) + w.money(BB, w.t + DAY), before)

    def test_garage_share_and_repair_at_home(self):
        w = World(cfg(damage=True, biz_min_xp=0))
        with patched_required():
            w.buy(AA, GAR[0])
            w.buy(BB, HOUSE[0][0])
            book = w.result()["property"]
            g, h = CAT[GAR[0]], CAT[HOUSE[0][0]]
            here = {"what": "full", "spot": {"x": g["x"] + 20, "z": g["z"], "v": 0, "at": w.t}}
            self.assertEqual(P.repair_spot(book, CC, here), (here, GAR[0]))
            w.add(w.t + 5, type="car_repair", sid=CC, car="x", price=1000, what="full", garage=True, at_prop=GAR[0])
            w.add(w.t + 6, type="car_repair", sid=CC, car="x", price=1000, what="full", garage=False)
            self.assertEqual(w.money(AA, w.t + DAY), 880_000 + 100)
            home = {"what": "urgent", "spot": {"x": h["g"][0], "z": h["g"][1], "v": 0, "at": w.t}}
            got = P.repair_spot(book, BB, home)[0]["spot"]
            self.assertTrue(any((q["x"], q["z"]) == (got["x"], got["z"]) for q in CAT.values() if q["k"] == "garage"))
            self.assertEqual(P.repair_spot(book, CC, home), (home, None))            # not his house
            full = dict(home, what="full")
            self.assertEqual(P.repair_spot(book, BB, full), (full, None))            # small repairs only


class Headquarters(Base):
    def test_bonus(self):
        w = World(cfg())
        cid = w.crew(AA, BB, CC)
        self.no("only the Founder", w.buy, BB, HQ[0])
        w.buy(AA, HQ[0], show=True)
        self.no("a headquarters already", w.buy, AA, HQ[1])
        w.job(BB, 1000, w.t + 10)
        w.job(DD, 1000, w.t + 20)                           # not in the crew
        w.job(CC, 100_000, w.t + 30)                        # the day limit
        m = {s: w.money(s, w.t + DAY) - w.money(s, w.t + 40) for s in NAMES}
        self.assertEqual(m, {AA: 0, BB: 40, CC: 300, DD: 0})
        hq = w.me(BB)["property"]["hq"]
        self.assertEqual((hq["run"], hq["works"]), (False, True))
        pub = E.export_doc(w.result(), w.c)["property"]
        self.assertEqual(pub["shown"], [{"id": HQ[0], "driver": "Driver A", "crew": "Night Shift", "tag": "NS"}])
        self.assertEqual(w.result()["property"].s["own"][HQ[0]]["crew"], cid)

    def test_too_small_a_crew(self):
        w = World(cfg())
        w.crew(AA, BB)
        w.buy(AA, HQ[0])
        w.job(BB, 1000, w.t + 10)
        self.assertEqual(w.money(BB, w.t + DAY), 1_001_000)

    def test_a_closed_crew_sells_it(self):
        w = World(cfg())
        cid = w.crew(AA)
        w.buy(AA, HQ[0])
        have = w.money(AA)
        w.act(AA, "crew_leave", crew=cid)
        r = w.result(w.t + DAY)
        self.assertEqual(r["property"].s["own"], {})
        self.assertEqual(r["people"][AA]["money"], have + 150_000)


class Bills(Base):
    def test_every_monday(self):
        w = World(cfg())
        w.buy(AA, HOUSE[2][0])
        have = w.money(AA)
        monday = E._epoch("2026-12-28 00:00:00")
        self.assertEqual(w.money(AA, monday - 1), have)
        self.assertEqual(w.money(AA, monday + 1), have - 1200)
        self.assertEqual(w.money(AA, monday + 7 * DAY + 1), have - 2400)
        self.assertEqual(w.me(AA)["property"]["bill_t"], int(monday))

    def test_bought_on_sunday_pays_a_week_later(self):
        w = World(cfg())
        w.t = E._epoch("2026-12-27 20:00:00")
        w.buy(AA, HOUSE[2][0])
        self.assertEqual(w.money(AA, w.t + DAY), 750_000)

    def test_not_paid(self):
        w = World(cfg(biz_min_xp=0), money=150_000)
        w.buy(AA, FUEL[0])
        self.assertEqual(w.money(AA), 0)
        mon = E._epoch("2026-12-28 00:00:00")
        q = w.me(AA, mon + 5)["property"]["mine"][0]
        self.assertEqual((q["owed"], q["left"], q["sell"]), (350, 2, 89_650))
        w.fuel(BB, 1000, mon + 10)                          # closed: no share
        self.assertEqual(w.money(AA, mon + DAY + 5), 0)
        w2 = copy.deepcopy(w)
        w2.add(mon + DAY, type="admin_money", sid=AA, money=5000)
        self.assertEqual(w2.money(AA, mon + 7 * DAY + 5), 4300)              # both weeks
        self.assertEqual(w2.me(AA, mon + 7 * DAY + 5)["property"]["mine"][0]["owed"], 0)
        r = w.result(mon + 14 * DAY + 5)                    # the third Monday: the bank takes it
        self.assertEqual(r["property"].s["own"], {})
        self.assertEqual(r["people"][AA]["money"], 90_000 - 1050)
        self.assertEqual(w.me(AA, mon + 14 * DAY + 5)["property"]["gone"]["why"], "unpaid")

    def test_too_long_away(self):
        w = World(cfg(biz_min_xp=0))
        w.buy(AA, FUEL[0])
        w.buy(AA, HOUSE[0][0])
        w.buy(BB, FUEL[1])
        w.drive(BB, w.t + 20 * DAY)
        at = w.t + 32 * DAY
        self.assertEqual([q["k"] for q in w.me(AA, at)["property"]["mine"]], ["house"])
        self.assertEqual(w.me(AA, at)["property"]["gone"]["why"], "away")
        self.assertEqual([q["k"] for q in w.me(BB, at)["property"]["mine"]], ["fuel"])
        self.assertEqual(w.me(AA, w.t + 92 * DAY)["property"]["mine"], [])


class Shown(Base):
    def test_only_when_the_owner_wants(self):
        w = World(cfg())
        i = HOUSE[0][0]
        w.buy(AA, i)
        pub = E.export_doc(w.result(), w.c)["property"]
        self.assertEqual((pub["taken"], pub["shown"]), ([i], []))
        w.act(AA, "prop_show", prop=i, on=True)
        doc = E.export_doc(w.result(), w.c)
        self.assertEqual(doc["property"]["shown"], [{"id": i, "driver": "Driver A"}])
        self.assertFalse(any(s in json.dumps(doc) for s in NAMES))
        site = P.site_doc(doc["property"], lambda n: False)
        q = next(x for x in site["places"] if x["id"] == i)
        self.assertEqual((q["taken"], q["owner"], q["price"]), (True, "Driver A", 60_000))
        hid = P.site_doc(doc["property"], lambda n: n == "Driver A")
        self.assertNotIn("Driver A", json.dumps(hid))
        self.assertTrue(next(x for x in hid["places"] if x["id"] == i)["taken"])
        self.assertEqual(P.site_doc(None, lambda n: False), {"on": False, "places": []})

    def test_state_is_plain_and_a_broken_line_is_skipped(self):
        w = World(cfg())
        w.buy(AA, HOUSE[0][0])
        s = w.result()["property"].s
        self.assertEqual(json.loads(json.dumps(s)), s)      # a checkpoint can hold it
        self.assertEqual(pickle.loads(pickle.dumps(s)), s)
        n = w.result()["skipped"]
        w.add(w.t, type="prop_buy", sid=BB, prop="H9", price=-5, place={"k": "house"})
        r = w.result()
        self.assertEqual((r["skipped"], r["shared_errors"], len(r["property"].s["own"])), (n + 1, 0, 1))

    def test_the_app_lists_the_own_places_in_the_gps(self):
        import types
        import evo_rp_app as R
        q = {"id": "H1_2", "k": "house", "n": "Burgweg, plot 1", "v": "Dorf", "x": 1, "z": 2}
        for prop, want in (({"mine": [q], "hq": dict(q, k="hq")}, ["home", "crew base"]), ({"mine": [q, 5, {"k": "fuel"}], "hq": None}, ["home"]),
                           (None, []), ({"mine": "x"}, [])):
            core = types.SimpleNamespace(mine={}, going=[], ch_points=[], soc=None, team=types.SimpleNamespace(on_me=lambda *a: None))
            R.RPCore._me62(core, {"known": True, "private": {"property": prop}, "features": {}})
            self.assertEqual([x["type"] for x in core.my_places], want)

    def test_spanish(self):
        import evo_i18n as I
        import evo_i18n_es
        table = {"exact": dict(evo_i18n_es.TABLE["exact"]), "templates": dict(evo_i18n_es.TABLE["templates"])}
        for en, es in P.ES.items():
            table["templates" if "{" in en else "exact"][en] = es
        I.load(table)
        old, I.LANG = I.LANG, "es"
        try:
            for en, es in (("bought the fuel station: Fuel station, Breidscheid", "compraste gasolinera"),
                           ("this place has an owner already", "este lugar ya tiene dueño"),
                           ("you do not have enough money: €60,000", "no te alcanza el dinero: 60.000 €"),
                           ("weekly upkeep of the house: Burgstraße, plot 1, Nürburg", "gastos semanales de casa")):
                self.assertTrue(I.tr(en).startswith(es), I.tr(en))
        finally:
            I.LANG = old
            I.load(evo_i18n_es.TABLE)


class Review(Base):
    """2026-12-22 review: odd config, a fault in the book, a wrong clock, a headquarters with a new Founder."""
    def test_a_wrong_changes_value_is_no_pause(self):
        for v in (5, True, "x", {"from": 1}, [None, 3, {"from": 7}]):
            c = cfg()
            c["property"]["changes"] = v
            c["condition"] = {"enabled": True, "start": START, "changes": v}
            self.assertEqual(len(P.rows(c)), 1)
            self.assertTrue(P.condition_on(c, T0))

    def test_a_fault_never_takes_the_exports_down(self):
        w = World(cfg())
        w.buy(AA, HOUSE[0][0], show=True)
        r = w.result()
        r["property"].public = r["property"].private = lambda *a: 1 / 0
        with redirect_stdout(io.StringIO()):
            self.assertNotIn("property", E.export_doc(r, w.c))
        me = E.private_doc(r, w.c)["players"][E.private_key(AA)]
        self.assertNotIn("property", me)
        self.assertEqual(me["money"], 940_000)

    def test_a_clock_from_the_future_bills_nothing(self):
        w = World(cfg())
        w.buy(AA, HOUSE[0][0])
        w.add(w.t + 1, type="admin_money", sid=BB, money=1)
        w.entries[-1]["t"] = w.t + 5000 * DAY
        self.assertEqual(w.money(AA, w.t + 60), 940_000)
        self.assertEqual(w.result(w.t + 60)["property"].s["next"], E._epoch("2026-12-23 00:00:00"))

    def test_a_new_founder_sells_and_the_buyer_gets_the_money(self):
        w = World(cfg())
        cid = w.crew(AA, BB, CC)
        w.buy(AA, HQ[0])
        self.assertNotIn("payer", w.me(AA)["property"]["hq"])
        w.act(AA, "crew_leave", crew=cid)
        boss = next(s for s in (BB, CC) if w.me(s)["property"]["hq"]["run"])
        self.assertEqual(w.me(boss)["property"]["hq"]["payer"], "Driver A")
        a, b = w.money(AA), w.money(boss)
        self.assertIn("back to Driver A, who bought it", w.act(boss, "prop_sell", prop=HQ[0]))
        self.assertEqual((w.money(AA) - a, w.money(boss) - b), (150_000, 0))


if __name__ == "__main__":
    unittest.main()
