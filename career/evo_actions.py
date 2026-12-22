"""EVO Career own-page actions (2026-12-15, part 2): the shape check the website does before queueing.

The website (box or home) only checks that an action LOOKS right and queues it (sdc_actions.Queue, its own file).
The home relay (deploy/evo-relay.py) then checks every money rule against the live career (evo_career.py, next
to the EVO Nords board) and writes the verdict back. So nothing here can move money on its own.
2026-12-16 (part 4 proposals, every feature off by default in the engine): sponsor_sign / sponsor_quit (weekly
challenges + sponsor deals) and club_enter / club_leave (club races with an entry fee). Shape only, like the rest: the
engine's check_action says "sponsor deals are not open yet" / "club races are not open yet" while a feature is off.
2026-12-16 (app v5, in-game menu): actions from the drift & drag app. The app only knows the private key its drag token
stands for, never the Steam ID, so its queue items carry "pk:<private key>" (app_ref). owner_of() maps both kinds to the
private key: the /evo/me page and the app of one driver share one set of queue limits (EvoQueue), and apply_once finds
the driver by that key in the live career under its lock (deploy/evo-relay.py passes the item's field on unchanged).
2026-12-17 (release 5.2, the owner: "Pool"): "back" = put a stake on another driver's next race (to, stake), shape only like
bet_offer; the target is found by name_key() and is never `hidden`, the same as a bet target.
2026-12-19 (Roleplay 6.0, design section 4; the website's EVO_RP switch and the engine's "roleplay" block both default
OFF): two new groups of kinds, shape only like the rest (the engine re-derives jobs and decides every amount):
  RP_ACTIONS     from the drift app through /api/evo-app/action (never from the /evo/me page):
                 rp_job {job_id, group?, secs, km, stars, events} (+ "site" {at, km, secs}: the website's own stamp of
                 what its position feed saw of the job, review 20/12; never taken from the app), rp_fine {cam_id, kind,
                 speed, limit},
                 rp_fuel {litres, at_station, station_id?, x?, z?} (litres the GAME's tank gained, the owner 2026-12-20;
                 no virtual tank, no rp_tow), rp_course {secs, events}
  SYSTEM_ACTIONS only the website itself makes them (validate_user refuses them, so no page or app can post one):
                 rp_cells {cells: ["cx:cz", ...]} and rp_cars {cars: [...]} (the position feed, batched every
                 minute per driver), rp_bust {target, target_pk, stars} (a police bust the box checked on the live
                 tracks; the item belongs to the officer, target_pk is the target's private key).
  The queue gives roleplay kinds their own limits (RP_OPEN_MAX open, RP_PER_DAY a day, RP_KEEP kept), so they never
  use up a driver's one-open / 40-a-day career actions, and website items ("sys") count for neither. Without any
  roleplay item in the file the queue behaves (and writes) exactly as before.
2026-12-20 (6.1, route names): one more website kind, rp_tp {tps: [[t_pre, x_pre, z_pre, t_post, x_post, z_post],
  ...]}: the teleports the position feed saw (epoch seconds of the website's clock, game metres), batched every minute
  like rp_cells. No money: the engine only learns where each free-roam activity starts and finishes from them.
2026-12-20 (6.1 r3, release61 DECISIONS D8d): a roleplay payload keeps the app's "cid" (16 lowercase hex digits; the
  website puts it into the params, anything else is dropped), and apply_once answers a cid that is already in the
  ledger (same driver, same kind) with that entry's message: a re-sent roleplay action is applied once, whatever path.
2026-12-20 (6.2, release62 INTEGRATION_62 2.2, K27, K47, K54; every part ships dark, the engine decides): the new
  driver kinds (cars: rent_car; crews 2.0: crew_look ... crew_pref and the optional keys of crew_rules, crew_join and
  crew_leave; challenges 2.0: ch_create ... ch_prefs; progression 2.0: prog_show; police 2.0: fake_plate,
  impound_release) and website kinds (rp_car_use, ch_att, rp_drift, rp_plate), shape only, each with its own branch:
  a kind without one is "unknown action" (bet_accept / bet_decline / bet_cancel have an explicit branch now) and an
  unknown website kind no longer falls into the rp_bust shape. rp_fine keeps the website's own "car" stamp (K54).
  BUCKETS: ch_rsvp and ch_prefs have a light bucket (1 open, 10 a day) apart from the 40 (K27). apply_once looks up
  the names of ch_create (to, invite), takes export=False (append + the engine's .dirty mark, no export: the relay's
  batch, 2.9) and lets the engine's RuntimeError("career paused: ...") through (K47). Every 6.1 kind keeps its 6.1
  answer.
"""
import hashlib
import inspect
import json
import math
import os
import re
import time
import types
import unicodedata

try:
    import evo_batch                    # -- engine500 -- home only: one compute serves a round of website items
except ImportError:
    evo_batch = None

ACTIONS = {
    "buy_car": "Buy car", "starter_car": "Free starter car", "sell_car": "Sell car",
    "buy_title": "Buy title", "set_title": "Show title", "plate": "Number plate",
    "bet_offer": "Offer a bet", "bet_accept": "Accept bet", "bet_decline": "Decline bet", "bet_cancel": "Cancel bet",
    "sponsor_sign": "Sign sponsor", "sponsor_quit": "End sponsor deal",       # part 4 proposal (weekly-sponsors)
    "club_enter": "Enter club race", "club_leave": "Leave club race",          # part 4 proposal (club-races)
    "crew_create": "Found a crew", "crew_rules": "Crew rules", "crew_join": "Join crew",  # crews (the owner 2026-12-17)
    "crew_withdraw": "Withdraw application", "crew_invite": "Invite to crew", "crew_leave": "Leave crew",
    "crew_kick": "Remove from crew",
    "back": "Back a driver",                                                  # backs (the owner 2026-12-17, pool)
    # -- cars --
    "rent_car": "Rent a car for today",                                       # 2026-12-20 (6.2) CARS 3.2
    # -- cars --
    # -- crews 2.0 --
    "crew_look": "Crew emblem", "crew_text": "Crew text", "crew_profile": "Crew profile",     # crews2 E2
    "crew_rename": "Rename crew", "crew_setup": "Crew ranks", "crew_role": "Change rank", "crew_lead": "Make Founder",
    "crew_review": "Answer application", "crew_report": "Report crew", "crew_pref": "Crew settings",
    # -- crews 2.0 --
    # -- challenges 2.0 --
    "ch_create": "Make a challenge", "ch_cancel": "Cancel a challenge", "ch_enter": "Enter a challenge",  # C2 10.6
    "ch_leave": "Leave a challenge", "ch_accept": "Accept a challenge", "ch_decline": "Decline a challenge",
    "ch_rsvp": "Going to an event / Check in", "ch_roster": "Pick a crew roster", "ch_fund": "Add to a bounty",
    "ch_prefs": "Challenge picks",
    # -- challenges 2.0 --
    # -- progression 2.0 --
    "prog_show": "Choose what your card shows",                               # P2 10.6 (from step B)
    # -- progression 2.0 --
    # -- police2 --
    "fake_plate": "Fake plate", "impound_release": "Release from impound",    # INTEGRATION_62 2.10 F, I
    # -- police2 --
    # -- condition --
    "car_repair": "Repair car", "car_insure": "Insure car",
    # -- condition --
    # -- social --
    "soc_send": "Send money",
    # -- social --
    # -- property --
    "prop_buy": "Buy a place", "prop_sell": "Sell a place", "prop_show": "Place on the map",
    # -- property --
    # -- showcase --
    "page_set": "Public driver page",                                         # 2026-12-22 evo_showcase.py
    # -- showcase --
}
# -- ring --
ACTIONS.update({"ring_ticket": "Ring ticket", "ring_school": "Racing school"})
# -- ring --
_ID = re.compile(r"^[a-z0-9_]{1,60}$")
_BET = re.compile(r"^[0-9a-f]{10}$")
_PLATE = re.compile(r"^[A-Za-z0-9 \-]{1,8}$")
_CREW_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '&.!\-]{1,22}[A-Za-z0-9!.]$")     # the same rules as evo_career
_CREW_TAG = re.compile(r"^[A-Z0-9]{0,4}$")
_CREW_REQ = re.compile(r"^(?:time:[A-Z]{2,12}:[A-Za-z0-9_\-]{1,40}|stat:[a-z_]{2,20}:\d{1,7})$")
CREW_MODES, CREW_GATES = ("open", "invite", "test"), ("all", "any")
BET_OFFERS_PER_DAY = 10      # 2026-12-16 (web-security-5): offer + cancel is free, so it is capped per driver per day
REF_RE = re.compile(r"^[A-Za-z0-9|:._\-]{1,80}$")
APP_PREFIX = "pk:"           # 2026-12-16 (app v5): a queue item from the drift app: "pk:" + the driver's private key
_PK = re.compile(r"^[0-9a-f]{32}$")
_CID = re.compile(r"^[0-9a-f]{16}\Z")            # the app's id for one action: a retry gets the same item back
_STEAM_ID = re.compile(r"^7656119\d{10}$")
NO_CAREER = "no career on this Steam account yet: finish a free-roam route on the Eifel server first"

# ── Roleplay 6.0 (2026-12-19) ──
RP_ACTIONS = {"rp_job": "Job done", "rp_fine": "Speed camera fine", "rp_fuel": "Refuel", "rp_course": "Driving course",
              "rp_cruise": "Cruise"}               # 2026-12-21 speed rules: no jobs, no pay, no camera fines
# -- condition --
RP_COND = {"rp_hit": "Car damage"}     # 2026-12-21: hard hits the app saw. Apart: RP_ACTIONS stays the 6.1 table
# -- condition --
# -- ring --
RP_ACTIONS["rp_lap"] = "Ring lap"
# -- ring --
# -- social --
#   soc_send {to, amount} is a driver's own action; soc_help {help, target, target_pk, km} the website's own item (it
#   watched both cars), so an app can never ask for the reward
# -- social --
SYSTEM_ACTIONS = {"rp_cells": "Map driven", "rp_cars": "Cars driven", "rp_bust": "Police bust",
                  "rp_tp": "Teleports",                     # 6.1 (2026-12-20): route names, no money
                  # -- cars --
                  "rp_car_use": "Car driven",               # 2026-12-20 (6.2) CARS 3.2: the website's car pieces
                  # -- cars --
                  # -- challenges 2.0 --
                  "ch_att": "Event attended",               # C2 10.6: the website's attendance line
                  # -- challenges 2.0 --
                  # -- progression 2.0 --
                  "rp_drift": "Drift runs",                 # P2 10.6: signed drift runs (the website writes none in 6.2)
                  # -- progression 2.0 --
                  # -- police2 --
                  "rp_plate": "Plate check",                # 2.10 P: an officer's plate check (the officer's item)
                  # -- police2 --
                  "rp_stars": "Pay off stars",              # -- stars -- paid at a police station (evo_stars)
                  # -- group jobs --
                  "rp_group": "Group job",                  # 2026-12-22: one paid car of a group job (evo_groups)
                  # -- group jobs --
                  }
