"""Taxi passengers and the load (22/12/2026, evo_passengers + evo_customers): the people and their Spanish, the sliding
load, the talk during a ride, the ending with its reasons, the shift offer and its bonus against the career's own rule,
the card at 1280x720 and 1920x1080 in both languages (hidden windows), and the switch: off = the 6.3 taxi."""
import copy
import json
import math
import os
import re
import tempfile
import unittest
from unittest import mock

import evo_customers as C
import evo_i18n as I
import evo_i18n_es as IES
import evo_passengers as P
import evo_rp as R
import test_evo_rp_app as TA

A, ed = TA.A, TA.ed


def setUpModule():
    TA.setUpModule()


def tearDownModule():
    TA.tearDownModule()


class Voice:
    """The app's voice as RPCore sees it: remembers what was said."""

    def __init__(self):
        self.last, self.said = {}, []

    def say(self, text, key=None, every=0.0, now=None):
        k = key or text
        if every and now - self.last.get(k, -1e9) < every:
            return False
        self.last[k] = now
        self.said.append((now, text))
        return True


def ride(kind="taxi", voice=None, state_path=None, night=False, **kw):
    """A core with one long, straight job: pickup at 200 m, drop at 4 km (nothing on the way)."""
    core, sent, clock = TA.make_core(voice=voice, state_path=state_path)
    core.cams = None
    core.limit = None
    core._nav = lambda *a: None                        # the made-up road is not on the map
    stop = lambda i, x: {"id": "s%d" % i, "x": float(x), "z": 0.0, "label": "Stop %d" % i, "kind": "place"}   # noqa: E731
    job = dict({"id": "j-" + kind, "kind": kind, "day": core.day, "index": 0, "cargo": "pastries", "cargo_name": "Fresh pastries",
                "title": "Test " + kind, "line": "Bread rolls for the breakfast tables.", "pickup": stop(0, 200),
                "drops": [stop(1, 4200)], "route_km": 4.0, "route_src": "road", "base_pay": 440, "time_limit_s": 900,
                "night": night, "passengers": 2 if kind == "taxi" else 0, "shared": False, "plan": 2}, **kw)
    core.board = [job]
    core.board_key = "test"
    core.refresh_board = lambda: None
    core.world.limit_at = lambda *a: None
    return core, sent, clock, job


class Drive:
    """10 samples a second along x, with real speeding up and braking."""

    def __init__(self, core, clock, x=0.0):
        self.core, self.clock, self.x, self.z, self.v, self.h = core, clock, x, 0.0, 0.0, 0.0
        self.step(0.0)

    def step(self, dt=0.1):
        self.clock.t += dt
        self.x += self.v * dt * math.cos(self.h)
        self.z += self.v * dt * math.sin(self.h)
        self.core.feed(TA.sample(self.clock.t, self.x, self.z, self.v * 3.6, self.h), True)

    def speed(self, v, a):
        while abs(self.v - v) > 1e-6:
            self.v += max(-a * 0.1, min(a * 0.1, v - self.v))
            self.step()

    def to(self, x, a=2.0):
        """Roll to x and stop there softly."""
        while self.x + self.v * self.v / (2 * a) < x - 1.0:
            self.step()
        self.speed(0.0, a)

    def wait(self, secs):
        for _ in range(int(secs * 10)):
            self.step()


def start(core, clock, job):
    core.accept(job["id"], clock.t)
    d = Drive(core, clock)
    d.speed(15.0, 2.0)
    d.to(200)
    d.wait(4)
    return d


