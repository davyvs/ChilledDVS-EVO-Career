"""evo_traps.py - speed traps on the Eifel map (7.4, 23/12/2026). One module for the app and the website.

  app      Gun: fed with every position the app reads (10 a second). The speed at the moment the car crosses the trap's
           line is worked out between two samples. SEND_AFTER_S later the pass goes to the website, so the website's own
           (slower) position feed has seen both sides of the line.
  website  seen(): did this driver's position feed really cross that line, about that fast? Then Board keeps one best
           per driver and trap (JSON file) and says whether it is worth a Discord message (discord()).

A trap never fines and pays nothing. Both directions count. The spots are not near a watched camera and not inside an
average speed check. Positions: OpenStreetMap (ODbL) with the game calibration of eifel_world.json."""
import json
import math
import os
import threading

# id, name, x, z, direction of the road, limit (0 = race track)
TRAPS = (
    ("doettinger", "D\u00f6ttinger H\u00f6he", 3862.0, 4977.5, (-0.846, 0.534), 0),
    ("quiddelbach", "Quiddelbacher H\u00f6he", 1386.7, 5232.2, (-0.785, -0.620), 0),
    ("schwedenkreuz", "Schwedenkreuz", 1069.0, 3959.5, (-0.370, -0.929), 0),
    ("fuchsroehre", "Fuchsr\u00f6hre", 1346.4, 3098.9, (0.670, -0.742), 0),
    ("kesselchen", "Kesselchen", 4353.4, 1741.3, (0.993, 0.115), 0),
    ("gp", "GP start straight", 2574.0, 6170.3, (-0.702, 0.712), 0),
    ("meuspath", "L 93 Meuspath", 4754.0, 4389.3, (-0.852, 0.524), 100),
    ("honerath", "L 10 Honerath", -1437.3, 1097.0, (-0.893, -0.450), 100),
    ("jammelshofen", "L 10 Jammelshofen", 7315.7, -121.5, (0.992, 0.127), 100),
)
BY_ID = {t[0]: t for t in TRAPS}
HALF_M = 13.0                # the line reaches this far to each side: the next road or the pit lane is further away
MIN_KMH, MAX_KMH = 80.0, 500.0
MIN_DOT = 0.7                # driving along the road, not over it
SEND_AFTER_S = 6.0
RETRY_S, TRIES = 6.0, 3
REARM_S = 20.0
# website
SEEN_S = 50.0                # how far back a pass may lie
SEEN_GAP_S = 7.0             # two posts further apart than this say nothing
SEEN_HALF_M = 70.0           # posts are 2 s apart and roads bend: the straight line between them may be off by this
KEEP = 300                   # drivers kept per trap
POST_AGAIN_S = 300.0         # the leader beating his own record again: at most one message in this time
ES = {
    "Speed trap {0}: {1} km/h": "Radar {0}: {1} km/h",
    "Speed trap {0}: {1} km/h (your best: {2})": "Radar {0}: {1} km/h (tu mejor: {2})",
    "Record! You are first at {0}": "\u00a1R\u00e9cord! Eres el primero en {0}",
    "Your new best at {0}: place {1} of {2}": "Tu nuevo mejor en {0}: puesto {1} de {2}",
    "Speed trap not counted: the website did not see that drive": "El radar no cont\u00f3: la web no vio ese paso",
    "GP start straight": "Recta de meta GP", "Speed trap {0}": "Radar {0}", "speed trap": "radar",
    "Drive past as fast as you can. No fine from this one.": "Pasa lo m\u00e1s r\u00e1pido que puedas. Este no te multa.",
}

try:
    import evo_i18n            # the app; the website has no such module
    evo_i18n.add(ES)
except ImportError:
    pass


