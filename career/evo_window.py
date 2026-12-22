"""The app's own window (7.2): ChilledDVS EVO. It took the place of the black console and the "ChilledDVS Drag" window.

Home: who you are, four lines that are green or say what to do, and the buttons. Drag: the duels (DragUI fills it).
What used to be printed goes to app.log (evo_report). Closing the window closes the app, and saves first."""
import os
import sys
import time

import evo_i18n

NAME = "ChilledDVS EVO"
GUIDE = "https://chilleddvs.com/evo/guide"
DISCORD = "https://discord.gg/qbJjDrnttW"
W, H = 470, 600
PAL = {"bg": "#0a0c11", "panel": "#11151c", "raised": "#1a202a", "line": "#232a35", "fg": "#eef0f3", "muted": "#8d96a3",
       "accent": "#ffb000", "ink": "#0b0b0d", "ok": "#3ddc84", "warn": "#ff8c1a", "err": "#ff4d4d"}
evo_i18n.add({
    "Home": "Inicio", "Drag": "Drag", "Game": "Juego", "Server": "Servidor", "Account": "Cuenta", "Map": "Mapa",
    "Connected": "Conectado", "Start AC EVO": "Abre AC EVO", "Get into a car": "S\u00fabete a un coche",
    "Join a server with ChilledDVS in its name": "Entra en un servidor con ChilledDVS en el nombre",
    "Not ours: jobs do not pay here": "No es nuestro: aqu\u00ed no se cobra",
    "Signed in": "Sesi\u00f3n iniciada", "Not signed in: nothing pays": "Sin sesi\u00f3n: no cobras",
    "Sign in again": "Inicia sesi\u00f3n otra vez", "Ready": "Listo", "Loading": "Cargando",
    "Did not load: start the app again": "No se carg\u00f3: abre la app otra vez",
    "Comes with the game": "Llega con el juego", "Roleplay is off": "Roleplay apagado",
    "Sign in with Steam": "Iniciar sesi\u00f3n con Steam", "Guide": "Gu\u00eda", "Settings": "Ajustes",
    "Something is wrong": "Algo va mal", "Welcome": "Hola", "Everything works. Have a good drive.": "Todo funciona. Buen viaje.",
    "Type this code in your browser: {0}": "Escribe este c\u00f3digo en el navegador: {0}",
    "In the game: F7 menu, F6 phone": "En el juego: F7 men\u00fa, F6 m\u00f3vil",
    "Start the game first": "Abre el juego primero",
    "The file is ready. Send it to us on Discord.": "El archivo est\u00e1 listo. Env\u00edanoslo por Discord.",
    "ChilledDVS EVO is already open.": "ChilledDVS EVO ya est\u00e1 abierto.",
    "Drag starts when you are in the game.": "El drag empieza cuando est\u00e1s en el juego.",
})


def rows(f):
    """The four lines: [(label, "ok" | "wait" | "bad", text)]. Pure. f: started (the game was found), live, server (its
    label or None), ours (evo_where), signed, bad_key, rp (roleplay on), map."""
    if not f.get("started"):
        game = ("wait", "Start AC EVO")
    else:
        game = ("ok", "Connected") if f.get("live") else ("wait", "Get into a car")
    if f.get("server"):
        server = ("ok", f["server"])
    elif f.get("ours") is False:
        server = ("bad", "Not ours: jobs do not pay here")
    else:
        server = ("wait", "Join a server with ChilledDVS in its name")
    if f.get("bad_key"):
        acc = ("bad", "Sign in again")
    else:
        acc = ("ok", "Signed in") if f.get("signed") else ("bad", "Not signed in: nothing pays")
    if not f.get("started"):
        mp = ("wait", "Comes with the game")
    elif not f.get("rp"):
        mp = ("wait", "Roleplay is off")
    else:
        mp = {"ready": ("ok", "Ready"), "failed": ("bad", "Did not load: start the app again")}.get(f.get("map"), ("wait", "Loading"))
    return [("Game",) + game, ("Server",) + server, ("Account",) + acc, ("Map",) + mp]


