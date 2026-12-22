"""HUD cards of the ChilledDVS EVO app: move and resize them with the mouse, text size 100-150 %, another layout per car
or per job. Used by evo_phone (Settings > Move the cards); evo_drift.HudBar asks take() before it draws.

The cards: "main" (score and money), "next" (the next task), "alerts" (drag lights and messages) of the HUD bar, and "map"
(the roleplay overlay, evo_rp_app.RPHud). A card without a place of its own stays where the HUD bar puts it. A moved
card gets a small see-through window of its own, exactly as big as the card, drawn only when its text changes.

A layout: {"cards": {slot: [x, y, size]}, "map": [x, y, size]}; x, y = the middle of the card as a part of the screen (so
it fits every resolution), size 0.6..2.0. Layouts live in phone.json under "all", "car:<car>" or "job:<kind>".
"""
import re

SLOTS = ("main", "next", "alerts")
SLOT_OF = {"main": "main", "next": "next", "next3": "next", "drag": "alerts", "toast": "alerts", "drag3": "alerts",
           "toast3": "alerts", "car": "alerts"}
NAMES = {"main": "Score and money", "next": "Next task", "alerts": "Messages and drag lights", "map": "Map and job"}
SIZE_MIN, SIZE_MAX = 0.6, 2.0
TEXT_STEPS = (100, 110, 120, 130, 140, 150)
BY = ("all", "car", "job")
LAYOUTS_MAX = 60
KEY_RE = re.compile(r"^(all|(car|job):[a-z0-9_.\-]{1,60})$")
SNAP = 10                                     # px: a card this close to the middle or an edge goes onto it
LIFT_S = 0.5


def _f(v, lo, hi):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi else None


def _spot(v):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        return None
    x, y, s = _f(v[0], 0, 1), _f(v[1], 0, 1), _f(v[2], SIZE_MIN, SIZE_MAX)
    return None if None in (x, y, s) else [round(x, 4), round(y, 4), round(s, 3)]


def clean_layout(v):
    """One layout from a file, junk dropped."""
    v = v if isinstance(v, dict) else {}
    cards = v.get("cards") if isinstance(v.get("cards"), dict) else {}
    out = {"cards": {k: _spot(cards.get(k)) for k in SLOTS if _spot(cards.get(k))}}
    if _spot(v.get("map")):
        out["map"] = _spot(v["map"])
    return out


def clean_layouts(v):
    out = {}
    for k, lay in list((v if isinstance(v, dict) else {}).items())[-LAYOUTS_MAX:]:
        if isinstance(k, str) and KEY_RE.match(k):
            out[k] = clean_layout(lay)
    return out


def layout_key(by, car="", job=""):
    """Which layout is on: "all", or this car's / this kind of job's ("all" while there is no car or job)."""
    name = {"car": car, "job": job}.get(by) or ""
    name = re.sub(r"[^a-z0-9_.\-]+", "_", str(name).strip().lower()).strip("_")[:60]
    return f"{by}:{name}" if name else "all"


def pick_layout(layouts, key):
    """The layout of key; one that was never made is the one for every car."""
    return layouts.get(key) or layouts.get("all") or {"cards": {}}


def text_cap(host, sw, sh, text):
    """How much bigger the HUD bar can get on this screen: its widest card must fit the middle half."""
    base = host.hud_scale(sw, sh)
    return max(1.0, min(float(text), sw / 2.0 / (host.HUD_MAX_W["toast"] + 8) / base))


def snap(v, size, full, margin=10):
    """The middle v of a card of size on an axis full px long: onto the middle or an edge when close, always on screen."""
    if abs(v - full / 2.0) <= SNAP:
        return full / 2.0
    lo, hi = margin + size / 2.0, full - margin - size / 2.0
    if abs(v - lo) <= SNAP:
        return lo
    if abs(v - hi) <= SNAP:
        return hi
    return min(max(v, size / 2.0), max(size / 2.0, full - size / 2.0))


