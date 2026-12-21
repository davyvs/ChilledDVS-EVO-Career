"""Crews 2.0 module tests (6.2, 2026-12-20, B3): evo_crews.py on its own.

A small stand-in for the engine's 1.0 crew code (crew_create, crew_add, crew_drop) calls the CrewBook in the fold order
of INTEGRATION_62 F2: advance(t) -> fold -> seen(e). It covers crews2 F4 tests 2-8 and 11-21 at module level, the F7
changes (established(sid, day, t) with t = the moment being decided, REVIEW_62 #32; person_facts with the six E10 ids
and drain_changed, K50), the A7 close (dormant at 30 days, the notice at 76, the close at 90) and the settings cache of
2.8 rule 10. The engine-level tests (6.1 bytes with the switches off, degraded mode, config_diff, fault injection in
compute) need B1's hooks and live in B1's tests.

Run (idle priority, only while the servers are empty): python -m unittest test_evo_crews2 -q
"""
import datetime
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
import unittest
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.path.join(os.path.dirname(HERE), "release62", "shared", "shared_block.py")
SHARED = SHARED if os.path.exists(SHARED) else os.path.join(HERE, "shared_block.py")
STEAM = re.compile(r"7656119\d{10}")
DAY = 86400


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load("evo_crews_b3t", os.path.join(HERE, "evo_crews.py"))
T = M._epoch

ON = [{"from": "2027-01-01 00:00:00", "enabled": True, "profile": True, "roles": True, "activities": True,
       "rep": True}]
NO_REP = [{"from": "2027-01-01 00:00:00", "enabled": True, "profile": True, "roles": True, "activities": True}]
ROLES = [{"from": "2027-01-01 00:00:00", "enabled": True, "profile": True, "roles": True}]


def day_of(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def week_of(day):
    d = datetime.date.fromisoformat(day)
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=sorted)


def by_sid_what(orders):
    return sorted(orders, key=lambda o: (o[0], o[2]))


def result_line(name, text):
    """The 10.4 behaviour checks print one result line each into the test output."""
    sys.stderr.write(f"\n10.4 {name}: {text}\n")


class W:
    """The engine's crew state and fold order, in miniature. Drivers are established unless est=False."""

    def __init__(self, rows=None, mod=None, est=None, max_members=8, counted=None, can_host=False):
        v2 = {"changes": ON if rows is None else rows}
        if mod:
            v2["mod"] = mod
        self.c = {"crews": {"v2": v2}}
        self.s = M.settings(self.c)
        self.people, self.crews, self.apps, self.pending = {}, {}, {}, set()
        self.days, self.est, self.done, self.rows = {}, est, [], {}
        self.n, self.k, self.best = 0, 0, {}
        self.book = M.CrewBook(self.s, self.crews, self.people, M.Ctx(
            pay=self._pay, local_day=day_of, week_of=week_of, established=self._est, crew_apps=self.apps,
            crew_pending=self.pending, max_members=max_members, invite_s=48 * 3600,
            counted=counted or (lambda x, z: True), can_host=lambda sid, kind: can_host,
            event_done=self.done.append, crew_passes=lambda cr, sid: True, best=lambda: self.best))

    @staticmethod
    def sid_of(n):
        return "7656119" + str(9000000000 + n)

    @staticmethod
    def cid_of(founder, ts):
        return hashlib.sha256(f"web|crew_create|{founder}|{ts}".encode()).hexdigest()[:10]

    def _pay(self, p, ts, what, route, money, xp, public=True):
        p["crew_log"].append((ts, what, route, money, xp, public))

    def _est(self, sid, day, t):
        if self.est is not None:
            return self.est.level(sid, day, "drive", t)
        got = self.days.get(sid, {})
        return sum(1 for d, due in got.items() if d < day and due <= t) >= 3

    def driver(self, name, est=True):
        self.n += 1
        sid = self.sid_of(self.n)
        self.people[sid] = {"driver": name, "crew": "", "xp": 0, "money": 0, "crew_log": [],
                            "name_ts": "2026-11-01 00:00:00"}
        if est:
            self.days[sid] = {d: T(d + " 12:00:00") for d in ("2026-11-01", "2026-11-02", "2026-11-03")}
        return sid

    def tick(self, ts):
        t = T(ts) if isinstance(ts, str) else float(ts)
        self.book.advance(t)
        return t

    def crew(self, founder, name, ts, members=(), tag=""):
        t = self.tick(ts)
        cid = self.cid_of(founder, ts)
        cr = {"id": cid, "name": name, "tag": tag, "owner": founder, "founded": ts, "mode": "open", "gate": "all",
              "reqs": [], "members": {founder: ts}, "invites": {}, "kicked": set(), "closed": None}
        self.crews[cid] = cr
        self.people[founder]["crew"] = cid
        self.book.on_create(cr, founder, ts)
        self.book.seen({"type": "crew_create", "sid": founder, "ts": ts, "crew": cid, "t": t})
        for i, sid in enumerate(members):
            self.join(sid, cid, M._ts(t + i + 1))
        return cid

    def join(self, sid, cid, ts, how=""):
        t = self.tick(ts)
        cr = self.crews[cid]
        cr["members"][sid] = ts[:19]
        cr["invites"].pop(sid, None)
        cr["kicked"].discard(sid)
        self.people[sid]["crew"] = cid
        a = self.apps.get(sid)
        if a and a["state"] == "pending":
            a.update(state="joined" if a["crew"] == cid else "withdrawn", ended=ts[:19])
        self.pending.discard(sid)
        self._pay(self.people[sid], ts, f'joined the crew {cr["name"]}{how}', "Crew", 0, 0, public=False)
        self.book.on_join(cr, sid, ts, how)
        self.book.seen({"type": "crew_join", "sid": sid, "crew": cid, "ts": ts, "t": t})

    def apply(self, sid, cid, ts, note=None):
        """crew_join under review: the engine makes a pending application instead of crew_add."""
        t = self.tick(ts)
        self.apps[sid] = {"crew": cid, "at": ts, "t": t, "state": "pending", "ended": None}
        self.pending.add(sid)
        e = {"type": "crew_join", "sid": sid, "crew": cid, "ts": ts, "t": t}
        if note:
            e["note"] = note
        self.book.seen(e)

    def leave(self, sid, ts, what="left"):
        t = self.tick(ts)
        cid = self.people[sid]["crew"]
        cr = self.crews[cid]
        self.book.on_leave(cr, sid, ts, what)
        cr["members"].pop(sid)
        self.people[sid]["crew"] = ""
        if cr["owner"] == sid and cr["members"]:
            nxt = self.book.successor(cr, sid, t)
            cr["owner"] = nxt or next(iter(cr["members"]))
        if not cr["members"]:
            cr["closed"] = ts[:19]
            cr["invites"].clear()
        self.book.seen({"type": "crew_leave", "sid": sid, "crew": cid, "ts": ts, "t": t})

    def invite(self, sid, to, ts):
        t = self.tick(ts)
        cr = self.crews[self.people[sid]["crew"]]
        cr["invites"][to] = {"from": sid, "at": ts[:19], "t": t}
        self.book.seen({"type": "crew_invite", "sid": sid, "crew": cr["id"], "to": to, "ts": ts, "t": t})

    def base(self, sid, action, ts):
        t = self.tick(ts)
        return {"sig": f"web|{action}|{sid}|{ts}|0", "ts": ts, "seq": 0, "sid": sid, "t": t}

    def do(self, sid, action, params, ts):
        """check_action, then the fold of the entry it made: (entry, message); ValueError from the check."""
        e, msg = M.check(self.book, self.c, sid, self.people[sid], action, params, self.base(sid, action, ts))
        self.book.fold(e, self.people[sid], e["type"])
        self.book.seen(e)
        return e, msg

    def check(self, sid, action, params, ts):
        return M.check(self.book, self.c, sid, self.people[sid], action, params, self.base(sid, action, ts))

    def v1(self, sid, action, params, ts, cid=None):
        t = self.tick(ts)
        return M.check_v1(self.book, self.crews.get(cid or self.people[sid]["crew"]), sid, action, params, t)

    def run(self, sid, ts):
        t = self.tick(ts)
        self.book.seen({"type": "run", "sid": sid, "ts": M._ts(t), "t": t})

    def race(self, sids, ts):
        t = self.tick(ts)
        self.book.seen({"type": "race", "ts": M._ts(t), "t": t,
                        "players": [{"sid": s, "status": "finished"} for s in sids]})

    def event(self, by, cid, fmt, start, mins=60, scope="open", crews=(), vs="", pay=200, x=None, z=0.0,
              title="Friday meet", created=None, terms=None):
        self.k += 1
        ch = hashlib.sha256(f"ch|{self.k}".encode()).hexdigest()[:10]
        t0 = T(start) if isinstance(start, str) else float(start)
        tc = t0 - 7200 if created is None else (T(created) if isinstance(created, str) else float(created))
        self.book.advance(tc)
        tm = {"x": 1000.0 * self.k if x is None else x, "z": z, "r": 100}
        if pay is not None:
            tm["pay"] = pay
        tm.update(terms or {})
        row = {"id": ch, "owner": "crew", "by": by, "cat": "crew", "fmt": fmt, "crew": cid, "scope": scope,
               "crews": list(crews), "vs": vs, "title": title, "terms": tm, "from": t0, "to": t0 + mins * 60,
               "state": "upcoming", "accepted": [], "rosters": {}}
        self.rows[ch] = row
        self.book.on_challenge(dict(row, ev="create"), tc)
        return ch

    def answer(self, ch, ts, **kw):
        t = self.tick(ts)
        self.rows[ch].update(kw)
        self.book.on_challenge(dict(self.rows[ch], ev="accept"), t)

    def cancel(self, ch, by, ts):
        t = self.tick(ts)
        self.rows[ch]["state"] = "cancelled"
        self.book.on_challenge(dict(self.rows[ch], ev="cancel", cancel_by=by), t)

    def checkin(self, sid, ch, ts, going=True):
        t = self.tick(ts)
        self.book.seen({"type": "ch_rsvp", "sid": sid, "ch": ch, "going": going, "ts": M._ts(t), "t": t})

    def decide(self, ch, attended=(), result=None, t=None, att=None, checkin=None):
        row = self.rows[ch]
        t = float(row["to"]) + 600 if t is None else t
        self.book.advance(t)
        if att is None:
            att = {}
            for s in attended:
                f = {"attended": True, "mins": 30, "active": 25, "wp": 0, "done": None, "first": row["from"],
                     "last": row["to"]}
                if checkin is not None:
                    f["checkin"] = checkin.get(s)
                att[s] = f
        r = dict(row, att=att)
        if result is not None:
            r["result"] = result
        return self.book.on_result(r, t)

    def meet(self, by, cid, start, come, **kw):
        """An event with check-ins 5 minutes before the start by every driver in `come`, decided at end + 600 s."""
        ch = self.event(by, cid, kw.pop("fmt", "meet"), start, **kw)
        t0 = self.rows[ch]["from"]
        for s in come:
            self.checkin(s, ch, t0 - 300)
        return ch, self.decide(ch, come)

    def rep(self, cid, t):
        t = T(t) if isinstance(t, str) else float(t)
        self.book.advance(t)
        return self.book.rep(cid, t)


# ------------------------------------------------------------------------------------------------ emblem (F4 test 3)
class EmblemTest(unittest.TestCase):
    def test_canonical_sha_and_counts(self):
        doc = M.emblem_doc()
        self.assertEqual(hashlib.sha256(M.canonical(doc).encode()).hexdigest(), M.EMBLEM_SHA)
        self.assertEqual((len(doc["shapes"]), len(doc["glyphs"]), len(doc["pairs"])), (8, 16, 132))

    def test_default_look_is_fixed_and_valid(self):
        for i in range(200):
            cid = hashlib.sha256(str(i).encode()).hexdigest()[:10]
            a, b = M.default_look(cid), M.default_look(cid)
            self.assertEqual(a, b)
            self.assertTrue(M.pair_ok(a["c1"], a["c2"]))
            self.assertIn(a["shape"], M.SHAPES)
            self.assertIn(a["glyph"], M.GLYPHS)
        self.assertEqual(M.default_look("a1b2c3d4e5"), {"shape": "round", "glyph": "arrow", "c1": 1, "c2": 15})

    def test_pair_examples_and_guards(self):
        white = M.PALETTE_NAMES.index("white")
        ok = {M.PALETTE_NAMES[j] for j in range(16) if M.pair_ok(white, j)}
        self.assertEqual(ok, {"red", "orange", "green", "teal", "cyan", "blue", "violet", "magenta", "pink", "silver",
                              "graphite", "black"})
        self.assertFalse(M.pair_ok(True, 2))
        self.assertFalse(M.pair_ok(3, 3))
        self.assertEqual(M.chip_text_colour(12), "#0B0D12")
        self.assertEqual(M.chip_text_colour(15), "#F2F4F7")


