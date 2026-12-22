"""EVO free-roam routes: readable names and the car on the timing boards (2026-12-22).

EVO's log names neither the route nor the car. What we do know: which activity a driver was in and when (the board's
journal), where the game put his car at the start (the website's teleport rows, rp_tp), and which car his app saw
(car_use pieces). Three parts, each called from one small hook:

  names    learn() for evo_career.learn_route_names, only while career_config.json has "route_names": {"enabled": true}.
           One clean sample of a route's start is enough; samples that disagree give no name. The official name when it
           is the only one of its kind that starts there, the sources say so (OFFICIAL_ROUTES) and a known finish does
           not say otherwise; or when start and finish both fit. Else our own from
           the places in the world file: "Adenau to Nürburg, 6.2 km", "Around Adenau, 4.1 km", "Time Attack from
           Meuspath" (finish not known yet). Hand-made names always win (evo_career.route_names_map).
  marks    Trail for server.py: the position feed of the last minutes. When a new best time reaches the boards, five
           points of that lap (start, 1/4, 1/2, 3/4, finish) go along as rp_tp rows with "before" equal to "after".
           That gives the finish, and the length over the roads that were really driven. No finish mark: no length.
  cars     fill_cars() for freeroam_board, fill_timing() for evo_leaderboard: the car of a timed run, when one and the
           same car covers the whole run in the driver's car_use pieces and the dealer list knows it. Else it stays
           empty: never guessed, and never carried over from another lap.
No money and no XP anywhere in here. Stdlib only."""
import bisect
import collections
import datetime
import hashlib
import json
import math
import os

TABLE = "2026-12-22"             # bump when the naming rules change: the names are made again
SKEW_S = 10                      # website clock against the server log, either way
MARKS = (0.0, 0.25, 0.5, 0.75, 1.0)    # where in the lap the marks are
MARK_TOL_S = 1.0                 # the same stamp and lap time on both sides: only rounding is between them
MARK_LAP_S = (15, 1200)          # laps the trail can tell something about
LOOP_KIND = {"TIMEATTACK": "Time Attack", "RACE": "Race", "SPRINT": "Race"}
LEG_KMH = (15.0, 330.0)          # a quarter of a lap outside this over the road was not driven that way: no length
KM_MARKS = 3                     # laps measured per route (the newest)

# Spanish for the app (evo_i18n.add) and the pages (i18n/web/out_routes.json, a test keeps the two equal)
ES = {
    "{0} to {1}, {2} km": "De {0} a {1}, {2} km",
    "{0} to {1}, {2} km (Race)": "De {0} a {1}, {2} km (carrera)",
    "{0} to {1}, {2} km (Time Attack)": "De {0} a {1}, {2} km (contrarreloj)",
    "{0} to {1}, {2} km ({3})": "De {0} a {1}, {2} km ({3})",
    "Around {0}, {1} km": "Alrededor de {0}, {1} km",
    "Around {0}, {1} km (Race)": "Alrededor de {0}, {1} km (carrera)",
    "Around {0}, {1} km (Time Attack)": "Alrededor de {0}, {1} km (contrarreloj)",
    "Around {0}": "Alrededor de {0}",
    "Time Attack from {0} to {1}": "Contrarreloj de {0} a {1}",
    "Race from {0} to {1}": "Carrera de {0} a {1}",
    "Time Attack from {0}": "Contrarreloj desde {0}",
    "Race from {0}": "Carrera desde {0}",
    "Checkpoint from {0} to {1}": "Puntos de control de {0} a {1}",
    "Drift from {0} to {1}": "Drift de {0} a {1}",
    "Checkpoint from {0}": "Puntos de control desde {0}",
    "Drift from {0}": "Drift desde {0}",
}


def register_es():
    """The app calls this once: our Spanish into evo_i18n (its add() is newer than some copies of it)."""
    try:
        import evo_i18n
        add = getattr(evo_i18n, "add", None)
        return bool(add and add(ES))
    except Exception:                   # noqa: BLE001 - the app works in English without it
        return False


def _num(v):
    return None if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) else float(v)


def is_mark(row):
    """An rp_tp row that is a mark on a lap, not a jump: before == after."""
    return row[0] == row[3] and row[1] == row[4] and row[2] == row[5]


