"""ChilledDVS Drift 6.2 (2026-12-20): the new F7 pages (contract C-4 of release62/INTEGRATION_62.md).

evo_drift.py imports this module lazily (as evo_rp_app); when the import fails the menu shows the 6.1 pages. The pages
are drawn only with MenuUI's existing helpers (cards, tabs, pager, buttons, chips, pills, notices, the confirm box), in
its design pixels (content 248..1256 x 78..698, 1280x720), and never scroll:
  * Challenges (C2 10.10) on the "contracts" screen, which keeps its key: Now, Open, Crew, Make, Mine, History;
  * Crew v2 (crews2 E7) on the "crew" screen for a driver in a crew with crews 2.0 data: Hub, Members, Activities,
    Rep, Find, Tools (only with a right) and Settings (a driver without a crew keeps 6.1's page: create, join, apply);
  * You (P2 5.7 / 11) on the new "you" screen: Realism (step A), Scenes and Profile (step B).
The C-4 API (VERSION, sections, labels, owns, draw, normalize, confirm_for, next_items, toasts) is pure except draw().
normalize() writes only out["challenges"], out["progress"] and out["crew2"] (evo_drift normalizes features.* itself);
everything read from the network is bounded and typed here, junk becomes None or empty. Times of the career are
Brussels local time ("YYYY-MM-DD HH:MM"). Stdlib only; Python 3.11 and 3.12.
"""
import calendar
import math
import re
import time

VERSION = "7.2.0"
# for evo_drift to merge (MENU_SCREENS, MENU_ICON / MENU_ICON_TEXT, MENU_NEEDS_SIGNIN). Segoe MDL2 Assets (Windows 10)
# has no trophy glyph (rendered and checked 2026-12-20): the You icon is its star U+E735 (as evo_drift's MENU_ICON),
# "Y" without the font.
SCREENS = {"you": ("you", "You")}
ICONS = {"trophy": ("\ue735", "Y")}
NEEDS_SIGNIN = ("you",)

CH_ID = re.compile(r"^(em_)?[0-9a-f]{10}$")                      # evo_actions._CH: the ids an action may name
CREW_ID = re.compile(r"^[0-9a-f]{10}$")
SCENE_ID = re.compile(r"^[a-z]{2,10}$")
ROUTE_KEY = re.compile(r"^[A-Z]{2,12}:[A-Za-z0-9_\-]{1,40}$")    # evo_actions._ROUTE
CH_FMTS = ("contract", "weekly", "pick", "goal", "bounty", "answer", "route", "time", "count", "duel", "meet", "drift",
           "cruise", "race", "record", "counter", "vs")
CH_CAN = ("cancel", "leave", "accept", "decline", "fund", "roster", "checkin")
CH_KEYS = ("today", "eligible", "picks", "next", "mine", "personal", "invites", "going", "crew_events", "rivals",
           "together", "history", "laurels", "influence", "prefs", "limits", "points")
CH_CATS = (("individual", "Solo"), ("social", "With others"), ("crew", "Crew"), ("economic", "Money"),
           ("community", "Together"))
ENDED = ("held", "done", "over", "cancelled", "won", "lost", "expired", "paid", "void")
RANKS = ("Trial", "Member", "Recruiter", "Officer", "Leader", "Founder")         # crews2: rank 0..5
ROLE_IDS = ("trial", "member", "recruiter", "officer", "leader")                 # crew_role's roles (rank 0..4)
CREW_RIGHTS = ("invite", "review", "kick", "promote", "events", "goals", "versus", "notice", "profile", "access")
TIERS = {1: "Known", 2: "Respected", 3: "Renowned", 4: "Elite", 5: "Legendary"}
REP_PARTS = (("ev", "Events held"), ("pr", "Presence"), ("pt", "Points"), ("ch", "Challenges"), ("cp", "Cups"),
             ("co", "Co-hosting"))
SCENE_NAMES = {"ta": "Time attack", "clean": "Clean driving", "jobs": "Jobs", "drag": "Drag", "cars": "Cars",
               "explore": "Exploring", "drift": "Drift", "police": "Police", "races": "Races", "meets": "Meets",
               "business": "Business", "crew": "Crew", "social": "Social"}
WHEN = (("2h", "2 h", 2 * 3600), ("tonight", "Tonight 20-23", 0), ("1d", "1 day", 86400), ("3d", "3 days", 3 * 86400),
        ("7d", "7 days", 7 * 86400))
PRIZES = (0, 500, 1000, 2500, 5000)
STAKES = (0, 500, 1000, 2500)
FUND_STEP = 500
# C2 10.10's Next order: the engine's "k" -> its place (the engine gives 3-5 and 7-8; 1, 2, 6 and 10 come from here)
NEXT_K = {"live": 1, "duel": 2, "bet": 2, "entered": 3, "ends": 3, "contract": 4, "rotd": 4, "personal": 5,
          "emergent": 5, "public": 6, "near": 6, "pick": 7, "together": 8, "medal": 9, "progress": 10}
NEXT_COL = {2: "money", 3: "accent", 4: "accent", 5: "accent", 6: "live", 7: "accent", 8: "ok", 10: "rank"}
REALISM_FOOT = ("The % is extra pay on top of what you earn driving. It never costs you anything: without it you get normal pay.",
                "It needs a car you own or rented, and the app with \u201cRealism rules\u201d on.")      # P2 5.7
WEB_ONLY = "On chilleddvs.com/evo/me: the description, house rules, emblem, titles, switches and the trial."
TOAST_S = 4.0                                     # as evo_drift.MENU_TOAST_S


# ------------------------------------------------------------------------------------------------ small pure helpers
def _d(v):
    return v if isinstance(v, dict) else {}


def _l(v, n):
    return [x for x in v if isinstance(x, dict)][:n] if isinstance(v, list) else []


def _t(v, n=60):
    """Text from the network: no control characters, one line, at most n characters ("…" when cut)."""
    if v is None or isinstance(v, (dict, list, tuple, bool)):
        return ""
    s = " ".join("".join(ch if ch.isprintable() else " " for ch in str(v)).split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "\u2026"


def _i(v, lo=0, hi=10 ** 9, d=0):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return d
    return int(max(lo, min(hi, v)))


def _ts(v):
    """A career time "YYYY-MM-DD HH:MM[:SS]" kept to the minute, or ""."""
    s = v if isinstance(v, str) else ""
    return s[:16] if re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}", s) else ""


def _key(v):
    """A piece of a toast key: letters, digits, _ . - only (evo_drift's queue drops anything else)."""
    return re.sub(r"[^A-Za-z0-9_.\-]", "", str(v or ""))[:40]


def _strs(v, n, rx=None, m=40):
    out = []
    for x in v if isinstance(v, list) else []:
        s = _t(x, m) if isinstance(x, str) else ""
        if s and (rx is None or rx.match(s)) and s not in out:
            out.append(s)
    return out[:n]


def _pt(v):
    """[x, z] in game metres, or None."""
    if isinstance(v, dict):
        v = [v.get("x"), v.get("z")]
    if isinstance(v, (list, tuple)) and len(v) >= 2 and all(
            isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) and abs(c) <= 100000 for c in v[:2]):
        return [float(v[0]), float(v[1])]
    return None


def _bx_off(epoch):
    """Brussels' offset from UTC at that moment (CET / CEST, without tzdata: as evo_rp.brussels_offset_s)."""
    y = time.gmtime(epoch).tm_year

    def last_sunday(m):
        day = calendar.monthrange(y, m)[1]
        while calendar.weekday(y, m, day) != 6:
            day -= 1
        return calendar.timegm((y, m, day, 1, 0, 0))
    return 7200 if last_sunday(3) <= epoch < last_sunday(10) else 3600


def bx_epoch(ts):
    """A career time (Brussels local) -> epoch seconds; 0.0 when it is not one."""
    s = _ts(ts)
    if not s:
        return 0.0
    try:
        naive = calendar.timegm(time.strptime(s, "%Y-%m-%d %H:%M"))
    except (ValueError, OverflowError):
        return 0.0
    return float(naive - _bx_off(naive - 3600))


def bx_text(epoch):
    """Epoch seconds -> "YYYY-MM-DD HH:MM" Brussels local."""
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(epoch + _bx_off(epoch)))


def left_text(secs):
    """40m / 5h / 2d / now."""
    secs = int(secs)
    if secs <= 0:
        return "now"
    if secs < 3600:
        return f"{max(1, secs // 60)}m"
    if secs < 2 * 86400:
        return f"{secs // 3600}h"
    return f"{secs // 86400}d"


# 2026-12-20 (6.2): the engine's laurel kinds (evo_challenges._laurel; "route" is the rival's name for rival_beaten
# and a goal or "route · day" label for together / day_fastest) in plain words.
LAUREL_TEXTS = {"pioneer": "first on {r}", "rival_beaten": "beat {r}", "retaken": "took back {r}",
                "defended": "defended {r}", "answered": "answered on {r}", "day_fastest": "day's fastest, {r}",
                "together": "together: {r}"}


def rank_title(rank, title):
    """"Officer · Pit Boss"; a title that only repeats the rank is not said twice."""
    name = RANKS[rank] if 0 <= rank < len(RANKS) else ""
    return name + (f" \u00b7 {title}" if title and title.strip().lower() != name.lower() else "")


def laurel_text(l):
    kind, r = str(l.get("kind") or ""), str(l.get("route") or "")
    if kind in LAUREL_TEXTS and r:
        return LAUREL_TEXTS[kind].format(r=r)
    return " ".join(b for b in (kind.replace("_", " "), r) if b) or "laurel"


def eur(n, cur="EUR"):
    n = int(n or 0)
    sym = "\u20ac" if cur in ("EUR", "", None) else f"{_t(cur, 4)} "
    return ("-" if n < 0 else "") + sym + f"{abs(n):,}"


def ms_text(ms):
    ms = _i(ms, 0, 10 ** 8)
    if not ms:
        return ""
    m, s = divmod(ms / 1000.0, 60)
    return f"{int(m)}:{s:04.1f}"


# ------------------------------------------------------------------------------------------------ normalize
def _ch_row(x):
    """One challenge row: mine, personal, invites, crew_events, or a public open row (C2 A.2 / 10.7)."""
    rw, me = _d(x.get("reward")), _d(x.get("me"))
    return {"id": x["id"] if isinstance(x.get("id"), str) and CH_ID.match(x["id"]) else "",
            "fmt": x.get("fmt") if x.get("fmt") in CH_FMTS else "", "cat": _t(x.get("cat"), 16),
            "title": _t(x.get("title"), 60), "route": _t(x.get("route"), 40),
            "route_key": x["route_key"] if isinstance(x.get("route_key"), str) and ROUTE_KEY.match(x["route_key"]) else "",
            "role": _t(x.get("role"), 12), "by": _t(x.get("by") or x.get("from"), 40), "tag": _t(x.get("tag"), 5),
            "ends": _ts(x.get("ends")) or _ts(x.get("accept_by")) or _ts(x.get("end")), "start": _ts(x.get("start")),
            "state": _t(x.get("state"), 12), "scope": _t(x.get("scope"), 10), "kind": _t(x.get("kind"), 10),
            "vs": _t(x.get("vs"), 30), "owner": _t(x.get("owner"), 10), "target_ms": _i(x.get("target_ms"), 0, 10 ** 8),
            "stake": _i(x.get("stake"), 0, 10 ** 7), "entrants": _i(x.get("entrants"), 0, 10 ** 5),
            "reward": {k: _i(rw.get(k), 0, 10 ** 7) for k in ("minted", "prize", "pot")},
            "me": {"tries": _i(me.get("tries"), 0, 10 ** 5), "best_ms": _i(me.get("best_ms"), 0, 10 ** 8),
                   "place": _i(me.get("place"), 0, 10 ** 5)},
            "can": _strs(x.get("can"), 7, re.compile("^(" + "|".join(CH_CAN) + ")$")),
            "roster": _strs(x.get("roster"), 4), "point": _pt(x.get("point")),
            "money_ok": _d(x.get("eligible")).get("money") is not False}


