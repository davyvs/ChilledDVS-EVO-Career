"""The first ten minutes of the app (21/12/2026): the guided first day, plain help when something is wrong, the
"Something is wrong" zip (evo_report) and the "what is new" card.

* First day: one taxi, one delivery, one refuel, shown on a small card at the roleplay overlay and by voice. Only for a
  driver the website calls new: no career yet, or private.first_day (evo_firstday). Skip any time; it goes on where it
  stopped (APP_HOME/firstday.json). It only watches: jobs and refills count as always, the server decides the reward.
* Help: health() turns what the app sees into one sentence what is wrong and one what to do.
* What is new: once after an update, never on a first install.
evo_drift makes one AppStart (make) and calls tick() in its loop; every error stays in here."""
import json
import math
import os
import sys
import time

import evo_i18n
import evo_report

STATE_FILE = "firstday.json"
STEPS = ("taxi", "delivery", "fuel")
NEW_XP = 200                       # a first look at a career with this much XP or more is not a first day
CARD_S = 0.25                      # the card is looked at 4 times a second
FACTS_S = 2.0
HOLD_S = 8.0                       # a problem has to stay this long before the card shows it
SHOW_S = 20.0                      # ... and then it shows this long
AGAIN_S = 600.0                    # the same problem again on the card
UNSEEN_S = 180.0                   # on a server this long and the website still does not see you
UNKNOWN_POLL_S = 60.0              # waiting for the first finish: ask the website this often (else every 5 minutes)
NEWS_S = 25.0
PAL = {"bg": "#0a0c11", "line": "#232a35", "fg": "#eef0f3", "muted": "#8d96a3", "accent": "#ffb000", "warn": "#ff8c1a",
       "ok": "#3ddc84"}

# newest first; at most 3 short lines each. A release adds its own row on top.
NEWS = (("7.3", ("New: an Update button in the app window.",
                 "The app gets the new version itself.",)),
        ("7.2.1", ("Jobs are less strict: normal quick driving is fine now.",
                   "All news is in the app window: tab News.",)),
        ("7.2.0", ("New name, new window: ChilledDVS EVO.",
                   "Not on a ChilledDVS server? The app says jobs do not pay there.",)),
        ("7.1.0", ("The map can fill the screen: F7 > Drive > GPS.",
                   "Parking help shows where to stop for a job.",
                   "Your passenger gets in and out, with a sound.")),
        ("7.0.0", ("New: your phone. Press F6 in the game.",
                   "New GPS with a big map: F7 > Drive > GPS.",
                   "Passengers talk now, and you can talk back: F7 > Settings.")),
        ("6.3.0", ("The app speaks Spanish: F7 > Settings > Language.",
                   "Something wrong? F7 > More > Help says what to do.",
                   "New drivers get a guided first day.")),)

TITLES = {"taxi": "Drive one taxi", "delivery": "Bring one delivery", "fuel": "Refuel once"}
ABOUT = {"taxi": "Pick somebody up and bring them where they want to go. Drive softly: a happy passenger gives 5 stars.",
         "delivery": "Pick up a parcel and bring it in time. Fast is fine here, stay on the road.",
         "fuel": "Driving uses fuel. Stop at a fuel station and fill up in the game. A few litres is enough."}
SAY = {"taxi": "Your first day. Step one: drive one taxi. Park, open the menu and press Take this taxi.",
       "delivery": "Well done. Step two: bring one delivery. Park, open the menu and press Take this delivery.",
       "fuel": "Nice. Last step: refuel once. Follow the route to the fuel station and fill the tank.",
       "done": "Your first day is done. The town is yours now."}


# ---------------------------------------------------------------------------------------------------- what is wrong
PROBLEMS = {       # code: (what is wrong, what to do), the most urgent first
    "update": ("This app is too old.", "Download the new one at chilleddvs.com."),
    "fullscreen": ("The app cannot draw over the game.", "Set the game to borderless window in its video settings."),
    "no_game": ("The app sees no car.", "Start AC EVO and get into a car on a ChilledDVS server."),
    "away": ("You are not on our Eifel server.", "Join a ChilledDVS Eifel free roam server in the game."),
    "bad_key": ("Your sign-in does not work any more.", "F7 > Settings > Sign in with Steam."),
    "signed_out": ("You are not signed in, so nothing pays.", "F7 > Settings > Sign in with Steam."),
    "offline": ("Our website does not answer.", "Check your internet. Keep driving: finished jobs are sent later."),
    "site_off": ("The career is off on our website right now.", "Nothing is wrong with your app. Try again later."),
    "map": ("The Eifel map did not load.", "Close the app and start it again."),
    "unseen": ("Our website does not see you on a server.", "Join a server with ChilledDVS in its name. Already there? Wait a minute."),
    "no_career": ("You have no career yet.", "Finish one timed route on the Eifel server. That opens it."),
    "share_off": ("Share my drive is off, so there are no jobs.", "Switch it on in F7 > Settings."),
}
QUIET = ("no_career", "share_off", "no_game")          # on the Help page only: not a fault, or nobody is driving


def health(f):
    """The problems of these facts, most urgent first: [(code, what is wrong, what to do)]. Pure. Facts it does not get
    are no problem: nothing here guesses."""
    bad = set()
    st = f.get("status")
    if f.get("update"):
        bad.add("update")
    if f.get("fullscreen") is True:
        bad.add("fullscreen")
    if f.get("live") is False:
        bad.add("no_game")
    elif f.get("place") == "away":
        bad.add("away")
    elif f.get("place") == "eifel" and f.get("unseen_s", 0) >= UNSEEN_S and st not in ("offline", "slow", "busy"):
        bad.add("unseen")
    if st == "signed_out":
        bad.add("signed_out")
    elif st == "bad_key" or f.get("rp_status") == "bad_key":
        bad.add("bad_key")
    elif st in ("offline", "slow", "busy") or f.get("rp_status") == "offline":
        bad.add("offline")
    elif st == "off" or f.get("rp_status") == "site_off":
        bad.add("site_off")
    elif st == "unknown":
        bad.add("no_career")
    if f.get("map") == "failed":
        bad.add("map")
    if f.get("share") is False:
        bad.add("share_off")
    return [(k,) + v for k, v in PROBLEMS.items() if k in bad]


