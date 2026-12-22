"""Drift & drag app 4.0 / 5.0 / 5.1 / 5.2: the EVO Career strip and the F7 career menu (2026-12-16). CareerNet / CareerView / CareerMode / make_career /
GameLive / run_live wiring, with HTTP mocked and a fake clock; and the drag token (DragTokenTest: only in the drag
POST, never in the career GET or a drift run; the relay's "auth" verdict and the protected-name refusal).
No game, no network (urlopen is replaced for the whole module and fails the test if anything reaches it),
no Tk windows on screen (a fake HUD stands in; MenuRenderTest draws every menu screen into a hidden window).
Run (from this folder): python test_evo_drift_career.py [-v]"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))  # stage copy (2026-12-16)
sys.path.insert(0, HERE)
import evo_drift as ed  # noqa: E402

SECRET = "S3CRET-relay-key"
BASE_CFG = {"relay_url": "https://chilleddvs.com/webhook/drift", "relay_secret": SECRET, "driver_name": "Chilled DVS"}
_real_urlopen = urllib.request.urlopen
NET_CALLS = []


def _no_network(*a, **kw):
    NET_CALLS.append(a)
    raise AssertionError("a test tried to use the real network")


_HOME = {}


def setUpModule():
    urllib.request.urlopen = _no_network
    # 2026-12-20 (6.1): cfg() reads the sign-in, the switched-off config token and the menu settings from APP_HOME:
    # this PC's real ones never reach a test (and a test never writes there)
    _HOME["dir"] = tempfile.TemporaryDirectory()
    home = _HOME["dir"].name
    _HOME["patches"] = [mock.patch.object(ed, k, os.path.join(home, f)) for k, f in
                        (("SIGNIN_FILE", "signin.json"), ("CONFIG_TOKEN_OFF", "config_token_off.json"),
                         ("MENU_SETTINGS", "menu_settings.json"), ("OLD_MENU_SETTINGS", "old_menu_settings.json"))]
    for p in _HOME["patches"]:
        p.start()


_TK = []


def tk_root():
    """One hidden Tk root for every render test (a second root after a destroyed one makes ttk print errors)."""
    if not _TK:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        _TK.append(root)
    return _TK[0]


def tearDownModule():
    urllib.request.urlopen = _real_urlopen
    while _TK:
        _TK.pop().destroy()
    for p in _HOME.pop("patches", []):
        p.stop()
    if "dir" in _HOME:
        _HOME.pop("dir").cleanup()


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Resp:
    def __init__(self, body, web):
        self.body, self.web = body, web

    def read(self, n=-1):
        self.web.read_sizes.append(n)
        return self.body if n is None or n < 0 else self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeWeb:
    """The website: answers from a script, records every request."""

    def __init__(self):
        self.script, self.calls, self.read_sizes = [], [], []

    def __call__(self, req, timeout=None):
        self.calls.append({"url": req.full_url, "headers": dict(req.header_items()), "timeout": timeout,
                           "method": req.get_method(), "data": req.data})
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return Resp(item if isinstance(item, bytes) else json.dumps(item).encode(), self)


def card(money=5150, xp=160, rank="Weekend Driver", pay=None, done=(), date="2026-12-16", **kw):
    lo, nxt, hi = {"Weekend Driver": (100, "Local", 300), "Local": (300, "Ring Regular", 700)}.get(rank, (0, None, None))
    items = [{"slot": 1, "type": "finish_route", "title": "Finish Time Attack #8122", "money": 250, "xp": 10, "goal": 1},
             {"slot": 2, "type": "beat_time", "title": "Beat 2:31.400 on Sprint #1111", "money": 400, "xp": 15, "goal": 1},
             {"slot": 3, "type": "routes_count", "title": "Finish 3 different routes", "money": 500, "xp": 20, "goal": 3}]
    for i in items:
        i["done"] = i["slot"] in done
        i["progress"] = i["goal"] if i["done"] else (None if i["goal"] > 1 else 0)
    out = {"ok": True, "v": 1, "server": "nords", "name": "Chilled DVS", "data_age_s": 40, "found": True,
           "match": "exact", "driver": "Chilled DVS", "pos": 2, "of": 9, "rank": rank, "rank_xp": lo, "xp": xp,
           "next_rank": nxt, "next_xp": hi, "money": money, "currency": "EUR", "title": "Ring Rookie", "routes": 4,
           "routes_total": 17, "races": 0, "wins": 0, "drag_wins": 1, "last": "", "last_pay": pay or [],
           "contracts": {"date": date, "ends_in_s": 7200, "done": len(done), "total": 3, "items": items},
           "badges": [], "updated": "2026-12-16T17:00:00", "next_poll_s": 60}
    out.update(kw)
    return out


def missing(reason="unknown", **kw):
    return dict({"ok": True, "v": 1, "server": "nords", "name": "Chilled DVS", "data_age_s": 0, "found": False,
                 "reason": reason, "next_poll_s": 300 if reason != "unavailable" else 120}, **kw)


def pay(at, what, money, xp, route="Time Attack #8122"):
    return {"at": at, "what": what, "route": route, "money": money, "xp": xp}


def http_error(code, body=b""):
    return urllib.error.HTTPError("https://example.invalid/api/evo-career-card", code, "x", {}, io.BytesIO(body))


def make_net(web, clock, rand=0.5, poll_s=60, cfg=None):
    c = ed.career_defaults(dict(cfg or BASE_CFG))
    return ed.CareerNet(ed.career_url(c), poll_s, clock=clock, opener=web, rand=lambda: rand)


class Pump:
    """What CareerMode does each tick, without Tk: poll when due, feed new versions, build the lines."""

    def __init__(self, net, clock, name="Chilled DVS"):
        self.net, self.clock, self.view, self.seen = net, clock, ed.CareerView(name), -1

    def __call__(self):
        if self.net.due():
            self.net.step()
        ver, c, at, st, err = self.net.snapshot()
        if ver != self.seen:
            self.seen = ver
            self.view.note(st, err)
            self.view.feed(c, self.clock())
        return self.view.lines(self.clock(), c, at, st, err)


# ---------------------------------------------------------------------------------------------------- config / URL
class ConfigTest(unittest.TestCase):
    def test_defaults_derive_the_card_url_from_relay_url(self):
        c = ed.career_defaults(dict(BASE_CFG))
        self.assertEqual(c["career_url"], "https://chilleddvs.com/api/evo-career-card")
        self.assertEqual((c["career"], c["career_server"], c["career_overlay"], c["career_overlay_pos"], c["career_poll_s"]),
                         (True, "nords", True, "+40+290", 60))
        local = ed.career_defaults(dict(BASE_CFG, relay_url="http://127.0.0.1:8098/webhook/drift"))
        self.assertEqual(local["career_url"], "http://127.0.0.1:8098/api/evo-career-card")
        odd = ed.career_defaults(dict(BASE_CFG, relay_url="https://example.invalid/drift"))
        self.assertEqual(odd["career_url"], "https://chilleddvs.com/api/evo-career-card")
        mine = ed.career_defaults(dict(BASE_CFG, career_url="http://127.0.0.1:8098/api/evo-career-card", career=False))
        self.assertEqual((mine["career_url"], mine["career"]), ("http://127.0.0.1:8098/api/evo-career-card", False))

    def test_cfg_adds_the_career_keys_and_keeps_the_drag_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(dict(BASE_CFG, career_poll_s=120), f)
            with mock.patch.object(ed, "CONFIG", path):
                c = ed.cfg()
        self.assertEqual(c["career_poll_s"], 120)
        self.assertEqual(c["career_url"], "https://chilleddvs.com/api/evo-career-card")
        self.assertEqual(c["drag_url"], "https://chilleddvs.com/webhook/drag")
        self.assertTrue(c["drag"] and c["overlay"] and c["career"])

    def test_example_config_is_valid_json_with_the_career_keys(self):
        with open(os.path.join(HERE, "config.example.json"), encoding="utf-8") as f:
            ex = json.load(f)
        for k in ("career", "career_server", "career_overlay", "career_overlay_pos", "career_poll_s"):
            self.assertIn(k, ex)
        self.assertNotIn("career_url", ex)      # derived from relay_url, like drag_url

    def test_url_encodes_the_name_and_never_carries_the_secret(self):
        c = ed.career_defaults(dict(BASE_CFG, driver_name="  Nobody éè & Co  "))
        url = ed.career_url(c)
        self.assertEqual(url, "https://chilleddvs.com/api/evo-career-card?name=Nobody+%C3%A9%C3%A8+%26+Co&server=nords")
        self.assertNotIn(SECRET, url)
        long_url = ed.career_url(ed.career_defaults(dict(BASE_CFG, driver_name="x" * 55)))
        self.assertIn("name=" + "x" * 40 + "&", long_url)
        q = ed.career_url(dict(BASE_CFG, career_url="http://127.0.0.1:8098/api/evo-career-card?t=1"))
        self.assertTrue(q.startswith("http://127.0.0.1:8098/api/evo-career-card?t=1&name=Chilled+DVS&server=nords"), q)

    def test_poll_interval_is_clamped(self):
        clock = Clock()
        for given, want in ((60, 60), (5, 30), (5000, 600), ("abc", 60), (None, 60), (0, 60)):
            self.assertEqual(ed.CareerNet("u", given, clock=clock, opener=FakeWeb()).poll_s, want, given)

    def test_formatting_helpers(self):
        self.assertEqual(ed.fmt_money("EUR", 5150), "€5,150")
        self.assertEqual(ed.fmt_money("EUR", -5000), "-€5,000")
        self.assertEqual(ed.fmt_money("USD", 12), "USD 12")
        self.assertEqual(ed.fmt_money(None, "junk"), "€0")
        self.assertEqual(ed.fmt_left(24840), "6 h 54 m")
        self.assertEqual(ed.fmt_left(3700), "1 h 01 m")
        self.assertEqual(ed.fmt_left(240), "4 m")
        self.assertEqual(ed.fmt_left(5), "1 m")
        self.assertEqual(ed.fmt_left(None), "1 m")
        self.assertEqual(ed._trunc("x" * 46), "x" * 46)
        self.assertEqual(ed._trunc("x" * 47), "x" * 45 + "…")
        self.assertEqual(ed._trunc("a\nb\x00c\U0001F600d"), "a b c?d")   # one line, nothing Tk can't draw


# ---------------------------------------------------------------------------------------------------- polling
class NetTest(unittest.TestCase):
    def setUp(self):
        self.clock, self.web = Clock(), FakeWeb()

    def test_first_poll_after_2s_even_when_not_connected(self):
        net = make_net(self.web, self.clock)
        self.assertFalse(net.due())
        self.clock.t += 1.9
        self.assertFalse(net.due())
        self.clock.t += 0.1
        self.assertTrue(net.due())
        self.web.script.append(card())
        net.step()
        call = self.web.calls[0]
        self.assertEqual(call["method"], "GET")
        self.assertIsNone(call["data"])
        self.assertEqual(call["url"], "https://chilleddvs.com/api/evo-career-card?name=Chilled+DVS&server=nords")
        self.assertTrue(call["headers"]["User-agent"].startswith(f"ChilledDVS-EVO-Drift/{ed.APP_VERSION}"))
        self.assertEqual(call["headers"]["Accept"], "application/json")
        self.assertEqual(call["timeout"], 8)
        self.assertEqual(self.web.read_sizes, [65536])
        blob = json.dumps(call["headers"]) + call["url"]
        self.assertNotIn(SECRET, blob)
        self.assertFalse({"Cookie", "Authorization"} & set(call["headers"]))
        ver, c, at, st, err = net.snapshot()
        self.assertEqual((st, err, at, c["money"]), ("ok", "", self.clock.t, 5150))
        self.assertGreater(ver, 0)

    def test_no_polls_while_not_connected_after_the_first(self):
        net = make_net(self.web, self.clock)
        self.clock.t += 2
        self.web.script.append(card())
        net.step()
        for _ in range(20):
            self.clock.t += 300
            net.set_connected(False)
            self.assertFalse(net.due())
        self.assertEqual(len(self.web.calls), 1)

    def test_joining_a_server_polls_at_once_but_not_twice_within_30s(self):
        net = make_net(self.web, self.clock)
        self.clock.t += 2
        self.web.script.append(card())
        net.step()
        self.clock.t += 10
        net.set_connected(True)                  # last try only 10 s ago: wait for the normal 60 s
        self.assertFalse(net.due())
        net.set_connected(False)
        self.clock.t += 25
        net.set_connected(True)                  # 35 s since the last try: fresh card now
        self.assertTrue(net.due())
        self.web.script.append(card())
        net.step()
        net.set_connected(False)
        net.set_connected(True)                  # flapping right after a poll: no extra poll
        self.assertFalse(net.due())

    def test_interval_60s_with_8_percent_jitter(self):
        for rand, want in ((0.0, 55.2), (1.0, 64.8), (0.5, 60.0)):
            clock, web = Clock(), FakeWeb()
            net = make_net(web, clock, rand=rand)
            clock.t += 2
            web.script.append(card())
            net.step()
            self.assertAlmostEqual(net.next_at - clock.t, want, places=6)
        net.set_connected(True)
        clock.t += 60
        self.assertTrue(net.due())

    def test_server_hint_can_slow_the_app_down_but_not_speed_it_up(self):
        for hint, want in ((300, 300), (120, 120), (10, 60), (9999, 600), ("soon", 60), (True, 60), (None, 60)):
            clock, web = Clock(), FakeWeb()
            net = make_net(web, clock)
            clock.t += 2
            web.script.append(missing(next_poll_s=hint) if hint is not None else card(next_poll_s=None))
            net.step()
            self.assertAlmostEqual(net.next_at - clock.t, want, places=6, msg=hint)

    def test_offline_only_after_two_failures_and_backoff(self):
        net, pump = make_net(self.web, self.clock), None
        pump = Pump(net, self.clock)
        net.set_connected(True)
        self.clock.t += 2
        self.web.script.append(card())
        v = pump()
        self.assertEqual(v["c1"], ed.C_RANK)
        waits = []
        for err in (urllib.error.URLError("down"), TimeoutError(), b"<html>oops</html>", ConnectionResetError(),
                    http_error(503), OSError("x")):
            self.clock.t = net.next_at
            self.web.script.append(err)
            v = pump()
            waits.append(round(net.next_at - self.clock.t))
            if len(waits) == 1:                  # one miss: quiet, the card stays as it is
                self.assertEqual(net.snapshot()[3], "ok")
                self.assertEqual(v["c1"], ed.C_RANK)
        self.assertEqual(waits, [60, 120, 240, 480, 600, 600])
        ver, c, at, st, err = net.snapshot()
        self.assertEqual((st, err), ("offline", "website unreachable"))
        self.assertTrue(v["l1"].startswith("WEEKEND DRIVER · €5,150"), v)   # last values stay on screen...
        self.assertEqual(v["c1"], ed.C_DIM)                                  # ...dimmed
        self.assertEqual(v["l3"], "offline: website unreachable · last 26 m ago")   # 60+60+120+240+480+600 s
        self.assertEqual(v["c3"], ed.C_WARN)
        # recovery resets the backoff
        self.clock.t = net.next_at
        self.web.script.append(card())
        v = pump()
        self.assertEqual((net.snapshot()[3], net.fails, v["c1"]), ("ok", 0, ed.C_RANK))
        self.assertAlmostEqual(net.next_at - self.clock.t, 60)
        self.assertIn("[career] back online", list(pump.view.events))

    def test_a_failed_first_poll_says_offline_at_once(self):
        net = make_net(self.web, self.clock)
        self.clock.t += 2
        self.web.script.append(urllib.error.URLError("no route"))
        net.step()
        ver, c, at, st, err = net.snapshot()
        self.assertEqual((c, st, err), (None, "offline", "website unreachable"))
        self.assertFalse(net.due())              # not connected and already tried: wait for a server
        v = ed.CareerView("Chilled DVS").lines(self.clock(), c, at, st, err)
        self.assertEqual(v["l3"], "offline: website unreachable")

    def test_garbage_answers_count_as_failures(self):
        for body in (b"<html>oops</html>", b"[]", b"null", json.dumps({"ok": False}).encode(),
                     json.dumps({"ok": "true", "found": True}).encode(), b"\xff\xfe", b"{" + b" " * 70000 + b"}"):
            clock, web = Clock(), FakeWeb()
            net = make_net(web, clock)
            clock.t += 2
            web.script.append(body)
            net.step()
            self.assertEqual((net.fails, net.snapshot()[3], net.snapshot()[1]), (1, "offline", None), body[:20])
            self.assertEqual(net.snapshot()[4], "website sent no career card")

    def test_404_means_the_website_does_not_have_the_card_yet(self):
        net = make_net(self.web, self.clock)
        pump = Pump(net, self.clock)
        net.set_connected(True)
        self.clock.t += 2
        self.web.script.append(card())
        pump()
        for _ in range(2):
            self.clock.t = net.next_at
            self.web.script.append(http_error(404))
            v = pump()
        self.assertEqual(v["l3"], "career not on the website yet · last 2 m ago")
        self.assertAlmostEqual(net.next_at - self.clock.t, 120)

    def test_400_stops_polling_until_restart(self):
        net = make_net(self.web, self.clock)
        net.set_connected(True)
        self.clock.t += 2
        self.web.script.append(http_error(400, json.dumps({"ok": False, "error": "unknown server"}).encode()))
        net.step()
        ver, c, at, st, err = net.snapshot()
        self.assertEqual((st, err), ("bad_name", "website: unknown server"))
        for _ in range(5):
            self.clock.t += 9999
            net.set_connected(False)
            net.set_connected(True)
            self.assertFalse(net.due())
        self.assertEqual(len(self.web.calls), 1)
        view = ed.CareerView("Chilled DVS")
        view.note(st, err)
        self.assertIn("restart the app (it takes your name from AC EVO)", view.events[0])
        self.assertEqual(view.lines(self.clock(), c, at, st, err)["l3"], "career off: website: unknown server")
        net2 = make_net(FakeWeb(), Clock())
        net2.opener.script.append(http_error(400, b"not json"))
        net2.step()
        self.assertEqual(net2.snapshot()[4], "website refused driver_name / career_server")

    def test_unknown_name_waits_for_the_servers_300s(self):
        net = make_net(self.web, self.clock, cfg=dict(BASE_CFG, driver_name="Nobody"))
        net.set_connected(True)
        self.clock.t += 2
        self.web.script.append(missing("unknown"))
        net.step()
        self.assertEqual(net.snapshot()[3], "missing")
        self.assertAlmostEqual(net.next_at - self.clock.t, 300)

    def test_the_thread_polls_once_at_start_and_never_raises(self):
        web = FakeWeb()
        web.script.append(card())
        net = ed.CareerNet("http://example.invalid/api/evo-career-card?name=x&server=nords", 60, opener=web).start()
        deadline = time.time() + 6
        while time.time() < deadline and net.snapshot()[3] == "starting":
            time.sleep(0.05)
        self.assertEqual(net.snapshot()[3], "ok")
        self.assertEqual(len(web.calls), 1)
        self.assertTrue(any(t.name == "career-net" and t.daemon for t in threading.enumerate()))


# ---------------------------------------------------------------------------------------------------- the strip
class ViewTest(unittest.TestCase):
    def setUp(self):
        self.view = ed.CareerView("Chilled DVS")
        self.t = 1_000_000.0

    def feed(self, c, dt=60):
        self.t += dt
        self.view.feed(c, self.t)
        return self.view.lines(self.t, c, self.t, "ok", "")

    def test_first_card_is_the_baseline_without_a_flash(self):
        v = self.feed(card(pay=[pay("2026-12-16 16:40:00", "finish", 400, 10)]))
        self.assertEqual(self.view.flash, {})
        self.assertEqual(v["l1"], "WEEKEND DRIVER · €5,150 · P2 of 9")
        self.assertEqual(v["c1"], ed.C_RANK)
        self.assertAlmostEqual(v["bar"], 0.3)
        self.assertEqual(v["l2"], "160/300 XP → Local")
        self.assertEqual(v["l3"], "Contracts 0/3 · Finish Time Attack #8122")
        self.assertEqual(v["c3"], ed.C_TEXT)
        self.assertEqual(list(self.view.events), ["[career] Chilled DVS: Weekend Driver · €5,150 · P2 of 9 · 160/300 XP → Local"])

    def test_payout_flash(self):
        self.feed(card(pay=[pay("2026-12-16 16:40:00", "finish", 400, 10)]))
        v = self.feed(card(5800, 180, pay=[pay("2026-12-16 16:58:01", "finish + new route", 500, 15),
                                           pay("2026-12-16 16:57:00", "drag duel won against Rival", 150, 5),
                                           pay("2026-12-16 16:40:00", "finish", 400, 10)]))
        self.assertEqual(v["l3"], "+€650  +20 XP  finish + new route (+1 more)")
        self.assertEqual(v["c3"], ed.C_PAY)
        self.assertEqual(v["l1"], "WEEKEND DRIVER · €5,800 · P2 of 9")
        self.assertIn("[career] +€650  +20 XP  finish + new route (+1 more)", self.view.events)
        v = self.feed(card(6350, 195, pay=[pay("2026-12-16 17:05:00", "finish + personal best", 550, 15),
                                           pay("2026-12-16 17:04:00", "finish", 400, 10)]))
        self.assertEqual(v["l3"], "+€550  +15 XP  finish + personal best (+1 more)"[:45] + "…")   # cut on screen...
        self.assertIn("[career] +€550  +15 XP  finish + personal best (+1 more)", self.view.events)  # ...whole here
        later = self.view.lines(self.t + ed.FLASH_PAY_S + 0.1, card(5800, 180), self.t, "ok", "")
        self.assertEqual(later["l3"], "Contracts 0/3 · Finish Time Attack #8122")

    def test_rank_up_and_payout_show_together_on_their_own_lines(self):
        self.feed(card(5800, 290))
        v = self.feed(card(6450, 310, rank="Local", pay=[pay("2026-12-16 16:59:30", "finish + new route", 650, 20)]))
        self.assertEqual((v["l1"], v["c1"]), ("RANK UP → Local", ed.C_GOLD))
        self.assertEqual((v["l3"], v["c3"]), ("+€650  +20 XP  finish + new route", ed.C_PAY))
        after_pay = self.view.lines(self.t + ed.FLASH_PAY_S + 0.1, card(6450, 310, rank="Local"), self.t, "ok", "")
        self.assertEqual(after_pay["l1"], "RANK UP → Local")                # the rank flash lasts longer
        after_rank = self.view.lines(self.t + ed.FLASH_RANK_S + 0.1, card(6450, 310, rank="Local"), self.t, "ok", "")
        self.assertEqual(after_rank["l1"], "LOCAL · €6,450 · P2 of 9")
        self.assertEqual(after_rank["l2"], "310/700 XP → Ring Regular")

    def test_contract_flash_wins_line_3_and_the_payout_still_goes_to_the_console(self):
        self.feed(card())
        v = self.feed(card(5800, 180, pay=[pay("2026-12-16 16:58:01", "finish", 400, 10)], done=(1,)))
        self.assertEqual((v["l3"], v["c3"]), ("CONTRACT DONE: Finish Time Attack #8122  +€250", ed.C_GOLD))
        self.assertIn("[career] +€650  +20 XP  finish", self.view.events)
        later = self.view.lines(self.t + 9, card(5800, 180, done=(1,)), self.t, "ok", "")
        self.assertEqual(later["l3"], "Contracts 1/3 · Beat 2:31.400 on Sprint #1111")

    def test_a_new_contract_day_is_not_mistaken_for_yesterdays_slots(self):
        self.feed(card(done=(1,), date="2026-12-16"))
        v = self.feed(card(5400, 170, done=(1,), date="2026-12-17"))
        self.assertTrue(v["l3"].startswith("CONTRACT DONE"), v)
        self.view = ed.CareerView("Chilled DVS")
        self.feed(card(done=(1,)))
        v = self.feed(card(5400, 170, done=(1,)))
        self.assertTrue(v["l3"].startswith("+€250  +10 XP"), v)

    def test_spend_on_the_website_is_grey(self):
        self.feed(card(6450, 330, rank="Local"))
        v = self.feed(card(1450, 330, rank="Local"))
        self.assertEqual((v["l3"], v["c3"]), ("-€5,000  spent on chilleddvs.com", ed.C_DIM))
        v = self.feed(card(-50, 330, rank="Local", pay=[pay("2026-12-16 17:03:00", "bought the title Ring Rookie", -1500, 0,
                                                            route="Titles")]))
        self.assertEqual(v["l3"], "-€1,500  bought the title Ring Rookie")
        self.assertEqual(self.view.lines(self.t + ed.FLASH_SPEND_S + 0.1, card(-50, 330, rank="Local"), self.t, "ok", "")["c3"],
                         ed.C_TEXT)

    def test_money_and_xp_in_one_minute_never_prints_plus_minus(self):
        self.feed(card(6000, 200))
        v = self.feed(card(1550, 215, pay=[pay("2026-12-16 17:00:00", "finish + personal best", 550, 15)]))
        self.assertEqual(v["l3"], "-€4,450  +15 XP  finish + personal best")
        self.assertNotIn("+-", v["l3"])

    def test_a_rebuilt_career_is_a_new_baseline(self):
        self.feed(card(6000, 250))
        v = self.feed(card(100, 20))
        self.assertEqual(self.view.flash, {})
        self.assertEqual(v["l1"], "WEEKEND DRIVER · €100 · P2 of 9")

    def test_contract_lines(self):
        v = self.feed(card(done=(1, 2)))
        self.assertEqual(v["l3"], "Contracts 2/3 · Finish 3 different routes")
        c = card(done=(1, 2))
        c["contracts"]["items"][2]["progress"] = 2
        self.assertEqual(self.view.lines(self.t, c, self.t, "ok", "")["l3"], "Contracts 2/3 · Finish 3 different rout… (2/3)")
        c["contracts"]["items"][2]["title"] = "Finish 3 routes"          # short titles are not touched
        self.assertEqual(self.view.lines(self.t, c, self.t, "ok", "")["l3"], "Contracts 2/3 · Finish 3 routes (2/3)")
        c = card(done=(1, 2, 3))
        c["contracts"]["ends_in_s"] = 24840
        v = self.view.lines(self.t + 0, c, self.t, "ok", "")
        self.assertEqual((v["l3"], v["c3"]), ("Contracts 3/3 done · new in 6 h 54 m", ed.C_PAY))
        v = self.view.lines(self.t + 3600, c, self.t, "ok", "")
        self.assertEqual(v["l3"], "Contracts 3/3 done · new in 5 h 54 m")
        c["contracts"]["ends_in_s"] = None
        self.assertEqual(self.view.lines(self.t, c, self.t, "ok", "")["l3"], "Contracts 3/3 done")

    def test_without_contracts_the_routes_line(self):
        for k in (None, {}, [], {"total": 3, "items": []}, "junk"):
            v = self.view.lines(self.t, card(contracts=k), self.t, "ok", "")
            self.assertEqual(v["l3"], "Routes 4/17 · drag wins 1", k)

    def test_offline_line_keeps_the_age(self):
        c = card()
        v = self.view.lines(self.t + 3900, c, self.t, "offline", "website said 503 Service Temporarily Unavailable")
        self.assertTrue(v["l3"].startswith("offline: website said 503") and v["l3"].endswith(" · last 1 h 05 m ago"), v)
        self.assertLessEqual(len(v["l3"]), ed.CAREER_LINE_MAX)
        self.assertEqual(v["c1"], ed.C_DIM)

    def test_top_rank_and_stale_data(self):
        c = card(6200, 6200, next_rank=None, next_xp=None)
        v = self.view.lines(self.t, c, self.t, "ok", "")
        self.assertEqual((v["l2"], v["bar"]), ("6,200 XP · top rank", 1.0))
        v = self.view.lines(self.t, card(data_age_s=720), self.t, "ok", "")
        self.assertEqual((v["l3"], v["c3"]), ("career data 12 m old", ed.C_WARN))

    def test_not_found_lines(self):
        for reason, extra, want in (("unknown", {}, "No career yet: finish a route on Nords"),
                                    ("ambiguous", {"count": 3}, "3 drivers use this name: pick a unique one"),
                                    ("placeholder", {}, "Default name: change your name in AC EVO"),
                                    ("unavailable", {}, "Career data not available right now"),
                                    ("weird", {}, "No career data")):
            v = self.view.lines(self.t, missing(reason, **extra), self.t, "missing", "")
            self.assertEqual(v["l3"], want)              # whole sentence, never cut
            self.assertEqual((v["l1"], v["bar"]), ("EVO CAREER · Chilled DVS", None))
        view = ed.CareerView("A very long driver name that goes on and on and on")
        v = view.lines(self.t, missing("unknown"), self.t, "missing", "")
        self.assertLessEqual(len(v["l1"]), ed.CAREER_LINE_MAX)
        self.assertEqual(v["l3"], "No career yet: finish a route on Nords")
        self.assertEqual(ed.CareerView("x").lines(self.t, None, 0.0, "starting", "")["l3"], "connecting to chilleddvs.com...")

    def test_not_found_is_said_once_per_reason_on_the_console(self):
        for c in (missing("unknown"), missing("unknown"), missing("ambiguous", count=3), missing("ambiguous", count=3)):
            self.view.feed(c, self.t)
        self.assertEqual(list(self.view.events), ['[career] No career for "Chilled DVS" yet: finish a route on Nords',
                                                  '[career] 3 drivers use "Chilled DVS": pick a unique name'])

    def test_loose_match_hint_once(self):
        view = ed.CareerView("chilleddvs")
        view.feed(card(match="loose"), self.t)
        view.feed(card(match="loose"), self.t + 60)
        hints = [e for e in view.events if "use the same name in AC EVO" in e]
        self.assertEqual(len(hints), 1)
        self.assertIn('"Chilled DVS"', hints[0])

    def test_new_badge_goes_to_the_console(self):
        self.feed(card())
        self.feed(card(badges=[{"id": "first_route", "name": "First Finish", "at": "2026-12-16 17:00:00"}]))
        self.assertIn("[career] badge: First Finish", self.view.events)

    def test_long_names_and_titles_are_cut(self):
        c = card(driver="D" * 80)
        c["rank"] = "R" * 80
        c["contracts"]["items"][0]["title"] = "T" * 90
        v = self.view.lines(self.t, c, self.t, "ok", "")
        for k in ("l1", "l3"):
            self.assertLessEqual(len(v[k]), ed.CAREER_LINE_MAX)
        self.assertTrue(v["l3"].endswith("…"))
        self.assertLessEqual(len(v["l2"]), 30)

    def test_garbage_cards_never_raise(self):
        junk = [None, [], "x", 1, {}, {"found": True}, {"ok": True, "found": "yes"},
                card(money="lots", xp=None, pos="first", of=[], rank=None, next_xp="300", rank_xp={}),
                card(contracts={"total": "3", "done": None, "items": [None, 1, {"done": False, "goal": "3", "progress": "2"}],
                                "ends_in_s": "soon"}),
                card(last_pay="none", badges={"id": 1}), card(last_pay=[None, {"at": None, "money": "x"}]),
                card(money=float("inf"), xp=float("nan")), card(money=10 ** 30, xp=-5),
                missing(count="many"), missing(reason=None)]
        view = ed.CareerView(None)
        for i, c in enumerate(junk):
            for st in ("ok", "missing", "offline", "bad_name", "starting"):
                view.note(st, "e")
                view.feed(c, self.t + i)
                out = view.lines(self.t + i, c, self.t, st, "e")
                self.assertEqual(set(out), {"l1", "c1", "l2", "c2", "l3", "c3", "bar"})

    def test_demo_timeline_shows_every_kind_of_flash(self):
        view, shown, keep = ed.CareerView("Chilled DVS"), [], None
        for t, c, st, err in ed._career_demo_steps("Chilled DVS"):
            keep = c if c is not None else keep          # like _DemoCareerNet.put: None keeps the last card
            view.note(st, err)
            view.feed(keep, 1000 + t)
            v = view.lines(1000 + t, keep, 1000 + t, st, err)
            shown.append((v["l1"], v["l3"]))
        flat = " | ".join(a + " / " + b for a, b in shown)
        for want in ("connecting", "WEEKEND DRIVER · €5,150", "+€550  +15 XP  finish + personal best", "RANK UP → Local",
                     "+€650  +20 XP  finish + new route", "CONTRACT DONE: Finish Adenau Bergab  +€250",   # 6.1: demo names
                     "-€5,000  bought a BMW M2 Coupe", "offline: website unreachable · last 1 m ago"):
            self.assertIn(want, flat)
        self.assertIn("[career] back online", view.events)


# ---------------------------------------------------------------------------------------------------- glue
class FakeHUD:
    def __init__(self):
        self.updates = []

    def update(self, v):
        if not self.updates or self.updates[-1] != v:
            self.updates.append(dict(v))


class FakeNet:
    def __init__(self, url=None, poll_s=60, clock=None, **kw):
        self.url, self.connected, self.started = url, [], False
        self.state = (0, None, 0.0, "starting", "")

    def start(self):
        self.started = True
        return self

    def set_connected(self, on):
        self.connected.append(on)

    def snapshot(self):
        return self.state


class ModeTest(unittest.TestCase):
    def test_career_off_means_nothing_at_all(self):
        before = threading.active_count()
        with mock.patch.object(ed, "CareerNet", FakeNet):
            self.assertEqual(ed.make_career(ed.career_defaults(dict(BASE_CFG, career=False))), (None, None))
        self.assertEqual(threading.active_count(), before)

    def test_console_only_without_overlay_needs_no_tk(self):
        with mock.patch.object(ed, "CareerNet", FakeNet), mock.patch.dict(sys.modules, {"tkinter": None}):
            mode, own = ed.make_career(ed.career_defaults(dict(BASE_CFG, career_overlay=False)))
        self.assertIsNotNone(mode)
        self.assertIsNone(own)
        self.assertIsNone(mode.hud)
        self.assertTrue(mode.net.started)
        self.assertEqual(mode.net.url, "https://chilleddvs.com/api/evo-career-card?name=Chilled+DVS&server=nords")

    def test_no_tk_still_gives_console_lines(self):
        out = io.StringIO()
        with mock.patch.object(ed, "CareerNet", FakeNet), mock.patch.dict(sys.modules, {"tkinter": None}), \
                contextlib.redirect_stdout(out):
            mode, own = ed.make_career(ed.career_defaults(dict(BASE_CFG)))
        self.assertIsNotNone(mode)
        self.assertIsNone(mode.hud)
        self.assertIn("career strip disabled", out.getvalue())

    def test_a_broken_strip_keeps_the_console_lines(self):
        out = io.StringIO()
        with mock.patch.object(ed, "CareerNet", FakeNet), contextlib.redirect_stdout(out):
            mode = ed.CareerMode(ed.career_defaults(dict(BASE_CFG)), root=object())    # not a Tk root
        self.assertIsNone(mode.hud)
        self.assertIn("career strip disabled", out.getvalue())

    def test_strip_shares_the_drift_hud_root_then_the_drag_root(self):
        made = []
        with mock.patch.object(ed, "CareerNet", FakeNet), \
                mock.patch.object(ed, "CareerHUD", lambda root, c: made.append(root) or FakeHUD()):
            ed.make_career(ed.career_defaults(dict(BASE_CFG)), {"root": "drift-root"}, "drag-root")
            ed.make_career(ed.career_defaults(dict(BASE_CFG)), None, "drag-root")
        self.assertEqual(made, ["drift-root", "drag-root"])

    def test_tick_feeds_new_versions_prints_and_refreshes_at_most_4x_a_second(self):
        net = FakeNet()
        mode = ed.CareerMode(ed.career_defaults(dict(BASE_CFG)), root=None, net=net)
        mode.hud = FakeHUD()
        out = io.StringIO()
        t = 5000.0
        with contextlib.redirect_stdout(out):
            for i in range(200):                 # 4 s at 50 Hz
                t += 0.02
                if i == 10:
                    net.state = (1, card(), t, "ok", "")
                if i == 100:
                    net.state = (2, card(5800, 180, pay=[pay("2026-12-16 16:58:01", "finish", 400, 10)]), t, "ok", "")
                mode.tick(t, i % 2 == 0)
        self.assertEqual(net.connected[:3], [True, False, True])
        text = out.getvalue()
        self.assertIn("[career] Chilled DVS: Weekend Driver", text)
        self.assertIn("[career] +€650  +20 XP  finish", text)
        self.assertLessEqual(len(mode.hud.updates), 4 * 4 + 1)
        self.assertEqual(mode.hud.updates[-1]["l3"], "+€650  +20 XP  finish")

    def test_console_that_cannot_show_arrows_does_not_break_the_tick(self):
        raw = io.BytesIO()
        cp = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
        with contextlib.redirect_stdout(cp):
            ed._say("[career] RANK UP → Local · Ünïcödé 名前")
        cp.flush()
        self.assertIn(b"RANK UP ? Local", raw.getvalue())

    def test_game_live_from_the_packet_id(self):
        pids, reads = iter([1, 1, 2, 3, 3, 3, 3]), []
        live = ed.GameLive(lambda: reads.append(1) or next(pids))
        t = 0.0
        self.assertFalse(live.step(t))           # first read: nothing to compare yet
        self.assertFalse(live.step(t + 0.5))     # read at most once a second
        self.assertEqual(len(reads), 1)
        self.assertFalse(live.step(t + 1.0))     # 1 -> 1
        self.assertTrue(live.step(t + 2.0))      # 1 -> 2: the game simulates
        self.assertTrue(live.step(t + 3.0))
        self.assertTrue(live.step(t + 32.9))     # 3 -> 3 ... moved last at 3.0
        self.assertFalse(live.step(t + 34.0))    # paused / menu for 30 s: not live

    def test_perf_guard_snapshot_plus_lines(self):
        clock, web = Clock(), FakeWeb()
        net = make_net(web, clock)
        clock.t += 2
        web.script.append(card(pay=[pay("2026-12-16 16:58:01", "finish", 400, 10)], done=(1,)))
        net.step()
        view = ed.CareerView("Chilled DVS")
        n, t0 = 5000, time.perf_counter()
        for _ in range(n):
            ver, c, at, st, err = net.snapshot()
            view.lines(clock(), c, at, st, err)
        per_us = (time.perf_counter() - t0) / n * 1e6
        self.assertLess(per_us, 200, f"{per_us:.1f} us per snapshot + lines()")


class CheckModeTest(unittest.TestCase):
    def test_career_check_prints_the_strip(self):
        web = FakeWeb()
        web.script.append(card(match="loose", driver="Chilled DVS"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = ed.run_career_check(ed.career_defaults(dict(BASE_CFG, driver_name="chilleddvs")), opener=web)
        text = out.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("GET https://chilleddvs.com/api/evo-career-card?name=chilleddvs&server=nords", text)
        self.assertIn("WEEKEND DRIVER · €5,150 · P2 of 9", text)
        self.assertIn('match: loose -> "Chilled DVS"', text)
        self.assertIn("use the same name in AC EVO", text)
        self.assertNotIn(SECRET, text)

    def test_career_check_reports_failure(self):
        web = FakeWeb()
        web.script.append(http_error(404))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = ed.run_career_check(ed.career_defaults(dict(BASE_CFG)), opener=web)
        self.assertEqual(rc, 1)
        self.assertIn("career not on the website yet", out.getvalue())


# ---------------------------------------------------------------------------------------------------- run_live wiring
class _Stop(Exception):
    pass


class FakeShm:
    def __init__(self):
        self.pid = 0

    def read(self, size):
        self.pid += 1
        b = bytearray(size)
        b[0:4] = self.pid.to_bytes(4, "little")
        return bytes(b)


class RunLiveTest(unittest.TestCase):
    def _run(self, c, loops=120, drag=None, career_tick=None, menu=None):
        calls = {"n": 0}

        def sleep(_):
            calls["n"] += 1
            if calls["n"] >= loops:
                raise _Stop()

        ticks = []
        out = io.StringIO()
        with mock.patch.object(ed, "open_shm", lambda: (FakeShm(), "fake")), \
                mock.patch.object(ed, "open_graphics", lambda: (None, None)), \
                mock.patch.object(ed, "make_overlay", lambda c: None), \
                mock.patch.object(ed, "make_drag", lambda c, ov: (drag, None)), \
                mock.patch.object(ed, "make_menu", lambda *a, **k: (menu, None)), \
                mock.patch.object(ed, "CareerNet", FakeNet), \
                mock.patch.object(ed.CareerMode, "tick", career_tick or (lambda self, now, conn: ticks.append(conn))), \
                mock.patch.object(ed.time, "sleep", sleep), contextlib.redirect_stdout(out):
            with self.assertRaises(_Stop):
                ed.run_live(c)
        return ticks, out.getvalue()

    def test_career_off_runs_exactly_as_before(self):
        c = ed.career_defaults(dict(BASE_CFG, career=False, career_overlay=False, drag=False, overlay=False,
                                    invert_angle=False, per_lap=True))
        ticks, out = self._run(c)
        self.assertEqual(ticks, [])
        self.assertNotIn("CAREER", out)

    def test_without_drag_connected_comes_from_the_packet_id(self):
        c = ed.career_defaults(dict(BASE_CFG, career_overlay=False, drag=False, overlay=False, invert_angle=False))
        ticks, out = self._run(c, loops=40)
        self.assertIn("CAREER ON", out)
        self.assertEqual(len(ticks), 40)
        self.assertFalse(ticks[0])               # one read only: can't tell yet
        self.assertTrue(all(isinstance(x, bool) for x in ticks))

    def test_with_drag_connected_comes_from_the_relay_presence(self):
        class Drag:
            def __init__(self):
                self.net = FakeNet()
                self.net.state = {"me": {"server": "nords", "label": "Nordschleife"}}
                self.net.snapshot = lambda: self.net.state

            def tick(self, kmh, now, rpm=None):        # 6.1: run_live passes the engine rpm too
                pass

        c = ed.career_defaults(dict(BASE_CFG, career_overlay=False, overlay=False, invert_angle=False))
        ticks, _ = self._run(c, loops=10, drag=Drag())
        self.assertEqual(ticks, [True] * 10)

    def test_a_crashing_career_never_stops_the_scorer(self):
        def boom(self, now, conn):
            raise RuntimeError("strip broke")

        c = ed.career_defaults(dict(BASE_CFG, career_overlay=False, drag=False, overlay=False, invert_angle=False))
        ticks, out = self._run(c, loops=60, career_tick=boom)
        self.assertEqual(out.count("[career] error: RuntimeError('strip broke')"), 1)   # rate-limited to once per 10 s


# ---------------------------------------------------------------------------------------------------- drag token
TOKEN = "0123456789abcdef" * 4          # 64 hex characters, shaped like a real drag token
DRAG_URL = "https://chilleddvs.com/webhook/drag"
REFUSAL = "this driver name is protected: put your drag_token from chilleddvs.com/evo/me in the app's config.json"


def make_drag_net(token=""):
    """A DragNet without its network thread: the test calls _post() itself."""
    with mock.patch.object(ed.DragNet, "_loop", lambda self: None):
        return ed.DragNet(DRAG_URL, SECRET, "Chilled DVS", token)


def relay_reply(**kw):
    return dict({"ok": True, "now": 1_765_900_000_000, "match": None, "invite": None, "online": []}, **kw)


class DragTokenTest(unittest.TestCase):
    def _sent(self, web):
        return [json.loads(call["data"]) for call in web.calls]

    def _never_carries_the_token(self, web):
        for call in web.calls:
            raw = json.dumps({"url": call["url"], "headers": call["headers"],
                              "data": (call["data"] or b"").decode("utf-8")})
            self.assertNotIn(TOKEN, raw)
            self.assertNotIn("drag_token", raw)

    def test_cfg_reads_and_trims_the_drag_token(self):
        for extra, want in (({}, ""), ({"drag_token": None}, ""), ({"drag_token": ""}, ""),
                            ({"drag_token": "  " + TOKEN + "\r\n"}, TOKEN), ({"drag_token": TOKEN}, TOKEN)):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "config.json")
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(dict(BASE_CFG, **extra), f)
                with mock.patch.object(ed, "CONFIG", path):
                    self.assertEqual(ed.cfg()["drag_token"], want, extra)

    def test_example_config_has_an_empty_drag_token(self):
        with open(os.path.join(HERE, "config.example.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["drag_token"], "")

    def test_the_token_goes_in_the_drag_post_only_when_set(self):
        web = FakeWeb()
        web.script += [relay_reply(auth="verified"), relay_reply(auth="no_token"), relay_reply(auth="bad_token")]
        with mock.patch.object(ed.urllib.request, "urlopen", web):
            make_drag_net(TOKEN)._post({"action": "poll"})
            make_drag_net("")._post({"action": "challenge", "target": "Bob", "distance": 402})
            make_drag_net("x" * 3000)._post({"action": "poll"})
        with_token, without, long_one = self._sent(web)
        self.assertEqual(with_token["drag_token"], TOKEN)
        self.assertEqual((with_token["secret"], with_token["player"], with_token["action"]), (SECRET, "Chilled DVS", "poll"))
        self.assertNotIn("drag_token", without)
        self.assertEqual((without["action"], without["target"]), ("challenge", "Bob"))
        self.assertEqual(len(long_one["drag_token"]), ed.DRAG_TOKEN_MAX)       # the relay takes 2 KB per request
        self.assertEqual([call["url"] for call in web.calls], [DRAG_URL] * 3)
        for call in web.calls:                                                  # in the body, never in URL or headers
            self.assertNotIn(TOKEN, call["url"] + json.dumps(call["headers"]))

    def test_drag_mode_hands_the_config_token_to_its_net(self):
        with mock.patch.object(ed.DragNet, "_loop", lambda self: None):
            with_token = ed.DragMode(dict(BASE_CFG, drag_url=DRAG_URL, drag_token=TOKEN))
            without = ed.DragMode(dict(BASE_CFG, drag_url=DRAG_URL))            # a 3.0 config: no key at all
        self.assertEqual((with_token.net.token, with_token.net.url), (TOKEN, DRAG_URL))
        self.assertEqual(without.net.token, "")

    def test_the_token_never_reaches_the_career_or_a_drift_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(dict(BASE_CFG, drag_token=TOKEN), f)
            with mock.patch.object(ed, "CONFIG", path):
                c = ed.cfg()
        self.assertEqual(c["drag_token"], TOKEN)
        self.assertNotIn(TOKEN, ed.career_url(c))
        web = FakeWeb()
        web.script.append(card())
        ed.CareerNet(ed.career_url(c), clock=Clock(), opener=web).step()          # the career GET of the strip
        self.assertEqual(web.calls[0]["method"], "GET")
        self.assertIsNone(web.calls[0]["data"])
        web.script.append(card())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ed.run_career_check(c, opener=web), 0)               # --career-check
        self.assertNotIn(TOKEN, out.getvalue())
        with mock.patch.object(ed, "CareerNet", FakeNet), mock.patch.dict(sys.modules, {"tkinter": None}), \
                contextlib.redirect_stdout(io.StringIO()):
            mode, _ = ed.make_career(dict(c, career_overlay=False))
        self.assertNotIn(TOKEN, mode.net.url)
        web.script.append({"ok": True, "pb": False, "best": 1234})
        with mock.patch.object(ed.urllib.request, "urlopen", web), contextlib.redirect_stdout(io.StringIO()):
            ed.submit_to_relay(c, {"score": 1234, "max_angle": 40.0, "max_speed": 90.0, "max_mult": 2.0})
        self.assertEqual(len(web.calls), 3)
        self.assertEqual((web.calls[-1]["url"], json.loads(web.calls[-1]["data"])["player"]),
                         ("https://chilleddvs.com/webhook/drift", "Chilled DVS"))  # the drift run went out ...
        self._never_carries_the_token(web)                                          # ... and nothing had the token

    def test_the_relays_verdict_is_read_from_every_reply(self):
        web = FakeWeb()
        web.script += [relay_reply(), relay_reply(auth="name_mismatch"), {"ok": False, "error": "you are already in a duel"},
                       relay_reply(auth="verified")]
        net = make_drag_net(TOKEN)
        with mock.patch.object(ed.urllib.request, "urlopen", web):
            net._post({"action": "poll"})
            self.assertIsNone(net.auth)                     # an older relay: says nothing, the app says nothing
            net._post({"action": "poll"})
            self.assertEqual(net.auth, "name_mismatch")
            net._post({"action": "challenge", "target": "Bob"})
            self.assertEqual((net.auth, net.refused), ("name_mismatch", ""))   # other refusals leave the verdict alone
            net._post({"action": "poll"})
            self.assertEqual(net.auth, "verified")

    def test_the_verdict_is_said_once_per_session_on_the_console(self):
        net = ed._DemoNet()
        mode = ed.DragMode(dict(BASE_CFG), root=None, net=net)
        out, t = io.StringIO(), 1000.0
        with contextlib.redirect_stdout(out):
            for auth in (None, "no_token", "no_token", "verified", "no_token"):
                net.auth = auth
                for _ in range(50):
                    t += 0.02
                    mode.tick(0.0, t)
        text = out.getvalue()
        self.assertEqual(text.count("NOT paid"), 1)
        self.assertIn("the app is not signed in. Press F7 > Settings > Sign in with Steam", text)
        self.assertNotIn("config.json", text)
        self.assertEqual(text.count("drag token OK"), 1)
        self.assertNotIn(SECRET, text)

    def test_every_verdict_has_a_reason(self):
        self.assertIn("did not take this app's sign-in", ed.drag_auth_text("bad_token"))
        self.assertIn('another career than "Chilled DVS"', ed.drag_auth_text("name_mismatch", "Chilled DVS"))
        self.assertIn("finish a route on Nords first", ed.drag_auth_text("name_mismatch", "Chilled DVS"))
        self.assertIn("refused this driver name: " + REFUSAL, ed.drag_auth_text("refused", "Chilled DVS", REFUSAL))
        self.assertIn("may not be paid", ed.drag_auth_text("something_new"))
        for auth in ("no_token", "bad_token", "name_mismatch"):
            self.assertIn("NOT paid", ed.drag_auth_text(auth, "x"))

    def test_the_drag_window_label_says_whether_duels_pay(self):
        me = {"server": "nords", "label": "Nordschleife"}
        self.assertEqual(ed.drag_me_text("Chilled DVS", me), ("Chilled DVS on Nordschleife", "#00e0ff"))   # as in 3.0
        self.assertEqual(ed.drag_me_text("Chilled DVS", None),
                         ("Chilled DVS: not seen on a ChilledDVS EVO server yet (join one; it can take a minute)", "#00e0ff"))
        self.assertEqual(ed.drag_me_text("Chilled DVS", me, "verified"),
                         ("Chilled DVS on Nordschleife\ndrag token OK: your duel wins can pay", "#00e0ff"))
        text, fg = ed.drag_me_text("Chilled DVS", me, "no_token")
        self.assertEqual((text.split("\n")[1], fg), ("duels NOT paid: sign in (F7 > Settings)", "#ff8c1a"))
        self.assertIn("another driver", ed.drag_me_text("Chilled DVS", None, "name_mismatch")[0])
        self.assertIn("sign in again", ed.drag_me_text("Chilled DVS", None, "bad_token")[0])
        self.assertIn("(odd)", ed.drag_me_text("Chilled DVS", me, "odd")[0])

    def test_a_protected_name_refusal_is_shown_clearly_and_clears_once_fixed(self):
        self.assertLessEqual(len(REFUSAL), 160)
        web = FakeWeb()
        new_words = "this driver name is protected: sign in with Steam in the app (F7 > Settings)"
        web.script += [{"ok": False, "error": REFUSAL}, {"ok": False, "error": new_words}, relay_reply(auth="verified")]
        net = make_drag_net("")
        with mock.patch.object(ed.urllib.request, "urlopen", web):
            net._post({"action": "poll"})
        # 6.1 (ZC-07): a 6.0 website's "put it in config.json" becomes the zero-config words; a newer one's words stay
        shown = "this name is protected: sign in with Steam in the app (F7 > Settings)"
        self.assertEqual((net.auth, net.refused, net.error), ("refused", shown, shown))
        with mock.patch.object(ed.urllib.request, "urlopen", web):
            net._post({"action": "poll"})
        self.assertEqual((net.auth, net.refused, net.error), ("refused", new_words, new_words))
        mode = ed.DragMode(dict(BASE_CFG), root=None, net=net)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            for i in range(20):
                mode.tick(0.0, time.time())
        self.assertEqual(out.getvalue().count("the website refused this driver name: " + new_words), 1)   # console, once
        v = mode.view(time.time())                                                  # overlay: the server's words
        self.assertEqual((v["detail"], v["dcol"]), (new_words.replace(": ", ":\n", 1), "#ff8c1a"))
        text, fg = ed.drag_me_text("Chilled DVS", None, net.auth, net.refused)       # window: not "not seen yet"
        self.assertEqual((text, fg), ("Chilled DVS: refused by the website\n" + new_words, "#ff8c1a"))
        net.token = TOKEN                                                           # signed in, restarted
        with mock.patch.object(ed.urllib.request, "urlopen", web):
            net._post({"action": "poll"})
        self.assertEqual((net.auth, net.refused), ("verified", ""))
        self.assertEqual(self._sent(web)[-1]["drag_token"], TOKEN)


# ---------------------------------------------------------------------------------------------------- F7 menu (5.0)
ME_URL = "https://chilleddvs.com/api/evo-app/me"
ACT_URL = "https://chilleddvs.com/api/evo-app/action"


def private_me(**kw):
    """The /api/evo-app/me answer of the demo (made-up names), as the website sends it."""
    return dict(ed._demo_private(), **kw)


def menu_cfg(**kw):
    return ed.menu_defaults(ed.career_defaults(dict(BASE_CFG, **kw)))


def make_menu_net(web, clock=None, token=TOKEN, me_url=ME_URL, act_url=ACT_URL):
    """A MenuNet without its thread: the test calls poll() / send() itself."""
    return ed.MenuNet(me_url, act_url, token, clock=clock or Clock(), opener=web, sleep=lambda s: None)


def junk_variants(doc, seed=7, n=60):
    """Copies of doc with random leaves swapped for junk of another type (the menu reads network data)."""
    import copy
    import random
    rnd = random.Random(seed)
    junk = [None, "", "x" * 500, -1, 10 ** 20, 1.5, True, [], {}, [None, 1, "a"], {"a": None}, "‮\u0000"]

    def paths(o, pre=()):
        if isinstance(o, dict):
            for k, v in o.items():
                yield pre + (k,)
                yield from paths(v, pre + (k,))
        elif isinstance(o, list):
            for i, v in enumerate(o[:6]):
                yield pre + (i,)
                yield from paths(v, pre + (i,))
    every = list(paths(doc))
    for _ in range(n):
        d = copy.deepcopy(doc)
        for p in rnd.sample(every, min(25, len(every))):
            try:
                o = d
                for k in p[:-1]:
                    o = o[k]
                o[p[-1]] = rnd.choice(junk)
            except (KeyError, IndexError, TypeError):
                pass
        yield d


class MenuDataTest(unittest.TestCase):
    def test_signed_out_reads_the_public_card_only(self):
        d = ed.menu_data(card(), None, now=1000.0)
        self.assertFalse(d["private"])
        self.assertFalse(d["token"])
        self.assertEqual((d["driver"], d["money"], d["rank"], d["pos"], d["of"]), ("Chilled DVS", 5150, "Weekend Driver", 2, 9))
        self.assertEqual([i["title"] for i in d["contracts"]["items"]][0], "Finish Time Attack #8122")
        self.assertEqual(d["contracts"]["left"], 7200)
        self.assertEqual((d["garage"], d["cars"], d["bets"], d["drivers"], d["badges"]), ([], [], [], [], []))
        self.assertEqual(d["on"], {"weekly": False, "sponsors": False, "medals": False, "chapters": False, "club": False})

    def test_part4_card_keys_switch_the_features_on(self):
        c = card(weekly=None, sponsor=None, medals={"gold": 1, "silver": 2, "bronze": 0}, chapter=None, club=None)
        d = ed.menu_data(c, None)
        self.assertTrue(all(d["on"].values()))                  # the key is there (null: nothing to show yet)
        self.assertEqual(d["medals"]["counts"], {"bronze": 0, "silver": 2, "gold": 1})

    def test_the_private_answer_wins(self):
        d = ed.menu_data(card(), private_me(), now=1000.0, token=True)
        self.assertTrue(d["private"] and d["token"] and d["actions"])
        self.assertEqual((d["driver"], d["money"], d["plate"], d["title_id"]), ("Max Eifel", 12450, "MAX 77", "climber"))
        self.assertEqual(len(d["garage"]), 3)
        self.assertTrue(d["starter_claimed"])
        self.assertEqual(len(d["cars"]), 18)
        self.assertEqual(len(d["medals"]["routes"]), 14)
        self.assertEqual([c["state"] for c in d["chapters"]["items"]], ["done", "done", "current", "locked", "locked"])
        self.assertEqual(d["club"]["open"]["level"], "pro")
        self.assertNotIn("Max Eifel", d["drivers"])            # never a bet against yourself
        self.assertEqual(len(d["badges"]), 25)
        self.assertEqual(sum(1 for b in d["badges"] if b["earned"]), 11)
        self.assertRegex(d["history"][0]["at"], r"^\d\d-\d\d \d\d:\d\d$")
        self.assertTrue(all(d["on"].values()))

    def test_an_unknown_or_broken_answer_falls_back_to_the_card(self):
        for me in (None, {"ok": True, "known": False}, {"known": True}, {"known": True, "private": "x"}, [], "x"):
            d = ed.menu_data(card(), me)
            self.assertFalse(d["private"], me)
            self.assertEqual(d["money"], 5150)

    def test_features_switched_off_on_the_website(self):
        me = private_me()
        for f in me["features"].values():
            f["enabled"] = False
        d = ed.menu_data(card(), me)
        self.assertEqual(set(d["on"].values()), {False})

    def test_junk_never_raises_anywhere_the_screens_look(self):
        n = 0
        for me in junk_variants(private_me()):
            for c in (card(), {"found": True, "contracts": "x", "money": "lots", "medals": [1]}, None):
                d = ed.menu_data(c, me, now=1000.0, token=True)
                ed.peek_view(d)
                ed.next_medal(d)
                for action in ed.ACTION_LABELS:
                    box = ed.confirm_for(action, {"car": "ks_bmw_m2_coupe", "title": "climber", "text": "a", "bet": "b1a2c3d4e5",
                                                  "level": "pro", "sponsor": "ridgeline", "to": "Kai.R", "stake": 500}, d)
                    self.assertTrue(box["title"] and box["ok"])
                n += 1
        self.assertGreater(n, 100)

    def test_an_accepted_bet_from_the_career_shows_as_accepted(self):
        # the career engine (evo_career compute) writes "active" for an accepted bet; 5.0 hid every one of them.
        # 5.1 (swarm EVO-01) keeps the engine's word: "active" and the old demo's "accepted" both come out "active"
        me = private_me()
        for b in me["private"]["bets"]:
            if b["state"] == "accepted":
                b["state"] = "active"
        d = ed.menu_data(card(), me)
        self.assertIn("active", [b["state"] for b in d["bets"]])
        self.assertNotIn("accepted", [b["state"] for b in d["bets"]])
        self.assertEqual([b["state"] for b in d["bets"]], [b["state"] for b in ed.menu_data(card(), private_me())["bets"]])

    def test_long_strings_are_cut(self):
        me = private_me()
        me["private"]["driver"] = "N" * 500
        me["private"]["garage"][0]["name"] = "C" * 500
        d = ed.menu_data(card(), me)
        self.assertLessEqual(len(d["driver"]), 40)
        self.assertLessEqual(len(d["garage"][0]["name"]), 50)


class MenuPagingTest(unittest.TestCase):
    def test_page_slice(self):
        items = list(range(14))
        self.assertEqual(ed.page_slice([], 9, 0), ([], 0, 1))
        self.assertEqual(ed.page_slice(items, 9, 0), (items[:9], 0, 2))
        self.assertEqual(ed.page_slice(items, 9, 1), (items[9:], 1, 2))
        self.assertEqual(ed.page_slice(items, 9, 99), (items[9:], 1, 2))
        self.assertEqual(ed.page_slice(items, 9, -3), (items[:9], 0, 2))
        self.assertEqual(ed.page_slice(items, 9, "x"), (items[:9], 0, 2))

    def test_nav_back_goes_modal_then_screens_then_home_then_close(self):
        nav = ed.MenuNav()
        self.assertTrue(nav.go("sec-drive"))
        self.assertTrue(nav.go("contracts"))
        self.assertTrue(nav.go("garage:dealer"))
        self.assertEqual((nav.screen, nav.tab["garage"], nav.section()), ("garage", "dealer", "vehicles"))
        self.assertFalse(nav.go("nowhere"))
        nav.modal = {"title": "x"}
        self.assertEqual([nav.back() for _ in range(5)], ["modal", "back", "back", "back", "close"])
        self.assertEqual(nav.screen, "home")
        nav.screen = "settings"                          # reached without a stack (e.g. after a reset)
        self.assertEqual(nav.back(), "home")

    def test_nav_stack_is_bounded_and_pages_clamp(self):
        nav = ed.MenuNav()
        for i in range(100):
            nav.go("contracts" if i % 2 else "medals")
        self.assertLessEqual(len(nav.stack), 20)
        self.assertEqual(nav.turn("medals", 5, 2), 1)
        self.assertEqual(nav.turn("medals", -9, 2), 0)

    def test_every_screen_has_a_section_and_every_rail_page_a_screen(self):
        for sid, _name, _l, _ic, pages in ed.MENU_SECTIONS:
            for target, _label, art in pages:
                scr = target.split(":")[0]
                self.assertTrue(scr == "web" or scr in ed.MENU_SCREENS, target)
                self.assertIn(art, ed.MENU_ART)
        self.assertTrue(set(ed.MENU_NEEDS_SIGNIN) <= set(ed.MENU_SCREENS))


class MenuConfirmTest(unittest.TestCase):
    def setUp(self):
        self.d = ed.menu_data(card(), private_me())

    def test_every_website_action_has_a_confirm_box(self):
        import evo_actions
        self.assertEqual(set(ed.ACTION_LABELS), set(evo_actions.ACTIONS))
        self.assertEqual(ed.ACTION_LABELS, evo_actions.ACTIONS)

    def test_the_numbers_in_the_boxes(self):
        buy = ed.confirm_for("buy_car", {"car": "ks_alpine_a290_b"}, self.d)
        self.assertEqual(buy["title"], "Buy the Alpine A290")
        self.assertIn(("Wallet after", "€7,450"), buy["rows"])
        sell = ed.confirm_for("sell_car", {"car": "ks_bmw_m2_coupe"}, self.d)
        self.assertIn(("You get", "€9,000"), sell["rows"])             # 60 % of 15,000
        self.assertTrue(sell["bad"])
        plate = ed.confirm_for("plate", {"text": "dvs 5"}, self.d)
        self.assertIn(("Plate", "DVS 5"), plate["rows"])
        self.assertIn(("Wallet after", "€10,450"), plate["rows"])
        bet = ed.confirm_for("bet_offer", {"to": "Kai.R", "stake": 1500}, self.d)
        self.assertIn(("Winner takes", "€3,000"), bet["rows"])
        club = ed.confirm_for("club_enter", {"level": "elite"}, self.d)
        self.assertIn(("Entry fee", "€5,000"), club["rows"])
        self.assertEqual(ed.confirm_for("starter_car", {"car": "ks_alpine_a290_b"}, self.d)["rows"][-1], ("Price", "free"))
        self.assertEqual(ed.confirm_for("set_title", {"title": ""}, self.d)["title"], "Show no title")
        self.assertEqual(ed.confirm_for("sponsor_sign", {"sponsor": "graufalke"}, self.d)["title"], "Sign with Graufalke Insurance")


class FakeHotkey:
    def __init__(self):
        self.presses = 0
        self.mode = "hotkey"

    def press(self):
        self.presses += 1

    def pressed(self):
        hit, self.presses = self.presses > 0, 0
        return hit


class FakeUI:
    def __init__(self, mode):
        self.mode, self.calls = mode, []

    def __getattr__(self, name):
        if name in ("open", "close", "render", "show_peek", "hide_peek", "render_peek", "restyle"):
            return lambda *a: self.calls.append(name)
        raise AttributeError(name)

    def focused(self):
        return True


class FakeMenuNet:
    def __init__(self, signed=False, me=None):
        self.signed, self.me, self.version, self.wants, self.acts = signed, me, 1, [], []
        self.events, self.actions, self.sent = [], "on" if me else "unknown", []

    def want(self, on):
        self.wants.append(on)

    def act(self, action, params, label=""):
        self.acts.append((action, params, label))
        return "0" * 16

    def snapshot(self):
        return {"version": self.version, "status": "ok" if self.me else "signed_out", "error": "", "me": self.me, "me_at": 0,
                "actions": self.actions, "signed": self.signed, "sent": list(self.sent)}

    def pop_events(self):
        out, self.events = self.events, []
        return out


def make_mode(clock, me=None, **cfg):
    career = mock.Mock()
    career.net = FakeNet()
    career.net.state = (1, card(), 0.0, "ok", "")
    hk, net = FakeHotkey(), FakeMenuNet(bool(me), me)
    mode = ed.MenuMode(menu_cfg(**cfg), career, net=net, hotkey=hk, ui=FakeUI, clock=clock)
    return mode, hk, net


class MenuModeTest(unittest.TestCase):
    def test_parked_f7_opens_and_closes_the_full_menu(self):
        clock = Clock()
        mode, hk, net = make_mode(clock)
        mode.tick(clock(), 0.0)
        self.assertEqual((mode.state, mode.ui), ("closed", None))           # no Tk before the first F7
        hk.press()
        mode.tick(clock(), 3.0)
        self.assertEqual(mode.state, "menu")
        self.assertEqual(mode.ui.calls, ["open"])
        hk.press()
        mode.tick(clock(), 0.0)
        self.assertEqual(mode.state, "closed")
        self.assertEqual(net.wants, [True, False])                         # requests only while open

    def test_driving_f7_shows_only_the_read_only_card(self):
        clock = Clock()
        mode, hk, net = make_mode(clock)
        for kmh in (5.1, 80.0, 250.0):
            hk.press()
            mode.tick(clock(), kmh)
            self.assertEqual(mode.state, "peek", kmh)
            self.assertNotIn("open", mode.ui.calls)
            hk.press()
            mode.tick(clock(), kmh)
            self.assertEqual(mode.state, "closed")
        self.assertEqual(mode.ui.calls.count("show_peek"), 3)
        self.assertEqual(mode.ui.calls.count("hide_peek"), 3)

    def test_exactly_5_kmh_counts_as_parked(self):
        clock = Clock()
        mode, hk, _ = make_mode(clock)
        hk.press()
        mode.tick(clock(), ed.MENU_PARK_KMH)
        self.assertEqual(mode.state, "menu")

    def test_driving_off_closes_the_menu_to_the_card_after_a_second(self):
        clock = Clock()
        mode, hk, _ = make_mode(clock)
        hk.press()
        mode.tick(clock(), 0.0)
        for _ in range(45):                                                # 0.9 s at 50 Hz
            mode.tick(clock(), 40.0)
            clock.t += 0.02
        self.assertEqual(mode.state, "menu")
        mode.tick(clock(), 40.0)
        clock.t += 0.2
        mode.tick(clock(), 40.0)
        self.assertEqual(mode.state, "peek")
        self.assertEqual(mode.ui.calls[:3], ["open", "close", "show_peek"])

    def test_a_short_roll_does_not_close_it(self):
        clock = Clock()
        mode, hk, _ = make_mode(clock)
        hk.press()
        mode.tick(clock(), 0.0)
        for kmh in (8, 9, 0, 8, 9, 0) * 20:                                # rolling in the pits, never 1 s above 5
            clock.t += 0.3
            mode.tick(clock(), kmh)
        self.assertEqual(mode.state, "menu")

    def test_card_while_parked_plus_f7_opens_the_menu(self):
        clock = Clock()
        mode, hk, _ = make_mode(clock)
        hk.press()
        mode.tick(clock(), 60.0)
        self.assertEqual(mode.state, "peek")
        hk.press()
        mode.tick(clock(), 0.0)
        self.assertEqual(mode.state, "menu")
        self.assertEqual(mode.ui.calls[-2:], ["hide_peek", "open"])

    def test_redraws_at_most_4_times_a_second(self):
        clock = Clock()
        mode, hk, net = make_mode(clock)
        hk.press()
        mode.tick(clock(), 0.0)
        for _ in range(50):                                                # new data every tick for 1 s
            net.version += 1
            clock.t += 0.02
            mode.tick(clock(), 0.0)
        self.assertLessEqual(mode.ui.calls.count("render"), 5)
        self.assertGreaterEqual(mode.ui.calls.count("render"), 3)

    def test_esc_goes_back_and_closes_at_home(self):
        clock = Clock()
        mode, hk, _ = make_mode(clock)
        hk.press()
        mode.tick(clock(), 0.0)
        mode.go("contracts")
        mode.back()
        self.assertEqual((mode.state, mode.nav.screen), ("menu", "home"))
        mode.back()
        self.assertEqual(mode.state, "closed")

    def test_signed_out_actions_do_nothing(self):
        clock = Clock()
        mode, hk, net = make_mode(clock)
        hk.press()
        mode.tick(clock(), 0.0)
        mode.ask("buy_car", {"car": "ks_bmw_m2_coupe"})
        self.assertIsNone(mode.nav.modal)
        self.assertEqual(net.acts, [])

    def test_an_action_needs_its_confirm_box(self):
        clock = Clock()
        mode, hk, net = make_mode(clock, me=private_me())
        hk.press()
        mode.tick(clock(), 0.0)
        mode.ask("buy_car", {"car": "ks_alpine_a290_b"})
        self.assertEqual(net.acts, [])                                     # asked, not sent
        self.assertEqual(mode.nav.modal["title"], "Buy the Alpine A290")
        mode.back()                                                        # Esc = cancel
        self.assertIsNone(mode.nav.modal)
        self.assertEqual(net.acts, [])
        mode.ask("buy_car", {"car": "ks_alpine_a290_b"})
        mode.confirm()
        self.assertEqual(net.acts, [("buy_car", {"car": "ks_alpine_a290_b"}, "Buy the Alpine A290")])
        self.assertEqual(mode.toast[0], "wait")

    def test_actions_switched_off_on_the_website_say_so(self):
        clock = Clock()
        mode, hk, net = make_mode(clock, me=private_me())
        net.actions = "off"
        hk.press()
        mode.tick(clock(), 0.0)
        mode.ask("plate", {"text": "ABC"})
        self.assertIsNone(mode.nav.modal)
        self.assertEqual(net.acts, [])
        self.assertIn("not switched on yet", mode.toast[1])

    def test_website_answers_become_toasts_and_console_lines(self):
        clock = Clock()
        mode, hk, net = make_mode(clock, me=private_me())
        net.events.append(("ok", "Number plate: DVS 5: done"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mode.tick(clock(), 0.0)
        self.assertIn("[menu] Number plate: DVS 5: done", out.getvalue())
        self.assertEqual(mode.toast[:2], ("ok", "Number plate: DVS 5: done"))
        clock.t += ed.MENU_TOAST_S + 0.1
        mode.tick(clock(), 0.0)
        self.assertIsNone(mode.toast)

    def test_still_waiting_after_3_minutes(self):
        clock = Clock()
        mode, hk, net = make_mode(clock, me=private_me())
        net.sent = [{"cid": "a" * 16, "label": "Buy car", "state": "queued", "at": clock(), "result": ""}]
        clock.t += ed.MENU_WAIT_LONG_S + 1
        mode.tick(clock(), 0.0)
        self.assertEqual(mode.toast[:2], ("warn", "Buy car: still waiting for the career server"))
        mode.toast = None
        mode.tick(clock(), 0.0)
        self.assertIsNone(mode.toast)                                      # said once

    def test_settings_go_to_their_own_file_never_config_json(self):
        clock = Clock()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "menu_settings.json")
            with mock.patch.object(ed, "MENU_SETTINGS", path), mock.patch.object(ed, "CONFIG", os.path.join(tmp, "config.json")):
                mode, hk, _ = make_mode(clock)
                mode.set_setting("menu_accent", "red")
                mode.set_setting("menu_size", "large")
                mode.set_setting("menu_dim", False)
                mode.set_setting("relay_secret", "x")                      # not a setting
                self.assertFalse(ed.save_menu_setting("menu_accent", "<script>"))
                self.assertFalse(ed.save_menu_setting("menu_dim", 0))
                with open(path, encoding="utf-8") as f:
                    self.assertEqual(json.load(f), {"menu_accent": "red", "menu_size": "large", "menu_dim": False})
                self.assertFalse(os.path.exists(os.path.join(tmp, "config.json")))
                c = ed.load_menu_settings(menu_cfg())
                self.assertEqual((c["menu_accent"], c["menu_size"], c["menu_dim"]), ("red", "large", False))
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"menu_accent": "chartreuse", "menu_dim": "yes", "relay_url": "http://evil"}, f)
                c = ed.load_menu_settings(menu_cfg())
                self.assertEqual((c["menu_accent"], c["menu_dim"], c["relay_url"]), ("amber", True, BASE_CFG["relay_url"]))

    def test_the_demo_never_saves_settings(self):
        clock = Clock()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "menu_settings.json")
            with mock.patch.object(ed, "MENU_SETTINGS", path):
                mode, _, _ = make_mode(clock)
                mode.demo = True
                mode.set_setting("menu_accent", "red")
            self.assertFalse(os.path.exists(path))


class MenuNetTest(unittest.TestCase):
    def _no_token_outside_the_header(self, web):
        for call in web.calls:
            self.assertEqual(call["method"], "POST")
            self.assertNotIn("?", call["url"])
            self.assertNotIn(TOKEN, call["url"])
            self.assertNotIn(TOKEN, (call["data"] or b"").decode("utf-8"))
            self.assertEqual(call["headers"]["X-evo-token"], TOKEN)
            self.assertTrue(call["headers"]["User-agent"].startswith(f"ChilledDVS-EVO-Drift/{ed.APP_VERSION}"))
            self.assertEqual(sorted(call["headers"]), ["Accept", "Content-type", "User-agent", "X-evo-token"])

    def test_poll_posts_with_the_token_in_the_header_only(self):
        web = FakeWeb()
        web.script.append(private_me())
        net = make_menu_net(web)
        net.poll()
        self._no_token_outside_the_header(web)
        self.assertEqual(web.calls[0]["url"], ME_URL)
        self.assertEqual(json.loads(web.calls[0]["data"]), {"v": ""})
        s = net.snapshot()
        self.assertEqual((s["status"], s["actions"]), ("ok", "on"))
        self.assertEqual(s["me"]["private"]["driver"], "Max Eifel")
        self.assertNotIn(TOKEN, json.dumps(s, default=str))
        self.assertNotIn(TOKEN, repr(net))
        self.assertEqual(web.read_sizes, [ed.MENU_MAX_BYTES + 1])

    def test_unchanged_keeps_the_data_and_sends_the_version(self):
        web = FakeWeb()
        web.script += [private_me(), {"ok": True, "known": True, "v": "demo", "unchanged": True, "pending": [], "next_poll_s": 15}]
        net = make_menu_net(web)
        net.poll()
        net.poll()
        self.assertEqual(json.loads(web.calls[1]["data"]), {"v": "demo"})
        self.assertEqual(net.snapshot()["me"]["private"]["money"], 12450)
        self.assertEqual(net.snapshot()["actions"], "off")                 # no "actions": true in that answer
        self.assertNotIn("actions", net.snapshot()["me"])                  # the old answer's flag is not kept

    def test_actions_flag_comes_from_the_website(self):
        web = FakeWeb()
        me = private_me()
        del me["actions"]
        web.script.append(me)
        net = make_menu_net(web)
        net.poll()
        self.assertEqual(net.snapshot()["actions"], "off")

    def test_the_token_never_goes_to_plain_http_or_a_url_with_a_query(self):
        for url in ("http://chilleddvs.com/api/evo-app/me", "https://chilleddvs.com/api/evo-app/me?token=x",
                    "https://chilleddvs.com/api/evo-app/me#x", "https://user:pw@chilleddvs.com/api/evo-app/me", "ftp://x/y", "", None):
            web = FakeWeb()
            net = make_menu_net(web, me_url=url)
            self.assertFalse(net.signed, url)
            self.assertIn("https", net.why_off)
            self.assertFalse(net.due())
            self.assertEqual(web.calls, [])
        self.assertTrue(ed.token_url_ok("https://chilleddvs.com/api/evo-app/me"))
        self.assertTrue(ed.token_url_ok("http://127.0.0.1:8080/api/evo-app/me"))     # a test server on this PC
        self.assertTrue(ed.token_url_ok("http://localhost:8080/api/evo-app/me"))
        self.assertFalse(ed.token_url_ok("http://192.0.2.1/api/evo-app/me"))
        for tok in ("", None, "   ", "x" * 3000, "a\nb"):
            self.assertFalse(make_menu_net(FakeWeb(), token=tok).signed, tok)

    def test_graceful_when_the_website_says_no(self):
        clock = Clock()
        cases = ((http_error(404), "off", ed.MENU_POLL_MAX_S), (http_error(403), "off", ed.MENU_POLL_MAX_S),
                 (http_error(503), "busy", ed.MENU_RETRY_S[0]), (urllib.error.URLError("down"), "offline", ed.MENU_RETRY_S[0]),
                 (TimeoutError(), "offline", ed.MENU_RETRY_S[0]), (b"<html>not json", "busy", ed.MENU_RETRY_S[0]))
        for answer, status, wait in cases:
            web = FakeWeb()
            web.script.append(answer)
            net = make_menu_net(web, clock)
            net.open = True
            net.poll()
            self.assertEqual(net.snapshot()["status"], status, answer)
            self.assertEqual(net.next_at - clock(), wait, answer)
            self.assertIsNone(net.snapshot()["me"])

    def test_a_refused_token_stops_polling(self):
        clock = Clock()
        web = FakeWeb()
        web.script.append(http_error(401, b'{"ok": false, "error": "bad key"}'))
        net = make_menu_net(web, clock)
        net.open = True
        net.poll()
        self.assertEqual(net.snapshot()["status"], "bad_key")
        clock.t += 10 ** 6
        self.assertFalse(net.due())

    def test_slow_down_keeps_what_it_has(self):
        clock = Clock()
        web = FakeWeb()
        web.script += [private_me(), urllib.error.HTTPError(ME_URL, 429, "x", {"Retry-After": "12"}, io.BytesIO(b""))]
        net = make_menu_net(web, clock)
        net.poll()
        net.poll()
        s = net.snapshot()
        self.assertEqual((s["status"], s["me"]["private"]["money"]), ("ok", 12450))
        self.assertEqual(net.next_at - clock(), 12)

    def test_errors_never_carry_the_token(self):
        class Boom(Exception):
            pass

        def opener(req, timeout=None):
            raise Boom(f"failed for {req.full_url} with {req.get_header('X-evo-token')}")
        net = ed.MenuNet(ME_URL, ACT_URL, TOKEN, clock=Clock(), opener=opener, sleep=lambda s: None)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            net.poll()
            cid = net.act("plate", {"text": "ABC"}, "Number plate")
            net.send(cid, "plate", {"text": "ABC"})
        text = out.getvalue() + json.dumps(net.snapshot(), default=str) + repr(net) + json.dumps(list(net.events))
        self.assertNotIn(TOKEN, text)
        self.assertEqual(net.snapshot()["status"], "offline")

    def test_an_action_posts_its_id_and_is_retried_once_with_the_same_id(self):
        web = FakeWeb()
        web.script += [urllib.error.URLError("blip"), {"ok": True, "item": {"id": 7, "status": "queued", "label": "Number plate: ABC"}}]
        net = make_menu_net(web)
        cid = net.act("plate", {"text": "ABC"}, "New number plate")
        self.assertRegex(cid, r"^[0-9a-f]{16}$")
        net.send(cid, "plate", {"text": "ABC"})
        self._no_token_outside_the_header(web)
        bodies = [json.loads(c["data"]) for c in web.calls]
        self.assertEqual(bodies, [{"action": "plate", "params": {"text": "ABC"}, "cid": cid}] * 2)
        self.assertEqual([c["url"] for c in web.calls], [ACT_URL] * 2)
        sent = net.snapshot()["sent"][0]
        self.assertEqual((sent["state"], sent["id"]), ("queued", 7))
        self.assertTrue(net.busy())
        # the next /me answer says it is done
        web.script.append(private_me(pending=[{"id": 7, "label": "Number plate: ABC", "status": "done", "result": "plate set"}]))
        net.poll()
        self.assertEqual(net.snapshot()["sent"][0]["state"], "done")
        self.assertIn(("ok", "New number plate: plate set"), list(net.events))
        self.assertFalse(net.busy())

    def test_two_network_failures_give_up_and_say_check_history(self):
        web = FakeWeb()
        web.script += [urllib.error.URLError("a"), urllib.error.URLError("b")]
        net = make_menu_net(web)
        cid = net.act("buy_car", {"car": "x"}, "Buy")
        net.send(cid, "buy_car", {"car": "x"})
        self.assertEqual(len(web.calls), 2)
        self.assertEqual(net.snapshot()["sent"][0]["state"], "failed")
        self.assertIn("check Pay history", net.snapshot()["sent"][0]["result"])

    def test_action_refusals(self):
        for answer, want in ((http_error(404), "not switched on yet"), (http_error(403), "not switched on yet"),
                             (http_error(400, b'{"ok": false, "error": "not enough money"}'), "not enough money"),
                             (http_error(429), "slow down"), (http_error(503), "busy"),
                             (http_error(401), "sign-in was refused: F7 > Settings > Sign in with Steam")):
            web = FakeWeb()
            web.script.append(answer)
            net = make_menu_net(web)
            cid = net.act("buy_car", {"car": "x"}, "Buy")
            net.send(cid, "buy_car", {"car": "x"})
            s = net.snapshot()["sent"][0]
            self.assertEqual(s["state"], "failed", answer)
            self.assertIn(want, s["result"], answer)
        self.assertEqual(net.snapshot()["status"], "bad_key")

    def test_only_the_last_ten_actions_are_kept(self):
        net = make_menu_net(FakeWeb())
        for i in range(25):
            net.act("plate", {"text": str(i)})
        self.assertEqual(len(net.snapshot()["sent"]), ed.MENU_KEEP_SENT)

    def test_no_requests_while_closed(self):
        clock = Clock()
        net = make_menu_net(FakeWeb(), clock)
        self.assertFalse(net.due())                        # closed: nothing at all
        net.want(True)
        self.assertTrue(net.due())
        net.want(False)
        clock.t += 3600
        self.assertFalse(net.due())

    def test_signed_out_starts_no_thread(self):
        before = threading.active_count()
        net = ed.MenuNet(ME_URL, ACT_URL, "", clock=Clock()).start()
        self.assertEqual((net.signed, net.status), (False, "signed_out"))
        self.assertEqual(threading.active_count(), before)


class MenuConfigTest(unittest.TestCase):
    def test_a_v4_config_gets_the_menu_on_f7(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(dict(BASE_CFG, drag_token=TOKEN), f)               # a 4.0 config: no menu keys
            with mock.patch.object(ed, "CONFIG", path):
                c = ed.cfg()
        self.assertEqual((c["menu"], c["menu_key"], c["menu_accent"]), (True, "F7", "amber"))
        self.assertEqual((c["menu_url"], c["menu_action_url"], c["menu_web_url"]),
                         (ME_URL, ACT_URL, "https://chilleddvs.com/evo/me"))

    def test_urls_follow_a_test_relay(self):
        c = ed.menu_defaults({"relay_url": "http://127.0.0.1:8099/webhook/drift"})
        self.assertEqual(c["menu_url"], "http://127.0.0.1:8099/api/evo-app/me")
        self.assertTrue(ed.token_url_ok(c["menu_url"]))

    def test_example_config_has_the_menu_on(self):
        with open(os.path.join(HERE, "config.example.json"), encoding="utf-8") as f:
            ex = json.load(f)
        self.assertIs(ex["menu"], True)
        self.assertNotIn("menu_url", ex)                    # the URLs follow relay_url; nobody has to type them

    def test_make_menu_needs_the_menu_and_the_career(self):
        self.assertEqual(ed.make_menu(menu_cfg(menu=False), object()), (None, None))
        self.assertEqual(ed.make_menu(menu_cfg(), None), (None, None))

    def test_a_bad_menu_key_falls_back_to_f7(self):
        clock = Clock()
        mode, _, _ = make_mode(clock, menu_key="Ctrl+Alt+Q")
        self.assertEqual(mode.key, "F7")
        mode, _, _ = make_mode(clock, menu_key="f8")
        self.assertEqual(mode.key, "F8")

    def test_menu_scale(self):
        self.assertEqual(ed.menu_scale(1920, 1080), 1.0)
        self.assertAlmostEqual(ed.menu_scale(2560, 1440), 4 / 3)
        self.assertEqual(ed.menu_scale(3840, 2160), 2.0)
        self.assertAlmostEqual(ed.menu_scale(1280, 720), 0.9)
        for sw, sh in ((1280, 720), (1024, 600), (800, 600), (3440, 1440)):
            for size in ed.MENU_SIZES:
                s = ed.menu_scale(sw, sh, size)
                self.assertLessEqual(ed.MENU_W * s, sw + 0.01)
                self.assertLessEqual(ed.MENU_H * s, sh + 0.01)


class MenuRunLiveTest(unittest.TestCase):
    _run = RunLiveTest._run

    def test_the_menu_is_ticked_with_the_speed(self):
        seen = []

        class Menu:
            key = "F7"
            net = mock.Mock(signed=False, why_off="")

            def tick(self, now, kmh):
                seen.append(kmh)

            def active(self):
                return False
        c = menu_cfg(career_overlay=False, drag=False, overlay=False, invert_angle=False)
        _, out = self._run(c, loops=30, menu=Menu())
        self.assertEqual(len(seen), 30)
        self.assertIn("MENU ON: F7", out)
        self.assertIn("Not signed in yet: F7 > Settings > Sign in with Steam", out)

    def test_a_crashing_menu_never_stops_the_scorer(self):
        class Menu:
            key = "F7"
            net = mock.Mock(signed=True, why_off="")

            def tick(self, now, kmh):
                raise RuntimeError("menu broke")

            def active(self):
                return False
        c = menu_cfg(career_overlay=False, drag=False, overlay=False, invert_angle=False)
        ticks, out = self._run(c, loops=60, menu=Menu())
        self.assertEqual(len(ticks), 60)                                       # the career strip kept ticking
        self.assertEqual(out.count("[menu] error: RuntimeError('menu broke')"), 1)
        self.assertIn("Signed in.", out)
        self.assertNotIn(TOKEN, out)


class MenuRenderTest(unittest.TestCase):
    """Every screen drawn into a hidden Tk window (nothing appears on screen): no drawing error, no exception, with
    the demo data, signed out, with features and actions off, and with junk from the network."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk_root()                                       # shared, destroyed in tearDownModule
        except Exception as e:                                         # no display: skip, never fail
            raise unittest.SkipTest(f"no Tk: {e}")

    def _mode(self, me=None, signed=True):
        career = mock.Mock()
        career.net = FakeNet()
        career.net.state = (1, card(weekly=None, sponsor=None, medals={"gold": 1}, chapter={"done": 1, "of": 5}, club=None), 0.0, "ok", "")
        net = ed._DemoMenuNet(signed, me=me)
        mode = ed.MenuMode(menu_cfg(), career, net=net, hotkey=FakeHotkey(), ui=lambda m: ed.MenuUI(m, self.root, screen=(1920, 1080)),
                           demo=True)
        mode.ui = mode._ui()
        mode.ui._build()                                                   # withdrawn: never shown
        mode.state = "menu"
        return mode, net

    def _all_screens(self, mode):
        targets = ["home"] + [f"sec-{s[0]}" for s in ed.MENU_SECTIONS] + [t for s in ed.MENU_SECTIONS for t, _l, _a in s[4] if t != "web"]
        targets += ["club:bets", "club:sponsors", "garage:dealer", "garage:titles"]
        broken = []
        for t in targets:
            mode.go(t)
            mode._data_key = None
            mode.ui.render()
            for i in mode.ui.cv.find_all():
                if mode.ui.cv.type(i) == "text" and "could not be drawn" in mode.ui.cv.itemcget(i, "text"):
                    broken.append(t)
        return broken

    def test_every_screen_signed_in(self):
        mode, _ = self._mode()
        self.assertEqual(self._all_screens(mode), [])

    def test_every_screen_signed_out(self):
        mode, _ = self._mode(signed=False)
        self.assertEqual(self._all_screens(mode), [])

    def test_features_and_actions_off(self):
        me = private_me()
        for f in me["features"].values():
            f["enabled"] = False
        mode, net = self._mode(me=me)
        net.actions = "off"
        self.assertEqual(self._all_screens(mode), [])

    def test_confirm_boxes_toast_and_card(self):
        mode, _ = self._mode()
        for action, params in (("buy_car", {"car": "ks_alpine_a290_b"}), ("sell_car", {"car": "ks_bmw_m2_coupe"}),
                               ("bet_offer", {"to": "Kai.R", "stake": 1000}), ("club_enter", {"level": "elite"})):
            mode.ask(action, params)
            self.assertIsNotNone(mode.nav.modal)
            self.assertEqual(mode.ui.cv.itemcget(mode.ui.cv.find_withtag("art")[0], "state"), "hidden")
            mode.back()
        mode.go("garage:titles")
        mode.ui._plate_box()
        self.assertEqual(mode.nav.modal["entry"], "plate")
        mode.ui._entry_var.set("ab<script>!x9")
        self.assertEqual(mode.ui._entry_var.get(), "ABSCRIPT")             # letters, digits, space, dash; 8 max
        mode.back()
        mode.toast = ("err", "x" * 300, 10 ** 12)
        mode.ui.render()
        import tkinter
        mode.state = "peek"
        with mock.patch.object(ed, "_click_through", lambda win, alpha=235: None), \
                mock.patch.object(tkinter.Wm, "deiconify", lambda self: None):               # nothing appears on screen
            mode.ui.show_peek()
            self.assertIn("Park and press F7", " ".join(mode.ui.pcv.itemcget(i, "text") for i in mode.ui.pcv.find_all()
                                                         if mode.ui.pcv.type(i) == "text"))
        mode.ui.hide_peek()

    def test_the_plate_box_survives_a_redraw(self):
        mode, _ = self._mode()
        mode.go("garage:titles")
        mode.ui._plate_box()
        box = mode.ui._plate_e
        mode.ui._entry_var.set("NEW 1")
        mode.toast = ("ok", "something happened", 10 ** 12)
        mode.ui.render()
        self.assertIs(mode.ui._plate_e, box)
        self.assertEqual(mode.nav.modal["params"], {"text": "NEW 1"})
        mode.back()
        mode.ui.render()
        self.assertIsNone(mode.ui._plate_e)
        self.assertFalse(box.winfo_exists())

    def test_junk_from_the_network_never_breaks_a_screen(self):
        n = 0
        for me in junk_variants(private_me(), seed=11, n=8):
            mode, _ = self._mode(me=me)
            self._all_screens(mode)                                        # may say "could not be drawn", never raise
            n += 1
        self.assertEqual(n, 8)


