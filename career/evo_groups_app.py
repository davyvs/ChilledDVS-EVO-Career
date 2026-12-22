"""Group jobs in the app (2026-12-22): the F7 page Jobs > Team, the HUD's team lines, the mates on the minimap.

The website runs the team (evo_groups.Hub); this shows its answer. Every position post brings the driver's team, or the
open teams near him; what the player asks for goes to POST /api/evo-app/team on RPNet's thread, with the same sign-in.
Nothing here decides who loaded, arrived or gets paid. Off (no shop.group_jobs from the career): no page, no HUD line.
"""
import functools
import math
import re

import evo_groups as G
import evo_rp as R

FRESH_S = 30.0                     # a team view older than this is not shown (no answer from the website)
INVITE_S = 25.0                    # how long the HUD offers a team near you
OFFER_EVERY_S = 180.0              # with 500 drivers there is always a team near: not one voice line after the other
BUSY_S = 25.0                      # a request without any answer blocks the buttons this long at most
VK_CTRL, VK_J = 0x11, 0x4A         # Ctrl + J joins the team the HUD shows
COLORS = ("#4fc3f7", "#ffb74d", "#ba68c8")          # up to 3 mates
WORD = {"taxi": "GROUP TRANSFER", "convoy": "CARGO CONVOY", "delivery": "BIG DELIVERY", "vip": "VIP ESCORT", "cruise": "DRIVE TOGETHER"}
WHAT = {"taxi": "Everybody picks up guests at the same place and brings them to the same place.",
        "convoy": "Load together, stay close, arrive together.",
        "delivery": "One depot, two drops per car. Everybody has drops of their own.",
        "vip": "One car is the VIP. The others stay close to it all the way.",
        "cruise": "No pay, just driving: meet here, then follow the leader to your GPS place."}
ASK = "Ask the leader for the code. Your team sees you on the map."
TABS = (("convoy", "Cargo convoy"), ("taxi", "Group transfer"), ("delivery", "Big delivery"), ("vip", "VIP escort"),
        ("cruise", "Drive together"))
OPEN_TEXT = (("near", "Drivers near me"), ("crew", "My crew only"), ("code", "Code only"))
WHY = {"jump": "your car was moved: the load is gone", "late": "you were too late", "left": "you left", "solo": "you took another job",
       "rules": "you cannot do jobs right now", "nodrop": "you did no drop", "no drop of your own": "you did no drop",
       "the road was not driven": "you did not drive the road", "too fast to be real": "that was too fast to be real",
       "not close enough to the VIP": "you were too far from the VIP"}
SAY = {"join": "{0} joined your team", "left": "{0} left the team", "out": "{0} is out: the others go on",
       "leader": "{0} is the leader now", "vip": "{0} is the VIP now", "in": "{0} is loaded", "there": "{0} has arrived",
       "drop": "{0} did a drop"}
SAY_ALL = {"start": "Team job started: go to the pickup", "go": "Everybody is ready: go!"}


def _safe(default=None):
    """Junk from the website or a slip in here must never take the HUD, the map or the solo jobs down with it."""
    def wrap(fn):
        @functools.wraps(fn)
        def run(*a, **kw):
            try:
                return fn(*a, **kw)
            except Exception:
                return default() if callable(default) else default
        return run
    return wrap


