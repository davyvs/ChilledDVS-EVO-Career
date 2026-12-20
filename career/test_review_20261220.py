"""2026-12-20 review fixes: a crew event the CrewBook cancelled (organiser left, crew closed) is refunded and ends
cancelled, never started or paid; police2_closing never moves its clock backwards."""
import unittest
from unittest import mock

import evo_challenges as C


class FakeCB:
    def __init__(self, out):
        self.out = out

    def outcome(self, ch):
        return self.out


class GuardTest(unittest.TestCase):
    def book(self, out):
        b = C.Book.__new__(C.Book)           # only the guard's own calls are used
        calls = []
        b._cb = lambda: FakeCB(out) if out != "no-cb" else None
        b._refund_all = lambda row, t, why: calls.append(("refund", why))
        b._finish = lambda row, state, T, why="": calls.append(("finish", state))
        return b, calls

    def test_cancelled_by_the_crew_book_refunds_and_finishes(self):
        b, calls = self.book("cancelled")
        row = {"id": "c1", "owner": "crew", "fmt": "race"}
        self.assertTrue(b._cb_cancelled(row, 100.0))
        self.assertEqual(calls, [("refund", "crew event cancelled: money back"), ("finish", "cancelled")])
        self.assertEqual(row["result"]["why"], "cancelled")

    def test_start_and_decide_stop_there(self):
        for meth in ("_row_start", "_crew_decide"):
            b, calls = self.book("cancelled")
            row = {"id": "c1", "owner": "crew", "fmt": "vs", "state": "upcoming"}
            getattr(b, meth)(row, 100.0)
            self.assertEqual(calls[-1], ("finish", "cancelled"), meth)

    def test_anything_else_goes_on(self):
        for out in (None, "held", "won", "no-cb"):
            b, calls = self.book(out)
            self.assertFalse(b._cb_cancelled({"id": "c1", "owner": "crew"}, 1.0), out)
            self.assertEqual(calls, [])
        b, calls = self.book("cancelled")
        self.assertFalse(b._cb_cancelled({"id": "p1", "owner": "player"}, 1.0))


if __name__ == "__main__":
    unittest.main()