RP_OPEN_MAX = 3              # open roleplay actions per driver (a fine and a job can be on their way together)
RP_PER_DAY = 150             # roleplay actions per driver per 24 h (the engine has its own caps, e.g. 25 jobs a day)
RP_KEEP = 600                # roleplay + website items kept in the queue file, on top of sdc_actions.KEEP others
RP_CELLS_MAX = 2000          # map cells in one rp_cells item
RP_CARS_MAX = 20
RP_TP_MAX = 50               # 2026-12-20 (6.1): teleport rows in one rp_tp item
RP_TP_AGE_S = 7 * 86400      # a teleport row older than this (or more than RP_TP_AHEAD_S ahead) is refused: a wrong
RP_TP_AHEAD_S = 600          # clock or an item that waited too long; the names need fresh rows only
RP_TP_GAP_S = 3600           # t_post - t_pre at most (the website keeps 60 s of track per driver)
CELL_RE = re.compile(r"^-?\d{1,6}:-?\d{1,6}$")             # "%d:%d" % (floor(x / 50), floor(z / 50))
_RP_JOB = re.compile(r"^[A-Za-z0-9_:.\-]{1,64}$")
_RP_GROUP = re.compile(r"^[A-Z0-9]{4}$")
_RP_ID = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
_RP_EVENT_KEY = re.compile(r"^[a-z_]{1,20}$")

# ── 6.2 (2026-12-20) ──
PAUSED = "the career is paused for a moment: nothing was done, try again in a few minutes"   # K47, K48 (verbatim)
LISTED_SYSTEM = ("rp_bust",)        # website items a driver asked for himself: listed in mine_owner
BUCKETS = {"main": (None, None),    # K27 (open, a day) per driver; None = sdc_actions' MAX_OPEN_PER_PLAYER / MAX_PER_DAY
           "rp": (RP_OPEN_MAX, RP_PER_DAY)}
LIGHT_KINDS = ()
_TEXT_REFUSED = ("Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp")     # crews2 Appendix B step 1 (plus U+00AD; "\n" allowed)
_GAME_M = 100000                    # x and z: game metres
# -- cars --
CAR_PIECES_MAX = 6                  # rp_car_use pieces in one item (CARS 3.2)
_PIECE_ID = re.compile(r"^[A-Za-z0-9_]{1,60}$")
_PIECE_SQ = re.compile(r"^-?\d{1,3}:-?\d{1,3}$")
# -- cars --
# -- crews 2.0 --
_CREW_SHAPES = ("shield", "round", "hex", "diamond", "square", "banner", "crest", "burst")
_CREW_GLYPHS = ("arrow", "bolt", "compass", "crown", "flag", "flame", "gauge", "gear", "mountain", "piston", "road",
                "speed", "star", "trophy", "wheel", "wrench")
_CREW_SPECS = ("street", "drift", "touge", "motorsport", "meets", "tuning", "cruise")
_CREW_LANGS = ("en", "de", "nl", "fr", "it", "es", "pt", "pl", "cs", "sk", "hu", "ro", "sv", "da", "no", "fi", "tr",
               "ru", "uk", "el", "ja", "zh", "ko")
_CREW_TONES = ("", "casual", "competitive", "newcomers")
_CREW_FIELDS = ("desc", "rules", "notice")
_CREW_TITLES = ("founder", "leader", "officer", "recruiter", "member")
_CREW_ROLES = ("leader", "officer", "recruiter", "member", "trial")
_CREW_WHY = ("name", "emblem", "text", "event", "cheating", "other")
CREW_TEXT_MAX, CREW_TEXT_BYTES = 600, 1400
TEXT_REFUSED = "that text has a character that is not allowed"
# -- crews 2.0 --
# -- challenges 2.0 --
BUCKETS["light"] = (1, 10)          # K27, C2 10.6: ch_rsvp and ch_prefs, counted apart from the 40
LIGHT_KINDS = ("ch_rsvp", "ch_prefs")
C2_BODY_MAX = 1000                  # bytes of one ch_* payload, under this (C2 10.1)
_CH = re.compile(r"^(em_)?[0-9a-f]{10}$")
_ROUTE = re.compile(r"^[A-Z]{2,12}:[A-Za-z0-9_\-]{1,40}$")    # the KIND:aid part of CREW_REQ_RE
_LOCAL_TS = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$")
_C2_FMTS = ("route", "time", "count", "duel", "meet", "drift", "cruise", "race", "record", "counter", "goal", "vs")
_C2_SCOPES = ("public", "crew", "invite", "open", "crews")
_C2_KINDS = ("time", "race", "drag", "counter")      # duel kind time (race, drag: 6.2.x); versus race, time, counter
_C2_METRICS = ("finishes", "routes", "pbs", "race_finishes", "wins", "drag_wins", "jobs", "deliveries", "taxi_rides",
               "convoys", "cells")
_C2_CATS = ("individual", "social", "crew", "economic", "community")
_C2_INVITES = ("anyone", "crew", "rivals", "off")
_C2_MONEY_MAX = 100000              # prize, stake, fund: the outer bound of the config; the engine applies its range
# -- challenges 2.0 --
# -- progression 2.0 --
_SCENE = re.compile(r"^[a-z]{2,10}$")
_SCENE_NAMES = {"ta": "time attack", "clean": "clean driving", "explore": "exploring"}
RP_DRIFT_MAX = 20
# -- progression 2.0 --
# -- police2 --
LISTED_SYSTEM = LISTED_SYSTEM + ("rp_plate",)
# -- police2 --
# -- police stops --
SYSTEM_ACTIONS["rp_stop"] = "Police stop"       # 2026-12-21 (evo_stops): what the website saw of one police stop
LISTED_SYSTEM = LISTED_SYSTEM + ("rp_stop",)
_STOP_ACTS = {"warn": "warning", "fine": "fine", "letgo": "let go", "fled": "drove off", "turnin": "turned in",
              "rate": "rating"}
# -- police stops --
LISTED_SYSTEM = LISTED_SYSTEM + ("rp_stars",)       # -- stars --


# -- ring --
def _ring():
    """evo_ring.py next to this file; ValueError on a site that does not have it yet."""
    try:
        import evo_ring
    except ImportError:
        raise ValueError("unknown action") from None
    return evo_ring
# -- ring --
# -- social --
SYSTEM_ACTIONS["soc_help"] = "Roadside help"
LISTED_SYSTEM = LISTED_SYSTEM + ("soc_help",)
_HELP_ID = re.compile(r"[0-9a-f]{10}")
# -- social --
# -- group jobs --
LISTED_SYSTEM = LISTED_SYSTEM + ("rp_group",)     # the driver sees whether it was paid
# -- group jobs --


def is_rp(action):
    """True for every roleplay kind (from the app or from the website itself)."""
    return action in RP_ACTIONS or action in SYSTEM_ACTIONS or action in RP_COND


def _rp_cid(action, cid):
    """2026-12-20 (6.1 r3, D8d): the cid a roleplay payload keeps (16 lowercase hex digits, nothing around them), else
    None: a career action, an odd or missing cid is simply not kept (never an error, so nothing a 6.0 app or website
    sends is refused for it)."""
    return cid if is_rp(action) and isinstance(cid, str) and _CID.fullmatch(cid) else None


def _rp_num(v, lo, hi, what, whole=False):
    if isinstance(v, bool) or v is None:
        raise ValueError(what)
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):     # security review 21/12: a 400-digit number
        raise ValueError(what)
    if not math.isfinite(f) or not lo <= f <= hi:
        raise ValueError(what)
    return int(round(f)) if whole else f


def _rp_events(v):
    """What happened on a job or course: a count, or up to 20 small rows of {short_key: number, text or bool}."""
    if v is None:
        return 0
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return _rp_num(v, 0, 10000, "events must be a count or a short list", whole=True)
    if not isinstance(v, list) or len(v) > 20:
        raise ValueError("events must be a count or a short list")
    out = []
    for e in v:
        if not isinstance(e, dict) or len(e) > 8:
            raise ValueError("events must be a count or a short list")
        row = {}
        for k, x in e.items():
            if not isinstance(k, str) or not _RP_EVENT_KEY.match(k):
                raise ValueError("events must be a count or a short list")
            if x is None or isinstance(x, bool) or (isinstance(x, int) and abs(x) <= 10_000_000):
                row[k] = x
            elif isinstance(x, float) and math.isfinite(x):
                row[k] = round(x, 2)
            elif isinstance(x, str) and len(x) <= 40 and x.isprintable():
                row[k] = x
            else:
                raise ValueError("events must be a count or a short list")
        out.append(row)
    return out


