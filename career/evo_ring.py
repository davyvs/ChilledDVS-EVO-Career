"""evo_ring.py - the Nürburgring in the career (2026-12-22): lap timing, ring tickets, the racing school, season records.

One stdlib-only module, copied next to the app, the website and the career engine (like evo_rp.py):
  app      LapTimer(track) fed with the positions it already reads (10 a second): laps, sectors, invalid laps.
  website  Watch: the same LapTimer, coarse, on the position feed (a post every ~2 s). A lap claim gets its stamp from it
           ("site"), so a lap nobody drove is never taken. The app cannot send that stamp.
  engine   settings / check / Book: tickets, school fees, licences and records from the ledger. Every price is decided at
           check time and stored in the entry; the fold only adds up what is stored.

Tracks: the centre lines come from the same OpenStreetMap extract and game calibration as eifel_world.json (map data (c)
OpenStreetMap contributors, ODbL). The start and finish lines are OUR OWN lines on that centre line, not the game's:
  nords  Bridge to Gantry, 19.1 km: from the bridge at Antoniusbuche to the Döttinger Höhe
  gp     the Grand Prix track with the Mercedes arena and the far hairpin, 5.1 km, start = finish

HOW EXACT: a crossing is interpolated between two samples 0.1 s apart. That itself costs well under 0.01 s; the real
error is how old the game's position is when it is read (up to one frame) plus the read itself. In the simulation of
test_ring.py (one 60 Hz frame of random age per read) a lap is within 0.05 s. So times are kept and shown in TENTHS,
and equal tenths are a tie (the earlier lap stays in front). The website sees a position only every ~2 s: it confirms
that the lap was driven, on the track and in about that time (see Watch.stamp), never the tenths.

Clean lap: the car stays within `width` metres of the centre line. All four wheels off the track for 0.8 s also makes a
lap invalid, but only while the game's "tyres out" number makes sense (evo_drift reads the same one).

Config: one top-level key "ring" (see DEFAULTS); off without "enabled": true and a "from" date.
"""
import bisect
import datetime
import math
import re
import time

