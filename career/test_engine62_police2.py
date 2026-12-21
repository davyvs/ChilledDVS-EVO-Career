"""2026-12-20 (6.2) B1 engine: police2 in the career (INTEGRATION_62 2.10, K46, K51, K52, K53, K54), through
check_action and compute() against the real evo_police2.py and evo_rp.py, roleplay on with PROPOSED_ROLEPLAY.json on
the real eifel_world.json next to this file.

K46: the fold decides every waiver, in one order: event void -> warning -> plate void -> money. One warning per
session; a garage swap is one session; without a join the gap rule holds on both sides; at most 3 a day; a late
event line moves the warning; an out-of-order flash never takes a second warning; the plate void; fines_voided stays
event-only; P2's fine_voided. K51: no police2 text in the public feed or board, no 0/0 history row. K52: the
impound refuses buy/starter/sell and the release charges the stored fee. K53: a catch counts like rp_bust, a clean
check only in the plate counters. Steam IDs below are made up. Run single, at low priority:
    python lowprio.py <stage62> python -m unittest test_engine62_police2 -q
"""
import copy
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E = _load("evo_career_b1_police2", os.path.join(HERE, "evo_career.py"))
with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as _f:
    RAW = json.load(_f)                 # never printed
with open(os.path.join(HERE, "PROPOSED_ROLEPLAY.json"), encoding="utf-8") as _f:
    PROPOSED = json.load(_f)["roleplay"]
with open(os.path.join(HERE, "eifel_world.json"), encoding="utf-8") as _f:
    CAMS = [c["id"] for c in json.load(_f)["cameras"] if c.get("limit") == 50][:6]

A, B, C3 = "76561190000000201", "76561190000000202", "76561190000000203"
NAMES = {A: "Officer A", B: "Driver B", C3: "Driver C"}
FROM = "2026-12-21 00:00:00"
T0 = "2026-12-21 08:00:00"
SUPRA, LIVE = "ks_toyota_supra_mkiv", "Toyota Supra MKIV"      # the app's name resolves to the dealer row
POLICE2_WORDS = ("fake plate", "impound", "plate check", "Plate check", "Warning, no fine", "could not read your plate",
                 "released the")


def cfg(rows=None, progress=False):
    raw = copy.deepcopy(RAW)
    raw["roleplay"] = copy.deepcopy(PROPOSED)
    raw["rent"] = {"enabled": False, "start": ""}
    raw["progress"] = {"enabled": True, "realism": True, "start": FROM,
                       "changes": [{"from": FROM, "gates": {"licence_locks": False}}]} if progress else \
        {"enabled": False, "start": ""}
    raw["challenges"] = {"enabled": False, "start": ""}
    raw["police2"] = {"changes": rows if rows is not None else [{"from": FROM, "warning": True, "plates": True}]}
    c = E.merged_config(raw)
    c["new_route"] = {"money": 100000, "xp": 400}
    for k in ("finish", "personal_best", "route_record"):
        c[k] = dict(c[k], money=0, xp=0)
    return c


def _quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


class Career:
    """Built through check_action the way the relay builds it; everyone starts with one finished route (100,000)."""

    def __init__(self, c, start=T0, who=(A, B)):
        self.c, self.t, self.entries = c, E._epoch(start) - 3600, []
        for n, sid in enumerate(who, 1):
            self.entries.append({"sig": f"run|p2|{n}", "type": "run", "ts": E.now_ts(self.t + n), "kind": "TIMEATTACK",
                                 "aid": str(7700 + n), "sid": sid, "driver": NAMES[sid], "ms": 100000 + n})
        self.t = E._epoch(start)

    def result(self, at=None):
        return _quiet(E.compute, self.entries, self.c, None, at or self.t)

    def act(self, sid, action, params, dt=60):
        self.t += dt
        entry, msg = _quiet(E.check_action, self.result(), self.c, sid, action, params, self.t)
        self.entries.append(entry)
        return entry, msg

    def refused(self, sid, action, params, dt=60):
        self.t += dt
        try:
            _quiet(E.check_action, self.result(), self.c, sid, action, params, self.t)
        except ValueError as ex:
            return str(ex)
        raise AssertionError(f"{action} was not refused")

    def flash(self, sid, cam=0, dt=60, car=LIVE, speed=80):
        return self.act(sid, "rp_fine", {"cam_id": CAMS[cam], "kind": "fixed", "speed": speed, "limit": 50, "car": car}, dt)

    def p(self, sid, at=None):
        return self.result(at)["people"][sid]

    def rp(self, sid, at=None):
        r = self.result(at)
        return E.private_doc(r, self.c)["players"][E.private_key(sid)]["roleplay"]