def cross(t, a, b, half, dirs=True):
    """a, b = (time, x, z, km/h). Where the step a -> b crosses trap t's line: 0..1, or None."""
    _id, _name, tx, tz, (dx, dz), _lim = t
    ua, ub = (a[1] - tx) * dx + (a[2] - tz) * dz, (b[1] - tx) * dx + (b[2] - tz) * dz
    if (ua < 0) == (ub < 0):
        return None
    f = ua / (ua - ub)
    x, z = a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f
    if abs((z - tz) * dx - (x - tx) * dz) > half:
        return None
    step = math.hypot(b[1] - a[1], b[2] - a[2])
    if dirs and (step < 0.01 or abs(ub - ua) / step < MIN_DOT):
        return None
    return f


# ------------------------------------------------------------------------------------------------ the app
class Gun:
    def __init__(self):
        self.prev, self.locked, self.wait, self.best = None, {}, [], {}

    def reset(self):
        self.prev = None

    def feed(self, now, x, z, kmh):
        """-> (trap, km/h) when the car just crossed a trap's line fast enough, else None."""
        cur, a = (now, x, z, kmh), self.prev
        self.prev = cur
        if a is None or not 0 < now - a[0] <= 1.0 or math.hypot(x - a[1], z - a[2]) > 60:
            return None
        for t in TRAPS:
            if abs(x - t[2]) > 100 or abs(z - t[3]) > 100 or now < self.locked.get(t[0], -1e18):
                continue
            f = cross(t, a, cur, HALF_M)
            if f is None:
                continue
            v = a[3] + (kmh - a[3]) * f
            if not MIN_KMH <= v <= MAX_KMH:
                continue
            self.locked[t[0]] = now + REARM_S
            return t, round(v, 1)
        return None

    def queue(self, now, trap, kmh):
        self.wait = (self.wait + [{"due": now + SEND_AFTER_S, "left": TRIES, "body": {"trap": trap[0], "kmh": kmh}}])[-12:]

    def due(self, now):
        """The passes to send now; answer() puts one back for another try."""
        out = [w for w in self.wait if now >= w["due"]]
        self.wait = [w for w in self.wait if now < w["due"]]
        return out

    def answer(self, now, w, status, j):
        """-> (kind, text) for a toast, or None."""
        j = j if isinstance(j, dict) else {}
        if status == 200 and j.get("ok") is True:
            t = BY_ID[w["body"]["trap"]]
            best, pos, of = j.get("best"), j.get("pos"), j.get("of")
            if isinstance(best, (int, float)) and not isinstance(best, bool):
                self.best[t[0]] = float(best)
            if j.get("new") is not True or type(pos) is not int or type(of) is not int:
                return None
            if pos == 1:
                return "ok", f"Record! You are first at {t[1]}"
            return "ok", f"Your new best at {t[1]}: place {pos} of {of}"
        again = status is None or status == 429 or status >= 500 or j.get("error") == "not_seen"
        w["left"] -= 1
        if again and w["left"] > 0:
            w["due"] = now + RETRY_S
            self.wait.append(w)
            return None
        if j.get("error") in ("not_seen", "speed"):
            return "info", "Speed trap not counted: the website did not see that drive"
        return None

    def text(self, trap, kmh):
        old = self.best.get(trap[0])
        return f"Speed trap {trap[1]}: {kmh:.0f} km/h" + (f" (your best: {old:.0f})" if old else "")


# ------------------------------------------------------------------------------------------------ the website
def seen(track, trap, kmh, now):
    """track = [(time, x, z, km/h, ...)] as the website got them. -> ("", time of the pass) or (why not, None)."""
    hit, why = None, "not_seen"
    for a, b in zip(track, track[1:]):
        gap = b[0] - a[0]
        if now - b[0] > SEEN_S or not 0 < gap <= SEEN_GAP_S or cross(trap, a, b, SEEN_HALF_M, False) is None:
            continue
        real = math.hypot(b[1] - a[1], b[2] - a[2]) / gap * 3.6
        if kmh <= max(a[3], b[3]) + 25 and kmh <= real * 1.6 + 40:
            hit = b[0]
        else:
            why = "speed"
    return ("", hit) if hit is not None else (why, None)


