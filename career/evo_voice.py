"""evo_voice.py - the voice of the ChilledDVS EVO app: what it says, and (off by default) what you say to it.

Speaking (Speaker, used in place of evo_rp_app.Voice): one hidden PowerShell child with two Windows voices, one for
the GPS and one for the rest of the app, each with its own volume and voice. The app keeps the queue itself:
  turn now > turn ahead / camera > an answer to you > app news (jobs, passengers, fuel)
A turn cuts off app news at once; the news is said again from the start when it is still fresh. A line that waited
too long is dropped ("In 300 metres" is wrong three seconds later).

Voice control (Control): hold a key or a wheel button, say one phrase of a fixed list (English or Spanish), let go.
Windows' own offline recogniser (System.Speech) in a second hidden PowerShell child. The microphone is open only
while you hold the button; no sound and no text is kept, written to a file or sent anywhere. Without the recogniser
for the language the F7 page says so, and nothing else changes.

The key is only read (GetAsyncKeyState / WinMM joystick), never sent to the game; the game sees the same press.
Stdlib only.
"""
import ctypes
import math
import os
import queue
import re
import subprocess
import threading
import time

try:
    import evo_i18n as I18N
except Exception:                                    # pragma: no cover
    I18N = None

CREATE_NO_WINDOW = 0x08000000

# ------------------------------------------------------------------------------------------------- settings
VOLS = (0, 40, 70, 100)
SET_KEYS = {"rp_vc_on": (True, False), "rp_vc_lang": ("auto", "en", "es"), "rp_vol_gps": VOLS, "rp_vol_app": VOLS}
FREE_KEYS = ("rp_vc_key", "rp_voice_gps", "rp_voice_app")
KEY_RE = re.compile(r"^(k:([1-9]|[1-9]\d|1\d\d|2[0-4]\d|25[0-4])|j[0-9a-f]{8}:b([1-9]|[12]\d|3[0-2]))$")
DEFAULT_KEY = "k:119"                                 # F8 (F7 menu, F9 / F10 duels, F6 the phone)


def defaults(c):
    c.setdefault("rp_vc_on", False)                   # voice control: off, no microphone, no child process
    c.setdefault("rp_vc_key", DEFAULT_KEY)            # "k:<virtual key>" or "j<usb ids>:b<button>"
    c.setdefault("rp_vc_lang", "auto")                # auto = the app's language
    c.setdefault("rp_vol_gps", 100)
    c.setdefault("rp_vol_app", 100)
    c.setdefault("rp_voice_gps", "")                  # "" = the first Windows voice of the app's language
    c.setdefault("rp_voice_app", "")
    return c


def free_ok(key, value):
    if key == "rp_vc_key":
        return isinstance(value, str) and bool(KEY_RE.match(value))
    return key in FREE_KEYS and isinstance(value, str) and len(value) <= 80 and (value == "" or value.isprintable())


# ------------------------------------------------------------------------------------------------- the words
ES = {
    # the F7 page
    "Voice control": "Control por voz",
    "SPEAKING": "LA APP HABLA",
    "YOU SPEAK": "TÚ HABLAS",
    "Spoken turns and news": "Giros y avisos en voz alta",
    "Windows' own voice, offline": "La voz de Windows, sin internet",
    "GPS volume": "Volumen del GPS",
    "turns and cameras": "giros y radares",
    "App volume": "Volumen de la app",
    "jobs, fuel and answers": "trabajos, gasolina y respuestas",
    "GPS voice": "Voz del GPS",
    "App voice": "Voz de la app",
    "Next voice": "Otra voz",
    "Only one voice on this PC": "Solo hay una voz en este PC",
    "Automatic": "Automática",
    "A turn always goes first. Other news waits.": "Los giros van siempre primero. Lo demás espera.",
    "Hold a button, say a phrase, let go": "Mantén un botón, di una frase y suelta",
    "Talk button": "Botón para hablar",
    "Change": "Cambiar",
    "Press a key or wheel button now (Esc = stop)": "Pulsa ahora una tecla o un botón del volante (Esc = salir)",
    "pick one the game does not use": "elige uno que el juego no use",
    "That one is already used by the app: pick another": "Ese ya lo usa la app: elige otro",
    "Nothing pressed: the button stays the same": "No has pulsado nada: el botón sigue igual",
    "Talk button: {0}": "Botón para hablar: {0}",
    "Your language": "Tu idioma",
    "auto = the app's language": "auto = el idioma de la app",
    "wheel button {0}": "botón {0} del volante",
    "WHAT YOU CAN SAY": "QUÉ PUEDES DECIR",
    "The microphone is on only while you hold the button. Nothing is recorded or sent.":
        "El micrófono solo funciona mientras mantienes el botón. No se graba ni se envía nada.",
    "Off": "Apagado",
    "Starting…": "Iniciando…",
    "Ready: hold {0} and speak": "Listo: mantén {0} y habla",
    "Listening…": "Escuchando…",
    "One moment…": "Un momento…",
    "Windows has no English speech recognition on this PC. Add it in Windows: Settings > Time & Language > Language > "
    "English > Speech recognition. Then switch this off and on.":
        "Windows no tiene reconocimiento de voz en inglés en este PC. Añádelo en Windows: Configuración > Hora e idioma > "
        "Idioma > Inglés > Reconocimiento de voz. Luego apaga y enciende esto.",
    "Windows has no Spanish speech recognition on this PC. Add it in Windows: Settings > Time & Language > Language > "
    "Spanish > Speech recognition. Then switch this off and on.":
        "Windows no tiene reconocimiento de voz en español en este PC. Añádelo en Windows: Configuración > Hora e idioma > "
        "Idioma > Español > Reconocimiento de voz. Luego apaga y enciende esto.",
    "This PC does have English: pick EN.": "Este PC sí tiene inglés: elige EN.",
    "This PC does have Spanish: pick ES.": "Este PC sí tiene español: elige ES.",
    "Windows speech recognition did not start. Switch this off and on to try again.":
        "El reconocimiento de voz de Windows no arrancó. Apaga y enciende esto para probar otra vez.",
    "No microphone found. Plug one in and make it the default in Windows.":
        "No hay micrófono. Conecta uno y ponlo como predeterminado en Windows.",
    "The microphone gives no sound. Check it in Windows.": "El micrófono no da sonido. Revísalo en Windows.",
    # answers
    "I did not get that": "No te he entendido",
    "Pardon? Say it again.": "¿Perdona? Repítelo.",
    "Finish or cancel your job first.": "Primero termina o cancela tu trabajo.",
    "Your job board is not ready yet.": "Tus trabajos aún no están listos.",
    "No jobs of that kind are open now.": "Ahora no hay trabajos de ese tipo.",
    "Taxi: {0} to {1}. Pickup {2} away, pays {3}. Say accept, or taxi for another.":
        "Taxi: de {0} a {1}. Recogida a {2}, pagan {3}. Di aceptar, o taxi para otro.",
    "Delivery: {0} to {1}. Pickup {2} away, pays {3}. Say accept, or delivery for another.":
        "Reparto: de {0} a {1}. Recogida a {2}, pagan {3}. Di aceptar, o reparto para otro.",
    "Say new job first.": "Primero di nuevo trabajo.",
    "Job accepted. Drive to {0}.": "Trabajo aceptado. Conduce a {0}.",
    "That did not work: {0}.": "No ha funcionado: {0}.",
    "Cancel the job? Say yes or no.": "¿Cancelo el trabajo? Di sí o no.",
    "Cancel the licence course? Say yes or no.": "¿Cancelo el curso del carnet? Di sí o no.",
    "Job cancelled.": "Trabajo cancelado.",
    "Course cancelled.": "Curso cancelado.",
    "Route cleared.": "Ruta borrada.",
    "OK, never mind.": "Vale, déjalo.",
    "OK, it stays.": "Vale, sigue igual.",
    "Nothing to cancel.": "No hay nada que cancelar.",
    "There is no question open.": "No hay ninguna pregunta.",
    "You are going to {0}. {1} to go.": "Vas a {0}, a {1}.",
    "You are going to {0}.": "Vas a {0}.",
    "No route. Say take me to, and a village.": "Sin ruta. Di llévame a, y un pueblo.",
    "Route to {0}, {1} away.": "Ruta a {0}, a {1}.",
    "Route to {0}, {1} away. Your job waits, but its clock runs.":
        "Ruta a {0}, a {1}. El trabajo espera, pero su tiempo corre.",
    "No route to {0}: nobody has driven there in the game yet.": "Sin ruta a {0}: nadie ha conducido allí todavía.",
    "I do not know where you are yet. Drive first.": "Aún no sé dónde estás. Conduce un poco.",
    "No petrol station near you.": "No hay gasolineras cerca.",
    "Finish the licence course first.": "Primero termina el curso del carnet.",
    "Stop the car first.": "Primero para el coche.",
    "The F7 menu is off.": "El menú F7 está apagado.",
    "Your garage.": "Tu garaje.",
    "The map.": "El mapa.",
    "You have {0}.": "Tienes {0}.",
    "I do not know your money. Sign in with Steam in F7, Settings.":
        "No sé tu dinero. Inicia sesión con Steam en F7, Ajustes.",
    "You fill the tank in the game, right here. Your career pays.":
        "El depósito se llena en el juego, aquí mismo. Paga tu carrera.",
    "You fill the tank at a petrol station in the game. The nearest is {0} away. Say nearest fuel for the route.":
        "El depósito se llena en una gasolinera del juego. La más cercana está a {0}. Di gasolinera para ir.",
    "You fill the tank at a petrol station in the game.": "El depósito se llena en una gasolinera del juego.",
    "Nobody can come to your car yet. The nearest petrol station is {0} away. Say nearest fuel for the route.":
        "Aún no puede venir nadie a tu coche. La gasolinera más cercana está a {0}. Di gasolinera para ir.",
    "Nobody can come to your car yet.": "Aún no puede venir nadie a tu coche.",
    "Say for example: taxi, nearest fuel, or take me to Adenau.":
        "Di por ejemplo: taxi, gasolinera, o llévame a Adenau.",
    "Roleplay is paused here.": "El roleplay está en pausa aquí.",
    "about {0} metres": "unos {0} metros",
    "about 1 kilometre": "un kilómetro",
    "about {0} kilometres": "unos {0} kilómetros",
    "In 300 metres, turn left.": "En 300 metros, gira a la izquierda.",
    "This is the app voice. Job done.": "Esta es la voz de la app. Trabajo hecho.",
    "Switch the voice on first": "Activa la voz primero",
}
_add = getattr(I18N, "add", None)
if callable(_add):                                   # one shared table once evo_i18n has add()
    try:
        _add(ES)
    except Exception:
        pass