class Window:
    def __init__(self, c, host):
        import tkinter as tk
        import tkinter.font as tkfont
        self.tk, self.c, self.host = tk, c, host
        r = self.root = tk.Tk()
        if getattr(tk, "_default_root", None) is r:
            tk._default_root = None            # the HUD's root is the default one, as before
        r.withdraw()
        fam = set(tkfont.families(r))
        pick = lambda *n: next((x for x in n if x in fam), "Segoe UI")
        self.HEAD, self.TEXT = pick("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold"), pick("Bahnschrift", "Segoe UI")
        self.S = max(1.0, r.winfo_fpixels("1i") / 96.0)
        self.menu = self.rp = self.drag = None
        self.link, self.started, self.closing = None, False, False
        try:                                   # signed in before: your name is there before the game runs
            self.saved_name = str((host.load_json_safe(host.SIGNIN_FILE, {}) or {}).get("name") or "")[:40]
        except Exception:
            self.saved_name = ""
        self.pump_at = self.look_at = 0.0
        self.note, self.note_until, self.seen = "", 0.0, None
        r.title(NAME)
        r.configure(bg=PAL["bg"])
        s = self.S
        w, h = int(W * s), int(H * s)
        r.geometry(f"{w}x{h}+{max(0, (r.winfo_screenwidth() - w) // 2)}+{max(0, (r.winfo_screenheight() - h) // 3)}")
        r.resizable(False, False)
        r.protocol("WM_DELETE_WINDOW", self.close)
        self._icon()
        self._build()
        self.show("home")
        self.look()
        if not os.environ.get("EVO_WINDOW_HIDDEN"):
            r.deiconify()
        r.update()
        self._dark_title()

    # -- looks
    def _icon(self):
        try:
            if getattr(sys, "frozen", False):
                self.root.iconbitmap(default=sys.executable)
        except Exception:                      # the feather then
            pass

    def _dark_title(self):
        try:
            import ctypes
            v = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(self.root.wm_frame(), 16)), 20, ctypes.byref(v), 4)
        except Exception:
            pass

    def font(self, fam, px):
        return (fam, -int(px * self.S))

    def label(self, parent, text="", px=13, fg="fg", head=False, **kw):
        return self.tk.Label(parent, text=text, fg=PAL[fg], bg=parent["bg"], font=self.font(self.HEAD if head else self.TEXT, px),
                             anchor="w", justify="left", **kw)

    def button(self, parent, text, cb, primary=False):
        bg, on = (PAL["accent"], "#ffc640") if primary else (PAL["raised"], "#273040")
        b = self.tk.Label(parent, text=text, bg=bg, fg=PAL["ink"] if primary else PAL["fg"], font=self.font(self.HEAD, 13),
                          pady=int(9 * self.S), cursor="hand2")
        b.bind("<Enter>", lambda e: b.config(bg=on))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        b.bind("<Button-1>", lambda e: self._safe(cb))
        return b

    def _safe(self, cb):
        try:
            cb()
        except Exception as e:                 # a button never stops the app
            self.host._say(f"\n  [window] {e!r}")

    def _build(self):
        tk, s = self.tk, self.S
        px = lambda n: int(n * s)
        top = tk.Frame(self.root, bg=PAL["bg"])
        top.pack(fill="x", padx=px(22), pady=(px(18), px(10)))
        self.label(top, "CHILLED ", 12, "muted").pack(side="left", pady=(px(8), 0))
        for ch, col in (("D", "fg"), ("V", "accent"), ("S", "fg")):
            self.label(top, ch, 27, col, head=True).pack(side="left", padx=px(1))
        self.label(top, " EVO", 27, "fg", head=True).pack(side="left", padx=(px(6), 0))
        self.label(top, getattr(self.host, "APP_VERSION", ""), 11, "muted").pack(side="right", pady=(px(10), 0))
        bar = tk.Frame(self.root, bg=PAL["bg"])
        bar.pack(fill="x", padx=px(22))
        self.tabs, self.pages = {}, {}
        for key, text in (("home", "Home"), ("drag", "Drag")):
            t = self.label(bar, text, 14, "muted", head=True, cursor="hand2", padx=0)
            t.pack(side="left", padx=(0, px(20)), pady=(0, px(6)))
            t.bind("<Button-1>", lambda e, k=key: self.show(k))
            self.tabs[key] = t
        tk.Frame(self.root, bg=PAL["line"], height=1).pack(fill="x")
        for key in self.tabs:
            self.pages[key] = tk.Frame(self.root, bg=PAL["bg"])
        self.drag_note = self.label(self.pages["drag"], "Drag starts when you are in the game.", 13, "muted")
        self.drag_note.pack(anchor="w", padx=px(22), pady=px(20))
        home = self.pages["home"]
        card = tk.Frame(home, bg=PAL["panel"], highlightthickness=1, highlightbackground=PAL["line"])
        card.pack(fill="x", padx=px(22), pady=(px(16), px(10)))
        self.who = self.label(card, "", 19, head=True)
        self.who.pack(fill="x", padx=px(14), pady=(px(10), 0))
        self.rank = self.label(card, "", 13, "accent")
        self.rank.pack(fill="x", padx=px(14), pady=(0, px(10)))
        self.lines = []
        for _ in range(4):
            f = tk.Frame(home, bg=PAL["bg"])
            f.pack(fill="x", padx=px(24), pady=px(5))
            dot = tk.Canvas(f, width=px(12), height=px(12), bg=PAL["bg"], highlightthickness=0)
            dot.pack(side="left", padx=(0, px(10)))
            oval = dot.create_oval(1, 1, px(11), px(11), outline="", fill=PAL["muted"])
            name = self.label(f, "", 13, "muted", width=9)
            name.pack(side="left")
            text = self.label(f, "", 13)
            text.pack(side="left", fill="x")
            self.lines.append((dot, oval, name, text))
        self.msg = self.label(home, "", 13, "warn", wraplength=px(W - 48), height=3)
        self.msg.pack(fill="x", padx=px(24), pady=(px(8), px(4)))
        self.b_sign = self.button(home, "Sign in with Steam", self.sign_in, True)
        grid = self.grid = tk.Frame(home, bg=PAL["bg"])
        grid.pack(fill="x", padx=px(18))
        for i, (text, cb) in enumerate((("Settings", self.settings), ("Guide", lambda: self.open(GUIDE)),
                                        ("Discord", lambda: self.open(DISCORD)), ("Something is wrong", self.report))):
            self.button(grid, text, cb).grid(row=i // 2, column=i % 2, sticky="ew", padx=px(4), pady=px(4))
        grid.columnconfigure((0, 1), weight=1, uniform="b")
        self.label(home, "In the game: F7 menu, F6 phone", 11, "muted").pack(anchor="w", padx=px(24), pady=(px(10), 0))

    def show(self, key):
        for k, f in self.pages.items():
            f.pack_forget()
            self.tabs[k].config(fg=PAL["fg" if k == key else "muted"])
        self.pages[key].pack(fill="both", expand=True)
        self.page = key

    def drag_frame(self):
        """The Drag tab, empty, for DragUI."""
        self.drag_note.pack_forget()
        return self.pages["drag"]

    # -- the buttons
    def open(self, url):
        import webbrowser
        webbrowser.open(url)

    def say(self, text, secs=12.0):
        self.note, self.note_until = text, time.time() + secs
        self.look()

    def sign_in(self):
        if self.menu is not None:
            self.menu.sign_in()
        else:                                  # before the game runs: the same sign-in, the menu takes it over
            self.link = self.link or self.host.AppLink(self.c)
            self.link.start()
        self.look()

    def settings(self):
        if self.menu is None:
            return self.say("Start the game first")
        if self.menu.state != "menu":
            self.menu.open_menu()
        self.menu.go("settings")

    def report(self):
        import evo_appstart
        st = getattr(self.menu, "start", None)
        path = st.make_report() if st is not None else evo_appstart.report_only(self.host, self.c)
        if path:
            if st is None:
                evo_appstart._reveal(path)
            self.say("The file is ready. Send it to us on Discord.", 30.0)

    def close(self):
        self.closing = True
        self.host._CLOSING.set()               # the loop saves, then the app ends

    # -- the loop
    def attach(self, menu, rp, drag):
        """The game is there and the parts of the app exist."""
        self.menu, self.rp, self.drag, self.started = menu, rp, drag, True
        if menu is not None and self.link is not None and self.link.state in ("waiting", "done"):
            menu.link = self.link
        self.look()

    def facts(self):
        c, m, rp = self.c, self.menu, self.rp
        core = getattr(rp, "core", None)
        me = (self.drag.net.snapshot().get("me") or {}) if self.drag is not None else {}
        status = m.net.snapshot().get("status") if m is not None else None
        live = core.live if core is not None else (True if self.started else False)
        return {"started": self.started, "live": live, "server": me.get("label") if live else None,
                "ours": False if core is not None and core.elsewhere else None,
                "signed": m.net.signed if m is not None else bool(str(c.get("drag_token") or "").strip()),
                "bad_key": status == "bad_key" or core is not None and (core.net or {}).get("status") == "bad_key",
                "rp": rp is not None, "map": core.world_status if core is not None else None}

    def message(self, f):
        """(colour, text) of the line under the four."""
        link = self.menu.link if self.menu is not None else self.link
        if link is not None and link.state == "waiting":
            return "accent", f"Type this code in your browser: {link.check}"
        if self.menu is None and link is not None and link.state == "failed" and link.error:
            return "err", link.error
        if self.note and time.time() < self.note_until:
            return "accent", self.note
        st = getattr(self.menu, "start", None)
        if st is not None:
            import evo_appstart
            shown = ("no_game", "signed_out", "bad_key", "map", "away", "unseen")       # the four lines say these
            bad = [p for p in evo_appstart.health(st.facts(time.time(), self.menu.net.snapshot())) if p[0] not in shown]
            if bad:
                return "warn", evo_i18n.tr(bad[0][1]) + " " + evo_i18n.tr(bad[0][2])
        if all(k == "ok" for _n, k, _t in rows(f)):
            return "ok", "Everything works. Have a good drive."
        return "muted", ""

    def look(self):
        """Draw what changed."""
        f = self.facts()
        d = self.menu.data() if self.menu is not None else {}
        who = d.get("driver") or self.c.get("driver_name") or self.saved_name
        money = d.get("money")
        rank = " \u00b7 ".join(x for x in (d.get("rank"), f"\u20ac{money:,}" if isinstance(money, int) and d.get("known") else "") if x)
        v = (who, rank, tuple(rows(f)), self.message(f), f["signed"] and not f["bad_key"])
        if v == self.seen:
            return
        self.seen = v
        self.who.config(text=who or "Welcome")
        self.rank.config(text=rank or " ")
        for (dot, oval, name, text), (n, kind, t) in zip(self.lines, v[2]):
            dot.itemconfig(oval, fill=PAL[{"ok": "ok", "wait": "muted", "bad": "err"}[kind]])
            name.config(text=n)
            text.config(text=t, fg=PAL["fg" if kind != "wait" else "muted"])
        self.msg.config(text=v[3][1], fg=PAL[v[3][0]])
        if v[4]:
            self.b_sign.pack_forget()
        elif not self.b_sign.winfo_manager():
            self.b_sign.pack(fill="x", padx=int(22 * self.S), pady=(0, int(6 * self.S)), before=self.grid)

    def tick(self, now):
        """Every loop; never raises."""
        try:
            if now - self.pump_at >= 0.03:
                self.pump_at = now
                self.root.update()
            if now - self.look_at >= 0.5 and self.root.state() == "normal":
                self.look_at = now
                self.look()
            if self.menu is None and self.link is not None and self.link.state == "done":
                self.link.state = "used"
                self.host.restart_app()
        except Exception as e:
            if now - getattr(self, "err_at", 0) > 10:
                self.err_at = now
                self.host._say(f"\n  [window] error: {e!r}")

    def sleep(self, secs):
        """time.sleep for the wait before the game: the window stays alive."""
        end = time.time() + secs
        while time.time() < end and not self.host._CLOSING.is_set():
            self.tick(time.time())
            time.sleep(0.02)


def show_other():
    """A second start: bring the open window to the front, else say it is open."""
    try:
        import ctypes
        u = ctypes.windll.user32
        h = u.FindWindowW("TkTopLevel", NAME)
        if h:
            u.ShowWindow(h, 9)
            u.SetForegroundWindow(h)
        else:
            u.MessageBoxW(None, evo_i18n.tr("ChilledDVS EVO is already open."), NAME, 0x40)
    except Exception:
        pass


def make(c, host):
    try:
        return Window(c, host)
    except Exception as e:                     # no window: the app still works in the game
        host._say(f"app window disabled: {e!r}")
        return None


def borrow_console():
    """Started with an option from a command line: the exe has no console of its own, so print in that one."""
    if sys.stdout is None:
        try:
            import ctypes
            if ctypes.windll.kernel32.AttachConsole(-1):
                sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        except Exception:
            pass
