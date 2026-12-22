"""Wanted stars in the app (2026-12-21): the countdown on the HUD, the YOUR STARS card in F7 > Police, paying at a police
station, and this feature's Spanish. The rules are evo_stars; this file has no network and no window of its own: RPCore
holds one StarBox, RPNet sends the payment, RPMenu draws the card. A website without the "stars" keys (before this
feature) shows exactly what the app showed before, plus the countdown of the app's own fresh fines."""
import math

import evo_rp as R
import evo_stars as S

WAIT_S = 180.0                          # "Payment sent" at most this long (the career answers within a minute or so)


def _dct(v):
    return v if isinstance(v, dict) else {}


def eur(n, cur):
    return ("\u20ac" if cur in ("EUR", "", None) else str(cur)[:4] + " ") + f"{int(n):,}"


def far(m):
    return f"{m / 1000:.1f} km" if m >= 950 else f"{int(round(m / 10.0)) * 10} m"


def mins(s):
    return f"{max(1, int(math.ceil(s / 60.0)))} min"


class StarBox:
    def __init__(self, core):
        self.core = core
        self.off = 0.0                  # the website's clock minus this PC's (fade times are the career's clock)
        self.wait = None                # {"id", "at"}: a payment on its way to the career
        self._key, self._told, self._own = None, False, (None, [])

    # -- from the network
    def on_clock(self, server_time):
        t = S._num(server_time)
        if t is not None and t > 1e9:
            off = t - self.core.clock()
            self.off = off if abs(off) > 3.0 else 0.0

    def on_answer(self, status, j):
        """The website's answer to a payment: at home the career's verdict is in it, else it comes with on_me."""
        core, j = self.core, _dct(j)
        self.wait = None
        if status == 200 and j.get("ok") is True:
            it = _dct(j.get("item"))
            if it.get("status") in ("done", "failed"):
                self._result(it)
            else:
                self.wait = {"id": it.get("id"), "at": core.clock()}
        elif status is None:
            core.toast("err", "Stars not paid off: chilleddvs.com unreachable")
        else:
            core.toast("err", f"Stars not paid off: {str(j.get('error') or status)[:120]}")
        core.version += 1

    def on_me(self, me):
        """The career's answer to a waiting payment is in the driver's list of actions."""
        if self.wait is None:
            return
        rows = _dct(me).get("pending")
        for it in rows if isinstance(rows, list) else []:
            if isinstance(it, dict) and self.wait["id"] is not None and it.get("id") == self.wait["id"] \
                    and it.get("status") in ("done", "failed"):
                self.wait = None
                self._result(it)
                return

    def _result(self, it):
        ok, text = it.get("status") == "done", str(it.get("result") or "")[:120]
        self.core.toast("ok" if ok else "err", ("Stars paid off: " if ok else "Stars not paid off: ") + (text or "?"),
                        voice="Your stars are gone." if ok else None)

    # -- when they fade (this PC's clock)
    def career_fades(self, now):
        """The career's fade times still to come, None when it sent none (an older website, or no stars)."""
        v = _dct(_dct(self.core.mine).get("stars")).get("fades")
        return [t - self.off for t in S.clean_fades(v) if t - self.off > now] if isinstance(v, list) else None

    def fades(self, now):
        fines, since = self.core.own_fines()
        key = (tuple((f["t"], f["over"]) for f in fines), since, id(self.core.rules))
        if key != self._own[0]:         # asked ~20 times a second: worked out once per fine
            self._own = (key, S.fades(fines, now, self.core.rules, since, R.wanted_level) if fines else [])
        return S.merge([t for t in self._own[1] if t > now], self.career_fades(now) or [])

    def hud(self, now):
        """"-1 in 7:12" under the stars, "" when the career did not say."""
        fd = self.fades(now)
        if not fd:
            return ""
        s = int(math.ceil(fd[0] - now))
        return f"-1 in {s // 60}:{s % 60:02d}"

    def line(self, now=None):
        now = self.core.clock() if now is None else now
        fd = self.fades(now)
        if not fd:
            return f"Wanted: a star fades every {int(S._num(_dct(self.core.rules.get('wanted')).get('decay_min'), 10))} min"
        return f"Next star gone in {mins(fd[0] - now)}" + (f", all gone in {mins(fd[-1] - now)}" if len(fd) > 1 else "")

    # -- paying
    def rules(self):
        core = self.core
        if core.practice or core.act is None or not core.on("cameras"):
            return None
        return S.clean_rules(_dct(core.rules_block).get("stars"))

    def view(self, now=None):
        """{"stars", "price", "station", "dist", "at", "can", "text"} of the payment, None when there is none to make."""
        core = self.core
        now = core.clock() if now is None else now
        stars, r = core.wanted(now), self.rules()
        if not stars or r is None:
            return None
        fee, s = S.price(r, stars), core.sample
        st, d = S.nearest(r, s["x"], s["z"]) if s else (r["stations"][0], None)
        at = d is not None and d <= r["radius_m"]
        price = eur(fee, core.currency)
        out = {"stars": stars, "price": price, "station": st, "dist": d, "at": at, "can": False}
        if self.wait is not None:
            text = "Payment sent, one moment"
        elif int(S._num(_dct(_dct(core.mine).get("stars")).get("today"), 0)) >= r["per_day"]:
            text = f"You paid {r['per_day']} times today: wait until they fade"
        elif core.money is not None and core.money < fee:
            text = f"You need {price} to pay them off"
        elif not at:
            text = f"Or pay {price} at the {st['name']} police station" + (f" ({far(d)} away)" if d is not None else "")
        elif s["kmh"] > S.STOP_KMH:
            text = "Stand still to pay"
        else:
            text, out["can"] = f"You are at the {st['name']} police station", True
        return dict(out, text=text)

    def feed(self, now):
        """Every telemetry sample: say it once on arrival, and redraw F7 when a word on the card changes."""
        if self.wait is not None and self.core.clock() - self.wait["at"] > WAIT_S:
            self.wait = None
        wanted = self.core.wanted(now)
        if not wanted and self._key is None:
            return
        v = self.view(now) if wanted else None
        if v and v["can"] and not self._told:
            self._told = True
            self.core.toast62("money", f"Police station: pay {v['price']} to lose your stars (F7 > Police)",
                              f"stars:{int(now)}")
        elif not v or not v["at"]:
            self._told = False
        key = (wanted, self.line(now), v and (v["can"], v["at"], v["price"], v["at"] or int((v["dist"] or 0) / 500))) \
            if wanted else None
        if key != self._key:
            self._key = key
            self.core.version += 1

    def pay(self, send):
        """The button: the stars the driver sees go along, so he never pays for one more than that."""
        v = self.view()
        if not v or not v["can"]:
            return False
        if not send(v["stars"]):
            self.core.toast("err", "Sign in first: F7 > Settings > Sign in with Steam")
            return False
        self.wait = {"id": None, "at": self.core.clock()}
        self.core.version += 1
        return True

    def route(self):
        v = self.view()
        return bool(v) and self.core.set_gps({"name": f"Police station {v['station']['name']}", "x": v["station"]["x"],
                                              "z": v["station"]["z"]})

    # -- F7 > Police
    def card(self, ui, x, y, w, send):
        """YOUR STARS, 96 high -> the y below it."""
        P, p, v = ui.pal, ui.paint, self.view()
        stars = self.core.wanted()
        ui.card(x, y, w, 96, accent=True)
        p.text(x + 20, y + 14, "YOUR STARS", ui.COND, 20, P["fg"])
        p.text(x + 190, y + 13, "\u2605" * stars + "\u2606" * (3 - stars), ui.HEAD, 18, P["danger"])
        p.text(x + 20, y + 44, self.line(), ui.TEXT, 14, P["fg"], bold=True, maxw=w - 270)
        p.text(x + 20, y + 68, v["text"] if v else "Stars go away by themselves if you get no new fines.", ui.TEXT, 12.5,
               P["muted"], maxw=w - 270)
        if v and not v["at"]:
            p.button(x + w - 230, y + 28, 210, 40, "Route to station", lambda: (self.route(), ui.render()), "ghost", 12)
        elif v:
            p.button(x + w - 230, y + 28, 210, 40, f"Pay {v['price']}",
                     (lambda: (self.pay(send), ui.render())) if v["can"] else None, "primary", 13)
        return y + 108