def nords_log(lines):
    """A synthetic Nords log (0.10 lines) in a temp file; the engine reads it through _rp_nords_log."""
    d = tempfile.mkdtemp(prefix="b1_nords_")
    path = os.path.join(d, "nssm-service.log")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    E._RP_NORDS.update(key=None, at=0.0, events={})
    return d, path


def join_line(ts, sid, guid="0a0b0c0d0e0f"):
    return f"[{ts}.000] [server] [info] [ServerVehicleSystem][{guid}] Creating Car ({NAMES.get(sid, 'x')}\t{sid})"


def leave_line(ts, sid):
    return f"[{ts}.000] [server] [info] Destroying Car(0) By ConnectionID (3, {NAMES.get(sid, 'x')}, {sid})"


class TestWarning(unittest.TestCase):
    def test_first_flash_is_the_warning_then_fined_gap_rule(self):
        k = Career(cfg())
        m0 = k.p(B)["money"]
        e1, msg1 = k.flash(B, 0)
        self.assertEqual((e1["wc"], e1["join_t"]), (True, None))
        self.assertEqual(msg1, "Speed camera: 80 km/h where 50 is allowed. Warning, no fine (first flash this session).")
        self.assertEqual(k.p(B)["money"], m0)
        e2, msg2 = k.flash(B, 1, dt=600)
        self.assertTrue(msg2.startswith("fine "), msg2)
        self.assertEqual(k.p(B)["money"], m0 - e2["money"])
        _e3, msg3 = k.flash(B, 2, dt=3 * 3600)            # more than gap_h (2 h) after the last flash: a new session
        self.assertIn("Warning, no fine", msg3)
        rp = k.rp(B)
        self.assertEqual((rp["fines"]["warned"], rp["fines"]["plated"], rp["fines"]["voided"]), (2, 0, 0))
        self.assertEqual(rp["fines"]["count"], 1)
        w = [x for x in rp["fines"]["recent"] if x.get("voided") == "warning"]
        self.assertEqual(len(w), 2)
        self.assertEqual(w[0]["money"], 0)
        self.assertEqual(w[0]["would"]["money"], e1["money"])
        self.assertFalse(any(h["what"].startswith("Speed camera") or h["money"] == 0 and h["xp"] == 0
                             for h in k.p(B)["history"] if h.get("route") == "Police"))

    def test_three_a_day(self):
        k = Career(cfg())
        for i in range(3):
            _e, msg = k.flash(B, i % 3, dt=2 * 3600 + 300)
            self.assertIn("Warning, no fine", msg)
        _e, msg = k.flash(B, 0, dt=2 * 3600 + 300)
        self.assertTrue(msg.startswith("fine "), msg)
        self.assertEqual(k.rp(B)["fines"]["warned"], 3)

    def test_garage_swap_is_one_session_and_a_new_join_is_a_new_one(self):
        t0 = E._epoch(T0)
        ts = lambda dt: E.now_ts(t0 + dt)      # noqa: E731
        d, path = nords_log([join_line(ts(-3600), B), join_line(ts(400), B, "1a1b1c1d1e1f"),
                             leave_line(ts(1000), B), join_line(ts(1300), B, "2a2b2c2d2e2f")])
        self.addCleanup(shutil.rmtree, d, True)
        with mock.patch.object(E, "_rp_nords_log", return_value=path):
            self.assertEqual(E.rp_nords_join_before(B, t0 + 600, path), int(t0 - 3600))
            self.assertEqual(E.rp_nords_join_before(B, t0 + 1400, path), int(t0 + 1300))
            self.assertIsNone(E.rp_nords_join_before(B, t0 - 7200, path))
            k = Career(cfg())
            e1, msg1 = k.flash(B, 0, dt=60)                  # t0+60: session from t0-3600
            self.assertEqual(e1["join_t"], int(t0 - 3600))
            self.assertIn("Warning", msg1)
            e2, msg2 = k.flash(B, 1, dt=540)                 # t0+600, after the garage swap at t0+400: same session
            self.assertEqual(e2["join_t"], int(t0 - 3600))
            self.assertTrue(msg2.startswith("fine "), msg2)
            e3, msg3 = k.flash(B, 2, dt=800)                 # t0+1400: left at t0+1000, joined again at t0+1300
            self.assertEqual(e3["join_t"], int(t0 + 1300))
            self.assertIn("Warning", msg3)
        E._RP_NORDS.update(key=None, at=0.0, events={})

    def test_out_of_order_flash_never_takes_a_second_warning(self):
        k = Career(cfg())
        late, _ = k.flash(B, 0, dt=60)                       # hit at t0+60 ...
        hit = late["t"]
        k.entries.remove(late)
        k.t += 1800
        e2, _ = k.flash(B, 1, dt=60)                         # ... a later hit folded first takes the warning
        late = dict(late, ts=E.now_ts(k.t + 60), sig=late["sig"] + "|late", ref=f"box|q1|{int(hit)}")
        k.entries.append(late)                               # processed after it (the box queue held it back)
        r = k.result(k.t + 120)
        rp = E.private_doc(r, k.c)["players"][E.private_key(B)]["roleplay"]
        self.assertEqual(rp["fines"]["warned"], 1)
        self.assertEqual(rp["fines"]["count"], 1)            # the held-back flash is fined (gap rule, both sides)

    def test_late_event_line_moves_the_warning(self):
        k = Career(cfg())
        e1, _ = k.flash(B, 0, dt=60)
        e2, _ = k.flash(B, 1, dt=600)
        m_before = k.p(B)["money"]
        k.entries.append({"sig": "act|b1|1", "type": "activity", "ts": E.now_ts(e1["t"] - 30),
                          "end": E.now_ts(e1["t"] + 30), "sid": B, "driver": NAMES[B], "kind": "TIMEATTACK", "aid": "1"})
        rp = k.rp(B)
        self.assertEqual((rp["fines"]["voided"], rp["fines"]["warned"], rp["fines"]["count"]), (1, 1, 0))
        self.assertEqual(k.p(B)["money"], m_before + e2["money"])     # the charged flash became the warning: paid back

    def test_off_before_the_row_and_no_stamps_without_a_row(self):
        k = Career(cfg(rows=[{"from": "2027-01-01 00:00:00", "warning": True}]))
        e1, msg = k.flash(B, 0)
        for key in ("wc", "join_t", "plate_car", "car"):
            self.assertNotIn(key, e1)
        self.assertTrue(msg.startswith("fine "))
        k2 = Career(cfg(rows=[]))
        e2, _ = k2.flash(B, 0)
        for key in ("wc", "join_t", "plate_car", "car"):
            self.assertNotIn(key, e2)
        rp = k2.rp(B)
        self.assertNotIn("warned", rp["fines"])
        self.assertNotIn("plates", rp["police"])