# ------------------------------------------------------------------------------------------------ names (engine)
def names_on(c):
    b = c.get("route_names") if isinstance(c, dict) else None
    return isinstance(b, dict) and b.get("enabled") is True


class _Times:
    """Rows sorted by one of their times, to look at a few minutes of a long career."""

    def __init__(self, rows, key):
        self.rows = sorted(rows, key=lambda r: (r[key], r))
        self.keys = [r[key] for r in self.rows]

    def span(self, lo, hi):
        return self.rows[bisect.bisect_left(self.keys, lo):bisect.bisect_right(self.keys, hi)]


NONE = _Times((), 0)
ACT_MAX_S = 4 * 3600             # an activity longer than this is somebody who went away


def _in_other(acts, aid, t):
    """Is t inside an activity of another route (and not inside one of this route)?"""
    hit = {a for _s, e, a, _k in acts.span(t - ACT_MAX_S, t) if t <= e}
    return bool(hit) and aid not in hit


def samples(E, entries):
    """{aid: {"kind", "starts": [(t, x, z, sid)], "line": [the same], "ends": [the same], "laps": [(t, secs, [[x, z] x 5])]}} from the ledger.
    starts = where the game put the car; line = where the feed had it when the clock began (used only without starts:
    a few seconds between two clocks move it down the road). A sample that could belong to another route is left out."""
    tps, acts, runs, kinds = {}, {}, [], {}
    for e in entries:
        if not isinstance(e, dict) or e.get("type") not in ("rp_tp", "activity", "run") or not E["_entry_ok"](e):
            continue
        if e["type"] == "rp_tp":
            for r in e["tps"]:
                row = E["_tp_row"](r)
                if row:
                    tps.setdefault(e["sid"], set()).add(row)
            continue
        aid, kind = str(e.get("aid") or ""), str(e.get("kind") or "")
        if not aid or kind in E["RP_NOT_EVENTS"]:
            continue
        kinds.setdefault(aid, collections.Counter())[kind] += 1
        t = E["_epoch"](e["ts"])
        if e["type"] == "run":
            runs.append((e["sid"], aid, t, e["ms"] / 1000.0, kind))
        else:
            b = E["_epoch"](e["end"])
            if t and b >= t:
                acts.setdefault(e["sid"], set()).add((t, b, aid, kind))
    out = {a: {"kind": sorted(k.items(), key=lambda kv: (-kv[1], kv[0]))[0][0], "starts": set(), "line": set(), "ends": set(),
               "laps": set()}
           for a, k in kinds.items()}
    jumps = {s: _Times((r for r in v if not is_mark(r)), 3) for s, v in tps.items()}
    marks = {s: _Times(((r[0], r[1], r[2]) for r in v if is_mark(r)), 0) for s, v in tps.items()}
    acts = {s: _Times(v, 0) for s, v in acts.items()}
    for sid, aid, tf, secs, _k in runs:
        t0 = tf - secs
        got = [marks.get(sid, NONE).span(t0 + f * secs - MARK_TOL_S, t0 + f * secs + MARK_TOL_S) for f in MARKS]
        if all(got):
            pts = tuple(tuple(min(g, key=lambda m: abs(m[0] - (t0 + f * secs)))[1:]) for g, f in zip(got, MARKS))
            out[aid]["laps"].add((tf, secs, pts))
            out[aid]["line"].add((t0,) + pts[0] + (sid,))
            out[aid]["ends"].add((tf,) + pts[-1] + (sid,))
        before = jumps.get(sid, NONE).span(t0 - E["TP_RUN_BEFORE_S"], t0 + SKEW_S)
        if before and not _in_other(acts.get(sid, NONE), aid, before[-1][3]):
            out[aid]["starts"].add((before[-1][3],) + before[-1][4:] + (sid,))
    for sid, lst in acts.items():
        for a, b, aid, kind in lst.rows:
            if kind != "TIMEATTACK":            # a race begins in its lobby: only a finished run tells its start
                continue
            if any(o != aid and a - 2 * SKEW_S <= y and x <= a + SKEW_S for x, y, o, _k in lst.span(a - ACT_MAX_S, a + SKEW_S)):
                continue                        # another route just before: its restart may look like our start
            first = jumps.get(sid, NONE).span(a - SKEW_S, min(b, a + 30) + SKEW_S)[:1]
            if first:
                out[aid]["starts"].add((first[0][3],) + first[0][4:] + (sid,))
    return {a: dict(v, starts=sorted(v["starts"]), line=sorted(v["line"]), ends=sorted(v["ends"]), laps=sorted(v["laps"]))
            for a, v in out.items() if v["starts"] or v["line"]}


