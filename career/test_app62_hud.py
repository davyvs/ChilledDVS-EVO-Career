"""EVO app 6.2 HUD bar and toasts (2026-12-20, Builder B7, INTEGRATION_62 4.2 / 4.3): a test for each rule.

* the 3-pill rule: main, Next, then the first of drag > toast > car; the car pill hides while a drag pill or a Next
  item 1-3 shows and without a car; its colours (green, fg, muted: never amber or red), its name cut to 24 + "…";
  the widths (main 560, Next 420 with two pills, 340 with three, slot 3 340) at every scale;
* with no 6.2 data the bar is 6.1's, part for part (stage/evo_drift.py), and HUD_H / HUD_PAD / HUD_MAX_W are 6.1's;
* the Next pill: the live event (RPMode.live_pill) is item 1, then evo_menu2.next_items() by order, 6.1's contract,
  medal and "Done" in their places; "Events and challenges" filters items 1-8, never what 6.1 showed;
* the one toast queue: priority, 1 per 2 minutes and 8 a session, public 1 per 20 minutes and 3 a session, 2 per
  event, each key once, the borrowed-car toast once per car per day and 3 a day, the events filter, hold, the wait
  limit; never raises;
* the DAY PASS flash of a day pass (CareerView);
* a HudBar (hidden Tk) with the car pill: 3 pills inside the band.

No network, no game, nothing of this PC's app folder, no window on screen. Run from the stage62 folder:
    python -m unittest test_app62_hud -q
"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import types
import unittest
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_TMP = tempfile.TemporaryDirectory(prefix="evo62_b7_hud_")
os.environ["EVO_APP_HOME"] = os.path.join(_TMP.name, "EVO-App")      # before the import: never the real app folder
import evo_drift as ed  # noqa: E402

STAGE61 = os.path.join(os.path.dirname(HERE), "stage", "evo_drift.py")
_real_urlopen = urllib.request.urlopen
_TK, _ED61 = [], {}


def _no_network(*a, **kw):
    raise AssertionError("a test tried to use the real network")


def setUpModule():
    urllib.request.urlopen = _no_network


def tearDownModule():
    urllib.request.urlopen = _real_urlopen
    while _TK:
        _TK.pop().destroy()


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


class Hidden:
    def __enter__(self):
        import tkinter
        self.stack = contextlib.ExitStack()
        for p in (mock.patch.object(tkinter.Wm, "deiconify", lambda self: None),
                  mock.patch.object(ed.HudBar, "_click_through", lambda self: None),
                  mock.patch.object(ed, "_click_through", lambda win, alpha=235: None)):
            self.stack.enter_context(p)
        return self

    def __exit__(self, *exc):
        self.stack.close()


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def fake_measure(S):
    """~ a proportional font: 0.56 em per character (as stage test_evo_hud61)."""
    return lambda font, px, text: len(text) * px * S * (0.62 if font == "num" else 0.56)


def demo_career_hud(mod=ed, **kw):
    view = mod.CareerView("Chilled DVS")
    card = mod._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", [])
    view.feed(card, 1000.0)
    return view.hud(1000.0, card, 1000.0, "ok", "", **kw), card, view


DRIFT = {"active": True, "score": 8240, "mult": 1.4, "best": 12450}
DRAG = {"pill": {"head": "DRAG", "hcol": "#00e0ff", "text": "armed · launch when you want", "tcol": "#dddddd",
                 "lights": [True, True, True, False, False]}, "toasts": []}
CAR = ("YOUR CAR · BMW M4 GT3 Evo · REALISM +15 %", "ok")
SHORT_CAR = ("YOUR CAR · BMW M2 · +15 %", "ok")                 # short enough for any real font in 340 px
LONG_CAR = ("YOUR CAR · Toyota Sprinter Trueno 1600GT-Apex (AE86) · REALISM +15 %", "ok")


def kinds(pills):
    return [k for k, _ in pills]


# ------------------------------------------------------------------------------------------------ 6.1 parity
class ParityTest(unittest.TestCase):
    def setUp(self):
        if not os.path.exists(STAGE61):
            self.skipTest("stage/evo_drift.py (6.1) not here")

    def test_no_6_2_data_is_the_6_1_bar(self):
        old = ed61()
        for drag in (None, DRAG, dict(DRAG, toasts=[("CHALLENGE from X", "#ffd24a")]), {"pill": None, "toasts": []}):
            for medal in (None, {"text": "Silver on Breidscheid Run", "prog": "1.200 s to find"}):
                career, _, _ = demo_career_hud(medal=medal)
                career61, _, _ = demo_career_hud(old, medal=medal)
                self.assertEqual(career, career61)
                want = old.hud_pills(DRIFT, career61, drag)
                self.assertEqual(ed.hud_pills(DRIFT, career, drag), want)
                self.assertEqual(ed.hud_pills(DRIFT, career, drag, {"car": None, "toast": None}), want)
                self.assertEqual(ed.hud_pills(DRIFT, career, drag, {}), want)
        for name in ("HUD_H", "HUD_PAD", "HUD_MAX_W", "HUD_GAP", "HUD_EDGE", "HUD_BAND_H"):
            self.assertEqual(getattr(ed, name), getattr(old, name), name)

    def test_6_1_kinds_fit_and_lay_out_as_in_6_1(self):
        old = ed61()
        self.assertEqual([ed._hud_max(k) for k in ("main", "next", "next3", "drag3", "toast3", "car")], [560, 420, 340, 340, 340, 340])
        career, _, _ = demo_career_hud()
        for S in (0.75, 1.0, 4 / 3, 2.0):
            m = fake_measure(S)
            for kind, parts in ed.hud_pills(DRIFT, career, dict(DRAG, toasts=[("x" * 300, "#fff")])):
                self.assertEqual(ed.hud_fit(kind, parts, S, m, room=1920 / 2 - 8), old.hud_fit(kind, parts, S, m, room=1920 / 2 - 8))
            sizes = [("main", 380 * S), ("next", 420 * S), ("drag", 300 * S), ("toast", 560 * S)]
            self.assertEqual(ed.hud_layout(sizes, S, 960 * S, 150 * S, "top"), old.hud_layout(sizes, S, 960 * S, 150 * S, "top"))


# ------------------------------------------------------------------------------------------------ the 3-pill rule (pure)
class ThreePillsTest(unittest.TestCase):
    def test_at_most_three_pills_and_the_drag_pill_first(self):
        career, _, _ = demo_career_hud()
        career["toasts"] = [("RANK UP → Ring Regular", ed.C_GOLD)]
        pills = ed.hud_pills(DRIFT, career, DRAG, {"car": CAR, "toast": ("A queued toast", "money")})
        self.assertEqual(kinds(pills), ["main", "next3", "drag3"])
        self.assertEqual(pills[2][1], ed.hud_pills(DRIFT, career, DRAG)[2][1])     # the 6.1 drag pill itself

    def test_then_the_toasts_then_the_car(self):
        career, _, _ = demo_career_hud()
        career["toasts"] = [("RANK UP → Ring Regular", ed.C_GOLD), ("+€650  +20 XP", ed.C_PAY), ("third", ed.C_DIM)]
        pills = ed.hud_pills(DRIFT, career, None, {"car": CAR, "toast": None})
        self.assertEqual(kinds(pills), ["main", "next3", "toast3"])
        self.assertEqual([p[1] for p in pills[2][1] if p[0] == "cut"], ["RANK UP → Ring Regular", "+€650  +20 XP"])
        career["toasts"] = []
        pills = ed.hud_pills(DRIFT, career, None, {"car": CAR, "toast": ("Bounty claimed · +€250", "challenge")})
        self.assertEqual(kinds(pills), ["main", "next3", "toast3"])
        self.assertEqual(pills[2][1], [("cut", "Bounty claimed · +€250", "head", 12.5, ed.TOAST62_COL["challenge"])])
        pills = ed.hud_pills(DRIFT, career, None, {"car": CAR, "toast": None})
        self.assertEqual(kinds(pills), ["main", "next3", "car"])
        self.assertEqual(pills[2][1], [("cut", CAR[0], "head", 12, ed.HUD_MONEY)])
        pills = ed.hud_pills(DRIFT, career, {"pill": None, "toasts": []}, {"car": None, "toast": None})
        self.assertEqual(kinds(pills), ["main", "next"])                           # nothing of 6.2: 6.1's two pills

    def test_the_car_pill_hides_while_a_next_item_1_to_3_shows(self):
        career, _, _ = demo_career_hud()
        for order, want in ((1, ["main", "next"]), (2, ["main", "next"]), (3, ["main", "next"]), (4, ["main", "next3", "car"]),
                            (None, ["main", "next3", "car"])):
            c = dict(career, next_order=order)
            self.assertEqual(kinds(ed.hud_pills(DRIFT, c, None, {"car": CAR, "toast": None})), want, order)

    def test_car_colours_are_never_amber_or_red(self):
        career, _, _ = demo_career_hud()
        for key, want in (("ok", ed.HUD_MONEY), ("fg", ed.HUD_FG), ("muted", ed.HUD_DIM), ("warn", ed.HUD_FG),
                          ("bad", ed.HUD_FG), (None, ed.HUD_FG)):
            pills = ed.hud_pills(DRIFT, career, None, {"car": (CAR[0], key), "toast": None})
            self.assertEqual(pills[2][1][0][4], want, key)
        for col in ed.HUD_CAR_COL.values():
            self.assertNotIn(col, (ed.C_WARN, ed.C_GOLD, getattr(ed, "C_BAD", "#ff0000")))

    def test_the_car_name_is_cut_to_24_characters(self):
        name = "Toyota Sprinter Trueno 1600GT-Apex (AE86)"
        cut = ed.hud_car_text(LONG_CAR[0])
        self.assertEqual(cut, f"YOUR CAR · {name[:24].rstrip()}… · REALISM +15 %")
        self.assertEqual(ed.hud_car_text(cut), cut)                                 # evo_rp_app's own cut: the same
        self.assertEqual(ed.hud_car_text(CAR[0]), CAR[0])
        self.assertEqual(ed.hud_car_text("CAR NOT RECOGNISED · standard pay"), "CAR NOT RECOGNISED · standard pay")
        career, _, _ = demo_career_hud()
        pills = ed.hud_pills(DRIFT, career, None, {"car": LONG_CAR, "toast": None})
        self.assertEqual(pills[2][1][0][1], cut)

    def test_junk_from_the_roleplay_module_is_no_pill(self):
        career, _, _ = demo_career_hud()
        for junk in ("text", ("a",), (5, "ok"), ("   ", "ok"), ["x", "ok", 3], None, {"text": "x"}):
            self.assertEqual(kinds(ed.hud_pills(DRIFT, career, None, {"car": junk, "toast": junk})), ["main", "next"], junk)
        self.assertEqual(ed._hud_pair(("a  b\n c", 7)), ("a b c", ""))

    def test_every_pill_fits_its_width_at_every_scale(self):
        long = "Finish " + "Hohe Acht Hillclimb and back " * 20
        for S in (0.75, 1.0, 4 / 3, 2.0):
            m = fake_measure(S)
            career, _, _ = demo_career_hud()
            career["next"] = ("Next", long, "12/40", ed.C_NEXT)
            for slot3 in ({"car": (LONG_CAR[0] + long, "ok"), "toast": None}, {"car": None, "toast": (long, "public")}):
                for drag in (None, dict(DRAG, pill=dict(DRAG["pill"], text=long))):
                    pills = ed.hud_pills({"active": True, "score": 9876543, "mult": 2.5, "best": 0}, career, drag, slot3)
                    self.assertEqual(len(pills), 3)
                    for kind, parts in pills:
                        fitted, w = ed.hud_fit(kind, parts, S, m, room=1920 / 2 - 8)
                        cap = {"main": 560, "next3": 340, "drag3": 340, "toast3": 340, "car": 340}[kind]
                        self.assertLessEqual(w, cap * S + 0.01, kind)
                        real = 2 * ed._hud_pad(kind) * S + sum(ed.hud_part_w(p, S, m) for p in fitted)
                        self.assertLessEqual(real, cap * S + 0.01, kind)
                        if kind == "next3":
                            self.assertIn(("t", "12/40", "text", 12, ed.HUD_DIM), fitted)    # the progress is never cut
                            self.assertTrue([p for p in fitted if p[0] == "cut"][0][1].endswith("…"))
            career["next_order"] = 2                                               # two pills: Next keeps 420
            pills = ed.hud_pills(DRIFT, career, None, {"car": CAR, "toast": None})
            self.assertEqual(kinds(pills), ["main", "next"])
            self.assertLessEqual(ed.hud_fit("next", pills[1][1], S, m)[1], 420 * S + 0.01)

    def test_three_pills_stay_inside_the_band_and_the_6_1_envelope(self):
        for S in (0.75, 1.0, 4 / 3, 2.0):
            sz = [("main", 560 * S), ("next3", 340 * S), ("car", 340 * S)]
            bw, bh = 1920 * S / 2, round(150 * S)
            for pos in ("top", "bottom"):
                boxes = ed.hud_layout(sz, S, bw, bh, pos)
                for x, y, w, h in boxes:
                    self.assertTrue(0 <= x and x + w <= bw + 1 and 0 <= y and y + h <= bh + 1, (S, pos, x, y, w, h))
                for a, b in zip(boxes, boxes[1:]):
                    self.assertFalse(ed._rects_meet(a, b))
                span = max(b[1] + b[3] for b in boxes) - min(b[1] for b in boxes)
                self.assertLessEqual(span, (sum(ed.HUD_H.values()) + ed.HUD_GAP * 3) * S + 1)


# ------------------------------------------------------------------------------------------------ the Next pill
def career_with(more, medal=None, status="ok", contracts_done=False):
    view = ed.CareerView("Chilled DVS")
    card = ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", [])
    if contracts_done:
        for i in card["contracts"]["items"]:
            i["done"] = True
        card["contracts"]["done"] = card["contracts"]["total"]
    view.feed(card, 1000.0)
    return view.hud(1000.0, card, 1000.0, status, "the network is down" if status == "offline" else "", medal, more)


def item(order, text, prog="", label="Next", colour="accent", public=False):
    return {"order": order, "label": label, "text": text, "prog": prog, "colour": colour, "key": f"k{order}", "public": public}


class NextTest(unittest.TestCase):
    def test_without_6_2_items_the_6_1_next(self):
        base = career_with(None)
        self.assertEqual(career_with({"live": None, "items": [], "events": "all"}), base)
        self.assertNotIn("next62", base)

    def test_the_live_event_is_item_1(self):
        out = career_with({"live": ("IN [2F4U] MEET · 7/10 min", "ok"), "items": [item(3, "Beat 4:12.3 · Adenau Bergab · 5h")],
                           "events": "all"})
        self.assertEqual(out["next"], ("Live", "IN [2F4U] MEET", "7/10 min", ed.C_PAY))
        self.assertEqual((out["next_order"], out["next62"]), (1, True))
        out = career_with({"live": ("[2F4U] MEET · F7: check in", "accent"), "items": [], "events": "all"})
        self.assertEqual(out["next"], ("Live", "[2F4U] MEET", "F7: check in", ed.C_NEXT))

    def test_items_by_order_and_6_1s_own_in_their_places(self):
        out = career_with({"live": None, "items": [item(7, "For you · Silver on Wimbach-Adenau · 4:31.0"),
                                                   item(3, "Beat 4:12.3 · Adenau Bergab · 5h", label="Beat it")],
                           "events": "all"})
        self.assertEqual((out["next"], out["next_order"]), (("Beat it", "Beat 4:12.3 · Adenau Bergab", "5h", ed.C_NEXT), 3))
        out = career_with({"live": None, "items": [item(7, "For you · Silver on Wimbach-Adenau")], "events": "all"})
        self.assertEqual((out["next"], out["next_order"]), (career_with(None)["next"], 4))   # 6.1's contract is item 4
        self.assertNotIn("next62", out)
        medal = {"text": "Silver on Breidscheid Run", "prog": "1.200 s to find"}
        out = career_with({"live": None, "items": [item(10, "Reach Night Runner level 3", label="Next level")], "events": "all"},
                          medal=medal, contracts_done=True)
        self.assertEqual((out["next"], out["next_order"]), (("Next", "Silver on Breidscheid Run", "1.200 s to find", ed.C_NEXT), 9))
        out = career_with({"live": None, "items": [item(10, "Reach Night Runner level 3", label="Next level")], "events": "all"},
                          contracts_done=True)
        self.assertEqual((out["next"], out["next_order"]), (("Next level", "Reach Night Runner level 3", "", ed.C_NEXT), 10))
        self.assertEqual(career_with({"live": None, "items": [], "events": "all"}, contracts_done=True)["next"][0], "Done")

    def test_events_and_challenges_filters_items_1_to_8_never_what_6_1_shows(self):
        more = {"live": ("IN [2F4U] MEET · 7/10 min", "ok"), "items": [item(2, "Bet vs driver_a · €100", "4m"),
                                                                       item(6, "Bounty €250 · Wimbach-Adenau", "1.2 km", public=True),
                                                                       item(8, "Together · 31/40 finishes", public=True)]}
        self.assertEqual(career_with(dict(more, events="all"))["next_order"], 1)
        mine = career_with(dict(more, events="mine", live=None))
        self.assertEqual((mine["next"][1], mine["next_order"]), ("Bet vs driver_a · €100", 2))
        off = career_with(dict(more, events="off"))
        self.assertEqual((off["next"], off["next_order"]), (career_with(None)["next"], 4))    # the contract stays
        pub = career_with({"live": None, "items": [item(6, "Bounty €250 · Wimbach-Adenau", "1.2 km", public=True)], "events": "mine"},
                          contracts_done=True)
        self.assertEqual(pub["next"][0], "Done")

    def test_junk_items_are_skipped(self):
        junk = [{"order": 0, "text": "x"}, {"order": 11, "text": "x"}, {"order": "3", "text": "x"}, {"order": True, "text": "x"},
                {"order": 3, "text": ""}, {"order": 3}, "x", None, {"order": 3, "text": 5}]
        out = career_with({"live": ("", "ok"), "items": junk, "events": "all"})
        self.assertEqual(out["next"], career_with(None)["next"])
        out = career_with({"live": None, "items": [item(5, "A" * 300, colour="#123456")] + junk, "events": "bogus"},
                          contracts_done=True)
        self.assertEqual((len(out["next"][1]) <= 80, out["next"][3], out["next_order"]), (True, "#123456", 5))

    def test_a_status_message_wins_over_6_2(self):
        out = career_with({"live": ("IN [2F4U] MEET · 7/10 min", "ok"), "items": [], "events": "all"}, status="offline")
        self.assertEqual(out["next"][0], "Offline")
        self.assertNotIn("next62", out)


# ------------------------------------------------------------------------------------------------ the toast queue
class ToastQueueTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.q = ed.ToastQueue(clock=self.clock)

    def show(self, step=121.0, n=1):
        got = []
        for _ in range(n):
            t = self.q.current()
            if t:
                got.append(t)
            self.clock.t += step
        return got

    def test_one_every_two_minutes_and_eight_a_session(self):
        for i in range(12):
            self.assertTrue(self.q.push("progress", f"toast {i}", f"pg:t:{i}"))
        self.assertEqual(self.q.current(), ("progress", "toast 0"))
        self.clock.t += 8.0                                                      # 8 s on screen, then 2 minutes apart
        self.assertIsNone(self.q.current())
        self.clock.t += 111.0
        self.assertIsNone(self.q.current())
        self.clock.t += 1.0
        self.assertEqual(self.q.current(), ("progress", "toast 1"))
        self.clock.t += 121.0
        got = self.show(n=12)
        self.assertEqual(len(got), 6)                                            # 8 a session
        self.assertEqual(self.q.shown, 8)

    def test_the_highest_priority_first(self):
        for kind in reversed(ed.TOAST62_KINDS):
            self.q.push(kind, f"a {kind} toast", f"x:{kind}")
        got = [k for k, _ in self.show(n=6)]
        self.assertEqual(got[:5], ["money", "challenge", "crew", "progress", "realism"])
        self.assertEqual(ed.TOAST62_KINDS, ("money", "challenge", "crew", "progress", "realism", "public"))

    def test_public_ones_every_20_minutes_and_3_a_session(self):
        for i in range(6):
            self.q.push("public", f"public {i}", f"pub:{i}")
        self.q.push("money", "money 0", "m:0")
        self.assertEqual(self.q.current(), ("money", "money 0"))
        self.clock.t += 121.0
        self.assertEqual(self.q.current(), ("public", "public 0"))
        self.clock.t += 121.0
        self.assertIsNone(self.q.current())                                      # the next public one waits 20 minutes
        self.clock.t += 1200.0 - 121.0
        self.assertEqual(self.q.current(), ("public", "public 1"))
        self.clock.t += 1200.0
        self.assertIsNone(self.q.current())                                      # the rest waited over 30 minutes: gone
        self.assertEqual(self.q.pending, [])
        for i in range(3):
            self.q.push("public", f"late {i}", f"late:{i}")
        self.assertEqual(self.q.current(), ("public", "late 0"))                 # the third public one of the session
        self.clock.t += 1200.0
        self.assertIsNone(self.q.current())                                      # 3 a session
        self.q.push("realism", "realism 0", "r:0")
        self.assertEqual(self.q.current(), ("realism", "realism 0"))

    def test_at_most_two_per_event_and_each_key_once(self):
        self.assertTrue(self.q.push("challenge", "T-10 · [2F4U] MEET", "ch:abc:t10"))
        self.assertFalse(self.q.push("challenge", "again", "ch:abc:t10"))
        self.assertTrue(self.q.push("challenge", "Result · you won", "ch:abc:result"))
        self.assertFalse(self.q.push("challenge", "a third one", "ch:abc:extra"))
        self.assertTrue(self.q.push("challenge", "another event", "ch:xyz:t10"))
        self.assertTrue(self.q.push("crew", "crew event T-10", "crew:c1:e7:t10"))
        self.assertTrue(self.q.push("crew", "crew event result", "crew:c1:e7:result"))
        self.assertFalse(self.q.push("crew", "crew event third", "crew:c1:e7:x"))
        self.assertTrue(self.q.push("crew", "Founder away", "crew:c1:away"))     # not an event key
        self.assertTrue(self.q.push("realism", "no key"))
        self.assertTrue(self.q.push("realism", "no key"))                       # without a key: no dedupe

    def test_the_borrowed_car_toast_once_per_car_per_day_and_3_a_day(self):
        cars = ("ks_a", "ks_b", "ks_c", "ks_d")
        got = [self.q.push("realism", f"Borrowed {c}", f"car:borrowed:{c}:2026-12-28") for c in cars]
        self.assertEqual(got, [True, True, True, False])
        self.assertFalse(self.q.push("realism", "again", "car:borrowed:ks_a:2026-12-28"))
        self.assertTrue(self.q.push("realism", "next day", "car:borrowed:ks_a:2026-12-29"))

    def test_events_and_challenges_setting(self):
        settings = {"events": "off"}
        q = ed.ToastQueue(clock=self.clock, settings=settings)
        self.assertEqual([q.push(k, k, f"e:{k}") for k in ed.TOAST62_KINDS], [True, False, False, True, True, False])
        settings["events"] = "mine"
        self.assertEqual([q.push(k, k + "2", f"f:{k}") for k in ed.TOAST62_KINDS], [True, True, True, True, True, False])
        settings["events"] = "off"                                               # changed while they wait
        got = []
        for _ in range(10):
            t = q.current()
            if t:
                got.append(t[0])
            self.clock.t += 121.0
        self.assertNotIn("challenge", got)
        self.assertNotIn("crew", got)

    def test_hold_and_the_wait_limit(self):
        self.q.push("money", "held", "m:1")
        self.assertIsNone(self.q.current(hold=True))
        self.assertEqual(self.q.current(), ("money", "held"))
        self.clock.t += 5.0
        self.assertEqual(self.q.current(hold=True), ("money", "held"))           # on screen: stays its 8 s
        self.clock.t += 121.0
        self.q.push("money", "too late", "m:2")
        self.clock.t += ed.TOAST62_TTL_S
        self.assertIsNone(self.q.current())
        self.assertEqual(self.q.pending, [])

    def test_never_raises_and_bounded(self):
        self.assertFalse(self.q.push("bogus", "x"))
        self.assertFalse(self.q.push("money", ""))
        self.assertFalse(self.q.push(None, None))
        self.assertTrue(self.q.push("money", 5, {"no": "key"}))                  # a junk key: queued without one
        self.assertTrue(self.q.push("money", "a" * 500, "bad key with spaces"))
        self.assertLessEqual(len(self.q.pending[-1][3]), 160)
        for i in range(40):
            self.q.push("public" if i % 2 else "money", f"t{i}", f"b:{i}")
        self.assertEqual(len(self.q.pending), ed.TOAST62_PENDING)
        self.assertEqual(sum(1 for p in self.q.pending if p[2] == "money"), ed.TOAST62_PENDING)   # public ones went first
        said = []
        q = ed.ToastQueue(clock=self.clock, say=said.append)
        q.push("money", "spoken")
        q.current()
        self.assertEqual(said, ["\n  [money] spoken"])


class HudMoreTest(unittest.TestCase):
    def test_the_car_pill_and_the_queue(self):
        clock = Clock()
        q = ed.ToastQueue(clock=clock)
        rp = types.SimpleNamespace(car_pill=lambda: CAR)
        self.assertEqual(ed.hud_more(rp, None, None, queue=q), {"car": CAR, "toast": None})
        q.push("challenge", "Bounty claimed", "ch:a:won")
        busy = {"pill": DRAG["pill"], "toasts": []}
        self.assertEqual(ed.hud_more(rp, busy, None, queue=q)["toast"], None)      # the slot is the drag pill's
        self.assertEqual(ed.hud_more(rp, None, {"toasts": [("RANK UP", ed.C_GOLD)]}, queue=q)["toast"], None)
        self.assertEqual(ed.hud_more(rp, None, None, queue=q)["toast"], ("Bounty claimed", "challenge"))
        for bad in (types.SimpleNamespace(car_pill=lambda: 1 / 0), types.SimpleNamespace(car_pill=lambda: "x"), None, object()):
            self.assertIsNone(ed.hud_more(bad, None, None, queue=q)["car"])
        self.assertEqual(ed.hud_more(rp, None, None, queue=types.SimpleNamespace())["toast"], None)


# ------------------------------------------------------------------------------------------------ the DAY PASS flash
class DayPassTest(unittest.TestCase):
    def test_a_day_pass_flashes_once_with_the_car(self):
        view = ed.CareerView("Chilled DVS")
        card = ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", [])
        view.feed(card, 1000.0)
        view.rental = {"at": "2026-12-28 21:40:00", "name": "Toyota Supra MKIV", "money": -150}
        view.feed(dict(card, money=card["money"] - 150), 1001.0)
        out = view.hud(1001.0, card, 1001.0, "ok", "")
        self.assertIn("DAY PASS · Toyota Supra MKIV · −€150", [t for t, _ in out["toasts"]])
        view.feed(dict(card, money=card["money"] - 300), 1100.0)                 # the same row: 6.1's line
        out = view.hud(1100.0, card, 1100.0, "ok", "")
        self.assertFalse(any(t.startswith("DAY PASS") for t, _ in out["toasts"]))

    def test_a_long_car_name_is_cut_never_the_price(self):
        view = ed.CareerView("Chilled DVS")
        card = ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", [])
        view.feed(card, 1000.0)
        view.rental = {"at": "2026-12-28 21:40:00", "name": "Toyota Sprinter Trueno 1600GT-Apex (AE86)", "money": -1000}
        view.feed(dict(card, money=card["money"] - 1000), 1001.0)
        t = [t for t, _ in view.hud(1001.0, card, 1001.0, "ok", "")["toasts"] if t.startswith("DAY PASS")]
        self.assertEqual(len(t), 1)
        self.assertTrue(t[0].endswith(" · −€1,000") and "Toyota Sprinter" in t[0], t)
        self.assertLessEqual(len(t[0]), ed.CAREER_LINE_MAX)

    def test_without_a_rental_row_the_6_1_line(self):
        view = ed.CareerView("Chilled DVS")
        self.assertIsNone(view.rental)                                           # no Rental row known yet
        card = ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", [])
        view.feed(card, 1000.0)
        view.rental = {"at": "2026-12-28 21:40:00", "name": "Toyota Supra MKIV", "money": -150}
        view.feed(dict(card, money=card["money"] - 400), 1001.0)                 # not the day pass's amount
        out = view.hud(1001.0, card, 1001.0, "ok", "")
        self.assertFalse(any(t.startswith("DAY PASS") for t, _ in out["toasts"]))
        self.assertTrue(any("spent on chilleddvs.com" in t for t, _ in out["toasts"]))

    def test_the_career_mode_hooks(self):
        class Net:
            def __init__(self):
                self.state = (1, ed._demo_card("Chilled DVS", 5150, 160, "Weekend Driver", []), 1000.0, "ok", "")

            def set_connected(self, on):
                pass

            def snapshot(self):
                return self.state

        got = []
        mode = ed.CareerMode(ed.career_defaults({"driver_name": "Chilled DVS"}), root=None, net=Net())
        mode.hud = types.SimpleNamespace(update=got.append)
        mode.next62 = lambda: {"live": ("IN [2F4U] MEET · 7/10 min", "ok"), "items": [], "events": "all"}
        mode.rental = lambda: {"at": "x", "name": "Toyota Supra MKIV", "money": -150}
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(1000.0, True)
        self.assertEqual(got[-1]["hud"]["next"][0], "Live")
        self.assertEqual(mode.view.rental["name"], "Toyota Supra MKIV")
        mode.next62 = lambda: 1 / 0                                              # a broken hook never stops the tick
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(1001.0, True)
        self.assertEqual(got[-1]["hud"]["next"][0], "Next")


# ------------------------------------------------------------------------------------------------ the bar (hidden Tk)
class TkTest(unittest.TestCase):
    def setUp(self):
        self.root = tk_root()
        self.hidden = Hidden().__enter__()
        self.addCleanup(self.hidden.__exit__)

    def texts(self, cv):
        return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]

    def test_the_bar_draws_three_pills_with_the_car_inside_its_band(self):
        c = ed.menu_defaults({"driver_name": "Chilled DVS"})
        hb = ed.HudBar(self.root, c, screen=(1920, 1080))
        self.addCleanup(hb.close)
        career, _, _ = demo_career_hud()
        hb.set_drift(True, 8240, 1.4, 12450)
        hb.set_career(career)
        rp = types.SimpleNamespace(car_pill=lambda: SHORT_CAR, hud_rect=lambda: None)
        ed.wire_hud({"root": self.root, "hud": hb}, None, None, None, rp)
        with mock.patch.object(ed, "TOASTS", ed.ToastQueue(clock=Clock())):        # an empty queue of its own
            hb.draw()
        t = self.texts(hb.cv)
        self.assertIn(SHORT_CAR[0], t)
        self.assertEqual(len(hb.boxes), 3)
        band = hb.band()
        for x, y, w, h in hb.boxes:
            self.assertTrue(band[0] <= x and x + w <= band[0] + band[2] and 0 <= y and y + h <= band[3], (x, y, w, h))
        self.assertLessEqual(hb.boxes[1][2], 340 + 1)
        self.assertLessEqual(hb.boxes[2][2], 340 + 1)
        self.assertLessEqual(hb.boxes[0][2], 560 + 1)
        self.assertEqual(hb.envelope("top"), (680, 10, 560, 134))                 # the 6.1 envelope stays
        q = ed.ToastQueue(clock=Clock())
        q.push("money", "PLATE NOT READ · 87 in a 70 · no fine", "p2:void:1")
        with mock.patch.object(ed, "TOASTS", q):
            hb.drawn_key = None
            hb.draw()
        self.assertIn("PLATE NOT READ · 87 in a 70 · no fine", self.texts(hb.cv))
        self.assertNotIn(SHORT_CAR[0], self.texts(hb.cv))
        hb.hide_when = lambda: True                                               # F7 open: no bar at all
        hb.drawn_key = None
        hb.draw()
        self.assertEqual(hb.cv.find_all(), ())


if __name__ == "__main__":
    unittest.main()