class Board:
    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()
        self.d, self.used, self.told = None, {}, {}

    def _load(self):
        if self.d is None:
            try:
                with open(self.path, encoding="utf-8") as f:
                    d = json.load(f)
                self.d = {k: v for k, v in d["traps"].items() if k in BY_ID and isinstance(v, dict)}
            except FileNotFoundError:
                self.d = {}
        return self.d

    def _save(self):
        tmp = str(self.path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"v": 1, "traps": self.d}, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def _rows(self, tid, hidden=None):
        """[(key, row)] fastest first; equal speeds: the earlier one stays in front."""
        rows = [(k, r) for k, r in self._load().get(tid, {}).items() if hidden is None or not hidden(r["driver"])]
        return sorted(rows, key=lambda kr: (-kr[1]["kmh"], kr[1]["at"]))

    def add(self, pk, driver, trap, kmh, car, passed, now, hidden=None):
        """One checked pass. -> {"best", "pos", "of", "new", "post": None or what discord() needs}; None = this pass
        was counted already."""
        with self.lock:
            tid = trap[0]
            if passed - self.used.get((pk, tid), -1e18) < 1.0:
                return None
            self.used[(pk, tid)] = passed
            if len(self.used) > 5000:
                self.used = {k: v for k, v in self.used.items() if now - v < 600}
            before = self._rows(tid, hidden)
            old_pos = next((i for i, (k, _r) in enumerate(before, 1) if k == pk), None)
            rows = self._load().setdefault(tid, {})
            old = rows.get(pk)
            new = old is None or kmh > old["kmh"]
            if new:
                rows[pk] = {"driver": driver, "kmh": kmh, "car": car, "at": int(now)}
                for k, _r in self._rows(tid)[KEEP:]:
                    del rows[k]
                self._save()
            after = self._rows(tid, hidden)
            pos = next((i for i, (k, _r) in enumerate(after, 1) if k == pk), None)
            ans = {"best": rows[pk]["kmh"] if pk in rows else kmh, "pos": pos, "of": len(after), "new": bool(new and pos), "post": None}
            if new and pos and pos <= 3 and (pos == 1 or old_pos is None or pos < old_pos):
                own = pos == 1 and old_pos == 1
                if not own or now - self.told.get((pk, tid), -1e18) >= POST_AGAIN_S:
                    self.told[(pk, tid)] = now
                    lead = before[0][1] if before else None
                    ans["post"] = {"driver": driver, "trap": trap, "kmh": kmh, "car": car, "pos": pos, "own": own,
                                   "lead": dict(lead) if lead and pos == 1 else None}
            return ans

    def public(self, hidden=None, top=10):
        with self.lock:
            return {"ok": True, "traps": [
                {"id": t[0], "name": t[1], "x": round(t[2]), "z": round(t[3]), "limit": t[5], "drivers": len(rows),
                 "rows": [{"driver": r["driver"], "kmh": r["kmh"], "car": r["car"], "at": r["at"]} for _k, r in rows[:top]]}
                for t in TRAPS for rows in (self._rows(t[0], hidden),)]}


def _md(s):
    """A name as plain text in a Discord message."""
    s = "".join(c if c.isprintable() else " " for c in str(s))
    return "".join("\\" + c if c in "\\*_~`|>#[]()<@:-" else c for c in s)[:120]


def discord(p):
    """The message for one record. It can ping nobody."""
    t, lead = p["trap"], p["lead"]
    text = f"\U0001f4f8 **{_md(p['driver'])}** did **{p['kmh']:.0f} km/h** at *{t[1]}*" + (f" (limit {t[5]})" if t[5] else "")
    line = f"New #{p['pos']}"
    if lead:
        by = p["kmh"] - lead["kmh"]
        by = f"{by:.0f}" if by >= 1 else f"{by:.1f}"
        line += f", {by} km/h faster than " + ("the old record, also theirs" if p["own"] else _md(lead["driver"]))
    if p["car"]:
        line += f" \u00b7 {_md(p['car'])}"
    return {"username": "ChilledDVS EVO speed traps", "content": text + "\n" + line, "allowed_mentions": {"parse": []}, "flags": 4}
