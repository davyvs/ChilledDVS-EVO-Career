"""EVO Challenges 2.0 x Crews 2.0 (6.2, 2026-12-20, B5): the Book with B3's real CrewBook (evo_crews.py next to this
file) instead of a stand-in. It checks the F7 contract both ways (INTEGRATION_62 F7, K2; B3's
fixtures62/crews_c2.json): the maker reaches crews2 as the event's creator, the check-ins and attendance as `att`, the
answers of a versus or a joint event as `accepted`, the versus points as `result.points`; crews2 decides held, won or
lapsed, and C2 pays its orders with src="crew_event". A small stand-in for the engine's 1.0 crew code (on_create,
on_join) and the fold order (both books advance before each entry and see it after) drives the two books.
Steam IDs are made up; nothing is read from or written to disk. Skipped when evo_crews.py has no CrewBook.
Run (idle priority, only while the servers are empty): python -B -m unittest test_evo62_b5_crews -q"""
import datetime
import hashlib
import importlib.util
import json
import os
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


T = _load("test_evo_challenges_b5c", os.path.join(HERE, "test_evo_challenges.py"))
ch = T.ch
try:
    M = _load("evo_crews_b5c", os.path.join(HERE, "evo_crews.py"))
except Exception:                               # B3's file missing or broken: the tests below say so by skipping
    M = None
A, B, C, D, E = T.A, T.B, T.C, T.D, T.E
ON = [{"from": "2027-01-01 00:00:00", "enabled": True, "profile": True, "roles": True, "activities": True,
       "rep": True}]


