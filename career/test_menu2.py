"""EVO app 6.2 (2026-12-20, release62/INTEGRATION_62.md 5.3 B8): evo_menu2.py, the new F7 pages (contract C-4).

* normalize(): only out["challenges"], out["progress"] and out["crew2"]; the B5 / B4 / B3 fixtures (fixtures62) come
  through, junk is bounded, a part that is off or missing is None (the 6.1 page shows);
* sections() / labels() / owns(): You, "Challenges", which screens evo_menu2 draws;
* confirm_for(): every ch_* kind that holds money or commits the driver has a box of at most 6 rows; ch_rsvp, ch_prefs,
  crew_pref and crew_leave have none here; the crews2 kinds only while the crew v2 pages show; prog_show;
* next_items(): C2 10.10's order as evo_drift's next62() reads it, the Events and challenges filter;
* toasts(): results, offers, level-ups and crew activities once, keys evo_drift's queue takes;
* make_params(): the Make page's ch_create passes evo_actions.validate_user and C2's rules (target never faster);
* the pages at 1280x720 through the real MenuUI (hidden Tk): every tab draws, nothing outside the content area, no
  "could not be drawn".
No network (urlopen fails the test), no game, no window on screen; APP_HOME is a temp folder (test_evo_fix61_app).
Run (from this folder): python -m unittest test_menu2 -q"""
import copy
import json
import os
import re
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_menu2 as M           # noqa: E402

FIX = os.path.join(HERE, "fixtures62")
# a Brussels winter evening: 2027-01-05 12:00 local (CET) = 11:00 UTC
NOW = 1799146800.0
TOAST_KEY = re.compile(r"^[A-Za-z0-9_.:\-]{1,120}$")                 # evo_drift._TOAST_KEY
NEXT_COLS = ("accent", "next", "ok", "money", "gold", "rank", "live", "warn", "fg", "muted", "dim")   # NEXT62_COL


