"""EVO Challenges 2.0 (6.2): the Book of every challenge row (CHALLENGES2_SPEC 10.4, INTEGRATION_62 F1, F8, F10, K50).

2026-12-20 (6.2). One object for every challenge:
  generated   the Route of the Day board (contract slot 1), two personal picks a day (no money), ch_prefs
  community   the weekly Together goal (frozen inputs at the week start, minted pay on S metrics)
  emergent    S1 record bounties (minted bounty and defended pay, ch_fund top-ups), S2 answer back, the Pioneer laurel
  player      route, time and count challenges with an escrowed prize (modes first and best), the time duel (stakes)
  events      the crew formats of Crews 2.0 through ctx.crews (meet, drift, cruise, race, record, counter, goal, vs)
Money only on server truth, every flow traced with ctx.award(); the arrival rule of C2 1.3 (due = max(ts, seen), one
settlement queue, closed is closed); rivals (C2 owns them; P2 reads Book.rivals).

Pure and deterministic: stdlib only, no file or network I/O (the `__main__ --report` is the one exception: home,
off-hours), no clock reads (every time is passed in; `now` only in the last advance and in the exports). The engine
loads it with _mod62("evo_challenges") and calls the Book only through its _c2 wrapper (C2 1.8).
"""
import array
import bisect
import collections
import datetime
import hashlib
import heapq
import json
import math
import re
import sys
from fractions import Fraction

KINDS = ("ch_create", "ch_cancel", "ch_enter", "ch_leave", "ch_accept", "ch_decline", "ch_rsvp", "ch_fund", "ch_prefs",
         "ch_roster")
SYSTEM_KINDS = ("ch_att",)
LATER_KINDS = ("ch_confirm", "ch_vote")                          # frozen names, not registered in the core
CATS = ("individual", "social", "crew", "economic", "community")
FMTS = ("contract", "weekly", "pick", "goal", "bounty", "answer", "route", "time", "count", "duel",
        "meet", "drift", "cruise", "race", "record", "counter", "vs")      # crew "goal" = fmt goal, owner crew
LATER_FMTS = ("rematch", "mark", "shift")
PARTS = ("generated", "emergent", "player", "community", "events", "money")
FACT_IDS = ("ch_played_mine", "ch_retaken", "ch_defended", "ch_answered", "ch_together", "ch_day_fastest",
            "ch_pioneer", "ch_duels_won", "ch_picks")             # C2 8.5 badge metrics (K50)
FACT_PART = {"ch_picks": "generated", "ch_day_fastest": "generated", "ch_pioneer": "emergent",
             "ch_retaken": "emergent", "ch_defended": "emergent", "ch_answered": "emergent",
             "ch_together": "community", "ch_played_mine": "player", "ch_duels_won": "player"}
S_METRICS = ("finishes", "routes", "pbs", "race_finishes", "wins")              # server truth (S): may move money
C_METRICS = ("drag_wins", "jobs", "deliveries", "taxi_rides", "convoys", "cells")  # app data (C): points only
ROUTE_KINDS = ("TIMEATTACK", "SPRINT", "DRIFT", "CHECKPOINT", "RACE")
KIND_NAMES = {"TIMEATTACK": "Time Attack", "SPRINT": "Sprint", "DRIFT": "Drift", "CHECKPOINT": "Checkpoint",
              "RACE": "Race"}                                    # = evo_career.KIND_NAMES (route names without a name)
PLAYER_FMTS = ("route", "time", "count", "duel")
CREW_FMTS = ("meet", "drift", "cruise", "race", "record", "counter", "goal", "vs")
POS_FMTS = ("meet", "drift", "cruise")                           # decided by presence (ch_att)
RESERVED_KEYS = ("with_me", "no_dnf", "class", "fee")            # 6.2.x keys on player rows
CREW_ONLY_KEYS = ("vs", "n", "crews", "wps", "per_head")         # crew keys refused on player rows (3.1)
TOGETHER_METRICS = ("finishes", "routes", "races", "pbs", "deliveries", "drift_days")
TPL_CAT = {"pb": "individual", "medal": "individual", "fresh": "individual", "routes": "individual",
           "cells": "individual", "race": "social", "rival": "social", "event": "social", "drift": "social",
           "crew_act": "crew", "jobs": "economic", "goal": "community"}
TIERS = ("bronze", "silver", "gold")
METRIC_WORDS = {"finishes": "route finishes", "routes": "different routes", "races": "race finishes",
                "pbs": "personal bests", "deliveries": "deliveries", "drift_days": "drift days",
                "race_finishes": "race finishes", "wins": "race wins", "drag_wins": "drag wins", "jobs": "jobs",
                "taxi_rides": "taxi rides", "convoys": "convoys", "cells": "map cells"}
WHY_LEVEL = "money from your 3rd day with a finished route or race"
CH_RE = re.compile(r"^(em_)?[0-9a-f]{10}$")
ROUTE_RE = re.compile(r"^([A-Z]{2,12}):([A-Za-z0-9_\-]{1,40})$")             # the KIND:aid part of CREW_REQ_RE
STEAM_RE = re.compile(r"^7656119\d{10}$")
KEEP_HIST = 200
KEEP_MY_HIST = 20
PUBLIC_MAX_BYTES = 60000
PRIVATE_MAX_BYTES = 6000
R_WINDOW_S = 60 * 86400                                          # S1 (a): drivers with an on-time best in 60 days
DAY_S = 86400
WEEK_S = 7 * DAY_S

# 2026-12-20 (6.2): the spec's 10.3 JSON lists "emergent", "player", "community" and "events" twice (a part switch and
# a block of numbers; JSON keeps the last). Here each of those four blocks carries its switch as "on". A config layer
# or a dated row may still write the switch as a plain bool ({"from": ..., "player": false}, the emergency stop of
# C2 A.9): settings() turns `"player": false` into `"player": {"on": false}` before merging.
BLOCK_PARTS = ("emergent", "player", "community", "events")
_PREF_D = {"len": "any", "rivals": True, "public": True, "invites": "anyone"}     # the scalar prefs' defaults
# 2026-12-20 (6.2): the pick templates each kind of line can move (every counter a template reads changes only with
# its own kind of line, which then checks it)
_PICK_EVENTS = {"run": {"pb", "medal", "fresh", "routes"}, "race": {"race", "rival"}, "duel": {"rival"},
                "job": {"jobs"}, "cells": {"cells"}, "goal": {"goal"}, "event": {"event", "crew_act"}}
DEFAULTS = {
    "_note": "Challenges 2.0 (6.2). start = local time from which anything opens, is decided or paid (empty = never). "
             "Before start, enabled=false or a missing module = 6.1 byte for byte. After start there is no master off: "
             "stop parts or money with a dated changes row. Never print the salt.",
    "enabled": False, "start": "", "salt": "1",
    "generated": False, "money": True,
    "grace_s": 600, "minted_week_money": 3000,
    "rotd": {"board_max": 20, "laurel_min": 2},
    "picks": {"per_day": 2, "money": 0, "xp": 0, "mix_days": 14, "pb_step_pct": 1, "route_days": 60, "starter_days": 28,
              "weights": {"pb": 3, "medal": 2, "fresh": 2, "routes": 1, "cells": 1, "race": 2, "rival": 2, "event": 2,
                          "crew_act": 2, "jobs": 2, "goal": 1, "drift": 2, "sponsor": 0, "hot": 0}},
    "community": {"on": False, "start": "", "money": 500, "xp": 0, "min_contributors": 3, "growth_pct": 110,
                  "max_mult": 2, "active_days": 28,
                  "metrics": {"finishes": {"weight": 2, "per_head": 5, "min": 3},
                              "routes": {"weight": 1, "per_head": 2, "min": 2},
                              "races": {"weight": 1, "per_head": 2, "min": 1},
                              "pbs": {"weight": 1, "per_head": 2, "min": 2},
                              "deliveries": {"weight": 0, "per_head": 3, "min": 2},
                              "drift_days": {"weight": 0, "per_head": 1, "min": 1}}},
    "emergent": {"on": False, "start": "", "r_min": 3, "kinds": ["TIMEATTACK"], "days": 7, "openings_route_day": 2,
                 "margin_ms": 100, "margin_permille": 1, "contender_pct": 105,
                 "bounty": 200, "bounty_per_try": 50, "bounty_cap": 400, "xp": 0,
                 "defended_each": 50, "defended_min": 2, "defended_cap": 300, "defended_route_days": 30,
                 "defended_week": 2, "minted_day": 2, "minted_week": 6,
                 "fund": [500, 5000], "pot_max": 10000, "answer_hours": 48, "personal_max": 2, "cold_start": True},
    "rivals": {"days": 30, "min_score": 4, "max": 3},
    "player": {"on": False, "prize": [500, 10000], "stake": [500, 10000],
               "window_min": 30, "duel_window_min": 60, "window_days": 7, "ahead_days": 7,
               "open_max": 2, "make_week": 5, "entries_max": 3, "winners_max": 10, "invite_max": 5,
               "money_wins_day": 3, "pair_wins_day": 3, "pair_net_7d": 10000, "recv_net_7d": 20000,
               "duel": {"offers_day": 5, "pair_day": 2, "accept_h": 24, "accept_end_min": 30},
               "invite_toasts_day": 3, "list_max": 10, "per_maker": 1, "stale_days": 3, "new_hours": 24,
               "title": [3, 40]},
    "events": {"on": False, "decide_s": 600, "race_after_s": 1800, "early_s": 300, "meet_r": 100, "drift_r": 200,
               "wp_r": 60, "track_s": 60, "drift_kmh": 20, "drift_posts": 5, "drift_need": 10, "lines_max": 2,
               "online_age_s": 300, "live_max": 10, "show_min": 60, "remind_min": 10, "list_max": 50, "map_max": 2,
               "keep_h": 24, "checkin_before_s": 900,
               "formats": ["meet", "drift", "cruise", "race", "record", "counter", "goal", "vs"],
               "scopes": ["crew", "open", "crews"],
               "money_metrics": ["finishes", "routes", "pbs", "race_finishes", "wins"]},
    "budget": {"public_min": 2, "public_max": 6, "per_online": 5, "export_open": 8, "export_list": 30,
               "toast_public_min": 20, "toasts_public_session": 3},
    "later": {"race_duel": False, "drag_duel": False, "rematch": False, "fees": False, "with_me": False,
              "no_dnf": False, "class": False, "shifts": False, "marks": False, "hot": False, "drag_vs": False,
              "confirm_vote": False, "pick_week": False, "influence_board": False, "events_page": False,
              "ics": False, "digest": False},
    "mod": {"hide": [], "void": [], "no_make": []},
    "changes": [],
}

# bounds per dotted key (lo, hi); a number without a row here keeps 0..10,000,000
_BOUNDS = {
    "grace_s": (0, 3600), "minted_week_money": (0, 100000),
    "rotd.board_max": (1, 50), "rotd.laurel_min": (1, 20),
    "picks.per_day": (0, 2), "picks.money": (0, 0), "picks.xp": (0, 100), "picks.mix_days": (1, 60),
    "picks.pb_step_pct": (0, 10), "picks.route_days": (1, 365), "picks.starter_days": (1, 365),
    "community.money": (0, 2000), "community.xp": (0, 100), "community.min_contributors": (1, 50),
    "community.growth_pct": (50, 300), "community.max_mult": (1, 10), "community.active_days": (1, 90),
    "emergent.r_min": (1, 50), "emergent.days": (1, 30), "emergent.openings_route_day": (0, 10),
    "emergent.margin_ms": (0, 10000), "emergent.margin_permille": (0, 100), "emergent.contender_pct": (100, 200),
    "emergent.bounty": (0, 400), "emergent.bounty_per_try": (0, 400), "emergent.bounty_cap": (0, 400),
    "emergent.xp": (0, 100), "emergent.defended_each": (0, 400), "emergent.defended_min": (1, 50),
    "emergent.defended_cap": (0, 400), "emergent.defended_route_days": (1, 365), "emergent.defended_week": (0, 50),
    "emergent.minted_day": (0, 50), "emergent.minted_week": (0, 100), "emergent.pot_max": (0, 100000),
    "emergent.answer_hours": (1, 336), "emergent.personal_max": (0, 10),
    "rivals.days": (1, 365), "rivals.min_score": (1, 1000), "rivals.max": (0, 10),
    "player.window_min": (5, 10080), "player.duel_window_min": (5, 10080), "player.window_days": (1, 30),
    "player.ahead_days": (0, 30), "player.open_max": (0, 50), "player.make_week": (0, 200),
    "player.entries_max": (0, 50), "player.winners_max": (1, 50), "player.invite_max": (0, 20),
    "player.money_wins_day": (0, 100), "player.pair_wins_day": (0, 100), "player.pair_net_7d": (0, 10000000),
    "player.recv_net_7d": (0, 10000000), "player.duel.offers_day": (0, 100), "player.duel.pair_day": (0, 100),
    "player.duel.accept_h": (1, 168), "player.duel.accept_end_min": (0, 1440), "player.invite_toasts_day": (0, 100),
    "player.list_max": (0, 50), "player.per_maker": (1, 10), "player.stale_days": (1, 30),
    "player.new_hours": (1, 168),
    "events.decide_s": (60, 7200), "events.race_after_s": (0, 14400), "events.early_s": (0, 3600),
    "events.meet_r": (10, 2000), "events.drift_r": (10, 2000), "events.wp_r": (10, 1000), "events.track_s": (0, 600),
    "events.drift_kmh": (0, 300), "events.drift_posts": (1, 60), "events.drift_need": (1, 600),
    "events.lines_max": (1, 10), "events.online_age_s": (30, 3600), "events.live_max": (1, 50),
    "events.show_min": (0, 1440), "events.remind_min": (0, 1440), "events.list_max": (1, 200),
    "events.map_max": (0, 10), "events.keep_h": (1, 168), "events.checkin_before_s": (0, 7200),
    "budget.public_min": (0, 20), "budget.public_max": (0, 20), "budget.per_online": (1, 50),
    "budget.export_open": (0, 20), "budget.export_list": (0, 100), "budget.toast_public_min": (0, 240),
    "budget.toasts_public_session": (0, 20),
}
_PAIRS = {"emergent.fund": (0, 100000), "player.prize": (0, 100000), "player.stake": (0, 100000),
          "player.title": (1, 60)}
_ENUM_LISTS = {"emergent.kinds": ROUTE_KINDS, "events.formats": CREW_FMTS, "events.scopes": ("crew", "open", "crews"),
               "events.money_metrics": S_METRICS}
_FROM_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}):(\d{2}):(\d{2}))?$")
# crews2 numbers C2 copies into a crew row's terms at creation when the CrewBook has none (crews2 DEFAULTS_V2)
CREW_FALLBACK = {"attend": 200, "counter_factor": Fraction(6, 5),
                 "goal_min": {"finishes": 5, "routes": 2, "pbs": 2, "race_finishes": 2, "wins": 1, "drag_wins": 2,
                              "jobs": 3, "deliveries": 3, "taxi_rides": 3, "convoys": 1, "cells": 150},
                 "points": [10, 8, 6, 5, 4, 3, 2, 1]}


# ---------------------------------------------------------------- time and number helpers (the engine's rules, no clock)
def _cfg_epoch(s):
    """A config time "YYYY-MM-DD HH:MM:SS" (or "YYYY-MM-DD" = 00:00:00), local time -> epoch; else None. The engine's
    _epoch rule (naive datetime = local time, DST-safe)."""
    m = _FROM_RE.match(s.strip()) if isinstance(s, str) else None
    if not m:
        return None
    try:
        y, mo, d, hh, mi, ss = (int(x) if x is not None else 0 for x in m.groups())
        return datetime.datetime(y, mo, d, hh, mi, ss).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _ts_epoch(ts):
    """A ledger/journal ts ("YYYY-MM-DD HH:MM:SS...") -> epoch; 0.0 when broken (the engine's _epoch)."""
    s = str(ts or "")
    try:
        return datetime.datetime(int(s[0:4]), int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]),
                                 int(s[17:19])).timestamp()
    except (ValueError, IndexError, OverflowError, OSError):
        return 0.0


def _ts_of(t):
    """Epoch -> "YYYY-MM-DD HH:MM:SS" local (the engine's now_ts)."""
    return datetime.datetime.fromtimestamp(float(t)).strftime("%Y-%m-%d %H:%M:%S")


def _hm_of(t):
    return datetime.datetime.fromtimestamp(float(t)).strftime("%Y-%m-%d %H:%M")


def _day_of(t):
    return datetime.datetime.fromtimestamp(float(t)).strftime("%Y-%m-%d")


def _day_add(day, n):
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=n)).isoformat()


def _day_end(day):
    """Epoch of the local midnight that ends `day` (the engine's day_end_epoch)."""
    d = datetime.date.fromisoformat(day) + datetime.timedelta(days=1)
    return int(datetime.datetime.combine(d, datetime.time()).timestamp())


def _day_start(day):
    return int(datetime.datetime.combine(datetime.date.fromisoformat(day), datetime.time()).timestamp())


def _week_of(day):
    d = datetime.date.fromisoformat(str(day)[:10])
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


def _week_label(week):
    y, w, _ = datetime.date.fromisoformat(week).isocalendar()
    return f"{y}-W{w:02d}"


def _week_end(week):
    return _day_end(_day_add(week, 6))


def _num(v):
    """A finite int/float (never a bool), else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v if math.isfinite(v) else None


def _int(v, default=0):
    if isinstance(v, bool):
        return default
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return default


def _sha(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _pk(sid):
    """The engine's private_key(steam id): the own-page export key (no raw Steam IDs in any export)."""
    return hashlib.sha256(("evo-private:" + str(sid or "").strip()).encode("ascii", "ignore")).hexdigest()[:32]


def _money_text(n):
    return f"€{int(n):,}"


def _lt(ms):
    """A lap time: "4:12.3" (tenths when the time is on a 0.1 s step, else milliseconds)."""
    ms = max(0, int(ms))
    m, rest = divmod(ms, 60000)
    s, milli = divmod(rest, 1000)
    return f"{m}:{s:02d}.{milli // 100}" if milli % 100 == 0 else f"{m}:{s:02d}.{milli:03d}"


def _ceil100(x):
    return (int(x) + 99) // 100 * 100


def _collapse(name):
    return re.sub(r"\s+", " ", str(name or "")).strip().lower()


def _route_default(rk):
    kind, _, aid = str(rk).partition(":")
    return f'{KIND_NAMES.get(kind, kind.title())} #{aid[-4:]}'


def _dumps(doc):
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


# ---------------------------------------------------------------- settings (10.3; 2.8 rule 10)
def _norm_layer(layer):
    """One config layer or dated row: a part switch written as a bool becomes {"on": bool} of its block."""
    out = {}
    for k, v in layer.items():
        out[k] = {"on": v} if k in BLOCK_PARTS and isinstance(v, bool) else v
    return out


def _merge(base, layer):
    """Nested objects merge key by key; lists, numbers and strings replace."""
    out = dict(base)
    for k, v in layer.items():
        if k in ("from", "changes", "_note"):
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _bound(raw, schema=DEFAULTS, path=""):
    """Every key of the schema, bounded; unknown keys dropped (mod and changes are handled by settings)."""
    out = {}
    for k, dv in schema.items():
        key = path + k
        v = raw.get(k, dv) if isinstance(raw, dict) else dv
        if k in ("changes", "mod", "_note") and not path:
            continue
        if isinstance(dv, bool):
            out[k] = v if isinstance(v, bool) else dv
        elif isinstance(dv, int):
            n = _num(v)
            lo, hi = _BOUNDS.get(key, (0, 10000000))
            out[k] = dv if n is None else min(hi, max(lo, int(n)))
        elif isinstance(dv, str):
            out[k] = v if isinstance(v, str) else dv
        elif isinstance(dv, dict):
            out[k] = _bound(v if isinstance(v, dict) else {}, dv, key + ".")
        elif isinstance(dv, list) and key in _PAIRS:
            lo, hi = _PAIRS[key]
            if isinstance(v, list) and len(v) == 2 and all(_num(x) is not None for x in v):
                a, b = (min(hi, max(lo, int(x))) for x in v)
                out[k] = [min(a, b), max(a, b)]
            else:
                out[k] = list(dv)
        elif isinstance(dv, list) and key in _ENUM_LISTS:
            ok = _ENUM_LISTS[key]
            vals = [x for x in v if isinstance(x, str) and x in ok] if isinstance(v, list) else list(dv)
            out[k] = list(dict.fromkeys(vals))
        else:
            out[k] = json.loads(json.dumps(dv))
    return out


def _clean_mod(m):
    m = m if isinstance(m, dict) else {}
    hide = sorted({str(x) for x in (m.get("hide") or []) if isinstance(x, str) and CH_RE.match(x)})
    void = []
    for r in m.get("void") or []:
        if isinstance(r, dict) and isinstance(r.get("id"), str) and CH_RE.match(r["id"]):
            t = _cfg_epoch(r.get("from")) if r.get("from") else None
            void.append({"id": r["id"], "from": t, "why": str(r.get("why") or "")[:80]})
    no_make = sorted({str(x) for x in (m.get("no_make") or []) if isinstance(x, str) and x})
    return {"hide": hide, "void": sorted(void, key=lambda r: (r["id"], r["from"] or 0.0)), "no_make": no_make}


def settings(c):
    """The challenges block: DEFAULTS <- career_config.json's block, every number bounded, the 6.2.x `later` keys
    forced off, the dated `changes` rows applied by time. Never raises: a broken block gives the defaults (off).
    Returns a dict with every bounded key plus
      live      the start time parses: the Book folds (nothing opens, is decided or paid before start_t)
      start_t   epoch of `start`, or None
      enabled   the config's `enabled` (exports need it, INTEGRATION 2.4; the fold does not, C2 1.7)
      on(part, t), at(key, t), rules(t)   the values at epoch t (dated rows with from <= t applied)
      part_start {part: first epoch at which the part is on, or None}
      warnings  config warnings for the dashboard and the check script (never the salt)
    Caches: none at module level (2.8 rule 10); the Book keeps its own per compute."""
    warnings = []
    blk = {}
    try:
        blk = c.get("challenges") if isinstance(c, dict) else None
        blk = blk if isinstance(blk, dict) else {}
        user = _norm_layer(blk)
        raw = _merge(DEFAULTS, user)
        rows = []
        for i, r in enumerate(blk.get("changes") if isinstance(blk.get("changes"), list) else ()):
            frm = str(r.get("from")).strip() if isinstance(r, dict) and isinstance(r.get("from"), str) else ""
            t = _cfg_epoch(frm) if len(frm) == 19 else None
            if t is None:
                warnings.append(f"challenges: changes row {i + 1} has no valid from (YYYY-MM-DD HH:MM:SS): ignored")
                continue
            rows.append((t, i, _norm_layer(r)))
        rows.sort(key=lambda x: (x[0], x[1]))
        froms, vals, cur = [], [], raw
        vals.append(_bound(cur))
        for t, i, r in rows:
            if any(k in ("enabled", "start") for k in r):
                warnings.append(f"challenges: changes row {i + 1} sets enabled/start: those keys are not dated (ignored)")
                r = {k: v for k, v in r.items() if k not in ("enabled", "start")}
            cur = _merge(cur, r)
            froms.append(t)
            vals.append(_bound(cur))
        mod = _clean_mod(raw.get("mod"))
        start_raw = raw.get("start") if isinstance(raw.get("start"), str) else ""
        enabled = raw.get("enabled") is True
    except Exception as exc:                                    # never raises: the defaults (off)
        warnings.append(f"challenges: the block could not be read ({type(exc).__name__}): off")
        froms, vals, mod, start_raw, enabled = [], [_bound({})], _clean_mod({}), "", False
    for v in vals:                                              # 6.2.x keys exist at false until their code ships
        for k in v["later"]:
            v["later"][k] = False
    later_raw = blk.get("later") if isinstance(blk, dict) and isinstance(blk.get("later"), dict) else {}
    later_set = sorted(k for k, x in later_raw.items() if x)
    if later_set:
        warnings.append("challenges: later keys are not in this version (kept off): " + ", ".join(later_set[:8]))
    start_t = _cfg_epoch(start_raw) if start_raw else None
    if start_raw and start_t is None:
        warnings.append("challenges: start is not a local time (YYYY-MM-DD HH:MM:SS): challenges stay off")
    if start_t is not None and not enabled:
        warnings.append("challenges: switch parts off with a dated row")
    base = vals[0]

    def rules(t):
        if not froms or t is None:
            return base
        return vals[bisect.bisect_right(froms, float(t))]

    def at(key, t):
        v = rules(t)
        for k in str(key).split("."):
            if not isinstance(v, dict) or k not in v:
                return None
            v = v[k]
        return v

    st_memo = {}

    def on0(part, t):
        if start_t is None or t is None or float(t) < start_t or part not in PARTS:
            return False
        r = rules(t)
        if part in BLOCK_PARTS:
            if r[part].get("on") is not True:
                return False
            st = r[part].get("start")
            if st:
                if st not in st_memo:
                    st_memo[st] = _cfg_epoch(st)
                st_t = st_memo[st]
                if st_t is None or float(t) < st_t:
                    return False
            return True
        return r[part] is True

    # 2026-12-20 (6.2): on() is a step function of t; its steps are the start, the dated rows and the part starts,
    # so it is a table read by bisect (2.9: the fold asks it several times per line)
    steps = []
    if start_t is not None:
        steps = sorted({start_t} | {f for f in froms if f > start_t}
                       | {x for x in (_cfg_epoch(v[p].get("start") or "") for v in vals for p in BLOCK_PARTS
                                      if isinstance(v.get(p), dict))
                          if x is not None and x > start_t})
    table = {part: [on0(part, x) for x in steps] for part in PARTS}

    def on(part, t):
        if not steps or t is None or part not in table:
            return False
        i = bisect.bisect_right(steps, float(t))
        return bool(i) and table[part][i - 1]

    part_start = {part: None for part in PARTS}
    if start_t is not None:
        cands = sorted({start_t} | {f for f in froms if f > start_t}
                       | {x for x in (_cfg_epoch(v[p].get("start") or "") for v in vals for p in ("community", "emergent"))
                          if x is not None and x > start_t})
        for part in PARTS:
            part_start[part] = next((t for t in cands if on0(part, t)), None)
    s = json.loads(json.dumps(base))
    s.update(live=start_t is not None, start_t=start_t, enabled=enabled, start=start_raw, mod=mod, on=on, at=at,
             rules=rules, part_start=part_start, froms=list(froms), warnings=warnings)
    return s


def config_rows(old_c, new_c):
    """--check-config lines for the challenges block (13.2 #15): an undated change of the salt, the pick weights or the
    community metric weights after start; a dated row edited or removed. Never prints the salt itself."""
    out = []
    o = (old_c or {}).get("challenges") if isinstance(old_c, dict) else None
    n = (new_c or {}).get("challenges") if isinstance(new_c, dict) else None
    o, n = (o if isinstance(o, dict) else {}), (n if isinstance(n, dict) else {})
    if str(o.get("salt", "1")) != str(n.get("salt", "1")) and o.get("start"):
        out.append("CHALLENGES SALT CHANGED WITHOUT A DATED ROW (picks and goals would be redrawn)")
    for blk, sub in (("picks", "weights"), ("community", "metrics")):
        a = ((o.get(blk) or {}).get(sub) if isinstance(o.get(blk), dict) else None) or {}
        b = ((n.get(blk) or {}).get(sub) if isinstance(n.get(blk), dict) else None) or {}
        if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True) and o.get("start"):
            out.append(f"CHALLENGES {blk}.{sub} CHANGED WITHOUT A DATED ROW")
    nset = {json.dumps(r, sort_keys=True) for r in (n.get("changes") or []) if isinstance(r, dict)}
    for r in (o.get("changes") or []):
        if isinstance(r, dict) and json.dumps(r, sort_keys=True) not in nset:
            out.append(f"CHALLENGES ROW EDITED OR REMOVED: from {str(r.get('from'))[:19]}")
    return out


# ---------------------------------------------------------------- texts and ids
_PLATE_BLOCK = ("FUCK", "SHIT", "CUNT", "NIGG", "FAG", "NAZI", "HITLER", "KKK", "RAPE", "WHORE", "SLUT", "COCK",
                "DICK", "PUSSY", "PENIS", "1488", "SIEG", "HEIL", "RETARD")      # = evo_career.PLATE_BLOCK
_LINK_RE = re.compile(r"(https?:|www\.|discord\.(gg|com)|\.(com|net|org|gg|io|de|nl|ru|xyz)\b|@)", re.I)


def clean_title(text, cleaner=None):
    """A challenge title (5.8): one line of 3-40 characters. With crews2's module, its clean_text(text, "ch_title")
    (passed as `cleaner`); else the 1.0 rule (PLATE_BLOCK on the flattened upper-case text) plus the link patterns.
    ValueError("pick another title") otherwise."""
    t = " ".join(str(text or "").split())
    if cleaner is not None:
        try:
            t = " ".join(str(cleaner(t, "ch_title")).split())
        except ValueError:
            raise ValueError("pick another title")
    if not 3 <= len(t) <= 40 or any(ord(ch) < 32 for ch in t):
        raise ValueError("pick another title")
    flat = re.sub(r"[^A-Z0-9]", "", t.upper())
    if any(b in flat for b in _PLATE_BLOCK) or _LINK_RE.search(t):
        raise ValueError("pick another title")
    return t


def ch_id(sig):
    """Player and crew rows: sha256 of the ch_create sig, 10 hex (as bet ids are made)."""
    return _sha(sig)[:10]


def em_id(src, anchor, opening_sig):
    return "em_" + _sha("em|" + str(src) + "|" + str(anchor) + "|" + str(opening_sig))[:10]


def pick_id(day, driver_key, slot):
    return "pk_" + _sha(str(day) + "|" + str(driver_key) + "|" + str(slot))[:10]


# ---------------------------------------------------------------- picks (4.3), pure
def _pick_h(cs, day, key, slot, *more):
    return _sha("|".join(["evo-pick", str(cs.get("salt", "1")), str(day), str(key), str(slot)]
                         + [str(m) for m in more]))


def _visible(prefs):
    """All five categories minus `hide`; at least 2 always stay visible (extra hides are ignored)."""
    vis = list(CATS)
    for cat in (prefs.get("hide") or [])[:3]:
        if cat in vis and len(vis) > 2:
            vis.remove(cat)
    return vis