def _routes(pv, b, pub):
    """[(route key, name, my best ms)] for Make: route keys come with contracts, picks, personal rows, favourite
    routes and the public rows (the 6.1 export of routes_done has names and times but no keys; a routes_done row with
    a "key", if the career adds one, counts too); the best by name."""
    best = {}
    for r in _l(pv.get("routes_done"), 400):
        name, ms = _t(r.get("name"), 40), _i(r.get("ms"), 0, 10 ** 8)
        if name and ms and (name not in best or ms < best[name]):
            best[name] = ms
    out, seen = [], set()

    def add(key, name, ms=0):
        if isinstance(key, str) and ROUTE_KEY.match(key) and key not in seen and len(out) < 12:
            name = _t(name, 30) or key.split(":", 1)[1]
            seen.add(key)
            out.append((key, name, _i(ms, 0, 10 ** 8) or best.get(name, 0)))
    for k in _l(_d(pv.get("contracts")).get("items"), 5):
        add(k.get("route_key"), k.get("route") or k.get("title"), k.get("my_best_ms"))
    for x in _l(b.get("personal"), 2) + _l(_d(pub).get("open"), 8):
        add(x.get("route_key"), x.get("route"))
    for x in _l(b.get("picks"), 2):
        add(x.get("route_key"), x.get("route"))
    for k in _d(b.get("prefs")).get("fav") or []:
        add(k, "")
    rotd = _d(_d(pub).get("rotd"))
    add(rotd.get("route_key"), rotd.get("route"))
    for r in sorted(_l(pv.get("routes_done"), 400), key=lambda r: _i(r.get("ms"), 0, 10 ** 8) or 10 ** 9):
        add(r.get("key"), r.get("name"), r.get("ms"))                 # 2026-12-20 (6.2): only with a key
    out.sort(key=lambda r: (r[2] == 0, r[1].lower()))
    return out


def ch_data(blk, pub=None, pv=None):
    """me.challenges (C2 A.2, from features.challenges) -> the Challenges pages' data, bounded. pub: the public
    challenges block when the website sends it to the app (features.challenges.public or shop.challenges: open, rotd,
    together, rules), else nothing; pv: the private block (contracts and routes_done, for the Make page)."""
    b, p = _d(blk), _d(pub)
    today = _d(b.get("today"))
    rotd, prow, ptg = _d(today.get("rotd")), _d(p.get("rotd")), _d(p.get("together"))
    el, tg, inf, pf, lim = (_d(b.get(k)) for k in ("eligible", "together", "influence", "prefs", "limits"))
    rules = _d(p.get("rules"))
    fund = rules.get("fund") if isinstance(rules.get("fund"), list) and len(rules["fund"]) == 2 else []
    return {
        "on": True,
        "today": {"date": _t(today.get("date"), 10), "pos": _i(rotd.get("pos"), 0, 10 ** 5),
                  "of": _i(rotd.get("of"), 0, 10 ** 5), "ms": _i(rotd.get("ms"), 0, 10 ** 8),
                  "gap_ms": _i(rotd.get("gap_ms"), 0, 10 ** 8), "route": _t(prow.get("route"), 40),
                  "money": _i(prow.get("money"), 0, 10 ** 7)},
        "eligible": {"money": el.get("money") is not False, "why": _t(el.get("why"), 120)},
        "picks": [{"id": _t(x.get("id"), 16), "title": _t(x.get("title"), 60), "pays": _t(x.get("pays"), 40),
                   "prog": _i(x.get("prog"), 0, 10 ** 5), "count": _i(x.get("count"), 0, 10 ** 5),
                   "done": x.get("done") is True} for x in _l(b.get("picks"), 2)],
        "next": [{"k": _t(x.get("k"), 16), "label": _t(x.get("label"), 20), "text": _t(x.get("text"), 80),
                  "prog": (str(_i(x.get("prog"), 0, 10 ** 5)) if _i(x.get("prog"), 0, 10 ** 5) else "")
                  if isinstance(x.get("prog"), (int, float)) else _t(x.get("prog"), 16),
                  "ends": _ts(x.get("ends")), "point": _pt(x.get("point")), "id": _t(x.get("id"), 16)}
                 for x in _l(b.get("next"), 6) if _t(x.get("text"), 80)],
        "mine": [_ch_row(x) for x in _l(b.get("mine"), 12)],
        "personal": [_ch_row(x) for x in _l(b.get("personal"), 2)],
        "invites": [_ch_row(x) for x in _l(b.get("invites"), 5)],
        "going": [{"id": x["id"], "start": _ts(x.get("start")), "end": _ts(x.get("end")), "in": x.get("in") is True,
                   "point": _pt([x.get("x"), x.get("z")])}
                  for x in _l(b.get("going"), 3) if isinstance(x.get("id"), str) and CH_ID.match(x["id"])],
        "crew_events": [_ch_row(x) for x in _l(b.get("crew_events"), 6)],
        "rivals": [{"driver": _t(x.get("driver"), 40), "score": _i(x.get("score"), -10 ** 5, 10 ** 5),
                    "w": _i(x.get("w"), 0, 10 ** 5), "l": _i(x.get("l"), 0, 10 ** 5), "last": _ts(x.get("last"))}
                   for x in _l(b.get("rivals"), 3) if _t(x.get("driver"), 40)],
        "together": {"mine": _i(tg.get("mine"), 0, 10 ** 5), "min": _i(tg.get("min"), 0, 10 ** 5),
                     "paid": tg.get("paid") is True, "title": _t(ptg.get("title"), 40),
                     "total": _i(ptg.get("total"), 0, 10 ** 7), "target": _i(ptg.get("target"), 0, 10 ** 7)} if tg else None,
        "history": [{"id": _t(x.get("id"), 16), "title": _t(x.get("title"), 60), "state": _t(x.get("state"), 12),
                     "at": _ts(x.get("at")), "money": _i(x.get("money"), -10 ** 7, 10 ** 7),
                     "laurel": _t(x.get("laurel"), 20) if not isinstance(x.get("laurel"), bool) else
                     ("laurel" if x.get("laurel") else "")} for x in _l(b.get("history"), 20)],
        "laurels": [{"kind": _t(x.get("kind"), 20), "route": _t(x.get("route"), 40), "at": _ts(x.get("at"))}
                    for x in _l(b.get("laurels"), 20)],
        "influence": {k: _i(inf.get(k), 0, 10 ** 6) for k in ("played", "tried_mine", "funded_paid")},
        "prefs": {"like": _strs(pf.get("like"), 3, re.compile("^(" + "|".join(c for c, _n in CH_CATS) + ")$")),
                  "hide": _strs(pf.get("hide"), 3, re.compile("^(" + "|".join(c for c, _n in CH_CATS) + ")$")),
                  "len": "short" if pf.get("len") == "short" else "any", "fav": _strs(pf.get("fav"), 3, ROUTE_KEY, 60),
                  "rivals": pf.get("rivals") is not False, "public": pf.get("public") is not False,
                  "invites": pf.get("invites") if pf.get("invites") in ("anyone", "crew", "rivals", "off") else "anyone"},
        "limits": {k: (_i(lim.get(k), 0, 10 ** 6) if k in lim else -1)
                   for k in ("open_left", "make_left_week", "entries_left", "money_wins_left_today", "duels_left_today",
                             "recv_net_left")},
        "points": [{"id": _t(x.get("id"), 16), "label": _t(x.get("label"), 24), "point": _pt([x.get("x"), x.get("z")])}
                   for x in _l(b.get("points"), 6)],
        "open": [_ch_row(x) for x in _l(p.get("open"), 8)],
        "fund": _i(fund[0], 1, 10 ** 6, FUND_STEP) if fund else FUND_STEP,
        "routes": _routes(_d(pv), b, p),
    }


def pg_data(blk, flags):
    """me.progress (P2 9.1) + features.progress -> the You pages' data. flags: features.progress (enabled, and the
    config switches realism / scenes / profile when the website passes them); without them a page shows when its
    data is there (step A sends only realism)."""
    b, f = _d(blk), _d(flags)
    rl = _d(b.get("realism"))
    td = _d(rl.get("today"))
    parts = [{"id": _t(x.get("id"), 16), "label": _t(x.get("label"), 30), "pct": _i(x.get("pct"), 0, 100),
              "on": x.get("on") if isinstance(x.get("on"), bool) else None, "text": _t(x.get("text"), 80),
              "how": _t(x.get("how"), 100)} for x in _l(rl.get("parts"), 4)]
    scenes = {}
    for sid, s in list(_d(b.get("scenes")).items())[:16]:
        if not isinstance(sid, str) or not SCENE_ID.match(sid) or not isinstance(s, dict):
            continue
        nx = _d(s.get("next"))
        sets = [[{"text": _t(m.get("text"), 40), "have": _i(m.get("have"), 0, 10 ** 7), "need": _i(m.get("need"), 0, 10 ** 7)}
                 for m in _l(st, 4)] for st in (nx.get("sets") if isinstance(nx.get("sets"), list) else [])[:3]]
        scenes[sid] = {"level": _i(s.get("level"), 0, 20), "name": _t(s.get("name"), 30), "dim": _t(s.get("dim"), 12),
                       "since": _ts(s.get("since")) or _t(s.get("since"), 10),
                       "next": {"name": _t(nx.get("name"), 30), "sets": [st for st in sets if st]} if nx else None,
                       "opens": _strs(s.get("opens"), 3, None, 40)}
    dims, show, nxt = _d(b.get("dims")), _d(b.get("show")), _d(b.get("next"))

    def flag(k, has):
        v = f.get(k)
        return v if isinstance(v, bool) else bool(has)
    out = {"on": True,
           "realism": {"now_pct": _i(rl.get("now_pct"), 0, 1000), "max_pct": _i(rl.get("max_pct"), 0, 1000),
                       "rules": rl.get("rules") is not False, "parts": parts, "start": _ts(rl.get("start")),
                       "avg_day": _i(rl.get("avg_day"), 0, 10 ** 7),
                       "payback": {k: _i(_d(rl.get("payback")).get(k), 0, 10 ** 7) for k in ("street", "sports", "super", "race",
                                                                                         "formula")},
                       "today": {"money": _i(td.get("money"), 0, 10 ** 7), "xp": _i(td.get("xp"), 0, 10 ** 6),
                                 "complete": td.get("complete") is True}} if rl else None,
           "scenes": scenes,
           "try": [{"scene": _t(x.get("scene"), 10), "text": _t(x.get("text"), 100)} for x in _l(b.get("try"), 3)
                   if _t(x.get("text"), 100)],
           "next": {"scene": _t(nxt.get("scene"), 10), "text": _t(nxt.get("text"), 100)} if _t(nxt.get("text"), 100) else None,
           "dims": {k: _d(dims.get(k)) for k in ("identity", "economic", "social", "legacy", "skill")},
           "show": {"scenes": _strs(show.get("scenes"), 3, SCENE_ID), "clean_public": show.get("clean_public") is True}}
    out["flags"] = {"realism": flag("realism", out["realism"] is not None) and out["realism"] is not None,
                    "scenes": flag("scenes", scenes), "profile": flag("profile", any(out["dims"].values()))}
    return out


def crew2_data(blk, rules_v2=None):
    """features.crews (mine with v2, pref, finder) -> the Crew v2 pages' data; None for a driver without crews 2.0
    data in a crew (6.1's crew page stays: create, join, apply, invites)."""
    b, r = _d(blk), _d(rules_v2)
    m = _d(b.get("mine"))
    v2 = _d(m.get("v2"))
    if not m or not v2 or not CREW_ID.match(str(m.get("id") or "")):
        return None
    rep, lim, pref = _d(v2.get("rep")), _d(v2.get("limits")), _d(b.get("pref"))
    acts = []
    for a in _l(v2.get("acts"), 12):
        if not (isinstance(a.get("id"), str) and CH_ID.match(a["id"])):
            continue
        acts.append({"id": a["id"], "fmt": a.get("fmt") if a.get("fmt") in CH_FMTS else "meet",
                     "title": _t(a.get("title"), 40), "start": _ts(a.get("start")), "t": _i(a.get("t"), 0, 4 * 10 ** 9),
                     "mins": _i(a.get("mins"), 0, 20000), "scope": _t(a.get("scope"), 10), "state": _t(a.get("state"), 12),
                     "going": _i(a.get("going"), 0, 10 ** 4), "me": _t(a.get("me"), 10), "checkin": _ts(a.get("checkin")),
                     "att": _i(a.get("att"), 0, 10 ** 4), "guests": _i(a.get("guests"), 0, 10 ** 4)})
    return {
        "on": True, "id": m["id"], "name": _t(m.get("name"), 24) or "?", "tag": _t(m.get("tag"), 5),
        "rank": _i(v2.get("rank"), 0, 5, 1), "title": _t(v2.get("title"), 24),
        "can": _strs(v2.get("can"), 10, re.compile("^(" + "|".join(CREW_RIGHTS) + ")$")), "notice": _t(v2.get("notice"), 240),
        "acts": acts,
        "warn": [_t(x.get("text"), 140) for x in _l(v2.get("warn"), 5) if _t(x.get("text"), 140)],
        "rep": {"rep": _i(rep.get("rep"), 0, 10 ** 7), "tier": _i(rep.get("tier"), 0, 5),
                "parts": {k: _i(_d(rep.get("parts")).get(k), 0, 10 ** 7) for k, _n in REP_PARTS},
                "next_tier": _i(rep.get("next_tier"), 0, 5), "to_next": _i(rep.get("to_next"), 0, 10 ** 7)} if rep else None,
        "limits": {k: _i(lim.get(k), 0, 10 ** 4) for k in ("texts_left", "edits_left", "starts_left_week", "upcoming_left")},
        "applying": [{"name": _t(x.get("name"), 40), "at": _ts(x.get("at")), "note": _t(x.get("note"), 120),
                      "state": _t(x.get("state"), 12)} for x in _l(v2.get("applying"), 20) if _t(x.get("name"), 40)],
        "invited": [{"name": _t(x.get("name"), 40), "until": _ts(x.get("until"))}
                    for x in _l(v2.get("invited"), 20) if _t(x.get("name"), 40)],
        "members": [{"driver": _t(x.get("driver"), 40), "since": _ts(x.get("since")), "rank": _i(x.get("rank"), 0, 5, 1),
                     "title": _t(x.get("title"), 24), "away": x.get("away") is True, "trial_until": _ts(x.get("trial_until"))}
                    for x in _l(m.get("members"), 60) if _t(x.get("driver"), 40)],
        "pref": {"named": pref.get("named") is True, "invites": "none" if pref.get("invites") == "none" else "all",
                 "scout": pref.get("scout") is True, "block": _strs(pref.get("block"), 20, CREW_ID)},
        "finder": [{"id": x["id"], "name": _t(x.get("name"), 24), "tag": _t(x.get("tag"), 5),
                    "size": _i(x.get("size"), 0, 1000), "max": _i(x.get("max"), 0, 1000),
                    "tier": _i(_d(x.get("v2")).get("tier"), 0, 5), "rep": _i(_d(x.get("v2")).get("rep"), 0, 10 ** 7)}
                   for x in _l(b.get("finder"), 60) if isinstance(x.get("id"), str) and CREW_ID.match(x["id"])],
        "window_days": _i(r.get("window_days"), 0, 365),
    }