def agree(E, pts, radius):
    """([x, z], n) of one place: every sample within `radius` of the middle one, or, with more of them, more than half
    in one group of two or more. (None, 0) while they disagree. One driver counts for a few samples at most."""
    pts = E["_tp_pick"]({(p[3], p[0]): (p[1], p[2]) for p in pts})
    cl = E["_tp_cluster"](pts, radius) if pts else None
    if cl is None or (cl[2] < len(pts) and (cl[2] < E["TP_MIN"] or cl[2] * 2 <= len(pts))):
        return None, 0
    return [int(round(cl[0])), int(round(cl[1]))], cl[2]


def official(E, kind, start, finish, places):
    """The official name when exactly one fits, else ""."""
    rows = [r for r in E["OFFICIAL_ROUTES"] if r[0] == E["TP_FAMILY"].get(kind)]
    inside = E["_tp_in"]
    f_in = inside(places, finish, E["TP_FIN_NEAR_M"], E["TP_RATIO"]) if finish else ""
    if f_in:
        s_in = inside(places, start, E["TP_NEAR_M"], E["TP_RATIO"])
        hits = [r[1] for r in rows if s_in and r[2] == s_in and r[3] == f_in]
        if len(hits) == 1:
            return hits[0]
    s_in = inside(places, start, E["TP_START_ONLY_M"], E["TP_START_ONLY_RATIO"])
    hits = [r for r in rows if s_in and r[2] == s_in]
    if len(hits) != 1 or not hits[0][4] or (finish and hits[0][3] and hits[0][3] != f_in):
        return ""       # none, more than one, no source says it starts there (r[4]), or it ends somewhere else
    return hits[0][1]


