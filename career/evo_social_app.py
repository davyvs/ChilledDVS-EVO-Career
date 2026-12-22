"""EVO Career app: the Nearby page (F7 > Driver > Nearby) and the message strip next to the roleplay HUD (2026-12-22).
Quick messages and chat, roadside help, best car votes, sending money. evo_social.py has the rules and the website's half;
this file is only the app: Social (what the last answers said, what still has to go out), Page (drawing) and Strip.

Everything travels in the position posts the app already sends ("soc" in, "soc" out). The app only reads; it presses no
key in the game and writes nothing into it. Messages stay in memory; the only file is the list of muted drivers."""
import collections
import json
import os
import time

import evo_social as so

try:
    import evo_i18n
except Exception:                       # pragma: no cover
    evo_i18n = None

SETTINGS = {"rp_social": ("off", "quick", "chat"), "rp_social_pop": (True, False), "rp_social_keys": (True, False)}
DEFAULTS = {"rp_social": "quick", "rp_social_pop": True, "rp_social_keys": False}
FILE = "rp_social.json"                 # the muted drivers (the website's opaque tags and their names)
KEEP, STRIP_S, STRIP_N = 40, 12.0, 3
OP_WAIT_S = 45.0                        # an own message that did not get out in this time is dropped (and said)
FRESH_S = 45.0                          # the last answer is this fresh, else the page says it has no contact
KEYS = ("hello", "thanks", "sorry", "follow", "wait", "pass")          # Ctrl + Shift + 1 to 6
TEXTS = {"hello": "Hello!", "thanks": "Thanks!", "sorry": "Sorry!", "follow": "Follow me", "wait": "Wait for me",
         "pass": "You can pass", "nice": "Nice driving!", "race": "Want to race?", "drift": "Want to drift?",
         "meet": "Let's meet here", "police": "Police ahead", "camera": "Speed camera ahead", "careful": "Careful, slow car",
         "hand": "Need a hand?", "fuel": "I am out of fuel", "yes": "Yes", "no": "No", "bye": "See you!"}
ES_TEXTS = {"hello": "\u00a1Hola!", "thanks": "\u00a1Gracias!", "sorry": "\u00a1Perd\u00f3n!", "follow": "S\u00edgueme",
            "wait": "Esp\u00e9rame", "pass": "Puedes pasar", "nice": "\u00a1Buena conducci\u00f3n!", "race": "\u00bfUna carrera?",
            "drift": "\u00bfHacemos drift?", "meet": "Quedamos aqu\u00ed", "police": "Polic\u00eda m\u00e1s adelante",
            "camera": "Radar m\u00e1s adelante", "careful": "Cuidado, coche lento", "hand": "\u00bfNecesitas ayuda?",
            "fuel": "No tengo gasolina", "yes": "S\u00ed", "no": "No", "bye": "\u00a1Hasta luego!"}
WHY = (("insult", "Insult"), ("hate", "Hate"), ("spam", "Spam"), ("other", "Other"))
TABS = (("msg", "Messages"), ("help", "Roadside help"), ("vote", "Best car"), ("send", "Send money"))

