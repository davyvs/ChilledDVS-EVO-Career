"""The phone of the ChilledDVS EVO app: the F7 menu's data and actions as a small phone at the side of the game.

Apps: Jobs, Map, Garage, Bank, Shop, Police, Crew, Messages, Settings. It works with the mouse, with the phone key
(F6; Settings changes it), with the keyboard while parked, and with wheel or controller buttons (evo_pad). F7 stays the big
menu; pages with much to read or to type have a "in F7" row. Something you cannot do now is greyed with a lock
and says why. What costs or moves money shows the same confirm box as F7 (evo_drift.confirm_for), goes through the
same MenuNet.act, and only while the car stands still; the website and the career check everything again.

While you drive the phone never takes the keyboard from the game. It is one small window, drawn only when something
on it changed (bench_phone.py measures it); closed it costs a few checks per loop. The app never sends the game a key.
Settings live in APP_HOME/phone.json. Other modules can add rows: evo_phone.add_rows("jobs", fn), fn(phone) -> [row(...)].
"""
import collections
import ctypes
import math
import os
import time

import evo_cards
import evo_pad
import evo_rp as R

W, H = 340, 640                                # design px
AREA_Y, AREA_H = 92, 474                       # the list
KEYS = ("F6", "F5", "F4", "F3", "F2", "F11", "off")
SIDES = ("auto", "right", "left")
VIEW_S = 0.5                                   # an open phone looks for new data twice a second
HOLD_S = 0.35                                  # the quick wheel opens after this long
DOUBLE_S = 0.5                                 # a confirm box takes no OK this soon (a bounced button)
TOAST_S = 4.0
LOG_MAX = 40
TIP_AFTER_S = 25.0
STOP = "Stop the car first"
DEFAULTS = {"key": "F6", "side": "auto", "text": 100, "quick": False, "by": "all", "binds": {}, "layouts": {}, "told": False}
# id, name, Segoe MDL2 icon, letter without that font, colour
APPS = (("jobs", "Jobs", "\ue821", "J", "#c98a12"), ("map", "Map", "\ue707", "M", "#2f7fd6"),
        ("garage", "Garage", "\ue804", "G", "#5f6b7a"), ("bank", "Bank", "\ue8c7", "B", "#27955b"),
        ("shop", "Shop", "\ue719", "S", "#8a55c7"), ("police", "Police", "\uea18", "P", "#3058c9"),
        ("crew", "Crew", "\ue716", "C", "#c2563a"), ("messages", "Messages", "\ue8bd", "@", "#1d9a9a"),
        ("settings", "Settings", "\ue713", "*", "#4a525e"))
# the quick wheel, clockwise from the top: id, name, icon, letter
QUICK = (("jobs", "Jobs", "\ue821", "J"), ("fuel", "Nearest fuel", "\ue945", "F"), ("map", "Map", "\ue707", "M"),
         ("messages", "Messages", "\ue8bd", "@"), ("bank", "Bank", "\ue8c7", "B"), ("crew", "Crew", "\ue716", "C"),
         ("police", "Police", "\uea18", "P"), ("clear", "Clear route", "\ue711", "x"))
EXTRA = {}                                     # page id -> [fn(phone) -> rows], see add_rows


def add_rows(page, fn):
    """Another module's rows at the end of a phone page ("jobs", "police", ...)."""
    EXTRA.setdefault(page, []).append(fn)


def row(text, sub="", right="", go=None, do=None, val=None, why="", park=False, on=None, col="", bar=None, head=False,
        bad=False, note=False):
    """One line of a page. go: a page id; do(): an action; val(+1 / -1): a setting. why: locked, and this is the reason.
    park: only while the car stands still. on: a switch. bar: 0..1. note: a long text."""
    return {"text": text, "sub": sub, "right": right, "go": go, "do": do, "val": val, "why": why, "park": park, "on": on,
            "col": col, "bar": bar, "head": head, "bad": bad, "note": note}


def clean(v):
    """phone.json with junk out and the defaults in."""
    v = v if isinstance(v, dict) else {}
    out = dict(DEFAULTS, binds=evo_pad.clean_binds(v.get("binds")), layouts=evo_cards.clean_layouts(v.get("layouts")))
    for k, ok in (("key", KEYS), ("side", SIDES), ("text", evo_cards.TEXT_STEPS), ("by", evo_cards.BY)):
        if type(v.get(k)) is type(DEFAULTS[k]) and v[k] in ok:
            out[k] = v[k]
    for k in ("quick", "told"):
        out[k] = v.get(k) is True
    return out


def step(options, cur, delta):
    i = options.index(cur) if cur in options else 0
    return options[(i + delta) % len(options)]


def job_lock(core, job, now):
    """Why this job cannot start now ("" = it can): RPCore.accept's own checks, before the press."""
    if core.world is None:
        return "The map is still loading"
    if core.away:
        return "Only on the ChilledDVS Eifel free roam"
    if core.run is not None and not core.run.finished:
        return "Finish or cancel your job first"
    if core.course_run is not None or core.course_armed:
        return "Finish or cancel the licence course first"
    if core.locked():
        return "Your licence is suspended: pass the course first"
    if job["id"] in core.done_today():
        return "Done today"
    if not R.job_open(job, now, core.rules):
        return "Only at night: 20:00 to 06:00" if job.get("night") else "Only by day: 06:00 to 20:00"
    if job.get("kind") == "convoy" and not R.valid_group_code(core.group):
        return "Make or join a convoy code first"
    return ""


def make_key(host, key):
    """The phone key on a thread of its own, as the F7 key; close() gives the key back. None for "off"."""
    if key not in host.VK_CODES:
        return None

    class PhoneKey(host.MenuHotkey):
        HOTKEY_ID = 0x4538
        tid = 0

        def _run(self):
            self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
            super()._run()

        def down(self):
            return host._key_is_down(self.vk)

        def close(self):
            if self.tid and self.mode == "hotkey":
                ctypes.windll.user32.PostThreadMessageW(self.tid, 0x12, 0, 0)          # WM_QUIT
    return PhoneKey(key)


def free_key(ph):
    """-> (the keys the phone can have, its key now). A key another part of the app has ("..._key" in the settings: "F9", or
    "k:120" by its Windows number) is not one of them: one press must not do two things."""
    names = {f"k:{vk}": name for name, vk in ph.host.VK_CODES.items()}
    used = {ph.mode.key} | {names.get(v, v.upper()) for k, v in ph.c.items() if str(k).endswith("_key") and isinstance(v, str)}
    keys = [k for k in KEYS if k not in used]              # "off" is always left
    return keys, ph.st["key"] if ph.st["key"] in keys else keys[0]


def _spanish():
    """ES into the app's Spanish: evo_i18n.add() where it is there, else into its table before it loads."""
    try:
        import evo_i18n
        fn = getattr(evo_i18n, "add", None)
        if callable(fn):
            return fn(ES)
        import evo_i18n_es
        for en, es in ES.items():
            evo_i18n_es.TABLE["templates" if "{0}" in en else "exact"].setdefault(en, es)
        if evo_i18n._EXACT:
            evo_i18n.load(evo_i18n_es.TABLE)
    except Exception:
        pass


def make(c, host, menu, rp=None):
    _spanish()
    path = None if menu.demo else os.path.join(host.APP_HOME, "phone.json")
    ph = Phone(c, host, menu, rp, path)
    root = menu._ui().root                      # the Tk root F7 draws on
    ph.ui = PhoneUI(ph, root)
    ph.cards = evo_cards.Cards(host, c, ph.st, ph.save, root, menu, lambda: ph.rp, ph.clock)
    ph.st["key"] = free_key(ph)[1]
    ph.key = make_key(host, ph.st["key"])
    ph.watch()
    host.on_exit(ph.close)
    host._say("PHONE ON: " + (f"{ph.st['key']} opens it, also while driving. " if ph.key else "its key is off. ")
              + "Its Settings pick your wheel buttons, the text size and where the HUD cards sit.")
    return ph