# ====================================================================================================================
# 5.1 (2026-12-17): accepted bets (EVO-01), bet-offer alert (EVO-09), the lobby catch (EVO-13), drag token guard (EVO-14)
# ====================================================================================================================
EC_PATH = os.path.join(HERE, os.pardir, "evo-leaderboard", "evo_career.py")      # the engine next door (Nords)
APP_ME_KEYS = ("driver", "rank", "rank_xp", "xp", "next_rank", "next_xp", "money", "pos", "finishes", "routes", "pbs",
               "records", "races", "wins", "drag_wins", "cars", "title", "last", "badges", "garage", "starter_claimed",
               "titles", "title_id", "plate", "routes_done", "bets", "contracts", "achievements")   # server.py _EVO_APP_ME_KEYS


def _engine():
    if not os.path.exists(EC_PATH):
        raise unittest.SkipTest("evo_career.py not next door")
    import importlib.util
    spec = importlib.util.spec_from_file_location("evo_career_for_app_test", EC_PATH)
    ec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ec)
    cfg_path = os.path.join(os.path.dirname(EC_PATH), "career_config.json")
    with open(cfg_path, encoding="utf-8") if os.path.exists(cfg_path) else contextlib.nullcontext(None) as f:
        user = json.load(f) if f else {}
    return ec, ec.merged_config(user)


