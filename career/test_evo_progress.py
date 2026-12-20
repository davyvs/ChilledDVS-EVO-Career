"""2026-12-20 (6.2) evo_progress.py: the P2 module tests (PROGRESSION2_SPEC 15, tests 1-16, plus the brief's extras:
a refund is not income, a warning keeps the clean count, a mid-day rules change, off = neutral, the frozen world).

Pure: no file is written. `Sim` is a small stand-in for evo_career.compute(): just enough engine state for P2 (people,
the rp state, pay rows) and the main-loop order of INTEGRATION_62 2.7 (fold with note and levels, EstDays see, P2 see
and its pay orders, expire; finish after the loop). The real EstDays comes from release62/shared/shared_block.py.
Run alone, at low priority: python -m unittest test_evo_progress -q
"""
import copy
import hashlib
import importlib.util
import json
import os
import random
import time
import unittest

import evo_progress as PG
import evo_rp

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.path.normpath(os.path.join(HERE, "..", "release62", "shared", "shared_block.py"))
CARS61 = os.path.normpath(os.path.join(HERE, "..", "release61", "cars61.json"))
SHARED = SHARED if os.path.exists(SHARED) else os.path.join(HERE, "shared_block.py")
CARS61 = CARS61 if os.path.exists(CARS61) else os.path.join(HERE, "cars61.json")
WORLD62 = os.path.join(HERE, "rp_world_62.json")
WORLD62_SHA = "77a3b876d81ae808dd833e2e26f70f83dde58b51d6d8d2f3382d3c46714a54bc"   # rp_world_62.json as written 2026-12-20 (6.2)


def _load_shared():
    if not os.path.exists(SHARED):
        return None
    spec = importlib.util.spec_from_file_location("shared_block_b4", SHARED)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SB = _load_shared()
T = PG._epoch
A, B, C, D = "<SID_A>", "<SID_B>", "<SID_C>", "<SID_D>"      # never a real Steam ID
START = "2027-01-02 18:00:00"
STEP_B = "2027-01-09 18:00:00"
SHOP = {"classes": {"street": {"name": "Street", "price": 5000}, "sports": {"name": "Sports", "price": 15000},
                    "super": {"name": "Super", "price": 40000}, "race": {"name": "Race", "price": 60000},
                    "formula": {"name": "Formula", "price": 100000}},
        "cars": [{"id": "m4", "name": "BMW M4 GT3 Evo", "class": "race"},
                 {"id": "golf", "name": "Volkswagen Golf R (Mk8)", "class": "street"},
                 {"id": "rs3", "name": "Audi RS 3 Sportback", "class": "sports"},
                 {"id": "a290", "name": "Alpine A290", "class": "street"}],
        "titles": [{"id": "night_owl", "name": "Night Owl", "price": 5000}]}
NAMES = {"BMW M4 GT3 Evo": "m4", "Volkswagen Golf R (Mk8)": "golf", "Audi RS 3 Sportback": "rs3", "Alpine A290": "a290"}


def cfg(step_b=False, real=None, rows=(), roleplay=True, **top):
    blk = {"enabled": True, "realism": True, "start": START,
           "changes": [{"from": START, "gates": {"licence_locks": False}}]}
    if step_b:
        blk["changes"].append({"from": STEP_B, "scenes": True, "profile": True, "xp_sources": True,
                               "loyalty_union": True})
    if real:
        blk["real"] = real
    blk["changes"] += list(rows)
    blk.update(top)
    c = {"race_min_finishers": 2, "progress": blk, "shop": copy.deepcopy(SHOP), "rent": {"pct": 1}}
    if roleplay:
        c["roleplay"] = {"enabled": True, "licence": {"enabled": True, "points": 12}}
    return c


def piece(car, frm, to, km, **kw):
    x = {"car": car, "from": T(frm), "to": T(to), "mv": int(T(to) - T(frm)), "id": "", "km": km}
    x.update(kw)
    return x


