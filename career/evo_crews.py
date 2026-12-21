"""EVO Crews 2.0 (6.2, 2026-12-20): identity, ranks, crew activities through Challenges 2.0, crew Rep.

The crews 2.0 book of CREWS2_SPEC.md (release61/crews2) with the 6.2 changes frozen in INTEGRATION_62.md F7:
  - CrewBook.established(sid, day, t) takes t = the moment being decided (REVIEW_62 #32);
  - CrewBook.person_facts(sid) holds the six E10 badge counts under their metric ids (K50), counted only from their
    part's start, and CrewBook.drain_changed() returns the sorted sids whose counts changed since the last call;
  - a crew nobody plays in closes after 90 days, with a notice 14 days before (A7, REVIEW_62 #29). Dormancy counts from
    the later of the last member activity and the moment crews 2.0 was switched on, so switching on never closes a
    crew at once.

Pure and deterministic: no file or network I/O (the `__main__` reports CLI is the only exception), no clock reads
(every time is passed in), stdlib only, Python 3.11 grammar. The engine loads it with `_mod62("evo_crews")` (K49) and
calls every CrewBook method through its `crew2(...)` wrapper: the first exception turns the book off for the rest of
that compute (degraded mode, K48).

CONFIG  career_config.json -> crews -> v2 = {"changes": [{"from": "YYYY-MM-DD HH:MM:SS", <keys>}], "mod": {...}}
  settings(c) is None while no changes row ever had enabled true: the engine builds no book and every export stays the
  6.1 export byte for byte. at(s, t) = DEFAULTS_V2 <- every row with from <= t, in from order; nested objects (limits,
  pay, rep_rules) merge key by key, lists replace, a value of the wrong type is ignored, keys outside changes / mod /
  _note are ignored. Decimals are read as Fraction(str(x)). Settings are cached by the sha256 of the block's canonical
  JSON (2.8 rule 10), never by the day. A part that is off at an entry's own time gives the 1.0 answer from every hook.
  A future row is never a deadline (K45): the first entry or .dirty after its from applies it.

BOOK  CrewBook(s, crews, people, ctx): crews / people are the engine's own dicts (shared, not copied); the 1.0 crew dict
  keeps its shape and cr["owner"] is always the Founder. Every crew gets a v2 record on first sight. ctx is a Ctx of
  callbacks (F10): pay(p, ts, what, route, money, xp, public=True) for crew log rows (money 0), person, recent,
  crew_apps, crew_pending, best, stat, names, local_day, week_of, now, crew_passes, counted(x, z), established(sid, day,
  t), drove_day(sid, day, t), can_host(sid, kind), event_done(ev). Optional: crew_add(cr, sid, ts, how) (the engine's
  own crew_add, used for an accepted application), max_members, invite_s. A value may be the object or a no-argument
  callable that returns it.

  Extras beyond F1 (all optional for the caller): can(cr, sid, perm, to=None) checks "lower rank only" and the
  caretaker lock when the target is given; finder_can(cr, sid, t, base=None) transforms the engine's own 1.0 value;
  join_needs_review(cr, sid=None) keeps applications made under review pending after review is switched off;
  on_result(row, t, att=None); member_info(cr, sid, t); pages_doc(t, limit=100, budget=200000); share_of(ch).

TIME  advance(t) runs before every entry (and at now): trial ends, event start snapshots, dormancy, the daily Rep
  snapshot at local midnight (rep on), Crew of the Month, the founder rotation (off in 6.2) and the config moments
  (switch transitions, moderation rows). It is O(1) when nothing is due (a heap plus a sorted config queue).

TEXTS  every crew text a player sees is plain English; nothing promises what the server cannot see.
"""
import bisect
import copy
import datetime
import hashlib
import heapq
import json
import math
import re
import sys
import time
import unicodedata
from fractions import Fraction

KINDS = ("crew_look", "crew_text", "crew_profile", "crew_rename", "crew_setup",
         "crew_role", "crew_lead", "crew_review", "crew_report", "crew_pref")
RANKS = ("trial", "member", "recruiter", "officer", "leader", "founder")          # index = rank
RIGHTS = {"invite": 2, "kick": 3, "promote": 3, "goals": 3, "versus": 4, "notice": 3, "profile": 4, "access": 4,
          "review": (2, 3), "events": (1, 3)}      # (switch on, switch off): recruiters_review, members_events
SPECS = (("street", "Street racing"), ("drift", "Drift"), ("touge", "Touge"), ("motorsport", "Motorsport"),
         ("meets", "Car culture & meets"), ("tuning", "Tuning & builds"), ("cruise", "Exploration & cruising"))
TONES = ("casual", "competitive", "newcomers")
LANGS = ("en", "de", "nl", "fr", "it", "es", "pt", "pl", "cs", "sk", "hu", "ro", "sv", "da", "no", "fi", "tr", "ru",
         "uk", "el", "ja", "zh", "ko")
WHY = ("name", "emblem", "text", "event", "cheating", "other")
VOTE_CATS = {"meet": "best car", "drift": "best style", "cruise": "best photo spot"}
FACT_IDS = ("crew_hosted", "crew_visits", "crew_attended", "crew_vs_won", "crew_goals", "crew_builder")   # E10, K50
EMBLEM_SHA = "8773e8f7492da602f80af709851a9873631c78986c5d8d0932cc0f1175df66dc"
DEFAULTS_V2 = {
    "enabled": False, "profile": False, "roles": False, "activities": False, "rep": False, "rotation": False,
    "rename_days": 30, "name_hold_days": 30, "found_every_days": 7, "joins_per_30_days": 2,
    "invites_per_day": 10, "invite_repeat_days": 14, "rank_changes_per_day": 20, "transfer_every_days": 7,
    "texts_per_actor_day": 3, "edits_per_actor_day": 5, "reports_per_day": 3, "report_same_crew_days": 7,
    "trial_days": 3, "trial_auto": True,
    "founder_away_days": 21, "founder_warn_days": 14, "caretaker_days": 14, "candidate_days": 30,
    "active_days": 14, "away_days": 30, "dormant_days": 30, "close_dormant_days": 90, "close_notice_days": 14,
    "limits": {"upcoming_actor": 3, "starts_actor_day": 2, "starts_actor_week": 5, "crew_factor": 2, "slot_days": 7,
               "goals_open": 2, "versus_open": 1, "versus_pair_days": 7, "counted_per_driver_day": 2,
               "announce_min": 60, "ahead_days": 14, "min_mins": 15, "max_mins": 120, "max_days": 14,
               "road_m": 150, "apart_m": 400, "checkin_before_min": 15, "accept_before_min": 30,
               "no_event_zones": [],
               "goal_min": {"finishes": 5, "routes": 2, "pbs": 2, "race_finishes": 2, "wins": 1, "drag_wins": 2,
                            "jobs": 3, "deliveries": 3, "taxi_rides": 3, "convoys": 1, "cells": 150},
               "counter_factor": 1.2, "record_margin_ms": 100, "record_margin_pct": 0.1},
    "pay": {"attend": 200, "attend_per_day": 1, "attend_per_week": 3, "decay": [1, 0.5, 0.25, 0], "decay_days": 30,
            "week_ceiling": 600},
    "rep_rules": {"window_days": 30, "full_days": 14, "best_per_day": 2, "best_per_week": 3, "guests_per_crew": 2,
                  "guest_once_days": 7, "supply": [1, 0.5, 0.25, 0], "pair": [1, 0.5, 0.25, 0],
                  "challenges_per_week": 2, "challenges_per_format_week": 1, "cp_win": 40, "co_joint": 25,
                  "pt_min_eligible": 2, "pt_member_days": 7, "pt_leaver_days": 14,
                  "list_reliability": 0.5, "list_held_days": 60, "cotm_min_crews": 3,
                  "tiers": [100, 200, 300, 400, 500], "tier_slack": 10}}

FORMATS = ("meet", "drift", "cruise", "race", "record", "counter", "goal", "vs")
PRESENCE = ("meet", "drift", "cruise")
FMT_NAMES = {"meet": "Meet", "drift": "Drift session", "cruise": "Cruise", "race": "Race", "record": "Record",
             "counter": "Crew challenge", "goal": "Crew goal", "vs": "Crew match"}
RANK_TITLES = ("Trial", "Member", "Recruiter", "Officer", "Leader", "Founder")
TIER_NAMES = ("Known", "Respected", "Renowned", "Elite", "Legendary")
WARN_KINDS = ("trial_due", "dormant_soon", "close_soon", "founder_away")
HIDDEN_TEXT = "Removed by the server team"
TEXT_BYTES = 1400
# field -> (characters, lines); short fields take Latin letters, digits, spaces and the CREW_NAME_RE punctuation
FIELDS = {"desc": (280, 4), "rules": (600, 12), "notice": (200, 3), "note": (120, 3), "title": (40, 1),
          "event_desc": (200, 3), "theme": (80, 1), "focus": (24, 1), "rank_title": (16, 1)}
SHORT_FIELDS = ("title", "theme", "focus", "rank_title")
TRIAL_CHOICES = (0, 3, 7, 14)
SHARES = ("split", "top")
CREW_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '&.!\-]{1,22}[A-Za-z0-9!.]$")     # = evo_career.CREW_NAME_RE
CREW_TAG_RE = re.compile(r"^[A-Z0-9]{0,4}$")                                         # = evo_career.CREW_TAG_RE
PLATE_BLOCK = ("FUCK", "SHIT", "CUNT", "NIGG", "FAG", "NAZI", "HITLER", "KKK", "RAPE", "WHORE", "SLUT", "COCK",
               "DICK", "PUSSY", "PENIS", "1488", "SIEG", "HEIL", "RETARD")   # = evo_career.PLATE_BLOCK (tags)
ID_RE = re.compile(r"^[0-9a-f]{10}$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
DAY_S = 86400
CREW_ROUTE = "Crew"
KEEP_ACTS = 50                       # C9: the book keeps the last 50 activities per crew for the exports
PUBLIC_ACTS, PRIVATE_ACTS, PRIVATE_RESULTS = 20, 12, 5
GUEST_NAME_DAYS = 30                 # members see their guests' names for 30 days after the event (C9)
RESERVED = ("admin", "moderator", "staff", "official", "support", "chilleddvs")
RESERVED_PHRASES = ("chilled dvs", "server team")


# ---------------------------------------------------------------- the emblem generator (crews2 Appendix A, canonical)
PALETTE = ("#FFB000", "#E8002D", "#FF6A13", "#F5C542", "#9BE22D", "#2ECC71", "#14B8A6", "#22B8F0",
           "#2F6BFF", "#8B5CF6", "#E040A0", "#FF7EB6", "#F2F4F7", "#AEB7C2", "#2B313B", "#0B0D12")
PALETTE_NAMES = ("amber", "red", "orange", "gold", "lime", "green", "teal", "cyan",
                 "blue", "violet", "magenta", "pink", "white", "silver", "graphite", "black")


def _r(v):
    return round(v + 0.0, 1)


def _pts(seq):
    return [[_r(x), _r(y)] for x, y in seq]


def _ngon(cx, cy, r, n, start_deg=-90.0):
    return [(cx + r * math.cos(math.radians(start_deg + 360.0 * i / n)),
             cy + r * math.sin(math.radians(start_deg + 360.0 * i / n))) for i in range(n)]


def _star(cx, cy, ro, ri, n, start_deg=-90.0):
    out = []
    for i in range(2 * n):
        r = ro if i % 2 == 0 else ri
        a = math.radians(start_deg + 180.0 * i / n)
        out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _rot(points, deg, cx=50.0, cy=50.0):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca) for x, y in points]


def _arc_band(cx, cy, ro, ri, a0, a1, steps):
    outer = [(cx + ro * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
              cy + ro * math.sin(math.radians(a0 + (a1 - a0) * i / steps))) for i in range(steps + 1)]
    inner = [(cx + ri * math.cos(math.radians(a1 - (a1 - a0) * i / steps)),
              cy + ri * math.sin(math.radians(a1 - (a1 - a0) * i / steps))) for i in range(steps + 1)]
    return outer + inner


SHAPES = {   # one outline polygon each, drawn in colour 1 with a colour-2 edge
    "shield": [(10, 6), (90, 6), (90, 46), (84, 64), (72, 79), (50, 95), (28, 79), (16, 64), (10, 46)],
    "round": _ngon(50, 50, 47, 32),
    "hex": _ngon(50, 50, 48, 6, start_deg=-90.0),
    "diamond": [(50, 2), (98, 50), (50, 98), (2, 50)],
    "square": [(14, 5), (86, 5), (95, 14), (95, 86), (86, 95), (14, 95), (5, 86), (5, 14)],
    "banner": [(10, 4), (90, 4), (90, 96), (50, 80), (10, 96)],
    "crest": [(4, 26), (50, 4), (96, 26), (88, 70), (50, 96), (12, 70)],
    "burst": _star(50, 50, 49, 41, 12),
}


def _glyphs():
    g = {}
    g["bolt"] = [("g", [(60, 2), (16, 58), (46, 58), (36, 98), (84, 38), (54, 38), (68, 2)])]
    g["flame"] = [("g", [(50, 2), (66, 22), (80, 40), (86, 60), (80, 80), (64, 94), (50, 98), (36, 94), (20, 80),
                         (14, 60), (20, 42), (32, 54), (32, 32), (42, 18)]),
                  ("s", [(50, 46), (60, 62), (63, 80), (50, 91), (37, 80), (40, 62)])]
    g["mountain"] = [("g", [(2, 92), (34, 34), (46, 54), (64, 16), (98, 92)]),
                     ("s", [(64, 16), (73, 34), (65, 30), (58, 37), (56, 32)])]
    g["crown"] = [("g", [(6, 86), (6, 28), (28, 52), (50, 12), (72, 52), (94, 28), (94, 86)]),
                  ("s", _rect(6, 70, 94, 76))]
    g["star"] = [("g", _star(50, 53, 48, 20, 5))]
    g["arrow"] = [("g", [(4, 18), (30, 18), (58, 50), (30, 82), (4, 82), (32, 50)]),
                  ("g", [(40, 18), (66, 18), (96, 50), (66, 82), (40, 82), (70, 50)])]
    flag = [("g", _rect(8, 4, 15, 98)), ("g", _rect(15, 8, 93, 56))]
    xs, ys = (15, 34.5, 54, 73.5, 93), (8, 24, 40, 56)
    for row in range(3):
        for col in range(4):
            if (row + col) % 2:
                flag.append(("s", _rect(xs[col], ys[row], xs[col + 1], ys[row + 1])))
    g["flag"] = flag
    wheel = [("g", _ngon(50, 50, 48, 24)), ("s", _ngon(50, 50, 37, 24)), ("g", _ngon(50, 50, 12, 12))]
    for k in range(5):
        wheel.append(("g", _rot(_rect(46, 13, 54, 40), 72 * k)))
    g["wheel"] = wheel
    g["piston"] = [("g", _rect(22, 4, 78, 40)), ("s", _rect(22, 12, 78, 15.5)), ("s", _rect(22, 21, 78, 24.5)),
                   ("g", [(40, 40), (60, 40), (57, 78), (43, 78)]), ("g", _ngon(50, 84, 14, 16)),
                   ("s", _ngon(50, 84, 6, 12))]
    wrench_g = [_rect(43, 34, 57, 98), [(28, 2), (72, 2), (72, 36), (28, 36)]]
    wrench_s = [_rect(42, 2, 58, 22)]
    g["wrench"] = [("g", _rot(wrench_g[0], 45)), ("g", _rot(wrench_g[1], 45)), ("s", _rot(wrench_s[0], 45))]
    g["road"] = [("g", [(38, 4), (62, 4), (98, 98), (2, 98)]),
                 ("s", [(49, 12), (51, 12), (51.6, 26), (48.4, 26)]),
                 ("s", [(48.2, 36), (51.8, 36), (52.8, 54), (47.2, 54)]),
                 ("s", [(47, 66), (53, 66), (54.4, 90), (45.6, 90)])]
    g["compass"] = [("g", [(50, 2), (60, 40), (98, 50), (60, 60), (50, 98), (40, 60), (2, 50), (40, 40)]),
                    ("s", _ngon(50, 50, 7, 12))]
    g["speed"] = [("g", [(4, 20), (96, 8), (80, 32), (10, 38)]), ("g", [(12, 46), (86, 38), (72, 60), (20, 64)]),
                 ("g", [(22, 72), (72, 66), (60, 86), (30, 90)])]
    gear = []
    teeth, ro, rr = 8, 48, 37
    for i in range(teeth):
        a0 = 360.0 * i / teeth - 90.0
        for a, r in ((a0 - 11, rr), (a0 - 7, ro), (a0 + 7, ro), (a0 + 11, rr)):
            gear.append((50 + r * math.cos(math.radians(a)), 50 + r * math.sin(math.radians(a))))
    g["gear"] = [("g", gear), ("s", _ngon(50, 50, 15, 16))]
    g["gauge"] = [("g", _arc_band(50, 58, 46, 35, 150, 390, 24)),
                  ("g", [(47, 60), (53, 56), (82, 26)]), ("g", _ngon(50, 58, 8, 12))]
    g["trophy"] = [("g", [(18, 6), (82, 6), (78, 34), (64, 52), (56, 56), (56, 70), (70, 78), (70, 92), (30, 92),
                          (30, 78), (44, 70), (44, 56), (36, 52), (22, 34)]),
                   ("g", [(6, 10), (18, 10), (20, 20), (12, 22), (14, 30), (23, 35), (21, 40), (8, 33)]),
                   ("g", [(94, 10), (82, 10), (80, 20), (88, 22), (86, 30), (77, 35), (79, 40), (92, 33)])]
    return g


GLYPHS = _glyphs()
# where the glyph's own 100 x 100 box goes inside each shape: [x0, y0, size] with the tag (drawn at >= 48 px, the tag's
# text centred on [50, tag_y] with a cap height of 13 units) and without it (smaller sizes, or no tag)
LAYOUT = {"shield": {"tag": [25, 10, 50], "tag_y": 72, "plain": [21, 16, 58]},
          "round": {"tag": [25, 12, 50], "tag_y": 74, "plain": [21, 21, 58]},
          "hex": {"tag": [25, 12, 50], "tag_y": 74, "plain": [21, 21, 58]},
          "diamond": {"tag": [30, 12, 40], "tag_y": 64, "plain": [27, 27, 46]},
          "square": {"tag": [25, 12, 50], "tag_y": 75, "plain": [21, 21, 58]},
          "banner": {"tag": [27, 8, 46], "tag_y": 66, "plain": [22, 12, 56]},
          "crest": {"tag": [26, 12, 48], "tag_y": 70, "plain": [22, 18, 56]},
          "burst": {"tag": [25, 12, 50], "tag_y": 74, "plain": [21, 21, 58]}}
SHAPE_IDS = tuple(SHAPES)
GLYPH_IDS = tuple(sorted(GLYPHS))

PAIR_MIN = 1.8          # colour 1 and colour 2 must differ this much in brightness (WCAG contrast ratio)


def _lum(h):
    def f(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def pair_ok(i, j):
    """Colour indexes 0..15: two different colours that stand apart (the engine refuses other pairs)."""
    if isinstance(i, bool) or isinstance(j, bool) or not isinstance(i, int) or not isinstance(j, int):
        return False
    if not (0 <= i < 16 and 0 <= j < 16) or i == j:
        return False
    a, b = sorted((_lum(PALETTE[i]), _lum(PALETTE[j])))
    return (b + 0.05) / (a + 0.05) >= PAIR_MIN


def emblem_doc():
    return {"v": 1, "palette": list(PALETTE), "palette_names": list(PALETTE_NAMES),
            "pairs": [[i, j] for i in range(16) for j in range(16) if pair_ok(i, j)],
            "shapes": {k: _pts(v) for k, v in SHAPES.items()},
            "glyphs": {k: [[role, _pts(p)] for role, p in v] for k, v in GLYPHS.items()},
            "layout": LAYOUT}


def canonical(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"))


_PAIRS = [(i, j) for i in range(16) for j in range(16) if pair_ok(i, j)]


def default_look(crew_id):
    """The emblem of a crew that never picked one: fixed by its id, so every crew has one from day 1."""
    h = int(hashlib.sha256(("emblem|" + str(crew_id)).encode()).hexdigest()[:12], 16)
    c1, c2 = _PAIRS[(h >> 7) % len(_PAIRS)]
    return {"shape": sorted(SHAPES)[h % 8], "glyph": sorted(GLYPHS)[(h >> 3) % 16], "c1": c1, "c2": c2}


def chip_text_colour(c1):
    """The [TAG] chip's text colour on background c1 (A3)."""
    try:
        return "#0B0D12" if _lum(PALETTE[int(c1)]) > 0.18 else "#F2F4F7"
    except (TypeError, ValueError, IndexError):
        return "#F2F4F7"


# ---------------------------------------------------------------- small helpers (no clock: every time is passed in)
def _epoch(ts):
    """'YYYY-MM-DD HH:MM:SS' local time -> epoch (the engine's own _epoch); 0.0 when it does not parse."""
    s = str(ts or "")
    try:
        return datetime.datetime(int(s[0:4]), int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]),
                                 int(s[17:19])).timestamp()
    except (ValueError, IndexError, OverflowError):
        return 0.0


