"""The first day (engine side, 21/12/2026): one small reward, once per driver, for a new driver who finished one taxi
job, one delivery and one refuel. Folded by evo_career from the entries it already has: no action of its own, so the
app cannot ask for it.

career_config.json "first_day" (one own block; no "enabled": true or no "from" = nothing changes at all):
  from    first day (YYYY-MM-DD, local). Only a driver whose very first career entry is on or after it is new:
          nobody with an older career can ever get the reward.
  reward  money, once (at most REWARD_MAX).
  days    the three steps count this many days from the driver's first entry.
Never change from / reward / days after they went live: every wallet is folded again from the ledger."""
import datetime
import math
import re

STEPS = ("taxi", "delivery", "fuel")
DEFAULTS = {"enabled": False, "from": "", "reward": 300, "days": 14}
REWARD_MAX = 1000
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NOT_DRIVEN = ("activity", "rp_tp")        # server-log rows that come without a career


def _int(v, default):
    return default if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) else int(v)


def settings(c):
    """The block, bounded, or None while the first day is off."""
    b = c.get("first_day") if isinstance(c, dict) else None
    if not isinstance(b, dict) or b.get("enabled") is not True:
        return None
    day = b.get("from")
    try:
        datetime.date.fromisoformat(day if isinstance(day, str) and _DAY.match(day) else "")
    except ValueError:
        return None
    return {"from": day, "reward": max(0, min(REWARD_MAX, _int(b.get("reward"), 300))),
            "days": max(1, min(60, _int(b.get("days"), 14)))}


class Book:
    """One compute's first days. The fold hands over every entry (see) and every step (note), oldest first."""

    def __init__(self, st):
        self.st = st
        self.first = {}                     # sid -> day of the driver's first entry
        self.got = {}                       # sid -> {step: ts}
        self.paid = {}                      # sid -> ts

    def see(self, e):
        t = e.get("type")
        if t in _NOT_DRIVEN:
            return
        sids = [q.get("sid") for q in e.get("players") or [] if isinstance(q, dict)] if t == "race" else [e.get("sid")]
        for sid in sids:                    # a race opens a career too: its drivers are in "players"
            if isinstance(sid, str) and sid not in self.first:
                self.first[sid] = e["ts"][:10]

    def _until(self, sid):
        """The last day that counts for a new driver, or None (not a new driver)."""
        day = self.first.get(sid)
        if not day or day < self.st["from"]:
            return None
        try:
            return (datetime.date.fromisoformat(day) + datetime.timedelta(days=self.st["days"] - 1)).isoformat()
        except (ValueError, OverflowError):    # a hand-edited entry must not stop the career
            return None

    def note(self, sid, step, ts):
        """A step was done. -> the reward to pay now (0: nothing). Pays once."""
        until = self._until(sid)
        if step not in STEPS or until is None or ts[:10] > until or sid in self.paid:
            return 0
        got = self.got.setdefault(sid, {})
        got.setdefault(step, ts)
        if len(got) < len(STEPS):
            return 0
        self.paid[sid] = ts
        return self.st["reward"]

    def private(self, sid, today):
        """The driver's own block for the app, or None: not new, or the days are over."""
        until = self._until(sid)
        if until is None or today > until:
            return None
        got = self.got.get(sid) or {}
        return dict({k: k in got for k in STEPS}, reward=self.st["reward"], until=until, paid=self.paid.get(sid, ""))


def book(c):
    st = settings(c)
    return Book(st) if st else None