def app_lang():
    return getattr(I18N, "LANG", "en") if I18N is not None else "en"


def T(tpl, *args):
    """(English, Spanish) of one text; an arg is a string or such a pair itself."""
    pair = [(a if isinstance(a, tuple) else (str(a), str(a))) for a in args]
    return tpl.format(*[a[0] for a in pair]), ES.get(tpl, tpl).format(*[a[1] for a in pair])


def L(tpl, *args):
    """One text in the app's language (for the screen)."""
    return T(tpl, *args)[1 if app_lang() == "es" else 0]


def loc(s):
    """A game text (a stop, a refusal) as a pair: the app's own translation while it runs in Spanish."""
    s = str(s or "")
    return s, (I18N.tr(s) if I18N is not None else s)


def far(m):
    m = max(0.0, float(m or 0))
    if m < 950:
        return T("about {0} metres", max(100, int(round(m / 100.0)) * 100))
    km = max(1, int(math.floor(m / 1000.0 + 0.5)))
    return T("about 1 kilometre") if km == 1 else T("about {0} kilometres", km)


def money(n, cur="EUR"):
    n = int(round(float(n or 0)))
    en = f"{n:,}"
    word = "euros" if cur in ("EUR", "", None) else str(cur)
    return f"{en} {word}", f"{en.replace(',', '.')} {word}"


def speakable(text):
    """One line for the voice: printable, no control characters, at most 200 characters."""
    return " ".join("".join(ch if ch.isprintable() else " " for ch in str(text or "")).split())[:200]


# ------------------------------------------------------------------------------------------------- the queue
NOW, GPS, ANSWER, APP = 4, 3, 2, 1
TTL = {"now": 2.5, "far": 3.0, "cam": 4.0, "gps": 6.0, "answer": 10.0, "app": 15.0}
APP_WAIT = 4                                         # app news waiting at most
_NOW_RE = re.compile(r"^(Now (turn|bear|keep|at the|continue) |Brake!|Your stop is just ahead)")
_FAR_RE = re.compile(r"^In \d")
_CAM_RE = re.compile(r"^(Speed camera ahead|Average speed check)")
_GPS_RE = re.compile(r"^(Recalculating|You have arrived|Checkpoint ahead|Turn around|No road to|You reached|Route to )")


def kind_of(text, key=None):
    """What a line is, from its English words (so every part of the app keeps calling say(text))."""
    if isinstance(key, str) and key.startswith("vc:"):
        return "answer"
    t = str(text or "")
    return "now" if _NOW_RE.match(t) else "far" if _FAR_RE.match(t) else "cam" if _CAM_RE.match(t) else \
        "gps" if _GPS_RE.match(t) else "app"


class Lines:
    """The queue, pure: add / done / tick / set_hold give a list of ("stop", channel) and ("say", line)."""
    PRIO = {"now": NOW, "far": GPS, "cam": GPS, "gps": GPS, "answer": ANSWER, "app": APP}

    def __init__(self):
        self.cur, self.wait, self.hold, self.seq = None, [], False, 0
        self.ready = True                             # False while the child still starts: lines wait (and get too old)

    def add(self, kind, en, es, now):
        self.seq += 1
        it = {"id": self.seq, "kind": kind, "prio": self.PRIO[kind], "ch": "g" if self.PRIO[kind] >= GPS else "a",
              "en": en, "es": es, "at": now, "again": False, "t0": 0.0}
        if kind == "now":                             # the turn itself: its "In 300 metres" is old
            self.wait = [w for w in self.wait if w["kind"] not in ("now", "far")]
        elif kind in ("far", "cam", "answer"):        # only the newest of these
            self.wait = [w for w in self.wait if w["kind"] != kind]
        elif kind == "app":
            old = [w for w in self.wait if w["kind"] == "app"]
            if len(old) >= APP_WAIT:
                self.wait.remove(old[0])
        self.wait.append(it)
        return self.pump(now)

    def pump(self, now):
        self.wait = [w for w in self.wait if now - w["at"] <= TTL[w["kind"]]]
        can = [w for w in self.wait if not self.hold or w["prio"] == NOW] if self.ready else []
        if not can:
            return []
        best = min(can, key=lambda w: (-w["prio"], w["id"]))
        out, cur = [], self.cur
        if cur is not None:
            if best["prio"] <= cur["prio"]:
                return []
            out.append(("stop", cur["ch"]))
            self._cut(cur)
        self.wait.remove(best)
        best["t0"] = now
        self.cur = best
        return out + [("say", best)]

    def _cut(self, cur):
        """The line that was cut off: app news and answers are said again, once, while still fresh (pump checks)."""
        if cur["prio"] <= ANSWER and not cur["again"]:
            cur["again"] = True
            self.wait.append(cur)
        self.cur = None

    def done(self, lid, now):
        if self.cur is None or self.cur["id"] != lid:
            return []
        self.cur = None
        return self.pump(now)

    def tick(self, now):
        """A line the child never reported back must not block the next one."""
        if self.cur is not None and now - self.cur["t0"] > 4.0 + len(self.cur["en"]) / 7.0:
            self.cur = None
        return self.pump(now)

    def set_hold(self, on, now):
        """While you talk: quiet (the microphone would hear it), only a turn right now is still said."""
        self.hold = bool(on)
        if on and self.cur is not None and self.cur["prio"] < NOW:
            ch = self.cur["ch"]
            self._cut(self.cur)
            return [("stop", ch)]
        return self.pump(now)


# ------------------------------------------------------------------------------------------------- speaking
_PS_IO = ("$out=New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(),(New-Object System.Text.UTF8Encoding($false))); "
          "$out.AutoFlush=$true; "
          "$in=New-Object System.IO.StreamReader([Console]::OpenStandardInput(),[System.Text.Encoding]::UTF8); ")