# ------------------------------------------------------------------------------------------------ the phone
class Phone:
    """What the phone shows and does. mode: MenuMode (data, net, F7); rp: RPMode or None. No Tk in here: ui has show / hide /
    draw(view), so the tests run without a window."""

    def __init__(self, c, host, mode, rp=None, path=None, pads=None, ui=None, clock=None):
        self.c, self.host, self.mode, self.rp, self.path = c, host, mode, rp, path
        self.st = clean(host.load_json_safe(path, {}) if path else {})
        self.pads = pads if pads is not None else evo_pad.PadReader()
        self.pads.binds = self.st["binds"]
        self.clock = clock or mode.clock
        self.ui, self.cards, self.key = ui, None, None
        self.open_, self.wheel = False, None               # wheel: the quick wheel on screen
        self.stack, self.sel = ["home"], {"home": 1}       # page ids; the chosen line per page
        self.box, self.box_at = None, 0.0
        self.toast, self._mode_toast = None, None
        self.log = collections.deque(maxlen=LOG_MAX)       # (time, kind, text): the Messages app
        self.read_at = self.start = self.clock()
        self.moving, self.prev, self.focus = False, 0, False
        self.dirty, self.seen, self.view_at, self._err_at = True, None, 0.0, 0.0
        self._press = None                                 # (when, "key" | "pad"): held for the quick wheel
        self._near = {}
        self._undo, self._shown = [], None                 # _shown: (page, the lines' texts) as last built

    @property
    def core(self):
        return getattr(self.rp, "core", None)

    def money(self, n):
        return self.host.fmt_money(self.mode.data()["currency"], n)

    # -- settings
    def save(self):
        if self.path and not self.host.write_menu_settings(self.st, self.path):
            self.say("err", "Could not save the setting: it is back to before at the next start")

    def set(self, key, value):
        self.st[key] = value
        if key == "key":
            if self.key is not None:
                self.key.close()
            self.key = make_key(self.host, value)
        if self.cards is not None:
            self.cards.at = 0.0
        self.save()
        self.dirty = True

    # -- messages
    def say(self, kind, text, seconds=TOAST_S):
        self.toast, self.dirty = (kind, str(text), self.clock() + seconds), True

    def note(self, kind, text):
        """A message of the app (roleplay, toasts, answers of the website): kept for Messages, shown while open."""
        if self.log and self.log[-1][2] == text and self.clock() - self.log[-1][0] < 5:
            return
        self.log.append((self.clock(), kind, str(text)[:200]))
        if self.open_:
            self.say(kind, text)

    def watch(self):
        """Listen to the roleplay's and the app's toasts (close() undoes it)."""
        for obj, name, pick in ((self.core, "toast", lambda a, r: True), (self.host.TOASTS, "push", lambda a, r: r is True)):
            orig = getattr(obj, name, None)
            if orig is None:
                continue

            def heard(*a, _o=orig, _p=pick, **kw):
                r = _o(*a, **kw)
                if len(a) >= 2 and _p(a, r):
                    self.note(a[0], a[1])
                return r
            setattr(obj, name, heard)
            self._undo.append((obj, name))

    def unread(self):
        d = self.mode.data()
        new = sum(1 for t, _k, _x in tuple(self.log) if t > self.read_at)
        ch = (d.get("challenges") or {}).get("invites") or []
        cr = d["crew"]
        return new + len(d["offers"]) + len(ch) + (len(cr["invites"]) if cr["on"] and not cr["mine"] else 0)

    # -- why not
    def act_lock(self, d):
        ns = d.get("net") or {}
        if not d["private"]:
            return "Sign in first: F7 > Settings"
        return "Buying in the app is not switched on yet" if ns.get("actions") == "off" else ""

    def rp_lock(self, part):
        core = self.core
        if core is None or not core.share:
            return "Share my drive is off: F7 > Settings"
        if part != "map" and not core.rules_on:
            return "Realism rules are off: F7 > Settings"
        if core.world is None:
            return "The map could not load" if core.world_status == "failed" else "The map is still loading"
        if part != "map" and not core.on(part):
            return "Not open on this server yet"
        return ""

    def lock(self, app):
        """Why a whole app is locked ("" = open)."""
        d = self.mode.data()
        if app in ("jobs", "map", "police"):
            return self.rp_lock(app)
        if app in ("garage", "shop", "crew") and not d["private"]:
            return "Sign in first: F7 > Settings"
        if app == "crew" and not d["crew"]["on"]:
            return "Crews are not switched on yet"
        if app == "bank" and not d["known"]:
            return "No career yet: finish a route on the Nords server"
        return ""

    # -- the loop
    def safe_tick(self, now, kmh):
        try:
            self.tick(now, kmh)
        except Exception as e:                 # the phone must never stop the scorer
            if now - self._err_at > 10:
                self._err_at = now
                self.host._say(f"\n  [phone] error: {e!r}")

    def tick(self, now, kmh):
        moving = kmh > self.host.MENU_PARK_KMH
        if moving != self.moving:
            self.moving, self.dirty = moving, True
        if self.cards is not None:
            self.cards.tick(now)
        busy = self.open_ or self.wheel is not None or self.pads.learning is not None
        self.pads.want("open" if busy else "idle" if self.st["binds"].get("open") else None)
        evs = self.pads.events() if self.pads.mode else ()
        by = "key" if self.key is not None and self.key.pressed() else "pad" if any(a == "open" for a, _p in evs) else None
        mt = self.mode.toast
        if mt is not self._mode_toast:         # what F7 would show: the answer to an action, a new bet offer
            self._mode_toast = mt
            if mt and mt[0] != "wait":
                self.note(mt[0], mt[1])
        if self.cards is not None and self.cards.editor is not None:
            if moving:                         # driving off ends it: the frames take the mouse
                self.cards.editor.end(False)
            return
        if self.mode.state != "closed":        # F7 (or its small card) has the screen
            self.hide(back=self.mode.state == "peek")
            self._press = None
            if self.wheel is not None:         # the quick wheel was up: gone, nothing picked
                self.wheel = None
                self.ui.wheel(None, None)
            if by is None or self.mode.state == "menu" and self.mode.nav.modal:
                return
            self.mode.close()
        if by is not None:
            self._press = (now, by) if self.st["quick"] and not self.open_ else None
            if self._press is None:
                self.toggle(by)
        if self._press is not None or self.wheel is not None:
            self._hold(now)
        for a, picked in evs if self.open_ else ():
            if a == "open" or a in ("ok", "back") and moving and not picked:
                continue                       # a ready-made OK may be a gear button: driving takes only picked ones
            self.nav(a)
        if self.pads.learned is not None:
            self._learned()
        if not self.st["told"] and now - self.start > TIP_AFTER_S and self.key is not None:
            self.st["told"] = True
            self.save()
            self.host.toast("progress", f"New: your phone. Press {self.st['key']}, also while driving", "phone:new")
        if not self.open_:
            return
        if moving and self.focus:              # driving off: the keyboard goes back to the game, the phone stays
            self.focus = False
            self.host.give_focus(self.prev)
        if self.toast and now >= self.toast[2]:
            self.toast, self.dirty = None, True
        if self.dirty or now - self.view_at >= VIEW_S:
            self.redraw(now)

    def redraw(self, now=None):
        self.view_at, self.dirty = self.clock() if now is None else now, False
        v = self.view()
        if v["key"] != self.seen:
            self.seen = v["key"]
            self.ui.draw(v)

    def toggle(self, by="key"):
        if self.open_:
            return self.hide()
        self.show(by)

    def show(self, by="key", page=None):
        if page:
            self.stack = ["home", page]
        self.open_, self.seen, self._near = True, None, {}
        self.mode.net.want(True)
        self.redraw()
        self.ui.show()
        if by == "key" and not self.moving:    # parked: arrows, Enter and Esc work, and the mouse is free
            self.prev, self.focus = self.ui.take_focus(), True

    def hide(self, back=True):
        """back: the keyboard goes back to the game; else F7 has it now, and F7 gives it back to the game (it took it from
        the phone, a window that is gone by then)."""
        if not self.open_:
            return
        self.open_ = False
        if self.box is not None:               # an old confirm box never comes back: its numbers can be hours old
            self.box = None
            self.stack.pop()
        self.pads.learn(None)
        self.ui.hide()
        if self.mode.state == "closed":
            self.mode.net.want(False)
        if back and self.focus:
            self.host.give_focus(self.prev)
        elif self.focus and self.mode.state == "menu" and self.mode.ui is not None:
            self.mode.ui.prev_fg = self.prev
        self.focus = False

    def close(self):
        for obj, name in self._undo:
            obj.__dict__.pop(name, None)
        self._undo = []
        self.hide()
        if self.key is not None:
            self.key.close()
        if self.cards is not None:
            self.cards.close()

    # -- the quick wheel (hold)
    def _hold(self, now):
        t, by = self._press or (now, self.wheel["by"])
        down = self.key.down() if by == "key" and self.key is not None else self.pads.holding("open")
        if self.wheel is None:
            if not down:
                self._press = None
                return self.toggle(by)
            if now - t >= HOLD_S:
                self._press = None
                self.wheel = {"by": by, "at": self.ui.mouse(), "pick": None}
                self.ui.wheel(self.quick_items(), None)
            return
        if down:
            i = wheel_pick(self.pads.vector(), self.ui.mouse(), self.wheel["at"], len(QUICK))
            if i is not None and i != self.wheel["pick"]:
                self.wheel["pick"] = i
                self.ui.wheel(self.quick_items(), i)
            return
        i, self.wheel = self.wheel["pick"], None
        self.ui.wheel(None, None)
        if i is not None:
            self.quick(QUICK[i][0], by)

    def quick_items(self):
        out = []
        for qid, name, icon, letter in QUICK:
            why = self.rp_lock("map") if qid in ("fuel", "clear") else self.lock(qid)
            if qid == "clear" and not why and self.core.gps is None:
                why = "No route on"
            out.append((qid, name, icon, letter, why))
        return out

    def quick(self, qid, by):
        why = next(q[4] for q in self.quick_items() if q[0] == qid)
        if qid == "fuel" and not why:
            return self.go_fuel()
        if qid == "clear" and not why:
            return self.core.clear_gps()
        self.show(by, qid if qid not in ("fuel", "clear") else "map")

    # -- moving around
    @property
    def page(self):
        return self.stack[-1]

    def push(self, page):
        self.stack.append(page)
        self.sel.pop(page, None)
        if page == "messages":
            self.read_at = self.clock()
        self.dirty = True

    def back(self):
        self.pads.learn(None)
        if self.page == "box":
            self.box = None
        if len(self.stack) > 1:
            self.stack.pop()
            self.dirty = True
        else:
            self.hide()

    def home(self):
        self.pads.learn(None)
        self.stack, self.box, self.dirty = ["home"], None, True

    def nav(self, a):
        """up / down / left / right / ok / back, from the wheel, a pad or the keyboard."""
        self.dirty = True
        if a == "back":
            return self.back()
        if self.page == "home":
            i = self.sel.get("home", 1)
            if a == "ok":
                return self.press_home(i)
            if a in ("up", "down"):
                i = (0 if 1 <= i <= 3 else i - 3 if i else 0) if a == "up" else (1 if i == 0 else i + 3 if i + 3 <= len(APPS) else i)
            elif i:
                i = max(1, min(len(APPS), i + (1 if a == "right" else -1)))
            self.sel["home"] = i
            return None
        rows = self.rows()
        i = self._sel(rows)
        if a in ("up", "down"):
            d = 1 if a == "down" else -1
            i = (i + d) % len(rows)
            while rows[i]["head"]:
                i = (i + d) % len(rows)
            self.sel[self.page] = i
        elif rows[i]["val"] and not rows[i]["why"]:
            rows[i]["val"](1 if a in ("right", "ok") else -1)
        elif a == "left":
            self.back()
        elif (a == "ok" or rows[i]["go"]) and self.same(rows, i):
            self.press(rows[i])
        return None

    def press_home(self, i):
        if i == 0:
            t = self.now_card()
            return self.push(t[2]) if t[2] else None
        return self.push(APPS[i - 1][0])

    def press(self, r):
        self.dirty = True
        if r["why"]:
            return self.say("warn", r["why"])
        if r["go"]:
            return self.push(r["go"])
        if r["val"]:
            return r["val"](1)
        return r["do"]() if r["do"] else None

    def same(self, rows, i):
        """Line i is still the one on the screen (a list can change between the draw and the press)."""
        ok = self._shown is None or self._shown[0] != self.page or self._shown[1][i:i + 1] == [rows[i]["text"]]
        self.dirty = True
        return ok

    def click_row(self, i):
        rows = self.rows()
        if 0 <= i < len(rows) and not rows[i]["head"] and self.same(rows, i):
            self.sel[self.page] = i
            self.press(rows[i])

    def _sel(self, rows):
        i = self.sel.get(self.page)
        if i is None:                          # a new page starts on the first line that does something
            i = next((n for n, r in enumerate(rows) if (r["go"] or r["do"] or r["val"]) and not r["why"]), 0)
            i = i if i < 6 or self.page == "box" else 0
        i = max(0, min(len(rows) - 1, i))
        while rows[i]["head"] and i < len(rows) - 1:
            i += 1
        self.sel[self.page] = i
        return i

    # -- actions
    def ask(self, action, params):
        """The same confirm box as F7, as a page."""
        d = self.mode.data()
        why = self.act_lock(d) or (STOP if self.moving else "")
        if why:
            return self.say("warn", why)
        box = self.host.confirm_for(action, params, d, self.mode.menu2())
        self.confirm(dict(box, action=action, params=dict(params or {})))

    def confirm(self, box):
        self.box, self.box_at = box, self.clock()
        self.push("box")

    def box_ok(self):
        box = self.box
        if box is None or self.clock() - self.box_at < DOUBLE_S:
            return
        if self.moving and not box.get("drive"):
            return self.say("warn", STOP)
        self.back()
        if box.get("do"):
            return box["do"]()
        self.send(box["action"], box["params"], box["title"])

    def send(self, action, params, label):
        self.mode.net.act(action, params, label)
        self.say("wait", f"{label}: sent to chilleddvs.com")

    def f7(self, target, label, sub=""):
        """A row that opens the big menu on a page."""
        def do():
            self.hide()                        # the game first: F7 gives the keyboard back to who had it
            self.mode.open_menu()
            self.mode.go(target)
        return row(label, sub or "in the F7 menu", "F7", do=do, park=True)

    def go_gps(self, item):
        self.core.set_gps(item)                # its toast says "Route to ..."

    def go_fuel(self):
        st = self.core.nearest_station()
        if st is None:
            return self.note("warn", "No fuel station found: drive in EVO first")
        self.go_gps(dict(st, type="fuel", name=st.get("name") or st.get("village") or "Fuel station"))

    def move_cards(self):
        self.hide()                            # the game first: the editor gives the keyboard back to who had it
        self.cards.edit(lambda keep: self.show("key"))

    # -- what is on the screen
    def now_card(self):
        """(line, small line, page): the job, the route or the next contract, at the top of the home page."""
        core, d = self.core, self.mode.data()
        if core is not None and core.run is not None and core.job and not core.run.finished:
            tg, left = core.run.target(), core.run.time_left(core.clock())
            return (core.run.stage().capitalize(), (tg or {}).get("label") or core.job.get("title") or "",
                    "jobs", clock_text(left) if left is not None else "")
        if core is not None and core.gps:
            left = (core.prog or {}).get("dist_left")
            return ("Route", core.gps["name"], "map", km(left) if left is not None else "")
        k = next((x for x in d["contracts"]["items"] if not x["done"]), None)
        if k:
            return ("Contract", k["title"], "contracts", self.money(k["money"]))
        if not d["private"]:
            return ("Not signed in", "Sign in with Steam: F7 > Settings", None, "")
        return ("All done", "Pick a job or just drive", "jobs" if not self.lock("jobs") else None, "")

    def rows(self):
        """The lines of the page that is open (never empty)."""
        pid, _, arg = self.page.partition(":")
        app = pid if pid in [a[0] for a in APPS] else ""
        why = self.lock(app) if app else ""
        if why:
            out = [row(why, note=True, col="warn")]
            if "F7 > Settings" in why:
                out.append(self.f7("settings", "Open the settings"))
        else:
            try:
                out = list(getattr(self, "p_" + pid)(arg) if arg else getattr(self, "p_" + pid)())
            except Exception as e:             # junk from the network
                out = [row(f"This page could not be drawn ({type(e).__name__}).", note=True, col="warn")]
            for fn in EXTRA.get(pid, ()):
                try:
                    out += [dict(row(""), **r) for r in fn(self)]
                except Exception:              # a broken add-on costs its own rows, not the page
                    pass
        for r in out:
            if r["park"] and self.moving and not r["why"]:
                r["why"] = STOP
        return out or [row("Nothing here yet", note=True)]

    TITLES = {"job": "Job", "contracts": "Contracts today", "fuel": "Fuel stations", "places": "Villages near you",
              "events": "Events", "car": "Car", "class": "Dealer", "buy": "Car", "titles": "Titles", "pay": "Pay history",
              "cop": "Driver", "crewfind": "Find a crew", "bet": "Bet offer", "chal": "Challenge offer", "buttons": "Wheel buttons",
              "members": "Members"}

    def title(self):
        pid = self.page.partition(":")[0]
        if pid == "box":
            return self.box["title"] if self.box else ""
        return next((a[1] for a in APPS if a[0] == pid), None) or self.TITLES.get(pid, "")

    def view(self):
        """Everything the screen shows, plain data; "key" changes exactly when a redraw is needed."""
        d, now = self.mode.data(), self.clock()
        v = {"page": self.page, "title": self.title(), "clock": time.strftime("%H:%M", time.localtime(now)),
             "money": self.host.fmt_money(d["currency"], d["money"]) if d["known"] else "",
             "toast": self.toast[:2] if self.toast else None, "text": self.st["text"], "side": self.side()}
        if self.page == "home":
            v["now"], v["sel"] = self.now_card(), self.sel.get("home", 1)
            jobs = 0
            if self.core is not None and not self.lock("jobs"):
                jobs = sum(1 for j in self.core.board if j["id"] not in self.core.done_today())
            badge = {"messages": self.unread(), "jobs": jobs}
            v["tiles"] = [a + (badge.get(a[0], 0), self.lock(a[0])) for a in APPS]
        else:
            rows = self.rows()
            v["sel"], self._shown = self._sel(rows), (self.page, [r["text"] for r in rows])
            v["rows"] = [dict(r, go=bool(r["go"]), do=bool(r["do"]), val=bool(r["val"])) for r in rows]
        v["key"] = repr([v[k] for k in sorted(v)])
        return v

    def side(self):
        if self.st["side"] != "auto":
            return self.st["side"]
        r = self.mode.rp_rect()                # the roleplay map has a side: the phone takes the other one
        return "left" if r and r[0] + r[2] / 2 > self.ui.sw / 2 else "right"

    # ---- Jobs
    def p_jobs(self):
        core, d = self.core, self.mode.data()
        out = []
        if core.run is not None and core.job and not core.run.finished:
            tg, left = core.run.target(), core.run.time_left(core.clock())
            out += [row(core.job.get("title") or "Job", core.run.stage().capitalize(), clock_text(left) if left is not None else "",
                        note=True, col="accent"),
                    row("Next stop", (tg or {}).get("label") or "", self.money(core.pay_estimate(core.job, core.run.result()))),
                    row("Cancel the job", do=lambda: self.confirm(
                        {"title": "Cancel the job", "rows": [], "note": "You get no pay for it.", "ok": "Cancel the job", "bad": True,
                         "drive": True, "do": core.cancel_job}), bad=True)]
        else:
            out.append(row("Convoy code", "Friends with the same code share a convoy job", core.group or "none", do=self.new_code))
        n = len(d["contracts"]["items"])
        if n:
            done = sum(1 for k in d["contracts"]["items"] if k["done"])
            out.append(row("Contracts today", right=f"{done}/{n}", go="contracts"))
        why = "" if core.act is not None else "Sign in first to get paid: practice only"
        if why:
            out.append(row(why, note=True, col="warn"))
        out.append(row("Jobs today", head=True))
        core.refresh_pickups()
        now, done = core.clock(), core.done_today()
        jobs = [j for j in core.board if j["id"] not in done]
        jobs.sort(key=lambda j: (not R.job_open(j, now, core.rules), self.far(j)))
        for j in jobs[:24]:
            far = self.far(j)
            out.append(row(j.get("title") or "Job", (f"{km(far * 1000)} to the pickup" if far < 1e8 else "")
                           + ("" if R.job_open(j, now, core.rules) else " \u00b7 " + job_lock(core, j, now)).lstrip(" \u00b7" if far >= 1e8 else ""),
                           self.money(j.get("base_pay")), go="job:" + j["id"], col="" if R.job_open(j, now, core.rules) else "dim"))
        if not jobs:
            out.append(row("Making today's jobs\u2026" if core.board_busy or core.board_wanted() is None else "No jobs left today", note=True))
        return out

    def far(self, j):
        """km from the car to a job's pickup: by road when known, else straight; 1e9 = no position yet."""
        k = self.core.pickup_km(j)
        if k is not None:
            return k
        s, p = self.core.sample, j.get("pickup") or {}
        return math.hypot(p["x"] - s["x"], p["z"] - s["z"]) / 1000.0 if s and "x" in p else 1e9

    def new_code(self):
        self.core.make_group()

    def p_job(self, jid):
        core = self.core
        j = core.job_by_id(jid)
        if j is None:
            return [row("This job is not on today's list any more", note=True)]
        p, m = j.get("pickup") or {}, divmod(int(j.get("time_limit_s") or 0), 60)
        far = self.far(j)
        out = [row(j.get("title") or "Job", j.get("line") or "", self.money(j.get("base_pay")), note=True),
               row("Take the job", do=lambda: self.take(jid), why=job_lock(core, j, core.clock())),
               row("Route to the pickup", p.get("label") or "", km(far * 1000) if far < 1e8 else "",
                   do=lambda: self.go_gps(dict(p, name=p.get("label"))))]
        if j.get("kind") == "convoy":
            out.append(row("Convoy code", "OK makes a new one", core.group or "none", do=self.new_code))
        return out + [row("Distance", right=f"{float(j.get('route_km') or 0):.1f} km"), row("Time limit", right=f"{m[0]}:{m[1]:02d}")] \
            + [row(f"Stop {n + 1}", x.get("label") or "") for n, x in enumerate(j.get("drops") or [])]

    def take(self, jid):
        if self.core.accept(jid)[0]:
            self.home()

    def p_contracts(self):
        out = []
        for k in self.mode.data()["contracts"]["items"] + self.mode.data()["weekly"]["items"]:
            out.append(row(k["title"], "done" if k["done"] else "" if k["progress"] is None else f"{k['progress']} of {k['goal']}",
                           self.money(k["money"]), bar=1.0 if k["done"] else (k["progress"] or 0) / k["goal"]))
        return out + [self.f7("contracts", "All about contracts")]

    # ---- Map
    def p_map(self):
        core = self.core
        out, tg = [], core.target()
        if tg:
            left = (core.prog or {}).get("dist_left")
            out.append(row(tg["name"], {"job": "Your job's next stop", "course": "Licence course"}.get(tg["kind"], "Your route"),
                           km(left) if left is not None else "", note=True, col="accent"))
        out.append(row("Clear route", do=core.clear_gps, why="" if core.gps else "No route on"))
        pos = "" if core.sample else "Drive in EVO first: the app needs your position"
        st = core.nearest_station() if core.sample else None
        out += [row("Nearest fuel", (st or {}).get("name") or (st or {}).get("village") or "", km(st["dist"]) if st else "",
                    do=self.go_fuel, why=pos or ("" if st else "No fuel station near you")),
                row("Fuel stations", go="fuel", why=pos), row("Villages near you", go="places", why=pos)]
        if core.event_marks():
            out.append(row("Events", go="events"))
        if self.rp.hud is not None:
            d3 = self.rp.map_view() == "3d"
            out.append(row("3D minimap", on=d3, val=lambda _d: self.rp.set_map_view("heading" if d3 else "3d")))
        return out + [self.f7("rp_gps", "Search a place")]

    def near(self, kind):
        """Places near the car, looked up when the page opens (the walk over the whole map is not for every redraw)."""
        if kind not in self._near:
            core, s = self.core, self.core.sample
            if s is None:
                return []
            if kind == "fuel":
                hits = core.stations_near(s["x"], s["z"], 40000, limit=20)
            else:
                hits = [h for h in core.world.near(s["x"], s["z"], "places", 40000)[:60] if core.place_ok(dict(h, type="place"))][:20]
            self._near[kind] = [dict(h, type="fuel" if kind == "fuel" else "place", name=h.get("name") or h.get("village")
                                     or "Fuel station") for h in hits]
        return self._near[kind]

    def _place_rows(self, hits):
        return [row(h["name"], right=km(h["dist"]) if h.get("dist") is not None else "", do=lambda h=h: self.go_gps(h)) for h in hits]

    def p_fuel(self):
        return self._place_rows(self.near("fuel"))

    def p_places(self):
        return self._place_rows(self.near("places"))

    def p_events(self):
        return self._place_rows([{"name": g["label"] or "Event", "x": g["x"], "z": g["z"]} for g in self.core.event_marks()])

    # ---- Garage
    def p_garage(self):
        d = self.mode.data()
        out, me = [], self.mode.me_car()
        if me:
            out.append(row(me["name"] or "Car not recognised", {
                "own": "You drive your own car", "starter": "You drive your free starter car", "rented": "Rented until midnight",
                "borrowed": "Borrowed: standard pay"}.get(me["state"], "Not recognised: standard pay"), note=True,
                col="money" if me["state"] in ("own", "starter", "rented") else ""))
            car = self.host._car_of(d, me["id"]) if me["id"] else None
            if car and me["state"] == "borrowed":
                out.append(row("Buy or rent this car", go="buy:" + car["id"]))
        out += [row(x["name"], "In the impound", self.money(self.host.release_fee(d, x["car"])), go="car:" + x["car"], col="warn")
                for x in d["plates"]["impounded"]]
        out += [row(g["name"], g["class"], go="car:" + g["id"]) for g in d["garage"]]
        if not d["garage"]:
            out.append(row("No car yet", note=True))
        return out + [row("Buy a car", go="shop"), row("Titles", right=d["title"], go="titles"),
                      self.f7("garage:titles", "Number plate", d["plate"] or "none yet")]

    def short(self, d, price):
        """Why something cannot be paid ("" = it can)."""
        return self.act_lock(d) or (f"You need {self.money(price - d['money'])} more" if price > d["money"] else "")

    def p_car(self, cid):
        d = self.mode.data()
        hit = next((x for x in d["plates"]["impounded"] if x["car"] == cid), None)
        if hit:
            fee = self.host.release_fee(d, cid)
            return [row(hit["name"], "In the impound: pay the fee to get it back", note=True),
                    row("Get it back", right=self.money(fee), do=lambda: self.ask("impound_release", {"car": cid}), park=True,
                        why=self.short(d, fee))]
        g = next((x for x in d["garage"] if x["id"] == cid), None)
        if g is None:
            return [row("This car is not in your garage any more", note=True)]
        out = [row(g["name"], g["class"], "free" if g["starter"] else self.money(g["paid"]), note=True)]
        if g.get("finishes") is not None and d["rent"]["on"]:
            out.append(row("Finishes in it", right=str(g["finishes"])))
        out.append(row("Sell", right="" if g["starter"] else self.money(int(g["paid"] * d["sell_back"])), bad=True, park=True,
                       do=lambda: self.ask("sell_car", {"car": cid}),
                       why="Your free starter car is not for sale" if g["starter"] else self.act_lock(d)))
        pol, fake = d["police2"], d["plates"]["fake"]
        if pol["on"]:
            if fake and fake["car"] == cid:
                out.append(row("Remove the fake plate", do=lambda: self.ask("fake_plate", {"car": cid, "on": False}), park=True,
                               why=self.act_lock(d)))
            else:
                out.append(row("Fit a fake plate", right=self.money(pol["price"]), park=True,
                               do=lambda: self.ask("fake_plate", {"car": cid, "on": True}),
                               why="Your other car has one: only one at a time" if fake else self.short(d, pol["price"])))
        return out

    def p_titles(self):
        d = self.mode.data()
        out = []
        for t in d["titles"]:
            mine = t["id"] == d["title_id"]
            if t["owned"]:
                out.append(row(t["name"], "shown now" if mine else "yours", "\u2713" if mine else "",
                               do=None if mine else lambda i=t["id"]: self.ask("set_title", {"title": i}), park=not mine,
                               why="" if mine else self.act_lock(d)))
            elif t["story"]:
                out.append(row(t["name"], why=f"Finish story chapter {t['chapter']} first"))
            else:
                out.append(row(t["name"], right=self.money(t["price"]), do=lambda i=t["id"]: self.ask("buy_title", {"title": i}),
                               park=True, why=self.short(d, t["price"])))
        return out

    # ---- Shop
    def p_shop(self):
        d = self.mode.data()
        out = []
        if not d["starter_claimed"] and d["starter_class"]:
            out.append(row("Your first car is free", "Pick one from its class", go="class:" + d["starter_class"], col="money"))
        for k in d["classes"]:
            n = sum(1 for c in d["cars"] if c["class"] == k["id"])
            if n:
                out.append(row(k["name"], f"{n} cars", self.money(k["price"]) if k["price"] else "", go="class:" + k["id"]))
        return out + [row("Titles", go="titles"), self.f7("garage:dealer", "Dealer with pictures")]

    def p_class(self, cls):
        d = self.mode.data()
        own, free = {g["id"] for g in d["garage"]}, not d["starter_claimed"] and cls == d["starter_class"]
        return [row(c["name"], "yours" if c["id"] in own else "", "free" if free else self.money(c["price"]), go="buy:" + c["id"],
                    col="dim" if c["id"] in own else "") for c in d["cars"] if c["class"] == cls]

    def p_buy(self, cid):
        d = self.mode.data()
        c = next((x for x in d["cars"] if x["id"] == cid), None)
        if c is None:
            return [row("The dealer does not have this car any more", note=True)]
        out = [row(c["name"], c["class"], note=True), row("Your wallet", right=self.money(d["money"]))]
        held = any(x["car"] == cid for x in d["plates"]["impounded"])
        no = "Yours is in the impound: get it back in Garage" if held else \
            "You have this car" if any(g["id"] == cid for g in d["garage"]) else ""
        if not d["starter_claimed"] and c["class"] == d["starter_class"]:
            return out + [row("Take it free", "Your one free starter car", do=lambda: self.ask("starter_car", {"car": cid}), park=True,
                              why=no or self.act_lock(d))]
        ps = next((x["price"] for x in d["rent"]["passes"] if x["car"] == cid and cid in d["rent"]["today"]), 0)
        price = c["price"] - min(c["price"], ps)
        out.append(row("Buy", right=self.money(price), do=lambda: self.ask("buy_car", {"car": cid}), park=True,
                       why=no or self.short(d, price)))
        if d["rent"]["on"] and c["rent"]:
            out.append(row("Rent until midnight", right=self.money(c["rent"]), do=lambda: self.ask("rent_car", {"car": cid}), park=True,
                           why=no or ("Rented today" if cid in d["rent"]["today"] else self.short(d, c["rent"]))))
        return out

    # ---- Bank
    def p_bank(self):
        d = self.mode.data()
        out = [row("Wallet", right=self.money(d["money"]), col="money"),
               row(d["rank"] or "Rank", f"{d['next_rank']} at {self.host.fmt_num(d['next_xp'])} XP" if d["next_rank"] else "Top rank",
                   f"{self.host.fmt_num(d['xp'])} XP",
                   bar=self.host._frac(d["xp"] - d["rank_xp"], d["next_xp"] - d["rank_xp"]) if d["next_xp"] else 1.0)]
        if d["contracts"]["items"]:
            out.append(row("Contracts today", right=self.money(d["contracts"]["earned"]), go="contracts"))
        waits = [s for s in (d.get("net") or {}).get("sent") or [] if s["state"] in ("queued", "sent", "sending", "retry")]
        out += [row(s["label"], "waiting for the career server") for s in waits[:3]]
        sp = d["sponsor"]
        if d["on"]["sponsors"] and sp["name"]:
            t = sp["terms"][0] if sp["terms"] else None
            out.append(row(sp["name"], t["text"] if t else "Your sponsor", f"{t['have']}/{t['need']}" if t else "",
                           bar=self.host._frac(t["have"], t["need"]) if t else None))
        if d["private"] and d["on"]["club"]:
            out.append(self.f7("club", "Bets, races and sponsors"))
        out.append(row("Last pay", head=True))
        for h in d["history"]:
            out.append(row(h["what"], " \u00b7 ".join(x for x in (h["at"], h["route"]) if x),
                           ("+" if h["money"] > 0 else "") + self.money(h["money"]) if h["money"] else f"+{h['xp']} XP",
                           col="money" if h["money"] > 0 else ""))
        return out

    # ---- Police
    def p_police(self):
        core = self.core
        ok, why = R.police_eligible(core.rules, core.locked(), core.wanted(), core.xp)
        on = core.duty.on
        out = [row("On duty", "Wanted drivers show on your map" if on else "Pull over wanted drivers and get part of the fine", on=on,
                   do=lambda: core.set_duty(not on), why="" if on or ok else why[:1].upper() + why[1:])]
        stars, lic = max(0, min(3, core.wanted())), core.licence()
        out.append(row("Your stars", "" if stars else "You are not wanted", "\u2605" * stars, col="bad" if stars else ""))
        if core.on("licence"):
            out.append(row("Your licence", "Suspended: pass the course" if lic["suspended"] else "", f"{lic['points']} of {lic['max']}",
                           bar=self.host._frac(lic["points"], lic["max"])))
            if core.course_run is not None or core.course_armed:
                out.append(row("Stop the licence course", do=core.cancel_course, bad=True))
            elif lic["suspended"]:
                out.append(row("Start the licence course", do=core.start_course))
        if on:
            out.append(row("Drivers near you", head=True))
            near = {o.get("name"): o for o in core.plate_targets()}
            near.update({o.get("name"): dict(near.get(o.get("name"), {}), **o) for o in core.bust_targets() if o.get("name")})
            rows = sorted(near.values(), key=lambda o: o.get("d") or 0)[:12]
            out += [row(o["name"], f"{km(o.get('d') or 0)} \u00b7 {int(o.get('v') or 0)} km/h", "\u2605" * min(3, int(o.get("stars") or 0)),
                        go="cop:" + o["name"]) for o in rows]
            if not rows:
                out.append(row("Nobody near you", note=True))
        return out + [self.f7("rp_police", "All about police duty")]

    def p_cop(self, name):
        core, p = self.core, self.core.rules["police"]
        bust = next((o for o in core.bust_targets() if o.get("name") == name), None)
        plate = next((o for o in core.plate_targets() if o["name"] == name), None)
        o = bust or plate
        if o is None:
            return [row(name, "Not near you any more", note=True)]
        why = "Go on duty first" if not core.duty.on else "" if o["can"] else \
            f"They must stop within {int(p.get('pullover_m') or 40)} m of you"
        out = [row(name, o.get("car") or "", "\u2605" * min(3, int(o.get("stars") or 0)), note=True),
               row("Distance", f"{int(o.get('v') or 0)} km/h", km(o.get("d") or 0)),
               row("Bust", do=lambda: self.cop_act("bust", name), why=why if bust else "Not wanted", bad=True)]
        if core.plates_on():
            out.append(row("Check the plate", do=lambda: self.cop_act("plate", name), why=why))
        return out

    def cop_act(self, what, name):
        if getattr(self.rp.net, what)(name):
            self.say("wait", f"{'Bust' if what == 'bust' else 'Plate check'} {name}: the website checks it")
        else:
            self.say("warn", "Sign in first: F7 > Settings")

    # ---- Crew
    def p_crew(self):
        d = self.mode.data()
        cr, c2 = d["crew"], d.get("crew2")
        out = []
        if cr["mine"]:
            m = cr["mine"]
            out.append(row(m["name"], (c2 or {}).get("notice") or "", f"{m['size']}/{m['max']}", note=True, col="accent"))
            if c2 and c2["rep"]:
                out.append(row("Crew rep", right=str(c2["rep"]["rep"])))
            inside = {g["id"] for g in (d.get("challenges") or {}).get("going") or [] if g["in"]}
            acts = [a for a in (c2 or {}).get("acts") or [] if a["state"] not in ("held", "cancelled", "ended", "closed", "missed")]
            if acts:
                out.append(row("Activities", head=True))
            for a in acts[:6]:
                go = a["me"] == "going"
                here = a["id"] in inside
                out.append(row(a["title"] or a["fmt"], f"{a['start'][5:]} \u00b7 {a['going']} going", "Check in" if here else "",
                               on=None if here else go, why=self.act_lock(d),
                               do=lambda a=a, go=go, here=here: self.send(
                                   "ch_rsvp", {"ch": a["id"], "going": here or not go},
                                   ("Check in: " if here else "Not going: " if go else "Going: ") + (a["title"] or a["fmt"]))))
            out.append(row("Members", right=str(m["size"]), go="members"))
        else:
            out += self.invite_rows(d)
            if cr["application"] and cr["application"]["state"] == "pending":
                out.append(row(cr["application"]["name"], "Your application waits: you join when you pass", note=True))
            out.append(row("Find a crew", right=str(len(cr["finder"])), go="crewfind"))
        return out + [self.f7("crew", "All about your crew" if cr["mine"] else "Found a crew")]

    def invite_rows(self, d):
        cr = d["crew"]
        if not cr["on"] or cr["mine"]:
            return []
        return [row(f"Join {i['name']}", f"invite from {i['from']}" if i["from"] else "an invite", do=lambda c=i["crew"]: self.ask(
            "crew_join", {"crew": c}), park=True, why=self.act_lock(d)) for i in cr["invites"] if i["crew"]]

    def p_members(self):
        return [row(x["driver"], "leader" if x["leader"] else "", f"{self.host.fmt_num(x['xp'])} XP")
                for x in self.mode.data()["crew"]["mine"]["members"]]

    def p_crewfind(self):
        d = self.mode.data()
        out = []
        for c in d["crew"]["finder"]:
            no = {"full": "This crew is full", "invite_only": "Invite only: ask its leader"}.get(c["can"], "")
            out.append(row(c["name"], "entry test" if c["mode"] == "test" else "", f"{c['size']}/{c['max']}", park=True,
                           do=lambda i=c["id"]: self.ask("crew_join", {"crew": i}),
                           why="Leave your crew first" if d["crew"]["mine"] else no or self.act_lock(d)))
        return out or [row("No crews yet", note=True)]

    # ---- Messages
    def p_messages(self):
        d = self.mode.data()
        out = [row(f"Bet from {b['other']}", f"answer by {b['expires']}" if b["expires"] else "", self.money(b["stake"]), go="bet:" + b["id"],
                   col="accent") for b in d["offers"]]
        out += [row(x["title"] or "Challenge offer", f"from {x['by']}" if x["by"] else "", self.money(x["stake"]) if x["stake"] else "",
                    go="chal:" + x["id"], col="accent") for x in (d.get("challenges") or {}).get("invites") or [] if x["id"]]
        out += self.invite_rows(d)
        out += [row(text, right=time.strftime("%H:%M", time.localtime(t)), note=True,
                    col={"err": "warn", "warn": "warn", "money": "money"}.get(kind, "")) for t, kind, text in reversed(tuple(self.log))]
        self.read_at = max(self.read_at, self.clock())
        return out or [row("No messages", note=True)]

    def p_bet(self, bid):
        d = self.mode.data()
        b = next((x for x in d["offers"] if x["id"] == bid), None)
        if b is None:
            return [row("This offer is gone", note=True)]
        return [row(b["other"], "The winner of your next race together takes both stakes", self.money(b["stake"]), note=True),
                row("Accept", do=lambda: self.ask("bet_accept", {"bet": bid}), park=True, why=self.short(d, b["stake"])),
                row("Decline", do=lambda: self.ask("bet_decline", {"bet": bid}), park=True, why=self.act_lock(d), bad=True)]

    def p_chal(self, cid):
        d = self.mode.data()
        x = next((x for x in (d.get("challenges") or {}).get("invites") or [] if x["id"] == cid), None)
        if x is None:
            return [row("This offer is gone", note=True)]
        return [row(x["title"] or "Challenge offer", " \u00b7 ".join(v for v in (x["by"], x["route"]) if v),
                    self.money(x["stake"]) if x["stake"] else "", note=True),
                row("Accept", do=lambda: self.ask("ch_accept", {"ch": cid}), park=True, why=self.short(d, x["stake"])),
                row("Decline", do=lambda: self.ask("ch_decline", {"ch": cid}), park=True, why=self.act_lock(d), bad=True)]

    # ---- Settings
    def p_settings(self):
        st, S = self.st, evo_cards
        keys = free_key(self)[0]
        val = lambda k, opts: (lambda d: self.set(k, step(opts, st[k], d)))          # noqa: E731
        out = [row("Text size", "HUD, map, phone and F7", f"{st['text']} %", val=val("text", S.TEXT_STEPS)),
               row("Move the cards", "Drag and resize the HUD with the mouse", do=self.move_cards, park=True,
                   why="" if self.cards is not None and self.cards.bars() else "The HUD is off"),
               row("Card layout", "Another place for the cards per car or per job",
                   {"all": "one for all", "car": "per car", "job": "per job"}[st["by"]], val=val("by", S.BY)),
               row("Put the cards back", do=lambda: (self.cards.reset(), self.say("ok", "The cards are back")),
                   why="" if self.cards is not None and self.cards.key in st["layouts"] else "They are in their usual place"),
               row("Wheel buttons", "Use the phone without the mouse", go="buttons"),
               row("Quick wheel", "Hold the phone button, point, let go", on=st["quick"], val=lambda _d: self.set("quick", not st["quick"])),
               row("Phone key", "", st["key"], val=val("key", keys)),
               row("Phone side", "auto: the side without the map", st["side"], val=val("side", SIDES)),
               row("HUD bar", "Top or bottom of the screen", self.c.get("hud_pos", "top"), val=lambda _d: self.mode.set_setting(
                   "hud_pos", "top" if self.c.get("hud_pos") == "bottom" else "bottom"))]
        if self.rp is not None:
            on = self.c.get("rp_voice") is True
            out.append(row("Voice", "Reads the route and warnings aloud", on=on, val=lambda _d: self.rp.set_setting("rp_voice", not on)))
        return out + [self.f7("settings", "All settings")]

    BUTTONS = (("open", "Open the phone"), ("ok", "OK"), ("back", "Back"), ("up", "Up"), ("down", "Down"), ("left", "Left"),
               ("right", "Right"))

    def p_buttons(self):
        b = self.st["binds"]
        out = [row("Pick a line, then press the button on your wheel or controller. The d-pad works at once. The game feels the "
                   "button too: take one it does not use.", note=True)]
        for a, name in self.BUTTONS:
            if self.pads.learning == a:
                out.append(row(name, "Press a button now\u2026", col="accent", do=lambda: self.pads.learn(None)))
            else:
                out.append(row(name, right=evo_pad.code_name(b[a]) if a in b else "d-pad" if a in evo_pad.DIRS else "none",
                               do=lambda a=a: self.pads.learn(a)))
        return out + [row("Forget all buttons", do=self.forget, why="" if b else "None picked yet")]

    def _learned(self):
        (action, code), self.pads.learned = self.pads.learned, None
        self.st["binds"] = self.pads.binds = evo_pad.bind(self.st["binds"], action, code)
        self.save()
        self.say("ok", f"{dict(self.BUTTONS)[action]}: {evo_pad.code_name(code)}")

    def forget(self):
        self.st["binds"] = self.pads.binds = {}
        self.save()
        self.dirty = True

    # ---- the confirm box
    def p_box(self):
        b = self.box
        if b is None:
            return []
        out = [row(lab, right=str(v)) for lab, v in b.get("rows") or ()]
        out += [row(b.get("ok") or "OK", do=self.box_ok, bad=bool(b.get("bad")), col="" if b.get("bad") else "button"),
                row("Back" if b.get("do") else "Cancel", do=self.back)]
        return out + ([row(b["note"], note=True)] if b.get("note") else [])


