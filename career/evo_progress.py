"""EVO Progression 2.0 and the realism bonus (6.2): PROGRESSION2_SPEC 9.1 in full.

2026-12-20 (6.2): pure, stdlib only, no file I/O. The engine (evo_career.py) loads it with _mod62("evo_progress") and
calls the Fold only through _pg(name, *a), which never raises. Everything is off until progress.start; the parts
open by dated rows (P2 8.1, INTEGRATION_62 2.3). Nothing inside the fold reads the wall clock: every time comes from
the entries, and finish(result, now) and the exports get their now from the caller (2.8 rule 1).

Layout: rules and switches (8.1) - the Fold (realism 5.2-5.6, scenes 3, XP sources 7.2, sponsor terms 4.2, drift,
Local Legend, loyalty) - exports (8.4) - config_diff_rows, report, check_show.

Plan-silent choices (also in release62/reports/B4.md):
- a dated row's "from" may be a day or a full timestamp. A day-keyed call (xp_for, licence_locks, part_pm with a
  "YYYY-MM-DD") applies a row from its whole local day; a timestamp-keyed call (levels, realism decisions, exports)
  applies it from its exact time. day=None applies every row.
- 2026-12-20 (6.2) review: the xp_sources catch-up row (7.2) comes at the first entry at or after the row's exact
  time. A pay counts for it only when its own row got no XP and xp_sources was off at the pay's time, so the catch-up
  is exact whether the engine asks xp_for with the day or with the ts (nothing paid twice, nothing lost).
- after start, enabled and realism cannot be switched off (9.2): a false is a warning. scenes, profile, xp_sources and
  loyalty_union latch the same way once a row turned them on. scenes_frozen may be lifted again.
- levels are a ladder: level n+1 is checked only once level n is reached (several in one step are fine).
"""
import bisect
import copy
import datetime
import hashlib
import heapq
import json
import math
import re
import time

SCENES = ("ta", "racing", "drag", "drift", "clean", "jobs", "police", "meets", "business", "explore", "cars")
HOME = {"ta": "skill", "racing": "skill", "drag": "skill", "drift": "skill", "clean": "skill", "jobs": "skill",
        "police": "skill", "meets": "social", "business": "economic", "explore": "legacy", "cars": "legacy"}
DIMS = ("identity", "economic", "social", "skill", "legacy")
PARTS = ("car", "licence", "clean")
ACT_KINDS = ("run", "race", "club", "drag", "job", "convoy", "bust", "event")

SCENE_NAMES = {"ta": "Time attack", "racing": "Racing", "drag": "Drag", "drift": "Drift", "clean": "Clean driving",
               "jobs": "Jobs & navigation", "police": "Police", "meets": "Meets & organizing", "business": "Business",
               "explore": "Exploration", "cars": "Cars & collecting"}
CLASS_ORDER = ("street", "sports", "super", "race", "formula")
HOST_OPEN = False               # K16: can_host stays False in 6.2 (crewless hosting is 6.2.x)
CLEAN_DAY_KM = 5                # the Clean scene's "clean day" (3.2)
NO_TITLE_SCENES = ("explore",)  # Exploration reuses the map-tier titles (3.1)

DEFAULTS = {
    "enabled": False, "realism": False, "scenes": False, "profile": False, "xp_sources": False, "start": "",
    "gates": {"licence_locks": True},
    "real": {"car": 50, "licence": 50, "clean": 50, "max_pm": 200, "max_money_day": 1000, "max_xp_day": 30,
             "car_gate": True, "clean_km": 20, "grace_s": 60, "wait_h": 36, "gap_s": 180, "cam_tol_kmh": 20,
             "licence_days": 5, "licence_day_km": 5},
    "xp": {"job": 10, "convoy": 5, "bust": 10, "event": 10, "event_guest": 15, "event_host": 20, "emergent": 0,
           "cells": 5, "cells_per": 50, "cells_day": 30, "clean": 5, "clean_per_km": 20, "clean_day": 20,
           "drift_run": 2, "drift_day": 40},
    "open": {"drift": 0, "meets": 1, "business": 0},
    "drift": {"shadow": True, "runs_per_day": 5, "min_secs": 5, "max_secs": 600, "min_kmh": 20,
              "speed_slack_kmh": 20, "slip_deg": 15, "slip_posts": 2, "ang_tol_deg": 20, "square_m": 2000,
              "max_runs_per_day": 120},
    "host": {"meet": [["meets", 1]]},
    "models_km": 5,
    "legend": {"days": 30, "min_days": 3},
    "loyalty_union": False, "scenes_frozen": False,
    "levels": {}, "changes": [], "texts": {},
}
SWITCHES = ("enabled", "realism", "scenes", "profile", "xp_sources", "loyalty_union")
_LATCH = ("scenes", "profile", "xp_sources", "loyalty_union")
XP_RATES = ("job", "convoy", "bust", "event", "event_guest", "event_host", "emergent", "cells", "clean", "drift_run")

# dotted path -> (low, high, float?) for every number of the block (8.1 bounds)
_BOUNDS = {
    "real.car": (0, 100, 0), "real.licence": (0, 100, 0), "real.clean": (0, 100, 0), "real.max_pm": (0, 200, 0),
    "real.max_money_day": (0, 10000, 0), "real.max_xp_day": (0, 200, 0), "real.clean_km": (1, 200, 1),
    "real.grace_s": (10, 600, 0), "real.wait_h": (1, 168, 0), "real.gap_s": (30, 900, 0),
    "real.cam_tol_kmh": (5, 60, 0), "real.licence_days": (1, 30, 0), "real.licence_day_km": (1, 100, 1),
    "xp.job": (0, 100, 0), "xp.convoy": (0, 100, 0), "xp.bust": (0, 100, 0), "xp.event": (0, 100, 0),
    "xp.event_guest": (0, 100, 0), "xp.event_host": (0, 100, 0), "xp.emergent": (0, 100, 0), "xp.cells": (0, 100, 0),
    "xp.cells_per": (1, 1000, 0), "xp.cells_day": (0, 200, 0), "xp.clean": (0, 100, 0),
    "xp.clean_per_km": (1, 1000, 0), "xp.clean_day": (0, 200, 0), "xp.drift_run": (0, 100, 0),
    "xp.drift_day": (0, 200, 0),
    "drift.runs_per_day": (1, 50, 0), "drift.min_secs": (1, 600, 0), "drift.max_secs": (10, 3600, 0),
    "drift.min_kmh": (0, 300, 0), "drift.speed_slack_kmh": (0, 100, 0), "drift.slip_deg": (0, 90, 0),
    "drift.slip_posts": (0, 50, 0), "drift.ang_tol_deg": (0, 90, 0), "drift.square_m": (500, 10000, 0),
    "drift.max_runs_per_day": (1, 500, 0),
    "models_km": (0.1, 100, 1), "legend.days": (1, 365, 0), "legend.min_days": (1, 365, 0),
}

# 3.2 with the K8 metric ids. "any" = DNF: a level is met when every goal of at least one set is met.
LEVELS = {
    "ta": {"name": "Time attack", "levels": [
        {"name": "Apex Hunter", "any": [[["routes", 3], ["medal_routes", 1]], [["routes", 3], ["pbs", 3]]]},
        {"name": "Pace Setter", "any": [[["medal_routes", 5], ["silver_routes", 2]],
                                        [["consistent_routes", 3], ["silver_routes", 1]]]},
        {"name": "Benchmark", "any": [[["gold_routes", 3]], [["records", 5]], [["held_peak", 2]]]}]},
    "racing": {"name": "Racing", "levels": [
        {"name": "Contender", "any": [[["race_fin", 2]]]},
        {"name": "Front Runner", "any": [[["race_fin", 10], ["beaten_distinct", 3]], [["race_days", 7]]]},
        {"name": "Headliner", "any": [[["race_fin", 25], ["race_wins", 5], ["beaten_distinct", 5]],
                                      [["race_fin", 40], ["race_days", 15]]]}]},
    "drag": {"name": "Drag", "levels": [
        {"name": "Green Light", "any": [[["duels", 3]]]},
        {"name": "Bracket Racer", "any": [[["drag_wins", 10], ["drag_opps", 3]], [["drag_win_days", 7]]]},
        {"name": "Top Fuel", "any": [[["drag_wins", 30], ["drag_opps", 5]], [["drag_win_days", 20]]]}]},
    "drift": {"name": "Drift", "levels": [
        {"name": "Sideways", "any": [[["drift_days", 3]], [["drift_events", 1]]]},
        {"name": "Tandem Ready", "any": [[["drift_days", 10], ["drift_events", 2]],
                                         [["drift_days", 10], ["drift_squares", 3]]]},
        {"name": "Drift Icon", "any": [[["drift_days", 25], ["drift_hosted", 2]],
                                       [["drift_days", 25], ["drift_squares", 6], ["drift_months", 3]]]}]},
    "clean": {"name": "Clean driving", "levels": [
        {"name": "Steady Hands", "any": [[["clean_km", 50]]]},
        {"name": "Smooth Operator", "any": [[["clean_km", 250], ["clean_jobs", 10]],
                                            [["clean_km", 250], ["clean_days", 10]]]},
        {"name": "Model Driver", "any": [[["clean_km", 1000], ["clean_days", 20]]]}]},
    "jobs": {"name": "Jobs & navigation", "levels": [
        {"name": "Courier", "any": [[["jobs", 10]]]},
        {"name": "Route Pro", "any": [[["jobs", 50], ["job_kinds", 2], ["villages", 15]]]},
        {"name": "Dispatcher", "any": [[["jobs", 150], ["villages", 30], ["jobs_ontime", 20],
                                        ["jobs_efficient", 20]]]}]},
    "police": {"name": "Police", "levels": [
        {"name": "Cadet", "any": [[["busts", 1]], [["duty_min", 60]]]},
        {"name": "Pursuit Unit", "any": [[["busts", 10], ["bust_targets", 3]], [["bust_days", 7]]]},
        {"name": "Watch Commander", "any": [[["busts", 30], ["bust_targets", 5], ["busts_2star", 5]],
                                            [["bust_days", 20]]]}]},
    "meets": {"name": "Meets & organizing", "levels": [
        {"name": "Meet Goer", "any": [[["attended", 3], ["hosts_met", 2]]]},
        {"name": "Organizer", "any": [[["hosted_held", 2]]]},
        {"name": "Community Host", "any": [[["hosted_held", 8], ["guests", 5], ["reliability", 60]]]}]},
    "business": {"name": "Business", "levels": [
        {"name": "Dealmaker", "any": []}, {"name": "Patron", "any": []}, {"name": "Magnate", "any": []}]},
    "explore": {"name": "Exploration", "levels": [
        {"name": "Wanderer", "any": [[["map_pct", 10]]]},
        {"name": "Pathfinder", "any": [[["map_pct", 50]]]},
        {"name": "Eifel Atlas", "any": [[["map_pct", 90]]]}]},
    "cars": {"name": "Cars & collecting", "levels": [
        {"name": "Enthusiast", "any": [[["cars_5km", 5]], [["owned_peak", 2]]]},
        {"name": "Connoisseur", "any": [[["cars_5km", 15], ["classes_5km", 4]], [["classes_owned_peak", 3]]]},
        {"name": "Curator", "any": [[["cars_5km", 35], ["classes_5km", 5]],
                                    [["classes_owned_all", 5], ["owned_peak", 10]]]}]},
}
METRIC_TEXT = {
    "routes": "routes", "pbs": "personal bests", "records": "route records taken",
    "medal_routes": "routes with a medal", "silver_routes": "routes with silver or gold", "gold_routes": "routes with gold",
    "held_peak": "records held at once", "consistent_routes": "routes 3 times in a day within 1 %",
    "race_fin": "counted race finishes", "race_wins": "race wins", "beaten_distinct": "different drivers beaten",
    "race_days": "days with a counted race", "duels": "verified drag duels", "drag_wins": "drag wins",
    "drag_opps": "different drag opponents", "drag_win_days": "days with a drag win", "drift_days": "drift days",
    "drift_squares": "drift squares", "drift_months": "months with a drift day",
    "drift_events": "drift sessions attended", "drift_hosted": "drift sessions organised", "clean_km": "clean km",
    "clean_days": "days with 5 clean km", "clean_jobs": "clean jobs", "jobs": "paid jobs", "job_kinds": "job kinds",
    "villages": "different villages", "jobs_ontime": "jobs on time", "jobs_efficient": "efficient jobs",
    "busts": "busts", "bust_targets": "different drivers busted", "busts_2star": "busts on 2+ stars",
    "bust_days": "days with a bust", "duty_min": "duty minutes on the move", "attended": "held events attended",
    "hosts_met": "different organisers", "hosted_held": "held events organised with a guest",
    "guests": "different established guests", "reliability": "% reliability", "map_pct": "% of the map",
    "cars_5km": "car models driven 5 km", "classes_5km": "car classes driven",
    "owned_peak": "cars owned at once", "classes_owned_peak": "car classes owned at once",
    "classes_owned_all": "car classes owned",
}
METRICS = frozenset(METRIC_TEXT)
METRIC_ONE = {      # 2026-12-20 (6.2) the same texts for a count of 1 ("1 more drag win")
    "routes": "route", "pbs": "personal best", "records": "route record taken", "medal_routes": "route with a medal",
    "silver_routes": "route with silver or gold", "gold_routes": "route with gold", "held_peak": "record held at once",
    "consistent_routes": "route 3 times in a day within 1 %", "race_fin": "counted race finish", "race_wins": "race win",
    "beaten_distinct": "different driver beaten", "race_days": "day with a counted race", "duels": "verified drag duel",
    "drag_wins": "drag win", "drag_opps": "different drag opponent", "drag_win_days": "day with a drag win",
    "drift_days": "drift day", "drift_squares": "drift square", "drift_months": "month with a drift day",
    "drift_events": "drift session attended", "drift_hosted": "drift session organised", "clean_days": "day with 5 clean km",
    "clean_jobs": "clean job", "jobs": "paid job", "job_kinds": "job kind", "villages": "different village",
    "jobs_ontime": "job on time", "jobs_efficient": "efficient job", "busts": "bust", "bust_targets": "different driver busted",
    "busts_2star": "bust on 2+ stars", "bust_days": "day with a bust", "duty_min": "duty minute on the move",
    "attended": "held event attended", "hosts_met": "different organiser", "hosted_held": "held event organised with a guest",
    "guests": "different established guest", "cars_5km": "car model driven 5 km", "classes_5km": "car class driven",
    "owned_peak": "car owned at once", "classes_owned_peak": "car class owned at once", "classes_owned_all": "car class owned",
}
TEXTS = {
    "part_car": "Your car", "part_licence": "Valid licence", "part_clean": "No fines",
    "how_car": "a car you own, your free starter, or one rented today",
    "how_licence": "1 point or more; at 0, {days} clean driving days or the course",
    "how_clean": "{km} km without a fine since the last restart",
    "row_what": "Realism bonus", "row_route": "Realism", "xp_route": "Scenes",
    "xp_clean": "Clean driving", "xp_cells": "Exploring", "xp_drift": "Drift runs",
    "xp_retro": "XP for earlier jobs and busts",
    "why_fine": "camera fine", "why_unc": "camera passed too fast, no fine reported",
    "why_sil": "app silent while online", "why_rules": "realism rules off", "why_fake": "fake plate",
    "profile_later": "your profile opens later", "show_refused": "pick up to 3 scenes you have a level in",
}
_PART_WORD = {"car": "car", "licence": "licence", "clean": "no fines"}
_WHY = {"fine": "why_fine", "unc": "why_unc", "sil": "why_sil", "rules": "why_rules", "fake": "why_fake"}