def road_km(world, laps):
    """The length over the roads through the marks of the newest laps (the middle one), or None when a lap does not
    fit the roads or the laps do not agree."""
    route_km = getattr(world, "route_km", None)
    got = []
    for _t, secs, pts in laps[-KM_MARKS:] if route_km else ():
        km = 0.0
        for a, b in zip(pts, pts[1:]):
            leg = route_km(a, b)
            if leg is None or not LEG_KMH[0] <= leg / (secs / 4.0) * 3600 <= LEG_KMH[1]:
                km = None
                break
            km += leg
        if km:
            got.append(km)
    got.sort()
    if not got or got[-1] > got[0] * 1.08 + 0.1:
        return None
    return round(got[len(got) // 2], 1)


def own_name(E, kind, start, finish, km, places):
    label = LOOP_KIND.get(kind) or E["KIND_NAMES"].get(kind) or str(kind or "Route").title()
    near = E["_tp_near"]
    a = (near(places, start) or [(0, "")])[0][1]
    b = (near(places, finish) or [(0, "")])[0][1] if finish else ""
    if not a:
        return ""
    if not b:
        return f"{label} from {a}"
    if km:
        return f"Around {a}, {km:.1f} km" if a == b else f"{a} to {b}, {km:.1f} km"
    return f"Around {a}" if a == b else f"{label} from {a} to {b}"


def unique(own, kinds, used, old):
    """Every route its own name: the kind behind it when that tells them apart, else (2), (3) ... A route keeps the
    name it had while its base is the same."""
    out, by = {}, {}
    for aid, name in own.items():
        if name:
            by.setdefault(name, []).append(aid)
    used = set(used)
    for name in sorted(by):
        aids = sorted(by[name], key=lambda a: (0 if old.get(a) == name else 1 if str(old.get(a, "")).startswith(name) else 2,
                                               str(old.get(a, "")), a))
        labels = [LOOP_KIND.get(kinds[a], "") for a in aids]
        for aid, label in zip(aids, labels):
            n = name
            if len(aids) > 1 and label and len(set(labels)) == len(labels) and not name.startswith(label):
                n = f"{name} ({label})"
            base, i = n, 1
            while n in used:
                i += 1
                n = f"{base} ({i})"
            out[aid] = n
            used.add(n)
    return out


def _clean_old(E, old):
    return E["_clean_names"](old.get("names")) if isinstance(old, dict) else {}


def learn(E, entries, c, taken=(), hand=()):
    """evo_career.learn_route_names while route_names is on (E = the engine's own names). Same file, same answer
    {aid: name}; the file also keeps where each route starts and ends, its length and how sure we are."""
    path = E["_auto_names_path"]()
    old = E["_load"](path, None)
    hand, taken = {str(a) for a in hand}, {str(n) for n in taken}
    routes, laps = {}, {}
    for aid, s in sorted(samples(E, entries).items()):
        st, sn = agree(E, s["starts"] or s["line"], E["TP_START_R"])
        if st is None:
            continue
        fin, fn = agree(E, s["ends"], E["TP_FIN_R"])
        routes[aid] = {"kind": s["kind"], "start": st, "start_n": sn, "finish": fin, "finish_n": fn}
        laps[aid] = [x for x in s["laps"] if fin and math.dist(x[2][-1], fin) <= E["TP_FIN_R"]
                     and math.dist(x[2][0], st) <= E["TP_START_R"]][-KM_MARKS:]
    if not routes and not isinstance(old, dict):
        return {}
    sig = hashlib.sha256(json.dumps([TABLE, routes, laps, sorted(hand), sorted(taken)], sort_keys=True, ensure_ascii=False)
                         .encode("utf-8")).hexdigest()[:16]
    if isinstance(old, dict) and old.get("sig") == sig:
        return _clean_old(E, old)
    places = E["_tp_places"](c) if routes else []
    if places is None:                  # no world file here (yet): keep what was learned before
        return _clean_old(E, old)
    was = old.get("routes") if isinstance(old, dict) and isinstance(old.get("routes"), dict) else {}
    world, first, own = None, {}, {}
    for aid, r in routes.items():
        r["km"], r["laps"] = None, hashlib.sha256(repr(laps[aid]).encode()).hexdigest()[:12] if laps[aid] else ""
        prev = was.get(aid) if isinstance(was.get(aid), dict) else {}
        if r["laps"] and prev.get("laps") == r["laps"]:
            r["km"] = _num(prev.get("km"))
        elif r["laps"]:
            world = world or E["rp_world"](c)          # the road graph: only when there is a new lap to measure
            r["km"] = road_km(world, laps[aid])
        if aid in hand:
            continue
        name = official(E, r["kind"], r["start"], r["finish"], places)
        if name and name not in taken:
            first.setdefault(name, []).append(aid)
        own[aid] = own_name(E, r["kind"], r["start"], r["finish"], r["km"], places)
    names = {aids[0]: n for n, aids in first.items() if len(aids) == 1}     # one official name never goes to two routes
    sure = set(names)
    names.update(unique({a: n for a, n in own.items() if a not in names}, {a: r["kind"] for a, r in routes.items()},
                        taken | set(names.values()), _clean_old(E, old)))
    near = E["_tp_near"]
    doc = {"_about": "EVO free-roam route names learned from where the runs start and end (evo_routes.py). No player "
                     "data. Hand-made names (board config.json activity_names, route_names.json) always win.",
           "updated": E["now_ts"](), "sig": sig, "names": names,
           "routes": {aid: dict(r, name=names.get(aid, ""), how="official" if aid in sure else "own",
                                start_near=(near(places, r["start"]) or [(0, "")])[0][1],
                                finish_near=(near(places, r["finish"]) or [(0, "")])[0][1] if r["finish"] else "")
                      for aid, r in routes.items()}}
    try:
        E["_save_if_changed"](path, doc)
    except OSError:
        E["_TP_INPUTS"]["retry"] = True
    return names


# ------------------------------------------------------------------------------------------------ marks (website)
class Trail:
    """The last minutes of every driver's position feed, in memory only. The caller holds its own lock."""
    KEEP_S, STEP_S, MAX = 1500, 3.0, 500        # 25 minutes: the lap, plus the minutes until its time is on the board
    GAP_S, JUMP_MS = 16.0, 150.0                # no point between two posts further apart, or across a teleport
    PER_ROUTE = 8                               # laps marked per route and process: enough to know it

    def __init__(self):
        self.by, self.names, self.done, self.count = {}, {}, {}, {}

    def note(self, pk, name, t, x, z):
        self.names[pk] = name
        q = self.by.setdefault(pk, collections.deque(maxlen=self.MAX))
        if len(q) >= 2 and t - q[-2][0] < self.STEP_S and not self._jump(q[-2], q[-1]) and not self._jump(q[-1], (t, x, z)):
            q.pop()
        q.append((t, x, z))
        while q and t - q[0][0] > self.KEEP_S:
            q.popleft()

    def _jump(self, a, b):
        return math.hypot(b[1] - a[1], b[2] - a[2]) > self.JUMP_MS * max(0.0, b[0] - a[0]) + 50

    def at(self, q, t):
        """The place at time t between two posts, or None."""
        for a, b in zip(q, q[1:]):
            if a[0] <= t <= b[0]:
                if b[0] - a[0] > self.GAP_S or self._jump(a, b):
                    return None
                u = (t - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
                return a[1] + u * (b[1] - a[1]), a[2] + u * (b[2] - a[2])
        return None

    def take(self, boards, epoch, now):
        """[(pk, rows)]: marks for the new best times in `boards` ([{id, rows: [{driver, at, ms}]}]). epoch(ts) turns a
        board stamp into Unix time. A name two drivers use, a hole in the feed or a jump inside the lap: no marks."""
        for pk in [pk for pk, q in self.by.items() if not q or now - q[-1][0] > self.KEEP_S]:
            del self.by[pk]
            self.names.pop(pk, None)
        for k in [k for k, t in self.done.items() if now - t > 2 * self.KEEP_S]:
            del self.done[k]
        who, out = {}, []
        for pk, n in self.names.items():
            if n:
                who.setdefault(" ".join(str(n).split()).casefold(), []).append(pk)
        for b in boards if isinstance(boards, list) else []:
            aid = str(b.get("id") or "") if isinstance(b, dict) else ""
            for r in (b.get("rows") if aid and isinstance(b.get("rows"), list) else []):
                pks = who.get(" ".join(str(r.get("driver") or "").split()).casefold(), ()) if isinstance(r, dict) else ()
                ms = _num(r.get("ms")) if len(pks) == 1 else None
                if ms is None or not MARK_LAP_S[0] <= ms / 1000.0 <= MARK_LAP_S[1] or self.count.get(aid, 0) >= self.PER_ROUTE:
                    continue
                key, tf = (aid, pks[0], str(r.get("at")), ms), epoch(str(r.get("at") or ""))
                if key in self.done or not tf or not 0 <= now - tf <= self.KEEP_S:
                    continue
                q, t0 = list(self.by[pks[0]]), tf - ms / 1000.0
                if q[-1][0] < tf:
                    continue                    # his next post is still to come
                self.done[key] = now
                lap = [p for p in q if t0 + SKEW_S < p[0] < tf]
                pts = [self.at(q, t0 + f * ms / 1000.0) for f in MARKS]
                if None in pts or any(self._jump(a, b2) for a, b2 in zip(lap, lap[1:])):
                    continue
                self.count[aid] = self.count.get(aid, 0) + 1
                rows = []
                for f, (x, z) in zip(MARKS, pts):
                    t = round(t0 + f * ms / 1000.0, 1)
                    rows.append([t, round(x, 1), round(z, 1), t, round(x, 1), round(z, 1)])
                out.append((pks[0], rows))
        return out


def stamp_epoch(ts, offset_s=None):
    """"YYYY-MM-DD HH:MM:SS" of the home PC -> Unix time (0.0 when it is none). offset_s(utc) = seconds that clock is
    ahead of UTC (the website box runs on UTC); None: this PC's own clock."""
    try:
        d = datetime.datetime.strptime(str(ts)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")
        if offset_s is None:
            return d.timestamp()
        u = d.replace(tzinfo=datetime.timezone.utc).timestamp()
        return u - offset_s(u - 3600)
    except (ValueError, OverflowError, OSError):
        return 0.0


# ------------------------------------------------------------------------------------------------ cars (boards)
CAR_WAIT_S = 3 * 3600            # a piece comes at most ~10 minutes after the run; an offline website can take longer
CAR_KEEP_S = 4 * 3600
LEDGER_TAIL = 8 << 20          # bytes: far more than the last hours


def _name_key(name):
    return "".join(ch for ch in str(name or "").casefold() if ch.isalnum())


def car_of_run(pieces, t0, tf):
    """The one car a driver's pieces [(from, to, name)] show over the whole run t0..tf, or ""."""
    rows = sorted(p for p in pieces if p[1] > t0 and p[0] < tf)
    if not rows or len({_name_key(p[2]) for p in rows}) != 1 or rows[0][0] > t0 + SKEW_S:
        return ""
    end = rows[0][1]
    for f, to, _n in rows[1:]:
        if f - end > 30:                # nobody saw the car in between
            return ""
        end = max(end, to)
    return rows[-1][2] if end >= tf - SKEW_S else ""


def _new_lines(path, off):
    """(the whole lines after byte `off` as JSON objects, the new offset). A shorter file starts over."""
    try:
        size = os.path.getsize(path)
        off = off if 0 <= off <= size else 0
        if size == off:
            return [], off
        with open(path, "rb") as f:
            f.seek(off)
            buf = f.read(size - off)
    except OSError:
        return [], off
    cut = buf.rfind(b"\n") + 1
    out = []
    for raw in buf[:cut].split(b"\n"):
        if b'"car_use"' not in raw:
            continue
        try:
            e = json.loads(raw.decode("utf-8"))
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("type") == "car_use":
            out.append(e)
    return out, off + cut


def _add_pieces(by, entries):
    for e in entries:
        lst = by.setdefault(str(e.get("sid") or ""), [])
        for p in e.get("pieces") if isinstance(e.get("pieces"), list) else []:
            f, to = (_num(p.get("from")), _num(p.get("to"))) if isinstance(p, dict) else (None, None)
            name = p.get("car") if isinstance(p, dict) else None
            if f is None or to is None or not f < to or not isinstance(name, str) or not name:
                continue
            if lst and lst[-1][2] == name and 0 <= f - lst[-1][1] <= 1:
                lst[-1][1] = to         # one piece ends where the next begins
            elif [f, to, name] not in lst[-20:]:
                lst.append([f, to, name])


def _known_car(career):
    """app car name -> the dealer list's name for it, "" when the list does not know it (a changed app can send any
    text; the career writes unknown names in cars_unknown.json for the admin)."""
    c, seen = career.config(), {}

    def look(name):
        if name not in seen:
            hit = career.resolve_car(c, name)
            seen[name] = str(hit["name"])[:48] if hit else ""
        return seen[name]
    return look


def fill_cars(state, events, career, now):
    """freeroam_board: put the car on best runs and launches that have none. state["car_link"] keeps how far the ledger
    was read, the runs still waiting and the pieces of the last hours (home only, like the board's driver_ids). The
    first time the whole ledger is read once for the times already on the board. -> rows that got their car."""
    link = state.get("car_link")
    first = not isinstance(link, dict)
    if first:
        link = state["car_link"] = {"off": 0, "wait": [], "pieces": {}}
    by, wait = link["pieces"], link["wait"]
    new, link["off"] = _new_lines(career.LEDGER, link["off"])
    _add_pieces(by, new)
    if first:                           # who drove the times that are already there: the career's journal knows
        for e in career.read_jsonl(career.JOURNAL):
            if e.get("type") == "run":
                wait.append(["boards", f'{e.get("kind")}:{e.get("aid")}', e.get("driver"), e.get("ts"), e.get("ms"), e.get("sid")])
    for e in events:
        if e.get("sid") and e.get("type", "run") in ("run", "launch"):
            wait.append(["launch" if e.get("type") == "launch" else "boards", f'{e["kind"]}:{e["aid"]}', e["driver"], e["ts"],
                         e["ms"], e["sid"]])
    look, left, n = None, [], 0
    for w in wait:
        board, key, driver, ts, ms, sid = w
        row = ((state.get(board) or {}).get(key) or {}).get("best", {}).get(driver)
        if not row or row.get("car") or row.get("ms") != ms or row.get("ts") != ts:
            continue                    # beaten since, or it has its car
        tf = stamp_epoch(ts)
        name = car_of_run(by.get(str(sid), ()), tf - ms / 1000.0, tf)
        if name:
            look = look or _known_car(career)
            name = look(name)
            if name:
                row["car"] = name
                n += 1
        elif now - tf < CAR_WAIT_S:
            left.append(w)
    link["wait"] = left
    for sid in list(by):
        by[sid] = [p for p in by[sid] if now - p[1] < CAR_KEEP_S]
        if not by[sid]:
            del by[sid]
    return n


def fill_timing(state, folder, career, keep=None, now=None):
    """evo_leaderboard, for the server whose folder has the career: the car of best laps that have none. The lap's own
    log line (processed_laps "ts|car id|time") says when, freeroam_state.json who drove that car id. The first look
    takes every lap and the whole ledger, later ones only the laps of the last hours and the ledger's end. keep: the
    dict that remembers the first look (default: state). -> rows filled."""
    keep = state if keep is None else keep
    now = datetime.datetime.now().timestamp() if now is None else now
    first, cars, todo = not keep.get("car_link"), state.get("log_cars") or {}, []
    best = {d: v for d, v in (state.get("best") or {}).items() if isinstance(v, dict) and not v.get("car") and v.get("ms")}
    for sig in state.get("processed_laps") or [] if best else ():
        ts, cid, t = (str(sig).split("|") + ["", ""])[:3]
        row = best.get(cars.get(cid))
        try:
            m, s = t.split(":")
            ms = int(m) * 60000 + int(round(float(s) * 1000))
        except ValueError:
            continue
        tf = stamp_epoch(ts) if row and row["ms"] == ms else 0
        if tf and (first or now - tf < CAR_WAIT_S):
            todo.append((row, cid, tf, ms))
    if not todo:
        return 0
    try:
        with open(os.path.join(folder, "freeroam_state.json"), encoding="utf-8") as f:
            sids = json.load(f).get("driver_ids") or {}
        size = os.path.getsize(career.LEDGER)
    except (OSError, ValueError, AttributeError):
        return 0
    by, n, look = {}, 0, _known_car(career)
    _add_pieces(by, _new_lines(career.LEDGER, 0 if first else max(0, size - LEDGER_TAIL))[0])
    for row, cid, tf, ms in todo:
        name = car_of_run(by.get(str(sids.get(cid) or ""), ()), tf - ms / 1000.0, tf)
        name = look(name) if name else ""
        if name:
            row["car"] = name
            n += 1
    keep["car_link"] = 1
    return n


# ------------------------------------------------------------------------------------------------ the admin's list
def registry(state, events, skip=()):
    """freeroam_state "activities" {aid: {kind, first, last, starts, finishes, best_ms}}: every route seen in the log,
    for /evo/admin/routes. No drivers in it. Begins with the routes already on the boards."""
    reg = state.get("activities")
    if not isinstance(reg, dict):
        reg = state["activities"] = {}
        for b in list((state.get("boards") or {}).values()) + list((state.get("launch") or {}).values()):
            ts = sorted(str(v.get("ts") or "") for v in b.get("best", {}).values())
            a = reg.setdefault(str(b["aid"]), {"kind": b["kind"], "first": ts[0] if ts else "", "last": "", "starts": 0, "finishes": 0})
            a["last"] = max(a["last"], ts[-1] if ts else "")
            if b.get("runs"):
                a["finishes"] = b["runs"]
                a["starts"] = max(a["starts"], b["runs"])
                a["best_ms"] = min((v["ms"] for v in b["best"].values()), default=None)
        events = ()                     # these are on the boards already
    for e in events:
        aid, kind, ts = str(e.get("aid") or ""), str(e.get("kind") or ""), str(e.get("ts") or "")[:19]
        if not aid or kind in skip:
            continue
        a = reg.setdefault(aid, {"kind": kind, "first": ts, "last": ts, "starts": 0, "finishes": 0})
        a["last"] = max(str(a.get("last") or ""), ts)
        if e.get("type") == "activity":
            a["starts"] = int(a.get("starts") or 0) + 1
        elif e.get("type", "run") == "run":
            a["finishes"] = int(a.get("finishes") or 0) + 1
            a["best_ms"] = min(e["ms"], a.get("best_ms") or e["ms"])
    return reg