# in: "set <g|a> vol 70", "set g voice <name>", "say g <id> <text>", "stop g"; out: "voice <culture>\t<name>", "ready",
# "done <id>". It waits on stdin without using the processor while nothing is said, and ends when the app closes stdin.
PS_SPEAK = ("$ErrorActionPreference='SilentlyContinue'; Add-Type -AssemblyName System.Speech; " + _PS_IO +
            "$v=@{}; $p=@{}; foreach($c in 'g','a'){$v[$c]=New-Object System.Speech.Synthesis.SpeechSynthesizer}; "
            "foreach($x in $v['a'].GetInstalledVoices()){if($x.Enabled){"
            "$out.WriteLine('voice '+$x.VoiceInfo.Culture.Name+[char]9+$x.VoiceInfo.Name)}}; $out.WriteLine('ready'); "
            "$t=$in.ReadLineAsync(); "
            "while($true){"
            "if($p.Count -eq 0){[void]$t.Wait()}; "
            "if($t.IsCompleted){$l=$t.Result; if($null -eq $l){break}; $a=$l.Split([char[]]@(' '),4); $c=$a[1]; "
            "if($v.ContainsKey($c)){$s=$v[$c]; "
            "if($a[0] -eq 'say'){$q=$l.Split([char[]]@(' '),4); $pr=$null; $pr=$s.SpeakAsync($q[3]); "
            "if($null -eq $pr){$out.WriteLine('done '+$q[2])}else{$p[$c]=@($q[2],$pr)}} "
            "elseif($a[0] -eq 'stop'){$p.Remove($c); $s.SpeakAsyncCancelAll()} "
            "elseif($a[0] -eq 'set'){if($a[2] -eq 'vol'){$s.Volume=[int]$a[3]} "
            "elseif($a[2] -eq 'voice'){$s.SelectVoice($a[3])} "
            "elseif($a[2] -eq 'null'){$s.SetOutputToNull()}}}; "
            "$t=$in.ReadLineAsync()}"
            "else{foreach($c in @($p.Keys)){if($p[$c][1].IsCompleted){$i=$p[$c][0]; $p.Remove($c); $out.WriteLine('done '+$i)}}; "
            "Start-Sleep -Milliseconds 15}}; "
            "foreach($c in 'g','a'){$v[$c].SpeakAsyncCancelAll(); $v[$c].Dispose()}")


def _popen_args(script):
    return ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script]


class Child:
    """One hidden PowerShell child: lines in, lines out (on_line(self, text) on its own thread; None = it ended)."""

    def __init__(self, script, on_line, popen=None):
        self.on_line = on_line
        self.lock = threading.Lock()
        self.proc = (popen or subprocess.Popen)(_popen_args(script), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)

    def start(self):
        threading.Thread(target=self._read, daemon=True, name="voice-read").start()

    def _read(self):
        try:
            for raw in self.proc.stdout:
                self.on_line(self, raw.decode("utf-8", "replace").strip("\r\n"))
        except Exception:
            pass
        self.on_line(self, None)

    def send(self, line):
        try:
            with self.lock:
                self.proc.stdin.write((line + "\n").encode("utf-8"))
                self.proc.stdin.flush()
            return True
        except Exception:
            return False

    def close(self):
        """Ends the child without making the app wait: stdin shut, killed when it is still there 2 s later."""
        def reap(p=self.proc):
            try:
                p.stdin.close()
            except Exception:
                pass
            try:
                p.wait(timeout=2)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
            try:
                p.stdout.close()
            except Exception:
                pass
        t = threading.Thread(target=reap, daemon=True, name="voice-stop")
        t.start()
        return t


class Speaker:
    """evo_rp_app.Voice with a real queue: say(text, key, every, now), set_enabled, stop, enabled, failed. Nothing is
    started while it is off. All queue work runs on one worker thread; the game loop only puts lines in."""

    def __init__(self, c, popen=None, clock=time.time, mute=False):
        self.c, self.popen, self.clock, self.mute = c, popen, clock, mute
        self.enabled = c.get("rp_voice") is True
        self.answers = False                          # voice control is on: its answers are said, also with the rest off
        self.quiet = False                            # Control is running a phrase: only its own answer is said
        self.failed, self.spawns, self.last = "", 0, {}
        self.voices = []                              # [(culture, name)] the child reported
        self.child = None
        self.lines, self.ev, self.thread = Lines(), queue.Queue(), None
        self.lines.ready = False

    # -- the app's side
    def set_enabled(self, on):
        self.enabled = bool(on)
        self._power()

    def set_answers(self, on):
        self.answers = bool(on)
        self._power()

    def _power(self):
        if self.enabled or self.answers:
            self.failed, self.spawns = "", 0
            self.warm()
        else:
            self.stop()

    def warm(self):
        """Start the child before the first line, so the first turn is not late."""
        self._put(("start",))

    def say(self, text, key=None, every=0.0, now=None):
        en, es = text if isinstance(text, tuple) else (text, None)
        en = speakable(en)
        kind = kind_of(en, key)
        if not en or not (self.answers if kind == "answer" else self.enabled and not self.quiet):
            return False
        if not self.volume("g" if Lines.PRIO[kind] >= GPS else "a"):
            return False
        now = time.time() if now is None else now
        k = key or en
        if every and now - self.last.get(k, -1e9) < every:
            return False
        self.last[k] = now
        if len(self.last) > 200:
            self.last = {k2: t for k2, t in self.last.items() if now - t < 600}
        if es is None:
            es = I18N.tr(en) if I18N is not None and app_lang() == "es" else en
        self._put(("line", kind, en, speakable(es), self.clock()))
        return True

    def hold(self, on):
        if self.thread is not None:
            self._put(("hold", bool(on)))

    def apply(self):
        """A volume, a voice or the language changed."""
        if self.thread is not None:
            self._put(("conf",))

    def stop(self):
        if self.thread is not None:
            self._put(("stop",))

    def volume(self, ch):
        v = self.c.get("rp_vol_gps" if ch == "g" else "rp_vol_app", 100)
        return int(v) if v in VOLS else 100

    def choices(self):
        """The voices F7 offers: those of the app's language, else all of them."""
        mine = [n for cu, n in self.voices if cu.lower().startswith(app_lang())]
        return mine or [n for _cu, n in self.voices]

    def pick(self, ch):
        """(voice name | "", speaks Spanish) for a channel."""
        want = self.c.get("rp_voice_gps" if ch == "g" else "rp_voice_app") or ""
        have = self.choices()
        name = want if want in have else (have[0] if have else "")
        cu = next((c for c, n in self.voices if n == name), "")
        return name, app_lang() == "es" and cu.lower().startswith("es")

    # -- the worker
    def _put(self, ev):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True, name="rp-voice")
            self.thread.start()
        self.ev.put(ev)

    def _run(self):
        while True:
            try:
                ev = self.ev.get(timeout=0.2 if self.lines.cur or self.lines.wait else None)
            except queue.Empty:
                ev = ("tick",)
            try:
                self._handle(ev)
            except Exception as e:
                self.failed = type(e).__name__

    def _handle(self, ev):
        now = self.clock()
        kind = ev[0]
        if kind == "stop":
            ch, self.child = self.child, None
            self.lines = Lines()
            self.lines.ready = False
            if ch is not None:
                ch.close()
            return
        if kind == "out":
            return self._out(ev[1], ev[2], now)
        if kind == "conf":
            return self._conf()
        if kind == "hold":
            return self._do(self.lines.set_hold(ev[1], now))
        if kind in ("start", "line"):
            if not self._spawn():
                return
        if kind == "line":
            self._do(self.lines.add(*ev[1:4], ev[4]))
        elif kind == "tick":
            self._do(self.lines.tick(now))

    def _spawn(self):
        if self.child is not None:
            return True
        if self.spawns >= 3 or os.name != "nt":
            self.failed = self.failed or "no Windows voice"
            return False
        self.spawns += 1
        self.voices, self.lines.ready = [], False
        try:
            self.child = Child(PS_SPEAK, lambda ch, s: self.ev.put(("out", ch, s)), self.popen)
            self.child.start()
            return True
        except Exception as e:
            self.failed = type(e).__name__
            return False

    def _out(self, ch, line, now):
        if ch is not self.child:                      # an old child's last words
            return
        if line is None:
            self.child, self.lines.ready, self.lines.cur = None, False, None
        elif line.startswith("voice "):
            cu, _, name = line[6:].partition("\t")
            self.voices.append((cu, name))
        elif line == "ready":
            self.lines.ready, self.lines.cur = True, None
            self.failed = "" if self.voices else "no Windows voice"
            self._conf()
            self._do(self.lines.pump(now))
        elif line.startswith("done "):
            self._do(self.lines.done(int(line[5:]), now))

    def _conf(self):
        if not self.lines.ready:
            return
        for ch in "ga":
            if self.mute:                             # tests: the real voice, no sound
                self.child.send(f"set {ch} null 1")
            name, _es = self.pick(ch)
            if name:
                self.child.send(f"set {ch} voice {name}")
            self.child.send(f"set {ch} vol {self.volume(ch)}")

    def _do(self, acts):
        for act in acts:
            if self.child is None:
                return
            if act[0] == "stop":
                self.child.send(f"stop {act[1]}")
            else:
                it = act[1]
                self.child.send(f"say {it['ch']} {it['id']} {it['es'] if self.pick(it['ch'])[1] else it['en']}")