class Sim:
    """evo_career.compute() reduced to what P2 reads. Entries are folded in (ts, seq, sig) order."""

    def __init__(self, c, hooks=None, rented=None, voided=None, fake=None):
        self.c = c
        self.people, self.rows = {}, []
        self.best = {}
        self.est = SB.EstDays(SB.shared_rules({}, None), PG._local_day) if SB else None
        self.rented = rented or {}          # sid -> [(car id, from, to)]
        self.voided = voided or set()       # sigs of fines the engine voids (event or warning)
        self.fake = fake or {}              # sid -> [(from, to)]
        h = {"local_day": PG._local_day, "est": self.est,
             "registered_ids": self._reg, "resolve": lambda n: NAMES.get(n, ""),
             "fine_voided": lambda e: e.get("sig") in self.voided,
             "fake_plate": lambda sid, t: any(a <= t < b for a, b in self.fake.get(sid, ())),
             "job_stops": lambda e: {"villages": ["Adenau", "Nürburg"], "tb": 0}}
        h.update(hooks or {})
        self.F = PG.Fold(c, self.people, h)

    def _reg(self, p, t):
        ids = set(p["cars"])
        if p.get("starter"):
            ids.add(p["starter"])
        for cid, a, b in self.rented.get(p["sid"], ()):
            if a <= t < b:
                ids.add(cid)
        return ids

    def person(self, sid, name=None):
        p = self.people.get(sid)
        if p is None:
            p = self.people[sid] = {"sid": sid, "driver": name or ("driver_" + sid.strip("<>").split("_")[-1].lower()),
                                    "money": 0, "xp": 0, "routes": {}, "pbs": 0, "records": 0, "medals": {},
                                    "records_held": 0, "cars": {}, "starter": None, "titles": [], "title": "",
                                    "plate": "", "days": set(), "chapters": {}, "medal_money": 0, "cars_got": 0,
                                    "name_ts": "x"}
        return p

    def rp(self, p):
        if p.get("rp") is None:
            p["rp"] = {"cells": set(), "tiers": {}, "cars": [], "jobs": {}, "jobs_n": 0, "fines_n": 0,
                       "busts_n": 0, "lic": None}
        return p["rp"]

    def pay(self, p, ts, what, route, money, xp, src=None, real=None):
        p["money"] += money
        p["xp"] += xp
        self.rows.append({"sid": p["sid"], "at": ts, "what": what, "route": route, "money": money, "xp": xp,
                          "real": real, "src": src})
        if money > 0:
            self.F.money_in(p, ts, route, money, src)

    def fold(self, e, day):
        typ, ts, t = e["type"], e["ts"], T(e["ts"])
        sid = e.get("sid")
        touched = set()
        if typ == "run":
            p = self.person(sid)
            p["days"].add(day)
            rk = f'{e["kind"]}:{e["aid"]}'
            mine = (p["routes"].get(rk) or {}).get("ms")
            others = [v for s, v in self.best.get(rk, {}).items() if s != sid]
            if mine is not None and e["ms"] < mine:
                p["pbs"] += 1
            if others and e["ms"] < min(others) and (mine is None or mine > min(others)):
                p["records"] += 1
            if mine is None or e["ms"] < mine:
                p["routes"][rk] = {"name": e.get("route", "Route " + str(e["aid"])), "ms": e["ms"], "at": ts}
                self.best.setdefault(rk, {})[sid] = e["ms"]
            money, xp = e.get("_pay", 120), e.get("_xp", 5)
            self.pay(p, ts, "finish", e.get("route", ""), money, xp)
            self.F.note(p, "run", t, day, money, xp, {"t0": t - e["ms"] / 1000, "what": "finish",
                                                      "route": e.get("route", "")})
            touched.add(sid)
        elif typ == "race":
            fin = [q for q in e["players"] if q["status"] == "finished"]
            for q in e["players"]:
                p = self.person(q["sid"])
                if q["status"] == "finished" and len(fin) >= 2:
                    money = 100 * sum(1 for o in e["players"] if o["pos"] > q["pos"])
                    self.pay(p, ts, "race", "Race", money, 5)
                    self.F.note(p, "race", t, day, money, 5, {"what": "race", "route": "Race"})
                touched.add(q["sid"])
        elif typ == "drag":
            p = self.person(sid)
            self.pay(p, ts, "drag duel won", "Drag", 250, 5)
            self.F.note(p, "drag", t, day, 250, 5, {"what": "drag duel won", "route": "Drag"})
            touched.add(sid)
        elif typ == "rp_job":
            p = self.person(sid)
            s = self.rp(p)
            if e["job_id"] not in s["jobs"]:
                te, t0 = e.get("t_end", t), e.get("t_start", t - 600)
                s["jobs"][e["job_id"]] = {"pay": e["pay"], "kind": e.get("kind", "delivery"), "t_end": te, "t_start": t0}
                s["jobs_n"] += 1
                xp = self.F.xp_for("job", day)
                self.pay(p, ts, "job", "Job", e["pay"], xp)
                self.F.note(p, "job", te, day, e["pay"], xp, {"t0": t0, "what": "job", "route": "Job"})
                touched.add(sid)
        elif typ == "rp_bust":
            p, q = self.person(sid), self.person(e["target"])
            s, qs = self.rp(p), self.rp(q)
            if qs["lic"] is None:
                qs["lic"] = evo_rp.Licence(self.c.get("roleplay"))
            qs["lic"].fine(e.get("points", 0), day)
            s["busts_n"] += 1
            xp = self.F.xp_for("bust", day)
            self.pay(p, ts, "police bust", "Police", e.get("officer_pay", 300), xp)
            self.F.note(p, "bust", t, day, e.get("officer_pay", 300), xp, {"what": "police bust", "route": "Police"})
            touched.add(sid)
        elif typ == "rp_fine":
            p = self.person(sid)
            s = self.rp(p)
            if e.get("sig") not in self.voided:
                s["fines_n"] += 1
                if e.get("points"):
                    if s["lic"] is None:
                        s["lic"] = evo_rp.Licence(self.c.get("roleplay"))
                    s["lic"].fine(e["points"], day)
        elif typ == "rp_course":
            p = self.person(sid)
            s = self.rp(p)
            if s["lic"] is None:
                s["lic"] = evo_rp.Licence(self.c.get("roleplay"))
            s["lic"].course_passed(day)
        elif typ == "rp_cells":
            p = self.person(sid)
            self.rp(p)["cells"].update(e["cells"])
            for tier in e.get("tiers") or []:
                self.rp(p)["tiers"][str(tier)] = {"pct": tier}
            touched.add(sid)
        elif typ == "buy":
            p = self.person(sid)
            p["cars"][e["car"]] = 1000
            p["cars_got"] += 1
            touched.add(sid)
        elif typ == "medal":
            p = self.person(sid)
            p["medals"][e["rk"]] = {"tier": e["tier"]}
            p["medal_money"] += 1
            touched.add(sid)
        elif typ == "held":
            p = self.person(sid)
            p["records_held"] = e["n"]
            touched.add(sid)
        return touched

    def run(self, entries, now=None):
        es = sorted(entries, key=lambda e: (e["ts"], e.get("seq", 0), e.get("sig", "")))
        for e in es:
            day = e["ts"][:10]
            touched = self.fold(e, day)
            self.F.levels(sorted(touched), e["ts"])
            if self.est is not None:
                self.est.see(e, T(e["ts"]), PG._due(e), day)
            for o in self.F.see(e, day, self.people.get(e.get("sid"))) or []:
                self.pay(self.person(o["sid"]), e["ts"], o["what"], o["route"], o["money"], o["xp"],
                         src=o["src"], real=o.get("real"))
            self.F.expire(T(e["ts"]))
        self.result = {"people": self.people}
        self.F.finish(self.result, T(now) if now else (T(es[-1]["ts"]) + 60 if es else T(START)))
        return self

    def real_rows(self, sid=None):
        return [r for r in self.rows if r["src"] == "realism" and (sid is None or r["sid"] == sid)]


def warm(sid, ts_from, ts_to, km=25.0, car="BMW M4 GT3 Evo", at=None, **kw):
    """A car_use entry with one rules-on piece."""
    return {"type": "car_use", "sid": sid, "ts": at or ts_to, "pieces": [piece(car, ts_from, ts_to, km, **kw)]}


def run_e(sid, ts, aid=12, ms=251300, pay=550, xp=15, kind="TIMEATTACK", **kw):
    e = {"type": "run", "sid": sid, "ts": ts, "kind": kind, "aid": aid, "ms": ms, "_pay": pay, "_xp": xp,
         "route": "Adenau Bergab"}
    e.update(kw)
    return e


def owner(sim, sid, car="m4"):
    sim.person(sid)["cars"][car] = 60000


