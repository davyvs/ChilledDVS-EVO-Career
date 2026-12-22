"""EVO app 6.2 core (2026-12-20, Builder B7, INTEGRATION_62 5.3): a test for each 6.2 part of evo_drift.py's core.

* the version (APP_VERSION 6.2, the user agent follows), the action labels (= evo_actions), the CARS texts (= evo_cars);
* menu_data's 6.2 normalizers: every features.* key (this app's job, REVIEW_62 #24), the rent fields, day passes
  (<= 20), car_names (<= 300), texts (<= 200 each), car_stats, finishes, plates, me.car; evo_menu2.normalize after them;
* the confirm boxes: rent, buy with today's day pass taken off, sell, starter, fit and remove a fake plate (with the
  sponsor sentence, REVIEW_62 #30), release from the impound; evo_menu2.confirm_for first, junk from it never shown;
* F7 > Settings (4.3): the five switches, 6.0/6.1's roleplay_off, what is saved, when the app restarts;
* the menu wiring: evo_menu2 missing or broken = the 6.1 sections and pages; its sections, labels and screens;
  "You & story" when the rail cannot hold 7 sections;
* My cars and the dealer at 1280x720 (hidden Tk): This car, Rent, day passes, finishes, fake plates, the impound;
* the drift shadow post (P2 step B): signed in, Share my drive on, while the site serves the drift rules, 5 s to
  10 min, 120 a day, with the app's own position; never raises;
* parity: with no 6.2 data, menu_data's 6.1 keys, the 6.1 confirm boxes and the sections are 6.1's (stage/evo_drift.py).

No network (urlopen is blocked), no game, nothing of this PC's app folder (EVO_APP_HOME and every file of the app point
into a temporary folder), no window on screen. Run from the stage62 folder:
    python -m unittest test_app62_core -q
"""
import contextlib
import copy
import importlib.util
import inspect
import io
import json
import os
import sys
import tempfile
import types
import unittest
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_TMP = tempfile.TemporaryDirectory(prefix="evo62_b7_core_")
os.environ["EVO_APP_HOME"] = os.path.join(_TMP.name, "EVO-App")      # before the import: never the real app folder
import evo_drift as ed  # noqa: E402
import evo_actions  # noqa: E402
import evo_cars  # noqa: E402

STAGE61 = os.path.join(os.path.dirname(HERE), "stage", "evo_drift.py")     # the frozen 6.1 app (read only)
FIX = os.path.join(HERE, "fixtures62")
RELAY = "https://chilleddvs.com/webhook/drift"
TOKEN = "a1b2c3d4" * 8                       # made up: 64 characters like a real one
NOW = 1798488131.0                           # 2026-12-28 21:42 CET: after rent.start, inside the Supra's day pass
START_T = 1798398000                         # rent.start of the fixtures (2026-12-27 20:00 CET)
_real_urlopen = urllib.request.urlopen
_HOME, _TK = {}, []


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


CARS_ME, CARS_SHOP = fixture("cars_me.json"), fixture("cars_shop.json")
POL_ME, POL_SHOP = fixture("police2_me.json"), fixture("police2_shop.json")


def _no_network(*a, **kw):
    raise AssertionError("a test tried to use the real network")


def setUpModule():
    urllib.request.urlopen = _no_network
    root = _TMP.name
    home = _HOME["home"] = os.path.join(root, "EVO-App")
    _HOME["patches"] = [mock.patch.object(ed, "APP_HOME", home),
                        mock.patch.object(ed, "CONFIG", os.path.join(root, "config.json")),
                        mock.patch.object(ed, "SIGNIN_FILE", os.path.join(home, "signin.json")),
                        mock.patch.object(ed, "CONFIG_TOKEN_OFF", os.path.join(home, "config_token_off.json")),
                        mock.patch.object(ed, "MENU_SETTINGS", os.path.join(home, "menu_settings.json")),
                        mock.patch.object(ed, "OLD_MENU_SETTINGS", os.path.join(root, "next_to_the_exe", "menu_settings.json")),
                        mock.patch.object(ed, "RP_OUTBOX_FILE", None),
                        mock.patch.object(ed, "builtin_cfg", lambda: {"relay_url": RELAY, "relay_secret": "S3CRET-test"})]
    for p in _HOME["patches"]:
        p.start()


def tearDownModule():
    urllib.request.urlopen = _real_urlopen
    while _TK:
        _TK.pop().destroy()
    for p in reversed(_HOME.pop("patches", [])):
        p.stop()


_ED61 = {}


def ed61():
    """The frozen 6.1 app (stage/evo_drift.py) as a module of its own; nothing is written next to it."""
    if "m" not in _ED61:
        spec = importlib.util.spec_from_file_location("evo_drift61_b7", STAGE61)
        mod = importlib.util.module_from_spec(spec)
        old, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = old
        _ED61["m"] = mod
    return _ED61["m"]


def tk_root():
    if not _TK:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        _TK.append(root)
    return _TK[0]


def hidden():
    """No Tk window on screen and no focus taken from whatever has it."""
    import tkinter
    stack = contextlib.ExitStack()
    for p in (mock.patch.object(tkinter.Wm, "deiconify", lambda self: None),
              mock.patch.object(ed.HudBar, "_click_through", lambda self: None),
              mock.patch.object(ed, "_click_through", lambda win, alpha=235: None),
              mock.patch.object(ed, "take_focus", lambda hwnd: 0),
              mock.patch.object(ed, "give_focus", lambda prev: None)):
        stack.enter_context(p)
    return stack


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class HomeTest(unittest.TestCase):
    """Every test starts with an empty app folder and no config.json."""

    def setUp(self):
        for p in (ed.CONFIG, ed.OLD_MENU_SETTINGS):
            if os.path.exists(p):
                os.remove(p)
        home = _HOME["home"]
        if os.path.isdir(home):
            for n in os.listdir(home):
                os.remove(os.path.join(home, n))


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


class StatusNet:
    """MenuNet's face for the pages: a fixed status, signed or not, the /me answer."""

    def __init__(self, status="ok", signed=True, me=None):
        self.status, self.signed, self.me, self.sent = status, signed, me, []
        self.version, self.why_off, self.error = 1, "", ""

    def want(self, on):
        pass

    def act(self, *a, **kw):
        return "0" * 16

    def snapshot(self):
        return {"version": self.version, "status": self.status, "error": self.error, "me": self.me, "me_at": 0.0,
                "actions": "on" if self.me else "unknown", "signed": self.signed, "sent": []}

    def pop_events(self):
        return []


class CareerStub:
    def __init__(self):
        self.net = self

    def snapshot(self):
        return (1, card(), 0.0, "ok", "")


def card():
    return ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", [])


def menu_cfg(**kw):
    c = ed.menu_defaults(ed.career_defaults({"driver_name": "Chilled DVS", "relay_url": RELAY, "relay_secret": "x"}))
    c.update(kw)
    return c


def make_mode(net=None, clock=None, ui=None, menu2=False, **cfg):
    """menu2=False: no evo_menu2 (each test says which one it uses); None: the app imports it."""
    return ed.MenuMode(menu_cfg(**cfg), CareerStub(), net=net or StatusNet(), hotkey=ed._NoHotkey(), ui=ui,
                       clock=clock or Clock(), menu2=menu2)


