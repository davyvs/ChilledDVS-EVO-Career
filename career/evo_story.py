"""EVO Career story "Box 7" (2026-12-22): five chapters told in short phone calls and messages.

One stdlib module for both sides, no file I/O except the app's own "heard" list, no wall clock in the fold.
  * the engine (evo_career.py, _mod62("evo_story")): Fold checks the goals, rows are paid through the career's pay();
    private() and catalog() are the exports. It uses the same goal counters as the story chapters of 16/12 (stat()),
    which stay as they are and keep paying.
  * the app (evo_drift.py): view() makes one safe dict of the exports, draw() is the F7 > Story > Chapters page,
    Calls plays new calls (Windows voice when it is on, always one short toast) and remembers what was heard.
The website draws the same exports itself (evo-me.html).

Rules: off until career_config.json says "story": {"enabled": true, "start": "YYYY-MM-DD HH:MM:SS"}. Nothing before
start counts. A goal with "since" counts from the moment its chapter opened; the others are "have it or not" (a car, a
crew, a place you have been). A reached goal stays reached. Each chapter pays once; chapters go in order; no other part
of the career waits for the story. Changing pay or goals after start rewrites what drivers already got: do not.
"""
import datetime
import json
import math
import os
import re

NAME = "Box 7"
ROUTE = "Story"
CELL_M = 50
PLACE_R = 300                   # you were there: a counted map square this close to the village centre
PLACES = {                      # eifel_world.json places on roads really driven in EVO (test_story checks them)
    "adenau": (1459.0, 855.3), "breidscheid": (2878.7, 1516.9), "honerath": (-718.6, 1373.4),
    "doettinger": (5150.6, 4444.8)}
NEEDS = {"deliveries": "jobs", "taxi_rides": "jobs", "convoys": "jobs", "jobs": "jobs", "job_km": "jobs",
         "licence_points": "licence", "contracts": "contracts", "crew": "crews"}
WAITS = {"jobs": " (waits for jobs)", "licence": " (waits for licence points)", "map": " (waits for the map)",
         "contracts": " (waits for daily contracts)", "crews": " (waits for crews)"}
MAX_PAY, MAX_XP = 5000, 50      # config bounds of one chapter

CAST = {"grete": ("Grete", "runs the yard in Adenau"), "jo": ("Jo", "mechanic at the yard"),
        "nele": ("Nele", "drives for Saal"), "saal": ("Saal", "wants to buy the yard")}


def _g(gid, text, *any_):
    return {"id": gid, "text": text, "any": any_}           # any_: (metric, target, since the chapter opened)


