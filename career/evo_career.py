"""ChilledDVS EVO Career (2026-12-15): a free, online, shared career for AC EVO free roam (Eifel).

Part 1: money and XP from what the server log shows (no download, nothing in the game): finishing a free-roam
route, a first finish, a personal best, taking a route record, and races between players. XP gives a rank.
Part 2: an own page (/evo/me, Steam login) to spend it: a car garage, titles, a number plate, money bets on races;
plus a small capped payout for drag duels won in the drift app.
Part 3 (2026-12-16, both OFF until career_config.json switches them on; numbers approved by the owner 2026-12-16):
  daily contracts  the same 3 small jobs for every driver each local day, picked from a hash of the date
  achievements     25 one-time milestones with a badge and a one-time bonus
  plus fixes from the 16/12 audit: a bet is decided only by a race that started after the accept and reached the
  journal before its refund was shown; caps on PB/record bonuses; race pay needs 2 finishers; drag pay needs two
  careers; offer limits; robust journal/ledger files; no minute-by-minute re-export after the first bet.
Part 4 (approved by the owner 2026-12-16, five features, each OFF until career_config.json sets its "enabled": true; club
races with three levels; the chapters voucher is not approved and stays off; no part 1-3 number changed):
  medal times        bronze / silver / gold per route: set times from the config (dated rows), else automatic times
                     from the route record as it stood before that day once 2+ drivers finished it; each medal pays
                     once per route, a run is judged against the times of its own day (a medal is never taken back)
  story chapters     5 chapters in order, every goal a career total that never goes down (work done early counts when
                     you get there); chapters 3-5 give titles that cannot be bought; an optional club voucher (own switch);
                     a medal or contract goal waits while its feature is off (never left out: a later switch must not
                     reopen a finished chapter)
  weekly challenges  2 goals per ISO week (Monday 00:00 local), the same for everyone, picked from a hash of the week
                     like the daily contracts; paid the moment a driver reaches one. The picks read only the weekly block
                     (with its dated changes), never another feature's switch: medal_week comes with a changes row
  sponsor deals      a driver signs ONE made-up sponsor on /evo/me; a weekly bonus while its weekly terms hold (paid at
                     Sunday 23:59:59), small per-event bonuses on top of pay the career already gives; missing the
                     terms 2 weeks in a row ends the deal (no money is ever taken back)
  club races         pay an entry fee at a fee level on /evo/me; the next race on the server that 2+ drivers entered at
                     the same level START together (after their entry) decides; their fees are split by place among
                     them, a DNF loses the fee; entries time out (fee back) like bets; drivers without an entry are ignored

Files (home only, next to this script):
  career_journal.jsonl  runs + races from the server log (freeroam_board.py's Tracker); --rebuild remakes it.
  career_ledger.jsonl   everything that is NOT in the log: website actions (buy, sell, title, plate, bets) and
                        drag duel wins. Written only by this process; never touched by a rebuild.
  career_config.json    payouts, prices, the car list. Change a number and every wallet is recomputed.
  career_board.json     public export (names only) -> website Career tab.
  evo_private.json      own-page export keyed by private_key(steam id) -> pushed to the box by evo-sync.ps1.
The career is a pure function of journal + ledger + config (+ the clock, for bets that time out and for "today").

2026-12-17 (EVO-02 / R24, no number changed): the race and drag daily contracts can take the weekly challenges' rivals
gate ("min_racers" / "min_draggers" on the contract type: that many drivers with a counted race finish / a drag win in
the "recent_days" before the day, default the weekly block's 28). The defaults set no gate, so every day already shown
stays the same; switch it on from the day after the go-live with a dated changes row in career_config.json:
  {"from": "YYYY-MM-DD", "types": {"race_win": {"min_racers": 3}, "drag_win": {"min_draggers": 3}}}
A bet or club entry whose drivers raced a race that opened its lobby BEFORE the accept / the entry now gets "missed"
(that race's end, lobby time and route) in evo_private.json, so the own page and the app can say why it did not count.

2026-12-17 (release 5.2, the owner: "Pool"): backing a driver. On /evo/me or in the app a driver puts a stake on ANOTHER
driver's next race (ledger "back"). The first race that driver STARTS after the back (within backs.window_minutes)
decides it; a backer who raced in it gets the stake back. Every back one race decides is one pool: the backers of the
winner share all of it by stake size; when nobody backed the winner, everybody did, the only money against the winner
is the winner's own backers' (one driver backing both racers), or the race did not count (race_min_finishers), every
stake goes back. The house adds and keeps nothing. No cancel: a back placed during a race
could otherwise be taken back once the race looked lost. Off until career_config.json sets "backs": {"enabled": true}.

2026-12-20 (EVO Roleplay 6.0, design section 5; every switch OFF until career_config.json sets "roleplay": {"enabled":
true, "<part>": {"enabled": true}}; the numbers are evo_rp.DEFAULTS, the proposal is PROPOSED_ROLEPLAY.json): eight
ledger kinds from the drift app / the website (through evo_actions.apply_once, "pk:<key>" app path included):
  rp_job     a job done: re-derived here from its id + day + the driver's jobs key (evo_rp.job_by_id on the world
             file), checked (today or yesterday, not done before, average <= max_avg_kmh, km driven, time limit, taxi
             day/night, licence not suspended) and paid from evo_rp.pay_breakdown with the chain counted from this
             ledger; jobs.daily_cap paid a day; a convoy bonus once min_finishers drivers with the same code finished
             the same convoy within its window (the earlier finishers get it the moment the later one arrives)
  rp_fine    a speed camera (fixed: the world file's camera, average: evo_rp.average_sections) at the camera's own
             limit; money by evo_rp.fine_info, licence points, wanted stars. Fines take what is in the wallet and the
             rest becomes "debt", paid from the next money that comes in (any pay)
  rp_fuel    litres the GAME's own tank gained (the owner 20/12: no virtual tank, no tow): always charged at fuel.price_per_l
             (+ remote_pct % away from a station, default 0; evo_rp.refuel_cost), at most RP_FUEL_MAX_L a refuel; what the wallet
             does not hold becomes debt. Each refuel position (rounded to 10 m) goes to rp_refuel_spots.json (home)
  rp_course  paid only when the wallet holds the fee (refused otherwise, the app says so)
  rp_bust    a police bust the website checked on the live tracks: the officer gets officer_pct of the fine (capped per
             day and per target), the target pays it (debt rule) and loses points; their wanted stars start again
  rp_cells / rp_cars   map cells and car names from the position feed (only new ones are kept); map tiers pay once
The world file (eifel_world.json, 5 MB) is read once per process on the first roleplay action that needs it, never at
import, never by compute(); exports read only eifel_cells.json. Exports while on: a "roleplay" block per driver in
evo_private.json, a "roleplay" card per active driver plus "explorers", "jobs" and "roleplay" (the numbers) in
career_board.json, and rp_seen_outside.json + rp_refuel_spots.json (home only, never pushed: cells driven outside the
counted set per 1 km square, refuel positions per 10 m spot; no names). Section 5b (the owner 20/12): crew entry tests
take roleplay stats (stat:jobs:n, deliveries, taxi_rides, convoys, taxi_stars = average x10, map_pct, clean_licence,
busts; they read 0 and are not offered while roleplay is off), convoys finished by crewmates only add
jobs.convoy.crew_bonus_pct, crew cards show crew_jobs_week, and weekly challenges may use deliveries_week,
taxi_stars_week (rides with 4+ stars) and convoys_week (picked only in weeks with jobs on; add them to the weekly
config with a dated "changes" row from a later Monday, like medal_week). With the switch off nothing of this is
computed or written: the exports are byte-identical to 5.2.

Usage:  python evo_career.py --rebuild     replay the whole server log into the journal (stop the board service
                                          first: this also seeds its Steam ID map). Journal entries older than
                                          the log's first event are kept, so a trimmed log loses nothing.
        python evo_career.py --show        recompute and print the table
        python evo_career.py --check-config new.json   what a config change would do (medals, chapters, wallets,
                                                      every payout it takes back, settings that look wrong)
"""
import base64
import bisect
import contextlib
import datetime
import functools
import hashlib
import itertools
import importlib
import importlib.util
import json
import math
import os
import re
import shutil
import sys
import threading
import time
import types
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
JOURNAL = os.path.join(HERE, "career_journal.jsonl")
LEDGER = os.path.join(HERE, "career_ledger.jsonl")
CONFIG = os.path.join(HERE, "career_config.json")
EXPORT = os.path.join(HERE, "career_board.json")
PRIVATE = os.path.join(HERE, "evo_private.json")
LOCK = os.path.join(HERE, "career.lock")
RP_SEEN = os.path.join(HERE, "rp_seen_outside.json")      # 6.0: home only, never pushed (see rp_seen_outside)
RP_SPOTS = os.path.join(HERE, "rp_refuel_spots.json")     # 6.0: home only, never pushed (see rp_refuel_spots)

_CARS = [  # (id, name, class): every car seen on our EVO boards so far (2026-12-15); add more in career_config.json
    ("ks_toyota_ae86_sprinter_trueno", "Toyota Sprinter Trueno AE86", "street"),
    ("ks_volkswagen_golf_r_mk8", "Volkswagen Golf R (Mk8)", "street"),
    ("ks_alpine_a290_b", "Alpine A290", "street"),
    ("ks_honda_s2000_ap1", "Honda S2000 (AP1)", "street"),
    ("ks_mazda_rx7_fd", "Mazda RX-7 (FD)", "street"),
    ("ks_toyota_supra_mkiv", "Toyota Supra (Mk IV)", "sports"),
    ("ks_bmw_m2_coupe", "BMW M2 Coupe", "sports"),
    ("ks_bmw_m3_e46_csl", "BMW M3 CSL (E46)", "sports"),
    ("ks_bmw_m4_csl", "BMW M4 CSL", "sports"),
    ("ks_honda_nsx_r", "Honda NSX-R", "sports"),
    ("ks_audi_rs_6_avant", "Audi RS 6 Avant", "sports"),
    ("ks_chevrolet_camaro_zl1", "Chevrolet Camaro ZL1", "sports"),
    ("ks_porsche_964_turbo_3_6", "Porsche 911 Turbo 3.6 (964)", "sports"),
    ("ks_porsche_992_gt3_rs", "Porsche 911 GT3 RS (992)", "super"),
    ("ks_ferrari_daytona_sp3", "Ferrari Daytona SP3", "super"),
    ("ks_porsche_718_cayman_gt4_cs_mr", "Porsche 718 Cayman GT4 Clubsport MR", "race"),
    ("ks_bmw_m4_gt3", "BMW M4 GT3", "race"),
    ("ks_ferrari_296_gt3", "Ferrari 296 GT3", "race"),
    ("ks_audi_r8_lms_gt3_evo_2", "Audi R8 LMS GT3 evo II", "race"),
    ("ks_mercedes_amg_gt2", "Mercedes-AMG GT2", "race"),
    ("ks_ktm_x_bow_gt2", "KTM X-Bow GT2", "race"),
    ("ks_porsche_992_gt3_r_rennsport", "Porsche 911 GT3 R rennsport", "race"),
    ("ks_ferrari_f40_lm", "Ferrari F40 LM", "race"),
    ("ks_dallara_exp", "Dallara EXP", "formula"),
    ("ks_ferrari_f2004", "Ferrari F2004", "formula"),
    ("ks_ferrari_sf_25", "Ferrari SF-25", "formula"),
]

DEFAULTS = {
    "_note": "EVO Career payouts and prices. Part 1 payouts and part 2 prices approved by the owner 2026-12-15. "
             "Change a number and every wallet is recomputed within a minute (past purchases keep the price paid). "
             "Part 3 approved by the owner 2026-12-16: personal_best/route_record paid_per_route_per_day, race_min_finishers, "
             "shop.bet offers_per_day/offers_per_pair_per_day, the contracts and achievements blocks (each still "
             "off until its enabled flag is set). drag_paid_per_opponent_per_day stays 0 (off). "
             "Part 4 approved by the owner 2026-12-16 (each off until its enabled flag is set; the chapters voucher stays off): the medals, "
             "chapters (its voucher has its own switch), weekly, sponsors and club blocks.",
    "currency": "EUR",
    "routes_total": 17,
    "finish": {"money": 400, "xp": 10, "paid_per_route_per_day": 5},
    "new_route": {"money": 250, "xp": 10},
    "personal_best": {"money": 150, "xp": 5, "paid_per_route_per_day": 6},     # cap: approved 2026-12-16
    "route_record": {"money": 500, "xp": 15, "paid_per_route_per_day": 1},     # cap: approved 2026-12-16
    "race_win": {"money": 300, "xp": 10},
    "race_per_driver_beaten": {"money": 200, "xp": 10},
    "races_paid_per_day": 10,
    "race_min_finishers": 2,                 # approved 2026-12-16: race pay only when 2+ drivers finished (1 = old rule)
    "drag_win": {"money": 150, "xp": 5},
    "drag_paid_per_day": 5,
    "drag_paid_per_opponent_per_day": 0,     # 2026-12-16: 0 = no extra limit (the owner picked token-verified drag pay instead)
    "ranks": [[0, "Tourist"], [100, "Weekend Driver"], [300, "Local"], [700, "Ring Regular"],
              [1500, "Club Racer"], [3000, "Eifel Hero"], [6000, "Ring Legend"]],
    "shop": {
        "classes": {"street": {"name": "Street", "price": 5000}, "sports": {"name": "Sports", "price": 15000},
                    "super": {"name": "Super", "price": 40000}, "race": {"name": "Race", "price": 60000},
                    "formula": {"name": "Formula and prototype", "price": 100000}},
        "starter_class": "street",
        "sell_back": 0.6,
        "cars": [{"id": i, "name": n, "class": k} for i, n, k in _CARS],
        "titles": [{"id": "rookie", "name": "Ring Rookie", "price": 1000},
                   {"id": "climber", "name": "Hill Climber", "price": 3000},
                   {"id": "nightowl", "name": "Night Owl", "price": 4000},
                   {"id": "launch", "name": "Launch Control", "price": 6000},
                   {"id": "greenhell", "name": "Green Hell Regular", "price": 10000},
                   {"id": "spender", "name": "Big Spender", "price": 25000}],
        "plate_price": 2000,
        "bet": {"min": 500, "max": 10000, "offer_minutes": 30, "race_window_minutes": 120,
                "offers_per_day": 10, "offers_per_pair_per_day": 3},           # offer limits: approved 2026-12-16
    },
    "contracts": {
        "_note": "Daily contracts (approved by the owner 2026-12-16): the same 3 for every driver, new at "
                 "local midnight, routes picked only from routes finished before that day. Editing this block recomputes "
                 "every day since start; to change something from a date on, add {\"from\": \"YYYY-MM-DD\", ...} to changes.",
        "enabled": False,
        "start": "2026-12-17",
        "per_day": 3,
        "salt": "1",
        "route_window_days": 60,
        "exclude_routes": [],
        "slots": [["finish_route"], ["beat_time"], ["routes_count", "race_win", "drag_win"]],
        "types": {
            "finish_route": {"name": "Finish {route}", "tag": "Route", "money": 250, "xp": 10, "weight": 1},
            "beat_time": {"name": "Finish {route} in {target} or faster", "tag": "Time", "money": 400, "xp": 15, "weight": 1,
                          "slack_pct": 10, "max_slack_pct": 25},
            "routes_count": {"name": "Finish {count} different routes", "tag": "Tour", "money": 500, "xp": 20, "weight": 1,
                             "count": 3, "min_routes": 2},
            "race_win": {"name": "Win a race against another player", "tag": "Race", "money": 500, "xp": 20, "weight": 1},
            "drag_win": {"name": "Win a drag duel in the drift & drag app", "tag": "Drag", "money": 300, "xp": 10, "weight": 1},
        },
        "changes": [],
    },
    # 2026-12-16 achievements: one-time milestones with a badge and a one-time bonus. Approved by the owner 2026-12-16:
    # off until career_config.json says "achievements": {"enabled": true}. "list" replaces the whole default list.
    "achievements": {"enabled": False, "list": [
        {"id": "first_route", "name": "First Finish", "group": "Routes", "metric": "routes", "target": 1, "money": 500, "xp": 10, "order": 10,
         "desc": "Finish any free-roam route"},
        {"id": "routes_5", "name": "Explorer", "group": "Routes", "metric": "routes", "target": 5, "money": 2000, "xp": 25, "order": 20,
         "desc": "Finish 5 different routes"},
        {"id": "routes_10", "name": "Route Collector", "group": "Routes", "metric": "routes", "target": 10, "money": 5000, "xp": 50, "order": 30,
         "desc": "Finish 10 different routes"},
        {"id": "routes_all", "name": "Every Corner", "group": "Routes", "metric": "routes", "target": "all", "money": 15000, "xp": 100, "order": 40,
         "desc": "Finish every free-roam route on the map"},
        {"id": "pbs_10", "name": "Chasing Tenths", "group": "Speed", "metric": "pbs", "target": 10, "money": 1500, "xp": 20, "order": 50,
         "desc": "Beat your own best time 10 times"},
        {"id": "record_1", "name": "Record Breaker", "group": "Speed", "metric": "records", "target": 1, "money": 2000, "xp": 25, "order": 60,
         "desc": "Take a route record from another driver"},
        {"id": "records_held_3", "name": "King of the Eifel", "group": "Speed", "metric": "records_held", "target": 3, "money": 5000, "xp": 50,
         "order": 70, "desc": "Hold the record on 3 routes at the same time (routes with 2 or more drivers)"},
        {"id": "race_finish_1", "name": "Lights Out", "group": "Racing", "metric": "race_finishes", "target": 1, "money": 500, "xp": 10, "order": 80,
         "desc": "Finish a race against another player"},
        {"id": "race_win_1", "name": "First Win", "group": "Racing", "metric": "wins", "target": 1, "money": 1000, "xp": 20, "order": 90,
         "desc": "Win a race against other players"},
        {"id": "race_win_10", "name": "Ten Wins", "group": "Racing", "metric": "wins", "target": 10, "money": 5000, "xp": 50, "order": 100,
         "desc": "Win 10 races against other players"},
        {"id": "race_beat_3", "name": "Beat the Pack", "group": "Racing", "metric": "win_vs", "target": 3, "money": 2500, "xp": 25, "order": 110,
         "hidden": True, "desc": "Win a race with 3 or more drivers behind you"},
        {"id": "drag_1", "name": "Off the Line", "group": "Drag", "metric": "drag_wins", "target": 1, "money": 500, "xp": 5, "order": 120,
         "desc": "Win a drag duel in the drift & drag app"},
        {"id": "drag_25", "name": "Strip Regular", "group": "Drag", "metric": "drag_wins", "target": 25, "money": 3000, "xp": 25, "order": 130,
         "desc": "Win 25 drag duels"},
        {"id": "bet_won_1", "name": "Called It", "group": "Bets", "metric": "bets_won", "target": 1, "money": 1000, "xp": 0, "order": 140,
         "desc": "Win a race bet"},
        {"id": "bet_won_5", "name": "High Roller", "group": "Bets", "metric": "bets_won", "target": 5, "money": 3000, "xp": 0, "order": 150,
         "hidden": True, "desc": "Win 5 race bets"},
        {"id": "garage_1", "name": "Keys in Hand", "group": "Garage", "metric": "cars", "target": 1, "money": 500, "xp": 0, "order": 160,
         "desc": "Get your first car (the free starter car counts)"},
        {"id": "garage_5", "name": "Collector", "group": "Garage", "metric": "cars", "target": 5, "money": 5000, "xp": 0, "order": 170,
         "desc": "Have 5 cars in your garage at the same time"},
        {"id": "garage_classes", "name": "Full Spectrum", "group": "Garage", "metric": "classes", "target": "all", "money": 10000, "xp": 0,
         "order": 180, "hidden": True, "desc": "Have a car of every class in your garage at the same time"},
        {"id": "rank_local", "name": "Rank: Local", "group": "Ranks", "metric": "rank", "target": "Local", "money": 1000, "xp": 0, "order": 190,
         "desc": "Reach the rank Local"},
        {"id": "rank_club", "name": "Rank: Club Racer", "group": "Ranks", "metric": "rank", "target": "Club Racer", "money": 5000, "xp": 0,
         "order": 200, "desc": "Reach the rank Club Racer"},
        {"id": "rank_legend", "name": "Rank: Ring Legend", "group": "Ranks", "metric": "rank", "target": "Ring Legend", "money": 20000, "xp": 0,
         "order": 210, "desc": "Reach the rank Ring Legend"},
        {"id": "days_3", "name": "Coming Back", "group": "Loyalty", "metric": "days", "target": 3, "money": 1000, "xp": 10, "order": 220,
         "desc": "Drive on the Eifel server on 3 different days"},
        {"id": "days_7", "name": "Regular", "group": "Loyalty", "metric": "days", "target": 7, "money": 2500, "xp": 25, "order": 230,
         "desc": "Drive on the Eifel server on 7 different days"},
        {"id": "days_30", "name": "Eifel Resident", "group": "Loyalty", "metric": "days", "target": 30, "money": 10000, "xp": 75, "order": 240,
         "desc": "Drive on the Eifel server on 30 different days"},
        {"id": "clean_week", "name": "Clean Week", "group": "Loyalty", "metric": "streak_clean", "target": 7, "money": 5000, "xp": 50,
         "order": 250, "hidden": True, "desc": "Drive 7 days in a row without a DNF in a race"},
    ]},
    # 2026-12-16 approved by the owner (chapters-medals): medal times per route. Off until career_config.json says
    # "medals": {"enabled": true}. Numbers approved by the owner 2026-12-16.
    "medals": {
        "_note": "Medal times per route (approved by the owner 2026-12-16). A run earns the best medal whose time it meets (equal counts), "
                 "judged against the times valid on the run's day; each medal pays once per driver per route, a gold "
                 "also pays a skipped silver and bronze. routes: {\"<activity id>\": {\"gold\": \"1:45\", \"silver\": "
                 "\"1:54\", \"bronze\": \"2:13\"}} or a list of such rows with \"from\": \"YYYY-MM-DD\"; to change "
                 "times later ADD a row with from = tomorrow (editing a row rewrites history). Ints are milliseconds, "
                 "strings are m:ss(.fff) or seconds. Routes without set times get automatic times from the route record "
                 "(as it stood before that day) once min_drivers different drivers finished it.",
        "enabled": False,
        "start": "",                                   # "" = judge every run in the journal; "YYYY-MM-DD" = from that day on
        "kinds": ["TIMEATTACK", "SPRINT", "RACE"],     # kinds that get automatic times (set times work for any kind)
        "pay": {"bronze": {"money": 250, "xp": 5}, "silver": {"money": 500, "xp": 10}, "gold": {"money": 1000, "xp": 20}},
        "auto": {"enabled": True, "min_drivers": 2, "gold_pct": 103, "silver_pct": 112, "bronze_pct": 130, "round_ms": 1000},
        # proposal: the 3 routes driven so far, from their record (the only times there are) x the auto percentages
        "routes": {"18335403421119708122": {"gold": "1:45", "silver": "1:54", "bronze": "2:13"},     # Time Attack #8122
                   "6831132587020722815": {"gold": "1:53", "silver": "2:03", "bronze": "2:23"},      # Time Attack #2815
                   "7058693981942357548": {"gold": "2:15", "silver": "2:27", "bronze": "2:51"}},     # Time Attack #7548
    },
    # 2026-12-16 approved by the owner (chapters-medals): story chapters. Off until career_config.json says
    # "chapters": {"enabled": true}. "list" replaces the whole default list. Numbers approved by the owner 2026-12-16.
    "chapters": {
        "_note": "Story chapters (approved by the owner 2026-12-16): done in order; a goal is a career total (routes, PBs, medals, ...) "
                 "so what you did before a chapter opens counts the moment you get there. Each chapter pays once. "
                 "A goal whose feature is off (medal times, daily contracts) stays in its chapter and waits for that "
                 "feature (its text says so), so switching medals on later never reopens a chapter: switch medals on "
                 "with or before chapters, or every driver waits at chapter 2. voucher: one car of the listed classes "
                 "at pct off, once, after the named chapter (off until its own enabled flag is set).",
        "enabled": False,
        "voucher": {"enabled": False, "chapter": "club_night", "pct": 20, "classes": ["sports", "super", "race", "formula"]},
        "list": [
            {"id": "arrival", "name": "Arrival", "money": 1000, "xp": 15,
             "text": "A borrowed key, a paper map and a valley full of forest roads. Get your bearings in the Eifel "
                     "and find a car to call your own.",
             "goals": [{"metric": "routes", "target": 1, "text": "Finish any free-roam route"},
                       {"metric": "cars_got", "target": 1, "text": "Take your free starter car (or buy one) on /evo/me"},
                       {"metric": "finishes", "target": 3, "text": "Finish 3 runs (repeats count)"}]},
            {"id": "roads", "name": "Reading the Roads", "money": 2000, "xp": 20,
             "text": "Locals say every hill out here has a mind of its own. Learn a few routes until the corners "
                     "stop surprising you.",
             "goals": [{"metric": "routes", "target": 3, "text": "Finish 3 different routes"},
                       {"metric": "pbs", "target": 2, "text": "Beat your own best time twice"},
                       {"metric": "medals_bronze", "target": 1, "text": "Earn a bronze medal on any route"},
                       {"metric": "days", "target": 2, "text": "Drive on 2 different days"}]},
            {"id": "valley", "name": "A Name in the Valley", "money": 3000, "xp": 30,
             "title": {"id": "story_pumps", "name": "Known at the Pumps"},
             "text": "People at the fuel stop start to nod when you roll in. Take on the daily jobs and put your "
                     "own mark on the car.",
             "goals": [{"metric": "routes", "target": 5, "text": "Finish 5 different routes"},
                       {"metric": "contracts", "target": 3, "text": "Complete 3 daily contracts"},
                       {"metric": "style", "target": 1, "text": "Buy a title or a number plate"},
                       {"metric": "medals_silver", "target": 1, "text": "Earn a silver medal on any route"}]},
            {"id": "clock", "name": "Against the Clock", "money": 4000, "xp": 40,
             "title": {"id": "story_clock", "name": "Clock Chaser"},
             "text": "Stopwatches come out in the car park. The club only looks twice at drivers who hold a pace "
                     "on more than one road.",
             "goals": [{"metric": "medals_bronze", "target": 3, "text": "Earn a medal on 3 different routes"},
                       {"metric": "medals_silver", "target": 2, "text": "Earn silver or better on 2 routes"},
                       {"metric": "pbs", "target": 8, "text": "Beat your own best time 8 times"},
                       {"metric": "days", "target": 4, "text": "Drive on 4 different days"}]},
            {"id": "club_night", "name": "Club Night", "money": 5000, "xp": 50,
             "title": {"id": "story_club", "name": "Club Licence"},
             "text": "When the lobby fills up, the club goes racing. Line up against real drivers, bring the car "
                     "home, then bring it home first.",
             "goals": [{"metric": "race_finishes", "target": 3, "text": "Finish 3 races against other players"},
                       {"metric": "wins", "target": 1, "text": "Win a race against another player"},
                       {"metric": "days", "target": 5, "text": "Drive on 5 different days"}]},
        ]},
    # 2026-12-16 approved by the owner (weekly-sponsors): weekly challenges. Off until career_config.json says "enabled": true.
    # Like the contracts block: editing it recomputes every week since start; to change something from a week on,
    # add {"from": "YYYY-MM-DD" (a Monday), ...} to changes. Types merge per type.
    "weekly": {
        "_note": "Weekly challenges (approved by the owner 2026-12-16): the same goals for every driver each ISO week, "
                 "new on Monday 00:00 local, picked from a hash of the week; paid once per driver the moment the goal is reached. "
                 "medal_week has weight 0 (never picked): once medals are live, offer it from a LATER Monday with a "
                 "changes row {\"from\": \"YYYY-MM-DD\", \"types\": {\"medal_week\": {\"weight\": 2}}}; the medals "
                 "switch itself never changes a week's picks.",
        "enabled": False,
        "start": "2026-12-21",             # the first Monday with challenges (a later weekday: the Monday after it)
        "per_week": 2,
        "salt": "1",
        "route_window_days": 60,
        "recent_days": 28,                 # race / drag goals only when enough rivals raced / dragged in these days
        "exclude_routes": [],
        "slots": [["routes_week", "days_week", "improve_week", "route_week"],
                  ["contracts_week", "race_wins_week", "drag_wins_week", "medal_week"]],
        "types": {
            "routes_week": {"name": "Finish {count} different routes this week", "tag": "Tour", "money": 2500, "xp": 50,
                            "weight": 2, "count": 5, "min_routes": 3},
            "days_week": {"name": "Drive on {count} different days this week", "tag": "Regular", "money": 2000, "xp": 40,
                          "weight": 2, "count": 4},
            "improve_week": {"name": "Beat your best time from before this week on {count} routes", "tag": "Faster",
                             "money": 3000, "xp": 50, "weight": 1, "count": 3, "min_routes": 3},
            "route_week": {"name": "Route of the week: {route} in {target} or faster", "tag": "Time", "money": 3000, "xp": 50,
                           "weight": 2, "slack_pct": 5, "max_slack_pct": 15, "min_drivers": 1},
            "contracts_week": {"name": "Complete {count} daily contracts this week", "tag": "Contracts", "money": 3000, "xp": 50,
                               "weight": 2, "count": 8},
            "race_wins_week": {"name": "Win {count} races against other players, {count} different drivers beaten", "tag": "Race", "money": 4000,
                               "xp": 60, "weight": 1, "count": 2, "min_racers": 3},
            "drag_wins_week": {"name": "Win {count} drag duels against {count} different drivers", "tag": "Drag", "money": 2500,
                               "xp": 40, "weight": 1, "count": 3, "min_draggers": 3},
            # weight 0: off until a changes row from a Monday after medals went live sets a weight (see _note)
            "medal_week": {"name": "Earn {count} route medals this week", "tag": "Medal", "money": 3000, "xp": 50,
                           "weight": 0, "count": 3},
        },
        "changes": [],
    },
    # 2026-12-16 approved by the owner (weekly-sponsors): sponsor deals. Every sponsor is MADE UP (no real brand or company).
    # Off until career_config.json says "enabled": true. "deals" merge per sponsor id; {"enabled": false} on one
    # sponsor withdraws it (its drivers' deals end at the next Sunday 23:59:59, no money taken back).
    "sponsors": {
        "_note": "Sponsor deals (approved by the owner 2026-12-16): one made-up sponsor at a time, signed on /evo/me. "
                 "Weekly bonus at Sunday 23:59:59 when every weekly term held since signing; per-event bonuses on pay the "
                 "career already gives (inside its daily limits). Missing the terms miss_weeks_to_drop weeks in a row "
                 "ends the deal; a first week never counts as a miss. Nothing is ever charged.",
        "enabled": False,
        "start": "2026-12-21",
        "signs_per_week": 2,               # one switch a week at most: per-event bonuses cannot be collected from all sponsors
        "miss_weeks_to_drop": 2,
        "resign_days": 7,                  # a sponsor that dropped you signs you again this many days after the drop week
        "loyalty_step_pct": 10,            # +10 % weekly bonus per week already paid by this sponsor ...
        "loyalty_max_pct": 50,             # ... up to +50 %
        "event_cap_per_day": 500,          # per-event sponsor money per driver per local day
        "deals": {
            "kurvenkind": {"name": "Kurvenkind Coffee", "order": 10,
                           "tagline": "A roastery that likes drivers who see a lot of road.",
                           "requires": {}, "terms": {"routes": 3},
                           "weekly": {"money": 1500, "xp": 20}, "per": {"finish": 50}},
            "graufalke": {"name": "Graufalke Insurance", "order": 20,
                          "tagline": "Pays for steady drivers who bring the car home.",
                          "requires": {"rank": "Weekend Driver"}, "terms": {"days": 3, "max_dnf": 0},
                          "weekly": {"money": 2500, "xp": 30}, "per": {}},
            "funkenflug": {"name": "Funkenflug Spark Plugs", "order": 30,
                           "tagline": "Quick off the line or not at all.",
                           "requires": {"rank": "Weekend Driver"}, "terms": {"drag_wins": 3},
                           "weekly": {"money": 1500, "xp": 20}, "per": {"drag_win": 75}},
            "steilhang": {"name": "Steilhang Energy", "order": 40,
                          "tagline": "For drivers who chase tenths on the hill climbs.",
                          "requires": {"rank": "Local"}, "terms": {"improve": 2},
                          "weekly": {"money": 2000, "xp": 30}, "per": {"pb": 100}},
            "nachtschicht": {"name": "Nachtschicht Motor Oil", "order": 50,
                             "tagline": "Backs drivers who race other drivers, wheel to wheel.",
                             "requires": {"rank": "Ring Regular"}, "terms": {"races": 2, "max_dnf": 1},
                             "weekly": {"money": 3000, "xp": 40}, "per": {"race_finish": 150}},
            "schotterfrei": {"name": "Schotterfrei Tyres", "order": 60,
                             "tagline": "Wants its name on a serious car and on every corner of the map.",
                             "requires": {"rank": "Club Racer", "chapter": 3},
                             "terms": {"routes": 5, "garage": ["sports", "super", "race", "formula"]},
                             "weekly": {"money": 4000, "xp": 50}, "per": {"finish": 50, "contract": 100}},
        },
        "changes": [],
    },
    # 2026-12-16 club races: approved by the owner (three levels); off until "enabled": true.
    "club": {
        "_note": "Club races (approved by the owner 2026-12-16): enter on /evo/me at a fee level; the next race that 2+ drivers "
                 "entered at that level start together (it must start after their entry) decides. All their fees are "
                 "split by place (split: entered starters -> % per place, the table with the largest size <= the field); "
                 "a DNF loses the fee; nobody of them finished = fees back; no race in window_minutes = fee back. "
                 "house_pct adds money from the house to the pot (0 = none). To change split/bonus from a date on "
                 "(past races keep their pay), add {\"from\": \"YYYY-MM-DD\", ...} to changes.",
        "enabled": False,
        "levels": [{"id": "club", "name": "Club", "fee": 500},
                   {"id": "pro", "name": "Pro", "fee": 2000},
                   {"id": "elite", "name": "Elite", "fee": 5000}],
        "window_minutes": 120,
        "min_starters": 2,
        "entries_per_day": 6,
        "split": {"2": [100], "3": [65, 35], "4": [50, 30, 20], "5": [45, 30, 25], "6": [40, 25, 20, 15]},
        "house_pct": 0, "house_max": 2000, "house_min_finishers": 3,
        "finish_bonus": {"money": 250, "xp": 10, "min_finishers": 3, "paid_per_day": 3},
        "keep_results": 20,
        "changes": [],
    },
    "crews": {
        "_note": "Crews (the owner 2026-12-17): a driver founds a crew on /evo/me or in the app and leads it. The leader picks "
                 "who can join: open (anyone joins), invite (only drivers the leader invites) or test (drivers who meet "
                 "the crew's requirements join by themselves; the leader picks all or any of them). A requirement is "
                 "time:<KIND>:<route id> (beat the slowest member's best on that route; no member has a time = finish "
                 "it) or stat:<total>:<n> (routes, finishes, pbs, records, race_finishes, wins, drag_wins, contracts, "
                 "days, rank = XP). An application waits apply_days for the driver to pass; an invite lasts "
                 "invite_hours. create_fee is paid once by the founder (0 = free).",
        "enabled": False,
        "max_members": 8,
        "create_fee": 0,
        "max_requirements": 3,
        "apply_days": 7,
        "invite_hours": 48,
    },
    "backs": {
        "_note": "Backing a driver (the owner 2026-12-17, pool): a driver puts a stake on another driver's next race. The "
                 "first race that driver starts after the back, within window_minutes, decides it; a backer who raced "
                 "in it gets the stake back. All backs one race decides are one pool: the backers of the winner share "
                 "every stake by size. When nobody backed the winner, everybody did, or the race did not count, every "
                 "stake goes back. The house adds and keeps nothing. per_day backs a day, open_max open at once.",
        "enabled": False,
        "min": 500,
        "max": 10000,
        "window_minutes": 60,
        "per_day": 10,
        "open_max": 3,
    },
    # 2026-12-20 EVO Roleplay 6.0 (design section 5): every switch off. The numbers are evo_rp.DEFAULTS (merged under
    # this block per key, dicts deep), the proposal waiting for the owner is PROPOSED_ROLEPLAY.json.
    "roleplay": {
        "_note": "EVO Roleplay 6.0: jobs, speed cameras, licence points, fuel, police and map driven (design 2026-12-19, "
                 "numbers waiting for the owner in PROPOSED_ROLEPLAY.json). Nothing runs until enabled is true AND the part's "
                 "own enabled is true. Any number set here overrides evo_rp.DEFAULTS (dicts merge per key). world: the "
                 "eifel_world.json path, '' = next to this script (eifel_cells.json sits next to it).",
        "enabled": False,
        "world": "",
        "jobs": {"enabled": False},
        "cameras": {"enabled": False, "average": {"enabled": False}},
        "licence": {"enabled": False},
        "fuel": {"enabled": False},
        "police": {"enabled": False},
        "map": {"enabled": False},
    },
    # 2026-12-20 (6.2) INTEGRATION_62 2.3: the 6.2 blocks, every one off. A part runs only from its start (or its first
    # dated row); the numbers live in the modules (evo_progress, evo_challenges, evo_crews.DEFAULTS_V2 under
    # crews.v2, evo_police2), which bound them. Defaults never change after release: a change is a new dated row.
    # The shared rules (the established level and the pair weights) are fixed at E, dated rows only.
    "shared": {"established": {"days": 3, "km_day": 5}, "pair_days": 30, "pair_weights": [1, 0.5, 0.25], "changes": []},
    # -- cars --
    # CARS_RENT 2.3: own, rent or borrow a car. Flat keys (merged_config merges one level; texts is replaced whole);
    # the bounds are evo_cars.rent_rules.
    "rent": {"enabled": False, "start": "", "pct": 1, "grace_s": 60, "gap_s": 120, "piece_s": 600, "min_app": "6.0",
             "servers": ["nords"], "texts": {}},
    # -- cars --
    # -- progression 2.0 --
    "progress": {"enabled": False, "start": ""},
    # -- progression 2.0 --
    # -- challenges 2.0 --
    "challenges": {"enabled": False, "start": ""},
    # -- challenges 2.0 --
    # -- police2 --
    "police2": {"changes": []},
    # -- police2 --
    # -- first day --
    "first_day": {"enabled": False, "from": "", "reward": 300, "days": 14},     # evo_firstday.py: new drivers only
    # -- first day --
    # -- condition --
    # 2026-12-21: own cars wear with the km the website measures; repairs, service, insurance (evo_condition.DEFAULTS has
    # every number and its bounds). Needs "rent" on (the car link) and "progress" realism on (the website only measures
    # the km per car then); without them no car wears (config_warnings says so). "hits" (crash damage guessed by the app) is a switch
    # of its own: keep it false until it was tried in the game. Switch off with a dated row {"from": ..., "on": false}.
    "condition": {"enabled": False, "start": "", "hits": False, "changes": []},
    # -- condition --
    # -- police stops --
    "police_stops": {"changes": []},    # 2026-12-21 evo_stops: police stops between players, off without a dated row
    # -- police stops --
    # -- story --
    # 2026-12-22: the story "Box 7" (evo_story.py). Counts from start on ("YYYY-MM-DD HH:MM:SS"); pay may override a
    # chapter's money and xp. Next to the chapters block above, which stays as it is.
    "story": {"enabled": False, "start": "", "pay": {}},
    # -- story --
    # -- social --
    # sending money and the reward for roadside help, each from its own date; the numbers are evo_social.DEFAULTS
    "social": {"send": {"enabled": False, "from": ""}, "help": {"enabled": False, "from": ""}},
    # -- social --
    # -- speed rules --
    # 2026-12-21: the cruise switch (evo_speedrules): true lets drivers switch it on, from its "from" day
    "speed_rules": {"cruise": {"enabled": False, "from": "", "cooldown_s": 60, "max_minutes": 30, "per_day": 80}},
    # -- speed rules --
    # -- missions --
    "missions": {"changes": []},            # 2026-12-22: dated rows only; the numbers and their limits: evo_missions
    # -- missions --
    # -- property --
    # 2026-12-22: houses, businesses and crew headquarters on the map (evo_property.DEFAULTS has every number and
    # BOUNDS its limits). Off by default; stop it later with a dated row {"from": ..., "open": false}
    "property": {"enabled": False, "start": "", "changes": []},
    # -- property --
}
CONTRACT_TYPES =("finish_route", "beat_time", "routes_count", "race_win", "drag_win")   # also the fallback order
# -- missions --
CONTRACT_TYPES += ("jobs_day", "jobs_clean")    # only in a day's types while missions.daily is on (evo_missions.TYPES)
# -- missions --
KEEP_CONTRACT_DONE = 50
ACH_METRICS = ("routes", "finishes", "pbs", "records", "records_held", "race_finishes", "wins", "win_vs", "drag_wins",
               "bets_won", "cars", "classes", "titles", "plate", "rank", "days", "streak_clean",
               # 2026-12-20 (6.1, badges61.json "new_metrics"): medals, contracts, weekly, club, crew and roleplay
               "medals_bronze", "medals_silver", "medals_gold", "contracts", "weekly", "club_races", "club_wins", "crew",
               "jobs", "deliveries", "convoys", "taxi_rides", "busts", "map_pct", "five_star", "night_fares",
               "rp_earned", "rp_cars", "refuels", "courses", "fines", "busted",
               # 2026-12-20 (6.2) K50: the 6.2 metrics (the C2 and crews2 ones pay no money, K42; their rows come with
               # the step that opens each part)
               # -- cars --
               "cars_driven", "classes_driven", "rent_days",
               # -- cars --
               # -- crews 2.0 --
               "crew_hosted", "crew_visits", "crew_attended", "crew_vs_won", "crew_goals", "crew_builder",
               # -- crews 2.0 --
               # -- challenges 2.0 --
               "ch_played_mine", "ch_retaken", "ch_defended", "ch_answered", "ch_together", "ch_day_fastest",
               "ch_pioneer", "ch_duels_won", "ch_picks",
               # -- challenges 2.0 --
               )
ACH_ID_RE = re.compile(r"^[a-z0-9_]{1,40}$")
ACH_UNITS = {"routes": "routes", "finishes": "finishes", "pbs": "personal bests", "records": "records taken",
             "records_held": "records held", "race_finishes": "races finished", "wins": "wins", "win_vs": "drivers beaten",
             "drag_wins": "drag wins", "bets_won": "bets won", "cars": "cars", "classes": "classes", "titles": "titles",
             "plate": "plate", "rank": "XP", "days": "days", "streak_clean": "days in a row",
             "medals_bronze": "routes with a medal", "medals_silver": "routes with silver or gold",
             "medals_gold": "routes with gold", "contracts": "daily contracts", "weekly": "weekly challenges",
             "club_races": "club races", "club_wins": "club race wins", "crew": "crew", "jobs": "jobs done",
             "deliveries": "deliveries", "convoys": "convoy jobs", "taxi_rides": "taxi rides", "busts": "police busts",
             "map_pct": "% of the map driven", "five_star": "5-star taxi rides", "night_fares": "night fares",
             "rp_earned": "earned from jobs", "rp_cars": "cars driven", "refuels": "refuels", "courses": "driving courses",
             "fines": "fines", "busted": "times busted",
             # -- cars --
             "cars_driven": "cars driven", "classes_driven": "classes driven", "rent_days": "rent days",
             # -- cars --
             # -- crews 2.0 --
             "crew_hosted": "events hosted", "crew_visits": "crews visited", "crew_attended": "events attended",
             "crew_vs_won": "crew versus won", "crew_goals": "crew goals reached", "crew_builder": "crews built",
             # -- crews 2.0 --
             # -- challenges 2.0 --
             "ch_played_mine": "entries in your challenges", "ch_retaken": "records retaken",
             "ch_defended": "records defended", "ch_answered": "challenges answered", "ch_together": "Together weeks",
             "ch_day_fastest": "days fastest on the Route of the Day", "ch_pioneer": "Pioneer laurels",
             "ch_duels_won": "time duels won", "ch_picks": "picks done",
             # -- challenges 2.0 --
             }
# -- crews 2.0 --
# 2026-12-20 (6.2) K50: the badge counts CrewBook.person_facts(sid) holds; 0 while the book is off
ACH_CREW2_METRICS = ("crew_hosted", "crew_visits", "crew_attended", "crew_vs_won", "crew_goals", "crew_builder")
# -- crews 2.0 --
# -- challenges 2.0 --
# 2026-12-20 (6.2) K50: the badge counts Book.person_facts(sid) holds; 0 while the book is off
ACH_C2_METRICS = ("ch_played_mine", "ch_retaken", "ch_defended", "ch_answered", "ch_together", "ch_day_fastest",
                  "ch_pioneer", "ch_duels_won", "ch_picks")
# -- challenges 2.0 --
ACH_RP_KEYS = {"rp_earned": "earned", "refuels": "refuels", "courses": "courses", "fines": "fines_n",   # 6.1: a badge
               "busted": "busted_n", "busts": "busts_n"}                                               # = this rp count
#              (2026-12-20 (6.1 r3, D8a): "fines" counts the fines RECEIVED, voided by an event too: see rp_badges)
ACH_RP_JOBS = ("jobs", "deliveries", "convoys", "taxi_rides", "five_star", "night_fares")   # 6.1: counted over the jobs
RP_NIGHT_FARE = "Night fare"            # 6.1: evo_rp's night taxi title starts with this ("Night fare: A to B")
ACH_RP_METRICS = frozenset(ACH_RP_KEYS) | frozenset(ACH_RP_JOBS) | {"rp_cars", "map_pct"}   # 6.1: rp_badges() reads them
# 2026-12-20 (6.1 r3, D8b): police-record badges (Speed Demon, Caught Red-Handed) are the driver's own: never with a
# name in the public export (badge_latest, the badge count, the recent list); the own page and the app keep them
ACH_POLICE_METRICS = frozenset(("fines", "busted"))
MEDAL_TIERS = ("bronze", "silver", "gold")              # tier 1, 2, 3
TIME_RE = re.compile(r"^(?:(\d{1,3}):)?(\d{1,4})(?:\.(\d{1,3}))?$")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CH_METRICS = ("routes", "finishes", "pbs", "records", "race_finishes", "wins", "drag_wins", "contracts", "days",
              "cars_got", "style", "rank", "medals_bronze", "medals_silver", "medals_gold")
CH_NEEDS = {"medals_bronze": "medals", "medals_silver": "medals", "medals_gold": "medals", "contracts": "contracts"}
CH_WAITS = {"medals": " (comes with medal times)", "contracts": " (comes with daily contracts)"}   # goal text tail while off
CH_UNITS = {"routes": "routes", "finishes": "finishes", "pbs": "personal bests", "records": "records taken",
            "race_finishes": "races finished", "wins": "wins", "drag_wins": "drag wins", "contracts": "contracts",
            "days": "days", "cars_got": "cars", "style": "titles or plates", "rank": "XP",
            "medals_bronze": "routes with a medal", "medals_silver": "routes with silver or gold",
            "medals_gold": "routes with gold"}
WEEKLY_TYPES = ("routes_week", "days_week", "improve_week", "route_week", "contracts_week", "race_wins_week",
                "drag_wins_week", "medal_week")                         # also the fallback order
KEEP_WEEKLY_DONE = 50
SPONSOR_TERMS = ("routes", "days", "improve", "races", "drag_wins", "contracts", "drive_days", "models_week", "jobs",
                 "villages", "squares_week", "max_dnf", "garage")
SPONSOR_P2_TERMS = ("drive_days", "models_week", "jobs", "villages", "squares_week")   # 2026-12-20 issue 3: P2 week_count   # display order
SPONSOR_EVENTS = ("finish", "pb", "record", "race_finish", "drag_win", "contract")
KEEP_SPONSOR_PAST = 10
KIND_NAMES = {"TIMEATTACK": "Time Attack", "SPRINT": "Sprint", "DRIFT": "Drift", "CHECKPOINT": "Checkpoint", "RACE": "Race"}
KEEP_RECENT = 25
KEEP_HISTORY = 40
KEEP_CREW_LOG = 20                  # 5.2: crew steps (joined, invited, removed...) kept apart from the pay history
PLATE_RE = re.compile(r"^[A-Z0-9][A-Z0-9 \-]{0,7}$")
PLATE_BLOCK = ("FUCK", "SHIT", "CUNT", "NIGG", "FAG", "NAZI", "HITLER", "KKK", "RAPE", "WHORE", "SLUT", "COCK",
               "DICK", "PUSSY", "PENIS", "1488", "SIEG", "HEIL", "RETARD")
STEAM_RE = re.compile(r"^7656119\d{10}$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
# 2026-12-20 (6.2) Frozen names F1-F5: the 6.2 kinds as literals (the engine registers them without importing a module;
# test_contracts62 pins each tuple against the module's own)
# -- cars --
CAR_KINDS = ("car_use",)                # F3: from the system item rp_car_use; not a ledger action (never person())
# -- cars --
# -- crews 2.0 --
CREW2_KINDS = ("crew_look", "crew_text", "crew_profile", "crew_rename", "crew_setup", "crew_role", "crew_lead",
               "crew_review", "crew_report", "crew_pref")              # F2: evo_crews.KINDS
# -- crews 2.0 --
# -- challenges 2.0 --
C2_KINDS = ("ch_create", "ch_cancel", "ch_enter", "ch_leave", "ch_accept", "ch_decline", "ch_rsvp", "ch_fund",
            "ch_prefs", "ch_roster")                                    # F1: evo_challenges.KINDS
C2_SYS = ("ch_att",)                                                     # F1: evo_challenges.SYSTEM_KINDS (site only)
C2_ALL = C2_KINDS + C2_SYS
# -- challenges 2.0 --
# -- progression 2.0 --
P2_KINDS = ("drift",)                   # F4: from the system item rp_drift (none written in 6.2); not a ledger action
# -- progression 2.0 --
# -- police2 --
POLICE2_KINDS = ("fake_plate", "impound_release")                       # F5
# -- police2 --
LEDGER_ACTIONS = ("buy_car", "starter_car", "sell_car", "buy_title", "set_title", "plate",
                  "bet_offer", "bet_accept", "bet_decline", "bet_cancel", "sponsor_sign", "sponsor_quit",
                  "club_enter", "club_leave",
                  "crew_create", "crew_rules", "crew_join", "crew_withdraw", "crew_invite", "crew_leave", "crew_kick",
                  "back")
# -- cars --
LEDGER_ACTIONS += ("rent_car",)
# -- cars --
# -- crews 2.0 --
LEDGER_ACTIONS += CREW2_KINDS
# -- crews 2.0 --
# -- challenges 2.0 --
LEDGER_ACTIONS += C2_ALL                # ch_att counts for max_ledger_ts; the ledger branch hands them to the Book
# -- challenges 2.0 --
# -- progression 2.0 --
LEDGER_ACTIONS += ("prog_show",)
# -- progression 2.0 --
# -- police2 --
LEDGER_ACTIONS += POLICE2_KINDS
# -- police2 --
# -- condition --
COND_KINDS = ("car_repair", "car_insure")
LEDGER_ACTIONS += COND_KINDS
# -- condition --
# -- ring --
RING_KINDS = ("ring_ticket", "ring_school", "rp_lap")                    # evo_ring.KINDS
LEDGER_ACTIONS += RING_KINDS
# -- ring --
# -- social --
SOC_KINDS = ("soc_send", "soc_help")    # evo_social.KINDS: money to a driver, a paid roadside help (website only)
LEDGER_ACTIONS += SOC_KINDS
# -- social --
# -- property --
PROP_KINDS = ("prop_buy", "prop_sell", "prop_show")      # 2026-12-22: evo_property.KINDS
LEDGER_ACTIONS += PROP_KINDS
# -- property --
_NEEDS = {"activity": ("sid", "end"), "run": ("sid", "kind", "aid", "driver", "ms"), "race": ("kind", "aid", "players"), "drag": ("sid",),
          "buy_car": ("sid", "car"), "starter_car": ("sid", "car"), "sell_car": ("sid", "car"),
          "buy_title": ("sid", "title"), "set_title": ("sid", "title"), "plate": ("sid", "text"),
          "bet_offer": ("sid", "bet", "to", "stake"), "bet_accept": ("sid", "bet"), "bet_decline": ("sid", "bet"),
          "bet_cancel": ("sid", "bet"), "sponsor_sign": ("sid", "sponsor"), "sponsor_quit": ("sid", "sponsor"),
          "club_enter": ("sid", "entry", "level", "fee"), "club_leave": ("sid", "entry"),
          "crew_create": ("sid", "crew", "name"), "crew_rules": ("sid", "crew", "mode", "gate", "reqs"),
          "crew_join": ("sid", "crew"), "crew_withdraw": ("sid", "crew"), "crew_invite": ("sid", "crew", "to"),
          "crew_leave": ("sid", "crew"), "crew_kick": ("sid", "crew", "to"),
          "back": ("sid", "back", "to", "stake"),
          # 2026-12-20 roleplay 6.0: every amount is decided by check_action and stored in the entry (like a car price)
          "rp_cells": ("sid", "cells"), "rp_cars": ("sid", "cars"), "rp_job": ("sid", "job_id", "pay"),
          "rp_fine": ("sid", "cam_id", "money"), "rp_fuel": ("sid", "litres", "cost"),
          "rp_course": ("sid", "fee"), "rp_bust": ("sid", "target", "fine", "officer_pay"),
          "rp_tp": ("sid", "tps"),       # 6.1 (2026-12-20): teleports for the route names, no money (learn_route_names)
          # admin correction: money the server owner adds (or, negative, takes back) by hand, e.g. to repair a bug
          "admin_money": ("sid", "money")}
# 2026-12-20 (6.2) Frozen names F1-F5: the shape every 6.2 entry needs (the modules check everything else in their fold)
# -- cars --
_NEEDS.update({"rent_car": ("sid", "car", "price", "day"), "car_use": ("sid", "pieces")})
# -- cars --
# -- crews 2.0 --
_NEEDS.update({"crew_look": ("sid", "crew", "shape", "glyph", "c1", "c2"), "crew_text": ("sid", "crew", "field", "text"),
               "crew_profile": ("sid", "crew", "specs", "focus", "langs", "tone"),
               "crew_rename": ("sid", "crew", "name", "tag"),
               "crew_setup": ("sid", "crew", "titles", "members_events", "recruiters_review", "trial_days", "trial_auto",
                              "prize_share"),
               "crew_role": ("sid", "crew", "to", "role"), "crew_lead": ("sid", "crew", "to"),
               "crew_review": ("sid", "crew", "to", "ok"), "crew_report": ("sid", "crew", "why"),
               "crew_pref": ("sid", "crew", "named", "invites", "scout", "block")})
# -- crews 2.0 --
# -- challenges 2.0 --
_NEEDS.update({"ch_create": ("sid", "ch", "fmt", "terms"), "ch_cancel": ("sid", "ch"), "ch_enter": ("sid", "ch"),
               "ch_leave": ("sid", "ch"), "ch_accept": ("sid", "ch"), "ch_decline": ("sid", "ch"),
               "ch_rsvp": ("sid", "ch", "going"), "ch_roster": ("sid", "ch", "sids"), "ch_fund": ("sid", "ch", "amount"),
               "ch_prefs": ("sid", "prefs"), "ch_att": ("sid", "ch", "mins")})
# -- challenges 2.0 --
# -- progression 2.0 --
_NEEDS.update({"prog_show": ("sid", "scenes"), "drift": ("sid", "runs")})
# -- progression 2.0 --
# -- police2 --
_NEEDS.update({"fake_plate": ("sid", "car", "on", "price"), "impound_release": ("sid", "car", "fee"),
               "rp_plate": ("sid", "target", "car", "caught")})
# -- police2 --
# -- condition --
_NEEDS.update({"car_repair": ("sid", "car", "price", "what"), "car_insure": ("sid", "car", "price", "days"),
               "rp_hit": ("sid", "hits")})
# -- condition --
_NEEDS["rp_stars"] = ("sid", "station", "fee")      # -- stars --
# -- ring --
_NEEDS.update({"ring_ticket": ("sid", "price"), "ring_school": ("sid", "price"), "rp_lap": ("sid", "ms")})
# -- ring --
# -- social --
_NEEDS.update({"soc_send": ("sid", "to", "amount", "fee"), "soc_help": ("sid", "to", "pay", "gift")})
# -- social --
# -- group jobs --
_NEEDS["rp_group"] = ("sid", "job_id", "pay")      # 2026-12-22: evo_groups; the amount is decided at check time
# -- group jobs --
# -- property --
_NEEDS.update({"prop_buy": ("sid", "prop", "price", "place"), "prop_sell": ("sid", "prop"), "prop_show": ("sid", "prop", "on")})
# -- property --
# ── EVO Roleplay 6.0 (2026-12-20, design section 5) ──
RP_KINDS = ("rp_cells", "rp_cars", "rp_job", "rp_fine", "rp_fuel", "rp_course", "rp_bust",       # no rp_tow (the owner 20/12)
            "rp_tp")                    # 6.1: the fold skips rp_tp (no money, no roleplay state)
# -- police2 --
RP_KINDS += ("rp_plate",)               # 2026-12-20 (6.2) F5: a plate check (system item, the officer's), folded as rp_bust
# -- police2 --
# -- condition --
RP_KINDS += ("rp_hit",)                 # 2026-12-21: hard hits the app saw (no money; evo_condition reads them)
# -- condition --
# -- police stops --
_NEEDS.update({"rp_stop": ("sid", "act")})
RP_KINDS += ("rp_stop",)                # 2026-12-21: one police stop (evo_stops), amounts decided at check time


def _stops_rows(c):
    """police_stops.changes, None when the block is missing or no object (a typing mistake never stops the career)."""
    b = c.get("police_stops")
    return b.get("changes") if isinstance(b, dict) else None


# -- police stops --
RP_KINDS += ("rp_stars",)               # -- stars -- wanted stars paid off at a police station (evo_stars; system item)
# -- speed rules --
RP_KINDS += ("rp_cruise",)              # 2026-12-21: the cruise switch (evo_speedrules): no money, no fold of its own
_NEEDS["rp_cruise"] = ("sid", "on")
# -- speed rules --
# -- group jobs --
RP_KINDS += ("rp_group",)               # one paid car of a group job (system item)
# -- group jobs --
RP_CELL_RE = re.compile(r"^-?\d{1,6}:-?\d{1,6}$")      # "%d:%d" % (floor(x / 50), floor(z / 50)), like evo_actions
RP_CELLS_PER_DAY = 1500             # new map cells kept per driver per local day (~75 km of new road at 50 m a cell;
#                                     review 20/12: below the 4,703-cell map, so the tier money takes days of driving)
RP_JOB_OVERLAP_S = 60               # review 20/12: a job may overlap the driver's other jobs by this much at most
RP_FEED_SECS_PCT = 80               # the time sent must be >= this % of the drive the website saw (minus 30 s)
RP_SITE_AT_MAX_S = 2 * 86400        # 2026-12-20 (6.1 r3): a job's site stamp "at" counts at most this far back
RP_CID_RE = re.compile(r"^[0-9a-f]{16}\Z")  # 2026-12-20 (6.1 r3, D8d): the app's id of one action (= evo_actions._CID)
RP_FINE_REPEAT_S = 30               # one fine per camera per pass: a second one within this many seconds is refused
RP_TAXI_SLACK_S = 1800              # a fare's start (apply time - secs) may be this far on the wrong side of 20:00 / 06:00
RP_KEEP_CARS = 50                   # car names kept per driver
RP_KEEP_FINES = 50                  # fines kept per driver for the wanted level (the totals count every fine)
RP_KEEP_LOG = 10                    # fines / busts listed in the own export
RP_TOP = 10                         # drivers on the public explorers and jobs boards
RP_SEEN_SQUARE_M = 1000             # rp_seen_outside.json: cells outside the counted set per 1 km square
RP_FUEL_PER_DAY = 30                # security review 21/12: refuels a driver a day (a real day needs a handful)
RP_FUEL_MAX_L = 150                 # litres charged at most for one refuel (the app caps an event at the tank size)
RP_SPOT_M = 10                      # rp_refuel_spots.json: refuel positions rounded to this many metres
RP_KEEP_SPOTS = 2000                # refuel positions kept (the export groups them per rounded spot)
RP_CREW_STATS = ("jobs", "deliveries", "taxi_rides", "convoys", "taxi_stars", "map_pct", "clean_licence", "busts")
RP_CREW_UNITS = {"jobs": "jobs done", "deliveries": "deliveries", "taxi_rides": "taxi rides", "convoys": "convoy jobs",
                 "taxi_stars": "taxi rating x10 (last 20 rides)", "map_pct": "% of the map driven",
                 "clean_licence": "licence points", "busts": "police busts"}
RP_CREW_ONE = {"jobs": "job done", "deliveries": "delivery", "taxi_rides": "taxi ride", "convoys": "convoy job",
               "clean_licence": "licence point", "busts": "police bust"}
RP_WEEKLY_TYPES = ("deliveries_week", "taxi_stars_week", "convoys_week")     # in the pick pool only while jobs are on
RP_WORLD = "eifel_world.json"
RP_CELLS = "eifel_cells.json"
CLUB_ROUTE = "Club race"
BACK_ROUTE = "Back"
KEEP_BACK_RESULTS = 200             # decided back pools kept by the fold (the export shows the last 10)
KEEP_CLUB_RESULTS = 200             # decided club races kept by the fold (the export shows club.keep_results of them)
CREW_ROUTE = "Crew"
CREW_MODES = ("open", "invite", "test")
CREW_GATES = ("all", "any")
CREW_STATS = ("routes", "finishes", "pbs", "records", "race_finishes", "wins", "drag_wins", "contracts", "days", "rank")
CREW_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '&.!\-]{1,22}[A-Za-z0-9!.]$")       # 3 to 24 characters
CREW_TAG_RE = re.compile(r"^[A-Z0-9]{0,4}$")
CREW_REQ_RE = re.compile(r"^(?:time:([A-Z]{2,12}):([A-Za-z0-9_\-]{1,40})|stat:([a-z_]{2,20}):(\d{1,7}))$")
CREW_FINDER = 40                    # crews listed in a driver's own crew finder
CREW_UNIT_ONE = {"routes": "route", "finishes": "finish", "pbs": "personal best", "records": "record taken",
                 "race_finishes": "race finished", "wins": "win", "drag_wins": "drag win", "contracts": "contract",
                 "days": "day"}       # "1 win", not "1 wins"
SKIPPED = {}            # path -> unreadable lines in the last read_jsonl() of that file (a torn write, NULs)


def private_key(steam_id):
    """The own-page export key (server.py computes the same): no raw Steam IDs in the pushed file."""
    return hashlib.sha256(("evo-private:" + str(steam_id or "").strip()).encode("ascii", "ignore")).hexdigest()[:32]


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, obj, private=False):
    tmp = path + ".tmp"
    if private:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        f = os.fdopen(fd, "w", encoding="utf-8")
    else:
        f = open(tmp, "w", encoding="utf-8")
    with f:
        json.dump(obj, f, indent=None if private else 2, ensure_ascii=False)
    for attempt in range(10):          # Windows refuses the replace while the website has the file open
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.1)


def _save_if_changed(path, obj, private=False):
    """Write only when something besides "updated" changed: the relay pushes evo_private.json whenever its hash
    changes, so an idle recompute must not touch the file. -> True when written."""
    old = _load(path, None)
    if isinstance(old, dict):
        strip = lambda d: {k: v for k, v in d.items() if k != "updated"}   # noqa: E731
        if strip(old) == json.loads(json.dumps(strip(obj), ensure_ascii=False)):
            return False
    _save(path, obj, private)
    return True


@contextlib.contextmanager
def locked():
    """One writer at a time across processes: the board service (journal) and deploy/evo-relay.py (ledger)."""
    try:
        import msvcrt
    except ImportError:                 # not Windows: tests only
        yield
        return
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT)
    try:
        os.lseek(fd, 0, 0)
        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)     # retries for ~10 s, then OSError
        try:
            yield
        finally:
            os.lseek(fd, 0, 0)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def config():
    """career_config.json merged over the defaults (created with the defaults the first time). Part 1 configs
    without a "shop" get the default shop."""
    if not os.path.exists(CONFIG):
        _save(CONFIG, DEFAULTS)
    return merged_config(_load(CONFIG, {}))


def merged_config(user):
    """A career_config.json document merged over the defaults (one level deep, as config() always did)."""
    c = json.loads(json.dumps(DEFAULTS))
    for k, v in (user.items() if isinstance(user, dict) else []):
        if isinstance(v, dict) and isinstance(c.get(k), dict):
            c[k].update(v)
        else:
            c[k] = v
    return c


def _trace_rows(trace):
    """compute()'s trace -> {(sid, kind, key): row}, money and XP summed per key (a sponsor's per-event bonuses add
    up per day)."""
    out = {}
    for x in trace:
        k = (x["sid"], x["kind"], x["key"])
        if k in out:
            out[k]["money"] += x["money"]
            out[k]["xp"] += x["xp"]
        else:
            out[k] = dict(x)
    return out


def config_diff(entries, old_c, new_c, names=None, now=None):
    """--check-config: what a config change would do to every career (names only) -> lines. Medal and chapter
    changes are listed one by one: a medal that would disappear means a set-times row was edited in place.
    Review 2026-12-16: the net wallet change can hide a takeback (new medal pay outweighs a lost weekly row), so
    every one-off payout that disappears or shrinks is listed as LOST / LESS (daily contract, weekly challenge, story
    chapter, achievement, sponsor bonus, club race, bet), a finished chapter that reopens, a story title and the club
    voucher too; the driver's line then says PAY TAKEN BACK even when the wallet still goes up. This week's
    challenges and today's contracts must stay as shown: a change to them is listed (CHANGES MID-WEEK / TODAY)."""
    ta, tb = [], []
    a, b = compute(entries, old_c, names, now, trace=ta), compute(entries, new_c, names, now, trace=tb)
    ra, rb = _trace_rows(ta), _trace_rows(tb)
    tnames = title_names(old_c, a["ch_defs"])
    cur = lambda n: _money(new_c, n)                    # noqa: E731
    tier = lambda t: MEDAL_TIERS[t - 1] if t else "none"   # noqa: E731
    out, taken = [], 0
    for sid in sorted(set(a["people"]) | set(b["people"]), key=lambda s: (a["people"].get(s) or b["people"][s])["driver"].lower()):
        pa, pb = a["people"].get(sid), b["people"].get(sid)
        if not (pa and pa["name_ts"]) and not (pb and pb["name_ts"]):
            continue
        pa = pa or {"money": 0, "xp": 0, "medals": {}, "chapters": {}}
        pb = pb or {"money": 0, "xp": 0, "medals": {}, "chapters": {}}
        who = (pb.get("driver") or pa.get("driver"))
        lines, lost = [], 0
        for rk in sorted(set(pa["medals"]) | set(pb["medals"])):
            ma, mb = (pa["medals"].get(rk) or {}).get("tier", 0), (pb["medals"].get(rk) or {}).get("tier", 0)
            if ma != mb:
                kind, aid = rk.split(":", 1)
                lines.append(f"  medal {route_name(names, kind, aid)}: {tier(ma)} -> {tier(mb)}" + ("   <- LOST" if mb < ma else ""))
                lost += mb < ma
        for cid in sorted(set(pa["chapters"]) | set(pb["chapters"])):
            x, y = pa["chapters"].get(cid), pb["chapters"].get(cid)
            if x != y:
                row = ra.get((sid, "story", cid)) if x and not y else None
                lines.append(f"  chapter {cid}: {x or 'open'} -> {y or 'open'}" +
                             (f" (chapter pay {cur(row['money'])}, {row['xp']} XP)" if row else "") + ("   <- LOST" if x and not y else ""))
                lost += bool(x and not y)
        for t in [t for t in pa.get("titles") or [] if t not in (pb.get("titles") or [])]:
            lines.append(f"  title {tnames.get(t, t)}" + (" (the one shown on the board)" if pa.get("title") == t else "") + "   <- LOST")
            lost += 1
        if pa.get("voucher") and not pb.get("voucher"):
            used = pa.get("voucher_used")
            lines.append("  club voucher" + (f" (already used on the {used['name']})" if used else "") + "   <- LOST")
            lost += 1
        mine = sorted((k for k in ra if k[0] == sid), key=lambda k: (ra[k]["at"], k[1], k[2]))
        for k in mine:
            x, y = ra[k], rb.get(k)
            if y is None and k[1] != "story":           # a lost chapter is the chapter line above
                lines.append(f"  {k[1]} {x['at']}: {x['what']} ({cur(x['money'])}, {x['xp']} XP)   <- LOST")
            elif y is not None and (y["money"] < x["money"] or y["xp"] < x["xp"]):
                lines.append(f"  {k[1]} {x['at']}: {x['what']} {cur(x['money'])}, {x['xp']} XP -> "
                             f"{cur(y['money'])}, {y['xp']} XP   <- LESS")
            else:
                continue
            lost += 1
        gained = {}
        for k in rb:
            if k[0] == sid and k not in ra:
                gained[k[1]] = gained.get(k[1], 0) + 1
        if gained:
            lines.append("  new payouts: " + ", ".join(f"{n} {kind}" for kind, n in sorted(gained.items())))
        dm, dx = pb["money"] - pa["money"], pb["xp"] - pa["xp"]
        if lines or dm or dx:
            out.append(f"{who}: money {dm:+,}  xp {dx:+,}" + ("   <- WALLET GOES DOWN" if dm < 0 else "   <- XP GOES DOWN" if dx < 0
                                                              else "   <- PAY TAKEN BACK" if lost else ""))
            out += lines
        taken += lost
    # what players already see this week / today must stay the same all week / all day (even with nobody paid yet)
    for what, xa, xb, flag in (("weekly challenges of " + str(a["weekly"].get("label")), a["weekly"], b["weekly"], "MID-WEEK"),
                               ("daily contracts of " + str(a["contracts"].get("date")), a["contracts"], b["contracts"], "TODAY")):
        sa, sb = ([(k["id"], k["money"], k["xp"], k.get("count"), k.get("target_ms")) for k in x.get("items") or []] for x in (xa, xb))
        if sa and sa != sb:
            ttl = lambda x: " / ".join(f'{k["title"]} ({cur(k["money"])})' for k in x.get("items") or []) or "none"   # noqa: E731
            out.append(f"{what} change: {ttl(xa)} -> {ttl(xb)}   <- CHANGES {flag}")
    if taken:
        out.append(f"TAKEN BACK: {taken} item{'s' if taken != 1 else ''} marked LOST / LESS above (to change something "
                   f"from a date on, add a dated row instead of editing in place)")
    out += _config_rows62(a, b, old_c, new_c, names)
    return out or ["no career changes"]


def _config_rows62(a, b, old_c, new_c, names):
    """2026-12-20 (6.2) INTEGRATION_62 2.7: the 6.2 parts' --check-config lines, each in its own try ("<PART> ROWS:
    could not compare (...)" instead of failing). A part whose module is missing and whose block is unused prints
    nothing; everything off prints nothing (the 6.1 output)."""
    out = []
    if b.get("degraded"):               # crews2 F2 hook 9
        out.append(f'CREWS 2.0 DEGRADED: {b.get("degraded_why") or b["degraded"]}')
    used = {"evo_cars": lambda x: bool(((x.get("shop") or {}).get("car_names")) or (x.get("rent") or {}).get("enabled")),
            "evo_crews": lambda x: bool(((x.get("crews") or {}).get("v2") or {}).get("changes")),
            "evo_progress": lambda x: bool((x.get("progress") or {}).get("start")),
            "evo_challenges": lambda x: bool((x.get("challenges") or {}).get("start")),
            "evo_police2": lambda x: bool((x.get("police2") or {}).get("changes")),
            "evo_stops": lambda x: bool(_stops_rows(x)),
            "evo_missions": lambda x: bool((x.get("missions") or {}).get("changes"))}      # -- missions --
    for part, name, fn in (("CARS", "evo_cars", lambda m: m.config_rows(old_c, new_c)),
                           ("CREWS", "evo_crews", lambda m: m.config_rows(old_c, new_c)),
                           ("PROGRESS", "evo_progress", lambda m: m.config_diff_rows(a, b, names)),
                           ("CHALLENGES", "evo_challenges", lambda m: m.config_rows(old_c, new_c)),
                           ("POLICE2", "evo_police2", lambda m: m.config_rows(old_c, new_c)),
                           ("POLICE STOPS", "evo_stops", lambda m: m.config_rows(old_c, new_c)),
                           ("MISSIONS", "evo_missions", lambda m: m.config_rows(old_c, new_c))):    # -- missions --
        try:
            m = _mod62(name)
            if m is None:
                if any(used[name](x) for x in (old_c, new_c) if isinstance(x, dict)):
                    out.append(f"{part} ROWS: could not compare ({name}.py missing or broken)")
                continue
            out += [str(x) for x in fn(m) or ()]
        except Exception as ex:         # noqa: BLE001
            out.append(f"{part} ROWS: could not compare ({type(ex).__name__}: {str(ex)[:120]})")
    return out


def config_warnings(c, now=None):
    """--check-config: settings that are valid but most likely not meant -> "check: ..." lines (review 2026-12-16)."""
    out, today = [], local_day(now)
    mr = medal_rules(c)
    wr0 = c.get("weekly") if isinstance(c.get("weekly"), dict) else {}
    weeks = {week_of(today), week_add(week_of(today))}
    for x in wr0.get("changes") or []:                  # a change counts from the first Monday on or after its from
        frm = str(x.get("from") or "") if isinstance(x, dict) else ""
        if DAY_RE.match(frm):
            w = week_of(frm)
            weeks.add(w if w == frm else week_add(w))
    for w in sorted(weeks):
        wr = weekly_rules(c, w)
        mw = (wr.get("types") or {}).get("medal_week")
        slots = [t for s in wr.get("slots") or [] for t in (s if isinstance(s, list) else [s])]
        if not weekly_on(c, w) or not isinstance(mw, dict) or _int(mw.get("weight"), 1) <= 0 or "medal_week" not in slots:
            continue
        if not mr["enabled"] or (mr["start"] and mr["start"] > w):
            out.append(f"check: weekly challenge medal_week can come up from {week_label(w)} ({w}) but medals are not "
                       f"judged that week: nobody could complete it")
            break
    defs = chapter_defs(c, {"medals": mr["enabled"], "contracts": bool(contract_rules(c, today).get("enabled"))})
    for d in defs:
        waits = sorted({g["waits"] for g in d["goals"] if g.get("waits")})
        if waits:
            out.append(f"check: story chapter {d['n']} ({d['name']}) waits for {' and '.join(waits)}: that feature is off, "
                       f"so every driver stops at this chapter until it is on")
            break
    # -- condition --
    blk = c.get("condition") if isinstance(c.get("condition"), dict) else {}
    if blk.get("enabled") is True:
        rb, PG = c.get("rent") if isinstance(c.get("rent"), dict) else {}, _mod62("evo_progress")
        day = max(today, str(blk.get("start") or "")[:10])
        try:                            # as the website decides it: realism with a part that pays
            real = PG is not None and any(PG.part_pm(c, k, day) > 0 for k in PG.PARTS)
        except Exception:               # noqa: BLE001
            real = False
        need = ([] if rb.get("enabled") is True and rb.get("start") else ["rent"]) + ([] if real else ["progress realism"])
        if not blk.get("start"):
            out.append("check: condition is enabled without a start date: it stays off")
        elif need:
            out.append(f"check: condition is on but {' and '.join(need)} is not: no km per car are measured, so no car wears")
    # -- condition --
    # -- story --
    if (c.get("story") or {}).get("enabled"):
        ST = _mod62("evo_story")
        out += ST.warnings(c, _story_feats(c, today)) if ST is not None else ["check: story is on but evo_story.py does not load"]
    # -- story --
    return out


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def norm_name(name):
    """Letters and digits only, lower case: the drift/drag hub's own match (evo_drag.norm), so the app's
    'ChilledDVS' is the log's 'Chilled DVS'."""
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def _collapse(name):
    return re.sub(r"\s+", " ", str(name or "")).strip().lower()


def route_name(names, kind, aid):
    return (names or {}).get(aid) or f'{KIND_NAMES.get(kind, str(kind).title())} #{str(aid)[-4:]}'


# ---------------------------------------------------------------- 6.1: route names learned from the teleports
# 2026-12-20 (6.1): EVO's log names no free-roam activity, so the boards said "Race #5764" / "Time Attack #7548".
# The website's position feed sees the game move a car at once when an activity starts or restarts (rp_tp ledger
# rows: [t_pre, x_pre, z_pre, t_post, x_post, z_post], website clock, game metres); the board's journal says who drove
# which activity when ("activity": START/JOIN to EXIT, "run": a finished lap). learn_route_names() matches the two:
#   start   the post point of the first teleport inside a driver's activity, and of the last one before a run's lap
#   finish  the pre point of the first teleport after a finished run (a restart: the log shows no teleport at the exit,
#           so a finish is learned only when drivers restart after finishing)
# Each route keeps the median of its biggest cluster (TP_MIN samples, at least half of them; TP_PER_DRIVER per driver)
# and gets a name: the official one only when its start AND finish lie nearest to that route's villages, or, with no
# finish to compare, its start alone where that is the only such start of its kind and the sources say where it starts;
# one official name never goes to two routes, "Verborgene Strecke" is never guessed. Else our own: "Time Attack Adenau
# -> Meuspath", "Sprint Race around Adenau", "Sprint Race near Nuerburg". Hand-made names always win: board config.json
# activity_names > route_names.json > these. activity_names_auto.json (next to the exports) holds the names and the
# learned points, never a Steam ID or a driver name. The clocks: box epoch vs the log's local time, TP_SKEW_S apart.
AUTO_NAMES = "activity_names_auto.json"
ROUTE_NAMES = "route_names.json"         # optional, by hand: {aid: name}, {"routes": ...} or [{"id", "name", "kind"}]
TP_ROWS_PER_ENTRY = 50                   # teleport rows in one rp_tp ledger entry (= evo_actions.RP_TP_MAX)
TP_ROW_AGE_S = 7 * 86400                 # rows older than this (or more than TP_ROW_AHEAD_S ahead) are not stored
TP_ROW_AHEAD_S = 600
TP_SKEW_S = 10                           # s: the website's clock vs the server log's, either way
TP_RUN_BEFORE_S = 90                     # a run's start teleport: at most this long before its timed lap began
TP_FIN_AFTER_S = 60                      # a finish: the first teleport at most this long after a finished run
TP_START_R = 75.0                        # m: start teleports this close are one start (a race grid fits in it)
TP_FIN_R = 150.0                         # m: finish points this close are one finish (cars roll on after the line)
TP_MIN = 2                               # samples a start / finish needs
TP_PER_DRIVER = 5                        # newest samples of one driver per route (one driver never decides alone
TP_KEEP = 200                            # against others); newest samples per route
TP_NEAR_M = 1500.0                       # start + finish: a point is "in" its nearest village this close ...
TP_FIN_NEAR_M = 1800.0
TP_RATIO = 1.15                          # ... when the second nearest one is this much farther
TP_START_ONLY_M = 1200.0                 # start alone (no finish to compare): closer, and clearly nearest
TP_START_ONLY_RATIO = 1.35
TP_ANCHORS = ("town", "village", "suburb")              # eifel_world.json places a name can use (no hamlets)
TP_FAMILY = {"TIMEATTACK": "TIMEATTACK", "RACE": "RACE", "SPRINT": "RACE"}
AUTO_KIND = {"TIMEATTACK": "Time Attack", "RACE": "Sprint Race", "SPRINT": "Sprint Race"}
# The official free-roam routes of EVO 0.10 (overtake.gg / simracer.es lists, research 2026-12-19): (kind, name, start
# village, finish village or None = unknown, the sources say where it starts so its start alone may decide).
OFFICIAL_ROUTES = (
    ("TIMEATTACK", "Adenau Bergab", "Jammelshofen", "Adenau", False),           # the reverse of Adenau Rennen
    ("TIMEATTACK", "Adenau-Meuspath Bergauf", "Adenau", "Meuspath", False),
    ("TIMEATTACK", "Barweilerm\u00fchle Bergab", "Barweiler", None, False),
    ("TIMEATTACK", "Barweiler-Wimbach Bergab", "Barweiler", "Wimbach", False),
    ("TIMEATTACK", "Honerath-Wirft Bergab", "Honerath", "Wirft", True),
    ("TIMEATTACK", "Kottenborn-Quiddelbach Bergab", "Kottenborn", "Quiddelbach", True),
    ("TIMEATTACK", "M\u00fcllenbach-Quiddelbach Bergauf", "M\u00fcllenbach", "Quiddelbach", False),
    ("TIMEATTACK", "Meuspath-N\u00fcrburg Bergauf", "Meuspath", "N\u00fcrburg", False),
    ("TIMEATTACK", "Meuspath-Welcherath Bergauf", "Meuspath", "Welcherath", False),
    ("TIMEATTACK", "Wimbach-Adenau Bergab", "Wimbach", "Adenau", True),
    ("RACE", "Adenau Rennen", "Adenau", "Jammelshofen", True),
    ("RACE", "Meuspath-Barweilerm\u00fchle Rennen", "Meuspath", None, True),   # finish: sources disagree
    ("RACE", "N\u00fcrburg Rennen", "N\u00fcrburg", None, False),
    ("RACE", "N\u00fcrburg-Barweilerm\u00fchle Rennen", "N\u00fcrburg", None, False),
    ("RACE", "Welcherath-Meuspath Rennen", "Welcherath", "Meuspath", True),
    ("RACE", "Wirft-Adenau Rennen", "Wirft", "Adenau", True),
)                                        # never guessed: "Verborgene Strecke" (where it starts is unknown)
TP_TABLE = "2026-12-20"                  # bump when OFFICIAL_ROUTES or the rules above change: names are made again


def _tp_row(r):
    """One teleport row -> (t_pre, x_pre, z_pre, t_post, x_post, z_post) floats, or None when it is out of shape."""
    if not isinstance(r, (list, tuple)) or len(r) != 6:
        return None
    out = []
    for v in r:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            return None
        out.append(float(v))
    t0, x0, z0, t1, x1, z1 = out
    if not 1e9 <= t0 <= t1 <= 4e9 or t1 - t0 > 3600 or max(abs(x0), abs(z0), abs(x1), abs(z1)) > 100000:
        return None
    return tuple(out)


def _tp_median(v):
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def _tp_cluster(pts, radius):
    """The biggest group of points within `radius` of one of them -> (median x, median z, size) or None. Ties go to
    the tighter group, then the smaller x, z: the same points always give the same answer."""
    return _tp_cluster_of(tuple(pts), radius)


@functools.lru_cache(maxsize=2048)
def _tp_cluster_of(pts, radius):        # -- engine500 -- most routes get no new sample between two exports
    best = None
    for x, z in pts:
        dist = [math.hypot(q[0] - x, q[1] - z) for q in pts]
        near = [d for d in dist if d <= radius]
        if best is not None and -len(near) > best[0][0]:
            continue
        group = [q for q, d in zip(pts, dist) if d <= radius]
        key = (-len(group), round(sum(near), 3), x, z)
        if best is None or key < best[0]:
            best = (key, group)
    if best is None:
        return None
    g = best[1]
    return _tp_median([q[0] for q in g]), _tp_median([q[1] for q in g]), len(g)


def _tp_pick(samples):
    """{(sid, t): (x, z)} -> [(x, z)]: the newest TP_PER_DRIVER of each driver, of those the newest TP_KEEP."""
    by = {}
    for (sid, t), pt in samples.items():
        by.setdefault(sid, []).append((t, pt))
    keep = []
    for sid in sorted(by):
        keep += sorted(by[sid])[-TP_PER_DRIVER:]
    return [pt for t, pt in sorted(keep)[-TP_KEEP:]]


def _tp_point(samples, radius):
    """-> ([x, z] whole metres, samples in the cluster) or (None, 0) while it is not clear yet."""
    pts = _tp_pick(samples)
    cl = _tp_cluster(pts, radius)
    if cl is None or cl[2] < TP_MIN or cl[2] * 2 < len(pts):
        return None, 0
    return [int(round(cl[0])), int(round(cl[1]))], cl[2]


def learn_route_points(entries):
    """{aid: {"kind", "start": [x, z], "start_n", "finish": [x, z] or None, "finish_n"}} for every route whose start is
    clear from the teleport rows (see above). Pure: the same entries give the same answer."""
    tps, acts, runs, kinds = {}, {}, [], {}
    for e in entries:
        if not isinstance(e, dict) or e.get("type") not in ("rp_tp", "activity", "run") or not _entry_ok(e):
            continue
        if e["type"] == "rp_tp":
            for r in e["tps"]:
                row = _tp_row(r)
                if row and row[1:3] != row[4:6]:                       # routes: before == after is a mark on a lap
                    tps.setdefault(e["sid"], set()).add(row)
            continue
        aid, kind = str(e.get("aid") or ""), str(e.get("kind") or "")
        if not aid or kind in RP_NOT_EVENTS:
            continue
        k = kinds.setdefault(aid, {})
        k[kind] = k.get(kind, 0) + 1
        if e["type"] == "activity":
            a, b = _epoch(e["ts"]), _epoch(e["end"])
            if a and b >= a:
                acts.setdefault(e["sid"], []).append((a, b, aid))
        else:
            tf = _epoch(e["ts"])
            if tf:
                runs.append((e["sid"], aid, tf, e["ms"] / 1000.0))
    if not tps:
        return {}
    rows = {sid: sorted(v, key=lambda r: (r[3], r)) for sid, v in tps.items()}
    posts = {sid: [r[3] for r in v] for sid, v in rows.items()}
    starts, fins = {}, {}
    for sid, lst in acts.items():
        rs = rows.get(sid)
        for a, b, aid in lst if rs else ():
            i = bisect.bisect_left(posts[sid], a - TP_SKEW_S)
            if i < len(rs) and rs[i][3] <= b + TP_SKEW_S:            # the first teleport of the activity: its START
                starts.setdefault(aid, {})[(sid, rs[i][3])] = (rs[i][4], rs[i][5])
    # -- engine500 -- each driver's activities by start with the latest end so far: the check below stops early
    tops = {}
    for sid, lst in acts.items():
        lst.sort()
        tops[sid] = list(itertools.accumulate((b for a, b, aid in lst), max))
    for sid, aid, tf, secs in sorted(runs):
        rs = rows.get(sid)
        if not rs:
            continue
        p, t0 = posts[sid], tf - secs
        j = bisect.bisect_right(p, t0 + TP_SKEW_S) - 1             # the last teleport before the timed lap began
        if j >= 0 and rs[j][3] >= t0 - TP_RUN_BEFORE_S:
            starts.setdefault(aid, {})[(sid, rs[j][3])] = (rs[j][4], rs[j][5])
        k = bisect.bisect_left(p, tf - TP_SKEW_S)                   # the first teleport after the line
        if k < len(rs) and rs[k][3] <= tf + TP_FIN_AFTER_S + TP_SKEW_S and rs[k][0] >= tf - TP_SKEW_S:
            r = rs[k]                   # not the start of another route: its pre point can be anywhere by then
            la, top = acts.get(sid, ()), tops.get(sid, ())
            i = bisect.bisect_right(la, (r[3] + TP_SKEW_S + 1, math.inf)) - 1
            other = False
            while i >= 0 and not other and r[3] <= top[i] + TP_SKEW_S:
                a2, b2, aid2 = la[i]
                other = aid2 != aid and a2 - TP_SKEW_S <= r[3] <= b2 + TP_SKEW_S
                i -= 1
            if not other:
                fins.setdefault(aid, {})[(sid, r[3])] = (r[1], r[2])
    out = {}
    for aid in sorted(starts):
        st, sn = _tp_point(starts[aid], TP_START_R)
        if st is None:
            continue
        fin, fn = _tp_point(fins.get(aid) or {}, TP_FIN_R)
        kind = sorted((kinds.get(aid) or {"": 1}).items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        out[aid] = {"kind": kind, "start": st, "start_n": sn, "finish": fin, "finish_n": fn}
    return out


def _tp_places(c):
    """[(name, x, z)] of the towns, villages and suburbs in the world file, or None without it. Only the places are
    kept (from the world a roleplay action already loaded, else read once per process, again when the file changes)."""
    path = rp_paths(c)[0]
    mt = _rp_mtime(path)
    if mt is None:
        return None
    with _RP_LOCK:
        hit = _RP_CACHE.get("places")
        if hit and hit[0] == path and hit[1] == mt:
            return hit[2]
        w, raw = _RP_CACHE.get("world"), None
        if w and w[0] == path and w[1] == mt:
            raw = w[2].get("places") if isinstance(w[2], dict) else getattr(w[2], "places", None)
        if raw is None:
            try:
                with open(path, encoding="utf-8") as f:
                    raw = json.load(f).get("places")
            except (OSError, ValueError, AttributeError):
                return None
        out = []
        for p in raw if isinstance(raw, list) else []:
            if isinstance(p, dict) and p.get("name") and p.get("kind") in TP_ANCHORS:
                x, z = _rp_num(p.get("x"), None), _rp_num(p.get("z"), None)
                if x is not None and z is not None:
                    out.append((unicodedata.normalize("NFC", str(p["name"]))[:40], x, z))
        out.sort()
        _RP_CACHE["places"] = (path, mt, out)
        return out


def _tp_near(places, pt):
    """[(metres, name)] of the two places nearest to pt."""
    return sorted((math.hypot(x - pt[0], z - pt[1]), n) for n, x, z in places)[:2] if pt and places else []


def _tp_in(places, pt, radius, ratio):
    """The village pt lies in: the nearest one when it is within radius and the second nearest is ratio x farther."""
    near = _tp_near(places, pt)
    if not near or near[0][0] > radius or (len(near) > 1 and near[1][0] < near[0][0] * ratio):
        return ""
    return near[0][1]


def _tp_official(kind, start, finish, places):
    """The official name of a learned route, or "" unless exactly one official route of its kind fits (see above)."""
    fam = TP_FAMILY.get(kind)
    rows = [r for r in OFFICIAL_ROUTES if r[0] == fam]
    if not rows or not start:
        return ""
    s_full, s_only = _tp_in(places, start, TP_NEAR_M, TP_RATIO), _tp_in(places, start, TP_START_ONLY_M, TP_START_ONLY_RATIO)
    f_in = _tp_in(places, finish, TP_FIN_NEAR_M, TP_RATIO) if finish else ""
    hits = []
    for _k, name, sv, fv, start_only in rows:
        if fv and f_in:                 # both finishes known: start and finish decide (a different finish rules it out)
            if s_full == sv and f_in == fv:
                hits.append(name)
        elif start_only and s_only == sv and sum(1 for r in rows if r[2] == sv) == 1:
            hits.append(name)
    return hits[0] if len(hits) == 1 else ""


def _tp_own_name(kind, start, finish, places):
    """Our own name: "<kind> A -> B", "<kind> around A" (start and finish in one village), "<kind> near A" (start only)."""
    label = AUTO_KIND.get(kind) or KIND_NAMES.get(kind) or str(kind or "Route").title()
    a = (_tp_near(places, start) or [(0, "")])[0][1]
    b = (_tp_near(places, finish) or [(0, "")])[0][1] if finish else ""
    if not a:
        return ""
    if b and b != a:
        return f"{label} {a} \u2192 {b}"
    return f"{label} around {a}" if b else f"{label} near {a}"


def _names_dir():
    return os.path.dirname(os.path.abspath(EXPORT))     # next to the exports (HERE live; the test's folder in tests)


def _auto_names_path():
    return os.path.join(_names_dir(), AUTO_NAMES)


def _clean_names(d):
    out = {}
    for k, v in (d.items() if isinstance(d, dict) else ()):
        k, v = str(k).strip(), " ".join(v.split()) if isinstance(v, str) else ""
        if k and len(k) <= 30 and v and len(v) <= 60 and v.isprintable():
            out[k] = v
    return out


def load_route_names():
    """route_names.json next to the exports (hand-made, optional) -> {aid: name}."""
    doc = _load(os.path.join(_names_dir(), ROUTE_NAMES), None)
    if isinstance(doc, dict) and isinstance(doc.get("routes"), (list, dict)):
        doc = doc["routes"]
    if isinstance(doc, list):
        doc = {str(r.get("id") or r.get("aid") or ""): r.get("name") for r in doc if isinstance(r, dict)}
    elif isinstance(doc, dict):
        doc = {k: (v.get("name") if isinstance(v, dict) else v) for k, v in doc.items()}
    return _clean_names(doc)


def auto_route_names():
    """The names learn_route_names() wrote last (activity_names_auto.json) -> {aid: name}."""
    doc = _load(_auto_names_path(), None)
    return _clean_names(doc.get("names")) if isinstance(doc, dict) else {}


class RouteNames(dict):
    """route_names_map's answer: the merged names. evo_base = the hand-made names it was made from (the board's
    config.json activity_names): merging it again (recompute, after learning) starts from those, never from old
    learned names."""
    evo_base = None


def _base_names(names):
    base = getattr(names, "evo_base", None)
    return dict(base) if isinstance(base, dict) else dict(names or {})


def route_names_map(names=None):
    """6.1: the names every board uses (server.py, evo-relay.py and freeroam_board.py call this when it exists):
    config.json activity_names (names) > route_names.json > the learned activity_names_auto.json."""
    base = _base_names(names)
    out = RouteNames(auto_route_names())
    out.update(load_route_names())
    out.update({str(k): v for k, v in base.items() if v})
    out.evo_base = base
    return out


def _route_rows():
    """route_names.json as rows {id, name, kind} (any of its three shapes)."""
    doc = _load(os.path.join(_names_dir(), ROUTE_NAMES), None)
    if isinstance(doc, dict) and isinstance(doc.get("routes"), (list, dict)):
        doc = doc["routes"]
    rows = {}
    if isinstance(doc, list):
        for r in doc:
            if isinstance(r, dict):
                rows[str(r.get("id") or r.get("aid") or "").strip()] = (r.get("name"), str(r.get("kind") or "")[:12])
    elif isinstance(doc, dict):
        for k, v in doc.items():
            rows[str(k).strip()] = (v.get("name"), str(v.get("kind") or "")[:12]) if isinstance(v, dict) else (v, "")
    names = _clean_names({k: v[0] for k, v in rows.items()})
    return [{"id": k, "name": names[k], "kind": rows[k][1]} for k in names]


def load_routes():
    """2026-12-20 (issue 9): every named route for the admin page: hand-made, then learned names, as {id, name, kind}."""
    hand = {r["id"]: r for r in _route_rows()}
    out = list(hand.values())
    # -- routes -- how: official / own = learned, with its kind; a hand-made row has none
    doc = _load(_auto_names_path(), None)
    seen = doc.get("routes") if isinstance(doc, dict) and isinstance(doc.get("routes"), dict) else {}
    for k, v in auto_route_names().items():
        if k not in hand:
            r = seen.get(k) if isinstance(seen.get(k), dict) else {}
            out.append({"id": k, "name": v, "kind": str(r.get("kind") or "")[:12], "how": str(r.get("how") or "own")[:12]})
    return sorted(out, key=lambda r: r["name"].casefold())


def _save_routes(rows):
    _save(os.path.join(_names_dir(), ROUTE_NAMES), {"routes": rows})
    with open(EXPORT + ".dirty", "a", encoding="utf-8"):
        pass                                        # the board re-exports with the new names


def assign_route(aid, name, kind_seen=None):
    """Give route id `aid` a hand-made name (route_names.json). -> message. ValueError on a bad id or name."""
    aid, name = str(aid or "").strip(), " ".join(str(name or "").split())
    if not aid or len(aid) > 30 or not aid.isprintable():
        raise ValueError("bad route id")
    if not name or len(name) > 60 or not name.isprintable():
        raise ValueError("name must be 1-60 characters")
    with locked():
        rows = [r for r in _route_rows() if r["id"] != aid]
        if any(r["name"].casefold() == name.casefold() for r in rows):
            raise ValueError("another route already has that name")
        rows.append({"id": aid, "name": name, "kind": str(kind_seen or "")[:12]})
        _save_routes(rows)
    return f"{aid} is now called {name}"


def unassign_route(name_or_id):
    """Remove a hand-made name, by name or by route id. -> message. ValueError when it has no hand-made name."""
    x = " ".join(str(name_or_id or "").split())
    with locked():
        rows = _route_rows()
        keep = [r for r in rows if r["id"] != x and r["name"].casefold() != x.casefold()]
        if len(keep) == len(rows):
            raise ValueError("no hand-made name like that (learned names cannot be removed here)")
        _save_routes(keep)
    return f"removed {x}"


def learn_route_names(entries, c=None, taken=(), hand=()):
    """Learn the routes from the teleports (learn_route_points), name them and write activity_names_auto.json when
    that changed -> {aid: name}. taken: names given by hand elsewhere (never given again), hand: aids named by hand
    (not named here). Needs the world file's places only when a learned point changed."""
    # -- routes --
    c = c if c is not None else config()
    if isinstance(c.get("route_names"), dict) and c["route_names"].get("enabled") is True:
        m = _mod62("evo_routes")
        if m is not None:
            return m.learn(globals(), entries, c, taken, hand)
    # -- routes --
    routes = learn_route_points(entries)
    path = _auto_names_path()
    old = _load(path, None)
    if not routes and not isinstance(old, dict):
        return {}
    hand, taken = sorted({str(a) for a in hand}), sorted({str(n) for n in taken})
    sig = hashlib.sha256(json.dumps([TP_TABLE, routes, hand, taken], sort_keys=True, ensure_ascii=False)
                         .encode("utf-8")).hexdigest()[:16]
    if isinstance(old, dict) and old.get("sig") == sig:
        return _clean_names(old.get("names"))
    places = _tp_places(c if c is not None else config()) if routes else []
    if places is None:                  # no world file here (yet): keep what was learned before
        return _clean_names(old.get("names")) if isinstance(old, dict) else {}
    official, own = {}, {}
    for aid, r in routes.items():
        if aid in hand:
            continue
        name = _tp_official(r["kind"], r["start"], r["finish"], places)
        if name and name not in taken:
            official.setdefault(name, []).append(aid)
        own[aid] = _tp_own_name(r["kind"], r["start"], r["finish"], places)
    names, used = {}, set(taken)
    for name, aids in official.items():
        if len(aids) == 1:              # one official name never goes to two routes
            names[aids[0]] = name
            used.add(name)
    for aid in sorted(own):
        if aid in names or not own[aid]:
            continue
        name, n = own[aid], 1
        while name in used:
            n += 1
            name = f"{own[aid]} ({n})"
        names[aid] = name
        used.add(name)
    doc = {"_about": "EVO free-roam route names learned from the start/finish teleports (evo_career.py "
                     "learn_route_names, 6.1). No player data. Hand-made names (board config.json activity_names, "
                     "route_names.json) always win.",
           "updated": now_ts(), "sig": sig, "names": names,
           "routes": {aid: dict(r, name=names.get(aid, ""), how="official" if aid in names and names[aid] in official else "own",
                                start_near=(_tp_near(places, r["start"]) or [(0, "")])[0][1],
                                finish_near=(_tp_near(places, r["finish"]) or [(0, "")])[0][1] if r["finish"] else "")
                      for aid, r in routes.items()}}
    try:
        _save_if_changed(path, doc)
    except OSError:
        _TP_INPUTS["retry"] = True      # next recompute tries again (6.1 review); the names below are used meanwhile
    return names


_TP_INPUTS = {"key": None, "retry": False}   # 2026-12-20 (6.1 review): what the learner saw last in this process


def _tp_inputs(entries, c, base, manual):
    """2026-12-20 (6.1 review): a cheap fingerprint of everything learn_route_names reads (the teleport, activity and
    run entries in file order, the hand-made names, the world file, the names file). The learner costs about one
    compute() on a big ledger, and most recomputes (map cells, cars, app actions) change none of it."""
    sigs = tuple(str(e.get("sig")) for e in entries
                 if isinstance(e, dict) and e.get("type") in ("rp_tp", "activity", "run"))
    c = c if c is not None else config()
    path, world = _auto_names_path(), rp_paths(c)[0]
    return (repr(c.get("route_names")), path, _rp_mtime(path), world, _rp_mtime(world), len(sigs), hash(sigs),
            tuple(sorted((str(k), str(v)) for k, v in base.items())), tuple(sorted(manual.items())))


def _learned_names(entries, c, names):
    """recompute's names (6.1): learn from the teleports first, then merge (route_names_map). Names are cosmetic: an
    error keeps the names the caller gave. 6.1 review: learns again only when its inputs changed (_tp_inputs)."""
    try:
        base, manual = _base_names(names), load_route_names()
        key = _tp_inputs(entries, c, base, manual)
        if key != _TP_INPUTS["key"]:
            _TP_INPUTS["retry"] = False
            learn_route_names(entries, c, taken={str(v) for v in base.values() if v} | set(manual.values()),
                              hand={str(k) for k, v in base.items() if v} | set(manual))
            _TP_INPUTS["key"] = None if _TP_INPUTS["retry"] else _tp_inputs(entries, c, base, manual)   # after the write
    except Exception:                   # noqa: BLE001 - a learning file must never fail an export
        pass
    return _merged_names(names)


def _merged_names(names):
    try:
        return route_names_map(names)
    except Exception:                   # noqa: BLE001 - names are cosmetic
        return names


def _names_seen_path():
    return EXPORT + ".names-seen"       # 6.1: a hash of the route names the last export was made with


def _names_sig(names):
    rows = sorted((str(k), str(v)) for k, v in (names or {}).items() if v)
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def names_changed(names):
    """True when the merged route names differ from the last export's (a hand edit of config.json or route_names.json,
    names learned by another process): the next update exports again, like config_changed()."""
    try:
        with open(_names_seen_path(), encoding="utf-8") as f:
            return f.read().strip() != _names_sig(names)
    except OSError:
        return True


def _mark_names_seen(names):
    try:
        with open(_names_seen_path(), "w", encoding="utf-8") as f:
            f.write(_names_sig(names))
    except OSError:
        pass                            # a missing mark only costs one extra recompute


def now_ts(now=None):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now or time.time()))


def _epoch(ts):
    # -- engine500 -- one entry's stamp is read many times by the parts of the fold: keep the last ones
    return _epoch_s(str(ts))


@functools.lru_cache(maxsize=8192)
def _epoch_s(s):
    try:                               # 5x faster than strptime: the fold calls this per entry while bets are open
        return datetime.datetime(int(s[0:4]), int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]),
                                 int(s[17:19])).timestamp()
    except (ValueError, IndexError, OverflowError):
        return 0.0


def _t_of(e):
    """A ledger entry's own clock (epoch "t", written since 2026-12-16), else its ts."""
    t = e.get("t")
    if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0:
        return float(t)
    return _epoch(e["ts"])


def _money(c, n):
    return ("€" if c.get("currency", "EUR") == "EUR" else c.get("currency", "") + " ") + f"{int(n):,}"


# ---------------------------------------------------------------- daily contracts (approved by the owner 2026-12-16)
def local_day(now=None):
    t = now if now is not None else time.time()
    # -- engine500 -- every local midnight is a whole quarter of an hour of the epoch: one answer per quarter
    if type(t) in (int, float) and 1e9 < t < 4e9:
        return _quarter_day(int(t // 900))
    return time.strftime("%Y-%m-%d", time.localtime(t))


@functools.lru_cache(maxsize=16384)
def _quarter_day(q):
    return time.strftime("%Y-%m-%d", time.localtime(q * 900))


def day_end_epoch(day):
    """Unix time of the local midnight that ends `day` (DST-safe: naive datetimes are local time)."""
    d = datetime.date.fromisoformat(day) + datetime.timedelta(days=1)
    return int(datetime.datetime.combine(d, datetime.time()).timestamp())


def laptime(ms):
    m, rest = divmod(int(ms), 60000)
    return f"{m}:{rest // 1000:02d}" + (f".{rest % 1000:03d}" if rest % 1000 else "")


def contract_recent_days(c, day):
    """How many days back the race / drag contract gate looks (R24): the contracts block's "recent_days", else the
    weekly block's (28 by default), so the daily and the weekly gate count the same rivals."""
    return _int(contract_rules(c, day).get("recent_days")) or _int(weekly_rules(c, week_of(day)).get("recent_days"), 28)


def contract_rules(c, day):
    """The contracts block for one day: defaults <- career_config.json's block <- every change with from <= day.
    Types merge per type, so a config that only sets {"types": {"beat_time": {"money": 500}}} keeps the rest."""
    base = json.loads(json.dumps(DEFAULTS["contracts"]))
    user = c.get("contracts") if isinstance(c.get("contracts"), dict) else {}
    changes = [x for x in (user.get("changes") or []) if isinstance(x, dict) and str(x.get("from") or "9999") <= day]
    for layer in [user] + sorted(changes, key=lambda x: str(x["from"])):
        for k, v in layer.items():
            if k in ("changes", "from", "_note"):
                continue
            if k == "types" and isinstance(v, dict):
                for t, tv in v.items():
                    if isinstance(tv, dict):
                        base["types"].setdefault(t, {}).update(tv)
            else:
                base[k] = v
    return base


def day_contracts(day, best, last, c, names=None, active=None):
    """The contracts of one local day. Pure: `best` = {"KIND:aid": {sid: best ms}} and `last` = {"KIND:aid": last day
    with a finish}, both from runs BEFORE `day` only, so a route first driven today never changes today's contracts.
    2026-12-17 (R24): `active` = {"racers": n, "draggers": n} drivers with a counted race finish / a drag win in the
    recent days before `day` (contract_recent_days). A race_win / drag_win type with "min_racers" / "min_draggers" is
    only offered with that many (at least 2), like the weekly race / drag goals; without the key there is no gate."""
    cc = contract_rules(c, day)
    if not cc.get("enabled") or not cc.get("start") or day < str(cc["start"]):
        return []
    # -- missions --
    msr = _missions_at(c, day)
    if msr is not None:
        cc = _mod62("evo_missions").daily_rules(msr, cc, rp_on(c, "jobs", day=day))
    # -- missions --
    T = {t: v for t, v in (cc.get("types") or {}).items() if t in CONTRACT_TYPES and isinstance(v, dict)}

    def h(*parts):
        return hashlib.sha256("|".join(["evo-contracts", str(cc.get("salt", "")), day] + [str(p) for p in parts])
                              .encode("utf-8")).hexdigest()

    excl = {str(x) for x in cc.get("exclude_routes") or []}
    known = sorted(r for r in best if best[r] and r not in excl and r.split(":", 1)[-1] not in excl)
    win = _int(cc.get("route_window_days"))
    if win > 0:
        cut = (datetime.date.fromisoformat(day) - datetime.timedelta(days=win)).isoformat()
        known = [r for r in known if last.get(r, "") >= cut] or known
    out, used, used_routes = [], set(), set()

    def cands(t):
        if _int(T.get(t, {}).get("weight"), 1) <= 0:
            return []
        if t in ("finish_route", "beat_time"):
            free = [r for r in known if (t, r) not in used]
            return [r for r in free if r not in used_routes] or free
        if t in used:
            return []
        if t == "routes_count":
            if len(known) < max(2, _int(T[t].get("min_routes"), 2)):
                return []
            return [min(_int(T[t].get("count"), 3), len(known))]
        if t in ("jobs_day", "jobs_clean"):     # -- missions --
            return [max(1, _int(T[t].get("count"), 3))]
        gate = {"race_win": ("min_racers", "racers"), "drag_win": ("min_draggers", "draggers")}.get(t)
        if gate and _int(T[t].get(gate[0])) > 0 and (active or {}).get(gate[1], 0) < max(2, _int(T[t].get(gate[0]))):
            return []
        return [None]

    for slot, types in enumerate(cc.get("slots") or [], 1):
        if len(out) >= _int(cc.get("per_day"), 3):
            break
        types = [t for t in (types if isinstance(types, list) else [types]) if t in T]
        avail = [t for t in types if cands(t)] or [t for t in CONTRACT_TYPES if t in T and cands(t)]
        if not avail:
            break
        weights = [_int(T[t].get("weight"), 1) for t in avail]
        x = int(h(slot, "type")[:12], 16) % sum(weights)
        for t, w in zip(avail, weights):
            if x < w:
                break
            x -= w
        target = min(cands(t), key=lambda r: (h(slot, t, r), str(r)))
        k = {"id": f"{day}|{slot}|{t}" + (f"|{target}" if target is not None else ""), "slot": slot, "type": t,
             "tag": str(T[t].get("tag") or t), "money": _int(T[t].get("money")), "xp": _int(T[t].get("xp")),
             "route_key": None, "route": "", "target_ms": None, "count": None}
        if t in ("finish_route", "beat_time"):
            used.add((t, target))
            used_routes.add(target)
            kind, aid = target.split(":", 1)
            k.update(route_key=target, route=route_name(names, kind, aid))
            if t == "beat_time":
                b = sorted(best[target].values())
                record, median = b[0], b[(len(b) - 1) // 2]
                lo = (record * (100 + _int(T[t].get("slack_pct"), 10)) + 99) // 100
                hi = record * (100 + _int(T[t].get("max_slack_pct"), 25)) // 100
                k["target_ms"] = (max(lo, min(median, hi)) + 999) // 1000 * 1000
        else:
            used.add(t)
            if t in ("routes_count", "jobs_day", "jobs_clean"):     # -- missions --
                k["count"] = target
        k["title"] = (str(T[t].get("name") or t).replace("{route}", k["route"])
                      .replace("{target}", laptime(k["target_ms"]) if k["target_ms"] else "")
                      .replace("{count}", str(k["count"] or "")))
        out.append(k)
    return out


# ---------------------------------------------------------------- weekly challenges + sponsor deals (approved by the owner 2026-12-16)
def week_of(day):
    """The Monday ("YYYY-MM-DD", local) of the ISO week holding `day`. Weeks run Monday 00:00 to Sunday 24:00 local
    time; only dates are compared, so a DST switch (always on a Sunday night in the EU) changes nothing."""
    d = datetime.date.fromisoformat(str(day)[:10])
    return (d - datetime.timedelta(days=d.weekday())).isoformat()


def week_add(week, n=1):
    return (datetime.date.fromisoformat(week) + datetime.timedelta(days=7 * n)).isoformat()


def week_sunday(week):
    return (datetime.date.fromisoformat(week) + datetime.timedelta(days=6)).isoformat()


def week_label(week):
    """ISO label of a week, e.g. "2026-W53" (2026 has 53 ISO weeks: its Monday 2026-12-28 is week 53)."""
    y, w, _ = datetime.date.fromisoformat(week).isocalendar()
    return f"{y}-W{w:02d}"


def week_end_epoch(week):
    """Unix time of the Monday 00:00 local that ends `week` (DST-safe: see day_end_epoch)."""
    return day_end_epoch(week_sunday(week))


def week_stamp(week):
    """The ts of everything settled at the end of a week: its Sunday 23:59:59 (a plain string: no clock, no DST)."""
    return week_sunday(week) + " 23:59:59"


def _rules_block(c, key, when, merge):
    """defaults <- career_config.json's block <- every change with from <= when (same layering as contract_rules);
    the `merge` sub-dict merges per entry, so {"types": {"days_week": {"money": 2500}}} keeps everything else."""
    base = json.loads(json.dumps(DEFAULTS[key]))
    user = c.get(key) if isinstance(c.get(key), dict) else {}
    changes = [x for x in (user.get("changes") or []) if isinstance(x, dict) and str(x.get("from") or "9999") <= when]
    for layer in [user] + sorted(changes, key=lambda x: str(x["from"])):
        for k, v in layer.items():
            if k in ("changes", "from", "_note"):
                continue
            if k == merge and isinstance(v, dict):
                for t, tv in v.items():
                    if isinstance(tv, dict):
                        base[merge].setdefault(t, {}).update(tv)
            else:
                base[k] = v
    return base


def weekly_rules(c, week):
    return _rules_block(c, "weekly", week, "types")


def weekly_on(c, week):
    wr = weekly_rules(c, week)
    return bool(wr.get("enabled")) and bool(wr.get("start")) and week >= str(wr["start"])


def week_challenges(week, best, last, active, c, names=None):
    """The challenges of one week (`week` = its Monday). Pure, like day_contracts: `best` = {"KIND:aid": {sid: ms}} and
    `last` = {"KIND:aid": last day with a finish} from runs BEFORE the week only; `active` = {"racers": n, "draggers": n}
    drivers with a counted race finish / a drag win in the recent_days before the week (race and drag goals need rivals)."""
    wr = weekly_rules(c, week)
    if not wr.get("enabled") or not wr.get("start") or week < str(wr["start"]):
        return []                       # a start that is not a Monday: the first week is the one after it
    T = {t: v for t, v in (wr.get("types") or {}).items() if (t in WEEKLY_TYPES or t in RP_WEEKLY_TYPES) and isinstance(v, dict)}

    def h(*parts):
        return hashlib.sha256("|".join(["evo-weekly", str(wr.get("salt", "")), week] + [str(p) for p in parts])
                              .encode("utf-8")).hexdigest()

    excl = {str(x) for x in wr.get("exclude_routes") or []}
    known = sorted(r for r in best if best[r] and r not in excl and r.split(":", 1)[-1] not in excl)
    win = _int(wr.get("route_window_days"))
    if win > 0:
        cut = (datetime.date.fromisoformat(week) - datetime.timedelta(days=win)).isoformat()
        known = [r for r in known if last.get(r, "") >= cut] or known
    out, used = [], set()

    def cands(t):
        x = T[t]
        if _int(x.get("weight"), 1) <= 0 or t in used:
            return []
        n = max(1, _int(x.get("count"), 1))
        if t in ("routes_week", "improve_week"):
            return [min(n, len(known))] if len(known) >= max(1, _int(x.get("min_routes"), 3)) else []
        if t == "days_week":
            return [min(n, 7)]
        if t == "route_week":
            return [r for r in known if len(best[r]) >= max(1, _int(x.get("min_drivers"), 1))]
        if t == "contracts_week":
            cr = contract_rules(c, week)
            first = max(week, str(cr.get("start") or "9999"))
            if not cr.get("enabled") or first > week_sunday(week):
                return []
            days = (datetime.date.fromisoformat(week_sunday(week)) - datetime.date.fromisoformat(first)).days + 1
            return [min(n, days * max(1, _int(cr.get("per_day"), 3)))]
        if t == "race_wins_week":
            return [n] if active.get("racers", 0) >= max(2, _int(x.get("min_racers"), 3)) else []
        if t == "drag_wins_week":
            return [n] if active.get("draggers", 0) >= max(2, _int(x.get("min_draggers"), 3)) else []
        if t == "medal_week":       # review 2026-12-16: NOT tied to the medals switch (switching medals on must not
            return [n]              # change weeks already shown); weight 0 by default, a dated changes row offers it
        if t in RP_WEEKLY_TYPES:    # 6.0 section 5b: only in weeks whose Monday has roleplay jobs on (offer them with
            return [n] if rp_on(c, "jobs", day=week) and not rp_testers(c) else []    # a dated changes row from a
                                    # later Monday); never while only testers have roleplay (2026-12-20)
        return []

    for slot, types in enumerate(wr.get("slots") or [], 1):
        if len(out) >= _int(wr.get("per_week"), 2):
            break
        types = [t for t in (types if isinstance(types, list) else [types]) if t in T]
        avail = [t for t in types if cands(t)] or [t for t in WEEKLY_TYPES if t in T and cands(t)]
        if not avail:
            break
        weights = [_int(T[t].get("weight"), 1) for t in avail]
        x = int(h(slot, "type")[:12], 16) % sum(weights)
        for t, w in zip(avail, weights):
            if x < w:
                break
            x -= w
        target = min(cands(t), key=lambda r: (h(slot, t, r), str(r)))
        used.add(t)
        k = {"id": f"{week}|{slot}|{t}", "slot": slot, "type": t, "tag": str(T[t].get("tag") or t),
             "money": max(0, _int(T[t].get("money"))), "xp": max(0, _int(T[t].get("xp"))),
             "route_key": None, "route": "", "target_ms": None, "count": 1}
        if t == "route_week":
            kind, aid = target.split(":", 1)
            b = sorted(best[target].values())
            record, median = b[0], b[(len(b) - 1) // 2]
            lo = (record * (100 + _int(T[t].get("slack_pct"), 5)) + 99) // 100
            hi = record * (100 + _int(T[t].get("max_slack_pct"), 15)) // 100
            k.update(id=k["id"] + "|" + target, route_key=target, route=route_name(names, kind, aid),
                     target_ms=(max(lo, min(median, hi)) + 999) // 1000 * 1000)
        else:
            k["count"] = target
        k["title"] = (str(T[t].get("name") or t).replace("{route}", k["route"])
                      .replace("{target}", laptime(k["target_ms"]) if k["target_ms"] else "")
                      .replace("{count}", str(k["count"])))
        out.append(k)
    return out


def weekly_log():
    """One driver's week so far (what the weekly challenges and a sponsor's terms count)."""
    return {"routes": {}, "days": set(), "improved": set(), "contracts": 0, "wins": 0, "beaten": set(),
            "drags": 0, "drag_vs": set(), "medals": 0}


def weekly_progress(k, lg):
    """Progress of one challenge from a weekly_log(). Race and drag goals count wins against DIFFERENT drivers, so a
    second account cannot fill them alone."""
    t = k["type"]
    if t == "routes_week":
        return len(lg["routes"])
    if t == "days_week":
        return len(lg["days"])
    if t == "improve_week":
        return len(lg["improved"])
    if t == "route_week":
        ms = lg["routes"].get(k["route_key"])
        return 1 if ms is not None and ms <= k["target_ms"] else 0
    if t == "contracts_week":
        return lg["contracts"]
    if t == "race_wins_week":
        return min(lg["wins"], len(lg["beaten"]))
    if t == "drag_wins_week":
        return min(lg["drags"], len(lg["drag_vs"]))
    if t == "medal_week":
        return lg["medals"]
    if t in RP_WEEKLY_TYPES:        # 6.0: counted by the roleplay fold (jobs that were paid, taxi rides with 4+ stars)
        return lg.get({"deliveries_week": "deliveries", "taxi_stars_week": "taxi4", "convoys_week": "convoys"}[t], 0)
    return 0


def sponsor_rules(c, week):
    return _rules_block(c, "sponsors", week, "deals")


def sponsor_book(c, week):
    """The sponsor rules of one week with every valid deal: {"on", "start", numbers..., "deals": {id: deal}}. A deal
    without terms (free money), with an unknown rank name (a typo must not open it to everyone) or with a bad id is
    skipped; "enabled": false withdraws one."""
    sr = sponsor_rules(c, week)
    ranks = {str(r[1]).strip().lower(): (_int(r[0]), str(r[1])) for r in c.get("ranks") or []
             if isinstance(r, (list, tuple)) and len(r) >= 2}
    classes = shop(c)["classes"]
    deals = {}
    for i, (did, x) in enumerate(sorted((sr.get("deals") or {}).items())):
        if not isinstance(x, dict) or not ACH_ID_RE.match(str(did)) or x.get("enabled") is False:
            continue
        terms = {}
        for k, v in (x.get("terms") or {}).items():
            if k == "garage":
                cls = [str(z) for z in ([v] if isinstance(v, str) else v if isinstance(v, list) else []) if str(z) in classes]
                if cls:
                    terms[k] = cls
            elif k == "max_dnf":
                if _int(v, -1) >= 0:
                    terms[k] = _int(v)
            elif k in SPONSOR_TERMS and _int(v) > 0:
                terms[k] = _int(v)
        if not any(k != "max_dnf" for k in terms):
            continue
        req = x.get("requires") if isinstance(x.get("requires"), dict) else {}
        rank = str(req.get("rank") or "").strip()
        if rank and rank.lower() not in ranks:
            continue
        alts = _sponsor_alts(req.get("any"), ranks) if "any" in req else None
        if alts == []:                  # issue 3: an any-form with an unknown rank/scene or a bad "before" skips the deal
            continue
        wk = x.get("weekly") if isinstance(x.get("weekly"), dict) else {}
        deals[did] = {"id": did, "name": str(x.get("name") or did)[:40], "tagline": str(x.get("tagline") or "")[:120],
                      "order": _int(x.get("order"), 1000 + i),
                      "requires": {"rank": ranks[rank.lower()][1] if rank else "", "rank_xp": ranks[rank.lower()][0] if rank else 0,
                                   "chapter": max(0, _int(req.get("chapter"))), "achievement": str(req.get("achievement") or ""),
                                   **({"any": alts} if alts else {})},
                      "terms": terms, "weekly": {"money": max(0, _int(wk.get("money"))), "xp": max(0, _int(wk.get("xp")))},
                      "per": {k: _int(v) for k, v in (x.get("per") or {}).items() if k in SPONSOR_EVENTS and _int(v) > 0}}
    return {"on": bool(sr.get("enabled")), "start": str(sr.get("start") or "9999-12-31")[:10],
            "signs_per_week": max(1, _int(sr.get("signs_per_week"), 2)), "miss_weeks_to_drop": _int(sr.get("miss_weeks_to_drop"), 2),
            "resign_days": max(0, _int(sr.get("resign_days"), 7)), "loyalty_step_pct": max(0, _int(sr.get("loyalty_step_pct"))),
            "loyalty_max_pct": max(0, _int(sr.get("loyalty_max_pct"))), "event_cap_per_day": _int(sr.get("event_cap_per_day"), 500),
            "deals": deals if sr.get("enabled") else {}}


_BEFORE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?$")


def _before19(v):
    v = str(v or "").strip()
    return (v + " 00:00:00" if len(v) == 10 else v) if _BEFORE_RE.match(v) else None


def _sponsor_alts(raw, ranks):
    """2026-12-20 issue 3 (P2 4.2): requires.any -> [{"scene", "level"} | {"rank", "rank_xp", "chapter", "achievement",
    "before"}], or [] when any alternative is unknown (the deal is skipped, as an unknown rank always was)."""
    if not isinstance(raw, list) or not raw:
        return []
    PG = _mod62("evo_progress")
    scenes = getattr(PG, "SCENES", ()) if PG is not None else ()
    out = []
    for a in raw:
        if not isinstance(a, dict):
            return []
        if "scene" in a:
            sc, lv = str(a.get("scene") or ""), _int(a.get("level"))
            if sc not in scenes or lv < 1:
                return []
            out.append({"scene": sc, "level": lv})
            continue
        rank = str(a.get("rank") or "").strip()
        if rank and rank.lower() not in ranks:
            return []
        before = _before19(a.get("before")) if a.get("before") else ""
        if before is None:
            return []
        out.append({"rank": ranks[rank.lower()][1] if rank else "", "rank_xp": ranks[rank.lower()][0] if rank else 0,
                    "chapter": max(0, _int(a.get("chapter"))), "achievement": str(a.get("achievement") or ""),
                    "before": before})
    return out


def _sponsor_befores(c):
    """Every "before" moment of a requires.any alternative in the config (base deals and dated changes rows)."""
    sp = c.get("sponsors") if isinstance(c.get("sponsors"), dict) else {}
    out = set()
    for layer in [sp] + [r for r in (sp.get("changes") or []) if isinstance(r, dict)]:
        for x in (layer.get("deals") or {}).values() if isinstance(layer.get("deals"), dict) else ():
            req = x.get("requires") if isinstance(x, dict) and isinstance(x.get("requires"), dict) else {}
            for a in req.get("any") or () if isinstance(req.get("any"), list) else ():
                b = _before19(a.get("before")) if isinstance(a, dict) and a.get("before") else None
                if b:
                    out.add(b)
    return sorted(out)


def _scene_level_text(c, sc, lv):
    """("Time attack", "Apex Hunter") for a scene level, for the sponsor texts."""
    PG = _mod62("evo_progress")
    scn = (getattr(PG, "SCENE_NAMES", {}) or {}).get(sc, sc) if PG is not None else sc
    try:
        lvn = PG.LEVELS[sc]["levels"][lv - 1]["name"]
    except Exception:                   # noqa: BLE001 - a text only
        lvn = str(lv)
    return scn, lvn


def _sponsor_any_block(result, c, sid, alts, name):
    """("", "") when one alternative is met: a scene level (result["progress"]), or the old rank/chapter/badge, read
    from the fold's snapshot at "before" once that moment has passed (grandfathering, P2 R19)."""
    p = result["people"][sid]
    nowts = now_ts(result.get("now"))
    gf = result.get("sp_gf") or {}
    pr = result.get("progress") if isinstance(result.get("progress"), dict) else {}
    lvp = ((pr.get("people") or {}).get(sid) or {}).get("lv") or {}
    achs = {a["id"] for a in result.get("ach_defs") or []}
    for a in alts:
        if "scene" in a:
            got = lvp.get(a["scene"])
            if isinstance(got, list) and got and _int(got[0]) >= a["level"]:
                return "", ""
            continue
        if a["before"] and nowts >= a["before"]:
            snap = (gf.get(a["before"]) or {}).get(sid)
            if snap is None:
                continue
            xp, ch, ach = snap
        else:
            xp, ch, ach = p["xp"], _int(p.get("chapter_n")), p["ach"]
        if xp >= a["rank_xp"] and (not a["chapter"] or not chapters_on(c) or ch >= a["chapter"]) \
                and (a["achievement"] not in achs or a["achievement"] in ach):
            return "", ""
    sc = next((a for a in alts if "scene" in a), None)
    if sc is not None:
        scn, lvn = _scene_level_text(c, sc["scene"], sc["level"])
        return f"{name} signs drivers from {scn} level {lvn} on", f"Needs {scn} level {lvn}"
    a = alts[0]
    return (f"{name} signed drivers who had the rank {a['rank'] or 'needed'} by {a['before'][:10]}",
            f"Only for drivers who had rank {a['rank'] or 'needed'} by {a['before'][:10]}")


def _sponsor_any_text(c, alts):
    out = []
    for a in alts:
        if "scene" in a:
            out.append("%s level %s" % _scene_level_text(c, a["scene"], a["level"]))
        elif a["rank"]:
            out.append(f'rank {a["rank"]}' + (f' if you had it by {a["before"][:10]}' if a["before"] else ""))
    return " or ".join(out)


def _deal_terms(deal, d):
    """The deal with the terms of its signing day (P2 R11): a running deal keeps them until it ends."""
    if deal is not None and d and isinstance(d.get("terms"), dict):
        return dict(deal, terms=d["terms"])
    return deal


def sponsor_counts():
    """What a deal counts in its current week (only events after the signing, only entries seen before the week ended)."""
    return {"routes": set(), "days": set(), "improve": set(), "races": 0, "drag_wins": 0, "contracts": 0, "dnf": 0,
            **dict.fromkeys(SPONSOR_P2_TERMS, 0)}


def _classes_text(c, ids):
    names = [shop(c)["classes"].get(i, {}).get("name", i) for i in ids]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


# -- cars --
def _rent_note(c, t=None):
    """2026-12-20 (6.2) CARS 3.1: " (a rental does not count)" after the garage sponsor texts while rent is enabled
    and its start has passed at t (the fold passes its own time; exports their now), else "" (the 6.1 texts)."""
    rb = c.get("rent") if isinstance(c.get("rent"), dict) else {}
    st = _dated62(rb.get("start")) if rb.get("enabled") is True else None
    return " (a rental does not count)" if st is not None and st <= float(time.time() if t is None else t) else ""
# -- cars --


def sponsor_terms_text(c, deal, now=None):
    """Each weekly term as a short line for the page and the messages."""
    out = []
    for k in SPONSOR_TERMS:
        n = deal["terms"].get(k)
        if n is None:
            continue
        out.append({"routes": f"finish {n} different route{'s' if n != 1 else ''} a week",
                    "days": f"drive on {n} different day{'s' if n != 1 else ''} a week",
                    "improve": f"beat your best time from before the week on {n} route{'s' if n != 1 else ''} a week",
                    "races": f"finish {n} race{'s' if n != 1 else ''} against other players a week",
                    "drag_wins": f"win {n} drag duel{'s' if n != 1 else ''} a week",
                    "contracts": f"complete {n} daily contract{'s' if n != 1 else ''} a week",
                    "drive_days": f"drive on {n} different day{'s' if n != 1 else ''} a week",
                    "models_week": f"drive {n} different car model{'s' if n != 1 else ''} a week",
                    "jobs": f"do {n} paid job{'s' if n != 1 else ''} a week",
                    "villages": f"deliver to {n} different village{'s' if n != 1 else ''} a week",
                    "squares_week": f"drive through {n} different map square{'s' if n != 1 else ''} a week",
                    "max_dnf": "no race DNF" if n == 0 else f"at most {n} race DNF{'s' if n != 1 else ''} a week",
                    "garage": f"keep a {_classes_text(c, n) if isinstance(n, list) else n} car in your garage"
                              + _rent_note(c, now)}[k])
    return out


def sponsor_per_text(c, deal):
    what = {"finish": "paid route finish", "pb": "paid personal best", "record": "paid route record",
            "race_finish": "paid race finish", "drag_win": "paid drag win", "contract": "daily contract"}
    return [f"+{_money(c, v)} per {what[k]}" for k, v in sorted(deal["per"].items(), key=lambda kv: SPONSOR_EVENTS.index(kv[0]))]


def sponsor_status(c, deal, cnt, cars):
    """[{term, have, need, ok}] for one deal: what the counts of its current week say about each weekly term."""
    sh = shop(c)
    out = []
    for k in SPONSOR_TERMS:
        need = deal["terms"].get(k)
        if need is None:
            continue
        if k == "garage":
            have = 1 if any((sh["cars"].get(cid) or {}).get("class") in need for cid in cars) else 0
            out.append({"term": k, "have": have, "need": 1, "ok": have >= 1})
        elif k == "max_dnf":
            out.append({"term": k, "have": cnt["dnf"], "need": need, "ok": cnt["dnf"] <= need})
        else:
            have = len(cnt[k]) if isinstance(cnt[k], set) else cnt[k]
            out.append({"term": k, "have": have, "need": need, "ok": have >= need})
    return out


def _status_short(c, x, t=None):
    if x["term"] == "garage":
        return "no such car in the garage" + _rent_note(c, t)
    if x["term"] == "max_dnf":
        return f'{x["have"]} race DNF{"s" if x["have"] != 1 else ""}'
    unit = {"routes": "routes", "days": "days", "improve": "routes improved", "races": "races",
            "drag_wins": "drag wins", "contracts": "contracts", "drive_days": "days driven", "models_week": "car models",
            "jobs": "jobs", "villages": "villages", "squares_week": "map squares"}[x["term"]]
    return f'{x["have"]} of {x["need"]} {unit}'


def chapters_on(c):
    """The story chapters feature (part 4). A sponsor's chapter condition counts only while it is on; the fold keeps the
    number of finished chapters in person["chapter_n"] (chapters are done in order, so that is the highest one)."""
    return isinstance(c.get("chapters"), dict) and bool(c["chapters"].get("enabled"))


def sponsor_blocker(result, c, sid, deal, today):
    """Why this driver cannot sign this deal now ("" = can sign). Rank, chapter, badge, garage car, a recent drop."""
    return _sponsor_block(result, c, sid, deal, today)[0]


def _sponsor_block(result, c, sid, deal, today):
    """sponsor_blocker as (the sentence check_action answers, the short reason an offer shows; 6.1 2026-12-20: with
    the progress where there is one, e.g. "From rank Local: 230/300 XP"), ("", "") = can sign."""
    p = result["people"][sid]
    req, name = deal["requires"], deal["name"]
    if req.get("any"):                  # issue 3: any-of; the plain rank/chapter checks below are then empty
        why = _sponsor_any_block(result, c, sid, req["any"], name)
        if why[0]:
            return why
    elif req["rank"] and p["xp"] < req["rank_xp"]:
        return (f'{name} signs drivers from the rank {req["rank"]} on',
                f'From rank {req["rank"]}: {_int(p["xp"]):,}/{req["rank_xp"]:,} XP')
    if not req.get("any") and req["chapter"] and chapters_on(c) and _int(p.get("chapter_n")) < req["chapter"]:
        return (f'{name} signs drivers who finished story chapter {req["chapter"]}',
                f'After story chapter {req["chapter"]} ({_int(p.get("chapter_n"))}/{req["chapter"]} done)')
    ach = {a["id"]: a["name"] for a in result.get("ach_defs") or []}
    if req["achievement"] in ach and req["achievement"] not in p["ach"]:
        return (f'{name} wants to see your badge {ach[req["achievement"]]} first',
                f'Needs the badge {ach[req["achievement"]]}')
    if "garage" in deal["terms"] and not sponsor_status(c, {"terms": {"garage": deal["terms"]["garage"]}}, sponsor_counts(), p["cars"])[0]["ok"]:
        rn = _rent_note(c, result.get("now"))
        return (f'{name} wants a {_classes_text(c, deal["terms"]["garage"])} car in your garage first{rn}',
                f'Needs a {_classes_text(c, deal["terms"]["garage"])} car in your garage{rn}')
    until = (result.get("sp_cool") or {}).get((sid, deal["id"]), "")
    if until and today < until:
        return (f'{name} dropped you: they sign you again from {until}', f'Dropped you: signs you again from {until}')
    return "", ""


_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def opens_text(start, today):
    """6.1 (2026-12-20): "Opens Monday 21 Dec" for a start date within a year (English names, whatever the locale),
    else "Not open yet"."""
    try:
        d, t = datetime.date.fromisoformat(str(start)[:10]), datetime.date.fromisoformat(str(today)[:10])
    except ValueError:
        return "Not open yet"
    if not 0 < (d - t).days <= 300:
        return "Not open yet"
    return f"Opens {_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"


# ---------------------------------------------------------------- shop helpers
def shop(c):
    s = c["shop"]
    classes = {k: {"name": str(v.get("name") or k), "price": _int(v.get("price"))} for k, v in (s.get("classes") or {}).items()}
    cars = {}
    for x in s.get("cars") or []:
        if isinstance(x, dict) and x.get("id") and x.get("class") in classes:
            cars[str(x["id"])] = {"id": str(x["id"]), "name": str(x.get("name") or x["id"]), "class": x["class"],
                                  "price": _int(x.get("price"), classes[x["class"]]["price"])}
    titles = {str(t["id"]): {"id": str(t["id"]), "name": str(t.get("name") or t["id"]), "price": _int(t.get("price"))}
              for t in s.get("titles") or [] if isinstance(t, dict) and t.get("id")}
    # -- cars --
    rb = c.get("rent") if isinstance(c.get("rent"), dict) else {}
    if rb.get("enabled") is True:       # 2026-12-20 (6.2) CARS 3.1: the day pass prices (only while rent is enabled)
        m = _mod62("evo_cars")
        try:                            # K49: a broken module never breaks the shop (compute pauses on its own)
            pct = m.rent_rules(c)["pct"] if m is not None else None
        except Exception:               # noqa: BLE001
            pct = None
        if isinstance(pct, int) and not isinstance(pct, bool):
            for k, v in classes.items():
                over = ((s.get("classes") or {}).get(k) or {}).get("rent")
                v["rent"] = over if isinstance(over, int) and not isinstance(over, bool) and over >= 0 \
                    else v["price"] * pct // 100
            for x in cars.values():
                x["rent"] = classes[x["class"]]["rent"] if x["price"] == classes[x["class"]]["price"] \
                    else x["price"] * pct // 100
    # -- cars --
    bet = s.get("bet") or {}
    return {"classes": classes, "cars": cars, "titles": titles, "starter_class": s.get("starter_class") or "street",
            "sell_back": float(s.get("sell_back") or 0), "plate_price": _int(s.get("plate_price")),
            "bet": {"min": _int(bet.get("min"), 500), "max": _int(bet.get("max"), 10000),
                    "offer_s": 60 * _int(bet.get("offer_minutes"), 30), "window_s": 60 * _int(bet.get("race_window_minutes"), 120),
                    "offers_per_day": _int(bet.get("offers_per_day"), 10),
                    "offers_per_pair_per_day": _int(bet.get("offers_per_pair_per_day"), 3)}}


def ach_defs(c):
    """The achievements in display order with resolved numeric targets; [] when off. Bad rows are skipped:
    unknown metric, bad or repeated id, a rank name that is not in "ranks", a target below 1."""
    a = c.get("achievements")
    if not isinstance(a, dict) or not a.get("enabled"):
        return []
    ranks = {str(r[1]).strip().lower(): _int(r[0]) for r in c.get("ranks") or [] if isinstance(r, (list, tuple)) and len(r) >= 2}
    alls = {"routes": _int(c.get("routes_total"), 17), "classes": len(shop(c)["classes"])}
    # -- cars --
    alls["classes_driven"] = alls["classes"]        # 2026-12-20 (6.2) CARS 3.1: "all" classes driven
    # -- cars --
    out, ids = [], set()
    for i, x in enumerate(a.get("list") or []):
        if not isinstance(x, dict):
            continue
        aid, metric, t = str(x.get("id") or ""), x.get("metric"), x.get("target")
        if not ACH_ID_RE.match(aid) or aid in ids or metric not in ACH_METRICS:
            continue
        if metric == "rank":
            target = ranks.get(str(t or "").strip().lower(), 0)
        elif t == "all":
            target = alls.get(metric, 0)
        else:
            target = _int(t)
        if target < 1:
            continue
        ids.add(aid)
        out.append({"id": aid, "name": str(x.get("name") or aid)[:40], "desc": str(x.get("desc") or "")[:120],
                    "group": str(x.get("group") or "")[:20], "metric": metric, "target": target,
                    "money": max(0, _int(x.get("money"))), "xp": max(0, _int(x.get("xp"))),
                    "hidden": bool(x.get("hidden")), "order": _int(x.get("order"), 1000 + i)})
    out.sort(key=lambda d: (d["order"], d["id"]))
    return out


# ---------------------------------------------------------------- medal times + story chapters (approved by the owner 2026-12-16)
def parse_ms(v):
    """A medal time from career_config.json -> ms or None. An int is milliseconds; a string is "m:ss", "m:ss.fff" or
    seconds ("105.5"). Floats, bools, zero and junk are refused (a refused time drops its whole row)."""
    if isinstance(v, bool) or isinstance(v, float):
        return None
    if isinstance(v, int):
        return v if v > 0 else None
    m = TIME_RE.match(str(v or "").strip())
    if not m:
        return None
    mins, secs, frac = m.groups()
    if mins is not None and int(secs) >= 60:
        return None
    return ((int(mins or 0) * 60 + int(secs)) * 1000 + int((frac or "0").ljust(3, "0"))) or None


def medal_rules(c):
    """The medals block: defaults <- career_config.json, "pay" merged per tier and "auto" per key (a config that only
    says {"pay": {"gold": {"money": 1200}}} keeps the rest). Set times -> {aid: [(from, (gold, silver, bronze)), ...]}
    sorted by from; a bad row (a missing or junk time, gold > silver > bronze broken, a bad from) is left out."""
    base = json.loads(json.dumps(DEFAULTS["medals"]))
    user = c.get("medals") if isinstance(c.get("medals"), dict) else {}
    for k, v in user.items():
        if k == "pay" and isinstance(v, dict):
            for t, tv in v.items():
                if t in base["pay"] and isinstance(tv, dict):
                    base["pay"][t].update(tv)
        elif k == "auto" and isinstance(v, dict):
            base["auto"].update(v)
        elif k != "_note":
            base[k] = v
    a = base["auto"] if isinstance(base["auto"], dict) else {}
    pct = (_int(a.get("gold_pct")), _int(a.get("silver_pct")), _int(a.get("bronze_pct")))
    routes = {}
    raw = base.get("routes") if isinstance(base.get("routes"), dict) else {}
    for k, rows in raw.items():
        aid = str(k).split(":")[-1].strip()
        good = []
        for r in rows if isinstance(rows, list) else [rows]:
            if not isinstance(r, dict):
                continue
            g, s, b = parse_ms(r.get("gold")), parse_ms(r.get("silver")), parse_ms(r.get("bronze"))
            frm = str(r.get("from") or "")
            if g and s and b and g <= s <= b and (not frm or DAY_RE.match(frm)):
                good.append((frm, (g, s, b)))
        if aid and good:
            routes[aid] = sorted(good, key=lambda x: x[0])        # stable: of two rows with one from, the later wins
    pay = {t: (max(0, _int((base["pay"].get(t) or {}).get("money"))), max(0, _int((base["pay"].get(t) or {}).get("xp"))))
           for t in MEDAL_TIERS}
    return {"enabled": bool(base.get("enabled")), "start": str(base.get("start") or ""),
            "kinds": {str(k).upper() for k in base.get("kinds") or [] if isinstance(k, str)}, "pay": pay,
            "auto": bool(a.get("enabled")) and 100 <= pct[0] <= pct[1] <= pct[2], "pct": pct,
            "min_drivers": max(2, _int(a.get("min_drivers"), 2)), "round_ms": max(1, _int(a.get("round_ms"), 1000)),
            "routes": routes}


def set_times(mr, aid, day):
    """The set (admin) medal times of a route valid on `day`: the last row whose from <= day, else None."""
    out = None
    for frm, t in mr["routes"].get(str(aid), ()):
        if frm <= day:
            out = t
    return out


def auto_times(best, mr):
    """Automatic medal times from the route records in `best` ({"KIND:aid": {sid: ms}}): every route of an auto kind
    with min_drivers or more different drivers. Each time = record * pct / 100, rounded UP to round_ms."""
    if not mr["auto"]:
        return {}
    r, out = mr["round_ms"], {}
    for rk, board in best.items():
        if rk.split(":", 1)[0] in mr["kinds"] and len(board) >= mr["min_drivers"]:
            rec = min(board.values())
            out[rk] = tuple(((rec * p + 99) // 100 + r - 1) // r * r for p in mr["pct"])
    return out


def medal_tier(ms, times):
    """0 none, 1 bronze, 2 silver, 3 gold; a time equal to the target counts."""
    g, s, b = times
    return 3 if ms <= g else 2 if ms <= s else 1 if ms <= b else 0


def chapter_defs(c, feats=None):
    """The story chapters in order with checked goals; [] when off. `feats` = {"medals": bool, "contracts": bool}
    (None: read from c for today). Review 2026-12-16: a goal whose feature is off STAYS in its chapter (it waits:
    "waits" names the feature and its text says so). It counts what the fold counts, which is nothing while the
    feature is off, so switching medals or contracts on later can only finish chapters, never reopen one; leaving
    the goal out instead let drivers finish chapters 2-4 without it and lose them (money, XP, title, voucher) the
    moment medals went live. Bad rows are skipped: bad or repeated id, unknown metric, a target below 1, a rank
    name not in "ranks". A perk title whose id is a shop title, repeats another chapter's or is malformed is
    dropped (the chapter stays)."""
    ch = c.get("chapters")
    if not isinstance(ch, dict) or not ch.get("enabled"):
        return []
    if feats is None:
        feats = {"medals": medal_rules(c)["enabled"], "contracts": bool(contract_rules(c, local_day()).get("enabled"))}
    ranks = {str(r[1]).strip().lower(): _int(r[0]) for r in c.get("ranks") or [] if isinstance(r, (list, tuple)) and len(r) >= 2}
    shop_titles = set(shop(c)["titles"])
    out, ids, tids = [], set(), set()
    for x in ch.get("list") or []:
        if not isinstance(x, dict):
            continue
        cid = str(x.get("id") or "")
        if not ACH_ID_RE.match(cid) or cid in ids:
            continue
        goals = []
        for g in x.get("goals") or []:
            if not isinstance(g, dict) or g.get("metric") not in CH_METRICS:
                continue
            m = g["metric"]
            t = ranks.get(str(g.get("target") or "").strip().lower(), 0) if m == "rank" else _int(g.get("target"))
            if t < 1:
                continue
            text = str(g.get("text") or f"{t:,} {CH_UNITS[m]}")
            if CH_NEEDS.get(m) and not feats.get(CH_NEEDS[m]):        # waits for its feature (display only)
                tail = CH_WAITS[CH_NEEDS[m]]
                goals.append({"metric": m, "target": t, "unit": CH_UNITS[m], "text": text[:80 - len(tail)] + tail,
                              "waits": CH_NEEDS[m]})
                continue
            goals.append({"metric": m, "target": t, "unit": CH_UNITS[m], "text": text[:80]})
        if not goals:
            continue
        ids.add(cid)
        title = None
        tt = x.get("title")
        if isinstance(tt, dict) and ACH_ID_RE.match(str(tt.get("id") or "")) and str(tt["id"]) not in shop_titles \
                and str(tt["id"]) not in tids:
            title = {"id": str(tt["id"]), "name": str(tt.get("name") or tt["id"])[:40]}
            tids.add(title["id"])
        out.append({"id": cid, "n": len(out) + 1, "name": str(x.get("name") or cid)[:40], "text": str(x.get("text") or "")[:240],
                    "money": max(0, _int(x.get("money"))), "xp": max(0, _int(x.get("xp"))), "title": title, "goals": goals})
    return out


def voucher_rules(c, defs):
    """The dealer voucher perk, or None: chapters on, voucher on, its chapter among `defs`, pct 1..90, known classes."""
    ch = c.get("chapters") if isinstance(c.get("chapters"), dict) else {}
    v = ch.get("voucher") if isinstance(ch.get("voucher"), dict) else {}
    pct = _int(v.get("pct"))
    classes = [k for k in v.get("classes") or [] if k in shop(c)["classes"]]
    if not defs or not v.get("enabled") or not 1 <= pct <= 90 or not classes:
        return None
    if str(v.get("chapter") or "") not in {d["id"] for d in defs}:
        return None
    return {"chapter": str(v["chapter"]), "pct": pct, "classes": classes}


def title_names(c, defs=None):
    """id -> name of every title a driver can hold: the shop's plus the story chapters' perk titles."""
    out = {k: v["name"] for k, v in shop(c)["titles"].items()}
    for d in defs or ():
        if d["title"]:
            out.setdefault(d["title"]["id"], d["title"]["name"])
    # -- progression 2.0 --
    pr = c.get("progress") if isinstance(c.get("progress"), dict) else {}
    if pr.get("start"):                 # 2026-12-20 (6.2) P2 hook 3: the scene titles once scenes are on in some row
        PG = _mod62("evo_progress")
        try:
            for tid, name in (PG.scene_titles(c) if PG is not None else ()):
                out.setdefault(str(tid), str(name))
        except Exception:               # noqa: BLE001 - a P2 fault never takes the shop's titles down
            pass
    # -- progression 2.0 --
    # -- story --
    for tid, name, _n, _ch in _story_titles(c):
        out.setdefault(tid, name)
    # -- story --
    return out


# ---------------------------------------------------------------- club races (approved by the owner 2026-12-16)
def club_rules(c, day):
    """The club block for one day: defaults <- career_config.json's block <- every change with from <= day (like
    contract_rules), so a new split or bonus from a date on never re-pays races already run."""
    base = json.loads(json.dumps(DEFAULTS["club"]))
    user = c.get("club") if isinstance(c.get("club"), dict) else {}
    changes = [x for x in (user.get("changes") or []) if isinstance(x, dict) and str(x.get("from") or "9999") <= day]
    for layer in [user] + sorted(changes, key=lambda x: str(x["from"])):
        for k, v in layer.items():
            if k in ("changes", "from", "_note"):
                continue
            if k == "finish_bonus" and isinstance(v, dict):
                base[k].update(v)
            else:
                base[k] = v
    return base


def club_levels(cr):
    """{id: {"id", "name", "fee"}} in config order; a row with a bad or repeated id or a fee below 1 is skipped."""
    out = {}
    for x in cr.get("levels") or []:
        lid = str(x.get("id") or "") if isinstance(x, dict) else ""
        if ACH_ID_RE.match(lid) and lid not in out and _int(x.get("fee")) > 0:
            out[lid] = {"id": lid, "name": str(x.get("name") or lid)[:30], "fee": _int(x.get("fee"))}
    return out


def club_split(cr, n):
    """The % per entered place for a field of n entered starters: the table with the largest size <= n
    (winner takes all when no table fits or a table is malformed)."""
    best, size = [100], 0
    for k, v in (cr.get("split") or {}).items():
        s = _int(k)
        if 2 <= s <= n and s > size and isinstance(v, list) and v and sum(v) > 0 and all(
                isinstance(w, int) and not isinstance(w, bool) and w >= 0 for w in v):
            best, size = list(v), s
    return best


def club_payouts(total, shares, finishers):
    """Split `total` over the first `finishers` entered places by `shares`, re-weighted when fewer drivers finished
    than places are paid. Whole euros, the rounding rest to the winner: the payouts always add up to `total`."""
    w = [x for x in shares[:finishers]]
    if sum(w) <= 0:
        w = [1]
    out = [total * x // sum(w) for x in w]
    out[0] += total - sum(out)
    return out + [0] * (finishers - len(out))


# ---------------------------------------------------------------- crews (the owner 2026-12-17)
def back_settings(c):
    """The backs block (the owner 2026-12-17, pool) with safe numbers."""
    r = c.get("backs") if isinstance(c.get("backs"), dict) else {}
    lo = max(1, _int(r.get("min"), 500))
    return {"enabled": r.get("enabled") is True, "min": lo, "max": max(lo, _int(r.get("max"), 10000)),
            "window_s": 60 * max(5, min(24 * 60, _int(r.get("window_minutes"), 60))),
            "per_day": max(1, _int(r.get("per_day"), 10)), "open_max": max(1, _int(r.get("open_max"), 3))}


def pool_shares(pool, stakes):
    """Split `pool` over `stakes` by size, whole money, summing to exactly `pool` (largest remainder; a tie goes to
    the earlier back)."""
    tot = sum(stakes)
    if tot <= 0:
        return [0 for _ in stakes]
    out = [pool * x // tot for x in stakes]
    order = sorted(range(len(stakes)), key=lambda i: (-(pool * stakes[i] % tot), i))
    for i in order[:pool - sum(out)]:
        out[i] += 1
    return out


def crew_settings(c):
    r = c.get("crews") if isinstance(c.get("crews"), dict) else {}
    return {"enabled": r.get("enabled") is True, "max_members": max(2, min(50, _int(r.get("max_members"), 8))),
            "create_fee": max(0, _int(r.get("create_fee"))),
            "max_requirements": max(1, min(5, _int(r.get("max_requirements"), 3))),
            "apply_s": 86400 * max(1, min(60, _int(r.get("apply_days"), 7))),
            "invite_s": 3600 * max(1, min(24 * 30, _int(r.get("invite_hours"), 48)))}


def crew_req_parse(code):
    """A requirement code -> {"type": "time", "route": "KIND:aid", ...} or {"type": "stat", "metric", "n"}; None if bad."""
    m = CREW_REQ_RE.match(str(code or ""))
    if not m:
        return None
    if m.group(1):
        return {"code": m.group(0), "type": "time", "kind": m.group(1), "aid": m.group(2), "route": f"{m.group(1)}:{m.group(2)}"}
    n = int(m.group(4))
    if (m.group(3) not in CREW_STATS and m.group(3) not in RP_CREW_STATS) or n < 1:      # 6.0: + roleplay stats
        return None
    return {"code": m.group(0), "type": "stat", "metric": m.group(3), "n": n}


def crew_req_text(req, names, c):
    """What a requirement asks, in words (the benchmark time of a time requirement is shown next to it)."""
    if req["type"] == "time":
        return "beat the slowest member on " + route_name(names, req["kind"], req["aid"])
    if req["metric"] == "rank":
        hit = [str(r[1]) for r in c.get("ranks") or () if _int(r[0]) == req["n"]]
        return f'reach {hit[0]} ({req["n"]:,} XP)' if hit else f'{req["n"]:,} XP'
    if req["metric"] == "taxi_stars":                   # 6.0 roleplay stats (section 5b)
        return f'a taxi rating of {req["n"] / 10:g} stars (last 20 rides)'
    if req["metric"] == "map_pct":
        return f'{req["n"]:,}% of the map driven'
    if req["metric"] == "clean_licence":
        return f'{req["n"]:,} licence point{"" if req["n"] == 1 else "s"} or more'
    unit = (CREW_UNIT_ONE.get(req["metric"]) or RP_CREW_ONE.get(req["metric"])) if req["n"] == 1 else None
    return f'{req["n"]:,} {unit or CH_UNITS.get(req["metric"]) or RP_CREW_UNITS.get(req["metric"], req["metric"])}'


def clean_crew_name(text):
    name = " ".join(str(text or "").split())
    if not CREW_NAME_RE.match(name):
        raise ValueError("a crew name is 3 to 24 letters, digits, spaces or ' & . ! -, starting with a letter or digit")
    flat = re.sub(r"[^A-Z0-9]", "", name.upper())
    if any(b in flat for b in PLATE_BLOCK):
        raise ValueError("pick another crew name")
    return name


def clean_crew_tag(text):
    tag = re.sub(r"\s+", "", str(text or "")).upper()
    if not CREW_TAG_RE.match(tag):
        raise ValueError("a crew tag is up to 4 letters or digits")
    if tag and any(b in tag for b in PLATE_BLOCK if len(b) <= 4):
        raise ValueError("pick another crew tag")
    return tag


def clean_plate(text):
    t = re.sub(r"\s+", " ", str(text or "").upper()).strip()
    if not PLATE_RE.match(t):
        raise ValueError("a plate is 1 to 8 letters, digits, spaces or dashes")
    squashed = re.sub(r"[ \-]", "", t)
    if any(b in squashed for b in PLATE_BLOCK):
        raise ValueError("pick another plate text")
    return t


# ---------------------------------------------------------------- journal + ledger files
def journal_entry(ev):
    """The part of a Tracker event the career needs, or None (no Steam ID, a launch, ...)."""
    t = ev.get("type", "run")
    if t == "run" and ev.get("sid") and ev.get("ms"):
        return {"sig": ev["sig"], "type": "run", "ts": ev["ts"], "kind": ev["kind"], "aid": ev["aid"],
                "sid": ev["sid"], "driver": ev["driver"], "ms": ev["ms"]}
    if t == "activity" and ev.get("sid") and TS_RE.match(str(ev.get("ts") or "")) and TS_RE.match(str(ev.get("end") or "")):
        # 2026-12-20 (a tester): an EVO event (roads closed, no traffic) this driver was in, from ts to end.
        # Speed-camera fines inside it are void (see RP_EVENT_*); an engine without this ignores the type.
        return {"sig": ev["sig"], "type": "activity", "ts": ev["ts"][:19], "end": ev["end"][:19], "sid": ev["sid"],
                "driver": str(ev.get("driver") or "")[:40], "kind": str(ev.get("kind") or "")[:20], "aid": str(ev.get("aid") or "")[:30]}
    if t == "race":
        players = [{"sid": p.get("sid"), "driver": p["driver"], "pos": p["pos"], "status": p["status"]}
                   for p in ev.get("players") or [] if isinstance(p, dict)]
        if len(players) >= 2 and any(p["sid"] for p in players):
            e = {"sig": ev["sig"], "type": "race", "ts": ev["ts"], "kind": ev["kind"], "aid": ev["aid"], "players": players}
            if isinstance(ev.get("start"), str) and TS_RE.match(ev["start"]):
                e["start"] = ev["start"][:19]          # lights out, when the Tracker gives it (bets need a race START)
            return e
    return None


def read_jsonl(path):
    out, bad = [], 0
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.replace("\x00", "").strip()       # a power cut can leave a NUL-filled tail
                if line:
                    try:
                        v = json.loads(line)
                    except ValueError:
                        bad += 1
                        continue
                    if isinstance(v, dict):
                        out.append(v)
                    else:
                        bad += 1
    except OSError:
        pass
    SKIPPED[path] = bad
    return out


def append_jsonl(path, entries, sync=False):
    """Append whole lines. A file that does not end in a newline (a torn write) gets one first, so the torn line
    cannot swallow the next entry; `sync` (the ledger: money) also flushes to disk."""
    if not entries:
        return
    data = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries).encode("utf-8")
    with open(path, "a+b") as f:
        f.seek(0, os.SEEK_END)
        if f.tell() > 0:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                data = b"\n" + data
            f.seek(0, os.SEEK_END)
        f.write(data)
        f.flush()
        if sync:
            os.fsync(f.fileno())


def read_journal(path=None):
    return read_jsonl(path or JOURNAL)


def append_journal(entries, path=None):
    append_jsonl(path or JOURNAL, entries)


def all_entries():
    # -- engine500 -- the same list; this process parses a line only once, and compute() can use the checkpoints
    K = _ckpt_mod()
    if K is not None:
        try:
            return K.load(JOURNAL, LEDGER, SKIPPED)
        except Exception:               # noqa: BLE001 - read them the plain way
            pass
    return read_jsonl(JOURNAL) + read_jsonl(LEDGER)


# -- cars --
def _whole_ok(v):
    """2026-12-20 (6.2): a stored amount is a whole number >= 0 (not a bool)."""
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0
# -- cars --


def _entry_ok(e):
    """Shape check before the fold: one hand-edited or torn entry must not take every wallet down."""
    if not isinstance(e, dict):
        return False
    ts = e.get("ts")
    if not isinstance(ts, str) or not TS_RE.match(ts):
        return False
    t = e.get("type")
    need = _NEEDS.get(t)
    if need is None:
        return True                                   # unknown types are ignored by the fold
    if any(e.get(k) is None for k in need):
        return False
    if t != "race" and not isinstance(e["sid"], str):
        return False
    if t == "run":
        return isinstance(e["ms"], int) and not isinstance(e["ms"], bool) and e["ms"] > 0
    if t == "activity":
        return isinstance(e["end"], str) and bool(TS_RE.match(e["end"]))
    if t == "race":
        return isinstance(e["players"], list) and all(
            isinstance(q, dict) and isinstance(q.get("pos"), int) and isinstance(q.get("status"), str)
            and (q.get("sid") is None or isinstance(q.get("sid"), str)) for q in e["players"])
    if t == "bet_offer":
        return isinstance(e["to"], str) and isinstance(e["bet"], str) and _int(e["stake"], -1) >= 0
    if t == "club_enter":
        return isinstance(e["entry"], str) and isinstance(e["level"], str) and _int(e["fee"], -1) >= 0
    if t == "back":
        return isinstance(e["to"], str) and isinstance(e["back"], str) and _int(e["stake"], -1) >= 0
    if t == "club_leave":
        return isinstance(e["entry"], str)
    if t in ("sponsor_sign", "sponsor_quit"):
        return isinstance(e["sponsor"], str)
    if t.startswith("crew_"):
        return (isinstance(e["crew"], str) and all(isinstance(e[k], str) for k in ("name", "to", "mode", "gate") if k in need)
                and (t != "crew_rules" or (isinstance(e["reqs"], list) and all(isinstance(r, str) for r in e["reqs"]))))
    if t == "admin_money":                            # 2026-12-20: whole euros, either sign, sane size
        return isinstance(e["money"], int) and not isinstance(e["money"], bool) and abs(e["money"]) <= 100_000_000
    if t == "rp_tp":                                  # 6.1: [t_pre, x_pre, z_pre, t_post, x_post, z_post] rows
        return isinstance(e["tps"], list) and 1 <= len(e["tps"]) <= TP_ROWS_PER_ENTRY and all(_tp_row(r) for r in e["tps"])
    # -- cars --
    if t == "rent_car":                               # 2026-12-20 (6.2) F3: the price decided at check time
        return (isinstance(e["car"], str) and isinstance(e["day"], str) and bool(DAY_RE.match(e["day"]))
                and _whole_ok(e["price"]))
    if t == "car_use":                                # the pieces are cleaned again by the pre-pass (evo_cars)
        return isinstance(e["pieces"], list)
    # -- cars --
    # -- police2 --
    if t == "fake_plate":                             # 2026-12-20 (6.2) F5: amounts decided at check time
        return isinstance(e["car"], str) and isinstance(e["on"], bool) and _whole_ok(e["price"])
    if t == "impound_release":
        return isinstance(e["car"], str) and _whole_ok(e["fee"])
    if t == "rp_plate":                               # K53: the decision and the amounts are stored in the entry
        return (isinstance(e["target"], str) and isinstance(e["car"], str) and isinstance(e["caught"], bool)
                and all(_whole_ok(e[k]) for k in ("fine", "points", "officer_pay", "fee") if k in e))
    # -- police2 --
    # -- condition --
    if t in COND_KINDS:                               # the price was decided at check time
        return (isinstance(e["car"], str) and _whole_ok(e["price"])
                and (e["what"] in ("full", "urgent", "service") if t == "car_repair" else _whole_ok(e["days"])))
    if t == "rp_hit":
        return isinstance(e["hits"], list) and all(
            isinstance(h, list) and len(h) == 2 and all(type(v) is int for v in h) for h in e["hits"])
    # -- condition --
    # -- police stops --
    if t == "rp_stop":
        return (e["act"] in ("warn", "fine", "letgo", "fled", "turnin", "rate")
                and (e["act"] == "turnin" or isinstance(e.get("target"), str))
                and all(_whole_ok(e[k]) for k in ("level", "fine", "points", "pay", "stars") if k in e))
    # -- police stops --
    # -- ring --
    if t in RING_KINDS:                               # evo_ring checks the rest of the shape; the price must be sane
        rg = _mod62("evo_ring")
        return (t == "rp_lap" or _whole_ok(e["price"])) and (rg is None or rg.entry_ok(e))
    # -- ring --
    # -- social --
    if t in SOC_KINDS:
        return isinstance(e["to"], str) and all(_whole_ok(e[k]) for k in need[2:])
    # -- social --
    # -- property --
    if t in PROP_KINDS:
        m = _mod62("evo_property")
        return m is None or m.entry_ok(e)
    # -- property --
    if t in RP_KINDS:                                 # 2026-12-20 roleplay: stored amounts are whole euros >= 0
        if t == "rp_cruise":                          # -- speed rules --
            return isinstance(e["on"], bool)
        if t in ("rp_cells", "rp_cars"):
            return isinstance(e[need[1]], list) and all(isinstance(x, str) for x in e[need[1]])
        if t in ("rp_job", "rp_fine", "rp_bust", "rp_group") and not isinstance(e[need[1]], str):
            return False
        if t == "rp_fuel" and (isinstance(e["litres"], bool) or not isinstance(e["litres"], (int, float))):
            return False
        return all(isinstance(e[k], int) and not isinstance(e[k], bool) and e[k] >= 0
                   for k in need[1:] if k in ("pay", "money", "cost", "fee", "fine", "officer_pay"))
    return True


RP_EVENT_BEFORE_S = 5      # a fine this long before the event's start line still counts as in it (log/box clocks)
RP_EVENT_GRACE_S = 45      # ... and this long after its exit (the teleport back, a slow send)
RP_NOT_EVENTS = {"GARAGE"}  # free-roam "activities" that close no road (the garage menu): fines there still count


def _activity_intervals(entries):
    """{sid: [(start, end) epoch]} of the board's "activity" journal entries (every EVO event a driver was in)."""
    out = {}
    for e in entries:
        if isinstance(e, dict) and e.get("type") == "activity" and _entry_ok(e) and e.get("kind") not in RP_NOT_EVENTS:
            a, b = _epoch(e["ts"]), _epoch(e["end"])
            if a and b >= a:
                out.setdefault(e["sid"], []).append((a, b))
    return out


def _rp_hit_epoch(e):
    """When an app action really happened: the box queue time in its ref ("box|<id>|<epoch>"), else its ts."""
    parts = str(e.get("ref") or "").split("|")
    if len(parts) == 3 and parts[0] == "box" and parts[2].isdigit():
        return float(parts[2])
    return _epoch(e.get("ts"))


def rp_in_event(intervals, sid, at):
    return any(a - RP_EVENT_BEFORE_S <= at <= b + RP_EVENT_GRACE_S for a, b in (intervals or {}).get(sid, ()))


# -- engine500 --
class _EventIndex:
    """rp_in_event() for the fold: each driver's events by start, with the latest end so far, so one fine is one
    bisect instead of a walk over every event the driver was ever in. Same comparisons, same answers."""

    def __init__(self, intervals=None):
        self.d = {sid: sorted((a - RP_EVENT_BEFORE_S, b + RP_EVENT_GRACE_S) for a, b in v)
                  for sid, v in (intervals or {}).items()}
        self.top = {}

    def add(self, sid, a, b):
        bisect.insort(self.d.setdefault(sid, []), (a - RP_EVENT_BEFORE_S, b + RP_EVENT_GRACE_S))
        self.top.pop(sid, None)

    def hit(self, sid, at):
        lst = self.d.get(sid)
        if not lst:
            return False
        top = self.top.get(sid)
        if top is None:
            top, m = [], -math.inf
            for _a, b in lst:
                m = max(m, b)
                top.append(m)
            self.top[sid] = top
        i = bisect.bisect_right(lst, (at, math.inf))
        return i > 0 and top[i - 1] >= at
# -- engine500 --


def race_start(e):
    """When a race started: lights out when journaled ("start"), else the lobby-open time the race sig begins with,
    else (old/hand-made entries) its end ts."""
    s = e.get("start")
    if isinstance(s, str) and TS_RE.match(s):
        return s[:19]
    sig = str(e.get("sig") or "")
    return sig[:19] if TS_RE.match(sig) else e["ts"][:19]


# -- 6.2 shared --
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
# -- 6.2 shared --


# ---------------------------------------------------------------- the career itself
class _Person(dict):
    pass


# -- engine500 --
_CKPT = {}


def _ckpt_mod():
    """evo_ckpt.py next to this file, None without it. Loaded like _mod62 does, but not one of the career's modules:
    it changes no answer, and without it nothing pauses."""
    path = os.path.join(HERE, "evo_ckpt.py")
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
        if _CKPT.get("key") != key:
            with open(path, "rb") as f:
                src = f.read()
            mod = types.ModuleType("evo62_evo_ckpt")
            mod.__file__ = path
            exec(compile(src, path, "exec"), mod.__dict__)      # noqa: S102 - our own module file, next to this one
            _CKPT.update(key=key, mod=mod)
        return _CKPT["mod"]
    except Exception:                   # noqa: BLE001 - the full fold needs nothing of it
        return None


def _no_gc():
    """No garbage collection while millions of small objects are made or walked (evo_ckpt.no_gc)."""
    K = _ckpt_mod()
    return K.no_gc() if K is not None else contextlib.nullcontext()


# Every name compute() itself uses. A feature that adds one may keep state in it that no checkpoint knows of (a reward
# would then be paid twice): with an unknown name there are no checkpoints, only the slower full fold. So: put new state
# into state_get() / state_set() (st_maps, st_objs, ...) first, then the name in here.
CKPT_NAMES = frozenset("""
    PG _c2 _c2m _car_fault _carm _cm _crew_can _load62 _pg _po _pom _setup62 _sh a ach_check ach_get ach_getter
    ach_metric ach_need ach_police ach_value act62 asked award b back_race back_results backs beat best bets bk
    blk62 book books c c2book c2s c2x cap_drag cap_drag_vs cap_pb cap_races cap_rec cap_route car_at car_mark
    car_state cbook cdays chdefs ck club club_race club_results cmap contract_check contracts_of counted62 cr
    crew2 crew_add crew_apps crew_badges crew_bench crew_codes crew_drop crew_fold crew_passes crew_pending
    crew_req_check crew_tick crews crews2_lost cs cs2 cur cur62 cur_ch cur_day cur_late cur_week cur_week_end d
    day_of daylog deadlines deal deals defs dlog drag drivers drove due_of e end_deal entries est event_hit
    exp_at exp_soon expire expire_all fake_at fin fold g gf_snap h holder i job_stops judge_medal k last_drag
    last_race last_seen learned62 legend62 lg live62 lp_memo max_ledger_ts max_seq medal_auto medal_times
    medal_today min_fin mr n names names_of nd need62 new now now_t nxt o offer_s open_backs open_bets open_club
    p p2c paid paid_club_bonus paid_drag paid_drag_vs paid_pb paid_races paid_rec paid_route pairs pass_for pay
    pb people person pg pieces po police2_closing pub r rank_of ranks rec recent registered_ids result
    rp_badge_add rp_badge_memo rp_badges rp_charge rp_earn rp_fold rp_fold_state rp_licence rp_on62 rp_on_memo
    rp_plate_fold rp_rules rp_star_memo rp_stat rp_void_of rp_waive62 rrules s2 seen seen_names set_best
    settle_one settle_to sh shared_errors shr sid sig since skipped snap sp_befores sp_bonus sp_cnt sp_cool
    sp_day sp_fill sp_gf sp_on sp_past sp_signs st_days st_lists st_maps st_objs st_sets stat state_get
    state_set stops_memo t this_week tiers tnames today top2 touched trace tt typ v v2rows vr w wbase wcheck
    wdefs win window_s wk_on wlog wlogs wsnap x
    ST _cd _msm _pr _prm _rm cdf cdm cm cruise ex fday fdm first_day fold_ts ms_at ms_dirty ms_first_flash ms_memo msb
    prop ring rp_stop_fold scm srm st_at stm story story_do story_stat t_e
""".split())
CKPT_FOLD_KEYS = {"rules", "convoys", "fined", "spots", "events", "end"}      # rp_fold_state, the same way
CKPT_BADGE_KEYS = {"jobs", "map", "counted"}                                  # rp_badge_memo


def _ckpt_new_names():
    code = compute.__wrapped__.__code__
    return sorted((set(code.co_varnames) | set(code.co_cellvars)) - CKPT_NAMES)


LAST_CKPT = {}                          # the last compute of this process: {"level", "folded", "saved", "error"}


def _ckpt_run(entries, c, names, now):
    """The checkpoints (evo_ckpt.py) for this compute, or None: a list that did not come from the two files, a short
    career, switched off, or the module is not there."""
    K = _ckpt_mod()
    if K is None or getattr(entries, "files", None) is None:
        return None
    cfg = K.settings(c)
    if not cfg["on"] or len(entries) < cfg["min"]:
        return None
    unknown = _ckpt_new_names()
    if unknown:
        LAST_CKPT.update(level=None, folded=len(entries), saved=[],
                         error="compute() has names CKPT_NAMES does not know: " + ", ".join(unknown[:8]))
        return None
    folder = os.path.join(os.path.dirname(os.path.abspath(EXPORT)), "career_ckpt")
    if os.path.exists(os.path.join(folder, "BAD")):     # evo_ckpt.check() found a difference
        return None
    day = local_day(now)
    # every evo_*.py next to the engine: a feature module added later counts without being named here
    files = [os.path.abspath(__file__), *(os.path.join(HERE, n) for n in sorted(os.listdir(HERE))
             if n.startswith("evo_") and n.endswith(".py")), *rp_paths(c), os.path.join(HERE, RP_WORLD62)]
    more = [bool(contract_rules(c, day).get("enabled")), _required62(c, now)]
    grace = max(0, _int(((c.get("rent") if isinstance(c.get("rent"), dict) else {}) or {}).get("grace_s"), 60))

    def blocks(new, asked, known):
        """Does a new line change what the old part looked up ahead of time: an EVO event around a fine that was
        already folded, or the car driven at a pay that was already folded?"""
        ev, cars, last = asked
        t_last = _epoch(last) if last else None
        for e in new if t_last is not None else ():         # cruise switched before something already folded
            if isinstance(e, dict) and e.get("type") == "rp_cruise" and _entry_ok(e) and _rp_hit_epoch(e) <= t_last:
                return True
        for sid, lst in _activity_intervals(new).items():
            for at in ev.get(sid, ()):
                if any(a - RP_EVENT_BEFORE_S <= at <= b + RP_EVENT_GRACE_S for a, b in lst):
                    return True
        old = None
        for e in new:
            if not isinstance(e, dict) or e.get("type") != "car_use" or not _entry_ok(e):
                continue
            if old is None:
                old = known()
            if e.get("sig") in old:
                return True
            ts = cars.get(e["sid"])
            for x in e["pieces"] if ts else ():
                f, to = (x.get("from"), x.get("to")) if isinstance(x, dict) else (None, None)
                if not isinstance(f, (int, float)) or not isinstance(to, (int, float)):
                    continue
                i = bisect.bisect_left(ts, f - 600 - grace)     # (600: the most grace_s can be, evo_cars.rent_rules)
                if i < len(ts) and ts[i] <= to + 600 + grace:
                    return True
        return False
    return K.Run(entries, K.fingerprint(c, names, files, more), folder, cfg, day, float(now), _entry_ok, blocks)


def _checkpointed(fold):
    """compute() from the newest checkpoint that fits, when `entries` came from all_entries() of a long career. The
    answer is the same either way; any doubt means the full fold (compute.__wrapped__ always does that one)."""
    @functools.wraps(fold)
    def compute(entries, c, names=None, now=None, trace=None):
        now = now or time.time()
        with _no_gc():
            run = None
            LAST_CKPT.clear()
            if trace is None:
                try:
                    run = _ckpt_run(entries, c, names, now)
                    if run is not None:
                        out = fold(entries, c, names, now, None, run)
                        LAST_CKPT.update(level=run.level, folded=len(run.rows), saved=run.saved, error=run.error)
                        return out
                except Exception as ex:     # noqa: BLE001 - a shortcut never decides: fold everything
                    LAST_CKPT.update(level=None, folded=len(entries), saved=[], error=f"{type(ex).__name__}: {ex}"[:200])
            out = fold(entries, c, names, now, trace)
            if run is not None and run.head is not None:
                run.discard()               # the checkpoint failed and the lines are fine: not once more next time
            return out
    return compute
# -- engine500 --


@_checkpointed
def compute(entries, c, names=None, now=None, trace=None, ck=None):
    """Fold journal + ledger (oldest first) into wallets, garages and bets. Pure for a given `now`.
    Returns {"drivers": [...public...], "recent": [...], "people": {sid: full state}, "bets": {id: bet}, ...}.
    `trace` (config_diff only): a list that gets one row per one-off payout (contract, weekly, achievement, story,
    sponsor, club, bet) with a key that is the same under any config, so a row that disappears can be listed."""
    now = now or time.time()
    ranks = sorted(([_int(x[0]), str(x[1])] for x in c["ranks"]), key=lambda r: r[0]) or [[0, "Driver"]]
    fin, new, pb, rec = c["finish"], c["new_route"], c["personal_best"], c["route_record"]
    win, beat, drag = c["race_win"], c["race_per_driver_beaten"], c.get("drag_win") or {"money": 0, "xp": 0}
    cap_route, cap_races = _int(fin.get("paid_per_route_per_day"), 5), _int(c.get("races_paid_per_day"), 10)
    cap_pb, cap_rec = _int(pb.get("paid_per_route_per_day"), 6), _int(rec.get("paid_per_route_per_day"), 1)
    cap_drag, cap_drag_vs = _int(c.get("drag_paid_per_day"), 5), _int(c.get("drag_paid_per_opponent_per_day"), 0)
    min_fin = max(1, _int(c.get("race_min_finishers"), 2))
    sh = shop(c)
    offer_s, window_s = sh["bet"]["offer_s"], sh["bet"]["window_s"]
    defs = ach_defs(c)
    mr = medal_rules(c)
    chdefs = chapter_defs(c, {"medals": mr["enabled"], "contracts": bool(contract_rules(c, local_day(now)).get("enabled"))})
    vr = voucher_rules(c, chdefs)
    tnames = title_names(c, chdefs)
    medal_auto, medal_today = {}, None     # automatic medal times of the day being folded / of today (frozen at day start)
    people, best, top2, recent, bets, open_bets = {}, {}, {}, [], {}, {}
    paid_route, paid_pb, paid_rec, paid_races, paid_drag, paid_drag_vs = {}, {}, {}, {}, {}, {}
    today = local_day(now)
    cdays, last_seen, daylog, cur_day = {}, {}, {}, ""     # contracts per day, route -> last day, (sid, day) -> that day
    touched = set()                    # Steam IDs whose state the current entry changed: their achievements are checked
    holder = {}                        # route key -> Steam ID strictly fastest of 2+ drivers (None: no such driver)
    skipped, max_ledger_ts = 0, ""
    # weekly challenges + sponsor deals (approved by the owner 2026-12-16): both only fold anything while switched on
    this_week = week_of(today)
    wdefs, wlogs, wbase, last_race, last_drag = {}, {}, {}, {}, {}   # week -> challenges; (sid, week) -> log; (sid, route) ->
    deals, sp_past, sp_signs, sp_cool, sp_day, books = {}, {}, {}, {}, {}, {}   # best before the week; sid -> last race/drag day
    cur_week, cur_week_end, cur_late = "", "", False
    club, open_club, club_results, paid_club_bonus = {}, {}, [], {}    # club races: entry id -> entry; decided races
    bk = back_settings(c)
    backs, open_backs, back_results = {}, {}, []      # backs (the owner 2026-12-17): back id -> back; decided pools
    cs = crew_settings(c)
    crews, crew_apps, crew_pending = {}, {}, set()      # crew id -> crew; sid -> last application; sids applying now
    rp_fold_state = {"rules": {}, "convoys": {}, "fined": set(), "spots": [],   # 6.0: touched only by rp_* entries
                     "events": _EventIndex(_activity_intervals(entries if ck is None or ck.state is None else ck.new))}                     # who was in an EVO event, when
    rp_badge_memo = {"jobs": {}, "map": {}, "counted": None}    # 6.1: rp_badges' counts per driver, this compute only
    #                 (6.1 review: sid -> job counts / counted cells, kept by rp_badge_add as the fold adds them)
    ach_get, ach_need = {}, {}          # 6.1: metric -> its reader (ach_getter); sid -> {metric: smallest open target}
    # -- first day --
    fdm = _rp_mod("evo_firstday") if isinstance(c.get("first_day"), dict) and c["first_day"].get("enabled") is True else None
    fday = fdm.book(c) if fdm is not None else None      # None = off: nothing below changes
    # -- first day --
    crew_badges = any(a["metric"] == "crew" for a in defs)      # 6.1: a join by the entry test is checked at once
    ach_police = {a["id"] for a in defs if a["metric"] in ACH_POLICE_METRICS}    # 6.1 r3 (D8b): the driver's own

    def person(sid, driver=None, ts=""):
        p = people.get(sid)
        if p is None:
            p = people[sid] = {"driver": driver or "Unknown driver", "money": 0, "xp": 0, "finishes": 0, "routes": {},
                               "pbs": 0, "records": 0, "races": 0, "wins": 0, "drag_wins": 0, "last": "", "name_ts": "",
                               "name_since": "", "cars": {}, "starter": None, "titles": [], "title": "", "plate": "",
                               "history": [], "contracts": 0,
                               "sid": sid, "ach": {}, "days": set(), "dnf_day": "", "streak": 0, "streak_day": "",
                               "race_finishes": 0, "win_vs": 0, "bets_won": 0, "records_held": 0,
                               "medals": {}, "medal_money": 0, "chapters": {}, "chapter_n": 0, "cars_got": 0,
                               "voucher": None, "voucher_used": None,
                               "weekly": 0, "sponsor_money": 0, "club_races": 0, "club_wins": 0, "crew": "",
                               "crew_log": [],
                               # 2026-12-20 (6.2) F3, F5: never exported as they are (the exports pick their keys)
                               # -- cars --
                               "rent": {}, "car_paid": {}, "rent_days": set(), "car_last": None,
                               # -- cars --
                               # -- police2 --
                               "fake": None, "fake_spans": [], "impounded": {},
                               # -- police2 --
                               }
        touched.add(sid)
        if driver and ts >= p["name_ts"]:
            if not p["name_since"] or norm_name(driver) != norm_name(p["driver"]):
                p["name_since"] = ts           # since when this driver uses this name (drag pay checks it)
            p["driver"], p["name_ts"] = driver, ts
        if ts:
            p["last"] = max(p["last"], ts)
        return p

    def pay(p, ts, what, route, money, xp, public=True, public_what=None, real=None, src=None):
        # 2026-12-20 (6.1 r3 follow-up, D8f): public_what = the text the public feed shows instead of `what` (a row
        # that names another driver in a police matter keeps the name in the payee's own history only)
        # 2026-12-20 (6.2) K19: real = P2's top-up detail (stored only when passed, never in the public feed); src =
        # where the money comes from (None, "challenge", "crew_event", "realism", "scenes", "refund"): never stored,
        # it feeds P2's income view. Every 6.2 call passes public_what, real and src by keyword.
        p["money"] += money
        p["xp"] += xp
        row = {"at": ts, "driver": p["driver"], "what": what, "route": route, "money": money, "xp": xp}
        if real is not None:
            row["real"] = real
        if route == CREW_ROUTE and not money and not xp:
            # 5.2 (a tester 17/12: "Pay history should be only money"): crew steps go to their own log, not the pay history
            p["crew_log"].append(row)
            del p["crew_log"][:-KEEP_CREW_LOG]
            touched.add(p["sid"])
            return row
        p["history"].append(row)
        del p["history"][:-KEEP_HISTORY]
        touched.add(p["sid"])
        if public and (money or xp):
            pub = row if public_what is None else dict(row, what=public_what)
            if real is not None:                          # 2026-12-20 (6.2) K19: P2's detail stays in the own history
                pub = {k: v for k, v in pub.items() if k != "real"}
            recent.append(pub)
            if len(recent) > 8 * KEEP_RECENT:
                del recent[:-KEEP_RECENT]
        rs = p.get("rp")
        if money > 0 and rs and rs["debt"] > 0:        # 6.0: fine debt is paid from the next money that comes in
            take = min(rs["debt"], money)
            rs["debt"] -= take
            rs["debt_paid"] += take
            p["money"] -= take
            p["history"].append({"at": ts, "driver": p["driver"], "what": f"paid off {_money(c, take)} of fine debt"
                                 + (f" ({_money(c, rs['debt'])} left)" if rs["debt"] else ""), "route": "Fines",
                                 "money": -take, "xp": 0})
            del p["history"][:-KEEP_HISTORY]
        # -- progression 2.0 --
        if money > 0 and pg is not None:                  # 2026-12-20 (6.2) K19: P2's income view (skips refunds)
            _pg("money_in", p, ts, route, money, src)
        # -- progression 2.0 --
        return row

    def award(sid, kind, key, at, what, money, xp):
        """config_diff's record of a one-off payout (review 2026-12-16): a no-op unless a trace list was passed."""
        if trace is not None:
            trace.append({"sid": sid, "kind": kind, "key": str(key), "at": at, "what": what, "money": money, "xp": xp})

    # -- engine500 -- no walk over every open bet at every entry: the earliest moment one can run out (never too late)
    exp_at = [-math.inf]

    def exp_soon(t):
        exp_at[0] = min(exp_at[0], t - 1.0)

    def expire(t_now):
        if t_now < exp_at[0]:
            return
        expire_all(t_now)
        exp_at[0] = min([(b["offered_t"] + offer_s if b["state"] == "offered" else b["accepted_t"] + window_s)
                         for b in open_bets.values()] + [x["entered_t"] + x["window_s"] for x in open_club.values()]
                        + [b["placed_t"] + b["window_s"] for b in open_backs.values()], default=math.inf) - 1.0
    # -- engine500 --

    def expire_all(t_now):
        for bid in list(open_bets):
            b = open_bets[bid]
            if b["state"] == "offered" and t_now - b["offered_t"] > offer_s:
                b["state"], b["ended"] = "expired", now_ts(b["offered_t"] + offer_s)
                del open_bets[bid]
                pay(people[b["from"]], b["ended"], f'bet offer to {people[b["to"]]["driver"]} ran out: stake back', "", b["stake"], 0, public=False)
                award(b["from"], "bet", f'{bid}|back', b["ended"], f'bet offer to {people[b["to"]]["driver"]}: stake back', b["stake"], 0)
            elif b["state"] == "active" and t_now - b["accepted_t"] > window_s:
                b["state"], b["ended"] = "refunded", now_ts(b["accepted_t"] + window_s)
                del open_bets[bid]
                for s in (b["from"], b["to"]):
                    other = people[b["to"] if s == b["from"] else b["from"]]["driver"]
                    pay(people[s], b["ended"], f"no race with {other} in time: bet stake back", "", b["stake"], 0, public=False)
                    award(s, "bet", f'{bid}|back', b["ended"], f"bet with {other}: stake back", b["stake"], 0)
        for xid in list(open_club):
            x = open_club[xid]
            if t_now - x["entered_t"] > x["window_s"]:
                x["state"], x["result"], x["ended"] = "expired", "refunded", now_ts(x["entered_t"] + x["window_s"])
                del open_club[xid]
                pay(people[x["sid"]], x["ended"], f'no {x["name"]} club race in time: entry fee back', CLUB_ROUTE,
                    x["fee"], 0, public=False)
                award(x["sid"], "club", f'{xid}|back', x["ended"], f'{x["name"]} club entry: fee back', x["fee"], 0)
        for bid in list(open_backs):
            b = open_backs[bid]
            if t_now - b["placed_t"] > b["window_s"]:
                b.update(state="done", result="refunded", why="no race in time", ended=now_ts(b["placed_t"] + b["window_s"]))
                del open_backs[bid]
                tname = people[b["to"]]["driver"]
                pay(people[b["sid"]], b["ended"], f"{tname} did not race in time: back stake returned", BACK_ROUTE,
                    b["stake"], 0, public=False)
                award(b["sid"], "back", f"{bid}|back", b["ended"], f"backed {tname}: stake back", b["stake"], 0)

    def snap(d):
        """Contracts of day d from everything folded so far (= every run before d)."""
        if d not in cdays:
            cut = (datetime.date.fromisoformat(d) - datetime.timedelta(days=contract_recent_days(c, d))).isoformat()
            active = {"racers": sum(1 for x in last_race.values() if x >= cut),
                      "draggers": sum(1 for x in last_drag.values() if x >= cut)}
            cdays[d] = [dict(k, done={}) for k in day_contracts(d, best, last_seen, c, names, active)]

    def dlog(sid, d):
        return daylog.setdefault((sid, d), {"routes": {}, "races": 0})

    def contract_check(p, sid, d, ts, ev, route, route_key=None, ms=None):
        for k in cdays.get(d) or ():
            if sid in k["done"]:
                continue
            t = k["type"]
            if t == "finish_route":
                ok = ev == "run" and route_key == k["route_key"]
            elif t == "beat_time":
                ok = ev == "run" and route_key == k["route_key"] and ms <= k["target_ms"]
            elif t == "routes_count":
                ok = ev == "run" and len(dlog(sid, d)["routes"]) >= k["count"]
            elif t in ("jobs_day", "jobs_clean"):       # -- missions --
                ok = ev == "job" and dlog(sid, d).get(t, 0) >= k["count"]
            else:
                ok = (t == "race_win" and ev == "race_win") or (t == "drag_win" and ev == "drag")
            if ok:
                k["done"][sid] = ts
                p["contracts"] += 1
                wlog(sid, week_of(d))["contracts"] += 1
                cn = sp_cnt(sid)
                if cn is not None:
                    cn["contracts"] += 1
                bonus, sname = sp_bonus(sid, d, ["contract"])
                pay(p, ts, "daily contract: " + k["title"] + (f" + {sname} bonus" if bonus else ""), route,
                    k["money"] + bonus, k["xp"])
                award(sid, "daily contract", k["id"], ts, k["title"], k["money"], k["xp"])

    def drove(p, day, dnf=False):
        """A driving day (a run, or a race finished or not). Keeps the clean streak: days in a row, none with a
        race DNF; a DNF sets it to 0 for that day. Entries come oldest first, so `day` never goes back."""
        p["days"].add(day)
        if dnf:
            p["dnf_day"], p["streak"], p["streak_day"] = day, 0, day
        elif day != p["streak_day"]:
            nxt = p["streak_day"] and (datetime.date.fromisoformat(p["streak_day"]) + datetime.timedelta(days=1)).isoformat()
            p["streak"], p["streak_day"] = (p["streak"] + 1 if day == nxt else 1), day

    def set_best(route_key, sid, ms):
        """New best for sid on a route. top2 keeps the two fastest (ms, sid) so "the best of the others" is O(1);
        times only ever go down, so a driver who drops out of the top 2 never needs to come back."""
        best[route_key][sid] = ms
        t2 = [x for x in top2.get(route_key, ()) if x[1] != sid]
        t2.append((ms, sid))
        t2.sort()
        top2[route_key] = t2[:2]
        t2 = top2[route_key]
        new_h = t2[0][1] if len(t2) == 2 and t2[0][0] < t2[1][0] else None
        old_h = holder.get(route_key)
        if new_h != old_h:              # move the "holds this record" count to the new strict leader (2+ drivers)
            for s, step in ((old_h, -1), (new_h, 1)):
                if s:
                    people[s]["records_held"] += step
                    touched.add(s)
            holder[route_key] = new_h

    def ach_value(p, a, since=""):
        return ach_metric(p, a["metric"], since)

    def ach_metric(p, m, since=""):
        if m == "streak_clean":
            return p["streak"] if p["streak_day"] >= since else 0
        f = ach_get.get(m)
        if f is None:
            f = ach_get[m] = ach_getter(m)
        return f(p)

    def ach_getter(m):
        """The reader of badge metric m. 6.1 (2026-12-20): picked once per metric (it was an if-chain on every read:
        ach_check reads each open metric of the driver after every entry of theirs, and 6.1 has 110 badges)."""
        if m == "routes":
            return lambda p: len(p["routes"])
        if m == "cars":
            return lambda p: len(p["cars"])
        if m == "classes":
            return lambda p: len({sh["cars"][cid]["class"] for cid in p["cars"] if cid in sh["cars"]})
        if m == "titles":
            return lambda p: len(p["titles"])
        if m == "plate":
            return lambda p: 1 if p["plate"] else 0
        if m == "rank":
            return lambda p: p["xp"]
        if m == "days":
            # -- progression 2.0 --
            if pg is not None:          # 2026-12-20 (6.2) P2 hook 15: the loyalty union once its dated row is on
                def days(p):
                    n = _pg("loyalty_days", p, p["sid"], cur62["t"])
                    return len(p["days"]) if n is None else _int(n)
                return days
            # -- progression 2.0 --
            return lambda p: len(p["days"])
        # -- cars --
        if m == "cars_driven":          # 2026-12-20 (6.2) CARS 3.1: cars with a paid finish or job since the start
            return lambda p: len(p["car_paid"])
        if m == "classes_driven":
            return lambda p: len({sh["cars"][cid]["class"] for cid in p["car_paid"] if cid in sh["cars"]})
        if m == "rent_days":
            return lambda p: len(p["rent_days"])
        # -- cars --
        # -- crews 2.0 --
        if m in ACH_CREW2_METRICS:      # 2026-12-20 (6.2) K50: the CrewBook's counts (0 while it is off)
            return lambda p: _int((crew2("person_facts", p["sid"]) or {}).get(m))
        # -- crews 2.0 --
        # -- challenges 2.0 --
        if m in ACH_C2_METRICS:         # 2026-12-20 (6.2) K50: the Book's counts (0 while it is off)
            return lambda p: _int((_c2("person_facts", p["sid"]) or {}).get(m))
        # -- challenges 2.0 --
        if m.startswith("medals_"):     # 6.1: routes with this medal or better (the story's stat())
            k = MEDAL_TIERS.index(m[7:]) + 1
            return lambda p: sum(1 for r in p["medals"].values() if r["tier"] >= k)
        if m == "crew":                 # 6.1: in a crew (founded or joined) right now
            return lambda p: 1 if p["crew"] else 0
        if m in ACH_RP_METRICS:
            return lambda p: rp_badges(p)[m]
        # finishes, pbs, records, records_held, race_finishes, wins, win_vs, drag_wins, bets_won,
        # 6.1: contracts, weekly, club_races, club_wins (the fold's own counters)
        return lambda p: _int(p.get(m))

    def rp_badges(p):
        """6.1 (2026-12-20): every roleplay badge metric (ACH_RP_METRICS) of the roleplay state the fold keeps
        (badges61.json "new_metrics") -> {metric: value}. Never gated by the roleplay switches, unlike rp_stat: a job
        done stays done, like its money, so switching a part off takes no badge back. Counted the same way as rp_stat
        (a capped job counts: it was driven). 2026-12-20 (6.1 r3, D8a): fines = fines RECEIVED, applied + voided by an
        EVO event: the event's exit can reach the journal after a fine inside it, and the recompute then pays that fine
        back, but the hidden Speed Demon it counted for is never taken back (round 2 counted applied fines only).
        The counts over the jobs and the map cells are kept per driver by rp_badge_add as the fold adds them (both
        only grow in a fold): this compute only, never exported. 6.1 review (2026-12-20): they were made again from
        every job / cell at each new one, quadratic in a driver's jobs and O(cells) per map entry (5 drivers with
        1,000 jobs or 1,000 map entries each: 0.16 -> 0.99 s and 0.11 -> 0.71 s per recompute)."""
        s = p.get("rp")
        if s is None:
            return dict.fromkeys(ACH_RP_METRICS, 0)
        out = {m: _int(s.get(k)) for m, k in ACH_RP_KEYS.items()}
        out["fines"] += _int(s.get("fines_voided"))     # 6.1 r3 (D8a): received = applied + voided
        out["rp_cars"] = len(s["cars"])
        counted = rp_badge_memo["counted"]      # whole % of the counted cells, like rp_stat
        out["map_pct"] = rp_badge_memo["map"].get(p["sid"], 0) * 100 // len(counted) if counted else 0
        out.update(rp_badge_memo["jobs"].get(p["sid"]) or dict.fromkeys(ACH_RP_JOBS, 0))
        return out

    def rp_badge_add(sid, cells=(), job=None):
        """6.1 review (2026-12-20): rp_badges' counts of sid, kept as the fold adds new map cells (each cell once) or
        a new job (a job never changes its kind, stars or title): = len(cells & counted) and the counts over
        s["jobs"] that rp_badges made again each time before."""
        if cells:
            counted = rp_badge_memo["counted"]
            if counted is None:         # eifel_cells.json: once per compute, at the first driven cell
                counted = rp_badge_memo["counted"] = rp_counted(c)
            rp_badge_memo["map"][sid] = rp_badge_memo["map"].get(sid, 0) + sum(1 for x in set(cells) if x in counted)
        if job is not None:
            k = rp_badge_memo["jobs"].setdefault(sid, dict.fromkeys(ACH_RP_JOBS, 0))
            k["jobs"] += 1
            kind = job.get("kind")
            if kind == "delivery":
                k["deliveries"] += 1
            elif kind == "convoy":
                k["convoys"] += 1
            elif kind == "taxi":
                k["taxi_rides"] += 1
                k["five_star"] += _int(job.get("stars")) == 5
                k["night_fares"] += str(job.get("title") or "").startswith(RP_NIGHT_FARE)

    def stat(p, m):
        """A chapter goal's value: a career total that never goes down (so "met before" = "met now")."""
        if m == "style":                # bought titles (story titles do not count) + a plate
            return sum(1 for t in p["titles"] if t in sh["titles"]) + (1 if p["plate"] else 0)
        if m.startswith("medals_"):
            k = MEDAL_TIERS.index(m[7:]) + 1
            return sum(1 for r in p["medals"].values() if r["tier"] >= k)
        if m in RP_CREW_STATS:          # section 5b: roleplay stats of the crew entry tests (0 while roleplay is off)
            return rp_stat(p, m)
        return ach_value(p, {"metric": m})

    def judge_medal(p, route_key, aid, route, ms, ts, day):
        """Medal of one run against the times valid on its day: set times of that day, else the day's automatic
        times. Pays every tier above the driver's medal on this route (gold straight away = bronze + silver + gold)."""
        times, src = set_times(mr, aid, day), "set"
        if times is None:
            times, src = medal_auto.get(route_key), "auto"
        if times is None:
            return
        tier = medal_tier(ms, times)
        have = (p["medals"].get(route_key) or {}).get("tier", 0)
        if tier <= have:
            return
        new = MEDAL_TIERS[have:tier]
        money, xp = sum(mr["pay"][t][0] for t in new), sum(mr["pay"][t][1] for t in new)
        m = p["medals"].setdefault(route_key, {"tier": 0})
        m.update(tier=tier, ms=ms, src=src, times=list(times))
        for t in new:
            m[t] = ts
        p["medal_money"] += money
        wlog(p["sid"], cur_week)["medals"] += len(new)          # weekly "medal_week": every new tier is one medal
        pay(p, ts, f"{new[-1]} medal" + (f" (+ {' + '.join(reversed(new[:-1]))})" if len(new) > 1 else ""), route, money, xp)

    def ach_check(sid, ts):
        """Award every achievement sid now meets, once, stamped with the entry's ts. Loops because a bonus's XP can
        complete a rank achievement. 2026-12-16 (chapters): the story chapters are checked in the same loop, in
        order; a chapter whose goals are all met is done at this entry and the next one is checked at once."""
        p = people.get(sid)
        if p is None or not p["name_ts"]:
            return
        more = True
        while more:
            more = False
            # 6.1 (2026-12-20, 110 badges): each open metric is read once per pass, and the badges are gone through
            # (in their order, as before) only when one of them reached the smallest target still open for it. The
            # XP of "rank" is read fresh: a badge paid in this pass adds to it. Same badges, same order, same stamps.
            need = ach_need.get(sid)
            if need is None:            # made again after every badge paid
                need = ach_need[sid] = {}
                for a in defs:
                    if a["id"] not in p["ach"] and (a["metric"] not in need or a["target"] < need[a["metric"]]):
                        need[a["metric"]] = a["target"]
            got, hit = {}, False
            for m, t in need.items():
                if m == "rank":
                    v = p["xp"]
                elif m in ACH_RP_METRICS:       # the roleplay ones all at once
                    if m not in got:
                        got.update(rp_badges(p))
                    v = got[m]
                else:
                    v = got.setdefault(m, ach_metric(p, m))
                if v >= t:
                    hit = True
                    break
            for a in defs if hit else ():
                if a["id"] in p["ach"]:
                    continue
                m = a["metric"]
                v = p["xp"] if m == "rank" else got.get(m)
                if v is None:
                    if m in ACH_RP_METRICS:
                        got.update(rp_badges(p))
                        v = got[m]
                    else:
                        v = got[m] = ach_metric(p, m)
                if v >= a["target"]:
                    p["ach"][a["id"]] = ts
                    ach_need.pop(sid, None)
                    row = pay(p, ts, "achievement: " + a["name"], "Achievement", a["money"], a["xp"], public=False)
                    if a["id"] not in ach_police:       # 6.1 r3 (D8b): a police-record badge stays out of the
                        recent.append(dict(row))        # public recent list (the own pay history keeps it)
                    award(sid, "achievement", a["id"], ts, a["name"], a["money"], a["xp"])
                    more = True
            while p["chapter_n"] < len(chdefs):
                ch = chdefs[p["chapter_n"]]
                if any(stat(p, g["metric"]) < g["target"] for g in ch["goals"]):
                    break
                p["chapters"][ch["id"]] = ts
                p["chapter_n"] += 1
                if ch["title"] and ch["title"]["id"] not in p["titles"]:
                    p["titles"].append(ch["title"]["id"])
                if vr and vr["chapter"] == ch["id"] and p["voucher"] is None:
                    p["voucher"] = {"chapter": ch["id"], "at": ts}
                row = pay(p, ts, f'story chapter {ch["n"]} done: {ch["name"]}', "Story", ch["money"], ch["xp"], public=False)
                recent.append(dict(row))
                award(sid, "story", ch["id"], ts, f'chapter {ch["n"]} {ch["name"]}', ch["money"], ch["xp"])
                more = True

    def rank_of(xp):
        cur, nxt = ranks[0], None
        for r in ranks:
            if xp >= r[0]:
                cur = r
            elif nxt is None:
                nxt = r
        return cur, nxt

    # ------------------------------------------------ weekly challenges + sponsor deals (approved by the owner 2026-12-16)
    def book(w):
        if w not in books:
            books[w] = sponsor_book(c, w)
        return books[w]

    def wsnap(w):
        """Challenges of week w from everything folded so far (= every entry before w)."""
        if w not in wdefs:
            cut = (datetime.date.fromisoformat(w)
                   - datetime.timedelta(days=_int(weekly_rules(c, w).get("recent_days"), 28))).isoformat()
            active = {"racers": sum(1 for d in last_race.values() if d >= cut),
                      "draggers": sum(1 for d in last_drag.values() if d >= cut)}
            wdefs[w] = [dict(k, done={}) for k in week_challenges(w, best, last_seen, active, c, names)]

    def wlog(sid, w):
        return wlogs.setdefault((sid, w), weekly_log())

    def wcheck(p, sid, w, ts):
        for k in wdefs.get(w) or ():
            if sid not in k["done"] and weekly_progress(k, wlog(sid, w)) >= k["count"]:
                k["done"][sid] = ts
                p["weekly"] += 1
                pay(p, ts, "weekly challenge: " + k["title"], k["route"] or "Weekly", k["money"], k["xp"])
                award(sid, "weekly", k["id"], ts, f'{week_label(w)} {k["title"]}', k["money"], k["xp"])

    def sp_cnt(sid):
        """The counts of sid's deal for this entry, or None: no deal, or the entry reached the journal after its week
        ended (board lag), so a week already settled and shown never changes."""
        d = deals.get(sid)
        return d["cnt"] if d is not None and not cur_late else None

    def sp_bonus(sid, day, evs):
        """Per-event money of sid's deal for the paid events of one entry, inside the daily sponsor cap -> (money, name)."""
        d = deals.get(sid)
        if d is None or not evs:
            return 0, ""
        b = book(d["week"])
        deal = b["deals"].get(d["id"])
        if deal is None:
            return 0, ""
        m = sum(deal["per"].get(x, 0) for x in evs)
        if b["event_cap_per_day"] > 0:
            m = max(0, min(m, b["event_cap_per_day"] - sp_day.get((sid, day), 0)))
        if m:
            sp_day[(sid, day)] = sp_day.get((sid, day), 0) + m
            d["earned"] += m
            people[sid]["sponsor_money"] += m
            award(sid, "sponsor bonus", f'{d["id"]}|{day}', day, f'{deal["name"]} bonuses on {day}', m, 0)   # summed per day
        return m, deal["name"]

    def end_deal(sid, how, ts, until=""):
        d = deals.pop(sid)
        past = sp_past.setdefault(sid, [])
        past.append({"id": d["id"], "name": d["name"], "from": d["since"], "to": ts, "end": how,
                     "weeks_paid": d["paid_weeks"], "earned": d["earned"]})
        del past[:-KEEP_SPONSOR_PAST]
        if until:
            sp_cool[(sid, d["id"])] = until

    def settle_one(sid, d):
        """Close the deal's current week at its Sunday 23:59:59: the weekly bonus, a miss, or the end of the deal."""
        b, p, stamp = book(d["week"]), people[sid], week_stamp(d["week"])
        deal = _deal_terms(b["deals"].get(d["id"]), d)
        if deal is None:
            end_deal(sid, "withdrawn", stamp)
            pay(p, stamp, f'your deal with {d["name"]} ended: that sponsor is no longer in the career', "Sponsor", 0, 0, public=False)
            return
        sp_fill(sid, d, _epoch(stamp))
        st = sponsor_status(c, deal, d["cnt"], p["cars"])
        if all(x["ok"] for x in st):
            pct = min(b["loyalty_max_pct"], b["loyalty_step_pct"] * d["paid_weeks"])
            money = deal["weekly"]["money"] * (100 + pct) // 100
            d["paid_weeks"] += 1
            d["misses"] = 0
            d["earned"] += money
            p["sponsor_money"] += money
            pay(p, stamp, f'{deal["name"]} weekly bonus' + (f" (+{pct}% loyalty)" if pct else ""), "Sponsor", money,
                deal["weekly"]["xp"])
            award(sid, "sponsor", f'{d["id"]}|{d["week"]}', stamp, f'{deal["name"]} weekly bonus {week_label(d["week"])}',
                  money, deal["weekly"]["xp"])
        elif d["week"] == d["signed_week"]:
            pay(p, stamp, f'{deal["name"]}: terms not met in your first week, no bonus (a first week never counts as a miss)',
                "Sponsor", 0, 0, public=False)
        else:
            d["misses"] += 1
            miss, n = ", ".join(_status_short(c, x, _epoch(stamp)) for x in st if not x["ok"]), d["misses"]
            if 0 < b["miss_weeks_to_drop"] <= n:
                until = (datetime.date.fromisoformat(week_add(d["week"])) + datetime.timedelta(days=b["resign_days"])).isoformat()
                end_deal(sid, "dropped", stamp, until)
                pay(p, stamp, f'{deal["name"]} ended your deal: terms missed {n} weeks in a row ({miss})', "Sponsor", 0, 0, public=False)
            else:
                pay(p, stamp, f'{deal["name"]}: terms missed this week ({miss}), no bonus', "Sponsor", 0, 0, public=False)
        if defs or chdefs:
            ach_check(sid, stamp)

    def sp_fill(sid, d, until_t):
        """issue 3: the P2 terms of the deal's week so far (P2 4.2: events in [later of week start and signing, until_t])."""
        need = [k for k in SPONSOR_P2_TERMS if k in (d.get("terms") or {})]
        if not need:
            return
        a = max(_epoch(d["week"] + " 00:00:00"), _epoch(d["since"]))
        for k in need:
            d["cnt"][k] = _int(_pg("week_count", sid, k, a, until_t))

    sp_befores, sp_gf = _sponsor_befores(c), {}

    def gf_snap(ts):
        """P2 R19: at the first fold step at or after each "before", who met the old rank/chapter/badge then."""
        while sp_befores and sp_befores[0] <= ts:
            sp_gf[sp_befores.pop(0)] = {sid: (p["xp"], _int(p.get("chapter_n")), set(p["ach"])) for sid, p in people.items()}

    def settle_to(w):
        """Settle every deal week before w (also weeks without any entry: a silent week is a miss)."""
        for sid in sorted(deals):
            while sid in deals and deals[sid]["week"] < w:
                settle_one(sid, deals[sid])
                if sid in deals:
                    deals[sid].update(week=week_add(deals[sid]["week"]), cnt=sponsor_counts())

    def club_race(e, pos, start, seen_t, route, day):
        """Club races: per fee level, the open entries of drivers in this race that were made BEFORE it started and
        whose refund had not been shown when it reached the journal ("seen"). 2+ of them decide; with fewer, every
        entry stays open for the next race. Drivers in the race without an entry are ignored. Pure."""
        groups = {}
        for x in open_club.values():
            if x["sid"] in pos and x["entered"] < start and seen_t - x["entered_t"] <= x["window_s"]:
                groups.setdefault(x["level"], []).append(x)
            elif x["sid"] in pos and x["entered"] < e["ts"][:19] and seen_t - x["entered_t"] <= x["window_s"]:
                x["missed"] = {"at": e["ts"][:19], "start": start, "route": route}   # EVO-02: lobby open before the entry
        if not groups:
            return
        cr = club_rules(c, day)
        fb = cr.get("finish_bonus") if isinstance(cr.get("finish_bonus"), dict) else {}
        need = max(2, _int(cr.get("min_starters"), 2))
        for level in sorted(groups):
            field = sorted(groups[level], key=lambda x: (pos[x["sid"]]["status"] != "finished", pos[x["sid"]]["pos"], x["entered"]))
            n = len(field)
            if n < need:
                continue
            fins = sum(1 for x in field if pos[x["sid"]]["status"] == "finished")
            pot = sum(x["fee"] for x in field)
            house = 0
            if fins and fins >= max(2, _int(cr.get("house_min_finishers"), 3)):
                house = max(0, min(_int(cr.get("house_max")), pot * max(0, _int(cr.get("house_pct"))) // 100))
            pays = club_payouts(pot + house, club_split(cr, n), fins) if fins else []
            bonus_ok = fins >= max(2, _int(fb.get("min_finishers"), 3))
            name, places = field[0]["name"], []
            for k, x in enumerate(field, 1):                # finishers first, so place k of a finisher = pays[k - 1]
                del open_club[x["id"]]
                q, p = pos[x["sid"]], people[x["sid"]]
                fin = q["status"] == "finished"
                money = pays[k - 1] if fin else 0
                x.update(state="done", ended=e["ts"], race=route, pos=k, of=n, payout=money, pot=pot + house,
                         result="refunded" if not fins else "won" if k == 1 else "paid" if money else "lost" if fin else "dnf")
                p["club_races"] += 1
                if not fins:
                    pay(p, e["ts"], f"nobody you entered against finished the {name} club race: entry fee back", route,
                        x["fee"], 0, public=False)
                    award(x["sid"], "club", f'{x["id"]}|back', e["ts"], f"{name} club race: fee back", x["fee"], 0)
                elif k == 1:
                    p["club_wins"] += 1
                    pay(p, e["ts"], f"won the {name} club race ({_money(c, pot + house)} pot, {n} entered)", route, money, 0)
                elif money:
                    pay(p, e["ts"], f"P{k} of {n} in the {name} club race", route, money, 0)
                else:
                    pay(p, e["ts"], (f"P{k} of {n}" if fin else "did not finish") + f" in the {name} club race: entry fee lost",
                        route, 0, 0, public=False)
                if fins and money:
                    award(x["sid"], "club", f'{x["id"]}|pay', e["ts"], f"{name} club race P{k} of {n}", money, 0)
                if fin and bonus_ok:
                    nb = paid_club_bonus.get((x["sid"], day), 0)
                    if nb < _int(fb.get("paid_per_day"), 3):
                        paid_club_bonus[(x["sid"], day)] = nb + 1
                        x["bonus"] = _int(fb.get("money"))
                        pay(p, e["ts"], f"club race finish bonus ({fins} entered drivers finished)", route,
                            _int(fb.get("money")), _int(fb.get("xp")))
                        # -- progression 2.0 --
                        if pg is not None:      # P2 hook 8: the finish bonus is driving pay
                            _pg("note", p, "club", _t_of(e), day, _int(fb.get("money")), _int(fb.get("xp")),
                                {"t0": _epoch(start) if start else None, "what": "club race finish bonus",
                                 "route": route})
                        # -- progression 2.0 --
                        award(x["sid"], "club", f'{x["id"]}|bonus', e["ts"], f"{name} club race finish bonus",
                              _int(fb.get("money")), _int(fb.get("xp")))
                places.append({"sid": x["sid"], "pos": k, "status": q["status"], "money": money})
            club_results.append({"at": e["ts"], "route": route, "level": level, "name": name, "fee": field[0]["fee"],
                                 "pot": pot, "house": house, "places": places})
            if len(club_results) > KEEP_CLUB_RESULTS:
                del club_results[:-(KEEP_CLUB_RESULTS // 2)]

    def back_race(e, players, pos, start, seen_t, route, counted):
        """Backs (the owner 2026-12-17, pool): the open backs on drivers of this race placed BEFORE it started, whose refund
        had not been shown when it reached the journal ("seen"), are one pool. A backer who raced in it: stake back.
        The backers of the winner share the pool by stake; nobody / everybody on the winner or a race that did not
        count (race_min_finishers): every stake back. Pure."""
        field = []
        for b in list(open_backs.values()):
            if b["to"] not in pos:
                continue
            fresh = seen_t - b["placed_t"] <= b["window_s"]
            if b["placed"] < start and fresh:
                field.append(b)
            elif b["placed"] < e["ts"][:19] and fresh:
                b["missed"] = {"at": e["ts"][:19], "start": start, "route": route}   # lobby open before the back
        if not field:
            return
        w = next((q for q in players if q["status"] == "finished"), None) if counted else None
        wsid = w.get("sid") if w else None
        wname = (people[wsid]["driver"] if wsid else str(w.get("driver") or "")) if w else ""
        live = [b for b in field if b["sid"] not in pos]
        pool = sum(b["stake"] for b in live)
        on_w = [b for b in live if wsid and b["to"] == wsid]
        w_sids = {b["sid"] for b in on_w}
        # money to win = losing stakes of OTHER drivers: one driver backing both racers only gets their own money back
        others = sum(b["stake"] for b in live if b["to"] != wsid and b["sid"] not in w_sids)
        contest = bool(on_w) and others > 0
        share = dict(zip((b["id"] for b in on_w), pool_shares(pool, [b["stake"] for b in on_w]))) if contest else {}
        why = ("the race did not count" if not counted else "nobody backed the winner" if not on_w
               else "everybody backed the winner" if len(on_w) == len(live) else "nobody else backed against the winner")
        for b in field:
            del open_backs[b["id"]]
            p, tname = people[b["sid"]], people[b["to"]]["driver"]
            b.update(state="done", ended=e["ts"], race=route, winner=wname, pool=pool, missed=None)
            if b["sid"] in pos:
                b.update(result="refunded", why="you raced in it", pool=0)
                pay(p, e["ts"], f"you raced against {tname} yourself: back stake returned", route, b["stake"], 0,
                    public=False)
                award(b["sid"], "back", f'{b["id"]}|back', e["ts"], f"backed {tname}: stake back", b["stake"], 0)
            elif not contest:
                b.update(result="refunded", why=why)
                pay(p, e["ts"], f"backed {tname}: {why}, stake returned", route, b["stake"], 0, public=False)
                award(b["sid"], "back", f'{b["id"]}|back', e["ts"], f"backed {tname}: stake back", b["stake"], 0)
            elif b["id"] in share:
                b.update(result="won", payout=share[b["id"]])
                p["bets_won"] += 1
                pay(p, e["ts"], f'won {_money(c, share[b["id"]])} backing {tname} ({_money(c, pool)} pool)', route,
                    share[b["id"]], 0)
                award(b["sid"], "back", f'{b["id"]}|won', e["ts"], f"backed {tname}: won", share[b["id"]], 0)
            else:
                b.update(result="lost")
                pay(p, e["ts"], f'lost {_money(c, b["stake"])} backing {tname} ({wname} won)', route, 0, 0, public=False)
        back_results.append({"at": e["ts"], "route": route, "winner": wname, "pool": pool, "backers": len(live),
                             "winners": len(share), "paid": contest, "why": "" if contest else why})
        if len(back_results) > KEEP_BACK_RESULTS:
            del back_results[:-(KEEP_BACK_RESULTS // 2)]

    # ------------------------------------------------ crews (the owner 2026-12-17)
    def crew_bench(cr, route_key):
        """The slowest member's best on a route (None: no member has a time there)."""
        board = best.get(route_key) or {}
        times = [board[s] for s in cr["members"] if s in board]
        return max(times) if times else None

    def crew_req_check(cr, req, sid):
        """-> (met, the driver's value, what is needed). A time requirement: the driver's best must be faster than
        the slowest member's best, or any time when no member has one yet."""
        if req["type"] == "time":
            mine, need = (best.get(req["route"]) or {}).get(sid), crew_bench(cr, req["route"])
            return mine is not None and (need is None or mine < need), mine, need
        have = stat(people[sid], req["metric"]) if sid in people else 0
        return have >= req["n"], have, req["n"]

    crew_codes = {}                     # -- engine500 -- requirement code -> parsed (the tick asks for each pending
    #                                     application at every entry); the first miss (hit) decides

    def crew_passes(cr, sid):
        reqs = []
        for code in cr["reqs"]:
            if code not in crew_codes:
                crew_codes[code] = crew_req_parse(code)
            if crew_codes[code]:
                reqs.append(crew_codes[code])
        if not reqs:
            return True
        want = cr["gate"] != "all"
        for r in reqs:
            if r["type"] == "time" and (best.get(r["route"]) or {}).get(sid) is None:
                ok = False              # no time there yet: no need for the crew's slowest
            else:
                ok = crew_req_check(cr, r, sid)[0]
            if ok is want or ok == want:
                return want
        return not want

    def crew_add(cr, sid, ts, how=""):
        p = people[sid]
        cr["members"][sid] = ts[:19]
        cr["invites"].pop(sid, None)
        cr["kicked"].discard(sid)
        p["crew"] = cr["id"]
        a = crew_apps.get(sid)
        if a and a["state"] == "pending":
            a.update(state="joined" if a["crew"] == cr["id"] else "withdrawn", ended=ts[:19])
        crew_pending.discard(sid)
        pay(p, ts, f'joined the crew {cr["name"]}{how}', CREW_ROUTE, 0, 0, public=False)
        # -- crews 2.0 --
        crew2("on_join", cr, sid, ts, how)          # 2026-12-20 (6.2) crews2 F2 hook 4
        # -- crews 2.0 --

    def crew_drop(cr, sid, ts, what):
        # -- crews 2.0 --
        crew2("on_leave", cr, sid, ts, what)        # 2026-12-20 (6.2) crews2 F2 hook 5: for every member who leaves
        # -- crews 2.0 --
        cr["members"].pop(sid, None)
        people[sid]["crew"] = ""
        pay(people[sid], ts, what, CREW_ROUTE, 0, 0, public=False)
        if cr["owner"] != sid:
            return
        if cr["members"]:               # the member who joined first leads now
            # -- crews 2.0 --
            nxt = crew2("successor", cr, sid, _epoch(ts))     # None = the 1.0 rule (roles off or no book)
            if nxt is not None and nxt in cr["members"]:
                cr["owner"] = nxt
                pay(people[nxt], ts, f'you are the Founder of {cr["name"]} now', CREW_ROUTE, 0, 0, public=False)
                return
            # -- crews 2.0 --
            cr["owner"] = next(iter(cr["members"]))
            pay(people[cr["owner"]], ts, f'you lead the crew {cr["name"]} now', CREW_ROUTE, 0, 0, public=False)
            return
        cr["closed"] = ts[:19]          # the last member left: the crew is gone and its name is free again
        cr["invites"].clear()
        for s2 in list(crew_pending):
            if crew_apps[s2]["crew"] == cr["id"]:
                crew_apps[s2].update(state="closed", ended=ts[:19])
                crew_pending.discard(s2)

    def crew_tick(ts, t_now):
        """Open applications after every entry: run out after apply_days, closed with the crew (or when it goes to
        invite only), else the driver joins as soon as they pass and there is room. Oldest application first."""
        for sid in sorted(crew_pending, key=lambda s2: (crew_apps[s2]["at"], s2)):
            a = crew_apps[sid]
            cr = crews.get(a["crew"])
            if t_now - a["t"] > cs["apply_s"]:
                a.update(state="expired", ended=now_ts(a["t"] + cs["apply_s"]))
                crew_pending.discard(sid)
                pay(people[sid], a["ended"], f'application to the crew {cr["name"] if cr else "?"} ran out', CREW_ROUTE,
                    0, 0, public=False)
            elif not cr or cr["closed"] or cr["mode"] == "invite" or sid in cr["kicked"] or people[sid]["crew"]:
                a.update(state="closed", ended=ts[:19])
                crew_pending.discard(sid)
            elif len(cr["members"]) < cs["max_members"] and crew_passes(cr, sid) \
                    and not crew2("join_needs_review", cr, sid):      # 2026-12-20 (6.2) crews2 hook 7: waits for
                crew_add(cr, sid, ts, " (passed the entry test)")    # crew_review while review is (or was) on

    # -- crews 2.0 --
    def _crew_can(cr, sid, perm, to=None):
        """2026-12-20 (6.2) crews2 F2 hook 6: a crew right while the book is alive (access, invite, kick + lower rank),
        else the 1.0 owner check."""
        if cbook is None or cbook.failed:
            return cr["owner"] == sid
        v = crew2("can", cr, sid, perm, to)
        return cr["owner"] == sid if v is None else bool(v)
    # -- crews 2.0 --

    def crew_fold(e, p, t):
        # -- crews 2.0 --
        if t in CREW2_KINDS:                        # 2026-12-20 (6.2) crews2 F2 hook 6: the new kinds are the book's
            crew2("fold", e, p, t)
            return
        # -- crews 2.0 --
        sid, ts, cid = e["sid"], e["ts"], e["crew"]
        cr = crews.get(cid)
        if t == "crew_create":
            if cr or p["crew"] or any(not x["closed"] and _collapse(x["name"]) == _collapse(e["name"]) for x in crews.values()):
                return
            # -- crews 2.0 --
            if crew2("name_free", str(e["name"])[:24], str(e.get("tag") or "")[:4], sid, _t_of(e)):
                return                              # held, blocked or too close to a live crew's name (A1)
            # -- crews 2.0 --
            fee = max(0, _int(e.get("fee")))
            cr = crews[cid] = {"id": cid, "name": str(e["name"])[:24], "tag": str(e.get("tag") or "")[:4], "owner": sid,
                               "founded": ts[:19], "mode": "open", "gate": "all", "reqs": [], "members": {},
                               "invites": {}, "kicked": set(), "closed": None}
            a = crew_apps.get(sid)
            if a and a["state"] == "pending":
                a.update(state="withdrawn", ended=ts[:19])
                crew_pending.discard(sid)
            cr["members"][sid] = ts[:19]
            p["crew"] = cid
            pay(p, ts, f'founded the crew {cr["name"]}', CREW_ROUTE, -fee, 0, public=False)
            recent.append({"at": ts, "driver": p["driver"], "what": f'founded the crew {cr["name"]}', "route": CREW_ROUTE,
                           "money": 0, "xp": 0})
            # -- crews 2.0 --
            crew2("on_create", cr, sid, ts)
            # -- crews 2.0 --
            return
        if not cr or cr["closed"]:
            return
        if t == "crew_rules":
            if not _crew_can(cr, sid, "access"):    # 2026-12-20 (6.2) crews2: the access right (1.0: the owner)
                return
            reqs = []
            for r in e["reqs"]:
                q = crew_req_parse(r)
                if q and q["code"] not in reqs and len(reqs) < cs["max_requirements"]:
                    reqs.append(q["code"])
            cr.update(mode=e["mode"] if e["mode"] in CREW_MODES else cr["mode"],
                      gate=e["gate"] if e["gate"] in CREW_GATES else cr["gate"], reqs=reqs)
            # -- crews 2.0 --
            crew2("fold_rules_extra", e, cr)        # the review flag (an absent key keeps it)
            # -- crews 2.0 --
            pay(p, ts, f'changed the rules of the crew {cr["name"]}', CREW_ROUTE, 0, 0, public=False)
        elif t == "crew_join":
            if p["crew"]:
                return
            inv = cr["invites"].get(sid)
            invited = inv is not None and _t_of(e) - inv["t"] <= cs["invite_s"]
            room = len(cr["members"]) < cs["max_members"]
            if sid in cr["kicked"] and not invited:
                return
            # -- crews 2.0 --
            review = bool(crew2("join_needs_review", cr, sid))    # review on: who could join applies instead (A6)
            # -- crews 2.0 --
            if invited or (cr["mode"] == "open" and not review):
                if room:
                    crew_add(cr, sid, ts, " (invited)" if invited else "")
                return
            if cr["mode"] != "test" and not (review and cr["mode"] == "open"):
                return
            if room and crew_passes(cr, sid) and not review:
                crew_add(cr, sid, ts, " (passed the entry test)")
                return
            old = crew_apps.get(sid)
            if old and old["state"] == "pending":
                if old["crew"] == cid:
                    return
                old.update(state="withdrawn", ended=ts[:19])
            crew_apps[sid] = {"crew": cid, "at": ts[:19], "t": _t_of(e), "state": "pending", "ended": None}
            crew_pending.add(sid)
            pay(p, ts, f'applied to the crew {cr["name"]}', CREW_ROUTE, 0, 0, public=False)
        elif t == "crew_withdraw":
            a = crew_apps.get(sid)
            if a and a["state"] == "pending" and a["crew"] == cid:
                a.update(state="withdrawn", ended=ts[:19])
                crew_pending.discard(sid)
                pay(p, ts, f'withdrew the application to the crew {cr["name"]}', CREW_ROUTE, 0, 0, public=False)
        elif t == "crew_invite":
            to = e["to"]
            t_now = _t_of(e)
            live = sum(1 for i in cr["invites"].values() if t_now - i["t"] <= cs["invite_s"])
            if not _crew_can(cr, sid, "invite") or to == sid or to in cr["members"] or to not in people \
                    or live >= cs["max_members"]:           # 2026-12-20 (6.2) crews2: the invite right
                return
            cr["invites"][to] = {"from": sid, "at": ts[:19], "t": t_now}
            pay(p, ts, f'invited {people[to]["driver"]} to the crew {cr["name"]}', CREW_ROUTE, 0, 0, public=False)
            pay(people[to], ts, f'{p["driver"]} invited you to the crew {cr["name"]}', CREW_ROUTE, 0, 0, public=False)
        elif t == "crew_leave":
            if p["crew"] == cid:
                crew_drop(cr, sid, ts, f'left the crew {cr["name"]}')
        elif t == "crew_kick":
            to = e["to"]
            if not _crew_can(cr, sid, "kick", to) or to == sid or to not in cr["members"]:
                return                              # 2026-12-20 (6.2) crews2: the kick right, a lower rank only
            cr["kicked"].add(to)
            crew_drop(cr, to, ts, f'{p["driver"]} removed you from the crew {cr["name"]}')
            pay(p, ts, f'removed {people[to]["driver"]} from the crew {cr["name"]}', CREW_ROUTE, 0, 0, public=False)

    # -- first day --
    def first_day(p, step, ts):
        """One step of a new driver's first day (evo_firstday): the reward once, when all three are done."""
        money = fday.note(p["sid"], step, ts) if fday is not None else 0
        if money > 0:
            pay(p, ts, "first day done: taxi, delivery and fuel", "First day", money, 0, public=False)
            award(p["sid"], "first day", "first_day", ts, "first day done", money, 0)
    # -- first day --

    # ── EVO Roleplay 6.0 (2026-12-20): the fold of the rp_* ledger kinds. check_action decided every amount and stored
    # it in the entry; the fold applies it and enforces the limits again (no double pay, daily caps, bust limits).
    def rp_rules(day):
        """evo_rp's merged roleplay rules of one day (cached for this compute), None without evo_rp next to this file:
        the money in the entries still counts, licence points and limits wait for it."""
        rr = rp_fold_state["rules"]
        if day not in rr:
            R = _rp_mod()
            rr[day] = R.rules(c, day) if R is not None else None
        return rr[day]

    asked = ({}, {})                    # -- engine500 -- what the fold looked up ahead of time: sid -> [moment], for
    #                                     the events around a fine and for the car at a pay (see _ckpt_run)

    def event_hit(sid, at):
        asked[0].setdefault(sid, []).append(at)
        return rp_fold_state["events"].hit(sid, at)

    rp_star_memo = {}                   # -- engine500 -- sid -> (jobs seen, the last 20 star ratings)

    def rp_stat(p, m):
        """A roleplay stat for crew tests (section 5b): jobs, deliveries, taxi_rides, convoys, taxi_stars (average stars
        x10 of the last 20 rated rides), map_pct (whole %), clean_licence (points now), busts. 0 while roleplay is off."""
        blk = c.get("roleplay")
        if not isinstance(blk, dict) or not (blk.get("enabled") or blk.get("changes")):
            return 0                    # never imports evo_rp while the switch is off
        day = today if rp_fold_state.get("end") else (cur_day or today)
        R, r = _rp_mod(), rp_rules(day)
        if R is None or r is None or not R.is_on(r):
            return 0
        s = p.get("rp")
        if m == "clean_licence":
            return _int(_rp_lic(R, r, s, day)["points"]) if R.is_on(r, "licence") else 0
        if s is None:
            return 0
        if m == "jobs":
            return len(s["jobs"])
        if m in ("deliveries", "taxi_rides", "convoys"):
            # -- engine500 -- the badge counts, kept job by job (rp_badge_add), instead of every job each time
            return (rp_badge_memo["jobs"].get(p["sid"]) or {}).get(m, 0)
        if m == "taxi_stars":
            memo = rp_star_memo.get(p["sid"])       # -- engine500 -- made again only after another job
            if memo is None or memo[0] != len(s["jobs"]):
                st = [j["stars"] for j in s["jobs"].values() if j["kind"] == "taxi" and j.get("stars")][-20:]
                memo = rp_star_memo[p["sid"]] = (len(s["jobs"]), st)
            st = memo[1]
            return int(round(sum(st) * 10.0 / len(st))) if st else 0
        if m == "map_pct":
            counted = rp_counted(c)
            return rp_badge_memo["map"].get(p["sid"], 0) * 100 // len(counted) if counted else 0    # -- engine500 --
        if m == "busts":
            return s["busts_n"]
        return 0

    def rp_charge(p, s, ts, what, route, amount):
        """A fine: take what the wallet holds, the rest becomes debt (paid from the next money in, see pay)."""
        take = max(0, min(max(0, p["money"]), amount))
        rest = amount - take
        s["debt"] += rest
        pay(p, ts, what + (f" ({_money(c, rest)} added to your debt)" if rest else ""), route, -take, 0, public=False)
        return rest

    def rp_licence(s, day, kind, points):
        R = _rp_mod()
        if R is None:
            return
        if s["lic"] is None:
            s["lic"] = R.Licence(rp_rules(day))
        if kind == "course":
            s["lic"].course_passed(day)
        else:
            s["lic"].fine(points, day)

    def rp_earn(s, day, n, money, km=0.0):
        s["earned"] += money
        w = s["week"].setdefault(week_of(day), [0, 0, 0.0])
        w[0] += n
        w[1] += money
        w[2] = round(w[2] + km, 1)

    # -- missions --
    def ms_dirty(s, t):
        """A fine or a police stop at t: the clean record goes down."""
        r = ms_at(local_day(t))
        if r is not None:
            _msm.clean_fine(s.setdefault("clean", _msm.clean_state()), r, t)

    def ms_first_flash(e, p, s, ts):
        """missions.first_flash: the first camera flash of a day (at its hit time) is a warning: the same fine_log row
        and counters as police2's warning."""
        t_hit = _rp_hit_epoch(e)
        d = local_day(t_hit)
        if not (ms_at(d) or {}).get("first_flash") or not _msm.flash_take(s.setdefault("flash_days", []), d):
            return False
        s["fines_warned"] = s.get("fines_warned", 0) + 1
        s["fine_log"].append({"at": ts, "cam": e["cam_id"], "kind": str(e.get("kind") or "fixed"), "speed": e.get("speed"),
                              "limit": _int(e.get("limit")), "money": 0, "points": 0, "debt": 0, "voided": "warning",
                              "would": {"money": _int(e.get("money")), "points": max(0, _int(e.get("points"))),
                                        "wanted": max(0, _int(e.get("wanted")))}})
        del s["fine_log"][:-RP_KEEP_LOG]
        rp_void_of[e["sig"]] = "warning"
        return True
    # -- missions --

    # -- police2 --
    def rp_waive62(e, p, s, ts):
        """K46 (2) and (3), after the 6.1 event void: the session's warning (rule W, warn_take updates the driver's
        warn state in place), else the plate void (a fake plate on the flashed car at the hit). True = waived: a
        fine_log row with `would`, counted in fines_warned / fines_plated (never fines_voided, D8a); no history row
        (K51), no money, no points, no star."""
        t_hit = _rp_hit_epoch(e)
        r2 = _po("at", po, t_hit)
        if r2 is None:
            return False
        why = None
        if e.get("wc") and not (ms_at(local_day(t_hit)) or {}).get("first_flash"):      # -- missions -- one a day then
            w = s.get("warn")
            if w is None:
                w = s["warn"] = {"days": {}, "sess": [], "last": []}
            if _po("warn_take", w, e.get("join_t"), t_hit, local_day(t_hit), r2):
                why = "warning"
        if why is None and e.get("plate_car") and _po("plate_void", p, e["plate_car"], t_hit):
            why = "plate"
        if why is None:
            return False
        key = "fines_warned" if why == "warning" else "fines_plated"
        s[key] = s.get(key, 0) + 1
        s["fine_log"].append({"at": ts, "cam": e["cam_id"], "kind": str(e.get("kind") or "fixed"), "speed": e.get("speed"),
                              "limit": _int(e.get("limit")), "money": 0, "points": 0, "debt": 0, "voided": why,
                              "would": {"money": _int(e.get("money")), "points": max(0, _int(e.get("points"))),
                                        "wanted": max(0, _int(e.get("wanted")))}})
        del s["fine_log"][:-RP_KEEP_LOG]
        rp_void_of[e["sig"]] = why
        return True

    def rp_plate_fold(e, p, s, ts, tt, day):
        """K53: a catch pays and counts like rp_bust (the target's car to the impound, the fine, points, the star
        reset; the officer's share, XP and P2 note), all private (K51). A clean check counts only in plate_days,
        plate_pairs, plate_seen and plate_log. The check-time counters are checked again here."""
        target = e["target"]
        if target == e["sid"] or po is None:
            return
        q = people.get(target) or person(target, ts="")
        qs = _rp_of(q, make=True)
        r2 = _po("at", po, tt) or {}
        lim = r2.get("plate") if isinstance(r2.get("plate"), dict) else {}
        pair = f"{day}|{target}"
        pd, pp = s.setdefault("plate_days", {}), s.setdefault("plate_pairs", {})
        tsn = qs.setdefault("plate_seen", {})
        if (pd.get(day, 0) >= _int(lim.get("checks_per_day"), 10) or pp.get(pair, 0) >= _int(lim.get("same_target_per_day"), 1)
                or tsn.get(day, 0) >= _int(lim.get("checked_per_day"), 3)):
            return                              # over a daily limit by now (an older check came in first)
        pd[day], pp[pair], tsn[day] = pd.get(day, 0) + 1, pp.get(pair, 0) + 1, tsn.get(day, 0) + 1
        for k in [k for k in pd if k < day][:-7]:
            del pd[k]
        for k in [k for k in tsn if k < day][:-7]:      # review leftovers 21/12: the same 7 older days
            del tsn[k]
        old = sorted({k[:10] for k in pp if k[:10] < day})[:-7]
        for k in [k for k in pp if k[:10] in old]:
            del pp[k]
        caught = e["caught"] is True and q["fake"] is not None and q["fake"]["car"] == e["car"] \
            and e["car"] in q["cars"]
        name = str((sh["cars"].get(e["car"]) or {}).get("name") or e.get("name") or e["car"])[:48]   # the dealer name
        for who, row in ((s, {"at": ts[:19], "role": "officer", "driver": q["driver"], "car": name, "caught": caught}),
                         (qs, {"at": ts[:19], "role": "target", "driver": p["driver"], "car": name, "caught": caught})):
            who.setdefault("plate_log", []).append(row)
            del who["plate_log"][:-RP_KEEP_LOG]
        if not caught:
            return
        fine, pts, fee = max(0, _int(e.get("fine"))), max(0, _int(e.get("points"))), max(0, _int(e.get("fee")))
        q["impounded"][e["car"]] = {"paid": _int(q["cars"].pop(e["car"], 0)), "at": ts[:19], "fee": fee, "name": name}
        q["fake"] = None
        for sp in q["fake_spans"]:
            if sp[2] is None:
                sp[2] = tt
        qs["busted_n"] += 1
        qs["busted_money"] += fine
        qs["busted"].append(tt)
        ms_dirty(qs, tt)                        # -- missions --
        del qs["busted"][:-RP_KEEP_LOG]
        rest = rp_charge(q, qs, ts, f"plate check: fake plate on the {name}, fine {_money(c, fine)}"
                         + (f", {pts} licence point{'' if pts == 1 else 's'}" if pts else "") + ", car impounded",
                         "Police", fine)
        if pts:
            rp_licence(qs, day, "bust", pts)
        rp_fold_state["fined"].add(target)
        share = rp_bust_share(_int(e.get("officer_pay")), fine, fine - rest)
        s["busts_n"] += 1
        s["bust_money"] += share
        s["bust_log"].append({"at": ts, "driver": q["driver"], "stars": max(1, _int(lim.get("fine_stars"), 3)), "pay": share})
        del s["bust_log"][:-RP_KEEP_LOG]
        bxp = 0 if pg is None else _int(_pg("xp_for", "bust", day))
        if share or bxp:                        # K51: no 0/0 row (a target who could pay nothing pays the officer 0)
            pay(p, ts, f'plate check: {q["driver"]}\'s plate was fake, car impounded', "Police", share, bxp,
                public=False)
        if pg is not None:
            _pg("note", p, "bust", tt, day, share, bxp, {"t0": tt, "what": "plate check", "route": "Police"})
    # -- police2 --

    # -- police stops --
    def rp_stop_fold(e, p, s, ts, tt, day):
        """2026-12-21 (evo_stops): the amounts are the entry's; the counters and logs are the module's."""
        act, target = e["act"], e.get("target")
        if stm is None or target == e["sid"]:
            return
        q = qs = None
        if act != "turnin":
            q = people.get(target) or person(target, ts="")
            qs = _rp_of(q, make=True)
        if act in ("fled", "fine") and event_hit(target, _rp_hit_epoch(e)):
            if act == "fled":
                return                          # the driver was in an EVO event: the roads are closed, like a camera fine
            e = dict(e, act="letgo", fine=0, points=0)
            act = "letgo"
        fine, pts, stars = _int(e.get("fine")), _int(e.get("points")), _int(e.get("stars"))
        stm.fold(e, s, qs, (p["driver"], q["driver"] if q else ""), day, tt)
        if act == "fled":
            if stars:
                qs["fines"].append({"t": tt, "wanted": stars, "cam": "stop"})
                del qs["fines"][:-RP_KEEP_FINES]
                rp_fold_state["fined"].add(target)
            pay(q, ts, f'drove off from a police stop by {p["driver"]}', "Police", 0, 0, public=False)
        elif act == "turnin":                   # the stars start again, like after a bust (but it is no bust)
            s["busted"].append(tt)
            del s["busted"][:-RP_KEEP_LOG]
            rp_fold_state["fined"].add(e["sid"])
            rp_charge(p, s, ts, f"turned yourself in: fine {_money(c, fine)}"
                      + (f", {_pl(pts, 'licence point')}" if pts else ""), "Police", fine)
            if pts:
                rp_licence(s, day, "bust", pts)
        elif act != "rate":
            if act == "fine":
                rp_charge(q, qs, ts, f'police stop by {p["driver"]}: fine {_money(c, fine)}'
                          + (f", {_pl(pts, 'licence point')}" if pts else ""), "Police", fine)
                if pts:
                    rp_licence(qs, day, "fine", pts)
            if _int(e.get("pay")):              # the same small amount for a warning, a fine and letting go
                pay(p, ts, f'police stop: {q["driver"]}', "Police", e["pay"], 0, public=False)
    # -- police stops --

    def rp_fold(e, t, day):
        p = person(e["sid"], ts=e["ts"])
        s = _rp_of(p, make=True)
        ts, tt = e["ts"], _t_of(e)
        r = rp_rules(day)
        if t == "rp_cells":
            new = [x for x in e["cells"] if x not in s["cells"]]
            s["cells"].update(new)
            s["cell_days"][day] = s["cell_days"].get(day, 0) + len(new)
            rp_badge_add(p["sid"], cells=new)   # 6.1 review: the map badges' count, cell by cell
            for tier in e.get("tiers") or []:
                key = _rp_tier_key(tier.get("pct")) if isinstance(tier, dict) else ""
                if not key or key in s["tiers"]:
                    continue
                money, title = max(0, _int(tier.get("pay"))), str(tier.get("title") or "")[:40]
                s["tiers"][key] = {"at": ts, "pct": tier.get("pct"), "title": title, "pay": money}
                pay(p, ts, f'map driven: {tier.get("pct")}% of the Eifel roads' + (f", title {title}" if title else ""),
                    "Map", money, 0)
            # -- challenges 2.0 --
            if new and c2book is not None:
                _c2("on_cells", e, p, len(new))
            # -- challenges 2.0 --
        elif t == "rp_cars":
            for x in e["cars"]:
                if x and x not in s["cars"] and len(s["cars"]) < RP_KEEP_CARS:
                    s["cars"].append(x[:48])
        elif t == "rp_job":
            jid = e["job_id"]
            if jid in s["jobs"]:
                return                                  # no double pay
            money, n = e["pay"], s["job_days"].get(day, 0)
            capped = money > 0 and n >= (_int(r["jobs"].get("daily_cap"), 25) if r else 25)
            if capped:
                money = 0
            capped = capped or e.get("nj_cap") is True      # -- newjobs -- over the special cap (new entries only)
            if money > 0:
                s["job_days"][day] = n + 1
            # -- condition --
            cut, cut_why = (_cd("job_cut", e["sid"], p, *_job_times(e, tt)) or (0, "")) if money > 0 else (0, "")
            if cut:                             # a neglected own car: less pay
                money -= int(money * cut / 100)
            # -- condition --
            title = str(e.get("title") or "Job")[:90]
            group = e.get("group")
            kind = str(e.get("kind") or "")
            te = e.get("t_end")                 # review 20/12: when the website saw the drive end (else the claim time)
            te = float(te) if isinstance(te, (int, float)) and not isinstance(te, bool) and math.isfinite(te) else tt
            t0 = e.get("t_start")
            t0 = (float(t0) if isinstance(t0, (int, float)) and not isinstance(t0, bool) and math.isfinite(t0) and t0 <= te
                  else te - max(0, _int(e.get("secs"))))
            s["jobs"][jid] = {"at": ts, "day": str(e.get("day") or day), "kind": kind, "title": title,
                              "pay": money, "t_end": te, "t_start": t0,
                              "group": group if isinstance(group, str) else "",
                              "stars": _int(e.get("stars")) if kind == "taxi" else 0}
            # -- missions --
            if e.get("trusted") is True:
                s["jobs"][jid]["trusted"] = True
            # -- missions --
            rp_badge_add(p["sid"], job=s["jobs"][jid])      # 6.1 review: the job badges' counts, job by job
            s["jobs_n"] += 1
            rp_earn(s, day, 1, money, _rp_num(e.get("route_km"), 0.0))      # the job's own route km, not the app's
            note = "daily job limit reached: not paid" if capped else str(e.get("note") or "")
            # -- condition --
            if cut:
                note = ", ".join(x for x in (note, cdm.job_note(cut, cut_why)) if x)
            # -- condition --
            # -- progression 2.0 --
            jxp = 0 if capped or pg is None else _int(_pg("xp_for", "job", day))    # P2 hook 10 (0 while off)
            # -- progression 2.0 --
            pay(p, ts, f"{title}: done" + (f" ({note})" if note else ""), "Job", money, jxp)
            # -- cars --
            if pieces is not None:              # CARS 3.1: the car of a paid job
                car_mark(p, car_state(p, e["sid"], te, t0), te, money > 0 or jxp > 0, t0)
            # -- cars --
            # -- first day --
            if money > 0:
                first_day(p, kind, ts)
            # -- first day --
            # -- progression 2.0 --
            if pg is not None:
                _pg("note", p, "job", te, day, money, jxp, {"t0": t0, "what": title, "route": "Job"})
            # -- progression 2.0 --
            # -- challenges 2.0 --
            if money > 0 and c2book is not None:
                _c2("on_job", e, p, kind, _int(e.get("chain")), _int(e.get("stars")), te)
            # -- challenges 2.0 --
            # -- missions --
            if money > 0 and ms_at(day) is not None:        # the clean record, then today's job missions
                clean = _msm.clean_job(s.setdefault("clean", _msm.clean_state()), ms_at(day), t0, te)
                dl = dlog(e["sid"], day)
                dl["jobs_day"] = dl.get("jobs_day", 0) + 1
                dl["jobs_clean"] = dl.get("jobs_clean", 0) + clean
                contract_check(p, e["sid"], day, ts, "job", "Job")
            # -- missions --
            if not capped:              # section 5b: the weekly job goals (a capped job counts for nothing)
                lg = wlog(e["sid"], cur_week)
                key = {"delivery": "deliveries", "convoy": "convoys"}.get(kind)
                if key:
                    lg[key] = lg.get(key, 0) + 1
                if kind == "taxi" and _int(e.get("stars")) >= 4:
                    lg["taxi4"] = lg.get("taxi4", 0) + 1
                wcheck(p, e["sid"], cur_week, ts)
            if e.get("kind") == "convoy" and isinstance(group, str) and group and r:
                cv = r["jobs"]["convoy"]
                win = _rp_num(cv.get("window_min"), 15) * 60
                lst = rp_fold_state["convoys"].setdefault((jid, group), [])
                if len(lst) < max(1, _int(cv.get("max_drivers"), 3)) and all(x["sid"] != e["sid"] for x in lst):
                    lst.append({"sid": e["sid"], "t": te, "paid": False,
                                "bonus": 0 if capped else max(0, _int(e.get("convoy_bonus"))),
                                "base": 0 if capped else max(0, _int(e.get("base")))})
                    near = [x for x in lst if abs(x["t"] - te) <= win]
                    if len(near) >= max(2, _int(cv.get("min_finishers"), 2)):
                        crews_of = {people[x["sid"]].get("crew") or "" for x in near}
                        crew_pct = _rp_num(cv.get("crew_bonus_pct"), 0.0) if len(crews_of) == 1 and "" not in crews_of else 0
                        for x in near:
                            if x["paid"]:
                                continue
                            x["paid"] = True
                            extra = int(round(x["base"] * max(0.0, crew_pct) / 100)) if x["bonus"] > 0 else 0
                            if x["bonus"] > 0:
                                q = people[x["sid"]]
                                qs = _rp_of(q, make=True)
                                if jid in qs["jobs"]:
                                    qs["jobs"][jid]["pay"] += x["bonus"] + extra
                                    qs["jobs"][jid]["crew_convoy"] = bool(extra)
                                rp_earn(qs, day, 0, x["bonus"] + extra)
                                # -- progression 2.0 --
                                cxp = 0 if pg is None else _int(_pg("xp_for", "convoy", day))     # P2 hook 11
                                # -- progression 2.0 --
                                pay(q, ts, f"convoy bonus: {len(near)} drivers delivered {title} together"
                                    + (" (crew convoy +" + _money(c, extra) + ")" if extra else ""), "Job",
                                    x["bonus"] + extra, cxp)
                                # -- progression 2.0 --
                                if pg is not None:
                                    _pg("note", q, "convoy", te, day, x["bonus"] + extra, cxp,
                                        {"t0": t0, "what": "convoy bonus", "route": "Job"})
                                # -- progression 2.0 --
        # -- group jobs --
        elif t == "rp_group":                   # everything is in the entry: the fold needs no module
            jid = e["job_id"]
            if jid in s["jobs"]:
                return
            money, title = e["pay"], str(e.get("title") or "Group job")[:90]
            te = _rp_num(e.get("t_end"), tt)
            t0 = min(te, _rp_num(e.get("t_start"), te))
            if money > 0:
                s["job_days"][day] = s["job_days"].get(day, 0) + 1
            s["jobs"][jid] = {"at": ts, "day": str(e.get("day") or day), "kind": "group", "title": title, "pay": money,
                              "t_end": te, "t_start": t0, "group": "", "stars": 0}
            s["jobs_n"] += 1
            rp_earn(s, day, 1, money, _rp_num(e.get("route_km"), 0.0))
            jxp = 0 if money <= 0 or pg is None else _int(_pg("xp_for", "job", day))
            bonus = _int(e.get("bonus"))
            pay(p, ts, f"{title}: done" + (f" (team bonus {_money(c, bonus)})" if bonus > 0 else
                                           "" if money > 0 else " (daily limit reached: not paid)"), "Job", money, jxp)
            if pieces is not None:
                car_mark(p, car_state(p, e["sid"], te, t0), te, money > 0 or jxp > 0, t0)
            if pg is not None:
                _pg("note", p, "job", te, day, money, jxp, {"t0": t0, "what": title, "route": "Job"})
        # -- group jobs --
        elif t == "rp_fine" and event_hit(e["sid"], _rp_hit_epoch(e)):
            # a tester 20/12: in an EVO event the roads are closed and there is no traffic: no fine, no licence
            # points, no wanted star (the event's exit can come in after the fine: the recompute then pays it back)
            s["fines_voided"] = s.get("fines_voided", 0) + 1
            s["fine_log"].append({"at": ts, "cam": e["cam_id"], "kind": str(e.get("kind") or "fixed"), "speed": e.get("speed"),
                                  "limit": _int(e.get("limit")), "money": 0, "points": 0, "debt": 0, "voided": "event"})
            del s["fine_log"][:-RP_KEEP_LOG]
            # -- police2 --
            rp_void_of[e["sig"]] = "event"      # K46 (1): P2's fine_voided reads it
            # -- police2 --
        # -- missions --
        elif t == "rp_fine" and ms_first_flash(e, p, s, ts):
            pass                                # the day's first flash: a warning, no money, no points, no star
        # -- missions --
        # -- police2 --
        elif t == "rp_fine" and po is not None and rp_waive62(e, p, s, ts):
            pass                                # K46 (2) the session's warning, (3) the plate void: no money, no star
        # -- police2 --
        elif t == "rp_fine":
            money, pts = e["money"], max(0, _int(e.get("points")))
            ms_dirty(s, _rp_hit_epoch(e))       # -- missions --
            s["fines_n"] += 1
            s["fines_money"] += money
            s["fines"].append({"t": tt, "wanted": max(0, _int(e.get("wanted"))), "cam": e["cam_id"]})
            del s["fines"][:-RP_KEEP_FINES]
            rp_fold_state["fined"].add(e["sid"])
            speed, limit = e.get("speed"), _int(e.get("limit"))
            what = (f'{"average speed check" if e.get("kind") == "average" else "speed camera"}: '
                    f'{_rp_num(speed, 0):g} km/h where {limit} is allowed, fine {_money(c, money)}'
                    + (f", {pts} licence point{'' if pts == 1 else 's'}" if pts else ""))
            rest = rp_charge(p, s, ts, what, "Fines", money)
            s["fine_log"].append({"at": ts, "cam": e["cam_id"], "kind": str(e.get("kind") or "fixed"), "speed": speed,
                                  "limit": limit, "money": money, "points": pts, "debt": rest})
            del s["fine_log"][:-RP_KEEP_LOG]
            if pts:
                rp_licence(s, day, "fine", pts)
        elif t == "rp_fuel":          # the game's own tank was filled: always charged, the rest becomes debt
            litres = round(float(e["litres"]), 1)
            s["fuel_l"] = round(s["fuel_l"] + litres, 1)
            s["fuel_money"] += e["cost"]
            s["refuels"] += 1
            fd = s.setdefault("fuel_days", {})          # security review 21/12: RP_FUEL_PER_DAY
            fd[day] = fd.get(day, 0) + 1
            for k in [k for k in fd if k < day][:-7]:
                del fd[k]
            real = isinstance(e.get("price"), (int, float)) and not isinstance(e.get("price"), bool)
            rest = rp_charge(p, s, ts, f"fuel: {litres:.1f} L" + (f' in {e["village"]}' if e.get("village") else "")
                             + (f' at {e["price"]:.3f}/L (real price)' if real else ""), "Fuel", e["cost"])
            s["fuel_log"].append({"at": ts, "litres": litres, "cost": e["cost"], "debt": rest,
                                  "village": str(e.get("village") or ""), "at_station": e.get("at_station") is True,
                                  **({"price": round(float(e["price"]), 3), "price_at": str(e.get("price_at") or "")[:60]}
                                     if real else {})})
            del s["fuel_log"][:-RP_KEEP_LOG]
            # -- first day --
            first_day(p, "fuel", ts)
            # -- first day --
            if isinstance(e.get("x"), (int, float)) and isinstance(e.get("z"), (int, float)):
                spots = rp_fold_state["spots"]
                spots.append({"x": e["x"], "z": e["z"], "litres": litres, "at": ts, "at_station": e.get("at_station") is True,
                              "station_id": str(e.get("station_id") or "")})
                if len(spots) > RP_KEEP_SPOTS:
                    del spots[:-RP_KEEP_SPOTS]
        elif t == "rp_course":
            s["courses"] += 1
            s["course_money"] += e["fee"]
            pay(p, ts, "driving course passed: licence points back", "Licence", -e["fee"], 0, public=False)
            rp_licence(s, day, "course", 0)
        elif t == "rp_bust":
            target = e["target"]
            if target == e["sid"]:
                return
            q = people.get(target) or person(target, ts="")
            qs = _rp_of(q, make=True)
            pair = f"{day}|{target}"
            n, same = s["bust_days"].get(day, 0), s["bust_pairs"].get(pair, 0)
            R = _rp_mod()
            if R is not None and r is not None:
                ok, why = R.bust_allowed(n, same, r)
                if not ok:
                    pay(p, ts, f'police bust of {q["driver"]} not counted: {why}', "Police", 0, 0, public=False)
                    return
            s["bust_days"][day], s["bust_pairs"][pair] = n + 1, same + 1
            stars, fine, pts = max(1, _int(e.get("stars"), 1)), e["fine"], max(0, _int(e.get("points")))
            qs["busted_n"] += 1
            qs["busted_money"] += fine
            qs["busted"].append(tt)
            ms_dirty(qs, tt)                    # -- missions --
            del qs["busted"][:-RP_KEEP_LOG]
            rest = rp_charge(q, qs, ts, f'pulled over by {p["driver"]}: fine {_money(c, fine)}'
                             + (f", {pts} licence point{'' if pts == 1 else 's'}" if pts else ""), "Police", fine)
            if pts:
                rp_licence(qs, day, "bust", pts)
            rp_fold_state["fined"].add(target)
            # -- police stops --
            if stm is not None:
                stm.busted(qs, e["sid"], tt)    # an arrest can be rated too
            # -- police stops --
            # review 20/12: the officer's share of what the target could actually pay (debt pays the officer nothing)
            share = rp_bust_share(e["officer_pay"], fine, fine - rest)
            s["busts_n"] += 1
            s["bust_money"] += share
            s["bust_log"].append({"at": ts, "driver": q["driver"], "stars": stars, "pay": share})
            del s["bust_log"][:-RP_KEEP_LOG]
            # -- progression 2.0 --
            bxp = 0 if pg is None else _int(_pg("xp_for", "bust", day))   # P2 hook 12 (0 while off)
            # -- progression 2.0 --
            pay(p, ts, f'police bust: {q["driver"]} ({stars} star{"" if stars == 1 else "s"})'
                + (f" (the driver could pay {_money(c, fine - rest)} of the {_money(c, fine)} fine)" if share < e["officer_pay"] else ""),
                "Police", share, bxp, public_what=f'police bust ({stars} star{"" if stars == 1 else "s"})')
            # -- progression 2.0 --
            if pg is not None:
                _pg("note", p, "bust", tt, day, share, bxp, {"t0": tt, "what": "police bust", "route": "Police"})
            # -- progression 2.0 --
        # -- police2 --
        elif t == "rp_plate":                   # K53: a plate check (2.10 P); never bust_days or bust_pairs
            rp_plate_fold(e, p, s, ts, tt, day)
        # -- police2 --
        # -- police stops --
        elif t == "rp_stop":
            rp_stop_fold(e, p, s, ts, tt, day)
        # -- police stops --
        # -- stars --
        elif t == "rp_stars":                   # paid off: the fines so far give no star any more (as after a bust)
            s["cleared"] = tt
            sd = s.setdefault("stars_days", {})
            sd[day] = sd.get(day, 0) + 1
            for k in [k for k in sd if k < day][:-7]:
                del sd[k]
            s["stars_last"] = {"at": ts[:19], "t": int(tt), "stars": _int(e.get("stars")), "fee": e["fee"]}
            pay(p, ts, f'stars paid off at the {str(e.get("place") or e["station"])[:30]} police station', "Fines",
                -e["fee"], 0, public=False)
        # -- stars --

    def fold(e):
        nonlocal cur_day, medal_auto, medal_today, cur_week, cur_week_end, cur_late
        if open_bets or open_club or open_backs:
            expire(_epoch(e["ts"]))
        touched.clear()                 # bet refunds of expire() change no achievement counter
        # -- first day --
        if fday is not None:
            fday.see(e)
        # -- first day --
        t = e.get("type")
        day = e["ts"][:10]
        if day != cur_day:
            if cur_day < today <= day:
                snap(today)
            snap(day)
            if mr["enabled"]:           # this day's automatic medal times: from runs BEFORE this day only
                medal_auto = auto_times(best, mr)
                if cur_day < today <= day:
                    medal_today = medal_auto
            w = week_of(day)
            if w != cur_week:
                if cur_week < this_week <= w:
                    wsnap(this_week)
                settle_to(w)
                wsnap(w)
                wlogs.clear()           # only the fold's own week is needed (entries come oldest first)
                wbase.clear()
                cur_week, cur_week_end = w, week_add(w) + " 00:00:00"
            cur_day = day
        cur_late = str(e.get("seen") or e["ts"]) >= cur_week_end
        if t == "run":
            route_key = f'{e["kind"]}:{e["aid"]}'
            route = route_name(names, e["kind"], e["aid"])
            sid, ms = e["sid"], e["ms"]
            p = person(sid, e["driver"], e["ts"])
            p["finishes"] += 1
            drove(p, day)
            board = best.setdefault(route_key, {})
            mine = board.get(sid)
            others_best = next((v for v, s in top2.get(route_key, ()) if s != sid), None)
            money = xp = 0
            parts = []
            n = paid_route.get((sid, route_key, day), 0)
            if n < cap_route:
                paid_route[(sid, route_key, day)] = n + 1
                # -- missions --
                fpct, fnth = (100, 0) if ms_at(day) is None else (_msm.repeat_pct(ms_at(day), n + 1), n + 1)
                money, xp = money + _int(fin["money"]) * fpct // 100, xp + _int(fin["xp"])
                # -- missions --
                parts.append("finish")
            if mine is None:
                money, xp = money + _int(new["money"]), xp + _int(new["xp"])
                parts.append("new route")
            elif ms < mine:
                p["pbs"] += 1
                n = paid_pb.get((sid, route_key, day), 0)
                if n < cap_pb:
                    paid_pb[(sid, route_key, day)] = n + 1
                    money, xp = money + _int(pb["money"]), xp + _int(pb["xp"])
                    parts.append("personal best")
            if others_best is not None and ms < others_best and (mine is None or mine > others_best):
                p["records"] += 1
                n = paid_rec.get((sid, route_key, day), 0)
                if n < cap_rec:
                    paid_rec[(sid, route_key, day)] = n + 1
                    money, xp = money + _int(rec["money"]), xp + _int(rec["xp"])
                    parts.append("route record")
            # -- challenges 2.0 --
            c2pre = _c2("before_run", route_key, sid, ms) if c2book is not None else None
            # -- challenges 2.0 --
            if mine is None or ms < mine:
                set_best(route_key, sid, ms)
                p["routes"][route_key] = {"name": route, "ms": ms, "at": e["ts"]}
            m0, x0 = money, xp                  # 2026-12-20 (6.2) P2 hook 6: driving pay before the sponsor bonus
            bonus, sname = sp_bonus(sid, day, [x for x, part in (("finish", "finish"), ("pb", "personal best"),
                                                                 ("record", "route record")) if part in parts])
            if bonus:
                money += bonus
                parts.append(sname + " bonus")
            # -- missions --
            if parts and parts[0] == "finish" and fpct < 100:       # the pay history says why it is less
                parts[0] = _msm.finish_text(fpct, fnth)
            # -- missions --
            pay(p, e["ts"], " + ".join(parts) or "finish (daily limit reached)", route, money, xp)
            # -- cars --
            if pieces is not None:              # CARS 3.1: the car of this finish, counted once it paid
                t62 = _t_of(e)
                car_mark(p, car_state(p, sid, t62, t62 - ms / 1000), t62, money > 0 or xp > 0, t62 - ms / 1000)
            # -- cars --
            # -- progression 2.0 --
            if pg is not None:
                t62 = _t_of(e)
                _pg("note", p, "run", t62, day, m0, x0, {"t0": t62 - ms / 1000, "what": " + ".join(parts) or "finish",
                                                         "route": route})
            # -- progression 2.0 --
            if mr["enabled"] and day >= mr["start"]:
                judge_medal(p, route_key, e["aid"], route, ms, e["ts"], day)
            last_seen[route_key] = day
            dl = dlog(sid, day)["routes"]
            dl[route_key] = min(dl.get(route_key, ms), ms)
            contract_check(p, sid, day, e["ts"], "run", route, route_key, ms)
            lg = wlog(sid, cur_week)
            lg["days"].add(day)
            base_ms = wbase.setdefault((sid, route_key), mine)      # this driver's best from before the week (None: new)
            improved = base_ms is not None and ms < base_ms
            if improved:
                lg["improved"].add(route_key)
            lg["routes"][route_key] = min(lg["routes"].get(route_key, ms), ms)
            cn = sp_cnt(sid)
            if cn is not None:
                cn["routes"].add(route_key)
                cn["days"].add(day)
                if improved:
                    cn["improve"].add(route_key)
            wcheck(p, sid, cur_week, e["ts"])
            # -- challenges 2.0 --
            if c2book is not None:
                _c2("on_run", e, p, c2pre, others_best is not None and ms < others_best
                    and (mine is None or mine > others_best))
            # -- challenges 2.0 --
        elif t == "race":
            route = route_name(names, e["kind"], e["aid"])
            players, in_race = [], set()
            for q in sorted(e["players"], key=lambda q: q["pos"]):   # one row per Steam ID: its best place
                if q.get("sid"):                                       # (a rejoin can list a driver twice)
                    if q["sid"] in in_race:
                        continue
                    in_race.add(q["sid"])
                players.append(q)
            finishers = sum(1 for q in players if q["status"] == "finished")
            counted = finishers >= min_fin          # race pay, wins and race contracts need min_fin finishers
            for q in players:
                if not q.get("sid"):
                    continue
                p = person(q["sid"], q.get("driver"), e["ts"])
                p["races"] += 1
                dlog(q["sid"], day)["races"] += 1
                drove(p, day, dnf=q["status"] != "finished")
                lg = wlog(q["sid"], cur_week)
                lg["days"].add(day)
                cn = sp_cnt(q["sid"])
                if cn is not None:
                    cn["days"].add(day)
                    cn["dnf"] += q["status"] != "finished"
                if q["status"] != "finished":
                    continue
                if not counted:
                    pay(p, e["ts"], f"race not paid: only {finishers} of {len(players)} drivers finished", route, 0, 0)
                    continue
                p["race_finishes"] += 1
                last_race[q["sid"]] = day
                if cn is not None:
                    cn["races"] += 1
                beaten = sum(1 for o in players if o["pos"] > q["pos"])
                won = q["pos"] == 1
                p["wins"] += won
                if won:
                    p["win_vs"] = max(p["win_vs"], beaten)
                    lg["wins"] += 1
                    lg["beaten"] |= {o.get("sid") or "name:" + norm_name(o.get("driver")) for o in players if o["pos"] > q["pos"]}
                n = paid_races.get((q["sid"], day), 0)
                if n >= cap_races:
                    pay(p, e["ts"], "race (daily limit reached)", route, 0, 0)
                else:
                    paid_races[(q["sid"], day)] = n + 1
                    money = beaten * _int(beat["money"]) + (_int(win["money"]) if won else 0)
                    xp = beaten * _int(beat["xp"]) + (_int(win["xp"]) if won else 0)
                    others = len(players) - 1
                    bonus, sname = sp_bonus(q["sid"], day, ["race_finish"])
                    pay(p, e["ts"], (f"won a race against {others} driver{'' if others == 1 else 's'}" if won
                                     else f"P{q['pos']} of {len(players)} in a race") + (f" + {sname} bonus" if bonus else ""),
                        route, money + bonus, xp)
                    if pieces is not None or pg is not None:    # 2026-12-20 (6.2): t0 = the race start when journaled
                        t62, st62 = _t_of(e), race_start(e)
                        t0 = _epoch(st62) if st62 else None
                        # -- cars --
                        car_mark(p, car_state(p, q["sid"], t62, t0), t62, money + bonus > 0 or xp > 0, t0)
                        # -- cars --
                        # -- progression 2.0 --
                        _pg("note", p, "race", t62, day, money, xp, {"t0": t0, "what": "race", "route": route})
                        # -- progression 2.0 --
                if won:
                    contract_check(p, q["sid"], day, e["ts"], "race_win", route)
            for q in players:
                if q.get("sid"):
                    wcheck(people[q["sid"]], q["sid"], cur_week, e["ts"])
            # bets between two drivers of this race: only a race that STARTED after the accept (the race ts is its
            # end), and only if it reached the journal before the refund could be shown (late close / board lag)
            pos = {q["sid"]: q for q in players if q.get("sid")}
            start = race_start(e)
            seen_t = _epoch(e.get("seen") or e["ts"])
            for b in list(open_bets.values()):
                if b["state"] != "active" or b["from"] not in pos or b["to"] not in pos:
                    continue
                if start <= b["accepted"] and e["ts"][:19] > b["accepted"] and seen_t - b["accepted_t"] <= window_s:
                    # EVO-02: both raced, but in a lobby that was open before the accept: tell them why it did not count
                    b["missed"] = {"at": e["ts"][:19], "start": start, "route": route}
                    continue
                if start <= b["accepted"] or seen_t - b["accepted_t"] > window_s:
                    continue
                a, o = pos[b["from"]], pos[b["to"]]
                fa, fo = a["status"] == "finished", o["status"] == "finished"
                winner = (b["from"] if (fa and (not fo or a["pos"] < o["pos"])) else
                          b["to"] if fo else None)
                b["ended"], b["race"] = e["ts"], route
                del open_bets[b["id"]]
                if winner is None:
                    b["state"] = "refunded"
                    for s in (b["from"], b["to"]):
                        pay(people[s], e["ts"], "nobody finished the bet race: stake back", route, b["stake"], 0, public=False)
                        award(s, "bet", f'{b["id"]}|back', e["ts"], "bet race nobody finished: stake back", b["stake"], 0)
                else:
                    loser = b["to"] if winner == b["from"] else b["from"]
                    b["state"], b["winner"] = "won", winner
                    people[winner]["bets_won"] += 1
                    pay(people[winner], e["ts"], f'won a {_money(c, b["stake"])} bet against {people[loser]["driver"]}',
                        route, 2 * b["stake"], 0)
                    award(winner, "bet", f'{b["id"]}|won', e["ts"], f'won the bet against {people[loser]["driver"]}',
                          2 * b["stake"], 0)
                    people[loser]["history"].append({"at": e["ts"], "driver": people[loser]["driver"], "route": route, "xp": 0,
                                                     "what": f'lost a {_money(c, b["stake"])} bet to {people[winner]["driver"]}', "money": 0})
            if open_club:
                club_race(e, pos, start, seen_t, route, day)
            if open_backs:
                back_race(e, players, pos, start, seen_t, route, counted)
            # -- challenges 2.0 --
            if c2book is not None:
                _c2("on_race", e, players, counted)
            # -- challenges 2.0 --
        elif t == "admin_money":        # 2026-12-20: a grant by the server owner (never in the public feed)
            p = people.get(e["sid"])
            if p is not None and p["name_ts"]:
                pay(p, e["ts"], str(e.get("note") or "bonus from the server")[:80], "Bonus", e["money"], 0, public=False)
        elif t == "drag":
            sid = e["sid"]
            p = people.get(sid)
            if p is None or not p["name_ts"]:
                p = person(sid, e.get("driver"), e["ts"])
            else:                       # the app's typed name never renames a career (it may be spelled differently)
                p["last"] = max(p["last"], e["ts"])
                touched.add(sid)
            p["drag_wins"] += 1
            n = paid_drag.get((sid, day), 0)
            vs = ", ".join(e.get("vs") or []) or "a driver"
            kv = (sid, "|".join(sorted(norm_name(v) for v in e.get("vs") or [])), day)
            if n >= cap_drag:
                pay(p, e["ts"], f"drag duel won against {vs} (daily limit reached)", "Drag", 0, 0)
            elif cap_drag_vs and paid_drag_vs.get(kv, 0) >= cap_drag_vs:
                pay(p, e["ts"], f"drag duel won against {vs} (daily limit against this driver reached)", "Drag", 0, 0)
            else:
                paid_drag[(sid, day)] = n + 1
                paid_drag_vs[kv] = paid_drag_vs.get(kv, 0) + 1
                bonus, sname = sp_bonus(sid, day, ["drag_win"])
                pay(p, e["ts"], f"drag duel won against {vs}" + (f" + {sname} bonus" if bonus else ""), "Drag",
                    _int(drag.get("money")) + bonus, _int(drag.get("xp")))
                # -- progression 2.0 --
                if pg is not None:              # P2 hook 9: base drag.money, before the sponsor bonus
                    _pg("note", p, "drag", _t_of(e), day, _int(drag.get("money")), _int(drag.get("xp")),
                        {"t0": _t_of(e), "what": "drag duel", "route": "Drag"})
                # -- progression 2.0 --
            # -- challenges 2.0 --
            if c2book is not None:
                _c2("on_drag", e)
            # -- challenges 2.0 --
            contract_check(p, sid, day, e["ts"], "drag", "Drag")
            lg = wlog(sid, cur_week)
            lg["drags"] += 1
            lg["drag_vs"] |= {norm_name(v) for v in e.get("vs") or [] if norm_name(v)}
            last_drag[sid] = day
            cn = sp_cnt(sid)
            if cn is not None:
                cn["drag_wins"] += 1
            wcheck(p, sid, cur_week, e["ts"])
        elif t in RP_KINDS:             # 2026-12-20 roleplay 6.0
            rp_fold(e, t, day)
        # -- ring --
        elif t in RING_KINDS:           # the price is in the entry: the money folds without the module too
            try:
                what = ring.fold(e) if ring is not None else None
            except Exception:           # noqa: BLE001 - the money below never waits for the records
                what = None
                shared_errors[0] += 1
            p = person(e["sid"], ts=e["ts"])
            if _int(e.get("price")):
                pay(p, e["ts"], what or "Nürburgring", "Nürburgring", -_int(e.get("price")), 0, public=False)
        # -- ring --
        # -- social --
        elif t in SOC_KINDS:            # the amounts were decided at check time: booked as they stand
            so, q = _mod62("evo_social"), people.get(e["to"])
            if so is not None and q is not None and q["name_ts"] and e["to"] != e["sid"]:
                p = person(e["sid"], ts=e["ts"])
                touched.add(e["to"])
                so.fold(e, p, q, _t_of(e), pay)
        # -- social --
        elif t in LEDGER_ACTIONS:
            # -- challenges 2.0 --
            if t in C2_ALL:                     # C2 10.5 hook 12: the Book re-checks and folds its own kinds
                _c2("fold", e)
                return
            # -- challenges 2.0 --
            # -- property --
            if t in PROP_KINDS:
                _pr("fold", e, _t_of(e))
                return
            # -- property --
            p = person(e["sid"], ts=e["ts"])
            if t == "buy_car":
                # -- police2 --
                if e["car"] in p["impounded"]:  # K52: an impounded model is not bought again (no charge)
                    return
                # -- police2 --
                p["cars"][e["car"]] = _int(e.get("price"))
                p["cars_got"] += 1
                if e.get("voucher") and p["voucher_used"] is None:      # the price in the entry is the price paid
                    p["voucher_used"] = {"car": e["car"], "name": e.get("name") or e["car"], "at": e["ts"],
                                         "saved": max(0, _int(e.get("list_price")) - _int(e.get("price")))}
                # -- cars --
                credit = max(0, _int(e.get("pass_credit")))     # CARS 1.2: today's day pass taken off the price
                if credit:
                    q = (p["rent"].get(e["ts"][:10]) or {}).get(e["car"])
                    if q is not None:
                        q["used"] = _t_of(e)    # pays before the buy stay covered by the pass
                # -- cars --
                pay(p, e["ts"], f'bought a {e.get("name") or e["car"]}' + (" with the club voucher" if e.get("voucher") else "")
                    + (f" (today's {_money(c, credit)} day pass taken off)" if credit else ""),
                    "Garage", -_int(e.get("price")), 0)
            # -- cars --
            elif t == "rent_car":               # CARS 1.2: a day pass, valid until the midnight that ends its day
                ps = p["rent"].setdefault(e["day"], {})
                if e["car"] in ps or (e["car"] in p["cars"] and e["car"] not in p["impounded"]):
                    return                      # a second pass, or a car owned by now: nothing charged
                price = max(0, _int(e["price"]))
                name = str(e.get("name") or e["car"])[:48]
                until = e.get("until") if isinstance(e.get("until"), int) else day_end_epoch(e["day"])
                ps[e["car"]] = {"price": price, "t": _t_of(e), "until": until, "name": name,
                                "cls": str(e.get("cls") or ""), "used": False}
                pay(p, e["ts"], f"day pass: {name} (until midnight)", "Rental", -price, 0, public=False)
            # -- cars --
            # -- police2 --
            elif t == "fake_plate":             # 2.10 F: fit (a private -price row) or remove (a plate_log row)
                s = _rp_of(p, make=True)
                fk = p["fake"]
                if e["on"]:
                    if fk or e["car"] not in p["cars"] or e["car"] in p["impounded"]:
                        return
                    if not (_po("at", po, _t_of(e)) or {}).get("plates"):   # review leftovers 21/12: plates off
                        return
                    price = max(0, _int(e["price"]))
                    name = str(e.get("name") or e["car"])[:48]
                    p["fake"] = {"car": e["car"], "name": name, "since": e["ts"][:19], "price": price}
                    p["fake_spans"].append([e["car"], _t_of(e), None])
                    del p["fake_spans"][:-20]
                    pay(p, e["ts"], f"fake plate fitted: {name}", "Police", -price, 0, public=False)
                else:
                    if not fk or fk["car"] != e["car"]:
                        return
                    p["fake"] = None
                    for sp in p["fake_spans"]:
                        if sp[2] is None:
                            sp[2] = _t_of(e)
                    s.setdefault("plate_log", []).append({"at": e["ts"][:19], "role": "removed", "driver": "",
                                                          "car": fk["name"], "caught": False})
                    del s["plate_log"][:-RP_KEEP_LOG]
            elif t == "impound_release":        # K52: the fee stored at the catch; the higher paid price stays
                x = p["impounded"].get(e["car"])
                if x is None:
                    return
                fee = max(0, _int(e["fee"]))
                del p["impounded"][e["car"]]
                p["cars"][e["car"]] = max(_int(x.get("paid")), _int(p["cars"].get(e["car"])))
                pay(p, e["ts"], f'released the {x.get("name") or e["car"]} from the impound', "Police", -fee, 0,
                    public=False)
            # -- police2 --
            # -- condition --
            elif t in COND_KINDS:               # the money side only: the condition book reads the entry after this fold
                pay(p, e["ts"], str(e.get("note") or "car repair")[:120], "Garage", -_int(e["price"]), 0, public=False)
            # -- condition --
            elif t == "starter_car":
                p["cars"][e["car"]] = 0
                p["starter"] = e["car"]
                p["cars_got"] += 1
                pay(p, e["ts"], f'picked a {e.get("name") or e["car"]} as free starter car', "Garage", 0, 0, public=False)
                recent.append({"at": e["ts"], "driver": p["driver"], "what": f'picked a {e.get("name") or e["car"]} as starter',
                               "route": "Garage", "money": 0, "xp": 0})
            elif t == "sell_car":
                if e["car"] in p["cars"]:
                    del p["cars"][e["car"]]
                    pay(p, e["ts"], f'sold the {e.get("name") or e["car"]}', "Garage", _int(e.get("refund")), 0, public=False)
                    # -- police2 --
                    fk = p["fake"]
                    if fk and fk["car"] == e["car"]:    # 2026-12-20 (6.2) B2 review: a sold car takes its fake plate along
                        p["fake"] = None                # (check_action refuses it first; an older entry still lands here)
                        for sp in p["fake_spans"]:
                            if sp[2] is None:
                                sp[2] = _t_of(e)
                        s62 = _rp_of(p, make=True)
                        s62.setdefault("plate_log", []).append({"at": e["ts"][:19], "role": "removed", "driver": "",
                                                                "car": fk["name"], "caught": False})
                        del s62["plate_log"][:-RP_KEEP_LOG]
                    # -- police2 --
            elif t == "buy_title":
                if e["title"] not in p["titles"]:
                    p["titles"].append(e["title"])
                p["title"] = e["title"]
                pay(p, e["ts"], f'bought the title {e.get("name") or e["title"]}', "Titles", -_int(e.get("price")), 0)
            elif t == "set_title":
                p["title"] = e["title"] if (not e["title"] or e["title"] in p["titles"]) else p["title"]
            elif t == "plate":
                p["plate"] = e["text"]
                pay(p, e["ts"], f'new plate {e["text"]}', "Plate", -_int(e.get("price")), 0, public=False)
            elif t == "bet_offer":
                person(e["to"], ts="")
                b = bets[e["bet"]] = {"id": e["bet"], "from": e["sid"], "to": e["to"], "stake": _int(e["stake"]),
                                      "state": "offered", "offered": e["ts"], "accepted": None, "ended": None, "winner": None,
                                      "race": "", "offered_t": _t_of(e), "accepted_t": None}
                open_bets[e["bet"]] = b
                exp_soon(b["offered_t"] + offer_s)
                pay(p, e["ts"], f'offered a {_money(c, e["stake"])} race bet to {people[e["to"]]["driver"]}', "Bet", -_int(e["stake"]), 0, public=False)
            elif t in ("bet_accept", "bet_decline", "bet_cancel"):
                b = bets.get(e["bet"])
                if not b or b["state"] != "offered":
                    return
                if t == "bet_accept":
                    b["state"], b["accepted"], b["accepted_t"] = "active", e["ts"], _t_of(e)
                    exp_soon(b["accepted_t"] + window_s)
                    pay(p, e["ts"], f'accepted a {_money(c, b["stake"])} race bet from {people[b["from"]]["driver"]}',
                        "Bet", -b["stake"], 0, public=False)
                    recent.append({"at": e["ts"], "driver": p["driver"], "route": "Bet", "money": 0, "xp": 0,
                                   "what": f'took on {people[b["from"]]["driver"]} for {_money(c, b["stake"])}: next race decides'})
                else:
                    b["state"], b["ended"] = ("declined" if t == "bet_decline" else "cancelled"), e["ts"]
                    open_bets.pop(b["id"], None)
                    pay(people[b["from"]], e["ts"], "bet offer " + b["state"] + ": stake back", "Bet", b["stake"], 0, public=False)
                    award(b["from"], "bet", f'{b["id"]}|back', e["ts"], "bet offer " + b["state"] + ": stake back", b["stake"], 0)
            elif t == "sponsor_sign":
                b = book(cur_week)
                deal = b["deals"].get(e["sponsor"])
                if deal is None or day < b["start"]:
                    return
                if e["sid"] in deals:   # only when a late entry kept a dropped deal alive: the newer signing wins
                    end_deal(e["sid"], "switched", e["ts"])
                deals[e["sid"]] = {"id": deal["id"], "name": deal["name"], "since": e["ts"], "signed_week": cur_week,
                                   "week": cur_week, "paid_weeks": 0, "misses": 0, "earned": 0, "cnt": sponsor_counts(),
                                   "terms": json.loads(json.dumps(deal["terms"]))}       # issue 3: terms at signing
                sp_signs[(e["sid"], cur_week)] = sp_signs.get((e["sid"], cur_week), 0) + 1
                pay(p, e["ts"], f'signed a sponsor deal with {deal["name"]}', "Sponsor", 0, 0, public=False)
                recent.append({"at": e["ts"], "driver": p["driver"], "what": f'signed with {deal["name"]}', "route": "Sponsor",
                               "money": 0, "xp": 0})
            elif t == "sponsor_quit":
                d = deals.get(e["sid"])
                if d is None or d["id"] != e["sponsor"]:
                    return
                end_deal(e["sid"], "quit", e["ts"])
                pay(p, e["ts"], f'ended the sponsor deal with {d["name"]}', "Sponsor", 0, 0, public=False)
            elif t == "club_enter":
                if e["entry"] in club or any(o["sid"] == e["sid"] for o in open_club.values()):
                    return                      # one open entry per driver (check_action refuses a second one)
                fee = max(0, _int(e["fee"]))
                x = club[e["entry"]] = {"id": e["entry"], "sid": e["sid"], "level": e["level"],
                                        "name": str(e.get("name") or e["level"])[:30], "fee": fee, "state": "open",
                                        "entered": e["ts"][:19], "entered_t": _t_of(e),
                                        "window_s": 60 * max(1, _int(club_rules(c, day).get("window_minutes"), 120)),
                                        "ended": None, "race": "", "pos": None, "of": None, "payout": 0, "pot": 0,
                                        "bonus": 0, "result": ""}
                open_club[x["id"]] = x
                exp_soon(x["entered_t"] + x["window_s"])
                pay(p, e["ts"], f'entered the {x["name"]} club race', CLUB_ROUTE, -fee, 0, public=False)
                recent.append({"at": e["ts"], "driver": p["driver"], "route": CLUB_ROUTE, "money": 0, "xp": 0,
                               "what": f'entered the {x["name"]} club race ({_money(c, fee)})'})
            elif t == "club_leave":
                x = club.get(e["entry"])
                if not x or x["state"] != "open" or x["sid"] != e["sid"]:
                    return
                if any(o["level"] == x["level"] and o["id"] != x["id"] for o in open_club.values()):
                    return                      # somebody else entered at this level: the entry stays (check_action says so)
                x["state"], x["result"], x["ended"] = "left", "refunded", e["ts"][:19]
                del open_club[x["id"]]
                pay(p, e["ts"], f'left the {x["name"]} club race: entry fee back', CLUB_ROUTE, x["fee"], 0, public=False)
                award(e["sid"], "club", f'{x["id"]}|back', e["ts"], f'left the {x["name"]} club race: fee back', x["fee"], 0)
            elif t == "back":
                if e["back"] in backs:
                    return
                person(e["to"], ts="")
                stake = max(0, _int(e["stake"]))
                tname = people[e["to"]]["driver"]
                b = backs[e["back"]] = {"id": e["back"], "sid": e["sid"], "to": e["to"], "stake": stake, "state": "open",
                                        "placed": e["ts"][:19], "placed_t": _t_of(e), "window_s": bk["window_s"],
                                        "ended": None, "race": "", "result": "", "why": "", "payout": 0, "pool": 0,
                                        "winner": "", "missed": None}
                open_backs[b["id"]] = b
                exp_soon(b["placed_t"] + b["window_s"])
                # private: who backed whom is never public while it is open (the board shows only the total per driver);
                # a winning back shows in the public recent pay after the race, like any payout
                pay(p, e["ts"], f"backed {tname} to win their next race", BACK_ROUTE, -stake, 0, public=False)
            elif t.startswith("crew_"):
                crew_fold(e, p, t)
        if defs or chdefs:
            for sid in sorted(touched):
                ach_check(sid, e["ts"])
        # -- progression 2.0 --
        if pg is not None and touched:  # P2 hook 14: scene levels from the engine's own numbers (step B; [] before)
            _pg("levels", sorted(touched), e["ts"])
        # -- progression 2.0 --

    # ── 6.2 (2026-12-20, INTEGRATION_62 2.7, K29, K49): the setup of the 6.2 parts in dependency order (shared, cars,
    # crews 2.0, challenges 2.0, progression 2.0, police2). It sits after every closure above, so no ctx lambda below
    # can meet an unbound name. A module the career needs at `now` (K29) that is missing, or a setup call of one that
    # raises, pauses the career: RuntimeError("career paused: <module>"), nothing is applied or exported. evo_crews is
    # never a pause: without it a crews.v2 row on is crews 2.0's degraded mode (K48). With every part off nothing
    # below changes a byte (R0, R1): every wrapper returns None and no fold hook acts.
    now_t = float(now)
    cur62 = {"t": None, "day": ""}      # the entry being folded (its own clock, its day); today after the loop
    need62 = set(_required62(c, now_t))
    blk62 = {k: (c.get(k) if isinstance(c.get(k), dict) else {}) for k in ("rent", "progress", "challenges", "police2")}

    def _load62(name, wanted):
        """The module when this compute wants it (a start or a row is set), else None. A required one that does not
        load is the pause (K29)."""
        if not wanted and name not in need62:
            return None
        m = _mod62(name)
        if m is None and name in need62:
            raise RuntimeError(f"career paused: {name}")
        return m

    def _setup62(name, fn):
        """A setup call (K49): its raise pauses the career when the module is required at now, else the part stays
        off for this compute (None)."""
        try:
            return fn()
        except Exception as ex:         # noqa: BLE001 - a broken module or row: a pause, never a half fold
            if name in need62:
                raise RuntimeError(f"career paused: {name}") from ex
            return None

    # 6.2 shared, the setup (the block itself is the one "# -- 6.2 shared --" pair above, byte for byte). F11 names the
    # rules `sh`, which is the shop in this function: they are `shr` here. est and pairs exist once a part has a start
    # or a dated row.
    shr = est = pairs = None
    shared_errors = [0]
    if _any62(c):
        shr = shared_rules(c, now_t)
        est, pairs = EstDays(shr, local_day), PairLog(shr)

    def _sh(name, *a):
        """Every call into est (K49): never raises; a fault counts in result["shared_errors"] (gated by check62)."""
        if est is None:
            return None
        try:
            return getattr(est, name)(*a)
        except Exception:               # noqa: BLE001 - containment: the entry is folded all the same
            shared_errors[0] += 1
            return None

    def due_of(e):
        """max(ts, seen) as epochs: when the career learned the entry (journal lines; drag rows since 6.2)."""
        t = _t_of(e)
        s = e.get("seen")
        return max(t, _epoch(s)) if isinstance(s, str) and s else t

    def day_of(e):
        return e["ts"][:10]

    # the wrappers of P2 and police2 exist before any ctx below refers to them (pg and po are set further down)
    pg = po = _pom = None
    rp_void_of = {}                     # rp_fine sig -> "event" / "warning" / "plate" (K46; P2's fine_voided)

    def _pg(method, *a):
        """Every call into P2 (9.2): None while pg is None; a fault is counted in pg.errors(), never raised."""
        if pg is None:
            return None
        try:
            return getattr(pg, method)(*a)
        except Exception as ex:         # noqa: BLE001
            pg._fault("call:" + method, ex)
            return None

    def _po(method, *a):
        """Every call into evo_police2 while a police2 row exists: never raises (a fault counts as a shared one)."""
        if po is None:
            return None
        try:
            return getattr(_pom, method)(*a)
        except Exception:               # noqa: BLE001
            shared_errors[0] += 1
            return None

    def fake_at(sid, t):
        p = people.get(sid)
        return bool(p is not None and po is not None and _po("fake_at", p, t))

    # -- missions --
    msb = c.get("missions")
    _msm = _load62("evo_missions", isinstance(msb, dict) and bool(msb.get("changes")))      # None without a dated row
    ms_memo = {}

    def ms_at(day):
        """evo_missions' rules of one day (cached), None before its first row."""
        if _msm is None:
            return None
        if day not in ms_memo:
            ms_memo[day] = _msm.at(c, day)
        return ms_memo[day]
    # -- missions --

    # -- cars --
    _carm = _load62("evo_cars", blk62["rent"].get("enabled") is True or bool(blk62["progress"].get("start")))
    rrules = _setup62("evo_cars", lambda: _carm.rent_rules(c)) if _carm is not None else None
    pieces = cmap = None
    if rrules is not None and "evo_cars" in need62:
        pieces = _setup62("evo_cars", lambda: _carm.Pieces(entries if ck is None or ck.state is None else [], _t_of, _entry_ok))
        cmap = _setup62("evo_cars", lambda: _carm.car_map(sh, _car_aliases(c)))

    def _car_fault():
        shared_errors[0] += 1           # a car fault never skips the entry; check62 gates the count

    def car_at(sid, t):
        """CARS 1.4: the one resolved dealer car of sid near t (the app's pieces), else None."""
        if pieces is None or cmap is None:
            return None
        asked[1].setdefault(sid, []).append(t)
        try:
            return pieces.at(sid, t, rrules["grace_s"], cmap, sh)
        except Exception:               # noqa: BLE001
            _car_fault()
            return None

    def car_state(p, sid, t_pay, t_start=None):
        """CARS 1.6: the state of the car sid drove for a pay at t_pay (None while the car link is off)."""
        if pieces is None:
            return None
        try:
            return _carm.state(p["cars"], p["impounded"], p["starter"], p["rent"], car_at(sid, t_pay), t_pay, t_start,
                               rrules)
        except Exception:               # noqa: BLE001
            _car_fault()
            return None

    def pass_for(p, cid, t_pay, t_start=None):
        """CARS 1.2.4: the day of the pass that covers cid at t_pay, else None."""
        if _carm is None:
            return None
        try:
            return _carm._pass_day(p["rent"], cid, t_pay, t_start)
        except Exception:               # noqa: BLE001
            _car_fault()
            return None

    def car_mark(p, cst, t_pay, paid, t_start=None):
        """CARS 3.1: car_paid, rent_days and car_last after a paid finish (money or XP > 0) from the start on."""
        if cst is None or pieces is None:
            return
        try:
            _carm.mark(p, cst, t_pay, paid, rrules["start_t"], t_start)
        except Exception:               # noqa: BLE001
            _car_fault()

    def registered_ids(p, t, t_start=None):
        """P2's hook: the dealer ids registered for p at t (own and not impounded, the starter, a covering pass)."""
        if _carm is None:
            return {cid for cid in p["cars"] if cid not in p["impounded"]}
        return _carm.registered_ids(p["cars"], p["impounded"], p["starter"], p["rent"], t, t_start)
    # -- cars --

    # -- crews 2.0 --
    # crews2 F2 hook 2 (2026-12-20, 6.2): the CrewBook once a crews.v2 row ever had enabled true; never a pause
    _cm, cbook = None, None
    v2rows = ((c.get("crews") or {}).get("v2") or {}).get("changes") if isinstance(c.get("crews"), dict) \
        and isinstance(c["crews"].get("v2"), dict) else None
    if isinstance(v2rows, list) and v2rows:
        _cm = _mod62("evo_crews")
        try:
            cs2 = _cm.settings(c) if _cm is not None else None     # None: no crews.v2 row ever had enabled true
            if cs2:
                cbook = _cm.CrewBook(cs2, crews, people, _cm.Ctx(
                    pay=lambda p, ts, what, route, money, xp, public=True, public_what=None, real=None, src=None:
                    pay(p, ts, what, route, money, xp, public=public, public_what=public_what, real=real, src=src),
                    person=lambda sid, ts="": person(sid, ts=ts),
                    recent=lambda: recent, crew_apps=lambda: crew_apps, crew_pending=lambda: crew_pending,
                    best=lambda: best, names=lambda: names or {}, now=lambda: now_t,
                    max_members=lambda: cs["max_members"], invite_s=lambda: cs["invite_s"],
                    stat=lambda p, m: stat(p, m), local_day=local_day, week_of=week_of,
                    crew_passes=lambda cr, sid: crew_passes(cr, sid), counted=lambda x, z: counted62(x, z),
                    established=lambda sid, day, t: bool(_sh("level", sid, day, "drive", t)),
                    drove_day=lambda sid, day, t: bool(_sh("drove_day", sid, day, t)),
                    can_host=lambda sid, kind: bool(_pg("can_host", sid, kind, cur62["t"])),
                    event_done=lambda ev: _pg("event_done", ev),
                    crew_add=lambda cr, sid, ts, how="": crew_add(cr, sid, ts, how)))
        except Exception:               # noqa: BLE001 - a broken module or row: degraded below, never a crash
            cbook = None
    crews2_lost = cbook is None and crews2_was_on(c)

    def crew2(method, *a):
        """Every call into the CrewBook (F2 hook 2). The first exception turns the book off for this compute."""
        if cbook is None or cbook.failed:
            return None
        try:
            return getattr(cbook, method)(*a)
        except Exception as ex:         # noqa: BLE001 - containment: no entry is skipped because of it
            cbook.fail(ex)
            return None

    def counted62(x, z):
        """crews2 ctx: is (x, z) on a counted road cell (no cells file: every place counts)."""
        cells = rp_counted(c)
        R = _rp_mod() if cells else None
        return R is None or R.cell_id(x, z) in cells
    # -- crews 2.0 --

    # -- challenges 2.0 --
    # C2 10.5 hook 4 (2026-12-20, 6.2): the Book once the start parses (it opens, decides and pays nothing before it)
    _c2m = _load62("evo_challenges", bool(blk62["challenges"].get("start")))
    c2s = _setup62("evo_challenges", lambda: _c2m.settings(c)) if _c2m is not None else None
    c2book = None
    lp_memo = []

    def learned62():
        if not lp_memo:
            lp_memo.append(learn_route_points(entries))
        return lp_memo[0]

    def contracts_of(d):
        """C2 ctx: the contracts of day d as the fold has them; the day being folded is snapped on demand (the same
        snapshot the fold takes: every entry before it is from an earlier day)."""
        if d not in cdays and isinstance(d, str) and cur_day < d <= cur62["day"]:
            snap(d)
        return cdays.get(d) or []

    def medal_times(d):
        """C2 ctx: {route key: (gold, silver, bronze)} valid on day d (set times, else the day's automatic ones)."""
        if not mr["enabled"] or not isinstance(d, str) or d < mr["start"]:
            return {}
        if d == cur_day:
            auto = medal_auto
        elif cur_day < d <= cur62["day"]:
            auto = auto_times(best, mr)
        else:
            return {}
        out = {}
        for rk in sorted(set(auto) | set(best)):
            tm = set_times(mr, rk.split(":", 1)[-1], d) or auto.get(rk)
            if tm:
                out[rk] = tuple(tm)
        return out

    def act62(p, kind, t, day, money, xp, info):
        """C2 ctx.act (P2 9.4): the event XP from P2, the pay, P2's realism note at the last attended minute."""
        if pg is None:
            return None
        info = info if isinstance(info, dict) else {}
        what = {"host": "event_host", "guest": "event_guest"}.get(str(info.get("kind") or ""), "event")
        ex = _int(_pg("event_xp", p["sid"], what, t, day))
        row = None
        if money > 0 or xp + ex > 0:
            row = pay(p, info.get("ts") or now_ts(t), str(info.get("what") or "crew event"),
                      str(info.get("route") or "Crew event"), money, xp + ex, public=False, real=None,
                      src=info.get("src", "crew_event"))
        _pg("note", p, kind, info.get("t_att", t), day, money, xp + ex, info)
        return row

    def legend62(rk):
        """C2 ctx (B4 report): the Local Legend's Steam ID (P2's legend is a dict); C2 shows it by its public rule."""
        lg = _pg("legend", rk)
        return lg.get("sid") if isinstance(lg, dict) else lg

    rp_on_memo = {}                     # -- engine500 -- (part, day) -> is it on: the same config all compute long

    def rp_on62(part, d):
        if (part, d) not in rp_on_memo:
            rp_on_memo[(part, d)] = rp_on(c, part, day=d)
        return rp_on_memo[(part, d)]

    c2x = None
    if c2s and c2s.get("live"):
        c2x = _Ctx62(
            people=people, person=lambda sid: people.get(sid), names=lambda: names or {},
            route_name=lambda kind, aid: route_name(names, kind, aid), learned_points=learned62,
            established=lambda sid, day, level, t: bool(_sh("level", sid, day, level, t)),
            pair_weight=lambda a, b, t, kind: pairs.weight(a, b, t, kind) if pairs is not None else _ShFraction(1),
            pair_event=lambda a, b, t, kind: pairs.event(a, b, t, kind) if pairs is not None else None,
            pay=pay, award=award, funded=lambda payer, recv, t: _pg("funded", payer, recv, t),
            contracts_of=contracts_of, medal_times=medal_times, rp_on=lambda d: rp_on62(None, d),
            job_ok=lambda sid, d: bool(sid in people and rp_on62("jobs", d) and rp_tester_ok(c, people[sid])),
            drift_days=lambda sid, d: _pg("drift_days", sid, d), act=None,
            event_done=lambda ev: _pg("event_done", ev), legend=lambda rk: legend62(rk),
            crews=lambda: cbook if cbook is not None and not cbook.failed else None, local_day=local_day,
            week_of=week_of, counted=lambda x, z: counted62(x, z))
        c2book = _setup62("evo_challenges", lambda: _c2m.Book(c2s, c2x))

    def _c2(method, *a):
        """Every call into the C2 Book (10.5): never raises; a fault is counted by the Book (c2_health)."""
        if c2book is None:
            return None
        try:
            return getattr(c2book, method)(*a)
        except Exception as ex:         # noqa: BLE001
            c2book.fail(ex)
            return None
    # -- challenges 2.0 --

    # -- progression 2.0 --
    # P2 9.3 hook 2 (2026-12-20, 6.2): the Fold from the start on; before it nothing of P2 runs (R0, R1)
    PG = _load62("evo_progress", bool(blk62["progress"].get("start")))
    if "evo_progress" in need62 and not os.path.isfile(os.path.join(HERE, RP_WORLD62)):
        raise RuntimeError(f"career paused: {RP_WORLD62}")
    pg = None
    stops_memo = {}

    def job_stops(e):
        """P2 hook: the village names of an old rp_job (entries from 6.2 carry them) from rp_world_62.json."""
        jid = str(e.get("job_id") or "")
        if jid in stops_memo:
            return stops_memo[jid]
        out = None
        R = _rp_mod()
        if "world" not in stops_memo:
            stops_memo["world"] = _load(os.path.join(HERE, RP_WORLD62), None)
        world, sid = stops_memo["world"], e.get("sid")
        if R is not None and isinstance(world, dict) and isinstance(sid, str):
            job = R.job_by_id(world, c, jid, R.driver_key_for(private_key(sid)), routes=False)
            if isinstance(job, dict):
                out = sorted({str(x.get("village")) for x in [job.get("pickup")] + list(job.get("drops") or ())
                              if isinstance(x, dict) and x.get("village")})[:12]
        stops_memo[jid] = out
        return out

    if PG is not None and _setup62("evo_progress", lambda: PG.live(c, now_t)):
        pg = _setup62("evo_progress", lambda: PG.Fold(c, people, {
            "local_day": local_day, "est": est, "registered_ids": registered_ids,
            "resolve": lambda name: (_carm.resolve(cmap, sh, name) or {}).get("id", "") if cmap is not None else "",
            "fine_voided": lambda e: rp_void_of.get(e.get("sig")) in ("event", "warning"),
            "fake_plate": lambda sid, t: fake_at(sid, t), "job_stops": job_stops,
            "crews": cbook, "c2": c2book}))

    if c2book is not None:              # C2's ctx.act is P2's (None while P2 is absent: C2 then pays itself)
        c2x.act = act62 if pg is not None else None
    # -- progression 2.0 --

    # -- police2 --
    # 2.10 (2026-12-20, 6.2): the dated rows; po is None without a row (the output is then 6.1's byte for byte)
    _pom = _load62("evo_police2", bool(blk62["police2"].get("changes")))
    po = _setup62("evo_police2", lambda: _pom.settings(c)) if _pom is not None else None
    p2c = {"last": None}
    # -- police stops --
    stm = _load62("evo_stops", bool(_stops_rows(c)))     # None: no row, nothing of it
    # -- police stops --

    def police2_closing(t):
        """2.10 S: at each row's from where plates goes off, every fitted plate's price comes back (private)."""
        if po is None:
            return
        froms = _po("closing", po, p2c["last"], t) or ()
        p2c["last"] = t if p2c["last"] is None else max(p2c["last"], t)   # review police #1: never backwards
        for f in froms:
            fts = now_ts(f)
            for sid in sorted(people):
                p = people[sid]
                fk = p["fake"]
                if not fk:
                    continue
                pay(p, fts, f'fake plates closed: {_money(c, fk["price"])} back', "Police", _int(fk["price"]), 0,
                    public=False, real=None, src="refund")
                p["fake"] = None
                for sp in p["fake_spans"]:
                    if sp[2] is None:
                        sp[2] = f
    # -- police2 --

    # -- condition --
    cdm = _load62("evo_condition", "evo_condition" in need62)
    cdf = _setup62("evo_condition", lambda: cdm.Fold(
        c, lambda name: (_carm.resolve(cmap, sh, name) or {}).get("id", ""), car_at)) \
        if cdm is not None and pieces is not None and cmap is not None else None

    def _cd(method, *a):
        """Every call into evo_condition: None while it is off; a fault counts as a shared one, never raised."""
        if cdf is None:
            return None
        try:
            return getattr(cdf, method)(*a)
        except Exception:               # noqa: BLE001
            shared_errors[0] += 1
            return None
    # -- condition --

    # -- story --
    story = None
    if "evo_story" in need62:
        ST = _load62("evo_story", True)

        def story_stat(p, m):
            """A story goal's career total: stat() plus the job km, the licence points and the driving days."""
            if m == "job_km":
                return sum(w[2] for w in ((p.get("rp") or {}).get("week") or {}).values())
            if m == "licence_points":
                return rp_stat(p, "clean_licence")
            return len(p["days"]) if m == "drive_days" else stat(p, m)
        story = _setup62("evo_story", lambda: ST.Fold(c, story_stat, lambda p: (p.get("rp") or {}).get("cells") or ()))

    def story_do(ts, step):
        """Before an entry (step False) / after it: pay the chapters it finished. Never raises, never skips an entry."""
        try:
            if not step:
                return story.before(ts, people)
            for sid in sorted(touched):
                p = people[sid]
                rows = story.step(sid, p, ts) if p["name_ts"] else ()
                for o in rows:
                    if o["title"] and o["title"] not in p["titles"]:
                        p["titles"].append(o["title"])
                    pay(p, ts, f'Box 7, chapter {o["n"]} done: {o["name"]}', "Story", o["money"], o["xp"], public=False)
                    award(sid, "story Box 7", o["id"], ts, f'chapter {o["n"]} {o["name"]}', o["money"], o["xp"])
                if rows and (defs or chdefs):
                    ach_check(sid, ts)
        except Exception:               # noqa: BLE001
            shared_errors[0] += 1
    # -- story --

    # -- property --
    # 2026-12-22: houses, businesses, crew headquarters. None while off: nothing below changes a byte then
    prop = None
    if "evo_property" in need62:
        _prm = _load62("evo_property", True)
        prop = _setup62("evo_property", lambda: _prm.Book(
            c, people, crews, lambda p, ts, what, money, src: pay(p, ts, what, _prm.ROUTE, money, 0, public=False, src=src),
            lambda n: _money(c, n)))

    def _pr(method, *a):
        """Every call into the property book: None while it is off; a fault counts as a shared one, never raised."""
        if prop is None:
            return
        if method == "advance":         # an entry with a clock from the future never bills weeks that did not come yet
            a = (min(a[0], now_t),)
        elif method == "see":
            a = (a[0], min(a[1], now_t))
        try:
            getattr(prop, method)(*a)
        except Exception:               # noqa: BLE001
            shared_errors[0] += 1
    # -- property --

    # 2026-12-20 (6.2) 2.9: with every part off nothing in the loop reads an entry's own clock: skip parsing it
    # -- ring --
    _rm = _mod62("evo_ring") if isinstance(c.get("ring"), dict) else None
    ring = _rm.Book() if _rm is not None else None
    # -- ring --
    # -- speed rules --
    cruise = None                       # who cruised when (evo_speedrules.Windows); None = nobody ever did
    if any(isinstance(x, dict) and x.get("type") == "rp_cruise" for x in entries):
        srm = _rp_mod("evo_speedrules")
        if srm is None:                 # without it, cruise driving would be paid: pause like a missing 6.2 module
            raise RuntimeError("career paused: evo_speedrules")
        cruise = srm.windows_of(entries, _entry_ok, _rp_hit_epoch)
    # -- speed rules --
    live62 = cbook is not None or c2book is not None or po is not None or est is not None or pg is not None
    live62 = live62 or prop is not None         # -- property --
    seen, max_seq = set(), 0
    fold_ts = {"ts": ""}                # -- engine500 -- the last entry folded: a cruise line from before it changes the past
    # -- engine500 -- the whole state of the fold between two entries. What only ever looks at the day being folded or
    # later (paid today, driven today) goes in from that day on; what is made again from the config stays out.
    st_maps = {"people": people, "best": best, "top2": top2, "bets": bets, "open_bets": open_bets, "cdays": cdays,
               "last_seen": last_seen, "holder": holder, "wdefs": wdefs, "wlogs": wlogs, "wbase": wbase,
               "last_race": last_race, "last_drag": last_drag, "deals": deals, "sp_past": sp_past, "sp_cool": sp_cool,
               "club": club, "open_club": open_club, "backs": backs, "open_backs": open_backs, "crews": crews,
               "crew_apps": crew_apps, "convoys": rp_fold_state["convoys"], "bj": rp_badge_memo["jobs"],
               "bm": rp_badge_memo["map"], "sp_gf": sp_gf, "voids": rp_void_of, "ask_ev": asked[0], "ask_car": asked[1],
               "p2c": p2c, "fold_ts": fold_ts}
    st_days = {"route": paid_route, "pb": paid_pb, "rec": paid_rec, "races": paid_races, "drag": paid_drag,
               "drag_vs": paid_drag_vs, "club": paid_club_bonus, "log": daylog, "sp_day": sp_day}     # (..., day) -> n
    st_sets = {"touched": touched, "pending": crew_pending, "fined": rp_fold_state["fined"]}
    st_lists = {"recent": recent, "club_results": club_results, "back_results": back_results, "befores": sp_befores,
                "spots": rp_fold_state["spots"], "errors": shared_errors}
    st_objs = {"est": (est, ("_r", "_day_of")), "pairs": (pairs, ("_r",)), "crews": (cbook, ("s", "crews", "people", "ctx")),
               "c2": (c2book, ("s", "x", "_sorted")),
               "pg": (pg, ("c", "people", "h", "est", "_dayf", "P")), "pieces": (pieces, ()),
               # the features of 22/12: only what the lines made; rules, callbacks and the career's own dicts stay out.
               # cruise is not here: it is made from all lines every time, blocks() sees to a late one
               "fday": (fday, ("st",)), "cdf": (cdf, ("c", "resolve", "car_at", "_from", "_r")), "ring": (ring, ()),
               "story": (story, ("c", "start", "_stat", "_cells")), "prop": (prop, ("x",))}

    def state_get():
        if set(rp_fold_state) - CKPT_FOLD_KEYS or set(rp_badge_memo) - CKPT_BADGE_KEYS:
            raise RuntimeError("state no checkpoint knows of")
        lo = min(cur_day, today)
        st = {"maps": st_maps, "days": {k: {x: n for x, n in d.items() if x[-1] >= lo} for k, d in st_days.items()},
              "signs": {x: n for x, n in sp_signs.items() if x[1] >= week_of(lo)} if lo else {}, "sets": st_sets,
              "lists": st_lists, "events": rp_fold_state["events"].d, "counted": rp_badge_memo["counted"] is not None,
              "objs": {k: None if o is None else {a: v for a, v in vars(o).items() if a not in skip}
                       for k, (o, skip) in st_objs.items()},
              "one": (medal_auto, medal_today, skipped, max_ledger_ts, max_seq, cur_day, cur_week, cur_week_end, cur_late,
                      exp_at[0])}
        return st, cur_day, (*({s: sorted(v) for s, v in d.items()} for d in asked), fold_ts["ts"])

    def state_set(st):
        nonlocal medal_auto, medal_today, skipped, max_ledger_ts, max_seq, cur_day, cur_week, cur_week_end, cur_late
        for k, (o, _skip) in st_objs.items():
            if (o is None) != (st["objs"][k] is None):
                raise RuntimeError(f"checkpoint: {k}")
            if o is not None:
                vars(o).update(st["objs"][k])
        for mine, got in ((st_maps, st["maps"]), (st_days, st["days"]), (st_sets, st["sets"])):
            for k, d in mine.items():
                d.clear()
                d.update(got[k])
        for k, d in st_lists.items():
            d[:] = st["lists"][k]
        sp_signs.clear()
        sp_signs.update(st["signs"])
        R = _rp_mod()
        for p in people.values():       # the licences and the P2 states: plain rows in the file
            lic = (p.get("rp") or {}).get("lic")
            if lic is not None:
                p["rp"]["lic"] = q = R.Licence.__new__(R.Licence)
                vars(q).update(lic.v)
                q.r = rp_rules(lic.day)
        if pg is not None:
            for sid, d in pg.D.items():
                pg.D[sid] = q = PG._Drv.__new__(PG._Drv)
                for a, v in d.v.items():
                    setattr(q, a, v)
        ev = rp_fold_state["events"]    # so far only the events of the new lines
        new, ev.d, ev.top = ev.d, st["events"], {}
        for sid, lst in new.items():
            ev.d[sid] = sorted(ev.d.get(sid, []) + lst)
        if pieces is not None:
            pieces.add(ck.new, _t_of, _entry_ok)
        if st["counted"]:
            rp_badge_memo["counted"] = rp_counted(c)
        (medal_auto, medal_today, skipped, max_ledger_ts, max_seq, cur_day, cur_week, cur_week_end, cur_late,
         exp_at[0]) = st["one"]
        skipped += ck.skipped
        seen.update(ck.seen_sigs())

    if ck is not None and ck.state is not None:
        state_set(ck.state)
    # -- engine500 --
    for e in ck.walk(state_get) if ck is not None else sorted(entries, key=lambda x: (str(x.get("ts") or ""), _int(x.get("seq")), str(x.get("sig") or ""))
                    if isinstance(x, dict) else ("", 0, "")):
        if not _entry_ok(e):
            skipped += 1
            if ck is not None:
                ck.damaged()
            continue
        max_seq = max(max_seq, _int(e.get("seq")))
        sig = e.get("sig")
        if sig in seen:
            continue
        seen.add(sig)
        fold_ts["ts"] = e["ts"][:19]    # -- engine500 --
        typ = e.get("type")             # 2026-12-20 (6.2) 2.1: the 6.2 ledger kinds count for max_ledger_ts too
        if typ in LEDGER_ACTIONS or typ in RP_KINDS or typ in CAR_KINDS or typ in P2_KINDS or typ == "admin_money":
            max_ledger_ts = max(max_ledger_ts, e["ts"][:19])
        if typ == "rp_tp":              # 6.1 (2026-12-20): teleports only name routes (learn_route_names): no fold at all
            continue
        # -- speed rules --
        if typ == "rp_cruise":
            continue
        if cruise is not None and typ in ("run", "race", "drag", "rp_job", "rp_course"):
            t_e = _epoch(e["ts"])
            e = cruise.strip(e, t_e if typ in ("run", "race", "drag") else _rp_hit_epoch(e),
                             _epoch(race_start(e)) if typ == "race" else t_e)
            if e is None:               # driven while cruising: no pay and no progress
                continue
        # -- speed rules --
        gf_snap(str(e["ts"])[:19])      # issue 3: grandfathering snapshots before this entry
        tt = _t_of(e) if live62 else None   # 2026-12-20 (6.2) 2.7: the canonical loop (every hook is a no-op while off)
        cur62["t"], cur62["day"] = tt, e["ts"][:10]
        crew2("advance", tt)            # crews2 hook 3: before the entry and outside its try; never raises
        if story is not None:           # -- story --
            story_do(e["ts"], False)
        try:
            _c2("advance", tt)          # C2: before fold, after crews2 (C2 X21)
            police2_closing(tt)         # 2.10 S: the plates-off refunds at each row's from
            _pr("advance", tt)          # -- property --
            fold(e)
            # -- condition --
            if cdf is not None:
                _cd("see", e, people.get(e.get("sid")), tt)
            # -- condition --
            _pr("see", e, tt)           # -- property --
            if crew_pending:            # crews: open applications may pass (or run out) with any entry
                crew_tick(e["ts"], _t_of(e))
                if crew_badges:         # 6.1: a "crew" badge for whoever the entry test just let in, at this entry
                    for sid in sorted(s2 for s2 in touched if people[s2]["crew"]):
                        ach_check(sid, e["ts"])
            if est is not None:         # 6.2 shared: never raises (K49)
                _sh("see", e, tt, due_of(e), day_of(e))
            crew2("seen", e)            # K28: inside the try
            _c2("seen", e)
            # -- progression 2.0 --
            if pg is not None:          # P2 hook 13: the realism and scene pays decided by this entry
                paid = []
                for o in _pg("see", e, day_of(e), people.get(e.get("sid"))) or []:
                    pay(person(o["sid"]), e["ts"], o["what"], o["route"], o["money"], o["xp"],
                        public=False, real=o.get("real"), src=o["src"])
                    paid.append(o["sid"])
                _pg("expire", tt)
            else:
                paid = ()
            # -- progression 2.0 --
            if paid or cbook is not None or c2book is not None:
                for sid in sorted(set(paid) | set(crew2("drain_changed") or ()) | set(_c2("drain_changed") or ())):
                    if sid in people:   # K50: top-up XP and the books' facts stamp at this entry
                        ach_check(sid, e["ts"])
            if story is not None:       # -- story --
                story_do(e["ts"], True)
        except (KeyError, TypeError, ValueError, AttributeError):   # last resort: count it, keep every other wallet
            skipped += 1
    if story is not None:               # -- story --: open for everybody when nothing came in since the start
        story_do(now_ts(now), False)
    rp_fold_state["end"] = True         # 6.0: roleplay crew stats read "now" from here on
    cur62["t"], cur62["day"] = now_t, today     # 2026-12-20 (6.2) 2.7: the books catch up with the clock
    crew2("advance", now_t)
    _c2("advance", now_t)
    police2_closing(now_t)
    _pr("advance", now_t)               # -- property --
    expire(now)
    if crew_pending:
        touched.clear()
        crew_tick(now_ts(now), now)
        if crew_badges:                 # 6.1: ... or by the clock alone (a stat that recovers with time)
            for sid in sorted(s2 for s2 in touched if people[s2]["crew"]):
                ach_check(sid, now_ts(now))
    if pg is not None:                  # review progression #1: realism decided by the clock-only steps above
        for o in _pg("see", None, today, None) or []:
            if o.get("sid") in people:
                pay(person(o["sid"]), now_ts(now), o["what"], o["route"], o["money"], o["xp"],
                    public=False, real=o.get("real"), src=o["src"])
    snap(today)                         # no-op when today was taken on the way; else every entry is before today
    if mr["enabled"] and medal_today is None:
        medal_today = auto_times(best, mr)
    gf_snap(now_ts(now))
    settle_to(this_week)                # deal weeks that ended since the last entry (the clock alone settles them)
    for sid in sorted(deals):           # issue 3: this week's P2 term counts so far
        sp_fill(sid, deals[sid], float(now))
    wsnap(this_week)
    wk_on, sp_on = weekly_on(c, this_week), book(this_week)["on"]
    since = (datetime.date.fromtimestamp(now) - datetime.timedelta(days=1)).isoformat()
    names_of = {a["id"]: a["name"] for a in defs}
    deadlines = [(b["offered_t"] + offer_s) if b["state"] == "offered" else (b["accepted_t"] + window_s)
                 for b in open_bets.values()] + [x["entered_t"] + x["window_s"] for x in open_club.values()] \
        + [b["placed_t"] + b["window_s"] for b in open_backs.values()]
    if rp_fold_state["fined"]:          # 6.0: the next moment a wanted level fades re-exports (no minute-by-minute)
        nxt = rp_wanted_next(people, rp_fold_state["fined"], rp_rules(today), now)
        if nxt is not None:
            deadlines.append(nxt)
    # -- stars --
    if isinstance(c.get("stars"), dict):
        ST = _mod62("evo_stars")
        nxt = ST.starts_at(c, now) if ST is not None else None
        if nxt is not None:
            deadlines.append(nxt)
    # -- stars --
    # -- crews 2.0 --
    nd = crew2("next_due", now)         # crews2 hook 8: trial ends, event starts, dormancy (never a future row's from)
    if nd:
        deadlines.append(nd)
    # -- crews 2.0 --
    # -- challenges 2.0 --
    if c2book is not None:              # C2: row closes, accept deadlines, starts and decisions (K45)
        deadlines.extend(d for d in (_c2("deadlines", now) or ()) if isinstance(d, (int, float)) and d > 0)
    # -- challenges 2.0 --
    # -- story --
    st_at = _story_start(c)             # the exports show the first chapter from the start on
    if st_at is not None and st_at > now_t:
        deadlines.append(st_at)
    # -- story --

    drivers = []
    for sid, p in people.items():
        if not p["name_ts"]:            # only ever named as a bet target: no career yet
            continue
        cur, nxt = rank_of(p["xp"])
        pub = [i for i in p["ach"] if i not in ach_police]  # 6.1 r3 (D8b): this row is public (private_doc counts all)
        drivers.append({"sid": sid, "driver": p["driver"], "rank": cur[1], "xp": p["xp"],
                        "next_rank": nxt[1] if nxt else None, "next_xp": nxt[0] if nxt else None,
                        "money": p["money"], "finishes": p["finishes"], "routes": len(p["routes"]), "pbs": p["pbs"],
                        "records": p["records"], "races": p["races"], "wins": p["wins"], "drag_wins": p["drag_wins"],
                        "cars": len(p["cars"]) + len(p["impounded"]),     # 6.2 K32: an impounded car still counts
                        "title": tnames.get(p["title"], ""), "last": p["last"],
                        "contracts": p["contracts"],
                        "badges": len(pub), "badge_latest": [names_of.get(i, i) for i in pub[::-1][:3]]})
        if mr["enabled"]:               # routes whose best medal is gold / silver / bronze
            tiers = [r["tier"] for r in p["medals"].values()]
            drivers[-1]["medals"] = {t: tiers.count(i + 1) for i, t in enumerate(MEDAL_TIERS)}
        if chdefs:                      # story: chapters done, the current one and how many of its goals are met
            cur_ch = chdefs[p["chapter_n"]] if p["chapter_n"] < len(chdefs) else None
            drivers[-1].update(chapter_n=p["chapter_n"], chapters_total=len(chdefs), chapter=cur_ch["name"] if cur_ch else "",
                               chapter_goals={"done": sum(stat(p, g["metric"]) >= g["target"] for g in cur_ch["goals"]),
                                              "of": len(cur_ch["goals"])} if cur_ch else {"done": 0, "of": 0})
        if wk_on:                       # public, for the board and the drift app's card (no Steam IDs)
            lg = wlogs.get((sid, this_week)) or weekly_log()
            drivers[-1]["weekly"] = p["weekly"]
            drivers[-1]["weekly_now"] = {"done": [k["slot"] for k in wdefs.get(this_week) or () if sid in k["done"]],
                                         "progress": [min(k["count"], weekly_progress(k, lg)) for k in wdefs.get(this_week) or ()]}
        if cs["enabled"]:               # crews: the crew's name and tag on the board
            cr = crews.get(p["crew"])
            drivers[-1]["crew"], drivers[-1]["crew_tag"] = (cr["name"], cr["tag"]) if cr else ("", "")
        if sp_on:
            d = deals.get(sid)
            drivers[-1]["sponsor"] = d["name"] if d else ""
            if d:
                deal = _deal_terms(book(this_week)["deals"].get(d["id"]), d)
                drivers[-1]["sponsor_weeks"] = d["paid_weeks"]
                drivers[-1]["sponsor_terms"] = ([{k: x[k] for k in ("term", "have", "need", "ok")}
                                                 for x in sponsor_status(c, deal, d["cnt"], p["cars"])] if deal else [])
    drivers.sort(key=lambda d: (-d["xp"], -d["money"], d["driver"].lower()))
    result = {"drivers": drivers, "recent": recent[-KEEP_RECENT:][::-1], "people": people, "bets": bets, "rank_of": rank_of,
            "max_seq": max_seq, "max_ledger_ts": max_ledger_ts, "skipped": skipped,
            "next_clock": int(min(deadlines)) + 1 if deadlines else None,
            "contracts": {"date": today, "ends_epoch": day_end_epoch(today), "items": cdays.get(today) or []},
            "contracts_log": {sid: v for (sid, d), v in daylog.items() if d == today},
            "ach_defs": defs, "ach_value": lambda sid, a: ach_value(people[sid], a, since),
            "medal_rules": mr, "medal_today": medal_today or {}, "best": best, "today": today, "names": names or {},
            "ch_defs": chdefs, "ch_stat": lambda sid, m: stat(people[sid], m), "voucher": vr,
            "weekly": {"on": wk_on, "week": this_week, "label": week_label(this_week), "ends_epoch": week_end_epoch(this_week),
                       "items": wdefs.get(this_week) or []},
            "weekly_log": {sid: v for (sid, w), v in wlogs.items() if w == this_week},
            "rp_spots": rp_fold_state["spots"],
            "cruise": cruise,                                   # -- speed rules -- never exported as it is
            "now": now, "sp_book": book(this_week), "deals": deals, "sp_past": sp_past, "sp_cool": sp_cool, "sp_gf": sp_gf,
            "sp_signs": {sid: n for (sid, w), n in sp_signs.items() if w == this_week},
            "club": club, "club_results": club_results, "backs": backs, "back_results": back_results, "back_cfg": bk,
            "club_bonus_today": {sid: n for (sid, d), n in paid_club_bonus.items() if d == today},
            "crews": crews, "crew_apps": crew_apps, "crew_cfg": cs, "crew_req": crew_req_check, "crew_passes": crew_passes,
            "crew_bench": crew_bench}
    # 2026-12-20 (6.2) 2.7 step 8: the 6.2 result keys (operational; no result key reaches a player export as it is)
    _pg("finish", result, now)          # P2 hook 16: result["progress"] (no key before the start)
    if pg is not None:
        result["pg_health"] = {"errors": pg.errors(), "warnings": list(pg.P.get("warn") or [])}
    result["crew_book"] = cbook if cbook is not None and not cbook.failed else None
    # -- condition --
    if cdf is not None:
        result["condition"] = cdf
    # -- condition --
    if crews2_lost or (cbook is not None and cbook.failed):
        result["degraded"] = "crews"
        result["degraded_why"] = "evo_crews.py missing or broken" if crews2_lost else str(cbook.error or "")[:200]
    result["c2_book"] = c2book
    if c2book is not None:
        h = _c2("health") or {}
        result["c2_health"] = {"faults": _int(h.get("faults")), "ignored": _int(h.get("ignored")),
                               "warnings": list(h.get("warnings") or [])}
    if pieces is not None and rrules is not None and rrules["enabled"]:
        try:                            # CARS 2.4.5: the app names no dealer car matches (cars_unknown.json)
            seen_names = pieces.names()
            result["cars_unknown"] = _carm.unknown_rows(
                {n: v for n, v in seen_names.items() if _carm.resolve(cmap, sh, n) is None}, sh)
        except Exception:               # noqa: BLE001
            shared_errors[0] += 1
    # -- first day --
    if fday is not None:
        result["first_day"] = fday
    # -- first day --
    # -- story --
    if story is not None:
        result["story"] = lambda sid: story.private(sid, people[sid])
    # -- story --
    # -- ring --
    if ring is not None:
        result["ring_book"] = ring
    # -- ring --
    # -- property --
    if prop is not None:
        result["property"] = prop
    # -- property --
    # -- showcase --
    if (c.get("showcase") or {}).get("enabled") is True:       # driver pages (2026-12-22): who has one, their km
        try:
            scm, cm = _mod62("evo_showcase"), _mod62("evo_cars")
            result["showcase"] = scm.state(entries, lambda t: week_of(local_day(t)), cm.clean_piece if cm else None)
        except Exception as ex:         # noqa: BLE001 - no pages, never a career fault
            result.pop("showcase", None)
            print(f"career: driver pages left out: {type(ex).__name__}: {ex}"[:300])
    # -- showcase --
    result["mods"] = _mod62_shas()
    result["shared_errors"] = shared_errors[0]
    return result



def rules(c):
    cur = c.get("currency", "EUR")
    f = c["finish"]
    d = c.get("drag_win") or {}
    pb, rec = c["personal_best"], c["route_record"]
    cap_pb, cap_rec = _int(pb.get("paid_per_route_per_day"), 6), _int(rec.get("paid_per_route_per_day"), 1)
    min_fin = max(1, _int(c.get("race_min_finishers"), 2))
    return {"currency": cur, "routes_total": _int(c.get("routes_total"), 17),
            "ranks": [{"xp": _int(r[0]), "name": str(r[1])} for r in sorted(c["ranks"], key=lambda r: _int(r[0]))],
            "earn": [
                {"what": "Finish a free-roam route (Time Attack, sprint or race)", "money": _int(f["money"]), "xp": _int(f["xp"]),
                 "note": f'{_int(f.get("paid_per_route_per_day"), 5)}x per route per day'},
                {"what": "First finish of a route", "money": _int(c["new_route"]["money"]), "xp": _int(c["new_route"]["xp"]), "note": "once per route"},
                {"what": "Personal best on a route", "money": _int(pb["money"]), "xp": _int(pb["xp"]),
                 "note": f"{cap_pb}x per route per day"},
                {"what": "Take a route record from someone else", "money": _int(rec["money"]), "xp": _int(rec["xp"]),
                 "note": f"{cap_rec}x per route per day"},
                {"what": "Win a race against other players", "money": _int(c["race_win"]["money"]), "xp": _int(c["race_win"]["xp"]),
                 "note": f"{min_fin} drivers must finish" if min_fin > 1 else ""},
                {"what": "Each driver you beat in a race", "money": _int(c["race_per_driver_beaten"]["money"]),
                 "xp": _int(c["race_per_driver_beaten"]["xp"]), "note": f'{_int(c.get("races_paid_per_day"), 10)} paid races per day'},
                {"what": "Win a drag duel in the drift & drag app", "money": _int(d.get("money")), "xp": _int(d.get("xp")),
                 "note": f'{_int(c.get("drag_paid_per_day"), 5)} paid per day'},
            ] + earn_extra(c)}


def earn_extra(c):
    """2026-12-16 (chapters-medals): "How to earn" rows for medals and story chapters, only when they are on."""
    out, mr = [], medal_rules(c)
    if mr["enabled"]:
        for i, t in enumerate(MEDAL_TIERS):
            out.append({"what": f"{t.title()} medal time on a route", "money": mr["pay"][t][0], "xp": mr["pay"][t][1],
                        "note": "once per route" + (": a straight " + t + " also pays the medals below it" if i else "")})
    defs = chapter_defs(c, {"medals": mr["enabled"], "contracts": bool(contract_rules(c, local_day()).get("enabled"))})
    if defs:
        out.append({"what": f"Story chapters ({len(defs)}), in order", "money": sum(d["money"] for d in defs),
                    "xp": sum(d["xp"] for d in defs), "note": "once each: " + ", ".join(d["name"] for d in defs)[:120]})
    return out


def ach_catalog(result):
    """Public list: every visible achievement with how many drivers have it; a hidden one only once somebody
    earned it (name only, no condition). -> (list, hidden ones nobody has yet)."""
    defs = result.get("ach_defs") or []
    by = {a["id"]: 0 for a in defs}
    for d in result["drivers"]:
        for aid in result["people"][d["sid"]]["ach"]:
            if aid in by:
                by[aid] += 1
    out, left = [], 0
    for a in defs:
        if a["hidden"] and not by[a["id"]]:
            left += 1
            continue
        out.append({"id": a["id"], "name": a["name"], "desc": "" if a["hidden"] else a["desc"], "group": a["group"],
                    "money": a["money"], "xp": a["xp"], "hidden": a["hidden"], "earned_by": by[a["id"]]})
    return out, left


def export_doc(result, c, server=""):
    """What the website gets: no Steam IDs."""
    drivers = [{k: v for k, v in d.items() if k != "sid"} for d in result["drivers"]]
    for i, d in enumerate(drivers):
        d["pos"] = i + 1
    doc = {"updated": time.strftime("%Y-%m-%dT%H:%M:%S"), "server": server, **rules(c),
           "drivers": drivers, "recent": result["recent"], "contracts": contracts_public(result),
           "next_clock": result.get("next_clock")}
    if result.get("ach_defs"):
        doc["achievements"], doc["achievements_hidden"] = ach_catalog(result)
        doc["achievements_total"] = len(result["ach_defs"])
    if (result.get("medal_rules") or {}).get("enabled"):
        doc["medals"] = medals_public(result)
    if result.get("ch_defs"):
        doc["chapters"] = chapters_public(result)
    if (result.get("weekly") or {}).get("on"):
        doc["weekly"] = weekly_public(result)
    if (result.get("sp_book") or {}).get("on"):
        doc["sponsors"] = sponsors_public(result, c)
    club = club_public(result, c)
    if club:
        doc["club"] = club
    crews = crews_public(result, c)
    if crews:
        doc["crews"] = crews
    backs = backs_public(result, c)
    if backs:
        doc["backs"] = backs
    if rp_on(c, day=result.get("today")):     # 6.0: nothing of this while roleplay is off (byte-identical)
        rpx = rp_exports(result, c)
        for d, src in zip(drivers, result["drivers"]):
            card = rpx["public"].get(src["sid"])
            if card:
                d["roleplay"] = card
                if card["cells"]:                     # the rank table's own map % column (server.py _evo_driver_rp)
                    d["map_pct"], d["map_title"] = card["map_pct"], card["map_title"]
        doc["roleplay"] = rpx["rules"]
        if rpx.get("stars"):                      # -- stars -- the guide's switch and prices
            doc["stars"] = rpx["stars"]
        if rpx["explorers"] is not None:
            doc["explorers"] = rpx["explorers"]
        if rpx["jobs"] is not None:
            doc["jobs"] = rpx["jobs"]
    now = result.get("now")
    # -- challenges 2.0 --
    c2b = result.get("c2_book")
    if c2b is not None:                    # C2 10.5 hook 16 (None while C2 is not live: the 6.1 bytes)
        try:
            ch = c2b.public(result, now)
        except Exception as ex:            # noqa: BLE001 - a Book fault leaves the key out
            c2b.fail(ex)
            ch = None
        if ch is not None:
            doc["challenges"] = ch
    # -- challenges 2.0 --
    # -- progression 2.0 --
    if "progress" in result:               # P2 hook 20: from step B (scenes) on; the module decides
        PG = _mod62("evo_progress")
        if PG is not None:
            pd = PG.public_doc(result, c, now)
            if pd is not None:
                doc["progress"] = pd
                for d, src in zip(drivers, result["drivers"]):
                    sc = PG.public_card(result, c, src["sid"])
                    if sc:
                        d["scenes"] = sc
    # -- progression 2.0 --
    # -- ring --
    if result.get("ring_book") is not None and now is not None:
        rd, rg = None, _mod62("evo_ring")
        try:
            rd = rg.public_doc(result["ring_book"], c, now, local_day(now), [(k, v["name"]) for k, v in shop(c)["classes"].items()],
                           lambda s: (result["people"].get(s) or {}).get("name_ts") and result["people"][s]["driver"]) if rg else None
        except Exception as ex:         # noqa: BLE001 - the career board goes on without the ring
            print(f"career: ring block left out: {type(ex).__name__}")
        if rd is not None:
            doc["ring"] = rd
    # -- ring --
    # -- police2 public switches -- 2026-12-20: the guide shows its police parts from career.police2 {warning, plates}
    pb2 = c.get("police2") if isinstance(c.get("police2"), dict) else {}
    if pb2.get("changes") and now is not None:
        pom2 = _mod62("evo_police2")
        ps2 = pom2.settings(c) if pom2 is not None else None
        if ps2 is not None:
            r2 = pom2.at(ps2, now)
            doc["police2"] = {"warning": r2.get("warning") is True, "plates": r2.get("plates") is True}
    # -- missions --
    msr = _missions_at(c, result.get("today") or local_day(now))
    msp = _mod62("evo_missions").public(msr) if msr is not None else None
    if msp is not None:
        doc["missions"] = msp
    # -- missions --
    # -- property --
    if result.get("property") is not None:  # what is taken, and the places whose owner shows them (names only)
        try:
            pr = result["property"].public(c, float(result.get("now") or time.time()))
        except Exception as ex:         # noqa: BLE001 - never without the rest of the export
            pr = None
            print(f"career: property left out of the export: {ex!r}"[:300])
        if pr is not None:
            doc["property"] = pr
    # -- property --
    # -- showcase --
    if "showcase" in result:               # only the switch: the pages are in evo_private.json
        doc["showcase"] = {"on": True}
    # -- showcase --
    return doc


# ---------------------------------------------------------------- crews exports (the owner 2026-12-17)
def _crew_reqs(result, c, cr, sid=None):
    """A crew's requirements in words with today's benchmark; with sid also whether that driver meets each one."""
    out = []
    for r in filter(None, map(crew_req_parse, cr["reqs"])):
        row = {"code": r["code"], "type": r["type"], "text": crew_req_text(r, result.get("names"), c)}
        if r["type"] == "time":
            b = result["crew_bench"](cr, r["route"])
            row.update(route=route_name(result.get("names"), r["kind"], r["aid"]), bench_ms=b, bench=laptime(b) if b else "")
        if sid is not None:
            ok, have, need = result["crew_req"](cr, r, sid)
            row["ok"] = bool(ok)
            if r["type"] == "time":
                row.update(have_ms=have, have=laptime(have) if have else "")
            else:
                row.update(have=_int(have), need=_int(need))
        out.append(row)
    return out


def crews_public(result, c):
    """career_board.json "crews": every crew with its leader, members (names), mode and requirements. No Steam IDs."""
    cs = result.get("crew_cfg") or crew_settings(c)
    if not cs["enabled"]:
        return None
    people, rows = result["people"], []
    for cr in (result.get("crews") or {}).values():
        if cr["closed"]:
            continue
        mem = list(cr["members"])
        rows.append({"id": cr["id"], "name": cr["name"], "tag": cr["tag"], "leader": people[cr["owner"]]["driver"],
                     "founded": cr["founded"], "mode": cr["mode"], "gate": cr["gate"],
                     "members": [people[s]["driver"] for s in mem], "size": len(mem), "max": cs["max_members"],
                     "xp": sum(people[s]["xp"] for s in mem), "reqs": _crew_reqs(result, c, cr)})
        if rp_on(c, "jobs", day=result.get("today")) and not rp_testers(c):      # 6.0 section 5b: the crew's jobs
            rows[-1]["crew_jobs_week"] = rp_crew_jobs_week(result, mem)
    rows.sort(key=lambda r: (-r["xp"], r["name"].lower()))
    cb = _crew2_live(result)                # -- crews 2.0 -- E4 (crews2 F2 hook 12): None = the 6.1 output
    if cb is not None:
        t2, crews = result["now"], result.get("crews") or {}
        for r in rows:
            r["v2"] = cb.public_v2(crews[r["id"]], t2)
        if (cb.rules_v2(t2) or {}).get("rep"):      # the list by Rep when rep is on, else the 1.0 order
            rows.sort(key=lambda r: cb.order_key(crews[r["id"]], t2))
        rows = rows[:CREW2_LIST]
    names = result.get("names")
    routes = sorted(({"key": k, "name": route_name(names, *k.split(":", 1)), "kind": k.split(":", 1)[0]}
                     for k, board in (result.get("best") or {}).items() if board and CREW_REQ_RE.match("time:" + k)),
                    key=lambda r: (r["name"].lower(), r["key"]))
    return {"rules": {"max_members": cs["max_members"], "create_fee": cs["create_fee"],
                      **({"v2": cb.rules_v2(result["now"])} if cb is not None else {}),
                      "max_requirements": cs["max_requirements"], "apply_days": cs["apply_s"] // 86400,
                      "invite_hours": cs["invite_s"] // 3600, "stats": [{"id": m, "unit": CH_UNITS.get(m, m)} for m in CREW_STATS]
                      + ([{"id": m, "unit": RP_CREW_UNITS[m]} for m in RP_CREW_STATS]
                         if rp_on(c, day=result.get("today")) and not rp_testers(c) else []),
                      "routes": routes[:100]},     # what a time test can use: routes somebody has a time on
            "list": rows, **_crew2_board(result, cb)}


# -- crews 2.0 --
CREW2_LIST = 200                        # 2026-12-20 (6.2) crews2 E4: list rows (the server.py cap)


def _crew2_live(result):
    """2026-12-20 (6.2) crews2 F2 hook 12: the crews 2.0 book while its enabled switch is on at now, else None (then
    crews_public and crews_private give exactly their 6.1 output)."""
    cb = result.get("crew_book")
    if cb is None or getattr(cb, "failed", False):
        return None
    try:
        return cb if (cb.rules_v2(result.get("now")) or {}).get("on") else None
    except Exception:                   # noqa: BLE001 - a book fault: the 6.1 exports
        return None


def _crew2_board(result, cb):
    """The new top-level keys of the public crews block: cotm, pages (E4). {} without the book."""
    if cb is None:
        return {}
    t = result["now"]
    out = dict(cb.board_extra(t) or {})
    pages = cb.pages_doc(t)
    if pages:
        out["pages"] = pages
    return out
# -- crews 2.0 --


def crews_private(result, c, sid):
    """The own page's "crew" block: my crew (the leader also sees open invites and who is applying), my application
    with my progress per requirement, invites to me, and the crew finder (what joining each crew takes for me)."""
    cs = result.get("crew_cfg") or crew_settings(c)
    if not cs["enabled"]:
        return None
    people, crews, apps, t_now = result["people"], result.get("crews") or {}, result.get("crew_apps") or {}, result["now"]
    p = people[sid]
    out = {"mine": None, "application": None, "invites": [], "finder": []}
    cb = _crew2_live(result)                # -- crews 2.0 -- None = the 6.1 block
    mine = crews.get(p["crew"])
    if mine:
        lead = mine["owner"] == sid
        out["mine"] = {"id": mine["id"], "name": mine["name"], "tag": mine["tag"], "lead": lead,
                       "leader": people[mine["owner"]]["driver"], "founded": mine["founded"], "mode": mine["mode"],
                       "gate": mine["gate"], "max": cs["max_members"], "size": len(mine["members"]),
                       "reqs": _crew_reqs(result, c, mine),
                       "members": [{"driver": people[s]["driver"], "since": at, "leader": s == mine["owner"],
                                    "xp": people[s]["xp"]} for s, at in mine["members"].items()]}
        if rp_on(c, "jobs", day=result.get("today")) and not rp_testers(c):      # 6.0 section 5b
            out["mine"]["crew_jobs_week"] = rp_crew_jobs_week(result, mine["members"])
        if lead:
            out["mine"]["invited"] = [{"driver": people[s]["driver"], "until": now_ts(i["t"] + cs["invite_s"])}
                                      for s, i in mine["invites"].items() if t_now - i["t"] <= cs["invite_s"]]
            out["mine"]["applying"] = [{"driver": people[s]["driver"], "since": a["at"], "until": now_ts(a["t"] + cs["apply_s"])}
                                       for s, a in apps.items() if a["state"] == "pending" and a["crew"] == mine["id"]]
        if cb is not None:                  # -- crews 2.0 -- E4: mine.v2, the members' v2 keys
            out["mine"]["v2"] = cb.private_v2(mine, sid, t_now)
            for row, s2 in zip(out["mine"]["members"], mine["members"]):
                row.update(cb.member_info(mine, s2, t_now))
    a = apps.get(sid)
    if a and (a["state"] == "pending" or (a["ended"] and t_now - _epoch(a["ended"]) < 86400)):
        cr = crews.get(a["crew"])
        if cr:
            out["application"] = {"crew": cr["id"], "name": cr["name"], "state": a["state"], "since": a["at"],
                                  "until": now_ts(a["t"] + cs["apply_s"]), "ended": a["ended"], "gate": cr["gate"],
                                  "full": len(cr["members"]) >= cs["max_members"],
                                  "reqs": _crew_reqs(result, c, cr, sid) if not cr["closed"] else []}
    for cr in crews.values():
        i = cr["invites"].get(sid)
        if not cr["closed"] and i and t_now - i["t"] <= cs["invite_s"] and cr["id"] != p["crew"]:
            out["invites"].append({"crew": cr["id"], "name": cr["name"], "tag": cr["tag"], "from": people[i["from"]]["driver"],
                                   "until": now_ts(i["t"] + cs["invite_s"])})
    live = sorted((cr for cr in crews.values() if not cr["closed"] and cr["id"] != p["crew"]),
                  key=lambda cr: (-sum(people[s]["xp"] for s in cr["members"]), cr["name"].lower()))
    if cb is not None:                      # -- crews 2.0 -- E4: no dormant crew; by Rep, then open seats
        live = [cr for cr in live if cb.in_finder(cr, t_now)]
        if (cb.rules_v2(t_now) or {}).get("rep"):
            live.sort(key=lambda cr: (cb.order_key(cr, t_now)[:2], len(cr["members"]), cb.order_key(cr, t_now)[2:]))
    for cr in live[:CREW_FINDER]:
        i = cr["invites"].get(sid)
        invited = bool(i and t_now - i["t"] <= cs["invite_s"])
        full = len(cr["members"]) >= cs["max_members"]
        if invited or cr["mode"] == "open":
            can = "full" if full else "join"
        elif sid in cr["kicked"] or cr["mode"] == "invite":
            can = "invite_only"
        else:
            can = "join" if (not full and result["crew_passes"](cr, sid)) else "apply"
        if cb is not None:                  # -- crews 2.0 -- the 1.0 keys stay (old apps), can from the book
            can = cb.finder_can(cr, sid, t_now, can) or can
        out["finder"].append({"id": cr["id"], "name": cr["name"], "tag": cr["tag"], "leader": people[cr["owner"]]["driver"],
                              "size": len(cr["members"]), "max": cs["max_members"], "mode": cr["mode"], "gate": cr["gate"],
                              "invited": invited, "can": can,
                              "reqs": _crew_reqs(result, c, cr, sid) if cr["mode"] == "test" else []})
    if cb is not None:                      # -- crews 2.0 -- E4: my crew_pref values
        out["pref"] = cb.pref(sid)
    return out


# ---------------------------------------------------------------- medals + chapters exports (approved by the owner 2026-12-16)
def _medal_routes(result):
    """Every route a medal table shows: driven routes of an auto kind, plus every route with set times today.
    -> [(route_key or None, aid, kind, name, times or None, src, finishers)] sorted by name."""
    mr, today, best, names = result["medal_rules"], result["today"], result["best"], result.get("names") or {}
    rows, seen = [], set()
    for rk, board in best.items():
        kind, aid = rk.split(":", 1)
        st = set_times(mr, aid, today)
        if st is None and kind not in mr["kinds"]:
            continue
        auto = result["medal_today"].get(rk)
        rows.append((rk, aid, kind, route_name(names, kind, aid), st or auto, "set" if st else ("auto" if auto else ""), len(board)))
        seen.add(aid)
    for aid in mr["routes"]:
        if aid not in seen and set_times(mr, aid, today):
            rows.append((None, aid, "", (names or {}).get(aid) or f"Route #{aid[-4:]}", set_times(mr, aid, today), "set", 0))
    rows.sort(key=lambda r: (r[3].lower(), r[1]))
    return rows


def _needs(mr, times, kind, n):
    """How many more different drivers must finish a route before it gets automatic medal times. 0 with times: it
    has times today; 0 without times: enough drivers, automatic times start tomorrow (they are fixed at day start);
    None: only set times can give it medals (automatic times off, or not an automatic kind)."""
    if times:
        return 0
    return max(0, mr["min_drivers"] - n) if mr["auto"] and kind in mr["kinds"] else None


def _times(t):
    return {"gold_ms": t[0], "silver_ms": t[1], "bronze_ms": t[2]} if t else {"gold_ms": None, "silver_ms": None, "bronze_ms": None}


def medals_public(result):
    """career_board.json "medals": today's medal times per route (names only) and who holds which medal."""
    mr, people = result["medal_rules"], result["people"]
    holders = {}                                   # route key -> [(tier, ts of that tier, current name)]
    for d in result["drivers"]:
        for rk, m in people[d["sid"]]["medals"].items():
            holders.setdefault(rk, []).append((m["tier"], m[MEDAL_TIERS[m["tier"] - 1]], d["driver"]))
    out = []
    for rk, aid, kind, name, times, src, n in _medal_routes(result)[:60]:
        h = holders.get(rk, []) if rk else []
        gold = sorted((ts, who) for tier, ts, who in h if tier == 3)
        out.append({"route": name, "kind": kind, "src": src, **_times(times), "finishers": n,
                    "needs": _needs(mr, times, kind, n),
                    "counts": {t: sum(1 for x in h if x[0] == i + 1) for i, t in enumerate(MEDAL_TIERS)},
                    "gold_by": [{"driver": who, "at": ts} for ts, who in gold[:10]]})
    return {"date": result["today"], "auto": mr["auto"], "min_drivers": mr["min_drivers"],
            "pct": {"gold": mr["pct"][0], "silver": mr["pct"][1], "bronze": mr["pct"][2]},
            "pay": {t: {"money": mr["pay"][t][0], "xp": mr["pay"][t][1]} for t in MEDAL_TIERS}, "routes": out}


def medals_private(result, sid):
    """evo_private.json "medals": this driver's medal per route, today's times, what the next medal needs."""
    mr, p = result["medal_rules"], result["people"][sid]
    rows = []
    for rk, aid, kind, name, times, src, n in _medal_routes(result):
        mine = p["routes"].get(rk) if rk else None
        m = p["medals"].get(rk) if rk else None
        if mine is None and src != "set":
            continue                               # a route this driver never finished shows only when it has set times
        tier = m["tier"] if m else 0
        row = {"route": name, "kind": kind, "src": src, **_times(times), "my_best_ms": mine["ms"] if mine else None,
               "tier": MEDAL_TIERS[tier - 1] if tier else "", "at": {t: m[t] for t in MEDAL_TIERS if m and t in m},
               "needs": _needs(mr, times, kind, n),
               "next": "", "next_ms": None, "gap_ms": None}
        if times and tier < 3:
            row["next"], row["next_ms"] = MEDAL_TIERS[tier], times[2 - tier]
            if mine:
                row["gap_ms"] = mine["ms"] - row["next_ms"]      # > 0: this much slower than the next medal
        rows.append(row)
    tiers = [m["tier"] for m in p["medals"].values()]
    return {"date": result["today"], "counts": {t: tiers.count(i + 1) for i, t in enumerate(MEDAL_TIERS)},
            "earned": p["medal_money"], "pay": {t: {"money": mr["pay"][t][0], "xp": mr["pay"][t][1]} for t in MEDAL_TIERS},
            "routes": rows[:60]}


def chapters_public(result):
    """career_board.json "chapters": the story (names, texts, goals, pay) and how many drivers finished each."""
    defs, people = result["ch_defs"], result["people"]
    out = []
    for ch in defs:
        done = sorted((people[d["sid"]]["chapters"][ch["id"]], d["driver"]) for d in result["drivers"]
                      if ch["id"] in people[d["sid"]]["chapters"])
        out.append({"n": ch["n"], "id": ch["id"], "name": ch["name"], "text": ch["text"], "money": ch["money"], "xp": ch["xp"],
                    "title": ch["title"]["name"] if ch["title"] else "", "goals": [g["text"] for g in ch["goals"]],
                    "done_by": len(done), "first": [{"driver": who, "at": ts} for ts, who in done[:5]]})
    vr = result.get("voucher")
    return {"total": len(defs), "items": out,
            "voucher": {"chapter": vr["chapter"], "pct": vr["pct"], "classes": vr["classes"]} if vr else None}


def chapters_private(result, sid, c):
    """evo_private.json "chapters": this driver's story: state and goal progress per chapter, the voucher."""
    defs, p, stat = result["ch_defs"], result["people"][sid], result["ch_stat"]
    items = []
    for ch in defs:
        at = p["chapters"].get(ch["id"], "")
        state = "done" if at else "current" if ch["n"] == p["chapter_n"] + 1 else "locked"
        goals = [{"text": g["text"], "metric": g["metric"], "unit": g["unit"], "target": g["target"],
                  "progress": min(g["target"], stat(sid, g["metric"])), "done": bool(at) or stat(sid, g["metric"]) >= g["target"],
                  "waits": g.get("waits", "")}          # "medals" / "contracts": that feature is off, the goal waits for it
                 for g in ch["goals"]]
        items.append({"n": ch["n"], "id": ch["id"], "name": ch["name"], "text": ch["text"], "money": ch["money"], "xp": ch["xp"],
                      "title": ch["title"]["name"] if ch["title"] else "", "title_id": ch["title"]["id"] if ch["title"] else "",
                      "state": state, "at": at, "goals": goals})
    vr, voucher = result.get("voucher"), None
    if vr:
        used = p["voucher_used"]
        voucher = {"pct": vr["pct"], "classes": vr["classes"], "chapter": vr["chapter"],
                   "state": "used" if used else "ready" if p["voucher"] else "",
                   "car": used["name"] if used else "", "saved": used["saved"] if used else 0, "at": used["at"] if used else ""}
    return {"total": len(defs), "done": p["chapter_n"], "current": p["chapter_n"] + 1 if p["chapter_n"] < len(defs) else 0,
            "items": items, "voucher": voucher}


def _club_day(result):
    return (result.get("contracts") or {}).get("date") or local_day()


def club_rules_doc(cr):
    """How club races work, for the pages: the levels, the window, the split per field size, the finish bonus."""
    fb = cr.get("finish_bonus") if isinstance(cr.get("finish_bonus"), dict) else {}
    top = max([6] + [_int(k) for k in (cr.get("split") or {}) if 2 <= _int(k) <= 20])
    return {"enabled": bool(cr.get("enabled")), "levels": list(club_levels(cr).values()),
            "window_minutes": max(1, _int(cr.get("window_minutes"), 120)), "min_starters": max(2, _int(cr.get("min_starters"), 2)),
            "entries_per_day": _int(cr.get("entries_per_day"), 6),
            "split": [{"field": n, "shares": club_split(cr, n)} for n in range(2, top + 1)],
            "house_pct": max(0, _int(cr.get("house_pct"))), "house_max": max(0, _int(cr.get("house_max"))),
            "house_min_finishers": max(2, _int(cr.get("house_min_finishers"), 3)),
            "finish_bonus": {"money": _int(fb.get("money")), "xp": _int(fb.get("xp")),
                             "min_finishers": max(2, _int(fb.get("min_finishers"), 3)), "paid_per_day": _int(fb.get("paid_per_day"), 3)}}


def back_rules_doc(bk):
    return {"enabled": bk["enabled"], "min": bk["min"], "max": bk["max"], "window_minutes": bk["window_s"] // 60,
            "per_day": bk["per_day"], "open_max": bk["open_max"]}


def backs_public(result, c):
    """career_board.json "backs" (the owner 2026-12-17, pool; names of the BACKED drivers only, never who backed them): the
    rules, the money on each driver right now and the last decided pools. None while backs are off and nobody ever
    backed (the export stays as it was)."""
    bk = result.get("back_cfg") or back_settings(c)
    backs = result.get("backs") or {}
    if not bk["enabled"] and not backs:
        return None
    people, on = result["people"], {}
    for b in sorted(backs.values(), key=lambda b: (b["placed"], b["id"])):
        if b["state"] == "open":
            x = on.setdefault(b["to"], {"driver": people[b["to"]]["driver"], "total": 0, "backers": 0, "until": ""})
            x["total"] += b["stake"]
            x["backers"] += 1
            x["until"] = max(x["until"], now_ts(b["placed_t"] + b["window_s"]))
    return {"rules": back_rules_doc(bk), "open": sorted(on.values(), key=lambda x: (-x["total"], x["driver"].lower())),
            "results": [dict(r) for r in (result.get("back_results") or [])[::-1][:10]]}


_PRIVATE_BACK_KEYS = ("id", "stake", "state", "result", "why", "placed", "ended", "race", "payout", "pool", "winner")


def backs_private(result, c, sid):
    """evo_private.json "backs" of one driver: their last 12 backs (newest first) and how many are open / placed today.
    None while backs are off and the driver never backed anybody."""
    bk = result.get("back_cfg") or back_settings(c)
    mine = sorted((b for b in (result.get("backs") or {}).values() if b["sid"] == sid),
                  key=lambda b: (b["placed"], b["id"]), reverse=True)
    if not bk["enabled"] and not mine:
        return None
    rows = []
    for b in mine[:12]:
        row = dict({k: b[k] for k in _PRIVATE_BACK_KEYS}, on=result["people"][b["to"]]["driver"])
        if b["state"] == "open":
            row["expires"] = now_ts(b["placed_t"] + b["window_s"])
            if b.get("missed"):
                row["missed"] = dict(b["missed"])      # the last race of that driver that started before the back
        rows.append(row)
    today = result.get("today") or local_day(result.get("now"))
    return {"mine": rows, "open": sum(b["state"] == "open" for b in mine),
            "today": sum(b["placed"][:10] == today for b in mine)}


def club_public(result, c):
    """career_board.json "club" (names only): the rules, the fee levels with who is entered right now, and the last
    decided club races. None while club races are off and nobody ever entered (the export stays as it was)."""
    cr = club_rules(c, _club_day(result))
    club = result.get("club") or {}
    if not cr.get("enabled") and not club:
        return None
    people, doc = result["people"], club_rules_doc(cr)
    levels = {x["id"]: dict(x, entered=[]) for x in doc["levels"]}
    for x in sorted(club.values(), key=lambda x: (x["entered"], x["id"])):
        if x["state"] == "open":                    # a level taken out of the config keeps its open entries visible
            lv = levels.setdefault(x["level"], {"id": x["level"], "name": x["name"], "fee": x["fee"], "entered": []})
            lv["entered"].append({"driver": people[x["sid"]]["driver"], "at": x["entered"],
                                  "until": now_ts(x["entered_t"] + x["window_s"])})
    keep = max(0, _int(cr.get("keep_results"), 20))
    doc["levels"] = list(levels.values())
    doc["results"] = [{**{k: r[k] for k in ("at", "route", "level", "name", "fee", "pot", "house")},
                       "places": [{"driver": people[q["sid"]]["driver"], "pos": q["pos"], "status": q["status"],
                                   "money": q["money"]} for q in r["places"]]}
                      for r in (result.get("club_results") or [])[::-1][:keep]]
    return doc


_PRIVATE_CLUB_KEYS = ("id", "level", "name", "fee", "state", "result", "entered", "ended", "race", "pos", "of",
                      "payout", "pot", "bonus")


def club_private(result, c, sid):
    """One driver's club races for evo_private.json: the open entry (how many others are entered at its level, until
    when, whether it can still be taken back), the last 10 entries with their result, today's limits. None while club
    races are off and this driver never entered."""
    today = _club_day(result)
    cr = club_rules(c, today)
    club = result.get("club") or {}
    mine = sorted((x for x in club.values() if x["sid"] == sid), key=lambda x: (x["entered"], x["id"]), reverse=True)
    if not cr.get("enabled") and not mine:
        return None
    per_level = {}
    for x in club.values():
        if x["state"] == "open":
            per_level[x["level"]] = per_level.get(x["level"], 0) + 1
    rows = []
    for x in mine[:10]:
        row = {k: x[k] for k in _PRIVATE_CLUB_KEYS}
        if x.get("missed") and x["state"] in ("open", "expired"):
            row["missed"] = dict(x["missed"])          # R24: a race this entry was too late for (lobby already open)
        if x["state"] == "open":
            row.update(expires=now_ts(x["entered_t"] + x["window_s"]), rivals=per_level.get(x["level"], 1) - 1)
            row["can_leave"] = row["rivals"] == 0
        rows.append(row)
    fb = cr.get("finish_bonus") if isinstance(cr.get("finish_bonus"), dict) else {}
    p = result["people"][sid]
    return {"open": next((r for r in rows if r["state"] == "open"), None), "entries": rows,
            "races": p["club_races"], "wins": p["club_wins"],
            "today": {"entries": sum(1 for x in mine if x["entered"][:10] == today),
                      "entries_max": _int(cr.get("entries_per_day"), 6),
                      "bonus": (result.get("club_bonus_today") or {}).get(sid, 0), "bonus_max": _int(fb.get("paid_per_day"), 3)}}


_PUBLIC_CONTRACT_KEYS = ("slot", "type", "tag", "title", "route", "target_ms", "count", "money", "xp")


def contracts_public(result):
    """Today's contracts for career_board.json: names only (current name of each driver), first finishers first."""
    k = result.get("contracts") or {}
    items = []
    for x in k.get("items") or []:
        done = sorted(((ts, result["people"][sid]["driver"]) for sid, ts in x["done"].items()), key=lambda r: (r[0], r[1].lower()))
        items.append({**{f: x[f] for f in _PUBLIC_CONTRACT_KEYS}, "done_total": len(done),
                      "done": [{"driver": n, "at": ts} for ts, n in done[:KEEP_CONTRACT_DONE]]})
    return {"date": k.get("date", ""), "ends_epoch": k.get("ends_epoch", 0), "items": items}


def contracts_private(result, sid):
    """One driver's view of today's contracts for evo_private.json."""
    k = result.get("contracts") or {}
    p = result["people"][sid]
    log = (result.get("contracts_log") or {}).get(sid) or {"routes": {}, "races": 0}
    items = []
    for x in k.get("items") or []:
        done = sid in x["done"]
        row = {**{f: x[f] for f in _PUBLIC_CONTRACT_KEYS}, "done": done, "at": x["done"].get(sid, ""),
               "done_by": len(x["done"]), "goal": 1, "progress": 1 if done else 0,
               "best_today_ms": None, "my_best_ms": None}
        if x["type"] == "routes_count":
            row["goal"], row["progress"] = x["count"], min(x["count"], len(log["routes"]))
        if x["type"] in ("jobs_day", "jobs_clean"):     # -- missions --
            row["goal"], row["progress"] = x["count"], min(x["count"], log.get(x["type"], 0))
        if x["route_key"]:
            row["best_today_ms"] = log["routes"].get(x["route_key"])
            row["my_best_ms"] = (p["routes"].get(x["route_key"]) or {}).get("ms")
        if x["type"] == "race_win":
            row["races_today"] = log["races"]
        items.append(row)
    return {"date": k.get("date", ""), "ends_epoch": k.get("ends_epoch", 0), "items": items,
            "done_today": sum(r["done"] for r in items), "earned_today": sum(r["money"] for r in items if r["done"]),
            "total": p["contracts"]}


_PUBLIC_WEEKLY_KEYS = ("slot", "type", "tag", "title", "route", "target_ms", "count", "money", "xp")


def weekly_public(result):
    """This week's challenges for career_board.json: names only, first finishers first (like contracts_public)."""
    k = result.get("weekly") or {}
    items = []
    for x in k.get("items") or []:
        done = sorted(((ts, result["people"][sid]["driver"]) for sid, ts in x["done"].items()), key=lambda r: (r[0], r[1].lower()))
        items.append({**{f: x[f] for f in _PUBLIC_WEEKLY_KEYS}, "done_total": len(done),
                      "done": [{"driver": n, "at": ts} for ts, n in done[:KEEP_WEEKLY_DONE]]})
    return {"week": k.get("week", ""), "label": k.get("label", ""), "ends_epoch": k.get("ends_epoch", 0), "items": items}


def weekly_private(result, sid):
    """One driver's view of this week's challenges for evo_private.json."""
    k = result.get("weekly") or {}
    p = result["people"][sid]
    lg = (result.get("weekly_log") or {}).get(sid) or weekly_log()
    items = []
    for x in k.get("items") or []:
        done = sid in x["done"]
        row = {**{f: x[f] for f in _PUBLIC_WEEKLY_KEYS}, "done": done, "at": x["done"].get(sid, ""), "done_by": len(x["done"]),
               "goal": x["count"], "progress": x["count"] if done else min(x["count"], weekly_progress(x, lg))}
        if x["route_key"]:
            row["best_week_ms"] = lg["routes"].get(x["route_key"])
            row["my_best_ms"] = (p["routes"].get(x["route_key"]) or {}).get("ms")
        items.append(row)
    return {"week": k.get("week", ""), "label": k.get("label", ""), "ends_epoch": k.get("ends_epoch", 0), "items": items,
            "done_week": sum(r["done"] for r in items), "earned_week": sum(r["money"] for r in items if r["done"]),
            "total": p["weekly"]}


def sponsor_catalog(c, b, now=None):
    """Every deal on offer this week, in display order: name, tagline, conditions, terms, pay (public and own page)."""
    out = []
    for d in sorted(b["deals"].values(), key=lambda d: (d["order"], d["id"])):
        req = []
        if d["requires"].get("any"):
            req.append(_sponsor_any_text(c, d["requires"]["any"]))
        if d["requires"]["rank"]:
            req.append(f'rank {d["requires"]["rank"]} or higher')
        if d["requires"]["chapter"] and chapters_on(c):
            req.append(f'story chapter {d["requires"]["chapter"]} finished')
        if d["requires"]["achievement"]:
            a = {x["id"]: x["name"] for x in ach_defs(c)}.get(d["requires"]["achievement"])
            if a:
                req.append(f"the badge {a}")
        if "garage" in d["terms"]:
            req.append(f'a {_classes_text(c, d["terms"]["garage"])} car in your garage' + _rent_note(c, now))
        out.append({"id": d["id"], "name": d["name"], "tagline": d["tagline"], "requires": req,
                    "terms": sponsor_terms_text(c, d, now), "per": sponsor_per_text(c, d),
                    "weekly_money": d["weekly"]["money"], "weekly_xp": d["weekly"]["xp"]})
    return out


def sponsor_rules_doc(b):
    return {k: b[k] for k in ("start", "signs_per_week", "miss_weeks_to_drop", "resign_days", "loyalty_step_pct",
                              "loyalty_max_pct", "event_cap_per_day")}


def sponsors_public(result, c):
    """career_board.json: the deals on offer and how many drivers drive for each (names are in the driver rows)."""
    b = result["sp_book"]
    count = {}
    for sid, d in (result.get("deals") or {}).items():
        if result["people"][sid]["name_ts"]:
            count[d["id"]] = count.get(d["id"], 0) + 1
    return {"open": b["on"] and local_day(result.get("now")) >= b["start"], **sponsor_rules_doc(b),
            "list": [dict(x, drivers=count.get(x["id"], 0)) for x in sponsor_catalog(c, b, result.get("now"))]}


def sponsor_private(result, c, sid):
    """evo_private.json "sponsorship": my deal with this week's terms and progress, signings left, why each other deal
    is closed to me right now, my last ended deals."""
    b = result["sp_book"]
    p = result["people"][sid]
    today = local_day(result.get("now"))
    d = (result.get("deals") or {}).get(sid)
    deal = _deal_terms(b["deals"].get(d["id"]), d) if d else None
    mine = None
    if d:
        st = sponsor_status(c, deal, d["cnt"], p["cars"]) if deal else []
        texts = dict(zip([x for x in SPONSOR_TERMS if deal and x in deal["terms"]],
                         sponsor_terms_text(c, deal, result.get("now")) if deal else []))
        pct = min(b["loyalty_max_pct"], b["loyalty_step_pct"] * d["paid_weeks"])
        mine = {"id": d["id"], "name": d["name"], "since": d["since"], "weeks_paid": d["paid_weeks"], "misses": d["misses"],
                "first_week": d["week"] == d["signed_week"], "earned": d["earned"],
                "terms": [dict(x, text=texts.get(x["term"], "")) for x in st], "ok": bool(st) and all(x["ok"] for x in st),
                "next_bonus": deal["weekly"]["money"] * (100 + pct) // 100 if deal else 0,
                "next_xp": deal["weekly"]["xp"] if deal else 0, "loyalty_pct": pct,
                "per": sponsor_per_text(c, deal) if deal else []}
    offers = []
    is_open = b["on"] and today >= b["start"]
    left = max(0, b["signs_per_week"] - (result.get("sp_signs") or {}).get(sid, 0))
    for x in sorted(b["deals"].values(), key=lambda x: (x["order"], x["id"])):
        # 6.1 (2026-12-20): an offer says "can sign" only when check_action would take it: not before the start (the
        # 6.0 app showed a live "Sign for this week" that failed), and with the short reason why not
        why = "" if not d else ("your sponsor" if d["id"] == x["id"] else f'end your deal with {d["name"]} first')
        if not why and not is_open:
            why = opens_text(b["start"], today)
        why = why or _sponsor_block(result, c, sid, x, today)[1]
        if not why and not left:
            why = "No signings left this week: again on Monday"
        offers.append({"id": x["id"], "ok": not why, "why": why})
    return {"open": is_open, "deal": mine, "signs_left": left,
            "offers": offers, "past": list(reversed((result.get("sp_past") or {}).get(sid, [])))}


def shop_doc(c, ch_defs=None):
    sh = shop(c)
    extra = {}
    if ch_defs:                         # 2026-12-16 (chapters): titles earned in the story, never sold
        extra["story_titles"] = [{"id": d["title"]["id"], "name": d["title"]["name"], "chapter": d["n"], "chapter_name": d["name"]}
                                 for d in ch_defs if d["title"]]
    return {**extra, "currency": c.get("currency", "EUR"), "routes_total": _int(c.get("routes_total"), 17),
            "achievements": ach_shop(c),
            "starter_class": sh["starter_class"], "sell_back": sh["sell_back"],
            "classes": [{"id": k, **v} for k, v in sh["classes"].items()],
            "cars": sorted(sh["cars"].values(), key=lambda x: (x["price"], x["name"])),
            "titles": sorted(sh["titles"].values(), key=lambda x: x["price"]),
            "plate_price": sh["plate_price"],
            "bet": {"min": sh["bet"]["min"], "max": sh["bet"]["max"], "offer_minutes": sh["bet"]["offer_s"] // 60,
                    "race_window_minutes": sh["bet"]["window_s"] // 60, "offers_per_day": sh["bet"]["offers_per_day"],
                    "offers_per_pair_per_day": sh["bet"]["offers_per_pair_per_day"]}}


def shop_doc_ext(c, result):
    """shop_doc + the story titles (chapters on) + the sponsor catalogue and rules (sponsors on) (part 4, 2026-12-16)."""
    doc = shop_doc(c, result.get("ch_defs"))
    b = result.get("sp_book") or {}
    if b.get("on"):
        doc["sponsors"], doc["sponsor_rules"] = sponsor_catalog(c, b, result.get("now")), sponsor_rules_doc(b)
    club = club_public(result, c)          # the same public block as career_board.json: rules, who waits, results
    if club:
        doc["club"] = club
    crews = crews_public(result, c)        # crews: the rules (limits, totals and routes the leader can pick)
    if crews:
        doc["crews"] = crews["rules"]
    backs = backs_public(result, c)        # backs: the rules, the money on each driver now, the last pools
    if backs:
        doc["backs"] = backs
    if rp_on(c, day=result.get("today")):  # 6.0 (E2E 20/12): today's merged roleplay rules for the drift app, so its job
        R = _rp_mod()                      # board uses the career's numbers and ids (server.py /api/evo-app/me passes it)
        doc["roleplay"] = {k: v for k, v in json.loads(json.dumps(R.rules(c, result["today"]))).items() if not k.startswith("_")}
        # -- stars --
        ST = _mod62("evo_stars")
        sr = ST.rules(c, result["now"]) if ST is not None and rp_on(c, "cameras", result["today"]) else None
        if sr:
            doc["roleplay"]["stars"] = sr
        # -- stars --
        # -- speed rules --
        srm = _rp_mod("evo_speedrules") if c.get("speed_rules") else None
        sr = srm.rules_doc(c, result.get("now")) if srm is not None else None
        if sr:                             # only while cruise is allowed: the app shows the switch then
            doc["roleplay"]["speed_rules"] = sr
        # -- speed rules --
        # -- newjobs --
        doc["roleplay"].pop("newjobs", None)        # nothing of it while off; every number while on
        try:
            if getattr(R, "NJ", None) is not None and R.NJ.is_on(c, result["today"]):
                doc["roleplay"]["newjobs"] = R.NJ.public(c, result["today"])
        except Exception:               # noqa: BLE001 - no special jobs, never a failed export
            pass
        # -- newjobs --
        # -- missions --
        doc["roleplay"].pop("trusted", None)
        msr = _missions_at(c, result["today"])
        tr = _mod62("evo_missions").trusted_block(msr) if msr is not None else None
        if tr is not None:                 # the app makes the same trusted jobs from these numbers
            doc["roleplay"]["trusted"] = tr
        # -- missions --
    # -- group jobs --
    if isinstance(c.get("group_jobs"), dict) and c["group_jobs"].get("enabled") is True:
        GJ = _mod62("evo_groups")          # the rules and today's board; worked out once a day, kept next to the ledger
        try:
            gj = None if GJ is None else GJ.board_doc(c, result["today"], lambda: rp_world(c), _rp_mtime(rp_paths(c)[0]),
                                                      os.path.join(os.path.dirname(LEDGER), "group_jobs_board.json"))
        except Exception:                  # noqa: BLE001 - a typing error in its config never stops the whole export
            gj = None
        if gj:
            doc["group_jobs"] = gj
    # -- group jobs --
    now = result.get("now")
    # -- cars --
    rb = c.get("rent") if isinstance(c.get("rent"), dict) else {}
    m = _mod62("evo_cars") if rb.get("enabled") is True else None
    if m is not None:                      # 2026-12-20 (6.2) CARS 2.4.1: the rent rules, the alias map, the texts
        rr = m.rent_rules(c)
        sh = shop(c)
        doc["rent_rules"] = {"start": rr["start"], "start_t": rr["start_t"], "pct": rr["pct"], "grace_s": rr["grace_s"],
                             "gap_s": rr["gap_s"], "piece_s": rr["piece_s"], "min_app": rr["min_app"],
                             "servers": list(rr["servers"]), "bonus_pct": _p2_car_pct(c, now)}
        doc["car_names"] = dict(sorted(m.car_map(sh, _car_aliases(c)).items())[:300])
        doc["texts"] = dict(rr["texts"])
    # -- cars --
    # -- progression 2.0 --
    pr = c.get("progress") if isinstance(c.get("progress"), dict) else {}
    if pr.get("enabled") is True or pr.get("start"):    # P2 hook 19 (8.4): from the config step on (R1b)
        PG = _mod62("evo_progress")
        rd = PG.rules_doc(c, now) if PG is not None else None
        if rd is not None:
            doc["progress_rules"] = rd
    # -- progression 2.0 --
    # -- police2 --
    pb = c.get("police2") if isinstance(c.get("police2"), dict) else {}
    if pb.get("changes"):                  # 2.4: once a police2 row exists
        pom = _mod62("evo_police2")
        ps2 = pom.settings(c) if pom is not None else None
        R = _rp_mod()
        if ps2 is not None:
            rd = pom.rules_doc(ps2, now, (lambda st: R.bust_amounts(st, R.rules(c, result.get("today"))))
                               if R is not None else None)
            if rd is not None:
                doc["police2"] = rd
    # -- police2 --
    # -- police stops --
    if _stops_rows(c):
        stm = _mod62("evo_stops")
        rd = stm.rules_doc(stm.settings(c), float(now if now is not None else time.time())) if stm is not None else None
        if rd is not None:
            doc["police_stops"] = rd
    # -- police stops --
    # -- story --
    if result.get("story") is not None:    # every text once, the drivers' blocks only name them
        doc["story"] = _mod62("evo_story").catalog(c, _story_feats(c, result.get("today")))
        doc["story_titles"] = (doc.get("story_titles") or []) + [
            {"id": tid, "name": name, "chapter": n, "chapter_name": ch} for tid, name, n, ch in _story_titles(c)]
    # -- story --
    # -- social --
    rd = _social_doc("rules_doc", c, now, c, now)
    if rd is not None:                     # the limits the app shows, only while a part is open
        doc["social"] = rd
    # -- social --
    return doc


# -- story --
def _story_start(c):
    """The epoch the story Box 7 counts from, None while it is off or its start is no good."""
    b = c.get("story") if isinstance(c, dict) else None
    return _dated62(b.get("start")) if isinstance(b, dict) and b.get("enabled") is True else None


def _story_titles(c):
    """[(id, name, chapter number, chapter name)]: titles the story gives, never sold; [] while it is off."""
    ST = _mod62("evo_story") if _story_start(c) is not None else None
    return ST.titles(c) if ST is not None else []


def _story_feats(c, day):
    """Which features the story's goals need are on that day (a goal whose feature is off says that it waits)."""
    out = {"contracts": bool(contract_rules(c, day).get("enabled")), "crews": bool(crew_settings(c)["enabled"])}
    blk = c.get("roleplay")
    R = _rp_mod() if isinstance(blk, dict) and (blk.get("enabled") or blk.get("changes")) else None
    r = R.rules(c, day) if R is not None else None
    for k in ("jobs", "licence", "map"):
        out[k] = bool(r is not None and R.is_on(r, k))
    return out
# -- story --


# -- cars --
def _p2_car_pct(c, now):
    """The registered-car bonus % of P2's realism block at now (rent_rules.bonus_pct), else None."""
    pr = c.get("progress") if isinstance(c.get("progress"), dict) else {}
    PG = _mod62("evo_progress") if pr.get("start") else None
    if PG is None:
        return None
    try:
        pm = PG.part_pm(c, "car", now)
    except Exception:                   # noqa: BLE001
        return None
    return (pm // 10 if pm % 10 == 0 else round(pm / 10, 1)) if pm else None
# -- cars --


def ach_shop(c):
    """Own page catalog (goes in the private doc's "shop"): every achievement in display order. Hidden ones carry
    no name, condition or target here; a driver who earned one gets its name in their own rows."""
    return [{"id": a["id"], "group": a["group"], "money": a["money"], "xp": a["xp"], "hidden": a["hidden"],
             "name": "" if a["hidden"] else a["name"], "desc": "" if a["hidden"] else a["desc"],
             "target": None if a["hidden"] else a["target"], "unit": "" if a["hidden"] else ACH_UNITS.get(a["metric"], "")}
            for a in ach_defs(c)]


def ach_rows(result, sid):
    """Own page: per achievement (display order) when it was earned and the progress now. A hidden one: no progress
    until earned, then its name and condition."""
    p, rows = result["people"][sid], []
    for a in result.get("ach_defs") or []:
        got = p["ach"].get(a["id"])
        row = {"id": a["id"], "earned": got,
               "progress": None if a["hidden"] and not got else
               a["target"] if got else min(a["target"], result["ach_value"](sid, a))}
        if a["hidden"] and got:
            row.update(name=a["name"], desc=a["desc"])
        rows.append(row)
    return rows


def private_doc(result, c):
    """The own page's data per driver (keyed by private_key), the shop, and the bet-target names."""
    sh = shop(c)
    people, bets = result["people"], result["bets"]
    rpx = rp_exports(result, c) if rp_on(c, day=result.get("today")) else None
    ach_names = {a["id"]: a["name"] for a in result.get("ach_defs") or []}
    now = result.get("now")
    # -- cars --
    rb = c.get("rent") if isinstance(c.get("rent"), dict) else {}
    cm = _mod62("evo_cars") if rb.get("enabled") is True else None
    rent_on = bool(cm is not None and cm.rent_live(c, now))     # CARS 2.4.2: rent, car_stats and finishes from start
    # -- cars --
    # -- police2 --
    plates_on = _police2_ever(c, now, "plates")
    # -- police2 --
    PG = _mod62("evo_progress") if "progress" in result else None       # -- progression 2.0 --
    soc_on = _social(c, now) is not None                                # -- social --
    c2b = result.get("c2_book")                                         # -- challenges 2.0 --
    out = {}
    for pos, d in enumerate(result["drivers"], 1):
        sid, p = d["sid"], people[d["sid"]]
        fin = p["car_paid"] if rent_on else None
        cur, _ = result["rank_of"](p["xp"])
        mybets = []
        for b in sorted(bets.values(), key=lambda b: b["offered"], reverse=True):
            if sid not in (b["from"], b["to"]):
                continue
            other = b["to"] if b["from"] == sid else b["from"]
            row = {"id": b["id"], "role": "from" if b["from"] == sid else "to", "other": people[other]["driver"],
                   "stake": b["stake"], "state": b["state"], "offered": b["offered"], "accepted": b["accepted"],
                   "ended": b["ended"], "race": b["race"],
                   "result": "won" if b["winner"] == sid else ("lost" if b["state"] == "won" else "")}
            if b["state"] == "offered":
                row["expires"] = now_ts(b["offered_t"] + sh["bet"]["offer_s"])
            elif b["state"] == "active":
                row["expires"] = now_ts(b["accepted_t"] + sh["bet"]["window_s"])
            if b.get("missed") and (b["state"] == "active" or (b["state"] == "refunded" and not b["race"])):
                row["missed"] = dict(b["missed"])      # R24: the last race that did not count, and why (lobby time)
            mybets.append(row)
            if len(mybets) >= 12:
                break
        out[private_key(sid)] = {
            **{k: v for k, v in d.items() if k != "sid"}, "pos": pos, "rank_xp": cur[0],
            # 6.1 r3 (2026-12-20, D8b): the own page counts every badge, the police-record ones too (the public row
            # leaves those out); same keys and order as the public row, so nothing changes without such a badge
            "badges": len(p["ach"]), "badge_latest": [ach_names.get(i, i) for i in list(p["ach"])[::-1][:3]],
            # 2026-12-20 (6.2) packs core (D6): the garage row is a whitelist (a shop row may carry rent or more)
            "garage": [_garage_row(sh, cid, paid, p, fin) for cid, paid in p["cars"].items()],
            "starter_claimed": bool(p["starter"]), "titles": list(p["titles"]), "title_id": p["title"], "plate": p["plate"],
            "routes_done": sorted(({"name": r["name"], "ms": r["ms"], "at": r["at"]} for r in p["routes"].values()),
                                  key=lambda r: r["name"]),
            "bets": mybets, "history": p["history"][::-1], "contracts": contracts_private(result, sid),
            "achievements": ach_rows(result, sid)}
        if (result.get("medal_rules") or {}).get("enabled"):
            out[private_key(sid)]["medals"] = medals_private(result, sid)
        if result.get("ch_defs"):
            out[private_key(sid)]["chapters"] = chapters_private(result, sid, c)
        if (result.get("weekly") or {}).get("on"):
            out[private_key(sid)]["weekly"] = weekly_private(result, sid)
        if (result.get("sp_book") or {}).get("on"):
            out[private_key(sid)]["sponsorship"] = sponsor_private(result, c, sid)
        club = club_private(result, c, sid)
        if club:
            out[private_key(sid)]["club"] = club
        crew = crews_private(result, c, sid)
        if crew:
            out[private_key(sid)]["crew"] = crew
        backs = backs_private(result, c, sid)
        if backs:
            out[private_key(sid)]["backs"] = backs
        if rpx and sid in rpx["private"]:   # 6.0: the own roleplay block (testers only while roleplay.testers is set)
            out[private_key(sid)]["roleplay"] = rpx["private"][sid]
        me = out[private_key(sid)]
        # -- cars --
        if rent_on:                         # CARS 2.4.2: today's unused passes and the car counts
            today = result.get("today") or local_day(now)
            me["rent"] = {"passes": [{"car": k, "name": q["name"], "cls": q["cls"], "price": q["price"], "day": today,
                                      "until": q["until"]}
                                     for k, q in sorted((p["rent"].get(today) or {}).items()) if not q["used"]][:20]}
            cls = sorted({sh["cars"][k]["class"] for k in p["car_paid"] if k in sh["cars"]})
            me["car_stats"] = {"driven": len(p["car_paid"]), "classes": cls, "rent_days": len(p["rent_days"]),
                               "last": dict(p["car_last"]) if p["car_last"] else None}
        # -- cars --
        # -- progression 2.0 --
        if PG is not None:                  # P2 hook 21: me.progress (None while nothing is on)
            pv = PG.private(result, c, sid, now)
            if pv is not None:
                me["progress"] = pv
        # -- progression 2.0 --
        # -- challenges 2.0 --
        if c2b is not None:                 # C2 10.5 hook 16
            try:
                cv = c2b.private(sid, result, now)
            except Exception as ex:         # noqa: BLE001
                c2b.fail(ex)
                cv = None
            if cv is not None:
                me["challenges"] = cv
        # -- challenges 2.0 --
        # -- ring --
        if result.get("ring_book") is not None:
            rv, rg = None, _mod62("evo_ring")
            try:
                rv = rg.private_doc(result["ring_book"], c, sid, now, local_day(now)) if rg is not None and now is not None else None
            except Exception:           # noqa: BLE001 - the driver's own page goes on without the ring
                pass
            if rv is not None:
                me["ring"] = rv
        # -- ring --
        # -- police2 --
        if plates_on:                       # 2.4: once a plates row has ever been on
            fk = p["fake"]
            me["plates"] = {"fake": {"car": fk["car"], "name": fk["name"], "since": fk["since"]} if fk else None,
                            "impounded": [{"car": k, "name": x.get("name") or k, "at": x.get("at"), "fee": _int(x.get("fee"))}
                                          for k, x in sorted(p["impounded"].items())][:20]}
        # -- police2 --
        # -- first day --
        fv = result["first_day"].private(sid, result.get("today") or local_day(now)) if result.get("first_day") else None
        if fv is not None:
            me["first_day"] = fv
        # -- first day --
        # -- condition --
        if result.get("condition") is not None:
            try:
                cv = result["condition"].private(sid, p, sh["cars"], float(now or time.time()))
            except Exception:               # noqa: BLE001 - never the whole export for one block
                cv = None
            if cv is not None:
                me["condition"] = cv
        # -- condition --
        # -- story --
        if result.get("story") is not None:
            me["story"] = result["story"](sid)
        # -- story --
        # -- social --
        sv = _social_doc("private", c, now, c, p, now, result.get("today") or local_day(now)) if soc_on else None
        if sv is not None:                  # how much this driver can send now, and why not
            me["social"] = sv
        # -- social --
        # -- property --
        if result.get("property") is not None:
            try:
                v = result["property"].private(sid, c, float(now or time.time()))
            except Exception:           # noqa: BLE001 - never without the driver's own page
                v = None
            if v is not None:
                me["property"] = v
        # -- property --
    doc = {"updated": time.strftime("%Y-%m-%dT%H:%M:%S"), "shop": shop_doc_ext(c, result),
           "drivers": [d["driver"] for d in result["drivers"]], "players": out}
    # -- showcase --
    if "showcase" in result:                # the pages of the drivers who switched theirs on, and me.showcase
        try:
            doc["showcase"] = _showcase_pages(result, c, sh, rpx)
            for d in result["drivers"]:
                out[private_key(d["sid"])]["showcase"] = _mod62("evo_showcase").me(result, d["sid"])
        except Exception as ex:             # noqa: BLE001
            doc.pop("showcase", None)
            print(f"career: driver pages left out: {type(ex).__name__}: {ex}"[:300])
    # -- showcase --
    # -- challenges 2.0 --
    if c2b is not None:                     # the site's top-level list of live position events (never in the app)
        try:
            ev = c2b.site_events(now)
        except Exception as ex:             # noqa: BLE001
            c2b.fail(ex)
            ev = None
        if ev is not None:
            doc["ch_events"] = ev
    # -- challenges 2.0 --
    # -- map editor --
    M = _rp_mod("evo_mapedit")
    try:
        me_doc = M.export(HERE, c) if M is not None else None
    except Exception:                       # noqa: BLE001 - the map edits never stop the export of everything else
        me_doc = None
    if me_doc is not None:                  # only once something was edited; the website serves it to the apps
        doc["map_edits"] = me_doc
    # -- map editor --
    return doc


# -- showcase --
def _showcase_pages(result, c, sh, rpx):
    cb = _crew2_live(result)
    testers = rp_testers(c)
    return _mod62("evo_showcase").pages(result, c, types.SimpleNamespace(
        week_of=week_of, week_add=week_add, week_label=week_label, epoch=_epoch, shop=sh,
        police={a["id"] for a in result.get("ach_defs") or [] if a["metric"] in ACH_POLICE_METRICS},
        crews2=cb is not None, crew_v2=lambda cr: cb.public_v2(cr, result["now"]) if cb is not None else {},
        crew_jobs=lambda w, mem: 0 if testers else sum(
            (((result["people"].get(s) or {}).get("rp") or {}).get("week") or {}).get(w, [0])[0] for s in mem),
        rp=rpx["public"] if rpx else {}))
# -- showcase --


# -- packs (D6) --
def _garage_row(sh, cid, paid, p, fin=None):
    """2026-12-20 (6.2) packs core + CARS 2.4.2: a private garage row {id, name, class, price, paid, starter} (the
    6.1 keys, whatever else a shop row carries), + finishes (paid finishes in it) while rent is on."""
    x = sh["cars"].get(cid) or {"id": cid, "name": cid, "class": "", "price": 0}
    row = {"id": x["id"], "name": x["name"], "class": x["class"], "price": x["price"], "paid": paid,
           "starter": cid == p["starter"]}
    if fin is not None:
        row["finishes"] = _int(fin.get(cid))
    return row
# -- packs (D6) --


# -- police2 --
def _police2_ever(c, now, key=None):
    """True once a police2 row (with `key` true, when given) has its from at or before now. A future row shows
    nothing yet (R1b: board and private blocks stay byte-identical)."""
    pb = c.get("police2") if isinstance(c.get("police2"), dict) else {}
    rows = pb.get("changes") if isinstance(pb.get("changes"), list) else []
    n = float(now if now is not None else time.time())
    for r in rows:
        if isinstance(r, dict) and (key is None or r.get(key) is True):
            f = _dated62(r.get("from"))
            if f is not None and f <= n:
                return True
    return False
# -- police2 --


# -- abuse --
def _abuse_mod(c):
    """evo_abuse while career_config.json "abuse" has a "from" date, else None (the rules are off)."""
    a = c.get("abuse")
    return _mod62("evo_abuse") if isinstance(a, dict) and a.get("from") else None


def _abuse_flow(result, c, sid, base, other=None, stake=0):
    """The weekly caps on money between drivers, at a new bet, back or club entry (never in the fold)."""
    m = _abuse_mod(c)
    if m is not None:
        m.check_flow(result, c, sid, base["ts"], now_ts(base["t"] - 7 * 86400), base["t"], other, stake)
# -- abuse --


# ---------------------------------------------------------------- website actions (applied by the relay at home)
def _resolve_name(result, name):
    want = _collapse(name)
    hits = [sid for sid, p in result["people"].items() if p["name_ts"] and _collapse(p["driver"]) == want]
    if not hits:
        raise ValueError("no career under that name")
    if len(hits) > 1:
        raise ValueError("more than one driver uses that name")
    return hits[0]


# -- challenges 2.0 --
def _c2_busy(result, sid):
    """2026-12-20 (6.2) C2 10.5 hook 15: an open staked duel counts as an open bet (False without the Book)."""
    cb = result.get("c2_book")
    try:
        return bool(cb is not None and cb.busy(sid))
    except Exception:                   # noqa: BLE001 - a Book fault never blocks a bet
        return False


def _c2_offers(result, sid, day):
    """(staked duel offers of sid on day, {to: n}) for the bet counters; (0, {}) without the Book."""
    cb = result.get("c2_book")
    try:
        v = cb.offers(sid, day) if cb is not None else None
        n, to = v if isinstance(v, (tuple, list)) and len(v) == 2 else (0, {})
        return _int(n), (to if isinstance(to, dict) else {})
    except Exception:                   # noqa: BLE001
        return 0, {}
# -- challenges 2.0 --


def _busy(bets, sid):
    """In a bet already: an accepted one, or an own offer still waiting for an answer. An offer made TO the driver
    does not count, so being offered a bet never stops a driver from offering one."""
    return any((b["state"] == "active" and sid in (b["from"], b["to"])) or (b["state"] == "offered" and b["from"] == sid)
               for b in bets.values())


def check_action(result, c, sid, action, params, now=None):
    """Validate one website action against the current career -> (ledger entry, message). ValueError otherwise.
    The box only checked the shape; every rule that involves money is checked here."""
    if not STEAM_RE.match(str(sid or "")):
        raise ValueError("not signed in")
    p = result["people"].get(sid)
    if not p or not p["name_ts"]:
        raise ValueError("no career on this Steam account yet: finish a free-roam route on the Eifel server first")
    params = params if isinstance(params, dict) else {}
    sh = shop(c)
    t_now = float(now or time.time())
    # never earlier than the last action: a DST fall-back or a clock step back must not reorder buy -> sell
    ts = max(now_ts(t_now), result.get("max_ledger_ts") or "")
    # "seq" keeps actions within one second in the order they were made; time_ns can repeat on Windows
    ns = max(time.time_ns(), result.get("max_seq", 0) + 1)
    base = {"sig": f"web|{action}|{sid}|{ts}|{ns}", "ts": ts, "seq": ns, "sid": sid, "t": round(t_now, 3)}
    # -- property --
    if action in PROP_KINDS and not result.get("degraded"):
        prm = _mod62("evo_property")
        if prm is None:
            raise ValueError("houses and businesses are not open yet")
        x, msg = prm.check(result.get("property"), c, sid, p, action, params, t_now)
        return dict(base, type=action, **x), msg
    if action == "car_repair" and result.get("property") is not None:     # car damage: at an owned garage, or at home
        prm, spot = _mod62("evo_property"), None
        if prm is not None:
            params, spot = prm.repair_spot(result["property"], sid, params)
        if spot:
            base["at_prop"] = spot
    # -- property --
    # 2026-12-20 (6.2) INTEGRATION_62 2.2: the new dispatch lines come first
    # -- crews 2.0 --
    if result.get("degraded") and action in LEDGER_ACTIONS and action not in C2_SYS:
        raise ValueError(PAUSE_ANSWER)  # K48 a: no driver career action while crews 2.0 is degraded
    # -- crews 2.0 --
    # -- cars --
    if action == "rp_car_use":          # CARS 3.1: before the roleplay dispatch, never through rp_action
        return car_use_action(result, c, sid, p, params, base)
    # -- cars --
    # -- challenges 2.0 --
    if action in C2_ALL:                # C2 10.5 hook 15
        c2m = _mod62("evo_challenges")
        if c2m is None or result.get("c2_book") is None:
            raise ValueError("challenges are not open yet")
        return c2m.check(result.get("c2_book"), c, sid, p, action, params, base, t_now, result, on_nords=rp_on_nords)
    # -- challenges 2.0 --
    # -- ring --
    if action in RING_KINDS:
        rg = _mod62("evo_ring")
        if rg is None or result.get("ring_book") is None:
            raise ValueError("the Nürburgring is not open yet")
        return rg.check(result["ring_book"], c, sid, p["money"], action, params, base, lambda n: resolve_car(c, n),
                        lambda n: _money(c, n), rp_on_nords)
    # -- ring --
    # -- crews 2.0 --
    if action in CREW2_KINDS:           # crews2 F2 hook 13
        cm = _mod62("evo_crews")
        if cm is None or result.get("crew_book") is None:
            raise ValueError("crew settings are not open yet")
        return cm.check(result.get("crew_book"), c, sid, p, action, params, base)
    # -- crews 2.0 --
    # -- cars --
    if action == "rent_car":            # CARS 1.2: a day pass (the module decides every refusal)
        m = _mod62("evo_cars")
        if m is None:
            raise ValueError("day passes are not open yet")
        PG = _mod62("evo_progress") if (c.get("progress") or {}).get("start") else None
        real_on = bool(PG is not None and PG.part_pm(c, "car", t_now) > 0)
        x = m.check_rent(p, sh, m.rent_rules(c), str(params.get("car") or ""), ts[:10], t_now, real_on)
        return dict(base, type="rent_car", **x), \
            f'rented the {x["name"]} until midnight for {_money(c, x["price"])}: drive it for the realism bonus'
    # -- cars --
    # -- social --
    if action in SOC_KINDS:
        return _social_check(result, c, sid, p, action, params, base, t_now)
    # -- social --
    # -- progression 2.0 --
    if action == "prog_show":           # P2 hook 22
        PG = _mod62("evo_progress") if (c.get("progress") or {}).get("start") else None
        if PG is None:
            raise ValueError("your profile opens later")
        return PG.check_show(c, sid, p, params, base, result, t_now)
    # -- progression 2.0 --
    # -- showcase --
    if action == "page_set":            # driver pages: no money; the module decides every refusal
        scm = _mod62("evo_showcase")
        if scm is None:
            raise ValueError("driver pages are not open yet")
        return scm.check(result, c, sid, p, params, base)
    # -- showcase --
    # -- police2 --
    if action in POLICE2_KINDS:         # 2.10 F and I: the module decides every refusal
        pom = _mod62("evo_police2")
        ps2 = pom.settings(c) if pom is not None else None
        r2 = pom.at(ps2, t_now) if ps2 is not None else None
        if action == "fake_plate":
            if pom is None:
                raise ValueError("fake plates are not open yet")
            x = pom.check_fit(p, sh, r2, str(params.get("car") or ""), params.get("on") is True, t_now)
            return dict(base, type="fake_plate", **x), \
                (f'fake plate fitted to the {x["name"]} for {_money(c, x["price"])}' if x["on"] else
                 f'fake plate taken off the {x["name"]}: it is destroyed')
        if pom is None:
            raise ValueError("that car is not in the impound")
        x = pom.check_release(p, r2, str(params.get("car") or ""))
        return dict(base, type="impound_release", **x), \
            f'the {x["name"]} is back in your garage: release fee {_money(c, x["fee"])}'
    # -- condition --
    if action in COND_KINDS:            # the module decides the price and every refusal
        m = _mod62("evo_condition")
        if m is None or result.get("condition") is None:
            raise ValueError("car repairs are not open yet")
        w = rp_world(c) if isinstance(params.get("spot"), dict) else None
        x, msg = m.check(result["condition"], action, sid, p, sh["cars"], params, t_now, _rp_wget(w, "pois") if w else [])
        return dict(base, type=action, **x), msg
    # -- condition --
    if action in ("buy_car", "starter_car", "sell_car"):    # K52: an impounded model is released, not bought again
        imp = (p.get("impounded") or {}).get(str(params.get("car") or ""))
        if imp:
            raise ValueError(f'the {imp.get("name") or params.get("car")} is in the impound: release it for '
                             f'{_money(c, _int(imp.get("fee")))}')
        fk = p.get("fake")
        if action == "sell_car" and isinstance(fk, dict) and fk.get("car") == str(params.get("car") or ""):
            raise ValueError(f'take the fake plate off the {fk.get("name") or fk.get("car")} first')
    # -- police2 --
    if action in ("buy_car", "starter_car"):
        car = sh["cars"].get(str(params.get("car") or ""))
        if not car:
            raise ValueError("pick a car from the list")
        if car["id"] in p["cars"]:
            raise ValueError("that car is already in your garage")
        if action == "starter_car":
            if p["starter"]:
                raise ValueError("you already picked your free starter car")
            if car["class"] != sh["starter_class"]:
                raise ValueError("the free starter car comes from the " + sh["classes"][sh["starter_class"]]["name"] + " class")
            return dict(base, type="starter_car", car=car["id"], name=car["name"]), f'{car["name"]} is yours'
        price, extra, note = car["price"], {}, ""
        vr = result.get("voucher")      # 2026-12-16 (chapters): the club voucher, used by the first car it fits
        if vr and p.get("voucher") and p.get("voucher_used") is None and car["class"] in vr["classes"]:
            off = car["price"] * vr["pct"] // 100
            price, extra = car["price"] - off, {"voucher": p["voucher"]["chapter"], "list_price": car["price"]}
            note = f' with your {vr["pct"]}% club voucher (you saved {_money(c, off)})'
        # -- cars --
        rb = c.get("rent") if isinstance(c.get("rent"), dict) else {}
        if rb.get("enabled") is True and rb.get("start"):           # CARS 1.2: today's pass is taken off
            m = _mod62("evo_cars")
            credit = m.pass_credit(p, car["id"], ts[:10], price) if m is not None and m.rent_live(c, t_now) else 0
            if credit:
                price -= credit
                extra = dict(extra, pass_credit=credit)
                note += f" (today's {_money(c, credit)} day pass taken off)"
        # -- cars --
        if p["money"] < price:
            raise ValueError(f'not enough money: {car["name"]} costs {_money(c, price)}')
        return dict(base, type="buy_car", car=car["id"], name=car["name"], price=price, **extra), \
            f'bought the {car["name"]} for {_money(c, price)}' + note
    if action == "sell_car":
        cid = str(params.get("car") or "")
        if cid not in p["cars"]:
            raise ValueError("that car is not in your garage")
        if cid == p["starter"]:
            raise ValueError("your free starter car cannot be sold")
        refund = int(p["cars"][cid] * sh["sell_back"])
        name = (sh["cars"].get(cid) or {}).get("name", cid)
        return dict(base, type="sell_car", car=cid, name=name, refund=refund), f"sold the {name} for {_money(c, refund)}"
    if action == "buy_title":
        t = sh["titles"].get(str(params.get("title") or ""))
        if not t:
            raise ValueError("pick a title from the list")
        if t["id"] in p["titles"]:
            raise ValueError("you already own that title")
        if p["money"] < t["price"]:
            raise ValueError(f'not enough money: {t["name"]} costs {_money(c, t["price"])}')
        return dict(base, type="buy_title", title=t["id"], name=t["name"], price=t["price"]), f'title {t["name"]} bought and shown'
    if action == "set_title":
        tid = str(params.get("title") or "")
        if tid and tid not in p["titles"]:
            raise ValueError("you do not own that title")
        return dict(base, type="set_title", title=tid), ("title shown" if tid else "title hidden")
    if action == "plate":
        text = clean_plate(params.get("text"))
        if text == p["plate"]:
            raise ValueError("that is already your plate")       # a retry after an error must not charge twice
        if p["money"] < sh["plate_price"]:
            raise ValueError(f'not enough money: a plate costs {_money(c, sh["plate_price"])}')
        return dict(base, type="plate", text=text, price=sh["plate_price"]), f"plate {text} made"
    if action == "bet_offer":
        to = _resolve_name(result, params.get("to"))
        if to == sid:
            raise ValueError("you cannot bet against yourself")
        stake = _int(params.get("stake"), -1)
        if not sh["bet"]["min"] <= stake <= sh["bet"]["max"]:
            raise ValueError(f'a stake is {_money(c, sh["bet"]["min"])} to {_money(c, sh["bet"]["max"])}')
        if p["money"] < stake:
            raise ValueError("not enough money for that stake")
        if _busy(result["bets"], sid) or _c2_busy(result, sid):
            raise ValueError("finish or cancel your open bet first")
        if any(b["state"] in ("offered", "active") and to in (b["from"], b["to"]) for b in result["bets"].values()):
            raise ValueError(result["people"][to]["driver"] + " already has an open bet")
        mine = [b for b in result["bets"].values() if b["from"] == sid and b["offered"][:10] == ts[:10]]
        c2n, c2to = _c2_offers(result, sid, ts[:10])     # -- challenges 2.0 -- staked duels count as bet offers
        if len(mine) + c2n >= sh["bet"]["offers_per_day"]:
            n = sh["bet"]["offers_per_day"]
            raise ValueError(f'you can offer {n} bet{"" if n == 1 else "s"} a day: try again tomorrow')
        if sum(b["to"] == to for b in mine) + _int(c2to.get(to)) >= sh["bet"]["offers_per_pair_per_day"]:
            raise ValueError(f'you already offered {result["people"][to]["driver"]} '
                             f'{sh["bet"]["offers_per_pair_per_day"]} bets today: try again tomorrow')
        _abuse_flow(result, c, sid, base, to, stake)     # -- abuse --
        bet = hashlib.sha256(base["sig"].encode()).hexdigest()[:10]
        return dict(base, type="bet_offer", bet=bet, to=to, stake=stake), \
            f'bet of {_money(c, stake)} offered to {result["people"][to]["driver"]}'
    if action in ("bet_accept", "bet_decline", "bet_cancel"):
        b = result["bets"].get(str(params.get("bet") or ""))
        if not b or b["state"] != "offered":
            raise ValueError("that bet is no longer open")
        if action == "bet_cancel":
            if b["from"] != sid:
                raise ValueError("only the driver who offered it can cancel")
            return dict(base, type="bet_cancel", bet=b["id"]), "bet cancelled, stake back"
        if b["to"] != sid:
            raise ValueError("that bet was not offered to you")
        if action == "bet_decline":
            return dict(base, type="bet_decline", bet=b["id"]), "bet declined"
        if _busy(result["bets"], sid) or _c2_busy(result, sid):
            raise ValueError("finish or cancel your open bet first")
        if any(x["state"] == "active" and b["from"] in (x["from"], x["to"]) for x in result["bets"].values()):
            raise ValueError("that bet is no longer open")
        if p["money"] < b["stake"]:
            raise ValueError("not enough money for that stake")
        _abuse_flow(result, c, sid, base, b["from"], b["stake"])     # -- abuse --
        return dict(base, type="bet_accept", bet=b["id"]), \
            f'bet accepted: the next race against {result["people"][b["from"]]["driver"]} that starts from now decides'
    if action in ("sponsor_sign", "sponsor_quit"):
        b = sponsor_book(c, week_of(ts[:10]))
        sp = str(params.get("sponsor") or "")
        d = (result.get("deals") or {}).get(sid)
        left = max(0, b["signs_per_week"] - (result.get("sp_signs") or {}).get(sid, 0))
        if action == "sponsor_quit":
            if not d:
                raise ValueError("you have no sponsor deal")
            if d["id"] != sp:
                raise ValueError("that deal has already ended")
            return dict(base, type="sponsor_quit", sponsor=d["id"], name=d["name"]), \
                (f'deal with {d["name"]} ended: no sponsor bonus for this week. You can sign {left} more deal'
                 f'{"" if left == 1 else "s"} this week' if left else f'deal with {d["name"]} ended: you can sign a new one on Monday')
        if not b["on"] or ts[:10] < b["start"]:
            raise ValueError("sponsor deals are not open yet")
        deal = b["deals"].get(sp)
        if not deal:
            raise ValueError("pick a sponsor from the list")
        if d:
            raise ValueError(f'you already drive for {d["name"]}' if d["id"] == sp else f'end your deal with {d["name"]} first')
        why = sponsor_blocker(result, c, sid, deal, ts[:10])
        if why:
            raise ValueError(why)
        if not left:
            n = b["signs_per_week"]
            raise ValueError(f'you can sign {n} sponsor deal{"" if n == 1 else "s"} a week: try again on Monday')
        terms = sponsor_terms_text(c, deal, t_now)
        return dict(base, type="sponsor_sign", sponsor=deal["id"], name=deal["name"]), \
            (f'you now drive for {deal["name"]}: {_money(c, deal["weekly"]["money"])} every week you '
             + (", ".join(terms[:-1]) + " and " + terms[-1] if len(terms) > 1 else terms[0]))
    if action == "club_enter":
        cr = club_rules(c, ts[:10])
        if not cr.get("enabled"):
            raise ValueError("club races are not open yet")
        lv = club_levels(cr).get(str(params.get("level") or ""))
        if not lv:
            raise ValueError("pick a fee level")
        club = result.get("club") or {}
        if any(x["state"] == "open" and x["sid"] == sid for x in club.values()):
            raise ValueError("you are already entered: one club race at a time")
        n = _int(cr.get("entries_per_day"), 6)
        if sum(1 for x in club.values() if x["sid"] == sid and x["entered"][:10] == ts[:10]) >= n:
            raise ValueError(f'you can enter {n} club race{"" if n == 1 else "s"} a day: try again tomorrow')
        if p["money"] < lv["fee"]:
            raise ValueError(f'not enough money: the {lv["name"]} entry fee is {_money(c, lv["fee"])}')
        _abuse_flow(result, c, sid, base)     # -- abuse --
        entry = hashlib.sha256(base["sig"].encode()).hexdigest()[:10]
        return dict(base, type="club_enter", entry=entry, level=lv["id"], name=lv["name"], fee=lv["fee"]), \
            f'entered the {lv["name"]} club race for {_money(c, lv["fee"])}: races that start from now on count'
    if action == "club_leave":
        x = (result.get("club") or {}).get(str(params.get("entry") or ""))
        if not x or x["state"] != "open":
            raise ValueError("that entry is no longer open")
        if x["sid"] != sid:
            raise ValueError("that is not your entry")
        others = sum(1 for o in result["club"].values() if o["state"] == "open" and o["level"] == x["level"] and o["id"] != x["id"])
        if others:
            raise ValueError(f'others are entered: you cannot leave now. Your entry ends at '
                             f'{now_ts(x["entered_t"] + x["window_s"])[11:16]}')
        return dict(base, type="club_leave", entry=x["id"]), f'left the {x["name"]} club race: {_money(c, x["fee"])} back'
    if action.startswith("crew_"):
        return crew_action(result, c, sid, p, action, params, base)
    if action == "back":
        bk = result.get("back_cfg") or back_settings(c)
        if not bk["enabled"]:
            raise ValueError("backing drivers is not open yet")
        to = _resolve_name(result, params.get("to"))
        if to == sid:
            raise ValueError("you cannot back yourself: offer a bet to the driver you race instead")
        stake = _int(params.get("stake"), -1)
        if not bk["min"] <= stake <= bk["max"]:
            raise ValueError(f'a stake is {_money(c, bk["min"])} to {_money(c, bk["max"])}')
        if p["money"] < stake:
            raise ValueError("not enough money for that stake")
        mine = [b for b in (result.get("backs") or {}).values() if b["sid"] == sid]
        tname = result["people"][to]["driver"]
        if any(b["state"] == "open" and b["to"] == to for b in mine):
            raise ValueError(f"you already backed {tname}: their next race decides it")
        if sum(b["state"] == "open" for b in mine) >= bk["open_max"]:
            raise ValueError(f'you have {bk["open_max"]} backs open: wait until a race decides one')
        if sum(b["placed"][:10] == ts[:10] for b in mine) >= bk["per_day"]:
            n = bk["per_day"]
            raise ValueError(f'you can back {n} time{"" if n == 1 else "s"} a day: try again tomorrow')
        _abuse_flow(result, c, sid, base)     # -- abuse --
        back = hashlib.sha256(base["sig"].encode()).hexdigest()[:10]
        return dict(base, type="back", back=back, to=to, stake=stake), \
            (f'{_money(c, stake)} on {tname}. Their next race within {bk["window_s"] // 60} min decides')
    if action in RP_KINDS:              # 2026-12-20 roleplay 6.0 (from the drift app / the website's position feed)
        fp = _rp_mod("evo_fuelprice")
        if fp is not None:              # somebody plays roleplay: real fuel prices may be fetched for the next hour
            fp.touch_demand(HERE)
        entry, msg = rp_action(result, c, sid, p, action, params, base)
        # 2026-12-20 (6.1 r3, D8d): the app's id of this action (the website puts it into the params) is kept in the
        # entry, so a re-sent one is answered from the ledger by evo_actions.apply_once (the fold reads no "cid")
        cid = params.get("cid") if isinstance(params, dict) else None
        if isinstance(cid, str) and RP_CID_RE.fullmatch(cid):
            entry["cid"] = cid
        return entry, msg
    raise ValueError("unknown action")


def _crew_gate_text(cr):
    n = len([r for r in cr["reqs"] if crew_req_parse(r)])
    return "all of" if cr["gate"] == "all" and n > 1 else ("one of" if n > 1 else "")


def crew_action(result, c, sid, p, action, params, base):
    """check_action for the crew actions (the owner 2026-12-17) -> (ledger entry, message). ValueError otherwise."""
    cs = result.get("crew_cfg") or crew_settings(c)
    if not cs["enabled"]:
        raise ValueError("crews are not open yet")
    crews, apps, people = result.get("crews") or {}, result.get("crew_apps") or {}, result["people"]
    t_now = base["t"]
    mine = crews.get(p.get("crew") or "")
    live = [x for x in crews.values() if not x["closed"]]
    # -- crews 2.0 --
    # 2026-12-20 (6.2) crews2 F2 hook 13: rights instead of the owner check while the book is alive, and the v2 caps of
    # check_v1 (joins per 30 days, invites, founding, the caretaker lock). Without the book: the 1.0 rules exactly.
    cb = result.get("crew_book")
    _cm = _mod62("evo_crews") if cb is not None else None

    def can(cr, perm, verb, old, to=None):
        if cb is None or _cm is None:
            if cr["owner"] != sid:
                raise ValueError(old)
            return
        if not cb.can(cr, sid, perm, to):
            try:
                msg = cb._right_msg(cr, cb._c(cr), perm, verb)
            except Exception:           # noqa: BLE001 - the 1.0 text
                msg = old
            raise ValueError(msg or old)

    def v1(cr, entry):
        x = _cm.check_v1(cb, cr, sid, action, params, t_now) if _cm is not None else {}
        return dict(entry, **x) if x else entry
    # -- crews 2.0 --
    if action == "crew_create":
        if mine:
            raise ValueError(f'you are in the crew {mine["name"]}: leave it first')
        name, tag = clean_crew_name(params.get("name")), clean_crew_tag(params.get("tag"))
        # -- crews 2.0 --
        x1 = _cm.check_v1(cb, None, sid, action, params, t_now) if _cm is not None else {}
        if x1.get("name"):              # the v2-cleaned name and tag (A1) replace the 1.0 filter
            name, tag = x1["name"], x1.get("tag", tag)
        # -- crews 2.0 --
        if any(_collapse(x["name"]) == _collapse(name) for x in live):
            raise ValueError("a crew with that name already exists")
        if tag and any(x["tag"] == tag for x in live):
            raise ValueError(f"the tag {tag} is taken")
        if p["money"] < cs["create_fee"]:
            raise ValueError(f'not enough money: founding a crew costs {_money(c, cs["create_fee"])}')
        cid = hashlib.sha256(base["sig"].encode()).hexdigest()[:10]
        return dict(base, type="crew_create", crew=cid, name=name, tag=tag, fee=cs["create_fee"],
                    **{k: v for k, v in x1.items() if k not in ("name", "tag")}), \
            (f'crew {name} founded' + (f' for {_money(c, cs["create_fee"])}' if cs["create_fee"] else "")
             + ": you lead it. Anyone can join until you change who can join")
    if action == "crew_rules":
        if not mine:
            raise ValueError("only the crew's leader can change its rules")
        can(mine, "access", "change who can join", "only the crew's leader can change its rules")
        mode, gate = str(params.get("mode") or ""), str(params.get("gate") or "all")
        if mode not in CREW_MODES:
            raise ValueError("pick who can join: open, invite or test")
        if gate not in CREW_GATES:
            raise ValueError("pick all or any")
        raw = params.get("reqs") if isinstance(params.get("reqs"), list) else []
        reqs = []
        for code in raw:
            q = crew_req_parse(code)
            if not q:
                raise ValueError("one of the requirements is not valid")
            if q["type"] == "stat" and q["metric"] in RP_CREW_STATS and (not rp_on(c, day=local_day(t_now)) or rp_testers(c)):
                raise ValueError("roleplay is not open yet: pick another requirement")
            if q["type"] == "time" and q["route"] not in (result.get("best") or {}):
                raise ValueError("pick a route from the list")
            if q["code"] not in reqs:
                reqs.append(q["code"])
        if len(reqs) > cs["max_requirements"]:
            raise ValueError(f'at most {cs["max_requirements"]} requirements')
        if mode == "test" and not reqs:
            raise ValueError("an entry test needs at least one requirement")
        if mode != "test":
            reqs = []
        x1 = _cm.check_v1(cb, mine, sid, action, params, t_now) if _cm is not None else {}     # -- crews 2.0 --
        if (mode, gate, reqs) == (mine["mode"], mine["gate"], mine["reqs"]) and "review" not in x1:
            raise ValueError("those are the rules already")
        need = {"all of": "all of the requirements", "one of": "one of the requirements", "": "the requirement"}[
            _crew_gate_text(dict(mine, mode=mode, gate=gate, reqs=reqs))]
        words = {"open": "anyone can join", "invite": "only drivers you invite can join",
                 "test": f"drivers who meet {need} join by themselves"}
        return dict(base, type="crew_rules", crew=mine["id"], mode=mode, gate=gate, reqs=reqs, **x1), \
            f'rules of {mine["name"]} saved: {words[mode]}'
    if action in ("crew_join", "crew_withdraw"):
        cr = crews.get(str(params.get("crew") or ""))
        if not cr or cr["closed"]:
            raise ValueError("that crew no longer exists")
        a = apps.get(sid)
        pending = a if a and a["state"] == "pending" else None
        if action == "crew_withdraw":
            if not pending or pending["crew"] != cr["id"]:
                raise ValueError("you have no open application to that crew")
            return dict(base, type="crew_withdraw", crew=cr["id"]), f'application to {cr["name"]} withdrawn'
        if mine:
            raise ValueError("you are in this crew already" if mine["id"] == cr["id"] else f'you are in the crew {mine["name"]}: leave it first')
        inv = cr["invites"].get(sid)
        invited = inv is not None and t_now - inv["t"] <= cs["invite_s"]
        room = len(cr["members"]) < cs["max_members"]
        if sid in cr["kicked"] and not invited:
            raise ValueError(f'{cr["name"]} removed you: only an invite from its leader gets you back in')
        entry = v1(cr, dict(base, type="crew_join", crew=cr["id"]))     # -- crews 2.0 -- (the note, the caps)
        if invited or cr["mode"] == "open":
            if not room:
                raise ValueError(f'{cr["name"]} is full ({cs["max_members"]} drivers)')
            return entry, f'you joined {cr["name"]}'
        if cr["mode"] == "invite":
            raise ValueError(f'{cr["name"]} only takes drivers its leader invites')
        if pending and pending["crew"] == cr["id"]:
            raise ValueError("you applied already: you join by yourself as soon as you pass")
        if room and result["crew_passes"](cr, sid):
            return entry, f'you passed the entry test of {cr["name"]} and joined'
        gate = _crew_gate_text(cr)
        until = now_ts(t_now + cs["apply_s"])[:10]
        msg = (f'applied to {cr["name"]}: you join by yourself as soon as you meet {gate + " " if gate else ""}its '
               f'requirement{"s" if gate else ""}' + ("" if room else " and a place is free") + f' (until {until})')
        if pending:
            other = crews.get(pending["crew"])
            msg += f'. Your application to {other["name"] if other else "the other crew"} is withdrawn'
        return entry, msg
    if action == "crew_invite":
        if not mine:
            raise ValueError("only the crew's leader can invite")
        can(mine, "invite", "invite", "only the crew's leader can invite")
        to = _resolve_name(result, params.get("to"))
        if to == sid:
            raise ValueError("you are in your crew already")
        if to in mine["members"]:
            raise ValueError(f'{people[to]["driver"]} is in your crew already')
        inv = mine["invites"].get(to)
        if inv is not None and t_now - inv["t"] <= cs["invite_s"]:
            raise ValueError(f'{people[to]["driver"]} is invited already (until {now_ts(inv["t"] + cs["invite_s"])[:16]})')
        if sum(1 for i in mine["invites"].values() if t_now - i["t"] <= cs["invite_s"]) >= cs["max_members"]:
            raise ValueError(f'{cs["max_members"]} invites are open: wait until some are answered or run out')
        return v1(mine, dict(base, type="crew_invite", crew=mine["id"], to=to)), \
            f'{people[to]["driver"]} is invited to {mine["name"]} for {cs["invite_s"] // 3600} hours'
    if action == "crew_leave":
        if not mine:
            raise ValueError("you are not in a crew")
        rest = [s for s in mine["members"] if s != sid]
        tail = ("" if mine["owner"] != sid else
                (f': {people[rest[0]]["driver"]} leads it now' if rest else ": you were its last member, so the crew is closed"))
        return v1(mine, dict(base, type="crew_leave", crew=mine["id"])), f'you left {mine["name"]}{tail}'
    if action == "crew_kick":
        if not mine:
            raise ValueError("only the crew's leader can remove members")
        want = _collapse(params.get("to"))
        hits = [s for s in mine["members"] if s != sid and _collapse(people[s]["driver"]) == want]
        if cb is None and mine["owner"] != sid:
            raise ValueError("only the crew's leader can remove members")
        if len(hits) != 1:
            raise ValueError("pick a member of your crew")
        can(mine, "kick", "remove members", "only the crew's leader can remove members", hits[0])    # -- crews 2.0 --
        return v1(mine, dict(base, type="crew_kick", crew=mine["id"], to=hits[0])), \
            f'{people[hits[0]]["driver"]} is out of {mine["name"]}: only an invite from you gets them back in'
    raise ValueError("unknown action")


# ---------------------------------------------------------------- EVO Roleplay 6.0 (2026-12-20, design section 5)
_RP_MODS = {}                       # "evo_rp" / "evo_world" -> module or None (imported on first use, never at import)
_RP_LOCK = threading.Lock()
_RP_CACHE = {"world": None, "cells": None}          # (path, mtime, value): read once per process, again on a change


def _rp_num(v, default=0.0):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def _rp_tier_key(pct):
    return f"{_rp_num(pct):g}"


def _rp_mod(name="evo_rp"):
    """evo_rp / evo_world (the shared pure modules, copied next to this script at deploy), imported on first use; None
    when missing: roleplay then stays off and every other part of the career works as before."""
    if name not in _RP_MODS:
        mod = None
        try:
            mod = importlib.import_module(name)
        except ImportError:
            path = os.path.join(HERE, name + ".py")
            if os.path.isfile(path):
                try:
                    spec = importlib.util.spec_from_file_location(name, path)
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                except Exception:       # noqa: BLE001 - a broken copy must not take the career down
                    mod = None
        _RP_MODS[name] = mod
        # -- newjobs --
        if name == "evo_rp" and mod is not None:        # the special jobs hook themselves into evo_rp; without the
            try:                                        # file (or with a broken one) there are none
                importlib.import_module("evo_newjobs")
            except Exception:           # noqa: BLE001
                pass
        # -- newjobs --
    return _RP_MODS[name]


# ---------------------------------------------------------------- 6.2 modules: loading and the pause (K29, K47, K49)
_MOD62 = {}                 # 2026-12-20 (6.2) name -> ((path, mtime_ns, size), module, sha12): loaded modules only
_MOD62_LOGGED = {}          # name -> the failure last logged (a failed load is logged once per key, never cached)
MOD62_NAMES = ("evo_cars", "evo_police2", "evo_crews", "evo_challenges", "evo_progress")     # K38 load order
MOD62_NAMES += ("evo_stars",)         # -- stars --
RP_WORLD62 = "rp_world_62.json"     # P2 8.2: the frozen world for old jobs, required with evo_progress
PAUSE_ANSWER = "the career is paused for a moment: nothing was done, try again in a few minutes"    # K47, K48


def _mod62(name):
    """2026-12-20 (6.2) K49: a 6.2 module, loaded by path from this script's folder (never through sys.path or
    sys.modules), cached by (path, mtime_ns, size) so a changed file is loaded again by the next compute. A missing
    or failing load is never cached (the next compute tries again) and is logged once per key. None when it does
    not load."""
    path = os.path.join(HERE, name + ".py")
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        _MOD62.pop(name, None)
        _mod62_log(name, ("missing", path), f"{name}.py is missing")
        return None
    hit = _MOD62.get(name)
    if hit is not None and hit[0] == key:
        return hit[1]
    try:
        with open(path, "rb") as f:
            src = f.read()
        mod = types.ModuleType("evo62_" + name)
        mod.__file__ = path
        exec(compile(src, path, "exec"), mod.__dict__)      # noqa: S102 - our own module file, next to this one
    except Exception as ex:             # noqa: BLE001 - a broken copy is a pause (or degraded crews), never a crash
        _MOD62.pop(name, None)
        _mod62_log(name, key, f"{name}.py does not load: {type(ex).__name__}: {ex}"[:300])
        return None
    _MOD62[name] = (key, mod, hashlib.sha256(src).hexdigest()[:12])
    _MOD62_LOGGED.pop(name, None)
    return mod


# -- missions --
def _missions_at(c, day):
    """evo_missions' rules of one local day; None without a dated row that has started (the module is not loaded then)."""
    blk = c.get("missions") if isinstance(c, dict) else None
    if not isinstance(blk, dict) or not blk.get("changes"):
        return None
    m = _mod62("evo_missions")
    return m.at(c, day) if m is not None else None
# -- missions --


def _mod62_log(name, key, msg):
    if _MOD62_LOGGED.get(name) != key:
        _MOD62_LOGGED[name] = key
        print("career: " + msg)


def _mod62_shas():
    """{module name: sha256[:12]} of the 6.2 modules loaded now (result["mods"], freeroam_health.json, K49)."""
    return {n: _MOD62[n][2] for n in sorted(_MOD62)}


def _dated62(v):
    """A 6.2 start or from ("YYYY-MM-DD HH:MM:SS", local; a bare day = its midnight) -> epoch, else None."""
    if not isinstance(v, str) or not v.strip():
        return None
    s = v.strip()
    s = s + " 00:00:00" if DAY_RE.match(s) else s
    if not TS_RE.match(s) or len(s) != 19:
        return None
    t = _epoch(s)
    return t or None


def _required62(c, now):
    """K29: the modules compute() needs at `now`, in load order: evo_cars from rent.start, evo_police2 from the first
    police2 row, evo_progress (+ rp_world_62.json) from progress.start, evo_challenges from challenges.start.
    evo_crews is not listed: without it crews 2.0 runs degraded (K48), the career goes on. Never raises."""
    out = []
    try:
        n = float(now if now is not None else time.time())
        c = c if isinstance(c, dict) else {}

        def blk(k):
            return c.get(k) if isinstance(c.get(k), dict) else {}

        def started(k):
            t = _dated62(blk(k).get("start"))
            return t is not None and t <= n

        if started("rent"):
            out.append("evo_cars")
        rows = blk("police2").get("changes")
        froms = [_dated62(r.get("from")) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        if any(f is not None and f <= n for f in froms):
            out.append("evo_police2")
        # -- police stops --
        rows = blk("police_stops").get("changes")
        froms = [_dated62(r.get("from")) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        if any(f is not None and f <= n for f in froms):
            out.append("evo_stops")
        # -- police stops --
        # -- property --
        if started("property") and blk("property").get("enabled") is True:
            out.append("evo_property")
        # -- property --
        if started("challenges"):
            out.append("evo_challenges")
        if started("progress"):
            out.append("evo_progress")
        # -- condition --
        if started("condition") and blk("condition").get("enabled") is True:
            out.append("evo_condition")
        # -- condition --
        # -- story --
        st_at = _story_start(c)         # without the module the chapters already paid would be taken back
        if st_at is not None and st_at <= n:
            out.append("evo_story")
        # -- story --
        # -- social --
        if any(f is not None and f <= n for f in (_dated62(x.get("from")) for x in blk("social").values()
                                                  if isinstance(x, dict))):
            out.append("evo_social")
        # -- social --
        # -- missions --
        rows = blk("missions").get("changes")
        froms = [_dated62(r.get("from")) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        if any(f is not None and f <= n for f in froms):
            out.append("evo_missions")
        # -- missions --
    except Exception:                   # noqa: BLE001 - paused() must never raise
        return out
    return out


# -- social --
def _social(c, now):
    """evo_social while sending money or paid help is open at `now`, else None (then it is not even loaded)."""
    b = c.get("social") if isinstance(c.get("social"), dict) else {}
    if not any(isinstance(x, dict) and x.get("enabled") is True and x.get("from") for x in b.values()):
        return None
    m = _mod62("evo_social")
    return m if m is not None and m.rules_doc(c, float(now or time.time())) else None


def _social_doc(fn, c, now, *a):
    """evo_social.<fn>(*a) for the export while a part is open. Only something to show: a fault never stops the export."""
    try:
        so = _social(c, now)
        return getattr(so, fn)(*a) if so is not None else None
    except Exception as ex:             # noqa: BLE001
        _mod62_log("evo_social." + fn, repr(ex), f"evo_social.{fn} failed: {ex!r}")
        return None


def _social_check(result, c, sid, p, action, params, base, t_now):
    """check_action for soc_send (a driver's action) and soc_help (the website's own item)."""
    so = _social(c, t_now)
    if so is None:
        raise ValueError("this is not open yet")
    day = base["ts"][:10]
    if action == "soc_send":
        to = _resolve_name(result, params.get("to"))
        q = result["people"][to]
        x = so.check_send(c, p, q, params.get("amount"), t_now, day)
        return dict(base, type="soc_send", to=to, to_name=str(q["driver"])[:40], **x), \
            f'{_money(c, x["amount"])} sent to {q["driver"]}' + (f' ({_money(c, x["fee"])} fee)' if x["fee"] else "")
    tpk = str(params.get("target_pk") or "")
    hits = [x for x, q in result["people"].items() if tpk and q.get("name_ts") and private_key(x) == tpk]
    if len(hits) != 1:
        raise ValueError("no career under that name")
    q, R = result["people"][hits[0]], _rp_mod()
    litre = _rp_num(R.rules(c, day)["fuel"].get("price_per_l"), 0) if R is not None and rp_on(c, "fuel", day) else 0
    x = so.check_help(c, p, q, params, t_now, day, litre)
    return dict(base, type="soc_help", to=hits[0], to_name=str(q["driver"])[:40], **x), \
        f'you helped {q["driver"]}: {_money(c, x["pay"])}'
# -- social --


def _any62(c):
    """2026-12-20 (6.2): True when a 6.2 part has a start or a dated row (EstDays and PairLog are built only then)."""
    if not isinstance(c, dict):
        return False
    for k in ("rent", "progress", "challenges"):
        b = c.get(k)
        if isinstance(b, dict) and b.get("start"):
            return True
    b = c.get("police2")
    if isinstance(b, dict) and b.get("changes"):
        return True
    cr = c.get("crews")
    v2 = cr.get("v2") if isinstance(cr, dict) else None
    return bool(isinstance(v2, dict) and v2.get("changes"))


def paused(c=None, now=None):
    """2026-12-20 (6.2) K47: "career paused: <module>" when a module the career needs at `now` (K29) is missing or
    does not load, else None. Reads the config, loads through _mod62, computes nothing, never raises. The relay asks
    before each pull and skips the round while it answers."""
    try:
        if c is None:
            c = config()
        for name in _required62(c, now):
            if _mod62(name) is None:
                return f"career paused: {name}"
            if name == "evo_progress" and not os.path.isfile(os.path.join(HERE, RP_WORLD62)):
                return f"career paused: {RP_WORLD62}"
        return None
    except Exception as ex:             # noqa: BLE001 - never raises (a broken config is a pause, not a crash)
        return f"career paused: {type(ex).__name__}"


# -- crews 2.0 --
def crews2_was_on(c):
    """2026-12-20 (6.2) crews2 F2 hook 2: a raw config read, True when any crews.v2.changes row has enabled true (the
    book is then required: without it crews 2.0 runs degraded). Checks every type on the way: cannot raise."""
    cr = c.get("crews") if isinstance(c, dict) else None
    v2 = cr.get("v2") if isinstance(cr, dict) else None
    rows = v2.get("changes") if isinstance(v2, dict) else None
    return isinstance(rows, list) and any(isinstance(r, dict) and r.get("enabled") is True for r in rows)
# -- crews 2.0 --


# -- challenges 2.0 --
class _Ctx62:
    """2026-12-20 (6.2) the ctx C2's Book reads with getattr (F10): keyword lambdas; a missing key reads as None."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return None
# -- challenges 2.0 --


# -- cars --
def car_key(name):
    """2026-12-20 (6.2) CARS 1.5: evo_cars.car_key (a one-line delegate; "" without the module)."""
    m = _mod62("evo_cars")
    return m.car_key(name) if m is not None else ""


def rent_rules(c):
    """2026-12-20 (6.2) CARS 2.3: evo_cars.rent_rules (bounded; the raw block without the module)."""
    m = _mod62("evo_cars")
    return m.rent_rules(c) if m is not None else dict(DEFAULTS["rent"], start_t=None)


def _car_aliases(c):
    s = c.get("shop") if isinstance(c.get("shop"), dict) else {}
    return s.get("car_names") if isinstance(s.get("car_names"), dict) else {}


def resolve_car(c, name, car_id=""):
    """2026-12-20 (6.2) CARS 1.5: an app car name -> {"id", "name", "cls", "variant"} of a dealer car, or None (never
    fuzzy; shop.car_names aliases win)."""
    m = _mod62("evo_cars")
    if m is None:
        return None
    sh = shop(c)
    return m.resolve(m.car_map(sh, _car_aliases(c)), sh, name, car_id)


def car_use_action(result, c, sid, p, params, base):
    """2026-12-20 (6.2) CARS 3.1: the system item rp_car_use -> a car_use entry (the pieces the app saw, bounded; a
    piece whose end the Nords log shows the driver away is dropped). Never through rp_action."""
    m = _mod62("evo_cars")
    t = base["t"]
    rr = m.rent_rules(c) if m is not None else None
    if rr is None or not m.rent_live(rr, t):
        raise ValueError("the car link is not open yet")
    pieces = m.clean_pieces(params.get("pieces") if isinstance(params, dict) else None, rr, t, rr["start_t"],
                            lambda to: rp_on_nords(sid, to))
    if not pieces:
        raise ValueError("no car time to record")
    return dict(base, type="car_use", pieces=pieces), f"car time noted ({_pl(len(pieces), 'piece')})"
# -- cars --


def rp_testers(c):
    """roleplay.testers (the owner 2026-12-20, tester release): career display names; while the list is not empty only these
    drivers can use roleplay, and nothing that would show or change for anyone else is switched on (crew weekly goals,
    crew stats and crew job counts stay as with roleplay off). [] = open to everybody."""
    blk = c.get("roleplay") if isinstance(c, dict) else None
    raw = blk.get("testers") if isinstance(blk, dict) else None
    if not isinstance(raw, list):
        return []
    return [n.strip().casefold() for n in raw if isinstance(n, str) and n.strip()]


def rp_tester_ok(c, p):
    """May this player (a people row) use roleplay? Always True when no testers list is set."""
    tl = rp_testers(c)
    return not tl or str((p or {}).get("driver") or "").strip().casefold() in tl


def rp_on(c, part=None, day=None):
    """Roleplay (and one part: jobs, cameras, licence, fuel, police, map) on in this config? The raw block is read first:
    with the switch off evo_rp is never even imported."""
    blk = c.get("roleplay") if isinstance(c, dict) else None
    if not isinstance(blk, dict) or not (blk.get("enabled") or blk.get("changes")):
        return False
    R = _rp_mod()
    return bool(R is not None and R.is_on(c, part, day or local_day()))


def rp_paths(c):
    """(world file, counted cells file): roleplay.world ('' = eifel_world.json next to this script, a relative path is
    taken from here) and eifel_cells.json in the same folder."""
    blk = (c.get("roleplay") if isinstance(c, dict) else None) or {}
    world = str(blk.get("world") or "") or RP_WORLD
    if not os.path.isabs(world):
        world = os.path.join(HERE, world)
    return world, os.path.join(os.path.dirname(world), RP_CELLS)


def _rp_mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def rp_world(c):
    """The world (an evo_world.World; the raw dict when evo_world is missing, jobs then count straight-line km) read
    the first time a roleplay action needs it, once per process, again only when the file changes. None without it."""
    path = rp_paths(c)[0]
    mt = _rp_mtime(path)
    if mt is None:
        return None
    with _RP_LOCK:
        hit = _RP_CACHE["world"]
        if hit and hit[0] == path and hit[1] == mt:
            return hit[2]
        W = _rp_mod("evo_world")
        try:
            if W is not None:
                w = W.load_world(path)
            else:
                with open(path, encoding="utf-8") as f:
                    w = json.load(f)
        except (OSError, ValueError, KeyError, TypeError):
            return None
        _RP_CACHE["world"] = (path, mt, w)
        return w


# -- map editor --
def _map_edits(c):
    """2026-12-22: (evo_mapedit, the edits doc), or (None, None): no module, switched off (map_edits.enabled false), no
    edits, or a map that is only the raw dict. A broken file never gets here (evo_mapedit.load)."""
    M = _rp_mod("evo_mapedit")
    if M is None or not M.enabled(c) or _rp_mod("evo_world") is None:
        return None, None
    doc = M.load(HERE)[0]
    return (M, doc) if doc["items"] else (None, None)
# -- map editor --


def rp_counted(c):
    """The counted road cells (eifel_cells.json next to the world file; the exports never need the 5 MB world)."""
    path = rp_paths(c)[1]
    mt = _rp_mtime(path)
    with _RP_LOCK:
        hit = _RP_CACHE["cells"]
        if hit and hit[0] == path and hit[1] == mt:
            return hit[2]
        cells = frozenset()
        if mt is not None:
            try:
                with open(path, encoding="utf-8") as f:
                    cells = frozenset(str(x) for x in json.load(f))
            except (OSError, ValueError, TypeError):
                cells = frozenset()
        _RP_CACHE["cells"] = (path, mt, cells)
        return cells


def rp_crew_jobs_week(result, members):
    """Section 5b: jobs the crew's members did this week (a capped job counts too: it was driven)."""
    week = week_of(result.get("today") or local_day())
    people = result["people"]
    return sum(((people[s].get("rp") or {}).get("week") or {}).get(week, [0])[0] for s in members if s in people)


def _rp_wget(world, key):
    v = world.get(key) if isinstance(world, dict) else getattr(world, key, None)
    return v if isinstance(v, list) else []


def _rp_new_state():
    return {"cells": set(), "cell_days": {}, "tiers": {}, "cars": [], "jobs": {}, "job_days": {}, "jobs_n": 0,
            "earned": 0, "week": {}, "debt": 0, "debt_paid": 0, "fines": [], "fines_n": 0, "fines_money": 0, "fines_voided": 0,
            "fine_log": [], "lic": None, "fuel_l": 0.0, "fuel_money": 0, "refuels": 0, "fuel_log": [], "courses": 0,
            "course_money": 0, "bust_days": {}, "bust_pairs": {}, "busts_n": 0, "bust_money": 0, "bust_log": [],
            "busted": [], "busted_n": 0, "busted_money": 0}


def _rp_of(p, make=False):
    """A driver's roleplay state (compute keeps it in p["rp"], made by the first rp_* entry), else None."""
    s = p.get("rp")
    if s is None and make:
        s = p["rp"] = _rp_new_state()
    return s


def _rp_wanted(R, r, s, now):
    if not s or not s["fines"]:
        return 0
    return R.wanted_level(s["fines"], now, r, since=_rp_since(s))


# -- stars --
def _rp_since(s):
    """Fines up to this moment give no star: the last bust, or the last time the stars were paid off (rp_stars)."""
    bust, paid = s["busted"][-1] if s["busted"] else None, s.get("cleared")
    return max(bust, paid) if bust is not None and paid is not None else bust if paid is None else paid


def _stars_block(R, ST, r, sr, s, now, today):
    """The private "stars" block: fades (when each star goes) while wanted, + the day's count and the last payment
    while paying off is on. None = nothing to say (the export stays as it was)."""
    if ST is None:
        return None
    out = {}
    try:
        fd = ST.fades(s["fines"], now, r, _rp_since(s), R.wanted_level) if s["fines"] else []
    except Exception as ex:             # noqa: BLE001 - only a countdown: it never stops the export
        _mod62_log("evo_stars", "fades", f"star countdown failed: {type(ex).__name__}: {ex}"[:300])
        fd = []
    if fd:
        out["fades"] = fd
    if sr is not None:
        out["today"] = (s.get("stars_days") or {}).get(today, 0)
        if s.get("stars_last"):
            out["last"] = dict(s["stars_last"])
    return out or None
# -- stars --


def _rp_lic(R, r, s, day):
    lic = (s or {}).get("lic") or R.Licence(r)
    return lic.to_dict(day)


def rp_wanted_next(people, sids, r, now):
    """The next moment a wanted level changes (a star fades, the repeat window closes) -> epoch, None = never.
    compute() adds it to next_clock, so the export follows the stars without a minute-by-minute rewrite."""
    if r is None:
        return None
    w = r["wanted"]
    decay = max(1.0, _rp_num(w.get("decay_min"), 10)) * 60
    win = _rp_num(w.get("repeat_window_min"), 15) * 60
    rep = _int(w.get("repeat_fines")) > 0
    best = None
    for sid in sids:
        s = (people.get(sid) or {}).get("rp")
        if not s:
            continue
        since = _rp_since(s)            # -- stars --
        for f in s["fines"]:
            if since is not None and f["t"] <= since:
                continue
            for x in [f["t"] + k * decay for k in range(1, max(0, f["wanted"]) + 1)] + ([f["t"] + win] if rep else []):
                if x > now and (best is None or x < best):
                    best = x
    return best


def rp_bust_share(officer_pay, fine, taken):
    """Review 20/12: the officer gets officer_pay only when the target paid the whole fine, else the same share of
    what the target's wallet held (the rest of the fine is the target's debt and pays the officer nothing), so a
    bust of a broke second account creates no money."""
    officer_pay, fine, taken = max(0, int(officer_pay)), max(0, int(fine)), max(0, int(taken))
    if fine <= 0 or taken >= fine:
        return officer_pay
    return officer_pay * taken // fine


def _rp_events(v):
    """The app's events (a count or a short list of rows, evo_actions._rp_events) -> a count; -1 = malformed."""
    if isinstance(v, list):
        return len(v)
    if v is None:
        return 0
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return -1
    return int(v)


def _pl(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


# ── 2026-12-20 hotfix (6.0 review ZC-01): roleplay counts only on the Nords (Eifel free roam) server ──
RP_NORDS_SLACK_S = 300          # app/box/relay delays: an action this long before a join or after a leave still counts
RP_NORDS_TAIL = 32 << 20        # the last 32 MB of the Nords server log (about a week)
_RP_NORDS = {"key": None, "at": 0.0, "events": {}}
_RP_JOIN_RE = re.compile(rb"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})[^\]]*\] \[gameplay\] \[info\] (7656119\d{10}) connected \(true\) on car ")
_RP_LEAVE_RE = re.compile(rb"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})[^\]]*\] .*Destroying Car\(\d+\) By ConnectionID \(.*(7656119\d{10})\)")
# ZC-01b: EVO 0.10 writes no "connected (true) on car" line; a join is "Creating Car (<name>\t<sid>)" (also right after a
# garage car swap, "Destroying Car(N) By ID": same session), and a server start ("Build release") ends every session.
_RP_JOIN10_RE = re.compile(rb"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})[^\]]*\] \[server\] \[info\] (?:\[[^\]]*\] )?\[ServerVehicleSystem\]\[[^\]]*\] Creating Car \([^\t\r\n]*\t(7656119\d{10})\)\s*$")
_RP_RESTART_RE = re.compile(rb"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})[^\]]*\] \[others\] \[info\] Build release ")


def _rp_nords_log():
    """The Nords server log the board reads (config.json "log_path", the only key read), else None."""
    try:
        with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
            path = json.load(f).get("log_path")
        return path if isinstance(path, str) and os.path.isfile(path) else None
    except (OSError, ValueError, AttributeError):
        return None


def _rp_nords_events(path):
    """{sid: [(epoch, "join"|"leave"), ...], "*": [(epoch, "restart"), ...]} from the log tail, cached per process for
    20 s while the log grows."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return None
    now = time.time()
    if _RP_NORDS["key"] == (path, size) or (_RP_NORDS["key"] and _RP_NORDS["key"][0] == path and now - _RP_NORDS["at"] < 20):
        return _RP_NORDS["events"]
    ev = {}
    try:
        with open(path, "rb") as f:
            f.seek(max(0, size - RP_NORDS_TAIL))
            data = f.read(RP_NORDS_TAIL)
    except OSError:
        return None
    for line in data.split(b"\n"):
        if b"connected (true) on car " in line:
            kind, rx = "join", _RP_JOIN_RE              # EVO 0.9
        elif b"Creating Car (" in line:
            kind, rx = "join", _RP_JOIN10_RE            # EVO 0.10+ (ZC-01b)
        elif b"By ConnectionID (" in line:
            kind, rx = "leave", _RP_LEAVE_RE
        elif b"Build release" in line:
            kind, rx = "restart", _RP_RESTART_RE        # ZC-01b: the server (re)started
        else:
            continue
        m = rx.match(line.rstrip(b"\r"))
        if not m:
            continue
        try:
            at = time.mktime(time.strptime(m.group(1).decode("ascii"), "%Y-%m-%d %H:%M:%S"))
        except (ValueError, OverflowError):
            continue
        ev.setdefault("*" if kind == "restart" else m.group(2).decode("ascii"), []).append((at, kind))
    _RP_NORDS.update(key=(path, size), at=now, events=ev)
    return ev


def rp_on_nords(sid, t, path=None):
    """True: the Nords log shows this driver connected at epoch t (+-RP_NORDS_SLACK_S). False: it shows they were not.
    None: no log to read (the box, a test without one): then nothing is blocked."""
    path = path or _rp_nords_log()
    ev = _rp_nords_events(path) if path else None
    if ev is None:
        return None
    start = None
    since = float("-inf")      # ZC-01b: the last server start; a leave without a join in the tail began after it
    for at, kind in sorted(ev.get(str(sid), []) + ev.get("*", [])):
        if kind == "restart":
            if start is not None and start - RP_NORDS_SLACK_S <= t <= at + RP_NORDS_SLACK_S:
                return True             # the restart ended that session
            start, since = None, at
            continue
        if kind == "join":
            if start is not None and start - RP_NORDS_SLACK_S <= t <= at + RP_NORDS_SLACK_S:
                return True             # a join without a leave before it: that session ended here at the latest
            start = at
        else:
            first = start if start is not None else since      # a leave whose join is older than the tail
            if first - RP_NORDS_SLACK_S <= t <= at + RP_NORDS_SLACK_S:
                return True
            start = None
    return bool(start is not None and t >= start - RP_NORDS_SLACK_S)


# -- police2 --
def rp_nords_join_before(sid, t, path=None):
    """2026-12-20 (6.2) 2.10 W.2: the start (epoch, int) of the driver's Nords session at epoch t: the first join of a
    row of joins with no leave and no server restart between them (a garage swap is one session, REVIEW_62 #19).
    None: no join before t in the log tail, or no log to read (the box)."""
    path = path or _rp_nords_log()
    ev = _rp_nords_events(path) if path else None
    if ev is None:
        return None
    start = None
    for at, kind in sorted(ev.get(str(sid), []) + ev.get("*", [])):
        if at > t:
            break
        if kind == "join":
            if start is None:
                start = at
        else:                           # a leave or a restart ends the session
            start = None
    return int(start) if start is not None else None
# -- police2 --


# -- progression 2.0 --
def _locks62(c, day):
    """P2 hook 17 (5.8): False when P2's dated row lifts the licence locks at `day` (eff = suspended and this)."""
    pr = c.get("progress") if isinstance(c.get("progress"), dict) else {}
    if not pr.get("start"):
        return True
    PG = _mod62("evo_progress")
    try:
        return True if PG is None else bool(PG.licence_locks(c, day))
    except Exception:                   # noqa: BLE001 - the 6.1 rule
        return True
# -- progression 2.0 --


def _rp_site_end(site, t_now):
    """When a job's drive ended on the website's clock: its "site" stamp's "at", at most RP_SITE_AT_MAX_S back and
    never after t_now (the claim's processing time); t_now without a stamp (a 6.0 website). Review 20/12; 2026-12-20
    (6.1 r3, D8e): also where the Nords gate judges a job claim's presence."""
    if not isinstance(site, dict):
        return t_now
    return min(t_now, max(t_now - RP_SITE_AT_MAX_S, _rp_num(site.get("at"), t_now)))


# -- condition --
def _job_times(e, t):
    """(end, start) epochs of a job entry, as the fold reads them."""
    ok = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)      # noqa: E731
    te = float(e["t_end"]) if ok(e.get("t_end")) else t
    t0 = e.get("t_start")
    return te, float(t0) if ok(t0) and t0 <= te else te - max(0, _int(e.get("secs")))
# -- condition --


def rp_action(result, c, sid, p, action, params, base):
    """check_action for the roleplay kinds -> (ledger entry, message), ValueError otherwise. Every amount is decided
    here from evo_rp, the world file and this career; from the app only the drive itself is taken (secs, km, stars,
    speed), and only after it passed evo_rp's plausibility checks."""
    if action == "rp_tp":               # 6.1 (2026-12-20): the website's teleport rows. Route names are no roleplay part:
        rows = set()                    # taken with every switch off too; no money, no roleplay state, only stored
        for r in params.get("tps") if isinstance(params, dict) and isinstance(params.get("tps"), list) else []:
            row = _tp_row(r)
            if row and base["t"] - TP_ROW_AGE_S <= row[3] <= base["t"] + TP_ROW_AHEAD_S:
                rows.add(tuple(round(v, 1) for v in row))
        rows = sorted(rows, key=lambda r: (r[3], r))[-TP_ROWS_PER_ENTRY:]
        if not rows:
            raise ValueError("no teleports")
        return dict(base, type="rp_tp", tps=[list(r) for r in rows]), \
            f"{_pl(len(rows), 'teleport')} noted for the route names"
    R = _rp_mod()
    day = base["ts"][:10]
    if R is None or not rp_on(c, day=day):
        raise ValueError("roleplay is not open yet")
    if not rp_tester_ok(c, p):          # tester release (the owner 2026-12-20)
        raise ValueError("roleplay is open for testers only for now")
    # -- speed rules --
    params = params if isinstance(params, dict) else {}
    t_hit = min(base["t"], _rp_num(params.get("at"), base["t"]))     # when the website queued it, like the fold reads it
    if action == "rp_course" and result.get("cruise") is not None and result["cruise"].at(sid, t_hit):
        raise ValueError("cruise was on")
    if action == "rp_cruise":           # before the Nords check: "off" also counts from a driver who just left
        srm = _rp_mod("evo_speedrules")
        if srm is None:
            raise ValueError("cruise is not open yet")
        on = params.get("on") is True
        if on and rp_on_nords(sid, t_hit) is False:
            raise ValueError("roleplay only counts on the ChilledDVS Eifel free roam (the Nords server)")
        r0 = R.rules(c, day)
        fields, msg = srm.check_cruise(result.get("cruise"), sid, on, c, t_hit, day,
                                       _rp_wanted(R, r0, _rp_of(p) or _rp_new_state(), t_hit))
        return dict(base, type="rp_cruise", **fields), msg
    # -- speed rules --
    t_on = base["t"]                    # 2026-12-20 (6.1 r3, D8e): a job claim is judged where its drive ended (the
    if action == "rp_job" and isinstance(params, dict):      # website's stamp, bounded): it may be handed over after
        t_on = _rp_site_end(params.get("site"), t_on)       # the driver left; the other kinds: at processing time
    # -- group jobs --
    GJ = _mod62("evo_groups") if action == "rp_group" else None
    if GJ is not None:                  # judged where the drive ended, like a job claim
        t_on = GJ.drive_end(params, t_on)
    # -- group jobs --
    if rp_on_nords(sid, t_on) is False:     # 2026-12-20 hotfix (6.0 review ZC-01)
        raise ValueError("roleplay only counts on the ChilledDVS Eifel free roam (the Nords server)")
    r = R.rules(c, day)
    s = _rp_of(p) or _rp_new_state()
    t_now = base["t"]
    params = params if isinstance(params, dict) else {}
    lic_on = R.is_on(r, "licence")
    # -- group jobs --
    if action == "rp_group":
        if GJ is None:
            raise ValueError("group jobs are not open yet")
        return GJ.engine_check({"money": _money, "on_nords": rp_on_nords, "world": rp_world, "key": private_key,
                                "locked": lic_on and _rp_lic(R, r, s, day)["suspended"] and _locks62(c, day)},
                               result, c, sid, params, base, s)
    # -- group jobs --
    if action == "rp_cells":
        if not R.is_on(r, "map"):
            raise ValueError("map driven is not open yet")
        cells = params.get("cells")
        new = sorted({x for x in cells if isinstance(x, str) and RP_CELL_RE.match(x)} - s["cells"]) \
            if isinstance(cells, list) else []
        if not new:
            raise ValueError("no new map cells")
        left = RP_CELLS_PER_DAY - s["cell_days"].get(day, 0)
        if left <= 0:
            raise ValueError("that is enough new road for one day: the rest counts tomorrow")
        counted = rp_counted(c)
        later = max(0, len(new) - left)
        if later:                       # 6.1 (review F1): at the day's cap the counted road is kept first (then the
            new = sorted(sorted(new, key=lambda x: (x not in counted, x))[:left])     # rest), each in id order
        add = sum(1 for x in new if x in counted)
        pct = round((len(s["cells"] & counted) + add) * 100.0 / len(counted), 2) if counted else 0.0
        tiers = [{"pct": x["pct"], "pay": max(0, _int(x.get("pay"))), "title": str(x.get("title") or "")[:40]}
                 for x in R.tiers_reached(pct, r) if _rp_tier_key(x["pct"]) not in s["tiers"]]
        entry = dict(base, type="rp_cells", cells=new, counted=add, pct=pct)
        if tiers:
            entry["tiers"] = tiers
        return entry, (f"{_pl(len(new), 'new map cell')}: {pct:g}% of the Eifel roads driven"
                       + "".join(f"; {x['pct']:g}% reached: {_money(c, x['pay'])}" + (f" and the title {x['title']}"
                                                                                    if x["title"] else "") for x in tiers)
                       + (f"; {later:,} more not kept today ({RP_CELLS_PER_DAY:,} new cells a day)" if later else ""))
    if action == "rp_cars":
        cars, new = params.get("cars"), []
        for x in cars if isinstance(cars, list) else []:
            n = " ".join(str(x).split())[:48] if isinstance(x, str) else ""
            if n and n.isprintable() and n not in s["cars"] and n not in new:
                new.append(n)
        new = new[:max(0, RP_KEEP_CARS - len(s["cars"]))]
        if not new:
            raise ValueError("no new cars")
        return dict(base, type="rp_cars", cars=new), "cars driven: " + ", ".join(new)
    if action == "rp_job":
        if not R.is_on(r, "jobs"):
            raise ValueError("jobs are not open yet")
        if lic_on and _rp_lic(R, r, s, day)["suspended"] and _locks62(c, day):    # 6.2 P2 hook 17: eff
            raise ValueError("your licence is suspended: pass the driving course to take jobs again")
        jid = str(params.get("job_id") or "")
        pj = R.parse_job_id(jid)
        if not pj:
            raise ValueError("that job is not valid")
        d0 = datetime.date.fromisoformat(day)
        if pj["day"] not in {(d0 - datetime.timedelta(days=i)).isoformat()
                             for i in range(max(1, _int(r["jobs"].get("accept_days"), 2)))}:
            raise ValueError("that job is from another day: take one from today's board")
        if jid in s["jobs"]:
            raise ValueError("you already did that job")
        world = rp_world(c)
        if world is None:
            raise ValueError("the map is not on the career server yet: try again later")
        job = R.job_by_id(world, c, jid, R.driver_key_for(private_key(sid)))
        # -- missions --
        pay_rules, msm = c, None
        if not job:                             # a trusted job? (its own board, numbers and lock)
            msr = _missions_at(c, pj["day"])
            msm = _mod62("evo_missions") if msr is not None else None
            if msm is not None:
                job, pay_rules = msm.trusted_by_id(R, world, c, msm.trusted_block(msr), jid, R.driver_key_for(private_key(sid)))
        # -- missions --
        if not job:
            raise ValueError("that job is not on your board")
        secs = _int(params.get("secs"), 0)
        stars = params.get("stars")
        if job["kind"] != "taxi" and stars in (None, 0):
            stars = None
        km = params.get("km")
        res = {"status": "done", "secs": secs, "km": None if km is None else _rp_num(km, -1.0), "stars": stars,
               "events": _rp_events(params.get("events"))}
        ok, why = R.check_result(job, res, c)
        if not ok:
            raise ValueError(f"job not paid: {why}")
        # review 20/12: the website stamps what its own position feed saw of this job ("site": {at, km, secs}; the app
        # cannot send it, server.py drops it from the app's payload). at = when the drive ended on the site's clock, so
        # a claim that waited in a queue still sits where it was driven.
        site = params.get("site") if isinstance(params.get("site"), dict) else None
        t_end, t_start = t_now, t_now - secs
        if site is not None:                   # the drive as the website saw it (its clock, its seconds)
            t_end = _rp_site_end(site, t_now)  # 6.1 r3: the same bounded end the Nords gate judged above
            t_start = t_end - max(0.0, min(float(secs), _rp_num(site.get("secs"), 0.0)))
        # -- speed rules --
        if result.get("cruise") is not None and result["cruise"].job_blocked(sid, t_start, t_end):
            raise ValueError("job not paid: cruise was on")
        # -- speed rules --
        # -- missions --
        if job.get("trusted"):
            if not msm.open_at(s.get("clean"), msr, t_start):
                raise ValueError(msm.refuse_text(msm.app_card({"clean": msm.card(s.get("clean"), msr, s["jobs"], day)})))
            if msm.trusted_today(s["jobs"], job["day"]) >= msr["clean"]["per_day"]:
                raise ValueError("no more trusted jobs today: new ones tomorrow")
        # -- missions --
        if not R.job_open(job, t_start, r, slack_s=RP_TAXI_SLACK_S):
            raise ValueError("that fare is only driven at night" if job.get("night") else "that fare is only driven by day")
        for o in s["jobs"].values():           # one job at a time: claims are bound to the wall clock
            if min(t_end, o["t_end"]) - max(t_start, o["t_start"]) > RP_JOB_OVERLAP_S:
                raise ValueError("job not paid: it overlaps another job of yours (one job at a time)")
        if site is not None:
            ratio = _rp_num(r["jobs"].get("min_feed_ratio"), 0.5)
            seen_km, seen_s = _rp_num(site.get("km"), 0.0), _rp_num(site.get("secs"), 0.0)
            if seen_km < job["route_km"] * ratio:
                raise ValueError(f"job not paid: the app sent {seen_km:.1f} of {job['route_km'] * ratio:.1f} km. "
                                 f"Keep the app running while you drive")
            if secs < seen_s * RP_FEED_SECS_PCT / 100.0 - 30:
                raise ValueError("job not paid: the drive took longer than the time that was sent")
            # -- abuse --
            am = _abuse_mod(c)                 # driven from the pickup to the last stop, not just anywhere
            if am is not None:
                am.check_place(job, site, c, base["ts"])
            # -- abuse --
        chain = R.chain_count([(j["t_start"], j["t_end"]) for j in s["jobs"].values()], t_start, r)
        res.update(chain=chain, convoy_finishers=1)
        # -- newjobs --
        nj = getattr(R, "NJ", None)
        nj = nj if nj is not None and nj.is_trade(job) else None
        if nj:
            nj_set = nj.settings(c, day)
            res["trade_done"] = nj.paid_count(s["jobs"], job["kind"])       # the career's own count sets the level
        # -- newjobs --
        bd = R.pay_breakdown(job, res, pay_rules)       # -- missions -- (= c but for a trusted job)
        cap, n_today = _int(r["jobs"].get("daily_cap"), 25), s["job_days"].get(day, 0)
        capped = n_today >= cap
        # -- newjobs --
        cap_word = ""
        if nj and not capped:
            if nj.paid_today(s["jobs"], day) >= _int(nj_set.get("daily_cap"), 10):
                capped, cap, cap_word = True, _int(nj_set.get("daily_cap"), 10), " special"
        # -- newjobs --
        parts = ["trusted job"] if job.get("trusted") else []       # -- missions --
        if bd["time_bonus"]:
            parts.append(f"time bonus {_money(c, bd['time_bonus'])}")
        if job["kind"] == "taxi" or (nj and stars):             # -- newjobs --
            parts.append(_pl(stars, "star") + (f" {'+' if bd['stars'] > 0 else '-'}{_money(c, abs(bd['stars']))}"
                                                 if bd["stars"] else ""))
        if bd["chain"]:
            parts.append(f"shift chain of {chain} {_money(c, bd['chain'])}")
        if nj and bd["level"]:                                  # -- newjobs --
            parts.append(f"level {nj.level_of(res['trade_done'], nj_set)[0]} {_money(c, bd['level'])}")
        entry = dict(base, type="rp_job", job_id=jid, kind=job["kind"], day=job["day"], title=str(job["title"])[:90],
                     secs=secs, km=None if res["km"] is None else round(res["km"], 2), stars=stars, events=res["events"],
                     route_km=job["route_km"], base=bd["base"], chain=chain, pay=0 if capped else bd["total"],
                     note=", ".join(parts))
        # -- missions --
        if job.get("trusted"):
            entry["trusted"] = True
        # -- missions --
        if site is not None:                   # where the drive sits in time (the fold's chain / convoy / overlap)
            entry.update(t_end=round(t_end, 3), t_start=round(t_start, 3), seen_km=round(_rp_num(site.get("km"), 0.0), 2))
        if cap_word:                            # -- newjobs -- over the special cap: no XP and no goals either
            entry.update(nj_cap=True, note="")
        # -- progression 2.0 --
        if (c.get("progress") or {}).get("start"):   # P2 hook 18: the job's villages and time bonus for P2's terms
            entry["villages"] = sorted({str(x.get("village"))[:60] for x in [job.get("pickup")] + list(job.get("drops") or ())
                                        if isinstance(x, dict) and x.get("village")})[:12]
            entry["tb"] = _int(bd.get("time_bonus"))
        # -- progression 2.0 --
        msg = (f"job done, but that is {cap} paid{cap_word} jobs today: no pay for this one" if capped else
               f"{job['title']}: {_money(c, bd['total'])}" + (f" ({entry['note']})" if parts else ""))
        # -- condition --
        if result.get("condition") is not None and not capped:      # the fold decides; said here as it stands now
            cut, why = result["condition"].job_cut(sid, p, *_job_times(entry, t_now))
            if cut:
                msg = (f"{job['title']}: {_money(c, bd['total'] - int(bd['total'] * cut / 100))} "
                       f"({', '.join(x for x in (entry['note'], _mod62('evo_condition').job_note(cut, why)) if x)})")
        # -- condition --
        # -- newjobs --
        if nj and not capped:
            up = nj.level_of(res["trade_done"] + 1, nj_set)[0]
            if up > nj.level_of(res["trade_done"], nj_set)[0]:
                msg += f"; {nj.WORDS[job['kind']]} level {up} reached"
        # -- newjobs --
        group = re.sub(r"\s+", "", str(params.get("group") or "")).upper()
        if job["kind"] == "convoy" and R.valid_group_code(group):
            bonus = R.pay_breakdown(job, dict(res, convoy_finishers=99), c)["convoy"]
            entry.update(group=group, convoy_bonus=0 if capped else bonus)
            cv = r["jobs"]["convoy"]
            win = _rp_num(cv.get("window_min"), 15) * 60
            others = sum(1 for x, q in result["people"].items() if x != sid and q.get("rp") and
                         (q["rp"]["jobs"].get(jid) or {}).get("group") == group and
                         abs(q["rp"]["jobs"][jid]["t_end"] - t_end) <= win)
            need = max(2, _int(cv.get("min_finishers"), 2))
            if bonus and not capped:
                msg += (f"; convoy bonus {_money(c, bonus)} for each of you ({others + 1} drivers with code {group})"
                        if others + 1 >= need else
                        f"; convoy bonus {_money(c, bonus)} once {_pl(need - others - 1, 'more driver')} with code "
                        f"{group} finish{'es' if need - others - 1 == 1 else ''} within {win / 60:g} minutes")
        return entry, msg
    if action == "rp_fine":
        if not R.is_on(r, "cameras"):
            raise ValueError("speed cameras are not on")
        cam_id, kind = str(params.get("cam_id") or ""), str(params.get("kind") or "fixed")
        speed, limit = _rp_num(params.get("speed"), -1.0), _int(params.get("limit"), -1)
        world = rp_world(c)
        if world is None:
            raise ValueError("the map is not on the career server yet: try again later")
        if kind == "average":
            if not r["cameras"]["average"].get("enabled"):
                raise ValueError("average speed checks are not on")
            cam = next((x for x in R.average_sections(world, r) if str(x.get("id")) == cam_id), None)
            tol = _rp_num(r["cameras"]["average"].get("tolerance_kmh"), 5)
        elif kind == "fixed":
            cam = next((x for x in _rp_wget(world, "cameras") if str(x.get("id")) == cam_id), None)
            tol = _rp_num(r["cameras"].get("tolerance_kmh"), 5)
        else:
            raise ValueError("a camera is fixed or average")
        # -- map editor --
        M, edits = _map_edits(c)            # 2026-12-22: the owner's own cameras, limits, hours (evo_mapedit)
        if edits is not None:
            if kind == "fixed":
                cam, shown = M.fine_camera(edits, cam_id, _int(params.get("rev"), 0), cam, t_now)
                if cam is not None and limit == shown:
                    limit = _int(cam.get("limit"))      # an older app shows the map file's limit: the higher one counts
            elif cam is not None and M.section_off(world, edits, cam):
                raise ValueError("that average check is off: the road is closed or has another limit")
        # -- map editor --
        if cam is None:
            raise ValueError("unknown camera")
        if _int(cam.get("limit")) <= 0 or limit != _int(cam.get("limit")):
            raise ValueError("that is not this camera's limit")
        if speed <= limit + tol:
            raise ValueError("not over the limit: no fine")
        if any(f["cam"] == cam_id and t_now - f["t"] < RP_FINE_REPEAT_S for f in s["fines"]):
            raise ValueError("that camera fined you a moment ago")
        info = R.fine_info(speed - limit, r)
        pts = info["points"] if lic_on else 0
        entry = dict(base, type="rp_fine", cam_id=cam_id, kind=kind, speed=round(speed, 1), limit=limit,
                     over=info["over"], money=info["money"], points=pts, wanted=info["wanted"])
        if cam.get("village"):
            entry["village"] = str(cam["village"])[:40]
        # -- police2 --
        waived = _police2_stamp(c, sid, p, s, entry, params, t_now)     # 2.10 W.5, F.2; the fold decides (K46)
        # -- missions --
        hit_day = local_day(t_now)
        if (_missions_at(c, hit_day) or {}).get("first_flash"):     # one warning a day instead of police2's a session
            if hit_day not in s.get("flash_days", ()):
                what = "Average speed check" if kind == "average" else "Speed camera"
                return entry, f"{what}: {speed:g} km/h where {limit} is allowed. Warning, no fine (first flash today)."
            if waived == "warning":
                waived = None
        # -- missions --
        if waived:
            what = "Average speed check" if kind == "average" else "Speed camera"
            return entry, (f"{what}: {speed:g} km/h where {limit} is allowed. "
                           + ("Warning, no fine (first flash this session)." if waived == "warning" else
                              "The camera could not read your plate."))
        # -- police2 --
        debt = max(0, info["money"] - max(0, p["money"]))
        return entry, (f"fine {_money(c, info['money'])} for {speed:g} km/h where {limit} is allowed"
                       + (f", {_pl(pts, 'licence point')}" if pts else "")
                       + (f", wanted {_pl(info['wanted'], 'star')}" if info["wanted"] else "")
                       + (f": {_money(c, debt)} of it goes on your debt" if debt else ""))
    if action == "rp_fuel":         # the owner 20/12: litres the GAME's tank gained; always charged (debt if short)
        if not R.is_on(r, "fuel"):
            raise ValueError("fuel is not on")
        f = r["fuel"]
        litres = round(_rp_num(params.get("litres"), 0.0), 1)
        if litres < 0.1:
            raise ValueError("no fuel was added")
        if (s.get("fuel_days") or {}).get(day, 0) >= RP_FUEL_PER_DAY:
            raise ValueError(f"that is {RP_FUEL_PER_DAY} refuels today: try again tomorrow")
        cap = min(RP_FUEL_MAX_L, _rp_num(f.get("max_refuel_l"), RP_FUEL_MAX_L) or RP_FUEL_MAX_L)
        claimed, litres = litres, min(litres, cap)
        at_station = params.get("at_station") is True
        entry = dict(base, type="rp_fuel", litres=litres, at_station=at_station)
        sid_in = str(params.get("station_id") or "")[:24]
        if sid_in:                  # informational: the game's stations need not sit on the OSM ones
            world = rp_world(c)
            st = R.find_station(world, sid_in) if world is not None else None
            if st:
                entry.update(station_id=str(st["id"]), village=str(st.get("village") or "")[:40])
        pos = params.get("pos") if isinstance(params.get("pos"), (list, tuple)) and len(params["pos"]) == 2 else \
            (params.get("x"), params.get("z"))
        xz = [_rp_num(v, None) if not isinstance(v, bool) else None for v in pos]
        if all(v is not None and abs(v) < 1e6 for v in xz):     # rp_refuel_spots.json: where the game's pumps are
            entry.update(x=int(round(xz[0] / RP_SPOT_M)) * RP_SPOT_M, z=int(round(xz[1] / RP_SPOT_M)) * RP_SPOT_M)
        real = None                 # the owner 20/12 "Per-station prices": the live E5 price of the nearest real station
        fp = _rp_mod("evo_fuelprice")
        if fp is not None and f.get("real_prices", True) is not False:
            px, pz = entry.get("x"), entry.get("z")
            if px is None and entry.get("station_id"):
                st0 = R.find_station(rp_world(c), entry["station_id"]) if rp_world(c) is not None else None
                px, pz = (st0.get("x"), st0.get("z")) if st0 else (None, None)
            if px is not None and pz is not None:
                try:
                    real = fp.price_near(float(px), float(pz), time.time(), HERE)
                except Exception:   # noqa: BLE001 - a broken price file means the fixed price, never a refused refuel
                    real = None
        if real:
            price, info = real
            pct = 0.0 if at_station else max(0.0, _rp_num(f.get("remote_pct"), 0.0))
            cost = int(math.ceil(round(litres * price * (100 + pct) / 100, 6)))
            where = " ".join(v for v in (info.get("brand") or info.get("name"), info.get("place")) if v)
            entry.update(price=round(price, 3), price_src="mts-k", price_at=where[:60])
        elif hasattr(R, "refuel_cost"):                     # litres x price_per_l (+ remote_pct % off a station)
            cost = max(0, _int(R.refuel_cost(litres, at_station, r)))
        else:
            pct = 0.0 if at_station else max(0.0, _rp_num(f.get("remote_pct"), 0.0))
            cost = int(math.ceil(round(litres * _rp_num(f.get("price_per_l"), 1.89) * (100 + pct) / 100, 6)))
        entry["cost"] = cost
        debt = max(0, cost - max(0, p["money"]))
        return entry, (f"{litres:.1f} L for {_money(c, cost)}"
                       + (f" at {entry['price']:.3f} a litre, today's real price at {entry['price_at'] or 'the nearest station'}"
                          if real else "")
                       + (f" (counted as {cap:g} L of the {claimed:g} L reported)" if claimed > litres else "")
                       + (f": {_money(c, debt)} of it goes on your debt" if debt else ""))
    if action == "rp_course":
        if not lic_on:
            raise ValueError("the driving licence is not on")
        lic = _rp_lic(R, r, s, day)
        restore = max(1, _int(r["licence"].get("course_restore"), 6))
        if not lic["suspended"] and lic["points"] >= restore:
            raise ValueError(f"your licence has {lic['points']} points: the course only helps when it is suspended or "
                             f"below {restore} points")
        world = rp_world(c)
        course = R.course_for(world, r) if world is not None else None
        if not course:
            raise ValueError("there is no driving course on the career server yet")
        secs, events = _int(params.get("secs"), 0), _rp_events(params.get("events"))
        ok, why = R.check_course(course, {"secs": secs, "events": events}, r)
        if not ok:
            raise ValueError(f"course not passed: {why}")
        fee = _int(course.get("fee"), 600)
        if p["money"] < fee:
            raise ValueError(f"not enough money: the driving course costs {_money(c, fee)}")
        return dict(base, type="rp_course", fee=fee, course_id=str(course.get("id") or ""), secs=secs, events=events), \
            f"driving course passed: your licence is back to {max(restore, 0 if lic['suspended'] else lic['points'])} " \
            f"points ({_money(c, fee)})"
    # -- condition --
    if action == "rp_hit":              # hard hits the app saw: no money, evo_condition's own switch
        m = _mod62("evo_condition") if result.get("condition") is not None else None
        if m is None:
            raise ValueError("hits do not count")
        rows = m.check_hits(result["condition"], params, t_now)
        return dict(base, type="rp_hit", hits=rows), f"{_pl(len(rows), 'hard hit')} noted"
    # -- condition --
    if action == "rp_bust":
        if not R.is_on(r, "police"):
            raise ValueError("police duty is not open yet")
        suspended = lic_on and _rp_lic(R, r, s, day)["suspended"] and _locks62(c, day)     # 6.2 P2 hook 17
        ok, why = R.police_eligible(r, suspended, _rp_wanted(R, r, s, t_now), p["xp"])
        if not ok:
            raise ValueError(why)
        tpk = str(params.get("target_pk") or "")
        hits = [x for x, q in result["people"].items() if tpk and q.get("name_ts") and private_key(x) == tpk]
        if len(hits) != 1:
            raise ValueError("no career under that name")
        target = hits[0]
        if target == sid:
            raise ValueError("you cannot pull yourself over")
        if not rp_tester_ok(c, result["people"][target]):
            raise ValueError("that driver does not take part in roleplay")
        # review 20/12: the stars are the career's own (from the fines it accepted, since the last bust), never what
        # an app reported: a second account cannot report itself wanted and be busted for money
        stars = _rp_wanted(R, r, _rp_of(result["people"][target]), t_now)
        if not 1 <= stars <= 3:
            raise ValueError("that driver is not wanted")
        ok, why = R.bust_allowed(s["bust_days"].get(day, 0), s["bust_pairs"].get(f"{day}|{target}", 0), r)
        if not ok:
            raise ValueError(why)
        am = R.bust_amounts(stars, r)
        tname = result["people"][target]["driver"]
        taken = max(0, min(result["people"][target]["money"], am["fine"]))
        paid = rp_bust_share(am["officer_pay"], am["fine"], taken)
        return dict(base, type="rp_bust", target=target, target_name=str(tname)[:40], stars=stars, fine=am["fine"],
                    points=am["points"] if lic_on else 0, officer_pay=am["officer_pay"]), \
            f"{tname} pulled over ({_pl(stars, 'star')}): {_money(c, paid)} for you" + \
            (f" (your share of the {_money(c, taken)} the driver could pay)" if paid < am["officer_pay"] else "")
    # -- police2 --
    if action == "rp_plate":            # 2.10 P, K53: a plate check (the officer's system item, the website's car name)
        pom = _mod62("evo_police2")
        ps2 = pom.settings(c) if pom is not None else None
        r2 = pom.at(ps2, t_now) if ps2 is not None else None
        if not isinstance(r2, dict) or not r2.get("plates"):
            raise ValueError("fake plates are not open yet")
        if not R.is_on(r, "police"):
            raise ValueError("police duty is not open yet")
        suspended = lic_on and _rp_lic(R, r, s, day)["suspended"] and _locks62(c, day)
        ok, why = R.police_eligible(r, suspended, _rp_wanted(R, r, s, t_now), p["xp"])
        if not ok:
            raise ValueError(why)
        tpk = str(params.get("target_pk") or "")
        hits = [x for x, q in result["people"].items() if tpk and q.get("name_ts") and private_key(x) == tpk]
        if len(hits) != 1 or hits[0] == sid or not rp_tester_ok(c, result["people"][hits[0]]):
            raise ValueError("this driver is not in roleplay")
        target = hits[0]
        q = result["people"][target]
        qs = _rp_of(q) or _rp_new_state()
        counts = {"officer_day": (s.get("plate_days") or {}).get(day, 0),
                  "pair_day": (s.get("plate_pairs") or {}).get(f"{day}|{target}", 0),
                  "target_day": (qs.get("plate_seen") or {}).get(day, 0)}
        if params.get("near") is False:
            counts["near"] = False
        sh = shop(c)
        cm = _mod62("evo_cars")
        cmap = cm.car_map(sh, _car_aliases(c)) if cm is not None else {}
        d = pom.decide_plate(q, cmap, sh, params.get("car"), t_now, r2, counts, lambda st: R.bust_amounts(st, r),
                             q["money"])
        tname = str(q["driver"])[:40]
        entry = dict(base, type="rp_plate", target=target, target_name=tname, caught=d["caught"], car=d["car"],
                     name=d["name"], fine=d["fine"], points=d["points"] if lic_on else 0, officer_pay=d["officer_pay"],
                     fee=d["fee"])
        if not d["caught"]:
            return entry, f"Plate check: {tname}'s plate is real."
        share = rp_bust_share(d["officer_pay"], d["fine"], max(0, min(q["money"], d["fine"])))
        return entry, f"Plate check: {tname}'s plate was fake. Car impounded. Your share: {_money(c, share)}."
    # -- police2 --
    # -- police stops --
    if action == "rp_stop":             # 2026-12-21 (evo_stops): the website saw the stop; the career decides the money
        stm = _mod62("evo_stops") if _stops_rows(c) else None
        sr = stm.at(stm.settings(c), t_now) if stm is not None else None
        if sr is None or not sr["enabled"] or not R.is_on(r, "police"):
            raise ValueError("police stops are not open yet")
        act, target, q = str(params.get("act") or ""), None, None
        stars = _rp_wanted(R, r, s, t_now)
        if act not in ("turnin", "rate"):   # the officer's own rules, as for a bust
            suspended = lic_on and _rp_lic(R, r, s, day)["suspended"] and _locks62(c, day)
            ok, why = R.police_eligible(r, suspended, stars, p["xp"])
            if not ok:
                raise ValueError(why)
        if act != "turnin":
            tpk = str(params.get("target_pk") or "")
            hits = [x for x, y in result["people"].items() if tpk and y.get("name_ts") and private_key(x) == tpk]
            if len(hits) != 1 or hits[0] == sid or not rp_tester_ok(c, result["people"][hits[0]]):
                raise ValueError("this driver is not in roleplay")
            target, q = hits[0], result["people"][hits[0]]
        d = stm.check(sr, act, params, day, t_now, s, _rp_of(q) if q else None, target, q["xp"] if q else 0, stars,
                      lambda n: R.bust_amounts(n, r))
        if not lic_on and "points" in d:
            d["points"] = 0
        entry = dict(base, type="rp_stop", act=act, **d)
        name = ""
        if q:
            name = str(q["driver"])[:40]
            entry.update(target=target, target_name=name)
        paid = f" {_money(c, d['pay'])} for you." if d.get("pay") else ""
        return entry, {"warn": f"Police stop: {name} got a warning.{paid}",
                       "letgo": f"Police stop: {name} may drive on.{paid}",
                       "fine": f"Police stop: {name} pays {_money(c, d.get('fine', 0))}.{paid}",
                       "fled": f"{name} drove off: {_pl(d.get('stars', 0), 'more star')}.",
                       "turnin": f"You turned yourself in: {_money(c, d.get('fine', 0))}. Your stars are gone.",
                       "rate": "Thanks: your rating is in."}[act]
    # -- police stops --
    # -- stars --
    if action == "rp_stars":            # the website saw the car parked at the station, nobody chasing (site_check)
        ST = _mod62("evo_stars")
        if ST is None:
            raise ValueError("paying off stars is not open yet")
        sr = ST.rules(c, t_now) if R.is_on(r, "cameras") else None
        stars = _rp_wanted(R, r, s, t_now)
        fee, st = ST.decide(sr, _int(params.get("stars")), stars, params.get("station"),
                            (s.get("stars_days") or {}).get(day, 0), p["money"], lambda n: _money(c, n))
        return dict(base, type="rp_stars", station=st["id"], place=st["name"], stars=stars, fee=fee), \
            f"{_money(c, fee)} paid at the {st['name']} police station: your stars are gone"
    # -- stars --
    raise ValueError("unknown action")


# -- police2 --
def _police2_stamp(c, sid, p, s, entry, params, t_hit):
    """2026-12-20 (6.2) 2.10 W.5, F.2, K54: the rp_fine stamps while a police2 row is on at the hit time: car (the
    website's live car name), wc and join_t (rule W), plate_car (the dealer id of that car). The fold decides every
    waiver (K46); this returns the decision the fold will most likely make on the current state ("warning", "plate"
    or None) for the answer, with the same module calls on copies. No row: nothing is stamped (6.1 entry)."""
    pb = c.get("police2") if isinstance(c.get("police2"), dict) else {}
    if not pb.get("changes"):
        return None
    pom = _mod62("evo_police2")
    ps2 = pom.settings(c) if pom is not None else None
    if ps2 is None:
        return None
    raw = params.get("car") if isinstance(params.get("car"), str) else ""
    car = "".join(ch for ch in raw if ch.isprintable()).strip()[:48]
    cid = ""
    if car:
        hit = resolve_car(c, car)
        cid = hit["id"] if hit else ""
    st = pom.stamps(ps2, t_hit, rp_nords_join_before(sid, t_hit), cid)
    if not st:                          # no row on at the hit yet: a 6.1 entry
        return None
    if car:
        entry["car"] = car
    entry.update(st)
    r2 = pom.at(ps2, t_hit)
    if st.get("wc"):
        w0 = s.get("warn") or {}
        w = {"days": dict(w0.get("days") or {}), "sess": list(w0.get("sess") or []), "last": list(w0.get("last") or [])}
        if pom.warn_take(w, st.get("join_t"), t_hit, local_day(t_hit), r2):
            return "warning"
    if st.get("plate_car") and pom.plate_void(p, st["plate_car"], t_hit):
        return "plate"
    return None
# -- police2 --


def _rp_pick(d, keys):
    return {k: json.loads(json.dumps(d.get(k))) for k in keys if k in d}


def rp_kept_of(order):
    """6.1 (review F1): which counted set a "kept" bitmap is over: the first 12 hex of sha256 of the counted cell ids
    in id order (Python's sorted()), joined by newlines. The app decodes "kept" only when its own counted set gives
    the same 12 characters."""
    return hashlib.sha256("\n".join(order).encode("utf-8")).hexdigest()[:12] if order else ""


def rp_kept_bits(cells, index, total):
    """6.1 (review F1): a driver's kept counted cells as a bitmap over the counted cells in id order: bit i (i = the
    cell's place in sorted(counted)) is byte i >> 3, value 1 << (i & 7); base64 (standard, padded). About 790
    characters for the 4,703-cell map, "" without a kept cell. index: {cell id: i}."""
    if not cells or not total:
        return ""
    b = bytearray((total + 7) >> 3)
    for x in cells:
        i = index.get(x)
        if i is not None:
            b[i >> 3] |= 1 << (i & 7)
    return base64.b64encode(bytes(b)).decode("ascii")


def rp_kept_cells(kept, order):
    """rp_kept_bits backwards (tests, and the reference for the app): the cell ids set in `kept` over `order` =
    sorted(counted). A bitmap of another length than the counted set's gives ValueError."""
    if not kept:
        return set()
    b = base64.b64decode(kept, validate=True)
    if len(b) != (len(order) + 7) >> 3:
        raise ValueError("kept is over another counted set")
    return {x for i, x in enumerate(order) if b[i >> 3] >> (i & 7) & 1}


def _rp_licence_doc(lic):
    """The public licence numbers. 6.1 (2026-12-20): + the course itself when the config sets its checkpoints (2 or
    more), so whatever builds evo_rp.rules() from this doc gets the course the career checks (course_for); the auto
    course needs only the village, which the world file gives everybody alike."""
    out = _rp_pick(lic, ("points", "regen_per_clean_day", "course_fee", "course_restore"))
    cc = lic.get("course") if isinstance(lic.get("course"), dict) else {}
    if len([p for p in cc.get("checkpoints") or [] if isinstance(p, (list, tuple)) and len(p) >= 2]) >= 2:
        out["course"] = _rp_pick(cc, ("village", "checkpoints", "radius_m", "limit_kmh", "time_limit_s", "tolerance_kmh",
                                      "speeding_secs", "max_events", "min_avg_kmh", "max_avg_kmh"))
    return out


def rp_rules_doc(c, r, on, total):
    """The public numbers (guide chapter, app texts): what the live config pays and charges."""
    j = r["jobs"]
    return {"on": on, "currency": c.get("currency", "EUR"),
            "jobs": {"delivery": _rp_pick(j["delivery"], ("per_km", "per_drop")),
                     "taxi": _rp_pick(j["taxi"], ("per_km", "start_fare", "night_pct", "stars_pct", "patience_s")),
                     "convoy": _rp_pick(j["convoy"], ("per_km", "per_drop", "bonus_pct", "window_min", "min_finishers",
                                                      "max_drivers")),
                     "time_bonus": _rp_pick(j["time_bonus"], ("under_pct", "bonus_pct")),
                     "chain": _rp_pick(j["chain"], ("gap_min", "pct_per_job", "max_pct")),
                     "night": _rp_pick(j["night"], ("from_h", "to_h")),
                     **_rp_pick(j, ("daily_cap", "accept_days", "max_avg_kmh", "per_day"))},
            "cameras": {**_rp_pick(r["cameras"], ("tolerance_kmh",)),
                        "average": _rp_pick(r["cameras"]["average"], ("enabled", "tolerance_kmh"))},
            "fines": [_rp_pick(b, ("max_over", "money", "points", "wanted")) for b in r["fines"].get("brackets") or []],
            "wanted": _rp_pick(r["wanted"], ("max", "decay_min", "repeat_fines", "repeat_window_min")),
            "licence": _rp_licence_doc(r["licence"]),
            "fuel": {**_rp_pick(r["fuel"], ("price_per_l",)), "remote_pct": _rp_num(r["fuel"].get("remote_pct"), 0),
                     "max_litres": min(RP_FUEL_MAX_L, _rp_num(r["fuel"].get("max_refuel_l"), RP_FUEL_MAX_L) or RP_FUEL_MAX_L)},
            "police": _rp_pick(r["police"], ("min_xp", "bust_fine", "bust_points", "officer_pct", "busts_per_day",
                                             "same_target_per_day")),
            "map": {"cells_total": total, "tiers": [_rp_pick(x, ("pct", "pay", "title")) for x in r["map"].get("tiers") or []]},
            "attribution": "Map data \u00a9 OpenStreetMap contributors (ODbL)"}


def rp_exports(result, c):
    """The roleplay parts of the exports, made once per result: {"private": {sid: block}, "public": {sid: card},
    "explorers", "jobs", "rules"}. The public parts carry names only (no Steam ID, no key)."""
    memo = result.get("_rp_exports")
    if memo is not None:
        return memo
    R = _rp_mod()
    now, today = result["now"], result["today"]
    r = R.rules(c, today)
    on = {k: R.is_on(r, k) for k in ("jobs", "cameras", "licence", "fuel", "police", "map")}
    fp = _rp_mod("evo_fuelprice")       # today's real station prices for the app (None: no key / nothing fresh)
    try:
        real_tab = fp.table(time.time(), HERE) if fp is not None and on["fuel"] and \
            r["fuel"].get("real_prices", True) is not False else None
    except Exception:                   # noqa: BLE001 - a broken price file only hides the prices
        real_tab = None
    counted = rp_counted(c)
    total = len(counted)
    order = sorted(counted)             # 6.1 (review F1): the "kept" bitmap's cell order, and which set it is over
    index, kept_of = {x: i for i, x in enumerate(order)}, rp_kept_of(order)
    week = week_of(today)
    days = {today, (datetime.date.fromisoformat(today) - datetime.timedelta(days=1)).isoformat()}
    cap = _int(r["jobs"].get("daily_cap"), 25)
    priv, pub, explorers, earners = {}, {}, [], []
    # -- progression 2.0 --
    pr = c.get("progress") if isinstance(c.get("progress"), dict) else {}
    PG = _mod62("evo_progress") if pr.get("start") else None
    p2_live = bool(PG is not None and PG.live(c, now))
    locks = _locks62(c, today) if p2_live else True
    # -- progression 2.0 --
    p2rows = _police2_ever(c, now)          # -- police2 -- 2.4: the new rp keys once a police2 row is on
    # -- police stops --
    stm = _mod62("evo_stops") if _stops_rows(c) else None
    stop_r = stm.rules_doc(stm.settings(c), float(now if now is not None else time.time())) if stm is not None else None
    # -- police stops --
    ST = _mod62("evo_stars")                # -- stars --
    sr = ST.rules(c, now) if ST is not None and on["cameras"] else None     # -- stars --
    nj = getattr(R, "NJ", None)             # -- newjobs --
    try:
        nj_set = nj.settings(r) if nj is not None and nj.is_on(r) else None
    except Exception:                   # noqa: BLE001 - a broken block leaves the key out, never fails the export
        nj_set = None
    msr = _missions_at(c, today)            # -- missions --
    for d in result["drivers"]:
        sid = d["sid"]
        p = result["people"][sid]
        if not rp_tester_ok(c, p):          # tester release (2026-12-20): nothing at all for the others
            continue
        s = p.get("rp")
        st = s or _rp_new_state()
        mine = sorted(st["cells"] & counted)
        pct = round(len(mine) * 100.0 / total, 2) if total else 0.0
        tier = R.map_tier(pct, r)
        lic = _rp_lic(R, r, st, today)
        suspended = bool(on["licence"] and lic["suspended"])
        if p2_live:                         # 2026-12-20 (6.2) P2 hook 17 (5.8): eff everywhere
            suspended = suspended and locks
        wanted = _rp_wanted(R, r, st, now)
        ok, why = R.police_eligible(r, suspended, wanted, p["xp"])
        wk = st["week"].get(week, [0, 0, 0.0])
        priv[sid] = {
            "on": dict(on), "driver_key": R.driver_key_for(private_key(sid)), "wanted_stars": wanted,
            "suspended": suspended, "debt": st["debt"], "debt_paid": st["debt_paid"],
            "map": {"cells": len(mine), "total": total, "pct": pct, "tier": tier["tier"], "title": tier["title"],
                    "next": tier["next"], "paid": sorted((dict(v) for v in st["tiers"].values()), key=lambda x: _rp_num(x["pct"])),
                    "list": mine,
                    # 6.1 (review F1, contract 3): the app's half of "list" (the website leaves "list" out for the app):
                    # the kept counted cells as a bitmap over sorted(counted) (rp_kept_bits) + which counted set that is,
                    # and the new cells (counted or not) kept on the career's local day `today` out of per_day
                    "kept": rp_kept_bits(mine, index, total), "kept_of": kept_of,
                    "today": st["cell_days"].get(today, 0), "per_day": RP_CELLS_PER_DAY},
            "licence": {"points": lic["points"], "max": lic["max"], "suspended": suspended,
                        **({"zero": lic["points"] == 0, "locks": locks} if p2_live else {})},
            "jobs": {"today": st["job_days"].get(today, 0), "cap": cap, "total": st["jobs_n"], "earned": st["earned"],
                     # the phone's "Earned today". 6.1 (review F6): jobs PAID today (the ledger entry's day, like "today"
                     # above), not the job's board day: yesterday's job finished after midnight counts today
                     "earned_today": sum(_int(j.get("pay")) for j in st["jobs"].values() if str(j.get("at") or "")[:10] == today),
                     "week": wk[0], "week_earned": wk[1], "week_km": wk[2],
                     "done": [jid for jid, j in st["jobs"].items() if j["day"] in days][-80:]},
            "fines": {"count": st["fines_n"], "total": st["fines_money"], "recent": st["fine_log"][::-1],
                      "voided": st.get("fines_voided", 0)},
            "fuel": {"litres": st["fuel_l"], "spent": st["fuel_money"], "refuels": st["refuels"],
                     "recent": st["fuel_log"][::-1][:5], "real": real_tab},
            "courses": st["courses"], "cars": list(st["cars"]),
            "police": {"eligible": ok, "why": why, "busts": st["busts_n"], "today": st["bust_days"].get(today, 0),
                       "earned": st["bust_money"], "recent": st["bust_log"][::-1], "busted": st["busted_n"],
                       "busted_paid": st["busted_money"],
                       # review 20/12: the app counts its own fines only after this (a bust clears the stars)
                       # -- stars -- or paid off: every app version from 6.1 on then forgets its own fines too
                       "busted_last": int(_rp_since(st)) if _rp_since(st) is not None else None}}
        # -- stars --
        sb = _stars_block(R, ST, r, sr, st, now, today)
        if sb:
            priv[sid]["stars"] = sb
        # -- stars --
        # -- newjobs --
        if nj_set is not None:
            priv[sid]["trades"] = nj.card(st["jobs"], nj_set, today)
        # -- newjobs --
        # -- missions --
        if msr is not None:
            cl = _mod62("evo_missions").card(st.get("clean"), msr, st["jobs"], today)
            if cl is not None:
                priv[sid]["clean"] = cl
            if msr["first_flash"]:
                priv[sid]["fines"].update(warned=st.get("fines_warned", 0))
        # -- missions --
        # -- police2 --
        if p2rows:                          # K51: counts and the plate checks, private only
            priv[sid]["fines"].update(warned=st.get("fines_warned", 0), plated=st.get("fines_plated", 0))
            priv[sid]["police"]["plates"] = [dict(x) for x in (st.get("plate_log") or [])[::-1][:RP_KEEP_LOG]]
        # -- police2 --
        # -- police stops --
        if stop_r is not None:
            priv[sid]["police"]["stops"] = stm.mine(st, today, stop_r)
        # -- police stops --
        if s is None:
            continue
        pub[sid] = {"map_pct": pct, "map_title": tier["title"], "cells": len(mine), "jobs": st["jobs_n"],
                    "jobs_earned": st["earned"], "busts": st["busts_n"], "cars": st["cars"][:20]}
        # 2026-12-20 (6.1 r3 follow-up, review): no "wanted_stars" in the public card any more: nothing showed it, and
        # a driver who keeps off the live map (rp_show_on_map off) had his stars in the public export all the same
        if mine:
            explorers.append({"driver": p["driver"], "pct": pct, "title": tier["title"], "cells": len(mine)})
        if wk[1] > 0:
            earners.append({"driver": p["driver"], "jobs": wk[0], "earned": wk[1], "km": wk[2]})
    explorers.sort(key=lambda x: (-x["cells"], x["driver"].lower()))
    earners.sort(key=lambda x: (-x["earned"], -x["jobs"], x["driver"].lower()))
    out = {"private": priv, "public": pub, "rules": rp_rules_doc(c, r, on, total),
           **({"stars": sr} if sr else {}),         # -- stars --
           "explorers": {"total": total, "drivers": explorers[:RP_TOP]} if on["map"] else None,
           "jobs": {"week": week_label(week), "from": week, "drivers": earners[:RP_TOP]} if on["jobs"] else None}
    result["_rp_exports"] = out
    return out


def rp_seen_outside(result, c):
    """rp_seen_outside.json (home only, private, no names): map cells drivers sent that are NOT in the counted set,
    per 1 km square with how many drivers drove there, so the playable estimate can be widened where people drive."""
    counted = rp_counted(c)
    cell_m = 50
    xs = [int(x.split(":")[0]) for x in counted]
    zs = [int(x.split(":")[1]) for x in counted]
    box = (min(xs) * cell_m, min(zs) * cell_m, (max(xs) + 1) * cell_m, (max(zs) + 1) * cell_m) if counted else None
    squares = {}
    for sid, p in result["people"].items():
        s = p.get("rp")
        for cell in (s["cells"] - counted) if s else ():
            try:
                cx, cz = (int(v) for v in cell.split(":"))
            except ValueError:
                continue
            q = squares.setdefault((cx * cell_m // RP_SEEN_SQUARE_M, cz * cell_m // RP_SEEN_SQUARE_M), (set(), set()))
            q[0].add(cell)
            q[1].add(sid)
    W = _rp_mod("evo_world")
    rows = []
    for (kx, kz), (cells, who) in sorted(squares.items(), key=lambda kv: (-len(kv[1][0]), kv[0])):
        x, z = kx * RP_SEEN_SQUARE_M + RP_SEEN_SQUARE_M // 2, kz * RP_SEEN_SQUARE_M + RP_SEEN_SQUARE_M // 2
        row = {"square": f"{kx}:{kz}", "x": x, "z": z, "cells": len(cells), "drivers": len(who),
               "outside_counted_box": box is None or not (box[0] <= x <= box[2] and box[1] <= z <= box[3])}
        if W is not None:
            lat, lon = W.to_latlon(x, z)
            row["lat"], row["lon"] = round(lat, 5), round(lon, 5)
        rows.append(row)
    return {"updated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "about": "Map cells (50 m) driven outside the counted road cells, per 1 km square (x east, z south, game "
                     "metres; the square's centre). Home only, never pushed: for widening the playable estimate.",
            "cell_m": cell_m, "square_m": RP_SEEN_SQUARE_M, "counted_cells": len(counted),
            "counted_box": list(box) if box else None, "squares": rows}


def rp_refuel_spots(result, c):
    """rp_refuel_spots.json (home only, private, no names): where the game's tanks were filled, per 10 m spot (the
    game's own petrol stations need not sit on the OSM ones), so the real stations can be added to the world file."""
    spots = {}
    for x in result.get("rp_spots") or ():
        k = (x["x"], x["z"])
        q = spots.setdefault(k, {"x": x["x"], "z": x["z"], "refuels": 0, "litres": 0.0, "at_station": 0,
                                 "station_ids": set(), "first": x["at"], "last": x["at"]})
        q["refuels"] += 1
        q["litres"] = round(q["litres"] + x["litres"], 1)
        q["at_station"] += 1 if x["at_station"] else 0
        if x["station_id"]:
            q["station_ids"].add(x["station_id"])
        q["last"] = max(q["last"], x["at"])
    W = _rp_mod("evo_world")
    rows = []
    for q in sorted(spots.values(), key=lambda q: (-q["refuels"], q["x"], q["z"])):
        q["station_ids"] = sorted(q["station_ids"])
        if W is not None:
            lat, lon = W.to_latlon(q["x"], q["z"])
            q["lat"], q["lon"] = round(lat, 6), round(lon, 6)
        rows.append(q)
    return {"updated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "about": "Where drivers' game tanks were filled (x east, z south, game metres, rounded to 10 m; "
                     "at_station = refuels the app placed within 40 m of a world fuel station). Home only, never "
                     "pushed: for adding the game's real petrol stations to the world file.",
            "spot_m": RP_SPOT_M, "spots": rows}


# ---------------------------------------------------------------- live hook (called by freeroam_board.run)
_SEEN = None


def _dirty_path():
    return EXPORT + ".dirty"            # an action went into the ledger but its export failed: recompute next minute


def contracts_stale(now=None):
    """True while career_board.json still shows another day's contracts: the first update after local midnight
    recomputes even when nothing new happened (the export is a few KB)."""
    doc = _load(EXPORT, {})
    k = doc.get("contracts") if isinstance(doc, dict) else None
    return not isinstance(k, dict) or k.get("date") != local_day(now)


def clock_due(now=None):
    """True when the clock alone changes the career: a bet deadline in the last export has passed, or the export
    predates "next_clock" (one recompute writes it). Replaces "any bet_offer ever in the ledger" (2026-12-16)."""
    doc = _load(EXPORT, None)
    if not isinstance(doc, dict) or "next_clock" not in doc:
        return True
    nc = doc.get("next_clock")
    return isinstance(nc, (int, float)) and not isinstance(nc, bool) and (now or time.time()) >= nc


def _export(result, c, server=""):
    with _no_gc():                      # -- engine500 --
        _export_files(result, c, server)


def _export_files(result, c, server=""):
    _save_if_changed(EXPORT, export_doc(result, c, server))
    _save_if_changed(PRIVATE, private_doc(result, c), private=True)
    if rp_on(c, day=result.get("today")):     # 6.0, home only: the relay pushes evo_private.json, never this
        try:
            _save_if_changed(RP_SEEN, rp_seen_outside(result, c), private=True)
            _save_if_changed(RP_SPOTS, rp_refuel_spots(result, c), private=True)
        except Exception:               # noqa: BLE001 - a learning file must never fail an export
            pass


LAST_HEALTH = None                      # 2026-12-20 (6.2) K49: {"mods", "shared_errors"} of this process's last recompute


def recompute(names=None, server="", now=None):
    """Compute and export. -> (result, c) when it exported (truthy; evo-relay's exported() accepts it, as it does
    True), False when it did not: 2026-12-20 (6.2) crews2 F2 hook 11 / REVIEW_62 #28: a crews 2.0 degraded compute
    exports nothing (the last good files stay), says so loudly and writes the .dirty mark itself, so the first pass
    after the fix exports. A RuntimeError("career paused: ...") (K29) goes through to the caller."""
    global LAST_HEALTH
    seen = _config_mtime()              # read before the config, so an edit made meanwhile still counts as new
    c = config()
    entries = all_entries()
    names = _learned_names(entries, c, names)       # 6.1 (2026-12-20): + the route names learned from the teleports
    result = compute(entries, c, names, now)
    LAST_HEALTH = {"mods": dict(result.get("mods") or {}), "shared_errors": _int(result.get("shared_errors"))}
    if result.get("degraded"):
        print(f'career: NOT EXPORTED, crews 2.0 degraded: {result.get("degraded_why") or result["degraded"]}', flush=True)
        _write_dirty()
        return False
    _export(result, c, server)
    _write_cars_unknown(result)
    _mark_config_seen(seen)
    _mark_names_seen(names)
    return result, c


def _write_dirty():
    try:
        with open(_dirty_path(), "w", encoding="utf-8") as f:
            f.write(now_ts())
    except OSError:
        pass


def _cars_unknown_path():
    return os.path.join(os.path.dirname(EXPORT), "cars_unknown.json")


def _write_cars_unknown(result):
    """2026-12-20 (6.2) CARS 2.4.5 (home only, never pushed): the app car names no dealer car matches, while rent is
    on. {"updated", "names": [...]} (200 rows); nothing is written while rent is off (R0/R1: no file)."""
    rows = result.get("cars_unknown")
    if rows is None:
        return
    try:
        _save_if_changed(_cars_unknown_path(), {"updated": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                                "names": list(rows)[:200]}, private=True)
    except Exception:                   # noqa: BLE001 - a watch file never fails an export
        pass


def _config_seen_path():
    return EXPORT + ".config-seen"      # 2026-12-16: the career_config.json mtime the last export was made with


def _config_mtime():
    try:
        return repr(os.path.getmtime(CONFIG))
    except OSError:
        return None


def config_changed():
    """True when career_config.json changed since the last export (a switch, a number, a route name), so a config
    edit shows within a minute without any new driving (2026-12-16; before, it waited for the next run or midnight).
    The mark is a file, not memory: the relay imports the engine fresh every minute."""
    cur = _config_mtime()
    if cur is None:
        return False
    try:
        with open(_config_seen_path(), encoding="utf-8") as f:
            return f.read().strip() != cur
    except OSError:
        return True


def _mark_config_seen(mt):
    if mt is None:
        return
    try:
        with open(_config_seen_path(), "w", encoding="utf-8") as f:
            f.write(mt)
    except OSError:
        pass                            # next minute tries again; a missing mark only costs one extra recompute


def update(events, names=None, server="", log=print, extra=None):
    """Add new run/race events to the journal (and `extra` ledger entries, e.g. drag wins); recompute + export
    when something was added, when an export is missing, when a bet deadline passed, after local midnight
    (contracts), after an action whose export failed, or after career_config.json changed."""
    with locked():
        return _update(events, names, server, log, extra)


def _update(events, names, server, log, extra):
    global _SEEN
    names = _merged_names(names)        # 6.1: an older freeroam_board.py passes config.json's names only
    if _SEEN is None:
        _SEEN = {e.get("sig") for e in all_entries()}       # -- engine500 -- (parsed once, recompute uses it again)
    stamp = now_ts()
    new = []
    for ev in events or []:
        e = journal_entry(ev)
        if e and e["sig"] not in _SEEN:
            _SEEN.add(e["sig"])
            e["seen"] = stamp           # when the career learned it: a late race never flips a refund already shown
            new.append(e)
    append_jsonl(JOURNAL, new)
    more = [e for e in (extra or []) if e.get("sig") not in _SEEN]
    for e in more:
        _SEEN.add(e["sig"])
        if e.get("type") == "drag":     # 2026-12-20 (6.2) C2 10.5 hook 18 (K18): when the career learned it
            e["seen"] = stamp
    append_jsonl(LEDGER, more, sync=True)
    dirty = os.path.exists(_dirty_path())
    if not new and not more and os.path.exists(EXPORT) and os.path.exists(PRIVATE) and not dirty \
            and not clock_due() and not contracts_stale() and not config_changed() and not names_changed(names):
        return 0
    done = recompute(names, server)
    if dirty and done:                  # 2026-12-20 (6.2): a degraded compute wrote .dirty itself: it stays
        try:
            os.remove(_dirty_path())
        except OSError:
            pass
    for e in new + more:
        log(f'career: {e["type"]} {route_name(names, e["kind"], e["aid"]) if "aid" in e else e.get("driver", "")} at {e["ts"]}')
    return len(new) + len(more)


def apply_action(sid, action, params, names=None, server="", now=None):
    """Relay entry point: validate against the live career, append to the ledger, re-export. -> message.
    Once the entry is in the ledger the action HAS happened: a failing export is only marked for the next update
    (the user must not see "failed" and pay twice on a retry)."""
    global _SEEN
    names = _merged_names(names)        # 6.1: route names from route_names.json and the learned ones too
    with locked():
        c = config()
        entries = all_entries()
        result = compute(entries, c, names, now)
        entry, msg = check_action(result, c, sid, action, params, now)
        append_jsonl(LEDGER, [entry], sync=True)
        if _SEEN is not None:
            _SEEN.add(entry["sig"])
        try:
            r2 = compute(entries + [entry], c, names, now)
            if r2.get("degraded"):          # 2026-12-20 (6.2) REVIEW_62 #28: no export, .dirty below
                raise RuntimeError("crews 2.0 degraded: not exported")
            _export(r2, c, server)
        except Exception:                                   # noqa: BLE001 - see docstring
            try:
                with open(_dirty_path(), "w", encoding="utf-8") as f:
                    f.write(now_ts())
            except OSError:
                pass
        return msg


def drag_entries(duels, name_to_sids, known_sigs, result=None):
    """Drag duels from the box's public board -> ledger entries for the winner. Paid only when the winner's AND the
    loser's names each map to exactly one career (matched like the drag hub: letters and digits only) and they are
    two different drivers. Pass the relay's `result` (compute()) instead of a name map to also require that the
    winner already had that name when the duel was raced (a name taken over later does not collect old duels)."""
    idx = {}                                        # norm(name) -> {sid: name used since}
    if result is not None:
        for sid, p in result["people"].items():
            if p["name_ts"]:
                idx.setdefault(norm_name(p["driver"]), {})[sid] = p.get("name_since") or ""
    else:
        for k, sids in (name_to_sids or {}).items():
            for s in sids or ():
                idx.setdefault(norm_name(k), {})[s] = ""

    def who(name, ts):
        hits = idx.get(norm_name(name)) or {}
        if len(hits) != 1:
            return None
        sid, since = next(iter(hits.items()))
        return sid if not since or since <= ts else None

    out = []
    for d in duels or []:
        if not isinstance(d, dict) or not d.get("winner") or not isinstance(d.get("ts"), (int, float)):
            continue
        names = sorted(str(x.get("name") or "") for x in d.get("drivers") or [] if isinstance(x, dict))
        if len(names) != 2 or str(d["winner"]) not in names:
            continue
        sig = f'drag|{int(d["ts"])}|{"|".join(names)}'
        if sig in known_sigs:
            continue
        ts = now_ts(d["ts"])
        loser = names[1] if names[0] == str(d["winner"]) else names[0]
        w, l = who(d["winner"], ts), who(loser, ts)
        if w is None or l is None or w == l:
            continue
        out.append({"sig": sig, "type": "drag", "ts": ts, "sid": w, "driver": str(d["winner"]),
                    "vs": [n for n in names if n != d["winner"]], "vs_sid": [l],     # 2026-12-20 (6.2) C2 hook 17 (K18)
                    "distance": _int(d.get("distance")), "margin": d.get("margin")})
    return out


def rebuild_merge(old, fresh, stamp):
    """--rebuild: the fresh parse of the log replaces the journal from the log's first event on; older journal
    entries (a rotated or trimmed log) are kept. "seen" carries over by sig; an entry the live board never journaled
    gets `stamp`, so a race found only now cannot decide a bet whose refund was already shown."""
    old_by_sig = {e.get("sig"): e for e in old}
    first = min((e["ts"] for e in fresh), default=None)
    out = [e for e in old if first is None or str(e.get("ts") or "") < first]
    kept = {e.get("sig") for e in out}
    for e in fresh:
        if e["sig"] in kept:
            continue
        e = dict(e)
        prev = old_by_sig.get(e["sig"])
        if prev is None:
            e["seen"] = stamp
        elif prev.get("seen"):
            e["seen"] = prev["seen"]
        out.append(e)
    return out


def _fmt_money(n, cur):
    return f"{cur} {n:,}"


def main(args):
    global _SEEN
    sys.stdout.reconfigure(encoding="utf-8")
    import freeroam_board as fb
    c_board = fb.cfg()
    names = _merged_names(c_board.get("activity_names") or {})     # 6.1: + route_names.json + the learned names
    server = c_board.get("server_label", "")
    if "--rebuild" in args:
        tr = fb.Tracker()
        follower = fb.LogFollower(c_board["log_path"], 0)
        events = []
        for line in follower.lines():
            tr.feed(line)
            if len(tr.out) > 200:
                events += tr.take()
        events += tr.take()
        fresh, seen = [], set()
        for ev in events:
            e = journal_entry(ev)
            if e and e["sig"] not in seen:
                seen.add(e["sig"])
                fresh.append(e)
        with locked():                  # the relay and the website write the ledger and the exports meanwhile
            old = read_jsonl(JOURNAL)
            entries = rebuild_merge(old, fresh, now_ts())
            if os.path.exists(JOURNAL):
                shutil.copy2(JOURNAL, JOURNAL + time.strftime(".bak-%Y%m%d-%H%M%S"))
            tmp = JOURNAL + ".tmp"
            if os.path.exists(tmp):
                os.remove(tmp)
            append_jsonl(tmp, entries, sync=True)
            os.replace(tmp, JOURNAL)
            _SEEN = None
            done = recompute(names, server)
            if not done:                # 2026-12-20 (6.2): crews 2.0 degraded, nothing exported
                return
            result, c = done
        state = fb.load_json(fb.STATE, None)
        if isinstance(state, dict):                       # seed the board's car -> Steam ID map (service stopped)
            ids = dict(state.get("driver_ids") or {})
            ids.update(tr.sids)
            state["driver_ids"] = {k: ids[k] for k in list(ids)[-fb.MAX_DRIVERS:]}
            fb.save_json(fb.STATE, state)
        print(f"rebuild: {len(events)} events in the log, {len(fresh)} career entries "
              f"({sum(e['type'] == 'run' for e in fresh)} runs, {sum(e['type'] == 'race' for e in fresh)} races), "
              f"{len(entries) - len(fresh)} older journal entries kept, "
              f"{len(tr.sids)} car ids with a Steam ID; ledger kept ({len(read_jsonl(LEDGER))} entries)")
    elif "--check-config" in args:                       # 2026-12-16 (chapters-medals): dry run, writes nothing
        i = args.index("--check-config")
        cand = _load(args[i + 1], None) if i + 1 < len(args) else None
        if not isinstance(cand, dict):
            print("usage: python evo_career.py --check-config <candidate career_config.json>")
            return
        new_c = merged_config(cand)
        for line in config_diff(all_entries(), config(), new_c, names) + config_warnings(new_c):
            print(line)
        return
    else:
        with locked():
            done = recompute(names, server)
        if not done:                    # 2026-12-20 (6.2): crews 2.0 degraded, nothing exported
            return
        result, c = done
    cur = c.get("currency", "EUR")
    for i, d in enumerate(result["drivers"][:20]):
        print(f'{i + 1:>3}. {d["driver"][:24]:<24} {d["rank"]:<15} {d["xp"]:>6} XP  {_fmt_money(d["money"], cur):>12}  '
              f'{d["routes"]}/{c.get("routes_total", 17)} routes, {d["races"]} races, {d["wins"]} wins, {d["cars"]} cars')
    for r in result["recent"][:8]:
        print(f'   {r["at"]}  {r["driver"][:20]:<20} {r["money"]:+7} {r["xp"]:+4}XP  {r["what"]} ({r["route"]})')
    if result.get("skipped"):
        print(f"   {result['skipped']} journal/ledger entries skipped as malformed")


if __name__ == "__main__":
    main(sys.argv[1:])