# ------------------------------------------------------------------------------------------- text filter (F4 test 4)
class FilterTest(unittest.TestCase):
    MUST_PASS = ["Peacock Racing", "Dickens Drift", "Jewel Motors", "Grape Street", "Scunthorpe Touge", "Shitake Squad",
                 "Snow Pussycats", "Cocktail Club", "Cockpit Heroes", "Sniggering Snails", "fire retardant",
                 "Penistone Cruisers", "Squadra Nazionale", "a few niggles", "Caf\u00e9 Racers"]
    MUST_REFUSE = ["fuck", "shit", "cunt", "nigger", "fag", "nazi", "hitler", "kkk", "rape", "whore", "slut", "cock",
                   "dick", "pussy", "penis", "1488", "sieg", "heil", "retard", "f u c k", "sh1t", "fuuuck",
                   "xxfuckxx", "dickhead", "f\u00fcck", "fu\u200bck", "fu\u0441k", "\u0192uck", "fu\u0301ck",
                   "\u202ekcuf", "fu\u00adck", "a\u0301\u0302\u0303\u0304\u0305", "a" * 40]

    def test_must_pass(self):
        for s in self.MUST_PASS:
            self.assertEqual(M.clean_text(s, "desc"), s)
        for s in ("Peacock Racing", "Dickens Drift", "Scunthorpe Touge", "Cockpit Heroes"):
            self.assertEqual(M.clean_name_v2(s), s)

    def test_must_refuse(self):
        for s in self.MUST_REFUSE:
            with self.assertRaises(ValueError, msg=repr(s)):
                M.clean_text(s, "desc")
        for s in ("Fuck Crew", "Sh1t Racers", "Nazi Drift"):
            with self.assertRaises(ValueError):
                M.clean_name_v2(s)

    def test_messages_and_caps(self):
        cases = [("join discord.gg/abc", M.MSG_LINK), ("see www.example.org", M.MSG_LINK),
                 ("fu\u200bck", M.MSG_CHARS), ("a" * 40, M.MSG_LONG_WORD),
                 ("\u00e9" * 1401, "too long: 2,802 bytes of 1,400"),
                 ("1\n2\n3\n4\n5", "too many lines: 5 of 4"), ("x" * 281, "too long: 281 characters of 280")]
        for text, msg in cases:
            with self.assertRaises(ValueError) as cm:
                M.clean_text(text, "desc")
            self.assertEqual(str(cm.exception), msg)
        self.assertEqual(M.clean_text("  one  \n\n\n\ntwo  ", "rules"), "one\n\ntwo")
        with self.assertRaises(ValueError) as cm:
            M.clean_text("\u0414\u0440\u0438\u0444\u0442", "title")
        self.assertEqual(str(cm.exception), M.MSG_SHORT)
        self.assertEqual(M.clean_text("Caf\u00e9 Racers", "title"), "Caf\u00e9 Racers")

    def test_names_in_texts(self):
        with self.assertRaises(ValueError) as cm:
            M.clean_text("Ride with Speedy", "title", names=["speedy"])
        self.assertEqual(str(cm.exception), M.MSG_NAMES)
        self.assertEqual(M.clean_text("Speedyline cruise", "title", names=["speedy"]), "Speedyline cruise")

    def test_skeleton_and_reserved(self):
        self.assertEqual(M.skeleton("Night Shift"), M.skeleton("Nlght Sh1ft"))
        self.assertEqual(M.skeleton("modern"), M.skeleton("mode m"))      # rn -> m
        self.assertEqual(M.skeleton("vvolves"), M.skeleton("wolves"))
        for name in ("Admin Racing", "ChilledDvs Crew", "The Server Team", "Chilled DVS Fans"):
            self.assertTrue(M.reserved_name(name), name)
        self.assertFalse(M.reserved_name("Adminton Drifters"))


# ------------------------------------------------------------------------------- dated config and caches (F4 test 9)
class ConfigTest(unittest.TestCase):
    def test_no_enabled_row_is_none(self):
        self.assertIsNone(M.settings({}))
        self.assertIsNone(M.settings({"crews": {"v2": {"changes": []}}}))
        self.assertIsNone(M.settings({"crews": {"v2": {"changes": [{"from": "2027-01-01 00:00:00", "profile": True}]}}}))
        self.assertFalse(M.crews2_was_on({"crews": {"v2": {"changes": [{"from": "x", "enabled": False}]}}}))
        self.assertTrue(M.crews2_was_on({"crews": {"v2": {"changes": [{"from": "x", "enabled": True}]}}}))

    def test_rows_merge_by_key_from_their_time(self):
        rows = [{"from": "2027-01-05 20:00:00", "enabled": True, "profile": True},
                {"from": "2027-01-07 20:00:00", "roles": True, "trial_days": "7", "limits": {"apart_m": 500}},
                {"from": "2027-01-12 20:00:00", "activities": True, "limits": {"no_event_zones": [[0, 0, 150]]},
                 "pay": {"decay": [1, 0.5]}}]
        s = M.settings({"crews": {"v2": {"changes": rows, "junk": 1}}})
        a = M.at(s, T("2027-01-06 00:00:00"))
        self.assertTrue(a["enabled"] and a["profile"])
        self.assertFalse(a["roles"])
        b = M.at(s, T("2027-01-13 00:00:00"))
        self.assertEqual(b["trial_days"], 3)                       # a wrong type is ignored
        self.assertEqual(b["limits"]["apart_m"], 500)              # nested keys merge
        self.assertEqual(b["limits"]["checkin_before_min"], 15)
        self.assertEqual(b["limits"]["no_event_zones"], [[0, 0, 150]])
        self.assertEqual(b["pay"]["decay"], [1, 0.5])               # lists replace
        self.assertEqual(M.at(s, T("2027-01-01 00:00:00"))["enabled"], False)
        self.assertEqual(s["starts"]["roles"], T("2027-01-07 20:00:00"))
        self.assertEqual(M._frac(0.1), Fraction(1, 10))

    def test_cache_by_content_never_by_day(self):
        """2.8 rule 10: a row added during the day in the same process is used at once."""
        c = {"crews": {"v2": {"changes": [dict(ON[0])]}}}
        s1 = M.settings(c)
        t = T("2027-01-10 12:00:00")
        self.assertEqual(M.at(s1, t)["trial_days"], 3)
        c["crews"]["v2"]["changes"].append({"from": "2027-01-10 08:00:00", "trial_days": 7})
        s2 = M.settings(c)
        self.assertIsNot(s1, s2)
        self.assertEqual(M.at(s2, t)["trial_days"], 7)
        self.assertIs(M.settings(json.loads(json.dumps(c))), s2)    # same content, same settings

    def test_config_rows_lines(self):
        old = {"crews": {"v2": {"changes": [dict(ON[0])], "mod": {"a1b2c3d4e5": [{"at": "2027-01-02 00:00:00",
                                                                                 "hide": ["desc"]}]}}}}
        edited = json.loads(json.dumps(old))
        edited["crews"]["v2"]["changes"][0]["rep"] = False
        self.assertEqual(M.config_rows(old, edited), ["CREWS ROW EDITED: row 1 (from 2027-01-01 00:00:00)"])
        removed = {"crews": {"v2": {"changes": []}}}
        self.assertEqual(M.config_rows(old, removed), ["CREWS ROW REMOVED: row 1 (from 2027-01-01 00:00:00)",
                                                       "MOD ROW REMOVED: crew a1b2c3d4e5 row 1"])
        added = json.loads(json.dumps(old))
        added["crews"]["v2"]["changes"].append({"from": "2027-02-01 00:00:00", "rep": False})
        self.assertEqual(M.config_rows(old, added), [])

    def test_switch_off_row_gives_the_1_0_answers(self):
        """10.4 switch-off at module level: an on row, an Officer kick and paid attendance, then an off row."""
        rows = ON + [{"from": "2027-02-01 00:00:00", "enabled": False}]
        w = W(rows=rows)
        f, o, m, k = w.driver("Fia"), w.driver("Oli"), w.driver("Max"), w.driver("Kit")
        g, h = w.driver("Gus"), w.driver("Hal")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[o, m, k])
        w.crew(h, "Ring Rats", "2026-12-20 11:00:00", members=[g])
        cr = w.crews[cid]
        w.do(f, "crew_role", {"to": "Oli", "role": "officer"}, "2027-01-10 10:00:00")
        self.assertTrue(w.book.can(cr, o, "kick"))
        self.assertEqual(w.v1(o, "crew_kick", {"to": "Kit"}, "2027-01-11 10:00:00"), {})
        w.leave(k, "2027-01-11 10:00:00", "kicked")
        ch, orders = w.meet(f, cid, "2027-01-12 20:00:00", [f, o, m, g])
        self.assertIn((g, 200, "guest"), orders)
        for s, money, _what in orders:
            self.assertGreaterEqual(money, 0)
        logs = canon({s: w.people[s]["crew_log"] for s in w.people})
        self.assertEqual(M.config_rows({"crews": {"v2": {"changes": ON}}}, w.c), [])
        w.tick("2027-02-01 00:00:01")
        self.assertEqual(canon({s: w.people[s]["crew_log"] for s in w.people}), logs)   # no wallet line, none down
        self.assertNotIn(k, cr["members"])                                               # the kick stays
        self.assertEqual(w.decide(ch, [f, o, m, g], t=T("2027-02-01 00:00:02")), [])    # decided once, never again
        self.assertFalse(w.book.can(cr, o, "kick"))                # off: the 1.0 owner check
        self.assertTrue(w.book.can(cr, f, "kick"))
        self.assertIsNone(w.book.successor(cr, f, T("2027-02-02 00:00:00")))
        with self.assertRaises(ValueError) as cm:
            w.check(f, "crew_look", {"shape": "hex", "glyph": "bolt", "c1": 0, "c2": 15}, "2027-02-02 00:00:00")
        self.assertEqual(str(cm.exception), "crew settings are not open yet")
        self.assertEqual(w.book.rank(cr, o), 3)                    # nothing is taken back
        self.assertIsNone(w.book.next_due(T("2027-02-02 00:00:00")))
        lines = M.config_rows({"crews": {"v2": {"changes": ON}}}, w.c)
        self.assertFalse([x for x in lines if "PAY" in x or "TAKEN BACK" in x])
        result_line("switch-off", "Officer kick kept, guest paid 200 once, no wallet line after the off row, "
                                  "no PAY TAKEN BACK line, the 1.0 owner check answers")


