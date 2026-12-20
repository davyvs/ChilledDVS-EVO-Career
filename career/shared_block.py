# 2026-12-20 (6.2) The one "established" rule and the one pair log (INTEGRATION_62 K3, K18, K49; C2 1.5, P2 3.1).
# Source of the "# -- 6.2 shared --" block: B2 writes and tests it here (release62/shared/shared_block.py, test:
# release62/shared/test_shared_block.py); B1 pastes this whole file between the two "# -- 6.2 shared --" marker lines
# of evo_career.py, byte for byte (test_contracts62.py pins the two equal). Engine code, outside every switch.
# Pure and stdlib only: the engine hands in epochs (t, due) and local days ("YYYY-MM-DD", from its own local_day);
# this block never parses a timestamp (a dated row's "from" is compared as a string with the local time of t).
# Every name it adds to the engine is one of the four frozen names or starts with "_sh" / "_Sh".
import bisect as _sh_bisect
import math as _sh_math
import re as _sh_re
import time as _sh_time
from fractions import Fraction as _ShFraction

SHARED_DEFAULTS = {"established": {"days": 3, "km_day": 5}, "pair_days": 30, "pair_weights": [1, 0.5, 0.25],
                   "changes": []}
_SH_LEVELS = ("journal", "drive")
_SH_FROM_RE = _sh_re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_SH_DAY_RE = _sh_re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SH_PIECE_KM_MAX = 162          # km in one piece at most: 1,800 s at 0.09 km/s (the piece bound of F3)
_SH_EPOCH_MIN, _SH_EPOCH_MAX = 1e9, 1e10