def _rp_validate(action, p):
    """The payload of one roleplay kind (shape only). Feeding the result back in gives the same payload."""
    # -- ring --
    if action == "rp_lap":
        return _ring().validate(action, p)
    # -- ring --
    if action == "rp_job":
        job = str(p.get("job_id") or "")
        if not _RP_JOB.match(job):
            raise ValueError("that job is not valid")
        out = {"job_id": job,
               "secs": _rp_num(p.get("secs"), 1, 86400, "a job takes 1 s to 24 h", whole=True),
               "km": round(_rp_num(p.get("km"), 0, 1000, "km must be 0 to 1000"), 3),
               "stars": _rp_num(0 if p.get("stars") is None else p.get("stars"), 0, 5, "stars must be 0 to 5", whole=True),
               "events": _rp_events(p.get("events"))}
        group = re.sub(r"\s+", "", str(p.get("group") or "")).upper()
        if group:
            if not _RP_GROUP.match(group):
                raise ValueError("a convoy code is 4 letters or digits")
            out["group"] = group
        site = p.get("site")                # review 20/12: what the WEBSITE's position feed saw of this job. The website
        if site is not None:                # adds it itself (server.py drops any "site" the app sends) and the engine
            if not isinstance(site, dict):  # checks the claim against it (km seen, when the drive ended)
                raise ValueError("bad site stamp")
            out["site"] = {"at": _rp_num(site.get("at"), 1e9, 4e9, "bad site stamp", whole=True),
                           "km": round(_rp_num(site.get("km"), 0, 1000, "bad site stamp"), 2),
                           "secs": _rp_num(site.get("secs"), 0, 86400, "bad site stamp", whole=True)}
            # -- abuse --
            for k in ("a", "b"):            # the first and last point the feed saw (missing: not judged)
                v = site.get(k)
                if isinstance(v, (list, tuple)) and len(v) == 2 and all(
                        isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) <= 100000 for x in v):
                    out["site"][k] = [round(float(x), 1) for x in v]
            # -- abuse --
        return out
    if action == "rp_fine":
        cam = str(p.get("cam_id") or "")
        if not _RP_ID.match(cam):
            raise ValueError("unknown camera")
        kind = str(p.get("kind") or "fixed")
        if kind not in ("fixed", "average"):
            raise ValueError("a camera is fixed or average")
        speed = round(_rp_num(p.get("speed"), 0, 500, "speed must be 0 to 500 km/h"), 1)
        limit = _rp_num(p.get("limit"), 5, 300, "limit must be 5 to 300 km/h", whole=True)
        if speed <= limit:
            raise ValueError("not over the limit")
        out = {"cam_id": cam, "kind": kind, "speed": speed, "limit": limit}
        # -- police2 --
        if "car" in p:                  # K54: the website's stamp of the driver's live car name (never the app's own)
            out["car"] = _site_car(p.get("car"))
        # -- police2 --
        # -- map editor --
        if p.get("rev") is not None:    # 2026-12-22: the map edits the app had (evo_mapedit.fine_camera)
            out["rev"] = _rp_num(p.get("rev"), 0, 10 ** 9, "bad map edits number", whole=True)
        # -- map editor --
        return out
    if action == "rp_fuel":         # 2026-12-20: litres the GAME's tank gained (evo_rp.FuelWatch's event); no rp_tow
        out = {"litres": round(_rp_num(p.get("litres"), 0.1, 200, "litres must be 0.1 to 200"), 1),
               "at_station": p.get("at_station") is True}
        station = str(p.get("station_id") or "")
        if station:
            if not _RP_ID.match(station):
                raise ValueError("unknown fuel station")
            out["station_id"] = station
        if p.get("x") is not None or p.get("z") is not None:
            out["x"] = round(_rp_num(p.get("x"), -100000, 100000, "x and z are game metres"), 1)
            out["z"] = round(_rp_num(p.get("z"), -100000, 100000, "x and z are game metres"), 1)
        return out
    # -- condition --
    if action == "rp_hit":
        rows = p.get("hits")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
            raise ValueError("1 to 10 hits")
        out = []
        for h in rows:
            if not isinstance(h, (list, tuple)) or len(h) != 2:
                raise ValueError("a hit is a time and a speed")
            out.append([_rp_num(h[0], 1.7e9, 4e9, "a hit is a time and a speed", whole=True),
                        _rp_num(h[1], 20, 500, "a hit is a time and a speed", whole=True)])
        return {"hits": out}
    # -- condition --
    # -- speed rules --
    if action == "rp_cruise":
        if not isinstance(p.get("on"), bool):
            raise ValueError("cruise is on or off")
        return {"on": p["on"]}
    # -- speed rules --
    if action == "rp_course":
        return {"secs": _rp_num(p.get("secs"), 1, 86400, "a course takes 1 s to 24 h", whole=True),
                "events": _rp_events(p.get("events"))}
    if action == "rp_tp":           # 6.1 (2026-12-20): where the game moved a car at once (start / restart of an activity)
        rows = p.get("tps")
        if not isinstance(rows, list) or not 1 <= len(rows) <= RP_TP_MAX:
            raise ValueError(f"1 to {RP_TP_MAX} teleports")
        now, out = time.time(), []
        for r in rows:
            if not isinstance(r, (list, tuple)) or len(r) != 6:
                raise ValueError("bad teleport row")
            t0 = round(_rp_num(r[0], now - RP_TP_AGE_S, now + RP_TP_AHEAD_S, "bad teleport time"), 1)
            t1 = round(_rp_num(r[3], now - RP_TP_AGE_S, now + RP_TP_AHEAD_S, "bad teleport time"), 1)
            if not 0 <= t1 - t0 <= RP_TP_GAP_S:
                raise ValueError("bad teleport time")
            xz = [round(_rp_num(r[i], -100000, 100000, "x and z are game metres"), 1) for i in (1, 2, 4, 5)]
            out.append([t0, xz[0], xz[1], t1, xz[2], xz[3]])
        return {"tps": sorted(out, key=lambda r: (r[3], r[0], r[1], r[2], r[4], r[5]))}
    if action == "rp_cells":
        cells = p.get("cells")
        if not isinstance(cells, list) or not 1 <= len(cells) <= RP_CELLS_MAX:
            raise ValueError(f"1 to {RP_CELLS_MAX} cells")
        if not all(isinstance(c, str) and CELL_RE.match(c) for c in cells):
            raise ValueError("bad cell id")
        return {"cells": sorted(set(cells))}
    if action == "rp_cars":
        cars = p.get("cars")
        if not isinstance(cars, list) or not 1 <= len(cars) <= RP_CARS_MAX:
            raise ValueError(f"1 to {RP_CARS_MAX} cars")
        names = [clean_name(c)[:48] if isinstance(c, str) else "" for c in cars]
        if not all(n and n.isprintable() for n in names):
            raise ValueError("bad car name")
        return {"cars": sorted(set(names))}
    if action == "rp_bust":         # 2026-12-20 (6.2): an explicit branch (in 6.1 every other kind fell into it)
        target = clean_name(p.get("target"))
        if not 1 <= len(target) <= 40 or not target.isprintable():
            raise ValueError("pick a driver")
        tpk = str(p.get("target_pk") or "")
        if not _PK.match(tpk):
            raise ValueError("pick a driver")
        return {"target": target, "target_pk": tpk,
                "stars": _rp_num(p.get("stars"), 1, 3, "stars must be 1 to 3", whole=True)}
    # -- cars --
    if action == "rp_car_use":      # CARS 3.2 + P2 8.2: up to 6 pieces of the one piece shape (K37)
        pieces = p.get("pieces")
        if not isinstance(pieces, list) or not 1 <= len(pieces) <= CAR_PIECES_MAX:
            raise ValueError(f"1 to {CAR_PIECES_MAX} car pieces")
        out = [q for q in (clean_piece(x) for x in pieces) if q is not None]
        if not out:                 # a bad piece is dropped (the engine drops the same ones); none left: refused
            raise ValueError("no valid car piece")
        return {"pieces": out}
    # -- cars --
    # -- challenges 2.0 --
    if action == "ch_att":          # C2 10.1: the website's attendance line for one event
        first = _c2_int(p.get("first"), 1700000000, 9999999999, "bad attendance line")
        last = _c2_int(p.get("last"), first, 9999999999, "bad attendance line")
        done = _c2_int(0 if p.get("done") is None else p.get("done"), 0, 9999999999, "bad attendance line")
        if 0 < done < 1700000000:
            raise ValueError("bad attendance line")
        mins = _c2_int(p.get("mins"), 0, 1440, "bad attendance line")
        final = False if p.get("final") is None else p.get("final")
        if not isinstance(final, bool):
            raise ValueError("bad attendance line")
        out = {"ch": _ch(p.get("ch")), "mins": mins,
               "active": _c2_int(0 if p.get("active") is None else p.get("active"), 0, mins, "bad attendance line"),
               "first": first, "last": last,
               "wp": _c2_int(0 if p.get("wp") is None else p.get("wp"), 0, 8, "bad attendance line"),
               "done": done, "final": final}
        return _c2_cap(out)
    # -- challenges 2.0 --
    # -- progression 2.0 --
    if action == "rp_drift":        # P2 10.6: signed drift runs (the shape is taken; the website writes none in 6.2)
        runs = p.get("runs")
        if not isinstance(runs, list) or not 1 <= len(runs) <= RP_DRIFT_MAX:
            raise ValueError(f"1 to {RP_DRIFT_MAX} drift runs")
        out = []
        for r in runs:
            if not isinstance(r, dict):
                raise ValueError("bad drift run")
            t0 = _c2_int(r.get("t0"), 1700000001, 9999999999, "bad drift run")
            t1 = _c2_int(r.get("t1"), t0 + 1, t0 + 600, "bad drift run")
            sq = r.get("sq")
            if not isinstance(sq, str) or not _PIECE_SQ.match(sq):
                raise ValueError("bad drift run")
            out.append({"t0": t0, "t1": t1, "score": _c2_int(r.get("score"), 0, 10_000_000, "bad drift run"),
                        "ang": round(_rp_num(r.get("ang"), 0, 180, "bad drift run"), 1),
                        "slip": round(_rp_num(r.get("slip"), 0, 180, "bad drift run"), 1),
                        "vmax": round(_rp_num(r.get("vmax"), 0, 400, "bad drift run"), 1), "sq": sq})
        return {"runs": out}
    # -- progression 2.0 --
    # -- police2 --
    if action == "rp_plate":        # 2.10 P: the target's name and key, and his live car name (<= 30 s old, or "")
        target = clean_name(p.get("target"))
        if not 1 <= len(target) <= 40 or not target.isprintable():
            raise ValueError("pick a driver")
        tpk = str(p.get("target_pk") or "")
        if not _PK.match(tpk):
            raise ValueError("pick a driver")
        return {"target": target, "target_pk": tpk, "car": _site_car(p.get("car"))}
    # -- police2 --
    # -- police stops --
    if action == "rp_stop":
        act = p.get("act")
        if not isinstance(act, str) or act not in _STOP_ACTS:
            raise ValueError("bad police stop")
        out = {"act": act}
        if act != "turnin":
            target, tpk = clean_name(p.get("target")), str(p.get("target_pk") or "")
            if not 1 <= len(target) <= 40 or not target.isprintable() or not _PK.match(tpk):
                raise ValueError("pick a driver")
            out.update(target=target, target_pk=tpk)
        if act == "fine":
            out["level"] = _rp_num(p.get("level"), 1, 3, "pick a fine: 1, 2 or 3", whole=True)
        if act == "rate":
            out["stars"] = _rp_num(p.get("stars"), 1, 5, "give 1 to 5 stars", whole=True)
        return out
    # -- police stops --
    # -- stars --
    if action == "rp_stars":        # the station the website saw the car parked at, and the stars the driver agreed to
        station = str(p.get("station") or "")
        if not _RP_ID.match(station):
            raise ValueError("that is not a police station")
        return {"station": station, "stars": _rp_num(p.get("stars"), 1, 3, "stars must be 1 to 3", whole=True)}
    # -- stars --
    # -- social --
    if action == "soc_help":
        target, tpk, hid = _driver(p.get("target")), str(p.get("target_pk") or ""), str(p.get("help") or "")
        if not _PK.match(tpk) or not _HELP_ID.fullmatch(hid):
            raise ValueError("bad help")
        return {"help": hid, "target": target, "target_pk": tpk, "km": round(_rp_num(p.get("km"), 0, 99, "bad help"), 1)}
    # -- social --
    # -- group jobs --
    if action == "rp_group":
        import evo_groups
        return evo_groups.clean_payload(p)
    # -- group jobs --
    raise ValueError("unknown action")


# ── 6.2 shape helpers (2026-12-20) ──
def _site_car(v):
    """A car name the website stamped (K54): clean_name, at most 48 printable characters, else ""."""
    c = clean_name(v)[:48] if isinstance(v, str) else ""
    return c if c.isprintable() else ""