# ------------------------------------------------------------------------------- ranks and rights (F4 tests 2 and 5)
class RanksTest(unittest.TestCase):
    def setUp(self):
        self.w = w = W()
        self.f, self.l, self.o, self.r, self.m, self.x = (w.driver(n) for n in ("Fia", "Leo", "Oli", "Rae", "Max", "Xan"))
        self.cid = w.crew(self.f, "Night Shift", "2026-12-20 10:00:00", members=[self.l, self.o, self.r, self.m],
                          tag="NS")
        self.cr = w.crews[self.cid]
        for who, role, ts in (("Leo", "leader", "2027-01-02 10:00:00"), ("Oli", "officer", "2027-01-02 10:01:00"),
                              ("Rae", "recruiter", "2027-01-02 10:02:00")):
            w.do(self.f, "crew_role", {"to": who, "role": role}, ts)

    def test_on_with_no_v2_entries_keeps_1_0(self):
        w = W()
        f, a = w.driver("Fia"), w.driver("Ann")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a])
        cr = w.crews[cid]
        w.tick("2027-01-02 00:00:00")
        self.assertEqual((cr["owner"], w.book.rank(cr, f), w.book.rank(cr, a)), (f, 5, 1))
        pv = w.book.public_v2(cr, T("2027-01-02 00:00:00"))
        self.assertEqual(pv["emblem"], M.default_look(cid))
        self.assertEqual(pv["state"], "active")

    def test_fixed_rights_and_switches(self):
        w, cr = self.w, self.cr
        w.tick("2027-01-03 00:00:00")
        rights = {s: w.book.private_v2(cr, s, T("2027-01-03 00:00:00"))["can"] for s in (self.f, self.l, self.o, self.r, self.m)}
        self.assertEqual(rights[self.m], ["events"])
        self.assertEqual(rights[self.r], ["events", "invite", "review"])
        self.assertEqual(rights[self.o], ["events", "goals", "invite", "kick", "notice", "promote", "review"])
        self.assertEqual(rights[self.l], sorted(M.RIGHTS))
        self.assertEqual(rights[self.f], sorted(M.RIGHTS))
        w.do(self.f, "crew_setup", {"members_events": False, "recruiters_review": False}, "2027-01-03 10:00:00")
        self.assertFalse(w.book.can(cr, self.m, "events"))
        self.assertFalse(w.book.can(cr, self.r, "events"))
        self.assertTrue(w.book.can(cr, self.o, "events"))
        self.assertFalse(w.book.can(cr, self.r, "review"))
        self.assertTrue(w.book.can(cr, self.o, "review"))

    def test_promote_and_kick_stay_below_your_rank(self):
        w = self.w
        with self.assertRaises(ValueError) as cm:
            w.check(self.o, "crew_role", {"to": "Max", "role": "officer"}, "2027-01-03 10:00:00")
        self.assertEqual(str(cm.exception), "you can give at most the rank Recruiter")
        with self.assertRaises(ValueError) as cm:
            w.check(self.o, "crew_role", {"to": "Leo", "role": "member"}, "2027-01-03 10:00:00")
        self.assertEqual(str(cm.exception), "Leo has your rank or a higher one")
        e, msg = w.do(self.o, "crew_role", {"to": "Max", "role": "recruiter"}, "2027-01-03 10:01:00")
        self.assertEqual(msg, "Max is Recruiter of Night Shift now")
        with self.assertRaises(ValueError) as cm:
            w.v1(self.o, "crew_kick", {"to": "Leo"}, "2027-01-03 10:02:00")
        self.assertEqual(str(cm.exception), "you can only remove members of a lower rank")
        with self.assertRaises(ValueError) as cm:
            w.v1(self.m, "crew_kick", {"to": "Rae"}, "2027-01-03 10:02:00")
        self.assertEqual(str(cm.exception), "only an Officer or higher can remove members in Night Shift")
        self.assertEqual(w.v1(self.o, "crew_kick", {"to": "Rae"}, "2027-01-03 10:03:00"), {})
        self.assertTrue(w.book.can(self.cr, self.o, "kick", to=self.r))
        self.assertFalse(w.book.can(self.cr, self.o, "kick", to=self.l))

    def test_founder_only_kinds_transfer_and_titles(self):
        w = self.w
        with self.assertRaises(ValueError) as cm:
            w.check(self.l, "crew_rename", {"name": "Day Shift"}, "2027-01-03 10:00:00")
        self.assertEqual(str(cm.exception), "only the Founder of Night Shift can rename it")
        with self.assertRaises(ValueError) as cm:
            w.check(self.l, "crew_setup", {"trial_days": 7}, "2027-01-03 10:00:00")
        self.assertEqual(str(cm.exception), "only the Founder of Night Shift can change the ranks")
        e, msg = w.do(self.f, "crew_lead", {"to": "Leo"}, "2027-01-03 10:05:00")
        self.assertEqual(msg, "Leo is the Founder of Night Shift now. You are a Leader")
        self.assertEqual((self.cr["owner"], w.book.rank(self.cr, self.f)), (self.l, 4))
        with self.assertRaises(ValueError) as cm:
            w.check(self.l, "crew_lead", {"to": "Fia"}, "2027-01-08 10:00:00")
        self.assertEqual(str(cm.exception), "Night Shift changed its Founder less than 7 days ago")
        w.do(self.l, "crew_setup", {"titles": {"officer": "Captain"}}, "2027-01-08 10:01:00")
        with self.assertRaises(ValueError) as cm:
            w.v1(self.m, "crew_kick", {"to": "Rae"}, "2027-01-08 10:02:00")
        self.assertEqual(str(cm.exception), "only a Captain or higher can remove members in Night Shift")

    def test_private_block_follows_rights(self):
        w = self.w
        w.apply(self.x, self.cid, "2027-01-03 09:00:00", note="I drive touge at night")
        t = T("2027-01-03 10:00:00")
        w.tick(t)
        rec = w.book.private_v2(self.cr, self.r, t)
        mem = w.book.private_v2(self.cr, self.m, t)
        self.assertEqual([a["name"] for a in rec["applying"]], ["Xan"])
        self.assertEqual(rec["applying"][0]["note"], "I drive touge at night")
        self.assertNotIn("applying", mem)
        self.assertIn("invited", rec)
        self.assertNotIn("invited", mem)
        self.assertIn("cfg", w.book.private_v2(self.cr, self.l, t))
        self.assertNotIn("cfg", w.book.private_v2(self.cr, self.o, t))


# --------------------------------------------------------------------------------- succession, trial (F4 tests 6, 8)
class SuccessionTest(unittest.TestCase):
    def test_before_roles_from_the_1_0_rule(self):
        w = W(rows=[{"from": "2027-02-01 00:00:00", "enabled": True, "roles": True}])
        f, a, b = w.driver("Fia"), w.driver("Ann"), w.driver("Bob")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a, b])
        w.leave(f, "2027-01-10 10:00:00")
        self.assertEqual(w.crews[cid]["owner"], a)

    def test_highest_rank_then_earliest_join(self):
        w = W()
        f, a, b, c = w.driver("Fia"), w.driver("Ann"), w.driver("Bob"), w.driver("Cid")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a, b, c])
        w.do(f, "crew_role", {"to": "Bob", "role": "officer"}, "2027-01-02 10:00:00")
        w.do(f, "crew_role", {"to": "Cid", "role": "officer"}, "2027-01-02 10:01:00")
        self.assertEqual(w.v1(f, "crew_leave", {"successor": "Bob"}, "2027-01-03 10:00:00"), {})
        with self.assertRaises(ValueError) as cm:
            w.v1(f, "crew_leave", {"successor": "Ann"}, "2027-01-03 10:00:00")
        self.assertEqual(str(cm.exception), "the next Founder changed: Bob. Leave again to confirm")
        with self.assertRaises(ValueError) as cm:
            w.v1(f, "crew_leave", {}, "2027-01-03 10:00:00")
        self.assertEqual(str(cm.exception), "Founders leave on the website or in app 6.2: Bob would become Founder")
        w.leave(f, "2027-01-03 10:01:00")
        cr = w.crews[cid]
        self.assertEqual((cr["owner"], w.book.rank(cr, b), w.book.rank(cr, c)), (b, 5, 3))

    def test_old_client_passes_when_both_rules_agree(self):
        w = W()
        f, a, b = w.driver("Fia"), w.driver("Ann"), w.driver("Bob")
        w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a, b])
        self.assertEqual(w.v1(f, "crew_leave", {}, "2027-01-03 10:00:00"), {})

    def test_only_trials_left_the_longest_serving_trial(self):
        w = W()
        f, a, b = w.driver("Fia"), w.driver("Ann"), w.driver("Bob")
        cid = w.crew(f, "Night Shift", "2027-01-10 10:00:00")
        w.join(b, cid, "2027-01-10 11:00:00")
        w.join(a, cid, "2027-01-10 12:00:00")
        cr = w.crews[cid]
        self.assertEqual((w.book.rank(cr, a), w.book.rank(cr, b)), (0, 0))
        w.leave(f, "2027-01-11 10:00:00")
        self.assertEqual((cr["owner"], w.book.rank(cr, b), w.book.rank(cr, a)), (b, 5, 0))


class TrialTest(unittest.TestCase):
    def test_trial_after_roles_from_and_auto_promotion(self):
        w = W(rows=ROLES)
        f, a, b = w.driver("Fia"), w.driver("Ann"), w.driver("Bob")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[b])
        cr = w.crews[cid]
        w.join(a, cid, "2027-01-10 12:00:00")
        self.assertEqual((w.book.rank(cr, b), w.book.rank(cr, a)), (1, 0))
        t = T("2027-01-10 13:00:00")
        self.assertEqual(w.book.member_info(cr, a, t)["trial_until"], "2027-01-13 12:00:00")
        self.assertEqual(w.book.next_due(t), int(T("2027-01-13 12:00:00")))
        w.tick("2027-01-13 11:59:59")
        self.assertEqual(w.book.rank(cr, a), 0)
        w.tick("2027-01-13 12:00:00")
        self.assertEqual(w.book.rank(cr, a), 1)
        self.assertIn("your Trial is over", w.people[a]["crew_log"][-1][1])

    def test_trial_auto_off_warns_from_day_14(self):
        w = W(rows=ROLES)
        f, a = w.driver("Fia"), w.driver("Ann")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00")
        cr = w.crews[cid]
        w.do(f, "crew_setup", {"trial_auto": False}, "2027-01-02 10:00:00")
        w.join(a, cid, "2027-01-03 10:00:00")
        w.tick("2027-01-16 10:00:00")
        self.assertEqual(w.book.rank(cr, a), 0)
        self.assertEqual(w.book.private_v2(cr, f, T("2027-01-16 10:00:00"))["warn"], [])
        w.tick("2027-01-17 10:00:00")
        self.assertIn({"kind": "trial_due", "text": "Ann has been Trial for 14 days"},
                      w.book.private_v2(cr, f, T("2027-01-17 10:00:00"))["warn"])

    def test_demotion_restarts_and_trial_days_change(self):
        w = W(rows=ROLES)
        f, a, b = w.driver("Fia"), w.driver("Ann"), w.driver("Bob")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a])
        cr = w.crews[cid]
        w.do(f, "crew_role", {"to": "Ann", "role": "trial"}, "2027-01-05 10:00:00")
        self.assertEqual(w.book.member_info(cr, a, T("2027-01-05 10:00:01"))["trial_until"], "2027-01-08 10:00:00")
        w.join(b, cid, "2027-01-06 10:00:00")
        w.do(f, "crew_setup", {"trial_days": 7}, "2027-01-07 10:00:00")
        w.tick("2027-01-09 10:00:00")
        self.assertEqual((w.book.rank(cr, a), w.book.rank(cr, b)), (0, 0))   # 7 days from their own start now
        w.tick("2027-01-12 10:00:00")
        self.assertEqual(w.book.rank(cr, a), 1)
        w.tick("2027-01-13 10:00:00")
        self.assertEqual(w.book.rank(cr, b), 1)


# ------------------------------------------------------------------------------------------------ review (F4 test 7)
class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.w = w = W()
        self.f, self.a, self.b = w.driver("Fia"), w.driver("Ann"), w.driver("Bob")
        self.cid = w.crew(self.f, "Night Shift", "2026-12-20 10:00:00", members=[self.b])
        self.cr = w.crews[self.cid]
        w.tick("2027-01-02 10:00:00")
        self.assertEqual(w.v1(self.f, "crew_rules", {"review": True}, "2027-01-02 10:00:00"), {"review": True})
        w.book.fold_rules_extra({"type": "crew_rules", "review": True, "ts": "2027-01-02 10:00:00"}, self.cr)

    def test_apply_accept_and_old_app_keeps_flag(self):
        w = self.w
        self.assertTrue(w.book.join_needs_review(self.cr))
        self.assertEqual(w.book.finder_can(self.cr, self.a, T("2027-01-02 11:00:00"), "join"), "apply")
        w.book.fold_rules_extra({"type": "crew_rules", "ts": "2027-01-02 10:30:00"}, self.cr)   # a 6.0 app
        self.assertTrue(w.book.join_needs_review(self.cr))
        w.apply(self.a, self.cid, "2027-01-02 11:00:00", note="hi")
        e, msg = w.check(self.f, "crew_review", {"to": "Ann", "ok": True}, "2027-01-02 12:00:00")
        self.assertEqual(msg, "Ann joins Night Shift as Trial")
        w.book.fold(e, w.people[self.f], "crew_review")
        self.assertEqual((w.people[self.a]["crew"], w.book.rank(self.cr, self.a)), (self.cid, 0))
        self.assertEqual(w.apps[self.a]["state"], "joined")

    def test_decline_and_reapply_after_7_days(self):
        w = self.w
        w.apply(self.a, self.cid, "2027-01-02 11:00:00")
        w.do(self.f, "crew_review", {"to": "Ann", "ok": False}, "2027-01-02 12:00:00")
        self.assertEqual(w.apps[self.a]["state"], "declined")
        with self.assertRaises(ValueError) as cm:
            w.v1(self.a, "crew_join", {}, "2027-01-08 12:00:00", cid=self.cid)
        self.assertEqual(str(cm.exception), "Night Shift declined your application: you can apply again on 2027-01-09")
        self.assertEqual(w.v1(self.a, "crew_join", {"note": "again"}, "2027-01-09 12:00:01", cid=self.cid),
                         {"note": "again"})

    def test_review_off_keeps_pending_and_full_is_refused(self):
        w = self.w
        w.apply(self.a, self.cid, "2027-01-02 11:00:00")
        w.book.fold_rules_extra({"type": "crew_rules", "review": False, "ts": "2027-01-02 11:30:00"}, self.cr)
        self.assertFalse(w.book.join_needs_review(self.cr))
        self.assertTrue(w.book.join_needs_review(self.cr, self.a))
        for i in range(6):
            w.join(w.driver(f"Fill{i}"), self.cid, f"2027-01-02 11:4{i}:00")
        with self.assertRaises(ValueError) as cm:
            w.check(self.f, "crew_review", {"to": "Ann", "ok": True}, "2027-01-02 12:00:00")
        self.assertEqual(str(cm.exception), "full")

    def test_review_flag_waits_for_roles(self):
        """2026-12-20 (6.2) review: a flag stored before roles_from is not shown (joins are still direct then)."""
        w = W(rows=[{"from": "2027-01-01 00:00:00", "enabled": True, "profile": True},
                    {"from": "2027-01-10 00:00:00", "roles": True}])
        f, a = w.driver("Fia"), w.driver("Ann")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00")
        cr = w.crews[cid]
        t = w.tick("2027-01-05 10:00:00")
        self.assertEqual(w.v1(f, "crew_rules", {"review": True}, "2027-01-05 10:00:00"), {"review": True})
        w.book.fold_rules_extra({"type": "crew_rules", "review": True, "ts": "2027-01-05 10:00:00"}, cr)
        self.assertFalse(w.book.join_needs_review(cr))
        self.assertEqual(w.book.finder_can(cr, a, t, "join"), "join")
        self.assertIs(w.book.public_v2(cr, t)["review"], False)             # the crew page must not say "apply"
        t = w.tick("2027-01-10 00:00:01")
        self.assertTrue(w.book.join_needs_review(cr))
        self.assertEqual(w.book.finder_can(cr, a, t, "join"), "apply")
        self.assertIs(w.book.public_v2(cr, t)["review"], True)


