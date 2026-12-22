"""ChilledDVS EVO app: police stops between players (2026-12-21). What evo_rp_app shows and sends of evo_stops:
- a click-through banner at the top of the screen (pull over + countdown, checkpoint ahead, chase, how it ended);
- the lower half of F7 > Police: drivers near an officer, the stop card (papers, warning, fine, let go, arrest), the
  driver's answers, the 1-5 rating, turning yourself in, the checkpoint and the own on / off switch;
- Ctrl+F8 (config rp_stop_key): signal the driver ahead.
The app only sends wishes. The website measures distance, speed and time, the career decides the money. "stops": 1 goes
with a position post only while this app can show the banner, and "stop_seen" only for a stop it is showing now.
Nothing of this exists while the career has no police stops switched on."""
import collections
import math

KEY = "F8"
BUSY_S = 20.0
SURE_S = 6.0
FRESH_S = 25.0                  # without an answer for this long nothing of a stop is shown any more
REPLIES = (("sorry", "Sorry, officer"), ("hurry", "I am in a hurry"), ("not_me", "That was not me"), ("okay", "Okay"),
           ("thanks", "Thank you"))
SAID = dict(REPLIES)
DONE = {"stop": "Signal sent", "papers": "Papers checked", "warn": "Warning given", "fine": "Fine given",
        "letgo": "The driver may go", "arrest": "Arrested", "stop_cancel": "Stop ended", "checkpoint": "Checkpoint changed",
        "reply": "Answer sent", "turnin": "You turned yourself in", "rate": "Thanks for the rating"}
ACT_WORD = {"warn": "warning", "fine": "fine", "letgo": "let go", "fled": "drove off"}
PAL = {"bg": "#0a0c11", "fg": "#eef0f3", "muted": "#b4bcc8", "police": "#3a7bff", "danger": "#ff3b55", "ok": "#3ddc84",
       "warn": "#ff8c1a"}
OVER_DRIVER = {"warned": ("WARNING", "Drive carefully", "warn"), "free": ("YOU MAY GO", "Have a good drive", "ok"),
               "late": ("YOU MAY GO", "The officer took too long", "ok"), "cancelled": ("YOU MAY GO", "The officer ended the stop", "ok"),
               "arrested": ("ARRESTED", "Your stars are gone", "danger"), "lost": ("YOU GOT AWAY", "You keep your stars", "warn")}
OVER_OFFICER = {"warned": ("STOP DONE", "Warning given", "ok"), "fined": ("STOP DONE", "Fine given", "ok"),
                "free": ("STOP DONE", "The driver may go", "ok"), "arrested": ("STOP DONE", "Arrested", "ok"),
                "late": ("STOP ENDED", "It took too long: the driver may go", "warn"), "cancelled": ("STOP ENDED", "", "warn"),
                "lost": ("STOP ENDED", "The driver got away", "warn"), "left": ("STOP ENDED", "The driver left the game", "warn"),
                "noanswer": ("STOP ENDED", "The driver did not see your signal", "warn")}