def me62(rent=True, passes=True, police=True, plates=None, money=None):
    """The demo's /me answer with the 6.2 blocks of the B2 fixtures: features.rent (start 2026-12-27 20:00), the
    shop's rent prices, rent_rules, car_names and texts, the Supra's day pass, car_stats, garage price + finishes,
    shop.police2 and (plates=) one of police2_me.json's plates blocks."""
    me = copy.deepcopy(ed._demo_private())
    pv, shop = me["private"], me["private"]["shop"]
    prices = CARS_SHOP["pass_prices"]
    shop["classes"] = [dict(c, rent=prices[c["id"]]) for c in shop["classes"]]
    shop["cars"] = [dict(c, rent=prices[c["class"]]) for c in shop["cars"]]
    doc = CARS_SHOP["shop_doc_rent"]
    shop["rent_rules"], shop["car_names"], shop["texts"] = copy.deepcopy(doc["rent_rules"]), dict(doc["car_names"]), dict(doc["texts"])
    if police:
        shop["police2"] = dict(POL_SHOP["shop_doc_police2"])
    if rent:
        me["features"]["rent"] = dict(CARS_ME["features_rent"])
    pv["rent"] = copy.deepcopy(CARS_ME["me"]["rent"]) if passes else {"passes": []}
    pv["car_stats"] = copy.deepcopy(CARS_ME["me"]["car_stats"])
    price = {c["id"]: c["price"] for c in shop["cars"]}
    for g in pv["garage"]:
        g["price"], g["finishes"] = price.get(g["id"], 0), 3
    if plates:
        pv["plates"] = copy.deepcopy(POL_ME[plates])
    if money is not None:
        pv["money"] = money
    return me


def data(me=None, now=NOW, menu2=None):
    return ed.menu_data(card(), me62() if me is None else me, now, token=True, menu2=menu2)


def car_named(d, cid):
    return next(c for c in d["cars"] if c["id"] == cid)


def texts_of(name):
    return evo_cars.RENT_TEXTS[name]


# ------------------------------------------------------------------------------------------------ version, labels, texts
class VersionTest(unittest.TestCase):
    def test_the_app_is_6_2_and_the_user_agent_says_so(self):
        self.assertEqual(ed.APP_VERSION, "7.0.0")
        self.assertIn("/7.0.0 ", ed.UA)

    def test_the_action_labels_are_the_engines_and_6_1_keeps_its_own(self):
        self.assertEqual(ed.ACTION_LABELS, evo_actions.ACTIONS)
        for kind in ("rent_car", "fake_plate", "impound_release", "prog_show"):
            self.assertIn(kind, ed.ACTION_LABELS)
        if os.path.exists(STAGE61):
            for kind, label in ed61().ACTION_LABELS.items():
                self.assertEqual(ed.ACTION_LABELS[kind], label, kind)

    def test_the_car_link_texts_are_the_engines(self):
        self.assertEqual(ed.RENT62_TEXTS, evo_cars.RENT_TEXTS)


# ------------------------------------------------------------------------------------------------ the normalizers
class FeaturesTest(unittest.TestCase):
    def test_without_6_2_features_everything_is_off(self):
        for me in (ed._demo_private(), None):
            d = ed.menu_data(card(), me, NOW, token=me is not None)
            f = d["features"]
            self.assertEqual(set(f), {"rent", "progress", "challenges", "police2", "crews"})
            self.assertEqual((f["rent"]["enabled"], f["rent"]["live"], f["rent"]["start_t"]), (False, False, None))
            self.assertFalse(any(f["progress"][k] for k in ("enabled", "realism", "scenes", "profile")))
            self.assertEqual(f["challenges"], {"enabled": False})
            self.assertEqual(f["police2"], {"enabled": False, "warning": False, "plates": False})
            self.assertEqual(f["crews"], {"enabled": me is not None})             # 6.1's crews (1.0) switch, as served
            self.assertFalse(d["rent"]["on"])
            self.assertEqual((d["rent"]["passes"], d["rent"]["today"]), ([], []))
            self.assertEqual(d["plates"], {"fake": None, "impounded": []})
            self.assertFalse(d["police2"]["on"])
            self.assertIsNone(d["drift62"])
            self.assertIsNone(d["rental_last"])
            self.assertFalse(ed.garage62(d))

    def test_the_car_link_is_live_from_its_start_for_the_app_versions_it_serves(self):
        me = me62()
        self.assertFalse(data(me, now=START_T - 1)["rent"]["on"])                # announced, not started
        self.assertTrue(data(me, now=START_T - 1)["rent"]["enabled"])
        d = data(me, now=START_T)
        self.assertTrue(d["rent"]["on"] and d["features"]["rent"]["live"])
        self.assertEqual((d["rent"]["start_t"], d["rent"]["start"], d["rent"]["pct"], d["rent"]["bonus_pct"]),
                         (START_T, "2026-12-27 20:00:00", 1, 5))
        me["features"]["rent"]["min_app"] = "9.9"                                 # the server wants a newer app
        self.assertFalse(data(me)["rent"]["on"])
        me["features"]["rent"] = {"enabled": "yes", "start_t": 1}                  # junk = off
        self.assertFalse(data(me)["rent"]["on"])
        me = me62()
        del me["features"]["rent"]["start_t"]                                     # the start from rent_rules
        self.assertEqual(data(me)["features"]["rent"]["start_t"], START_T)
        self.assertTrue(data(me)["rent"]["on"])

    def test_challenges_keep_only_the_switches_of_the_servers_block(self):
        me = me62()
        block = {"enabled": True, "personal": True, "crew": False, "bounty": "yes", "Bad Key": True, "ladder": {"x": 1},
                 "together": 5}
        block.update({f"p{i:02d}": True for i in range(20)})
        me["features"]["challenges"] = block
        ch = data(me)["features"]["challenges"]
        self.assertIs(ch["enabled"], True)
        self.assertEqual((ch["personal"], ch["crew"]), (True, False))
        for k in ("bounty", "Bad Key", "ladder", "together"):
            self.assertNotIn(k, ch)
        self.assertEqual(len(ch), 13)                                             # enabled + 12 switches at most
        me["features"]["challenges"] = {"enabled": 1}
        self.assertEqual(data(me)["features"]["challenges"], {"enabled": False})

    def test_police2_from_the_features_or_the_shops_block(self):
        d = data(me62())                                                          # shop.police2: warning + plates
        self.assertEqual(d["features"]["police2"], {"enabled": True, "warning": True, "plates": True})
        self.assertEqual(d["police2"], {"on": True, "warning": True, "price": 2500, "release_pct": 20, "release_min": 500,
                                        "fine": 1200, "points": 2})
        me = me62()
        me["features"]["police2"] = {"enabled": False}                            # the server says off: off
        self.assertEqual(data(me)["features"]["police2"], {"enabled": False, "warning": False, "plates": False})
        me["features"]["police2"] = {"plates": False}
        self.assertEqual(data(me)["features"]["police2"], {"enabled": True, "warning": True, "plates": False})
        self.assertFalse(data(me)["police2"]["on"])
        self.assertFalse(data(me62(police=False))["features"]["police2"]["enabled"])
        me = me62()
        me["private"]["shop"]["police2"] = {"warning": True, "plates": True, "price": "a lot", "release_pct": -3}
        pol = data(me)["police2"]
        self.assertEqual((pol["price"], pol["release_pct"]), (2500, 20))           # junk numbers: the defaults

    def test_progress_parts_need_progress_on(self):
        me = me62()
        me["features"]["progress"] = {"enabled": False, "realism": True, "scenes": True, "profile": True}
        p = data(me)["features"]["progress"]
        self.assertFalse(any(p[k] for k in ("enabled", "realism", "scenes", "profile")))
        me["features"]["progress"] = {"enabled": True, "realism": True, "scenes": {"enabled": True}, "profile": "on",
                                      "start_t": START_T}
        self.assertEqual(data(me)["features"]["progress"],
                         {"enabled": True, "realism": True, "scenes": True, "profile": False, "start_t": START_T})

    def test_the_drift_rules_only_with_scenes_on_and_served(self):
        me = me62()
        me["private"]["shop"]["progress_rules"] = {"drift": {"shadow": True, "min_secs": 5, "max_secs": 600,
                                                             "max_runs_per_day": 120}}
        self.assertIsNone(data(me)["drift62"])                                    # progress off
        me["features"]["progress"] = {"enabled": True, "scenes": True}
        self.assertEqual(data(me)["drift62"], {"shadow": True, "min_secs": 5, "max_secs": 600, "max_runs_per_day": 120})
        me["private"]["shop"]["progress_rules"]["drift"] = {"min_secs": "x", "max_runs_per_day": 10 ** 9}
        self.assertEqual(data(me)["drift62"], {"shadow": True, "min_secs": 5, "max_secs": 600, "max_runs_per_day": 120})
        del me["private"]["shop"]["progress_rules"]
        self.assertIsNone(data(me)["drift62"])                                    # step A: no drift rules served

    def test_evo_menu2_normalizes_after_the_features_and_never_breaks_the_menu(self):
        seen = {}

        def normalize(raw, out):
            seen["features"], seen["raw"] = copy.deepcopy(out["features"]), raw
            out["challenges"] = {"from": "menu2"}
        me = me62()
        d = data(me, menu2=types.SimpleNamespace(normalize=normalize))
        self.assertTrue(seen["features"]["rent"]["live"])                         # the features are this app's
        self.assertIs(seen["raw"], me)
        self.assertEqual(d["challenges"], {"from": "menu2"})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            d2 = data(me, menu2=types.SimpleNamespace(normalize=lambda raw, out: 1 / 0))
        self.assertIn("[menu] 6.2 data", out.getvalue())
        self.assertEqual((d2["money"], d2["rent"]["on"]), (d["money"], True))
        called = []
        ed.menu_data(card(), None, NOW, menu2=types.SimpleNamespace(normalize=lambda raw, out: called.append(1)))
        self.assertEqual(called, [])                                              # signed out: nothing private