class Team:
    """The app's side of one driver's team. core = evo_rp_app.RPCore; send(payload) -> bool is set by RPMode."""

    def __init__(self, core):
        self.core, self.send = core, None
        self.rules, self.board = None, []
        self.view, self.view_t, self.near, self.busy_t = None, -1e9, [], -1e9
        self.seen, self.offer, self.offer_t, self.offered = None, None, -1e9, set()
        self._key = False
        self.names = {}

    # -- what comes in
    def on_me(self, shop):
        d = shop.get("group_jobs") if isinstance(shop, dict) else None
        ok = isinstance(d, dict) and isinstance(d.get("rules"), dict) and isinstance(d.get("board"), list)
        try:
            self.rules = G.rules({"group_jobs": d["rules"]}) if ok else None
            self.board = [j for j in d["board"] if isinstance(j, dict) and G.parse_id(j.get("id")) and j["pickup"] and j["drops"]
                          and G.estimate(j, self.rules) >= 0] if ok else []
        except (KeyError, TypeError, ValueError, IndexError, AttributeError):
            self.rules, self.board = None, []

    @property
    def on(self):
        return self.rules is not None

    @property
    def busy(self):
        return self.core.clock() - self.busy_t < BUSY_S

    @_safe()
    def on_pos(self, j, now):
        """A position answer: my team, or the teams near me."""
        v = j.get("team")
        self._take(v if isinstance(v, dict) and isinstance(v.get("me"), dict) and isinstance(v.get("mates"), list) else None, now)
        rows = [r for r in j.get("teams") or [] if isinstance(r, dict) and R.valid_group_code(r.get("code"))
                and r.get("kind") in G.NAMES] if isinstance(j.get("teams"), list) and self.on else []
        self.near = [dict(r, host=str(r.get("host") or "")[:40]) for r in rows[:5]]
        codes = {r["code"] for r in self.near}
        if self.offer and self.offer["code"] not in codes:
            self.offer = None
        solo = self.core.run is not None and not self.core.run.finished or self.core.course_run is not None or self.core.course_armed
        new = None if solo else next((r for r in self.near if r["code"] not in self.offered
                                      and (r.get("crew") is True or now - self.offer_t >= OFFER_EVERY_S)), None)
        if new and self.offer is None:
            self.offered.add(new["code"])
            self.offer, self.offer_t = new, now
            self.core.voice.say("A team near you is looking for drivers.", now=now)
        if self.view:
            mates = {m.get("name") for m in self.view["mates"]}
            self.core.others = [o for o in self.core.others if o.get("name") not in mates]     # drawn once, as mates

    def _take(self, v, now):
        old, self.view = self.view, v
        if v is None:
            self.seen = None
            return
        self.view_t, self.offer = now, None
        rows = [s for s in v.get("say") or [] if isinstance(s, list) and len(s) == 3 and isinstance(s[0], int)]
        if self.seen is None or old is None or old.get("code") != v.get("code"):
            self.seen = max([s[0] for s in rows] or [0])
            return
        for n, ev, who in rows:
            if n <= self.seen:
                continue
            self.seen = n
            if ev in SAY_ALL:
                self.core.toast("ok", SAY_ALL[ev], voice=SAY_ALL[ev])
            elif ev in SAY and who != self.core.server_me.get("name"):
                self.core.toast("warn" if ev in ("out", "left") else "info", SAY[ev].format(str(who)[:24]))
            elif ev == "end" and v.get("state") == "done":
                self.core.toast("ok", self._result(v), voice="Team job done." if v.get("kind") != "cruise" else "You have arrived.")

    @_safe()
    def on_op(self, status, j):
        """The answer to something the player asked for."""
        self.busy_t = -1e9
        now = self.core.clock()
        if status == 200 and isinstance(j, dict) and j.get("ok") is True:
            v = j.get("team")
            self._take(v if isinstance(v, dict) and isinstance(v.get("me"), dict) and isinstance(v.get("mates"), list) else None, now)
        else:
            why = str((j or {}).get("error") or "")[:120] if isinstance(j, dict) else ""
            self.core.toast("err", (why[:1].upper() + why[1:]) if why else "Team: chilleddvs.com unreachable")
        self.core.version += 1

    # -- what goes out
    def ask(self, op, **kw):
        if self.busy or self.send is None or not self.core.can_send():
            self.core.toast("err", "One moment" if self.busy else "Sign in with Steam first (F7 > Settings)")
            return False
        sent = bool(self.send(dict(kw, op=op)))
        self.busy_t = self.core.clock() if sent else -1e9
        return sent

    def join(self, code):
        code = re.sub(r"\s+", "", str(code or "")).upper()
        if not R.valid_group_code(code):
            self.core.toast("err", "A team code is 4 letters or digits")
            return False
        if self.core.run is not None and not self.core.run.finished:
            self.core.toast("err", "Finish or cancel your job first")
            return False
        return self.ask("join", code=code)

    @_safe("")
    def block(self):
        """Why no solo job can be taken now ("" = it can)."""
        v = self.now()
        return "finish the team job first, or leave the team" if v and v["state"] in ("pickup", "drive") and \
            v["kind"] != "cruise" and v["me"].get("st") != "out" else ""

    @_safe()
    def keys(self, down):
        """Ctrl + J: join the team on the HUD (only reads the keys, like the 2D / 3D switch)."""
        hit = self.offer is not None and bool(down(VK_CTRL)) and bool(down(VK_J))
        if hit and not self._key and self.offered_now():
            self.join(self.offer["code"])
            self.offer = None
        self._key = hit

    # -- for the HUD
    def now(self):
        v = self.view
        return v if v is not None and not self.core.away and self.core.share and self.core.clock() - self.view_t <= FRESH_S else None

    def active(self):
        """In a team: the app sends its place every 2 s also when it stands still."""
        return self.now() is not None

    def offered_now(self):
        o = self.offer
        return o if o and self.view is None and self.core.clock() - self.offer_t <= INVITE_S else None

    @_safe()
    def offer_model(self):
        """The job box of the HUD while a team near me looks for drivers, or None."""
        o = self.offered_now()
        if o is None:
            return None
        return ("job", "TEAM NEAR YOU", f"{o['host'][:20]} \u00b7 {G.NAMES[o['kind']]}", "Ctrl + J: join", "accent", "")

    def place(self, to):
        """The name of a stop. A free point (drive together) gets the nearest village of this app's own map."""
        if to.get("label"):
            return str(to["label"])[:50]
        k = (to["x"], to["z"])
        if k not in self.names:
            name = ""
            try:
                hit = next(iter(self.core.world.near(k[0], k[1], "places", 5000)), None)
                name = str((hit or {}).get("name") or "")
            except Exception:
                pass
            self.names = {k: name}
        return self.names[k] or ("the meeting point" if to.get("act") == "meet" else "the destination")

    @_safe()
    def target(self):
        v = self.now()
        to = v.get("to") if v else None
        if not isinstance(to, dict) or to.get("x") is None:
            return None
        return {"name": self.place(to), "x": float(to["x"]), "z": float(to["z"]), "kind": "team"}

    @_safe(list)
    def mates(self):
        v = self.now()
        return [dict(m, col=COLORS[i % 3]) for i, m in enumerate(v["mates"])] if v else []

    def _result(self, v):
        r = v.get("res")
        if v.get("kind") == "cruise":
            return "You arrived together"
        if not isinstance(r, dict) or not r.get("ok"):
            why = str((r or {}).get("why") or "late")
            return "No pay: " + WHY.get(why, why)
        import evo_rp_app as A
        cur = self.core.currency
        return f"Team job done: about {A.fmt_eur(r.get('pay') or 0, cur)}" + \
            (f" \u00b7 team bonus {A.fmt_eur(r['bonus'], cur)}" if r.get("bonus") else "")

    @_safe()
    def job_view(self, now):
        """The team in RPCore.job_view's shape: the HUD draws it with the same box, banner and map marks."""
        v = self.now()
        if v is None or self.core.course_run is not None or self.core.course_armed:
            return None
        import evo_rp_app as A
        me, to, kind, state = v["me"], v.get("to"), v.get("kind") or "", v["state"]
        s = self.core.sample
        dist = math.hypot(to["x"] - s["x"], to["z"] - s["z"]) if to and s else None
        rad, kmh = float((self.rules or G.DEFAULTS)["stop_m"]), float((self.rules or G.DEFAULTS)["stop_kmh"])
        at = dist is not None and dist <= rad and kind != "cruise"
        far = f" \u00b7 {A.fmt_dist(dist)}" if dist is not None and not at else ""
        place = self.place(to) if to else ""
        head, main, info, prompt, late = "TEAM \u00b7 " + WORD.get(kind, "WAITING"), "", "", None, False
        n = 1 + len(v["mates"])
        if state == "done":
            main = self._result(v)
        elif me.get("st") == "out":
            main = "You are out: " + WHY.get(me.get("why"), "the others go on")
            info = "F7 > Jobs > Team: leave"
        elif state == "lobby":
            if not kind or not (v.get("job") or kind == "cruise"):
                main = "Pick the next job: F7 > Jobs > Team" if v["lead"] else f"{v['leader'][:20]} picks the next job"
            else:
                main = f"Meet at {place}{far}" if kind == "cruise" else f"Pickup: {place}{far}"
            info = f"{n} of {v['max']} cars \u00b7 code {v['code']}"
            if v["lead"] and n > 1 and (v.get("job") or kind == "cruise"):
                info = f"{n} cars \u00b7 start: F7 > Jobs > Team"
        elif kind == "cruise":
            main = f"To {place}{far}" if to else "You are there. Wait for the others"
            info = "You lead the way" if v["lead"] else f"Follow {v['leader'][:20]}"
        elif state == "pickup":
            wait = [m for m in v["mates"] if m.get("st") == "go" and not m.get("away")]
            if me.get("st") == "in":
                main = f"Loaded. Waiting for {wait[0]['name'][:20]}" if wait else "Loaded"
                info = "Stay here"
            else:
                main = f"Load at {place}{far}"
        else:
            vip = next((m["name"][:20] for m in v["mates"] if m.get("vip")), "")
            if to is None:
                main = "You are there. Wait for the others" if kind != "delivery" else "Your drops are done. The others finish theirs"
            elif kind == "vip":
                main = f"You are the VIP: drive to {place}{far}" if me.get("vip") else f"Stay close to {vip}: to {place}{far}"
            elif kind == "convoy":
                main = f"Stay together: to {place}{far}"
            else:
                main = f"Bring it to {place}{far}" if kind == "delivery" else f"Bring your guests to {place}{far}"
        left = v.get("left")
        if left is not None and state in ("pickup", "drive") and me.get("st") != "out":
            left = max(0, left - (now - self.view_t))
            info, late = info or f"{A.fmt_clock(left)} left", left < 60
        if at and to and state in ("pickup", "drive") and me.get("st") in ("go", "in") and not (state == "pickup" and me["st"] == "in"):
            prompt = "Hold still" if me.get("hold") else f"Stop here (under {kmh:g} km/h)"
        extra = []
        if v.get("drops"):
            extra.append(f"{v['drops'][0]} of {v['drops'][1]} drops")
        elif me.get("near") is not None:
            extra.append(f"close together {me['near']} %")
        marks = [(float(to["x"]), float(to["z"]), "pickup" if to["act"] in ("load", "meet") else "drop", 1)] if to else []
        return {"kind": kind, "taxi": kind in ("taxi", "vip"), "head": head, "main": main, "info": info, "prompt": prompt, "hold": None,
                "side": None, "dist": dist, "near": at, "at": at, "stars": None, "stops": marks, "late": late,
                "extra": "  ".join(extra)}


