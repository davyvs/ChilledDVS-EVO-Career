"""Taxi passengers and cargo that feel alive (22/12/2026), for the roleplay part of the app (evo_rp_app).

Cabin   what goes on in the car during a job: who the passenger is (evo_customers), what they say (text on the card,
        spoken by the app's voice), the load that slides, the ending with its reasons, the next job of the shift.
Load    the cargo: a box on a floor, pushed by the car's real braking and cornering (from the telemetry's speed and
        direction, 10 a second). Pure maths, no Tk.
Card    the small card on the roleplay HUD, under (or over) the minimap overlay.
Park    the parking help next to it, from PARK_M before a stop: the stop seen from above, the metres left, a ring that
        fills while you stand still, and who gets in or out. It only shows JobRun's own rule (stop_radius_m, stop_kmh,
        stop_secs); it never decides anything. A door or a thump sounds with it (Sounds).

Money: nothing here pays or costs anything. The stars are JobRun's (evo_rp) and the career works the pay out itself,
also the shift bonus: that is the career's own "chain" rule (jobs.chain: + pct_per_job % for each job picked up within
gap_min minutes of the last drop, at most max_pct %). This file only shows it and offers a job that can make it.
The state of the load is for the customer's words only: it never changes the pay, and no text says it does.

Off switch: rp_passengers (F7 > Driver > Settings). Off = the taxi of 6.3 and no card. Every hook is guarded: an
error here never stops a job."""
import math
import os
import time

import evo_customers as C
import evo_rp as R
from evo_customers import ANY, CUSTOMERS, MOODS

STATE_FILE = "rp_passengers.json"          # next to rp_state.json: who rode with me, the running shift
G = 9.81
BUBBLE_S = 9.0                             # a line stays on the card this long
END_S = 16.0                               # the ending
OFFER_S = 75.0                             # the next job stays on offer this long
OFFER_MAX_M = 9000.0                       # "nearby": the next pickup within this (straight line)
VOICE_GAP_S = 4.0                          # the voice cuts off what it is saying: wait this long after the last line
HARSH_EVERY_S = 15.0                       # as the 6.x taxi: one comment on rough driving per 15 s
NEXT_KEY = "F11"                           # Ctrl + this key takes the job on offer (F9 and F10 answer a drag duel)
PARK_M = 60.0                              # the parking help shows from this far before the edge of the stop
FLASH_S = 4.0                              # "Marta gets in" stays this long
BOARD_S = 1.2                              # the passenger's face slides into the card
KNOWN_1_IN = 3                             # one fare in three is somebody you drove before

ES = dict(C.ES)
ES.update({
    # the load
    "Cake boxes": "Cajas de tartas",
    "Fragile: brake and turn gently": "Frágil: frena y gira con suavidad",
    "Hot food: quick, but smooth": "Comida caliente: rápido, pero suave",
    "Heavy: brake early": "Pesado: frena pronto",
    "Plants fall over: easy in the bends": "Las plantas se caen: suave en las curvas",
    "It can slide: drive smoothly": "Puede deslizarse: conduce suave",
    "Not loaded yet": "Aún sin cargar", "LOAD": "CARGA", "HEAT": "CALOR",
    "The load is sliding!": "¡La carga se desliza!", "Careful, that was a hard knock!": "¡Cuidado, vaya golpe!",
    "Everything sits still": "Todo quieto en su sitio",
    "FRONT": "DELANTE",
    # deliveries: what they say at the door
    "Perfect, not a scratch!": "¡Perfecto, ni un rasguño!", "Neatly delivered. Thank you!": "Bien entregado. ¡Gracias!",
    "It moved a bit, but it is fine.": "Se ha movido un poco, pero está bien.",
    "A few dents. It will do.": "Algún golpe. Nos vale.",
    "Oh dear. What happened in there?": "Madre mía. ¿Qué ha pasado ahí dentro?",
    "That had a rough trip.": "Eso ha tenido un viaje duro.",
    "Still hot! Dinner is saved!": "¡Aún caliente! ¡Cena salvada!",
    "Warm enough. Thanks.": "Bastante caliente. Gracias.", "It went cold on the way.": "Se ha enfriado por el camino.",
    "What a beautiful cake!": "¡Qué tarta más bonita!", "The cake leans a little. Fine.": "La tarta se inclina un poco. Vale.",
    "That was a cake once.": "Eso antes era una tarta.",
    # the ending
    "JOB DONE": "TRABAJO HECHO", "RIDE OVER": "FIN DEL VIAJE",
    "tip {0}": "propina {0}", "no tip": "sin propina", "{0} less pay": "{0} menos de paga",
    "a smooth ride": "un viaje suave", "{0}x hard braking": "{0}x frenazo", "{0}x fast corner": "{0}x curva muy rápida",
    "{0}x rough driving": "{0}x conducción brusca", "{0}x hard start": "{0}x acelerón",
    "{0}x over the limit": "{0}x sobre el límite", "the car was dirty": "el coche estaba sucio",
    "got sick in the car": "se mareó en el coche", "you came too late": "llegaste demasiado tarde",
    "you cancelled the ride": "cancelaste el viaje", "the ride did not finish": "el viaje no terminó",
    "load {0} %": "carga {0} %",
    # the shift
    "NEXT JOB": "SIGUIENTE", "Ctrl+{0}: take it": "Ctrl+{0}: cógelo",
    "+{0} % shift bonus": "+{0} % por seguir de turno",
    "about {0} away": "a unos {0}",
    # the parking help
    "Drive into the circle": "Entra en el c\u00edrculo", "Stop here": "Para aqu\u00ed", "Hold still": "No te muevas",
    "{0} gets in": "{0} sube al coche", "{0} gets out": "{0} baja del coche", "Loaded": "Cargado",
    "Delivered": "Entregado", "Done": "Hecho",
    "Next job, about {0} away. Press Control {1} to take it.": "Siguiente trabajo, a unos {0}. Pulsa Control {1} para cogerlo.",
    "Shift: {0} jobs in a row, about {1}": "Turno: {0} trabajos seguidos, unos {1}",
    "That job is gone: pick one in F7 > Drive > Jobs": "Ese trabajo ya no está: elige uno en F7 > Conducir > Trabajos",
    "new customer": "cliente nuevo", "{0} rides with you": "{0} viajes contigo", "1 ride with you": "1 viaje contigo",
    "waiting for you": "te está esperando",
    # settings
    "Passengers and load": "Pasajeros y carga",
})


def _add_spanish():
    """evo_i18n.add() when the app has it; without it straight into the Spanish table (read when Spanish starts)."""
    try:
        import evo_i18n
        add = getattr(evo_i18n, "add", None)
        if callable(add):
            return add(ES)
        import evo_i18n_es
        for en, es in ES.items():
            evo_i18n_es.TABLE["templates" if "{0}" in en else "exact"].setdefault(en, es)
        if getattr(evo_i18n, "_EXACT", None):
            evo_i18n.load(evo_i18n_es.TABLE)
    except Exception:
        pass


_add_spanish()


def _tr(s):
    try:
        from evo_i18n import tr
        return tr(s)
    except Exception:
        return s