def fx(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def me(ch="driver", progress=True, crews="officer", ch_on=True, pub=True, prog_flags=None):
    """A /api/evo-app/me answer with the 6.2 blocks of the fixtures."""
    priv = {"driver": "alpha", "money": 9621, "shop": {"currency": "EUR"},
            "contracts": {"items": [{"slot": 1, "route_key": "TIMEATTACK:aaaa", "route": "Adenau Bergab", "my_best_ms": 258432,
                                     "title": "Beat 4:20.0 on Adenau Bergab", "done": False}]},
            "routes_done": [{"name": "Adenau Bergab", "ms": 258432, "at": "2027-01-05 10:00:00"},
                            {"name": "Wimbach", "ms": 259012, "at": "2027-01-04 10:00:00"}]}
    feats = {}
    if ch is not None:
        blk = dict(fx("challenges_private.json")[ch], enabled=ch_on)
        if pub:
            blk["public"] = fx("challenges_public.json")
        feats["challenges"] = blk
    if progress:
        priv["progress"] = fx("progress_private.json")["progress"]
        feats["progress"] = dict({"enabled": True}, **(prog_flags or {}))
    if crews is not None:
        feats["crews"] = dict(fx("crews_me.json")[crews], enabled=True)
    return {"ok": True, "known": True, "private": priv, "features": feats}


def data(**kw):
    """menu_data's dict as far as evo_menu2 reads it."""
    d = {"private": True, "money": 9621, "currency": "EUR", "driver": "driver_b", "crew": {"on": True}, "bets": [],
         "contracts": {"items": [{"done": True}, {"done": False}]}, "weekly": {"items": []}, "settings": {}}
    M.normalize(me(**kw), d)
    return d


class NormalizeTest(unittest.TestCase):
    def test_it_writes_only_its_three_keys(self):
        out = {}
        M.normalize(me(), out)
        self.assertEqual(set(out), {"challenges", "progress", "crew2"})
        for v in out.values():
            self.assertIsInstance(v, dict)
        keep = {"crew": {"on": True}, "features": {"x": 1}, "money": 5}
        M.normalize({"known": True, "private": {}, "features": {}}, keep)
        self.assertEqual((keep["crew"], keep["features"], keep["money"]), ({"on": True}, {"x": 1}, 5))
        self.assertEqual((keep["challenges"], keep["progress"], keep["crew2"]), (None, None, None))

    def test_challenges_of_b5s_fixture(self):
        c = data()["challenges"]
        self.assertEqual((c["today"]["pos"], c["today"]["of"], c["today"]["ms"]), (1, 4, 258500))
        self.assertEqual(c["today"]["route"], "Wimbach-Adenau")              # the public Route of the Day
        self.assertEqual([p["id"] for p in c["picks"]], ["pk_6bf37b19d9", "pk_62c1153f0c"])
        self.assertEqual(c["next"][0]["k"], "entered")
        self.assertEqual(c["mine"][0]["can"], ["checkin"])
        self.assertEqual([p["id"] for p in c["personal"]], ["em_d1a71ead05", "em_42a4b17b30"])
        self.assertEqual(c["personal"][0]["by"], "charlie")
        self.assertEqual(c["rivals"][0], {"driver": "charlie", "score": 17, "w": 4, "l": 3, "last": "2027-01-05 10:20"})
        self.assertEqual((c["together"]["mine"], c["together"]["min"], c["together"]["target"]), (1, 3, 25))
        self.assertEqual(c["history"][1]["laurel"], "Retaken")
        self.assertEqual(c["limits"]["make_left_week"], 4)
        self.assertEqual(c["prefs"]["fav"], ["TIMEATTACK:aaaa"])
        self.assertEqual(len(c["open"]), 2)
        self.assertEqual(c["fund"], 500)                                      # rules.fund [500, 5000]
        self.assertEqual(c["points"][0]["point"], [100.0, -201.0])

    def test_the_invite_rows_of_the_engine_read_as_offers(self):
        blk = fx("challenges_private.json")["driver"]
        blk["invites"] = [{"id": "0123456789", "fmt": "duel", "title": "Duel on Wimbach", "from": "bravo", "stake": 1000,
                           "route": "Wimbach", "accept_by": "2027-01-05 20:00", "by": "bravo"}]
        out = {}
        M.normalize({"known": True, "private": {}, "features": {"challenges": dict(blk, enabled=True)}}, out)
        inv = out["challenges"]["invites"][0]
        self.assertEqual((inv["by"], inv["stake"], inv["ends"]), ("bravo", 1000, "2027-01-05 20:00"))

    def test_off_or_missing_shows_6_1(self):
        self.assertIsNone(data(ch_on=False)["challenges"])
        self.assertIsNone(data(ch=None)["challenges"])
        out = {}                     # private.challenges alone (no features.challenges): C2 10.10 says 6.1's page
        M.normalize({"known": True, "private": {"challenges": fx("challenges_private.json")["driver"]}, "features": {}}, out)
        self.assertIsNone(out["challenges"])

    def test_the_private_block_when_features_carries_only_the_switch(self):
        out = {}
        M.normalize({"known": True, "private": {"challenges": fx("challenges_private.json")["attendee"]},
                     "features": {"challenges": {"enabled": True}}}, out)
        self.assertEqual(out["challenges"]["today"]["pos"], 2)
        self.assertEqual(out["challenges"]["going"][0]["id"], "355d7b2832")

    def test_junk_is_bounded(self):
        junk = {"today": "x", "eligible": [], "picks": [{"id": 5, "title": "t" * 900, "prog": float("nan")}] * 50,
                "next": [{"k": "pick", "text": "\x00\x07bad\nline", "prog": 10 ** 30, "ends": "soon"}] * 40,
                "mine": [{"id": "not-an-id", "fmt": "<script>", "can": ["cancel", "nuke", "cancel"], "me": "x"}] * 99,
                "going": [{"id": "0123456789", "x": "a", "z": 1e30}, {"id": "zz"}], "rivals": [{"driver": ""}, 7],
                "together": {"mine": -5, "min": True}, "history": "no", "limits": {"open_left": "9"},
                "prefs": {"len": "endless", "invites": "everyone", "fav": ["bad key", "TIMEATTACK:aaaa"] * 5},
                "points": [{"x": 1, "z": 2}] * 30}
        out = {}
        M.normalize({"known": True, "private": {"shop": {"challenges": {"open": [{"id": 1}] * 50, "rules": {"fund": "x"}}}},
                     "features": {"challenges": dict(junk, enabled=True)}}, out)
        c = out["challenges"]
        self.assertEqual((len(c["picks"]), len(c["next"]), len(c["mine"]), len(c["points"]), len(c["open"])), (2, 6, 12, 6, 8))
        self.assertLessEqual(len(c["picks"][0]["title"]), 60)
        self.assertEqual(c["picks"][0]["prog"], 0)
        self.assertEqual(c["next"][0]["text"], "bad line")
        self.assertEqual(c["next"][0]["ends"], "")
        self.assertEqual((c["mine"][0]["id"], c["mine"][0]["fmt"], c["mine"][0]["can"]), ("", "", ["cancel"]))
        self.assertEqual([g["id"] for g in c["going"]], ["0123456789"])
        self.assertIsNone(c["going"][0]["point"])
        self.assertEqual(c["rivals"], [])
        self.assertEqual((c["together"]["mine"], c["together"]["min"]), (0, 0))
        self.assertEqual(c["history"], [])
        self.assertEqual(c["limits"]["open_left"], 0)
        self.assertEqual((c["prefs"]["len"], c["prefs"]["invites"], c["prefs"]["fav"]), ("any", "anyone", ["TIMEATTACK:aaaa"]))
        self.assertEqual(c["fund"], M.FUND_STEP)
        for raw in (None, [], "x", {"private": "x", "features": 5}, {"features": {"challenges": "on", "progress": [1],
                                                                                   "crews": {"enabled": "yes"}}}):
            out = {}
            M.normalize(raw, out)
            self.assertEqual(out, {"challenges": None, "progress": None, "crew2": None}, raw)

    def test_progress_of_b4s_fixture(self):
        p = data()["progress"]
        self.assertEqual((p["realism"]["now_pct"], p["realism"]["max_pct"], len(p["realism"]["parts"])), (15, 20, 3))
        self.assertEqual(p["realism"]["parts"][2]["label"], "No fines")
        self.assertEqual(p["realism"]["avg_day"], 1587)
        self.assertEqual(p["scenes"]["ta"]["name"], "Apex Hunter")
        self.assertEqual(p["next"]["scene"], "jobs")
        self.assertEqual(p["show"], {"scenes": ["ta", "jobs", "clean"], "clean_public": True})
        self.assertEqual(p["flags"], {"realism": True, "scenes": True, "profile": True})

    def test_step_a_shows_only_realism_and_off_shows_nothing(self):
        p = data(prog_flags={"realism": True, "scenes": False, "profile": False})["progress"]
        self.assertEqual(p["flags"], {"realism": True, "scenes": False, "profile": False})
        out = {}
        m = me()
        m["features"]["progress"] = {"enabled": False}
        M.normalize(m, out)
        self.assertIsNone(out["progress"])
        out = {}
        m["features"].pop("progress")
        M.normalize(m, out)
        self.assertIsNone(out["progress"])

    def test_crew_v2_of_b3s_fixture(self):
        c = data()["crew2"]
        self.assertEqual((c["tag"], c["rank"], c["title"]), ("NS", 3, "Pit Boss"))
        self.assertIn("kick", c["can"])
        self.assertEqual([a["id"] for a in c["acts"]], ["0f1e2d3c4b", "9a8b7c6d5e"])
        self.assertEqual((c["rep"]["rep"], c["rep"]["tier"], c["rep"]["to_next"]), (169, 1, 31))
        self.assertEqual([a["name"] for a in c["applying"]], ["driver_d"])
        self.assertEqual(c["members"][0]["rank"], 5)
        self.assertEqual(c["pref"]["invites"], "all")

    def test_no_crew_v2_keeps_6_1s_crew_page(self):
        self.assertIsNone(data(crews="crewless")["crew2"])
        self.assertIsNone(data(crews=None)["crew2"])
        old = dict(fx("crews_me.json")["officer"], enabled=True)
        old["mine"] = {k: v for k, v in old["mine"].items() if k != "v2"}          # a crews 1.0 row: 6.1's page
        out = {}
        M.normalize({"known": True, "private": {}, "features": {"crews": old}}, out)
        self.assertIsNone(out["crew2"])

    def test_a_member_sees_the_warning_and_no_tools(self):
        f = fx("crews_me.json")
        blk = dict(f["officer"], enabled=True)
        blk["mine"] = dict(blk["mine"], v2=f["member"]["v2"])
        out = {}
        M.normalize({"known": True, "private": {}, "features": {"crews": blk}}, out)
        c = out["crew2"]
        self.assertEqual((c["rank"], c["can"], c["applying"], c["invited"]), (1, ["events"], [], []))
        self.assertEqual(c["warn"], [f["warn_texts"]["close_soon"]])
        self.assertEqual((c["rep"]["rep"], c["rep"]["to_next"]), (0, 100))

    def test_make_routes_have_keys_and_bests(self):
        r = data()["challenges"]["routes"]
        self.assertEqual(r[0], ("TIMEATTACK:aaaa", "Adenau Bergab", 258432))
        self.assertIn("TIMEATTACK:bbbb", [x[0] for x in r])                   # the public rows' route
        for key, name, best in r:
            self.assertRegex(key, M.ROUTE_KEY)

    def test_a_routes_done_key_adds_the_route(self):
        m = me()
        m["private"]["routes_done"] = [{"name": "Hohe Acht Climb", "ms": 301250, "at": "2027-01-03 20:00",
                                        "key": "TIMEATTACK:cccc"}, {"name": "No key", "ms": 1000, "at": ""},
                                       {"name": "Bad key", "ms": 2000, "key": "nope"}]
        out = {}
        M.normalize(m, out)
        r = out["challenges"]["routes"]
        self.assertIn(("TIMEATTACK:cccc", "Hohe Acht Climb", 301250), r)
        self.assertFalse([x for x in r if x[1] in ("No key", "Bad key")])     # no key, no route to make it on


class WiringTest(unittest.TestCase):
    def test_module_api(self):
        self.assertEqual(M.VERSION, "7.2.0")
        for name in ("sections", "labels", "owns", "draw", "normalize", "confirm_for", "next_items", "toasts"):
            self.assertTrue(callable(getattr(M, name)), name)
        self.assertEqual(M.SCREENS["you"], ("you", "You"))
        self.assertIn("trophy", M.ICONS)

    def test_sections_labels_owns(self):
        d = data()
        self.assertEqual(M.sections(d), [("you", "You", "Y", "trophy", (("you:realism", "Realism", "realism"),
                                                                         ("you:scenes", "Scenes", "scenes"),
                                                                         ("you:profile", "Profile", "profile")))])
        self.assertEqual(M.labels(d), {"contracts": "Challenges"})
        for scr in ("contracts", "crew", "you", "you:realism", "you:scenes"):
            self.assertTrue(M.owns(scr, d), scr)
        for scr in ("home", "garage", "club", "rp_jobs", "", None):
            self.assertFalse(M.owns(scr, d), scr)
        a = data(prog_flags={"scenes": False, "profile": False})
        self.assertEqual(M.sections(a)[0][4], (("you:realism", "Realism", "realism"),))
        off = data(ch=None, progress=False, crews=None)
        self.assertEqual((M.sections(off), M.labels(off)), ([], {}))
        self.assertFalse(any(M.owns(s, off) for s in ("contracts", "crew", "you")))
        d["crew"]["on"] = False                                   # crews switched off: 6.1's notice
        self.assertFalse(M.owns("crew", d))


class ConfirmTest(unittest.TestCase):
    def box_ok(self, box):
        self.assertEqual(set(box), {"title", "rows", "note", "ok", "bad"})
        self.assertLessEqual(len(box["rows"]), 6)
        for lab, val in box["rows"]:
            self.assertIsInstance(lab, str)
            self.assertIsInstance(val, str)
        for word in ("missed", "penalty", "lost"):
            self.assertNotIn(word, (box["title"] + box["note"]).lower())

    def test_every_money_or_commit_kind_has_a_box(self):
        d = data()
        for action, p in (("ch_create", {"fmt": "time", "route": "TIMEATTACK:aaaa", "target": 258500, "start": int(NOW),
                                         "mins": 120, "scope": "public", "prize": 1000, "title": "Under 4:18.5"}),
                          ("ch_enter", {"ch": "em_1ab83af079"}), ("ch_leave", {"ch": "355d7b2832"}),
                          ("ch_cancel", {"ch": "355d7b2832"}), ("ch_accept", {"ch": "0123456789"}),
                          ("ch_decline", {"ch": "0123456789"}), ("ch_fund", {"ch": "em_42a4b17b30", "amount": 500}),
                          ("ch_roster", {"ch": "0123456789", "names": ["a", "b"]}),
                          ("prog_show", {"scenes": ["ta", "jobs"], "clean_public": True})):
            box = M.confirm_for(action, p, d)
            self.assertIsNotNone(box, action)
            self.box_ok(box)

    def test_no_box_for_the_free_kinds(self):
        d = data()
        for action in ("ch_rsvp", "ch_prefs", "crew_pref", "crew_leave", "crew_join", "buy_car", "rp_job", "nope"):
            self.assertIsNone(M.confirm_for(action, {"ch": "355d7b2832", "going": True}, d), action)

    def test_make_box_rows(self):
        box = M.confirm_for("ch_create", {"fmt": "time", "route": "TIMEATTACK:aaaa", "start": int(NOW), "mins": 120,
                                          "scope": "public", "prize": 1000, "title": "Under 4:18.5 on Adenau Bergab"}, data())
        rows = dict(box["rows"])
        self.assertEqual(rows["Prize held now"], "\u20ac1,000")
        self.assertEqual(rows["Wallet after"], "\u20ac8,621")
        self.assertEqual(rows["Ends"], "2027-01-05 14:00")
        self.assertEqual(rows["Who can enter"], "Everyone")
        self.assertEqual(rows["Unclaimed money"], "comes back to you")
        self.assertEqual(box["ok"], "Make it \u00b7 \u20ac1,000")
        duel = M.confirm_for("ch_create", {"fmt": "duel", "route": "TIMEATTACK:aaaa", "start": int(NOW), "mins": 120,
                                           "to": "bravo", "stake": 500, "kind": "time"}, data())
        self.assertEqual(dict(duel["rows"])["Stake held now"], "\u20ac500")
        self.assertEqual(dict(duel["rows"])["Who can enter"], "bravo")
        self.assertIn("both get the stake back", duel["note"])

    def test_enter_says_result_only_without_money(self):
        d = data()
        d["challenges"]["eligible"] = {"money": False, "why": "money prizes from your 3rd driving day"}
        box = M.confirm_for("ch_enter", {"ch": "em_1ab83af079"}, d)
        self.assertEqual(box["ok"], "Enter (result only)")
        self.assertIn("money prizes from your 3rd driving day", box["note"])
        self.assertEqual(M.confirm_for("ch_enter", {"ch": "em_1ab83af079"}, data())["ok"], "Enter")

    def test_crew_kinds_only_with_the_v2_pages(self):
        d = data()
        for action, p in (("crew_kick", {"to": "driver_c"}), ("crew_role", {"to": "driver_c", "role": "recruiter"}),
                          ("crew_lead", {"to": "driver_c"})):
            box = M.confirm_for(action, p, d)
            self.box_ok(box)
            self.assertIn("driver_c", box["title"])
        self.assertIn("Recruiter", M.confirm_for("crew_role", {"to": "driver_c", "role": "recruiter"}, d)["title"])
        self.assertIsNone(M.confirm_for("crew_kick", {"to": "driver_c"}, data(crews="crewless")))


class NextTest(unittest.TestCase):
    def test_c2_order_and_the_fields_next62_reads(self):
        d = data()
        d["bets"] = [{"id": "b1", "state": "active", "other": "bravo", "stake": 1000, "expires": "13:10"}]
        items = M.next_items(d, NOW)
        orders = [i["order"] for i in items]
        self.assertEqual(orders, sorted(orders))
        self.assertEqual(items[0]["order"], 2)
        self.assertEqual(items[0]["text"], "vs bravo \u00b7 \u20ac1,000")
        entered = next(i for i in items if i["text"] == "Sunday meet")
        self.assertEqual((entered["order"], entered["prog"]), (3, "9h"))      # ends 21:00, now 12:00
        personal = next(i for i in items if i["label"] == "Answer back")
        self.assertEqual(personal["order"], 3)                                 # ends within 24 h: item 3
        pick = next(i for i in items if i["label"] == "For you")
        self.assertEqual(pick["order"], 7)
        self.assertEqual(items[-1]["order"], 10)                               # progress.next
        self.assertIn("Route Pro", items[-1]["text"])
        for it in items:
            self.assertTrue(isinstance(it["order"], int) and 1 <= it["order"] <= 10)
            self.assertLessEqual(len(it["label"]), 16)
            self.assertLessEqual(len(it["text"]), 80)
            self.assertIn(it["colour"], NEXT_COLS)
            self.assertIsInstance(it["public"], bool)

    def test_events_setting(self):
        d = data()
        self.assertEqual([i["order"] for i in M.next_items(d, NOW, events="off")], [10])
        self.assertIn(8, [i["order"] for i in M.next_items(d, NOW)])                  # the fixture's Together
        self.assertTrue(next(i for i in M.next_items(d, NOW) if i["order"] == 8)["public"])
        self.assertNotIn(8, [i["order"] for i in M.next_items(d, NOW, events="mine")])

    def test_a_public_row_near_me(self):
        d = data()
        d["challenges"]["open"][0]["point"] = [1000.0, 1000.0]
        near = [i for i in M.next_items(d, NOW, here=(1000.0, 2200.0)) if i["order"] == 6]
        self.assertEqual(len(near), 1)
        self.assertEqual(near[0]["prog"], "1.2 km")
        self.assertIn("\u20ac350", near[0]["text"])
        self.assertEqual([i for i in M.next_items(d, NOW, here=(9000.0, 9000.0)) if i["order"] == 6], [])

    def test_nothing_without_c2_and_progress(self):
        self.assertEqual(M.next_items(data(ch=None, progress=False), NOW), [])
        self.assertEqual(M.next_items({}, NOW), [])


class ToastTest(unittest.TestCase):
    def test_first_look_is_quiet_and_no_change_is_quiet(self):
        self.assertEqual(M.toasts(None, data(), NOW), [])
        self.assertEqual(M.toasts(data(), data(), NOW), [])

    def test_results_offers_levels_and_crew_once(self):
        old, new = data(), data()
        new["challenges"]["history"].insert(0, {"id": "0a1b2c3d4e", "title": "Under 4:18.5", "state": "won", "at": "2027-01-05 12:00",
                                                "money": 1000, "laurel": ""})
        new["challenges"]["invites"].append({"id": "0123456789", "title": "Duel on Wimbach", "by": "bravo"})
        new["progress"]["scenes"]["ta"]["level"] = 2
        new["progress"]["scenes"]["ta"]["name"] = "Pace Setter"
        new["crew2"]["acts"][0]["state"] = "held"
        new["crew2"]["acts"][0]["att"] = 6
        got = M.toasts(old, new, NOW)
        kinds = [t[0] for t in got]
        self.assertEqual(kinds, ["money", "challenge", "progress", "crew"])
        self.assertEqual(got[0], ("money", "Under 4:18.5: won \u00b7 +\u20ac1,000", "ch:0a1b2c3d4e:won"))
        self.assertEqual(got[1][2], "ch:0123456789:offer")
        self.assertEqual(got[2], ("progress", "Pace Setter \u00b7 Time attack", "pg:lvl:ta:2"))
        self.assertEqual(got[3][2], "crew:0f1e2d3c4b:held")
        for kind, text, key in got:
            self.assertIn(kind, ("money", "challenge", "crew", "progress", "realism", "public"))   # ToastQueue.KINDS
            self.assertRegex(key, TOAST_KEY)
            self.assertLessEqual(len(text), 160)


class WordsTest(unittest.TestCase):
    def test_laurels_in_plain_words(self):
        self.assertEqual(M.laurel_text({"kind": "rival_beaten", "route": "charlie"}), "beat charlie")
        self.assertEqual(M.laurel_text({"kind": "retaken", "route": "Wimbach"}), "took back Wimbach")
        self.assertEqual(M.laurel_text({"kind": "day_fastest", "route": "Wimbach \u00b7 2027-01-04"}),
                         "day's fastest, Wimbach \u00b7 2027-01-04")
        self.assertEqual(M.laurel_text({"kind": "class_win", "route": ""}), "class win")          # a later kind: no crash
        self.assertEqual(M.laurel_text({}), "laurel")

    def test_rank_and_title(self):
        self.assertEqual(M.rank_title(3, "Pit Boss"), "Officer \u00b7 Pit Boss")
        self.assertEqual((M.rank_title(0, "trial"), M.rank_title(1, "")), ("Trial", "Member"))


class MakeTest(unittest.TestCase):
    ROUTES = [("TIMEATTACK:aaaa", "Adenau Bergab", 258432), ("TIMEATTACK:bbbb", "Wimbach", 0)]

    def test_time_target_is_my_best_rounded_up(self):
        p, why = M.make_params({"what": "time", "route": "TIMEATTACK:aaaa", "when": "2h", "money": 1000}, NOW, self.ROUTES)
        self.assertEqual(why, "")
        self.assertEqual(p["target"], 258500)
        self.assertGreaterEqual(p["target"], 258432)
        self.assertEqual((p["start"], p["mins"], p["scope"], p["prize"], p["mode"]), (int(NOW), 120, "public", 1000, "first"))
        self.assertEqual(p["title"], "Under 4:18.5 on Adenau Bergab")

    def test_every_choice_passes_the_websites_check(self):
        import evo_actions
        for form in ({"what": "time", "when": "7d", "money": 5000, "mode": "best", "attempts": 3},
                     {"what": "route", "route": "TIMEATTACK:bbbb", "when": "1d", "who": "crew"},
                     {"what": "count", "count": 4, "when": "3d", "attempts": 1},
                     {"what": "duel", "to": "bravo", "money": 2500, "when": "tonight"}):
            p, why = M.make_params(form, NOW, self.ROUTES, crew=True)
            self.assertEqual(why, "", form)
            op, out = evo_actions.validate_user("ch_create", p)
            self.assertEqual(op, "ch_create")
            self.assertEqual(out["fmt"], form["what"])
            self.assertLessEqual(len(json.dumps(p)), 1000)
        self.assertEqual(M.make_params({"what": "route", "who": "crew"}, NOW, self.ROUTES)[0]["scope"], "public")   # no crew

    def test_tonight_is_20_to_23_brussels(self):
        p, _ = M.make_params({"what": "route", "when": "tonight"}, NOW, self.ROUTES)
        self.assertEqual((M.bx_text(p["start"]), p["mins"]), ("2027-01-05 20:00", 180))
        late = NOW + 10.75 * 3600                                               # 22:45: tomorrow evening
        p, _ = M.make_params({"what": "route", "when": "tonight"}, late, self.ROUTES)
        self.assertEqual((M.bx_text(p["start"]), p["mins"]), ("2027-01-06 20:00", 180))
        mid = NOW + 9 * 3600                                                    # 21:00: from now until 23:00
        p, _ = M.make_params({"what": "route", "when": "tonight"}, mid, self.ROUTES)
        self.assertEqual((p["start"], p["mins"]), (int(mid), 120))

    def test_what_it_cannot_make(self):
        self.assertIsNone(M.make_params({"what": "time"}, NOW, [])[0])
        p, why = M.make_params({"what": "time", "route": "TIMEATTACK:bbbb"}, NOW, self.ROUTES)
        self.assertIsNone(p)
        self.assertIn("your best on Wimbach", why)
        self.assertEqual(M.make_params({"what": "duel"}, NOW, self.ROUTES), (None, "pick the driver to duel"))


# ------------------------------------------------------------------------------------- the pages (real MenuUI)
_F = []


def setUpModule():
    import test_evo_fix61_app as F                 # temp APP_HOME, no network, no built-in settings
    F.setUpModule()
    _F.append(F)


def tearDownModule():
    if _F:
        _F.pop().tearDownModule()


class PagesTest(unittest.TestCase):
    """Each 6.2 page through MenuUI at 1280x720 (the design size, S 1.0; PagesTest1080 again at S 1.5): drawn by
    evo_menu2, inside the content area 248..1256 x 78..698 (no scrolling), never "could not be drawn"."""
    SCREEN = (1280, 720)

    def setUp(self):
        F = _F[0]
        self.F, self.ed = F, F.ed
        F.HomeTest.setUp(self)
        self.stack = F.hidden()
        self.addCleanup(self.stack.close)
        self.root = F.tk_root()

    def answer(self, **kw):
        """The demo /me answer (6.1's keys) with the 6.2 blocks of me(); without them it stays 6.1's."""
        a = self.ed._demo_private()
        six = me(**kw)
        a["features"].update(six["features"])
        pv = a["private"]
        if "progress" in six["private"]:
            pv["progress"] = six["private"]["progress"]
        pv["routes_done"] = six["private"]["routes_done"]
        pv["contracts"]["items"][1].update(route_key="TIMEATTACK:aaaa", route="Adenau Bergab", my_best_ms=258432)
        return a

    def mode(self, answer):
        F, ed = self.F, self.ed
        mode = F.make_mode(net=F.StatusNet("ok", me=answer), ui=lambda m: ed.MenuUI(m, self.root, screen=self.SCREEN),
                           drag_token=F.TOKEN, signed_via="steam")
        self.addCleanup(mode.close)
        return mode

    def page(self, mode, target, tab_key=None, tab=None):
        mode.open_menu()
        mode.go(target)
        if tab_key:
            mode.nav.tab[tab_key] = tab
        mode.ui.render()
        ui = mode.ui
        cv, S = ui.cv, ui.S
        texts = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
        self.assertFalse([t for t in texts if "could not be drawn" in t], (target, tab))
        out = []
        for i in cv.find_all():
            b = cv.bbox(i)
            if not b or b[0] < (self.ed.MENU_RAIL + 20) * S or b[1] < (ui.CY - 1) * S:
                continue                                                       # the rail and the header
            if b[2] > (ui.CX + ui.CW + 2) * S or b[3] > (ui.CY + 620 + 2) * S:
                out.append((cv.type(i), cv.itemcget(i, "text") if cv.type(i) == "text" else "", [round(v / S) for v in b]))
        self.assertEqual(out, [], (target, tab))
        mode.close()
        return texts

    def test_challenges_tabs(self):
        mode = self.mode(self.answer())
        seen = {}
        for tab in ("now", "open", "crew", "make", "mine", "history"):
            seen[tab] = self.page(mode, "contracts", "contracts", tab)
            self.assertIn("NOW", [t.upper() for t in seen[tab]])
        now = " ".join(seen["now"])
        self.assertIn("Route of the Day: Wimbach-Adenau \u00b7 P1/4 \u00b7 4:18.5", now)
        self.assertRegex(now, r"contracts \d+/\d+")
        self.assertIn("Beat 4:18.5", " ".join(seen["open"]))
        self.assertIn("ENTER", [t.upper() for t in seen["open"]])
        self.assertTrue([t for t in seen["open"] if "ending now" in t])        # the demo clock is past their end
        self.assertFalse([t for t in seen["open"] if "ends in now" in t])
        self.assertIn("Friday meet", " ".join(seen["crew"]))
        self.assertIn("you're going", seen["crew"])                            # the state in words, the button undoes it
        self.assertIn("CAN'T GO", [t.upper() for t in seen["crew"]])
        self.assertIn("MAKE IT", [t.upper() for t in seen["make"]])
        self.assertIn("Sunday meet", " ".join(seen["mine"]))
        self.assertIn("charlie", seen["history"])
        self.assertIn("5 laurels \u00b7 last: beat charlie", seen["history"])  # words, not the engine's kind ids
        mode.nav.sel["ch_tune"] = True
        self.assertIn("SAVE PICKS", [t.upper() for t in self.page(mode, "contracts", "contracts", "now")])

    def test_crew_v2_tabs(self):
        mode = self.mode(self.answer())
        for tab in ("hub", "members", "acts", "rep", "find", "tools", "settings"):
            texts = self.page(mode, "crew", "crew", tab)
            self.assertIn("HUB", [t.upper() for t in texts], tab)
        self.assertIn("Meet Friday 21:00 at the Breidscheid car park.", " ".join(self.page(mode, "crew", "crew", "hub")))
        self.assertIn("driver_d", self.page(mode, "crew", "crew", "tools"))
        members = self.page(mode, "crew", "crew", "members")
        self.assertIn("PROMOTE", [t.upper() for t in members])                 # the trial driver: one rank up
        self.assertFalse([t for t in members if "Trial \u00b7 Trial" in t])    # a title equal to the rank is said once
        mode.nav.tab["crew"] = "mine"                                          # 6.1's tab id: the Hub
        self.assertIn("NOTICE", self.page(mode, "crew"))

    def test_crew_activity_from_the_app(self):
        """21/12 (the owner: start from the app): Crew > Activities has Start one; the form fits the page and sends
        ch_create with the car's own spot; without a position it says so and offers no Start here."""
        import types
        import evo_menu2 as M
        mode = self.mode(self.answer())
        M._EV_FORM.update(open=False, fmt="meet", scope="crew", when="1h", mins=60)
        self.addCleanup(M._EV_FORM.update, open=False)
        texts = [t.upper() for t in self.page(mode, "crew", "crew", "acts")]
        self.assertIn("START ONE", texts)
        M._EV_FORM["open"] = True
        texts = self.page(mode, "crew", "crew", "acts")
        self.assertIn("START AN ACTIVITY HERE", texts)
        self.assertNotIn("START HERE", [t.upper() for t in texts])           # no position yet
        self.assertTrue([t for t in texts if t.startswith("Drive in EVO first")])
        mode.rp_mode = types.SimpleNamespace(core=types.SimpleNamespace(sample={"x": 1234.6, "z": -567.2}))
        asked = []
        mode.ask = lambda action, params: asked.append((action, params))
        M._EV_FORM.update(fmt="drift", scope="open", mins=90)
        texts = self.page(mode, "crew", "crew", "acts")
        self.assertIn("START HERE", [t.upper() for t in texts])
        mode.open_menu(); mode.go("crew"); mode.nav.tab["crew"] = "acts"
        btn, got = mode.ui.paint.button, {}

        def spy(x, y, w, h, label, cb=None, *a, **k):
            got[str(label).upper()] = cb
            return btn(x, y, w, h, label, cb, *a, **k)
        mode.ui.paint.button = spy
        mode.ui.render()
        self.assertIsNotNone(got.get("START HERE"))
        got["START HERE"]()
        mode.close()
        self.assertEqual(len(asked), 1)
        a, prm = asked[0]
        self.assertEqual(a, "ch_create")
        self.assertEqual({k: prm[k] for k in ("fmt", "scope", "mins", "x", "z")},
                         {"fmt": "drift", "scope": "open", "mins": 90, "x": 1235, "z": -567})
        box = M.confirm_for("ch_create", prm, {})
        self.assertEqual((box["title"], box["ok"]), ("Start a drift session", "Put it on the calendar"))
        self.assertIn(("For", "Everyone"), box["rows"])
        starts = M._ev_starts(1_800_000_000)
        self.assertTrue(all(t0 >= 1_800_000_000 + 3600 for _i, _l, t0 in starts))

    def test_you_pages(self):
        mode = self.mode(self.answer())
        real = " ".join(self.page(mode, "you:realism"))
        self.assertIn("REALISM BONUS", real)
        self.assertIn("+15 % now", real)
        self.assertIn("The % is extra pay on top of what you earn driving. It never costs you anything: without it you get normal pay.", real)
        self.assertIn("Apex Hunter", self.page(mode, "you:scenes"))
        prof = " ".join(self.page(mode, "you:profile"))
        self.assertIn("WHAT YOU OWN (only you see this)", prof)

    def test_without_6_2_data_the_6_1_pages_show(self):
        mode = self.mode(self.answer(ch=None, progress=False, crews=None))
        texts = self.page(mode, "contracts")
        self.assertIn("Finish Hatzenbach Sprint", texts)                       # 6.1's contract cards
        self.assertFalse({"TUNE PICKS", "MAKE"} & {t.upper() for t in texts})
        self.assertIsNone(mode.owns62("crew"))                                  # a 6.1 crew row: 6.1's crew page
        self.assertIsNone(mode.owns62("you"))


class PagesTest1080(PagesTest):
    SCREEN = (1920, 1080)


if __name__ == "__main__":
    unittest.main()