def exclusive_fullscreen():
    """True while some program has the screen for itself (Direct3D exclusive full screen: no window can be drawn over
    it), False when not, None when Windows does not say."""
    try:
        import ctypes
        v = ctypes.c_int(0)
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(v)) != 0:
            return None
        return v.value == 3                              # QUNS_RUNNING_D3D_FULL_SCREEN
    except Exception:                                    # noqa: BLE001 - not Windows, or an old one
        return None


# ---------------------------------------------------------------------------------------------------- what is new
def ver(v):
    out = []
    for x in str(v or "").split(".")[:4]:
        out.append(int(x) if x.isdigit() else 0)
    return tuple(out + [0] * (4 - len(out)))


def news_for(seen, now_v, news=NEWS):
    """The rows a player who last ran `seen` has not read yet: [(version, lines)], newest first."""
    return [(v, lines) for v, lines in news if ver(seen) < ver(v) <= ver(now_v)]


# ---------------------------------------------------------------------------------------------------- the first day
class FirstDay:
    """The state of one driver's first day: "" (not looked at yet) | "new" | "skipped" | "done" | "old"."""

    def __init__(self, saved=None):
        s = saved if isinstance(saved, dict) else {}
        self.state = s.get("state") if s.get("state") in ("new", "skipped", "done", "old") else ""
        self.steps = {k: s["steps"][k] for k in STEPS if k in s["steps"]} if isinstance(s.get("steps"), dict) else {}
        self.since = s["since"] if isinstance(s.get("since"), (int, float)) else 0.0
        self.told = s.get("told") if isinstance(s.get("told"), str) else ""        # the step the voice already said
        self.server = None                       # private.first_day of the last answer
        self.offered = ()                        # the steps this server has switched on

    def saved(self):
        return {"state": self.state, "steps": dict(self.steps), "since": self.since, "told": self.told}

    def look(self, status, me, now):
        """The website's answer about this driver. -> True when something changed."""
        was = json.dumps(self.saved())
        if status == "unknown":
            if self.state == "":
                self.state, self.since = "new", now
            self.server = None
        elif status == "ok" and isinstance(me, dict) and me.get("known") is True:
            pv = me.get("private") if isinstance(me.get("private"), dict) else {}
            b = self.server = pv.get("first_day") if isinstance(pv.get("first_day"), dict) else None
            xp = pv.get("xp") if isinstance(pv.get("xp"), (int, float)) else 0
            if self.state in ("", "new") and not self.steps and (xp >= NEW_XP or b is None and self.state == ""):
                self.state = "old"               # somebody with a career: never shown
            elif self.state == "" and b is not None:
                self.state, self.since = ("old" if b.get("paid") else "new"), now
            if self.state == "new" and b is not None:
                for k in STEPS:
                    if b.get(k) is True:
                        self.steps.setdefault(k, now)
        return json.dumps(self.saved()) != was

    def did(self, step, now):
        """A step was finished in the app. -> True when it is a new one."""
        if self.state != "new" or step not in STEPS or step in self.steps:
            return False
        self.steps[step] = now
        return True

    def todo(self):
        return [k for k in STEPS if k in self.offered and k not in self.steps]

    def step(self):
        """What is next: "career" (no career yet) | a step | "done" | None (nothing to show)."""
        if self.state != "new" or not self.offered:
            return None
        return (self.todo() or ["done"])[0]

    def reward(self):
        """The money the server still pays when all three are done, or 0 (its part is off)."""
        b = self.server or {}
        r = b.get("reward")
        if b.get("paid") or not all(k in self.steps or k in self.offered for k in STEPS):
            return 0                             # a part is off on the server: all three cannot be done, promise nothing
        return int(r) if isinstance(r, (int, float)) and not isinstance(r, bool) and 0 < r < 1e6 else 0


def names_in(*docs, limit=20000):
    """Driver names in the website's answers (for the scrubber): the texts under keys that hold a driver."""
    keys = {"driver", "driver_name", "by", "from", "opponent", "rival", "holder", "leader", "winner", "target", "persona"}
    lists = {"drivers", "online", "live", "members", "rivals", "backers", "cops", "wanted"}
    out, todo = set(), [(d, False) for d in docs]
    while todo and limit > 0:
        limit -= 1
        x, people = todo.pop()
        if isinstance(x, dict):
            for k, v in x.items():
                if isinstance(v, str):
                    if k in keys or people and k == "name":
                        out.add(v)
                else:
                    todo.append((v, k in lists))
        elif isinstance(x, (list, tuple)):
            for v in x:
                if isinstance(v, str) and people:
                    out.add(v)
                elif isinstance(v, (dict, list, tuple)):
                    todo.append((v, people))
    return {n.strip() for n in out if 2 <= len(n.strip()) <= 60}


