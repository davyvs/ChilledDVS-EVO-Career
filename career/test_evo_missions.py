"""Tests of evo_missions.py (2026-12-22) and its hooks: off = the same bytes, less pay for the same route again, the job
missions, the clean record with its trusted jobs, one warned camera flash a day, the app's Jobs and Missions pages at
1280x720 (hidden Tk), the Spanish. Made-up drivers, no network, no live files. Run:  python run_test.py test_evo_missions
"""
import copy
import json
import re
import unittest

import evo_missions as MS
import test_evo_rp_career as T

ec, R, A, B = T.ec, T.R, T.A, T.B
ON = {"repeat": {"on": True}, "daily": {"on": True}, "clean": {"on": True}, "first_flash": True}


def cfg(row=ON, frm="2026-12-20", **over):
    c = T.rp_cfg(**over)
    if row is not None:
        c["missions"] = {"changes": [dict(copy.deepcopy(row), **{"from": frm})]}
    c["contracts"] = dict(c["contracts"], enabled=True, start="2026-12-01")
    return c


def docs(w, at=None):
    r = w.result(at)
    return json.dumps([ec.export_doc(r, w.c), ec.private_doc(r, w.c), ec.shop_doc_ext(w.c, r)], sort_keys=True, default=str)


def drive(w, sid, job, **kw):
    p = w.drive(job, **kw)
    return w.act(sid, "rp_job", p, dt=p["secs"] + 60)


def flash(w, sid, cam, speed=95, dt=700):
    return w.act(sid, "rp_fine", {"cam_id": cam, "kind": "fixed", "speed": speed, "limit": 50}, dt=dt)


def run(w, sid, aid, ms, dt=300):
    w.tick(dt)
    w.entries.append({"sig": f"run|x{len(w.entries)}", "type": "run", "ts": ec.now_ts(w.t), "kind": "TIMEATTACK",
                      "aid": aid, "sid": sid, "driver": T.NAMES[sid], "ms": ms})


class RulesTest(unittest.TestCase):
    def test_no_row_a_bad_row_or_a_later_row_is_nothing(self):
        self.assertIsNone(MS.at({}, "2027-01-01"))
        self.assertIsNone(MS.at({"missions": {"changes": []}}, "2027-01-01"))
        for bad in ("soon", None, 5, "2027-1-4"):
            self.assertIsNone(MS.at({"missions": {"changes": [dict(ON, **{"from": bad})]}}, "2027-02-01"))
        c = cfg(frm="2027-01-04")
        self.assertIsNone(MS.at(c, "2027-01-03"))
        self.assertTrue(MS.at(c, "2027-01-04")["clean"]["on"])

    def test_rows_add_up_and_stay_in_bounds(self):
        c = {"missions": {"changes": [
            {"from": "2027-02-01", "clean": {"per_km": 9999, "per_day": 99, "need": 0, "drops": [3, 1], "leg_km": [1, 99]}},
            {"from": "2027-01-04", "clean": {"on": True}, "repeat": {"on": True, "pct": [500, -3]},
             "daily": {"on": True, "jobs_money": 99999}}]}}
        r = MS.at(c, "2027-02-02")
        self.assertEqual((r["clean"]["on"], r["clean"]["per_km"], r["clean"]["per_day"], r["clean"]["need"]), (True, 130, 5, 1))
        self.assertEqual((r["clean"]["drops"], r["clean"]["leg_km"]), ([2, 3], [1.5, 5.0]))
        self.assertEqual((r["repeat"]["pct"], r["daily"]["jobs_money"]), ([100, 0], 500))

    def test_a_day_that_does_not_exist_or_an_odd_block_is_nothing(self):
        self.assertIsNone(MS.at({"missions": {"changes": [dict(ON, **{"from": "2026-13-45"})]}}, "2027-02-01"))
        r = MS.at({"missions": {"changes": [{"from": "2026-12-20", "clean": {"drops": [float("nan"), 3], "leg_km": [1, float("inf")]},
                                             "repeat": {"pct": [None, "x"]}}, 5, None]}}, "2027-02-01")
        self.assertEqual((r["clean"]["drops"], r["clean"]["leg_km"]), ([2, 3], [1.5, 5.0]))
        for odd in ("on", [1], None, {"changes": "x"}, {"changes": {"from": "2026-12-20"}}):
            w = T.Career(cfg=cfg(None))
            w.c["missions"] = odd
            self.assertIn(A, w.result()["people"], odd)

    def test_check_config_tells_when_the_guide_has_other_numbers(self):
        def checks(row):
            return [x for x in MS.config_rows({}, cfg(row)) if "evo-guide.html" in x]
        self.assertEqual(checks(ON), [])
        self.assertEqual(len(checks(dict(ON, clean={"on": True, "need": 20}, repeat={"on": True, "pct": [100, 50]}))), 2)

    def test_check_config_names_the_row(self):
        rows = ec._config_rows62({}, {}, cfg(None), cfg(), {})
        self.assertTrue([x for x in rows if "missions: new row from 2026-12-20" in x], rows)

    def test_the_engine_asks_for_the_module_only_once_it_started(self):
        self.assertNotIn("evo_missions", ec._required62(cfg(None), ec._epoch("2027-01-01 12:00:00")))
        self.assertNotIn("evo_missions", ec._required62(cfg(frm="2027-01-04"), ec._epoch("2027-01-03 12:00:00")))
        self.assertIn("evo_missions", ec._required62(cfg(frm="2027-01-04"), ec._epoch("2027-01-04 12:00:00")))