def engine_app_me(ec, doc, sid):
    """What POST /api/evo-app/me answers for this driver (server.py _evo_app_me, actions on), built from the engine's
    real private_doc."""
    me = doc["players"][ec.private_key(sid)]
    private = {k: me[k] for k in APP_ME_KEYS if k in me}
    private["history"] = me["history"][:20]
    private["shop"] = doc["shop"]
    return {"ok": True, "known": True, "v": "x", "data_age_s": 5, "next_poll_s": 15, "pending": [], "actions": True,
            "unchanged": False, "driver": me["driver"], "server": "nords", "private": private, "features": {},
            "drivers": list(doc["drivers"])}


class BetStateFromTheEngineTest(unittest.TestCase):
    """EVO-01: 5.0 looked for "accepted", the engine writes "active": every accepted bet vanished from My bets."""
    A, B = "7656119" + "0" * 9 + "1", "7656119" + "0" * 9 + "2"

    def _doc(self, accept=True, missed=False):
        ec, c = _engine()
        t0 = time.time() - 600
        ts = lambda dt: ec.now_ts(t0 + dt)                                  # noqa: E731
        runs = [{"sig": f"{ts(i)}|c{i}|x", "type": "run", "ts": ts(i), "kind": "TIMEATTACK", "aid": "111", "sid": sid,
                 "driver": name, "ms": 120000 + i} for i, (sid, name) in enumerate(((self.A, "Alpha Driver"), (self.B, "Bravo Driver")))]
        led = [{"sig": "web|bet_offer|1", "type": "bet_offer", "ts": ts(60), "seq": 1, "sid": self.A, "bet": "aaaaaaaaaa",
                "to": self.B, "stake": 1000, "t": t0 + 60}]
        if accept:
            led.append({"sig": "web|bet_accept|2", "type": "bet_accept", "ts": ts(120), "seq": 2, "sid": self.B,
                        "bet": "aaaaaaaaaa", "t": t0 + 120})
        if missed:          # R24 (EVO-02): both raced, but the lobby opened at +90 s, before the accept at +120 s
            led.append({"sig": f"{ts(90)}.000|R|9999|37", "type": "race", "ts": ts(170), "kind": "RACE", "aid": "9999",
                        "players": [{"sid": self.B, "driver": "Bravo Driver", "pos": 1, "status": "finished"},
                                    {"sid": self.A, "driver": "Alpha Driver", "pos": 2, "status": "finished"}]})
            led.sort(key=lambda e: e["ts"])
        result = ec.compute(runs + led, c, now=t0 + 180)
        return ec, ec.private_doc(result, c)

    def test_the_engine_says_active_and_both_drivers_see_it_under_my_bets(self):
        ec, doc = self._doc()
        for sid, other in ((self.A, "Bravo Driver"), (self.B, "Alpha Driver")):
            raw = doc["players"][ec.private_key(sid)]["bets"]
            self.assertEqual([b["state"] for b in raw], ["active"])            # what the engine really writes
            d = ed.menu_data(card(), engine_app_me(ec, doc, sid), token=True)
            offers, mine = ed.bet_lists(d)
            self.assertEqual(offers, [])
            self.assertEqual([(b["other"], b["state"], b["stake"]) for b in mine], [(other, "active", 1000)])
            self.assertRegex(mine[0]["expires"], r"^\d\d:\d\d$")             # the race window end is shown

    def test_an_open_offer_is_an_offer_for_one_and_waiting_for_the_other(self):
        ec, doc = self._doc(accept=False)
        da = ed.menu_data(card(), engine_app_me(ec, doc, self.A), token=True)
        db = ed.menu_data(card(), engine_app_me(ec, doc, self.B), token=True)
        self.assertEqual(ed.bet_lists(da)[0], [])
        self.assertEqual([b["state"] for b in ed.bet_lists(da)[1]], ["offered"])
        self.assertEqual([b["other"] for b in ed.bet_lists(db)[0]], ["Alpha Driver"])
        self.assertEqual(db["offers"], ed.bet_lists(db)[0])
        self.assertEqual(ed.bet_lists(db)[1], [])

    def test_the_5_0_word_still_reads_as_active(self):
        me = private_me()
        me["private"]["bets"] = [{"id": "c2b3d4e5f6", "role": "from", "other": "Lotte_88", "stake": 500, "state": "accepted"}]
        self.assertEqual([b["state"] for b in ed.bet_lists(ed.menu_data(card(), me))[1]], ["active"])

    def test_demo_data_uses_the_engine_word(self):
        states = {b["state"] for b in ed._demo_private()["private"]["bets"]}
        self.assertIn("active", states)
        self.assertNotIn("accepted", states)