def _medal3(medals):
    """{route key: (gold, silver, bronze) ms} of the well-formed medal_times rows."""
    out = {}
    for rk, times in (medals.items() if isinstance(medals, dict) else ()):
        if isinstance(times, (list, tuple)) and len(times) == 3 and all(_num(x) is not None for x in times):
            out[rk] = tuple(int(x) for x in times)
    return out


_PAYS = {"medal": "the route and the medal pay as usual", "pb": "the route pays as usual",
         "fresh": "a new route pays as usual"}


def _offered(snap, prefs, cs, day, key):
    """{category: [candidates]} of the templates offered to one driver today (4.3's "offered when"). A candidate is
    (template, route key, target ms, count, extra): titles are made only for the chosen ones (_pick_row, 2.9)."""
    pk = cs["picks"]
    w = pk["weights"]
    short = prefs.get("len") == "short"
    banned = snap.get("_banned")
    if banned is None:
        banned = set(snap.get("contract_routes") or ())
    mine = snap.get("mine") or {}
    recs = snap.get("records") or {}
    holders = snap.get("holders") or {}
    recent = snap.get("recent") or {}
    m3 = snap.get("_medal3")
    if m3 is None:
        m3 = _medal3(snap.get("medals"))
    cut = _day_add(day, -pk["route_days"])
    out = {c: [] for c in CATS}
    ind = out["individual"]
    w_medal, w_pb = w.get("medal", 0) > 0, w.get("pb", 0) > 0
    step = 100 - pk["pb_step_pct"]
    for rk in sorted(mine):
        if rk in banned:
            continue
        own = mine[rk]
        nxt = None
        t3 = m3.get(rk)
        if t3 is not None:
            g, s_, b = t3
            tier = 3 if own <= g else 2 if own <= s_ else 1 if own <= b else 0
            if tier < 3:
                tms = (b, s_, g)[tier]
                if tms < own:
                    nxt = (TIERS[tier], tms)
        if nxt and w_medal:
            ind.append(("medal", rk, nxt[1], 0, nxt[0]))
        if w_pb and recent.get(rk, "") >= cut and holders.get(rk) != key:
            tgt = _ceil100(-(-own * step // 100))
            rec = recs.get(rk)
            if (rec is None or tgt > rec) and not (nxt and nxt[1] > tgt) and tgt < own:
                ind.append(("pb", rk, tgt, 0, None))
    if w.get("fresh", 0) > 0:
        for rk in snap.get("routes") or ():
            if rk not in mine and rk not in banned:
                ind.append(("fresh", rk, 0, 0, None))
    known = len(snap.get("routes") or ())
    if known >= 2 and w.get("routes", 0) > 0:
        n = 3 if (not short and known >= 3) else 2
        ind.append(("routes", "", 0, n, {"title": f"Finish {n} different routes today", "pays": "each route pays as usual"}))
    if snap.get("rp") and w.get("cells", 0) > 0:
        ind.append(("cells", "", 0, 20, {"title": "Open 20 new map cells", "pays": "map tiers pay as usual"}))
    if w.get("race", 0) > 0:
        out["social"].append(("race", "", 0, 1, {"title": "Finish a counted race", "pays": "the race pays as usual"}))
    rivals = snap.get("rivals") or []
    if rivals and w.get("rival", 0) > 0:
        rs, rname = rivals[0][0], rivals[0][1]
        out["social"].append(("rival", "", 0, 1, {"rival": rs, "title": f"Race {rname}, or duel them on a time",
                                                  "pays": "the race pays as usual"}))
    evs = snap.get("events") or []
    if evs and w.get("event", 0) > 0:
        ev = evs[0]
        out["social"].append(("event", "", 0, 1, {"ref": ev["id"], "pays": "crew events pay as their crew says",
                                                  "title": (f'Go to [{ev.get("tag") or "crew"}]\'s {ev.get("fmt")} at '
                                                            f'{ev.get("hm")} and check in')[:60]}))
    if snap.get("drift_on") and w.get("drift", 0) > 0:
        out["social"].append(("drift", "", 0, 5, {"title": "5 signed drift runs today", "pays": "no money (a mark)"}))
    act = snap.get("crew_act")
    if act and w.get("crew_act", 0) > 0:
        out["crew"].append(("crew_act", act.get("route") or "", 0, 1,
                            {"ref": act["id"], "title": f'Your crew: {act.get("title") or act.get("fmt")}'[:60],
                             "pays": "as the activity says"}))
    if snap.get("jobs_ok") and w.get("jobs", 0) > 0:
        v = int(_pick_h(cs, day, key, "jobs")[:8], 16) % 3
        kind, n, title = (("delivery", 2, "2 deliveries today"), ("taxi", 1, "A taxi ride today"),
                          ("convoy", 1, "A convoy today"))[v]
        out["economic"].append(("jobs", "", 0, n, {"kind": kind, "title": title, "pays": "jobs pay as usual"}))
    goal = snap.get("goal")
    if goal and not short and w.get("goal", 0) > 0 and _int(goal.get("mine")) < _int(goal.get("min")):
        need = _int(goal["min"]) - _int(goal.get("mine"))
        out["community"].append(("goal", "", 0, _int(goal["min"]),
                                 {"metric": goal["metric"], "pays": "Together pays when the goal is reached",
                                  "title": f'Add {need} {METRIC_WORDS.get(goal["metric"], goal["metric"])} to Together'}))
    return out


def _rk_hash(rk, memo=None):
    """A route key's 64-bit hash (the pick order inside a template mixes it with one salted hash per slot)."""
    if memo is not None and rk in memo:
        return memo[rk]
    v = int(hashlib.sha256(("evo-pick-route|" + rk).encode("utf-8")).hexdigest()[:16], 16)
    if memo is not None:
        memo[rk] = v
    return v


def _choose(cands, cs, day, key, slot, used, prefs, memo=None):
    """A weighted hash pick of a template among the offered ones (picks.weights), then its route: the favourites
    first, in order, else the lowest hash: the route's hash XOR the salted "evo-pick|salt|day|key|slot|tpl" hash
    (one sha256 per slot, 2.9). Never a route already used today."""
    w = cs["picks"]["weights"]
    free = [c for c in cands if not c[1] or c[1] not in used]
    tpls = []
    for c in free:
        if c[0] not in tpls and w.get(c[0], 0) > 0:
            tpls.append(c[0])
    if not tpls:
        return None
    weights = [w[t] for t in tpls]
    x = int(_pick_h(cs, day, key, slot, "tpl")[:12], 16) % sum(weights)
    tpl = tpls[-1]
    for t, wt in zip(tpls, weights):
        if x < wt:
            tpl = t
            break
        x -= wt
    pool = [c for c in free if c[0] == tpl]
    for f in (prefs.get("fav") or []):
        if isinstance(f, str):
            hit = next((c for c in pool if c[1] == f), None)
            if hit:
                return hit
    if len(pool) == 1:
        return pool[0]
    hs = int(_pick_h(cs, day, key, slot, tpl)[:16], 16)
    return min(pool, key=lambda c: (_rk_hash(c[1], memo) ^ hs, c[1]))


def _pick_row(c, cat, day, key, slot, names=None):
    tpl, rk, tgt, count, ex = c
    ex = ex if isinstance(ex, dict) else {}
    title = ex.get("title")
    if title is None:
        nm = (names or {}).get(rk) or _route_default(rk)
        if tpl == "medal":
            title = f"{str(c[4]).title()} on {nm}: {_lt(tgt)}"
        elif tpl == "pb":
            title = f"Beat {_lt(tgt)} on {nm}"
        else:                                   # fresh: "Finish <route>: you never have"
            title = f"Finish {nm}: you never have"
    row = {"id": pick_id(day, key, slot), "slot": slot, "cat": cat, "tpl": tpl, "title": title[:60],
           "route_key": rk or "", "target_ms": _int(tgt), "count": _int(count), "prog": 0, "done": False,
           "pays": ex.get("pays") or _PAYS.get(tpl, "")}
    for k in ("rival", "ref", "metric", "kind"):
        if ex.get(k):
            row[k] = ex[k]
    return row


def pick_rows(snap, day, driver_key, prefs, cs):
    """4.3: the personal picks of one driver for one day, from the day snapshot (pure). Slot 1 = the first liked
    category with an offer, else the most played of the last 14 days, else individual; slot 2 = discovery on even day
    ordinals, else the next liked or the second most played. Never two picks on one route, never a contract route."""
    if not isinstance(snap, dict) or not isinstance(cs, dict):
        return []
    prefs = prefs if isinstance(prefs, dict) else {}
    n = _int(cs["picks"]["per_day"])
    if n <= 0:
        return []
    offered = _offered(snap, prefs, cs, day, driver_key)
    vis = _visible(prefs)

    def has(c):
        return c in vis and bool(offered.get(c))

    like = [c for c in (prefs.get("like") or []) if c in CATS][:3]
    mix = snap.get("mix") or {}
    played = sorted((c for c in CATS if mix.get(c, 0) > 0), key=lambda c: (-mix[c], CATS.index(c)))
    s1 = next((c for c in like if has(c)), None)
    if s1 is None:
        top = played[0] if played else None
        s1 = top if top and has(top) else ("individual" if has("individual") else next((c for c in vis if has(c)), None))
    if s1 is None:
        return []
    used = set(snap.get("contract_routes") or ())
    memo = snap.get("_rh")
    rows = []
    c1 = _choose(offered[s1], cs, day, driver_key, 1, used, prefs, memo)
    if c1 is None:
        return []
    rows.append(_pick_row(c1, s1, day, driver_key, 1, snap.get("names")))
    if c1[1]:
        used.add(c1[1])
    if n < 2:
        return rows

    def disc():
        cands = [c for c in vis if c != s1 and not mix.get(c, 0) and has(c)]
        return min(cands, key=lambda c: _pick_h(cs, day, driver_key, 2, "disc", c)) if cands else None

    if datetime.date.fromisoformat(day).toordinal() % 2 == 0:
        s2 = disc()
    else:
        s2 = (next((c for c in like if c != s1 and has(c)), None)
              or next((c for c in played if c != s1 and has(c)), None) or disc())
    if s2 is None:
        rest = [c for c in vis if c != s1 and has(c)]
        s2 = min(rest, key=lambda c: _pick_h(cs, day, driver_key, 2, "any", c)) if rest else s1
    c2 = _choose(offered[s2], cs, day, driver_key, 2, used, prefs, memo)
    if c2 is None and s2 != s1:
        c2 = _choose(offered[s1], cs, day, driver_key, 2, used, prefs, memo)
        s2 = s1
    if c2 is not None and not (c2 is c1):
        rows.append(_pick_row(c2, s2, day, driver_key, 2, snap.get("names")))
    return rows


def starter_picks(snap, day, driver_key, cs):
    """4.3 (review #17): a career that starts today gets `fresh` on the route with the most distinct finishers in the
    28 days before the day that is not one of today's contract routes (ties: the lowest hash), and `race`."""
    if not isinstance(snap, dict) or not isinstance(cs, dict) or _int(cs["picks"]["per_day"]) <= 0:
        return []
    banned = set(snap.get("contract_routes") or ())
    names = snap.get("names") or {}
    pop = [(n, rk) for n, rk in (snap.get("popular") or []) if rk not in banned and n > 0]
    rows = []
    if pop:
        best = max(n for n, _ in pop)
        rk = min((rk for n, rk in pop if n == best), key=lambda r: (_pick_h(cs, day, driver_key, 1, "fresh", r), r))
        rows.append(_pick_row(("fresh", rk, 0, 0, {"title": f"Finish {names.get(rk) or _route_default(rk)}",
                                                   "pays": "a new route pays as usual"}), "individual", day, driver_key, 1))
    rows.append(_pick_row(("race", "", 0, 1, {"title": "Finish a counted race", "pays": "the race pays as usual"}),
                          "social", day, driver_key, len(rows) + 1))
    return rows[:_int(cs["picks"]["per_day"])]


def goal_of_week(week, frozen, cs):
    """4.6: the Together goal of one ISO week (pure). The metric is a weighted hash pick ("evo-goal|salt|week") among
    the metrics with weight > 0; N = max(3, active drivers at the week start); target = clamp(ceil(last week's total
    x growth_pct / 100), per_head x N, max_mult x per_head x N). {} when no metric has a weight."""
    if not isinstance(cs, dict):
        return {}
    cm = cs["community"]
    mets = [(m, cm["metrics"][m]) for m in TOGETHER_METRICS if cm["metrics"].get(m, {}).get("weight", 0) > 0]
    if not mets:
        return {}
    frozen = frozen if isinstance(frozen, dict) else {}
    x = int(_sha("evo-goal|" + str(cs.get("salt", "1")) + "|" + str(week))[:12], 16) % sum(v["weight"] for _, v in mets)
    metric, mv = mets[-1]
    for m, v in mets:
        if x < v["weight"]:
            metric, mv = m, v
            break
        x -= v["weight"]
    n = max(3, _int(frozen.get("active")))
    lo = mv["per_head"] * n
    hi = cm["max_mult"] * lo
    last = max(0, _int((frozen.get("last") or {}).get(metric)))
    target = min(hi, max(lo, -(-last * cm["growth_pct"] // 100)))
    trust = "S" if metric in ("finishes", "routes", "races", "pbs") else "C"
    return {"week": week, "label": _week_label(week), "metric": metric, "target": target, "min": mv["min"],
            "per_head": mv["per_head"], "n": n, "money": cm["money"] if trust == "S" else 0,
            "xp": cm["xp"] if trust == "S" else 0, "trust": trust,
            "title": f"{target} {METRIC_WORDS.get(metric, metric)}"}


def open_order(rows, t):
    """5.10: the Open list order. score = 3 (made in the last 24 h and the maker's first public row in 7 days)
    + distinct drive-level drivers who tried it in 7 days + distinct drivers on its route in 7 days - age in whole
    days; ties by id. Rows carry made_t, first_public, tried7 and route7."""
    def score(r):
        age = int(max(0.0, float(t) - float(r.get("made_t") or t)) // DAY_S)
        new = 3 if (r.get("first_public") and float(t) - float(r.get("made_t") or 0) <= _int(r.get("new_s"), DAY_S)) else 0
        return new + _int(r.get("tried7")) + _int(r.get("route7")) - age
    return sorted(rows, key=lambda r: (-score(r), str(r.get("id") or "")))


# ---------------------------------------------------------------- the Book
class Book:
    """Challenges 2.0 state of one compute, rebuilt from the entries every time (nothing is stored between runs).

    The engine calls, through _c2 only: advance(t) before each entry, the fold hooks, seen(e) after each entry and
    advance(now) after the loop; then deadlines(now) and the exports. Every C2 effect of a journal line happens at its
    due time from the settlement queue (C2 1.3); ledger kinds act at the entry's own time."""

    def __init__(self, cs, ctx):
        self.s, self.x = cs, ctx
        self.start_t = cs.get("start_t") if isinstance(cs, dict) else None
        self._faults, self._first_fault, self._ignored = 0, "", 0
        self.heap, self._n = [], 0
        self.clock, self.day, self.week = None, None, None
        self.bests = {}                 # (sid, rk) -> ms: C2's own best view (on-time runs, at due time)
        self.rb = {}                    # rk -> {sid: ms}
        self.rbs = {}                   # rk -> sorted [(ms, sid)] (the same bests, for the passed drivers)
        self.my_rk = {}                 # sid -> route keys with an own best (the picks' "mine")
        self.rec = {}                   # rk -> {"sid", "ms", "t", "ts"}: C2's holder view
        self.pio = {}                   # rk -> {"sid", "ts", "t"}: the first on-time finisher
        self.rlast = {}                 # rk -> {sid: due of the last on-time finish}
        self.first_day = {}             # sid -> first local day with an own journal line
        self.jdays = {}                 # sid -> set of local days with an own run or race finish (texts only)
        self.last_drive = {}            # sid -> due of the last own run or race (Together's N)
        self._ov = {}                   # (sid, rk) -> own best before its first change today (the day snapshot)
        self.snap = {}                  # the current day's snapshot (records, routes, recent, popular)
        self.cnt = {}                   # (sid, day) -> {metric: n}, by the line's local day, 31 days
        self.dayroutes = {}             # (sid, day) -> set of route keys finished that day
        self.wk = {}                    # (week, metric) -> total (Together counts, by the line's ts)
        self.wk_mine = {}               # (week, sid) -> {metric: n}
        self.wk_routes = {}             # (week, sid) -> set of route keys
        self.mix = {}                   # sid -> {day: {cat: n}}
        self.prefs = {}                 # sid -> [(t, day_from, prefs)]
        self.rows = {}                  # id -> open or upcoming row
        self.by_route = {}              # rk -> [ids] of open rows decided by runs on it (not S1/S2 items)
        self.ans = {}                   # (for sid, rk) -> [ids] of open S2 answer items
        self.ans_for = {}               # for sid -> [ids] of open S2 answer items
        self.em_route = {}              # rk -> id of the open S1 item
        self.hist = []                  # closed rows, the last KEEP_HIST
        self.closed = {}                # id -> closed row (late lines read it)
        self.picks = {}                 # (sid, day) -> [pick rows]
        self.rotd = {}                  # day -> the Route of the Day board
        self.goals = {}                 # week -> the Together goal
        # -- engine500 -- the raw rival events moved from one list per pair to four columns per driver: a pass on a busy
        # route makes one event per driver passed, which is most of a big career's memory
        self.rv = {}                    # (a, b) a < b -> {"h": pair hash, "ev": [(t, "duel", winner, w, day)]}
        self.rv_log = {}                # sid -> [times, other (index in rv_ids), weight, 1 won / 2 lost / 0 neither]
        self.rv_ids, self.rv_ix = [], {}            # index -> sid, sid -> index
        self.rv_last = {}               # sid -> time of the last rival event
        self._sorted = None             # -- engine500 -- (result, now, rows, {key: sorted rows}) of the last private()
        self.rvt = {}                   # sid -> the running 30-day table of rivals() (per compute)
        self.laur = {}                  # sid -> [laurel]
        self.facts = {}                 # sid -> {fact id: n}
        self._changed = set()
        self.money = {}                 # sid -> {minted, won, refunded, held, funded_paid}
        self.cap = {}                   # cap key -> n or euros
        self.flows = {}                 # (payer, receiver) -> [(t, euros)]
        self.flow_from, self.flow_to = {}, {}       # -- engine500 -- receiver -> payers, payer -> receivers
        self.infl = {}                  # sid -> {"played": Fraction, "tried_mine": n, "funded_paid": euros}
        self.infl_ev = {}               # maker sid -> [(t, entrant, weight)] for the 30-day maker credit
        self.my_hist = {}               # sid -> [history rows]
        self.recent = []                # public results, newest last
        self.made = {}                  # sid -> [(t, id, fmt, public)] rows made (cancelled ones count)
        self.duels = {}                 # sid -> [(t, to_sid, staked)] duel offers made
        self.att = {}                   # id -> {sid: {"mins", "active", "wp", "done", "first", "last"}}
        self.rsvp = {}                  # id -> {sid: (t, going)}
        self.counts_rows = []           # ids of open rows that read metric counts (counter, goal, vs counter)
        self.warn = list(cs.get("warnings") or []) if isinstance(cs, dict) else []
        self._k1 = {}                   # day -> the contract slot 1 row (per compute)
        self._rn = {}                   # route key -> display name (per compute: names do not change inside one)
        self._dc = (0.0, 0.0, "")       # (start, end, day) of the last local day computed
        self._wkm = {}                  # day -> its ISO week Monday (per compute)
        self._dem = {}                  # day -> epoch of its end (per compute)
        self._tsb = {}                  # day -> (epoch of its midnight, no clock change that day) (per compute)
        self.closed_rk = {}             # rk -> ids of the last closed player rows on it (late lines read them)
        self._rc = (0.0, -1.0, None)    # (from, to, rules): R(t) between two dated rows (per compute)
        self._pick_days = set()         # days whose picks close is queued
        self.dark = self.start_t is None    # no start: C2 is not live, every hook returns at once (ship dark, 2.9)
        ps = cs.get("part_start") if isinstance(cs, dict) else None
        self._can = {p: bool(ps) and ps.get(p) is not None for p in PARTS}   # parts that are on at some time
        rd = [cs["rules"](f)["rivals"]["days"] for f in [None] + list(cs.get("froms") or [])] if not self.dark else [30]
        self._rv_keep = (max(rd) + 3) * DAY_S   # raw rival events older than this are never read again
        self._push_config_events()

    # ------------------------------------------------------------ small helpers
    def R(self, t):
        lo, hi, r = self._rc
        if t is not None and lo <= t < hi:
            return r
        r = self.s["rules"](t)
        if t is not None:                       # rules(t) is constant between two dated rows (2.9)
            fr = self.s.get("froms") or []
            i = bisect.bisect_right(fr, float(t))
            self._rc = (fr[i - 1] if i else -math.inf, fr[i] if i < len(fr) else math.inf, r)
        return r

    def on(self, part, t):
        return self.s["on"](part, t)

    def _live(self, t):
        return self.start_t is not None and t is not None and t >= self.start_t

    def _ctx(self, name):
        return getattr(self.x, name, None)

    def _people(self):
        v = getattr(self.x, "people", None)
        if callable(v):
            v = v()
        return v if isinstance(v, dict) else {}

    def _p(self, sid):
        p = self._people().get(sid)
        if p is None:
            fn = getattr(self.x, "person", None)
            if callable(fn) and sid:
                p = fn(sid)
        return p

    def _name(self, sid):
        p = self._people().get(sid)
        return str(p.get("driver") or "a driver") if isinstance(p, dict) else "a driver"

    def _shown(self, sid, t):
        """The name on public rows, or "a driver" when the driver's `public` preference is off at t."""
        return self._name(sid) if self._pref(sid, "public", t) else "a driver"

    def _infl(self, sid):
        v = self.infl.get(sid)
        if v is None:
            v = self.infl[sid] = {"played": Fraction(0), "tried_mine": 0, "funded_paid": 0}
        return v

    def _career(self, sid):
        p = self._people().get(sid)
        return isinstance(p, dict) and bool(p.get("name_ts"))

    def _rname(self, rk):
        """The route's display name (ctx.route_name, else the names map, else "Time Attack #aaaa"); per compute."""
        n = self._rn.get(rk)
        if n is None:
            n = self._rn[rk] = self._rname0(rk)
        return n

    def _rname0(self, rk):
        fn = getattr(self.x, "route_name", None)
        if callable(fn) and ":" in str(rk):
            kind, aid = str(rk).split(":", 1)
            try:
                n = fn(kind, aid)
                if n:
                    return str(n)
            except TypeError:
                pass
        names = getattr(self.x, "names", None)
        names = names() if callable(names) else names
        aid = str(rk).split(":", 1)[-1]
        if isinstance(names, dict) and names.get(aid):
            return str(names[aid])
        return _route_default(rk)

    def _point(self, rk):
        lp = getattr(self.x, "learned_points", None)
        lp = lp() if callable(lp) else lp
        if not isinstance(lp, dict) or not rk:
            return None
        v = lp.get(rk)
        if v is None:
            v = lp.get(str(rk).split(":", 1)[-1])
        if isinstance(v, dict):
            v = v.get("start")
        if isinstance(v, (list, tuple)) and len(v) >= 2 and all(_num(x) is not None for x in v[:2]):
            return [int(round(v[0])), int(round(v[1]))]
        return None

    def _cb(self):
        cb = getattr(self.x, "crews", None)
        if callable(cb) and not hasattr(cb, "scope_of"):
            cb = cb()
        return cb if cb is not None and hasattr(cb, "scope_of") else None

    def _scope(self, sid, t):
        cb = self._cb()
        if cb is None:
            return None
        v = cb.scope_of(sid, t)
        return v if isinstance(v, dict) and v.get("crew") else None

    def _dayof(self, t):
        """_day_of(t), remembered for the last local day seen (the fold's times mostly stay inside one day)."""
        d0, d1, day = self._dc
        if not d0 <= t < d1:
            day = _day_of(t)
            self._dc = (_day_start(day), _day_end(day), day)
        return day

    def _tse(self, ts):
        """_ts_epoch(ts) for a str, O(1) on a local day without a clock change (its midnight is kept per compute)."""
        b = self._tsb.get(ts[:10])
        if b is None:
            d = ts[:10]
            try:
                y, mo, dd = int(d[0:4]), int(d[5:7]), int(d[8:10])
                t0 = datetime.datetime(y, mo, dd).timestamp()
                nd = datetime.date(y, mo, dd) + datetime.timedelta(days=1)
                b = (t0, datetime.datetime(nd.year, nd.month, nd.day).timestamp() - t0 == DAY_S)
            except (ValueError, IndexError, OverflowError, OSError):
                b = (0.0, False)
            if len(self._tsb) > 400:
                self._tsb = {}
            self._tsb[d] = b
        if b[1] and len(ts) >= 19 and ts[10] == " " and ts[13] == ":" and ts[16] == ":":
            try:
                hh, mm, ss = int(ts[11:13]), int(ts[14:16]), int(ts[17:19])
            except ValueError:
                return _ts_epoch(ts)
            if 0 <= hh < 24 and 0 <= mm < 60 and 0 <= ss < 60:
                return b[0] + (hh * 3600 + mm * 60 + ss)
        return _ts_epoch(ts)

    def _dend(self, day):
        v = self._dem.get(day)
        if v is None:
            v = self._dem[day] = _day_end(day)
            if len(self._dem) > 64:
                self._dem = {day: v}
        return v

    def _est(self, sid, t, level):
        fn = getattr(self.x, "established", None)
        if not callable(fn) or not sid or t is None:
            return False
        return bool(fn(sid, self._dayof(t), level, t))

    def _pw(self, a, b, t, kind="mint"):
        fn = getattr(self.x, "pair_weight", None)
        if not callable(fn):
            return Fraction(1)
        v = fn(a, b, t, kind)
        return v if isinstance(v, Fraction) else Fraction(str(v))

    def _pe(self, a, b, t, kind="mint"):
        fn = getattr(self.x, "pair_event", None)
        if callable(fn):
            fn(a, b, t, kind)

    def _push(self, t, prio, kind, data, k=("", 0, "")):
        heapq.heappush(self.heap, (float(t), prio, k[0], k[1], k[2], self._n, kind, data))
        self._n += 1

    def _fact(self, sid, fid, t, n=1):
        """One badge count (K50), only while its part is on (counts from the part's start)."""
        if not sid or not self.on(FACT_PART[fid], t):
            return
        f = self.facts.setdefault(sid, {})
        f[fid] = f.get(fid, 0) + n
        self._changed.add(sid)

    def _laurel(self, sid, kind, rk, t, label=""):
        lst = self.laur.setdefault(sid, [])
        lst.append({"kind": kind, "route": label or (self._rname(rk) if rk else ""), "at": _ts_of(t)[:16], "t": t})

    def _mf(self, sid):
        return self.money.setdefault(sid, {"minted": 0, "won": 0, "refunded": 0, "held": 0, "funded_paid": 0})

    def _hist_row(self, sid, row, state, t, money=0, laurel=""):
        lst = self.my_hist.setdefault(sid, [])
        lst.append({"id": row.get("id", ""), "title": str(row.get("title") or "")[:40], "state": state, "at": _hm_of(t),
                    "money": int(money), "laurel": laurel})
        del lst[:-KEEP_MY_HIST]

    def _public_result(self, row, state, who, t, value=0):
        if row.get("scope") not in ("all", "open"):
            return
        self.recent.append({"id": row["id"], "fmt": row["fmt"], "title": str(row.get("title") or "")[:40],
                            "state": state, "who": who, "at": _hm_of(t), "value": int(value or 0)})
        del self.recent[:-50]

    def _pref(self, sid, key, t):
        """A preference in effect: like/hide/len/fav from the local day after the entry, the rest from its time."""
        lst = self.prefs.get(sid)
        if not lst:
            return [] if key in ("like", "hide", "fav") else _PREF_D.get(key)
        d = {"like": [], "hide": [], "len": "any", "fav": [], "rivals": True, "public": True, "invites": "anyone"}
        if key in ("like", "hide", "len", "fav"):
            day = _day_of(t)
            val = d[key]
            for tt, dfrom, pr in lst:
                if dfrom <= day and key in pr:
                    val = pr[key]
            return val
        val = d[key]
        for tt, dfrom, pr in lst:
            if tt <= t and key in pr:
                val = pr[key]
        return val

    def _prefs_doc(self, sid, t):
        out = {k: self._pref(sid, k, t) for k in ("like", "hide", "len", "fav", "rivals", "public", "invites")}
        lst = self.prefs.get(sid) or []
        out["from"] = lst[-1][1] if lst else ""
        return out

    # ------------------------------------------------------------ money (every flow traced, 1.2)
    def _pay(self, sid, t, what, money, key, xp=0, route="Challenge", src="challenge"):
        p = self._p(sid)
        if p is None:
            return False
        ts = _ts_of(t)
        self.x.pay(p, ts, what, route, int(money), int(xp), public=False, src=src)
        aw = getattr(self.x, "award", None)
        if callable(aw):
            aw(sid, "challenge", key, ts, what, int(money), int(xp))
        return True

    def _key(self, row, key):
        used = row.setdefault("keys", [])
        k, i = key, 2
        while k in used:
            k, i = f"{key}|{i}", i + 1
        used.append(k)
        return k

    def _hold(self, row, sid, amount, t, what, kind):
        """Hold player money for a row: a negative private pay row, traced <ch>|hold, <ch>|stake|<sid> or
        <ch>|pot|<sid>."""
        amount = int(amount)
        if amount <= 0:
            return
        key = f'{row["id"]}|hold' if kind == "hold" else f'{row["id"]}|{kind}|{sid}'
        self._pay(sid, t, what, -amount, self._key(row, key), src="challenge")
        row.setdefault("held", {})[f"{kind}|{sid}"] = [sid, amount]
        self._mf(sid)["held"] += amount

    def _refund(self, row, hkey, t, why):
        ent = (row.get("held") or {}).pop(hkey, None)
        if not ent:
            return 0
        sid, amount = ent
        self._pay(sid, t, f'{why}: {row.get("title") or "challenge"}', amount, self._key(row, f'{row["id"]}|back|{sid}'),
                  src="refund")
        mf = self._mf(sid)
        mf["held"] -= amount
        mf["refunded"] += amount
        return amount

    def _refund_all(self, row, t, why):
        for hk in sorted(row.get("held") or {}):
            self._refund(row, hk, t, why)

    def _release(self, row, hkey, amount):
        """Take `amount` out of a hold for a payout (the payout row is written by the caller)."""
        ent = (row.get("held") or {}).get(hkey)
        if not ent:
            return 0
        take = min(int(amount), ent[1])
        ent[1] -= take
        self._mf(ent[0])["held"] -= take
        if ent[1] <= 0:
            row["held"].pop(hkey, None)
        return take

    def _flow_net(self, a, b, t):
        """Net player money from a to b over the 7 days up to t (flows both ways net out)."""
        lo = t - WEEK_S
        out = sum(x for tt, x in self.flows.get((a, b), ()) if lo < tt <= t)
        back = sum(x for tt, x in self.flows.get((b, a), ()) if lo < tt <= t)
        return out - back

    def _recv_net(self, b, t):
        lo = t - WEEK_S
        # -- engine500 -- only this driver's own payers and receivers, not every pair of the server
        got = sum(x for pa in self.flow_from.get(b, ()) for tt, x in self.flows[(pa, b)] if lo < tt <= t)
        gave = sum(x for rc in self.flow_to.get(b, ()) for tt, x in self.flows[(b, rc)] if lo < tt <= t)
        return got - gave

    def _player_ok(self, payer, recv, amount, t, count_win=True):
        """5.6 caps for player money payer -> receiver at t: (True, "") or (False, why)."""
        r = self.R(t)["player"]
        day = _day_of(t)
        if count_win and self.cap.get(("wins_d", recv, day), 0) >= r["money_wins_day"]:
            return False, f'already won {r["money_wins_day"]} prizes today'
        if count_win and payer and self.cap.get(("wins_p", payer, recv, day), 0) >= r["pair_wins_day"]:
            return False, f'already won {r["pair_wins_day"]} prizes from this driver today'   # 2026-12-20 (6.2) review: a day cap
        if payer and self._flow_net(payer, recv, t) + amount > r["pair_net_7d"]:
            return False, "weekly limit between you reached"
        if self._recv_net(recv, t) + amount > r["recv_net_7d"]:
            return False, "weekly limit reached"
        return True, ""

    def _player_paid(self, payer, recv, amount, t, count_win=True):
        day = _day_of(t)
        if count_win:
            self.cap[("wins_d", recv, day)] = self.cap.get(("wins_d", recv, day), 0) + 1
            if payer:
                self.cap[("wins_p", payer, recv, day)] = self.cap.get(("wins_p", payer, recv, day), 0) + 1
        if payer and payer != recv and amount > 0:
            self.flows.setdefault((payer, recv), []).append((t, int(amount)))
            self.flow_from.setdefault(recv, {})[payer] = None       # -- engine500 --
            self.flow_to.setdefault(payer, {})[recv] = None
            fn = getattr(self.x, "funded", None)
            if callable(fn):
                fn(payer, recv, t)
            self._mf(payer)["funded_paid"] += int(amount)
            self._infl(payer)["funded_paid"] += int(amount)
        self._mf(recv)["won"] += int(amount)

    def _minted(self, sid, money, t, why_full="weekly challenge pay complete"):
        """The shared weekly ceiling (8.1): the part of `money` that still fits this ISO week, and the reason when
        it was cut."""
        if money <= 0:
            return 0, ""
        wk = _week_of(_day_of(t))
        room = self.R(t)["minted_week_money"] - self.cap.get(("minted_w", sid, wk), 0)
        pay = max(0, min(int(money), room))
        return pay, ("" if pay >= money else why_full)

    def _minted_paid(self, sid, money, t):
        wk = _week_of(_day_of(t))
        self.cap[("minted_w", sid, wk)] = self.cap.get(("minted_w", sid, wk), 0) + int(money)
        self._mf(sid)["minted"] += int(money)

    def _em_room(self, sid, t):
        """Emergent minted caps per driver: 2 payments a day and 6 a week (6.4)."""
        r = self.R(t)["emergent"]
        day = _day_of(t)
        wk = _week_of(day)
        return (self.cap.get(("em_d", sid, day), 0) < r["minted_day"]
                and self.cap.get(("em_w", sid, wk), 0) < r["minted_week"])

    def _em_count(self, sid, t):
        day = _day_of(t)
        wk = _week_of(day)
        self.cap[("em_d", sid, day)] = self.cap.get(("em_d", sid, day), 0) + 1
        self.cap[("em_w", sid, wk)] = self.cap.get(("em_w", sid, wk), 0) + 1

    def _eligible(self, sid, t):
        if self._est(sid, t, "journal"):
            return True, ""
        day = _day_of(t)
        n = min(2, sum(1 for d in self.jdays.get(sid, ()) if d < day))
        return False, f"{WHY_LEVEL} (you have {n})"

    # ------------------------------------------------------------ time
    def _push_config_events(self):
        if self.start_t is None:
            return
        s = self.s
        ps = s["part_start"].get("emergent")
        if ps is not None:
            self._push(ps, 0, "cfg", {"k": "cold"})
        prev = s["on"]("money", self.start_t)
        for f in s.get("froms") or ():
            if f <= self.start_t:
                prev = s["on"]("money", self.start_t)
                continue
            cur = s["on"]("money", f)
            if prev and not cur:
                self._push(f, 0, "cfg", {"k": "money_off"})
            prev = cur
        for v in s["mod"]["void"]:
            self._push(max(v["from"] or self.start_t, self.start_t), 0, "cfg", {"k": "void", "id": v["id"],
                                                                                "why": v["why"]})

    def _init_clock(self, t):
        self.day = _day_of(t)
        self.week = _week_of(self.day)
        self.clock = t
        self.snap = {"day": self.day, "records": {}, "routes": [], "recent": {}, "popular": [], "t0": _day_start(self.day)}
        self._push(_day_end(self.day), 0, "day", None)
        self._week_start(t)                     # only when Together is on at the very first entry (tests, a new box)

    def advance(self, t):
        """Heap-driven (1.2): returns at once while t is below the next due time. Settles every queued line with
        due <= t in (due, ts, seq, sig) order; rollovers first and closes last at equal times."""
        if self.dark:
            return None
        t = _num(t)
        if t is None:
            return None
        t = float(t)
        if self.day is None:
            self._init_clock(t)
        h = self.heap
        while h and h[0][0] <= t:
            item = heapq.heappop(h)
            T = item[0]
            if T > self.clock:
                self.clock = T
            self._dispatch(item[6], item[7], T)
        if t > self.clock:
            self.clock = t
        return None

    def _dispatch(self, kind, data, T):
        try:
            if kind == "q":
                k = data["k"]
                if k == "run":
                    self._settle_run(data, T)
                elif k == "race":
                    self._settle_race(data, T)
                elif k == "drag":
                    self._settle_drag(data, T)
            elif kind == "day":
                self._rollover(T)
            elif kind == "cfg":
                self._cfg_event(data, T)
            elif kind == "close":
                row = self.rows.get(data)
                if row is not None:
                    self._close_row(row, T)
            elif kind == "accept":
                row = self.rows.get(data)
                if row is not None:
                    self._accept_deadline(row, T)
            elif kind == "start":
                row = self.rows.get(data)
                if row is not None:
                    self._row_start(row, T)
            elif kind == "rotd":
                self._rotd_close(data, T)
            elif kind == "picks":
                self._picks_close(data, T)
            elif kind == "goal":
                self._goal_close(data, T)
        except Exception as exc:                # C2 1.8: a faulted row closes void with its holds refunded
            self._fault(exc, data if kind in ("close", "accept", "start") else None, T)

    def _fault(self, exc, row_id, T):
        self._faults += 1
        if not self._first_fault:
            self._first_fault = f"{type(exc).__name__}: {exc}"[:200]
        row = self.rows.get(row_id) if isinstance(row_id, str) else None
        if row is not None:
            try:
                self._refund_all(row, T, "challenge stopped by a fault: money back")
                self._finish(row, "void", T, why="fault")
            except Exception:
                self.rows.pop(row_id, None)

    def fail(self, exc):
        """The engine's _c2 wrapper reports a fault it caught here (C2 1.8); never raises."""
        try:
            self._faults += 1
            if not self._first_fault:
                self._first_fault = f"{type(exc).__name__}: {exc}"[:200]
        except Exception:
            pass

    def deadlines(self, now):
        """Whole-minute epochs for next_clock: the next row close, accept deadline, start or decision. Never a dated
        row's from (K45) and nothing before start."""
        now = _num(now)
        if now is None or self.start_t is None or now < self.start_t:
            return []
        due = [it[0] for it in self.heap if it[6] in ("close", "accept", "start", "rotd", "picks", "goal")
               and it[0] > now]
        if not due:
            return []
        return [int(math.ceil(min(due) / 60.0) * 60)]

    def _rollover(self, T):
        """Local midnight: the day snapshot (records, known routes, recent use, popular routes), before any line of
        the new day settles; the week start; pruning."""
        new_day = _day_of(T)
        if new_day == self.day:                 # a clock without this midnight (DST): try again an hour later
            nxt = _day_end(new_day)
            self._push(nxt if nxt > T else T + 3600, 0, "day", None)
            return
        old_week = self.week
        self.day = new_day
        self.week = _week_of(new_day)
        self._ov = {}
        recent, popular = {}, []
        cut_pop = _day_start(_day_add(new_day, -self.R(T)["picks"]["starter_days"]))
        for rk, d in self.rlast.items():
            last = max(d.values()) if d else 0
            recent[rk] = _day_of(last) if last else ""
            n = sum(1 for x in d.values() if x >= cut_pop)
            if n:
                popular.append((n, rk))
        popular.sort(key=lambda x: (-x[0], x[1]))
        evs = [{"id": row["id"], "fmt": row["fmt"], "crew": row.get("crew") or "", "scope": row.get("scope") or "",
                "tag": row.get("tag") or "", "hm": _hm_of(row["from"])[11:], "title": row.get("title") or "",
                "route": (row.get("terms") or {}).get("route") or ""}
               for row in sorted(self.rows.values(), key=lambda r: (r["from"], r["id"]))
               if row.get("owner") == "crew" and T <= row["from"] < _day_end(new_day) and row["state"] != "offered"]
        self.snap = {"day": new_day, "t0": T, "records": {rk: (r["sid"], r["ms"]) for rk, r in self.rec.items()},
                     "routes": sorted(self.rec), "recent": recent, "popular": popular, "events": evs,
                     "goal_mine": {sid: dict(v) for (w, sid), v in self.wk_mine.items() if w == _week_of(new_day)}}
        D = self.R(T)["rivals"]["days"] * DAY_S
        self.snap["rivals"] = {sid: self.rivals(sid, T) for sid in sorted(self.rv_last) if self.rv_last[sid] > T - D}
        for sid in [x for x, last in self.rv_last.items() if last <= T - self._rv_keep]:
            self.rv_last.pop(sid, None)
            self.rvt.pop(sid, None)
        cut = _day_add(new_day, -31)
        if len(self.cnt) > 0:
            for k in [k for k in self.cnt if k[1] < cut]:
                self.cnt.pop(k, None)
                self.dayroutes.pop(k, None)
        mcut = _day_add(new_day, -61)
        for sid in list(self.mix):
            m = self.mix[sid]
            for d in [d for d in m if d < mcut]:
                del m[d]
        if self.week != old_week:
            self._week_start(T)
        nxt = _day_end(new_day)
        self._push(nxt if nxt > T else T + 3600, 0, "day", None)

    def _week_start(self, T):
        """Monday 00:00: Together's goal for the new week from inputs frozen now (4.6, 1.3 rule 7)."""
        week = self.week
        for k in [k for k in self.wk if k[0] < _day_add(week, -21)]:
            self.wk.pop(k, None)
        for k in [k for k in self.wk_mine if k[0] < _day_add(week, -21)]:
            self.wk_mine.pop(k, None)
        for k in [k for k in self.wk_routes if k[0] < _day_add(week, -21)]:
            self.wk_routes.pop(k, None)
        if not self.on("community", T) or week in self.goals:
            return
        r = self.R(T)
        lo = T - r["community"]["active_days"] * DAY_S
        active = sum(1 for sid, last in self.last_drive.items() if lo <= last <= T and self._est(sid, T, "journal"))
        prev = _day_add(week, -7)
        frozen = {"active": active, "last": {m: self.wk.get((prev, m), 0) for m in TOGETHER_METRICS}}
        g = goal_of_week(week, frozen, r)
        if not g:
            return
        g.update(state="open", total=self.wk.get((week, g["metric"]), 0), done_at=None, paid=[], reached=[],
                 grace=r["grace_s"], end=_week_end(week), id="tg_" + _sha("together|" + week)[:10], t0=T,
                 over={s for (w, s), v in self.wk_mine.items() if w == week and v.get(g["metric"], 0) >= g["min"]})
        self.goals[week] = g
        self._push(g["end"] + g["grace"], 2, "goal", week)
        self._goal_check(week, None, T)

    def _cfg_event(self, d, T):
        k = d.get("k")
        if k == "cold":
            self._cold_start(T)
        elif k == "money_off":                  # 1.7: every open hold back at the row's from; rows run on (results only)
            for rid in sorted(self.rows):
                row = self.rows[rid]
                if row.get("held"):
                    self._refund_all(row, T, "challenge money paused: money back")
                    if row.get("fmt") == "duel" and row.get("state") == "offered" and row.get("stake"):
                        # review challenges #1: a staked offer whose stake went back ends here (never accepted
                        # later against nothing; the maker is free for bets and duels again)
                        row["result"] = {"by": [], "at": T, "value": 0, "why": "challenge money paused"}
                        self._finish(row, "lapsed", T)
        elif k == "void":
            row = self.rows.get(d["id"])
            if row is not None:
                self._refund_all(row, T, "challenge stopped by the admins: money back")
                self._finish(row, "void", T, why=d.get("why") or "admin")

    # ------------------------------------------------------------ fold hooks (always through _c2)
    def _queue(self, kind, e, data):
        ts = e.get("ts")
        if type(ts) is not str:
            ts = str(ts or "")
        t_ts = self._tse(ts)
        seen = e.get("seen")
        t_seen = self._tse(seen) if isinstance(seen, str) and seen else 0.0
        due = t_ts if t_ts >= t_seen else t_seen
        seq = e.get("seq")
        if type(seq) is not int:
            seq = _int(seq)
        sig = e.get("sig")
        if type(sig) is not str:
            sig = str(sig or "")
        data["k"], data["t"], data["due"], data["ts"], data["seq"], data["sig"] = kind, t_ts, due, ts[:19], seq, sig
        data["late"] = (t_seen - t_ts) > self.R(t_ts)["grace_s"]
        data["day"] = ts[:10]
        heapq.heappush(self.heap, (float(due), 1, ts, seq, sig, self._n, "q", data))
        self._n += 1

    def seen(self, e):
        """After every entry: the category mix (4.4) and the driver's picks of the day (built lazily). Both serve
        generated rows only."""
        if self.dark or not isinstance(e, dict) or self.day is None or not self._can["generated"]:
            return None
        t = e.get("type")
        sid = e.get("sid")
        day = str(e.get("ts") or "")[:10]
        cat = None
        if t == "run":
            cat = "community" if self._rotd_rk(day) == f'{e.get("kind")}:{e.get("aid")}' else "individual"
        elif t in ("race",):
            for q in e.get("players") or ():
                if isinstance(q, dict) and q.get("sid"):
                    self._mix_add(q["sid"], day, "social")
                    self._ensure_picks(q["sid"], day)
        elif t in ("bet_offer", "bet_accept", "back", "club_enter", "drag"):
            cat = "social"
        elif isinstance(t, str) and t.startswith("crew_"):
            cat = "crew"
        elif t in ("rp_job", "sponsor_sign", "buy_car", "rent_car", "ch_fund"):
            cat = "economic"
        elif t == "ch_create":
            fmt = e.get("fmt")
            cat = "social" if fmt == "duel" else ("crew" if fmt in CREW_FMTS else "economic" if _int(e.get("prize")) else None)
        elif t in ("ch_accept", "ch_att"):
            cat = "social"
        if cat and isinstance(sid, str) and sid:
            self._mix_add(sid, day, cat)
        if isinstance(sid, str) and sid and t not in ("ch_att",):
            self._ensure_picks(sid, day)
        return None

    def _mix_add(self, sid, day, cat):
        m = self.mix.setdefault(sid, {}).setdefault(day, {})
        m[cat] = m.get(cat, 0) + 1

    def before_run(self, route_key, sid, ms):
        """C2's views are updated at due time from the queue, so the run only needs a token here (a failing call
        gives None and the run is then ignored for C2, 1.8)."""
        if self.dark:
            return None
        return (str(route_key), str(sid), _int(ms))

    def on_run(self, e, p, pre, record):
        """Queues the run with its due time; decides nothing (1.3 rule 3)."""
        if self.dark or pre is None or not isinstance(e, dict):
            return None
        kind, aid = str(e.get("kind") or ""), str(e.get("aid") or "")
        self._queue("run", e, {"sid": e["sid"], "rk": f"{kind}:{aid}", "kind": kind, "ms": _int(e.get("ms"))})
        return None

    def on_race(self, e, players, counted):
        if self.dark or not isinstance(e, dict):
            return None
        pl = [{"sid": q.get("sid"), "pos": _int(q.get("pos")), "fin": q.get("status") == "finished"}
              for q in (players or ()) if isinstance(q, dict) and q.get("sid")]
        self._queue("race", e, {"players": pl, "counted": bool(counted), "rk": f'{e.get("kind")}:{e.get("aid")}'})
        return None

    def on_drag(self, e):
        if self.dark or not isinstance(e, dict) or not e.get("sid"):
            return None
        losers = [s for s in (e.get("vs_sid") or []) if isinstance(s, str) and s and s != e["sid"]]
        self._queue("drag", e, {"sid": e["sid"], "losers": losers})
        return None

    def on_job(self, e, p, kind, chain, stars, t_end):
        """An accepted job (C, recognition only): counted at once for its local day of t_end."""
        if self.dark or not isinstance(e, dict) or not e.get("sid"):
            return None
        te = _num(t_end)
        te = float(te) if te is not None else _ts_epoch(e.get("ts"))
        T = max(self.clock or te, _t_of(e))
        day = _day_of(te)
        sid = e["sid"]
        c = self._cnt(sid, day)
        c["jobs"] = c.get("jobs", 0) + 1
        metric = {"delivery": "deliveries", "taxi": "taxi_rides", "convoy": "convoys"}.get(str(kind or ""))
        if metric:
            c[metric] = c.get(metric, 0) + 1
        if not self._live(T):
            return None
        self._rows_metric(sid, "jobs", 1, te, T)
        if metric:
            self._rows_metric(sid, metric, 1, te, T)
        if metric == "deliveries":
            self._wk_add(_week_of(day), sid, "deliveries", 1, T)
        self._picks_event(sid, day, T, "job", kind=str(kind or ""))
        return None

    def on_cells(self, e, p, n):
        if self.dark or not isinstance(e, dict) or not e.get("sid") or not _int(n):
            return None
        T = max(self.clock or 0.0, _t_of(e))
        day = str(e.get("ts") or "")[:10]
        sid = e["sid"]
        c = self._cnt(sid, day)
        c["cells"] = c.get("cells", 0) + _int(n)
        if self._live(T):
            self._rows_metric(sid, "cells", _int(n), T, T)
            self._picks_event(sid, day, T, "cells")
        return None

    def _cnt(self, sid, day):
        return self.cnt.setdefault((sid, day), {})

    # ------------------------------------------------------------ settling journal lines (1.3)
    def _settle(self, it, T):
        k = it["k"]
        if k == "run":
            self._settle_run(it, T)
        elif k == "race":
            self._settle_race(it, T)
        elif k == "drag":
            self._settle_drag(it, T)

    def _settle_run(self, it, T):
        sid, rk, ms, tt = it["sid"], it["rk"], it["ms"], it["t"]
        day = it["day"]
        week = self._wkm.get(day)
        if week is None:
            week = self._wkm[day] = _week_of(day)
        late = it["late"]
        if self.last_drive.get(sid, 0.0) < T:
            self.last_drive[sid] = T
        if sid not in self.first_day:
            self.first_day[sid] = day
        jd = self.jdays.get(sid)
        if jd is None:
            jd = self.jdays[sid] = set()
        jd.add(self._dayof(T))
        k = (sid, day)
        c = self.cnt.get(k)
        if c is None:
            c = self.cnt[k] = {}
        c["finishes"] = c.get("finishes", 0) + 1
        dr = self.dayroutes.get(k)
        if dr is None:
            dr = self.dayroutes[k] = set()
        new_day_route = rk not in dr
        if new_day_route:
            dr.add(rk)
            c["routes"] = c.get("routes", 0) + 1
        new_week_route = False
        if self._can["community"]:
            wk = (week, sid)
            wr = self.wk_routes.get(wk)
            if wr is None:
                wr = self.wk_routes[wk] = set()
            new_week_route = rk not in wr
            if new_week_route:
                wr.add(rk)
        pb, change, pioneer, passed, old = False, None, False, (), None
        if not late:                            # 1.3 rule 5: C2's own views move only with on-time runs
            bk = (sid, rk)
            old = self.bests.get(bk)
            if old is None or ms < old:
                if bk not in self._ov:
                    self._ov[bk] = old
                srt = self.rbs.get(rk)          # (ms, sid) sorted: the passed drivers by bisect (2.9)
                if srt is None:
                    srt = self.rbs[rk] = []
                    self.rb[rk] = {}
                i = bisect.bisect_right(srt, (ms, "\uffff"))
                j = len(srt) if old is None else bisect.bisect_right(srt, (old, "\uffff"))
                if j > i:
                    passed = sorted(r for b, r in srt[i:j] if r != sid)
                if old is not None:
                    x = bisect.bisect_left(srt, (old, sid))
                    if x < len(srt) and srt[x] == (old, sid):
                        del srt[x]
                else:
                    self.my_rk.setdefault(sid, []).append(rk)
                bisect.insort(srt, (ms, sid))
                self.bests[bk] = ms
                self.rb[rk][sid] = ms
                pb = old is not None
            rec = self.rec.get(rk)
            if rec is None:
                pioneer = True
                self.rec[rk] = {"sid": sid, "ms": ms, "t": T, "ts": it["ts"]}
                self.pio[rk] = {"sid": sid, "ts": it["ts"], "t": T}
            elif ms < rec["ms"]:
                if rec["sid"] != sid:
                    change = (rec["sid"], rec["ms"])
                self.rec[rk] = {"sid": sid, "ms": ms, "t": T if rec["sid"] != sid else rec["t"],
                                "ts": it["ts"] if rec["sid"] != sid else rec["ts"]}
            rl = self.rlast.get(rk)
            if rl is None:
                rl = self.rlast[rk] = {}
            rl[sid] = T
        if pb:
            c["pbs"] = c.get("pbs", 0) + 1
        if change:
            self._rival(sid, change[0], T, "record", sid, 3)
        for r in passed:
            if change and r == change[0]:
                continue
            self._rival(sid, r, T, "pass", sid, 1)
        if self.start_t is None or T < self.start_t:
            return
        # Together and the crew counters (window rule: by the line's ts, due <= end + grace)
        if self._can["community"]:
            self._wk_add(week, sid, "finishes", 1, T)
            if new_week_route:
                self._wk_add(week, sid, "routes", 1, T)
            if pb:
                self._wk_add(week, sid, "pbs", 1, T)
        if self.counts_rows:
            self._rows_metric(sid, "finishes", 1, tt, T)
            if new_day_route:
                self._rows_metric(sid, "routes", 1, tt, T)
            if pb:
                self._rows_metric(sid, "pbs", 1, tt, T)
        run = it                                # the queue item carries every run field (sid, rk, ms, t, due, ...)
        if change is not None or rk in self.em_route:
            self._s1_run(run, T, change, old)
        if pioneer and self.on("emergent", T):
            self._laurel(sid, "pioneer", rk, T)
            self._fact(sid, "ch_pioneer", T)
        if passed or (sid, rk) in self.ans:
            self._s2_run(run, T, passed, old)
        if self._can["generated"]:
            self._rotd_run(run, T)
        if k in self.picks:
            self._picks_event(sid, day, T, "run", run=run)
        if rk in self.by_route or rk in self.closed_rk:
            self._rows_run(run, T)

    def _settle_race(self, it, T):
        pl, counted, tt, day = it["players"], it["counted"], it["t"], it["day"]
        week = _week_of(day)
        seen_sids = []
        for q in pl:
            sid = q["sid"]
            if sid in seen_sids:
                continue
            seen_sids.append(sid)
            self.last_drive[sid] = max(self.last_drive.get(sid, 0.0), T)
            self.first_day.setdefault(sid, day)
            if q["fin"]:
                self.jdays.setdefault(sid, set()).add(self._dayof(T))
                if counted:
                    c = self._cnt(sid, day)
                    c["race_finishes"] = c.get("race_finishes", 0) + 1
                    if q["pos"] == 1:
                        c["wins"] = c.get("wins", 0) + 1
        if counted:                             # rivals: a counted race both drivers started (2); a DNF loses
            for i, a in enumerate(pl):
                for b in pl[i + 1:]:
                    if a["sid"] == b["sid"]:
                        continue
                    if a["fin"] and b["fin"]:
                        win = a["sid"] if a["pos"] < b["pos"] else b["sid"]
                    elif a["fin"] or b["fin"]:
                        win = a["sid"] if a["fin"] else b["sid"]
                    else:
                        win = None
                    self._rival(a["sid"], b["sid"], T, "race", win, 2)
        if not self._live(T):
            return
        if counted:
            for q in pl:
                if q["fin"]:
                    self._wk_add(week, q["sid"], "races", 1, T)
                    self._rows_metric(q["sid"], "race_finishes", 1, tt, T)
                    if q["pos"] == 1:
                        self._rows_metric(q["sid"], "wins", 1, tt, T)
            fins = sorted((q for q in pl if q["fin"]), key=lambda q: q["pos"])
            for q in fins:                      # "Rival beaten": a counted race won against a rival (both finished)
                riv = {o for o, *_ in self.rivals(q["sid"], T)}
                for o in fins:
                    if o["pos"] > q["pos"] and o["sid"] in riv:
                        self._laurel(q["sid"], "rival_beaten", "", T, label=self._name(o["sid"]))
        for q in pl:
            self._picks_event(q["sid"], day, T, "race", race={"counted": counted, "fin": q["fin"],
                                                              "sids": [o["sid"] for o in pl]})
        self._rows_race(it, T)

    def _settle_drag(self, it, T):
        w = it["sid"]
        day = it["day"]
        c = self._cnt(w, day)
        c["drag_wins"] = c.get("drag_wins", 0) + 1
        for l in it["losers"]:
            self._rival(w, l, T, "drag", w, 1)
        if self._live(T):
            self._rows_metric(w, "drag_wins", 1, it["t"], T)

    # ------------------------------------------------------------ rivals (C2 owns them; 10.4)
    def _rival(self, a, b, t, kind, winner, w):
        """One rival event of the pair at settle time t. The pair keeps its raw events; each driver's table (_rv_at)
        keeps running sums over its 30-day window, so a query is O(partners) without a scan of events (2.9)."""
        if not a or not b or a == b:
            return
        key = (a, b) if a < b else (b, a)
        st = self.rv.get(key)
        if st is None:
            st = self.rv[key] = {"h": _sha("rival|" + key[0] + "|" + key[1])}
            for me, o in ((a, b), (b, a)):
                if me not in self.rv_ix:
                    self.rv_ix[me] = len(self.rv_ids)
                    self.rv_ids.append(me)
        if kind == "duel":
            day = self._dayof(t)
            ev = st.setdefault("ev", [])
            if any(x[4] == day for x in ev):
                return False                    # REVIEW_62 #31: one decided duel per pair per day counts
            ev.append((t, kind, winner, w, day))
        keep = self._rv_keep
        for me, o in ((a, b), (b, a)):
            lg = self.rv_log.get(me)
            if lg is None:
                lg = self.rv_log[me] = [array.array("d"), array.array("i"), array.array("b"), array.array("b")]
            tt, res = lg[0], 1 if winner == me else 2 if winner == o else 0
            if tt and tt[0] < t - keep - 7 * DAY_S:     # bounded memory: the longest window any dated row can ask for
                k = bisect.bisect_left(tt, t - keep)
                for col in lg:
                    del col[:k]
                if me in self.rvt:
                    self.rvt[me]["i"] -= k
                    if self.rvt[me]["i"] < 0:
                        self.rvt.pop(me)
            i = len(tt) if not tt or t >= tt[-1] else bisect.bisect_right(tt, t)
            for col, v in zip(lg, (t, self.rv_ix[o], w, res)):
                col.insert(i, v)
            if self.rv_last.get(me, 0.0) < t:
                self.rv_last[me] = t
            tb = self.rvt.get(me)
            if tb is None:
                continue
            if t < tb["top"]:
                self.rvt.pop(me, None)          # an event before the table's time: rebuilt at the next query
                continue
            tb["top"] = t
            v = tb["sc"].get(o)
            if v is None:
                v = tb["sc"][o] = [0, 0, 0, t, 0, st["h"]]
            v[0] += w
            v[1] += res == 1
            v[2] += res == 2
            v[3] = t
            v[4] += 1
        return True

    def _rv_at(self, sid, t, D):
        """sid's table moved to t: {"sc": {other: [score, wins, losses, last t, events, pair hash]}} over (t - D, t],
        "i" = the first row of the driver's columns in it. None when t is before an event already in it (the caller
        then scans the raw events)."""
        tb = self.rvt.get(sid)
        lg, ids = self.rv_log.get(sid) or ((), (), (), ()), self.rv_ids
        tt, oo, ww, rr = lg
        lo = t - D
        if tb is not None and tb["D"] == D and t >= tb["top"]:
            i, sc, n = tb["i"], tb["sc"], len(tt)
            while i < n and tt[i] <= lo:
                o = ids[oo[i]]
                v = sc[o]
                v[4] -= 1
                if v[4] <= 0:
                    del sc[o]
                else:
                    v[0] -= ww[i]
                    v[1] -= rr[i] == 1
                    v[2] -= rr[i] == 2
                i += 1
            tb["i"], tb["top"] = i, t
            return tb
        if self.rv_last.get(sid, 0.0) > t:
            return None
        i, by = bisect.bisect_right(tt, lo), {}
        for x, k, wt, res in zip(tt[i:], oo[i:], ww[i:], rr[i:]):
            v = by.get(k)
            if v is None:
                v = by[k] = [0, 0, 0, x, 0, ""]
            v[0] += wt
            if res == 1:
                v[1] += 1
            elif res:
                v[2] += 1
            v[3] = x
            v[4] += 1
        sc = {}
        for k, v in by.items():
            o = ids[k]
            v[5] = self.rv[(sid, o) if sid < o else (o, sid)]["h"]
            sc[o] = v
        tb = self.rvt[sid] = {"D": D, "top": t, "sc": sc, "i": i}
        return tb

    def rivals(self, sid, t=None):
        """[(other sid, score, w, l, last t)], at most rivals.max (3): pairs with a score of min_score (4) or more over
        rivals.days (30) up to t; ties by sha. prefs.rivals off takes a driver out."""
        t = self.clock if t is None else _num(t)
        if t is None or not sid or not self._pref(sid, "rivals", t):
            return []
        r = self.R(t)["rivals"]
        D, need = r["days"] * DAY_S, r["min_score"]
        tb = self._rv_at(sid, t, D)
        if tb is None:
            return self._rivals_scan(sid, t, r)
        cands = sorted([(-v[0], v[5], o) for o, v in tb["sc"].items() if v[0] >= need])
        out = []
        for _, _, o in cands:
            if len(out) >= r["max"]:
                break
            if self._pref(o, "rivals", t):
                v = tb["sc"][o]
                out.append((o, v[0], v[1], v[2], v[3]))
        return out

    def _rivals_scan(self, sid, t, r):
        """rivals() from the raw events (a query before the table's time; rare)."""
        lo = t - r["days"] * DAY_S
        out, sc = [], {}
        for tt, k, wt, res in zip(*(self.rv_log.get(sid) or ((), (), (), ()))):
            if lo < tt <= t:
                v = sc.setdefault(self.rv_ids[k], [0, 0, 0, None])
                v[0] += wt
                v[1] += res == 1
                v[2] += res == 2
                v[3] = tt
        for o, (score, w, l, last) in sorted(sc.items()):
            if score >= r["min_score"] and self._pref(o, "rivals", t):
                out.append((o, score, w, l, last))
        out.sort(key=lambda x: (-x[1], self.rv[(sid, x[0]) if sid < x[0] else (x[0], sid)]["h"]))
        return out[:r["max"]]

    # ------------------------------------------------------------ S1 record bounty, S2 answer back (6.2)
    def _margin(self, tgt, r):
        return max(r["margin_ms"], tgt * r["margin_permille"] // 1000)

    def _s1_run(self, run, T, change, old):
        sid, rk, ms = run["sid"], run["rk"], run["ms"]
        iid = self.em_route.get(rk)
        item = self.rows.get(iid) if iid else None
        if item is not None and not run["late"] and sid != item["by"]:
            try:
                tgt = item["terms"]["target_ms"]
                in_win = item["from"] <= run["t"] <= item["to"] and T <= item["to"] + item["grace"]
                if in_win and ms <= tgt - self._margin(tgt, self.R(item["from"])["emergent"]):
                    self._s1_take(item, run, T)
                elif change is not None:        # a new record closes the old item (6.2); below the A5 margin: no bounty
                    self._s1_fell(item, run, T)
                elif in_win and ms > tgt and sid not in item["tried"] and self._est(sid, T, "journal") \
                        and self._pw(sid, item["by"], T) > 0:
                    item["tried"].add(sid)      # a try: on time, slower than the target, journal level, not linked
                    self._infl(item["by"])["tried_mine"] += 1
            except Exception as exc:
                self._fault(exc, item["id"], T)
        if change is not None and rk not in self.em_route and self.on("emergent", T):
            self._s1_open(rk, sid, change[0], ms, T, run["sig"], run["kind"])

    def _s1_fell(self, item, run, T):
        """The record fell without the A5 margin (or outside the item's days): the item closes, no bounty, no laurel,
        the pot goes back; the new record may open the next item."""
        self._refund_all(item, T, "the record fell without the margin: top-up back")
        item["result"] = {"by": [run["sid"]], "at": T, "value": run["ms"], "why": "beaten by less than the margin: no bounty"}
        self._hist_row(item["by"], item, "lost", T)
        self._finish(item, "taken", T)

    def _s1_open(self, rk, holder, prev, ms, T, sig, kind, cold=False):
        r = self.R(T)["emergent"]
        day = _day_of(T)
        if kind not in r["kinds"] or self.cap.get(("open_route", rk, day), 0) >= r["openings_route_day"]:
            return None
        if not self._est(holder, T, "journal"):
            return None
        lo = T - R_WINDOW_S
        drivers = [d for d, last in (self.rlast.get(rk) or {}).items() if last >= lo]
        if sum(1 for d in drivers if self._est(d, T, "journal")) < r["r_min"]:
            return None
        iid = em_id("record", rk, sig)
        if iid in self.rows or iid in self.closed:
            return None
        self.cap[("open_route", rk, day)] = self.cap.get(("open_route", rk, day), 0) + 1
        grace = self.R(T)["grace_s"]
        item = {"id": iid, "owner": "system", "by": holder, "prev": prev, "cat": "individual", "fmt": "bounty",
                "decider": "run", "src": "record", "terms": {"route": rk, "target_ms": ms}, "from": T,
                "to": T + r["days"] * DAY_S, "show_from": T, "scope": "all", "trust": "S", "state": "open",
                "tried": set(), "pot": [], "held": {}, "result": None, "closed_t": None, "made_t": T, "grace": grace,
                "title": f"Beat {_lt(ms)}", "entrants": {}, "cold": cold}
        self.rows[iid] = item
        self.em_route[rk] = iid
        self._push(item["to"] + grace, 2, "close", iid)
        return item

    def _cold_start(self, T):
        """At emergent's first start: one item per route whose holder (C2's view) is at the journal level and that
        meets r_min, routes with the most drivers first, within the public budget (6.2)."""
        r = self.R(T)
        if not r["emergent"]["cold_start"] or not self.on("emergent", T):
            return
        lo = T - R_WINDOW_S
        cands = []
        for rk, rec in self.rec.items():
            if rk in self.em_route or rk.split(":", 1)[0] not in r["emergent"]["kinds"]:
                continue
            n = sum(1 for d, last in (self.rlast.get(rk) or {}).items() if last >= lo)
            cands.append((-n, rk, rec))
        opened = 0
        for _, rk, rec in sorted(cands, key=lambda x: (x[0], x[1])):
            if opened >= r["budget"]["public_max"]:
                break
            if self._s1_open(rk, rec["sid"], None, rec["ms"], T, f"cold|{_ts_of(T)}", rk.split(":", 1)[0], cold=True):
                opened += 1

    def _s1_take(self, item, run, T):
        """A take (A5 margin, on time): the minted bounty (pair-weighted, capped), the pot (player money), the
        laurel; the item closes as taken and the taker's run may open the next one (the chain)."""
        sid, holder = run["sid"], item["by"]
        r = self.R(T)["emergent"]
        rk = item["terms"]["route"]
        ok, why = self._eligible(sid, T)
        w0 = self._pw(sid, holder, T)
        triers = sorted(item["tried"] - {sid})
        ws = [(tr, self._pw(tr, sid, T)) for tr in triers]
        bounty = int(Fraction(r["bounty"]) * w0 + sum(Fraction(r["bounty_per_try"]) * w for _, w in ws))
        bounty = min(r["bounty_cap"], max(0, bounty))
        paid_bounty, note = 0, ""
        if not ok:
            note = why
        elif not self.on("money", T):
            note = "challenge money is paused"
        elif bounty <= 0:
            note = "no bounty: the same drivers again"
        elif not self._em_room(sid, T):
            note = "daily or weekly challenge pay limit reached"
        else:
            pay, cut = self._minted(sid, bounty, T)
            if pay > 0:
                self._pay(sid, T, f'record bounty: beat {_lt(item["terms"]["target_ms"])} on {self._rname(rk)}', pay,
                          self._key(item, f'{item["id"]}|mint|{sid}'))
                self._minted_paid(sid, pay, T)
                self._em_count(sid, T)
                self._pe(sid, holder, T)
                for tr, _w in ws:
                    self._pe(tr, sid, T)
                paid_bounty = pay
            note = cut
        pot = self._pot_payout(item, sid, T, ok)
        self._laurel(sid, "retaken", rk, T)
        self._fact(sid, "ch_retaken", T)
        item["result"] = {"by": [sid], "at": T, "value": run["ms"], "why": note}
        self._hist_row(sid, item, "taken", T, paid_bounty + pot, "Retaken")
        self._hist_row(holder, item, "lost", T)
        self._public_result(item, "taken", self._shown(sid, T), T, run["ms"])
        self._finish(item, "taken", T)

    def _pot_payout(self, item, taker, T, ok):
        """The pot goes to the taker as player money; a funder who takes it gets nothing (A7: the whole pot back);
        each funder's share must fit that funder's caps, else it goes back."""
        if not item.get("held"):
            return 0
        funders = sorted(k for k in item["held"] if k.startswith("pot|"))
        if not funders:
            return 0
        if any(item["held"][k][0] == taker for k in funders):
            self._refund_all(item, T, "a funder took the bounty: top-up back")
            return 0
        if not ok or not self.on("money", T):
            self._refund_all(item, T, "taker not eligible: top-up back")
            return 0
        total, first = 0, True
        for hk in funders:
            payer, amount = item["held"][hk]
            fit, why = self._player_ok(payer, taker, amount, T, count_win=first)
            if not fit:
                self._refund(item, hk, T, "taker not eligible: top-up back")
                continue
            self._release(item, hk, amount)
            self._player_paid(payer, taker, amount, T, count_win=first)
            first = False
            total += amount
        if total:
            self._pay(taker, T, f'bounty pot: {item.get("title")}', total, self._key(item, f'{item["id"]}|win|{taker}'))
        return total

    def _s1_close(self, item, T):
        """Untaken at to + grace: defended with 2+ counted tries (pair-weighted, capped, caps), else expired. The pot
        goes back either way."""
        holder, rk = item["by"], item["terms"]["route"]
        r = self.R(T)["emergent"]
        counted = [(tr, self._pw(tr, holder, T)) for tr in sorted(item["tried"])]
        counted = [(tr, w) for tr, w in counted if w > 0]
        if len(counted) >= r["defended_min"]:
            pay = min(r["defended_cap"], int(sum(Fraction(r["defended_each"]) * w for _, w in counted)))
            note = ""
            wk = _week_of(_day_of(T))
            last = self.cap.get(("def_route", rk))
            ok, why = self._eligible(holder, T)
            if not ok:
                note, pay = why, 0
            elif not self.on("money", T):
                note, pay = "challenge money is paused", 0
            elif last is not None and T - last < r["defended_route_days"] * DAY_S:
                note, pay = "defended pay on this route once in 30 days", 0
            elif self.cap.get(("def_w", holder, wk), 0) >= r["defended_week"]:
                note, pay = "defended pay twice a week at most", 0
            elif not self._em_room(holder, T):
                note, pay = "daily or weekly challenge pay limit reached", 0
            paid = 0
            if pay > 0:
                pay, cut = self._minted(holder, pay, T)
                note = cut or note
                if pay > 0:
                    self._pay(holder, T, f"record defended on {self._rname(rk)}: {len(counted)} tried",
                              pay, self._key(item, f'{item["id"]}|mint|{holder}'))
                    self._minted_paid(holder, pay, T)
                    self._em_count(holder, T)
                    self.cap[("def_route", rk)] = T
                    self.cap[("def_w", holder, wk)] = self.cap.get(("def_w", holder, wk), 0) + 1
                    for tr, _w in counted:
                        self._pe(tr, holder, T)
                    paid = pay
            self._refund_all(item, T, "record defended: top-up back")
            self._laurel(holder, "defended", rk, T)
            self._fact(holder, "ch_defended", T)
            item["result"] = {"by": [holder], "at": T, "value": len(counted), "why": note}
            self._hist_row(holder, item, "defended", T, paid, "Defended")
            self._public_result(item, "defended", self._shown(holder, T), T, len(counted))
            self._finish(item, "defended", T)
        else:
            self._refund_all(item, T, "nobody took the bounty: top-up back")
            item["result"] = {"by": [], "at": T, "value": len(counted), "why": "not enough tries"}
            self._finish(item, "expired", T)

    def _s2_run(self, run, T, passed, old):
        """S2: a run that passed a rival's or a crew mate's best opens a private 48 h item for the passed driver;
        an open item of the runner is answered when the run beats its time."""
        sid, rk, ms = run["sid"], run["rk"], run["ms"]
        for iid in list(self.ans.get((sid, rk), ())):
            it = self.rows.get(iid)
            if it is None or run["late"]:
                continue
            if it["from"] <= run["t"] <= it["to"] and ms < it["terms"]["target_ms"]:
                self._laurel(sid, "answered", rk, T)
                self._fact(sid, "ch_answered", T)
                it["result"] = {"by": [sid], "at": T, "value": ms, "why": ""}
                self._hist_row(sid, it, "answered", T, 0, "Answered")
                self._finish(it, "done", T)
        if not passed or not self.on("emergent", T) or run["late"]:
            return
        r = self.R(T)["emergent"]
        if r["personal_max"] <= 0:
            return
        mine = self._scope(sid, T) if self._cb() is not None else None
        rr = self.R(T)["rivals"]
        tb = self._rv_at(sid, T, rr["days"] * DAY_S)
        if tb is not None and not mine and not any(o in tb["sc"] and tb["sc"][o][0] >= rr["min_score"] for o in passed):
            return                              # no passed driver can be a rival, and no crew to check (2.9)
        riv = {o for o, *_ in self.rivals(sid, T)}
        day = self._dayof(T)
        for o in sorted(passed):
            if not self._pref(o, "rivals", T):
                continue
            mate = False
            if o not in riv and mine:
                sc = self._scope(o, T)
                mate = bool(sc and sc.get("crew") == mine.get("crew"))
            if o not in riv and not mate:
                continue
            if self.cap.get(("answer", o, sid, day), 0) >= 1:
                continue
            self.cap[("answer", o, sid, day)] = 1
            iid = em_id("rival", rk, run["sig"] + "|" + o)
            if iid in self.rows or iid in self.closed:
                continue
            item = {"id": iid, "owner": "system", "by": sid, "for": o, "cat": "social", "fmt": "answer",
                    "decider": "run", "src": "rival", "terms": {"route": rk, "target_ms": ms}, "from": T,
                    "to": T + r["answer_hours"] * 3600, "show_from": T, "scope": "self", "trust": "S",
                    "state": "open", "held": {}, "result": None, "closed_t": None, "made_t": T,
                    "grace": self.R(T)["grace_s"], "title": f"{self._name(sid)} passed your time"[:40], "entrants": {},
                    "tried": set(), "old_ms": self.rb.get(rk, {}).get(o)}
            self._personal_room(o, T)
            self.rows[iid] = item
            self.ans.setdefault((o, rk), []).append(iid)
            self.ans_for.setdefault(o, []).append(iid)
            self._push(item["to"] + item["grace"], 2, "close", iid)

    def _personal_room(self, sid, T):
        """At most `personal_max` personal items per driver: the newest replaces the oldest."""
        mx = self.R(T)["emergent"]["personal_max"]
        mine = sorted((self.rows[i]["from"], i) for i in self.ans_for.get(sid, ()) if i in self.rows)
        while mine and len(mine) >= mx:
            _, iid = mine.pop(0)
            row = self.rows.get(iid)
            if row is not None:
                row["result"] = {"by": [], "at": T, "value": 0, "why": "replaced by a newer item"}
                self._finish(row, "expired", T)

    # ------------------------------------------------------------ the Route of the Day (4.2)
    def _slot1(self, day):
        """The day's contract slot 1 (the Route of the Day when it is a finish_route), once per day per compute."""
        if day not in self._k1:
            fn = getattr(self.x, "contracts_of", None)
            items = fn(day) if callable(fn) else []
            self._k1[day] = next((k for k in (items or ()) if isinstance(k, dict) and _int(k.get("slot")) == 1), None)
            if len(self._k1) > 8:
                for d in sorted(self._k1)[:-4]:
                    self._k1.pop(d, None)
        return self._k1[day]

    def _rotd_rk(self, day):
        k1 = self._slot1(day)
        return k1.get("route_key") if k1 and k1.get("type") == "finish_route" else None

    def _rotd_row(self, day, T, store=True):
        """The Route of the Day board of `day` (4.2). store=False (the exports) never creates state."""
        b = self.rotd.get(day)
        if b is not None or not self.on("generated", T):
            return b
        k1 = self._slot1(day)
        rk = self._rotd_rk(day)
        grace = self.R(T)["grace_s"]
        b = {"day": day, "rk": rk, "route": (k1.get("route") if k1 else "") or (self._rname(rk) if rk else ""),
             "money": _int(k1.get("money")) if k1 else 0, "xp": _int(k1.get("xp")) if k1 else 0,
             "board": {}, "closed": False, "fastest": None, "count": 0, "grace": grace}
        if not store:
            return b
        self.rotd[day] = b
        self._push(_day_end(day) + grace, 2, "rotd", day)
        for d in [d for d in self.rotd if d < _day_add(day, -2)]:
            self.rotd.pop(d, None)
        return b

    def _rotd_run(self, run, T):
        b = self._rotd_row(run["day"], T)
        if not b or not b["rk"] or b["closed"] or run["rk"] != b["rk"] or run["late"]:
            return
        if T > self._dend(run["day"]) + b["grace"]:
            return
        cur = b["board"].get(run["sid"])
        val = (run["ms"], run["t"], run["seq"])
        if cur is None or val < cur:
            b["board"][run["sid"]] = val

    def _rotd_close(self, day, T):
        b = self.rotd.get(day)
        if not b or b["closed"]:
            return
        b["closed"] = True
        if not b["rk"]:
            return
        order = sorted(b["board"].items(), key=lambda x: (x[1], x[0]))
        b["count"] = len(order)
        drive = [s for s, _ in order if self._est(s, T, "drive")]
        if order and len(drive) >= self.R(T)["rotd"]["laurel_min"]:
            top = order[0][0]
            b["fastest"] = top
            self._laurel(top, "day_fastest", b["rk"], T, label=f'{b["route"]} · {day}')
            self._fact(top, "ch_day_fastest", T)

    # ------------------------------------------------------------ picks (4.3)
    def _day_shared(self, sn, day):
        """The parts of the day snapshot that are the same for every driver, built once a day (per compute)."""
        routes = sn["routes"]
        fn = getattr(self.x, "contracts_of", None)
        items = fn(day) if callable(fn) else []
        croutes = sorted({k.get("route_key") for k in (items or ()) if isinstance(k, dict) and k.get("route_key")})
        fn = getattr(self.x, "medal_times", None)
        medals = fn(day) if callable(fn) else {}
        medals = medals if isinstance(medals, dict) else {}
        rp_on = getattr(self.x, "rp_on", None)
        return {"routes": routes, "rset": set(routes), "names": {rk: self._rname(rk) for rk in routes},
                "records": {rk: v[1] for rk, v in sn["records"].items()},
                "holders": {rk: v[0] for rk, v in sn["records"].items()}, "medals": medals,
                "_medal3": _medal3(medals), "contract_routes": croutes, "_banned": set(croutes),
                "rp": bool(rp_on(day)) if callable(rp_on) else None, "_rh": {}}

    def _day_snap(self, sid, day, T):
        """The driver's view of the day snapshot (pure inputs of pick_rows)."""
        sn = self.snap if self.snap.get("day") == day else {"day": day, "records": {}, "routes": [], "recent": {},
                                                             "popular": [], "t0": _day_start(day)}
        t0 = sn["t0"]
        pd = sn.get("_pd")
        if pd is None:
            pd = sn["_pd"] = self._day_shared(sn, day)
        mine = {}
        rset, ov, bests = pd["rset"], self._ov, self.bests
        for rk in self.my_rk.get(sid, ()):
            if rk in rset:
                k = (sid, rk)
                v = ov[k] if k in ov else bests.get(k)
                if v is not None:
                    mine[rk] = v
        mix = {}
        lo = _day_add(day, -self.R(t0)["picks"]["mix_days"])
        for d, m in (self.mix.get(sid) or {}).items():
            if lo <= d < day:
                for cat, n in m.items():
                    mix[cat] = mix.get(cat, 0) + n
        srv = sn.get("rivals")
        rl = srv.get(sid, []) if isinstance(srv, dict) else self.rivals(sid, t0)
        rivals = [(o, self._name(o)) for o, *_ in rl[:1]]
        job_ok = getattr(self.x, "job_ok", None)
        jobs = bool(job_ok(sid, day)) if callable(job_ok) else False
        rp = pd["rp"] if pd["rp"] is not None else jobs
        dd = getattr(self.x, "drift_days", None)
        drift = callable(dd) and dd(sid, day) is not None
        goal = None
        g = self.goals.get(_week_of(day))
        if g and (g.get("done_at") is None or g["done_at"] > t0) and g.get("t0", 0) <= t0:
            mine_g = (sn.get("goal_mine") or {}).get(sid, {}).get(g["metric"], 0)
            goal = {"metric": g["metric"], "min": g["min"], "mine": mine_g}
        evs, act = [], None
        sc = self._scope(sid, t0) if (sn.get("events") and self._cb() is not None) else None
        for ev in sn.get("events") or ():       # crew rows starting today, made before the day (the snapshot)
            mem = bool(sc and sc.get("crew") == ev["crew"])
            if ev["fmt"] in POS_FMTS and (ev["scope"] == "open" or mem):
                evs.append({"id": ev["id"], "fmt": ev["fmt"], "tag": ev["tag"], "hm": ev["hm"]})
            if mem and act is None:
                act = {"id": ev["id"], "fmt": ev["fmt"], "title": ev["title"], "route": ev["route"]}
        out = dict(pd)
        out.update(day=day, recent=sn["recent"], mine=mine, mix=mix, rivals=rivals, events=evs, crew_act=act, rp=rp,
                   jobs_ok=jobs, goal=goal, drift_on=drift, popular=sn["popular"])
        return out

    def _ensure_picks(self, sid, day, store=True):
        """Picks are built lazily, for a driver with an entry that day; store=False (the exports) builds them without
        keeping them (the same rows: they depend only on the day snapshot, the prefs in effect and the config)."""
        if (sid, day) in self.picks or self.day is None or day != self.day or not self._can["generated"]:
            return self.picks.get((sid, day))
        T = self.clock
        if not self.on("generated", T) or not self._career(sid):
            return None
        t0 = max(self.snap.get("t0") or T, self.start_t or T)
        cs = self.R(t0)
        sn = self._day_snap(sid, day, T)
        prefs = {k: self._pref(sid, k, t0) for k in ("like", "hide", "len", "fav")}
        fd = self.first_day.get(sid)
        rows = pick_rows(sn, day, sid, prefs, cs) if fd is not None and fd < day else starter_picks(sn, day, sid, cs)
        if not store:
            return rows
        self.picks[(sid, day)] = rows
        if day not in self._pick_days:
            self._pick_days.add(day)
            self._push(_day_end(day) + self.R(T)["grace_s"], 2, "picks", day)
        if rows:
            self._picks_event(sid, day, T, "check")
        return rows

    def _picks_event(self, sid, day, T, ev, run=None, race=None, kind=""):
        rows = self.picks.get((sid, day))
        if not rows:
            return
        if T > self._dend(day) + self.R(T)["grace_s"]:
            return
        rel = _PICK_EVENTS.get(ev)              # only the templates this kind of line can move (2.9); "check": all
        c = self.cnt.get((sid, day)) or {}
        for p in rows:
            if p["done"] or (rel is not None and p["tpl"] not in rel):
                continue
            tpl, done = p["tpl"], False
            if tpl in ("pb", "medal") and ev == "run" and run and run["rk"] == p["route_key"]:
                done = run["ms"] <= p["target_ms"]
            elif tpl == "fresh" and ev == "run" and run and run["rk"] == p["route_key"]:
                done = True
            elif tpl == "routes":
                p["prog"] = min(p["count"], len(self.dayroutes.get((sid, day), ())))
                done = p["prog"] >= p["count"]
            elif tpl == "cells":
                p["prog"] = min(p["count"], c.get("cells", 0))
                done = p["prog"] >= p["count"]
            elif tpl == "race" and ev == "race" and race:
                done = race["counted"] and race["fin"]
            elif tpl == "rival" and ev == "race" and race:
                done = race["counted"] and p.get("rival") in race["sids"]
            elif tpl == "rival" and ev == "duel":
                done = kind == p.get("rival")
            elif tpl == "jobs":
                key = {"delivery": "deliveries", "taxi": "taxi_rides", "convoy": "convoys"}.get(p.get("kind"), "jobs")
                p["prog"] = min(p["count"], c.get(key, 0))
                done = p["prog"] >= p["count"]
            elif tpl == "goal":
                g = self.goals.get(_week_of(day))
                if g:
                    p["prog"] = min(p["count"], (self.wk_mine.get((g["week"], sid)) or {}).get(g["metric"], 0))
                    done = p["prog"] >= p["count"]
            elif tpl in ("event", "crew_act") and ev == "event":
                done = kind == p.get("ref")
            if done:
                p["done"] = True
                p["prog"] = max(p["prog"], p["count"] or 1)
                self._fact(sid, "ch_picks", T)
                pk = self.R(T)["picks"]
                if (pk["money"] or pk["xp"]) and self.on("money", T):
                    pay, _ = self._minted(sid, pk["money"], T)
                    self._pay(sid, T, f'pick done: {p["title"]}', pay, f'{p["id"]}|mint|{sid}', xp=pk["xp"])
                    self._minted_paid(sid, pay, T)

    def _picks_close(self, day, T):
        dd = getattr(self.x, "drift_days", None)
        for key in sorted(k for k in self.picks if k[1] == day):
            rows = self.picks.get(key) or []
            for p in rows:
                if p["tpl"] == "drift" and not p["done"] and callable(dd) and dd(key[0], day):
                    p["done"] = True
                    self._fact(key[0], "ch_picks", T)
        for key in [k for k in self.picks if k[1] < day or k[1] == day]:
            if key[1] <= day:
                self.picks.pop(key, None)

    # ------------------------------------------------------------ Together (4.6)
    def _wk_add(self, week, sid, metric, n, T):
        self.wk[(week, metric)] = self.wk.get((week, metric), 0) + n
        m = self.wk_mine.setdefault((week, sid), {})
        m[metric] = m.get(metric, 0) + n
        g = self.goals.get(week)
        if g and g["metric"] == metric and g["state"] in ("open", "done") and T <= g["end"] + g["grace"]:
            g["total"] = self.wk.get((week, metric), 0)
            if m[metric] >= g["min"]:
                g["over"].add(sid)
            self._goal_check(week, sid, T)
            self._picks_event(sid, self.day, T, "goal")

    def _goal_check(self, week, sid, T):
        g = self.goals.get(week)
        if not g:
            return
        if g["state"] == "open" and g["total"] < g["target"]:
            return
        if g["state"] == "done" and sid is not None:
            reached = [sid] if sid in g["over"] else []
        else:
            reached = sorted(g["over"])
        if g["state"] == "open":
            jl = [s for s in reached if self._est(s, T, "journal")]
            cmin = self.R(T)["community"]["min_contributors"]
            if len(jl) < cmin:
                return
            if True:
                g["state"], g["done_at"] = "done", T
                self._public_result({"id": g["id"], "fmt": "goal", "title": "Together: " + g["title"], "scope": "all"},
                                    "done", f"{len(reached)} drivers", T, g["total"])
        if g["state"] != "done":
            return
        for s in reached:
            if s not in g["reached"]:           # the laurel and the badge count: every contributor at the minimum
                g["reached"].append(s)
                self._laurel(s, "together", "", T, label=g["label"])
                self._fact(s, "ch_together", T)
                self._hist_row(s, {"id": g["id"], "title": "Together " + g["label"]}, "done", T, 0, "Together")
            if s in g["paid"] or g["money"] <= 0 or not self.on("money", T) or not self._est(s, T, "journal"):
                continue                        # below the journal level: tried again at their next counted line
            pay, _cut = self._minted(s, g["money"], T)
            g["paid"].append(s)                 # once per driver per week, also when the weekly ceiling cut it to 0
            if pay > 0:
                self._pay(s, T, f'Together reached: {g["title"]}', pay, f'together|{g["label"]}|{s}', xp=g.get("xp", 0))
                self._minted_paid(s, pay, T)
                h = self.my_hist.get(s) or []
                for row in reversed(h):
                    if row["id"] == g["id"]:
                        row["money"] = int(pay)
                        break

    def _goal_close(self, week, T):
        g = self.goals.get(week)
        if g and g["state"] == "open":
            g["state"] = "missed"
        if g:
            g["closed"] = True
        for w in [w for w in self.goals if w < _day_add(week, -14)]:
            self.goals.pop(w, None)

    # ------------------------------------------------------------ rows: lifecycle
    def _finish(self, row, state, T, why=""):
        """Every close: one history row (the last KEEP_HIST kept), the row leaves the open lists (1.3 rule 6)."""
        row["state"] = state
        row["closed_t"] = T
        if why and not row.get("result"):
            row["result"] = {"by": [], "at": T, "value": 0, "why": why}
        self.rows.pop(row["id"], None)
        rk = (row.get("terms") or {}).get("route")
        if rk and row["id"] in self.by_route.get(rk, ()):
            self.by_route[rk].remove(row["id"])
            if not self.by_route[rk]:
                del self.by_route[rk]           # an empty route drops out (the run path skips routes without rows)
        if rk and self.em_route.get(rk) == row["id"]:
            del self.em_route[rk]
        if row["fmt"] == "answer":              # the answer items' own indexes (2.9: no scan of every row)
            for idx, k in ((self.ans, (row.get("for"), rk)), (self.ans_for, row.get("for"))):
                lst = idx.get(k)
                if lst and row["id"] in lst:
                    lst.remove(row["id"])
                    if not lst:
                        del idx[k]
        if row["id"] in self.counts_rows:
            self.counts_rows.remove(row["id"])
        self.closed[row["id"]] = row
        self.hist.append(row["id"])
        if rk and row["fmt"] in ("route", "time", "count"):
            lst = self.closed_rk.setdefault(rk, [])
            lst.append(row["id"])
            del lst[:-10]
        if len(self.hist) > KEEP_HIST:
            old = self.hist.pop(0)
            self.closed.pop(old, None)

    def _close_row(self, row, T):
        fmt = row["fmt"]
        if fmt == "bounty":
            self._s1_close(row, T)
        elif fmt == "answer":
            row["result"] = {"by": [], "at": T, "value": 0, "why": "not answered in time"}
            self._finish(row, "expired", T)
        elif fmt in PLAYER_FMTS:
            self._player_close(row, T)
        elif fmt in CREW_FMTS:
            self._crew_decide(row, T)

    # ------------------------------------------------------------ player challenges (5)
    def _row_open_for(self, row, t):
        return row["state"] in ("upcoming", "open", "live") and t <= row["to"]

    def _rows_run(self, run, T):
        """Every open row decided by runs on this route: player route/time/count, duels, crew record and vs time."""
        sid, rk = run["sid"], run["rk"]
        for iid in list(self.by_route.get(rk, ())):
            row = self.rows.get(iid)
            if row is None or row["fmt"] in ("answer", "bounty"):
                continue
            try:
                if row["fmt"] in ("route", "time", "count"):
                    self._player_run(row, run, T)
                elif row["fmt"] == "duel":
                    self._duel_run(row, run, T)
                elif row["fmt"] == "record":
                    self._crew_record_run(row, run, T)
                elif row["fmt"] == "vs" and row["terms"].get("kind") == "time":
                    self._vs_time_run(row, run, T)
            except Exception as exc:
                self._fault(exc, iid, T)
        for iid in sorted(self._late_rows(rk)):     # 1.3 rule 6: closed is closed
            row = self.closed.get(iid)
            ent = (row.get("entrants") or {}).get(sid) if row else None
            if ent is None or not (row["from"] <= run["t"] <= row["to"]) or run["t"] < ent["t"]:
                continue
            if row["closed_t"] is not None and T > row["closed_t"] and T <= row["to"] + row["grace"]:
                if self._qualifies(row, run) and not ent.get("late"):
                    ent["late"] = True
                    row.setdefault("results", []).append({"sid": sid, "why": "qualified, arrived late", "at": T})
                    self._ignored += 1

    def _late_rows(self, rk):
        return [iid for iid in self.closed_rk.get(rk, ()) if iid in self.closed]

    def _qualifies(self, row, run):
        tgt = row["terms"].get("target_ms") or 0
        if row["fmt"] == "time":
            return run["ms"] <= tgt
        if row["fmt"] == "count":
            return not tgt or run["ms"] <= tgt
        return True

    def _player_run(self, row, run, T):
        sid = run["sid"]
        ent = row["entrants"].get(sid)
        if ent is None or not (row["from"] <= run["t"] <= row["to"]) or T > row["to"] + row["grace"]:
            return
        if run["t"] < ent["t"] or ent.get("done"):
            return
        att = _int(row["terms"].get("attempts"))
        if att and ent["tries"] >= att:
            return
        ent["tries"] += 1
        if row["state"] == "upcoming":
            row["state"] = "open"
        q = self._qualifies(row, run)
        if q and (ent["best_ms"] is None or (run["ms"], run["t"], run["seq"]) < (ent["best_ms"], ent["best_t"], ent["best_seq"])):
            ent["best_ms"], ent["best_t"], ent["best_seq"] = run["ms"], run["t"], run["seq"]
        if row["fmt"] == "count":
            if q:
                ent["count"] = ent.get("count", 0) + 1
            if ent.get("count", 0) < _int(row["terms"].get("count")):
                return
        elif not q:
            return
        if row["terms"].get("mode") == "best":
            return                              # decided at to + grace
        ent["done"] = True
        ent["done_t"] = T
        self._first_winner(row, sid, T)

    def _first_winner(self, row, sid, T):
        """Mode first: prize // N to each of the first N eligible qualifiers, at their settling step (5.2)."""
        n = max(1, _int(row["terms"].get("winners"), 1))
        share = row["prize"] // n
        paid = row.setdefault("paid", [])
        money, why = 0, ""
        if share > 0 and len(paid) < n and row.get("held"):
            ok, why = self._eligible(sid, T)
            if ok and not self.on("money", T):
                ok, why = False, "challenge money is paused"
            if ok:
                ok, why = self._player_ok(row["maker"], sid, share, T)
            if ok:
                take = self._release(row, f'hold|{row["maker"]}', share)
                if take > 0:
                    self._pay(sid, T, f'challenge won: {row["title"]}', take, self._key(row, f'{row["id"]}|win|{sid}'))
                    self._player_paid(row["maker"], sid, take, T)
                    paid.append(sid)
                    money = take
        if why and not money:
            row.setdefault("results", []).append({"sid": sid, "why": why, "at": T})
        self._hist_row(sid, row, "won" if money else "qualified", T, money)
        self._public_result(row, "won", self._shown(sid, T), T)
        self._played(row, sid, T)
        # 2026-12-20 (6.2) review: N paid winners close it; a hold refunded by money:false does not (5.7: the rows
        # run on with results only)
        if len(paid) >= n:
            self._player_close(row, T)

    def _played(self, row, sid, T):
        """ch_played_mine and the maker credit (5.10): a drive-level driver entered one of your challenges. Each
        entrant weighs pair_weight(maker, entrant, t, "infl") (1, 1/2, 1/4, then 0: the badge counts only while it is
        above 0); crew mates and the entrants of a prize challenge count half for the credit (review #30)."""
        mk = row.get("maker")
        if not mk or mk == sid:
            return
        done = row.setdefault("played", [])
        if sid in done:
            return
        done.append(sid)
        if not self._est(sid, T, "drive"):
            return
        w = self._pw(mk, sid, T, "infl")
        if w <= 0:
            return
        self._pe(mk, sid, T, "infl")
        self._fact(mk, "ch_played_mine", T)
        sc_m, sc_e = self._scope(mk, T), self._scope(sid, T)
        if (sc_m and sc_e and sc_m["crew"] == sc_e["crew"]) or row.get("prize"):
            w = w / 2
        lst = self.infl_ev.setdefault(mk, [])
        lst.append((T, sid, w))
        while lst and lst[0][0] < T - 31 * DAY_S:
            lst.pop(0)

    def _player_close(self, row, T):
        """At to + grace (or when N were paid): mode best decides; every unclaimed euro goes back to the maker."""
        if row["fmt"] == "duel":
            return self._duel_close(row, T)
        if row["terms"].get("mode") == "best" and row["state"] in ("open", "upcoming", "live"):
            cands = sorted((e["best_ms"], e["best_t"], e["best_seq"], s) for s, e in row["entrants"].items()
                           if e.get("best_ms") is not None)
            for ms, bt, bs, s in cands:
                ok, why = self._eligible(s, T)
                if ok and not self.on("money", T):
                    ok, why = False, "challenge money is paused"
                if ok and row["prize"] > 0:
                    ok, why = self._player_ok(row["maker"], s, row["prize"], T)
                if not ok:
                    row.setdefault("results", []).append({"sid": s, "why": why, "at": T})
                    continue
                take = self._release(row, f'hold|{row["maker"]}', row["prize"])
                if take > 0:
                    self._pay(s, T, f'challenge won: {row["title"]}', take, self._key(row, f'{row["id"]}|win|{s}'))
                    self._player_paid(row["maker"], s, take, T)
                self._hist_row(s, row, "won", T, take)
                self._public_result(row, "won", self._shown(s, T), T, ms)
                row["result"] = {"by": [s], "at": T, "value": ms, "why": ""}
                break
            for ms, bt, bs, s in cands:
                self._played(row, s, T)
        self._refund_all(row, T, "challenge ended: unclaimed prize back")
        self._hist_row(row["maker"], row, "ended", T)
        self._finish(row, "done", T)

    def _duel_run(self, row, run, T):
        sid = run["sid"]
        if sid not in (row["maker"], row["to_sid"]) or row["state"] != "live":
            return
        lo = max(row["from"], row.get("accepted_t") or row["from"])
        if not (lo <= run["t"] <= row["to"]) or T > row["to"] + row["grace"]:
            return
        ent = row["entrants"].setdefault(sid, {"t": lo, "tries": 0, "best_ms": None, "best_t": None, "best_seq": 0,
                                               "done": False})
        ent["tries"] += 1
        if ent["best_ms"] is None or (run["ms"], run["t"], run["seq"]) < (ent["best_ms"], ent["best_t"], ent["best_seq"]):
            ent["best_ms"], ent["best_t"], ent["best_seq"] = run["ms"], run["t"], run["seq"]

    def _duel_close(self, row, T):
        a, b = row["maker"], row["to_sid"]
        if row["state"] != "live":
            self._refund_all(row, T, "duel not accepted: stake back")
            self._finish(row, "lapsed" if row["state"] == "offered" else row["state"], T)
            return
        ea, eb = row["entrants"].get(a), row["entrants"].get(b)
        ra = ea and ea.get("best_ms") is not None
        rb = eb and eb.get("best_ms") is not None
        if not (ra and rb):
            self._refund_all(row, T, "only one of you drove: stake back")
            row["result"] = {"by": [], "at": T, "value": 0, "why": "only one of you drove"}
            self._finish(row, "void", T)
            return
        va = (ea["best_ms"], ea["best_t"], ea["best_seq"], a)
        vb = (eb["best_ms"], eb["best_t"], eb["best_seq"], b)
        win, lose = (a, b) if va < vb else (b, a)
        wms = min(va, vb)[0]
        st = row.get("stake") or 0
        money = 0
        if st > 0 and row.get("held"):
            ok, why = (True, "") if self.on("money", T) else (False, "challenge money is paused")
            if ok:
                ok, why = self._player_ok(lose, win, st, T)
            if not ok:
                self._refund_all(row, T, f"{why}: stake back")
                row.setdefault("results", []).append({"sid": win, "why": why, "at": T})
            else:
                own = self._release(row, f"stake|{win}", st)
                got = self._release(row, f"stake|{lose}", st)
                if own:                         # the winner's own stake comes back as a refund (not income, K19)
                    self._pay(win, T, f'duel won: your stake back', own, self._key(row, f'{row["id"]}|back|{win}'),
                              src="refund")
                self._pay(win, T, f'duel won against {self._name(lose)}: their stake', got,
                          self._key(row, f'{row["id"]}|win|{win}'))
                self._player_paid(lose, win, got, T)
                money = own + got
        counted = self._rival(win, lose, T, "duel", win, 2)
        if counted:
            self._fact(win, "ch_duels_won", T)
            if lose in {o for o, *_ in self.rivals(win, T)}:
                self._laurel(win, "rival_beaten", "", T, label=self._name(lose))
        day = _day_of(T)
        self._picks_event(win, day, T, "duel", kind=lose)
        self._picks_event(lose, day, T, "duel", kind=win)
        row["result"] = {"by": [win], "at": T, "value": wms, "why": ""}
        self._hist_row(win, row, "won", T, money)
        self._hist_row(lose, row, "lost", T)
        self._finish(row, "won", T)

    def _accept_deadline(self, row, T):
        if row["fmt"] == "duel" and row["state"] == "offered":
            self._refund_all(row, T, "duel offer ran out: stake back")
            row["result"] = {"by": [], "at": T, "value": 0, "why": "not accepted in time"}
            self._finish(row, "lapsed", T)
        elif row["fmt"] == "vs" and row["state"] == "offered":
            self._refund_all(row, T, "versus not accepted: stake back")
            row["result"] = {"by": [], "at": T, "value": 0, "why": "not accepted in time"}
            self._crew_result(row, T, {}, [])
            self._finish(row, "lapsed", T)

    # ------------------------------------------------------------ crew rows (7): metric counts, starts, decisions
    def _rows_metric(self, sid, metric, n, tt, T):
        for iid in list(self.counts_rows):
            row = self.rows.get(iid)
            if row is None or row["terms"].get("metric") != metric:
                continue
            if not (row["from"] <= tt <= row["to"]) or T > row["to"] + row["grace"]:
                continue
            try:
                side = None
                if row["fmt"] == "vs":
                    for cr, ros in (row.get("rosters") or {}).items():
                        if sid in ros:
                            side = cr
                    if side is None:
                        continue
                else:
                    sc = self._scope(sid, T) if self._cb() is not None else None
                    members = row.get("members")
                    if members is not None:
                        if sid not in members:
                            continue
                    elif not sc or sc.get("crew") != row.get("crew"):
                        continue
                tal = row.setdefault("tally", {})
                tal[sid] = tal.get(sid, 0) + n
            except Exception as exc:
                self._fault(exc, iid, T)

    def _cb_cancelled(self, row, T):
        """2026-12-20 (review crews #1): the CrewBook cancelled this crew event on its own (the organiser left, the
        crew closed): every hold goes back and the row ends cancelled; never a start, prize or stake split."""
        cb = self._cb()
        if cb is None or row.get("owner") != "crew":
            return False
        try:
            out = cb.outcome(row["id"])
        except Exception:                       # noqa: BLE001 - a guard never breaks the compute
            return False
        if out != "cancelled":
            return False
        self._refund_all(row, T, "crew event cancelled: money back")
        row["result"] = {"by": [], "at": T, "value": 0, "why": "cancelled"}
        self._finish(row, "cancelled", T)
        return True

    def _row_start(self, row, T):
        """A crew row's start: the snapshot (members for goals, rosters and prize_share for versus), the lapse and
        the walkover of a versus (crews2 C10, K12)."""
        if self._cb_cancelled(row, T):
            return
        cb = self._cb()
        if row["fmt"] == "goal" and row.get("members") is None:
            mem = []
            for sid in sorted(self._people()):
                sc = cb.scope_of(sid, T) if cb is not None else None
                if isinstance(sc, dict) and sc.get("crew") == row.get("crew") and self._est(sid, T, "drive"):
                    mem.append(sid)
            row["members"] = mem
            per = _int(row["terms"].get("per_head"))
            row["terms"]["target"] = per * len(mem)
        if row["fmt"] == "vs":
            if row["state"] == "offered":
                self._refund_all(row, T, "versus not accepted: stake back")
                row["result"] = {"by": [], "at": T, "value": 0, "why": "not accepted in time"}
                self._crew_result(row, T, {}, [])
                self._finish(row, "lapsed", T)
                return
            ok = {}
            for cr in (row.get("crew"), row.get("vs")):
                ros = (row.get("rosters") or {}).get(cr) or []
                ok[cr] = sum(1 for s in ros if self._est(s, T, "drive")) >= 2
            a, b = row.get("crew"), row.get("vs")
            if not ok[a] or not ok[b]:
                self._refund_all(row, T, "versus did not start: stake back")
                row["result"] = {"by": [b if ok[b] else a] if (ok[a] or ok[b]) else [], "at": T, "value": 0,
                                 "why": "walkover" if (ok[a] or ok[b]) else "lapsed"}
                self._crew_result(row, T, {}, [])
                self._finish(row, "walkover" if (ok[a] or ok[b]) else "lapsed", T)
                return
            row["share"] = {}
            fn = getattr(cb, "prize_share", None) if cb is not None else None
            for cr in (a, b):
                crd = (getattr(cb, "crews", None) or {}).get(cr) if cb is not None else None
                ps = "split"
                if callable(fn):                # 2026-12-20 (6.2) crews2 keeps the setting in its own state: an
                    ps = str(fn(cr, T) or "split")      # accessor prize_share(crew_id, t), once B3 adds it
                elif isinstance(crd, dict):
                    ps = str(crd.get("prize_share") or (crd.get("cfg") or {}).get("prize_share") or "split")
                row["share"][cr] = ps if ps in ("split", "top") else "split"
            row["state"] = "live"
        elif row["state"] == "upcoming":
            row["state"] = "live"

    def _crew_record_run(self, row, run, T):
        sid = run["sid"]
        ent = row["entrants"].get(sid)
        if ent is None or run["late"] or not (row["from"] <= run["t"] <= row["to"]) or run["t"] < ent["t"]:
            return
        if T > row["to"] + row["grace"] or row.get("beaten"):
            return
        att = _int(row["terms"].get("attempts"))
        if att and ent["tries"] >= att:
            return
        ent["tries"] += 1
        if ent["best_ms"] is None or run["ms"] < ent["best_ms"]:
            ent["best_ms"], ent["best_t"], ent["best_seq"] = run["ms"], run["t"], run["seq"]
        tgt = _int(row["terms"].get("target_ms"))
        if not tgt or run["ms"] > tgt - max(100, tgt // 1000):
            return
        row["beaten"] = sid
        money = 0
        if row.get("prize") and row.get("held") and sid != row["terms"].get("holder"):
            ok, why = self._eligible(sid, T)
            if ok and not self.on("money", T):
                ok, why = False, "challenge money is paused"
            if ok:
                ok, why = self._player_ok(row["maker"], sid, row["prize"], T)
            if ok:
                take = self._release(row, f'hold|{row["maker"]}', row["prize"])
                self._pay(sid, T, f'crew record beaten: {row["title"]}', take, self._key(row, f'{row["id"]}|win|{sid}'))
                self._player_paid(row["maker"], sid, take, T)
                money = take
            else:
                row.setdefault("results", []).append({"sid": sid, "why": why, "at": T})
        row["result"] = {"by": [sid], "at": T, "value": run["ms"], "why": ""}
        self._hist_row(sid, row, "won", T, money)

    def _vs_time_run(self, row, run, T):
        sid = run["sid"]
        if row["state"] != "live" or not (row["from"] <= run["t"] <= row["to"]) or T > row["to"] + row["grace"]:
            return
        if not any(sid in ros for ros in (row.get("rosters") or {}).values()):
            return
        best = row.setdefault("best", {})
        cur = best.get(sid)
        val = (run["ms"], run["t"], run["seq"])
        if cur is None or val < tuple(cur):
            best[sid] = list(val)

    def _rows_race(self, it, T):
        """Crew races and versus races: the first journal race whose own ts lies in [start, start + mins + 30 min]
        with 2+ registered (rostered) finishers, due <= that bound + grace (1.3 rule 8)."""
        for iid in sorted(self.rows):
            row = self.rows.get(iid)
            if row is None or row.get("owner") != "crew" or row.get("race_sig"):
                continue
            if not (row["fmt"] == "race" or (row["fmt"] == "vs" and row["terms"].get("kind") == "race")):
                continue
            ra = row.get("race_after", 1800)
            if not (row["from"] <= it["t"] <= row["to"] + ra) or T > row["to"] + ra + row["grace"]:
                continue
            try:
                if row["fmt"] == "race":
                    reg = set(row["entrants"])
                    fins = [q for q in sorted(it["players"], key=lambda q: q["pos"]) if q["fin"] and q["sid"] in reg]
                    if len(fins) < 2:
                        continue
                    row["race_sig"] = it["sig"]
                    row["placing"] = [q["sid"] for q in fins]
                    row["race_players"] = [q["sid"] for q in it["players"] if q["sid"] in reg]
                else:
                    ros = row.get("rosters") or {}
                    a, b = row.get("crew"), row.get("vs")
                    fins = [q for q in sorted(it["players"], key=lambda q: q["pos"]) if q["fin"]]
                    na = [q for q in fins if q["sid"] in (ros.get(a) or [])]
                    nb = [q for q in fins if q["sid"] in (ros.get(b) or [])]
                    if len(na) < 2 or len(nb) < 2:
                        continue
                    row["race_sig"] = it["sig"]
                    row["placing"] = [q["sid"] for q in fins if q["sid"] in (ros.get(a) or []) + (ros.get(b) or [])]
            except Exception as exc:
                self._fault(exc, iid, T)

    def _crew_notify(self, row, T, ev=None, **extra):
        cb = self._cb()
        if cb is not None:
            view = self._crew_view(row, T, ev)
            view.update(extra)
            cb.on_challenge(view, T)

    def _crew_view(self, row, T, ev=None):
        """The row as crews2 reads it (C2's shape, F7; B3's fixtures62/crews_c2.json): no sets. 2026-12-20 (6.2):
        `by` is the crew id on crew rows (3.1), so the maker goes in `sid` (crews2 reads it then); `accepted` and
        `declined` are the answering crew ids (versus and crews scope), `tried` a sorted list, `ev` the change."""
        out = {k: v for k, v in row.items() if k not in ("tried", "keys", "acc", "dec", "held")}
        out["state"] = row["state"]
        out["sid"] = row.get("maker") or ""
        out["accepted"] = sorted(row.get("acc") or [])
        out["declined"] = sorted(row.get("dec") or [])
        out["rosters"] = {k: list(v) for k, v in (row.get("rosters") or {}).items()}
        out["tried"] = sorted(row.get("tried") or [])
        tm = row.get("terms") or {}
        out["desc"], out["theme"] = str(tm.get("desc") or ""), str(tm.get("theme") or "")
        if ev:
            out["ev"] = ev
        return out

    def _crew_result(self, row, T, facts, winners):
        """on_result, once per crew row (K2): `att` with the check-in per attendee (C5a) and `result` as 3.1 plus
        `ok` (counter, goal) and `points` {crew id: n} (versus). Returns the pay orders ([] without the book)."""
        cb = self._cb()
        if cb is None or row.get("cb_done"):
            return []
        row["cb_done"] = True
        res = dict(row.get("result") or {"by": [], "at": T, "value": 0, "why": ""})
        fmt = row["fmt"]
        if fmt == "race":
            res["by"] = list(row.get("placing") or [])
        elif fmt == "record":
            res["by"] = [row["beaten"]] if row.get("beaten") else []
        elif fmt in ("counter", "goal"):
            res["ok"] = bool(row.get("completed"))
            res["by"] = list(winners)
        elif fmt == "vs":
            pts = row.get("points") or {}
            res["points"] = {row.get("crew"): _int(pts.get("a")), row.get("vs"): _int(pts.get("b"))}
        else:
            res["by"] = sorted(s for s, f in facts.items() if f.get("attended"))
        view = self._crew_view(row, T, "result")
        view["money_on"] = bool(self.on("money", T))   # review crews #4: no attend limits used on unpaid visits
        view["att"] = facts
        view["result"] = res
        return cb.on_result(view, T) or []

    def _attended(self, row, sid, T):
        """7.3 thresholds with a check-in (C5a, K10): a ch_rsvp going in [start - 900 s, end], the last one wins."""
        rs = (self.rsvp.get(row["id"]) or {}).get(sid)
        ci = rs[0] if rs and rs[1] and row["from"] - row["checkin_s"] <= rs[0] <= row["to"] else None
        a = (self.att.get(row["id"]) or {}).get(sid) or {}
        mins, active, wp = _int(a.get("mins")), _int(a.get("active")), _int(a.get("wp"))
        need = row["terms"]
        if row["fmt"] == "meet":
            ok = mins >= _int(need.get("need_min")) or mins >= min(10, max(1, (row["to"] - row["from"]) // 60 // 3))
        elif row["fmt"] == "drift":
            ok = active >= _int(need.get("need_active"), 10)
        else:
            ok = wp >= len(need.get("wps") or []) > 0
        return {"attended": bool(ci is not None and ok), "mins": mins, "active": active, "wp": wp,
                "done": _int(a.get("done")), "first": _num(a.get("first")), "last": _num(a.get("last")),
                "checkin": ci}

    def _crew_decide(self, row, T):
        """End + decide_s: the format's result, crews2's on_result (held, pay orders), C2's escrow, event_done.
        Without the CrewBook (degraded, K48 b) the decision waits; holds stay held."""
        cb = self._cb()
        if cb is None:                          # K48 b: without the CrewBook the decision waits (holds stay held); the
            row["waiting"] = True               # next full compute decides it at the same time from the same entries
            return
        if self._cb_cancelled(row, T):          # review crews #1: cancelled by the CrewBook after the start
            return
        fmt = row["fmt"]
        winners, why = [], ""
        if fmt == "race":
            winners = list(row.get("placing") or [])
        elif fmt == "record":
            winners = [row["beaten"]] if row.get("beaten") else []
        elif fmt == "counter":
            tal = row.get("tally") or {}
            members_on = [s for s, n in tal.items() if n > 0]
            total = sum(tal.values())
            base = row["terms"].get("baseline") or 0
            done = len(members_on) >= 2 and total > base
            row["completed"] = bool(done)
            if done:
                winners = [s for s, n in sorted(tal.items(), key=lambda x: (-x[1], x[0]))]
        elif fmt == "goal":
            tal = row.get("tally") or {}
            mem = row.get("members") or []
            contrib = [s for s in mem if tal.get(s, 0) > 0]
            row["completed"] = (sum(tal.get(s, 0) for s in mem) >= _int(row["terms"].get("target"))
                                and len(contrib) * 2 >= len(mem) > 0)
            winners = sorted(contrib)
        elif fmt == "vs":
            self._vs_decide(row, T)
        facts = {}
        sids = set(self.att.get(row["id"]) or {}) | set(self.rsvp.get(row["id"]) or {}) | set(row.get("entrants") or {})
        for s in sorted(sids):
            facts[s] = self._attended(row, s, T) if fmt in POS_FMTS else {
                "attended": s in (row.get("race_players") or []) or s in (row.get("entrants") or {}),
                "mins": 0, "active": 0, "wp": 0, "done": 0, "first": None, "last": None,
                "checkin": ((self.rsvp.get(row["id"]) or {}).get(s) or (None,))[0]}
        orders = self._crew_result(row, T, facts, winners)
        act = getattr(self.x, "act", None)
        day = _day_of(T)
        cb = self._cb() if hasattr(self, "_cb") else None
        for o in sorted(orders, key=lambda o: (str(o[0]), str(o[2]))):
            sid, money, what = o[0], max(0, _int(o[1])), str(o[2])
            asked = money if what in ("attend", "guest") else 0     # review leftovers 21/12
            if not self._career(sid):
                if asked and cb is not None and hasattr(cb, "pay_cut"):
                    cb.pay_cut(row["id"], sid, asked, 0)
                continue
            cut = ""
            if money > 0:
                if not self.on("money", T):
                    money, cut = 0, "challenge money is paused"
                else:
                    money, cut = self._minted(sid, money, T, "weekly event pay complete")
            if asked and money < asked and cb is not None and hasattr(cb, "pay_cut"):
                cb.pay_cut(row["id"], sid, asked, money)
            text = f'crew event {what}: {row.get("title") or fmt}' + (f" ({cut})" if cut else "")
            f = facts.get(sid) or {}
            info = {"ts": _ts_of(T), "what": text, "route": "Crew event", "ch": row["id"],
                    "t_att": f.get("last") or T, "kind": what, "seen": True, "src": "crew_event"}
            p = self._p(sid)
            if p is None:
                continue
            if callable(act):
                act(p, "event", T, day, money, 0, info)
            elif money > 0:
                self.x.pay(p, info["ts"], text, "Crew event", money, 0, public=False, src="crew_event")
            if money > 0:
                aw = getattr(self.x, "award", None)
                if callable(aw):
                    aw(sid, "challenge", self._key(row, f'{row["id"]}|crew|{sid}'), info["ts"], text, money, 0)
                self._minted_paid(sid, money, T)
            if f.get("attended"):
                self._picks_event(sid, _day_of(row["from"]), T, "event", kind=row["id"])
        if fmt in ("race", "record", "counter") and row.get("prize") and row.get("held"):
            self._crew_prize(row, winners, T)
        out = cb.outcome(row["id"])
        state = out if isinstance(out, str) and out else ("held" if any(f.get("attended") for f in facts.values()) else "not_held")
        ev = {"id": row["id"], "kind": fmt, "scope": row.get("scope"), "organizer": row.get("maker"),
              "crew": row.get("crew"), "attendees": sorted(s for s, f in facts.items() if f.get("attended")),
              "guests": sorted(s for s, f in facts.items() if f.get("attended") and s not in (row.get("members") or [])
                               and not self._same_crew(s, row, T)),
              "held": state == "held", "t": T}
        fn = getattr(self.x, "event_done", None)
        if callable(fn):
            fn(ev)
        self._refund_all(row, T, "crew event ended: money back")
        self._finish(row, state if fmt != "vs" else row["state"], T)

    def _crew_label(self, cid):
        """A crew's tag (else its name) for the private docs; "" when the crew is unknown."""
        cb = self._cb()
        crd = (getattr(cb, "crews", None) or {}).get(cid) if cb is not None and cid else None
        if not isinstance(crd, dict):
            return ""
        return str(crd.get("tag") or crd.get("name") or "")

    def _crew_asks(self, row, sc, sid, now):
        """A versus offer or a joint-event invitation this driver can answer for the crew (the right, before
        start - 30 min, not answered yet)."""
        crew = sc.get("crew")
        if now > row["from"] - 30 * 60 or not crew or crew == row.get("crew"):
            return False
        if row["fmt"] == "vs":
            ok, perm = row["state"] == "offered" and crew == row.get("vs"), "versus"
        else:
            ok, perm = (row.get("scope") == "crews" and row["state"] == "upcoming" and crew in (row.get("crews") or [])
                        and crew not in (row.get("acc") or []) and crew not in (row.get("dec") or [])), "events"
        if not ok:
            return False
        cb = self._cb()
        crd = (getattr(cb, "crews", None) or {}).get(crew)
        return crd is None or bool(cb.can(crd, sid, perm))

    def _same_crew(self, sid, row, T):
        sc = self._scope(sid, T)
        return bool(sc and sc.get("crew") == row.get("crew"))

    def _crew_prize(self, row, winners, T):
        """Race prize -> the best-placed eligible registered finisher; record -> the first eligible beater (paid at
        the run); counter -> the eligible member with the highest delta. Nobody -> back to the creator."""
        if row["fmt"] == "record":
            return
        if row["fmt"] == "counter" and row["terms"].get("metric") not in self.R(row["made_t"])["events"]["money_metrics"]:
            return
        for s in winners:
            ok, why = self._eligible(s, T)
            if ok and not self.on("money", T):
                ok, why = False, "challenge money is paused"
            if ok:
                ok, why = self._player_ok(row["maker"], s, row["prize"], T)
            if not ok:
                row.setdefault("results", []).append({"sid": s, "why": why, "at": T})
                continue
            take = self._release(row, f'hold|{row["maker"]}', row["prize"])
            if take:
                self._pay(s, T, f'crew prize: {row["title"]}', take, self._key(row, f'{row["id"]}|win|{s}'))
                self._player_paid(row["maker"], s, take, T)
                self._hist_row(s, row, "won", T, take)
            return

    def _vs_decide(self, row, T):
        a, b = row.get("crew"), row.get("vs")
        if row["state"] != "live":
            return
        ros = row.get("rosters") or {}
        pts = {a: 0, b: 0}
        table = row["terms"].get("points") or CREW_FALLBACK["points"]
        kind = row["terms"].get("kind")
        scorer = {}
        if kind == "time":
            ranked = sorted(((v[0], v[1], v[2], s) for s, v in (row.get("best") or {}).items()))
            for i, (_ms, _t, _q, s) in enumerate(ranked):
                side = a if s in (ros.get(a) or []) else b
                p = table[i] if i < len(table) else 0
                pts[side] += p
                scorer[s] = scorer.get(s, 0) + p
        elif kind == "race":
            for i, s in enumerate(row.get("placing") or []):
                side = a if s in (ros.get(a) or []) else b
                p = table[i] if i < len(table) else 0
                pts[side] += p
                scorer[s] = scorer.get(s, 0) + p
        else:
            for s, n in (row.get("tally") or {}).items():
                side = a if s in (ros.get(a) or []) else b
                pts[side] += n
                scorer[s] = scorer.get(s, 0) + n
        row["points"] = {"a": pts[a], "b": pts[b]}
        if pts[a] == pts[b]:
            self._refund_all(row, T, "versus drawn: stake back")
            row["result"] = {"by": [], "at": T, "value": 0, "why": "draw"}
            row["state"] = "draw"
            return
        win, lose = (a, b) if pts[a] > pts[b] else (b, a)
        row["result"] = {"by": [win], "at": T, "value": max(pts.values()), "why": ""}
        row["state"] = "won"
        st = row.get("stake") or 0
        stakes = sorted(k for k in (row.get("held") or {}) if k.startswith("stake|"))
        if not st or not stakes:
            return
        money_ok = self.on("money", T) and (kind in ("time", "race") or row["terms"].get("metric") in
                                             self.R(row["made_t"])["events"]["money_metrics"])
        if not money_ok:
            self._refund_all(row, T, "versus stakes back")
            return
        team = list(ros.get(win) or [])
        if row.get("share", {}).get(win) == "top":
            top = sorted(team, key=lambda s: (-scorer.get(s, 0), s))
            team = top[:1]
        pot = sum(row["held"][k][1] for k in stakes)
        payers = [(row["held"][k][0], row["held"][k][1]) for k in stakes]
        elig = [s for s in team if self._eligible(s, T)[0]]
        if not elig or pot <= 0:
            self._refund_all(row, T, "no eligible winner: stake back")
            return
        for s in elig:
            got, back = 0, 0
            for payer, amt in payers:
                part = amt // len(elig)
                ok, why = self._player_ok(payer, s, part, T, count_win=False) if payer != s else (True, "")
                if not ok:
                    continue
                for k in stakes:
                    if row["held"].get(k) and row["held"][k][0] == payer:
                        took = self._release(row, k, part)
                        if payer != s:
                            got += took
                            self._player_paid(payer, s, took, T, count_win=False)
                        else:
                            back += took
                        break
            if back:
                self._pay(s, T, f'versus won: your stake back', back, self._key(row, f'{row["id"]}|back|{s}'), src="refund")
            if got:
                self._pay(s, T, f'versus won: {row["title"]}', got, self._key(row, f'{row["id"]}|win|{s}'))
            if got or back:
                self._hist_row(s, row, "won", T, got + back)
        self._refund_all(row, T, "versus stake rest back")

    # ------------------------------------------------------------ ledger kinds (KINDS and ch_att): fold re-checks
    def fold(self, e):
        """The order-dependent re-checks only (5.3): part switches at the entry's time, caps, the maker's level and
        crew rights. A failing entry changes nothing and counts in ignored() (never an exception). Atomic."""
        if not isinstance(e, dict):
            return None
        t = _t_of(e)
        T = max(self.clock or t, t)
        kind = e.get("type")
        sid = e.get("sid")
        try:
            if kind == "ch_prefs":
                return self._f_prefs(e, t)
            if not self._live(t):
                self._ignored += 1
                return None
            fn = {"ch_create": self._f_create, "ch_cancel": self._f_cancel, "ch_enter": self._f_enter,
                  "ch_leave": self._f_leave, "ch_accept": self._f_accept, "ch_decline": self._f_decline,
                  "ch_rsvp": self._f_rsvp, "ch_fund": self._f_fund, "ch_roster": self._f_roster,
                  "ch_att": self._f_att}.get(kind)
            if fn is None or not isinstance(sid, str):
                self._ignored += 1
                return None
            if fn(e, t, T) is False:
                self._ignored += 1
        except Exception as exc:
            self._fault(exc, e.get("ch"), T)
        return None

    def _f_prefs(self, e, t):
        pr = e.get("prefs")
        if not isinstance(pr, dict):
            self._ignored += 1
            return None
        clean = {}
        if isinstance(pr.get("like"), list):
            clean["like"] = [c for c in pr["like"] if c in CATS][:3]
        if isinstance(pr.get("hide"), list):
            clean["hide"] = [c for c in pr["hide"] if c in CATS][:3]
        if pr.get("len") in ("short", "any"):
            clean["len"] = pr["len"]
        if isinstance(pr.get("fav"), list):
            clean["fav"] = [r for r in pr["fav"] if isinstance(r, str) and ROUTE_RE.match(r)][:3]
        for k in ("rivals", "public"):
            if isinstance(pr.get(k), bool):
                clean[k] = pr[k]
        if pr.get("invites") in ("anyone", "crew", "rivals", "off"):
            clean["invites"] = pr["invites"]
        self.prefs.setdefault(e["sid"], []).append((t, _day_add(_day_of(t), 1), clean))
        return None

    def _made_counts(self, sid, t):
        r = self.R(t)["player"]
        open_n = sum(1 for row in self.rows.values() if row.get("maker") == sid and row["owner"] == "player"
                     and row["fmt"] != "duel")
        wk = _week_of(_day_of(t))
        week_n = sum(1 for tt, rid, fmt, pub in self.made.get(sid, ()) if _week_of(_day_of(tt)) == wk and fmt != "duel")
        return open_n, week_n, r

    def _f_create(self, e, t, T):
        sid, fmt = e["sid"], e.get("fmt")
        iid = e.get("ch")
        if not isinstance(iid, str) or not CH_RE.match(iid) or iid in self.rows or iid in self.closed:
            return False
        terms = e.get("terms") if isinstance(e.get("terms"), dict) else {}
        prize, stake = max(0, _int(e.get("prize"))), max(0, _int(e.get("stake")))
        f, to = _num(e.get("from")), _num(e.get("to"))
        if f is None or to is None or to <= f:
            return False
        r = self.R(t)
        if (prize or stake) and not self.on("money", t):
            return False
        if fmt in PLAYER_FMTS:
            if not self.on("player", t) or not self._est(sid, t, "drive"):
                return False
            if any(k in terms for k in RESERVED_KEYS + CREW_ONLY_KEYS):
                return False
            if fmt == "duel":
                if not self._duel_caps_ok(sid, e.get("to_sid"), t, bool(stake)):
                    return False
            else:
                open_n, week_n, pr = self._made_counts(sid, t)
                if open_n >= pr["open_max"] or week_n >= pr["make_week"]:
                    return False
            scope = e.get("scope") if e.get("scope") in ("all", "crew", "invite", "pair") else "all"
            crew = ""
            if scope == "crew":
                cb = self._cb()
                if cb is not None:              # K48 b: without the CrewBook the crew re-check waits, holds fold
                    sc = cb.scope_of(sid, t)
                    if not isinstance(sc, dict) or not sc.get("crew"):
                        return False
                    crew = sc["crew"]
                else:
                    crew = str(e.get("crew") or "")
            row = {"id": iid, "owner": "player", "by": sid, "maker": sid, "cat": "social" if fmt == "duel" else "individual",
                   "fmt": fmt, "decider": "run", "terms": dict(terms), "from": float(f), "to": float(to),
                   "show_from": t, "scope": scope, "inv": [s for s in (e.get("inv") or []) if isinstance(s, str)][:5],
                   "to_sid": str(e.get("to_sid") or ""), "crew": crew, "prize": prize, "stake": stake, "held": {},
                   "trust": "S", "state": "upcoming" if f > t else "open", "result": None, "closed_t": None,
                   "made_t": t, "grace": r["grace_s"], "title": str(e.get("title") or "")[:40], "entrants": {},
                   "tried": set(), "sig": str(e.get("sig") or "")}
            self.made.setdefault(sid, []).append((t, iid, fmt, scope == "all"))
            self.rows[iid] = row
            rk = terms.get("route")
            if isinstance(rk, str) and rk:
                self.by_route.setdefault(rk, []).append(iid)
            if fmt == "duel":
                row["state"] = "offered"
                self.duels.setdefault(sid, []).append((t, row["to_sid"], bool(stake)))
                if stake:
                    self._hold(row, sid, stake, t, f'duel stake held: {row["title"]}', "stake")
                dl = min(t + r["player"]["duel"]["accept_h"] * 3600, float(to) - r["player"]["duel"]["accept_end_min"] * 60)
                row["accept_by"] = dl
                self._push(max(dl, t), 2, "accept", iid)
            elif prize:
                self._hold(row, sid, prize, t, f'prize held: {row["title"]}', "hold")
            self._push(float(to) + row["grace"], 2, "close", iid)
            self._void_if_listed(row, t)
            return True
        if fmt in CREW_FMTS:
            return self._f_create_crew(e, t, T, terms, prize, stake, float(f), float(to))
        return False

    def _void_if_listed(self, row, t):
        for v in self.s["mod"]["void"]:
            if v["id"] == row["id"] and (v["from"] or self.start_t) <= t:
                self._refund_all(row, t, "challenge stopped by the admins: money back")
                self._finish(row, "void", t, why=v["why"] or "admin")

    def _duel_caps_ok(self, sid, to_sid, t, staked):
        r = self.R(t)["player"]["duel"]
        day = _day_of(t)
        mine = [x for x in self.duels.get(sid, ()) if _day_of(x[0]) == day]
        if len(mine) >= r["offers_day"] or sum(1 for x in mine if x[1] == to_sid) >= r["pair_day"]:
            return False
        if any(row["fmt"] == "duel" and row["state"] in ("offered", "live") and {row["maker"], row["to_sid"]} == {sid, to_sid}
               for row in self.rows.values()):
            return False
        if staked and (self.busy(sid) or self.busy(to_sid)):
            return False
        return True

    def _f_create_crew(self, e, t, T, terms, prize, stake, f, to):
        sid, fmt = e["sid"], e["fmt"]
        r = self.R(t)
        if not self.on("events", t) or fmt not in r["events"]["formats"]:
            return False
        scope = e.get("scope") if e.get("scope") in ("crew", "open", "crews") else "crew"
        if scope not in r["events"]["scopes"]:
            return False
        if prize and not (fmt in ("race", "record") or (fmt == "counter" and terms.get("metric") in r["events"]["money_metrics"])):
            return False
        if stake and not (fmt == "vs" and (terms.get("kind") in ("race", "time")
                                           or terms.get("metric") in r["events"]["money_metrics"])):
            return False
        cb = self._cb()
        row = {"id": e["ch"], "owner": "crew", "by": str(e.get("crew") or ""), "maker": sid, "cat": "crew",
               "fmt": fmt, "decider": {"race": "race", "record": "run", "counter": "counter", "goal": "counter",
                                       "vs": {"race": "race", "time": "run"}.get(terms.get("kind"), "counter")}.get(fmt, "presence"),
               "terms": dict(terms), "from": f, "to": to, "show_from": f - r["events"]["show_min"] * 60, "scope": scope,
               "crew": str(e.get("crew") or ""), "crews": [c for c in (e.get("crews") or []) if isinstance(c, str)][:3],
               "vs": str(e.get("vs") or ""), "prize": prize, "stake": stake, "held": {}, "trust": "S" if fmt in ("race", "record", "vs", "counter", "goal") else "C",
               "state": "offered" if fmt == "vs" else "upcoming", "result": None, "closed_t": None, "made_t": t,
               "grace": r["grace_s"], "title": str(e.get("title") or "")[:40], "entrants": {}, "tried": set(),
               "checkin_s": r["events"]["checkin_before_s"], "early_s": r["events"]["early_s"],
               "race_after": r["events"]["race_after_s"], "decide_s": r["events"]["decide_s"], "tag": "", "c1": 0, "c2": 0,
               "sig": str(e.get("sig") or ""), "acc": [], "dec": []}
        if cb is not None:                      # K48 b: the crew-rule re-check waits without the CrewBook
            why = cb.can_create(sid, self._crew_view(row, t, "create"), t, False)
            if why:
                return False
            sc = cb.scope_of(sid, t)
            if isinstance(sc, dict):
                row["tag"], row["c1"], row["c2"] = str(sc.get("tag") or ""), _int(sc.get("c1")), _int(sc.get("c2"))
        if fmt == "counter":
            row["terms"].setdefault("baseline", 0)
        self.rows[row["id"]] = row
        self.made.setdefault(sid, []).append((t, row["id"], fmt, scope == "open"))
        rk = terms.get("route")
        if isinstance(rk, str) and rk and fmt in ("record", "vs"):
            self.by_route.setdefault(rk, []).append(row["id"])
        if fmt in ("counter", "goal") or (fmt == "vs" and terms.get("kind") == "counter"):
            self.counts_rows.append(row["id"])
        if prize:
            self._hold(row, sid, prize, t, f'crew prize held: {row["title"]}', "hold")
        if stake:
            self._hold(row, sid, stake, t, f'versus stake held: {row["title"]}', "stake")
        self._push(f, 2, "start", row["id"])
        if fmt == "vs":
            self._push(max(t, f - 30 * 60), 2, "accept", row["id"])
        end = to + (row["race_after"] if fmt in ("race",) or (fmt == "vs" and terms.get("kind") == "race") else 0)
        self._push(end + row["decide_s"], 2, "close", row["id"])
        if cb is not None:
            cb.on_challenge(self._crew_view(row, t, "create"), t)
        self._void_if_listed(row, t)
        return True

    def _row_of(self, e):
        iid = e.get("ch")
        return self.rows.get(iid) if isinstance(iid, str) else None

    def _f_cancel(self, e, t, T):
        row, sid = self._row_of(e), e["sid"]
        if row is None:
            return False
        if row["owner"] == "player":
            if row["maker"] != sid:
                return False
            if row["fmt"] == "duel" and row["state"] != "offered":
                return False
            if row["fmt"] != "duel" and row["entrants"]:
                return False
        elif row["owner"] == "crew":
            if t >= row["from"]:
                return False
            cb = self._cb()
            if cb is not None and sid != row["maker"]:
                crd = (getattr(cb, "crews", None) or {}).get(row.get("crew"))
                if not (isinstance(crd, dict) and cb.can(crd, sid, "events") and cb.rank(crd, sid) > cb.rank(crd, row["maker"])):
                    return False
            elif cb is None and sid != row["maker"]:
                return False
        else:
            return False
        self._refund_all(row, t, "challenge cancelled: money back")
        row["result"] = {"by": [], "at": t, "value": 0, "why": "cancelled"}
        if row["owner"] == "crew":
            self._crew_notify(dict(row, state="cancelled"), t, "cancel", cancel_by=sid)
        self._finish(row, "cancelled", t)
        return True

    def _scope_ok(self, row, sid, t):
        sc = row.get("scope")
        if sc in ("all", "open"):
            return True
        if sc == "invite":
            return sid in (row.get("inv") or [])
        if sc == "crew":
            cb = self._cb()
            if cb is None:
                return True                     # K48 b: re-checked in the first full compute
            s = cb.scope_of(sid, t)
            return isinstance(s, dict) and s.get("crew") == row.get("crew")
        if sc == "crews":
            cb = self._cb()
            if cb is None:
                return True
            s = cb.scope_of(sid, t)
            return isinstance(s, dict) and s.get("crew") in ([row.get("crew")] + list(row.get("acc") or []))
        return False

    def _open_entries(self, sid):
        n = 0
        for row in self.rows.values():
            if row["owner"] == "player" and row["fmt"] != "duel" and sid in row["entrants"]:
                n += 1
            elif row["fmt"] == "duel" and row["state"] in ("offered", "live") and sid in (row["maker"], row["to_sid"]):
                n += 1
        return n

    def _f_enter(self, e, t, T):
        row, sid = self._row_of(e), e["sid"]
        if row is None or sid in row["entrants"] or not self._row_open_for(row, t):
            return False
        if row["owner"] == "player":
            if row["fmt"] == "duel" or sid == row["maker"] or not self._scope_ok(row, sid, t):
                return False
            if self._open_entries(sid) >= self.R(t)["player"]["entries_max"]:
                return False
        elif row["owner"] == "crew":
            if row["fmt"] not in ("race", "record") or (row["fmt"] == "race" and t >= row["from"]):
                return False
            if not self._scope_ok(row, sid, t):
                return False
        else:
            return False
        row["entrants"][sid] = {"t": t, "tries": 0, "best_ms": None, "best_t": None, "best_seq": 0, "done": False,
                                "count": 0}
        if row["owner"] == "player":
            self._played(row, sid, t)
        return True

    def _f_leave(self, e, t, T):
        row, sid = self._row_of(e), e["sid"]
        if row is None or sid not in row["entrants"]:
            return False
        if row["entrants"][sid]["tries"] > 0 or (row["owner"] == "crew" and row["fmt"] == "race" and t >= row["from"]):
            return False
        del row["entrants"][sid]
        return True

    def _f_accept(self, e, t, T):
        row, sid = self._row_of(e), e["sid"]
        if row is not None and row["owner"] == "crew" and row.get("scope") == "crews" and row["fmt"] != "vs":
            return self._joint_answer(row, sid, t, True)
        if row is None or row["state"] != "offered":
            return False
        if row["fmt"] == "duel":
            if sid != row["to_sid"] or t > row.get("accept_by", row["to"]):
                return False
            st = row.get("stake") or 0
            if st:
                if not self.on("money", t) or _int(e.get("stake")) != st or self.busy(sid):
                    return False
                if f'stake|{row["maker"]}' not in (row.get("held") or {}):     # review challenges #1
                    return False
                self._hold(row, sid, st, t, f'duel stake held: {row["title"]}', "stake")
            row["state"] = "live"
            row["accepted_t"] = t
            return True
        if row["fmt"] == "vs":
            if t > row["from"] - 30 * 60:
                return False
            cb = self._cb()
            if cb is not None:
                sc = cb.scope_of(sid, t)
                crd = (getattr(cb, "crews", None) or {}).get(row.get("vs"))
                if not isinstance(sc, dict) or sc.get("crew") != row.get("vs") or not (crd is None or cb.can(crd, sid, "versus")):
                    return False
            st = row.get("stake") or 0
            if st:
                if not self.on("money", t) or _int(e.get("stake")) != st:
                    return False
                self._hold(row, sid, st, t, f'versus stake held: {row["title"]}', "stake")
            row["state"] = "upcoming"
            row["accepted_t"] = t
            row["acceptor"] = sid
            row["acc"] = [row.get("vs")]
            self._crew_notify(row, t, "accept")
            return True
        return False

    def _joint_answer(self, row, sid, t, yes):
        """2026-12-20 (6.2) crews scope (crews2 C-scopes, review #19 #29; X18): a member of a named crew with the
        events right accepts or declines for the crew, once, by start - 30 min. Without the CrewBook (K48 b) the
        answer waits for the next full compute (it changes nothing a degraded compute shows)."""
        if row["fmt"] == "vs" or row["state"] != "upcoming" or t > row["from"] - 30 * 60:
            return False
        cb = self._cb()
        if cb is None:
            return True
        sc = cb.scope_of(sid, t)
        crew = sc.get("crew") if isinstance(sc, dict) else None
        if not crew or crew == row.get("crew") or crew not in (row.get("crews") or []) \
                or crew in (row.get("acc") or []) or crew in (row.get("dec") or []):
            return False
        crd = (getattr(cb, "crews", None) or {}).get(crew)
        if crd is not None and not cb.can(crd, sid, "events"):
            return False
        row.setdefault("acc" if yes else "dec", []).append(crew)
        self._crew_notify(row, t, "accept" if yes else "decline")
        return True

    def _f_decline(self, e, t, T):
        row, sid = self._row_of(e), e["sid"]
        if row is not None and row["owner"] == "crew" and row.get("scope") == "crews" and row["fmt"] != "vs":
            return self._joint_answer(row, sid, t, False)
        if row is None or row["state"] != "offered":
            return False
        if row["fmt"] == "duel":
            if sid != row["to_sid"]:
                return False
            self._refund_all(row, t, "duel declined: stake back")
            row["result"] = {"by": [], "at": t, "value": 0, "why": "declined"}
            self._finish(row, "declined", t)
            return True
        if row["fmt"] == "vs":
            cb = self._cb()
            if cb is not None:                  # review crews #5: the same right check as accept (a demoted member's
                sc = cb.scope_of(sid, t)        # queued decline no longer counts)
                crd = (getattr(cb, "crews", None) or {}).get(row.get("vs"))
                if not isinstance(sc, dict) or sc.get("crew") != row.get("vs") or not (crd is None or cb.can(crd, sid, "versus")):
                    return False
            self._refund_all(row, t, "versus declined: stake back")
            row["result"] = {"by": [], "at": t, "value": 0, "why": "declined"}
            row["dec"] = [row.get("vs")]
            self._crew_notify(dict(row, state="declined"), t, "decline")
            self._finish(row, "declined", t)
            return True
        return False

    def _f_rsvp(self, e, t, T):
        row, sid = self._row_of(e), e["sid"]
        if row is None or row["owner"] != "crew" or not isinstance(e.get("going"), bool) or t > row["to"]:
            return False
        if not self._scope_ok(row, sid, t):
            return False
        self.rsvp.setdefault(row["id"], {})[sid] = (t, e["going"])
        return True

    def _f_fund(self, e, t, T):
        row, sid = self._row_of(e), e["sid"]
        amount = _int(e.get("amount"))
        if row is None or row["fmt"] != "bounty" or row["state"] != "open" or t > row["to"]:
            return False
        r = self.R(t)["emergent"]
        if not self.on("money", t) or not self._est(sid, t, "drive"):
            return False
        if not r["fund"][0] <= amount <= r["fund"][1] or f"pot|{sid}" in row["held"]:
            return False
        pots = sorted(((v[1], k) for k, v in row["held"].items() if k.startswith("pot|")))
        total = sum(a for a, _ in pots)
        if total + amount > r["pot_max"]:
            if not pots or amount <= pots[0][0]:
                return False
            # a bigger top-up takes the smallest one's place (review #13); ties: the earliest funder goes first
            small = min(pots, key=lambda x: (x[0], row["pot_t"].get(x[1], 0.0), x[1]))
            if total - small[0] + amount > r["pot_max"]:
                return False
            self._refund(row, small[1], t, "a bigger top-up took your place")
        self._hold(row, sid, amount, t, f'bounty top-up held: {row["title"]}', "pot")
        row.setdefault("pot_t", {})[f"pot|{sid}"] = t
        return True

    def _f_roster(self, e, t, T):
        row, sid = self._row_of(e), e["sid"]
        if row is None or row["fmt"] != "vs" or row["state"] not in ("upcoming", "offered") or t >= row["from"]:
            return False
        sids = [s for s in (e.get("sids") or []) if isinstance(s, str)]
        n = max(2, min(4, _int(row["terms"].get("n"), 2)))
        if not 1 <= len(sids) <= n or len(set(sids)) != len(sids):
            return False
        cb = self._cb()
        side = None
        if cb is not None:
            sc = cb.scope_of(sid, t)
            side = sc.get("crew") if isinstance(sc, dict) else None
            if side not in (row.get("crew"), row.get("vs")):
                return False
            crd = (getattr(cb, "crews", None) or {}).get(side)
            if crd is not None and not cb.can(crd, sid, "versus"):
                return False
            for s in sids:
                ss = cb.scope_of(s, t)
                if not isinstance(ss, dict) or ss.get("crew") != side:
                    return False
        else:
            side = str(e.get("crew") or row.get("crew"))
        row.setdefault("rosters", {})[side] = sids
        self._crew_notify(row, t, "roster")
        return True

    def _f_att(self, e, t, T):
        """ch_att (system): the bounds re-checked in the fold; the values must grow ("nothing new" otherwise);
        a standing check-in at the entry's time; never after end + decide_s."""
        row, sid = self._row_of(e), e["sid"]
        if row is None or row["fmt"] not in POS_FMTS or t > row["to"] + row["decide_s"]:
            return False
        rs = (self.rsvp.get(row["id"]) or {}).get(sid)
        if not rs or not rs[1] or not (row["from"] - row["checkin_s"] <= rs[0] <= row["to"]):
            return False
        first, last = _num(e.get("first")), _num(e.get("last"))
        if first is None or last is None or first < row["from"] - row["early_s"] or last > row["to"] + 300 or last < first:
            return False
        mins, active, wp = max(0, _int(e.get("mins"))), max(0, _int(e.get("active"))), max(0, _int(e.get("wp")))
        if mins > (last - first) / 60 + 1 or mins > (row["to"] - row["from"]) / 60 + 5 or active > mins:
            return False
        if wp > len(row["terms"].get("wps") or []):
            return False
        cur = self.att.setdefault(row["id"], {}).get(sid) or {}
        if not (mins > _int(cur.get("mins")) or active > _int(cur.get("active")) or wp > _int(cur.get("wp"))
                or (_int(e.get("done")) and not _int(cur.get("done")))):
            return False
        self.att[row["id"]][sid] = {"mins": max(mins, _int(cur.get("mins"))), "active": max(active, _int(cur.get("active"))),
                                    "wp": max(wp, _int(cur.get("wp"))), "done": _int(e.get("done")) or _int(cur.get("done")),
                                    "first": min(first, cur.get("first") or first), "last": max(last, cur.get("last") or last)}
        return True

    # ------------------------------------------------------------ for the engine, P2 and crews2
    def busy(self, sid):
        """An open staked duel: one offered by sid that waits for an answer, or an accepted one (5.4)."""
        for row in self.rows.values():
            if row["fmt"] == "duel" and row.get("stake"):
                if row["state"] == "live" and sid in (row["maker"], row["to_sid"]):
                    return True
                if row["state"] == "offered" and row["maker"] == sid:
                    return True
        return False

    def offers(self, sid, day):
        """(staked duel offers by sid on `day`, {to: n}) for the bet counters (5.4, hook 15)."""
        n, per = 0, {}
        for t, to, staked in self.duels.get(sid, ()):
            if staked and _day_of(t) == day:
                n += 1
                per[to] = per.get(to, 0) + 1
        return (n, per)

    def played_30d(self, sid, now):
        """Maker credit (5.10): distinct entrants of your challenges in the 30 days up to now, each with the weight
        of their latest entry; one decimal."""
        last = {}
        for t, s, w in self.infl_ev.get(sid) or ():
            if now - 30 * DAY_S < t <= now:
                last[s] = w
        return int(sum(last.values(), Fraction(0)) * 10) / 10

    def person_facts(self, sid):
        f = self.facts.get(sid) or {}
        return {k: int(f.get(k, 0)) for k in FACT_IDS}

    def laurels(self, sid):
        return [{"kind": x["kind"], "route": x["route"], "at": x["at"]} for x in reversed(self.laur.get(sid) or [])]

    def drain_changed(self):
        out = sorted(self._changed)
        self._changed = set()
        return out

    def money_facts(self, sid):
        return dict(self.money.get(sid) or {"minted": 0, "won": 0, "refunded": 0, "held": 0, "funded_paid": 0})

    def faults(self):
        return (self._faults, self._first_fault)

    def ignored(self):
        return self._ignored

    def health(self):
        return {"faults": self._faults, "first_fault": self._first_fault, "ignored": self._ignored,
                "warnings": list(self.warn)}

    # ------------------------------------------------------------ exports (10.7)
    def _exports_on(self, now):
        return bool(self.s.get("enabled")) and self._live(now)

    def _pub_row(self, row, now):
        rk = (row.get("terms") or {}).get("route") or ""
        tag = row.get("tag") or ""
        minted = 0
        if row["fmt"] == "bounty":
            r = self.R(now)["emergent"]
            ws = len(row["tried"])
            minted = min(r["bounty_cap"], r["bounty"] + r["bounty_per_try"] * ws)
        pot = sum(v[1] for k, v in (row.get("held") or {}).items() if k.startswith("pot|"))
        who = row.get("by") if row["owner"] == "system" else row.get("maker")
        return {"id": row["id"], "owner": row["owner"], "cat": row["cat"], "fmt": row["fmt"],
                "title": str(row.get("title") or "")[:40], "route_key": rk, "route": self._rname(rk) if rk else "",
                "target_ms": _int((row.get("terms") or {}).get("target_ms")), "count": _int((row.get("terms") or {}).get("count")),
                "by": self._shown(who, now) if who else "", "tag": tag, "c1": _int(row.get("c1")), "c2": _int(row.get("c2")),
                "ends": _hm_of(row["to"]), "reward": {"minted": int(minted), "prize": int(row.get("prize") or 0), "pot": int(pot)},
                "entrants": len(row.get("entrants") or {}), "tried": len(row.get("tried") or ()) or len(row.get("entrants") or {}),
                "state": row["state"], "scope": row.get("scope") or "all", "point": self._point(rk), "trust": row.get("trust") or "S"}

    def _route7(self, rk, now):
        return sum(1 for x in (self.rlast.get(rk) or {}).values() if x >= now - WEEK_S) if rk else 0

    def _public_rows(self, now):
        hide = set(self.s["mod"]["hide"])
        rp = self.R(now)["player"]
        em, pl = [], []
        for row in self.rows.values():
            if row["id"] in hide or row.get("show_from", 0) > now:
                continue
            if row["fmt"] == "bounty":
                rk = row["terms"]["route"]
                score = self._route7(rk, now) + len(row["tried"]) - int((now - row["from"]) // DAY_S)
                em.append((-score, row["id"], row))
            elif row["owner"] == "player" and row["fmt"] != "duel" and row.get("scope") == "all":
                if not row["entrants"] and now - row["made_t"] > rp["stale_days"] * DAY_S:
                    continue
                pl.append(row)
        made = {}
        for row in pl:
            mk = row["maker"]
            made[mk] = made.get(mk, []) + [row]
        scored = []
        for row in pl:
            first = not any(r2["made_t"] < row["made_t"] and r2["made_t"] >= row["made_t"] - WEEK_S
                            for r2 in made.get(row["maker"], []))
            scored.append(dict(id=row["id"], made_t=row["made_t"], first_public=first, new_s=rp["new_hours"] * 3600,
                               tried7=sum(1 for s, e in row["entrants"].items() if e.get("tries")),
                               route7=self._route7(row["terms"].get("route"), now), row=row))
        order, per = [], {}
        for x in open_order(scored, now):
            mk = x["row"]["maker"]
            if per.get(mk, 0) >= rp["per_maker"] or len(order) >= rp["list_max"]:
                continue
            per[mk] = per.get(mk, 0) + 1
            order.append(x["row"])
        rows = [r for _, _, r in sorted(em, key=lambda x: (x[0], x[1]))] + order
        return [self._pub_row(r, now) for r in rows]

    def public(self, result, now):
        """career_board.json["challenges"] (10.7), or None while C2 is not live (B1 omits the key: 6.1 bytes)."""
        now = _num(now)
        if now is None or not self._exports_on(now):
            return None
        r = self.R(now)
        b = r["budget"]
        parts = {p: self.on(p, now) for p in PARTS}
        doc = {"v": 1, "parts": parts,
               "rules": {"prize": list(r["player"]["prize"]), "stake": list(r["player"]["stake"]),
                         "window_min": r["player"]["window_min"], "window_days": r["player"]["window_days"],
                         "open_max": r["player"]["open_max"], "make_week": r["player"]["make_week"],
                         "entries_max": r["player"]["entries_max"], "invite_max": r["player"]["invite_max"],
                         "winners_max": r["player"]["winners_max"], "fund": list(r["emergent"]["fund"]),
                         "pot_max": r["emergent"]["pot_max"], "money_wins_day": r["player"]["money_wins_day"],
                         "pair_net_7d": r["player"]["pair_net_7d"], "recv_net_7d": r["player"]["recv_net_7d"],
                         "money_days": 3, "budget": {"min": b["public_min"], "max": b["public_max"],
                                                     "per_online": b["per_online"]}},
               "rotd": None, "open": [], "list": [], "records": [], "together": None, "events": [], "recent": [],
               "pioneers": []}
        today = _day_of(now)
        if parts["generated"]:
            bd = self._rotd_row(today, now, store=False)
            if bd and bd["rk"]:
                order = sorted(bd["board"].items(), key=lambda x: (x[1], x[0]))
                board, prev = [], None
                for s, v in order[:r["rotd"]["board_max"]]:
                    board.append({"driver": self._shown(s, now), "ms": v[0], "gap_ms": 0 if prev is None else v[0] - prev})
                    prev = v[0]
                drive = sum(1 for s, _ in order if self._est(s, now, "drive"))
                y = self.rotd.get(_day_add(today, -1))
                doc["rotd"] = {"date": today, "route_key": bd["rk"], "route": bd["route"], "money": bd["money"],
                               "xp": bd["xp"], "point": self._point(bd["rk"]), "count": len(order),
                               "laurel": drive >= r["rotd"]["laurel_min"], "board": board,
                               "yesterday": {"route": y["route"], "fastest": self._shown(y["fastest"], now) if y.get("fastest") else ""}
                               if y and y.get("rk") else {"route": "", "fastest": ""}}
        rows = self._public_rows(now)
        doc["open"] = rows[:b["export_open"]]
        doc["list"] = rows[:b["export_list"]]
        if parts["emergent"] or self.em_route:
            recs = []
            for rk, rec in self.rec.items():
                iid = self.em_route.get(rk)
                item = self.rows.get(iid) if iid else None
                n = len(self.rlast.get(rk) or {})
                lg = getattr(self.x, "legend", None)
                legend = lg(rk) if callable(lg) else None
                recs.append((0 if item else 1, -n, rk, {
                    "route_key": rk, "route": self._rname(rk), "holder": self._shown(rec["sid"], now), "ms": rec["ms"],
                    "since": rec["ts"][:16], "standing_days": int(max(0, now - rec["t"]) // DAY_S),
                    "tried": len(item["tried"]) if item else 0,
                    "bounty": self._pub_row(item, now)["reward"]["minted"] if item else 0,
                    "pot": sum(v[1] for k, v in item["held"].items() if k.startswith("pot|")) if item else 0,
                    # 2026-12-20 (6.2) review: a legend we cannot name shows nothing (never a raw Steam ID, D8b)
                    "item": iid or "", "legend": (self._shown(legend, now) if isinstance(legend, str) and legend in self._people()
                                                  else "")[:40],
                    "point": self._point(rk)}))
            doc["records"] = [x[3] for x in sorted(recs, key=lambda x: (x[0], x[1], x[2]))[:20]]
            # 6.2 Pioneer: routes first finished before start show their pioneer too, with the date (the laurel and
            # the badge count from the part's start)
            doc["pioneers"] = [{"route": self._rname(rk), "driver": self._shown(v["sid"], now), "at": v["ts"][:16]}
                               for rk, v in sorted(self.pio.items(), key=lambda kv: (-kv[1]["t"], kv[0]))[:10]]
        g = self.goals.get(_week_of(today))
        if parts["community"] and g:
            drivers = sum(1 for (w, s), v in self.wk_mine.items() if w == g["week"] and v.get(g["metric"], 0) > 0)
            doc["together"] = {"week": g["label"], "metric": g["metric"], "title": g["title"], "target": g["target"],
                               "total": g["total"], "drivers": drivers, "need": self.R(now)["community"]["min_contributors"],
                               "min": g["min"], "money": g["money"], "state": g["state"],
                               "done_at": _hm_of(g["done_at"]) if g.get("done_at") else ""}
        if parts["events"]:
            evs = []
            for row in sorted(self.rows.values(), key=lambda r: (r["from"], r["id"])):
                if row["owner"] != "crew" or row.get("scope") != "open" or row["id"] in self.s["mod"]["hide"]:
                    continue
                if row["from"] > now + WEEK_S or row["state"] in ("offered",):
                    continue
                going = sum(1 for s, (tt, g2) in (self.rsvp.get(row["id"]) or {}).items() if g2 and self._est(s, now, "drive"))
                tm = row["terms"]
                evs.append({"id": row["id"], "fmt": row["fmt"], "crew": row.get("crew") or "", "tag": row.get("tag") or "",
                            "c1": _int(row.get("c1")), "c2": _int(row.get("c2")), "title": row["title"],
                            "place": str(tm.get("place") or "")[:40], "start": _hm_of(row["from"]),
                            "mins": int((row["to"] - row["from"]) // 60), "scope": "open",
                            "x": _int(tm.get("x")), "z": _int(tm.get("z")),
                            "r": _int(tm.get("r"), self.R(now)["events"]["meet_r"]),
                            "wps": [[_int(p[0]), _int(p[1])] for p in (tm.get("wps") or []) if isinstance(p, (list, tuple)) and len(p) >= 2],
                            "going": going})
            doc["events"] = evs[:30]
        doc["recent"] = list(reversed(self.recent[-10:]))
        while len(_dumps(doc).encode("utf-8")) > PUBLIC_MAX_BYTES and (doc["list"] or doc["recent"]):
            if doc["list"]:
                doc["list"].pop()
            else:
                doc["recent"].pop()
        return doc

    def _rows_by(self, key, result, now):
        """-- engine500 -- the rows sorted by (key, id): once per export instead of six times per driver."""
        m = self._sorted
        if m is None or not isinstance(result, dict) or m[0] is not result or m[1] != now or m[2] != len(self.rows):
            m = self._sorted = (result, now, len(self.rows), {})
        if key not in m[3]:
            m[3][key] = sorted(self.rows.values(), key=lambda r: (r[key], r["id"]))
        return m[3][key]

    def private(self, sid, result, now):
        """me.challenges for one driver (10.7), or None while C2 is not live. At most 6 KB."""
        now = _num(now)
        if now is None or not self._exports_on(now) or not sid:
            return None
        today = _day_of(now)
        ok, why = self._eligible(sid, now)
        elig = {"money": ok, "why": why}
        doc = {"today": {"date": today, "rotd": None}, "eligible": elig, "picks": [], "next": [], "mine": [],
               "personal": [], "invites": [], "going": [], "crew_events": [], "rivals": [], "together": None,
               "history": [], "laurels": [], "influence": {}, "prefs": self._prefs_doc(sid, now), "limits": {},
               "points": []}
        bd = self.rotd.get(today)
        if bd and bd.get("rk"):
            order = sorted(bd["board"].items(), key=lambda x: (x[1], x[0]))
            pos = next((i for i, (s, _) in enumerate(order) if s == sid), None)
            if pos is not None:
                doc["today"]["rotd"] = {"pos": pos + 1, "of": len(order), "ms": order[pos][1][0],
                                        "gap_ms": 0 if pos == 0 else order[pos][1][0] - order[pos - 1][1][0]}
        if self.on("generated", now) and today == self.day:
            rows = self._ensure_picks(sid, today, store=False) or []
            doc["picks"] = [{k: p[k] for k in ("id", "cat", "tpl", "title", "route_key", "target_ms", "count", "prog",
                                                "done", "pays")} for p in rows[:2]]
        mine = []
        for row in self._rows_by("to", result, now):
            role = None
            if row["owner"] in ("player", "crew") and row.get("maker") == sid:
                role = "maker"
            elif sid in (row.get("entrants") or {}):
                role = "entrant"
            elif row["fmt"] == "duel" and row.get("to_sid") == sid and row["state"] == "live":
                role = "duel"
            if role is None:
                continue
            ent = (row.get("entrants") or {}).get(sid) or {}
            can = []
            if role == "maker" and row["state"] in ("upcoming", "open", "offered") and (not row.get("entrants") or row["fmt"] == "duel") \
                    and (row["owner"] != "crew" or now < row["from"]):
                can.append("cancel")
            if role == "entrant" and not ent.get("tries"):
                can.append("leave")
            if row["owner"] == "crew" and row["fmt"] in POS_FMTS and row["from"] - row["checkin_s"] <= now <= row["to"]:
                can.append("checkin")
            mine.append({"id": row["id"], "fmt": row["fmt"], "title": row["title"], "role": role,
                         "me": {"tries": _int(ent.get("tries")), "best_ms": _int(ent.get("best_ms")), "place": 0},
                         "can": can, "eligible": elig})
        doc["mine"] = mine[:12]
        pers = []
        for row in self._rows_by("to", result, now):
            if row["fmt"] == "answer" and row.get("for") == sid:
                pers.append({"id": row["id"], "fmt": "answer", "title": row["title"], "route_key": row["terms"]["route"],
                             "route": self._rname(row["terms"]["route"]), "target_ms": row["terms"]["target_ms"],
                             "ends": _hm_of(row["to"]), "by": self._shown(row["by"], now)})
            elif row["fmt"] == "bounty" and row.get("prev") == sid:
                pers.append({"id": row["id"], "fmt": "bounty", "title": "Take it back: " + row["title"],
                             "route_key": row["terms"]["route"], "route": self._rname(row["terms"]["route"]),
                             "target_ms": row["terms"]["target_ms"], "ends": _hm_of(row["to"]),
                             "by": self._shown(row["by"], now)})
        for row in self._rows_by("to", result, now):
            if row["fmt"] != "bounty" or row.get("prev") == sid or row.get("by") == sid or len(pers) >= 2:
                continue                        # contenders within contender_pct (105 %) of the target
            own = self.bests.get((sid, row["terms"]["route"]))
            if own is not None and own * 100 <= row["terms"]["target_ms"] * self.R(now)["emergent"]["contender_pct"]:
                pers.append({"id": row["id"], "fmt": "bounty", "title": row["title"], "route_key": row["terms"]["route"],
                             "route": self._rname(row["terms"]["route"]), "target_ms": row["terms"]["target_ms"],
                             "ends": _hm_of(row["to"]), "by": self._shown(row["by"], now)})
        doc["personal"] = pers[:2]
        inv = []
        sc = self._scope(sid, now) if self._cb() is not None else None
        for row in self._rows_by("made_t", result, now):
            if row["fmt"] == "duel" and row["state"] == "offered" and row.get("to_sid") == sid:
                inv.append({"id": row["id"], "fmt": "duel", "title": row["title"], "from": self._shown(row["maker"], now),
                            "stake": int(row.get("stake") or 0), "route": self._rname(row["terms"].get("route") or ""),
                            "accept_by": _hm_of(row.get("accept_by") or row["to"])})
            elif row["owner"] == "player" and row.get("scope") == "invite" and sid in (row.get("inv") or []) \
                    and sid not in row["entrants"]:
                inv.append({"id": row["id"], "fmt": row["fmt"], "title": row["title"], "from": self._shown(row["maker"], now),
                            "stake": 0, "route": self._rname(row["terms"].get("route") or ""), "accept_by": _hm_of(row["to"])})
            elif row["owner"] == "crew" and sc and self._crew_asks(row, sc, sid, now):
                inv.append({"id": row["id"], "fmt": row["fmt"], "title": row["title"] or row["fmt"],
                            "from": self._crew_label(row.get("crew")), "stake": int(row.get("stake") or 0),
                            "route": self._rname(row["terms"].get("route") or "") if row["terms"].get("route") else "",
                            "accept_by": _hm_of(row["from"] - 30 * 60)})
        for it in inv:                          # 2026-12-20 (6.2) the site's invite list reads `by` (B9)
            it["by"] = it["from"]
        doc["invites"] = inv[:5]
        going, crew_ev = [], []
        for row in self._rows_by("from", result, now):
            if row["owner"] != "crew":
                continue
            rs = (self.rsvp.get(row["id"]) or {}).get(sid)
            if rs and rs[1] and row["fmt"] in POS_FMTS:
                tm = row["terms"]
                going.append({"id": row["id"], "x": _int(tm.get("x")), "z": _int(tm.get("z")),
                              "r": _int(tm.get("r"), self.R(now)["events"]["meet_r"]), "start": _hm_of(row["from"]),
                              "end": _hm_of(row["to"]), "in": bool(row["from"] - row["checkin_s"] <= rs[0] <= row["to"])})
            mem = bool(sc and sc.get("crew") in ([row.get("crew"), row.get("vs")] + list(row.get("acc") or [])))
            if mem and (row.get("scope") in ("crew", "crews") or row["fmt"] == "vs"):
                ros = row.get("rosters") or {}
                other = row.get("vs") if sc.get("crew") == row.get("crew") else row.get("crew")
                crew_ev.append({"id": row["id"], "fmt": row["fmt"], "kind": row["terms"].get("kind") or "",
                                "title": row["title"] or row["fmt"],
                                "vs": self._crew_label(other) if row["fmt"] == "vs" else "",
                                "route": self._rname(row["terms"].get("route") or "")
                                if row["terms"].get("route") else "", "start": _hm_of(row["from"]),
                                "end": _hm_of(row["to"]), "stake": int(row.get("stake") or 0),
                                "roster": [self._name(s) for s in (ros.get(sc.get("crew")) or [])] if sc else [],
                                "state": row["state"]})
        doc["going"] = going[:3]
        doc["crew_events"] = crew_ev[:6]
        doc["rivals"] = [{"driver": self._name(o), "score": int(s), "w": int(w), "l": int(l),
                          "last": _hm_of(last) if last else ""} for o, s, w, l, last in self.rivals(sid, now)]
        g = self.goals.get(_week_of(today))
        if g:
            doc["together"] = {"mine": (self.wk_mine.get((g["week"], sid)) or {}).get(g["metric"], 0), "min": g["min"],
                               "paid": sid in g.get("paid", [])}
        doc["history"] = list(reversed(self.my_hist.get(sid) or []))[:20]
        doc["laurels"] = self.laurels(sid)[:20]
        inf = self.infl.get(sid) or {}
        doc["influence"] = {"played": self.played_30d(sid, now), "tried_mine": int(inf.get("tried_mine", 0)),
                            "funded_paid": int(inf.get("funded_paid", 0))}
        r = self.R(now)["player"]
        open_n, week_n, _ = self._made_counts(sid, now)
        duels_today = sum(1 for t, to, st in self.duels.get(sid, ()) if _day_of(t) == today)
        doc["limits"] = {"open_left": max(0, r["open_max"] - open_n), "make_left_week": max(0, r["make_week"] - week_n),
                         "entries_left": max(0, r["entries_max"] - self._open_entries(sid)),
                         "money_wins_left_today": max(0, r["money_wins_day"] - self.cap.get(("wins_d", sid, today), 0)),
                         "duels_left_today": max(0, r["duel"]["offers_day"] - duels_today),
                         "recv_net_left": max(0, r["recv_net_7d"] - self._recv_net(sid, now))}
        pts = []
        for row in self._rows_by("to", result, now):
            if row["fmt"] == "bounty":
                pt = self._point(row["terms"]["route"])
                if pt:
                    pts.append({"id": row["id"], "x": pt[0], "z": pt[1],
                                "label": f'Bounty {_money_text(self._pub_row(row, now)["reward"]["minted"])}'})
        doc["points"] = pts[:6]
        doc["next"] = self._next_items(sid, doc, result, now)
        while len(_dumps(doc).encode("utf-8")) > PRIVATE_MAX_BYTES:
            for k in ("history", "laurels", "mine", "crew_events", "invites", "points"):
                if doc[k]:
                    doc[k].pop()
                    break
            else:
                break
        return doc

    def _next_items(self, sid, doc, result, now):
        """The engine's Next-pill candidates (10.10 items 3-5 and 7-8, in that order)."""
        out = []
        for m in doc["mine"]:
            row = self.rows.get(m["id"])
            if row and row["to"] - now <= DAY_S and m["role"] in ("entrant", "duel", "maker"):
                rk = row["terms"].get("route") or ""
                out.append({"k": "entered", "label": "Challenge", "text": f'{row["title"]} · {self._rname(rk)}' if rk else row["title"],
                            "prog": 0, "ends": _hm_of(row["to"]), "point": self._point(rk), "id": row["id"]})
        items = ((result or {}).get("contracts") or {}).get("items") if isinstance(result, dict) else None
        for k in items or ():
            if isinstance(k, dict) and sid not in (k.get("done") or {}):
                bd = self.rotd.get(_day_of(now))
                is_rotd = _int(k.get("slot")) == 1 and bd and bd.get("rk") and k.get("route_key") == bd["rk"]
                pos = doc["today"]["rotd"]
                text = (f'{bd["route"]} · P{pos["pos"]}/{pos["of"]}' if is_rotd and pos else str(k.get("title") or ""))
                out.append({"k": "rotd" if is_rotd else "contract", "label": "Route of the Day" if is_rotd else "Contract",
                            "text": text[:60], "prog": 0, "ends": "", "point": self._point(k.get("route_key")) if k.get("route_key") else None,
                            "id": ""})
                break
        for p in doc["personal"][:1]:
            out.append({"k": "personal", "label": "Answer back" if p["fmt"] == "answer" else "Take it back",
                        "text": f'Beat {_lt(p["target_ms"])} · {p["route"]}', "prog": 0, "ends": p["ends"],
                        "point": self._point(p["route_key"]), "id": p["id"]})
        for p in doc["picks"]:
            if not p["done"]:
                out.append({"k": "pick", "label": "For you", "text": p["title"], "prog": p["prog"], "ends": "",
                            "point": self._point(p["route_key"]) if p["route_key"] else None, "id": p["id"]})
                break
        tg = doc.get("together")
        g = self.goals.get(_week_of(_day_of(now)))
        if tg and g and tg["mine"] < tg["min"] and g["state"] == "open":
            out.append({"k": "together", "label": "Together",
                        "text": f'{g["total"]}/{g["target"]} {METRIC_WORDS.get(g["metric"], g["metric"])} · you {tg["mine"]}/{tg["min"]}',
                        "prog": tg["mine"], "ends": "", "point": None, "id": g["id"]})
        return out[:6]

    def site_events(self, now):
        """ch_events (site only, top level of evo_private.json): position events live or starting within 24 h,
        at most events.live_max (10); `in` = the private keys with a standing check-in. None while events are off."""
        now = _num(now)
        if now is None or not self._exports_on(now) or not self.on("events", now):
            return None
        r = self.R(now)["events"]
        out = []
        for row in sorted(self.rows.values(), key=lambda x: (x["from"], x["id"])):
            if row["owner"] != "crew" or row["fmt"] not in POS_FMTS or row["state"] in ("offered",):
                continue
            if row["from"] > now + DAY_S or row["to"] < now - r["keep_h"] * 3600:
                continue
            tm = row["terms"]
            ins = sorted(_pk(s) for s, (tt, g) in (self.rsvp.get(row["id"]) or {}).items()
                         if g and row["from"] - row["checkin_s"] <= tt <= row["to"])[:50]
            need = _int(tm.get("need_min"), 10) if row["fmt"] == "meet" else (_int(tm.get("need_active"), 10)
                                                                             if row["fmt"] == "drift" else len(tm.get("wps") or []))
            out.append({"id": row["id"], "fmt": row["fmt"], "x": _int(tm.get("x")), "z": _int(tm.get("z")),
                        "r": _int(tm.get("r"), r["meet_r"] if row["fmt"] == "meet" else r["drift_r"]),
                        "wps": [[_int(p[0]), _int(p[1])] for p in (tm.get("wps") or []) if isinstance(p, (list, tuple)) and len(p) >= 2],
                        "start": int(row["from"]), "end": int(row["to"]), "need": need, "in": ins})
        return out[:r["live_max"]]


def _t_of(e):
    """A ledger entry's own clock (epoch "t"), else its ts (the engine's _t_of)."""
    t = e.get("t")
    if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0 and math.isfinite(t):
        return float(t)
    return _ts_epoch(e.get("ts"))


# ---------------------------------------------------------------- check_action for C2's kinds (5.3, 5.4, 7.2, 7.4)
def _resolve(result, name):
    want = _collapse(name)
    hits = [s for s, p in (result.get("people") or {}).items() if isinstance(p, dict) and p.get("name_ts")
            and _collapse(p.get("driver")) == want]
    if not hits:
        raise ValueError("no career under that name")
    if len(hits) > 1:
        raise ValueError("more than one driver uses that name")
    return hits[0]


def _cleaner_of(cb):
    """crews2's clean_text, found through the CrewBook's own module (the engine loads modules by path)."""
    if cb is None:
        return None
    mod = sys.modules.get(type(cb).__module__)
    fn = getattr(mod, "clean_text", None) if mod is not None else None
    if fn is None:
        fn = getattr(getattr(type(cb), "fail", None), "__globals__", {}).get("clean_text")
    return fn if callable(fn) else None


def check(book, c, sid, p, action, params, base, now, result, on_nords=None):
    """check_action for C2's kinds -> (ledger entry, message); ValueError(player message). Every amount, window and
    resolved Steam ID is decided here and stored in the entry; the fold only re-checks what depends on order."""
    if book is None or not isinstance(book, Book):
        raise ValueError("challenges are not open yet")
    params = params if isinstance(params, dict) else {}
    t = float(_num(now) if _num(now) is not None else base.get("t"))
    if not book._live(t):
        raise ValueError("challenges are not open yet")
    book.advance(t)
    s = book.R(t)
    result = result if isinstance(result, dict) else {}
    if action == "ch_prefs":
        return _check_prefs(book, sid, params, base, t)
    if action == "ch_att":
        return _check_att(book, sid, params, base, t, on_nords)
    row = None
    if action != "ch_create":
        iid = str(params.get("ch") or "")
        if not CH_RE.match(iid):
            raise ValueError("that challenge is no longer open")
        row = book.rows.get(iid)
        if row is None:
            raise ValueError("that challenge is no longer open")
    if action == "ch_create":
        return _check_create(book, c, sid, p, params, base, t, s, result)
    if action == "ch_cancel":
        if row["owner"] == "player":
            if row["maker"] != sid:
                raise ValueError("only the driver who made it can cancel")
            if row["fmt"] == "duel" and row["state"] != "offered":
                raise ValueError("an accepted duel cannot be cancelled")
            if row["fmt"] != "duel" and row["entrants"]:
                raise ValueError("somebody entered already: it runs to its end")
        elif row["owner"] == "crew":
            if t >= row["from"]:
                raise ValueError("it started: it cannot be cancelled any more")
            if sid != row["maker"]:
                cb = result.get("crew_book")
                crd = (getattr(cb, "crews", None) or {}).get(row.get("crew")) if cb is not None else None
                if not (crd and cb.can(crd, sid, "events") and cb.rank(crd, sid) > cb.rank(crd, row["maker"])):
                    raise ValueError("only its creator or a higher rank with the events right can cancel")
        else:
            raise ValueError("that challenge cannot be cancelled")
        held = sum(v[1] for k, v in (row.get("held") or {}).items() if v[0] == row["maker"])
        return dict(base, type="ch_cancel", ch=row["id"]), ("challenge cancelled" + (f": {_money_text(held)} back" if held else ""))
    if action == "ch_enter":
        if sid in row["entrants"]:
            raise ValueError("you entered already")
        if not book._row_open_for(row, t):
            raise ValueError("that challenge is no longer open")
        if row["owner"] == "player":
            if row["fmt"] == "duel":
                raise ValueError("a duel is accepted, not entered")
            if sid == row["maker"]:
                raise ValueError("you cannot enter your own challenge")
            if not book._scope_ok(row, sid, t):
                raise ValueError("that challenge is not open to you")
            if book._open_entries(sid) >= s["player"]["entries_max"]:
                raise ValueError(f'you have {s["player"]["entries_max"]} open entries: finish one first')
        elif row["owner"] == "crew":
            if row["fmt"] not in ("race", "record"):
                raise ValueError("check in at the event instead")
            if row["fmt"] == "race" and t >= row["from"]:
                raise ValueError("registration closed at the start")
            if not book._scope_ok(row, sid, t):
                raise ValueError("that event is not open to you")
        else:
            raise ValueError("that challenge needs no entry")
        ok, why = book._eligible(sid, t)
        return dict(base, type="ch_enter", ch=row["id"]), ("entered" + ("" if ok else " (result only: " + why + ")"))
    if action == "ch_leave":
        ent = row["entrants"].get(sid)
        if ent is None:
            raise ValueError("you did not enter it")
        if ent["tries"] > 0:
            raise ValueError("you drove it already: the entry stays")
        if row["owner"] == "crew" and row["fmt"] == "race" and t >= row["from"]:
            raise ValueError("the race started: the entry stays")   # 2026-12-20 (6.2) review: as _f_leave
        return dict(base, type="ch_leave", ch=row["id"]), "you left the challenge"
    if action in ("ch_accept", "ch_decline") and row["owner"] == "crew" and row.get("scope") == "crews" \
            and row["fmt"] != "vs":                 # 2026-12-20 (6.2) a joint event: the named crew answers (crews2 C-scopes)
        cb = result.get("crew_book")
        sc = cb.scope_of(sid, t) if cb is not None else None
        crew = sc.get("crew") if isinstance(sc, dict) else None
        if not crew or crew == row.get("crew") or crew not in (row.get("crews") or []):
            raise ValueError("that event was not offered to your crew")
        if crew in (row.get("acc") or []) or crew in (row.get("dec") or []):
            raise ValueError("your crew answered already")
        crd = (getattr(cb, "crews", None) or {}).get(crew)
        if crd is not None and not cb.can(crd, sid, "events"):
            raise ValueError("you need the events right of your crew")
        if row["state"] != "upcoming" or t > row["from"] - 30 * 60:
            raise ValueError("a joint event is answered at least 30 minutes before the start")
        if action == "ch_decline":
            return dict(base, type="ch_decline", ch=row["id"]), "joint event declined"
        return dict(base, type="ch_accept", ch=row["id"], stake=0), "joint event accepted: your crew can check in there"
    if action in ("ch_accept", "ch_decline"):
        if row["state"] != "offered":
            raise ValueError("that challenge is no longer open")
        if row["fmt"] == "duel":
            if row["to_sid"] != sid:
                raise ValueError("that duel was not offered to you")
            if action == "ch_decline":
                return dict(base, type="ch_decline", ch=row["id"]), "duel declined"
            if t > row.get("accept_by", row["to"]):
                raise ValueError("that duel offer ran out")
            st = int(row.get("stake") or 0)
            if st:
                if not book.on("money", t):
                    raise ValueError("challenge prizes are paused")
                if f'stake|{row["maker"]}' not in (row.get("held") or {}):     # review challenges #1
                    raise ValueError("that duel offer ran out")
                if not book._est(sid, t, "journal"):
                    raise ValueError(f"a staked duel needs both drivers at the 3rd day: {WHY_LEVEL}")
                if (p or {}).get("money", 0) < st:
                    raise ValueError("not enough money for that stake")
                bets = result.get("bets") or {}
                if book.busy(sid) or any((b.get("state") == "active" and sid in (b.get("from"), b.get("to")))
                                         or (b.get("state") == "offered" and b.get("from") == sid) for b in bets.values()):
                    raise ValueError("finish or cancel your open bet or duel first")
            return dict(base, type="ch_accept", ch=row["id"], stake=st), \
                (f"duel accepted: both stakes of {_money_text(st)} are held, the lower time wins" if st
                 else "duel accepted: the lower time on the route wins")
        if row["fmt"] == "vs":
            cb = result.get("crew_book")
            sc = cb.scope_of(sid, t) if cb is not None else None
            if not isinstance(sc, dict) or sc.get("crew") != row.get("vs"):
                raise ValueError("that versus was not offered to your crew")
            crd = (getattr(cb, "crews", None) or {}).get(row.get("vs"))
            if crd is not None and not cb.can(crd, sid, "versus"):
                raise ValueError("you need the versus right of your crew")
            if action == "ch_decline":
                return dict(base, type="ch_decline", ch=row["id"]), "versus declined"
            if t > row["from"] - 30 * 60:
                raise ValueError("a versus is accepted at least 30 minutes before the start")
            st = int(row.get("stake") or 0)
            if st and (p or {}).get("money", 0) < st:
                raise ValueError("not enough money for the stake")
            if st and not book.on("money", t):
                raise ValueError("challenge prizes are paused")
            return dict(base, type="ch_accept", ch=row["id"], stake=st), "versus accepted: pick your roster"
        raise ValueError("that challenge needs no answer")
    if action == "ch_rsvp":
        if row["owner"] != "crew":
            raise ValueError("that is not an event")
        going = params.get("going")
        if not isinstance(going, bool):
            raise ValueError("say going or not going")
        if t > row["to"]:
            raise ValueError("that event is over")
        if not book._scope_ok(row, sid, t):
            raise ValueError("that event is not open to you")
        inside = row["from"] - row["checkin_s"] <= t <= row["to"]
        msg = ("checked in: your minutes count from 5 minutes before the start" if going and inside
               else "you said going" if going else "you said not going")
        return dict(base, type="ch_rsvp", ch=row["id"], going=going), msg
    if action == "ch_fund":
        if row["fmt"] != "bounty" or row["state"] != "open":
            raise ValueError("you can add money to an open record bounty only")
        if t > row["to"]:                   # 2026-12-20 (6.2) review: open until to + grace, but _f_fund stops at to
            raise ValueError("that bounty has ended")
        if not book.on("money", t):
            raise ValueError("challenge prizes are paused")
        if not book._est(sid, t, "drive"):
            raise ValueError("add to bounties from your 3rd driving day")
        amount = _int(params.get("amount"), -1)
        lo, hi = s["emergent"]["fund"]
        if not lo <= amount <= hi:
            raise ValueError(f"a top-up is {_money_text(lo)} to {_money_text(hi)}")
        if (p or {}).get("money", 0) < amount:
            raise ValueError("not enough money: the top-up is held from your wallet now")
        if f"pot|{sid}" in row["held"]:
            raise ValueError("you added to this bounty already")
        pots = sorted(v[1] for k, v in row["held"].items() if k.startswith("pot|"))
        total, cap = sum(pots), s["emergent"]["pot_max"]
        # 2026-12-20 (6.2) review: the same test as _f_fund, so a top-up the fold would drop is refused here
        if total + amount > cap and (not pots or amount <= pots[0] or total - pots[0] + amount > cap):
            raise ValueError("the pot is full")
        return dict(base, type="ch_fund", ch=row["id"], amount=amount), \
            f"{_money_text(amount)} added to the bounty: it goes to the driver who takes it, else it comes back"
    if action == "ch_roster":
        if row["fmt"] != "vs" or row["state"] not in ("upcoming", "offered"):
            raise ValueError("rosters are for an accepted versus")
        if t >= row["from"]:
            raise ValueError("rosters close at the start")
        cb = result.get("crew_book")
        if cb is None:
            raise ValueError("crew activities are not open yet")
        sc = cb.scope_of(sid, t)
        side = sc.get("crew") if isinstance(sc, dict) else None
        if side not in (row.get("crew"), row.get("vs")):
            raise ValueError("that versus is not your crew's")
        crd = (getattr(cb, "crews", None) or {}).get(side)
        if crd is not None and not cb.can(crd, sid, "versus"):
            raise ValueError("you need the versus right of your crew")
        names = params.get("names") if isinstance(params.get("names"), list) else []
        n = max(2, min(4, _int(row["terms"].get("n"), 2)))
        if not 1 <= len(names) <= n:
            raise ValueError(f"a roster has up to {n} names")
        sids = []
        for nm in names:
            hits = [s2 for s2, q in (result.get("people") or {}).items() if q.get("name_ts")
                    and _collapse(q.get("driver")) == _collapse(nm)
                    and isinstance(cb.scope_of(s2, t), dict) and cb.scope_of(s2, t).get("crew") == side]
            if len(hits) != 1:
                raise ValueError(f"{str(nm)[:40]} is not in your crew")
            if hits[0] in sids:
                raise ValueError("a name is in the roster twice")
            sids.append(hits[0])
        return dict(base, type="ch_roster", ch=row["id"], sids=sids), f"roster set: {len(sids)} drivers"
    raise ValueError("unknown action")


def _check_prefs(book, sid, params, base, t):
    pr = params.get("prefs") if isinstance(params.get("prefs"), dict) else params
    out = {}
    if "like" in pr:
        out["like"] = [x for x in (pr.get("like") or []) if x in CATS][:3]
    if "hide" in pr:
        hide = [x for x in (pr.get("hide") or []) if x in CATS][:3]
        out["hide"] = hide
    if "len" in pr:
        if pr["len"] not in ("short", "any"):
            raise ValueError("length is short or any")
        out["len"] = pr["len"]
    if "fav" in pr:
        fav = [x for x in (pr.get("fav") or []) if isinstance(x, str) and ROUTE_RE.match(x)][:3]
        known = {rk for rk in book.rec}
        if any(f not in known for f in fav):
            raise ValueError("pick a route from the list")
        out["fav"] = fav
    for k in ("rivals", "public"):
        if k in pr:
            if not isinstance(pr[k], bool):
                raise ValueError(f"{k} is on or off")
            out[k] = pr[k]
    if "invites" in pr:
        if pr["invites"] not in ("anyone", "crew", "rivals", "off"):
            raise ValueError("invites: anyone, crew, rivals or off")
        out["invites"] = pr["invites"]
    if not out:
        raise ValueError("nothing to save")
    return dict(base, type="ch_prefs", prefs=out), "challenge picks saved: they change from tomorrow"


def _check_att(book, sid, params, base, t, on_nords):
    iid = str(params.get("ch") or "")
    row = book.rows.get(iid) if CH_RE.match(iid) else None
    if row is None or row.get("owner") != "crew" or row["fmt"] not in POS_FMTS:
        raise ValueError("no such event")
    if t > row["to"] + row["decide_s"]:
        raise ValueError("too late for that event")
    rs = (book.rsvp.get(iid) or {}).get(sid)
    if not rs or not rs[1] or not (row["from"] - row["checkin_s"] <= rs[0] <= row["to"]):
        raise ValueError("no check-in for that event")
    first, last = _num(params.get("first")), _num(params.get("last"))
    if first is None or last is None or last < first:
        raise ValueError("bad attendance times")
    if first < row["from"] - row["early_s"] or last > row["to"] + 300:
        raise ValueError("attendance outside the event window")
    if on_nords is not None:
        if on_nords(sid, first) is False or on_nords(sid, last) is False:
            raise ValueError("not on the Nords server at that time")
    mins, active, wp = _int(params.get("mins"), -1), _int(params.get("active")), _int(params.get("wp"))
    if mins < 0 or mins > (last - first) / 60 + 1 or mins > (row["to"] - row["from"]) / 60 + 5:
        raise ValueError("bad minutes")
    if active < 0 or active > mins or wp < 0 or wp > len(row["terms"].get("wps") or []):
        raise ValueError("bad attendance values")
    cur = (book.att.get(iid) or {}).get(sid) or {}
    done = _int(params.get("done"))
    if not (mins > _int(cur.get("mins")) or active > _int(cur.get("active")) or wp > _int(cur.get("wp"))
            or (done and not _int(cur.get("done")))):
        raise ValueError("nothing new")
    return dict(base, type="ch_att", ch=iid, mins=mins, active=active, first=first, last=last, wp=wp, done=done,
                final=params.get("final") is True), "attendance noted"


def _check_create(book, c, sid, p, params, base, t, s, result):
    fmt = str(params.get("fmt") or "")
    if fmt not in PLAYER_FMTS + CREW_FMTS:
        raise ValueError("pick what kind of challenge")
    if fmt in CREW_FMTS:
        return _check_create_crew(book, sid, p, params, base, t, s, result, fmt)
    prize, stake = _int(params.get("prize")), _int(params.get("stake"))
    # 1. the part and money
    if not book.on("player", t):
        ps = book.s["part_start"].get("player")
        raise ValueError("player challenges open on " + (_day_of(ps) if ps and ps > t else "a later date"))
    if (prize or stake) and not book.on("money", t):
        raise ValueError("challenge prizes are paused")
    # 2. the drive level
    if not book._est(sid, t, "drive"):
        raise ValueError("make challenges from your 3rd driving day")
    # 3. moderation
    if _pk(sid) in book.s["mod"]["no_make"] or sid in book.s["mod"]["no_make"]:
        raise ValueError("making challenges is paused for you")
    # 4. caps
    pr = s["player"]
    if fmt != "duel":
        open_n, week_n, _ = book._made_counts(sid, t)
        if open_n >= pr["open_max"]:
            raise ValueError(f'you have {pr["open_max"]} open challenges: wait for one to end')
        if week_n >= pr["make_week"]:
            raise ValueError(f'that is {pr["make_week"]} challenges this week: make more next week')
    # 5-6. the route and the maker's own proof
    rk = str(params.get("route") or "")
    if not ROUTE_RE.match(rk) or (rk not in book.rec and rk not in ((result.get("best") or {}) if isinstance(result, dict) else {})):
        raise ValueError("pick a route from the list")
    own = book.bests.get((sid, rk))
    if own is None:
        own = ((result.get("best") or {}).get(rk) or {}).get(sid)
    target = _int(params.get("target"), 0)
    count = _int(params.get("count"), 0)
    if fmt in ("route", "count") and own is None:
        raise ValueError("drive it yourself first")
    if fmt == "time":
        target = target // 100 * 100
        if own is None:
            raise ValueError("drive it yourself first")
        if target <= 0 or own > target:
            raise ValueError(f"set a time you have driven: your best on {book._rname(rk)} is {_lt(own)}")
    if fmt == "count":
        if not 2 <= count <= 10:
            raise ValueError("a count is 2 to 10 finishes")
        if target:
            target = target // 100 * 100
            if own > target:
                raise ValueError(f"set a time you have driven: your best on {book._rname(rk)} is {_lt(own)}")
    # 7. the window
    start = _num(params.get("start"))
    start = t if start is None or start < t else float(start)
    mins = _int(params.get("mins"), 0)
    lo_min = pr["duel_window_min"] if fmt == "duel" else pr["window_min"]
    if not lo_min <= mins <= pr["window_days"] * 1440 or start > t + pr["ahead_days"] * DAY_S:
        raise ValueError("a challenge runs 30 minutes to 7 days" if fmt != "duel" else "a duel runs 60 minutes to 7 days")
    end = start + mins * 60
    # 8. money
    if fmt == "duel":
        if prize:
            raise ValueError("a duel has a stake, not a prize")
        if stake and not pr["stake"][0] <= stake <= pr["stake"][1]:
            raise ValueError(f'a stake is {_money_text(pr["stake"][0])} to {_money_text(pr["stake"][1])}')
        if stake and (p or {}).get("money", 0) < stake:
            raise ValueError("not enough money: the stake is held from your wallet now")
    else:
        if stake:
            raise ValueError("only a duel has a stake")
        if prize and not pr["prize"][0] <= prize <= pr["prize"][1]:
            raise ValueError(f'a prize is {_money_text(pr["prize"][0])} to {_money_text(pr["prize"][1])}')
        if prize and (p or {}).get("money", 0) < prize:
            raise ValueError("not enough money: the prize is held from your wallet now")
    # 9. scope
    scope = str(params.get("scope") or "public")
    inv, crew = [], ""
    if fmt == "duel":
        scope = "pair"
    elif scope == "crew":
        cb = result.get("crew_book")
        sc = cb.scope_of(sid, t) if cb is not None else None
        if not isinstance(sc, dict) or not sc.get("crew"):
            raise ValueError("you are not in a crew")
        crew = sc["crew"]
    elif scope == "invite":
        names = params.get("invite") if isinstance(params.get("invite"), list) else []
        if not 1 <= len(names) <= pr["invite_max"]:
            raise ValueError(f'invite 1 to {pr["invite_max"]} drivers')
        for nm in names:
            o = _resolve(result, nm)
            if o == sid:
                raise ValueError("you cannot invite yourself")
            if not _invites_ok(book, o, sid, t):
                raise ValueError(f"{book._name(o)} does not take invites from you")
            if o not in inv:
                inv.append(o)
    elif scope not in ("public", "all"):
        raise ValueError("pick who can enter")
    scope = {"public": "all"}.get(scope, scope)
    # 10. the title
    route_name = book._rname(rk)
    title = params.get("title")
    if title:
        title = clean_title(title, _cleaner_of(result.get("crew_book")))
    else:
        title = {"route": f"Finish {route_name}", "time": f"Under {_lt(target)} on {route_name}",
                 "count": f"{count} finishes on {route_name}", "duel": f"Duel on {route_name}"}[fmt][:40]
    # 11. reserved 6.2.x keys
    if any(params.get(k) for k in RESERVED_KEYS) or params.get("kind") in ("race", "drag"):
        raise ValueError("coming in a later update")
    if any(params.get(k) for k in CREW_ONLY_KEYS):
        raise ValueError("that is a crew event field")
    terms = {"route": rk}
    if fmt == "duel":
        # 12. duels (5.4)
        to = _resolve(result, params.get("to"))
        if to == sid:
            raise ValueError("you cannot duel yourself")
        if not _invites_ok(book, to, sid, t):
            raise ValueError(f"{book._name(to)} does not take duels from you")
        dr = pr["duel"]
        day = _day_of(t)
        mine = [x for x in book.duels.get(sid, ()) if _day_of(x[0]) == day]
        if len(mine) >= dr["offers_day"]:
            raise ValueError(f'you can offer {dr["offers_day"]} duels a day: try again tomorrow')
        if sum(1 for x in mine if x[1] == to) >= dr["pair_day"]:
            raise ValueError(f'you already offered {book._name(to)} {dr["pair_day"]} duels today: try again tomorrow')
        if any(r2["fmt"] == "duel" and r2["state"] in ("offered", "live") and {r2["maker"], r2["to_sid"]} == {sid, to}
               for r2 in book.rows.values()):
            raise ValueError(f"you already have an open duel with {book._name(to)}")
        if stake:
            if not book._est(sid, t, "journal") or not book._est(to, t, "journal"):
                raise ValueError(f"a staked duel needs both drivers at the 3rd day: {WHY_LEVEL}")
            bets = result.get("bets") or {}
            if book.busy(sid) or any((b.get("state") == "active" and sid in (b.get("from"), b.get("to")))
                                     or (b.get("state") == "offered" and b.get("from") == sid) for b in bets.values()):
                raise ValueError("finish or cancel your open bet or duel first")
            if book.busy(to):                   # 2026-12-20 (6.2) review: _duel_caps_ok drops this offer in the fold
                raise ValueError(f"{book._name(to)} already has an open bet or duel")
            sh = ((c or {}).get("shop") or {}).get("bet") if isinstance(c, dict) else None
            sh = sh if isinstance(sh, dict) else {}
            per_day, per_pair = _int(sh.get("offers_per_day"), 10), _int(sh.get("offers_per_pair_per_day"), 3)
            bet_mine = [b for b in bets.values() if b.get("from") == sid and str(b.get("offered") or "")[:10] == day]
            n_st, per = book.offers(sid, day)
            if len(bet_mine) + n_st >= per_day:
                raise ValueError(f"you can offer {per_day} bets or staked duels a day: try again tomorrow")
            if sum(1 for b in bet_mine if b.get("to") == to) + per.get(to, 0) >= per_pair:
                raise ValueError(f"you already offered {book._name(to)} {per_pair} bets or staked duels today")
        terms["kind"] = "time"
        accept_by = min(t + dr["accept_h"] * 3600, end - dr["accept_end_min"] * 60)
        if accept_by <= t:
            raise ValueError("a duel must leave time to accept: start it later or make it longer")
        entry = dict(base, type="ch_create", ch=ch_id(base["sig"]), fmt="duel", terms=terms, prize=0, stake=stake,
                     scope="pair", inv=[], to_sid=to, crew="", title=title)
        entry["from"], entry["to"] = start, end
        return entry, (f"duel offered to {book._name(to)}" + (f": {_money_text(stake)} stake held" if stake else "")
                       + "; it waits for an answer up to 24 hours")
    if fmt == "time":
        terms["target_ms"] = target
    if fmt == "count":
        terms["count"] = count
        if target:
            terms["target_ms"] = target
    mode = "best" if (fmt == "time" and params.get("mode") == "best") else "first"
    winners = 1 if mode == "best" else max(1, min(pr["winners_max"], _int(params.get("winners"), 1)))
    attempts = _int(params.get("attempts"), 0)
    if attempts not in (0, 1, 3):
        raise ValueError("attempts: all, 1 or 3")
    terms.update(mode=mode, winners=winners, attempts=attempts)
    entry = dict(base, type="ch_create", ch=ch_id(base["sig"]), fmt=fmt, terms=terms, prize=prize, stake=0,
                 scope=scope, inv=inv, to_sid="", crew=crew, title=title)
    entry["from"], entry["to"] = start, end
    return entry, (f"challenge made: {title}" + (f" ({_money_text(prize)} prize held)" if prize else ""))


def _invites_ok(book, target, maker, t):
    v = book._pref(target, "invites", t)
    if v == "anyone":
        return True
    if v == "off":
        return False
    if v == "rivals":
        return maker in {o for o, *_ in book.rivals(target, t)}
    a, b = book._scope(target, t), book._scope(maker, t)
    return bool(a and b and a.get("crew") == b.get("crew"))


def _check_create_crew(book, sid, p, params, base, t, s, result, fmt):
    cb = result.get("crew_book")
    ev = s["events"]
    if cb is None or not book.on("events", t) or fmt not in ev["formats"]:
        raise ValueError("crew activities are not open yet")
    prize, stake = _int(params.get("prize")), _int(params.get("stake"))
    if (prize or stake) and not book.on("money", t):
        raise ValueError("challenge prizes are paused")
    if not book._est(sid, t, "drive"):
        raise ValueError("make challenges from your 3rd driving day")
    scope = str(params.get("scope") or "crew")
    if scope not in ev["scopes"]:
        raise ValueError("pick crew, open or crews")
    start = _num(params.get("start"))
    if start is None or start < t + 3600 or start > t + 14 * DAY_S:
        raise ValueError("an event starts 60 minutes to 14 days from now")
    start = float(start)
    if fmt in ("record", "counter", "goal"):
        days = _int(params.get("days"))
        if not 1 <= days <= 14:
            raise ValueError("it runs 1 to 14 days")
        end = start + days * DAY_S
    else:
        mins = _int(params.get("mins"))
        lo, hi = (30, 7 * 1440) if fmt == "vs" else (15, 120)
        if not lo <= mins <= hi:
            raise ValueError("it runs 30 minutes to 7 days" if fmt == "vs" else "it runs 15 to 120 minutes")
        end = start + mins * 60
    metric = str(params.get("metric") or "")
    if fmt in ("counter", "goal") or (fmt == "vs" and params.get("kind") == "counter"):
        if metric not in S_METRICS + C_METRICS:
            raise ValueError("pick what counts")
    money_metric = metric in ev["money_metrics"]
    if prize and not (fmt in ("race", "record") or (fmt == "counter" and money_metric)):
        raise ValueError("drag and job counters count for points, not money" if fmt in ("counter", "vs")
                         else "this event has no prize")
    if stake and not (fmt == "vs" and (params.get("kind") in ("race", "time") or money_metric)):
        raise ValueError("drag and job counters count for points, not money")
    pr = s["player"]
    for amt, rng, word in ((prize, pr["prize"], "prize"), (stake, pr["stake"], "stake")):
        if amt and not rng[0] <= amt <= rng[1]:
            raise ValueError(f"a {word} is {_money_text(rng[0])} to {_money_text(rng[1])}")
        if amt and (p or {}).get("money", 0) < amt:
            raise ValueError(f"not enough money: the {word} is held from your wallet now")
    sc = cb.scope_of(sid, t)
    crew = sc.get("crew") if isinstance(sc, dict) else ""
    terms = {}
    rules = cb.rules_v2(t) if hasattr(cb, "rules_v2") else {}
    rules = rules if isinstance(rules, dict) else {}
    if fmt in POS_FMTS:
        x, z = _num(params.get("x")), _num(params.get("z"))
        if fmt == "cruise":
            wps = params.get("wps") if isinstance(params.get("wps"), list) else []
            wps = [[int(w[0]), int(w[1])] for w in wps if isinstance(w, (list, tuple)) and len(w) >= 2
                   and _num(w[0]) is not None and _num(w[1]) is not None]
            if not 2 <= len(wps) <= 8:
                raise ValueError("a cruise has 2 to 8 points")
            terms.update(wps=wps, x=wps[0][0], z=wps[0][1], r=ev["wp_r"])
        else:
            if x is None or z is None:
                raise ValueError("pick a place")
            terms.update(x=int(x), z=int(z), r=ev["meet_r"] if fmt == "meet" else ev["drift_r"])
        pay = ((rules.get("pay") or {}).get("attend") if isinstance(rules.get("pay"), dict) else None)
        if pay is not None:                     # 2026-12-20 (6.2) crews2's number when its rules show it; else crews2
            terms["pay"] = _int(pay, CREW_FALLBACK["attend"])   # reads its own rule at the event's creation
        mins_total = int((end - start) // 60)
        terms["need_min"] = min(10, max(1, mins_total // 3)) if fmt == "meet" else 0
        terms["need_active"] = ev["drift_need"] if fmt == "drift" else 0
    if fmt in ("race", "record") or (fmt == "vs" and params.get("kind") in ("race", "time")):
        rk = str(params.get("route") or "")
        if not ROUTE_RE.match(rk) or (rk not in book.rec and rk not in (result.get("best") or {})):
            raise ValueError("pick a route from the list")
        terms["route"] = rk
    if fmt == "record":
        rt = cb.record_target(crew, terms["route"], t)
        if not isinstance(rt, dict) or not rt.get("ms"):
            raise ValueError("your crew has no time on that route yet")
        terms.update(target_ms=_int(rt["ms"]), holder=str(rt.get("sid") or ""))
        att = _int(params.get("attempts"), 0)
        if att not in (0, 1, 3):
            raise ValueError("attempts: all, 1 or 3")
        terms["attempts"] = att
    if fmt in ("counter", "goal") or (fmt == "vs" and params.get("kind") == "counter"):
        terms["metric"] = metric
    if fmt == "goal":
        gm = (rules.get("limits") or {}).get("goal_min") if isinstance(rules.get("limits"), dict) else None
        gmin = _int((gm or CREW_FALLBACK["goal_min"]).get(metric), 1)
        per = _int(params.get("per_head"))
        if per < gmin:
            raise ValueError(f"at least {gmin} {METRIC_WORDS.get(metric, metric)} per driver")
        terms["per_head"] = per
    if fmt == "counter":
        days = int(round((end - start) / DAY_S))
        terms["baseline"] = _crew_baseline(book, crew, metric, days, start, rules)
    vs, crews = "", []
    if fmt == "vs":
        kind = str(params.get("kind") or "")
        if kind not in ("race", "time", "counter"):
            raise ValueError("coming in a later update" if kind == "drag" else "pick race, time or counter")
        vs = str(params.get("vs") or "")
        if not vs or vs == crew or vs not in (getattr(cb, "crews", None) or {vs: 1}):
            raise ValueError("pick the other crew")
        terms.update(kind=kind, n=max(2, min(4, _int(params.get("n"), 2))),
                     points=list(((rules.get("limits") or {}).get("points") if isinstance(rules.get("limits"), dict)
                                  else None) or CREW_FALLBACK["points"]))
        crews = [vs]
        scope = "crews"
    elif scope == "crews":
        crews = [str(x) for x in (params.get("crews") or []) if isinstance(x, str)][:3]
        if not crews:
            raise ValueError("pick up to 3 crews")
    for k in ("place", "theme"):
        if params.get(k):
            terms[k] = str(params[k])[:40]
    title = params.get("title")
    cleaner = _cleaner_of(cb)
    title = clean_title(title, cleaner) if title else f"{fmt.title()} event"
    if params.get("desc"):
        try:
            terms["desc"] = str(cleaner(str(params["desc"])[:200], "ch_desc") if cleaner else str(params["desc"])[:200])
        except ValueError:
            raise ValueError("pick another description")
    ch = ch_id(base["sig"])
    row = {"id": ch, "owner": "crew", "fmt": fmt, "scope": scope, "crew": crew, "crews": crews, "vs": vs,
           "terms": terms, "from": start, "to": end, "prize": prize, "stake": stake, "maker": sid, "title": title,
           "by": crew, "sid": sid, "desc": terms.get("desc", ""), "theme": terms.get("theme", "")}
    why = cb.can_create(sid, row, t, True)     # 2026-12-20 (6.2) crews2 filters the title, desc and theme here (C3)
    if why:
        raise ValueError(str(why))
    entry = dict(base, type="ch_create", ch=ch, fmt=fmt, terms=terms, prize=prize, stake=stake, scope=scope, inv=[],
                 to_sid="", crew=crew, crews=crews, vs=vs, title=title)
    entry["from"], entry["to"] = start, end
    return entry, f"{fmt} announced for {_hm_of(start)}" + (f" ({_money_text(prize or stake)} held)" if prize or stake else "")


def _crew_baseline(book, crew, metric, days, start, rules):
    """1.2 x the crew's own average for the same metric and length over the previous 30 days (no history: the goal
    minimum), fixed in the terms at creation (7.3)."""
    cb = book._cb()
    total, have = 0, False
    lo = _day_of(start - 30 * DAY_S)
    hi = _day_of(start)
    for (s, d), m in book.cnt.items():
        if lo <= d < hi and metric in m:
            sc = cb.scope_of(s, start) if cb is not None else None
            if isinstance(sc, dict) and sc.get("crew") == crew:
                total += m[metric]
                have = True
    gm = (rules.get("limits") or {}).get("goal_min") if isinstance(rules.get("limits"), dict) else None
    if not have:
        return _int((gm or CREW_FALLBACK["goal_min"]).get(metric), 1)
    factor = Fraction(str((rules.get("limits") or {}).get("counter_factor", "1.2"))) if isinstance(rules.get("limits"), dict) \
        else CREW_FALLBACK["counter_factor"]
    avg = Fraction(total) * max(1, days) / 30
    return int(avg * factor)


# ---------------------------------------------------------------- the weekly report (home, off-hours)
def report(result, now=None):
    """The R20 numbers of 11.2 from a compute's result (counts only: never a name, a Steam ID or the salt)."""
    book = (result or {}).get("c2_book")
    if not isinstance(book, Book):
        return ["challenges: no book (off, or before start)"]
    now = float(now if now is not None else (result.get("now") or book.clock or 0))
    lo = now - WEEK_S
    runs = sum(m.get("finishes", 0) for (s, d), m in book.cnt.items() if d >= _day_of(lo))
    closed = [book.closed[i] for i in book.hist if i in book.closed]
    act = sum(1 for r in closed if r["fmt"] == "bounty" and r["state"] in ("taken", "defended") and (r.get("closed_t") or 0) >= lo)
    ent = sorted(len(r.get("entrants") or {}) for r in closed if r.get("owner") == "player" and r["fmt"] != "duel")
    hidden = {}
    for sid, lst in book.prefs.items():
        for c in (lst[-1][2].get("hide") or []) if lst else []:
            hidden[c] = hidden.get(c, 0) + 1
    refunded = sum(m["refunded"] for m in book.money.values())
    won = sum(m["won"] for m in book.money.values())
    crew = [r for r in closed if r.get("owner") == "crew"]
    att_money = sum(1 for r in crew for k in (r.get("keys") or []) if "|crew|" in k)
    done = len({s for (s, d), rows in book.picks.items() for p in rows if p["done"]})
    out = ["challenges report (counts only)",
           f"1. journal runs in the last 7 days: {runs}",
           f"2. drivers with a pick done today: {done}",
           f"3. record bounties acted on in 7 days: {act}",
           f"4. median entrants per player challenge: {ent[len(ent) // 2] if ent else 0}",
           f"5. categories hidden in ch_prefs: {', '.join(f'{k} {v}' for k, v in sorted(hidden.items())) or 'none'}",
           f"6. escrow refunded {refunded} against paid {won}",
           f"7. pairs at a net cap: {sum(1 for k in book.flows if book._flow_net(k[0], k[1], now) >= book.R(now)['player']['pair_net_7d'])}",
           f"8. crew events closed: {len(crew)}, held {sum(1 for r in crew if r['state'] == 'held')}, "
           f"attendance pay orders {att_money}",
           f"faults {book._faults}, ignored {book._ignored}, warnings {len(book.warn)}"]
    return out


def r10_bench(days=365, drivers=50, per_day=20, routes=40, parts=None):
    """2026-12-20 (6.2) R10 (13.2): a synthetic year of runs (drivers x per_day a day over `routes` time-attack routes)
    through the Book alone, in the engine's call order, every part on from day 1 (or `parts`). Returns (runs, seconds,
    faults). Pure and in memory: no file, no config, no network. Off-hours only (it is a heavy job)."""
    import time as _time

    class _Ctx:
        def __init__(self, ppl):
            self.people = ppl
            self.names = {s: p["driver"] for s, p in ppl.items()}

        def person(self, sid):
            return self.people.get(sid)

        def route_name(self, kind, aid):
            return f"Route {aid}"

        def pay(self, p, ts, what, route, money, xp, public=True, src=None):
            p["money"] = p.get("money", 0) + int(money)

        def award(self, sid, kind, key, at, what, money, xp):
            return None

        def established(self, sid, day, level, t):
            return True

        def pair_weight(self, a, b, t, kind):
            return 1.0

        def pair_event(self, a, b, t, kind):
            return None

    sids = ["7656119" + str(9100000000 + i) for i in range(drivers)]
    ppl = {s: {"driver": f"driver{i}", "money": 10 ** 9, "name_ts": "2026-11-01 10:00:00"} for i, s in enumerate(sids)}
    on = {"enabled": True, "start": "2027-01-04 00:00:00", "generated": True, "emergent": {"on": True},
          "player": {"on": True}, "community": {"on": True}, "events": {"on": True}}
    on.update(parts or {})
    book = Book(settings({"challenges": on}), _Ctx(ppl))
    base = datetime.datetime(2027, 1, 4).timestamp()
    n, secs = 0, 0.0
    for d in range(days):                       # a day of entries is built untimed (the engine's work), then folded
        day0 = _ts_epoch(_day_add("2027-01-04", d) + " 00:00:00") or base + d * DAY_S
        batch = []
        for k in range(per_day * drivers):
            n += 1
            tt = day0 + 8 * 3600 + k * (14 * 3600 // (per_day * drivers))
            ts = _ts_of(tt)
            batch.append((tt, {"type": "run", "ts": ts, "seq": n, "sig": f"run|{ts}|{n}",
                               "sid": sids[(k * 7 + d) % drivers], "kind": "TIMEATTACK",
                               "aid": f"{(k * 13 + d) % routes:04d}", "ms": 250000 + (n * 7919) % 30000}))
        t0 = _time.perf_counter()
        for tt, e in batch:
            book.advance(tt)
            pre = book.before_run(e["kind"] + ":" + e["aid"], e["sid"], e["ms"])
            book.on_run(e, ppl[e["sid"]], pre, False)
            book.seen(e)
        secs += _time.perf_counter() - t0
    t0 = _time.perf_counter()
    book.advance(base + (days + 1) * DAY_S)
    return n, secs + _time.perf_counter() - t0, book.faults()[0]


if __name__ == "__main__":
    if "--r10" in sys.argv:                     # off-hours only, at idle priority
        runs, secs, faults = r10_bench()
        print(f"R10: {runs} runs through the Book in {secs:.1f} s ({secs / max(1, runs) * 1e6:.1f} us a run), "
              f"faults {faults}")
        sys.exit(0)
    if "--report" in sys.argv:
        import os
        import time as _time
        here = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, here)
        import evo_career as _ec                # home only, off-hours (the module itself never imports the engine)
        t0 = _time.time()
        try:                                    # a compute without an export: nothing is written
            _c = _ec.config()
            _entries = _ec.all_entries()
            res = _ec.compute(_entries, _c, _ec._learned_names(_entries, _c, None))
        except Exception as exc:                # the report prints counts only; a failure says what failed
            print(f"challenges report: compute failed ({type(exc).__name__})")
            sys.exit(1)
        print(f"compute {(_time.time() - t0):.2f} s")
        for line in report(res):
            print(line)
    else:
        print("usage: python evo_challenges.py --report | --r10   (home, off-hours; prints counts and times only)")
