"""The app's own window (7.2): ChilledDVS EVO. It took the place of the black console and the "ChilledDVS Drag" window.

Home: who you are, four lines that are green or say what to do, and the buttons. Drag: the duels (DragUI fills it).
What used to be printed goes to app.log (evo_report). Closing the window closes the app, and saves first."""
import os
import sys
import time

import evo_i18n
import evo_update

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
    "Update to {0}": "Actualizar a {0}", "What is new in {0}": "Novedades de {0}", "Downloading {0} %": "Descargando {0} %",
    "Updating: the app starts again": "Actualizando: la app se reinicia",
    "Finish your job first, then the app updates.": "Termina tu trabajo: despu\u00e9s se actualiza la app.",
    "The update did not work. Click to try again.": "No se pudo actualizar. Haz clic para reintentar.",
})

# the News tab, newest first: (version, day, lines). A release adds its own row on top, with the Spanish next to it.
CHANGES = (
    ("7.4", "23 Dec", (
        ("9 speed traps: 5 on the Nordschleife, 1 on the GP track, 3 on the road", "9 radares: 5 en el Nordschleife, 1 en el circuito GP, 3 en carretera"),
        ("Amber squares on the map. They never fine you", "Cuadrados \u00e1mbar en el mapa. Nunca te multan"),
        ("Top 3 speeds go to our Discord with your name", "Los 3 m\u00e1s r\u00e1pidos salen en nuestro Discord con su nombre"))),
    ("7.3", "23 Dec", (
        ("Update button: the app gets the new version itself", "Bot\u00f3n Actualizar: la app descarga sola la nueva versi\u00f3n"),
        ("See what is new before you update", "Mira qu\u00e9 hay de nuevo antes de actualizar"))),
    ("7.2.1", "22 Dec", (
        ("Jobs are less strict: passengers and cargo accept normal quick driving", "Trabajos menos estrictos: pasajeros y carga aceptan conducir r\u00e1pido normal"),
        ("New tab with all the news", "Nueva pesta\u00f1a con todas las novedades"))),
    ("7.2", "22 Dec", (
        ("New name: ChilledDVS EVO, with a real window", "Nuevo nombre: ChilledDVS EVO, con una ventana de verdad"),
        ("Says so when jobs do not pay on a server", "Te avisa si en un servidor no se cobra"))),
    ("7.1", "22 Dec", (
        ("The map can fill the screen, with the game's own places", "El mapa a pantalla completa, con los lugares del juego"),
        ("GPS: fast way, short way or small roads", "GPS: ruta r\u00e1pida, corta o carreteras peque\u00f1as"),
        ("Tip: which place to teleport to in the game", "Consejo: a qu\u00e9 lugar teletransportarte en el juego"),
        ("Parking help, and passengers get in and out", "Ayuda para aparcar, y los pasajeros suben y bajan"))),
    ("7.0", "22 Dec", (
        ("Your phone: F6 in the game", "Tu m\u00f3vil: F6 en el juego"),
        ("GPS with a big map", "GPS con mapa grande"),
        ("Passengers talk, and you can talk back", "Los pasajeros hablan, y puedes contestar"),
        ("New drivers get a guided first day", "Los nuevos tienen un primer d\u00eda guiado"))),
    ("6.3", "21 Dec", (
        ("The app speaks Spanish", "La app habla espa\u00f1ol"),)),
    ("6.2", "20 Dec", (
        ("Own, rent or borrow a car", "Compra, alquila o pide prestado un coche"),
        ("Bigger crews, challenges and police", "M\u00e1s crews, retos y polic\u00eda"),
        ("Drive too wild and your passenger gets sick", "Si conduces a lo loco, el pasajero se marea"))),
    ("6.0", "20 Dec", (
        ("Roleplay: taxi and delivery jobs, fuel, licence and police", "Roleplay: taxi, repartos, gasolina, carnet y polic\u00eda"),
        ("Sign in with Steam, no config file", "Inicia sesi\u00f3n con Steam, sin archivo de ajustes"))),
    ("5", "17 Dec", (
        ("The F7 menu and crews", "El men\u00fa F7 y las crews"),)),
    ("4", "16 Dec", (
        ("Your career in the game: money, XP and badges", "Tu carrera en el juego: dinero, XP e insignias"),)),
    ("3", "15 Dec", (
        ("Drag: times and 1v1 duels", "Drag: tiempos y duelos 1 contra 1"),)),
)
evo_i18n.add(dict([("News", "Novedades")] + [x for _v, _d, ls in CHANGES for x in ls]))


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
        self.up = evo_update.Updater(getattr(host, "APP_VERSION", "0"), getattr(host, "APP_HOME", "."), getattr(host, "UA", NAME))
        self._build()
        self.show("news" if self.up.just_updated() else "home")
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
        for key, text in (("home", "Home"), ("drag", "Drag"), ("news", "News")):
            t = self.label(bar, text, 14, "muted", head=True, cursor="hand2", padx=0)
            t.pack(side="left", padx=(0, px(20)), pady=(0, px(6)))
            t.bind("<Button-1>", lambda e, k=key: self.show(k))
            self.tabs[key] = t
        tk.Frame(self.root, bg=PAL["line"], height=1).pack(fill="x")
        for key in self.tabs:
            self.pages[key] = tk.Frame(self.root, bg=PAL["bg"])
        self.drag_note = self.label(self.pages["drag"], "Drag starts when you are in the game.", 13, "muted")
        self.drag_note.pack(anchor="w", padx=px(22), pady=px(20))
        self._build_news(self.pages["news"])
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
        self.b_up = self.button(self.root, "", self.update_click, True)
        self.up_news = self.label(self.root, "", 12, "muted", wraplength=px(W - 48))
        self.b_sign = self.button(home, "Sign in with Steam", self.sign_in, True)
        grid = self.grid = tk.Frame(home, bg=PAL["bg"])
        grid.pack(fill="x", padx=px(18))
        for i, (text, cb) in enumerate((("Settings", self.settings), ("Guide", lambda: self.open(GUIDE)),
                                        ("Discord", lambda: self.open(DISCORD)), ("Something is wrong", self.report))):
            self.button(grid, text, cb).grid(row=i // 2, column=i % 2, sticky="ew", padx=px(4), pady=px(4))
        grid.columnconfigure((0, 1), weight=1, uniform="b")
        self.label(home, "In the game: F7 menu, F6 phone", 11, "muted").pack(anchor="w", padx=px(24), pady=(px(10), 0))

    def _build_news(self, page):
        px = lambda n: int(n * self.S)
        t = self.news = self.tk.Text(page, bg=PAL["bg"], fg=PAL["fg"], font=self.font(self.TEXT, 13), wrap="word", bd=0,
                                     highlightthickness=0, cursor="arrow", padx=px(22), pady=px(12), takefocus=0)
        t.pack(fill="both", expand=True)
        t.tag_config("v", font=self.font(self.HEAD, 16), foreground=PAL["accent"], spacing1=px(10), spacing3=px(3))
        t.tag_config("d", font=self.font(self.TEXT, 11), foreground=PAL["muted"])
        t.tag_config("l", lmargin1=0, lmargin2=px(14), spacing3=px(4))
        for v, day, lines in CHANGES:
            t.insert("end", v, "v")
            t.insert("end", "   " + evo_i18n.tr(day) + "\n", "d")
            for en, _es in lines:
                t.insert("end", "\u2022  " + evo_i18n.tr(en) + "\n", "l")
        t.config(state="disabled")
        t.bind("<MouseWheel>", lambda e: (t.yview_scroll(-1 if e.delta > 0 else 1, "units"), "break")[1])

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

    # -- the update
    def in_job(self):
        return getattr(getattr(self.rp, "core", None), "job", None) is not None

    def update_click(self):
        self.up.start()
        self.look_update()

    def look_update(self):
        """The bar at the bottom of every tab: only there when a new version is."""
        u = self.up
        if u.state == "idle":
            v = None
        else:
            n = u.info["version"]
            v = {"found": f"Update to {n}", "loading": f"Downloading {u.pct} %", "failed": "The update did not work. Click to try again.",
                 "ready": "Finish your job first, then the app updates." if self.in_job() else "Updating: the app starts again"
                 }.get(u.state, "Updating: the app starts again")
        if v == getattr(self, "up_seen", None):
            return
        self.up_seen = v
        if v is None:
            return
        self.b_up.config(text=v)
        es = evo_i18n.LANG == "es"
        self.up_news.config(text="\n".join([evo_i18n.tr(f"What is new in {n}")] + ["\u2022  " + x[1 if es else 0] for x in u.info["news"]])
                            if u.info["news"] else "")
        if not self.b_up.winfo_manager():
            s = self.S
            for f in self.pages.values():
                f.pack_forget()
            self.b_up.pack(side="bottom", fill="x", padx=int(22 * s), pady=(int(6 * s), int(14 * s)))
            if u.info["news"]:
                self.up_news.pack(side="bottom", fill="x", padx=int(24 * s))
                self.root.update_idletasks()
                self.root.geometry(f"{self.root.winfo_width()}x{int(H * s) + self.b_up.winfo_reqheight() + self.up_news.winfo_reqheight() + int(20 * s)}")
            self.show(self.page)

    def _update_tick(self, now):
        self.up.tick(now)
        self.look_update()
        if self.up.state == "ready" and not self.in_job():
            self.root.update()
            if self.up.apply():
                self.host._say(f"\n  updated to {self.up.info['version']}: starting again")
                self.host.restart_app()
        if self.up.state == "failed" and self.up.error:
            self.host._say(f"\n  update failed: {self.up.error}")
            self.up.error = ""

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
            if now - getattr(self, "up_at", 0.0) >= 0.3:
                self.up_at = now
                self._update_tick(now)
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