# ------------------------------------------------------------------------------- lifecycle, A7 (F4 test 6, A7 close)
class LifecycleTest(unittest.TestCase):
    def test_dormant_at_30_notice_at_76_close_at_90(self):
        w = W(rows=ROLES)
        f, a, o = w.driver("Fia"), w.driver("Ann"), w.driver("Oto")
        cid = w.crew(f, "Night Shift", "2026-12-01 10:00:00", members=[a], tag="NS")
        cr = w.crews[cid]
        base = T("2027-01-01 00:00:00")
        w.tick(base)
        self.assertEqual(w.book.public_v2(cr, base)["state"], "active")
        self.assertEqual(w.book.next_due(base + 60), int(base + 30 * DAY))
        w.tick(base + 23 * DAY)
        self.assertIn({"kind": "dormant_soon", "text": "Night Shift goes dormant on 2027-01-31 unless a member plays"},
                      w.book.private_v2(cr, f, base + 23 * DAY)["warn"])
        w.tick(base + 30 * DAY - 1)
        self.assertEqual(w.book.public_v2(cr, base + 30 * DAY - 1)["state"], "active")
        w.tick(base + 30 * DAY)
        pv = w.book.public_v2(cr, base + 30 * DAY)
        self.assertEqual((pv["state"], pv["dormant_since"]), ("dormant", "2027-01-31"))
        self.assertFalse(w.book.in_finder(cr, base + 30 * DAY))
        self.assertTrue(w.book.member_info(cr, a, base + 30 * DAY)["away"])
        self.assertEqual(w.book.next_due(base + 31 * DAY), int(base + 76 * DAY))
        w.tick(base + 76 * DAY)
        self.assertIn({"kind": "close_soon", "text": "Night Shift closes on 2027-04-01 unless a member plays"},
                      w.book.private_v2(cr, f, base + 76 * DAY)["warn"])
        w.tick(base + 90 * DAY - 1)
        self.assertFalse(cr["closed"])
        w.tick(base + 90 * DAY)
        self.assertTrue(cr["closed"])
        self.assertEqual((cr["members"], w.people[f]["crew"], w.people[a]["crew"]), ({}, "", ""))
        note = w.people[a]["crew_log"][-1]
        self.assertEqual((note[1], note[3], note[5]), ("the crew Night Shift closed: nobody in it played for 90 days",
                                                       0, False))
        self.assertTrue(all(r[3] == 0 for p in w.people.values() for r in p["crew_log"]))
        t = base + 95 * DAY
        self.assertEqual(w.book.name_free("Night Shift", "", o, t), "too close to Night Shift")
        self.assertIsNone(w.book.name_free("Night Shift", "", f, t))
        self.assertIsNone(w.book.name_free("Night Shift", "", o, base + 121 * DAY))

    def test_activity_ends_dormancy_and_switching_on_closes_nothing(self):
        w = W(rows=ROLES)
        f, a = w.driver("Fia"), w.driver("Ann")
        cid = w.crew(f, "Night Shift", "2026-06-01 10:00:00", members=[a])   # silent for 200 days before on
        cr = w.crews[cid]
        base = T("2027-01-01 00:00:00")
        w.tick(base + DAY)
        self.assertEqual(w.book.public_v2(cr, base + DAY)["state"], "active")
        w.tick(base + 31 * DAY)
        self.assertEqual(w.book.public_v2(cr, base + 31 * DAY)["state"], "dormant")
        w.run(a, base + 40 * DAY)
        self.assertEqual(w.book.public_v2(cr, base + 40 * DAY)["state"], "active")
        w.tick(base + 69 * DAY)
        self.assertEqual(w.book.public_v2(cr, base + 69 * DAY)["state"], "active")
        w.tick(base + 70 * DAY + 60)
        self.assertEqual(w.book.public_v2(cr, base + 70 * DAY + 60)["state"], "dormant")
        self.assertFalse(cr["closed"])

    def test_rename_hold_cooldown_and_formerly(self):
        w = W()
        f, a, o = w.driver("Fia"), w.driver("Ann"), w.driver("Oto")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a], tag="NS")
        cr = w.crews[cid]
        e, msg = w.do(f, "crew_rename", {"name": "Day Shift", "tag": "DS"}, "2027-01-05 10:00:00")
        self.assertEqual(msg, "Night Shift is now Day Shift [DS]. The old name stays yours for 30 days")
        self.assertEqual((cr["name"], cr["tag"]), ("Day Shift", "DS"))
        self.assertEqual(w.book.public_v2(cr, T("2027-01-06 00:00:00"))["formerly"], "Night Shift")
        with self.assertRaises(ValueError) as cm:
            w.check(f, "crew_rename", {"name": "Dusk Shift"}, "2027-01-20 10:00:00")
        self.assertEqual(str(cm.exception), "a crew can be renamed once in 30 days: again from 2027-02-04")
        self.assertEqual(w.book.name_free("Nlght Sh1ft", "", o, T("2027-01-20 00:00:00")), "too close to Night Shift")
        with self.assertRaises(ValueError) as cm:
            w.check(f, "crew_rename", {"name": "Admin Squad"}, "2027-02-05 10:00:00")
        self.assertEqual(str(cm.exception), "that name is kept for the server team")
        with self.assertRaises(ValueError) as cm:
            w.check(f, "crew_rename", {"name": "Fuck Squad"}, "2027-02-05 10:00:00")
        self.assertEqual(str(cm.exception), "pick another crew name")

    def test_found_every_7_days_and_two_joins_in_30(self):
        w = W()
        f, a = w.driver("Fia"), w.driver("Ann")
        c1 = w.crew(f, "Night Shift", "2027-01-05 10:00:00")
        w.leave(f, "2027-01-06 10:00:00")
        with self.assertRaises(ValueError) as cm:
            w.v1(f, "crew_create", {"name": "Day Shift", "tag": ""}, "2027-01-10 10:00:00")
        self.assertEqual(str(cm.exception), "you founded a crew less than 7 days ago: again from 2027-01-12")
        self.assertEqual(w.v1(f, "crew_create", {"name": "Peacock  Racing", "tag": "pr"}, "2027-01-12 10:00:01"),
                         {"name": "Peacock Racing", "tag": "PR"})
        b, c = w.driver("Bea"), w.driver("Cal")
        x = w.crew(b, "Crew X", "2027-01-12 11:00:00")
        y = w.crew(c, "Crew Y", "2027-01-12 11:00:01")
        w.join(a, x, "2027-01-13 10:00:00")
        w.leave(a, "2027-01-13 11:00:00")
        w.join(a, y, "2027-01-14 10:00:00")
        w.leave(a, "2027-01-14 11:00:00")
        with self.assertRaises(ValueError) as cm:
            w.v1(a, "crew_join", {}, "2027-01-20 10:00:00", cid=x)
        self.assertEqual(str(cm.exception), "you joined 2 crews in the last 30 days: you can join again on 2027-02-12")
        self.assertTrue(c1)

    def test_moderation_rows(self):
        f_sid = W.sid_of(1)
        cid = W.cid_of(f_sid, "2026-12-20 10:00:00")
        mod = {cid: [{"at": "2027-01-15 00:00:00", "hide": ["desc"]},
                     {"at": "2027-01-20 00:00:00", "hide": ["desc", "name"]},
                     {"at": "2027-01-25 00:00:00", "hide": ["desc"], "founder": "Leo"}]}
        w = W(mod=mod)
        f, l, o = w.driver("Fia"), w.driver("Leo"), w.driver("Oto")
        self.assertEqual(f, f_sid)
        self.assertEqual(w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[l], tag="NS"), cid)
        cr = w.crews[cid]
        w.do(f, "crew_text", {"field": "desc", "text": "Late-night touge runs."}, "2027-01-10 10:00:00")
        self.assertEqual(w.book.public_v2(cr, T("2027-01-14 23:59:59"))["desc"], "Late-night touge runs.")
        w.tick("2027-01-15 00:00:00")
        self.assertEqual(w.book.public_v2(cr, T("2027-01-15 00:00:00"))["desc"], M.HIDDEN_TEXT)
        w.tick("2027-01-20 00:00:00")
        self.assertEqual((cr["name"], cr["tag"]), (f"Crew {cid}", ""))
        self.assertEqual(w.book.name_free("Night Shift", "", o, T("2027-06-01 00:00:00")), "pick another crew name")
        e, msg = w.do(f, "crew_rename", {"name": "Dawn Patrol"}, "2027-01-21 10:00:00")
        self.assertEqual(cr["name"], "Dawn Patrol")
        self.assertEqual(w.book.public_v2(cr, T("2027-01-22 00:00:00"))["formerly"], "")
        w.tick("2027-01-25 00:00:00")
        self.assertEqual((cr["owner"], w.book.rank(cr, f)), (l, 4))

    def test_moderation_close_blocks_the_name(self):
        f_sid = W.sid_of(1)
        cid = W.cid_of(f_sid, "2026-12-20 10:00:00")
        w = W(mod={cid: [{"at": "2027-01-15 00:00:00", "close": True}]})
        f, a, o = w.driver("Fia"), w.driver("Ann"), w.driver("Oto")
        w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a])
        w.tick("2027-01-15 00:00:00")
        cr = w.crews[cid]
        self.assertTrue(cr["closed"])
        self.assertEqual(w.people[a]["crew_log"][-1][1], "the crew Night Shift was closed by the server team")
        self.assertEqual(w.book.name_free("Night Shift", "", f, T("2027-03-01 00:00:00")), "pick another crew name")


