"""EVO Roleplay 6.0 in the career engine (design section 5, 2026-12-20): the rp_* ledger kinds through check_action and
the fold (rp_job, rp_fine, rp_fuel, rp_course, rp_bust, rp_cells, rp_cars), money decided by the engine from
evo_rp + the world file (never from the app's claims), plausibility, daily caps, no double pay, debt, licence, wanted,
convoy and chain bonuses, the exports (private block, public card, explorers + jobs boards, rp_seen_outside home only),
the "pk:" app path through evo_actions.apply_once in temp files, the lazy world load, and the proof that with roleplay
OFF every export is byte-identical to the 5.2 engine (stage/baseline) on temp copies of the stage journal + ledger.
Roleplay ON runs with the PROPOSED numbers (PROPOSED_ROLEPLAY.json) on the real eifel_world.json next to this file.
Steam IDs below are made up. Run: python -B test_evo_rp_career.py [-v]"""
import copy
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))

def _cams50():
    """Three 50 km/h cameras of the real world file (fix_cameras.py 2026-12-20 moved and renamed some: no fixed ids)."""
    with open(os.path.join(HERE, "eifel_world.json"), encoding="utf-8") as f:
        ids = [c["id"] for c in json.load(f)["cameras"] if c.get("limit") == 50]
    return ids[0], ids[1], ids[2]


CAM0, CAM1, CAM2 = _cams50()
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ec = _load("evo_career_rp", os.path.join(HERE, "evo_career.py"))
ea = _load("evo_actions_rp", os.path.join(HERE, "evo_actions.py"))
import evo_rp as R  # noqa: E402

BASELINE = os.path.join(HERE, "baseline", "evo_career.py")
WORLD = os.path.join(HERE, "eifel_world.json")
A, B, C, D = ("7656119" + str(8100000000 + i) for i in range(1, 5))
NAMES = {A: "Anna", B: "Bert", C: "Cleo", D: "Dirk"}
STEAM = re.compile(r"7656119\d{10}")
with open(os.path.join(HERE, "PROPOSED_ROLEPLAY.json"), encoding="utf-8") as _f:
    PROPOSED = json.load(_f)["roleplay"]
HAVE_WORLD = os.path.exists(WORLD) and os.path.exists(os.path.join(HERE, "eifel_cells.json"))


def _deep(base, over):
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep(base[k], v)
        else:
            base[k] = v
    return base


def rp_cfg(**over):
    """The career config with the PROPOSED roleplay block (every part on), `over` merged into the block."""
    return ec.merged_config({"roleplay": _deep(copy.deepcopy(PROPOSED), over)})


class Career:
    """A career built through check_action the way the relay builds it. Everybody starts with one finished route
    paying `money` (20 XP), so prices are affordable and sums are easy."""

    def __init__(self, cfg=None, start="2026-12-20 14:00:00", money=20000):
        self.c = cfg or rp_cfg()
        self.c["new_route"] = dict(self.c["new_route"], money=money)
        for k in ("finish", "personal_best", "route_record"):
            self.c[k] = dict(self.c[k], money=0)
        self.entries, self.t = [], ec._epoch(start)
        for n, (sid, name) in enumerate(NAMES.items(), 1):
            self.entries.append({"sig": f"run|{n}", "type": "run", "ts": ec.now_ts(self.t), "kind": "TIMEATTACK",
                                 "aid": str(1000 + n), "sid": sid, "driver": name, "ms": 100000 + n})
        self.tick()

    def tick(self, s=60):
        self.t += s

    def result(self, at=None):
        return ec.compute(self.entries, self.c, now=at or self.t)

    def act(self, sid, action, params, dt=60):
        self.tick(dt)
        entry, msg = ec.check_action(self.result(), self.c, sid, action, params, now=self.t)
        self.entries.append(entry)
        return msg

    def refused(self, sid, action, params, dt=60):
        self.tick(dt)
        with self.assertion_ctx(ValueError) as cm:
            ec.check_action(self.result(), self.c, sid, action, params, now=self.t)
        return str(cm.exception)

    def money(self, sid, at=None):
        return self.result(at)["people"][sid]["money"]

    def rp(self, sid, at=None):
        r = self.result(at)
        return ec.private_doc(r, self.c)["players"][ec.private_key(sid)]["roleplay"]

    def board(self, at=None):
        return ec.export_doc(self.result(at), self.c)

    def world(self):
        return ec.rp_world(self.c)

    def jobs(self, sid, kind=None, at=None):
        day = ec.local_day(at or self.t)
        out = R.make_jobs(self.world(), self.c, day, R.driver_key_for(ec.private_key(sid)))
        return [j for j in out if kind is None or j["kind"] == kind]

    @staticmethod
    def drive(job, frac=0.5, stars=None, km=1.05, events=0):
        """The rp_job payload of a plausible drive of `job` (frac of its time limit, km x route km)."""
        return {"job_id": job["id"], "secs": max(1, int(job["time_limit_s"] * frac)), "km": round(job["route_km"] * km, 2),
                "stars": stars, "events": events}


class _Raises:
    """Tiny assertRaises stand-in usable outside a TestCase."""

    def __init__(self, exc):
        self.exc, self.exception = exc, None

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            raise AssertionError(f"{self.exc.__name__} not raised")
        if not issubclass(et, self.exc):
            return False
        self.exception = ev
        return True


Career.assertion_ctx = staticmethod(_Raises)


def expected_pay(c, job, secs, km, stars=None, chain=0, convoy=1):
    return R.pay_breakdown(job, {"status": "done", "secs": secs, "km": km, "stars": stars, "chain": chain,
                                 "convoy_finishers": convoy}, c)