# every other player text of this feature, in Spanish (evo_i18n picks it up; {0} = whatever stands there)
ES = {
    "Nearby": "Cerca", "Messages": "Mensajes", "Roadside help": "Ayuda en ruta", "Best car": "Mejor coche",
    "Send money": "Enviar dinero", "Messages, help and votes": "Mensajes, ayuda y votaciones",
    "Near you": "Cerca de ti", "My crew": "Mi banda", "Off": "No", "Quick only": "Solo r\u00e1pidos", "Chat on": "Chat activado",
    "Send": "Enviar", "Mute": "Silenciar", "Report": "Denunciar", "Insult": "Insulto", "Hate": "Odio", "Spam": "Spam",
    "Other": "Otro", "Cancel": "Cancelar", "You": "T\u00fa", "crew": "banda",
    "{0} drivers near you": "{0} pilotos cerca", "1 driver near you": "1 piloto cerca", "Nobody near you": "Nadie cerca",
    "No messages yet": "A\u00fan no hay mensajes",
    "Messages from drivers near you and from your crew show here. They are gone after 10 minutes.":
        "Aqu\u00ed ves los mensajes de los pilotos cercanos y de tu banda. Desaparecen a los 10 minutos.",
    "Switch the chat on to write your own words and to read those of others.":
        "Activa el chat para escribir con tus palabras y leer las de los dem\u00e1s.",
    "Messages are off": "Los mensajes est\u00e1n desactivados",
    "Nobody can write to you and you cannot write. Switch them on above.":
        "Nadie puede escribirte y t\u00fa tampoco puedes. Act\u00edvalos arriba.",
    "Show messages while I drive": "Ver mensajes mientras conduzco",
    "Ctrl + Shift + 1 to 6 sends the first six": "Ctrl + May\u00fas + 1 a 6 env\u00eda los seis primeros",
    "Unmute all ({0})": "Quitar silencios ({0})", "{0} muted": "{0} silenciado",
    "Reported. Thank you.": "Denunciado. Gracias.",
    "Not open yet": "A\u00fan no est\u00e1 abierto",
    "The website does not have this yet. It opens by itself.": "La web a\u00fan no lo tiene. Se abrir\u00e1 solo.",
    "No contact with the website": "Sin contacto con la web",
    "Drive on the ChilledDVS Eifel server: this page works while the game runs.":
        "Conduce en el servidor Eifel de ChilledDVS: esta p\u00e1gina funciona con el juego abierto.",
    "Share my drive is off": "Compartir mi conducci\u00f3n est\u00e1 desactivado",
    "Switch it on in F7 > Settings to see who is near you.": "Act\u00edvalo en F7 > Ajustes para ver qui\u00e9n est\u00e1 cerca.",
    "Out of fuel?": "\u00bfSin gasolina?", "Call for help": "Pedir ayuda", "Help is called": "Ayuda pedida",
    "Drivers within 15 km see where you are until somebody helps you.":
        "Los pilotos a menos de 15 km ven d\u00f3nde est\u00e1s hasta que alguien te ayude.",
    "Works with an empty tank and the car stopped.": "Funciona con el dep\u00f3sito vac\u00edo y el coche parado.",
    "Waiting for a driver. {0} min left.": "Esperando a un piloto. Quedan {0} min.",
    "{0} is coming: {1} away": "{0} viene: a {1}",
    "Nobody can fill your tank in the game. The helper gets {0}, you get the money for {1} L.":
        "Nadie puede llenar tu dep\u00f3sito en el juego. Quien ayuda gana {0} y t\u00fa recibes el dinero de {1} L.",
    "There is no reward for helping yet.": "Ayudar a\u00fan no tiene recompensa.",
    "Drivers who need help": "Pilotos que necesitan ayuda",
    "Nobody needs help": "Nadie necesita ayuda",
    "Drivers near you who ran out of fuel show here.": "Aqu\u00ed ves a los pilotos cercanos sin gasolina.",
    "I will help": "Voy a ayudar", "Stop helping": "Dejar de ayudar", "Route": "Ruta",
    "Stop next to {0} for 8 seconds.": "Para junto a {0} durante 8 segundos.",
    "Vote for the best car": "Vota al mejor coche", "Start a vote": "Empezar votaci\u00f3n",
    "Park with at least 3 drivers close together, then start a vote. It takes 90 seconds. No money, only honour.":
        "Aparcad juntos al menos 3 pilotos y empieza la votaci\u00f3n. Dura 90 segundos. Sin dinero, solo por el honor.",
    "Put my car in": "Apuntar mi coche", "Vote": "Votar", "Your vote": "Tu voto", "Your car": "Tu coche", "Winner": "Ganador",
    "{0} s left": "Quedan {0} s", "{0} voted": "{0} han votado", "The vote is over": "La votaci\u00f3n ha terminado",
    "Not enough votes": "No hay votos suficientes",
    "Sending money is not open yet": "Enviar dinero a\u00fan no est\u00e1 abierto",
    "The career opens it later.": "Se abrir\u00e1 m\u00e1s adelante.",
    "To": "Para", "How much": "Cu\u00e1nto", "Not now": "Ahora no",
    "You can send up to {0} now. {1} % on top is the fee.": "Ahora puedes enviar hasta {0}. La comisi\u00f3n es un {1} % m\u00e1s.",
    "You earn no XP with it and it is not public.": "No da XP y no es p\u00fablico.",
    "Only send money to people you know. It cannot be undone.": "Env\u00eda dinero solo a quien conozcas. No se puede deshacer.",
    "Fee": "Comisi\u00f3n", "You pay": "Pagas", "Amount": "Cantidad",
    "Write the name of the driver": "Escribe el nombre del piloto", "Write how much": "Escribe cu\u00e1nto",
    "Send {0} to {1}": "Enviar {0} a {1}",
    "{0} needs help: no fuel, {1} km away": "{0} necesita ayuda: sin gasolina, a {1} km",
    "{0} is coming to help you": "{0} viene a ayudarte", "{0} had to turn back": "{0} ha tenido que irse",
    "{0} no longer needs help": "{0} ya no necesita ayuda", "The driver no longer needs help": "El piloto ya no necesita ayuda",
    "You helped {0}: your reward is on its way": "Has ayudado a {0}: tu recompensa est\u00e1 en camino",
    "You helped {0}. Thank you!": "Has ayudado a {0}. \u00a1Gracias!", "{0} helped you": "{0} te ha ayudado",
    "{0} started a vote for the best car": "{0} ha empezado una votaci\u00f3n al mejor coche",
    "Best car: {0} of {1}": "Mejor coche: {0} de {1}", "Best car: no winner this time": "Mejor coche: esta vez sin ganador",
    "Best car: a draw between {0} and {1}": "Mejor coche: empate entre {0} y {1}",
    "Not sent: {0}": "No enviado: {0}", "Not sent: no contact": "No enviado: sin contacto",
    # what the website answers
    "slow down: too many messages": "m\u00e1s despacio: demasiados mensajes",
    "you are not in a crew": "no est\u00e1s en una banda", "switch the chat on first": "activa primero el chat",
    "write a message first": "escribe primero un mensaje", "no links in the chat": "no se permiten enlaces en el chat",
    "no phone numbers in the chat": "no se permiten n\u00fameros de tel\u00e9fono en el chat",
    "that message has a character that is not allowed": "ese mensaje tiene un s\u00edmbolo no permitido",
    "not sent: that word is not allowed here": "no enviado: esa palabra no se permite aqu\u00ed",
    "you just said that": "acabas de decir eso", "no messages for you for {0} min": "no puedes escribir durante {0} min",
    "You cannot write for {0} min": "No puedes escribir durante {0} min",
    "that message is too long: {0} characters at most": "mensaje muy largo: escribe {0} letras como mucho",
    "pick who should read it": "elige qui\u00e9n debe leerlo", "update the app for this message": "actualiza la app para este mensaje",
    "a quick message cannot be reported: mute the driver instead": "un mensaje r\u00e1pido no se puede denunciar: silencia al piloto",
    "nobody near you can read that right now": "nadie cerca puede leerlo ahora",
    "nobody of your crew is online": "no hay nadie de tu banda en l\u00ednea",
    "update the app for this": "actualiza la app para esto", "that message is gone": "ese mensaje ya no est\u00e1",
    "5 reports a day at most": "5 denuncias al d\u00eda como m\u00e1ximo",
    "you still have fuel: help is for an empty tank": "a\u00fan tienes gasolina: la ayuda es para un dep\u00f3sito vac\u00edo",
    "stop the car first": "para primero el coche", "park your car first": "aparca primero",
    "you just called for help: try again in a few minutes": "acabas de pedir ayuda: prueba en unos minutos",
    "1 driver asked": "1 piloto avisado", "{0} drivers asked": "{0} pilotos avisados",
    "nobody is close right now: drivers who come near will see it": "ahora no hay nadie cerca: lo ver\u00e1 quien se acerque",
    "that driver no longer needs help": "ese piloto ya no necesita ayuda",
    "somebody else is already on the way": "otro piloto ya va de camino", "you are already helping somebody": "ya est\u00e1s ayudando a alguien",
    "your own tank is empty": "tu dep\u00f3sito tambi\u00e9n est\u00e1 vac\u00edo", "that is too far away": "est\u00e1 demasiado lejos",
    "you are too close for a reward, but thanks for helping": "est\u00e1s demasiado cerca para una recompensa, pero gracias por ayudar",
    "there is already a vote here": "ya hay una votaci\u00f3n aqu\u00ed", "there is no vote here": "aqu\u00ed no hay votaci\u00f3n",
    "a vote needs {0} drivers close together": "hacen falta {0} pilotos juntos para votar", "the vote is full": "la votaci\u00f3n est\u00e1 llena",
    "you started a vote a moment ago: let somebody else start the next one": "acabas de empezar una votaci\u00f3n: deja la siguiente a otro",
    "pick a car": "elige un coche", "you cannot vote for your own car": "no puedes votar a tu propio coche",
    # what the career answers about money
    "this is not open yet": "esto a\u00fan no est\u00e1 abierto", "pick how much to send": "elige cu\u00e1nto enviar",
    "{0} sent to {1} ({2} fee)": "{0} enviado a {1} (comisi\u00f3n {2})", "{0} sent to {1}": "{0} enviado a {1}",
    "you helped {0}: {1}": "has ayudado a {0}: {1}", "you cannot help yourself": "no puedes ayudarte a ti mismo",
    "roadside help is not paid yet": "ayudar a\u00fan no tiene recompensa", "that help is already paid": "esa ayuda ya est\u00e1 pagada",
    "{0} paid helps a day: thanks anyway": "{0} ayudas pagadas al d\u00eda: gracias de todos modos",
    "that driver had enough help today: no reward": "ese piloto ya recibi\u00f3 bastante ayuda hoy: sin recompensa",
    "you two helped each other in the last {0} days: no reward": "ya os ayudasteis en los \u00faltimos {0} d\u00edas: sin recompensa",
    "sending money is not open yet": "enviar dinero a\u00fan no est\u00e1 abierto", "you cannot send money to yourself": "no puedes enviarte dinero a ti mismo",
    "you can send {0} to {1} at a time": "puedes enviar de {0} a {1} cada vez",
    "finish routes on {0} different days first": "termina antes rutas en {0} d\u00edas distintos",
    "pay your fines first": "paga primero tus multas",
    "you can send money {0} times a day: try again tomorrow": "puedes enviar dinero {0} veces al d\u00eda: prueba ma\u00f1ana",
    "you can send {0} a day: try again tomorrow": "puedes enviar {0} al d\u00eda: prueba ma\u00f1ana",
    "you can only send money you earned yourself": "solo puedes enviar dinero que hayas ganado t\u00fa",
    "not enough money: it costs {0} with the fee": "no tienes bastante dinero: cuesta {0} con la comisi\u00f3n",
    "you can send {0} at most right now": "ahora puedes enviar {0} como m\u00e1ximo",
    "that driver sent you money this week: you cannot send it back": "ese piloto te envi\u00f3 dinero esta semana: no puedes devolverlo",
    "that driver is too new to get money": "ese piloto es demasiado nuevo para recibir dinero",
    "you can send one driver {0} a week": "puedes enviar {0} por semana a un mismo piloto",
    "that driver cannot get more money right now": "ese piloto no puede recibir m\u00e1s dinero ahora",
    "sent {0} to {1} ({2} fee)": "enviado {0} a {1} (comisi\u00f3n {2})", "sent {0} to {1}": "enviado {0} a {1}",
    "got {0} from {1}": "recibido {0} de {1}", "roadside help for {0}": "ayuda en ruta a {0}",
    "fuel money from {0}": "dinero para gasolina de {0}",
}
for _k, _en in TEXTS.items():
    if _en != ES_TEXTS[_k]:
        ES[_en] = ES_TEXTS[_k]