def _ts(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def _t_of(e):
    """An entry's own clock: its epoch "t" when present, else its ts (the engine's _t_of)."""
    t = e.get("t") if isinstance(e, dict) else None
    if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0:
        return float(t)
    return _epoch(e.get("ts") if isinstance(e, dict) else "")


def _num(v, default=0):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return default
    return v if math.isfinite(v) else default


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return default


def _frac(v):
    """Decimals are exact fractions (F5): 0.5, 0.25, 1.2 and 0.1 stay exact."""
    if isinstance(v, bool):
        return Fraction(0)
    try:
        return Fraction(str(v))
    except (ValueError, ZeroDivisionError, TypeError):
        return Fraction(0)


def _rhu(x):
    """floor(x + 1/2) for a Fraction or int: the one rounding of every part (D2)."""
    x = Fraction(x)
    return (2 * x.numerator + x.denominator) // (2 * x.denominator)


def _ratio_pct(num, den):
    """(num * 100 + den // 2) // den: ratios rounded half up (D2)."""
    return (num * 100 + den // 2) // den if den > 0 else 0


def _collapse(name):
    return re.sub(r"\s+", " ", str(name or "")).strip().lower()


def _canon(x):
    try:
        return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return repr(x)


def _article(word):
    return ("an " if str(word or "x")[:1].lower() in "aeiou" else "a ") + str(word)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _date(day):
    try:
        return datetime.date.fromisoformat(str(day)[:10])
    except ValueError:
        return None


def _dage(day_a, day_b):
    """Whole local days from day_a to day_b (D2: ages are whole days)."""
    a, b = _date(day_a), _date(day_b)
    return (b - a).days if a and b else 10 ** 6


# ---------------------------------------------------------------- config: dated rows (F5), cached by content
_SET_CACHE = {}         # sha256 of the v2 block's canonical JSON -> settings (or False): never keyed by a day


def _block(c):
    cr = c.get("crews") if isinstance(c, dict) else None
    v2 = cr.get("v2") if isinstance(cr, dict) else None
    return v2 if isinstance(v2, dict) else None


def _from_t(v):
    s = str(v or "")
    if not TS_RE.match(s):
        return None
    t = _epoch(s)
    return t if t > 0 else None


def _merge(base, row):
    """A row into a deep copy of the state: known keys only, same type as the default, nested dicts key by key."""
    for k, v in row.items():
        if k not in base:
            continue
        d = base[k]
        if isinstance(d, dict):
            if isinstance(v, dict):
                _merge(d, v)
        elif isinstance(d, bool):
            if isinstance(v, bool):
                base[k] = v
        elif isinstance(d, (int, float)):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                base[k] = v
        elif isinstance(d, list):
            if isinstance(v, list):
                base[k] = copy.deepcopy(v)
        elif isinstance(d, str):
            if isinstance(v, str):
                base[k] = v
    return base


def _part_on(state, part):
    return bool(state["enabled"]) and (part == "enabled" or bool(state.get(part)))


PARTS = ("enabled", "profile", "roles", "activities", "rep", "rotation")


def _build_settings(blk, sha):
    rows = []
    raw = blk.get("changes")
    for i, r in enumerate(raw if isinstance(raw, list) else []):
        if isinstance(r, dict):
            ft = _from_t(r.get("from"))
            if ft is not None:
                rows.append((ft, i, r))
    rows.sort(key=lambda x: (x[0], x[1]))
    if not any(r.get("enabled") is True for _, _, r in rows):
        return None
    states = [copy.deepcopy(DEFAULTS_V2)]
    for _, _, r in rows:
        states.append(_merge(copy.deepcopy(states[-1]), r))
    froms = [ft for ft, _, _ in rows]
    starts, trans = {p: None for p in PARTS}, []
    for k in range(1, len(states)):
        for part in PARTS:
            was, now = _part_on(states[k - 1], part), _part_on(states[k], part)
            if now and starts[part] is None:
                starts[part] = froms[k - 1]
            if was != now:
                trans.append((froms[k - 1], PARTS.index(part), part, now))
    mods = {}
    rawm = blk.get("mod")
    for cid in sorted(rawm) if isinstance(rawm, dict) else ():
        lst = rawm[cid]
        if not (isinstance(cid, str) and ID_RE.match(cid) and isinstance(lst, list)):
            continue
        rr = []
        for i, r in enumerate(lst):
            if isinstance(r, dict):
                at_t = _from_t(r.get("at"))
                if at_t is not None:
                    rr.append((at_t, i, r))
        rr.sort(key=lambda x: (x[0], x[1]))
        if rr:
            mods[cid] = rr
    return {"sha": sha, "rows": rows, "froms": froms, "states": states, "starts": starts, "trans": trans,
            "mod": mods}


def settings(c):
    """None when no crews.v2.changes row ever had enabled true (the engine then builds no book: 6.1 output)."""
    blk = _block(c)
    if blk is None:
        return None
    sha = hashlib.sha256(_canon(blk).encode()).hexdigest()
    hit = _SET_CACHE.get(sha)
    if hit is None:
        hit = _build_settings(blk, sha) or False
        if len(_SET_CACHE) >= 16:
            _SET_CACHE.clear()
        _SET_CACHE[sha] = hit
    return hit or None


def at(s, t):
    """DEFAULTS_V2 <- every changes row with from <= t, in order. Read only: the returned dict is shared."""
    if not s:
        return copy.deepcopy(DEFAULTS_V2)
    return s["states"][bisect.bisect_right(s["froms"], float(t or 0))]


def crews2_was_on(c):
    """True when any crews.v2.changes row has enabled true (a raw read that cannot raise; the engine's own
    crews2_was_on(c) does the same without importing this module)."""
    try:
        blk = _block(c)
        rows = blk.get("changes") if blk else None
        return isinstance(rows, list) and any(isinstance(r, dict) and r.get("enabled") is True for r in rows)
    except Exception:
        return False


def config_rows(old_c, new_c):
    """--check-config lines (F2 hook 9): an edited or removed changes row, an edited or removed mod row."""
    out = []
    ob, nb = _block(old_c) or {}, _block(new_c) or {}
    oc = ob.get("changes") if isinstance(ob.get("changes"), list) else []
    nc = nb.get("changes") if isinstance(nb.get("changes"), list) else []
    for i, r in enumerate(oc):
        frm = r.get("from") if isinstance(r, dict) else "?"
        if i >= len(nc):
            out.append(f"CREWS ROW REMOVED: row {i + 1} (from {frm})")
        elif _canon(nc[i]) != _canon(r):
            out.append(f"CREWS ROW EDITED: row {i + 1} (from {frm})")
    om = ob.get("mod") if isinstance(ob.get("mod"), dict) else {}
    nm = nb.get("mod") if isinstance(nb.get("mod"), dict) else {}
    for cid in sorted(om, key=str):
        old_rows = om[cid] if isinstance(om[cid], list) else []
        new_rows = nm.get(cid) if isinstance(nm.get(cid), list) else []
        for i, r in enumerate(old_rows):
            if i >= len(new_rows):
                out.append(f"MOD ROW REMOVED: crew {cid} row {i + 1}")
            elif _canon(new_rows[i]) != _canon(r):
                out.append(f"MOD ROW EDITED: crew {cid} row {i + 1}")
    return out


# ---------------------------------------------------------------- the text filter (crews2 Appendix B)
_LOOK = str.maketrans({"а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j",
                       "ѕ": "s", "ο": "o", "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ρ": "p", "τ": "t",
                       "υ": "u", "χ": "x", "ƒ": "f", "ß": "ss"})
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_ANYWHERE = ("fuck", "hitler", "kkk", "whore")
_PREFIX = ("cunt", "nigg", "nazi", "slut", "penis", "retard")
_PREFIX_ALLOW = ("retardant", "penistone", "nazional", "nazione", "niggl")
_EXACT = ("shit", "fag", "rape", "cock", "dick", "pussy", "sieg", "heil")
_SUFFIX = ("", "s", "es", "ed", "er", "ers", "ing", "y", "ty", "head", "heads", "face", "hole", "holes", "bag", "bags")
_EXACT_SET = frozenset(r + s for r in _EXACT for s in _SUFFIX)
_LINK_RES = (re.compile(r"https?://"), re.compile(r"www\."), re.compile(r"discord(app)?\.(gg|com)"),
             re.compile(r"\b[a-z0-9-]+\.(gg|com|net|org|io|me|tv|ly|xyz|ru|de|it|fr|nl|eu|co|uk)\b"),
             re.compile(r"\bgg/\w+"))
_BAD_CATS = ("Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp")
MSG_CHARS = "that text has a hidden or special character: please type it again"
MSG_MARKS = "too many accents on one letter"
MSG_LINK = "no links: say where to find you in words"
MSG_LONG_WORD = "too long a word"
MSG_WORD = "pick other words: one of them is not allowed"
MSG_NAMES = "leave names out: this text is shown to everyone"
MSG_SHORT = "use Latin letters, digits, spaces and ' & . ! - only"


def _fold_text(text):
    """The folded copy for matching only (Appendix B step 3): NFKC, accents dropped, look-alikes mapped, lower case."""
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if unicodedata.category(ch) != "Mn")
    return s.lower().translate(_LOOK).lower()


def _bad_token(tok):
    for v in {tok, tok.translate(_LEET), re.sub(r"(.)\1+", r"\1", tok.translate(_LEET))}:
        if any(r in v for r in _ANYWHERE):
            return True
        if any(v.startswith(r) for r in _PREFIX) and not any(v.startswith(a) for a in _PREFIX_ALLOW):
            return True
        if v in _EXACT_SET:
            return True
    return False


def _words_check(folded, long_words=True):
    """Steps 4-8 on a folded copy; raises ValueError(player message)."""
    if any(rx.search(folded) for rx in _LINK_RES):
        raise ValueError(MSG_LINK)
    toks = re.findall(r"[a-z0-9@$]+", folded)
    if long_words and any(len(tk) > 32 for tk in toks):
        raise ValueError(MSG_LONG_WORD)
    if any("1488" in tk for tk in toks):
        raise ValueError(MSG_WORD)
    joined, run = [], []
    for tk in toks + [""]:
        if len(tk) == 1:
            run.append(tk)
            continue
        if len(run) >= 3:
            joined.append("".join(run))
        run = []
    if any(_bad_token(tk) for tk in toks + joined):
        raise ValueError(MSG_WORD)


def _has_name(folded, names):
    for nm in names:
        n = _collapse(_fold_text(nm))
        if len(n) >= 2 and re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", folded):
            return True
    return False


def clean_text(text, field, names=()):
    """Appendix B: refused characters, accents, lines and length, links, the word filter and (short fields, event
    texts) names of other drivers and crews. -> the text to store (lines stripped); ValueError(player message)."""
    raw = str(text if text is not None else "")
    if len(raw.encode("utf-8")) > TEXT_BYTES:
        raise ValueError(f"too long: {len(raw.encode('utf-8')):,} bytes of {TEXT_BYTES:,}")
    raw = raw.replace("\r\n", "\n")
    marks = 0
    for ch in raw:
        cat = unicodedata.category(ch)
        if (cat in _BAD_CATS and ch != "\n") or ch == "\u00ad":
            raise ValueError(MSG_CHARS)
        if cat == "Mn":
            marks += 1
            if marks > 1:
                raise ValueError(MSG_MARKS)
        else:
            marks = 0
    lines = [ln.strip() for ln in raw.split("\n")]
    s = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    cap, max_lines = FIELDS.get(field, (280, 4))
    if len(s) > cap:
        raise ValueError(f"too long: {len(s)} characters of {cap}")
    if s.count("\n") + 1 > max_lines and s:
        raise ValueError(f"too many lines: {s.count(chr(10)) + 1} of {max_lines}")
    if field in SHORT_FIELDS:
        for ch in s:
            if ch.isalpha():
                if not unicodedata.name(ch, "").startswith("LATIN "):
                    raise ValueError(MSG_SHORT)
            elif not (ch.isdigit() and ch.isascii()) and ch not in " '&.!-" and unicodedata.category(ch) != "Mn":
                raise ValueError(MSG_SHORT)
    folded = _fold_text(s)
    _words_check(folded)
    if names and _has_name(folded, names):
        raise ValueError(MSG_NAMES)
    return s


def clean_name_v2(text):
    """A crew name after roles_from: the 1.0 shape (CREW_NAME_RE, ASCII) and Appendix B steps 3-8 (fixes the 1.0
    false positives such as Peacock Racing and Dickens Drift)."""
    name = " ".join(str(text or "").split())
    if not CREW_NAME_RE.match(name):
        raise ValueError("a crew name is 3 to 24 letters, digits, spaces or ' & . ! -, starting with a letter or digit")
    try:
        _words_check(_fold_text(name))
    except ValueError as ex:
        raise ValueError("no links in a crew name" if str(ex) == MSG_LINK else "pick another crew name") from None
    return name


def clean_tag_v2(text):
    """A crew tag: the 1.0 rules (A-Z / 0-9, at most 4, the PLATE_BLOCK substring check)."""
    tag = re.sub(r"\s+", "", str(text or "")).upper()
    if not CREW_TAG_RE.match(tag):
        raise ValueError("a crew tag is up to 4 letters or digits")
    if tag and any(b in tag for b in PLATE_BLOCK if len(b) <= 4):
        raise ValueError("pick another crew tag")
    return tag


def skeleton(text):
    """A1: letters and digits, lower case, 0->o, 1 i l->l, 5->s, 2->z, 8->b, then rn->m and vv->w."""
    s = "".join(ch for ch in _fold_text(text) if ch.isalnum() and ch.isascii())
    s = s.translate(str.maketrans({"0": "o", "1": "l", "i": "l", "5": "s", "2": "z", "8": "b"}))
    return s.replace("rn", "m").replace("vv", "w")


def reserved_name(name):
    """A1 reserved words (whole words) and phrases: names that pose as the server team."""
    low = _collapse(_fold_text(name))
    words = re.findall(r"[a-z0-9]+", low)
    if any(w in RESERVED for w in words):
        return True
    flat = " ".join(words)
    return any(re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", flat) for p in RESERVED_PHRASES)


# ---------------------------------------------------------------- the engine's callbacks
class Ctx:
    """The engine's callbacks for the book (F10), built with keyword lambdas. A missing one reads as None."""

    def __init__(self, **callbacks):
        self.__dict__.update(callbacks)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return None


def _new_person():
    return {"last": None, "pref": None, "joins": [], "found": None, "founded": 0, "past": {}, "reports": [],
            "facts": dict.fromkeys(FACT_IDS, 0), "visited": set(), "built": set(),
            "x": {"hosted_held": 0, "attended_held": 0, "guest_visits": 0, "vs_played": 0, "vs_won": 0,
                  "goals_done": 0},
            "pd": {}, "pw": {}, "ph": {}}


class CrewBook:
    """Crews 2.0 state of one compute (F1/F7). Every public method returns its neutral value once failed is set."""

    def __init__(self, s, crews, people, ctx):
        self.s, self.crews, self.people = s, crews, people
        self.ctx = ctx if ctx is not None else Ctx()
        self.failed, self.error = False, ""
        self.cr2, self.who, self.evs = {}, {}, {}
        self.open_evs = {}              # challenge id -> None: upcoming and live events (insertion order)
        self.rsvp, self.ci, self.ci_day = {}, {}, {}
        self.heap, self._seq = [], 0
        self.cfgq, self._cfgi = [], 0
        self.cur_t = None
        self.on_since = None
        self.holds, self.blocked, self.blocked_tags = [], set(), set()
        self.reports, self.cotm = [], None
        self.convoys = {}               # convoy job id -> [(sid, t)]
        self._snap_day = ""
        self._changed = set()
        self._ver, self._cache = 0, {}
        q = []
        for ft, order, part, on in (s or {}).get("trans", ()):
            q.append((ft, 0, order, "part", (part, on)))
        for cid, rows in sorted(((s or {}).get("mod") or {}).items()):
            for at_t, i, row in rows:
                q.append((at_t, 1, i, "mod", (cid, row)))
        q.sort(key=lambda x: (x[0], x[1], x[2], str(x[4][0])))
        self.cfgq = [(x[0], x[3], x[4]) for x in q]

    # ------------------------------------------------ plumbing
    def fail(self, exc):
        """Records the error; every later call in this compute is a no-op (the engine's crew2 wrapper)."""
        self.failed, self.error = True, f"{type(exc).__name__}: {exc}"[:200]

    def _touch(self):
        self._ver += 1
        if self._cache:
            self._cache = {}

    def _val(self, name):
        v = getattr(self.ctx, name, None)
        return v() if callable(v) and name in ("best", "names", "crew_apps", "crew_pending", "recent", "now",
                                               "max_members", "invite_s") else v

    def _A(self, t):
        return at(self.s, t if t is not None else 0)

    def _on(self, part, t):
        if t is None:
            return False
        return _part_on(self._A(t), part)

    def _day(self, t):
        fn = getattr(self.ctx, "local_day", None)
        if callable(fn):
            return fn(t)
        return time.strftime("%Y-%m-%d", time.localtime(t))

    def _week(self, day):
        fn = getattr(self.ctx, "week_of", None)
        if callable(fn):
            return fn(day)
        d = _date(day)
        return (d - datetime.timedelta(days=d.weekday())).isoformat() if d else ""

    def _midnight_after(self, t):
        d = _date(self._day(t)) + datetime.timedelta(days=1)
        return datetime.datetime.combine(d, datetime.time()).timestamp()

    def _push(self, due, kind, payload):
        heapq.heappush(self.heap, (float(due), self._seq, kind, payload))
        self._seq += 1

    def _p(self, sid):
        w = self.who.get(sid)
        if w is None:
            w = self.who[sid] = _new_person()
        return w

    def _name(self, sid):
        p = self.people.get(sid) if isinstance(self.people, dict) else None
        return str((p or {}).get("driver") or "a driver")

    def _log(self, sid, ts, what):
        """A private crew log row (route Crew, money 0): the engine's pay() through ctx (F10)."""
        fn, p = getattr(self.ctx, "pay", None), self.people.get(sid)
        if callable(fn) and p is not None:
            fn(p, ts, what, CREW_ROUTE, 0, 0, public=False)

    def _max_members(self):
        v = _int(self._val("max_members"), 0)
        return v if v >= 2 else 8

    def _invite_s(self):
        v = _int(self._val("invite_s"), 0)
        return v if v > 0 else 48 * 3600

    def _c(self, cr):
        """The v2 record of a 1.0 crew dict: made on first sight, kept in step with the 1.0 members and owner."""
        cid = cr["id"]
        x = self.cr2.get(cid)
        if x is None:
            ft = _epoch(cr.get("founded")) or (self.cur_t or 0.0)
            x = self.cr2[cid] = {
                "id": cid, "creator": cr.get("owner"), "founded_t": ft, "ranks": {}, "joined": {}, "trial": {},
                "founder_t": ft, "look": None, "texts": {"desc": "", "rules": "", "notice": ""},
                "profile": {"specs": [], "focus": "", "langs": [], "tone": ""},
                "setup": {"titles": {}, "members_events": True, "recruiters_review": True, "trial_days": None,
                          "trial_auto": None, "prize_share": "split"},
                "review": False, "review_apps": {}, "renamed_t": None, "formerly": None, "rank_day": {},
                "transfer_t": None, "inv_day": {}, "inv_log": {}, "lim": {}, "lim_crew": {}, "last_act": ft,
                "dormant": None, "dorm_due": None, "notes": {}, "declined": {}, "left": [],
                "ev_ids": [], "joint_ids": [], "held_ev": [], "rel": [], "guests": {}, "rec_units": {},
                "visits": {}, "pt_act": {}, "chall": [], "vsres": [], "joint": [], "supply": {}, "guest_seen": {},
                "life": {"held": 0, "guests": set(), "crews": set(), "joint": 0, "vs": [0, 0, 0], "ch": 0},
                "snaps": [], "tier": 0, "peak": 0, "best_rep": 0, "best_at": "", "cotm": 0,
                "caretaker": None, "rot_due": None, "builders": set(), "hidden_name": False}
        mem = cr.get("members") or {}
        ranks = x["ranks"]
        if len(ranks) != len(mem) or any(sd not in ranks for sd in mem):
            for sd in list(ranks):
                if sd not in mem:
                    ranks.pop(sd, None)
                    x["trial"].pop(sd, None)
            for sd, at_ts in mem.items():
                if sd not in ranks:
                    ranks[sd] = 1
                    x["joined"].setdefault(sd, _epoch(at_ts) or (self.cur_t or 0.0))
        own = cr.get("owner")
        if own in ranks and ranks[own] != 5:
            for sd in ranks:
                if ranks[sd] == 5:
                    ranks[sd] = 4
            ranks[own] = 5
            x["trial"].pop(own, None)
            x["founder_t"] = self.cur_t if self.cur_t is not None else x["founder_t"]
        return x

    def _crew_of(self, sid):
        p = self.people.get(sid) if isinstance(self.people, dict) else None
        cid = (p or {}).get("crew") or ""
        cr = self.crews.get(cid)
        return cr if cr and not cr.get("closed") else None

    def _crew_at(self, sid, t):
        """The crew a driver was in at moment t (membership history), "" when crewless."""
        cr = self._crew_of(sid)
        if cr is not None:
            x = self.cr2.get(cr["id"])
            j = x["joined"].get(sid) if x else None
            if j is None or j <= t:
                return cr["id"]
        for cid, rows in self._p(sid)["past"].items():
            for j, lft in rows:
                if j <= t < lft:
                    return cid
        return ""

    def _member_at(self, cid, sid, t, grace=0.0):
        """In crew cid at moment t, or (grace > 0) a member there in the `grace` seconds before t (C5)."""
        cr = self.crews.get(cid)
        x = self.cr2.get(cid)
        if cr is not None and x is not None and sid in (cr.get("members") or {}):
            if x["joined"].get(sid, 0.0) <= t:
                return True
        for j, lft in self._p(sid)["past"].get(cid, ()):
            if j <= t and lft >= t - grace and (grace > 0 or lft > t):
                return True
        return False

    # ------------------------------------------------ rights
    def _title(self, x, r):
        if r <= 0:
            return "Trial"
        return str((x["setup"]["titles"] or {}).get(RANKS[r]) or RANK_TITLES[r])

    def _need(self, x, perm):
        need = RIGHTS.get(perm)
        if isinstance(need, tuple):
            switch = x["setup"]["recruiters_review"] if perm == "review" else x["setup"]["members_events"]
            return need[0] if switch else need[1]
        return need

    def _can_at(self, cr, sid, perm, t, to=None):
        if not isinstance(cr, dict) or sid not in (cr.get("members") or {}) or cr.get("closed"):
            return False
        if not self._on("roles", t):
            return cr.get("owner") == sid and (to is None or to != sid)
        x = self._c(cr)
        r = x["ranks"].get(sid, 1)
        need = self._need(x, perm)
        if need is None or r < need:
            return False
        if to is not None:
            if to == sid:
                return False
            if to in (cr.get("members") or {}) and x["ranks"].get(to, 1) >= r:
                return False
        ck = x["caretaker"]
        if ck and ck["sid"] == sid and t < ck["until"]:
            if perm == "access":
                return False
            if perm == "kick" and to is not None and x["joined"].get(to, 0.0) < x["joined"].get(sid, 0.0):
                return False
        return True

    def rank(self, cr, sid):
        """-1 = not a member; else 0 (Trial) .. 5 (Founder)."""
        if self.failed or not isinstance(cr, dict) or sid not in (cr.get("members") or {}):
            return -1
        return self._c(cr)["ranks"].get(sid, 1)

    def can(self, cr, sid, perm, to=None):
        """Fixed rights + the crew's two switches + the caretaker lock, judged at the current fold time. With `to`
        (kick, promote) the target must have a lower rank. Off (roles off) = the 1.0 owner check."""
        if self.failed:
            return isinstance(cr, dict) and cr.get("owner") == sid
        return self._can_at(cr, sid, perm, self.cur_t if self.cur_t is not None else 0.0, to)

    def _rights_of(self, cr, sid, t):
        return sorted(p for p in RIGHTS if self._can_at(cr, sid, p, t))

    def _right_msg(self, cr, x, perm, verb):
        need = self._need(x, perm)
        return f'only {_article(self._title(x, need))} or higher can {verb} in {cr["name"]}'

    # ------------------------------------------------ membership (called by the 1.0 code paths)
    def on_create(self, cr, sid, ts):
        if self.failed:
            return None
        t = _epoch(ts)
        x = self._c(cr)
        x.update(creator=sid, founded_t=t, founder_t=t, last_act=t)
        x["ranks"][sid] = 5
        x["joined"][sid] = t
        p = self._p(sid)
        p["found"] = t
        p["founded"] += 1
        if self._on("enabled", t):
            self._dorm_schedule(x, t)
        self._touch()
        return None

    def _trial_days(self, x, t):
        d = x["setup"]["trial_days"]
        return d if d in TRIAL_CHOICES else _int(self._A(t)["trial_days"], 3)

    def _trial_auto(self, x, t):
        v = x["setup"]["trial_auto"]
        return v if isinstance(v, bool) else bool(self._A(t)["trial_auto"])

    def on_join(self, cr, sid, ts, how=""):
        """Trial after roles_from (Member before it); the join counts for the 2-in-30-days rule."""
        if self.failed:
            return None
        t = _epoch(ts)
        x = self._c(cr)
        x["joined"][sid] = t
        x["trial"].pop(sid, None)
        x["review_apps"].pop(sid, None)
        x["notes"].pop(sid, None)
        x["ranks"][sid] = 1
        if self._on("roles", t):
            d = self._trial_days(x, t)
            if d > 0:
                x["ranks"][sid] = 0
                x["trial"][sid] = t
                self._push(t + d * DAY_S, "trial", (cr["id"], sid, t))
        self._p(sid)["joins"].append(t)
        x["last_act"] = max(x["last_act"] or t, t)
        self._touch()
        return None

    def on_leave(self, cr, sid, ts, why=""):
        """The membership history row; rank gone; the leaver's upcoming events cancelled (never announced); the
        last member's name is held 30 days for them."""
        if self.failed:
            return None
        t = _epoch(ts)
        x = self._c(cr)
        j = x["joined"].get(sid, t)
        self._p(sid)["past"].setdefault(cr["id"], []).append([j, t])
        x["left"].append((sid, j, t))
        x["ranks"].pop(sid, None)
        x["trial"].pop(sid, None)
        x["joined"].pop(sid, None)
        for ch in list(x["ev_ids"][-40:]):
            ev = self.evs.get(ch)
            if ev and ev["by"] == sid and ev["state"] == "upcoming" and ev["start"] > t:
                self._cancel(ev, t, sid, left=True)
        ck = x["caretaker"]
        if ck and sid in (ck["sid"], ck["old"]):
            x["caretaker"] = None
        if len(cr.get("members") or {}) <= 1 and sid in (cr.get("members") or {}) and self._on("enabled", t):
            self._hold(cr, x, sid, t)
        self._touch()
        return None

    def _v2_next(self, cr, x, exclude=None):
        cands = [sd for sd in (cr.get("members") or {}) if sd != exclude]
        if not cands:
            return None
        past_trial = [sd for sd in cands if x["ranks"].get(sd, 1) >= 1]
        pool = past_trial or cands
        pool.sort(key=lambda sd: (-x["ranks"].get(sd, 1), x["joined"].get(sd, 0.0), _collapse(self._name(sd)), sd))
        return pool[0]

    def _make_founder(self, cr, x, sid, t, old=None):
        cr["owner"] = sid
        if old is not None and old in x["ranks"]:
            x["ranks"][old] = 4
        for sd in x["ranks"]:
            if x["ranks"][sd] == 5 and sd != sid:
                x["ranks"][sd] = 4
        x["ranks"][sid] = 5
        x["trial"].pop(sid, None)
        x["founder_t"] = t
        x["rot_due"] = None
        if self._on("rotation", t):
            self._rot_schedule(x, t)

    def successor(self, cr, leaving_sid, t):
        """B6: the member with the highest rank, then the earliest join, then the name; only Trials left -> the
        longest-serving Trial is promoted. The caller sets cr["owner"]. None = the 1.0 rule (roles off)."""
        if self.failed:
            return None
        t = float(t)
        x = self._c(cr)
        if not self._on("roles", t):
            return None
        nxt = self._v2_next(cr, x, exclude=leaving_sid)
        if nxt is None:
            return None
        self._make_founder(cr, x, nxt, t)
        self._touch()
        return nxt

    def join_needs_review(self, cr, sid=None):
        """Review on (after roles_from): a driver who could join applies instead. With sid: also an application
        made while review was on (they stay pending after review is switched off, A6)."""
        if self.failed or not isinstance(cr, dict) or not self._on("roles", self.cur_t):
            return False
        x = self._c(cr)
        return bool(x["review"] or (sid is not None and sid in x["review_apps"]))

    def fold_rules_extra(self, e, cr):
        """crew_rules: sets the review flag; an absent key leaves it as it is (an old app never switches it off)."""
        if self.failed or not isinstance(cr, dict):
            return None
        if isinstance(e.get("review"), bool) and self._on("enabled", _t_of(e)):
            self._c(cr)["review"] = e["review"]
            self._touch()
        return None

    def name_free(self, name, tag, sid, t, own=None):
        """Ledger state only (A1): skeletons of live crews, held names, blocked names. None = free (always None
        before roles_from)."""
        if self.failed or not self._on("roles", t):
            return None
        sk, skt = skeleton(name), (skeleton(tag) if tag else "")
        for cr in self.crews.values():
            if cr.get("closed") or cr["id"] == own:
                continue
            if skeleton(cr.get("name")) == sk:
                return f'too close to {cr["name"]}'
            if skt and cr.get("tag") and skeleton(cr["tag"]) == skt:
                return f'too close to [{cr["tag"]}]'
        for h in self.holds:
            if h["until"] > t and h["sid"] != sid:
                if h["sk"] == sk:
                    return f'too close to {h["name"]}'
                if skt and h["skt"] and h["skt"] == skt:
                    return f'too close to [{h["tag"]}]'
        if sk in self.blocked or (skt and skt in self.blocked_tags):
            return "pick another crew name" if sk in self.blocked else "pick another crew tag"
        return None

    def _hold(self, cr, x, sid, t):
        if x["hidden_name"]:
            return
        days = _int(self._A(t)["name_hold_days"], 30)
        self.holds.append({"name": cr.get("name", ""), "tag": cr.get("tag", ""), "sk": skeleton(cr.get("name")),
                           "skt": skeleton(cr.get("tag")) if cr.get("tag") else "", "sid": sid,
                           "until": t + days * DAY_S, "crew": cr["id"]})
        if len(self.holds) > 500:
            self.holds = [h for h in self.holds if h["until"] > t]

    def finder_can(self, cr, sid, t, base=None):
        """The 1.0 finder value (or the engine's own `base`), with invite_only after a removal and apply for a
        review crew (A6)."""
        if self.failed or not isinstance(cr, dict):
            return base
        inv = (cr.get("invites") or {}).get(sid)
        invited = bool(inv and t - _num(inv.get("t"), 0) <= self._invite_s())
        if base is None:
            full = len(cr.get("members") or {}) >= self._max_members()
            if invited or cr.get("mode") == "open":
                base = "full" if full else "join"
            elif sid in (cr.get("kicked") or ()) or cr.get("mode") == "invite":
                base = "invite_only"
            else:
                fn = getattr(self.ctx, "crew_passes", None)
                base = "join" if (not full and callable(fn) and fn(cr, sid)) else "apply"
        if not self._on("enabled", t):
            return base
        if sid in (cr.get("kicked") or ()) and not invited:
            return "invite_only"
        if base == "join" and not invited and self._on("roles", t) and self._c(cr)["review"]:
            return "apply"
        return base

    def in_finder(self, cr, t):
        """False for a dormant or closed crew while crews 2.0 is on (A7: hidden from the finder and the ranking)."""
        if self.failed or not isinstance(cr, dict) or not self._on("enabled", t):
            return not (isinstance(cr, dict) and cr.get("closed"))
        return not cr.get("closed") and self._c(cr)["dormant"] is None

    # ------------------------------------------------ time
    def seen(self, e):
        """After every entry the fold accepted: activity (away, dormancy, Pt), check-ins, notes, invites."""
        if self.failed or not isinstance(e, dict):
            return None
        t = _t_of(e)
        typ = e.get("type")
        sid = e.get("sid")
        if typ == "race":
            sids = [q.get("sid") for q in e.get("players") or () if isinstance(q, dict) and isinstance(q.get("sid"), str)]
        else:
            sids = [sid] if isinstance(sid, str) else []
        for sd in sids:
            self._act(sd, t)
        if typ == "ch_rsvp":
            self._see_rsvp(e, t)
        elif typ == "race":
            self._see_race(e, t)
        elif typ == "rp_job":
            self._see_job(e, t)
        elif typ == "crew_join" and isinstance(sid, str):
            self._see_join(e, sid, t)
        elif typ == "crew_invite" and isinstance(sid, str):
            cr = self.crews.get(e.get("crew"))
            to = e.get("to")
            if cr and isinstance(to, str) and _num(((cr.get("invites") or {}).get(to) or {}).get("t"), -1) == t:
                self._c(cr)["inv_log"][to] = t
                day = self._day(t)
                self._c(cr)["inv_day"][day] = self._c(cr)["inv_day"].get(day, 0) + 1
        return None

    def _act(self, sid, t):
        w = self._p(sid)
        if w["last"] is None or t > w["last"]:
            w["last"] = t
        cr = self._crew_of(sid)
        if cr is None:
            return
        x = self._c(cr)
        if t > (x["last_act"] or 0):
            x["last_act"] = t
            if x["dormant"] is not None and self._on("enabled", t):
                x["dormant"] = None
                x["dorm_due"] = None
                self._dorm_schedule(x, t)
                self._touch()
        ck = x["caretaker"]
        if ck and sid == ck["old"] and t < ck["until"] and self._on("rotation", t):
            prev = ck.get("prev", 4)
            x["caretaker"] = None
            self._make_founder(cr, x, sid, t)
            if ck["sid"] in x["ranks"]:
                x["ranks"][ck["sid"]] = prev if prev < 5 else 4
            self._log(sid, _ts(t), f'you are the Founder of the crew {cr["name"]} again')
            self._touch()
        elif sid == cr.get("owner") and x["rot_due"] is not None and self._on("rotation", t):
            pass                        # the rotation item re-reads the founder's last activity when it pops

    def _see_rsvp(self, e, t):
        ch = e.get("ch")
        ev = self.evs.get(ch) if isinstance(ch, str) else None
        sid = e.get("sid")
        if ev is None or not isinstance(sid, str):
            return
        going = e.get("going") is True
        self.rsvp.setdefault(ch, {})[sid] = going
        lo = ev["start"] - _num(self._A(t)["limits"]["checkin_before_min"], 15) * 60
        cis = self.ci.setdefault(ch, {})
        old = cis.get(sid)
        if old is not None:
            self.ci_day.get((sid, self._day(old)), {}).pop(ch, None)
            cis.pop(sid, None)
        if going and lo <= t <= ev["end"]:
            cis[sid] = t
            self.ci_day.setdefault((sid, self._day(t)), {})[ch] = t
        elif not going and old is not None and not (lo <= t <= ev["end"]):
            cis[sid] = old              # a "not going" outside the window does not withdraw a standing check-in
            self.ci_day.setdefault((sid, self._day(old)), {})[ch] = old
        self._touch()

    def _see_race(self, e, t):
        fins = [q.get("sid") for q in e.get("players") or () if isinstance(q, dict) and q.get("status") == "finished"
                and isinstance(q.get("sid"), str)]
        if len(fins) < 2:
            return
        day = self._day(t)
        by_crew = {}
        for sd in fins:
            cr = self._crew_of(sd)
            if cr is not None:
                by_crew.setdefault(cr["id"], []).append(sd)
        for cid, sds in by_crew.items():
            if len(sds) >= 2:
                x = self.cr2.get(cid)
                if x is not None:
                    for sd in sds:
                        x["pt_act"][sd] = day

    def _see_job(self, e, t):
        jid = str(e.get("job_id") or "")
        parts = jid.split("-")
        if len(parts) != 4 or not parts[2][:1] == "C":
            return
        sid = e.get("sid")
        lst = self.convoys.setdefault(jid, [])
        lst.append((sid, t))
        if len(self.convoys) > 400:
            for k in list(self.convoys)[:200]:
                self.convoys.pop(k, None)
        cr = self._crew_of(sid)
        if cr is None:
            return
        mates = [sd for sd, _ in lst if sd != sid and sd in (cr.get("members") or {})]
        if mates:
            x = self._c(cr)
            day = self._day(t)
            for sd in mates + [sid]:
                x["pt_act"][sd] = day

    def _see_join(self, e, sid, t):
        cr = self.crews.get(e.get("crew"))
        apps = self._val("crew_apps") or {}
        a = apps.get(sid) if isinstance(apps, dict) else None
        if cr is None or not a or a.get("state") != "pending" or a.get("crew") != cr["id"]:
            return
        x = self._c(cr)
        note = e.get("note")
        if isinstance(note, str) and note:
            x["notes"][sid] = note[:120]
        if self._on("roles", t) and x["review"]:
            x["review_apps"][sid] = t

    def advance(self, t):
        """BEFORE every entry and at now: every due moment <= t, in order, each at its own moment. O(1) when nothing
        is due."""
        if self.failed or t is None:
            return None
        t = float(t)
        if self.cur_t is not None and t < self.cur_t:
            return None             # 2026-12-20 (6.2): the clock never runs back; nothing is due before the last moment
        self.cur_t = t
        heap, cfgq = self.heap, self.cfgq
        while True:
            hq = heap[0][0] if heap else None
            cq = cfgq[self._cfgi][0] if self._cfgi < len(cfgq) else None
            if cq is not None and cq <= t and (hq is None or cq <= hq):
                item = cfgq[self._cfgi]
                self._cfgi += 1
                self._do_cfg(item)
            elif hq is not None and hq <= t:
                self._do_due(heapq.heappop(heap))
            else:
                break
        self.cur_t = t
        return None

    def _do_cfg(self, item):
        t, kind, payload = item
        self.cur_t = t
        if kind == "part":
            part, on = payload
            if part == "enabled":
                self.on_since = t if on else None
                if on:
                    for cr in self.crews.values():
                        if not cr.get("closed"):
                            x = self._c(cr)
                            x["dormant"], x["dorm_due"] = None, None
                            self._dorm_schedule(x, t)
            elif part == "rep" and on:
                self._push(self._midnight_after(t), "day", None)
            elif part == "rotation" and on:
                for cr in self.crews.values():
                    if not cr.get("closed"):
                        x = self._c(cr)
                        x["rot_due"] = None
                        self._rot_schedule(x, t)
        elif kind == "mod":
            self._do_mod(t, *payload)
        self._touch()

    def _do_due(self, item):
        due, _, kind, payload = item
        self.cur_t = due
        if kind == "trial":
            self._do_trial(due, *payload)
        elif kind == "start":
            self._do_start(payload, due)
        elif kind == "dorm":
            self._do_dorm(due, payload)
        elif kind == "day":
            self._do_day(due)
        elif kind == "rot":
            self._do_rot(due, payload)

    def _trial_due(self, x, sid):
        t0 = x["trial"].get(sid)
        if t0 is None:
            return None
        return t0 + self._trial_days(x, self.cur_t if self.cur_t is not None else t0) * DAY_S

    def _do_trial(self, due, cid, sid, t0):
        cr = self.crews.get(cid)
        x = self.cr2.get(cid)
        if not cr or cr.get("closed") or x is None or x["trial"].get(sid) != t0 or x["ranks"].get(sid) != 0:
            return
        if not self._on("roles", due) or not self._trial_auto(x, due):
            return
        real = t0 + self._trial_days(x, due) * DAY_S
        if real > due + 0.5:
            self._push(real, "trial", (cid, sid, t0))
            return
        x["ranks"][sid] = 1
        x["trial"].pop(sid, None)
        self._log(sid, _ts(due), f'your Trial is over: you are a Member of the crew {cr["name"]} now')
        self._touch()

    # ------------------------------------------------ dormancy and close (A7)
    def _dorm_base(self, x):
        b = x["last_act"] or x["founded_t"] or 0.0
        return max(b, self.on_since) if self.on_since is not None else b

    def _dorm_moments(self, x, t):
        A = self._A(t)
        b = self._dorm_base(x)
        d = _num(A["dormant_days"], 30)
        close = _num(A["close_dormant_days"], 90)
        notice = _num(A["close_notice_days"], 14)
        return b + d * DAY_S, b + (close - notice) * DAY_S, b + close * DAY_S

    def _dorm_schedule(self, x, t):
        d30, dn, dc = self._dorm_moments(x, t)
        nxt = d30 if x["dormant"] is None else (dn if t < dn else dc)
        if x["dorm_due"] is not None and x["dorm_due"] <= nxt:
            return
        x["dorm_due"] = nxt
        self._push(nxt, "dorm", x["id"])

    def _do_dorm(self, due, cid):
        x, cr = self.cr2.get(cid), self.crews.get(cid)
        if x is None or cr is None or cr.get("closed") or x["dorm_due"] != due:
            return
        x["dorm_due"] = None
        if not self._on("enabled", due):
            return                      # seeded again when crews 2.0 is switched on again
        d30, dn, dc = self._dorm_moments(x, due)
        if due >= dc - 0.5 and x["dormant"] is not None:
            self._close(cr, x, dc, "dormant")
            return
        if due >= d30 - 0.5 and x["dormant"] is None:
            x["dormant"] = d30
        self._touch()
        self._dorm_schedule(x, due)

    def _close(self, cr, x, t, why):
        """Every member becomes crewless with a note; the history stays; the name is held 30 days for the last
        Founder (blocked after a moderation close). A close never removes money."""
        ts = _ts(t)
        text = {"dormant": f'the crew {cr["name"]} closed: nobody in it played for 90 days',
                "moderation": f'the crew {cr["name"]} was closed by the server team'}.get(why, f'the crew {cr["name"]} closed')
        last = cr.get("owner")
        for sd in list(cr.get("members") or {}):
            j = x["joined"].get(sd, t)
            self._p(sd)["past"].setdefault(cr["id"], []).append([j, t])
            x["left"].append((sd, j, t))
            cr["members"].pop(sd, None)
            p = self.people.get(sd)
            if p is not None:
                p["crew"] = ""
            self._log(sd, ts, text)
        x["ranks"].clear()
        x["trial"].clear()
        x["joined"].clear()
        cr["closed"] = ts[:19]
        inv = cr.get("invites")
        if isinstance(inv, dict):
            inv.clear()
        apps, pend = self._val("crew_apps"), self._val("crew_pending")
        if isinstance(apps, dict):
            for sd in sorted(apps):
                a = apps[sd]
                if isinstance(a, dict) and a.get("state") == "pending" and a.get("crew") == cr["id"]:
                    a.update(state="closed", ended=ts[:19])
                    if pend is not None:
                        pend.discard(sd)
        for ch in list(x["ev_ids"][-40:]):
            ev = self.evs.get(ch)
            if ev and ev["state"] == "upcoming" and ev["start"] > t:
                self._cancel(ev, t, ev["by"], left=True)
        x["closed_how"] = why
        if why == "moderation":
            self._block_name(cr, x)
        elif last:
            self._hold(cr, x, last, t)
        self._touch()

    def _block_name(self, cr, x):
        if cr.get("name"):
            self.blocked.add(skeleton(cr["name"]))
        if cr.get("tag"):
            self.blocked_tags.add(skeleton(cr["tag"]))
        self.holds = [h for h in self.holds if h["crew"] != cr["id"]]

    # ------------------------------------------------ moderation rows (A4)
    def _mod_row(self, cid, t):
        rows = ((self.s or {}).get("mod") or {}).get(cid) or ()
        cur = None
        for at_t, _, row in rows:
            if at_t <= t:
                cur = row
            else:
                break
        return cur

    def _hidden(self, cid, what, t):
        row = self._mod_row(cid, t)
        hide = row.get("hide") if isinstance(row, dict) else None
        return isinstance(hide, list) and what in hide

    def _event_hidden(self, ev, t):
        if not ev["crew"]:
            return False
        if self._hidden(ev["crew"], "events", t):
            return True
        row = self._mod_row(ev["crew"], t)
        ids = row.get("event") if isinstance(row, dict) else None
        return isinstance(ids, list) and ev["id"] in ids

    def _do_mod(self, t, cid, row):
        cr = self.crews.get(cid)
        if cr is None or cr.get("closed"):
            return
        x = self._c(cr)
        hide = row.get("hide") if isinstance(row.get("hide"), list) else []
        if "name" in hide and not x["hidden_name"]:
            self._block_name(cr, x)
            x["hidden_name"] = True
            x["formerly"] = None
            cr["name"] = f'Crew {cid}'
            cr["tag"] = ""
            for sd in sorted(cr.get("members") or {}):
                self._log(sd, _ts(t), "the server team removed your crew's name: the Founder can pick a new one now")
        if row.get("close") is True:
            self._close(cr, x, t, "moderation")
            return
        fname = row.get("founder")
        if isinstance(fname, str) and fname:
            want = _collapse(fname)
            hits = [sd for sd in (cr.get("members") or {}) if _collapse(self._name(sd)) == want]
            if len(hits) == 1 and hits[0] != cr.get("owner"):
                old = cr.get("owner")
                self._make_founder(cr, x, hits[0], t, old=old)
                x["caretaker"] = None
                self._log(hits[0], _ts(t), f'the server team made you the Founder of the crew {cr["name"]}')
                if old:
                    self._log(old, _ts(t), f'the server team handed the crew {cr["name"]} to {self._name(hits[0])}: you are a Leader')

    # ------------------------------------------------ founder rotation (built, off in 6.2: B6)
    def _rot_base(self, cr):
        own = cr.get("owner")
        last = self._p(own)["last"] if own else None
        start = (self.s or {}).get("starts", {}).get("rotation") or 0.0
        return max(last or 0.0, start, self.cr2[cr["id"]]["founder_t"] or 0.0)

    def _rot_schedule(self, x, t):
        cr = self.crews.get(x["id"])
        if cr is None or cr.get("closed") or not cr.get("owner"):
            return
        due = self._rot_base(cr) + _num(self._A(t)["founder_away_days"], 21) * DAY_S
        if x["rot_due"] is not None and x["rot_due"] <= due:
            return
        x["rot_due"] = due
        self._push(due, "rot", x["id"])

    def _rot_candidate(self, cr, x, t):
        A = self._A(t)
        cand_s, act_s = _num(A["candidate_days"], 30) * DAY_S, _num(A["active_days"], 14) * DAY_S
        own = cr.get("owner")
        pool = []
        for sd in cr.get("members") or {}:
            r = x["ranks"].get(sd, 1)
            last = self._p(sd)["last"]
            if sd == own or r < 1 or t - x["joined"].get(sd, t) < cand_s or last is None or t - last > act_s:
                continue
            pool.append((0 if r >= 3 else 1, -r, x["joined"].get(sd, 0.0), sd))
        return sorted(pool)[0][3] if pool else None

    def _do_rot(self, due, cid):
        x, cr = self.cr2.get(cid), self.crews.get(cid)
        if x is None or cr is None or cr.get("closed") or x["rot_due"] != due:
            return
        x["rot_due"] = None
        if not self._on("rotation", due):
            return
        real = self._rot_base(cr) + _num(self._A(due)["founder_away_days"], 21) * DAY_S
        if real > due + 0.5:
            self._rot_schedule(x, due)
            return
        cand = self._rot_candidate(cr, x, due)
        if cand is None:
            return                      # nothing changes: the crew goes dormant as written
        old = cr.get("owner")
        prev = x["ranks"].get(cand, 1)
        self._make_founder(cr, x, cand, due, old=old)
        x["caretaker"] = {"sid": cand, "old": old, "until": due + _num(self._A(due)["caretaker_days"], 14) * DAY_S,
                          "prev": prev}
        self._log(cand, _ts(due), f'you take over the crew {cr["name"]} as caretaker Founder')
        if old:
            self._log(old, _ts(due), f'you were away for 21 days: {self._name(cand)} looks after the crew {cr["name"]}. '
                                     'Play within 14 days to get it back')
        self._touch()

    # ------------------------------------------------ daily Rep snapshot and Crew of the Month (D6, D7)
    def _do_day(self, due):
        if not self._on("rep", due):
            return                      # seeded again when rep is switched on again
        day = self._day(due)
        if day == self._snap_day:
            return                      # a second chain after rep went off and on again
        self._snap_day = day
        R = self._A(due)["rep_rules"]
        tiers = [_int(v) for v in R["tiers"]][:5]
        slack = _int(R["tier_slack"], 10)
        live = sorted((cr for cr in self.crews.values() if not cr.get("closed")), key=lambda cr: cr["id"])
        for cr in live:
            x = self._c(cr)
            rep = self._rep_parts(cr, x, due)
            x["snaps"].append((day, rep["rep"]))
            if len(x["snaps"]) > 60:
                del x["snaps"][:-60]
            tier = min(x["tier"], len(tiers))   # 2026-12-20 (6.2) review: a later row with fewer tiers never fails the book
            while tier < len(tiers) and rep["rep"] >= tiers[tier]:
                tier += 1
            while tier > 0 and rep["rep"] <= tiers[tier - 1] - slack:
                tier -= 1
            x["tier"] = tier
            x["peak"] = max(x["peak"], tier)
            if rep["rep"] > x["best_rep"]:
                x["best_rep"], x["best_at"] = rep["rep"], day
            if tier >= 2:
                self._builder(cr, x, due)
        if day.endswith("-01"):
            prev = (_date(day) - datetime.timedelta(days=1)).isoformat()[:7]
            ranked = [cr for cr in live if self._state(cr, self._c(cr)) == "active"]
            if len(ranked) >= _int(R["cotm_min_crews"], 3):
                top = sorted(ranked, key=lambda cr: self.order_key(cr, due))[0]
                rep = self._rep_parts(top, self._c(top), due)["rep"]
                self.cotm = {"month": prev, "id": top["id"], "name": top["name"], "tag": top.get("tag", ""), "rep": rep}
                self._c(top)["cotm"] += 1
            else:
                self.cotm = None
        self._touch()
        self._push(self._midnight_after(due + 1), "day", None)

    def _builder(self, cr, x, t):
        """crew_builder (E10): the crew reached Respected while you were its creator (and still in it), or its
        Founder for 30 days or more."""
        who = []
        if x["creator"] in (cr.get("members") or {}):
            who.append(x["creator"])
        own = cr.get("owner")
        if own and t - (x["founder_t"] or t) >= 30 * DAY_S:
            who.append(own)
        for sd in sorted(set(who)):
            if sd not in x["builders"]:
                x["builders"].add(sd)
                self._fact(sd, "crew_builder")

    # ------------------------------------------------ badge facts (K50)
    def _fact(self, sid, key, n=1):
        if not isinstance(sid, str) or not sid:
            return
        self._p(sid)["facts"][key] += n
        self._changed.add(sid)

    def drain_changed(self):
        """The sorted sids whose badge counts in person_facts changed since the last call (K50)."""
        if self.failed:
            return []
        out = sorted(self._changed)
        self._changed.clear()
        return out

    def person_facts(self, sid):
        """The 6 E10 badge counts under their metric ids (from their part's start), plus the D8 personal facts."""
        if self.failed:
            return dict.fromkeys(FACT_IDS, 0)
        w = self.who.get(sid) or _new_person()
        out = dict(w["facts"])
        out.update(w["x"])
        out["crews_visited"] = len(w["visited"])
        out["founded"] = w["founded"]
        cr = self._crew_of(sid)
        t = self.cur_t or 0.0
        if cr is not None:
            x = self._c(cr)
            j = x["joined"].get(sid, t)
            out.update(crew=cr["id"], tag=cr.get("tag", ""), rank=x["ranks"].get(sid, 1), tier=x["tier"],
                       days_in_crew=max(0, _dage(self._day(j), self._day(t))))
        else:
            out.update(crew="", tag="", rank=-1, tier=0, days_in_crew=0)
        return out

    def established(self, sid, day, t):
        """The one established rule (K3): ctx.established(sid, day, t) = EstDays' drive level, t = the moment being
        decided (REVIEW_62 #32). False while the engine passes no helper."""
        if self.failed:
            return False
        fn = getattr(self.ctx, "established", None)
        return bool(fn(sid, day, t)) if callable(fn) else False

    # ------------------------------------------------ Challenges 2.0, crew category (C0)
    def scope_of(self, sid, t):
        """{"crew", "rank", "can", "tag", "c1", "c2"} of the driver's crew at t, or None."""
        if self.failed or not self._on("enabled", t):
            return None
        cr = self._crew_of(sid)
        if cr is None:
            return None
        x = self._c(cr)
        look = self._look(cr, x, t)
        return {"crew": cr["id"], "rank": x["ranks"].get(sid, 1), "can": self._rights_of(cr, sid, t),
                "tag": cr.get("tag", ""), "c1": look["c1"], "c2": look["c2"]}

    def record_target(self, crew_id, route, t):
        """{"ms", "sid"}: the crew's fastest best on the route at t (never the creator's own best alone), or None."""
        if self.failed:
            return None
        cr = self.crews.get(crew_id)
        best = self._val("best") or {}
        board = best.get(route) if isinstance(best, dict) else None
        if not cr or not isinstance(board, dict):
            return None
        cands = sorted((ms, sd) for sd, ms in board.items()
                       if sd in (cr.get("members") or {}) and isinstance(ms, int) and not isinstance(ms, bool) and ms > 0)
        return {"ms": cands[0][0], "sid": cands[0][1]} if cands else None

    def guest_status(self, crew_id, sid, start_t):
        """"member" for the host crew's members at the start and for its members of the 14 days before it (C5),
        else "guest"."""
        if self.failed or not crew_id:
            return "guest"
        return "member" if self._member_at(crew_id, sid, float(start_t), grace=14 * DAY_S) else "guest"

    def _row_pts(self, row, fmt):
        terms = row.get("terms") if isinstance(row.get("terms"), dict) else {}
        pts = []
        if fmt == "cruise":
            for w in (terms.get("wps") or row.get("wps") or [])[:8]:
                if isinstance(w, (list, tuple)) and len(w) >= 2 and all(isinstance(v, (int, float)) for v in w[:2]):
                    pts.append((float(w[0]), float(w[1])))
        elif fmt in ("meet", "drift"):
            xv = terms.get("x", row.get("x"))
            zv = terms.get("z", row.get("z"))
            if isinstance(xv, (int, float)) and isinstance(zv, (int, float)) and not isinstance(xv, bool):
                pts.append((float(xv), float(zv)))
        return pts

    @staticmethod
    def _scope(v):
        v = str(v or "open")
        return "open" if v == "all" else (v if v in ("crew", "open", "crews") else "open")

    def _row_times(self, row):
        def tv(v):
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
            return _epoch(v) if isinstance(v, str) else 0.0
        return tv(row.get("from")), tv(row.get("to"))

    def _counts_for_caps(self, ev):
        c = ev.get("cancel")
        return not (c and (c.get("free") or c.get("left")))

    def can_create(self, sid, row, t, live):
        """None = ok, else the player message. live=True (check_action) adds the place and text rules (C3); the fold
        (live=False) re-checks rights, caps, scope and the 400 m rule from fold state."""
        if self.failed or not self._on("activities", t):
            return "crew activities are not open yet"
        if not isinstance(row, dict):
            return "pick an activity type"
        A = self._A(t)
        L = A["limits"]
        fmt = str(row.get("fmt") or "")
        if fmt not in FORMATS:
            return "pick an activity type"
        host = row.get("crew") if isinstance(row.get("crew"), str) else ""
        scope = self._scope(row.get("scope"))
        start, end = self._row_times(row)
        x, cr = None, None
        if not host:
            if fmt not in ("meet", "drift", "cruise", "race", "record"):
                return "only a crew can create this"
            fn = getattr(self.ctx, "can_host", None)
            if not (callable(fn) and fn(sid, fmt)):
                return "hosting without a crew opens later: join or found a crew to host"
            if scope != "open":
                return "an event without a crew is open to everyone"
        else:
            cr = self.crews.get(host)
            if not cr or cr.get("closed") or sid not in (cr.get("members") or {}):
                return "you are not in that crew"
            x = self._c(cr)
            perm, verb = {"goal": ("goals", "set goals"), "vs": ("versus", "challenge other crews")}.get(
                fmt, ("events", "create events"))
            if not self._can_at(cr, sid, perm, t):
                return self._right_msg(cr, x, perm, verb)
            if fmt in ("counter", "goal") and scope != "crew":
                return "goals and crew challenges are for your own crew"
            if fmt == "record" and scope == "crews":
                return "a record is for your crew or for everyone"
            if scope in ("open", "crews") and fmt != "vs":
                if sum(1 for r in x["ranks"].values() if r >= 1) < 2:
                    return f'{"an open" if scope == "open" else "a joint"} event needs 2 members past Trial'
            named = [c for c in (row.get("crews") or []) if isinstance(c, str)]
            if fmt == "vs":
                other = row.get("vs") if isinstance(row.get("vs"), str) else (named[0] if named else "")
                ocr = self.crews.get(other)
                if not ocr or ocr.get("closed") or other == host:
                    return "pick another crew to challenge"
                open_vs = [ev for ev in self._open_evs() if ev["fmt"] == "vs" and host in (ev["crew"], ev["vs"])]
                if len(open_vs) >= _int(L["versus_open"], 1):
                    return "your crew has a match open already"
                gap = _num(L["versus_pair_days"], 7) * DAY_S
                for ch in reversed(x["ev_ids"][-60:]):
                    ev = self.evs.get(ch)
                    if (ev and ev["fmt"] == "vs" and other in (ev["crew"], ev["vs"]) and self._counts_for_caps(ev)
                            and abs(ev["start"] - start) < gap and ev["state"] != "cancelled"):
                        return f'one match against {ocr["name"]} a week'
            elif scope == "crews":
                if not named or len(named) > 3 or len(set(named)) != len(named) or host in named:
                    return "pick 1 to 3 other crews"
                if any(not self.crews.get(c) or self.crews[c].get("closed") for c in named):
                    return "one of those crews no longer exists"
            if fmt == "goal":
                if sum(1 for ev in self._open_evs() if ev["fmt"] == "goal" and ev["crew"] == host) >= _int(L["goals_open"], 2):
                    return f'{_int(L["goals_open"], 2)} goals are open already'
        # caps (C4): per actor and per crew; Founder and Leaders have only the crew total
        msg = self._caps_msg(sid, host, x, fmt, start, t, L)
        if msg:
            return msg
        pts = self._row_pts(row, fmt)
        if live:
            fn = getattr(self.ctx, "counted", None)
            for pt in pts:
                if callable(fn) and not fn(pt[0], pt[1]):
                    return "pick a place on a road"
                for z in L["no_event_zones"] if isinstance(L["no_event_zones"], list) else ():
                    if (isinstance(z, (list, tuple)) and len(z) >= 3 and all(isinstance(v, (int, float)) for v in z[:3])
                            and _dist(pt, (z[0], z[1])) <= z[2]):
                        return "this place is inside a no-event zone"
        apart = _num(L["apart_m"], 400)
        for ev in self._open_evs():
            if not ev["pts"] or not pts or ev["end"] <= start or ev["start"] >= end:
                continue
            if any(_dist(a, b) < apart for a in pts for b in ev["pts"]):
                return f"another event is within {int(apart)} m at that time"     # 2026-12-20 (6.2): the configured distance
        if live:
            names = self._names_for(sid, host)
            try:
                title = clean_text(row.get("title") or "", "title", names)
                if len(title) < 3:
                    return "a title is 3 to 40 characters"
                clean_text(row.get("desc") or "", "event_desc", names)
                clean_text(row.get("theme") or "", "theme", names)
            except ValueError as ex:
                return str(ex)
        return None

    def _open_evs(self):
        out = []
        for ch in list(self.open_evs):
            ev = self.evs.get(ch)
            if ev is None or ev["state"] != "upcoming":
                self.open_evs.pop(ch, None)
            else:
                out.append(ev)
        return out

    def _caps_msg(self, sid, host, x, fmt, start, t, L):
        day, wk = self._day(start), self._week(self._day(start))
        mine = []
        crew_evs = []
        if host and x is not None:
            for ch in x["ev_ids"][-200:]:
                ev = self.evs.get(ch)
                if ev and self._counts_for_caps(ev):
                    crew_evs.append(ev)
        else:
            crew_evs = [ev for ev in self.evs.values() if ev["by"] == sid and not ev["crew"] and self._counts_for_caps(ev)]
        mine = [ev for ev in crew_evs if ev["by"] == sid]
        lead = x is not None and x["ranks"].get(sid, 1) >= 4
        f = _int(L["crew_factor"], 2)

        def up(evs):
            return sum(1 for ev in evs if ev["state"] == "upcoming" and ev["start"] > t)

        def on_day(evs):
            return sum(1 for ev in evs if self._day(ev["start"]) == day)

        def in_week(evs):
            return sum(1 for ev in evs if self._week(self._day(ev["start"])) == wk)
        ua, da, wa = _int(L["upcoming_actor"], 3), _int(L["starts_actor_day"], 2), _int(L["starts_actor_week"], 5)
        if up(crew_evs) >= ua * f or (not lead and up(mine) >= ua):
            return f'{"your crew has" if up(crew_evs) >= ua * f else "you have"} {ua * f if up(crew_evs) >= ua * f else ua} upcoming events already'
        if on_day(crew_evs) >= da * f or (not lead and on_day(mine) >= da):
            return "too many events start that day already"
        if in_week(crew_evs) >= wa * f or (not lead and in_week(mine) >= wa):
            return "too many events start that week already"
        slot = _num(L["slot_days"], 7) * DAY_S
        if host and start - t < slot:
            for ev in crew_evs:
                if ev["fmt"] == fmt and ev["state"] == "upcoming" and ev["start"] > t and ev["start"] - t < slot:
                    return f'your crew has {_article(FMT_NAMES[fmt].lower())} in the next 7 days already'
        return None

    def _names_for(self, sid, own_cid):
        """Names a text that travels beyond the crew page may not carry: other career drivers (4+ characters) and
        other crews' names and tags (A4)."""
        out = []
        for sd, p in (self.people or {}).items():
            if sd != sid and isinstance(p, dict) and p.get("name_ts", True):
                nm = _collapse(p.get("driver"))
                if len(nm) >= 4:
                    out.append(nm)
        for cr in self.crews.values():
            if cr["id"] != own_cid and not cr.get("closed"):
                out.append(cr.get("name", ""))
                if len(cr.get("tag") or "") >= 2:
                    out.append(cr["tag"])
        return sorted(set(out))

    def _new_ev(self, row, t):
        ch = row.get("id")
        if not isinstance(ch, str) or not ch:
            return None
        fmt = str(row.get("fmt") or "")
        if fmt not in FORMATS:
            return None
        host = row.get("crew") if isinstance(row.get("crew"), str) and row.get("crew") in self.crews else ""
        by = row.get("by")
        if not isinstance(by, str) or by == host or ID_RE.match(by or ""):
            by = row.get("sid") if isinstance(row.get("sid"), str) else (by if isinstance(by, str) else "")
        start, end = self._row_times(row)
        terms = row.get("terms") if isinstance(row.get("terms"), dict) else {}
        named = sorted(c for c in (row.get("crews") or []) if isinstance(c, str))
        vs = row.get("vs") if isinstance(row.get("vs"), str) else ""
        if fmt == "vs" and not vs and named:
            vs = named[0]
        ev = {"id": ch, "fmt": fmt, "crew": host, "by": by, "scope": self._scope(row.get("scope")), "crews": named,
              "vs": vs, "start": start, "end": max(end, start), "title": str(row.get("title") or "")[:40],
              "terms": dict(terms), "created": float(t), "state": "upcoming", "outcome": None,
              "accepted": [], "declined": [], "rosters": {}, "snap": None, "cancel": None, "decided": None,
              "att": 0, "guests": 0, "ncrews": 0, "members_att": [], "guests_att": [], "pay": 0,
              "pts": self._row_pts(row, fmt)}
        self.evs[ch] = ev
        self._update_ev(ev, row)
        if host:
            self._c(self.crews[host])["ev_ids"].append(ch)
        for cid in named:
            if cid in self.crews and cid != host:
                self._c(self.crews[cid])["joint_ids"].append(ch)
        self.open_evs[ch] = None
        if start > 0:
            self._push(start, "start", ch)
        self._touch()
        return ev

    def _update_ev(self, ev, row):
        acc = row.get("accepted", row.get("acc"))
        if isinstance(acc, list):
            ev["accepted"] = sorted(c for c in acc if isinstance(c, str))
        dec = row.get("declined", row.get("dec"))
        if isinstance(dec, list):
            ev["declined"] = sorted(c for c in dec if isinstance(c, str))
        ros = row.get("rosters")
        if isinstance(ros, dict):
            ev["rosters"] = {k: sorted(s for s in v if isinstance(s, str)) for k, v in ros.items()
                             if isinstance(k, str) and isinstance(v, list)}

    def on_challenge(self, row, t):
        """Created / cancelled / accepted / declined / roster (C2 calls it at each): caps, history, cancels (C8)."""
        if self.failed or not isinstance(row, dict):
            return None
        ch = row.get("id")
        ev = self.evs.get(ch) if isinstance(ch, str) else None
        what = row.get("ev")
        cancelled = what == "cancel" or row.get("state") == "cancelled"
        if ev is None:
            if cancelled:
                return None
            self._new_ev(row, t)
            return None
        self._update_ev(ev, row)
        if cancelled and ev["state"] == "upcoming":
            by = row.get("cancel_by") if isinstance(row.get("cancel_by"), str) else ev["by"]
            self._cancel(ev, float(t), by)
        self._touch()
        return None

    def _cancel(self, ev, t, by, left=False):
        if ev["state"] != "upcoming" or t >= ev["start"]:
            return
        A = self._A(t)
        free = False
        if not left and by and by != ev["by"] and ev["crew"]:
            cr = self.crews.get(ev["crew"])
            x = self._c(cr) if cr else None
            if x is not None and x["ranks"].get(by, -1) > x["ranks"].get(ev["by"], -1):
                free = True
        late = (ev["start"] - t) < _num(A["limits"]["announce_min"], 60) * 60
        counted_late = False
        if late and not free and not left and ev["crew"] and ev["fmt"] in PRESENCE + ("race",):
            x = self.cr2.get(ev["crew"])
            wk = self._week(self._day(ev["start"]))
            if x is not None and not any(k == "late" and b == ev["by"] and self._week(d) == wk for d, k, b in x["rel"]):
                x["rel"].append((self._day(ev["start"]), "late", ev["by"]))
                counted_late = True
        ev["state"], ev["outcome"] = "cancelled", "cancelled"
        ev["cancel"] = {"t": t, "by": by, "late": late, "free": free, "left": left}
        self.open_evs.pop(ev["id"], None)
        if counted_late:
            fn = getattr(self.ctx, "event_done", None)
            if callable(fn):
                fn({"id": ev["id"], "kind": ev["fmt"], "scope": ev["scope"], "organizer": ev["by"],
                    "crew": ev["crew"], "attendees": [], "guests": [], "held": False, "t": t})
        self._touch()

    def _do_start(self, ch, t):
        """The snapshot at the start (C5): members with ranks, the accepting crews, the rosters and prize_share."""
        ev = self.evs.get(ch)
        if ev is None or ev["state"] != "upcoming" or ev["snap"] is not None:
            return
        snap = {"t": t, "members": {}, "accepted": list(ev["accepted"]),
                "rosters": {k: list(v) for k, v in ev["rosters"].items()}, "share": "split"}
        cr = self.crews.get(ev["crew"])
        if cr and not cr.get("closed"):
            x = self._c(cr)
            snap["members"] = dict(x["ranks"])
            snap["share"] = x["setup"]["prize_share"]
        ev["snap"] = snap
        self._touch()

    def prize_share(self, crew_id, t=None):
        """2026-12-20 (review): a crew's own prize_share ("split" or "top") as set now; evo_challenges asks it at a
        versus start (_row_start), so the setting is fixed from then on. Unknown or closed crew: "split"."""
        cr = self.crews.get(crew_id)
        if not isinstance(cr, dict) or cr.get("closed"):
            return "split"
        ps = (self._c(cr).get("setup") or {}).get("prize_share")
        return ps if ps in ("split", "top") else "split"

    def share_of(self, ch):
        """prize_share of the host crew from the start snapshot ("split" or "top"), for the versus stake split."""
        ev = self.evs.get(ch)
        return ((ev or {}).get("snap") or {}).get("share", "split")

    def _checkin_of(self, ev, sid, f):
        if isinstance(f, dict) and "checkin" in f:
            v = f.get("checkin")
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
            if isinstance(v, str) and v:
                return _epoch(v) or None
            return None
        return self.ci.get(ev["id"], {}).get(sid)

    def _first_two(self, sid, ev, ci, lim):
        mine = dict(self.ci_day.get((sid, self._day(ci)), {}))
        mine[ev["id"]] = ci
        order = sorted(mine.items(), key=lambda kv: (kv[1], kv[0]))
        return ev["id"] in [k for k, _ in order[:lim]]

    def on_result(self, row, t, att=None):
        """Called by C2 once per crew row at end + 600 s: held or not held (C5b), Rep inputs, history, badge facts
        and the pay orders [(sid, money, what)] sorted by (sid, what) (C6)."""
        if self.failed or not isinstance(row, dict):
            return []
        ch = row.get("id")
        ev = self.evs.get(ch) if isinstance(ch, str) else None
        if ev is None:
            ev = self._new_ev(row, row.get("created_t") or t)
        if ev is None or ev["decided"] is not None or ev["state"] == "cancelled":
            return []
        self._update_ev(ev, row)
        t = float(t)
        if ev["snap"] is None:
            self._do_start(ev["id"], ev["start"])
        ev["decided"] = t
        self.open_evs.pop(ev["id"], None)
        fmt = ev["fmt"]
        if not self._on("activities", t):
            ev["outcome"] = "failed" if fmt in ("record", "counter", "goal") else ("lapsed" if fmt == "vs" else "not_held")
            ev["state"] = ev["outcome"]
            self._touch()
            return []
        att = att if isinstance(att, dict) else (row.get("att") if isinstance(row.get("att"), dict) else {})
        res = row.get("result") if isinstance(row.get("result"), dict) else {}
        if fmt in PRESENCE or fmt == "race":
            orders = self._decide_presence(ev, att, res, t, row.get("money_on") is not False)    # review crews #4
        elif fmt == "vs":
            orders = self._decide_vs(ev, row, res, t)
        else:
            orders = self._decide_challenge(ev, row, att, res, t)
        ev["state"] = ev["outcome"]
        self._touch()
        return sorted(orders, key=lambda o: (o[0], o[2]))

    def outcome(self, ch):
        """The crew row's state for C2: held / not_held / done / failed / won / lost / draw / walkover / lapsed /
        cancelled; None while undecided or unknown."""
        if self.failed:
            return None
        ev = self.evs.get(ch)
        return ev["outcome"] if ev else None

    def _decide_presence(self, ev, att, res, t, money_on=True):
        A = self._A(t)
        L, P, R = A["limits"], A["pay"], A["rep_rules"]
        host = ev["crew"]
        x = self.cr2.get(host) if host else None
        start, end = ev["start"], ev["end"]
        day = self._day(start)
        lo = start - _num(L["checkin_before_min"], 15) * 60
        snap = ev["snap"] or {}
        accepted = set(snap.get("accepted") or ev["accepted"])
        attendees = []
        if ev["fmt"] == "race":
            fins = res.get("by") if isinstance(res.get("by"), list) else \
                [sd for sd in sorted(att) if isinstance(att[sd], dict) and att[sd].get("attended")]
            seen_f = set()
            for i, sd in enumerate(fins):
                if isinstance(sd, str) and sd not in seen_f:
                    seen_f.add(sd)
                    attendees.append((sd, start + i * 1e-3))
        else:
            for sd in sorted(att):
                f = att[sd]
                if not isinstance(sd, str) or not isinstance(f, dict) or not f.get("attended"):
                    continue
                ci = self._checkin_of(ev, sd, f)
                if ci is None or ci < lo or ci > end:
                    continue                # no check-in: no attendance, no pay, no Rep, no name (C5a)
                attendees.append((sd, ci))
            attendees.sort(key=lambda a: (a[1], a[0]))
        members, guests = [], []
        for sd, ci in attendees:
            (members if host and self.guest_status(host, sd, start) == "member" else guests).append((sd, ci))
        est = {sd: self.established(sd, day, t) for sd, _ in attendees}
        crew_of = {sd: self._crew_at(sd, start) for sd, _ in attendees}
        n = len(attendees)
        if ev["scope"] == "crew":
            held = len(members) >= 2
        elif ev["scope"] == "crews":
            held = n >= 2 and any(crew_of[g] in accepted for g, _ in guests)
        else:
            held = n >= 2 and any(est[g] for g, _ in guests)
        ev["att"], ev["guests"] = n, len(guests)
        ev["ncrews"] = len({crew_of[g] for g, _ in guests if crew_of[g] and crew_of[g] != host})
        ev["members_att"] = [sd for sd, _ in members]
        ev["guests_att"] = [sd for sd, _ in guests]
        if x is not None:
            x["rel"].append((day, "held" if held else "not_held", ev["by"]))
        if not held:
            ev["outcome"] = "not_held"
            return []
        ev["outcome"] = "held"
        lim = _int(L["counted_per_driver_day"], 2)
        counted = {sd for sd, ci in attendees if ev["fmt"] == "race" or self._first_two(sd, ev, ci, lim)}
        if x is not None:
            self._rep_inputs(ev, x, host, members, guests, counted, est, crew_of, accepted, day, R)
            x["life"]["held"] += 1
            x["life"]["guests"].update(g for g, _ in guests)
        # badge and D8 facts (all checked-in attendees; Rep alone has the 2-a-day rule)
        if ev["by"]:
            self._p(ev["by"])["x"]["hosted_held"] += 1
            if ev["scope"] == "open":
                self._fact(ev["by"], "crew_hosted")
        for sd, _ in attendees:
            w = self._p(sd)
            w["x"]["attended_held"] += 1
            self._fact(sd, "crew_attended")
            if host and crew_of[sd] != host:
                w["x"]["guest_visits"] += 1
                if host not in w["visited"]:
                    w["visited"].add(host)
                    self._fact(sd, "crew_visits")
        # pay orders (C6): money only at a crew's held OPEN meet, drift session or cruise, to established attendees
        orders = []
        pay_ok = bool(host) and ev["fmt"] in PRESENCE and ev["scope"] == "open" and money_on
        base = ev["terms"].get("pay")
        base = _int(base, -1) if not isinstance(base, bool) else -1
        if base < 0:
            base = _int(self._A(ev["created"])["pay"]["attend"], 0)
        member_set = {sd for sd, _ in members}
        total = 0
        for sd, _ in attendees:
            money = self._pay_amount(sd, host, base, day, P) if (pay_ok and est[sd] and sd in counted) else 0
            total += money
            orders.append((sd, money, "attend" if sd in member_set else "guest"))
        if ev["by"]:
            orders.append((ev["by"], 0, "host"))
        ev["pay"] = total
        return orders

    def _rep_inputs(self, ev, x, host, members, guests, counted, est, crew_of, accepted, day, R):
        window = _int(R["window_days"], 30)
        supply = [_frac(v) for v in R["supply"]]
        pair = [_frac(v) for v in R["pair"]]
        per_crew_cap, once_days = _int(R["guests_per_crew"], 2), _int(R["guest_once_days"], 7)
        # Pt: checked in at a held crew activity of any scope, own crew or a visit
        for sd, _ in members:
            x["pt_act"][sd] = day
        for g, _ in guests:
            y = self.cr2.get(crew_of[g]) if crew_of[g] else None
            if y is not None:
                y["pt_act"][g] = day
        if ev["scope"] not in ("open", "crews"):
            return
        # E: v = 2 + min(3, A_m) + 2 * min(2.5, A_g) when A_g > 0 (D3)
        a_m = sum((Fraction(1) for sd, _ in members if sd in counted and est[sd]), Fraction(0))
        a_g, per_src, non_est_e, used_src = Fraction(0), {}, False, []
        non_est_p = False
        for g, _ in guests:
            src0 = crew_of[g] or g
            if src0 not in used_src:
                used_src.append(src0)       # "supplied guests" = checked-in guests, counted or not (D3)
            if g not in counted:
                continue
            wp = Fraction(1) if est[g] else (Fraction(1, 2) if not non_est_p else Fraction(0))
            if not est[g] and not non_est_p:
                non_est_p = True
            old = x["guests"].get(g)
            if old is None or old[0] <= day:
                x["guests"][g] = (day, max(wp, old[1]) if old else wp)
            src = crew_of[g] or g
            if per_src.get(src, 0) >= per_crew_cap:
                continue
            last = x["guest_seen"].get(g)
            if last is not None and _dage(last, day) < once_days:
                continue
            if est[g]:
                w = Fraction(1)
            elif not non_est_e:
                w, non_est_e = Fraction(1, 2), True
            else:
                continue
            k = sum(1 for d in x["supply"].get(src, ()) if 0 <= _dage(d, day) < window)
            a_g += w * (supply[k] if k < len(supply) else Fraction(0))
            per_src[src] = per_src.get(src, 0) + 1
            x["guest_seen"][g] = day
        for src in used_src:
            lst = x["supply"].setdefault(src, [])
            lst.append(day)
            if len(lst) > 12:
                del lst[:-12]
        v = (2 + min(Fraction(3), a_m) + 2 * min(Fraction(5, 2), a_g)) if a_g > 0 else Fraction(0)
        x["held_ev"].append({"day": day, "v": v, "start": ev["start"], "id": ev["id"]})
        # P: crews visited by our established members; Co: joint events (D3)
        visited_by = {}
        for g, _ in guests:
            y = crew_of[g]
            if g in counted and est[g] and y and y != host and (ev["scope"] == "open" or y in accepted):
                yr = self.cr2.get(y)
                if yr is not None:
                    yr["visits"][host] = max(yr["visits"].get(host, day), day)
                    yr["life"]["crews"].add(host)
                visited_by[y] = True
        if ev["scope"] == "crews":
            for y in sorted(accepted):
                if visited_by.get(y) and y in self.cr2:
                    k = sum(1 for d, other, _ in x["joint"] if other == y and 0 <= _dage(d, day) < window)
                    w = pair[k] if k < len(pair) else Fraction(0)
                    x["joint"].append((day, y, w))
                    self.cr2[y]["joint"].append((day, host, w))
                    x["life"]["joint"] += 1
                    self.cr2[y]["life"]["joint"] += 1

    def _pay_amount(self, sid, host, base, day, P):
        w = self._p(sid)
        wk = self._week(day)
        if w["pd"].get(day, 0) >= _int(P["attend_per_day"], 1):
            return 0
        pw = w["pw"].setdefault(wk, [0, 0])
        if pw[0] >= _int(P["attend_per_week"], 3):
            return 0
        hist = [d for d in w["ph"].get(host, ()) if 0 <= _dage(d, day) < _int(P["decay_days"], 30)]
        dec = P["decay"] if isinstance(P["decay"], list) else []
        f = _frac(dec[len(hist)]) if len(hist) < len(dec) else Fraction(0)
        money = int(base * f)
        money = max(0, min(money, _int(P["week_ceiling"], 600) - pw[1]))
        if money > 0:
            w["pd"][day] = w["pd"].get(day, 0) + 1
            pw[0] += 1
            pw[1] += money
            w["ph"][host] = hist + [day]
        return money

    def pay_cut(self, ch, sid, asked, paid):
        """review leftovers 21/12: Challenges paid `paid` of an attend/guest order of `asked` (the weekly mint cap,
        no career): give the attend limits back what was not paid. Nothing paid = the visit counts for nothing."""
        try:
            asked, paid = max(0, int(asked)), max(0, int(paid))
            ev = self.evs.get(ch) if isinstance(ch, str) else None
            if ev is None or asked <= 0 or paid >= asked or ev.get("decided") is None:
                return
            host, day = ev["crew"], self._day(ev["end"] or ev["decided"])
            w = self._p(sid)
            pw = w["pw"].get(self._week(day))
            if pw is None:
                return
            pw[1] = max(0, pw[1] - (asked - paid))
            if paid == 0:
                if w["pd"].get(day, 0) > 0:
                    w["pd"][day] -= 1
                pw[0] = max(0, pw[0] - 1)
                h = w["ph"].get(host)
                if h and day in h:
                    h.reverse(); h.remove(day); h.reverse()     # the newest one
            self._touch()
        except Exception:               # noqa: BLE001 - never breaks a payout
            return

    def _decide_challenge(self, ev, row, att, res, t):
        host = ev["crew"]
        x = self.cr2.get(host) if host else None
        day = self._day(ev["end"] or t)
        fmt = ev["fmt"]
        by = [sd for sd in (res.get("by") or []) if isinstance(sd, str)]
        if fmt == "record":
            beater = by[0] if by else None
            ev["outcome"] = "done" if beater else "failed"
            tried_raw = row.get("tried")
            if isinstance(tried_raw, dict):
                tried_raw = list(tried_raw)
            if not isinstance(tried_raw, (list, tuple, set)):
                tried_raw = list((row.get("entrants") or {}).keys()) if isinstance(row.get("entrants"), dict) else []
            tried = sorted(sd for sd in tried_raw if isinstance(sd, str))
            if x is not None:
                if ev["scope"] == "crew":
                    if beater and self._member_at(host, beater, ev["start"]):
                        x["chall"].append((day, fmt))
                        x["life"]["ch"] += 1
                else:
                    outsiders = [sd for sd in tried if not self._member_at(host, sd, ev["start"], 14 * DAY_S)
                                 and self.established(sd, self._day(ev["start"]), t)]
                    for sd in outsiders:
                        x["rec_units"][sd] = (day, Fraction(1, 2))
                    if len(outsiders) >= 3:
                        x["chall"].append((day, fmt))
                        x["life"]["ch"] += 1
            return []
        ok = res.get("ok")
        if not isinstance(ok, bool):
            ok = row.get("state") in ("done", "won", "held", "taken")
        contrib = by or [sd for sd in sorted(att) if isinstance(att.get(sd), dict)
                         and (att[sd].get("done") or _num(att[sd].get("delta"), 0) > 0)]
        ev["outcome"] = "done" if ok else "failed"
        if x is not None:
            for sd in contrib:
                if self._member_at(host, sd, ev["start"]):
                    x["pt_act"][sd] = day
            if ok:
                x["chall"].append((day, fmt))
                x["life"]["ch"] += 1
        if ok and fmt == "goal":
            for sd in sorted(set(contrib)):
                if self._member_at(host, sd, ev["start"]):
                    self._p(sd)["x"]["goals_done"] += 1
                    self._fact(sd, "crew_goals")
        return []

    def _decide_vs(self, ev, row, res, t):
        host, opp = ev["crew"], ev["vs"]
        snap = ev["snap"] or {}
        accepted = snap.get("accepted") or ev["accepted"]
        day = self._day(ev["end"] or t)
        if not opp or opp not in accepted:
            ev["outcome"] = "lapsed"
            return []
        rosters = snap.get("rosters") or ev["rosters"]
        sday = self._day(ev["start"])

        def ok(side):
            return sum(1 for sd in rosters.get(side, ()) if self.established(sd, sday, t)) >= 2
        h_ok, o_ok = ok(host), ok(opp)
        xh, xo = self.cr2.get(host), self.cr2.get(opp)
        if not h_ok and not o_ok:
            ev["outcome"] = "lapsed"
            return []
        if not (h_ok and o_ok):
            ev["outcome"] = "walkover"
            win, lose = (xh, xo) if h_ok else (xo, xh)
            if win is not None:
                win["life"]["vs"][0] += 1
            if lose is not None:
                lose["life"]["vs"][2] += 1
            return []                   # a walkover adds nothing to Rep for either side (C10, D3)
        pts = res.get("points") if isinstance(res.get("points"), dict) else {}
        ph, po = _num(pts.get(host), 0), _num(pts.get(opp), 0)
        s_host = Fraction(1) if ph > po else (Fraction(0) if ph < po else Fraction(1, 2))
        ev["outcome"] = "won" if ph > po else ("lost" if ph < po else "draw")
        R = self._A(t)["rep_rules"]
        window = _int(R["window_days"], 30)
        pair = [_frac(v) for v in R["pair"]]
        for me, other, s in ((xh, opp, s_host), (xo, host, 1 - s_host)):
            if me is None:
                continue
            k = sum(1 for d, _, o, _ in me["vsres"] if o == other and 0 <= _dage(d, day) < window)
            me["vsres"].append((day, s, other, pair[k] if k < len(pair) else Fraction(0)))
            me["life"]["vs"][0 if s == 1 else (1 if s == Fraction(1, 2) else 2)] += 1
        for side, s in ((host, s_host), (opp, 1 - s_host)):
            for sd in rosters.get(side, ()):
                self._p(sd)["x"]["vs_played"] += 1
                if s == 1:
                    self._p(sd)["x"]["vs_won"] += 1
                    self._fact(sd, "crew_vs_won")
        return []

    # ------------------------------------------------ reputation (part D)
    def _f(self, d, R):
        full, window = _int(R["full_days"], 14), _int(R["window_days"], 30)
        if d <= full:
            return Fraction(1)
        return max(Fraction(0), Fraction(window - d, max(1, window - full)))

    def _rep_parts(self, cr, x, t):
        day = self._day(t)
        key = (x["id"], day, self._ver)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        zero = {"rep": 0, "parts": {"ev": 0, "pr": 0, "pt": 0, "ch": 0, "cp": 0, "co": 0}}
        if not self._on("rep", t):
            self._cache[key] = zero
            return zero
        R = self._A(t)["rep_rules"]
        window = _int(R["window_days"], 30)
        # E
        items = []
        for e in x["held_ev"][-200:]:
            d = _dage(e["day"], day)
            if 0 <= d < window:
                f = self._f(d, R)
                items.append((f * e["v"], e["start"], e["id"], e["day"]))
        best_day, keep = {}, []
        for it in sorted(items, key=lambda i: (-i[0], i[1], i[2])):
            if best_day.get(it[3], 0) < _int(R["best_per_day"], 2):
                best_day[it[3]] = best_day.get(it[3], 0) + 1
                keep.append(it)
        best_wk, keep2 = {}, []
        for it in keep:
            wk = self._week(it[3])
            if best_wk.get(wk, 0) < _int(R["best_per_week"], 3):
                best_wk[wk] = best_wk.get(wk, 0) + 1
                keep2.append(it)
        s_e = sum((it[0] for it in keep2), Fraction(0))
        held = sum(1 for d, k, _ in x["rel"] if k == "held" and 0 <= _dage(d, day) < window)
        announced = sum(1 for d, k, _ in x["rel"] if 0 <= _dage(d, day) < window)
        e_part = _rhu(min(Fraction(100), s_e) * Fraction(held + 2, announced + 2))
        # P
        s_p = Fraction(0)
        units = dict(x["rec_units"])
        for g, (d0, w) in x["guests"].items():
            units[g] = (d0, w) if g not in units or units[g][0] <= d0 else units[g]
        for g, (d0, w) in units.items():
            d = _dage(d0, day)
            if 0 <= d < window:
                s_p += w * self._f(d, R)
        cv = sum((self._f(_dage(d0, day), R) for y, d0 in x["visits"].items() if 0 <= _dage(d0, day) < window),
                 Fraction(0))
        p_part = _rhu(min(Fraction(100), 5 * s_p + 10 * min(Fraction(4), cv)))
        # Pt
        pt_part = self._pt(cr, x, t, day, R)
        # Ch
        comp = sorted((d0, i, fmt) for i, (d0, fmt) in enumerate(x["chall"]) if 0 <= _dage(d0, day) < window)
        per_wk, s_c = {}, Fraction(0)
        for d0, _, fmt in comp:
            wk = self._week(d0)
            got = per_wk.setdefault(wk, [])
            if len(got) >= _int(R["challenges_per_week"], 2) or got.count(fmt) >= _int(R["challenges_per_format_week"], 1):
                continue
            got.append(fmt)
            s_c += self._f(_dage(d0, day), R)
        ch_part = _rhu(min(Fraction(100), 25 * s_c))
        # Cp, Co
        s_cp = sum((_frac(R["cp_win"]) * s * w * self._f(_dage(d0, day), R)
                    for d0, s, _, w in x["vsres"] if 0 <= _dage(d0, day) < window), Fraction(0))
        s_co = sum((_frac(R["co_joint"]) * w * self._f(_dage(d0, day), R)
                    for d0, _, w in x["joint"] if 0 <= _dage(d0, day) < window), Fraction(0))
        cp_part, co_part = _rhu(min(Fraction(100), s_cp)), _rhu(min(Fraction(100), s_co))
        parts = {"ev": e_part, "pr": p_part, "pt": pt_part, "ch": ch_part, "cp": cp_part, "co": co_part}
        out = {"rep": sum(parts.values()), "parts": parts}
        self._cache[key] = out
        return out

    def _pt(self, cr, x, t, day, R):
        mem_days, leave_days = _int(R["pt_member_days"], 7), _int(R["pt_leaver_days"], 14)
        act_days = _int(self._A(t)["active_days"], 14)
        eligible, active = 0, 0

        def away(sd):
            last = self._p(sd)["last"]
            return last is None or _dage(self._day(last), day) >= act_days

        def is_active(sd):
            d0 = x["pt_act"].get(sd)
            return d0 is not None and 0 <= _dage(d0, day) < act_days
        for sd in cr.get("members") or {}:
            j = x["joined"].get(sd)
            if j is None or _dage(self._day(j), day) < mem_days or away(sd):
                continue
            eligible += 1
            active += is_active(sd)
        seen_l = set()
        for sd, j, lft in reversed(x["left"][-100:]):
            if sd in seen_l or sd in (cr.get("members") or {}):
                continue
            seen_l.add(sd)
            if _dage(self._day(lft), day) < leave_days and lft - j >= mem_days * DAY_S and not away(sd):
                eligible += 1
                active += is_active(sd)
        if eligible < _int(R["pt_min_eligible"], 2):
            return 0
        return _ratio_pct(active + 1, eligible + 2)

    def _state(self, cr, x):
        if cr.get("closed"):
            return "closed"
        if x["dormant"] is not None:
            return "dormant"
        return "active" if sum(1 for r in x["ranks"].values() if r >= 1) >= 2 else "forming"

    def _ranking(self, t):
        key = ("rank", self._day(t), self._ver)
        hit = self._cache.get(key)
        if hit is None:
            live = [cr for cr in self.crews.values() if not cr.get("closed") and self._state(cr, self._c(cr)) == "active"]
            live.sort(key=lambda cr: self.order_key(cr, t))
            hit = self._cache[key] = {cr["id"]: i + 1 for i, cr in enumerate(live)}
        return hit

    def rep(self, crew_id, t=None):
        """{"rep", "tier", "parts", "pos", "state"} for display on personal surfaces (D8)."""
        cr = self.crews.get(crew_id)
        if self.failed or cr is None:
            return {}
        t = self.cur_t if t is None else t
        x = self._c(cr)
        r = self._rep_parts(cr, x, t)
        return {"rep": r["rep"], "tier": x["tier"] if self._on("rep", t) else 0, "parts": dict(r["parts"]),
                "pos": self._ranking(t).get(crew_id, 0) if self._on("rep", t) else 0, "state": self._state(cr, x)}

    def order_key(self, cr, t):
        """The ranking order (D7): ranked (active) crews first, then Rep, lifetime held events, founded, name."""
        if self.failed or not isinstance(cr, dict):
            return ()
        x = self._c(cr)
        ranked = 0 if self._state(cr, x) == "active" else 1
        rep = self._rep_parts(cr, x, t)["rep"] if self._on("rep", t) else 0
        return (ranked, -rep, -x["life"]["held"], x["founded_t"] or 0.0, _collapse(cr.get("name")), cr["id"])

    def _listed(self, cr, x, t):
        """C7: active, and held an event in the last 60 days or reliability >= 0.5 over 30 days."""
        if self._state(cr, x) != "active":
            return False
        R = self._A(t)["rep_rules"]
        day = self._day(t)
        if any(k == "held" and 0 <= _dage(d, day) < _int(R["list_held_days"], 60) for d, k, _ in x["rel"]):
            return True
        win = _int(R["window_days"], 30)
        held = sum(1 for d, k, _ in x["rel"] if k == "held" and 0 <= _dage(d, day) < win)
        ann = sum(1 for d, k, _ in x["rel"] if 0 <= _dage(d, day) < win)
        return ann > 0 and Fraction(held + 2, ann + 2) >= _frac(R["list_reliability"])

    # ------------------------------------------------ exports (E4)
    def _look(self, cr, x, t):
        if x["look"] is None or self._hidden(cr["id"], "look", t):
            return default_look(cr["id"])
        return dict(x["look"])

    def _text(self, cr, x, field, t):
        if self._hidden(cr["id"], field, t):
            return HIDDEN_TEXT
        return x["texts"].get(field, "")

    def _ev_title(self, ev, t):
        return FMT_NAMES[ev["fmt"]] if (self._event_hidden(ev, t) or not ev["title"]) else ev["title"]

    def rules_v2(self, t):
        if self.failed:
            return {}
        A = self._A(t)
        R, L = A["rep_rules"], A["limits"]
        zones = []
        for z in L["no_event_zones"] if isinstance(L["no_event_zones"], list) else ():
            if isinstance(z, (list, tuple)) and len(z) >= 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                                  for v in z[:3]):
                zones.append([int(round(z[0])), int(round(z[1])), int(round(z[2]))])
        rep_from = (self.s or {}).get("starts", {}).get("rep")
        return {"on": bool(A["enabled"]), "profile": _part_on(A, "profile"), "roles": _part_on(A, "roles"),
                "activities": _part_on(A, "activities"), "rep": _part_on(A, "rep"), "ranks": list(RANKS),
                "rights": {k: (v[0] if isinstance(v, tuple) else v) for k, v in sorted(RIGHTS.items())},
                "specs": [list(s) for s in SPECS], "tones": list(TONES), "langs": list(LANGS),
                "tiers": [[TIER_NAMES[i], _int(v)] for i, v in enumerate(R["tiers"][:5])],
                "window_days": _int(R["window_days"], 30), "emblems": 1, "zones": zones[:50],
                "rank_from": self._day(rep_from) if rep_from else ""}

    def _ranks_list(self, cr, x):
        rows = sorted(((x["ranks"].get(sd, 1), x["joined"].get(sd, 0.0), _collapse(self._name(sd)), sd)
                       for sd in (cr.get("members") or {})), key=lambda r: (-r[0], r[1], r[2], r[3]))
        return [[self._name(sd), r] for r, _, _, sd in rows][:50]

    def _next(self, cr, x, t):
        out = []
        if not self._on("activities", t):
            return out
        for ch in x["ev_ids"][-60:]:
            ev = self.evs.get(ch)
            if ev and ev["scope"] == "open" and ev["state"] == "upcoming" and ev["start"] > t:
                out.append(ev)
        out.sort(key=lambda ev: (ev["start"], ev["id"]))
        return [{"id": ev["id"], "fmt": ev["fmt"], "title": self._ev_title(ev, t), "start": _ts(ev["start"]),
                 "t": int(ev["start"]), "mins": int(round((ev["end"] - ev["start"]) / 60))} for ev in out[:3]]

    def public_v2(self, cr, t):
        """The v2 object of a public list row (E4). Counts and names of members only; never a guest, never an id."""
        if self.failed or not isinstance(cr, dict):
            return {}
        x = self._c(cr)
        r = self._rep_parts(cr, x, t)
        rep_on = self._on("rep", t)
        titles = {k: v for k, v in sorted((x["setup"]["titles"] or {}).items()) if k in ("founder", "leader") and v}
        fm = x["formerly"]
        life = x["life"]
        # 2026-12-20 (6.2) review: "review" only while roles are on; before that a stored flag changes nothing (joins
        # stay direct, finder_can and join_needs_review read roles), so the crew page must not say "apply"
        return {"emblem": self._look(cr, x, t), "desc": self._text(cr, x, "desc", t),
                "specs": list(x["profile"]["specs"]), "focus": x["profile"]["focus"],
                "langs": list(x["profile"]["langs"]), "tone": x["profile"]["tone"],
                "review": bool(x["review"]) and self._on("roles", t),
                "state": self._state(cr, x), "rep": r["rep"], "tier": x["tier"] if rep_on else 0,
                "pos": self._ranking(t).get(cr["id"], 0) if rep_on else 0, "parts": dict(r["parts"]),
                "ranks": self._ranks_list(cr, x), "titles": titles, "next": self._next(cr, x, t),
                "life": {"held": life["held"], "guests": len(life["guests"]), "crews": len(life["crews"]),
                         "joint": life["joint"], "vs": list(life["vs"]), "best_rep": x["best_rep"],
                         "best_at": x["best_at"], "peak": x["peak"], "cotm": x["cotm"]},
                "formerly": fm[0] if fm and fm[1] > t else "",
                "dormant_since": self._day(x["dormant"]) if x["dormant"] is not None else "",
                "listed": self._listed(cr, x, t)}

    def _named(self, sid):
        pref = self._p(sid)["pref"]
        return bool(pref and pref.get("named"))

    def _pub_act(self, ev, t):
        names = sorted((self._name(sd) for sd in ev["members_att"] if self._named(sd)), key=_collapse)
        return {"id": ev["id"], "fmt": ev["fmt"], "title": self._ev_title(ev, t), "start": _ts(ev["start"]),
                "t": int(ev["start"]), "mins": int(round((ev["end"] - ev["start"]) / 60)), "state": ev["outcome"],
                "att": ev["att"], "guests": ev["guests"], "crews": ev["ncrews"], "names": names,
                "more": max(0, ev["att"] - len(names))}

    def page(self, cr, t):
        """{rules, acts (the last 20 open-scope results: counts plus opted-in member names), rep_days (<= 60)}."""
        if self.failed or not isinstance(cr, dict):
            return {}
        x = self._c(cr)
        acts = []
        for ch in reversed(x["ev_ids"][-KEEP_ACTS:]):
            ev = self.evs.get(ch)
            if ev and ev["scope"] == "open" and ev["decided"] is not None and ev["outcome"] not in (None, "cancelled"):
                acts.append(self._pub_act(ev, t))
                if len(acts) >= PUBLIC_ACTS:
                    break
        return {"rules": self._text(cr, x, "rules", t), "acts": acts,
                "rep_days": [r for _, r in x["snaps"][-60:]] if self._on("rep", t) else []}

    def pages_doc(self, t, limit=100, budget=200000):
        """crews.pages: up to `limit` crews, active first (ranking order), trimmed to the size budget (acts first)."""
        if self.failed:
            return {}
        live = sorted((cr for cr in self.crews.values() if not cr.get("closed")), key=lambda cr: self.order_key(cr, t))
        doc = {cr["id"]: self.page(cr, t) for cr in live[:limit]}
        for keep in (10, 5, 0):
            if len(_canon(doc)) <= budget:
                break
            for pg in doc.values():
                del pg["acts"][keep:]
        return doc

    def _my_acts(self, cr, x, sid, t):
        ids = list(x["ev_ids"][-KEEP_ACTS:]) + [ch for ch in x["joint_ids"][-KEEP_ACTS:]
                                                  if cr["id"] in (self.evs.get(ch) or {}).get("accepted", ())]
        evs = [self.evs[ch] for ch in dict.fromkeys(ids) if ch in self.evs]
        upcoming = sorted((ev for ev in evs if ev["state"] == "upcoming"), key=lambda ev: (ev["start"], ev["id"]))
        results = sorted((ev for ev in evs if ev["decided"] is not None and ev["outcome"] != "cancelled"),
                         key=lambda ev: (-ev["decided"], ev["id"]))[:PRIVATE_RESULTS]
        out = []
        for ev in (upcoming + results)[:PRIVATE_ACTS]:
            me = self.rsvp.get(ev["id"], {}).get(sid)
            ci = self.ci.get(ev["id"], {}).get(sid)
            host = ev["crew"] == cr["id"]
            state = ev["outcome"]
            if not host and ev["fmt"] == "vs" and state in ("won", "lost"):
                state = "lost" if state == "won" else "won"     # 2026-12-20 (6.2) review: the other crew's own side
            row = {"id": ev["id"], "fmt": ev["fmt"], "title": self._ev_title(ev, t), "start": _ts(ev["start"]),
                   "t": int(ev["start"]), "mins": int(round((ev["end"] - ev["start"]) / 60)), "scope": ev["scope"],
                   "state": ("live" if ev["start"] <= t < ev["end"] else "upcoming") if ev["state"] == "upcoming"
                   else state,
                   "going": sum(1 for v in self.rsvp.get(ev["id"], {}).values() if v),
                   "me": "going" if me is True else ("not" if me is False else ""),
                   "checkin": _ts(ci) if ci is not None else None, "names": []}
            if ev["decided"] is not None:
                # 2026-12-20 (6.2) review, C9 privacy: the viewer crew's own checked-in members always, everyone else
                # for 30 days (an accepting crew sees the host's members as guests, not as its own)
                if host:
                    own, others = ev["members_att"], ev["guests_att"]
                else:
                    own = [sd for sd in ev["guests_att"] if self._crew_at(sd, ev["start"]) == cr["id"]]
                    others = list(ev["members_att"]) + [sd for sd in ev["guests_att"] if sd not in own]
                names = [self._name(sd) for sd in own]
                if t - ev["decided"] < GUEST_NAME_DAYS * DAY_S:
                    names += [self._name(sd) for sd in others]
                row.update(att=ev["att"], guests=ev["guests"], crews=ev["ncrews"], names=names[:20])
            out.append(row)
        return out

    def _warns(self, cr, x, sid, t):
        A = self._A(t)
        out = []
        r = x["ranks"].get(sid, 1)
        if self._can_at(cr, sid, "promote", t):
            for sd in sorted(x["trial"], key=lambda s: x["trial"][s]):
                d = int((t - x["trial"][sd]) // DAY_S)
                if d >= 14 and not self._trial_auto(x, t):
                    out.append({"kind": "trial_due", "text": f"{self._name(sd)} has been Trial for {d} days"})
        d30, dn, dc = self._dorm_moments(x, t)
        if sid == cr.get("owner"):
            if t >= dn:
                out.append({"kind": "close_soon", "text": f'{cr["name"]} closes on {self._day(dc)} unless a member plays'})
            elif x["dormant"] is None and t >= d30 - 7 * DAY_S:
                out.append({"kind": "dormant_soon", "text": f'{cr["name"]} goes dormant on {self._day(d30)} unless a member plays'})
        if self._on("rotation", t) and (sid == cr.get("owner") or r >= 3):
            own = cr.get("owner")
            last = self._rot_base(cr)
            warn_s = _num(A["founder_warn_days"], 14) * DAY_S
            if own and t - last >= warn_s:
                cand = self._rot_candidate(cr, x, t + 1)
                when = self._day(last + _num(A["founder_away_days"], 21) * DAY_S)
                who = self._name(cand) if cand else "nobody yet"
                out.append({"kind": "founder_away",
                            "text": f"The Founder has been away for {int((t - last) // DAY_S)} days: on {when} {who} takes over as caretaker"})
        return out[:5]

    def _left(self, cr, x, sid, t):
        A = self._A(t)
        L = A["limits"]
        day, wk = self._day(t), self._week(self._day(t))
        f = _int(L["crew_factor"], 2)
        lead = x["ranks"].get(sid, 1) >= 4
        tpa, epa = _int(A["texts_per_actor_day"], 3), _int(A["edits_per_actor_day"], 5)
        ct, mt = x["lim_crew"].get(day, [0, 0]), x["lim"].get((sid, day), [0, 0])
        texts = tpa * f - ct[0] if lead else min(tpa - mt[0], tpa * f - ct[0])
        edits = epa * f - ct[1] if lead else min(epa - mt[1], epa * f - ct[1])
        evs = [self.evs[ch] for ch in x["ev_ids"][-200:] if ch in self.evs and self._counts_for_caps(self.evs[ch])]
        mine = [ev for ev in evs if ev["by"] == sid]
        ua, wa = _int(L["upcoming_actor"], 3), _int(L["starts_actor_week"], 5)
        up_c = sum(1 for ev in evs if ev["state"] == "upcoming" and ev["start"] > t)
        up_m = sum(1 for ev in mine if ev["state"] == "upcoming" and ev["start"] > t)
        wk_c = sum(1 for ev in evs if self._week(self._day(ev["start"])) == wk)
        wk_m = sum(1 for ev in mine if self._week(self._day(ev["start"])) == wk)
        up_left = ua * f - up_c if lead else min(ua - up_m, ua * f - up_c)
        wk_left = wa * f - wk_c if lead else min(wa - wk_m, wa * f - wk_c)
        return {"texts_left": max(0, texts), "edits_left": max(0, edits), "starts_left_week": max(0, wk_left),
                "upcoming_left": max(0, up_left)}

    def private_v2(self, cr, sid, t):
        """mine.v2 of the private doc (E4): my rank, rights, the notice, acts, warnings, Rep and my limits; the
        applications for the review right and the open invites for the invite right."""
        if self.failed or not isinstance(cr, dict) or sid not in (cr.get("members") or {}):
            return {}
        x = self._c(cr)
        r = x["ranks"].get(sid, 1)
        rp = self._rep_parts(cr, x, t)
        tiers = [_int(v) for v in self._A(t)["rep_rules"]["tiers"]][:5]
        tier = x["tier"] if self._on("rep", t) else 0
        nxt = tier + 1 if tier < len(tiers) else 0
        out = {"rank": r, "role": RANKS[r], "title": self._title(x, r), "can": self._rights_of(cr, sid, t),
               "notice": self._text(cr, x, "notice", t), "acts": self._my_acts(cr, x, sid, t),
               "warn": self._warns(cr, x, sid, t),
               "rep": {"rep": rp["rep"], "tier": tier, "parts": dict(rp["parts"]), "next_tier": nxt,
                       "to_next": max(0, tiers[tier] - rp["rep"]) if nxt else 0},
               "limits": self._left(cr, x, sid, t)}
        if r >= 4:
            st = x["setup"]
            out["cfg"] = {"titles": {k: v for k, v in sorted((st["titles"] or {}).items()) if v},
                          "members_events": bool(st["members_events"]), "recruiters_review": bool(st["recruiters_review"]),
                          "trial_days": self._trial_days(x, t), "trial_auto": self._trial_auto(x, t),
                          "prize_share": st["prize_share"]}
        if self._can_at(cr, sid, "review", t):
            apps = self._val("crew_apps") or {}
            rows = []
            for sd in sorted(apps, key=lambda s: (str(apps[s].get("at")), s)) if isinstance(apps, dict) else ():
                a = apps[sd]
                if isinstance(a, dict) and a.get("crew") == cr["id"] and a.get("state") in ("pending", "declined"):
                    if a.get("state") == "declined" and t - _epoch(a.get("ended")) > 7 * DAY_S:
                        continue
                    rows.append({"name": self._name(sd), "at": str(a.get("at") or "")[:19],
                                 "note": x["notes"].get(sd, ""), "state": a.get("state")})
            out["applying"] = rows[:20]
        if self._can_at(cr, sid, "invite", t):
            inv_s = self._invite_s()
            rows = []
            for to, i in sorted((cr.get("invites") or {}).items(), key=lambda kv: (_num(kv[1].get("t"), 0), kv[0])):
                if isinstance(i, dict) and t - _num(i.get("t"), 0) <= inv_s:
                    rows.append({"name": self._name(to), "at": str(i.get("at") or "")[:19],
                                 "until": _ts(_num(i.get("t"), 0) + inv_s)})
            out["invited"] = rows[:20]
        return out

    def member_info(self, cr, sid, t):
        """The v2 keys of a mine.members[] row: rank, title, away, trial_until."""
        if self.failed or not isinstance(cr, dict) or sid not in (cr.get("members") or {}):
            return {}
        x = self._c(cr)
        r = x["ranks"].get(sid, 1)
        last = self._p(sid)["last"]
        away = last is None or t - last >= _num(self._A(t)["away_days"], 30) * DAY_S
        due = self._trial_due(x, sid) if r == 0 else None
        return {"rank": r, "title": self._title(x, r), "away": bool(away),
                "trial_until": _ts(due) if due and self._trial_auto(x, t) else ""}

    def pref(self, sid):
        """My own crew_pref values (defaults when never set)."""
        p = (self.who.get(sid) or {}).get("pref") if not self.failed else None
        if not p:
            return {"named": False, "invites": "all", "scout": False, "block": []}
        return {"named": bool(p["named"]), "invites": p["invites"], "scout": bool(p["scout"]), "block": list(p["block"])}

    def board_extra(self, t):
        """{"cotm": {month, id, name, tag, rep}} when 3 or more crews were ranked at the last month boundary, else {}."""
        if self.failed or not self.cotm or not self._on("rep", t):
            return {}
        return {"cotm": dict(self.cotm)}

    def next_due(self, now):
        """The next moment advance() changes something visible: trial ends, event starts, dormancy and closes, the
        daily Rep snapshot, the rotation. Config moments (future rows) are never deadlines (K45)."""
        if self.failed or not self._on("enabled", now):
            return None
        best = None
        for due, _, kind, pl in self.heap:
            real = self._real_due(due, kind, pl, now)
            if real is not None and real > now and (best is None or real < best):
                best = real
        return int(math.ceil(best)) if best is not None else None

    def _real_due(self, due, kind, pl, now):
        if kind == "trial":
            cid, sid, t0 = pl
            x = self.cr2.get(cid)
            if x is None or x["trial"].get(sid) != t0:
                return None
            return self._trial_due(x, sid) if self._trial_auto(x, now) else None
        if kind == "start":
            ev = self.evs.get(pl)
            return due if ev and ev["state"] == "upcoming" else None
        if kind == "dorm":
            x = self.cr2.get(pl)
            if x is None or x["dorm_due"] != due:
                return None
            d30, dn, dc = self._dorm_moments(x, now)
            return min(m for m in (d30, dn, dc) if m > now) if max(d30, dn, dc) > now else due
        if kind == "day":
            return due if self._on("rep", now) else None
        if kind == "rot":
            x = self.cr2.get(pl)
            return due if x is not None and x["rot_due"] == due and self._on("rotation", now) else None
        return due

    # ------------------------------------------------ the fold of the 10 new kinds (E3)
    def fold(self, e, p, t):
        """The KINDS (t = the entry's kind, F2 hook 6): every ledger-state rule checked again at the entry's own time;
        an entry that fails is ignored, like crew_fold does."""
        if self.failed or not isinstance(e, dict) or t not in KINDS:
            return None
        te = _t_of(e)
        if not self._on("enabled", te):
            return None                 # off: the new kinds are ignored (1.0)
        sid = e.get("sid")
        if not isinstance(sid, str):
            return None
        if t == "crew_pref":
            self._f_pref(e, sid, te)
        elif t == "crew_report":
            self._f_report(e, sid, te)
        else:
            cr = self.crews.get(e.get("crew")) if isinstance(e.get("crew"), str) else None
            if cr is None or cr.get("closed") or sid not in (cr.get("members") or {}):
                return None
            getattr(self, "_f_" + t[5:])(e, cr, self._c(cr), sid, te)
        self._touch()
        return None

    def _lim_ok(self, x, sid, day, text, A):
        f = _int(A["limits"]["crew_factor"], 2)
        tpa, epa = _int(A["texts_per_actor_day"], 3), _int(A["edits_per_actor_day"], 5)
        ct, mt = x["lim_crew"].get(day, [0, 0]), x["lim"].get((sid, day), [0, 0])
        if (text and ct[0] >= tpa * f) or ct[1] >= epa * f:
            return False
        if x["ranks"].get(sid, 1) < 4 and ((text and mt[0] >= tpa) or mt[1] >= epa):
            return False
        return True

    def _lim_bump(self, x, sid, day, text):
        for key, store in (((sid, day), x["lim"]), (day, x["lim_crew"])):
            v = store.setdefault(key, [0, 0])
            v[0] += 1 if text else 0
            v[1] += 1

    def _f_look(self, e, cr, x, sid, te):
        A = self._A(te)
        day = self._day(te)
        if not _part_on(A, "profile") or not self._can_at(cr, sid, "profile", te) or self._hidden(cr["id"], "look", te):
            return
        shape, glyph, c1, c2 = e.get("shape"), e.get("glyph"), e.get("c1"), e.get("c2")
        if shape not in SHAPES or glyph not in GLYPHS or not pair_ok(c1, c2) or not self._lim_ok(x, sid, day, False, A):
            return
        x["look"] = {"shape": shape, "glyph": glyph, "c1": c1, "c2": c2}
        self._lim_bump(x, sid, day, False)
        self._log(sid, e["ts"], f'changed the emblem of the crew {cr["name"]}')

    def _f_text(self, e, cr, x, sid, te):
        A = self._A(te)
        day = self._day(te)
        field, text = e.get("field"), e.get("text")
        if field not in ("desc", "rules", "notice") or not isinstance(text, str) or not _part_on(A, "profile"):
            return
        if not self._can_at(cr, sid, "notice" if field == "notice" else "profile", te) or self._hidden(cr["id"], field, te):
            return
        if len(text) > FIELDS[field][0] or len(text.encode("utf-8")) > TEXT_BYTES or not self._lim_ok(x, sid, day, True, A):
            return
        x["texts"][field] = text
        self._lim_bump(x, sid, day, True)
        self._log(sid, e["ts"], f'changed the {"description" if field == "desc" else ("house rules" if field == "rules" else "notice")} of the crew {cr["name"]}')

    def _f_profile(self, e, cr, x, sid, te):
        A = self._A(te)
        day = self._day(te)
        if not _part_on(A, "profile") or not self._can_at(cr, sid, "profile", te) or not self._lim_ok(x, sid, day, False, A):
            return
        specs, focus, langs, tone = e.get("specs"), e.get("focus"), e.get("langs"), e.get("tone")
        ids = [s for s, _ in SPECS]
        if not (isinstance(specs, list) and all(s in ids for s in specs) and len(set(specs)) <= 3):
            return
        if not (isinstance(langs, list) and all(lg in LANGS for lg in langs) and len(set(langs)) <= 3):
            return
        if not isinstance(focus, str) or len(focus) > FIELDS["focus"][0] or tone not in ("",) + TONES:
            return
        x["profile"] = {"specs": [s for s in ids if s in specs], "focus": focus,
                        "langs": [lg for lg in LANGS if lg in langs], "tone": tone}
        self._lim_bump(x, sid, day, False)
        self._log(sid, e["ts"], f'changed the profile of the crew {cr["name"]}')

    def _f_rename(self, e, cr, x, sid, te):
        A = self._A(te)
        if not _part_on(A, "profile") or cr.get("owner") != sid:
            return
        ck = x["caretaker"]
        if ck and ck["sid"] == sid and te < ck["until"]:
            return
        name, tag = e.get("name"), e.get("tag")
        if not isinstance(name, str) or not CREW_NAME_RE.match(name) or not isinstance(tag, str) or not CREW_TAG_RE.match(tag):
            return
        if (name, tag) == (cr.get("name"), cr.get("tag")):
            return
        if not x["hidden_name"] and x["renamed_t"] is not None and te - x["renamed_t"] < _num(A["rename_days"], 30) * DAY_S:
            return
        if any(not c2.get("closed") and c2["id"] != cr["id"] and _collapse(c2.get("name")) == _collapse(name)
               for c2 in self.crews.values()):
            return
        if self.name_free(name, tag, sid, te, own=cr["id"]):
            return
        old_name, old_tag = cr.get("name", ""), cr.get("tag", "")
        if not x["hidden_name"]:
            self._hold(cr, x, sid, te)
            x["formerly"] = (old_name, te + _num(A["name_hold_days"], 30) * DAY_S)
        cr["name"], cr["tag"] = name[:24], tag[:4]
        x["hidden_name"] = False
        x["renamed_t"] = te
        for sd in sorted(cr.get("members") or {}):
            self._log(sd, e["ts"], f'the crew {old_name} is now {name}' + (f' [{tag}]' if tag else ""))

    def _f_setup(self, e, cr, x, sid, te):
        if not self._on("roles", te) or cr.get("owner") != sid:
            return
        ck = x["caretaker"]
        if ck and ck["sid"] == sid and te < ck["until"]:
            return
        titles, me, rr, td, ta, ps = (e.get("titles"), e.get("members_events"), e.get("recruiters_review"),
                                      e.get("trial_days"), e.get("trial_auto"), e.get("prize_share"))
        if not (isinstance(titles, dict) and len(titles) <= 5 and all(k in RANKS[1:] and isinstance(v, str) and len(v) <= 16
                                                                     for k, v in titles.items())):
            return
        if not (isinstance(me, bool) and isinstance(rr, bool) and isinstance(ta, bool) and ps in SHARES
                and td in TRIAL_CHOICES and not isinstance(td, bool)):
            return
        old_days = self._trial_days(x, te)
        x["setup"] = {"titles": {k: v for k, v in sorted(titles.items()) if v}, "members_events": me,
                      "recruiters_review": rr, "trial_days": td, "trial_auto": ta, "prize_share": ps}
        if td != old_days:
            for sd, t0 in sorted(x["trial"].items()):
                self._push(max(te, t0 + td * DAY_S), "trial", (cr["id"], sd, t0))
        self._log(sid, e["ts"], f'changed the ranks of the crew {cr["name"]}')

    def _f_role(self, e, cr, x, sid, te):
        A = self._A(te)
        to, role = e.get("to"), e.get("role")
        if not self._on("roles", te) or not isinstance(to, str) or to == sid or to not in (cr.get("members") or {}):
            return
        if role not in RANKS[:5]:
            return
        r, old, new = x["ranks"].get(sid, 1), x["ranks"].get(to, 1), RANKS.index(role)
        if not (self._can_at(cr, sid, "promote", te) or cr.get("owner") == sid) or old >= r or new >= r or new == old:
            return
        day = self._day(te)
        if x["rank_day"].get(day, 0) >= _int(A["rank_changes_per_day"], 20):
            return
        x["rank_day"][day] = x["rank_day"].get(day, 0) + 1
        x["ranks"][to] = new
        if new == 0:
            x["trial"][to] = te         # demoted to Trial: the clock starts again (B3)
            d = self._trial_days(x, te)
            if d > 0:
                self._push(te + d * DAY_S, "trial", (cr["id"], to, te))
        else:
            x["trial"].pop(to, None)
        title = self._title(x, new)
        self._log(sid, e["ts"], f'made {self._name(to)} {title} of the crew {cr["name"]}')
        self._log(to, e["ts"], f'you are {title} of the crew {cr["name"]} now')

    def _f_lead(self, e, cr, x, sid, te):
        A = self._A(te)
        to = e.get("to")
        if not self._on("roles", te) or cr.get("owner") != sid or not isinstance(to, str) or to == sid:
            return
        if to not in (cr.get("members") or {}) or x["ranks"].get(to, 1) < 1:
            return
        if te - x["joined"].get(to, te) < 3 * DAY_S:
            return
        ck = x["caretaker"]
        if ck and ck["sid"] == sid and te < ck["until"]:
            return
        if x["transfer_t"] is not None and te - x["transfer_t"] < _num(A["transfer_every_days"], 7) * DAY_S:
            return
        self._make_founder(cr, x, to, te, old=sid)
        x["transfer_t"] = te
        x["caretaker"] = None
        self._log(sid, e["ts"], f'made {self._name(to)} the Founder of the crew {cr["name"]}: you are a Leader now')
        self._log(to, e["ts"], f'you are the Founder of the crew {cr["name"]} now')

    def _f_review(self, e, cr, x, sid, te):
        to, ok = e.get("to"), e.get("ok")
        if not self._on("roles", te) or not isinstance(to, str) or not isinstance(ok, bool):
            return
        if not self._can_at(cr, sid, "review", te):
            return
        apps, pend = self._val("crew_apps"), self._val("crew_pending")
        a = apps.get(to) if isinstance(apps, dict) else None
        if not a or a.get("state") != "pending" or a.get("crew") != cr["id"]:
            return
        ts = e["ts"]
        if ok:
            p2 = self.people.get(to)
            if p2 is None or p2.get("crew") or len(cr.get("members") or {}) >= self._max_members():
                return
            self._add_member(cr, to, ts, " (application accepted)")
            self._log(sid, ts, f'accepted {self._name(to)} into the crew {cr["name"]}')
        else:
            a.update(state="declined", ended=ts[:19])
            if pend is not None:
                pend.discard(to)
            x["declined"][to] = te
            x["review_apps"].pop(to, None)
            x["notes"].pop(to, None)
            self._log(to, ts, f'the crew {cr["name"]} declined your application: you can apply again in 7 days')
            self._log(sid, ts, f'declined the application of {self._name(to)} to the crew {cr["name"]}')

    def _add_member(self, cr, sid, ts, how):
        """An accepted application: the engine's crew_add when ctx has it, else the same steps here."""
        fn = getattr(self.ctx, "crew_add", None)
        if callable(fn):
            fn(cr, sid, ts, how)
            return
        p = self.people.get(sid)
        cr["members"][sid] = ts[:19]
        if isinstance(cr.get("invites"), dict):
            cr["invites"].pop(sid, None)
        if isinstance(cr.get("kicked"), set):
            cr["kicked"].discard(sid)
        p["crew"] = cr["id"]
        apps, pend = self._val("crew_apps"), self._val("crew_pending")
        a = apps.get(sid) if isinstance(apps, dict) else None
        if a and a.get("state") == "pending":
            a.update(state="joined" if a.get("crew") == cr["id"] else "withdrawn", ended=ts[:19])
        if pend is not None:
            pend.discard(sid)
        self._log(sid, ts, f'joined the crew {cr["name"]}{how}')
        self.on_join(cr, sid, ts, how)

    def _f_pref(self, e, sid, te):
        named, inv, scout, block = e.get("named"), e.get("invites"), e.get("scout"), e.get("block")
        if not (isinstance(named, bool) and inv in ("all", "none") and isinstance(scout, bool) and isinstance(block, list)):
            return
        ids = sorted({b for b in block if isinstance(b, str) and ID_RE.match(b)})[:20]
        self._p(sid)["pref"] = {"named": named, "invites": inv, "scout": scout, "block": ids}

    def _f_report(self, e, sid, te):
        A = self._A(te)
        cid, why, ch = e.get("crew"), e.get("why"), e.get("ch")
        if not isinstance(cid, str) or cid not in self.crews or why not in WHY:
            return
        if why == "event" and not (isinstance(ch, str) and ID_RE.match(ch)):
            return
        w = self._p(sid)
        day = self._day(te)
        if sum(1 for t0, _ in w["reports"] if self._day(t0) == day) >= _int(A["reports_per_day"], 3):
            return
        gap = _num(A["report_same_crew_days"], 7) * DAY_S
        if any(c == cid and te - t0 < gap for t0, c in w["reports"]):
            return
        w["reports"].append((te, cid))
        if len(w["reports"]) > 50:
            del w["reports"][:-50]
        self.reports.append({"t": te, "sid": sid, "crew": cid, "why": why, "ch": ch if isinstance(ch, str) else ""})

    # ------------------------------------------------ check_action (F2 hook 13)
    def _check(self, c, sid, p, action, params, base, t):
        A = self._A(t)
        if not A["enabled"]:
            raise ValueError("crew settings are not open yet")
        if action == "crew_pref":
            cur = self.pref(sid)
            named = params.get("named", cur["named"])
            inv = params.get("invites", cur["invites"])
            scout = params.get("scout", cur["scout"])
            block = params.get("block", cur["block"])
            if not isinstance(named, bool) or not isinstance(scout, bool):
                raise ValueError("pick on or off")
            if inv not in ("all", "none"):
                raise ValueError("crew invites are all or none")
            if not isinstance(block, list) or len(block) > 20 or not all(isinstance(b, str) and ID_RE.match(b) for b in block):
                raise ValueError("block up to 20 crews")
            own = self._crew_of(sid)
            return dict(base, type="crew_pref", crew=own["id"] if own else "", named=named, invites=inv, scout=scout,
                        block=sorted(set(block))), "crew settings saved"
        if action == "crew_report":
            cid, why, ch = str(params.get("crew") or ""), params.get("why"), params.get("ch")
            if not ID_RE.match(cid) or cid not in self.crews:
                raise ValueError("that crew no longer exists")
            if why not in WHY:
                raise ValueError("pick a reason")
            if why == "event" and not (isinstance(ch, str) and ID_RE.match(ch)):
                raise ValueError("pick the event")
            w = self._p(sid)
            day = self._day(t)
            if sum(1 for t0, _ in w["reports"] if self._day(t0) == day) >= _int(A["reports_per_day"], 3):
                raise ValueError(f'{_int(A["reports_per_day"], 3)} reports a day at most')
            if any(c0 == cid and t - t0 < _num(A["report_same_crew_days"], 7) * DAY_S for t0, c0 in w["reports"]):
                raise ValueError("you reported this crew in the last 7 days already")
            return dict(base, type="crew_report", crew=cid, why=why, ch=ch if why == "event" else ""), \
                "thanks: the server team will look at it"
        cr = self._crew_of(sid)
        if cr is None:
            raise ValueError("you are not in a crew")
        x = self._c(cr)
        cid = cr["id"]
        day = self._day(t)
        if action in ("crew_look", "crew_text", "crew_profile", "crew_rename") and not _part_on(A, "profile"):
            raise ValueError("crew profiles are not open yet")
        if action in ("crew_setup", "crew_role", "crew_lead", "crew_review") and not _part_on(A, "roles"):
            raise ValueError("crew ranks are not open yet")
        ck = x["caretaker"]
        caretaker = bool(ck and ck["sid"] == sid and t < ck["until"])
        if action == "crew_look":
            if not self._can_at(cr, sid, "profile", t):
                raise ValueError(self._right_msg(cr, x, "profile", "change the emblem"))
            if self._hidden(cid, "look", t):
                raise ValueError(f'the server team removed the emblem of {cr["name"]}')
            shape, glyph, c1, c2 = params.get("shape"), params.get("glyph"), params.get("c1"), params.get("c2")
            if shape not in SHAPES:
                raise ValueError("pick a shape")
            if glyph not in GLYPHS:
                raise ValueError("pick a symbol")
            if not all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 16 for v in (c1, c2)):
                raise ValueError("pick two colours")
            if not pair_ok(c1, c2):
                raise ValueError("those two colours are too alike: pick another pair")
            if not self._lim_ok(x, sid, day, False, A):
                raise ValueError("enough edits for today: try again tomorrow")
            return dict(base, type="crew_look", crew=cid, shape=shape, glyph=glyph, c1=c1, c2=c2), \
                f'emblem of {cr["name"]} saved'
        if action == "crew_text":
            field = params.get("field")
            if field not in ("desc", "rules", "notice"):
                raise ValueError("pick the description, the house rules or the notice")
            perm = "notice" if field == "notice" else "profile"
            if not self._can_at(cr, sid, perm, t):
                raise ValueError(self._right_msg(cr, x, perm, "write the notice" if field == "notice" else "change the crew texts"))
            label = {"desc": "description", "rules": "house rules", "notice": "notice"}[field]
            if self._hidden(cid, field, t):
                raise ValueError(f'the server team removed the {label} of {cr["name"]}')
            text = clean_text(params.get("text"), field)
            if not self._lim_ok(x, sid, day, True, A):
                raise ValueError("enough text saves for today: try again tomorrow")
            return dict(base, type="crew_text", crew=cid, field=field, text=text), \
                (f'{label} of {cr["name"]} saved' if text else f'{label} of {cr["name"]} cleared')
        if action == "crew_profile":
            if not self._can_at(cr, sid, "profile", t):
                raise ValueError(self._right_msg(cr, x, "profile", "change the crew profile"))
            cur = x["profile"]
            specs = params.get("specs", cur["specs"])
            langs = params.get("langs", cur["langs"])
            focus = params.get("focus", cur["focus"])
            tone = params.get("tone", cur["tone"])
            ids = [s for s, _ in SPECS]
            if not isinstance(specs, list) or not all(s in ids for s in specs) or len(set(specs)) > 3:
                raise ValueError("pick up to 3 of the listed styles")
            if not isinstance(langs, list) or not all(lg in LANGS for lg in langs) or len(set(langs)) > 3:
                raise ValueError("pick up to 3 languages")
            if tone not in ("",) + TONES:
                raise ValueError("pick a tone")
            focus = clean_text(focus if isinstance(focus, str) else "", "focus", self._names_for(sid, cid))
            if not self._lim_ok(x, sid, day, False, A):
                raise ValueError("enough edits for today: try again tomorrow")
            return dict(base, type="crew_profile", crew=cid, specs=[s for s in ids if s in specs], focus=focus,
                        langs=[lg for lg in LANGS if lg in langs], tone=tone), f'profile of {cr["name"]} saved'
        if action == "crew_rename":
            if cr.get("owner") != sid or caretaker:
                raise ValueError(f'only the Founder of {cr["name"]} can rename it')
            if not x["hidden_name"] and x["renamed_t"] is not None and t - x["renamed_t"] < _num(A["rename_days"], 30) * DAY_S:
                raise ValueError(f'a crew can be renamed once in {_int(A["rename_days"], 30)} days: again from '
                                 f'{self._day(x["renamed_t"] + _num(A["rename_days"], 30) * DAY_S)}')
            name = clean_name_v2(params.get("name"))
            tag = clean_tag_v2(params.get("tag", cr.get("tag", "")))
            if (name, tag) == (cr.get("name"), cr.get("tag")):
                raise ValueError("that is the name already")
            self._name_rules(name, tag, sid, t, own=cid)
            return dict(base, type="crew_rename", crew=cid, name=name, tag=tag, old_name=cr.get("name", ""),
                        old_tag=cr.get("tag", "")), \
                f'{cr["name"]} is now {name}' + (f' [{tag}]' if tag else "") + \
                (f'. The old name stays yours for {_int(A["name_hold_days"], 30)} days' if not x["hidden_name"] else "")
        if action == "crew_setup":
            if cr.get("owner") != sid or caretaker:
                raise ValueError(f'only the Founder of {cr["name"]} can change the ranks')
            st = x["setup"]
            titles = params.get("titles", st["titles"])
            if not isinstance(titles, dict) or len(titles) > 5 or not all(k in RANKS[1:] for k in titles):
                raise ValueError("titles are for founder, leader, officer, recruiter and member")
            names = self._names_for(sid, cid)
            clean = {}
            for k in RANKS[1:]:
                if k in titles:
                    v = clean_text(titles[k] if isinstance(titles[k], str) else "", "rank_title", names)
                    if v:
                        clean[k] = v
            vals = {k: params.get(k, st[k] if st[k] is not None else
                                   (self._trial_days(x, t) if k == "trial_days" else self._trial_auto(x, t)))
                    for k in ("members_events", "recruiters_review", "trial_days", "trial_auto", "prize_share")}
            if not all(isinstance(vals[k], bool) for k in ("members_events", "recruiters_review", "trial_auto")):
                raise ValueError("pick on or off")
            if vals["trial_days"] not in TRIAL_CHOICES or isinstance(vals["trial_days"], bool):
                raise ValueError("Trial lasts 0, 3, 7 or 14 days")
            if vals["prize_share"] not in SHARES:
                raise ValueError("prize sharing is split or top")
            return dict(base, type="crew_setup", crew=cid, titles=clean, **vals), f'ranks of {cr["name"]} saved'
        if action in ("crew_role", "crew_lead"):
            want = _collapse(params.get("to"))
            hits = [sd for sd in (cr.get("members") or {}) if sd != sid and _collapse(self._name(sd)) == want]
            if len(hits) != 1:
                raise ValueError("pick a member of your crew")
            to = hits[0]
            if action == "crew_lead":
                if cr.get("owner") != sid or caretaker:
                    raise ValueError(f'only the Founder of {cr["name"]} can hand it over')
                if x["ranks"].get(to, 1) < 1:
                    raise ValueError(f'{self._name(to)} is still Trial')
                if t - x["joined"].get(to, t) < 3 * DAY_S:
                    raise ValueError(f'{self._name(to)} joined less than 3 days ago')
                if x["transfer_t"] is not None and t - x["transfer_t"] < _num(A["transfer_every_days"], 7) * DAY_S:
                    raise ValueError(f'{cr["name"]} changed its Founder less than 7 days ago')
                return dict(base, type="crew_lead", crew=cid, to=to), \
                    f'{self._name(to)} is the Founder of {cr["name"]} now. You are a Leader'
            role = params.get("role")
            if role not in RANKS[:5]:
                raise ValueError("pick a rank")
            r, old, new = x["ranks"].get(sid, 1), x["ranks"].get(to, 1), RANKS.index(role)
            if not self._can_at(cr, sid, "promote", t):
                raise ValueError(self._right_msg(cr, x, "promote", "change ranks"))
            if old >= r:
                raise ValueError(f'{self._name(to)} has your rank or a higher one')
            if new >= r:
                raise ValueError(f'you can give at most the rank {self._title(x, r - 1)}')
            if new == old:
                raise ValueError(f'{self._name(to)} is {self._title(x, old)} already')
            if x["rank_day"].get(day, 0) >= _int(A["rank_changes_per_day"], 20):
                raise ValueError("enough rank changes for today")
            return dict(base, type="crew_role", crew=cid, to=to, role=role), \
                f'{self._name(to)} is {self._title(x, new)} of {cr["name"]} now'
        if action == "crew_review":
            if not self._can_at(cr, sid, "review", t):
                raise ValueError(self._right_msg(cr, x, "review", "answer applications"))
            ok = params.get("ok")
            if not isinstance(ok, bool):
                raise ValueError("accept or decline")
            apps = self._val("crew_apps") or {}
            want = _collapse(params.get("to"))
            hits = [sd for sd, a in (apps.items() if isinstance(apps, dict) else ())
                    if isinstance(a, dict) and a.get("state") == "pending" and a.get("crew") == cid
                    and _collapse(self._name(sd)) == want]
            if len(hits) != 1:
                raise ValueError("pick a driver who applied to your crew")
            to = hits[0]
            if ok and len(cr.get("members") or {}) >= self._max_members():
                raise ValueError("full")
            if ok:
                d = self._trial_days(x, t)
                return dict(base, type="crew_review", crew=cid, to=to, ok=True), \
                    f'{self._name(to)} joins {cr["name"]}' + (" as Trial" if d > 0 else "")
            return dict(base, type="crew_review", crew=cid, to=to, ok=False), \
                f'the application of {self._name(to)} is declined'
        raise ValueError("unknown action")

    def _name_rules(self, name, tag, sid, t, own=None):
        """check_action only (A1): reserved words, other drivers' names, then the ledger-state skeleton rules."""
        if reserved_name(name):
            raise ValueError("that name is kept for the server team")
        own_name = _collapse(self._name(sid))
        low = _collapse(name)
        for sd, p in (self.people or {}).items():
            if sd == sid or not isinstance(p, dict) or not p.get("name_ts", True):
                continue
            nm = _collapse(p.get("driver"))
            if len(nm) >= 4 and nm != own_name and re.search(r"(?<![a-z0-9])" + re.escape(nm) + r"(?![a-z0-9])", low):
                raise ValueError("leave other drivers' names out of the crew name")
        why = self.name_free(name, tag, sid, t, own=own)
        if why:
            raise ValueError(why)

    def _check_v1(self, cr, sid, action, params, t):
        A = self._A(t)
        if not A["enabled"]:
            return {}
        roles = _part_on(A, "roles")
        out = {}
        if action == "crew_create":
            if not roles:
                return {}
            w = self._p(sid)
            gap = _num(A["found_every_days"], 7) * DAY_S
            if w["found"] is not None and t - w["found"] < gap:
                raise ValueError(f'you founded a crew less than {_int(A["found_every_days"], 7)} days ago: '
                                 f'again from {self._day(w["found"] + gap)}')
            name = clean_name_v2(params.get("name"))
            tag = clean_tag_v2(params.get("tag"))
            self._name_rules(name, tag, sid, t)
            return {"name": name, "tag": tag}
        if not isinstance(cr, dict):
            return {}
        x = self._c(cr)
        ck = x["caretaker"]
        caretaker = bool(ck and ck["sid"] == sid and t < ck["until"])
        if action == "crew_rules":
            if roles and not self._can_at(cr, sid, "access", t):
                raise ValueError(self._right_msg(cr, x, "access", "change who can join")
                                 if not caretaker else "a caretaker Founder cannot change who can join yet")
            if "review" in params:
                if not isinstance(params["review"], bool):
                    raise ValueError("review is on or off")
                out["review"] = params["review"]
            return out
        if action == "crew_join":
            if roles:
                w = self._p(sid)
                lim, span = _int(A["joins_per_30_days"], 2), 30 * DAY_S
                recent = sorted(j for j in w["joins"] if t - j < span)
                if len(recent) >= lim:
                    raise ValueError(f'you joined {lim} crews in the last 30 days: you can join again on '
                                     f'{self._day(recent[-lim] + span)}')
                dec = x["declined"].get(sid)
                if dec is not None and t - dec < 7 * DAY_S:
                    raise ValueError(f'{cr["name"]} declined your application: you can apply again on {self._day(dec + 7 * DAY_S)}')
            note = params.get("note")
            if isinstance(note, str) and note.strip():
                out["note"] = clean_text(note, "note")
            return out
        if action == "crew_invite":
            if not roles:
                return {}
            if not self._can_at(cr, sid, "invite", t):
                raise ValueError(self._right_msg(cr, x, "invite", "invite"))
            want = _collapse(params.get("to"))
            hits = [sd for sd, p in (self.people or {}).items()
                    if isinstance(p, dict) and p.get("name_ts", True) and _collapse(p.get("driver")) == want]
            if len(hits) == 1:
                to = hits[0]
                pref = self.pref(to)
                if pref["invites"] == "none" or cr["id"] in pref["block"]:
                    raise ValueError("this driver does not take crew invites right now")
                last = x["inv_log"].get(to)
                exp = (last + self._invite_s()) if last is not None else None
                gap = _num(A["invite_repeat_days"], 14) * DAY_S
                if exp is not None and t > exp and t - exp < gap and to not in (cr.get("members") or {}):
                    raise ValueError(f'you can invite {self._name(to)} again from {self._day(exp + gap)}')
            if x["inv_day"].get(self._day(t), 0) >= _int(A["invites_per_day"], 10):
                raise ValueError(f'{_int(A["invites_per_day"], 10)} invites a day per crew at most')
            return {}
        if action == "crew_kick":
            if not roles:
                return {}
            want = _collapse(params.get("to"))
            hits = [sd for sd in (cr.get("members") or {}) if sd != sid and _collapse(self._name(sd)) == want]
            to = hits[0] if len(hits) == 1 else None
            if not self._can_at(cr, sid, "kick", t):
                raise ValueError(self._right_msg(cr, x, "kick", "remove members"))
            if to is not None and not self._can_at(cr, sid, "kick", t, to):
                if caretaker and x["joined"].get(to, 0.0) < x["joined"].get(sid, 0.0):
                    raise ValueError("a caretaker Founder cannot remove members who joined before them yet")
                raise ValueError("you can only remove members of a lower rank")
            return {}
        if action == "crew_leave":
            if not roles or cr.get("owner") != sid:
                return {}
            nxt = self._v2_next(cr, x, exclude=sid)
            if nxt is None:
                return {}
            if "successor" in params:
                if _collapse(params.get("successor")) != _collapse(self._name(nxt)):
                    raise ValueError(f"the next Founder changed: {self._name(nxt)}. Leave again to confirm")
                return {}
            first = next((sd for sd in (cr.get("members") or {}) if sd != sid), None)
            if first != nxt:
                raise ValueError(f"Founders leave on the website or in app 6.2: {self._name(nxt)} would become Founder")
            return {}
        return {}


def check(cbook, c, sid, p, action, params, base, ctx=None):
    """check_action for the 10 KINDS -> (ledger entry, message); ValueError(player message)."""
    if cbook is None or getattr(cbook, "failed", False):
        raise ValueError("crew settings are not open yet")
    if action not in KINDS:
        raise ValueError("unknown action")
    base = dict(base) if isinstance(base, dict) else {}
    t = _num(base.get("t"), 0) or (cbook.cur_t or 0.0)
    return cbook._check(c, sid, p, action, params if isinstance(params, dict) else {}, base, float(t))


def check_v1(cbook, cr, sid, action, params, t):
    """The v2 checks on the 1.0 crew kinds (rights, caps, successor; ValueError(player message)). Returns the extra
    keys for the entry: {"name", "tag"} for crew_create after roles_from (the v2-cleaned name: the engine then skips its
    1.0 name filter), {"review"} for crew_rules, {"note"} for crew_join; {} otherwise. Off = {} and no check."""
    if cbook is None or getattr(cbook, "failed", False):
        return {}
    return cbook._check_v1(cr, sid, action, params if isinstance(params, dict) else {}, float(t))


# ---------------------------------------------------------------- reports (home only, never exported)
def reports_rows(cbook, now, days=30):
    """Crews by the number of distinct established reporters in the last `days` days: reasons, counts, a 7-day trend
    and the last date. Never who reported."""
    if cbook is None:
        return []
    by = {}
    for r in cbook.reports:
        if now - r["t"] > days * DAY_S:
            continue
        if not cbook.established(r["sid"], cbook._day(r["t"]), r["t"]):
            continue
        b = by.setdefault(r["crew"], {"who": set(), "why": {}, "n7": 0, "p7": 0, "last": 0.0})
        b["who"].add(r["sid"])
        b["why"][r["why"]] = b["why"].get(r["why"], 0) + 1
        age = now - r["t"]
        slot = "n7" if age <= 7 * DAY_S else ("p7" if age <= 14 * DAY_S else "old")
        b[slot] = b.get(slot, 0) + 1
        b["last"] = max(b["last"], r["t"])
    rows = []
    for cid, b in by.items():
        cr = cbook.crews.get(cid) or {}
        rows.append({"crew": cr.get("name", cid), "id": cid, "reporters": len(b["who"]),
                     "reasons": ", ".join(f"{k} {v}" for k, v in sorted(b["why"].items())),
                     "trend": b["n7"] - b["p7"], "last": cbook._day(b["last"])})
    return sorted(rows, key=lambda r: (-r["reporters"], r["crew"].lower(), r["id"]))


def _main(argv):
    if not argv or argv[0] != "reports":
        print("usage: python evo_crews.py reports [--days 30]")
        return 2
    days = 30
    if "--days" in argv:
        i = argv.index("--days")
        days = max(1, _int(argv[i + 1] if i + 1 < len(argv) else 30, 30))
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import evo_career as ec                        # the engine next to this file (home); reads its own files
    now = time.time()
    result = ec.compute(ec.all_entries(), ec.config(), now=now)
    rows = reports_rows(result.get("crew_book"), now, days)
    if not rows:
        print(f"no crew reports from established drivers in the last {days} days")
        return 0
    for r in rows:
        print(f'{r["reporters"]:>3} reporters  {r["crew"][:24]:<24} {r["id"]}  {r["reasons"]}  '
              f'7-day trend {r["trend"]:+d}  last {r["last"]}')
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