# "calls": {"open": [...], "<goal id>": [...], "close": [...]}: (who, line); 3+ lines or open/close = a call
CHAPTERS = (
    {"id": "key", "name": "Box 7", "money": 500, "xp": 10, "title": None,
     "text": "Your aunt Rosa left you a key with a number on it. Nothing else. It fits a garage in Adenau.",
     "goals": (_g("adenau", "Drive through Adenau", ("place:adenau", 1, False)),
               _g("breid", "Drive through Breidscheid", ("place:breidscheid", 1, False)),
               _g("first", "Finish a route or a job", ("finishes", 1, True), ("jobs", 1, True))),
     "calls": {
         "open": (("grete", "This is Grete Hollmann, from the yard in Adenau. You have Rosa's key, right? The one for Box 7."),
                  ("grete", "Don't expect too much. Rosa was my best driver for thirty years, but the box is empty."),
                  ("grete", "Come through Adenau first. Then drive a bit and get to know the roads.")),
         "adenau": (("grete", "I saw you drive past. The key works, but the door sticks. Kick it, low on the left."),),
         "breid": (("jo", "Jo here, I fix Grete's cars. Was that you in Breidscheid? You corner like Rosa. She scared me too."),),
         "close": (("grete", "Look on the shelf in Box 7. Rosa's notebook is there. She wrote down five rules."),
                   ("grete", "Rule one: know the road before you trust it. You have just done that one."),
                   ("grete", "Four to go. And I could use a driver."))}},
    {"id": "round", "name": "Rosa's Round", "money": 1000, "xp": 15, "title": None,
     "text": "Every day Rosa drove the same round. Her customers still call the yard. Now they get you.",
     "goals": (_g("deliver", "Do 2 deliveries", ("deliveries", 2, True)),
               _g("taxi", "Drive 1 taxi ride", ("taxi_rides", 1, True)),
               _g("km", "Drive 15 km with jobs", ("job_km", 15, True)),
               _g("honerath", "Drive through Honerath", ("place:honerath", 1, False))),
     "calls": {
         "open": (("grete", "My phone does not stop ringing. The bakery, the pharmacy, all of Rosa's old customers."),
                  ("grete", "Do two deliveries and a taxi ride for me. You find them in F7, under Jobs."),
                  ("grete", "And watch out for a man called Saal. He is buying every garage in the valley.")),
         "taxi": (("grete", "Your passenger called. She says you talk less than Rosa did. I think she liked it."),),
         "honerath": (("saal", "Viktor Saal here. I see Rosa's round is running again. Enjoy it. That yard will be mine soon."),),
         "close": (("grete", "Everything delivered and nobody complained. That never happened to Rosa."),
                   ("grete", "Rule two in the notebook: people remember who shows up."),
                   ("grete", "Saal was here. He wants to buy the yard. I told him I would think about it."))}},
    {"id": "wheels", "name": "Four Wheels", "money": 1500, "xp": 20, "title": {"id": "box7_driver", "name": "Rosa's Driver"},
     "text": "Saal bought the cars of the yard and wants them back. You need a car with your own name on it.",
     "goals": (_g("car", "Get a car of your own (F7 > Garage)", ("cars_got", 1, False)),
               _g("licence", "Have 10 or more licence points", ("licence_points", 10, False)),
               _g("jobs", "Do 3 more jobs", ("jobs", 3, True)),
               _g("routes", "Finish 2 routes", ("finishes", 2, True))),
     "calls": {
         "open": (("jo", "Jo here. Bad news. Saal bought the cars we use, and he wants them back today."),
                  ("jo", "So get a car of your own. The first one is free: F7, then Garage."),
                  ("jo", "And take care of your licence. No points, no jobs.")),
         "car": (("jo", "Now that is a car. Rosa's first one was worse. There was a small tree growing in it."),),
         "jobs": (("grete", "Three more jobs done. The customers ask for you now. Not for Rosa, for you."),),
         "close": (("jo", "I found something behind the shelf in Box 7. A stopwatch. It stopped at a time nobody can explain."),
                   ("jo", "Rule three says: a car is only yours once you have paid for its mistakes."),
                   ("jo", "And there is a name in the notebook. Nele Brandt. She drives for Saal."))}},
    {"id": "others", "name": "The Other Side", "money": 2000, "xp": 25, "title": None,
     "text": "Nele Brandt is fast, she works for Saal, and she knew Rosa. You will not beat her alone.",
     "goals": (_g("crew", "Be in a crew: join one or start one", ("crew", 1, False)),
               _g("meet", "Finish a race or a convoy, or do 3 daily contracts", ("race_finishes", 1, True),
                  ("convoys", 1, True), ("contracts", 3, True)),
               _g("pb", "Beat your own best time on a route", ("pbs", 1, True))),
     "calls": {
         "open": (("nele", "Nele Brandt. So you are Rosa's family. She taught me to drive. Then we stopped talking."),
                  ("nele", "Saal pays me to win. He wants everybody to see that the yard has no drivers left."),
                  ("nele", "Find some people. One driver is easy to beat. A crew is not.")),
         "crew": (("grete", "Engines running, people talking, and somebody made coffee. The yard sounds like it used to."),),
         "pb": (("nele", "I saw your time. Not bad. You brake too early, but so did I once."),),
         "close": (("nele", "I quit today. Saal told me to push you off the road. I don't drive like that."),
                   ("nele", "Rule four is about me, I think: the driver next to you is not your enemy."),
                   ("nele", "Saal is going to make Grete one last offer. Meet me at D\u00f6ttinger H\u00f6he."))}},
    {"id": "page", "name": "The Last Page", "money": 3000, "xp": 30, "title": {"id": "box7_keeper", "name": "Keeper of Box 7"},
     "text": "Saal says the yard is finished. Show him who drives here now, right next to the Ring.",
     "goals": (_g("ring", "Drive to D\u00f6ttinger H\u00f6he", ("place:doettinger", 1, False)),
               _g("jobs", "Do 4 more jobs", ("jobs", 4, True)),
               _g("routes", "Finish 5 routes", ("finishes", 5, True)),
               _g("days", "Finish routes or races on 2 different days", ("drive_days", 2, True)),
               _g("win", "Win a race, or beat your own best time 3 times", ("wins", 1, True), ("pbs", 3, True))),
     "calls": {
         "open": (("grete", "Saal gives me a few days. If the yard has no work and no drivers by then, I have to sell."),
                  ("grete", "So let's show him a full yard. Jobs, fast times, everything."),
                  ("grete", "Rule five is missing. The last page is empty. I think Rosa left that one for you.")),
         "ring": (("nele", "This is where Rosa stopped her watch. Her best lap ever. She never told anybody the time."),),
         "jobs": (("saal", "I counted the cars in your yard today. I did not like the number."),),
         "close": (("saal", "Saal here. I am taking my offer back. A yard this busy is too expensive for me."),
                   ("grete", "Did you hear that? Box 7 is yours, for good. Jo has already painted your name on the door."),
                   ("nele", "And the stopwatch stays with you. Now go and set a time worth stopping it for."),
                   ("grete", "Write the last page yourself. Rosa would want to know how it goes on."))}},
)
_IDS = [ch["id"] for ch in CHAPTERS]
BEATS = {f'{ch["id"]}:{k}': {"kind": "call" if k in ("open", "close") else "msg", "ch": n, "lines": v}
         for n, ch in enumerate(CHAPTERS, 1) for k, v in ch["calls"].items()}


# ------------------------------------------------------------------------------------------------------ rules (engine)
def _int(v, default=0):
    return v if isinstance(v, int) and not isinstance(v, bool) else default


def _block(c):
    b = c.get("story") if isinstance(c, dict) else None
    return b if isinstance(b, dict) else {}


def start_of(c):
    """"YYYY-MM-DD HH:MM:SS" (a bare day = its midnight) while the story is switched on with a good start, else ""."""
    b = _block(c)
    s = b.get("start")
    if b.get("enabled") is not True or not isinstance(s, str):
        return ""
    s = s.strip()
    s = s + " 00:00:00" if re.match(r"^\d{4}-\d{2}-\d{2}$", s) else s
    try:                                # also no 13th month: the engine would never open it and nobody would be told
        datetime.datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    return s if re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", s) else ""


def pay_of(c, n):
    """(money, xp) of chapter n: "pay": {"<chapter id>": {"money": 500, "xp": 10}} overrides, bounded."""
    ch = CHAPTERS[n - 1]
    pays = _block(c).get("pay")
    v = pays.get(ch["id"]) if isinstance(pays, dict) else None
    v = v if isinstance(v, dict) else {}
    return (max(0, min(MAX_PAY, _int(v.get("money"), ch["money"]))), max(0, min(MAX_XP, _int(v.get("xp"), ch["xp"]))))