def _whole(sep, *parts):
    """The parts translated one by one and joined. The app's translator sees the result once more (toasts, the menu)
    and could take it for one of its templates ("... car ..."), so it is told that this text is done."""
    s = sep.join(_tr(p) for p in parts)
    try:
        import evo_i18n
        if evo_i18n.LANG != "en":
            evo_i18n._CACHE[s] = s
    except Exception:
        pass
    return s


def _num(v, d=0.0):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else d


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


# ---------------------------------------------------------------------------------------------------- the load
# grip: m/s2 the load takes before it slides; hurt: % lost per m/s of a knock; size: how it is drawn
LOADS = {
    "fragile": {"grip": 3.2, "hurt": 13.0, "tip": "Fragile: brake and turn gently"},
    "hot": {"grip": 3.6, "hurt": 8.0, "tip": "Hot food: quick, but smooth"},
    "plants": {"grip": 3.4, "hurt": 9.0, "tip": "Plants fall over: easy in the bends"},
    "heavy": {"grip": 4.4, "hurt": 6.0, "tip": "Heavy: brake early"},
    "normal": {"grip": 3.8, "hurt": 6.0, "tip": "It can slide: drive smoothly"},
}
LOAD_OF = {"food": "hot", "pastries": "fragile", "medicine": "fragile", "flowers": "plants", "groceries": "normal",
           "parts": "heavy", "fair": "normal", "tyres": "heavy", "timber": "heavy", "stage": "fragile"}
ROOM_M = 0.30                              # the load can slide this far each way
KNOCK_MS = 0.35                            # softer than this against the side does nothing
A_MAX = 20.0


class Load:
    """x = to the right, y = to the front, -1..1 between the sides. step() -> the knock (m/s) when it hit a side."""

    def __init__(self, kind="normal"):
        self.kind = kind if kind in LOADS else "normal"
        self.p = LOADS[self.kind]
        self.x = self.y = self.vx = self.vy = 0.0
        self.ax = self.ay = 0.0            # what the load feels now (smoothed)
        self.state = 100.0                 # % intact
        self.knocks = 0
        self.sliding = False

    def step(self, dt, right, fwd):
        """The car's acceleration (m/s2, to the right / forward) during dt: the load is pushed the other way."""
        right, fwd = max(-A_MAX, min(A_MAX, right)), max(-A_MAX, min(A_MAX, fwd))
        k = 1.0 - math.exp(-dt / 0.12)
        self.ax += (-right - self.ax) * k
        self.ay += (-fwd - self.ay) * k
        n = max(1, int(math.ceil(dt / 0.02)))
        h, hit = dt / n, 0.0
        for _ in range(n):
            hit = max(hit, self._sub(h))
        self.sliding = math.hypot(self.vx, self.vy) > 0.05
        if hit > KNOCK_MS:
            self.knocks += 1
            self.state = max(0.0, self.state - self.p["hurt"] * (hit - KNOCK_MS) - 1.0)
            return hit
        return 0.0

    def _sub(self, h):
        grip, v, a = self.p["grip"], math.hypot(self.vx, self.vy), math.hypot(self.ax, self.ay)
        if v < 0.02 and a <= grip:         # it stands
            self.vx = self.vy = 0.0
            return 0.0
        ux, uy = (self.vx / v, self.vy / v) if v >= 0.02 else (self.ax / a, self.ay / a)
        nx, ny = self.vx + (self.ax - grip * ux) * h, self.vy + (self.ay - grip * uy) * h
        if v >= 0.02 and a <= grip and nx * ux + ny * uy <= 0:      # the grip stops it, never throws it back
            nx = ny = 0.0
        self.vx, self.vy = nx, ny
        self.x += nx * h / ROOM_M
        self.y += ny * h / ROOM_M
        hit = 0.0
        if abs(self.x) > 1.0:
            hit = abs(self.vx)
            self.x, self.vx = math.copysign(1.0, self.x), -0.15 * self.vx
        if abs(self.y) > 1.0:
            hit = max(hit, abs(self.vy))
            self.y, self.vy = math.copysign(1.0, self.y), -0.15 * self.vy
        return hit


class Motion:
    """The car's acceleration from two telemetry samples: forward from the speed, sideways from the turn rate."""

    def __init__(self):
        self.last = None

    def feed(self, s):
        """-> (dt, right, forward) or None (first sample, a break, a jump)."""
        last, self.last = self.last, s
        if last is None:
            return None
        dt = s["t"] - last["t"]
        if not 0.02 <= dt <= 1.5 or math.hypot(s["x"] - last["x"], s["z"] - last["z"]) > 100.0 * dt + 5.0:
            return None
        v0, v1 = last["kmh"] / 3.6, s["kmh"] / 3.6
        right = 0.0
        if last.get("h") is not None and s.get("h") is not None and min(last["kmh"], s["kmh"]) >= 12.0:
            right = _wrap(s["h"] - last["h"]) / dt * (v0 + v1) / 2.0      # x east, z south: a growing angle = right
        return dt, right, (v1 - v0) / dt


# ---------------------------------------------------------------------------------------------------- the people
def allowed(cust, night):
    return cust["when"] in ("b", "n" if night else "d")


def cast(board, book=None):
    """{job id: customer id} for the taxi fares of a board: everybody at most once a day, always the same for the same
    board, one in KNOWN_1_IN somebody of an earlier day (book: {customer id: [rides, last stars, first day, last day]})."""
    book, used, out = book or {}, set(), {}
    for job in board or ():
        if not isinstance(job, dict) or job.get("kind") != "taxi" or not job.get("id"):
            continue
        jid = str(job["id"])
        pool = [c for c in CUSTOMERS.values() if allowed(c, bool(job.get("night"))) and c["id"] not in used] or \
            [c for c in CUSTOMERS.values() if allowed(c, bool(job.get("night")))]
        old = [c for c in pool if c["id"] in book and str(book[c["id"]][2]) < str(job.get("day") or "")]
        if old and R._h(jid, "known") % KNOWN_1_IN == 0:
            pool = old
        cust = min(pool, key=lambda c: R._h(jid, c["id"]))
        used.add(cust["id"])
        out[jid] = cust["id"]
    return out


def clean_book(raw):
    out = {}
    for cid, v in (raw.items() if isinstance(raw, dict) else ()):
        if cid in CUSTOMERS and isinstance(v, list) and len(v) == 4 and all(
                isinstance(n, int) and not isinstance(n, bool) for n in v[:2]) and all(isinstance(d, str) for d in v[2:]):
            out[cid] = [max(1, v[0]), max(1, min(5, v[1])), v[2][:10], v[3][:10]]
    return out


def reasons(run, res, hits):
    """Why these stars, in plain words, the heaviest first (JobRun's own rules: each rough moment costs comfort)."""
    if res.get("sick"):
        return ["got sick in the car"]
    j = run.j["comfort"]
    hard, fast = _num(j.get("harsh_penalty"), 5), _num(j.get("speeding_penalty"), 10)
    rows = [(hits.get("brake", 0) * hard, "%dx hard braking" % hits.get("brake", 0)),
            (hits.get("corner", 0) * hard, "%dx fast corner" % hits.get("corner", 0)),
            (hits.get("accel", 0) * hard, "%dx hard start" % hits.get("accel", 0)),
            (run.speeding_events * fast, "%dx over the limit" % run.speeding_events)]
    more = run.harsh - sum(hits.get(k, 0) for k in ("brake", "corner", "accel"))     # switched on during the ride
    rows.append((more * hard, "%dx rough driving" % more))
    out = [t for n, t in sorted(rows, key=lambda r: -r[0]) if n > 0]
    if run.star_cap < 5 and res.get("stars") == run.star_cap:
        out.insert(0, "the car was dirty")
    return out[:3] if out else ["a smooth ride"]


