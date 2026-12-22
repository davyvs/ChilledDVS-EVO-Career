"""ChilledDVS EVO speed rules on the road (2026-12-21): the cruise switch and the road signs.

Shared by the career engine, the website and the app (like evo_rp). Pure and stdlib only; Tk only through the canvas
the app hands to draw_signs().

CRUISE  The driver switches it on in the app. While it is on: no jobs, no pay, no progress, and no camera fines.
  After it: `cooldown_s` without jobs. Never while wanted. career_config.json, own key, off until switched on:
    "speed_rules": {"cruise": {"enabled": false, "from": "YYYY-MM-DD", "cooldown_s": 60, "max_minutes": 30, "per_day": 80}}
  Ledger row rp_cruise {sid, on, secs, wait}: secs and wait are decided when it is applied and stored, so a later
  config change never moves an old cruise. A window ends by itself after `secs` (the app died): the app renews it.
  A window decides what the server log's own events count for (Windows.strip): a route, drag win or licence course
  inside it is left out for that driver, a race STARTED inside it is folded without that driver (so nobody can switch
  it on in a race that is being lost). A ledger without rp_cruise rows folds exactly as before.
  What only the app can know (a camera passed while cruising, map squares) is left out by the app.

SIGNS  RoadAhead: the next speed limit and village sign along the GPS route, or along the road itself while it is clear
  where it goes on. draw_signs(): current limit, next limit, village, on top of the minimap; red when too fast.
"""
import bisect
import datetime
import math

DEFAULTS = {"enabled": False, "from": "", "cooldown_s": 60, "max_minutes": 30, "per_day": 80}
BOUNDS = {"cooldown_s": (0, 600), "max_minutes": (10, 240), "per_day": (2, 500)}
JOB_SLACK_S = 30.0           # the app counts the minute without jobs from the click, the career from the queued switch
RENEW_S = 300.0              # the app renews a running cruise this long before its end


def _num(v, d=0.0):
    if isinstance(v, bool):
        return d
    try:
        f = float(v)
    except (TypeError, ValueError):
        return d
    return f if math.isfinite(f) else d


def _day_epoch(v):
    try:
        return datetime.datetime.strptime(str(v)[:10], "%Y-%m-%d").timestamp()
    except (ValueError, OverflowError, OSError):
        return None


# ---------------------------------------------------------------------------------------------- the config
def cruise_rules(blk, now=None):
    """The cruise numbers of a "speed_rules" block (the config's, or the copy the app gets), bounded. enabled is only
    true for a real true, from its "from" day on (no day = at once, a broken day = never)."""
    b = blk.get("cruise") if isinstance(blk, dict) and isinstance(blk.get("cruise"), dict) else {}
    r = dict(DEFAULTS)
    for k, (lo, hi) in BOUNDS.items():
        r[k] = int(max(lo, min(hi, _num(b.get(k), DEFAULTS[k]))))
    r["enabled"] = b.get("enabled") is True
    r["from"] = str(b.get("from") or "")[:10]
    if r["enabled"] and r["from"] and now is not None:
        t = _day_epoch(r["from"])
        r["enabled"] = t is not None and now >= t
    return r


def rules_doc(c, now):
    """What the app may know: {"cruise": {...}} while cruise is allowed, else None (then nothing is exported)."""
    r = cruise_rules(c.get("speed_rules") if isinstance(c, dict) else None, now)
    return {"cruise": {k: r[k] for k in ("enabled", "cooldown_s", "max_minutes")}} if r["enabled"] else None