# ---------------------------------------------------------------------------------------------------- the app part
class AppStart:
    def __init__(self, c, host, menu=None, rp=None, drag=None, root=None, home=None, clock=time.time, demo=False,
                 fullscreen=exclusive_fullscreen, reveal=None):
        self.c, self.host, self.menu, self.rp, self.drag, self.root = c, host, menu, rp, drag, root
        self.clock, self.demo, self.fullscreen, self.reveal = clock, demo, fullscreen, reveal or _reveal
        self.home = home or getattr(host, "APP_HOME", None)
        self.version = str(getattr(host, "APP_VERSION", ""))
        self.path = None if demo or not self.home else os.path.join(self.home, STATE_FILE)
        self.started = clock()
        self.saved = self._load()
        self.who = self._who()
        dr = self.saved.get("drivers")
        self.day = FirstDay(dr.get(self.who) if isinstance(dr, dict) else None)
        self.problems, self._since, self._shown = [], {}, {}
        self._show = None                        # (code, until) of the problem on the card
        self._facts_at = self._card_at = self._poll_at = -1e9
        self._unseen = None
        self._job_t = self._fuel_t = clock()     # only what is finished from now on counts
        self._menu_was, self._opened_for = "closed", None
        self._done_until = 0.0
        self.last_report = ""
        self.names, self._named = set(), {}
        self.err_at = -1e9
        self.card = None
        self.news = self._news()
        self._news_until = None

    # -- the file
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _save(self):
        if self.path is None:
            return
        dr = self.saved.get("drivers")
        dr = self.saved["drivers"] = dr if isinstance(dr, dict) else {}
        if self.day.state:
            dr[self.who] = self.day.saved()
        try:
            os.makedirs(self.home, exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.saved, f)
            os.replace(self.path + ".tmp", self.path)
        except OSError:
            pass

    def _who(self):
        """The signed-in driver as a fingerprint (never an ID or a name), "" signed out."""
        net = getattr(self.menu, "net", None)
        return str(getattr(net, "ofp", "") or getattr(net, "fp", "") or "")

    def _news(self):
        """What this player has not read yet; the first start ever has no news."""
        if self.path is None:
            return []
        seen = self.saved.get("version")
        if not isinstance(seen, str):
            used = any(os.path.exists(os.path.join(self.home, n)) for n in ("menu_settings.json", "signin.json", "rp_state.json"))
            seen = "0" if used else self.version
        rows = news_for(seen, self.version)
        if not rows and self.saved.get("version") != self.version:
            self.saved["version"] = self.version
            self._save()
        return rows

    def _news_read(self):
        self.news, self._news_until = [], None
        self.saved["version"] = self.version
        self._save()

    # -- the loop
    def tick(self, now, kmh=0.0):
        try:
            self._tick(now, kmh)
        except Exception as e:                   # noqa: BLE001 - never stops the scorer: one line per 10 s
            if now - self.err_at > 10:
                self.err_at = now
                self.host._say(f"\n  [start] error: {e!r}")

    def _tick(self, now, kmh):
        if now - self._card_at < CARD_S:
            return
        self._card_at = now
        ns = self.menu.net.snapshot() if self.menu is not None else {}
        if now - self._facts_at >= FACTS_S:
            self._facts_at = now
            self._look(now, ns)
        self._watch(now)
        self._menu(now)
        self._draw(now, kmh)

    def core(self):
        return getattr(self.rp, "core", None)

    def facts(self, now, ns):
        core, f = self.core(), {"status": ns.get("status")}
        if core is not None:
            gate = getattr(self.rp, "gate", None)
            f.update(live=bool(core.live), update=bool(getattr(core, "update_text", "")), share=bool(core.share),
                     rp_status=(core.net or {}).get("status"), map=core.world_status,
                     place="away" if core.away else getattr(gate, "state", None))
        if self.drag is not None:
            try:
                seen = bool(self.drag.net.snapshot().get("me"))
            except Exception:                    # noqa: BLE001
                seen = True
            if seen or not f.get("live") or f.get("place") != "eifel":
                self._unseen = None
            elif self._unseen is None:
                self._unseen = now
            f["unseen_s"] = 0 if self._unseen is None else now - self._unseen
        f["fullscreen"] = self.fullscreen()
        return f

    def _look(self, now, ns):
        self.problems = health(self.facts(now, ns))
        codes = [p[0] for p in self.problems]
        self._since = {k: self._since.get(k, now) for k in codes}
        if self._show and (self._show[0] not in codes or now >= self._show[1]):
            self._show = None
        if self._show is None:
            for k in codes:
                last = self._shown.get(k, -1e9)
                if k == "away" and last >= self._since[k]:
                    continue                     # driving elsewhere is no fault: said once each time
                if k not in QUIET and now - self._since[k] >= HOLD_S and now - last >= AGAIN_S:
                    self._show, self._shown[k] = (k, now + SHOW_S), now
                    what, todo = PROBLEMS[k]
                    self.host._say(f"\n  [help] {evo_i18n.tr(what)} {evo_i18n.tr(todo)}")
                    break
        core = self.core()
        if core is not None:
            self.day.offered = STEPS if ns.get("status") == "unknown" else \
                tuple(k for k in STEPS if core.on("fuel" if k == "fuel" else "jobs")) if core.can_claim() else ()
        if self.who and self.day.look(ns.get("status"), ns.get("me"), now):
            self._save()
        if self.day.step() is not None:
            if core is not None:
                core._nudged = True              # one voice at a time: the first day says what to do
            net = self.menu.net
            if ns.get("status") == "unknown" and getattr(net, "next_at", 0) - now > UNKNOWN_POLL_S:
                net.next_at = now + UNKNOWN_POLL_S
        self._names(ns)

    def _names(self, ns):
        """Names the log must not keep."""
        core = self.core()
        if isinstance(self.c.get("driver_name"), str):
            self.names |= names_in({"driver": self.c["driver_name"]})
        docs = [ns.get("me")]
        try:
            docs.append(self.drag.net.snapshot() if self.drag is not None else None)
        except Exception:                        # noqa: BLE001
            docs.append(None)
        docs += [getattr(core, k, None) for k in ("others", "wanted_list", "cops")]
        for i, d in enumerate(docs):
            if self._named.get(i) is not d:      # the same answer is not read again every 2 s
                self._named[i] = d
                self.names |= names_in({"live": d} if isinstance(d, list) else d)
        if len(self.names) > 3000:
            self.names = set(sorted(self.names)[:3000])
        if evo_report.LOG is not None:
            evo_report.LOG.names = frozenset(self.names)

    def _watch(self, now):
        """A finished taxi, delivery or refill since the last look."""
        core = self.core()
        if core is None or self.day.state != "new" or self.waiting():
            return
        did = []
        if core.last_job and core.last_job[2] > self._job_t:
            job, res, self._job_t = core.last_job
            if isinstance(res, dict) and res.get("status") == "done" and core.can_claim():
                did.append(job.get("kind"))
        for r in core.refuels[-3:]:
            if r.get("t", 0) > self._fuel_t and not r.get("practice"):
                self._fuel_t = r["t"]
                did.append("fuel")
        if any([self.day.did(k, now) for k in did]):
            self._save()
        step = self.day.step()
        if step is None:
            return
        if step != self.day.told:
            self.day.told = step
            self._say(step)
            if step == "fuel":
                self.route_fuel(quiet=True)
            if step == "done":
                self.day.state, self._done_until = "done", now + SHOW_S
            self._save()
            if self.menu is not None:
                self.menu.redraw(force=True)

    def waiting(self):
        """No career yet: the first timed route comes before the three steps."""
        return self.menu is not None and self.menu.net.snapshot().get("status") == "unknown"

    def _say(self, step):
        v = getattr(self.rp, "voice", None)
        if v is not None and step in SAY:
            v.say(SAY[step], key="firstday-" + step)

    def _menu(self, now):
        """F7 opens on the first-day page, once per step."""
        m = self.menu
        if m is None:
            return
        was, self._menu_was = self._menu_was, m.state
        if m.state == "menu" and was != "menu":
            step = self.day.step()
            key = "career" if step and self.waiting() else step
            core = self.core()
            busy = core is not None and core.run is not None and not core.run.finished
            if key and key != "done" and not busy and self._opened_for != key:
                self._opened_for = key
                m.go("firstday")

    # -- buttons
    def _toast(self, kind, text, s=5.0):
        if self.menu is not None:
            self.menu.toast = (kind, text, self.clock() + s)
            self.menu.redraw(force=True)

    def suggest(self, kind):
        """The open job of this kind that is over soonest: the way to the pickup and the job itself, or None."""
        core = self.core()
        s = core.sample if core is not None else None
        if s is None or not core.board:
            return None
        import evo_rp
        now, done, best = self.clock(), core.done_today(), None
        for j in core.board:
            if j.get("kind") != kind or j.get("id") in done or not core.job_driven(j) or not evo_rp.job_open(j, now, core.rules):
                continue
            p = j["pickup"]
            km = math.hypot(p["x"] - s["x"], p["z"] - s["z"]) / 1000.0 * 1.4 + float(j.get("route_km") or 0)
            if best is None or km < best[0]:
                best = (km, j)
        return best[1] if best else None

    def take(self, kind):
        j = self.suggest(kind)
        if j is None:
            return self._toast("err", "No job here right now: drive a bit and look again.")
        ok, why = self.core().accept(j["id"], self.clock())
        if not ok:
            return self._toast("err", why[:1].upper() + why[1:])
        self.menu.close()

    def route_fuel(self, quiet=False):
        core = self.core()
        st = core.nearest_station() if core is not None else None
        if st is None:
            return None if quiet else self._toast("err", "No fuel station found from here: drive a bit and look again.")
        if quiet and core.gps is not None:
            return None                          # the player's own route stays
        core.set_gps(dict(st, type="fuel"))
        if not quiet:
            self.menu.close()

    def skip(self):
        self.day.state = "skipped"
        self._save()
        self._toast("ok", "First day skipped. F7 > More > Help brings it back.")

    def resume(self):
        self.day.state = "new"
        self._job_t = self._fuel_t = self.clock()
        self._save()
        self.menu.go("firstday")

    def set_voice(self, on):
        self.rp.set_setting("rp_voice", bool(on))
        self.menu.redraw(force=True)

    # -- "Something is wrong"
    def report_text(self, now=None):
        """report.txt: what the app sees, in plain lines (scrubbed again by evo_report)."""
        now = self.clock() if now is None else now
        ns = self.menu.net.snapshot() if self.menu is not None else {}
        core, f = self.core(), self.facts(now, ns)
        out = [f"ChilledDVS EVO app {self.version}", time.strftime("made %Y-%m-%d %H:%M:%S", time.localtime(now)),
               f"running for {int(now - self.started)} s", _system(),
               f"language {evo_i18n.LANG}"]
        if self.root is not None:
            out.append(f"screen {self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}")
        out += ["", "What the app says is wrong:"] + ([f"- {p[0]}: {p[1]} {p[2]}" for p in health(f)] or ["- nothing"])
        out += ["", "What it sees:"] + [f"- {k}: {f[k]}" for k in sorted(f)]
        out.append(f"- website: {ns.get('status')} {ns.get('error') or ''}".rstrip())
        out.append(f"- actions waiting: {len(getattr(getattr(self.menu, 'net', None), 'outbox', None) or ())}")
        if core is not None:
            job = core.job if core.run is not None else None
            out.append(f"- jobs on the board: {len(core.board or ())}, on a job: {job.get('kind') + ' ' + core.run.stage() if job else 'no'}")
        out.append(f"- first day: {self.day.state or 'not looked at'}, done: {', '.join(self.day.steps) or 'none'}")
        return "\n".join(out)

    def make_report(self):
        """The button: the zip in APP_HOME/reports, shown in its folder. Nothing is sent. -> the path or ""."""
        if self.demo or not self.home:
            self._toast("info", "Demo: no file is made.")
            return ""
        self._names(self.menu.net.snapshot() if self.menu is not None else {})
        try:
            self.last_report = evo_report.make_report(self.home, self.report_text(), self.c, evo_report.secrets_of(self.c),
                                                      self.names, self.clock())
        except OSError as e:
            self.host._say(f"\n  [help] report: {e!r}")
            self._toast("err", "The file could not be saved. Is your disk full?")
            return ""
        self.reveal(self.last_report)
        self._toast("ok", "Done. Send us the file that is marked in the folder.", 8.0)
        return self.last_report

    # -- the card on the HUD
    def card_now(self, now, kmh=0.0):
        """What the card shows: (kind, small title, big line, [lines]) or None. Problems first, then the first day, then
        what is new. Pure but for the state above."""
        if self._show:
            what, todo = PROBLEMS[self._show[0]]
            return "warn", "CHECK THIS", what, [todo]
        if now < self._done_until:
            r = self.day.reward()
            return "ok", "YOUR FIRST DAY", "All done!", ([f"Your reward of {r} EUR comes in a few minutes."] if r else []) + \
                ["More jobs: F7 > Drive > Jobs."]
        step = self.day.step()
        if step and step != "done" and not any(p[0] in ("away", "no_game", "signed_out", "bad_key") for p in self.problems):
            key = self.menu.key if self.menu is not None else "F7"
            if self.waiting():
                return "day", "YOUR FIRST DAY", "Finish one timed route", ["Your career opens with it. It takes a few minutes to show here."]
            n = STEPS.index(step) + 1
            return ("day", f"YOUR FIRST DAY · {n} OF {len(STEPS)}", TITLES[step], [self._now_line(step, key)])
        if self.news and (self._news_until is not None or kmh < 5):
            if self._news_until is None:
                self._news_until = now + NEWS_S
            elif now >= self._news_until:
                self._news_read()
                return None
            v, lines = self.news[0]
            return "day", f"NEW IN {v}", "What is new", list(lines)
        return None

    def _now_line(self, step, key):
        core = self.core()
        run = core.run if core is not None else None
        if run is not None and not run.finished:
            t = run.target() or {}
            label = t.get("label") or ""
            if core.job.get("kind") != step:
                return "Finish the job you have first."
            if run.next == 0:
                return f"Drive to {label} and stop there."
            return f"Bring the passenger to {label}. Drive softly." if step == "taxi" else f"Bring it to {label} and stop there."
        if step == "fuel":
            return "Follow the route to the fuel station and fill the tank." if core is not None and core.gps is not None \
                else f"Park, press {key} and pick Route to a fuel station."
        if core is not None and core.last_job and core.last_job[0].get("kind") == step and core.last_job[1].get("status") != "done":
            return f"That one did not work out. Park, press {key} and take another."
        return f"Park, press {key} and pick Take this {step}."

    def _draw(self, now, kmh):
        if self.root is None:
            return
        v = self.card_now(now, kmh) if self.menu is None or self.menu.state != "menu" else None
        if v is None:
            if self.card is not None:
                self.card.hide()
            return
        if self.card is None:
            self.card = Card(self.root, self.host)
        self.card.show(v, self._rp_rect(), self.c)

    def _rp_rect(self):
        hud = getattr(self.rp, "hud", None)
        try:
            return hud.rect() if hud is not None else None
        except Exception:                        # noqa: BLE001
            return None

    def rect(self):
        """The roleplay overlay and this card as one box: the F7 small card keeps off both."""
        a, b = self._rp_rect(), self.card.rect() if self.card is not None else None
        if a is None or b is None:
            return a or b
        x, y = min(a[0], b[0]), min(a[1], b[1])
        return x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y