def normalize(raw, out):
    """menu_data's 6.2 part (C-4): the /api/evo-app/me answer (or its private block alone) -> out["challenges"],
    out["progress"], out["crew2"]; None while a part is off or missing (the 6.1 page shows). Writes no other key."""
    raw = raw if isinstance(raw, dict) else {}
    if "private" in raw or "features" in raw:
        pv, feats = _d(raw.get("private")), _d(raw.get("features"))
    else:
        pv, feats = raw, {}
    shop = _d(pv.get("shop"))
    out["challenges"] = out["progress"] = out["crew2"] = None
    fc = feats.get("challenges")
    if isinstance(fc, dict) and fc.get("enabled") is True:            # C2 10.8: features.challenges = me.challenges
        try:
            blk = fc if any(k in fc for k in CH_KEYS) else _d(pv.get("challenges"))
            pub = fc.get("public") if isinstance(fc.get("public"), dict) else shop.get("challenges")
            out["challenges"] = ch_data(blk, pub, pv)
        except Exception:
            out["challenges"] = None
    fp = feats.get("progress")
    if isinstance(fp, dict) and fp.get("enabled") is True:            # P2 11.1: shown while features.progress.enabled
        try:
            blk = pv.get("progress") if isinstance(pv.get("progress"), dict) else fp
            pg = pg_data(blk, {k: v for k, v in fp.items() if isinstance(v, bool)})
            out["progress"] = pg if any(pg["flags"].values()) else None
        except Exception:
            out["progress"] = None
    fcr = feats.get("crews")
    if isinstance(fcr, dict) and fcr.get("enabled") is True:          # crews2 E7: features.crews (else 6.1's private.crew)
        try:
            blk = fcr if any(k in fcr for k in ("mine", "finder", "invites")) else _d(pv.get("crew"))
            out["crew2"] = crew2_data(blk, _d(_d(shop.get("crews")).get("rules")).get("v2"))
        except Exception:
            out["crew2"] = None
    return out


# ------------------------------------------------------------------------------------------------ menu wiring
def _ch(d):
    c = _d(d).get("challenges")
    return c if isinstance(c, dict) and c.get("on") else None


def _pg(d):
    p = _d(d).get("progress")
    return p if isinstance(p, dict) and p.get("on") else None


def _cr(d):
    c = _d(d).get("crew2")
    return c if isinstance(c, dict) and c.get("on") and _d(_d(d).get("crew")).get("on") is not False else None


def you_pages(d):
    """The You section's pages in their order (Realism, Scenes, Profile), only those switched on."""
    p = _pg(d)
    if p is None:
        return ()
    f = p["flags"]
    return tuple(page for page, on in ((("you:realism", "Realism", "realism"), f["realism"]),
                                       (("you:scenes", "Scenes", "scenes"), f["scenes"]),
                                       (("you:profile", "Profile", "profile"), f["profile"])) if on)


def sections(data):
    """The rail sections this module adds (C-4): You while P2 shows a page."""
    pages = you_pages(data)
    return [("you", "You", "Y", "trophy", pages)] if pages else []


def labels(data):
    """Screen names this module changes: "contracts" is "Challenges" while C2 is live."""
    return {"contracts": "Challenges"} if _ch(data) else {}


def owns(scr, data):
    """True when this module draws the screen: "contracts" (C2 live), "crew" (in a crew with crews 2.0 data),
    "you" / "you:*" (P2 on)."""
    base = str(scr or "").partition(":")[0]
    if base == "contracts":
        return _ch(data) is not None
    if base == "crew":
        return _cr(data) is not None
    if base == "you":
        return bool(you_pages(data))
    return False


# ------------------------------------------------------------------------------------------------ confirm boxes
def _row_of(ch, cid):
    for k in ("mine", "invites", "personal", "open", "crew_events"):
        for r in (ch or {}).get(k) or []:
            if cid and r.get("id") == cid:
                return r
    return {}


def confirm_for(action, params, data):
    """The confirm boxes of this module (plan 4.1): the ch_* kinds that hold money or commit the driver, the crews2
    kinds (kick, rank change, hand over) while the crew v2 pages show, and prog_show. None = not this module's
    (ch_rsvp never has a box; ch_prefs and crew_pref save from their own page; crew_leave keeps 6.1's box)."""
    p, d = _d(params), _d(data)
    cur = d.get("currency") or "EUR"
    wallet = d.get("money") if isinstance(d.get("money"), int) and not isinstance(d.get("money"), bool) else None
    ch = _ch(d) or {}
    row = _row_of(ch, p.get("ch"))
    title = row.get("title") or "this challenge"

    def after(n):
        return [("Wallet after", eur(wallet - n, cur))] if wallet is not None and n else []
    if action == "ch_create" and p.get("fmt") in ("meet", "drift"):     # 21/12: the in-game Activities form
        start, mins = _i(p.get("start"), 0, 10 ** 10), _i(p.get("mins"), 0, 20000)
        rows = [("Starts", bx_text(start)), ("Ends", bx_text(start + mins * 60)),
                ("For", "Your crew" if p.get("scope") == "crew" else "Everyone"), ("Place", "where your car is now")]
        return {"title": "Start a meet" if p.get("fmt") == "meet" else "Start a drift session", "rows": rows,
                "note": "Place, start and length cannot change later. Cancel and make a new one instead.",
                "ok": "Put it on the calendar", "bad": False}
    if action == "ch_create":
        prize, stake = _i(p.get("prize"), 0, 10 ** 7), _i(p.get("stake"), 0, 10 ** 7)
        money = prize or stake
        start = _i(p.get("start"), 0, 10 ** 10)
        rows = ([("Prize held now", eur(prize, cur))] if prize else []) + ([("Stake held now", eur(stake, cur))] if stake else [])
        rows += after(money)
        if start and _i(p.get("mins"), 0, 20000):
            rows.append(("Ends", bx_text(start + _i(p.get("mins"), 0, 20000) * 60)))
        who = _t(p.get("to"), 40) if p.get("fmt") == "duel" else {"crew": "Your crew", "invite": "Invited drivers"}.get(
            p.get("scope"), "Everyone")
        rows += [("Who can enter", who or "-"), ("Decided by", "the server log")]
        if prize:
            rows.append(("Unclaimed money", "comes back to you"))
        note = ("Both of you must drive, or both get the stake back. " if stake else "") + \
            "The career checks the rules and holds the money now; the server log decides who wins."
        return {"title": _t(p.get("title"), 40) or "Make a challenge", "rows": rows[:6], "note": note,
                "ok": f"Make it \u00b7 {eur(money, cur)}" if money else "Make it", "bad": False}
    if action == "ch_enter":
        money_ok = ch.get("eligible", {}).get("money", True) and row.get("money_ok", True)
        rows = [("Route", row.get("route") or "-")] + ([("Target", ms_text(row["target_ms"]))] if row.get("target_ms") else []) \
            + ([("Ends", row["ends"])] if row.get("ends") else [])
        why = ch.get("eligible", {}).get("why") or "no money prizes for you yet"
        return {"title": f"Enter: {title}", "rows": rows,
                "note": "Entering is free. Your runs on the route count from now; the server log decides."
                + ("" if money_ok else f" Result only: {why}."),
                "ok": "Enter" if money_ok else "Enter (result only)", "bad": False}
    if action == "ch_leave":
        return {"title": f"Leave: {title}", "rows": [], "note": "Your runs stop counting for it. Nothing is paid or charged.",
                "ok": "Leave", "bad": True}
    if action == "ch_cancel":
        money = row.get("reward", {}).get("prize", 0) or row.get("stake", 0)
        return {"title": f"Cancel: {title}", "rows": [("Comes back to you", eur(money, cur))] if money else [],
                "note": "The career cancels it while nobody has entered and pays back what it held.", "ok": "Cancel it",
                "bad": True}
    if action == "ch_accept":
        stake = row.get("stake", 0)
        return {"title": f"Accept: {title}", "rows": ([("Stake held now", eur(stake, cur))] + after(stake)) if stake else [],
                "note": ("Both of you must drive in the window, or both get the stake back. " if stake else "")
                + "The server log decides.", "ok": f"Accept \u00b7 {eur(stake, cur)}" if stake else "Accept", "bad": False}
    if action == "ch_decline":
        return {"title": f"Decline: {title}", "rows": [], "note": "Nothing is charged. The other driver gets back what they held.",
                "ok": "Decline", "bad": False}
    if action == "ch_fund":
        amount = _i(p.get("amount"), 0, 10 ** 7)
        return {"title": f"Fund: {title}", "rows": [("You add", eur(amount, cur))] + after(amount),
                "note": "It goes into the pot for whoever takes it. If nobody does, it comes back to you.",
                "ok": f"Fund \u00b7 {eur(amount, cur)}", "bad": False}
    if action == "ch_roster":
        return {"title": f"Roster: {title}", "rows": [("Drivers", ", ".join(_strs(p.get("names"), 4)) or "-")],
                "note": "Only these drivers count for your crew in this versus.", "ok": "Save the roster", "bad": False}
    if action == "prog_show":
        card = [SCENE_NAMES.get(s, s) for s in _strs(p.get("scenes"), 3, SCENE_ID)]
        rows = [("Scenes", ", ".join(card) or "none"), ("Clean driving", "shown" if p.get("clean_public") is True else "hidden")]
        return {"title": "Your public card", "rows": rows, "note": "Other drivers see this on your public page. "
                "Change it any time.", "ok": "Save", "bad": False}
    cr = _cr(d)
    if cr is None:
        return None
    who = _t(p.get("to"), 40) or "this driver"
    if action == "crew_kick":
        return {"title": f"Remove {who}", "rows": [("Crew", f"[{cr['tag']}] {cr['name']}")],
                "note": "They leave the crew at once and can join again later.", "ok": "Remove", "bad": True}
    if action == "crew_role":
        role = p.get("role")
        name = RANKS[ROLE_IDS.index(role)] if role in ROLE_IDS else "a new rank"
        return {"title": f"{who}: {name}", "rows": [("Crew", f"[{cr['tag']}] {cr['name']}")],
                "note": "Ranks decide who may invite, review, remove, start activities and more.", "ok": "Change rank",
                "bad": False}
    if action == "crew_lead":
        return {"title": f"Make {who} the Founder", "rows": [("You become", "Leader")],
                "note": "The Founder runs the crew from now on; only they can hand it back.", "ok": "Hand it over", "bad": True}
    return None


# ------------------------------------------------------------------------------------------------ Next and toasts
def _item(order, label, text, prog="", col=None, key="", public=False):
    return {"order": order, "label": _t(label, 16) or "Next", "text": _t(text, 80), "prog": _t(prog, 30),
            "colour": col or NEXT_COL.get(order, "accent"), "key": _t(key, 100), "public": public}