@unittest.skipUnless(T.HAVE_WORLD, "no world files")
class EngineTest(unittest.TestCase):
    def clean_up(self, w, sid, n=10, start=1):
        """n clean deliveries, over as many days as needed (at most 6 a day)."""
        done = 0
        while done < n:
            for job in w.jobs(sid, "delivery")[:6]:
                if done < n:
                    drive(w, sid, job)
                    done += 1
            if done < n:
                w.t = ec._epoch(ec.local_day(w.t + 86400) + " 08:00:00")

    def trusted(self, w, sid):
        shop = ec.shop_doc_ext(w.c, w.result())["roleplay"]
        return MS.trusted_jobs(R, w.world(), shop, ec.local_day(w.t), R.driver_key_for(ec.private_key(sid)))

    def test_off_or_a_later_row_gives_the_same_bytes(self):
        w = T.Career(cfg=cfg(None))
        for job in w.jobs(A, "delivery")[:2]:
            drive(w, A, job)
        flash(w, A, T.CAM0)
        for i in range(4):
            run(w, A, "1001", 99000 - i)
        base = docs(w)
        w.c["missions"] = {"changes": []}
        self.assertEqual(docs(w), base)
        w.c["missions"] = {"changes": [dict(ON, **{"from": "2027-06-01"})]}
        self.assertEqual(docs(w), base)

    def test_a_row_never_changes_the_days_before_it(self):
        w = T.Career(cfg=cfg(None), start="2026-12-19 14:00:00")
        w.c["finish"] = dict(w.c["finish"], money=400)
        for i in range(4):
            run(w, A, "1001", 99000 + i)
        flash(w, A, T.CAM0)
        before = w.money(A)
        w.c["missions"] = {"changes": [dict(ON, **{"from": "2026-12-20"})]}
        self.assertEqual(w.money(A), before)

    def test_the_same_route_again_pays_less_money_and_the_same_xp(self):
        got = []
        for row in (None, {"repeat": {"on": True}}):
            w = T.Career(cfg=cfg(row))
            w.c["contracts"]["enabled"] = False
            w.c["finish"] = dict(w.c["finish"], money=400, xp=10)
            for i in range(6):                              # the first finish of the day was the career's start
                run(w, A, "1001", 200000 + i)
            p = w.result()["people"][A]
            got.append((p["money"], p["xp"], [h["what"] for h in p["history"]]))
        (m0, x0, _), (m1, x1, what) = got
        self.assertEqual((m0 - m1, x0), (600, x1))          # 5 x 400 -> 400+400+300+200+100
        self.assertIn("finish (75% pay: 3rd time here today)", what)
        self.assertIn("finish (25% pay: 5th time here today)", what)

    def test_the_repeat_count_starts_again_on_another_route_and_day(self):
        w = T.Career(cfg=cfg({"repeat": {"on": True}}))
        w.c["contracts"]["enabled"] = False
        w.c["finish"] = dict(w.c["finish"], money=400)
        for i in range(3):
            run(w, A, "1001", 200000 + i)
        m = w.money(A)
        run(w, A, "1002", 200000)
        self.assertGreaterEqual(w.money(A) - m, 400)
        w.t = ec._epoch("2026-12-21 10:00:00")
        m = w.money(A)
        run(w, A, "1001", 210000)
        self.assertEqual(w.money(A) - m, 400)

    def test_the_missions_are_the_same_for_everyone_and_need_nobody_else(self):
        w = T.Career(cfg=cfg())
        types = set()
        for d in range(1, 13):                  # day 0 knows no route yet (contracts use the days before)
            r = w.result(w.t + d * 86400)
            items = ec.contracts_private(r, A)["items"]
            self.assertEqual([i["title"] for i in items], [i["title"] for i in ec.contracts_private(r, B)["items"]])
            types |= {i["type"] for i in items}
            self.assertEqual(items[0]["type"], "finish_route")
            self.assertEqual(sum(i["type"] in MS.TYPES for i in items), 1)
            self.assertLessEqual(sum(i["money"] for i in items), 1150)
        self.assertTrue(set(MS.TYPES) <= types, types)
        self.assertFalse(types & {"race_win", "drag_win"})
        off = T.Career(cfg=cfg(jobs={"enabled": False}))
        self.assertFalse({i["type"] for i in ec.contracts_private(off.result(), A)["items"]} & set(MS.TYPES))

    def test_a_job_mission_counts_up_and_pays_once(self):
        for want, need in (("jobs_day", 3), ("jobs_clean", 2)):
            w = T.Career(cfg=cfg())
            for _ in range(30):
                item = [i for i in ec.contracts_private(w.result(), A)["items"] if i["type"] in MS.TYPES][0]
                if item["type"] == want:
                    break
                w.tick(86400)
            self.assertEqual((item["type"], item["goal"], item["progress"]), (want, need, 0))
            for n, job in enumerate(w.jobs(A, "delivery")[:4], 1):
                drive(w, A, job)
                item = [i for i in ec.contracts_private(w.result(), A)["items"] if i["type"] == want][0]
                self.assertEqual((item["progress"], item["done"]), (min(n, need), n >= need))
            hist = [h for h in w.result()["people"][A]["history"] if h["what"].endswith(item["title"])]
            self.assertEqual(len(hist), 1, hist)

    def test_the_record_goes_up_and_a_fine_takes_three_off(self):
        w = T.Career(cfg=cfg())
        self.clean_up(w, A, 5)
        self.assertEqual((w.rp(A)["clean"]["n"], w.rp(A)["clean"]["open"]), (5, False))
        flash(w, A, T.CAM0)                                 # the day's warning costs nothing
        self.assertEqual(w.rp(A)["clean"]["n"], 5)
        flash(w, A, T.CAM1)
        self.assertEqual(w.rp(A)["clean"]["n"], 2)
        flash(w, A, T.CAM2)
        self.assertEqual(w.rp(A)["clean"]["n"], 0)
        self.assertEqual(w.rp(B)["clean"]["n"], 0)

    def test_a_job_with_a_fine_in_it_is_no_clean_job(self):
        w = T.Career(cfg=cfg(dict(ON, first_flash=False)))
        job = w.jobs(A, "delivery")[0]
        p = w.drive(job)
        flash(w, A, T.CAM0, dt=60)
        w.act(A, "rp_job", p, dt=30)
        self.assertEqual(w.rp(A)["clean"]["total"], 0)

    def test_trusted_jobs_are_locked_then_paid_three_a_day_then_locked_again(self):
        w = T.Career(cfg=cfg())
        jobs = self.trusted(w, A)
        self.assertEqual(len(jobs), 3)
        self.assertFalse({j["id"] for j in jobs} & {j["id"] for j in w.jobs(A)})
        p = w.drive(jobs[0])
        self.assertIn("trusted jobs are locked: 10 more jobs without a speeding fine open them", w.refused(A, "rp_job", p, dt=p["secs"] + 60))
        self.clean_up(w, A, 10)
        self.assertTrue(w.rp(A)["clean"]["open"])
        w.t = ec._epoch(ec.local_day(w.t + 86400) + " 08:00:00")
        jobs = self.trusted(w, A)
        rules = MS.trusted_rules(R, w.c, ec.local_day(w.t), MS.trusted_block(MS.at(w.c, ec.local_day(w.t))))
        for j in jobs:
            p, m = w.drive(j), w.money(A)
            msg = w.act(A, "rp_job", p, dt=p["secs"] + 60)
            e = w.entries[-1]
            want = R.pay_breakdown(j, {"status": "done", "secs": p["secs"], "km": p["km"], "stars": None, "chain": e["chain"],
                                       "convoy_finishers": 1}, rules)["total"]
            self.assertEqual((e["trusted"], e["pay"]), (True, want))
            self.assertIn("€", msg)
            self.assertGreaterEqual(w.money(A) - m, want)
        self.assertEqual(w.rp(A)["clean"]["trusted_today"], 3)
        self.assertIn("you already did that job", w.refused(A, "rp_job", w.drive(jobs[0])))
        flash(w, A, T.CAM0)
        flash(w, A, T.CAM1)
        self.assertFalse(w.rp(A)["clean"]["open"])
        w.t = ec._epoch(ec.local_day(w.t + 86400) + " 08:00:00")
        p = w.drive(self.trusted(w, A)[0])
        self.assertIn("trusted jobs are locked: 3 more", w.refused(A, "rp_job", p, dt=p["secs"] + 60))

    def test_the_daily_limit_of_trusted_jobs_is_the_engines_own(self):
        w = T.Career(cfg=cfg())
        self.clean_up(w, A, 10)
        w.t = ec._epoch(ec.local_day(w.t + 86400) + " 08:00:00")
        jobs = self.trusted(w, A)
        for j in jobs[:2]:
            drive(w, A, j)
        w.c["missions"]["changes"].append({"from": ec.local_day(w.t), "clean": {"per_day": 2}})
        again = [j for j in self.trusted(w, A) if j["id"] not in {x["id"] for x in jobs[:2]}] or jobs[2:]
        p = w.drive(again[0])
        self.assertRegex(w.refused(A, "rp_job", p, dt=p["secs"] + 60), "no more trusted jobs today|not on your board")

    def test_yesterdays_trusted_job_after_midnight_takes_none_of_todays_three(self):
        w = T.Career(cfg=cfg())
        self.clean_up(w, A, 10)
        day = ec.local_day(w.t + 86400)
        w.t = ec._epoch(day + " 22:00:00")
        old = self.trusted(w, A)[0]
        p = w.drive(old)
        w.t = ec._epoch(ec.local_day(w.t + 86400) + " 00:01:00") - 60
        w.act(A, "rp_job", p, dt=60)
        self.assertEqual(w.rp(A)["clean"]["trusted_today"], 0)
        w.t = ec._epoch(ec.local_day(w.t) + " 08:00:00")
        for j in self.trusted(w, A):
            drive(w, A, j)
        self.assertEqual(w.rp(A)["clean"]["trusted_today"], 3)

    def test_the_refusal_always_says_why(self):
        for n in (0, 9, 10):
            t = MS.refuse_text(MS.app_card({"clean": {"n": n, "need": 10, "minus": 3}}))
            self.assertRegex(t, r"^trusted jobs (are locked: .*open(s)? them|were still locked when you started this one)$")

    def test_no_race_or_drag_mission_even_before_any_route_is_known(self):
        c = cfg()
        got = {k["type"] for d in range(20, 30) for k in ec.day_contracts(f"2026-12-{d}", {}, {}, c)}
        self.assertTrue(got)
        self.assertLessEqual(got, set(MS.TYPES))

    def test_with_police2_warnings_on_too_it_is_one_a_day_not_two(self):
        w = T.Career(cfg=cfg())
        w.c["police2"] = {"changes": [{"from": "2026-12-01", "warning": True}]}
        self.assertIn("Warning", flash(w, A, T.CAM0))
        m = w.money(A)
        self.assertNotIn("Warning", flash(w, A, T.CAM1))
        self.assertLess(w.money(A), m)
        f = w.rp(A)["fines"]
        self.assertEqual((f["warned"], f["count"], f["recent"][-1]["voided"]), (1, 1, "warning"))

    def test_another_drivers_trusted_job_is_refused(self):
        w = T.Career(cfg=cfg())
        self.clean_up(w, A, 10)
        mine = {j["id"] for j in self.trusted(w, A)}
        other = [j for j in self.trusted(w, B) if j["id"] not in mine]
        self.assertTrue(other)
        p = w.drive(other[0])
        self.assertIn("not on your board", w.refused(A, "rp_job", p, dt=p["secs"] + 60))

    def test_a_job_claimed_as_trusted_by_the_app_pays_the_normal_price(self):
        w = T.Career(cfg=cfg())
        job = w.jobs(A, "delivery")[0]
        p = dict(w.drive(job), trusted=True)
        w.act(A, "rp_job", p, dt=p["secs"] + 60)
        self.assertNotIn("trusted", w.entries[-1])

    def test_one_warned_flash_a_day(self):
        w = T.Career(cfg=cfg())
        m = w.money(A)
        self.assertIn("Warning, no fine (first flash today).", flash(w, A, T.CAM0))
        f = w.rp(A)["fines"]
        self.assertEqual((w.money(A), f["warned"]), (m, 1))
        self.assertNotIn("Warning", flash(w, A, T.CAM1))
        self.assertLess(w.money(A), m)
        m = w.money(A)
        w.t = ec._epoch("2026-12-21 10:00:00")
        self.assertIn("Warning", flash(w, A, T.CAM0))
        self.assertEqual((w.money(A), w.rp(A)["fines"]["warned"]), (m, 2))

    def test_the_public_board_names_the_switches(self):
        w = T.Career(cfg=cfg())
        self.assertEqual(ec.export_doc(w.result(), w.c)["missions"],
                         {"repeat": [100, 100, 75, 50, 25], "daily": True, "clean": {"need": 10, "minus": 3, "per_day": 3},
                          "first_flash": True})
        w.c["missions"]["changes"].append({"from": "2026-12-20", "repeat": {"on": False}, "daily": {"on": False},
                                           "clean": {"on": False}, "first_flash": False})
        self.assertNotIn("missions", ec.export_doc(w.result(), w.c))
        self.assertNotIn("trusted", ec.shop_doc_ext(w.c, w.result())["roleplay"])