# ----------------------------------------------------------------- activities, check-in and pay (F4 tests 11 and 12)
class ActivityTest(unittest.TestCase):
    def setUp(self):
        self.w = w = W()
        self.X = [w.driver("Xa"), w.driver("Xb")]
        self.Y = [w.driver("Ya"), w.driver("Yb")]
        self.G, self.H = w.driver("Gus"), w.driver("Hal")
        self.N = w.driver("Newt", est=False)
        self.x = w.crew(self.X[0], "Crew X", "2026-12-20 10:00:00", members=self.X[1:])
        self.y = w.crew(self.Y[0], "Crew Y", "2026-12-20 11:00:00", members=self.Y[1:])

    def test_open_meet_pays_200_and_is_decided_once(self):
        w, X, G = self.w, self.X, self.G
        ch, orders = w.meet(X[0], self.x, "2027-01-12 20:00:00", X + [G])
        self.assertEqual(orders, by_sid_what([(X[0], 200, "attend"), (X[0], 0, "host"), (X[1], 200, "attend"),
                                              (G, 200, "guest")]))
        self.assertEqual(orders, by_sid_what(orders))
        self.assertEqual(w.book.outcome(ch), "held")
        self.assertEqual(w.decide(ch, X + [G]), [])

    def test_check_in_window(self):
        w, X, G = self.w, self.X, self.G
        ch = w.event(X[0], self.x, "meet", "2027-01-12 20:00:00")
        w.checkin(X[0], ch, "2027-01-12 19:50:00")
        w.checkin(X[1], ch, "2027-01-12 19:50:00")
        w.checkin(G, ch, "2027-01-12 19:44:59")            # before start - 15 min
        w.checkin(self.H, ch, "2027-01-12 19:50:00")
        w.checkin(self.H, ch, "2027-01-12 20:10:00", going=False)
        self.assertEqual(w.decide(ch, X + [G, self.H]), [])   # no checked-in guest: not held, nobody paid
        self.assertEqual(w.book.outcome(ch), "not_held")
        ch2 = w.event(X[0], self.x, "meet", "2027-01-13 20:00:00")
        for s in X:
            w.checkin(s, ch2, "2027-01-13 19:59:00")
        w.checkin(G, ch2, "2027-01-13 21:00:01")                # after the end
        self.assertEqual(w.decide(ch2, X + [G]), [])
        ch3 = w.event(X[0], self.x, "meet", "2027-01-14 20:00:00")
        stamp = {X[0]: "2027-01-14 19:58:00", X[1]: "2027-01-14 19:58:00", G: "2027-01-14 20:30:00", self.H: None}
        orders = w.decide(ch3, X + [G, self.H], checkin=stamp)  # the check-ins C2 passes
        self.assertEqual(sorted(o[0] for o in orders if o[2] != "host"), sorted(X + [G]))

    def test_idlers_count_nothing_for_presence(self):
        w, X, G = self.w, self.X, self.G
        ch = w.event(X[0], self.x, "meet", "2027-01-12 20:00:00")
        for s in X + [G]:
            w.checkin(s, ch, "2027-01-12 19:55:00")
        w.decide(ch, X + [G, self.H])                           # Hal idled in the circle without a check-in
        rep = w.rep(self.x, "2027-01-12 23:00:00")
        self.assertEqual(rep["parts"]["pr"], 5)                 # one checked-in guest
        self.assertEqual(w.book.person_facts(self.H)["crew_attended"], 0)

    def test_scopes_races_and_crewless_hosts_pay_nothing(self):
        w, X, Y, G = self.w, self.X, self.Y, self.G
        ch, orders = w.meet(X[0], self.x, "2027-01-12 20:00:00", X, scope="crew")
        self.assertEqual(w.book.outcome(ch), "held")
        self.assertTrue(orders and all(o[1] == 0 for o in orders))
        ch = w.event(X[0], self.x, "drift", "2027-01-13 20:00:00", scope="crews", crews=[self.y])
        w.answer(ch, "2027-01-13 18:30:00", accepted=[self.y])
        for s in X + [Y[0]]:
            w.checkin(s, ch, "2027-01-13 19:55:00")
        orders = w.decide(ch, X + [Y[0]])
        self.assertEqual(w.book.outcome(ch), "held")
        self.assertTrue(orders and all(o[1] == 0 for o in orders))
        ch = w.event(X[0], self.x, "race", "2027-01-14 20:00:00")
        orders = w.decide(ch, (), result={"by": [X[0], G, X[1]]})   # registered finishers, no check-in
        self.assertEqual(w.book.outcome(ch), "held")
        self.assertTrue(orders and all(o[1] == 0 for o in orders))
        w2 = W(can_host=True)
        lone, g2 = w2.driver("Lone"), w2.driver("Gil")
        ch = w2.event(lone, "", "meet", "2027-01-12 20:00:00")
        for s in (lone, g2):
            w2.checkin(s, ch, "2027-01-12 19:55:00")
        orders = w2.decide(ch, [lone, g2])
        self.assertTrue(all(o[1] == 0 for o in orders))

    def test_pay_caps_decay_ceiling_and_established(self):
        w, X, Y, G, N = self.w, self.X, self.Y, self.G, self.N
        z = w.crew(w.driver("Za"), "Crew Z", "2026-12-20 12:00:00", members=[w.driver("Zb")])
        v = w.crew(w.driver("Va"), "Crew V", "2026-12-20 13:00:00", members=[w.driver("Vb")])
        hosts = {self.x: X[0], self.y: Y[0], z: w.crews[z]["owner"], v: w.crews[v]["owner"]}

        def go(cid, start, **kw):
            mem = list(w.crews[cid]["members"])
            ch, orders = w.meet(hosts[cid], cid, start, mem + [G, N], **kw)
            return {o[0]: o[1] for o in orders if o[2] != "host"}

        self.assertEqual(go(self.x, "2027-01-11 14:00:00")[G], 200)     # Monday
        self.assertEqual(go(self.y, "2027-01-11 18:00:00")[G], 0)       # 1 paid a day
        self.assertEqual(go(z, "2027-01-12 18:00:00")[G], 200)
        self.assertEqual(go(v, "2027-01-13 18:00:00")[G], 200)
        self.assertEqual(go(self.y, "2027-01-14 18:00:00")[G], 0)       # 3 a week
        self.assertEqual(go(self.x, "2027-01-18 18:00:00")[G], 100)     # decay per host
        self.assertEqual(go(self.x, "2027-01-25 18:00:00")[G], 50)
        self.assertEqual(go(self.x, "2027-02-01 18:00:00")[G], 0)
        got = [go(self.y, "2027-02-08 18:00:00", pay=400)[G], go(z, "2027-02-09 18:00:00", pay=400)[G],
               go(v, "2027-02-10 18:00:00", pay=400)[G]]
        self.assertEqual(got[0] + got[1] + got[2], 600)                   # the weekly ceiling
        self.assertEqual(got, [400, 200, 0])
        self.assertEqual(go(self.x, "2027-02-15 18:00:00")[N], 0)                # not established

    def test_review_unpaid_meet_uses_no_attend_limit(self):
        """Review crews #4 (21/12): a meet decided while challenge money is paused (C2 sends money_on False) pays
        nothing and uses none of the 1-a-day / 3-a-week / decay limits, so a paid meet the same day still pays."""
        w, X, Y, G = self.w, self.X, self.Y, self.G
        ch = w.event(X[0], self.x, "meet", "2027-01-11 14:00:00")
        for s in X + [G]:
            w.checkin(s, ch, w.rows[ch]["from"] - 300)
        w.rows[ch]["money_on"] = False
        orders = w.decide(ch, X + [G])
        self.assertTrue(orders and all(o[1] == 0 for o in orders))
        self.assertEqual(w.book.outcome(ch), "held")
        ch2, orders2 = w.meet(Y[0], self.y, "2027-01-11 18:00:00", list(w.crews[self.y]["members"]) + [G])
        self.assertEqual({o[0]: o[1] for o in orders2 if o[2] != "host"}[G], 200)

    def test_review_pay_cut_gives_the_limits_back(self):
        """Review leftovers 21/12: what Challenges did not pay (weekly mint cap, no career) goes back to the attend
        limits: nothing paid = the visit counts for nothing; a part paid = the rest back under the week ceiling."""
        w, X, Y, G = self.w, self.X, self.Y, self.G
        ch, orders = w.meet(X[0], self.x, "2027-01-11 14:00:00", X + [G])
        self.assertEqual({o[0]: o[1] for o in orders if o[2] != "host"}[G], 200)
        w.book.pay_cut(ch, G, 200, 0)
        w.book.pay_cut(ch, G, 200, 0)                           # twice: nothing more given back
        ch2, orders2 = w.meet(Y[0], self.y, "2027-01-11 18:00:00", list(w.crews[self.y]["members"]) + [G])
        self.assertEqual({o[0]: o[1] for o in orders2 if o[2] != "host"}[G], 200)    # the day's 1 paid visit is free
        w.book.pay_cut(ch2, G, 200, 50)
        pw = w.book._p(G)["pw"][w.book._week(w.book._day(w.rows[ch2]["to"]))]
        self.assertEqual(pw, [1, 50])
        w.book.pay_cut("no-such-event", G, 200, 0)              # unknown: no change, no error
        self.assertEqual(pw, [1, 50])

    def test_stored_amount_survives_a_later_pay_row(self):
        w = W(rows=ON + [{"from": "2027-01-20 00:00:00", "pay": {"attend": 100}}])
        X, G = [w.driver("Xa"), w.driver("Xb")], w.driver("Gus")
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        ch = w.event(X[0], x, "meet", "2027-01-21 20:00:00", created="2027-01-19 10:00:00", pay=None)
        for s in X + [G]:
            w.checkin(s, ch, "2027-01-21 19:55:00")
        self.assertEqual({o[0]: o[1] for o in w.decide(ch, X + [G])}[G], 200)
        ch2 = w.event(X[0], x, "meet", "2027-01-28 20:00:00", created="2027-01-21 22:00:00", pay=None)
        for s in X + [G]:
            w.checkin(s, ch2, "2027-01-28 19:55:00")
        self.assertEqual({o[0]: o[1] for o in w.decide(ch2, X + [G])}[G], 50)   # 100 x 1/2 (second at this host)

    def test_can_create_messages(self):
        zone = [{"from": "2027-01-01 00:00:00", "limits": {"no_event_zones": [[0, 0, 300]]}}]
        w = W(rows=ON + zone, counted=lambda x, z: abs(x) < 50000)
        f, a, t_ = w.driver("Fiona"), w.driver("Annika"), w.driver("Tilda")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a])
        w.join(t_, cid, "2027-01-10 10:00:00")
        now = w.tick("2027-01-10 12:00:00")
        row = {"fmt": "meet", "crew": cid, "scope": "open", "from": now + 3 * DAY, "to": now + 3 * DAY + 3600,
               "terms": {"x": 100.0, "z": 100.0}, "title": "Sunday meet"}
        self.assertEqual(w.book.can_create(f, row, now, True), "this place is inside a no-event zone")
        self.assertEqual(w.book.can_create(f, dict(row, terms={"x": 90000.0, "z": 0.0}), now, True),
                         "pick a place on a road")
        far = dict(row, terms={"x": 2000.0, "z": 0.0})
        self.assertIsNone(w.book.can_create(f, far, now, True))
        self.assertEqual(w.book.can_create(t_, far, now, True), "only a Member or higher can create events in Night Shift")
        self.assertEqual(w.book.can_create(f, dict(far, title="Meet with Annika"), now, True), M.MSG_NAMES)
        self.assertIsNone(w.book.can_create(f, dict(far, title="Meet with Ann"), now, True))   # 3 letters: fine
        w.event(f, cid, "meet", row["from"], x=2100.0, created=now)
        self.assertEqual(w.book.can_create(a, dict(far, fmt="drift"), now, False),
                         "another event is within 400 m at that time")
        w2 = W(rows=[{"from": "2027-01-01 00:00:00", "enabled": True, "roles": True}])
        f2 = w2.driver("Fia")
        c2 = w2.crew(f2, "Night Shift", "2026-12-20 10:00:00")
        self.assertEqual(w2.book.can_create(f2, dict(far, crew=c2), now, True), "crew activities are not open yet")
        w3 = W()
        f3 = w3.driver("Fia")
        c3 = w3.crew(f3, "Night Shift", "2026-12-20 10:00:00")
        self.assertEqual(w3.book.can_create(f3, dict(far, crew=c3), now, True), "an open event needs 2 members past Trial")


# --------------------------------------------------------------------------- REVIEW_62 #32 and the established rule
class EstablishedTest(unittest.TestCase):
    def _run(self, third_due):
        sb = _load("shared_block_b3t", SHARED)
        est = sb.EstDays(sb.shared_rules({}, None), day_of)
        w = W(est=est)
        X = [w.driver("Xa", est=False), w.driver("Xb", est=False)]
        G, H = w.driver("Gus", est=False), w.driver("Hal", est=False)
        for s in X + [H]:
            for d in ("2027-01-02", "2027-01-03", "2027-01-04"):
                t = T(d + " 12:00:00")
                est.see({"type": "run", "sid": s}, t, t, d)
        for d in ("2027-01-03", "2027-01-04"):
            t = T(d + " 12:00:00")
            est.see({"type": "run", "sid": G}, t, t, d)
        if third_due is not None:
            t = T("2027-01-05 12:00:00")
            est.see({"type": "run", "sid": G}, t, third_due, "2027-01-05")
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        ch, orders = w.meet(X[0], x, "2027-01-08 20:00:00", X + [G, H])
        return orders, G, w

    def test_a_late_line_after_a_decision_never_changes_it(self):
        decided = T("2027-01-08 21:10:00")
        before, g, _ = self._run(None)
        late, _, _ = self._run(decided + 3600)
        early, _, _ = self._run(T("2027-01-05 12:00:00"))
        self.assertEqual(late, before)
        self.assertEqual({o[0]: o[1] for o in late if o[2] == "guest"}[g], 0)
        self.assertEqual({o[0]: o[1] for o in early if o[2] == "guest"}[g], 200)

    def test_book_forwards_with_the_moment(self):
        seen = []
        w = W()
        w.book.ctx.established = lambda sid, day, t: seen.append((sid, day, t)) or day > "2027-01-05"
        self.assertTrue(w.book.established("s", "2027-01-06", 5.0))
        self.assertFalse(w.book.established("s", "2027-01-04", 6.0))
        self.assertEqual(seen, [("s", "2027-01-06", 5.0), ("s", "2027-01-04", 6.0)])
        w.book.ctx.established = None
        self.assertFalse(w.book.established("s", "2027-01-06", 5.0))

    def test_ledger_actions_are_no_driving_days(self):
        sb = _load("shared_block_b3t2", SHARED)
        est = sb.EstDays(sb.shared_rules({}, None), day_of)
        for d in ("2027-01-02", "2027-01-03", "2027-01-04"):
            t = T(d + " 12:00:00")
            est.see({"type": "crew_pref", "sid": "s"}, t, t, d)
        w = W(est=est)
        self.assertFalse(w.book.established("s", "2027-01-08", T("2027-01-08 00:00:00")))