ES = {
    "PULL OVER": "PARA A UN LADO", "{0} wants you to stop. Park at the side.": "{0} quiere que pares. Aparca a un lado.",
    "WAIT HERE": "ESPERA AQUÍ", "The officer is coming to you": "El policía viene hacia ti",
    "The officer decides. Press {0} to answer.": "El policía decide. Pulsa {0} para responder.",
    "POLICE CHASE": "PERSECUCIÓN", "You drove off: more stars. Stop to give up.": "Has huido: más estrellas. Para y ríndete.",
    "WARNING": "AVISO", "Drive carefully": "Conduce con cuidado", "YOU MAY GO": "PUEDES IRTE",
    "Have a good drive": "Buen viaje", "The officer took too long": "El policía ha tardado demasiado",
    "The officer ended the stop": "El policía ha terminado el control", "ARRESTED": "DETENIDO",
    "Your stars are gone": "Ya no tienes estrellas", "YOU GOT AWAY": "HAS ESCAPADO", "You keep your stars": "Conservas tus estrellas",
    "FINE {0}": "MULTA {0}", "You may drive on": "Puedes seguir", "STOP DONE": "CONTROL TERMINADO", "STOP ENDED": "CONTROL TERMINADO",
    "Warning given": "Aviso dado", "Fine given": "Multa puesta", "The driver may go": "El piloto puede irse", "Arrested": "Detenido",
    "It took too long: the driver may go": "Ha tardado demasiado: el piloto puede irse", "The driver got away": "El piloto ha escapado",
    "The driver left the game": "El piloto ha salido del juego", "The driver did not see your signal": "El piloto no ha visto tu señal",
    "SIGNAL SENT": "SEÑAL ENVIADA", "Stay close to {0}": "Quédate cerca de {0}", "WAITING FOR {0}": "ESPERANDO A {0}",
    "They have to stop now": "Tiene que parar ahora", "{0} STOPPED": "{0} HA PARADO", "Park next to them": "Aparca a su lado",
    "Press {0} and decide": "Pulsa {0} y decide", "CHASE {0}": "PERSIGUE A {0}", "{0} m ahead": "a {0} m, delante",
    "{0} m behind you": "a {0} m, detrás de ti", "{0} m to the left": "a {0} m, a la izquierda", "{0} m to the right": "a {0} m, a la derecha",
    "CHECKPOINT": "CONTROL DE POLICÍA", "{0} m: slow down to {1} km/h": "a {0} m: baja a {1} km/h",
    "Signal sent": "Señal enviada", "Papers checked": "Papeles comprobados", "Stop ended": "Control terminado",
    "Checkpoint changed": "Control cambiado", "Answer sent": "Respuesta enviada", "You turned yourself in": "Te has entregado",
    "Thanks for the rating": "Gracias por la nota", "chilleddvs.com unreachable": "chilleddvs.com no responde",
    "Sorry, officer": "Lo siento, agente", "I am in a hurry": "Tengo prisa", "That was not me": "No he sido yo", "Okay": "Vale",
    "Thank you": "Gracias", "Your answer": "Tu respuesta", "Police stop": "Control de policía",
    "{0} says: {1}": "{0} dice: {1}", "Too fast: {0} km/h where {1} is allowed": "Demasiado rápido: {0} km/h donde el límite es {1}",
    "No proof of speeding: no fine for that": "Sin prueba de exceso de velocidad: sin multa por eso",
    "Papers: licence OK, not wanted": "Papeles: licencia en regla, sin estrellas",
    "Papers: licence OK, wanted, stars: {0}": "Papeles: licencia en regla, buscado, estrellas: {0}",
    "Papers: licence suspended, not wanted": "Papeles: licencia suspendida, sin estrellas",
    "Papers: licence suspended, wanted, stars: {0}": "Papeles: licencia suspendida, buscado, estrellas: {0}",
    "Papers: not checked yet": "Papeles: sin comprobar", "Check papers": "Pedir papeles", "Warning": "Aviso", "Fine {0}": "Multa {0}",
    "Let go": "Dejar ir", "Arrest": "Detener", "End stop": "Terminar",
    "Park within {0} m and stop your car to decide.": "Aparca a menos de {0} m y para tu coche para decidir.",
    "How was {0}?": "¿Qué tal {0}?", "1 = bad, 5 = great. Only the average is shown.": "1 = mal, 5 = genial. Solo se ve la media.",
    "Turn yourself in": "Entrégate", "Costs {0}. Your stars are gone at once.": "Cuesta {0}. Pierdes las estrellas al momento.",
    "Sure? Press again": "¿Seguro? Pulsa otra vez", "Drivers near you": "Pilotos cerca de ti", "Pull over": "Parar",
    "Ctrl+{0}: pull over the driver ahead": "Ctrl+{0}: parar al piloto de delante", "Set up checkpoint": "Poner control",
    "End checkpoint": "Quitar control", "Nobody near you": "Nadie cerca de ti",
    "Drive up behind a driver, or set up a checkpoint and wait.": "Acércate por detrás a un piloto, o pon un control y espera.",
    "Checkpoint: {0} min left": "Control: quedan {0} min", "Rating {0} of 5": "Nota: {0} de 5",
    "{0} stops today, {1} of {2} paid": "{0} controles hoy, {1} de {2} pagados",
    "Police may stop me": "La policía me puede parar", "Off: no stops, no checkpoints.": "Si lo apagas: sin controles ni paradas.",
    "Other drivers on duty can ask you to stop. Always fair: only with this on.":
        "Otros pilotos de servicio pueden pedirte que pares. Siempre justo: solo con esto encendido.",
    "Finish the stop first": "Termina primero el control", "Last police stops": "Últimos controles",
    "warning": "aviso", "fine": "multa", "let go": "sin multa", "drove off": "huyó", "Go on police duty first": "Ponte de servicio primero",
    "Sign in first: F7 > Settings > Sign in with Steam": "Inicia sesión primero: F7 > Ajustes > Iniciar sesión con Steam",
    "not in the demo": "no en la demo", "One moment": "Un momento",
    # what the website answers when a wish is refused
    "police stops are not open yet": "los controles de policía aún no están abiertos",
    "your app is not sending your position: drive with it running": "tu app no envía tu posición: conduce con ella abierta",
    "go on police duty first": "ponte de servicio primero", "drive on duty a little first": "conduce un poco de servicio primero",
    "finish your stop first": "termina primero tu control", "nobody close ahead of you": "no hay nadie cerca delante de ti",
    "more than one driver uses that name": "varios pilotos usan ese nombre",
    "that driver is not on the road right now": "ese piloto no está en la carretera ahora",
    "get closer: within {0} m": "acércate: a menos de {0} m", "stop your own car first": "para primero tu coche",
    "the driver has to stop first": "el piloto tiene que parar primero", "there is no stop going on": "no hay ningún control en marcha",
    "this driver drove off: only an arrest now": "este piloto ha huido: ahora solo puedes detenerlo",
    "this driver is not wanted: warn, fine or let go": "este piloto no está buscado: aviso, multa o dejar ir",
    "one moment: the station is still writing down that they drove off": "un momento: la comisaría aún está anotando la huida",
    "no proof for a fine: warn or let go": "sin pruebas para multar: aviso o dejar ir",
    "the proof is only enough for a level {0} fine": "las pruebas solo dan para una multa de nivel {0}",
    "this driver does not take part in police stops": "este piloto no participa en los controles",
    "that is a colleague on duty": "es un compañero de servicio", "another officer has this driver": "otro policía está con este piloto",
    "this driver is new here: no police stops yet": "este piloto es nuevo: todavía sin controles",
    "this driver is on the race track: leave them alone": "este piloto está en el circuito: déjalo tranquilo",
    "no checkpoints on the race track": "no se ponen controles en el circuito",
    "you just stopped this driver: leave them alone for a while": "acabas de parar a este piloto: déjalo tranquilo un rato",
    "this driver was just stopped: leave them alone for a while": "a este piloto lo acaban de parar: déjalo tranquilo un rato",
    "this driver was stopped enough today": "a este piloto ya lo han parado bastante hoy",
    "you made {0} stops today: that is the limit": "has hecho {0} controles hoy: ese es el límite",
    "you stopped this driver enough today: no more fines": "ya has parado bastante a este piloto hoy: no más multas",
    "an officer already wants you to stop: pull over": "un policía ya quiere que pares: para a un lado",
    "you are not wanted": "no estás buscado", "stop your car first": "para primero tu coche",
    "sent already: one moment": "ya enviado: un momento", "there is no stop to rate": "no hay ningún control que valorar",
    "you have no checkpoint": "no tienes ningún control", "you already have a checkpoint": "ya tienes un control",
    "stop your car where you want the checkpoint": "para tu coche donde quieras el control",
    "wait {0} minutes between checkpoints": "espera {0} minutos entre controles",
    "there is another checkpoint close by": "hay otro control cerca",
    "Police stop: {0} got a warning.": "Control: {0} recibe un aviso.", "Police stop: {0} may drive on.": "Control: {0} puede seguir.",
    "Police stop: {0} pays {1}.": "Control: {0} paga {1}.", "Police stop: {0} got a warning. {1} for you.": "Control: {0} recibe un aviso. {1} para ti.",
    "Police stop: {0} may drive on. {1} for you.": "Control: {0} puede seguir. {1} para ti.",
    "Police stop: {0} pays {1}. {2} for you.": "Control: {0} paga {1}. {2} para ti.",
    "You turned yourself in: {0}. Your stars are gone.": "Te has entregado: {0}. Ya no tienes estrellas.",
    "Thanks: your rating is in.": "Gracias: tu nota está guardada.",
    # the voice
    "Police. Pull over.": "Policía. Para a un lado.", "Police checkpoint ahead. Slow down.": "Control de policía delante. Baja la velocidad.",
    "The driver stopped.": "El piloto ha parado.", "The driver drove off.": "El piloto ha huido.", "You may go.": "Puedes irte.",
    # the career's money rows
    "police stop: {0}": "control de policía: {0}", "police stop by {0}: fine {1}": "control de {0}: multa {1}",
    "drove off from a police stop by {0}": "huyó de un control de {0}", "turned yourself in: fine {0}": "te entregaste: multa {0}",
}
try:
    import evo_i18n
    if callable(getattr(evo_i18n, "add", None)):
        evo_i18n.add(ES)