def titles(c):
    """[(title id, name, chapter number, chapter name)] while the story is on."""
    return [(ch["title"]["id"], ch["title"]["name"], n, ch["name"]) for n, ch in enumerate(CHAPTERS, 1)
            if ch["title"]] if start_of(c) else []


def place_cells(pid, r=PLACE_R):
    """The "cx:cz" map squares whose middle lies within r of a place (evo_rp.cell_id's squares)."""
    x, z = PLACES[pid]
    n = int(r // CELL_M) + 1
    cx, cz = math.floor(x / CELL_M), math.floor(z / CELL_M)
    return frozenset(f"{a}:{b}" for a in range(cx - n, cx + n + 1) for b in range(cz - n, cz + n + 1)
                     if math.hypot((a + .5) * CELL_M - x, (b + .5) * CELL_M - z) <= r)


_CELLS = {p: place_cells(p) for p in PLACES}


def _need(metric):
    return "map" if metric.startswith("place:") else NEEDS.get(metric)


def waits_for(goal, feats):
    """The feature this goal waits for ("" = it can be done now): only when every way to do it needs one that is off."""
    miss = [_need(m) for m, _t, _s in goal["any"] if _need(m) and not feats.get(_need(m))]
    return miss[0] if len(miss) == len(goal["any"]) else ""


class Fold:
    """The story of every driver in one compute(). The engine calls before(ts, people) ahead of each entry, step() for
    each driver an entry touched, and pays what step() returns. stat(p, metric) is the engine's career total; cells(p)
    the driver's map squares. Pure: nothing here reads a clock."""

    def __init__(self, c, stat, cells):
        self.c, self.start, self._stat, self._cells = c, start_of(c), stat, cells
        self.st, self.open = {}, False

    def stat(self, p, m):
        if m.startswith("place:"):
            return 0 if _CELLS[m[6:]].isdisjoint(self._cells(p)) else 1
        return self._stat(p, m)

    def _base(self, p, n, ts):
        if n >= len(CHAPTERS):
            return {}
        out = {m: self.stat(p, m) for g in CHAPTERS[n]["goals"] for m, _t, since in g["any"] if since}
        if "drive_days" in out and ts[:10] in p["days"]:
            out["drive_days"] -= 1      # the day the chapter opens is one of its days
        return out

    def before(self, ts, people):
        """At the first entry at or after start: what everybody had before the story counts for nothing."""
        if not self.open and self.start and ts[:19] >= self.start:
            self.open = True
            for sid, p in people.items():
                self.st[sid] = {"n": 0, "met": set(), "at": [], "base": self._base(p, 0, ts)}

    def _of(self, sid):
        s = self.st.get(sid)
        if s is None:                   # a driver who came after the start: everything counts
            s = self.st[sid] = {"n": 0, "met": set(), "at": [], "base": {}}
        return s

    def progress(self, p, s, goal):
        """(have, need) of the way to do this goal that is furthest."""
        best = (0, 1)
        for i, (m, need, since) in enumerate(goal["any"]):
            # + 1e-6: km are sums of tenths, 15 km must not read as 14.999999
            have = max(0, min(need, int(self.stat(p, m) - (s["base"].get(m, 0) if since else 0) + 1e-6)))
            if not i or have * best[1] > best[0] * need:
                best = (have, need)
        return best

    def step(self, sid, p, ts):
        """-> [{"n", "id", "name", "money", "xp", "title"}] of the chapters this entry finished."""
        if not self.open:
            return []
        out, s = [], self._of(sid)
        while s["n"] < len(CHAPTERS):
            ch = CHAPTERS[s["n"]]
            for g in ch["goals"]:
                if g["id"] not in s["met"]:
                    have, need = self.progress(p, s, g)
                    if have >= need:
                        s["met"].add(g["id"])
            if len(s["met"]) < len(ch["goals"]):
                break
            s["n"] += 1
            s["at"].append(ts[:19])
            s["met"], s["base"] = set(), self._base(p, s["n"], ts)
            money, xp = pay_of(self.c, s["n"])
            out.append({"n": s["n"], "id": ch["id"], "name": ch["name"], "money": money, "xp": xp,
                        "title": ch["title"]["id"] if ch["title"] else ""})
        return out

    def private(self, sid, p):
        """me.story: {"done": chapters finished, "at": [...], "goals": [[have, need, done]] of the current chapter,
        "beats": the ids of the calls and messages so far, oldest first}. None before the start."""
        if not self.open:
            return None
        s = self._of(sid)
        beats = []
        for n, ch in enumerate(CHAPTERS[:s["n"] + 1]):
            done = n < s["n"]
            beats += [f'{ch["id"]}:{k}' for k in ch["calls"]
                      if k == "open" or done or (k != "close" and k in s["met"])]
        goals = []
        for g in CHAPTERS[s["n"]]["goals"] if s["n"] < len(CHAPTERS) else ():
            have, need = self.progress(p, s, g)
            ok = g["id"] in s["met"]
            goals.append([need if ok else have, need, 1 if ok else 0])
        return {"done": s["n"], "at": list(s["at"]), "goals": goals, "beats": beats}


def catalog(c, feats):
    """shop.story: every text once for all drivers (names, goals, pay, calls). feats: which features are on today."""
    if not start_of(c):
        return None
    out = []
    for n, ch in enumerate(CHAPTERS, 1):
        money, xp = pay_of(c, n)
        goals = [g["text"] + (WAITS[w] if (w := waits_for(g, feats)) else "") for g in ch["goals"]]
        out.append({"id": ch["id"], "n": n, "name": ch["name"], "text": ch["text"], "money": money, "xp": xp,
                    "title": ch["title"]["name"] if ch["title"] else "", "goals": goals})
    return {"name": NAME, "chapters": out, "cast": {k: {"name": v[0], "role": v[1]} for k, v in CAST.items()},
            "beats": {k: {"kind": b["kind"], "ch": b["ch"], "lines": [list(x) for x in b["lines"]]} for k, b in BEATS.items()}}


def warnings(c, feats):
    """--check-config lines."""
    b = _block(c)
    if b.get("enabled") is not True:
        return []
    if not start_of(c):
        return ["check: story is on but has no good start (\"YYYY-MM-DD HH:MM:SS\"): it stays off"]
    out = []
    for n, ch in enumerate(CHAPTERS, 1):
        w = sorted({waits_for(g, feats) for g in ch["goals"]} - {""})
        if w:
            out.append(f"check: story Box 7 chapter {n} ({ch['name']}) waits for {' and '.join(w)}: that feature is off, "
                       f"so every driver stops at this chapter until it is on")
            break
    return out


# ---------------------------------------------------------------------------------------------------- the app: Spanish
ES = {
    "Box 7": "Box 7", "Rosa's Round": "La ronda de Rosa", "Four Wheels": "Cuatro ruedas",
    "The Other Side": "El otro bando", "The Last Page": "La última página",
    "Rosa's Driver": "Al volante por Rosa", "Keeper of Box 7": "Las llaves del Box 7",
    "runs the yard in Adenau": "lleva el taller de Adenau", "mechanic at the yard": "mecánico del taller",
    "drives for Saal": "corre para Saal", "wants to buy the yard": "quiere comprar el taller",
    # chapter texts
    "Your aunt Rosa left you a key with a number on it. Nothing else. It fits a garage in Adenau.":
        "Tu tía Rosa te dejó una llave con un número. Nada más. Abre un garaje en Adenau.",
    "Every day Rosa drove the same round. Her customers still call the yard. Now they get you.":
        "Rosa hacía la misma ronda cada día. Sus clientes siguen llamando al taller. Ahora vas tú.",
    "Saal bought the cars of the yard and wants them back. You need a car with your own name on it.":
        "Saal ha comprado los coches del taller y los quiere de vuelta. Necesitas un coche a tu nombre.",
    "Nele Brandt is fast, she works for Saal, and she knew Rosa. You will not beat her alone.":
        "Nele Brandt es rápida, trabaja para Saal y conocía a Rosa. Sin ayuda no le ganarás.",
    "Saal says the yard is finished. Show him who drives here now, right next to the Ring.":
        "Saal dice que el taller está acabado. Enséñale quién conduce aquí ahora, justo al lado del Ring.",
    # goals
    "Drive through Adenau": "Pasa por Adenau", "Drive through Breidscheid": "Pasa por Breidscheid",
    "Finish a route or a job": "Termina una ruta o un trabajo", "Do 2 deliveries": "Haz 2 repartos",
    "Drive 1 taxi ride": "Haz 1 viaje de taxi", "Drive 15 km with jobs": "Haz 15 km con trabajos",
    "Drive through Honerath": "Pasa por Honerath",
    "Get a car of your own (F7 > Garage)": "Consigue un coche propio (F7 > Garaje)",
    "Have 10 or more licence points": "Ten 10 puntos del carné o más", "Do 3 more jobs": "Haz 3 trabajos más",
    "Finish 2 routes": "Termina 2 rutas", "Be in a crew: join one or start one": "Entra en una banda o crea una",
    "Finish a race or a convoy, or do 3 daily contracts": "Termina una carrera o un convoy, o haz 3 contratos diarios",
    "Beat your own best time on a route": "Mejora tu mejor tiempo en una ruta",
    "Drive to Döttinger Höhe": "Ve a Döttinger Höhe", "Do 4 more jobs": "Haz 4 trabajos más",
    "Finish 5 routes": "Termina 5 rutas",
    "Finish routes or races on 2 different days": "Termina rutas o carreras en 2 días distintos",
    "Win a race, or beat your own best time 3 times": "Gana una carrera o mejora 3 veces tu mejor tiempo",
    # chapter 1
    "This is Grete Hollmann, from the yard in Adenau. You have Rosa's key, right? The one for Box 7.":
        "Soy Grete Hollmann, del taller de Adenau. Tienes la llave de Rosa, ¿verdad? La del Box 7.",
    "Don't expect too much. Rosa was my best driver for thirty years, but the box is empty.":
        "No esperes gran cosa. Nadie condujo para mí como Rosa en treinta años, pero el box está vacío.",
    "Come through Adenau first. Then drive a bit and get to know the roads.":
        "Primero pasa por Adenau. Luego conduce un poco y aprende las carreteras.",
    "I saw you drive past. The key works, but the door sticks. Kick it, low on the left.":
        "Te he visto pasar. La llave funciona, pero la puerta se atasca. Dale una patada, abajo a la izquierda.",
    "Jo here, I fix Grete's cars. Was that you in Breidscheid? You corner like Rosa. She scared me too.":
        "Soy Jo, arreglo los coches de Grete. ¿Eras tú en Breidscheid? Tomas las curvas como Rosa. También me daba miedo.",
    "Look on the shelf in Box 7. Rosa's notebook is there. She wrote down five rules.":
        "Mira en el estante del Box 7. Ahí está el cuaderno de Rosa. Apuntó cinco reglas.",
    "Rule one: know the road before you trust it. You have just done that one.":
        "Regla uno: conoce la carretera antes de fiarte de ella. Esa ya la has cumplido.",
    "Four to go. And I could use a driver.": "Quedan cuatro. Y me vendría bien alguien al volante.",
    # chapter 2
    "My phone does not stop ringing. The bakery, the pharmacy, all of Rosa's old customers.":
        "Mi teléfono no para de sonar. La panadería, la farmacia, todos los clientes de Rosa.",
    "Do two deliveries and a taxi ride for me. You find them in F7, under Jobs.":
        "Hazme dos repartos y un viaje de taxi. Los tienes en F7, en Trabajos.",
    "And watch out for a man called Saal. He is buying every garage in the valley.":
        "Y cuidado con un tal Saal. Está comprando todos los garajes del valle.",
    "Your passenger called. She says you talk less than Rosa did. I think she liked it.":
        "Ha llamado tu pasajera. Dice que hablas menos que Rosa. Creo que le gustó.",
    "Viktor Saal here. I see Rosa's round is running again. Enjoy it. That yard will be mine soon.":
        "Soy Viktor Saal. Veo que la ronda de Rosa vuelve a funcionar. Disfrútala. Ese taller pronto será mío.",
    "Everything delivered and nobody complained. That never happened to Rosa.":
        "Todo entregado y nadie se ha quejado. A Rosa eso nunca le pasó.",
    "Rule two in the notebook: people remember who shows up.":
        "Regla dos del cuaderno: la gente recuerda a quien aparece.",
    "Saal was here. He wants to buy the yard. I told him I would think about it.":
        "Ha venido Saal. Quiere comprar el taller. Le he dicho que me lo pensaré.",
    # chapter 3
    "Jo here. Bad news. Saal bought the cars we use, and he wants them back today.":
        "Soy Jo. Malas noticias. Saal ha comprado los coches que usamos y los quiere de vuelta hoy.",
    "So get a car of your own. The first one is free: F7, then Garage.":
        "Así que consigue un coche propio. El primero es gratis: F7 y luego Garaje.",
    "And take care of your licence. No points, no jobs.": "Y cuida tu carné. Sin puntos no hay trabajos.",
    "Now that is a car. Rosa's first one was worse. There was a small tree growing in it.":
        "Eso sí es un coche. El primero de Rosa era peor. Le crecía un arbolito dentro.",
    "Three more jobs done. The customers ask for you now. Not for Rosa, for you.":
        "Tres trabajos más hechos. Los clientes ya preguntan por ti. No por Rosa, por ti.",
    "I found something behind the shelf in Box 7. A stopwatch. It stopped at a time nobody can explain.":
        "He encontrado algo detrás del estante del Box 7. Un cronómetro. Marca un tiempo que nadie sabe explicar.",
    "Rule three says: a car is only yours once you have paid for its mistakes.":
        "La regla tres dice: un coche solo es tuyo cuando has pagado por sus errores.",
    "And there is a name in the notebook. Nele Brandt. She drives for Saal.":
        "Y hay un nombre en el cuaderno. Nele Brandt. Corre para Saal.",
    # chapter 4
    "Nele Brandt. So you are Rosa's family. She taught me to drive. Then we stopped talking.":
        "Nele Brandt. Así que eres familia de Rosa. Ella me enseñó a conducir. Luego dejamos de hablarnos.",
    "Saal pays me to win. He wants everybody to see that the yard has no drivers left.":
        "Saal me paga por ganar. Quiere que todos vean que al taller no le quedan pilotos.",
    "Find some people. One driver is easy to beat. A crew is not.":
        "Busca gente. Ganar a un piloto es fácil. Ganar a una banda, no.",
    "Engines running, people talking, and somebody made coffee. The yard sounds like it used to.":
        "Motores en marcha, gente hablando y alguien ha hecho café. El taller suena como antes.",
    "I saw your time. Not bad. You brake too early, but so did I once.":
        "He visto tu tiempo. No está mal. Frenas demasiado pronto, pero yo también lo hacía.",
    "I quit today. Saal told me to push you off the road. I don't drive like that.":
        "Hoy lo he dejado. Saal me pidió que te echara de la carretera. Yo no conduzco así.",
    "Rule four is about me, I think: the driver next to you is not your enemy.":
        "La regla cuatro habla de mí, creo: quien conduce a tu lado no es tu enemigo.",
    "Saal is going to make Grete one last offer. Meet me at Döttinger Höhe.":
        "Saal va a hacerle a Grete una última oferta. Nos vemos en Döttinger Höhe.",
    # chapter 5
    "Saal gives me a few days. If the yard has no work and no drivers by then, I have to sell.":
        "Saal me da unos días. Si para entonces el taller no tiene trabajo ni pilotos, tendré que vender.",
    "So let's show him a full yard. Jobs, fast times, everything.":
        "Pues vamos a enseñarle un taller lleno. Trabajos, buenos tiempos, de todo.",
    "Rule five is missing. The last page is empty. I think Rosa left that one for you.":
        "Falta la regla cinco. La última página está vacía. Creo que Rosa te la dejó a ti.",
    "This is where Rosa stopped her watch. Her best lap ever. She never told anybody the time.":
        "Aquí paró Rosa su cronómetro. Su mejor vuelta. Nunca le dijo el tiempo a nadie.",
    "I counted the cars in your yard today. I did not like the number.":
        "Hoy he contado los coches de vuestro taller. No me ha gustado el número.",
    "Saal here. I am taking my offer back. A yard this busy is too expensive for me.":
        "Soy Saal. Retiro mi oferta. Un taller con tanto trabajo es demasiado caro para mí.",
    "Did you hear that? Box 7 is yours, for good. Jo has already painted your name on the door.":
        "¿Has oído eso? El Box 7 es tuyo para siempre. Jo ya ha pintado tu nombre en la puerta.",
    "And the stopwatch stays with you. Now go and set a time worth stopping it for.":
        "Y el cronómetro se queda contigo. Ahora ve y marca un tiempo que merezca pararlo.",
    "Write the last page yourself. Rosa would want to know how it goes on.":
        "Escribe tú la última página. Rosa querría saber cómo sigue.",
}
for _ch in CHAPTERS:                                # a goal that waits for a feature is one text of its own
    for _go in _ch["goals"]:
        _w = waits_for(_go, {})
        if _w:
            ES[_go["text"] + WAITS[_w]] = ES[_go["text"]] + {
                "jobs": " (espera a los trabajos)", "licence": " (espera a los puntos)", "map": " (espera al mapa)",
                "contracts": " (espera a los contratos)", "crews": " (espera a las bandas)"}[_w]
PAGE_ES = {                                         # the F7 page and evo-me.html
    "Now": "Ahora", "Done": "Hecho", "Locked": "Bloqueado", "Calls and messages": "Llamadas y mensajes",
    "Chapter reward": "Premio del capítulo", "Older chapters": "Capítulos antiguos", "Back to the story": "Volver a la historia",
    "Calls on": "Llamadas: sí", "Calls off": "Llamadas: no", "Hear it again": "Oír otra vez",
    "Finish the chapter before it first.": "Termina primero el capítulo anterior.",
    "Goals tick off by themselves. You can drive whatever you like.":
        "Los objetivos se marcan solos. Conduce lo que quieras.",
    "That was the story of Box 7. Keep driving.": "Esta fue la historia del Box 7. Sigue conduciendo.",
    "Nothing here yet.": "Aún no hay nada.", "Story: Box 7": "Historia: Box 7", "title": "título",
}
APP_ES = {
    "Chapter {0} of {1} · {2}": "Capítulo {0} de {1} · {2}", "Story done: {0} chapters": "Historia completa: {0} capítulos",
    "Phone: {0} is calling. F7 > Story": "Teléfono: llama {0}. F7 > Historia",
    "Message from {0}: F7 > Story": "Mensaje de {0}: F7 > Historia",
}
for _n, _ch in enumerate(CHAPTERS, 1):              # the pay history lines
    PAGE_ES[f'Box 7, chapter {_n} done: {_ch["name"]}'] = f'Box 7, capítulo {_n} hecho: {ES[_ch["name"]]}'
WEB_ES = {
    "Chapters": "Capítulos", "Driver chapters": "Capítulos de piloto", "chapter": "capítulo", "of": "de",
    "all chapters done": "todos los capítulos hechos",
    "Optional: goals tick off by themselves while you drive, each chapter pays once. Jobs and places need the app.":
        "Opcional: los objetivos se marcan solos mientras conduces y cada capítulo paga una vez. Los trabajos y los "
        "lugares necesitan la app.",
    "Paid when the last goal is done": "Se paga al cumplir el último objetivo",
    "Chapters you finished": "Capítulos terminados"}
ALL_ES = dict(ES, **PAGE_ES, **APP_ES)


def _i18n():
    try:
        import evo_i18n
        return evo_i18n
    except Exception:
        return None


def register():
    """This module's Spanish into the app's table (evo_i18n.add; the menu, the toast and the voice then find it)."""
    fn = getattr(_i18n(), "add", None)
    if callable(fn):
        fn(ALL_ES)


def _hold(en, es):
    """The drawing code translates every text again: tell it these are known, so Spanish stays as it is
    (its patterns made "coches: Ten 10 puntos del" of a goal). Only once its own table is in; never over its words."""
    t = getattr(_i18n(), "_EXACT", None)
    if isinstance(t, dict) and t and en not in t:
        t[en] = es
        cache = getattr(_i18n(), "_CACHE", None)
        if isinstance(cache, dict):
            cache.pop(en, None)


def tr(text, *args):
    """Spanish while the app is in Spanish, also when evo_i18n has no add() yet. args fill {0}, {1}."""
    es = getattr(_i18n(), "LANG", "en") == "es"
    s = ALL_ES.get(text, text) if es else text
    for i, a in enumerate(args):
        s = s.replace("{%d}" % i, str(a))
    if es:
        if not args:
            _hold(text, s)              # the voice gets the English line and finds the Spanish itself
        _hold(s, s)
        _hold(s.upper(), s.upper())
    return s


def _wrap(p, x, y, s, fam, px, fill, w, lines=2, **kw):
    """Paint.wrap for a text of tr(): its lines are drawn as they are (translating pauses for this one text)."""
    i = _i18n()
    lang = getattr(i, "LANG", "en")
    if lang != "es":
        return p.wrap(x, y, s, fam, px, fill, w, lines, **kw)
    i.LANG = "en"
    try:
        return p.wrap(x, y, s, fam, px, fill, w, lines, **kw)
    finally:
        i.LANG = lang


# ------------------------------------------------------------------------------------------- the app: data, calls, page
def _txt(v, n):
    return " ".join(v.split())[:n] if isinstance(v, str) else ""


def _num(v, hi=10 ** 6):
    return max(0, min(hi, v)) if isinstance(v, int) and not isinstance(v, bool) else 0


def view(cat, me):
    """Pure: shop.story + me.story of /api/evo-app/me -> what the page and the calls read, bounded; None = no story."""
    if not isinstance(cat, dict) or not isinstance(me, dict) or not isinstance(cat.get("chapters"), list):
        return None
    rows = [x for x in cat["chapters"] if isinstance(x, dict)][:5]
    if not rows:
        return None
    done, beats = min(_num(me.get("done")), len(rows)), []
    cast = cat.get("cast") if isinstance(cat.get("cast"), dict) else {}
    texts = cat.get("beats") if isinstance(cat.get("beats"), dict) else {}
    for bid in me.get("beats") if isinstance(me.get("beats"), list) else []:
        b = texts.get(bid) if isinstance(bid, str) else None
        if not isinstance(b, dict) or len(beats) >= 40:
            continue
        lines = []
        for x in (b.get("lines") if isinstance(b.get("lines"), list) else [])[:6]:
            if isinstance(x, list) and len(x) == 2:
                who = cast.get(x[0]) if isinstance(x[0], str) else None
                text = _txt(x[1], 200)
                if text:
                    lines.append((_txt(who.get("name"), 24) if isinstance(who, dict) else "", text))
        if lines:
            beats.append({"id": bid[:40], "kind": "call" if b.get("kind") == "call" else "msg", "ch": _num(b.get("ch"), 5),
                          "lines": lines})
    prog = me.get("goals") if isinstance(me.get("goals"), list) else []
    items = []
    for i, x in enumerate(rows):
        state = "done" if i < done else "current" if i == done else "locked"
        goals = []
        for k, g in enumerate((x.get("goals") if isinstance(x.get("goals"), list) else [])[:5]):
            v = prog[k] if state == "current" and k < len(prog) and isinstance(prog[k], list) and len(prog[k]) == 3 else (0, 1, 0)
            goals.append({"text": _txt(g, 90), "have": _num(v[0]), "need": max(1, _num(v[1])),
                          "done": state == "done" or v[2] == 1})
        items.append({"n": i + 1, "state": state, "name": _txt(x.get("name"), 40), "text": _txt(x.get("text"), 240),
                      "money": _num(x.get("money")), "xp": _num(x.get("xp")), "title": _txt(x.get("title"), 40),
                      "goals": [] if state == "locked" else goals})
    return {"items": items, "done": done, "total": len(rows), "beats": beats}


def line(st):
    """The one-line state for the menu tiles."""
    if st["done"] >= st["total"]:
        return tr("Story done: {0} chapters", st["total"])
    return tr("Chapter {0} of {1} · {2}", st["done"] + 1, st["total"], tr(st["items"][st["done"]]["name"]))


class Calls:
    """New calls and messages while driving: one short toast each, and the lines one by one through the Windows voice
    when it is on. Waits while a job is running. What was heard is kept per driver in the app's own folder; the first
    time on a PC only the newest call plays (the rest is on the page)."""
    FREE_S = 125.0                  # quiet time between two calls; the app shows one toast every 2 minutes, so a toast
    #                                 comes with its call and not minutes later

    def __init__(self, path=None):
        self.path, self.on, self.heard = path, True, {}
        try:
            with open(path, encoding="utf-8") as f:
                j = json.load(f)
            self.on = j.get("on") is not False
            self.heard = {str(k)[:40]: [str(x)[:40] for x in v][:60] for k, v in list(j["heard"].items())[:20]}
        except Exception:
            pass
        self.lines, self.next_at, self.free_at, self.asked = [], 0.0, 0.0, False
        register()

    def save(self):
        if not self.path:
            return True
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"on": self.on, "heard": self.heard}, f)
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    def set_on(self, on):
        self.on = bool(on)
        if not self.on:
            self.lines = []
        return self.save()

    def play(self, beat, now):
        """Say this beat now (Hear it again)."""
        self.lines, self.next_at, self.asked = [t for _who, t in beat["lines"]], now, True

    def tick(self, now, driver, st, toast, voice=None, busy=False):
        """toast(kind, text, key) = the app's one queue; voice = evo_rp_app's Voice or None; busy: a job is running."""
        if busy and not self.asked:             # a job began during the call: its directions need the voice
            self.lines = []
        if self.lines and now >= self.next_at:
            text = self.lines.pop(0)
            if voice is not None and getattr(voice, "enabled", False):
                n = max(len(text), len(tr(text)))
                voice.say(text, now=now)        # English: the voice says the Spanish half when Windows has a Spanish voice
                self.next_at = now + 1.2 + n / 13.0
            else:
                self.lines = []
            self.free_at = max(self.next_at, now) + self.FREE_S
        if self.lines or not st or not driver:
            return
        ids = [b["id"] for b in st["beats"]]
        heard = self.heard.get(driver)
        if heard is None:
            heard = self.heard[driver] = ids[:-1]
        new = [b for b in st["beats"] if b["id"] not in heard]
        if not new or (self.on and (busy or now < self.free_at)):
            return
        if not self.on:                         # off: nothing plays, now or when it is switched on again
            heard.extend(b["id"] for b in new)
            self.save()
            return
        b = new[0]
        heard.append(b["id"])
        self.save()
        toast("progress", tr("Phone: {0} is calling. F7 > Story" if b["kind"] == "call" else "Message from {0}: F7 > Story",
                             b["lines"][0][0]), "story:" + re.sub(r"[^A-Za-z0-9:_]", "", b["id"]))
        self.free_at = now + self.FREE_S
        self.play(b, now)
        self.asked = False


