"""evo_rp_app.py - EVO Roleplay 6.0 inside the ChilledDVS drift & career app (2026-12-20, DESIGN.md section 6).

ON for everyone from 6.0 (2026-12-20, zero config); F7 > Settings > Turn roleplay off (or "roleplay_off": true) and
evo_drift.py never imports this module: the app is then exactly 5.2.
On, run_live gets one more part (RPMode, ticked every loop and wrapped like drag / career / menu):

  * telemetry at 10 Hz from the shared-memory views the app already has open (DESIGN.md section 1): position = the
    mean of the 4 tyre contact points (physics @420/432/444/456), travel direction (velocity when moving, else the
    physics heading + pi/2), fuel (physics @12, graphics @196 litres + @200 fraction), car name (graphics @3086);
  * the Eifel world (evo_world): eifel_world.json next to the app (shipped in the zip), else a cached copy of the
    website's /evo/world.json, else that download once (background thread, no token sent);
  * RPNet: POST /api/evo-app/pos every 2 s while moving, every 10 s parked, and police busts (POST /api/evo-app/police),
    with the drag token in the X-EVO-Token header only (MenuNet's own _post: https only, never in a URL or a body);
  * money actions (rp_job, rp_fine, rp_fuel, rp_course) go through the F7 menu's MenuNet.act: the same token,
    the same pending list, the same done / failed toasts as a car purchase. The career decides every amount;
  * the rules of evo_rp: jobs (JobRun), speed cameras (CameraWatch), the GAME's own tank (FuelWatch: a refill seen in
    the game's fuel is charged by the career, rp_fuel; no virtual tank, no tow, the owner 2026-12-20), licence points,
    police duty, map driven (CellTracker). Rules come from the website when it sends them, else evo_rp's numbers;
  * the HUD: an always-on-top overlay with a minimap (roads, route, fuel stations, cameras, other drivers), the speed
    limit of the road, the next instruction, the job panel, a fuel gauge, licence points and wanted stars. Click-through
    while locked, movable when unlocked (F7 > Driver > Settings);
  * 6.1 (2026-12-20): the HUD sits in a screen corner and never in the centre 50 % of the screen width
    (the app's own HUD bar lives there; RPMode.hud_rect() tells the app where the overlay is), minimap S / M / L, a 3D
    view (Ctrl + the menu key switches 2D / 3D), ~13 frames a second while driving (road layer cached, only the car
    marker moves between rebuilds), the taxi / delivery stop in plain words with pickup and drop markers, only the
    watched speed cameras near you or on your route, and every place list offers driven roads only;
  * 6.1 (2026-12-20, review ZC-01): roleplay only runs while the game is on the Eifel free roam (the static page:
    track "Eifel", online). Anywhere else (another track, a single-player session) it pauses: no fuel, fines, map
    squares, job or course progress and no position posts; the HUD says "Roleplay paused". A page the app cannot
    read never pauses anything (the career checks the Nords server log by itself);
  * 6.1 r3 (2026-12-20): rp_settings.json, rp_state.json and rp_world_cache.json.gz live in the app's own folder
    (host.APP_HOME; 6.0's files next to the app are read while those are missing, a failed save is said); texts of
    the game pages read like the app's driver name (UTF-8, then ANSI); only a plausible static page of format "1.0"
    counts, and a page that turns unreadable keeps its last place for 45 s; the website's "update the app" and
    "cells_refused" (contract B / D) are followed;
  * offline voice: Windows SAPI through one hidden PowerShell System.Speech child fed through stdin (no new package;
    nothing is started while the voice is off);
  * F7: Jobs + GPS under Drive; Driver (Fuel, Licence, Map driven, Settings); Police; drawn with the menu's own helpers;
  * --rp-demo (run_demo): all of it on a fake drive, no game, no network;
  * 6.2 (2026-12-20, release62/INTEGRATION_62.md 5.3 B8): the position answer's car link, realism bonus and live event
    (me.car, me.real, me.ch_live) give RPMode.car_pill() / live_pill() for the app's HUD bar, and 6.2 toasts go to
    the app's one queue (RPMode.app.toast); F7 > Settings "Share my drive" off = nothing is posted but the event-only
    mode near an event you joined, "Realism rules" off = only the position feed, map squares and the car name (the
    posts say rules: false); jobs and police duty lock only on the career's own licence answer (never this app's
    estimate); the minimap draws joined events, challenge flags and crewmate rings (K26); police2: the warning and
    unread-plate toasts, "Check plate" on the Police page, the plate card on Licence and the plate-check results.

Every call from run_live is wrapped: a roleplay error is a status line, never a stopped drift scorer.
Map data (c) OpenStreetMap contributors, ODbL. Stdlib + Tk only (the app is a PyInstaller exe).
"""
import base64
import calendar
import collections
import hashlib
import json
import math
import os
import queue
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

import evo_where
import evo_nav                       # -- nav --
import evo_rp as R
import evo_stars_app      # -- stars --
import evo_traps          # -- speed traps --
import evo_speedrules as SR              # -- speed rules -- 2026-12-21: cruise and the road signs
import evo_groups_app as EG          # -- group jobs --
try:
    from evo_i18n import tr as _tr   # 6.3 (21/12): English / Español at draw time
except Exception:                    # pragma: no cover
    def _tr(s):
        return s


# -- social --
try:
    import evo_social_app as SA      # messages, roadside help, best car votes, sending money
except Exception:                    # pragma: no cover - the app works without it
    SA = None
# -- social --


def _lang():
    try:
        import evo_i18n
        return evo_i18n.LANG
    except Exception:
        return "en"
import evo_world as W
# -- condition --
import evo_condition as CD
try:
    import evo_i18n as _i18n
    if callable(getattr(_i18n, "add", None)):
        _i18n.add(CD.ES)
except Exception:                    # pragma: no cover
    pass
# -- condition --
# -- police stops --
try:
    import evo_stops_app as _STOPS
except Exception:                    # an app without it: everything as before
    _STOPS = None
# -- police stops --
try:
    import evo_voice                 # -- voice -- the spoken queue + voice control
except Exception:                    # pragma: no cover
    evo_voice = None
# -- passengers --
try:
    import evo_passengers as _PAX
except Exception:                    # an app without it: the 6.3 taxi
    _PAX = None
# -- passengers --
# -- newjobs --
import evo_newjobs as NJ             # the special jobs (tow truck, parcel, VIP, lesson, treasure hunt)
try:
    import evo_i18n as _i18n
    getattr(_i18n, "add", lambda table: 0)(NJ.ES)
except Exception:                    # pragma: no cover - no languages: the texts stay English
    pass
# -- newjobs --
# -- missions --
import evo_missions as MS
try:
    import evo_i18n as _i18n_ms
    MS.register_es(_i18n_ms)
except Exception:                              # the app runs without evo_i18n
    pass
# -- missions --
# -- map editor --
try:
    import evo_mapedit as ME         # 2026-12-22: the owner's map edits on top of the map file
    import evo_i18n as _i18n
    getattr(_i18n, "add", lambda t: None)(ME.ES)
except Exception:                    # an app without it: the plain map
    ME = globals().get("ME")
# -- map editor --
# -- property --
try:
    import evo_property
    import evo_i18n as _i18n_pr
    if callable(getattr(_i18n_pr, "add", None)):
        _i18n_pr.add(evo_property.ES)
except Exception:                      # pragma: no cover - no Spanish then, never a broken app
    pass
# -- property --

RP_VERSION = "7.4"
ATTRIBUTION = "Map data \u00a9 OpenStreetMap contributors (ODbL)"

# ---- shared memory (DESIGN.md section 1, verified 19/12 on EVO 0.10.2, Eifel free roam)
P_FUEL, P_SPEED, P_VEL, P_HEADING = 12, 28, 32, 208
P_CONTACTS = (420, 432, 444, 456)          # float[3] each: the 4 tyre contact points (x, y = height, z) in metres
P_SIZE = 468
G_FUEL_L, G_FUEL_FRAC, G_DRIVER, G_CAR, G_POS = 196, 200, 3020, 3086, 3124
G_SIZE = 3136
G_TEXT_N = 33                              # 6.1 r3: driver first / last name and car model are char[33] each (the
#                                            car's 33 bytes are followed by the pit bools @3119, not more name)
MOVING_KMH = 5.0                           # above this the velocity gives the travel direction
LIVE_S = 30.0                              # the game counts as live while the physics packet id moved this recently
# ---- 2026-12-20 (6.1, ZC-01): the STATIC page says where the game is. Verified 19/12 on EVO 0.10.2 at the ChilledDVS
#      Eifel free roam (the probe's static record, DESIGN.md section 1): page format "1.0" @0, game "0.10.2" @15,
#      session "Free Roam" @36, is_online @86 = 1, track "Eifel" @136, layout "Freeroam" @169 (char[33], UTF-8).
STATIC_SHM_NAMES = ["acevo_pmf_static", "Local\\acevo_pmf_static"]   # EVO's only (AC1's acpmf_static is UTF-16)
S_FORMAT, S_GAME, S_SESSION, S_ONLINE, S_TRACK, S_LAYOUT = 0, 15, 36, 86, 136, 169
S_SIZE = 208
# 2026-12-20 (6.1 r3, review): only the page format the offsets were verified with ("1.0"; 6.1 r2 took any "1.x"), and
# the page must look like one: session type int32 @32 in -1..3 (the probe: 3), is_online @86 0 or 1, every text field
# plain UTF-8 text, a track name, track length float @204 finite and 0 <= m < 1e6. The probe's Eifel free roam page
# says 0.0 there, so "> 0" would make the real page unknown: 0 is taken. Any doubt = unknown (never blocks).
S_TYPE, S_LENGTH = 32, 204
S_FORMATS = ("1.0",)
S_TYPES = (-1, 0, 1, 2, 3)                 # ACEVO_SESSION_TYPE: unknown, time attack, race, hot stint, cruise
S_LENGTH_MAX = 1e6
STATIC_OPEN_S = 5.0                        # the page is looked for again this often while the game has none
STATIC_STICKY_S = 45.0                     # 6.1 r3: a page that reads unknown keeps the last place read this long
AWAY_TEXT = "Roleplay paused: not on the ChilledDVS Eifel free roam"
JOB_PAUSED_TEXT = "paused \u00b7 its clock keeps running"     # 6.1 r3: the job panel's countdown row while away
# 2026-12-20 (6.1 r3, contract D): the website's pos answer says "update the app" (a post with a job but no job id):
# its words once a session as a toast, this short line in the HUD / menu status line while its answers say so
UPDATE_LINE = "Update the app: jobs cannot be paid (chilleddvs.com/evo/guide)"
# 2026-12-20 (6.1 r3, ZC-06): a file in the app's own folder that could not be written (said, never silent)
SETTING_SAVE_FAILED = "Could not save the setting: it is back to before at the next start"
STATE_SAVE_FAILED = "Could not save the roleplay progress on this PC (rp_state.json): it may be lost at the next start"
MAP_NOT_SAVED = "the downloaded map could not be saved on this PC: it is downloaded again at the next start"
# ---- 2026-12-20 (6.2): the car link, the realism bonus, live events and police2 (release62/INTEGRATION_62.md 4.1-4.6)
CAR_STATES = ("own", "starter", "rented", "borrowed", "unknown")
PILL_NAME_MAX = 24                         # plan 4.2: the car name cut to 24 characters plus "\u2026"
PILL_FRESH_S = 90.0                        # the car / live pills show only while the position answers are this fresh
CH_ID_RE = re.compile(r"^(em_)?[0-9a-f]{10}$")
CH_FMTS = ("meet", "drift", "cruise", "race", "record", "goal", "counter", "vs", "time", "count", "duel", "bounty")
CH_TAG_RE = re.compile(r"^[A-Za-z0-9]{1,5}$")
EVENT_NEAR_M = 1000.0                      # crews2 E8: event-only posts within 1 km of a joined event's place ...
EVENT_EARLY_S = 900.0                      # ... from 15 minutes before its start to its end (K10)
EVENT_SHOW_EARLY_S = 3600.0                # crews2 E8: an event marker on the minimap from 60 minutes before the start
EVENT_MARKS, CH_FLAGS = 2, 3               # K26: at most 2 event markers, then 3 challenge flags, then crewmate rings
PLATE_ROW_S = 900.0                        # police2: a plate check is told once while it is at most 15 minutes old
PILL_TEXTS = {                             # P2 5.7 / CARS 4.1 (the website serves its own copy in shop.texts)
    "pill_own": "YOUR CAR \u00b7 {name} \u00b7 REALISM +{total} %",
    "pill_rented": "RENTED \u00b7 {name} \u00b7 REALISM +{total} %",
    "pill_own_full": "YOUR CAR \u00b7 {name} \u00b7 REALISM COMPLETE",
    "pill_rented_full": "RENTED \u00b7 {name} \u00b7 REALISM COMPLETE",
    "pill_borrowed": "BORROWED \u00b7 standard pay \u00b7 rent it for \u20ac{rent} today",
    "pill_borrowed_starter": "BORROWED \u00b7 standard pay \u00b7 free starter: F7",
    "pill_unknown": "CAR NOT RECOGNISED \u00b7 standard pay",
    "pill_own_off": "YOUR CAR \u00b7 {name} \u00b7 realism rules off",
    "pill_rented_off": "RENTED \u00b7 {name} \u00b7 realism rules off",
    "pill_borrowed_off": "BORROWED \u00b7 {name} \u00b7 realism rules off",
    "pill_own_plain": "YOUR CAR \u00b7 {name} \u00b7 +{pct} %",
    "pill_own_nopct": "YOUR CAR \u00b7 {name} \u00b7 realism bonus",
    "pill_rented_plain": "RENTED \u00b7 {name} \u00b7 +{pct} % until midnight",
}
RULES_OFF_TEXT = ("Realism rules off: no cameras or fuel, no jobs or police duty, and no realism bonus. Scenes, events "
                  "and the car link still count.")
SHARE_OFF_TEXT = ("Share my drive is off: no jobs, fuel, licence, police or map driven (only your position near an event "
                  "you joined, while that setting is on). Switch it on in F7 > Settings.")
WARN_TOAST = "WARNING \u00b7 {speed} in a {limit} \u00b7 first flash: no fine this time"           # police2 4.6
PLATE_VOID_TOAST = "PLATE NOT READ \u00b7 {speed} in a {limit} \u00b7 no fine"
EVENT_VOID_TOAST = "Fine paid back: you were in an event (roads closed)"
PLATE_HINT = ("Stop next to a driver to check their plate. A fake plate: their car goes to the impound and you get the "
              "bust share.")
PLATE_TARGET_CAUGHT = "Plate check: fake plate on the {car}. Car impounded{fine}."
PLATE_GET_BACK = " Get it back in F7 > Garage{fee}. An impounded car does not count for sponsor deals."
PLATE_OFFICER_CAUGHT = "Plate check: {driver}'s plate was fake. Car impounded.{share}"
PLATE_TARGET_CLEAN = "The police checked your plate: all fine."
PLATE_OFFICER_CLEAN = "Plate check: {driver}'s plate is real."
ZERO_POINTS_TEXT = "Licence at 0 points: standard pay, no licence part."

# ---- timing
SAMPLE_S = 0.1                             # telemetry 10 Hz
POS_MOVING_S, POS_PARKED_S = 2.0, 10.0     # position posts
POS_RETRY_S = (15, 30, 60, 120, 300)
POS_SITE_OFF_S = 300                       # the website answered 404: roleplay is not on there (yet)
POS_BODY_MAX = 4000                        # the website takes 4 KB
CELLS_PER_POST = 200
CELL_FRESH_S = 50.0                        # review 20/12: the website takes a cell only near the stretch just driven, so
#                                            map squares not sent within this are dropped (and can be driven again)
CELL_CONFIRM_S = 86400.0                   # 6.1 (contract 3): a square the website took and the career's count still
#                                            lacks a day later is not ours: it can be driven (and sent) again
PENDING_LOST_S = 900.0                     # an action the menu no longer lists is forgotten after this
WAIT_KEYS = ("kind", "job_id", "day", "litres", "t", "action")      # what rp_state.json keeps of a waiting claim
PLACE_REACH_M = {"place": 150.0, "fuel": 60.0, "poi": 60.0}   # 6.1 review: driven road this close to a village
#                                            centre / a station / a poi puts it in the GPS lists (R.place_spot)
LIMIT_S = 0.5                              # speed limit lookup 2 Hz
HUD_S = 0.075                              # 2026-12-20 (6.1): ~13 HUD frames a second while driving (6.0: ~6)
HUD_PARKED_S = 0.25                        # ... 4 a second standing still (others still move on the map)
SETTLE_S = 1.0                             # pending actions checked once a second
SAVE_S = 20.0                              # rp_state.json at most every 20 s (and on events)
MENU_REDRAW_S = 0.5
CAM_WARN_M = 300.0                         # the camera warning comes at least this far ahead ...
CAM_WARN_S, CAM_WARN_MAX_M = 10.0, 500.0   # 6.1: ... or 10 s ahead at your speed, up to 500 m
CAM_DRAW_M, CAM_ROUTE_M = 800.0, 1500.0    # 6.1: cameras drawn within 800 m, or on your route within 1.5 km
NEAR_STOP_M = 150.0                        # 6.1: "Passengers waiting on your right" from this close to a job stop
NUDGE_AFTER_S = 20.0                       # research 20/12: the open jobs near you, once, this long into a session
CAM_REWARN_S = 120.0
LOW_FUEL_PCT = 12.0                        # the game's tank below this: "low fuel" + the nearest station
NET_TIMEOUT = 8

WORLD_FILE = "eifel_world.json"
WORLD_CACHE = "rp_world_cache.json.gz"
WORLD_MAX_BYTES = 64 * 1024 * 1024
STATE_FILE = "rp_state.json"
SETTINGS_FILE = "rp_settings.json"

# the app's own rules while the website sends none: evo_rp's numbers with every part on (the career recomputes and
# can still refuse; a website with roleplay off answers 404 and the app shows "practice")
LOCAL_RULES = {"enabled": True, "jobs": {"enabled": True}, "cameras": {"enabled": True}, "licence": {"enabled": True},
               "fuel": {"enabled": True}, "police": {"enabled": True}, "map": {"enabled": True}}
PARTS = ("jobs", "cameras", "licence", "fuel", "police", "map")
_ROUTE_LOCK = threading.Lock()            # one route search at a time on the shared world (GPS + job distances)


def job_stops_line(job):
    """'From <pickup> to <drop>, then <drop>' (a tester 2026-12-20: where the pickup and the delivery are, by name)."""
    if NJ.is_trade(job) and NJ.stops_line(job):
        return NJ.stops_line(job)              # -- newjobs -- a treasure hunt never names its places
    pick = _txt(((job.get("pickup") or {}).get("label")) or "", 60)
    drops = [_txt(d.get("label") or "", 50) for d in (job.get("drops") or []) if isinstance(d, dict)]
    drops = [d for d in drops if d]
    if not pick and not drops:
        return ""
    return f"From {pick or '?'} \u2192 to " + (", then ".join(drops) if drops else "?")

CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
RP_SET_KEYS = {"rp_voice": (True, False), "rp_show_on_map": (True, False), "rp_minimap": ("north", "heading"),
               "rp_overlay": (True, False), "rp_overlay_size": ("small", "normal", "large"),
               # 2026-12-20 (6.1): the HUD corner, the minimap size and the 2D / 3D view (contract 4: the same
               # rp_settings.json the roleplay settings of F7 > Driver > Settings already use)
               "rp_hud_corner": CORNERS, "rp_map_size": ("S", "M", "L"), "rp_map_view": ("2d", "3d")}
# -- police stops --
RP_SET_KEYS["rp_stops"] = (True, False)     # 2026-12-21 (evo_stops_app): the driver's own switch, on F7 > Police
# -- police stops --
# -- social --
if SA is not None:
    RP_SET_KEYS.update(SA.SETTINGS)
# -- social --
if evo_voice is not None:            # -- voice --
    RP_SET_KEYS.update(evo_voice.SET_KEYS)
# -- passengers --
RP_SET_KEYS["rp_route"] = ("fast", "short", "small")       # -- nav -- which way the GPS goes
RP_SET_KEYS["rp_passengers"] = (True, False)      # 22/12 (evo_passengers): people who talk, the load card, the next job
# -- passengers --
RP_POS_KEYS = ("rp_overlay_pos", "rp_hud_pos")      # "" or "+X+Y" (rp_overlay_pos = 6.0's, no longer read)
RP_POS_RE = re.compile(r"^[+-]\d{1,5}[+-]\d{1,5}$")
JOB_STAGE_RE = re.compile(r"[^A-Za-z0-9_ \-]")
JOB_ID_RE = re.compile(r"^[A-Za-z0-9_:.\-]{1,64}$")         # server.py _EVO_RP_JOB_ID (= evo_actions _RP_JOB)
ORDINAL ={1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth"}
KIND_WORD = {"delivery": "Delivery", "taxi": "Taxi", "convoy": "Convoy", "course": "Licence course"}
KIND_WORD.update(NJ.WORDS)                 # -- newjobs --
# 20/12 taxi 2.0: what the passenger says on rough driving (one line per kind, in turn)
TAXI_LINES_HARSH = {
    "brake": ("Whoa! My coffee is on the floor", "Easy on the brakes!", "I almost hit the seat in front"),
    "accel": ("We are not in a race!", "My head hit the headrest", "Slow down, I want to arrive alive"),
    "corner": ("I slid across the whole seat", "Not so fast in the corners!", "I feel a bit sick..."),
}
WASH_SECS = 20
FAIL_TEXT = {"time": "out of time", "passenger left": "the passenger got tired of waiting", "abandoned": "abandoned",
             "out of fuel": "out of fuel", "teleport": "the car jumped (teleport / reset)", "speeding": "too fast"}


def _bg(fn):
    threading.Thread(target=fn, daemon=True, name="rp-work").start()


def _ts_epoch(ts):
    """'YYYY-MM-DD HH:MM:SS' (the career's local time) -> epoch seconds, 0.0 when it is not one."""
    try:
        return time.mktime(time.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return 0.0


def _bx_epoch(ts):
    """2026-12-20 (6.2): 'YYYY-MM-DD HH:MM[:SS]' on the career's clock (Europe/Brussels) -> epoch seconds, 0.0 when it
    is not one. The 6.2 exports give event and challenge times without seconds; the PC's own time zone plays no part."""
    s = str(ts or "").strip()[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            naive = calendar.timegm(time.strptime(s, fmt))
        except (ValueError, OverflowError):
            continue
        return float(naive - R.brussels_offset_s(naive - 3600))
    return 0.0


def _whole(v, lo, hi):
    """An int in lo..hi from the network, else None (bools are not numbers)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        return None
    return int(v)


def _clean_car(v):
    """2026-12-20 (6.2, CARS 2.4.3): me.car of the position answer -> {name, id, cls, state, until, rent, price,
    starter_free, pct}, or None when it is missing or out of shape (the car pill is then hidden)."""
    if not isinstance(v, dict) or v.get("state") not in CAR_STATES:
        return None
    name = _txt(v.get("name"), 60)
    if not name and v["state"] != "unknown":
        return None
    cid = v.get("id")
    return {"name": name, "id": cid if isinstance(cid, str) and re.match(r"^[A-Za-z0-9_.\-]{1,80}$", cid) else None,
            "cls": _txt(v.get("cls"), 20) or None, "state": v["state"], "until": _whole(v.get("until"), 0, 4e9),
            "rent": _whole(v.get("rent"), 0, 10 ** 8), "price": _whole(v.get("price"), 0, 10 ** 9),
            "starter_free": v.get("starter_free") is True, "pct": _whole(v.get("pct"), 0, 1000)}


def _clean_real(v):
    """2026-12-20 (6.2, P2 8.4): me.real of the position answer -> {pct, parts, full, rules}, or None."""
    if not isinstance(v, dict):
        return None
    pct = _whole(v.get("pct"), 0, 1000)
    if pct is None:
        return None
    parts = v.get("parts") if isinstance(v.get("parts"), list) else []
    return {"pct": pct, "parts": [p for p in parts if isinstance(p, str) and re.match(r"^[a-z_]{1,20}$", p)][:12],
            "full": v.get("full") is True, "rules": v.get("rules") is not False}


def _clean_ch_live(v):
    """2026-12-20 (6.2, C2 10.10 / crews2 E8): me.ch_live of the position answer (the live event whose circle I am in)
    -> {id, tag, fmt, have, need, in}, or None: the id pattern, the format list, whole minutes, "in" a bool."""
    if not isinstance(v, dict):
        return None
    cid, fmt, tag = v.get("id"), v.get("fmt"), v.get("tag")
    if not isinstance(cid, str) or not CH_ID_RE.match(cid) or fmt not in CH_FMTS:
        return None
    return {"id": cid, "tag": tag.upper() if isinstance(tag, str) and CH_TAG_RE.match(tag) else "", "fmt": fmt,
            "have": _whole(v.get("have"), 0, 100000) or 0, "need": _whole(v.get("need"), 0, 100000) or 0,
            "in": v.get("in") is True}


def settings62(c):
    """2026-12-20 (6.2, plan 4.3): F7 > Settings as this module reads them from the settings dict evo_drift passes
    (menu_settings.json): {share, rules, events, crew_rings, event_positions}. The 6.0 / 6.1 "roleplay_off" means Share
    my drive off and Realism rules off; Realism rules need Share my drive."""
    c = _dct(c)
    share = c.get("roleplay_off") is not True and c.get("share_drive") is not False
    return {"share": share, "rules": share and c.get("realism_rules") is not False,
            "events": c.get("events") if c.get("events") in ("all", "mine", "off") else "all",
            "crew_rings": c.get("crew_rings") is not False, "event_positions": c.get("event_positions") is not False}


def pill_name(name):
    """Plan 4.2: a car name for a pill, cut to 24 characters plus "\u2026"."""
    name = _txt(name, 80)
    return name if len(name) <= PILL_NAME_MAX else name[:PILL_NAME_MAX].rstrip() + "\u2026"


def car_pill_text(car, real, rules_on=True, texts=None):
    """2026-12-20 (6.2, P2 5.7, CARS 4.1, plan 4.2): (text, colour_key) of the car pill for a cleaned me.car and
    me.real, or None. Green ("ok") for own, starter and rented, "fg" for borrowed, "muted" for an unknown car and with
    realism rules off; never amber or red (D2). texts: shop.texts (the website's words), else PILL_TEXTS."""
    if not isinstance(car, dict) or car.get("state") not in CAR_STATES:
        return None
    tx = dict(PILL_TEXTS)
    tx.update({k: v for k, v in _dct(texts).items() if k in PILL_TEXTS and isinstance(v, str) and 0 < len(v) <= 160})

    def say(key, **kw):
        try:
            return _txt(tx[key].format(**kw), 160)
        except (KeyError, IndexError, ValueError):
            return _txt(PILL_TEXTS[key].format(**kw), 160)

    st, name = car["state"], pill_name(car.get("name"))
    if st == "unknown":
        return say("pill_unknown"), "muted"
    real = real if isinstance(real, dict) else None
    if not rules_on or (real is not None and real.get("rules") is False):
        return say({"rented": "pill_rented_off", "borrowed": "pill_borrowed_off"}.get(st, "pill_own_off"), name=name), "muted"
    if st == "borrowed":
        if car.get("starter_free"):
            return say("pill_borrowed_starter"), "fg"
        if car.get("rent"):
            return say("pill_borrowed", rent=f"{_int(car['rent']):,}"), "fg"
        return "BORROWED \u00b7 standard pay", "fg"
    pre = "pill_rented" if st == "rented" else "pill_own"
    if real is not None:
        if real.get("full"):
            return say(pre + "_full", name=name), "ok"
        if _int(real.get("pct")) > 0:
            return say(pre, name=name, total=_int(real["pct"])), "ok"
        return ("RENTED" if st == "rented" else "YOUR CAR") + " \u00b7 " + name, "ok"   # no part counts now: no number
    if car.get("pct"):
        return say(pre + "_plain", name=name, pct=car["pct"]), "ok"
    return say("pill_own_nopct", name=name), "ok"


def live_pill_text(lv, events="all", mine_ids=(), crew_tag=""):
    """2026-12-20 (6.2, C2 10.10 item 1, crews2 E8): (text, colour_key) of a cleaned me.ch_live, or None. Checked in:
    "IN [2F4U] MEET \u00b7 7/10 min"; not yet: "[2F4U] MEET \u00b7 F7: check in" (the HUD is click-through). The
    "Events and challenges" setting: off hides it; mine shows only an event I joined or one of my crew."""
    if not isinstance(lv, dict) or events == "off":
        return None
    checked = lv.get("in") is True or lv.get("id") in {i for i, _in in mine_ids if _in}
    if events == "mine" and not checked and lv.get("id") not in {i for i, _in in mine_ids} and \
            not (crew_tag and lv.get("tag") == crew_tag):
        return None
    what = (f"[{lv['tag']}] " if lv.get("tag") else "") + str(lv.get("fmt") or "event").upper()
    if checked:
        return f"IN {what} \u00b7 {_int(lv.get('have'))}/{_int(lv.get('need'))} min", "ok"
    return f"{what} \u00b7 F7: check in", "accent"


def _num(v, d=0.0):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return d
    return f if math.isfinite(f) else d


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return d


def _dct(v):
    return v if isinstance(v, dict) else {}


def _txt(v, n=60):
    s = "" if v is None or isinstance(v, (dict, list, bool)) else str(v)
    s = "".join(ch if ch.isprintable() else " " for ch in s).strip()
    return s if len(s) <= n else s[:n - 1] + "\u2026"


def _load(path, default):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)


# 2026-12-20 (6.1 r3, ZC-06): rp_settings.json, rp_state.json and rp_world_cache.json.gz live in the app's own folder
# (host.APP_HOME: %LOCALAPPDATA%\ChilledDVS\EVO-App, where menu_settings.json and the sign-in are), no longer next to
# the exe (a zip unpacked into a folder Windows does not let the app write could not keep them). 6.0's file next to
# the app is read only while the new one does not exist yet; the old file is never changed or deleted.
def rp_home(host, here):
    """The folder the roleplay files are saved in: host.APP_HOME, else next to the app (here)."""
    home = getattr(host, "APP_HOME", None) if host is not None else None
    return home if isinstance(home, str) and home.strip() else here


def _load_moved(path, old, default):
    """A roleplay file from the app's own folder; 6.0's copy (old) only while that one does not exist yet."""
    if not path:
        return default
    if old and old != path and not os.path.exists(path):
        return _load(old, default)
    return _load(path, default)


def _save_home(path, obj):
    """_save into the app's own folder, made when it is missing (raises OSError like _save)."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    _save(path, obj)


def fmt_dist(m, voice=False):
    """350 -> "350 m" (voice "350 metres", rounded to 50 m from 200 m up), 1500 -> "1.5 km"."""
    m = max(0.0, _num(m))
    if m >= 950:
        return f"{m / 1000:.1f} kilometres" if voice else f"{m / 1000:.1f} km"
    step = 50 if voice and m >= 200 else 10
    r = max(step if voice else 0, int(round(m / step)) * step)
    return f"{r} metres" if voice else f"{r} m"


def say_far(m):
    """2026-12-20 (6.1, review ZC-11): a distance for the voice, never "0 kilometres": "about 300 metres" (rounded to
    100 m under a kilometre), "about 1 kilometre", "about 4 kilometres"."""
    m = max(0.0, _num(m))
    if m < 950:
        return f"about {max(100, int(round(m / 100.0)) * 100)} metres"
    km = max(1, int(math.floor(m / 1000.0 + 0.5)))
    return "about 1 kilometre" if km == 1 else f"about {km} kilometres"


def fmt_clock(s):
    s = max(0, int(_num(s)))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def cur_sym(cur="EUR"):
    return "\u20ac" if cur in ("EUR", "", None) else _txt(cur, 4) + " "


def fmt_eur(n, cur="EUR"):
    n = _int(round(_num(n)))
    return ("-" if n < 0 else "") + cur_sym(cur) + f"{abs(n):,}"


def map_tiers(rules):
    """The map driven titles in order: [{pct, pay, title}]."""
    t = _dct(_dct(rules).get("map")).get("tiers") or []
    return sorted((x for x in t if isinstance(x, dict) and _num(x.get("pct")) > 0), key=lambda x: _num(x["pct"]))


def step_text(st):
    """The words of one route step: "Turn left onto Hauptstrasse", "At the roundabout, take the second exit"."""
    st = _dct(st)
    k = st.get("kind")
    road = _txt(st.get("road_name"), 40)
    onto = f" onto {road}" if road else ""
    if k == "turn_left":
        return "Turn left" + onto
    if k == "turn_right":
        return "Turn right" + onto
    if k == "slight_left":
        return "Bear left" + onto
    if k == "slight_right":
        return "Bear right" + onto
    if k == "keep":
        return f"Keep {st.get('side') or 'straight on'}" + onto
    if k == "roundabout":
        n = max(1, _int(st.get("exit"), 1))
        return f"At the roundabout, take the {ORDINAL.get(n, str(n))} exit" + onto
    if k == "arrive":
        return "Arrive at your destination"
    return "Continue" + onto


def job_stage(text):
    """A job stage the website takes (^[A-Za-z0-9_ -]{0,24}$)."""
    return JOB_STAGE_RE.sub("", str(text or ""))[:24]


# ---------------------------------------------------------------------------------------------- config + settings
def rp_defaults(c, host=None):
    """The roleplay keys of config.json (all OFF / private by default)."""
    base = host.site_base(c) if host is not None else "https://chilleddvs.com"
    c.setdefault("roleplay", False)            # the master switch: false = the app is exactly 5.2
    c.setdefault("rp_overlay", True)           # the roleplay HUD (minimap, limit, instructions, job, fuel, licence)
    c.setdefault("rp_overlay_pos", "")         # 6.0's spot (top right by default): 6.1 no longer reads it
    c.setdefault("rp_hud_corner", "top-left")  # 6.1: top-left | top-right | bottom-left | bottom-right
    c.setdefault("rp_hud_pos", "")             # 6.1: "" = that corner; "+X+Y" = dragged there (kept in a corner column)
    c.setdefault("rp_overlay_size", "normal")  # small | normal | large (text and map)
    c.setdefault("rp_map_size", "M")           # 6.1: minimap S (about 70 %) | M (6.0's size) | L
    c.setdefault("rp_map_view", "2d")          # 6.1: 2d | 3d (heading up, tilted)
    c.setdefault("rp_minimap", "north")        # 2D: north (north up) | heading (your direction up)
    c.setdefault("rp_voice", False)            # spoken instructions, camera warnings, job events (Windows voice)
    if evo_voice is not None:                  # -- voice -- volumes, voices, voice control (off)
        evo_voice.defaults(c)
    c.setdefault("rp_show_on_map", False)      # your name + car on the live map (chilleddvs.com/evo/map) + others' minimaps
    # -- police stops --
    c.setdefault("rp_stops", True)             # police officers (players) may stop me, once the career has stops on
    c.setdefault("rp_stop_key", "F8")          # Ctrl + this key: on duty, pull over the driver ahead
    # -- police stops --
    # -- passengers --
    c.setdefault("rp_route", "fast")
    c.setdefault("rp_passengers", True)        # passengers talk, the load slides, the next job of the shift is offered
    c.setdefault("rp_next_key", "F11")         # Ctrl + this key takes the job on offer
    # -- passengers --
    c.setdefault("rp_world_file", "")          # "" = eifel_world.json next to the app
    c.setdefault("rp_world_url", base + "/evo/world.json")
    c.setdefault("rp_pos_url", base + "/api/evo-app/pos")
    c.setdefault("rp_police_url", base + "/api/evo-app/police")
    # -- social --
    for k, v in (SA.DEFAULTS if SA is not None else {}).items():
        c.setdefault(k, v)                     # off | quick | chat; show messages while driving; Ctrl + Shift + 1 to 6
    # -- social --
    return c


def set_ok(key, value):
    if key in RP_POS_KEYS:
        return isinstance(value, str) and (value == "" or bool(RP_POS_RE.match(value)))
    if evo_voice is not None and key in evo_voice.FREE_KEYS:       # -- voice --
        return evo_voice.free_ok(key, value)
    ok = RP_SET_KEYS.get(key)
    return ok is not None and any(value is v or (value == v and type(value) is type(v)) for v in ok)


def load_rp_settings(c, path, old=None):
    """What F7 > Driver > Settings saved (rp_settings.json; 6.1 r3: in the app's own folder, 6.0's next to the app
    (old) while that one does not exist yet) goes over config.json's rp_ keys."""
    saved = _load_moved(path, old, {}) if path else {}
    if isinstance(saved, dict):
        for k, v in saved.items():
            if set_ok(k, v):
                c[k] = v
    return c


def save_rp_setting(key, value, path, old=None):
    """One Settings change into rp_settings.json (config.json, with the relay secret, is never rewritten). 6.1 r3:
    the first save in the app's own folder (made when missing) takes 6.0's other settings along. -> True when saved."""
    if not path or not set_ok(key, value):
        return False
    cur = _load_moved(path, old, {})
    cur = cur if isinstance(cur, dict) else {}
    cur[key] = value
    try:
        _save_home(path, cur)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------------------------- telemetry
def _f(b, off):
    try:
        v = struct.unpack_from("<f", b, off)[0]
    except struct.error:
        return None
    return v if math.isfinite(v) else None


def _f3(b, off):
    try:
        v = struct.unpack_from("<3f", b, off)
    except struct.error:
        return None
    return v if all(math.isfinite(a) for a in v) else None


def _cname(b, off, n):
    """2026-12-20 (6.1 r3, ZC-05): one char[n] text field -> (text, how), read like evo_drift._cname reads the driver
    name: strict UTF-8 first; a field cut inside a letter keeps its whole letters ("cut"); other bytes that are not
    UTF-8 are read as the Windows ANSI code page ("mbcs", then "cp1252"), never silently dropped ("dropped" is the very
    last resort). The local copy for a host without _cname (an older evo_drift, the demo)."""
    raw = bytes(b[off:off + n]).split(b"\0", 1)[0]
    clean = lambda s: "".join(ch for ch in s if ch.isprintable() and ch != "\ufffd").strip()   # noqa: E731
    try:
        return clean(raw.decode("utf-8")), ""
    except UnicodeDecodeError as e:
        if e.reason == "unexpected end of data" and len(raw) >= n - 1 and e.start >= len(raw) - 3:
            try:
                return clean(raw[:e.start].decode("utf-8")), "cut"
            except UnicodeDecodeError:
                pass
    for enc in ("mbcs", "cp1252"):
        try:
            return clean(raw.decode(enc)), enc
        except (UnicodeDecodeError, LookupError):
            continue
    return clean(raw.decode("utf-8", "replace")), "dropped"


def _cstr(b, off, n, host=None):
    """A char[n] text field of a game page -> printable text (at most 48 characters). 6.1 r3 (ZC-05): strict UTF-8
    first, then the Windows ANSI code page (6.0 dropped every byte that was not UTF-8): the host's own _cname for a
    char[33] field when it has one (the same reading as the driver name the app sends), else the local copy."""
    fn = getattr(host, "_cname", None) if host is not None else None
    if callable(fn) and n == getattr(host, "G_NAME_LEN", None):
        try:
            return str(fn(b, off)[0])[:48]
        except Exception:
            pass
    return _cname(b, off, n)[0][:48]


def parse_physics(b):
    """{kmh, vel (vx, vy, vz), h_game, fuel_l, pos (x, y, z) | None} from the physics page bytes."""
    out = {"kmh": _f(b, P_SPEED), "vel": _f3(b, P_VEL), "h_game": _f(b, P_HEADING), "fuel_l": _f(b, P_FUEL), "pos": None}
    pts = [_f3(b, o) for o in P_CONTACTS]
    if all(p is not None for p in pts) and any(abs(v) > 0.01 for p in pts for v in p):
        out["pos"] = tuple(sum(p[i] for p in pts) / 4.0 for i in range(3))
    return out


def parse_graphics(b, host=None):
    """{fuel_l, fuel_frac, driver, car, pos | None} from the graphics page bytes (pos @3124 = the fallback).
    6.1 r3 (ZC-05): the driver name is the host's name_from_graphics when it has one (exactly the name the app sends
    everywhere else; no console note from here), the texts strict UTF-8 then ANSI (_cstr); the car is its char[33]."""
    pos = _f3(b, G_POS)
    driver = None
    nm = getattr(host, "name_from_graphics", None) if host is not None else None
    if callable(nm):
        try:
            driver = str(nm(b))[:48]
        except Exception:
            driver = None
    if driver is None:                         # first + last
        driver = " ".join(x for x in (_cstr(b, G_DRIVER, G_TEXT_N, host), _cstr(b, G_DRIVER + G_TEXT_N, G_TEXT_N, host))
                          if x)
    return {"fuel_l": _f(b, G_FUEL_L), "fuel_frac": _f(b, G_FUEL_FRAC), "driver": driver,
            "car": _cstr(b, G_CAR, G_TEXT_N, host), "pos": pos if pos and any(abs(v) > 0.01 for v in pos) else None}


def make_sample(t, phys, gfx=None):
    """One telemetry sample {t, x, y, z, kmh, h, fuel_l, fuel_frac, car, driver} or None (no position: the menu, a
    replay, no car). h = travel direction atan2(dz, dx) (evo_world's convention)."""
    gfx = gfx or {}
    pos = phys.get("pos") or gfx.get("pos")
    if pos is None or abs(pos[0]) > 100000 or abs(pos[2]) > 100000 or abs(pos[1]) > 10000:
        return None
    kmh = max(0.0, min(600.0, phys.get("kmh") or 0.0))
    vel = phys.get("vel")
    if vel and kmh > MOVING_KMH and vel[0] * vel[0] + vel[2] * vel[2] > 1.0:
        h = W.heading_from_velocity(vel[0], vel[2])
    elif phys.get("h_game") is not None:
        h = W.heading_from_game(phys["h_game"])
    else:
        h = None
    if gfx.get("fuel_l") is not None and gfx.get("fuel_frac") is not None:   # the graphics pair: litres + fraction
        fuel, frac = gfx["fuel_l"], gfx["fuel_frac"]
    else:
        fuel, frac = phys.get("fuel_l"), None
    return {"t": t, "x": pos[0], "y": pos[1], "z": pos[2], "kmh": kmh, "h": h,
            "fuel_l": fuel if fuel is not None and 0 <= fuel < 1000 else None,
            "fuel_frac": frac if frac is not None and 0 < frac <= 1.0001 else None,
            "car": gfx.get("car") or "", "driver": gfx.get("driver") or ""}


class Telemetry:
    """Reads the app's open views (physics m, graphics gm or None). read(now) -> (sample | None, live).
    host (6.1 r3): evo_drift, whose name readers parse_graphics uses."""

    def __init__(self, m, gm=None, host=None):
        self.m, self.gm, self.host = m, gm, host
        self.pid, self.moved_at = None, None

    def read(self, now):
        b = self.m.read(P_SIZE)
        try:
            pid = struct.unpack_from("<i", b, 0)[0]
        except struct.error:
            pid = None
        if self.pid is not None and pid != self.pid:
            self.moved_at = now
        self.pid = pid
        gfx = None
        if self.gm is not None:
            try:
                gfx = parse_graphics(self.gm.read(G_SIZE), self.host)
            except Exception:
                gfx = None
        live = self.moved_at is not None and now - self.moved_at < LIVE_S
        return make_sample(now, parse_physics(b), gfx), live


# ---------------------------------------------------------------------------------------------- 6.1: where the game is
def _plain(b, off, n):
    """6.1 r3: a char[n] text field of the static page as plain UTF-8 text, or None (bytes that are no text: not a
    page this app knows)."""
    raw = bytes(b[off:off + n]).split(b"\0", 1)[0]
    try:
        s = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return s.strip()[:48] if s.isprintable() else None


def parse_static(b):
    """2026-12-20 (6.1, ZC-01): the game's static page -> {"track", "layout", "session", "online" True | False,
    "game"}, or None when it says nothing usable: no page, zeros (no session yet), another page format, junk.
    6.1 r3 (review): the format must be exactly "1.0" and the page plausible (S_TYPES, is_online 0 / 1, plain text,
    a track, a finite track length 0 <= m < 1e6: see S_TYPE); any doubt -> None (unknown, never "away")."""
    try:
        if b is None or len(b) < S_SIZE or _plain(b, S_FORMAT, 15) not in S_FORMATS:
            return None
        online = b[S_ONLINE]
        stype = struct.unpack_from("<i", b, S_TYPE)[0]
        length = struct.unpack_from("<f", b, S_LENGTH)[0]
        game, session, track, layout = (_plain(b, off, n) for off, n in
                                        ((S_GAME, 15), (S_SESSION, 33), (S_TRACK, 33), (S_LAYOUT, 33)))
    except (TypeError, ValueError, IndexError, struct.error):
        return None
    if not track or None in (game, session, layout) or online not in (0, 1) or stype not in S_TYPES \
            or not (math.isfinite(length) and 0.0 <= length < S_LENGTH_MAX):
        return None
    return {"track": track, "layout": layout, "session": session, "online": online == 1, "game": game}


EIFEL_WORDS = ("eifel", "nords", "nordschleife", "nurburg", "n\u00fcrburg")   # 6.1: the free roam's track name


def static_place(st):
    """"eifel" (the Eifel online: roleplay counts), "away" (another track, or the Eifel in single player) or None
    (unknown). Lenient on the name (EVO 0.10.2 says "Eifel"; any EIFEL_WORDS name counts): a wrong "away" would
    pause a real player, while a wrong "eifel" is still stopped by the career's own Nords check."""
    if not st:
        return None
    track = str(st.get("track") or "").lower()
    if not any(w in track for w in EIFEL_WORDS):
        return "away"
    return "away" if st.get("online") is False else "eifel"


def static_page(track="Eifel", online=True, layout="Freeroam", session="Free Roam", fmt="1.0", game="0.10.2",
                stype=3, length=0.0):
    """Bytes of a static page as EVO 0.10.2 writes it (the demo and the tests). 6.1 r3: the session type @32 (the
    probe's free roam: 3) and the track length @204 (the probe's Eifel free roam: 0.0) too."""
    b = bytearray(S_SIZE)
    for off, n, s in ((S_FORMAT, 15, fmt), (S_GAME, 15, game), (S_SESSION, 33, session), (S_TRACK, 33, track),
                      (S_LAYOUT, 33, layout)):
        raw = str(s).encode("utf-8")[:n - 1]
        b[off:off + len(raw)] = raw
    b[S_ONLINE] = 1 if online else 0
    struct.pack_into("<i", b, S_TYPE, stype)
    struct.pack_into("<f", b, S_LENGTH, length)
    return bytes(b)


class EifelGate:
    """2026-12-20 (6.1, ZC-01): is the game on the Eifel free roam? read(now) -> "eifel" | "away" | "unknown" from the
    static page. opener() -> (view, name) like evo_drift.open_named (None = no page): looked for again every
    STATIC_OPEN_S while the game has none. Unknown (no page, an unknown format, junk) never pauses anything: the
    career still checks the Nords server log. Read with every telemetry sample (208 bytes), so the first sample of
    another session already finds the new place.
    2026-12-20 (6.1 r3, review): unknown is not sticky: a page that read "eifel" or "away" and now reads unknown (zeros
    while a session is set up, a torn read) keeps that last place for STATIC_STICKY_S, so a blank page between two
    "away" readings never runs roleplay for a moment (no second toast, no new tank, map stretch or job gap). Only a
    page never read, or unknown for longer than that, is "unknown"."""

    def __init__(self, opener=None):
        self.opener, self.view, self.open_at = opener, None, 0.0
        self.state, self.info = "unknown", None
        self.known, self.known_at = None, 0.0  # 6.1 r3: the last definite place ("eifel" / "away") and when

    def _doubt(self, now):
        if self.known is not None and now - self.known_at <= STATIC_STICKY_S:
            return self.known
        return "unknown"

    def read(self, now):
        if self.view is None:
            if self.opener is None or now < self.open_at:
                self.state = self._doubt(now)
                return self.state
            self.open_at = now + STATIC_OPEN_S
            try:
                got = self.opener()
                self.view = got[0] if isinstance(got, tuple) else got
            except Exception:
                self.view = None
            if self.view is None:
                self.state = self._doubt(now)
                return self.state
        try:
            st = parse_static(self.view.read(S_SIZE))
        except Exception:                    # a view that went away: unknown, never "away"
            st = None
        self.info = st
        place = static_place(st)
        if place is not None:
            self.known, self.known_at = place, now
        self.state = place or self._doubt(now)
        return self.state

    def close(self):
        v, self.view, self.opener = self.view, None, None
        try:
            if v is not None and hasattr(v, "close"):
                v.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------------------------- the world
class WorldLoader:
    """Loads the world on a thread: eifel_world.json next to the app (or rp_world_file), else the cached download,
    else GET rp_world_url once (https or this PC only, no token) and cache it. status: loading | ready | failed.
    6.1 r3 (ZC-06): the cached download lives in the app's own folder (rp_home; 6.0's copy next to the app is read
    while that one is missing); a copy that cannot be saved there never fails the map (it is used from memory)."""

    def __init__(self, c, here, host=None, opener=None, bg=_bg):
        self.c, self.here, self.host = c, here, host
        self.home = rp_home(host, here)
        self.opener = opener or urllib.request.urlopen
        self.bg = bg
        self.status, self.error, self.src = "loading", "", ""
        self.world, self.counted = None, frozenset()
        self.cache_saved = None                # 6.1 r3: the last download's copy was saved (None: nothing downloaded)

    def start(self):
        self.bg(self._run)
        return self

    def local_path(self):
        p = str(self.c.get("rp_world_file") or "").strip()
        p = p if p else os.path.join(self.here, WORLD_FILE)
        return p if os.path.isfile(p) else None

    def cache_path(self):
        """Where a download is saved: the app's own folder."""
        return os.path.join(self.home, WORLD_CACHE)

    def cached_path(self):
        """The saved download to read: the app's own folder's, else 6.0's next to the app (while the new one is
        missing), else None."""
        p, old = self.cache_path(), os.path.join(self.here, WORLD_CACHE)
        if os.path.isfile(p):
            return p
        return old if old != p and not os.path.exists(p) and os.path.isfile(old) else None

    def _shipped_cells(self):
        """6.1 r3: the counted squares of the eifel_cells.json next to the app (shipped in the zip; 6.0 found it next
        to its cache there) for a downloaded world, or None."""
        try:
            with open(os.path.join(self.here, "eifel_cells.json"), encoding="utf-8") as f:
                cells = json.load(f)
        except (OSError, ValueError):
            return None
        got = frozenset(x for x in cells if isinstance(x, str)) if isinstance(cells, list) else None
        return got or None

    def _run(self):
        try:
            path, src = self.local_path(), "app folder"
            world = None
            if path is None:
                cached = self.cached_path()
                if cached is not None:
                    path, src = cached, "downloaded copy"
                    try:
                        world = W.load_world(path)
                    except Exception:
                        world = None               # a broken cache: download again
                if world is None:
                    world, src = self.download(), "downloaded"
            if world is None:
                world = W.load_world(path)
            counted = self._shipped_cells() if src != "app folder" else None
            counted = counted or frozenset(W.counted_cells(world))
            try:              # 2026-12-20 (6.1, review): the road chains etc. the first CameraWatch, course and place
                warm = getattr(R, "warm", None)          # lists need (~0.6 s on the real map), built here and not on
                if callable(warm):                       # the app's Tk thread when the map becomes ready
                    warm(world, LOCAL_RULES)
                SR.warm(world)                           # -- speed rules -- the roads ahead of the sign card
            except Exception:                            # never a failed map: the first use builds them then
                pass
            self.world, self.counted, self.src = world, counted, src
            self.status = "ready"
        except Exception as e:                    # never the URL or a path with a user name in the status line
            self.status, self.error = "failed", _txt(type(e).__name__ + (": " + str(e) if isinstance(e, ValueError) else ""), 120)

    def download(self):
        url = str(self.c.get("rp_world_url") or "")
        u = urllib.parse.urlsplit(url)
        if not (u.scheme == "https" or (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost"))):
            raise ValueError("no eifel_world.json next to the app and rp_world_url is not https")
        ua = getattr(self.host, "UA", "ChilledDVS-EVO-Drift") if self.host is not None else "ChilledDVS-EVO-Drift"
        req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json", "Accept-Encoding": "gzip"})
        with self.opener(req, timeout=60) as resp:
            raw = resp.read(WORLD_MAX_BYTES + 1)
        if len(raw) > WORLD_MAX_BYTES:
            raise ValueError("the world file is too large")
        data = zlib.decompress(raw, 16 + zlib.MAX_WBITS) if raw[:2] == b"\x1f\x8b" else raw
        doc = json.loads(data.decode("utf-8"))
        if not isinstance(doc, dict) or not isinstance(doc.get("roads"), list):
            raise ValueError("that is not a world file")
        gz = raw if raw[:2] == b"\x1f\x8b" else _gzip(data)
        path = self.cache_path()
        try:                                   # 6.1 r3 (ZC-06): into the app's own folder (made when missing)
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path + ".tmp", "wb") as f:
                f.write(gz)
            os.replace(path + ".tmp", path)
            self.cache_saved = True
        except OSError:                        # not saved: this start uses it from memory, the next downloads again
            self.cache_saved = False
            path = None
        return W.World(doc, path=path)         # -> the World (6.1 r2: the cache path, loaded again)


def _gzip(data):
    co = zlib.compressobj(6, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    return co.compress(data) + co.flush()


# ---------------------------------------------------------------------------------------------- voice
_PS_VOICE = ("$ErrorActionPreference='SilentlyContinue'; Add-Type -AssemblyName System.Speech; "
             "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
             "$in=New-Object System.IO.StreamReader([Console]::OpenStandardInput(),[System.Text.Encoding]::UTF8); "
             "while($true){$l=$in.ReadLine(); if($l -eq $null){break}; "
             "if($l.StartsWith([string][char]1)){$p=$l.Substring(1).Split(' '); "
             "if($p[0] -eq 'vol'){$s.Volume=[int]$p[1]}; if($p[0] -eq 'rate'){$s.Rate=[int]$p[1]}; "
             # 6.3 (21/12): "lang es" picks an installed Spanish voice; then a line "english<TAB>espanol" says the
             # Spanish half. No Spanish voice: the English half (an English voice reading Spanish is no good).
             "if($p[0] -eq 'lang'){$v=$s.GetInstalledVoices()|Where-Object{$_.Enabled -and "
             "$_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $p[1]}|Select-Object -First 1; "
             "if($v){$s.SelectVoice($v.VoiceInfo.Name); $es=$true}}; continue}; "
             "$i=$l.IndexOf([char]9); if($i -ge 0){if($es){$l=$l.Substring($i+1)}else{$l=$l.Substring(0,$i)}}; "
             "if($l.Length -gt 0){$s.SpeakAsyncCancelAll(); [void]$s.SpeakAsync($l)}}; $s.Dispose()")
CREATE_NO_WINDOW = 0x08000000


def speakable(text):
    """One line for the voice: printable, no control characters (a line is one sentence), at most 200 characters."""
    s = " ".join("".join(ch if ch.isprintable() else " " for ch in str(text or "")).split())
    return s[:200]


class Voice:
    """Windows SAPI, offline: ONE hidden PowerShell child (System.Speech) started on the first line spoken, fed
    through stdin by a writer thread (the game loop never waits on a pipe). Voice off = no thread, no child.
    The child reads plain text lines only (no commands from the text); it ends when the app closes its stdin."""

    def __init__(self, enabled=False, popen=None, volume=None):
        self.enabled = bool(enabled)
        self.popen = popen or subprocess.Popen
        self.volume = volume
        self.proc, self.q, self.thread = None, None, None
        self.spawns, self.failed = 0, ""
        self.last = {}

    def set_enabled(self, on):
        self.enabled = bool(on)
        if not self.enabled:
            self.stop()

    def say(self, text, key=None, every=0.0, now=None):
        """Queue one line (dropped while off, while 4 lines wait, or when the same key spoke less than every s ago)."""
        if not self.enabled:
            return False
        line = speakable(text)
        if not line:
            return False
        now = time.time() if now is None else now
        k = key or line
        if every and now - self.last.get(k, -1e9) < every:
            return False
        self.last[k] = now
        if len(self.last) > 200:
            self.last = {k2: t for k2, t in self.last.items() if now - t < 600}
        if self.q is None:
            self.q = queue.Queue()
            self.thread = threading.Thread(target=self._writer, daemon=True, name="rp-voice")
            self.thread.start()
        if self.q.qsize() >= 4:
            return False
        es = speakable(_tr(text)) if _lang() == "es" else ""
        self.q.put(line + ("\t" + es if es and es != line else ""))      # 6.3: the voice child picks the half
        return True

    def _spawn(self):
        if self.spawns >= 3 or os.name != "nt":
            self.failed = self.failed or "no Windows voice"
            return False
        self.spawns += 1
        try:
            self.proc = self.popen(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _PS_VOICE],
                                   stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=CREATE_NO_WINDOW)
            if self.volume is not None:
                self.proc.stdin.write(("\x01vol %d\n" % int(self.volume)).encode("ascii"))
                self.proc.stdin.flush()
            if _lang() == "es":                                            # 6.3: a Spanish voice when installed
                self.proc.stdin.write(b"\x01lang es\n")
                self.proc.stdin.flush()
            return True
        except Exception as e:
            self.proc, self.failed = None, _txt(type(e).__name__, 40)
            return False

    def _writer(self):
        while True:
            line = self.q.get()
            if line is None:
                break
            if not self.enabled:
                continue
            if self.proc is None or self.proc.poll() is not None:
                if not self._spawn():
                    continue
            try:
                self.proc.stdin.write((line + "\n").encode("utf-8"))
                self.proc.stdin.flush()
            except Exception:
                self.proc = None

    def stop(self):
        p, self.proc = self.proc, None
        if p is not None:
            try:
                p.stdin.close()
            except Exception:
                pass
            try:
                p.wait(timeout=1)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass


# ---------------------------------------------------------------------------------------------- network
class RPNet:
    """The position feed and police busts on their own daemon thread. The drag token goes in the X-EVO-Token header
    of those POSTs only (MenuNet._post does the request: https or this PC only, never in a URL, a body, the console
    or an error text). The main thread calls due() / post_pos() / bust() / results() and never waits."""

    def __init__(self, pos_url, police_url, token, host, clock=time.time, opener=None):
        tok = str(token or "").strip()
        ok = bool(tok) and len(tok) <= host.DRAG_TOKEN_MAX and tok.isprintable() \
            and host.token_url_ok(pos_url) and host.token_url_ok(police_url)
        self.pos_url, self.police_url, self._token = pos_url, police_url, tok if ok else ""
        self.signed = bool(self._token)
        self.why_off = "" if ok or not tok else "rp_pos_url / rp_police_url must be https: the token is not sent"
        self.host, self.clock = host, clock
        self.opener = opener or urllib.request.urlopen
        self.status = "starting" if self.signed else "signed_out"   # ok offline bad_key site_off slow refused busy
        self.error = ""
        self.fails, self.next_at, self.inflight = 0, 0.0, False
        self.lock = threading.Lock()
        self._out = collections.deque()
        self.jobs = queue.Queue()

    def __repr__(self):                     # never the token
        return f"<RPNet {self.status} signed={self.signed}>"

    def start(self):
        if self.signed:
            threading.Thread(target=self._loop, daemon=True, name="rp-net").start()
        return self

    # -- main thread
    def due(self, now):
        return self.signed and self.status != "bad_key" and not self.inflight and now >= self.next_at

    def post_pos(self, body, cells, moving):
        self.inflight = True
        self.jobs.put(("pos", body, list(cells or ()), bool(moving)))

    def bust(self, target):
        if not self.signed:
            return False
        self.jobs.put(("bust", {"op": "bust", "target": _txt(target, 80)}))
        return True

    def plate(self, target):
        """2026-12-20 (6.2, police2 P): a plate check of the driver stopped next to me: the police URL, op "plate";
        the answer comes back as ("plate", status, j, target)."""
        if not self.signed:
            return False
        self.jobs.put(("plate", {"op": "plate", "target": _txt(target, 80)}))
        return True

    # -- police stops --
    def stops(self, body):
        """2026-12-21 (evo_stops_app): one wish of a police stop to the police URL; answers as ("stops", status, j, _)."""
        if not self.signed:
            return False
        self.jobs.put(("stops", dict(body)))
        return True
    # -- police stops --

    # -- stars --
    def payoff(self, stars):
        """2026-12-21: pay off my stars here (evo_stars); the answer comes back as ("payoff", status, j, None)."""
        if not self.signed:
            return False
        self.jobs.put(("payoff", {"op": "payoff", "stars": int(stars)}))
        return True
    # -- stars --

    # -- speed traps --
    def trap(self, w):
        if not self.signed:
            return False
        self.jobs.put(("trap", w))
        return True

    def do_trap(self, w):
        try:
            status, j, _after = self._post(re.sub(r"/pos$", "/trap", self.pos_url), w["body"])
        except Exception:
            status, j = None, None
        with self.lock:
            self._out.append(("trap", status, j, w))
    # -- speed traps --

    def results(self):
        out = []
        with self.lock:
            while self._out:
                out.append(self._out.popleft())
        return out

    # -- group jobs --
    def team(self, payload):
        if not self.signed:
            return False
        self.jobs.put(("team", payload))
        return True

    def do_team(self, payload):
        try:
            status, j, _after = self._post(re.sub(r"/pos$", "/team", self.pos_url), payload)
        except Exception:
            status, j = None, None
        with self.lock:
            self._out.append(("team", status, j, None))
    # -- group jobs --

    # -- network thread
    def _post(self, url, payload):
        return self.host.MenuNet._post(self, url, payload)     # the menu's request: same header, same limits

    def do_pos(self, body, cells, moving):
        now = self.clock()
        try:
            status, j, after = self._post(self.pos_url, body)
        except Exception:                    # network, timeout, junk: never the exception text (it may hold the URL)
            status, j, after = None, None, None
        gap = POS_MOVING_S if moving else POS_PARKED_S
        if status == 200 and j and j.get("ok") is True:
            self.fails, self.status, self.error = 0, "ok", ""
            self.next_at = now + gap
        elif status is None:
            self.fails += 1
            self.status, self.error = "offline", "chilleddvs.com unreachable"
            self.next_at = now + POS_RETRY_S[min(self.fails, len(POS_RETRY_S)) - 1]
        elif status == 401:
            self.status, self.error = "bad_key", "the website refused this PC's sign-in: F7 > Settings > Sign in with Steam"
            self.next_at = now + 10 ** 9
        elif status in (403, 404):
            self.status, self.error = "site_off", "roleplay is not switched on at chilleddvs.com yet"
            self.next_at = now + POS_SITE_OFF_S
        elif status == 429:
            self.status = "slow"
            self.next_at = now + max(1.0, min(60.0, _num(after, 2.0) or 2.0))
        elif status == 400:
            self.status, self.error = "refused", _txt(_dct(j).get("error"), 100) or "refused"
            self.next_at = now + POS_PARKED_S
        else:
            self.fails += 1
            self.status, self.error = "busy", f"the website is busy ({status})"
            self.next_at = now + POS_RETRY_S[min(self.fails, len(POS_RETRY_S)) - 1]
        with self.lock:
            self._out.append(("pos", status, j, cells))
        self.inflight = False

    def do_bust(self, payload, kind="bust"):
        try:
            status, j, _after = self._post(self.police_url, payload)
        except Exception:
            status, j = None, None
        with self.lock:
            self._out.append((kind, status, j, payload.get("target")))

    def _loop(self):
        while True:
            try:
                job = self.jobs.get()
                if job[0] == "pos":
                    self.do_pos(job[1], job[2], job[3])
                elif job[0] == "bust":
                    self.do_bust(job[1])
                elif job[0] == "plate":                       # 2026-12-20 (6.2, police2 P)
                    self.do_bust(job[1], "plate")
                elif job[0] == "stops":                       # -- police stops --
                    self.do_bust(job[1], "stops")
                elif job[0] == "payoff":                      # -- stars --
                    self.do_bust(job[1], "payoff")
                elif job[0] == "team":                        # -- group jobs --
                    self.do_team(job[1])
                elif job[0] == "trap":                        # -- speed traps --
                    self.do_trap(job[1])
            except Exception:                 # never let the thread die
                self.inflight = False
                self.next_at = self.clock() + POS_RETRY_S[-1]


# ---------------------------------------------------------------------------------------------- the career's data
def career_rp(me):
    """From the menu's /api/evo-app/me answer: (the website's roleplay rules block or None, this driver's roleplay
    block {}, xp, money or None, currency). Read defensively: everything comes from the network."""
    me = me if isinstance(me, dict) and me.get("known") is True else None
    if me is None:
        return None, {}, 0, None, "EUR"
    feats, pv = _dct(me.get("features")), _dct(me.get("private"))
    fr = feats.get("roleplay") if isinstance(feats.get("roleplay"), dict) else None
    rules = None
    if fr is not None:
        if isinstance(fr.get("rules"), dict):
            rules = dict(fr["rules"])
            rules.setdefault("enabled", fr.get("enabled") is True)
        elif any(k in fr for k in PARTS):
            rules = {k: v for k, v in fr.items() if k not in ("mine", "me")}
        else:
            rules = {"enabled": fr.get("enabled") is True}
    mine = pv.get("roleplay") if isinstance(pv.get("roleplay"), dict) else \
        pv.get("rp") if isinstance(pv.get("rp"), dict) else _dct(fr.get("mine")) if fr is not None else {}
    shop = _dct(pv.get("shop"))
    money = _int(pv["money"]) if isinstance(pv.get("money"), (int, float)) and not isinstance(pv.get("money"), bool) else None
    return rules, mine, _int(pv.get("xp")), money, _txt(shop.get("currency") or "EUR", 4)


def mine_numbers(mine):
    """The career's roleplay block of this driver -> {points, max, suspended, wanted, map_pct, tier, jobs_today, debt}
    (None where the block does not say)."""
    mine = _dct(mine)
    lic = _dct(mine.get("licence"))
    pts = lic.get("points", mine.get("licence_points"))
    w = mine.get("wanted_stars", mine.get("wanted"))
    if isinstance(w, dict):
        w = w.get("stars")
    mp = _dct(mine.get("map"))
    jobs = _dct(mine.get("jobs"))
    return {"points": _int(pts) if isinstance(pts, (int, float)) and not isinstance(pts, bool) else None,
            "max": _int(lic.get("max", mine.get("licence_max")), 0) or None,
            "suspended": lic.get("suspended") is True or mine.get("suspended") is True,
            "wanted": max(0, min(3, _int(w))) if isinstance(w, (int, float)) and not isinstance(w, bool) else None,
            "map_pct": _num(mp.get("pct", mine.get("map_pct")), -1.0) if (mp.get("pct", mine.get("map_pct")) is not None) else None,
            "tier": _txt(mp.get("title") or mp.get("tier") or mine.get("tier"), 30),
            "jobs_today": _int(jobs.get("today", mine.get("jobs_today")), 0),
            "debt": _int(mine.get("debt"), 0)}


# ---------------------------------------------------------------------------------------------- 6.1 helpers
def on_driven(world, x, z):
    """2026-12-20 (6.1, contract 1): is (x, z) on road players really drove in EVO (the world file's baked
    game_cells)? evo_rp.on_driven_road when it is there; until then the world's point_known within one 50 m cell
    when the file has baked cells; True for any point without them. Every place list of the app offers only these
    (never "driven first, then the rest")."""
    fn = getattr(R, "on_driven_road", None)
    if callable(fn):
        try:
            return bool(fn(world, x, z))
        except Exception:
            pass
    data = getattr(world, "data", None)
    if not (isinstance(data, dict) and data.get("game_cells")):
        return True
    known = getattr(world, "point_known", None)
    try:
        return True if known is None else bool(known(_num(x), _num(z), 1))
    except Exception:
        return True


def place_point(world, x, z, reach_m):
    """2026-12-20 (6.1, review: places beside a driven road were dropped): where a place / poi / fuel station is on
    driven road: evo_rp.place_spot (itself on driven road, else the nearest driven road point within reach_m), or
    None when none is that near. Without place_spot: on_driven of the point itself."""
    fn = getattr(R, "place_spot", None)
    if callable(fn):
        try:
            return fn(world, x, z, reach_m)
        except Exception:
            pass
    return (_num(x), _num(z)) if on_driven(world, x, z) else None


def watched_cameras(world, rules):
    """2026-12-20 (6.1, contract 1): the cameras the app watches and draws: evo_rp.active_cameras (the deterministic
    subset of the 269 village-entry cameras), every camera of the world while that is not there yet."""
    fn = getattr(R, "active_cameras", None)
    if callable(fn):
        try:
            return [c for c in fn(world, rules) or () if isinstance(c, dict)]
        except Exception:
            pass
    return [c for c in (getattr(world, "cameras", None) or ()) if isinstance(c, dict)]


def stop_side(x, z, h, sx, sz, lane_m=8.0):
    """Where a job stop is seen from the car (x, z, travel direction h; x east, z south): "right" / "left" / "behind".
    A stop on the road ahead (within lane_m of the car's line) is "right": the kerb side of right-hand traffic."""
    dx, dz = _num(sx) - x, _num(sz) - z
    if h is None:
        return "right"
    ch, sh = math.cos(h), math.sin(h)
    fwd, right = dx * ch + dz * sh, -dx * sh + dz * ch
    if fwd < -15.0 and math.hypot(dx, dz) > 30.0:
        return "behind"
    if abs(right) <= lane_m:
        return "right"
    return "right" if right > 0 else "left"


# ---------------------------------------------------------------------------------------------- the rules glue
class RPCore:
    """Everything roleplay that needs no Tk and no network: fed with telemetry samples, it runs the job, the cameras,
    the tank, the licence course, police duty, map cells and the route, and reports actions through act()
    (= MenuNet.act: (action, params, label) -> cid; None = practice, nothing is sent)."""

    def __init__(self, c, act=None, sent=None, clock=time.time, state_path=None, voice=None, bg=None,
                 old_state_path=None):
        self.c, self.act, self.sent_fn, self.clock = c, act, sent, clock
        self.voice = voice or Voice(False)
        self.bg = bg or _bg
        self.state_path = state_path           # 6.1 r3 (ZC-06): in the app's own folder; 6.0's file next to the app
        now = clock()                          # (old_state_path) is read only while that one does not exist yet
        st = _load_moved(state_path, old_state_path, {}) if state_path else {}
        st = st if isinstance(st, dict) else {}
        self._save_failed = False              # 6.1 r3: a failed save is said once (STATE_SAVE_FAILED), not every 20 s
        self.update_text, self._update_said = "", False   # 6.1 r3 (contract D): the website's "update the app"
        self.day = R.brussels_time(now)[0]
        self.rules_block, self.rules_src, self.practice = None, "app", False
        self.rules = R.rules(LOCAL_RULES, self.day)
        self.mine, self.xp, self.money, self.currency = {}, 0, None, "EUR"
        self.cond = CD.AppSide()               # -- condition --
        self.world, self.world_status, self.world_src, self.counted = None, "loading", "", frozenset()
        self.cams = None
        self.edits_rev, self._shut_t = 0, 0.0          # map editor: the edits in use, the closed road looked for
        self.cam_list, self._cam_grid = [], {}         # 6.1: the watched cameras (watched_cameras), 500 m grid
        self._driven, self._driven_key = {}, None      # 6.1: on_driven(x, z) per place, for this world + game cells
        self._saved_cells = [str(x) for x in (st.get("cells") or []) if isinstance(x, str)][:200000]
        self.cells = R.CellTracker(set(), mine=self._saved_cells)
        self._cell_t = {}                      # pending cell -> when it was driven (CELL_FRESH_S)
        # review 20/12: squares still unsent at the last close are too old for the website now: not ours, drive them again
        for c in [str(x) for x in (st.get("pend") or []) if isinstance(x, str)][:20000]:
            self.cells.mine.discard(c)
        # 2026-12-20 (6.1, contract 3): squares the website took that still wait for the career's count (_map_sync)
        for row in (st.get("hold") if isinstance(st.get("hold"), list) else [])[:20000]:
            if isinstance(row, list) and len(row) == 2 and isinstance(row[0], str) and \
                    isinstance(row[1], (int, float)) and not isinstance(row[1], bool) and math.isfinite(row[1]):
                self.cells.mine.discard(row[0])
                self.cells.hold[row[0]] = float(row[1])
        kc = st.get("kc")
        self._kc = kc if isinstance(kc, int) and not isinstance(kc, bool) and kc >= 0 else None   # the career's count
        self._kept_ix = None                   # 6.1 review: (counted set, its sorted ids, kept_of): _career_cells
        self.elsewhere = self.where_said = False     # -- where -- somebody else's Eifel server (evo_where)
        self.away = False                      # 6.1 (ZC-01): the game is not on the Eifel free roam (set_away)
        self.tank = R.FuelWatch(self.rules, None)       # the GAME's own tank (the owner 2026-12-20): refills are charged
        self.refuels = [r for r in (st.get("refuels") or []) if isinstance(r, dict) and now - _num(r.get("t")) < 2 * 86400][-50:]
        self._refuel_retry_t = 0.0                      # unsent refills (website away) go again every 30 s for a day
        self.duty = R.PoliceDuty(self.rules)
        self.group = st.get("group") if R.valid_group_code(st.get("group")) else ""
        self.car_dirty = st.get("car_dirty") is True       # 20/12 taxi 2.0
        self.done = {d: set(v) for d, v in _dct(st.get("done")).items() if isinstance(v, list) and d >= self._yesterday()}
        self.fines = [f for f in (st.get("fines") or []) if isinstance(f, dict) and now - _num(f.get("t")) < 86400][-50:]
        self.driver_key = None                 # unknown until the website answered ("" = one shared board)
        self.board, self.board_key, self.board_busy = [], None, False
        self.job, self.run, self.job_group, self.last_job = None, None, "", None
        self.course, self.course_armed, self.course_run = None, False, None
        self.gps = None
        self.route, self.route_key, self.route_busy, self.prog = None, None, False, None
        self._pick_km, self._pick_pos, self._pick_busy = {}, None, False      # job id -> road km car -> pickup
        self._game_at, self._game_n, self._game_w = 0.0, -1, None              # the learned game map (_sync_game_map)
        self.said = set()
        self.limit, self.limit_t = None, -1e9
        self.cam_ahead, self.cam_warned = None, {}
        self.avg = []
        self.sample, self.live, self.prev_xz = None, False, None
        self.net = {"status": "signed_out", "error": ""}
        self.others, self.wanted_list, self.server_me = [], [], {}
        self.pending = {}
        # 2026-12-20 (6.1, contract 1): claims still waiting at the last close; the menu sends them again with the same
        # id (its outbox), so their answer is still shown (a fresh PENDING_LOST_S from now). 2026-12-20 (6.1 r3): only
        # one the website had not taken yet: the outbox keeps no taken action (APP's review fix), so a taken one gets no
        # answer here and its "waiting" mark goes after PENDING_LOST_S (the career still applies or refuses it)
        for cid, meta in list(_dct(st.get("wait")).items())[:50]:
            if isinstance(cid, str) and isinstance(meta, dict) and meta.get("kind") in ("job", "fine", "fuel", "course"):
                self.pending[cid] = dict({k: v for k, v in meta.items() if k in WAIT_KEYS}, at=now)
        self.toasts = collections.deque(maxlen=20)
        # 2026-12-20 (6.2): the position answer's car link, realism bonus and live event (on_pos) and when they came;
        # toasts for the app's one queue (kind, text, key), each key once; F7's switches (RPMode.apply_settings); what
        # the minimap, the event-only mode and police2 read of the menu's /api/evo-app/me answer (_me62)
        self.car = self.real = self.ch_live = None
        self.car_t = self.live_t = 0.0
        self.toasts62 = collections.deque(maxlen=20)
        self.told = set()
        self.share, self.rules_on, self.event_pos, self.events_mode, self.crew_rings = True, True, True, "all", True
        self.going, self.ch_points, self.ev_names = [], [], {}
        self.my_places = []                    # -- property -- own houses and businesses, for the GPS list
        self.crew_tag, self.crew_names = "", set()
        # -- social --
        self.soc = SA.Social(self, os.path.join(os.path.dirname(state_path), SA.FILE) if state_path else None) \
            if SA is not None else None
        # -- social --
        self.plates, self.police2, self.shop_texts, self.lic_zero = {}, {}, {}, False
        # -- speed rules --
        self.cruise, self.signs = SR.Cruise(st.get("cruise"), st.get("cruise_from"), now), SR.Signs()
        # -- speed rules --
        self.version = 0
        self.dirty, self.saved_at = False, now
        self._inbox = queue.Queue()
        self.nav = evo_nav.Nav(self)           # -- nav --
        self._low_fuel = False
        self._was_empty = False
        self._live_since, self._nudged = None, False
        self._duty_t = 0.0
        self.star_box = evo_stars_app.StarBox(self)                # -- stars -- fading and paying off
        self.gun = evo_traps.Gun()             # -- speed traps --
        self._harsh_t = -1e9
        self.team = EG.Team(self)              # -- group jobs --
        self._wash_since = None
        if not hasattr(self, "car_dirty"):
            self.car_dirty = False
        # -- passengers --
        self.cabin = _PAX.attach(self, state_path, lambda n: fmt_eur(n, self.currency)) if _PAX is not None else None
        # -- passengers --

    # -- small things
    def _yesterday(self):
        import datetime
        return (datetime.date.fromisoformat(self.day) - datetime.timedelta(days=1)).isoformat()

    def on(self, part=None):
        r = self.rules
        if part is not None and part != "map" and not self.rules_on:      # 2026-12-20 (6.2): Realism rules off: the
            return False                                                   # map squares only (and the position feed)
        if part not in (None, "map", "fuel") and self.cruise.on:          # -- speed rules -- cruise: only the tank runs
            return False
        return bool(r.get("enabled")) and (part is None or bool(_dct(r.get(part)).get("enabled")))

    def toast62(self, kind, text, key=None):
        """2026-12-20 (6.2, plan 4.3): a toast for the app's one queue (kind money / challenge / crew / progress /
        realism / public), each key once a session. RPMode hands it to the app (RPMode.app.toast), else as in 6.1."""
        if key is not None:
            if key in self.told:
                return False
            self.told.add(key)
        self.toasts62.append((kind, _txt(text, 240), key))
        self.version += 1
        return True

    def rules_changed(self):
        """2026-12-20 (6.2): Share my drive or Realism rules switched. Off ends a job, the course and police duty here
        (none of it counts while off) and hides the cameras; Share off also forgets the car link and the live event."""
        if not self.rules_on:
            if self.run is not None and not self.run.finished:
                self.cancel_job()
            if self.course_run is not None or self.course_armed:
                self.cancel_course()
            if self.duty.on:
                self.duty.request(False)
            self.cam_ahead, self.avg = None, []
        if not self.share:
            self.car = self.real = self.ch_live = None
        self._set_cams()
        self.version += 1

    def locked(self):
        """2026-12-20 (6.2, P2 G1 / 5.8): jobs and police duty lock only on the career's own answer: its licence block's
        "suspended", which a 6.2 career sends as the effective value (false while the licence locks are off). This
        app's own estimate never locks anything (it may still show it on the Licence page)."""
        return bool(self.mine) and mine_numbers(self.mine)["suspended"] is True

    def toast(self, kind, text, voice=None, key=None, every=0.0, n=160):
        self.toasts.append((kind, _txt(text, n)))
        if voice:
            self.voice.say(voice, key=key, every=every, now=self.clock())
        self.version += 1

    def can_send(self):
        """New work goes out (the job board, a job taken): signed in, roleplay on and the sign-in not refused."""
        return self.act is not None and not self.practice and self.net.get("status") not in ("site_off", "bad_key")

    def can_claim(self):
        """2026-12-20 (6.1 r3 follow-up): what was already driven (a job or the licence course finished, a speed camera,
        a refill) still goes to the menu's outbox while the website refuses this PC's sign-in (a 401, usually seen by
        the position feed first): the outbox holds it for the next sign-in of the same driver (D8g) instead of it
        ending as practice. Claims and charges alike, so a refused token never makes fines or fuel free."""
        return self.act is not None and not self.practice and self.net.get("status") != "site_off"

    def held_note(self):
        """The toast's note for an action sent while the sign-in is refused (the outbox holds it)."""
        return " (held: sign in again, F7 > Settings)" if self.net.get("status") == "bad_key" else ""

    def send(self, action, params, label, meta):
        """One roleplay action through the menu's action path -> cid or None (practice / not signed in)."""
        if not self.can_claim():
            return None
        try:
            cid = self.act(action, params, label)
        except Exception:
            return None
        if cid:
            self.pending[cid] = dict(meta, at=self.clock(), action=action)
            self.dirty = True                  # 6.1: rp_state.json keeps it ("wait") until the career answers
        return cid

    def pick(self, part):
        """The board / fines only count with a career on the website: True = actions go out."""
        return self.can_send() and self.on(part)

    # -- the website's data
    def set_world(self, world, counted, src=""):
        self.world, self.counted, self.world_src, self.world_status = world, frozenset(counted or ()), src, "ready"
        old = self.cells
        self.cells = R.CellTracker(set(self.counted), mine=old.mine)
        self.cells.pending = list(old.pending)
        self.cells.hold = dict(old.hold)       # 6.1: still waiting for the career's count
        self.cams = R.CameraWatch(world, self.rules)     # 6.1: cheap here, WorldLoader built its caches (R.warm)
        self._set_cams()
        self.tank.world = world                # at_station / station_id of a refill (informational)
        self.course = None
        self.version += 1
        self.nav.warm()                        # -- nav --

    # -- map editor --
    def set_edits(self, world, rev):
        """2026-12-22: the map with the owner's edits (evo_mapedit), or the plain one. The tank keeps the plain map (its
        stations' hours never change a price), a job under way stays as it is and only gets the new limits."""
        new, old = rev != self.edits_rev or hasattr(world, "closed_lines") != hasattr(self.world, "closed_lines"), self.cams
        self.world, self.edits_rev = world, rev
        self.cams = R.CameraWatch(world, self.rules)
        for k in ("_locked", "_gate_locked", "_avg", "_prev") if old is not None else ():
            v = getattr(old, k)
            if k == "_locked":
                v = {c for c in v if c in self.cams.by_id}
            elif k == "_avg":
                v = {s: a for s, a in v.items() if any(s == x["id"] for x in self.cams.sections)}
            setattr(self.cams, k, v)
        self._set_cams()
        for run in (self.run, self.course_run):
            if run is not None and hasattr(run, "world"):
                run.world = world
        self.limit_t = 0.0
        if new:                                # hours alone change neither the board nor the GPS line
            self.board_key = self._pick_pos = self.route_key = None
        self.nav.warm()                        # -- nav -- the GPS list knows the new points
        self.version += 1

    def _closed_ahead(self, now, x, z, h, kmh):
        fn = getattr(self.world, "closed_ahead", None)
        if fn is None or kmh < 10 or now - self._shut_t < 1.0:
            return
        self._shut_t = now
        try:
            d = fn(x, z, h)
        except Exception:
            d = None
        if d is not None:
            self._shut_t = now + 59.0          # said once a minute at most
            self.toast("warn", "Road closed ahead", voice="Road closed ahead.")
    # -- map editor --

    def _set_cams(self):
        """6.1: the cameras the HUD draws = the ones CameraWatch watches (evo_rp.active_cameras), none while off."""
        cams = watched_cameras(self.world, self.rules) if self.world is not None and self.on("cameras") else []
        grid = {}
        for cam in cams:
            try:
                grid.setdefault((math.floor(_num(cam["x"]) / 500.0), math.floor(_num(cam["z"]) / 500.0)), []).append(cam)
            except (KeyError, TypeError):
                continue
        self.cam_list, self._cam_grid = cams, grid

    def cams_near(self, x, z, r):
        """The watched cameras within r metres of (x, z): [(dist, cam)], nearest first."""
        n = int(math.ceil(r / 500.0))
        gx, gz = math.floor(x / 500.0), math.floor(z / 500.0)
        out = []
        for dx in range(-n, n + 1):
            for dz in range(-n, n + 1):
                for cam in self._cam_grid.get((gx + dx, gz + dz), ()):
                    d = math.hypot(_num(cam.get("x")) - x, _num(cam.get("z")) - z)
                    if d <= r:
                        out.append((d, cam))
        out.sort(key=lambda t: t[0])
        return out

    def driven(self, x, z, reach=0.0):
        """6.1: on_driven for a point (reach 0: a job stop, a road point), else place_point within reach metres (a
        place, poi or fuel station beside driven road counts, review 20/12). Cached per world + game cells (lists and
        the minimap ask often)."""
        return self.place_at(x, z, reach) is not None

    def place_at(self, x, z, reach=0.0):
        """6.1: where (x, z) is on driven road: (x, z) itself, the nearest driven road point within reach (places), or
        None. Cached like driven()."""
        w = self.world
        if w is None:
            return (_num(x), _num(z))
        data = getattr(w, "data", None)
        raw = data.get("game_cells") if isinstance(data, dict) else None
        key = (id(w), id(raw), len(raw or ()))              # the baked cells (a test may swap them)
        if key != self._driven_key:
            self._driven, self._driven_key = {}, key
        k = (round(_num(x)), round(_num(z)), round(_num(reach)))
        hit = self._driven.get(k)
        if hit is None:
            if len(self._driven) > 5000:
                self._driven.clear()
            if reach > 0:
                p = place_point(w, _num(x), _num(z), _num(reach))
            else:
                p = (_num(x), _num(z)) if on_driven(w, _num(x), _num(z)) else None
            hit = self._driven[k] = p if p is not None else False
        return hit if hit is not False else None

    def place_ok(self, h):
        """6.1: a GPS list item ({"type": place | fuel | poi, "x", "z"}) is beside driven road (PLACE_REACH_M)."""
        h = _dct(h)
        if h.get("x") is None or h.get("z") is None:
            return False
        if self.nav.is_hidden(_num(h["x"]), _num(h["z"])):       # -- nav -- "Can't get there"
            return False
        if h.get("own"):                       # map editor: a point the owner put there himself
            return True
        rule = getattr(self.world, "rule_at", None)          # map editor: a place the owner closed for routes
        if rule is not None and h.get("type") != "fuel" and rule(_num(h["x"]), _num(h["z"])) == "forbid":
            return False
        return self.driven(h["x"], h["z"], PLACE_REACH_M.get(h.get("type") or "poi", PLACE_REACH_M["poi"]))

    def _sync_game_map(self, now, every=15.0):
        """Tester 2 (the owner 20/12 "use the real game map as gps"): the world's driven cells = ONLY the cells shipped with
        the map file (everybody's driving up to the build). Not this session's own driving: the career server builds
        every job (route km, time limit, pay) and the driving course from its copy of the same file, so the app must
        route exactly like it (20/12). Checked every 15 s at most, set again only when the file's cells change."""
        w = self.world
        if w is None or not hasattr(w, "set_game_cells") or now < self._game_at:
            return
        self._game_at = now + every
        base = getattr(w, "data", {}).get("game_cells") or ()
        if len(base) == self._game_n and self._game_w is w:
            return
        self._game_n, self._game_w = len(base), w
        if w.set_game_cells(set(base)):
            self._pick_pos = None                  # the job rows' km from the car: route them again

    def update_me(self, me):
        """The menu's private answer changed: rules, this driver's roleplay block, xp, wallet."""
        rules, mine, xp, money, cur = career_rp(me)
        self.mine, self.xp, self.currency = mine, xp, cur
        if money is not None:
            self.money = money
        self._me62(me)
        self.cond.update(self, me)             # -- condition --
        self._match_voided_fines()
        self._map_sync(me)
        if rules != self.rules_block:
            self.rules_block = rules
            self._set_rules()
        self._plate_rows()
        self.star_box.on_me(me)                # -- stars --
        self.version += 1

    def _me62(self, me):
        """2026-12-20 (6.2): what the minimap, the event-only mode and police2 read of the menu's /api/evo-app/me answer.
        Each piece stays empty until its part is on (a 6.0 / 6.1 website sends none of them)."""
        me = me if isinstance(me, dict) and me.get("known") is True else {}
        pv, feats = _dct(me.get("private")), _dct(me.get("features"))
        fc = _dct(feats.get("challenges"))
        ch = fc if fc.get("enabled") is True and any(k in fc for k in ("going", "points", "next")) else _dct(pv.get("challenges"))
        going = []
        for g in ch.get("going") if isinstance(ch.get("going"), list) else []:
            g = _dct(g)
            t0, t1 = _bx_epoch(g.get("start")), _bx_epoch(g.get("end"))
            if isinstance(g.get("id"), str) and CH_ID_RE.match(g["id"]) and t0 and t1 >= t0 \
                    and all(_whole(g.get(k), -100000, 100000) is not None for k in ("x", "z")):
                going.append({"id": g["id"], "x": float(g["x"]), "z": float(g["z"]), "r": _whole(g.get("r"), 10, 2000) or 100,
                              "t0": t0, "t1": t1, "in": g.get("in") is True})
        self.going = going[:3]
        pts = []
        for p in ch.get("points") if isinstance(ch.get("points"), list) else []:
            p = _dct(p)
            if all(_whole(p.get(k), -100000, 100000) is not None for k in ("x", "z")):
                pts.append({"id": _txt(p.get("id"), 20), "x": float(p["x"]), "z": float(p["z"]), "label": _txt(p.get("label"), 24)})
        self.ch_points = pts[:6]
        crew = _dct(feats.get("crews")) if _dct(feats.get("crews")).get("enabled") is True else {}
        mine = _dct(crew.get("mine")) or _dct(_dct(pv.get("crew")).get("mine")) if crew else {}
        tag = mine.get("tag")
        self.crew_tag = tag.upper() if isinstance(tag, str) and CH_TAG_RE.match(tag) else ""
        self.crew_names = {_txt(m.get("driver"), 40) for m in mine.get("members") or [] if isinstance(m, dict)} - {""}
        acts = _dct(mine.get("v2")).get("acts")
        self.ev_names = {a["id"]: _txt(a.get("title"), 24) for a in acts if isinstance(a, dict)
                         and isinstance(a.get("id"), str)} if isinstance(acts, list) else {}
        # -- property --
        pr = _dct(pv.get("property"))          # the own places (and the crew's), for the GPS list
        self.my_places = [{"type": "home" if q.get("k") == "house" else "crew base" if q.get("k") == "hq" else "business",
                           "name": _txt(q.get("n"), 50), "village": _txt(q.get("v"), 30), "x": float(q["x"]), "z": float(q["z"])}
                          for q in (pr.get("mine") if isinstance(pr.get("mine"), list) else []) + [_dct(pr.get("hq"))]
                          if isinstance(q, dict) and all(isinstance(q.get(k), (int, float)) for k in ("x", "z"))][:5]
        # -- property --
        shop = _dct(pv.get("shop"))
        # -- social --
        if self.soc is not None:
            self.soc.me(pv)
        # -- social --
        self.team.on_me(shop)                  # -- group jobs --
        self.police2 = {k: v for k, v in _dct(shop.get("police2")).items() if k in ("warning", "plates", "price", "fine", "points")}
        self.stop_rules = _dct(shop.get("police_stops"))         # -- police stops --
        self.shop_texts = {k: v for k, v in _dct(shop.get("texts")).items() if k in PILL_TEXTS and isinstance(v, str)}
        pl = _dct(pv.get("plates"))
        fake = _dct(pl.get("fake"))
        self.plates = {"fake": {"name": _txt(fake.get("name"), 48), "since": _txt(str(fake.get("since") or "")[:16], 16)}
                       if fake.get("name") else None,
                       "impounded": [{"name": _txt(x.get("name"), 48), "fee": _whole(x.get("fee"), 0, 10 ** 8),
                                      "at": _txt(str(x.get("at") or "")[:16], 16)} for x in pl.get("impounded") or []
                                     if isinstance(x, dict) and x.get("name")][:20]} if pl else {}
        lic = _dct(_dct(self.mine).get("licence")) if isinstance(self.mine, dict) else {}
        self.lic_zero = lic.get("zero") is True and lic.get("suspended") is not True

    def _plate_rows(self, now=None):
        """2026-12-20 (6.2, police2 P / 4.6): plate checks of the roleplay block (police.plates, newest first), each told
        once while at most 15 minutes old: a catch (with the fine, the fee and the sponsor note) or a clean check, as
        the target or the officer. The officer's share is the bust row of the same moment (a catch counts like a bust,
        K53); without one the toast names no amount."""
        pol = _dct(_dct(self.mine).get("police"))
        rows = pol.get("plates") if isinstance(pol.get("plates"), list) else []
        now = self.clock() if now is None else now
        cur = self.currency
        for r in reversed([r for r in rows[:20] if isinstance(r, dict)]):
            at = _bx_epoch(r.get("at"))
            role, who, car = r.get("role"), _txt(r.get("driver"), 40), _txt(r.get("car"), 48)
            if not at or now - at > PLATE_ROW_S or now - at < -120 or role not in ("officer", "target"):
                continue
            key = "pol:check:%d:%s:%s" % (int(at), role, hashlib.sha1((who + "|" + car).encode("utf-8")).hexdigest()[:8])
            if r.get("caught") is True and role == "target":
                p2 = self.police2
                fine = (f", fine {fmt_eur(p2['fine'], cur)}" if _whole(p2.get("fine"), 1, 10 ** 8) else "") + \
                    (f", {_int(p2['points'])} licence point{'' if _int(p2['points']) == 1 else 's'}"
                     if _whole(p2.get("points"), 1, 100) else "")
                fee = next((x["fee"] for x in _dct(self.plates).get("impounded") or [] if x["name"] == car and x["fee"]), None)
                text = PLATE_TARGET_CAUGHT.format(car=car or "car", fine=fine) + \
                    PLATE_GET_BACK.format(fee=f" for {fmt_eur(fee, cur)}" if fee else "")
            elif r.get("caught") is True:
                pay = next((b.get("pay") for b in pol.get("recent") or [] if isinstance(b, dict) and b.get("at") == r.get("at")
                            and _txt(b.get("driver"), 40) == who and _whole(b.get("pay"), 1, 10 ** 8)), None)
                text = PLATE_OFFICER_CAUGHT.format(driver=who or "the driver",
                                                   share=f" Your share: {fmt_eur(pay, cur)}." if pay else "")
            elif role == "target":
                text = PLATE_TARGET_CLEAN
            else:
                text = PLATE_OFFICER_CLEAN.format(driver=who or "the driver")
            self.toast62("money", text, key)

    def _map_sync(self, me):
        """2026-12-20 (6.1, contract 3 / review F1): which of the squares the website took did the career keep? The
        app cannot see the career's list (the website leaves "list" out of /api/evo-app/me), so a counted square the
        website took waits in cells.hold: out of cells.mine (not counted as driven here) and never sent twice. When
        the career's own count (private roleplay map.cells) grows by n, the n oldest held squares taken before that
        export are confirmed into mine (the career keeps the first new squares of a day). A square still held a day
        after it was taken, on the export's clock (data_age_s), was not kept: it can be driven and sent again. Should
        the website ever send the list, the list decides (exact). Off by up to one hand-over's worth when the career
        cuts a batch at its daily cap (it keeps the counted squares first, then in id order, not the oldest; 6.1 r3:
        the website names the cut ones in its next pos answer's "cells_refused", which frees them, on_pos).
        2026-12-20 (6.1, review of round 2): the 6.1 engine sends that list as its "kept" bitmap (_career_cells); when
        it is over the same counted set as ours, it decides exactly, like the list. A 6.0 engine: the count as above."""
        if not isinstance(me, dict) or me.get("known") is not True:
            return
        now = self.clock()
        t_exp = now - min(7 * 86400.0, max(0.0, _num(me.get("data_age_s"), 0.0)))
        hold = self.cells.hold
        n0 = len(hold)
        mp = _dct(_dct(self.mine).get("map"))
        k = mp.get("cells")
        if isinstance(k, int) and not isinstance(k, bool) and k >= 0:
            ours = self.cells.counted_mine() + len(hold) if self.counted else None    # (the map is loaded)
            lst = mp["list"] if isinstance(mp.get("list"), list) else self._career_cells(mp)
            if lst is not None:
                self.cells.confirm(cells=[c for c in lst if isinstance(c, str)])
            elif self._kc is None or (ours is not None and k >= ours):
                self.cells.confirm(len(hold), t_exp)   # the first count seen, or the career has at least all of ours
            elif k > self._kc:                         # (a new PC / a lost rp_state.json: never "drive it again")
                self.cells.confirm(k - self._kc, t_exp)
            self._kc = k
        gone = self.cells.release(t_exp - CELL_CONFIRM_S)
        if gone:
            self.toast("info", f"{len(gone)} map square{'s' if len(gone) != 1 else ''} the career did not keep: drive "
                               f"{'them' if len(gone) != 1 else 'it'} again to count")
        if len(hold) != n0:
            self.dirty = True

    def _career_cells(self, mp):
        """2026-12-20 (6.1, review of round 2): the counted cells the career kept, from the engine's private map block:
        "kept" = a bitmap over the counted cells in sorted() order (bit i in byte i >> 3, value 1 << (i & 7); base64,
        evo_career.rp_kept_bits) and "kept_of" = the first 12 hex of sha256 of those ids joined by newlines
        (evo_career.rp_kept_of). -> a set, or None (no bitmap, the map not loaded, another counted set, a broken
        bitmap): then the count decides (_map_sync)."""
        kept, of = mp.get("kept"), mp.get("kept_of")
        if not isinstance(kept, str) or not isinstance(of, str) or not of or not self.counted:
            return None
        ix = self._kept_ix
        if ix is None or ix[0] is not self.counted:
            order = sorted(self.counted)
            of_ours = hashlib.sha256("\n".join(order).encode("utf-8")).hexdigest()[:12]
            ix = self._kept_ix = (self.counted, order, of_ours)
        order = ix[1]
        if of != ix[2]:
            return None
        if not kept:
            return set()
        try:
            b = base64.b64decode(kept, validate=True)
        except (ValueError, TypeError):
            return None
        if len(b) != (len(order) + 7) >> 3:
            return None
        return {x for i, x in enumerate(order) if b[i >> 3] >> (i & 7) & 1}

    def _set_rules(self):
        blk = self.rules_block
        # the website's rules when it sends them switched on; switched off (or none sent) = evo_rp's numbers with every
        # part on, as practice: nothing is sent while the website's roleplay is off
        self.practice = blk is not None and blk.get("enabled") is not True
        src = blk if blk is not None and not self.practice else LOCAL_RULES
        self.rules = R.rules(src, self.day)
        self.rules_src = "website" if src is blk else "app"
        self.duty.cfg = self.rules
        self.tank.cfg = self.rules
        if self.world is not None:
            self.cams = R.CameraWatch(self.world, self.rules)
            self._set_cams()
        self.course = None
        self.board_key = None                  # rebuild the board

    def on_pos(self, status, j, cells):
        """One answer of POST /api/evo-app/pos (main thread)."""
        if status == 200 and isinstance(j, dict) and j.get("ok") is True:
            me = _dct(j.get("me"))
            self.server_me = me
            self.star_box.on_clock(j.get("server_time"))       # -- stars --
            key = me.get("driver_key")
            self.driver_key = key if isinstance(key, str) and re.match(r"^[0-9a-f]{1,64}$", key) else \
                (self.driver_key if self.driver_key else "")
            self.others = [o for o in (j.get("live") or []) if isinstance(o, dict)][:60]
            self.wanted_list = [o for o in (j.get("wanted") or []) if isinstance(o, dict)][:60]
            # 2026-12-20 (6.2): the car link, the realism bonus and the live event of this answer (each missing while
            # its part is off: the pill hides). An event-only answer may carry ch_live outside "me".
            car = _clean_car(me.get("car")) if self.share else None
            real = _clean_real(me.get("real")) if self.share else None
            live = _clean_ch_live(me["ch_live"] if "ch_live" in me else j.get("ch_live"))
            if (car, real, live) != (self.car, self.real, self.ch_live):
                self.car, self.real, self.ch_live = car, real, live
                self.version += 1
            self.car_t = self.live_t = self.clock()
            # -- social --
            if self.soc is not None:
                try:
                    self.soc.on_answer(j)
                except Exception as e:         # the rest of the answer (duty, map squares) never depends on it
                    print(f"\n  [roleplay] messages: {e!r}")
            # -- social --
            self.team.on_pos(j, self.car_t)    # -- group jobs --
            if me.get("duty_refused") and self.duty.on:
                self.duty.on, self.duty.reason = False, _txt(me.get("duty_refused"), 100)
                self.toast("err", f"Police duty refused: {self.duty.reason}")
            self._update_check(j)
            sent = set(cells or ())            # review 20/12: squares the website did not take are not ours: drive
            rf = j.get("cells_refused")        # them again. 6.1 (contract 3): also a square it took earlier and still
            hold = self.cells.hold             # waiting for the career (the website may report the career's refusals)
            rf = rf[:20000] if isinstance(rf, list) else []
            # 2026-12-20 (6.1 r3, contract B): every square it names is free again at once: one of this post, one still
            # waiting for the career (hold), or a counted one an earlier count already moved into mine (the career cut
            # it at its day's cap after all). An uncounted one stays (never counted anyway: not sent again for
            # nothing); one driven again since and queued (pending) goes with its own post.
            mine, counted = self.cells.mine, self.cells.counted
            queued = set(self.cells.pending) if rf else ()
            refused = [c for c in rf if isinstance(c, str) and
                       (c in sent or c in hold or (c in mine and c in counted and c not in queued))]
            self._unmark(refused)
            gone = set(refused)
            self.cells.held([c for c in sent if c not in gone], self.clock())    # 6.1: wait for the career's count
            for c in sent:
                self._cell_t.pop(c, None)
            if sent or refused:
                self.dirty = True
        elif status == 400:
            self._unmark(cells)                # out of shape: never sent again (driving there again counts them)
        elif cells:
            self.cells.give_back(cells)
        self.version += 1

    def _unmark(self, cells):
        self.cells.drop(cells)                 # 6.1: out of mine and of the career's wait list (hold)
        for c in cells or ():
            self._cell_t.pop(c, None)

    def _update_check(self, j):
        """2026-12-20 (6.1 r3, contract D): a pos answer with status "update the app" (the website saw a job without a
        job id: an old app build; it keeps saying so) -> its words ("update") once a session as a toast, and
        UPDATE_LINE in the status line while its answers still say so."""
        if j.get("status") == "update the app":
            text = _txt(j.get("update"), 300) or UPDATE_LINE
            self.update_text = text[:1].upper() + text[1:]
            if not self._update_said:
                self._update_said = True
                self.toast("err", self.update_text, n=300)
        else:
            self.update_text = ""

    def on_bust(self, status, j, target):
        j = _dct(j)
        if status == 200 and j.get("ok") is True:
            it = _dct(j.get("item"))
            res = _txt(it.get("result"), 100)
            self.toast("ok" if it.get("status") != "failed" else "err", f"Bust {target}: {res or it.get('status') or 'sent'}",
                       voice="Bust sent to the station.")
        elif status is None:
            self.toast("err", "Bust: chilleddvs.com unreachable")
        else:
            self.toast("err", f"Bust refused: {_txt(j.get('error'), 100) or status}")

    def settle(self, rows):
        """Match the menu's sent list (cid, state, result) to the roleplay actions waiting on the career.
        2026-12-20 (6.1, contract 1): only "done" and "failed" (a definitive refusal, with the website's words) end
        one. Every other state waits: "sending", "queued", "sent" and "retry" (no answer, a 429 or a 5xx: the menu
        sends it again with the same id, also after a restart), so a job stays done here and is never shown failed."""
        by = {r.get("cid"): r for r in rows or [] if isinstance(r, dict)}
        now = self.clock()
        for cid, meta in list(self.pending.items()):
            r = by.get(cid)
            if r is None:
                if now - _num(meta.get("at"), now) > PENDING_LOST_S:
                    del self.pending[cid]
                    self.dirty = True
                continue
            if r.get("state") == "done":
                del self.pending[cid]
                self._done(meta, _txt(r.get("result"), 120))
            elif r.get("state") == "failed":
                del self.pending[cid]
                self._failed(meta, _txt(r.get("result"), 120), cid)

    def claim_waiting(self, job_id):
        """6.1: the claim of this job still waits for the career (Jobs shows "waiting", not "done")."""
        return any(m.get("kind") == "job" and m.get("job_id") == job_id for m in self.pending.values())

    def _done(self, meta, result):
        k = meta.get("kind")
        if k == "fuel":
            self.toast("ok", f"Refuel charged: {result or str(round(_num(meta.get('litres')), 1)) + ' L'}")
        elif k == "course":
            self.toast("ok", f"Licence course passed: {result}", voice="Licence course passed.")
        elif k == "job":
            self.voice.say("Job paid.", now=self.clock())
        # -- ring --
        elif k == "ring":
            self.toast("ok", result or "Lap counted")
        # -- ring --
        self.dirty = True
        self.version += 1

    def _failed(self, meta, result, cid=None):
        """A definitive refusal (6.1, contract 1: never a transport failure, the menu keeps sending those): the career's
        words. A refused job is open again (unless the career says it was paid already), a refused fine stops counting
        for the stars and the licence estimate here."""
        k = meta.get("kind")
        why = re.sub(r"^(job not paid|refused)\s*:\s*", "", result or "", flags=re.I) or "refused"
        if k == "cruise":                      # -- speed rules --
            self.cruise.refused(self, meta, why, self.clock())
        elif k == "fuel":
            self.toast("err", f"Refuel not charged: {why}")
        elif k == "job":
            if "already" not in why.lower():
                self.done.get(meta.get("day") or self.day, set()).discard(meta.get("job_id"))
            self.toast("err", f"Job not paid: {why}", voice="The career did not pay that job.")
        elif k == "course":
            self.toast("err", f"Licence course not passed: {why}")
        # -- ring --
        elif k == "ring":
            self.toast("err", why)
        # -- ring --
        elif k == "fine":
            for f in self.fines:
                if cid and f.get("cid") == cid:
                    f["voided"] = True
            self.toast("info", f"Speed camera fine not booked: {why}")
        if k in ("fuel", "course"):
            self.voice.say("The career refused it.", now=self.clock())
        self.dirty = True
        self.version += 1

    # -- telemetry
    # -- where --
    def set_elsewhere(self, on):
        """On somebody else's Eifel server the GPS and the map work, a job never pays: said once per visit."""
        on = bool(on)
        if on and not self.elsewhere and not self.where_said:
            self.where_said = True
            self.toast("warn", evo_where.TEXT)
        if on != self.elsewhere:
            self.elsewhere = on
            self.version += 1

    def pays_nowhere(self):
        """Stop a job here? Only when the name in the game is the career's name: a name the server list may write in
        another way is told, never stopped."""
        name = evo_where.norm(self.c.get("driver_name"))
        return self.elsewhere and bool(name) and self.server_me.get("known") is True \
            and name == evo_where.norm(self.server_me.get("name"))
    # -- where --

    def set_away(self, away, now=None):
        """2026-12-20 (6.1, review ZC-01): the game left (True) or came back to (False) the Eifel free roam (EifelGate).
        Away, feed() runs nothing: no tank, fines, map squares, job, course or nudge and no position posts. On every
        change the tank's baseline is read again (another session's fuel is never a refill), the map squares, the
        cameras, the job and the course start a new stretch (no teleport, no km, no checkpoint across the gap). A job
        is paused, never failed for it: its clocks are the career's wall clock and keep running. Leaving shows one
        toast. -> True when it changed."""
        away = bool(away)
        if away == self.away:
            return False
        self.away = away
        self.tank = R.FuelWatch(self.rules, getattr(self.world, "base", self.world))       # map editor: the plain map
        self._low_fuel = self._was_empty = False
        self.cells.lift()
        self.prev_xz = None
        if self.cams is not None:
            self.cams.reset()
        if self.run is not None and not self.run.finished and hasattr(self.run, "gap"):
            self.run.gap()
        if self.course_run is not None and hasattr(self.course_run, "gap"):
            self.course_run.gap()
        self.limit, self.cam_ahead, self.avg = None, None, []
        self.signs.clear()                     # -- speed rules --
        if away:
            self.sample, self.live = None, False            # no Eifel position from another track
            self.others, self.wanted_list = [], []          # nobody near you to show or bust (no posts while away)
            self.toast("warn", AWAY_TEXT)
        self.version += 1
        return True

    # -- speed traps --
    def _trap(self, now, x, z, kmh):
        """2026-12-23 (7.4, evo_traps): the speed at a trap; a pass on our own server goes to the website a bit later."""
        hit = self.gun.feed(now, x, z, kmh)
        if hit is None:
            return
        self.toast("info", self.gun.text(*hit))
        if self.act is not None and not self.practice and not self.elsewhere:
            self.gun.queue(now, *hit)

    def on_trap(self, status, j, w):
        t = self.gun.answer(self.clock(), w, status, j)
        if t is not None:
            self.toast(*t)
    # -- speed traps --

    def feed(self, s, live=True):
        """One telemetry sample (or None) at ~10 Hz."""
        self._drain()
        now = s["t"] if s else self.clock()
        self._day_check(now)
        self.cruise.tick(self, now)            # -- speed rules --
        if self.away:                          # 6.1 (ZC-01): not on the Eifel free roam: nothing runs or is sent
            self.live = False
            self._save_maybe(now)              # (answers that still come in are kept)
            return
        self.live = bool(live and s)
        if s is None:
            if self.run is not None and not self.run.finished:
                self._job_events(self.run.tick(now), now)
            return
        self.sample = s
        if not self.live:
            return
        if not self.share:                     # 2026-12-20 (6.2): Share my drive off: the sample only (the event-only
            return                             # mode's distance): no squares, fuel, cameras, jobs or duty
        x, z, kmh, h = s["x"], s["z"], s["kmh"], s["h"]
        jump = self.prev_xz is not None and math.hypot(x - self.prev_xz[0], z - self.prev_xz[1]) > 400
        self.prev_xz = (x, z)
        if jump:
            self.nav.landed(x, z)              # -- nav -- the game put the car here: a teleport point
        self.cond.feed(self, s, now)           # -- condition --
        self._trap(now, x, z, kmh)             # -- speed traps --
        self._sync_game_map(now)
        if self.on("fuel"):                    # the GAME's tank: a refill seen here is charged by the career (rp_fuel)
            for ev in self.tank.feed(now, s.get("fuel_l"), kmh, s.get("car") or "", x, z, s.get("fuel_frac")):
                self._refuel(ev, now)
            pct = self.tank.pct
            if self.tank.empty and not self._was_empty:
                self.toast("err", "Out of fuel: get to a petrol station (F7 > Driver > Fuel shows the nearest)",
                           voice="You are out of fuel.")
            elif pct is not None and pct < LOW_FUEL_PCT and not self._low_fuel:
                ns = self.nearest_station()
                self.toast("warn", "Low fuel" + (f": nearest petrol station {fmt_dist(ns['dist'])}" if ns else ""),
                           voice="Low fuel.")
            self._was_empty = self.tank.empty
            self._low_fuel = pct is not None and pct < LOW_FUEL_PCT + (5 if self._low_fuel else 0)
            if now - self._refuel_retry_t >= 30.0:
                self._refuel_retry_t = now
                for r in self.refuels:
                    if not r.get("sent") and not r.get("practice") and now - _num(r.get("t")) < 86400:
                        self._send_refuel(r)
        if self.world is None:
            return
        if jump:
            self.cells.lift()
        new = [] if self.cruise.on else self.cells.visit(x, z)      # speed rules: no new squares while cruising
        if new:
            for cid in new:
                self._cell_t[cid] = now
            self.dirty = True
        if now - self.limit_t >= LIMIT_S:
            self.limit_t = now
            try:
                self.limit = self.world.limit_at(x, z, h)
            except Exception:
                self.limit = None
        self._closed_ahead(now, x, z, h, kmh)              # map editor
        if self.cams is not None and self.rules_on and not self.cruise.on:        # 2026-12-20 (6.2): no cameras with Realism rules off
            for ev in self.cams.feed(now, x, z, kmh, h):
                self._fine(ev, now)
            self._camera_ahead(now, x, z, h)
            a = self.cam_ahead
            if a and _num(a.get("limit")) > 0 and (self.limit is None or _num(a["limit"]) < _num(self.limit)):
                self.limit = int(_num(a["limit"]))         # E2E 20/12: the map says 100 at many 50 cameras: show what fines
            self.avg = self.cams.average_status(now)
        # -- speed rules --
        if self.limit_t == now:
            try:
                self.signs.tick(self, x, z, h, kmh)
            except Exception:                  # a sign less, never a stopped feed
                self.signs.clear()
        # -- speed rules --
        if self.run is not None and not self.run.finished:
            # the game's tank: running dry just stops the car, the job fails by its time limit (DESIGN.md 3.2)
            self._job_events(self.run.feed(now, x, z, kmh, h, fuel=None), now)
        self._course(now, x, z, kmh, h)
        self._wash(now, x, z, kmh)
        if self.cabin is not None:             # -- passengers --
            self.cabin.tick(now, s)
        self._session_nudge(now, x, z)
        self.star_box.feed(now)                # -- stars --
        if now - self._duty_t >= 1.0:
            self._duty_t = now
            for ev in self.duty.check(self.locked(), self.wanted(now), self.xp):     # 6.2: the career's lock only
                self.toast("err", f"Police duty ended: {ev.get('reason')}", voice="Police duty ended.")
        self._nav(now, x, z, h, kmh)
        self._save_maybe(now)

    def _drain(self):
        while True:
            try:
                kind, key, val = self._inbox.get_nowait()
            except queue.Empty:
                return
            if kind == "board" and key == self.board_key:
                self.board, self.board_busy = self.nav.jobs(val), False       # -- nav --
                self.version += 1
            elif kind == "board":
                self.board_busy = False
            elif kind == "pick":
                self._pick_busy = False
                self._pick_pos = key
                self._pick_km.update({k: v for k, v in (val or {}).items() if v is not None})
                self.version += 1
            elif kind == "route":
                self.route_busy = False
                if key == self.route_key:
                    self.route, self.prog = val, None
                    self.said = {k for k in self.said if k[0] == key}
                    self.version += 1
                    if val is None:            # -- nav --
                        self.nav.no_route(key)
            elif kind == "call":               # -- nav -- a background answer of evo_nav
                val()

    def _day_check(self, now):
        day = R.brussels_time(now)[0]
        if day != self.day:
            self.day = day
            self._set_rules()
            self.done = {d: v for d, v in self.done.items() if d >= self._yesterday()}
            self.version += 1

    # -- the board
    def board_wanted(self):
        """(key) of the board to show: rules + day + driver key; None while it cannot be made yet."""
        if self.world is None or not self.on("jobs"):
            return None
        if self.driver_key is None and self.can_send():
            return None                        # signed in: wait for the website's jobs key (the career's job ids)
        return (self.day, self.driver_key or "", id(self.rules))

    def refresh_board(self):
        key = self.board_wanted()
        if key is None or key == self.board_key or self.board_busy:
            return
        self.board_key, self.board_busy = key, True
        world, rules, day, dk = self.world, self.rules, self.day, key[1]

        def work():
            try:
                jobs = R.make_jobs(world, rules, day, dk, routes=True)
                jobs = jobs + MS.trusted_jobs(R, world, rules, day, dk)      # -- missions --
            except Exception:
                jobs = []
            # -- map editor --
            if ME is not None:                 # no jobs to closed or forbidden places, wanted places first
                try:
                    jobs = ME.filter_jobs(world, jobs)
                except Exception:
                    pass
            # -- map editor --
            self._inbox.put(("board", key, jobs))
        self.bg(work)

    def _session_nudge(self, now, x, z):
        """Research 20/12 (what players want most: something to do every session, the first hour made easy): once per
        app start, NUDGE_AFTER_S into driving, how many jobs are open and the nearest one with its pay. Never while a
        job runs, never with jobs off."""
        if self._nudged:
            return
        if self.run is not None and not self.run.finished or not self.on("jobs"):
            self._nudged = True
            return
        if self._live_since is None:
            self._live_since = now
        if now - self._live_since < NUDGE_AFTER_S or not self.board:
            return
        self._nudged = True
        done = self.done_today()
        open_jobs = [j for j in self.board if isinstance(j.get("pickup"), dict) and j.get("id") not in done
                     and (not j.get("trusted") or self.trusted_open())                    # -- missions --
                     and self.job_driven(j)]                # 6.1: only jobs whose stops are all on driven road
        if not open_jobs:
            return

        def far(j):
            return math.hypot(_num(j["pickup"].get("x")) - x, _num(j["pickup"].get("z")) - z)
        j = min(open_jobs, key=far)
        d = far(j)
        n = len(open_jobs)
        self.toast("info", f"{n} job{'s' if n != 1 else ''} open today. Nearest: {_txt(j.get('title'), 50)}, "
                   f"{fmt_eur(j.get('base_pay'), self.currency)}, about {d / 1000.0:.1f} km from you. F7 > Drive > Jobs",
                   voice=f"{n} job{'s' if n != 1 else ''} open today. The nearest is {say_far(d)} away.")   # 6.1: ZC-11

    def job_driven(self, job):
        """6.1: every stop of the job (pickup + drops) is on driven road (on_driven)."""
        stops = [job.get("pickup")] + list(job.get("drops") or [])
        return all(isinstance(s, dict) and self.driven(s.get("x"), s.get("z")) for s in stops)

    # -- missions --
    def clean_card(self):
        """The driver's clean record as the career sent it; {} while off."""
        return MS.app_card(self.mine)

    def trusted_open(self):
        return self.clean_card().get("open") is True
    # -- missions --

    def done_today(self):
        return self.done.get(self.day, set())

    def suspended(self):
        n = mine_numbers(self.mine)
        if self.mine and (n["suspended"] or n["points"] is not None):
            return n["suspended"]
        if not self.on("licence"):
            return False
        return self.local_licence().suspended

    def _match_voided_fines(self):
        """a tester 20/12: the career voids camera fines from inside an EVO event (roads closed). Its fine log says
        which ("voided": "event"); this session's own copy of such a fine (same camera, within 5 min) stops counting
        for the wanted stars and the licence estimate, with one toast.
        2026-12-20 (6.2, police2 W / F, 4.6): also "warning" (the first flash of a session: no fine) and "plate" (a
        fake plate the camera could not read), each with its own toast for the app's queue (kind money). The fine
        log's times are the career's (Brussels) clock; a 6.1 time read by this PC's clock still matches (the old way)."""
        recent = _dct(_dct(self.mine).get("fines")).get("recent")
        for v in recent if isinstance(recent, list) else []:
            v = _dct(v)
            why = v.get("voided")
            if why not in ("event", "warning", "plate"):
                continue
            ats = {a for a in (_bx_epoch(v.get("at")), _ts_epoch(v.get("at"))) if a}
            for f in self.fines:
                if not f.get("voided") and f.get("cam") == v.get("cam") and any(abs(_num(f.get("t")) - a) <= 300 for a in ats):
                    t = int(_num(f.get("t")))
                    if why == "event":
                        f["voided"] = True
                        self.toast("ok", EVENT_VOID_TOAST, "Fine refunded.", "voided-%s" % t)
                    else:
                        f["voided"] = why
                        spd = int(math.floor(_num(v.get("speed"), _num(f.get("speed")))))
                        lim = _int(v.get("limit")) or _int(f.get("limit"))
                        self.toast62("money", (WARN_TOAST if why == "warning" else PLATE_VOID_TOAST).format(speed=spd, limit=lim),
                                     ("pol:warn:%d" if why == "warning" else "pol:plate:%d") % t)
                    self.version += 1
                    break

    def local_licence(self):
        ev = [{"day": R.brussels_time(_num(f.get("t")))[0], "kind": "fine", "points": _int(f.get("points"))}
              for f in self.fines if not f.get("voided")]
        return R.Licence.from_events(ev, self.rules, self.day)

    def licence(self):
        """{points, max, suspended, src}: the career's numbers when it sends them, else this session's estimate."""
        n = mine_numbers(self.mine)
        if n["points"] is not None or n["suspended"]:
            mx = n["max"] or _int(self.rules["licence"].get("points"), 12)
            return {"points": n["points"] or 0, "max": mx, "suspended": n["suspended"], "src": "career"}
        lic = self.local_licence()
        return {"points": lic.points_on(self.day), "max": lic.max, "suspended": lic.suspended, "src": "app"}

    def own_wanted(self, now=None):
        """Stars from this app's own camera fines only, counted after the career's last bust of this driver. This is
        what the position feed reports (review 20/12: never the website's echo, or the stars never fade)."""
        now = self.clock() if now is None else now
        fines, since = self.own_fines()
        return R.wanted_level(fines, now, self.rules, since=since)

    def own_fines(self):
        """-- stars -- (this app's fines that count, the career's last bust or payment on this PC's clock or None)."""
        since = _dct(_dct(self.mine).get("police")).get("busted_last")
        since = _num(since) - self.star_box.off if isinstance(since, (int, float)) and not isinstance(since, bool) else None
        return [{"t": f["t"], "over": f["over"]} for f in self.fines if "over" in f and not f.get("voided")], since

    def wanted(self, now=None):
        """The stars shown and used for duty: the app's own (fresh fines) or the career's, whichever is higher."""
        # -- stars -- with the career's fade times the count drops here at the right second, not at its next answer
        fd = self.star_box.career_fades(self.clock() if now is None else now)
        n = mine_numbers(self.mine)
        return max(self.own_wanted(now), len(fd) if fd is not None else n["wanted"] or 0)

    def map_pct(self):
        """Map driven as shown: the career's number when the website sent one (what the titles pay on), else the
        app's own count (practice / offline). Review 20/12: the two differ when squares were refused or lost."""
        n = mine_numbers(self.mine).get("map_pct")
        if n is not None and n >= 0:
            return n
        if self.cells.hold:                    # 6.1: squares the website took, still waiting for the career's count
            return R.map_pct(self.cells.mine | set(self.cells.hold), self.counted)
        return self.cells.pct()

    # -- jobs
    def job_by_id(self, job_id):
        return next((j for j in self.board if j.get("id") == job_id), None)

    def accept(self, job_id, now=None):
        now = self.clock() if now is None else now
        why = self.cruise.blocks_jobs(self, now)          # -- speed rules --
        if why:
            return self._no(why)
        if not self.on("jobs"):
            return self._no("jobs are not open on this server")
        if self.world is None:
            return self._no("the map is still loading")
        if self.away:                          # 6.1 (ZC-01)
            return self._no("roleplay is paused: jobs run on the ChilledDVS Eifel free roam")
        if self.pays_nowhere():                # -- where --
            return self._no(evo_where.NO_JOB)
        if self.run is not None and not self.run.finished:
            return self._no("finish or cancel your job first")
        if self.course_run is not None or self.course_armed:
            return self._no("finish or cancel the licence course first")
        if self.team.block():                  # -- group jobs --
            return self._no(self.team.block())
        if self.locked():                      # 2026-12-20 (6.2): the career's answer only, never this app's estimate
            return self._no("your licence is suspended: pass the course first (Licence)")
        # -- condition --
        why = self.cond.refuse(self)
        if why:
            return self._no(why)
        # -- condition --
        job = self.job_by_id(job_id)
        if job is None:
            return self._no("that job is not on today's board")
        if job_id in self.done_today():
            return self._no("you did that job already today")
        if job.get("trusted") and not self.trusted_open():      # -- missions --
            return self._no(MS.lock_text(self.clean_card()).replace("these", "trusted jobs"))
        if not R.job_open(job, now, self.rules):
            return self._no("night fares run 20:00-06:00, day fares 06:00-20:00 (Brussels time)")
        if job.get("kind") == "convoy" and not R.valid_group_code(self.group):
            return self._no("make a convoy code first (or join a friend's): your group shares it")
        self.job, self.run = job, NJ.run_for(job, self.rules, t0=now, world=self.world)     # -- newjobs --
        self.job_group = self.group if job.get("kind") == "convoy" else ""
        self.last_job = None
        p = job["pickup"]
        self.toast("ok", f"Job accepted: {job.get('title')}", voice=f"Job accepted. Drive to the pickup: {p.get('label')}.")
        return True, ""

    def cancel_job(self, now=None):
        now = self.clock() if now is None else now
        if self.run is None or self.run.finished:
            return False
        self.run.cancel(now)
        self.last_job = (self.job, self.run.result(), now)
        self.job, self.run = None, None
        self.toast("warn", "Job cancelled", voice="Job cancelled.")
        return True

    def _no(self, why):
        self.toast("err", why[0].upper() + why[1:])
        return False, why

    def _job_events(self, evs, now):
        for ev in evs or []:
            k = ev.get("ev")
            job = self.job
            if job is None:
                return
            if self.cabin is not None and self.cabin.event(ev, now):       # -- passengers -- (said there)
                continue
            if NJ.is_trade(job) and NJ.on_event(self, ev, now):
                continue                       # -- newjobs -- said in the trade's own words
            if k == "waiting":
                self.toast("info", "Stopped at the stop: hold still a moment")
            elif k == "picked_up":
                if job.get("kind") == "taxi" and self.car_dirty:      # 20/12 taxi 2.0
                    self.run.star_cap = max(1, _int(self.rules["jobs"]["comfort"].get("dirty_max_stars"), 2))
                    self.toast("warn", f"The car is dirty: max {self.run.star_cap} stars. Wash it at a fuel station",
                               voice="Ew. This car is dirty.")
                nxt = self.run.target()
                what = "Passenger on board" if job.get("kind") == "taxi" else "Loaded"
                self.toast("ok", f"{what}. Next: {nxt['label'] if nxt else 'done'}",
                           voice=f"{what}. Next stop: {nxt['label']}." if nxt else f"{what}.")
            elif k == "dropped":
                nxt = self.run.target()
                if nxt:
                    self.toast("ok", f"Stop {ev.get('stop')} done. Next: {nxt['label']}", voice=f"Delivered. Next stop: {nxt['label']}.")
            elif k == "done":
                res = self.run.result()
                payload = R.job_action(job, res, self.job_group or None)
                cid = self.send("rp_job", payload, f"Job: {_txt(job.get('title'), 44)}",
                                {"kind": "job", "job_id": job["id"], "day": self.day})
                self.done.setdefault(self.day, set()).add(job["id"])
                est = self.pay_estimate(job, res)
                self.toast("ok", f"Job done: about {fmt_eur(est, self.currency)}" + (self.held_note() if cid else " (practice: not sent)"),
                           voice="Job done. Well driven.")
                self.last_job = (job, res, now)
                self.job, self.run = None, None
                self.dirty = True
                self._save_maybe(now, force=True)
            elif k == "failed":
                why = FAIL_TEXT.get(ev.get("reason"), _txt(ev.get("reason"), 40))
                self.toast("err", f"Job failed: {why}", voice=f"Job failed: {why}.")
                self.last_job = (job, self.run.result(), now)
                self.job, self.run = None, None
            elif k == "speeding" and job.get("kind") == "taxi":
                self.toast("warn", "Your passenger asks you to slow down", voice="Your passenger asks you to slow down.",
                           key="taxi-speed", every=20)
            elif k == "sick" and job.get("kind") == "taxi":           # 20/12 taxi 2.0
                self.car_dirty, self.dirty = True, True
                self._harsh_t = now
                self.toast("err", "Your passenger got sick in the car! 1 star. Wash the car at a fuel station",
                           voice="Oh no. Your passenger got sick. You need a car wash.")
            elif k == "harsh" and job.get("kind") == "taxi" and now - self._harsh_t > 15:
                self._harsh_t = now
                lines = TAXI_LINES_HARSH.get(ev.get("kind")) or TAXI_LINES_HARSH["brake"]
                line = lines[self.run.harsh % len(lines)]
                self.toast("warn", f"Passenger: \u201c{line}\u201d", voice=line + ".")

    def pay_estimate(self, job, res=None):
        res = dict(res or {}, status="done")
        if NJ.is_trade(job):                   # -- newjobs -- the career's count sets the level
            res["trade_done"] = NJ.done_n(self.mine, job["kind"])
        try:
            if job.get("trusted"):             # -- missions -- its own numbers
                return R.pay_for(job, res, MS.trusted_rules(R, self.rules, job["day"], self.rules["trusted"]))
            return R.pay_for(job, res, self.rules)
        except Exception:
            return _int(job.get("base_pay"))

    def make_group(self):
        self.group = R.make_group_code(os.urandom(4))
        self.dirty = True
        self.toast("ok", f"Convoy code {self.group}: give it to your group")
        return self.group

    def join_group(self, code):
        code = re.sub(r"\s+", "", str(code or "")).upper()
        if not R.valid_group_code(code):
            return self._no("a convoy code is 4 letters or digits (no 0, O, 1 or I)")
        self.group = code
        self.dirty = True
        self.toast("ok", f"Convoy code {code}")
        return True, ""

    # -- cameras + fines
    def _fine(self, ev, now):
        info = R.fine_info(ev.get("over"), self.rules)
        # review 20/12: the speed goes out with the camera's 1 decimal (55.3 in a 50 zone with 5 tolerance is a fine on
        # both sides; a whole number would make it 55 and the career would refuse what the app showed)
        f = {"t": now, "cam": str(ev.get("cam_id")), "kind": ev.get("kind") or "fixed", "speed": round(_num(ev.get("speed")), 1),
             "limit": _int(ev.get("limit")), "over": _int(ev.get("over")), "money": info["money"], "points": info["points"],
             "wanted": info["wanted"]}
        cid = self.send("rp_fine", dict({"cam_id": f["cam"], "kind": f["kind"], "speed": f["speed"], "limit": f["limit"]},
                                        **({"rev": self.edits_rev} if self.edits_rev else {})),      # map editor
                        f"Speed camera {f['limit']} km/h", {"kind": "fine", "t": now}) if self.on("cameras") else None
        f["sent"] = bool(cid)
        if cid:
            f["cid"] = cid                     # 6.1: a refusal of the career voids this fine here (_failed)
        self.fines.append(f)
        del self.fines[:-50]
        what = "Average speed check" if f["kind"] == "average" else "Speed camera"
        shown = int(math.floor(f["speed"]))
        self.toast("err", f"{what}: {shown} in a {f['limit']} zone, fine about {fmt_eur(f['money'], self.currency)}"
                   + (f", {f['points']} point{'s' if f['points'] != 1 else ''}" if f["points"] else "")
                   + (self.held_note() if cid else " (practice)"), voice=f"Flash! {shown} in a {f['limit']} zone.")
        self.dirty = True

    def cam_warn_m(self, kmh=None):
        """6.1: the camera warning distance: 300 m, or 10 s ahead at the current speed (up to 500 m)."""
        if kmh is None:
            kmh = self.sample["kmh"] if self.sample else 0.0
        return max(CAM_WARN_M, min(CAM_WARN_MAX_M, _num(kmh) / 3.6 * CAM_WARN_S))

    def _camera_ahead(self, now, x, z, h):
        self.nav.brake_check(now, x, z, h)     # -- nav --
        try:
            a = self.cams.ahead(x, z, h, self.cam_warn_m())
        except Exception:
            a = None
        self.cam_ahead = a
        if a and now - self.cam_warned.get(a["cam_id"], -1e9) > CAM_REWARN_S:
            self.cam_warned[a["cam_id"]] = now
            self.voice.say(f"Speed camera ahead. Limit {a['limit']}.", now=now)
            if len(self.cam_warned) > 100:
                self.cam_warned = {k: t for k, t in self.cam_warned.items() if now - t < CAM_REWARN_S}

    # -- fuel
    def station_here(self):
        s = self.sample
        if s is None or self.world is None:
            return None
        try:
            return R.station_near(self.world, s["x"], s["z"], s["kmh"], self.rules)
        except Exception:
            return None

    def real_price(self, x=None, z=None, max_km=3.0, fresh_s=6 * 3600):
        """the owner 20/12 "Per-station prices": the career sends today's real E5 prices (Tankerkoenig / MTS-K) in this
        driver's block -> (price, row) of the nearest real station within max_km of (x, z) (default: the car), or None
        (then the fixed fuel.price_per_l applies, as the career does)."""
        real = _dct(_dct(self.mine.get("fuel")).get("real"))
        rows = real.get("stations") if isinstance(real.get("stations"), list) else []
        if not rows or abs(time.time() - _num(real.get("at"))) > fresh_s:
            return None
        if x is None or z is None:
            s = self.sample
            if s is None:
                return None
            x, z = s["x"], s["z"]
        best = None
        for r in rows:
            r = _dct(r)
            v = _num(r.get("price"))
            if not 0.5 <= v <= 5.0:
                continue
            km = math.hypot(_num(r.get("x")) - x, _num(r.get("z")) - z) / 1000.0
            if km <= max_km and (best is None or km < best[0]):
                best = (km, v, dict(r, km=round(km, 2), attribution=_txt(real.get("attribution"), 80)))
        return (best[1], best[2]) if best else None

    def stations_near(self, x, z, radius=40000, limit=None):
        """6.1: fuel stations beside driven road only (place_ok: driven road within PLACE_REACH_M), nearest first."""
        if self.world is None:
            return []
        out = [h for h in self.world.near(x, z, "fuel", radius) if self.place_ok(dict(h, type="fuel"))]
        return out[:limit] if limit else out

    def nearest_station(self):
        """The nearest fuel station on driven road (6.1: never one on a road the game may not have), or None."""
        s = self.sample
        if s is None or self.world is None:
            return None
        hits = self.stations_near(s["x"], s["z"], 30000)
        hits = [h for h in hits if h.get("open", True)] or hits        # map editor: an open one first
        return hits[0] if hits else None

    def _refuel(self, ev, now):
        """The game's tank was filled (FuelWatch event): the litres go to the career, which takes the money (or books it
        as debt). Practice (no career on the website / roleplay off there) only shows it."""
        lit = round(_num(ev.get("litres")), 1)
        if lit < 0.1:
            return
        cost = R.refuel_cost(lit, bool(ev.get("at_station")), self.rules)
        rp_ = self.real_price(_num(ev.get("x")), _num(ev.get("z"))) if ev.get("x") is not None else None
        if rp_:                                   # what the career will charge: the real station price
            pct = 0.0 if ev.get("at_station") else max(0.0, _num(self.rules["fuel"].get("remote_pct")))
            cost = int(math.ceil(round(lit * rp_[0] * (100 + pct) / 100, 6)))
        r = {"t": now, "litres": lit, "cost": cost, "at_station": bool(ev.get("at_station")),
             "station_id": ev.get("station_id"), "x": ev.get("x"), "z": ev.get("z"), "sent": False,
             "practice": not self.can_claim()}
        self.refuels.append(r)
        del self.refuels[:-50]
        if not r["practice"]:
            self._send_refuel(r)
        self.toast("ok", f"Refuelled {lit:.1f} L: {fmt_eur(cost, self.currency)} from your career wallet"
                   + (" (practice)" if r["practice"] else self.held_note() if r["sent"] else " (sending again soon)"), voice="Tank filled.")
        self.dirty = True

    def _send_refuel(self, r):
        params = {"litres": r["litres"], "at_station": bool(r.get("at_station"))}
        if r.get("station_id"):
            params["station_id"] = str(r["station_id"])
        if r.get("x") is not None and r.get("z") is not None:
            params["x"], params["z"] = _int(r["x"]), _int(r["z"])
        cid = self.send("rp_fuel", params, f"Refuel {r['litres']:.1f} L", {"kind": "fuel", "litres": r["litres"]})
        if cid:
            r["sent"] = True
            self.dirty = True
        return cid

    # -- car wash (20/12 taxi 2.0): stand still at a fuel station for WASH_SECS, free
    def _wash(self, now, x, z, kmh):
        if not self.car_dirty or self.world is None:
            self._wash_since = None
            return
        try:
            st = R.station_near(self.world, x, z, kmh, self.rules)
        except Exception:                      # noqa: BLE001 - a wash is never worth a crash
            st = None
        if st is None:
            self._wash_since = None
            return
        if self._wash_since is None:
            self._wash_since = now
            self.toast("info", f"Car wash: stand still {WASH_SECS} s", key="wash", every=60)
        elif now - self._wash_since >= WASH_SECS:
            self.car_dirty, self.dirty, self._wash_since = False, True, None
            self.toast("ok", "Car washed: clean again", voice="Car washed. Clean again.")

    # -- licence course
    def course_info(self):
        if self.course is None and self.world is not None and self.on("licence"):
            try:
                self.course = R.course_for(self.world, self.rules) or False
            except Exception:
                self.course = False
        return self.course or None

    def start_course(self, now=None):
        now = self.clock() if now is None else now
        if self.cruise.on:                     # -- speed rules --
            return self._no("cruise is on: switch it off first")
        if not self.on("licence"):
            return self._no("the licence course is not open on this server")
        co = self.course_info()
        if not co:
            return self._no("there is no course on this map")
        if self.away:                          # 6.1 (ZC-01)
            return self._no("roleplay is paused: the course is on the ChilledDVS Eifel free roam")
        if self.pays_nowhere():                # -- where --
            return self._no(evo_where.NO_COURSE)
        if self.run is not None and not self.run.finished:
            return self._no("finish your job first")
        if self.course_run is not None or self.course_armed:
            return self._no("the course is already on")
        lic = self.licence()                   # issue 5 (20/12): say it before the drive, not after it
        restore = max(1, _int(self.rules["licence"].get("course_restore"), 6))
        if lic["src"] == "career" and not lic["suspended"] and lic["points"] >= restore:
            return self._no(f"your licence is fine ({lic['points']} points). The course only helps below {restore} points")
        self.course_armed = True
        self.toast("ok", f"Licence course in {co['village']}: drive to the start", voice=f"Licence course. Drive to the start in {co['village']}.")
        return True, ""

    def cancel_course(self):
        if not (self.course_armed or self.course_run):
            return False
        self.course_armed, self.course_run = False, None
        self.toast("warn", "Licence course cancelled")
        return True

    def _course(self, now, x, z, kmh, h):
        co = self.course if self.course else None
        if self.course_armed and co:
            cp = co["checkpoints"][0]
            if math.hypot(x - cp[0], z - cp[1]) <= max(60.0, _num(co.get("radius_m"), 20) * 3):
                self.course_armed = False
                self.course_run = R.CourseRun(co, self.rules, t0=now, world=self.world)
                self.toast("ok", f"Course started: {len(co['checkpoints'])} checkpoints, keep to {co['limit_kmh']} km/h",
                           voice=f"Course started. Keep to the limit.")
        run = self.course_run
        if run is None:
            return
        for ev in run.feed(now, x, z, kmh, h):
            k = ev.get("ev")
            if k == "checkpoint" and run.state == "running":
                self.voice.say(f"Checkpoint {ev.get('n')}.", now=now)
            elif k == "speeding":
                self.toast("warn", f"Course: {ev.get('speed')} in a {ev.get('limit')} zone", voice="Too fast!")
            elif k == "done":
                res = run.result()
                cid = self.send("rp_course", {"secs": max(1, int(round(res["secs"]))), "events": int(res["events"])},
                                "Licence course", {"kind": "course"})
                self.toast("ok", "Course finished" + (": the career checks it and takes the fee" + self.held_note() if cid else " (practice)"),
                           voice="Course finished.")
                self.course_run = None
            elif k == "failed":
                self.toast("err", f"Course failed: {FAIL_TEXT.get(ev.get('reason'), ev.get('reason'))}", voice="Course failed.")
                self.course_run = None

    # -- police
    def set_duty(self, on):
        if on and not self.rules_on:           # 2026-12-20 (6.2): no police duty with Realism rules off
            self.toast("err", "No police duty: Realism rules are off (F7 > Settings)")
            return False, "realism rules are off"
        if on and self.cruise.on:              # -- speed rules --
            return self._no("cruise is on: switch it off first")
        ok, why = self.duty.request(on, self.locked(), self.wanted(), self.xp)     # 6.2: the career's lock only
        if on and not ok:
            self.toast("err", f"No police duty: {why}")
        elif on:
            self.toast("ok", "Police duty on: wanted drivers show on your map", voice="You are on duty.")
        else:
            self.toast("info", "Police duty off")
        return ok, why

    def bust_targets(self):
        """The wanted list with "can": stopped and close enough to bust (the website checks it all again)."""
        p = self.rules["police"]
        out = []
        for o in self.wanted_list:
            d, v = _num(o.get("d"), 1e9), _num(o.get("v"), 999)
            out.append(dict(o, can=self.duty.on and d <= _num(p.get("pullover_m"), 40) and v <= _num(p.get("stop_kmh"), 10)))
        return out

    def plates_on(self):
        """2026-12-20 (6.2, police2 F/P/I): the career's fake plates and plate checks are switched on (shop.police2)."""
        return self.police2.get("plates") is True

    def plate_targets(self):
        """2026-12-20 (6.2, police2 P): drivers near me whose plate I could check ([{name, d, v, car, stars, can}],
        nearest first, the wanted list's rows first): can = on duty, within pullover_m and stopped. The website checks
        it all again (and refuses a driver with roleplay off)."""
        if not self.plates_on():
            return []
        p = self.rules["police"]
        out, seen = [], set()
        for o in list(self.wanted_list) + list(self.others):
            name = _txt(o.get("name"), 40)
            if not name or name in seen or o.get("coarse") or o.get("duty"):
                continue
            seen.add(name)
            d, v = _num(o.get("d"), 1e9), _num(o.get("v"), 999)
            if d > max(100.0, _num(p.get("pullover_m"), 40) * 2.5):
                continue
            out.append({"name": name, "d": d, "v": v, "car": _txt(o.get("car"), 30),
                        "stars": _int(o.get("stars", o.get("wanted_stars"))),
                        "can": self.duty.on and d <= _num(p.get("pullover_m"), 40) and v <= _num(p.get("stop_kmh"), 10)})
        return sorted(out, key=lambda r: r["d"])

    def on_plate(self, status, j, target):
        """2026-12-20 (6.2, police2 P): the website's answer to a plate check. It only takes the check: the career
        decides at home, and the result comes as its own message (_plate_rows) and on the Police page."""
        j = _dct(j)
        if status == 200 and j.get("ok") is True:
            it = _dct(j.get("item"))
            if it.get("status") == "failed":
                self.toast("err", f"Plate check {target}: {_txt(it.get('result'), 100) or 'refused'}")
            else:
                self.toast("wait", f"Plate check {target}: sent, the career decides in a moment")
        elif status is None:
            self.toast("err", "Plate check: chilleddvs.com unreachable")
        else:
            self.toast("err", f"Plate check refused: {_txt(j.get('error'), 100) or status}")

    def event_target(self, now=None):
        """2026-12-20 (6.2, crews2 E8 / K10): the joined event the event-only mode posts for: one of me.challenges.going
        whose window (start - 15 min .. end) is now and whose place is within 1 km, the nearest; else None. Only with
        "Send my position at events I joined" on."""
        s = self.sample
        if s is None or not self.event_pos:
            return None
        now = self.clock() if now is None else now
        best = None
        for g in self.going:
            if g["t0"] - EVENT_EARLY_S <= now <= g["t1"]:
                d = math.hypot(s["x"] - g["x"], s["z"] - g["z"])
                if d <= EVENT_NEAR_M and (best is None or d < best[0]):
                    best = (d, g)
        return best[1] if best else None

    def event_marks(self, now=None):
        """K26: up to 2 joined events for the minimap, from 60 minutes before the start to the end, nearest first:
        [{id, x, z, r, label}] (label: the crew tag of the live event, else the crew event's title)."""
        now = self.clock() if now is None else now
        s = self.sample
        rows = [g for g in self.going if g["t0"] - EVENT_SHOW_EARLY_S <= now <= g["t1"]]
        if s is not None:
            rows.sort(key=lambda g: math.hypot(s["x"] - g["x"], s["z"] - g["z"]))
        lv = self.ch_live or {}
        return [dict(g, label=(f"[{lv['tag']}]" if lv.get("id") == g["id"] and lv.get("tag") else self.ev_names.get(g["id"], "")))
                for g in rows[:EVENT_MARKS]]

    # -- navigation
    def set_gps(self, item):
        if not isinstance(item, dict) or item.get("x") is None:
            return False
        x, z = _num(item["x"]), _num(item["z"])
        if item.get("type") in PLACE_REACH_M and self.world is not None:     # 6.1 review: a place beside driven road:
            p = self.place_at(x, z, PLACE_REACH_M[item["type"]])            # the route ends on that road
            if p is not None:
                x, z = p
        self.gps = {"name": _txt(item.get("name") or item.get("label") or item.get("village"), 50) or "Destination",
                    "x": x, "z": z, "kind": "gps"}
        self.toast("ok", f"Route to {self.gps['name']}", voice=f"Route to {self.gps['name']}.")
        return True

    def clear_gps(self):
        self.gps = None
        self.version += 1

    def target(self):
        co = self.course if self.course else None
        if self.course_run is not None and co:
            i = min(self.course_run.next, len(co["checkpoints"]) - 1)
            cp = co["checkpoints"][i]
            return {"name": f"Checkpoint {i + 1} of {len(co['checkpoints'])}", "x": cp[0], "z": cp[1], "kind": "course"}
        if self.course_armed and co:
            cp = co["checkpoints"][0]
            return {"name": f"Course start ({co['village']})", "x": cp[0], "z": cp[1], "kind": "course"}
        if self.gps and self.job and self.gps.get("first") == self.job.get("id"):   # -- voice -- asked for during this job
            return self.gps
        if self.run is not None and not self.run.finished and not NJ.hidden(self.run):      # -- newjobs --
            st = self.run.target()
            if st:
                return {"name": _txt(st.get("label"), 50), "x": _num(st["x"]), "z": _num(st["z"]), "kind": "job"}
        return self.team.target() or self.gps  # -- group jobs --

    def job_view(self, now=None):
        """2026-12-20 (6.1, taxi clarity): the running job in plain words for the HUD, or None. JobRun's own state, no
        rule changes:
          head  "TAXI - PICK UP" / "TAXI - DROP 1 OF 1"
          main   "Pick up 2 passengers at <place> - 350 m" / "Passengers on board -> drop at <place> - 1.2 km"
                 (deliveries: "Load fresh pastries at <place>" / "Fresh pastries on board -> deliver to <place>")
          info   "they wait 8:20 more - ~EUR 120" / "4:12 left - ~EUR 120"; at the stop "Stop next to them (under 5 km/h
                 for 3 s)"
          prompt the map banner within NEAR_STOP_M: "Passengers waiting on your right - slow down and stop"; at the
                 stop the stop rule; standing there "Hold still" with hold = 0..1
          stars  taxi with passengers on board: (stars 1-5, comfort 0-100)
          stops  [(x, z, role, n)] still to do: role pickup | drop (the next one) | later (n = drop number)."""
        run, job = self.run, self.job
        if run is None or job is None or run.finished:
            return self.team.job_view(self.clock() if now is None else now)       # -- group jobs --
        now = self.clock() if now is None else now
        kind = job.get("kind")
        taxi = kind == "taxi"
        stops = [_dct(x) for x in run.stops]
        i = max(0, min(_int(run.next), len(stops) - 1))
        st = stops[i]
        sx, sz = _num(st.get("x")), _num(st.get("z"))
        jr = _dct(self.rules.get("jobs"))
        stop_kmh, stop_secs = _num(jr.get("stop_kmh"), 5), _num(jr.get("stop_secs"), 3)
        radius = _num(jr.get("stop_radius_m"), 25)
        label = _txt(st.get("label"), 50) or "the stop"
        pax = max(1, _int(job.get("passengers"), 1))
        cargo = _txt(job.get("cargo_name"), 30) or "The load"
        cargo_lc = cargo[0].lower() + cargo[1:]
        s = self.sample
        dist = side = None
        if s is not None:
            dist = math.hypot(sx - s["x"], sz - s["z"])
            side = stop_side(s["x"], s["z"], s.get("h"), sx, sz)
        road = None                                    # road metres when the route runs to this stop
        tg, pg, rt = self.target(), self.prog, self.route
        if pg and tg and tg.get("kind") == "job" and round(tg["x"]) == round(sx) and round(tg["z"]) == round(sz):
            road = _num(pg.get("dist_left"), None) if pg.get("dist_left") is not None else None
        ahead = False
        if road is not None and road > 1.0 and s is not None and s.get("h") is not None and rt is not None and \
                _num(pg.get("off_route_m"), 0.0) <= W.REROUTE_M:
            # review 2026-12-20 (6.1): on the route to this stop and the route runs on the way the car goes: the stop
            # is ahead on this road (a stop is a road point: they wait at the kerb, right-hand traffic). The straight
            # line alone said "on your left" on most bends and "behind you, turn back" round hairpins.
            j = max(0, min(_int(pg.get("seg")), len(rt.points) - 2))
            if j + 1 < len(rt.points):
                (ax, az), (bx, bz) = rt.points[j][:2], rt.points[j + 1][:2]
                ahead = (bx - ax) * math.cos(s["h"]) + (bz - az) * math.sin(s["h"]) > 0
        if ahead:
            side = "right"
        near_d = road if ahead else dist
        near = near_d is not None and near_d <= NEAR_STOP_M
        far = road if road is not None and dist is not None and (ahead or dist > NEAR_STOP_M) else dist
        at = dist is not None and dist <= radius
        d_txt = f" \u00b7 {fmt_dist(far)}" if far is not None and not at else ""
        kw = KIND_WORD.get(kind, "Job").upper()
        pay = f"\u2248 {fmt_eur(self.pay_estimate(job, run.result()), self.currency)}"
        if i == 0:
            head = f"{kw} \u00b7 PICK UP"
            main = (f"Pick up {pax} passenger{'s' if pax != 1 else ''} at {label}" if taxi
                    else f"Load {cargo_lc} at {label}") + d_txt
            wait_s = _num(_dct(jr.get("taxi")).get("patience_s"), 600) if taxi else _num(jr.get("goto_pickup_s"), 1200)
            left = max(0.0, wait_s - (now - _num(run.t0)))
            info = (f"they wait {fmt_clock(left)} more" if taxi else f"pick up within {fmt_clock(left)}") + f" \u00b7 {pay}"
            who = ("Passenger" if pax == 1 else "Passengers") + " waiting" if taxi else "Pickup"
            at_rule = ("Stop next to them" if taxi else "Stop here to load") + \
                f" (under {stop_kmh:g} km/h for {stop_secs:g} s)"
        else:
            head = f"{kw} \u00b7 DROP {i} OF {max(1, len(stops) - 1)}"
            main = (f"{'Passenger' if pax == 1 else 'Passengers'} on board \u2192 drop at {label}" if taxi
                    else f"{cargo} on board \u2192 deliver to {label}") + d_txt
            left = run.time_left(now)
            info = (f"{fmt_clock(left)} left \u00b7 " if left is not None else "") + pay
            who = "Drop-off" if taxi else "Drop"
            at_rule = ("Stop to let them out" if taxi else "Stop here to unload") + \
                f" (under {stop_kmh:g} km/h for {stop_secs:g} s)"
        prompt, hold = None, None
        if at and run.wait_since is not None:
            prompt, hold = "Hold still", max(0.0, min(1.0, (now - _num(run.wait_since)) / max(0.1, stop_secs)))
        elif at:
            prompt = at_rule
        elif near:
            prompt = f"{who} behind you \u00b7 turn back and stop" if side == "behind" else \
                f"{who} on your {side} \u00b7 slow down and stop"
        if at:
            info = at_rule
        late = i > 0 and run.time_left(now) is not None and run.time_left(now) < 60
        if self.away:                          # 2026-12-20 (6.1 r3): paused (set_away): no countdown that cannot be
            info, late = JOB_PAUSED_TEXT, False          # driven against; the career's clock still runs, it says so
        stars = (run.stars(), int(round(_num(run.comfort)))) if taxi and run.t_pick is not None else None
        marks = []
        for n in range(i, len(stops)):
            role = "pickup" if n == 0 else ("drop" if n == i else "later")
            marks.append((_num(stops[n].get("x")), _num(stops[n].get("z")), role, n))
        return NJ.view(self, {"kind": kind, "taxi": taxi, "head": head, "main": main, "info": info, "prompt": prompt, "hold": hold,
                "side": side, "dist": dist, "near": near, "at": at, "stars": stars,
                "stops": marks, "late": late}, now)                    # -- newjobs --

    def _nav(self, now, x, z, h, kmh):
        tgt = self.target()
        key = (tgt["kind"], round(tgt["x"]), round(tgt["z"])) if tgt else None
        if tgt and tgt.get("player"):          # -- nav -- a player: the target moves, the key stays
            key = self.nav.follow(now, tgt)
            if self.nav.met(tgt, x, z):
                return
        if key != self.route_key:
            self.route_key, self.route, self.prog = key, None, None
            self.nav.new_target()              # -- nav --
            if tgt:
                self._reroute(key, x, z, h, tgt)
        if self.route is None:
            return
        p = self.route.progress(x, z, now)
        self.prog = p
        if not self.route_busy and self.nav.moved(now, tgt or {}, self.route):      # -- nav --
            self._reroute(key, x, z, h, tgt)
        if not self.route_busy and (self.nav.redo(now, p, x, z, h, kmh) or p.get("reroute")):       # -- nav --
            self.said.clear()
            self.nav.say_redo(now)
            self._reroute(key, x, z, h, tgt)
            return
        self._announce(now, p, kmh, tgt)
        if tgt and tgt["kind"] == "gps" and not tgt.get("player") and p["dist_left"] < 30 and p["off_route_m"] < 60:
            self.toast("ok", f"Arrived: {tgt['name']}", voice="You have arrived.")
            self.gps = None

    def _reroute(self, key, x, z, h, tgt):
        if self.world is None:
            return
        self.route_busy = True
        world = self.world
        how = {} if self.c.get("rp_route", "fast") == "fast" else {"mode": self.c["rp_route"]}

        def work():
            try:
                with _ROUTE_LOCK:
                    rt = world.route((x, z), (tgt["x"], tgt["z"]), heading=h, **how)
            except Exception:
                rt = None
            self._inbox.put(("route", key, rt))
        self.bg(work)

    # -- how far each job is from the car (a tester 2026-12-20: total km = car -> pickup -> drops, and the stop names)
    def pickup_km(self, job):
        """Road km from the car to this job's pickup (the last worked-out value), or None while unknown."""
        return self._pick_km.get(job.get("id"))

    def refresh_pickups(self):
        """Works out the road km from the car to every pickup on the board, in the background, again after every
        250 m the car moved. Called by the Jobs page, so it only runs while somebody looks at it."""
        s, world = self.sample, self.world
        if s is None or world is None or not self.board or self._pick_busy:
            return
        bucket = (round(_num(s["x"]) / 250.0), round(_num(s["z"]) / 250.0), repr(self.board_key), len(self.board))
        if bucket == self._pick_pos:
            return
        self._pick_busy = True
        x, z, h = _num(s["x"]), _num(s["z"]), s.get("h")
        stops = [(j["id"], _num(j["pickup"]["x"]), _num(j["pickup"]["z"])) for j in self.board
                 if isinstance(j.get("pickup"), dict)]

        def work():
            out = {}
            for jid, px, pz in stops:
                try:
                    with _ROUTE_LOCK:
                        rt = world.route((x, z), (px, pz), heading=h)
                    out[jid] = round(rt.length_m / 1000.0, 1) if rt is not None else None
                except Exception:
                    out[jid] = None
            self._inbox.put(("pick", bucket, out))
        self.bg(work)

    def _announce(self, now, p, kmh, tgt):
        st = p.get("next_step")
        if not st:
            return
        d = p.get("dist_to_next", 0.0)
        if self.nav.quiet(now):                # -- nav -- "Brake!" is being said
            return
        sid = (self.route_key, self.nav.step_id(st), st.get("kind"))
        if st.get("kind") == "arrive":
            if d < 80 and (sid, "now") not in self.said and tgt and tgt["kind"] != "gps":
                self.said.add((sid, "now"))
                self.voice.say("Your stop is just ahead. Stop there." if tgt["kind"] == "job" else "Checkpoint ahead.", now=now)
            return
        far = max(200.0, kmh / 3.6 * 12.0)
        words = self.nav.words(st)             # -- nav -- "..., then turn right"
        near = max(70.0, kmh / 3.6 * 3.0)      # -- nav -- "Now" 3 s before the turn at speed
        if d <= near and (sid, "now") not in self.said:
            self.said.add((sid, "now"))
            self.voice.say(f"Now {words[0].lower()}{words[1:]}.", now=now)
        elif max(120.0, near + 30) < d <= far and (sid, "far") not in self.said:
            self.said.add((sid, "far"))
            self.voice.say(f"In {fmt_dist(d, voice=True)}, {words[0].lower()}{words[1:]}.", now=now)
        if len(self.said) > 400:
            self.said = set(list(self.said)[-100:])

    # -- position feed
    def pos_body(self, now=None):
        """(body, cells) for POST /api/evo-app/pos, or (None, []) when there is nothing to say (no game).
        2026-12-20 (6.2): Share my drive off = only the event-only body near a joined event (crews2 E8), else nothing;
        Realism rules off = the position, the squares and the car name, with "rules": false (missing = on, as 6.1)."""
        s = self.sample
        if s is None or not self.live:
            return None, []
        now = self.clock() if now is None else now
        if not self.share:
            g = self.event_target(now)
            if g is None:
                return None, []
            return {"x": round(s["x"], 1), "z": round(s["z"], 1), "y": round(s["y"], 1),
                    "h": None if s.get("h") is None else round(s["h"], 3), "v": round(min(600.0, s["kmh"]), 1),
                    "car": _txt(s.get("car"), 48), "mode": "event", "ch": g["id"]}, []
        if self.cells.pending:                 # review 20/12: squares older than CELL_FRESH_S are no longer "just driven"
            stale = {c for c in self.cells.pending if now - self._cell_t.setdefault(c, now) > CELL_FRESH_S}
            if stale:
                self.cells.pending = [c for c in self.cells.pending if c not in stale]
                self._unmark(stale)
        cells = self.cells.take(CELLS_PER_POST) if self.world is not None else []
        job = None
        if self.run is not None and not self.run.finished and self.job:
            tg = None if NJ.hidden(self.run) else self.run.target()     # -- newjobs --
            job = {"kind": self.job["kind"], "to": [round(_num(tg["x"]), 1), round(_num(tg["z"]), 1)] if tg else None,
                   "stage": job_stage(self.run.stage())}
            if JOB_ID_RE.match(str(self.job.get("id") or "")):
                job["id"] = self.job["id"]     # review 20/12: the website keeps what it saw of this job for the claim
        elif self.course_run is not None or self.course_armed:
            tg = self.target()
            job = {"kind": "course", "to": [round(tg["x"], 1), round(tg["z"], 1)] if tg else None, "stage": "course"}
        pct = self.tank.pct if self.on("fuel") else None
        body = {"x": round(s["x"], 1), "z": round(s["z"], 1), "y": round(s["y"], 1),
                "h": None if s.get("h") is None else round(s["h"], 3), "v": round(min(600.0, s["kmh"]), 1),
                "car": _txt(s.get("car"), 48), "fuel_pct": None if pct is None else round(pct, 1), "duty": bool(self.duty.on),
                "show": self.c.get("rp_show_on_map") is True, "wanted": max(0, min(3, self.own_wanted(now))), "job": job,
                "cells": cells}
        if not self.rules_on:                  # 2026-12-20 (6.2): presence only (P2: a rules: false post counts as that)
            body.update(rules=False, fuel_pct=None, duty=False, wanted=0, job=None)
        # -- social --
        try:
            soc = self.soc.body(now) if self.soc is not None else None
        except Exception:                      # the position goes out without it
            soc = None
        if soc is not None:
            body["soc"] = soc
        # -- social --
        if self.cruise.on:                     # -- speed rules -- presence too, and the website knows why
            body.update(rules=False, duty=False, wanted=0, job=None, cruise=True)
        while cells and len(json.dumps(body)) > POS_BODY_MAX:
            back = cells[-20:]
            del cells[-20:]
            self.cells.give_back(back)
        body["cells"] = cells
        return body, cells

    # -- state
    def _save_maybe(self, now, force=False):
        if not self.state_path or not (self.dirty or force) or (not force and now - self.saved_at < SAVE_S):
            return
        self.saved_at, self.dirty = now, False
        st = {"v": 1, "refuels": self.refuels[-50:], "cells": sorted(self.cells.mine)[:200000],
              "pend": list(self.cells.pending)[:20000], "group": self.group,
              "done": {d: sorted(v) for d, v in self.done.items()}, "fines": self.fines[-50:],
              # 6.1: squares waiting for the career's count, its last count, the claims waiting for an answer
              "hold": sorted(([c, round(t, 1)] for c, t in self.cells.hold.items()), key=lambda r: r[1])[:20000],
              "kc": self._kc, "car_dirty": bool(getattr(self, "car_dirty", False)),
              "cruise": self.cruise.on or self.cruise.left_on, "cruise_from": self.cruise.jobs_from,   # -- speed rules --
              "wait": {cid: {k: v for k, v in m.items() if k in WAIT_KEYS} for cid, m in list(self.pending.items())[-50:]}}
        try:
            _save_home(self.state_path, st)    # 6.1 r3 (ZC-06): the app's own folder, made when missing
            self._save_failed = False
        except OSError:
            if not self._save_failed:          # 6.1 r3: said once (6.0: silent), again only after a save worked
                self._save_failed = True
                self.toast("err", STATE_SAVE_FAILED)

    def save(self):
        """On close (6.1: run_live's exit hooks call RPMode.close): what changed since the last save; never a new file
        when nothing happened (no drive, no claim)."""
        p = self.state_path
        self._save_maybe(self.clock(), force=self.dirty or bool(p and os.path.isfile(p)))

    # -- what the HUD and the menu read
    def status_line(self):
        """(kind, text) of the most important thing that is not right, or (None, "")."""
        if self.world_status == "failed":
            return "err", "Roleplay map could not load: put eifel_world.json next to the app"
        if self.away:                          # 6.1 (ZC-01)
            return "warn", AWAY_TEXT
        if self.elsewhere:                     # -- where --
            return "warn", evo_where.TEXT
        if not self.share:                     # 2026-12-20 (6.2)
            return "info", "Share my drive is off (F7 > Settings)"
        if self.world is None:
            return "info", "Loading the Eifel map..."
        st = self.net.get("status")
        if st == "bad_key":                    # 6.1 r3 (ZC-07): never "copy a token" (there is no config file to edit)
            return "err", "Sign-in refused: F7 > Settings > Sign in with Steam"
        if self.update_text:                   # 6.1 r3 (contract D): the website's "update the app"
            return "err", UPDATE_LINE
        if st == "signed_out" or self.act is None:
            return "warn", "Practice: sign in (F7 > Settings) to get paid"
        if st == "site_off" or self.practice:
            return "warn", "Roleplay is not on at chilleddvs.com yet: practice"
        if st == "offline":
            return "warn", "chilleddvs.com unreachable: retrying"
        if self.sample is not None and not self.live:
            return "info", "Waiting for the game"
        if not self.rules_on:                  # 2026-12-20 (6.2)
            return "info", "Realism rules off (F7 > Settings)"
        if self.cruise.on:                     # -- speed rules --
            return "info", "Cruise is on: no jobs, no pay, no camera fines"
        if getattr(self, "car_dirty", False):  # 20/12 taxi 2.0
            return "warn", "Car dirty: stop 20 s at a fuel station to wash it"
        return None, ""


# ---------------------------------------------------------------------------------------------- the HUD
# 2026-12-20 (6.1; the 3D view: the owner "maybe also 3d switch for the map"): the overlay sits in a corner column
# (contract 3: never over the app's HUD bar in the middle), the minimap is S / M / L, 2D or 3D, redrawn ~13 times a
# second while driving at a few ms a frame (the road layer is kept and moved, its canvas items reused).
HUD_SIZES = {"small": 0.8, "normal": 1.0, "large": 1.25}
MAP_SIZES = {"S": 0.7, "M": 1.0, "L": 1.3}            # 6.1: the minimap (M = 6.0's 260 px square)
HUD_MAP, HUD_PANEL, HUD_FOOT = 260, 208, 22           # design px: map square (M), panel width, status line
HUD_W = HUD_MAP + HUD_PANEL                           # 468 at M (6.0: 500)
PANEL_MIN_H, PANEL_FULL_H = 182, 240                  # the panel is never lower than an S map; below 240 it is compact
PANEL_STACK_H = 132                                   # minimap L: the panel goes under the map (a tall corner column)
HUD_BAND = 0.25                                       # contract 3: 25 %..75 % of the screen width is the app's HUD bar
HUD_MAX_H = 0.5                                       # ... and the overlay is at most half the screen high
HUD_PAL = {"bg": "#0a0c11", "panel": "#11151c", "line": "#232a35", "fg": "#eef0f3", "muted": "#8d96a3", "dim": "#5d6672",
           "accent": "#ffb000", "money": "#3ddc84", "warn": "#ff8c1a", "danger": "#ff3b55", "police": "#3a7bff",
           "map": "#0d1117", "sign": "#ffffff", "sky": "#070b12", "haze": "#1c2838", "glass": "#161c26",
           "faint": "#2a3038", "grid": "#141a23"}
ROAD_STYLE = {1: (4.5, "#d9a441"), 2: (4.0, "#cdbb5a"), 3: (3.4, "#b9bec6"), 4: (3.0, "#9aa3ae"), 5: (2.4, "#7c8692"),
              6: (2.2, "#6f7984"), 7: (1.8, "#5f6873"), 8: (1.4, "#4b535d"), 9: (1.2, "#6b5a3a"), 10: (3.0, "#a84848")}
TURN_PATH = {"turn_left": [(0, 1), (0, 0), (-.85, 0)], "turn_right": [(0, 1), (0, 0), (.85, 0)],
             "slight_left": [(0, 1), (0, .25), (-.6, -.55)], "slight_right": [(0, 1), (0, .25), (.6, -.55)],
             "keep_left": [(.25, 1), (.25, .2), (-.3, -.8)], "keep_right": [(-.25, 1), (-.25, .2), (.3, -.8)],
             "straight": [(0, 1), (0, -.85)]}
TILT_DEG = 57.0                                       # 6.1 3D view: the map plane tilted this far from straight down
BANDS_3D = (1.2, 3.5)                                 # near / middle / far in 3D (x the half width at the car)
BAND_LOOK = ((1.0, 0.0), (0.68, 0.3), (0.45, 0.55))   # 3D band: (road width factor, fade into the map colour)
FAR_CLASSES = frozenset((1, 2, 3, 4, 5, 6, 7, 10))    # 3D beyond the near band: no tracks / service roads
_OFF = -99999                                         # where unused road items wait


def _mix(a, b, t):
    """Colour a blended t of the way to b ("#rrggbb")."""
    try:
        ra, ga, ba_ = int(a[1:3], 16), int(a[3:5], 16), int(a[5:7], 16)
        rb, gb, bb = int(b[1:3], 16), int(b[3:5], 16), int(b[5:7], 16)
    except (ValueError, TypeError, IndexError):
        return a
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba_ + (bb - ba_) * t))


def _wrap_a(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def _clip_runs(pts, box):
    """Runs of consecutive points of a road polyline that touch the box (x0, z0, x1, z1)."""
    x0, z0, x1, z1 = box
    runs, cur = [], []
    prev_in = False
    for i, p in enumerate(pts):
        inside = x0 <= p[0] <= x1 and z0 <= p[1] <= z1
        if inside or prev_in:
            if not cur and i > 0:
                cur.append(pts[i - 1])
            cur.append(p)
        elif cur:
            runs.append(cur)
            cur = []
        prev_in = inside
    if cur:
        runs.append(cur)
    return [r for r in runs if len(r) >= 2]


def hud_margin(sh):
    """Screen pixels between the HUD and the screen edges (12 at 1080p)."""
    return max(6, int(round(12 * _num(sh, 1080) / 1080.0)))


def hud_layout(sw, sh, size="normal", map_size="M", zoom=1.0):
    """2026-12-20 (6.1, contract 3): the overlay's design sizes and its scale k. The map square m (S / M / L) and the
    panel side by side over a status line; k = the HUD size, smaller when needed so that the overlay fits a corner
    column: wholly left of 25 % or right of 75 % of the screen width (the centre 50 % is the app's HUD bar) and at
    most half the screen high. W x H = the window, M = the map square, in screen pixels.
    zoom (phoneui): the player's text size x card size; over 1 the corner column gets wider with it (the HUD bar then
    takes the other edge of the screen by itself)."""
    m = int(round(HUD_MAP * MAP_SIZES.get(map_size, 1.0)))
    if map_size == "L":                               # map over the panel: a big map with full-size text at 1080p
        mode, ph = "stack", PANEL_STACK_H
        w, h = m + 2, m + 2 + ph + HUD_FOOT
    else:                                             # map beside the panel
        mode, ph = "side", max(m, PANEL_MIN_H)
        w, h = m + HUD_PANEL, ph + HUD_FOOT
    mg = hud_margin(sh)
    # -- phoneui --
    zoom = max(0.5, min(2.0, _num(zoom, 1.0)))
    grow = max(1.0, min(1.5, zoom))
    k = HUD_SIZES.get(size, 1.0) * zoom
    fit = min((_num(sw, 1920) * HUD_BAND * grow - mg) / float(w), (_num(sh, 1080) * min(0.7, HUD_MAX_H * grow) - mg) / float(h))
    # -- phoneui --
    k = max(0.25, min(k, fit))
    return {"k": k, "m": m, "ph": ph, "w": w, "h": h, "W": int(w * k), "H": int(h * k), "M": int(m * k), "mg": mg,
            "mode": mode, "compact": mode == "side" and ph < PANEL_FULL_H}


def clamp_xy(sw, sh, w, h, x, y):
    """(x, y) of a w x h overlay kept in a corner column (contract 3): wholly left of 25 % or wholly right of 75 % of
    the screen width (the half its middle is in), and on the screen."""
    lim = max(int(sw * HUD_BAND), int(w) + hud_margin(sh))       # phoneui: a zoomed overlay has a wider column
    if x + w / 2.0 < sw / 2.0:
        x = max(0, min(x, lim - w))
    else:
        x = min(sw - w, max(x, sw - lim))
    return int(x), int(max(0, min(y, sh - h)))


def hud_xy(sw, sh, w, h, corner="top-left", pos=""):
    """Screen (x, y) of the HUD: the spot it was dragged to (pos "+X+Y"), else its corner; both kept by clamp_xy."""
    m = re.match(r"^([+-]\d{1,5})([+-]\d{1,5})$", str(pos or ""))
    if m:
        return clamp_xy(sw, sh, w, h, int(m.group(1)), int(m.group(2)))
    mg = hud_margin(sh)
    corner = corner if corner in CORNERS else "top-left"
    x = mg if corner.endswith("left") else sw - mg - w
    y = mg if corner.startswith("top") else sh - mg - h
    return clamp_xy(sw, sh, w, h, x, y)


def nearest_corner(sw, sh, x, y, w, h):
    return ("top" if y + h / 2.0 < sh / 2.0 else "bottom") + "-" + ("left" if x + w / 2.0 < sw / 2.0 else "right")


class View3D:
    """2026-12-20 (6.1, the owner "maybe also 3d switch for the map"): heading up with a perspective tilt. A pinhole over
    the ground: the car at yc (lower third of the map), the horizon at yh, s0 px per metre across at the car, the
    ground foreshortened by cos(TILT_DEG) there. Ground lines stay straight, so polylines are projected point by
    point. u = metres right of the car, v = metres ahead (x east, z south, h = atan2(dz, dx))."""

    def __init__(self, size, half_m, x, z, h, tilt=TILT_DEG):
        self.size = float(size)
        self.half = max(10.0, float(half_m))
        self.cx, self.yh, self.yc = self.size / 2.0, self.size * 0.14, self.size * 0.74
        self.s0 = (self.size / 2.0) / self.half
        self.D = (self.yc - self.yh) / (self.s0 * math.cos(math.radians(tilt)))    # the eye this far behind the car
        self.A, self.B = self.s0 * self.D, (self.yc - self.yh) * self.D
        self.x, self.z, self.h = x, z, h
        self.ch, self.sh = math.cos(h), math.sin(h)
        self.v_lo = self.B / (self.size * 1.3 - self.yh) - self.D                  # a little below the bottom edge
        self.v_far = self.half * 7.0                                                # the far clip, a horizon in the haze
        self.y_far = self.yh + self.B / (self.v_far + self.D)

    def uv(self, x, z):
        dx, dz = x - self.x, z - self.z
        return -dx * self.sh + dz * self.ch, dx * self.ch + dz * self.sh

    def screen(self, u, v):
        q = v + self.D
        return self.cx + self.A * u / q, self.yh + self.B / q

    def scale(self, v):
        """Pixels per metre (across) at v metres ahead."""
        return self.A / (v + self.D)

    def project(self, x, z, pad=0.0):
        """(sx, sy, size factor) of a world point, or None when it is outside the view."""
        u, v = self.uv(x, z)
        if v < self.v_lo or v > self.v_far:
            return None
        q = v + self.D
        sx = self.cx + self.A * u / q
        if sx < -pad or sx > self.size + pad:
            return None
        return sx, self.yh + self.B / q, self.D / q

    def band(self, v):
        return 0 if v < BANDS_3D[0] * self.half else 1 if v < BANDS_3D[1] * self.half else 2


def runs_3d(view, pts, lo=None, hi=None, step=1.5):
    """A world polyline in the 3D view: [(band, [sx, sy, ...])], clipped to lo <= v <= hi (default: the view's own
    range), cut where the depth band changes, points closer than step px merged. (The view's maths inlined: this
    runs for every point of every road in sight at each 3D rebuild.)"""
    lo = view.v_lo if lo is None else max(lo, view.v_lo)
    hi = view.v_far if hi is None else min(hi, view.v_far)
    out, cur, cur_band, end = [], None, None, None
    x0, z0, ch, sh = view.x, view.z, view.ch, view.sh
    A, B, D, cx, yh = view.A, view.B, view.D, view.cx, view.yh
    size = view.size
    pad = size * 0.6
    b1, b2 = BANDS_3D[0] * view.half, BANDS_3D[1] * view.half
    dx, dz = pts[0][0] - x0, pts[0][1] - z0
    pu, pv = -dx * sh + dz * ch, dx * ch + dz * sh
    for p in pts[1:]:
        dx, dz = p[0] - x0, p[1] - z0
        au, av = pu, pv
        bu, bv = pu, pv = -dx * sh + dz * ch, dx * ch + dz * sh
        if (av < lo and bv < lo) or (av > hi and bv > hi):
            cur = None
            continue
        if av < lo or av > hi or bv < lo or bv > hi:      # clip to lo..hi (one end inside, or both across)
            dv, du = bv - av, bu - au
            ta, tb = (lo - av) / dv, (hi - av) / dv
            t0, t1 = max(0.0, min(ta, tb)), min(1.0, max(ta, tb))
            if t0 > t1:
                cur = None
                continue
            au, av, bu, bv = au + du * t0, av + dv * t0, au + du * t1, av + dv * t1
        sxa, sxb = cx + A * au / (av + D), cx + A * bu / (bv + D)
        if (sxa < -pad and sxb < -pad) or (sxa > size + pad and sxb > size + pad):
            cur = None
            continue
        lo_v, hi_v = (av, bv) if av < bv else (bv, av)
        if lo_v < b1 < hi_v or lo_v < b2 < hi_v:          # a long segment over a band edge: cut it there
            cuts = [v for v in ((b1, b2) if bv > av else (b2, b1)) if lo_v < v < hi_v]
            ends = [(au, av)] + [(au + (bu - au) * (v - av) / (bv - av), v) for v in cuts] + [(bu, bv)]
            pieces = list(zip(ends, ends[1:]))
        else:
            pieces = (((au, av), (bu, bv)),)
        for pa, pb in pieces:
            q = pb[1] + D
            sx, sy = cx + A * pb[0] / q, yh + B / q
            vm = (pa[1] + pb[1]) * 0.5
            band = 0 if vm < b1 else 1 if vm < b2 else 2
            if cur is None or band != cur_band or pa != end:
                qa = pa[1] + D
                cur = [cx + A * pa[0] / qa, yh + B / qa]
                out.append((band, cur))
                cur_band = band
            if len(cur) >= 4 and abs(sx - cur[-2]) < step and abs(sy - cur[-1]) < step:
                cur[-2], cur[-1] = sx, sy
            else:
                cur.append(sx)
                cur.append(sy)
            end = pb
    return [(bd, xy) for bd, xy in out if len(xy) >= 4]


class _Pool:
    """The road layer's canvas lines, kept and reused from one rebuild to the next by style (width, colour, dash):
    coords() on an old item costs about a tenth of a new create_line. Unused items wait far off the canvas."""

    def __init__(self, cv, tag):
        self.cv, self.tag = cv, tag
        self.items, self.used, self.rank, self.stag = {}, {}, {}, {}
        self.created = False

    def begin(self):
        self.used, self.created = {}, False

    def line(self, style, xy, rank):
        lst = self.items.get(style)
        if lst is None:
            lst = self.items[style] = []
            self.stag[style] = "%s%d" % (self.tag, len(self.stag))
            self.rank[style] = rank
        n = self.used.get(style, 0)
        if n < len(lst):
            self.cv.coords(lst[n], xy)
        else:
            width, fill, dash = style
            lst.append(self.cv.create_line(xy, fill=fill, width=width, capstyle="round", joinstyle="round",
                                           dash=dash or "", tags=(self.tag, self.stag[style])))
            self.created = True
        self.used[style] = n + 1

    def end(self):
        for style, lst in self.items.items():
            n = self.used.get(style, 0)
            for it in lst[n:]:
                self.cv.coords(it, _OFF, _OFF, _OFF + 1, _OFF)
            if len(lst) > max(64, 2 * n):                  # a much smaller view now: let the spares go
                self.cv.delete(*lst[max(n, 32):])
                del lst[max(n, 32):]
        if self.created:                                   # minor roads under major ones, all under the rest
            for style in sorted(self.items, key=lambda st: self.rank[st]):
                self.cv.tag_raise(self.stag[style])

    def count(self):
        return sum(self.used.values())

    def clear(self):
        self.cv.delete(self.tag)
        self.items, self.used, self.rank, self.stag = {}, {}, {}, {}


def _rr(cv, x1, y1, x2, y2, r, fill, outline="", width=1, tags=()):
    """A rounded rectangle (screen px)."""
    r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
           x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=width if outline else 0, tags=tags)


def edge_spot(pt, M, inset, origin=None, top=None):
    """6.1 review: where an off-map dot goes. No origin (2D, my car in the middle): on the circle of radius M/2 - inset
    towards pt. origin (3D: my car, low on the map): where the line from origin towards pt leaves the square
    [inset, M - inset] (its top at the horizon `top` when given)."""
    if origin is None:
        c = M / 2.0
        ang = math.atan2(pt[1] - c, pt[0] - c)
        return c + math.cos(ang) * (c - inset), c + math.sin(ang) * (c - inset)
    ox, oy = origin
    dx, dy = pt[0] - ox, pt[1] - oy
    n = math.hypot(dx, dy)
    if n < 1e-9:
        return ox, inset if top is None else max(inset, top)
    dx, dy = dx / n, dy / n
    lo, hi = inset, M - inset
    lo_y = lo if top is None else min(max(lo, top), oy)
    ts = []
    if dx > 1e-9:
        ts.append((hi - ox) / dx)
    elif dx < -1e-9:
        ts.append((lo - ox) / dx)
    if dy > 1e-9:
        ts.append((hi - oy) / dy)
    elif dy < -1e-9:
        ts.append((lo_y - oy) / dy)
    t = max(0.0, min(ts)) if ts else 0.0
    return min(hi, max(lo, ox + dx * t)), min(hi, max(lo_y, oy + dy * t))


def label_spot(x, y, gap, w, h2, me=None, keep=15.0):
    """6.1 review: (x, y, anchor) of another driver's name next to its dot at (x, y): right of it, else left, else
    above it, whichever does not cover my car (a box of +-keep around `me`). w = the text width, h2 = half its height."""
    spots = ((x + gap, y, "w", x + gap, x + gap + w, y - h2, y + h2),
             (x - gap, y, "e", x - gap - w, x - gap, y - h2, y + h2),
             (x, y - gap, "s", x - w / 2.0, x + w / 2.0, y - gap - 2 * h2, y - gap))
    if me is None:
        return spots[0][:3]
    mx, my = me
    for sx, sy, a, x0, x1, y0, y1 in spots:
        if x1 < mx - keep or x0 > mx + keep or y1 < my - keep or y0 > my + keep:
            return sx, sy, a
    return spots[0][:3]


class RPHud:
    """The roleplay overlay (Tk Toplevel on the app's root): a minimap canvas (2D north / heading up, or 3D) next to
    a panel canvas, a status line under both. Click-through while locked (like the drift / career overlays),
    draggable while unlocked (kept in a corner column); the spot is saved when it is locked again.
    6.1: rect() = where it is on the screen (RPMode.hud_rect, contract 2)."""

    def __init__(self, root, core, c, host=None, settings_path=None, screen=None, settings_old=None):
        import tkinter as tk
        import tkinter.font as tkfont
        self.tk, self.root, self.core, self.c, self.host = tk, root, core, c, host
        self.settings_path, self.settings_old = settings_path, settings_old     # 6.1 r3: + 6.0's next to the app
        self.sw, self.sh = screen or (root.winfo_screenwidth(), root.winfo_screenheight())
        fam = set(tkfont.families(root))
        pick = lambda *names: next((n for n in names if n in fam), names[-1])          # noqa: E731
        self.COND = pick("Bahnschrift SemiBold Condensed", "Bahnschrift Condensed", "Arial Narrow", "Arial")
        self.HEAD = pick("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold", "Arial")
        self.TEXT = pick("Segoe UI", "Arial")
        self._tkfont, self.fonts = tkfont, {}
        self.k = 1.0
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=HUD_PAL["bg"])
        self.cv = tk.Canvas(self.win, bg=HUD_PAL["bg"], highlightthickness=0, bd=0)
        self.cv.place(x=0, y=0)
        self.mv = tk.Canvas(self.win, bg=HUD_PAL["map"], highlightthickness=0, bd=0)       # the minimap (clips itself)
        self.mv.place(x=1, y=1)
        self.roads = _Pool(self.mv, "rp_roads")
        self.locked, self._drag, self._dragged, self.drawn_at, self.shown = True, None, False, 0.0, False
        for w in (self.cv, self.mv):
            for seq, fn in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._move),
                            ("<ButtonRelease-1>", self._release)):
                w.bind(seq, fn)
        self.lay, self.geo, self._lay_key = None, (0, 0, 0, 0), None
        self.road_builds = self.panel_draws = 0
        self._layer, self._geo, self._sky = None, {}, None
        self._panel = self._speed = self._spd = None
        self._zoom, self._smp, self._yaw = {}, None, 0.0
        self._rcams = (None, -1e9, [])
        self.jv, self._lift_at = None, -1e9
        self.place()

    # -- window
    def size(self):
        lay = self.lay or hud_layout(self.sw, self.sh, self.c.get("rp_overlay_size"), self.c.get("rp_map_size"),
                                     self.c.get("rp_hud_zoom", 1.0))
        return lay["W"], lay["H"]

    def _layout_key(self):
        return (self.c.get("rp_overlay_size"), self.c.get("rp_map_size"), self.c.get("rp_hud_corner"),
                self.c.get("rp_hud_pos"), self.c.get("rp_hud_zoom"))

    def place(self):
        """Lay the overlay out for the current settings (size, minimap size, corner or dragged spot)."""
        lay = hud_layout(self.sw, self.sh, self.c.get("rp_overlay_size"), self.c.get("rp_map_size"),
                         self.c.get("rp_hud_zoom", 1.0))
        self._lay_key = self._layout_key()
        W, H, M = lay["W"], lay["H"], lay["M"]
        x, y = hud_xy(self.sw, self.sh, W, H, self.c.get("rp_hud_corner"), self.c.get("rp_hud_pos"))
        right = x + W / 2.0 >= self.sw / 2.0             # the map goes next to the screen edge
        bottom = y + H / 2.0 >= self.sh / 2.0
        if lay["mode"] == "stack":
            lay.update(right=right, bottom=bottom, mx=1, my=(int(round(lay["ph"] * lay["k"])) + 1) if bottom else 1,
                       pdx=0.0, pdy=0.0 if bottom else float(lay["m"] + 2), fy=float(lay["h"] - HUD_FOOT))
        else:
            lay.update(right=right, bottom=bottom, mx=(W - 1 - M) if right else 1, my=1,
                       pdx=0.0 if right else float(lay["m"]), pdy=0.0, fy=float(lay["ph"]))
        self.lay, self.k = lay, lay["k"]
        self.geo = (x, y, W, H)
        self.win.geometry(f"{W}x{H}+{x}+{y}")
        self.cv.configure(width=W, height=H)
        self.cv.place(x=0, y=0, width=W, height=H)
        self.mv.configure(width=M, height=M)
        self.mv.place(x=lay["mx"], y=lay["my"], width=M, height=M)
        self.fonts = {}
        self.cv.delete("all")
        self.roads.clear()
        self.mv.delete("all")
        self._layer, self._sky, self._panel, self._speed, self._spd = None, None, None, None, None

    def screen_pos(self, w, h):
        """+X+Y of a w x h HUD: its corner or dragged spot, in a corner column, on the screen (6.1, contract 3)."""
        x, y = hud_xy(self.sw, self.sh, w, h, self.c.get("rp_hud_corner"), self.c.get("rp_hud_pos"))
        return f"+{x}+{y}"

    def rect(self):
        """Contract 2: (x, y, w, h) of the overlay on the screen in pixels, None while it is hidden."""
        return tuple(self.geo) if self.shown else None

    def flush(self):
        """6.1: draw what changed now (Tk paints at idle time; the host's update() may come up to 100 ms later)."""
        try:
            self.win.update_idletasks()
        except Exception:
            pass

    def show(self):
        if not self.shown:
            self.win.deiconify()
            self.win.update_idletasks()
            self.set_locked(self.locked)
            self.shown = True
        t = time.monotonic()
        if t - self._lift_at >= 1.0:           # 6.1: back on top once a second (was every frame)
            self._lift_at = t
            self.win.lift()

    def hide(self):
        if self.shown:
            self.win.withdraw()
            self.shown = False

    def set_size(self, size=None):
        """The HUD size, the minimap size or the corner changed: lay it out again."""
        self.place()

    def set_locked(self, locked):
        self.locked = bool(locked)
        try:
            u = self.host._u32()
            hwnd = self.host._frame_hwnd(self.win)
            ex = u.GetWindowLongW(hwnd, -20) | 0x80000
            ex = (ex | 0x20) if self.locked else (ex & ~0x20)
            u.SetWindowLongW(hwnd, -20, ex)
            u.SetLayeredWindowAttributes(hwnd, 0, 235, 0x2)
        except Exception:
            pass
        if self.locked:
            self._save_pos()
        self._panel = None                     # the status line says "drag me" while unlocked

    def _save_pos(self):
        """6.1: saved only after a real drag (6.0 could save its default spot): the spot + its nearest corner."""
        if not self._dragged:
            return
        self._dragged = False
        x, y, w, h = self.geo
        pos, corner = f"+{x}+{y}", nearest_corner(self.sw, self.sh, x, y, w, h)
        ok = True
        for key, val in (("rp_hud_pos", pos), ("rp_hud_corner", corner)):
            self.c[key] = val
            ok = save_rp_setting(key, val, self.settings_path, self.settings_old) and ok
        if self.settings_path and not ok:      # 6.1 r3 (ZC-06): said, never silent (no path: the demo saves nothing)
            self.core.toast("err", SETTING_SAVE_FAILED)
        self._lay_key = self._layout_key()

    def _press(self, e):
        if not self.locked:
            self._drag = (e.x_root - self.geo[0], e.y_root - self.geo[1])

    def _move(self, e):
        if self._drag and not self.locked:
            _x, _y, w, h = self.geo
            x, y = clamp_xy(self.sw, self.sh, w, h, e.x_root - self._drag[0], e.y_root - self._drag[1])
            if (x, y) != self.geo[:2]:
                self.geo, self._dragged = (x, y, w, h), True
                self.win.geometry(f"+{x}+{y}")

    def _release(self, e):
        self._drag = None
        if not self._dragged or self.lay is None:
            return
        x, y, w, h = self.geo
        side = (x + w / 2.0 >= self.sw / 2.0, y + h / 2.0 >= self.sh / 2.0)
        if side != (self.lay["right"], self.lay["bottom"]):         # crossed a half: the map goes to the edge
            self.c["rp_hud_pos"] = f"+{x}+{y}"
            self.place()
            self._dragged = True

    def destroy(self):
        try:
            self.win.destroy()
        except Exception:
            pass

    # -- drawing helpers (design pixels x k)
    def font(self, fam, px, bold=False):
        key = (fam, px, bold, self.k)
        f = self.fonts.get(key)
        if f is None:
            f = self.fonts[key] = self._tkfont.Font(root=self.root, family=fam, size=-max(7, int(round(px * self.k))),
                                                     weight="bold" if bold else "normal")
        return f

    def fit(self, text, f, maxw):
        text = _txt(_tr(text), 200)
        maxw *= self.k
        if f.measure(text) <= maxw:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.measure(text[:mid].rstrip() + "\u2026") <= maxw:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "\u2026" if lo else ""

    def lines(self, text, f, maxw, n=2):
        """Word-wrapped text in at most n lines (the last one cut with an ellipsis)."""
        words, out, cur = _txt(_tr(text), 200).split(), [], ""
        lim = maxw * self.k
        for i, wd in enumerate(words):
            t = (cur + " " + wd).strip()
            if f.measure(t) <= lim or not cur:
                cur = t
                continue
            out.append(cur)
            cur = wd
            if len(out) == n:
                out[-1] = self.fit(out[-1] + " " + " ".join(words[i:]), f, maxw)
                cur = ""
                break
        if cur:
            out.append(cur)
        return [self.fit(x, f, maxw) for x in out[:n]]

    def text(self, x, y, s, fam, px, fill, anchor="nw", maxw=None, bold=False, cv=None, tags=("panel",)):
        f = self.font(fam, px, bold)
        return (cv or self.cv).create_text(x * self.k, y * self.k, text=self.fit(s, f, maxw) if maxw else _txt(s, 200),
                                           font=f, fill=fill, anchor=anchor, tags=tags)

    def box(self, x, y, w, h, fill, outline="", r=0, tags=("panel",)):
        k = self.k
        if r:
            return _rr(self.cv, x * k, y * k, (x + w) * k, (y + h) * k, r * k, fill, outline, tags=tags)
        return self.cv.create_rectangle(x * k, y * k, (x + w) * k, (y + h) * k, fill=fill, outline=outline,
                                        width=1 if outline else 0, tags=tags)

    # -- the frame
    def render(self, now):
        if self._lay_key != self._layout_key() and self._drag is None:
            self.place()
        self.jv = self.core.job_view(now)                  # the job in words, once a frame (map, banner, panel)
        self.draw_map(now)
        self.draw_side(now)
        self.drawn_at = now

    def _pose(self, now, s):
        """Where the car is NOW: the last sample moved on along its heading and turn rate (samples come 10 a second,
        frames ~13: the map glides instead of stepping). -> (x, z, heading or None, km/h)."""
        t, h = _num(s.get("t"), now), s.get("h")
        if self._smp is None or self._smp[0] != t:
            old = self._smp
            if old is not None and h is not None and old[1] is not None and 0 < t - old[0] < 0.6:
                self._yaw = max(-1.5, min(1.5, _wrap_a(h - old[1]) / (t - old[0])))
            else:
                self._yaw = 0.0
            self._smp = (t, h)
        kmh = _num(s.get("kmh"))
        dt = max(0.0, min(0.15, now - t))
        if h is None or kmh < 1.0 or dt <= 0:
            return s["x"], s["z"], h, kmh
        hm, d = h + self._yaw * dt * 0.5, kmh / 3.6 * dt
        return s["x"] + math.cos(hm) * d, s["z"] + math.sin(hm) * d, h + self._yaw * dt, kmh

    def _zoom_for(self, view, kmh):
        """Map half width in metres for the speed, kept until the speed asks for 15 % more or less (no rebuild per
        km/h)."""
        want = max(250.0, min(900.0, 250.0 + kmh * 4.0)) if view == "2d" else max(130.0, min(380.0, 130.0 + kmh * 1.7))
        cur = self._zoom.get(view)
        if cur is None or abs(want - cur) > cur * 0.15:
            step = 50.0 if view == "2d" else 20.0
            cur = self._zoom[view] = round(want / step) * step
        return cur

    def _geo_runs(self, lod, world, x, z, need):
        """World-space road runs (class, driven, points, bbox) around (x, z), cached: built for a square of 1.6 x the
        need and kept while the needed square stays inside it."""
        g = self._geo.get(lod)
        key = (id(world), len(getattr(world, "game_cells", None) or ()))
        if g is not None and g["key"] == key and abs(x - g["x"]) + need <= g["half"] and abs(z - g["z"]) + need <= g["half"]:
            return g["runs"]
        half = need * 1.6
        box = (x - half, z - half, x + half, z + half)
        try:
            idx = world.roads_in_box(*box)
        except Exception:
            idx = []
        faint = bool(getattr(world, "game_cells", None))
        runs = []
        for i in idx:
            rd = world.roads[i]
            c = _int(rd.get("c"), 6)
            if lod == "far" and c not in FAR_CLASSES:
                continue
            known = (not faint) or world.piece_known(i)
            if lod == "far" and not known and c > 5 and c != 10:        # far away: undriven minor roads left out
                continue
            for run in _clip_runs(rd["pts"], box):
                xs, zs = [p[0] for p in run], [p[1] for p in run]
                runs.append((c, known, run, (min(xs), min(zs), max(xs), max(zs))))
        runs.sort(key=lambda r: -r[0])
        self._geo[lod] = {"key": key, "x": x, "z": z, "half": half, "runs": runs}
        return runs

    def draw_map(self, now):
        core, P, mv = self.core, HUD_PAL, self.mv
        M = self.lay["M"]
        mv.delete("dyn")
        s, world = core.sample, core.world
        if s is None or world is None or core.away:
            if self._layer is not None or self.roads.items:
                self.roads.begin()
                self.roads.end()
                self._layer = None
            mv.delete("sky")
            self._sky = None
            if core.away:                     # 6.1 (ZC-01): another track / single player: nothing runs
                k = self.k
                mv.create_text(M / 2, M / 2 - 9 * k, text="ROLEPLAY PAUSED", fill=P["warn"],
                               font=self.font(self.HEAD, 13), tags=("dyn",))
                mv.create_text(M / 2, M / 2 + 12 * k, text="not on the Eifel free roam", fill=P["muted"],
                               font=self.font(self.TEXT, 10), tags=("dyn",))
                return
            mv.create_text(M / 2, M / 2, text="MAP LOADING" if world is None else "NO CAR", fill=P["dim"],
                           font=self.font(self.HEAD, 13), tags=("dyn",))
            return
        px, pz, hd, kmh = self._pose(now, s)
        if self.c.get("rp_map_view") == "3d":
            self._map3d(now, world, px, pz, hd, kmh)
        else:
            self._map2d(now, world, px, pz, hd, kmh)

    # -- 2D: north up or heading up
    def _map2d(self, now, world, px, pz, hd, kmh):
        mv, k = self.mv, self.k
        M = self.lay["M"]
        cx = cy = M / 2.0
        if self._sky is not None:
            mv.delete("sky")
            self._sky = None
        heading_up = self.c.get("rp_minimap") == "heading" and hd is not None
        radius = self._zoom_for("2d", kmh)
        scale = (M / 2.0) / radius
        rot = (-math.pi / 2 - round(math.degrees(hd) / 3.0) * 3.0 * math.pi / 180.0) if heading_up else 0.0
        ca, sa = math.cos(rot), math.sin(rot)
        r2 = radius * (1.7 if heading_up else 1.45)
        slack = r2 - radius * (1.42 if heading_up else 1.0)
        key = ("2d", id(world), len(getattr(world, "game_cells", None) or ()), M, radius, round(rot, 4), k)
        lay = self._layer
        if lay is None or lay["key"] != key or abs(px - lay["x"]) > slack or abs(pz - lay["z"]) > slack:
            self._build2d(world, px, pz, r2, scale, ca, sa, cx, cy)
            lay = self._layer = {"key": key, "x": px, "z": pz, "off": (0.0, 0.0)}

        def S(x, z):
            dx, dz = x - px, z - pz
            return cx + (dx * ca - dz * sa) * scale, cy + (dx * sa + dz * ca) * scale

        ox, oy = S(lay["x"], lay["z"])
        ox, oy = ox - cx, oy - cy
        if (ox, oy) != lay["off"]:
            mv.move("rp_roads", ox - lay["off"][0], oy - lay["off"][1])
            lay["off"] = (ox, oy)

        def proj(x, z, pad=12.0):
            sx, sy = S(x, z)
            if -pad <= sx <= M + pad and -pad <= sy <= M + pad:
                return sx, sy, 1.0
            return None

        # the route: from the car along the route, as far as the drawn square
        rt, pg = self.core.route, self.core.prog
        if rt is not None:
            i0 = max(0, _int((pg or {}).get("seg"), 0))
            xy, acc = list(S(px, pz)), 0.0
            pts = rt.points
            for j in range(i0 + 1, len(pts)):
                p, q = pts[j], pts[j - 1]
                acc += math.hypot(p[0] - q[0], p[1] - q[1])
                xy.extend(S(p[0], p[1]))
                if acc > r2 * 1.6:
                    break
            if len(xy) >= 4:
                mv.create_line(xy, fill=HUD_PAL["accent"], width=max(2, 5 * k), capstyle="round", joinstyle="round",
                               tags=("dyn",))
        self._car_y = None                                # 6.1: the banner never has to make room in 2D
        self._marks(now, proj, px, pz, radius * 1.5, lambda x, z: S(x, z), heading_up, rot, me=(cx, cy))
        a = (-math.pi / 2) if heading_up or hd is None else hd                                # me
        tip = (cx + math.cos(a) * 12 * k, cy + math.sin(a) * 12 * k)
        lft = (cx + math.cos(a + 2.5) * 9 * k, cy + math.sin(a + 2.5) * 9 * k)
        rgt = (cx + math.cos(a - 2.5) * 9 * k, cy + math.sin(a - 2.5) * 9 * k)
        mv.create_polygon(*tip, *lft, cx, cy, *rgt, fill=HUD_PAL["fg"], outline=HUD_PAL["bg"], width=max(1.5, 1.5 * k),
                          tags=("dyn",))
        if heading_up:                                    # where north is, around the corner
            mv.create_text(M - 18 * k + 9 * k * sa, 18 * k - 9 * k * ca, text="N", fill=HUD_PAL["muted"],
                           font=self.font(self.HEAD, 10), tags=("dyn",))
        else:
            mv.create_text(M - 8 * k, 6 * k, text="N", fill=HUD_PAL["muted"], font=self.font(self.HEAD, 11), anchor="ne",
                           tags=("dyn",))
        self._banners(now)

    def _build2d(self, world, px, pz, r2, scale, ca, sa, cx, cy):
        k = self.k
        runs = self._geo_runs("all", world, px, pz, r2)
        x0, z0, x1, z1 = px - r2, pz - r2, px + r2, pz + r2
        pool = self.roads
        pool.begin()
        for c, known, pts, bb in runs:
            if bb[2] < x0 or bb[0] > x1 or bb[3] < z0 or bb[1] > z1:
                continue
            wdt, col = ROAD_STYLE.get(c, (2.0, "#6f7984"))
            if not known:                                 # tester 2: roads maybe not in the game: thin and dark
                wdt, col = wdt * 0.5, HUD_PAL["faint"]
            xy = []
            lx = ly = -1e9
            last = len(pts) - 1
            for n, p in enumerate(pts):
                dx, dz = p[0] - px, p[1] - pz
                sx, sy = cx + (dx * ca - dz * sa) * scale, cy + (dx * sa + dz * ca) * scale
                if n != last and abs(sx - lx) < 1.2 and abs(sy - ly) < 1.2:
                    continue
                xy.append(sx)
                xy.append(sy)
                lx, ly = sx, sy
            if len(xy) >= 4:
                pool.line((round(max(1.0, wdt * k * 0.8), 1), col, (3, 3) if c == 9 else ()), xy, -c)
        pool.end()
        self.road_builds += 1

    # -- 3D: heading up, tilted
    def _map3d(self, now, world, px, pz, hd, kmh):
        mv, k, P = self.mv, self.k, HUD_PAL
        M = self.lay["M"]
        half = self._zoom_for("3d", kmh)
        h = hd if hd is not None else -math.pi / 2
        key = ("3d", id(world), len(getattr(world, "game_cells", None) or ()), M, half, k)
        lay = self._layer
        need = lay is None or lay["key"] != key
        if not need:
            du, dv = lay["view"].uv(px, pz)
            dh = abs(_wrap_a(h - lay["view"].h))
            big = abs(dv) > 40 or abs(du) > 15 or dh > math.radians(10)
            small = abs(dv) > 8 or abs(du) > 3 or dh > math.radians(2.5)
            need = big or (small and now - lay["t"] >= 0.1)
        if need:
            view = View3D(M, half, px, pz, h)
            self._sky3d(view)
            self._build3d(world, view)
            lay = self._layer = {"key": key, "view": view, "t": now, "off": (0.0, 0.0)}
        view = lay["view"]
        du, dv = view.uv(px, pz)
        off = (-view.s0 * du, (view.yc - view.yh) / view.D * dv)          # the near field moves like this
        if off != lay["off"]:
            mv.move("rp_roads", off[0] - lay["off"][0], off[1] - lay["off"][1])
            lay["off"] = off

        def proj(x, z, pad=12.0):
            p = view.project(x, z, pad)
            return None if p is None else (p[0] + off[0], p[1] + off[1], p[2])

        rt, pg = self.core.route, self.core.prog                                          # the route ahead
        if rt is not None:
            i0 = max(0, _int((pg or {}).get("seg"), 0))
            pts, acc = [(px, pz)], 0.0
            for j in range(i0 + 1, len(rt.points)):
                p, q = rt.points[j], rt.points[j - 1]
                acc += math.hypot(p[0] - q[0], p[1] - q[1])
                pts.append(p)
                if acc > view.v_far * 1.4:
                    break
            for band, xy in runs_3d(view, pts):
                xy = [v + off[i & 1] for i, v in enumerate(xy)]
                mv.create_line(xy, fill=_mix(P["accent"], P["map"], BAND_LOOK[band][1] * 0.7),
                               width=max(2.0, 5 * k * BAND_LOOK[band][0]), capstyle="round", joinstyle="round",
                               tags=("dyn",))

        def flat(x, z):                                   # off-map arrows: the direction on the screen
            u, v = view.uv(x, z)
            return view.cx + u, view.yc - v

        self._marks(now, proj, px, pz, view.v_far, flat, True, None, view, me=(view.cx, view.yc))
        cx, cy = view.cx, view.yc                                                          # me: an arrow on the road
        self._car_y = cy + 6 * k                          # 6.1 review: the bottom of my car (the S map's banner)
        mv.create_oval(cx - 10 * k, cy - 3 * k, cx + 10 * k, cy + 6 * k, fill="#05070a", outline="", tags=("dyn",))
        mv.create_polygon(cx, cy - 14 * k, cx + 9 * k, cy + 5 * k, cx, cy, cx - 9 * k, cy + 5 * k, fill=P["fg"],
                          outline=P["bg"], width=max(1, k), tags=("dyn",))
        nx, ny = -math.cos(h), math.sin(h)                                                 # north, top right
        mv.create_text(M - 18 * k + 9 * k * nx, 14 * k + 9 * k * ny, text="N", fill=P["muted"],
                       font=self.font(self.HEAD, 10), tags=("dyn",))
        self._banners(now)

    def _sky3d(self, view):
        key = (view.size, round(view.y_far, 1))
        if self._sky == key:
            return
        mv, P = self.mv, HUD_PAL
        mv.delete("sky")
        M, yf = view.size, view.y_far
        steps = 8
        for i in range(steps):                            # the sky lightens into a haze at the horizon ...
            y0, y1 = yf * i / steps, yf * (i + 1) / steps + 1
            mv.create_rectangle(0, y0, M, y1, fill=_mix(P["sky"], P["haze"], (i / (steps - 1.0)) ** 1.6), outline="",
                                tags=("sky",))
        gh = M * 0.16
        for i in range(5):                                # ... and the far ground comes out of it
            y0, y1 = yf + gh * i / 5, yf + gh * (i + 1) / 5 + 1
            mv.create_rectangle(0, y0, M, y1, fill=_mix(P["haze"], P["map"], 0.35 + 0.65 * (i + 1) / 5), outline="",
                                tags=("sky",))
        mv.create_line(0, yf, M, yf, fill=_mix(P["haze"], P["muted"], 0.25), tags=("sky",))
        mv.tag_lower("sky")
        self._sky = key

    def _build3d(self, world, view):
        k = self.k
        pool = self.roads
        pool.begin()
        g = 100.0 if view.half <= 200 else 200.0          # a faint ground grid (north-south / east-west lines)
        reach = view.v_far * 1.05
        gx0, gz0 = math.floor((view.x - reach) / g) * g, math.floor((view.z - reach) / g) * g
        n = int(2 * reach / g) + 2
        for i in range(n):
            for a, b in (((gx0 + i * g, view.z - reach), (gx0 + i * g, view.z + reach)),
                         ((view.x - reach, gz0 + i * g), (view.x + reach, gz0 + i * g))):
                for band, xy in runs_3d(view, [a, b], step=0.0):
                    pool.line((1.0, _mix(HUD_PAL["grid"], HUD_PAL["map"], BAND_LOOK[band][1]), ()), xy, -1000)
        near_hi = BANDS_3D[0] * view.half
        lim_u = (view.size * 0.6) / view.A                  # |u| a road may reach at depth v: lim_u * (v + D)
        sets = (("near", view.half * 2.4, None, near_hi), ("far", view.v_far * 1.08, near_hi, None))
        for lod, need, lo, hi in sets:
            runs = self._geo_runs(lod, world, view.x, view.z, need)
            v_lo = view.v_lo if lo is None else lo
            v_hi = view.v_far if hi is None else hi
            for c, known, pts, bb in runs:
                uvs = [view.uv(x, z) for x, z in ((bb[0], bb[1]), (bb[2], bb[1]), (bb[0], bb[3]), (bb[2], bb[3]))]
                vs = [q[1] for q in uvs]
                vmax = max(vs)
                if vmax < v_lo or min(vs) > v_hi:
                    continue
                ulim = lim_u * (min(vmax, v_hi) + view.D)          # wholly beside the view (the frustum widens)
                if min(q[0] for q in uvs) > ulim or max(q[0] for q in uvs) < -ulim:
                    continue
                wdt, col = ROAD_STYLE.get(c, (2.0, "#6f7984"))
                if not known:
                    wdt, col = wdt * 0.5, HUD_PAL["faint"]
                for band, xy in runs_3d(view, pts, v_lo, v_hi):
                    wf, fade = BAND_LOOK[band]
                    style = (round(max(1.0, wdt * k * wf), 1), _mix(col, HUD_PAL["map"], fade), (3, 3) if c == 9 and band == 0 else ())
                    pool.line(style, xy, -c * 4 - band)
        pool.end()
        self.road_builds += 1

    # -- what goes on the map in both views
    def _route_cams(self, now):
        """Watched cameras on the route ahead within CAM_ROUTE_M (within 30 m of it), worked out twice a second."""
        core = self.core
        key = (id(core.route), (core.prog or {}).get("seg"))
        if self._rcams[0] == key and now - self._rcams[1] < 0.5:
            return self._rcams[2]
        out = []
        rt, s = core.route, core.sample
        if rt is not None and s is not None and core.cam_list:
            i0 = max(0, _int((core.prog or {}).get("seg"), 0))
            segs, acc = [], 0.0
            for j in range(i0 + 1, len(rt.points)):
                p, q = rt.points[j - 1], rt.points[j]
                segs.append((p, q))
                acc += math.hypot(q[0] - p[0], q[1] - p[1])
                if acc > CAM_ROUTE_M:
                    break
            for _d, cam in core.cams_near(s["x"], s["z"], CAM_ROUTE_M + 100):
                cx_, cz_ = _num(cam.get("x")), _num(cam.get("z"))
                for p, q in segs:
                    if R._seg_closest(cx_, cz_, p[0], p[1], q[0], q[1])[0] <= 30.0:
                        out.append(cam)
                        break
        self._rcams = (key, now, out)
        return out

    def _marks(self, now, proj, px, pz, reach, flat, heading_up, rot, view=None, me=None):
        """Fuel stations, cameras, the job's stops or the GPS target, other drivers. proj(x, z) -> (sx, sy, size
        factor) or None; flat(x, z) -> a screen point in the direction of (x, z) (off-map arrows). me: where my car
        is drawn (6.1 review: names of others keep off it; in 3D the off-map dots point from it, not from the middle)."""
        core, mv, P, k = self.core, self.mv, HUD_PAL, self.k
        M = self.lay["M"]
        org = (view.cx, view.yc) if view is not None else None
        top = view.yh if view is not None else None

        def sz(f):
            return max(0.55, min(1.25, f))

        for st in core.stations_near(px, pz, reach)[:12]:                     # fuel (on driven road only)
            p = proj(st["x"], st["z"])
            if p is None:
                continue
            x, y, f = p
            r = 7 * k * sz(f)
            mv.create_oval(x - r, y - r, x + r, y + r, fill=P["money"], outline=P["bg"], tags=("dyn",))
            if r >= 5:
                mv.create_text(x, y, text="F", fill=P["bg"], font=self.font(self.HEAD, 9 if r >= 6 else 7, True), tags=("dyn",))
        ahead = (core.cam_ahead or {}).get("cam_id")                          # watched cameras near you / on the route
        seen = set()
        for cam in [c_ for _d, c_ in core.cams_near(px, pz, CAM_DRAW_M)] + self._route_cams(now):
            cid = str(cam.get("id"))
            if cid in seen or len(seen) >= 14:
                continue
            seen.add(cid)
            p = proj(_num(cam.get("x")), _num(cam.get("z")))
            if p is None:
                continue
            x, y, f = p
            hot = cid == str(ahead)
            r = (8 if hot else 6) * k * sz(f)
            mv.create_polygon(x, y - r, x + r, y + r * .8, x - r, y + r * .8, fill=P["danger"] if hot else "#a23848",
                              outline=P["bg"], tags=("dyn",))
        jv = self.jv
        tg = core.target()
        if jv is not None:                                                    # the job: pickup, drop, later drops
            for x_, z_, role, n in reversed(jv["stops"]):
                p = proj(x_, z_)
                if p is None:
                    if role != "later":
                        self._edge(flat(x_, z_), P["accent"] if role == "pickup" else P["fg"], M, org, top)
                    continue
                x, y, f = p
                if role == "pickup":
                    self._pickup_icon(x, y, f, jv["taxi"], jv["near"], now)
                elif role == "drop":
                    self._drop_flag(x, y, f)
                else:
                    r = 6 * k * sz(f)
                    mv.create_oval(x - r, y - r, x + r, y + r, fill=P["glass"], outline=P["muted"], tags=("dyn",))
                    if r >= 5:
                        mv.create_text(x, y, text=str(n), fill=P["fg"], font=self.font(self.HEAD, 8, True), tags=("dyn",))
        elif tg:                                                              # GPS / course: the 6.0 flag
            p = proj(tg["x"], tg["z"], 0.0)
            if p is not None:
                x, y, f = p
                hgt = 16 * k * sz(f)
                mv.create_line(x, y, x, y - hgt, fill=P["fg"], width=max(1, 2 * k), tags=("dyn",))
                mv.create_polygon(x, y - hgt, x + hgt * .7, y - hgt * .75, x, y - hgt * .5, fill=P["accent"], outline="",
                                  tags=("dyn",))
            else:
                self._edge(flat(tg["x"], tg["z"]), P["accent"], M, org, top)
        self._marks62(now, proj, flat, M, org, top, sz)                     # 2026-12-20 (6.2, K26)
        EG.draw_mates(self, proj, flat, M, org, top, sz, me)                # -- group jobs --
        self._marks_edits(proj, reach)                                      # map editor
        for t in evo_traps.TRAPS:                                           # -- speed traps -- a small amber square
            p = proj(t[2], t[3]) if abs(t[2] - px) < reach and abs(t[3] - pz) < reach else None
            if p is not None:
                x, y, f = p
                r = 5 * k * sz(f)
                mv.create_rectangle(x - r, y - r, x + r, y + r, fill=P["accent"], outline=P["bg"], tags=("dyn",))
        rings = core.crew_rings and core.crew_names
        for o in core.others + [w for w in core.wanted_list if not any(w.get("name") == o.get("name") for o in core.others)]:
            if o.get("x") is None or o.get("z") is None:
                continue
            p = proj(_num(o["x"]), _num(o["z"]), 10.0)
            if p is None:
                continue
            x, y, f = p
            stars = _int(o.get("wanted_stars", o.get("stars")))
            col = P["police"] if o.get("duty") else P["danger"] if stars else P["fg"]
            r = 5 * k * sz(f)
            mv.create_oval(x - r, y - r, x + r, y + r, fill=col, outline=P["bg"], tags=("dyn",))
            if rings and o.get("name") in core.crew_names:              # 6.2 (K26, crews2 E8): a crewmate's ring
                rr = r + 3 * k
                mv.create_oval(x - rr, y - rr, x + rr, y + rr, outline=P["accent"], width=max(1, 2 * k), tags=("dyn",))
            label = _txt(o.get("name"), 16) + (" " + "\u2605" * min(3, stars) if stars else "")
            fnt = self.font(self.TEXT, 9.5)
            lx, ly, anchor = label_spot(x, y, r + 3 * k, fnt.measure(label), 7 * k, me, 15 * k)
            mv.create_text(lx, ly, text=label, fill=col, anchor=anchor, font=fnt, tags=("dyn",))

    # -- map editor --
    def _marks_edits(self, proj, reach):
        """2026-12-22: closed roads (red dashes) and the owner's own points (a small square with its name)."""
        core, mv, P, k = self.core, self.mv, HUD_PAL, self.k
        w, s = core.world, core.sample
        if s is None or not hasattr(w, "closed_lines"):
            return
        px, pz = s["x"], s["z"]
        for line, (x0, z0, x1, z1) in zip(w.closed_lines, w.closed_boxes):
            if x0 > px + reach or x1 < px - reach or z0 > pz + reach or z1 < pz - reach:
                continue
            xy = []
            for (ax, az), (bx, bz) in zip(line, line[1:]):
                if min(ax, bx) > px + reach or max(ax, bx) < px - reach or min(az, bz) > pz + reach or max(az, bz) < pz - reach:
                    continue
                n = max(1, int(math.hypot(bx - ax, bz - az) / 25.0))
                for i in range(n + 1):
                    p = proj(ax + (bx - ax) * i / n, az + (bz - az) * i / n, 0.0)
                    if p is not None:
                        xy.extend(p[:2])
                    elif len(xy) >= 4:
                        mv.create_line(xy, fill=P["danger"], width=max(2, 4 * k), dash=(5, 4), tags=("dyn",))
                        xy = []
                    else:
                        xy = []
            if len(xy) >= 4:
                mv.create_line(xy, fill=P["danger"], width=max(2, 4 * k), dash=(5, 4), tags=("dyn",))
        for q in w.near(px, pz, "own", reach, limit=8):
            p = proj(q["x"], q["z"], 0.0)
            if p is None:
                continue
            r = 4 * k
            mv.create_rectangle(p[0] - r, p[1] - r, p[0] + r, p[1] + r, fill=P["accent"], outline=P["bg"], tags=("dyn",))
            mv.create_text(p[0], p[1] - r - 2 * k, text=_txt(q["name"], 18), anchor="s", fill=P["fg"],
                           font=self.font(self.TEXT, 9), tags=("dyn",))
    # -- map editor --

    def _marks62(self, now, proj, flat, M, org, top, sz):
        """2026-12-20 (6.2, K26): the joined events (at most 2: the circle, its label; an arrow on the edge when off the
        map), then the challenge flags (at most 3 of me.challenges.points, nearest first). Crewmate rings: _marks."""
        core, mv, P, k = self.core, self.mv, HUD_PAL, self.k
        for g in core.event_marks(now):
            c = proj(g["x"], g["z"], 40.0)
            if c is None:
                self._edge(flat(g["x"], g["z"]), P["accent"], M, org, top)
                continue
            e = proj(g["x"] + g["r"], g["z"], 400.0)
            rad = max(6 * k, min(M / 2.0, math.hypot(e[0] - c[0], e[1] - c[1]) if e is not None else 10 * k))
            mv.create_oval(c[0] - rad, c[1] - rad, c[0] + rad, c[1] + rad, outline=P["accent"], width=max(1, 2 * k),
                           dash=(4, 3), tags=("dyn",))
            if g.get("label"):
                mv.create_text(c[0], c[1] - rad - 2 * k, text=_txt(g["label"], 18), anchor="s", fill=P["accent"],
                               font=self.font(self.HEAD, 9, True), tags=("dyn",))
        s = core.sample
        pts = sorted(core.ch_points, key=lambda q: math.hypot(q["x"] - s["x"], q["z"] - s["z"])) if s else list(core.ch_points)
        for q in pts[:CH_FLAGS]:
            c = proj(q["x"], q["z"], 0.0)
            if c is None:
                continue
            x, y, f = c
            hgt = 13 * k * sz(f)
            mv.create_line(x, y, x, y - hgt, fill=P["fg"], width=max(1, 1.5 * k), tags=("dyn",))
            mv.create_polygon(x, y - hgt, x + hgt * .6, y - hgt * .78, x, y - hgt * .56, fill=P["money"], outline="",
                              tags=("dyn",))

    def _edge(self, pt, col, M, origin=None, top=None):
        """A dot on the map's edge towards something off the map. 2D: on the circle around the middle (my car).
        6.1 review: in 3D (origin = my car, low on the map; top = the horizon) where the line from my car towards it
        leaves the map."""
        k = self.k
        ex, ey = edge_spot(pt, M, 12 * k, origin, top)
        self.mv.create_oval(ex - 5 * k, ey - 5 * k, ex + 5 * k, ey + 5 * k, fill=col, outline=HUD_PAL["bg"], tags=("dyn",))

    def _pickup_icon(self, x, y, f, taxi, near, now):
        """6.1: the pickup: a white disc with a person (taxi) or a parcel, an amber ring that pulses when near."""
        mv, P, k = self.mv, HUD_PAL, self.k
        r = 9 * k * max(0.6, min(1.25, f))
        if near:
            rr = r + (3 + 3 * abs(math.sin(now * 4.0))) * k
            mv.create_oval(x - rr, y - rr, x + rr, y + rr, outline=P["accent"], width=max(1, 2 * k), tags=("dyn",))
        mv.create_oval(x - r, y - r, x + r, y + r, fill=P["sign"], outline=P["accent"], width=max(2, 2.5 * k), tags=("dyn",))
        if taxi:
            hr = r * 0.28
            mv.create_oval(x - hr, y - r * 0.62, x + hr, y - r * 0.62 + 2 * hr, fill="#111111", outline="", tags=("dyn",))
            mv.create_polygon(x - r * 0.5, y + r * 0.55, x - r * 0.42, y - r * 0.02, x + r * 0.42, y - r * 0.02,
                              x + r * 0.5, y + r * 0.55, fill="#111111", outline="", smooth=False, tags=("dyn",))
        else:
            b = r * 0.5
            mv.create_rectangle(x - b, y - b, x + b, y + b, fill="#8a5a2b", outline="#111111", tags=("dyn",))
            mv.create_line(x - b, y, x + b, y, fill="#111111", tags=("dyn",))

    def _drop_flag(self, x, y, f):
        """6.1: the drop: a chequered flag on a pole (never mistaken for the amber route or a green station)."""
        mv, P, k = self.mv, HUD_PAL, self.k
        s = max(0.6, min(1.25, f)) * k
        h, fw, fh = 20 * s, 13 * s, 9 * s
        mv.create_oval(x - 4 * s, y - 2 * s, x + 4 * s, y + 2 * s, fill="#05070a", outline="", tags=("dyn",))
        mv.create_line(x, y, x, y - h, fill=P["fg"], width=max(1, 2 * s), tags=("dyn",))
        top = y - h
        mv.create_rectangle(x, top, x + fw, top + fh, fill=P["sign"], outline="#111111", tags=("dyn",))
        cw, ch = fw / 3.0, fh / 2.0
        for i in range(3):
            for j in range(2):
                if (i + j) % 2 == 0:
                    mv.create_rectangle(x + i * cw, top + j * ch, x + (i + 1) * cw, top + (j + 1) * ch, fill="#111111",
                                        outline="", tags=("dyn",))

    def _banners(self, now):
        """Over the map: the road signs and camera lines (top left, evo_speedrules), the job stop prompt (bottom)."""
        core, mv, P, k = self.core, self.mv, HUD_PAL, self.k
        M = self.lay["M"]
        y = SR.draw_signs(self, now, P, _rr)   # -- speed rules -- the road signs, the camera and average-check lines
        if evo_voice is not None:              # -- voice -- "Listening..." and the answer
            evo_voice.draw_hud(self, getattr(core, "vc_line", None), y)
        jv = self.jv
        if not jv or not jv.get("prompt"):
            return
        text = jv["prompt"]
        first, _, second = text.partition(" \u00b7 ")
        f1, f2 = self.font(self.TEXT, 10.5, True), self.font(self.TEXT, 9.5)
        two = bool(second) or jv.get("hold") is not None
        bh = (40 if two else 24) * k
        x0, x1, y1 = 6 * k, M - 6 * k, M - 6 * k
        car_y = getattr(self, "_car_y", None)
        if car_y is not None and y1 - bh < car_y + 2 * k:   # 6.1 review: 3D on the S map: the banner kept off my car
            y1 = M - 3 * k
            bh = max((36 if two else 22) * k, min(bh, y1 - car_y - 2 * k))
        y0 = y1 - bh
        _rr(mv, x0, y0, x1, y1, 8 * k, P["accent"], tags=("dyn",))
        side = jv.get("side") if jv.get("near") and not jv.get("at") else None
        pad = 22 * k if side in ("left", "right") else 10 * k
        if side in ("left", "right"):                       # an arrow to the side the stop is on
            ax = x0 + 11 * k if side == "left" else x1 - 11 * k
            d = -1 if side == "left" else 1
            ay = (y0 + y1) / 2.0
            mv.create_polygon(ax + d * 6 * k, ay, ax - d * 4 * k, ay - 7 * k, ax - d * 4 * k, ay + 7 * k, fill="#111111",
                              outline="", tags=("dyn",))
        tx0 = x0 + (pad if side == "left" else 10 * k)
        maxw = (x1 - x0 - pad - 10 * k) / k
        mv.create_text(tx0, y0 + 5 * k, text=self.fit(first, f1, maxw), anchor="nw", font=f1, fill="#111111",
                       tags=("dyn",))
        if jv.get("hold") is not None:
            bw = x1 - x0 - pad - 10 * k
            _rr(mv, tx0, y0 + 25 * k, tx0 + bw, y0 + 33 * k, 4 * k, _mix(P["accent"], "#000000", 0.35), tags=("dyn",))
            if jv["hold"] > 0:
                _rr(mv, tx0, y0 + 25 * k, tx0 + max(8 * k, bw * jv["hold"]), y0 + 33 * k, 4 * k, "#111111", tags=("dyn",))
        elif second:
            mv.create_text(tx0, y0 + 22 * k, text=self.fit(second[0].upper() + second[1:], f2, maxw), anchor="nw", font=f2,
                           fill="#111111", tags=("dyn",))

    # -- the panel and the status line: drawn again only when what they show changed (the speed alone is updated)
    def _job_model(self, now, tg):
        core = self.core
        jv = self.jv
        if jv is not None:
            st = jv["stars"]
            return ("job", jv["head"], jv["main"], jv["info"], "accent" if jv["at"] else "danger" if jv["late"] else "muted",
                    ("\u2605" * st[0] + "\u2606" * (5 - st[0]) + f"  {jv.get('care_word', 'comfort')} {st[1]}") if st else jv.get("extra") or "")
        if core.course_run is not None or core.course_armed:
            co = _dct(core.course)
            return ("course", "LICENCE COURSE", tg["name"] if tg else "",
                    f"keep to {co.get('limit_kmh')} km/h" if co.get("limit_kmh") else "", "muted", "")
        if core.last_job and now - core.last_job[2] < 12:
            j, res, _t = core.last_job
            ok = res.get("status") == "done"
            return ("done" if ok else "ended", "JOB DONE" if ok else "JOB ENDED", _txt(j.get("title"), 60), "", "muted", "")
        offer = core.team.offer_model()        # -- group jobs --
        if offer is not None:
            return offer
        return ("none", "NO JOB", "F7 > Drive > Jobs", "", "dim", "")

    def _side_model(self, now):
        core = self.core
        s = core.sample
        kmh = s["kmh"] if s else 0.0
        lim = core.limit
        speed = (f"{kmh:.0f}", bool(lim) and kmh > lim + 3)
        pg, tg = core.prog, core.target()
        if core.away:                          # 2026-12-20 (6.1 r3): paused: no turn of a road the car is not on
            instr = ("text", "GPS paused", "dim")
        elif pg and core.nav.turn_back:        # -- nav --
            instr = ("text", "Turn around when it is safe", "warn")
        elif pg and pg.get("next_step"):
            st = pg["next_step"]
            instr = ("step", str(st.get("kind")), _int(st.get("exit"), 1), str(st.get("side") or ""),
                     fmt_dist(pg.get("dist_to_next", 0.0)), core.nav.words(st),
                     f"{fmt_dist(pg.get('dist_left', 0))} left" if tg else "")
        elif tg:
            instr = ("text", f"Route to {tg['name']}\u2026" if core.route_busy or core.route is None else tg["name"], "muted")
        else:
            instr = ("text", "No route: F7 > Drive > GPS or a job", "dim")
        fuel = None
        if core.on("fuel"):
            pct = core.tank.pct
            fuel = (None, "--") if pct is None else (int(round(pct)), f"{core.tank.litres:.0f} L")
        lic = core.licence() if core.on("licence") else None
        lic = (lic["suspended"], lic["points"], lic["max"]) if lic else None
        mp = f"map {core.map_pct():.1f} %" if core.on("map") and core.counted else ""
        kind, text = core.status_line()
        if not self.locked:
            kind, text = "info", "Drag me into a corner, then lock it in F7 > Driver > Settings"
        stars = core.wanted()                  # -- stars -- (count, "-1 in 7:12")
        stars = (stars, core.star_box.hud(now)) if stars else (0, "")
        return (lim, stars, bool(core.duty.on), instr, self._job_model(now, tg), fuel, lic, mp, kind, text,
                self.locked), speed

    def draw_side(self, now):
        model, speed = self._side_model(now)
        if model == self._panel and self._spd is not None:
            if speed != self._speed:
                self._set_speed(speed)
            return
        self._panel = model
        self._draw_side(model, speed)
        self.panel_draws += 1

    def _set_speed(self, speed):
        P = HUD_PAL
        item, unit, x_unit, y_unit, f = self._spd
        self.cv.itemconfigure(item, text=speed[0], fill=P["danger"] if speed[1] else P["fg"])
        self.cv.coords(unit, x_unit + f.measure(speed[0]), y_unit)
        self._speed = speed

    def _draw_side(self, model, speed):
        """The panel in its slot: beside the map (M: roomy, S: compact) or under / over it (L: stacked)."""
        cv, P, k, lay = self.cv, HUD_PAL, self.k, self.lay
        cv.delete("panel")
        lim, stars, duty, instr, job, fuel, lic, mp, kind, text, locked = model
        W_, H_ = lay["W"], lay["H"]
        px, py = lay["pdx"], lay["pdy"]
        if lay["mode"] == "stack":
            ys = (py - 1) if py else lay["ph"] + 0.5
            cv.create_line(0, ys * k, W_, ys * k, fill=P["line"], tags=("panel",))
            x0, w = px + 11, lay["w"] - 22
            self._blk_speed(x0, py + 4, True, lim, speed, stars, duty, x0 + 160)
            self._blk_instr(x0 + 168, py + 4, w - 168, True, instr, room=44)
            cv.create_line(x0 * k, (py + 51) * k, (x0 + w) * k, (py + 51) * k, fill=P["line"], tags=("panel",))
            self._blk_job(x0, py + 56, w, py + 108, True, job)
            self._blk_row(x0, py + 115, w, True, fuel, lic, mp)
        else:
            compact = lay["compact"]
            H = float(lay["ph"])
            x0, w = px + 11, HUD_PANEL - 22
            sep = (lay["mx"] - 0.5) if lay["right"] else (lay["mx"] + lay["M"] + 0.5)
            cv.create_line(sep, 0, sep, lay["M"] + 2, fill=P["line"], tags=("panel",))
            self._blk_speed(x0, 6 if compact else 9, compact, lim, speed, stars, duty, x0 + w)
            self._blk_instr(x0, 50 if compact else 62, w, compact, instr, room=38 if compact else 60)
            jy = 91 if compact else 128
            cv.create_line(x0 * k, (jy - 5) * k, (x0 + w) * k, (jy - 5) * k, fill=P["line"], tags=("panel",))
            yb = H - (17 if compact else 44)
            self._blk_job(x0, jy, w, yb - 8, compact, job)
            if compact:
                self._blk_row(x0, yb, w, True, fuel, lic, "")
            else:
                self._blk_rows(x0, yb, w, fuel, lic, mp)
        fy = lay["fy"] + (4 if lay["compact"] else 5)                   # the status line + the border
        small = lay["compact"] or lay["mode"] == "stack"
        if text:
            col, size = {"err": P["danger"], "warn": P["warn"]}.get(kind, P["muted"]), (9.5 if small else 10.5)
        else:
            text, col, size = ATTRIBUTION, P["dim"], (8.5 if small else 9.5)
        fy = min(fy, (H_ - self.font(self.TEXT, size).metrics("linespace") - 1) / k)   # small scales: kept inside
        self.text(10, fy, text, self.TEXT, size, col, maxw=lay["w"] - 20)
        bw_ = 1 if locked else max(2, int(2 * k))
        cv.create_rectangle(bw_ / 2, bw_ / 2, W_ - bw_ / 2, H_ - bw_ / 2, outline=P["line"] if locked else P["accent"],
                            width=bw_, tags=("panel",))

    def _blk_speed(self, x0, y, small, lim, speed, stars, duty, xr):
        """The speed limit sign, the speed (its text item kept for _set_speed), wanted stars and ON DUTY (right at xr)."""
        cv, P, k = self.cv, HUD_PAL, self.k
        cx, cy, r = (x0 + 19, y + 19, 18) if small else (x0 + 23, y + 22, 22)
        cv.create_oval((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k, fill=P["sign"] if lim else P["panel"],
                       outline=P["danger"] if lim else P["line"], width=max(2, (4 if small else 4.5) * k), tags=("panel",))
        self.text(cx, cy, str(lim) if lim else "--", self.COND, (16 if lim and lim < 100 else 13) if small else
                  (19 if lim and lim < 100 else 16), "#111111" if lim else P["dim"], anchor="center")
        spx, sp_px = (x0 + 43, 26) if small else (x0 + 52, 31)
        f_sp = self.font(self.COND, sp_px)
        item = self.text(spx, y, speed[0], self.COND, sp_px, P["danger"] if speed[1] else P["fg"])
        ux, uy = (spx + 4) * k, (y + (15 if small else 18)) * k
        unit = cv.create_text(ux + f_sp.measure(speed[0]), uy, text="km/h", font=self.font(self.TEXT, 9 if small else 10),
                              fill=P["muted"], anchor="nw", tags=("panel",))
        self._spd, self._speed = (item, unit, ux, uy, f_sp), speed
        stars, fade = stars                    # -- stars --
        if stars:
            self.text(xr, y, "\u2605" * stars, self.HEAD, 11 if small else 13, P["danger"], anchor="ne")
            if fade and self.lay["mode"] == "stack":
                self.text(spx, y + 31, fade, self.HEAD, 8.5, P["danger"])
            elif fade and not duty:            # (nobody is wanted and on duty: the slot is free)
                free = xr * k - ux - f_sp.measure("000") - self.font(self.TEXT, 9 if small else 10).measure("km/h") - 4 * k
                if self.font(self.HEAD, 8.5 if small else 9.5).measure(fade) > free:
                    fade = fade.split()[-1]    # a narrow HUD on a small screen: only the time, under the stars
                self.text(xr, y + (18 if small else 22), fade, self.HEAD, 8.5 if small else 9.5, P["danger"], anchor="ne")
        if duty:
            if self.lay["mode"] == "stack":
                self.text(spx, y + 31, "ON DUTY", self.HEAD, 8.5, P["police"])
            else:
                self.text(xr, y + (18 if small else 22), "ON DUTY", self.HEAD, 8.5 if small else 9.5, P["police"], anchor="ne")

    def _blk_instr(self, x0, y, w, small, instr, room=60):
        """The next turn (icon, distance, words, route left) or a line of text."""
        P, k = HUD_PAL, self.k
        if instr[0] == "step":
            _k, skind, ex, side, dist, words, left = instr
            ix, gap = (x0 + 12, 29) if small else (x0 + 15, 36)
            self.draw_turn(ix, y + (15 if small else 20), 11 if small else 14, {"kind": skind, "exit": ex, "side": side})
            self.text(x0 + gap, y, dist, self.COND, 18 if small else 21, P["fg"])
            if left and self.lay["mode"] == "stack":
                self.text(x0 + gap, y + 33, left, self.TEXT, 8.5, P["dim"], maxw=w - gap)
            elif left:
                self.text(x0 + w, y + (3 if small else 5), left, self.TEXT, 9 if small else 9.5, P["muted"], anchor="ne")
            self.text(x0 + gap, y + (21 if small else 27), words, self.TEXT, 9.5 if small else 10.5, P["muted"], maxw=w - gap)
        else:
            f = self.font(self.TEXT, 10 if small else 11)
            lh = 13 if small else 15
            for n, line in enumerate(self.lines(instr[1], f, w, max(1, min(3, int(room // lh))))):
                self.cv.create_text(x0 * k, (y + 2 + n * lh) * k, text=line, font=f, fill=P[instr[2]], anchor="nw",
                                    tags=("panel",))

    def _blk_job(self, x0, jy, w, ymax, small, job):
        """6.1: the job in plain words: a KIND · STAGE pill, what to do (up to 4 lines), the clock / pay or the stop
        rule, taxi comfort stars."""
        cv, P, k = self.cv, HUD_PAL, self.k
        jk, head, main, info, info_col, extra = job
        hf = self.font(self.HEAD, 8.5 if small else 9.5)
        hcol = P["accent"] if jk in ("job", "course") else P["money"] if jk == "done" else P["danger"] if jk == "ended" else P["dim"]
        hw = hf.measure(head) / k + 12
        self.box(x0, jy, hw, 14 if small else 16, _mix(hcol, P["panel"], 0.84), outline=_mix(hcol, P["panel"], 0.45), r=4)
        cv.create_text((x0 + 6) * k, (jy + (7 if small else 8)) * k, text=head, font=hf, fill=hcol, anchor="w", tags=("panel",))
        if extra and small:
            info = extra.split("  ")[0] + ("  \u00b7  " + info if info else "")
            extra = ""
        y = jy + (18 if small else 21)
        mf = self.font(self.TEXT, 10 if small else 11, True)
        lh = 12.5 if small else 14.5
        room = int((ymax - y - (13 if info else 0) - (14 if extra else 0)) // lh)
        for line in self.lines(main, mf, w, max(1, min(4, room))):
            cv.create_text(x0 * k, y * k, text=line, font=mf, fill=P["fg"] if jk != "none" else P["dim"], anchor="nw",
                           tags=("panel",))
            y += lh
        if info:
            self.text(x0, y + 1, info, self.TEXT, 9 if small else 10, P[info_col], maxw=w)
            y += 13 if small else 15
        if extra:
            self.text(x0, y + 1, extra, self.HEAD, 10.5, P["accent"], maxw=w)

    def _fuel_col(self, pct):
        P = HUD_PAL
        return P["dim"] if pct is None else P["danger"] if pct < 10 else P["warn"] if pct < 25 else P["money"]

    def _blk_row(self, x0, yb, w, small, fuel, lic, mp):
        """Fuel, licence (and the map driven) on one row: compact and stacked panels."""
        cv, P, k = self.cv, HUD_PAL, self.k
        cv.create_line(x0 * k, (yb - 5) * k, (x0 + w) * k, (yb - 5) * k, fill=P["line"], tags=("panel",))
        used = x0                                     # design x where the row's left part ends (text measured:
        if fuel is not None:                          # under ~0.6 scale the 7 px minimum font is wider than planned)
            pct, litres = fuel
            col = self._fuel_col(pct)
            bx = max(x0 + 30, x0 + self.font(self.HEAD, 8.5).measure("FUEL") / k + 4)
            bw = (58 if w < 200 else 110)
            self.text(x0, yb, "FUEL", self.HEAD, 8.5, P["muted"])
            self.box(bx, yb + 2, bw, 8, P["panel"], P["line"], r=3)
            if pct is not None:
                self.box(bx, yb + 2, max(4.0, bw * pct / 100.0), 8, col, r=3)
            self.text(bx + bw + 6, yb - 1, litres, self.HEAD, 9, col)
            used = bx + bw + 6 + self.font(self.HEAD, 9).measure(litres) / k
        xr = x0 + w
        if lic is not None:
            susp, pts, mx = lic
            col = P["danger"] if susp else P["warn"] if pts <= 3 else P["fg"]
            t = "SUSPENDED" if susp else f"{pts}/{mx} pts"
            tw = self.font(self.HEAD, 9).measure(t) / k
            if xr - tw >= used + 6:
                self.text(xr, yb - 1, t, self.HEAD, 9, col, anchor="ne")
                xr -= tw + 12
        if mp and xr - self.font(self.TEXT, 9).measure(mp) / k >= used + 6:
            self.text(xr, yb - 1, mp, self.TEXT, 9, P["muted"], anchor="ne")

    def _blk_rows(self, x0, yb, w, fuel, lic, mp):
        """Fuel on one row, licence + map driven on the next (the roomy M panel)."""
        cv, P, k = self.cv, HUD_PAL, self.k
        cv.create_line(x0 * k, (yb - 6) * k, (x0 + w) * k, (yb - 6) * k, fill=P["line"], tags=("panel",))
        if fuel is not None:
            pct, litres = fuel
            col = self._fuel_col(pct)
            bx = max(x0 + 36, x0 + self.font(self.HEAD, 9.5).measure("FUEL") / k + 4)
            bw = x0 + w - 54 - bx
            self.text(x0, yb, "FUEL", self.HEAD, 9.5, P["muted"])
            self.box(bx, yb + 2, bw, 9, P["panel"], P["line"], r=3)
            if pct is not None:
                self.box(bx, yb + 2, max(4.0, bw * pct / 100.0), 9, col, r=3)
            self.text(x0 + w, yb - 1, litres, self.HEAD, 10, col, anchor="ne")
        used = x0
        if lic is not None:
            susp, pts, mx = lic
            col = P["danger"] if susp else P["warn"] if pts <= 3 else P["fg"]
            t = "SUSPENDED" if susp else f"{pts} / {mx} points"
            vx = max(x0 + 56, x0 + self.font(self.HEAD, 9.5).measure("LICENCE") / k + 6)
            self.text(x0, yb + 20, "LICENCE", self.HEAD, 9.5, P["muted"])
            self.text(vx, yb + 19, t, self.HEAD, 10, col)
            used = vx + self.font(self.HEAD, 10).measure(t) / k
        if mp and x0 + w - self.font(self.TEXT, 9.5).measure(mp) / k >= used + 6:
            self.text(x0 + w, yb + 19, mp, self.TEXT, 9.5, P["muted"], anchor="ne")

    def draw_turn(self, cx, cy, size, st):
        P, k, cv = HUD_PAL, self.k, self.cv
        kind = st.get("kind")
        if kind == "roundabout":
            r = size * .62
            cv.create_oval((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k, outline=P["accent"], width=max(2, 3 * k),
                           tags=("panel",))
            self.text(cx, cy, str(_int(st.get("exit"), 1)), self.HEAD, 11, P["accent"], anchor="center")
            return
        if kind == "arrive":
            cv.create_line(cx * k, (cy + size) * k, cx * k, (cy - size) * k, fill=P["fg"], width=max(2, 2 * k), tags=("panel",))
            cv.create_polygon(cx * k, (cy - size) * k, (cx + size) * k, (cy - size * .6) * k, cx * k, (cy - size * .2) * k,
                              fill=P["accent"], outline="", tags=("panel",))
            return
        key = kind if kind in TURN_PATH else ("keep_" + str(st.get("side"))) if kind == "keep" and st.get("side") in ("left", "right") \
            else "straight"
        pts = [v for x, y in TURN_PATH[key] for v in ((cx + x * size) * k, (cy + y * size) * k)]
        cv.create_line(*pts, fill=P["accent"], width=max(3, 5 * k), arrow="last", arrowshape=(10 * k, 12 * k, 5 * k),
                       capstyle="round", joinstyle="round", tags=("panel",))


# ---------------------------------------------------------------------------------------------- the F7 pages
# tester 2 (a tester 20/12): no "Roleplay" section of its own. Jobs and GPS go under Drive, the rest is "Driver"
# (fuel, licence, map driven, the roleplay settings) and Police gets its own section.
RP_DRIVE_PAGES = (("rp_jobs", "Jobs", "rp_jobs"), ("rp_gps", "GPS", "rp_gps"))
RP_TEAM_PAGE = ("rp_team", "Team", "rp_jobs")      # -- group jobs -- (opened from Jobs: the rail has no room for it)
RP_DRIVER_PAGES = (("rp_fuel", "Fuel", "rp_fuel"), ("rp_licence", "Licence", "rp_licence"), ("rp_map", "Map driven", "rp_map"),
                   ("rp_settings", "Settings", "settings"))
# -- social --
if SA is not None:
    RP_DRIVER_PAGES = RP_DRIVER_PAGES[:-1] + (("rp_social", "Nearby", "rp_social"),) + RP_DRIVER_PAGES[-1:]
# -- social --
RP_POLICE_PAGES = (("rp_police", "Duty & wanted", "rp_police"),)
RP_PAGES = RP_DRIVE_PAGES + RP_DRIVER_PAGES + RP_POLICE_PAGES        # every roleplay page
RP_SECTIONS = (("driver", "Driver", "I", "person", RP_DRIVER_PAGES), ("police", "Police", "P", "shield", RP_POLICE_PAGES))
RP_SCREENS = dict({"sec-driver": ("driver", "Driver"), "sec-police": ("police", "Police"), "sec-rp": ("driver", "Driver")},
                  **{p[0]: ("drive", p[1]) for p in RP_DRIVE_PAGES + (RP_TEAM_PAGE,)}, **{p[0]: ("driver", p[1]) for p in RP_DRIVER_PAGES},
                  **{p[0]: ("police", p[1]) for p in RP_POLICE_PAGES},
                  **{CD.PAGE[0]: ("driver", CD.PAGE[1])})     # -- condition --
RP_SCREENS["rp_voice"] = ("driver", "Voice")          # -- voice -- opened from Settings
RP_ICONS = {"person": ("\ue77b", "I"), "shield": ("\uea18", "P")}     # Segoe MDL2 Contact / Shield, or a letter
RP_ART = {
    "rp": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "0,120 70,60 130,60 200,120", "road"],
                       ["pl", "100,116 100,64", "a", 3, (8, 6)], ["circ", 140, 40, 18, "a"], ["circ", 140, 40, 7, "sky"],
                       ["poly", "126,50 154,50 140,80", "a"], ["rect", 24, 22, 46, 14, "r", 3], ["text", 47, 34, 10, "a", "EIFEL", "middle"]]},
    "rp_jobs": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "0,104 200,104 200,120 0,120", "h2"],
                      ["rect", 46, 40, 84, 56, "r", 6], ["rect", 130, 58, 34, 38, "r", 4], ["rect", 136, 62, 20, 12, "k", 2],
                      ["circ", 70, 98, 10, "k"], ["circ", 146, 98, 10, "k"], ["rect", 58, 50, 60, 12, "a~", 3],
                      ["text", 88, 60, 9, "a", "CARGO", "middle"]]},
    "rp_gps": {"s": [["rect", 0, 0, 200, 120, "sky"], ["pl", "20,100 60,80 80,90 120,50 170,36", "l", 6],
                     ["pl", "20,100 60,80 80,90 120,50 170,36", "a", 3], ["circ", 170, 30, 14, "a"], ["circ", 170, 30, 5, "sky"],
                     ["poly", "160,38 180,38 170,58", "a"], ["circ", 20, 100, 6, "f"]]},
    "rp_fuel": {"s": [["rect", 0, 0, 200, 120, "sky"], ["rect", 70, 22, 50, 86, "r", 6], ["rect", 78, 32, 34, 22, "k", 3],
                      ["rect", 82, 46, 20, 5, "g"], ["pl", "120,40 140,46 140,86 148,92", "m", 4], ["rect", 60, 104, 70, 6, "h2"]]},
    "rp_licence": {"s": [["rect", 0, 0, 200, 120, "sky"], ["rect", 44, 26, 112, 70, "r", 8], ["rect", 54, 38, 30, 38, "k", 4],
                         ["rect", 92, 40, 54, 6, "m", 2], ["rect", 92, 54, 44, 6, "m", 2], ["rect", 92, 68, 50, 6, "a", 2],
                         ["circ", 69, 52, 8, "m"]]},
    "rp_police": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "0,104 200,104 200,120 0,120", "h2"],
                        ["rect", 40, 62, 120, 34, "r", 8], ["rect", 70, 44, 60, 22, "r", 6], ["rect", 82, 34, 16, 10, "#3a7bff", 2],
                        ["rect", 102, 34, 16, 10, "#ff3b55", 2], ["circ", 72, 98, 11, "k"], ["circ", 130, 98, 11, "k"]]},
    "rp_map": {"s": [["rect", 0, 0, 200, 120, "sky"]] + [["rect", 30 + i * 18, 18 + j * 18, 15, 15,
                                                          "a" if (i * 3 + j * 5) % 7 < 3 else "r", 2] for i in range(8) for j in range(5)]},
}


# -- social --
if SA is not None:
    RP_ART["rp_social"] = SA.ART
# -- social --


class RPMenu:
    """The Roleplay section of the F7 menu (evo_drift.MenuUI calls draw() for its screens). Drawn with the menu's own
    helpers (cards, buttons, chips, pills, the pager, the confirm box), in its design pixels (content 248..1256 x
    78..698)."""
    DRIVE_PAGES = RP_DRIVE_PAGES             # ... and these at the end of Drive
    PER_PAGE = 5

    def __init__(self, mode):
        self.rp = mode                       # RPMode
        self.entries = {}                    # key -> (Entry, StringVar): the GPS search box, the convoy code box
        self.found = None                    # (query, hits) of the GPS search
        self.navpage = evo_nav.NavPage(self)        # -- nav -- the big map
        self.drawn_version = None
        # -- social --
        self.social = SA.Page(self) if SA is not None else None
        # -- social --

    # -- condition --
    @property
    def driver_pages(self):
        """The Driver pages: Car condition only while the career has it on."""
        return RP_DRIVER_PAGES[:1] + (CD.PAGE,) + RP_DRIVER_PAGES[1:] if self.rp.core.cond.on else RP_DRIVER_PAGES

    _ring_page = None                                                 # -- ring --

    @property
    def SECTIONS(self):                                       # noqa: N802 - evo_drift.menu_sections reads this name
        ring = (self._ring_page,) if self._ring_page is not None else ()          # -- ring --
        return tuple(s[:4] + (tuple(self.driver_pages) + ring,) if s[0] == "driver" else s for s in RP_SECTIONS)
    # -- condition --

    def owns(self, screen):
        return screen in RP_SCREENS

    def idle_s(self, idle):
        """evo_drift's MenuMode asks how often MenuNet reads /api/evo-app/me while the menu is closed."""
        return self.rp.idle_s(idle)

    def section_line(self, d, sid="driver"):
        """The home tile line of Driver / Police, and the roleplay bit of the Drive tile ("" = nothing to add)."""
        core = self.rp.core
        bits = []
        if sid == "drive":
            if core.run is not None and core.job:
                return f"on a job: {core.run.stage()}"
            if core.on("jobs") and core.board:
                return f"{sum(1 for j in core.board if j['id'] not in core.done_today())} jobs open"
            return ""
        if sid == "police":
            if core.duty.on:
                n = len(core.wanted_list or [])
                return f"On duty \u00b7 {n} wanted driver{'' if n == 1 else 's'} near you" if n else "On duty"
            lic = core.licence()
            return core.star_box.line() if core.wanted() else \
                "Go on duty and pull over wanted drivers" if not lic["suspended"] else "Licence suspended"
        if core.on("fuel") and core.tank.pct is not None:
            bits.append(f"fuel {core.tank.pct:.0f} %")
        if core.on("licence"):
            lic = core.licence()
            bits.append("licence suspended" if lic["suspended"] else f"{lic['points']} of {lic['max']} points")
        if core.on("map") and core.counted:
            bits.append(f"map {core.map_pct():.1f} %")
        return " \u00b7 ".join(bits) or "Fuel, licence, map driven and your roleplay settings"

    def page_lines(self, d):
        return self._page_lines(d)

    # -- ring --
    def ring_pages(self, on):
        """The Ring page under Driver, only while the career sends a ring block."""
        import evo_ring_app
        if on and evo_ring_app.PAGE[0] not in RP_SCREENS:
            RP_SCREENS[evo_ring_app.PAGE[0]] = ("driver", evo_ring_app.PAGE[1])
            self.rp.host.MENU_SCREENS.update(RP_SCREENS)
            self.rp.host.MENU_ART.setdefault("rp_ring", evo_ring_app.ART)
        self._ring_page = evo_ring_app.PAGE if on else None         # SECTIONS puts it under Driver

    def scr_ring(self, ui, d):
        import evo_ring_app
        evo_ring_app.draw_page(self, ui, d)
    # -- ring --

    # -- dispatch
    def draw(self, ui, d, scr):
        self.drawn_version = self.rp.core.version
        if scr == CD.PAGE[0]:                  # -- condition --
            return CD.draw_page(self, ui, d)
        fn = {"sec-rp": self.scr_home, "sec-driver": self.scr_home, "sec-police": self.scr_police, "rp_jobs": self.scr_jobs, "rp_team": lambda u, x: EG.scr_team(self, u, x), "rp_gps": self.scr_gps, "rp_fuel": self.scr_fuel,
              "rp_licence": self.scr_licence, "rp_police": self.scr_police, "rp_map": self.scr_map,
              "rp_voice": self.scr_voice,          # -- voice --
              "rp_settings": self.scr_settings, "rp_ring": self.scr_ring}.get(scr, self.scr_home)
        # -- social --
        if scr == "rp_social" and self.social is not None:
            fn = self.social.draw
        # -- social --
        fn(ui, d)

    # -- shared bits
    def _can(self, d):
        core = self.rp.core
        if core.act is None:
            return False, "sign in with Steam (F7 > Settings) to get paid: practice only"
        if core.net.get("status") == "site_off" or core.practice:
            return False, "roleplay is not switched on at chilleddvs.com yet: practice only"
        if core.net.get("status") == "bad_key":
            return False, "the website refused this PC's sign-in: F7 > Settings > Sign in with Steam"
        ns = d.get("net") or {}
        if ns.get("actions") == "off":
            return False, "app actions are not switched on yet at chilleddvs.com"
        return True, ""

    def _note(self, ui, d, y):
        ok, why = self._can(d)
        if ok:
            return y
        P, p = ui.pal, ui.paint
        mix = self.rp.host.mix
        p.rect(ui.CX, y, ui.CW, 34, mix(P["warn"], P["panel"], .12), outline=mix(P["warn"], P["panel"], .5), r=6)
        p.icon(ui.CX + 20, y + 17, "warn", 13, P["warn"])
        p.text(ui.CX + 38, y + 17, why[0].upper() + why[1:], ui.TEXT, 12.5, P["warn"], anchor="w", maxw=ui.CW - 50)
        return y + 44

    def _off(self, ui, part, title):
        core = self.rp.core
        if not core.share or (not core.rules_on and part != "map"):     # 2026-12-20 (6.2): F7 > Settings switches
            ui.notice(ui.CX, ui.CY, ui.CW, 160, "Share my drive is off" if not core.share else "Realism rules are off",
                      SHARE_OFF_TEXT if not core.share else RULES_OFF_TEXT + " Switch them on in F7 > Settings.", "lock")
            return True
        if core.cruise.on and part not in ("map", "fuel"):                # -- speed rules --
            SR.menu_card(ui, core, ui.CX, ui.CY, ui.CW)
            return True
        if core.world is None:
            ui.notice(ui.CX, ui.CY, ui.CW, 160, "The Eifel map is loading" if core.world_status != "failed" else "The map could not load",
                      "Put eifel_world.json next to the app (it is in the zip), or wait for the download." if core.world_status == "failed"
                      else "One moment: the roads, places and fuel stations of the Eifel load in the background.", "globe")
            return True
        if not core.on(part):
            ui.notice(ui.CX, ui.CY, ui.CW, 160, f"{title} is not switched on yet",
                      "The career on chilleddvs.com switches each roleplay part on by itself.", "lock")
            return True
        return False

    def _confirm(self, box):
        """Open the menu's confirm box for one roleplay action; after OK the menu sends it (MenuNet.act) and then()
        gets its id so the app can follow it (fuel into the tank once the career took the money)."""
        mode = self.rp.menu
        meta = box.pop("rp", None)
        core = self.rp.core

        def then(cid):
            if cid and meta:
                core.pending[cid] = dict(meta, at=core.clock(), action=box["action"])
        box["then"] = then
        mode.nav.modal = box
        mode.redraw(force=True)

    def _toast(self, kind, text):
        mode = self.rp.menu
        mode.toast = (kind, _txt(text, 160), mode.clock() + 4.0 * (2 if kind == "err" else 1))
        mode.redraw(force=True)

    def _entry(self, ui, key, x, y, w, h, on_enter, filt=None, initial=""):
        """A text box kept across redraws. Its bindtags leave out the menu window, so Space / arrows / Tab / Enter of
        the menu's keyboard control never fire while typing; Enter runs on_enter, Esc goes back."""
        tk = ui.tk
        e, var = self.entries.get(key, (None, None))
        alive = False
        try:
            alive = e is not None and bool(e.winfo_exists()) and e.master is ui.cv
        except Exception:
            alive = False
        P = ui.pal
        if not alive:
            var = tk.StringVar(value=initial)
            e = tk.Entry(ui.cv, textvariable=var, relief="flat", highlightthickness=1)
            e.bindtags((str(e), "Entry", "all"))
            if filt:
                def changed(*_a, v=var):
                    t = filt(v.get())
                    if t != v.get():
                        v.set(t)
                var.trace_add("write", changed)
            e.bind("<Return>", lambda ev: (ui.click(lambda: on_enter(var.get())), "break")[1])
            e.bind("<KP_Enter>", lambda ev: (ui.click(lambda: on_enter(var.get())), "break")[1])
            e.bind("<Escape>", lambda ev: (ui.cv.focus_set(), ui.mode.back(), "break")[2])
            self.entries[key] = (e, var)
        e.configure(font=ui.font(ui.TEXT, 15), bg=P["raised"], fg=P["fg"], insertbackground=P["fg"],
                    highlightbackground=P["line2"], highlightcolor=P["accent"])
        ui.cv.create_window(x * ui.S, y * ui.S, window=e, anchor="nw", width=w * ui.S, height=h * ui.S, tags=("art",))
        return e, var

    # -- Roleplay home
    def scr_home(self, ui, d):
        P, p = ui.pal, ui.paint
        core = self.rp.core
        x, y, w = ui.CX, ui.CY, ui.CW
        ui.card(x, y, w, 120, accent=True)
        p.text(x + 20, y + 16, "E V O   R O L E P L A Y   \u00b7   E I F E L", ui.HEAD, 11, P["accent"])
        kind, text = core.status_line()
        p.text(x + 20, y + 40, text or "Everything is running: drive, take jobs, mind the cameras.", ui.TEXT, 15,
               {"err": P["danger"], "warn": P["warn"]}.get(kind, P["fg"]), maxw=w - 300)
        bits = [f"map: {core.world_src or core.world_status}", f"rules: {'chilleddvs.com' if core.rules_src == 'website' else 'app'}",
                f"website: {core.net.get('status')}"]
        p.text(x + 20, y + 72, "  \u00b7  ".join(bits), ui.TEXT, 12, P["muted"], maxw=w - 300)
        p.text(x + 20, y + 94, ATTRIBUTION, ui.TEXT, 11, P["dim"])
        if d.get("known") and d.get("money") is not None:
            p.text(x + w - 20, y + 30, self.rp.host.fmt_money(d.get("currency"), d.get("money")), ui.COND, 30, P["fg"], anchor="ne",
                   maxw=260)
            p.text(x + w - 20, y + 70, "career wallet", ui.TEXT, 12, P["muted"], anchor="ne")
        lines = self._page_lines(d)
        ty = y + 136
        pages4 = self.driver_pages
        tw4, th = (w - 12 * (len(pages4) - 1)) / len(pages4), 300
        for i, (target, label, art) in enumerate(pages4):
            ui.tile(x + i * (tw4 + 12), ty, tw4, th, art, label, lines.get(target, ""), lambda t=target: ui.mode.go(t),
                    art_h=150, title_px=26)
        p.text(x, ty + th + 18, "Jobs and GPS are under Drive, police duty under Police.", ui.TEXT, 13.5, P["muted"])
        cy = SR.menu_card(ui, core, x, ty + th + 48, w)       # -- speed rules -- the cruise switch
        # -- ring --
        if self.rp.ring is not None and self.rp.ring.on:
            p.button(x, ty + th + 48 + (cy + 10 if cy else 0), 420, 40, "Nürburgring: tickets, school, times", lambda: ui.mode.go("rp_ring"), "ghost", 13)
        # -- ring --

    def _page_lines(self, d):
        core = self.rp.core
        lic = core.licence()
        st = core.nearest_station()
        tier = R.map_tier(core.map_pct(), core.rules) if core.counted else {"title": "", "next": None}
        # -- social --
        soc = {"rp_social": self.social.line()} if self.social is not None else {}
        # -- social --
        return {"rp_condition": core.cond.line(),             # -- condition --
                **soc, "rp_jobs": (f"On a job: {core.run.stage()}" if core.run is not None and core.job else
                            f"{len(core.board)} jobs today, {len(core.done_today())} done" if core.board else "Deliveries, taxi and convoys"),
                "rp_gps": f"Route to {core.gps['name']}" if core.gps else "Search a village, fuel station or place",
                "rp_fuel": (f"Tank {core.tank.pct:.0f} %" if core.tank.pct is not None else "The game's tank")
                + (f" \u00b7 nearest station {fmt_dist(st['dist'])}" if st else ""),
                "rp_licence": "Suspended: pass the course" if lic["suspended"] else f"{lic['points']} of {lic['max']} points",
                "rp_police": "On duty" if core.duty.on else "Go on duty and pull over wanted drivers",
                "rp_map": f"{core.map_pct():.1f} % of the Eifel" + (f" \u00b7 {tier['title']}" if tier.get("title") else ""),
                "rp_settings": "Voice, HUD, live map",
                # -- ring --
                **({"rp_ring": self._ring_line()} if self.rp.ring is not None and self.rp.ring.on else {})}
                # -- ring --

    # -- ring --
    def _ring_line(self):
        import evo_ring_app
        return evo_ring_app.page_line(self.rp.ring)
    # -- ring --

    # -- Jobs
    def scr_jobs(self, ui, d):
        if self._off(ui, "jobs", "Jobs"):
            return
        P, p = ui.pal, ui.paint
        core, nav = self.rp.core, ui.mode.nav
        x, y, w = ui.CX, ui.CY, ui.CW
        y = self._note(ui, d, y)
        # the running job or the convoy code
        ui.card(x, y, w, 92, accent=core.run is not None)
        if core.run is not None and core.job and not core.run.finished:
            job, run = core.job, core.run
            wp = p.pill(x + 20, y + 14, KIND_WORD.get(job.get("kind"), "Job"), "accent", 11)
            p.text(x + 30 + wp, y + 14, _txt(job.get("title"), 80), ui.TEXT, 14, P["fg"], maxw=w - 300 - wp, bold=True)
            tg = run.target()
            left = run.time_left(core.clock())
            # -- newjobs --
            if NJ.is_trade(job):
                p.text(x + 20, y + 44, NJ.where(run), ui.TEXT, 13, P["fg"], maxw=w - 430)
                if NJ.hidden(run):
                    p.button(x + w - 400, y + 28, 120, 36, "Hint (-1 star)",
                             lambda: (core._job_events(run.hint(core.clock()), core.clock()), ui.render()), "ghost", 12)
            else:
                p.text(x + 20, y + 44, f"{run.stage().capitalize()}: {tg['label'] if tg else ''}", ui.TEXT, 13, P["muted"], maxw=w - 300)
            # -- newjobs --
            p.text(x + 20, y + 66, (f"{fmt_clock(left)} left" if left is not None else "the clock starts at the pickup")
                   + f" \u00b7 about {fmt_eur(core.pay_estimate(job, run.result()), core.currency)}", ui.TEXT, 12.5, P["muted"], maxw=w - 300)
            p.button(x + w - 270, y + 28, 120, 36, "Route", lambda: self._route_job(), "ghost", 12)
            p.button(x + w - 140, y + 28, 120, 36, "Cancel job", lambda: (core.cancel_job(), ui.render()), "bad", 12)
        else:
            p.text(x + 20, y + 14, "CONVOY CODE", ui.HEAD, 11, P["accent"])
            p.text(x + 20, y + 34, core.group or "none yet", ui.COND, 30, P["fg"] if core.group else P["dim"])
            p.wrap(x + 170, y + 18, 'Drive a convoy with 2-3 friends for a bonus. One makes a code, the rest join.', ui.TEXT, 12, P["muted"], w - 170 - 380, 3)
            p.button(x + w - 360, y + 28, 120, 36, "New code", lambda: (core.make_group(), ui.render()), "ghost", 12)
            self._entry(ui, "group", x + w - 230, y + 28, 90, 36, lambda t: (core.join_group(t), ui.render()),
                        filt=lambda t: re.sub(r"[^A-Za-z0-9]", "", t).upper()[:4])
            p.button(x + w - 130, y + 28, 110, 36, "Join code", lambda: (core.join_group(self.entries["group"][1].get()), ui.render()),
                     "ghost", 12)
        y += 104
        kinds = (("delivery", "Deliveries"), ("taxi", "Taxi"), ("convoy", "Convoy"))
        # -- newjobs --
        if NJ.is_on(core.rules):
            kinds += (("trades", "Special jobs"),)
        # -- newjobs --
        # -- missions --
        cd = core.clean_card() if any(j.get("trusted") for j in core.board) else {}
        if cd:
            kinds += (("trusted", "Trusted"),)

        def tab_of(j):
            return "trusted" if j.get("trusted") else j.get("kind")
        # -- missions --
        tab = nav.tab.get("rp_jobs") if nav.tab.get("rp_jobs") in dict(kinds) else "delivery"
        nav.tab["rp_jobs"] = tab
        tx = x
        for tid, label in kinds:
            n = sum(1 for j in core.board if (tab_of(j) == tid or tid == "trades" and NJ.is_trade(j)) and j["id"] not in core.done_today())
            tx += p.chip(tx, y, label, tab == tid, (lambda t=tid: (nav.tab.__setitem__("rp_jobs", t), ui.render())),
                         extra=str(n)) + 8
        if core.team.on:                       # -- group jobs --
            p.chip(tx, y, "Team, 2-4 cars", False, lambda: ui.mode.go("rp_team"))
        done = len(core.done_today())
        cap = _int(core.rules["jobs"].get("daily_cap"), 25)
        # -- newjobs --
        count = f"{done} done today \u00b7 {cap} paid a day"
        if tab == "trades":
            tr_ = _dct(core.mine.get("trades"))
            count = f"{_int(tr_.get('today'))} special today \u00b7 {_int(NJ.settings(core.rules).get('daily_cap'), 10)} paid a day"
        # -- newjobs --
        if tab == "trusted":                   # -- missions --
            count = MS.record_text(cd)
        p.text(x + w, y + 15, count, ui.TEXT, 12.5, P["muted"], anchor="e")
        y += 42
        items = [j for j in core.board if tab_of(j) == tab or tab == "trades" and NJ.is_trade(j)]      # -- newjobs --
        # -- missions --
        if tab == "trusted" and not cd["open"]:
            p.text(x, y + 6, MS.lock_text(cd), ui.TEXT, 14, P["fg"], maxw=w, bold=True)
            y += 32
        # -- missions --
        if not items:
            msg = ("Waiting for chilleddvs.com (your own job board comes with the first position)" if core.board_wanted() is None
                   and core.world is not None else "Making today's board\u2026" if core.board_busy else "No jobs of this kind today")
            ui.notice(x, y, w, 120, "Jobs", msg, "drive")
            return
        key = "rp_jobs:" + tab
        pages = max(1, -(-len(items) // self.PER_PAGE))
        pg = min(nav.page.get(key, 0), pages - 1)
        ui._pager = (key, pages)
        ok, _why = self._can(d)
        now = core.clock()
        core.refresh_pickups()
        rh = 78
        for i, job in enumerate(items[pg * self.PER_PAGE:(pg + 1) * self.PER_PAGE]):
            ry = y + i * (rh + 6)
            done_it = job["id"] in core.done_today()
            ui.card(x, ry, w, rh)
            p.text(x + 18, ry + 10, _txt(job.get("title"), 90), ui.TEXT, 14, P["dim"] if done_it else P["fg"], maxw=w - 420, bold=True)
            p.text(x + 18, ry + 33, job_stops_line(job), ui.TEXT, 12, P["fg"], maxw=w - 420)
            p.text(x + 18, ry + 54, _txt(core.cabin.board_line(job) if core.cabin is not None else job.get("line"), 120), ui.TEXT, 11, P["muted"], maxw=w - 420)
            m, s = divmod(_int(job.get("time_limit_s")), 60)
            jkm, pkm = _num(job.get("route_km")), core.pickup_km(job)
            if pkm is not None and not done_it:
                p.text(x + w - 390, ry + 10, f"{pkm + jkm:.1f} km total", ui.HEAD, 13, P["fg"])
                p.text(x + w - 390, ry + 33, f"{pkm:.1f} km to pickup", ui.TEXT, 11, P["muted"])
            else:
                p.text(x + w - 390, ry + 10, f"{jkm:.1f} km", ui.HEAD, 13, P["fg"])
            p.text(x + w - 390, ry + 54, f"{m}:{s:02d} limit", ui.TEXT, 11, P["muted"])
            p.text(x + w - 280, ry + 14, fmt_eur(job.get("base_pay"), core.currency), ui.HEAD, 14, P["money"])
            if job.get("night"):
                p.pill(x + w - 280, ry + 42, "night", "grey", 10)
            elif job.get("kind") == "taxi":
                p.pill(x + w - 280, ry + 42, "day", "grey", 10)
            elif NJ.is_trade(job):             # -- newjobs --
                p.pill(x + w - 280, ry + 42, f"level {NJ.level_of(NJ.done_n(core.mine, job['kind']), NJ.settings(core.rules))[0]}", "grey", 10)
            if done_it:                        # 6.1 (contract 1): "waiting" while the career has not answered yet
                wait = core.claim_waiting(job["id"])
                p.pill(x + w - 20, ry + 28, "waiting" if wait else "done", "accent" if wait else "ok", 11, anchor="e")
                continue
            open_now = R.job_open(job, now, core.rules)
            if job.get("trusted") and not cd["open"]:       # -- missions --
                p.button(x + w - 150, ry + 20, 130, 38, "Locked", None, "ghost", 12)
                continue
            busy = core.run is not None and not core.run.finished
            p.button(x + w - 150, ry + 20, 130, 38, "Accept" if open_now else "Not now",
                     (lambda jid=job["id"]: (core.accept(jid), ui.render())) if open_now and not busy else None,
                     "primary" if ok else "ghost", 12)
        ui.pager(x, y + self.PER_PAGE * (rh + 6) + 2, w, key, pg, pages)

    def _route_job(self):
        core = self.rp.core
        core.route_key = None                  # forces a fresh route to the job's next stop
        self._toast("ok", "Route to your next stop")

    # -- GPS
    def scr_gps(self, ui, d):
        self.navpage.draw(ui, d)               # -- nav --

    def _search(self, text, ui):
        core = self.rp.core
        q = " ".join(str(text or "").split())[:60]
        if not q:
            self.found = None
        elif core.world is not None:           # -- nav -- 6.1: beside driven road only; hidden places never
            hits, self.navpage.more = core.nav.find(q)
            self.found = (q, hits)
        ui.mode.nav.page["rp_gps"] = 0
        ui.render()

    # -- Fuel (the GAME's own tank, the owner 2026-12-20: refills at the game's petrol stations are paid automatically)
    def scr_fuel(self, ui, d):
        if self._off(ui, "fuel", "Fuel"):
            return
        P, p = ui.pal, ui.paint
        core = self.rp.core
        x, y, w = ui.CX, ui.CY, ui.CW
        y = self._note(ui, d, y)
        cw = (w - 12) / 2
        t = core.tank                          # FuelWatch: the GAME's own tank (the owner 2026-12-20, no virtual tank)
        ui.card(x, y, cw, 300)
        p.text(x + 20, y + 16, "YOUR TANK (IN GAME)", ui.COND, 20, P["fg"])
        pct = t.pct
        p.bar(x + 20, y + 60, cw - 40, 22, (pct or 0) / 100.0, P["danger"] if (pct or 0) < 10 else P["money"])
        if t.litres is None:
            p.text(x + 20, y + 96, "Drive to read the tank", ui.COND, 26, P["fg"])
        elif t.capacity:
            p.text(x + 20, y + 96, f"{t.litres:.1f} of {t.capacity:.0f} L", ui.COND, 26, P["fg"])
        else:
            p.text(x + 20, y + 96, f"{t.litres:.1f} L", ui.COND, 26, P["fg"])
        p.text(x + 20, y + 136, _txt(t.car, 50) or "no car yet", ui.TEXT, 13, P["muted"])
        price = _num(core.rules["fuel"].get("price_per_l"), 1.89)
        real = core.real_price()
        if real:                                  # the owner 20/12: today's real price of the nearest real station
            where = " ".join(v for v in (_txt(real[1].get("brand") or real[1].get("name"), 24), _txt(real[1].get("place"), 24)) if v)
            how = f"at today's real price of the station near you, {where}: {cur_sym(core.currency)}{real[0]:.3f} a litre"
        else:
            how = f"{cur_sym(core.currency)}{price:.2f} a litre"
        p.wrap(x + 20, y + 168, f"Refuel at any EVO petrol station. Your career wallet pays, {how}.",
               ui.TEXT, 12.5, P["muted"], cw - 40, 5)
        if real:
            p.text(x + 20, y + 280, real[1].get("attribution") or "Fuel prices: Tankerkoenig.de / MTS-K (CC BY 4.0)",
                   ui.TEXT, 10.5, P["dim"], maxw=cw - 40)
        rx = x + cw + 12
        ui.card(rx, y, cw, 300)
        p.text(rx + 20, y + 16, "NEAREST PETROL STATION", ui.COND, 20, P["fg"])
        ns = core.nearest_station()
        if ns:
            p.text(rx + 20, y + 52, _txt(ns.get("name") or ns.get("village") or "Petrol station", 50), ui.TEXT, 14, P["fg"],
                   bold=True, maxw=cw - 40)
            p.text(rx + 20, y + 78, f"{fmt_dist(ns['dist'])} as the crow flies", ui.TEXT, 12.5, P["muted"])
            if ns.get("hours") and ME is not None:       # map editor
                p.text(rx + cw - 20, y + 78, ME.hours_text(ns), ui.TEXT, 12.5, P["muted" if ns.get("open") else "danger"],
                       anchor="ne")
            p.button(rx + 20, y + 112, 200, 38, "Route there", lambda: (core.set_gps(ns), ui.render()), "primary", 12)
        else:
            p.text(rx + 20, y + 52, "The map is still loading" if core.world is None else
                   "None on the roads driven in EVO near you", ui.TEXT, 13, P["muted"], maxw=cw - 40)
        p.wrap(rx + 20, y + 170, 'Map stations are close, not exact. Any refill counts.', ui.TEXT, 12.5, P["muted"], cw - 40, 4)
        y += 312
        rows = list(reversed(core.refuels[-4:]))
        ui.card(x, y, w, 52 + 30 * max(1, len(rows)))
        p.text(x + 20, y + 14, "RECENT REFUELS", ui.COND, 20, P["fg"])
        if not rows:
            p.text(x + 20, y + 52, "None yet: fill up at a petrol station in the game.", ui.TEXT, 12.5, P["muted"])
        for i, r in enumerate(rows):
            ry = y + 50 + 30 * i
            p.text(x + 20, ry, f"{_num(r.get('litres')):.1f} L", ui.TEXT, 13, P["fg"], bold=True)
            p.text(x + 140, ry, fmt_eur(_int(r.get("cost")), core.currency), ui.TEXT, 13, P["money"])
            st = "practice" if r.get("practice") else ("sent to your career" if r.get("sent") else "sending again soon")
            p.text(x + w - 20, ry, st, ui.TEXT, 12, P["muted"], anchor="ne")

    # -- Licence
    def scr_licence(self, ui, d):
        if self._off(ui, "licence", "The licence"):
            return
        P, p = ui.pal, ui.paint
        core = self.rp.core
        x, y, w = ui.CX, ui.CY, ui.CW
        y = self._note(ui, d, y)
        cw = (w - 12) / 2
        lic = core.licence()
        ui.card(x, y, cw, 250, accent=lic["suspended"])
        p.text(x + 20, y + 16, "YOUR LICENCE", ui.COND, 20, P["fg"])
        if lic["suspended"]:
            p.text(x + 20, y + 54, "SUSPENDED", ui.COND, 36, P["danger"])
            p.wrap(x + 20, y + 104, "No jobs and no police duty until you pass the driving course (right).", ui.TEXT, 13,
                   P["muted"], cw - 40, 2)
        else:
            p.text(x + 20, y + 54, f"{lic['points']} / {lic['max']}", ui.COND, 40, P["fg"])
            p.text(x + 150, y + 72, "points", ui.TEXT, 13, P["muted"])
            if core.lic_zero and lic["src"] == "career":   # 2026-12-20 (6.2, P2 5.8): 0 points with the locks off
                p.text(x + 20, y + 112, ZERO_POINTS_TEXT, ui.TEXT, 12.5, P["muted"], maxw=cw - 40)
            else:
                p.bar(x + 20, y + 112, cw - 40, 12, lic["points"] / max(1, lic["max"]), P["warn"] if lic["points"] <= 3 else P["money"])
        stars = core.wanted()
        p.text(x + 20, y + 146, "WANTED", ui.HEAD, 11, P["muted"])
        p.text(x + 100, y + 140, ("\u2605" * stars + "\u2606" * (3 - stars)) if stars else "no", ui.HEAD, 18,
               P["danger"] if stars else P["fg"])
        p.wrap(x + 20, y + 176, ("Speed cameras take money and points; big ones make you wanted, and the police can pull you over. "
                                 "A clean day gives a point back.") + ("" if lic["src"] == "career" else " (This session's count: "
                                                                        "the career has the real one.)"),
               ui.TEXT, 12, P["muted"], cw - 40, 4)
        if stars:                              # -- stars --
            p.text(x + cw - 20, y + 146, core.star_box.line(), ui.TEXT, 12.5, P["danger"], anchor="ne", maxw=cw - 190)
        rx = x + cw + 12
        co = core.course_info()
        ui.card(rx, y, cw, 250)
        p.text(rx + 20, y + 16, "DRIVING COURSE", ui.COND, 20, P["fg"])
        if co:
            p.text(rx + 20, y + 50, f"{co['village']}: {len(co['checkpoints'])} checkpoints, {fmt_dist(co['length_m'])}",
                   ui.TEXT, 13.5, P["fg"], maxw=cw - 40)
            p.text(rx + 20, y + 74, f"keep to {co['limit_kmh']} km/h, {fmt_clock(co['time_limit_s'])} to finish", ui.TEXT, 12.5, P["muted"])
            p.text(rx + 20, y + 96, f"fee {fmt_eur(co['fee'], core.currency)}, paid when you pass", ui.TEXT, 12.5, P["muted"])
            if core.course_run is not None or core.course_armed:
                p.text(rx + 20, y + 130, "Course on: follow the route" if core.course_run else "Drive to the start", ui.TEXT, 13,
                       P["accent"])
                p.button(rx + 20, y + 170, 200, 38, "Cancel course", lambda: (core.cancel_course(), ui.render()), "bad", 12)
            else:
                p.button(rx + 20, y + 170, 240, 38, "Start the course", lambda: (core.start_course(), ui.render()), "primary", 12)
        else:
            p.wrap(rx + 20, y + 54, "No course on this map yet.", ui.TEXT, 13, P["muted"], cw - 40, 2)
        y += 262
        plate = core.plates_on() or bool(core.plates)          # 2026-12-20 (6.2, police2): the plate card
        if plate:
            y = self._plate_card(ui, x, y, w)
        p.text(x, y, "SPEED CAMERA FINES", ui.COND, 19, P["fg"])
        p.text(x + w, y + 4, "this app, last 24 h", ui.TEXT, 12, P["muted"], anchor="ne")
        y += 30
        fines = list(reversed(core.fines))[:3 if plate else 6]
        if not fines:
            p.text(x, y + 6, "None. Keep it that way: the HUD warns you 300 m before a camera (further at speed).",
                   ui.TEXT, 13, P["muted"])
        for i, f in enumerate(fines):
            ry = y + i * 34
            p.text(x, ry + 6, time.strftime("%H:%M", time.localtime(_num(f.get("t")))), ui.HEAD, 12.5, P["muted"])
            p.text(x + 70, ry + 6, f"{f.get('speed')} in a {f.get('limit')} zone ({f.get('kind')})", ui.TEXT, 13, P["fg"], maxw=w - 420)
            gone = bool(f.get("voided"))      # paid back by the career: it was inside an EVO event (roads closed)
            p.text(x + w - 160, ry + 6, fmt_eur(0 if gone else f.get("money"), core.currency)
                   + (f" \u00b7 {f.get('points')} pt" if f.get("points") and not gone else ""),
                   ui.HEAD, 12.5, P["muted"] if gone else P["danger"], anchor="ne")
            p.text(x + w, ry + 6, {"warning": "warning", "plate": "plate not read"}.get(f.get("voided"), "event: void") if gone
                   else "sent" if f.get("sent") else "practice", ui.TEXT, 12, P["muted"], anchor="ne")     # 6.2: police2 W/F

    def _plate_card(self, ui, x, y, w):
        """2026-12-20 (6.2, police2 F/I, 4.6): the driver's plate: a fake one fitted (and what it does), the cars in
        the impound (released in F7 > Garage). -> the y below it."""
        P, p = ui.pal, ui.paint
        core = self.rp.core
        pl = core.plates or {}
        fake, imp = pl.get("fake"), pl.get("impounded") or []
        ui.card(x, y, w, 96, accent=bool(fake or imp))
        p.text(x + 20, y + 14, "PLATE", ui.COND, 19, P["fg"])
        if fake:
            p.text(x + 110, y + 16, f"Fake plate on the {fake['name']}", ui.TEXT, 13.5, P["warn"], bold=True, maxw=w - 130)
            p.wrap(x + 20, y + 44, "Cameras can't read it. No realism bonus. Police can still check it.", ui.TEXT, 12, P["muted"], w - 40, 2)
        elif imp:
            p.text(x + 110, y + 16, "Your own plates", ui.TEXT, 13.5, P["fg"], maxw=w - 130)
        else:
            p.text(x + 110, y + 16, "Your own plates", ui.TEXT, 13.5, P["fg"], maxw=w - 130)
            p.wrap(x + 20, y + 44, "Fake plates: F7 > Garage. " + PLATE_HINT.split(". ", 1)[1], ui.TEXT, 12, P["muted"], w - 40, 2)
        if imp:
            names = ", ".join(i["name"] + (f" ({fmt_eur(i['fee'], core.currency)})" if i.get("fee") else "") for i in imp[:3])
            p.text(x + 20, y + (76 if fake else 46), f"In the impound: {names}. Release in F7 > Garage.", ui.TEXT, 12.5,
                   P["danger"], maxw=w - 40)
        return y + 108

    # -- Police
    def scr_police(self, ui, d):
        if self._off(ui, "police", "Police duty"):
            return
        P, p = ui.pal, ui.paint
        core = self.rp.core
        x, y, w = ui.CX, ui.CY, ui.CW
        y = self._note(ui, d, y)
        ui.card(x, y, w, 96, accent=core.duty.on)
        p.text(x + 20, y + 16, "POLICE DUTY", ui.COND, 20, P["fg"])
        ok, why = R.police_eligible(core.rules, core.locked(), core.wanted(), core.xp)   # 6.2: the career's lock only
        p.text(x + 20, y + 50, "On duty: wanted drivers show on your map in red" if core.duty.on else
               ("You can go on duty" if ok else f"Not now: {why}"), ui.TEXT, 13.5, HUD_PAL["police"] if core.duty.on else P["muted"],
               maxw=w - 200)
        ui.toggle(x + w - 80, y + 34, core.duty.on, lambda: (core.set_duty(not core.duty.on), ui.render()))
        y += 108
        if core.wanted():                      # -- stars --
            y = core.star_box.card(ui, x, y, w, self.rp.net.payoff)
        # -- police stops --
        stops = self.rp.stops
        if stops is not None and stops.rules():
            return stops.draw(ui, x, y, w)
        # -- police stops --
        if core.plates_on():                   # 2026-12-20 (6.2, police2 P): plate checks share the page
            return self._police62(ui, d, x, y, w)
        b = R.bust_amounts(1, core.rules)
        pol = core.rules["police"]
        p.text(x, y, "WANTED DRIVERS", ui.COND, 19, P["fg"])
        p.text(x + w, y + 4, f"a bust pays you {_int(pol.get('officer_pct'), 50)} % of the fine (1 star: {fmt_eur(b['officer_pay'], core.currency)})",
               ui.TEXT, 12, P["muted"], anchor="ne")
        y += 32
        rows = core.bust_targets()
        if not core.duty.on:
            ui.notice(x, y, w, 130, "Go on duty first", f"Drive up behind a wanted driver. When they stop ({int(_num(pol.get('pullover_m'), 40))} m), press Bust.", "warn")
            return
        if not rows:
            ui.notice(x, y, w, 110, "Nobody is wanted right now", "Drivers who flash cameras far too fast get wanted stars.", "check")
            return
        for i, o in enumerate(rows[:7]):
            ry = y + i * 62
            ui.card(x, ry, w, 56)
            st = max(0, min(3, _int(o.get("stars"))))
            p.text(x + 18, ry + 28, _txt(o.get("name"), 30), ui.TEXT, 14.5, P["fg"], anchor="w", bold=True, maxw=300)
            p.text(x + 340, ry + 28, "\u2605" * st, ui.HEAD, 16, P["danger"], anchor="w")
            p.text(x + 440, ry + 28, f"{fmt_dist(o.get('d'))} \u00b7 {int(_num(o.get('v')))} km/h \u00b7 {_txt(o.get('car'), 30)}",
                   ui.TEXT, 12.5, P["muted"], anchor="w", maxw=w - 640)
            p.button(x + w - 140, ry + 10, 120, 36, "Bust", (lambda n=o.get("name"): self._bust(n)) if o["can"] else None, "bad", 12)

    def _bust(self, name):
        if self.rp.net.bust(name):
            self._toast("wait", f"Bust {name}: the website checks it")
        else:
            self._toast("err", "Sign in first: F7 > Settings > Sign in with Steam")

    def _police62(self, ui, d, x, y, w):
        """2026-12-20 (6.2, police2 P, 4.6): with plate checks on, one list of the drivers near me: Bust for a wanted
        one, "Check plate" for anyone stopped next to me (at most 6 rows; 1280x720, no scrolling)."""
        P, p = ui.pal, ui.paint
        core = self.rp.core
        pol = core.rules["police"]
        b = R.bust_amounts(1, core.rules)
        p.text(x, y, "DRIVERS NEAR YOU", ui.COND, 19, P["fg"])
        p.text(x + w, y + 4, f"a bust pays you {_int(pol.get('officer_pct'), 50)} % of the fine (1 star: "
               f"{fmt_eur(b['officer_pay'], core.currency)})", ui.TEXT, 12, P["muted"], anchor="ne")
        y += 30
        p.wrap(x, y, PLATE_HINT, ui.TEXT, 12.5, P["muted"], w, 2)
        y += 40
        if not core.duty.on:
            ui.notice(x, y, w, 130, "Go on duty first", f"Drive up to a driver. When they stop ({int(_num(pol.get('pullover_m'), 40))} m): Bust, or check the plate.", "warn")
            return
        bust = {o.get("name"): o for o in core.bust_targets()}
        rows = core.plate_targets()
        if not rows:
            ui.notice(x, y, w, 110, "Nobody near you", "Drive up to a driver: the ones within 100 m show here.", "check")
            return
        for i, o in enumerate(rows[:6]):
            ry = y + i * 62
            ui.card(x, ry, w, 56)
            st = max(0, min(3, _int(o.get("stars"))))
            p.text(x + 18, ry + 28, _txt(o.get("name"), 30), ui.TEXT, 14.5, P["fg"], anchor="w", bold=True, maxw=300)
            if st:
                p.text(x + 330, ry + 28, "\u2605" * st, ui.HEAD, 16, P["danger"], anchor="w")
            p.text(x + 420, ry + 28, f"{fmt_dist(o.get('d'))} \u00b7 {int(_num(o.get('v')))} km/h \u00b7 {o.get('car')}",
                   ui.TEXT, 12.5, P["muted"], anchor="w", maxw=w - 720)
            p.button(x + w - 290, ry + 10, 140, 36, "Check plate", (lambda n=o["name"]: self._plate(n)) if o["can"] else None,
                     "ghost", 12)
            bo = bust.get(o["name"])
            if bo is not None:
                p.button(x + w - 140, ry + 10, 120, 36, "Bust", (lambda n=o["name"]: self._bust(n)) if bo.get("can") else None,
                         "bad", 12)

    def _plate(self, name):
        if self.rp.net.plate(name):
            self._toast("wait", f"Plate check {name}: the website checks it")
        else:
            self._toast("err", "Sign in first: F7 > Settings > Sign in with Steam")

    # -- Map driven
    def scr_map(self, ui, d):
        if self._off(ui, "map", "Map driven"):
            return
        P, p = ui.pal, ui.paint
        core = self.rp.core
        x, y, w = ui.CX, ui.CY, ui.CW
        mw = 560
        mc = ui.tk.Canvas(ui.cv, width=int(mw * ui.S), height=int(560 * ui.S), bg=P["sky"], highlightthickness=0, bd=0)
        ui.cv.create_window(x * ui.S, y * ui.S, window=mc, anchor="nw", tags=("art",))
        p.kids.append(mc)
        self._draw_cells(mc, core, mw * ui.S, 560 * ui.S, P)
        rx, rw = x + mw + 16, w - mw - 16
        pct = core.map_pct()
        tier = R.map_tier(pct, core.rules)
        ui.card(rx, y, rw, 200, accent=True)
        p.text(rx + 20, y + 16, "MAP DRIVEN", ui.COND, 20, P["fg"])
        p.text(rx + 20, y + 50, f"{pct:.1f} %", ui.COND, 46, P["fg"])
        p.text(rx + 20, y + 112, tier.get("title") or "No title yet", ui.TEXT, 15, P["accent"], bold=True)
        nx = tier.get("next")
        if nx:
            p.bar(rx + 20, y + 146, rw - 40, 10, pct / max(0.1, _num(nx["pct"])))
            p.text(rx + 20, y + 164, f"{nx['title']} at {nx['pct']} %: {fmt_eur(nx['pay'], core.currency)}", ui.TEXT, 12.5, P["muted"],
                   maxw=rw - 40)
        y2 = y + 214
        for i, t in enumerate(map_tiers(core.rules)):
            got = pct >= _num(t["pct"])
            p.icon(rx + 14, y2 + i * 30 + 10, "check" if got else "lock", 13, P["money"] if got else P["dim"])
            p.text(rx + 34, y2 + i * 30, f"{t['pct']} %  {t.get('title', '')}", ui.TEXT, 13, P["fg"] if got else P["muted"], maxw=rw - 160)
            p.text(rx + rw, y2 + i * 30, fmt_eur(t.get("pay"), core.currency), ui.HEAD, 12.5, P["money"] if got else P["muted"], anchor="ne")
        held = len(core.counted.intersection(core.cells.hold))     # 6.1 (contract 3): taken, career not counted yet
        p.wrap(rx, y + 400, f"{core.cells.counted_mine():,} of {len(core.counted):,} road squares (50 m) of the public roads "
               "you can drive in EVO's Eifel" + (f" (+{held:,} waiting for the career's count)" if held else "") +
               ". Every new square counts once; the website pays each title once.",
               ui.TEXT, 12, P["muted"], rw, 4)
        p.text(rx, y + 540, ATTRIBUTION, ui.TEXT, 11, P["dim"], maxw=rw)

    def _draw_cells(self, mc, core, W_, H_, P):
        cells = core.counted
        if not cells:
            return
        xs, zs = [], []
        for c in cells:
            a, b = c.split(":")
            xs.append(int(a))
            zs.append(int(b))
        x0, x1, z0, z1 = min(xs), max(xs), min(zs), max(zs)
        sc = min((W_ - 20) / max(1, x1 - x0 + 1), (H_ - 20) / max(1, z1 - z0 + 1))
        ox, oz = (W_ - sc * (x1 - x0 + 1)) / 2, (H_ - sc * (z1 - z0 + 1)) / 2
        mine, hold = core.cells.mine, core.cells.hold
        acc = P["accent"]
        dim = P["line2"]
        half = _mix(acc, dim, 0.5)             # 6.1: taken by the website, the career's count not in yet
        sz = max(1.0, sc)
        for c, cx, cz in zip(cells, xs, zs):
            px, pz = ox + (cx - x0) * sc, oz + (cz - z0) * sc
            mc.create_rectangle(px, pz, px + sz, pz + sz, fill=acc if c in mine else half if c in hold else dim, width=0)
        s = core.sample
        if s:
            px, pz = ox + (s["x"] / 50.0 - x0) * sc, oz + (s["z"] / 50.0 - z0) * sc
            mc.create_oval(px - 5, pz - 5, px + 5, pz + 5, fill=P["fg"], outline=P["bg"])

    def _corner_pick(self, ui, x, y, w, h, corner, moved, cb):
        """6.1: a small screen: click a quarter to put the HUD in that corner. The middle half (the app's own HUD bar)
        is shaded; the chosen corner is lit (outlined only when the HUD was dragged away from it)."""
        P, p = ui.pal, ui.paint
        bw, bh = w * 0.2, h * 0.3
        for name in CORNERS:
            tag = ui.tag()
            left, top = name.endswith("left"), name.startswith("top")
            qx, qy = (x if left else x + w / 2), (y if top else y + h / 2)
            p.rect(qx, qy, w / 2, h / 2, P["panel"], tags=(tag,))                  # the click area: a quarter
            bx, by = (x + 4 if left else x + w - 4 - bw), (y + 4 if top else y + h - 4 - bh)
            on = name == corner
            p.rect(bx, by, bw, bh, (P["accent"] if not moved else P["panel"]) if on else P["raised"],
                   outline=P["accent"] if on else P["line2"], r=2, tags=(tag,))
            p.bind(tag, lambda n=name: cb(n))
        p.rect(x + w * 0.25, y + 3, w * 0.5, h - 6, P["raised"], r=2)
        p.text(x + w / 2, y + h / 2, "APP", ui.HEAD, 9, P["dim"], anchor="center")
        p.rect(x, y, w, h, "", outline=P["line2"], r=4)

    # -- voice --
    def scr_voice(self, ui, d):
        (self.rp.vc.draw(ui) if self.rp.vc is not None else self.scr_settings(ui, d))

    # -- Settings
    def scr_settings(self, ui, d):
        P, p = ui.pal, ui.paint
        rp, core = self.rp, self.rp.core
        c = rp.c
        x, y, w = ui.CX, ui.CY, ui.CW
        cw = (w - 12) / 2
        ui.card(x, y, cw, 600)
        p.text(x + 20, y + 18, "ROLEPLAY", ui.COND, 20, P["fg"])
        ry = y + 60

        RH = 58                                # 6.1: eight rows (was six of 66)

        def row(xx, label, sub, room=230):
            p.text(xx + 20, ry, label, ui.TEXT, 14, P["fg"], bold=True)
            p.text(xx + 20, ry + 22, sub, ui.TEXT, 12, P["muted"], maxw=cw - room)
            p.rect(xx + 16, ry + 50, cw - 32, 1, P["line"])

        def chips(names, on, cb, labels=None):
            cx = x + cw - 20
            for name in reversed(names):
                label = (labels or {}).get(name, name)
                wch = ui.font(ui.HEAD, 12).measure(label.upper()) / ui.S + 22
                cx -= wch
                p.chip(cx, ry + 4, label, on == name, lambda n=name: cb(n))
                cx -= 6
        row(x, "Voice", "turns, cameras and job news (Windows, offline)")
        ui.toggle(x + cw - 72, ry + 4, c.get("rp_voice") is True, lambda: rp.set_setting("rp_voice", not c.get("rp_voice") is True))
        ry += RH
        row(x, "Show me on the live map", "your car on the website map + others' minimaps")
        ui.toggle(x + cw - 72, ry + 4, c.get("rp_show_on_map") is True,
                  lambda: rp.set_setting("rp_show_on_map", not c.get("rp_show_on_map") is True))
        ry += RH
        row(x, "Roleplay HUD", "minimap, limit, route, job, fuel, licence")
        ui.toggle(x + cw - 72, ry + 4, c.get("rp_overlay", True) is True, lambda: rp.set_setting("rp_overlay", not c.get("rp_overlay", True) is True))
        ry += RH
        row(x, "Map view", f"north up, your way up or 3D (Ctrl+{rp.menu_key()})")
        chips(("north", "heading", "3d"), rp.map_view(), rp.set_map_view, {"north": "north", "heading": "my way", "3d": "3D"})
        ry += RH
        row(x, "Minimap size", "S, M (6.0's size) or L")
        chips(("S", "M", "L"), c.get("rp_map_size", "M"), lambda n: rp.set_setting("rp_map_size", n))
        ry += RH
        row(x, "HUD size", "small / normal / large")
        chips(("small", "normal", "large"), c.get("rp_overlay_size", "normal"), lambda n: rp.set_setting("rp_overlay_size", n))
        ry += RH
        row(x, "HUD corner", "never over the app's bar in the middle", 200)
        self._corner_pick(ui, x + cw - 20 - 96, ry - 3, 96, 54, c.get("rp_hud_corner", "top-left"),
                          bool(c.get("rp_hud_pos")), lambda n: rp.set_setting("rp_hud_corner", n))
        ry += RH
        row(x, "Move the HUD", "unlock, drag it with the mouse, lock it again")
        hud = rp.hud
        ui.toggle(x + cw - 72, ry + 4, hud is not None and not hud.locked, lambda: rp.unlock_hud(hud is not None and hud.locked))
        ry += RH
        p.button(x + 20, ry, 200, 34, "Test the voice", lambda: rp.voice_test(), "ghost", 11.5)
        if rp.vc is not None:                  # -- voice --
            p.button(x + cw - 220, ry, 200, 34, evo_voice.L("Voice control"), lambda: ui.mode.go("rp_voice"), "ghost", 11.5)
        # -- passengers --
        p.text(x + cw - 84, ry + 17, "Passengers and load", ui.TEXT, 14, P["fg"], bold=True, anchor="e", maxw=cw - 320)
        ui.toggle(x + cw - 72, ry + 4, c.get("rp_passengers", True) is True,
                  lambda: rp.set_setting("rp_passengers", not c.get("rp_passengers", True) is True))
        # -- passengers --
        rx = x + cw + 12
        ui.card(rx, y, cw, 600)
        p.text(rx + 20, y + 18, "STATUS", ui.COND, 20, P["fg"])
        ns = rp.net
        rows = (("Map", core.world_src or core.world_status), ("Map squares", f"{len(core.counted):,}"),
                ("Rules", "chilleddvs.com" if core.rules_src == "website" else "app (the website sent none)"),
                ("Position feed", f"{ns.status}" + (f" ({ns.error})" if ns.error else "")),
                ("Jobs key", "from the website" if core.driver_key else "shared board" if core.driver_key == "" else "waiting"),
                ("Actions", "through the F7 menu (signed in)" if core.act is not None else "practice: not signed in"),
                ("Voice", ("on" if c.get("rp_voice") else "off") + (f" ({core.voice.failed})" if core.voice.failed else "")),
                ("Version", f"EVO Roleplay {RP_VERSION}" + (" \u00b7 demo" if rp.demo else "")))
        ry = y + 60
        for label, val in rows:
            p.text(rx + 20, ry, label, ui.TEXT, 13, P["muted"])
            p.text(rx + cw - 20, ry, _txt(val, 60), ui.TEXT, 13, P["fg"], anchor="ne", maxw=cw - 180)
            ry += 34
        p.wrap(rx + 20, ry + 10, "Don't want roleplay? F7 > Settings > Turn roleplay off.", ui.TEXT, 12, P["dim"], cw - 40, 3)
        p.text(rx + 20, y + 560, ATTRIBUTION, ui.TEXT, 11, P["dim"], maxw=cw - 40)


# ---------------------------------------------------------------------------------------------- glue for run_live
class RPMode:
    """Ticked by run_live every loop (like DragMode / CareerMode / MenuMode). Reads telemetry at 10 Hz, feeds RPCore,
    posts positions, settles actions, draws the HUD and keeps the F7 roleplay pages fresh. Every part is wrapped:
    an error becomes one console line every 10 s at most."""

    def __init__(self, c, host, tele, menu=None, root=None, own_root=False, net=None, act_net=None, clock=time.time,
                 demo=False, voice=None, loader=None, here=None, screen=None, hud=True, gate=None):
        self.c, self.host, self.tele, self.menu, self.root, self.own_root = c, host, tele, menu, root, own_root
        self.clock, self.demo = clock, demo
        self.gate = gate                       # 6.1 (ZC-01): EifelGate (the static page) or None = never paused
        here = here or getattr(host, "HERE", os.getcwd())
        home = rp_home(host, here)             # 6.1 r3 (ZC-06): the files live in the app's own folder (APP_HOME);
        self.settings_path = None if demo else os.path.join(home, SETTINGS_FILE)        # 6.0's next to the app are
        self.settings_old = None if demo else os.path.join(here, SETTINGS_FILE)         # read while those are missing
        self.net = net if net is not None else RPNet(c["rp_pos_url"], c["rp_police_url"], c.get("drag_token", ""), host,
                                                    clock=clock).start()
        self.act_net = act_net
        signed = act_net is not None and getattr(act_net, "signed", False)
        self.voice = voice or (evo_voice.Speaker(c) if evo_voice is not None else Voice(c.get("rp_voice") is True))  # -- voice --
        self.core = RPCore(c, act=act_net.act if signed else None,
                           sent=(lambda: act_net.snapshot()["sent"]) if signed else None, clock=clock,
                           state_path=None if demo else os.path.join(home, STATE_FILE), voice=self.voice,
                           old_state_path=None if demo else os.path.join(here, STATE_FILE))
        self.core.net = {"status": self.net.status, "error": self.net.error}
        self.core.team.send = getattr(self.net, "team", None)      # -- group jobs --
        # -- map editor --
        url = str(c.get("rp_world_url") or "")
        self.edits = None                      # only the real app asks the website (not the demo, not a test's loader)
        if ME is not None and not demo and loader is None:
            self.edits = ME.Client(url[:-len("world.json")] + "map-edits.json" if url.startswith("https://")
                                   and url.endswith("/evo/world.json") else "", os.path.join(home, "rp_map_edits.json"),
                                   R, _bg, ua=getattr(host, "UA", "ChilledDVS-EVO-Drift"))
        # -- map editor --
        self.loader = loader if loader is not None else WorldLoader(c, here, host).start()
        self.hud = None
        if hud and root is not None and c.get("rp_overlay", True) is True:
            try:
                self.hud = RPHud(root, self.core, c, host, self.settings_path, screen=screen,
                                 settings_old=self.settings_old)
            except Exception as e:
                host._say(f"roleplay HUD disabled: {e!r}")
        # -- police stops --
        self.stops = None
        if _STOPS is not None:
            try:
                self.stops = _STOPS.StopsApp(self, screen=screen)
            except Exception as e:
                host._say(f"police stops disabled: {e!r}")
        # -- police stops --
        # -- ring --
        self.ring = None
        try:
            import evo_ring_app
            self.ring = evo_ring_app.RingMode(self, None if demo else home)
        except Exception as e:                 # an app without the module: everything else works
            host._say(f"ring laps disabled: {e!r}")
        # -- ring --
        # -- passengers --
        self.card, self.park, self._next_key = None, None, False
        if self.hud is not None and self.core.cabin is not None:
            self.card = _PAX.Card(self.hud, self.core.cabin, host, HUD_PAL)
            self.park = _PAX.Park(self.hud, self.core.cabin, host, HUD_PAL, self.card)
            self.core.cabin.sound = _PAX.Sounds(self.c).play
        if self.core.cabin is not None:
            self.core.cabin.can_take = self.card is not None
        # -- passengers --
        self.page = None
        if menu is not None:
            self.page = RPMenu(self)
            self.attach_menu(menu)
        self.read_at = self.hud_at = self.settle_at = self.pump_at = self.redraw_at = self.keys_at = 0.0
        self._view_key = False                 # 6.1: Ctrl + the menu key was down at the last look
        self.me_ver = None
        self.duty_posted = False             # the duty flag the website last heard (a bust needs it there)
        self.err = {}
        self.where = None                      # -- where -- evo_where.Where, set by the app's loop
        # -- social --
        self.social = SA.Glue(self) if SA is not None else None
        # -- social --
        # 2026-12-20 (6.2, plan C-4): the app sets this to an object with toast(kind, text, key) (its one toast queue);
        # None: the 6.2 toasts show as 6.1's (console, and the menu's toast while F7 is open)
        self.app = None
        self.vc = evo_voice.Control(self) if evo_voice is not None else None       # -- voice --
        self.apply_settings()

    def attach_menu(self, menu):
        h = self.host
        h.MENU_SCREENS.update(RP_SCREENS)
        for k, v in RP_ART.items():
            h.MENU_ART.setdefault(k, v)
        h.MENU_ART.setdefault(CD.PAGE[2], CD.ART)                # -- condition --
        h.MENU_ART.setdefault("driver", RP_ART["rp"])            # the home tiles of the two sections
        h.MENU_ART.setdefault("police", RP_ART["rp_police"])
        for k, (ch, letter) in RP_ICONS.items():
            h.MENU_ICON.setdefault(k, ch)
            h.MENU_ICON_TEXT.setdefault(k, letter)
        menu.rp = self.page

    # -- the loop
    def tick(self, now, kmh=None):
        self._safe("settings", self.apply_settings)
        self._safe("telemetry", self._read, now)
        self._safe("world", self._world)
        self._safe("map edits", self._map_edits, now)      # map editor
        self._safe("career", self._me)
        self._safe("net", self._net, now)
        # -- social --
        if self.social is not None:
            self._safe("social", self.social.tick, now)
        # -- social --
        if now - self.settle_at >= SETTLE_S:
            self.settle_at = now
            self._safe("actions", self._settle)
            self._safe("board", self.core.refresh_board)
            if self.where is not None:         # -- where --
                self._safe("server", self._where, now)
        if self.vc is not None:                # -- voice --
            self._safe("voice", self.vc.tick, now)
        self._safe("toasts", self._toasts, now)
        if self.hud is not None and now - self.keys_at >= 0.05:
            self.keys_at = now
            self._safe("keys", self._keys)
        if self.hud is not None and now - self.hud_at >= self.hud_every():
            self.hud_at = now
            self._safe("hud", self._hud, now)
            # -- social --
            if self.social is not None:
                self._safe("messages", self.social.hud, now, self.hud.shown)
            # -- social --
            if self.card is not None:          # -- passengers --
                self._safe("passenger card", self.card.frame, now)
                self._safe("parking help", self.park.frame, now)
        if self.stops is not None:             # -- police stops --
            self._safe("police stops", self.stops.tick, now)
        # -- ring --
        if self.ring is not None:
            self._safe("ring display", self.ring.tick)
        # -- ring --
        self._safe("menu", self._menu, now)
        if self.own_root and self.root is not None and now - self.pump_at >= 0.05:
            self.pump_at = now
            self._safe("tk", self.root.update)

    def _safe(self, what, fn, *a):
        try:
            return fn(*a)
        except Exception as e:                 # roleplay never stops the scorer: one line per part per 10 s
            now = time.time()
            if now - self.err.get(what, 0) > 10:
                self.err[what] = now
                self.host._say(f"\n  [roleplay] {what} error: {e!r}")

    def _where(self, now):                     # -- where --
        ours = self.where.tick(now, self.core.live and not self.core.away and self.gate is not None
                               and self.gate.read(now) == "eifel")
        if ours:
            self.core.where_said = False       # the next visit elsewhere is told again
        self.core.set_elsewhere(ours is False)

    def _read(self, now):
        if now - self.read_at < SAMPLE_S:
            return
        self.read_at = now
        t_ring = time.perf_counter()           # -- ring -- the lap clock: taken right before the read
        s, live = self.tele.read(now)
        if self.gate is not None:              # 6.1 (ZC-01): roleplay only on the Eifel free roam ("unknown" runs)
            self.core.set_away(self.gate.read(now) == "away", now)
        self.core.feed(s, live)
        # -- ring --
        if self.ring is not None and self.ring.on:
            self._safe("ring", self.ring.sample, s, live, t_ring, self.ring.tyres())
        # -- ring --

    # -- map editor --
    def _map_edits(self, now):
        if self.edits is not None and self.core.world is not None:
            got = self.edits.poll(self.loader.world, now)
            if got is not None:
                self.core.set_edits(*got)
    # -- map editor --

    def _world(self):
        ld = self.loader
        if self.core.world is None and ld.status == "ready" and ld.world is not None:
            self.core.set_world(ld.world, ld.counted, ld.src)
            self.host._say(f"  [roleplay] Eifel map ready ({ld.src}, {len(ld.counted):,} road squares). {ATTRIBUTION}")
            if getattr(ld, "cache_saved", None) is False:     # 6.1 r3 (ZC-06): said, never silent (works from memory)
                self.host._say(f"  [roleplay] {MAP_NOT_SAVED}")
        elif ld.status == "failed" and self.core.world_status != "failed":
            self.core.world_status = "failed"
            self.host._say(f"  [roleplay] the map could not load: {ld.error}")

    def _me(self):
        src = self.menu.net if self.menu is not None else self.act_net
        if src is None:
            return
        ns = src.snapshot()
        if ns.get("version") != self.me_ver:
            self.me_ver = ns.get("version")
            self.core.update_me(ns.get("me"))
            # -- ring --
            if self.ring is not None:
                self.ring.update(ns.get("me"))
            # -- ring --
        if self.menu is None:
            if hasattr(src, "idle_s"):
                src.idle_s = self.idle_s(0)
            for kind, text in src.pop_events() if hasattr(src, "pop_events") else ():
                self.host._say(f"\n  [roleplay] {text}")

    def _net(self, now):
        for kind, status, j, extra in self.net.results():
            if kind == "pos":
                self.core.on_pos(status, j, extra)
                if self.stops is not None:             # -- police stops --
                    self._safe("police stops", self.stops.on_pos, status, j)
            elif kind == "stops" and self.stops is not None:       # -- police stops --
                self.stops.on_answer(status, j)
            elif kind == "bust":
                self.core.on_bust(status, j, extra)
            elif kind == "plate":                      # 2026-12-20 (6.2, police2 P)
                self.core.on_plate(status, j, extra)
            elif kind == "payoff":                     # -- stars --
                self.core.star_box.on_answer(status, j)
            elif kind == "team":                       # -- group jobs --
                self.core.team.on_op(status, j)
            elif kind == "trap":                       # -- speed traps --
                self.core.on_trap(status, j, extra)
        for w in self.core.gun.due(self.core.clock()):         # -- speed traps --
            self.net.trap(w)
        self.core.net = {"status": self.net.status, "error": self.net.error}
        s = self.core.sample
        moving = bool(s and s["kmh"] > MOVING_KMH) or self.core.team.active()      # -- group jobs --
        # -- police stops --
        if self.stops is not None and self.stops.fast():       # a stop is going on: every 2 s, also standing still
            moving = True
        # -- police stops --
        if self.net.due(now) and self.core.live:
            body, cells = self.core.pos_body(now)
            if self.stops is not None:         # -- police stops --
                body = self.stops.body(body)
            if body is not None:
                self.net.post_pos(body, cells, moving)
                self.duty_posted = self.core.duty.on
        if self.core.duty.on != self.duty_posted and self.net.status == "ok" and self.net.next_at - now > 1.0:
            self.net.next_at = now + 1.0                   # E2E 20/12: duty just changed: tell the website now (busts check it)
        if not moving and self.net.next_at - now > POS_PARKED_S and self.net.status == "ok":
            self.net.next_at = now + POS_PARKED_S
        if moving and self.net.status == "ok" and self.net.next_at - now > POS_MOVING_S:
            self.net.next_at = now + POS_MOVING_S          # just drove off: back to every 2 s

    def _settle(self):
        if self.core.sent_fn is not None and self.core.pending:
            self.core.settle(self.core.sent_fn())

    def _toasts(self, now):
        while self.core.toasts:
            kind, text = self.core.toasts.popleft()
            self.host._say(f"\n  [roleplay] {text}")
            if self.menu is not None and self.menu.state == "menu":
                self.menu.toast = (kind, text, now + 4.0 * (2 if kind == "err" else 1))
                self.menu.redraw(force=True)
        while self.core.toasts62:              # 2026-12-20 (6.2, plan 4.3): the app's one queue, else as above
            kind, text, key = self.core.toasts62.popleft()
            fn = getattr(self.app, "toast", None)
            if callable(fn):
                try:
                    fn(kind, text, key)
                    continue
                except Exception:
                    pass
            self.host._say(f"\n  [roleplay] {text}")
            if self.menu is not None and self.menu.state == "menu":
                self.menu.toast = ("ok" if kind == "money" else "info", text, now + 4.0)
                self.menu.redraw(force=True)

    # -- 2026-12-20 (6.2): settings, the HUD bar's pills, check-in
    def apply_settings(self):
        """F7 > Settings (plan 4.3) from the settings dict evo_drift passes, every loop (a few dict reads)."""
        st, core = settings62(self.c), self.core
        was = (core.share, core.rules_on)
        core.share, core.rules_on = st["share"], st["rules"]
        core.events_mode, core.crew_rings, core.event_pos = st["events"], st["crew_rings"], st["event_positions"]
        if (core.share, core.rules_on) != was:
            core.rules_changed()

    def car_pill(self):
        """Plan 4.2 (P2 5.7, CARS 4.1): (text, colour_key) of the HUD bar's car pill, or None: no car link in the
        position answers of the last 90 s (its part is off, Share my drive is off, not signed in, not on the Eifel free
        roam), or F7 is open. The app's HudBar also hides it while the drag pill or a Next item 1-3 shows.
        colour_key "ok" (own, starter, rented), "fg" (borrowed) or "muted" (unknown car, realism rules off)."""
        core = self.core
        if self.menu is not None and getattr(self.menu, "state", None) == "menu":
            return None
        if not core.share or core.away or core.act is None or core.car is None or not core.live \
                or self.clock() - core.car_t > PILL_FRESH_S:
            return None
        return car_pill_text(core.car, core.real, core.rules_on, core.shop_texts)

    def live_pill(self):
        """C2 10.10 Next item 1 / crews2 E8: (text, colour_key) while I am inside a live event's circle (me.ch_live of
        the position answers of the last 90 s), else None. The Events and challenges setting filters it."""
        core = self.core
        if core.ch_live is None or core.away or self.clock() - core.live_t > PILL_FRESH_S:
            return None
        return live_pill_text(core.ch_live, core.events_mode, [(g["id"], g["in"]) for g in core.going], core.crew_tag)

    def check_in(self, ch, label="Check in"):
        """C2 10.10 / K10: check in at an event: ch_rsvp {ch, going: true} through the app's action path, without a
        confirm box (plan 4.1). -> the action's id, or None (not signed in, a bad id)."""
        net = self.act_net
        if not isinstance(ch, str) or not CH_ID_RE.match(ch) or net is None or not getattr(net, "signed", False):
            return None
        try:
            return net.act("ch_rsvp", {"ch": ch, "going": True}, _txt(label, 60) or "Check in")
        except Exception:
            return None

    def hud_every(self):
        """6.1: seconds between HUD frames: ~13 a second while the car moves (or the HUD is being dragged), 4 parked."""
        s = self.core.sample
        moving = bool(s and s["kmh"] > 1.5) or (self.hud is not None and not self.hud.locked) \
            or (self.park is not None and self.park.shown)             # the ring fills while you stand
        return HUD_S if moving else HUD_PARKED_S

    def hud_rect(self):
        """2026-12-20 (6.1, contract 2): the roleplay overlay's rect on the screen, (x, y, w, h) in screen pixels, or
        None while it is hidden (off, the F7 menu open, no HUD). The app keeps its peek card, HUD bar and pills off it."""
        try:
            r = self.hud.rect() if self.hud is not None else None
            r = self.social.rect(r) if self.social is not None else r             # -- social --
            return self.park.union(self.card.union(r)) if self.card is not None else r          # -- passengers --
        except Exception:
            return None

    def _keys(self):
        """6.1: Ctrl + the menu key (Ctrl+F7) switches the minimap between 2D and 3D, also while EVO has the focus."""
        down_fn, codes = getattr(self.host, "_key_is_down", None), getattr(self.host, "VK_CODES", None)
        if down_fn is None or not codes:
            return
        self.core.team.keys(down_fn)           # -- group jobs --
        vk = codes.get(self.menu_key())
        down = bool(vk) and bool(down_fn(0x11)) and bool(down_fn(vk))          # VK_CONTROL
        if down and not self._view_key:        # review 20/12 (6.1): only 2D <-> 3D: the 2D choice (north / your way
            self.set_setting("rp_map_view", "2d" if self.map_view() == "3d" else "3d")     # up, rp_minimap) stays
            self.host._say(f"\n  [roleplay] minimap: {'3D' if self.map_view() == '3d' else '2D'}")
        self._view_key = down
        # -- passengers --
        cabin = self.core.cabin
        if cabin is not None:                  # Ctrl + F11: take the job on offer
            nk = codes.get(cabin.key())
            nd = bool(nk) and nk != vk and bool(down_fn(0x11)) and bool(down_fn(nk))
            if nd and not self._next_key and cabin.offer:
                cabin.take(self.clock())
            self._next_key = nd
        # -- passengers --

    def _hud(self, now):
        on = self.c.get("rp_overlay", True) is True
        if not on or not self.core.share:     # 2026-12-20 (6.2): no roleplay overlay with Share my drive off
            self.hud.hide()
            return
        if self.menu is not None and self.menu.state == "menu":
            self.hud.hide()                   # the menu has the screen
            return
        self.hud.render(now)
        self.hud.show()
        if not self.own_root:                 # 6.1: on the app's root: paint this frame now, not at its next update()
            self.hud.flush()                  # (every 20 ms with the HUD bar on, 100 ms for the career / menu roots)

    def _menu(self, now):
        m = self.menu
        if m is None or self.page is None:
            return
        if m.state == "menu" and m.nav.screen in RP_SCREENS and self.page.drawn_version != self.core.version \
                and now - self.redraw_at >= MENU_REDRAW_S and not m.nav.modal and not self.page.navpage.drag:  # -- nav --
            self.redraw_at = now
            m.redraw(force=True)

    def idle_s(self, idle):
        """How often the menu's MenuNet should read /api/evo-app/me while the menu is closed (evo_drift asks)."""
        if self.core.pending or self.core.star_box.wait is not None:       # -- stars --
            return 10
        return min(idle, 60) if idle else 60

    # -- settings
    def set_setting(self, key, value):
        if not set_ok(key, value):
            return
        self.c[key] = value
        if not self.demo and not save_rp_setting(key, value, self.settings_path, self.settings_old):
            self.core.toast("err", SETTING_SAVE_FAILED)        # 6.1 r3 (ZC-06): said, never silent
        if key == "rp_route":
            self.core.route_key = None         # the next sample works the route out again
        if key == "rp_voice":
            self.voice.set_enabled(value)
            if value:
                self.voice.say("Voice on.")
        elif self.vc is not None and key.startswith(("rp_vc_", "rp_vol_", "rp_voice_")):       # -- voice --
            self.vc.changed(key)
        elif key == "rp_hud_corner" and self.c.get("rp_hud_pos"):
            self.c["rp_hud_pos"] = ""                  # 6.1: picking a corner forgets the dragged spot
            if not self.demo:
                save_rp_setting("rp_hud_pos", "", self.settings_path, self.settings_old)
        if key in ("rp_overlay_size", "rp_map_size", "rp_hud_corner") and self.hud is not None:
            self.hud.set_size(value)
        if self.menu is not None:
            self.menu.redraw(force=True)

    def menu_key(self):
        return str(self.c.get("menu_key") or "F7").upper()

    def map_view(self):
        """6.1: "north" | "heading" (2D) | "3d" (rp_map_view + rp_minimap)."""
        if self.c.get("rp_map_view") == "3d":
            return "3d"
        return "heading" if self.c.get("rp_minimap") == "heading" else "north"

    def set_map_view(self, name):
        if name == "3d":
            self.set_setting("rp_map_view", "3d")
        elif name in ("north", "heading"):
            if self.c.get("rp_minimap") != name:
                self.set_setting("rp_minimap", name)
            self.set_setting("rp_map_view", "2d")

    def unlock_hud(self, unlock):
        if self.hud is None:
            return
        self.hud.set_locked(not unlock)
        if self.menu is not None:
            self.menu.toast = ("info", "HUD unlocked: close the menu and drag it" if unlock else "HUD locked",
                               self.clock() + 4.0)
            self.menu.redraw(force=True)

    def voice_test(self):
        if not self.voice.enabled:
            return self.page._toast("err", "Switch the voice on first")
        self.voice.say("In 300 metres, turn left. Speed camera ahead.")

    def close(self):
        # -- ring --
        if self.ring is not None:
            self._safe("ring", self.ring.close)
        # -- ring --
        self.core.save()
        if self.vc is not None:                # -- voice --
            self.vc.close()
        self.voice.stop()
        if self.gate is not None:              # 6.1: the static page's view
            self.gate.close()


def make(c, host, m, gm=None, menu=None, roots=()):
    """RPMode for run_live, or None. roots: the Tk roots run_live already updates (drift HUD, drag, career, menu);
    the HUD goes on the first one, else on a hidden root of its own (RPMode updates that one)."""
    rp_defaults(c, host)
    here = getattr(host, "HERE", os.getcwd())     # 6.1 r3 (ZC-06): the app's own folder, 6.0's file while it is missing
    load_rp_settings(c, os.path.join(rp_home(host, here), SETTINGS_FILE), os.path.join(here, SETTINGS_FILE))
    root, own = next((r for r in roots if r is not None), None), False
    if root is None and c.get("rp_overlay", True) is True:
        try:
            import tkinter as tk
            root, own = tk.Tk(), True
            root.withdraw()
        except Exception as e:
            host._say(f"roleplay HUD disabled: {e!r}")
    act_net = menu.net if menu is not None else None
    if act_net is None and str(c.get("drag_token") or "").strip():
        host.menu_defaults(c)
        act_net = host.MenuNet(c["menu_url"], c["menu_action_url"], c.get("drag_token", "")).start()
    opener = getattr(host, "open_named", None)   # 6.1 (ZC-01): the game's static page (track, online), read-only
    gate = EifelGate((lambda: opener(STATIC_SHM_NAMES)) if callable(opener) else None)
    mode = RPMode(c, host, Telemetry(m, gm, host), menu=menu, root=root, own_root=own, act_net=act_net, gate=gate)
    signed = mode.core.act is not None
    host._say("ROLEPLAY ON (EVO Roleplay %s): jobs, GPS, fuel, licence, police and map driven on the Eifel free roam. %s "
              "F7: Drive > Jobs / GPS, Driver, Police. F7 > Settings turns it off."
              % (RP_VERSION, "Signed in: jobs and fines count in your EVO Career." if signed else
                 ("Practice only: " + (mode.net.why_off or "F7 > Settings > Sign in with Steam to get paid") + ".")))
    return mode


# ---------------------------------------------------------------------------------------------- --rp-demo
class DemoTele:
    """Telemetry from a DemoDrive (no shared memory)."""

    def __init__(self, drive):
        self.drive = drive

    def read(self, now):
        return self.drive.sample(now), True


class DemoDrive:
    """A car that drives a polyline: speed from the road limit (or 50), a stop of hold_s at each stop point, fuel
    burnt at ~8 L / 100 km (x 20 so the gauge moves in a demo). paused: stands still (F8 in the demo)."""

    def __init__(self, world, points, stops=(), t0=0.0, fuel=48.0, frac_cap=70.0, hold_s=4.5, car="Toyota Supra MKIV"):
        self.world, self.pts = world, [tuple(p) for p in points]
        self.cum = [0.0]
        for a, b in zip(self.pts, self.pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        self.stops = sorted(stops)             # distances along the line where the car stops
        self.s, self.t, self.kmh = 0.0, t0, 0.0
        self.fuel, self.cap, self.hold_s, self.car = fuel, frac_cap, hold_s, car
        self.hold_until, self.paused = None, False
        self.heading = 0.0

    def _at(self, s):
        s = max(0.0, min(self.cum[-1], s))
        import bisect
        i = max(0, min(len(self.pts) - 2, bisect.bisect_right(self.cum, s) - 1))
        a, b = self.pts[i], self.pts[i + 1]
        seg = max(1e-6, self.cum[i + 1] - self.cum[i])
        u = (s - self.cum[i]) / seg
        return a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, math.atan2(b[1] - a[1], b[0] - a[0])

    def sample(self, now):
        dt = max(0.0, min(0.5, now - self.t))
        self.t = now
        x, z, h = self._at(self.s)
        if self.paused or self.s >= self.cum[-1]:
            want = 0.0
        elif self.hold_until is not None:
            want = 0.0
            if now >= self.hold_until:
                self.hold_until = None
                self.stops = [d for d in self.stops if d > self.s + 1]
        else:
            lim = None
            try:
                lim = self.world.limit_at(x, z, h)
            except Exception:
                lim = None
            want = float(min(lim or 50, 100))
            nxt = next((d for d in self.stops if d > self.s - 0.5), None)
            if nxt is not None:
                left = nxt - self.s
                want = min(want, max(0.0, math.sqrt(max(0.0, 2 * 3.0 * left)) * 3.6))
                if left < 1.5:
                    want, self.hold_until = 0.0, now + self.hold_s
        acc = 3.0 * 3.6 * dt
        self.kmh = min(want, self.kmh + acc) if want > self.kmh else max(want, self.kmh - 2 * acc)
        if self.kmh < 0.5 and want == 0.0:
            self.kmh = 0.0
        ds = self.kmh / 3.6 * dt
        self.s += ds
        self.fuel = max(0.0, self.fuel - ds / 1000.0 * 0.08 * 20)
        x, z, h = self._at(self.s)
        self.heading = h
        return {"t": now, "x": x, "y": 400.0, "z": z, "kmh": self.kmh, "h": h, "fuel_l": self.fuel,
                "fuel_frac": self.fuel / self.cap, "car": self.car, "driver": "Max Eifel"}


class DemoRPNet:
    """Stands in for RPNet in --rp-demo: nothing is sent; the answer has three made-up drivers around you."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self.signed, self.status, self.error, self.why_off = True, "ok", "", ""
        self.next_at, self.inflight = 0.0, False
        self._out = collections.deque()
        self.t0 = clock()

    def start(self):
        return self

    def due(self, now):
        return now >= self.next_at

    def post_pos(self, body, cells, moving):
        now = self.clock()
        self.next_at = now + (POS_MOVING_S if moving else POS_PARKED_S)
        a = (now - self.t0) / 20.0
        x, z = body["x"], body["z"]
        live = [{"name": "Lotte_88", "x": x + 160 * math.cos(a), "z": z + 160 * math.sin(a), "h": a + math.pi / 2, "v": 60,
                 "car": "BMW M2", "duty": False, "wanted_stars": 0, "job_kind": "taxi", "d": 160},
                {"name": "Officer Ronny", "x": x - 220, "z": z + 90 * math.sin(a), "h": 0.0, "v": 0, "car": "Audi RS3",
                 "duty": True, "wanted_stars": 0, "job_kind": None, "d": 238},
                {"name": "TurboTim", "x": x + 30, "z": z - 18, "h": 1.0, "v": 4, "car": "Porsche 911", "duty": False,
                 "wanted_stars": 2, "job_kind": None, "d": 35}]
        ans = {"ok": True, "server_time": int(now), "cells_taken": len(cells), "live": live,
               "me": {"name": "Max Eifel", "known": True, "shown": bool(body.get("show")), "wanted_stars": body.get("wanted", 0),
                      "duty": body.get("duty"), "driver_key": "de30de30de30de30"}}
        if body.get("duty"):
            ans["wanted"] = [{"name": "TurboTim", "x": x + 30, "z": z - 18, "h": 1.0, "v": 4, "car": "Porsche 911", "stars": 2,
                              "age_s": 1, "d": 35}]
        # -- social --
        if SA is not None and body.get("soc"):
            self.soc = getattr(self, "soc", None) or SA.Demo(self.clock)
            ans["soc"] = self.soc.answer(body)
        # -- social --
        self._out.append(("pos", 200, ans, cells))

    def bust(self, target):
        self._out.append(("bust", 200, {"ok": True, "item": {"status": "done", "result": "(demo) nothing was sent"}}, target))
        return True

    def payoff(self, stars):                   # -- stars --
        self._out.append(("payoff", 200, {"ok": True, "item": {"status": "done", "result": "(demo) nothing was sent"}}, None))
        return True

    def results(self):
        out = list(self._out)
        self._out.clear()
        return out


class DemoLoader:
    def __init__(self, world, counted, src):
        self.status, self.error = "ready", ""
        self.world, self.counted, self.src = world, counted, src


def demo_world(here):
    """(world, counted, src): eifel_world.json next to the app, else a small made-up village (for the tests)."""
    p = os.path.join(here, WORLD_FILE)
    if os.path.isfile(p):
        w = W.load_world(p)
        return w, frozenset(W.counted_cells(w)), "app folder"
    roads = [{"pts": [[0, 0], [400, 0], [800, 0]], "c": 3, "sp": 70, "name": "Hauptstrasse"},
             {"pts": [[400, 0], [400, 400], [400, 800]], "c": 4, "sp": 50, "name": "Ringweg"},
             {"pts": [[800, 0], [800, 400], [400, 400]], "c": 5, "sp": 50, "name": "Bachweg"}]
    w = W.make_test_world(roads, places=[("Testdorf", 400, 200, "town"), ("Neudorf", 800, 400)], fuel=[(410, 10)],
                          pois=[("bakery", 395, 790), ("hotel", 805, 395)], cameras=[(600, 0, 50, (1, 0))])
    return w, frozenset(W.counted_cells(w)), "made-up demo village"


def demo_drive(world, rules, day):
    """(DemoDrive points, stop distances, the job) of a delivery: from ~1 km before the pickup through every stop."""
    jobs = [j for j in R.make_jobs(world, rules, day, "de30de30de30de30", routes=False) if j["kind"] == "delivery"]
    job = jobs[0] if jobs else None
    if job is None:
        pts = [p for r in world.roads[:1] for p in r["pts"]]
        return pts, [], None
    stops = [job["pickup"]] + list(job["drops"])
    start = None
    for p in world.near(stops[0]["x"], stops[0]["z"], "places", 4000):
        if math.hypot(p["x"] - stops[0]["x"], p["z"] - stops[0]["z"]) > 600:
            start = (p["x"], p["z"])
            break
    start = start or (stops[0]["x"] + 500, stops[0]["z"])
    pts, marks = [], []
    cur = start
    for st in stops:
        rt = world.route(cur, (st["x"], st["z"]))
        seg = rt.points if rt is not None else [cur, (st["x"], st["z"])]
        if pts and seg and tuple(seg[0]) == tuple(pts[-1]):
            seg = seg[1:]
        pts += [tuple(p) for p in seg]
        pts.append((st["x"], st["z"]))
        cur = (st["x"], st["z"])
        d = 0.0
        for a, b in zip(pts, pts[1:]):
            d += math.hypot(b[0] - a[0], b[1] - a[1])
        marks.append(d)
    return pts, marks, job


class DemoStatic:
    """6.1 (ZC-01): a static page for the demo: the Eifel free roam online, another track (Spa) from away_at on."""

    def __init__(self, clock, away_at=None):
        self.clock, self.away_at = clock, away_at

    def read(self, size):
        away = self.away_at is not None and self.clock() >= self.away_at
        return (static_page("Spa", layout="GP", session="Practice") if away else static_page())[:size]


def run_demo(c, host, seconds=None, tk_ui=True, clock=time.time, sleep=time.sleep, steps=None, world=None,
             away_after=None):
    """--rp-demo: the HUD, the F7 roleplay pages and a delivery driven by a made-up car. No game, no network, nothing
    saved. F7 opens the menu (F8 stops / starts the car, like --menu-demo's pretend speed). tk_ui=False runs the logic
    only (tests: steps = number of 0.1 s steps on a fake clock; world = (World, counted, source) instead of the file).
    away_after (6.1, ZC-01): after this many seconds the made-up game is on another track (roleplay paused)."""
    c = host.menu_defaults(host.career_defaults(dict(c or {})))
    rp_defaults(c, host)
    c.update(roleplay=True, rp_voice=c.get("rp_voice") is True)
    c.setdefault("driver_name", "Max Eifel")
    world, counted, src = world or demo_world(host.HERE)
    t0 = clock()
    day = R.brussels_time(t0)[0]
    pts, marks, job = demo_drive(world, R.rules(LOCAL_RULES, day), day)
    drive = DemoDrive(world, pts, marks, t0=t0)
    root = None
    menu = None
    mnet = host._DemoMenuNet(True, clock=clock)
    if tk_ui:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        cnet = host._DemoCareerNet()
        card = host._demo_card("Max Eifel", 12450, 1720, "Local", [])
        cnet.put(card, "ok", "", t0)
        career = collections.namedtuple("DemoCareer", "net")(cnet)
        menu = host.MenuMode(c, career, net=mnet, ui=lambda m: host.MenuUI(m, root), demo=True, clock=clock)
    gate = EifelGate(lambda: (DemoStatic(clock, None if away_after is None else t0 + away_after), "demo"))
    mode = RPMode(c, host, DemoTele(drive), menu=menu, root=root, own_root=False, net=DemoRPNet(clock), act_net=mnet,
                  clock=clock, demo=True, loader=DemoLoader(world, counted, src), hud=tk_ui, gate=gate)
    mode.tick(t0)
    mode.core.driver_key = "de30de30de30de30"
    mode.core.board = R.make_jobs(world, mode.core.rules, day, "de30de30de30de30", routes=False)
    mode.core.board_key = mode.core.board_wanted()
    if job is not None:
        mode.core.accept(job["id"], t0)
    host._say(f"roleplay demo ({src}): a delivery on a made-up car. {getattr(menu, 'key', 'F7')} opens the menu, "
              "F8 stops / starts the car, Ctrl-C ends it. Nothing is sent or saved.")
    f8 = False
    n = 0
    try:
        while True:
            now = clock()
            if seconds is not None and now - t0 >= seconds:
                break
            if steps is not None and n >= steps:
                break
            n += 1
            if tk_ui:
                down = host._key_is_down(host.VK_CODES["F8"])
                if down and not f8:
                    drive.paused = not drive.paused
                f8 = down
            mode.tick(now, drive.kmh)
            if menu is not None:
                menu.tick(now, drive.kmh)
            if root is not None:
                root.update()
            sleep(0.02 if tk_ui else 0.1)
    except KeyboardInterrupt:
        pass
    if root is not None:
        try:
            root.destroy()
        except Exception:
            pass
    mode.voice.stop()
    host._say("roleplay demo done.")
    return mode