# ------------------------------------------------------------------------------------------------- listening
# in: "lang es", "p <phrase>", "l <lead words>", "v <village>", "load", "go" (button down), "end" (button up)
# out: "have en-US es-ES", "norec", "ready", "nomic", "listening", "heard <0-100> <phrase>", "done <loudest 0-100>", "failed"
# $all / $mk are apart so the tests can put a stand-in recogniser there.
PS_REC_MK = ("$all={[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()}; "
             "$mk={param($r) New-Object System.Speech.Recognition.SpeechRecognitionEngine($r)}; ")
PS_REC_BODY = (
    "$e=$null; $on=$false; $ph=New-Object System.Collections.ArrayList; $le=New-Object System.Collections.ArrayList; "
    "$vi=New-Object System.Collections.ArrayList; "
    "$inst=@(); try{$inst=@(& $all)}catch{}; $out.WriteLine(('have '+(($inst|ForEach-Object{$_.Culture.Name}) -join ' ')).Trim()); "
    "$fin={try{$e.SetInputToNull()}catch{}; $on=$false; $out.WriteLine('done '+$max)}; "
    "$t=$in.ReadLineAsync(); "
    "while($true){"
    "if(-not $on){[void]$t.Wait()}; "
    "if($t.IsCompleted){$l=$t.Result; if($null -eq $l){break}; $c,$x=$l.Split([char[]]@(' '),2); "
    "try{"
    "if($c -eq 'lang'){$r=$inst|Where-Object{$_.Culture.TwoLetterISOLanguageName -eq $x}|Select-Object -First 1; "
    "if($null -eq $r){$out.WriteLine('norec')}else{$cu=$r.Culture; $e=& $mk $r}} "
    "elseif($c -eq 'p'){[void]$ph.Add($x)} elseif($c -eq 'l'){[void]$le.Add($x)} elseif($c -eq 'v'){[void]$vi.Add($x)} "
    "elseif($c -eq 'load' -and $null -ne $e){"
    # nothing is learned from your voice: Windows' own adaptation is switched off for this recogniser
    "foreach($k in 'AdaptationOn','PersistedBackgroundAdaptation'){try{$e.UpdateRecognizerSetting($k,0)}catch{}}; "
    "$b=New-Object System.Speech.Recognition.GrammarBuilder; $b.Culture=$cu; "
    "$b.Append((New-Object System.Speech.Recognition.Choices(,[string[]]$ph.ToArray()))); "
    "$e.LoadGrammar((New-Object System.Speech.Recognition.Grammar($b))); "
    "if($vi.Count -gt 0){$b=New-Object System.Speech.Recognition.GrammarBuilder; $b.Culture=$cu; "
    "$b.Append((New-Object System.Speech.Recognition.Choices(,[string[]]$le.ToArray()))); "
    "$b.Append((New-Object System.Speech.Recognition.Choices(,[string[]]$vi.ToArray()))); "
    "$e.LoadGrammar((New-Object System.Speech.Recognition.Grammar($b)))}; "
    "$e.EndSilenceTimeout=[TimeSpan]::FromMilliseconds(300); "
    "Register-ObjectEvent -InputObject $e -EventName SpeechRecognized -SourceIdentifier r|Out-Null; "
    "Register-ObjectEvent -InputObject $e -EventName RecognizeCompleted -SourceIdentifier c|Out-Null; "
    "$out.WriteLine('ready')} "
    "elseif($c -eq 'go' -and $null -ne $e -and -not $on){$max=0; $off=$null; Get-Event|Remove-Event; $mic=$true; "
    "try{$e.SetInputToDefaultAudioDevice()}catch{$mic=$false; $out.WriteLine('nomic')}; "
    "if($mic){$e.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple); $on=$true; "
    "$t0=[DateTime]::UtcNow; $out.WriteLine('listening')}} "
    "elseif($c -eq 'end' -and $on -and $null -eq $off){$off=[DateTime]::UtcNow; $e.RecognizeAsyncStop()}"
    "}catch{$out.WriteLine('failed'); if($on){try{$e.RecognizeAsyncCancel()}catch{}; . $fin}}; "
    "$t=$in.ReadLineAsync(); continue}; "
    "try{if($e.AudioLevel -gt $max){$max=$e.AudioLevel}}catch{}; $end=$false; "
    "foreach($q in @(Get-Event)){Remove-Event -EventIdentifier $q.EventIdentifier; "
    "if($q.SourceIdentifier -eq 'r'){$r=$q.SourceEventArgs.Result; $out.WriteLine('heard '+[int]($r.Confidence*100)+' '+$r.Text)} "
    "elseif($q.SourceIdentifier -eq 'c'){$end=$true}}; "
    "if($end){. $fin} "
    # the button is up for 2 s and Windows is still busy, or the button never came up: the microphone closes anyway
    "elseif(($null -ne $off -and ([DateTime]::UtcNow-$off).TotalSeconds -gt 2) -or ([DateTime]::UtcNow-$t0).TotalSeconds -gt 15)"
    "{try{$e.RecognizeAsyncCancel()}catch{}; . $fin} "
    "else{Start-Sleep -Milliseconds 15}}; "
    "if($null -ne $e){try{$e.RecognizeAsyncCancel()}catch{}; $e.Dispose()}")


def ps_listen(mk=PS_REC_MK):
    return "$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Speech; " + _PS_IO + mk + PS_REC_BODY


class Listener:
    """The recogniser child. state: off, starting, ready, listening, thinking, norec, failed. events: a queue of
    ("heard", confidence 0..1, phrase), ("done", loudest), ("nomic",) for the main thread."""

    def __init__(self, popen=None, script=None):
        self.popen, self.script = popen, script or ps_listen()
        self.state, self.have, self.child, self.events = "off", [], None, queue.Queue()

    def start(self, lang, phrases, leads=(), villages=()):
        self.stop()
        self.state = "starting"
        try:
            self.child = Child(self.script, self._line, self.popen)
            self.child.start()
        except Exception:
            self.state = "failed"
            return False
        out = [f"lang {lang}"] + [f"p {speakable(p)}" for p in phrases]
        if villages:
            out += [f"l {speakable(p)}" for p in leads] + [f"v {speakable(v)}" for v in villages]
        child = self.child                            # a few hundred short lines: not on the game loop

        def feed():
            for s in out + ["load"]:
                if not child.send(s):
                    return
        threading.Thread(target=feed, daemon=True, name="voice-words").start()
        return True

    def _line(self, ch, s):
        if ch is not self.child:
            return
        if s is None:
            self.child, self.state = None, "failed"
            self.events.put(("done", 0))
            return
        cmd, _, x = s.partition(" ")
        if cmd == "have":
            self.have = x.split()
        elif cmd == "norec":                          # nothing to wait for: the child goes
            self.state, self.child = cmd, None
            ch.close()
        elif cmd == "failed":
            if self.state in ("listening", "thinking"):          # the app waits for this press to end
                self.events.put(("done", 0))
            self.state = cmd
        elif cmd == "ready" and self.state == "starting":
            self.state = "ready"
        elif cmd == "nomic":
            self.state = "ready"
            self.events.put(("nomic",))
        elif cmd == "heard":
            conf, _, text = x.partition(" ")
            self.events.put(("heard", int(conf) / 100.0, text))
        elif cmd == "done":
            if self.state != "failed":
                self.state = "ready"
            self.events.put(("done", int(x or 0)))

    def press(self):
        if self.state != "ready" or self.child is None:
            return False
        self.state = "listening"
        return self.child.send("go")

    def release(self):
        if self.state != "listening" or self.child is None:
            return False
        self.state = "thinking"
        return self.child.send("end")

    def stop(self):
        ch, self.child, self.state = self.child, None, "off"
        return ch.close() if ch is not None else None