def draw(ui, d, calls=None, now=0.0, voice=None):
    """The story page (F7 > Story > Chapters) with evo_drift.MenuUI's own helpers, inside 248..1256 x 78..698."""
    P, p, nav = ui.pal, ui.paint, ui.mode.nav
    st = d["story"]
    x, y, w = ui.CX, ui.CY, ui.CW
    items = st["items"]
    here = min(st["done"], len(items) - 1)
    sel = nav.sel.get("story_ch")
    cur = items[sel] if isinstance(sel, int) and 0 <= sel < len(items) else items[here]

    def pick(i):
        nav.sel["story_ch"] = max(0, min(len(items) - 1, i))
        ui.render()

    def flip(key, value):
        nav.sel[key] = value
        ui.render()
    ui._side = lambda delta, i=cur["n"] - 1: pick(i + delta)
    cx = x
    for c in items:
        label = str(c["n"]) if c["state"] == "locked" else f"{c['n']} · {tr(c['name'])}"
        cx += p.chip(cx, y, label, c is cur, lambda i=c["n"] - 1: pick(i)) + 8
    y, h, lw = y + 42, 578, 492
    ui.card(x, y, lw, h, accent=cur["state"] == "current")
    state = {"done": "Done", "current": "Now", "locked": "Locked"}[cur["state"]]
    p.pill(x + lw - 18, y + 16, tr(state), {"done": "ok", "current": "accent", "locked": "grey"}[cur["state"]], anchor="e")
    if cur["state"] == "locked":
        p.text(x + 20, y + 14, str(cur["n"]), ui.COND, 30, P["muted"])
        _wrap(p, x + 20, y + 62, tr("Finish the chapter before it first."), ui.TEXT, 14, P["muted"], lw - 40, 2)
    else:
        p.text(x + 20, y + 14, tr(cur["name"]).upper(), ui.COND, 30, P["fg"], maxw=lw - 150)
        gy = y + 72 + _wrap(p, x + 20, y + 60, tr(cur["text"]), ui.TEXT, 14, P["muted"], lw - 40, 3)
        for g in cur["goals"]:
            ok = g["done"]
            p.rect(x + 20, gy, 22, 22, P["money"] if ok else P["raised"], outline="" if ok else P["line2"], r=5)
            if ok:
                p.icon(x + 31, gy + 11, "check", 11, P["k"])
            count = g["need"] > 1 and not ok
            used = _wrap(p, x + 54, gy + 2, tr(g["text"]), ui.TEXT, 14, P["muted"] if ok else P["fg"],
                          lw - (150 if count else 74), 2)
            if count:
                p.text(x + lw - 20, gy + 2, f"{g['have']} / {g['need']}", ui.TEXT, 13, P["muted"], anchor="ne")
                p.bar(x + 54, gy + 6 + used, lw - 150, 5, g["have"] / g["need"])
            gy += max(22, used) + (22 if count else 12)
        p.text(x + 20, y + h - 130, tr("Chapter reward").upper(), ui.HEAD, 11, P["muted"])
        pay = f"€{cur['money']:,} · {cur['xp']} XP"
        p.text(x + 20, y + h - 112, pay, ui.COND, 26, P["money"], maxw=200)
        if cur["title"]:
            p.text(x + 230, y + h - 104, f"+ {tr('title')}: {tr(cur['title'])}", ui.TEXT, 13, P["muted"], maxw=lw - 250)
        note = "That was the story of Box 7. Keep driving." if st["done"] >= st["total"] \
            else "Goals tick off by themselves. You can drive whatever you like."
        _wrap(p, x + 20, y + h - 76, tr(note), ui.TEXT, 12.5, P["muted"], lw - 40, 1)
    if calls is not None:
        p.button(x + 20, y + h - 46, 190, 32, tr("Calls on" if calls.on else "Calls off"),
                 lambda: (calls.set_on(not calls.on), ui.render()), "ghost", 11.5)
    if d["on"].get("chapters"):
        p.button(x + lw - 210, y + h - 46, 190, 32, tr("Older chapters"), lambda: flip("old_chapters", True), "ghost", 11.5)
    rx, rw = x + lw + 12, w - lw - 12
    ui.card(rx, y, rw, h)
    p.text(rx + 20, y + 14, tr("Calls and messages").upper(), ui.COND, 20, P["fg"], maxw=rw - 190)
    beats = [b for b in st["beats"] if b["ch"] == cur["n"]]
    by = y + 48
    if not beats:
        p.text(rx + 20, by, tr("Nothing here yet."), ui.TEXT, 14, P["muted"], maxw=rw - 40)
    for b in beats:
        who = None
        for name, text in b["lines"]:
            if name != who:
                p.text(rx + 20, by, name.upper(), ui.HEAD, 11, P["accent"] if b["kind"] == "call" else P["money"], maxw=rw - 40)
                by, who = by + 16, name
            by += _wrap(p, rx + 20, by, tr(text), ui.TEXT, 13, P["fg"], rw - 40, 3, lh=1.25) + 3
        by += 7
    if beats and calls is not None and voice is not None and getattr(voice, "enabled", False):
        p.button(rx + rw - 164, y + 12, 146, 28, tr("Hear it again"), lambda b=beats[-1]: calls.play(b, now), "ghost", 11)


def draw_back(ui):
    """The way back from the older chapters page (its free corner)."""
    ui.paint.button(ui.CX + ui.CW - 180, ui.CY + 486, 164, 28, tr("Back to the story"),
                    lambda: (ui.mode.nav.sel.pop("old_chapters", None), ui.render()), "ghost", 11)