def _system():
    """Windows and Python version (platform.version() would start a cmd window)."""
    w = getattr(sys, "getwindowsversion", lambda: None)()
    return (f"Windows {w.major}.{w.minor}.{w.build}" if w else sys.platform) + ", Python " + sys.version.split()[0]


def _reveal(path):
    """The folder with the file marked (only after the player pressed the button)."""
    try:
        import subprocess
        subprocess.Popen(f'explorer /select,"{path}"')
    except Exception:                            # noqa: BLE001
        pass


class Card:
    """A small click-through window under (or over) the roleplay overlay, as wide as it: never in the middle half of
    the screen, where the HUD bar is."""

    def __init__(self, root, host, screen=None):
        import tkinter as tk
        import tkinter.font as tkfont
        self.host, self._font = host, tkfont.Font
        self.sw, self.sh = screen or (root.winfo_screenwidth(), root.winfo_screenheight())
        fam = set(tkfont.families(root))
        self.fam = "Bahnschrift" if "Bahnschrift" in fam else "Segoe UI" if "Segoe UI" in fam else "Arial"
        self.root, self.win = root, tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.cv = tk.Canvas(self.win, bg=PAL["bg"], highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.shown, self.geo, self.key = False, (0, 0, 0, 0), None

    def lines(self, text, font, w, most):
        out, cur = [], ""
        for word in text.split():
            t = (cur + " " + word).strip()
            if cur and font.measure(t) > w:
                out.append(cur)
                cur = word
            else:
                cur = t
        out.append(cur)
        if len(out) > most:
            out = out[:most]
            while out[-1] and font.measure(out[-1] + "…") > w:
                out[-1] = out[-1][:-1]
            out[-1] += "…"
        return out

    def show(self, v, rp=None, c=None):
        kind, small, big, rows = v
        key = (v[:3], tuple(rows), rp, evo_i18n.LANG)
        if key != self.key:
            self.key = key
            self._paint(kind, small, big, rows, rp, c or {})
        if not self.shown:
            self.shown = True
            self.win.deiconify()
            self.win.update_idletasks()
            try:
                self.host._click_through(self.win)
            except Exception:                    # noqa: BLE001
                pass
        self.win.lift()

    def _paint(self, kind, small, big, rows, rp, c):
        k = max(0.62, min(1.5, self.sh / 1080.0))
        px = lambda n: max(10, int(round(n * k)))                                                   # noqa: E731
        f1, f2, f3 = (self._font(root=self.root, family=self.fam, size=-px(s), weight=w)
                      for s, w in ((12, "bold"), (19, "bold"), (15, "normal")))
        self.fonts = (f1, f2, f3)                                    # Tk drops a font nobody holds
        mg = max(6, int(12 * k))
        W = min(int(self.sw * 0.25) - mg, rp[2] if rp else int(400 * k))
        W = max(W, min(int(240 * k), int(self.sw * 0.25) - mg))
        pad, y, cv = int(12 * k), int(9 * k), self.cv
        cv.delete("all")
        col = {"warn": PAL["warn"], "ok": PAL["ok"]}.get(kind, PAL["accent"])
        for text, f, fill, most in [(small, f1, col, 1), (big, f2, PAL["fg"], 2)] + [(r, f3, "#c9ced6", 3) for r in rows[:3]]:
            for ln in self.lines(evo_i18n.tr(text), f, W - 2 * pad - 4, most):
                cv.create_text(pad + 4, y, text=ln, font=f, fill=fill, anchor="nw")
                y += f.metrics("linespace")
            y += int(3 * k)
        H = y + int(7 * k)
        cv.create_rectangle(0, 0, W - 1, H - 1, outline=PAL["line"])
        cv.create_rectangle(0, 0, max(2, int(4 * k)), H, fill=col, outline="")
        if rp:
            x, gap = rp[0], max(4, int(6 * k))
            if x + rp[2] / 2.0 >= self.sw / 2.0:
                x = rp[0] + rp[2] - W
            y = rp[1] + rp[3] + gap
            if rp[1] + rp[3] / 2.0 >= self.sh / 2.0 or y + H > self.sh:
                y = rp[1] - gap - H
        else:
            corner = str(c.get("rp_hud_corner") or "top-left")
            x = mg if corner.endswith("left") else self.sw - mg - W
            y = mg if corner.startswith("top") else self.sh - mg - H
        self.geo = (int(x), max(0, int(y)), W, H)
        cv.configure(width=W, height=H)
        self.win.geometry(f"{W}x{H}+{self.geo[0]}+{self.geo[1]}")

    def hide(self):
        if self.shown:
            self.shown = False
            self.win.withdraw()

    def rect(self):
        return self.geo if self.shown else None


# ---------------------------------------------------------------------------------------------------- the F7 pages
def draw(ui, d, scr, st):
    """F7 > More > Help and the first-day page, with the menu's own helpers. st None (a demo menu): made on the spot."""
    mode = ui.mode
    if st is None:
        st = getattr(mode, "_start_demo", None)
        if st is None:
            st = mode._start_demo = AppStart(mode.c, sys.modules[type(mode).__module__], menu=mode, demo=True, fullscreen=lambda: False)
            st.problems = health({"status": mode.net.snapshot().get("status")})
    (_first_day if scr == "firstday" else _help)(ui, st)


def _help(ui, st):
    P, p, x, y, w = ui.pal, ui.paint, ui.CX, ui.CY, ui.CW
    lw, rw = 600, w - 612
    rows = st.problems[:5]
    if not rows:
        ui.card(x, y, lw, 84, accent=True)
        p.text(x + 18, y + 14, "EVERYTHING WORKS", ui.COND, 24, P["money"])
        p.text(x + 18, y + 50, "The game, our server and the website all answer.", ui.TEXT, 14, P["muted"], maxw=lw - 36)
    for i, (_code, what, todo) in enumerate(rows):
        ty = y + i * 96
        ui.card(x, ty, lw, 84)
        p.rect(x, ty, 4, 84, P["warn"])
        p.text(x + 18, ty + 14, what, ui.HEAD, 16, P["fg"], maxw=lw - 36)
        p.text(x + 18, ty + 46, todo, ui.TEXT, 14, "#c9ced6", maxw=lw - 36)
    fy = y + 500
    if st.day.state in ("new", "skipped") and st.rp is not None:
        ui.card(x, fy, lw, 84)
        p.text(x + 18, fy + 16, "YOUR FIRST DAY", ui.COND, 22, P["fg"])
        p.text(x + 18, fy + 48, "One taxi, one delivery, one refuel.", ui.TEXT, 14, P["muted"], maxw=lw - 240)
        p.button(x + lw - 200, fy + 23, 182, 38, "Go on" if st.day.state == "new" else "Start again",
                 (lambda: st.menu.go("firstday")) if st.day.state == "new" else st.resume, "primary", 13)
    rx = x + lw + 12
    ui.card(rx, y, rw, 262, accent=True)
    p.text(rx + 18, y + 16, "SOMETHING IS WRONG?", ui.COND, 24, P["fg"], maxw=rw - 36)
    p.wrap(rx + 18, y + 54, "This button makes one file that shows us what happened. Your sign-in, IDs and driver names are taken out.",
           ui.TEXT, 14, "#c9ced6", rw - 36, 4)
    p.button(rx + 18, y + 142, rw - 36, 42, "Something is wrong", st.make_report, "primary", 14)
    p.wrap(rx + 18, y + 198, "Nothing is sent by itself: you give us the file on Discord.", ui.TEXT, 13, P["muted"], rw - 36, 2)
    ny = y + 274
    ui.card(rx, ny, rw, 310)
    v, lines = NEWS[0]
    p.text(rx + 18, ny + 16, "WHAT IS NEW", ui.COND, 24, P["fg"], maxw=rw - 36)
    p.text(rx + 18, ny + 50, f"Version {v}", ui.TEXT, 13, P["muted"])
    ly = ny + 78
    for ln in lines[:4]:
        ly += p.wrap(rx + 18, ly, ln, ui.TEXT, 14, "#c9ced6", rw - 36, 3) + 10


def _first_day(ui, st):
    P, p, x, y, w = ui.pal, ui.paint, ui.CX, ui.CY, ui.CW
    day, step, waiting = st.day, st.day.step(), st.waiting()
    ui.card(x, y, w, 92, accent=True)
    r = day.reward()
    if day.state != "new" or not step:
        head, line = ("FIRST DAY DONE", "More jobs are in F7 > Drive > Jobs.") if day.state == "done" else \
            ("YOUR FIRST DAY", "One taxi, one delivery, one refuel. It is for new drivers.")
    elif waiting:
        head, line = "FIRST: FINISH ONE TIMED ROUTE", "That opens your career. Then come back here for the first jobs."
    else:
        head = "YOUR FIRST DAY"
        line = f"Three small things, and you know how it all works. Reward: {r} EUR, once." if r else \
            "Three small things, and you know how it all works."
    p.text(x + 18, y + 14, head, ui.COND, 28, P["fg"], maxw=w - 36)
    p.text(x + 18, y + 56, line, ui.TEXT, 14.5, "#c9ced6", maxw=w - 36)
    tw, ty = (w - 24) / 3.0, y + 104
    core = st.core()
    busy = core is not None and core.run is not None and not core.run.finished
    for i, k in enumerate(STEPS):
        tx = x + i * (tw + 12)
        mine = k == step and not waiting
        done = k in day.steps
        ui.card(tx, ty, tw, 330, accent=mine)
        p.text(tx + 18, ty + 16, f"{i + 1}", ui.COND, 46, P["money"] if done else P["accent"] if mine else P["muted"])
        if done:
            p.pill(tx + tw - 14, ty + 34, "done", "ok", 11, anchor="e")
        p.text(tx + 18, ty + 80, TITLES[k].upper(), ui.COND, 24, P["fg"] if mine or done else P["muted"], maxw=tw - 36)
        p.wrap(tx + 18, ty + 118, ABOUT[k], ui.TEXT, 14, "#c9ced6" if mine else P["muted"], tw - 36, 5)
        if not mine:
            continue
        if busy:
            p.wrap(tx + 18, ty + 254, st._now_line(k, st.menu.key), ui.TEXT, 13.5, P["accent"], tw - 36, 3)
        elif k == "fuel":
            p.button(tx + 18, ty + 272, tw - 36, 42, "Route to a fuel station", st.route_fuel, "primary", 13)
        else:
            j = st.suggest(k)
            if j is not None:
                p.text(tx + 18, ty + 244, f"{j['pickup'].get('label') or ''} · {float(j.get('route_km') or 0):.1f} km", ui.TEXT, 13,
                       P["accent"], maxw=tw - 36)
            p.button(tx + 18, ty + 272, tw - 36, 42, "Take this taxi" if k == "taxi" else "Take this delivery",
                     lambda k=k: st.take(k), "primary", 13, enabled=j is not None)
    by = ty + 342
    ui.card(x, by, w, 72)
    voice = getattr(st.rp, "voice", None)
    if voice is not None:
        ui.toggle(x + 18, by + 25, bool(voice.enabled), lambda: st.set_voice(not voice.enabled))
        p.text(x + 78, by + 36, "A voice tells you what to do and where to turn", ui.TEXT, 14, P["fg"], anchor="w", maxw=w - 78 - 240)
    if day.state == "new":
        p.button(x + w - 200, by + 17, 182, 38, "Skip my first day", st.skip, "ghost", 12.5)
    elif day.state == "skipped":
        p.button(x + w - 200, by + 17, 182, 38, "Start again", st.resume, "primary", 13)


# ---------------------------------------------------------------------------------------------------- hooks of evo_drift
def make(c, host, menu=None, rp=None, drag=None, root=None):
    """run_live: the AppStart, wired to the menu, or None (menu off: there is nowhere to show it). Never raises."""
    try:
        if evo_report.LOG is not None:
            evo_report.LOG.secrets = evo_report.secrets_of(c)
        if menu is None:
            return None
        st = menu.start = AppStart(c, host, menu, rp, drag, root)
        if rp is not None:
            rp.hud_rect = st.rect                # the F7 small card (MenuMode.rp_rect) keeps off my card too
        return st
    except Exception as e:                       # noqa: BLE001
        host._say(f"first day and help disabled: {e!r}")
        return None


def report_only(host, c=None):
    """--report: the zip without the game or a window (the app does not even start). -> its path."""
    c = c or {}
    text = f"ChilledDVS EVO app {getattr(host, 'APP_VERSION', '')}\nmade with --report, the app was not running\n" + _system()
    try:
        path = evo_report.make_report(host.APP_HOME, text, c, evo_report.secrets_of(c), names_in({"driver": c.get("driver_name")}))
    except OSError:
        host._say(evo_i18n.tr("The file could not be saved. Is your disk full?"))
        return ""
    host._say(f"Saved: {path}")
    host._say("Send this file to us on Discord. Nothing was sent by itself.")
    return path


# ---------------------------------------------------------------------------------------------------- Spanish
ES = {
    "Help": "Ayuda", "Your first day": "Tu primer día",
    "New: an Update button in the app window.": "Nuevo: bot\u00f3n Actualizar en la ventana de la app.",
    "The app gets the new version itself.": "La app descarga sola la nueva versi\u00f3n.",
    "Jobs are less strict: normal quick driving is fine now.":
        "Trabajos menos estrictos: ya puedes conducir r\u00e1pido normal.",
    "All news is in the app window: tab News.": "Todo en la ventana de la app: Novedades.",
    "New name, new window: ChilledDVS EVO.": "Nombre nuevo, ventana nueva: ChilledDVS EVO.",
    "Not on a ChilledDVS server? The app says jobs do not pay there.":
        "\u00bfNo est\u00e1s en un servidor ChilledDVS? La app avisa de que all\u00ed no se cobra.",
    "The map can fill the screen: F7 > Drive > GPS.": "El mapa a pantalla completa: F7 > Conducir > GPS.",
    "Parking help shows where to stop for a job.": "La ayuda de aparcamiento te dice dónde parar.",
    "Your passenger gets in and out, with a sound.": "Tu pasajero sube y baja del coche, con sonido.",
    "New: your phone. Press F6 in the game.": "Nuevo: tu móvil. Pulsa F6 en el juego.",
      "New GPS with a big map: F7 > Drive > GPS.": "Nuevo GPS con un mapa grande: F7 > Conducir > GPS.",
      "Passengers talk now, and you can talk back: F7 > Settings.":
          "Los pasajeros hablan, y tú puedes contestar: F7 > Ajustes.",
      "The app speaks Spanish: F7 > Settings > Language.": "La app habla español: F7 > Ajustes > Idioma.",
    "Something wrong? F7 > More > Help says what to do.": "¿Algo va mal? F7 > Más > Ayuda te dice qué hacer.",
    "New drivers get a guided first day.": "Los pilotos nuevos tienen un primer día guiado.",
    "Drive one taxi": "Haz un taxi", "Bring one delivery": "Haz un reparto", "Refuel once": "Reposta una vez",
    ABOUT["taxi"]: "Recoge a alguien y llévalo a su destino. Conduce suave: un pasajero contento da 5 estrellas.",
    ABOUT["delivery"]: "Recoge un paquete y llévalo a tiempo. Puedes ir rápido, pero no te salgas.",
    ABOUT["fuel"]: "Conducir gasta gasolina. Para en una gasolinera y reposta en el juego. Unos litros bastan.",
    SAY["taxi"]: "Tu primer día. Paso uno: haz un taxi. Aparca, abre el menú y pulsa Coger este taxi.",
    SAY["delivery"]: "Bien hecho. Paso dos: haz un reparto. Aparca, abre el menú y pulsa Coger este reparto.",
    SAY["fuel"]: "Genial. Último paso: reposta una vez. Sigue la ruta a la gasolinera y llena el depósito.",
    SAY["done"]: "Tu primer día está hecho. Ahora el pueblo es tuyo.",
    "This app is too old.": "Esta app es muy antigua.",
    "Download the new one at chilleddvs.com.": "Descarga la nueva en chilleddvs.com.",
    "The app cannot draw over the game.": "La app no puede verse sobre el juego.",
    "Set the game to borderless window in its video settings.": "Pon el juego en ventana sin bordes en sus ajustes de vídeo.",
    "The app sees no car.": "La app no ve ningún coche.",
    "Start AC EVO and get into a car on a ChilledDVS server.": "Abre AC EVO y súbete a un coche en un servidor ChilledDVS.",
    "You are not on our Eifel server.": "No estás en nuestro servidor Eifel.",
    "Join a ChilledDVS Eifel free roam server in the game.": "Entra en el juego en un servidor ChilledDVS Eifel free roam.",
    "Your sign-in does not work any more.": "Tu sesión ya no funciona.",
    "F7 > Settings > Sign in with Steam.": "F7 > Ajustes > Iniciar sesión con Steam.",
    "You are not signed in, so nothing pays.": "No has iniciado sesión: nada te paga.",
    "Our website does not answer.": "Nuestra web no responde.",
    "Check your internet. Keep driving: finished jobs are sent later.": "Revisa tu internet. Sigue conduciendo: los trabajos se envían luego.",
    "The career is off on our website right now.": "La carrera está apagada ahora en nuestra web.",
    "Nothing is wrong with your app. Try again later.": "Tu app está bien. Prueba más tarde.",
    "The Eifel map did not load.": "El mapa del Eifel no se cargó.",
    "Close the app and start it again.": "Cierra la app y ábrela otra vez.",
    "Our website does not see you on a server.": "Nuestra web no te ve en un servidor.",
    PROBLEMS["unseen"][1]: "Entra en un servidor con ChilledDVS en el nombre. ¿Ya estás? Espera un minuto.",
    "You have no career yet.": "Aún no tienes carrera.",
    "Finish one timed route on the Eifel server. That opens it.": "Termina una ruta cronometrada en el servidor del Eifel. Así se abre.",
    "Share my drive is off, so there are no jobs.": "Compartir mi conducción está apagado: no hay trabajos.",
    "Switch it on in F7 > Settings.": "Enciéndelo en F7 > Ajustes.",
    "CHECK THIS": "MIRA ESTO", "YOUR FIRST DAY": "TU PRIMER DÍA", "YOUR FIRST DAY · {0} OF {1}": "TU PRIMER DÍA · {0} DE {1}",
    "All done!": "¡Todo hecho!", "Your reward of {0} EUR comes in a few minutes.": "Tu premio de {0} EUR llega en unos minutos.",
    "More jobs: F7 > Drive > Jobs.": "Más trabajos: F7 > Conducir > Trabajos.",
    "Finish one timed route": "Termina una ruta cronometrada",
    "Your career opens with it. It takes a few minutes to show here.": "Con ella se abre tu carrera. Tarda unos minutos en verse aquí.",
    "NEW IN {0}": "NUEVO EN {0}", "What is new": "Novedades", "WHAT IS NEW": "NOVEDADES", "Version {0}": "Versión {0}",
    "Finish the job you have first.": "Termina primero el trabajo que tienes.",
    "Drive to {0} and stop there.": "Ve a {0} y para allí.",
    "Bring the passenger to {0}. Drive softly.": "Lleva al pasajero a {0}. Conduce suave.",
    "Bring it to {0} and stop there.": "Llévalo a {0} y para allí.",
    "Follow the route to the fuel station and fill the tank.": "Sigue la ruta a la gasolinera y llena el depósito.",
    "Park, press {0} and pick Route to a fuel station.": "Aparca, pulsa {0} y elige Ruta a una gasolinera.",
    "That one did not work out. Park, press {0} and take another.": "Ese no salió bien. Aparca, pulsa {0} y coge otro.",
    "Park, press {0} and pick Take this taxi.": "Aparca, pulsa {0} y elige Coger este taxi.",
    "Park, press {0} and pick Take this delivery.": "Aparca, pulsa {0} y elige Coger este reparto.",
    "No job here right now: drive a bit and look again.": "Ahora no hay trabajo aquí: conduce un poco y mira otra vez.",
    "No fuel station found from here: drive a bit and look again.": "No hay gasolinera cerca: conduce un poco y mira otra vez.",
    "First day skipped. F7 > More > Help brings it back.": "Primer día saltado. F7 > Más > Ayuda lo recupera.",
    "Demo: no file is made.": "Demo: no se crea ningún archivo.",
    "The file could not be saved. Is your disk full?": "No se pudo guardar el archivo. ¿Disco lleno?",
    "Done. Send us the file that is marked in the folder.": "Listo. Envíanos el archivo marcado en la carpeta.",
    "EVERYTHING WORKS": "TODO FUNCIONA",
    "The game, our server and the website all answer.": "El juego, nuestro servidor y la web responden.",
    "One taxi, one delivery, one refuel.": "Un taxi, un reparto y repostar.",
    "Go on": "Seguir", "Start again": "Empezar otra vez",
    "SOMETHING IS WRONG?": "¿ALGO VA MAL?", "Something is wrong": "Algo va mal",
    "This button makes one file that shows us what happened. Your sign-in, IDs and driver names are taken out.":
        "Este botón crea un archivo que nos muestra qué pasó. Quita tu sesión, tus ID y los nombres de pilotos.",
    "Nothing is sent by itself: you give us the file on Discord.": "No se envía nada solo: tú nos das el archivo en Discord.",
    "FIRST DAY DONE": "PRIMER DÍA HECHO", "More jobs are in F7 > Drive > Jobs.": "Más trabajos en F7 > Conducir > Trabajos.",
    "One taxi, one delivery, one refuel. It is for new drivers.": "Un taxi, un reparto y repostar. Es para pilotos nuevos.",
    "FIRST: FINISH ONE TIMED ROUTE": "PRIMERO: TERMINA UNA RUTA CRONOMETRADA",
    "That opens your career. Then come back here for the first jobs.": "Así se abre tu carrera. Luego vuelve aquí para los primeros trabajos.",
    "Three small things, and you know how it all works. Reward: {0} EUR, once.": "Tres cosas pequeñas y ya sabes cómo va todo. Premio: {0} EUR, una vez.",
    "Three small things, and you know how it all works.": "Tres cosas pequeñas y ya sabes cómo va todo.",
    "Take this taxi": "Coger este taxi", "Take this delivery": "Coger este reparto", "Route to a fuel station": "Ruta a una gasolinera",
    "A voice tells you what to do and where to turn": "Una voz te dice qué hacer y dónde girar",
    "Skip my first day": "Saltar mi primer día",
    "first day done: taxi, delivery and fuel": "primer día hecho: taxi, reparto y gasolina", "First day": "Primer día",
    "What is wrong, what to do, what is new": "Qué va mal, qué hacer, novedades",
    "Still waiting for AC EVO. Start the game and get into a car: this goes on by itself.":
        "Sigo esperando a AC EVO. Abre el juego y súbete a un coche: esto sigue solo.",
}


def _spanish():
    """ES into evo_i18n: add() where it exists, else through the big table before it is read."""
    add = getattr(evo_i18n, "add", None)
    if callable(add):
        return add(ES)
    try:
        import evo_i18n_es
    except ImportError:
        return None
    for en, es in ES.items():
        evo_i18n_es.TABLE["templates" if "{0}" in en else "exact"].setdefault(en, es)
    if evo_i18n._EXACT:                          # the table was read before this module came in
        evo_i18n.load(evo_i18n_es.TABLE)
    return None


_spanish()