@_safe()
def draw_mates(hud, proj, flat, M, org, top, sz, me):
    """Every team mate on the minimap: a coloured dot with the name; off the map, a dot on its edge with the distance."""
    mv, k, bg = hud.mv, hud.k, "#05070a"
    s = hud.core.sample
    from evo_rp_app import edge_spot, fmt_dist, label_spot
    for m in hud.core.team.mates():
        x, z = float(m["x"]), float(m["z"])
        name = str(m["name"])[:14] + (" VIP" if m.get("vip") else "")
        fnt, p = hud.font(hud.HEAD, 9.5, True), proj(x, z, 0.0)
        col = "#8a94a3" if m.get("away") else m["col"]
        if p is not None:
            r = 7 * k * sz(p[2])
            mv.create_oval(p[0] - r, p[1] - r, p[0] + r, p[1] + r, fill=col, outline=bg, width=max(1, 2 * k), tags=("dyn",))
            lx, ly, anchor = label_spot(p[0], p[1], r + 3 * k, fnt.measure(name), 7 * k, me, 15 * k)
            mv.create_text(lx, ly, text=name, fill=col, anchor=anchor, font=fnt, tags=("dyn",))
            continue
        hud._edge(flat(x, z), col, M, org, top)
        if s is not None:
            ex, ey = edge_spot(flat(x, z), M, 12 * k, org, top)
            right = ex > M / 2.0
            mv.create_text(ex + (-9 if right else 9) * k, ey, text=f"{name} {fmt_dist(math.hypot(x - s['x'], z - s['z']))}", fill=col,
                           anchor="e" if right else "w", font=fnt, tags=("dyn",))