# the texts of evo_stars and this file; evo_i18n.add takes "{0}" templates and plain texts in one dict
ES = {
    "YOUR STARS": "TUS ESTRELLAS",
    "Next star gone in {0}": "La pr\u00f3xima estrella se va en {0}",
    "Next star gone in {0}, all gone in {1}": "La pr\u00f3xima estrella se va en {0}, todas en {1}",
    "Stars go away by themselves if you get no new fines.": "Las estrellas se van solas si no te ponen m\u00e1s multas.",
    "-1 in {0}": "-1 en {0}",
    "Pay {0}": "Pagar {0}",
    "Route to station": "Ruta a la comisar\u00eda",
    "Or pay {0} at the {1} police station ({2} away)": "O paga {0} en la comisar\u00eda de {1} (a {2})",
    "You are at the {0} police station": "Est\u00e1s en la comisar\u00eda de {0}",
    "Police station {0}": "Comisar\u00eda de {0}",
    "Stand still to pay": "P\u00e1rate para pagar",
    "You need {0} to pay them off": "Necesitas {0} para quitarlas",
    "You paid {0} times today: wait until they fade": "Hoy ya has pagado {0} veces: espera a que se vayan",
    "Payment sent, one moment": "Pago enviado, un momento",
    "Police station: pay {0} to lose your stars (F7 > Police)":
        "Comisar\u00eda: paga {0} y pierde tus estrellas (F7 > Polic\u00eda)",
    "Stars paid off: {0}": "Estrellas pagadas: {0}",
    "Stars not paid off: {0}": "Estrellas sin pagar: {0}",
    "Stars not paid off: chilleddvs.com unreachable": "Estrellas sin pagar: no se puede conectar con chilleddvs.com",
    "Your stars are gone": "Ya no tienes estrellas",
    # the website's and the career's answers
    "paying off stars is not open yet": "pagar las estrellas a\u00fan no est\u00e1 disponible",
    "your app is not sending your position: drive with it running": "tu app no env\u00eda tu posici\u00f3n: conduce con ella abierta",
    "the career has no stars for you right now: try again in a few seconds":
        "la carrera no te ve estrellas ahora mismo: prueba otra vez en unos segundos",
    "your last payment is still on its way: one moment": "tu \u00faltimo pago a\u00fan est\u00e1 en camino: un momento",
    "park at a police station first": "aparca primero en una comisar\u00eda",
    "stand still for {0} seconds first": "qu\u00e9date parado {0} segundos primero",
    "the police are close: get away from them first": "la polic\u00eda est\u00e1 cerca: al\u00e9jate primero",
    "that is not a police station": "eso no es una comisar\u00eda",
    "your stars are gone already: nothing to pay": "tus estrellas ya se han ido: no hay nada que pagar",
    "you have {0} stars now: look at the new price and pay again": "ahora tienes {0} estrellas: mira el nuevo precio y paga otra vez",
    "you can pay off stars {0} times a day: wait until they fade": "puedes pagar estrellas {0} veces al d\u00eda: espera a que se vayan",
    "not enough money: {0} for {1} star": "no tienes dinero suficiente: {0} por {1} estrella",
    "not enough money: {0} for {1} stars": "no tienes dinero suficiente: {0} por {1} estrellas",
    "{0} paid at the {1} police station: your stars are gone": "{0} pagados en la comisar\u00eda de {1}: ya no tienes estrellas",
    "stars paid off at the {0} police station": "estrellas pagadas en la comisar\u00eda de {0}",
}
try:
    import evo_i18n as _i18n
    getattr(_i18n, "add", lambda table: 0)(ES)
except ImportError:
    pass