class PeopleTest(unittest.TestCase):
    def test_sixty_people_day_and_night(self):
        cs = list(C.CUSTOMERS.values())
        self.assertGreaterEqual(len(cs), 60)
        self.assertEqual(len({c["name"] for c in cs}), len(cs))
        self.assertGreaterEqual(sum(P.allowed(c, True) for c in cs), 20)
        self.assertGreaterEqual(sum(P.allowed(c, False) for c in cs), 40)
        lines = [c[k] for c in cs for k in ("hello", "chat", "good", "bad")]
        self.assertEqual(len(set(lines)), len(lines), "everybody has their own lines")
        for c in cs:
            self.assertIn(c["mood"], C.MOODS)
        for m, d in C.MOODS.items():
            self.assertEqual(set(d), {"brake", "corner", "accel", "speed", "wait", "late", "stuck", "praise"}, m)
            self.assertGreaterEqual(len(d["brake"]), 3)
            self.assertEqual(len(d["wait"]), 2)

    def test_every_text_is_short_and_has_spanish(self):
        jobs = {}
        for rows in (C._C,):
            for c in rows:
                self.assertEqual(jobs.setdefault(c[2][0], c[2][1]), c[2][1])
        for en, es in C.ES.items():
            for s in (en, es):
                self.assertLessEqual(len(s), 60, s)
                self.assertNotIn(": ", s)
                self.assertNotIn("\u00b7", s)
                self.assertEqual(A.speakable(s), s)
            if en not in ("barista",):
                self.assertNotEqual(en, es)
        for en, es in P.ES.items():
            self.assertEqual(sorted(re.findall(r"\{\d\}", en)), sorted(re.findall(r"\{\d\}", es)), en)

    def test_spanish_reaches_the_screen(self):
        I.load(IES.TABLE)
        if callable(getattr(I, "add", None)):
            I.add(P.ES)
        I.LANG = "es"
        self.addCleanup(setattr, I, "LANG", "en")
        for en, es in C.ES.items():
            self.assertEqual(I.tr(en), es)
        self.assertIn(I.tr("tip \u20ac45"), ("propina \u20ac45", "propina 45 \u20ac"))       # (either way to write money)
        self.assertEqual(I.tr("3x hard braking"), "3x frenazo")
        self.assertRegex(I.tr("Next job, about 1.2 km away. Press Control F11 to take it."),
                         r"^Siguiente trabajo, a unos 1[.,]2 km\. Pulsa Control F11 para cogerlo\.$")

    def test_cast_is_steady_and_fits_the_hour(self):
        board = [{"id": "T%d" % i, "kind": "taxi", "night": i >= 6, "day": "2026-12-22"} for i in range(12)]
        got = P.cast(board)
        self.assertEqual(got, P.cast(copy.deepcopy(board)))
        self.assertEqual(len(set(got.values())), 12)
        for j in board:
            self.assertTrue(P.allowed(C.CUSTOMERS[got[j["id"]]], j["night"]))

    def test_somebody_from_an_earlier_day_comes_back(self):
        board = [{"id": "X%d" % i, "kind": "taxi", "night": False, "day": "2026-12-22"} for i in range(60)]
        book = {c: [2, 5, "2026-12-20", "2026-12-21"] for c in ("marta", "jonas", "ines")}
        self.assertEqual(len({v for v in P.cast(board, book).values() if v in book}), 3)
        # met for the first time today: today's board does not change
        same = {c: [1, 5, "2026-12-22", "2026-12-22"] for c in book}
        self.assertEqual(P.cast(board, same), P.cast(board))

    def test_a_broken_book_is_dropped(self):
        self.assertEqual(P.clean_book({"marta": [1, 9, "a", "b"], "nobody": [1, 1, "", ""], "jonas": "x", "ines": [1, True, "", ""]}),
                         {"marta": [1, 5, "a", "b"]})
        self.assertEqual(P.clean_book([1]), {})


class SpanishToastTest(unittest.TestCase):
    def test_name_and_line_are_not_mangled(self):
        """The toast and the Jobs page go through the app's translator once more: that must change nothing."""
        core, _sent, clock, job = ride()
        I.load(IES.TABLE)
        if callable(getattr(I, "add", None)):
            I.add(P.ES)
        I.LANG = "es"
        self.addCleanup(setattr, I, "LANG", "en")
        cab = core.cabin
        for c in C.CUSTOMERS.values():
            cab.customer = lambda _job, c=c: c
            want = " \u00b7 ".join((c["name"], C.ES[c["job"]], "cliente nuevo"))
            self.assertEqual(I.tr(cab.board_line(job)), want)
            for k in ("brake", "corner", "accel", "speed"):
                for line in C.MOODS[c["mood"]][k]:
                    s = P._whole(": ", c["name"], line)
                    self.assertEqual((s, I.tr(s)), (c["name"] + ": " + C.ES[line],) * 2)
        core.accept(job["id"], clock.t)
        cab._sync()
        core.toasts.clear()
        self.assertTrue(cab.event({"ev": "harsh", "kind": "brake"}, clock.t))
        self.assertIn(core.toasts[-1][1].split(": ", 1)[1], {C.ES[x] for x in C.MOODS[cab.cust["mood"]]["brake"]})


