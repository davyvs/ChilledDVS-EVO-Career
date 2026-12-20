"""EVO 6.1 round 3 (2026-12-20), Builder ENGINE: the engine side of the round-2 design calls (release61/DECISIONS.md D8).
  * D8d (contract A): a re-sent roleplay action is applied once. evo_actions.validate keeps a valid "cid" (16 lowercase
    hex digits) in rp_* payloads only, anything else is dropped (never an error; a 6.0 evo_actions drops every cid
    too). apply_once answers a payload whose cid already sits in a ledger entry of the same driver and kind with that
    entry's stored message and applies nothing: on the home path (no ref), on the box path (a new queue item, so a new
    ref, after the old one was trimmed) and after a restart (fresh modules, nothing in memory). The cid and the message
    go into the entry (the 6.1 engine copies the cid itself; apply_once also does it for a 6.0 engine). rp_job and
    rp_cells stay idempotent on their own; a payload without a cid (a 6.0 app or website) works as before.
  * D8e (contract C): a job claim's Nords presence is judged where the drive ended on the website's clock (the "site"
    stamp's "at", at most 2 days back and never after the claim), so a claim handed over after the driver left still
    pays; every other kind is judged at processing time, as in the ZC-01 hotfix. On a synthetic Nords log (EVO 0.10
    join / leave lines).
Temp folders only, made-up Steam IDs; the world file is read, never written. Run: python -m unittest test_evo_fix61_engine -q
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PRE61 = os.path.join(os.path.dirname(HERE), "pre61")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ec = _load("evo_career_fix61e", os.path.join(HERE, "evo_career.py"))
ea = _load("evo_actions_fix61e", os.path.join(HERE, "evo_actions.py"))
A, B, C, D = ("7656119" + str(8300000000 + i) for i in range(1, 5))
NAMES = {A: "Anna", B: "Bert", C: "Cleo", D: "Dirk"}
CID, CID2 = "0123456789abcdef", "fedcba9876543210"
WORLD = os.path.join(HERE, "eifel_world.json")
HAVE_WORLD = os.path.exists(WORLD) and os.path.exists(os.path.join(HERE, "eifel_cells.json"))
_PROPOSED = os.path.join(HERE, "PROPOSED_ROLEPLAY.json")
HAVE_RP = HAVE_WORLD and os.path.exists(_PROPOSED)
FUEL = {"litres": 30.0, "at_station": True}
NORDS = "roleplay only counts on the ChilledDVS Eifel free roam"


def _cam50():
    with open(WORLD, encoding="utf-8") as f:
        return [c["id"] for c in json.load(f)["cameras"] if c.get("limit") == 50][0]


def proposed(**over):
    with open(_PROPOSED, encoding="utf-8") as f:
        block = json.load(f)["roleplay"]
    for k, v in over.items():
        block[k] = dict(block.get(k) or {}, **v)
    return block


def good_payloads(now):
    """One payload of every roleplay kind that validate takes."""
    return {"rp_job": {"job_id": "D-17", "secs": 300, "km": 2.5, "stars": None, "events": 0},
            "rp_fine": {"cam_id": "cam1", "kind": "fixed", "speed": 80, "limit": 50},
            "rp_fuel": dict(FUEL),
            "rp_course": {"secs": 300, "events": 0},
            "rp_cells": {"cells": ["1:2", "3:4"]},
            "rp_cars": {"cars": ["Car 1"]},
            "rp_bust": {"target": "Bert", "target_pk": "b" * 32, "stars": 1},
            "rp_tp": {"tps": [[round(now - 100, 1), 1.0, 2.0, round(now - 99, 1), 3.0, 4.0]]}}


BAD_CIDS = ("0123456789ABCDEF", "0123456789abcde", "0123456789abcdef0", "0123456789abcdef\n", " 0123456789abcdef",
            "0123456789abcdeg", "", 1234567890123456, None, True, [CID], {"cid": CID})


# ------------------------------------------------------------------------------------------- D8d: validate
class CidValidateTest(unittest.TestCase):
    def test_a_valid_cid_is_kept_in_every_roleplay_kind(self):
        for kind, p in good_payloads(time.time()).items():
            plain = ea.validate(kind, p)[1]
            op, out = ea.validate(kind, dict(p, cid=CID))
            self.assertEqual((op, out), (kind, dict(plain, cid=CID)), kind)
            self.assertEqual(ea.validate(kind, out), (kind, out), kind)        # fed back: the same payload
            if kind in ea.RP_ACTIONS:                                         # what a driver sends: the same
                self.assertEqual(ea.validate_user(kind, dict(p, cid=CID)), (kind, out), kind)

    def test_anything_else_is_dropped_never_an_error(self):
        for kind, p in good_payloads(time.time()).items():
            plain = ea.validate(kind, p)[1]
            for bad in BAD_CIDS:
                self.assertEqual(ea.validate(kind, dict(p, cid=bad)), (kind, plain), (kind, bad))

    def test_career_actions_never_keep_one(self):
        for kind, p in (("plate", {"text": "ABC 1"}), ("buy_car", {"car": "some_car"}), ("set_title", {"title": ""}),
                        ("crew_leave", {}), ("bet_cancel", {"bet": "0123456789"})):
            self.assertEqual(ea.validate(kind, dict(p, cid=CID)), ea.validate(kind, p), kind)
            self.assertNotIn("cid", ea.validate(kind, dict(p, cid=CID))[1])

    @unittest.skipUnless(os.path.exists(os.path.join(PRE61, "evo_actions.py")), "no frozen 6.0 evo_actions.py")
    def test_a_6_0_evo_actions_drops_it_and_refuses_nothing_for_it(self):
        """The answer contract A asks for: a 6.0 evo_actions.validate (the live website copy) DROPS an unknown "cid"
        key (it builds every payload from the keys it knows), with a good or a bad value alike; it never refuses."""
        old = _load("evo_actions_pre61_fix61e", os.path.join(PRE61, "evo_actions.py"))
        pays = good_payloads(time.time())
        pays.pop("rp_tp")                                                     # 6.1 only
        pays["plate"] = {"text": "ABC 1"}
        for kind, p in pays.items():
            plain = old.validate(kind, p)
            for cid in (CID,) + BAD_CIDS:
                self.assertEqual(old.validate(kind, dict(p, cid=cid)), plain, (kind, cid))
            self.assertNotIn("cid", plain[1])


# ------------------------------------------------------------------------------------------- D8d: apply_once
class _Files(unittest.TestCase):
    NAMES_ = ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "RP_SEEN", "RP_SPOTS")
    FILES = ("career_journal.jsonl", "career_ledger.jsonl", "career_config.json", "career_board.json", "evo_private.json",
             "career.lock", "rp_seen_outside.json", "rp_refuel_spots.json")

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="fix61e_")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.files(ec)
        self.t = ec._epoch("2026-12-20 15:00:00")
        ec.append_jsonl(ec.JOURNAL, [{"sig": f"run|{i}", "type": "run", "ts": ec.now_ts(self.t - 600), "kind": "TIMEATTACK",
                                      "aid": str(1000 + i), "sid": sid, "driver": name, "ms": 100000}
                                     for i, (sid, name) in enumerate(NAMES.items())])
        with open(ec.CONFIG, "w", encoding="utf-8") as f:
            json.dump({"roleplay": proposed(police={"min_xp": 20}), "new_route": dict(ec.DEFAULTS["new_route"], money=5000),
                       "finish": dict(ec.DEFAULTS["finish"], money=0)}, f)

    def files(self, mod):
        p = patch.multiple(mod, **{n: os.path.join(self.d, f) for n, f in zip(self.NAMES_, self.FILES)})
        p.start()
        self.addCleanup(p.stop)

    def apply(self, who, action, params, ref=None, dt=60, mods=None):
        ec_, ea_ = mods or (ec, ea)
        self.t += dt
        op, payload = ea_.validate(action, params)
        return ea_.apply_once(ec_, who, op, payload, ref=ref, now=self.t)

    def ledger(self):
        return ec.read_jsonl(ec.LEDGER)

    def money(self, sid):
        with open(ec.PRIVATE, encoding="utf-8") as f:
            return json.load(f)["players"][ec.private_key(sid)]["money"]


@unittest.skipUnless(HAVE_RP, "no eifel_world.json / eifel_cells.json / PROPOSED_ROLEPLAY.json next to this file")
class CidApplyOnceTest(_Files):
    def test_home_path_the_same_cid_twice_is_one_entry_and_the_same_message(self):
        pa = ea.app_ref(ec.private_key(A))
        m1 = self.apply(pa, "rp_fuel", dict(FUEL, cid=CID))
        cost = self.ledger()[0]["cost"]
        self.assertGreater(cost, 0)
        self.assertEqual(self.money(A), 5000 - cost)
        m2 = self.apply(pa, "rp_fuel", dict(FUEL, cid=CID))
        self.assertEqual(m2, m1)
        self.assertEqual([(e["type"], e["sid"], e["cid"], e["msg"], e.get("via")) for e in self.ledger()],
                         [("rp_fuel", A, CID, m1, "app")])
        self.assertEqual(self.money(A), 5000 - cost)                          # charged once
        m3 = self.apply(A, "rp_fuel", dict(FUEL, cid=CID))                    # the same driver by Steam ID: the same
        self.assertEqual((m3, len(self.ledger())), (m1, 1))

    def test_after_a_restart_and_on_the_box_path(self):
        """Nothing in memory: fresh copies of both modules on the same files still find it; a new box item (new ref,
        after the queue let the old one go) for the same cid gets the first answer too, its ref is not stored."""
        pa = ea.app_ref(ec.private_key(B))
        m1 = self.apply(pa, "rp_fuel", dict(FUEL, cid=CID), ref="box|1|100")
        ec2 = _load("evo_career_fix61e_restart", os.path.join(HERE, "evo_career.py"))
        ea2 = _load("evo_actions_fix61e_restart", os.path.join(HERE, "evo_actions.py"))
        self.files(ec2)
        self.assertEqual(self.apply(pa, "rp_fuel", dict(FUEL, cid=CID), mods=(ec2, ea2)), m1)
        self.assertEqual(self.apply(pa, "rp_fuel", dict(FUEL, cid=CID), ref="box|7|900", mods=(ec2, ea2)), m1)
        self.assertEqual(self.apply(pa, "rp_fuel", dict(FUEL, cid=CID), ref="box|1|100"), m1)
        self.assertEqual([(e["sid"], e["cid"], e["ref"], e["msg"]) for e in self.ledger()], [(B, CID, "box|1|100", m1)])

    def test_another_kind_or_another_driver_with_the_same_cid_is_applied(self):
        pa, pb = ea.app_ref(ec.private_key(A)), ea.app_ref(ec.private_key(B))
        self.apply(pa, "rp_fuel", dict(FUEL, cid=CID))
        fine = self.apply(pa, "rp_fine", {"cam_id": _cam50(), "kind": "fixed", "speed": 85, "limit": 50, "cid": CID})
        self.assertIn("fine", fine)
        self.apply(pb, "rp_fuel", dict(FUEL, cid=CID))
        self.assertEqual([(e["type"], e["sid"], e["cid"]) for e in self.ledger()],
                         [("rp_fuel", A, CID), ("rp_fine", A, CID), ("rp_fuel", B, CID)])

    def test_a_bad_cid_is_not_kept_and_dedupes_nothing(self):
        pa = ea.app_ref(ec.private_key(A))
        op, payload = ea.validate("rp_fuel", FUEL)
        for bad in ("0123456789ABCDEF", "0123456789abcdef\n", 5):
            self.t += 60
            ea.apply_once(ec, pa, op, dict(payload, cid=bad), now=self.t)     # straight in, past validate
            self.apply(pa, "rp_fuel", dict(FUEL, cid=bad))
        led = self.ledger()
        self.assertEqual(len(led), 6)
        self.assertFalse([e for e in led if "cid" in e or "msg" in e])

    def test_a_career_action_with_a_cid_keeps_none(self):
        ea.apply_once(ec, A, "plate", {"text": "ABC 1", "cid": CID}, now=self.t + 60)
        ea.apply_once(ec, A, "plate", {"text": "ABC 2", "cid": CID}, now=self.t + 120)
        self.assertEqual([(e["type"], e["text"], "cid" in e, "msg" in e) for e in self.ledger()],
                         [("plate", "ABC 1", False, False), ("plate", "ABC 2", False, False)])

    def test_a_6_0_payload_without_a_cid_works_as_before(self):
        pa = ea.app_ref(ec.private_key(C))
        m1 = self.apply(pa, "rp_fuel", FUEL)
        m2 = self.apply(pa, "rp_fuel", FUEL)                                  # two refuels are two refuels
        led = self.ledger()
        self.assertEqual(len(led), 2)
        self.assertFalse([e for e in led if "cid" in e or "msg" in e])         # no ref, no cid: nothing more than 6.0
        self.assertEqual(self.money(C), 5000 - led[0]["cost"] - led[1]["cost"])
        self.assertTrue(m1 and m2)

    def test_rp_job_answers_a_repeated_cid_and_stays_idempotent_without_one(self):
        c = ec.config()
        R = ec._rp_mod()
        job = [j for j in R.make_jobs(ec.rp_world(c), c, ec.local_day(self.t), R.driver_key_for(ec.private_key(A)))
               if j["kind"] == "delivery"][0]
        p = {"job_id": job["id"], "secs": max(1, int(job["time_limit_s"] * 0.5)), "km": round(job["route_km"] * 1.05, 2),
             "stars": None, "events": 0}
        pa = ea.app_ref(ec.private_key(A))
        m1 = self.apply(pa, "rp_job", dict(p, cid=CID))
        self.assertIn("€", m1)
        self.assertEqual(self.apply(pa, "rp_job", dict(p, cid=CID), ref="box|3|300"), m1)
        for again in (dict(p, cid=CID2), p):
            with self.assertRaisesRegex(ValueError, "you already did that job"):
                self.apply(pa, "rp_job", again)
        self.assertEqual([(e["type"], e["cid"]) for e in self.ledger()], [("rp_job", CID)])

    def test_rp_cells_from_the_website_with_or_without_a_cid(self):
        c = ec.config()
        cells = sorted(ec.rp_counted(c))[:10]
        pa = ea.app_ref(ec.private_key(D))
        m1 = self.apply(pa, "rp_cells", {"cells": cells, "cid": CID})
        self.assertEqual(self.apply(pa, "rp_cells", {"cells": cells, "cid": CID}), m1)
        with self.assertRaisesRegex(ValueError, "no new map cells"):
            self.apply(pa, "rp_cells", {"cells": cells})
        self.assertEqual([(e["type"], e.get("cid"), e.get("via")) for e in self.ledger()], [("rp_cells", CID, "site")])

    def test_a_6_0_engine_that_does_not_copy_the_cid(self):
        """The website may get the 6.1 evo_actions before the board gets the 6.1 engine: apply_once writes the cid
        and the message into the entry itself."""
        real = ec.check_action

        def old(*a, **k):
            entry, msg = real(*a, **k)
            entry.pop("cid", None)
            return entry, msg
        pa = ea.app_ref(ec.private_key(A))
        with patch.object(ec, "check_action", old):
            m1 = self.apply(pa, "rp_fuel", dict(FUEL, cid=CID))
            self.assertEqual(self.apply(pa, "rp_fuel", dict(FUEL, cid=CID)), m1)
        self.assertEqual([(e["cid"], e["msg"]) for e in self.ledger()], [(CID, m1)])

    def test_the_engine_itself_copies_a_valid_cid_only(self):
        r = ec.compute(ec.all_entries(), ec.config(), now=self.t)
        for cid, kept in ((CID, True), ("0123456789ABCDEF", False), ("0123456789abcdef\n", False), (7, False)):
            entry, _ = ec.check_action(r, ec.config(), A, "rp_fuel", dict(FUEL, cid=cid), now=self.t + 60)
            self.assertEqual(entry.get("cid"), CID if kept else None, cid)
            self.assertTrue(ec._entry_ok(entry))
        entry, _ = ec.check_action(r, ec.config(), A, "plate", {"text": "ABC 1", "cid": CID}, now=self.t + 60)
        self.assertNotIn("cid", entry)


# ------------------------------------------------------------------------------------------- D8e: presence
def join_line(ts, sid, name="Test (Driver) x"):
    """EVO 0.10 join: the server creates the driver's car (as in test_zc01b)."""
    return (f"[{ts}.316] [server] [info] [C:2925|G:0] [ServerVehicleSystem][31883f9h01d2k931-i627d1g7g41645i6] "
            f"Creating Car ({name}\t{sid})\n")