def _refused_text(text):
    """crews2 Appendix B step 1: categories Cc (except a newline), Cf, Co, Cs, Cn, Zl, Zp and U+00AD."""
    return any(ch != "\n" and (ch == "\u00ad" or unicodedata.category(ch) in _TEXT_REFUSED) for ch in text)


def _text(v, most, what, lines=None):
    """A str of at most `most` characters (and `lines` lines) without the refused characters."""
    if not isinstance(v, str) or len(v) > most or (lines is not None and v.count("\n") >= lines):
        raise ValueError(what)
    if _refused_text(v):
        raise ValueError(TEXT_REFUSED)
    return v


def _bool(v, what):
    if not isinstance(v, bool):
        raise ValueError(what)
    return v


def _c2_int(v, lo, hi, what):
    """A whole number (an int, or a float with no fraction; never a bool) inside [lo, hi]."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(what)
    if isinstance(v, float) and (not math.isfinite(v) or v != int(v)):
        raise ValueError(what)
    v = int(v)
    if not lo <= v <= hi:
        raise ValueError(what)
    return v


def _driver(v, what="pick a driver"):
    """A driver name (clean_name, 1-40 characters, no control characters), as for a bet target."""
    to = clean_name(v)
    if not 1 <= len(to) <= 40 or any(ord(ch) < 32 for ch in to):
        raise ValueError(what)
    return to


def _given(p, k):
    """A key the client set: present, not None and not ""."""
    return p.get(k) is not None and p.get(k) != ""


def _num_piece(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v if math.isfinite(v) else None


def _whole_piece(v):
    v = _num_piece(v)
    return int(v) if v is not None and v == int(v) else None


def clean_piece(x):
    """One car piece of the one shape (K37, CARS 3.2, P2 8.2), the same field bounds as evo_cars.clean_piece (the
    home engine adds the time window): normalised, else None. car, from, to, mv and id always; km, duty, rules, sq,
    sil and unc when given."""
    if not isinstance(x, dict):
        return None
    car = " ".join(unicodedata.normalize("NFKC", x["car"]).split()) if isinstance(x.get("car"), str) else ""
    if not 1 <= len(car) <= 48 or not car.isprintable():
        return None
    f, to = _whole_piece(x.get("from")), _whole_piece(x.get("to"))
    if f is None or to is None or not (1.7e9 < f < to <= f + 1800):
        return None
    span = to - f
    mv = _whole_piece(x.get("mv", 0))
    if mv is None or not 0 <= mv <= 1830 or mv > span + 30:
        return None
    cid = "" if x.get("id") is None else x.get("id")
    if not isinstance(cid, str) or (cid and not _PIECE_ID.match(cid)):
        return None
    out = {"car": car, "from": f, "to": to, "mv": mv, "id": cid}
    if "km" in x:
        km = _num_piece(x["km"])
        if km is None or not 0 <= km <= span * 0.09:
            return None
        out["km"] = round(km, 2)
    if "duty" in x:
        d = _num_piece(x["duty"])
        if d is None or not 0 <= d <= span + 30:
            return None
        out["duty"] = int(round(d))
    if "rules" in x:
        if not isinstance(x["rules"], bool):
            return None
        out["rules"] = x["rules"]
    if "sq" in x:
        sq = x["sq"]
        if not isinstance(sq, list) or len(sq) > 30 or not all(isinstance(q, str) and _PIECE_SQ.match(q) for q in sq):
            return None
        out["sq"] = list(sq)
    if "sil" in x:
        sil = _num_piece(x["sil"])
        if sil is None or not 0 <= sil <= 86400:
            return None
        out["sil"] = int(round(sil))
    if "unc" in x:
        unc = x["unc"]
        if not isinstance(unc, list) or len(unc) > 5:
            return None
        vals = [_whole_piece(u) for u in unc]
        if any(u is None or not f - 60 <= u <= to for u in vals):
            return None
        out["unc"] = vals
    return out


def _ch(v):
    ch = v if isinstance(v, str) else ""
    if not _CH.match(ch):
        raise ValueError("that challenge no longer exists")
    return ch


def _c2_cap(out):
    """Every ch_* payload stays under C2_BODY_MAX bytes (C2 10.1)."""
    if len(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) >= C2_BODY_MAX:
        raise ValueError("that is too long: make it shorter")
    return out


def bucket(action):
    """The queue bucket of a kind (K27): "rp" (roleplay and website kinds), "light" (LIGHT_KINDS) or "main"."""
    return "rp" if is_rp(action) else "light" if action in LIGHT_KINDS else "main"


def is_paused(exc):
    """True for the engine's pause (K47): a RuntimeError whose text starts "career paused"."""
    return isinstance(exc, RuntimeError) and str(exc).startswith("career paused")


def clean_name(name):
    """A driver name as typed: NFKC, every run of whitespace (U+3000 too) one space, stripped (case kept)."""
    return " ".join(unicodedata.normalize("NFKC", str(name or "")).split())


def name_key(name):
    """The one form driver names are compared in (2026-12-16, correctness-12): clean_name + casefold, so
    'Chilled  DVS', a full-width name and an NFD name all find the same career."""
    return clean_name(name).casefold()


def private_key(steam_id):
    """Same as evo_career.private_key: the own-page export is keyed by this, never by the raw Steam ID."""
    return hashlib.sha256(("evo-private:" + str(steam_id or "").strip()).encode("ascii", "ignore")).hexdigest()[:32]


def app_ref(pk):
    """The queue's "steam" field for an action from the drift app (2026-12-16, app v5): "pk:" + the private key the
    app's drag token stands for. The app never knows the Steam ID."""
    pk = str(pk or "")
    if not _PK.match(pk):
        raise ValueError("bad key")
    return APP_PREFIX + pk


def owner_of(who):
    """The private key a queue item (or a caller) belongs to, "" for neither: a Steam ID (the /evo/me page) and
    "pk:<key>" (the drift app) of the same driver give the same key."""
    w = str(who or "")
    if w.startswith(APP_PREFIX):
        return w[len(APP_PREFIX):] if _PK.match(w[len(APP_PREFIX):]) else ""
    return private_key(w) if _STEAM_ID.match(w) else ""


def validate_user(action, params):
    """validate() for what a driver sends (the /evo/me page, the drift app): the website's own kinds are refused as
    unknown, so nobody can post map cells, cars or a bust. The queue and the home apply use this one."""
    if action in SYSTEM_ACTIONS:
        raise ValueError("unknown action")
    return validate(action, params)


def validate(action, params):
    """-> (op, payload) or ValueError. Shape only; the relay at home checks money, ownership and names.
    Takes every kind, the website's own too: deploy/evo-relay.py checks each pulled item with this again."""
    if is_rp(action):                                 # 2026-12-19 roleplay kinds
        p = params if isinstance(params, dict) else {}
        out = _rp_validate(action, p)
        cid = _rp_cid(action, p.get("cid"))           # 2026-12-20 (6.1 r3, D8d): the app's id of this action (the
        if cid:                                       # website puts it into the params): apply_once answers a re-sent
            out["cid"] = cid                          # one from the ledger. Anything else is dropped, never an error
        return action, out                            # (a 6.0 evo_actions drops every "cid": only known keys go out)
    if action not in ACTIONS:
        raise ValueError("unknown action")
    p = params if isinstance(params, dict) else {}
    # -- ring --
    if action in ("ring_ticket", "ring_school"):
        return action, _ring().validate(action, p)
    # -- ring --
    if action in ("buy_car", "starter_car", "sell_car"):
        car = str(p.get("car") or "")
        if not _ID.match(car):
            raise ValueError("pick a car")
        return action, {"car": car}
    if action in ("buy_title", "set_title"):
        title = str(p.get("title") or "")
        if title and not _ID.match(title) or (action == "buy_title" and not title):
            raise ValueError("pick a title")
        return action, {"title": title}
    if action == "plate":
        text = str(p.get("text") or "").strip()
        if not _PLATE.match(text):
            raise ValueError("a plate is 1 to 8 letters, digits, spaces or dashes")
        return action, {"text": text.upper()}
    if action in ("sponsor_sign", "sponsor_quit"):
        sponsor = str(p.get("sponsor") or "")
        if not _ID.match(sponsor):
            raise ValueError("pick a sponsor")
        return action, {"sponsor": sponsor}
    if action == "club_enter":
        level = str(p.get("level") or "")
        if not _ID.match(level):
            raise ValueError("pick a fee level")
        return action, {"level": level}
    if action == "club_leave":
        entry = str(p.get("entry") or "")
        if not _BET.match(entry):                     # entry ids have the bet id shape: 10 hex digits
            raise ValueError("that entry is no longer open")
        return action, {"entry": entry}
    if action == "crew_create":
        name = " ".join(str(p.get("name") or "").split())
        if not _CREW_NAME.match(name):
            raise ValueError("a crew name is 3 to 24 letters, digits, spaces or ' & . ! -, starting with a letter or digit")
        tag = re.sub(r"\s+", "", str(p.get("tag") or "")).upper()
        if not _CREW_TAG.match(tag):
            raise ValueError("a crew tag is up to 4 letters or digits")
        return action, {"name": name, "tag": tag}
    if action == "crew_rules":
        mode, gate = str(p.get("mode") or ""), str(p.get("gate") or "all")
        if mode not in CREW_MODES:
            raise ValueError("pick who can join: open, invite or test")
        if gate not in CREW_GATES:
            raise ValueError("pick all or any")
        reqs = p.get("reqs") if isinstance(p.get("reqs"), list) else []
        reqs = [str(r) for r in reqs if str(r or "")]
        if len(reqs) > 5 or not all(_CREW_REQ.match(r) for r in reqs):
            raise ValueError("one of the requirements is not valid")
        out = {"mode": mode, "gate": gate, "reqs": reqs}
        # -- crews 2.0 --
        if p.get("review") is not None:               # crews2 E2: applications are reviewed
            out["review"] = _bool(p.get("review"), "review is yes or no")
        # -- crews 2.0 --
        return action, out
    if action in ("crew_join", "crew_withdraw"):
        crew = str(p.get("crew") or "")
        if not _BET.match(crew):                      # crew ids have the bet id shape: 10 hex digits
            raise ValueError("that crew no longer exists")
        out = {"crew": crew}
        # -- crews 2.0 --
        if action == "crew_join" and _given(p, "note"):     # crews2 E2: a note to the crew (at most 120 characters)
            out["note"] = _text(p.get("note"), 120, "a note is at most 120 characters")
        # -- crews 2.0 --
        return action, out
    if action == "crew_leave":
        out = {}
        # -- crews 2.0 --
        if _given(p, "successor"):                    # crews2 E2: the Founder names who takes over
            out["successor"] = _driver(p.get("successor"))
        # -- crews 2.0 --
        return action, out
    if action in ("bet_offer", "crew_invite", "crew_kick", "back"):
        to = clean_name(p.get("to"))
        if not 1 <= len(to) <= 40 or any(ord(ch) < 32 for ch in to):
            raise ValueError("pick a driver")
        if action not in ("bet_offer", "back"):
            return action, {"to": to}
        try:
            stake = int(p.get("stake"))
        except (TypeError, ValueError, OverflowError):  # security review 21/12: Infinity
            raise ValueError("stake must be a whole number")
        if not 1 <= stake <= 10_000_000:
            raise ValueError("stake must be a whole number")
        return action, {"to": to, "stake": stake}
    if action in ("bet_accept", "bet_decline", "bet_cancel"):   # 6.2: explicit (6.1 reached it by falling through)
        bet = str(p.get("bet") or "")
        if not _BET.match(bet):
            raise ValueError("that bet is no longer open")
        return action, {"bet": bet}
    # -- cars --
    if action == "rent_car":                          # CARS 3.2: a day pass for one dealer car
        car = str(p.get("car") or "")
        if not _ID.match(car):
            raise ValueError("pick a car")
        return action, {"car": car}
    # -- cars --
    # -- crews 2.0 --
    if action in _CREW2_VALIDATE:
        return action, _CREW2_VALIDATE[action](p)
    # -- crews 2.0 --
    # -- challenges 2.0 --
    if action in _C2_VALIDATE:
        return action, _c2_cap(_C2_VALIDATE[action](p))
    # -- challenges 2.0 --
    # -- progression 2.0 --
    if action == "prog_show":                         # P2 10.6: what the driver's card shows
        return action, _v_prog_show(p)
    # -- progression 2.0 --
    # -- showcase --
    if action == "page_set":                          # {on, clean, garage, car}: evo_showcase.py lies next to this file
        try:
            import evo_showcase
        except ImportError:                           # not deployed here: a plain refusal, never a crash
            raise ValueError("driver pages are not open yet") from None
        return action, evo_showcase.shape(p)
    # -- showcase --
    # -- police2 --
    if action in ("fake_plate", "impound_release"):   # 2.10 F, I: one of the driver's cars
        car = str(p.get("car") or "")
        if not _ID.match(car):
            raise ValueError("pick a car")
        if action == "impound_release":
            return action, {"car": car}
        return action, {"car": car, "on": _bool(p.get("on"), "fit or remove the plate")}
    # -- police2 --
    # -- condition --
    if action in ("car_repair", "car_insure"):        # quote = the price the driver saw: never charged more
        car = str(p.get("car") or "")
        if not _ID.match(car):
            raise ValueError("pick a car")
        out = {"car": car, "quote": _rp_num(p.get("quote"), 0, 10 ** 8, "look at the price first", whole=True)}
        if action == "car_repair":
            if p.get("what") not in ("full", "urgent", "service"):
                raise ValueError("pick a repair")
            out["what"] = p["what"]
            sp = p.get("spot")                        # the website's own stamp of where the driver stands (never the app's)
            if isinstance(sp, dict):
                out["spot"] = {k: round(_rp_num(sp.get(k), lo, hi, "bad position"), 1)
                               for k, lo, hi in (("x", -1e5, 1e5), ("z", -1e5, 1e5), ("v", 0, 600), ("at", 1.7e9, 4e9))}
        return action, out
    # -- condition --
    # -- social --
    if action == "soc_send":
        return action, {"to": _driver(p.get("to")), "amount": _c2_int(p.get("amount"), 1, 1_000_000, "pick how much to send")}
    # -- social --
    # -- property --
    if action in ("prop_buy", "prop_sell", "prop_show"):       # 2026-12-22: ids of eifel_property.json
        i = p.get("prop")
        if not isinstance(i, str) or not re.fullmatch(r"[A-Za-z0-9_]{2,40}", i):
            raise ValueError("pick a place on the map")
        if action == "prop_sell":
            return action, {"prop": i}
        if action == "prop_show":
            return action, {"prop": i, "on": _bool(p.get("on"), "show it or not")}
        q = p.get("quote")                            # the price the driver saw: never charged more
        if type(q) is not int or not 0 <= q <= 10 ** 9:
            raise ValueError("look at the price first")
        return action, {"prop": i, "quote": q, "show": p.get("show") is True}
    # -- property --
    raise ValueError("unknown action")                # 6.2: a kind without a branch never reaches the bet-id check