# ------------------------------------------------------------------------------------------------ OFF
class OffTest(unittest.TestCase):
    def test_defaults_are_off_and_every_kind_is_refused(self):
        self.assertIs(ec.DEFAULTS["roleplay"]["enabled"], False)
        for part in ("jobs", "cameras", "licence", "fuel", "police", "map"):
            self.assertIs(ec.DEFAULTS["roleplay"][part]["enabled"], False, part)
        self.assertIs(ec.DEFAULTS["roleplay"]["cameras"]["average"]["enabled"], False)
        c = ec.merged_config({})
        self.assertFalse(ec.rp_on(c))
        w = Career(cfg=c)
        r = w.result()
        for kind in ec.RP_KINDS:
            if kind == "rp_tp":         # 6.1 (2026-12-20): teleports only name routes, taken with roleplay off too
                with self.assertRaisesRegex(ValueError, "no teleports"):
                    ec.check_action(r, c, A, kind, {}, now=w.t)
                continue
            with self.assertRaisesRegex(ValueError, "roleplay is not open yet"):
                ec.check_action(r, c, A, kind, {}, now=w.t)
        doc, priv = ec.export_doc(r, c), ec.private_doc(r, c)
        for k in ("roleplay", "explorers", "jobs"):
            self.assertNotIn(k, doc)
        self.assertFalse([d for d in doc["drivers"] if "roleplay" in d])
        self.assertFalse([p for p in priv["players"].values() if "roleplay" in p])

    def test_main_switch_off_keeps_parts_off(self):
        c = rp_cfg(enabled=False)
        self.assertFalse(ec.rp_on(c))
        self.assertFalse(ec.rp_on(c, "jobs"))
        w = Career(cfg=c)
        with self.assertRaisesRegex(ValueError, "roleplay is not open yet"):
            ec.check_action(w.result(), c, A, "rp_fuel", {"litres": 10}, now=w.t)

    def test_a_part_off_refuses_only_that_part(self):
        if not HAVE_WORLD:
            self.skipTest("no world file")
        w = Career(cfg=rp_cfg(jobs={"enabled": False}, fuel={"enabled": False}))
        self.assertIn("jobs are not open yet", w.refused(A, "rp_job", {"job_id": "rp1-20261220-D01-0000"}))
        self.assertIn("fuel is not on", w.refused(A, "rp_fuel", {"litres": 10}))
        self.assertIn("1 new map cell", w.act(A, "rp_cells", {"cells": [sorted(ec.rp_counted(w.c))[0]]}))

    @unittest.skipUnless(os.path.exists(BASELINE), "no baseline engine copy")
    def test_off_exports_byte_identical_to_the_52_engine_on_the_stage_data(self):
        """recompute() of the 5.2 engine (stage/baseline) and of this one on temp copies of the stage journal, ledger
        and config: career_board.json and evo_private.json byte for byte, on three dates, with the stage config, with
        every other feature switched on, and with an explicit roleplay block that is off. Nothing of roleplay runs:
        evo_rp is never imported and no rp_seen_outside.json appears."""
        src = [os.path.join(HERE, f) for f in ("career_journal.jsonl", "career_ledger.jsonl", "career_config.json")]
        if not all(os.path.exists(f) for f in src):
            self.skipTest("no stage career files")
        with open(src[2], encoding="utf-8") as f:
            user = json.load(f)
        every = json.loads(json.dumps(user))
        for k in ("contracts", "achievements", "medals", "chapters", "weekly", "sponsors", "club", "crews", "backs"):
            every[k] = dict(every.get(k) or {}, enabled=True)
        off_block = dict(user, roleplay=dict(PROPOSED, enabled=False))
        real = time.strftime
        fixed = lambda fmt, *a: real(fmt, *a) if a else "2026-12-20T12:00:00"   # noqa: E731 - only "updated"
        outs = {}
        with patch.object(time, "strftime", fixed):
            for tag in ("base", "new"):
                m = _load(f"evo_career_ident_{tag}", BASELINE if tag == "base" else os.path.join(HERE, "evo_career.py"))
                for ui, u in enumerate((user, every, off_block)):
                    d = tempfile.mkdtemp(prefix="rp_ident_")
                    try:
                        for f in src[:2]:
                            shutil.copy2(f, os.path.join(d, os.path.basename(f)))
                        with open(os.path.join(d, "career_config.json"), "w", encoding="utf-8") as f:
                            json.dump(u, f)
                        m.JOURNAL, m.LEDGER, m.CONFIG = (os.path.join(d, os.path.basename(f)) for f in src)
                        m.EXPORT, m.PRIVATE = os.path.join(d, "career_board.json"), os.path.join(d, "evo_private.json")
                        m.LOCK = os.path.join(d, "career.lock")
                        if hasattr(m, "RP_SEEN"):
                            m.RP_SEEN = os.path.join(d, "rp_seen_outside.json")
                            m.RP_SPOTS = os.path.join(d, "rp_refuel_spots.json")
                        for day in ("2026-12-18 12:00:00", "2026-12-20 12:00:00", "2026-12-24 12:00:00"):
                            m.recompute(None, "Nords", now=m._epoch(day))
                            with open(m.EXPORT, "rb") as f1, open(m.PRIVATE, "rb") as f2:
                                outs[(tag, ui, day)] = (f1.read(), f2.read())
                            os.remove(m.EXPORT)
                            os.remove(m.PRIVATE)
                        self.assertFalse(os.path.exists(os.path.join(d, "rp_seen_outside.json")))
                        self.assertFalse(os.path.exists(os.path.join(d, "rp_refuel_spots.json")))
                    finally:
                        shutil.rmtree(d, ignore_errors=True)
                if tag == "new":
                    self.assertEqual(m._RP_MODS, {}, "evo_rp / evo_world must not be imported while roleplay is off")
        n = 0
        def offers_apart(raw):
            """6.1 (2026-12-20): the sponsor offers now say why not ("Opens Monday 21 Dec", "From rank Local: 230/300
            XP") and "ok" follows check_action: those two fields apart, evo_private.json stays byte for byte."""
            doc, said = json.loads(raw), []
            for pk in sorted(doc.get("players") or {}):
                for o in ((doc["players"][pk].get("sponsorship") or {}).get("offers") or []):
                    said.append((o.pop("ok", None), o.pop("why", None)))
            return json.dumps(doc, ensure_ascii=False, separators=(",", ":")), said
        for (tag, ui, day), (board, private) in outs.items():
            if tag != "new":
                continue
            base = outs[("base", ui, day)]
            self.assertEqual(board, base[0], f"career_board.json differs (config {ui}, {day})")
            new_doc, new_said = offers_apart(private)
            old_doc, old_said = offers_apart(base[1])
            self.assertEqual(new_doc, old_doc, f"evo_private.json differs (config {ui}, {day})")
            self.assertEqual(len(new_said), len(old_said))
            for (ok, why), (ok0, why0) in zip(new_said, old_said):
                if day < "2026-12-21":                          # the stage config opens sponsors on Monday 21 Dec
                    self.assertEqual((ok, why), (False, "Opens Monday 21 Dec"))
                else:
                    self.assertEqual(bool(ok), bool(ok0))       # only the words changed
            n += 1
        self.assertEqual(n, 9)

    @unittest.skipUnless(os.path.exists(BASELINE), "no baseline engine copy")
    def test_the_52_engine_ignores_rp_entries(self):
        """A rollback to 5.2 with rp_* lines in the ledger: the old fold skips them (no crash, nothing counted as
        skipped, wallets as if they were not there)."""
        if not HAVE_WORLD:
            self.skipTest("no world file")
        pre = _load("evo_career_pre_rp", BASELINE)
        w = Career()
        w.act(A, "rp_fuel", {"litres": 40, "at_station": True})
        w.act(A, "rp_cars", {"cars": ["Toyota Supra MKIV"]})
        c_old = pre.merged_config({k: w.c[k] for k in ("new_route", "finish", "personal_best", "route_record")})
        r = pre.compute(w.entries, c_old, now=w.t)
        self.assertEqual(r["skipped"], 0)
        self.assertEqual(r["people"][A]["money"], 20000)
        self.assertEqual(w.money(A), 20000 - 76)                 # 40 L x 1.89 = 75.6 -> 76