_add = getattr(evo_i18n, "add", None)
if callable(_add):
    _add(ES)

ART = {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "0,104 200,104 200,120 0,120", "h2"], ["rect", 34, 26, 78, 40, "r", 8],
             ["poly", "50,64 66,64 50,78", "r"], ["rect", 44, 36, 52, 6, "a", 2], ["rect", 44, 48, 36, 6, "m", 2],
             ["rect", 100, 54, 66, 34, "a~", 8], ["poly", "146,86 158,86 158,98", "a~"], ["circ", 118, 71, 4, "f"],
             ["circ", 133, 71, 4, "f"], ["circ", 148, 71, 4, "f"]]}


def _tr(s):
    return evo_i18n.tr(s) if evo_i18n is not None else s


def phrase(q):
    """A quick message in the reader's own language."""
    es = evo_i18n is not None and evo_i18n.LANG == "es"
    return (ES_TEXTS if es else TEXTS).get(q, "?")


def raw(s):
    """What a player wrote, drawn as written: the draw-time translation must not find a word of the app in it."""
    s = "".join(ch if ch.isprintable() else " " for ch in str(s).replace("\u200b", ""))
    return "\u200b" + s.replace(" ", "\u00a0")


def split_lines(measure, text, maxw, n):
    """text in at most n lines of maxw (measure = font.measure), each safe to draw as written."""
    out, cur = [], ""
    for wd in str(text).split():
        while measure(wd) > maxw and len(wd) > 1:                   # one endless word: cut it
            k = len(wd) - 1
            while k > 1 and measure((cur + " " + wd[:k]).strip()) > maxw:
                k -= 1
            out.append((cur + " " + wd[:k]).strip())
            cur, wd = "", wd[k:]
        t = (cur + " " + wd).strip()
        if cur and measure(t) > maxw:
            out.append(cur)
            cur = wd
        else:
            cur = t
    if cur:
        out.append(cur)
    if len(out) > n:
        last = out[n - 1]
        while last and measure(last + "\u2026") > maxw:
            last = last[:-1]
        out = out[:n - 1] + [last.rstrip() + "\u2026"]
    return [raw(x) for x in out]


def _s(v, n=60):
    s = v if isinstance(v, str) else ""
    return "".join(ch if ch.isprintable() else " " for ch in s).strip()[:n]


def _n(v, d=None):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e12 else d


def event_text(e, paid=False):
    """What one event of the website says (English; drawn through the translation), "" for a kind this app does not know."""
    k, who = e.get("kind"), _s(e.get("name"), 40)
    if k == "call":
        return f"{who} needs help: no fuel, {_n(e.get('km'), 0):g} km away"
    if k == "coming":
        return f"{who} is coming to help you"
    if k == "left":
        return f"{who} had to turn back"
    if k == "call_off":
        return f"{who} no longer needs help" if who else "The driver no longer needs help"
    if k == "helped":
        return f"You helped {who}: your reward is on its way" if e.get("paid") is True and paid else f"You helped {who}. Thank you!"
    if k == "got_help":
        return f"{who} helped you"
    if k == "vote":
        return f"{who} started a vote for the best car"
    if k == "voted":
        win = [w for w in e.get("win") or [] if isinstance(w, dict)] if isinstance(e.get("win"), list) else []
        if not win:
            return "Best car: no winner this time"
        if len(win) == 1:
            return f"Best car: {_s(win[0].get('car'), 40)} of {_s(win[0].get('name'), 40)}"
        return f"Best car: a draw between {_s(win[0].get('name'), 40)} and {_s(win[1].get('name'), 40)}"
    return ""