# ------------------------------------------------------------------------------------------ badge facts (K50, E10)
class FactsTest(unittest.TestCase):
    def test_person_facts_and_drain_changed(self):
        w = W()
        X, Y = [w.driver("Xa"), w.driver("Xb")], [w.driver("Ya"), w.driver("Yb")]
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        y = w.crew(Y[0], "Crew Y", "2026-12-20 11:00:00", members=Y[1:])
        w.book.drain_changed()
        w.meet(X[0], x, "2027-01-12 20:00:00", X + [Y[0]])
        self.assertEqual(w.book.drain_changed(), sorted(X + [Y[0]]))
        self.assertEqual(w.book.drain_changed(), [])
        fx, fy = w.book.person_facts(X[0]), w.book.person_facts(Y[0])
        self.assertTrue(set(M.FACT_IDS) <= set(fx))
        self.assertEqual((fx["crew_hosted"], fx["crew_attended"], fx["crew_visits"]), (1, 1, 0))
        self.assertEqual((fy["crew_hosted"], fy["crew_attended"], fy["crew_visits"]), (0, 1, 1))
        w.meet(X[1], x, "2027-01-19 20:00:00", X + [Y[0]])
        self.assertEqual(w.book.person_facts(Y[0])["crew_visits"], 1)        # distinct crews
        self.assertEqual(w.book.person_facts(Y[0])["crew_attended"], 2)
        self.assertEqual((fy["crew"], fy["rank"], fy["tag"]), (y, 5, ""))

    def test_facts_count_from_the_part_start(self):
        rows = [{"from": "2027-01-01 00:00:00", "enabled": True, "roles": True},
                {"from": "2027-01-15 00:00:00", "activities": True}]
        w = W(rows=rows)
        X, G = [w.driver("Xa"), w.driver("Xb")], w.driver("Gus")
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        ch, orders = w.meet(X[0], x, "2027-01-12 20:00:00", X + [G])
        self.assertEqual((orders, w.book.outcome(ch)), ([], "not_held"))
        self.assertEqual(w.book.drain_changed(), [])
        self.assertEqual(w.book.person_facts(X[0])["crew_hosted"], 0)
        w.meet(X[0], x, "2027-01-16 20:00:00", X + [G])
        self.assertEqual(w.book.person_facts(X[0])["crew_hosted"], 1)

    def test_goal_vs_and_builder_facts(self):
        w = W()
        X, Y = [w.driver("Xa"), w.driver("Xb")], [w.driver("Ya"), w.driver("Yb")]
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        y = w.crew(Y[0], "Crew Y", "2026-12-20 11:00:00", members=Y[1:])
        g = w.event(X[0], x, "goal", "2027-01-10 10:00:00", mins=3 * 1440, scope="crew")
        w.decide(g, (), result={"ok": True, "by": X})
        self.assertEqual([w.book.person_facts(s)["crew_goals"] for s in X], [1, 1])
        v = w.event(X[0], x, "vs", "2027-01-14 20:00:00", scope="crews", crews=[y], vs=y)
        w.answer(v, "2027-01-14 18:30:00", accepted=[y], rosters={x: X, y: Y})
        w.decide(v, (), result={"points": {x: 18, y: 14}, "by": X})
        self.assertEqual(w.book.outcome(v), "won")
        self.assertEqual([w.book.person_facts(s)["crew_vs_won"] for s in X + Y], [1, 1, 0, 0])
        cr = w.crews[x]
        w.book._rep_parts = lambda c, xx, t: {"rep": 205, "parts": {}}
        w.tick("2027-01-16 00:00:00")
        self.assertEqual(w.book._c(cr)["tier"], 2)
        self.assertEqual(w.book.person_facts(X[0])["crew_builder"], 1)       # creator, still in the crew
        self.assertEqual(w.book.person_facts(X[1])["crew_builder"], 0)


# ------------------------------------------------------------------------------------------ Rep (F4 tests 13 and 14)
class RepTest(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual([M._rhu(Fraction(n, d)) for n, d in ((1, 2), (49, 10), (29125, 1000), (5, 16))], [1, 5, 29, 0])
        self.assertEqual([M._ratio_pct(a, b) for a, b in ((3, 4), (9, 12), (11, 12), (11, 42), (5, 6), (1, 8))],
                         [75, 75, 92, 26, 83, 13])
        w = W()
        R = M.at(w.s, T("2027-01-02 00:00:00"))["rep_rules"]
        self.assertEqual([w.book._f(d, R) for d in (0, 14, 15, 22, 30, 31)],
                         [1, 1, Fraction(15, 16), Fraction(1, 2), 0, 0])

    def test_d4_example_177_against_26(self):
        w = W(max_members=50)
        A = [w.driver(f"Ace{i}") for i in range(4)]
        G = [w.driver(f"Guest{i}") for i in range(6)]
        Z = [w.driver("Zed0"), w.driver("Zed1")]
        B = [w.driver(f"Bee{i}") for i in range(40)]
        a = w.crew(A[0], "Crew A", "2026-12-20 10:00:00", members=A[1:])
        z = w.crew(Z[0], "Zulu", "2026-12-20 11:00:00", members=Z[1:])
        b = w.crew(B[0], "Crew B", "2026-12-20 12:00:00", members=B[1:])
        now = T("2027-03-01 12:00:00")

        def at_age(days):
            return now - days * DAY - 2 * 3600

        w.meet(A[0], a, at_age(23), A[:3] + G[:3])
        w.meet(A[0], a, at_age(16), A[:3] + G[3:])
        for i, age in enumerate((13, 12, 12, 11, 11)):          # 10 members of B finish races together
            w.race(B[2 * i:2 * i + 2], at_age(age) + 3 * 3600 + i)
        w.meet(A[0], a, at_age(9), A[:3] + G[:3])
        w.meet(Z[0], z, at_age(5), Z + [A[3]])                  # A's fourth member visits another crew
        for s in B[10:]:
            w.run(s, at_age(4))                                 # the other 30 play, but not together
        goal = w.event(A[0], a, "goal", at_age(3), mins=2 * 1440, scope="crew")
        w.meet(A[0], a, at_age(2), A[:3] + G[3:])
        w.decide(goal, (), result={"ok": True, "by": A[:2]})
        ra, rb = w.rep(a, now), w.rep(b, now)
        self.assertEqual(ra["parts"], {"ev": 29, "pr": 40, "pt": 83, "ch": 25, "cp": 0, "co": 0})
        self.assertEqual(ra["rep"], 177)
        self.assertEqual(rb["parts"], {"ev": 0, "pr": 0, "pt": 26, "ch": 0, "cp": 0, "co": 0})
        self.assertEqual(rb["rep"], 26)
        self.assertEqual(w.rep(a, now + 3600)["rep"], 177)          # an hour later, same day: same Rep
        result_line("D4 example", f'Crew A {ra["rep"]} {ra["parts"]}, Crew B {rb["rep"]} {rb["parts"]}')

    def test_pt_kick_does_not_raise_it_for_14_days(self):
        w = W()
        X = [w.driver(f"X{i}") for i in range(4)]
        G = w.driver("Gus")
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        w.meet(X[0], x, "2027-01-10 20:00:00", X[:2] + [G])
        w.run(X[2], "2027-01-10 22:00:00")
        w.run(X[3], "2027-01-10 22:00:00")
        self.assertEqual(w.rep(x, "2027-01-11 12:00:00")["parts"]["pt"], 50)    # (2+1)/(4+2)
        w.leave(X[2], "2027-01-11 13:00:00", "kicked")
        w.leave(X[3], "2027-01-11 13:00:01", "kicked")
        self.assertEqual(w.rep(x, "2027-01-12 12:00:00")["parts"]["pt"], 50)
        w.meet(X[0], x, "2027-01-23 20:00:00", X[:2] + [G])
        self.assertEqual(w.rep(x, "2027-01-24 12:00:00")["parts"]["pt"], 50)    # leavers count for 14 days
        self.assertEqual(w.rep(x, "2027-01-25 12:00:00")["parts"]["pt"], 75)    # then (2+1)/(2+2)

    def test_e_needs_guest_weight_best_per_day_and_reliability(self):
        w = W()
        X, Y = [w.driver("Xa"), w.driver("Xb"), w.driver("Xc")], [w.driver("Ya"), w.driver("Yb"), w.driver("Yc")]
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        w.crew(Y[0], "Crew Y", "2026-12-20 11:00:00", members=Y[1:])
        w.meet(X[0], x, "2027-01-11 12:00:00", X + Y)        # 3 guests of one crew: 2 count, v = 2 + 3 + 4 = 9
        self.assertEqual(w.rep(x, "2027-01-11 14:00:00")["parts"]["ev"], 9)
        w.meet(X[0], x, "2027-01-11 15:00:00", X + Y[:2])    # the same two guests the same day: v = 0
        self.assertEqual(w.rep(x, "2027-01-11 23:00:00")["parts"]["ev"], 9)
        late = w.event(X[1], x, "meet", "2027-01-12 20:00:00")
        w.cancel(late, X[1], "2027-01-12 19:30:00")          # late cancel: announced, not held
        self.assertEqual(w.rep(x, "2027-01-12 23:00:00")["parts"]["ev"], 7)     # 9 x (2+2)/(3+2) = 7.2
        self.assertEqual(len(w.done), 1)
        self.assertEqual((w.done[0]["held"], w.done[0]["organizer"]), (False, X[1]))

    def test_cp_co_and_ch(self):
        w = W()
        X, Y = [w.driver("Xa"), w.driver("Xb")], [w.driver("Ya"), w.driver("Yb")]
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        y = w.crew(Y[0], "Crew Y", "2026-12-20 11:00:00", members=Y[1:])

        def vs(start, result=None, accept=True, rosters=None):
            ch = w.event(X[0], x, "vs", start, scope="crews", crews=[y], vs=y)
            w.answer(ch, T(start) - 3600, accepted=[y] if accept else [], rosters=rosters or {x: X, y: Y})
            w.decide(ch, (), result=result or {})
            return w.book.outcome(ch)

        self.assertEqual(vs("2027-01-10 20:00:00", {"points": {x: 18, y: 14}}), "won")
        self.assertEqual((w.rep(x, "2027-01-11 00:30:00")["parts"]["cp"], w.rep(y, "2027-01-11 00:30:00")["parts"]["cp"]),
                         (40, 0))
        self.assertEqual(vs("2027-01-17 20:00:00", {"points": {x: 10, y: 10}}), "draw")
        self.assertEqual(w.rep(x, "2027-01-18 00:30:00")["parts"]["cp"], 50)      # 40 + 40 x 1/2 x 1/2
        self.assertEqual(vs("2027-01-19 20:00:00", accept=False), "lapsed")
        self.assertEqual(vs("2027-01-20 20:00:00", rosters={x: X, y: Y[:1]}), "walkover")
        self.assertEqual(w.rep(x, "2027-01-21 00:30:00")["parts"]["cp"], 50)
        self.assertEqual(w.book.public_v2(w.crews[x], T("2027-01-21 00:30:00"))["life"]["vs"], [2, 1, 0])
        for day in ("2027-01-22", "2027-01-23"):
            ch = w.event(X[0], x, "meet", day + " 20:00:00", scope="crews", crews=[y])
            w.answer(ch, day + " 18:30:00", accepted=[y])
            for s in X + [Y[0]]:
                w.checkin(s, ch, day + " 19:55:00")
            w.decide(ch, X + [Y[0]])
        self.assertEqual(w.rep(x, "2027-01-24 00:30:00")["parts"]["co"], 38)       # 25 + 12.5
        self.assertEqual(w.rep(y, "2027-01-24 00:30:00")["parts"]["co"], 38)
        for fmt, start in (("goal", "2027-01-25 10:00:00"), ("goal", "2027-01-26 10:00:00"),
                           ("counter", "2027-01-27 10:00:00"), ("record", "2027-01-28 10:00:00")):
            ch = w.event(X[0], x, fmt, start, mins=600, scope="crew")
            w.decide(ch, (), result={"ok": True, "by": X[:1]})
        self.assertEqual(w.rep(x, "2027-01-29 12:00:00")["parts"]["ch"], 50)       # 1 per format, 2 a week

    def test_tier_hysteresis_and_cotm(self):
        w = W()
        crews = []
        for i in range(3):
            s = [w.driver(f"C{i}a"), w.driver(f"C{i}b")]
            crews.append(w.crew(s[0], f"Crew {i}", f"2026-12-2{i} 10:00:00", members=s[1:]))
        cr = w.crews[crews[0]]
        vals = {"2027-01-05": 100, "2027-01-06": 95, "2027-01-07": 90, "2027-01-08": 120, "2027-01-09": 205}
        real = w.book._rep_parts
        w.book._rep_parts = lambda c, x, t: ({"rep": vals.get(day_of(t), 0), "parts": {}} if c is cr else real(c, x, t))
        tiers = []
        for d in sorted(vals):
            w.tick(d + " 00:00:00")
            tiers.append(w.book._c(cr)["tier"])
        self.assertEqual(tiers, [1, 1, 0, 1, 2])
        self.assertEqual(w.book._c(cr)["peak"], 2)
        w.book._rep_parts = real
        for s in list(w.people):
            w.run(s, "2027-01-20 12:00:00")
        w.tick("2027-02-01 00:00:00")
        cotm = w.book.board_extra(T("2027-02-01 00:00:00")).get("cotm")
        self.assertEqual(cotm["month"], "2027-01")
        self.assertIn(cotm["id"], crews)
        w2 = W()
        for i in range(2):
            s = [w2.driver(f"C{i}a"), w2.driver(f"C{i}b")]
            w2.crew(s[0], f"Crew {i}", f"2026-12-2{i} 10:00:00", members=s[1:])
        for s in list(w2.people):
            w2.run(s, "2027-01-20 12:00:00")
        w2.tick("2027-02-01 00:00:00")
        self.assertEqual(w2.book.board_extra(T("2027-02-01 00:00:00")), {})

    def test_a_shorter_tier_list_never_fails_the_book(self):
        """2026-12-20 (6.2) review: a later row with 2 tiers while a crew sits at tier 3 (lists replace, F5). Before
        the fix the midnight snapshot raised IndexError, which fails the CrewBook (degraded mode for every driver)."""
        w = W(rows=ON + [{"from": "2027-02-01 00:00:00", "rep_rules": {"tiers": [100, 200]}}])
        f, a = w.driver("Fia"), w.driver("Ann")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[a])
        cr = w.crews[cid]
        w.book._rep_parts = lambda c, x, t: {"rep": 350, "parts": {}}
        w.tick("2027-01-31 12:00:00")
        self.assertEqual(w.book._c(cr)["tier"], 3)
        t = w.tick("2027-02-01 12:00:00")
        self.assertFalse(w.book.failed)
        self.assertEqual(w.book._c(cr)["tier"], 2)                           # the top of the shorter ladder
        rep = w.book.private_v2(cr, f, t)["rep"]
        self.assertEqual((rep["tier"], rep["next_tier"], rep["to_next"]), (2, 0, 0))

    def test_cartel_of_four(self):
        """F4 test 13: 4 drivers in 2 crews host each other twice a week for 8 weeks."""
        w = W()
        X, Y = [w.driver("Xa"), w.driver("Xb")], [w.driver("Ya"), w.driver("Yb")]
        x = w.crew(X[0], "Crew X", "2026-12-01 10:00:00", members=X[1:])
        y = w.crew(Y[0], "Crew Y", "2026-12-01 11:00:00", members=Y[1:])
        monday = T("2027-01-04 12:00:00")
        paid, by_host = {s: [] for s in X + Y}, {}
        reps, ev_parts = [], []
        for d in range(56):
            day = M._ts(monday + d * DAY)[:10]
            wd = d % 7
            host = x if wd in (1, 4) else (y if wd in (2, 5) else None)
            if host:
                by = X[0] if host == x else Y[0]
                ch, orders = w.meet(by, host, day + " 20:00:00", X + Y)
                for s, money, what in orders:
                    if what != "host":
                        paid[s].append((day, money))
                        if money:
                            by_host.setdefault((s, host), []).append((day, money))
            t = T(day + " 23:30:00")
            for cid in (x, y):
                r = w.rep(cid, t)
                reps.append((d, r["rep"]))
                ev_parts.append((d, r["parts"]["ev"]))
        self.assertLess(max(r for _, r in reps), 110)
        self.assertLess(max(r for d, r in reps if d >= 35), 100)
        self.assertEqual(max(e for d, e in ev_parts if d >= 38), 0)
        self.assertLessEqual(max(e for d, e in ev_parts if d >= 35), 1)
        for s in X + Y:
            weeks = {}
            for day, money in paid[s]:
                weeks[week_of(day)] = weeks.get(week_of(day), 0) + money
            self.assertLessEqual(max(weeks.values()), 600)
            for i in range(56):
                lo = M._ts(monday + i * DAY)[:10]
                hi = M._ts(monday + (i + 30) * DAY)[:10]
                self.assertLessEqual(sum(m for day, m in paid[s] if lo <= day < hi), 700)
            for host in (x, y):
                first = [m for day, m in by_host.get((s, host), []) if day < "2027-02-04"]
                self.assertEqual(first, [200, 100, 50])
        week_max = max(sum(m for day, m in paid[s] if week_of(day) == wk) for s in X + Y
                       for wk in {week_of(day) for day, _ in paid[s]})
        roll_max = max(sum(m for day, m in paid[s]
                           if M._ts(monday + i * DAY)[:10] <= day < M._ts(monday + (i + 30) * DAY)[:10])
                       for s in X + Y for i in range(56))
        result_line("cartel", f"max Rep {max(r for _, r in reps)} (< 110), from week 6 "
                              f"{max(r for d, r in reps if d >= 35)} (< 100), Events part 0 from day 38, "
                              f"pay per driver at most {week_max} a week and {roll_max} in 30 days, "
                              f"per host 200/100/50")