# ------------------------------------------------------------------------------------------------ jobs
@unittest.skipUnless(HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class JobTest(unittest.TestCase):
    def test_delivery_paid_by_the_engine_once(self):
        w = Career()
        job = w.jobs(A, "delivery")[0]
        p = w.drive(job, frac=0.5, km=1.1)
        bd = expected_pay(w.c, job, p["secs"], p["km"])
        self.assertGreater(bd["time_bonus"], 0)                 # half the time limit: under 70 %
        msg = w.act(A, "rp_job", p)
        self.assertIn(f"{job['title']}: €{bd['total']:,}", msg)
        self.assertEqual(w.money(A), 20000 + bd["total"])
        e = w.entries[-1]
        self.assertEqual((e["type"], e["pay"], e["base"], e["kind"], e["route_km"]),
                         ("rp_job", bd["total"], bd["base"], "delivery", job["route_km"]))
        r = w.result()
        self.assertIn(f"{job['title']}: done (time bonus €{bd['time_bonus']:,})", [h["what"] for h in r["people"][A]["history"]])
        self.assertIn("you already did that job", w.refused(A, "rp_job", p))
        # the fold pays a job id once even if a second entry slipped in
        w.entries.append(dict(e, sig=e["sig"] + "x", ts=ec.now_ts(w.t + 5), t=w.t + 5))
        self.assertEqual(w.money(A), 20000 + bd["total"])
        rp = w.rp(A)
        self.assertEqual((rp["jobs"]["today"], rp["jobs"]["total"], rp["jobs"]["earned"]), (1, 1, bd["total"]))
        self.assertEqual(rp["jobs"]["earned_today"], bd["total"])                  # the phone's "Earned today"
        self.assertIn(job["id"], rp["jobs"]["done"])

    def test_client_claims_never_decide_money(self):
        """Extra keys (pay, base_pay, money) in the app's payload change nothing: the amount comes from the job id."""
        w = Career()
        job = w.jobs(A, "delivery")[1]
        p = dict(w.drive(job), pay=999999, base_pay=999999, money=999999, route_km=500)
        w.act(A, "rp_job", p)
        self.assertEqual(w.entries[-1]["pay"], expected_pay(w.c, job, p["secs"], p["km"])["total"])

    def test_plausibility_and_board_checks(self):
        w = Career()
        job = w.jobs(A, "delivery")[2]
        fast = w.drive(job, frac=0.01)
        self.assertRegex(w.refused(A, "rp_job", dict(fast, secs=max(1, int(job["route_km"] / 200 * 3600)))),
                         "job not paid: average .* km/h is not possible")
        self.assertIn("job not paid: over the time limit", w.refused(A, "rp_job", w.drive(job, frac=1.5)))
        self.assertIn("job not paid: the route was not driven", w.refused(A, "rp_job", w.drive(job, km=0.3)))
        self.assertIn("job not paid: stars are for taxi jobs", w.refused(A, "rp_job", w.drive(job, stars=4)))
        self.assertIn("that job is not valid", w.refused(A, "rp_job", {"job_id": "nonsense", "secs": 100, "km": 1}))
        other = w.jobs(B, "delivery")[0]                        # Bert's board, not Anna's
        mine = {j["id"] for j in w.jobs(A)}
        if other["id"] not in mine:
            self.assertIn("that job is not on your board", w.refused(A, "rp_job", w.drive(other)))
        old = R.make_jobs(w.world(), w.c, "2026-12-17", R.driver_key_for(ec.private_key(A)), routes=False)[0]
        self.assertIn("that job is from another day", w.refused(A, "rp_job", w.drive(old)))
        tamper = job["id"][:-4] + ("0000" if not job["id"].endswith("0000") else "1111")
        self.assertIn("that job is not on your board", w.refused(A, "rp_job", dict(w.drive(job), job_id=tamper)))

    def test_yesterdays_job_is_accepted_after_midnight(self):
        w = Career(start="2026-12-20 23:40:00")
        job = w.jobs(A, "delivery")[0]                         # a 2026-12-20 job
        w.tick(1800)                                           # now 2026-12-21 00:1x
        w.act(A, "rp_job", w.drive(job))
        self.assertGreater(w.entries[-1]["pay"], 0)
        self.assertEqual(w.entries[-1]["day"], "2026-12-20")
        # 2026-12-20 (6.1, review F6): paid after midnight = today's money on the phone too, like the job count (it
        # summed by the job's board day: 0 today, and yesterday's total grew after the day was over)
        rp = w.rp(A)
        self.assertEqual((rp["jobs"]["today"], rp["jobs"]["earned_today"]), (1, w.entries[-1]["pay"]))
        self.assertIn(job["id"], rp["jobs"]["done"])
        self.assertEqual(w.rp(A, at=w.t + 86400)["jobs"]["earned_today"], 0)            # and not the day after

    def test_daily_cap(self):
        w = Career(cfg=rp_cfg(jobs={"daily_cap": 2}))
        js = w.jobs(A, "delivery")
        for j in js[:2]:
            w.act(A, "rp_job", w.drive(j), dt=3600)
        before = w.money(A)
        msg = w.act(A, "rp_job", w.drive(js[2]), dt=3600)
        self.assertIn("that is 2 paid jobs today: no pay", msg)
        self.assertEqual(w.entries[-1]["pay"], 0)
        self.assertEqual(w.money(A), before)
        rp = w.rp(A)
        self.assertEqual((rp["jobs"]["today"], rp["jobs"]["total"], rp["jobs"]["cap"]), (2, 3, 2))
        self.assertEqual(rp["jobs"]["earned_today"], w.entries[-3]["pay"] + w.entries[-2]["pay"])   # the capped one paid 0
        # a lowered cap is enforced by the fold too (entries already in the ledger)
        w.c["roleplay"]["jobs"]["daily_cap"] = 1
        self.assertEqual(w.money(A), 20000 + w.entries[-3]["pay"])

    def test_shift_chain(self):
        w = Career()
        j1, j2 = w.jobs(A, "delivery")[:2]
        p1 = w.drive(j1)
        w.act(A, "rp_job", p1)
        p2 = w.drive(j2)
        w.act(A, "rp_job", p2, dt=p2["secs"] + 120)            # picked up 2 minutes after the last drop
        self.assertEqual(w.entries[-1]["chain"], 1)
        bd = expected_pay(w.c, j2, p2["secs"], p2["km"], chain=1)
        self.assertEqual(bd["chain"], round(bd["base"] * 0.05))
        self.assertEqual(w.entries[-1]["pay"], bd["total"])
        self.assertIn("shift chain of 1", w.entries[-1]["note"])
        j3 = w.jobs(A, "delivery")[2]
        p3 = w.drive(j3)
        w.act(A, "rp_job", p3, dt=p3["secs"] + 3600)           # an hour's break: no chain
        self.assertEqual(w.entries[-1]["chain"], 0)

    def test_taxi_stars_and_day_night(self):
        w = Career()
        start = w.t + 60 - 600
        night = R.is_night(start, w.c)
        fares = [j for j in w.jobs(A, "taxi") if j["night"] == night]
        wrong = [j for j in w.jobs(A, "taxi") if j["night"] != night]
        j = fares[0]
        p = w.drive(j, stars=5)
        bd = expected_pay(w.c, j, p["secs"], p["km"], stars=5)
        self.assertEqual(bd["stars"], round(bd["base"] * 0.25))
        msg = w.act(A, "rp_job", p)
        self.assertIn("5 stars +€", msg)
        self.assertEqual(w.entries[-1]["pay"], bd["total"])
        self.assertIn("taxi needs 1-5 stars", w.refused(A, "rp_job", w.drive(fares[1], stars=0)))
        p1 = w.drive(fares[1], stars=1)
        w.act(A, "rp_job", p1, dt=7200)
        self.assertEqual(w.entries[-1]["pay"], expected_pay(w.c, fares[1], p1["secs"], p1["km"], stars=1)["total"])
        self.assertLess(w.entries[-1]["pay"], w.entries[-1]["base"])
        self.assertRegex(w.refused(A, "rp_job", w.drive(wrong[0], stars=3)), "that fare is only driven (at night|by day)")

    def test_convoy_bonus_for_drivers_with_the_same_code(self):
        w = Career()
        job = w.jobs(A, "convoy")[0]
        self.assertEqual(job["id"], w.jobs(B, "convoy")[0]["id"])     # the same convoy ids for everybody
        p = w.drive(job)
        bonus = expected_pay(w.c, job, p["secs"], p["km"], convoy=2)["convoy"]
        self.assertGreater(bonus, 0)
        msg = w.act(A, "rp_job", dict(p, group="K7QZ"))
        self.assertIn("once 1 more driver with code K7QZ finishes within 15 minutes", msg)
        a_after_job = w.money(A)
        msg = w.act(B, "rp_job", dict(p, group="k7qz"), dt=300)         # same code (case and spaces do not matter)
        self.assertIn("for each of you (2 drivers with code K7QZ)", msg)
        self.assertEqual(w.money(A), a_after_job + bonus)              # the first finisher gets it when the second arrives
        self.assertEqual(w.money(B), 20000 + w.entries[-1]["pay"] + bonus)
        w.act(C, "rp_job", dict(p, group="ZZZZ"), dt=60)                 # another code: no bonus
        self.assertEqual(w.money(C), 20000 + w.entries[-1]["pay"])
        w.act(D, "rp_job", dict(p, group="K7QZ"), dt=3600)              # same code, an hour later: outside the window
        self.assertEqual(w.money(D), 20000 + w.entries[-1]["pay"])
        self.assertEqual(w.money(A), a_after_job + bonus)              # nobody is paid twice
        hist = [h["what"] for h in w.result()["people"][A]["history"]]
        self.assertEqual(sum("convoy bonus: 2 drivers delivered" in h for h in hist), 1)
        self.assertEqual(w.rp(A)["jobs"]["earned"], w.entries[-4]["pay"] + bonus)

    def test_suspended_licence_locks_jobs(self):
        w = Career()
        for i in range(4):                                     # 4 x 3 points = 12
            w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95, "limit": 50})
        self.assertTrue(w.rp(A)["suspended"])
        job = w.jobs(A, "delivery")[0]
        self.assertIn("your licence is suspended", w.refused(A, "rp_job", w.drive(job)))

    def test_one_job_at_a_time(self):
        """Review 20/12 (finding 1): a claim sits on the clock (it ends now and lasted secs); two claims of one
        driver cannot cover the same minutes, so the board cannot be claimed in a burst without driving."""
        w = Career()
        jobs = w.jobs(A, "delivery")
        p1 = w.drive(jobs[0])
        w.act(A, "rp_job", p1, dt=p1["secs"] + 5)
        p2 = w.drive(jobs[1])
        self.assertIn("overlaps another job of yours", w.refused(A, "rp_job", p2, dt=60))
        w.act(A, "rp_job", p2, dt=p2["secs"])                     # driven after the first one: fine
        self.assertEqual(w.rp(A)["jobs"]["total"], 2)

    def test_the_websites_stamp(self):
        """Review 20/12 (finding 1): the website adds what its own position feed saw ("site": at, km, secs). Too few
        km seen or a drive much longer than the time sent is refused; the job then sits where the site saw it end."""
        w = Career()
        job = w.jobs(A, "delivery")[0]
        p = w.drive(job)
        self.assertIn("the app sent 0.0 of", w.refused(A, "rp_job", dict(
            p, site={"at": int(w.t + 60), "km": 0.0, "secs": 0})))
        self.assertIn("job not paid: the app sent", w.refused(A, "rp_job", dict(
            p, site={"at": int(w.t + 60), "km": round(job["route_km"] * 0.3, 2), "secs": p["secs"]})))
        self.assertIn("took longer than the time that was sent", w.refused(A, "rp_job", dict(
            p, site={"at": int(w.t + 60), "km": job["route_km"], "secs": p["secs"] * 3})))
        at = int(w.t + 3600 - 30)
        w.act(A, "rp_job", dict(p, site={"at": at, "km": job["route_km"], "secs": p["secs"]}), dt=3600)
        e = w.entries[-1]
        self.assertEqual((e["t_end"], e["t_start"]), (at, at - p["secs"]))
        self.assertEqual(w.result()["people"][A]["rp"]["jobs"][job["id"]]["t_end"], at)
        self.assertEqual(w.money(A), 20000 + expected_pay(w.c, job, p["secs"], p["km"])["total"])
        out = ea.validate("rp_job", dict(p, site={"at": at, "km": 1.234, "secs": 99}))[1]
        self.assertEqual(out["site"], {"at": at, "km": 1.23, "secs": 99})
        for bad in ({"at": "x"}, [1], {"at": at, "km": -1, "secs": 1}):
            with self.assertRaises(ValueError):
                ea.validate("rp_job", dict(p, site=bad))


