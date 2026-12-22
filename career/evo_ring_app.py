"""evo_ring_app.py - the Nürburgring in the app (2026-12-22): lap times on the road, a small lap display, F7 > Driver >
Ring (tickets, racing school, best times). The timing itself is evo_ring.LapTimer.

evo_rp_app.RPMode owns one RingMode and calls it from four small hooks (`# -- ring --`): sample() with every position it
reads (10 a second), update() with the menu's private answer, tick() for the display, close(). Everything stays off
until the career sends a "ring" block for this driver. A lap is timed without a ticket too; only a clean lap with a
ticket goes to the career, SEND_AFTER_S after the finish, so the website's own (slower) feed has seen the finish first.
"""
import os
import time

import evo_ring as RG

STATE_FILE = "ring_state.json"
SEND_AFTER_S = 8.0
SHOW_LAP_S = 9.0             # the finished lap stays on the display this long
GRID_M = 100                 # the own best lap is kept as one time per 100 m: the live difference reads it
KEEP_BEST = 120              # layout + car pairs kept
OFF_TYRES = 244              # evo_drift.OFF_TYRES_OUT
COL = {"bg": "#0c0c0d", "fg": "#e9e6df", "muted": "#9a978f", "a": "#ffb000", "ok": "#2dff8a", "bad": "#ff5c74"}

WHY = {"off_track": "you left the track", "signal": "positions were missing", "teleport": "the car was moved",
       "turned": "you turned around", "car": "you changed cars", "slow": "it took too long", "left": "you left the track"}


def fmt_delta(ms):
    return f"{'-' if ms < 0 else '+'}{abs(ms) / 1000.0:.1f}"


