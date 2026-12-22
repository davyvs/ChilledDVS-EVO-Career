"""AC EVO drag racing relay (2026-12-14).

AC EVO has no mod support, so drag racing lives in the ChilledDVS drift app on the
player's PC: it reads the car's speed from shared memory, times standing starts itself
and shows the start lights in its own small window. This module is the meeting point:

  * solo runs   - the app posts a finished standing-start run, we keep the PBs
  * 1v1 duels   - challenge -> accept -> both cars stand still -> one green time for both
                  -> each app reports its own reaction + elapsed time -> we name the winner

The players do not have to be next to each other: each app times its own car from its
own green light, so a clock difference between the two PCs does not change the result.

Only drivers we can see on one of our EVO servers count (like the drift board): the
server key comes from resolve(name), which reads the EVO logs at home and the pushed
copy of that list on the box. Live state (who has the app open, open challenges,
running duels) is memory only; the board is one JSON file.
"""
import json
import os
import secrets
import threading
import time

LABELS = {"nords": "Nordschleife", "suzuka": "Suzuka", "spa": "Spa GT3"}
DISTANCES = {201: "1/8 mile", 402: "1/4 mile"}

ONLINE_TTL = 8.0       # s  an app counts as open this long after its last poll
INVITE_TTL = 30.0      # s  a challenge nobody answers is dropped
STAGE_TTL = 60.0       # s  after accepting, both cars must stand still within this
TREE_LEAD = 4.0        # s  from "both standing still" to green (lights run in the last 1.5 s)
RESULT_TTL = 40.0      # s  after green; no result by then = did not finish
KEEP_DONE = 90.0       # s  a finished duel stays readable this long
MAX_APPS = 1000          # -- abuse -- the server holds 500 drivers; the website limits new names per address
MAX_MATCHES = 200
KEEP_DUELS = 30        # recent duels kept per server
RUN_GAP = 3.0          # s  minimum between two solo runs from one driver
CHALLENGE_GAP = 2.0    # s  minimum between two challenges from one driver

# accepted ranges, in ms or km/h (anything outside is refused as impossible)
RANGES = {
    "et_402": (5000, 60000), "et_201": (3200, 40000), "t_60ft": (800, 10000),
    "t_100": (1500, 60000), "t_200": (4000, 120000),
    "trap_402": (20, 500), "trap_201": (15, 450),
    "reaction": (-5000, 15000),
}


def norm(name):
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def clean_name(name):
    s = str(name or "").strip()[:24]
    s = s.replace("@", "@​").replace("`", "'").replace("\\", "")
    return "".join(ch for ch in s if ch.isprintable()) or "Unknown"


def _num(body, key, cast=float):
    """A number from the body inside RANGES[key], or None when missing. Raises ValueError
    for a present value that is junk or out of range."""
    v = body.get(key)
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        raise ValueError(key)
    v = cast(v)
    if v != v:                      # NaN
        raise ValueError(key)
    lo, hi = RANGES[key]
    if not lo <= v <= hi:
        raise ValueError(key)
    return v


class DragError(ValueError):
    """A refused request: the message is shown to the player."""