_F = []


def setUpModule():
    import test_evo_rp_app as APP
    _F.append(APP)


class AppTest(unittest.TestCase):
    def setUp(self):
        APP = _F[0]
        try:
            self.root = APP.tk_root()
        except Exception as e:                      # noqa: BLE001
            raise unittest.SkipTest(f"no Tk: {e}")
        ed = self.ed = APP.ed
        saved = (dict(ed.MENU_SCREENS), dict(ed.MENU_ART))

        def back():
            for d, s in zip((ed.MENU_SCREENS, ed.MENU_ART), saved):
                d.clear()
                d.update(s)
        self.addCleanup(back)
        self.clock = APP.Clock()
        self.mode, mnet = APP.demo_menu(self.root, self.clock)
        self.mode.ui = ed.MenuUI(self.mode, self.root, screen=(1280, 720))
        self.mode.ui._build()
        rp = APP.rp_mode(self.mode, mnet, self.clock)
        rp.tick(self.clock.t)
        self.core = rp.core
        self.core.rules["trusted"] = MS.trusted_block(MS.at(cfg(), "2026-12-20"))
        self.core.board = R.make_jobs(self.core.world, self.core.rules, self.core.day, "", routes=False)
        self.core.board += MS.trusted_jobs(R, self.core.world, self.core.rules, self.core.day, "", routes=False)

    def record(self, n):
        self.core.mine = dict(self.core.mine or {}, clean={"n": n, "need": 10, "minus": 3, "open": n >= 10})

    def texts(self, screen, key, tab):
        self.mode.go(screen)
        self.mode.nav.tab[key] = tab
        self.mode.ui.render()
        cv = self.mode.ui.cv
        out = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
        self.assertFalse([t for t in out if "could not be drawn" in t])
        return out

    def test_the_jobs_page_locked_and_open(self):
        self.record(7)
        t = " | ".join(self.texts("rp_jobs", "rp_jobs", "trusted")).lower()
        self.assertIn("3 more jobs without a speeding fine open these", t)
        self.assertIn("clean record 7/10 \u00b7 a fine takes 3 off", t)
        self.assertIn("locked", t)
        self.assertNotIn("| accept", t)
        job = [j for j in self.core.board if j.get("trusted")][0]
        self.core.accept(job["id"], self.clock.t)
        self.assertIsNone(self.core.run)
        self.record(10)
        t = " | ".join(self.texts("rp_jobs", "rp_jobs", "trusted")).lower()
        self.assertNotIn("locked", t)
        self.assertIn("accept", t)
        self.core.accept(job["id"], self.clock.t)
        self.assertIsNotNone(self.core.run)
        self.assertGreater(self.core.pay_estimate(job), R.pay_for(job, {"status": "done"}, self.core.rules))

    def test_an_old_career_answer_shows_no_trusted_tab(self):
        self.core.mine = {}
        self.assertNotIn("trusted", " ".join(self.texts("rp_jobs", "rp_jobs", "trusted")).lower().split())

    def test_the_missions_page_fits_720p(self):
        ui, seen = self.mode.ui, []
        d = {"contracts": {"left": 7300, "items": [
            {"title": "Finish the Route of the Day: Wimbach-Adenau", "money": 250, "xp": 10, "goal": 1, "progress": 1, "done": True},
            {"title": "Do 2 jobs without a speeding fine", "money": 400, "xp": 15, "goal": 2, "progress": 1, "done": False},
            {"title": "Finish 3 different routes", "money": 500, "xp": 20, "goal": 3, "progress": None, "done": False}]},
            "weekly": {"items": [{"title": "Finish 10 deliveries", "money": 1000, "goal": 10, "progress": 4, "done": False},
                                 {"title": "Finish 8 different routes", "money": 1000, "goal": 8, "progress": 8, "done": True}]}}
        tg = {"title": "Drive 400 clean routes", "total": 212, "target": 400, "mine": 2, "min": 3, "paid": False}
        for together, cd in ((tg, {"n": 7, "need": 10, "minus": 3, "open": False}), (dict(tg, mine=3), {}), (None, {})):
            self.mode.ui.render()
            cv = ui.cv
            cv.delete("all")
            MS.draw(ui, d, together, cd, ui.CX, ui.CY + 56, ui.CW, lambda n: f"\u20ac{n:,}")
            S = ui.S
            for i in cv.find_all():
                b = cv.bbox(i)
                if not b:
                    continue
                txt = cv.itemcget(i, "text") if cv.type(i) == "text" else ""
                self.assertTrue(b[0] >= (ui.CX - 4) * S and b[2] <= (ui.CX + ui.CW + 4) * S and b[3] <= (ui.CY + 622) * S, (txt, b))
                seen.append(txt)
            boxes = [(cv.bbox(i), cv.itemcget(i, "text")) for i in cv.find_all() if cv.type(i) == "text" and cv.itemcget(i, "text")]
            for n, (a, ta) in enumerate(boxes):
                for b, tb in boxes[n + 1:]:
                    self.assertFalse(min(a[2], b[2]) - max(a[0], b[0]) > 2 and min(a[3], b[3]) - max(a[1], b[1]) > 5, (ta, tb, a, b))
        self.assertIn("212/400", seen)
        self.assertIn("1/2", seen)

    def test_an_empty_answer_draws(self):
        ui = self.mode.ui
        self.mode.ui.render()
        MS.draw(ui, {}, None, {}, ui.CX, ui.CY + 56, ui.CW, str)