class RingMode:
    def __init__(self, rp, home=None, clock=time.perf_counter):
        self.rp, self.clock = rp, clock
        self.path = os.path.join(home, STATE_FILE) if home else None
        self.me = None                       # the career's private "ring" block
        self.timers = {k: RG.LapTimer(k) for k in RG.ORDER}
        self.best = {}                       # "layout|car" -> {"ms", "sectors", "grid"}
        self.trace = []                      # (s, ms) of the lap being driven
        self.queue, self.last = [], None     # laps to send; the finished lap on the display {"until", ...}
        self.now, self.lap = None, None      # the running lap's view (display)
        self.hud = None
        self.hud_broken = False
        self._load()

    # -- the career's data
    @property
    def on(self):
        return self.me is not None

    def update(self, me):
        pv = me.get("private") if isinstance(me, dict) and me.get("known") is True else None
        rg = pv.get("ring") if isinstance(pv, dict) else None
        rg = rg if isinstance(rg, dict) and isinstance(rg.get("prices"), dict) and isinstance(rg.get("school"), list) else None
        if (rg is None) != (self.me is None):
            for t in self.timers.values():
                t.reset()
                t.prev = None
            self.lap = None
        self.me = rg
        page = getattr(self.rp, "page", None)
        if page is not None:
            page.ring_pages(self.on)

    # -- the own best laps
    def _load(self):
        import evo_rp_app as A
        d = A._load(self.path, {}) if self.path else {}
        for k, v in (d.get("best") or {}).items() if isinstance(d, dict) and isinstance(d.get("best"), dict) else ():
            lay = str(k).split("|")[0]
            if lay in RG.LAYOUTS and isinstance(v, dict) and isinstance(v.get("ms"), int) and v["ms"] > 0 \
                    and isinstance(v.get("sectors"), list) and len(v["sectors"]) == len(RG.LAYOUTS[lay]["gates"]) + 1 \
                    and isinstance(v.get("grid"), list) and all(isinstance(n, int) for n in v["grid"] + v["sectors"]):
                self.best[k] = {"ms": v["ms"], "sectors": v["sectors"], "grid": v["grid"][:400]}

    def _save(self):
        if not self.path:
            return
        import evo_rp_app as A
        while len(self.best) > KEEP_BEST:
            del self.best[next(iter(self.best))]
        try:
            A._save_home(self.path, {"best": self.best})
        except OSError:
            self.rp.core.toast("err", "Your best ring lap could not be saved")

    def _delta(self, key, s, ms):
        """ms against the own best lap at the same place, or None."""
        g = (self.best.get(key) or {}).get("grid")
        i = int(s // GRID_M) if s >= 0 else -1
        if not g or i < 0 or i + 1 >= len(g):
            return None
        f = s / GRID_M - i
        return ms - (g[i] + (g[i + 1] - g[i]) * f)

    def _grid(self, lap):
        """The lap's time at every 100 m, from the trace."""
        out, tr, j = [], [(0.0, 0.0)] + self.trace + [(RG.track(lap["layout"]).lap, float(lap["ms"]))], 0
        for m in range(0, int(RG.track(lap["layout"]).lap) + 1, GRID_M):
            while j + 1 < len(tr) - 1 and tr[j + 1][0] < m:
                j += 1
            (s0, t0), (s1, t1) = tr[j], tr[j + 1]
            out.append(int(t0 + (t1 - t0) * max(0.0, min(1.0, (m - s0) / (s1 - s0)))) if s1 > s0 else int(t1))
        return out

    # -- every position the app reads
    def tyres(self):
        """How many wheels are off the track (the number the drift scorer reads), or None."""
        try:
            b = self.rp.tele.m.read(OFF_TYRES + 4)
            n = int.from_bytes(b[OFF_TYRES:OFF_TYRES + 4], "little", signed=True)
            return n if 0 <= n <= 4 else None
        except Exception:                    # noqa: BLE001 - the demo and the tests have no game
            return None

    def sample(self, s, live, t, tyres=None):
        """s: evo_rp_app's sample; t: this module's clock, taken right before the game's memory was read."""
        if not self.on or not live or s is None or s.get("x") is None or self.rp.core.away:
            return
        car = str(s.get("car") or "")
        for k, tm in self.timers.items():
            for ev in tm.feed(t, s["x"], s["z"], float(s.get("kmh") or 0.0), car, tyres):
                self._event(k, tm, ev, t)
        k = next((k for k in RG.ORDER if self.timers[k].on), None)
        if k is None:
            self.lap = None
            return
        tm, key = self.timers[k], f"{k}|{self.timers[k].car}"
        ms = tm.elapsed(t) * 1000
        if tm.away_t is None and (not self.trace or tm.s > self.trace[-1][0]):
            self.trace.append((tm.s, ms))
        d = self._delta(key, tm.s, ms) if tm.away_t is None else (self.lap or {}).get("delta")
        names = [n for _s, n in RG.LAYOUTS[k]["gates"]]
        self.lap = {"layout": k, "ms": ms, "delta": d, "valid": tm.valid, "why": tm.why, "sector": tm.i + 1,
                    "next": names[tm.i] if tm.i < len(names) else "Finish", "best": (self.best.get(key) or {}).get("ms")}

    def _event(self, k, tm, ev, t):
        toast, name = self.rp.core.toast, RG.LAYOUTS[k]["name"]
        if ev["ev"] == "start":
            self.trace, self.lap = [], None
            if self.last is not None:
                self.last["until"] = min(self.last["until"], t + 5.0)
        elif ev["ev"] == "invalid":
            toast("info", f"{name}: this lap does not count, {WHY.get(ev['why'], 'it is not clean')}")
        elif ev["ev"] == "abort":
            self.trace = []
            toast("info", f"{name}: lap stopped, {WHY.get(ev['why'], 'it is not clean')}")
        elif ev["ev"] == "lap":
            self._lap(k, ev, t)

    def _lap(self, k, ev, t):
        key, name, toast = f"{k}|{ev['car']}", RG.LAYOUTS[k]["name"], self.rp.core.toast
        old = self.best.get(key)
        self.last = {"until": t + SHOW_LAP_S, "layout": k, "ms": ev["ms"], "valid": ev["valid"], "why": ev["why"],
                     "delta": ev["ms"] - old["ms"] if old else None, "pb": bool(ev["valid"] and (not old or ev["ms"] < old["ms"]))}
        time_ = RG.fmt_lap(ev["ms"])
        if not ev["valid"]:
            toast("info", f"{name} {time_}: not a clean lap")
            return
        if self.last["pb"]:
            self.best.pop(key, None)
            self.best[key] = {"ms": ev["ms"], "sectors": ev["sectors"], "grid": self._grid(ev)}
            self._save()
        why = self.cannot_send()
        if why:
            toast("info", f"{name} {time_}: {why}")
        else:
            toast("ok", f"{name} {time_}: clean lap")
            self.queue.append((t + SEND_AFTER_S, {"layout": k, "ms": ev["ms"], "sectors": ev["sectors"]}))

    def cannot_send(self):
        """Why a clean lap would not count, or ""."""
        core = self.rp.core
        if not core.can_claim():
            return "sign in with Steam to make it count"
        if not core.share or not core.rules_on:
            return "switch Share my drive and Realism rules on to make it count"
        if not self.ticket():
            return "buy a ring ticket to make it count"
        return ""

    def ticket(self):
        """"day" / "season" while a ticket is valid today, else ""."""
        import evo_rp as R
        tk, now = (self.me or {}).get("ticket") or "", self.rp.core.clock()
        if tk == "day" and time.strftime("%Y-%m-%d", time.gmtime(now + R.brussels_offset_s(now))) != self.me.get("day"):
            tk = ""                          # yesterday's: the website's answer is a few minutes old
        if not tk:                           # just bought in F7: the career's answer still says "no ticket"
            fn = getattr(self.rp.core, "sent_fn", None)
            for r in (fn() if callable(fn) else None) or []:
                if isinstance(r, dict) and r.get("action") == "ring_ticket" and r.get("state") in ("queued", "sent", "done") \
                        and 0 <= now - (r.get("at") or 0) <= 900:
                    return "day"
        return tk

    def _send(self, p):
        cid = self.rp.core.send("rp_lap", p, f"{RG.LAYOUTS[p['layout']]['name']} {RG.fmt_lap(p['ms'])}", {"kind": "ring"})
        if not cid:
            self.rp.core.toast("err", "The lap could not be sent")

    # -- the display
    def tick(self, t=None):
        t = self.clock() if t is None else t
        while self.queue and t >= self.queue[0][0]:
            self._send(self.queue.pop(0)[1])
        if self.last is not None and t >= self.last["until"]:
            self.last = None
        view = self.view()
        if view is None and self.hud is None:
            return
        if self.hud is None and not self.hud_broken and self.rp.hud is not None and self.rp.root is not None:
            try:
                self.hud = RingHud(self.rp.root, self.rp.host, (self.rp.hud.sw, self.rp.hud.sh))
            except Exception:                # noqa: BLE001 - laps count without the display
                self.hud_broken = True
        if self.hud is not None:
            menu = getattr(self.rp, "menu", None)
            shut = not self.on or self.rp.c.get("rp_overlay", True) is not True or (menu is not None and menu.state == "menu")
            self.hud.show(None if shut else view, self.rp.hud_rect())

    def view(self):
        """What the display shows: (title, time, right text, right colour, line, line colour) or None."""
        x = self.last or self.lap
        if x is None or not self.on:
            return None
        name = RG.LAYOUTS[x["layout"]]["name"]
        d = x.get("delta")
        right = "" if d is None else fmt_delta(d)
        col = "ok" if d is not None and d < 0 else "bad"
        if x is self.last:
            line = ("New best lap" if x["pb"] else "Clean lap") if x["valid"] else "Not a clean lap"
            return name, RG.fmt_lap(x["ms"]), right, col, line, "ok" if x["valid"] else "bad"
        line = f"Sector {x['sector']} \u00b7 to {x['next']}" if x["next"] != "Finish" else f"Sector {x['sector']} \u00b7 to the finish"
        if not x["valid"]:
            line = "This lap does not count"
        return name, RG.fmt_lap(int(x["ms"] // 100) * 100), right, col, line, "muted" if x["valid"] else "bad"

    def close(self):
        for _t, p in self.queue:             # the outbox keeps it for the next start
            self._send(p)
        self.queue = []


class RingHud:
    """A small click-through box at the left edge (right, when the roleplay map is there): track, time, difference to
    the own best, sector."""
    W, H = 250, 92

    def __init__(self, root, host, screen):
        import tkinter as tk
        self.host, (self.sw, self.sh) = host, screen
        self.S = max(0.75, min(2.0, min(self.sw / 1920, self.sh / 1080)))
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=COL["bg"])
        self.w, self.h = int(self.W * self.S), int(self.H * self.S)
        self.cv = tk.Canvas(self.win, width=self.w, height=self.h, bg=COL["bg"], highlightthickness=0, bd=0)
        self.cv.pack()
        self.view, self.pos, self.shown, self.through = None, None, False, False

    def place(self, other):
        """(x, y): the left edge at mid height, or the right edge when the roleplay map (other) is in the way."""
        y = int(self.sh * 0.46)
        for x in (int(12 * self.S), self.sw - self.w - int(12 * self.S)):
            if not other or not (x < other[0] + other[2] and other[0] < x + self.w and y < other[1] + other[3] and other[1] < y + self.h):
                return x, y
        return int(12 * self.S), y

    def show(self, view, other=None):
        if view is None:
            if self.shown:
                self.shown = False
                self.win.withdraw()
            return
        pos = self.place(other)
        if pos != self.pos:
            self.pos = pos
            self.win.geometry(f"{self.w}x{self.h}+{pos[0]}+{pos[1]}")
        if view != self.view:
            self.view = view
            self.draw(view)
        if not self.shown:
            self.shown = True
            self.win.deiconify()
            if not self.through:
                self.through = True
                fn = getattr(self.host, "_click_through", None)
                if callable(fn):
                    self.win.update_idletasks()
                    fn(self.win)
        self.win.update_idletasks()

    def draw(self, v):
        name, time_, right, rcol, line, lcol = v
        cv, k = self.cv, self.S
        px = lambda n: -max(9, int(n * k))                                          # noqa: E731
        cv.delete("all")
        cv.create_rectangle(0, 0, 4 * k, self.h, fill=COL["a"], width=0)
        cv.create_text(16 * k, 16 * k, text=name.upper(), anchor="w", fill=COL["a"], font=("Bahnschrift", px(13), "bold"))
        cv.create_text(16 * k, 46 * k, text=time_, anchor="w", fill=COL["fg"], font=("Bahnschrift", px(32), "bold"))
        if right:
            cv.create_text(self.w - 12 * k, 48 * k, text=right, anchor="e", fill=COL[rcol], font=("Bahnschrift", px(20), "bold"))
        cv.create_text(16 * k, 76 * k, text=line, anchor="w", fill=COL[lcol], font=("Segoe UI", px(13)), width=0)


# ---------------------------------------------------------------------------------------------- F7 > Driver > Ring
PAGE = ("rp_ring", "Ring", "rp_ring")
ART = {"s": [["rect", 0, 0, 200, 120, "sky"], ["pl", "30,80 50,40 90,30 120,52 160,34 172,70 140,92 90,78 56,98 30,80", "l", 9],
             ["pl", "30,80 50,40 90,30 120,52 160,34 172,70 140,92 90,78 56,98 30,80", "a", 2],
             ["rect", 84, 70, 5, 18, "w"]]}
GROUPS = {"street": "Street", "sports": "Sports", "super": "Supercar", "race": "Race car", "formula": "Formula",
          "other": "Other cars"}


def page_line(ring):
    m = ring.me or {}
    tk = ring.ticket()
    return ("Season ticket" if tk == "season" else "Ticket for today" if tk else "No ticket yet") + \
        (f" \u00b7 licence {RG.LEVELS[m['lic'] - 1].upper()}" if m.get("lic") in (1, 2, 3) else "")


def ask_ticket(page, d, kind):
    m, core = page.rp.ring.me, page.rp.core
    price = int((m.get("prices") or {}).get(kind) or 0)
    cash = lambda n: page.rp.host.fmt_money(d.get("currency"), n)                    # noqa: E731
    page._confirm({"title": "Season ticket" if kind == "season" else "Ring ticket for today",
                   "rows": [("Price", cash(price)), ("Wallet after", cash(int(d.get("money") or 0) - price)),
                            ("Valid until", str((m.get("season") or {}).get("last") or "") if kind == "season" else "midnight")],
                   "note": "Your clean laps count for the season records and the racing school.",
                   "ok": f"Buy \u00b7 {cash(price)}", "bad": False, "action": "ring_ticket", "params": {"kind": kind}})
    core.version += 1


def ask_school(page, d, lv):
    row = next(x for x in page.rp.ring.me["school"] if x["level"] == lv)
    fee = int(row.get("fee") or 0)
    cash = lambda n: page.rp.host.fmt_money(d.get("currency"), n)                    # noqa: E731
    page._confirm({"title": f"Racing school: licence {lv.upper()}",
                   "rows": [("Price", cash(fee)), ("Wallet after", cash(int(d.get("money") or 0) - fee)),
                            ("Ring tickets after it", f"{int(row.get('off_pct') or 0)} % off")],
                   "note": "Do the lessons with a ring ticket, as often as you like. There is no time limit.",
                   "ok": f"Buy \u00b7 {cash(fee)}", "bad": False, "action": "ring_school", "params": {"level": lv}})


def draw_page(page, ui, d):
    """F7 > Driver > Ring, in the menu's design pixels."""
    ring, P, p = page.rp.ring, ui.pal, ui.paint
    x, y, w = ui.CX, ui.CY, ui.CW
    m = ring.me
    if m is None:
        ui.notice(x, y, w, 160, "The Nürburgring is not open yet", "The career on chilleddvs.com opens it by itself.", "lock")
        return
    y = page._note(ui, d, y)
    cash = lambda n: page.rp.host.fmt_money(d.get("currency"), n)                    # noqa: E731
    ok, money, cw = page._can(d)[0], int(d.get("money") or 0), (w - 16) / 2
    # tickets
    tk, pr = ring.ticket(), m["prices"]
    ui.card(x, y, cw, 152, accent=bool(tk))
    p.text(x + 20, y + 14, "TICKET", ui.COND, 20, P["fg"])
    if tk == "season":
        p.text(x + 20, y + 48, "Season ticket", ui.HEAD, 16, P["money"])
        p.text(x + 20, y + 76, f"valid until {(m.get('season') or {}).get('last', '')}", ui.TEXT, 13, P["muted"], maxw=cw - 40)
    else:
        p.text(x + 20, y + 46, "You have a ticket for today" if tk else "Laps only count with a ticket", ui.TEXT, 14,
               P["money"] if tk else P["muted"], maxw=cw - 40)
        bw = (cw - 52) / 2
        for i, (kind, label) in enumerate((("day", "Today"), ("season", "Season"))):
            n = int(pr.get(kind) or 0)
            can = ok and money >= n and not (tk and kind == "day")
            p.button(x + 20 + i * (bw + 12), y + 76, bw, 36, f"{label} \u00b7 {cash(n)}", (lambda k=kind: ask_ticket(page, d, k)) if can else None,
                     "primary" if kind == "day" else "ghost", 12)
        p.text(x + 20, y + 122, f"The season ends on {(m.get('season') or {}).get('last', '')}", ui.TEXT, 12, P["dim"], maxw=cw - 40)
    # the school
    sy = y + 164
    sh = ui.CY + 620 - sy
    ui.card(x, sy, cw, sh)
    p.text(x + 20, sy + 14, "RACING SCHOOL", ui.COND, 20, P["fg"])
    lic = m.get("lic") if m.get("lic") in (1, 2, 3) else 0
    p.text(x + cw - 20, sy + 18, f"Licence {RG.LEVELS[lic - 1].upper()}" if lic else "No licence yet", ui.HEAD, 14,
           P["money"] if lic else P["muted"], anchor="ne")
    if lic >= len(RG.LEVELS):
        p.wrap(x + 20, sy + 56, "You have every licence of the racing school.", ui.TEXT, 14, P["muted"], cw - 40, 2)
    else:
        lv = m.get("open") or RG.LEVELS[lic]
        row = next((r for r in m["school"] if r.get("level") == lv), None)
        if row is not None:
            ry = sy + 54
            p.text(x + 20, ry, f"Lessons for licence {lv.upper()}", ui.HEAD, 14, P["accent"])
            ry += 30
            for les in (row.get("lessons") or [])[:5]:
                done = les.get("id") in (m.get("done") or ())
                try:
                    text = RG.lesson_text(les)
                except (KeyError, TypeError, ValueError):
                    continue
                p.rect(x + 20, ry + 2, 14, 14, P["money"] if done else P["panel"], outline=P["money"] if done else P["line2"], r=3)
                ry += max(24, p.wrap(x + 44, ry, text, ui.TEXT, 13.5, P["muted"] if done else P["fg"], cw - 64, 2) + 8)
            ry += 6
            if m.get("open"):
                p.wrap(x + 20, ry, "Drive clean laps with a ticket: the app ticks a lesson off when it is done.", ui.TEXT, 13, P["muted"], cw - 40, 2)
            else:
                fee = int(row.get("fee") or 0)
                p.button(x + 20, ry, cw - 40, 36, f"Start \u00b7 {cash(fee)}", (lambda: ask_school(page, d, lv)) if ok and money >= fee else None,
                         "primary", 12)
                p.text(x + 20, ry + 46, f"With this licence ring tickets are {int(row.get('off_pct') or 0)} % cheaper", ui.TEXT, 12.5,
                       P["muted"], maxw=cw - 40)
    # best times
    rx = x + cw + 16
    bh = 340
    ui.card(rx, y, cw, bh)
    p.text(rx + 20, y + 14, "YOUR BEST TIMES", ui.COND, 20, P["fg"])
    rows = [r for r in (m.get("best") or []) if isinstance(r, dict) and r.get("layout") in RG.LAYOUTS]
    ry = y + 50
    if not rows:
        p.wrap(rx + 20, ry, "No lap counted yet. Buy a ticket, drive to a start line and drive one clean lap.", ui.TEXT, 13.5, P["muted"], cw - 40, 3)
    for r in rows[:9]:
        p.text(rx + 20, ry, RG.LAYOUTS[r["layout"]]["name"], ui.HEAD, 13.5, P["fg"], maxw=120)
        p.text(rx + 146, ry + 1, GROUPS.get(r.get("group"), str(r.get("group"))[:16]), ui.TEXT, 13, P["muted"], maxw=90)
        p.text(rx + 240, ry + 1, str(r.get("car") or "")[:48], ui.TEXT, 12.5, P["dim"], maxw=cw - 350)
        p.text(rx + cw - 20, ry, RG.fmt_lap(r.get("ms")), ui.MONO, 15, P["money"], anchor="ne")
        ry += 31
    # start lines
    gy = y + bh + 12
    gh = ui.CY + 620 - gy
    ui.card(rx, gy, cw, gh)
    p.text(rx + 20, gy + 14, "START LINES", ui.COND, 20, P["fg"])
    bw = (cw - 52) / 2
    for i, k in enumerate(RG.ORDER):
        hx, hz = RG.track(k).home
        p.button(rx + 20 + i * (bw + 12), gy + 48, bw, 34, RG.LAYOUTS[k]["name"],
                 lambda k=k, hx=hx, hz=hz: (page.rp.core.set_gps({"name": f"{RG.LAYOUTS[k]['name']}: start line", "x": hx, "z": hz}), ui.render()),
                 "ghost", 12)
    p.wrap(rx + 20, gy + 94, "The button sets your GPS. The clock starts by itself when you cross the line. Nordschleife: from the bridge at "
           "Antoniusbuche to the Döttinger Höhe. Stay on the track: a lap with all four wheels off does not count. Times are exact to about "
           "a tenth.", ui.TEXT, 12.5, P["muted"], cw - 40, max(2, int((gh - 104) // 17)))


ES = {
    "Ring": "Ring", "Lap counted": "La vuelta cuenta",
    "the car was moved": "el coche cambió de sitio",
    "you left the track": "te saliste de la pista", "positions were missing": "faltaron posiciones",
    "you turned around": "diste la vuelta", "you changed cars": "cambiaste de coche", "it took too long": "tardaste demasiado",
    "it is not clean": "no es limpia",
    "{0}: this lap does not count, {1}": "{0}: esta vuelta no cuenta, {1}",
    "{0}: lap stopped, {1}": "{0}: vuelta parada, {1}",
    "{0}: not a clean lap": "{0}: no es una vuelta limpia", "{0}: clean lap": "{0}: vuelta limpia",
    "{0}: sign in with Steam to make it count": "{0}: entra con Steam para que cuente",
    "{0}: switch Share my drive and Realism rules on to make it count":
        "{0}: activa Compartir mi conducción y Reglas de realismo para que cuente",
    "{0}: buy a ring ticket to make it count": "{0}: compra una entrada del ring para que cuente",
    "The lap could not be sent": "No se pudo enviar la vuelta",
    "Your best ring lap could not be saved": "No se pudo guardar tu mejor vuelta del ring",
    "New best lap": "Nueva mejor vuelta", "Clean lap": "Vuelta limpia", "Not a clean lap": "Vuelta no limpia",
    "This lap does not count": "Esta vuelta no cuenta",
    "Sector {0} \u00b7 to {1}": "Sector {0} \u00b7 hasta {1}", "Sector {0} \u00b7 to the finish": "Sector {0} \u00b7 hasta la meta",
    "GP track": "Circuito GP",
    "Season ticket": "Abono de temporada", "Ticket for today": "Entrada para hoy", "No ticket yet": "Sin entrada",
    "Season ticket \u00b7 licence {0}": "Abono de temporada \u00b7 licencia {0}",
    "Ticket for today \u00b7 licence {0}": "Entrada para hoy \u00b7 licencia {0}",
    "No ticket yet \u00b7 licence {0}": "Sin entrada \u00b7 licencia {0}",
    "Ring ticket for today": "Entrada del ring para hoy", "Price": "Precio", "Wallet after": "Dinero después",
    "Valid until": "Válida hasta", "midnight": "medianoche", "Ring tickets after it": "Entradas del ring después",
    "{0} % off": "{0} % de descuento", "Buy \u00b7 {0}": "Comprar \u00b7 {0}",
    "Your clean laps count for the season records and the racing school.":
        "Tus vueltas limpias cuentan para los récords de la temporada y la escuela.",
    "Racing school: licence {0}": "Escuela de pilotos: licencia {0}",
    "Do the lessons with a ring ticket, as often as you like. There is no time limit.":
        "Haz las lecciones con una entrada del ring, las veces que quieras. Sin límite de tiempo.",
    "The Nürburgring is not open yet": "Nürburgring aún no está abierto",
    "The career on chilleddvs.com opens it by itself.": "La carrera en chilleddvs.com lo abre sola.",
    "TICKET": "ENTRADA", "RACING SCHOOL": "ESCUELA DE PILOTOS", "YOUR BEST TIMES": "TUS MEJORES TIEMPOS", "START LINES": "LÍNEAS DE SALIDA",
    "You have a ticket for today": "Tienes entrada para hoy", "Laps only count with a ticket": "Las vueltas solo cuentan con entrada",
    "Today \u00b7 {0}": "Hoy \u00b7 {0}", "Season \u00b7 {0}": "Temporada \u00b7 {0}", "Start \u00b7 {0}": "Empezar \u00b7 {0}",
    "valid until {0}": "válido hasta {0}", "The season ends on {0}": "La temporada acaba el {0}",
    "Licence {0}": "Licencia {0}", "No licence yet": "Sin licencia",
    "You have every licence of the racing school.": "Tienes todas las licencias de la escuela.",
    "Lessons for licence {0}": "Lecciones para la licencia {0}",
    "Drive clean laps with a ticket: the app ticks a lesson off when it is done.":
        "Haz vueltas limpias con entrada: la app marca cada lección hecha.",
    "With this licence ring tickets are {0} % cheaper": "Con esta licencia las entradas cuestan un {0} % menos",
    "{0}: one clean lap": "{0}: una vuelta limpia", "{0}: a clean lap under {1}": "{0}: una vuelta limpia en menos de {1}",
    "{0}: {1} clean laps in one day, within {2} s of each other": "{0}: {1} vueltas limpias en un día, con menos de {2} s entre ellas",
    "{0}: a clean lap in {1} car groups": "{0}: una vuelta limpia en {1} grupos de coches",
    "No lap counted yet. Buy a ticket, drive to a start line and drive one clean lap.":
        "Aún no cuenta ninguna vuelta. Compra una entrada, ve a una línea de salida y haz una vuelta limpia.",
    "Street": "Calle", "Sports": "Deportivo", "Supercar": "Superdeportivo", "Race car": "Coche de carreras", "Formula": "Fórmula",
    "Other cars": "Otros coches", "{0}: start line": "{0}: línea de salida",
    "The button sets your GPS. The clock starts by itself when you cross the line. Nordschleife: from the bridge at Antoniusbuche to the "
    "Döttinger Höhe. Stay on the track: a lap with all four wheels off does not count. Times are exact to about a tenth.":
        "El botón pone tu GPS. El reloj empieza solo al cruzar la línea. Nordschleife: del puente de Antoniusbuche a la Döttinger Höhe. "
        "Quédate en la pista: con las cuatro ruedas fuera la vuelta no cuenta. Los tiempos son exactos a una décima, más o menos.",
    "Nürburgring: tickets, school, times": "Nürburgring: entradas, escuela, tiempos",
    "{0} counted": "{0} cuenta", "{0} counted, {1} lesson done": "{0} cuenta, {1} lección hecha",
    "{0} counted, {1} lessons done": "{0} cuenta, {1} lecciones hechas",
    "{0} counted, {1} lesson done. You have licence {2}!": "{0} cuenta, {1} lección hecha. ¡Tienes la licencia {2}!",
    "{0} counted, {1} lessons done. You have licence {2}!": "{0} cuenta, {1} lecciones hechas. ¡Tienes la licencia {2}!",
    "ring ticket bought for {0}: your clean laps count today": "entrada comprada por {0}: tus vueltas limpias cuentan hoy",
    "ring ticket bought for {0}: your clean laps count until {1}": "abono comprado por {0}: tus vueltas limpias cuentan hasta el {1}",
    "racing school paid ({0}): do the lessons for licence {1}": "escuela pagada ({0}): haz las lecciones de la licencia {1}",
    "lap not counted: the website did not see it. Keep the app running and Share my drive on":
        "la vuelta no cuenta: la web no la vio. Deja la app abierta y Compartir mi conducción activado",
    "lap not counted: the time does not fit what the website saw": "la vuelta no cuenta: el tiempo no encaja con lo que vio la web",
    "lap not counted: the website saw you off the track": "la vuelta no cuenta: la web te vio fuera de la pista",
    "lap not counted: that is too fast to be a lap": "la vuelta no cuenta: es demasiado rápida",
    "lap not counted: the Nürburgring was not open yet": "la vuelta no cuenta: Nürburgring aún no estaba abierto",
    "lap not counted: laps only count on the ChilledDVS Eifel free roam":
        "la vuelta no cuenta: solo cuentan en el free roam del Eifel de ChilledDVS",
    "lap not counted: buy a ring ticket first": "la vuelta no cuenta: compra antes una entrada del ring",
    "this lap is already counted": "esta vuelta ya cuenta",
    "that is {0} laps today: the next one counts tomorrow": "ya van {0} vueltas hoy: la siguiente cuenta mañana",
    "you already have a season ticket": "ya tienes un abono de temporada",
    "you already have a ticket for today": "ya tienes entrada para hoy",
    "you already paid for this licence": "ya pagaste esta licencia", "you already have this licence": "ya tienes esta licencia",
    "get licence {0} first": "saca antes la licencia {0}",
    "not enough money: this ticket costs {0}": "no tienes bastante dinero: esta entrada cuesta {0}",
    "not enough money: this licence costs {0}": "no tienes bastante dinero: esta licencia cuesta {0}",
    "ring ticket: today": "entrada del ring: hoy", "ring ticket: the whole season": "entrada del ring: toda la temporada",
    "racing school: licence {0}": "escuela de pilotos: licencia {0}",
}


def add_spanish():
    try:
        import evo_i18n
        fn = getattr(evo_i18n, "add", None)
        if callable(fn):
            fn(ES)
    except Exception:                        # noqa: BLE001 - English then
        pass


add_spanish()