# ---------------------------------------------------------------------------------------------------- the cabin
class Cabin:
    """Next to RPCore: event() gets JobRun's events before the core works them off, tick() every telemetry sample."""

    def __init__(self, core, path=None, money=None):
        self.core, self.path = core, path
        self.money = money or (lambda n: "\u20ac%d" % n)
        raw = _load(path)
        self.book = clean_book(raw.get("book"))
        sh = raw.get("shift") if isinstance(raw.get("shift"), dict) else {}
        self.shift = {"n": max(0, int(_num(sh.get("n")))), "pay": max(0, int(_num(sh.get("pay")))), "end": _num(sh.get("end"))}
        self.casting, self._cast_key = {}, None
        self.motion = Motion()
        self.end = self.offer = None
        self.ignored, self._offer_at = 0, None
        self.turn = {}                     # which line comes next, per kind
        self._pend = None                  # a line waiting for the voice
        self.note = ""
        self.flash = None                  # (time, text): who got in or out, for the parking help
        self.sound = None                  # Sounds.play, set by RPMode; None = silent
        self.can_take = True               # RPMode: False without a card, so nobody hears of an offer and a dead key
        self._reset(None)

    def _reset(self, job):
        self.job, self.cust, self.load = job, None, None
        self.run = self.core.run if isinstance(job, dict) else None
        self.hits, self.text, self.text_at, self.warn = {}, "", -1e9, False
        self.t_pick, self.last_rough, self.still = None, None, None
        self.told, self.stuck_at, self.bump_at, self.g = set(), -1e9, -1e9, (0.0, 0.0)
        self._pend = None
        if not isinstance(job, dict):
            return
        if job.get("kind") == "taxi":
            self.cust = self.customer(job)
        elif job.get("kind") in ("delivery", "convoy"):
            self.load = Load(LOAD_OF.get(job.get("cargo"), "normal"))

    # -- small things
    @property
    def on(self):
        return self.core.c.get("rp_passengers", True) is True

    def customer(self, job):
        """The passenger of this fare (the same one on the board, on the card and after a restart)."""
        board = self.core.board
        key = (id(board), self.core.board_key, len(board), self.core.day)
        if key != self._cast_key:
            self._cast_key, self.casting = key, cast(board, self.book)
        cid = self.casting.get(str(job.get("id"))) or next(iter(cast([dict(job, kind="taxi", id=str(job.get("id")))],
                                                                     self.book).values()))
        return CUSTOMERS[cid]

    def rides(self, cust):
        return self.book.get(cust["id"], [0])[0]

    def known_text(self, cust):
        n = self.rides(cust)
        return "new customer" if not n else "1 ride with you" if n == 1 else f"{n} rides with you"

    def board_line(self, job):
        """The Jobs page: who is waiting. Everything but a taxi keeps its own line."""
        try:
            if self.on and job.get("kind") == "taxi":
                cust = self.customer(job)
                return _whole(" \u00b7 ", cust["name"], cust["job"], self.known_text(cust))
        except Exception:
            pass
        return job.get("line")

    def _line(self, key, lines):
        i = self.turn.get(key, 0)
        self.turn[key] = i + 1
        return lines[i % len(lines)]

    def mood(self, key):
        return self._line(key, MOODS[self.cust["mood"]][key])

    def any(self, key):
        return self._line(key, ANY[key])

    def say(self, text, now, ttl=6.0, warn=False, voice=True):
        """On the card now; spoken once the voice is free, not at all when that takes longer than ttl."""
        self.text, self.text_at, self.warn = text, now, warn
        if voice:
            self._pend = (text, now + ttl)

    def _speak(self, now):
        if self._pend is None:
            return
        text, until = self._pend
        if now > until:
            self._pend = None
            return
        v = self.core.voice
        if now - max(getattr(v, "last", None) and v.last.values() or (-1e9,)) < VOICE_GAP_S:
            return                         # turn directions and job news first
        self._pend = None
        v.say(text, now=now)

    # -- JobRun's events
    def event(self, ev, now):
        """True = said here, the core skips its own line."""
        if not self.on:
            return False
        try:
            return bool(self._event(ev, now))
        except Exception as e:
            self.note = repr(e)
            return False

    def _sync(self):
        job, run = self.core.job, self.core.run
        if job is not None and (self.job is None or self.run is not run):      # (the same job taken again: a new run)
            self.end = self.offer = self._offer_at = None
            self.ignored = 0
            self._reset(job)
            self.t_pick = getattr(run, "t_pick", None)                         # switched on during the job

    def _event(self, ev, now):
        self._sync()
        k, job, run = ev.get("ev"), self.core.job, self.core.run
        if k in ("picked_up", "dropped"):
            self._stopped(k == "picked_up", job, run, now)
        if k == "picked_up":
            self.t_pick, self.last_rough = now, now
            if self.cust:
                n, last = (self.book.get(self.cust["id"]) or [0, 0])[:2]
                self.say(self.cust["hello"] if not n else self.any("again_bad") if last <= 2 else
                         self.any("regular") if n >= 3 else self.any("again_good"), now, 10.0)
        elif k in ("harsh", "speeding"):
            what = "speed" if k == "speeding" else ev.get("kind")
            self.hits[what] = self.hits.get(what, 0) + 1
            self.last_rough = now
            if not self.cust:
                return False
            if now - self.core._harsh_t > HARSH_EVERY_S:
                self.core._harsh_t = now
                line = self.mood(what if what in ("brake", "corner", "accel", "speed") else "brake")
                self.say(line, now, 4.0, True)
                self.core.toast("warn", _whole(": ", self.cust["name"], line))
            return True
        elif k == "sick" and self.cust:
            self.say(self.any("sick"), now, warn=True, voice=False)
        elif k == "dropped" and self.load and run.target() is not None:
            self.say(self.verdict(now), now, 8.0)
        elif k == "done":
            self._done(job, run, now)
        elif k == "failed":
            self._failed(job, run, ev, now)
        return False

    # -- the stop itself
    def _stopped(self, first, job, run, now):
        """The stop is made: who gets in or out, with its sound."""
        kind = (job or {}).get("kind")
        if self.cust:
            if not first and run.target() is not None:
                return                     # a stop on the way: nobody gets out yet
            text, snd = f"{self.cust['name']} gets {'in' if first else 'out'}", "door"
        elif kind in ("delivery", "convoy"):
            text, snd = "Loaded" if first else "Delivered", "load"
        else:
            text, snd = "Done", None
        self.flash = (now, text)
        if snd and self.sound is not None:
            try:
                self.sound(snd)
            except Exception as e:
                self.note = repr(e)

    def park(self, now, pose):
        """The parking help: None, or {"text", "ok", "left" (m to the circle, None inside), "hold" (0..1), "fwd", "right"
        (m from the car to the stop, seen from the driver), "r"}. pose = (x, z, heading or None, km/h)."""
        if not self.on or self.core.away:
            return None
        if self.flash and 0 <= now - self.flash[0] < FLASH_S:
            return {"text": self.flash[1], "ok": True, "left": None, "hold": 1.0, "fwd": None, "right": None, "r": None}
        run = self.core.run
        to = run.target() if run is not None and self.core.job is not None else None
        if to is None or pose is None or pose[2] is None:
            return None
        dx, dz, h = _num(to.get("x")) - pose[0], _num(to.get("z")) - pose[1], pose[2]
        r = max(5.0, _num(run.j.get("stop_radius_m"), 25))
        left = math.hypot(dx, dz) - r
        if left > PARK_M:
            return None
        hold = 0.0
        if left <= 0 and run.wait_since is not None:
            hold = max(0.0, min(1.0, (now - run.wait_since) / max(0.5, _num(run.j.get("stop_secs"), 3))))
        text = "Drive into the circle" if left > 0 else "Stop here" if run.wait_since is None else "Hold still"
        return {"text": text, "ok": left <= 0, "left": left if left > 0 else None, "hold": hold, "r": r,
                "fwd": dx * math.cos(h) + dz * math.sin(h), "right": dz * math.cos(h) - dx * math.sin(h)}

    def boarding(self, now):
        """0..1: how far the passenger is in the seat."""
        return 1.0 if self.t_pick is None else max(0.0, min(1.0, (now - self.t_pick) / BOARD_S))

    def heat(self, now):
        """Hot food: 100 % at the pickup, 0 % when the time limit is up. None = not hot food."""
        if self.load is None or self.load.kind != "hot":
            return None
        if self.t_pick is None:
            return 100.0
        lim = max(1.0, _num((self.job or {}).get("time_limit_s"), 600.0))
        return max(0.0, 100.0 - 100.0 * (now - self.t_pick) / lim)

    def load_name(self):
        job = self.job or {}
        return "Cake boxes" if "Cake" in str(job.get("line")) else str(job.get("cargo_name") or "Load")

    def verdict(self, now):
        st, heat = self.load.state, self.heat(now)
        cake = self.load_name() == "Cake boxes"
        if st < 50:
            return "That was a cake once." if cake else self._line("v_bad", ("Oh dear. What happened in there?", "That had a rough trip."))
        if heat is not None and heat < 25:
            return "It went cold on the way."
        if st < 85:
            return "The cake leans a little. Fine." if cake else self._line("v_mid", ("It moved a bit, but it is fine.",
                                                                                      "A few dents. It will do."))
        if heat is not None:
            return "Still hot! Dinner is saved!" if heat > 45 else "Warm enough. Thanks."
        return "What a beautiful cake!" if cake else self._line("v_good", ("Perfect, not a scratch!", "Neatly delivered. Thank you!"))

    def _done(self, job, run, now):
        core, res = self.core, run.result()
        t_pick = _num(run.t_pick, now)
        gap = _num(core.rules["jobs"]["chain"].get("gap_min"), 15) * 60
        before = self.shift["n"] if self.shift["n"] and 0 <= t_pick - self.shift["end"] <= gap else 0
        bd = R.pay_breakdown(job, dict(res, chain=before), core.rules)
        self.shift = {"n": before + 1, "pay": (self.shift["pay"] if before else 0) + bd["total"], "end": now}
        end = {"t": now, "title": "JOB DONE", "stars": None, "tip": "", "why": [], "face": 3, "name": self.load_name(), "ok": True}
        if self.cust:
            st = res["stars"]
            line = self.cust["good"] if st >= 4 else self.any("okay") if st == 3 else self.cust["bad"]
            end.update(title="RIDE OVER", stars=st, name=self.cust["name"], face=st - 1, why=reasons(run, res, self.hits),
                       tip="no tip" if not bd["stars"] else f"tip {self.eur(bd['stars'])}" if bd["stars"] > 0
                       else f"{self.eur(-bd['stars'])} less pay")
            old = self.book.get(self.cust["id"])
            day = str(core.day)
            self.book[self.cust["id"]] = [old[0] + 1 if old else 1, st, old[2] if old else day, day]
        else:
            line = self.verdict(now)
            end["why"] = [f"load {self.load.state:.0f} %"] if self.load else []
            end["face"] = 3 if not self.load or self.load.state >= 50 else 1
        end["line"] = line
        end["shift"] = f"Shift: {self.shift['n']} jobs in a row, about {self.eur(self.shift['pay'])}" if self.shift["n"] > 1 else ""
        self.end = end
        self.job = None
        self.say(line, now, 9.0, end["face"] < 2)
        self._offer_at = now + 6.0         # after the goodbye
        self.save()

    def _failed(self, job, run, ev, now):
        if self.cust:
            why, on_board = ev.get("reason"), run.t_pick is not None
            late = why == "passenger left"
            line = self.any("gave_up") if late else self.any("out_early") if on_board else ""
            if line:
                self.end = {"t": now, "title": "RIDE OVER", "stars": None, "tip": "", "face": 0, "name": self.cust["name"],
                            "ok": False, "why": ["you came too late" if late else "the ride did not finish"], "line": line, "shift": ""}
                self.say(line, now, 9.0, True)
        self.job = None

    def eur(self, n):
        return self.money(n)

    # -- every sample
    def tick(self, now, s):
        if not self.on:
            self.end = self.offer = self._offer_at = None
            if self.job is not None:
                self._reset(None)
            return
        try:
            self._tick(now, s)
        except Exception as e:
            self.note = repr(e)

    def _tick(self, now, s):
        core = self.core
        self._sync()
        if core.job is None and self.job is not None:              # cancelled (that has no event)
            if self.cust and self.t_pick is not None:
                self.end = {"t": now, "title": "RIDE OVER", "stars": None, "tip": "", "face": 0, "name": self.cust["name"],
                            "ok": False, "why": ["you cancelled the ride"], "line": self.any("out_early"), "shift": ""}
                self.say(self.end["line"], now, 9.0, True)
            self.job = None
        if self.end and now - self.end["t"] > END_S and self.offer is None:
            self.end = None
        m = self.motion.feed(s)
        if m:
            k = 1.0 - math.exp(-m[0] / 0.2)
            self.g = (self.g[0] + (m[1] - self.g[0]) * k, self.g[1] + (m[2] - self.g[1]) * k)
        run = core.run
        if self.job is not None and run is not None and not run.finished:
            if self.load is not None and self.t_pick is not None and m:
                if self.load.step(*m):
                    self.bump_at = now
            if self.cust:
                self._talk(now, s, run)
        self._offers(now, s)
        self._speak(now)

    def _quiet(self, now):
        """Is this a moment for small talk: nothing said just now, no turn coming up?"""
        pg = self.core.prog or {}
        turn = _num(pg.get("dist_to_next"), 1e9) if pg.get("next_step") else 1e9
        return now - self.text_at > BUBBLE_S and turn > 250.0

    def _once(self, key, text, now, **kw):
        self.told.add(key)
        self.say(text, now, **kw)

    def _talk(self, now, s, run):
        mood, told = self.cust["mood"], self.told
        if run.t_pick is None:                                     # waiting for me
            pat = max(1.0, _num(run.j["taxi"].get("patience_s"), 600))
            used = (now - run.t0) / pat
            a, b = {"hurry": (0.3, 0.6), "grumpy": (0.35, 0.65), "calm": (0.6, 0.85)}.get(mood, (0.45, 0.75))
            if used > b and "wait2" not in told:
                told.add("wait1")
                self._once("wait2", MOODS[mood]["wait"][1], now, warn=True)
            elif used > a and "wait1" not in told:
                self._once("wait1", MOODS[mood]["wait"][0], now)
            return
        ride = now - run.t_pick
        limit = max(1.0, _num(run.job.get("time_limit_s"), 600))
        if s["kmh"] > 5:
            self.still = None
        elif self.still is None:
            self.still = now
        to = run.target() or {}
        left_m = math.hypot(_num(to.get("x")) - s["x"], _num(to.get("z")) - s["z"])
        if left_m < 220 and "arrive" not in told:
            if ride > 20:
                self._once("arrive", self.any("arrive"), now)
            return
        if ride > limit * 0.75 and "late" not in told:
            return self._once("late", self.mood("late"), now, warn=True)
        if self.still is not None and now - self.still > 40 and left_m > 60 and now - self.stuck_at > 120:
            self.stuck_at = now
            return self.say(self.mood("stuck"), now)
        if not self._quiet(now):
            return
        if ride > 30 and "chat" not in told:
            return self._once("chat", self.cust["chat"], now)
        if ride > 75 and run.job.get("night") and "night" not in told:
            return self._once("night", self.any("night"), now)
        if ride > 100 and "praise" not in told and now - (self.last_rough or now) > 60 and run.comfort >= 90 \
                and mood not in ("sleepy",):
            self._once("praise", self.mood("praise"), now)

    # -- the shift
    def next_pct(self):
        """The career's chain bonus (%) of a job picked up in time now."""
        ch = self.core.rules["jobs"]["chain"]
        return min(_num(ch.get("max_pct"), 25), _num(ch.get("pct_per_job"), 5) * self.shift["n"])

    def find_next(self, now, s):
        """The nearest open job (same kind counts as a third nearer) that can be reached in time for the bonus."""
        core = self.core
        done = core.done_today()
        if len(done) >= int(_num(core.rules["jobs"].get("daily_cap"), 25)):
            return None                                            # the day's paid jobs are full
        left = _num(core.rules["jobs"]["chain"].get("gap_min"), 15) * 60 - (now - self.shift["end"])
        road, best = _num(core.rules["jobs"].get("road_factor"), 1.5), None
        for job in core.board:
            p = job.get("pickup")
            if job.get("kind") not in ("taxi", "delivery") or job.get("id") in done or not isinstance(p, dict) \
                    or not R.job_open(job, now, core.rules):
                continue
            d = math.hypot(_num(p.get("x")) - s["x"], _num(p.get("z")) - s["z"])
            if d > OFFER_MAX_M or d * road / (45 / 3.6) > left - 60:
                continue
            score = d * (0.67 if self.end and (job["kind"] == "taxi") == bool(self.end["stars"]) else 1.0)
            if (best is None or score < best[0]) and core.job_driven(job):
                best = (score, job, d * road)
        return best and best[1:]

    def _offers(self, now, s):
        core = self.core
        if self.offer and now - self.offer["t"] > OFFER_S:
            self.offer = self.end = None
            self.ignored += 1
        if self._offer_at is None or now < self._offer_at:
            return
        self._offer_at = None
        if not self.can_take or core.c.get("rp_overlay", True) is not True or self.ignored >= 2 \
                or core.job is not None or core.locked() or core.duty.on or not core.on("jobs") \
                or core.course_run is not None or core.course_armed:
            return
        hit = self.find_next(now, s)
        if not hit:
            return
        job, road_m = hit
        pct = self.next_pct()
        name = self.customer(job)["name"] if job["kind"] == "taxi" else str(job.get("cargo_name"))
        self.offer = {"t": now, "id": job["id"], "kind": job["kind"], "name": name, "to": str((job["pickup"] or {}).get("label") or ""),
                      "m": road_m, "pct": pct, "pay": int(round(_num(job.get("base_pay")) * (1 + pct / 100.0)))}
        self._pend = (f"Next job, about {self.far(road_m)} away. Press Control {self.key()} to take it.", now + 10)

    @staticmethod
    def far(m):
        return f"{max(0.1, m / 1000.0):.1f} km"

    def key(self):
        return str(self.core.c.get("rp_next_key") or NEXT_KEY).upper()

    def take(self, now):
        """Ctrl + the key: take the job on offer. -> True when a job was taken."""
        of, self.offer = self.offer, None
        if not of or not self.on or now - of["t"] > OFFER_S + 5:      # (no telemetry: tick() did not end it)
            return False
        self.end = None
        if self.core.job_by_id(of["id"]) is None:
            self.core.toast("err", "That job is gone: pick one in F7 > Drive > Jobs")
            return False
        return bool(self.core.accept(of["id"], now)[0])

    # -- what the card shows
    def view(self, now):
        """None (no card) or {"mode": wait | ride | load | end, "name", "sub", "text", "warn", "stars", "face", "bars",
        "offer", ...}: plain values, compared to see if the card must be drawn again."""
        if not self.on or self.core.away:
            return None
        run = self.core.run
        of = self.offer if self.offer and now - self.offer["t"] <= OFFER_S + 5 else None
        offer = None if of is None else (of["name"], of["to"], self.far(of["m"]), self.eur(of["pay"]), int(of["pct"]), self.key())
        if self.job is None or run is None or run.finished:
            e = self.end
            if e is None and offer is None:
                return None
            e = e or {"title": "JOB DONE", "stars": None, "tip": "", "why": [], "face": 3, "name": "", "line": "", "shift": "", "ok": True}
            return {"mode": "end", "name": e["name"], "sub": e["title"], "text": e["line"], "warn": not e["ok"] or e["face"] < 2,
                    "stars": e["stars"], "tip": e["tip"], "why": tuple(e["why"]), "face": e["face"], "shift": e["shift"], "offer": offer}
        fresh = now - self.text_at <= BUBBLE_S
        if self.cust:
            on_board = run.t_pick is not None
            st = run.stars()
            face = st - 1 if on_board else 1 if "wait2" in self.told else 2 if "wait1" in self.told else 3
            more = max(0, int(_num(self.job.get("passengers"), 1)) - 1)
            return {"mode": "ride" if on_board else "wait", "name": self.cust["name"] + (f" +{more}" if more else ""),
                    "sub": self.cust["job"], "text": self.text if fresh else "", "warn": self.warn and fresh,
                    "stars": st if on_board else None, "face": face, "known": self.known_text(self.cust), "offer": None}
        ld = self.load or Load()
        aboard = self.t_pick is not None
        heat = self.heat(now)
        bump = now - self.bump_at < 3.0
        text = self.text if fresh else "Careful, that was a hard knock!" if bump else ld.p["tip"] if not aboard or \
            now - self.t_pick < 12 else "The load is sliding!" if ld.sliding else "Everything sits still"
        return {"mode": "load", "name": self.load_name(), "sub": "" if aboard else "Not loaded yet", "text": text,
                "warn": bump or (aboard and ld.sliding), "stars": None, "boxes": max(1, len(run.stops) - max(1, int(run.next))) if aboard else 0,
                "state": int(round(ld.state)), "heat": None if heat is None else int(round(heat / 5.0)) * 5, "kind": ld.kind, "offer": None}

    # -- the file
    def save(self):
        if not self.path:
            return
        try:
            _save(self.path, {"v": 1, "book": self.book, "shift": self.shift})
        except OSError:
            pass                           # the core says it when the app's folder cannot be written (rp_state.json)