# ---------------------------------------------------------------------------------------------- the engine
class Windows:
    """Every driver's cruise windows from the ledger. rows: (sid, t, on, secs, wait, day), any order."""

    def __init__(self, rows=()):
        self.spans, self.days = {}, {}         # sid -> [[start, end, jobs again from]], (sid, day) -> switches
        for sid, t, on, secs, wait, day in sorted(rows, key=lambda r: r[1]):
            self.days[(sid, day)] = self.days.get((sid, day), 0) + 1
            lst = self.spans.setdefault(sid, [])
            running = bool(lst) and lst[-1][0] <= t < lst[-1][1]
            if on:
                if running:                    # renewed
                    lst[-1][1], lst[-1][2] = t + secs, t + secs + wait
                else:
                    lst.append([t, t + secs, t + secs + wait])
            elif running:
                lst[-1][1], lst[-1][2] = t, t + wait

    def _back(self, sid, t):
        """The windows that began at t or before, newest first (they never overlap)."""
        lst = self.spans.get(sid) or ()
        for i in range(bisect.bisect_right(lst, [t, math.inf]) - 1, -1, -1):
            yield lst[i]

    def at(self, sid, t):
        """The window running at t, or None."""
        w = next(self._back(sid, t), None)
        return w if w is not None and t < w[1] else None

    def overlaps(self, sid, a, b):
        for w in self._back(sid, b):
            if w[0] < b:
                return w[1] > a
        return False

    def job_blocked(self, sid, a, b):
        """A job driven from a to b: any of it in a cruise or in the time without jobs after one (JOB_SLACK_S, at most
        half of it, is let go: the switch reaches the career later than the click the app counts from)."""
        for w in self._back(sid, b):
            if w[0] < b and max(w[1], w[2] - min(JOB_SLACK_S, (w[2] - w[1]) / 2.0)) > a:
                return True
            if w[1] + BOUNDS["cooldown_s"][1] <= a:
                break
        return False

    def strip(self, e, t, start):
        """One log entry as it counts: the entry itself, a copy (a race without its cruising drivers) or None."""
        kind, sid = e.get("type"), e.get("sid")
        if kind == "race":
            if not any(isinstance(q, dict) and self.at(q.get("sid"), start) for q in e["players"]):
                return e
            return dict(e, players=[dict(q, sid=None) if self.at(q.get("sid"), start) else q for q in e["players"]])
        if sid not in self.spans:
            return e
        if kind == "run":
            return None if self.overlaps(sid, t - e["ms"] / 1000.0, t) or self.at(sid, t) else e
        if kind == "rp_job":
            a, b = _num(e.get("t_start"), t - _num(e.get("secs"))), _num(e.get("t_end"), t)
            return None if self.job_blocked(sid, a, b) else e
        if kind in ("drag", "rp_course"):
            return None if self.at(sid, t) else e
        return e


def windows_of(entries, ok, t_of):
    """Windows of a whole ledger, or None when nobody ever cruised (then the fold does not change at all)."""
    rows, seen = [], set()
    for e in entries:
        if isinstance(e, dict) and e.get("type") == "rp_cruise" and ok(e) and e.get("sig") not in seen:
            seen.add(e.get("sig"))
            rows.append((e["sid"], t_of(e), e["on"], _num(e.get("secs")), _num(e.get("wait")), e["ts"][:10]))
    return Windows(rows) if rows else None


def check_cruise(win, sid, on, c, now, day, wanted):
    """The switch as the career takes it -> (fields of the entry, answer). ValueError = refused."""
    r = cruise_rules(c.get("speed_rules") if isinstance(c, dict) else None, now)
    run = win.at(sid, now) if win is not None else None
    if not on:                                 # always possible, also after cruise was closed
        if run is None:
            raise ValueError("cruise is off already")
        return {"on": False, "secs": 0, "wait": r["cooldown_s"]}, \
            f"cruise off: jobs again in {r['cooldown_s']} seconds"
    if not r["enabled"]:
        raise ValueError("cruise is not allowed on this server")
    if wanted > 0:
        raise ValueError("no cruise while you are wanted")
    if win is not None and win.days.get((sid, day), 0) >= r["per_day"]:
        raise ValueError("that is enough cruise switching for one day")
    return {"on": True, "secs": r["max_minutes"] * 60, "wait": r["cooldown_s"]}, "cruise on: no jobs, no pay, no camera fines"


# ---------------------------------------------------------------------------------------------- the website's map
def public_cameras(world, R, cfg):
    """Which cameras fine, for the map pages: {"on", "tolerance", "cameras": [ids], "average": [{id, name, limit,
    km, pts}]}. cfg = the career's roleplay rules, R = evo_rp. The rest of the world file's cameras never fine."""
    r = R.rules(cfg if isinstance(cfg, dict) else {})
    if not R.is_on(r, "cameras"):
        return {"on": False, "tolerance": 0, "cameras": [], "average": []}
    avg = []
    for s in R.average_sections(world, r):
        pts, keep = s["pts"], [s["pts"][0]]
        for p in pts[1:-1]:
            if math.hypot(p[0] - keep[-1][0], p[1] - keep[-1][1]) >= 40:
                keep.append(p)
        avg.append({"id": s["id"], "name": s["name"], "limit": s["limit"], "km": round(s["length_m"] / 1000.0, 1),
                    "pts": [[round(p[0]), round(p[1])] for p in keep + [pts[-1]]]})
    return {"on": True, "tolerance": int(_num(r["cameras"].get("tolerance_kmh"), 5)),
            "cameras": [str(x["id"]) for x in R.active_cameras(world, r)], "average": avg}