# ------------------------------------------------------------------------------------------------ small things
def km(m):
    m = float(m or 0)
    return f"{int(round(m / 10.0)) * 10} m" if m < 1000 else f"{m / 1000.0:.1f} km"


def clock_text(s):
    s = max(0, int(s))
    return f"{s // 60}:{s % 60:02d}"


def wheel_pick(vec, mouse, start, n):
    """Which of n slices (0 = the top one, clockwise) the stick or the mouse points at, None near the middle."""
    if vec is None and mouse and start:
        dx, dy = mouse[0] - start[0], mouse[1] - start[1]
        vec = (dx, dy) if math.hypot(dx, dy) >= 40 else None
    if not vec or not (vec[0] or vec[1]):
        return None
    a = math.atan2(vec[0], -vec[1]) % (2 * math.pi)
    return int(round(a / (2 * math.pi / n))) % n


# ------------------------------------------------------------------------------------------------ Tk
class PhoneUI:
    """The phone's window, and the quick wheel's. Drawn with evo_drift's _Paint in design px."""

    def __init__(self, phone, root, screen=None):
        import tkinter as tk
        import tkinter.font as tkfont
        self.tk, self._tkfont, self.ph, self.host, self.root = tk, tkfont, phone, phone.host, root
        self.sw, self.sh = screen or (root.winfo_screenwidth(), root.winfo_screenheight())
        fam = set(tkfont.families(root))
        pick = lambda *names: next((n for n in names if n in fam), names[-1])        # noqa: E731
        self.COND = pick("Bahnschrift SemiBold Condensed", "Bahnschrift Condensed", "Arial Narrow", "Arial")
        self.HEAD = pick("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold", "Arial")
        self.TEXT = pick("Segoe UI", "Arial")
        self.ICONF = pick("Segoe MDL2 Assets", "Segoe Fluent Icons", "") or None
        self.S, self.T, self.fonts, self.n, self._lines = 1.0, 1.0, {}, 0, {}
        self.pal, self.win, self.geo, self.shown, self.draws = dict(self.host.MENU_PAL), None, None, False, 0
        self.wwin, self.page_of = None, {}

    # -- what _Paint needs
    def tag(self):
        self.n += 1
        return f"p{self.n}"

    def click(self, cb):
        try:
            cb()
        except Exception as e:                 # a broken button must not kill the game loop
            self.host._say(f"\n  [phone] error: {e!r}")

    def focus_add(self, tag, cb):
        pass

    def font(self, fam, px, bold=False):
        key = (fam, px, bold)
        f = self.fonts.get(key)
        if f is None:
            f = self.fonts[key] = self._tkfont.Font(root=self.root, family=fam, size=-max(9, int(round(px * self.S * self.T))),
                                                     weight="bold" if bold else "normal")
        return f

    # -- the window
    def _build(self):
        tk = self.tk
        w = self.win = tk.Toplevel(self.root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=self.host.HUD_KEY)
        try:
            w.attributes("-transparentcolor", self.host.HUD_KEY)
        except Exception:
            pass
        self.cv = tk.Canvas(w, bg=self.host.HUD_KEY, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.p = self.host._Paint(self, self.cv)
        for seq, a in (("<Up>", "up"), ("<Down>", "down"), ("<Left>", "left"), ("<Right>", "right"), ("<Return>", "ok"),
                       ("<KP_Enter>", "ok"), ("<space>", "ok"), ("<Escape>", "back"), ("<BackSpace>", "back")):
            w.bind(seq, lambda e, a=a: self.click(lambda: self.ph.nav(a)))
        w.bind("<MouseWheel>", lambda e: self.click(lambda: self.ph.nav("up" if e.delta > 0 else "down")))

    def place(self, v):
        t = v["text"] / 100.0
        S = max(0.85, min(2.2, self.sh / 1080.0 * 1.15)) * (1 + (t - 1) * 0.4)
        S = min(S, self.sh * 0.96 / H)
        base = max(0.85, min(2.2, self.sh / 1080.0 * 1.15))
        T = t * min(base, self.sh * 0.96 / H) / S                     # the text grows by t, the phone by less
        if (S, T) != (self.S, self.T):
            self.S, self.T, self.fonts, self._lines = S, T, {}, {}
        acc = self.host.MENU_ACCENTS.get(self.ph.c.get("menu_accent"), self.host.MENU_ACCENTS["amber"])
        self.pal = dict(self.host.MENU_PAL, accent=acc[0], on_accent=acc[1])
        w, h, m = int(round(W * S)), int(round(H * S)), int(round(16 * self.sh / 1080.0))
        geo = f"{w}x{h}+{m if v['side'] == 'left' else self.sw - w - m}+{max(0, self.sh - h - m)}"
        if geo != self.geo:
            self.geo = geo
            self.win.geometry(geo)
            self.cv.configure(width=w, height=h)

    def show(self):
        self.shown = True
        self.win.deiconify()
        self.win.update_idletasks()
        try:                                   # clicks work without taking the keyboard from the game
            u, hwnd = self.host._u32(), self.host._frame_hwnd(self.win)
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x80)     # NOACTIVATE | TOOLWINDOW
        except Exception:
            pass
        self.win.lift()

    def take_focus(self):
        prev = self.host.take_focus(self.host._frame_hwnd(self.win))
        try:
            self.win.focus_force()
        except Exception:
            pass
        return prev

    def hide(self):
        self.shown = False
        if self.win is not None:
            self.win.withdraw()

    def mouse(self):
        try:
            return self.root.winfo_pointerxy()
        except Exception:
            return None

    # -- drawing
    def lines(self, s, fam, px, w, n):
        key = (s, fam, px, w, n, self.host.evo_i18n.LANG)
        v = self._lines.get(key)
        if v is None:
            if len(self._lines) > 2000:
                self._lines.clear()
            v = self._lines[key] = self.p.lines(s, fam, px, w, n)
        return v

    def put(self, x, y, lines, fam, px, fill, tags=(), anchor="nw", bold=False):
        """Ready lines, one text item each. -> the design height. They are translated already: _create goes past
        evo_i18n's canvas hook, which would translate a cut-off Spanish line a second time."""
        f, lh = self.font(fam, px, bold), px * self.T * 1.3
        for n, s in enumerate(lines):
            self.cv._create("text", (x * self.S, (y + n * lh) * self.S), dict(text=s, font=f, fill=fill, anchor=anchor, tags=tags))
        return len(lines) * lh

    def draw(self, v):
        if self.win is None:
            self._build()
        self.place(v)
        self.draws += 1
        p, P = self.p, self.pal
        p.clear()
        p.rect(0, 0, W - 1, H - 1, P["k"], outline=P["line2"], r=26)
        p.rect(7, 7, W - 15, H - 15, P["bg"], r=20)
        p.text(24, 22, v["clock"], self.HEAD, 12, P["muted"], anchor="w")
        p.text(W - 24, 22, v["money"], self.HEAD, 12, P["money"], anchor="e")
        if v["page"] == "home":
            self._home(v)
        else:
            self._page(v)
        if v["toast"]:
            self._toast(*v["toast"])
        for x, icon, cb in ((70, "left", self.ph.back), (W / 2, "home", self.ph.home), (W - 70, "close", self.ph.hide)):
            tag = self.tag()
            p.rect(x - 34, H - 52, 68, 34, P["panel"], outline=P["line"], r=17, tags=(tag,))
            p.icon(x, H - 35, icon, 13 / self.T, P["muted"], tags=(tag,))
            p.bind(tag, cb)

    def _glyph(self, x, y, icon, letter, px, fill, tags=()):
        self.cv.create_text(x * self.S, y * self.S, text=icon if self.ICONF else letter, font=self.font(self.ICONF or self.HEAD, px / self.T),
                            fill=fill, tags=tags)

    def _home(self, v):
        p, P = self.p, self.pal
        head, line, _go, right = v["now"]
        tag = self.tag()
        p.rect(16, 40, W - 32, 74, P["panel"], outline=P["accent"] if v["sel"] == 0 else P["line"], r=12, width=2 if v["sel"] == 0 else 1,
               tags=(tag,))
        p.text(28, 58, head, self.HEAD, 12, P["accent"], anchor="w", maxw=190, tags=(tag,))
        p.text(W - 28, 58, right, self.HEAD, 12, P["muted"], anchor="e", maxw=100, tags=(tag,))
        self.put(28, 70, self.lines(line, self.TEXT, 13, W - 56, 2 if self.T < 1.15 else 1), self.TEXT, 13, P["fg"], (tag,))
        p.bind(tag, lambda: self.ph.press_home(0))
        gw, gh, y0 = 102, 118, 124
        for i, (aid, name, icon, letter, col, badge, why) in enumerate(v["tiles"]):
            cx, y, on, tag = 16 + gw * (i % 3) + gw / 2 + 1, y0 + gh * (i // 3), v["sel"] == i + 1, self.tag()
            if on:
                p.rect(cx - gw / 2 + 2, y, gw - 4, gh - 6, P["raised"], outline=P["accent"], r=14, width=2, tags=(tag,))
            else:                              # the whole cell takes the click
                p.rect(cx - gw / 2 + 2, y, gw - 4, gh - 6, P["bg"], r=14, tags=(tag,))
            p.rect(cx - 30, y + 12, 60, 60, P["raised"] if why else col, r=15, tags=(tag,))
            self._glyph(cx, y + 42, icon, letter, 27, P["dim"] if why else P["w"], (tag,))
            if why:
                p.icon(cx + 24, y + 66, "lock", 12 / self.T, P["muted"], tags=(tag,))
            elif badge:
                p.rect(cx + 14, y + 6, 26, 20, P["accent"], r=10, tags=(tag,))
                p.text(cx + 27, y + 16, str(min(99, badge)), self.HEAD, 11 / self.T, P["on_accent"], anchor="center", tags=(tag,))
            p.text(cx, y + 93, name, self.TEXT, 12.5, P["muted"] if why else P["fg"], anchor="center", maxw=gw - 6, tags=(tag,))
            p.bind(tag, lambda i=i: self.ph.press_home(i + 1))
        why = v["tiles"][v["sel"] - 1][6] if v["sel"] else ""
        if why and not v["toast"]:
            y = y0 + 3 * gh + 2
            self.put(W / 2, y, self.lines(why, self.TEXT, 12, W - 40, 2), self.TEXT, 12, P["warn"], anchor="n")

    def _measure(self, r):
        """(height, text lines, sub lines, right text) of a row. Kept: measuring text is most of a redraw."""
        key = (r["text"], r["sub"], r["right"], r["why"], r["note"], r["head"], r["on"] is None, bool(r["go"]), r["bar"] is None,
               self.host.evo_i18n.LANG)
        m = self._lines.get(key)
        if m is None:
            m = self._measured(r)
            self._lines[key] = m
        return m

    def _measured(self, r):
        if r["head"]:
            return 14 + 14 * self.T, [], [], ""
        right = self.p.fit(r["right"], self.font(self.HEAD, 13), 130 * self.S) if r["right"] else ""
        rw = self.font(self.HEAD, 13).measure(right) / self.S + 10 if right else 0
        rw += 58 if r["on"] is not None else 0
        rw += 18 if r["go"] or r["why"] else 0
        tw = W - 32 - 24 - rw
        text = self.lines(r["text"], self.TEXT, 13.5, tw, 9 if r["note"] and not r["sub"] else 2)
        sub = self.lines(r["why"] or r["sub"], self.TEXT, 11.5, tw if r["on"] is not None else W - 56, 3 if r["why"] or r["note"] else 2) \
            if r["why"] or r["sub"] else []
        h = 16 + len(text) * 13.5 * self.T * 1.3 + len(sub) * 11.5 * self.T * 1.3 + (9 if r["bar"] is not None else 0)
        return max(h, 38 if r["note"] else 42), text, sub, right

    def pages(self, rows):
        """[[(row index, y, measure)]]: the rows packed on pages of AREA_H."""
        out, cur, y = [], [], 0.0
        for i, r in enumerate(rows):
            m = self._measure(r)
            if cur and y + m[0] > AREA_H:
                out.append(cur)
                cur, y = [], 0.0
            cur.append((i, y, m))
            y += m[0] + 5
        return out + [cur]

    def _page(self, v):
        p, P = self.p, self.pal
        pages = self.pages(v["rows"])
        n = next(k for k, pg in enumerate(pages) if any(i == v["sel"] for i, _y, _m in pg))
        tag = self.tag()
        p.rect(14, 42, 30, 38, P["bg"], tags=(tag,))
        p.icon(28, 61, "left", 14 / self.T, P["accent"], tags=(tag,))
        p.bind(tag, self.ph.back)
        p.text(48, 61, v["title"], self.COND, 22, P["fg"], anchor="w", maxw=W - 74 - (44 if len(pages) > 1 else 0))
        if len(pages) > 1:
            tag = self.tag()
            p.text(W - 20, 61, f"{n + 1}/{len(pages)}  \u203a", self.HEAD, 12, P["muted"], anchor="e", tags=(tag,))
            nxt = pages[(n + 1) % len(pages)][0][0]
            p.bind(tag, lambda: self._turn(nxt))
        for i, y, (h, text, sub, right) in pages[n]:
            r, y = v["rows"][i], AREA_Y + y
            if r["head"]:
                p.text(20, y + h / 2 + 3, r["text"].upper(), self.HEAD, 11, P["accent"], anchor="w", maxw=W - 40)
                continue
            on, tag, off = v["sel"] == i, self.tag(), bool(r["why"])
            acts = r["go"] or r["do"] or r["val"]
            fill = P["accent"] if r["col"] == "button" and not off else P["raised"] if acts and not off else P["panel"] if acts or off else P["bg"]
            p.rect(16, y, W - 32, h, fill, outline=P["fg"] if on and r["col"] == "button" else P["accent"] if on else P["line"], r=9,
                   width=2 if on else 1, tags=(tag,))
            col = P["dim"] if off or r["col"] == "dim" else P["on_accent"] if r["col"] == "button" else P["danger"] if r["bad"] else \
                {"warn": P["warn"], "money": P["money"], "accent": P["accent"], "bad": P["danger"]}.get(r["col"], P["fg"])
            ty = y + 7 + max(0, (h - 14 - len(text) * 13.5 * self.T * 1.3 - len(sub) * 11.5 * self.T * 1.3 - (9 if r["bar"] is not None else 0)) / 2)
            th = self.put(28, ty, text, self.TEXT, 13.5, col, (tag,), bold=bool(acts))
            sh = self.put(28, ty + th, sub, self.TEXT, 11.5, P["warn"] if off else P["on_accent"] if r["col"] == "button" else P["muted"], (tag,))
            if r["bar"] is not None:
                p.bar(28, ty + th + sh + 3, W - 56, 5, max(0.0, min(1.0, r["bar"])), P["accent"], tags=(tag,))
            rx, my = W - 28, ty + 13.5 * self.T * 0.65
            if off:
                p.icon(rx - 6, my, "lock", 12 / self.T, P["muted"], tags=(tag,))
                rx -= 18
            elif r["go"]:
                p.icon(rx - 4, my, "right", 10 / self.T, P["muted"], tags=(tag,))
                rx -= 18
            if r["on"] is not None:
                yy = y + h / 2 - 11
                p.rect(rx - 42, yy, 42, 22, P["accent"] if r["on"] else P["panel"], outline="" if r["on"] else P["line2"], r=11, tags=(tag,))
                p.rect(rx - (18 if r["on"] else 39), yy + 3, 15, 16, P["on_accent"] if r["on"] else P["muted"], r=8, tags=(tag,))
            elif right:
                self.put(rx, ty, [right], self.HEAD, 13, P["dim"] if off else {"money": P["money"], "bad": P["danger"], "button": P["on_accent"]}
                         .get(r["col"], P["muted"]), (tag,), anchor="ne")
            if acts or off:
                p.bind(tag, lambda i=i: self.ph.click_row(i))

    def _turn(self, i):
        self.ph.sel[self.ph.page], self.ph.dirty = i, True

    def _toast(self, kind, text):
        p, P = self.p, self.pal
        lines = self.lines(text, self.TEXT, 12, W - 64, 3)
        h = 14 + len(lines) * 12 * self.T * 1.3
        col = {"ok": P["money"], "money": P["money"], "err": P["danger"], "warn": P["warn"], "wait": P["accent"]}.get(kind, P["muted"])
        y = H - 60 - h
        p.rect(18, y, W - 36, h, P["raised"], outline=col, r=10, width=2)
        self.put(32, y + 7, lines, self.TEXT, 12, P["fg"])

    # -- the quick wheel
    def wheel(self, items, pick):
        """items None: gone. Else drawn in the middle of the screen with slice pick lit."""
        if items is None:
            if self.wwin is not None:
                self.wwin.withdraw()
            return
        host, tk, S = self.host, self.tk, max(0.7, self.sh / 1080.0)
        size = int(400 * S)
        if self.wwin is None:
            w = self.wwin = tk.Toplevel(self.root)
            w.withdraw()
            w.overrideredirect(True)
            w.attributes("-topmost", True)
            w.configure(bg=host.HUD_KEY)
            try:
                w.attributes("-transparentcolor", host.HUD_KEY)
            except Exception:
                pass
            self.wcv = tk.Canvas(w, bg=host.HUD_KEY, highlightthickness=0, bd=0, width=size, height=size)
            self.wcv.pack()
            w.geometry(f"{size}x{size}+{(self.sw - size) // 2}+{(self.sh - size) // 2}")
        cv, P, c, n = self.wcv, self.pal, size / 2.0, len(items)
        cv.delete("all")
        icon = self._tkfont.Font(root=self.root, family=self.ICONF or self.HEAD, size=-int(26 * S))
        for i, (_qid, _name, glyph, letter, why) in enumerate(items):
            on = i == pick
            cv.create_arc(4, 4, size - 4, size - 4, start=90 - (i + 0.5) * 360.0 / n, extent=360.0 / n - 1.5, outline=P["line2"],
                          fill=P["accent"] if on and not why else P["raised"] if on else P["panel"])
            a = 2 * math.pi * i / n
            cv.create_text(c + math.sin(a) * c * 0.75, c - math.cos(a) * c * 0.75, text=glyph if self.ICONF else letter, font=icon,
                           fill=P["dim"] if why else P["on_accent"] if on else P["fg"])
        r = c * 0.48
        cv.create_oval(c - r, c - r, c + r, c + r, fill=P["bg"], outline=P["line2"])
        name, why = (items[pick][1], items[pick][4]) if pick is not None else ("Point and let go", "")
        cv.create_text(c, c - (10 * S if why else 0), text=name, width=r * 1.7, justify="center", fill=P["fg"], font=(self.HEAD, -int(17 * S)))
        if why:
            cv.create_text(c, c + 12 * S, text=why, width=r * 1.6, justify="center", anchor="n", fill=P["warn"], font=(self.TEXT, -int(11 * S)))
        if pick is None:
            self.wwin.deiconify()
            self.wwin.update_idletasks()
            _pass_clicks(host, self.wwin)
            self.wwin.lift()


def _pass_clicks(host, win):
    """Mouse clicks go through this window to the game, and it never takes the focus."""
    try:
        u, hwnd = host._u32(), host._frame_hwnd(win)
        u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20 | 0x08000000)
    except Exception:
        pass