def _load(path):
    import json
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save(path, obj):
    import json
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(path + ".tmp", path)


def attach(core, state_path=None, money=None):
    """The cabin, or None (the 6.3 taxi): never an error, the roleplay part must start."""
    try:
        return Cabin(core, os.path.join(os.path.dirname(state_path), STATE_FILE) if state_path else None, money)
    except Exception:
        try:
            return Cabin(core, None, money)            # a file it cannot read: without it
        except Exception:
            return None


# ---------------------------------------------------------------------------------------------------- the card
CARD_H, OFFER_H = 86, 40                   # design px, as wide as the overlay
BAY_W, BAY_H = 92, 70                      # the load from above


class Card:
    """A click-through window as wide as the roleplay overlay, right under it (over it when there is no room). Uses the
    overlay's fonts, scale and place, so it follows the HUD size, the corner and a drag."""

    def __init__(self, hud, cabin, host, pal):
        self.hud, self.cabin, self.host, self.P = hud, cabin, host, pal
        self.win = self.cv = None
        self.geo, self.shown, self.model, self.k = None, False, None, 0
        self._lift_at = -1e9

    def _build(self):
        tk = self.hud.tk
        self.win = tk.Toplevel(self.hud.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=self.P["bg"])
        self.cv = tk.Canvas(self.win, bg=self.P["bg"], highlightthickness=0, bd=0)
        self.cv.place(x=0, y=0)

    def spot(self, h):
        """(x, y, w, h) on the screen for a card of h design px."""
        x, y, w, hh = self.hud.geo
        ch, gap = int(round(h * self.hud.k)), max(2, int(round(4 * self.hud.k)))
        below = y + hh + gap
        return (x, below if below + ch <= self.hud.sh else max(0, y - gap - ch), w, ch)

    def frame(self, now):
        v = self.cabin.view(now) if self.hud.shown else None
        if v is None:
            return self.hide()
        self.draw(v, now)
        self.show()

    def show(self):
        if not self.shown:
            self.win.deiconify()
            self.win.update_idletasks()
            self._through()
            self.shown = True
        t = time.monotonic()
        if t - self._lift_at >= 1.0:
            self._lift_at = t
            self.win.lift()

    def hide(self):
        if self.shown:
            self.win.withdraw()
            self.shown = False

    def _through(self):
        """Clicks go to the game (as the overlay while it is locked)."""
        try:
            u, hwnd = self.host._u32(), self.host._frame_hwnd(self.win)
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20)
            u.SetLayeredWindowAttributes(hwnd, 0, 235, 0x2)
        except Exception:
            pass

    def union(self, r):
        """The overlay's rect + the card's, for the app's other cards that keep off it."""
        if r is None or not self.shown or self.geo is None:
            return r
        a, b = r, self.geo
        x, y = min(a[0], b[0]), min(a[1], b[1])
        return (x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y)

    # -- drawing (design px x k, the overlay's fonts)
    def _put(self, x, y, s, f, col, anchor="nw"):
        """Text as it is: past the app's translating create_text, which would look a Spanish line up once more."""
        self.cv._create("text", (x * self.k, y * self.k), dict(text=s, font=f, fill=col, anchor=anchor, tags=("s",)))

    def _cut(self, s, f, w):
        if f.measure(s) <= w * self.k:
            return s
        while s and f.measure(s.rstrip() + "\u2026") > w * self.k:
            s = s[:-1]
        return s.rstrip() + "\u2026" if s else ""

    def _text(self, x, y, s, fam, px, col, w=None, anchor="nw", tr=True):
        f = self.hud.font(fam, px)
        s = _tr(s) if tr else s
        s = self._cut(s, f, w) if w else s
        self._put(x, y, s, f, col, anchor)
        return f.measure(s) / self.k

    def draw(self, v, now):
        if self.win is None:
            self._build()
        hud, P = self.hud, self.P
        h = CARD_H + (OFFER_H if v.get("offer") else 0)
        geo = self.spot(h)
        if geo != self.geo or hud.k != self.k:
            self.geo, self.k, self.model = geo, hud.k, None
            self.win.geometry("%dx%d+%d+%d" % (geo[2], geo[3], geo[0], geo[1]))
            self.cv.configure(width=geo[2], height=geo[3])
            self.cv.place(x=0, y=0, width=geo[2], height=geo[3])
        if v != self.model:
            self.model = v
            self.cv.delete("s")
            self._static(v)
        self.cv.delete("d")
        (self._bay if v["mode"] == "load" else self._face)(v, now)

    def _static(self, v):
        cv, P, k, H = self.cv, self.P, self.k, self.hud
        W = self.geo[2] / k
        cv.create_rectangle(0, 0, self.geo[2] - 1, self.geo[3] - 1, outline=P["line"], tags=("s",))
        x = (BAY_W + 18) if v["mode"] == "load" else 82
        w = W - x - 12
        right = 0.0
        if v.get("stars"):
            f = H.font(H.HEAD, 13)
            t = "\u2605" * v["stars"] + "\u2606" * (5 - v["stars"])
            self._put(W - 12, 8, t, f, P["accent"], "ne")
            right = f.measure(t) / k + 8
        nw = self._text(x, 6, v["name"], H.HEAD, 15, P["fg"], w - right, tr=v["mode"] == "load" or v["stars"] is None)
        text_col = P["warn"] if v["warn"] else P["fg"]
        if v["mode"] == "end":
            parts = [_tr(t) for t in ((v["tip"],) if v["tip"] else ()) + v["why"]]
            col = P["money"] if v["tip"].startswith("tip") else P["muted"]
            self._text(x, 26, " \u00b7 ".join(parts) or _tr(v["sub"]), H.TEXT, 11.5, col, w, tr=False)
            self._words(x, 43, v["text"], w, text_col, 1 if v["shift"] else 2, quote=bool(v["text"]))
            if v["shift"]:
                self._text(x, 63, v["shift"], H.TEXT, 11, P["accent"], w)
        elif v["mode"] == "load":
            if v["sub"]:
                self._text(x + nw + 8, 9, v["sub"], H.TEXT, 10.5, P["muted"], max(20, w - nw - 8))
            self._words(x, 25, v["text"], w, text_col, 1, quote=False)
            y = 46
            for label, val in (("LOAD", v["state"]), ("HEAT", v["heat"])):
                if val is not None:
                    self._bar(x, y, w, label, val)
                    y += 18
        else:
            self._text(x + nw + 8, 9, v["sub"], H.TEXT, 11, P["muted"], max(20, w - right - nw - 8))
            if v["text"]:
                self._words(x, 28, v["text"], w, text_col, 2, quote=True)
            else:
                self._text(x, 30, v["known"], H.TEXT, 11.5, P["muted"], w)
                if v["mode"] == "wait":
                    self._text(x, 48, "waiting for you", H.TEXT, 11.5, P["muted"], w)
        of = v.get("offer")
        if of:
            name, to, far, pay, pct, key = of
            y = CARD_H
            cv.create_rectangle(1, y * k, self.geo[2] - 1, self.geo[3] - 1, fill=P["panel"], outline=P["line"], tags=("s",))
            f = H.font(H.HEAD, 11.5)
            t = _tr(f"Ctrl+{key}: take it")
            kw = f.measure(t) / k + 14
            cv.create_rectangle((W - 10 - kw) * k, (y + 8) * k, (W - 10) * k, (y + 31) * k, fill=P["accent"], outline="", tags=("s",))
            self._put(W - 10 - kw / 2, y + 19.5, t, f, "#111111", "center")
            lw = W - kw - 32
            self._text(12, y + 4, " \u00b7 ".join((_tr("NEXT JOB"), _tr(name), pay)), H.HEAD, 11.5, P["fg"], lw, tr=False)
            sub = [_tr(f"about {far} away")] + ([_tr(f"+{pct} % shift bonus")] if pct else [])
            self._text(12, y + 21, " \u00b7 ".join(sub), H.TEXT, 10.5, P["muted"], lw, tr=False)

    def _words(self, x, y, text, w, col, n, quote):
        """What is said, in at most n lines: at least 11 screen px where it fits (the HUD is small at 720p)."""
        s = _tr(text)
        words = ("\u201c" + s + "\u201d" if quote and s else s).split()
        px, lim = min(16.0, max(13.0, 11.0 / self.k)), w * self.k
        while True:
            f, out = self.hud.font(self.hud.TEXT, px), [""]
            for wd in words:
                t = (out[-1] + " " + wd).strip()
                if out[-1] and f.measure(t) > lim:
                    out.append(wd)
                else:
                    out[-1] = t
            if len(out) <= n or px <= 12.0:
                break
            px -= 1.0
        if len(out) > n:
            out[n - 1:] = [self._cut(" ".join(out[n - 1:]), f, w)]
        for i, line in enumerate(out):
            self._put(x, y + i * (px + 5), line, f, col)

    def _bar(self, x, y, w, label, val):
        cv, P, k = self.cv, self.P, self.k
        lw = max(40.0, self._text(x, y - 2, label, self.hud.HEAD, 10, P["muted"]) + 6)
        x0, x1 = x + lw, x + w - 40
        col = P["money"] if val >= 85 else P["accent"] if val >= 50 else P["danger"]
        if label == "HEAT":
            col = P["warn"] if val > 45 else P["accent"] if val >= 25 else P["police"]
        cv.create_rectangle(x0 * k, y * k, x1 * k, (y + 9) * k, fill=P["panel"], outline=P["line"], tags=("s",))
        if val > 0:
            cv.create_rectangle(x0 * k, y * k, (x0 + (x1 - x0) * val / 100.0) * k, (y + 9) * k, fill=col, outline="", tags=("s",))
        self._text(x + w, y - 3, "%d %%" % val, self.hud.HEAD, 10.5, col, anchor="ne")

    def _face(self, v, now):
        """The passenger: the head leans with the real cornering and braking, the face shows the mood."""
        cv, P, k = self.cv, self.P, self.k
        f = max(0, min(4, int(v["face"])))
        col = (P["danger"], P["warn"], P["accent"], "#b8d34a", P["money"])[f]
        gx, gy = self.cabin.g if v["mode"] == "ride" else (0.0, 0.0)
        dx, dy = max(-9.0, min(9.0, -gx * 1.6)), max(-7.0, min(7.0, -gy * 1.1))     # braking: the head nods down
        cx, cy, r = 41, 40, 21
        cv.create_arc((cx - 28) * k, 62 * k, (cx + 28) * k, 112 * k, start=0, extent=180, fill=P["faint"], outline="", tags=("d",))
        if v["mode"] == "ride":            # getting in: from the door into the seat
            dx -= 75.0 * (1.0 - self.cabin.boarding(now)) ** 2
        x, y = cx + dx, cy + dy
        cv.create_oval((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k, fill=col, outline="", tags=("d",))
        ex, ey = max(-9.0, dx) * 0.25, dy * 0.25
        for s in (-1, 1):
            px, py = x + s * 7 + ex, y - 5 + ey
            cv.create_oval((px - 2.6) * k, (py - 3) * k, (px + 2.6) * k, (py + 3) * k, fill="#111111", outline="", tags=("d",))
            if f <= 1:                     # frown
                cv.create_line((px - 4) * k, (py - 7 - s * 2) * k, (px + 4) * k, (py - 7 + s * 2) * k, fill="#111111",
                               width=max(1, 2 * k), tags=("d",))
        bend = (-6, -3, 0, 4, 7)[f]
        cv.create_line((x - 9 + ex) * k, (y + 9 + ey) * k, (x + ex) * k, (y + 9 + bend + ey) * k, (x + 9 + ex) * k, (y + 9 + ey) * k,
                       smooth=True, fill="#111111", width=max(1, 2.4 * k), tags=("d",))

    def _bay(self, v, now):
        """The load from above, the front of the car up: it slides by the real braking and cornering."""
        cv, P, k, ld = self.cv, self.P, self.k, self.cabin.load
        x0, y0 = 9, 8
        hot = now - self.cabin.bump_at < 0.5
        cv.create_rectangle(x0 * k, y0 * k, (x0 + BAY_W) * k, (y0 + BAY_H) * k, fill=P["panel"],
                            outline=P["danger"] if hot else P["line"], width=max(1, 2 * k), tags=("d",))
        cx, cy = x0 + BAY_W / 2.0, y0 + BAY_H / 2.0
        cv.create_polygon(cx * k, (y0 + 3) * k, (cx - 5) * k, (y0 + 9) * k, (cx + 5) * k, (y0 + 9) * k, fill=P["dim"], outline="",
                          tags=("d",))
        n = min(3, v["boxes"])
        if ld is None or not n:
            return
        size, gap = 20, 2
        full = n * size + (n - 1) * gap
        px, py = cx + ld.x * (BAY_W - full - 6) / 2.0, cy - ld.y * (BAY_H - size - 6) / 2.0       # y to the front = up
        lx, ly = max(-5.0, min(5.0, ld.ax * 0.8)), max(-5.0, min(5.0, -ld.ay * 0.8))              # the top leans over
        side, top = {"fragile": ("#a8637f", "#f2b8cf"), "hot": ("#a35518", "#ff9d4d"), "plants": ("#2f6d3c", "#6fce7f"),
                     "heavy": ("#4a525e", "#98a2b0"), "normal": ("#7a5a34", "#c99a5f")}[ld.kind]
        if ld.state < 50:
            top = P["danger"]
        for i in range(n):
            bx, by = px - full / 2.0 + i * (size + gap), py - size / 2.0
            cv.create_rectangle(bx * k, by * k, (bx + size) * k, (by + size) * k, fill=side, outline="", tags=("d",))
            cv.create_rectangle((bx + lx + 1) * k, (by + ly + 1) * k, (bx + lx + size - 1) * k, (by + ly + size - 1) * k, fill=top,
                                outline="#111111", tags=("d",))


# ---------------------------------------------------------------------------------------------------- the parking help
PARK_H = 104                               # design px, as wide as the overlay
VIEW = 92                                  # the view from above, square


class Park(Card):
    """The stop from above, the front of the car up: under the passenger card, or over the stack when there is no room."""

    def __init__(self, hud, cabin, host, pal, card):
        super().__init__(hud, cabin, host, pal)
        self.card = card

    def spot(self, h):
        x, y, w, hh = self.hud.geo
        ch, gap = int(round(h * self.hud.k)), max(2, int(round(4 * self.hud.k)))
        top, bottom = y, y + hh
        if self.card is not None and self.card.shown and self.card.geo:
            top, bottom = min(top, self.card.geo[1]), max(bottom, self.card.geo[1] + self.card.geo[3])
        return (x, bottom + gap if bottom + gap + ch <= self.hud.sh else max(0, top - gap - ch), w, ch)

    def frame(self, now):
        s = self.cabin.core.sample
        v = self.cabin.park(now, self.hud._pose(now, s) if s else None) if self.hud.shown else None
        if v is None:
            return self.hide()
        self.draw(v, now)
        self.show()

    def draw(self, v, now):
        if self.win is None:
            self._build()
        hud, P = self.hud, self.P
        geo = self.spot(PARK_H)
        if geo != self.geo or hud.k != self.k:
            self.geo, self.k = geo, hud.k
            self.win.geometry("%dx%d+%d+%d" % (geo[2], geo[3], geo[0], geo[1]))
            self.cv.configure(width=geo[2], height=geo[3])
            self.cv.place(x=0, y=0, width=geo[2], height=geo[3])
        cv, k = self.cv, self.k
        cv.delete("s")
        W = geo[2] / k
        col = P["money"] if v["ok"] else P["accent"]
        if v["fwd"] is not None:
            self._top(v, col)
        else:                              # done: a tick
            cx, cy = 6 + VIEW / 2.0, 6 + VIEW / 2.0
            cv.create_oval((cx - 30) * k, (cy - 30) * k, (cx + 30) * k, (cy + 30) * k, fill=col, outline="", tags=("s",))
            cv.create_line((cx - 14) * k, cy * k, (cx - 4) * k, (cy + 11) * k, (cx + 15) * k, (cy - 11) * k, fill="#111111",
                           width=max(2, 6 * k), capstyle="round", joinstyle="round", tags=("s",))
        x = VIEW + 20
        w = W - x - 12
        if v["left"] is not None:
            m = v["left"]
            self._text(x, 14, "%d m" % (m if m < 10 else round(m / 5.0) * 5), hud.HEAD, 32, P["fg"], w, tr=False)
            self._words(x, 60, v["text"], w, P["muted"], 2, quote=False)
        else:
            f = hud.font(hud.HEAD, 22)
            if f.measure(_tr(v["text"])) <= w * k:
                self._text(x, 32, v["text"], hud.HEAD, 22, col)
            else:
                self._words(x, 26, v["text"], w, col, 2, quote=False)
            if v["fwd"] is not None:
                y = 74
                cv.create_rectangle(x * k, y * k, (x + w) * k, (y + 9) * k, fill=P["panel"], outline=P["line"], tags=("s",))
                if v["hold"] > 0:
                    cv.create_rectangle(x * k, y * k, (x + w * v["hold"]) * k, (y + 9) * k, fill=col, outline="", tags=("s",))
        cv.create_rectangle(0, 0, geo[2] - 1, geo[3] - 1, outline=P["line"], tags=("s",))

    def _top(self, v, col):
        cv, P, k = self.cv, self.P, self.k
        d, r = math.hypot(v["fwd"], v["right"]), v["r"]
        half = max(r + 10.0, d + 8.0)      # metres from the car to the edge of the view: the stop is always in it
        q = VIEW / 2.0 / half
        cx = cy = 6 + VIEW / 2.0
        cv.create_rectangle(6 * k, 6 * k, (6 + VIEW) * k, (6 + VIEW) * k, fill=P["map"], outline="", tags=("s",))
        tx, ty, rr = cx + v["right"] * q, cy - v["fwd"] * q, r * q
        cv.create_oval((tx - rr) * k, (ty - rr) * k, (tx + rr) * k, (ty + rr) * k, outline=col, width=max(2, 3 * k),
                       fill=P["faint"] if not v["ok"] else "#143524", tags=("s",))
        cv.create_oval((tx - 2.5) * k, (ty - 2.5) * k, (tx + 2.5) * k, (ty + 2.5) * k, fill=col, outline="", tags=("s",))
        cv.create_polygon(cx * k, (cy - 10) * k, (cx + 6) * k, (cy + 7) * k, cx * k, (cy + 3) * k, (cx - 6) * k, (cy + 7) * k,
                          fill="#ffffff", outline="#111111", tags=("s",))
        # what sticks out of the view is covered: the text side and the edges
        e, W, H = 6 + VIEW, self.geo[2] / k, PARK_H
        for box in ((0, 0, W, 6), (0, e, W, H), (0, 0, 6, H), (e, 0, W, H)):
            cv.create_rectangle(*(c * k for c in box), fill=P["bg"], outline="", tags=("s",))


class Sounds:
    """Two short sounds made here (no files): a car door and a load put down. On with the app's voice, at its volume."""
    RATE = 22050

    def __init__(self, c, player=None):
        self.c, self.player, self.made = c, player, {}

    def volume(self):
        if self.c.get("rp_voice") is not True:
            return 0
        return max(0, min(100, int(_num(self.c.get("rp_vol_app"), 100))))

    @classmethod
    def wave(cls, name, vol):
        """The WAV as bytes: low thumps with a click, always the same."""
        import array
        import io
        import random
        import wave
        hits = ((0.0, 0.5, 95), (0.62, 1.0, 70)) if name == "door" else ((0.0, 1.0, 62), (0.17, 0.4, 80))
        rnd, n = random.Random(7), int(cls.RATE * 1.0)
        out = [0.0] * n
        for at, loud, hz in hits:
            low, i0 = 0.0, int(at * cls.RATE)
            for i in range(i0, min(n, i0 + int(0.32 * cls.RATE))):
                t = (i - i0) / cls.RATE
                low += (rnd.uniform(-1, 1) - low) * 0.12
                out[i] += loud * (0.75 * math.sin(2 * math.pi * hz * t) * math.exp(-t * 17) + 1.1 * low * math.exp(-t * 32)
                                  + 0.25 * rnd.uniform(-1, 1) * math.exp(-t * 260))
        top = max(abs(a) for a in out) or 1.0
        data = array.array("h", (int(a / top * 0.6 * 32767 * vol / 100.0) for a in out))
        b = io.BytesIO()
        with wave.open(b, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(cls.RATE)
            f.writeframes(data.tobytes())
        return b.getvalue()

    def play(self, name):
        vol = self.volume()
        if not vol:
            return False
        import threading
        threading.Thread(target=self._run, args=(name, vol), daemon=True).start()
        return True

    def _run(self, name, vol):
        try:
            b = self.made.get((name, vol)) or self.made.setdefault((name, vol), self.wave(name, vol))
            if self.player is not None:
                return self.player(b)
            import winsound
            winsound.PlaySound(b, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except Exception:
            pass                           # no sound card: silent