# ---------------------------------------------------------------------------------------------- the app: cruise
class Cruise:
    """The switch in the app (no Tk, no network). core = RPCore; every call comes from its thread."""

    def __init__(self, left_on=False, jobs_from=0.0, now=0.0):
        self.on, self.t_on, self.renew_at, self.jobs_from = False, 0.0, 0.0, 0.0
        if now < _num(jobs_from) <= now + BOUNDS["max_minutes"][1] * 60 + BOUNDS["cooldown_s"][1]:
            self.jobs_from = _num(jobs_from)   # the app was closed in the time without jobs
        self.renewed = False
        self.left_on = left_on is True         # the app closed (or died) while cruising: tell the career it is off

    @staticmethod
    def rules(core):
        r = core.rules if isinstance(core.rules, dict) else {}
        blk = r.get("speed_rules")
        if blk is None and core.rules_src == "app":
            blk = {"cruise": {"enabled": True}}       # practice: nothing is sent or paid
        return cruise_rules(blk)

    def allowed(self, core):
        return self.rules(core)["enabled"]

    def why_not(self, core, now):
        """Why it cannot go on right now ("" = it can), as the driver reads it."""
        if not self.allowed(core):
            return "cruise is not allowed on this server"
        if not core.share:
            return "switch Share my drive on first (F7 > Settings)"
        if not core.rules_on:
            return "Realism rules are off: cameras do not fine you now"
        if core.away or core.sample is None or not core.live:
            return "cruise works on the Eifel free roam: drive first"
        if core.wanted(now) > 0:
            return "no cruise while you are wanted"
        if core.run is not None and not core.run.finished:
            return "finish or cancel your job first"
        if core.course_run is not None or core.course_armed:
            return "finish or cancel the licence course first"
        if core.avg:
            return "leave the average speed check first"
        a, tol = core.cam_ahead, tolerance(core)
        if a and _num(a.get("limit")) > 0 and core.sample["kmh"] > _num(a["limit"]) + tol:
            return "too fast for the camera ahead: slow down first"
        return ""

    def blocks_jobs(self, core, now):
        """Why no job can be taken ("" = nothing in the way)."""
        if self.on:
            return "cruise is on: switch it off to take jobs"
        left = self.jobs_from - now
        return f"jobs again in {int(math.ceil(left))} s (cruise was on)" if left > 0 else ""

    def _send(self, core, on):
        return core.send("rp_cruise", {"on": on}, "Cruise on" if on else "Cruise off", {"kind": "cruise", "t": self.t_on, "on": on})

    def set(self, core, on, now):
        if on == self.on:
            return True, ""
        if on:
            why = self.why_not(core, now)
            if why:
                return core._no(why)
            if core.duty.on:
                core.duty.request(False)
            self.on, self.t_on, self.renewed = True, now, False
            self.renew_at = now + self.rules(core)["max_minutes"] * 60 - RENEW_S
            self._send(core, True)
            self._turn(core)
            core.toast("ok", "Cruise on: no jobs, no pay, no camera fines", voice="Cruise on.")
        else:
            self._off(core, now)
            wait = self.rules(core)["cooldown_s"]
            core.toast("ok", "Cruise off: cameras fine you again" + (f", jobs in {wait} s" if wait else ""),
                       voice="Cruise off.")
        return True, ""

    def _off(self, core, now, tell=True):
        self.on = False
        self.jobs_from = now + (self.rules(core)["cooldown_s"] if tell else 0)
        if tell:
            self._send(core, False)
        self._turn(core)

    @staticmethod
    def _turn(core):
        """On <-> off: the cameras and the map squares start a new stretch."""
        if core.cams is not None:
            core.cams.reset()
        core.cells.lift()
        core.cam_ahead, core.avg = None, []
        core._set_cams()
        core.dirty = True
        core.version += 1

    def refused(self, core, meta, why, now):
        """The career said no to a switch. Only the refusal of the running cruise ends it; when a renewal is refused the
        career's own window still runs, so it is told "off". A refused "off": no jobs until that window has run out."""
        if meta.get("on") is False:
            if "off already" not in why and not self.on:
                self.jobs_from = max(self.jobs_from, self.renew_at + RENEW_S + self.rules(core)["cooldown_s"])
                core.dirty = True
        elif self.on and meta.get("t") == self.t_on:
            self._off(core, now, tell=self.renewed)
            core.toast("err", f"Cruise is off: {why}", voice="Cruise off.")

    def tick(self, core, now):
        if self.left_on and core.can_claim() and core.rules_src == "website":
            self.left_on = False
            self.jobs_from = max(self.jobs_from, now + self.rules(core)["cooldown_s"])     # like any other "off"
            self.renew_at = now + self.rules(core)["max_minutes"] * 60 - RENEW_S            # it ran at most this long
            core.send("rp_cruise", {"on": False}, "Cruise off", {"kind": "cruise", "t": -1.0, "on": False})
        if not self.on:
            return
        why = "you left the free roam" if core.away else "Share my drive is off" if not core.share else \
            "Realism rules are off" if not core.rules_on else "not allowed on this server" if not self.allowed(core) else \
            "you are wanted" if core.wanted(now) > 0 else ""
        if why:
            self._off(core, now)
            core.toast("warn", f"Cruise is off: {why}", voice="Cruise off.")
        elif now >= self.renew_at:
            self.renew_at, self.renewed = now + self.rules(core)["max_minutes"] * 60 - RENEW_S, True
            self._send(core, True)