# ---------------------------------------------------------------------------------------------- the F7 page
STATE_TEXT = {"go": "on the way", "in": "loaded", "there": "arrived", "out": "out"}


def scr_team(page, ui, d):
    """Drive > Jobs > Team: no team = join one or make one; in a team = who is in, and the buttons."""
    core, tm = page.rp.core, page.rp.core.team
    if page._off(ui, "jobs", "Team"):
        return
    P, p = ui.pal, ui.paint
    x, y, w = ui.CX, page._note(ui, d, ui.CY), ui.CW
    if not tm.on:
        ui.notice(x, y, w, 120, "Team jobs are not open yet", "Try again later.", "lock")
        return
    v = tm.now()

    def do(op, **kw):
        tm.ask(op, **kw)
        ui.render()
    if v is not None:
        y = _team_card(page, ui, v, do, x, y, w)
        if not (v["lead"] and v["state"] in ("lobby", "done") and not (v["state"] == "lobby" and (v.get("job") or v["kind"] == "cruise"))):
            return
        return _pick(page, ui, x, y, w, lambda **kw: do("pick", **kw), "Pick")
    ui.card(x, y, w, 64)
    p.text(x + 18, y + 12, "JOIN WITH A CODE", ui.HEAD, 11, P["accent"])
    p.text(x + 18, y + 34, ASK, ui.TEXT, 12.5, P["muted"], maxw=w - 300)

    def join(text):
        tm.join(text)
        ui.render()
    page._entry(ui, "team", x + w - 240, y + 14, 100, 36, join, filt=lambda t: re.sub(r"[^A-Za-z0-9]", "", t).upper()[:4])
    p.button(x + w - 130, y + 14, 110, 36, "Join", lambda: join(page.entries["team"][1].get()), "primary", 12)
    y += 74
    for r in tm.near[:2]:
        ui.card(x, y, w, 48, accent=True)
        p.text(x + 18, y + 24, f"{r['host'][:24]} \u00b7 {G.NAMES[r['kind']]}", ui.TEXT, 14, P["fg"], anchor="w", maxw=w - 460, bold=True)
        n = R._int(r.get("cars"), 1)
        p.text(x + w - 150, y + 24, (f"{n} car{'' if n == 1 else 's'}") + (" \u00b7 your crew" if r.get("crew") is True else ""), ui.TEXT, 12.5,
               P["muted"], anchor="e", maxw=260)
        p.button(x + w - 130, y + 7, 110, 34, "Join", lambda c=r["code"]: join(c), "primary", 12)
        y += 54
    _pick(page, ui, x, y, w, lambda **kw: do("make", open=ui.mode.nav.tab.get("rp_team_open") or "near", **kw), "Make team", True)


