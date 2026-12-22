"""One compute for many website items (2026-12-21, 500 drivers): the website hands over up to four items per driver and
minute (map cells, cars, car pieces, teleports), and evo_actions.apply_once folded the whole career for each of them.
Their check only reads the driver's own career, so one result serves the round: it is used again while

  - nobody else wrote the journal, the ledger or the config since (size and time of the three files),
  - every line added since is one of these items of this round, and this driver had none of the same kind,
  - the route names and the local day are the same, and the result is not older than MAX_AGE_S.

Anything else (a purchase, a bet, a second item of the same kind) is folded as before. Used only for the relay's batch
(apply_once(export=False)), under the career lock. Pure stdlib; keeps one result in memory."""
import os
import time
import types

KINDS = ("rp_cells", "rp_cars", "rp_car_use", "rp_tp")
MAX_AGE_S = 60
_LAST = {}                              # the snapshot, or empty


def serves(ec):
    """Only the engine module itself: a stand-in that keeps its lines back (one lock, many items) has its own way to
    find a ref or a cid again, and would get the lines of another item from here."""
    return isinstance(ec, types.ModuleType)


def marks(ec):
    out = []
    for name in ("JOURNAL", "LEDGER", "CONFIG"):
        try:
            st = os.stat(getattr(ec, name))
            out.append((st.st_size, st.st_mtime_ns))
        except (AttributeError, TypeError, OSError):
            out.append(None)
    return out


def _day(now):
    return time.strftime("%Y-%m-%d", time.localtime(now or time.time()))


def entries(ec, names, now=None):
    """The lines the last result was made from plus the round's own ones, or None when that result is out of date."""
    s = _LAST
    if not s or s["ec"] is not ec or s["names"] != dict(names or {}) or s["day"] != _day(now) \
            or not 0 <= time.monotonic() - s["at"] <= MAX_AGE_S or s["marks"] != marks(ec):
        _LAST.clear()
        return None
    return s["entries"]


def result(who, op):
    """The kept result (entries() was just asked and said yes), or None: this item needs a fold of its own."""
    s = _LAST
    return s["result"] if s and op in KINDS and (who, op) not in s["done"] else None


def keep(ec, op, lines, res, names, now, before):
    """A result that was just made from `lines`; before = marks() from before the files and the config were read."""
    _LAST.clear()
    if op in KINDS and isinstance(res, dict) and "max_ledger_ts" in res:
        _LAST.update(ec=ec, entries=lines, result=res, names=dict(names or {}), day=_day(now), at=time.monotonic(),
                     marks=before, done=set())


def added(ec, who, op, entry):
    """`entry` was just written to the ledger."""
    s = _LAST
    if not s:
        return
    if op not in KINDS:
        _LAST.clear()
        return
    s["entries"].append(entry)
    s["done"].add((who, op))
    s["marks"][1] = marks(ec)[1]        # (the other two stay: an edit of the config meanwhile must show)
    r = s["result"]                     # the next line's time and number come after this one's, as after a fold
    r["max_ledger_ts"] = max(r.get("max_ledger_ts") or "", str(entry.get("ts") or ""))
    r["max_seq"] = max(r.get("max_seq") or 0, int(entry.get("seq") or 0))