_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
_FROM_RE = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?$")
_SQ_RE = re.compile(r"^-?\d{1,3}:-?\d{1,3}$")
_SCENE_ID_RE = re.compile(r"^[a-z]{2,10}$")
_SID_RE = re.compile(r"7656119\d{10}")                  # 2026-12-20 (6.2) review: masked in errors() (dashboard, check62)
_IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_PIECE_KM_PER_S = 0.09          # 324 km/h (8.2 bound)
_RP_EVENT_BEFORE_S, _RP_EVENT_GRACE_S = 5, 45     # the engine's EVO event window (evo_career RP_EVENT_*)
_RP_NOT_EVENTS = ("GARAGE",)
_PREP = {}                      # sha256 of the block -> prepared rules (2.8 rule 10: never keyed by the day alone)


# ------------------------------------------------------------------------------------------------ small helpers
def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(v) else None


def _int(v, default=0):
    if isinstance(v, bool):
        return default
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return default


def _epoch(ts):
    """Same as the engine's _epoch: a naive local "YYYY-MM-DD HH:MM:SS" -> epoch (0.0 when malformed)."""
    s = str(ts)
    try:
        return datetime.datetime(int(s[0:4]), int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]),
                                 int(s[17:19])).timestamp()
    except (ValueError, IndexError, OverflowError):
        return 0.0


def _ts_of(t):
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
    except (OverflowError, ValueError, OSError, TypeError):
        return ""


def _local_day(t):
    try:
        return time.strftime("%Y-%m-%d", time.localtime(t))
    except (OverflowError, ValueError, OSError, TypeError):
        return ""


def _hit_epoch(e):
    """The engine's _rp_hit_epoch: the box queue time in the entry's ref ("box|<id>|<epoch>"), else its ts."""
    parts = str(e.get("ref") or "").split("|")
    if len(parts) == 3 and parts[0] == "box" and parts[2].isdigit():
        return float(parts[2])
    return _epoch(e.get("ts"))


def _due(e):
    """C2 1.3: due = max(ts, seen) for journal lines; ledger entries use their ts."""
    a = _epoch(e.get("ts"))
    s = e.get("seen")
    return max(a, _epoch(s)) if isinstance(s, str) and s else a


def _day_add(day, n):
    try:
        return (datetime.date.fromisoformat(day) + datetime.timedelta(days=n)).isoformat()
    except (TypeError, ValueError):
        return ""


def _money(n):
    return f"€{int(n):,}"


def _pct(pm):
    """pm (per mille) -> a percent for the exports (5, 2.5)."""
    return pm // 10 if pm % 10 == 0 else round(pm / 10, 1)


def _block(c):
    b = c.get("progress") if isinstance(c, dict) else None
    return b if isinstance(b, dict) else {}


def _norm(name):
    return " ".join(str(name or "").lower().split())


def _merge_sorted_len(iv):
    """Total length of a list of (a, b) intervals, overlaps counted once."""
    tot, cur_a, cur_b = 0.0, None, None
    for a, b in sorted(iv):
        if cur_b is None or a > cur_b:
            if cur_b is not None:
                tot += cur_b - cur_a
            cur_a, cur_b = a, b
        elif b > cur_b:
            cur_b = b
    if cur_b is not None:
        tot += cur_b - cur_a
    return tot


# ------------------------------------------------------------------------------------------------ rules (8.1)
def _bounded_merge(base, over, path, warn):
    for k, v in over.items():
        if not isinstance(k, str) or k in ("changes", "from", "start") or k.startswith("_"):
            continue
        pth = path + k
        if path == "" and k == "levels":
            _merge_levels(base, v, warn)
            continue
        if path == "" and k == "texts":
            if not isinstance(v, dict):
                warn("progress: texts must be a block")
                continue
            for tk, tv in v.items():
                if isinstance(tk, str) and isinstance(tv, str):
                    if len(tv) > 200:
                        warn(f"progress: texts.{tk} cut to 200 characters")
                    base["texts"][tk] = tv[:200]
                else:
                    warn("progress: texts take short strings")
            continue
        if path == "" and k == "host":
            if not isinstance(v, dict):
                warn("progress: host must be a block")
                continue
            for hk, hv in v.items():
                ok = isinstance(hk, str) and isinstance(hv, list) and all(
                    isinstance(x, list) and len(x) == 2 and x[0] in SCENES and _int(x[1], -1) in (1, 2, 3)
                    for x in hv)
                if ok:
                    base["host"][hk] = [[x[0], _int(x[1])] for x in hv]
                else:
                    warn(f"progress: host.{hk} must be a list of [scene, level]")
            continue
        if path == "" and k == "open":
            if not isinstance(v, dict):
                warn("progress: open must be a block")
                continue
            for sk, sv in v.items():
                n = _num(sv)
                if sk not in SCENES or n is None:
                    warn(f"progress: open.{sk} is not a scene level limit")
                    continue
                base["open"][sk] = int(min(3, max(0, n)))
            continue
        if k not in base:
            warn("progress: unknown key " + pth)
            continue
        cur = base[k]
        if isinstance(cur, dict):
            if isinstance(v, dict):
                _bounded_merge(cur, v, pth + ".", warn)
            else:
                warn(f"progress: {pth} must be a block")
        elif isinstance(cur, bool):
            if isinstance(v, bool):
                base[k] = v
            else:
                warn(f"progress: {pth} must be true or false")
        elif isinstance(cur, (int, float)):
            n = _num(v)
            if n is None:
                warn(f"progress: {pth} must be a number")
                continue
            b = _BOUNDS.get(pth)
            if b:
                lo, hi, fl = b
                nv = min(hi, max(lo, n))
                if nv != n:
                    warn(f"progress: {pth} {v} is outside {lo}..{hi}, {nv:g} is used")
                base[k] = float(nv) if fl else int(nv)
            else:
                base[k] = n if isinstance(cur, float) else int(n)
        elif isinstance(cur, str):
            if isinstance(v, str):
                base[k] = v[:200]
            else:
                warn(f"progress: {pth} must be text")
        elif isinstance(cur, list):
            if isinstance(v, list):
                base[k] = copy.deepcopy(v)
            else:
                warn(f"progress: {pth} must be a list")
    return base


def _merge_levels(base, v, warn):
    """levels overrides replace a whole scene: {"name", "levels": [{"name", "any": [[[metric, n], ...], ...]}]}.
    An unknown metric makes its set unmeetable (kept, marked) and warns; a bad shape drops the override."""
    if not isinstance(v, dict):
        warn("progress: levels must be a block")
        return
    for sc, spec in v.items():
        if sc not in SCENES or not isinstance(spec, dict) or not isinstance(spec.get("levels"), list) \
                or not 1 <= len(spec["levels"]) <= 3:
            warn(f"progress: levels.{sc} ignored (a scene with 1 to 3 levels)")
            continue
        out, ok = [], True
        for i, lv in enumerate(spec["levels"]):
            if not isinstance(lv, dict) or not isinstance(lv.get("name"), str) or not lv["name"].strip() \
                    or not isinstance(lv.get("any"), list):
                ok = False
                break
            sets = []
            for st in lv["any"]:
                if not isinstance(st, list) or not st:
                    ok = False
                    break
                goals, bad = [], False
                for g in st:
                    n = _num(g[1]) if isinstance(g, list) and len(g) == 2 else None
                    if n is None or not isinstance(g[0], str):
                        ok = False
                        break
                    if g[0] not in METRICS:
                        bad = True
                        warn(f"progress: unknown metric {g[0]} in levels.{sc} level {i + 1}: that set cannot be met")
                    goals.append([g[0], int(min(100000, max(1, n)))])
                if not ok:
                    break
                sets.append({"g": goals, "x": bad} if bad else goals)
            if not ok:
                break
            out.append({"name": lv["name"].strip()[:40], "any": sets})
        if not ok:
            warn(f"progress: levels.{sc} ignored (bad level shape)")
            continue
        base["levels"][sc] = {"name": str(spec.get("name") or LEVELS[sc]["name"])[:40], "levels": out}