def _team_card(page, ui, v, do, x, y, w):
    P, p, core = ui.pal, ui.paint, page.rp.core
    jv = core.team.job_view(core.clock()) or {"main": "", "info": ""}
    ui.card(x, y, w, 96, accent=True)
    p.text(x + 18, y + 12, "TEAM \u00b7 " + WORD.get(v["kind"], "WAITING"), ui.HEAD, 11, P["accent"])
    p.text(x + 18, y + 34, str((v.get("job") or {}).get("title") or jv["main"]), ui.TEXT, 14, P["fg"], maxw=w - 230, bold=True)
    p.text(x + 18, y + 62, jv["main"] if v.get("job") else jv["info"], ui.TEXT, 12.5, P["muted"], maxw=w - 230)
    p.text(x + w - 18, y + 12, "CODE", ui.HEAD, 11, P["muted"], anchor="ne")
    p.text(x + w - 18, y + 32, v["code"], ui.COND, 34, P["fg"], anchor="ne")
    y += 106
    s, mine = core.sample, dict(v["me"], name=core.server_me.get("name") or "You", lead=v["lead"], me=True)
    for m in [mine] + v["mates"]:
        ui.card(x, y, w, 46)
        wp = 0
        for text, on in (("leader", m.get("lead")), ("VIP", m.get("vip"))):
            if on:
                wp += p.pill(x + 260 + wp, y + 13, text, "accent", 10) + 8
        p.text(x + 18, y + 23, str(m["name"])[:28], ui.TEXT, 14, P["fg"], anchor="w", maxw=230, bold=True)
        st = "no signal" if m.get("away") else "" if v["state"] == "lobby" or v["kind"] == "cruise" and m.get("st") != "there" \
            else STATE_TEXT.get(m.get("st"), "")
        if not m.get("me") and s:
            import evo_rp_app as A
            st += (" \u00b7 " if st else "") + A.fmt_dist(math.hypot(m["x"] - s["x"], m["z"] - s["z"]))
        p.text(x + 440, y + 23, st, ui.TEXT, 13, P["muted"], anchor="w", maxw=230)
        if v["lead"] and not m.get("me"):
            p.button(x + w - 230, y + 6, 110, 34, "Make leader", lambda n=m["name"]: do("lead", name=n), "ghost", 11)
            p.button(x + w - 110, y + 6, 92, 34, "Remove", lambda n=m["name"]: do("kick", name=n), "bad", 11)
        y += 52
    y += 4
    if v["lead"] and v["state"] == "lobby" and (v.get("job") or v["kind"] == "cruise"):
        ready = len(v["mates"]) >= 1
        p.button(x, y, 180, 42, "Start" if ready else "Wait for a 2nd car", (lambda: do("start")) if ready else None, "primary", 13)
    elif v["lead"] and v["state"] == "pickup" and v["me"].get("st") == "in":
        p.button(x, y, 180, 42, "Go without the rest", lambda: do("go"), "primary", 13)
    p.button(x + w - 140, y, 140, 42, "Leave team", lambda: do("leave"), "bad", 13)
    return y + 52