class CardWin:
    """The see-through window of one moved card. Drawn with HudBar's own pill code."""

    def __init__(self, host, hb, slot):
        tk = hb.tk
        self.host, self.hb, self.slot = host, hb, slot
        self._pill, self._round = (getattr(host.HudBar, n).__get__(self) for n in ("_pill", "_round"))
        self.FONT, self._tkfont, self.root, self.S, self.fonts = hb.FONT, hb._tkfont, hb.root, 1.0, {}
        self.key, self.geo, self.shown, self.lift_at, self.draws = None, None, False, 0.0, 0
        self.win = tk.Toplevel(hb.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=host.HUD_KEY)
        try:
            self.win.attributes("-transparentcolor", host.HUD_KEY)
        except Exception:
            pass
        self.cv = tk.Canvas(self.win, bg=host.HUD_KEY, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)

    def font(self, key, px):
        return self.host.HudBar.font(self, key, px)

    def measure(self, key, px, text):
        return self.font(key, px).measure(text)

    def show(self, pills, spot, now):
        h, hb = self.host, self.hb
        S = hb.S * spot[2]
        key = (repr(pills), tuple(spot), S)
        if key != self.key:
            if S != self.S:
                self.S, self.fonts = S, {}
            fitted = [(k,) + h.hud_fit(k, parts, S, self.measure, room=hb.sw - 8) for k, parts in pills]
            W = int(max(f[2] for f in fitted)) + 2
            hs = [h._hud_h(f[0]) * S for f in fitted]
            H = int(sum(hs) + h.HUD_GAP * S * (len(hs) - 1)) + 2
            x = int(min(max(0, spot[0] * hb.sw - W / 2.0), max(0, hb.sw - W)))
            first = hs[0] if spot[1] < 0.5 else H - hs[-1]              # more cards grow away from the near edge
            top = spot[1] * hb.sh - first / 2.0 if spot[1] < 0.5 else spot[1] * hb.sh + hs[-1] / 2.0 - H
            y = int(min(max(0, top), max(0, hb.sh - H)))
            geo = f"{W}x{H}+{x}+{y}"
            if geo != self.geo:
                self.geo = geo
                self.win.geometry(geo)
                self.cv.configure(width=W, height=H)
            self.cv.delete("all")
            yy = 1.0
            for (k, parts, w), ph in zip(fitted, hs):
                self._pill(k, parts, (W - w) / 2.0, yy, w - 1, ph - 1)
                yy += ph + h.HUD_GAP * S
            self.key = key
            self.draws += 1
        if not self.shown:
            self.shown = True
            self.win.deiconify()
            self.win.update_idletasks()
            h.HudBar._click_through(self)
        if now - self.lift_at >= LIFT_S:
            self.lift_at = now
            self.win.lift()

    def hide(self):
        if self.shown:
            self.shown = False
            self.win.withdraw()

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass


class Cards:
    """The layouts, live. st: evo_phone's settings dict (text, by, layouts); save(): writes it. bars: () -> the HUD bars;
    menu: MenuMode (F7's own text size); rp: () -> RPMode or None."""

    def __init__(self, host, c, st, save, root, menu=None, rp=None, clock=None):
        import time
        self.host, self.c, self.st, self.save, self.root, self.menu = host, c, st, save, root, menu
        self.rp, self.clock = rp or (lambda: None), clock or time.time
        self.key, self.layout, self.wins, self.editor = "all", {"cards": {}}, {}, None
        self.map_own = None                   # the player's own map spot (F7 > Driver > Settings) while a layout moves it
        self.map_set = None                   # the spot this module gave the map (another one: the player moved it)
        self.at, self.text = 0.0, None

    # -- which layout
    def car_name(self):
        me = self.menu.me_car() if self.menu is not None else None
        if me and me.get("name"):
            return me["name"]
        s = getattr(getattr(self.rp(), "core", None), "sample", None)
        return (s or {}).get("car") or ""

    def job_kind(self):
        core = getattr(self.rp(), "core", None)
        if core is None:
            return ""
        if core.run is not None and core.job and not core.run.finished:
            return str(core.job.get("kind") or "")
        return "police" if core.duty.on else ""

    def label(self):
        """What the layout being edited is for."""
        if self.key == "all":
            return "every car and job"
        return self.car_name() or "this car" if self.key.startswith("car:") else \
            {"delivery": "deliveries", "taxi": "taxi jobs", "convoy": "convoys", "police": "police duty"}.get(self.key[4:], "this job")

    def tick(self, now):
        if now - self.at < 1.0 or self.editor is not None:
            return
        self.at = now
        if self.layout.get("map") and self.map_set is not None and self.c.get("rp_hud_pos") != self.map_set:
            self.layout.pop("map")              # moved in F7 > Driver > Settings: that choice wins from now on
            self.map_own = self.map_set = None
            self.save()
            self.apply_map((self.text or 100) / 100.0)
        by = self.st.get("by")
        key = layout_key(by, self.car_name() if by == "car" else "", self.job_kind() if by == "job" else "")
        lay = pick_layout(self.st["layouts"], key)
        if key != self.key or lay != self.layout or self.st.get("text") != self.text:
            self.key = key
            self.apply()

    def bars(self):
        out = []
        for hb in list(self.host.HUD_BARS):
            try:
                if hb.root is self.root and hb.win.winfo_exists():
                    out.append(hb)
            except Exception:                  # a bar whose window is gone
                pass
        return out

    def apply(self):
        """The layout and the text size of now, onto the HUD bar, F7 and the map."""
        self.layout, self.text = pick_layout(self.st["layouts"], self.key), self.st.get("text")
        t = (self.text or 100) / 100.0
        for hb in self.bars():
            hb.cards = self
            base = getattr(hb, "base_S", None) or hb.S
            hb.base_S = base
            S = base * text_cap(self.host, hb.sw, hb.sh, t)
            if S != hb.S:
                hb.S, hb.fonts = S, {}
                hb._place(force=True)
            hb.drawn_key = None
            hb.restyle()
        if self.c.get("text_size") != self.text:
            self.c["text_size"] = self.text
            if self.menu is not None and self.menu.ui is not None:
                self.menu.ui.restyle()
        self.apply_map(t)

    def apply_map(self, t):
        rp, spot = self.rp(), self.layout.get("map")
        self.c["rp_hud_zoom"] = round(t * (spot[2] if spot else 1.0), 3)
        hud = getattr(rp, "hud", None)
        if hud is None:
            return
        if spot:
            if self.map_own is None:
                self.map_own = (self.c.get("rp_hud_pos") or "", self.c.get("rp_hud_corner"))
            hud.place()                                                 # its size at this zoom first
            W, H = hud.geo[2:]
            x, y = int(spot[0] * hud.sw - W / 2.0), int(spot[1] * hud.sh - H / 2.0)
            self.map_set = self.c["rp_hud_pos"] = f"{x:+d}{y:+d}"
        elif self.map_own is not None:
            self.c["rp_hud_pos"], self.c["rp_hud_corner"] = self.map_own
            self.map_own = self.map_set = None
        hud.place()

    # -- HudBar's hook
    def take(self, hb, pills):
        """The moved cards go into their own windows; -> what the bar still draws. Never raises."""
        try:
            if self.editor is not None:
                for w in self.wins.values():
                    w.hide()
                return []
            spots = self.layout["cards"]
            if not spots and not self.wins:
                return pills
            mine = {s: [p for p in pills if SLOT_OF.get(p[0]) == s] for s in spots}
            now = self.clock()
            for s in SLOTS:
                w = self.wins.get(s)
                if mine.get(s):
                    if w is None:
                        w = self.wins[s] = CardWin(self.host, hb, s)
                    w.show(mine[s], spots[s], now)
                elif w is not None:
                    w.hide()
            return [p for p in pills if SLOT_OF.get(p[0]) not in spots]
        except Exception as e:
            self.host._say(f"\n  [hud] cards: {e!r}")
            self.layout = {"cards": {}}
            return pills

    # -- changing it
    def set_layout(self, lay):
        self.st["layouts"].pop(self.key, None)                          # the newest last: the oldest go first
        self.st["layouts"][self.key] = clean_layout(lay)
        while len(self.st["layouts"]) > LAYOUTS_MAX:
            del self.st["layouts"][next(k for k in self.st["layouts"] if k != "all")]
        self.save()
        self.apply()

    def reset(self):
        """This layout is gone: the cards go back to where they were (or to the layout for every car)."""
        self.st["layouts"].pop(self.key, None)
        self.save()
        self.apply()

    def sizes(self):
        """{slot: (w, h)} px at size 1.0, for the edit frames."""
        hb = next(iter(self.bars()), None)
        S = hb.S if hb is not None else 1.0
        h = self.host
        out = {"main": (330 * S, h.HUD_H["main"] * S), "next": (300 * S, h.HUD_H["next"] * S),
               "alerts": (320 * S, h.HUD_H["toast"] * S)}
        hud = getattr(self.rp(), "hud", None)
        if hud is not None:
            out["map"] = tuple(hud.geo[2:])
        return out

    def map_size(self, size):
        """(w, h) px of the map card at a size: it stays in its side of the screen, so it stops growing there."""
        import evo_rp_app
        hud = self.rp().hud
        lay = evo_rp_app.hud_layout(hud.sw, hud.sh, self.c.get("rp_overlay_size"), self.c.get("rp_map_size"),
                                    (self.st.get("text") or 100) / 100.0 * size)
        return lay["W"], lay["H"]

    def map_home(self, w, h):
        """The middle of the map card without a layout: the player's own spot or corner."""
        import evo_rp_app
        hud = self.rp().hud
        pos, corner = self.map_own or (self.c.get("rp_hud_pos") or "", self.c.get("rp_hud_corner"))
        x, y = evo_rp_app.hud_xy(hud.sw, hud.sh, w, h, corner, pos)
        return [(x + w / 2.0) / hud.sw, (y + h / 2.0) / hud.sh]

    def spots(self):
        """{slot: [x, y, size]} of every card as it is now (moved or not)."""
        hb = next(iter(self.bars()), None)
        out = {}
        if hb is not None:
            bx, by, bw, bh = hb.band()
            step = {"main": 0, "next": 1, "alerts": 2}
            hs = {s: self.sizes()[s][1] for s in SLOTS}
            for s in SLOTS:
                off = self.host.HUD_EDGE * hb.S + sum(hs[k] + self.host.HUD_GAP * hb.S for k in SLOTS[:step[s]]) + hs[s] / 2.0
                y = by + bh - off if hb.pos == "bottom" else by + off
                out[s] = [0.5, y / hb.sh, 1.0]
        hud = getattr(self.rp(), "hud", None)
        if hud is not None:
            x, y, w, h = hud.geo
            out["map"] = [(x + w / 2.0) / hud.sw, (y + h / 2.0) / hud.sh, 1.0]
        for s, v in self.layout["cards"].items():
            out[s] = list(v)
        if self.layout.get("map") and "map" in out:
            out["map"][2] = self.layout["map"][2]
        return out

    def edit(self, done=None):
        if self.editor is None and self.bars():
            self.editor = Editor(self, done)
            for hb in self.bars():
                hb.drawn_key = None
                hb.restyle()
        return self.editor

    def edited(self, ed, keep):
        self.editor = None
        if keep:
            lay = {"cards": {s: v for s, v in ed.spots.items() if s in SLOTS and s in ed.touched}}
            if "map" in ed.touched:
                lay["map"] = ed.spots["map"]
            self.set_layout(lay)
        else:
            self.apply()

    def close(self):
        if self.editor is not None:
            self.editor.end(False)
        for w in self.wins.values():
            w.close()
        self.wins = {}