class LoadTest(unittest.TestCase):
    def run_load(self, kind, right=0.0, fwd=0.0, secs=2.0):
        ld = P.Load(kind)
        for _ in range(int(secs * 10)):
            ld.step(0.1, right, fwd)
        return ld

    def test_smooth_driving_moves_nothing(self):
        for kind in P.LOADS:
            ld = self.run_load(kind, 4.0, -3.0, 30)          # quick but normal
            self.assertEqual((ld.x, ld.y, ld.state, ld.knocks), (0.0, 0.0, 100.0, 0), kind)

    def test_braking_throws_it_forward_and_a_right_bend_to_the_left(self):
        ld = self.run_load("fragile", fwd=-7.0)
        self.assertEqual((ld.y, ld.x), (1.0, 0.0))
        self.assertLess(ld.state, 100)
        ld = self.run_load("fragile", right=7.0)
        self.assertEqual(ld.x, -1.0)

    def test_it_stops_and_stays_where_it_slid(self):
        ld = P.Load("normal")
        for _ in range(4):
            ld.step(0.1, 0.0, -8.5)
        for _ in range(20):
            ld.step(0.1, 0.0, 0.0)
        self.assertEqual((ld.vx, ld.vy), (0.0, 0.0))
        self.assertTrue(0.0 < ld.y < 1.0, ld.y)
        self.assertEqual(ld.state, 100.0)

    def test_fragile_suffers_more_and_nothing_leaves_the_box(self):
        self.assertLess(self.run_load("fragile", fwd=-8.0).state, self.run_load("heavy", fwd=-8.0).state)
        ld = P.Load("fragile")
        for i in range(400):
            ld.step(0.1, 50.0 * (-1) ** (i // 7), 50.0 * (-1) ** (i // 5))
            self.assertTrue(abs(ld.x) <= 1 and abs(ld.y) <= 1 and 0 <= ld.state <= 100)
        self.assertEqual(ld.state, 0.0)

    def test_motion_from_telemetry(self):
        m = P.Motion()
        self.assertIsNone(m.feed(TA.sample(0.0, 0, 0, 72.0, 0.0)))
        dt, right, fwd = m.feed(TA.sample(0.1, 2, 0, 70.2, 0.02))
        self.assertAlmostEqual(fwd, -5.0, 3)
        self.assertAlmostEqual(right, 0.2 * 19.75, 2)                     # east, turning to the south = right
        self.assertIsNone(m.feed(TA.sample(5.0, 90, 0, 70.0, 0.0)))        # a break
        self.assertIsNone(m.feed(TA.sample(5.1, 900, 0, 70.0, 0.0)))       # a jump


class RideTest(unittest.TestCase):
    def test_a_smooth_ride(self):
        with tempfile.TemporaryDirectory() as tmp:
            v = Voice()
            core, sent, clock, job = ride(voice=v, state_path=os.path.join(tmp, "rp_state.json"))
            cab, cust = core.cabin, core.cabin.customer(job)
            self.assertIn(cust["name"], cab.board_line(job))
            d = start(core, clock, job)
            view = cab.view(clock.t)
            self.assertEqual((view["mode"], view["text"], view["stars"]), ("ride", cust["hello"], 5))
            d.wait(5)
            self.assertEqual(v.said[-1][1], cust["hello"])
            on_board = next(t for t, s in v.said if s.startswith("Passenger on board"))
            self.assertGreaterEqual(v.said[-1][0] - on_board, P.VOICE_GAP_S - 0.01)      # never cuts off the app's own line
            d.speed(16.0, 2.0)
            d.to(4200)
            d.wait(4)
            said = [s for _t, s in v.said]
            self.assertIn(cust["chat"], said)
            self.assertTrue(set(C.ANY["arrive"]) & set(said), said)
            self.assertEqual([a for a, _p, _l in sent], ["rp_job"])
            self.assertEqual(sent[0][1]["stars"], 5)
            e = cab.view(clock.t)
            self.assertEqual((e["mode"], e["stars"], e["text"], e["why"]), ("end", 5, cust["good"], ("a smooth ride",)))
            bd = R.pay_breakdown(job, {"status": "done", "stars": 5, "secs": 800}, core.rules)
            self.assertEqual(e["tip"], "tip " + A.fmt_eur(bd["stars"]))
            with open(os.path.join(tmp, P.STATE_FILE), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["book"], {cust["id"]: [1, 5, core.day, core.day]})
            # the next start knows them
            again = P.Cabin(core, os.path.join(tmp, P.STATE_FILE))
            self.assertEqual(again.known_text(cust), "1 ride with you")
            again.job = None
            core.job, core.run = job, R.JobRun(job, core.rules, t0=clock.t)
            again.event({"ev": "picked_up"}, clock.t)
            self.assertIn(again.text, C.ANY["again_good"])

    def test_a_rough_ride_says_why(self):
        v = Voice()
        core, sent, clock, job = ride(voice=v)
        d = start(core, clock, job)
        cust = core.cabin.cust
        for _ in range(8):
            d.speed(20.0, 3.0)
            d.speed(6.0, 9.0)
            d.wait(3)
        self.assertGreater(core.run.harsh, 4)
        self.assertTrue(set(C.MOODS[cust["mood"]]["brake"]) & {s for _t, s in v.said})
        self.assertTrue(any(t[1].startswith(cust["name"] + ": ") for t in core.toasts))
        hits, stars = core.run.harsh, core.run.stars()
        d.speed(14.0, 2.0)
        d.to(4200)
        d.wait(4)
        e = core.cabin.view(clock.t)
        self.assertEqual(e["stars"], stars)
        self.assertEqual(e["stars"], sent[0][1]["stars"])
        self.assertEqual(e["why"], ("%dx hard braking" % hits,))
        self.assertLess(e["stars"], 5)

    def test_waiting_too_long(self):
        core, _sent, clock, job = ride()
        core.accept(job["id"], clock.t)
        d = Drive(core, clock)
        cust, seen = core.cabin.cust, []
        for _ in range(610):
            d.step(1.0)
            if core.cabin.text and core.cabin.text not in seen:
                seen.append(core.cabin.text)
        self.assertEqual(seen[:2], list(C.MOODS[cust["mood"]]["wait"]))
        self.assertIn(seen[2], C.ANY["gave_up"])
        self.assertIsNone(core.job)
        self.assertEqual(core.cabin.book, {})

    def test_cancel_with_somebody_in_the_car(self):
        core, _sent, clock, job = ride()
        d = start(core, clock, job)
        core.cancel_job(clock.t)
        d.step()
        self.assertEqual(core.cabin.view(clock.t)["why"], ("you cancelled the ride",))
        d.wait(20)
        self.assertIsNone(core.cabin.view(clock.t))

    def test_a_delivery_slides_and_never_changes_the_claim(self):
        def go(on):
            core, sent, clock, job = ride("delivery")
            core.c["rp_passengers"] = on
            d = start(core, clock, job)
            for _ in range(3):
                d.speed(20.0, 3.0)
                d.speed(6.0, 9.0)
            state = core.cabin.view(clock.t)["state"] if on else None
            d.to(4200)
            d.wait(4)
            return sent, state, core, clock
        on, state, core, clock = go(True)
        self.assertLess(state, 100)
        off, _s, core2, clock2 = go(False)
        self.assertEqual(on, off)
        self.assertIsNone(core2.cabin.view(clock2.t))
        self.assertEqual(core.cabin.view(clock.t)["why"], ("load %d %%" % state,))

    def test_switched_off_is_the_old_taxi(self):
        core, _sent, clock, job = ride()
        core.c["rp_passengers"] = False
        self.assertEqual(core.cabin.board_line(job), job["line"])
        d = start(core, clock, job)
        d.speed(20.0, 3.0)
        d.speed(0.0, 9.0)
        self.assertTrue(any(l in t[1] for t in core.toasts for l in A.TAXI_LINES_HARSH["brake"]), core.toasts)

    def test_an_error_never_stops_the_job(self):
        core, sent, clock, job = ride()
        with mock.patch.object(P.Cabin, "_tick", side_effect=RuntimeError("x")), \
                mock.patch.object(P.Cabin, "_event", side_effect=RuntimeError("x")):
            d = start(core, clock, job)
            d.speed(15.0, 2.0)
            d.to(4200)
            d.wait(4)
        self.assertEqual(len(sent), 1)

    def test_the_same_job_taken_again_starts_fresh(self):
        core, _sent, clock, job = ride("delivery")
        start(core, clock, job)
        core.cabin.load.state = 20.0
        core.cancel_job(clock.t)                       # in the paused game: no sample between the two
        core.accept(job["id"], clock.t)
        Drive(core, clock)
        v = core.cabin.view(clock.t)
        self.assertEqual((v["state"], v["sub"]), (100, "Not loaded yet"))

    def test_switched_on_during_a_ride(self):
        core, _sent, clock, job = ride()
        core.c["rp_passengers"] = False
        d = start(core, clock, job)
        for _ in range(4):
            d.speed(20.0, 3.0)
            d.speed(6.0, 9.0)
            d.wait(3)
        hits = core.run.harsh
        self.assertGreater(hits, 2)
        core.c["rp_passengers"] = True
        d.speed(14.0, 2.0)
        d.to(4200)
        d.wait(4)
        self.assertEqual(core.cabin.view(clock.t)["why"], ("%dx rough driving" % hits,))
        core, _sent, clock, job = ride("delivery")
        core.c["rp_passengers"] = False
        d = start(core, clock, job)
        core.c["rp_passengers"] = True
        d.step()
        self.assertEqual(core.cabin.view(clock.t)["sub"], "")

    def test_a_broken_file_never_stops_the_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            for raw in ("{", "[" * 100000, '{"shift": {"n": 1' + "0" * 400 + "}}", '{"book": 3, "shift": {"n": NaN}}'):
                with open(os.path.join(tmp, P.STATE_FILE), "w", encoding="utf-8") as f:
                    f.write(raw)
                core, _sent, _clock, job = ride(state_path=os.path.join(tmp, "rp_state.json"))
                self.assertEqual(core.cabin.shift["n"], 0)

    def test_hot_food_cools(self):
        core, _sent, clock, job = ride("delivery", cargo="food", cargo_name="Hot meals")
        start(core, clock, job)
        cab = core.cabin
        self.assertGreater(cab.heat(clock.t), 98)
        self.assertEqual(cab.heat(clock.t + 9000), 0)
        self.assertEqual(cab.verdict(cab.t_pick + 800), "It went cold on the way.")
        self.assertEqual(cab.verdict(cab.t_pick + 100), "Still hot! Dinner is saved!")


class ShiftTest(unittest.TestCase):
    def finish_one(self, more=(), **kw):
        core, sent, clock, job = ride(**kw)
        near = [dict(copy.deepcopy(job), id=i, kind=k, night=n, pickup=dict(job["pickup"], x=float(x)),
                     drops=[dict(job["drops"][0], x=float(x) + 3000)]) for i, k, n, x in more]
        core.board = [job] + near
        core.driven = lambda *a, **k: True
        d = start(core, clock, job)
        d.speed(16.0, 2.0)
        d.to(4200)
        d.wait(4)
        return core, sent, clock, d

    MORE = (("far", "taxi", False, 60000), ("night", "taxi", True, 4300), ("conv", "convoy", False, 4300),
            ("good", "taxi", False, 5600), ("deliv", "delivery", False, 5500))

    def test_the_next_job_nearby_is_offered_and_taken(self):
        core, _sent, clock, d = self.finish_one(self.MORE)
        self.assertIsNone(core.cabin.offer)
        d.wait(7)
        of = core.cabin.offer
        self.assertEqual((of["id"], of["pct"], of["pay"]), ("good", 5, 462))
        self.assertIn("5 % ", "%d %% " % core.cabin.view(clock.t)["offer"][4])
        self.assertTrue(core.cabin.take(clock.t))
        self.assertEqual(core.job["id"], "good")
        self.assertIsNone(core.cabin.offer)
        # what the app promises is what the career's own rule gives
        end = core.cabin.shift["end"]
        n = R.chain_count([(end - 260, end)], clock.t + 60, core.rules)
        self.assertEqual(R.pay_breakdown(core.job, {"stars": 3, "secs": 890, "chain": n}, core.rules)["total"], of["pay"])

    def test_the_bonus_is_capped_and_ends_with_the_gap(self):
        core, _sent, clock, d = self.finish_one()
        cab = core.cabin
        cab.shift["n"] = 40
        self.assertEqual(cab.next_pct(), 25)
        core.cabin.shift = {"n": 3, "pay": 900, "end": clock.t - 16 * 60}
        run = mock.Mock(t_pick=clock.t, harsh=0, speeding_events=0)
        run.result.return_value = {"status": "done", "stars": 5, "secs": 100}
        cab._sync = lambda: None
        cab.cust = C.CUSTOMERS["marta"]
        core.job, core.run = core.board[0], run
        run.j, run.star_cap = core.rules["jobs"], 5
        cab._done(core.board[0], run, clock.t)
        self.assertEqual(cab.shift["n"], 1)

    def test_no_offer_when_it_would_not_count(self):
        for case in ("cap", "duty", "locked"):
            core, _sent, clock, d = self.finish_one(self.MORE)
            if case == "cap":
                core.done[core.day] = {str(i) for i in range(25)}
            elif case == "duty":
                core.duty.on = True
                core.duty.check = lambda *a: []
            else:
                core.locked = lambda: True
            d.wait(8)
            self.assertIsNone(core.cabin.offer, case)

    def test_no_card_no_offer_and_an_old_offer_is_gone(self):
        core, _sent, clock, d = self.finish_one(self.MORE)
        core.cabin.can_take = False
        d.wait(8)
        self.assertIsNone(core.cabin.offer)
        core, _sent, clock, d = self.finish_one(self.MORE)
        d.wait(8)
        clock.t += 600                                 # the game is paused: no samples
        self.assertIsNone(core.cabin.view(clock.t)["offer"])
        self.assertFalse(core.cabin.take(clock.t))
        self.assertIsNone(core.job)

    def test_the_key_is_not_a_duel_key(self):
        c = {}

        self.assertNotIn(P.NEXT_KEY, (c.get("drag_accept_key", "F9"), c.get("drag_decline_key", "F10"), "F7", "F8"))

    def test_ignored_twice_it_keeps_quiet(self):
        core, _sent, clock, d = self.finish_one(self.MORE)
        d.wait(8)
        self.assertTrue(core.cabin.offer)
        d.wait(80)
        self.assertIsNone(core.cabin.offer)
        self.assertEqual(core.cabin.ignored, 1)
        self.assertIsNone(core.cabin.view(clock.t))
        core.cabin.ignored = 2
        core.cabin._offer_at = clock.t
        d.wait(2)
        self.assertIsNone(core.cabin.offer)


class CardTest(unittest.TestCase):
    """The card on hidden windows: every state, both languages, both screens: nothing outside the card."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = TA.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")

    def views(self):
        out = []
        for c in C.CUSTOMERS.values():
            base = {"mode": "ride", "name": c["name"] + " +2", "sub": c["job"], "warn": False, "stars": 5, "face": 4,
                    "known": "12 rides with you", "offer": None}
            out += [dict(base, text=c[k]) for k in ("hello", "chat")]
            out.append({"mode": "end", "name": c["name"], "sub": "RIDE OVER", "text": c["bad"], "warn": True, "stars": 1,
                        "tip": "\u20ac120 less pay", "why": ("the car was dirty", "12x hard braking", "10x fast corner"), "face": 0,
                        "shift": "Shift: 12 jobs in a row, about \u20ac12,345", "offer": ("Village fair gear", "x", "8.9 km", "\u20ac1,234", 25, "F11")})
        out.append(dict(out[0], mode="wait", stars=None, text=""))
        for kind in P.LOADS:
            out.append({"mode": "load", "name": "Village fair gear", "sub": "Not loaded yet", "text": P.LOADS[kind]["tip"], "warn": False,
                        "stars": None, "boxes": 3, "state": 73, "heat": 55, "kind": kind, "offer": None})
        return out

    def test_everything_fits(self):
        import tkinter.font as tkfont
        I.load(IES.TABLE)
        if callable(getattr(I, "add", None)):
            I.add(P.ES)
        self.addCleanup(setattr, I, "LANG", "en")
        host = mock.Mock()
        for screen in ((1280, 720), (1920, 1080)):
            for size in ("S", "M", "L"):
                core, _s, clock, job = ride("delivery")
                hud = A.RPHud(self.root, core, TA.cfg(rp_map_size=size), ed, None, screen=screen)
                card = P.Card(hud, core.cabin, host, A.HUD_PAL)
                for lang in ("en", "es"):
                    I.LANG = lang
                    I._CACHE.clear()
                    for v in self.views():
                        core.cabin.load = P.Load(v["kind"]) if v["mode"] == "load" else None
                        card.draw(v, clock.t)
                        self.assertFalse(card.win.winfo_viewable())
                        x, y, w, h = card.geo
                        self.assertTrue(0 <= x and x + w <= screen[0] and 0 <= y and y + h <= screen[1], card.geo)
                        self.assertTrue(x + w <= screen[0] * 0.25 + 1, "stays in the corner column")
                        rows = []
                        for i in card.cv.find_withtag("s"):
                            b = card.cv.bbox(i)
                            self.assertTrue(b[0] >= -2 and b[1] >= -2 and b[2] <= w + 2 and b[3] <= h + 2, (lang, size, screen, v, b))
                            if card.cv.type(i) == "text":
                                rows.append((b, card.cv.itemcget(i, "text")))
                        for t in (v["text"],):                      # what is said is never cut
                            shown = " ".join(r[1] for r in rows)
                            if size == "M" and v["mode"] != "end":
                                self.assertIn(I.tr(t), shown.replace("\u201c", "").replace("\u201d", ""), (lang, screen))
                        for n, (a, ta) in enumerate(rows):          # no text over another
                            for b, tb in rows[n + 1:]:
                                ox, oy = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
                                self.assertFalse(ox > 3 and oy > 5, (lang, size, screen, ta, tb, ox, oy))
                card.win.destroy()
                hud.destroy()

    def test_the_box_follows_the_load_and_the_rect_covers_both(self):
        core, _s, clock, job = ride("delivery")
        hud = A.RPHud(self.root, core, TA.cfg(rp_hud_corner="bottom-right"), ed, None, screen=(1920, 1080))
        card = P.Card(hud, core.cabin, mock.Mock(), A.HUD_PAL)
        start(core, clock, job)
        v = core.cabin.view(clock.t)
        self.assertEqual((v["mode"], v["boxes"]), ("load", 1))
        card.draw(v, clock.t)
        self.assertLess(card.geo[1] + card.geo[3], hud.geo[1])               # no room below: above it

        def box():
            return card.cv.coords(card.cv.find_withtag("d")[-1])
        a = box()
        core.cabin.load.y = 1.0
        card.draw(v, clock.t)
        self.assertLess(box()[1], a[1] - 10)                                  # braking: to the front = up
        self.assertEqual(card.union(hud.geo), hud.geo)                        # hidden: the overlay's own rect
        card.shown = True
        x, y, w, h = card.union(hud.geo)
        self.assertEqual((x, y, x + w, y + h), (hud.geo[0], card.geo[1], hud.geo[0] + hud.geo[2], hud.geo[1] + hud.geo[3]))
        card.shown = False
        card.win.destroy()
        hud.destroy()

    def test_the_mode_wires_it(self):
        clock = TA.Clock()
        rp = TA.rp_mode(None, None, clock, root=self.root, hud=True)
        self.assertIsNotNone(rp.card)
        rp.card.frame(clock.t)
        self.assertIsNone(rp.card.win)                                        # no job: no window at all
        cab = rp.core.cabin
        cab.offer = {"id": "gone", "t": clock.t}
        down = {0x11, ed.VK_CODES["F11"]}
        with mock.patch.object(ed, "_key_is_down", lambda vk: vk in down), mock.patch.object(cab, "take") as take:
            rp._keys()
            rp._keys()                                                        # held: once
        take.assert_called_once()
        rp.hud.destroy()



class ParkTest(unittest.TestCase):
    """The parking help: what it says on the way in, who gets in and out, the drawing and the sounds."""

    def test_from_far_to_on_board(self):
        core, _s, clock, job = ride()
        heard = []
        core.cabin.sound = heard.append
        core.accept(job["id"], clock.t)
        pose = lambda x, z=0.0, h=0.0: (x, z, h, 30.0)             # noqa: E731
        cab = core.cabin
        self.assertIsNone(cab.park(clock.t, pose(100)))            # 75 m before the circle
        v = cab.park(clock.t, pose(135))
        self.assertEqual((v["text"], v["ok"], round(v["left"])), ("Drive into the circle", False, 40))
        self.assertEqual((round(v["fwd"]), round(v["right"])), (65, 0))
        v = cab.park(clock.t, pose(180, -20))                      # z grows to the south = to the right going east
        self.assertEqual((round(v["fwd"]), round(v["right"])), (20, 20))
        v = cab.park(clock.t, pose(190, 0, math.pi))               # driven past it: behind me
        self.assertEqual((v["text"], round(v["fwd"])), ("Stop here", -10))
        self.assertIsNone(cab.park(clock.t, None))
        self.assertIsNone(cab.park(clock.t, (190, 0, None, 0)))
        d = Drive(core, clock)
        d.speed(12, 3)
        d.to(198)
        d.wait(1.5)
        v = cab.park(clock.t, pose(198))
        self.assertEqual(v["text"], "Hold still")
        self.assertTrue(0.2 < v["hold"] < 0.95, v["hold"])
        self.assertEqual(heard, [])
        while core.run.t_pick is None:
            d.step()
        name = cab.cust["name"]
        self.assertEqual(cab.park(clock.t, pose(198))["text"], f"{name} gets in")
        self.assertEqual(heard, ["door"])
        self.assertLess(cab.boarding(clock.t), 0.2)
        d.wait(5)
        self.assertEqual(cab.boarding(clock.t), 1.0)
        self.assertIsNone(cab.park(clock.t, pose(198)))            # the next stop is far away
        d.speed(16, 2)
        d.to(4199)
        d.wait(4)
        self.assertEqual(cab.park(clock.t, pose(4199))["text"], f"{name} gets out")
        self.assertEqual(heard, ["door", "door"])
        self.assertIsNone(core.job)

    def test_load_silence_and_the_switch(self):
        core, _s, clock, job = ride("delivery")
        core.cabin.sound = mock.Mock(side_effect=OSError)
        d = start(core, clock, job)
        while core.run.t_pick is None:
            d.step() if d.v or d.x > 150 else (d.speed(12, 3), d.to(198))
        self.assertEqual(core.cabin.park(clock.t, (198, 0, 0, 0))["text"], "Loaded")
        core.c["rp_passengers"] = False
        self.assertIsNone(core.cabin.park(clock.t, (198, 0, 0, 0)))
        played = []
        self.assertFalse(P.Sounds({"rp_voice": False}, played.append).play("door"))
        self.assertFalse(P.Sounds({"rp_voice": True, "rp_vol_app": 0}, played.append).play("door"))
        s = P.Sounds({"rp_voice": True}, played.append)
        for n in ("door", "load"):
            s._run(n, 100)
        self.assertTrue(all(b[:4] == b"RIFF" and 40000 < len(b) < 60000 for b in played) and len(played) == 2)

    def test_everything_fits(self):
        try:
            root = TA.tk_root()
        except Exception as e:
            self.skipTest(f"no Tk: {e}")
        I.load(IES.TABLE)
        if callable(getattr(I, "add", None)):
            I.add(P.ES)
        self.addCleanup(setattr, I, "LANG", "en")
        top = {"fwd": 40.0, "right": 30.0, "r": 25.0, "hold": 0.0, "ok": False, "left": 25.0, "text": "Drive into the circle"}
        views = [top, dict(top, fwd=-5, right=3, left=None, ok=True, text="Stop here"), dict(top, left=None, ok=True, hold=.6, text="Hold still")]
        views += [dict(top, fwd=None, right=None, left=None, ok=True, text=f"{c['name']} gets {w}") for c in C.CUSTOMERS.values()
                  for w in ("in", "out")]
        for screen in ((1280, 720), (1920, 1080)):
            for corner in ("top-left", "bottom-right"):
                core, _s, clock, job = ride()
                hud = A.RPHud(root, core, TA.cfg(rp_hud_corner=corner), ed, None, screen=screen)
                card = P.Card(hud, core.cabin, mock.Mock(), A.HUD_PAL)
                card.geo, card.shown = card.spot(P.CARD_H + P.OFFER_H), True
                park = P.Park(hud, core.cabin, mock.Mock(), A.HUD_PAL, card)
                for lang in ("en", "es"):
                    I.LANG = lang
                    I._CACHE.clear()
                    for v in views:
                        park.draw(v, clock.t)
                        x, y, w, h = park.geo
                        self.assertTrue(0 <= x and x + w <= screen[0] and 0 <= y and y + h <= screen[1], park.geo)
                        for o in (hud.geo, card.geo):              # over nothing of ours
                            self.assertFalse(y < o[1] + o[3] and o[1] < y + h, (park.geo, o))
                        shown = ""
                        for i in park.cv.find_withtag("s"):
                            if park.cv.type(i) == "text":
                                b = park.cv.bbox(i)
                                self.assertTrue(b[0] >= 0 and b[1] >= 0 and b[2] <= w + 1 and b[3] <= h + 1, (lang, screen, v, b))
                                shown += " " + park.cv.itemcget(i, "text")
                        self.assertIn(I.tr(v["text"]), shown, (lang, screen))
                        if lang == "es":
                            self.assertNotEqual(I.tr(v["text"]), v["text"])
                park.win.destroy()
                hud.destroy()

if __name__ == "__main__":
    unittest.main()
