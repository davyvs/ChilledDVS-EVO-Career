"""2026-12-20 (6.2) Tests of evo_actions.py for 6.2 (INTEGRATION_62 2.2, 2.9, K27, K47, K54; C2 10.6, crews2 E2,
CARS 3.2, P2 10.6, police2 F5): every new kind's shape, website kinds refused from drivers, the buckets, describe(),
every 6.1 kind giving its 6.1 answer (against the frozen 6.1 file in ../stage), the explicit bet branch and
apply_once(export=False). Temp files only, no network, no engine. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_actions62 -q
"""
import contextlib
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
OLD_PATH = os.path.normpath(os.path.join(HERE, "..", "stage", "evo_actions.py"))
if HERE not in sys.path:
    sys.path.insert(0, HERE)                      # sdc_actions.py (the queue) sits next to it


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


NEW = _load(os.path.join(HERE, "evo_actions.py"), "evo_actions_t62")
OLD = _load(OLD_PATH, "evo_actions_t61") if os.path.exists(OLD_PATH) else None
SID = "7656119" + "8000000001"                    # synthetic ids (built here so no file holds one)
OTHER = "7656119" + "8000000002"
NOW = time.time()


def outcome(fn, *a):
    try:
        return ("ok", fn(*a))
    except ValueError as e:
        return ("err", str(e))


def piece(**kw):
    p = {"car": "Toyota Supra MKIV", "from": 1799609400, "to": 1799610000, "mv": 540, "id": ""}
    p.update(kw)
    return p


# Every 6.1 kind with valid, edge and refused params (a 6.1 page, app or website can send each of these).
SIX_ONE = [
    ("buy_car", {"car": "ks_bmw_m4_gt3"}), ("buy_car", {"car": "BMW"}), ("buy_car", {}), ("buy_car", None),
    ("starter_car", {"car": "ks_toyota_ae86", "x": 1}), ("sell_car", {"car": ""}), ("sell_car", {"car": 5}),
    ("buy_title", {"title": "night_owl"}), ("buy_title", {"title": ""}), ("set_title", {"title": ""}),
    ("set_title", {"title": "Bad Title"}), ("plate", {"text": " ab-12 "}), ("plate", {"text": "TOO LONG 9"}),
    ("plate", {}), ("bet_offer", {"to": " Bob ", "stake": "500"}), ("bet_offer", {"to": "Bob", "stake": 0}),
    ("bet_offer", {"to": "", "stake": 5}), ("bet_offer", {"to": "Bob", "stake": True}),
    ("bet_offer", {"to": "Bob\x01", "stake": 5}), ("bet_offer", {"to": "Bob", "stake": 10_000_001}),
    ("bet_accept", {"bet": "0123456789"}), ("bet_accept", {"bet": "0123"}), ("bet_decline", {"bet": "abcdefabcd"}),
    ("bet_decline", {}), ("bet_cancel", {"bet": "ABCDEFABCD"}), ("bet_cancel", {"bet": "0123456789", "y": 2}),
    ("sponsor_sign", {"sponsor": "steilhang"}), ("sponsor_sign", {"sponsor": "Bad One"}),
    ("sponsor_quit", {"sponsor": "x"}), ("club_enter", {"level": "low"}), ("club_enter", {}),
    ("club_leave", {"entry": "0123456789"}), ("club_leave", {"entry": "zz"}),
    ("crew_create", {"name": "Night  Shift", "tag": " ns "}), ("crew_create", {"name": "x", "tag": ""}),
    ("crew_create", {"name": "Night Shift", "tag": "TOOLONG"}),
    ("crew_rules", {"mode": "test", "gate": "any", "reqs": ["time:TIMEATTACK:1001", "stat:routes:5"]}),
    ("crew_rules", {"mode": "open"}), ("crew_rules", {"mode": "nope"}), ("crew_rules", {"mode": "open", "gate": "x"}),
    ("crew_rules", {"mode": "test", "reqs": ["bad"]}), ("crew_rules", {"mode": "test", "reqs": "stat:routes:5"}),
    ("crew_join", {"crew": "0123456789"}), ("crew_join", {"crew": "nope"}), ("crew_withdraw", {"crew": "0123456789"}),
    ("crew_invite", {"to": "Bob"}), ("crew_invite", {"to": ""}), ("crew_leave", {}), ("crew_leave", {"x": 1}),
    ("crew_kick", {"to": "Bob", "stake": 5}), ("back", {"to": "Bob", "stake": 100}), ("back", {"to": "Bob"}),
    ("rp_job", {"job_id": "taxi:12", "secs": 300, "km": 4.5, "stars": 1, "events": 2, "group": " ab12 "}),
    ("rp_job", {"job_id": "taxi:12", "secs": 300, "km": 4.5, "events": [{"stop": 1, "ok": True}],
                "site": {"at": 1799609400, "km": 4.4, "secs": 290}}),
    ("rp_job", {"job_id": "", "secs": 300, "km": 1}), ("rp_job", {"job_id": "a", "secs": 0, "km": 1}),
    ("rp_job", {"job_id": "a", "secs": 5, "km": 1, "group": "abc"}), ("rp_job", {"job_id": "a", "secs": 5, "km": 1,
                                                                                 "site": "x"}),
    ("rp_fine", {"cam_id": "cam_12", "kind": "fixed", "speed": 87.04, "limit": 70}),
    ("rp_fine", {"cam_id": "cam_12", "speed": 87, "limit": 90}), ("rp_fine", {"cam_id": "", "speed": 87, "limit": 7}),
    ("rp_fine", {"cam_id": "c", "kind": "mobile", "speed": 87, "limit": 70}),
    ("rp_fuel", {"litres": 40.04, "at_station": True, "station_id": "st_1", "x": 1.04, "z": -2}),
    ("rp_fuel", {"litres": 0}), ("rp_fuel", {"litres": 5, "x": 1}),
    ("rp_course", {"secs": 120, "events": 0}), ("rp_course", {"secs": 0}),
    ("rp_cells", {"cells": ["1:2", "1:2", "-3:4"]}), ("rp_cells", {"cells": []}), ("rp_cells", {"cells": ["x"]}),
    ("rp_cars", {"cars": ["Toyota  Supra", "Toyota Supra"]}), ("rp_cars", {"cars": [""]}), ("rp_cars", {}),
    ("rp_bust", {"target": "Bob", "target_pk": "a" * 32, "stars": 2}),
    ("rp_bust", {"target": "Bob", "target_pk": "a" * 31, "stars": 2}),
    ("rp_bust", {"target": "", "target_pk": "a" * 32, "stars": 2}),
    ("rp_bust", {"target": "Bob", "target_pk": "a" * 32, "stars": 4}),
    ("rp_tp", {"tps": [[NOW - 60, 1, 2, NOW - 59, 3, 4]]}), ("rp_tp", {"tps": []}),
    ("rp_tp", {"tps": [[NOW - 60, 1, 2, NOW - 70, 3, 4]]}), ("rp_tp", {"tps": [[1, 2, 3]]}),
    ("rp_job", {"job_id": "a", "secs": 5, "km": 1, "cid": "0123456789abcdef"}),
    ("rp_fine", {"cam_id": "c", "speed": 80, "limit": 70, "cid": "0123456789ABCDEF"}),
    ("buy_car", {"car": "ks_bmw_m4_gt3", "cid": "0123456789abcdef"}),
    ("nope", {}), ("", {}), (None, {}), ("ch_confirm", {"ch": "0123456789", "top": []}),
]