class BetLobbyTextTest(unittest.TestCase):
    """EVO-13: a race whose lobby opened before the accept never counts; every bet text says so."""

    def test_offer_and_accept_boxes_say_the_lobby_catch(self):
        d = ed.menu_data(card(), private_me(), token=True)
        for action, params in (("bet_offer", {"to": "Kai.R", "stake": 1000}), ("bet_accept", {"bet": "b1a2c3d4e5"})):
            note = ed.confirm_for(action, params, d)["note"]
            self.assertIn(ed.BET_LOBBY_NOTE, note, action)
            self.assertIn("both DNF = money back", note)
        self.assertIn("lobby", ed.BET_LOBBY_NOTE)


class BetOfferAlertTest(unittest.TestCase):
    """EVO-09: an offer for you lasts 30 minutes and showed only in the open menu. 5.1: the card, the strip, the console,
    and a slow check (every MENU_POLL_IDLE_S) while the menu is closed, only signed in and on a server."""

    def _mode(self, me=None, connected=True, **cfg):
        clock = Clock()
        mode, hk, net = make_mode(clock, me=me if me is not None else private_me(), **cfg)
        mode.career.net.connected = [True] if connected else []
        mode.career.view = ed.CareerView("Max Eifel")
        return clock, mode, net

    def test_peek_card_names_the_offer(self):
        v = ed.peek_view(ed.menu_data(card(), private_me(), token=True))
        self.assertEqual(v["offer"], "Bet offer: Kai.R €1,000 · answer by 23:40")
        self.assertEqual(ed.peek_view(ed.menu_data(card(), None))["offer"], "")

    def test_a_new_offer_says_so_once_on_the_console_and_the_strip(self):
        clock, mode, net = self._mode()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mode.tick(clock(), 0.0)
            mode.tick(clock(), 0.0)
            net.version += 1                                               # new data, same offer: no second alert
            mode.tick(clock(), 0.0)
        self.assertEqual(out.getvalue().count("Bet offer from Kai.R"), 1)
        self.assertIn("Park and press F7 to answer by 23:40", out.getvalue())
        until, text, colour = mode.career.view.flash[3]
        self.assertEqual((text, colour), ("BET OFFER: Kai.R €1,000 · F7 by 23:40", ed.C_GOLD))
        self.assertAlmostEqual(until, clock() + ed.MENU_OFFER_FLASH_S)
        self.assertLessEqual(len(text), ed.CAREER_LINE_MAX)
        lines = mode.career.view.lines(clock(), card(), clock(), "ok", "")
        self.assertEqual(lines["l3"], text)                                # the strip shows it
        self.assertIsNone(mode.toast)                                      # closed: no toast to draw
        # a second offer arrives
        me = private_me()
        me["private"]["bets"] = me["private"]["bets"] + [{"id": "e4d5f6a7b8", "role": "to", "other": "Nina", "stake": 700,
                                                          "state": "offered", "expires": "2026-12-16 23:59:00"}]
        net.me, net.version = me, net.version + 1
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mode.tick(clock(), 0.0)
        self.assertIn("Bet offer from Nina", out.getvalue())
        self.assertNotIn("Kai.R", out.getvalue())

    def test_menu_open_gets_a_toast(self):
        clock, mode, net = self._mode()
        mode.hotkey.press()
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(clock(), 0.0)
        self.assertEqual(mode.state, "menu")
        self.assertEqual(mode.toast[0], "info")
        self.assertIn("Bet offer from Kai.R", mode.toast[1])

    def test_slow_check_while_closed_only_signed_in_on_a_server_and_not_switched_off(self):
        clock, mode, net = self._mode()
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(clock(), 0.0)
        self.assertEqual(net.idle_s, ed.MENU_POLL_IDLE_S)
        mode.career.net.connected = []                                     # left the server
        mode.tick(clock(), 0.0)
        self.assertEqual(net.idle_s, 0)
        clock, mode, net = self._mode(menu_offer_alerts=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mode.tick(clock(), 0.0)
        self.assertEqual(net.idle_s, 0)
        self.assertNotIn("Bet offer", out.getvalue())
        self.assertNotIn(3, mode.career.view.flash)
        clock, mode, net = self._mode(me={"ok": True, "known": False})     # signed in, no career: nothing to say
        with contextlib.redirect_stdout(io.StringIO()):
            mode.tick(clock(), 0.0)
        self.assertNotIn(3, mode.career.view.flash)

    def test_menu_net_idle_polls_never_faster_than_idle_s_and_never_signed_out_or_refused(self):
        clock = Clock()
        web = FakeWeb()
        web.script += [private_me(), private_me()]
        net = make_menu_net(web, clock)
        self.assertFalse(net.due())                                        # idle_s 0: the 5.0 rule (nothing while closed)
        net.idle_s = ed.MENU_POLL_IDLE_S
        self.assertTrue(net.due())                                         # first check at once
        net.poll()
        self.assertEqual(len(web.calls), 1)
        clock.t += ed.MENU_POLL_IDLE_S - 1
        self.assertFalse(net.due())
        clock.t += 1
        self.assertTrue(net.due())
        net.want(True)                                                     # open: the 15 s rule again
        net.poll()
        clock.t += ed.MENU_POLL_OPEN_S
        self.assertTrue(net.due())
        self.assertFalse(make_menu_net(FakeWeb(), clock, token="").due())  # signed out
        refused = make_menu_net(FakeWeb(), clock)
        refused.idle_s = ed.MENU_POLL_IDLE_S
        refused.status = "bad_key"
        self.assertFalse(refused.due())

    def test_config_default_is_on(self):
        self.assertIs(menu_cfg()["menu_offer_alerts"], True)


class DragTokenUrlGuardTest(unittest.TestCase):
    """EVO-14: the drag token went to drag_url without the token_url_ok check the menu has."""

    def test_token_only_to_https_or_this_pc(self):
        for url, sent in ((DRAG_URL, True), ("http://127.0.0.1:8080/webhook/drag", True),
                          ("http://chilleddvs.com/webhook/drag", False), ("https://chilleddvs.com/webhook/drag?x=1", False),
                          ("https://u:p@chilleddvs.com/webhook/drag", False), ("ftp://chilleddvs.com/x", False)):
            web = FakeWeb()
            web.script.append(relay_reply(auth="no_token" if not sent else "verified"))
            with mock.patch.object(ed.DragNet, "_loop", lambda self: None):
                net = ed.DragNet(url, SECRET, "Chilled DVS", TOKEN)
            with mock.patch.object(ed.urllib.request, "urlopen", web):
                net._post({"action": "poll"})
            body = json.loads(web.calls[0]["data"])
            self.assertEqual("drag_token" in body, sent, url)
            self.assertEqual(bool(net.token_off), not sent, url)
            if not sent:
                self.assertNotIn(TOKEN, json.dumps(web.calls[0], default=str))

    def test_the_console_says_why_instead_of_no_token(self):
        with mock.patch.object(ed.DragNet, "_loop", lambda self: None):
            mode = ed.DragMode(dict(BASE_CFG, drag_url="http://chilleddvs.com/webhook/drag", drag_token=TOKEN))
        mode.net.auth = "no_token"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mode._auth_note()
        self.assertIn("drag_url must be https", out.getvalue())
        self.assertNotIn(TOKEN, out.getvalue())
        self.assertNotIn("the app is not signed in", out.getvalue())


class BetScreenRenderTest(unittest.TestCase):
    """The Bets tab drawn (hidden window) from the engine's own output: the accepted bet is on screen."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk_root()                                       # shared, destroyed in tearDownModule
        except Exception as e:                                         # no display: skip, never fail
            raise unittest.SkipTest(f"no Tk: {e}")

    def test_accepted_bet_and_lobby_note_on_the_bets_tab(self):
        ec, doc = BetStateFromTheEngineTest()._doc()
        me = engine_app_me(ec, doc, BetStateFromTheEngineTest.A)
        career = mock.Mock()
        career.net = FakeNet()
        career.net.state = (1, card(), 0.0, "ok", "")
        mode = ed.MenuMode(menu_cfg(), career, net=ed._DemoMenuNet(True, me=me), hotkey=FakeHotkey(),
                           ui=lambda m: ed.MenuUI(m, self.root, screen=(1920, 1080)), demo=True)
        mode.ui = mode._ui()
        mode.ui._build()
        mode.state = "menu"
        mode.go("club:bets")
        mode.ui.render()
        texts = " | ".join(mode.ui.cv.itemcget(i, "text") for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text")
        self.assertIn("vs Bravo Driver", texts)
        self.assertIn("Accepted: open a new race lobby together", texts)
        self.assertNotIn("No open bets.", texts)
        self.assertNotIn("could not be drawn", texts)

    def test_a_race_that_did_not_count_is_named(self):
        """R24 (EVO-02): the engine names the race whose lobby opened before the accept; My bets says it."""
        ec, doc = BetStateFromTheEngineTest()._doc(missed=True)
        raw = doc["players"][ec.private_key(BetStateFromTheEngineTest.A)]["bets"][0]
        if "missed" not in raw:
            self.skipTest("evo_career.py next door is older than R24")
        me = engine_app_me(ec, doc, BetStateFromTheEngineTest.A)
        d = ed.menu_data(card(), me, token=True)
        self.assertEqual(d["bets"][0]["missed"], raw["missed"]["at"][11:16])
        career = mock.Mock()
        career.net = FakeNet()
        career.net.state = (1, card(), 0.0, "ok", "")
        mode = ed.MenuMode(menu_cfg(), career, net=ed._DemoMenuNet(True, me=me), hotkey=FakeHotkey(),
                           ui=lambda m: ed.MenuUI(m, self.root, screen=(1920, 1080)), demo=True)
        mode.ui = mode._ui()
        mode.ui._build()
        mode.state = "menu"
        mode.go("club:bets")
        texts = " | ".join(mode.ui.cv.itemcget(i, "text") for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text")
        self.assertIn(f"Race at {raw['missed']['at'][11:16]} did not count", texts)


class MenuKeyboardTest(unittest.TestCase):
    """5.1 (EVO-08): the F7 menu from the keyboard (wheel rigs, VR): Tab / Shift+Tab / Up / Down move a focus ring over
    everything clickable, Enter / Space press it, Enter with nothing focused confirms a box, Left / Right turn pages
    (else move), Esc goes back. Drawn into a hidden window, keys called directly (a withdrawn window gets no events)."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk_root()                                       # shared, destroyed in tearDownModule
        except Exception as e:                                         # no display: skip, never fail
            raise unittest.SkipTest(f"no Tk: {e}")

    def _mode(self):
        career = mock.Mock()
        career.net = FakeNet()
        career.net.state = (1, card(weekly=None, sponsor=None, medals={"gold": 1}, chapter={"done": 1, "of": 5}, club=None), 0.0, "ok", "")
        mode = ed.MenuMode(menu_cfg(), career, net=ed._DemoMenuNet(True), hotkey=FakeHotkey(),
                           ui=lambda m: ed.MenuUI(m, self.root, screen=(1920, 1080)), demo=True)
        mode.ui = mode._ui()
        mode.ui._build()
        mode.state = "menu"
        mode.ui.render()
        return mode, mode.ui

    def _ring(self, ui):
        rings = ui.cv.find_withtag("focusring")
        return ui.cv.bbox(rings[0]) if rings else None

    def test_every_key_is_bound(self):
        _, ui = self._mode()
        for seq in ("<Tab>", "<Shift-Tab>", "<Up>", "<Down>", "<Return>", "<KP_Enter>", "<space>", "<Left>", "<Right>", "<Escape>"):
            self.assertTrue(ui.win.bind(seq), seq)

    def test_tab_starts_on_the_page_content_and_wraps(self):
        mode, ui = self._mode()
        self.assertIsNone(self._ring(ui))                                  # nothing focused until a key is used
        self.assertGreater(ui._content_from, 0)                            # the rail and header come first in draw order
        self.assertEqual(ui._key_move(1), "break")                         # Tk's own Tab traversal never runs
        self.assertEqual(ui.focus_i, ui._content_from)
        ring, item = self._ring(ui), ui.cv.bbox(ui.focusables[ui.focus_i][0])
        self.assertTrue(ring[0] < item[0] and ring[2] > item[2])           # the ring is around the focused thing
        n = len(ui.focusables)
        for _ in range(n):
            ui._key_move(1)
        self.assertEqual(ui.focus_i, ui._content_from)                     # all the way round
        ui.focus_i = None
        ui._key_move(-1)
        self.assertEqual(ui.focus_i, n - 1)                                # Shift+Tab / Up from nothing: the last one

    def test_enter_presses_the_focused_tile_and_a_new_screen_starts_unfocused(self):
        mode, ui = self._mode()
        ui._key_move(1)
        before = mode.nav.screen
        ui._key_activate()
        self.assertNotEqual(mode.nav.screen, before)
        self.assertIsNone(ui.focus_i)
        self.assertIsNone(self._ring(ui))

    def test_confirm_box_has_its_own_focus_and_gives_the_old_one_back(self):
        mode, ui = self._mode()
        mode.go("club:bets")
        ui._key_move(1)
        ui._key_move(1)
        kept = ui.focus_i
        mode.ask("bet_offer", {"to": "Kai.R", "stake": 1000})
        self.assertIsNotNone(mode.nav.modal)
        self.assertIsNone(ui.focus_i)
        scope = ui._focus_scope()
        self.assertEqual(len(scope), 2)                                    # Cancel and Offer bet, nothing behind the box
        ui._key_move(1)
        self.assertEqual(ui.focus_i, 0)                                    # Tab in a box: Cancel first (the safe one)
        ui._key_activate()
        self.assertIsNone(mode.nav.modal)                                  # Enter on Cancel = cancel
        self.assertEqual(ui.focus_i, kept)                                 # back where it was
        mode.ask("bet_offer", {"to": "Kai.R", "stake": 1000})
        with mock.patch.object(mode, "confirm") as confirm:
            ui._key_activate()                                             # Enter with nothing focused confirms, as in 5.0
            confirm.assert_called_once()
            ui._key_activate(space=True)                                   # Space never confirms by itself
            confirm.assert_called_once()

    def test_left_right_turn_pages_else_move_and_pick_chapters(self):
        mode, ui = self._mode()
        mode.go("badges")
        if ui._pager:
            key = ui._pager[0]
            ui._key_side(1)
            self.assertEqual(mode.nav.page.get(key), min(1, ui._pager[1] - 1))
        mode.go("settings")
        self.assertIsNone(ui._pager)
        ui._key_side(1)
        self.assertEqual(ui.focus_i, ui._content_from)                     # no pages: Right moves like Tab
        mode.go("chapters")
        cur = next(c["n"] for c in mode.data()["chapters"]["items"] if c["state"] == "current")
        ui._key_side(-1)
        self.assertEqual(mode.nav.sel.get("chapter"), cur - 1)              # the chapter map has no keys of its own
        ui._key_side(-1)
        ui._key_side(1)
        self.assertEqual(mode.nav.sel.get("chapter"), cur - 1)
        for _ in range(9):
            ui._key_side(1)
        self.assertEqual(mode.nav.sel.get("chapter"), mode.data()["chapters"]["items"][-1]["n"])   # stops at the end

    def test_the_plate_box_keeps_its_own_keys(self):
        mode, ui = self._mode()
        mode.go("garage:titles")
        ui._plate_box()
        with mock.patch.object(ui, "_typing", lambda: True):
            self.assertIsNone(ui._key_move(1))                             # Tk goes on: the cursor, a space, its Enter
            self.assertIsNone(ui._key_activate(space=True))
            self.assertIsNone(ui._key_side(-1))
        self.assertIsNotNone(mode.nav.modal)
        mode.back()

    def test_the_plate_box_enter_and_esc_stop_there(self):
        """review: the box's own Enter / Esc return "break", else Tk also runs the window's Enter (it pressed the focused
        Change button again: the box reopened right after the plate was sent) or Esc (one screen back too many)."""
        mode, ui = self._mode()
        mode.go("garage:titles")
        ui._plate_box()
        with mock.patch.object(ui, "_confirm") as conf, mock.patch.object(mode, "back") as back:
            for seq in ("<Return>", "<KP_Enter>", "<Escape>"):
                cmd = ui._plate_e.bind(seq).split("[", 1)[1].split()[0]           # the Python callback Tk calls
                self.assertEqual(ui.win.tk.call(cmd, *["0"] * 19), "break", seq)
        self.assertEqual((conf.call_count, back.call_count), (2, 1))
        mode.back()

    def test_every_screen_still_draws_with_a_focus_ring(self):
        mode, ui = self._mode()
        targets = ["home"] + [f"sec-{s[0]}" for s in ed.MENU_SECTIONS] + [t for s in ed.MENU_SECTIONS for t, _l, _a in s[4] if t != "web"]
        for t in targets + ["club:bets", "garage:dealer"]:
            mode.go(t)
            ui._key_move(1)
            ui._key_move(1)
            texts = " ".join(ui.cv.itemcget(i, "text") for i in ui.cv.find_all() if ui.cv.type(i) == "text")
            self.assertNotIn("could not be drawn", texts, t)
            if ui._focus_scope():
                self.assertIsNotNone(self._ring(ui), t)




# ---------------------------------------------------------------------------------------------------- F7 menu: crews (2026-12-17)
CREWS_SAMPLE = os.path.join(HERE, "CREWS_SAMPLE.json")       # the backend's real shapes with made-up drivers
CREW_ACTIONS = ("crew_create", "crew_rules", "crew_join", "crew_withdraw", "crew_invite", "crew_leave", "crew_kick")


def crew_me(block=None, rules=None, driver=None, crew=True, **feat):
    """The demo answer with this crews block, sent the way the website does (features.crews and private.crew).
    crew=False: the demo driver is not in a crew (--menu-demo --no-crew). feat: keys to change in features.crews."""
    me = ed._demo_private(crew=crew)
    if block is not None:
        me["features"]["crews"] = dict(block, enabled=True)
        me["private"]["crew"] = block
    if rules is not None:
        me["private"]["shop"]["crews"] = rules
    if driver:
        me["private"]["driver"] = driver
    me["features"]["crews"].update(feat)
    return me


def crew_sample(who):
    with open(CREWS_SAMPLE, encoding="utf-8") as f:
        s = json.load(f)
    return s[f"own page me.crew ({who})"], s["own page shop.crews"]


def crew_leader_me():
    """The demo answer with Max as the leader of Green Hell Crew (the leader also sees invited / applying drivers)."""
    me = crew_me()
    m = me["features"]["crews"]["mine"]
    m["lead"], m["leader"] = True, "Max Eifel"
    for x in m["members"]:
        x["leader"] = x["driver"] == "Max Eifel"
    m["invited"] = [{"driver": "Ronny GT", "until": "2026-12-19 12:10:00"}]
    m["applying"] = [{"driver": "TurboTim", "since": "2026-12-17 12:09:00", "until": "2026-12-24 12:09:00"}]
    return me


class MenuCrewDataTest(unittest.TestCase):
    def test_the_demo_crew_block(self):
        d = ed.menu_data(card(), private_me(), now=1000.0, token=True)
        cr = d["crew"]
        self.assertTrue(cr["on"])
        m = cr["mine"]
        self.assertEqual((m["name"], m["tag"], m["leader"], m["lead"], m["size"], m["max"], m["mode"], m["gate"]),
                         ("Green Hell Crew", "GHC", "Kai.R", False, 4, 8, "test", "all"))
        self.assertEqual([(x["driver"], x["leader"]) for x in m["members"]][:2], [("Kai.R", True), ("Max Eifel", False)])
        self.assertEqual([(r["type"], r["bench"], r["ok"]) for r in m["reqs"]], [("time", "3:11.250", None), ("stat", "", None)])
        a = cr["application"]
        self.assertEqual((a["name"], a["state"], a["crew"]), ("Night Shift Racing", "pending", "9e4d2b7c10"))
        self.assertEqual([r["ok"] for r in a["reqs"]], [True, False])                 # one requirement met, one not
        self.assertEqual((a["reqs"][0]["have"], a["reqs"][0]["bench"]), ("2:34.612", "2:36.100"))
        self.assertEqual((a["reqs"][1]["have"], a["reqs"][1]["need"]), (1720, 3000))
        self.assertEqual([(i["crew"], i["from"]) for i in cr["invites"]], [("4f8a1c2e9b", "Ronny GT")])
        self.assertEqual([c["can"] for c in cr["finder"]], ["apply", "join", "join", "join", "invite_only", "full", "join"])
        self.assertEqual((cr["rules"]["apply_days"], cr["rules"]["invite_hours"], cr["rules"]["max_members"]), (7, 48, 8))
        self.assertIsNone(ed.menu_data(card(), crew_me(crew=False))["crew"]["mine"])       # --menu-demo --no-crew

    def test_the_backend_sample_shapes(self):
        if not os.path.exists(CREWS_SAMPLE):
            self.skipTest("no CREWS_SAMPLE.json next to the tests")
        block, rules = crew_sample("Anna, leader")
        cr = ed.menu_data(card(), crew_me(block, rules, "Anna"))["crew"]
        m = cr["mine"]
        self.assertTrue(m["lead"])
        self.assertEqual((m["name"], m["tag"], m["size"], m["max"]), ("Night Owls", "NO", 2, 8))   # no "size": the members
        self.assertEqual(m["invited"], [{"driver": "Dirk", "until": "2026-12-20 12:10:00"}])
        self.assertEqual([x["driver"] for x in m["applying"]], ["Cleo"])
        self.assertEqual(ed.crew_next_leader(m), "Bert")
        self.assertEqual(cr["finder"][0]["can"], "invite_only")
        block, rules = crew_sample("Cleo, applying")
        cr = ed.menu_data(card(), crew_me(block, rules, "Cleo"))["crew"]
        self.assertIsNone(cr["mine"])
        a = cr["application"]
        self.assertEqual((a["state"], a["full"], [r["ok"] for r in a["reqs"]]), ("pending", False, [False, False]))
        self.assertEqual((a["reqs"][0]["have"], a["reqs"][0]["bench"], a["reqs"][0]["have_ms"]), ("2:05", "2:00", 125000))
        self.assertEqual(ed.crew_progress(a["reqs"][0], short=False), "your best 2:05 · 5.000 s to find")
        self.assertEqual(ed.crew_progress(a["reqs"][1]), "20 / 700 · 680 to go")
        self.assertEqual([c["can"] for c in cr["finder"]], ["apply", "invite_only"])
        block, rules = crew_sample("Dirk, invited, leads another crew")
        cr = ed.menu_data(card(), crew_me(block, rules, "Dirk"))["crew"]
        self.assertEqual([i["name"] for i in cr["invites"]], ["Night Owls"])
        self.assertEqual((cr["finder"][0]["invited"], cr["finder"][0]["can"]), (True, "join"))
        self.assertEqual(ed.crew_progress(cr["finder"][0]["reqs"][0]), "you 1:30 · beat 2:00")
        self.assertEqual(ed.crew_progress(cr["finder"][0]["reqs"][0], short=False), "your best 1:30 · 30.000 s faster")

    def test_private_crew_is_read_when_the_feature_block_only_has_the_switch(self):
        me = private_me()
        me["features"]["crews"] = {"enabled": True}
        self.assertEqual(ed.menu_data(card(), me)["crew"]["mine"]["name"], "Green Hell Crew")

    def test_off_or_missing_means_no_crew_page(self):
        older = private_me()
        del older["features"]["crews"]                                            # a website without crews
        off = private_me()
        off["features"]["crews"] = {"enabled": False}
        truthy = private_me()
        truthy["features"]["crews"]["enabled"] = "yes"                            # only true counts
        for me in (older, off, truthy, None):
            d = ed.menu_data(card(), me)
            self.assertFalse(d["crew"]["on"])
            self.assertEqual((d["crew"]["mine"], d["crew"]["finder"]), (None, []))
            self.assertEqual(ed.menu_pages(d, "drive"), ed.MENU_SECTIONS[0][4])
        d = ed.menu_data(card(), private_me())
        self.assertEqual(ed.menu_pages(d, "drive"), ed.MENU_SECTIONS[0][4] + (ed.MENU_CREW_PAGE,))
        for s in ed.MENU_SECTIONS[1:]:
            self.assertEqual(ed.menu_pages(d, s[0]), s[4])                       # only Drive gets the page
        self.assertNotIn("crews", d["on"])                                       # d["on"] is exactly as before
        self.assertEqual(ed.menu_pages({}, "drive"), ed.MENU_SECTIONS[0][4])
        self.assertEqual(ed.menu_pages(d, "nowhere"), ())
        self.assertIn(ed.MENU_CREW_PAGE[0], ed.MENU_SCREENS)
        self.assertIn(ed.MENU_CREW_PAGE[2], ed.MENU_ART)
        self.assertIn("crew", ed.MENU_NEEDS_SIGNIN)

    def test_on_with_nothing_yet(self):
        me = private_me()
        me["features"]["crews"] = {"enabled": True, "mine": None, "application": None, "invites": [], "finder": []}
        me["private"].pop("crew")
        me["private"]["shop"].pop("crews")
        cr = ed.menu_data(card(), me)["crew"]
        self.assertEqual((cr["on"], cr["mine"], cr["application"], cr["invites"], cr["finder"]), (True, None, None, [], []))
        self.assertEqual(cr["rules"], ed.CREW_DEFAULTS)

    def test_junk_data(self):
        me = private_me()
        me["features"]["crews"] = {
            "enabled": True, "mine": "x", "application": [1], "invites": "y",
            "finder": [None, 1, "z",
                       {"id": "<script>", "name": "N" * 500, "tag": "TOOLONG", "can": "hack", "mode": "x", "gate": 5,
                        "size": "lots", "max": -3, "invited": "yes", "reqs": "z", "leader": {"a": 1}},
                       {"id": "9E4D2B7C10", "reqs": [{"type": "time", "bench_ms": "x", "have_ms": 10 ** 30, "ok": "yes"},
                                                     {"type": "evil"}, None, {"type": "stat", "have": -5, "need": None, "ok": True}]}]}
        me["private"]["shop"]["crews"] = {"apply_days": "x", "invite_hours": -1, "max_members": 10 ** 30, "create_fee": None}
        cr = ed.menu_data(card(), me)["crew"]
        self.assertEqual((cr["mine"], cr["application"], cr["invites"]), (None, None, []))
        a, b = cr["finder"]
        self.assertEqual((a["id"], a["can"], a["mode"], a["gate"], a["size"], a["invited"], a["reqs"], a["leader"]),
                         ("", "invite_only", "open", "all", 0, False, [], ""))
        self.assertLessEqual(len(a["name"]), 24)
        self.assertLessEqual(len(a["tag"]), 4)
        self.assertEqual(b["id"], "")                                             # crew ids are lower-case hex: no button
        self.assertEqual([r["type"] for r in b["reqs"]], ["time", "stat"])
        t, s = b["reqs"]
        self.assertFalse(t["ok"])                                                 # only true is "met"
        self.assertLessEqual(len(t["have"]), 12)
        self.assertEqual((s["have"], s["need"], s["ok"]), (0, 0, True))
        self.assertEqual(cr["rules"], {"max_members": 10 ** 6, "create_fee": 0, "max_requirements": 3, "apply_days": 7,
                                       "invite_hours": 48})

    def test_long_strings_are_cut(self):
        me = private_me()
        m = me["features"]["crews"]["mine"]
        m["name"], m["members"][0]["driver"], m["reqs"][0]["text"] = "C" * 500, "D" * 500, "T" * 500
        mine = ed.menu_data(card(), me)["crew"]["mine"]
        self.assertLessEqual(len(mine["name"]), 24)
        self.assertLessEqual(len(mine["members"][0]["driver"]), 40)
        self.assertLessEqual(len(mine["reqs"][0]["text"]), 80)

    def test_random_junk_in_the_crew_block_never_raises(self):
        n = 0
        for blk in junk_variants(private_me()["features"]["crews"], seed=3, n=80):
            me = private_me()
            me["features"]["crews"] = blk
            d = ed.menu_data(card(), me, now=1000.0, token=True)
            ed.menu_pages(d, "drive")
            if d["crew"]["mine"]:
                ed.crew_next_leader(d["crew"]["mine"])
            for r in [r for c in d["crew"]["finder"] for r in c["reqs"]] + (d["crew"]["application"] or {}).get("reqs", []):
                ed.crew_progress(r)
                ed.crew_progress(r, short=False)
            for action in CREW_ACTIONS:
                for params in ({}, {"crew": "9e4d2b7c10"}, {"crew": "4f8a1c2e9b"}, {"crew": "2a9c7f0e3d"}, {"to": "Kai.R"}, "x"):
                    box = ed.confirm_for(action, params, d)
                    self.assertTrue(box["title"] and box["ok"])
            n += 1
        self.assertEqual(n, 80)


class MenuCrewConfirmTest(unittest.TestCase):
    def setUp(self):
        self.d = ed.menu_data(card(), private_me())          # Max Eifel, a member of Green Hell Crew (Kai.R leads)

    def test_every_crew_action_has_a_label_and_a_box(self):
        for a in CREW_ACTIONS:
            self.assertIn(a, ed.ACTION_LABELS)
            box = ed.confirm_for(a, {}, self.d)
            self.assertTrue(box["title"] and box["ok"] and isinstance(box["rows"], list))
        self.assertTrue(ed.confirm_for("crew_kick", {"to": "Nora V."}, self.d)["bad"])
        self.assertEqual(ed.confirm_for("crew_invite", {"to": "Nora V."}, self.d)["rows"], [("Invite lasts", "48 hours")])

    def test_leave_as_a_member(self):
        box = ed.confirm_for("crew_leave", {}, self.d)
        self.assertEqual((box["title"], box["ok"], box["bad"]), ("Leave Green Hell Crew", "Leave crew", True))
        self.assertIn(("You are", "a member"), box["rows"])
        self.assertIn(("Drivers now", "4 / 8"), box["rows"])
        self.assertIn(("Crew", "Green Hell Crew [GHC]"), box["rows"])
        self.assertIn("Kai.R keeps leading it.", box["note"])

    def test_a_leader_leaving_hands_the_lead_to_the_member_who_joined_first(self):
        me = crew_leader_me()
        me["features"]["crews"]["mine"]["members"].reverse()          # the join time counts, not the list order
        box = ed.confirm_for("crew_leave", {}, ed.menu_data(card(), me))
        self.assertIn(("You are", "the leader"), box["rows"])
        self.assertIn("Kai.R leads it after you (the member who joined first).", box["note"])

    def test_the_last_member_closes_the_crew(self):
        me = crew_me()
        me["features"]["crews"]["mine"].update(lead=True, leader="Max Eifel", members=[
            {"driver": "Max Eifel", "since": "2026-12-16 19:40:00", "leader": True, "xp": 1720}])
        box = ed.confirm_for("crew_leave", {}, ed.menu_data(card(), me))
        self.assertIn("You are its last member: the crew closes and its name is free again.", box["note"])
        self.assertIn(("Drivers now", "1 / 8"), box["rows"])

    def test_join_apply_and_withdraw(self):
        d = ed.menu_data(card(), crew_me(crew=False))
        inv = ed.confirm_for("crew_join", {"crew": "4f8a1c2e9b"}, d)                 # invited (invite-only crew)
        self.assertEqual((inv["title"], inv["ok"], inv["bad"]), ("Join Hatzenbach Heroes", "Join", False))
        self.assertIn(("Invited by", "Ronny GT"), inv["rows"])
        self.assertIn("skips the entry test", inv["note"])
        app = ed.confirm_for("crew_join", {"crew": "9e4d2b7c10"}, d)                 # can = apply
        self.assertEqual((app["title"], app["ok"]), ("Apply to Night Shift Racing", "Apply"))
        self.assertIn(("Requirements met", "1 of 2"), app["rows"])
        self.assertIn(("Waits up to", "7 days"), app["rows"])
        self.assertIn("you join by yourself the moment a run makes you pass", app["note"])
        opn = ed.confirm_for("crew_join", {"crew": "2a9c7f0e3d"}, d)                 # open
        self.assertEqual(opn["title"], "Join Sunday Drivers")
        self.assertIn("An open crew: you join at once.", opn["note"])
        self.assertIn("You meet its entry test", ed.confirm_for("crew_join", {"crew": "b7d03e5a61"}, d)["note"])
        wd = ed.confirm_for("crew_withdraw", {"crew": "9e4d2b7c10"}, d)
        self.assertEqual((wd["title"], wd["ok"], wd["bad"]), ("Withdraw your application to Night Shift Racing", "Withdraw", False))
        self.assertEqual(wd["rows"][0][0], "Applied")
        for gone in ("ffffffffff", "<x>", None):                                    # gone meanwhile / junk: still a box
            self.assertEqual(ed.confirm_for("crew_join", {"crew": gone}, d)["title"], "Join this crew")

    def test_applying_elsewhere_says_the_open_application_goes(self):
        me = crew_me(crew=False)
        me["features"]["crews"]["finder"][2]["can"] = "apply"                          # Kurve & Kaffee
        box = ed.confirm_for("crew_join", {"crew": "b7d03e5a61"}, ed.menu_data(card(), me))
        self.assertIn("Your application to Night Shift Racing is withdrawn.", box["note"])

    def test_nav_to_a_crew_tab(self):
        nav = ed.MenuNav()
        self.assertEqual(nav.tab["crew"], "mine")
        self.assertTrue(nav.go("crew:find"))
        self.assertEqual((nav.screen, nav.tab["crew"], nav.section()), ("crew", "find", "drive"))


class MenuCrewRenderTest(unittest.TestCase):
    """The Crew screen drawn into a hidden Tk window: off = the menu as before; the buttons follow "can"."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk_root()
        except Exception as e:                                         # no display: skip, never fail
            raise unittest.SkipTest(f"no Tk: {e}")

    def _mode(self, me=None, signed=True):
        career = mock.Mock()
        career.net = FakeNet()
        career.net.state = (1, card(weekly=None, sponsor=None, medals={"gold": 1}, chapter={"done": 1, "of": 5}, club=None), 0.0, "ok", "")
        net = ed._DemoMenuNet(signed, me=me)
        mode = ed.MenuMode(menu_cfg(), career, net=net, hotkey=FakeHotkey(), ui=lambda m: ed.MenuUI(m, self.root, screen=(1920, 1080)),
                           demo=True)
        mode.ui = mode._ui()
        mode.ui._build()                                                   # withdrawn: never shown
        mode.state = "menu"
        return mode, net

    def _draw(self, mode, target=None):
        if target:
            mode.go(target)
        mode._data_key = None
        mode.ui.render()
        cv = mode.ui.cv
        texts = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
        self.assertFalse([t for t in texts if "could not be drawn" in t], target)
        return texts

    def _buttons(self, mode, target=None):
        """The buttons of one drawing of the screen: (label, callback or None when off, kind)."""
        rec, orig = [], ed._Paint.button
        if target:
            mode.go(target)                                                       # go() draws once already

        def spy(paint, x, y, w, h, label, cb=None, kind="primary", px=13, enabled=True, icon=None):
            rec.append((label, cb, kind))
            return orig(paint, x, y, w, h, label, cb, kind, px, enabled, icon)
        with mock.patch.object(ed._Paint, "button", spy):
            texts = self._draw(mode)
        return rec, texts

    def test_crews_off_or_signed_out_the_menu_is_as_before(self):
        off = private_me()
        off["features"]["crews"] = {"enabled": False}
        for me, signed in ((off, True), (None, False)):
            mode, _ = self._mode(me=me, signed=signed)
            for target in ("home", "sec-drive", "contracts", "club"):
                texts = self._draw(mode, target)
                self.assertNotIn("Crew", texts)                                  # no rail page
                self.assertNotIn("CREW", texts)                                  # no Drive tile
                self.assertFalse([t for t in texts if "crew" in t.lower()], target)
            texts = self._draw(mode, "crew")                                     # only reachable by hand
            if signed:
                self.assertIn("CREWS ARE NOT SWITCHED ON YET", texts)

    def test_crews_on_add_the_rail_page_and_the_drive_tile(self):
        mode, _ = self._mode()
        texts = self._draw(mode, "sec-drive")
        self.assertIn("Crew", texts)
        self.assertIn("CREW", texts)
        self.assertIn("RACES, BETS & SPONSORS", texts)                           # the three old tiles stay
        mode, _ = self._mode(me=crew_me(crew=False))
        d = mode.data()
        self.assertEqual(mode.ui._rail_count(d, "crew"), 1)                       # the invite you can take
        self.assertIn("1 crew invite", mode.ui.section_line(d, "drive"))
        mode, _ = self._mode()
        self.assertEqual(mode.ui._rail_count(mode.data(), "crew"), 0)             # in a crew: leave it first

    def test_every_crew_tab_draws(self):
        nothing = private_me()
        nothing["features"]["crews"] = {"enabled": True}
        nothing["private"]["crew"] = {"mine": None, "application": None, "invites": [], "finder": []}
        mes = [private_me(), crew_me(crew=False), crew_leader_me(), nothing]
        if os.path.exists(CREWS_SAMPLE):
            mes += [crew_me(*crew_sample(w), driver=w.split(",")[0]) for w in ("Anna, leader", "Bert, member", "Cleo, applying",
                                                                                "Dirk, invited, leads another crew")]
        for me in mes:
            mode, net = self._mode(me=me)
            for tab in ("crew:mine", "crew:invites", "crew:find"):
                self._draw(mode, tab)
            net.actions = "off"
            self._draw(mode, "crew:find")

    def test_the_finder_buttons_follow_can(self):
        mode, _ = self._mode(me=crew_me(crew=False, application=None))
        rec, texts = self._buttons(mode, "crew:find")
        self.assertEqual([(lab, kind) for lab, cb, kind in rec if lab in ("Join", "Apply")],
                         [("Apply", "ghost"), ("Join", "primary"), ("Join", "primary"), ("Join", "primary")])
        self.assertIn("invite only: ask its leader for an invite", texts)
        self.assertIn("full (8 of 8)", texts)
        asked = []
        mode.ask = lambda action, params: asked.append((action, params))
        for lab, cb, _k in rec:
            if lab in ("Join", "Apply"):
                cb()
        self.assertEqual(asked, [("crew_join", {"crew": c}) for c in ("9e4d2b7c10", "4f8a1c2e9b", "b7d03e5a61", "2a9c7f0e3d")])
        mode.nav.page["crews"] = 1                                                # page 2: Late Brakers (open)
        rec, _texts = self._buttons(mode)
        self.assertEqual([lab for lab, cb, kind in rec if lab in ("Join", "Apply")], ["Join"])

    def test_an_open_application_shows_instead_of_apply(self):
        mode, _ = self._mode(me=crew_me(crew=False))
        rec, texts = self._buttons(mode, "crew:find")
        self.assertNotIn("Apply", [lab for lab, cb, kind in rec])
        self.assertIn("APPLIED", texts)

    def test_in_a_crew_the_finder_and_invites_say_leave_first(self):
        mode, net = self._mode()                                                  # Max is in Green Hell Crew
        rec, texts = self._buttons(mode, "crew:find")
        self.assertFalse([lab for lab, cb, kind in rec if lab in ("Join", "Apply")])
        self.assertEqual(texts.count("leave your crew first"), 6)
        rec, texts = self._buttons(mode, "crew:invites")
        self.assertNotIn("Join", [lab for lab, cb, kind in rec])
        self.assertIn("leave your crew first", texts)
        withdraw = [cb for lab, cb, kind in rec if lab == "Withdraw"]             # the application can still go
        self.assertEqual(len(withdraw), 1)
        withdraw[0]()
        self.assertEqual((mode.nav.modal["action"], mode.nav.modal["params"]), ("crew_withdraw", {"crew": "9e4d2b7c10"}))
        mode.back()
        rec, texts = self._buttons(mode, "crew:mine")
        leave = [(cb, kind) for lab, cb, kind in rec if lab == "Leave crew"]
        self.assertEqual([k for _cb, k in leave], ["bad"])
        self.assertIn("Kai.R", texts)
        self.assertIn("LEADER", texts)
        self.assertIn("YOU", texts)
        leave[0][0]()
        self.assertEqual((mode.nav.modal["action"], mode.nav.modal["params"], mode.nav.modal["title"]),
                         ("crew_leave", {}, "Leave Green Hell Crew"))
        texts = [mode.ui.cv.itemcget(i, "text") for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text"]
        self.assertIn("LEAVE CREW  [ENTER]", texts)                               # the confirm box is drawn
        with contextlib.redirect_stdout(io.StringIO()):
            mode.confirm()
        self.assertEqual([(s["action"], s["label"]) for s in net.snapshot()["sent"]], [("crew_leave", "Leave Green Hell Crew")])
        self.assertIsNone(mode.nav.modal)

    def test_take_an_invite_when_not_in_a_crew(self):
        mode, _ = self._mode(me=crew_me(crew=False))
        rec, _texts = self._buttons(mode, "crew:invites")
        join = [cb for lab, cb, kind in rec if lab == "Join"]
        self.assertEqual(len(join), 1)
        join[0]()
        self.assertEqual((mode.nav.modal["action"], mode.nav.modal["params"], mode.nav.modal["title"]),
                         ("crew_join", {"crew": "4f8a1c2e9b"}, "Join Hatzenbach Heroes"))

    def test_actions_off_the_buttons_do_nothing(self):
        mode, net = self._mode(me=crew_me(crew=False, application=None))
        net.actions = "off"
        rec, texts = self._buttons(mode, "crew:find")
        self.assertEqual([cb for lab, cb, kind in rec if lab in ("Join", "Apply")], [None] * 4)
        self.assertTrue([t for t in texts if "not switched on yet" in t])

    def test_junk_never_breaks_the_crew_screen(self):
        n = 0
        for blk in junk_variants(private_me()["features"]["crews"], seed=5, n=12):
            me = private_me()
            me["features"]["crews"] = blk
            mode, _ = self._mode(me=me)
            for tab in ("crew:mine", "crew:invites", "crew:find", "sec-drive"):
                self._draw(mode, tab)
            n += 1
        self.assertEqual(n, 12)



# ====================================================================================================================
# 5.2 (2026-12-17): back a driver (pool) and crews fully in game (found, rules, invite, remove)
# ====================================================================================================================
def backs_me(on=True, mine=True, money=True):
    """The demo answer with backs as server.py sends them: features.backs = own block + enabled (the shop's switch),
    private.backs (own rows), private.shop.backs (rules, money on drivers now, last pools)."""
    me = private_me()
    if not mine:
        me["private"].pop("backs", None)
        me["features"]["backs"] = {"enabled": on}
    else:
        me["features"]["backs"]["enabled"] = on
    me["private"]["shop"]["backs"]["rules"]["enabled"] = on
    if not money:
        me["private"]["shop"]["backs"]["open"] = []
    return me


def lead_me(**kw):
    """The 5.2 demo answer with Max leading Green Hell Crew (--menu-demo default)."""
    return dict(ed._demo_private(crew="lead"), **kw)


class MenuBacksDataTest(unittest.TestCase):
    def test_the_demo_backs(self):
        d = ed.menu_data(card(), private_me(), now=1000.0, token=True)
        b = d["backs"]
        self.assertTrue(b["on"] and b["show"])
        self.assertEqual(b["rules"], ed.BACK_DEFAULTS)
        self.assertEqual((b["open"], b["today"]), (2, 3))
        self.assertEqual([(x["on"], x["state"], x["result"]) for x in b["mine"]],
                         [("Kai.R", "open", ""), ("TurboTim", "open", ""), ("Lotte_88", "done", "won"), ("Ronny GT", "done", "lost"),
                          ("Nora V.", "done", "refunded"), ("Sven <3 Eifel", "done", "refunded")])
        self.assertIsNone(b["mine"][0]["missed"])
        self.assertEqual(b["mine"][1]["missed"]["route"], "Nürburg Rennen")              # 6.1: real route names in the demo
        self.assertEqual([(m["driver"], m["total"], m["backers"]) for m in b["money"]],
                         [("Kai.R", 4500, 3), ("Lotte_88", 1500, 1), ("TurboTim", 1000, 1)])
        self.assertEqual([(r["winner"], r["paid"]) for r in b["results"]], [("Lotte_88", True), ("Kai.R", True), ("Mia K.", False)])
        self.assertNotIn("backs", d["on"])                     # the 5 signed-out switches stay as they were

    def test_signed_out_off_and_off_with_own_rows(self):
        out = ed.menu_data(card(), None)["backs"]
        self.assertEqual((out["on"], out["show"], out["mine"], out["money"]), (False, False, [], []))
        off = ed.menu_data(card(), backs_me(on=False, mine=False))["backs"]
        self.assertEqual((off["on"], off["show"]), (False, False))                  # nothing backs-related at all
        kept = ed.menu_data(card(), backs_me(on=False))["backs"]
        self.assertEqual((kept["on"], kept["show"], len(kept["mine"])), (False, True, 6))   # switched off: my rows stay
        me = private_me()
        me["private"].pop("backs")                                                  # only features.backs has them
        self.assertEqual(len(ed.menu_data(card(), me)["backs"]["mine"]), 6)

    def test_junk_and_bad_rules(self):
        b = ed.back_data("x", [1, None], {"rules": {"min": -5, "max": "a", "per_day": 0}, "open": "x", "results": {"a": 1}})
        self.assertEqual((b["rules"], b["mine"], b["money"], b["results"], b["on"]), (ed.BACK_DEFAULTS, [], [], [], False))
        self.assertEqual(ed.back_data({}, {}, {"rules": {"min": 2000, "max": 1000}})["rules"]["max"], 2000)   # never below min
        rows = ed.back_data({"enabled": True}, {"mine": [{"on": "A", "state": "done", "result": "stolen", "expires": "x",
                                                         "missed": {"at": "2026-12-17 10:00:00"}}, {"on": "  "}, "junk"]}, {})["mine"]
        self.assertEqual([(r["on"], r["result"], r["expires"], r["missed"]) for r in rows], [("A", "", "", None)])
        n = 0
        for me in junk_variants(private_me(), seed=21, n=25):
            ed.menu_data(card(), me)
            n += 1
        self.assertEqual(n, 25)

    def test_why_the_back_button_is_off(self):
        d = ed.menu_data(card(), private_me())                                     # Max: 12,450, 2 open, 3 today
        self.assertEqual(ed.back_block(d, "Lotte_88", 1000), "")
        self.assertEqual(ed.back_block(d, "Kai.R", 1000), "you already backed Kai.R: their next race decides it")
        self.assertEqual(ed.back_block(d, "Max Eifel", 1000), "you cannot back yourself: offer a bet to the driver you race instead")
        self.assertEqual(ed.back_block(d, "", 1000), "pick a driver")
        self.assertEqual(ed.back_block(dict(d, drivers=[]), "", 1000), "no other drivers to back yet")
        self.assertEqual(ed.back_block(d, "Lotte_88", 20000), "not enough money for that stake")
        self.assertEqual(ed.back_block(dict(d, money=100), "Lotte_88", 500), "you need at least €500 to back a driver")
        self.assertEqual(ed.back_block(dict(d, backs=dict(d["backs"], open=3)), "Lotte_88", 500),
                         "you have 3 backs open: wait until a race decides one")
        self.assertEqual(ed.back_block(dict(d, backs=dict(d["backs"], today=10)), "Lotte_88", 500),
                         "you can back 10 times a day: try again tomorrow")
        self.assertEqual(ed.back_block(ed.menu_data(card(), backs_me(on=False)), "Lotte_88", 500),
                         "backing drivers is not switched on yet")
        self.assertEqual(ed.back_block(ed.menu_data(card(), None), "Lotte_88", 500), "sign in first")

    def test_my_backs_in_plain_words(self):
        d = ed.menu_data(card(), private_me())
        rows = [ed.back_row(b, d["currency"]) for b in d["backs"]["mine"]]
        self.assertEqual(rows[0][0], "On Kai.R · €1,500")
        self.assertTrue(rows[0][1].startswith("Open: the next race Kai.R starts decides it · until "))
        self.assertIn("did not count: its lobby opened before your back", rows[1][1])
        self.assertTrue(rows[1][4])                                                  # the missed race is amber
        self.assertTrue(rows[2][1].startswith("Won €4,333 from a €6,500 pool in Nürburg Castle Loop"))
        self.assertEqual(rows[2][2:4], ("won", "ok"))
        self.assertTrue(rows[3][1].startswith("Lost: Kai.R won in Müllenbach Race"))
        self.assertTrue(rows[4][1].startswith("Stake back: nobody backed the winner (Aremberg Race)"))
        self.assertTrue(rows[5][1].startswith("Stake back: no race in time"))
        self.assertEqual([r[2] for r in rows], ["open", "open", "won", "lost", "back", "back"])
        pools = [ed.back_pool_line(x, d["currency"]) for x in d["backs"]["results"]]
        self.assertEqual(pools[0][1], "Lotte_88 won · €6,500 to 2 of 4 backers")
        self.assertEqual(pools[2][1], "€2,500 back to 2 backers: nobody backed the winner")

    def test_the_confirm_box(self):
        d = ed.menu_data(card(), private_me())
        box = ed.confirm_for("back", {"to": "Lotte_88", "stake": 1500}, d)
        self.assertEqual((box["title"], box["ok"], box["bad"]), ("Back Lotte_88 with €1,500", "Back · €1,500", False))
        self.assertEqual(box["rows"], [("Your stake", "€1,500"), ("On them now", "€1,500 from 1 backer"), ("Wallet after", "€10,950")])
        self.assertIn("within 60 minutes", box["note"])
        self.assertIn("There is no cancel.", box["note"])
        self.assertIn(("On them now", "nobody yet"), ed.confirm_for("back", {"to": "Ronny GT", "stake": 500}, d)["rows"])
        self.assertEqual(ed.ACTION_LABELS["back"], "Back a driver")

    def test_the_params_pass_the_website_check(self):
        import evo_actions
        self.assertEqual(evo_actions.validate("back", {"to": "Lotte_88", "stake": 1500}), ("back", {"to": "Lotte_88", "stake": 1500}))


def engine_backs_me(ec, doc, sid):
    """engine_app_me plus what server.py adds for backs: private.backs and features.backs (own block + the shop's switch)."""
    me = engine_app_me(ec, doc, sid)
    own = doc["players"][ec.private_key(sid)].get("backs")
    bs = doc["shop"].get("backs")
    if own:
        me["private"]["backs"] = own
    me["features"]["backs"] = dict(own or {}, enabled=bool(bs and bs["rules"]["enabled"] is True)) if (bs or own) else {"enabled": False}
    return me


class BacksFromTheEngineTest(unittest.TestCase):
    """The engine's own backs (evo_private.json and the shop block) read by the app: Charlie backed the winner, Delta
    the loser (one pool), Echo backed Bravo after Bravo's race lobby had opened (still open, that race named)."""
    A, B, C, D, E = ("7656119" + "0" * 9 + str(i) for i in range(1, 6))
    NAMES = ("Alpha Driver", "Bravo Driver", "Charlie Fan", "Delta Fan", "Echo Fan")

    def _doc(self):
        ec, c = _engine()
        if not hasattr(ec, "backs_private"):
            self.skipTest("evo_career.py next door has no backs")
        c = dict(c, backs=dict(c.get("backs") or {}, enabled=True))
        t0 = time.time() - 900
        ts = lambda dt: ec.now_ts(t0 + dt)                                  # noqa: E731
        sids = (self.A, self.B, self.C, self.D, self.E)
        ev = [{"sig": f"{ts(i)}|c{i}|x", "type": "run", "ts": ts(i), "kind": "TIMEATTACK", "aid": "111", "sid": sid,
               "driver": name, "ms": 120000 + i} for i, (sid, name) in enumerate(zip(sids, self.NAMES))]
        for n, (dt, sid, to, stake) in enumerate(((60, self.C, self.A, 1000), (61, self.D, self.B, 2000), (100, self.E, self.B, 500)), 1):
            ev.append({"sig": f"web|back|{n}", "type": "back", "ts": ts(dt), "seq": n, "sid": sid, "back": f"b00000000{n}",
                       "to": to, "stake": stake, "t": t0 + dt})
        ev.append({"sig": f"{ts(90)}.000|R|9999|37", "type": "race", "ts": ts(170), "kind": "RACE", "aid": "9999",
                   "players": [{"sid": self.A, "driver": "Alpha Driver", "pos": 1, "status": "finished"},
                               {"sid": self.B, "driver": "Bravo Driver", "pos": 2, "status": "finished"}]})
        ev.sort(key=lambda e: e["ts"])
        result = ec.compute(ev, c, now=t0 + 180)
        return ec, c, result, ec.private_doc(result, c)

    def test_won_lost_and_open_with_the_race_it_missed(self):
        ec, c, result, doc = self._doc()
        dc = ed.menu_data(card(), engine_backs_me(ec, doc, self.C), token=True)
        dd = ed.menu_data(card(), engine_backs_me(ec, doc, self.D), token=True)
        de = ed.menu_data(card(), engine_backs_me(ec, doc, self.E), token=True)
        self.assertTrue(dc["backs"]["on"])
        won = dc["backs"]["mine"]
        self.assertEqual([(b["on"], b["result"], b["payout"], b["pool"], b["winner"]) for b in won],
                         [("Alpha Driver", "won", 3000, 3000, "Alpha Driver")])
        self.assertTrue(ed.back_row(won[0], dc["currency"])[1].startswith("Won "))
        lost = dd["backs"]["mine"]
        self.assertEqual([(b["on"], b["result"], b["winner"]) for b in lost], [("Bravo Driver", "lost", "Alpha Driver")])
        self.assertTrue(ed.back_row(lost[0], dd["currency"])[1].startswith("Lost: Alpha Driver won"))
        op = de["backs"]["mine"]
        self.assertEqual([(b["on"], b["state"]) for b in op], [("Bravo Driver", "open")])
        raw = doc["players"][ec.private_key(self.E)]["backs"]["mine"][0]
        self.assertEqual(op[0]["missed"]["at"], raw["missed"]["at"][:19])
        self.assertTrue(ed.back_row(op[0], de["currency"])[4])
        self.assertEqual(de["backs"]["open"], 1)
        self.assertEqual([(m["driver"], m["total"], m["backers"]) for m in de["backs"]["money"]], [("Bravo Driver", 500, 1)])
        self.assertEqual([(r["winner"], r["pool"], r["backers"], r["winners"], r["paid"]) for r in de["backs"]["results"]],
                         [("Alpha Driver", 3000, 2, 1, True)])
        poor = dict(de, money=0)       # 20/12: Echo's own wallet follows the stage config's route money (live since 19/12)
        self.assertEqual(ed.back_block(poor, "Bravo Driver", 500), f"you need at least {ed.fmt_money(de['currency'], 500)} to back a driver")
        rich = dict(de, money=10000)                                       # (Echo paid 500 of what one route earned)
        self.assertEqual(ed.back_block(rich, "Bravo Driver", 500), "you already backed Bravo Driver: their next race decides it")
        with self.assertRaises(ValueError) as ctx:                         # the career refuses with the app's words
            ec.check_action(result, c, self.E, "back", {"to": "Echo Fan", "stake": 500}, now=time.time())
        self.assertEqual(str(ctx.exception), ed.back_block(rich, "Echo Fan", 500))


class _RenderBase:
    """A menu drawn into the shared hidden Tk root (nothing on screen)."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk_root()
        except Exception as e:                                         # no display: skip, never fail
            raise unittest.SkipTest(f"no Tk: {e}")

    def _mode(self, me=None, signed=True):
        career = mock.Mock()
        career.net = FakeNet()
        career.net.state = (1, card(weekly=None, sponsor=None, medals={"gold": 1}, chapter={"done": 1, "of": 5}, club=None), 0.0, "ok", "")
        net = ed._DemoMenuNet(signed, me=me)
        mode = ed.MenuMode(menu_cfg(), career, net=net, hotkey=FakeHotkey(), ui=lambda m: ed.MenuUI(m, self.root, screen=(1920, 1080)),
                           demo=True)
        mode.ui = mode._ui()
        mode.ui._build()
        mode.state = "menu"
        return mode, net

    def _texts(self, mode):
        cv = mode.ui.cv
        return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]

    def _draw(self, mode, target=None):
        if target:
            mode.go(target)
        mode._data_key = None
        mode.ui.render()
        texts = self._texts(mode)
        self.assertFalse([t for t in texts if "could not be drawn" in t], target)
        return texts

    def _buttons(self, mode, target=None):
        """One drawing: [(label, callback or None when off, kind, tag)] and the texts."""
        rec, orig = [], ed._Paint.button
        if target:
            mode.go(target)

        def spy(paint, x, y, w, h, label, cb=None, kind="primary", px=13, enabled=True, icon=None):
            tag = orig(paint, x, y, w, h, label, cb, kind, px, enabled, icon)
            rec.append((label, cb, kind, tag))
            return tag
        with mock.patch.object(ed._Paint, "button", spy):
            texts = self._draw(mode)
        return rec, texts

    def _one(self, rec, label):
        hits = [r for r in rec if r[0] == label]
        self.assertEqual(len(hits), 1, (label, [r[0] for r in rec]))
        return hits[0]


class MenuBacksRenderTest(_RenderBase, unittest.TestCase):
    def test_the_backs_tab_draws_and_sends_a_back(self):
        mode, net = self._mode()
        texts = self._draw(mode, "club:backs")
        for t in ("BACK A DRIVER", "MONEY ON DRIVERS NOW", "MY BACKS", "LAST POOLS", "On Kai.R · €1,500", "YOU TOO", "2 open"):
            self.assertIn(t, texts)
        self.assertIn("2 of 3 open · 3 of 10 today", texts)
        rec, texts = self._buttons(mode)
        self.assertIsNone(self._one(rec, "Back · €1,000")[1])                       # Kai.R first: backed already
        self.assertIn("You already backed Kai.R: their next race decides it.", texts)
        mode.ui._back_to(1)                                                       # Lotte_88
        mode.ui._back_stake(500)
        rec, texts = self._buttons(mode)
        self.assertIn("€1,500 on Lotte_88 now from 1 backer", texts)
        _l, cb, _k, _t = self._one(rec, "Back · €1,500")
        self.assertIsNotNone(cb)
        cb()
        m = mode.nav.modal
        self.assertEqual((m["action"], m["params"], m["title"]), ("back", {"to": "Lotte_88", "stake": 1500}, "Back Lotte_88 with €1,500"))
        self.assertIn("BACK · €1,500  [ENTER]", self._texts(mode))
        with contextlib.redirect_stdout(io.StringIO()):
            mode.confirm()
        self.assertEqual([(s["action"], s["label"]) for s in net.snapshot()["sent"]], [("back", "Back Lotte_88 with €1,500")])

    def test_the_new_confirm_notes_are_never_cut(self):
        """The box draws 6 note lines at most: every 5.2 note fits whole (the last word is not "…")."""
        mode, _ = self._mode(me=lead_me())
        d, ui = mode.data(), mode.ui
        for action, params in (("back", {"to": "Sven <3 Eifel", "stake": 10000}), ("crew_create", {"name": "x" * 24, "tag": "WWWW"}),
                               ("crew_rules", {"mode": "test", "gate": "any", "reqs": ["time:TIMEATTACK:8105"]}),
                               ("crew_rules", {"mode": "invite", "gate": "all", "reqs": []}), ("crew_invite", {"to": "Sven <3 Eifel"}),
                               ("crew_kick", {"to": "Lotte_88"})):
            note = ed.confirm_for(action, params, d)["note"]
            lines = ui.paint.lines(note, ui.TEXT, 12.5, 470 - 48, 6)
            self.assertEqual(" ".join(lines).split(), note.split(), action)

    def test_the_manual_cards_name_backs_and_crews_and_are_never_cut(self):
        """5.2: How it works names backing and running a crew in the app; every card text fits its 6 lines whole."""
        mode, _ = self._mode(me=lead_me())
        ui = mode.ui
        rec = []
        real = ui.paint.wrap
        ui.paint.wrap = lambda x, y, text, fam, px, col, w, n=2: rec.append((text, fam, px, w, n)) or real(x, y, text, fam, px, col, w, n)
        try:
            ui.scr_manual(mode.data())
        finally:
            ui.paint.wrap = real
        self.assertEqual(len(rec), 6)
        joined = " ".join(r[0] for r in rec)
        for text in ("Back a driver", "one pot", "Drive > Crew", "starts after"):
            self.assertIn(text, joined)
        for text, fam, px, w, n in rec:
            lines = ui.paint.lines(text, fam, px, w, n)
            self.assertEqual(" ".join(lines).split(), text.split(), text[:40])

    def test_the_stake_stays_between_min_max_and_the_wallet(self):
        me = private_me()
        me["private"]["money"] = 1200
        mode, _ = self._mode(me=me)
        self._draw(mode, "club:backs")
        for _ in range(5):
            mode.ui._back_stake(500)
        self.assertEqual(mode.nav.sel["back_stake"], 1200)
        for _ in range(5):
            mode.ui._back_stake(-500)
        self.assertEqual(mode.nav.sel["back_stake"], 500)

    def test_the_reasons_the_button_is_off(self):
        poor = private_me()
        poor["private"]["money"] = 100
        for me, why in ((backs_me(on=False), "Backing drivers is not switched on yet."),
                        (poor, "You need at least €500 to back a driver.")):
            mode, _ = self._mode(me=me)
            mode.nav.sel["back_to"] = "Lotte_88"
            rec, texts = self._buttons(mode, "club:backs")
            self.assertEqual([r[1] for r in rec if r[0].startswith("Back · ")], [None])
            self.assertIn(why, texts)
        mode, net = self._mode()
        net.actions = "off"
        rec, texts = self._buttons(mode, "club:backs")
        self.assertEqual([r[1] for r in rec if r[0].startswith("Back · ")], [None])

    def test_no_backs_no_tab(self):
        for me, signed in ((backs_me(on=False, mine=False), True), (None, False)):
            mode, _ = self._mode(me=me, signed=signed)
            texts = self._draw(mode, "club:backs")                # signed in: falls back to Bets; out: the sign-in page
            if signed:
                self.assertEqual(mode.nav.tab["club"], "bets")
            self.assertNotIn("BACK A DRIVER", texts)
            self.assertFalse([t for t in texts if "back" in t.lower() and "driver" in t.lower()])
            self.assertNotIn("backing drivers", mode.ui.section_line(mode.data(), "drive").lower())
        mode, _ = self._mode(me=backs_me(on=False))                               # off, but my backs are still shown
        texts = self._draw(mode, "club:backs")
        self.assertEqual(mode.nav.tab["club"], "backs")
        self.assertIn("On Lotte_88 · €2,000", texts)

    def test_the_back_button_from_the_keyboard(self):
        mode, _ = self._mode()
        mode.go("club:backs")
        mode.ui._back_to(1)
        rec, _texts = self._buttons(mode)
        tag = self._one(rec, "Back · €1,000")[3]
        ui = mode.ui
        for _ in range(len(ui.focusables) + 2):
            ui._key_move(1)
            if ui.focusables[ui.focus_i][0] == tag:
                break
        self.assertEqual(ui.focusables[ui.focus_i][0], tag)
        self.assertEqual(ui._key_activate(), "break")
        self.assertEqual((mode.nav.modal["action"], mode.nav.modal["params"]), ("back", {"to": "Lotte_88", "stake": 1000}))
        mode.back()

    def test_junk_never_breaks_the_backs_tab(self):
        n = 0
        base = private_me()
        for blk in junk_variants({"f": base["features"]["backs"], "p": base["private"]["backs"],
                                  "s": base["private"]["shop"]["backs"]}, seed=9, n=15):
            me = private_me()
            me["features"]["backs"], me["private"]["backs"], me["private"]["shop"]["backs"] = blk["f"], blk["p"], blk["s"]
            mode, _ = self._mode(me=me)
            for t in ("club:backs", "club:bets", "sec-drive"):
                self._draw(mode, t)
            n += 1
        self.assertEqual(n, 15)


class MenuCrewToolsDataTest(unittest.TestCase):
    """5.2: the pure helpers behind found a crew and the leader's tools."""

    def test_the_text_box_filters(self):
        self.assertEqual(ed.entry_filter("plate", "ab<script>!x9"), "ABSCRIPT")               # the 5.0 plate rule
        for s in ("dvs 5", "äö-12 345", "  x", "ABCDEFGHIJ", "a\tb", "€1"):
            self.assertEqual(ed.entry_filter("plate", s),
                             "".join(ch for ch in s.upper() if ch.isalnum() and ch.isascii() or ch in " -")[:8])
        self.assertEqual(ed.entry_filter("crew_name", "  Green  Hell<script>  Crew!!"), "Green Hellscript Crew!!")
        self.assertEqual(ed.entry_filter("crew_name", "Müller's & Co.<"), "Mller's & Co.")           # ' & . stay
        self.assertEqual(len(ed.entry_filter("crew_name", "x" * 40)), 24)
        self.assertEqual(ed.entry_filter("crew_tag", "gh-c9x"), "GHC9")
        self.assertEqual(ed.entry_filter("crew_tag", "ö ü"), "")

    def test_a_name_the_app_takes_is_a_name_the_career_takes(self):
        self.assertEqual(ed.crew_found_problem("", ""), "Type a name for your crew")
        self.assertEqual(ed.crew_found_problem("ab", ""), "A crew name has at least 3 characters")
        self.assertEqual(ed.crew_found_problem("-abc", ""), "Start the name with a letter or digit")
        self.assertEqual(ed.crew_found_problem("abc-", ""), "End the name with a letter, a digit, ! or .")
        self.assertEqual(ed.crew_found_problem("Night Owls", "NOW"), "")
        self.assertEqual(ed.crew_found_problem("Night Owls", "NOWXY"), "A tag is up to 4 letters or digits")
        import evo_actions
        for name in ("Night Owls", "ab", "Kurve & Kaffee", "Go!", "a.b", "x" * 24, "x" * 25, "-x-", "Sven's Crew.", "A  B"):
            for tag in ("", "NOW", "ab"):
                nm, tg = ed.entry_filter("crew_name", name), ed.entry_filter("crew_tag", tag)
                ok = not ed.crew_found_problem(nm, tg)
                try:
                    evo_actions.validate("crew_create", {"name": nm, "tag": tg})
                    passed = True
                except ValueError:
                    passed = False
                self.assertEqual(ok, passed, (name, tag))

    def test_requirement_labels(self):
        cr = ed.menu_data(card(), lead_me())["crew"]
        self.assertEqual(ed.crew_req_label("time:TIMEATTACK:8105", cr), "beat the time on Adenau Climb")
        self.assertEqual(ed.crew_req_label("time:TIMEATTACK:4242", cr), "beat the time on TIMEATTACK:4242")
        self.assertEqual(ed.crew_req_label("stat:rank:3000", cr), "3,000 XP")
        self.assertEqual(ed.crew_req_label("stat:routes:1", cr), "1 route")
        self.assertEqual(ed.crew_req_label("stat:drag_wins:5", cr), "5 drag wins")
        self.assertEqual(ed.crew_req_label("<x>", cr), "?")

    def test_the_rules_editor(self):
        d = ed.menu_data(card(), lead_me())
        cr, m = d["crew"], d["crew"]["mine"]
        st = ed.crew_rules_init(m, cr)
        self.assertEqual((st["mode"], st["gate"], len(st["slots"])), ("test", "all", 3))
        self.assertEqual([ed.crew_slot_code(s) for s in st["slots"]], ["time:TIMEATTACK:8122", "stat:routes:5", ""])
        self.assertEqual(ed.crew_rules_params(st, m)[1], "these are the rules already")
        st["slots"][2] = {"type": "stat", "route": "", "stat": "rank", "n": 3000}
        st["gate"] = "any"
        self.assertEqual(ed.crew_rules_params(st, m),
                         ({"mode": "test", "gate": "any", "reqs": ["time:TIMEATTACK:8122", "stat:routes:5", "stat:rank:3000"]}, ""))
        st["slots"] = [{"type": "none", "route": "", "stat": "", "n": 0}] * 3
        self.assertEqual(ed.crew_rules_params(st, m)[1], "an entry test needs at least one requirement")
        st["mode"] = "invite"
        self.assertEqual(ed.crew_rules_params(st, m), ({"mode": "invite", "gate": "any", "reqs": []}, ""))
        member = ed.menu_data(card(), private_me())["crew"]["mine"]
        self.assertEqual(ed.crew_rules_params(st, member)[1], "only the crew's leader can change its rules")
        import evo_actions
        evo_actions.validate("crew_rules", {"mode": "test", "gate": "any", "reqs": ["time:TIMEATTACK:8122", "stat:rank:3000"]})

    def test_the_total_steps(self):
        step = ed.crew_stat_step
        self.assertEqual([step("routes", 5, 1), step("routes", 10, 1), step("routes", 12, 1), step("routes", 10, -1), step("routes", 1, -1)],
                         [6, 15, 15, 9, 1])
        self.assertEqual([step("rank", 1000, 1), step("rank", 10000, 1), step("rank", 10000, -1), step("rank", 100, -1)],
                         [1500, 11000, 9500, 100])
        self.assertEqual(step("rank", 9999999, 1), 9999999)

    def test_invite_kick_and_found_blocks(self):
        d = ed.menu_data(card(), lead_me())
        self.assertEqual(ed.crew_invite_names(d), ["TurboTim", "Sven <3 Eifel"])     # not members, not invited, not me
        self.assertEqual(ed.crew_invite_block(d, "TurboTim"), "")
        self.assertEqual(ed.crew_invite_block(d, "Kai.R"), "Kai.R is in your crew already")
        self.assertEqual(ed.crew_invite_block(d, "Ronny GT"), "Ronny GT is invited already")
        self.assertEqual(ed.crew_kick_block(d, "Kai.R"), "")
        self.assertEqual(ed.crew_kick_block(d, "Max Eifel"), "that is you: use Leave crew")
        self.assertEqual(ed.crew_kick_block(d, "Nobody"), "pick a member of your crew")
        member = ed.menu_data(card(), private_me())
        self.assertEqual(ed.crew_invite_block(member, "TurboTim"), "only the crew's leader can invite")
        self.assertEqual(ed.crew_kick_block(member, "Nora V."), "only the crew's leader can remove members")
        self.assertEqual(ed.crew_found_block(member), "you are in Green Hell Crew: leave it first")
        none = ed.menu_data(card(), crew_me(crew=False))
        self.assertEqual(ed.crew_found_block(none), "")
        me = crew_me(crew=False)
        me["private"]["shop"]["crews"]["create_fee"] = 20000
        self.assertEqual(ed.crew_found_block(ed.menu_data(card(), me)), "founding a crew costs €20,000")

    def test_the_crew_confirm_boxes(self):
        d = ed.menu_data(card(), lead_me())
        box = ed.confirm_for("crew_create", {"name": "Night Owls", "tag": "now"}, d)
        self.assertEqual((box["title"], box["rows"], box["ok"]), ("Found the crew Night Owls [NOW]", [("Founding fee", "free")], "Found crew"))
        self.assertEqual(ed.confirm_for("crew_create", {"name": "", "tag": ""}, d)["title"], "Found a crew")
        me = crew_me(crew=False)
        me["private"]["shop"]["crews"]["create_fee"] = 2000
        box = ed.confirm_for("crew_create", {"name": "Night Owls", "tag": ""}, ed.menu_data(card(), me))
        self.assertEqual((box["title"], box["rows"], box["ok"]),
                         ("Found the crew Night Owls", [("Founding fee", "€2,000"), ("Wallet after", "€10,450")], "Found crew · €2,000"))
        rules = ed.confirm_for("crew_rules", {"mode": "test", "gate": "any", "reqs": ["time:TIMEATTACK:8105", "stat:rank:3000"]}, d)
        self.assertEqual(rules["rows"], [("Who can join", "entry test"), ("Pass", "any one of them"),
                                         ("Requirement 1", "beat the time on Adenau Climb"), ("Requirement 2", "3,000 XP")])
        self.assertIn("slowest member", rules["note"])
        inv = ed.confirm_for("crew_rules", {"mode": "invite", "gate": "all", "reqs": []}, d)
        self.assertEqual(inv["rows"], [("Who can join", "invited drivers")])
        self.assertIn("closes the 1 open application", inv["note"])
        kick = ed.confirm_for("crew_kick", {"to": "Nora V."}, d)
        self.assertEqual((kick["title"], kick["rows"], kick["bad"]),
                         ("Remove Nora V. from Green Hell Crew", [("Crew", "Green Hell Crew"), ("Drivers after", "3 / 8")], True))

    def test_the_demo_has_a_crew_max_leads_and_backs(self):
        import inspect
        self.assertEqual(inspect.signature(ed.run_menu_demo).parameters["crew"].default, "lead")
        d = ed.menu_data(card(), lead_me())
        m = d["crew"]["mine"]
        self.assertTrue(m["lead"])
        self.assertEqual([(x["driver"], x["leader"]) for x in m["members"]][0], ("Max Eifel", True))
        self.assertEqual(([x["driver"] for x in m["invited"]], [x["driver"] for x in m["applying"]]), (["Ronny GT"], ["TurboTim"]))
        self.assertIsNone(d["crew"]["application"])
        self.assertTrue(d["backs"]["on"] and d["backs"]["mine"] and d["backs"]["money"] and d["backs"]["results"])
        self.assertEqual(ed.APP_VERSION, "7.1.0")                                   # 6.1: the HUD bar, drag timer on revs; 6.2 (2026-12-20): B7 version bump


class MenuCrewToolsRenderTest(_RenderBase, unittest.TestCase):
    """5.2: found a crew (the name and tag boxes), the leader's tools and Remove, drawn into a hidden window."""

    def test_found_a_crew_from_the_game(self):
        mode, net = self._mode(me=crew_me(crew=False))
        rec, texts = self._buttons(mode, "crew:mine")
        self.assertIn("JOIN OR FOUND A CREW", texts)
        _l, cb, _k, _t = self._one(rec, "Found a crew")
        self.assertIsNotNone(cb)
        cb()
        ui = mode.ui
        m = mode.nav.modal
        self.assertEqual((m["action"], m["entry"], m["title"]), ("crew_create", "crew", "Found a crew"))
        self.assertEqual([f for f, _e, _v in ui._boxes], ["name", "tag"])
        self.assertIs(ui._plate_e, ui._boxes[0][1])
        name, tag = ui._boxes[0][2], ui._boxes[1][2]
        name.set("ab")
        ui._confirm()                                                              # too short: nothing is sent
        self.assertIs(mode.nav.modal, m)
        self.assertEqual(ui.cv.itemcget(ui._entry_hint, "text"), "A crew name has at least 3 characters")
        name.set("  night  owls<>")
        tag.set("now!")
        self.assertEqual((name.get(), tag.get()), ("night owls", "NOW"))
        self.assertEqual(m["params"], {"name": "night owls", "tag": "NOW"})
        self.assertIn("night owls [NOW]", ui.cv.itemcget(ui._entry_hint, "text"))
        boxes = [e for _f, e, _v in ui._boxes]
        mode.toast = ("ok", "something happened", 10 ** 12)
        ui.render()                                                                # a redraw keeps the boxes
        self.assertEqual([e for _f, e, _v in ui._boxes], boxes)
        with contextlib.redirect_stdout(io.StringIO()):
            ui._confirm()
        sent = net.snapshot()["sent"]
        self.assertEqual([(s["action"], s["label"]) for s in sent], [("crew_create", "Found the crew night owls [NOW]")])
        self.assertIsNone(mode.nav.modal)
        ui.render()
        self.assertEqual(ui._boxes, [])
        self.assertFalse(any(e.winfo_exists() for e in boxes))

    def test_the_name_and_tag_boxes_keep_their_keys(self):
        mode, _ = self._mode(me=crew_me(crew=False))
        mode.go("crew:mine")
        ui = mode.ui
        ui._crew_found_box()
        name, tag = ui._boxes[0][1], ui._boxes[1][1]
        with mock.patch.object(ui.win, "focus_get", lambda: tag):
            self.assertTrue(ui._typing())
            self.assertIsNone(ui._key_move(1))
            self.assertIsNone(ui._key_activate(space=True))
        with mock.patch.object(ui, "_confirm") as conf, mock.patch.object(mode, "back") as back:
            for box in (name, tag):
                for seq in ("<Return>", "<KP_Enter>", "<Escape>", "<Tab>", "<Shift-Tab>"):
                    cmd = box.bind(seq).split("[", 1)[1].split()[0]
                    self.assertEqual(ui.win.tk.call(cmd, *["0"] * 19), "break", seq)
        self.assertEqual((conf.call_count, back.call_count), (4, 2))
        mode.back()
        ui.render()
        self.assertEqual(ui._boxes, [])

    def test_the_plate_box_is_unchanged(self):
        mode, _ = self._mode()
        mode.go("garage:titles")
        mode.ui._plate_box()
        self.assertEqual([f for f, _e, _v in mode.ui._boxes], ["text"])
        self.assertEqual(ed.MENU_ENTRY_H["plate"], 58)
        mode.ui._entry_var.set("ab<script>!x9")
        self.assertEqual(mode.nav.modal["params"], {"text": "ABSCRIPT"})
        mode.back()

    def test_leader_tools_rules_and_invite(self):
        mode, net = self._mode(me=lead_me())
        texts = self._draw(mode, "crew:mine")
        self.assertIn("LEADER TOOLS", texts)
        rec, texts = self._buttons(mode, "crew:lead")
        for t in ("RULES", "INVITE A DRIVER", "OPEN INVITES · 1", "APPLYING · 1", "TurboTim", "Ronny GT"):
            self.assertIn(t, texts)
        self.assertIsNone(self._one(rec, "Save rules")[1])                          # nothing changed yet
        self.assertIsNone(self._one(rec, "Undo")[1])
        ui = mode.ui
        ui._rules_set("mode", "invite")
        rec, texts = self._buttons(mode)
        self.assertIsNotNone(self._one(rec, "Undo")[1])
        self._one(rec, "Save rules")[1]()
        m = mode.nav.modal
        self.assertEqual((m["action"], m["params"]), ("crew_rules", {"mode": "invite", "gate": "all", "reqs": []}))
        mode.back()
        ui._rules_set("mode", "test")
        ui._slot_set(2, "stat")                                                    # the empty third slot: a total
        ui._slot_cycle(2, -1)                                                      # routes -> rank (the list wraps)
        ui._slot_n(2, 1)
        st = mode.nav.sel["crew_rules"]
        self.assertEqual(ed.crew_slot_code(st["slots"][2]), "stat:rank:1500")
        ui._slot_set(0, "none")
        ui._rules_set("gate", "any")
        rec, texts = self._buttons(mode)
        self._one(rec, "Save rules")[1]()
        self.assertEqual(mode.nav.modal["params"], {"mode": "test", "gate": "any", "reqs": ["stat:routes:5", "stat:rank:1500"]})
        self.assertIn(("Requirement 2", "1,500 XP"), mode.nav.modal["rows"])
        with contextlib.redirect_stdout(io.StringIO()):
            mode.confirm()
        _l, cb, _k, _t = self._one(self._buttons(mode)[0], "Invite TurboTim")
        cb()
        self.assertEqual((mode.nav.modal["action"], mode.nav.modal["params"]), ("crew_invite", {"to": "TurboTim"}))
        with contextlib.redirect_stdout(io.StringIO()):
            mode.confirm()
        ui._inv_to(1)
        self.assertIsNotNone(self._one(self._buttons(mode)[0], "Invite Sven <3 Eifel")[1])
        self.assertEqual([s["action"] for s in net.snapshot()["sent"]], ["crew_invite", "crew_rules"])      # newest first

    def test_layout_stays_in_its_cards(self):
        """Nothing spills: the backs tab stays inside its 562-high cards; Leader tools with the most requirement slots
        (5) keeps every slot above Save rules."""
        mode, _ = self._mode()
        self._draw(mode, "club:backs")
        ui = mode.ui
        S, cv = ui.S, ui.cv
        bottom = (ui.CY + 56 + 562) * S + 1
        for i in cv.find_all():
            b = cv.bbox(i)
            if cv.type(i) == "text" and b and b[0] >= ui.CX * S - 1:
                self.assertLessEqual(b[3], bottom, cv.itemcget(i, "text"))
        me = lead_me()
        me["private"]["shop"]["crews"]["max_requirements"] = 5
        me["features"]["crews"]["mine"]["reqs"] += [{"code": "stat:rank:3000", "type": "stat", "text": "3,000 XP"},
                                                    {"code": "stat:race_finishes:20", "type": "stat", "text": "20 races finished"},
                                                    {"code": "time:TIMEATTACK:8105", "type": "time", "text": "Adenau Climb"}]
        mode, _ = self._mode(me=me)
        rec, _texts = self._buttons(mode, "crew:lead")
        self.assertEqual(len(mode.nav.sel["crew_rules"]["slots"]), 5)
        ui = mode.ui
        S, cv = ui.S, ui.cv
        save_top = cv.bbox(self._one(rec, "Save rules")[3])[1]
        left, right = ui.CX * S - 1, (ui.CX + 600) * S
        for i in cv.find_all():
            b = cv.bbox(i)
            if b and left <= b[0] < right and (b[1] + b[3]) / 2 < save_top - 2 and b[3] - b[1] < 100 * S:   # not the card
                self.assertLessEqual(b[3], save_top + 1, (cv.type(i), cv.type(i) == "text" and cv.itemcget(i, "text")))

    def _key_to(self, ui, tag):
        """Tab until the keyboard focus is on the item with this tag (fails when Tab never gets there)."""
        for _ in range(len(ui.focusables) + 2):
            ui._key_move(1)
            if ui._focus_scope()[ui.focus_i][0] == tag:
                return
        self.fail(f"Tab never reached {tag}")

    def test_leader_tools_and_found_from_the_keyboard(self):
        mode, _ = self._mode(me=lead_me())
        self._draw(mode, "crew:lead")
        ui = mode.ui
        chip = next(i for i in ui.cv.find_all() if ui.cv.type(i) == "text" and ui.cv.itemcget(i, "text") == "INVITE ONLY")
        self._key_to(ui, ui.cv.gettags(chip)[0])
        self.assertEqual(ui._key_activate(), "break")                            # Enter on the chip
        self.assertEqual(mode.nav.sel["crew_rules"]["mode"], "invite")
        rec, _t = self._buttons(mode)
        self._key_to(ui, self._one(rec, "Save rules")[3])
        ui._key_activate(space=True)                                              # Space works too
        self.assertEqual((mode.nav.modal["action"], mode.nav.modal["params"]), ("crew_rules", {"mode": "invite", "gate": "all", "reqs": []}))
        mode.back()
        rec, _t = self._buttons(mode, "crew:mine")
        self._key_to(ui, [r for r in rec if r[0] == "Remove"][-1][3])
        ui._key_activate()
        self.assertEqual((mode.nav.modal["action"], mode.nav.modal["params"]), ("crew_kick", {"to": "Nora V."}))
        mode.back()
        mode, _ = self._mode(me=crew_me(crew=False))
        rec, _t = self._buttons(mode, "crew:mine")
        ui = mode.ui
        self._key_to(ui, self._one(rec, "Found a crew")[3])
        ui._key_activate()
        self.assertEqual((mode.nav.modal["action"], mode.nav.modal["entry"]), ("crew_create", "crew"))
        self.assertEqual(len(ui._boxes), 2)
        mode.back()

    def test_a_time_needs_a_route_somebody_drove(self):
        me = lead_me()
        me["private"]["shop"]["crews"]["routes"] = []
        mode, _ = self._mode(me=me)
        self._draw(mode, "crew:lead")
        mode.ui._slot_set(2, "time")
        self.assertEqual(ed.crew_slot_code(mode.nav.sel["crew_rules"]["slots"][2]), "")

    def test_remove_a_member(self):
        mode, net = self._mode(me=lead_me())
        rec, texts = self._buttons(mode, "crew:mine")
        self.assertIsNotNone(self._one(rec, "Change rules")[1])
        rm = [r for r in rec if r[0] == "Remove"]
        self.assertEqual([(r[2], r[1] is not None) for r in rm], [("bad", True)] * 3)  # Kai.R, Lotte_88, Nora V.; never me
        rm[0][1]()
        m = mode.nav.modal
        self.assertEqual((m["action"], m["params"], m["bad"]), ("crew_kick", {"to": "Kai.R"}, True))
        self.assertIn("REMOVE  [ENTER]", self._texts(mode))
        with contextlib.redirect_stdout(io.StringIO()):
            mode.confirm()
        self.assertEqual([s["action"] for s in net.snapshot()["sent"]], ["crew_kick"])

    def test_a_member_has_no_leader_tools(self):
        mode, _ = self._mode()                                                    # Max is a member, Kai.R leads
        rec, texts = self._buttons(mode, "crew:lead")
        self.assertEqual(mode.nav.tab["crew"], "mine")
        self.assertNotIn("LEADER TOOLS", texts)
        self.assertFalse([r for r in rec if r[0] in ("Remove", "Change rules", "Found a crew")])

    def test_no_crew_screen_sends_you_to_the_website(self):
        for me in (lead_me(), private_me(), crew_me(crew=False)):
            mode, _ = self._mode(me=me)
            for tab in ("crew:mine", "crew:lead", "crew:invites", "crew:find", "sec-drive"):
                texts = self._draw(mode, tab)
                self.assertFalse([t for t in texts if "chilleddvs.com" in t], tab)
        empty = crew_me(crew=False)
        empty["features"]["crews"]["finder"] = []
        empty["private"]["crew"]["finder"] = []
        mode, _ = self._mode(me=empty)
        rec, texts = self._buttons(mode, "crew:find")
        self.assertIn("NO CREWS YET", texts)
        self.assertIsNotNone(self._one(rec, "Found a crew")[1])

    def test_the_crew_sample_leader_draws_with_her_own_rules(self):
        if not os.path.exists(CREWS_SAMPLE):
            self.skipTest("no CREWS_SAMPLE.json")
        blk, rules = crew_sample("Anna, leader")
        mode, _ = self._mode(me=crew_me(blk, rules, driver="Anna"))
        d = mode.data()
        self.assertTrue(d["crew"]["mine"] and d["crew"]["mine"]["lead"])
        self._draw(mode, "crew:lead")
        st = mode.nav.sel["crew_rules"]
        self.assertEqual([ed.crew_slot_code(s) for s in st["slots"] if ed.crew_slot_code(s)],
                         [r["code"] for r in d["crew"]["mine"]["reqs"] if r["code"]])
        self.assertEqual(ed.crew_rules_params(st, d["crew"]["mine"])[1], "these are the rules already")

    def test_junk_never_breaks_the_leader_tools(self):
        n = 0
        for blk in junk_variants(lead_me()["features"]["crews"], seed=13, n=12):
            me = lead_me()
            me["features"]["crews"] = blk
            mode, _ = self._mode(me=me)
            for tab in ("crew:lead", "crew:mine"):
                self._draw(mode, tab)
            n += 1
        self.assertEqual(n, 12)



# ---------------------------------------------------------------------------------------------- 6.0 zero config
class _Resp:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def read(self, n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def gfx_bytes(first="Chilled", last="DVS", car="Toyota Supra MKIV"):
    b = bytearray(8192)
    for off, s in ((ed.G_FIRST_NAME, first), (ed.G_LAST_NAME, last), (3086, car)):
        raw = s.encode("utf-8")
        b[off:off + len(raw)] = raw
    return bytes(b)


class _View:
    """A shared-memory view: the game fills it in place, so each read may show the next bytes (the last one stays)."""
    def __init__(self, *frames):
        self.frames, self.closed = list(frames), False

    def read(self, n):
        b = self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]
        return b[:n]

    def close(self):
        self.closed = True


class ZeroConfigTest(unittest.TestCase):
    """the owner 20/12: "get rid of the config file". Built-in settings, the name from the game, Sign in with Steam."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.signin = os.path.join(self.tmp.name, "home", "signin.json")
        self.settings = os.path.join(self.tmp.name, "menu_settings.json")
        for p in (mock.patch.object(ed, "CONFIG", os.path.join(self.tmp.name, "config.json")),
                  mock.patch.object(ed, "SIGNIN_FILE", self.signin), mock.patch.object(ed, "MENU_SETTINGS", self.settings),
                  mock.patch.object(ed, "builtin_cfg", lambda: {"relay_url": BASE_CFG["relay_url"], "relay_secret": SECRET})):
            p.start()
            self.addCleanup(p.stop)

    def write(self, path, obj):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)

    def test_no_config_file_at_all(self):
        c = ed.cfg()
        self.assertEqual((c["relay_url"], c["relay_secret"], c["driver_name"]), (BASE_CFG["relay_url"], SECRET, ""))
        self.assertTrue(c["roleplay"] and c["menu"] and c["career"] and c["drag"])
        self.assertEqual((c["drag_token"], c["signed_via"]), ("", ""))
        self.assertEqual(c["menu_url"], ME_URL)

    def test_no_built_in_settings_and_no_config_stops_with_a_plain_line(self):
        with mock.patch.object(ed, "builtin_cfg", lambda: {}):
            with self.assertRaises(SystemExit) as e:
                ed.cfg()
        self.assertIn("download it again", str(e.exception))

    def test_the_sign_in_on_this_pc_is_the_token(self):
        ed.save_signin(TOKEN, "Chilled DVS", self.signin)
        c = ed.cfg()
        self.assertEqual((c["drag_token"], c["signed_via"]), (TOKEN, "steam"))
        self.write(ed.CONFIG, {"drag_token": "  other  "})        # 6.1 (ZC-03): a Steam sign-in wins over an old config
        self.assertEqual((ed.cfg()["drag_token"], ed.cfg()["signed_via"]), (TOKEN, "steam"))
        self.assertTrue(ed.forget_signin(self.signin))
        self.assertEqual((ed.cfg()["drag_token"], ed.cfg()["signed_via"]), ("other", "config"))   # signed out of Steam
        os.remove(ed.CONFIG)
        self.assertEqual(ed.cfg()["drag_token"], "")
        self.write(self.signin, {"token": "x" * 500})                           # junk is no token
        self.assertEqual(ed.read_signin(self.signin), "")

    def test_roleplay_is_on_for_everyone_and_settings_can_switch_it_off(self):
        self.write(ed.CONFIG, {"roleplay": False, "driver_name": "YourName"})   # the old example config
        c = ed.cfg()
        self.assertTrue(c["roleplay"])
        self.assertEqual(c["driver_name"], "")                                  # a placeholder: the game's name
        self.write(self.settings, {"roleplay_off": True})
        self.assertFalse(ed.cfg()["roleplay"])
        os.remove(self.settings)
        self.write(ed.CONFIG, {"roleplay_off": True})
        self.assertFalse(ed.cfg()["roleplay"])

    def test_the_name_comes_from_the_game(self):
        self.assertEqual(ed.name_from_graphics(gfx_bytes()), "Chilled DVS")
        self.assertEqual(ed.name_from_graphics(gfx_bytes("Test", "Driver 33")), "Test Driver 33")
        self.assertEqual(ed.name_from_graphics(gfx_bytes("Solo", "")), "Solo")
        self.assertEqual(ed.name_from_graphics(gfx_bytes("", "")), "")
        self.assertEqual(ed.name_from_graphics(gfx_bytes("A" * 33, "B" * 33)), ("A" * 33 + " " + "B" * 33)[:40])  # cut at 40
        self.assertEqual(ed.name_from_graphics(b"short"), "")

    def test_wait_for_the_game_then_its_name(self):
        tries = iter([None, None, "phys"])
        said, slept = [], []
        view = _View(gfx_bytes("", ""), gfx_bytes())
        views = iter([None, view])
        c = {"driver_name": ""}
        m, name = ed.wait_for_game(c, opener=lambda: (next(tries), "acevo_pmf_physics"),
                                   gfx=lambda: (next(views), "g"), sleep=slept.append, said=said.append)
        self.assertEqual((m, c["driver_name"]), ("phys", "Chilled DVS"))
        self.assertTrue(said[0].startswith("Waiting for AC EVO"))
        self.assertEqual(said[-1], "Driver: Chilled DVS (your name in AC EVO)")
        self.assertEqual(slept, [3.0, 3.0, 2.0, 2.0])
        self.assertTrue(view.closed)
        c = {"driver_name": ""}                                                 # a test hook: no endless wait
        self.assertEqual(ed.wait_for_game(c, opener=lambda: (None, None), sleep=slept.append, said=said.append, tries=3),
                         (None, None))
        c = {"driver_name": "Config Name"}                                      # a config.json name is kept
        ed.wait_for_game(c, opener=lambda: ("phys", "p"), gfx=lambda: self.fail("no need to read the name"), said=said.append)
        self.assertEqual(c["driver_name"], "Config Name")

    def link(self, replies, clock=None):
        clock = clock or Clock()
        calls, opened = [], []

        def opener(req, timeout=0):
            calls.append(req)
            r = replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return _Resp(json.dumps(r).encode())
        lk = ed.AppLink(dict(BASE_CFG), opener=opener, clock=clock, browser=opened.append, sleep=lambda s: None,
                        path=self.signin)
        return lk, calls, opened, clock

    def test_sign_in_with_steam(self):
        lk, calls, opened, clock = self.link([{"ok": True, "state": "waiting"},
                                              {"ok": True, "state": "done", "token": TOKEN, "name": "Chilled DVS"}])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lk.start(thread=False)
            self.assertEqual(lk.state, "waiting")
            self.assertRegex(lk.code, r"^[0-9a-f]{32}$")
            self.assertEqual(opened, ["https://chilleddvs.com/evo/link#" + lk.code])   # the code in the # part only
            self.assertRegex(lk.check, r"^[0-9A-F]{4}-[0-9A-F]{4}$")
            self.assertEqual(lk.step(), ed.APP_LINK_EVERY_S)
            self.assertEqual(lk.step(), 0)
        self.assertEqual((lk.state, lk.name), ("done", "Chilled DVS"))
        self.assertEqual(ed.read_signin(self.signin), TOKEN)
        for req in calls:
            self.assertEqual(req.full_url, "https://chilleddvs.com/api/evo-app/link")   # never the code in a URL
            self.assertEqual(json.loads(req.data), {"code": lk.code})
            self.assertNotIn("X-evo-token", req.headers)
        self.assertNotIn(TOKEN, out.getvalue() + repr(lk))
        lk.start(thread=False)                                                  # a new sign-in, a new code
        self.assertEqual(len(opened), 2)

    def test_sign_in_errors(self):
        lk, calls, _, clock = self.link([urllib.error.HTTPError("u", 429, "slow", {}, None), OSError("down"),
                                         {"ok": True, "state": "waiting"}])
        lk.start(thread=False)
        self.assertEqual(lk.step(), 30.0)
        self.assertEqual(lk.step(), ed.APP_LINK_EVERY_S * 2)
        self.assertEqual(lk.state, "waiting")
        clock.t += ed.APP_LINK_TTL_S + 1
        lk.step()                                                               # 6.1 (LINK-5): one more ask after the TTL
        self.assertEqual((lk.state, len(calls)), ("waiting", 3))
        lk.step()
        self.assertEqual((lk.state, len(calls)), ("failed", 3))
        self.assertIn("ran out", lk.error)
        lk, *_ = self.link([urllib.error.HTTPError("u", 404, "no", {}, None)])
        lk.start(thread=False)
        lk.step()
        self.assertIn("does not take app sign-ins", lk.error)
        lk, *_ = self.link([{"ok": True, "state": "done", "token": "bad\ntoken"}])
        lk.start(thread=False)
        lk.step()
        self.assertEqual((lk.state, ed.read_signin(self.signin)), ("failed", ""))
        lk = ed.AppLink({"relay_url": "http://evil.example/webhook/drift"}, browser=lambda u: None)
        lk.start(thread=False)
        self.assertEqual(lk.state, "failed")                                    # never over plain http

    def test_the_menu_restarts_once_after_the_sign_in(self):
        clock = Clock()
        mode, hk, net = make_mode(clock)
        restarts = []
        mode.restart = lambda: restarts.append(clock.t)
        mode.link.state, mode.link.name = "done", "Chilled DVS"
        mode.tick(clock.t, 0.0)
        self.assertIn("Signed in as Chilled DVS", mode.toast[1])
        clock.t += 1.0
        mode.tick(clock.t, 0.0)
        self.assertEqual(restarts, [])
        clock.t += 1.5
        mode.tick(clock.t, 0.0)
        clock.t += 5
        mode.tick(clock.t, 0.0)
        self.assertEqual(len(restarts), 1)
        mode.link.state, mode.link.error = "failed", "the sign-in ran out"
        mode.tick(clock.t, 0.0)
        self.assertEqual(mode.toast[:2], ("err", "the sign-in ran out"))

    def test_roleplay_switch_and_sign_out_save_and_restart(self):
        clock = Clock()
        mode, hk, net = make_mode(clock)
        mode.demo = False
        restarts = []
        mode.restart = lambda: restarts.append(1)
        ed.save_signin(TOKEN, "", self.signin)
        mode.set_roleplay(False)
        with open(self.settings, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"roleplay_off": True})
        clock.t += 2
        mode.tick(clock.t, 0.0)
        mode.sign_out()
        clock.t += 2
        mode.tick(clock.t, 0.0)
        self.assertEqual((len(restarts), ed.read_signin(self.signin)), (2, ""))

    def test_settings_and_sign_in_pages_draw_the_steam_button(self):
        clock = Clock()
        root = tk_root()
        career = mock.Mock()
        career.net = FakeNet()
        career.net.state = (1, card(), 0.0, "ok", "")
        mode = ed.MenuMode(menu_cfg(), career, net=FakeMenuNet(False, None), hotkey=FakeHotkey(),
                           ui=lambda m: ed.MenuUI(m, root, screen=(1920, 1080)), clock=clock)
        texts = []
        for page in ("settings", "history"):          # 6.1: "signin" is no screen; signed out, history shows that page
            mode.open_menu()
            mode.go(page)
            mode.ui.render()
            cv = mode.ui.cv
            texts.append([cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"])
            mode.close()
        for got in texts:
            self.assertIn("SIGN IN WITH STEAM", [s.upper() for s in got])
            self.assertFalse([s for s in got if "config.json" in s], got)
        mode.link.code, mode.link.state = "abcd1234" + "0" * 24, "waiting"
        mode.open_menu()
        mode.go("settings")
        mode.ui.render()
        cv = mode.ui.cv
        got = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
        self.assertTrue(any("ABCD-1234" in s for s in got), got)
        mode.close()

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = unittest.main(exit=False, verbosity=2 if "-v" in sys.argv else 1, argv=[sys.argv[0]])
    if NET_CALLS:
        print("REAL NETWORK WAS TOUCHED:", len(NET_CALLS))
    sys.exit(0 if res.result.wasSuccessful() and not NET_CALLS else 1)