def tolerance(core, kind="fixed"):
    cams = core.rules.get("cameras") if isinstance(core.rules, dict) else None
    cams = cams if isinstance(cams, dict) else {}
    if kind == "average":
        cams = cams.get("average") if isinstance(cams.get("average"), dict) else {}
    return _num(cams.get("tolerance_kmh"), 5)


# ---------------------------------------------------------------------------------------------- the app: signs
LOOK_M = 800.0               # how far ahead a sign is looked for
STEP_M = 25.0                # GPS route: a limit is read every so many metres
MIN_PIECE_M = 40.0           # a limit shorter than this is no sign (a junction, a crossing road)
VILLAGE_M = 700.0            # a village sign: a 50 (or lower) zone this close to the village's centre
FORK_DEG = 25.0              # two roads go on almost equally straight: where you will drive is not known, stop looking


class RoadAhead:
    """The next limit and village along the road, from the world's roads. look() -> {"limit", "dist", "village",
    "here"}: the next other limit and how far, the village it belongs to, the village the car is in (None = none)."""

    def __init__(self, world):
        self.w = world
        ends = {n for r in world.roads if r.get("n") for n in (r["n"][0], r["n"][-1])}
        self.at = {}
        for ri, r in enumerate(world.roads):
            if r.get("c") in (8, 9):               # tracks and service roads
                continue
            for i, n in enumerate(r.get("n") or ()):
                if n in ends:
                    self.at.setdefault(n, []).append((ri, i))
        self.places = [(_num(p.get("x")), _num(p.get("z")), str(p.get("name") or ""))
                       for p in world.places if p.get("kind") in ("town", "village") and p.get("name")]

    def village(self, x, z):
        best = min(((math.hypot(px - x, pz - z), n) for px, pz, n in self.places), default=None)
        return best[1] if best and best[0] <= VILLAGE_M else None

    def look(self, x, z, h, route=None, seg=0):
        """h = travel direction (radians). route = the GPS route's points and the piece the car is on."""
        out = {"limit": None, "dist": None, "village": None, "here": None}
        s = self.w.snap(x, z, h, 20)
        if s is None or h is None:
            return out
        cur = s.get("limit")
        if cur and cur <= 50:
            out["here"] = self.village(x, z)
        if not cur:
            return out
        hit = self._change(self._on_route(x, z, route, seg) if route else self._on_road(s, h), cur)
        if hit:
            out["limit"], out["dist"] = hit[0], int(round(hit[1]))
            if hit[0] <= 50 < cur:
                out["village"] = self.village(hit[2], hit[3])
        return out

    @staticmethod
    def _change(pieces, cur):
        """The first lasting other limit in (distance, length, limit, x, z) pieces."""
        lim = start = None
        run = 0.0
        for d, n, sp, x, z in pieces:
            if not sp or d > LOOK_M:
                break
            if sp == cur:
                lim, run = None, 0.0
                continue
            if sp != lim:
                lim, start, run = sp, (d, x, z), 0.0
            run += n
            if run >= MIN_PIECE_M:
                return lim, start[0], start[1], start[2]
        return None

    def _on_route(self, x, z, pts, seg):
        d, nxt = 0.0, STEP_M
        px, pz = x, z
        for q in pts[max(0, int(seg)) + 1:]:
            n = math.hypot(q[0] - px, q[1] - pz)
            hd = math.atan2(q[1] - pz, q[0] - px)
            while n > 0 and d + n >= nxt:
                u = (nxt - d) / n
                sx, sz = px + u * (q[0] - px), pz + u * (q[1] - pz)
                yield nxt, STEP_M, self.w.limit_at(sx, sz, hd), sx, sz
                nxt += STEP_M
                if nxt > LOOK_M + 2 * STEP_M:
                    return
            d += n
            px, pz = q[0], q[1]

    def _on_road(self, s, h):
        roads = self.w.roads
        ri, i, d, x, z = s["road_index"], s["seg"], 0.0, s["x"], s["z"]
        a, b = roads[ri]["pts"][i], roads[ri]["pts"][i + 1]
        fwd = (b[0] - a[0]) * math.cos(h) + (b[1] - a[1]) * math.sin(h) >= 0
        i, step = (i + 1, 1) if fwd else (i, -1)
        for _ in range(60):
            r = roads[ri]
            pts, hd, x0, z0, d0 = r["pts"], h, x, z, d
            while 0 <= i < len(pts):
                p = pts[i]
                n = math.hypot(p[0] - x, p[1] - z)
                if n > 0.01:
                    hd = math.atan2(p[1] - z, p[0] - x)
                d, x, z, last = d + n, p[0], p[1], i
                i += step
            if d > d0:
                yield d0, d - d0, r.get("sp"), x0, z0
            nx = self._goes_on(ri, last, hd) if d <= LOOK_M else None
            if nx is None:
                return
            (ri, i, step), h = nx, hd

    def _goes_on(self, ri, i, hd):
        roads, me, cand = self.w.roads, self.w.roads[ri], []
        for rj, j in self.at.get(me["n"][i], ()):
            r, pts = roads[rj], roads[rj]["pts"]
            for step in (1, -1):
                k = j + step
                if rj == ri or not 0 <= k < len(pts) or (step < 0 and r.get("ow")):
                    continue
                turn = math.atan2(pts[k][1] - pts[j][1], pts[k][0] - pts[j][0]) - hd
                turn = abs(math.degrees(math.atan2(math.sin(turn), math.cos(turn))))
                if turn <= 60:
                    same = bool(me.get("ref")) and r.get("ref") == me.get("ref")
                    cand.append((turn, same, (rj, k, step)))
        main = [c for c in cand if c[1]]
        cand = sorted(main if len(main) == 1 else cand, key=lambda c: c[0])
        if not cand or (len(cand) > 1 and cand[1][0] - cand[0][0] < FORK_DEG):
            return None
        return cand[0][2]