def next_items(data, now, events="all", here=None):
    """Next pill candidates (plan 4.2 / C2 10.10) as evo_drift's next62() reads them: [{"order" 1-10, "label",
    "text", "prog", "colour", "key", "public"}], sorted by order (the engine's order stays inside one number).
    From here: 2 an active bet, the engine's me.challenges.next (3 entered and ending within 24 h, 4 contract or Route
    of the Day, 5 personal, 7 pick, 8 Together, public), 6 an open public row within 3 km of here = (x, z) of the app's
    own position, and 10 progress.next. Item 1 is RPMode.live_pill(), 9 the medal and 10's "Done" stay evo_drift's.
    events: the "Events and challenges" setting (next62() applies it too): off drops 1-8, mine drops the public ones."""
    d = _d(data)
    out = []
    ch = _ch(d)
    if ch is not None and events != "off":
        for b in d.get("bets") or []:
            if isinstance(b, dict) and b.get("state") == "active":
                out.append(_item(2, "Bet", f"vs {_t(b.get('other'), 24)} \u00b7 {eur(_i(b.get('stake')), d.get('currency'))}",
                                 _t(b.get("expires"), 8), "money", "bet:" + _t(b.get("id"), 10)))
                break
        for x in ch["next"]:
            order = NEXT_K.get(x["k"], 5)
            public = order in (6, 8)
            if events == "mine" and public:
                continue
            left = bx_epoch(x["ends"]) - now if x["ends"] else None
            if order == 5 and left is not None and left <= 86400:
                order = 3                       # anything of mine that ends within 24 h is item 3
            out.append(_item(order, x["label"], x["text"], left_text(left) if left is not None else x["prog"],
                             key=f"ch:{x['k']}:{x['id'] or len(out)}", public=public))
        if here is not None and events == "all":
            near = []
            for r in ch["open"]:
                if r["point"] and r["id"]:
                    dist = math.hypot(r["point"][0] - here[0], r["point"][1] - here[1])
                    if dist <= 3000:
                        near.append((dist, r))
            if near:
                dist, r = min(near, key=lambda v: v[0])
                money = sum(r["reward"].values())
                out.append(_item(6, "Near", f"{r['title']} \u00b7 {r['route']}" + (f" \u00b7 {eur(money, d.get('currency'))}" if money else ""),
                                 f"{dist / 1000.0:.1f} km", "live", f"ch:near:{r['id']}", True))
    pg = _pg(d)
    if pg is not None and pg.get("next"):
        out.append(_item(10, "Next level", pg["next"]["text"], "", "rank", "pg:next:" + (pg["next"]["scene"] or "x")))
    out.sort(key=lambda x: x["order"])
    return out


def toasts(old, new, now):
    """Toasts from a change between two menu_data dicts (old None = the first answer: nothing). -> [(kind, text,
    key)] for evo_drift's queue: challenge results and offers, crew activities held and scene level-ups (step B).
    "Today's realism bonus is complete" is evo_drift's own (MenuMode._toasts62, from me.real). Keys as plan 4.3:
    ch:<id>:<step>, crew:<id>:<step>, pg:lvl:<scene>:<level>."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return []
    out = []
    oc, nc = _ch(old), _ch(new)
    if oc is not None and nc is not None:
        seen = {(h["id"], h["state"]) for h in oc["history"]}
        for h in nc["history"][:5]:
            if h["id"] and (h["id"], h["state"]) not in seen:
                won = f" \u00b7 +{eur(h['money'], new.get('currency'))}" if h["money"] > 0 else ""
                out.append(("money" if h["money"] > 0 else "challenge", f"{h['title'] or 'Challenge'}: {h['state'] or 'decided'}{won}",
                            f"ch:{h['id']}:{_key(h['state']) or 'result'}"))
        had = {r["id"] for r in oc["invites"]}
        for r in nc["invites"]:
            if r["id"] and r["id"] not in had:
                out.append(("challenge", f"{r['title'] or 'A challenge'} from {r['by'] or 'a driver'}: F7 > Challenges > Mine",
                            f"ch:{r['id']}:offer"))
    op, npg = _pg(old), _pg(new)
    if op is not None and npg is not None:
        for sid, s in npg["scenes"].items():
            o = op["scenes"].get(sid)
            if o is not None and s["level"] > o["level"] and s["name"]:
                opens = (" \u00b7 opens " + ", ".join(s["opens"])) if s["opens"] else ""
                out.append(("progress", f"{s['name']} \u00b7 {SCENE_NAMES.get(sid, sid)}{opens}", f"pg:lvl:{sid}:{s['level']}"))
    ocr, ncr = _cr(old), _cr(new)
    if ocr is not None and ncr is not None:
        before = {a["id"]: a["state"] for a in ocr["acts"]}
        for a in ncr["acts"]:
            if a["state"] == "held" and before.get(a["id"]) not in (None, "held"):
                out.append(("crew", f"[{ncr['tag']}] {a['title'] or a['fmt']} held \u00b7 {a['att']} drivers",
                            f"crew:{a['id']}:held"))
    return out


# ------------------------------------------------------------------------------------------------ drawing helpers
def _rp_mode(ui):
    """evo_rp_app's RPMode while roleplay runs (the live event, the app's own position), else None."""
    rpm = getattr(ui.mode, "rp_mode", None)
    return rpm if rpm is not None else getattr(getattr(ui.mode, "rp", None), "rp", None)


def _here(ui):
    s = getattr(getattr(_rp_mode(ui), "core", None), "sample", None)
    return (s["x"], s["z"]) if isinstance(s, dict) and "x" in s and "z" in s else None


def _send(ui, d, action, params, label):
    """An action without a confirm box (ch_rsvp, ch_prefs, crew_pref, crew_review): straight into the app's actions."""
    mode = ui.mode
    ok, why = ui._can_act(d)
    if ok:
        mode.net.act(action, params, label)
        mode.toast = ("wait", f"{label}: sent to chilleddvs.com", mode.clock() + TOAST_S)
    else:
        mode.toast = ("err", why[:1].upper() + why[1:], mode.clock() + TOAST_S)
    mode.redraw(force=True)


def _ask(ui, ok, action, params):
    return (lambda: ui.mode.ask(action, params)) if ok else None


def _tabs(ui, key, tabs, default, right="", alias=None):
    """MenuUI.tabs with a known tab: an old or unknown nav.tab[key] (6.1's "mine" on the crew screen) becomes default
    (or its alias)."""
    nav = ui.mode.nav
    ids = [t[0] for t in tabs]
    if nav.tab.get(key) not in ids:
        nav.tab[key] = (alias or {}).get(nav.tab.get(key), default)
        if nav.tab[key] not in ids:
            nav.tab[key] = ids[0]
    ui.tabs(key, tabs, right)
    return nav.tab[key]