def leave_line(ts, sid, name="Test (Driver) x"):
    return (f"[{ts}.153] [server] [info] [C:2925|G:0] [ServerVehicleSystem][31883f9h01d2k931-i627d1g7g41645i6] "
            f"Destroying Car(0) By ConnectionID ({name}\t{sid})\r\n")


@unittest.skipUnless(HAVE_RP, "no eifel_world.json / eifel_cells.json / PROPOSED_ROLEPLAY.json next to this file")
class NordsAtDriveEndTest(unittest.TestCase):
    """Anna is on the Nords server 14:00-15:00 today (and 14:00-15:00 five days ago); the claims are processed at
    15:20, 20 minutes after she left (an outbox retry, a slow hand-over)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="fix61e_nords_")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.log = os.path.join(self.d, "nssm-service.log")
        with open(self.log, "w", encoding="utf-8", newline="") as f:
            f.write(join_line("2026-12-15 14:00:00", A) + leave_line("2026-12-15 15:00:00", A)
                    + join_line("2026-12-20 14:00:00", A) + leave_line("2026-12-20 15:00:00", A))
        p = patch.object(ec, "_rp_nords_log", lambda: self.log)
        p.start()
        self.addCleanup(p.stop)
        self.reset()
        self.addCleanup(self.reset)
        self.c = ec.merged_config({"roleplay": proposed()})
        self.c["new_route"] = dict(self.c["new_route"], money=20000)
        t0 = ec._epoch("2026-12-20 13:30:00")
        self.entries = [{"sig": f"run|{n}", "type": "run", "ts": ec.now_ts(t0), "kind": "TIMEATTACK", "aid": str(1000 + n),
                         "sid": sid, "driver": name, "ms": 100000 + n} for n, (sid, name) in enumerate(NAMES.items(), 1)]
        R = ec._rp_mod()
        self.job = [j for j in R.make_jobs(ec.rp_world(self.c), self.c, "2026-12-20", R.driver_key_for(ec.private_key(A)))
                    if j["kind"] == "delivery"][0]
        self.p = {"job_id": self.job["id"], "secs": max(1, int(self.job["time_limit_s"] * 0.5)),
                  "km": round(self.job["route_km"] * 1.05, 2), "stars": None, "events": 0}
        self.now = ec._epoch("2026-12-20 15:20:00")

    @staticmethod
    def reset():
        ec._RP_NORDS.update(key=None, at=0.0, events={})

    def claim(self, at=None, action="rp_job", params=None, now=None):
        params = dict(self.p) if params is None else params
        if at is not None and action == "rp_job":
            params["site"] = {"at": int(ec._epoch(at) if isinstance(at, str) else at), "km": self.job["route_km"],
                              "secs": self.p["secs"]}
        op, payload = ea.validate(action, params)                            # the shape the relay hands over
        now = now or self.now
        return ec.check_action(ec.compute(self.entries, self.c, now=now), self.c, A, op, payload, now=now)

    def test_the_log_says_what_the_test_needs(self):
        on = lambda t: ec.rp_on_nords(A, ec._epoch(t))                       # noqa: E731
        self.assertEqual((on("2026-12-20 14:50:00"), on("2026-12-20 15:04:00"), on("2026-12-20 15:12:00"),
                          on("2026-12-20 15:20:00"), on("2026-12-15 14:50:00"), on("2026-12-18 15:20:00")),
                         (True, True, False, False, True, False))

    def test_a_claim_handed_over_after_she_left_pays_when_the_drive_ended_on_nords(self):
        entry, msg = self.claim(at="2026-12-20 14:50:00")
        self.assertEqual((entry["type"], entry["t_end"], entry["t_start"]),
                         ("rp_job", ec._epoch("2026-12-20 14:50:00"), ec._epoch("2026-12-20 14:50:00") - self.p["secs"]))
        self.assertGreater(entry["pay"], 0)
        self.assertIn("€", msg)
        entry, _ = self.claim(at="2026-12-20 15:04:00")                     # inside the 5-minute slack after the leave
        self.assertEqual(entry["type"], "rp_job")

    def test_a_drive_that_ended_off_nords_is_refused(self):
        with self.assertRaisesRegex(ValueError, NORDS):
            self.claim(at="2026-12-20 15:12:00")

    def test_without_a_stamp_the_claim_is_judged_when_it_is_processed(self):
        with self.assertRaisesRegex(ValueError, NORDS):
            self.claim()                                                    # a 6.0 website: at 15:20, as in 6.0
        entry, _ = self.claim(now=ec._epoch("2026-12-20 14:58:00"))         # ... and fine while she is still on
        self.assertEqual(entry["type"], "rp_job")

    def test_the_stamp_is_bounded(self):
        """At most 2 days back (she was on Nords at the stamp, five days ago, but not 2 days before the claim) and
        never after the claim (a stamp from the future is judged at 15:20)."""
        with self.assertRaisesRegex(ValueError, NORDS):
            self.claim(at="2026-12-15 14:50:00")
        with self.assertRaisesRegex(ValueError, NORDS):
            self.claim(at=self.now + 3600)
        self.assertEqual(ec._rp_site_end({"at": self.now - 5 * 86400}, self.now), self.now - 2 * 86400)
        self.assertEqual(ec._rp_site_end({"at": self.now + 3600}, self.now), self.now)
        for bad in (None, {}, {"at": "x"}, {"at": float("nan")}, [1]):
            self.assertEqual(ec._rp_site_end(bad, self.now), self.now, bad)

    def test_other_kinds_are_judged_at_processing_time(self):
        for at, ok in (("2026-12-20 14:30:00", True), ("2026-12-20 15:20:00", False)):
            t = ec._epoch(at)
            if ok:
                entry, _ = self.claim(action="rp_fuel", params=dict(FUEL), now=t)
                self.assertEqual(entry["type"], "rp_fuel")
            else:
                with self.assertRaisesRegex(ValueError, NORDS):
                    self.claim(action="rp_fuel", params=dict(FUEL), now=t)
        stamp = {"at": int(ec._epoch("2026-12-20 14:50:00")), "km": 1.0, "secs": 60}
        with self.assertRaisesRegex(ValueError, NORDS):                     # a "site" key on another kind is no stamp
            ec.check_action(ec.compute(self.entries, self.c, now=self.now), self.c, A, "rp_fuel", dict(FUEL, site=stamp),
                            now=self.now)                                   # (straight in: validate would drop it)

    def test_nobody_else_is_let_in_by_a_stamp(self):
        """Bert was never on Nords: his claim with a stamp inside Anna's session is refused all the same."""
        R = ec._rp_mod()
        job = [j for j in R.make_jobs(ec.rp_world(self.c), self.c, "2026-12-20", R.driver_key_for(ec.private_key(B)))
               if j["kind"] == "delivery"][0]
        p = {"job_id": job["id"], "secs": max(1, int(job["time_limit_s"] * 0.5)), "km": round(job["route_km"] * 1.05, 2),
             "stars": None, "events": 0, "site": {"at": int(ec._epoch("2026-12-20 14:50:00")), "km": job["route_km"],
                                                   "secs": max(1, int(job["time_limit_s"] * 0.5))}}
        op, payload = ea.validate("rp_job", p)
        with self.assertRaisesRegex(ValueError, NORDS):
            ec.check_action(ec.compute(self.entries, self.c, now=self.now), self.c, B, op, payload, now=self.now)


if __name__ == "__main__":
    unittest.main()