except Exception:                    # pragma: no cover - no Spanish, never no app
    pass


def _d(v):
    return v if isinstance(v, dict) else {}


def _t(v, n=60):
    s = v if isinstance(v, str) else ""
    return "".join(ch if ch.isprintable() else " " for ch in s).strip()[:n]


def _n(v, default=0.0):
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    return v if ok else default


def where(s, x, z, d):
    """'{d} m ahead / behind you / to the left / to the right' of the car s (x east, z south, h = travel direction)."""
    d, h = int(round(_n(d) / 10.0) * 10), s.get("h") if s else None
    if h is None:
        return f"{d} m ahead"
    dx, dz = _n(x) - s["x"], _n(z) - s["z"]
    f, r = dx * math.cos(h) + dz * math.sin(h), -dx * math.sin(h) + dz * math.cos(h)
    if abs(f) >= abs(r):
        return f"{d} m ahead" if f >= 0 else f"{d} m behind you"
    return f"{d} m to the right" if r > 0 else f"{d} m to the left"


class Banner:
    """The message at the top of the screen: its own click-through window, never takes the focus."""
    W, H = 560, 96

    def __init__(self, root, host, screen=None):
        import tkinter as tk
        import tkinter.font as tkfont
        self.host, self.shown, self.key = host, False, None
        sw, sh = screen or (root.winfo_screenwidth(), root.winfo_screenheight())
        self.k = k = max(0.67, min(2.0, sh / 1080.0))
        self.w, self.h = int(self.W * k), int(self.H * k)
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{self.w}x{self.h}+{(sw - self.w) // 2}+{int(sh * 0.17)}")
        self.cv = tk.Canvas(self.win, width=self.w, height=self.h, bg=PAL["bg"], highlightthickness=0, bd=0)
        self.cv.pack()
        fam = set(tkfont.families(root))
        head = next((n for n in ("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold") if n in fam), "Arial")
        text = "Segoe UI" if "Segoe UI" in fam else "Arial"
        self.fonts = [tkfont.Font(root=root, family=f, size=-int(px * k)) for f, px in ((head, 32), (text, 17), (head, 40))]

    def _fit(self, s, font, w):
        try:
            import evo_i18n
            s = evo_i18n.tr(s)
        except Exception:
            pass
        while s and font.measure(s) > w:
            s = s[:-2].rstrip() + "\u2026" if len(s) > 2 else ""
        return s

    def draw(self, m):
        """m = {title, sub, tone, left (seconds or None)}; drawn only when it changed."""
        key = (m["title"], m["sub"], m["tone"], m.get("left"))
        if key != self.key:
            self.key = key
            cv, k, col = self.cv, self.k, PAL[m["tone"]]
            cv.delete("all")
            cv.create_rectangle(0, 0, self.w, self.h, fill=PAL["bg"], outline=col, width=max(2, int(3 * k)))
            cv.create_rectangle(0, 0, int(10 * k), self.h, fill=col, outline="")
            right = int((110 if m.get("left") is not None else 20) * k)
            x, w = int(26 * k), self.w - int(26 * k) - right
            cv.create_text(x, int(34 * k), text=self._fit(m["title"], self.fonts[0], w), anchor="w", font=self.fonts[0], fill=col)
            cv.create_text(x, int(70 * k), text=self._fit(m["sub"], self.fonts[1], w), anchor="w", font=self.fonts[1], fill=PAL["fg"])
            if m.get("left") is not None:
                cv.create_text(self.w - int(18 * k), self.h // 2, text=f"{m['left']} s", anchor="e", font=self.fonts[2],
                               fill=PAL["fg"])
        if not self.shown:
            self.win.deiconify()
            self.shown = True
            try:                                 # like the roleplay overlay: clicks go through to the game
                u, hwnd = self.host._u32(), self.host._frame_hwnd(self.win)
                u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20)
                u.SetLayeredWindowAttributes(hwnd, 0, 240, 0x2)
            except Exception:
                pass
        self.win.lift()
        self.win.update_idletasks()

    def hide(self):
        if self.shown:
            self.win.withdraw()
            self.shown = False