# ------------------------------------------------------------------------------------------------- the talk button
class _JOYINFOEX(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in ("size", "flags", "x", "y", "z", "r", "u", "v", "buttons", "number", "pov",
                                               "res1", "res2")]


class _JOYCAPS(ctypes.Structure):
    _fields_ = [("mid", ctypes.c_uint16), ("pid", ctypes.c_uint16), ("rest", ctypes.c_byte * 1024)]


class Joys:
    """Wheels and pads as Windows' WinMM shows them: 16 devices, 32 buttons each. Read only."""

    def __init__(self):
        try:
            self.w = ctypes.WinDLL("winmm")
        except Exception:
            self.w = None

    def ids(self):
        """{"046dc24f": device number} of what is plugged in."""
        out = {}
        if self.w is None:
            return out
        for i in range(16):
            caps = _JOYCAPS()
            if self.buttons(i) is not None and self.w.joyGetDevCapsW(i, ctypes.byref(caps), 728) == 0:
                out.setdefault(f"{caps.mid:04x}{caps.pid:04x}", i)
        return out

    def buttons(self, i):
        if self.w is None:
            return None
        info = _JOYINFOEX()
        info.size, info.flags = ctypes.sizeof(info), 0x80          # JOY_RETURNBUTTONS
        return info.buttons if self.w.joyGetPosEx(i, ctypes.byref(info)) == 0 else None


VK_NAMES = {0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x14: "Caps Lock", 0x20: "Space", 0x21: "Page Up",
            0x22: "Page Down", 0x23: "End", 0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
            0x2D: "Insert", 0x2E: "Delete", 0x91: "Scroll Lock", 0xA0: "Left Shift", 0xA1: "Right Shift", 0xA2: "Left Ctrl",
            0xA3: "Right Ctrl", 0xA4: "Left Alt", 0xA5: "Right Alt"}
VK_ESC = 0x1B
# not to be learned: mouse, Esc, Shift / Ctrl / Alt without a side, the Windows keys
VK_SKIP = {*range(0x01, 0x07), VK_ESC, 0x10, 0x11, 0x12, 0x5B, 0x5C, 0x90}


def key_name(code):
    """What the player reads for a saved button: "F6", "V", "wheel button 7"."""
    code = str(code or "")
    if code.startswith("j"):
        return L("wheel button {0}", code.rpartition(":b")[2])
    vk = int(code[2:]) if KEY_RE.match(code) else 0
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    if 0x30 <= vk <= 0x5A:
        return chr(vk)
    if 0x60 <= vk <= 0x69:
        return f"Num {vk - 0x60}"
    return VK_NAMES.get(vk, f"key {vk}")


class Button:
    """The talk button: poll(now) -> "down", "up" or None. learn() makes the next key or button pressed the new one."""
    SCAN_S, LEARN_S = 5.0, 10.0

    def __init__(self, code, key_down, joys=None):
        self.code, self.key_down = code, key_down
        self.joys = joys if joys is not None else Joys()
        self.held, self.ids, self.scan_at = False, {}, -1e9
        self.taken = set()                            # the app's own keys (F7, the drag keys)
        self.learning, self.learned = None, None      # learning: {"until", "keys", "joys"}; learned: a code, "taken", "none"

    def _ids(self, now):
        if now - self.scan_at >= self.SCAN_S:
            self.scan_at, self.ids = now, self.joys.ids()
        return self.ids

    def is_down(self, now):
        c = self.code
        if c.startswith("k:"):                        # Ctrl + a key belongs to other things in the app
            vk = int(c[2:])
            return self.key_down(vk) and (vk in (0xA2, 0xA3) or not self.key_down(0x11))
        dev, _, b = c[1:].partition(":b")
        i = self.ids.get(dev)
        st = self.joys.buttons(i) if i is not None else None
        if st is None:                                # unplugged, or not looked for yet: every 5 s
            self.ids = {k: v for k, v in self.ids.items() if k != dev}
            i = self._ids(now).get(dev)
            st = self.joys.buttons(i) if i is not None else None
        return bool(st is not None and st >> (int(b) - 1) & 1)

    def learn(self, now):
        keys = {vk for vk in range(8, 255) if vk not in VK_SKIP and self.key_down(vk)}
        self.scan_at, self.learned = -1e9, None
        joys = {d: self.joys.buttons(i) or 0 for d, i in self._ids(now).items()}
        self.learning = {"until": now + self.LEARN_S, "keys": keys, "joys": joys}

    def _learn_poll(self, now):
        ln, got = self.learning, None
        if now >= ln["until"] or self.key_down(VK_ESC):
            got = "none"
        for vk in range(8, 255):
            if got or vk in VK_SKIP:
                continue
            if not self.key_down(vk):
                ln["keys"].discard(vk)                # held when learning began: counts after it was let go
            elif vk not in ln["keys"]:
                got = "taken" if vk in self.taken else f"k:{vk}"
        for d, i in self.ids.items():
            st = self.joys.buttons(i)
            if got or st is None:
                continue
            new = st & ~ln["joys"].get(d, 0)
            ln["joys"][d] = ln["joys"].get(d, 0) & st
            if new:
                got = f"j{d}:b{(new & -new).bit_length()}"
        if got:
            self.learning, self.learned = None, got
            if got not in ("none", "taken"):
                self.code, self.held = got, True      # still pressed: it must come up before it talks

    def poll(self, now, allowed=True):
        if self.learning is not None:
            self._learn_poll(now)
            return None
        down = self.is_down(now)
        if self.held is True and down:                # learned just now, or pressed while not allowed: wait for "up"
            return None
        if self.held == "talk":
            if down and allowed:
                return None
            self.held = down
            return "up"
        self.held = False
        if down:
            self.held = "talk" if allowed else True
            return "down" if allowed else None
        return None


# ------------------------------------------------------------------------------------------------- the phrases
PHRASES = {
    "en": {
        "job": ("new job", "next job", "another job", "find me a job"),
        "taxi": ("taxi", "new taxi", "taxi job"),
        "delivery": ("delivery", "new delivery", "delivery job"),
        "accept": ("accept", "accept the job", "take it"),
        "cancel": ("cancel", "cancel the job", "cancel the route", "never mind"),
        "yes": ("yes", "yes please"),
        "no": ("no", "no thanks"),
        "where": ("where am I going", "where do I go"),
        "fuel": ("nearest fuel", "nearest petrol station", "nearest gas station", "I need fuel"),
        "garage": ("garage", "open the garage", "my garage"),
        "money": ("how much money do I have", "my money"),
        "fill": ("fill the tank", "fill it up"),
        "map": ("open the map", "show the map"),
        "help": ("call for help", "I need help"),
        "what": ("what can I say",),
    },
    "es": {
        "job": ("nuevo trabajo", "otro trabajo", "busca un trabajo", "dame un trabajo"),
        "taxi": ("taxi", "nuevo taxi", "trabajo de taxi"),
        "delivery": ("reparto", "nuevo reparto", "trabajo de reparto"),
        "accept": ("aceptar", "acepto", "acepta el trabajo", "lo cojo"),
        "cancel": ("cancelar", "cancela el trabajo", "cancela la ruta", "déjalo"),
        "yes": ("sí", "sí por favor"),
        "no": ("no", "no gracias"),
        "where": ("adónde voy", "dónde voy"),
        "fuel": ("gasolinera", "gasolinera más cercana", "necesito gasolina"),
        "garage": ("garaje", "abre el garaje", "mi garaje"),
        "money": ("cuánto dinero tengo", "mi dinero"),
        "fill": ("llena el depósito", "llénalo"),
        "map": ("abre el mapa", "enseña el mapa"),
        "help": ("pide ayuda", "necesito ayuda"),
        "what": ("qué puedo decir",),
    },
}
LEADS = {"en": ("take me to", "drive me to", "route to"), "es": ("llévame a", "ruta a", "quiero ir a")}
# what the F7 page lists, in this order (the first phrase of each)
SHOWN = ("job", "taxi", "delivery", "accept", "cancel", "where", "fuel", "garage", "money", "fill", "map", "help")
MIN_CONF, MIN_CONF_PLACE, MIN_CONF_DO = 0.50, 0.40, 0.60
OFFER_S, ASK_S = 60.0, 15.0
_FOLD = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "Ä": "A", "Ö": "O", "Ü": "U"})