# ------------------------------------------------------------------------------------------------ fines, licence
@unittest.skipUnless(HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class FineTest(unittest.TestCase):
    def test_fine_points_wanted_and_debt(self):
        w = Career(money=200)
        msg = w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95.4, "limit": 50})
        self.assertEqual(msg, "fine €550 for 95.4 km/h where 50 is allowed, 3 licence points, wanted 2 stars: "
                              "€350 of it goes on your debt")
        e = w.entries[-1]
        self.assertEqual((e["money"], e["points"], e["wanted"], e["over"]), (550, 3, 2, 45))
        self.assertEqual(w.money(A), 0)
        rp = w.rp(A)
        self.assertEqual((rp["debt"], rp["wanted_stars"], rp["licence"]["points"], rp["fines"]["count"],
                          rp["fines"]["total"]), (350, 2, 9, 1, 550))
        self.assertEqual(rp["fines"]["recent"][0]["debt"], 350)
        t_fine = e["t"]
        self.assertEqual(w.rp(A, at=t_fine + 601)["wanted_stars"], 1)
        self.assertEqual(w.rp(A, at=t_fine + 1201)["wanted_stars"], 0)
        self.assertEqual(w.result()["next_clock"], int(t_fine + 600) + 1)     # the export follows the fading stars
        # debt is paid from the next money that comes in (two new routes at €200 here)
        for i, aid in enumerate(("2001", "2002"), 1):
            w.entries.append({"sig": f"run|late{i}", "type": "run", "ts": ec.now_ts(w.t + 60 * i), "kind": "TIMEATTACK",
                              "aid": aid, "sid": A, "driver": "Anna", "ms": 99000})
            if i == 1:
                r = w.result(at=w.t + 61)
                self.assertEqual((r["people"][A]["money"], r["people"][A]["rp"]["debt"]), (0, 150))
        r = w.result(at=w.t + 121)
        self.assertEqual((r["people"][A]["money"], r["people"][A]["rp"]["debt"]), (50, 0))
        hist = [h["what"] for h in r["people"][A]["history"]]
        self.assertIn("paid off €200 of fine debt (€150 left)", hist)
        self.assertIn("paid off €150 of fine debt", hist)
        self.assertEqual(w.rp(A, at=w.t + 121)["debt_paid"], 350)

    def test_small_fine_no_points_and_camera_checks(self):
        w = Career()
        w.act(A, "rp_fine", {"cam_id": CAM1, "kind": "fixed", "speed": 57, "limit": 50})
        self.assertEqual((w.entries[-1]["money"], w.entries[-1]["points"]), (40, 0))
        self.assertEqual(w.money(A), 20000 - 40)
        self.assertIn("that camera fined you a moment ago",
                      w.refused(A, "rp_fine", {"cam_id": CAM1, "kind": "fixed", "speed": 70, "limit": 50}, dt=10))
        self.assertIn("not over the limit", w.refused(A, "rp_fine", {"cam_id": CAM2, "kind": "fixed", "speed": 54, "limit": 50}))
        self.assertIn("not this camera's limit", w.refused(A, "rp_fine", {"cam_id": CAM2, "kind": "fixed", "speed": 90, "limit": 30}))
        self.assertIn("unknown camera", w.refused(A, "rp_fine", {"cam_id": "C99999", "kind": "fixed", "speed": 90, "limit": 50}))
        self.assertIn("a camera is fixed or average", w.refused(A, "rp_fine", {"cam_id": CAM2, "kind": "mobile", "speed": 90, "limit": 50}))

    def test_average_speed_section(self):
        w = Career()
        secs = R.average_sections(w.world(), w.c)
        self.assertTrue(secs)
        s = secs[0]
        w.act(A, "rp_fine", {"cam_id": s["id"], "kind": "average", "speed": s["limit"] + 25, "limit": s["limit"]})
        self.assertEqual(w.entries[-1]["money"], R.fine_info(25, w.c)["money"])
        self.assertIn("unknown camera", w.refused(A, "rp_fine", {"cam_id": "A1", "kind": "average", "speed": 200, "limit": 100}))
        w2 = Career(cfg=rp_cfg(cameras={"average": {"enabled": False}}))
        self.assertIn("average speed checks are not on", w2.refused(
            A, "rp_fine", {"cam_id": s["id"], "kind": "average", "speed": 200, "limit": s["limit"]}))

    def test_licence_off_fines_take_no_points(self):
        w = Career(cfg=rp_cfg(licence={"enabled": False}))
        w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95, "limit": 50})
        self.assertEqual(w.entries[-1]["points"], 0)
        self.assertIn("the driving licence is not on", w.refused(A, "rp_course", {"secs": 300, "events": 0}))

    def test_course_restores_a_suspended_licence(self):
        w = Career()
        self.assertIn("your licence has 12 points", w.refused(A, "rp_course", {"secs": 300, "events": 0}))
        for _ in range(4):
            w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95, "limit": 50})
        self.assertTrue(w.rp(A)["licence"]["suspended"])
        course = R.course_for(w.world(), w.c)
        ok_secs = int(course["length_m"] / 1000 / 45 * 3600)            # 45 km/h average
        self.assertIn("course not passed: speeding", w.refused(A, "rp_course", {"secs": ok_secs, "events": 1}))
        self.assertRegex(w.refused(A, "rp_course", {"secs": 30, "events": 0}), "course not passed: average")
        before = w.money(A)
        msg = w.act(A, "rp_course", {"secs": ok_secs, "events": 0})
        self.assertEqual(msg, "driving course passed: your licence is back to 6 points (€600)")
        self.assertEqual(w.money(A), before - 600)
        rp = w.rp(A)
        self.assertEqual((rp["licence"]["points"], rp["suspended"], rp["courses"]), (6, False, 1))
        job = w.jobs(A, "delivery")[0]
        w.act(A, "rp_job", w.drive(job))                         # jobs open again
        self.assertGreater(w.entries[-1]["pay"], 0)

    def test_course_needs_the_fee(self):
        w = Career(money=100)
        for _ in range(4):
            w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95, "limit": 50})
        course = R.course_for(w.world(), w.c)
        self.assertIn("not enough money: the driving course costs €600",
                      w.refused(A, "rp_course", {"secs": int(course["length_m"] / 1000 / 45 * 3600), "events": 0}))

    def test_no_fines_in_an_evo_event(self):
        """a tester 20/12: in an EVO event the roads are closed (no traffic): a camera there takes no money, no
        licence points, no wanted star. The board journals the event when it ends, so a fine booked before that is
        paid back by the next recompute."""
        w = Career(money=1000)
        before = w.money(A)
        w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95.4, "limit": 50})     # in the event (journaled later)
        e_in = w.entries[-1]
        self.assertEqual(w.money(A), before - 550)
        t_in = ec._epoch(e_in["ts"])
        w.entries.append({"sig": "act|x", "type": "activity", "ts": ec.now_ts(t_in - 120), "end": ec.now_ts(t_in + 60),
                          "sid": A, "driver": "Anna", "kind": "RACE", "aid": "1"})
        self.assertEqual(w.money(A), before)                                                   # paid back
        rp = w.rp(A)
        self.assertEqual((rp["wanted_stars"], rp["licence"]["points"], rp["fines"]["count"], rp["fines"]["total"],
                          rp["fines"]["voided"]), (0, 12, 0, 0, 1))
        self.assertEqual(rp["fines"]["recent"][0]["voided"], "event")
        w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95.4, "limit": 50}, dt=600)   # 9 min after the exit
        self.assertEqual(w.money(A), before - 550)
        self.assertEqual(w.rp(A)["fines"]["count"], 1)
        # the box queue time (ref) decides, not when the relay got to it: queued inside, applied 2 min after the exit
        w.tick(3600)
        w.entries.append({"sig": "act|y", "type": "activity", "ts": ec.now_ts(w.t), "end": ec.now_ts(w.t + 100),
                          "sid": A, "driver": "Anna", "kind": "TIMEATTACK", "aid": "2"})
        entry, _msg = ec.check_action(w.result(at=w.t + 220), w.c, A, "rp_fine",
                                      {"cam_id": CAM0, "kind": "fixed", "speed": 95.4, "limit": 50}, now=w.t + 220)
        entry["ref"] = f"box|77|{int(w.t + 50)}"
        w.entries.append(entry)
        self.assertEqual(w.rp(A, at=w.t + 230)["fines"]["voided"], 2)
        self.assertFalse(ec._entry_ok({"type": "activity", "ts": "2026-12-20 10:00:00", "sid": A}))   # no end: ignored
        self.assertEqual(ec._activity_intervals([{"sig": "g", "type": "activity", "ts": "2026-12-20 10:00:00",
                                                  "end": "2026-12-20 10:30:00", "sid": A, "kind": "GARAGE"}]), {})