# the app's own table (evo_i18n_es) has the texts that are not here
ES = {
    "Bank": "Banco", "Shop": "Tienda", "Messages": "Mensajes", "Contracts today": "Contratos de hoy",
    "Fuel stations": "Gasolineras", "Villages near you": "Pueblos cercanos", "Events": "Eventos",
    "Bet offer": "Oferta de apuesta", "Challenge offer": "Oferta de reto", "Wheel buttons": "Botones del volante",
    "Stop the car first": "Para el coche primero",
    "Only on the ChilledDVS Eifel free roam": "Solo en el mundo libre Eifel de ChilledDVS",
    "Finish or cancel your job first": "Termina o cancela tu trabajo primero",
    "Finish or cancel the licence course first": "Termina o cancela el curso del carné primero",
    "Your licence is suspended: pass the course first": "Tu carné está retirado: aprueba el curso primero",
    "Done today": "Hecho hoy", "Only at night: 20:00 to 06:00": "Solo de noche: de 20:00 a 06:00",
    "Only by day: 06:00 to 20:00": "Solo de día: de 06:00 a 20:00",
    "Make or join a convoy code first": "Crea o usa un código de convoy primero",
    "Sign in first: F7 > Settings": "Inicia sesión primero: F7 > Ajustes",
    "Buying in the app is not switched on yet": "Comprar en la app aún no está activado",
    "Share my drive is off: F7 > Settings": "Compartir mi conducción está apagado: F7 > Ajustes",
    "Realism rules are off: F7 > Settings": "Las reglas de realismo están apagadas: F7 > Ajustes",
    "Not open on this server yet": "Aún no está abierto en este servidor",
    "No career yet: finish a route on the Nords server": "Aún sin carrera: termina una ruta en el servidor Nords",
    "You need {0} more": "Te faltan {0}",
    "New: your phone. Press {0}, also while driving": "Nuevo: tu teléfono. Pulsa {0}, también al conducir",
    "No fuel station found: drive in EVO first": "No hay gasolinera: conduce primero en EVO",
    "The cards are back": "Las tarjetas están en su sitio",
    "Sign in with Steam: F7 > Settings": "Inicia sesión con Steam: F7 > Ajustes", "All done": "Todo hecho",
    "Pick a job or just drive": "Elige un trabajo o solo conduce", "Drop {0} of {1}": "Entrega {0} de {1}",
    "in the F7 menu": "en el menú F7", "Open the settings": "Abrir los ajustes", "Nothing here yet": "Aún no hay nada",
    "none": "ninguno", "shown now": "se muestra ahora", "done": "hecho", "leader": "líder", "Your wallet": "Tu cartera",
    "Next stop": "Próxima parada", "Cancel the job": "Cancelar el trabajo",
    "You get no pay for it.": "No cobrarás nada por él.", "Convoy code": "Código de convoy",
    "OK makes a new one": "OK crea uno nuevo",
    "Friends with the same code share a convoy job": "Amigos con el mismo código comparten un convoy",
    "Sign in first to get paid: practice only": "Inicia sesión para cobrar: solo práctica", "Jobs today": "Trabajos de hoy",
    "{0} to the pickup": "{0} hasta la recogida", "Making today's jobs…": "Creando los trabajos de hoy…",
    "No jobs left today": "No quedan trabajos hoy",
    "This job is not on today's list any more": "Este trabajo ya no está en la lista de hoy",
    "Take the job": "Aceptar el trabajo", "Route to the pickup": "Ruta a la recogida", "Distance": "Distancia",
    "Time limit": "Tiempo límite", "Stop {0}": "Parada {0}", "All about contracts": "Todo sobre los contratos",
    "Your job's next stop": "La próxima parada de tu trabajo", "Your route": "Tu ruta", "No route on": "No hay ruta",
    "Drive in EVO first: the app needs your position": "Conduce primero en EVO: la app necesita tu posición",
    "Nearest fuel": "Gasolinera cercana", "No fuel station near you": "No hay gasolinera cerca", "3D minimap": "Minimapa 3D",
    "Search a place": "Buscar un lugar", "You drive your own car": "Conduces tu propio coche",
    "You drive your free starter car": "Conduces tu coche inicial gratis",
    "Rented until midnight": "Alquilado hasta medianoche", "Borrowed: standard pay": "Prestado: paga normal",
    "Not recognised: standard pay": "No reconocido: paga normal", "Buy or rent this car": "Comprar o alquilar este coche",
    "In the impound": "En el depósito", "No car yet": "Aún sin coche", "Buy a car": "Comprar un coche",
    "In the impound: pay the fee to get it back": "En el depósito: paga la tasa para recuperarlo", "Get it back": "Recuperarlo",
    "This car is not in your garage any more": "Este coche ya no está en tu garaje", "Finishes in it": "Llegadas con él",
    "Your free starter car is not for sale": "Tu coche inicial gratis no se vende",
    "Remove the fake plate": "Quitar la matrícula falsa", "Fit a fake plate": "Poner matrícula falsa",
    "Your other car has one: only one at a time": "Tu otro coche tiene una: solo una a la vez",
    "Finish story chapter {0} first": "Termina primero el capítulo {0} de la historia",
    "Your first car is free": "Tu primer coche es gratis", "Pick one from its class": "Elige uno de su clase",
    "{0} cars": "{0} coches", "Dealer with pictures": "Concesionario con fotos",
    "The dealer does not have this car any more": "El concesionario ya no tiene este coche",
    "Yours is in the impound: get it back in Garage": "El tuyo está en el depósito: recupéralo en Garaje",
    "You have this car": "Ya tienes este coche", "Your one free starter car": "Tu único coche inicial gratis",
    "Rent until midnight": "Alquilar hasta medianoche", "Rented today": "Alquilado hoy", "Rank": "Rango",
    "Top rank": "Rango máximo", "{0} at {1} XP": "{0} con {1} XP",
    "Bets, races and sponsors": "Apuestas, carreras y patrocinadores", "Last pay": "Últimos pagos",
    "Wanted drivers show on your map": "Los pilotos buscados salen en tu mapa",
    "Pull over wanted drivers and get part of the fine": "Para a los pilotos buscados y cobra parte de la multa",
    "Your stars": "Tus estrellas", "You are not wanted": "No te buscan", "Your licence": "Tu carné",
    "Stop the licence course": "Dejar el curso del carné", "Start the licence course": "Empezar el curso del carné",
    "Drivers near you": "Pilotos cerca de ti", "All about police duty": "Todo sobre la policía",
    "Not near you any more": "Ya no está cerca", "They must stop within {0} m of you": "Debe parar a menos de {0} m de ti",
    "Not wanted": "No está buscado", "Check the plate": "Comprobar la matrícula", "Crew rep": "Reputación de la banda",
    "Your application waits: you join when you pass": "Tu solicitud espera: entrarás cuando apruebes",
    "All about your crew": "Todo sobre tu banda", "invite from {0}": "invitación de {0}",
    "This crew is full": "Esta banda está llena", "Invite only: ask its leader": "Solo con invitación: pregunta a su líder",
    "Leave your crew first": "Deja tu banda primero", "Bet from {0}": "Apuesta de {0}",
    "answer by {0}": "responde antes de {0}", "No messages": "Sin mensajes", "This offer is gone": "Esta oferta ya no existe",
    "The winner of your next race together takes both stakes":
        "Quien gane vuestra próxima carrera juntos se lleva las dos apuestas",
    "Text size": "Tamaño del texto", "HUD, map, phone and F7": "HUD, mapa, teléfono y F7",
    "Move the cards": "Mover las tarjetas",
    "Drag and resize the HUD with the mouse": "Mueve y cambia el tamaño del HUD con el ratón",
    "The HUD is off": "El HUD está apagado", "Card layout": "Disposición",
    "Another place for the cards per car or per job": "Otro sitio para las tarjetas por coche o por trabajo",
    "one for all": "una para todo", "per car": "por coche", "per job": "por trabajo",
    "Put the cards back": "Devolver las tarjetas a su sitio", "They are in their usual place": "Están en su sitio normal",
    "Use the phone without the mouse": "Usa el teléfono sin el ratón", "Quick wheel": "Rueda rápida",
    "Hold the phone button, point, let go": "Mantén el botón del teléfono, apunta y suelta", "Phone key": "Tecla del teléfono",
    "Phone side": "Lado del teléfono", "auto: the side without the map": "auto: el lado sin el mapa",
    "HUD bar": "Barra del HUD", "Top or bottom of the screen": "Arriba o abajo en la pantalla",
    "Reads the route and warnings aloud": "Lee la ruta y los avisos en voz alta", "All settings": "Todos los ajustes",
    "Pick a line, then press the button on your wheel or controller. The d-pad works at once. The game feels the button too: take one it does not use.":
        "Elige una línea y pulsa el botón de tu volante o mando. La cruceta ya funciona. El juego también nota el botón: usa uno que el juego no use.",
    "Open the phone": "Abrir el teléfono", "OK": "OK", "Up": "Arriba", "Down": "Abajo", "Left": "Izquierda", "Right": "Derecha",
    "Press a button now…": "Pulsa un botón ahora…", "d-pad": "cruceta", "Forget all buttons": "Olvidar todos los botones",
    "None picked yet": "Aún no hay ninguno", "Button {0}": "Botón {0}", "Pad {0}": "Mando {0}", "D-pad up": "Cruceta arriba",
    "D-pad down": "Cruceta abajo", "D-pad left": "Cruceta izquierda", "D-pad right": "Cruceta derecha",
    "Point and let go": "Apunta y suelta", "Score and money": "Puntos y dinero", "Next task": "Próxima tarea",
    "Messages and drag lights": "Mensajes y luces de drag", "Map and job": "Mapa y trabajo", "Put back": "Devolver",
    "Drag a card to move it. Drag its corner or turn the mouse wheel to resize it.":
        "Arrastra una tarjeta para moverla. Arrastra su esquina o gira la rueda del ratón para cambiar su tamaño.",
    "This layout is for: {0}": "Esta disposición es para: {0}", "every car and job": "todos los coches y trabajos",
    "this car": "este coche", "deliveries": "repartos", "taxi jobs": "trabajos de taxi", "convoys": "convoyes",
    "police duty": "servicio de policía", "this job": "este trabajo", "{0} drop": "{0} entrega",
    "{0} drops": "{0} entregas",
}