GEO = {
    "nords": (
        "34268 53023 -1362 1658 -103 146 -143 223 -67 127 -251 531 -150 230 -171 195 -754 727 -56 61 -99 141 -41 73 "
        "-85 185 -66 186 -64 118 -45 49 -62 44 -76 32 -79 12 -125 -5 -289 -50 -128 15 -85 31 -70 37 -330 215 -200 139 "
        "-76 21 -69 -9 -51 -17 -59 -28 -159 -111 -558 -453 -169 -161 -118 -124 -150 -170 -255 -341 -152 -224 -74 -93 "
        "-90 -60 -67 -23 -50 -6 -59 10 -102 58 -108 103 -62 79 -54 83 -459 871 -58 93 -69 96 -93 102 -161 145 -304 "
        "206 -92 51 -365 175 -285 123 -107 34 -190 27 -86 2 -199 -22 -124 -35 -118 -53 -1045 -533 -179 -65 -242 -68 "
        "-209 -38 -1048 -90 -87 -2 -69 7 -61 14 -314 144 -123 43 -91 13 -81 -4 -75 -14 -108 -42 -74 -49 -203 -179 "
        "-112 -106 -54 -62 -82 -118 -39 -68 -124 -296 -74 -134 -53 -66 -59 -54 -67 -49 -322 -202 -89 -62 -89 -93 -45 "
        "-76 -31 -71 -77 -281 -45 -93 -47 -59 -45 -41 -50 -33 -56 -26 -79 -23 -1290 -209 -97 -24 -61 -27 -72 -41 -61 "
        "-53 -65 -79 -59 -103 -28 -103 -13 -235 -20 -165 -20 -86 -78 -167 -57 -72 -110 -102 -74 -53 -2433 -1683 -142 "
        "-107 -137 -117 -136 -127 -136 -146 -148 -179 -1703 -2101 -62 -94 -65 -131 -31 -105 -21 -103 -7 -141 -63 -671 "
        "4 -141 11 -76 48 -172 405 -959 78 -212 36 -130 25 -120 123 -827 44 -214 21 -158 35 -563 -6 -181 -66 -771 -35 "
        "-280 -15 -230 -70 -438 -51 -228 -128 -485 -136 -392 -225 -529 -495 -1062 -752 -1889 -129 -268 -100 -168 -140 "
        "-198 -204 -240 -164 -162 -287 -233 -202 -125 -122 -69 -300 -141 -870 -392 -113 -53 -65 -38 -81 -62 -65 -65 "
        "-40 -57 -32 -55 -36 -96 -16 -80 -6 -98 6 -63 8 -61 23 -77 35 -75 47 -74 62 -70 84 -73 91 -54 110 -50 1158 "
        "-473 464 -195 409 -197 188 -112 135 -95 226 -227 253 -227 114 -87 518 -333 125 -103 192 -186 779 -828 244 "
        "-238 205 -175 222 -172 274 -227 177 -166 268 -297 146 -182 183 -292 101 -221 511 -1255 19 -74 13 -83 0 -59 "
        "-39 -928 16 -112 51 -162 44 -87 62 -95 85 -89 93 -69 252 -160 68 -50 54 -53 43 -59 40 -69 75 -178 25 -88 0 "
        "-84 -16 -60 -30 -63 -46 -62 -125 -126 -38 -49 -37 -72 -19 -65 -8 -77 6 -74 13 -64 31 -72 95 -116 179 -181 "
        "199 -185 187 -153 842 -632 191 -171 169 -188 499 -582 199 -203 1108 -1061 81 -90 69 -85 531 -752 69 -113 77 "
        "-164 34 -99 24 -102 17 -91 8 -103 -4 -167 -11 -85 -35 -156 -197 -781 -35 -164 -67 -233 -22 -54 -55 -88 -35 "
        "-38 -71 -59 -84 -46 -110 -38 -64 -12 -65 -2 -407 22 -72 -1 -114 -22 -49 -17 -89 -43 -499 -293 -135 -93 -465 "
        "-348 -90 -76 -52 -59 -28 -46 -50 -137 -7 -80 7 -93 19 -88 24 -53 50 -68 47 -45 78 -58 86 -47 363 -173 509 "
        "-272 133 -81 196 -138 379 -320 83 -75 101 -104 79 -125 52 -123 14 -48 17 -114 18 -298 27 -116 46 -103 460 "
        "-759 82 -118 121 -131 136 -115 131 -79 172 -71 207 -65 153 -12 95 7 382 74 151 54 146 77 441 275 980 690 126 "
        "95 83 92 37 63 25 51 93 264 29 59 43 60 56 50 39 23 100 37 36 5 42 3 43 -7 38 -15 55 -46 42 -53 125 -221 47 "
        "-66 40 -50 41 -38 82 -56 116 -53 136 -35 396 -57 276 -24 828 -45 583 -29 194 0 128 15 133 26 1039 257 112 8 "
        "53 -4 61 -13 61 -23 57 -31 60 -43 48 -45 38 -45 281 -484 64 -190 34 -179 5 -190 -29 -469 7 -97 14 -61 25 -56 "
        "29 -43 45 -47 65 -50 148 -80 247 -119 225 -97 353 -138 399 -147 284 -95 516 -161 338 -90 2119 -453 174 -50 "
        "110 -43 171 -105 1293 -969 214 -139 129 -55 142 -29 154 -12 86 8 108 28 117 70 55 48 64 80 35 61 24 56 45 "
        "167 65 324 17 269 -91 1051 -6 315 8 258 52 914 25 224 32 197 51 190 145 431 85 202 70 140 93 145 153 192 362 "
        "397 101 92 158 117 550 361 139 69 1549 641 189 74 142 37 152 23 139 7 1364 -48 224 4 381 39 1952 226 236 43 "
        "618 171 810 234 187 71 99 45 104 51 193 113 175 121 101 79 344 297 119 96 272 192 155 90 218 113 733 343 254 "
        "107 98 33 58 12 55 9 143 4 202 -19 351 -62 132 -41 340 -170 617 -339 243 -151 214 -158 640 -493 300 -263 145 "
        "-140 176 -154 173 -108 140 -60 126 -37 338 -62 998 -165 428 -53 174 -37 512 -145 117 -21 90 3 89 29 86 49 82 "
        "73 62 87 29 67 11 57 5 116 -16 124 -32 128 -57 122 -58 81 -85 81 -415 345 -263 192 -140 95 -135 108 -220 221 "
        "-161 137 -211 138 -307 237 -131 81 -286 157 -64 47 -45 54 -43 84 -17 89 3 71 10 47 14 42 41 66 63 65 60 36 "
        "98 27 64 3 57 -7 101 -40 60 -44 36 -40 39 -68 95 -255 60 -122 41 -68 87 -96 112 -97 318 -253 170 -121 199 "
        "-85 1505 -485 187 -44 205 -30 517 -59 82 -12 92 -23 91 -42 131 -85 697 -557 107 -105 134 -150 76 -100 275 "
        "-412 88 -147 34 -82 28 -140 -3 -86 -12 -106 -78 -390 -15 -111 0 -66 15 -111 16 -53 42 -84 556 -832 69 -88 59 "
        "-55 103 -65 63 -30 177 -42 79 -1 107 14 98 25 155 70 430 227 103 46 190 54 486 100 123 33 705 217 189 85 163 "
        "114 88 78 68 75 54 67 208 322 75 101 73 86 73 65 104 73 106 56 229 99 97 31 98 17 319 13 117 18 106 30 73 37 "
        "61 41 116 105 647 737 214 263 96 175 29 78 31 126 6 178 -30 203 -27 80 -23 58 -146 287 -136 299 -91 260 -128 "
        "401 -40 170 -6 72 4 90 26 106 23 54 77 111 293 301 114 84 158 90 119 43 83 23 335 59 202 42 68 22 70 31 54 "
        "37 48 40 54 60 43 70 29 71 16 66 145 1423 -1 110 -26 127 -19 47 -70 119 -42 52 -69 64 -85 53 -85 39 -94 24 "
        "-117 14 -166 -1 -643 -28 -987 -98 -134 6 -96 15 -83 31 -51 24 -52 34 -48 38 -39 42 -69 104 -25 61 -48 202 "
        "-65 216 -39 82 -44 74 -682 890 -49 78 -179 401 -129 350 -48 174 -15 98 -3 121 95 768 -3 229 -23 352 -2 145 "
        "41 838 -14 144 -26 91 -27 54 -67 103 -253 300 -90 99 -120 95 -88 56 -108 48 -152 50 -394 90 -323 82 -110 45 "
        "-100 57 -87 64 -80 70 -822 854 -132 153 -102 141 -96 167 -457 968 -140 271 -95 140 -121 147 -133 136 -198 "
        "168 -113 81 -86 48 -266 116 -191 105 -516 416 -119 80 -155 78 -116 46 -155 51 -626 123 -403 106 -149 50 "
        "-1205 451 -288 84 -310 61 -186 23 -170 12 -163 4 -112 -9 -83 -15 -81 -25 -175 -79 -84 -54 -117 -91 -443 -394 "
        "-159 -118 -107 -63 -116 -47 -119 -30 -54 -7 -58 1 -99 12 -116 34 -115 51 -116 65 -1139 775 -127 99 -38 41 "
        "-59 84 -21 41 -29 86 -7 46 -1 44 8 48 52 145 33 53 228 263 146 155 141 128 145 101 156 87 218 98 248 101 637 "
        "231 726 228 105 36 76 37 97 78 48 58 302 449 66 128 45 120 169 601 26 141 12 152 -1 104 -22 180 -39 188 -78 "
        "202 -47 92 -114 173 -125 144 -66 63 -78 67 -93 68 -127 79 -1458 799 -6613 3988 -2145 1323 -7720 4874 -191 "
        "132 -162 125 -156 141 -101 101 -104 110"
    ),
    "gp": (
        "26472 58523 130 -41 325 -85 893 -205 179 -33 58 -1 104 27 102 46 49 31 105 116 33 51 27 81 11 139 -10 140 "
        "-33 100 -77 118 -58 67 -1440 1483 -2013 2041 -1009 1035 -229 215 -268 234 -379 294 -340 226 -290 185 -92 40 "
        "-24 5 -28 -4 -25 -10 -43 -37 -32 -53 -13 -37 -4 -83 53 -228 40 -122 93 -224 213 -370 79 -168 25 -102 -2 -168 "
        "-23 -97 -29 -82 -41 -73 -46 -64 -68 -66 -67 -49 -79 -43 -154 -36 -92 -6 -112 6 -296 40 -289 52 -219 56 -160 "
        "51 -122 44 -100 46 -72 43 -85 76 -42 47 -54 90 -25 71 -9 78 14 55 35 91 48 62 52 42 63 38 40 19 63 18 376 "
        "-15 134 16 67 25 56 43 27 41 20 72 16 152 0 65 -98 822 -215 1200 -30 123 -583 1840 -23 146 -3 78 12 97 30 "
        "103 50 108 53 75 68 75 92 72 74 45 703 339 36 24 89 79 47 59 28 75 9 102 -8 101 -36 90 -65 94 -84 78 -41 28 "
        "-884 483 -473 296 -110 78 -289 224 -331 280 -191 179 -203 212 -77 85 -171 214 -283 369 -120 176 -107 174 "
        "-246 436 -72 112 -83 92 -58 40 -43 18 -80 18 -83 2 -87 -21 -54 -19 -106 -63 -58 -70 -19 -33 -33 -88 -14 -90 "
        "3 -101 24 -85 56 -95 1942 -1942 110 -130 45 -85 44 -120 40 -148 13 -82 6 -96 -4 -129 -27 -169 -100 -317 -39 "
        "-180 -15 -171 16 -174 35 -148 108 -351 491 -1482 99 -321 124 -443 307 -974 20 -102 -2 -93 -27 -86 -21 -41 "
        "-53 -69 -59 -53 -72 -41 -1198 -526 -49 -29 -83 -66 -57 -65 -51 -96 -15 -39 -31 -130 -10 -164 3 -62 6 -57 29 "
        "-89 22 -43 79 -119 1138 -1367 995 -1217 94 -100 97 -89 53 -45 55 -37 167 -92 104 -44 145 -50 4090 -1086 65 "
        "-46 50 -59 39 -79 86 -240 67 -110 92 -83 74 -50"
    ),
}      # x, z in 0.1 m, each point as the step from the one before; closed