# ------------------------------------------------------------------------------------------------ fuel
@unittest.skipUnless(HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class FuelTest(unittest.TestCase):
    """the owner 20/12: fuel = the game's own tank. Every refill the app saw is charged per litre (no virtual tank, no tow),
    at a station or not; what the wallet does not hold becomes debt."""

    def test_security_review_refuels_a_day(self):
        """Security review 21/12: at most ec.RP_FUEL_PER_DAY refuels a driver a day (tiny refuels flooded the ledger)."""
        w = Career(money=100000)
        for _ in range(ec.RP_FUEL_PER_DAY):
            w.act(A, "rp_fuel", {"litres": 0.1})
        self.assertIn("refuels today", w.refused(A, "rp_fuel", {"litres": 0.1}))

    def test_game_refuels_are_always_charged(self):
        w = Career(money=300)
        st = w.world().fuel[0]
        msg = w.act(A, "rp_fuel", {"station_id": st["id"], "litres": 42.5, "at_station": True, "x": 1234.4, "z": -567.8})
        cost = R.refuel_cost(42.5, True, w.c)
        self.assertEqual(cost, 81)                               # 42.5 x 1.89 = 80.325, rounded up
        self.assertEqual(msg, "42.5 L for €81")
        e = w.entries[-1]
        self.assertEqual((e["cost"], e["station_id"], e["village"], e["at_station"], e["x"], e["z"]),
                         (81, st["id"], st["village"], True, 1230, -570))
        self.assertEqual(w.money(A), 300 - 81)
        w.act(A, "rp_fuel", {"litres": 10, "station_id": "F0"})     # away from a station, unknown id: charged the same
        self.assertEqual((w.entries[-1]["cost"], w.entries[-1]["at_station"]), (19, False))
        self.assertNotIn("station_id", w.entries[-1])
        self.assertNotIn("x", w.entries[-1])
        msg = w.act(A, "rp_fuel", {"litres": 180, "pos": [100, 200]})   # more than one tank: counted as 150 L
        self.assertEqual(msg, "150.0 L for €284 (counted as 150 L of the 180 L reported): €84 of it goes on your debt")
        self.assertEqual(w.money(A), 0)
        self.assertIn("no fuel was added", w.refused(A, "rp_fuel", {"litres": 0}))
        self.assertIn("no fuel was added", w.refused(A, "rp_fuel", {"litres": "lots"}))
        with self.assertRaisesRegex(ValueError, "unknown action"):      # no roadside assistance any more
            ec.check_action(w.result(), w.c, A, "rp_tow", {}, now=w.t)
        rp = w.rp(A)
        self.assertEqual(rp["debt"], 84)
        self.assertEqual({k: rp["fuel"][k] for k in ("litres", "spent", "refuels")}, {"litres": 202.5, "spent": 384, "refuels": 3})
        self.assertEqual([(x["litres"], x["cost"], x["debt"]) for x in rp["fuel"]["recent"]], [(150.0, 284, 84), (10.0, 19, 0), (42.5, 81, 0)])
        hist = [h["what"] for h in w.result()["people"][A]["history"]]
        self.assertIn(f"fuel: 42.5 L in {st['village']}", hist)
        self.assertIn("fuel: 150.0 L (€84 added to your debt)", hist)
        spots = ec.rp_refuel_spots(w.result(), w.c)
        self.assertEqual([(s["x"], s["z"], s["refuels"], s["litres"], s["at_station"], s["station_ids"]) for s in spots["spots"]],
                         [(100, 200, 1, 150.0, 0, []), (1230, -570, 1, 42.5, 1, [st["id"]])])
        self.assertIn("lat", spots["spots"][0])
        blob = json.dumps(spots)
        self.assertFalse(STEAM.search(blob))
        self.assertNotIn("Anna", blob)
        rules = w.board()["roleplay"]["fuel"]
        self.assertEqual(rules, {"price_per_l": 1.89, "remote_pct": 0, "max_litres": 150})

    def test_remote_surcharge_and_switch(self):
        w = Career(cfg=rp_cfg(fuel={"remote_pct": 10}))
        w.act(A, "rp_fuel", {"litres": 10, "at_station": True})
        w.act(A, "rp_fuel", {"litres": 10})
        self.assertEqual([e["cost"] for e in w.entries[-2:]], [19, 21])        # 18.9 -> 19; 19 x 1.1 = 20.9 -> 21
        w2 = Career(cfg=rp_cfg(fuel={"enabled": False}))
        self.assertIn("fuel is not on", w2.refused(A, "rp_fuel", {"litres": 10}))

    def test_real_station_price_when_there_is_one(self):
        """the owner 20/12 "Per-station prices": the live E5 price of the nearest real station (evo_fuelprice) is charged and
        written in the ledger line (a recompute never looks it up again); no price = the fixed price_per_l."""
        import types
        seen = []
        fake = types.SimpleNamespace(
            touch_demand=lambda base=None, now=None: seen.append("demand"),
            price_near=lambda x, z, now, base=None: (1.659, {"brand": "ARAL", "name": "Aral", "place": "Adenau", "km": 0.4})
            if abs(x - 1230) < 1 else None,
            table=lambda now, base=None: {"fuel": "e5", "at": 1, "stations": [{"x": 1, "z": 2, "name": "Aral", "brand": "ARAL",
                                                                              "place": "Adenau", "price": 1.659}],
                                          "attribution": "Fuel prices: test"})
        old = ec._RP_MODS.get("evo_fuelprice", "missing")
        ec._RP_MODS["evo_fuelprice"] = fake
        try:
            w = Career(money=300)
            msg = w.act(A, "rp_fuel", {"litres": 40, "at_station": True, "x": 1234.4, "z": -567.8})
            e = w.entries[-1]
            self.assertEqual((e["cost"], e["price"], e["price_src"], e["price_at"]), (67, 1.659, "mts-k", "ARAL Adenau"))
            self.assertEqual(msg, "40.0 L for €67 at 1.659 a litre, today's real price at ARAL Adenau")   # 66.36 up
            self.assertIn("demand", seen)
            w.act(A, "rp_fuel", {"litres": 10, "at_station": True, "x": 9000, "z": 9000})      # no real station near
            self.assertEqual((w.entries[-1]["cost"], "price" in w.entries[-1]), (19, False))
            rp = w.rp(A)
            self.assertEqual(rp["fuel"]["recent"][1]["price"], 1.659)
            self.assertEqual(rp["fuel"]["real"]["stations"][0]["price"], 1.659)
        finally:
            if old == "missing":
                ec._RP_MODS.pop("evo_fuelprice", None)
            else:
                ec._RP_MODS["evo_fuelprice"] = old


# ------------------------------------------------------------------------------------------------ police
@unittest.skipUnless(HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class PoliceTest(unittest.TestCase):
    def cfg(self, **over):
        return rp_cfg(**_deep({"police": {"min_xp": 20}}, over))      # everybody has 20 XP from the first route

    def bust(self, w, officer, target, stars=2, dt=60):
        return w.act(officer, "rp_bust", {"target": NAMES[target], "target_pk": ec.private_key(target), "stars": stars}, dt=dt)

    def test_bust_pays_the_officer_and_fines_the_target(self):
        w = Career(cfg=self.cfg())
        w.act(B, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95, "limit": 50})     # Bert: 2 stars
        self.assertEqual(w.rp(B)["wanted_stars"], 2)
        msg = self.bust(w, A, B, stars=2)
        self.assertEqual(msg, "Bert pulled over (2 stars): €350 for you")
        self.assertEqual(w.money(A), 20000 + 350)
        self.assertEqual(w.money(B), 20000 - 550 - 700)
        rb, ra = w.rp(B), w.rp(A)
        self.assertEqual((rb["wanted_stars"], rb["licence"]["points"], rb["police"]["busted"]), (0, 12 - 3 - 1, 1))
        self.assertEqual((ra["police"]["busts"], ra["police"]["today"], ra["police"]["earned"]), (1, 1, 350))
        self.assertIn("pulled over by Anna: fine €700, 1 licence point", [h["what"] for h in w.result()["people"][B]["history"]])
        # D8f (20/12): the public feed credits the officer without naming the driver; the name stays private
        self.assertIn("police bust (2 stars)", [x["what"] for x in w.result()["recent"]])
        self.assertFalse([x for x in w.result()["recent"] if "Bert" in x["what"]])
        self.assertIn("police bust: Bert (2 stars)", [h["what"] for h in w.result()["people"][A]["history"]])
        self.assertEqual(w.entries[-1]["target"], B)               # the ledger (home only) keeps the Steam ID

    def wanted(self, w, sid, speed=95):
        """Review 20/12: a bust needs the career's own stars (a camera fine the career accepted since the last bust)."""
        w.act(sid, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": speed, "limit": 50})

    def test_bust_limits_and_eligibility(self):
        w = Career(cfg=self.cfg())
        self.wanted(w, B)
        self.bust(w, A, B)
        self.wanted(w, B, speed=85)
        self.bust(w, A, B)
        self.wanted(w, B, speed=85)
        self.assertIn("this driver was busted by you enough today", w.refused(A, "rp_bust", {
            "target": "Bert", "target_pk": ec.private_key(B), "stars": 1}))
        self.wanted(w, C)
        self.bust(w, A, C)                                         # another target is fine
        self.assertIn("you cannot pull yourself over", w.refused(A, "rp_bust", {"target": "Anna", "target_pk": ec.private_key(A), "stars": 1}))
        self.assertIn("no career under that name", w.refused(A, "rp_bust", {"target": "X", "target_pk": "0" * 32, "stars": 1}))
        self.assertIn("that driver is not wanted", w.refused(A, "rp_bust", {"target": "Dirk", "target_pk": ec.private_key(D), "stars": 0}))
        w.act(C, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95, "limit": 50})
        self.assertIn("you are wanted yourself", w.refused(C, "rp_bust", {"target": "Dirk", "target_pk": ec.private_key(D), "stars": 1}))
        w2 = Career(cfg=self.cfg(police={"min_xp": 300}))
        self.assertIn("needs 300 career XP", w2.refused(A, "rp_bust", {"target": "Bert", "target_pk": ec.private_key(B), "stars": 1}))
        w3 = Career(cfg=self.cfg(police={"busts_per_day": 1}))
        self.wanted(w3, B)
        self.bust(w3, A, B)
        self.wanted(w3, C)
        self.assertIn("daily bust limit reached", w3.refused(A, "rp_bust", {"target": "Cleo", "target_pk": ec.private_key(C), "stars": 1}))
        self.assertFalse(Career(cfg=self.cfg(police={"enabled": False})).rp(A)["police"]["eligible"])

    def test_the_stars_are_the_careers_own(self):
        """Review 20/12 (finding 5): what the app or the website says about the stars does not count; a driver with
        no accepted fine is not wanted, and a bust takes the career's own number of stars."""
        w = Career(cfg=self.cfg())
        self.assertIn("that driver is not wanted", w.refused(A, "rp_bust", {
            "target": "Bert", "target_pk": ec.private_key(B), "stars": 3}))
        self.wanted(w, B, speed=85)                                # 35 over: 1 star
        self.assertEqual(self.bust(w, A, B, stars=3), "Bert pulled over (1 star): €150 for you")
        self.assertEqual(w.entries[-1]["stars"], 1)
        self.assertIn("that driver is not wanted", w.refused(A, "rp_bust", {   # a bust clears the stars
            "target": "Bert", "target_pk": ec.private_key(B), "stars": 1}, dt=200))

    def test_a_broke_driver_pays_the_officer_only_a_share(self):
        """Review 20/12 (finding 5): the officer gets the share of what the target could pay; the rest of the fine is
        the target's debt and creates no money for anybody (no second account farm)."""
        w = Career(cfg=self.cfg(), money=1000)
        self.wanted(w, B)                                          # €550: Bert keeps €450
        self.assertEqual(w.money(B), 1000 - 550)
        msg = self.bust(w, A, B, stars=2)                          # fine €700, Bert can pay €450 of it
        self.assertEqual(msg, "Bert pulled over (2 stars): €225 for you (your share of the €450 the driver could pay)")
        self.assertEqual(w.money(A), 1000 + 350 * 450 // 700)
        self.assertEqual(w.rp(A)["police"]["earned"], 225)
        self.assertEqual(w.money(B), 0)
        self.assertEqual(w.rp(B)["debt"], 250)                     # the rest stays Bert's debt
        self.assertEqual(ec.rp_bust_share(350, 700, 0), 0)
        self.assertEqual(ec.rp_bust_share(350, 700, 700), 350)
        self.assertEqual(ec.rp_bust_share(350, 0, 0), 350)

    def test_suspended_officer_cannot_bust(self):
        w = Career(cfg=self.cfg())
        for _ in range(4):
            w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95, "limit": 50}, dt=1300)
        self.assertIn("your licence is suspended", w.refused(A, "rp_bust", {
            "target": "Bert", "target_pk": ec.private_key(B), "stars": 1}, dt=3000))
        self.assertEqual(w.rp(A)["police"]["why"], "your licence is suspended")