def next_average(core, x, z, h, max_m):
    """The first point of an average check ahead, driving into it: {"dist", "limit"} or None."""
    cams = core.cams
    if cams is None or not cams.on or h is None or core.avg:
        return None
    hx, hz, best = math.cos(h), math.sin(h), None
    for s in cams.sections:
        for g in (0, 1):
            gx, gz = s["pts"][0 if g == 0 else -1]
            d = math.hypot(gx - x, gz - z)
            if not 1 < d <= max_m or ((gx - x) * hx + (gz - z) * hz) / d < 0.82:
                continue
            ix, iz = cams.inward(s, g)
            if hx * ix + hz * iz > 0.3 and (best is None or d < best["dist"]):
                best = {"dist": int(round(d)), "limit": s["limit"]}
    return best


class Signs:
    """What the sign card shows. tick() after the core read the road's limit (every half second)."""

    def __init__(self):
        self.road = self.ahead = self.avg_ahead = None
        self.in_avg = set()

    def tick(self, core, x, z, h, kmh):
        if self.road is None or self.road.w is not core.world:
            self.road = getattr(core.world, "_road_ahead", None) or warm(core.world)
        rt = core.route
        off = rt is None or not core.prog or _num(core.prog.get("off_route_m")) > 40
        self.ahead = self.road.look(x, z, h, None if off else rt.points, 0 if off else core.prog.get("seg") or 0)
        cams_on = core.rules_on and not core.cruise.on
        self.avg_ahead = next_average(core, x, z, h, core.cam_warn_m(kmh)) if cams_on else None
        now_in = {a["id"] for a in core.avg}
        for a in core.avg:
            if a["id"] not in self.in_avg:
                core.toast("info", f"Average speed check: {a['limit']} km/h for {_num(a.get('left_m')) / 1000:.1f} km",
                           voice=f"Average speed check. Limit {a['limit']}.")
        self.in_avg = now_in

    def clear(self):
        self.ahead = self.avg_ahead = None


