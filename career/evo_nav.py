"""evo_nav.py - navigation of the roleplay app (22/12/2026): the big map on F7 > Drive > GPS and the brains behind it.

  Nav      no Tk: the search (villages, streets, road numbers, fuel, garage, food, hotel, parking, own points; accents
           ignored, driven roads only), "Go here", a route to a player who shows on the map (it moves along), own
           points and places nobody can reach (rp_nav.json in the app's own folder), the nearest place BY ROAD, two
           quick turns in one line, a faster "recalculating", "turn around", and the brake warning before a camera.
  NavPage  the page: the big map (drag, wheel, click a spot) and the panel next to it, drawn with the menu's helpers.

evo_rp_app.RPCore owns one Nav (core.nav) and calls it at the lines marked "-- nav --". Players: only the ones in the
website's "live" list, so only who shows himself on the map. Everything here is app side: no money, nothing is sent.
Stdlib only. Map data (c) OpenStreetMap contributors, ODbL.
"""
import json
import math
import os
import re

import evo_nav_data
import evo_traps
import evo_rp as R
import evo_world as W

SAVE_FILE = "rp_nav.json"
MAX_POINTS, MAX_HIDDEN = 40, 300
MAX_LANDED, LANDED_M = 60, 75.0     # places where the game's teleport put the car; this close = the same place
TELE_FAR_M, TELE_GAIN = 1500.0, 0.6  # the teleport tip: only this far from the target, and when it saves this much
HIDE_M = 40.0                       # a hidden place takes everything this close to it with it (the same spot)
NEAR_TRIES = 25                     # nearest by road: at most this many routes (each a few ms, on a thread)
QUICK_M, QUICK_RB_M = 120.0, 170.0  # the next turn this close after a turn / after entering a roundabout: said together
SAME_M = 25.0                       # two turns the same way onto the same road this close are one turn
OFF_M, OFF_S = 25.0, 1.0            # recalculating at once: this far off the route on a road, this long
BACK_S, BACK_M = 3.0, 40.0          # driving back along the route this long and this far: recalculating too
REDO_S, REDO_BACK_S = 2.0, 12.0     # never faster than this
FOLLOW_M, FOLLOW_S = 50.0, 3.0      # a player moved this far from the route's end: a new route, at most this often
MEET_M = 40.0                       # this close to the player = there
LOST_S = 30.0                       # not in the list this long: the last spot stays the target, said once
BRAKE_REACT_S, BRAKE_MS2 = 1.5, 3.5  # the brake warning: reaction time, then calm braking
BRAKE_EXTRA_M, BRAKE_MAX_M = 30.0, 900.0
BRAKE_QUIET_S = 2.5                 # no turn is spoken over the brake warning

# the search groups: (id, words on the chip, kinds, search words English / Dutch / German / Spanish)
CATS = (("fuel", "Fuel", ("fuel",), "fuel station petrol gas tank tanken tankstelle benzine benzin pomp tankstation "
                                    "gasolina gasolinera"),
        ("garage", "Garage", ("garage",), "garage mechanic repair workshop werkstatt monteur reparatie taller"),
        ("parking", "Parking", ("parking",), "parking car park parkplatz parken parkeren parkeerplaats aparcamiento"),
        ("food", "Food", ("restaurant", "snack bar", "cafe", "bakery", "pub"),
         "food eat essen eten restaurant comida comer"),
        ("hotel", "Hotel", ("hotel", "guest house"), "hotel sleep guest house pension schlafen slapen dormir"))
CAT_KINDS = {c[0]: frozenset(c[2]) for c in CATS}
KIND_WORDS = {k: c[3] for c in CATS for k in c[2]}
BY_ROAD = ("fuel", "garage", "parking")
KIND_COL = {"fuel": "money", "garage": "warn", "parking": "eu2", "food": "gold", "hotel": "silver"}
KIND_LETTER = {"fuel": "F", "garage": "G", "parking": "P", "food": "R", "hotel": "H"}

ES = {"Can't get there": "No puedo llegar", "Go here": "Ir aqu\u00ed", "My points": "Mis puntos", "Hidden": "Ocultos",
      "Food": "Comida", "Save point": "Guardar punto", "Delete": "Borrar", "Show again": "Mostrar",
      "Stop route": "Quitar ruta", "Nearest by road": "El m\u00e1s cercano por carretera", "Me": "Yo",
      "Full screen": "Pantalla completa", "Smaller": "M\u00e1s peque\u00f1o", "Game places": "Sitios del juego",
      "start place": "punto de salida", "time attack": "contrarreloj", "I'm here now": "Estoy aqu\u00ed",
      "Around here. Set the spot when you stand on it.": "Por aqu\u00ed. M\u00e1rcalo cuando est\u00e9s en el sitio.",
      "Teleport in the game to {0}, then drive {1}": "Teletransp\u00f3rtate en el juego a {0} y conduce {1}",
      "Teleport point": "Punto de teletransporte", "you landed here": "llegaste aqu\u00ed",
      "Teleport: start it on the game's own map.": "Teletransporte: in\u00edcialo en el mapa del juego.",
      "Stand still on the spot first.": "Primero para en el sitio.",
      "Fast": "R\u00e1pida", "Short": "Corta", "Small roads": "Carreteras peque\u00f1as",
      "road": "carretera", "street": "calle", "my point": "mi punto",
      "player": "jugador", "spot": "punto", "Spot on the map": "Punto en el mapa",
      "Fuel and villages near you": "Gasolineras y pueblos cerca",
      "Players on the map": "Jugadores en el mapa", "Places you can't reach": "Sitios sin acceso",
      "Nobody shows on the map now": "Ahora no hay nadie en el mapa",
      "Players show here when they share their position.": "Aqu\u00ed salen los que comparten su posici\u00f3n.",
      "No points yet": "A\u00fan no hay puntos",
      "Click the map, type a name and save it.": "Haz clic en el mapa, ponle nombre y gu\u00e1rdalo.",
      "Nothing hidden": "Nada oculto",
      "\"Can't get there\" puts a place here. You never get it again.":
          "\u00abNo puedo llegar\u00bb pone el sitio aqu\u00ed. No te lo ofrecemos m\u00e1s.",
      "Click the map or pick a place.": "Haz clic en el mapa o elige un sitio.",
      "Your job comes first: this route waits.": "Primero tu trabajo: esta ruta espera.",
      "Nobody drove here yet. The road may not exist.": "Nadie ha pasado a\u00fan. Quiz\u00e1 no hay carretera.",
      "Nobody drove there in the game yet": "Nadie ha llegado a\u00fan en el juego",
      "Start driving first: the route starts at your car.": "Entra primero en pista: la ruta sale de tu coche.",
      "No place left that you can reach.": "No queda ning\u00fan sitio al que puedas llegar.",
      "That player no longer shows on the map.": "Ese jugador ya no sale en el mapa.",
      "You have too many points. Delete one first.": "Tienes demasiados puntos. Borra uno primero.",
      "Could not save your points on this PC.": "No se pudieron guardar tus puntos en este PC.",
      "Turn around when it is safe": "Da la vuelta cuando sea seguro",
      "Turn around when it is safe.": "Da la vuelta cuando sea seguro.",
      "Drag to move, wheel to zoom": "Arrastra o usa la rueda",
      "Type a village, street, B 257, fuel, hotel or parking.":
          "Escribe un pueblo, calle, B 257, gasolina, hotel o parking.",
      "Parking in {0}": "Parking en {0}", "Nearest {0}: {1}": "{0} m\u00e1s cercano: {1}",
      "No road to {0}": "No hay carretera a {0}", "No road to {0}.": "No hay carretera a {0}.",
      "{0} is hidden. Undo: GPS > Hidden > Show again": "{0} oculto. Deshacer: GPS > Ocultos > Mostrar",
      "{0} no longer shows: driving to the last spot": "{0} ya no sale: vamos al \u00faltimo punto",
      "You reached {0}": "Has llegado a {0}", "You reached {0}.": "Has llegado a {0}.",
      "Point saved: {0}": "Punto guardado: {0}", "Point {0}": "Punto {0}", "BRAKE {0}": "FRENA {0}",
      "Brake! Camera, limit {0}.": "\u00a1Frena! Radar, l\u00edmite {0}.",
      "{0}, then {1}": "{0}, luego {1}", "Now {0}.": "Ahora {0}.", "Now {0}, then {1}.": "Ahora {0}, luego {1}.",
      "In {0}, {1}.": "En {0}, {1}.", "In {0}, {1}, then {2}.": "En {0}, {1}, luego {2}."}
try:
    import evo_i18n
    if callable(getattr(evo_i18n, "add", None)):
        evo_i18n.add(ES)
    _tr = evo_i18n.tr
except Exception:                    # pragma: no cover
    def _tr(s):
        return s