@unittest.skipIf(OLD is None, "the frozen 6.1 evo_actions.py (../stage) is not here")
class TestSixOne(unittest.TestCase):
    def test_every_61_kind_answers_as_in_61(self):
        kinds = set(OLD.ACTIONS) | set(OLD.RP_ACTIONS) | set(OLD.SYSTEM_ACTIONS)
        self.assertLessEqual(kinds, {a for a, _ in SIX_ONE})                  # every 6.1 kind is covered
        for action, params in SIX_ONE:
            for fn in ("validate", "validate_user"):
                old, new = outcome(getattr(OLD, fn), action, params), outcome(getattr(NEW, fn), action, params)
                self.assertEqual(new, old, (fn, action, params))
                if old[0] == "ok":
                    self.assertEqual(NEW.describe(*new[1]), OLD.describe(*old[1]), (action, params))
                    self.assertEqual(outcome(NEW.validate, action, new[1][1]), new)       # fed back: the same

    def test_61_tables_unchanged(self):
        for k, v in OLD.ACTIONS.items():
            self.assertEqual(NEW.ACTIONS[k], v)
        for k, v in OLD.SYSTEM_ACTIONS.items():
            self.assertEqual(NEW.SYSTEM_ACTIONS[k], v)
        self.assertEqual({k: v for k, v in NEW.RP_ACTIONS.items() if k != "rp_lap"}, dict(OLD.RP_ACTIONS, rp_cruise="Cruise"))      # + the ring lap        # 2026-12-21 speed rules
        for k in set(OLD.ACTIONS) | set(OLD.RP_ACTIONS) | set(OLD.SYSTEM_ACTIONS) | {"x", None}:
            self.assertEqual(NEW.is_rp(k), OLD.is_rp(k), k)
        for name in ("clean_name", "name_key", "private_key", "owner_of"):
            for v in ("Bob", " b\u3000o b ", None, SID, "pk:" + "a" * 32):
                self.assertEqual(getattr(NEW, name)(v), getattr(OLD, name)(v))
        self.assertEqual(NEW.app_ref("a" * 32), OLD.app_ref("a" * 32))

    def test_bet_branch_is_explicit(self):
        with open(os.path.join(HERE, "evo_actions.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('if action in ("bet_accept", "bet_decline", "bet_cancel"):', src)
        self.assertEqual(NEW.validate("bet_accept", {"bet": "0123456789"}), ("bet_accept", {"bet": "0123456789"}))
        # a kind of ACTIONS without a branch is refused, never read as a bet id
        NEW.ACTIONS["zz_test_kind"] = "Test"
        try:
            with self.assertRaises(ValueError) as cm:
                NEW.validate("zz_test_kind", {"bet": "0123456789"})
            self.assertEqual(str(cm.exception), "unknown action")
            OLD.ACTIONS["zz_test_kind"] = "Test"
            self.assertEqual(OLD.validate("zz_test_kind", {"bet": "0123456789"})[1], {"bet": "0123456789"})
        finally:
            NEW.ACTIONS.pop("zz_test_kind", None)
            OLD.ACTIONS.pop("zz_test_kind", None)

    def test_unknown_website_kind_is_not_a_bust(self):
        NEW.SYSTEM_ACTIONS["zz_sys"] = "Test"
        try:
            with self.assertRaises(ValueError) as cm:
                NEW.validate("zz_sys", {"target": "Bob", "target_pk": "a" * 32, "stars": 2})
            self.assertEqual(str(cm.exception), "unknown action")
        finally:
            NEW.SYSTEM_ACTIONS.pop("zz_sys", None)


NEW_DRIVER = {
    "rent_car": [({"car": "ks_toyota_supra_mkiv", "x": 1}, {"car": "ks_toyota_supra_mkiv"}),
                 ({"car": "Toyota Supra"}, "pick a car")],
    "fake_plate": [({"car": "ks_toyota_supra_mkiv", "on": True}, {"car": "ks_toyota_supra_mkiv", "on": True}),
                   ({"car": "ks_toyota_supra_mkiv", "on": False}, {"car": "ks_toyota_supra_mkiv", "on": False}),
                   ({"car": "ks_toyota_supra_mkiv", "on": 1}, "fit or remove the plate"),
                   ({"car": "", "on": True}, "pick a car")],
    "impound_release": [({"car": "ks_toyota_supra_mkiv", "on": True}, {"car": "ks_toyota_supra_mkiv"}),
                        ({}, "pick a car")],
    "prog_show": [({"scenes": ["ta", "jobs", "ta", "clean"], "clean_public": True, "cars": ["ks_a"], "frame": "ta"},
                   {"scenes": ["ta", "jobs", "clean"], "clean_public": True}),
                  ({"scenes": []}, {"scenes": []}),
                  ({"scenes": ["ta", "jobs", "clean", "drag"]}, "pick up to 3 scenes"),
                  ({"scenes": ["TA"]}, "pick up to 3 scenes"), ({}, "pick up to 3 scenes"),
                  ({"scenes": ["ta"], "clean_public": "yes"}, "pick yes or no"),
                  ({"scenes": ["ta"], "cars": ["a", "b", "c", "d"]}, "pick up to 3 cars"),
                  ({"scenes": ["ta"], "frame": "X"}, "pick a frame")],
    "crew_look": [({"shape": "shield", "glyph": "bolt", "c1": 0, "c2": 15.0},
                   {"shape": "shield", "glyph": "bolt", "c1": 0, "c2": 15}),
                  ({"shape": "circle", "glyph": "bolt", "c1": 0, "c2": 1}, "pick a shape and a symbol"),
                  ({"shape": "hex", "glyph": "bolt", "c1": True, "c2": 1}, "pick two colours"),
                  ({"shape": "hex", "glyph": "bolt", "c1": 16, "c2": 1}, "pick two colours"),
                  ({"shape": "hex", "glyph": "bolt", "c1": 1.5, "c2": 1}, "pick two colours")],
    "crew_text": [({"field": "notice", "text": "Meet at 8\nbring snacks"},
                   {"field": "notice", "text": "Meet at 8\nbring snacks"}),
                  ({"field": "motto", "text": "x"}, "pick the description, the rules or the notice"),
                  ({"field": "desc", "text": "x" * 601}, "a crew text is at most 600 characters"),
                  ({"field": "desc", "text": "\u4e00" * 500}, "too long: 1,500 bytes of 1,400"),
                  ({"field": "desc", "text": "zero\u200bwidth"}, "that text has a character that is not allowed"),
                  ({"field": "desc", "text": "soft\u00adhyphen"}, "that text has a character that is not allowed"),
                  ({"field": "desc", "text": "bidi\u202e"}, "that text has a character that is not allowed"),
                  ({"field": "desc", "text": "tab\there"}, "that text has a character that is not allowed"),
                  ({"field": "rules", "text": "private\ue000use"}, "that text has a character that is not allowed"),
                  ({"field": "rules", "text": "line\u2028sep"}, "that text has a character that is not allowed"),
                  ({"field": "rules", "text": ""}, {"field": "rules", "text": ""}),
                  ({"field": "desc", "text": 5}, "a crew text is at most 600 characters")],
    "crew_profile": [({"specs": ["drift", "touge", "drift"], "focus": "Nordschleife nights", "langs": ["en", "nl"],
                       "tone": "casual"},
                      {"specs": ["drift", "touge"], "focus": "Nordschleife nights", "langs": ["en", "nl"],
                       "tone": "casual"}),
                     ({}, {}), ({"tone": ""}, {"tone": ""}),
                     ({"specs": ["drift", "touge", "meets", "street"]}, "pick up to 3 things your crew is about"),
                     ({"specs": ["rally"]}, "pick up to 3 things your crew is about"),
                     ({"focus": "x" * 25}, "a focus is at most 24 characters"),
                     ({"langs": ["xx"]}, "pick up to 3 languages"), ({"tone": "angry"}, "pick a tone")],
    "crew_rename": [({"name": "Night  Shift", "tag": "ns"}, {"name": "Night Shift", "tag": "NS"}),
                    ({"name": "N", "tag": ""}, "a crew name is 3 to 24 letters, digits, spaces or ' & . ! -, "
                                                "starting with a letter or digit")],
    "crew_setup": [({"titles": {"founder": "Boss", "member": "Crew"}, "members_events": True,
                     "recruiters_review": False, "trial_days": 7, "trial_auto": True, "prize_share": "top"},
                    {"titles": {"founder": "Boss", "member": "Crew"}, "members_events": True,
                     "recruiters_review": False, "trial_days": 7, "trial_auto": True, "prize_share": "top"}),
                   ({}, {}),
                   ({"titles": {"trial": "x"}}, "rank titles: founder, leader, officer, recruiter and member"),
                   ({"titles": {"founder": "x" * 17}}, "a rank title is at most 16 characters"),
                   ({"trial_days": 5}, "a trial is 0, 3, 7 or 14 days"),
                   ({"trial_days": True}, "a trial is 0, 3, 7 or 14 days"),
                   ({"prize_share": "all"}, "pick how a stake is shared: split or top"),
                   ({"trial_auto": "yes"}, "pick yes or no")],
    "crew_role": [({"to": " Bob ", "role": "officer"}, {"to": "Bob", "role": "officer"}),
                  ({"to": "Bob", "role": "founder"}, "pick a rank"), ({"to": "", "role": "member"}, "pick a driver")],
    "crew_lead": [({"to": "Bob"}, {"to": "Bob"}), ({"to": "x" * 41}, "pick a driver")],
    "crew_review": [({"to": "Bob", "ok": False}, {"to": "Bob", "ok": False}), ({"to": "Bob", "ok": 0}, "pick yes or no")],
    "crew_report": [({"crew": "0123456789", "why": "event", "ch": "abcdef0123"},
                     {"crew": "0123456789", "why": "event", "ch": "abcdef0123"}),
                    ({"crew": "0123456789", "why": "name", "ch": "zz"}, {"crew": "0123456789", "why": "name"}),
                    ({"crew": "0123456789", "why": "event"}, "pick the event"),
                    ({"crew": "x", "why": "name"}, "that crew no longer exists"),
                    ({"crew": "0123456789", "why": "rude"}, "pick a reason")],
    "crew_pref": [({"named": True, "invites": "none", "scout": False, "block": ["0123456789", "0123456789"]},
                   {"named": True, "scout": False, "invites": "none", "block": ["0123456789"]}),
                  ({}, {}), ({"invites": "some"}, "pick who may invite you"),
                  ({"block": ["%010d" % i for i in range(21)]}, "block up to 20 crews"),
                  ({"block": ["x"]}, "block up to 20 crews"), ({"named": 1}, "pick yes or no")],
    "crew_rules": [({"mode": "open", "review": True}, {"mode": "open", "gate": "all", "reqs": [], "review": True}),
                   ({"mode": "open", "review": "yes"}, "review is yes or no")],
    "crew_join": [({"crew": "0123456789", "note": "hi, I drive most evenings"},
                   {"crew": "0123456789", "note": "hi, I drive most evenings"}),
                  ({"crew": "0123456789", "note": ""}, {"crew": "0123456789"}),
                  ({"crew": "0123456789", "note": "x" * 121}, "a note is at most 120 characters"),
                  ({"crew": "0123456789", "note": "a\u200bb"}, "that text has a character that is not allowed")],
    "crew_withdraw": [({"crew": "0123456789", "note": "x"}, {"crew": "0123456789"})],
    "crew_leave": [({"successor": " Bob "}, {"successor": "Bob"}), ({"successor": ""}, {}),
                   ({"successor": "x" * 41}, "pick a driver")],
    "ch_create": [
        ({"fmt": "time", "route": "TIMEATTACK:1001", "target": 252300, "mode": "best", "attempts": 3,
          "start": "2027-01-17 20:00", "mins": 120, "scope": "public", "prize": 1000, "title": "Beat me", "x": None},
         {"fmt": "time", "route": "TIMEATTACK:1001", "target": 252300, "mode": "best", "attempts": 3,
          "start": "2027-01-17 20:00", "mins": 120, "scope": "public", "prize": 1000, "title": "Beat me"}),
        ({"fmt": "duel", "route": "SPRINT:a-b", "to": " Bob ", "kind": "time", "stake": 500, "start": 1799953200,
          "mins": 60}, {"fmt": "duel", "route": "SPRINT:a-b", "start": 1799953200, "mins": 60, "to": "Bob",
                        "kind": "time", "stake": 500}),
        ({"fmt": "count", "route": "TIMEATTACK:1001", "count": 3, "target": 0, "winners": 2, "mode": "first",
          "scope": "invite", "invite": ["Bob", " Al "]},
         {"fmt": "count", "route": "TIMEATTACK:1001", "count": 3, "mode": "first", "winners": 2, "scope": "invite",
          "invite": ["Bob", "Al"]}),
        ({"fmt": "cruise", "wps": [[1.04, 2], {"x": -3, "z": 4}], "start": "2027-01-17 20:00:00", "mins": 60,
          "scope": "crews", "crews": ["0123456789", "0123456789", "abcdefabcd"], "theme": "bring a 90s car",
          "desc": "line one\nline two"},
         {"fmt": "cruise", "start": "2027-01-17 20:00:00", "mins": 60, "scope": "crews",
          "wps": [[1.0, 2.0], [-3.0, 4.0]], "crews": ["0123456789", "abcdefabcd"], "theme": "bring a 90s car",
          "desc": "line one\nline two"}),
        ({"fmt": "meet", "x": 0, "z": 0, "mins": 30}, {"fmt": "meet", "mins": 30, "x": 0.0, "z": 0.0}),
        ({"fmt": "goal", "metric": "deliveries", "per_head": 3, "days": 7, "scope": "crew"},
         {"fmt": "goal", "days": 7, "scope": "crew", "metric": "deliveries", "per_head": 3}),
        ({"fmt": "vs", "vs": "0123456789", "kind": "counter", "metric": "finishes", "n": 4, "stake": 0, "days": 2},
         {"fmt": "vs", "days": 2, "kind": "counter", "stake": 0, "metric": "finishes", "vs": "0123456789", "n": 4}),
        ({"fmt": "time", "route": "TIMEATTACK:1001", "with_me": True, "no_dnf": False, "class": "race", "fee": 50},
         {"fmt": "time", "route": "TIMEATTACK:1001", "with_me": True, "no_dnf": False, "class": "race", "fee": 50}),
        ({"fmt": "drag"}, "pick a challenge type"), ({}, "pick a challenge type"),
        ({"fmt": "time", "route": "1001"}, "pick a route from the list"),
        ({"fmt": "time", "target": True}, "pick a target time"), ({"fmt": "time", "target": 1.5}, "pick a target time"),
        ({"fmt": "count", "count": 11}, "a count is 2 to 10 finishes"),
        ({"fmt": "time", "mode": "last"}, "pick who wins: the first or the best"),
        ({"fmt": "route", "winners": 11}, "1 to 10 winners"), ({"fmt": "route", "attempts": 2}, "attempts are all, 1 or 3"),
        ({"fmt": "route", "start": "tomorrow"}, "pick a start time"),
        ({"fmt": "route", "start": "2027-01-17T20:00"}, "pick a start time"),
        ({"fmt": "route", "mins": 14}, "pick how long it runs"),
        ({"fmt": "route", "mins": 7 * 1440 + 1}, "pick how long it runs"),
        ({"fmt": "goal", "days": 15}, "pick how many days it runs"),
        ({"fmt": "route", "scope": "all"}, "pick who can enter"),
        ({"fmt": "route", "invite": ["a", "b", "c", "d", "e", "f"]}, "invite up to 5 drivers"),
        ({"fmt": "route", "invite": "Bob"}, "invite up to 5 drivers"),
        ({"fmt": "duel", "to": "x" * 41}, "pick a driver"), ({"fmt": "duel", "kind": "drift"}, "pick what decides it"),
        ({"fmt": "route", "prize": 100001}, "a prize is a whole number of euros"),
        ({"fmt": "duel", "stake": "500"}, "a stake is a whole number of euros"),
        ({"fmt": "route", "title": "x" * 61}, "a title is at most 60 characters"),
        ({"fmt": "meet", "x": 1}, "x and z are game metres"), ({"fmt": "meet", "x": 1, "z": 1e6}, "x and z are game metres"),
        ({"fmt": "cruise", "wps": [[0, 0]] * 9}, "a cruise has up to 8 waypoints"),
        ({"fmt": "cruise", "wps": [[0]]}, "a waypoint is x and z in game metres"),
        ({"fmt": "counter", "metric": "fines"}, "pick what to count"),
        ({"fmt": "crews", "crews": []}, "pick a challenge type"),
        ({"fmt": "meet", "crews": ["0123456789", "1123456789", "2123456789", "3123456789"]}, "pick up to 3 crews"),
        ({"fmt": "vs", "vs": "Crew A"}, "pick a crew"), ({"fmt": "vs", "n": 5}, "a roster is 2 to 4 drivers"),
        ({"fmt": "meet", "theme": "x" * 81}, "a theme is at most 80 characters"),
        ({"fmt": "meet", "desc": "a\nb\nc\nd"}, "a description is at most 200 characters and 3 lines"),
        ({"fmt": "meet", "desc": "x" * 201}, "a description is at most 200 characters and 3 lines"),
        ({"fmt": "time", "fee": 2001}, "coming in a later update"),
        ({"fmt": "time", "with_me": "yes"}, "coming in a later update"),
    ],
    "ch_cancel": [({"ch": "em_0123456789"}, {"ch": "em_0123456789"}), ({"ch": "pk_0123456789"},
                                                                       "that challenge no longer exists")],
    "ch_enter": [({"ch": "0123456789", "x": 1}, {"ch": "0123456789"})],
    "ch_leave": [({"ch": "0123456789"}, {"ch": "0123456789"}), ({}, "that challenge no longer exists")],
    "ch_accept": [({"ch": "0123456789", "stake": 5}, {"ch": "0123456789"})],
    "ch_decline": [({"ch": "0123456789"}, {"ch": "0123456789"})],
    "ch_rsvp": [({"ch": "0123456789", "going": True}, {"ch": "0123456789", "going": True}),
                ({"ch": "0123456789", "going": "yes"}, "going or not going")],
    "ch_roster": [({"ch": "0123456789", "names": ["Bob", " Al "]}, {"ch": "0123456789", "names": ["Bob", "Al"]}),
                  ({"ch": "0123456789", "names": []}, "pick 1 to 4 drivers"),
                  ({"ch": "0123456789", "names": ["a", "b", "c", "d", "e"]}, "pick 1 to 4 drivers")],
    "ch_fund": [({"ch": "0123456789", "amount": 500}, {"ch": "0123456789", "amount": 500}),
                ({"ch": "0123456789", "amount": 0}, "an amount is a whole number of euros"),
                ({"ch": "0123456789", "amount": True}, "an amount is a whole number of euros")],
    "ch_prefs": [({"like": ["social", "crew", "social"], "hide": ["economic"], "len": "short",
                   "fav": ["TIMEATTACK:1001", "TIMEATTACK:1001"], "rivals": False, "public": True, "invites": "crew"},
                  {"like": ["social", "crew"], "hide": ["economic"], "len": "short", "fav": ["TIMEATTACK:1001"],
                   "rivals": False, "public": True, "invites": "crew"}),
                 ({}, {}), ({"like": ["fun"]}, "pick up to 3 kinds of challenge"),
                 ({"len": "long"}, "pick short or any"),
                 ({"fav": ["A:1", "B:2", "C:3", "D:4"]}, "pick a route from the list"),
                 ({"fav": ["AB:1", "AB:2", "AB:3", "AB:4"]}, "pick up to 3 routes"),
                 ({"invites": "all"}, "pick who may invite you"), ({"public": None, "rivals": 1}, "pick yes or no")],
}

NEW_SYSTEM = {
    "rp_car_use": [({"pieces": [piece(), piece(car="  BMW   M4 GT3 Evo ", km=12.345, rules=False, sq=["1:2"], unc=[]),
                                piece(mv=99999)]},
                    {"pieces": [piece(), dict(piece(car="BMW M4 GT3 Evo"), km=12.35, rules=False, sq=["1:2"],
                                              unc=[])]}),
                   ({"pieces": [piece()] * 7}, "1 to 6 car pieces"), ({"pieces": []}, "1 to 6 car pieces"),
                   ({"pieces": [piece(car="")]}, "no valid car piece"), ({}, "1 to 6 car pieces")],
    "ch_att": [({"ch": "0123456789", "mins": 11, "active": 0, "first": 1799952960, "last": 1799954040, "wp": 0,
                 "done": 0, "final": False},
                {"ch": "0123456789", "mins": 11, "active": 0, "first": 1799952960, "last": 1799954040, "wp": 0,
                 "done": 0, "final": False}),
               ({"ch": "0123456789", "mins": 11, "first": 1799952960, "last": 1799954040},
                {"ch": "0123456789", "mins": 11, "active": 0, "first": 1799952960, "last": 1799954040, "wp": 0,
                 "done": 0, "final": False}),
               ({"ch": "0123456789", "mins": 11, "first": 1799952960, "last": 1799952000}, "bad attendance line"),
               ({"ch": "0123456789", "mins": 11, "active": 12, "first": 1799952960, "last": 1799954040},
                "bad attendance line"),
               ({"ch": "0123456789", "mins": 11, "first": 1799952960, "last": 1799954040, "done": 5},
                "bad attendance line"),
               ({"ch": "0123456789", "mins": 11, "first": 1799952960, "last": 1799954040, "wp": 9}, "bad attendance line"),
               ({"ch": "0123456789", "mins": 11, "first": 1799952960, "last": 1799954040, "final": 1},
                "bad attendance line"),
               ({"ch": "x", "mins": 11, "first": 1799952960, "last": 1799954040}, "that challenge no longer exists")],
    "rp_drift": [({"runs": [{"t0": 1799952960, "t1": 1799953000, "score": 12345, "ang": 35.27, "slip": 40, "vmax": 98.04,
                             "sq": "12:-3"}]},
                  {"runs": [{"t0": 1799952960, "t1": 1799953000, "score": 12345, "ang": 35.3, "slip": 40.0,
                             "vmax": 98.0, "sq": "12:-3"}]}),
                 ({"runs": []}, "1 to 20 drift runs"),
                 ({"runs": [{"t0": 1799952960, "t1": 1799953601, "score": 1, "ang": 1, "slip": 1, "vmax": 1,
                             "sq": "1:1"}]}, "bad drift run"),
                 ({"runs": [{"t0": 1799952960, "t1": 1799953000, "score": 1, "ang": 181, "slip": 1, "vmax": 1,
                             "sq": "1:1"}]}, "bad drift run"),
                 ({"runs": [{"t0": 1799952960, "t1": 1799953000, "score": 1, "ang": 1, "slip": 1, "vmax": 1,
                             "sq": "1000:1"}]}, "bad drift run")],
    "rp_plate": [({"target": " Driver  B ", "target_pk": "0" * 32, "car": " Toyota  Supra MKIV "},
                  {"target": "Driver B", "target_pk": "0" * 32, "car": "Toyota Supra MKIV"}),
                 ({"target": "Driver B", "target_pk": "0" * 32}, {"target": "Driver B", "target_pk": "0" * 32,
                                                                  "car": ""}),
                 ({"target": "Driver B", "target_pk": "0" * 32, "car": 5},
                  {"target": "Driver B", "target_pk": "0" * 32, "car": ""}),
                 ({"target": "", "target_pk": "0" * 32}, "pick a driver"),
                 ({"target": "B", "target_pk": "0" * 31}, "pick a driver")],
}


class TestNewKinds(unittest.TestCase):
    def check(self, table, fn):
        for kind, cases in table.items():
            for params, want in cases:
                got = outcome(fn, kind, params)
                if isinstance(want, str):
                    self.assertEqual(got, ("err", want), (kind, params))
                else:
                    self.assertEqual(got, ("ok", (kind, want)), (kind, params))
                    self.assertEqual(list(got[1][1]), list(want), (kind, params))          # the key order too
                    self.assertEqual(outcome(fn, kind, got[1][1]), got, (kind, "fed back"))
                    json.dumps(got[1][1])

    def test_driver_kinds(self):
        self.check(NEW_DRIVER, NEW.validate)
        self.check(NEW_DRIVER, NEW.validate_user)
        for kind in NEW_DRIVER:
            self.assertIn(kind, NEW.ACTIONS)
            self.assertFalse(NEW.is_rp(kind), kind)

    def test_website_kinds(self):
        self.check(NEW_SYSTEM, NEW.validate)
        for kind, cases in NEW_SYSTEM.items():
            self.assertIn(kind, NEW.SYSTEM_ACTIONS)
            self.assertTrue(NEW.is_rp(kind))
            for params, _want in cases:
                self.assertEqual(outcome(NEW.validate_user, kind, params), ("err", "unknown action"))

    def test_labels(self):
        want = {"rent_car": "Rent a car for today", "prog_show": "Choose what your card shows",
                "ch_create": "Make a challenge", "ch_cancel": "Cancel a challenge", "ch_enter": "Enter a challenge",
                "ch_leave": "Leave a challenge", "ch_accept": "Accept a challenge", "ch_decline": "Decline a challenge",
                "ch_rsvp": "Going to an event / Check in", "ch_roster": "Pick a crew roster",
                "ch_fund": "Add to a bounty", "ch_prefs": "Challenge picks", "crew_look": "Crew emblem",
                "crew_text": "Crew text", "crew_profile": "Crew profile", "crew_rename": "Rename crew",
                "crew_setup": "Crew ranks", "crew_role": "Change rank", "crew_lead": "Make Founder",
                "crew_review": "Answer application", "crew_report": "Report crew", "crew_pref": "Crew settings"}
        for k, v in want.items():
            self.assertEqual(NEW.ACTIONS[k], v)
        self.assertEqual({k: NEW.SYSTEM_ACTIONS[k] for k in ("rp_car_use", "ch_att", "rp_drift")},
                         {"rp_car_use": "Car driven", "ch_att": "Event attended", "rp_drift": "Drift runs"})
        for k in ("ch_confirm", "ch_vote", "ch_checkin", "crew_event", "crew_att", "crew_vs", "car_use", "drift"):
            self.assertNotIn(k, NEW.ACTIONS)
            self.assertNotIn(k, NEW.SYSTEM_ACTIONS)
            self.assertEqual(outcome(NEW.validate, k, {"ch": "0123456789"}), ("err", "unknown action"))

    def test_rp_fine_keeps_the_site_car(self):
        base = {"cam_id": "cam_12", "kind": "fixed", "speed": 87.0, "limit": 70}
        self.assertEqual(NEW.validate("rp_fine", dict(base, car=" Toyota  Supra MKIV "))[1],
                         dict(base, car="Toyota Supra MKIV"))
        self.assertEqual(NEW.validate("rp_fine", dict(base, car=None))[1], dict(base, car=""))
        self.assertEqual(NEW.validate("rp_fine", dict(base, car="x" * 60))[1], dict(base, car="x" * 48))
        self.assertEqual(NEW.validate("rp_fine", dict(base, car="a\x00b"))[1], dict(base, car=""))
        self.assertEqual(NEW.validate("rp_fine", base)[1], base)
        self.assertNotIn("car", NEW.validate("rp_fine", base)[1])

    def test_pieces_match_the_engine_rule(self):
        path = os.path.join(HERE, "evo_cars.py")
        if not os.path.exists(path):
            self.skipTest("no evo_cars.py")
        EC = _load(path, "evo_cars_ta62")
        with open(os.path.join(HERE, "fixtures62", "cars_pieces.json"), encoding="utf-8") as f:
            fx = json.load(f)
        cases = [fx["piece_full"], fx["piece_cars_only"]] + [b["piece"] for b in fx["bad"]]
        base = fx["piece_full"]
        for k, vals in (("car", ["", " x ", "a  b", "x" * 48, "x" * 49, 5, None, "\uff21", "a\tb"]),
                        ("from", [base["to"] - 1, 1.7e9, True, "1", base["from"] + 0.5]),
                        ("mv", [0, -1, 1830, 1831, 1.0, None]), ("id", ["", None, "a b", "x" * 60, "x" * 61]),
                        ("km", [0, -0.001, 1e9, "1", True, float("nan")]), ("duty", [0, 10 ** 6, -1]),
                        ("rules", [True, 0, None]), ("sq", [[], ["1:1"] * 30, ["1:1"] * 31, "1:1", [None]]),
                        ("sil", [0, 86400, 86401, -1]),
                        ("unc", [[], [base["from"] - 60], [base["from"] - 61], [base["to"] + 1], [1] * 6])):
            for v in vals:
                cases.append(dict(base, **{k: v}))
        for c in cases:
            self.assertEqual(NEW.clean_piece(c), EC.clean_piece(c), c)

    def test_body_caps(self):
        big = {"fmt": "cruise", "route": "TIMEATTACK:" + "a" * 40, "start": "2027-01-17 20:00:00", "mins": 120,
               "scope": "crews", "crews": ["0123456789", "1123456789", "2123456789"], "title": "t" * 60,
               "theme": "h" * 80, "desc": "d" * 200, "invite": ["n" * 40] * 5,
               "wps": [[-99999.9, -99999.9]] * 8, "prize": 10000}
        op, out = NEW.validate("ch_create", big)
        self.assertLess(len(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")), 1000)
        wide = dict(big, desc="\u00e9" * 200, title="\u00e9" * 60)                     # 2-byte letters
        self.assertEqual(outcome(NEW.validate, "ch_create", wide), ("err", "that is too long: make it shorter"))
        ok = NEW.validate("crew_text", {"field": "desc", "text": "\u20ac" * 466 + "x" * 2})   # 1,400 bytes
        body = {"action": "crew_text", "cid": "0123456789abcdef", "params": ok[1]}       # raw UTF-8, as the app sends
        self.assertLess(len(json.dumps(body, ensure_ascii=False).encode("utf-8")), 2048)
        self.assertEqual(outcome(NEW.validate, "crew_text", {"field": "desc", "text": "\u20ac" * 467}),
                         ("err", "too long: 1,401 bytes of 1,400"))
        self.assertEqual(NEW.CAR_PIECES_MAX, 6)


class TestDescribe(unittest.TestCase):
    def test_lines(self):
        d = NEW.describe
        self.assertEqual(d("rent_car", {"car": "ks_bmw_m4_gt3"}), "Rent the ks_bmw_m4_gt3 for today")
        self.assertEqual(d("rp_car_use", {"pieces": [piece(), piece()]}), "Car seen: Toyota Supra MKIV (10 min) +1 more")
        self.assertEqual(d("rp_car_use", {"pieces": [piece()]}), "Car seen: Toyota Supra MKIV (10 min)")
        self.assertEqual(d("prog_show", {"scenes": ["ta", "jobs", "clean"], "clean_public": True}),
                         "Card: time attack, jobs, clean driving")
        self.assertEqual(d("prog_show", {"scenes": []}), "Card: nothing")
        self.assertEqual(d("rp_drift", {"runs": [{}] * 6}), "Drift runs: 6 signed")
        self.assertEqual(d("ch_create", {"fmt": "time", "route": "TIMEATTACK:adenau_bergab", "target": 252300,
                                         "prize": 1000}),
                         "Make a challenge: Beat 4:12.3 on adenau bergab (€1,000 prize)")
        self.assertEqual(d("ch_create", {"fmt": "duel", "route": "SPRINT:1001", "to": "Bob", "stake": 500}),
                         "Make a challenge: Duel Bob on 1001 (€500 stake)")
        self.assertEqual(d("ch_create", {"fmt": "count", "route": "SPRINT:x", "count": 3}),
                         "Make a challenge: Finish x 3 times")
        self.assertEqual(d("ch_create", {"fmt": "meet", "title": "Sunday meet"}),
                         "Make a challenge: Meet event: Sunday meet")
        self.assertEqual(d("ch_create", {"fmt": "time", "route": "SPRINT:x", "target": 45600}),
                         "Make a challenge: Beat 45.6 on x")
        self.assertEqual(d("ch_rsvp", {"ch": "0123456789", "going": False}), "Going to an event / Check in: not going")
        self.assertEqual(d("ch_fund", {"ch": "0123456789", "amount": 2500}), "Add to a bounty: €2,500")
        self.assertEqual(d("ch_roster", {"ch": "0123456789", "names": ["A", "B"]}), "Pick a crew roster: A, B")
        self.assertEqual(d("ch_cancel", {"ch": "0123456789"}), "Cancel a challenge")
        self.assertEqual(d("ch_att", {"mins": 11}), "Event attended: 11 min")
        self.assertEqual(d("crew_role", {"to": "Bob", "role": "officer"}), "Change rank: Bob to officer")
        self.assertEqual(d("crew_review", {"to": "Bob", "ok": True}), "Answer application: Bob (yes)")
        self.assertEqual(d("crew_rename", {"name": "Night Shift", "tag": "NS"}), "Rename crew: Night Shift [NS]")
        self.assertEqual(d("crew_look", {"shape": "hex", "glyph": "bolt"}), "Crew emblem: hex, bolt")
        self.assertEqual(d("fake_plate", {"car": "ks_x", "on": True}), "Fake plate: fit to the ks_x")
        self.assertEqual(d("fake_plate", {"car": "ks_x", "on": False}), "Fake plate: remove from the ks_x")
        self.assertEqual(d("impound_release", {"car": "ks_x"}), "Release from impound: ks_x")
        self.assertEqual(d("rp_plate", {"target": "Driver B", "target_pk": "0" * 32, "car": ""}),
                         "Plate check: Driver B")
        for kind, cases in list(NEW_DRIVER.items()) + list(NEW_SYSTEM.items()):
            for params, want in cases:
                if not isinstance(want, str):
                    line = d(kind, want)
                    self.assertIsInstance(line, str)
                    self.assertNotIn("0" * 32, line)                      # never a key in a label


class TestBuckets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)

    def test_table(self):
        self.assertEqual(NEW.BUCKETS["light"], (1, 10))
        self.assertEqual(NEW.LIGHT_KINDS, ("ch_rsvp", "ch_prefs"))
        self.assertEqual(NEW.bucket("ch_rsvp"), "light")
        self.assertEqual(NEW.bucket("ch_prefs"), "light")
        for k in ("ch_create", "ch_enter", "crew_look", "crew_text", "rent_car", "buy_car", "prog_show", "fake_plate"):
            self.assertEqual(NEW.bucket(k), "main", k)
        for k in ("rp_job", "rp_fine", "rp_cells", "rp_car_use", "ch_att", "rp_plate", "rp_drift"):
            self.assertEqual(NEW.bucket(k), "rp", k)

    def test_light_bucket_apart_from_the_40(self):
        q = NEW.queue(os.path.join(self.tmp.name, "q.json"))
        t = time.time()
        q.submit(SID, "rent_car", {"car": "ks_bmw_m4_gt3"}, now=t)                  # main: 1 open
        with self.assertRaises(ValueError) as cm:
            q.submit(SID, "ch_enter", {"ch": "0123456789"}, now=t + 1)
        self.assertEqual(str(cm.exception), "one action at a time: wait for the previous one to finish")
        q.submit(SID, "ch_rsvp", {"ch": "0123456789", "going": True}, now=t + 2)     # the light bucket is apart
        with self.assertRaises(ValueError) as cm:
            q.submit(SID, "ch_prefs", {"len": "any"}, now=t + 3)
        self.assertEqual(str(cm.exception), "one at a time: wait for the last one to finish")
        q.submit(OTHER, "ch_prefs", {"len": "any"}, now=t + 3)                       # another driver
        q.submit("pk:" + NEW.private_key(OTHER), "rent_car", {"car": "ks_bmw_m4_gt3"}, now=t + 4)
        data = q._load()
        for i in data["items"]:
            i["status"] = "done"
        q._save(data)
        for n in range(8):                                                           # 10 a day in all
            q.submit(SID, "ch_rsvp", {"ch": "0123456789", "going": n % 2 == 0}, now=t + 10 + n)
            data = q._load()
            data["items"][-1]["status"] = "done"
            q._save(data)
        q.submit(SID, "ch_prefs", {"len": "short"}, now=t + 30)
        data = q._load()
        data["items"][-1]["status"] = "done"
        q._save(data)
        with self.assertRaises(ValueError) as cm:
            q.submit(SID, "ch_rsvp", {"ch": "0123456789", "going": True}, now=t + 40)
        self.assertEqual(str(cm.exception), "daily limit reached for check-ins and challenge picks")
        q.submit(SID, "ch_enter", {"ch": "0123456789"}, now=t + 41)                  # the main bucket still has room
        q.submit(SID, "rp_fine", {"cam_id": "c", "speed": 80, "limit": 70}, now=t + 42)   # and the roleplay one
        with self.assertRaises(ValueError) as cm:
            q.submit(SID, "rp_car_use", {"pieces": [piece()]}, now=t + 43)
        self.assertEqual(str(cm.exception), "unknown action")                         # website kinds: never a driver

    @unittest.skipIf(OLD is None, "the frozen 6.1 evo_actions.py is not here")
    def test_61_kinds_queue_exactly_as_61(self):
        a, b = NEW.queue(os.path.join(self.tmp.name, "a.json")), OLD.queue(os.path.join(self.tmp.name, "b.json"))
        t = time.time()
        steps = [(SID, "buy_car", {"car": "ks_a"}), (SID, "sell_car", {"car": "ks_a"}),
                 (SID, "rp_job", {"job_id": "j", "secs": 5, "km": 1}), (SID, "rp_fine", {"cam_id": "c", "speed": 80,
                                                                                         "limit": 70}),
                 (OTHER, "bet_offer", {"to": "Bob", "stake": 5}), ("pk:" + NEW.private_key(SID), "plate", {"text": "A"}),
                 (SID, "rp_course", {"secs": 5}), (SID, "rp_fuel", {"litres": 5}), (SID, "rp_job", {"job_id": "k",
                                                                                                  "secs": 5, "km": 1}),
                 ("x", "buy_car", {"car": "ks_a"}), (SID, "rp_cells", {"cells": ["1:1"]}), (SID, "nope", {})]
        for n, (who, act, params) in enumerate(steps):
            ra, rb = outcome(a.submit, who, act, params, t + n), outcome(b.submit, who, act, params, t + n)
            self.assertEqual(ra, rb, (who, act))
            if n == 4:
                for q in (a, b):
                    data = q._load()
                    data["items"][0]["status"] = "done"
                    q._save(data)
        with open(a.path, encoding="utf-8") as f1, open(b.path, encoding="utf-8") as f2:
            fa, fb = json.load(f1), json.load(f2)
        days, _at = fa.pop("days"), fa.pop("days_at")            # 21/12: the submit times of the day limits, on top
        self.assertEqual({o: {k: len(v) for k, v in d.items()} for o, d in days.items()},
                         {NEW.private_key(SID): {"main": 2, "rp": 3}, NEW.private_key(OTHER): {"main": 1}})
        self.assertEqual(fa, fb)
        self.assertEqual(a.mine_owner(NEW.private_key(SID)), b.mine_owner(OLD.private_key(SID)))

    def test_listed_website_items(self):
        q = NEW.queue(os.path.join(self.tmp.name, "s.json"))
        who = "pk:" + NEW.private_key(SID)
        q.submit_system(who, "rp_plate", {"target": "Driver B", "target_pk": "0" * 32, "car": ""})
        q.submit_system(who, "rp_bust", {"target": "Driver B", "target_pk": "0" * 32, "stars": 2})
        q.submit_system(who, "rp_car_use", {"pieces": [piece()]})
        q.submit_system(who, "ch_att", {"ch": "0123456789", "mins": 3, "first": 1799952960, "last": 1799953000})
        got = [i["action"] for i in q.mine_owner(NEW.private_key(SID))]
        self.assertEqual(got, ["rp_bust", "rp_plate"])
        with self.assertRaises(ValueError):
            q.submit_system(who, "ch_rsvp", {"ch": "0123456789", "going": True})      # a driver kind


class FakeEngine:
    """The parts of evo_career apply_once uses, in a temp folder."""

    def __init__(self, d, people=None, entries=None, pause=None, dirty=True):
        self.d, self.appended, self.recomputes, self.pause = d, [], 0, pause
        self.LEDGER = os.path.join(d, "career_ledger.jsonl")
        self._entries = list(entries or [])
        self.people = people or {}
        if dirty:
            self._dirty_path = lambda: os.path.join(d, "career_board.json.dirty")

    @contextlib.contextmanager
    def locked(self):
        yield

    def all_entries(self):
        return list(self._entries)

    def config(self):
        return {}

    def compute(self, entries, c, names=None, now=None):
        if self.pause:
            raise RuntimeError("career paused: " + self.pause)
        return {"people": self.people}

    def check_action(self, result, c, sid, op, payload, now=None):
        self.checked = (sid, op, dict(payload))
        return {"sig": f"web|{op}|{len(self._entries)}", "type": op, "sid": sid, **payload}, f"ok {op}"

    def append_jsonl(self, path, entries, sync=False):
        self.appended += entries
        self._entries += entries

    def recompute(self, names=None, server="", now=None):
        self.recomputes += 1
        return True

    def private_key(self, sid):
        return NEW.private_key(sid)


class TestApplyOnce(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.people = {SID: {"driver": "Alice", "name_ts": "2026-12-01 10:00:00"},
                       OTHER: {"driver": "Bob", "name_ts": "2026-12-01 10:00:00"},
                       "7656119" + "8000000003": {"driver": "Hidden Hank", "name_ts": "2026-12-01 10:00:00"},
                       "7656119" + "8000000004": {"driver": "Twin", "name_ts": "2026-12-01 10:00:00"},
                       "7656119" + "8000000005": {"driver": "twin", "name_ts": "2026-12-01 10:00:00"}}

    def ec(self, **kw):
        return FakeEngine(self.tmp.name, people=self.people, **kw)

    def test_export_false_marks_dirty_and_skips_the_export(self):
        ec = self.ec()
        msg = NEW.apply_once(ec, SID, "rent_car", {"car": "ks_bmw_m4_gt3"}, ref="box|1|100", export=False)
        self.assertEqual(msg, "ok rent_car")
        self.assertEqual((len(ec.appended), ec.recomputes), (1, 0))
        self.assertTrue(os.path.exists(ec._dirty_path()))
        self.assertEqual(ec.appended[0]["ref"], "box|1|100")
        os.remove(ec._dirty_path())
        NEW.apply_once(ec, SID, "rent_car", {"car": "ks_bmw_m4_gt3"}, ref="box|2|100")
        self.assertEqual(ec.recomputes, 1)
        self.assertFalse(os.path.exists(ec._dirty_path()))

    def test_export_false_without_the_mark_exports(self):
        ec = self.ec(dirty=False)
        NEW.apply_once(ec, SID, "rent_car", {"car": "ks_bmw_m4_gt3"}, export=False)
        self.assertEqual(ec.recomputes, 1)

    def test_ref_dedupe_in_a_batch(self):
        ec = self.ec()
        for _ in range(2):                            # a re-sent box item inside one batch: applied once, no export
            self.assertEqual(NEW.apply_once(ec, SID, "ch_rsvp", {"ch": "0123456789", "going": True}, ref="box|7|1",
                                            export=False), "ok ch_rsvp")
        self.assertEqual((len(ec.appended), ec.recomputes), (1, 0))

    def test_cid_dedupe_for_website_kinds(self):
        ec = self.ec()
        who = "pk:" + NEW.private_key(SID)
        op, payload = NEW.validate("rp_car_use", {"pieces": [piece()], "cid": "0123456789abcdef"})
        self.assertEqual(payload["cid"], "0123456789abcdef")
        NEW.apply_once(ec, who, op, payload, export=False)
        NEW.apply_once(ec, who, op, payload, export=False)
        self.assertEqual(len(ec.appended), 1)
        self.assertEqual(ec.appended[0]["via"], "site")

    def test_pause_passes_through(self):
        ec = self.ec(pause="evo_cars")
        for export in (True, False):
            with self.assertRaises(RuntimeError) as cm:
                NEW.apply_once(ec, SID, "rent_car", {"car": "ks_bmw_m4_gt3"}, export=export)
            self.assertTrue(NEW.is_paused(cm.exception))
        self.assertEqual((ec.appended, ec.recomputes), ([], 0))
        self.assertFalse(NEW.is_paused(RuntimeError("boom")))
        self.assertFalse(NEW.is_paused(ValueError("career paused: x")))
        self.assertEqual(NEW.PAUSED, "the career is paused for a moment: nothing was done, try again in a few minutes")

    def test_ch_create_names(self):
        ec = self.ec()
        hidden = {"hidden hank"}.__contains__
        NEW.apply_once(ec, SID, "ch_create", {"fmt": "duel", "to": "BOB", "route": "SPRINT:1"},
                       hidden=lambda n: hidden(NEW.name_key(n)))
        self.assertEqual(ec.checked[2]["to"], "Bob")
        NEW.apply_once(ec, SID, "ch_create", {"fmt": "route", "invite": ["bob", " alice ", "Nobody"]})
        self.assertEqual(ec.checked[2]["invite"], ["Bob", "Alice", "Nobody"])     # unknown: the engine answers
        for params in ({"fmt": "duel", "to": "hidden  HANK"}, {"fmt": "route", "invite": ["Bob", "Hidden Hank"]}):
            with self.assertRaises(ValueError) as cm:
                NEW.apply_once(ec, SID, "ch_create", params, hidden=lambda n: hidden(NEW.name_key(n)))
            self.assertEqual(str(cm.exception), "no career under that name")
        with self.assertRaises(ValueError) as cm:
            NEW.apply_once(ec, SID, "ch_create", {"fmt": "duel", "to": "TWIN"})
        self.assertEqual(str(cm.exception), "more than one driver uses that name")
        n = len(ec.appended)
        NEW.apply_once(ec, SID, "bet_offer", {"to": "bob", "stake": 5})            # 6.1's lookup, unchanged
        self.assertEqual(ec.checked[2]["to"], "Bob")
        self.assertEqual(len(ec.appended), n + 1)
        NEW.apply_once(ec, SID, "crew_role", {"to": "hidden hank", "role": "member"},
                       hidden=lambda n: hidden(NEW.name_key(n)))                    # crew names: inside the crew
        self.assertEqual(ec.checked[2]["to"], "hidden hank")

    @unittest.skipIf(OLD is None, "the frozen 6.1 evo_actions.py is not here")
    def test_61_lookup_answers_the_same(self):
        hidden = {"hidden hank"}.__contains__
        for op, params in (("bet_offer", {"to": "bob", "stake": 5}), ("back", {"to": "TWIN", "stake": 5}),
                           ("crew_invite", {"to": "Hidden  Hank"}), ("bet_offer", {"to": "", "stake": 5}),
                           ("crew_invite", {"to": "nobody"})):
            got = []
            for mod in (NEW, OLD):
                ec = self.ec()
                r = outcome(mod.apply_once, ec, SID, op, dict(params), None, "", None, None,
                            lambda n: hidden(NEW.name_key(n)))
                got.append((r, getattr(ec, "checked", None), len(ec.appended), ec.recomputes))
            self.assertEqual(got[0], got[1], (op, params))


if __name__ == "__main__":
    unittest.main()