def say_name(name):
    """A village as the recogniser gets it: "Döttinger Höhe" -> "Dottinger Hohe" (it knows no German)."""
    s = re.sub(r"\(.*?\)", " ", str(name or "")).translate(_FOLD)
    return " ".join(re.sub(r"[^A-Za-zÀ-ÿ' ]", " ", s).split())


def _norm(s):
    return " ".join(str(s or "").lower().split())


class Control:
    """Voice control inside RPMode: tick(now) on the game loop; the button is read on a thread of its own (30 times a
    second) so a busy frame never cuts the start of a phrase. Off = no thread, no child, no microphone."""

    STUCK_S = 25.0                                    # the child ends a press by itself after 15 s

    def __init__(self, mode, listener=None, button=None, threads=True):
        self.mode, self.c, self.core = mode, mode.c, mode.core
        self.sp = mode.voice if isinstance(mode.voice, Speaker) else None
        self.listener = listener or Listener()
        kd = getattr(mode.host, "_key_is_down", None)
        self.button = button or Button(self.key(), kd if callable(kd) else (lambda vk: False))
        self.threads, self.thread, self.run = threads, None, False
        self.allowed = False
        self.on, self.loaded = False, None            # loaded: what the recogniser was started with
        self.words, self.places = {}, {}
        self._vill, self._todo, self._world = None, [], None
        self.offer = self.ask = None                  # (job, until) / (what, until)
        self.skip = set()                             # jobs already offered
        self.line = None                              # (kind, text, until): the HUD and the F7 page
        self.got = False                              # this press gave an answer already
        self.holding = False                          # the speaker was told to be quiet for this press
        self.down_at, self.held_s = 0.0, 0.0          # time.monotonic() of the press, how long it was held
        self.note = None                              # a text of the F7 page about the button
        if self.sp is not None and self.sp.enabled:
            self.sp.warm()
        self.lang_was = app_lang()

    # -- settings
    def key(self):
        k = self.c.get("rp_vc_key")
        return k if isinstance(k, str) and KEY_RE.match(k) else DEFAULT_KEY

    def lang(self):
        v = self.c.get("rp_vc_lang")
        v = v if v in ("en", "es") else app_lang()
        return v if v in PHRASES else "en"

    def changed(self, key):
        """RPMode.set_setting changed one of our settings."""
        if self.sp is not None and key in ("rp_vol_gps", "rp_vol_app", "rp_voice_gps", "rp_voice_app"):
            self.sp.apply()
        if key == "rp_vc_key":
            self.button.code = self.key()

    def _switch(self, now):
        want = self.c.get("rp_vc_on") is True
        if want and not self.on:
            self.on, self.loaded, self.run = True, None, True
            if self.sp is not None:
                self.sp.set_answers(True)
        elif not want and self.on:
            self.close()
            self.line = self.offer = self.ask = self.core.vc_line = None

    def need_thread(self):
        """The button is read only while voice control is on or a new button is being picked."""
        if self.threads and self.thread is None and (self.on or self.button.learning is not None):
            self.run = True
            self.thread = threading.Thread(target=self._loop, daemon=True, name="voice-button")
            self.thread.start()

    def _loop(self):
        while self.run and (self.on or self.button.learning is not None):
            try:
                self.poll_button(time.time())
            except Exception:
                pass
            time.sleep(0.033)
        self.thread = None

    def poll_button(self, now):
        ev = self.button.poll(now, self.allowed and self.on)
        if ev == "down":
            if self.listener.press():
                self.got, self.down_at = False, time.monotonic()
                if self.sp is not None:
                    self.sp.hold(True)
                self.holding = True                   # after hold(True): _heal may then undo it at any time
        elif ev == "up":
            self.held_s = time.monotonic() - self.down_at
            if self.threads:
                time.sleep(0.2)                       # the last syllable: people let go early
            self.listener.release()

    def close(self):
        self.on = self.run = False
        self.listener.stop()
        if self.sp is not None:
            self.sp.hold(False)
            self.sp.set_answers(False)

    # -- the loop
    def tick(self, now):
        self._switch(now)
        self.need_thread()
        if self.lang_was != app_lang():               # the app's language changed: other voices
            self.lang_was = app_lang()
            if self.sp is not None:
                self.sp.apply()
        self._learned()
        if self.line is not None and now >= self.line[2]:
            self.line = None
        self._heal(now)
        if not self.on:
            return
        m = self.mode.menu
        menu = m is not None and getattr(m, "state", None) == "menu"
        # the microphone opens only while the game runs or the F7 menu is open; there a letter key is for typing
        self.allowed = (m.nav.screen == "rp_voice" or not self.typing_key()) if menu else bool(self.core.live or self.mode.demo)
        self._villages()
        self._load()
        st = self.listener.state
        if st == "listening" and not self.got:
            self.line = ("listen", L("Listening…"), now + 1.0)
        elif st == "thinking" and not self.got:
            self.line = ("listen", L("One moment…"), now + 1.0)
        while True:
            try:
                ev = self.listener.events.get_nowait()
            except queue.Empty:
                break
            self._event(ev, now)
        self.core.vc_line = self.line

    def _heal(self, now):
        """The GPS never stays quiet because a press got no end (the child was restarted or closed, or Windows hangs)."""
        if not self.holding:
            return
        if self.listener.state not in ("listening", "thinking"):
            self._unhold()
        elif time.monotonic() - self.down_at > self.STUCK_S:
            self.listener.stop()
            self.listener.state, self.got = "failed", True
            self._unhold()
            self.reply(T("Windows speech recognition did not start. Switch this off and on to try again."), now, "err")

    def typing_key(self):
        k = self.key()
        vk = int(k[2:]) if k.startswith("k:") else 0
        return vk in (0x08, 0x09, 0x0D, 0x20, 0xA0, 0xA1) or 0x30 <= vk <= 0x6F or vk >= 0xBA

    def _learned(self):
        got, self.button.learned = self.button.learned, None
        if not got:
            return
        if got == "none":
            self.note = L("Nothing pressed: the button stays the same")
        elif got == "taken":
            self.note = L("That one is already used by the app: pick another")
        else:
            self.note = None
            self.mode.set_setting("rp_vc_key", got)
        self._redraw()

    def learn(self):
        codes = getattr(self.mode.host, "VK_CODES", None) or {}
        names = [self.mode.menu_key()] + [str(self.c.get(k) or "").upper() for k in
                                          ("drag_accept_key", "drag_decline_key", "rp_stop_key")]
        self.button.taken = {codes[n] for n in names if n in codes}
        self.note = None
        self.button.learn(time.time() if self.threads else self.mode.clock())
        self.need_thread()
        self._redraw()

    def _villages(self):
        """Every village: {spoken name: its places on driven road}, one per tick (each is a map lookup of ~5 ms). A name
        without such a place is understood too: the answer says why there is no route."""
        w = self.core.world
        if w is not self._world:
            self._world, self._vill, self.loaded = w, None, None
            self._todo = list(getattr(w, "places", None) or []) if w is not None else []
            self._part = {}
        if w is None or self._vill is not None:
            return
        if not self._todo:
            self._vill = self._part
            return
        p = self._todo.pop()
        name = say_name(p.get("name"))
        if len(name) >= 3:
            rows = self._part.setdefault(_norm(name), (name, []))[1]
            if self.core.place_ok(dict(p, type="place")):
                rows.append(dict(p, type="place"))

    def _load(self):
        lang = self.lang()
        if self._vill is None and self._world is not None:
            return                                    # one start with the villages, not two
        want = (lang, id(self._vill) if self._vill else 0)
        if want == self.loaded:
            return
        self.loaded = want
        self.words = {_norm(p): cmd for cmd, ps in PHRASES[lang].items() for p in ps}
        self.places = {f"{_norm(ld)} {n}": rows for ld in LEADS[lang] for n, rows in (self._vill or {}).items()}
        self.listener.start(lang, [p for ps in PHRASES[lang].values() for p in ps], LEADS[lang],
                            [name for name, _rows in (self._vill or {}).values()])

    # -- what was heard
    def _event(self, ev, now):
        if ev[0] == "nomic":
            self._unhold()
            self.reply(T("No microphone found. Plug one in and make it the default in Windows."), now, "err")
        elif ev[0] == "heard" and not self.got:
            text = _norm(ev[2])
            cmd, rows = self.words.get(text), self.places.get(text)
            low = MIN_CONF_PLACE if rows else MIN_CONF_DO if cmd in ("accept", "yes") else MIN_CONF
            if (cmd or rows) and ev[1] >= low:
                self.got = True
                self.do(cmd or "go", now, rows)
        elif ev[0] == "done":
            self._unhold()
            if not self.got:
                self.got = True
                if self.listener.state == "failed":
                    self.reply(T("Windows speech recognition did not start. Switch this off and on to try again."), now, "err")
                elif not ev[1] and self.held_s >= 1.0:           # a short tap proves nothing about the microphone
                    self.reply(T("The microphone gives no sound. Check it in Windows."), now, "err")
                else:
                    self.reply(T("Pardon? Say it again."), now, "warn")

    def _unhold(self):
        self.holding = False
        if self.sp is not None:
            self.sp.hold(False)

    def reply(self, pair, now, kind="ok"):
        text = pair[1 if app_lang() == "es" else 0]
        secs = max(4.0, min(12.0, len(text) / 11.0))
        self.line = (kind, text, now + secs)
        if self.sp is not None:
            self.sp.say(pair, key="vc:")
        m = self.mode.menu
        if m is not None and getattr(m, "state", None) == "menu":
            m.toast = ("err" if kind == "err" else "info", text, now + secs)
        self._redraw()

    def _redraw(self):
        m = self.mode.menu
        if m is not None and getattr(m, "state", None) == "menu":
            m.redraw(force=True)

    def do(self, cmd, now, rows=None):
        """One phrase. The app's own spoken line for the same thing is left out: the answer says it."""
        if self.sp is not None:
            self.sp.quiet = True
        try:
            if self.ask is not None and cmd not in ("yes", "no"):
                self.ask = None
            ans = getattr(self, "do_" + cmd)(now, rows) if cmd == "go" else getattr(self, "do_" + cmd)(now)
        except Exception as e:
            self.mode.host._say(f"\n  [voice] {cmd} error: {type(e).__name__}")
            ans = T("Pardon? Say it again.")
        finally:
            if self.sp is not None:
                self.sp.quiet = False
        if ans:
            self.reply(ans, now)

    # -- the commands (each returns the answer)
    def _busy(self):
        run = self.core.run
        return run is not None and not run.finished

    def do_job(self, now, kinds=("taxi", "delivery")):
        core = self.core
        if core.away:
            return T("Roleplay is paused here.")
        if self._busy():
            return T("Finish or cancel your job first.")
        if not core.board:
            return T("Your job board is not ready yet.")
        s = core.sample
        if s is None:
            return T("I do not know where you are yet. Drive first.")
        done = core.done_today()

        def d(j):
            return math.hypot(j["pickup"]["x"] - s["x"], j["pickup"]["z"] - s["z"])
        jobs = sorted((j for j in core.board if j.get("kind") in kinds and j.get("id") not in done and self._open(j, now)
                       and isinstance(j.get("pickup"), dict) and j.get("drops") and core.job_driven(j)), key=d)
        if not jobs:
            return T("No jobs of that kind are open now.")
        fresh = [j for j in jobs if j["id"] not in self.skip]
        if not fresh:                                 # all of them heard: from the nearest again
            self.skip -= {j["id"] for j in jobs}
            fresh = jobs
        j = fresh[0]
        self.skip.add(j["id"])
        self.offer = (j, now + OFFER_S)
        tpl = "Taxi: {0} to {1}. Pickup {2} away, pays {3}. Say accept, or taxi for another." if j["kind"] == "taxi" else \
            "Delivery: {0} to {1}. Pickup {2} away, pays {3}. Say accept, or delivery for another."
        return T(tpl, loc(j["pickup"].get("label")), loc(j["drops"][-1].get("label")), far(d(j)),
                 money(j.get("base_pay"), core.currency))

    def _open(self, j, now):
        import evo_rp
        return evo_rp.job_open(j, now, self.core.rules)

    def do_taxi(self, now):
        return self.do_job(now, ("taxi",))

    def do_delivery(self, now):
        return self.do_job(now, ("delivery",))

    def do_accept(self, now):
        if self._busy():
            return T("Finish or cancel your job first.")
        if self.offer is None or now > self.offer[1]:
            self.offer = None
            return T("Say new job first.")
        job, self.offer = self.offer[0], None
        ok, why = self.core.accept(job["id"], now)
        if not ok:
            return T("That did not work: {0}.", loc(why))
        return T("Job accepted. Drive to {0}.", loc(job["pickup"].get("label")))

    def do_cancel(self, now):
        core = self.core
        offer, self.offer = self.offer, None
        if offer is not None and now <= offer[1] and not self._busy():       # busy: a job was taken in F7 meanwhile
            return T("OK, never mind.")
        if core.gps is not None and (self._detour() or not self._busy()):
            core.clear_gps()
            return T("Route cleared.")
        if self._busy():
            self.ask = ("job", now + ASK_S)
            return T("Cancel the job? Say yes or no.")
        if core.course_run is not None or core.course_armed:
            self.ask = ("course", now + ASK_S)
            return T("Cancel the licence course? Say yes or no.")
        return T("Nothing to cancel.")

    def do_yes(self, now):
        ask, self.ask = self.ask, None
        if ask is None or now > ask[1]:
            if self.offer is not None and now <= self.offer[1]:
                return self.do_accept(now)
            return T("There is no question open.")
        if ask[0] == "job":
            return T("Job cancelled.") if self.core.cancel_job(now) else T("Nothing to cancel.")
        self.core.cancel_course()
        return T("Course cancelled.")

    def do_no(self, now):
        if self.ask is not None:
            self.ask = None
            return T("OK, it stays.")
        self.offer = None
        return T("OK, never mind.")

    def do_where(self, now):
        core = self.core
        tg = core.target()
        if tg is None:
            return T("No route. Say take me to, and a village.")
        left = (core.prog or {}).get("dist_left")
        name = loc(tg["name"])
        if left is None:
            return T("You are going to {0}.", name)
        en, es = far(left)
        return T("You are going to {0}. {1} to go.", name, (en[:1].upper() + en[1:], es))

    def _first(self):
        """The place asked for goes before the route of the job you are on, until you are there or cancel it. Bound to
        that job: one accepted later (also in F7) gets its own route."""
        if self._busy():
            self.core.gps["first"] = self.core.job["id"]

    def _detour(self):
        g = self.core.gps
        return g is not None and self._busy() and g.get("first") == self.core.job["id"]

    def _route(self, item, dist):
        core = self.core
        if core.course_run is not None or core.course_armed:
            return T("Finish the licence course first.")
        if not core.set_gps(item):
            return T("Pardon? Say it again.")
        self._first()
        tpl = "Route to {0}, {1} away. Your job waits, but its clock runs." if self._busy() else "Route to {0}, {1} away."
        return T(tpl, loc(core.gps["name"]), far(dist))

    def do_go(self, now, rows):
        s = self.core.sample
        name, rows = rows
        if not rows:                                  # the GPS only uses roads somebody has driven in the game
            return T("No route to {0}: nobody has driven there in the game yet.", name)
        if s is None:
            return T("I do not know where you are yet. Drive first.")
        d, best = min(((math.hypot(r["x"] - s["x"], r["z"] - s["z"]), i) for i, r in enumerate(rows)))
        return self._route(rows[best], d)

    def do_fuel(self, now):
        if self.core.sample is None:
            return T("I do not know where you are yet. Drive first.")
        st = self.core.nearest_station()
        return self._route(st, st["dist"]) if st else T("No petrol station near you.")

    def do_fill(self, now):
        if self.core.station_here():
            return T("You fill the tank in the game, right here. Your career pays.")
        st = self.core.nearest_station()
        return T("You fill the tank at a petrol station in the game. The nearest is {0} away. Say nearest fuel for the route.",
                 far(st["dist"])) if st else T("You fill the tank at a petrol station in the game.")

    def do_help(self, now):
        fn = getattr(self.core, "call_help", None)    # a breakdown service, once the app has one: fn(now) -> a pair
        if callable(fn):
            return fn(now)
        st = self.core.nearest_station()
        return T("Nobody can come to your car yet. The nearest petrol station is {0} away. Say nearest fuel for the route.",
                 far(st["dist"])) if st else T("Nobody can come to your car yet.")

    def _open_page(self, target, ans):
        m, s = self.mode.menu, self.core.sample
        if m is None:
            return T("The F7 menu is off.")
        if m.state != "menu":
            if s is not None and self.core.live and s["kmh"] > 5.0:
                return T("Stop the car first.")
            m.open_menu()
        m.go(target)
        return ans

    def do_garage(self, now):
        return self._open_page("garage:cars", T("Your garage."))

    def do_map(self, now):
        return self._open_page("rp_map", T("The map."))

    def do_money(self, now):
        core = self.core
        if core.money is None:
            return T("I do not know your money. Sign in with Steam in F7, Settings.")
        return T("You have {0}.", money(core.money, core.currency))

    def do_what(self, now):
        return T("Say for example: taxi, nearest fuel, or take me to Adenau.")

    # -- the F7 page
    def status(self):
        """(kind, text) for the page: is it ready, and if not, what to do."""
        if self.button.learning is not None:
            return "accent", L("Press a key or wheel button now (Esc = stop)")
        if self.note:
            return "warn", self.note
        if self.c.get("rp_vc_on") is not True:
            return "muted", L("Off")
        st = self.listener.state
        if st == "norec":
            lang = self.lang()
            word = "Spanish" if lang == "es" else "English"
            text = L(f"Windows has no {word} speech recognition on this PC. Add it in Windows: Settings > Time & Language > "
                     f"Language > {word} > Speech recognition. Then switch this off and on.")
            other = "en" if lang == "es" else "es"
            if any(h.lower().startswith(other) for h in self.listener.have):
                text += " " + L("This PC does have English: pick EN." if other == "en" else "This PC does have Spanish: pick ES.")
            return "err", text
        if st == "failed":
            return "err", L("Windows speech recognition did not start. Switch this off and on to try again.")
        if st == "listening":
            return "accent", L("Listening…")
        if st in ("off", "starting"):
            return "muted", L("Starting…")
        return "ok", L("Ready: hold {0} and speak", key_name(self.key()))

    def next_voice(self, key):
        have = [""] + (self.sp.choices() if self.sp is not None else [])
        cur = self.c.get(key) or ""
        self.mode.set_setting(key, have[(have.index(cur) + 1) % len(have)] if cur in have else "")
        self.test("rp_voice_gps" == key)

    def test(self, gps=None):
        """Both voices, or the one just changed."""
        if self.sp is None or not self.sp.enabled:
            return self.mode.page._toast("err", L("Switch the voice on first"))
        if gps is not False:
            self.sp.say(T("In 300 metres, turn left."))
        if gps is not True:
            self.sp.say(T("This is the app voice. Job done."))

    def draw(self, ui):
        P, p, c = ui.pal, ui.paint, self.c
        rp = self.mode
        x, y, w = ui.CX, ui.CY, ui.CW
        cw = (w - 12) / 2
        ui.card(x, y, cw, 600)
        p.text(x + 20, y + 18, L("SPEAKING"), ui.COND, 20, P["fg"])

        def row(xx, ry, label, sub, room):
            p.text(xx + 20, ry, label, ui.TEXT, 14, P["fg"], bold=True, maxw=cw - room)
            p.text(xx + 20, ry + 22, sub, ui.TEXT, 12, P["muted"], maxw=cw - room)
            p.rect(xx + 16, ry + 54, cw - 32, 1, P["line"])

        def chips(xx, ry, names, on, cb, labels):
            cx = xx + cw - 20
            for name in reversed(names):
                cx -= ui.font(ui.HEAD, 12).measure(labels[name].upper()) / ui.S + 22
                p.chip(cx, ry + 6, labels[name], on == name, lambda n=name: cb(n))
                cx -= 6
        ry = y + 62
        row(x, ry, L("Spoken turns and news"), L("Windows' own voice, offline"), 110)
        ui.toggle(x + cw - 72, ry + 6, c.get("rp_voice") is True, lambda: rp.set_setting("rp_voice", c.get("rp_voice") is not True))
        vols = {0: L("Off"), 40: "40", 70: "70", 100: "100"}
        for key, label, sub in (("rp_vol_gps", "GPS volume", "turns and cameras"),
                                ("rp_vol_app", "App volume", "jobs, fuel and answers")):
            ry += 66
            row(x, ry, L(label), L(sub), 260)
            chips(x, ry, VOLS, c.get(key, 100), lambda n, k=key: rp.set_setting(k, n), vols)
        have = self.sp.choices() if self.sp is not None else []
        for key, label in (("rp_voice_gps", "GPS voice"), ("rp_voice_app", "App voice")):
            ry += 66
            row(x, ry, L(label), c.get(key) or L("Automatic"), 180)
            p.button(x + cw - 150, ry + 6, 130, 34, L("Next voice"), (lambda k=key: self.next_voice(k)) if len(have) > 1 else None,
                     "ghost", 11.5)
        ry += 72
        if len(have) == 1:
            p.text(x + 20, ry, L("Only one voice on this PC"), ui.TEXT, 12, P["dim"], maxw=cw - 40)
        p.text(x + 20, ry + 22, L("A turn always goes first. Other news waits."), ui.TEXT, 12.5, P["muted"], maxw=cw - 40)
        p.button(x + 20, ry + 52, 200, 36, "Test the voice", lambda: self.test(), "ghost", 11.5)

        rx = x + cw + 12
        ui.card(rx, y, cw, 600, accent=self.on)
        p.text(rx + 20, y + 18, L("YOU SPEAK"), ui.COND, 20, P["fg"])
        ry = y + 62
        row(rx, ry, L("Voice control"), L("Hold a button, say a phrase, let go"), 110)
        ui.toggle(rx + cw - 72, ry + 6, c.get("rp_vc_on") is True, lambda: self.toggle())
        ry += 66
        row(rx, ry, L("Talk button: {0}", key_name(self.key())), L("pick one the game does not use"), 180)
        p.button(rx + cw - 150, ry + 6, 130, 34, L("Change"), (lambda: self.learn()) if self.button.learning is None else None,
                 "ghost", 11.5)
        ry += 66
        row(rx, ry, L("Your language"), L("auto = the app's language"), 220)
        chips(rx, ry, ("auto", "en", "es"), c.get("rp_vc_lang", "auto"), lambda n: rp.set_setting("rp_vc_lang", n),
              {"auto": "auto", "en": "EN", "es": "ES"})
        ry += 66
        kind, text = self.status()
        col = {"ok": P["money"], "err": P["danger"], "warn": P["warn"], "accent": P["accent"]}.get(kind, P["muted"])
        p.wrap(rx + 20, ry, text, ui.TEXT, 13, col, cw - 40, 5)
        ry += 98
        p.text(rx + 20, ry, L("WHAT YOU CAN SAY"), ui.HEAD, 11, P["accent"])
        lang = self.lang()
        said = [PHRASES[lang][k][0] for k in SHOWN] + [LEADS[lang][0] + " Adenau"]
        half = (cw - 40) / 2
        for i, s in enumerate(said):
            p.text(rx + 20 + (i % 2) * half, ry + 24 + (i // 2) * 21, "“" + s + "”", ui.TEXT, 12.5, P["fg"], maxw=half - 8)
        p.wrap(rx + 20, y + 556, L("The microphone is on only while you hold the button. Nothing is recorded or sent."),
               ui.TEXT, 12, P["dim"], cw - 40, 2)

    def toggle(self):
        self.note = None
        self.mode.set_setting("rp_vc_on", self.c.get("rp_vc_on") is not True)


def draw_hud(hud, line, y):
    """The answer or "Listening…" on the minimap from y (under the camera warning), in a box of at most 5 lines."""
    if not line:
        return
    try:
        _draw_hud(hud, line, y)
    except Exception:                                 # the map and the turns stay, whatever happens to this box
        pass


def _draw_hud(hud, line, y):
    from evo_rp_app import HUD_PAL as P, _rr
    k, mv, M = hud.k, hud.mv, hud.lay["M"]
    kind, text = line[0], line[1]
    f = hud.font(hud.TEXT, 10.5, True)
    rows = hud.lines(text, f, (M - 28 * k) / k, 5)
    lh = 15 * k
    h = len(rows) * lh + 10 * k
    col = {"listen": P["accent"], "err": P["danger"], "warn": P["warn"]}.get(kind, P["money"])
    _rr(mv, 6 * k, y, M - 6 * k, y + h, 8 * k, P["glass"], outline=col, tags=("dyn",))
    for i, s in enumerate(rows):
        mv.create_text(14 * k, y + 5 * k + i * lh, text=s, anchor="nw", font=f, fill=P["fg"], tags=("dyn",))