# -- crews 2.0 --
def _v_crew_look(p):
    shape, glyph = p.get("shape"), p.get("glyph")
    if shape not in _CREW_SHAPES or glyph not in _CREW_GLYPHS:
        raise ValueError("pick a shape and a symbol")
    return {"shape": shape, "glyph": glyph, "c1": _c2_int(p.get("c1"), 0, 15, "pick two colours"),
            "c2": _c2_int(p.get("c2"), 0, 15, "pick two colours")}


def _v_crew_text(p):
    field = p.get("field")
    if field not in _CREW_FIELDS:
        raise ValueError("pick the description, the rules or the notice")
    text = _text(p.get("text"), CREW_TEXT_MAX, f"a crew text is at most {CREW_TEXT_MAX} characters")
    n = len(text.encode("utf-8"))
    if n > CREW_TEXT_BYTES:                           # crews2 E2: the whole body stays under 2,048 bytes
        raise ValueError(f"too long: {n:,} bytes of {CREW_TEXT_BYTES:,}")
    return {"field": field, "text": text}


def _ids(v, known, most, what):
    """A list of at most `most` known ids, deduplicated in order."""
    if not isinstance(v, list) or not all(isinstance(x, str) and x in known for x in v):
        raise ValueError(what)
    out = list(dict.fromkeys(v))
    if len(out) > most:
        raise ValueError(what)
    return out


def _v_crew_profile(p):
    out = {}                                          # full replace: every key optional (the engine fills the rest)
    if p.get("specs") is not None:
        out["specs"] = _ids(p.get("specs"), _CREW_SPECS, 3, "pick up to 3 things your crew is about")
    if p.get("focus") is not None:
        out["focus"] = _text(p.get("focus"), 24, "a focus is at most 24 characters", lines=1)
    if p.get("langs") is not None:
        out["langs"] = _ids(p.get("langs"), _CREW_LANGS, 3, "pick up to 3 languages")
    if p.get("tone") is not None:
        if p.get("tone") not in _CREW_TONES:
            raise ValueError("pick a tone")
        out["tone"] = p.get("tone")
    return out


def _v_crew_rename(p):
    name = " ".join(str(p.get("name") or "").split())
    if not _CREW_NAME.match(name):
        raise ValueError("a crew name is 3 to 24 letters, digits, spaces or ' & . ! -, starting with a letter or digit")
    tag = re.sub(r"\s+", "", str(p.get("tag") or "")).upper()
    if not _CREW_TAG.match(tag):
        raise ValueError("a crew tag is up to 4 letters or digits")
    return {"name": name, "tag": tag}


def _v_crew_setup(p):
    out = {}                                          # full replace: every key optional
    if p.get("titles") is not None:
        t = p.get("titles")
        if not isinstance(t, dict) or len(t) > 5 or not all(k in _CREW_TITLES for k in t):
            raise ValueError("rank titles: founder, leader, officer, recruiter and member")
        out["titles"] = {k: _text(t[k], 16, "a rank title is at most 16 characters", lines=1)
                         for k in _CREW_TITLES if k in t}
    for k in ("members_events", "recruiters_review"):
        if p.get(k) is not None:
            out[k] = _bool(p.get(k), "pick yes or no")
    if p.get("trial_days") is not None:
        out["trial_days"] = _c2_int(p.get("trial_days"), 0, 14, "a trial is 0, 3, 7 or 14 days")
        if out["trial_days"] not in (0, 3, 7, 14):
            raise ValueError("a trial is 0, 3, 7 or 14 days")
    if p.get("trial_auto") is not None:
        out["trial_auto"] = _bool(p.get("trial_auto"), "pick yes or no")
    if p.get("prize_share") is not None:
        if p.get("prize_share") not in ("split", "top"):
            raise ValueError("pick how a stake is shared: split or top")
        out["prize_share"] = p.get("prize_share")
    return out


def _v_crew_role(p):
    role = p.get("role")
    if role not in _CREW_ROLES:
        raise ValueError("pick a rank")
    return {"to": _driver(p.get("to")), "role": role}


def _v_crew_review(p):
    return {"to": _driver(p.get("to")), "ok": _bool(p.get("ok"), "pick yes or no")}


def _v_crew_report(p):
    crew, why = p.get("crew"), p.get("why")
    if not isinstance(crew, str) or not _BET.match(crew):
        raise ValueError("that crew no longer exists")
    if why not in _CREW_WHY:
        raise ValueError("pick a reason")
    out = {"crew": crew, "why": why}
    if why == "event":
        ch = p.get("ch")
        if not isinstance(ch, str) or not _BET.match(ch):
            raise ValueError("pick the event")
        out["ch"] = ch
    return out


def _v_crew_pref(p):
    out = {}                                          # full replace: every key optional
    for k in ("named", "scout"):
        if p.get(k) is not None:
            out[k] = _bool(p.get(k), "pick yes or no")
    if p.get("invites") is not None:
        if p.get("invites") not in ("all", "none"):
            raise ValueError("pick who may invite you")
        out["invites"] = p.get("invites")
    if p.get("block") is not None:
        b = p.get("block")
        if not isinstance(b, list) or not all(isinstance(x, str) and _BET.match(x) for x in b):
            raise ValueError("block up to 20 crews")
        b = list(dict.fromkeys(b))
        if len(b) > 20:
            raise ValueError("block up to 20 crews")
        out["block"] = b
    return out


_CREW2_VALIDATE = {"crew_look": _v_crew_look, "crew_text": _v_crew_text, "crew_profile": _v_crew_profile,
                   "crew_rename": _v_crew_rename, "crew_setup": _v_crew_setup, "crew_role": _v_crew_role,
                   "crew_lead": lambda p: {"to": _driver(p.get("to"))}, "crew_review": _v_crew_review,
                   "crew_report": _v_crew_report, "crew_pref": _v_crew_pref}
# -- crews 2.0 --


# -- challenges 2.0 --
def _route(v):
    if not isinstance(v, str) or not _ROUTE.match(v):
        raise ValueError("pick a route from the list")
    return v


def _metres(v):
    return round(_rp_num(v, -_GAME_M, _GAME_M, "x and z are game metres"), 1)


def _point(v):
    if isinstance(v, dict):
        v = [v.get("x"), v.get("z")]
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        raise ValueError("a waypoint is x and z in game metres")
    return [_metres(v[0]), _metres(v[1])]