def _sh_num(v):
    """A finite int/float (never a bool), else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v if _sh_math.isfinite(v) else None


def _sh_epoch(v):
    v = _sh_num(v)
    return float(v) if v is not None and _SH_EPOCH_MIN < v < _SH_EPOCH_MAX else None


def _sh_bounded(raw):
    """One set of values from a merged block: every number bounded, the weights as Fractions."""
    est = raw.get("established") if isinstance(raw.get("established"), dict) else {}
    days = _sh_num(est.get("days"))
    days = 3 if days is None else min(30, max(1, int(days)))
    km = _sh_num(est.get("km_day"))
    km = _ShFraction(5) if km is None else min(_ShFraction(1000), max(_ShFraction(1, 10), _ShFraction(str(km))))
    pd = _sh_num(raw.get("pair_days"))
    pd = 30 if pd is None else min(365, max(1, int(pd)))
    ws = raw.get("pair_weights")
    if (not isinstance(ws, (list, tuple)) or not 1 <= len(ws) <= 10
            or any(_sh_num(w) is None for w in ws)):
        ws = SHARED_DEFAULTS["pair_weights"]
    ws = tuple(min(_ShFraction(1), max(_ShFraction(0), _ShFraction(str(w)))) for w in ws)
    return {"days": days, "km_day": km, "km_c": max(1, int(km * 100)), "pair_days": pd, "pair_s": pd * 86400,
            "pair_weights": ws}


def _sh_merge(raw, row):
    """A dated row over the raw values: nested objects merge key by key, lists and numbers replace."""
    out = dict(raw)
    for k, v in row.items():
        if k in ("from", "changes"):
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = dict(out[k], **v)
        else:
            out[k] = v
    return out


def shared_rules(c, t):
    """The shared block of the merged config with its dated rows applied at epoch t, every number bounded and the
    pair weights as Fractions. The values for any other moment come from _sh_at(rules, t) (the rows stay in the
    dict, so a decision at t uses the rows with from <= t). Never raises: a bad block gives the defaults."""
    try:
        blk = c.get("shared") if isinstance(c, dict) else None
        blk = blk if isinstance(blk, dict) else {}
        raw = _sh_merge(SHARED_DEFAULTS, blk)
        rows = [r for r in (blk.get("changes") if isinstance(blk.get("changes"), list) else ())
                if isinstance(r, dict) and isinstance(r.get("from"), str) and _SH_FROM_RE.match(r["from"])]
        froms = sorted({r["from"] for r in rows})
        vals = [_sh_bounded(raw)]
        for f in froms:                             # the values from each boundary on: every row with from <= f, in order
            cur = raw
            for r in rows:
                if r["from"] <= f:
                    cur = _sh_merge(cur, r)
            vals.append(_sh_bounded(cur))
    except Exception:                               # never raises (K49): the defaults
        froms, vals = [], [_sh_bounded(_sh_merge(SHARED_DEFAULTS, {}))]
    out = {"_froms": tuple(froms), "_vals": tuple(vals)}
    now = _sh_at(out, t)
    out.update({"days": now["days"], "km_day": now["km_day"], "pair_days": now["pair_days"],
                "pair_weights": list(now["pair_weights"])})
    return out


def _sh_at(rules, t):
    """The bounded values at epoch t: the base, or the last boundary with from <= the local time of t."""
    froms, vals = rules["_froms"], rules["_vals"]
    if not froms:
        return vals[0]
    te = _sh_epoch(t)
    if te is None:
        return vals[0]
    try:
        s = _sh_time.strftime("%Y-%m-%d %H:%M:%S", _sh_time.localtime(te))
    except (OverflowError, ValueError, OSError):
        return vals[0]
    return vals[_sh_bisect.bisect_right(froms, s)]


class EstDays:
    """Driving days, arrival-safe (C2 1.5, P2 3.1). Two levels:
      journal  the driver's own journal run or race finish;
      drive    journal, plus a verified drag duel (the winner and every vs_sid loser), an rp_job, an rp_bust as the
               officer, an rp_plate catch as the officer (K53), and car pieces whose km add up to km_day or more on
               one local day of each piece's "to".
    A day counts from the due time of its first qualifying line, so a late line never makes anybody established
    retroactively. Ledger clicks never count. see() records; level(), days() and drove_day() read."""

    def __init__(self, rules, day_of):
        self._r = rules if isinstance(rules, dict) and "_vals" in rules else shared_rules({}, None)
        self._day_of = day_of
        self._first = {}            # (sid, level) -> {day: first qualifying due}
        self._days = {}             # (sid, level) -> sorted [day, ...]
        self._km = {}               # (sid, day) -> [sorted [(due, km_c)], total km_c, qualifying due or None]

    def _mark(self, sid, level, day, due):
        first = self._first.get((sid, level))
        if first is None:
            first = self._first[(sid, level)] = {}
            self._days[(sid, level)] = []
        old = first.get(day)
        if old is None:
            first[day] = due
            _sh_bisect.insort(self._days[(sid, level)], day)
        elif due < old:
            first[day] = due

    def _proves(self, sid, day, due, journal):
        if isinstance(sid, str) and sid:
            if journal:
                self._mark(sid, "journal", day, due)
            self._mark(sid, "drive", day, due)

    def _piece_day(self, to):
        try:
            d = self._day_of(to)
        except (OverflowError, ValueError, OSError, TypeError):
            return None
        return d if isinstance(d, str) and _SH_DAY_RE.match(d) else None

    def see(self, e, t, due, day):
        """Records (day, due) for the drivers entry e proves. t = the entry's own clock, due = max(ts, seen), both
        epochs; day = the entry's local day. Never raises on an entry the engine's _entry_ok accepted."""
        if not isinstance(e, dict):
            return None
        due = _sh_epoch(due)
        if due is None:
            due = _sh_epoch(t)
        if due is None:
            return None
        typ = e.get("type")
        if typ == "car_use":
            return self._see_pieces(e.get("sid"), e.get("pieces"), due)
        if not isinstance(day, str) or not _SH_DAY_RE.match(day):
            return None
        if typ == "run":
            self._proves(e.get("sid"), day, due, True)
        elif typ == "race":
            players = e.get("players")
            for q in players if isinstance(players, list) else ():
                if isinstance(q, dict) and q.get("status") == "finished":
                    self._proves(q.get("sid"), day, due, True)
        elif typ == "drag":
            self._proves(e.get("sid"), day, due, False)
            losers = e.get("vs_sid")
            for s in losers if isinstance(losers, (list, tuple)) else ():
                self._proves(s, day, due, False)
        elif typ in ("rp_job", "rp_bust"):
            self._proves(e.get("sid"), day, due, False)
        elif typ == "rp_plate":
            if e.get("caught") is True:
                self._proves(e.get("sid"), day, due, False)
        return None

    def _see_pieces(self, sid, pieces, due):
        if not isinstance(sid, str) or not sid or not isinstance(pieces, list):
            return None
        need = _sh_at(self._r, due)["km_c"]
        for pc in pieces:
            if not isinstance(pc, dict):
                continue
            to = _sh_epoch(pc.get("to"))
            if to is None:
                continue
            km = _sh_num(pc.get("km"))             # a piece without km counts 0 km (K37)
            km_c = 0 if km is None or km <= 0 else int(round(min(km, _SH_PIECE_KM_MAX) * 100))
            day = self._piece_day(to) if km_c > 0 else None
            if day is None:
                continue
            slot = self._km.get((sid, day))
            if slot is None:
                slot = self._km[(sid, day)] = [[], 0, None]
            _sh_bisect.insort(slot[0], (due, km_c))
            slot[1] += km_c
            if slot[1] >= need and (slot[2] is None or due < slot[2]):
                acc = 0
                for d, kc in slot[0]:               # the first due at which the day's km reached km_day
                    acc += kc
                    if acc >= need:
                        slot[2] = d if slot[2] is None else min(slot[2], d)
                        self._mark(sid, "drive", day, slot[2])
                        break
        return None

    def level(self, sid, day, level, t):
        """True when sid has `established.days` (3) or more distinct local days d < day at `level` whose first
        qualifying due is <= t (t = the moment being decided)."""
        if level not in _SH_LEVELS or not isinstance(day, str):
            return False
        t = _sh_num(t)
        lst = self._days.get((sid, level)) if isinstance(sid, str) else None
        if t is None or not lst:
            return False
        need = _sh_at(self._r, t)["days"]
        first = self._first[(sid, level)]
        i, n = _sh_bisect.bisect_left(lst, day), 0
        while i > 0:
            i -= 1
            if first[lst[i]] <= t:
                n += 1
                if n >= need:
                    return True
        return False

    def days(self, sid, level, t):
        """The set of local days at `level` whose first qualifying due is <= t (a new set; P2 14.4.1)."""
        t = _sh_num(t)
        first = self._first.get((sid, level)) if isinstance(sid, str) and level in _SH_LEVELS else None
        if t is None or not first:
            return set()
        return {d for d, q in first.items() if q <= t}

    def drove_day(self, sid, day, t):
        """True when `day` is a drive-level day of sid whose first qualifying due is <= t (P2 ctx)."""
        t = _sh_num(t)
        first = self._first.get((sid, "drive")) if isinstance(sid, str) else None
        if t is None or not first:
            return False
        q = first.get(day)
        return q is not None and q <= t


class PairLog:
    """One pair log for every money path between two drivers (C2 A3, K18). For an unordered pair and a kind ("mint",
    "infl", "fund"), the n-th event inside the last pair_days before t weighs pair_weights[n] (1, 1/2, 1/4), and 0
    from the 4th on. Events at t count (two pays settled at one moment decay too); events after t do not."""

    def __init__(self, rules):
        self._r = rules if isinstance(rules, dict) and "_vals" in rules else shared_rules({}, None)
        self._ev = {}               # (a, b, kind), a < b -> sorted [t, ...]

    @staticmethod
    def _key(a, b, kind):
        if not isinstance(a, str) or not isinstance(b, str) or not a or not b or a == b or not isinstance(kind, str):
            return None
        return (a, b, kind) if a < b else (b, a, kind)

    def weight(self, a, b, t, kind):
        """The weight of one more event between a and b at t, as a Fraction. A driver with himself, a missing id or a
        bad t weighs 0."""
        key, t = self._key(a, b, kind), _sh_num(t)
        if key is None or t is None:
            return _ShFraction(0)
        v = _sh_at(self._r, t)
        lst = self._ev.get(key)
        n = 0 if not lst else _sh_bisect.bisect_right(lst, t) - _sh_bisect.bisect_right(lst, t - v["pair_s"])
        ws = v["pair_weights"]
        return ws[n] if n < len(ws) else _ShFraction(0)

    def event(self, a, b, t, kind):
        """Records one event between a and b at t."""
        key, t = self._key(a, b, kind), _sh_num(t)
        if key is not None and t is not None:
            _sh_bisect.insort(self._ev.setdefault(key, []), t)
        return None