class Social:
    """The app's memory of it (no Tk, no network): body() goes into the position post, on_answer() reads the reply."""

    def __init__(self, core, path=None):
        self.core, self.path = core, path
        self.rows = collections.deque(maxlen=KEEP)      # newest last: {"id", "kind", "name", "w", "text" / "q", "at", "me"}
        self.out = collections.OrderedDict()            # k -> {"op", "at"}: goes with every post until it is answered
        self.ack, self.near, self.crew, self.quiet_t = 0, 0, False, 0.0
        self.calls, self.help, self.vote = [], None, None
        self.at, self.asked = None, None                # when the website last answered with "soc" / without it
        self.muted = {}
        self.send_rules, self.help_rules, self.mine = None, None, {}
        self.look = -1e9                                # when the page was last on the screen
        self.pop = collections.deque(maxlen=8)          # (time, name or "", text, raw) for the strip
        self.route = None                               # the call whose place the GPS was set to
        self._load()

    # -- settings
    def mode(self):
        v = self.core.c.get("rp_social")
        return v if v in SETTINGS["rp_social"] else DEFAULTS["rp_social"]

    def on(self):
        return self.mode() != "off"

    # -- the career's part (private.shop.social, private.social)
    def me(self, pv):
        pv = pv if isinstance(pv, dict) else {}
        shop = pv.get("shop") if isinstance(pv.get("shop"), dict) else {}
        r = shop.get("social") if isinstance(shop.get("social"), dict) else {}
        num = lambda b, *ks: isinstance(b, dict) and all(_n(b.get(k)) is not None for k in ks)               # noqa: E731
        self.send_rules = r.get("send") if num(r.get("send"), "min", "max", "fee_pct") else None
        self.help_rules = r.get("help") if num(r.get("help"), "pay", "litres") else None
        self.mine = pv.get("social") if isinstance(pv.get("social"), dict) else {}

    # -- out
    def push(self, op, now=None):
        k = os.urandom(6).hex()
        self.out[k] = {"op": dict(op, k=k), "at": self.core.clock() if now is None else now}
        while len(self.out) > 8:
            self.out.popitem(last=False)
        self.core.version += 1
        return k

    def say(self, to, q=None, text=None):
        if text is not None:
            text = so.clean_text(text)                  # told at once, not after a round trip (the website checks again)
            if so.bad_word(text):
                raise ValueError("not sent: that word is not allowed here")
        self.push({"op": "say", "to": to, **({"q": q} if q is not None else {"text": text})})

    def body(self, now):
        """The "soc" of the next position post, or None (messages off)."""
        if not self.on():
            return None
        for k in [k for k, o in self.out.items() if now - o["at"] > OP_WAIT_S]:
            del self.out[k]
            self.core.toast("err", "Not sent: no contact")
        ops, size = [], 0
        for o in list(self.out.values())[:4]:
            n = len(json.dumps(o["op"]))
            if ops and size + n > 900:                  # a post holds 4 KB, the map squares need the most of it
                break
            ops.append(o["op"])
            size += n
        return {"v": 1, "mode": self.mode(), "ack": self.ack, "ops": ops}

    def lively(self, now):
        """True while a parked driver should hear from the website every 2 seconds instead of every 10."""
        return self.on() and (now - self.look < 20 or self.help is not None or any(c["mine"] for c in self.calls)
                              or (self.vote is not None and "result" not in self.vote) or bool(self.out)
                              or bool(self.rows and now - self.rows[-1]["at"] < 60))

    # -- in
    def on_answer(self, j, now=None):
        now = self.core.clock() if now is None else now
        a = j.get("soc") if isinstance(j, dict) else None
        if not isinstance(a, dict) or a.get("v") != 1:
            self.asked = now
            self.near, self.calls, self.help, self.vote = 0, [], None, None
            return
        old = (self.near, self.crew, self.calls, self.help, self.vote)
        self.at = now
        self.near, self.crew = int(_n(a.get("near"), 0)), a.get("crew") is True
        self.quiet_t = now + _n(a.get("quiet_s"), 0)
        for r in a.get("res") if isinstance(a.get("res"), list) else []:
            o = self.out.pop(r.get("k"), None) if isinstance(r, dict) and isinstance(r.get("k"), str) else None
            if o is None:
                continue
            msg = _s(r.get("msg"), 160)
            if r.get("ok") is not True:
                self.core.toast("err", msg if msg.startswith("not sent") else f"Not sent: {msg}" if o["op"]["op"] == "say" else msg)
            elif msg == "reported":
                self.core.toast("ok", "Reported. Thank you.")
            elif msg:
                self.core.toast("ok", msg)
        new = False
        for e in a.get("ev") if isinstance(a.get("ev"), list) else []:
            i = e.get("id") if isinstance(e, dict) else None
            if not isinstance(i, int) or isinstance(i, bool) or i <= self.ack:
                continue
            self.ack = i
            new = self._event(e, now) or new
        self.calls = [c for c in (self._call(c) for c in (a.get("calls") if isinstance(a.get("calls"), list) else [])) if c][:6]
        h = a.get("help")
        self.help = {"left_s": int(_n(h.get("left_s"), 0)), "helper": _s(h.get("helper"), 40), "d": _n(h.get("d"))} \
            if isinstance(h, dict) else None
        self.vote = self._vote(a.get("vote"))
        if self.route and not any(c["id"] == self.route and c["mine"] for c in self.calls):
            g = self.core.gps
            if g and g.get("soc") == self.route:        # the help is over: its route goes too
                self.core.clear_gps()
            self.route = None
        if new or old != (self.near, self.crew, self.calls, self.help, self.vote):
            self.core.version += 1

    def _event(self, e, now):
        w = _s(e.get("w"), 12)
        if w and w in self.muted:
            return False
        row = {"id": e["id"], "kind": _s(e.get("kind"), 12), "name": _s(e.get("name"), 40), "w": w, "at": now - _n(e.get("age"), 0),
               "me": e.get("me") is True, "ch": "crew" if e.get("ch") == "crew" else "near"}
        if row["kind"] == "say":
            if e.get("q") in TEXTS:
                row["q"] = e["q"]
            elif isinstance(e.get("text"), str) and e["text"].strip():
                row["text"] = _s(e["text"], so.TEXT_MAX)
            else:
                return False
        else:
            row["text"] = event_text(e, self.help_rules is not None)
            if not row["text"]:
                return False
        self.rows.append(row)
        if not row["me"] and now - row["at"] < 60:
            self.pop.append((now, row))
        return True

    @staticmethod
    def _call(c):
        if not isinstance(c, dict) or not isinstance(c.get("id"), str) or _n(c.get("x")) is None or _n(c.get("z")) is None:
            return None
        return {"id": c["id"][:10], "name": _s(c.get("name"), 40), "w": _s(c.get("w"), 12), "x": c["x"], "z": c["z"],
                "d": _n(c.get("d"), 0), "mine": c.get("mine") is True}

    @staticmethod
    def _vote(v):
        if not isinstance(v, dict) or not isinstance(v.get("cars"), list):
            return None
        out = {"id": _s(v.get("id"), 10), "in": v.get("in") is True, "mine": v.get("mine") if isinstance(v.get("mine"), int) else None,
               "left_s": int(_n(v.get("left_s"), 0)), "voted": int(_n(v.get("voted"), 0)),
               "cars": [{"name": _s(c.get("name"), 40), "car": _s(c.get("car"), 48), "own": c.get("own") is True}
                        for c in v["cars"][:so.VOTE_CARS] if isinstance(c, dict)]}
        if isinstance(v.get("result"), list):
            out["result"] = [_s(c.get("name"), 40) for c in v["result"] if isinstance(c, dict)]
        return out

    # -- mute
    def mute(self, w, name):
        if not w:
            return
        self.muted[w] = name
        while len(self.muted) > 200:
            self.muted.pop(next(iter(self.muted)))
        rows = [r for r in self.rows if r["w"] != w or r["me"]]
        self.rows.clear()
        self.rows.extend(rows)
        self._save()
        self.core.toast("ok", f"{name} muted")

    def unmute_all(self):
        self.muted = {}
        self._save()
        self.core.version += 1

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                m = json.load(f).get("muted")
            self.muted = {k[:12]: _s(v, 40) for k, v in list(m.items())[:200] if isinstance(k, str)}
        except Exception:                               # noqa: BLE001 - no file yet, or a broken one: nobody is muted
            self.muted = {}

    def _save(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "muted": self.muted}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            self.core.toast("err", "Could not save the setting: it is back to before at the next start")

    # -- help
    def go_help(self, c):
        self.push({"op": "help_go", "id": c["id"]})
        self.set_route(c)

    def set_route(self, c):
        if self.core.set_gps({"name": c["name"], "x": c["x"], "z": c["z"]}) and self.core.gps:
            self.core.gps["soc"] = c["id"]
            if c["mine"]:
                self.route = c["id"]

    def after_help(self):
        """The website said yes to my help: the route belongs to it from now on."""
        g = self.core.gps or {}
        if not self.route and g.get("soc") and any(c["id"] == g["soc"] and c["mine"] for c in self.calls):
            self.route = g["soc"]

    def strip_rows(self, now):
        return [r for t, r in self.pop if now - t < STRIP_S][-STRIP_N:]