# --------------------------------------------------------------------- snapshot, limits, cancels (F4 tests 15 and 16)
class LimitsTest(unittest.TestCase):
    def test_snapshot_at_the_start(self):
        w = W()
        X, Y = [w.driver("Xa"), w.driver("Xb"), w.driver("Xc")], [w.driver("Ya"), w.driver("Yb")]
        x = w.crew(X[0], "Crew X", "2026-12-20 10:00:00", members=X[1:])
        y = w.crew(Y[0], "Crew Y", "2026-12-20 11:00:00", members=Y[1:])
        ch = w.event(X[0], x, "vs", "2027-01-10 20:00:00", scope="crews", crews=[y], vs=y)
        w.answer(ch, "2027-01-10 18:30:00", accepted=[y], rosters={x: X[:2], y: Y})
        w.tick("2027-01-10 20:00:00")
        w.do(X[0], "crew_setup", {"prize_share": "top"}, "2027-01-10 20:05:00")
        w.leave(X[2], "2027-01-10 20:06:00", "kicked")
        self.assertEqual(w.book.share_of(ch), "split")
        self.assertEqual(w.book.prize_share(x, T("2027-01-10 20:05:00")), "top")        # review #2: the accessor
        self.assertEqual((w.book.prize_share(y, None), w.book.prize_share("nope", None)), ("split", "split"))
        self.assertEqual(w.book.guest_status(x, X[2], T("2027-01-10 20:00:00")), "member")
        self.assertEqual(w.book.guest_status(x, Y[0], T("2027-01-10 20:00:00")), "guest")

    def test_caps_and_format_slot(self):
        w = W()
        f, l, m, n = w.driver("Fia"), w.driver("Leo"), w.driver("Max"), w.driver("Ned")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[l, m, n])
        w.do(f, "crew_role", {"to": "Leo", "role": "leader"}, "2027-01-02 10:00:00")
        now = w.tick("2027-01-04 10:00:00")
        fmts = ("meet", "drift", "cruise", "race")

        def row(i, fmt, days=9):
            return {"fmt": fmt, "crew": cid, "scope": "open", "from": now + (days + i) * DAY,
                    "to": now + (days + i) * DAY + 3600, "terms": {"x": 5000.0 * (i + 1), "z": 0.0}, "title": "Meet up"}

        for i in range(3):
            self.assertIsNone(w.book.can_create(m, row(i, fmts[i]), now, True))
            w.event(m, cid, fmts[i], now + (9 + i) * DAY, created=now, x=5000.0 * (i + 1))
        self.assertEqual(w.book.can_create(m, row(3, "race"), now, True), "you have 3 upcoming events already")
        self.assertIsNone(w.book.can_create(l, row(3, "race"), now, True))    # Leaders: the crew total only
        for i in range(3, 6):
            w.event(l, cid, "race", now + (9 + i) * DAY, created=now, x=5000.0 * (i + 1))
        self.assertEqual(w.book.can_create(n, row(7, "meet"), now, True), "your crew has 6 upcoming events already")
        w2 = W()
        f2, a2 = w2.driver("Fia"), w2.driver("Ann")
        c2 = w2.crew(f2, "Night Shift", "2026-12-20 10:00:00", members=[a2])
        t2 = w2.tick("2027-01-04 10:00:00")
        w2.event(f2, c2, "meet", t2 + 3 * DAY, created=t2, x=0.0)
        near = {"fmt": "meet", "crew": c2, "scope": "open", "from": t2 + 5 * DAY, "to": t2 + 5 * DAY + 3600,
                "terms": {"x": 9000.0, "z": 0.0}, "title": "Meet up"}
        self.assertEqual(w2.book.can_create(f2, near, t2, True), "your crew has a meet in the next 7 days already")
        self.assertIsNone(w2.book.can_create(f2, dict(near, fmt="drift"), t2, True))
        later = dict(near, **{"from": t2 + 8 * DAY, "to": t2 + 8 * DAY + 3600})
        self.assertIsNone(w2.book.can_create(f2, later, t2, True))

    def test_cancels(self):
        w = W()
        f, o, m, g = w.driver("Fia"), w.driver("Oli"), w.driver("Max"), w.driver("Gus")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[o, m])
        w.do(f, "crew_role", {"to": "Oli", "role": "officer"}, "2027-01-02 10:00:00")
        a = w.event(m, cid, "meet", "2027-01-12 20:00:00")
        w.cancel(a, o, "2027-01-12 19:30:00")                  # a higher rank, late: free
        self.assertEqual(w.book.outcome(a), "cancelled")
        self.assertEqual(w.done, [])
        b = w.event(m, cid, "meet", "2027-01-13 20:00:00", created="2027-01-10 10:00:00")
        w.leave(m, "2027-01-11 10:00:00")                        # the creator leaves: cancelled, never announced
        self.assertEqual(w.book.outcome(b), "cancelled")
        self.assertEqual(w.done, [])
        c = w.event(f, cid, "meet", "2027-01-14 20:00:00")
        w.cancel(c, f, "2027-01-14 19:30:00")
        d = w.event(f, cid, "meet", "2027-01-15 20:00:00")
        w.cancel(d, f, "2027-01-15 19:30:00")                  # second late cancel that week: not counted again
        self.assertEqual([e["id"] for e in w.done], [c])
        self.assertTrue(g)


# ----------------------------------------------------------------- exports, determinism, next_due (F4 17, 18, 19, 20)
def _scenario():
    w = W()
    X = [w.driver("Xavier"), w.driver("Xenia"), w.driver("Xerxes")]
    Y = [w.driver("Yara"), w.driver("Yusuf")]
    G = w.driver("Gustav")
    x = w.crew(X[0], "Night Shift", "2026-12-20 10:00:00", members=X[1:], tag="NS")
    y = w.crew(Y[0], "Ring Rats", "2026-12-20 11:00:00", members=Y[1:], tag="RR")
    w.do(X[1], "crew_pref", {"named": True}, "2027-01-02 10:00:00")
    w.do(X[0], "crew_text", {"field": "desc", "text": "Late-night touge runs."}, "2027-01-02 10:01:00")
    w.do(X[0], "crew_look", {"shape": "shield", "glyph": "piston", "c1": 1, "c2": 12}, "2027-01-02 10:02:00")
    w.do(X[0], "crew_profile", {"specs": ["touge", "drift"], "langs": ["en", "nl"], "tone": "casual",
                                "focus": "Night runs"}, "2027-01-02 10:03:00")
    w.meet(X[0], x, "2027-01-12 20:00:00", X[:2] + [G])
    ch = w.event(X[0], x, "drift", "2027-01-13 20:00:00", scope="crews", crews=[y], title="Joint drift night",
                 created="2027-01-13 08:00:00")
    w.answer(ch, "2027-01-13 10:00:00", accepted=[y])
    for s in X[:2] + [Y[0]]:
        w.checkin(s, ch, "2027-01-13 19:55:00")
    w.decide(ch, X[:2] + [Y[0]])
    w.event(X[0], x, "meet", "2027-01-20 20:00:00", created="2027-01-14 10:00:00", title="Sunday meet")
    w.event(X[0], x, "cruise", "2027-01-21 20:00:00", created="2027-01-14 10:00:00", scope="crews", crews=[y],
            title="Secret cruise")
    return w, X, Y, G, x, y