class RealismMoney(unittest.TestCase):
    def test_01_rounding(self):
        self.assertEqual((550 * 150 + 500) // 1000, 83)
        self.assertEqual((15 * 150 + 500) // 1000, 2)
        sim = Sim(cfg())
        owner(sim, A)
        sim.run([warm(A, "2027-01-03 20:00:00", "2027-01-03 20:13:00", km=25),
                 run_e(A, "2027-01-03 20:14:05"),
                 warm(A, "2027-01-03 20:13:00", "2027-01-03 20:20:00", km=5, at="2027-01-03 20:20:30")])
        rows = sim.real_rows(A)
        self.assertEqual(len(rows), 1)
        it = rows[0]["real"]["for"][0]
        self.assertEqual((it["pm"], it["money"], it["xp"]), (150, 83, 2))
        self.assertEqual(it["parts"], ["car", "licence", "clean"])
        self.assertEqual(rows[0]["what"], "Realism bonus · 1 pay · car, licence, no fines")
        self.assertEqual(rows[0]["route"], "Realism")

    def test_02_never_negative(self):
        for base in (0, -50):
            sim = Sim(cfg())
            owner(sim, A)
            sim.run([warm(A, "2027-01-03 20:00:00", "2027-01-03 20:20:00", km=30),
                     run_e(A, "2027-01-03 20:14:05", pay=base, xp=0),
                     warm(A, "2027-01-03 20:20:00", "2027-01-03 20:25:00", km=3)])
            self.assertEqual(sim.real_rows(), [])
            self.assertTrue(all(r["money"] >= 0 and r["xp"] >= 0 for r in sim.rows if r["src"]))
        sim = Sim(cfg())                                             # control: the same drive with a real pay has a row
        owner(sim, A)
        sim.run([warm(A, "2027-01-03 20:00:00", "2027-01-03 20:20:00", km=30), run_e(A, "2027-01-03 20:14:05"),
                 warm(A, "2027-01-03 20:20:00", "2027-01-03 20:25:00", km=3)])
        self.assertEqual(len(sim.real_rows()), 1)

    def test_03_caps_and_day_boundary(self):
        c = cfg(real={"car": 100, "licence": 100, "clean": 100})        # 300, cut to max_pm 200
        sim = Sim(c)
        owner(sim, A)
        es = [warm(A, "2027-01-03 19:00:00", "2027-01-03 19:20:00", km=30)]
        for i in range(8):        # 8 x 1,000 base at 20 % = 8 x 200 = 1,600 > 1,000 cap
            es.append(run_e(A, f"2027-01-03 19:2{i}:00", aid=100 + i, pay=1000, xp=100))
        es.append(warm(A, "2027-01-03 19:20:00", "2027-01-03 19:30:00", km=2))
        sim.run(es)
        rows = sim.real_rows(A)
        self.assertEqual(sum(r["money"] for r in rows), 1000)
        self.assertEqual(sum(r["xp"] for r in rows), 30)
        items = [x for r in rows for x in r["real"]["for"]]
        self.assertTrue(all(x["pm"] == 200 for x in items))
        self.assertTrue(rows[-1]["real"]["capped"])
        # a pay at 23:59 decided at 00:08 counts against the day of 23:59
        sim = Sim(c)
        owner(sim, A)
        es = [warm(A, "2027-01-03 23:30:00", "2027-01-03 23:50:00", km=30)]
        for i in range(4):
            es.append(run_e(A, f"2027-01-03 23:5{i}:00", aid=200 + i, pay=1000, xp=0))
        es.append(run_e(A, "2027-01-03 23:59:00", aid=300, pay=1000, xp=0))
        es.append(warm(A, "2027-01-03 23:50:00", "2027-01-04 00:07:00", km=3, at="2027-01-04 00:08:00"))
        es.append(run_e(A, "2027-01-04 00:09:00", aid=301, pay=1000, xp=0))
        es.append(warm(A, "2027-01-04 00:07:00", "2027-01-04 00:15:00", km=3, at="2027-01-04 00:16:00"))
        sim.run(es)
        for_day = {}
        for r in sim.real_rows(A):
            for x in r["real"]["for"]:
                for_day[x["at"][:10]] = for_day.get(x["at"][:10], 0) + x["money"]
        self.assertEqual(for_day["2027-01-03"], 1000)       # the 23:59 pay is cut by the 3rd's cap
        self.assertEqual(for_day["2027-01-04"], 200)        # the new day starts empty

    def test_04_car_gate(self):
        def one(setup, rows=(), car="BMW M4 GT3 Evo", day="2027-01-03"):
            sim = Sim(cfg(rows=rows), rented={A: [("m4", T(day + " 10:00:00"), T(day + " 23:59:59"))]}
                      if setup == "rented" else None)
            if setup == "own":
                owner(sim, A)
            elif setup == "starter":
                sim.person(A)["starter"] = "m4"
            sim.run([warm(A, day + " 20:00:00", day + " 20:20:00", km=30, car=car),
                     run_e(A, day + " 20:14:05"),
                     warm(A, day + " 20:20:00", day + " 20:25:00", km=3, car=car)])
            rows_ = sim.real_rows(A)
            return rows_[0]["real"]["for"][0] if rows_ else None
        for s in ("own", "starter", "rented"):
            self.assertEqual(one(s)["parts"], ["car", "licence", "clean"], s)
        self.assertIsNone(one("borrowed"))                                  # the whole bonus 0: no row
        self.assertIsNone(one("own", car="Unknown Kart 9000"))              # unknown = off = 0
        gate_off = [{"from": "2027-01-05", "real": {"car_gate": False}}]
        self.assertIsNone(one("borrowed", rows=gate_off, day="2027-01-04"))  # before its date: unchanged
        it = one("borrowed", rows=gate_off, day="2027-01-05")
        self.assertEqual((it["pm"], it["parts"]), (100, ["licence", "clean"]))   # additive from its date only


class RealismParts(unittest.TestCase):
    def _lic(self, entries, at="2027-01-12 20:14:05"):
        sim = Sim(cfg())
        owner(sim, A)
        sim.run(list(entries) + [warm(A, at[:10] + " 20:00:00", at[:10] + " 20:20:00", km=30), run_e(A, at),
                                 warm(A, at[:10] + " 20:20:00", at[:10] + " 20:25:00", km=3)])
        rows = sim.real_rows(A)
        last = [x for r in rows for x in r["real"]["for"] if x["at"] == at]
        return "licence" in last[0]["parts"], sim

    def test_05_licence(self):
        fine12 = {"type": "rp_fine", "sid": A, "ts": "2027-01-03 12:00:00", "points": 12, "sig": "f12"}
        fine11 = dict(fine12, points=11, sig="f11")
        self.assertTrue(self._lic([fine11])[0])                    # 1 point left: on
        self.assertFalse(self._lic([fine12], at="2027-01-03 20:14:05")[0])   # 0 points: off
        days = [warm(A, f"2027-01-0{d} 10:00:00", f"2027-01-0{d} 10:20:00", km=6) for d in (4, 5, 6, 7)]
        self.assertFalse(self._lic([fine12] + days, at="2027-01-08 20:14:05")[0])   # 4 clean days: not yet
        days5 = days + [warm(A, "2027-01-08 10:00:00", "2027-01-08 10:20:00", km=6)]
        self.assertTrue(self._lic([fine12] + days5, at="2027-01-09 20:14:05")[0])  # 5 clean days: back
        refine = dict(fine12, ts="2027-01-06 12:00:00", points=1, sig="f1")      # a fine restarts the count
        self.assertFalse(self._lic([fine12, refine] + days5, at="2027-01-09 20:14:05")[0])
        course = {"type": "rp_course", "sid": A, "ts": "2027-01-03 15:00:00"}
        self.assertTrue(self._lic([fine12, course], at="2027-01-03 20:14:05")[0])   # the course: at once

    def _clean(self, mid, pay_at="2027-01-03 20:14:05", sim_kw=None, extra=()):
        """Piece 1 (19:30-19:50, 15 km), then `mid` pieces, then the pay covered by the last piece."""
        sim = Sim(cfg(), **(sim_kw or {}))
        owner(sim, A)
        es = [warm(A, "2027-01-03 19:30:00", "2027-01-03 19:50:00", km=15)] + list(mid) + list(extra)
        es += [run_e(A, pay_at), warm(A, "2027-01-03 20:13:00", pay_at, km=0.5, at="2027-01-03 20:17:00")]
        sim.run(es)
        it = [x for r in sim.real_rows(A) for x in r["real"]["for"]]
        return "clean" in it[0]["parts"] if it else None, sim

    def test_06_no_fines(self):
        p2 = lambda km=4.49, **kw: warm(A, "2027-01-03 19:55:00", "2027-01-03 20:12:00", km=km, **kw)  # noqa: E731
        self.assertFalse(self._clean([p2(km=4.49)])[0])          # 15 + 4.49 + 0.5 = 19.99
        on, sim = self._clean([p2(km=4.5)])                      # 15 + 4.5 + 0.5 = 20.0
        self.assertTrue(on)
        fine = {"type": "rp_fine", "sid": A, "ts": "2027-01-03 19:52:00", "sig": "fx", "points": 0}
        self.assertFalse(self._clean([p2(km=10)], extra=[fine])[0])                     # a fine restarts
        self.assertTrue(self._clean([p2(km=10)], extra=[fine], sim_kw={"voided": {"fx"}})[0])  # voided: not a fine
        self.assertTrue(self._clean([p2(km=10, sil=180)])[0])
        self.assertFalse(self._clean([p2(km=10, sil=181)])[0])   # silence restarts at the piece's from
        self.assertFalse(self._clean([p2(km=10, unc=[T("2027-01-03 20:00:00")])])[0])
        off = warm(A, "2027-01-03 19:50:00", "2027-01-03 19:54:00", km=3, rules=False, at="2027-01-03 19:54:30")
        self.assertFalse(self._clean([off, p2(km=10)])[0])       # a rules-off piece restarts at its to
        fake = {A: [(T("2027-01-03 19:00:00"), T("2027-01-03 19:51:00"))]}
        self.assertFalse(self._clean([p2(km=4.5)], sim_kw={"fake": fake})[0])    # its km never bank
        fit = {"type": "fake_plate", "sid": A, "ts": "2027-01-03 19:52:00", "on": True}
        self.assertFalse(self._clean([p2(km=10)], extra=[fit])[0])               # switching it on restarts
        # event km never bank; km banked before a late activity line are never removed
        ev = {"type": "activity", "sid": A, "ts": "2027-01-03 19:30:00", "end": "2027-01-03 19:49:00",
              "kind": "TIMEATTACK", "seen": "2027-01-03 19:49:30"}
        self.assertFalse(self._clean([p2(km=10)], extra=[ev])[0])                # known before the piece: excluded
        late = dict(ev, seen="2027-01-03 21:00:00")
        self.assertTrue(self._clean([p2(km=10)], extra=[late])[0])               # arrived later: stays banked

    def test_06b_warning_keeps_clean_count(self):
        warn = {"type": "rp_fine", "sid": A, "ts": "2027-01-03 19:52:00", "sig": "w1", "points": 0}
        self.assertTrue(self._clean([warm(A, "2027-01-03 19:55:00", "2027-01-03 20:12:00", km=10)], extra=[warn],
                                    sim_kw={"voided": {"w1"}})[0])

    def test_07_topup_rows(self):
        c = cfg()
        sim = Sim(c)
        owner(sim, A)
        sim.run([run_e(A, "2027-01-03 20:14:05")])                 # no covering piece: no row
        self.assertEqual(sim.real_rows(), [])
        es = [warm(A, "2027-01-03 19:30:00", "2027-01-03 20:00:00", km=30),
              run_e(A, "2027-01-03 20:10:00", aid=1), run_e(A, "2027-01-03 20:12:00", aid=2),
              warm(A, "2027-01-03 20:00:00", "2027-01-03 20:13:00", km=5, at="2027-01-03 20:14:00")]
        sim = Sim(c)
        owner(sim, A)
        sim.run(es)
        rows = sim.real_rows(A)
        self.assertEqual(len(rows), 1)                              # two pays in one step: one row, n 2
        self.assertEqual(rows[0]["real"]["n"], 2)
        self.assertEqual(rows[0]["at"], "2027-01-03 20:14:00")      # at the piece's fold
        self.assertEqual(rows[0]["money"], sum(x["money"] for x in rows[0]["real"]["for"]))
        sim2 = Sim(c)
        owner(sim2, A)
        sim2.run(copy.deepcopy(es))
        self.assertEqual(sim2.real_rows(), rows)                    # a recompute writes the same rows
        # pending pays expire after 36 h of fold time
        sim3 = Sim(c)
        owner(sim3, A)
        sim3.run([run_e(A, "2027-01-03 20:10:00"), warm(A, "2027-01-05 09:00:00", "2027-01-05 09:30:00", km=30),
                  warm(A, "2027-01-03 20:09:00", "2027-01-03 20:11:00", km=1, at="2027-01-05 09:31:00")])
        self.assertEqual(sim3.real_rows(), [])
        self.assertEqual(sim3.result["progress"]["stats"]["expired"], 1)
        # a fine with a hit time after t does not remove the part
        late_fine = {"type": "rp_fine", "sid": A, "ts": "2027-01-03 20:13:30", "sig": "fz", "points": 0}
        sim4 = Sim(c)
        owner(sim4, A)
        sim4.run(es + [late_fine])
        self.assertTrue(all("clean" in x["parts"] for r in sim4.real_rows() for x in r["real"]["for"]))

    def test_08_property_arrival_orders(self):
        """Ledger entries (car_use, rp_fine, drift) are appended at arrival; activity lines arrive late (seen).
        Appending never removes or changes a row shown earlier, nor lowers a wallet or XP."""
        for seed in range(8):
            rnd = random.Random(seed)
            base = "2027-01-03 "
            pays = [run_e(A, base + f"20:{10 + 3 * i:02d}:00", aid=i, pay=rnd.choice([120, 550, 900]))
                    for i in range(5)]
            events = []
            for i in range(6):
                a = 9 + 4 * i
                events.append(("piece", piece("BMW M4 GT3 Evo", base + f"20:{a:02d}:00", base + f"20:{a + 4:02d}:00",
                                              rnd.choice([2.0, 6.0, 9.5]), unc=[] if rnd.random() < 0.8 else
                                              [T(base + f"20:{a + 1:02d}:00")])))
            events.append(("fine", None))
            events.append(("act", None))
            events.append(("drift", None))
            rnd.shuffle(events)
            arrived, prev_rows, prev_money = [], None, None
            for k, (kind, pc) in enumerate(events):
                at = f"2027-01-03 21:{k:02d}:00"
                if kind == "piece":
                    arrived.append({"type": "car_use", "sid": A, "ts": at, "pieces": [pc]})
                elif kind == "fine":
                    arrived.append({"type": "rp_fine", "sid": A, "ts": at, "ref": f"box|x|{int(T(base + '20:20:00'))}",
                                    "sig": "fp", "points": 0})
                elif kind == "act":
                    arrived.append({"type": "activity", "sid": A, "ts": base + "20:11:00", "end": base + "20:16:00",
                                    "kind": "TIMEATTACK", "seen": at})
                else:
                    arrived.append({"type": "drift", "sid": A, "ts": at, "runs": [
                        {"t0": T(base + "20:30:00"), "t1": T(base + "20:30:30"), "score": 1, "ang": 40, "slip": 30,
                         "vmax": 90, "sq": "1:1"}]})
                sim = Sim(cfg())
                owner(sim, A)
                sim.run(pays + copy.deepcopy(arrived), now="2027-01-03 23:00:00")
                rows = [r for r in sim.rows]
                if prev_rows is not None:
                    for r in prev_rows:
                        self.assertIn(r, rows, f"seed {seed} step {k}: a shown row changed")
                    self.assertGreaterEqual(sim.people[A]["money"], prev_money)
                prev_rows, prev_money = rows, sim.people[A]["money"]
            self.assertTrue(any(r["src"] == "realism" for r in prev_rows), f"seed {seed}: the property ran on no row")

    def test_refund_is_not_income(self):
        c = cfg(step_b=True)
        sim = Sim(c)
        p = sim.person(A)
        sim.run([run_e(A, "2027-01-10 20:00:00", pay=500)])
        sim.F.money_in(p, "2027-01-10 21:00:00", "Police", 2500, "refund")
        sim.F.money_in(p, "2027-01-10 21:00:00", "Job", 300, None)
        sim.F.finish(sim.result, T("2027-01-10 22:00:00"))
        inc = dict((b, m) for b, m in sim.result["progress"]["people"][A]["inc"])
        self.assertEqual(inc, {"driving": 500, "jobs": 300})
        dims = PG.private(sim.result, c, A, T("2027-01-10 22:00:00"))["dims"]["economic"]["income_30"]
        self.assertNotIn("police", [x["src"] for x in dims])


class Rules(unittest.TestCase):
    def test_09_rules_never_raise(self):
        bad = [None, 5, "x", [], {"progress": "x"}, {"progress": {"changes": "x"}},
               {"progress": {"start": "soon", "real": {"car": "high", "max_pm": 9999, "clean_km": -3},
                             "xp": [], "open": {"zz": 2, "drift": "x"}, "levels": {"ta": {"levels": "x"},
                                                                                     "jobs": {"levels": [{"name": "A", "any": [[["bogus", 3]]]}]}},
                             "texts": {"a": "x" * 500, "b": 3}, "changes": [5, {"from": "tomorrow"}, {"from": START, "real": {"car": None}},
                                                                             {"from": "2027-02-01", "scenes": False}]}}]
        for c in bad:
            r = PG.rules(c, "2027-01-05")
            self.assertIsInstance(r, dict)
            PG.rules_doc(c if isinstance(c, dict) else {}, T("2027-01-05 10:00:00"))
            PG.on(c, "scenes", None)
            PG.xp_for(c, "job", None)
            PG.licence_locks(c, "2027-01-05")
            PG.scene_titles(c)
        r = PG.rules(bad[-1], None)
        w = " | ".join(r["_warnings"])
        for frag in ("start must be", "real.car must be a number", "real.max_pm 9999 is outside", "real.clean_km",
                     "open.zz", "unknown metric bogus", "texts.a cut", "dated row 1 ignored", "dated row 2 ignored"):
            self.assertIn(frag, w)
        self.assertEqual(r["real"]["max_pm"], 200)                  # review 20/12: spec 5.2 cap
        self.assertEqual(r["real"]["clean_km"], 1)
        doc = PG.rules_doc(dict(bad[-1]["progress"], enabled=True) and {"progress": dict(bad[-1]["progress"], enabled=True)},
                           T("2027-01-05 10:00:00"))
        self.assertGreater(doc["warnings"], 5)

    def test_mid_day_rules_change(self):
        c = cfg()
        self.assertEqual(PG.rules(c, "2027-01-05")["real"]["clean_km"], 20)
        c["progress"]["real"] = {"clean_km": 30}                   # the same dict, changed in place, same day
        self.assertEqual(PG.rules(c, "2027-01-05")["real"]["clean_km"], 30)
        c2 = cfg(real={"clean_km": 25})
        self.assertEqual(PG.rules(c2, "2027-01-05")["real"]["clean_km"], 25)
        # the next compute uses the new rules
        sim = Sim(c)
        self.assertEqual(sim.F._r("2027-01-05")["real"]["clean_km"], 30)

    def test_switches_latch_and_dates(self):
        c = cfg(step_b=True, rows=[{"from": "2027-02-01 00:00:00", "scenes": False}])
        self.assertTrue(PG.on(c, "scenes", "2027-02-05"))
        self.assertFalse(PG.on(c, "scenes", "2027-01-09 17:59:59"))
        self.assertTrue(PG.on(c, "scenes", "2027-01-09 18:00:00"))
        self.assertTrue(PG.on(c, "scenes", "2027-01-09"))           # a day-keyed call: the row's whole day
        self.assertIn("switch parts off", " ".join(PG.rules(c)["_warnings"]))
        undated = cfg(step_b=True)
        undated["progress"]["realism"] = False                         # an undated switch-off after start
        self.assertTrue(PG.on(undated, "realism", "2027-01-05"))
        self.assertGreater(PG.rules_doc(undated, T("2027-01-05 10:00:00"))["warnings"], 0)
        self.assertEqual(PG.xp_for(c, "job", "2027-01-08"), 0)
        self.assertEqual(PG.xp_for(c, "job", "2027-01-09"), 10)
        self.assertEqual(PG.part_pm(c, "car", "2027-01-01"), 0)
        self.assertEqual(PG.part_pm(c, "car", "2027-01-03"), 50)

    def test_off_is_neutral(self):
        for blk in ({}, {"enabled": False, "start": ""}, {"enabled": True, "start": ""}):
            c = {"progress": blk}
            self.assertFalse(PG.live(c, T("2027-03-01 00:00:00")))
            self.assertFalse(PG.on(c, "realism", None))
            self.assertEqual(PG.part_pm(c, "car", None), 0)
            self.assertEqual(PG.xp_for(c, "job", None), 0)
            self.assertTrue(PG.licence_locks(c, "2027-03-01"))
            self.assertEqual(PG.scene_titles(c), [])
            self.assertIsNone(PG.private({"people": {}}, c, A, T("2027-03-01 00:00:00")))
            self.assertIsNone(PG.public_doc({"people": {}}, c, T("2027-03-01 00:00:00")))
            self.assertEqual(PG.public_card({"people": {}}, c, A), [])
            self.assertEqual(PG.config_diff_rows({"people": {}}, {"people": {}}, {}), [])
        self.assertIsNone(PG.rules_doc({"progress": {"enabled": False, "start": ""}}, T("2027-03-01 00:00:00")))
        off = Sim({"race_min_finishers": 2, "shop": copy.deepcopy(SHOP), "progress": {"enabled": True, "start": ""}})
        owner(off, A)
        off.run([warm(A, "2027-01-03 20:00:00", "2027-01-03 20:20:00", km=30), run_e(A, "2027-01-03 20:14:05"),
                 warm(A, "2027-01-03 20:20:00", "2027-01-03 20:25:00", km=3)])
        self.assertEqual(sorted(off.result), ["people"])               # finish adds no key while off
        self.assertEqual([r["src"] for r in off.rows], [None])        # and no row but the base pay
        self.assertIsNotNone(PG.rules_doc({"progress": {"enabled": True, "start": ""}}, T("2027-03-01 00:00:00")))
        # pays before start never make a row, even when the module runs
        sim = Sim(cfg())
        owner(sim, A)
        sim.run([warm(A, "2027-01-02 17:00:00", "2027-01-02 17:40:00", km=30), run_e(A, "2027-01-02 17:30:00"),
                 warm(A, "2027-01-02 17:40:00", "2027-01-02 17:45:00", km=2)])
        self.assertEqual(sim.real_rows(), [])

    def test_45_zero_points_not_suspended(self):
        c = cfg()
        self.assertTrue(PG.licence_locks(c, "2027-01-01"))          # before start: 6.1 locks
        self.assertFalse(PG.licence_locks(c, "2027-01-02 18:00:00"))
        self.assertFalse(PG.licence_locks(c, "2027-01-04"))
        sim = Sim(c)
        owner(sim, A)
        sim.run([{"type": "rp_fine", "sid": A, "ts": "2027-01-03 12:00:00", "points": 12, "sig": "z"},
                 warm(A, "2027-01-03 13:00:00", "2027-01-03 13:20:00", km=6)], now="2027-01-03 14:00:00")
        me = PG.private(sim.result, c, A, T("2027-01-03 14:00:00"))
        lic = me["realism"]["parts"][1]
        self.assertFalse(lic["on"])
        self.assertTrue(lic["text"].startswith("0/12 points · back after 5 clean driving days (0 of 5)"))
        self.assertNotIn("suspend", json.dumps(me).lower())


class Levels(unittest.TestCase):
    def jobs(self, sid, n, start="2027-01-10 10:00:00", kinds=("delivery",), villages=None):
        out = []
        t0 = T(start)
        for i in range(n):
            e = {"type": "rp_job", "sid": sid, "ts": PG._ts_of(t0 + 900 * i), "job_id": f"j{sid}{start}{i}", "pay": 300,
                 "kind": kinds[i % len(kinds)], "t_end": t0 + 900 * i, "t_start": t0 + 900 * i - 600,
                 "route_km": 10, "seen_km": 11, "tb": 50 if i % 2 else 0}
            if villages is not None:
                e["villages"] = villages[i % len(villages)]
            out.append(e)
        return out

    def test_10_levels(self):
        c = cfg(step_b=True)
        sim = Sim(c)
        sim.run(self.jobs(A, 10))
        lv = sim.result["progress"]["people"][A]["lv"]
        self.assertEqual(lv["jobs"][0], 1)                         # Courier: 10 paid jobs
        self.assertIn("sc_jobs_1", sim.people[A]["titles"])
        self.assertEqual(lv["jobs"][1], "2027-01-10")
        # since = the local day of the completing entry's due time (seen)
        es = self.jobs(B, 10, start="2027-01-10 22:00:00")
        es[-1]["seen"] = "2027-01-11 00:30:00"
        sim = Sim(c)
        sim.run(es)
        self.assertEqual(sim.result["progress"]["people"][B]["lv"]["jobs"][1], "2027-01-11")
        # DNF: police Cadet by 60 duty minutes (the other set) or by a bust
        sim = Sim(c)
        sim.person(C)
        sim.run([{"type": "car_use", "sid": C, "ts": "2027-01-10 12:00:00",
                  "pieces": [piece("Audi RS 3 Sportback", "2027-01-10 11:00:00", "2027-01-10 11:30:00", 20, duty=1800),
                             piece("Audi RS 3 Sportback", "2027-01-10 11:30:00", "2027-01-10 12:00:00", 20, duty=1800)]}])
        self.assertEqual(sim.result["progress"]["people"][C]["lv"]["police"][0], 1)
        # before step B nothing latches; scenes_frozen stops new levels
        sim = Sim(c)
        sim.run(self.jobs(A, 10, start="2027-01-08 10:00:00"))
        self.assertNotIn("jobs", sim.result["progress"]["people"][A]["lv"])
        frozen = cfg(step_b=True, rows=[{"from": "2027-01-10", "scenes_frozen": True}])
        sim = Sim(frozen)
        sim.run(self.jobs(A, 10))
        self.assertNotIn("jobs", sim.result["progress"]["people"][A]["lv"])
        # a threshold raised later keeps the levels already reached; new ones need the new number
        raised = cfg(step_b=True, rows=[{"from": "2027-01-11", "levels": {"jobs": {"levels": [
            {"name": "Courier", "any": [[["jobs", 20]]]}, {"name": "Route Pro", "any": [[["jobs", 50]]]},
            {"name": "Dispatcher", "any": [[["jobs", 150]]]}]}}}])
        sim = Sim(raised)
        sim.run(self.jobs(A, 10) + self.jobs(B, 12, start="2027-01-11 10:00:00"))
        self.assertEqual(sim.result["progress"]["people"][A]["lv"]["jobs"][0], 1)
        self.assertNotIn("jobs", sim.result["progress"]["people"][B]["lv"])
        # an unknown metric makes its set unmeetable without raising
        unk = cfg(step_b=True, rows=[{"from": "2027-01-09", "levels": {"jobs": {"levels": [
            {"name": "Courier", "any": [[["jobs_by_moon", 1]], [["jobs", 10]]]}]}}}])
        sim = Sim(unk)
        sim.run(self.jobs(A, 3))
        self.assertNotIn("jobs", sim.result["progress"]["people"][A]["lv"])
        self.assertIn("unknown metric jobs_by_moon", " ".join(PG.rules(unk)["_warnings"]))
        # open limits: Meets L2 is not evaluated in 6.2
        sim = Sim(c)
        for s in (A, B, C, D):
            sim.person(s)
        sim.run([])
        for i in range(4):
            sim.F.event_done({"id": f"ev{i}", "kind": "meet", "scope": "open", "organizer": A if i < 2 else B,
                              "crew": "", "attendees": [C, D], "guests": [C, D], "held": True,
                              "t": T(f"2027-01-1{i} 21:00:00")})
        sim.F.finish(sim.result, T("2027-01-15 00:00:00"))
        pp = sim.result["progress"]["people"]
        self.assertEqual(pp[C]["lv"]["meets"][0], 1)               # Meet Goer: 4 attended of 2 organisers
        self.assertNotIn("meets", pp[A]["lv"])                     # Organizer (L2) is closed in 6.2

    def test_11_satisfiable(self):
        with open(CARS61, encoding="utf-8") as f:
            cars = json.load(f)["cars"]
        classes = {x["class"] for x in cars}
        self.assertEqual(classes, set(PG.CLASS_ORDER))
        self.assertGreaterEqual(len(cars), 35)                     # Curator: 35 models across all 5 classes
        tiers = [x["pct"] for x in evo_rp.DEFAULTS["map"]["tiers"]]
        for sc, spec in PG.LEVELS.items():
            for lv in spec["levels"]:
                for st in lv["any"]:
                    goals, bad = PG._set_goals(st)
                    self.assertFalse(bad)
                    for m, n in goals:
                        self.assertIn(m, PG.METRICS)
                        if m == "map_pct":
                            self.assertIn(n, tiers)                # the live tiers reach every map level
                        if m in ("classes_5km", "classes_owned_peak", "classes_owned_all"):
                            self.assertLessEqual(n, len(classes))
                        if m == "reliability":
                            self.assertLessEqual(n, 100)

    def test_12_counterparts(self):
        c = cfg(step_b=True)
        sim = Sim(c)
        for s in (A, B, C):
            sim.person(s)
        # B drives 3 days first (established); C is fresh
        es = [run_e(B, f"2027-01-0{d} 12:00:00", aid=500 + d) for d in (5, 6, 7)]
        es += [{"type": "drag", "sid": A, "ts": "2027-01-10 20:00:00", "vs": ["driver_b"], "vs_sid": [B]},
               {"type": "drag", "sid": A, "ts": "2027-01-10 20:05:00", "vs": ["driver_b"], "vs_sid": [B]},
               {"type": "drag", "sid": A, "ts": "2027-01-10 20:10:00", "vs": ["driver_c"], "vs_sid": [C]},
               {"type": "drag", "sid": A, "ts": "2027-01-11 20:00:00", "vs": ["driver_b"], "vs_sid": [B]}]
        sim.run(es)
        m = sim.result["progress"]["people"][A]["m"]
        self.assertEqual(m["drag_wins"], 3)                        # the pair once a day
        self.assertEqual(m["drag_opps"], 1)                        # C is not established
        self.assertEqual(sim.result["progress"]["people"][B]["m"]["duels"], 2)     # losses count (vs_sid)
        busts = [{"type": "rp_bust", "sid": A, "ts": f"2027-01-10 21:0{i}:00", "target": B, "stars": 2,
                  "officer_pay": 100} for i in range(3)]
        sim = Sim(c)
        for s in (A, B):
            sim.person(s)
        sim.run(busts)
        self.assertEqual(sim.result["progress"]["people"][A]["m"]["busts"], 1)     # the same target once a day

    def test_13_week_count(self):
        c = cfg(step_b=True)
        sim = Sim(c)
        es = self.jobs(A, 6, start="2027-01-11 10:00:00", villages=[["Adenau"], ["Kelberg", "Adenau"], ["Mayen"]])
        es[-1]["seen"] = "2027-01-18 01:00:00"                      # due after the week's end
        sim.run(es)
        F = sim.F
        since, until = T("2027-01-11 10:20:00"), T("2027-01-17 23:59:59")
        self.assertEqual(F.week_count(A, "jobs", since, until), 3)         # 10:30, 10:45, 11:00 (11:15 is due late)
        self.assertEqual(F.week_count(A, "villages", since, until), 3)
        self.assertEqual(F.week_count(A, "unknown_term", since, until), 0)
        self.assertEqual(F.week_count(A, "jobs", T("2027-01-11 00:00:00"), until), 5)

    def test_14_scene_titles(self):
        c = cfg(step_b=True)
        ids = [x[0] for x in PG.scene_titles(c)]
        self.assertIn("sc_jobs_1", ids)
        self.assertNotIn("sc_explore_1", ids)
        self.assertEqual(len(ids), len(set(ids)))
        renamed = cfg(step_b=True, rows=[{"from": "2027-01-20", "levels": {"jobs": {"levels": [
            {"name": "Runner", "any": [[["jobs", 10]]]}]}}}])
        self.assertIn(("sc_jobs_1", "Runner"), PG.scene_titles(renamed))
        with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as f:
            fixture = json.load(f)
        own = {str(x.get("id")) for x in (fixture.get("shop") or {}).get("titles") or [] if isinstance(x, dict)}
        self.assertFalse(own & set(ids))
        self.assertTrue(all(i.startswith("sc_") for i in ids))

    def test_15_config_diff_rows(self):
        c_old = cfg(step_b=True, real={"car": 100})
        c_new = cfg(step_b=True, real={"car": 50}, rows=[{"from": "2027-01-09", "levels": {"jobs": {"levels": [
            {"name": "Courier", "any": [[["jobs", 99]]]}]}}}])

        def res(c):
            sim = Sim(c)
            owner(sim, A)
            sim.run(self.jobs(A, 10) + [warm(A, "2027-01-10 09:00:00", "2027-01-10 12:30:00", km=60),
                                        warm(A, "2027-01-10 12:30:00", "2027-01-10 12:40:00", km=1)])
            return sim.result
        a, b = res(c_old), res(c_new)
        rows = "\n".join(PG.config_diff_rows(a, b, {}))
        for tag in ("LEVEL LOST", "TITLE LOST", "REALISM LESS"):
            self.assertIn(tag, rows)
        moved = copy.deepcopy(a)
        moved["progress"]["people"][A]["real"]["dig"] = "x"
        self.assertIn("REALISM MOVED", "\n".join(PG.config_diff_rows(a, moved, {})))
        self.assertEqual(PG.config_diff_rows(a, copy.deepcopy(a), {}), [])

    @unittest.skipIf(SB is None, "release62/shared/shared_block.py not found")
    def test_16_established_is_drive(self):
        c = cfg(step_b=True)
        sim = Sim(c)
        sim.person(B)
        es = [warm(B, f"2027-01-0{d} 10:00:00", f"2027-01-0{d} 10:20:00", km=6) for d in (5, 6, 7)]
        sim.run(es)
        t = T("2027-01-10 12:00:00")
        self.assertTrue(sim.F.established(B, "2027-01-10", t))       # piece-only days count for recognition
        self.assertFalse(sim.est.level(B, "2027-01-10", "journal", t))   # C2 money (journal) does not
        self.assertFalse(sim.F.established(A, "2027-01-10", t))


class Step_B(unittest.TestCase):
    def test_xp_sources_retro_and_clean(self):
        c = cfg(step_b=True)
        sim = Sim(c)
        owner(sim, A)
        es = Levels().jobs(A, 3, start="2027-01-05 10:00:00")
        es += [{"type": "rp_bust", "sid": A, "ts": "2027-01-06 21:00:00", "target": B, "stars": 1, "officer_pay": 100}]
        es += Levels().jobs(A, 2, start="2027-01-10 10:00:00")
        es += [warm(A, "2027-01-10 18:00:00", "2027-01-10 18:30:00", km=45)]
        sim.person(B)
        sim.run(es)
        job_rows = [r for r in sim.rows if r["what"] == "job"]
        self.assertEqual([r["xp"] for r in job_rows], [0, 0, 0, 10, 10])      # old rows unchanged
        retro = [r for r in sim.rows if r["src"] == "scenes" and r["what"].startswith("XP for earlier")]
        self.assertEqual(len(retro), 1)
        self.assertEqual(retro[0]["xp"], 3 * 10 + 10)
        self.assertEqual(retro[0]["at"][:10], "2027-01-10")
        clean = [r for r in sim.rows if r["src"] == "scenes" and r["what"].startswith("Clean driving")]
        self.assertEqual(sum(r["xp"] for r in clean), 10)                    # 45 km: 2 x 5 XP
        self.assertTrue(all(r["money"] == 0 for r in sim.rows if r["src"] == "scenes"))

    def test_legend_loyalty_show_exports(self):
        c = cfg(step_b=True)
        sim = Sim(c)
        es = []
        for d in range(10, 15):
            es.append(run_e(A, f"2027-01-{d} 20:00:00", aid=12, ms=251300 - d))
        for d in range(10, 14):
            es.append(run_e(B, f"2027-01-{d} 21:00:00", aid=12, ms=260000))
        es += [run_e(A, "2027-01-10 20:30:00", aid=13), run_e(A, "2027-01-10 20:40:00", aid=14)]
        es += Levels().jobs(A, 10, start="2027-01-12 10:00:00")
        es.append({"type": "prog_show", "sid": A, "ts": "2027-01-14 22:00:00", "scenes": ["jobs", "drag"],
                   "clean_public": False})
        sim.run(es, now="2027-01-15 12:00:00")
        leg = sim.F.legend("TIMEATTACK:12")
        self.assertEqual((leg["driver"], leg["n"]), ("driver_a", 5))
        self.assertEqual(sim.F.loyalty_days(sim.people[A], A, T("2027-01-15 12:00:00")), 5)
        self.assertIsNone(Sim(cfg()).F.loyalty_days(sim.people[A], A, T("2027-01-15 12:00:00")))
        card = PG.public_card(sim.result, c, A)
        self.assertEqual(card, [{"s": "jobs", "l": 1}])                    # drag has no level: dropped
        doc = PG.public_doc(sim.result, c, T("2027-01-15 12:00:00"))
        self.assertEqual(doc["legends"][0], {"route": "Adenau Bergab", "driver": "driver_a", "n": 5})
        flat = json.dumps(doc)
        self.assertNotIn("<SID", flat)
        self.assertNotIn("real", json.dumps([s.get("rows") for s in doc["scenes"]]))
        me = PG.private(sim.result, c, A, T("2027-01-15 12:00:00"))
        self.assertEqual(me["scenes"]["jobs"]["name"], "Courier")
        self.assertEqual(me["show"], {"scenes": ["jobs"], "clean_public": False})
        self.assertLess(len(json.dumps(me)), 8192)
        self.assertIn("next", me)
        entry, msg = PG.check_show(c, A, sim.people[A], {"scenes": ["jobs"], "clean_public": True},
                                   {"sig": "web|prog_show|<SID>|x|1", "ts": "2027-01-15 12:00:00", "sid": A},
                                   sim.result, T("2027-01-15 12:00:00"))
        self.assertEqual((entry["type"], entry["scenes"], entry["clean_public"]), ("prog_show", ["jobs"], True))
        with self.assertRaises(ValueError) as ctx:
            PG.check_show(c, A, sim.people[A], {"scenes": ["drag"]}, {}, sim.result, T("2027-01-15 12:00:00"))
        self.assertEqual(str(ctx.exception), "pick up to 3 scenes you have a level in")
        with self.assertRaises(ValueError) as ctx:
            PG.check_show(c, A, sim.people[A], {"scenes": []}, {}, sim.result, T("2027-01-05 12:00:00"))
        self.assertEqual(str(ctx.exception), "your profile opens later")

    def test_drift_fold_and_hooks(self):
        c = cfg(step_b=True, rows=[{"from": "2027-01-09", "open": {"drift": 1}}])
        sim = Sim(c)
        sim.person(A)
        runs = [{"t0": T("2027-01-10 20:00:00") + 60 * i, "t1": T("2027-01-10 20:00:30") + 60 * i, "score": 100,
                 "ang": 40, "slip": 30, "vmax": 80, "sq": "3:-1"} for i in range(6)]
        runs.append(dict(runs[0]))                                    # overlaps: dropped
        runs.append(dict(runs[0], t0=runs[0]["t0"] + 3000, t1=runs[0]["t0"] + 3002))   # too short
        sim.run([{"type": "drift", "sid": A, "ts": "2027-01-10 21:00:00", "runs": runs}])
        self.assertEqual(sim.F.drift_days(A, "2027-01-10"), 1)
        self.assertEqual(sim.F.drift_days(A, "2027-01-11"), 0)
        self.assertIsNone(Sim(cfg(step_b=True)).F.drift_days(A, "2027-01-10"))    # closed: None
        xp = sum(r["xp"] for r in sim.rows if r["what"].startswith("Drift runs"))
        self.assertEqual(xp, 12)
        self.assertFalse(sim.F.can_host(A, "meet", T("2027-01-10 21:00:00")))
        self.assertEqual(sim.F.errors(), {})


class Frozen(unittest.TestCase):
    def test_rp_world_62(self):
        with open(WORLD62, "rb") as f:
            raw = f.read()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), WORLD62_SHA)
        w = json.loads(raw.decode("utf-8"))
        for k in ("places", "roads", "pois", "cell_m", "playable_estimate"):
            self.assertIn(k, w)
        self.assertNotIn("cameras", w)

    def test_budget_smoke(self):
        """A synthetic month through the Fold alone (the 150,000-entry year is B1's rig test)."""
        c = cfg(step_b=True)
        people = {}
        for i in range(40):
            people[f"<S{i}>"] = {"sid": f"<S{i}>", "driver": f"d{i}", "routes": {}, "cars": {"m4": 1}, "titles": [],
                                 "medals": {}, "days": set(), "rp": {"jobs": {}, "busts_n": 0, "cells": set()}}
        F = PG.Fold(c, people, {"local_day": PG._local_day, "resolve": lambda n: NAMES.get(n, ""),
                                "registered_ids": lambda p, t: set(p["cars"])})
        t0 = T("2027-01-10 00:00:00")
        t_start = time.perf_counter()
        n = 30000
        for k in range(n):
            sid = f"<S{k % 40}>"
            p = people[sid]
            t = t0 + k * 60
            ts = PG._ts_of(t)
            day = ts[:10]
            if k % 3 == 0:
                e = {"type": "car_use", "sid": sid, "ts": ts,
                     "pieces": [{"car": "BMW M4 GT3 Evo", "from": t - 600, "to": t, "km": 8.0}]}
            else:
                e = {"type": "run", "sid": sid, "ts": ts, "kind": "TIMEATTACK", "aid": k % 50, "ms": 250000 + k}
                F.note(p, "run", t, day, 300, 5, {"what": "finish", "route": "r"})
            F.levels([sid], ts)
            F.see(e, day, p)
            F.expire(t)
        F.finish({"people": people}, t0 + n * 60)
        took = time.perf_counter() - t_start
        self.assertLess(took, 6.0, f"{n} entries took {took:.2f} s")