def _pick(page, ui, x, y, w, go, label, opens=False):
    """The day's team jobs by kind, or a drive together; go(kind=..., job_id=... | meet, dest)."""
    P, p, nav, core = ui.pal, ui.paint, ui.mode.nav, page.rp.core
    tm = core.team
    tab = nav.tab.get("rp_team") if nav.tab.get("rp_team") in dict(TABS) else "convoy"
    tx = x
    for tid, name in TABS:
        tx += p.chip(tx, y, name, tab == tid, lambda t=tid: (nav.tab.__setitem__("rp_team", t), ui.render())) + 8
    y += 40
    p.text(x, y, WHAT[tab], ui.TEXT, 13, P["muted"], maxw=w)
    y += 24
    if opens:
        cur = nav.tab.get("rp_team_open") if nav.tab.get("rp_team_open") in dict(OPEN_TEXT) else "near"
        p.text(x, y + 15, "Who can join?", ui.TEXT, 13, P["fg"], anchor="w")
        tx = x + 130
        for oid, name in OPEN_TEXT:
            tx += p.chip(tx, y, name, cur == oid, lambda o=oid: (nav.tab.__setitem__("rp_team_open", o), ui.render())) + 8
        y += 40
    if tab == "cruise":
        s, dest = core.sample, core.gps
        ui.card(x, y, w, 64)
        p.text(x + 18, y + 32, f"Meet here, drive to {dest['name']}" if dest else "Set a GPS place first: F7 > Drive > GPS", ui.TEXT, 14,
               P["fg"] if dest else P["muted"], anchor="w", maxw=w - 200, bold=True)
        ok = bool(dest and s)
        p.button(x + w - 150, y + 13, 130, 38, label, (lambda: go(kind="cruise", meet=[round(s["x"], 1), round(s["z"], 1)],
                                                                  dest=[round(dest["x"], 1), round(dest["z"], 1)])) if ok else None,
                 "primary", 12)
        return
    import evo_rp_app as A
    done = set(str(i) for i in A._dct(A._dct(core.mine).get("jobs")).get("done") or [])
    solo = core.run is not None and not core.run.finished
    s, rows = core.sample, [j for j in tm.board if j.get("kind") == tab]
    if not rows:
        ui.notice(x, y, w, 90, "No team jobs of this kind today", "Pick another kind.", "drive")
        return
    room = max(1, int((690 - y) // 66))
    for j in rows[:room]:
        ui.card(x, y, w, 60)
        name = j["pickup"]["label"] + (f" \u2192 {j['drops'][0]['label']}" if tab != "delivery" else "")
        p.text(x + 18, y + 9, name, ui.TEXT, 14, P["fg"], maxw=w - 420, bold=True)
        sub = "2 drops per car" if tab == "delivery" else f"{j['km']:.1f} km"
        if s:
            sub += f" \u00b7 pickup {A.fmt_dist(math.hypot(j['pickup']['x'] - s['x'], j['pickup']['z'] - s['z']))} away"
        p.text(x + 18, y + 34, sub, ui.TEXT, 12, P["muted"], maxw=w - 420)
        p.text(x + w - 170, y + 9, A.fmt_eur(G.estimate(j, tm.rules), core.currency), ui.HEAD, 14, P["money"], anchor="ne")
        p.text(x + w - 170, y + 34, "each, with 2 cars", ui.TEXT, 11, P["muted"], anchor="ne")
        if j["id"] in done:
            p.pill(x + w - 20, y + 20, "done", "ok", 11, anchor="e")
        else:
            p.button(x + w - 150, y + 11, 130, 38, "Finish your job" if solo else label,
                     None if solo else (lambda i=j: go(kind=tab, job_id=i["id"])), "primary", 12)
        y += 66


# ---------------------------------------------------------------------------------------------- Spanish
ES = {
    "Team": "Equipo", "Team, 2-4 cars": "Equipo, 2-4 coches", "TEAM": "EQUIPO", "Join": "Unirse", "Start": "Empezar", "Pick": "Elegir", "Make team": "Crear equipo",
    "Leave team": "Salir del equipo", "Make leader": "Hacer líder", "Remove": "Quitar", "leader": "líder", "VIP": "VIP", "CODE": "CÓDIGO",
    "Go without the rest": "Salir sin el resto", "Wait for a 2nd car": "Falta otro coche", "Finish your job": "Acaba tu trabajo",
    "Cargo convoy": "Convoy de carga", "Group transfer": "Traslado en grupo", "Big delivery": "Gran reparto", "VIP escort": "Escolta VIP",
    "Drive together": "Conducir juntos", "WAITING": "ESPERANDO",
    WHAT["taxi"]: "Todos recogen pasajeros en el mismo sitio y los llevan al mismo sitio.",
    WHAT["convoy"]: "Cargad juntos, id cerca y llegad juntos.",
    WHAT["delivery"]: "Un almacén, dos entregas por coche. Cada uno tiene las suyas.",
    WHAT["vip"]: "Un coche es el VIP. Los demás van cerca todo el camino.",
    WHAT["cruise"]: "Sin dinero, solo conducir: quedada aquí y luego seguid al líder hasta tu destino del GPS.",
    "Who can join?": "¿Quién se une?", "Drivers near me": "Pilotos cercanos", "My crew only": "Solo mi banda", "Code only": "Solo con código",
    "JOIN WITH A CODE": "UNIRSE CON CÓDIGO", ASK: "Pide el código al líder. Tu equipo te ve en el mapa.",
    "Team jobs are not open yet": "Los trabajos en equipo aún no están abiertos", "Try again later.": "Prueba más tarde.",
    "No team jobs of this kind today": "Hoy no hay trabajos de este tipo", "Pick another kind.": "Elige otro tipo.",
    "Meet here, drive to {0}": "Quedada aquí, destino {0}", "Set a GPS place first: F7 > Drive > GPS": "Primero pon un destino: F7 > Conducir > GPS",
    "each, with 2 cars": "por piloto, con 2 coches", "2 drops per car": "2 entregas por coche", "pickup {0} away": "recogida a {0}",
    "{0} car": "{0} coche", "{0} cars": "{0} coches", "your crew": "tu banda", "on the way": "de camino", "loaded": "cargado",
    "arrived": "ha llegado", "out": "fuera", "no signal": "sin señal", "done": "hecho",
    "TEAM NEAR YOU": "EQUIPO CERCA", "Ctrl + J: join": "Ctrl + J: unirse",
    "A team near you is looking for drivers.": "Un equipo cercano busca pilotos.",
    "Pick the next job: F7 > Jobs > Team": "Elige otro trabajo: F7 > Trabajos > Equipo", "{0} picks the next job": "{0} elige el próximo trabajo",
    "Meet at {0}": "Quedada en {0}", "Pickup: {0}": "Recogida: {0}", "{0} of {1} cars": "{0} de {1} coches", "code {0}": "código {0}",
    "start: F7 > Jobs > Team": "empezar: F7 > Trabajos > Equipo", "To {0}": "A {0}", "You lead the way": "Tú vas delante", "Follow {0}": "Sigue a {0}",
    "You are there. Wait for the others": "Has llegado. Espera a los demás", "Load at {0}": "Carga en {0}", "Loaded": "Cargado",
    "Loaded. Waiting for {0}": "Cargado. Esperando a {0}", "Stay here": "Quédate aquí",
    "Your drops are done. The others finish theirs": "Tus entregas están hechas. Los demás acaban las suyas",
    "You are the VIP: drive to {0}": "Eres el VIP: ve a {0}", "Stay close to {0}: to {1}": "Ve cerca de {0}: a {1}",
    "Stay together: to {0}": "Id juntos: a {0}", "Bring it to {0}": "Llévalo a {0}", "Bring your guests to {0}": "Lleva a tus pasajeros a {0}",
    "{0} left": "quedan {0}", "Hold still": "No te muevas", "Stop here (under {0} km/h)": "Para aquí (menos de {0} km/h)",
    "{0} of {1} drops": "{0} de {1} entregas", "close together {0} %": "juntos {0} %", "the meeting point": "el punto de encuentro",
    "the destination": "el destino",
    "You are out: {0}": "Estás fuera: {0}", "F7 > Jobs > Team: leave": "F7 > Trabajos > Equipo: salir", "the others go on": "los demás siguen",
    "You arrived together": "Habéis llegado juntos", "No pay: {0}": "Sin dinero: {0}", "Team job done": "Trabajo en equipo hecho",
    "Team job done.": "Trabajo en equipo hecho.", "You have arrived.": "Has llegado.",
    "Team job done: about {0}": "Trabajo en equipo hecho: unos {0}", "team bonus {0}": "bonus de equipo {0}",
    "your car was moved: the load is gone": "tu coche fue movido: has perdido la carga", "you were too late": "llegaste tarde", "you left": "te fuiste",
    "you took another job": "cogiste otro trabajo", "you cannot do jobs right now": "ahora no puedes hacer trabajos",
    "you did no drop": "no hiciste ninguna entrega", "you did not drive the road": "no hiciste el recorrido",
    "that was too fast to be real": "fue demasiado rápido para ser real", "you were too far from the VIP": "ibas demasiado lejos del VIP",
    "{0} joined your team": "{0} está en tu equipo", "{0} left the team": "{0} ha salido del equipo", "{0} is out: the others go on": "{0} está fuera: los demás siguen",
    "{0} is the leader now": "{0} es el líder ahora", "{0} is the VIP now": "{0} es el VIP ahora", "{0} is loaded": "{0} ha cargado",
    "{0} has arrived": "{0} ha llegado", "{0} did a drop": "{0} ha hecho una entrega",
    SAY_ALL["start"]: "Trabajo en equipo: id a la recogida", SAY_ALL["go"]: "Todos listos: ¡en marcha!",
    "One moment": "Un momento", "Sign in with Steam first (F7 > Settings)": "Primero inicia sesión con Steam (F7 > Ajustes)",
    "A team code is 4 letters or digits": "El código son 4 letras o números", "Finish or cancel your job first": "Acaba o cancela tu trabajo primero",
    "Team: chilleddvs.com unreachable": "Equipo: chilleddvs.com no responde", "Finish the team job first, or leave the team": "Acaba el trabajo en equipo o sal del equipo",
    # the website's answers
    "Group jobs are not open yet": "Los trabajos en equipo aún no están abiertos",
    "Your app is not sending your position: drive with it running": "La app no envía tu posición: conduce con ella abierta",
    "Leave your team first": "Sal primero de tu equipo", "Too many teams right now: try again later": "Hay demasiados equipos: prueba más tarde",
    "You are not in a team": "No estás en un equipo", "Only the leader can do that": "Solo puede hacerlo el líder",
    "Pick a destination on the map first": "Primero elige un destino", "That job is not on today's board": "Ese trabajo no es de hoy",
    "You already did that job today": "Ya hiciste ese trabajo hoy", "No team with that code": "No hay equipo con ese código",
    "That team is full": "Ese equipo está lleno", "That team is already on its way": "Ese equipo ya está en marcha",
    "Finish this job first": "Acaba primero este trabajo", "You already started": "Ya habéis empezado", "Pick a job first": "Elige primero un trabajo",
    "You need at least 2 cars": "Hacen falta al menos 2 coches", "{0} cannot do this job now": "{0} no puede hacer este trabajo ahora",
    "{0} already did this job today": "{0} ya hizo este trabajo hoy", "{0} still has another job": "{0} tiene otro trabajo",
    "Load your own car first": "Carga primero tu coche", "That driver is not in your team": "Ese piloto no está en tu equipo",
    "You need an EVO career first": "Primero necesitas una carrera EVO", "Teams are not open to hidden drivers": "Los equipos no están abiertos a pilotos ocultos",
    "Jobs are not open to you yet": "Los trabajos aún no están abiertos para ti", "Your licence is suspended": "Tu carnet está suspendido",
    "Switch Realism rules on first (F7 > Settings)": "Activa primero las normas de realismo (F7 > Ajustes)",
    "Group transfer: {0} to {1}": "Traslado en grupo: {0} a {1}", "Cargo convoy: {0} to {1}": "Convoy de carga: {0} a {1}",
    "VIP escort: {0} to {1}": "Escolta VIP: {0} a {1}", "Big delivery: {0}": "Gran reparto: {0}",
    "job not paid: the road was not driven": "trabajo sin pagar: no hiciste el recorrido",
    "job not paid: too fast to be real": "trabajo sin pagar: demasiado rápido para ser real",
    "job not paid: not close enough to the VIP": "trabajo sin pagar: ibas demasiado lejos del VIP",
    "job not paid: no drop of your own": "trabajo sin pagar: no hiciste ninguna entrega",
    "you already did that job": "ya hiciste ese trabajo", "that job is from another day": "ese trabajo es de otro día",
    "that job was not on the board": "ese trabajo no estaba en la lista", "Group job": "Trabajo en grupo",
    "not on the server": "no estabas en el servidor", "job not paid: not on the server": "trabajo sin pagar: no estabas en el servidor",
    "{0} (team bonus {1}, {2} cars)": "{0} (bonus de equipo {1}, {2} coches)",
    "group job done, but you reached today's paid jobs: no pay for this one": "trabajo hecho, pero ya llegaste al límite de hoy: este no se paga",
}
for _en, _es, _n in (("Group transfer: {0} to {1}", "Traslado en grupo: {0} a {1}", 2), ("Cargo convoy: {0} to {1}", "Convoy de carga: {0} a {1}", 2),
                     ("VIP escort: {0} to {1}", "Escolta VIP: {0} a {1}", 2), ("Big delivery: {0}", "Gran reparto: {0}", 1)):
    ES[_en + ": done"] = _es + ": hecho"                 # the lines of the pay history
    ES[_en + ": done (team bonus {%d})" % _n] = _es + ": hecho (bonus de equipo {%d})" % _n
    ES[_en + ": done (daily limit reached: not paid)"] = _es + ": hecho (límite del día alcanzado: sin pago)"
try:
    import evo_i18n
    _add = getattr(evo_i18n, "add", None)
    if callable(_add):
        _add(ES)
except Exception:                  # pragma: no cover - the app without the language file stays English
    pass