def warm(world):
    """Build the road list once (the app does it on its world loader's thread)."""
    r = RoadAhead(world)
    try:
        world._road_ahead = r
    except AttributeError:
        pass
    return r


def cam_lines(core):
    """The camera and average-check lines under the signs: [(text, colour key)] in the order they matter."""
    out, s = [], core.sample
    kmh = s["kmh"] if s else 0.0
    if core.cruise.on:
        return [("CRUISE \u00b7 no pay, no fines", "police")]
    nav = getattr(core, "nav", None)                      # -- nav -- "BRAKE 50 · 320 m" comes before the camera line
    br = nav.brake_now(s["t"]) if nav is not None and s and hasattr(nav, "brake_now") else None
    a = br or core.cam_ahead
    if a:
        top = int(_num(a.get("limit")) + tolerance(core))
        out.append((f"{'BRAKE' if br else 'CAMERA'} {a.get('limit')} \u00b7 {a.get('dist')} m", "flash" if kmh > top else "danger"))
        out.append((f"no fine up to {top} km/h", "small"))
    b = core.signs.avg_ahead
    if b:
        out.append((f"AVERAGE CHECK {b['limit']} \u00b7 {b['dist']} m", "danger"))
    for av in core.avg[:1]:
        top, v = int(_num(av.get("limit")) + tolerance(core, "average")), _num(av.get("avg_kmh"))
        out.append((f"AVERAGE {av.get('avg_kmh')} / {av.get('limit')} km/h", "flash" if v > top else "danger" if v > _num(av.get("limit")) else "warn"))
        out.append((f"{_num(av.get('left_m')) / 1000:.1f} km left \u00b7 no fine up to {top} km/h", "small"))
    return out


def model(core):
    """The sign card: {limit, over, next, dist, village, inside} or None (no limit known here)."""
    if not core.limit:
        return None
    a = core.signs.ahead or {}
    nxt = a.get("limit") if a.get("limit") != core.limit else None
    s = core.sample
    return {"limit": int(core.limit), "over": bool(s) and s["kmh"] > core.limit + 3, "next": nxt,
            "dist": a.get("dist") if nxt else None, "village": a.get("here") or a.get("village"), "inside": bool(a.get("here"))}


def _far(m):
    m = _num(m)
    return f"{int(round(m / 10.0) * 10)} m" if m < 1000 else f"{m / 1000:.1f} km"


def draw_signs(hud, now, pal, rr):
    """_draw_signs, but a broken sign never takes the job stop prompt or the rest of the HUD with it. -> the y under it"""
    try:
        return _draw_signs(hud, now, pal, rr)
    except Exception:
        return 80 * getattr(hud, "k", 1)