# ---------------------------------------------------------------------------------------------- the page
class Page:
    def __init__(self, menu):
        self.menu = menu                                # evo_rp_app.RPMenu (its _entry, _toast, _confirm)
        self.tab, self.to, self.rep = "msg", "near", None

    @property
    def soc(self):
        return self.menu.rp.core.soc

    def line(self):
        s = self.soc
        if any(c for c in s.calls):
            return "Drivers who need help"
        if s.vote is not None and "result" not in s.vote:
            return "Vote for the best car"
        return f"{s.near} drivers near you" if s.near > 1 else "1 driver near you" if s.near == 1 else "Messages, help and votes"

    def _tab(self, t):
        self.tab, self.rep = t, None

    @staticmethod
    def _raw(ui, x, y, s, fam, px, fill, anchor="w", maxw=None, bold=False, tags=()):
        """Paint.text for what a player wrote or is called: never looked up in the translation (see raw())."""
        f = ui.font(fam, px, bold)
        s = split_lines(f.measure, s, maxw * ui.S, 1)[:1] if maxw else [raw(s)]
        return ui.cv.create_text(x * ui.S, y * ui.S, text=s[0] if s else "", font=f, fill=fill, anchor=anchor, tags=tags)

    def draw(self, ui, d):
        s, p, P = self.soc, ui.paint, ui.pal
        now = self.menu.rp.core.clock()
        s.look = now
        x, y, w = ui.CX, ui.CY, ui.CW
        cx = x
        for t, label in TABS:
            n = len(s.calls) if t == "help" else 0
            cx += p.chip(cx, y, label, self.tab == t, lambda t=t: (self._tab(t), ui.render()), extra=str(n) if n else "") + 8
        near = f"{s.near} drivers near you" if s.near > 1 else "1 driver near you" if s.near == 1 else "Nobody near you"
        if s.on() and s.at is not None and now - s.at < FRESH_S:
            if self.tab == "msg" and s.quiet_t > now:       # why every button is grey
                p.text(x + w, y + 15, f"You cannot write for {int((s.quiet_t - now) // 60) + 1} min", ui.TEXT, 13, P["danger"], anchor="e")
            else:
                p.text(x + w, y + 15, near, ui.TEXT, 13, P["muted"], anchor="e")
        y += 44
        if self.tab == "send":
            return self._send(ui, d, x, y, w)
        if self.tab == "msg":
            y = self._modes(ui, x, y, w)
            if not s.on():
                return ui.notice(x, y, w, 110, "Messages are off", "Nobody can write to you and you cannot write. Switch them on above.",
                                 "lock")
        if not s.core.share:
            return ui.notice(x, y, w, 110, "Share my drive is off", "Switch it on in F7 > Settings to see who is near you.", "lock")
        if s.at is None or now - s.at > FRESH_S:
            if s.asked is not None and now - s.asked < FRESH_S:
                return ui.notice(x, y, w, 110, "Not open yet", "The website does not have this yet. It opens by itself.", "lock")
            return ui.notice(x, y, w, 110, "No contact with the website",
                             "Drive on the ChilledDVS Eifel server: this page works while the game runs.", "globe")
        {"msg": self._messages, "help": self._help, "vote": self._vote}[self.tab](ui, x, y, w)

    # -- messages
    def _modes(self, ui, x, y, w):
        p, s = ui.paint, self.soc
        cx = x
        for v, label in (("off", "Off"), ("quick", "Quick only"), ("chat", "Chat on")):
            cx += p.chip(cx, y, label, s.mode() == v, lambda v=v: self.menu.rp.set_setting("rp_social", v)) + 8
        return y + 40

    def _say(self, q=None, text=None):
        s = self.soc
        try:
            s.say(self.to, q, text)
        except ValueError as e:
            self.menu._toast("err", str(e))
            return False
        return True

    def _messages(self, ui, x, y, w):
        p, P, s = ui.paint, ui.pal, self.soc
        now = s.core.clock()
        if not s.crew:
            self.to = "near"
        else:
            cx = x + w
            for v, label in (("crew", "My crew"), ("near", "Near you")):        # who reads it, right on the line above
                tw = ui.font(ui.HEAD, 12).measure(_tr(label).upper()) / ui.S + 22
                cx -= tw
                p.chip(cx, y - 40, label, self.to == v, lambda v=v: (setattr(self, "to", v), ui.render()))
                cx -= 8
        quiet = s.quiet_t > now
        bw = (w - 40) / 6
        for i, q in enumerate(so.PHRASES):
            bx, by = x + (i % 6) * (bw + 8), y + (i // 6) * 36
            tag = p.button(bx, by, bw, 30, "", None if quiet else (lambda q=q: (self._say(q=q), ui.render())), "ghost", 11)
            self._raw(ui, bx + bw / 2, by + 15, phrase(q).upper(), ui.HEAD, 11, P["dim"] if quiet else P["fg"], "center", tags=(tag,))
        y += 114
        if s.mode() == "chat":
            def send(t):
                if t.strip() and self._say(text=t):
                    var.set("")
                ui.render()
            _e, var = self.menu._entry(ui, "soc_text", x, y, w - 130, 34, send, filt=lambda t: t[:so.TEXT_MAX])
            p.button(x + w - 120, y, 120, 34, "Send", None if quiet else (lambda: send(var.get())), "primary", 12)
        else:
            p.text(x, y + 17, "Switch the chat on to write your own words and to read those of others.", ui.TEXT, 13, P["muted"],
                   anchor="w", maxw=w)
        y += 44
        rows = list(s.rows)[-7:][::-1]
        if not rows:
            ui.notice(x, y, w, 100, "No messages yet",
                      "Messages from drivers near you and from your crew show here. They are gone after 10 minutes.", "check")
        for i, r in enumerate(rows):
            self._row(ui, r, x, y + i * 42, w, now)
        y = ui.CY + 620 - 32
        ui.toggle(x, y, s.core.c.get("rp_social_pop") is True, lambda: self._flip("rp_social_pop"))
        p.text(x + 64, y + 14, "Show messages while I drive", ui.TEXT, 13, P["fg"], anchor="w", maxw=250)
        ui.toggle(x + 330, y, s.core.c.get("rp_social_keys") is True, lambda: self._flip("rp_social_keys"))
        p.text(x + 394, y + 14, "Ctrl + Shift + 1 to 6 sends the first six", ui.TEXT, 13, P["fg"], anchor="w", maxw=360)
        if s.muted:
            p.button(x + w - 220, y - 1, 220, 30, f"Unmute all ({len(s.muted)})", lambda: (s.unmute_all(), ui.render()), "ghost", 11)

    def _flip(self, key):
        self.menu.rp.set_setting(key, self.soc.core.c.get(key) is not True)

    def _row(self, ui, r, x, y, w, now):
        p, P, s = ui.paint, ui.pal, self.soc
        ui.card(x, y, w, 38)
        said = r["kind"] == "say"
        can = said and not r["me"] and bool(r["w"])
        if said:
            self._raw(ui, x + 14, y + 19, _tr("You") if r["me"] else r["name"], ui.TEXT, 13,
                      P["accent"] if r["ch"] == "crew" else P["fg"], maxw=170, bold=True)
            tx, tw = x + 194, w - 194 - (220 if can else 70)
        else:
            tx, tw = x + 14, w - 90
        if "q" in r:
            self._raw(ui, tx, y + 19, phrase(r["q"]), ui.TEXT, 14, P["fg"])
        elif said:
            f = ui.font(ui.TEXT, 12.5)
            lines = split_lines(f.measure, r["text"], tw * ui.S, 2)
            for n, t in enumerate(lines):
                self._raw(ui, tx, y + (19 if len(lines) == 1 else 11 + n * 16), t, ui.TEXT, 12.5, P["fg"])
        else:
            p.text(tx, y + 19, r["text"], ui.TEXT, 13, P["accent"], anchor="w", maxw=tw)
        if can and self.rep == r["id"]:
            p.rect(x + w - 520, y + 2, 516, 34, P["panel"])
            for i, (why, label) in enumerate(WHY + (("", "Cancel"),)):
                p.button(x + w - 514 + i * 102, y + 5, 96, 28, label, lambda why=why: self._report(ui, r, why),
                         "bad" if why else "ghost", 11)
        elif can:
            p.button(x + w - 206, y + 5, 96, 28, "Mute", lambda: (s.mute(r["w"], r["name"]), ui.render()), "ghost", 11)
            if "text" in r:
                p.button(x + w - 104, y + 5, 96, 28, "Report", lambda: (setattr(self, "rep", r["id"]), ui.render()), "ghost", 11)
        else:
            m = int(max(0, now - r["at"]) // 60)
            p.text(x + w - 14, y + 19, f"{m} min" if m else "now", ui.TEXT, 11.5, P["muted"], anchor="e")

    def _report(self, ui, r, why):
        self.rep = None
        if why:
            self.soc.push({"op": "report", "id": r["id"], "why": why})
        ui.render()

    # -- roadside help
    def _km(self, m):
        return f"{m / 1000:.1f} km" if m >= 950 else f"{int(round(m / 10.0)) * 10} m"

    def _help(self, ui, x, y, w):
        p, P, s = ui.paint, ui.pal, self.soc
        core, h = s.core, s.help
        ui.card(x, y, w, 118, accent=h is not None)
        p.text(x + 20, y + 14, ("Help is called" if h else "Out of fuel?").upper(), ui.COND, 20, P["fg"])
        if h:
            t = f"{h['helper']} is coming: {self._km(h['d'] or 0)} away" if h["helper"] else \
                f"Waiting for a driver. {max(1, int(h['left_s'] // 60))} min left."
        else:
            t = "Drivers within 15 km see where you are until somebody helps you."
        p.text(x + 20, y + 54, t, ui.TEXT, 14, P["accent"] if h else P["fg"], anchor="w", maxw=w - 240)
        r = s.help_rules
        p.wrap(x + 20, y + 72, f"Nobody can fill your tank in the game. The helper gets {so.euro(r['pay'])}, you get the money for "
               f"{r['litres']:g} L." if r else "There is no reward for helping yet.", ui.TEXT, 12.5, P["muted"], w - 240, 2)
        smp, pct = core.sample or {}, core.tank.pct
        ready = pct is not None and pct <= so.CALL_FUEL and (smp.get("kmh") or 0) <= so.HELP_STOP_KMH and core.rules_on and core.on("fuel")
        if h:
            p.button(x + w - 200, y + 20, 180, 36, "Cancel", lambda: (s.push({"op": "help_stop"}), ui.render()), "ghost", 12)
        else:
            p.button(x + w - 200, y + 20, 180, 36, "Call for help", (lambda: (s.push({"op": "help_call"}), ui.render()))
                     if ready else None, "primary", 12)
            if not ready:
                p.wrap(x + w - 200, y + 62, "Works with an empty tank and the car stopped.", ui.TEXT, 11.5, P["muted"], 184, 3)
        y += 134
        p.text(x, y, "DRIVERS WHO NEED HELP", ui.COND, 19, P["fg"])
        y += 32
        if not s.calls:
            return ui.notice(x, y, w, 100, "Nobody needs help", "Drivers near you who ran out of fuel show here.", "check")
        busy = any(c["mine"] for c in s.calls)
        for i, c in enumerate(s.calls[:6]):
            ry = y + i * 62
            ui.card(x, ry, w, 56, accent=c["mine"])
            self._raw(ui, x + 18, ry + 28, c["name"], ui.TEXT, 14.5, P["fg"], bold=True, maxw=230)
            p.text(x + 262, ry + 28, f"Stop next to {c['name']} for 8 seconds." if c["mine"] else self._km(c["d"]), ui.TEXT, 13,
                   P["muted"], anchor="w", maxw=w - 262 - 320)
            p.button(x + w - 310, ry + 10, 120, 36, "Route", lambda c=c: (s.set_route(c), ui.render()), "ghost", 12)
            if c["mine"]:
                p.button(x + w - 180, ry + 10, 165, 36, "Stop helping", lambda: (s.push({"op": "help_leave"}), ui.render()), "ghost", 12)
            else:
                p.button(x + w - 180, ry + 10, 165, 36, "I will help", None if busy or h else (lambda c=c: (s.go_help(c), ui.render())),
                         "primary", 12)

    # -- best car
    def _vote(self, ui, x, y, w):
        p, P, s = ui.paint, ui.pal, self.soc
        v = s.vote
        if v is None:
            ui.card(x, y, w, 130)
            p.text(x + 20, y + 14, "VOTE FOR THE BEST CAR", ui.COND, 20, P["fg"])
            p.wrap(x + 20, y + 48, "Park with at least 3 drivers close together, then start a vote. It takes 90 seconds. No money, "
                   "only honour.", ui.TEXT, 13.5, P["muted"], w - 260, 3)
            stopped = ((s.core.sample or {}).get("kmh") or 0) <= so.HELP_STOP_KMH
            p.button(x + w - 210, y + 46, 190, 38, "Start a vote", (lambda: (s.push({"op": "vote_start"}), ui.render()))
                     if stopped and s.near >= so.VOTE_MIN - 1 else None, "primary", 12)
            return
        over = "result" in v
        p.text(x, y, ("The vote is over" if over else "Vote for the best car").upper(), ui.COND, 20, P["fg"])
        p.text(x + w, y + 12, ("" if v["result"] else "Not enough votes") if over else f"{v['left_s']} s left", ui.TEXT, 14,
               P["accent"], anchor="e")
        p.text(x + w - 130, y + 12, f"{v['voted']} voted", ui.TEXT, 13, P["muted"], anchor="e")
        y += 36
        for i, c in enumerate(v["cars"]):
            ry = y + i * 48
            win = over and c["name"] in v["result"]
            ui.card(x, ry, w, 43, accent=win or v["mine"] == i)
            self._raw(ui, x + 18, ry + 21, c["car"], ui.TEXT, 14, P["fg"], bold=True, maxw=430)
            self._raw(ui, x + 470, ry + 21, c["name"], ui.TEXT, 13, P["muted"], maxw=300)
            if win:
                p.pill(x + w - 14, ry + 11, "Winner", "ok", 12, anchor="e")
            elif c["own"]:
                p.pill(x + w - 14, ry + 11, "Your car", "grey", 12, anchor="e")
            elif v["mine"] == i:
                p.pill(x + w - 14, ry + 11, "Your vote", "accent", 12, anchor="e")
            elif not over:
                p.button(x + w - 124, ry + 6, 110, 31, "Vote", lambda i=i: (s.push({"op": "vote", "n": i}), ui.render()), "primary", 11)
        y += len(v["cars"]) * 48 + 8
        if not over and not v["in"] and len(v["cars"]) < so.VOTE_CARS:
            p.button(x, y, 200, 34, "Put my car in", lambda: (s.push({"op": "vote_join"}), ui.render()), "ghost", 12)

    # -- money
    def _send(self, ui, d, x, y, w):
        p, P, s = ui.paint, ui.pal, self.soc
        y = self.menu._note(ui, d, y)
        r = s.send_rules
        if r is None:
            return ui.notice(x, y, w, 110, "Sending money is not open yet", "The career opens it later.", "lock")
        most, why = int(_n(s.mine.get("send_max"), 0)), _s(s.mine.get("why"), 120)
        if most <= 0:
            return ui.notice(x, y, w, 110, "Not now", why[:1].upper() + why[1:] or "The career opens it later.", "lock")
        ui.card(x, y, w, 300, accent=True)
        p.text(x + 20, y + 16, "SEND MONEY", ui.COND, 22, P["fg"])
        p.text(x + 20, y + 56, f"You can send up to {so.euro(most)} now. {r['fee_pct']:g} % on top is the fee.", ui.TEXT, 13.5, P["fg"],
               maxw=w - 40)
        p.text(x + 20, y + 78, "You earn no XP with it and it is not public.", ui.TEXT, 12.5, P["muted"], maxw=w - 40)
        p.text(x + 20, y + 128, "To", ui.TEXT, 13.5, P["muted"], anchor="w")
        go = lambda *_a: self._ask(ui, d, name.get(), amount.get(), most)                                     # noqa: E731
        _e, name = self.menu._entry(ui, "soc_to", x + 120, y + 110, 330, 34, go, filt=lambda t: t[:40])
        _e, amount = self.menu._entry(ui, "soc_amount", x + 120, y + 156, 160, 34, go,
                                      filt=lambda t: "".join(ch for ch in t if ch.isdigit())[:7])
        p.text(x + 20, y + 174, "How much", ui.TEXT, 13.5, P["muted"], anchor="w")
        cx = x + 470
        for o in sorted((o for o in s.core.others if _s(o.get("name"))), key=lambda o: _n(o.get("d"), 1e9))[:4]:
            n = _s(o["name"], 40)
            tw = ui.font(ui.HEAD, 12).measure(n.upper()) / ui.S + 22
            if cx + tw > x + w - 16:
                break
            p.chip(cx, y + 112, n, False, lambda n=n: (name.set(n), ui.render()))
            cx += tw + 8
        cx = x + 300
        for n in (500, 1000, 2500, 5000):
            if r["min"] <= n <= most:
                cx += p.chip(cx, y + 158, so.euro(n), False, lambda n=n: (amount.set(str(n)), ui.render())) + 8
        p.button(x + 120, y + 208, 200, 40, "Send", go, "primary", 13)
        p.text(x + 20, y + 274, "Only send money to people you know. It cannot be undone.", ui.TEXT, 12.5, P["muted"], anchor="w",
               maxw=w - 40)

    def _ask(self, ui, d, to, amount, most):
        to, r = " ".join(_s(to, 40).split()), self.soc.send_rules
        n = int(amount) if amount.isdigit() else 0
        if not to:
            return self.menu._toast("err", "Write the name of the driver")
        if not n:
            return self.menu._toast("err", "Write how much")
        if not r["min"] <= n <= r["max"]:
            return self.menu._toast("err", f"You can send {so.euro(r['min'])} to {so.euro(r['max'])} at a time")
        if n > most:
            return self.menu._toast("err", f"You can send {so.euro(most)} at most right now")
        ok, why = self.menu._can(d)
        if not ok:
            return self.menu._toast("err", why)
        fee = so.fee_of(r, n)
        self.menu._confirm({"action": "soc_send", "params": {"to": to, "amount": n}, "label": f"Send {so.euro(n)} to {to}",
                            "title": f"Send {so.euro(n)} to {to}", "rows": [("Amount", so.euro(n)), ("Fee", so.euro(fee)),
                                                                          ("You pay", so.euro(n + fee))],
                            "note": "Only send money to people you know. It cannot be undone.", "ok": "Send", "bad": False})


# ---------------------------------------------------------------------------------------------- messages while driving
class Strip:
    """The last messages for 12 seconds under (or over) the roleplay HUD, in its width. Its own click-through window, so the
    HUD's drawing stays as it is. Hidden with the HUD."""

    def __init__(self, hud):
        self.hud, self.win, self.cv, self.key, self.geo, self.shown = hud, None, None, None, None, False

    def _make(self):
        tk = self.hud.tk
        self.win = tk.Toplevel(self.hud.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.cv = tk.Canvas(self.win, highlightthickness=0, bd=0, bg="#0a0c11")
        self.cv.pack(fill="both", expand=True)

    def draw(self, rows, show=True):
        """rows = Social.strip_rows(); [] hides it. show=False (tests): drawn, never put on the screen."""
        if not rows:
            return self.hide()
        hx, hy, hw, hh = self.hud.geo
        key = (tuple(r["id"] for r in rows), self.hud.geo, evo_i18n.LANG if evo_i18n else "")
        if key != self.key:
            self.key = key
            if self.win is None:
                self._make()
            k = self.hud.k
            f, fb = self.hud.font(self.hud.TEXT, 13), self.hud.font(self.hud.TEXT, 13, True)
            self.cv.delete("all")
            pad, lh = 8 * k, f.metrics("linespace") + 1
            y, colour = pad * .7, {"near": "#eef0f3", "crew": "#ffb000"}
            for r in rows:
                nx = pad
                if r["kind"] == "say":
                    name = r["name"] if len(r["name"]) <= 18 else r["name"][:17] + "\u2026"
                    self.cv.create_text(pad, y, text=raw(name + ":"), font=fb, fill=colour[r["ch"]], anchor="nw")
                    nx = pad + fb.measure(name + ":") + 6 * k
                    text = phrase(r["q"]) if "q" in r else r["text"]
                else:
                    text = _tr(r["text"])
                if hw - nx - pad < 90 * k:                  # a long name on a small HUD: the words go under it
                    nx, y = pad, y + lh
                for line in split_lines(f.measure, text, hw - nx - pad, 3):
                    self.cv.create_text(nx, y, text=line, font=f, fill="#eef0f3" if r["kind"] == "say" else "#ffb000", anchor="nw")
                    y += lh
                y += 3 * k
            h = int(y + pad * .5)
            top = hy + hh / 2.0 < self.hud.sh / 2.0
            sy = hy + hh + 6 if top else hy - 6 - h
            self.geo = (int(hx), int(max(0, min(self.hud.sh - h, sy))), int(hw), h)
            self.win.geometry("%dx%d+%d+%d" % (self.geo[2], self.geo[3], self.geo[0], self.geo[1]))
        if show and not self.shown:
            self.win.deiconify()
            self.win.update_idletasks()
            self._click_through()
            self.shown = True

    def _click_through(self):
        try:
            u, hwnd = self.hud.host._u32(), self.hud.host._frame_hwnd(self.win)
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20)
            u.SetLayeredWindowAttributes(hwnd, 0, 235, 0x2)
        except Exception:                                   # noqa: BLE001 - as the HUD: then it is only not see-through
            pass

    def hide(self):
        if self.shown:
            self.win.withdraw()
            self.shown = False
        self.key = None

    def rect(self):
        return self.geo if self.shown else None


class Glue:
    """What evo_rp_app.RPMode calls: tick (posts sooner, the keys), hud (the strip), rect (HUD + strip)."""

    def __init__(self, mode):
        self.mode, self.strip, self.down, self.key_at = mode, None, set(), 0.0

    def tick(self, now):
        m, s = self.mode, self.mode.core.soc
        net = m.net
        s.after_help()
        if not s.on() or net.status != "ok":
            return
        if s.out and net.next_at - now > 1.0:               # something to say: with a post now, not in 10 seconds
            net.next_at = now + 1.0                         # the website takes one post a second
        elif s.lively(now) and net.next_at - now > 2.0:
            net.next_at = now + 2.0
        if m.core.c.get("rp_social_keys") is True and now - self.key_at >= 0.05:
            self.key_at = now
            self.keys()

    def keys(self):
        """Ctrl + Shift + 1 to 6 (off by default): the first six phrases to the drivers near you. Only while the game runs."""
        m = self.mode
        fn = getattr(m.host, "_key_is_down", None)
        if fn is None or not m.core.live or m.core.away:
            return
        if not (fn(0x11) and fn(0x10)):
            self.down.clear()
            return
        for i, q in enumerate(KEYS):
            if not fn(0x31 + i):
                self.down.discard(i)
            elif i not in self.down:
                self.down.add(i)
                m.core.soc.say("near", q)

    def hud(self, now, visible):
        m = self.mode
        if m.hud is None:
            return
        rows = m.core.soc.strip_rows(now) if visible and m.core.soc.on() and m.core.c.get("rp_social_pop") is True else []
        if rows and self.strip is None:
            self.strip = Strip(m.hud)
        if self.strip is not None:
            self.strip.draw(rows)

    def rect(self, r):
        """The HUD's rect with the strip in it, so the app's other overlays keep off both."""
        q = self.strip.rect() if self.strip is not None and r is not None else None
        if q is None:
            return r
        x, y = min(r[0], q[0]), min(r[1], q[1])
        return x, y, max(r[0] + r[2], q[0] + q[2]) - x, max(r[1] + r[3], q[1] + q[3]) - y


class Demo:
    """--rp-demo: a real Hub with three made-up drivers around you. Nothing leaves this PC."""

    def __init__(self, clock=time.time):
        self.clock, self.hub, self.n, self.said = clock, so.Hub(b"demo", clock=clock), 0, 0.0

    def answer(self, body):
        now = self.clock()
        me = {"name": "Max Eifel", "crew": "aaaaaaaaaa", "x": body["x"], "z": body["z"], "v": body.get("v") or 0.0,
              "fuel": body.get("fuel_pct"), "show": True, "car": body.get("car") or "Car"}
        ops = []
        if now - self.said > 15 and "me" in self.hub.who:
            self.said = now
            ops = [{"k": f"{self.n:08x}", "op": "say", "to": "near", "q": so.PHRASES[self.n % len(so.PHRASES)]}]
            self.n += 1
        for i, (name, car, dx) in enumerate((("Lotte_88", "BMW M2", 60), ("TurboTim", "Porsche 911", 30), ("Officer Ronny", "Audi RS3", -40))):
            self.hub.step(f"demo{i}", {"v": 1, "mode": "chat", "ops": ops if i == self.n % 3 else []},
                          {"name": name, "crew": "aaaaaaaaaa", "x": body["x"] + dx, "z": body["z"], "v": 0.0, "fuel": 40.0, "show": True,
                           "car": car}, now)
        return self.hub.step("me", body["soc"], me, now)