class Review62(unittest.TestCase):
    """2026-12-20 (6.2) review of B4: the fixes made by the reviewer, each failing on the unfixed module."""

    def test_can_host_two_args(self):
        # crews2 calls ctx.can_host(sid, kind) with two arguments (INTEGRATION_62 F10): no TypeError, still K16 False
        F = PG.Fold(cfg(), {}, {"local_day": PG._local_day})
        self.assertIs(F.can_host(A, "meet"), False)
        self.assertIs(F.can_host(A, "meet", T("2027-01-10 12:00:00")), False)

    def test_fault_message_masked(self):
        # errors() goes to the dashboard and check62: a Steam ID or an IP in a hook's message never comes out of it
        # built at run time, below the first real account id (7656119796...), and a documentation IP (RFC 5737)
        sid17 = "7656119" + "0" * 8 + "42"
        ip = ".".join(("192", "0", "2", "7"))

        def boom(sid, t):
            raise ValueError(f"no plate for {sid17} from {ip}")
        sim = Sim(cfg(), hooks={"fake_plate": boom})
        owner(sim, A)
        sim.run([warm(A, "2027-01-05 19:30:00", "2027-01-05 20:00:00"), run_e(A, "2027-01-05 20:00:30")])
        err = sim.F.errors()
        self.assertIn("hook:fake_plate", err)
        msg = err["hook:fake_plate"][1]
        self.assertFalse(sid17 in msg, "a Steam ID came out of errors()")      # no echo of the value on a failure
        self.assertFalse(ip in msg, "an IP came out of errors()")
        self.assertIn("<SID>", msg)
        self.assertIn("<IP>", msg)
        self.assertTrue(msg.startswith("ValueError: "))

    def test_retro_row_at_the_step_moment(self):
        # 7.2: the catch-up row comes at the step B moment (18:00), not at the step day's first entry (10:00); a job of
        # the step day that already got XP in its own row (xp_for with the day) is not paid a second time
        sim = Sim(cfg(step_b=True))
        owner(sim, A)
        es = Levels().jobs(A, 2, start="2027-01-05 10:00:00")
        es += Levels().jobs(A, 1, start="2027-01-09 10:30:00")
        es += [run_e(A, "2027-01-09 10:00:00"), run_e(A, "2027-01-09 19:00:00")]
        sim.run(es)
        self.assertEqual([r["xp"] for r in sim.rows if r["what"] == "job"], [0, 0, 10])
        retro = [r for r in sim.rows if r["src"] == "scenes" and r["what"].startswith("XP for earlier")]
        self.assertEqual([(r["at"], r["xp"]) for r in retro], [("2027-01-09 19:00:00", 2 * 10)])

    def test_retro_exact_with_a_ts_keyed_engine(self):
        # the same jobs when the engine asks xp_for with the entry's ts: the 10:30 job gets 0 XP in its row and is
        # paid back in the catch-up row (before the fix its XP was lost: never in a row)
        sim = Sim(cfg(step_b=True))
        owner(sim, A)
        cur = {}
        fold0, xp0 = sim.fold, sim.F.xp_for

        def fold(e, day):
            cur["ts"] = e["ts"]
            return fold0(e, day)
        sim.fold = fold
        sim.F.xp_for = lambda what, day: xp0(what, cur["ts"])
        es = Levels().jobs(A, 2, start="2027-01-05 10:00:00")
        es += Levels().jobs(A, 1, start="2027-01-09 10:30:00")
        es += Levels().jobs(A, 1, start="2027-01-09 18:30:00")
        es += [run_e(A, "2027-01-09 10:00:00"), run_e(A, "2027-01-09 19:00:00")]
        sim.run(es)
        self.assertEqual([r["xp"] for r in sim.rows if r["what"] == "job"], [0, 0, 0, 10])
        retro = [r for r in sim.rows if r["src"] == "scenes" and r["what"].startswith("XP for earlier")]
        self.assertEqual([(r["at"], r["xp"]) for r in retro], [("2027-01-09 18:30:00", 3 * 10)])
        self.assertEqual(sim.F.errors(), {})


if __name__ == "__main__":
    unittest.main()