def _app():
    import evo_rp_app                # it imports this module: only when it is needed
    return evo_rp_app


def _num(v, d=0.0):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else d


def _txt(v, n=40):
    return " ".join("".join(c if c.isprintable() else " " for c in str(v or "")).split())[:n]


def _low(s):
    """"Turn left" -> "turn left" (inside a sentence)."""
    return s[:1].lower() + s[1:]


def cat_of(item):
    if item.get("type") == "fuel":
        return "fuel"
    k = item.get("kind")
    return next((c for c, kinds in CAT_KINDS.items() if k in kinds), "") if item.get("type") == "poi" else ""


# ------------------------------------------------------------------------------------------------ the search index
def _hay(name, extra=""):
    a, b = W.fold_text(name), W.fold_text(name, True)
    names = (a, b, a.replace(" ", "")) if re.search(r"\d", a) else (a, b)       # "B 257" is also "b257"
    ea, eb = W.fold_text(extra), W.fold_text(extra, True)
    return tuple(dict.fromkeys(names)), " " + " ".join(dict.fromkeys(names)) + " ", " " + ea + " " + eb + " "


def build_index(world):
    """Everything the GPS can find: rows {item, names, name, extra, prio}. Streets (one per name and village) and road
    numbers keep their driven points ("pts"): the route goes to the one nearest to the car."""
    rows = []

    def add(item, extra, prio):
        names, hn, he = _hay(item["name"], extra)
        rows.append({"item": item, "names": names, "hn": hn, "he": he, "prio": prio})

    size = {"town": 0, "village": 1, "suburb": 1, "hamlet": 2}
    for i, p in enumerate(world.places):
        add({"type": "place", "id": "L%d" % i, "name": p.get("name") or "", "kind": p.get("kind") or "village",
             "x": p["x"], "z": p["z"], "village": p.get("name") or ""}, p.get("kind") or "", size.get(p.get("kind"), 2))
    for f in world.fuel:
        v = f.get("village") or ""
        add({"type": "fuel", "id": f.get("id"), "name": f.get("name") or "Fuel station", "kind": "fuel", "x": f["x"],
             "z": f["z"], "village": v, **{k: f[k] for k in ("hours", "open") if k in f}}, KIND_WORDS["fuel"] + " " + v, 1)
    parks = [{"id": "K%d" % i, "kind": "parking", "x": x, "z": z, "village": v, "label": "Parking in " + v}
             for i, x, z, v in evo_nav_data.PARKING] if world.version and len(world.roads) > 5000 else []
    for p in list(world.pois) + parks:
        k, v = p.get("kind") or "", p.get("village") or ""
        add({"type": "poi", "id": p.get("id"), "name": p.get("label") or k.capitalize(), "kind": k, "x": p["x"],
             "z": p["z"], "village": v}, " ".join((k, KIND_WORDS.get(k, ""), v)), 4)
    for p in getattr(world, "points", None) or ():     # -- map editor -- the server owner's own points
        k, v = p.get("kind") or "", p.get("village") or ""
        add(dict(p, type="poi", name=p.get("name") or k.capitalize(), own=True), " ".join((k, KIND_WORDS.get(k, ""), v)), 0)
    groups = {}
    vill = {}

    def village(x, z):                             # the nearest village, worked out once per 250 m square
        key = (int(x // 250), int(z // 250))
        if key not in vill:
            vill[key] = min(world.places, key=lambda p: (p["x"] - x) ** 2 + (p["z"] - z) ** 2)["name"] \
                if world.places else ""
        return vill[key]
    for r in world.roads:
        labels = [("street", r["name"])] if r.get("name") else []
        labels += [("road", ref.strip()) for ref in str(r.get("ref") or "").split(";") if ref.strip()]
        if not labels:
            continue
        mid = r["pts"][len(r["pts"]) // 2]
        rp, pts = r["pts"], []
        on = [R.on_driven_road(world, p[0], p[1]) for p in rp]
        for i in range(len(rp) - 1):               # a driven piece, not only the corner with a driven road
            (ax, az), (bx, bz) = rp[i][:2], rp[i + 1][:2]
            if on[i] and on[i + 1] and R.on_driven_road(world, (ax + bx) / 2, (az + bz) / 2):
                pts += [(ax, az), (bx, bz)]
        for typ, name in labels:
            v = village(mid[0], mid[1]) if typ == "street" else ""
            g = groups.setdefault((typ, name, v), [[], mid])
            g[0].extend(pts)
    for (typ, name, v), (pts, mid) in groups.items():
        p = pts[len(pts) // 2] if pts else mid
        add({"type": typ, "id": "%s:%s:%s" % (typ, name, v), "name": name, "kind": typ, "x": p[0], "z": p[1],
             "village": v, "pts": pts}, typ + " " + v, 3)
    return rows


def rank(row, qf, words):
    """0 exact name, 1 the name starts with it, 2 a word does, 3 in the name, 4 / 5 only kind or village; None = no."""
    top = 0
    for w in words:
        if " " + w in row["hn"]:
            r = 2
        elif w in row["hn"]:
            r = 3
        elif " " + w in row["he"]:
            r = 4
        elif len(w) >= 3 and w in row["he"]:
            r = 5
        else:
            return None
        top = max(top, r)
    if qf in row["names"]:
        return 0
    return min(top, 1) if any(n.startswith(qf) for n in row["names"]) else top


# ------------------------------------------------------------------------------------------------ the logic
class Nav:
    def __init__(self, core):
        self.core = core
        self.path = os.path.join(os.path.dirname(core.state_path), SAVE_FILE) if core.state_path else None
        self.points, self.hidden, self.spots, self.lands = [], [], {}, []
        self.big = False                           # the map over the whole menu (NavPage)
        self._load()
        self.index, self._index_of = None, None
        self.ask = 0                               # the nearest-by-road search that counts (a newer pick cancels it)
        self.busy = False
        self.brake, self._brake_said, self._brake_t = None, {}, -1e9
        self._rcams = (None, None, ())
        self.rev = 0                               # goes up when points or hidden places change (the page looks again)
        self._feed = None                          # the last list of players seen by follow()
        self._off = self._back = None
        self._redo_t = self._redo_back_t = self._follow_t = -1e9
        self.turn_back = False
        self.view = None                           # the big map's view (NavPage)

    # -- own points and hidden places (rp_nav.json)
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError, TypeError, RecursionError):
            return
        d = d if isinstance(d, dict) else {}

        def good(r, *keys):
            return all(isinstance(r.get(k), (int, float)) and -1e6 < r[k] < 1e6 for k in keys)      # (not NaN either)

        def rows(key, n):
            v, out = d.get(key), []
            for r in v if isinstance(v, list) else []:
                if isinstance(r, dict) and good(r, "x", "z"):
                    out.append({"name": _txt(r.get("name"), 30) or "Point", "x": float(r["x"]), "z": float(r["z"])})
                    if key == "hidden" and good(r, "x2", "z2"):
                        out[-1].update(x2=float(r["x2"]), z2=float(r["z2"]))
            return out[:n]
        self.points, self.hidden = rows("points", MAX_POINTS), rows("hidden", MAX_HIDDEN)
        self.spots = {r["name"]: (r["x"], r["z"]) for r in rows("spots", 40)}
        self.lands = [(r["x"], r["z"]) for r in rows("lands", MAX_LANDED)]

    def _save(self):
        self.rev += 1
        if self.path:
            try:
                os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
                with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                    json.dump({"v": 1, "points": self.points, "hidden": self.hidden,
                               "spots": [{"name": n, "x": p[0], "z": p[1]} for n, p in self.spots.items()],
                               "lands": [{"name": "", "x": p[0], "z": p[1]} for p in self.lands]}, f, ensure_ascii=False)
                os.replace(self.path + ".tmp", self.path)
            except OSError:
                self.core.toast("err", "Could not save your points on this PC.")
        self.core.version += 1

    def save_point(self, name, x, z):
        if len(self.points) >= MAX_POINTS:
            self.core.toast("err", "You have too many points. Delete one first.")
            return False
        name = _txt(name, 30) or "Point %d" % (len(self.points) + 1)
        self.points.append({"name": name, "x": round(_num(x), 1), "z": round(_num(z), 1)})
        self.core.toast("ok", f"Point saved: {name}")
        self._save()
        return True

    def del_point(self, i):
        if 0 <= i < len(self.points):
            del self.points[i]
            self._save()

    def is_hidden(self, x, z):
        return any(math.hypot(h["x"] - x, h["z"] - z) <= HIDE_M or
                   ("x2" in h and math.hypot(h["x2"] - x, h["z2"] - z) <= HIDE_M) for h in self.hidden)

    def show_again(self, i):
        if 0 <= i < len(self.hidden):
            del self.hidden[i]
            self.core.board_key = None             # jobs to that spot come back with the next board
            self._save()

    def jobs(self, board):
        """The job board without jobs that stop at a hidden place."""
        if not self.hidden:
            return board
        return [j for j in board if not any(isinstance(s, dict) and s.get("x") is not None
                                            and self.is_hidden(_num(s["x"]), _num(s["z"]))
                                            for s in [j.get("pickup")] + list(j.get("drops") or []))]

    # -- searching
    def rows(self):
        w = self.core.world
        if w is None:
            return []
        if self._index_of is not w:
            self.index, self._index_of = build_index(w), w
        return self.index

    def warm(self):
        """The index on a thread, once the map is in (a search that comes earlier builds it itself)."""
        w = self.core.world

        def work():
            rows = build_index(w)
            self.core._inbox.put(("call", None, lambda: self._take(w, rows)))
        self.core.bg(work)

    def _take(self, w, rows):
        if self.core.world is w and self._index_of is not w:
            self.index, self._index_of = rows, w

    def spot(self, it, near=None):
        """(x, z) to drive to, or None: a street or road number = its driven point nearest to the car."""
        pts = it.get("pts")
        if pts is None:
            return (it["x"], it["z"])
        pts = [p for p in pts if not self.is_hidden(*p)] if self.hidden else pts
        if not pts:
            return None
        if near is None:
            return pts[len(pts) // 2]
        return min(pts, key=lambda p: (p[0] - near[0]) ** 2 + (p[1] - near[1]) ** 2)

    def ok(self, it):
        """Offered: beside driven road and not hidden."""
        return self.spot(it) is not None if "pts" in it else self.core.place_ok(it)

    def _hit(self, it, near):
        p = self.spot(it, near)
        h = dict(it, x=p[0], z=p[1])
        if near:
            h["dist"] = math.hypot(p[0] - near[0], p[1] - near[1])
        return h

    def here(self):
        s = self.core.sample
        return (_num(s["x"]), _num(s["z"])) if s else None

    def find(self, q, limit=40):
        """-> (hits, more): more = places match, but nobody has driven there in the game."""
        qf = W.fold_text(q)
        words, near, out, more = qf.split(), self.here(), [], False
        if not words:
            return [], False
        for i, p in enumerate(self.points):
            names, hn, he = _hay(p["name"])
            r = rank({"names": names, "hn": hn, "he": he}, qf, words)
            if r is not None and not self.is_hidden(p["x"], p["z"]):
                out.append(((r, -1), self._hit(self.point_item(i), near)))
        for p in self.own_places():            # -- property --
            names, hn, he = _hay(p["name"], "%s %s" % (p["type"], p["village"]))
            r = rank({"names": names, "hn": hn, "he": he}, qf, words)
            if r is not None and not self.is_hidden(p["x"], p["z"]):
                out.append(((r, -1), p))
        for row in self.rows():
            r = rank(row, qf, words)
            if r is None or (r > 3 and "pts" in row["item"] and not any(w in row["hn"] for w in words)):
                continue                           # a village alone does not list all its streets
            if self.ok(row["item"]):
                out.append(((r, row["prio"]), self._hit(row["item"], near)))
            else:
                more = True
        out.sort(key=lambda t: (t[0], t[1].get("dist", 0.0), t[1]["name"]))
        return [h for _k, h in out[:limit]], more

    def point_item(self, i):
        p = self.points[i]
        return {"type": "point", "id": "M%d" % i, "name": p["name"], "kind": "my point", "x": p["x"], "z": p["z"],
                "village": ""}

    def own_places(self):
        """-- property -- your own houses and businesses (and the crew's base)."""
        near = self.here()
        return [dict(p, id="P%d" % i, kind=p["type"], **({"dist": math.hypot(p["x"] - near[0], p["z"] - near[1])} if near else {}))
                for i, p in enumerate(getattr(self.core, "my_places", None) or ())]

    def owner_points(self, limit=6):
        """-- map editor -- the server owner's own points, nearest first."""
        near = self.here()
        hits = [self._hit(r["item"], near) for r in self.rows() if r["item"].get("own") and self.ok(r["item"])]
        return sorted(hits, key=lambda h: h.get("dist", 0.0))[:limit]

    def official(self):
        """The game's own places (evo_nav_data.OFFICIAL), nearest first; a spot the driver set himself is exact."""
        near, out = self.here(), []
        for name, kind, x, z, exact in evo_nav_data.OFFICIAL:
            own = self.spots.get(name)
            if own:
                x, z, exact = own[0], own[1], True
            h = {"type": "place", "id": "O" + name, "name": name, "kind": "start place" if kind == "start" else "time attack",
                 "x": x, "z": z, "village": "", "official": kind, "exact": exact}
            if near:
                h["dist"] = math.hypot(x - near[0], z - near[1])
            out.append(h)
        for t in evo_traps.TRAPS:              # -- speed traps --
            h = {"type": "place", "id": "T" + t[0], "name": "Speed trap " + t[1], "kind": "speed trap", "x": t[2], "z": t[3],
                 "village": "", "official": "trap", "exact": True}
            if near:
                h["dist"] = math.hypot(t[2] - near[0], t[3] - near[1])
            out.append(h)
        return sorted(out, key=lambda h: h.get("dist", 0.0))

    # -- the game's teleport: it goes to activities, fuel stations and more, once you have been there. The app cannot
    #    press it, so it says which one is nearest to where you want to go.
    def landed(self, x, z):
        """The car jumped to here. Kept on this PC, once per place."""
        if any(math.hypot(x - a, z - b) < LANDED_M for a, b in self.lands):
            return
        self.lands = (self.lands + [(round(x, 1), round(z, 1))])[-MAX_LANDED:]
        self._save()

    def teleports(self):
        """[(name, x, z)]: the fuel stations, the time attacks and where the game put this car before."""
        world = self.core.world
        out = [(f["name"], f["x"], f["z"]) for f in (world.fuel if world is not None else ())]
        out += [(n, x, z) for n, k, x, z, _e in evo_nav_data.OFFICIAL if k == "attack"]
        for x, z in self.lands:
            if all(math.hypot(x - a, z - b) > 2 * LANDED_M for _n, a, b in out):
                pl = min(world.places, key=lambda p: (p["x"] - x) ** 2 + (p["z"] - z) ** 2, default=None) if world else None
                out.append((pl["name"] if pl else "Teleport point", x, z))
        return out

    def tele_tip(self, it):
        """(name, metres from there to the place) when the game's teleport brings you a lot closer, else None. Not
        during a job: a jump ends it."""
        near, run = self.here(), self.core.run
        if near is None or it.get("x") is None or (run is not None and not run.finished):
            return None
        far = math.hypot(it["x"] - near[0], it["z"] - near[1])
        best = min(((math.hypot(it["x"] - x, it["z"] - z), n) for n, x, z in self.teleports()), default=None)
        if best is None or far < TELE_FAR_M or best[0] > far * TELE_GAIN:
            return None
        return best[1], best[0]

    def set_spot(self, name):
        """The car stands on this start place: remember where that is."""
        s = self.core.sample
        if not s or _num(s.get("kmh")) > 3:
            self.core.toast("warn", "Stand still on the spot first.")
            return False
        self.spots[name] = (round(_num(s["x"]), 1), round(_num(s["z"]), 1))
        self._save()
        return True

    def category(self, cat):
        """Every offered place of a group, nearest (as the crow flies) first."""
        near = self.here()
        hits = [self._hit(r["item"], near) for r in self.rows() if cat_of(r["item"]) == cat and self.ok(r["item"])]
        return sorted(hits, key=lambda h: h.get("dist", 0.0))

    def players(self):
        """The drivers who show on the map (the website's "live" list), nearest first."""
        near, out, seen = self.here(), [], set()
        for o in self.core.others:
            name = _txt(o.get("name"), 40)
            if not name or name in seen or o.get("x") is None or o.get("z") is None:
                continue
            seen.add(name)
            h = {"type": "player", "id": name, "name": name, "kind": "player", "x": _num(o["x"]), "z": _num(o["z"]),
                 "village": _txt(o.get("car"), 30)}
            if near:
                h["dist"] = math.hypot(h["x"] - near[0], h["z"] - near[1])
            out.append(h)
        return sorted(out, key=lambda h: h.get("dist", 0.0))

    def nearest(self, cat):
        """Go to the nearest fuel station / garage / car park BY ROAD: routes on a thread, nearest in a straight line
        first; no road is shorter than the straight line, so the search stops once no other one can win."""
        core, near = self.core, self.here()
        if near is None:
            core.toast("warn", "Start driving first: the route starts at your car.")
            return False
        self.ask += 1
        ask, world, h = self.ask, core.world, core.sample.get("h")
        cands = [(h_, core.place_at(h_["x"], h_["z"], _app().PLACE_REACH_M[h_["type"]]) or (h_["x"], h_["z"]))
                 for h_ in self.category(cat)[:NEAR_TRIES]] if world is not None else []
        if not cands:
            core.toast("warn", "No place left that you can reach.")
            return False
        self.busy = True

        def work():
            best = None
            try:
                for it, p in cands:
                    if best and it["dist"] - 200 >= best[0]:          # (the spot on the road is a bit beside the place)
                        break
                    with _app()._ROUTE_LOCK:
                        rt = world.route(near, p, heading=h)
                    if rt is not None and (best is None or rt.length_m < best[0]):
                        best = (rt.length_m, it)
            except Exception:
                pass
            core._inbox.put(("call", None, lambda: done(best)))

        def done(best):
            if ask != self.ask:
                return
            self.busy = False
            if best is None:
                core.toast("warn", "No place left that you can reach.")
            else:
                self.go(best[1], cat=cat)
            core.version += 1
        core.bg(work)
        return True

    # -- going somewhere
    def go(self, it, cat=None):
        core = self.core
        if it.get("type") == "player":
            o = next((o for o in self.players() if o["name"] == it["name"]), None)
            if o is None:
                core.toast("warn", "That player no longer shows on the map.")
                return False
            it = o
        p = self.spot(it, self.here())
        if p is None or not core.set_gps(dict(it, x=p[0], z=p[1])):
            return False
        self.ask += 1                              # a nearest search still running no longer counts
        self.busy = False
        core.gps.update(ox=p[0], oz=p[1], cat=cat or "")
        if it["type"] == "player":
            core.gps.update(player=it["name"], seen=core.clock(), lost=False)
        core.version += 1
        return True

    def cant(self):
        """"Can't get there": the place is never offered again (lists, search, nearest, jobs). A search for the nearest
        one goes on with the next one."""
        core, g = self.core, self.core.gps
        if not g or g.get("player"):
            core.clear_gps()
            return
        row = {"name": g["name"], "x": round(g["x"], 1), "z": round(g["z"], 1)}
        ox, oz = _num(g.get("ox"), g["x"]), _num(g.get("oz"), g["z"])
        if math.hypot(ox - g["x"], oz - g["z"]) > 1.0:     # the place itself beside the road point: one row for both,
            row.update(x2=round(ox, 1), z2=round(oz, 1))   # so one "Show again" brings the place back
        self.hidden.append(row)
        del self.hidden[:-MAX_HIDDEN]
        core.gps = None
        core.board = self.jobs(core.board)
        core.toast("ok", f"{g['name']} is hidden. Undo: GPS > Hidden > Show again")
        self._save()
        if g.get("cat"):
            self.nearest(g["cat"])

    def no_route(self, key):
        """The router found no road at all to the GPS target: said, and the target goes. key: the route key of that
        search (a place picked since then stays)."""
        g = self.core.gps
        mine = g and (("gps", "player", g["player"]) if g.get("player") else ("gps", round(g["x"]), round(g["z"])))
        if g and self.core.target() is g and mine == key:
            self.core.toast("warn", f"No road to {g['name']}", voice=f"No road to {g['name']}.")
            self.core.clear_gps()

    # -- following a player
    def follow(self, now, tgt):
        """The player's newest position into the target; the route key stays the same while he moves."""
        o = next((o for o in self.core.others if _txt(o.get("name"), 40) == tgt["player"]
                  and o.get("x") is not None and o.get("z") is not None), None)
        fresh, self._feed = self.core.others is not self._feed, self.core.others
        if o is not None:
            tgt.update(x=_num(o["x"]), z=_num(o["z"]))
            if fresh:                              # each answer of the website is a new list: an old one proves nothing
                tgt.update(seen=now, lost=False)
        if not tgt.get("lost") and now - tgt.get("seen", now) > LOST_S:
            tgt["lost"] = True
            self.core.toast("warn", f"{tgt['name']} no longer shows: driving to the last spot")
        return ("gps", "player", tgt["player"])

    def met(self, tgt, x, z):
        if not tgt.get("player") or math.hypot(tgt["x"] - x, tgt["z"] - z) > MEET_M:
            return False
        if tgt.get("lost"):                        # only the last spot: he may be long gone
            self.core.toast("ok", f"Arrived: {tgt['name']}", voice="You have arrived.")
        else:
            self.core.toast("ok", f"You reached {tgt['name']}", voice=f"You reached {tgt['name']}.")
        self.core.clear_gps()
        return True

    def moved(self, now, tgt, rt):
        if not tgt.get("player") or now - self._follow_t < FOLLOW_S or \
                math.hypot(tgt["x"] - rt.to_xz[0], tgt["z"] - rt.to_xz[1]) < FOLLOW_M:
            return False
        self._follow_t = now
        return True

    def new_target(self):
        """Another target: nothing of the old route's "turn around" or timers counts for it."""
        self.turn_back, self._off, self._back = False, None, None
        self._redo_t = self._redo_back_t = -1e9

    # -- recalculating faster than Route.progress (40 m off for 3 s)
    def redo(self, now, p, x, z, h, kmh):
        """True when the route should be worked out again now: on another road for a second, or driving back along it."""
        rt, off, done = self.core.route, _num(p.get("off_route_m")), _num(p.get("dist_done"))
        if h is None or kmh < 10:
            self._off = self._back = None
            return False
        i = max(0, min(int(_num(p.get("seg"))), len(rt.points) - 2))
        (ax, az), (bx, bz) = rt.points[i][:2], rt.points[i + 1][:2]
        n = math.hypot(bx - ax, bz - az)
        if n > 0 and ((bx - ax) * math.cos(h) + (bz - az) * math.sin(h)) / n < -0.7 and (off <= OFF_M or done < 1.0):
            self._off = None                       # the other way along it, or away from where it starts
            t0, x0, z0 = self._back = self._back or (now, x, z)
            if now - t0 < BACK_S or math.hypot(x - x0, z - z0) < BACK_M:
                return False
            if now - self._redo_back_t < REDO_BACK_S:
                if not self.turn_back:             # a new route and still the other way: there is no better way round
                    self.turn_back = True
                    self.core.voice.say("Turn around when it is safe.", key="turn-back", every=30, now=now)
                return False
            self._redo_back_t, self._back = now, None
            return True
        self._back, self.turn_back = None, False
        if off <= OFF_M or self.core.world.snap(x, z, h, 12) is None:       # (a car park, a field: no road yet)
            self._off = None
            return False
        self._off = now if self._off is None else self._off
        if now - self._off < OFF_S or now - self._redo_t < REDO_S:
            return False
        self._redo_t, self._off = now, None
        return True

    def say_redo(self, now):
        if not self.turn_back:                     # "Turn around" is not cut off by it
            self.core.voice.say("Recalculating.", key="reroute", every=10, now=now)

    # -- the words of a turn
    def _steps(self, st):
        rt = self.core.route
        steps = rt.steps if rt is not None else []
        return steps, next((n for n, s in enumerate(steps) if s is st or s == st), None)

    @staticmethod
    def _same(a, b):
        """One turn for the driver, two in the map data (a wide junction): same way, same road, a few metres on."""
        return a.get("kind") == b.get("kind") != "roundabout" and bool(a.get("road_name")) and \
            a.get("road_name") == b.get("road_name") and \
            _num(b.get("dist_from_start")) - _num(a.get("dist_from_start")) <= SAME_M

    def then(self, st):
        """The step right behind st when it comes too fast for a line of its own, or None."""
        steps, i = self._steps(st)
        if i is None:
            return None
        i += 1
        while i < len(steps) and self._same(steps[i - 1], steps[i]):
            i += 1
        if i >= len(steps):
            return None
        nx = steps[i]
        gap = _num(nx.get("dist_from_start")) - _num(st.get("dist_from_start"))
        return nx if nx.get("kind") != "arrive" and \
            gap <= (QUICK_RB_M if st.get("kind") == "roundabout" else QUICK_M) else None

    def words(self, st):
        """"Turn left onto Hauptstrasse, then turn right" (the street of the second turn is left out: too long)."""
        text = _app().step_text(st)
        nx = self.then(st)
        return text if nx is None else f"{text}, then {_low(_app().step_text(dict(nx, road_name='')))}"

    def step_id(self, st):
        """Which turn it is, for "said once": the place of the turn while following (each new route counts anew)."""
        steps, i = self._steps(st)
        while i and self._same(steps[i - 1], steps[i]):
            i -= 1
        st = steps[i] if i is not None else st
        g = self.core.gps or {}
        return (st.get("x"), st.get("z")) if g.get("player") else st.get("at_index")

    def quiet(self, now):
        return now - self._brake_t < BRAKE_QUIET_S

    # -- the brake warning
    def _route_cams(self):
        """[(metres from the start of the route, camera)] of the watched cameras that measure this way of driving."""
        core, rt = self.core, self.core.route
        if self._rcams[0] is rt and self._rcams[1] is core.cam_list:      # (the objects, not id(): a new route can
            return self._rcams[2]                                         # get the address of the old one)
        out = []
        if rt is not None:
            pts, cum = rt.points, rt.cum
            for cam in core.cam_list:
                cx, cz = _num(cam.get("x")), _num(cam.get("z"))
                d = cam.get("dir") or (0, 0)
                for i in range(len(pts) - 1):
                    (ax, az), (bx, bz) = pts[i][:2], pts[i + 1][:2]
                    if min(ax, bx) - 15 > cx or max(ax, bx) + 15 < cx or min(az, bz) - 15 > cz or max(az, bz) + 15 < cz:
                        continue
                    n = math.hypot(bx - ax, bz - az)
                    if n <= 0:
                        continue
                    t = max(0.0, min(1.0, ((cx - ax) * (bx - ax) + (cz - az) * (bz - az)) / (n * n)))
                    if math.hypot(ax + (bx - ax) * t - cx, az + (bz - az) * t - cz) <= 15 and \
                            (bx - ax) / n * _num(d[0]) + (bz - az) / n * _num(d[1]) > 0.5:
                        out.append((cum[i] + n * t, cam))
                        break
            out.sort(key=lambda t: t[0])
        self._rcams = (rt, core.cam_list, out)
        return out

    def _next_cam(self, x, z, h, need):
        """{"cam_id", "dist", "limit"} of the next camera: along the route, else straight ahead on this same road."""
        core, p = self.core, self.core.prog
        if core.route is not None and p and _num(p.get("off_route_m")) <= OFF_M and not self.turn_back:
            done = _num(p.get("dist_done"))
            for s, cam in self._route_cams():
                if s - done > 0:
                    return {"cam_id": str(cam.get("id")), "dist": int(s - done), "limit": int(_num(cam.get("limit")))}
            return None
        a = core.cams.ahead(x, z, h, need)
        if a and a["dist"] > core.cam_warn_m():    # far: only a camera of the road the car is on
            sn = core.world.snap(x, z, h, 20) or {}
            road = str(core.cams.by_id.get(a["cam_id"], {}).get("road") or "")
            if not road or road not in (sn.get("ref"), sn.get("name")):
                return None
        return a

    def brake_check(self, now, x, z, h):
        """Too fast for the next camera and only just room to brake: core.nav.brake for the map, "Brake!" once. Never
        raises: the camera line, the route and the saving come after it."""
        self.brake = None
        try:
            self._brake_check(now, x, z, h)
        except Exception:
            self.brake = None

    def _brake_check(self, now, x, z, h):
        core = self.core
        kmh = _num((core.sample or {}).get("kmh"))
        if h is None or core.cams is None or not core.cam_list or kmh < 30:
            return
        v = kmh / 3.6
        need = min(BRAKE_MAX_M, v * BRAKE_REACT_S + v * v / (2 * BRAKE_MS2) + BRAKE_EXTRA_M)
        a = self._next_cam(x, z, h, need)
        if not a or a["limit"] <= 0:
            return
        tol = _num((core.rules.get("cameras") or {}).get("tolerance_kmh"), 5)
        vl = a["limit"] / 3.6
        need = min(BRAKE_MAX_M, v * BRAKE_REACT_S + (v * v - vl * vl) / (2 * BRAKE_MS2) + BRAKE_EXTRA_M)
        if kmh <= a["limit"] + tol or a["dist"] > need:
            return
        self.brake = dict(a, t=now)
        again = _app().CAM_REWARN_S
        if now - self._brake_said.get(a["cam_id"], -1e9) > again:
            self._brake_said = {k: t for k, t in self._brake_said.items() if now - t < again}
            self._brake_said[a["cam_id"]] = self._brake_t = now
            core.cam_warned[a["cam_id"]] = now     # the plain camera line would cut this one off
            core.voice.say(f"Brake! Camera, limit {a['limit']}.", now=now)

    def brake_now(self, now):
        b = self.brake
        return b if b and self.core.rules_on and now - b["t"] < 1.0 else None


# ------------------------------------------------------------------------------------------------ the page
ZOOMS = (300, 600, 1200, 2400, 4800, 9000, 15000)            # metres from the middle of the map to its side
ROADS_AT = ((1300, None), (2600, (1, 2, 3, 4, 5, 6, 7, 8, 10)), (6000, (1, 2, 3, 4, 5, 10)), (1e9, (1, 2, 3, 4, 10)))
ROAD_W = {1: 5, 2: 4.5, 3: 4, 4: 3.5, 5: 3, 6: 2.5, 7: 2.5, 8: 1.5, 9: 1, 10: 4}
MAP_W, MAP_H = 640, 572
BIG_W, BIG_H = 1280, 660                                      # full screen: the whole menu but the strip below
EDGE = 1.25                                                   # drawn beyond the edge, so a drag shows no gap at once


class NavPage:
    """F7 > Drive > GPS. page = evo_rp_app.RPMenu (its helpers, its search box and self.found stay in use)."""

    def __init__(self, page):
        self.page = page
        self.mc = None                             # the map canvas is kept over redraws (a drag goes on)
        self.lst = ("home", None)                  # what the list shows: home | cat | players | points | hidden
        self.sel = None                            # the place or spot picked on the map or in the list
        self.more = False
        self.rev = 0                               # nav.rev the search results were made for
        self.drag = None
        self._drawn = None                         # the view the roads were drawn for
        self.road_ms = 0.0

    @property
    def nav(self):
        return self.page.rp.core.nav

    @property
    def mw(self):
        return BIG_W if self.nav.big else MAP_W

    @property
    def mh(self):
        return BIG_H if self.nav.big else MAP_H

    def full(self, ui, on):
        self.nav.big = on
        self.drag = self._drawn = None
        ui.render()

    # -- the view
    def _view(self):
        nav, core = self.nav, self.page.rp.core
        if nav.view is None:
            here, w = nav.here(), core.world
            if here is None:
                b = w.playable or w.bounds
                here = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            nav.view = [here[0], here[1], 2 if nav.here() else 5]
        return nav.view

    def _scale(self, S):
        return self.mw / 2 * S / ZOOMS[self._view()[2]]          # screen pixels per metre

    def zoom(self, ui, d, at=None):
        v = self._view()
        z = max(0, min(len(ZOOMS) - 1, v[2] + d))
        if z == v[2]:
            return
        if at is not None:                         # the spot under the pointer stays there
            k0 = self._scale(ui.S)
            v[2] = z
            k1 = self._scale(ui.S)
            v[0] += at[0] / k0 - at[0] / k1
            v[1] += at[1] / k0 - at[1] / k1
        v[2] = z
        self.draw_map(ui)

    def centre(self, ui, x, z, zoom=None):
        v = self._view()
        v[0], v[1] = x, z
        if zoom is not None:
            v[2] = zoom
        self.draw_map(ui)

    def show_route(self, ui):
        """The whole route, or everything driven, on the map."""
        core = self.page.rp.core
        pts = core.route.points if core.route is not None else [(self.nav.here() or (0, 0))]
        if core.route is None:
            b = core.world.playable or core.world.bounds
            pts = [(b[0], b[1]), (b[2], b[3])]
        xs, zs = [p[0] for p in pts], [p[1] for p in pts]
        half = max((max(xs) - min(xs)) / 2, (max(zs) - min(zs)) / 2 * self.mw / self.mh) * 1.1
        z = next((i for i, m in enumerate(ZOOMS) if m >= half), len(ZOOMS) - 1)
        self.centre(ui, (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2, z)

    # -- the map canvas
    def _canvas(self, ui):
        S = ui.S
        try:
            alive = self.mc is not None and bool(self.mc.winfo_exists()) and self.mc.master is ui.cv
        except Exception:
            alive = False
        if not alive:
            mc = self.mc = ui.tk.Canvas(ui.cv, highlightthickness=0, bd=0, cursor="crosshair")
            self._drawn = self.drag = None

            def at(e):
                return (e.x - self.mw * ui.S / 2, e.y - self.mh * ui.S / 2)
            mc.bind("<Button-1>", lambda e: self._press(e))
            mc.bind("<B1-Motion>", lambda e: ui.click(lambda: self._move(e)))
            mc.bind("<ButtonRelease-1>", lambda e: ui.click(lambda: self._release(ui, e)))
            mc.bind("<MouseWheel>", lambda e: (ui.click(lambda: self.zoom(ui, -1 if e.delta > 0 else 1, at(e))),
                                               "break")[1])
        w, h = int(self.mw * S), int(self.mh * S)
        self.mc.configure(width=w, height=h, bg=ui.pal["sky"])
        ui.cv.create_window(*((0, 0) if self.nav.big else (ui.CX * S, ui.CY * S)), window=self.mc, anchor="nw", tags=("art",))
        return self.mc

    def _press(self, e):
        self.mc.focus_set()                        # out of the search box, so the wheel and keys are the menu's again
        self.drag = [e.x, e.y, e.x, e.y, False]

    def _move(self, e):
        g = self.drag
        if g is None or (not g[4] and abs(e.x - g[0]) + abs(e.y - g[1]) < 5):
            return
        g[4] = True
        self.mc.move("all", e.x - g[2], e.y - g[3])
        g[2], g[3] = e.x, e.y

    def _release(self, ui, e):
        g, self.drag = self.drag, None
        if g is None:
            return
        if g[4]:
            self._shift(ui, g)
            self.draw_map(ui)
            return
        self.pick(ui, e.x, e.y)

    def _shift(self, ui, g):
        k, v = self._scale(ui.S), self._view()
        v[0] -= (g[2] - g[0]) / k
        v[1] -= (g[3] - g[1]) / k

    def pick(self, ui, px, py):
        """A click: the marker under it, else that spot (on the road next to it when there is one)."""
        v, k, S = self._view(), self._scale(ui.S), ui.S
        x, z = v[0] + (px - self.mw * S / 2) / k, v[1] + (py - self.mh * S / 2) / k
        best = None
        for m in self.marks():
            d = math.hypot(m["x"] - x, m["z"] - z) * k
            if d <= 13 * S and (best is None or d < best[0]):
                best = (d, m)
        self.sel = best[1] if best else self.spot_item(x, z, 18 * S / k)
        ui.render()

    def spot_item(self, x, z, reach):
        core = self.page.rp.core
        sn = core.world.snap(x, z, None, max(15.0, reach), W.PUBLIC_CLASSES)
        if sn:
            x, z = sn["x"], sn["z"]
        near = self.nav.here()
        pl = min(core.world.places, key=lambda p: (p["x"] - x) ** 2 + (p["z"] - z) ** 2, default=None)
        it = {"type": "spot", "id": "", "name": (W.road_label(sn) if sn else "") or "Spot on the map", "kind": "spot",
              "x": x, "z": z, "village": pl["name"] if pl else "", "known": bool(sn) and R.on_driven_road(core.world, x, z)}
        if near:
            it["dist"] = math.hypot(x - near[0], z - near[1])
        return it

    def marks(self):
        """What can be clicked on the map: the list's places, fuel, own points, players."""
        nav = self.nav
        cat = self.lst[1] if self.lst[0] == "cat" else None
        out = nav.category("fuel") if cat != "fuel" else []
        if cat:
            out += nav.category(cat)
        if self.page.found:
            out += self.page.found[1]
        out += [nav.point_item(i) for i in range(len(nav.points))]
        out += nav.official()
        out += nav.own_places() + nav.owner_points(40)         # -- property --, -- map editor --
        return out + nav.players()

    def draw_map(self, ui):
        mc, core, P, S = self.mc, self.page.rp.core, ui.pal, ui.S
        v, k = self._view(), self._scale(S)
        nav_big = self.nav.big
        W_, H_ = self.mw * S, self.mh * S
        cx, cz = v[0], v[1]

        def pt(x, z):
            return W_ / 2 + (x - cx) * k, H_ / 2 + (z - cz) * k
        key = (id(core.world), tuple(v), S, nav_big, len(core.world.game_cells))
        if key != self._drawn:
            import time
            t0 = time.perf_counter()
            mc.delete("all")
            self._roads(mc, core.world, cx, cz, k, W_, H_, P, S)
            self._drawn, self.road_ms = key, (time.perf_counter() - t0) * 1000
        mc.delete("dyn")
        f9, f11 = ui.font(ui.TEXT, 11), ui.font(ui.HEAD, 11)

        def inside(px, py, m=20):
            return -m <= px <= W_ + m and -m <= py <= H_ + m
        zoomed = ZOOMS[v[2]]
        named = {o["name"] for o in self.nav.official() if not o["exact"]} if zoomed <= 5000 else ()
        for p in core.world.places:                # village names
            if p["name"] in named:                 # the start place there says it
                continue
            if zoomed > 5000 and p.get("kind") == "hamlet":
                continue
            px, py = pt(p["x"], p["z"])
            if inside(px, py):
                mc.create_text(px, py, text=p["name"], fill=P["muted"], font=f9, tags=("dyn",))
        for line in getattr(core.world, "closed_lines", None) or ():       # -- map editor -- closed roads
            xy = [c for q in line for c in pt(q[0], q[1])]
            if len(xy) >= 4 and any(inside(a, b, 400) for a, b in zip(xy[::2], xy[1::2])):
                mc.create_line(xy, fill=P["danger"], width=max(2, 4 * S), dash=(5, 4), tags=("dyn",))
        rt = core.route if core.target() else None
        if rt is not None:
            i0 = int(_num((core.prog or {}).get("seg")))
            xy, last = [], None
            for q in rt.points[i0:]:
                a = pt(q[0], q[1])
                if last is None or abs(a[0] - last[0]) + abs(a[1] - last[1]) >= 2 or q is rt.points[-1]:
                    xy.extend(a)
                    last = a
            if len(xy) >= 4:
                mc.create_line(xy, fill=P["accent"], width=max(2, 5 * S), capstyle="round", joinstyle="round",
                               tags=("dyn",))
        pal = dict(P, eu2="#5b8cff")
        for m in self.marks():
            px, py = pt(m["x"], m["z"])
            if not inside(px, py):
                continue
            r = 8 * S
            if m["type"] == "player":
                mc.create_oval(px - 6 * S, py - 6 * S, px + 6 * S, py + 6 * S, fill=P["fg"], outline=P["bg"], width=2,
                               tags=("dyn",))
                mc.create_text(px + 10 * S, py, text=_txt(m["name"], 18), fill=P["fg"], font=f11, anchor="w",
                               tags=("dyn",))
                continue
            if m.get("official"):                  # the game's own places: a square, open while the spot is a guess
                col = P["accent"] if m["official"] in ("start", "trap") else pal["eu2"]
                mc.create_rectangle(px - r, py - r, px + r, py + r, fill=col if m["exact"] else P["bg"], outline=col, width=2,
                                    tags=("dyn",))
                mc.create_text(px, py, text={"start": "S", "trap": "!"}.get(m["official"], "T"), fill=P["bg"] if m["exact"] else col,
                               font=f11, tags=("dyn",))
                if zoomed <= 5000:
                    mc.create_text(px + 12 * S, py + 10 * S, text=m["name"], fill=col, font=f11, anchor="w", tags=("dyn",))
                continue
            c = cat_of(m)
            col = P["accent"] if m["type"] == "point" else pal.get(KIND_COL.get(c), P["silver"])
            if c:
                mc.create_oval(px - r, py - r, px + r, py + r, fill=col, outline=P["bg"], tags=("dyn",))
                mc.create_text(px, py, text=KIND_LETTER[c], fill=P["bg"], font=f11, tags=("dyn",))
            else:
                mc.create_polygon(px, py - r, px + r, py, px, py + r, px - r, py, fill=col, outline=P["bg"],
                                  tags=("dyn",))
                if m["type"] == "point":
                    mc.create_text(px + 11 * S, py, text=m["name"], fill=P["accent"], font=f11, anchor="w",
                                   tags=("dyn",))
        tg = core.target()
        if tg:
            px, py = pt(tg["x"], tg["z"])
            mc.create_line(px, py, px, py - 24 * S, fill=P["fg"], width=max(2, 2 * S), tags=("dyn",))
            mc.create_polygon(px, py - 24 * S, px + 17 * S, py - 18 * S, px, py - 12 * S, fill=P["accent"],
                              outline=P["bg"], tags=("dyn",))
        if self.sel:
            px, py = pt(self.sel["x"], self.sel["z"])
            mc.create_oval(px - 13 * S, py - 13 * S, px + 13 * S, py + 13 * S, outline=P["w"], width=max(2, 2 * S),
                           tags=("dyn",))
        s = core.sample
        if s:
            px, py = pt(_num(s["x"]), _num(s["z"]))
            a = _num(s.get("h"), -math.pi / 2)
            q = [px + math.cos(a) * 14 * S, py + math.sin(a) * 14 * S]
            for b in (2.5, math.pi, -2.5):
                n = 11 * S if b != math.pi else 4 * S
                q += [px + math.cos(a + b) * n, py + math.sin(a + b) * n]
            mc.create_polygon(q, fill=P["w"], outline=P["bg"], width=2, tags=("dyn",))
        if nav_big:
            mc.create_text(W_ - 10 * S, H_ - 8 * S, text="\u00a9 OpenStreetMap contributors", fill=P["dim"], font=f9, anchor="se",
                           tags=("dyn",))

    def _roads(self, mc, world, cx, cz, k, W_, H_, P, S):
        hw, hh = W_ / 2 / k * EDGE, H_ / 2 / k * EDGE
        half = W_ / 2 / k
        classes = next(c for m, c in ROADS_AT if half <= m)
        x0, x1, z0, z1 = cx - hw, cx + hw, cz - hh, cz + hh
        ox, oz = W_ / 2 - cx * k, H_ / 2 - cz * k
        lines = []
        for ri in world.roads_in_box(x0, z0, x1, z1, classes):
            r = world.roads[ri]
            xy, lx, ly, inside = [], -1e9, -1e9, False
            pts = r["pts"]
            last = len(pts) - 1
            for n, p in enumerate(pts):
                inside = inside or (x0 <= p[0] <= x1 and z0 <= p[1] <= z1)
                sx, sy = ox + p[0] * k, oz + p[1] * k
                if n != last and abs(sx - lx) + abs(sy - ly) < 3:
                    continue
                xy.append(sx)
                xy.append(sy)
                lx, ly = sx, sy
            if len(xy) < 4 or (not inside and last > 1 and half > 1300):
                continue
            c = r["c"]
            known = world.piece_known(ri)
            if not known and half > 6000 and c > 3 and c != 10:
                continue
            w = ROAD_W.get(c, 1.5) * S * (1.0 if half < 1300 else 0.7 if half < 5000 else 0.5)
            lines.append((known, -c, xy, max(1.0, w) if known else 1.0,
                          ("#8b5a5a" if c == 10 else "#c3ccd6" if c <= 3 else "#8f9aa6") if known else P["line2"]))
        lines.sort(key=lambda t: t[:2])            # not in the game (maybe): thin, dark and below
        for _kn, _c, xy, w, col in lines:
            mc.create_line(xy, fill=col, width=w, tags=("road",))

    # -- the page
    def draw(self, ui, d):
        page = self.page
        core, nav = page.rp.core, self.nav
        if core.world is None:
            page._off(ui, "map", "The map")
            return
        P, p, S = ui.pal, ui.paint, ui.S
        x, y = ui.CX, ui.CY
        if self.rev != nav.rev:                    # a place hidden or a point deleted: out of the results and the card
            self.rev = nav.rev
            if page.found:
                hits, self.more = nav.find(page.found[0])
                page.found = (page.found[0], hits)
            if self.sel and self.sel.get("type") not in ("player", "point") and nav.is_hidden(self.sel["x"], self.sel["z"]):
                self.sel = None
        if self.sel and self.sel.get("type") == "player":              # he drives: the ring goes with him
            self.sel = next((o for o in nav.players() if o["name"] == self.sel["name"]), None)
        g, self.drag = self.drag, None             # the menu closed (or drew itself) in the middle of a drag
        if g and g[4]:
            self._shift(ui, g)
        self._canvas(ui)
        self.draw_map(ui)
        if nav.big:
            return self._strip(ui)
        by = y + self.mh + 8
        for i, (lab, cb) in enumerate((("+", lambda: self.zoom(ui, -1)), ("-", lambda: self.zoom(ui, 1)),
                                       ("Me", (lambda: self.centre(ui, *nav.here())) if nav.here() else None),
                                       ("All", lambda: self.show_route(ui)))):
            p.button(x + (0, 48, 96, 168)[i], by, (42, 42, 66, 76)[i], 32, lab, cb, "ghost", 13)
        p.button(x + 256, by, 150, 32, "Full screen", lambda: self.full(ui, True), "primary", 12)
        p.text(x + self.mw, by + 9, "\u00a9 OpenStreetMap contributors", ui.TEXT, 10.5, P["dim"], anchor="ne", maxw=186)
        # the panel
        x += self.mw + 16
        w = ui.CW - self.mw - 16
        end = by + 32
        page._entry(ui, "gps", x, y, w - 96, 36, lambda t: page._search(t, ui))
        p.button(x + w - 90, y, 90, 36, "Search", lambda: page._search(page.entries["gps"][1].get(), ui), "primary", 12)
        y += 44
        f = ui.font(ui.HEAD, 12)
        cx = x
        chips = [(c[1], ("cat", c[0]), "") for c in CATS] + [("Players", ("players", None), str(len(nav.players()))),
                                                             ("Game places", ("official", None), ""),
                                                             ("My points", ("points", None), "")]
        if nav.hidden or self.lst[0] == "hidden":
            chips.append(("Hidden", ("hidden", None), ""))
        for lab, what, extra in chips:
            tw = (f.measure(_tr(lab).upper()) + (f.measure(extra) + 8 * S if extra else 0)) / S + 22
            if cx > x and cx + tw > x + w:
                cx, y = x, y + 34
            p.chip(cx, y, lab, self.lst == what and not page.found, lambda k_=what: self.show(ui, k_), extra)
            cx += tw + 5
        y += 40
        y = self._route_card(ui, x, y, w) + 8
        sel_h = (144 if nav.tele_tip(self.sel) else 122) if self.sel else 26
        self._list(ui, x, y, w, end - sel_h - 8 - y)
        self._sel_card(ui, x, end - sel_h, w, sel_h)

    def _strip(self, ui):
        """Full screen: the buttons and the picked place under the map."""
        p, P, nav, it = ui.paint, ui.pal, self.nav, self.sel
        y = BIG_H + 14
        p.rect(0, BIG_H, BIG_W, 720 - BIG_H, P["bg"])
        for x, w, lab, cb, st in ((12, 42, "+", lambda: self.zoom(ui, -1), "ghost"), (60, 42, "-", lambda: self.zoom(ui, 1), "ghost"),
                                  (108, 66, "Me", (lambda: self.centre(ui, *nav.here())) if nav.here() else None, "ghost"),
                                  (180, 76, "All", lambda: self.show_route(ui), "ghost"),
                                  (262, 110, "Smaller", lambda: self.full(ui, False), "primary")):
            p.button(x, y, w, 32, lab, cb, st, 13)
        if self.nav.core.gps:
            p.button(1128, y, 140, 32, "Stop route", lambda: self._act(ui, self.nav.core.clear_gps), "ghost", 12)
        if not it:
            p.text(392, y + 8, "Click the map or pick a place.", ui.TEXT, 13, P["muted"], maxw=560)
            return
        dist = " \u00b7 " + _app().fmt_dist(it["dist"]) if it.get("dist") is not None else ""
        p.text(392, y - 3, it["name"], ui.TEXT, 14, P["fg"], maxw=560, bold=True)
        tip = nav.tele_tip(it)
        if tip:
            p.text(392, y + 17, f"Teleport in the game to {tip[0]}, then drive {_app().fmt_dist(tip[1])}", ui.TEXT, 11.5, P["accent"],
                   maxw=560)
        else:
            p.text(392, y + 17, (it.get("village") or it.get("kind") or "") + dist, ui.TEXT, 11.5, P["muted"], maxw=560)
        p.button(970, y, 150, 32, "Go here", lambda: self._act(ui, nav.go, it), "primary", 13)

    def _ways(self, ui, x, y):
        """Which way the GPS goes: fast, short or small roads."""
        rp, S = self.page.rp, ui.S
        f = ui.font(ui.HEAD, 12)
        for key, lab in (("fast", "Fast"), ("short", "Short"), ("small", "Small roads")):
            ui.paint.chip(x, y, lab, rp.c.get("rp_route", "fast") == key, lambda k_=key: rp.set_setting("rp_route", k_), "")
            x += f.measure(_tr(lab).upper()) / S + 27

    def show(self, ui, what):
        self.lst = ("home", None) if self.lst == what and not self.page.found else what
        self.page.found = None
        ui.mode.nav.page["rp_gps"] = 0
        ui.render()

    def _act(self, ui, fn, *a):
        fn(*a)
        ui.render()

    def _route_card(self, ui, x, y, w):
        P, p, core, nav = ui.pal, ui.paint, self.page.rp.core, self.nav
        A = _app()
        tg = core.target()
        self._ways(ui, x, y)
        y += 38
        if tg is None:
            return y - 8
        ui.card(x, y, w, 84, accent=True)
        p.text(x + 14, y + 10, f"Route to {tg['name']}", ui.TEXT, 13.5, P["fg"], maxw=w - 130, bold=True)
        pg, rt = core.prog, core.route
        if pg and rt is not None:
            left = _num(pg.get("dist_left"))
            p.text(x + w - 12, y + 11, f"{A.fmt_dist(left)} \u00b7 ~{A.fmt_clock(rt.eta_s * left / max(1.0, rt.length_m))}",
                   ui.TEXT, 12.5, P["muted"], anchor="ne", maxw=112)
        if tg["kind"] == "gps":
            p.button(x + 12, y + 42, (w - 32) / 2, 32, "Stop route", lambda: self._act(ui, core.clear_gps), "ghost", 11.5)
            if not tg.get("player"):
                p.button(x + 20 + (w - 32) / 2, y + 42, (w - 32) / 2, 32, "Can't get there",
                         lambda: self._act(ui, nav.cant), "bad", 11.5)
        elif core.gps:
            p.wrap(x + 14, y + 42, "Your job comes first: this route waits.", ui.TEXT, 12, P["muted"], w - 28, 2)
        return y + 84

    def _items(self):
        """(title, rows, empty title, empty text) of the list."""
        nav, core, kind, arg = self.nav, self.page.rp.core, *self.lst
        if self.page.found:
            q, hits = self.page.found[:2]
            return (f"Results for \u201c{_txt(q, 30)}\u201d", hits, "Nobody drove there in the game yet" if self.more
                    else "Nothing found", "Type a village (Adenau), 'fuel' or a place (bakery, hotel).")
        if kind == "cat":
            return next(c[1] for c in CATS if c[0] == arg), nav.category(arg), "Nothing found", \
                "No place left that you can reach."
        if kind == "official":
            return "Game places", nav.official(), "", ""
        if kind == "players":
            return "Players on the map", nav.players(), "Nobody shows on the map now", \
                "Players show here when they share their position."
        if kind == "points":
            here = nav.here()
            rows = [dict(nav.point_item(i), row=i) for i in range(len(nav.points))]
            for r in rows:
                if here:
                    r["dist"] = math.hypot(r["x"] - here[0], r["z"] - here[1])
            return "My points", rows, "No points yet", "Click the map, type a name and save it."
        if kind == "hidden":
            return "Places you can't reach", [dict(h, type="hidden", kind="", village="", row=i)
                                              for i, h in enumerate(nav.hidden)], "Nothing hidden", \
                "\"Can't get there\" puts a place here. You never get it again."
        near, hits = nav.here(), nav.own_places()      # -- property -- your own places first
        if near:
            hits += nav.category("fuel")[:3] + nav.owner_points() + [dict(h, type="place") for h in core.world.near(*near, "places", 40000)
                                               if core.place_ok(dict(h, type="place"))][:40]
        return "Fuel and villages near you", hits, "", "Type a village, street, B 257, fuel, hotel or parking."

    def _list(self, ui, x, y, w, room):
        P, p, nav, mnav = ui.pal, ui.paint, self.nav, ui.mode.nav
        A = _app()
        if self.lst[0] == "cat" and self.lst[1] in BY_ROAD and not self.page.found:
            p.button(x, y, w, 34, "Nearest by road", None if nav.busy else
                     (lambda: self._act(ui, nav.nearest, self.lst[1])), "primary", 12)
            y, room = y + 42, room - 42
        title, rows, none, hint = self._items()
        p.text(x, y, title.upper(), ui.COND, 17, P["fg"], maxw=w)
        y, room = y + 26, room - 26
        if not rows:
            if none:
                p.text(x, y + 6, none, ui.TEXT, 14, P["fg"], maxw=w, bold=True)
            p.wrap(x, y + (30 if none else 6), hint, ui.TEXT, 12.5, P["muted"], w, 3)
            return
        rh = 46
        per = max(1, int(room // rh))
        if len(rows) > per:
            per = max(1, int((room - 34) // rh))
        pages = -(-len(rows) // per)
        pg = min(mnav.page.get("rp_gps", 0), pages - 1)
        ui._pager = ("rp_gps", pages)
        for i, h in enumerate(rows[pg * per:(pg + 1) * per]):
            ry = y + i * rh
            tag = ui.tag()
            on = self.sel is not None and (self.sel["x"], self.sel["z"], self.sel["name"]) == (h["x"], h["z"], h["name"])
            box = p.rect(x, ry, w, rh - 5, P["raised"] if on else P["panel"], outline=P["accent"] if on else P["line"], r=6,
                         tags=(tag,))
            sub = h.get("kind") or h.get("type") or ""
            v = h.get("village") if h.get("village") != h["name"] and str(h.get("village") or "") not in h["name"] else ""
            name = h.get("name") or h.get("label") or ""
            hid = h["type"] == "hidden"
            p.text(x + 10, ry + (12 if hid else 4), name, ui.TEXT, 13, P["fg"], maxw=w - 100, bold=True, tags=(tag,))
            if not hid:
                t = p.text(x + 10, ry + 22, sub, ui.TEXT, 11, P["muted"], maxw=80, tags=(tag,))
                bx = ui.cv.bbox(t)
                ex = (bx[2] / ui.S if bx else x + 80) + 8
                tail = " \u00b7 ".join(q for q in (A.fmt_dist(h["dist"]) if h.get("dist") is not None else "", v,
                                              A.ME.hours_text(h) if h.get("hours") and A.ME is not None else "") if q)     # map editor
                p.text(ex, ry + 22, tail, ui.TEXT, 11, P["muted"], maxw=x + w - 88 - ex, tags=(tag,))
                p.bind(tag, lambda it=h: self.choose(ui, it), None if on else (box, P["panel"], P["raised"]))
                p.button(x + w - 80, ry + 5, 74, 31, "Route", lambda it=h: self._act(ui, nav.go, it), "primary", 11)
            else:
                p.button(x + w - 80, ry + 5, 74, 31, "Show again", lambda i_=h["row"]: self._act(ui, nav.show_again, i_),
                         "ghost", 10)
        ui.pager(x, y + per * rh + 2, w, "rp_gps", pg, pages)

    def choose(self, ui, it):
        self.sel = it
        v = self._view()
        v[0], v[1] = it["x"], it["z"]
        ui.render()

    def _sel_card(self, ui, x, y, w, h):
        P, p, nav, it = ui.pal, ui.paint, self.nav, self.sel
        A = _app()
        if not it:
            p.text(x, y + 6, "Click the map or pick a place.", ui.TEXT, 12, P["muted"], maxw=w)
            return
        ui.card(x, y, w, h)
        p.text(x + 12, y + 8, it["name"], ui.TEXT, 13.5, P["fg"], maxw=w - 110, bold=True)
        if it.get("dist") is not None:
            p.text(x + w - 12, y + 9, A.fmt_dist(it["dist"]), ui.TEXT, 12, P["muted"], anchor="ne")
        if it.get("known") is False:
            p.text(x + 12, y + 31, "Nobody drove here yet. The road may not exist.", ui.TEXT, 11, P["warn"], maxw=w - 24)
        else:
            p.text(x + 12, y + 30, it.get("village") or it.get("kind") or "", ui.TEXT, 11.5, P["muted"], maxw=w - 24)
        tip = nav.tele_tip(it)
        if tip:
            p.text(x + 12, y + 50, f"Teleport in the game to {tip[0]}, then drive {A.fmt_dist(tip[1])}", ui.TEXT, 11.5, P["accent"],
                   maxw=w - 24)
        bw = (w - 32) / 2
        p.button(x + 12, y + h - 38, bw, 30, "Go here", lambda: self._act(ui, nav.go, it), "primary", 12)
        if it.get("official"):
            if it["official"] == "attack":
                p.text(x + 12, y + h - 68, "Teleport: start it on the game's own map.", ui.TEXT, 11.5, P["muted"], maxw=w - 24)
            elif it["official"] == "trap":     # -- speed traps --
                p.text(x + 12, y + h - 68, "Drive past as fast as you can. No fine from this one.", ui.TEXT, 11.5, P["muted"], maxw=w - 24)
            else:
                if not it["exact"]:
                    p.text(x + 12, y + h - 68, "Around here. Set the spot when you stand on it.", ui.TEXT, 11.5, P["warn"], maxw=w - 24)

                def here_now():
                    if nav.set_spot(it["name"]):
                        self.sel = next((o for o in nav.official() if o["name"] == it["name"]), None)
                p.button(x + 20 + bw, y + h - 38, bw, 30, "I'm here now", lambda: self._act(ui, here_now), "ghost", 11.5)
        elif it["type"] == "point":
            i = int(it["id"][1:])

            def gone():
                self.sel = None
                nav.del_point(i)
            p.button(x + 20 + bw, y + h - 38, bw, 30, "Delete", lambda: self._act(ui, gone), "bad", 11.5)
        elif it["type"] != "player":
            self.page._entry(ui, "navname", x + 12, y + h - 68, w - 24, 26, lambda t: self._keep(ui, t),
                             filt=lambda t: t[:30])
            p.button(x + 20 + bw, y + h - 38, bw, 30, "Save point",
                     lambda: self._keep(ui, self.page.entries["navname"][1].get()), "ghost", 11.5)

    def _keep(self, ui, name):
        it = self.sel
        if it and self.nav.save_point(name or (it["name"] if it["name"] != "Spot on the map" else ""), it["x"], it["z"]):
            self.page.entries["navname"][1].set("")
            self.sel, self.lst, self.page.found = None, ("points", None), None
            ui.mode.nav.page["rp_gps"] = 0
        ui.render()