class SpanishTest(unittest.TestCase):
    def test_every_text_of_the_module_has_spanish(self):
        cards = [{}] + [MS.app_card({"clean": {"n": n, "need": 10, "minus": 3}}) for n in (3, 9, 10)]
        texts = {MS.lock_text(c) for c in cards} | {MS.lock_text(c).replace("these", "trusted jobs") for c in cards} | \
                {MS.record_text(c) for c in cards} | {MS.finish_text(75, 3)} | \
                {MS.finish_text(50, 4) + x for x in (" + personal best", " + route record", " + personal best + route record")} | \
                {MS.refuse_text(c) for c in cards[1:]} | {"no more trusted jobs today: new ones tomorrow"}
        c = MS.daily_rules(MS.at(cfg(), "2026-12-20"), {"types": {}}, True)
        texts |= {c["types"][t]["name"].replace("{count}", "3") for t in MS.TYPES}
        rx = [re.compile(re.sub(r"\\\{\d\\\}", "(.+)", re.escape(k)) + r"\Z") for k in MS.ES]
        for t in texts - {""}:
            self.assertTrue(any(r.match(t) for r in rx), t)

    def test_placeholders_match_and_the_hook_is_guarded(self):
        for en, es in MS.ES.items():
            self.assertEqual(sorted(re.findall(r"\{\d\}", en)), sorted(re.findall(r"\{\d\}", es)), en)
        MS.register_es(object())
        got = []
        MS.register_es(type("I", (), {"add": staticmethod(got.append)}))
        self.assertEqual(got, [MS.ES])

    def test_the_pages_carry_their_spanish(self):
        with open("i18n/web/out_missions.json", encoding="utf-8") as f:
            es = json.load(f)
        me, guide = (open(p, encoding="utf-8").read() for p in ("evo-me.html", "evo-guide.html"))
        for v in es.values():
            self.assertTrue(v in me or v in guide, v)


if __name__ == "__main__":
    unittest.main()