class Hub:
    def __init__(self, board_file, resolve, clock=time.time):
        """resolve(display_name) -> server key the driver is on, or None."""
        self.board_file = str(board_file)
        self.resolve = resolve
        self.clock = clock
        self.lock = threading.Lock()
        self.apps = {}      # norm -> {"name", "seen", "server", "staged", "last_run", "last_challenge"}
        self.matches = {}   # id -> match

    # ── board file ──────────────────────────────────────────────────────────────
    def _read(self):
        try:
            with open(self.board_file, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            d = {}
        if not isinstance(d, dict):
            d = {}
        d.setdefault("version", 1)
        servers = d.setdefault("servers", {})
        for key in LABELS:
            s = servers.setdefault(key, {})
            s.setdefault("players", {})
            s.setdefault("duels", [])
        return d

    def _write(self, d):
        tmp = self.board_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, self.board_file)

    def _record_run(self, board, server, key, name, run, now):
        """Merge one timed run into the driver's PBs. Returns the list of improved fields."""
        p = board["servers"][server]["players"].setdefault(key, {"name": name, "wins": 0, "losses": 0})
        p["name"] = name
        better = []
        for dist in ("402", "201"):
            et, trap = run.get("et_" + dist), run.get("trap_" + dist)
            if et is None:
                continue
            old = p.get(dist)
            if not old or et < old.get("et", 1e12):
                p[dist] = {"et": int(et), "trap": round(trap or 0, 1), "ts": int(now)}
                if dist == "402":
                    for k in ("t_60ft", "t_100", "t_200"):
                        if run.get(k) is not None:
                            p[dist][k] = int(run[k])
                better.append(dist)
        for k in ("t_100", "t_200"):
            v = run.get(k)
            if v is not None and v < p.get("best_" + k, 1e12):
                p["best_" + k] = int(v)
                better.append(k)
        return better

    # ── live state ──────────────────────────────────────────────────────────────
    def _expire(self, now):
        for key in [k for k, a in self.apps.items() if now - a["seen"] > ONLINE_TTL * 4]:
            del self.apps[key]
        for mid, m in list(self.matches.items()):
            st = m["state"]
            if st in ("done", "cancelled"):
                if now - m["ended"] > KEEP_DONE:
                    del self.matches[mid]
                continue
            gone = [k for k in m["players"] if now - self.apps.get(k, {}).get("seen", 0) > ONLINE_TTL]
            if st == "invited" and now > m["created"] + INVITE_TTL:
                self._cancel(m, now, "no answer")
            elif st in ("invited", "staging") and gone:
                self._cancel(m, now, self._nm(m, gone[0]) + " left")
            elif st == "staging" and now > m["stage_by"]:
                late = [k for k in m["players"] if not self.apps.get(k, {}).get("staged")]
                self._cancel(m, now, (self._nm(m, late[0]) if late else "a car") + " did not stand still in time")
            elif st == "racing" and (len(m["results"]) == 2 or now > m["go"] + RESULT_TTL):
                self._decide(m, now)

    def _nm(self, m, key):
        return m["names"].get(key, key)

    def _cancel(self, m, now, reason):
        m["state"], m["reason"], m["ended"] = "cancelled", reason, now

    def _active(self, key):
        for m in self.matches.values():
            if key in m["players"] and m["state"] not in ("done", "cancelled"):
                return m
        return None

    def _latest(self, key):
        best = None
        for m in self.matches.values():
            if key in m["players"] and (best is None or m["created"] > best["created"]):
                best = m
        return best

    def _decide(self, m, now):
        a, b = m["players"]

        def total(k):
            r = m["results"].get(k)
            if r is None or r.get("false_start") or r.get("dnf") or r.get("et") is None:
                return None
            return r["reaction"] + r["et"]

        ta, tb = total(a), total(b)
        if ta is None and tb is None:
            winner, reason = None, "nobody made a clean run"
        elif ta is not None and (tb is None or ta < tb):
            winner, reason = a, ""
        elif tb is not None and (ta is None or tb < ta):
            winner, reason = b, ""
        else:
            winner, reason = None, "dead heat"
        m.update(state="done", winner=winner, reason=reason, ended=now,
                 margin=(abs(ta - tb) if ta is not None and tb is not None else None))
        try:
            board = self._read()
            server = m["server"]
            duel = {"ts": int(now), "distance": m["distance"], "winner": m["names"].get(winner) if winner else None,
                    "reason": reason, "margin": m["margin"], "drivers": []}
            for k in m["players"]:
                r = m["results"].get(k) or {"dnf": True}
                p = board["servers"][server]["players"].setdefault(
                    k, {"name": m["names"][k], "wins": 0, "losses": 0})
                if winner:
                    p["wins" if k == winner else "losses"] = p.get("wins" if k == winner else "losses", 0) + 1
                duel["drivers"].append({"name": m["names"][k], "reaction": r.get("reaction"), "et": r.get("et"),
                                        "trap": r.get("trap"), "false_start": bool(r.get("false_start")),
                                        "dnf": bool(r.get("dnf") or r.get("et") is None)})
                if r.get("et") is not None and not r.get("false_start") and not r.get("dnf"):
                    d = str(m["distance"])
                    self._record_run(board, server, k, m["names"][k],
                                     {"et_" + d: r["et"], "trap_" + d: r.get("trap")}, now)
            duels = board["servers"][server]["duels"]
            duels.insert(0, duel)
            del duels[KEEP_DUELS:]
            self._write(board)
        except OSError:
            pass

    def _view(self, m, me, now):
        if m is None:
            return None
        other = [k for k in m["players"] if k != me][0]
        v = {"id": m["id"], "state": m["state"], "distance": m["distance"],
             "opponent": m["names"][other], "challenger": m["players"][0] == me,
             "reason": m.get("reason", "")}
        if m["state"] == "staging":
            v["me_staged"] = bool(self.apps.get(me, {}).get("staged"))
            v["them_staged"] = bool(self.apps.get(other, {}).get("staged"))
            v["stage_left"] = round(max(0.0, m["stage_by"] - now), 1)
        if m["state"] in ("racing", "done"):
            v["go"] = int(m["go"] * 1000)
            v["reported"] = me in m["results"]
        if m["state"] == "done":
            v["winner"] = m["names"].get(m["winner"]) if m["winner"] else None
            v["you_won"] = m["winner"] == me
            v["margin"] = m.get("margin")
            v["me"] = m["results"].get(me)
            v["them"] = m["results"].get(other)
        return v

    # ── actions ─────────────────────────────────────────────────────────────────
    def handle(self, body):
        """One request from the app. Returns the reply dict; raises DragError (shown to
        the player) or ValueError (bad request)."""
        action = str(body.get("action") or "poll")
        name = clean_name(body.get("player"))
        me = norm(name)
        if not me:
            raise DragError("set driver_name in config.json")
        now = self.clock()
        server = self.resolve(name)
        with self.lock:
            self._expire(now)
            app = self.apps.get(me)
            if app is None:
                if len(self.apps) >= MAX_APPS:
                    raise DragError("drag relay is full, try again later")
                app = self.apps[me] = {"name": name, "seen": now, "staged": False,
                                       "last_run": 0.0, "last_challenge": 0.0}
            app.update(name=name, seen=now, server=server)
            if "staged" in body:
                app["staged"] = bool(body.get("staged"))
            out = {"ok": True}
            fn = getattr(self, "_act_" + action, None)
            if fn is None:
                raise ValueError("unknown action")
            extra = fn(body, me, app, now)
            if extra:
                out.update(extra)
            # the state every reply carries
            self._expire(now)
            out["now"] = int(now * 1000)
            out["me"] = {"name": name, "server": server, "label": LABELS.get(server)} if server else None
            out["online"] = sorted(
                ({"name": a["name"], "server": a["server"], "label": LABELS.get(a["server"])}
                 for k, a in self.apps.items()
                 if k != me and a.get("server") and now - a["seen"] <= ONLINE_TTL),
                key=lambda r: (r["server"] != server, r["name"].lower()))
            mine = self._active(me) or self._latest(me)
            invite = None
            if mine and mine["state"] == "invited" and mine["players"][1] == me:
                invite = {"id": mine["id"], "from": mine["names"][mine["players"][0]],
                          "distance": mine["distance"],
                          "expires_in": round(max(0.0, mine["created"] + INVITE_TTL - now), 1)}
            out["invite"] = invite
            out["match"] = self._view(mine, me, now)
            return out

    def _act_poll(self, body, me, app, now):
        m = self._active(me)
        if m and m["state"] == "staging":
            others = [k for k in m["players"] if k != me]
            if all(self.apps.get(k, {}).get("staged") for k in m["players"]) and others:
                m["state"] = "racing"
                m["go"] = now + TREE_LEAD
                m["results"] = {}
        return None

    def _act_challenge(self, body, me, app, now):
        if now - app["last_challenge"] < CHALLENGE_GAP:
            raise DragError("wait a moment before the next challenge")
        app["last_challenge"] = now
        if not app.get("server"):
            raise DragError("join a ChilledDVS EVO server first (it can take a minute before you show up)")
        target = norm(body.get("target"))
        other = self.apps.get(target)
        if not target or target == me or other is None or now - other["seen"] > ONLINE_TTL:
            raise DragError("that driver does not have the drag app open")
        if other.get("server") != app["server"]:
            raise DragError(other["name"] + " is not on your server")
        if self._active(me):
            raise DragError("you are already in a duel")
        if self._active(target):
            raise DragError(other["name"] + " is already in a duel")
        try:
            distance = int(body.get("distance") or 402)
        except (TypeError, ValueError):
            raise ValueError("distance")
        if distance not in DISTANCES:
            raise ValueError("distance")
        if len(self.matches) >= MAX_MATCHES:
            raise DragError("too many duels running, try again in a minute")
        mid = secrets.token_hex(6)
        self.matches[mid] = {"id": mid, "players": [me, target], "names": {me: app["name"], target: other["name"]},
                             "server": app["server"], "distance": distance, "state": "invited",
                             "created": now, "results": {}}
        return {"sent": True}

    def _act_respond(self, body, me, app, now):
        m = self.matches.get(str(body.get("match") or ""))
        if not m or m["state"] != "invited" or m["players"][1] != me:
            raise DragError("that challenge is gone")
        if body.get("accept"):
            if not app.get("server") or app["server"] != m["server"]:
                raise DragError("you have to be on the same server")
            m["state"] = "staging"
            m["stage_by"] = now + STAGE_TTL
            for k in m["players"]:
                if k in self.apps:
                    self.apps[k]["staged"] = False if k != me else bool(body.get("staged"))
        else:
            self._cancel(m, now, m["names"][me] + " declined")
        return None

    def _act_cancel(self, body, me, app, now):
        m = self._active(me)
        if not m:
            return None
        if m["state"] == "racing":
            m["results"].setdefault(me, {"reaction": None, "et": None, "trap": None,
                                         "false_start": False, "dnf": True})
            if len(m["results"]) == 2:
                self._decide(m, now)
        else:
            self._cancel(m, now, m["names"][me] + " cancelled")
        return None

    def _act_result(self, body, me, app, now):
        m = self.matches.get(str(body.get("match") or ""))
        if not m or me not in m["players"] or m["state"] != "racing":
            raise DragError("that duel is over")
        if me in m["results"]:
            return None
        false_start, dnf = bool(body.get("false_start")), bool(body.get("dnf"))
        reaction = _num(body, "reaction", int)
        key = "et_" + str(m["distance"])
        et = _num(body, key, int)
        trap = _num(body, "trap_" + str(m["distance"]))
        if not dnf and (et is None or reaction is None):
            raise ValueError("missing time")
        m["results"][me] = {"reaction": reaction, "et": None if dnf else et, "trap": trap,
                            "false_start": false_start, "dnf": dnf}
        if len(m["results"]) == 2:
            self._decide(m, now)
        return None

    def _act_run(self, body, me, app, now):
        if now - app["last_run"] < RUN_GAP:
            raise DragError("too many runs, slow down")
        app["last_run"] = now
        run = {k: _num(body, k, int) for k in ("et_402", "et_201", "t_60ft", "t_100", "t_200")}
        run["trap_402"] = _num(body, "trap_402")
        run["trap_201"] = _num(body, "trap_201")
        if run["et_402"] is None and run["et_201"] is None and run["t_100"] is None:
            raise ValueError("empty run")
        if run["et_402"] is not None and run["et_201"] is not None and run["et_201"] >= run["et_402"]:
            raise ValueError("1/8 slower than 1/4")
        if not app.get("server"):
            return {"saved": False, "why": "not on a ChilledDVS EVO server"}
        board = self._read()
        better = self._record_run(board, app["server"], me, app["name"], run, now)
        if better:
            self._write(board)
        p = board["servers"][app["server"]]["players"].get(me, {})
        return {"saved": True, "pb": better,
                "best": {"402": p.get("402", {}).get("et"), "201": p.get("201", {}).get("et"),
                         "t_100": p.get("best_t_100")}}

    # ── public board ────────────────────────────────────────────────────────────
    def board(self, server, hidden=lambda name: False):
        """What /api/drag-board serves for one server."""
        if server not in LABELS:
            server = "nords"
        with self.lock:
            d = self._read()
        s = d["servers"][server]
        players = [p for p in s["players"].values() if not hidden(p.get("name", ""))]

        def rows(dist):
            out = [{"name": p["name"], "et": p[dist]["et"], "trap": p[dist].get("trap"), "ts": p[dist].get("ts"),
                    "t_60ft": p[dist].get("t_60ft"), "t_100": p.get("best_t_100"),
                    "wins": p.get("wins", 0), "losses": p.get("losses", 0)}
                   for p in players if p.get(dist)]
            return sorted(out, key=lambda r: r["et"])[:50]

        duels = [x for x in s["duels"] if not any(hidden(dr.get("name", "")) for dr in x.get("drivers", []))]
        return {"server": server, "label": LABELS[server], "quarter": rows("402"), "eighth": rows("201"),
                "duels": duels[:KEEP_DUELS]}