class StopsApp:
    """Glue between RPMode (mode) and the website's stops: one per app run."""

    def __init__(self, mode, banner=None, screen=None):
        self.mode, self.view, self.view_t, self.sent = mode, {}, -1e9, collections.deque()
        self.seen, self.said, self.jumped, self.sure = "", set(), "", -1e9
        self.key_down, self.tick_at, self.menu_was = False, 0.0, ""
        self.banner = banner
        if banner is None and mode.root is not None:
            try:
                self.banner = Banner(mode.root, mode.host, screen)
            except Exception as e:                # no window: this app never says it shows stops
                mode.host._say(f"police stops: no banner: {e!r}")

    # -- the state
    def rules(self):
        r = _d(getattr(self.mode.core, "stop_rules", None))
        return r if r.get("enabled") is True else None

    def on(self):
        """The career has them on, the own switch is on, and this app can show a stop."""
        core = self.mode.core
        return bool(self.rules()) and self.mode.c.get("rp_stops", True) is True and core.share and core.rules_on \
            and not core.away and self.banner is not None and bool(self.mode.net.signed)

    def fresh(self):
        return self.view if self.mode.clock() - self.view_t <= FRESH_S else {}

    def stop(self):
        """The running stop, or None (a finished one is only for the banner)."""
        st = _d(self.fresh().get("stop"))
        return st if st.get("phase") in ("signal", "pull", "stopped", "chase") else None

    def left(self, st):
        return max(0, int(_n(st.get("left_s")) - (self.mode.clock() - self.view_t)))

    def busy(self):
        return bool(self.sent) and self.mode.clock() - self.sent[-1][1] < BUSY_S

    # -- the position post
    def body(self, body):
        if body is None or body.get("mode") or not self.on():
            return body
        body["stops"] = 1
        if self.seen:
            body["stop_seen"] = self.seen
        return body

    def on_pos(self, status, j):
        if status != 200 or not isinstance(j, dict) or j.get("ok") is not True:
            return
        was = _d(self.view.get("stop"))
        v = _d(j.get("stops"))
        self.view, self.view_t = v, self.mode.clock()
        st = _d(v.get("stop"))
        voice, now = self.mode.core.voice, self.mode.clock()
        if st and (st.get("id"), st.get("phase")) != (was.get("id"), was.get("phase")):
            say = {("driver", "signal"): "Police. Pull over.", ("driver", "over"): "You may go.",
                   ("officer", "stopped"): "The driver stopped.", ("officer", "chase"): "The driver drove off."
                   }.get((st.get("role"), st.get("phase")))
            if say and (st["phase"] != "over" or st.get("code") in ("warned", "fined", "free", "late", "cancelled")):
                voice.say(say, now=now)
        for c in v.get("cps") if isinstance(v.get("cps"), list) else []:
            c = _d(c)
            key = (c.get("x"), c.get("z"))
            if c.get("mine") is not True and key not in self.said:
                self.said.add(key)
                voice.say("Police checkpoint ahead. Slow down.", now=now)

    def fast(self):
        """Post every 2 s also while standing still: a stop is going on."""
        return self.stop() is not None

    # -- wishes
    def send(self, op, **kw):
        mode, fn = self.mode, getattr(self.mode.net, "stops", None)
        if self.busy():
            return self._toast("wait", "One moment")
        if not callable(fn):
            return self._toast("info", "not in the demo")
        if not fn(dict({"op": op}, **kw)):
            return self._toast("err", "Sign in first: F7 > Settings > Sign in with Steam")
        self.sent.append((op, mode.clock()))
        mode.core.version += 1

    def on_answer(self, status, j):
        op = self.sent.popleft()[0] if self.sent else ""
        j, mode = _d(j), self.mode
        if status == 200 and j.get("ok") is True:
            it = _d(j.get("item"))
            res = _t(it.get("result"), 120)
            if it.get("status") == "failed":
                self._toast("err", res or "refused")
            else:
                self._toast("ok", res if res and it.get("status") == "done" and op != "arrest" else DONE.get(op, "Okay"))
        elif status is None:
            self._toast("err", "chilleddvs.com unreachable")
        else:
            self._toast("err", _t(j.get("error"), 160) or str(status))
        if mode.net.status == "ok":             # see at once what changed
            mode.net.next_at = min(mode.net.next_at, mode.clock() + 1.0)

    def _toast(self, kind, text):
        self.mode.core.toast(kind, text)

    # -- every loop
    def tick(self, now):
        if now - self.tick_at < 0.1:
            return
        self.tick_at = now
        self._key()
        menu = self.mode.menu
        state = getattr(menu, "state", "") if menu is not None else ""
        st = self.stop()
        if state == "menu" and self.menu_was != "menu" and st and st.get("phase") in ("stopped", "chase") \
                and self.jumped != st.get("id"):
            self.jumped = st.get("id")           # F7 during a stop opens where it goes on, once
            menu.go("rp_police")
        self.menu_was = state
        m = self.model()
        if m is None or self.banner is None or (state == "menu" and m["over_menu"] is False):
            if self.banner is not None:
                self.banner.hide()
            self.seen = ""
            return
        self.banner.draw(m)
        self.seen = m["id"]

    def _key(self):
        host, codes = self.mode.host, getattr(self.mode.host, "VK_CODES", None)
        fn = getattr(host, "_key_is_down", None)
        if fn is None or not codes or not self.on() or not self.mode.core.duty.on:
            self.key_down = False
            return
        vk = codes.get(self.hotkey())
        down = bool(vk) and bool(fn(0x11)) and bool(fn(vk))
        if down and not self.key_down and self.stop() is None:
            self.send("stop")
        self.key_down = down

    def hotkey(self):
        return str(self.mode.c.get("rp_stop_key") or KEY).upper()

    def model(self):
        """What the banner shows now: {id, title, sub, tone, left, over_menu} or None."""
        if not self.on():
            return None
        v = self.fresh()
        st = _d(v.get("stop"))
        key = self.mode.menu_key()
        name = _t(st.get("name"), 24)

        def out(title, sub, tone, left=None, over_menu=False):
            return {"id": _t(st.get("id"), 16), "title": title, "sub": sub, "tone": tone, "left": left, "over_menu": over_menu}
        ph = st.get("phase")
        if ph == "over":
            code = st.get("code")
            if st.get("role") == "driver" and code == "fined":
                return out("FINE " + self.money(st.get("fine")), "You may drive on", "warn")
            row = (OVER_DRIVER if st.get("role") == "driver" else OVER_OFFICER).get(code)
            return out(*row) if row else None
        if st.get("role") == "driver":
            if ph in ("signal", "pull"):
                left = self.left(st) if ph == "pull" else int(_n(self.rules().get("pull_s"), 40))
                return out("PULL OVER", f"{name} wants you to stop. Park at the side.", "police", left, True)
            if ph == "stopped":
                return out("WAIT HERE", f"The officer decides. Press {key} to answer." if st.get("there") is True
                           else "The officer is coming to you", "police", self.left(st))
            if ph == "chase":
                return out("POLICE CHASE", "You drove off: more stars. Stop to give up.", "danger", None, True)
        elif st.get("role") == "officer":
            if ph == "signal":
                return out("SIGNAL SENT", f"Stay close to {name}", "police")
            if ph == "pull":
                return out(f"WAITING FOR {name}", "They have to stop now", "police", self.left(st))
            if ph == "stopped":
                return out(f"{name} STOPPED", f"Press {key} and decide" if st.get("can") is True else "Park next to them", "ok",
                           self.left(st))
            if ph == "chase":
                return out(f"CHASE {name}", f"Press {key} and decide" if st.get("can") is True else
                           where(self.mode.core.sample, st.get("x"), st.get("z"), st.get("d")), "danger", self.left(st))
        s = self.mode.core.sample
        for c in v.get("cps") if isinstance(v.get("cps"), list) else []:
            c = _d(c)
            if c.get("mine") is True or not s:
                continue
            d = math.hypot(_n(c.get("x")) - s["x"], _n(c.get("z")) - s["z"])
            return out("CHECKPOINT", f"{int(round(d / 10.0) * 10)} m: slow down to {int(_n(c.get('limit'), 50))} km/h", "warn")
        return None

    def money(self, n):
        import evo_rp_app as A
        return A.fmt_eur(_n(n), self.mode.core.currency)

    # -- F7 > Police, below the duty card
    def draw(self, ui, x, y, w):
        st = self.stop()
        if st:
            return self._draw_stop(ui, st, x, y, w)
        y = self._draw_rate(ui, x, y, w)
        core = self.mode.core
        if core.duty.on:
            return self._draw_officer(ui, x, y, w)
        if core.wanted() and self.on():
            y = self._draw_turnin(ui, x, y, w)
        return self._draw_driver(ui, x, y, w)

    def _btn(self, ui, x, y, w, label, op=None, kind="ghost", **kw):
        ok = op is not None and not self.busy()
        ui.paint.button(x, y, w, 36, label, (lambda: self.send(op, **kw)) if ok else None, kind, 12)

    def _draw_stop(self, ui, st, x, y, w):
        P, p, r = ui.pal, ui.paint, self.rules() or {}
        name, m = _t(st.get("name"), 30), self.model() or {"title": "", "sub": ""}
        ui.card(x, y, w, 84, accent=True)
        p.text(x + 20, y + 14, m["title"], ui.COND, 26, P["fg"], maxw=w - 160)
        p.text(x + 20, y + 50, m["sub"], ui.TEXT, 14, P["muted"], maxw=w - 160)
        if m.get("left") is not None:
            p.text(x + w - 20, y + 42, f"{m['left']} s", ui.COND, 30, P["fg"], anchor="e")
        y += 96
        if st.get("role") == "driver":
            p.text(x, y, "Your answer", ui.COND, 19, P["fg"])
            y += 32
            bw = (w - 4 * 10) / 5
            for i, (k, text) in enumerate(REPLIES):
                self._btn(ui, x + i * (bw + 10), y, bw, text, "reply" if st.get("phase") in ("pull", "stopped") else None,
                          "primary" if st.get("reply") == k else "ghost", key=k)
            return
        ui.card(x, y, w, 118)
        level, pp = int(_n(st.get("level"))), st.get("papers")
        p.text(x + 20, y + 16, f"Too fast: {int(_n(st.get('kmh')))} km/h where {int(_n(st.get('limit')))} is allowed"
               if _n(st.get("kmh")) else "No proof of speeding: no fine for that", ui.TEXT, 14,
               P["warn"] if _n(st.get("kmh")) else P["muted"], maxw=w - 40)
        if isinstance(pp, dict):
            n = int(_n(pp.get("wanted")))
            text = f"Papers: licence {'OK' if pp.get('licence') == 'ok' else 'suspended'}, " + \
                (f"wanted, stars: {n}" if n else "not wanted")
        else:
            text = "Papers: not checked yet"
        p.text(x + 20, y + 48, text, ui.TEXT, 14, P["fg"] if pp else P["muted"], maxw=w - 40)
        if SAID.get(st.get("reply")):
            p.text(x + 20, y + 80, f"{name} says: {SAID[st['reply']]}", ui.TEXT, 14, P["fg"], maxw=w - 40)
        y += 130
        can, chase = st.get("can") is True, st.get("phase") == "chase"
        go = can and not chase
        bw = (w - 3 * 12) / 4
        cells = [("Check papers", "papers" if go else None, "ghost", {}), ("Warning", "warn" if go else None, "ghost", {}),
                 ("Let go", "letgo" if go else None, "ghost", {}),
                 ("Arrest", "arrest" if can and _n(st.get("wanted")) >= 1 else None, "bad", {})]
        fines = r.get("fine") if isinstance(r.get("fine"), list) else []
        cells += [(f"Fine {self.money(f)}", "fine" if go and i < level else None, "primary", {"level": i + 1})
                  for i, f in enumerate(fines[:3])]
        cells.append(("End stop", "stop_cancel", "ghost", {}))
        for i, (label, op, kind, kw) in enumerate(cells):
            self._btn(ui, x + (i % 4) * (bw + 12), y + (i // 4) * 48, bw, label, op, kind, **kw)
        y += 104
        if not can:
            p.text(x, y, f"Park within {int(_n(r.get('near_m'), 40))} m and stop your car to decide.", ui.TEXT, 13, P["muted"], maxw=w)

    def _draw_rate(self, ui, x, y, w):
        row = _d(self.fresh().get("rate"))
        if not row or not self.on():
            return y
        P, p = ui.pal, ui.paint
        ui.card(x, y, w, 72, accent=True)
        p.text(x + 20, y + 14, f"How was {_t(row.get('name'), 24)}?", ui.TEXT, 15, P["fg"], bold=True, maxw=w - 380)
        p.text(x + 20, y + 42, "1 = bad, 5 = great. Only the average is shown.", ui.TEXT, 12.5, P["muted"], maxw=w - 380)
        for n in range(1, 6):
            self._btn(ui, x + w - 340 + (n - 1) * 64, y + 18, 56, str(n), "rate", "ghost", id=row.get("id"), stars=n)
        return y + 84

    def _draw_turnin(self, ui, x, y, w):
        import evo_rp as R
        P, p, core = ui.pal, ui.paint, self.mode.core
        fine = _n(R.bust_amounts(core.wanted(), core.rules).get("fine")) * _n(self.rules().get("turnin_pct"), 60) // 100
        sure = self.mode.clock() - self.sure < SURE_S
        ui.card(x, y, w, 72)
        p.text(x + 20, y + 14, "Turn yourself in", ui.TEXT, 15, P["fg"], bold=True, maxw=w - 280)
        p.text(x + 20, y + 42, f"Costs {self.money(fine)}. Your stars are gone at once.", ui.TEXT, 12.5, P["muted"], maxw=w - 280)

        def press():
            if self.mode.clock() - self.sure < SURE_S:
                self.sure = -1e9
                return self.send("turnin")
            self.sure = self.mode.clock()
            ui.render()
        p.button(x + w - 240, y + 18, 220, 36, "Sure? Press again" if sure else "Turn yourself in",
                 None if self.busy() else press, "bad" if sure else "primary", 12)
        return y + 84

    def _draw_officer(self, ui, x, y, w):
        P, p, core, v = ui.pal, ui.paint, self.mode.core, self.fresh()
        page = self.mode.page
        mine = _d(_d(_d(core.mine).get("police")).get("stops"))
        line = [f"{int(_n(mine.get('today')))} stops today, {int(_n(mine.get('paid_today')))} of "
                f"{int(_n(self.rules().get('reward_day')))} paid"]
        if _n(mine.get("rating")):
            line.append(f"Rating {mine['rating']} of 5")
        p.text(x, y, "Drivers near you", ui.COND, 19, P["fg"])
        p.text(x + w, y + 4, " \u00b7 ".join(line), ui.TEXT, 12.5, P["muted"], anchor="ne", maxw=w - 260)
        y += 32
        if self.mode.c.get("rp_stops", True) is not True:       # why nothing works here, and the switch to change it
            y = self._draw_switch(ui, x, y, w)
        cp = next((_d(c) for c in (v.get("cps") if isinstance(v.get("cps"), list) else []) if _d(c).get("mine") is True), None)
        p.button(x, y, 220, 36, "End checkpoint" if cp else "Set up checkpoint",
                 None if self.busy() or not self.on() else (lambda: self.send("checkpoint", on=not cp)), "ghost", 12)
        p.text(x + 236, y + 18, f"Checkpoint: {max(1, int(_n(cp.get('left_s')) // 60))} min left" if cp else
               f"Ctrl+{self.hotkey()}: pull over the driver ahead", ui.TEXT, 13, P["muted"], anchor="w", maxw=w - 240)
        y += 48
        near = [_d(n) for n in v.get("near") if _d(n).get("name")] if isinstance(v.get("near"), list) else []
        names = {n["name"] for n in near}
        plates = {o["name"]: o for o in core.plate_targets()}
        bust = {o.get("name"): o for o in core.bust_targets()}
        for name, o in list(bust.items()) + list(plates.items()):      # drivers whose app does not show stops yet
            if name and name not in names:
                names.add(name)
                near.append({"name": name, "d": o.get("d"), "v": o.get("v"), "car": o.get("car"), "stars": o.get("stars"),
                             "why": "this driver does not take part in police stops"})
        if not near:
            ui.notice(x, y, w, 100, "Nobody near you", "Drive up behind a driver, or set up a checkpoint and wait.", "check")
            return
        for i, o in enumerate(sorted(near, key=lambda n: _n(n.get("d"), 1e9))[:max(1, min(5, int((ui.CY + 616 - y) // 62)))]):
            ry = y + i * 62
            ui.card(x, ry, w, 56)
            name, why = _t(o["name"], 40), _t(o.get("why"), 100)
            p.text(x + 18, ry + 18, name, ui.TEXT, 14.5, P["fg"], anchor="w", bold=True, maxw=250)
            p.text(x + 18, ry + 39, why or f"{int(_n(o.get('d')))} m \u00b7 {int(_n(o.get('v')))} km/h \u00b7 {_t(o.get('car'), 30)}",
                   ui.TEXT, 12, P["muted"], anchor="w", maxw=w - 470)
            stars = max(0, min(3, int(_n(o.get("stars")))))
            if stars:
                p.text(x + 280, ry + 18, "\u2605" * stars, ui.HEAD, 15, P["danger"], anchor="w")
            bx = x + w - 140
            p.button(bx, ry + 10, 124, 36, "Pull over", None if why or self.busy() or not self.on() else
                     (lambda n=o["name"]: self.send("stop", target=n)), "primary", 12)
            if core.plates_on():
                bx -= 140
                p.button(bx, ry + 10, 130, 36, "Check plate", (lambda n=o["name"]: page._plate(n)) if _d(plates.get(o["name"])).get("can")
                         else None, "ghost", 12)
            if o["name"] in bust:
                bx -= 110
                p.button(bx, ry + 10, 100, 36, "Bust", (lambda n=o["name"]: page._bust(n)) if bust[o["name"]].get("can") else None,
                         "bad", 12)

    def _draw_switch(self, ui, x, y, w):
        P, p = ui.pal, ui.paint
        want = self.mode.c.get("rp_stops", True) is True
        ui.card(x, y, w, 84)
        p.text(x + 20, y + 16, "Police may stop me", ui.TEXT, 15, P["fg"], bold=True, maxw=w - 120)
        p.text(x + 20, y + 48, "Other drivers on duty can ask you to stop. Always fair: only with this on." if want
               else "Off: no stops, no checkpoints.", ui.TEXT, 13, P["muted"], maxw=w - 120)
        ui.toggle(x + w - 80, y + 28, want, lambda: self.mode.set_setting("rp_stops", not want))
        return y + 98

    def _draw_driver(self, ui, x, y, w):
        P, p, core = ui.pal, ui.paint, self.mode.core
        y = self._draw_switch(ui, x, y, w)
        rows = _d(_d(_d(core.mine).get("police")).get("stops")).get("recent")
        rows = [_d(r) for r in rows if _d(r).get("act") in ACT_WORD][:5] if isinstance(rows, list) else []
        if not rows:
            return
        p.text(x, y, "Last police stops", ui.COND, 19, P["fg"])
        y += 32
        for r in rows:
            p.text(x, y, _t(r.get("at"), 16), ui.TEXT, 13, P["muted"], maxw=150)
            p.text(x + 170, y, _t(r.get("driver"), 30), ui.TEXT, 13, P["fg"], maxw=300)
            p.text(x + 490, y, ACT_WORD[r["act"]], ui.TEXT, 13, P["fg"], maxw=200)
            officer = r.get("role") == "officer"
            n = _n(r.get("pay")) if officer else -_n(r.get("fine"))
            if n:
                p.text(x + w, y, ("+" if n > 0 else "") + self.money(n), ui.HEAD, 13, P["money"] if n > 0 else P["danger"], anchor="ne")
            y += 28