def _v_ch_create(p):
    """C2 10.1, 5.1, 7.2: shape only, every key but fmt optional; the engine checks the rest (rights, money, places,
    the reserved 6.2.x keys with "coming in a later update")."""
    fmt = p.get("fmt")
    if fmt not in _C2_FMTS:
        raise ValueError("pick a challenge type")
    out = {"fmt": fmt}
    if _given(p, "route"):
        out["route"] = _route(p.get("route"))
    if _given(p, "target") and p.get("target") != 0:     # 0 = no target
        out["target"] = _c2_int(p.get("target"), 1, 86_400_000, "pick a target time")
    if _given(p, "count"):
        out["count"] = _c2_int(p.get("count"), 2, 10, "a count is 2 to 10 finishes")
    if _given(p, "mode"):
        if p.get("mode") not in ("first", "best"):
            raise ValueError("pick who wins: the first or the best")
        out["mode"] = p.get("mode")
    if _given(p, "winners"):
        out["winners"] = _c2_int(p.get("winners"), 1, 10, "1 to 10 winners")
    if _given(p, "attempts"):
        out["attempts"] = _c2_int(p.get("attempts"), 0, 3, "attempts are all, 1 or 3")
        if out["attempts"] == 2:
            raise ValueError("attempts are all, 1 or 3")
    if _given(p, "start"):
        st = p.get("start")
        if isinstance(st, str) and _LOCAL_TS.match(st):
            out["start"] = st
        else:
            out["start"] = _c2_int(st, 1700000000, 9999999999, "pick a start time")
    if _given(p, "mins"):
        out["mins"] = _c2_int(p.get("mins"), 15, 7 * 1440, "pick how long it runs")
    if _given(p, "days"):
        out["days"] = _c2_int(p.get("days"), 1, 14, "pick how many days it runs")
    if _given(p, "scope"):
        if p.get("scope") not in _C2_SCOPES:
            raise ValueError("pick who can enter")
        out["scope"] = p.get("scope")
    if p.get("invite") is not None:
        inv = p.get("invite")
        if not isinstance(inv, list) or len(inv) > 5:
            raise ValueError("invite up to 5 drivers")
        if inv:
            out["invite"] = [_driver(n) for n in inv]
    if _given(p, "to"):
        out["to"] = _driver(p.get("to"))
    if _given(p, "kind"):
        if p.get("kind") not in _C2_KINDS:
            raise ValueError("pick what decides it")
        out["kind"] = p.get("kind")
    for k in ("stake", "prize"):
        if _given(p, k):
            out[k] = _c2_int(p.get(k), 0, _C2_MONEY_MAX, f"a {k} is a whole number of euros")
    if _given(p, "title"):
        out["title"] = _text(p.get("title"), 60, "a title is at most 60 characters", lines=1)
    if _given(p, "x") or _given(p, "z"):
        out["x"], out["z"] = _metres(p.get("x")), _metres(p.get("z"))
    if p.get("wps") is not None:
        w = p.get("wps")
        if not isinstance(w, list) or len(w) > 8:
            raise ValueError("a cruise has up to 8 waypoints")
        if w:
            out["wps"] = [_point(x) for x in w]
    if _given(p, "metric"):
        if p.get("metric") not in _C2_METRICS:
            raise ValueError("pick what to count")
        out["metric"] = p.get("metric")
    if _given(p, "per_head"):
        out["per_head"] = _c2_int(p.get("per_head"), 0, 100000, "per head is a whole number")
    if p.get("crews") is not None:
        c = p.get("crews")
        if not isinstance(c, list) or not all(isinstance(x, str) and _BET.match(x) for x in c):
            raise ValueError("pick up to 3 crews")
        c = list(dict.fromkeys(c))
        if len(c) > 3:
            raise ValueError("pick up to 3 crews")
        if c:
            out["crews"] = c
    if _given(p, "vs"):
        if not isinstance(p.get("vs"), str) or not _BET.match(p.get("vs")):
            raise ValueError("pick a crew")
        out["vs"] = p.get("vs")
    if _given(p, "n"):
        out["n"] = _c2_int(p.get("n"), 2, 4, "a roster is 2 to 4 drivers")
    if _given(p, "theme"):
        out["theme"] = _text(p.get("theme"), 80, "a theme is at most 80 characters", lines=1)
    if _given(p, "desc"):
        out["desc"] = _text(p.get("desc"), 200, "a description is at most 200 characters and 3 lines", lines=3)
    for k in ("with_me", "no_dnf"):                   # reserved 6.2.x keys: the shape passes, the engine answers
        if p.get(k) is not None:
            out[k] = _bool(p.get(k), "coming in a later update")
    if _given(p, "class"):
        if not isinstance(p.get("class"), str) or not _ID.match(p.get("class")):
            raise ValueError("coming in a later update")
        out["class"] = p.get("class")
    if _given(p, "fee"):
        out["fee"] = _c2_int(p.get("fee"), 0, 2000, "coming in a later update")
    return out


def _v_ch_prefs(p):
    out = {}
    for k in ("like", "hide"):
        if p.get(k) is not None:
            out[k] = _ids(p.get(k), _C2_CATS, 3, "pick up to 3 kinds of challenge")
    if p.get("len") is not None:
        if p.get("len") not in ("short", "any"):
            raise ValueError("pick short or any")
        out["len"] = p.get("len")
    if p.get("fav") is not None:
        f = p.get("fav")
        if not isinstance(f, list):
            raise ValueError("pick up to 3 routes")
        f = list(dict.fromkeys(_route(x) for x in f))
        if len(f) > 3:
            raise ValueError("pick up to 3 routes")
        out["fav"] = f
    for k in ("rivals", "public"):
        if p.get(k) is not None:
            out[k] = _bool(p.get(k), "pick yes or no")
    if p.get("invites") is not None:
        if p.get("invites") not in _C2_INVITES:
            raise ValueError("pick who may invite you")
        out["invites"] = p.get("invites")
    return out


def _v_ch_roster(p):
    names = p.get("names")
    if not isinstance(names, list) or not 1 <= len(names) <= 4:
        raise ValueError("pick 1 to 4 drivers")
    return {"ch": _ch(p.get("ch")), "names": [_driver(n) for n in names]}


_C2_VALIDATE = {"ch_create": _v_ch_create,
                "ch_cancel": lambda p: {"ch": _ch(p.get("ch"))}, "ch_enter": lambda p: {"ch": _ch(p.get("ch"))},
                "ch_leave": lambda p: {"ch": _ch(p.get("ch"))}, "ch_accept": lambda p: {"ch": _ch(p.get("ch"))},
                "ch_decline": lambda p: {"ch": _ch(p.get("ch"))},
                "ch_rsvp": lambda p: {"ch": _ch(p.get("ch")), "going": _bool(p.get("going"), "going or not going")},
                "ch_roster": _v_ch_roster,
                "ch_fund": lambda p: {"ch": _ch(p.get("ch")),
                                      "amount": _c2_int(p.get("amount"), 1, _C2_MONEY_MAX,
                                                        "an amount is a whole number of euros")},
                "ch_prefs": _v_ch_prefs}