# ------------------------------------------------------------------------------------------------ crews + weekly (5b)
@unittest.skipUnless(HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class CrewWeeklyTest(unittest.TestCase):
    """Design 5b (the owner 20/12): roleplay stats in crew entry tests, the crew convoy bonus, crew_jobs_week and the
    weekly job goals."""

    def career(self, **over):
        w = Career(cfg=rp_cfg(**_deep({"jobs": {"convoy": {"crew_bonus_pct": 10}}}, over)))
        w.c["crews"] = dict(w.c["crews"], enabled=True)
        return w

    def crew(self, w):
        w.act(A, "crew_create", {"name": "Night Owls", "tag": "NO"})
        return w.entries[-1]["crew"]

    def test_entry_test_on_a_roleplay_stat(self):
        w = self.career()
        cid = self.crew(w)
        self.assertIn("rules of Night Owls saved", w.act(A, "crew_rules", {"mode": "test", "gate": "all",
                                                                          "reqs": ["stat:deliveries:1"]}))
        self.assertIn("applied to Night Owls", w.act(B, "crew_join", {"crew": cid}))
        self.assertNotIn(B, w.result()["crews"][cid]["members"])
        w.act(B, "rp_job", w.drive(w.jobs(B, "delivery")[0]))
        r = w.result()
        self.assertIn(B, r["crews"][cid]["members"])            # passed by itself with the delivery
        pub = ec.crews_public(r, w.c)
        self.assertEqual([x["id"] for x in pub["rules"]["stats"]][-8:], list(ec.RP_CREW_STATS))
        row = [x for x in pub["list"] if x["id"] == cid][0]
        self.assertEqual(row["reqs"][0]["text"], "1 delivery")
        self.assertEqual(row["crew_jobs_week"], 1)
        self.assertEqual(ec.crews_private(r, w.c, A)["mine"]["crew_jobs_week"], 1)

    def test_stat_values_and_texts(self):
        w = self.career()
        cr_fake = {"members": {}}
        def have(sid, code):
            return w.result()["crew_req"](cr_fake, ec.crew_req_parse(code), sid)[1]
        self.assertEqual(have(A, "stat:clean_licence:1"), 12)
        w.act(A, "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 95, "limit": 50})
        self.assertEqual(have(A, "stat:clean_licence:1"), 9)
        taxis = [j for j in w.jobs(A, "taxi") if j["night"] == R.is_night(w.t + 60 - 600, w.c)]
        for j, stars in zip(taxis[:2], (5, 4)):
            w.act(A, "rp_job", w.drive(j, stars=stars), dt=3600)
        self.assertEqual((have(A, "stat:taxi_stars:1"), have(A, "stat:taxi_rides:1"), have(A, "stat:jobs:1")), (45, 2, 2))
        w.act(A, "rp_cells", {"cells": sorted(ec.rp_counted(w.c))[:480]})
        self.assertEqual(have(A, "stat:map_pct:1"), 10)
        self.assertEqual(have(B, "stat:busts:1"), 0)
        txt = {code: ec.crew_req_text(ec.crew_req_parse(code), {}, w.c) for code in
               ("stat:taxi_stars:45", "stat:map_pct:25", "stat:clean_licence:10", "stat:busts:1", "stat:convoys:3")}
        self.assertEqual(txt, {"stat:taxi_stars:45": "a taxi rating of 4.5 stars (last 20 rides)",
                               "stat:map_pct:25": "25% of the map driven", "stat:clean_licence:10": "10 licence points or more",
                               "stat:busts:1": "1 police bust", "stat:convoys:3": "3 convoy jobs"})

    def test_off_hides_the_stats_and_refuses_them(self):
        c = ec.merged_config({"crews": {"enabled": True}})
        w = Career(cfg=c)
        cid = self.crew(w)
        self.assertIn("roleplay is not open yet", w.refused(A, "crew_rules", {"mode": "test", "reqs": ["stat:jobs:1"]}))
        r = w.result()
        self.assertEqual([x["id"] for x in ec.crews_public(r, c)["rules"]["stats"]], list(ec.CREW_STATS))
        self.assertNotIn("crew_jobs_week", ec.crews_public(r, c)["list"][0])
        self.assertEqual(r["crew_req"](r["crews"][cid], ec.crew_req_parse("stat:jobs:1"), A)[1], 0)

    def test_crew_convoy_bonus(self):
        w = self.career()
        cid = self.crew(w)
        w.act(B, "crew_join", {"crew": cid})                      # open crew: B joins
        c1, c2 = w.jobs(A, "convoy")[:2]
        p = w.drive(c1)
        a0, b0 = w.money(A), w.money(B)
        w.act(A, "rp_job", dict(p, group="NWLS"))
        ea_ = w.entries[-1]
        w.act(B, "rp_job", dict(p, group="NWLS"), dt=120)
        eb_ = w.entries[-1]
        conv = expected_pay(w.c, c1, p["secs"], p["km"], convoy=2)["convoy"]
        extra_a, extra_b = round(ea_["base"] * 0.10), round(eb_["base"] * 0.10)
        self.assertGreater(extra_a, 0)
        self.assertEqual(w.money(A), a0 + ea_["pay"] + conv + extra_a)
        self.assertEqual(w.money(B), b0 + eb_["pay"] + conv + extra_b)
        self.assertIn(f"(crew convoy +€{extra_a:,})", " ".join(h["what"] for h in w.result()["people"][A]["history"]))
        p2 = w.drive(c2)                                            # A with Cleo (no crew): the plain convoy bonus
        a1, k0 = w.money(A), w.money(C)
        w.act(A, "rp_job", dict(p2, group="MXDD"), dt=3600)
        pa = w.entries[-1]["pay"]
        w.act(C, "rp_job", dict(p2, group="MXDD"), dt=60)
        conv2 = expected_pay(w.c, c2, p2["secs"], p2["km"], convoy=2)["convoy"]
        self.assertEqual(w.money(A), a1 + pa + conv2)
        self.assertEqual(w.money(C), k0 + w.entries[-1]["pay"] + conv2)

    def test_weekly_job_goals(self):
        weekly = {"enabled": True, "start": "2026-12-14", "per_week": 1, "slots": [["deliveries_week"]],
                  "types": {"deliveries_week": {"name": "Do {count} deliveries this week", "tag": "Courier",
                                                "money": 1000, "xp": 10, "weight": 1, "count": 2}}}
        w = self.career()
        w.c["weekly"] = dict(w.c["weekly"], **weekly)
        ks = ec.week_challenges("2026-12-14", {}, {}, {}, w.c)
        self.assertEqual([(k["type"], k["count"], k["title"]) for k in ks], [("deliveries_week", 2, "Do 2 deliveries this week")])
        off = rp_cfg(jobs={"enabled": False})
        off["weekly"] = dict(off["weekly"], **weekly)
        self.assertNotIn("deliveries_week", [k["type"] for k in ec.week_challenges("2026-12-14", {}, {}, {}, off)])
        js = w.jobs(A, "delivery")
        w.act(A, "rp_job", w.drive(js[0]))
        before = w.money(A)
        w.act(A, "rp_job", w.drive(js[1]), dt=3600)
        self.assertEqual(w.money(A), before + w.entries[-1]["pay"] + 1000)
        self.assertIn("weekly challenge: Do 2 deliveries this week", [h["what"] for h in w.result()["people"][A]["history"]])
        self.assertEqual(ec.weekly_progress({"type": "taxi_stars_week"}, {"taxi4": 3}), 3)
        self.assertEqual(ec.weekly_progress({"type": "convoys_week"}, ec.weekly_log()), 0)


# ------------------------------------------------------------------------------------------------ map + cars
@unittest.skipUnless(HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class MapTest(unittest.TestCase):
    def test_map_pct_tiers_once_and_outside_cells(self):
        w = Career()
        counted = sorted(ec.rp_counted(w.c))
        self.assertEqual(len(counted), 4703)
        first = counted[:480]                                      # 480 / 4703 = 10.21 %
        msg = w.act(A, "rp_cells", {"cells": first + ["999:999", "-500:-500"]})
        self.assertEqual(msg, "482 new map cells: 10.21% of the Eifel roads driven; 10% reached: €500 and the title Local")
        self.assertEqual(w.money(A), 20500)
        self.assertIn("no new map cells", w.refused(A, "rp_cells", {"cells": first[:10]}))
        w.act(A, "rp_cells", {"cells": counted[480:600]})
        self.assertEqual(w.money(A), 20500)                       # a tier pays once
        rp = w.rp(A)
        self.assertEqual((rp["map"]["cells"], rp["map"]["pct"], rp["map"]["tier"], rp["map"]["title"]),
                         (600, round(600 * 100 / 4703, 2), 1, "Local"))
        self.assertEqual(rp["map"]["next"], {"pct": 25, "pay": 1500, "title": "Regular"})
        self.assertEqual(len(rp["map"]["list"]), 600)
        self.assertNotIn("999:999", rp["map"]["list"])           # only counted cells go to the app
        w.act(B, "rp_cells", {"cells": counted[:50] + ["999:999"]})
        board = w.board()
        self.assertEqual([(x["driver"], x["cells"]) for x in board["explorers"]["drivers"]], [("Anna", 600), ("Bert", 50)])
        self.assertEqual(board["explorers"]["total"], 4703)
        seen = ec.rp_seen_outside(w.result(), w.c)
        sq = {r["square"]: r for r in seen["squares"]}
        self.assertEqual((sq["49:49"]["cells"], sq["49:49"]["drivers"]), (1, 2))
        self.assertTrue(sq["49:49"]["outside_counted_box"])
        self.assertEqual(sq["-25:-25"]["drivers"], 1)
        self.assertFalse(STEAM.search(json.dumps(seen)))
        self.assertNotIn("Anna", json.dumps(seen))

    def test_cells_daily_cap_and_bad_ids(self):
        w = Career()
        self.assertIn("no new map cells", w.refused(A, "rp_cells", {"cells": ["x:y", 5, "1:2:3"]}))
        with patch.object(ec, "RP_CELLS_PER_DAY", 10):
            w.act(A, "rp_cells", {"cells": [f"{i}:1" for i in range(30)]})
            self.assertEqual(len(w.entries[-1]["cells"]), 10)
            self.assertIn("enough new road for one day", w.refused(A, "rp_cells", {"cells": ["77:77"]}))

    def test_at_the_days_cap_counted_road_first_and_what_the_app_is_told(self):
        """2026-12-20 (6.1, review F1, contract 3): over the day's cap the counted cells are kept first (the old cut
        took the first ids, here the 8 outside cells), the message says how many were not kept, and the private map
        block tells the app which counted cells the career has (kept over kept_of) and how many new cells today took."""
        w = Career()
        counted = sorted(ec.rp_counted(w.c))
        outside = [f"-100:{-100 - i}" for i in range(8)]          # off the map, and before every counted id
        self.assertTrue(max(outside) < counted[0] and not set(outside) & set(counted))
        with patch.object(ec, "RP_CELLS_PER_DAY", 10):
            msg = w.act(A, "rp_cells", {"cells": outside + counted[:6]})
            self.assertEqual(w.entries[-1]["cells"], sorted(counted[:6] + sorted(outside)[:4]))
            self.assertTrue(msg.startswith("10 new map cells: "), msg)
            self.assertTrue(msg.endswith("; 4 more not kept today (10 new cells a day)"), msg)
            rp = w.rp(A)
            self.assertEqual((rp["map"]["today"], rp["map"]["per_day"], rp["map"]["cells"]), (10, 10, 6))
            self.assertEqual(rp["map"]["kept_of"], ec.rp_kept_of(counted))
            self.assertEqual(ec.rp_kept_cells(rp["map"]["kept"], counted), set(counted[:6]))
            self.assertIn("enough new road for one day", w.refused(A, "rp_cells", {"cells": counted[6:9]}))
            w.tick(86400)                                          # the next local day: room again
            self.assertEqual(w.rp(A)["map"]["today"], 0)
            self.assertNotIn("not kept today", w.act(A, "rp_cells", {"cells": counted[6:9]}))
        rp = w.rp(A)
        self.assertEqual((rp["map"]["today"], rp["map"]["per_day"]), (3, ec.RP_CELLS_PER_DAY))
        self.assertEqual(ec.rp_kept_cells(rp["map"]["kept"], counted), set(rp["map"]["list"]))
        self.assertEqual(rp["map"]["list"], counted[:9])
        self.assertEqual(w.rp(B)["map"]["kept"], "")              # no cell yet: nothing to decode
        with self.assertRaises(ValueError):                        # a bitmap over another counted set is refused
            ec.rp_kept_cells(rp["map"]["kept"], counted[:-8])
        self.assertNotEqual(ec.rp_kept_of(counted[:-1]), rp["map"]["kept_of"])
        board = json.dumps(w.board())
        self.assertNotIn(rp["map"]["kept"], board)                 # the driver's own: never on the public board
        self.assertNotIn('"kept_of"', board)

    def test_kept_bitmap_size_for_the_whole_map(self):
        counted = sorted(ec.rp_counted(rp_cfg()))
        index = {x: i for i, x in enumerate(counted)}
        kept = ec.rp_kept_bits(counted, index, len(counted))
        self.assertEqual(len(kept), 4 * -(-((len(counted) + 7) // 8) // 3))       # 4,703 cells: 588 bytes, 784 chars
        self.assertLess(len(kept), 800)
        self.assertEqual(ec.rp_kept_cells(kept, counted), set(counted))
        some = counted[::7] + ["999:999"]                          # a cell outside the counted set is not in the bitmap
        self.assertEqual(ec.rp_kept_cells(ec.rp_kept_bits(some, index, len(counted)), counted), set(counted[::7]))
        self.assertEqual((ec.rp_kept_bits([], index, len(counted)), ec.rp_kept_bits(some, index, 0)), ("", ""))
        self.assertEqual((ec.rp_kept_of([]), ec.rp_kept_cells("", counted)), ("", set()))

    def test_cars_driven(self):
        w = Career()
        self.assertEqual(w.act(A, "rp_cars", {"cars": ["Toyota Supra MKIV", "KTM X Bow GT2", "Toyota Supra MKIV"]}),
                         "cars driven: Toyota Supra MKIV, KTM X Bow GT2")
        self.assertIn("no new cars", w.refused(A, "rp_cars", {"cars": ["Toyota Supra MKIV"]}))
        w.act(A, "rp_cars", {"cars": ["Toyota Supra MKIV", "BMW M2 Coupe"]})
        self.assertEqual(w.entries[-1]["cars"], ["BMW M2 Coupe"])
        self.assertEqual(w.rp(A)["cars"], ["Toyota Supra MKIV", "KTM X Bow GT2", "BMW M2 Coupe"])
        card = [d for d in w.board()["drivers"] if d["driver"] == "Anna"][0]["roleplay"]
        self.assertEqual(card["cars"], ["Toyota Supra MKIV", "KTM X Bow GT2", "BMW M2 Coupe"])


# ------------------------------------------------------------------------------------------------ exports
@unittest.skipUnless(HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class ExportTest(unittest.TestCase):
    def test_private_block_public_card_and_boards(self):
        w = Career(cfg=rp_cfg(police={"min_xp": 20}))
        js = w.jobs(A, "delivery")
        w.act(A, "rp_job", w.drive(js[0]))
        w.act(B, "rp_job", w.drive(w.jobs(B, "delivery")[0]))
        w.act(A, "rp_job", w.drive(js[1]), dt=3600)
        w.act(C, "rp_cars", {"cars": ["Ferrari F40 LM"]})
        w.act(B, "rp_cells", {"cells": sorted(ec.rp_counted(w.c))[:47]})
        r = w.result()
        doc, priv = ec.export_doc(r, w.c), ec.private_doc(r, w.c)
        blob = json.dumps(doc, ensure_ascii=False)
        self.assertFalse(STEAM.search(blob), "no Steam ID in the public export")
        for sid in NAMES:
            self.assertNotIn(ec.private_key(sid), blob)
            self.assertNotIn(R.driver_key_for(ec.private_key(sid)), blob)
        earned = {s: w.rp(s)["jobs"]["week_earned"] for s in (A, B)}
        want = sorted([("Anna", 2, earned[A]), ("Bert", 1, earned[B])], key=lambda x: -x[2])
        self.assertEqual([(x["driver"], x["jobs"], x["earned"]) for x in doc["jobs"]["drivers"]], want)
        self.assertEqual(doc["jobs"]["week"], ec.week_label(ec.week_of("2026-12-20")))
        km_a = round(js[0]["route_km"] + js[1]["route_km"], 1)             # the jobs' own route km, not the app's km
        self.assertAlmostEqual([x["km"] for x in doc["jobs"]["drivers"] if x["driver"] == "Anna"][0], km_a, places=1)
        self.assertAlmostEqual(w.rp(A)["jobs"]["week_km"], km_a, places=1)
        rows = {d["driver"]: d for d in doc["drivers"]}
        self.assertEqual((rows["Bert"]["map_pct"], rows["Bert"]["map_title"]), (round(47 * 100 / 4703, 2), ""))
        self.assertNotIn("map_pct", rows["Anna"])                # no map cells: no map % column value
        cards = {d["driver"]: d.get("roleplay") for d in doc["drivers"]}
        self.assertIsNone(cards["Dirk"])                         # no roleplay activity: no card
        self.assertEqual(set(cards["Anna"]), {"map_pct", "map_title", "cells", "jobs", "jobs_earned", "busts",
                                              "cars"})                  # 6.1 r3 follow-up: no wanted stars in public
        self.assertEqual(cards["Cleo"]["cars"], ["Ferrari F40 LM"])
        rules = doc["roleplay"]
        self.assertEqual(rules["jobs"]["delivery"], {"per_km": 90, "per_drop": 60})
        self.assertEqual(rules["fuel"], {"price_per_l": 1.89, "remote_pct": 0, "max_litres": 150})
        self.assertEqual([t["pay"] for t in rules["map"]["tiers"]], [500, 1500, 4000, 8000, 15000])
        self.assertIn("OpenStreetMap", rules["attribution"])
        me = priv["players"][ec.private_key(D)]["roleplay"]           # every driver gets the own block
        self.assertEqual(set(me), {"on", "driver_key", "wanted_stars", "suspended", "debt", "debt_paid", "map", "licence",
                                   "jobs", "fines", "fuel", "courses", "cars", "police"})
        self.assertEqual(me["driver_key"], R.driver_key_for(ec.private_key(D)))
        self.assertEqual((me["licence"], me["police"]["eligible"]), ({"points": 12, "max": 12, "suspended": False}, True))
        self.assertTrue(all(me["on"].values()))

    def test_recompute_writes_rp_seen_outside_home_only(self):
        d = tempfile.mkdtemp(prefix="rp_seen_")
        try:
            w = Career()
            w.act(A, "rp_cells", {"cells": ["999:999", sorted(ec.rp_counted(w.c))[0]]})
            w.act(B, "rp_fuel", {"litres": 30, "x": 5004, "z": 6006})
            names = ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "RP_SEEN", "RP_SPOTS")
            files = ("j.jsonl", "l.jsonl", "career_config.json", "career_board.json", "evo_private.json", "career.lock",
                     "rp_seen_outside.json", "rp_refuel_spots.json")
            with patch.multiple(ec, **{n: os.path.join(d, f) for n, f in zip(names, files)}):
                ec.append_jsonl(ec.JOURNAL, [e for e in w.entries if e["type"] == "run"])
                ec.append_jsonl(ec.LEDGER, [e for e in w.entries if e["type"] != "run"])
                with open(ec.CONFIG, "w", encoding="utf-8") as f:
                    json.dump({"roleplay": PROPOSED, "new_route": w.c["new_route"]}, f)
                ec.recompute(now=w.t)
                with open(ec.RP_SEEN, encoding="utf-8") as f:
                    seen = json.load(f)
                self.assertEqual([(s["square"], s["cells"]) for s in seen["squares"]], [("49:49", 1)])
                with open(ec.RP_SPOTS, encoding="utf-8") as f:
                    self.assertEqual([(s["x"], s["z"], s["litres"]) for s in json.load(f)["spots"]], [(5000, 6010, 30.0)])
                with open(ec.PRIVATE, encoding="utf-8") as f:
                    text = f.read()
                self.assertNotIn("rp_seen", text)
                self.assertNotIn("spots", text)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_entry_shapes(self):
        ok = {"sig": "x", "ts": "2026-12-20 10:00:00", "sid": A}
        good = [dict(ok, type="rp_cells", cells=["1:2"]), dict(ok, type="rp_cars", cars=["X"]),
                dict(ok, type="rp_job", job_id="rp1-20261220-D01-abcd", pay=10), dict(ok, type="rp_fine", cam_id="C0", money=40),
                dict(ok, type="rp_fuel", litres=10.5, cost=20), dict(ok, type="rp_course", fee=600),
                dict(ok, type="rp_bust", target=B, fine=300, officer_pay=150)]
        for e in good:
            self.assertTrue(ec._entry_ok(e), e)
        bad = [dict(ok, type="rp_cells", cells="1:2"), dict(ok, type="rp_job", job_id="x", pay=-5),
               dict(ok, type="rp_job", job_id="x", pay=1.5), dict(ok, type="rp_fine", cam_id=5, money=40),
               dict(ok, type="rp_fuel", litres="10", cost=20), dict(ok, type="rp_course", fee=True), dict(ok, type="rp_course"),
               dict(ok, type="rp_bust", target=B, fine=300)]
        for e in bad:
            self.assertFalse(ec._entry_ok(e), e)

    def test_world_is_loaded_lazily_once(self):
        m = _load("evo_career_lazy", os.path.join(HERE, "evo_career.py"))
        self.assertEqual(m._RP_CACHE, {"world": None, "cells": None})
        c = m.merged_config({"roleplay": PROPOSED})
        w = Career(cfg=c)
        r = m.compute(w.entries, c, now=w.t)
        m.export_doc(r, c)
        m.private_doc(r, c)
        self.assertIsNone(m._RP_CACHE["world"], "exports never read the 5 MB world file")
        self.assertIsNotNone(m._RP_CACHE["cells"])
        w1 = m.rp_world(c)
        self.assertIs(m.rp_world(c), w1)
        self.assertEqual(len(w1.cameras), len(ec.rp_world(ec.merged_config({"roleplay": PROPOSED})).cameras))
        self.assertIsNone(m.rp_world(m.merged_config({"roleplay": dict(PROPOSED, world="no_such_world.json")})))


# ------------------------------------------------------------------------------------------------ app path end to end
@unittest.skipUnless(HAVE_WORLD, "no eifel_world.json / eifel_cells.json next to this file")
class ApplyOnceTest(unittest.TestCase):
    """evo_actions.validate + apply_once with "pk:<private key>" (the drift app / the website's own items), the way
    deploy/evo-relay.py and the home website call it, on temp files."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="rp_apply_")
        names = ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "RP_SEEN", "RP_SPOTS")
        files = ("career_journal.jsonl", "career_ledger.jsonl", "career_config.json", "career_board.json",
                 "evo_private.json", "career.lock", "rp_seen_outside.json", "rp_refuel_spots.json")
        self.p = patch.multiple(ec, **{n: os.path.join(self.d, f) for n, f in zip(names, files)})
        self.p.start()
        self.t = ec._epoch("2026-12-20 15:00:00")
        ec.append_jsonl(ec.JOURNAL, [{"sig": f"run|{i}", "type": "run", "ts": ec.now_ts(self.t - 600), "kind": "TIMEATTACK",
                                      "aid": str(1000 + i), "sid": sid, "driver": name, "ms": 100000}
                                     for i, (sid, name) in enumerate(NAMES.items())])
        with open(ec.CONFIG, "w", encoding="utf-8") as f:
            json.dump({"roleplay": _deep(copy.deepcopy(PROPOSED), {"police": {"min_xp": 20}}),
                       "new_route": dict(ec.DEFAULTS["new_route"], money=5000),
                       "finish": dict(ec.DEFAULTS["finish"], money=0)}, f)

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.d, ignore_errors=True)

    def apply(self, who, action, params, ref, dt=60):
        self.t += dt
        op, payload = ea.validate(action, params)
        return ea.apply_once(ec, who, op, payload, ref=ref, now=self.t)

    def test_app_job_bust_and_cells_through_apply_once(self):
        pk_a, pk_b = ec.private_key(A), ec.private_key(B)
        c = ec.config()
        day = ec.local_day(self.t)
        job = R.make_jobs(ec.rp_world(c), c, day, R.driver_key_for(pk_a))[0]
        payload = Career.drive(job)
        msg = self.apply(ea.app_ref(pk_a), "rp_job", dict(payload, stars=None), "box|1|100")
        bd = expected_pay(c, job, payload["secs"], payload["km"])
        self.assertIn(f"€{bd['total']:,}", msg)
        again = self.apply(ea.app_ref(pk_a), "rp_job", dict(payload, stars=None), "box|1|100")
        self.assertEqual(again, msg)                              # a lost verdict: the stored message, no second pay
        ledger = ec.read_jsonl(ec.LEDGER)
        self.assertEqual([(e["type"], e["sid"], e.get("via")) for e in ledger], [("rp_job", A, "app")])
        with self.assertRaisesRegex(ValueError, "you already did that job"):
            self.apply(ea.app_ref(pk_a), "rp_job", dict(payload, stars=None), "box|2|101")
        self.apply(ea.app_ref(pk_b), "rp_fine", {"cam_id": CAM0, "kind": "fixed", "speed": 85, "limit": 50}, "box|3|102")
        msg = self.apply(ea.app_ref(pk_a), "rp_bust", {"target": "Bert", "target_pk": pk_b, "stars": 1}, "box|4|103")
        self.assertEqual(msg, "Bert pulled over (1 star): €150 for you")
        self.apply(ea.app_ref(pk_a), "rp_cells", {"cells": sorted(ec.rp_counted(c))[:20]}, "box|5|104")
        with open(ec.PRIVATE, encoding="utf-8") as f:
            priv = json.load(f)
        me = priv["players"][pk_a]
        self.assertEqual(me["money"], 5000 + bd["total"] + 150)
        self.assertEqual((me["roleplay"]["jobs"]["total"], me["roleplay"]["map"]["cells"], me["roleplay"]["police"]["busts"]),
                         (1, 20, 1))
        self.assertEqual(priv["players"][pk_b]["money"], 5000 - 320 - 300)     # 35 over: €320 (1 star), then the bust: €300
        self.assertIsInstance(priv["players"][pk_b]["roleplay"]["police"]["busted_last"], int)
        with open(ec.EXPORT, encoding="utf-8") as f:
            self.assertFalse(STEAM.search(f.read()))
        self.assertTrue(os.path.exists(ec.RP_SEEN))
        with self.assertRaisesRegex(ValueError, "no career"):
            self.apply(ea.app_ref("f" * 32), "rp_course", {"secs": 300, "events": 0}, "box|6|105")


if __name__ == "__main__":
    unittest.main()