class TestPlates(unittest.TestCase):
    def _fitted(self, rows=None, progress=False):
        k = Career(cfg(rows, progress))
        k.act(B, "buy_car", {"car": SUPRA})
        _e, msg = k.act(B, "fake_plate", {"car": SUPRA, "on": True})
        self.assertIn("fake plate fitted", msg)
        return k

    def test_plate_void_after_the_warning_and_event_only_voided(self):
        k = self._fitted()
        k.flash(B, 0)                                        # the warning
        e2, msg = k.flash(B, 1, dt=600)
        self.assertEqual(e2["plate_car"], SUPRA)
        self.assertEqual(msg, "Speed camera: 80 km/h where 50 is allowed. The camera could not read your plate.")
        _e3, msg3 = k.flash(B, 2, dt=600, car="Some Unknown Car")
        self.assertTrue(msg3.startswith("fine "))
        rp = k.rp(B)
        self.assertEqual((rp["fines"]["warned"], rp["fines"]["plated"], rp["fines"]["voided"], rp["fines"]["count"]),
                         (1, 1, 0, 1))
        me = E.private_doc(k.result(), k.c)["players"][E.private_key(B)]
        self.assertEqual(me["plates"]["fake"]["car"], SUPRA)
        self.assertEqual(me["plates"]["impounded"], [])

    def test_catch_impound_release_and_k52(self):
        k = self._fitted()
        fit_price = k.p(B)["history"][-1]["money"]
        self.assertLess(fit_price, 0)
        mb, ma = k.p(B)["money"], k.p(A)["money"]
        pk = E.private_key(B)
        e, msg = k.act(A, "rp_plate", {"target_pk": pk, "car": LIVE})
        self.assertTrue(e["caught"])
        self.assertEqual(msg, f"Plate check: Driver B's plate was fake. Car impounded. Your share: "
                              f"{E._money(k.c, e['officer_pay'])}.")
        pb, pa = k.p(B), k.p(A)
        self.assertNotIn(SUPRA, pb["cars"])
        self.assertEqual(pb["impounded"][SUPRA]["fee"], 3000)
        self.assertIsNone(pb["fake"])
        self.assertEqual(pb["money"], mb - e["fine"])
        self.assertEqual(pa["money"], ma + e["officer_pay"])
        rpa, rpb = k.rp(A), k.rp(B)
        self.assertEqual(rpa["police"]["busts"], 1)
        self.assertEqual(rpb["police"]["busted"], 1)
        self.assertEqual(rpa["police"]["plates"][0]["caught"], True)
        # K52: no buy, starter or sell of the impounded id; the release charges the stored fee
        for action in ("buy_car", "starter_car", "sell_car"):
            why = k.refused(B, action, {"car": SUPRA})
            self.assertEqual(why, "the Toyota Supra (Mk IV) is in the impound: release it for €3,000")
        why = k.refused(B, "fake_plate", {"car": SUPRA, "on": True})
        self.assertIn("impound", why)
        _e, msg = k.act(B, "impound_release", {"car": SUPRA})
        self.assertIn("back in your garage", msg)
        pb2 = k.p(B)
        self.assertIn(SUPRA, pb2["cars"])
        self.assertEqual(pb2["money"], mb - e["fine"] - 3000)
        self.assertEqual(pb2["history"][-1]["what"], "released the Toyota Supra (Mk IV) from the impound")
        # K51: nothing of it in the public feed or the board
        board = json.dumps(E.export_doc(k.result(), k.c), ensure_ascii=False)
        for w in POLICE2_WORDS:
            self.assertNotIn(w, board)
        for row in k.result()["recent"]:
            for w in POLICE2_WORDS:
                self.assertNotIn(w, row["what"])
        me_b = E.private_doc(k.result(), k.c)["players"][E.private_key(B)]
        for w in POLICE2_WORDS:
            self.assertNotIn(w, json.dumps(me_b["badge_latest"], ensure_ascii=False))
        for sid in (A, B):
            for h in k.p(sid)["history"]:
                self.assertFalse(h["money"] == 0 and h["xp"] == 0 and h["route"] == "Police", h)

    def test_fold_ignores_a_buy_of_an_impounded_id(self):
        k = self._fitted()
        k.act(A, "rp_plate", {"target_pk": E.private_key(B), "car": LIVE})
        m = k.p(B)["money"]
        k.entries.append({"sig": "web|buy_car|b1", "type": "buy_car", "ts": E.now_ts(k.t + 60), "seq": 1, "sid": B,
                          "t": k.t + 60, "car": SUPRA, "name": "Toyota Supra (Mk IV)", "price": 15000})
        self.assertEqual(k.p(B, k.t + 120)["money"], m)
        self.assertNotIn(SUPRA, k.p(B, k.t + 120)["cars"])

    def test_public_car_count_keeps_the_impounded_car(self):
        k = self._fitted()
        n0 = [d for d in E.export_doc(k.result(), k.c)["drivers"] if d["driver"] == "Driver B"][0]["cars"]
        k.act(A, "rp_plate", {"target_pk": E.private_key(B), "car": LIVE})
        n1 = [d for d in E.export_doc(k.result(), k.c)["drivers"] if d["driver"] == "Driver B"][0]["cars"]
        self.assertEqual(n0, n1)

    def test_clean_check_touches_only_the_plate_counters(self):
        k = Career(cfg())
        k.act(B, "buy_car", {"car": SUPRA})
        ha, hb = len(k.p(A)["history"]), len(k.p(B)["history"])
        e, msg = k.act(A, "rp_plate", {"target_pk": E.private_key(B), "car": LIVE})
        self.assertFalse(e["caught"])
        self.assertEqual(msg, "Plate check: Driver B's plate is real.")
        self.assertEqual((len(k.p(A)["history"]), len(k.p(B)["history"])), (ha, hb))
        rpa = k.rp(A)
        self.assertEqual(rpa["police"]["busts"], 0)
        self.assertEqual(rpa["police"]["today"], 0)          # bust_days untouched (K53)
        self.assertEqual([x["caught"] for x in rpa["police"]["plates"]], [False])
        self.assertEqual(k.refused(A, "rp_plate", {"target_pk": E.private_key(B), "car": LIVE}),
                         "you checked this driver's plate today already")
        self.assertEqual(k.refused(A, "rp_plate", {"target_pk": E.private_key(B), "car": LIVE, "near": False}),
                         "stop next to the driver first")

    def test_a_plated_car_is_not_sold_and_an_old_sale_takes_the_plate(self):
        k = self._fitted()
        self.assertEqual(k.refused(B, "sell_car", {"car": SUPRA}), "take the fake plate off the Toyota Supra (Mk IV) first")
        k.entries.append({"sig": "web|sell_car|b1", "type": "sell_car", "ts": E.now_ts(k.t + 60), "seq": 1, "sid": B,
                          "t": k.t + 60, "car": SUPRA, "name": "Toyota Supra (Mk IV)", "refund": 9000})
        pb = k.p(B, k.t + 120)
        self.assertIsNone(pb["fake"])
        self.assertNotIn(SUPRA, pb["cars"])
        self.assertEqual([sp[2] is None for sp in pb["fake_spans"]], [False])
        rp = k.rp(B, k.t + 120)
        self.assertEqual(rp["police"]["plates"][0]["role"], "removed")
        e2, msg = k.flash(B, 0, dt=180)                      # no plate any more: the (first) flash is the warning
        self.assertNotIn("could not read", msg)

    def test_refusals_while_plates_are_off(self):
        k = Career(cfg(rows=[{"from": FROM, "warning": True}]))
        k.act(B, "buy_car", {"car": SUPRA})
        self.assertEqual(k.refused(B, "fake_plate", {"car": SUPRA, "on": True}), "fake plates are not open yet")
        self.assertEqual(k.refused(A, "rp_plate", {"target_pk": E.private_key(B), "car": LIVE}),
                         "fake plates are not open yet")
        k2 = Career(cfg(rows=[]))
        self.assertEqual(k2.refused(B, "fake_plate", {"car": SUPRA, "on": True}), "fake plates are not open yet")

    def test_plates_closing_refunds_the_fitted_plate(self):
        t_close = E.now_ts(E._epoch(T0) + 3 * 3600)
        k = self._fitted(rows=[{"from": FROM, "warning": True, "plates": True},
                               {"from": t_close, "plates": False}])
        m = k.p(B)["money"]
        later = E._epoch(T0) + 4 * 3600
        pb = k.p(B, later)
        self.assertIsNone(pb["fake"])
        self.assertEqual(pb["money"], m + 2500)
        self.assertEqual(pb["history"][-1]["what"], "fake plates closed: €2,500 back")
        board = json.dumps(E.export_doc(k.result(later), k.c), ensure_ascii=False)
        self.assertNotIn("fake plates closed", board)

    def test_review_rows_removed_never_charge_a_plate(self):
        """Review leftovers 21/12: the police2 rows taken out of the config = a fitted plate was never charged."""
        k = Career(cfg())
        k.act(B, "buy_car", {"car": SUPRA})
        m = k.p(B)["money"]
        k.act(B, "fake_plate", {"car": SUPRA, "on": True})
        self.assertEqual(k.p(B)["money"], m - 2500)
        k.c = cfg(rows=[])
        pb = k.p(B)
        self.assertIsNone(pb["fake"])
        self.assertEqual(pb["money"], m)

    def test_review_plate_counters_keep_7_older_days(self):
        """Review leftovers 21/12: plate_pairs and plate_seen are pruned like plate_days (7 older days kept)."""
        k = Career(cfg())
        k.act(B, "buy_car", {"car": SUPRA})
        for d in range(10):
            k.act(A, "rp_plate", {"target_pk": E.private_key(B), "car": LIVE}, dt=86400 if d else 60)
        r = k.result()
        sa, sb = E._rp_of(r["people"][A]), E._rp_of(r["people"][B])
        self.assertEqual(len(sa["plate_days"]), 8)
        self.assertEqual(len(sa["plate_pairs"]), 8)
        self.assertEqual(len(sb["plate_seen"]), 8)

    def test_p2_fine_voided_is_event_and_warning_only(self):
        PG = _quiet(E._mod62, "evo_progress")
        if PG is None:
            self.skipTest("evo_progress.py does not load")
        seen = {}
        real = PG.Fold

        def spy(c, people, hooks):
            seen["hooks"] = hooks
            return real(c, people, hooks)

        k = self._fitted(progress=True)
        w, _ = k.flash(B, 0)
        pl, _ = k.flash(B, 1, dt=600)
        fn, _ = k.flash(B, 2, dt=600, car="Some Unknown Car")
        with mock.patch.object(PG, "Fold", side_effect=spy):
            k.result()
        fv = seen["hooks"]["fine_voided"]
        self.assertTrue(fv(w))
        self.assertFalse(fv(pl))
        self.assertFalse(fv(fn))


if __name__ == "__main__":
    unittest.main()