def _ms_text(ms):
    ms = int(ms or 0)
    m, s = divmod(ms // 100, 600)
    return f"{m}:{s // 10:02d}.{s % 10}" if m else f"{s // 10}.{s % 10}"


def _route_text(key):
    """A readable route for a queue label: the aid part of KIND:aid ("adenau_bergab" -> "adenau bergab")."""
    aid = str(key or "").partition(":")[2]
    return " ".join(aid.replace("_", " ").replace("-", " ").split()) or str(key or "")


def _ch_line(p):
    fmt, route = p.get("fmt", ""), _route_text(p.get("route"))
    if fmt == "time":
        what = f"Beat {_ms_text(p.get('target'))} on {route}" if p.get("target") else f"Fastest on {route}"
    elif fmt == "route":
        what = f"Drive {route}"
    elif fmt == "count":
        what = f"Finish {route} {int(p.get('count') or 0)} times"
    elif fmt == "duel":
        what = f"Duel {p.get('to', '')} on {route}"
    else:
        what = f"{fmt.capitalize()} event" + (f": {p['title']}" if p.get("title") else "")
    if p.get("prize"):
        what += f" (€{int(p['prize']):,} prize)"
    elif p.get("stake"):
        what += f" (€{int(p['stake']):,} stake)"
    return what
# -- challenges 2.0 --


# -- progression 2.0 --
def _v_prog_show(p):
    sc = p.get("scenes")
    if not isinstance(sc, list) or not all(isinstance(x, str) and _SCENE.match(x) for x in sc):
        raise ValueError("pick up to 3 scenes")
    sc = list(dict.fromkeys(sc))
    if len(sc) > 3:
        raise ValueError("pick up to 3 scenes")
    out = {"scenes": sc}
    if p.get("clean_public") is not None:
        out["clean_public"] = _bool(p.get("clean_public"), "pick yes or no")
    cars = p.get("cars")                              # reserved (P2 10.6): checked, then left out of the entry
    if cars is not None and (not isinstance(cars, list) or len(cars) > 3
                             or not all(isinstance(c, str) and _ID.match(c) for c in cars)):
        raise ValueError("pick up to 3 cars")
    frame = p.get("frame")
    if frame is not None and frame != "" and (not isinstance(frame, str) or not _SCENE.match(frame)):
        raise ValueError("pick a frame")
    return out
# -- progression 2.0 --


def describe(action, payload):
    label = ACTIONS.get(action) or RP_ACTIONS.get(action) or RP_COND.get(action) or SYSTEM_ACTIONS.get(action, action)
    # -- ring --
    if action in ("ring_ticket", "ring_school", "rp_lap"):
        try:
            return _ring().describe(action, payload)
        except ValueError:                            # the module is gone again: the plain label
            return label
    # -- ring --
    if is_rp(action):                                 # 2026-12-19 roleplay kinds: names only, never a key
        if action == "rp_job":
            return f'{label}: {payload.get("job_id", "")}'
        if action == "rp_fine":
            return f'{label}: {payload.get("speed", 0):g} km/h where {payload.get("limit", 0)} is allowed'
        if action == "rp_cruise":                     # -- speed rules --
            return "Cruise on" if payload.get("on") else "Cruise off"
        if action == "rp_fuel":
            return f'{label}: {float(payload.get("litres") or 0):.1f} L'
        if action == "rp_cells":
            return f'{label}: {len(payload.get("cells") or [])} cells'
        if action == "rp_cars":
            return f'{label}: {", ".join(payload.get("cars") or [])}'[:120]
        if action == "rp_group":                       # -- group jobs --
            return f'{label}: {payload.get("job_id", "")}'
        if action == "rp_bust":
            return f'{label}: {payload.get("target", "")}'
        # -- condition --
        if action == "rp_hit":
            return f'{label}: {len(payload.get("hits") or [])}'
        # -- condition --
        if action == "rp_tp":
            n = len(payload.get("tps") or [])
            return f'{label}: {n} teleport{"" if n == 1 else "s"}'
        # -- cars --
        if action == "rp_car_use":                    # CARS 3.2: "Car seen: <car> (<min> min)" + " +N more"
            ps = payload.get("pieces") or [{}]
            first = ps[0] if isinstance(ps[0], dict) else {}
            mins = max(0, int(first.get("to") or 0) - int(first.get("from") or 0)) // 60
            more = f" +{len(ps) - 1} more" if len(ps) > 1 else ""
            return f'Car seen: {first.get("car", "")} ({mins} min){more}'[:120]
        # -- cars --
        # -- challenges 2.0 --
        if action == "ch_att":
            return f'{label}: {int(payload.get("mins") or 0)} min'
        # -- challenges 2.0 --
        # -- progression 2.0 --
        if action == "rp_drift":                      # P2 10.6: "Drift runs: 6 signed"
            return f'{label}: {len(payload.get("runs") or [])} signed'
        # -- progression 2.0 --
        # -- police2 --
        if action == "rp_plate":
            return f'{label}: {payload.get("target", "")}'
        # -- police2 --
        # -- police stops --
        if action == "rp_stop":
            who = f' {payload["target"]},' if payload.get("target") else ""
            return f'{label}:{who} {_STOP_ACTS.get(payload.get("act"), "")}'
        # -- police stops --
        # -- social --
        if action == "soc_help":
            return f'{label}: {payload.get("target", "")}'
        # -- social --
        return label
    if action in ("buy_car", "starter_car", "sell_car"):
        return f'{label}: {payload.get("car", "")}'
    if action == "plate":
        return f'{label}: {payload.get("text", "")}'
    if action in ("buy_title", "set_title"):
        return f'{label}: {payload.get("title") or "none"}'
    if action == "bet_offer":
        return f'{label}: {int(payload.get("stake") or 0):,} vs {payload.get("to", "")}'
    if action == "back":
        return f'{label}: {int(payload.get("stake") or 0):,} on {payload.get("to", "")}'
    if action in ("sponsor_sign", "sponsor_quit"):
        return f'{label}: {payload.get("sponsor", "")}'
    if action == "club_enter":
        return f'{label}: {payload.get("level", "")}'
    if action == "crew_create":
        return f'{label}: {payload.get("name", "")}' + (f' [{payload.get("tag")}]' if payload.get("tag") else "")
    if action == "crew_rules":
        return f'{label}: {payload.get("mode", "")}' + (f', {len(payload.get("reqs") or [])} requirement(s)'
                                                         if payload.get("mode") == "test" else "")
    if action in ("crew_invite", "crew_kick"):
        return f'{label}: {payload.get("to", "")}'
    # -- cars --
    if action == "rent_car":                          # CARS 3.2
        return f'Rent the {payload.get("car", "")} for today'
    # -- cars --
    # -- crews 2.0 --
    if action == "crew_look":
        return f'{label}: {payload.get("shape", "")}, {payload.get("glyph", "")}'
    if action == "crew_text":
        return f'{label}: {payload.get("field", "")}'
    if action == "crew_rename":
        return f'{label}: {payload.get("name", "")}' + (f' [{payload.get("tag")}]' if payload.get("tag") else "")
    if action == "crew_role":
        return f'{label}: {payload.get("to", "")} to {payload.get("role", "")}'
    if action == "crew_lead":
        return f'{label}: {payload.get("to", "")}'
    if action == "crew_review":
        return f'{label}: {payload.get("to", "")} ({"yes" if payload.get("ok") else "no"})'
    if action == "crew_report":
        return f'{label}: {payload.get("why", "")}'
    # -- crews 2.0 --
    # -- challenges 2.0 --
    if action == "ch_create":                         # "Make a challenge: Beat 4:12.3 on adenau bergab (€1,000 prize)"
        return f"{label}: {_ch_line(payload)}"[:160]
    if action == "ch_rsvp":
        return f'{label}: {"going" if payload.get("going") else "not going"}'
    if action == "ch_roster":
        return f'{label}: {", ".join(payload.get("names") or [])}'[:120]
    if action == "ch_fund":
        return f'{label}: €{int(payload.get("amount") or 0):,}'
    # -- challenges 2.0 --
    # -- progression 2.0 --
    if action == "prog_show":                         # P2 10.6: "Card: time attack, jobs, clean"
        names = [_SCENE_NAMES.get(x, x) for x in payload.get("scenes") or []]
        return "Card: " + (", ".join(names) or "nothing")
    # -- progression 2.0 --
    # -- showcase --
    if action == "page_set":
        return f'{label}: {"on" if payload.get("on") else "off"}'
    # -- showcase --
    # -- police2 --
    if action == "fake_plate":
        return f'{label}: {"fit to" if payload.get("on") else "remove from"} the {payload.get("car", "")}'
    if action == "impound_release":
        return f'{label}: {payload.get("car", "")}'
    # -- police2 --
    # -- condition --
    if action in ("car_repair", "car_insure"):
        return f'{label}: {payload.get("car", "")}'
    # -- condition --
    # -- social --
    if action == "soc_send":
        return f'{label}: €{int(payload.get("amount") or 0):,} to {payload.get("to", "")}'
    # -- social --
    return label


def apply_once(ec, sid, op, payload, names=None, server="", ref=None, now=None, hidden=None, log=None, export=True):
    """Apply one own-page action to the live career (`ec` = the evo_career module) -> message, or ValueError.
    Used by the home website and by deploy/evo-relay.py (2026-12-16) instead of ec.apply_action:
      * ref ("box|<id>|<at>"): the box queue item. One that is already in the ledger is not applied again; its
        stored message comes back (web-security-2: a verdict lost on the way must not lead to a second charge).
      * 2026-12-20 (6.1 r3, D8d) payload["cid"] (roleplay kinds; the app's id of one action, which the website puts
        into the params): an entry of the same driver and kind with that cid already in the ledger answers with its
        stored message and nothing is applied, on the box path (a new queue item after the old one was trimmed) and
        at home (after a restart) alike. The cid and the message go into the entry.
      * website rules on top of ec.check_action (web-security-5, -7, correctness-12): no no-op title change, at
        most BET_OFFERS_PER_DAY bet offers a day, a bet target is found by name_key() and is never `hidden`.
      * once the ledger line is written (flushed to disk when the engine can) the action counts: an export error
        after it is logged and marked with the engine's own "export failed" file (ec._dirty_path, the next update
        exports again), never reported as a failure.
      * 2026-12-20 (6.2): the name lookup also runs for ch_create's `to` and each `invite` name (C2 10.6); a hidden
        name is "no career under that name". export=False (the relay's batch, 2.9): append, write the engine's
        .dirty mark and skip the export (the caller runs one recompute for the batch). The engine's
        RuntimeError("career paused: ...") passes through unchanged (K47): the caller decides."""
    need = ("locked", "all_entries", "config", "compute", "check_action", "append_jsonl", "recompute", "LEDGER")
    app = str(sid or "").startswith(APP_PREFIX)       # 2026-12-16 (app v5): "pk:<key>" from the drift app
    if not all(hasattr(ec, a) for a in need):         # an engine without the parts (older build, test double)
        if app:
            raise ValueError("the career server cannot take actions from the app yet")
        return ec.apply_action(sid, op, payload, names=names, server=server)
    ref = str(ref) if ref and REF_RE.match(str(ref)) else None
    payload = dict(payload) if isinstance(payload, dict) else {}
    cid = _rp_cid(op, payload.pop("cid", None))       # 2026-12-20 (6.1 r3, D8d): kept for roleplay kinds only
    if cid:
        payload["cid"] = cid                          # a 6.1 engine copies it into the entry itself (6.0: see below)
    with ec.locked():
        # -- engine500 -- a round of the relay: the last result again for the next website item (evo_batch.py)
        batch = evo_batch if evo_batch and not export and evo_batch.serves(ec) else None
        before = batch.marks(ec) if batch else None
        entries = batch.entries(ec, names, now) if batch else None
        result = batch.result(owner_of(sid), op) if entries is not None else None
        entries = entries if result is not None else ec.all_entries()
        if ref:
            for e in entries:
                if e.get("ref") == ref:
                    return str(e.get("msg") or "done")
        if cid:                                       # 6.1 r3 (D8d): the same action sent again (an answer lost on
            mine = owner_of(sid)                      # the way, the website restarted, the box queue let it go):
            key = getattr(ec, "private_key", private_key)     # its first answer, nothing applied. Read from the
            for e in entries:                         # ledger, so it holds across restarts; same driver, same kind
                if e.get("cid") == cid and e.get("type") == op and mine and key(e.get("sid")) == mine:
                    return str(e.get("msg") or "done")
        c = ec.config()
        if result is None:
            result = ec.compute(entries, c, names, now)
            if batch:
                batch.keep(ec, op, entries, result, names, now, before)
        if app:
            sid = sid_of_key(ec, result, owner_of(sid))
        me = result["people"].get(sid)
        if me and op == "set_title" and str(payload.get("title") or "") == str(me.get("title") or ""):
            raise ValueError("that title is already shown" if payload.get("title") else "no title is shown already")
        if op == "bet_offer":
            day = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
            if sum(1 for e in entries if e.get("type") == "bet_offer" and e.get("sid") == sid
                   and str(e.get("ts") or "")[:10] == day) >= BET_OFFERS_PER_DAY:
                raise ValueError(f"that is {BET_OFFERS_PER_DAY} bet offers today: try again tomorrow")
        if op in ("bet_offer", "crew_invite", "back", "soc_send"):   # crews / backs 2026-12-17: found like a bet target
            payload["to"] = _find_name(result, payload.get("to"), hidden)
        # -- challenges 2.0 --
        if op == "ch_create":                         # C2 10.6: the duel target and each invite, like a bet target
            if payload.get("to"):
                payload["to"] = _find_name(result, payload.get("to"), hidden)
            if payload.get("invite"):
                payload["invite"] = [_find_name(result, n, hidden) for n in payload["invite"]]
        # -- challenges 2.0 --
        # -- speed rules -- when the box queued it, not when home got to it (validate() never lets the app send "at")
        if op in ("rp_cruise", "rp_course"):
            payload.pop("at", None)
            q = (ref or "").split("|")
            if len(q) == 3 and q[0] == "box" and q[2].isdigit():
                payload["at"] = int(q[2])
        # -- speed rules --
        entry, msg = ec.check_action(result, c, sid, op, payload, now)
        if ref:
            entry["ref"], entry["msg"] = ref, str(msg)[:300]
        if cid:                                       # 6.1 r3 (D8d): what a re-sent one is answered with (a 6.0
            entry["cid"], entry["msg"] = cid, str(msg)[:300]      # engine does not copy the cid: set here)
        if app:
            entry["via"] = "site" if op in SYSTEM_ACTIONS else "app"     # audit only: the fold reads no such key
        try:
            sync = "sync" in inspect.signature(ec.append_jsonl).parameters
        except (TypeError, ValueError):
            sync = False
        ec.append_jsonl(ec.LEDGER, [entry], **({"sync": True} if sync else {}))
        seen = getattr(ec, "_SEEN", None)
        if seen is not None:
            seen.add(entry["sig"])
        if batch:
            batch.added(ec, owner_of(sid), op, entry)
        if not export and _mark_dirty(ec):            # 6.2 (2.9): the batch's one recompute exports it
            return msg
        try:
            ec.recompute(names, server, now)
        except Exception as e:                        # noqa: BLE001 - applied already: never report it as failed
            if log:
                log(f"{op} applied, export failed (re-exported next round): {e!r}")
            dirty = getattr(ec, "_dirty_path", None)
            if dirty:
                try:
                    with open(dirty(), "w", encoding="utf-8") as f:
                        f.write(time.strftime("%Y-%m-%dT%H:%M:%S"))
                except OSError:
                    pass
        return msg


def _find_name(result, name, hidden):
    """A driver name found like a bet target (2026-12-16, correctness-12): by name_key among the careers with a name;
    hidden -> "no career under that name"; two careers -> refused; one -> its exact spelling; none -> unchanged (the
    engine's own lookup answers)."""
    want = name_key(name)
    hits = {s: p["driver"] for s, p in result["people"].items() if p.get("name_ts") and name_key(p.get("driver")) == want}
    if not want or (hidden and (hidden(name) or any(hidden(n) for n in hits.values()))):
        raise ValueError("no career under that name")
    if len(hits) > 1:
        raise ValueError("more than one driver uses that name")
    return next(iter(hits.values())) if hits else name


def _mark_dirty(ec):
    """Write the engine's "export failed" mark (ec._dirty_path) -> True, or False (no such engine, or the write
    failed: the caller then exports itself)."""
    dirty = getattr(ec, "_dirty_path", None)
    if not dirty:
        return False
    try:
        with open(dirty(), "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%dT%H:%M:%S"))
        return True
    except OSError:
        return False