# gates: metres along the centre line from the start line; name: the place there. min_s: faster than this is no lap.
LAYOUTS = {
    "nords": {"name": "Nordschleife", "line": "Bridge to Gantry", "start": 40.0, "len": 19100.0, "width": 15.0,
              "gates": ((4480.0, "Aremberg"), (10020.0, "Bergwerk"), (12890.0, "Karussell"), (15570.0, "Pflanzgarten")),
              "min_s": 300, "max_s": 2400},
    "gp": {"name": "GP track", "line": "Full lap", "start": 250.0, "len": None, "width": 22.0,
           "gates": ((1800.0, "Arena"), (2810.0, "Hairpin")), "min_s": 80, "max_s": 900},
}
ORDER = ("nords", "gp")
KINDS = ("ring_ticket", "ring_school", "rp_lap")        # ledger types; rp_lap comes from the app only
TICKETS = ("day", "season")
LEVELS = ("c", "b", "a")
OTHER = "other"
JUMP_MS, JUMP_M = 130.0, 15.0        # m/s and slack: a longer step between two samples is a teleport
TYRES_S, TYRES_TRUST = 0.8, 0.3      # all wheels off this long; the number is not used when it says so this often

# what the engine uses while career_config.json's "ring" block leaves a number out (PROPOSED: the owner decides)
DEFAULTS = {
    "enabled": False, "from": "", "laps_per_day": 60, "top": 10,
    "tickets": {"day": 750, "season": 9000},
    "school": {
        "c": {"fee": 1500, "off_pct": 5, "lessons": [
            {"id": "c1", "kind": "clean", "layout": "nords"},
            {"id": "c2", "kind": "clean", "layout": "gp"},
            {"id": "c3", "kind": "steady", "layout": "gp", "laps": 2, "within_s": 5}]},
        "b": {"fee": 5000, "off_pct": 10, "lessons": [
            {"id": "b1", "kind": "time", "layout": "nords", "max_s": 540},
            {"id": "b2", "kind": "time", "layout": "gp", "max_s": 155},
            {"id": "b3", "kind": "steady", "layout": "gp", "laps": 3, "within_s": 3}]},
        "a": {"fee": 15000, "off_pct": 20, "lessons": [
            {"id": "a1", "kind": "time", "layout": "nords", "max_s": 465},
            {"id": "a2", "kind": "time", "layout": "gp", "max_s": 132},
            {"id": "a3", "kind": "groups", "layout": "nords", "groups": 3}]},
    },
}