def _page(ui, key, n, per):
    nav = ui.mode.nav
    pages = max(1, (n + per - 1) // per)
    pg = max(0, min(pages - 1, int(nav.page.get(key, 0) or 0)))
    nav.page[key] = pg
    return pg, pages


def _chip_w(ui, label):
    return ui.font(ui.HEAD, 12).measure(label.upper()) / ui.S + 22


def _chips(ui, x, y, w, opts, cur, pick, enabled=True):
    """A row of chips that never runs past x + w (the ones that do not fit are left out). -> how many were drawn."""
    cx, n = x, 0
    for val, lab in opts:
        lab = _t(lab, 22)
        if cx + _chip_w(ui, lab) > x + w:
            break
        cx += ui.paint.chip(cx, y, lab, cur == val, (lambda v=val: pick(v)) if enabled else None) + 8
        n += 1
    return n


def draw(ui, d, scr):
    """Draw one of this module's screens (owns() said yes) with MenuUI's helpers."""
    base = str(scr or "").partition(":")[0]
    if base == "contracts":
        return draw_challenges(ui, d)
    if base == "crew":
        return draw_crew(ui, d)
    if base == "you":
        return draw_you(ui, d)
    return None


# ------------------------------------------------------------------------------------------------ Challenges
def draw_challenges(ui, d):
    ch = _ch(d)
    cur = d.get("currency") or "EUR"
    tabs = [("now", "Now", ""), ("open", "Open", (len(ch["open"]) + len(ch["personal"])) or ""),
            ("crew", "Crew", len(_event_rows(d, ch)) or ""), ("make", "Make", ""),
            ("mine", "Mine", (len(ch["mine"]) + len(ch["invites"])) or ""), ("history", "History", "")]
    # -- missions --
    if _missions() is not None:
        tabs.insert(1, ("missions", "Missions", ""))
    # -- missions --
    money = d.get("money")
    tab = _tabs(ui, "contracts", tabs, "now", eur(money, cur) if d.get("private") and isinstance(money, int) else "")
    x, y, w = ui.CX, ui.CY + 56, ui.CW
    {"missions": _ch_missions, "now": _ch_now, "open": _ch_open, "crew": _ch_crew, "make": _ch_make, "mine": _ch_mine,
     "history": _ch_history}[tab](ui, d, ch, x, y, w)
    if tab not in ("make", "history") and not (tab == "now" and ui.mode.nav.sel.get("ch_tune")):
        ui.act_note(d, ui.CY + 586)


# -- missions --
def _missions():
    try:
        import evo_missions
        return evo_missions
    except Exception:
        return None


def _ch_missions(ui, d, ch, x, y, w):
    """Today's three missions, the server's goal, the week and the clean record (evo_missions.draw)."""
    rpm = _rp_mode(ui)
    core = getattr(rpm, "core", None)
    cd = core.clean_card() if hasattr(core, "clean_card") else {}
    _missions().draw(ui, d, ch.get("together"), cd, x, y, w, lambda n: eur(n, d.get("currency") or "EUR"))
# -- missions --


def _ch_now(ui, d, ch, x, y, w):
    P, p = ui.pal, ui.paint
    if ui.mode.nav.sel.get("ch_tune"):
        return _ch_tune(ui, d, ch, x, y, w)
    now = ui.mode.clock()
    rpm = _rp_mode(ui)
    try:
        live = rpm.live_pill() if rpm is not None and hasattr(rpm, "live_pill") else None
    except Exception:
        live = None
    items = next_items(d, now, here=_here(ui))
    ui.card(x, y, w, 72, accent=True)
    p.text(x + 20, y + 12, "NEXT", ui.HEAD, 11, P["accent"])
    if live:
        lv = getattr(getattr(rpm, "core", None), "ch_live", None)
        p.text(x + 20, y + 30, live[0], ui.COND, 22, P["fg"], maxw=w - 220)
        if isinstance(lv, dict) and lv.get("id") and not lv.get("in"):
            p.button(x + w - 170, y + 18, 150, 36, "Check in", (lambda c=lv["id"]: _send(
                ui, d, "ch_rsvp", {"ch": c, "going": True}, "Check in")) if ui._can_act(d)[0] else None, "primary", 13)
    elif items:
        it = items[0]
        p.text(x + 20, y + 30, f"{it['label']} \u00b7 {it['text']}", ui.COND, 22, P["fg"], maxw=w - 150)
        if it["prog"]:
            p.text(x + w - 20, y + 36, it["prog"], ui.HEAD, 14, P["muted"], anchor="ne")
    else:
        p.text(x + 20, y + 34, "Nothing open right now: drive a route, a job or a race.", ui.TEXT, 14, P["muted"])
    y += 84
    t = ch["today"]
    kit = [i for i in _d(d.get("contracts")).get("items") or [] if isinstance(i, dict)]
    ui.card(x, y, w, 64)
    p.text(x + 20, y + 10, "TODAY", ui.HEAD, 11, P["muted"])
    rotd = "Route of the Day" + (f": {t['route']}" if t["route"] else "")
    if t["pos"] and t["of"]:
        rotd += f" \u00b7 P{t['pos']}/{t['of']}" + (f" \u00b7 {ms_text(t['ms'])}" if t["ms"] else "") + \
            (f" (+{t['gap_ms'] / 1000:.1f} s)" if t["gap_ms"] else "")
    else:
        rotd += " \u00b7 no time yet"
    p.text(x + 20, y + 30, rotd, ui.TEXT, 15, P["fg"], maxw=w - 240, bold=True)
    if kit:
        p.text(x + w - 20, y + 32, f"contracts {sum(1 for i in kit if i.get('done'))}/{len(kit)}", ui.HEAD, 14, P["fg"], anchor="ne")
    y += 76
    ui.colhead(x, y, w, "For you", "no money: practice picks")
    p.button(x + w - 330, y - 4, 130, 30, "Tune picks", lambda: (ui.mode.nav.sel.__setitem__("ch_tune", True), ui.render()),
             "ghost", 12)
    y += 34
    if not ch["picks"]:
        p.text(x, y + 6, "No picks today.", ui.TEXT, 13, P["muted"])
        y += 34
    for pk in ch["picks"]:
        ui.card(x, y, w, 40)
        p.icon(x + 18, y + 20, "check" if pk["done"] else "drive", 13, P["money"] if pk["done"] else P["muted"])
        p.text(x + 38, y + 20, pk["title"], ui.TEXT, 13.5, P["muted"] if pk["done"] else P["fg"], anchor="w", maxw=w - 320)
        p.text(x + w - 16, y + 20, "done" if pk["done"] else pk["pays"], ui.TEXT, 12.5, P["muted"], anchor="e", maxw=260)
        y += 46
    wit = [i for i in _d(d.get("weekly")).get("items") or [] if isinstance(i, dict)]
    p.text(x, y + 6, "THIS WEEK", ui.HEAD, 11, P["muted"])
    p.text(x + 110, y + 3, f"weekly {sum(1 for i in wit if i.get('done'))}/{len(wit)}" if wit else "no weekly goals",
           ui.TEXT, 13.5, P["fg"])
    y += 32
    tg = ch["together"]
    if tg is not None:
        ui.card(x, y, w, 60)
        p.text(x + 20, y + 10, "TOGETHER", ui.HEAD, 11, P["muted"])
        if tg["target"]:
            p.text(x + 120, y + 8, f"{tg['title'] or 'This week'} \u00b7 {tg['total']:,}/{tg['target']:,}", ui.TEXT, 13.5,
                   P["fg"], maxw=w - 320)
            p.bar(x + 20, y + 38, w - 300, 8, tg["total"] / max(1, tg["target"]))
        mine_ok = tg["min"] > 0 and tg["mine"] >= tg["min"]
        p.text(x + w - 20, y + 12, f"you {tg['mine']}/{tg['min']}" + (" \u00b7 paid" if tg["paid"] else ""), ui.HEAD, 14,
               P["money"] if mine_ok else P["fg"], anchor="ne")
        y += 70
    if not ch["eligible"]["money"] and ch["eligible"]["why"] and y < 560:
        p.wrap(x, y + 2, "Money prizes: " + ch["eligible"]["why"] + ".", ui.TEXT, 12.5, P["muted"], w, 2)


def _ch_tune(ui, d, ch, x, y, w):
    """Tune picks (C2 4.4): what kinds you like or hide, short ones only, rivals and public rows; saved with ch_prefs
    (no confirm box)."""
    P, p = ui.pal, ui.paint
    nav = ui.mode.nav
    pf = ch["prefs"]
    form = nav.sel.setdefault("ch_prefs", {"like": list(pf["like"]), "hide": list(pf["hide"]), "len": pf["len"],
                                           "rivals": pf["rivals"], "public": pf["public"], "invites": pf["invites"]})
    ok = ui._can_act(d)[0]
    ui.colhead(x, y, w, "Tune your picks", "two picks a day, no money")

    def flip(k, v):
        other = "hide" if k == "like" else "like"
        if v in form[k]:
            form[k].remove(v)
        elif len(form[k]) < 3:
            form[k].append(v)
            if v in form[other]:
                form[other].remove(v)
        ui.render()
    y += 44
    for k, lab in (("like", "More of"), ("hide", "Less of")):
        p.text(x, y + 8, lab.upper(), ui.HEAD, 11, P["muted"])
        cx = x + 250                                     # as the rows below
        for c, name in CH_CATS:
            cx += p.chip(cx, y, name, c in form[k], lambda kk=k, cc=c: flip(kk, cc)) + 8
        y += 46
    rows = (("len", "Length", (("any", "Any"), ("short", "Short only"))),
            ("rivals", "Rival picks", ((True, "Yes"), (False, "No"))),
            ("public", "Show me in public rows", ((True, "Yes"), (False, "No"))),
            ("invites", "Invites from", (("anyone", "Anyone"), ("crew", "My crew"), ("rivals", "Rivals"), ("off", "Nobody"))))
    for k, lab, opts in rows:
        p.text(x, y + 8, lab.upper(), ui.HEAD, 11, P["muted"])
        _chips(ui, x + 250, y, w - 250, opts, form[k], lambda v, kk=k: (form.__setitem__(kk, v), ui.render()))
        y += 46
    p.wrap(x, y + 6, "Picks are practice goals: they pay XP, never money. The career keeps your choice for the next picks.",
           ui.TEXT, 12.5, P["muted"], w - 300, 2)
    p.button(x, 640, 140, 40, "Back", lambda: (nav.sel.pop("ch_tune", None), nav.sel.pop("ch_prefs", None), ui.render()),
             "ghost", 13)
    p.button(x + w - 200, 640, 200, 40, "Save picks", (lambda: (nav.sel.pop("ch_tune", None), nav.sel.pop("ch_prefs", None), _send(
        ui, d, "ch_prefs", {"like": list(form["like"]), "hide": list(form["hide"]), "len": form["len"],
                            "rivals": bool(form["rivals"]), "public": bool(form["public"]), "invites": form["invites"]},
        "Challenge picks"))) if ok else None, "primary", 13)


def _open_rows(ch, flt, here):
    rows = [dict(r, src="personal") for r in ch["personal"]] + [dict(r, src="open") for r in ch["open"]]
    if flt == "near":
        rows = [r for r in rows if here and r["point"] and math.hypot(r["point"][0] - here[0], r["point"][1] - here[1]) <= 3000]
    elif flt == "records":
        rows = [r for r in rows if r["fmt"] in ("bounty", "record", "answer")]
    elif flt == "players":
        rows = [r for r in rows if r["owner"] == "player" or r["fmt"] in ("route", "time", "count")]
    elif flt == "crews":
        rows = [r for r in rows if r["tag"] or r["owner"] == "crew"]
    return rows


def _ch_open(ui, d, ch, x, y, w):
    P, p = ui.pal, ui.paint
    cur, now, nav = d.get("currency") or "EUR", ui.mode.clock(), ui.mode.nav
    here = _here(ui)
    flt = nav.sel.get("ch_open_f") if nav.sel.get("ch_open_f") in ("all", "near", "records", "players", "crews") else "all"
    _chips(ui, x, y, w, (("all", "All"), ("near", "Near"), ("records", "Records"), ("players", "Players"), ("crews", "Crews")),
           flt, lambda v: (nav.sel.__setitem__("ch_open_f", v), nav.page.__setitem__("ch_open", 0), ui.render()))
    y += 44
    rows = _open_rows(ch, flt, here)
    if not rows:
        text = ("Your live position is needed for Near (Share my drive on, on the free roam)." if flt == "near" and not here else
                "Open challenges, bounties and records to beat are on chilleddvs.com (Leaderboards > Career). Your own "
                "offers and entries are under Mine.")
        return ui.notice(x, y, w, 150, "Nothing open here right now", text, "check")
    pg, pages = _page(ui, "ch_open", len(rows), 6)
    mine_ids = {r["id"] for r in ch["mine"]}
    ok = ui._can_act(d)[0]
    for i, r in enumerate(rows[pg * 6:pg * 6 + 6]):
        ry = y + i * 62
        ui.card(x, ry, w, 56, accent=r["src"] == "personal")
        p.text(x + 18, ry + 9, r["title"] or "Challenge", ui.TEXT, 14.5, P["fg"], bold=True, maxw=w - 480)
        bits = [r["route"]] + ([f"[{r['tag']}]"] if r["tag"] else []) + ([f"by {r['by']}"] if r["by"] else [])
        if r["ends"]:
            left = bx_epoch(r["ends"]) - now
            bits.append("ending now" if left <= 0 else "ends in " + left_text(left))     # past: the close is on its way
        if here and r["point"]:
            bits.append(f"{math.hypot(r['point'][0] - here[0], r['point'][1] - here[1]) / 1000.0:.1f} km")
        p.text(x + 18, ry + 33, " \u00b7 ".join(b for b in bits if b), ui.TEXT, 12.5, P["muted"], maxw=w - 480)
        money = sum(r["reward"].values())
        if money:
            p.pill(x + w - 330, ry + 19, eur(money, cur), "ok", 12)
        if r["id"] in mine_ids:
            p.text(x + w - 20, ry + 28, "entered", ui.TEXT, 12.5, P["muted"], anchor="e")
        elif r["id"]:
            money_ok = ch["eligible"]["money"] and r["money_ok"]
            p.button(x + w - 170, ry + 10, 150, 36, "Enter" if money_ok or not money else "Enter (result only)",
                     _ask(ui, ok, "ch_enter", {"ch": r["id"]}), "primary", 12)
            if r["fmt"] == "bounty":
                p.button(x + w - 246, ry + 10, 68, 36, "Fund", _ask(ui, ok, "ch_fund", {"ch": r["id"], "amount": ch["fund"]}),
                         "ghost", 12)
    ui.pager(x, y + 6 * 62 - 2, w, "ch_open", pg, pages)


def _event_rows(d, ch):
    """The shared crew-event list (plan 5.3): crews2's activities (mine.v2.acts) and C2's crew rows (crew_events),
    with my going / checked-in state from me.challenges.going."""
    cr = _cr(d)
    rows, seen = [], set()
    for a in (cr or {}).get("acts") or []:
        t0 = a["t"] or bx_epoch(a["start"])
        rows.append({"id": a["id"], "title": a["title"] or a["fmt"], "fmt": a["fmt"], "start": a["start"], "t": t0,
                     "end_t": t0 + a["mins"] * 60 if t0 else 0, "state": a["state"], "going": a["going"],
                     "me": a["me"], "in": bool(a["checkin"]), "stake": 0})
        seen.add(a["id"])
    for e in (ch or {}).get("crew_events") or []:
        if e["id"] and e["id"] not in seen:
            t0 = bx_epoch(e["start"])
            rows.append({"id": e["id"], "title": e["title"] or (f"vs {e['vs']}" if e["vs"] else e["fmt"]), "fmt": e["fmt"],
                         "start": e["start"], "t": t0, "end_t": bx_epoch(e["ends"]) or t0 + 3600, "state": e["state"],
                         "going": 0, "me": "", "in": False, "stake": e["stake"]})
    for g in (ch or {}).get("going") or []:
        for r in rows:
            if r["id"] == g["id"]:
                r["me"] = r["me"] or "going"
                r["in"] = r["in"] or g["in"]
    rows.sort(key=lambda r: (r["state"] in ENDED, r["t"] or 0))
    return rows


def _event_list(ui, d, rows, x, y, w, key, per=6):
    """Rows of crew events with Going / Not going, and Check in from the start - 15 min to the end (ch_rsvp, no
    confirm box: it is free and can be undone)."""
    P, p = ui.pal, ui.paint
    now = ui.mode.clock()
    ok = ui._can_act(d)[0]
    pg, pages = _page(ui, key, len(rows), per)
    for i, r in enumerate(rows[pg * per:pg * per + per]):
        ry = y + i * 62
        live = bool(r["t"]) and r["t"] - 900 <= now <= (r["end_t"] or r["t"] + 3600)
        ui.card(x, ry, w, 56, accent=live and r["state"] not in ENDED)
        p.text(x + 18, ry + 9, r["title"], ui.TEXT, 14.5, P["fg"], bold=True, maxw=w - 480)
        bits = [r["fmt"], r["start"], r["state"]] + ([f"{r['going']} going"] if r["going"] else []) + \
            ([f"stake {eur(r['stake'], d.get('currency'))}"] if r.get("stake") else [])
        p.text(x + 18, ry + 33, " \u00b7 ".join(b for b in bits if b), ui.TEXT, 12.5, P["muted"], maxw=w - 480)
        if r["state"] in ENDED or not r["id"]:
            continue
        if live:
            if r["in"]:
                p.text(x + w - 20, ry + 28, "checked in", ui.TEXT, 13, P["money"], anchor="e")
            else:
                p.button(x + w - 170, ry + 10, 150, 36, "Check in", (lambda c=r["id"], t=r["title"]: _send(
                    ui, d, "ch_rsvp", {"ch": c, "going": True}, f"Check in: {t}")) if ok else None, "primary", 12)
        elif r["me"] == "going":                    # the state in words, the button undoes it
            p.text(x + w - 190, ry + 28, "you're going", ui.TEXT, 12.5, P["money"], anchor="e")
            p.button(x + w - 170, ry + 10, 150, 36, "Can't go", (lambda c=r["id"], t=r["title"]: _send(
                ui, d, "ch_rsvp", {"ch": c, "going": False}, f"Not going: {t}")) if ok else None, "ghost", 12)
        else:
            p.button(x + w - 170, ry + 10, 150, 36, "Going", (lambda c=r["id"], t=r["title"]: _send(
                ui, d, "ch_rsvp", {"ch": c, "going": True}, f"Going: {t}")) if ok else None, "ghost", 12)
    ui.pager(x, y + per * 62 - 2, w, key, pg, pages)


def _ch_crew(ui, d, ch, x, y, w):
    rows = _event_rows(d, ch)
    if not rows:
        return ui.notice(x, y, w, 150, "No crew events yet",
                         'Crew meets and races show here. Make one at chilleddvs.com/evo/me.', "check")
    _event_list(ui, d, rows, x, y, w, "ch_crew")


def _ch_mine(ui, d, ch, x, y, w):
    P, p = ui.pal, ui.paint
    ok = ui._can_act(d)[0]
    rows = [dict(r, src="invite") for r in ch["invites"]] + [dict(r, src="mine") for r in ch["mine"]]
    ids = {r["id"] for r in rows}
    rows += [{"id": g["id"], "title": "Event", "src": "going", "start": g["start"], "in": g["in"]}
             for g in ch["going"] if g["id"] not in ids]
    if not rows:
        return ui.notice(x, y, w, 150, "Nothing of yours yet", "Challenges you make, enter or are invited to show here, "
                         "with the events you said you are going to.", "check")
    pg, pages = _page(ui, "ch_mine", len(rows), 6)
    for i, r in enumerate(rows[pg * 6:pg * 6 + 6]):
        ry = y + i * 62
        ui.card(x, ry, w, 56, accent=r["src"] == "invite")
        p.text(x + 18, ry + 9, r.get("title") or "Challenge", ui.TEXT, 14.5, P["fg"], bold=True, maxw=w - 420)
        if r["src"] == "going":
            p.text(x + 18, ry + 33, f"event \u00b7 {r['start']} \u00b7 {'checked in' if r['in'] else 'going'}", ui.TEXT, 12.5,
                   P["muted"], maxw=w - 420)
            continue
        me = r.get("me") or {}
        bits = [r.get("route"), {"maker": "made by you", "entrant": "entered", "duel": "duel"}.get(r.get("role"), "")
                or ("from " + r["by"] if r["src"] == "invite" and r.get("by") else "")]
        if me.get("tries"):
            bits.append(f"{me['tries']} {'try' if me['tries'] == 1 else 'tries'}" + (f", best {ms_text(me['best_ms'])}" if me.get("best_ms") else ""))
        if me.get("place"):
            bits.append(f"P{me['place']}")
        if r.get("stake"):
            bits.append("stake " + eur(r["stake"], d.get("currency")))
        if r.get("ends"):
            bits.append(("answer by " if r["src"] == "invite" else "ends ") + r["ends"][5:])
        p.text(x + 18, ry + 33, " \u00b7 ".join(b for b in bits if b), ui.TEXT, 12.5, P["muted"], maxw=w - 420)
        can = ["accept", "decline"] if r["src"] == "invite" else [a for a in r.get("can") or [] if a in ("cancel", "leave", "checkin")]
        bx = x + w - 20
        for act in reversed(can[:3]):
            lab = {"accept": "Accept", "decline": "Decline", "cancel": "Cancel", "leave": "Leave", "checkin": "Check in"}[act]
            bx -= 110
            if act == "checkin":
                cb = (lambda c=r["id"], t=r.get("title") or "": _send(ui, d, "ch_rsvp", {"ch": c, "going": True},
                                                                       f"Check in: {t}")) if ok else None
            else:
                cb = _ask(ui, ok, "ch_" + act, {"ch": r["id"]})
            p.button(bx, ry + 10, 110, 36, lab, cb if r["id"] else None,
                     "bad" if act in ("cancel", "leave", "decline") else "primary", 12)
            bx -= 8
    ui.pager(x, y + 6 * 62 - 2, w, "ch_mine", pg, pages)


def _ch_history(ui, d, ch, x, y, w):
    P, p = ui.pal, ui.paint
    cur = d.get("currency") or "EUR"
    lw = 600
    ui.colhead(x, y, lw, "Results", f"last {min(14, len(ch['history']))} of {len(ch['history'])}")
    hy = y + 34
    if not ch["history"]:
        p.text(x, hy + 4, "No results yet.", ui.TEXT, 13, P["muted"])
    for h in ch["history"][:14]:
        p.text(x, hy, h["at"][5:], ui.TEXT, 12.5, P["muted"])
        p.text(x + 104, hy, h["title"] + (f" \u00b7 {h['laurel']}" if h["laurel"] else ""), ui.TEXT, 13, P["fg"], maxw=lw - 300)
        p.text(x + lw - 100, hy, h["state"], ui.TEXT, 12.5, P["muted"], anchor="ne", maxw=90)
        if h["money"]:
            p.text(x + lw, hy, ("+" if h["money"] > 0 else "") + eur(h["money"], cur), ui.HEAD, 12.5,
                   P["money"] if h["money"] > 0 else P["muted"], anchor="ne")
        hy += 30
    rx, rw = x + lw + 24, w - lw - 24
    ui.card(rx, y, rw, 170)
    p.text(rx + 18, y + 14, "RIVALS", ui.HEAD, 11, P["muted"])
    ry = y + 40
    if not ch["rivals"]:
        p.wrap(rx + 18, ry, "None yet: race a duel or beat someone's time.", ui.TEXT, 12.5, P["muted"], rw - 36, 2)
    for r in ch["rivals"]:
        p.text(rx + 18, ry, r["driver"], ui.TEXT, 13.5, P["fg"], bold=True, maxw=rw - 170)
        p.text(rx + rw - 18, ry, f"{r['w']} won \u00b7 {r['l']} lost", ui.TEXT, 12.5, P["muted"], anchor="ne")
        ry += 32
    iy = y + 182
    ui.card(rx, iy, rw, 150)
    p.text(rx + 18, iy + 14, "LAURELS AND INFLUENCE", ui.HEAD, 11, P["muted"])
    inf, n = ch["influence"], len(ch["laurels"])
    lines = [f"{n} laurel{'' if n == 1 else 's'}" + (f" \u00b7 last: {laurel_text(ch['laurels'][0])}" if n else "")] + \
        ([f"{inf['played']} drivers played your challenges (30 days)"] if inf["played"] else []) + \
        ([f"{inf['tried_mine']} tries on yours"] if inf["tried_mine"] else []) + \
        ([f"{eur(inf['funded_paid'], d.get('currency'))} put into funded pots"] if inf["funded_paid"] else [])
    for i, ln in enumerate(lines[:4]):
        p.text(rx + 18, iy + 40 + i * 26, ln, ui.TEXT, 13, P["fg"], maxw=rw - 36)


# ------------------------------------------------------------------------------------------------ Challenges > Make
def make_params(form, now, routes, crew=False):
    """The Make page's choices (C2 5.11) -> (ch_create params, "") or (None, why not). routes: [(key, name, best ms)].
    The time target is your best rounded up to 0.1 s (never faster: the career refuses that)."""
    f = _d(form)
    what = f.get("what") if f.get("what") in ("route", "time", "count", "duel") else "time"
    route = next((r for r in routes if r[0] == f.get("route")), routes[0] if routes else None)
    if route is None:
        return None, "a challenge needs one of your routes: the app knows only today's contracts, picks and favourites"
    key, name, best = route
    if what == "time" and not best:
        return None, f"your best on {name} is not in the app yet: drive it, or pick another route"
    when = next((x for x in WHEN if x[0] == f.get("when")), WHEN[0])
    if when[0] == "tonight":
        off = _bx_off(now)
        day0 = (now + off) - (now + off) % 86400 - off             # local midnight as epoch
        start, end = max(now, day0 + 20 * 3600), day0 + 23 * 3600
        if end - start < 1800:
            start, end = day0 + 86400 + 20 * 3600, day0 + 86400 + 23 * 3600
    else:
        start, end = now, now + when[2]
    p = {"fmt": what, "route": key, "start": int(start), "mins": int((end - start) // 60)}
    if what == "duel":
        to = _t(f.get("to"), 40)
        if not to:
            return None, "pick the driver to duel"
        p.update(to=to, kind="time", stake=_i(f.get("money"), 0, 10 ** 6))
        title = f"Duel on {name}"
    else:
        if what == "time":
            p["target"] = int(math.ceil(best / 100.0) * 100)
        if what == "count":
            p["count"] = _i(f.get("count"), 2, 5, 3)
        p.update(scope="crew" if f.get("who") == "crew" and crew else "public", prize=_i(f.get("money"), 0, 10 ** 6),
                 mode="best" if what == "time" and f.get("mode") == "best" else "first", winners=1,
                 attempts=f.get("attempts") if f.get("attempts") in (0, 1, 3) else 0)
        title = {"route": f"Finish {name}", "time": f"Under {ms_text(p.get('target'))} on {name}",
                 "count": f"{p.get('count', 3)} finishes on {name}"}[what]
    p["title"] = _t(title, 40)
    return p, ""


def _ch_make(ui, d, ch, x, y, w):
    P, p = ui.pal, ui.paint
    nav = ui.mode.nav
    form = nav.sel.setdefault("ch_make", {"what": "time", "when": "2h", "who": "all", "money": 0, "mode": "first",
                                          "attempts": 0, "count": 3})
    routes = ch["routes"]
    crew = bool(_cr(d) or _d(_d(d).get("crew")).get("mine"))
    lim = ch["limits"]

    def row(label, key, opts):
        nonlocal y
        p.text(x, y + 8, label.upper(), ui.HEAD, 11, P["muted"])
        _chips(ui, x + 120, y, w - 120, opts, form.get(key), lambda v: (form.__setitem__(key, v), ui.render()))
        y += 44
    row("What", "what", (("route", "Route"), ("time", "Time"), ("count", "Count"), ("duel", "Duel")))
    if routes:
        if form.get("route") not in [r[0] for r in routes]:
            form["route"] = routes[0][0]
        row("Route", "route", tuple((r[0], r[1] + (f" {ms_text(r[2])}" if r[2] else "")) for r in routes[:6]))
    else:
        p.text(x, y + 8, "ROUTE", ui.HEAD, 11, P["muted"])
        p.text(x + 120, y + 6, "No route in the app yet: make it on chilleddvs.com/evo/me (Challenges > Make).", ui.TEXT, 13,
               P["muted"], maxw=w - 120)
        y += 44
    if form["what"] == "count":
        row("Finishes", "count", tuple((n, str(n)) for n in range(2, 6)))
    row("When", "when", tuple((v[0], v[1]) for v in WHEN))
    if form["what"] == "duel":
        names = [r["driver"] for r in ch["rivals"]] + [b.get("other") for b in d.get("bets") or [] if isinstance(b, dict)]
        names = [n for i, n in enumerate(names) if isinstance(n, str) and n and n not in names[:i]][:5]
        if names:
            row("Who", "to", tuple((n, n) for n in names))
        else:
            p.text(x, y + 8, "WHO", ui.HEAD, 11, P["muted"])
            p.text(x + 120, y + 6, "No recent opponents yet: offer a duel on chilleddvs.com/evo/me.", ui.TEXT, 13, P["muted"])
            y += 44
        row("Stake", "money", tuple((v, eur(v) if v else "None") for v in STAKES))
    else:
        row("Who", "who", (("all", "Everyone"),) + ((("crew", "My crew"),) if crew else ()))
        row("Prize", "money", tuple((v, eur(v) if v else "None") for v in PRIZES))
        if form["what"] == "time":
            row("Winner", "mode", (("first", "First to beat it"), ("best", "Fastest wins")))
        row("Attempts", "attempts", ((0, "All"), (1, "1"), (3, "3")))
    prm, why = make_params(form, ui.mode.clock(), routes, crew)
    left = lim["make_left_week"] if form["what"] != "duel" else lim["duels_left_today"]
    if prm is None:
        foot = why[:1].upper() + why[1:] + "."
    elif left == 0:
        foot = "No more this week (duels: today): the career's limit."
    else:
        foot = "Ends " + bx_text(prm["start"] + prm["mins"] * 60) + ". Decided by the server log. Unclaimed money comes back to you." \
            + (f" You can make {left} more." if left > 0 else "")
    p.wrap(x, 604, foot, ui.TEXT, 12.5, P["muted"], w - 270, 2)
    money = (prm or {}).get("prize") or (prm or {}).get("stake") or 0
    ok = ui._can_act(d)[0] and prm is not None and left != 0
    p.button(x + w - 250, 640, 250, 44, "Make it" + (f" \u00b7 {eur(money, d.get('currency'))}" if money else ""),
             _ask(ui, ok, "ch_create", prm), "primary", 14)
    if not ui._can_act(d)[0]:
        ui.act_note(d, 640, w - 270)


# ------------------------------------------------------------------------------------------------ Crew v2
def draw_crew(ui, d):
    cr = _cr(d)
    ch = _ch(d)
    tabs = [("hub", "Hub", ""), ("members", "Members", len(cr["members"]) or ""), ("acts", "Activities", len(cr["acts"]) or ""),
            ("rep", "Rep", ""), ("find", "Find", "")]
    if cr["can"]:
        tabs.append(("tools", "Tools", len([a for a in cr["applying"] if a["state"] == "pending"]) or ""))
    tabs.append(("settings", "Settings", ""))
    # no right text: MenuUI.tabs labels it "Wallet" (6.1's crew page has none either); the Hub card names the crew
    tab = _tabs(ui, "crew", tabs, "hub", "", {"mine": "hub", "lead": "tools", "invites": "hub"})
    x, y, w = ui.CX, ui.CY + 56, ui.CW
    {"hub": _crew_hub, "members": _crew_members, "acts": _crew_acts, "rep": _crew_rep, "find": _crew_find,
     "tools": _crew_tools, "settings": _crew_settings}[tab](ui, d, cr, ch, x, y, w)
    if tab in ("hub", "members", "acts", "settings"):
        ui.act_note(d, ui.CY + 586)


def _crew_hub(ui, d, cr, ch, x, y, w):
    """At most 5 blocks: the crew, the notice, warnings, the next activity, my limits."""
    P, p = ui.pal, ui.paint
    ui.card(x, y, w, 92, accent=True)
    p.text(x + 20, y + 12, f"[{cr['tag']}] {cr['name'].upper()}", ui.COND, 26, P["fg"], maxw=w - 300)
    p.text(x + 20, y + 56, f"You: {rank_title(cr['rank'], cr['title'])} \u00b7 {len(cr['members'])} drivers", ui.TEXT, 13.5,
           P["muted"], maxw=w - 300)
    if cr["rep"]:
        p.text(x + w - 20, y + 14, f"{cr['rep']['rep']:,} Rep", ui.COND, 24, P["accent"], anchor="ne")
        p.text(x + w - 20, y + 56, TIERS.get(cr["rep"]["tier"], "no tier yet"), ui.TEXT, 13, P["muted"], anchor="ne")
    y += 104
    if cr["notice"]:
        ui.card(x, y, w, 70)
        p.text(x + 20, y + 10, "NOTICE", ui.HEAD, 11, P["muted"])
        p.wrap(x + 20, y + 28, cr["notice"], ui.TEXT, 13, P["fg"], w - 40, 2)
        y += 82
    for text in cr["warn"][:2]:
        ui.card(x, y, w, 44)
        p.icon(x + 22, y + 22, "warn", 13, P["warn"])
        p.text(x + 42, y + 22, text, ui.TEXT, 13, P["warn"], anchor="w", maxw=w - 64)
        y += 52
    rows = [r for r in _event_rows(d, ch) if r["state"] not in ENDED]
    if rows:
        p.text(x, y + 2, "NEXT ACTIVITY", ui.HEAD, 11, P["muted"])
        _event_list(ui, d, rows[:1], x, y + 22, w, "crew_hub_next", per=1)
        y += 90
    lim = cr["limits"]
    if y < 560:
        p.text(x, y + 4, f"This week: {lim['starts_left_week']} activity starts left \u00b7 {lim['upcoming_left']} more can be "
               f"planned \u00b7 {lim['texts_left']} notice edits left today", ui.TEXT, 12.5, P["muted"], maxw=w)


def _crew_members(ui, d, cr, ch, x, y, w):
    """8 a page; Up / Down (crew_role), Remove (crew_kick) and Make Founder (crew_lead) by my rights, each with its
    confirm box. The career checks every rule again."""
    P, p = ui.pal, ui.paint
    me = str(d.get("driver") or "").strip().lower()
    ok = ui._can_act(d)[0]
    rows = sorted(cr["members"], key=lambda m: (-m["rank"], m["since"], m["driver"].lower()))
    pg, pages = _page(ui, "crew_members", len(rows), 8)
    for i, m in enumerate(rows[pg * 8:pg * 8 + 8]):
        ry = y + i * 54
        ui.card(x, ry, w, 48)
        p.text(x + 18, ry + 24, m["driver"], ui.TEXT, 14, P["fg"], anchor="w", bold=True, maxw=250)
        p.text(x + 290, ry + 24, rank_title(m["rank"], m["title"])
               + (" \u00b7 away" if m["away"] else "") + (f" \u00b7 trial until {m['trial_until'][5:]}" if m["trial_until"] else ""),
               ui.TEXT, 12.5, P["muted"], anchor="w", maxw=w - 760)
        if m["driver"].strip().lower() == me or m["rank"] >= cr["rank"]:
            continue
        bx = x + w - 20
        if "kick" in cr["can"]:
            bx -= 96
            p.button(bx, ry + 6, 96, 36, "Remove", _ask(ui, ok, "crew_kick", {"to": m["driver"]}), "bad", 12)
            bx -= 8
        if "promote" in cr["can"]:
            if m["rank"] + 1 < min(cr["rank"], 5) and m["rank"] + 1 < len(ROLE_IDS):
                bx -= 96
                p.button(bx, ry + 6, 96, 36, "Promote", _ask(ui, ok, "crew_role", {"to": m["driver"],
                                                                                   "role": ROLE_IDS[m["rank"] + 1]}), "ghost", 12)
                bx -= 8
            if 0 < m["rank"] < len(ROLE_IDS):
                bx -= 90
                p.button(bx, ry + 6, 90, 36, "Demote", _ask(ui, ok, "crew_role", {"to": m["driver"],
                                                                                  "role": ROLE_IDS[m["rank"] - 1]}), "ghost", 12)
                bx -= 8
        if cr["rank"] == 5 and m["rank"] >= 1:
            bx -= 130
            p.button(bx, ry + 6, 130, 36, "Make Founder", _ask(ui, ok, "crew_lead", {"to": m["driver"]}), "ghost", 12)
    ui.pager(x, y + 8 * 54 + 2, w, "crew_members", pg, pages)


_EV_FORM = {"open": False, "fmt": "meet", "scope": "crew", "when": "1h", "mins": 60}


def _ev_starts(now=None):
    """The start choices of the in-game form: (id, label, epoch), each 60+ minutes ahead as the engine wants."""
    import time as _tm
    now = _tm.time() if now is None else now
    out = [("1h", "In 1 hour", now + 75 * 60), ("2h", "In 2 hours", now + 2 * 3600 + 15 * 60)]
    lt = _tm.localtime(now)
    t20 = _tm.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 20, 0, 0, 0, 0, -1))
    if t20 >= now + 75 * 60:
        out.append(("t20", "Today 20:00", t20))
    lt2 = _tm.localtime(now + 86400)
    out.append(("m20", "Tomorrow 20:00", _tm.mktime((lt2.tm_year, lt2.tm_mon, lt2.tm_mday, 20, 0, 0, 0, 0, -1))))
    return out


def _crew_act_form(ui, d, x, y, w):
    """Meet or drift session where the car is now: what, for whom, when, how long, then the usual confirm box."""
    P, p, F = ui.pal, ui.paint, _EV_FORM
    ok, why = ui._can_act(d)
    here = _here(ui)
    starts = _ev_starts()
    if F["when"] not in [s0[0] for s0 in starts]:
        F["when"] = starts[0][0]
    redraw = lambda: ui.mode.redraw(force=True)

    def pick(k):
        return lambda v: (F.__setitem__(k, v), redraw())
    ui.card(x, y, w, 300, accent=True)
    p.text(x + 20, y + 14, "START AN ACTIVITY HERE", ui.HEAD, 12, P["muted"])
    lab = x + 20
    for i, (k, name, opts) in enumerate((("fmt", "What", [("meet", "Meet"), ("drift", "Drift session")]),
                                         ("scope", "For", [("crew", "My crew"), ("open", "Everyone")]),
                                         ("when", "Starts", [(a, b) for a, b, _t0 in starts]),
                                         ("mins", "How long", [(30, "30 min"), (60, "60 min"), (90, "90 min")]))):
        ry = y + 44 + i * 44
        p.text(lab, ry + 8, name, ui.TEXT, 13.5, P["fg"])
        _chips(ui, x + 130, ry, w - 150, opts, F[k], pick(k))
    by = y + 44 + 4 * 44 + 8
    if here is None:
        p.text(lab, by + 10, "Drive in EVO first: the activity is placed where your car is.", ui.TEXT, 13, P["muted"])
    else:
        st = dict((a, t0) for a, _b, t0 in starts)[F["when"]]
        params = {"fmt": F["fmt"], "scope": F["scope"], "start": int(st), "mins": int(F["mins"]),
                  "x": int(round(here[0])), "z": int(round(here[1]))}
        p.text(lab, by + 10, "Placed where your car is now." + ("" if ok else " " + why[:1].upper() + why[1:]), ui.TEXT,
               13, P["muted"], maxw=w - 300)
        p.button(x + w - 170, by, 150, 38, "Start here", _ask(ui, ok, "ch_create", params), "primary", 13)
    p.button(x + w - 330, by, 150, 38, "Back", lambda: (F.__setitem__("open", False), redraw()), "ghost", 13)


def _crew_acts(ui, d, cr, ch, x, y, w):
    rows = _event_rows(d, ch)
    can = "events" in cr["can"]
    if can and (_EV_FORM["open"] or not rows):
        if _EV_FORM["open"]:
            return _crew_act_form(ui, d, x, y, w)
        return ui.notice(x, y, w, 150, "No activities yet", "Start a meet or drift session here, where your car is.",
                         "check", button=("Start one", lambda: (_EV_FORM.__setitem__("open", True),
                                                                ui.mode.redraw(force=True))))
    if not rows:
        return ui.notice(x, y, w, 150, "No activities yet", "Your crew's meets and races show here.", "check")
    if can:
        ui.paint.button(x, y, 170, 34, "Start one", lambda: (_EV_FORM.__setitem__("open", True),
                                                             ui.mode.redraw(force=True)), "ghost", 12)
        return _event_list(ui, d, rows, x, y + 48, w, "crew_acts", per=5)
    _event_list(ui, d, rows, x, y, w, "crew_acts")


def _crew_rep(ui, d, cr, ch, x, y, w):
    P, p = ui.pal, ui.paint
    rep = cr["rep"]
    if not rep:
        return ui.notice(x, y, w, 150, "Rep is not counted yet", 'Rep grows from events, showing up and challenges.', "lock")
    ui.card(x, y, w, 104, accent=True)
    p.text(x + 20, y + 14, "CREW REP", ui.HEAD, 11, P["muted"])
    p.text(x + 20, y + 34, f"{rep['rep']:,}", ui.COND, 44, P["fg"])
    p.text(x + 190, y + 52, TIERS.get(rep["tier"], "no tier yet"), ui.TEXT, 16, P["accent"], bold=True)
    if rep["next_tier"] and rep["to_next"]:
        p.text(x + w - 20, y + 52, f"{rep['to_next']:,} to {TIERS.get(rep['next_tier'], 'the next tier')}", ui.TEXT, 13.5,
               P["muted"], anchor="ne")
    y += 120
    top = max([1] + list(rep["parts"].values()))
    for i, (k, name) in enumerate(REP_PARTS):
        ry = y + i * 52
        p.text(x, ry, name, ui.TEXT, 13.5, P["fg"])
        p.text(x + w, ry, f"{rep['parts'][k]:,}", ui.HEAD, 13, P["muted"], anchor="ne")
        p.bar(x, ry + 24, w, 8, rep["parts"][k] / top)
    if cr["window_days"]:
        p.text(x, y + 6 * 52 + 2, f"Counted over the last {cr['window_days']} days.", ui.TEXT, 12.5, P["muted"])


def _crew_find(ui, d, cr, ch, x, y, w):
    P, p = ui.pal, ui.paint
    rows = [f for f in cr["finder"] if f["id"] != cr["id"]]
    if not rows:
        return ui.notice(x, y, w, 150, "No other crews listed", 'Open crews show here. One crew at a time.', "check")
    pg, pages = _page(ui, "crew_find", len(rows), 6)
    for i, f in enumerate(rows[pg * 6:pg * 6 + 6]):
        ry = y + i * 62
        ui.card(x, ry, w, 56)
        p.text(x + 18, ry + 9, f"[{f['tag']}] {f['name']}", ui.TEXT, 14.5, P["fg"], bold=True, maxw=w - 300)
        bits = [f"{f['size']}/{f['max']} drivers" if f["max"] else f"{f['size']} drivers", TIERS.get(f["tier"], "")]
        p.text(x + 18, ry + 33, " \u00b7 ".join(b for b in bits if b), ui.TEXT, 12.5, P["muted"], maxw=w - 300)
        if f["rep"]:
            p.text(x + w - 20, ry + 28, f"{f['rep']:,} Rep", ui.HEAD, 13, P["accent"], anchor="e")
    ui.pager(x, y + 6 * 62 - 2, w, "crew_find", pg, pages)


def _crew_tools(ui, d, cr, ch, x, y, w):
    P, p = ui.pal, ui.paint
    ok = ui._can_act(d)[0]
    pend = [a for a in cr["applying"] if a["state"] == "pending"]
    ui.colhead(x, y, w, "Applications", f"{len(pend)} waiting")
    y += 34
    if not pend:
        p.text(x, y + 4, "No applications waiting.", ui.TEXT, 13, P["muted"])
        y += 34
    review = "review" in cr["can"]
    for a in pend[:4]:
        ui.card(x, y, w, 56)
        p.text(x + 18, y + 9, a["name"], ui.TEXT, 14, P["fg"], bold=True, maxw=300)
        p.text(x + 18, y + 33, (a["note"] or "no note") + (f" \u00b7 {a['at'][5:]}" if a["at"] else ""), ui.TEXT, 12.5,
               P["muted"], maxw=w - 300)
        if review:
            p.button(x + w - 230, y + 10, 104, 36, "Accept", (lambda n=a["name"]: _send(
                ui, d, "crew_review", {"to": n, "ok": True}, f"Accept {n}")) if ok else None, "primary", 12)
            p.button(x + w - 116, y + 10, 96, 36, "Refuse", (lambda n=a["name"]: _send(
                ui, d, "crew_review", {"to": n, "ok": False}, f"Refuse {n}")) if ok else None, "bad", 12)
        y += 62
    y += 8
    ui.colhead(x, y, w, "Invited", f"{len(cr['invited'])}")
    y += 34
    p.wrap(x, y, ", ".join(f"{i['name']} (until {i['until'][5:]})" if i["until"] else i["name"] for i in cr["invited"][:6])
           or "Nobody invited right now.", ui.TEXT, 13, P["muted"], w, 2)
    y += 52
    p.wrap(x, y, "Write the notice, start activities and set goals on chilleddvs.com/evo/me (Crew > Tools). " + WEB_ONLY,
           ui.TEXT, 12.5, P["muted"], w, 3)


def _crew_settings(ui, d, cr, ch, x, y, w):
    """My crew settings (crew_pref, saved at once like a switch) and Leave (6.1's crew_leave box)."""
    P, p = ui.pal, ui.paint
    pref = cr["pref"]
    ok = ui._can_act(d)[0]

    def save(**chg):
        new = dict(pref, **chg)
        _send(ui, d, "crew_pref", {"named": new["named"], "invites": new["invites"], "scout": new["scout"],
                                   "block": list(new["block"])}, "Crew settings")
    for i, (lab, key) in enumerate((("Show my name on the crew's public page", "named"), ("Let crews find me as a driver", "scout"))):
        ry = y + i * 56
        ui.card(x, ry, w, 48)
        p.text(x + 18, ry + 24, lab, ui.TEXT, 14, P["fg"], anchor="w", maxw=w - 160)
        p.button(x + w - 120, ry + 6, 100, 36, "On" if pref[key] else "Off", (lambda k=key: save(**{k: not pref[k]})) if ok else None,
                 "primary" if pref[key] else "ghost", 12)
    y += 2 * 56 + 8
    p.text(x, y + 8, "CREW INVITES", ui.HEAD, 11, P["muted"])
    _chips(ui, x + 160, y, w - 160, (("all", "From any crew"), ("none", "From nobody")), pref["invites"],
           lambda v: save(invites=v), ok)
    y += 56
    me = str(d.get("driver") or "").strip().lower()
    nxt = next((m["driver"] for m in sorted(cr["members"], key=lambda m: (-m["rank"], m["since"]))
                if m["driver"].strip().lower() != me and m["rank"] >= 1), "")
    params = {"crew": cr["id"]}
    if cr["rank"] == 5 and nxt:
        params["successor"] = nxt
    p.button(x, y, 200, 40, "Leave the crew", _ask(ui, ok, "crew_leave", params), "bad", 13)
    if cr["rank"] == 5 and nxt:
        p.text(x + 220, y + 20, f"{nxt} takes over as Founder", ui.TEXT, 12.5, P["muted"], anchor="w")
    y += 60
    p.wrap(x, y, WEB_ONLY, ui.TEXT, 12.5, P["muted"], w, 2)


# ------------------------------------------------------------------------------------------------ You
def draw_you(ui, d):
    pg = _pg(d)
    pages = you_pages(d)
    tabs = [(t.partition(":")[2], lab, "") for t, lab, _art in pages]
    tab = _tabs(ui, "you", tabs, tabs[0][0])
    x, y, w = ui.CX, ui.CY + 56, ui.CW
    {"realism": _you_realism, "scenes": _you_scenes, "profile": _you_profile}[tab](ui, d, pg, x, y, w)


def _you_realism(ui, d, pg, x, y, w):
    """P2 5.7: the realism card, the Share and Rules state, the payback line. Information, never blame: no "missed",
    "penalty" or "lost", no half-empty bars; a part that does not count now shows the server's line for it."""
    P, p = ui.pal, ui.paint
    rl = pg["realism"]
    cur = d.get("currency") or "EUR"
    ui.card(x, y, w, 96, accent=True)
    p.text(x + 20, y + 14, "REALISM BONUS", ui.HEAD, 11, P["muted"])
    p.text(x + 20, y + 32, f"+{rl['now_pct']} % now", ui.COND, 34, P["money"] if rl["now_pct"] else P["fg"])
    if rl["max_pct"]:
        p.text(x + 250, y + 50, f"of up to +{rl['max_pct']} % on driving pay", ui.TEXT, 13.5, P["muted"])
    today = f"Today +{eur(rl['today']['money'], cur)} \u00b7 +{rl['today']['xp']:,} XP"
    p.text(x + w - 20, y + 20, today, ui.HEAD, 15, P["fg"], anchor="ne")
    if rl["today"]["complete"]:
        p.text(x + w - 20, y + 56, "complete for today", ui.TEXT, 13, P["money"], anchor="ne")
    y += 108
    for part in rl["parts"][:4]:
        on = part["pct"] > 0 and part["on"] is not False
        ui.card(x, y, w, 56, accent=on)
        p.icon(x + 22, y + 28, "check" if on else "plus", 13, P["money"] if on else P["muted"])
        p.text(x + 44, y + 9, part["label"], ui.TEXT, 14.5, P["fg"], bold=True, maxw=260)
        p.text(x + 320, y + 9, f"+{part['pct']} %", ui.HEAD, 14, P["money"] if on else P["muted"])
        p.text(x + 44, y + 33, part["text"] or part["how"], ui.TEXT, 12.5, P["muted"], maxw=w - 80)
        y += 62
    st = _d(d.get("settings"))
    rpm = _rp_mode(ui)
    share = st.get("share_drive") is not False
    rules = rl["rules"] and st.get("realism_rules") is not False and getattr(getattr(rpm, "core", None), "rules_on", True) is not False
    line = "Share my drive: " + ("on" if share else "off") + " \u00b7 Realism rules: " + ("on" if rules and share else "off") \
        + " (F7 > Settings)"
    p.text(x, y + 4, line, ui.TEXT, 13, P["fg"], maxw=w)
    y += 28
    if not (rules and share):
        p.wrap(x, y, 'Realism rules off: no cameras, fuel, jobs, police or realism bonus.', ui.TEXT, 12.5, P["muted"], w, 2)
        y += 40
    pb = rl["payback"]
    if rl["avg_day"] and (pb["street"] or pb["sports"]):
        bits = [f"{eur(pb[k], cur)} ({k.capitalize()})" for k in ("street", "sports", "super") if pb[k]]
        p.text(x, y, "A day pass pays back after about " + ", ".join(bits) + f" of driving pay \u00b7 your average day: "
               f"{eur(rl['avg_day'], cur)}", ui.TEXT, 12.5, P["muted"], maxw=w)
        y += 26
    for i, line in enumerate(REALISM_FOOT):
        p.text(x, y + 4 + i * 22, line, ui.TEXT, 12.5, P["muted"], maxw=w)


def _scene_need(s):
    """(0..1, "Pace Setter: 0/5 routes with a medal · ...") of the closest set of a scene's next level."""
    nx = s.get("next")
    if not nx or not nx["sets"]:
        return 1.0, "top level"

    def frac(st):
        return sum(min(1.0, m["have"] / max(1, m["need"])) for m in st) / max(1, len(st))
    best = max(nx["sets"], key=frac)
    return frac(best), f"{nx['name']}: " + " \u00b7 ".join(f"{m['have']:,}/{m['need']:,} {m['text']}" for m in best)


def _you_scenes(ui, d, pg, x, y, w):
    P, p = ui.pal, ui.paint
    sc = sorted(pg["scenes"].items(), key=lambda kv: (-kv[1]["level"], kv[0]))
    if not sc:
        return ui.notice(x, y, w, 150, "No scenes yet", 'Your levels grow from what you do. Just drive.', "check")
    for i, (sid, s) in enumerate(sc[:10]):
        ry = y + i * 54
        ui.card(x, ry, w, 48)
        p.text(x + 18, ry + 24, SCENE_NAMES.get(sid, sid), ui.TEXT, 14, P["fg"], anchor="w", bold=True, maxw=190)
        p.text(x + 220, ry + 24, s["name"] or "-", ui.TEXT, 13.5, P["accent"], anchor="w", maxw=220)
        f, text = _scene_need(s)
        p.bar(x + 460, ry + 20, 120, 8, f)
        p.text(x + 596, ry + 24, text, ui.TEXT, 12.5, P["muted"], anchor="w", maxw=w - 616)


def profile_lines(pg, cur="EUR"):
    """P2 11 (step B): the five profile lines, nothing that is 0 -> [(label, text)]."""
    dm = pg["dims"]
    idt, eco, soc, leg, sk = (dm.get(k) or {} for k in ("identity", "economic", "social", "legacy", "skill"))

    def n(v, hi=10 ** 9):
        return _i(v, 0, hi)
    who = [v for v in (_t(idt.get("title"), 30), _t(idt.get("plate"), 12),
                       ", ".join(SCENE_NAMES.get(s, s) for s in _strs(idt.get("showcase"), 3, SCENE_ID)),
                       _t(idt.get("sponsor"), 30)) if v]
    own = [v for v in ((eur(_i(eco.get("wallet"), -10 ** 9, 10 ** 9), cur) + " in the wallet") if _i(eco.get("wallet"), -10 ** 9, 10 ** 9) else "",
                       (f"{n(eco.get('cars'))} car" + ("s" if n(eco.get("cars")) != 1 else "")) if n(eco.get("cars")) else "",
                       (eur(n(eco.get("value")), cur) + " in cars") if n(eco.get("value")) else "") if v]
    crew = _d(soc.get("crew"))
    withw = [v for v in ((f"[{_t(crew.get('tag'), 5)}] " + RANKS[_i(crew.get('rank'), 0, 5, 1)]) if _t(crew.get("tag"), 5) else "",
                         (f"{n(soc.get('events_30'))} events in 30 days") if n(soc.get("events_30")) else "") if v]
    can = [f"{SCENE_NAMES.get(k, k)}: {_t(v, 24)}" for k, v in list(sk.items())[:5] if isinstance(k, str) and SCENE_ID.match(k)
           and _t(v, 24)]
    legend = _strs(leg.get("legend"), 3, None, 30)
    legacy = [v for v in ((f"{n(leg.get('records'))} records") if n(leg.get("records")) else "",
                          (f"{n(leg.get('golds'))} golds") if n(leg.get("golds")) else "",
                          ("Local Legend: " + ", ".join(legend)) if legend else "",
                          (f"{n(leg.get('hosted'))} events hosted") if n(leg.get("hosted")) else "") if v]
    return [(lab, " \u00b7 ".join(v)) for lab, v in (("WHO YOU ARE", who), ("WHAT YOU OWN (only you see this)", own),
                                                    ("WHO YOU DRIVE WITH", withw), ("WHAT YOU CAN DO", can),
                                                    ("WHAT YOU LEAVE", legacy)) if v]


def _you_profile(ui, d, pg, x, y, w):
    P, p = ui.pal, ui.paint
    nav = ui.mode.nav
    lines = profile_lines(pg, d.get("currency") or "EUR")
    for lab, text in lines:
        p.text(x, y, lab, ui.HEAD, 11, P["muted"])
        p.text(x, y + 18, text, ui.TEXT, 14, P["fg"], maxw=w)
        y += 50
    if not lines:
        p.text(x, y, "Your profile fills as you drive.", ui.TEXT, 14, P["muted"])
        y += 40
    for t in pg["try"][:3]:
        p.text(x, y, "Try: " + t["text"], ui.TEXT, 13, P["accent"], maxw=w)
        y += 26
    y = max(y + 10, 470)
    sel = nav.sel.setdefault("you_show", {"scenes": list(pg["show"]["scenes"]), "clean": pg["show"]["clean_public"]})
    p.text(x, y, "YOUR PUBLIC CARD (UP TO 3 SCENES)", ui.HEAD, 11, P["muted"])
    y += 22

    def flip(sid):
        if sid in sel["scenes"]:
            sel["scenes"].remove(sid)
        elif len(sel["scenes"]) < 3:
            sel["scenes"].append(sid)
        ui.render()
    opts = [(sid, SCENE_NAMES.get(sid, sid)) for sid, s in sorted(pg["scenes"].items(), key=lambda kv: -kv[1]["level"])
            if s["level"] > 0][:8]
    cx = x
    for sid, lab in opts:
        if cx + _chip_w(ui, lab) > x + w:
            break
        cx += p.chip(cx, y, lab, sid in sel["scenes"], lambda k=sid: flip(k)) + 8
    y += 46
    p.chip(x, y, "Show my clean driving", sel["clean"], lambda: (sel.__setitem__("clean", not sel["clean"]), ui.render()))
    changed = sorted(sel["scenes"]) != sorted(pg["show"]["scenes"]) or sel["clean"] != pg["show"]["clean_public"]
    p.button(x + w - 200, y - 6, 200, 40, "Save the card", _ask(ui, ui._can_act(d)[0] and changed, "prog_show", {
        "scenes": list(sel["scenes"]), "clean_public": bool(sel["clean"])}), "primary", 13)