def _prep(c):
    """The block, bounded and prepared once per distinct content: base rules, the dated rows in from order, the
    rules after each row (k rows applied), every warning, and when each switch turns on. Keyed by the sha256 of
    the block's canonical JSON, so a config changed in a running process is seen by the next call (2.8 rule 10)."""
    blk = _block(c)
    try:
        raw = json.dumps(blk, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        raw = repr(blk)
    sha = hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()
    hit = _PREP.get(sha)
    if hit is not None:
        return hit
    warns = []

    def warn(s):
        if s not in warns:
            warns.append(s)

    base = _bounded_merge(copy.deepcopy(DEFAULTS), blk, "", warn)
    start = blk.get("start")
    if start in (None, ""):
        start = None
    elif not isinstance(start, str) or not _FROM_RE.match(start) or not _epoch(start[:10] + " 00:00:00"):
        warn("progress: start must be YYYY-MM-DD HH:MM:SS")
        start = None
    start_t = None
    if start is not None:
        start_t = _epoch(start if len(start) == 19 else start + " 00:00:00")
    if start is not None:
        for sw in ("enabled", "realism"):
            if not base[sw]:
                warn(f"progress: {sw} is false with a start set: switch parts off with a dated row")
            base[sw] = True
    base["start"] = start or ""
    rows = []
    for i, row in enumerate(blk.get("changes") if isinstance(blk.get("changes"), list) else []):
        f = row.get("from") if isinstance(row, dict) else None
        if not isinstance(f, str) or not _FROM_RE.match(f):
            warn(f"progress: dated row {i + 1} ignored (needs from: YYYY-MM-DD HH:MM:SS)")
            continue
        if "start" in row:
            warn(f"progress: dated row {i + 1}: start cannot change in a dated row")
        rows.append((f, i, row))
    if not isinstance(blk.get("changes", []), list):
        warn("progress: changes must be a list")
    rows.sort(key=lambda x: (x[0], x[1]))
    by_k = [base]
    on_from = {sw: (start if start is not None and base[sw] else None) for sw in SWITCHES}
    for f, i, row in rows:
        prev = by_k[-1]
        cur = _bounded_merge(copy.deepcopy(prev), row, "", warn)
        for sw in ("enabled", "realism"):
            if row.get(sw) is False:
                warn(f"progress: dated row {i + 1}: {sw} cannot be switched off after start")
            cur[sw] = prev[sw] if start is None else True
        for sw in _LATCH:
            if prev[sw] and not cur[sw]:
                warn(f"progress: dated row {i + 1}: switch parts off with a dated row of their numbers, "
                     f"{sw} stays on")
                cur[sw] = True
            if cur[sw] and on_from[sw] is None and start is not None:
                on_from[sw] = max(f, start)
        by_k.append(cur)
    p = {"sha": sha, "start": start, "start_t": start_t, "rows": rows, "froms": [x[0] for x in rows],
         "days": [x[0][:10] for x in rows], "by_k": by_k, "warn": warns, "on_from": on_from, "lv": {}}
    if len(_PREP) > 64:
        _PREP.clear()
    _PREP[sha] = p
    return p


def _cut(x):
    """A rules position: None (every row), a "YYYY-MM-DD" day, or a "YYYY-MM-DD HH:MM:SS" ts (epochs become ts)."""
    if x is None:
        return None
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return _ts_of(x) or None
    s = str(x)
    if _TS_RE.match(s[:19]):
        return s[:19]
    if _DAY_RE.match(s):
        return s
    return ""


def _k(P, cut):
    if cut is None:
        return len(P["rows"])
    if cut == "":
        return 0
    if len(cut) == 10:
        return bisect.bisect_right(P["days"], cut)
    return bisect.bisect_right(P["froms"], cut)


def _on(P, sw, cut):
    f = P["on_from"].get(sw)
    if f is None:
        return False
    if cut is None:
        return True
    if cut == "":
        return False
    if len(cut) == 10:
        return f[:10] <= cut
    return f <= cut


def _levels_k(P, k):
    """LEVELS with the levels overrides of rules k: {scene: {"name", "levels": [...]}} (cached per prep)."""
    hit = P["lv"].get(k)
    if hit is None:
        ov = P["by_k"][k]["levels"]
        hit = P["lv"][k] = {sc: (ov.get(sc) or LEVELS[sc]) for sc in SCENES}
    return hit


def rules(c, day=None):
    """Merged + bounded + the dated changes up to `day` (None = all); cached per block sha; never raises."""
    P = _prep(c)
    r = copy.deepcopy(P["by_k"][_k(P, _cut(day))])
    r["_warnings"] = list(P["warn"])
    return r


def live(c, now):
    P = _prep(c)
    n = _num(now)
    return P["start_t"] is not None and n is not None and n >= P["start_t"]


def on(c, switch, day=None):
    """"realism" | "scenes" | "profile" | "xp_sources" (and "loyalty_union", "enabled") at a day or a ts."""
    return _on(_prep(c), switch, _cut(day))


def part_pm(c, part, day=None):
    P = _prep(c)
    cut = _cut(day)
    if part not in PARTS or not _on(P, "realism", cut):
        return 0
    return int(P["by_k"][_k(P, cut)]["real"].get(part, 0))


def scene_titles(c):
    """[("sc_ta_1", "Apex Hunter"), ...] for title_names() once scenes are on in some row; ids never change."""
    P = _prep(c)
    if P["on_from"]["scenes"] is None:
        return []
    lv = _levels_k(P, len(P["rows"]))
    return [(f"sc_{sc}_{n}", x["name"]) for sc in SCENES if sc not in NO_TITLE_SCENES
            for n, x in enumerate(lv[sc]["levels"], 1)]


def xp_for(c, what, day=None):
    """7.2: the XP of a source; 0 while xp_sources is off."""
    P = _prep(c)
    cut = _cut(day)
    if what not in XP_RATES or not _on(P, "xp_sources", cut):
        return 0
    return int(P["by_k"][_k(P, cut)]["xp"].get(what, 0))


def licence_locks(c, day=None):
    """G1/G2 (5.8): True = 6.1 behaviour. Pass the day or ts being decided (None applies every dated row)."""
    P = _prep(c)
    cut = _cut(day)
    if not _on(P, "enabled", cut):
        return True
    return bool(P["by_k"][_k(P, cut)]["gates"]["licence_locks"])


def _text(r, key, **kw):
    s = (r.get("texts") or {}).get(key) if isinstance(r, dict) else None
    s = s if isinstance(s, str) and s else TEXTS.get(key, "")
    try:
        return s.format(**kw) if kw else s
    except (KeyError, IndexError, ValueError):
        return TEXTS.get(key, "").format(**kw) if kw else TEXTS.get(key, "")


def _set_goals(st):
    """A set as stored by rules: a list of [metric, n], or {"g": [...], "x": True} when it holds an unknown metric."""
    return (st["g"], True) if isinstance(st, dict) else (st, False)


def _goal_text(m, n, more=False):
    """2026-12-20 (6.2) one goal as plain text: "3 verified drag duels", "1 more drag win", "6 % more of the map"."""
    if m == "reliability":
        return f"{n} % reliability"
    if m == "map_pct":
        return f"{n} % more of the map" if more else f"{n} % of the map"
    word = (METRIC_ONE.get(m) if n == 1 else None) or METRIC_TEXT.get(m, m)
    return f"{n} more {word}" if more else f"{n} {word}"


def _needs_text(lv):
    sets = []
    for st in lv.get("any") or []:
        goals, _x = _set_goals(st)
        sets.append(" and ".join(_goal_text(m, n) for m, n in goals))
    return " or ".join(sets) if sets else "later"


def _rp_licence_on(c, day):
    """roleplay.enabled and roleplay.licence.enabled at `day`, merged as evo_rp.rules() merges (rows with
    str(from or "9999") <= day, sorted by from). Both default to off."""
    rp = c.get("roleplay") if isinstance(c, dict) else None
    if not isinstance(rp, dict):
        return False
    on_, lic = bool(rp.get("enabled")), (rp.get("licence") or {}).get("enabled") if isinstance(rp.get("licence"), dict) else None
    lic = bool(lic)
    rows = [x for x in (rp.get("changes") or []) if isinstance(x, dict) and str(x.get("from") or "9999") <= str(day)]
    for row in sorted(rows, key=lambda x: str(x["from"])):
        if "enabled" in row:
            on_ = bool(row["enabled"])
        if isinstance(row.get("licence"), dict) and "enabled" in row["licence"]:
            lic = bool(row["licence"]["enabled"])
    return on_ and lic


def _lic_points(lic, day):
    if lic is None:
        return None
    try:
        if getattr(lic, "suspended", False):
            return 0
        return max(0, int(lic.points_on(day)))
    except Exception:       # a foreign licence object: count as unknown = full
        return None


def _lic_max(lic):
    m = _int(getattr(lic, "max", 12), 12) if lic is not None else 12
    return m if m > 0 else 12


# ------------------------------------------------------------------------------------------------ the fold
class _Drv:
    """One driver's P2 state (fold order only)."""
    __slots__ = ("sid", "pc", "pc_f", "maxpc", "bk", "bk_f", "maxbk", "rs_t", "rs_w", "pend", "real_day", "paid",
                 "rowlog", "susp_t", "fine_t", "day_km", "base_day", "m", "s", "pk", "lv", "lvs", "show", "inc",
                 "last_any", "last_on", "sig", "best", "cons", "rec_seen", "busts_seen", "cells_seen", "retro",
                 "cell_day", "xp_given", "clean_xday", "drift", "drift_day", "duel_pairs", "win_pairs",
                 "bust_pairs", "jobs_seen", "model_km", "terms", "evxp_days", "evxp_week", "zero")

    def __init__(self, sid):
        self.sid = sid
        self.pc, self.pc_f, self.maxpc = [], [], 0.0          # rules-on pieces (from, to, car) by from
        self.bk, self.bk_f, self.maxbk = [], [], 0.0          # banked km (from, to, km) by from
        self.rs_t, self.rs_w = [], []                         # restarts (time, why) by time
        self.pend = []                                        # pending realism pays (note order)
        self.real_day = {}                                    # local day -> [money, xp] realism paid
        self.paid = [0, 0]                                    # realism money, XP in all
        self.rowlog = []                                      # (at, money, xp) of every realism row
        self.susp_t = None                                    # when the points reached 0
        self.fine_t = 0.0                                     # last counted fine (hit time)
        self.zero = False
        self.day_km = {}                                      # local day -> banked clean km
        self.base_day = {}                                    # local day -> base act money (avg_day)
        self.m = {}                                           # counters
        self.s = {}                                           # distinct sets
        self.pk = {}                                          # peaks
        self.lv = {}                                          # scene -> level
        self.lvs = {}                                         # scene -> [since L1, since L2, since L3]
        self.show = None
        self.inc = []                                         # (t, bucket, money) income
        self.last_any = None                                  # (to, rules, car) of the latest piece
        self.last_on = None                                   # (to, car) of the latest rules-on piece
        self.sig = None
        self.best = {}                                        # route key -> best ms (TA, non-RACE kinds)
        self.cons = {}                                        # (route key, day) -> sorted ms
        self.rec_seen = self.busts_seen = self.cells_seen = 0
        self.retro = {"job": 0, "convoy": 0, "bust": 0}       # pays before xp_sources (7.2 retroactive)
        self.cell_day = {}                                    # day -> new cells (xp_sources days only)
        self.xp_given = {}                                    # (source, day) -> XP already paid
        self.clean_xday = {}                                  # day -> banked km on xp_sources days
        self.drift = []                                       # accepted runs (t0, t1) by t0
        self.drift_day = {}                                   # day -> [runs, squares set, first due of run N]
        self.duel_pairs, self.win_pairs, self.bust_pairs, self.jobs_seen = set(), set(), set(), set()
        self.model_km = {}                                    # dealer id -> km of own pieces
        self.terms = {}                                       # term -> sorted [(t, due, value, km)]
        self.evxp_days, self.evxp_week = set(), {}


def _add(d, name, v):
    st = d.s.get(name)
    if st is None:
        st = d.s[name] = set()
    if v in st:
        return False
    st.add(v)
    return True


def _inc(d, name, n=1):
    d.m[name] = d.m.get(name, 0) + n


class Fold:
    """P2 inside one compute(). The engine calls every method through _pg, in fold order (INTEGRATION_62 2.7)."""

    def __init__(self, c, people, hooks):
        self.c = c if isinstance(c, dict) else {}
        self.people = people if isinstance(people, dict) else {}
        self.h = hooks if isinstance(hooks, dict) else {}
        ld = self.h.get("local_day")
        self._dayf = ld if callable(ld) else _local_day
        self.est = self.h.get("est")
        self.P = _prep(self.c)
        self.start, self.start_t = self.P["start"], self.P["start_t"]
        self.min_fin = max(1, _int(self.c.get("race_min_finishers"), 2))
        sh = self.c.get("shop") if isinstance(self.c.get("shop"), dict) else {}
        cars = sh.get("cars")
        rows = cars.values() if isinstance(cars, dict) else cars if isinstance(cars, list) else []
        self.car_cls = {str(x.get("id")): str(x.get("class") or "") for x in rows if isinstance(x, dict) and x.get("id")}
        self.D = {}
        self.acts = {}              # sid -> ([a...], [(a, b, due)...], max length)
        self.leg = {}               # route key -> {sid: {day: first epoch}}
        self.rk_name = {}
        self.org = {}               # organiser sid -> [(t, held)]
        self.ev_seen = set()
        self.out = {}               # sid -> decided realism items of this step
        self.xp_rows = {}           # sid -> (what, xp)
        self.just = []              # (ts, sid, scene, level) latched by levels(), since fixed in see()
        self.res = {}               # car name -> dealer id
        self.heap = []              # (t, n, sid, item) pending pays for expire()
        self.n = 0
        self.last_day = ""
        self.retro_dirty = set()
        self.err = {}
        self.stats = {"rows": 0, "money": 0, "xp": 0, "expired": 0, "decided": 0, "funded": 0, "xp_rows": 0}
        self.now = self.now_day = None
        self.loyal = {}             # -- engine500 -- sid -> (own days, drive days, latest due, the union's size)
        self._touched = {}          # sid -> scenes whose P2-owned numbers moved in this step

    # ---- plumbing
    def _fault(self, kind, ex):
        x = self.err.get(kind)
        if x is None:       # 2026-12-20 (6.2) review: a hook's message can hold a Steam ID or an IP: masked
            self.err[kind] = [1, _IP_RE.sub("<IP>", _SID_RE.sub("<SID>", f"{type(ex).__name__}: {ex}"))[:200]]
        else:
            x[0] += 1

    def _hook(self, name, *a, default=None):
        f = self.h.get(name)
        if not callable(f):
            return default
        try:
            return f(*a)
        except Exception as ex:     # a hook fault never stops the fold (2.8 rule 8)
            self._fault("hook:" + name, ex)
            return default

    def _day(self, t):
        try:
            d = self._dayf(t)
        except Exception as ex:
            self._fault("hook:local_day", ex)
            d = _local_day(t)
        return d if isinstance(d, str) else ""

    def _r(self, x):
        return self.P["by_k"][_k(self.P, _cut(x))]

    def _sw(self, sw, x):
        return _on(self.P, sw, _cut(x))

    def _drv(self, sid):
        d = self.D.get(sid)
        if d is None:
            d = self.D[sid] = _Drv(sid)
        return d

    def _resolve(self, name):
        if not name:
            return ""
        hit = self.res.get(name)
        if hit is None:
            v = self._hook("resolve", name, default="")
            hit = self.res[name] = v if isinstance(v, str) else ""
        return hit

    def _fake(self, sid, t):
        return self._hook("fake_plate", sid, t, default=False) is True

    def established(self, sid, day, t):
        est = self.est
        if est is None or not isinstance(sid, str) or not sid:
            return False
        try:
            return bool(est.level(sid, day, "drive", t))
        except Exception as ex:
            self._fault("est", ex)
            return False

    # ---- realism: notes and decisions (5.3, 5.4)
    def note(self, p, kind, t, day, money, xp, info=None):
        if not isinstance(p, dict) or not isinstance(p.get("sid"), str):
            return None
        t = _num(t)
        if t is None:
            return None
        sid = p["sid"]
        info = info if isinstance(info, dict) else {}
        d = self._drv(sid)
        money, xp = _int(money), _int(xp)
        pday = self._day(t)
        if money > 0 and kind in ACT_KINDS:
            d.base_day[pday] = d.base_day.get(pday, 0) + money
        # 2026-12-20 (6.2) review: counted when the base row got no XP and xp_sources was off at the pay's own moment,
        # so the catch-up stays exact whether the engine's xp_for got the day or the ts (nothing twice, nothing lost)
        if kind in d.retro and (money > 0 or kind == "bust") and xp <= 0 and not self._sw("xp_sources", t):
            d.retro[kind] += 1            # the base row got no XP: paid back at the xp_sources step (7.2)
            self.retro_dirty.add(sid)
        if self.start_t is None or t < self.start_t or kind not in ACT_KINDS or (money <= 0 and xp <= 0):
            return None
        r = self._r(_cut(t))
        self.n += 1
        item = {"sid": sid, "kind": kind, "t": t, "t0": _num(info.get("t0")), "day": pday, "base": money,
                "base_xp": xp, "what": str(info.get("what") or kind)[:80], "route": str(info.get("route") or "")[:60],
                "lic": self._lic_on(d, p, t, pday), "reg": self._reg(p, t), "fake": self._fake(sid, t),
                "at": str(info.get("ts") or info.get("at") or _ts_of(t))[:19], "n": self.n,
                "g": r["real"]["grace_s"], "done": False}
        pc = self._cover(d, t, item["g"])
        if pc is not None:
            self._decide(d, item, pc)
        else:
            d.pend.append(item)
            heapq.heappush(self.heap, (t, self.n, sid))
        return None

    def _reg(self, p, t):
        v = self._hook("registered_ids", p, t, default=None)
        try:
            return frozenset(str(x) for x in v) if v else frozenset()
        except TypeError:
            return frozenset()

    def _cover(self, d, t, g):
        """The rules-on piece containing t, else the nearest within g (the later one on a tie)."""
        j = bisect.bisect_right(d.pc_f, t + g) - 1
        best, bkey = None, None
        while j >= 0:
            frm, to, car = d.pc[j]
            if frm + d.maxpc < t - g:
                break
            if to >= t - g:
                dist = 0.0 if frm <= t <= to else (frm - t if frm > t else t - to)
                key = (dist, -frm)
                if bkey is None or key < bkey:
                    best, bkey = d.pc[j], key
            j -= 1
        return best

    def _clean_km(self, d, t, need=None):
        """Banked km in (the last restart at or before t, t], from progress.start; pro rata by overlap (5.5)."""
        i = bisect.bisect_right(d.rs_t, t) - 1
        R = d.rs_t[i] if i >= 0 else None
        if self.start_t is not None and (R is None or R < self.start_t):
            R = self.start_t
        if R is None:
            return 0.0
        j = bisect.bisect_right(d.bk_f, t) - 1
        s = 0.0
        while j >= 0:
            frm, to, km = d.bk[j]
            if frm + d.maxbk <= R:
                break
            lo, hi = max(frm, R), min(to, t)
            if hi > lo and to > frm:
                s += km * (hi - lo) / (to - frm)
                if need is not None and s >= need:
                    return s
            j -= 1
        return s

    def _last_restart(self, d, t):
        i = bisect.bisect_right(d.rs_t, t) - 1
        return (d.rs_t[i], d.rs_w[i]) if i >= 0 else (None, "")

    def _restart(self, d, t, why):
        i = bisect.bisect_right(d.rs_t, t)
        d.rs_t.insert(i, t)
        d.rs_w.insert(i, why)

    def _lic_days(self, d, day):
        """Clean driving days at 0 points: local days after the later of the suspension and the last counted fine,
        before `day`, with licence_day_km banked km (5.6)."""
        z = max(d.susp_t or 0.0, d.fine_t or 0.0)
        zday = self._day(z) if z else ""
        need = self._r(day)["real"]["licence_day_km"]
        return sum(1 for dd, km in d.day_km.items() if zday < dd < day and km + 1e-9 >= need)

    def _lic_on(self, d, p, t, day):
        if not _rp_licence_on(self.c, day):
            return False
        s = p.get("rp") if isinstance(p.get("rp"), dict) else {}
        pts = _lic_points(s.get("lic"), day)
        if pts is None or pts >= 1:
            return True
        return self._lic_days(d, day) >= self._r(day)["real"]["licence_days"]

    def _decide(self, d, it, pc):
        it["done"] = True
        r = self._r(_cut(it["t"]))
        real = r["real"]
        cid = self._resolve(pc[2])
        car_ok = bool(cid) and cid in it["reg"]
        need = real["clean_km"]
        clean_ok = self._clean_km(d, it["t"], need) + 1e-9 >= need
        parts = [x for x, ok in (("car", car_ok), ("licence", it["lic"]), ("clean", clean_ok)) if ok and real[x] > 0]
        if it["fake"] or (real["car_gate"] and not car_ok):
            pm, parts = 0, []
        else:
            pm = min(real["max_pm"], sum(real[x] for x in parts))
        money = (it["base"] * pm + 500) // 1000 if it["base"] > 0 else 0
        xp = (it["base_xp"] * pm + 500) // 1000 if it["base_xp"] > 0 else 0
        used = d.real_day.setdefault(it["day"], [0, 0])
        mc = max(0, min(money, real["max_money_day"] - used[0]))
        xc = max(0, min(xp, real["max_xp_day"] - used[1]))
        capped = mc < money or xc < xp
        used[0] += mc
        used[1] += xc
        self.stats["decided"] += 1
        if it["kind"] == "job" and it["base"] > 0:      # Clean: a paid job with no restart between start and end
            t0 = it["t0"] if it["t0"] is not None else it["t"]
            k = bisect.bisect_left(d.rs_t, t0)
            if not (k < len(d.rs_t) and d.rs_t[k] <= it["t"]):
                _inc(d, "clean_jobs")
                self._touch(d.sid, "clean")
        if mc <= 0 and xc <= 0:
            return
        self.out.setdefault(d.sid, []).append(
            {"at": it["at"], "what": it["what"], "route": it["route"], "base": it["base"], "base_xp": it["base_xp"],
             "pm": pm, "money": mc, "xp": xc, "parts": parts, "_capped": capped})

    def expire(self, t):
        t = _num(t)
        if t is None or not self.heap:
            return None
        lim = self._r(_cut(t))["real"]["wait_h"] * 3600
        while self.heap and self.heap[0][0] < t - lim:
            _t, n, sid = heapq.heappop(self.heap)
            d = self.D.get(sid)
            if d is None:
                continue
            keep = []
            for it in d.pend:
                if it["n"] == n and not it["done"]:
                    it["done"] = True
                    self.stats["expired"] += 1
                else:
                    keep.append(it)
            d.pend = keep
        return None

    def money_in(self, p, ts, route, money, src=None):
        """Every positive pay(): income by source for the profile (30 days). Refunds are not income (#22)."""
        if src == "refund" or not isinstance(p, dict) or not isinstance(p.get("sid"), str):
            return None
        m = _int(money)
        if m <= 0:
            return None
        d = self._drv(p["sid"])
        d.inc.append((_epoch(ts), _bucket(route, src), m))
        if len(d.inc) > 4000:
            del d.inc[:1000]
        return None

    # ---- the step (see)
    def _touch(self, sid, scene):
        self._touched.setdefault(sid, set()).add(scene)

    def see(self, e, day, p=None):
        if not isinstance(e, dict):
            self._touched = {}
            return self._flush()
        typ = e.get("type")
        ts = e.get("ts") if isinstance(e.get("ts"), str) else ""
        if ts[:10] > self.last_day:
            self.last_day = ts[:10]
        due = _due(e)
        due_day = self._day(due) if due else (day or "")
        if self.just:
            for (jts, sid, sc, lvl) in self.just:
                if jts == ts:
                    d = self.D.get(sid)
                    if d is not None and sc in d.lvs and len(d.lvs[sc]) >= lvl and due_day > d.lvs[sc][lvl - 1]:
                        d.lvs[sc][lvl - 1] = due_day
            self.just = []
        fn = _SEE.get(typ)
        if fn is not None:
            fn(self, e, day if isinstance(day, str) else ts[:10], p, due)
        cut = _cut(ts)
        if self._touched and ts and self._sw("scenes", cut):
            for sid in sorted(self._touched):
                q = self.people.get(sid)
                if q is not None:
                    self._eval(self._drv(sid), q, cut, due_day, self._touched[sid], ts)
        self._touched = {}
        # 2026-12-20 (6.2) review: the catch-up row comes at the first entry at or after the xp_sources moment (7.2 "at
        # the step B moment"); the day-keyed check paid it at the step day's first entry, hours before a mid-day row
        rc = cut or (day if isinstance(day, str) else "")
        if self.retro_dirty and rc and self._sw("xp_sources", rc):
            self._retro(rc)
        return self._flush()

    def _retro(self, day):
        """`day`: the cut of the paying entry (its ts; a day only for an entry without one)."""
        xr = self._r(day)["xp"]
        for sid in sorted(self.retro_dirty):
            d = self.D.get(sid)
            if d is None or self.people.get(sid) is None:
                continue
            j, cv, b = d.retro["job"], d.retro["convoy"], d.retro["bust"]
            xp = j * xr["job"] + cv * xr["convoy"] + b * xr["bust"]
            d.retro = {"job": 0, "convoy": 0, "bust": 0}
            if xp > 0:
                bits = [f"{n} {w}{'' if n == 1 else 's'}" for n, w in ((j, "job"), (cv, "convoy"), (b, "bust")) if n]
                self._xp_row(sid, f"{_text(self._r(day), 'xp_retro')} · {', '.join(bits)}"[:80], xp)
        self.retro_dirty = set()

    def _xp_row(self, sid, what, xp):
        old = self.xp_rows.get(sid)
        self.xp_rows[sid] = (what if old is None else old[0], xp + (old[1] if old else 0))

    def _flush(self):
        orders = []
        if self.out:
            for sid in sorted(self.out):
                items = self.out[sid]
                d = self.D.get(sid)
                money, xp = sum(x["money"] for x in items), sum(x["xp"] for x in items)
                used = [p for p in PARTS if any(p in x["parts"] for x in items)]
                n = len(items)
                r = self._r(_cut(items[-1]["at"]))
                what = (f"{_text(r, 'row_what')} · {n} pay{'' if n == 1 else 's'} · "
                        + ", ".join(_PART_WORD[x] for x in used))[:80]
                capped = any(x["_capped"] for x in items)
                for x in items:
                    x.pop("_capped", None)
                orders.append({"sid": sid, "what": what, "route": _text(r, "row_route"), "money": money, "xp": xp,
                               "real": {"v": 1, "capped": capped, "n": n, "for": items[:10]}, "src": "realism"})
                if d is not None:
                    d.paid[0] += money
                    d.paid[1] += xp
                    d.rowlog.append((items[-1]["at"], money, xp))
                self.stats["rows"] += 1
                self.stats["money"] += money
                self.stats["xp"] += xp
            self.out = {}
        if self.xp_rows:
            for sid in sorted(self.xp_rows):
                what, xp = self.xp_rows[sid]
                if xp > 0:
                    orders.append({"sid": sid, "what": what, "route": TEXTS["xp_route"], "money": 0, "xp": xp,
                                   "real": None, "src": "scenes"})
                    self.stats["xp_rows"] += 1
            self.xp_rows = {}
        return orders

    # ---- per entry type
    def _see_activity(self, e, day, p, due):
        sid = e.get("sid")
        if not isinstance(sid, str) or str(e.get("kind")) in _RP_NOT_EVENTS:
            return
        a, b = _epoch(e.get("ts")), _epoch(e.get("end"))
        if not a or b < a:
            return
        a, b = a - _RP_EVENT_BEFORE_S, b + _RP_EVENT_GRACE_S
        x = self.acts.get(sid)
        if x is None:
            x = self.acts[sid] = [[], [], 0.0]
        i = bisect.bisect_right(x[0], a)
        x[0].insert(i, a)
        x[1].insert(i, (a, b, due))
        x[2] = max(x[2], b - a)

    def _known_acts(self, sid, frm, to, E):
        """Activity intervals overlapping [frm, to] whose line was due at or before E (known at this fold step)."""
        x = self.acts.get(sid)
        if not x:
            return []
        out = []
        j = bisect.bisect_left(x[0], to) - 1
        while j >= 0:
            a, b, due = x[1][j]
            if a + x[2] < frm:
                break
            if b > frm and due <= E:
                out.append((max(a, frm), min(b, to)))
            j -= 1
        return out

    def _in_act(self, sid, u, E):
        return bool(self._known_acts(sid, u - 1e-6, u + 1e-6, E))

    def _see_car_use(self, e, day, p, due):
        sid = e.get("sid")
        pcs = e.get("pieces")
        if p is None or not isinstance(sid, str) or not isinstance(pcs, list):
            return
        d = self._drv(sid)
        E = _epoch(e.get("ts"))
        cut = _cut(e.get("ts"))
        r = self._r(cut)
        real = r["real"]
        xp_day_on = {}
        for pc in sorted((x for x in pcs if isinstance(x, dict)), key=lambda x: (_num(x.get("from")) or 0, _num(x.get("to")) or 0)):
            frm, to = _num(pc.get("from")), _num(pc.get("to"))
            if frm is None or to is None or to < frm:
                continue
            car = str(pc.get("car") or "")[:80]
            rules_on = pc.get("rules") is not False
            km = _num(pc.get("km")) or 0.0
            km = max(0.0, min(km, (to - frm) * _PIECE_KM_PER_S))
            unc = [u for u in (pc.get("unc") if isinstance(pc.get("unc"), list) else []) if _num(u) is not None]
            sil = _num(pc.get("sil")) or 0.0
            fake = self._fake(sid, frm) or self._fake(sid, to)
            # restarts (5.5)
            if sil > real["gap_s"]:
                self._restart(d, frm, "sil")
            unc_out = [float(u) for u in unc if not self._in_act(sid, float(u), E)]
            if unc_out:
                self._restart(d, max(unc_out), "unc")
            if not rules_on:
                self._restart(d, to, "rules")
            # banking: rules on, no unchecked crossing, no fake plate; minus known EVO events; only after start
            kb = 0.0
            if rules_on and not unc_out and not fake and km > 0 and self.start_t is not None and to > self.start_t \
                    and to > frm:
                ex = self._known_acts(sid, frm, to, E)
                if frm < self.start_t:
                    ex.append((frm, self.start_t))
                kb = km * max(0.0, (to - frm - _merge_sorted_len(ex)) / (to - frm)) if ex else km
            if kb > 0:
                i = bisect.bisect_right(d.bk_f, frm)
                d.bk_f.insert(i, frm)
                d.bk.insert(i, (frm, to, kb))
                d.maxbk = max(d.maxbk, to - frm)
                dd = self._day(to)
                old = d.day_km.get(dd, 0.0)
                d.day_km[dd] = old + kb
                d.m["clean_km"] = d.m.get("clean_km", 0.0) + kb
                if old + 1e-9 < CLEAN_DAY_KM <= d.day_km[dd] + 1e-9:
                    _add(d, "clean_days", dd)
                self._touch(sid, "clean")
                on_ = xp_day_on.get(dd)
                if on_ is None:
                    on_ = xp_day_on[dd] = self._sw("xp_sources", dd)
                if on_:
                    d.clean_xday[dd] = d.clean_xday.get(dd, 0.0) + kb
            if rules_on:
                i = bisect.bisect_right(d.pc_f, frm)
                d.pc_f.insert(i, frm)
                d.pc.insert(i, (frm, to, car))
                d.maxpc = max(d.maxpc, to - frm)
                if d.last_on is None or to >= d.last_on[0]:
                    d.last_on = (to, car)
            if d.last_any is None or to >= d.last_any[0]:
                d.last_any = (to, rules_on, car)
            # cars, squares, duty (rules on or off)
            cid = self._resolve(car)
            if cid and km > 0:
                old = d.model_km.get(cid, 0.0)
                d.model_km[cid] = old + km
                need = r["models_km"]
                if old + 1e-9 < need <= old + km + 1e-9:
                    _add(d, "cars_5km", cid)
                    cls = self.car_cls.get(cid)
                    if cls:
                        _add(d, "classes_5km", cls)
                    self._touch(sid, "cars")
                self._term(d, "models_week", to, due, cid, km)
            for sq in (pc.get("sq") if isinstance(pc.get("sq"), list) else [])[:30]:
                if isinstance(sq, str) and _SQ_RE.match(sq):
                    self._term(d, "squares_week", to, due, sq, 0.0)
            duty = _num(pc.get("duty")) or 0.0
            if duty > 0:
                d.m["duty_s"] = d.m.get("duty_s", 0.0) + min(duty, to - frm + 30)
                self._touch(sid, "police")
        self._decide_pending(d)
        for dd in sorted(xp_day_on):
            if xp_day_on[dd]:
                self._clean_xp(d, dd)

    def _clean_xp(self, d, dd):
        xr = self._r(dd)["xp"]
        km = d.clean_xday.get(dd, 0.0)
        due = min(xr["clean_day"], int((km + 1e-9) // xr["clean_per_km"]) * xr["clean"])
        got = d.xp_given.get(("clean", dd), 0)
        if due > got:
            d.xp_given[("clean", dd)] = due
            self._xp_row(d.sid, f"{_text(self._r(dd), 'xp_clean')} · {int(km + 1e-9)} km on {dd}", due - got)

    def _decide_pending(self, d):
        if not d.pend:
            return
        keep = []
        for it in d.pend:
            if it["done"]:
                continue
            pc = self._cover(d, it["t"], it["g"])
            if pc is None:
                keep.append(it)
            else:
                self._decide(d, it, pc)
        d.pend = keep

    def _term(self, d, term, t, due, val, km):
        lst = d.terms.get(term)
        if lst is None:
            lst = d.terms[term] = []
        bisect.insort(lst, (t, due, val, km))
        if len(lst) > 20000:
            del lst[:5000]

    def _see_run(self, e, day, p, due):
        sid = e.get("sid")
        if p is None or not isinstance(sid, str):
            return
        kind, aid = str(e.get("kind") or ""), e.get("aid")
        rk = f"{kind}:{aid}"
        ms = _num(e.get("ms"))
        d = self._drv(sid)
        t = _epoch(e.get("ts"))
        name = ((p.get("routes") or {}).get(rk) or {}).get("name") if isinstance(p.get("routes"), dict) else None
        if name and rk not in self.rk_name:
            self.rk_name[rk] = str(name)[:60]
        g = self.leg.setdefault(rk, {}).setdefault(sid, {})
        if day not in g or t < g[day]:
            g[day] = t
        rec = _int(p.get("records"))
        new_rec = max(0, rec - d.rec_seen)
        d.rec_seen = max(d.rec_seen, rec)
        if kind == "RACE" or ms is None:         # RACE-kind runs count for Racing, not Time attack (3.2)
            return
        if new_rec:
            _inc(d, "records", new_rec)
        best = d.best.get(rk)
        if best is None:
            _add(d, "routes", rk)
        elif ms < best:
            _inc(d, "pbs")
        if best is None or ms < best:
            d.best[rk] = ms
        lst = d.cons.setdefault((rk, day), [])
        bisect.insort(lst, ms)
        if len(lst) >= 3 and rk not in d.s.get("consistent_routes", ()):
            if any(lst[i + 2] <= lst[i] * 1.01 for i in range(len(lst) - 2)):
                _add(d, "consistent_routes", rk)
        self._touch(sid, "ta")

    def _see_race(self, e, day, p, due):
        players = e.get("players")
        if not isinstance(players, list):
            return
        seen, ps = set(), []
        for q in sorted((q for q in players if isinstance(q, dict) and _num(q.get("pos")) is not None),
                        key=lambda q: q["pos"]):
            s = q.get("sid")
            if isinstance(s, str) and s:
                if s in seen:
                    continue
                seen.add(s)
            ps.append(q)
        if sum(1 for q in ps if q.get("status") == "finished") < self.min_fin:
            return
        for q in ps:
            s = q.get("sid")
            if not isinstance(s, str) or q.get("status") != "finished" or self.people.get(s) is None:
                continue
            d = self._drv(s)
            _inc(d, "race_fin")
            _add(d, "race_days", day)
            if q["pos"] == 1:
                _inc(d, "race_wins")
            for o in ps:
                os_ = o.get("sid")
                if isinstance(os_, str) and os_ != s and o["pos"] > q["pos"] and self.established(os_, day, due):
                    _add(d, "beaten_distinct", os_)
            self._touch(s, "racing")

    def _see_drag(self, e, day, p, due):
        w = e.get("sid")
        losers = sorted({s for s in (e.get("vs_sid") or []) if isinstance(s, str) and s and s != w}) \
            if isinstance(e.get("vs_sid"), (list, tuple)) else []
        if isinstance(w, str) and w and self.people.get(w) is not None:
            d = self._drv(w)
            keys = losers or ["name:" + "|".join(sorted(_norm(v) for v in (e.get("vs") or []) if isinstance(v, str)))]
            for L in keys:
                if (L, day) not in d.duel_pairs:
                    d.duel_pairs.add((L, day))
                    _inc(d, "duels")
                if (L, day) not in d.win_pairs:          # a pair counts once a day (3.1)
                    d.win_pairs.add((L, day))
                    _inc(d, "drag_wins")
                    _add(d, "drag_win_days", day)
                    if not L.startswith("name:") and self.established(L, day, due):
                        _add(d, "drag_opps", L)
            self._touch(w, "drag")
        for L in losers:
            if self.people.get(L) is None or not isinstance(w, str):
                continue
            dl = self._drv(L)
            if (w, day) not in dl.duel_pairs:
                dl.duel_pairs.add((w, day))
                _inc(dl, "duels")
                self._touch(L, "drag")

    def _see_job(self, e, day, p, due):
        sid, jid = e.get("sid"), e.get("job_id")
        if p is None or not isinstance(sid, str) or jid is None:
            return
        d = self._drv(sid)
        if jid in d.jobs_seen:
            return
        s = p.get("rp") if isinstance(p.get("rp"), dict) else {}
        j = (s.get("jobs") or {}).get(jid) if isinstance(s.get("jobs"), dict) else None
        if not isinstance(j, dict):
            return
        d.jobs_seen.add(jid)
        te = _num(j.get("t_end")) or _epoch(e.get("ts"))
        self._term(d, "jobs", te, due, str(jid), 0.0)
        stops = e.get("villages")
        tb = _num(e.get("tb"))
        if not isinstance(stops, list):
            h = self._hook("job_stops", e, default=None)
            if isinstance(h, dict):
                stops, tb = h.get("villages"), tb if tb is not None else _num(h.get("tb"))
            else:
                stops = h
        vill = sorted({str(v)[:60] for v in (stops if isinstance(stops, list) else []) if isinstance(v, str) and v})[:12]
        for v in vill:
            self._term(d, "villages", te, due, v, 0.0)
        if _int(j.get("pay")) <= 0:
            return
        _inc(d, "jobs")
        if j.get("kind"):
            _add(d, "job_kinds", str(j.get("kind")))
        for v in vill:
            _add(d, "villages", v)
        if tb is None:
            tb = 1.0 if "time bonus" in str(e.get("note") or "").lower() else 0.0
        if tb > 0:
            _inc(d, "jobs_ontime")
        sk, rkm = _num(e.get("seen_km")), _num(e.get("route_km"))
        if sk is not None and rkm is not None and rkm > 0 and sk <= 1.2 * rkm:
            _inc(d, "jobs_efficient")
        self._touch(sid, "jobs")

    def _see_bust(self, e, day, p, due):
        sid = e.get("sid")
        target = e.get("target")
        if p is not None and isinstance(sid, str):
            s = p.get("rp") if isinstance(p.get("rp"), dict) else {}
            n = _int(s.get("busts_n"))
            d = self._drv(sid)
            if n > d.busts_seen and (e.get("type") != "rp_plate" or e.get("caught") is True):
                d.busts_seen = n
                if isinstance(target, str) and target and (target, day) not in d.bust_pairs:
                    d.bust_pairs.add((target, day))    # the same target once a day (3.1)
                    _inc(d, "busts")
                    if _int(e.get("stars")) >= 2:
                        _inc(d, "busts_2star")
                    _add(d, "bust_days", day)
                    if self.established(target, day, due):
                        _add(d, "bust_targets", target)
                self._touch(sid, "police")
            else:
                d.busts_seen = max(d.busts_seen, n)
        if isinstance(target, str):
            self._lic_check(target, day, _num(e.get("t")) or _epoch(e.get("ts")))

    def _see_fine(self, e, day, p, due):
        sid = e.get("sid")
        if p is None or not isinstance(sid, str):
            return
        th = _hit_epoch(e)
        if self._hook("fine_voided", e, default=False) is not True:     # K46: event or warning = not a fine
            d = self._drv(sid)
            self._restart(d, th, "fine")
            d.fine_t = max(d.fine_t, th)
        self._lic_check(sid, day, th)

    def _see_course(self, e, day, p, due):
        if isinstance(e.get("sid"), str):
            self._lic_check(e["sid"], day, _num(e.get("t")) or _epoch(e.get("ts")))

    def _lic_check(self, sid, day, t):
        q = self.people.get(sid)
        if q is None:
            return
        s = q.get("rp") if isinstance(q.get("rp"), dict) else {}
        pts = _lic_points(s.get("lic"), day)
        d = self._drv(sid)
        zero = pts is not None and pts <= 0
        if zero and not d.zero:
            d.susp_t = t
        elif not zero:
            d.susp_t = None
        d.zero = zero

    def _see_cells(self, e, day, p, due):
        sid = e.get("sid")
        if p is None or not isinstance(sid, str):
            return
        s = p.get("rp") if isinstance(p.get("rp"), dict) else {}
        n = len(s.get("cells") or ())
        d = self._drv(sid)
        new = n - d.cells_seen
        d.cells_seen = max(d.cells_seen, n)
        self._touch(sid, "explore")
        if new <= 0 or not self._sw("xp_sources", day):
            return
        xr = self._r(day)["xp"]
        d.cell_day[day] = d.cell_day.get(day, 0) + new
        due_xp = min(xr["cells_day"], (d.cell_day[day] // xr["cells_per"]) * xr["cells"])
        got = d.xp_given.get(("cells", day), 0)
        if due_xp > got:
            d.xp_given[("cells", day)] = due_xp
            self._xp_row(sid, f"{_text(self._r(day), 'xp_cells')} · {d.cell_day[day]} new map cells on {day}",
                         due_xp - got)

    def _see_fake(self, e, day, p, due):
        sid = e.get("sid")
        if p is not None and isinstance(sid, str) and e.get("on") is True:
            self._restart(self._drv(sid), _num(e.get("t")) or _epoch(e.get("ts")), "fake")

    def _see_show(self, e, day, p, due):
        sid = e.get("sid")
        if p is None or not isinstance(sid, str):
            return
        d = self._drv(sid)
        sc = []
        for x in e.get("scenes") if isinstance(e.get("scenes"), list) else []:
            if isinstance(x, str) and x in SCENES and x not in sc and d.lv.get(x, 0) >= 1:
                sc.append(x)
        d.show = {"scenes": sc[:3], "clean_public": e.get("clean_public") is True}

    def _see_drift(self, e, day, p, due):
        """Signed drift runs (6.2.x data; the site writes none while drift.shadow is on)."""
        sid = e.get("sid")
        runs = e.get("runs")
        if p is None or not isinstance(sid, str) or not isinstance(runs, list):
            return
        d = self._drv(sid)
        dr = self._r(day)["drift"]
        xp_on = self._drift_open(day) and self._sw("xp_sources", day)
        n_new = {}
        for run in runs[:20]:
            if not isinstance(run, dict):
                continue
            t0, t1 = _num(run.get("t0")), _num(run.get("t1"))
            vmax, slip = _num(run.get("vmax")), _num(run.get("slip"))
            sq = run.get("sq")
            if t0 is None or t1 is None or vmax is None or slip is None:
                continue
            if not dr["min_secs"] <= t1 - t0 <= dr["max_secs"] or vmax < dr["min_kmh"] or slip < dr["slip_deg"]:
                continue
            i = bisect.bisect_left(d.drift, (t0, t1))
            if (i > 0 and d.drift[i - 1][1] > t0) or (i < len(d.drift) and d.drift[i][0] < t1):
                continue                                   # overlaps an accepted run
            rd = self._day(t0)
            slot = d.drift_day.setdefault(rd, [0, set(), None])
            if slot[0] >= dr["max_runs_per_day"]:
                continue
            d.drift.insert(i, (t0, t1))
            slot[0] += 1
            if isinstance(sq, str) and _SQ_RE.match(sq):
                slot[1].add(sq)
            self._term(d, "drift_runs", t0, due, rd, 0.0)
            if slot[0] >= dr["runs_per_day"]:
                if slot[2] is None:
                    slot[2] = due
                _add(d, "drift_days", rd)
                _add(d, "drift_months", rd[:7])
                for x in sorted(slot[1]):
                    _add(d, "drift_squares", x)
            n_new[rd] = n_new.get(rd, 0) + 1
        self._touch(sid, "drift")
        if xp_on:
            xr = self._r(day)["xp"]
            for rd in sorted(n_new):
                runs_n = d.drift_day[rd][0]
                due_xp = min(xr["drift_day"], runs_n * xr["drift_run"])
                got = d.xp_given.get(("drift", rd), 0)
                if due_xp > got:
                    d.xp_given[("drift", rd)] = due_xp
                    self._xp_row(sid, f"{_text(self._r(day), 'xp_drift')} · {runs_n} on {rd}", due_xp - got)

    def _drift_open(self, day):
        return self._sw("scenes", day) and self._r(day)["open"].get("drift", 3) >= 1

    # ---- levels (3.1)
    def _peaks(self, d, p):
        pk = d.pk
        held = _int(p.get("records_held"))
        if held > pk.get("held_peak", 0):
            pk["held_peak"] = held
        cars = p.get("cars") if isinstance(p.get("cars"), dict) else {}
        if len(cars) > pk.get("owned_peak", 0):
            pk["owned_peak"] = len(cars)
        cls = {self.car_cls.get(str(x)) for x in cars} - {None, ""}
        if len(cls) > pk.get("classes_owned_peak", 0):
            pk["classes_owned_peak"] = len(cls)
        for x in sorted(cls):
            _add(d, "classes_owned_all", x)
        med = p.get("medals") if isinstance(p.get("medals"), dict) else {}
        n1 = n2 = n3 = 0
        for rk, m in med.items():
            if str(rk).startswith("RACE:") or not isinstance(m, dict):
                continue
            tier = _int(m.get("tier"))
            n1 += tier >= 1
            n2 += tier >= 2
            n3 += tier >= 3
        for k, v in (("medal_routes", n1), ("silver_routes", n2), ("gold_routes", n3)):
            if v > pk.get(k, 0):
                pk[k] = v
        s = p.get("rp") if isinstance(p.get("rp"), dict) else {}
        tiers = s.get("tiers") if isinstance(s.get("tiers"), dict) else {}
        mp = 0.0
        for v in tiers.values():
            x = _num(v.get("pct")) if isinstance(v, dict) else None
            if x is not None and x > mp:
                mp = x
        if mp > pk.get("map_pct", 0):
            pk["map_pct"] = mp

    def _metric(self, d, p, m):
        if m in d.pk:
            return d.pk[m]
        if m in d.s:
            return len(d.s[m])
        if m == "duty_min":
            return int(d.m.get("duty_s", 0) // 60)
        if m == "clean_km":
            return d.m.get("clean_km", 0.0) + 1e-9
        if m == "reliability":
            return self._reliability(d.sid)
        return d.m.get(m, 0)

    def _met(self, d, p, sets):
        for st in sets:
            goals, bad = _set_goals(st)
            if bad or not goals:
                continue
            if all(self._metric(d, p, m) >= n for m, n in goals):
                return True
        return False

    def _eval(self, d, p, cut, since_day, scenes, ts):
        """Latch every level now met, in ladder order, for `scenes`; titles by id (3.1)."""
        r = self._r(cut)
        if r["scenes_frozen"]:
            return []
        lv = _levels_k(self.P, _k(self.P, cut))
        out = []
        self._peaks(d, p)
        for sc in SCENES:
            if sc not in scenes:
                continue
            lim = min(3, r["open"].get(sc, 3))
            cur = d.lv.get(sc, 0)
            defs = lv[sc]["levels"]
            while cur < lim and cur < len(defs) and self._met(d, p, defs[cur]["any"]):
                cur += 1
                d.lv[sc] = cur
                d.lvs.setdefault(sc, []).append(since_day)
                tid = "" if sc in NO_TITLE_SCENES else f"sc_{sc}_{cur}"
                if tid and isinstance(p.get("titles"), list) and tid not in p["titles"]:
                    p["titles"].append(tid)
                out.append((d.sid, sc, cur, tid, defs[cur - 1]["name"]))
        return out

    def levels(self, sids, ts):
        """After ach_check, for the drivers an entry touched (engine-owned numbers: routes, medals, records, cars,
        map tiers). P2's own counters are checked in see(). Returns [(sid, scene, level, id, name)] newly reached."""
        cut = _cut(ts)
        if not isinstance(ts, str) or not self._sw("scenes", cut):
            return []
        out = []
        for sid in sids or ():
            p = self.people.get(sid)
            if p is None or not isinstance(sid, str):
                continue
            d = self._drv(sid)
            s = p.get("rp") if isinstance(p.get("rp"), dict) else {}
            sig = (len(p.get("routes") or ()), _int(p.get("pbs")), _int(p.get("records")), _int(p.get("medal_money")),
                   len(p.get("medals") or ()), _int(p.get("records_held")), len(p.get("cars") or ()),
                   _int(p.get("cars_got")), len(s.get("tiers") or ()))
            if sig == d.sig:
                continue
            d.sig = sig
            got = self._eval(d, p, cut, ts[:10], ("ta", "cars", "explore"), ts)
            for x in got:
                self.just.append((ts, sid, x[1], x[2]))
            out += got
        return out

    # ---- C2 / crews2 calls
    def event_done(self, ev):
        if not isinstance(ev, dict):
            return None
        eid = str(ev.get("id") or "")
        t = _num(ev.get("t"))
        if not eid or eid in self.ev_seen or t is None:
            return None
        self.ev_seen.add(eid)
        held = ev.get("held") is True
        org = ev.get("organizer") if isinstance(ev.get("organizer"), str) else ""
        kind = str(ev.get("kind") or "")
        day = self._day(t)
        if org:
            self.org.setdefault(org, []).append((t, held))
        if not held:
            return None
        saved, self._touched = self._touched, {}
        att = sorted({s for s in (ev.get("attendees") or []) if isinstance(s, str) and s and s != org})
        guests = sorted({s for s in (ev.get("guests") or []) if isinstance(s, str) and s and s != org})
        for sid in att:
            if self.people.get(sid) is None:
                continue
            d = self._drv(sid)
            _inc(d, "attended")
            if org:
                _add(d, "hosts_met", org)
            if kind == "drift":
                _inc(d, "drift_events")
            self._term(d, "events", t, t, eid, 0.0)
            self._touch(sid, "meets")
            self._touch(sid, "drift")
        if org and self.people.get(org) is not None:
            d = self._drv(org)
            if guests:
                _inc(d, "hosted_held")
                if kind == "drift":
                    _inc(d, "drift_hosted")
            for g in guests:
                if self.established(g, day, t):
                    _add(d, "guests", g)
            self._term(d, "events", t, t, eid, 0.0)
            self._touch(org, "meets")
            self._touch(org, "drift")
        cut = _cut(t)
        if self._sw("scenes", cut):
            for sid in sorted(self._touched):
                q = self.people.get(sid)
                if q is not None:
                    self._eval(self._drv(sid), q, cut, day, self._touched[sid], _ts_of(t))
        self._touched = saved
        return None

    def _reliability(self, sid):
        rows = self.org.get(sid) or []
        if not rows:
            return 0
        last = max(t for t, _h in rows)
        win = [h for t, h in rows if t > last - 90 * 86400]
        if len(win) < 5:
            return 0
        return sum(1 for h in win if h) * 100 // len(win)

    def funded(self, funder, taker, t):
        self.stats["funded"] += 1           # counted only until the Business scene exists
        return None

    def can_host(self, sid, kind, t=None):
        """2026-12-20 (6.2) review: t is optional, crews2 calls ctx.can_host(sid, kind) (F10) with two arguments."""
        return HOST_OPEN               # K16: False in 6.2

    def event_xp(self, sid, what, t, day):
        """Optional helper for ctx.act (9.4): the event XP of `what` (event, event_guest, event_host) within 1 a day
        and 3 a week per driver; 0 when xp_sources is off."""
        x = self.xp_for(what, day)
        if x <= 0 or not isinstance(sid, str):
            return 0
        d = self._drv(sid)
        try:
            y, w, _ = datetime.date.fromisoformat(day).isocalendar()
        except (TypeError, ValueError):
            return 0
        wk = f"{y}-W{w:02d}"
        if day in d.evxp_days or d.evxp_week.get(wk, 0) >= 3:
            return 0
        d.evxp_days.add(day)
        d.evxp_week[wk] = d.evxp_week.get(wk, 0) + 1
        return x

    # ---- Local Legend (3.2)
    def _legend_of(self, rk, ref_day):
        rules_ = self._r(ref_day)["legend"]
        lo = _day_add(ref_day, -(rules_["days"] - 1))
        best, bkey = None, None
        for sid, days in (self.leg.get(rk) or {}).items():
            win = sorted(x for x in days if lo <= x <= ref_day)
            n = len(win)
            if n < rules_["min_days"]:
                continue
            key = (-n, win[-1], days[win[-1]], sid)       # most days; then who reached the count first
            if bkey is None or key < bkey:
                best, bkey = (sid, n), key
        if best is None:
            return None
        q = self.people.get(best[0]) or {}
        return {"route_key": rk, "route": self.rk_name.get(rk) or _route_fallback(rk), "driver": str(q.get("driver") or ""),
                "sid": best[0], "n": best[1]}

    def legend(self, route_key):
        ref = self.now_day if self.now is not None else self.last_day
        if not ref or not isinstance(route_key, str) or not self._sw("scenes", _cut(self.now) if self.now else ref):
            return None
        return self._legend_of(route_key, ref)

    def drift_days(self, sid, day):
        if not isinstance(day, str) or not self._drift_open(day):
            return None
        d = self.D.get(sid)
        return 1 if d is not None and day in d.s.get("drift_days", ()) else 0

    def xp_for(self, what, day):
        cut = _cut(day)
        if what not in XP_RATES or not self._sw("xp_sources", cut):
            return 0
        return int(self._r(cut)["xp"].get(what, 0))

    def week_count(self, sid, term, since_t, until_t):
        """4.2: only events with their time in [since_t, until_t] and their due time at or before until_t."""
        a, b = _num(since_t), _num(until_t)
        if a is None or b is None or b < a:
            return 0
        if term == "drive_days":
            if self.est is None:
                return 0
            try:
                days = self.est.days(sid, "drive", b)
            except Exception as ex:
                self._fault("est", ex)
                return 0
            lo, hi = self._day(a), self._day(b)
            return sum(1 for x in days if lo <= x <= hi)
        d = self.D.get(sid)
        if d is None:
            return 0
        key = "drift_runs" if term == "drift_days" else term
        lst = d.terms.get(key)
        if not lst or term not in ("models_week", "jobs", "villages", "squares_week", "drift_days", "events"):
            return 0
        i, j = bisect.bisect_left(lst, (a,)), bisect.bisect_right(lst, (b, math.inf))
        rows = [x for x in lst[i:j] if x[1] <= b]
        if term == "models_week":
            km = {}
            for _t, _d, v, k in rows:
                km[v] = km.get(v, 0.0) + k
            need = self._r(_cut(b))["models_km"]
            return sum(1 for v in km.values() if v + 1e-9 >= need)
        if term == "drift_days":
            per = {}
            for _t, _d, v, _k in rows:
                per[v] = per.get(v, 0) + 1
            need = self._r(_cut(b))["drift"]["runs_per_day"]
            return sum(1 for v in per.values() if v >= need)
        return len({x[2] for x in rows})

    def loyalty_days(self, p, sid, t):
        """5.8: the days metric reads p["days"] united with the EstDays drive days while loyalty_union is on."""
        tt = _num(t)
        if tt is None or not isinstance(p, dict) or not self._sw("loyalty_union", _cut(tt)):
            return None
        # -- engine500 -- asked after every entry of the driver: counted again only after a new day of either kind
        own, first = p.get("days") or (), getattr(self.est, "_first", {}).get((sid, "drive")) or ()
        memo = self.loyal.get(sid)
        if memo is not None and memo[0] == len(own) and memo[1] == len(first) and tt >= memo[2]:
            return memo[3]
        days = set(own)
        if self.est is not None:
            try:
                days |= set(self.est.days(sid, "drive", tt))
            except Exception as ex:
                self._fault("est", ex)
                return len(days)
        top = max(first.values()) if first else -math.inf
        if tt >= top:                   # every day counts by now: the answer holds until another day is added
            self.loyal[sid] = (len(own), len(first), top, len(days))
        return len(days)

    def errors(self):
        return {k: [v[0], v[1]] for k, v in sorted(self.err.items())}

    # ---- after the loop
    def finish(self, result, now):
        """result["progress"]: per-driver state for the exports, Local Legends relative to now (30 days)."""
        if not isinstance(result, dict) or self.P["start"] is None:
            return None             # 2026-12-20 (6.2) off: result gains no key at all (R0/R1 byte-identical)
        n = _num(now)
        if n is None:
            return None
        self.now, self.now_day = n, self._day(n)
        cut = _cut(n)
        people = result.get("people") if isinstance(result.get("people"), dict) else self.people
        out = {}
        for sid in sorted(self.D):
            p = people.get(sid)
            if p is None:
                continue
            out[sid] = self._snap(self.D[sid], p, n, cut)
        legends = []
        if self._sw("scenes", cut):
            for rk in sorted(self.leg):
                x = self._legend_of(rk, self.now_day)
                if x is not None:
                    legends.append(x)
                    s = out.get(x["sid"])
                    if s is not None:
                        s.setdefault("legend", []).append(x["route"])
        pend = sum(1 for d in self.D.values() for it in d.pend if not it["done"])
        result["progress"] = {"v": 1, "start": self.start or "", "start_t": self.start_t, "now": n,
                              "day": self.now_day, "people": out,
                              "legends": sorted(legends, key=lambda x: (x["route"].lower(), x["route_key"])),
                              "stats": dict(self.stats, pending=pend), "warnings": list(self.P["warn"]),
                              "errors": self.errors()}
        return None

    def _snap(self, d, p, n, cut):
        self._peaks(d, p)
        r = self._r(cut)
        lvdefs = _levels_k(self.P, _k(self.P, cut))
        mets = {}
        for sc in SCENES:
            for lv in lvdefs[sc]["levels"]:
                for st in lv["any"]:
                    for m, _n in _set_goals(st)[0]:
                        if m not in mets:
                            v = self._metric(d, p, m)
                            mets[m] = round(v, 1) if isinstance(v, float) else v
        s = {"lv": {sc: [d.lv[sc], d.lvs.get(sc, [""])[-1], list(d.lvs.get(sc, []))] for sc in sorted(d.lv)},
             "m": {k: v for k, v in sorted(mets.items()) if v}, "show": copy.deepcopy(d.show)}
        if self._sw("realism", cut):
            s["real"] = self._real_snap(d, p, n, cut, r)
        lo = n - 30 * 86400
        inc = {}
        for t, b, m in d.inc:
            if lo <= t <= n:
                inc[b] = inc.get(b, 0) + m
        if inc:
            s["inc"] = sorted(([b, m] for b, m in inc.items()), key=lambda x: (-x[1], x[0]))
        ev = d.terms.get("events") or []
        e30 = len({x[2] for x in ev if lo <= x[0] <= n})
        if e30:
            s["ev30"] = e30
        return s

    def _real_snap(self, d, p, n, cut, r):
        real = r["real"]
        day = self.now_day
        sp = p.get("rp") if isinstance(p.get("rp"), dict) else {}
        lic = sp.get("lic")
        lic_rules = _rp_licence_on(self.c, day)
        pts = _lic_points(lic, day)
        lic_on = self._lic_on(d, p, n, day)
        km = self._clean_km(d, n)
        rt, why = self._last_restart(d, n)
        if rt is not None and self.start_t is not None and rt < self.start_t:
            rt, why = None, ""
        car = None
        if d.last_on is not None:
            cid = self._resolve(d.last_on[1])
            cars = p.get("cars") if isinstance(p.get("cars"), dict) else {}
            if not cid:
                state = "unknown"
            elif cid in cars or cid == p.get("starter"):
                state = "yours"
            elif cid in self._reg(p, n):
                state = "rented"
            else:
                state = "borrowed"
            car = {"name": d.last_on[1], "state": state}
        used = d.real_day.get(day, [0, 0])
        mmax, xmax = real["max_money_day"], real["max_xp_day"]
        complete = (mmax > 0 and used[0] >= mmax) or (mmax == 0 and used[1] >= xmax)
        days = sorted((x for x, v in d.base_day.items() if v > 0 and x <= day), reverse=True)[:7]
        avg = (sum(d.base_day[x] for x in days) + len(days) // 2) // len(days) if days else 0
        return {"paid": list(d.paid), "rows": len(d.rowlog),
                "dig": hashlib.sha256(json.dumps(d.rowlog).encode("utf-8")).hexdigest()[:16],
                "today": [used[0], used[1], bool(complete)],
                "lic": {"rules": lic_rules, "on": bool(lic_on), "points": pts, "max": _lic_max(lic),
                        "days": self._lic_days(d, day) if pts == 0 else 0, "need": real["licence_days"]},
                "clean": {"km": round(km, 1), "need": real["clean_km"], "on": km + 1e-9 >= real["clean_km"],
                          "why": why if rt is not None else "", "at": _ts_of(rt)[11:16] if rt is not None else ""},
                "car": car, "rules": d.last_any[1] if d.last_any is not None else True, "avg_day": avg,
                "pending": sum(1 for it in d.pend if not it["done"])}


_SEE = {"car_use": Fold._see_car_use, "activity": Fold._see_activity, "run": Fold._see_run, "race": Fold._see_race,
        "drag": Fold._see_drag, "rp_job": Fold._see_job, "rp_bust": Fold._see_bust, "rp_plate": Fold._see_bust,
        "rp_fine": Fold._see_fine, "rp_course": Fold._see_course, "rp_cells": Fold._see_cells,
        "fake_plate": Fold._see_fake, "prog_show": Fold._see_show, "drift": Fold._see_drift}


def _bucket(route, src):
    if src in ("realism", "scenes"):
        return src
    if src == "challenge":
        return "challenges"
    if src in ("crew_event", "event"):
        return "events"
    r = str(route or "")
    if r in ("Job", "Jobs"):
        return "jobs"
    if r == "Police":
        return "police"
    if r == "Sponsor":
        return "sponsors"
    if r == "Drag":
        return "drag"
    if r == "Map":
        return "map"
    if r in ("Weekly", "Medal", "Story", "Achievement", "Contract", "Contracts"):
        return "career"
    if r in ("Bet", "Bets", "Back", "Club", "House"):
        return "bets"
    return "driving"


def _route_fallback(rk):
    kind, _, aid = str(rk).partition(":")
    names = {"TIMEATTACK": "Time Attack", "SPRINT": "Sprint", "DRIFT": "Drift", "CHECKPOINT": "Checkpoint", "RACE": "Race"}
    return f"{names.get(kind, kind.title())} #{aid[-4:]}"


# ------------------------------------------------------------------------------------------------ exports (8.4)
def _pr(result):
    pr = result.get("progress") if isinstance(result, dict) else None
    return pr if isinstance(pr, dict) and isinstance(pr.get("people"), dict) else None


def _levels_now(c, cut):
    P = _prep(c)
    return _levels_k(P, _k(P, cut)), P["by_k"][_k(P, cut)]


def _rent_price(c, cls):
    sh = c.get("shop") if isinstance(c.get("shop"), dict) else {}
    row = (sh.get("classes") or {}).get(cls) if isinstance(sh.get("classes"), dict) else None
    if not isinstance(row, dict):
        return None
    if _num(row.get("rent")) is not None and row["rent"] > 0:
        return int(row["rent"])
    rent = c.get("rent") if isinstance(c.get("rent"), dict) else {}
    pct = _num(rent.get("pct"))
    pct = 1 if pct is None else pct
    price = _int(row.get("price"))
    return int(price * pct // 100) if price > 0 else None


def _next_sets(c, sc, level, m, lvdefs):
    """The goals of the next level: [[{"m", "have", "need", "text"}]] (sets, each a list of goals)."""
    defs = lvdefs[sc]["levels"]
    if level >= len(defs):
        return None
    sets = []
    for st in defs[level]["any"]:
        goals, bad = _set_goals(st)
        if bad or not goals:
            continue
        sets.append([{"m": g, "have": int(m.get(g, 0)), "need": n, "text": METRIC_TEXT.get(g, g)} for g, n in goals])
    return {"name": defs[level]["name"], "sets": sets} if sets else None


def _closest(nx):
    """(share met 0..1, the missing text) of the easiest set."""
    best = None
    for st in nx["sets"]:
        share = sum(min(1.0, g["have"] / g["need"]) for g in st) / len(st)
        miss = [_goal_text(g["m"], g["need"], False) if g["have"] <= 0 or g["m"] == "reliability"
                else _goal_text(g["m"], g["need"] - g["have"], True) for g in st if g["have"] < g["need"]]
        if best is None or share > best[0]:
            best = (share, " and ".join(miss))
    return best


def private(result, c, sid, now):
    """me.progress (8.4): realism from step A, scenes/try/next/dims/show from step B. None when nothing is on."""
    pr = _pr(result)
    if pr is None or not isinstance(c, dict):
        return None
    s = pr["people"].get(sid)
    p = (result.get("people") or {}).get(sid)
    if s is None or not isinstance(p, dict):
        return None
    cut = _cut(now)
    P = _prep(c)
    lvdefs, r = _levels_now(c, cut)
    real = r["real"]
    out = {"v": 1}
    rs = s.get("real")
    if rs is not None and _on(P, "realism", cut):
        lic, cl = rs["lic"], rs["clean"]
        car_pm, lic_pm, clean_pm = real["car"], real["licence"], real["clean"]
        pm = min(real["max_pm"], car_pm + (lic_pm if lic["on"] else 0) + (clean_pm if cl["on"] else 0))
        ctext = ""
        if rs.get("car"):
            nm, st = rs["car"]["name"], rs["car"]["state"]
            ctext = {"yours": f"{nm} · yours", "rented": f"{nm} · rented", "borrowed": f"{nm} · borrowed: standard pay",
                     "unknown": "car not recognised: standard pay"}.get(st, nm)
        mx = lic.get("max") or 12
        if not lic["rules"]:
            ltext = "licence points are off"
        elif lic["points"] is None:
            ltext = f"{mx}/{mx} points"
        elif lic["points"] >= 1:
            ltext = f"{lic['points']}/{mx} points"
        else:
            ltext = (f"0/{mx} points · back after {lic['need']} clean driving days ({min(lic['days'], lic['need'])} of "
                     f"{lic['need']}), or at once with the course")
        if cl["on"]:
            ktext = f"{cl['km']:g} km since the last restart"
        else:
            left = max(0.1, round(cl["need"] - cl["km"], 1))
            ktext = f"again in {left:g} km" + (f" · restarted {cl['at']}: {_text(r, _WHY.get(cl['why'], 'why_fine'))}"
                                                if cl["why"] else "")
        cls_ = [x for x in CLASS_ORDER if _rent_price(c, x)]
        payback = {x: (_rent_price(c, x) * 1000 + pm - 1) // pm for x in cls_} if pm > 0 else {}
        out["realism"] = {
            "start": P["start"] or "", "now_pct": _pct(pm), "max_pct": _pct(real["max_pm"]), "rules": bool(rs["rules"]),
            "parts": [
                {"id": "car", "label": _text(r, "part_car"), "pct": _pct(car_pm), "on": None, "text": ctext,
                 "how": _text(r, "how_car")},
                {"id": "licence", "label": _text(r, "part_licence"), "pct": _pct(lic_pm), "on": bool(lic["on"]),
                 "text": ltext, "how": _text(r, "how_licence", days=real["licence_days"])},
                {"id": "clean", "label": _text(r, "part_clean"), "pct": _pct(clean_pm), "on": bool(cl["on"]),
                 "text": ktext, "km": cl["km"], "need": cl["need"],
                 "why": _text(r, _WHY[cl["why"]]) if cl["why"] in _WHY and not cl["on"] else "",
                 "how": _text(r, "how_clean", km=f"{real['clean_km']:g}")}],
            "today": {"money": rs["today"][0], "xp": rs["today"][1], "complete": bool(rs["today"][2])},
            "avg_day": rs["avg_day"], "payback": payback}
    m = s.get("m") or {}
    lv = s.get("lv") or {}
    if _on(P, "scenes", cut):
        scenes, tries, nexts = {}, [], []
        for sc in SCENES:
            lim = min(3, r["open"].get(sc, 3))
            if lim < 1:
                continue
            cur = lv.get(sc, [0, ""])[0]
            nx = _next_sets(c, sc, cur, m, lvdefs) if cur < lim else None
            if cur >= 1:
                row = {"level": cur, "name": lvdefs[sc]["levels"][cur - 1]["name"], "dim": HOME[sc],
                       "since": lv[sc][1]}
                if sc not in NO_TITLE_SCENES:
                    row["id"] = f"sc_{sc}_{cur}"
                if nx:
                    row["next"] = nx
                opens = _opens(c, sc, cur)
                if opens:
                    row["opens"] = opens
                scenes[sc] = row
            elif nx:
                cl_ = _closest(nx)
                if cl_ is not None:
                    tries.append((-cl_[0], sc, f"{cl_[1]} → {nx['name']}"))
            if nx:
                cl_ = _closest(nx)
                if cl_ is not None:
                    nexts.append((-cl_[0], sc, f"{cl_[1]} → {nx['name']}"))
        out["scenes"] = scenes
        tries.sort()
        out["try"] = [{"scene": sc, "text": tx} for _s, sc, tx in tries[:3]]
        nexts.sort()
        if nexts:
            out["next"] = {"scene": nexts[0][1], "text": nexts[0][2]}
    if _on(P, "profile", cut):
        out["dims"] = _dims(result, c, sid, s, p, lvdefs)
        out["show"] = _show_of(s, lvdefs, r)
    return out if len(out) > 1 else None


def _opens(c, sc, level):
    sp = c.get("sponsors") if isinstance(c.get("sponsors"), dict) else {}
    deals = sp.get("deals") if isinstance(sp.get("deals"), dict) else {}
    out = []
    for _id, dl in sorted(deals.items()):
        req = dl.get("requires") if isinstance(dl, dict) else None
        anyv = req.get("any") if isinstance(req, dict) else None
        for x in anyv if isinstance(anyv, list) else []:
            if isinstance(x, dict) and x.get("scene") == sc and _int(x.get("level"), 9) <= level and dl.get("name"):
                out.append(str(dl["name"])[:40])
                break
    return out[:3]


def _title_name(c, tid, lvdefs):
    if not tid:
        return ""
    if tid.startswith("sc_"):
        sc, _, n = tid[3:].rpartition("_")
        try:
            return lvdefs[sc]["levels"][int(n) - 1]["name"]
        except (KeyError, IndexError, ValueError):
            return ""
    sh = c.get("shop") if isinstance(c.get("shop"), dict) else {}
    ts = sh.get("titles")
    rows = ts.values() if isinstance(ts, dict) else ts if isinstance(ts, list) else []
    for x in rows:
        if isinstance(x, dict) and x.get("id") == tid:
            return str(x.get("name") or "")[:40]
    return ""


def _show_of(s, lvdefs, r):
    lv = s.get("lv") or {}
    show = s.get("show")
    if show and show.get("scenes"):
        sc = [x for x in show["scenes"] if lv.get(x, [0])[0] >= 1][:3]
    else:
        held = sorted(((-v[0], -_dnum(v[1]), k) for k, v in lv.items() if v[0] >= 1 and k != "clean"))
        sc = [k for _a, _b, k in held][:3]
    return {"scenes": sc, "clean_public": bool(show and show.get("clean_public"))}


def _dnum(day):
    try:
        return datetime.date.fromisoformat(day).toordinal()
    except (TypeError, ValueError):
        return 0


def _dims(result, c, sid, s, p, lvdefs):
    """The five profile lines (2.3); empty facts are left out."""
    lv = s.get("lv") or {}
    m = s.get("m") or {}
    show = _show_of(s, lvdefs, None)
    ident = {}
    tn = _title_name(c, str(p.get("title") or ""), lvdefs)
    if tn:
        ident["title"] = tn
    if p.get("plate"):
        ident["plate"] = str(p["plate"])[:12]
    if show["scenes"]:
        ident["showcase"] = show["scenes"]
    eco = {"wallet": _int(p.get("money"))}
    cars = p.get("cars") if isinstance(p.get("cars"), dict) else {}
    if cars:
        eco["cars"] = len(cars)
        cls = {}
        sh = c.get("shop") if isinstance(c.get("shop"), dict) else {}
        rows = sh.get("cars")
        rows = rows.values() if isinstance(rows, dict) else rows if isinstance(rows, list) else []
        cmap = {str(x.get("id")): x.get("class") for x in rows if isinstance(x, dict)}
        for cid in cars:
            if cmap.get(cid):
                cls[cmap[cid]] = 1
        if cls:
            eco["classes"] = [x for x in CLASS_ORDER if x in cls] + sorted(x for x in cls if x not in CLASS_ORDER)
        eco["value"] = sum(_int(v) for v in cars.values())
    if s.get("inc"):
        eco["income_30"] = [{"src": b, "money": n} for b, n in s["inc"][:8]]
    soc = {}
    if s.get("ev30"):
        soc["events_30"] = s["ev30"]
    if lv.get("meets", [0])[0] >= 1:
        soc["meets"] = lvdefs["meets"]["levels"][lv["meets"][0] - 1]["name"]
    leg = {}
    for k, v in (("records", _int(p.get("records_held"))), ("records_peak", m.get("held_peak", 0)),
                 ("golds", m.get("gold_routes", 0)), ("chapters", len(p.get("chapters") or {})),
                 ("map_pct", m.get("map_pct", 0)), ("hosted", m.get("hosted_held", 0))):
        if v:
            leg[k] = v
    if s.get("legend"):
        leg["legend"] = sorted(set(s["legend"]))[:5]
    skill = {sc: lvdefs[sc]["levels"][lv[sc][0] - 1]["name"] for sc in SCENES
             if HOME[sc] == "skill" and lv.get(sc, [0])[0] >= 1 and sc in lvdefs}
    out = {"identity": ident, "economic": eco, "social": soc, "legacy": leg}
    if skill:
        out["skill"] = skill
    return {k: v for k, v in out.items() if v}


def public_card(result, c, sid):
    """The driver row's "scenes": at most 3 {s, l}; Clean only with clean_public (8.4)."""
    pr = _pr(result)
    if pr is None or not isinstance(c, dict) or not _on(_prep(c), "scenes", _cut(pr.get("now"))):
        return []
    s = pr["people"].get(sid)
    if s is None:
        return []
    lv = s.get("lv") or {}
    show = s.get("show") or {}
    clean_ok = show.get("clean_public") is True
    if show.get("scenes"):
        pick = [x for x in show["scenes"] if lv.get(x, [0])[0] >= 1 and (x != "clean" or clean_ok)]
    else:
        held = sorted((-v[0], -_dnum(v[1]), k) for k, v in lv.items() if v[0] >= 1 and (k != "clean" or clean_ok))
        pick = [k for _a, _b, k in held]
    return [{"s": x, "l": lv[x][0]} for x in pick[:3] if _SCENE_ID_RE.match(x)]


def public_doc(result, c, now):
    """export_doc["progress"] (8.4): levels, since, counts and Local Legends; no realism, no wealth, no Steam ID."""
    pr = _pr(result)
    cut = _cut(now)
    if pr is None or not isinstance(c, dict) or not _on(_prep(c), "scenes", cut):
        return None
    lvdefs, r = _levels_now(c, cut)
    names = {sid: str(q.get("driver") or "") for sid, q in (result.get("people") or {}).items() if isinstance(q, dict)}
    scenes = []
    for sc in SCENES:
        lim = min(3, r["open"].get(sc, 3))
        if lim < 1:
            continue
        defs = lvdefs[sc]["levels"][:lim]          # only the levels open now (Meets: 1 in 6.2)
        n, rows = [0] * len(defs), []
        for sid, s in pr["people"].items():
            v = (s.get("lv") or {}).get(sc)
            if not v or v[0] < 1:
                continue
            n[min(v[0], len(defs)) - 1] += 1
            if sc == "clean" and not ((s.get("show") or {}).get("clean_public") is True):
                continue
            if names.get(sid):
                rows.append((-v[0], v[1], names[sid].lower(), {"driver": names[sid], "level": v[0], "since": v[1]}))
        rows.sort(key=lambda x: x[:3])
        scenes.append({"id": sc, "name": lvdefs[sc]["name"], "dim": HOME[sc], "levels": [x["name"] for x in defs],
                       "n": n, "rows": [x[3] for x in rows[:25]]})
    legends = [{"route": x["route"], "driver": x["driver"], "n": x["n"]} for x in pr.get("legends") or [] if x.get("driver")]
    return {"v": 1, "start": (pr.get("start") or "")[:10], "scenes": scenes, "legends": legends[:60]}


def rules_doc(c, now):
    """progress_rules for the shop doc (8.4); present once progress.enabled is set in the base block (R1b)."""
    if not isinstance(c, dict):
        return None
    blk = _block(c)
    P = _prep(c)
    if blk.get("enabled") is not True and P["start"] is None:
        return None
    cut = _cut(now)
    lvdefs, r = _levels_now(c, cut)
    real = r["real"]
    scenes = []
    if _on(P, "scenes", cut):
        for sc in SCENES:
            lim = min(3, r["open"].get(sc, 3))
            if lim < 1:
                continue
            scenes.append({"id": sc, "name": lvdefs[sc]["name"], "dim": HOME[sc],
                           "levels": [{"name": x["name"], "needs": _needs_text(x)} for x in lvdefs[sc]["levels"][:lim]]})
    return {"start": P["start"] or "", "start_t": int(P["start_t"]) if P["start_t"] else 0,
            "realism": {"parts": [{"id": x, "label": _text(r, "part_" + x), "pct": _pct(real[x])} for x in PARTS],
                        "car_gate": bool(real["car_gate"]), "max_pct": _pct(real["max_pm"]),
                        "max_money_day": real["max_money_day"], "max_xp_day": real["max_xp_day"],
                        "clean_km": real["clean_km"]},
            "scenes": scenes,
            "xp": {k: r["xp"][k] for k in sorted(r["xp"])} if _on(P, "xp_sources", cut) else {},
            "drift": {k: r["drift"][k] for k in ("shadow", "min_secs", "max_secs", "max_runs_per_day")},
            "warnings": len(P["warn"])}


def config_diff_rows(a, b, names):
    """--check-config lines (P2 16.2): "LEVEL LOST", "TITLE LOST", "REALISM LESS", "REALISM MOVED"."""
    pa, pb = _pr(a), _pr(b)
    if pa is None and pb is None:
        return []
    pa = pa or {"people": {}}
    pb = pb or {"people": {}}
    peo_a = a.get("people") if isinstance(a, dict) and isinstance(a.get("people"), dict) else {}
    peo_b = b.get("people") if isinstance(b, dict) and isinstance(b.get("people"), dict) else {}

    def who(sid):
        q = peo_b.get(sid) or peo_a.get(sid) or {}
        return str(q.get("driver") or "a driver")

    out = []
    for sid in sorted(set(pa["people"]) | set(pb["people"]), key=lambda x: (who(x).lower(), x)):
        sa, sb = pa["people"].get(sid) or {}, pb["people"].get(sid) or {}
        lines = []
        for sc in SCENES:
            la = ((sa.get("lv") or {}).get(sc) or [0])[0]
            lb = ((sb.get("lv") or {}).get(sc) or [0])[0]
            if lb < la:
                lines.append(f"  scene {SCENE_NAMES[sc]}: level {la} -> {lb or 'none'}   <- LEVEL LOST")
        ta = [t for t in ((peo_a.get(sid) or {}).get("titles") or []) if str(t).startswith("sc_")]
        tb = set((peo_b.get(sid) or {}).get("titles") or [])
        for t in ta:
            if t not in tb:
                lines.append(f"  title {t}   <- TITLE LOST")
        ra, rb = sa.get("real"), sb.get("real")
        if ra is not None:
            ma, xa = ra["paid"]
            mb, xb = (rb or {"paid": [0, 0]})["paid"]
            if mb < ma or xb < xa:
                lines.append(f"  realism {_money(ma)}, {xa} XP -> {_money(mb)}, {xb} XP   <- REALISM LESS")
            elif rb is not None and (ra.get("dig") != rb.get("dig")):
                lines.append(f"  realism rows {ra.get('rows', 0)} -> {rb.get('rows', 0)} ({_money(ma)} -> {_money(mb)})"
                             f"   <- REALISM MOVED")
        if lines:
            out.append(f"{who(sid)}: progression")
            out += lines
    return out


def report(result, c):
    """Counts only, no ids (17.3)."""
    pr = _pr(result)
    P = _prep(c if isinstance(c, dict) else {})
    if pr is None:
        return {"live": False, "warnings": list(P["warn"])}
    lv = {sc: [0, 0, 0] for sc in SCENES}
    with_lv = 0
    for s in pr["people"].values():
        got = False
        for sc, v in (s.get("lv") or {}).items():
            if sc in lv and 1 <= v[0] <= 3:
                lv[sc][v[0] - 1] += 1
                got = True
        with_lv += got
    st = pr.get("stats") or {}
    return {"live": True, "drivers": len(pr["people"]), "drivers_with_levels": with_lv,
            "levels": {k: v for k, v in lv.items() if any(v)}, "legends": len(pr.get("legends") or []),
            "realism_rows": st.get("rows", 0), "realism_money": st.get("money", 0), "realism_xp": st.get("xp", 0),
            "decided": st.get("decided", 0), "expired": st.get("expired", 0), "pending": st.get("pending", 0),
            "xp_rows": st.get("xp_rows", 0), "errors": {k: v[0] for k, v in (pr.get("errors") or {}).items()},
            "warnings": list(P["warn"])}


def check_show(c, sid, p, params, base, result, now):
    """The prog_show action (8.2): up to 3 scenes with a level, and the Clean opt-in -> (entry, message)."""
    cut = _cut(now)
    if not isinstance(c, dict) or not _on(_prep(c), "profile", cut):
        raise ValueError(TEXTS["profile_later"])
    params = params if isinstance(params, dict) else {}
    pr = _pr(result)
    s = (pr["people"].get(sid) if pr else None) or {}
    lv = s.get("lv") or {}
    raw = params.get("scenes")
    if raw is None:
        raw = []
    if not isinstance(raw, list) or len(raw) > 3:
        raise ValueError(TEXTS["show_refused"])
    pick = []
    for x in raw:
        if not isinstance(x, str) or x not in SCENES or lv.get(x, [0])[0] < 1 or x in pick:
            raise ValueError(TEXTS["show_refused"])
        pick.append(x)
    cp = params.get("clean_public")
    if cp is not None and not isinstance(cp, bool):
        raise ValueError("clean_public is yes or no")
    entry = dict(base if isinstance(base, dict) else {}, type="prog_show", scenes=pick, clean_public=cp is True)
    lvdefs, _r = _levels_now(c, cut)
    shown = ", ".join(lvdefs[x]["levels"][lv[x][0] - 1]["name"] for x in pick)
    return entry, ("your card shows " + shown if pick else "your card shows your highest levels")