def drop_needs(new, old):
    """new without the "needs" keys that old does not have (6.2.1: medal rows say how many drivers a route needs)."""
    if isinstance(new, dict) and isinstance(old, dict):
        return {k: drop_needs(v, old.get(k)) for k, v in new.items() if not (k == "needs" and k not in old)}
    if isinstance(new, list) and isinstance(old, list) and len(new) == len(old):
        return [drop_needs(a, b) for a, b in zip(new, old)]
    return new


class CapsTest(unittest.TestCase):
    def test_at_most_20_day_passes_and_only_car_ids(self):
        me = me62()
        rows = [{"car": f"ks_car_{i}", "name": f"Car {i}", "cls": "street", "price": 50, "day": "2026-12-28",
                 "until": NOW + 100} for i in range(30)]
        rows[0]["car"] = "../etc/passwd"
        rows[1]["until"] = NOW - 1                                                # yesterday's pass
        me["private"]["rent"]["passes"] = rows
        r = data(me)["rent"]
        self.assertEqual(len(r["passes"]), 19)                                    # 20 looked at, the junk one dropped
        self.assertNotIn("ks_car_1", r["today"])
        self.assertEqual(len(r["today"]), 18)
        me["private"]["rent"] = {"passes": "x"}
        self.assertEqual(data(me)["rent"]["passes"], [])

    def test_at_most_300_car_names_and_only_dealer_ids(self):
        me = me62()
        names = {"bad": "Not An Id", "": "ks_x", "x" * 61: "ks_y"}
        names.update({f"name{i}": f"ks_car_{i}" for i in range(400)})
        me["private"]["shop"]["car_names"] = names
        cn = data(me)["car_names"]
        self.assertEqual(len(cn), 300)
        self.assertNotIn("bad", cn)
        self.assertEqual(data(me62())["car_names"], CARS_SHOP["shop_doc_rent"]["car_names"])

    def test_texts_at_most_200_characters_and_the_built_in_ones_stay(self):
        me = me62()
        me["private"]["shop"]["texts"] = {"rent_note": "x" * 201, "garage_note": "Short note.",
                                          "dealer_line": "€{price}\x07 rent €{rent}", "Bad-Key": "y", "row_pass": 5}
        t = data(me)["texts"]
        self.assertEqual(t["rent_note"], texts_of("rent_note"))
        self.assertEqual(t["garage_note"], "Short note.")
        self.assertEqual(t["dealer_line"], "€{price}  rent €{rent}")
        self.assertNotIn("Bad-Key", t)
        self.assertEqual(t["row_pass"], texts_of("row_pass"))
        self.assertEqual(ed.say62({"garage_count": "{nope} cars"}, "garage_count", n=3), "3 car(s) in your garage")
        self.assertEqual(ed.say62(None, "no_such_text"), "")

    def test_car_stats_finishes_and_junk(self):
        d = data(me62())
        cs = d["car_stats"]
        self.assertEqual((cs["driven"], cs["rent_days"], cs["classes"]), (4, 2, ["race", "sports", "street"]))
        self.assertEqual(cs["last"], {"car": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV", "cls": "sports",
                                      "state": "rented", "at": 1798488131})
        self.assertEqual([(g["price"], g["finishes"]) for g in d["garage"]], [(5000, 3), (5000, 3), (15000, 3)])
        me = me62()
        me["private"]["car_stats"] = {"driven": -1, "classes": "x", "last": {"state": "stolen", "at": True}}
        me["private"]["garage"][0]["finishes"] = "many"
        d = data(me)
        self.assertEqual((d["car_stats"]["driven"], d["car_stats"]["classes"]), (0, []))
        self.assertEqual((d["car_stats"]["last"]["state"], d["car_stats"]["last"]["at"]), ("", None))
        self.assertIsNone(d["garage"][0]["finishes"])
        d = ed.menu_data(card(), ed._demo_private(), NOW, token=True)            # a 6.1 server: no finishes
        self.assertTrue(all(g["finishes"] is None and g["price"] == 0 for g in d["garage"]))

    def test_plates_fake_and_impounded(self):
        d = data(me62(plates="me_plates_fitted"))
        self.assertEqual(d["plates"]["fake"], {"car": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV",
                                               "since": "2027-01-10 20:30:00"})
        me = me62(plates="me_plates_after_catch")
        self.assertEqual(data(me)["plates"], {"fake": None, "impounded": [
            {"car": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV", "at": "2027-01-10 21:05:00", "fee": 3000}]})
        row = me["private"]["plates"]["impounded"][0]
        me["private"]["plates"]["impounded"] = [{"car": "BAD ID"}] + [dict(row, car=f"ks_c{i}") for i in range(25)]
        self.assertEqual(len(data(me)["plates"]["impounded"]), 19)               # 20 looked at, the junk one dropped
        me["private"]["plates"] = {"fake": {"car": 5}, "impounded": "x"}
        self.assertEqual(data(me)["plates"], {"fake": None, "impounded": []})

    def test_me_car_of_the_position_answer(self):
        for name, v in CARS_ME["me_car"].items():
            car = ed.norm_me_car(v)
            self.assertEqual((car["state"], car["name"], car["rent"], car["price"], car["starter_free"]),
                             (v["state"], v["name"], v["rent"], v["price"], v["starter_free"]), name)
        self.assertIsNone(ed.norm_me_car({"state": "off", "name": "x"}))
        self.assertIsNone(ed.norm_me_car({"state": "own"}))                       # no name
        self.assertIsNone(ed.norm_me_car("car"))
        self.assertEqual(ed.norm_me_car({"state": "unknown", "name": ""})["name"], "")
        car = ed.norm_me_car({"state": "borrowed", "name": "N" * 100, "id": "../x", "rent": True, "price": -5,
                              "until": float("nan")})
        self.assertLessEqual(len(car["name"]), 60)
        self.assertEqual((car["id"], car["rent"], car["price"], car["until"]), (None, None, None, None))

    def test_the_newest_rental_row_for_the_day_pass_flash(self):
        me = me62()
        me["private"]["history"].insert(0, {"at": "2026-12-28 21:40:00", "what": "day pass: Toyota Supra MKIV (until midnight)",
                                            "route": "Rental", "money": -150, "xp": 0})
        self.assertEqual(data(me)["rental_last"], {"at": "2026-12-28 21:40:00", "name": "Toyota Supra MKIV", "money": -150})
        self.assertIsNone(data(me62())["rental_last"])

    def test_with_no_6_2_data_the_6_1_keys_are_6_1s(self):
        if not os.path.exists(STAGE61):
            self.skipTest("stage/evo_drift.py (6.1) not here")
        old = ed61()
        me = ed._demo_private()
        d61 = old.menu_data(old._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", []), copy.deepcopy(me), NOW, token=True)
        d62 = ed.menu_data(card(), copy.deepcopy(me), NOW, token=True)
        self.assertFalse(d62["rent"]["on"] or d62["police2"]["on"] or ed.garage62(d62))    # a 6.1 answer: 6.2 is off
        for k, v in d61.items():
            if k in ("garage", "classes", "cars"):                                # 6.2 adds keys to these rows only
                self.assertEqual(len(d62[k]), len(v), k)
                self.assertEqual([{kk: r[kk] for kk in r0} for r, r0 in zip(d62[k], v)], v, k)
            else:
                self.assertEqual(drop_needs(d62[k], v), v, k)        # 6.2.1 adds "needs" to medal rows only


# ------------------------------------------------------------------------------------------------ the confirm boxes
class ConfirmTest(unittest.TestCase):
    def test_rent_for_today(self):
        d = data(me62())
        box = ed.confirm_for("rent_car", {"car": "ks_porsche_992_gt3_rs"}, d)
        name = car_named(d, "ks_porsche_992_gt3_rs")["name"]
        self.assertEqual(box["title"], f"Rent the {name} for today")
        self.assertEqual([r[0] for r in box["rows"]], ["Price", "Wallet now", "Wallet after", "Valid"])
        self.assertEqual((box["rows"][0], box["rows"][1], box["rows"][3]),
                         (("Price", "€400"), ("Wallet now", "€12,450"), ("Valid", "until midnight")))
        self.assertEqual(box["note"], texts_of("rent_note").format(pct=5, name=name))
        self.assertEqual((box["ok"], box["bad"]), ("Rent · €400", False))

    def test_buy_takes_todays_day_pass_off(self):
        d = data(me62(money=20000))
        box = ed.confirm_for("buy_car", {"car": "ks_toyota_supra_mkiv"}, d)
        self.assertIn(("Day pass taken off", "−€150"), box["rows"])
        self.assertEqual(box["ok"], "Buy · €14,850")
        self.assertTrue(box["note"].startswith(texts_of("buy_note").format(sell_back=60, back="€8,910")), box["note"])
        self.assertTrue(box["note"].endswith("Today's day pass (€150) is taken off the price."))
        other = ed.confirm_for("buy_car", {"car": "ks_bmw_m3_e46_csl"}, d)       # no pass for it: the full price
        self.assertEqual(other["ok"], "Buy · €15,000")
        self.assertFalse(any(r[0] == "Day pass taken off" for r in other["rows"]))
        late = data(me62(money=20000), now=1798498800 + 5)                        # the pass ran out at midnight
        self.assertEqual(ed.confirm_for("buy_car", {"car": "ks_toyota_supra_mkiv"}, late)["ok"], "Buy · €15,000")

    def test_sell_and_starter_say_what_the_car_link_means(self):
        d = data(me62())
        box = ed.confirm_for("sell_car", {"car": "ks_bmw_m2_coupe"}, d)
        self.assertEqual((box["note"], box["ok"], box["bad"]), (texts_of("sell_note").format(name="BMW M2 Coupe"),
                                                                "Sell · €9,000", True))
        box = ed.confirm_for("starter_car", {"car": "ks_honda_s2000_ap1"}, d)
        self.assertEqual((box["note"], box["ok"]), (texts_of("starter_note"), "Take it"))

    def test_with_the_car_link_off_every_6_1_box_is_6_1s(self):
        if not os.path.exists(STAGE61):
            self.skipTest("stage/evo_drift.py (6.1) not here")
        old = ed61()
        for me in (ed._demo_private(), me62(rent=False, police=False)):
            d61 = old.menu_data(old._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", []), copy.deepcopy(me), NOW,
                                token=True)
            d62 = ed.menu_data(card(), copy.deepcopy(me), NOW, token=True)
            for action in sorted(old.ACTION_LABELS):
                for params in ({"car": "ks_toyota_supra_mkiv"}, {"car": "ks_bmw_m2_coupe"}, {}):
                    def run(mod, d):
                        try:                                               # 6.2: no evo_menu2 box for these
                            return mod.confirm_for(action, dict(params), d, *((None,) if mod is ed else ()))
                        except Exception as e:                                     # the same failure in both
                            return type(e).__name__
                    self.assertEqual(run(ed, d62), run(old, d61), (action, params))

    def test_fit_and_remove_a_fake_plate(self):
        d = data(me62())
        box = ed.confirm_for("fake_plate", {"car": "ks_bmw_m2_coupe", "on": True}, d)
        self.assertEqual(box["title"], "Fit a fake plate to the BMW M2 Coupe?")
        self.assertEqual([r[0] for r in box["rows"]], ["Price", "Wallet now", "Wallet after"])
        self.assertEqual((box["rows"][0], box["ok"], box["bad"]), (("Price", "€2,500"), "Fit · €2,500", False))
        self.assertEqual(box["note"], ed.PLATE62_NOTE.format(fee="€3,000"))                # 20 % of 15,000
        self.assertIn("the release fee (€3,000)", box["note"])
        self.assertTrue(box["note"].endswith("An impounded car does not count for sponsor deals."))   # REVIEW_62 #30
        box = ed.confirm_for("fake_plate", {"car": "ks_bmw_m2_coupe", "on": False}, d)
        self.assertEqual((box["title"], box["rows"], box["note"], box["ok"], box["bad"]),
                         ("Remove the fake plate?", [("Car", "BMW M2 Coupe")], "It is destroyed. No refund.", "Remove", True))

    def test_release_from_the_impound_with_the_servers_fee(self):
        d = data(me62(plates="me_plates_after_catch"))
        box = ed.confirm_for("impound_release", {"car": "ks_toyota_supra_mkiv"}, d)
        self.assertEqual((box["title"], box["rows"][0], box["ok"]),
                         ("Release the Toyota Supra MKIV", ("Release fee", "€3,000"), "Release · €3,000"))
        self.assertEqual(box["note"], "Pay the impound fee and get the Toyota Supra MKIV back in your garage.")
        self.assertEqual(ed.release_fee(d, "ks_honda_s2000_ap1"), 1000)          # no fee served: 20 % of 5,000
        d["police2"]["release_min"] = 1500
        self.assertEqual(ed.release_fee(d, "ks_honda_s2000_ap1"), 1500)          # at least release_min

    def test_evo_menu2s_box_first_and_junk_from_it_never_shown(self):
        d = data(me62())
        params = {"car": "ks_porsche_992_gt3_rs"}
        mine = ed.confirm_for("rent_car", params, d)

        def boxes(action, p, dd):
            if action == "ch_enter":
                return {"title": "Enter the challenge", "rows": [("Stake", "€100"), ("bad",), "x"], "note": "n",
                        "ok": "Enter · €100", "extra": 1}
            return None
        m2 = types.SimpleNamespace(confirm_for=boxes)
        box = ed.confirm_for("ch_enter", {"ch": "abc"}, d, m2)
        self.assertEqual((box["title"], box["rows"], box["ok"], box["bad"], box["extra"]),
                         ("Enter the challenge", [("Stake", "€100")], "Enter · €100", False, 1))
        self.assertEqual(ed.confirm_for("rent_car", params, d, m2), mine)
        for junk in ({"title": "", "ok": "x"}, {"title": "t"}, "box", 5, {"title": 5, "ok": "x"}, {"title": "t", "ok": " "}):
            self.assertEqual(ed.confirm_for("rent_car", params, d, types.SimpleNamespace(confirm_for=lambda a, p, dd, j=junk: j)),
                             mine, junk)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ed.confirm_for("rent_car", params, d, types.SimpleNamespace(confirm_for=lambda a, p, dd: 1 / 0)), mine)
        self.assertIn("[menu] 6.2 confirm", out.getvalue())


# ------------------------------------------------------------------------------------------------ F7 > Settings (4.3)
class SettingsTest(HomeTest):
    def test_the_defaults_are_all_on(self):
        c = ed.settings62({}, {})
        self.assertEqual(c, {"share_drive": True, "roleplay_off": False, "realism_rules": True, "events": "all",
                             "crew_rings": True, "event_positions": True, "roleplay": True})
        self.assertEqual(ed.set62(c), {"share_drive": True, "realism_rules": True, "events": "all", "crew_rings": True,
                                       "event_positions": True})
        self.assertEqual(ed.set62({}), ed.set62(c))                               # tests and demos without cfg()

    def test_the_old_roleplay_off_is_share_and_rules_off(self):
        for c, saved in (({}, {"roleplay_off": True}), ({"roleplay_off": True}, {})):
            c = ed.settings62(dict(c), saved)
            st = ed.set62(c)
            self.assertEqual((st["share_drive"], st["realism_rules"], st["event_positions"], c["roleplay"], c["roleplay_off"]),
                             (False, False, False, False, True))
            self.assertEqual((st["events"], st["crew_rings"]), ("all", True))

    def test_a_6_2_choice_wins_and_rules_need_share(self):
        c = ed.settings62({}, {"roleplay_off": False, "share_drive": True, "realism_rules": False, "events": "mine",
                               "crew_rings": False, "event_positions": False})
        self.assertEqual(ed.set62(c), {"share_drive": True, "realism_rules": False, "events": "mine", "crew_rings": False,
                                       "event_positions": False})
        c = ed.settings62({}, {"roleplay_off": True, "share_drive": False})       # Share off picked in 6.2
        st = ed.set62(c)
        self.assertEqual((st["share_drive"], st["realism_rules"], c["realism_rules"]), (False, False, True))
        self.assertEqual((st["event_positions"], c["roleplay"]), (True, True))     # the event-only mode loads it

    def test_junk_is_the_default(self):
        c = ed.settings62({}, {"share_drive": "no", "events": "some", "crew_rings": 0, "realism_rules": None,
                               "event_positions": 1})
        self.assertEqual(ed.set62(c), ed.set62({}))

    def test_saved_with_the_old_key_for_older_apps_and_read_back_by_cfg(self):
        self.assertEqual(ed.save_setting62("share_drive", False), {"share_drive": False, "roleplay_off": True})
        self.assertEqual(read(ed.MENU_SETTINGS), {"share_drive": False, "roleplay_off": True})
        self.assertEqual(ed.save_setting62("events", "mine")["events"], "mine")
        self.assertIsNone(ed.save_setting62("events", "some"))
        self.assertIsNone(ed.save_setting62("bogus", True))
        self.assertEqual(read(ed.MENU_SETTINGS), {"share_drive": False, "roleplay_off": True, "events": "mine"})
        c = ed.cfg()
        self.assertEqual((c["share_drive"], c["roleplay_off"], c["events"], c["event_positions"], c["roleplay"]),
                         (False, True, "mine", True, True))
        write(ed.MENU_SETTINGS, {"roleplay_off": True})                           # a 6.1 player who had switched it off
        c = ed.cfg()
        self.assertEqual((c["share_drive"], c["realism_rules"], c["event_positions"], c["roleplay"]), (False, False, False, False))

    def test_6_1s_roleplay_switch_still_writes_only_its_key(self):
        write(ed.MENU_SETTINGS, {"share_drive": True, "realism_rules": False, "event_positions": True, "events": "mine"})
        make_mode().set_roleplay(False)
        self.assertEqual(read(ed.MENU_SETTINGS), {"roleplay_off": True, "events": "mine"})

    def test_the_switches_save_and_restart_only_when_the_module_has_to_load_or_unload(self):
        clock = Clock()
        mode = make_mode(clock=clock)
        ed.settings62(mode.c, {})                                                  # as cfg() leaves it: all on
        mode.set_setting62("share_drive", False)
        self.assertEqual(read(ed.MENU_SETTINGS), {"share_drive": False, "roleplay_off": True})
        self.assertEqual((mode.c["share_drive"], mode.c["roleplay_off"]), (False, True))
        self.assertIsNone(mode.restart_at)                    # event positions keep it loaded: it stops sharing itself
        mode.set_setting62("event_positions", False)
        self.assertEqual(mode.restart_at, clock.t + 1.0)
        self.assertEqual(mode.toast[:2], ("info", "Send my position at events I joined off: the app restarts"))
        mode.restart_at = None
        mode.set_setting62("events", "off")
        mode.set_setting62("events", "bogus")
        mode.set_setting62("crew_rings", "no")
        self.assertEqual(read(ed.MENU_SETTINGS)["events"], "off")
        self.assertNotIn("crew_rings", read(ed.MENU_SETTINGS))
        self.assertIsNone(mode.restart_at)
        with mock.patch.object(ed, "save_json", mock.Mock(side_effect=PermissionError(13, "denied"))):
            mode.set_setting62("crew_rings", False)
        self.assertEqual(mode.toast[:2], ("err", "Could not save the setting: it is back to before at the next start"))
        demo = make_mode(clock=clock)
        demo.demo = True
        os.remove(ed.MENU_SETTINGS)
        demo.set_setting62("share_drive", False)
        self.assertFalse(os.path.exists(ed.MENU_SETTINGS))
        self.assertEqual(demo.data()["settings"]["share_drive"], False)


# ------------------------------------------------------------------------------------------------ the menu wiring
def fake_menu2(sections=(), labels=None, owns=(), drawn=None, **more):
    def draw(ui, d, scr):
        drawn.append(scr)
        ui.paint.text(ui.CX + 20, ui.CY + 20, "DRAWN BY MENU2 " + scr, ui.TEXT, 14, "#ffffff")
    return types.SimpleNamespace(VERSION="6.2", sections=lambda d: list(sections), labels=lambda d: dict(labels or {}),
                                 owns=lambda scr, d: scr in owns, draw=draw, **more)


YOU = ("you", "You", "Y", "trophy", (("you:realism", "Realism", "realism"), ("you:scenes", "Scenes", "scenes"),
                                     ("you:profile", "Profile", "profile")))
RP_PAGES = types.SimpleNamespace(
    SECTIONS=(("driver", "Driver", "I", "person", (("rp_fuel", "Fuel", "rp_fuel"), ("rp_licence", "Licence", "rp_licence"),
                                                     ("rp_map", "Map driven", "rp_map"), ("rp_settings", "Settings", "settings"))),
              ("police", "Police", "P", "shield", (("rp_police", "Duty & wanted", "rp_police"),))),
    DRIVE_PAGES=(("rp_jobs", "Jobs", "rp_jobs"), ("rp_gps", "GPS", "rp_gps")))


class MenuWiringTest(HomeTest):
    def test_without_evo_menu2_the_6_1_sections_and_nothing_of_6_2(self):
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"evo_menu2": None}), contextlib.redirect_stdout(out):
            mode = make_mode(net=StatusNet("ok", me=me62()), menu2=None, drag_token=TOKEN, signed_via="steam")
            self.assertIsNone(mode.menu2())
            self.assertIs(ed.menu_sections(mode), ed.MENU_SECTIONS)
            self.assertIsNone(mode.owns62("contracts"))
            self.assertIsNone(mode.label62("contracts"))
            self.assertIsNone(mode.hud_next62())
            mode.menu2()
        self.assertEqual(out.getvalue().count("[menu] the 6.2 pages are off"), 1)  # said once

    def test_menu2_sections_go_before_story_and_its_labels_rename_pages(self):
        mode = make_mode(net=StatusNet("ok", me=me62()), menu2=fake_menu2([YOU], {"contracts": "Challenges"}),
                         drag_token=TOKEN, signed_via="steam")
        secs = ed.menu_sections(mode)
        self.assertEqual([s[0] for s in secs], ["drive", "vehicles", "you", "story", "plus"])
        self.assertEqual(secs[0][4][0][:2], ("contracts", "Challenges"))
        self.assertEqual(secs[2], YOU)
        self.assertEqual(mode.label62("contracts"), "Challenges")
        self.assertIsNone(mode.label62("garage"))
        self.assertEqual(ed.menu_sec_of("you", secs), "you")

    def test_you_goes_into_story_when_seven_sections_do_not_fit_the_rail(self):
        base = ed.menu_sections(types.SimpleNamespace(rp=RP_PAGES))             # roleplay on: 6 sections
        self.assertEqual(len(base), 6)
        d = data()
        secs = ed.menu_sections62(base, [YOU], {}, d)
        self.assertEqual([s[0] for s in secs], [s[0] for s in base])
        story = next(s for s in secs if s[0] == "story")
        self.assertEqual(story[1], "You & story")
        self.assertEqual(story[4][:3], YOU[4])
        self.assertEqual(story[4][3:], next(s for s in base if s[0] == "story")[4])
        self.assertTrue(ed.menu_rail_fits(secs, d))
        self.assertFalse(ed.menu_rail_fits(tuple(base[:3]) + (YOU,) + tuple(base[3:]), d))
        self.assertEqual(ed.menu_sec_of("you", secs), "story")

    def test_junk_from_menu2_is_the_6_1_menu(self):
        junk = [("Bad Id", "X", "X", "x", (("contracts", "C", "c"),)), ("you", "You", "Y", "trophy", (("nowhere", "X", "x"),)),
                "x", ("story", "Story", "S", "book", (("chapters", "C", "c"),)), ("you", "You", "Y")]
        self.assertIs(ed.menu_sections62(ed.MENU_SECTIONS, junk, {"contracts": 5, 7: "x"}, {}), ed.MENU_SECTIONS)
        broken = types.SimpleNamespace(sections=lambda d: 1 / 0, labels=lambda d: 1 / 0, owns=lambda s, d: 1 / 0)
        mode = make_mode(net=StatusNet("ok", me=me62()), menu2=broken, drag_token=TOKEN, signed_via="steam")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIs(ed.menu_sections(mode), ed.MENU_SECTIONS)
            self.assertIsNone(mode.owns62("contracts"))
            self.assertIsNone(mode.label62("contracts"))

    def test_the_real_evo_menu2_with_6_1_data_keeps_the_6_1_menu(self):
        try:
            import evo_menu2  # noqa: F401
        except Exception as e:                                                    # B8's module: not ready is fine
            self.skipTest(f"evo_menu2 does not import: {e!r}")
        mode = make_mode(net=StatusNet("ok", me=ed._demo_private()), menu2=None, drag_token=TOKEN, signed_via="steam")
        self.assertIs(ed.menu_sections(mode), ed.MENU_SECTIONS)
        self.assertIsNone(mode.owns62("contracts"))

    def test_the_hooks_the_hud_and_the_roleplay_module_get(self):
        mode = make_mode(net=StatusNet("ok", me=me62()), drag_token=TOKEN, signed_via="steam")
        career = types.SimpleNamespace(medal=None, next62=None, rental=None)
        old = ed.TOASTS.settings
        self.addCleanup(setattr, ed.TOASTS, "settings", old)
        ed.wire_hud(None, None, career, mode, None)
        self.assertEqual((career.medal, career.next62, career.rental), (mode.hud_next, mode.hud_next62, mode.rental_last))
        self.assertIs(ed.TOASTS.settings, mode.c)
        rp = types.SimpleNamespace(app=None)
        with mock.patch.dict(sys.modules, {"evo_rp_app": types.SimpleNamespace(make=lambda *a: rp)}):
            self.assertIs(ed.make_rp({"roleplay": True}, None), rp)
        self.assertIs(rp.app, ed)                                                 # its toast(kind, text, key) is ours
        mine = types.SimpleNamespace(app="theirs")
        with mock.patch.dict(sys.modules, {"evo_rp_app": types.SimpleNamespace(make=lambda *a: mine)}):
            ed.make_rp({"roleplay": True}, None)
        self.assertEqual(mine.app, "theirs")
        q = ed.ToastQueue(clock=Clock())
        with mock.patch.object(ed, "TOASTS", q):
            self.assertTrue(ed.toast("money", "WARNING · 87 in a 70 · first flash: no fine this time", "p2:warn:1"))
        self.assertEqual(q.current(), ("money", "WARNING · 87 in a 70 · first flash: no fine this time"))

    def test_the_6_2_toasts_of_the_menu_data(self):
        clock = Clock()
        calls = []

        def toasts(old, new, now):
            calls.append((old is not None, now))
            return [("challenge", "Bounty claimed · +€250", "ch:abc:won"), "junk", ("x",)]
        net = StatusNet("ok", me=me62())
        mode = make_mode(net=net, clock=clock, menu2=fake_menu2(toasts=toasts), drag_token=TOKEN, signed_via="steam")
        q = ed.ToastQueue(clock=clock)
        core = types.SimpleNamespace(real={"full": False}, car=None, car_t=0, clock=clock, sample=None, live=False)
        mode.rp_mode = types.SimpleNamespace(core=core)
        with mock.patch.object(ed, "TOASTS", q):
            mode._toasts62(clock.t)                                               # the first data: the baseline
            self.assertEqual((calls, q.pending), ([], []))
            net.version += 1
            mode._toasts62(clock.t)
            self.assertEqual(calls, [(True, clock.t)])
            self.assertEqual([p[2:4] for p in q.pending], [("challenge", "Bounty claimed · +€250")])
            core.real = {"full": True}
            mode._toasts62(clock.t)
            mode._toasts62(clock.t)
            self.assertEqual([p[3] for p in q.pending].count("Today's realism bonus is complete"), 1)
            core.car, core.car_t = dict(CARS_ME["me_car"]["borrowed"]), clock.t
            mode._toasts62(clock.t)
            mode._toasts62(clock.t)
            borrowed = [p for p in q.pending if p[4] and p[4].startswith("car:borrowed:")]
            self.assertEqual(len(borrowed), 1)
            self.assertEqual(borrowed[0][3], texts_of("toast_borrowed").format(name=CARS_ME["me_car"]["borrowed"]["name"],
                                                                               rent="400", price="40,000"))


# ------------------------------------------------------------------------------------------------ the pages (hidden Tk)
def rp_with_car(car, t=NOW):
    core = types.SimpleNamespace(car=car, car_t=t, clock=Clock(), real=None, sample=None, live=False)
    return types.SimpleNamespace(core=core)


class PagesTest(HomeTest):
    def setUp(self):
        super().setUp()
        self.stack = hidden()
        self.addCleanup(self.stack.close)
        self.root = tk_root()

    def mode(self, me=None, menu2=False, net=None, screen=(1280, 720), **cfg):
        net = net or StatusNet("ok", me=me62() if me is None else me)
        mode = make_mode(net=net, ui=lambda m: ed.MenuUI(m, self.root, screen=screen), menu2=menu2,
                         drag_token=TOKEN, signed_via="steam", **cfg)
        self.addCleanup(mode.close)
        return mode

    def page(self, mode, target, before=None, boxes=None):
        mode.open_menu()
        mode.go(target)
        if before is not None:
            before(mode)
        mode._data_key = None
        mode.ui.render()
        ui = mode.ui
        cv, S = ui.cv, ui.S
        texts = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
        out = []
        for i in cv.find_all():                         # 1280x720, no scrolling: the page stays in its content area
            b = cv.bbox(i)
            if not b or b[0] < (ed.MENU_RAIL + 20) * S or b[1] < (ui.CY - 1) * S:
                continue                                                          # the rail and the header
            if b[2] > (ui.CX + ui.CW + 2) * S or b[3] > (ui.CY + 620 + 2) * S:
                out.append((cv.type(i), cv.itemcget(i, "text") if cv.type(i) == "text" else "", [round(v / S) for v in b]))
        self.assertEqual(out, [], target)
        self.assertFalse(any("could not be drawn" in t for t in texts), texts)
        if boxes is not None:                                                     # (text, [x0, y0, x1, y1] design px)
            boxes.extend((cv.itemcget(i, "text"), [round(v / S) for v in cv.bbox(i)]) for i in cv.find_all()
                         if cv.type(i) == "text" and cv.bbox(i))
        mode.close()
        return texts

    def joined(self, texts, full):
        """The lines of one wrapped text, found and whole (nothing cut with "…")."""
        self.assertIn(" ".join(full.split()), " ".join(" ".join(texts).split()))

    def test_my_cars_with_the_car_link(self):
        texts = self.page(self.mode(me62(money=20000)), "garage:cars")
        for want in ("THIS CAR", "No car linked yet", "RENTED", "until midnight", "day pass €150", "BUY · €14,850"):
            self.assertIn(want, texts)
        self.assertEqual(texts.count("3 finishes in it"), 3)
        self.assertEqual(texts.count("FIT FAKE PLATE · €2,500"), 3)
        self.joined(texts, texts_of("garage_note"))
        self.assertFalse(any(t.startswith("Your cars. Own, rent or borrow") for t in texts))

    def test_this_car_strip_offers_rent_and_buy_for_a_borrowed_car(self):
        mode = self.mode(me62(money=50000))
        car = {"name": "Porsche 911 GT3 RS (992)", "id": "ks_porsche_992_gt3_rs", "cls": "super", "state": "borrowed",
               "until": None, "rent": 400, "price": 40000, "starter_free": False, "pct": 5}
        mode.rp_mode = rp_with_car(car)
        texts = self.page(mode, "garage:cars")
        for want in ("Porsche 911 GT3 RS (992)", "BORROWED · STANDARD PAY", "RENT TODAY · €400", "BUY · €40,000"):
            self.assertIn(want, texts)
        mode.rp_mode = rp_with_car(car, t=NOW - ed.ME_CAR_FRESH_S - 1)            # an old answer: no car shown
        self.assertIn("No car linked yet", self.page(mode, "garage:cars"))
        mode.rp_mode = rp_with_car(dict(CARS_ME["me_car"]["own"], id="ks_bmw_m2_coupe", name="BMW M2 Coupe"))
        texts = self.page(mode, "garage:cars")
        self.assertIn("YOURS", texts)
        self.assertNotIn("RENT TODAY · €150", texts)

    def test_a_free_starter_offer_when_the_driver_has_none(self):
        me = me62()
        me["private"]["starter_claimed"] = False
        me["private"]["garage"] = [g for g in me["private"]["garage"] if not g.get("starter")]
        mode = self.mode(me)
        mode.rp_mode = rp_with_car({"name": "Honda S2000 AP1", "id": "ks_honda_s2000_ap1", "cls": "street", "state": "borrowed",
                                    "rent": 50, "price": 5000, "starter_free": True})
        texts = self.page(mode, "garage:cars")
        self.assertIn("TAKE IT FREE", texts)
        self.assertNotIn("RENT TODAY · €50", texts)

    def test_one_fake_plate_at_a_time(self):
        me = me62()
        me["private"]["plates"] = {"fake": {"car": "ks_bmw_m2_coupe", "name": "BMW M2 Coupe", "since": "2027-01-10 20:30:00"},
                                   "impounded": []}
        texts = self.page(self.mode(me), "garage:cars")
        self.assertIn("3 finishes in it · fake plate fitted", texts)
        self.assertEqual(texts.count("REMOVE FAKE PLATE"), 1)
        self.assertNotIn("FIT FAKE PLATE · €2,500", texts)

    def test_an_impounded_car_with_its_release_button(self):
        texts = self.page(self.mode(me62(plates="me_plates_after_catch", passes=False)), "garage:cars")
        for want in ("Toyota Supra MKIV", "IN THE IMPOUND", "since 2027-01-10 21:05", "RELEASE · €3,000"):
            self.assertIn(want, texts)

    def test_police2_without_the_car_link_keeps_the_6_1_note(self):
        texts = self.page(self.mode(me62(rent=False)), "garage:cars")
        self.assertNotIn("THIS CAR", texts)
        self.assertEqual(texts.count("FIT FAKE PLATE · €2,500"), 3)
        self.assertNotIn("3 finishes in it", texts)
        self.assertTrue(any(t.startswith("Your cars. Own, rent or borrow") for t in texts))

    def test_without_6_2_data_my_cars_and_the_dealer_are_6_1s(self):
        for target in ("garage:cars", "garage:dealer"):
            texts = self.page(self.mode(ed._demo_private()), target)
            self.assertNotIn("THIS CAR", texts)
            self.assertFalse(any(t in ("RENT", "RENTED", "IN THE IMPOUND") or t.startswith(("RENT TODAY", "FIT FAKE", "day pass"))
                                 for t in texts), texts)

    def test_the_dealer_with_rent(self):
        def sports(mode):
            mode.nav.sel["dclass"] = "sports"
        mode = self.mode(me62(money=20000))
        texts = self.page(mode, "garage:dealer", sports)
        d = mode.data()
        line = texts_of("dealer_line").format(price="15,000", rent="150")
        self.assertIn(line, texts)
        self.assertIn("RENTED", texts)                                            # the Supra's day pass
        unowned = [c for c in d["cars"] if c["class"] == "sports" and c["id"] not in {g["id"] for g in d["garage"]}]
        self.assertEqual(texts.count("RENT"), len(unowned) - 1)                   # every other one can be rented
        self.joined(texts, texts_of("dealer_foot").format(sell_back=60, starter_class=d["starter_class"]))

    def test_an_impounded_model_says_in_the_impound_instead_of_buy(self):
        def sports(mode):
            mode.nav.sel["dclass"] = "sports"
        mode = self.mode(me62(plates="me_plates_after_catch", passes=False, money=50000))
        texts = self.page(mode, "garage:dealer", sports)
        self.assertIn("IN THE IMPOUND", texts)
        d = mode.data()
        owned = {g["id"] for g in d["garage"]}
        lst = [c for c in d["cars"] if c["class"] == "sports"][:8]
        self.assertEqual(texts.count("BUY"), len([c for c in lst if c["id"] not in owned]) - 1)

    def test_settings_your_drive(self):
        mode = self.mode(me62())
        seen = []
        texts = self.page(mode, "settings", boxes=seen)
        for want in ("YOUR DRIVE", "Share my drive", "Realism rules", "Events and challenges", "Crewmate rings",
                     "Send my position at events I joined", "ALL", "MINE", "OFF"):
            self.assertIn(want, texts)
        self.joined(texts, ed.SET62_RULES_OFF)
        self.assertNotIn("Roleplay", texts)
        left = mode.ui.CX + (mode.ui.CW - 12) / 2            # the left card; the right one (LOOK) is 6.1's, unchanged
        self.assertEqual([t for t, b in seen if b[2] <= left and t.endswith("…") and t != "Signing in…"], [])
        self.assertTrue(any(t == "YOUR DRIVE" and b[2] <= left for t, b in seen))
        mode.c.update(share_drive=False, roleplay_off=True)
        texts = self.page(mode, "settings")
        self.joined(texts, texts_of("settings_rp_off"))

    def test_without_evo_menu2_the_6_1_pages(self):
        with mock.patch.dict(sys.modules, {"evo_menu2": None}), contextlib.redirect_stdout(io.StringIO()):
            mode = self.mode(me62(), menu2=None)
            texts = self.page(mode, "contracts")
        self.assertNotIn("Challenges", texts)
        self.assertFalse(any(t.startswith("DRAWN BY MENU2") for t in texts))

    def test_menu2_draws_the_screens_it_owns(self):
        drawn = []
        mode = self.mode(me62(), menu2=fake_menu2([YOU], {"contracts": "Challenges"}, ("contracts", "you:scenes"), drawn))
        texts = self.page(mode, "contracts")
        self.assertIn("DRAWN BY MENU2 contracts", texts)
        self.assertTrue(any("Challenges" in t or "CHALLENGES" in t for t in texts), texts)
        texts = self.page(mode, "you:scenes")
        self.assertIn("DRAWN BY MENU2 you:scenes", texts)
        texts = self.page(mode, "garage:cars")
        self.assertFalse(any(t.startswith("DRAWN BY MENU2") for t in texts))
        self.assertEqual(sorted(set(drawn)), ["contracts", "you:scenes"])           # never asked for a 6.1 screen

    def test_a_menu2_page_that_raises_gives_the_6_1_page(self):
        def draw(ui, d, scr):
            ui.paint.text(ui.CX + 20, ui.CY + 20, "HALF DRAWN", ui.TEXT, 14, "#ffffff")
            raise KeyError("junk")
        m2 = fake_menu2([], {}, ("contracts",), [])
        m2.draw = draw
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            texts = self.page(self.mode(me62(), menu2=m2), "contracts")
            ref = self.page(self.mode(me62()), "contracts")
        self.assertNotIn("HALF DRAWN", texts)
        self.assertEqual(texts, ref)
        self.assertIn("[menu] 6.2 page contracts: KeyError", out.getvalue())


# ------------------------------------------------------------------------------------------------ the app's posts
class NetTest(unittest.TestCase):
    def test_posts_are_raw_utf8_and_a_lone_surrogate_is_escaped(self):
        sent = []

        class Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, n=-1):
                return b'{"ok": true}'

        def opener(req, timeout=None):
            sent.append((req.data, req.get_header("X-evo-token")))
            return Resp()
        net = ed.MenuNet("https://chilleddvs.com/api/evo-app/me", "https://chilleddvs.com/api/evo-app/action", TOKEN,
                         clock=Clock(), opener=opener, sleep=lambda s: None)
        text = "Grüße aus Brünnchen · " * 40                                       # 880 characters, 1,040 bytes
        status, j, _ = net._post(net.action_url, {"action": "crew_text", "params": {"text": text}})
        self.assertEqual((status, j), (200, {"ok": True}))
        self.assertIn("Grüße aus Brünnchen".encode("utf-8"), sent[-1][0])
        self.assertLess(len(sent[-1][0]), 2048)                                    # the site's action body cap
        self.assertEqual(json.loads(sent[-1][0])["params"]["text"], text)
        self.assertEqual(sent[-1][1], TOKEN)                                       # the token only in the header
        self.assertNotIn(TOKEN.encode(), sent[-1][0])
        net._post(net.action_url, {"text": "a\ud83db"})                           # a lone surrogate from Tk
        self.assertIn(b"\\ud83d", sent[-1][0])


# ------------------------------------------------------------------------------------------------ the drift shadow
class FakeMenu:
    def __init__(self, d, signed=True, fail=False):
        self.d, self.posts, self.fail = d, [], fail
        self.net = types.SimpleNamespace(signed=signed, _post=self.post)

    def data(self):
        return self.d

    def post(self, url, body):
        if self.fail:
            raise OSError("no network")
        self.posts.append((url, body))
        return {"ok": True, "signed": False, "shadow": True}


RULES = {"shadow": True, "min_secs": 5, "max_secs": 600, "max_runs_per_day": 3}
SNAP = {"score": 8240.4, "max_angle": 41.26, "max_speed": 97.04, "max_mult": 2.0, "dur": 12.5}
HERE_RP = types.SimpleNamespace(core=types.SimpleNamespace(sample={"x": 1234.56, "z": -987.31, "kmh": 80.0}, live=True))


class DriftShadowTest(unittest.TestCase):
    def setUp(self):
        ed.DRIFT62.update(day="", n=0)
        self.addCleanup(ed.DRIFT62.update, day="", n=0)
        self.c = {"relay_url": RELAY}

    def test_the_body(self):
        body = ed.drift_shadow_body(SNAP, NOW, RULES, (1234.56, -987.31))
        self.assertEqual(body, {"t0": int(round(NOW - 12.5)), "t1": int(NOW), "score": 8240, "ang": 41.3, "vmax": 97.0,
                                "x": 1234.6, "z": -987.3})
        self.assertLessEqual(len(json.dumps(body).encode()), 1024)
        self.assertIsNone(ed.drift_shadow_body(dict(SNAP, dur=4.9), NOW, RULES, (1, 2)))
        self.assertIsNone(ed.drift_shadow_body(dict(SNAP, dur=601), NOW, RULES, (1, 2)))
        self.assertIsNone(ed.drift_shadow_body(dict(SNAP, score=0.4), NOW, RULES, (1, 2)))
        self.assertIsNone(ed.drift_shadow_body(SNAP, NOW, RULES, None))           # no position: the site cannot check it
        self.assertIsNone(ed.drift_shadow_body(SNAP, NOW, RULES, (float("nan"), 2)))
        self.assertIsNone(ed.drift_shadow_body(SNAP, NOW, None, (1, 2)))

    def test_posted_signed_in_with_share_on_and_at_most_the_daily_runs(self):
        menu = FakeMenu({"drift62": RULES})
        for _ in range(4):
            ed.drift_shadow(SNAP, self.c, menu, HERE_RP, now=NOW, spawn=False)
        self.assertEqual(len(menu.posts), 3)                                      # max_runs_per_day
        self.assertEqual(menu.posts[0][0], "https://chilleddvs.com/api/evo-app/drift")
        self.assertEqual(set(menu.posts[0][1]), {"t0", "t1", "score", "ang", "vmax", "x", "z"})
        ed.drift_shadow(SNAP, self.c, menu, HERE_RP, now=NOW + 86400, spawn=False)  # the next day
        self.assertEqual(len(menu.posts), 4)

    def test_not_posted_without_what_it_needs(self):
        cases = ((FakeMenu({"drift62": RULES}, signed=False), self.c, HERE_RP),
                 (FakeMenu({"drift62": RULES}), dict(self.c, share_drive=False), HERE_RP),
                 (FakeMenu({"drift62": RULES}), dict(self.c, roleplay_off=True), HERE_RP),
                 (FakeMenu({"drift62": None}), self.c, HERE_RP),
                 (FakeMenu({"drift62": RULES}), self.c, None),
                 (FakeMenu({"drift62": RULES}), self.c, types.SimpleNamespace(core=types.SimpleNamespace(
                     sample={"x": 1.0, "z": 2.0}, live=False))),
                 (FakeMenu({"drift62": RULES}), {"relay_url": "http://example.com/webhook/drift"}, HERE_RP))
        for menu, c, rp in cases:
            self.assertIsNone(ed.drift_shadow(SNAP, c, menu, rp, now=NOW, spawn=False))
            self.assertEqual(menu.posts, [])

    def test_never_raises(self):
        menu = FakeMenu({"drift62": RULES}, fail=True)
        self.assertIsNotNone(ed.drift_shadow(SNAP, self.c, menu, HERE_RP, now=NOW, spawn=False))
        self.assertIsNone(ed.drift_shadow(SNAP, self.c, None, HERE_RP, now=NOW, spawn=False))
        self.assertIsNone(ed.drift_shadow("junk", self.c, FakeMenu({"drift62": RULES}), HERE_RP, now=NOW, spawn=False))

    def test_finish_posts_the_shadow_only_with_the_menu_and_the_live_loop_passes_it(self):
        with mock.patch.object(ed, "submit_to_relay", lambda c, s: None), mock.patch.object(ed, "drift_shadow") as ds, \
                contextlib.redirect_stdout(io.StringIO()):
            ed.finish(SNAP, self.c)
            ds.assert_not_called()
            menu = FakeMenu({"drift62": RULES})
            ed.finish(SNAP, self.c, menu, HERE_RP)
            ds.assert_called_once_with(SNAP, self.c, menu, HERE_RP)
        self.assertEqual(inspect.getsource(ed._live_loop).count("finish(snap, c, menu, rp)"), 2)


if __name__ == "__main__":
    unittest.main()