def _draw_signs(hud, now, pal, rr):
    """The sign card, then the camera lines, at the top of the minimap -> the y under them. hud = RPHud, pal = its colours, rr =
    its rounded box."""
    core, mv, k, M = hud.core, hud.mv, hud.k, hud.lay["M"]
    y, tag = 6 * k, ("dyn",)
    m = model(core)
    if m:
        x0, h, r = 6 * k, 36 * k, 14 * k
        x, cy = x0 + 18 * k, y + h / 2.0
        ink = "#ffffff" if m["over"] else pal["fg"]
        f_num, f_txt = hud.font(hud.COND, 15), hud.font(hud.HEAD, 9.5)
        far = _far(m["dist"]) if m["next"] else ""
        w = 36 * k + ((26 * k + f_txt.measure(far) + 8 * k) if m["next"] else 0)
        room = M - 2 * x0 - w - 24 * k                    # the map's "N" keeps its corner
        name = hud.fit(m["village"], f_txt, (room - 12 * k) / k) if m["village"] and room > 46 * k else ""
        pw = f_txt.measure(name) + 12 * k if name else 0
        rr(mv, x0, y, x0 + w + (pw + 6 * k if pw else 0), y + h, 8 * k,
           pal["danger"] if m["over"] else pal["glass"], outline="#ffffff" if m["over"] else pal["line"], tags=tag)

        def sign(cx, rad, n, f):
            mv.create_oval(cx - rad, cy - rad, cx + rad, cy + rad, fill="#ffffff", outline="#d8142c",
                           width=max(1.5, rad * .24), tags=tag)
            mv.create_text(cx, cy, text=str(n), fill="#111111", font=f, tags=tag)
        sign(x, r, m["limit"], f_num if m["limit"] < 100 else hud.font(hud.COND, 12.5))
        x += 18 * k
        if m["next"]:
            sign(x + 12 * k, 10 * k, m["next"], hud.font(hud.COND, 11 if m["next"] < 100 else 9))
            mv.create_text(x + 26 * k, cy, text=far, anchor="w", fill=ink, font=f_txt, tags=tag)
        if name:                                             # the yellow village sign (darker while still ahead)
            vx = x0 + w
            rr(mv, vx, cy - 10 * k, vx + pw, cy + 10 * k, 3 * k, "#f5c400" if m["inside"] else "#b89400", tags=tag)
            mv.create_text(vx + 6 * k, cy, text=name, anchor="w", fill="#111111", font=f_txt, tags=tag)
        y += h + 5 * k
    for text, col in cam_lines(core):
        small, flash = col == "small", col == "flash" and int(now * 4) % 2 == 0
        f, ph = hud.font(hud.TEXT if small else hud.HEAD, 9 if small else 10.5), (16 if small else 21) * k
        text = hud.fit(text, f, (M - 12 * k - 16 * k) / k)
        c = pal["danger"] if col in ("flash", "danger") else pal.get(col, pal["fg"])
        w = _width(f, text) + 16 * k
        bg = pal["glass"] if small else "#ffffff" if flash else c
        rr(mv, 6 * k, y, 6 * k + w, y + ph, ph / 2.0, bg, tags=tag)
        mv.create_text(6 * k + 8 * k, y + ph / 2.0, text=text, anchor="w", font=f, tags=tag,
                       fill=pal["fg"] if small else c if flash else "#111111" if col == "warn" else "#ffffff")
        y += ph + (6 if small else 3) * k
    return y


def _width(f, text):
    """The drawn width: Tk shows the text in the language in effect."""
    try:
        import evo_i18n
        text = evo_i18n.tr(text)
    except Exception:
        pass
    return f.measure(text)


# ---------------------------------------------------------------------------------------------- the app: F7
def menu_card(ui, core, x, y, w):
    """The cruise switch in F7 (nothing while the server does not allow it and it is off) -> its height."""
    cr = core.cruise
    if not cr.on and not cr.allowed(core):
        return 0
    P, p = ui.pal, ui.paint
    ui.card(x, y, w, 76, accent=cr.on)
    p.text(x + 20, y + 14, "CRUISE", ui.HEAD, 11, P["accent"])
    p.wrap(x + 20, y + 34, "Cruise is on: no jobs, no pay, no camera fines" if cr.on else
           "Just driving? No camera fines, but no jobs, no pay and no progress.", ui.TEXT, 13, P["fg"], w - 260, 2)
    p.button(x + w - 210, y + 20, 190, 36, "Switch cruise off" if cr.on else "Switch cruise on",
             lambda: (cr.set(core, not cr.on, core.clock()), ui.render()), "ghost" if cr.on else "primary", 12)
    return 76