def day_of(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def week_of(day):
    d = datetime.date.fromisoformat(day)
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


class World:
    """Both books in the engine's fold order: every entry advances crews2 and C2 to its time, C2 folds it, then
    both see it. Crews are made the way the engine's 1.0 code makes them (on_create, on_join)."""

    def __init__(self, sids):
        self.people = T.people(*sids)
        for p in self.people.values():
            p.update(crew="", crew_log=[])
        self.crews, self.apps, self.pending, self.done, self.orders = {}, {}, set(), [], []
        self.cbook = M.CrewBook(M.settings({"crews": {"v2": {"changes": ON}}}), self.crews, self.people, M.Ctx(
            pay=self._crew_pay, local_day=day_of, week_of=week_of, established=lambda sid, day, t: True,
            crew_apps=self.apps, crew_pending=self.pending, max_members=8, invite_s=48 * 3600,
            counted=lambda x, z: True, can_host=lambda sid, kind: False, event_done=self.done.append,
            crew_passes=lambda cr, sid: True, best=lambda: {}))
        on_result = self.cbook.on_result

        def recorded(row, t, att=None):         # what crews2 answered, for the checks below
            out = on_result(row, t, att)
            self.orders.append((row.get("id"), list(out)))
            return out
        self.cbook.on_result = recorded
        self.ctx = T.Ctx(self.people, crews=self.cbook)
        self.f = T.Feed(T.cfg(emergent={"on": False}), self.ctx)
        book, cbook = self.f.book, self.cbook
        c2_advance, c2_seen = book.advance, book.seen

        def advance(t):
            cbook.advance(t)
            c2_advance(t)

        def seen(e):
            c2_seen(e)
            cbook.seen(dict(e, t=ch._t_of(e)))
        book.advance, book.seen = advance, seen

    @staticmethod
    def _crew_pay(p, ts, what, route, money, xp, public=True):
        p["crew_log"].append((ts, what, route, money, xp, public))

    def crew(self, founder, name, tag, ts, members=()):
        t = T.ep(ts)
        self.f.book.advance(t)
        cid = hashlib.sha256(f"web|crew_create|{founder}|{ts}".encode()).hexdigest()[:10]
        cr = {"id": cid, "name": name, "tag": tag, "owner": founder, "founded": ts, "mode": "open", "gate": "all",
              "reqs": [], "members": {founder: ts}, "invites": {}, "kicked": set(), "closed": None}
        self.crews[cid] = cr
        self.people[founder]["crew"] = cid
        self.cbook.on_create(cr, founder, ts)
        self.cbook.seen({"type": "crew_create", "sid": founder, "ts": ts, "crew": cid, "t": t})
        for i, sid in enumerate(members):
            tj = t + i + 1
            tsj = ch._ts_of(tj)
            self.f.book.advance(tj)
            cr["members"][sid] = tsj
            self.people[sid]["crew"] = cid
            self.cbook.on_join(cr, sid, tsj, "")
            self.cbook.seen({"type": "crew_join", "sid": sid, "crew": cid, "ts": tsj, "t": tj})
        return cid

    def checkin_and_attend(self, iid, sids, start):
        for s in sids:
            self.f.act(s, "ch_rsvp", {"ch": iid, "going": True}, ch._ts_of(start - 600))
        for s in sids:
            self.f.act(s, "ch_att", {"ch": iid, "mins": 40, "active": 0, "first": start - 60, "last": start + 2400,
                                     "wp": 0}, ch._ts_of(start + 2460))


@unittest.skipIf(M is None or not hasattr(M, "CrewBook"), "evo_crews.py (B3) has no CrewBook here")
class RealCrewBookTest(unittest.TestCase):
    def world(self):
        w = World([A, B, C, D, E])
        c1 = w.crew(A, "Night Shift", "NS", "2026-12-19 10:00:00", members=[B])
        c2 = w.crew(C, "Road Runners", "RR", "2026-12-19 11:00:00", members=[D])
        T.history(w.f, [A, B, C, D, E])
        return w, c1, c2

    def test_open_meet_is_held_by_crews2_and_paid_by_c2(self):
        w, c1, c2 = self.world()
        start = T.ep("2027-01-05 20:00:00")
        e, msg = w.f.act(A, "ch_create", {"fmt": "meet", "scope": "open", "start": start, "mins": 60, "x": 2000, "z": 0,
                                          "title": "Friday meet", "theme": "bring a 90s car"}, "2027-01-05 10:00:00")
        iid = e["ch"]
        ev = w.cbook.evs[iid]
        self.assertEqual((ev["by"], ev["crew"], ev["scope"]), (A, c1, "open"))     # the maker, not the crew id
        w.checkin_and_attend(iid, [A, C, D], start)
        w.f.until("2027-01-05 21:09:59")
        self.assertEqual(w.orders, [])                       # decided once, at end + 600 s
        w.f.until("2027-01-05 21:10:00")
        self.assertEqual(w.cbook.outcome(iid), "held")
        self.assertEqual(w.f.book.closed[iid]["state"], "held")
        self.assertEqual(len(w.orders), 1)
        want = sorted((s, m) for s, m, _ in w.orders[0][1] if m > 0)
        self.assertTrue(want)
        got = sorted((p["sid"], p["money"]) for p in w.ctx.pays if p["src"] == "crew_event")
        self.assertEqual(got, want)
        self.assertEqual(w.cbook.person_facts(A).get("crew_hosted"), 1)
        self.assertEqual(w.f.book.faults(), (0, ""))
        self.assertFalse(w.cbook.failed)                     # crews2 never fell into its degraded mode
        json.dumps(w.ctx.events)

    def test_versus_answer_rosters_and_points_decide_it_in_crews2(self):
        w, c1, c2 = self.world()
        start = T.ep("2027-01-05 20:00:00")
        e, _ = w.f.act(A, "ch_create", {"fmt": "vs", "vs": c2, "kind": "time", "route": T.R1, "start": start,
                                        "mins": 60, "n": 2, "title": "Sunday match"}, "2027-01-05 10:00:00")
        iid = e["ch"]
        w.f.act(C, "ch_accept", {"ch": iid}, "2027-01-05 11:00:00")
        self.assertEqual(w.cbook.evs[iid]["accepted"], [c2])
        w.f.act(A, "ch_roster", {"ch": iid, "names": ["alpha", "bravo"]}, "2027-01-05 12:00:00")
        w.f.act(C, "ch_roster", {"ch": iid, "names": ["charlie", "delta"]}, "2027-01-05 12:02:00")
        self.assertEqual(w.cbook.evs[iid]["rosters"], {c1: sorted([A, B]), c2: sorted([C, D])})
        for sid, ms, mm in ((A, 249000, 10), (C, 250000, 20), (B, 251000, 30), (D, 252000, 40)):
            w.f.run(sid, T.R1, ms, f"2027-01-05 20:{mm}:00")
        w.f.until("2027-01-05 21:10:00")
        self.assertEqual(w.f.book.closed[iid]["points"], {"a": 16, "b": 13})
        self.assertEqual(w.cbook.outcome(iid), "won")                       # the host crew's side
        self.assertEqual(w.cbook.person_facts(A).get("crew_vs_won"), 1)
        self.assertEqual(w.cbook.person_facts(C).get("crew_vs_won", 0), 0)
        self.assertEqual(w.f.book.faults(), (0, ""))
        self.assertFalse(w.cbook.failed)

    def test_joint_meet_is_held_once_the_named_crew_accepted(self):
        w, c1, c2 = self.world()
        start = T.ep("2027-01-05 20:00:00")
        e, _ = w.f.act(A, "ch_create", {"fmt": "meet", "scope": "crews", "crews": [c2], "start": start, "mins": 60,
                                        "x": 2000, "z": 0, "title": "Joint meet"}, "2027-01-05 10:00:00")
        iid = e["ch"]
        with self.assertRaisesRegex(ValueError, "not open to you"):
            w.f.act(D, "ch_rsvp", {"ch": iid, "going": True}, "2027-01-05 11:00:00")
        w.f.act(C, "ch_accept", {"ch": iid}, "2027-01-05 12:00:00")
        self.assertEqual(w.cbook.evs[iid]["accepted"], [c2])
        w.checkin_and_attend(iid, [A, D], start)
        w.f.until("2027-01-05 21:10:00")
        self.assertEqual(w.cbook.outcome(iid), "held")
        self.assertEqual(w.f.book.closed[iid]["state"], "held")
        self.assertEqual(w.f.book.faults(), (0, ""))
        self.assertFalse(w.cbook.failed)

    def test_versus_never_accepted_lapses_in_both_books(self):
        w, c1, c2 = self.world()
        start = T.ep("2027-01-05 20:00:00")
        e, _ = w.f.act(A, "ch_create", {"fmt": "vs", "vs": c2, "kind": "time", "route": T.R1, "start": start,
                                        "mins": 60, "n": 2, "title": "Sunday match"}, "2027-01-05 10:00:00")
        w.f.until("2027-01-06 12:00:00")
        self.assertEqual(w.f.book.closed[e["ch"]]["state"], "lapsed")
        self.assertEqual(w.cbook.outcome(e["ch"]), "lapsed")
        self.assertEqual([i for i, _ in w.orders], [e["ch"]])               # on_result once
        self.assertFalse(w.cbook.failed)


if __name__ == "__main__":
    unittest.main()