# ---------------------------------------------------------------------------------------------- the track
class Track:
    """One closed centre line. s = metres along it from the START LINE of its layout, 0 .. length."""

    def __init__(self, key):
        lay = LAYOUTS[key]
        self.key, self.width = key, lay["width"]
        nums, pts, x, z = [int(v) for v in GEO[key].split()], [], 0, 0
        for i in range(0, len(nums), 2):
            x, z = x + nums[i], z + nums[i + 1]
            pts.append((x / 10.0, z / 10.0))
        pts.append(pts[0])
        self.pts, self.cum = pts, [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        self.length, self.start = self.cum[-1], lay["start"]
        self.lap = lay["len"] or self.length
        self.gates = [g for g, _name in lay["gates"]] + [self.lap]
        self.home = self.at(0.0)

    def at(self, s):
        """(x, z) at s metres after the start line."""
        r = (s + self.start) % self.length
        i = min(len(self.pts) - 2, max(0, bisect.bisect_right(self.cum, r) - 1))
        (ax, az), (bx, bz) = self.pts[i], self.pts[i + 1]
        f = (r - self.cum[i]) / ((self.cum[i + 1] - self.cum[i]) or 1.0)
        return ax + (bx - ax) * f, az + (bz - az) * f

    def project(self, x, z, lo, hi):
        """The nearest point of the line between s = lo and s = hi (lo may be below 0) -> (s, distance)."""
        n, L = len(self.pts) - 1, self.length
        a = lo + self.start
        turn = math.floor(a / L)
        i = min(n - 1, max(0, bisect.bisect_right(self.cum, a - turn * L) - 1))
        base, best, end = turn * L, (lo, 1e18), hi + self.start
        for _ in range(n):
            if base + self.cum[i] > end:
                break
            (ax, az), (bx, bz) = self.pts[i], self.pts[i + 1]
            dx, dz = bx - ax, bz - az
            seg = dx * dx + dz * dz
            f = max(0.0, min(1.0, ((x - ax) * dx + (z - az) * dz) / seg)) if seg else 0.0
            d = math.hypot(x - ax - dx * f, z - az - dz * f)
            if d < best[1]:
                best = (base + self.cum[i] + f * math.sqrt(seg) - self.start, d)
            i += 1
            if i == n:
                i, base = 0, base + L
        return best


_TRACKS = {}


def track(key):
    if key not in _TRACKS:
        _TRACKS[key] = Track(key)
    return _TRACKS[key]


# ---------------------------------------------------------------------------------------------- lap timing
class LapTimer:
    """Laps of one layout from positions. feed() -> events:
      {"ev": "start"}                                  the start line was crossed
      {"ev": "sector", "n", "ms", "total"}             a sector ended (n = 1 ..; the last one comes with the lap)
      {"ev": "invalid", "why"}                         once: off_track / cut / signal
      {"ev": "abort", "why"}                           the lap is over without a time: teleport / signal / turned / car / slow
      {"ev": "lap", "layout", "ms", "sectors", "valid", "why", "car", "vmax", "t0", "t1", "gap"}
    coarse=True is the website's: a post every ~2 s, so a longer gap is normal and corners are cut by the chord."""

    def __init__(self, key, coarse=False):
        self.tr, self.key, self.coarse = track(key), key, coarse
        self.gap_max = 20.0 if coarse else 3.0           # longer without a sample: the lap is gone
        self.gate_gap = 20.0 if coarse else 0.5          # a line crossed in a longer gap has no exact time
        self.width = self.tr.width + (5.0 if coarse else 0.0)
        self.prev = None                                 # (t, x, z, s or None)
        self.reset()

    def reset(self):
        self.on = False
        self.t0, self.s, self.s_max, self.i = 0.0, 0.0, 0.0, 0
        self.times, self.valid, self.why, self.car, self.vmax = [], True, "", "", 0.0
        self.loose, self.away_t, self.gate_gaps = 0.0, None, 0.0
        self.n, self.n_off, self.off_t, self.off_hit = 0, 0, None, False

    def elapsed(self, t):
        return max(0.0, t - self.t0) if self.on else 0.0

    def _abort(self, why, out):
        self.reset()
        out.append({"ev": "abort", "why": why})

    def _bad(self, why, out):
        if self.valid:
            self.valid, self.why = False, why
            out.append({"ev": "invalid", "why": why})

    def feed(self, t, x, z, kmh=0.0, car="", tyres=None):
        out, tr, p = [], self.tr, self.prev
        if p is not None and t <= p[0]:
            return out
        if p is not None and not self.coarse and kmh > 20 and x == p[1] and z == p[2]:
            return out                                   # the game did not write a new position yet: the same sample
        dt = t - p[0] if p is not None else None
        step = math.hypot(x - p[1], z - p[2]) if p is not None else 0.0
        cont = dt is not None and dt <= self.gap_max and step <= JUMP_MS * dt + JUMP_M
        if self.on:
            if not cont:
                self._abort("signal" if dt > self.gap_max else "teleport", out)
            elif car and self.car and car != self.car:
                self._abort("car", out)
            elif t - self.t0 > LAYOUTS[self.key]["max_s"]:
                self._abort("slow", out)
        if self.on:
            self._run(t, dt, step, x, z, kmh, car, tyres, out)
            self.prev = (t, x, z, self.s if self.on else None)
            return out
        s, reach = None, 400.0 + step
        if math.hypot(x - tr.home[0], z - tr.home[1]) <= reach:
            s, d = tr.project(x, z, -reach, reach)
            s = s if d <= self.width else None
        if cont and s is not None and p[3] is not None and p[3] < 0.0 <= s:
            self._begin(p[0] + dt * (-p[3]) / (s - p[3]), s, dt, kmh, car, out)
        self.prev = (t, x, z, s)
        return out

    def _begin(self, t0, s, gap, kmh, car, out):
        self.reset()
        self.on, self.t0, self.s, self.s_max, self.car, self.vmax = True, t0, s, s, car, kmh
        self.gate_gaps = gap
        out.append({"ev": "start"})
        if gap > self.gate_gap:
            self._bad("signal", out)

    def _run(self, t, dt, step, x, z, kmh, car, tyres, out):
        tr = self.tr
        self.vmax, self.car = max(self.vmax, kmh), self.car or car
        self.loose += step
        s, d = tr.project(x, z, self.s - 60.0 - self.loose, self.s + self.loose * (1.6 if self.coarse else 1.25)
                          + (80.0 if self.coarse else 25.0))
        if tyres is not None and not self.coarse:
            self._tyres(t, kmh, tyres, out)
        if d > self.width:
            self._bad("off_track", out)
            self.away_t = t if self.away_t is None else self.away_t
            if d > 150.0 or t - self.away_t > 60.0:
                self._abort("left", out)
            return                                       # s stays where the car left; loose grows until it is back
        self.away_t = None
        old, self.s, self.loose = self.s, s, 0.0
        if s < -20.0 or s < self.s_max - 200.0:
            return self._abort("turned", out)
        self.s_max = max(self.s_max, s)
        while self.i < len(tr.gates) and s >= tr.gates[self.i]:
            g = tr.gates[self.i]
            at = t if s <= old else t - dt * min(1.0, max(0.0, (s - g) / (s - old)))
            at = max(at, self.t0 + (self.times[-1] if self.times else 0.0))
            if dt > self.gate_gap:
                self._bad("signal", out)
            self.times.append(at - self.t0)
            self.i += 1
            last = self.times[-1] - (self.times[-2] if len(self.times) > 1 else 0.0)
            if self.i < len(tr.gates):
                out.append({"ev": "sector", "n": self.i, "ms": int(round(last * 1000)),
                            "total": int(round(self.times[-1] * 1000))})
                continue
            self.gate_gaps += dt
            self._judge_tyres(out)
            cuts = [int(round(v * 1000)) for v in self.times]
            out.append({"ev": "lap", "layout": self.key, "ms": cuts[-1],
                        "sectors": [b - a for a, b in zip([0] + cuts, cuts)], "valid": self.valid, "why": self.why,
                        "car": self.car, "vmax": round(self.vmax, 1), "t0": self.t0, "t1": at, "gap": self.gate_gaps})
            over = s - g
            if tr.lap >= tr.length:                      # start = finish: the next lap is on already
                self._begin(at, over, dt, kmh, car, out)
            else:
                self.reset()
            return

    def _tyres(self, t, kmh, tyres, out):
        self.n += 1
        if tyres < 4 or kmh < 20:
            self.off_t = None
            return
        self.n_off += 1
        self.off_t = t if self.off_t is None else self.off_t
        if t - self.off_t >= TYRES_S:
            self.off_hit = True
            if self.n >= 100:
                self._judge_tyres(out)

    def _judge_tyres(self, out):
        if self.off_hit and self.n_off <= TYRES_TRUST * self.n:
            self._bad("off_track", out)


# ---------------------------------------------------------------------------------------------- the website's half
class Watch:
    """What the website's position feed saw: one coarse LapTimer per layout and driver, in memory only. The caller holds
    its own lock."""
    KEEP_S, KEEP_LAPS, IDLE_S = 2 * 86400, 60, 3600

    def __init__(self):
        self.who = {}                    # private key -> {"t", "timers", "laps"}

    def see(self, pk, t, x, z, v, car):
        w = self.who.get(pk)
        if w is None:
            if len(self.who) >= 2000:
                self.purge(t)
            w = self.who[pk] = {"t": t, "timers": {k: LapTimer(k, coarse=True) for k in ORDER}, "laps": []}
        w["t"] = t
        for tm in w["timers"].values():
            for ev in tm.feed(t, x, z, v, car):
                if ev["ev"] == "lap":
                    w["laps"].append({"layout": ev["layout"], "at": ev["t1"], "ms": ev["ms"], "gap": ev["gap"],
                                      "clean": ev["valid"], "car": ev["car"]})
                    del w["laps"][:-self.KEEP_LAPS]

    def purge(self, now):
        for k in [k for k, w in self.who.items()
                  if now - w["t"] > (self.KEEP_S if w["laps"] else self.IDLE_S)]:
            del self.who[k]

    def stamp(self, pk, layout, ms, now, cid=None):
        """The "site" stamp of one claim, or {"at": now, "ms": 0} when no lap was seen. The newest lap with a fitting time
        that no other claim (cid) has: two laps in a row are often equally fast, and each must get its own."""
        laps = [r for r in (self.who.get(pk) or {}).get("laps", ()) if r["layout"] == layout and now - r["at"] <= self.KEEP_S]
        ms = ms if isinstance(ms, (int, float)) and not isinstance(ms, bool) and math.isfinite(ms) else 0
        r = next((r for r in laps if cid and r.get("cid") == cid), None)
        if r is None:
            free = [r for r in laps if not r.get("cid")]
            fit = [r for r in free if abs(r["ms"] - ms) <= site_slack_ms(r["gap"])]
            r = fit[-1] if fit else min(free or laps, key=lambda r: abs(r["ms"] - ms), default=None)
            if fit and cid:
                r["cid"] = cid
        if r is None:
            return {"at": round(now, 1), "ms": 0, "gap": 0.0, "clean": False, "car": ""}
        return {"at": round(r["at"], 1), "ms": r["ms"], "gap": round(r["gap"], 1), "clean": r["clean"], "car": r["car"]}


def site_slack_ms(gap):
    """How far the website's own time may be from the app's: 0.75 s, + a quarter of the two gaps the lines fell in."""
    return 750 + 250 * max(0.0, min(40.0, gap))


# ---------------------------------------------------------------------------------------------- shape checks (evo_actions)
def _num(v, lo, hi, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(what)
    return v


def validate(action, p):
    """The payload of one ring action, shape only (the result fed back in gives the same). ValueError when refused."""
    p = p if isinstance(p, dict) else {}
    if action == "ring_ticket":
        if p.get("kind") not in TICKETS:
            raise ValueError("pick a day or a season ticket")
        return {"kind": p["kind"]}
    if action == "ring_school":
        if p.get("level") not in LEVELS:
            raise ValueError("pick a licence")
        return {"level": p["level"]}
    lay = p.get("layout")
    if lay not in ORDER:
        raise ValueError("unknown track")
    ms = int(_num(p.get("ms"), 1000, 3600000, "that is not a lap time"))
    sec = p.get("sectors")
    if not isinstance(sec, list) or len(sec) != len(LAYOUTS[lay]["gates"]) + 1:
        raise ValueError("the sectors do not fit the track")
    sec = [int(_num(v, 0, 3600000, "the sectors do not fit the track")) for v in sec]
    if abs(sum(sec) - ms) > 20:
        raise ValueError("the sectors do not add up to the lap")
    out = {"layout": lay, "ms": ms, "sectors": sec}
    site = p.get("site")                 # the website writes it (server.py drops one the app sends)
    if site is not None:
        if not isinstance(site, dict):
            raise ValueError("bad site stamp")
        car = site.get("car")
        out["site"] = {"at": round(_num(site.get("at"), 1e9, 4e9, "bad site stamp"), 1),
                       "ms": int(_num(site.get("ms"), 0, 3600000, "bad site stamp")),
                       "gap": round(_num(site.get("gap"), 0, 100, "bad site stamp"), 1), "clean": site.get("clean") is True,
                       "car": car[:48] if isinstance(car, str) and car.isprintable() else ""}
    return out


def describe(action, p):
    if action == "ring_ticket":
        return f'Ring ticket: {p.get("kind", "")}'
    if action == "ring_school":
        return f'Racing school: licence {str(p.get("level", "")).upper()}'
    return f'Ring lap: {LAYOUTS.get(p.get("layout"), {}).get("name", "")} {fmt_lap(p.get("ms"))}'


# ---------------------------------------------------------------------------------------------- texts
def fmt_lap(ms):
    """7:12.4 (tenths: see HOW EXACT)."""
    t = max(0, int(round((ms or 0) / 100.0)))
    return f"{t // 600}:{t // 10 % 60:02d}.{t % 10}"


def fmt_goal(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def lesson_text(x):
    name = LAYOUTS[x["layout"]]["name"]
    if x["kind"] == "time":
        return f"{name}: a clean lap under {fmt_goal(x['max_s'])}"
    if x["kind"] == "steady":
        return f"{name}: {x['laps']} clean laps in one day, within {x['within_s']} s of each other"
    if x["kind"] == "groups":
        return f"{name}: a clean lap in {x['groups']} car groups"
    return f"{name}: one clean lap"


# ---------------------------------------------------------------------------------------------- the engine's half
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _whole(v, d, lo=0, hi=10 ** 8):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lo <= v <= hi else d


def _lesson(x):
    """One lesson of the config, cleaned, or None."""
    if not isinstance(x, dict) or x.get("layout") not in ORDER or not re.match(r"^[a-z0-9_]{1,12}\Z", str(x.get("id") or "")):
        return None
    out = {"id": str(x["id"]), "kind": x.get("kind"), "layout": x["layout"]}
    for kind, keys in (("clean", {}), ("time", {"max_s": (1, 3600)}), ("steady", {"laps": (2, 10), "within_s": (1, 60)}),
                       ("groups", {"groups": (1, 10)})):
        if kind == x.get("kind"):
            for k, (lo, hi) in keys.items():
                out[k] = _whole(x.get(k), None, lo, hi)
            return None if None in out.values() else out
    return None


def settings(c):
    """The cleaned "ring" block. "from_t" is None while it is off (enabled not true, or no good "from" day)."""
    b = c.get("ring") if isinstance(c, dict) and isinstance(c.get("ring"), dict) else {}
    tk = b.get("tickets") if isinstance(b.get("tickets"), dict) else {}
    sc = b.get("school") if isinstance(b.get("school"), dict) else {}
    out = {"from_t": None, "laps_per_day": _whole(b.get("laps_per_day"), DEFAULTS["laps_per_day"], 1, 500),
           "top": _whole(b.get("top"), DEFAULTS["top"], 1, 50),
           "tickets": {k: _whole(tk.get(k), DEFAULTS["tickets"][k]) for k in TICKETS}, "school": {}}
    for lv in LEVELS:
        x, d = sc.get(lv) if isinstance(sc.get(lv), dict) else {}, DEFAULTS["school"][lv]
        ls = [v for v in map(_lesson, x["lessons"]) if v] if isinstance(x.get("lessons"), list) else []
        out["school"][lv] = {"fee": _whole(x.get("fee"), d["fee"]), "off_pct": _whole(x.get("off_pct"), d["off_pct"], 0, 90),
                             "lessons": ls or d["lessons"]}
    day = b.get("from")
    if b.get("enabled") is True and isinstance(day, str) and _DAY.match(day):
        try:
            out["from_t"] = time.mktime(datetime.date.fromisoformat(day).timetuple())
        except (ValueError, OverflowError):
            pass
    return out


def is_on(st, now):
    return st["from_t"] is not None and now >= st["from_t"]


def season_of(day):
    """The season of a day: a quarter of the year -> {"id": "2027-1", "last": its last day}."""
    d = datetime.date.fromisoformat(day)
    q = (d.month - 1) // 3
    nxt = datetime.date(d.year + (q == 3), (q + 1) % 4 * 3 + 1, 1)
    return {"id": f"{d.year}-{q + 1}", "last": (nxt - datetime.timedelta(days=1)).isoformat()}


def _off(st, n, pct):
    return max(0, int(round(n * (100 - pct) / 100.0)))


def prices(st, lic, day):
    """What the tickets cost this driver today: the licence takes some off, and a season ticket gets cheaper as the
    season runs out (rounded up to 50, never below a day ticket)."""
    pct = st["school"][LEVELS[lic - 1]]["off_pct"] if lic else 0
    d = datetime.date.fromisoformat(day)
    last = datetime.date.fromisoformat(season_of(day)["last"])
    first = datetime.date(last.year, last.month - 2, 1)
    left = ((last - d).days + 1) / ((last - first).days + 1)
    season = int(math.ceil(st["tickets"]["season"] * left / 50.0) * 50)
    return {"day": _off(st, st["tickets"]["day"], pct),
            "season": _off(st, max(st["tickets"]["day"], season), pct), "off_pct": pct}


def _person():
    return {"days": set(), "seasons": set(), "lic": 0, "school": {}, "best": {}, "n": 0, "per_day": {}, "laps": []}


class Book:
    """The ring's state from the ledger. fold(e) is called for every KINDS entry, oldest first."""

    def __init__(self):
        self.who = {}                    # sid -> _person()
        self.rec = {}                    # (season, layout, group) -> {sid: {"ms", "at", "car"}}
        self.ever = {}                   # (layout, group) -> {"sid", "ms", "at", "car"}

    def of(self, sid):
        return self.who.get(sid) or _person()

    def fold(self, e):
        """-> (what, money) for the pay history, or None."""
        q, t = self.who.setdefault(e["sid"], _person()), e["type"]
        if t == "ring_ticket":
            if e["kind"] == "season":
                q["seasons"].add(e["season"])
            else:
                q["days"].add(e["day"])
            return ("ring ticket: " + ("the whole season" if e["kind"] == "season" else "today"), -e["price"])
        if t == "ring_school":
            if e["level"] not in q["school"]:
                q["school"][e["level"]] = {"at": e["ts"][:19], "done": {}, "laps": []}
            return f'racing school: licence {e["level"].upper()}', -e["price"]
        day, lay, ms, cls = e["ts"][:10], e["layout"], e["ms"], e["cls"]
        q["n"] += 1
        q["per_day"][day] = q["per_day"].get(day, 0) + 1
        q["laps"].append({"layout": lay, "ms": ms, "at": e["ts"][:19], "car": e["car"], "cls": cls, "t0": e["t0"], "t1": e["t1"],
                          "sectors": e["sectors"]})
        while len(q["laps"]) > 100 and q["laps"][0]["t1"] < e["t1"] - 3 * 86400:      # a claim can be 2 days late
            del q["laps"][0]
        for lv, x in q["school"].items():
            if lv == school_open(q):
                x["laps"].append({"layout": lay, "ms": ms, "cls": cls, "day": day})
                del x["laps"][:-200]
                break
        for lid in e.get("passed") or ():
            for x in q["school"].values():
                x["done"].setdefault(lid, e["ts"][:19])
        q["lic"] = max(q["lic"], e.get("lic") or 0)
        row = {"ms": ms, "at": e["ts"][:19], "car": e["car"]}
        b = q["best"].get((lay, cls))
        if b is None or ms < b["ms"]:
            q["best"][(lay, cls)] = dict(row, sectors=e["sectors"])
        board = self.rec.setdefault((e["season"], lay, cls), {})
        if e["sid"] not in board or ms < board[e["sid"]]["ms"]:
            board[e["sid"]] = row
        if (lay, cls) not in self.ever or ms < self.ever[(lay, cls)]["ms"]:
            self.ever[(lay, cls)] = dict(row, sid=e["sid"])
        return None


def school_open(q):
    """The licence this driver paid for and has not passed yet, else None."""
    return next((lv for i, lv in enumerate(LEVELS) if lv in q["school"] and q["lic"] <= i), None)


def _lesson_ok(x, laps):
    """Is a lesson done with these laps (newest last; the newest one is the lap being judged)?"""
    rows = [r for r in laps if r["layout"] == x["layout"]]
    if not rows or rows[-1] is not laps[-1]:
        return False
    if x["kind"] == "time":
        return rows[-1]["ms"] < x["max_s"] * 1000
    if x["kind"] == "steady":
        ms = [r["ms"] for r in rows if r["day"] == rows[-1]["day"]][-x["laps"]:]
        return len(ms) == x["laps"] and max(ms) - min(ms) <= x["within_s"] * 1000
    if x["kind"] == "groups":
        return len({r["cls"] for r in rows if r["cls"] != OTHER}) >= x["groups"]
    return True


def check(book, c, sid, money, action, params, base, resolve, cash, on_nords):
    """One ring action against the career -> (ledger entry, message), ValueError when refused. resolve(app car name) ->
    {"id", "name", "cls"} or None; cash(n) -> "€750"; on_nords(sid, t) False = the driver was not on the server."""
    st, now, day = settings(c), base["t"], base["ts"][:10]
    if not is_on(st, now):
        raise ValueError("the Nürburgring is not open yet")
    p, q = validate(action, params), book.of(sid)
    se = season_of(day)
    if action == "ring_ticket":
        price = prices(st, q["lic"], day)[p["kind"]]
        if se["id"] in q["seasons"]:
            raise ValueError("you already have a season ticket")
        if p["kind"] == "day" and day in q["days"]:
            raise ValueError("you already have a ticket for today")
        if money < price:
            raise ValueError(f"not enough money: this ticket costs {cash(price)}")
        return dict(base, type=action, kind=p["kind"], day=day, season=se["id"], price=price), \
            f"ring ticket bought for {cash(price)}: your clean laps count " + \
            ("today" if p["kind"] == "day" else f"until {se['last']}")
    if action == "ring_school":
        i, fee = LEVELS.index(p["level"]), st["school"][p["level"]]["fee"]
        if q["lic"] > i or p["level"] in q["school"]:
            raise ValueError("you already paid for this licence" if q["lic"] <= i else "you already have this licence")
        if q["lic"] < i:
            raise ValueError(f"get licence {LEVELS[i - 1].upper()} first")
        if money < fee:
            raise ValueError(f"not enough money: this licence costs {cash(fee)}")
        return dict(base, type=action, level=p["level"], price=fee), \
            f"racing school paid ({cash(fee)}): do the lessons for licence {p['level'].upper()}"
    lay, site = LAYOUTS[p["layout"]], p.get("site")
    if site is None or not site["ms"]:
        raise ValueError("lap not counted: the website did not see it. Keep the app running and Share my drive on")
    if abs(site["ms"] - p["ms"]) > site_slack_ms(site["gap"]):
        raise ValueError("lap not counted: the time does not fit what the website saw")
    if not site["clean"]:
        raise ValueError("lap not counted: the website saw you off the track")
    if p["ms"] < lay["min_s"] * 1000:
        raise ValueError("lap not counted: that is too fast to be a lap")
    t1 = min(now, max(now - Watch.KEEP_S, site["at"]))
    t0 = t1 - p["ms"] / 1000.0
    if t0 < st["from_t"]:
        raise ValueError("lap not counted: the Nürburgring was not open yet")
    if on_nords(sid, t1) is False:
        raise ValueError("lap not counted: laps only count on the ChilledDVS Eifel free roam")
    d1 = time.strftime("%Y-%m-%d", time.localtime(t1))
    d0 = time.strftime("%Y-%m-%d", time.localtime(t0))
    if not ({d0, d1} & q["days"] or {season_of(d0)["id"], season_of(d1)["id"]} & q["seasons"]):
        raise ValueError("lap not counted: buy a ring ticket first")
    if any(min(t1, r["t1"]) - max(t0, r["t0"]) > 0.2 * (t1 - t0) for r in q["laps"]):      # the website's clock is coarse
        raise ValueError("this lap is already counted")
    if q["per_day"].get(day, 0) >= st["laps_per_day"]:
        raise ValueError(f"that is {st['laps_per_day']} laps today: the next one counts tomorrow")
    try:
        car = resolve(site["car"]) if site["car"] else None
    except Exception:                    # noqa: BLE001 - a car the shop does not know: the lap counts under "other"
        car = None
    ms = int(round(p["ms"] / 100.0)) * 100               # tenths: see HOW EXACT
    cls = str((car or {}).get("cls") or OTHER)
    entry = dict(base, type=action, layout=p["layout"], ms=ms, sectors=p["sectors"], cls=cls,
                 car=str((car or {}).get("name") or site["car"] or "")[:48], season=season_of(d1)["id"],
                 t0=round(t0, 1), t1=round(t1, 1))
    msg = f"{lay['name']} {fmt_lap(ms)} counted"
    lv = school_open(q)
    if lv:
        x = q["school"][lv]
        laps = x["laps"] + [{"layout": p["layout"], "ms": ms, "cls": cls, "day": day}]
        lessons = st["school"][lv]["lessons"]
        new = [v["id"] for v in lessons if v["id"] not in x["done"] and _lesson_ok(v, laps)]
        if new:
            entry["passed"] = new
            msg += f", {len(new)} lesson{'' if len(new) == 1 else 's'} done"
        if all(v["id"] in x["done"] or v["id"] in new for v in lessons):       # also when the config dropped a lesson
            entry["lic"] = LEVELS.index(lv) + 1
            msg += f". You have licence {lv.upper()}!"
    return entry, msg


def entry_ok(e):
    """The shape every KINDS ledger entry needs, so one torn line never stops the fold."""
    whole = lambda k: isinstance(e.get(k), int) and not isinstance(e.get(k), bool) and e[k] >= 0      # noqa: E731
    if not isinstance(e.get("sid"), str):
        return False
    if e["type"] == "ring_ticket":
        return whole("price") and e.get("kind") in TICKETS and isinstance(e.get("day"), str) and isinstance(e.get("season"), str)
    if e["type"] == "ring_school":
        return whole("price") and e.get("level") in LEVELS
    return (whole("ms") and e.get("layout") in ORDER and isinstance(e.get("sectors"), list)
            and all(isinstance(e.get(k), str) for k in ("cls", "car", "season"))
            and all(isinstance(e.get(k), (int, float)) and not isinstance(e.get(k), bool) for k in ("t0", "t1"))
            and all(math.isfinite(e[k]) for k in ("t0", "t1"))
            and isinstance(e.get("passed") or [], list) and all(isinstance(v, str) for v in e.get("passed") or []) and (e.get("lic") is None or e["lic"] in (1, 2, 3)))


def _school_doc(st):
    return [{"level": lv, "fee": st["school"][lv]["fee"], "off_pct": st["school"][lv]["off_pct"],
             "lessons": [dict(x) for x in st["school"][lv]["lessons"]]} for lv in LEVELS]


def public_doc(book, c, now, day, groups, name_of):
    """The website's "ring" block (names only, never a Steam ID); None while the ring is off. groups: [(id, name)] of the
    dealer's classes, name_of(sid) -> the driver's name or None."""
    st = settings(c)
    if not is_on(st, now):
        return None
    se = season_of(day)
    known = [g for g, _n in groups]
    rec, ever = [], []
    for lay in ORDER:
        for g in known + [OTHER]:
            rows = sorted(((r["ms"], r["at"], s) for s, r in book.rec.get((se["id"], lay, g), {}).items() if name_of(s)))
            if rows:
                board = book.rec[(se["id"], lay, g)]
                rec.append({"layout": lay, "group": g, "drivers": len(rows), "rows": [
                    {"pos": 1 + sum(1 for o in rows if o[0] < ms), "driver": name_of(s), "ms": ms, "at": at,
                     "car": board[s]["car"], "lic": book.of(s)["lic"]} for ms, at, s in rows[:st["top"]]]})
            r = book.ever.get((lay, g))
            if r and name_of(r["sid"]):
                ever.append({"layout": lay, "group": g, "driver": name_of(r["sid"]), "ms": r["ms"], "at": r["at"], "car": r["car"]})
    return {"season": se, "layouts": [{"id": k, "name": LAYOUTS[k]["name"], "line": LAYOUTS[k]["line"],
                                       "km": round(track(k).lap / 1000.0, 1),
                                       "gates": [n for _s, n in LAYOUTS[k]["gates"]]} for k in ORDER],
            "groups": [{"id": g, "name": n} for g, n in groups] + [{"id": OTHER, "name": "Other cars"}],
            "tickets": prices(st, 0, day), "school": _school_doc(st), "records": rec, "ever": ever}


def private_doc(book, c, sid, now, day):
    """This driver's own "ring" block (the app and the own page); None while the ring is off."""
    st = settings(c)
    if not is_on(st, now):
        return None
    q, se = book.of(sid), season_of(day)
    lv = school_open(q)
    return {"season": se, "ticket": "season" if se["id"] in q["seasons"] else "day" if day in q["days"] else "", "day": day,
            "prices": prices(st, q["lic"], day), "lic": q["lic"], "open": lv or "",
            "done": sorted(q["school"][lv]["done"]) if lv else [], "school": _school_doc(st), "laps": q["n"],
            "best": [{"layout": lay, "group": g, "ms": r["ms"], "at": r["at"], "car": r["car"], "sectors": r["sectors"]}
                     for (lay, g), r in sorted(q["best"].items())],
            "last": [{k: r[k] for k in ("layout", "ms", "at", "car")} for r in q["laps"][-5:][::-1]]}