# ---------------------------------------------------------------------------------------------- Spanish
ES = {
    "Cruise": "Paseo",
    "CRUISE": "PASEO",
    "Cruise on": "Paseo activado",
    "Cruise off": "Paseo desactivado",
    "Switch cruise on": "Activar paseo",
    "Switch cruise off": "Desactivar paseo",
    "Cruise is on": "Paseo activado",
    "Cruise on.": "Paseo activado.",
    "Cruise off.": "Paseo desactivado.",
    "Just driving? No camera fines, but no jobs, no pay and no progress.":
        "\u00bfSolo conducir? Sin multas de radar, pero sin trabajos, sin dinero y sin progreso.",
    "No jobs, no pay, no progress and no camera fines while it is on.":
        "Sin trabajos, sin dinero, sin progreso y sin multas de radar mientras est\u00e9 activado.",
    "Cruise is on: no jobs, no pay, no camera fines": "Paseo activado: sin trabajos, sin dinero, sin multas de radar",
    "Cruise on: no jobs, no pay, no camera fines": "Paseo activado: sin trabajos, sin dinero, sin multas de radar",
    "Cruise off: cameras fine you again": "Paseo desactivado: los radares vuelven a multar",
    "Cruise off: cameras fine you again, jobs in {0} s": "Paseo desactivado: los radares vuelven a multar, trabajos en {0} s",
    "Cruise is off: {0}": "Paseo desactivado: {0}",
    "cruise on: no jobs, no pay, no camera fines": "paseo activado: sin trabajos, sin dinero, sin multas de radar",
    "cruise off: jobs again in {0} seconds": "paseo desactivado: trabajos de nuevo en {0} segundos",
    "cruise is off already": "el paseo ya est\u00e1 desactivado",
    "cruise is not allowed on this server": "el paseo no est\u00e1 permitido en este servidor",
    "Cruise is not allowed on this server": "El paseo no est\u00e1 permitido en este servidor",
    "not allowed on this server": "no permitido en este servidor",
    "no cruise while you are wanted": "no hay paseo mientras te busca la polic\u00eda",
    "No cruise while you are wanted": "No hay paseo mientras te busca la polic\u00eda",
    "that is enough cruise switching for one day": "ya has cambiado el paseo bastantes veces hoy",
    "Switch Share my drive on first (F7 > Settings)": "Activa primero Compartir mi conducci\u00f3n (F7 > Ajustes)",
    "Realism rules are off: cameras do not fine you now": "Normas de realismo desactivadas: los radares no te multan ahora",
    "Cruise works on the Eifel free roam: drive first": "El paseo funciona en el free roam de Eifel: conduce primero",
    "Leave the average speed check first": "Sal primero del radar de tramo",
    "Too fast for the camera ahead: slow down first": "Muy r\u00e1pido para el radar de delante: frena primero",
    "Cruise is on: switch it off to take jobs": "Paseo activado: desact\u00edvalo para coger trabajos",
    "Cruise is on: switch it off first": "Paseo activado: desact\u00edvalo primero",
    "Jobs again in {0} s (cruise was on)": "Trabajos de nuevo en {0} s (paseo activado hace poco)",
    "cruise was on": "el paseo estaba activado",
    "cruise is not open yet": "el paseo a\u00fan no est\u00e1 abierto",
    "job not paid: cruise was on": "trabajo no pagado: el paseo estaba activado",
    "you left the free roam": "has salido del free roam",
    "you are wanted": "te busca la polic\u00eda",
    "CRUISE \u00b7 no pay, no fines": "PASEO \u00b7 sin dinero, sin multas",
    "no fine up to {0} km/h": "sin multa hasta {0} km/h",
    "{0} km left \u00b7 no fine up to {1} km/h": "quedan {0} km \u00b7 sin multa hasta {1} km/h",
    "CAMERA {0} \u00b7 {1} m": "RADAR {0} \u00b7 {1} m",
    "AVERAGE CHECK {0} \u00b7 {1} m": "RADAR DE TRAMO {0} \u00b7 {1} m",
    "AVERAGE {0} / {1} km/h": "MEDIA {0} / {1} km/h",
    "Average speed check: {0} km/h for {1} km": "Radar de tramo: {0} km/h durante {1} km",
    "Average speed check. Limit {0}.": "Radar de tramo. L\u00edmite {0}.",
}
try:
    import evo_i18n as _i18n
    getattr(_i18n, "add", lambda table: 0)(ES)
except Exception:                              # the engine and the website have no app languages
    pass