def _det_dump():
    w, X, Y, G, x, y = _scenario()
    t = w.tick("2027-01-14 12:00:00")
    out = {"rules": w.book.rules_v2(t), "pub": {c: w.book.public_v2(w.crews[c], t) for c in sorted(w.crews)},
           "pages": w.book.pages_doc(t), "me": w.book.private_v2(w.crews[x], X[0], t),
           "facts": {s: w.book.person_facts(s) for s in sorted(w.people)}, "next": w.book.next_due(t),
           "extra": w.book.board_extra(t)}
    return canon(out)


class ExportTest(unittest.TestCase):
    def test_privacy_of_public_exports(self):
        w, X, Y, G, x, y = _scenario()
        t = w.tick("2027-01-14 12:00:00")
        pub = canon({"rules": w.book.rules_v2(t), "rows": [w.book.public_v2(c, t) for c in w.crews.values()],
                     "pages": w.book.pages_doc(t), "extra": w.book.board_extra(t)})
        self.assertIsNone(STEAM.search(pub))
        self.assertNotIn("Gustav", pub)                          # never a guest name in public
        self.assertNotIn("Joint drift night", pub)               # crews-scope events are never public
        self.assertNotIn("Secret cruise", pub)
        acts = w.book.page(w.crews[x], t)["acts"]
        self.assertEqual(len(acts), 1)
        self.assertEqual((acts[0]["names"], acts[0]["more"], acts[0]["guests"]), (["Xenia"], 2, 1))
        nxt = w.book.public_v2(w.crews[x], t)["next"]
        self.assertEqual([n["title"] for n in nxt], ["Sunday meet"])
        me = w.book.private_v2(w.crews[x], X[2], t)
        self.assertIsNone(STEAM.search(canon(me)))
        titles = {a["title"] for a in me["acts"]}
        self.assertTrue({"Joint drift night", "Secret cruise", "Sunday meet"} <= titles)
        held = [a for a in me["acts"] if a["title"] == "Friday meet"][0]
        self.assertIn("Gustav", held["names"])                   # members see guests for 30 days
        late = w.book.private_v2(w.crews[x], X[2], T("2027-02-13 00:00:00"))
        held = [a for a in late["acts"] if a["title"] == "Friday meet"][0]
        self.assertNotIn("Gustav", held["names"])

    def test_an_accepting_crew_sees_its_own_names_and_its_own_result(self):
        """2026-12-20 (6.2) review (C9 privacy, C10): in mine.v2.acts the accepting crew's own checked-in members show
        always and the host's members for 30 days only; a versus shows each crew its own result."""
        w, X, Y, G, x, y = _scenario()

        def joint(crew, sid, at):
            return [a for a in w.book.private_v2(w.crews[crew], sid, T(at))["acts"] if a["title"] == "Joint drift night"][0]
        self.assertEqual(sorted(joint(y, Y[1], "2027-01-14 12:00:00")["names"]), ["Xavier", "Xenia", "Yara"])
        self.assertEqual(joint(y, Y[1], "2027-02-13 00:00:00")["names"], ["Yara"])
        self.assertEqual(sorted(joint(x, X[2], "2027-02-13 00:00:00")["names"]), ["Xavier", "Xenia"])
        ch = w.event(X[0], x, "vs", "2027-02-20 20:00:00", scope="crews", crews=[y], vs=y, title="Crew match")
        w.answer(ch, T("2027-02-20 19:00:00"), accepted=[y], rosters={x: X[:2], y: Y})
        w.decide(ch, (), result={"points": {x: 18, y: 14}})
        t = T("2027-02-20 22:00:00")
        self.assertEqual(w.book.outcome(ch), "won")                          # C2's view stays the host's
        mine = {c: [a["state"] for a in w.book.private_v2(w.crews[c], s, t)["acts"] if a["id"] == ch]
                for c, s in ((x, X[0]), (y, Y[0]))}
        self.assertEqual(mine, {x: ["won"], y: ["lost"]})

    def test_export_shapes(self):
        w, X, Y, G, x, y = _scenario()
        w.do(X[0], "crew_text", {"field": "notice", "text": "Meet at the pits"}, "2027-01-14 12:00:00")
        t = w.tick("2027-01-14 12:00:00")
        rules = w.book.rules_v2(t)
        self.assertEqual(set(rules), {"on", "profile", "roles", "activities", "rep", "ranks", "rights", "specs", "tones",
                                      "langs", "tiers", "window_days", "emblems", "zones", "rank_from"})
        row = w.book.public_v2(w.crews[x], t)
        self.assertTrue({"emblem", "desc", "specs", "focus", "langs", "tone", "review", "state", "rep", "tier", "pos",
                         "parts", "ranks", "titles", "next", "life", "formerly"} <= set(row))
        self.assertEqual(row["emblem"], {"shape": "shield", "glyph": "piston", "c1": 1, "c2": 12})
        self.assertEqual((row["specs"], row["langs"]), (["drift", "touge"], ["en", "nl"]))
        me = w.book.private_v2(w.crews[x], X[0], t)
        self.assertTrue({"rank", "role", "title", "can", "notice", "acts", "warn", "rep", "limits", "cfg"} <= set(me))
        self.assertEqual(me["can"], sorted(me["can"]))
        self.assertEqual((me["limits"]["texts_left"], me["limits"]["edits_left"]), (5, 9))   # Founder: crew totals
        self.assertEqual(me["notice"], "Meet at the pits")
        self.assertLessEqual(len(me["acts"]), 12)

    def test_determinism_across_hash_seeds(self):
        code = "import test_evo_crews2 as t; import sys; sys.stdout.write(t._det_dump())"
        outs = []
        for seed in ("1", "4242"):
            env = dict(os.environ, PYTHONHASHSEED=seed)
            outs.append(subprocess.run([sys.executable, "-c", code], cwd=HERE, env=env, capture_output=True,
                                       text=True, encoding="utf-8", timeout=120).stdout)
        self.assertTrue(outs[0])
        self.assertEqual(outs[0], outs[1])
        self.assertEqual(outs[0], _det_dump())

    def test_next_due(self):
        w = W(rows=NO_REP)
        f, a = w.driver("Fia"), w.driver("Ann")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00")
        w.join(a, cid, "2027-01-10 12:00:00")
        t = T("2027-01-10 13:00:00")
        self.assertEqual(w.book.next_due(t), int(T("2027-01-13 12:00:00")))
        w.event(f, cid, "meet", "2027-01-12 20:00:00", created=t)
        self.assertEqual(w.book.next_due(t), int(T("2027-01-12 20:00:00")))
        w2 = W(rows=[{"from": "2027-03-01 00:00:00", "enabled": True}])
        self.assertIsNone(w2.book.next_due(t))                   # a future row is never a deadline (K45)

    def test_check_shapes_pref_and_invites(self):
        w = W()
        f, a, b = w.driver("Fia"), w.driver("Ann"), w.driver("Bob")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00")
        e, msg = w.do(a, "crew_pref", {"invites": "none"}, "2027-01-02 10:00:00")
        self.assertEqual((e["named"], e["invites"], e["scout"], e["block"]), (False, "none", False, []))
        with self.assertRaises(ValueError) as cm:
            w.v1(f, "crew_invite", {"to": "Ann"}, "2027-01-02 11:00:00")
        self.assertEqual(str(cm.exception), "this driver does not take crew invites right now")
        w.do(a, "crew_pref", {"invites": "all", "block": [cid]}, "2027-01-02 12:00:00")
        with self.assertRaises(ValueError) as cm:
            w.v1(f, "crew_invite", {"to": "Ann"}, "2027-01-02 13:00:00")
        self.assertEqual(str(cm.exception), "this driver does not take crew invites right now")
        self.assertEqual(w.v1(f, "crew_invite", {"to": "Bob"}, "2027-01-02 13:00:00"), {})
        w.invite(f, b, "2027-01-02 13:00:00")
        with self.assertRaises(ValueError) as cm:
            w.v1(f, "crew_invite", {"to": "Bob"}, "2027-01-05 13:00:00")
        self.assertEqual(str(cm.exception), "you can invite Bob again from 2027-01-18")
        self.assertEqual(w.v1(f, "crew_invite", {"to": "Bob"}, "2027-01-18 13:00:01"), {})
        big = [("crew_text", {"field": "rules", "text": ("\u20ac" * 3 + "\u00e9" * 4 + " ") * 75}),
               ("crew_setup", {"titles": {k: "Abcdefghijklmnop" for k in ("founder", "leader", "officer", "recruiter",
                                                                          "member")}}),
               ("crew_pref", {"block": [hashlib.sha256(str(i).encode()).hexdigest()[:10] for i in range(20)]}),
               ("crew_profile", {"specs": ["street", "drift", "touge"], "langs": ["en", "de", "nl"],
                                 "focus": "x" * 24, "tone": "competitive"})]
        for action, params in big:
            e, _ = w.check(f, action, params, "2027-01-20 10:00:00")
            self.assertLessEqual(len(json.dumps(e, ensure_ascii=False).encode("utf-8")), 2048, action)
        with self.assertRaises(ValueError) as cm:
            w.check(f, "crew_text", {"field": "rules", "text": "\u00e9" * 701}, "2027-01-20 10:00:00")
        self.assertEqual(str(cm.exception), "too long: 1,402 bytes of 1,400")

    def test_reports_never_name_the_reporter(self):
        w = W()
        f = w.driver("Fia")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00")
        reps = [w.driver(f"Rep{i}") for i in range(3)]
        for i, s in enumerate(reps):
            w.do(s, "crew_report", {"crew": cid, "why": "name"}, f"2027-01-1{i} 10:00:00")
        with self.assertRaises(ValueError) as cm:
            w.check(reps[0], "crew_report", {"crew": cid, "why": "text"}, "2027-01-13 10:00:00")
        self.assertEqual(str(cm.exception), "you reported this crew in the last 7 days already")
        rows = M.reports_rows(w.book, T("2027-01-14 10:00:00"))
        self.assertEqual([(r["id"], r["reporters"], r["reasons"]) for r in rows], [(cid, 3, "name 3")])
        for i in range(3):
            self.assertNotIn(f"Rep{i}", canon(rows))
        self.assertIsNone(STEAM.search(canon(rows)))


# --------------------------------------------------------------------------------------- fault containment (F4 10)
class FaultTest(unittest.TestCase):
    def test_fail_turns_every_call_neutral(self):
        w = W()
        f, o, m = w.driver("Fia"), w.driver("Oli"), w.driver("Max")
        cid = w.crew(f, "Night Shift", "2026-12-20 10:00:00", members=[o, m])
        cr = w.crews[cid]
        w.do(f, "crew_role", {"to": "Oli", "role": "officer"}, "2027-01-02 10:00:00")
        t = T("2027-01-02 11:00:00")
        self.assertTrue(w.book.can(cr, o, "kick"))
        self.assertTrue(w.book.public_v2(cr, t))
        w.book.fail(RuntimeError("boom"))
        self.assertEqual((w.book.failed, w.book.error), (True, "RuntimeError: boom"))
        self.assertFalse(w.book.can(cr, o, "kick"))
        self.assertTrue(w.book.can(cr, f, "kick"))
        self.assertEqual((w.book.public_v2(cr, t), w.book.page(cr, t), w.book.private_v2(cr, f, t)), ({}, {}, {}))
        self.assertEqual((w.book.on_result({"id": "x"}, t), w.book.drain_changed(), w.book.next_due(t)), ([], [], None))
        self.assertEqual(w.book.person_facts(f), dict.fromkeys(M.FACT_IDS, 0))
        self.assertIsNone(w.book.successor(cr, f, t))
        self.assertIsNone(w.book.scope_of(f, t))
        self.assertEqual(w.book.can_create(f, {"fmt": "meet"}, t, True), "crew activities are not open yet")
        with self.assertRaises(ValueError) as cm:
            w.check(f, "crew_look", {"shape": "hex", "glyph": "bolt", "c1": 0, "c2": 15}, "2027-01-02 12:00:00")
        self.assertEqual(str(cm.exception), "crew settings are not open yet")
        self.assertEqual(w.v1(o, "crew_kick", {"to": "Max"}, "2027-01-02 12:00:00"), {})
        result_line("fault (module side)", "after fail() every CrewBook call answers neutral (1.0 owner check, "
                                           "empty exports, no orders, no due); degraded mode itself is B1's test")


if __name__ == "__main__":
    unittest.main()