def sid_of_key(ec, result, pk):
    """The Steam ID of the one career whose private key is pk (app actions, 2026-12-16), else ValueError. Runs under
    the career lock, on the same compute the action is checked against."""
    key = getattr(ec, "private_key", private_key)
    hits = [s for s, p in result["people"].items() if pk and isinstance(p, dict) and p.get("name_ts") and key(s) == pk]
    if len(hits) != 1:
        raise ValueError(NO_CAREER)
    return hits[0]


_QUEUE_CLASS = {}


def _day_times(data, owner, b, now):
    """2026-12-21 (500 players, open issue 15): the submit times of one driver's last 24 h in one bucket, kept in the
    queue file apart from the items: the items are trimmed, so counting them let a busy server forget a day limit."""
    days = data.get("days")
    rows = days.get(owner) if isinstance(days, dict) else None
    rows = rows.get(b) if isinstance(rows, dict) else None
    return [t for t in (rows if isinstance(rows, list) else [])
            if isinstance(t, (int, float)) and not isinstance(t, bool) and now - t < 86400]


def _day_count(data, mine, owner, b, now):
    """The higher of the kept times and the items still there (items from before the times were kept)."""
    return max(len(_day_times(data, owner, b, now)),
               sum(1 for i in mine if now - float(i.get("at") or 0) < 86400))


def _day_note(data, owner, b, now):
    """Keep this submit. Every driver's times older than a day go at most every ten minutes (relay500: 500 drivers x 150
    times were filtered at each submit)."""
    old = data.get("days") if isinstance(data.get("days"), dict) else None
    at = data.get("days_at")
    if old is None or not isinstance(at, (int, float)) or not 0 <= now - at < 600:
        days = {}
        for o, rows in (old or {}).items():
            kept = {k: _day_times(data, o, k, now) for k in rows} if isinstance(rows, dict) else {}
            kept = {k: v for k, v in kept.items() if v}
            if kept:
                days[o] = kept
        data["days"], data["days_at"] = days, int(now)
    rows = data["days"].get(owner)
    mine = {k: _day_times(data, owner, k, now) for k in rows} if isinstance(rows, dict) else {}
    mine.setdefault(b, []).append(int(now))
    data["days"][owner] = mine


def _queue_class():
    """sdc_actions.Queue with one owner per driver (2026-12-16, app v5): items of the /evo/me page (Steam ID) and of
    the drift app ("pk:<key>") of one driver count together for one open action at a time and MAX_PER_DAY a day.
    With only Steam IDs in the file it answers exactly as sdc_actions.Queue does."""
    if "cls" in _QUEUE_CLASS:
        return _QUEUE_CLASS["cls"]
    import sdc_actions

    class EvoQueue(sdc_actions.Queue):
        def submit(self, steam, action, params, now=None, cid=None):
            """-> public item, or ValueError. cid (the app's 16 hex id of one action): a retry of an action that
            reached the queue gets that item back instead of a second one."""
            who = str(steam or "")
            owner = owner_of(who)
            if not owner:
                raise ValueError("not signed in")
            cid = str(cid or "")
            if cid and not _CID.match(cid):
                raise ValueError("bad request id")
            op, payload = self.validate(action, params)
            now = now or time.time()
            rp = is_rp(action)                    # 2026-12-19: roleplay kinds have their own limits
            with self.lock:
                data = self._load()
                mine = [i for i in data["items"] if owner_of(i.get("steam")) == owner]
                if cid:
                    for i in mine:
                        if i.get("cid") == cid:
                            return sdc_actions._public(i)
                b = bucket(action)                    # 6.2 (K27): one count per bucket (main, light, rp)
                mine = [i for i in mine if not i.get("sys") and bucket(i.get("action")) == b]
                if rp:
                    if sum(1 for i in mine if sdc_actions._open(i, now)) >= RP_OPEN_MAX:
                        raise ValueError("wait for your last roleplay actions to finish")
                    if sum(1 for i in mine if now - float(i.get("at") or 0) < 86400) >= RP_PER_DAY:
                        raise ValueError("daily roleplay limit reached")
                elif b == "light":
                    opn, day = BUCKETS["light"]
                    if sum(1 for i in mine if sdc_actions._open(i, now)) >= opn:
                        raise ValueError("one at a time: wait for the last one to finish")
                    if sum(1 for i in mine if now - float(i.get("at") or 0) < 86400) >= day:
                        raise ValueError("daily limit reached for check-ins and challenge picks")
                elif sum(1 for i in mine if sdc_actions._open(i, now)) >= sdc_actions.MAX_OPEN_PER_PLAYER:
                    raise ValueError("one action at a time: wait for the previous one to finish")
                elif sum(1 for i in mine if now - float(i.get("at") or 0) < 86400) >= sdc_actions.MAX_PER_DAY:
                    raise ValueError("daily action limit reached")
                item = {"id": int(data["next_id"]), "steam": who, "action": action, "op": op, "payload": payload,
                        "label": self.describe(action, payload), "status": "queued", "result": "", "at": int(now),
                        "done_at": None}
                if cid:
                    item["cid"] = cid
                data["next_id"] = item["id"] + 1
                data["items"].append(item)
                self._save(data)
                return sdc_actions._public(item)

        def mine_owner(self, owner, limit=10):
            """A driver's newest items from the page and the app (public form: no Steam ID, no key), newest first.
            The website's own items (map cells, cars) are not listed; a police bust is (the officer asked for it),
            and so is a plate check (6.2, LISTED_SYSTEM)."""
            with self.lock:
                items = [i for i in self._load()["items"] if owner and owner_of(i.get("steam")) == owner
                         and (not i.get("sys") or i.get("action") in LISTED_SYSTEM)]
            return [sdc_actions._public(i) for i in items[-limit:]][::-1]

        def submit_system(self, who, action, params, now=None):
            """2026-12-19 (roleplay): an item the website makes itself (SYSTEM_ACTIONS) for the driver "pk:<key>".
            No per-driver limits (it is no driver's click), marked "sys"; the relay applies it like any other."""
            who = str(who or "")
            if not who.startswith(APP_PREFIX) or not owner_of(who):
                raise ValueError("bad key")
            if action not in SYSTEM_ACTIONS:
                raise ValueError("unknown action")
            op, payload = validate(action, params)
            now = now or time.time()
            with self.lock:
                data = self._load()
                item = {"id": int(data["next_id"]), "steam": who, "action": action, "op": op, "payload": payload,
                        "label": describe(action, payload), "status": "queued", "result": "", "at": int(now),
                        "done_at": None, "sys": True}
                data["next_id"] = item["id"] + 1
                data["items"].append(item)
                self._save(data)
                return sdc_actions._public(item)

        def _save(self, data):
            """sdc_actions.Queue._save, but roleplay items are trimmed apart (2026-12-19): the career's own items
            keep their last sdc_actions.KEEP (the daily cap counts them) whatever the position feed adds. Without
            a roleplay item in the file this is the old _save exactly."""
            items = data.get("items") or []
            if not any(is_rp(i.get("action")) for i in items):
                return super()._save(data)
            other = [i for i in items if not is_rp(i.get("action"))][-sdc_actions.KEEP:]
            rp = [i for i in items if is_rp(i.get("action"))]
            keep = {id(i) for i in other} | {id(i) for i in rp[-RP_KEEP:]} | \
                   {id(i) for i in rp if i.get("status") in ("queued", "sent")}
            data["items"] = [i for i in items if id(i) in keep]
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, self.path)

    _QUEUE_CLASS["cls"] = EvoQueue
    return EvoQueue


def queue(path):
    """The box queue. 2026-12-19: validate_user, so no page or app can post one of the website's own kinds."""
    # -- relay500 --
    try:                                              # 2026-12-21: the same queue for 500 drivers (EVO_BULK=0: without)
        import evo_bulk
        import sdc_actions
        if os.environ.get("EVO_BULK", "1").strip() != "0":
            here = types.SimpleNamespace(**{k: v for k, v in globals().items() if not k.startswith("__")})
            return evo_bulk.queue_class(_queue_class(), here, sdc_actions)(path, validate_fn=validate_user,
                                                                          describe_fn=describe)
    except Exception:                                 # noqa: BLE001 - evo_bulk.py not next to it (yet), or half copied
        pass
    # -- relay500 --
    return _queue_class()(path, validate_fn=validate_user, describe_fn=describe)


def me_view(private_doc, steam_id):
    """What /api/evo-me hands the signed-in driver: their own entry, the shop and the bet-target names."""
    return me_view_pk(private_doc, private_key(steam_id))


def me_view_pk(private_doc, pk):
    """me_view by private key (2026-12-16, part 4): the drift app's signed-in menu only knows the key its drag token
    stands for, never the Steam ID."""
    doc = private_doc if isinstance(private_doc, dict) else {}
    players = doc.get("players") if isinstance(doc.get("players"), dict) else {}
    me = players.get(str(pk or ""))
    names = [n for n in (doc.get("drivers") or []) if isinstance(n, str)][:300]
    return {"known": isinstance(me, dict), "me": me if isinstance(me, dict) else None,
            "shop": doc.get("shop") if isinstance(doc.get("shop"), dict) else None,
            "drivers": names, "updated": str(doc.get("updated") or "")}