class Editor:
    """Moving the cards: a frame per card to drag, its corner (or the mouse wheel) to resize, and a bar with Done / Put
    back / Cancel. Enter = Done, Esc = Cancel. Nothing is saved before Done."""
    CORNER = 18

    def __init__(self, cards, done=None):
        self.cards, self.on_done, self.hb = cards, done, cards.bars()[0]
        self.sw, self.sh = self.hb.sw, self.hb.sh
        self.base, self.spots = cards.sizes(), cards.spots()
        self.touched = set(cards.layout["cards"]) | ({"map"} if cards.layout.get("map") else set())
        self.grab, self.frames = None, {}
        self.tk, h = self.hb.tk, cards.host
        for slot in [s for s in SLOTS + ("map",) if s in self.spots and s in self.base]:
            win = self.tk.Toplevel(self.hb.root)
            win.withdraw()
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            try:
                win.attributes("-alpha", 0.85)
            except Exception:
                pass
            cv = self.tk.Canvas(win, bg=h.HUD_BG, highlightthickness=0, bd=0, cursor="fleur")
            cv.pack(fill="both", expand=True)
            cv.bind("<ButtonPress-1>", lambda e, s=slot: self.press(s, e.x_root, e.y_root, e.x, e.y))
            cv.bind("<B1-Motion>", lambda e: self.move(e.x_root, e.y_root))
            cv.bind("<ButtonRelease-1>", lambda e: self.release())
            cv.bind("<MouseWheel>", lambda e, s=slot: self.resize(s, self.spots[s][2] + (0.05 if e.delta > 0 else -0.05)))
            self.frames[slot] = (win, cv)
            self.draw(slot)
            win.deiconify()
        self.bar()

    def size(self, slot):
        if slot == "map":
            return self.cards.map_size(self.spots[slot][2])
        w, h = self.base[slot]
        s = self.spots[slot][2]
        return max(40, int(w * s)), max(18, int(h * s))

    def box(self, slot):
        w, h = self.size(slot)
        x, y = self.spots[slot][0] * self.sw - w / 2.0, self.spots[slot][1] * self.sh - h / 2.0
        return int(round(x)), int(round(y)), w, h

    def draw(self, slot):
        win, cv = self.frames[slot]
        x, y, w, h = self.box(slot)
        win.geometry(f"{w}x{h}{x:+d}{y:+d}")
        cv.configure(width=w, height=h)
        cv.delete("all")
        on = self.grab is not None and self.grab[0] == slot
        col = self.cards.host.C_NEXT if on else "#5d6672"
        cv.create_rectangle(1, 1, w - 2, h - 2, outline=col, width=2)
        c = min(self.CORNER, h - 4)
        cv.create_polygon(w - 2, h - 2 - c, w - 2, h - 2, w - 2 - c, h - 2, fill=col, outline="")
        px = max(9, min(14, int(h * 0.42)))
        font = (self.hb.FONT["text"][0], -px)
        cv.create_text(10, h / 2, text=NAMES[slot], anchor="w", fill=self.cards.host.HUD_FG, font=font)
        cv.create_text(w - c - 8, h / 2, text=f"{int(round(self.spots[slot][2] * 100))} %", anchor="e",
                       fill=self.cards.host.HUD_DIM, font=font)

    def bar(self):
        h, S = self.cards.host, max(1.0, self.hb.S)
        win = self.toolbar = self.tk.Toplevel(self.hb.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=h.HUD_BG, highlightthickness=1, highlightbackground=h.C_NEXT)
        f = lambda px: (self.hb.FONT["text"][0], -int(px * S))              # noqa: E731
        lab = lambda t, px, col: self.tk.Label(win, text=t, bg=h.HUD_BG, fg=col, font=f(px), wraplength=int(430 * S))   # noqa: E731
        lab("Drag a card to move it. Drag its corner or turn the mouse wheel to resize it.", 14, h.HUD_FG).pack(padx=16, pady=(12, 2))
        lab("This layout is for: " + h.evo_i18n.tr(self.cards.label()), 12, h.HUD_DIM).pack(padx=16)
        row = self.tk.Frame(win, bg=h.HUD_BG)
        row.pack(pady=12)
        for text, cb, bg, fg in (("Done", lambda: self.end(True), h.C_NEXT, "#0b0b0d"),
                                 ("Put back", self.put_back, "#171c25", h.HUD_FG),
                                 ("Cancel", lambda: self.end(False), "#171c25", h.HUD_FG)):
            self.tk.Button(row, text=text, command=cb, bg=bg, fg=fg, relief="flat", font=f(13), padx=14, pady=4).pack(side="left", padx=5)
        win.bind("<Return>", lambda e: self.end(True))
        win.bind("<Escape>", lambda e: self.end(False))
        win.update_idletasks()
        w, hh = win.winfo_reqwidth(), win.winfo_reqheight()
        win.geometry(f"+{(self.sw - w) // 2}+{(self.sh - hh) // 2}")
        win.deiconify()
        self.prev = h.take_focus(h._frame_hwnd(win))

    # -- the mouse
    def press(self, slot, rx, ry, x, y):
        w, h = self.size(slot)
        corner = x >= w - self.CORNER - 4 and y >= h - min(self.CORNER, h) - 4
        self.grab = (slot, "size" if corner else "move", rx, ry, list(self.spots[slot]))
        self.draw(slot)

    def move(self, rx, ry):
        if self.grab is None:
            return
        slot, how, x0, y0, was = self.grab
        if how == "size":                      # from the middle: the width follows the mouse on both sides
            w = self.base[slot][0]
            return self.resize(slot, was[2] + 2.0 * (rx - x0) / max(1.0, w))
        w, h = self.size(slot)
        x = snap(was[0] * self.sw + rx - x0, w, self.sw)
        y = snap(was[1] * self.sh + ry - y0, h, self.sh)
        if slot == "map":                      # the map keeps to a side of the screen (evo_rp_app, contract 3)
            import evo_rp_app
            x, y = evo_rp_app.clamp_xy(self.sw, self.sh, w, h, int(x - w / 2.0), int(y - h / 2.0))
            x, y = x + w / 2.0, y + h / 2.0
        self.spots[slot][:2] = [round(x / self.sw, 4), round(y / self.sh, 4)]
        self.touched.add(slot)
        self.draw(slot)

    def release(self):
        slot = self.grab[0] if self.grab else None
        self.grab = None
        if slot:
            self.draw(slot)

    def resize(self, slot, size):
        self.spots[slot][2] = round(min(SIZE_MAX, max(SIZE_MIN, size)), 3)
        w, h = self.size(slot)
        x, y = self.spots[slot][0] * self.sw, self.spots[slot][1] * self.sh
        self.spots[slot][:2] = [round(min(max(x, w / 2.0), max(w / 2.0, self.sw - w / 2.0)) / self.sw, 4),
                                round(min(max(y, h / 2.0), max(h / 2.0, self.sh - h / 2.0)) / self.sh, 4)]
        self.touched.add(slot)
        self.draw(slot)

    def put_back(self):
        """Every card to its ready-made spot; Done saves it."""
        lay, self.cards.layout = self.cards.layout, {"cards": {}}
        try:
            self.spots.update({s: v for s, v in self.cards.spots().items() if s in SLOTS and s in self.spots})
        finally:
            self.cards.layout = lay
        self.touched.clear()
        for s in self.frames:
            if s == "map":
                self.spots[s] = self.cards.map_home(*self.cards.map_size(1.0)) + [1.0]
            self.draw(s)

    def end(self, keep):
        for win, _cv in self.frames.values():
            win.destroy()
        self.toolbar.destroy()
        self.cards.host.give_focus(self.prev)
        self.cards.edited(self, keep)
        if callable(self.on_done):
            self.on_done(keep)
