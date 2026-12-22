"""ChilledDVS AC Evo 0.10 free roam (Eifel) activity boards -> Discord webhook + JSON (2026-12-09).

The EVO server has no plugin API and writes no result files for free-roam activities, but its log tells the
whole story (serverConfig\\nssm-service.log):
  [C:14|G:0] [FreeRoamRemote][FreeRoamActivityCommand_START:FreeRoamActivity_TIMEATTACK][Lobby: 0 Activity: 6831132587020722815]
  [C:14|G:0] [FreeRoamRemote] setConnectionGroup: new group: 1               <- the activity's session (a race: the lobby)
  [C:14|G:0] [ServerVehicleSystem][<carId>] setCarConnectionGroupId 1        <- links client C:14 to its car
  [TimelineMessage] Split completed for car <carId>: (3136255 ms, splitindex 0)   <- lights out (start)
  [TimelineMessage] Split completed for car <carId>: (11264 ms, splitindex 1)     <- lights out -> 1st checkpoint
  New lap carId <carId>: 01:49.242                                           <- the finished run
  [C:14|G:1] [FreeRoamRemote] Participant stage ParticipantStage_ACTIVE -> ParticipantStage_RESULTS   <- finished
  [C:14|G:1] [FreeRoamRemote][FreeRoamActivityCommand_EXIT:...]
  Car [<carId>] #0 for driver <name> [<steamid>]                             <- carId -> driver (once per join)

Boards (one pass over the log, then only the bytes the server added since the last minute):
  * runs:   best finished run per driver per activity (time attacks, solo races) -> Discord + JSON, as before;
  * launch: best "lights out -> first checkpoint" per driver per activity (2026-12-15, JSON/website only);
  * races:  a Race activity two or more drivers started together; places by finish time, a driver that left
            or never finished is DNF; wins/losses per driver (2026-12-15, JSON/website only).
            A race is only recorded once somebody finished it.

Career (2026-12-15): every run/race event also goes to evo_career.py (money + XP per Steam ID, own journal and
export career_board.json). The Steam ID is read from the join line and kept per car id (state "driver_ids", home only).

Usage:  python freeroam_board.py [--dry] [--watch 60] [--reset]
Config: config.json next to this file (webhook_url, server_label) + optional "activity_names": {"<activity id>": "name"}.
        6.1 (2026-12-20): merged with route_names.json and the names evo_career learned from the start/finish
        teleports (activity_names_auto.json) through evo_career.route_names_map; config.json's names win.
State:  freeroam_state.json (processed signatures, boards, launch, races, log offset, Discord message id).
Export: freeroam_board.json (no steam ids) for the website push.
Health: freeroam_health.json (2026-12-17, R35; home only, no names or ids): is the parser still hearing the server?
        Client-minutes (a client with a [C:n] line in a minute of the log) since the last run / launch / race, the raw
        lap / split / activity-start lines in that time, totals, and the last error the boards swallowed (career,
        Discord, the whole scan). 30 client-minutes without one event -> "silent": true and ONE console line (the
        service log), until events come again. An EVO update that changes the log lines shows up here first.
        2026-12-20 (6.2, packs 5.9): car_lines / car_lines_new_shape (counts and times only: does EVO log the car
        again?), and mods / shared_errors of evo_career's last recompute in this process (K49)."""
import datetime
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8")   # emoji in --dry output on a cp1252 console
except Exception:  # noqa: BLE001
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
STATE = os.path.join(HERE, "freeroam_state.json")
EXPORT = os.path.join(HERE, "freeroam_board.json")
HEALTH = os.path.join(HERE, "freeroam_health.json")
SILENT_CLIENT_MIN = 30          # canary (R35): this many client-minutes without one run, launch or race -> "silent"

_TS = r"\[([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:.]+)\]"
_AT = r"^" + _TS + r"(?: \[[^\]]*\])*? "      # -- abuse -- only the line's own [tags] before the message, never a driver's name
NOT_EVENTS = {"GARAGE"}       # 2026-12-20: free-roam "activities" that are no event on closed roads (the garage menu)
_CMD_RE = re.compile(_AT + r"\[C:(\d+)\|G:\d+\] \[FreeRoamRemote\]\[FreeRoamActivityCommand_(CREATE|JOIN|START|RESTART|EXIT):FreeRoamActivity_(\w+)\]\[Lobby:\s*\d+ Activity:\s*(\d+)\]")
_CGRP_RE = re.compile(_AT + r"\[C:(\d+)\|G:\d+\] \[FreeRoamRemote\] setConnectionGroup: new group: (\d+)")
_GRP_RE = re.compile(_AT + r"\[C:(\d+)\|G:\d+\] \[ServerVehicleSystem\]\[(\S+)\] setCarConnectionGroupId (\d+)")
_STAGE_RE = re.compile(_AT + r"\[C:(\d+)\|G:\d+\] \[FreeRoamRemote\] Participant stage ParticipantStage_(\w+) -> ParticipantStage_(\w+)")
_SPLIT_RE = re.compile(_AT + r"Split completed for car (\S+): \((\d+) ms, splitindex (\d+)\)")
_LAP_RE = re.compile(_AT + r"New lap carId (\S+):\s*([0-9:.]+)")
# -- abuse --
# The driver's own name stands before the Steam ID and may hold anything: only the bracket at the line's end is the ID,
# and only the server's own "Car [" (right after the line's tags) starts one.
_CAR_RE = re.compile(r"^(?:\[[^\]]*\] )*Car \[(\S+)\] #\d+ for driver (.+) \[([0-9]+)\]\s*$")
_BUILD_RE = re.compile(r"^(?:\[[^\]]*\] )*Build release")                     # the server's own start line
try:
    import evo_abuse
except Exception:                       # an install without the module: names as before
    evo_abuse = None


def _show(name):
    return evo_abuse.md(name) if evo_abuse else name
# -- abuse --
_GONE_RE = re.compile(_AT + r"(?:Client (\d+) closed the connection|Removing dead connection (\d+))")
_CL_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})[^\]]*\].*?\[C:(\d+)\|G:")   # canary: (log minute, client id)
# -- packs (D6) --
# 2026-12-20 (6.2) packs 5.9 (PK-BOARD, core): the car_lines health counter. 0.9 logged the car of every join
# ("RequestPlayerCar preset_..." / "... connected (true) on car ..."); 0.10 logs none. Counts only, never an id.
_CAR_REQ_RE = re.compile(r"RequestPlayerCar (\S+)")
_CAR_ID_RE = re.compile(r"^[A-Za-z0-9_]{1,60}$")
_CAR_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_CAR_SKIP = ("was rejected", "incorrect car content", "Allowed Cars:")    # refusals and the start-up print
_PRESETS = {"path": None, "mtime": None, "names": None, "hint": None}


def presets_of(log_path):
    """The preset names in the EVO server's own cars.json (dirname(dirname(log_path))\\cars.json, {"cars": [{"name":
    ...}]}), re-read when its mtime changes -> frozenset, or None without a readable file."""
    if not log_path:
        return None
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(log_path))), "cars.json")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        _PRESETS.update(path=path, mtime=None, names=None, hint=None)
        return None
    if _PRESETS["path"] == path and _PRESETS["mtime"] == mt:
        return _PRESETS["names"]
    try:
        with open(path, encoding="utf-8-sig") as f:
            doc = json.load(f)
        rows = doc.get("cars") if isinstance(doc, dict) else None
        names = frozenset(str(r["name"]) for r in rows or () if isinstance(r, dict) and isinstance(r.get("name"), str)
                          and _CAR_ID_RE.match(r["name"]))
    except (OSError, ValueError):
        names = None
    hint = "_mech_" if names and all("_mech_" in n for n in names) else None   # a cheap test before the token split
    _PRESETS.update(path=path, mtime=mt, names=names, hint=hint)
    return names
# -- packs (D6) --
_URL_RE = re.compile(r"\w+://\S+")
KIND_NAMES = {"TIMEATTACK": "Time Attack", "SPRINT": "Sprint", "DRIFT": "Drift", "CHECKPOINT": "Checkpoint", "RACE": "Race"}
NO_SPLITS = {"GARAGE", "FREE_DRIVE", "NAVIGATION"}   # activities that are not a timed route
LAUNCH_MS = (1000, 180000)       # a "lights out -> 1st checkpoint" outside this is not a launch
RACE_IDLE_S = 20 * 60            # a race nobody touched for this long is closed with what it has
KEEP_RACES = 50
MAX_DRIVERS = 5000
CHUNK = 8 << 20


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def cfg():
    c = load_json(CONFIG, {})
    if not c.get("webhook_url"):
        sys.exit("config.json missing webhook_url")
    c.setdefault("server_label", "ChilledDvs - Nords Free Roam")
    c.setdefault("top_n", 10)
    c.setdefault("activity_names", {})
    if not c.get("log_path"):
        c["log_path"] = os.path.join(os.path.dirname(HERE), "Assetto Corsa EVO Dedicated Server", "serverConfig", "nssm-service.log")
    return c


def parse_time(s):
    m = re.match(r"^(\d+):(\d{1,2})\.(\d{1,3})$", s.strip())
    if not m:
        return None
    ms = int(m.group(1)) * 60000 + int(m.group(2)) * 1000 + int(m.group(3).ljust(3, "0")[:3])
    return ms if 3000 < ms < 3600000 else None


def fmt(ms):
    m, rem = divmod(int(ms), 60000)
    s, mm = divmod(rem, 1000)
    return f"{m}:{s:02d}.{mm:03d}"


def fmt_s(ms):
    """Launch times: 11.264 s (a minute or more falls back to m:ss.mmm)."""
    return fmt(ms) if ms >= 60000 else f"{ms / 1000:.3f} s"


def _epoch(ts):
    try:
        return datetime.datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return 0.0


def activity_name(c, kind, aid):
    return c["activity_names"].get(aid) or f'{KIND_NAMES.get(kind, kind.title())} #{aid[-4:]}'


def merged_names(names):
    """6.1 (2026-12-20): config.json activity_names > route_names.json > the names evo_career learned
    (evo_career.route_names_map); the config's own names with an older evo_career.py or when a file is unreadable."""
    try:
        import evo_career
        merge = getattr(evo_career, "route_names_map", None)
        if merge:
            return merge(names)
    except Exception as ex:                                 # noqa: BLE001 - names are cosmetic: the boards go on
        print("route names unreadable:", repr(ex))
    return names


def names_sig(names):
    rows = sorted((str(k), str(v)) for k, v in (names or {}).items() if v)
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


class LogFollower:
    """Reads a growing log from a byte offset: whole lines only (a half-written last line waits for the next
    read), streamed in chunks so a 500 MB log never sits in memory. A log that shrank starts over at 0."""

    def __init__(self, path, offset=0):
        self.path, self.offset = path, int(offset or 0)

    def lines(self):
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return
        if size < self.offset:
            self.offset = 0
        if size == self.offset:
            return
        with open(self.path, "rb") as f:
            f.seek(self.offset)
            rest = b""
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    break
                buf = rest + chunk
                cut = buf.rfind(b"\n")
                if cut < 0:
                    rest = buf
                    continue
                body, rest = buf[:cut + 1], buf[cut + 1:]
                for raw in body.split(b"\n")[:-1]:
                    yield raw.replace(b"\x00", b"").decode("utf-8", "replace").rstrip("\r")
                self.offset += len(body)


class Tracker:
    """Line-by-line state machine over the server log. feed() every line in order; take() returns the events
    seen since the last take(): run / launch / race dicts. Clients, cars and open races live in memory only."""

    def __init__(self, drivers=None, log=None, sids=None):
        self.drivers = dict(drivers or {})
        self.sids = dict(sids or {})          # car id -> Steam ID (career; never exported)
        self.log = log or (lambda msg: None)
        self.out = []
        self.reset()

    def reset(self):
        self.clients = {}       # client id -> {"kind", "aid", "group", "car"}
        self.car_client = {}    # car id -> client id
        self.attempt = {}       # car id -> {"n": splits done, "cum": ms since lights out}
        self.races = {}         # (activity id, group) -> race
        self.group_race = {}    # group -> (activity id, group) of an open race

    def take(self):
        out, self.out = self.out, []
        return out

    # ---- line dispatch (cheap substring tests first: most of the log is traffic and backend chatter) ----
    def feed(self, line):
        # -- abuse --
        if "for driver " in line:
            m = _CAR_RE.search(line)
            if m:
                self._remember(m.group(1), m.group(2).strip(), m.group(3))
            return
        # -- abuse --
        if "Build release" in line and _BUILD_RE.search(line):                     # the EVO server restarted: nobody is in anything any more
            ts = line[1:24] if line.startswith("[") else ""
            for key in list(self.races):
                self._close_race(key, ts)
            for st in list(self.clients.values()):
                self._activity_done(st, ts)
            self.reset()
        elif "FreeRoamActivityCommand_" in line:
            m = _CMD_RE.search(line)
            if m:
                self._command(*m.groups())
        elif "setConnectionGroup: new group" in line:
            m = _CGRP_RE.search(line)
            if m:
                self._client_group(*m.groups())
        elif "setCarConnectionGroupId" in line:
            m = _GRP_RE.search(line)
            if m:
                self._car_group(*m.groups())
        elif "Participant stage" in line:
            m = _STAGE_RE.search(line)
            if m:
                self._stage(*m.groups())
        elif "Split completed for car" in line:
            m = _SPLIT_RE.search(line)
            if m:
                self._split(*m.groups())
        elif "New lap carId" in line:
            m = _LAP_RE.search(line)
            if m:
                self._lap(*m.groups())
        elif "closed the connection" in line or "Removing dead connection" in line:
            m = _GONE_RE.search(line)
            if m:
                self._leave(m.group(2) or m.group(3), m.group(1))

    def _remember(self, car, name, sid=None):
        self.drivers.pop(car, None)
        self.drivers[car] = name
        if sid:
            self.sids.pop(car, None)
            self.sids[car] = sid
        for d in (self.drivers, self.sids):
            if len(d) > MAX_DRIVERS:
                for k in list(d)[:MAX_DRIVERS // 5]:
                    del d[k]

    def _command(self, ts, cl, cmd, kind, aid):
        if cmd == "EXIT":
            self._leave(cl, ts)
            return
        st = self.clients.get(cl)
        if st is None or st["aid"] != aid or st["kind"] != kind:
            car = st["car"] if st else None
            if st:
                self._leave(cl, ts)
            st = self.clients[cl] = {"kind": kind, "aid": aid, "group": "0", "car": car, "since": ts}
            if car:
                self.car_client[car] = cl
        if cmd == "RESTART" and st["car"]:
            self.attempt.pop(st["car"], None)
        self._expire(ts)

    def _adopt(self, cl, group):
        """A client that lands in an open race's group without a command line we know (a joiner)."""
        key = self.group_race.get(group)
        if key is None:
            return None
        st = self.clients[cl] = {"kind": "RACE", "aid": key[0], "group": group, "car": None}
        return st

    def _client_group(self, ts, cl, group):
        st = self.clients.get(cl)
        if group == "0":
            if st:
                self._race_leave(st, ts)
                st["group"] = "0"
            return
        if st is None:
            st = self._adopt(cl, group)
            if st is None:
                return
            st.setdefault("since", ts)
        if st["group"] != group:
            self._race_leave(st, ts)
            st["group"] = group
        self._race_join(cl, st, ts)

    def _car_group(self, ts, cl, car, group):
        if group == "0":
            return
        st = self.clients.get(cl) or self._adopt(cl, group)
        if st is None:
            return
        st.setdefault("since", ts)
        if st["car"] and st["car"] != car:
            self.car_client.pop(st["car"], None)
        st["car"] = car
        self.car_client[car] = cl
        if st["group"] == "0":
            st["group"] = group
        self._race_join(cl, st, ts)

    def _stage(self, ts, cl, old, new):
        if new != "RESULTS":
            return
        st = self.clients.get(cl)
        mem = self._member(st)
        if mem and mem["fin"] is None and mem["started"] and mem["splits"]:
            mem["fin"] = mem["cum"]                   # finished but no "New lap" line: the sum of its splits
            mem["fin_ts"] = ts
            self._maybe_close(self._race_key(st), ts)

    def _split(self, ts, car, ms, idx):
        cl = self.car_client.get(car)
        st = self.clients.get(cl) if cl else None
        if not st or st["kind"] in NO_SPLITS:
            return
        ms, idx = int(ms), int(idx)
        mem = self._member(st)
        if idx == 0:                                    # lights out: a new attempt
            self.attempt[car] = {"n": 0, "cum": 0}
            if mem:
                mem.update(started=True, splits=0, cum=0, fin=None, fin_ts=None)
                self._touch(st, ts)
            return
        a = self.attempt.get(car)
        if a is None:                                   # no start seen (joined the log mid-run): not a standing start
            return
        a["n"], a["cum"] = idx, a["cum"] + ms
        if mem:
            mem["splits"], mem["cum"], mem["last"] = idx, mem["cum"] + ms, ts
            self._touch(st, ts)
        if idx == 1 and LAUNCH_MS[0] <= ms <= LAUNCH_MS[1] and self.drivers.get(car):
            self.out.append({"type": "launch", "sig": f"{ts}|{car}|L{ms}", "ts": ts[:19], "kind": st["kind"],
                             "aid": st["aid"], "driver": self.drivers[car], "sid": self.sids.get(car), "ms": ms})

    def _lap(self, ts, car, t):
        cl = self.car_client.get(car)
        st = self.clients.get(cl) if cl else None
        ms = parse_time(t)
        if st and ms and self.drivers.get(car):
            self.out.append({"type": "run", "sig": f"{ts}|{car}|{t}", "ts": ts[:19], "kind": st["kind"], "aid": st["aid"],
                             "driver": self.drivers[car], "sid": self.sids.get(car), "car": "", "ms": ms})   # 0.10 no longer logs the car model at join
        self.attempt.pop(car, None)
        mem = self._member(st)
        if mem and ms:
            mem["fin"], mem["fin_ts"] = ms, ts
            self._maybe_close(self._race_key(st), ts)

    def _leave(self, cl, ts):
        st = self.clients.pop(cl, None)
        if not st:
            return
        self._activity_done(st, ts)
        self._race_leave(st, ts)
        if st["car"]:
            self.car_client.pop(st["car"], None)
            self.attempt.pop(st["car"], None)

    def _activity_done(self, st, ts):
        """2026-12-20 roleplay (a tester): an EVO event closes the roads (no traffic): who was in one, from when to
        when, goes to the career ("activity"), which voids speed-camera fines inside it. Only with a known Steam ID."""
        car, since = st.get("car"), str(st.get("since") or "")
        sid = self.sids.get(car) if car else None
        if not sid or len(since) < 19 or len(str(ts or "")) < 19 or st.get("kind") in NOT_EVENTS:
            return
        self.out.append({"type": "activity", "sig": f"act|{since[:19]}|{car}|{st.get('aid')}", "ts": since[:19],
                         "end": str(ts)[:19], "sid": sid, "driver": self.drivers.get(car, ""), "kind": st.get("kind"),
                         "aid": st.get("aid")})

    # ---- races ----
    @staticmethod
    def _race_key(st):
        return (st["aid"], st["group"]) if st and st["kind"] == "RACE" and st["group"] != "0" else None

    def _member(self, st):
        key = self._race_key(st)
        race = self.races.get(key) if key else None
        return race["members"].get(st["car"]) if race and st["car"] else None

    def _touch(self, st, ts):
        race = self.races.get(self._race_key(st))
        if race:
            race["last"] = ts

    def _race_join(self, cl, st, ts):
        key = self._race_key(st)
        if key is None:
            return
        race = self.races.get(key)
        if race is None:
            race = self.races[key] = {"aid": key[0], "group": key[1], "opened": ts, "last": ts, "members": {}}
            self.group_race[key[1]] = key
        race["last"] = ts
        if st["car"] and st["car"] not in race["members"]:
            race["members"][st["car"]] = {"cl": cl, "started": False, "splits": 0, "cum": 0, "last": None,
                                          "fin": None, "fin_ts": None, "left": False}

    def _race_leave(self, st, ts):
        key = self._race_key(st)
        race = self.races.get(key) if key else None
        if not race:
            return
        mem = race["members"].get(st["car"]) if st["car"] else None
        if mem:
            mem["left"] = True
        self._maybe_close(key, ts)

    def _maybe_close(self, key, ts):
        race = self.races.get(key) if key else None
        if race and race["members"] and all(m["left"] or m["fin"] is not None for m in race["members"].values()):
            self._close_race(key, ts)

    def _expire(self, ts):
        now = _epoch(ts)
        for key in [k for k, r in self.races.items() if now - _epoch(r["last"]) > RACE_IDLE_S]:
            self._close_race(key, ts)

    def _close_race(self, key, ts):
        race = self.races.pop(key, None)
        if self.group_race.get(key[1]) == key:
            del self.group_race[key[1]]
        if not race:
            return
        started = {car: m for car, m in race["members"].items() if m["started"]}
        name_of = lambda car: self.drivers.get(car) or "Unknown driver"   # noqa: E731
        if len(started) < 2 or not any(m["fin"] is not None for m in started.values()):
            self.log(f"race #{key[0][-4:]} closed without a result: {len(started)} started, "
                     f"{sum(m['fin'] is not None for m in started.values())} finished")
            return
        fin = sorted((m["fin"], car) for car, m in started.items() if m["fin"] is not None)
        dnf = sorted(((-m["splits"], m["last"] or "~", car) for car, m in started.items() if m["fin"] is None))
        players = [{"driver": name_of(car), "sid": self.sids.get(car), "pos": i + 1, "ms": ms, "splits": started[car]["splits"],
                    "status": "finished"} for i, (ms, car) in enumerate(fin)]
        players += [{"driver": name_of(car), "sid": self.sids.get(car), "pos": len(fin) + i + 1, "ms": None, "splits": -neg,
                     "status": "dnf"} for i, (neg, _, car) in enumerate(dnf)]
        end = max([m["fin_ts"] for m in started.values() if m["fin_ts"]] or [ts])
        self.out.append({"type": "race", "sig": f"{race['opened']}|R|{key[0]}|{key[1]}", "ts": end[:19], "kind": "RACE",
                         "aid": key[0], "players": players,
                         "margin": fin[1][0] - fin[0][0] if len(fin) > 1 else None})
        self.log(f"race #{key[0][-4:]}: {players[0]['driver']} won ({len(players)} drivers)")


class Canary:
    """One scan's view of the raw log for the health file (R35): which clients wrote a line in which minute of the log
    (log time, so a catch-up read counts the same as live), and how many lap / split / activity-start lines went by,
    whether or not the Tracker understood them. Cheap substring tests, like Tracker.feed."""

    def __init__(self, presets=None):
        self.pairs = set()
        self.raw = {"laps": 0, "splits": 0, "starts": 0}
        # -- packs (D6) -- 6.2: car lines in this read; new_shape stays None without the server's cars.json
        self.presets = presets
        self.hint = _PRESETS["hint"] if presets is not None and presets is _PRESETS["names"] else None
        self.cars = {"car_lines": 0, "car_lines_new_shape": None if presets is None else 0}

    def line(self, line):
        self.car_line(line)
        if "[C:" in line:
            m = _CL_RE.match(line)
            if m:
                self.pairs.add(m.groups())
        if "New lap carId" in line:
            self.raw["laps"] += 1
        elif "Split completed for car" in line:
            self.raw["splits"] += 1
        elif "FreeRoamActivityCommand_START" in line:
            self.raw["starts"] += 1

    def car_line(self, line):
        """packs 5.9: a 0.9-style car line -> car_lines; any other line with an exact preset name of the server's
        cars.json -> car_lines_new_shape. Refusals and "Allowed Cars:" count nowhere. Nothing of the line is kept."""
        if any(x in line for x in _CAR_SKIP):
            return
        if "RequestPlayerCar " in line:
            m = _CAR_REQ_RE.search(line)
            if m and _CAR_ID_RE.match(m.group(1)):
                self.cars["car_lines"] += 1
                return
        if "connected (true) on car" in line:
            self.cars["car_lines"] += 1
            return
        if self.presets and (self.hint is None or self.hint in line) and \
                any(tok in self.presets for tok in _CAR_TOKEN_RE.findall(line)):
            self.cars["car_lines_new_shape"] += 1


def _window(now):
    return {"since": now, "client_minutes": 0, "laps": 0, "splits": 0, "starts": 0}


def health_update(h, canary, events, now, log=None):
    """Fold one scan into the health dict (pure apart from `log` (print), which gets at most one line per change)."""
    log = log or print
    car_health(h, canary, now)          # 2026-12-20 (6.2) packs 5.9
    tot = h.setdefault("totals", {"runs": 0, "launches": 0, "races": 0})
    for e in events:
        k = {"launch": "launches", "race": "races"}.get(e.get("type", "run"), "runs")
        tot[k] = tot.get(k, 0) + 1
    h["scans"] = h.get("scans", 0) + 1
    h["updated"] = now
    w = h.get("since_event") if isinstance(h.get("since_event"), dict) else _window(now)
    if events:
        h["last_event"] = max(str(e.get("ts") or "") for e in events)[:19]
        if h.get("silent"):
            log(f"canary: runs again ({len(events)} new) after being silent since {h.get('silent_since')}")
        h["silent"], h["silent_since"] = False, None
        h["since_event"] = _window(now)
        return h
    w["client_minutes"] += len(canary.pairs)
    for k, v in canary.raw.items():
        w[k] = w.get(k, 0) + v
    h["since_event"] = w
    if not h.get("silent") and w["client_minutes"] >= SILENT_CLIENT_MIN:
        h["silent"], h["silent_since"] = True, now
        seen = w["laps"] or w["splits"]
        log(f"canary: SILENT: {w['client_minutes']} client-minutes since {w['since']} and not one run, launch or race; "
            f"the log had {w['laps']} lap, {w['splits']} split and {w['starts']} activity-start lines in that time"
            + (": the parser may no longer match the log (EVO update?)" if seen else ": nobody finished a route, or the log lines changed"))
    h.setdefault("silent", False)
    h.setdefault("silent_since", None)
    return h


# -- packs (D6) --
def car_health(h, canary, now):
    """2026-12-20 (6.2) packs 5.9: add this read's car-line counts (totals since the health file began) and stamp
    when one was last seen; car_lines_new_shape is null while the server's cars.json cannot be read."""
    cars = getattr(canary, "cars", None) or {"car_lines": 0, "car_lines_new_shape": None}
    n = cars.get("car_lines") or 0
    h["car_lines"] = _int0(h.get("car_lines")) + n
    if n or "car_lines_last_at" not in h:
        h["car_lines_last_at"] = now if n else h.get("car_lines_last_at")
    ns = cars.get("car_lines_new_shape")
    if ns is None:
        h["car_lines_new_shape"] = None
        h.setdefault("car_lines_new_shape_last_at", None)
    else:
        h["car_lines_new_shape"] = _int0(h.get("car_lines_new_shape")) + ns
        if ns or "car_lines_new_shape_last_at" not in h:
            h["car_lines_new_shape_last_at"] = now if ns else h.get("car_lines_new_shape_last_at")
    return h


def career_health(h, career):
    """2026-12-20 (6.2) K49: mods ({module: sha12}) and shared_errors of evo_career's last recompute in this process;
    an older engine or no recompute yet keeps what the file has ({} and 0 the first time)."""
    last = getattr(career, "LAST_HEALTH", None) if career is not None else None
    if isinstance(last, dict):
        h["mods"] = {str(k): str(v)[:12] for k, v in sorted((last.get("mods") or {}).items())}
        h["shared_errors"] = _int0(last.get("shared_errors"))
    else:
        h.setdefault("mods", {})
        h.setdefault("shared_errors", 0)
    return h


def _int0(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0
# -- packs (D6) --


def health_error(h, where, ex, now):
    """Remember an error the boards swallowed (without any URL: a webhook must never land in a file)."""
    h.setdefault("errors", {})
    h["errors"][where] = h["errors"].get(where, 0) + 1
    h["last_error"] = {"at": now, "where": where, "error": _URL_RE.sub("<url>", repr(ex))[:300]}
    return h


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def build(c, state, events):
    """Merge new events into state; returns True when the run boards (the Discord message) changed."""
    seen = set(state.get("processed", []))
    boards = state.setdefault("boards", {})
    launch = state.setdefault("launch", {})
    races = state.setdefault("races", [])
    racers = state.setdefault("racers", {})
    recent = state.setdefault("recent", [])
    changed = False
    for r in events:
        if r.get("type") == "activity":           # 2026-12-20: event intervals are for the career, not the boards
            continue
        if r["sig"] in seen:
            continue
        seen.add(r["sig"])
        key = f'{r["kind"]}:{r["aid"]}'
        kind = r.get("type", "run")
        if kind == "launch":
            b = launch.setdefault(key, {"kind": r["kind"], "aid": r["aid"], "best": {}, "count": 0})
            b["count"] += 1
            cur = b["best"].get(r["driver"])
            if cur is None or r["ms"] < cur["ms"]:
                b["best"][r["driver"]] = {"ms": r["ms"], "ts": r["ts"]}
            continue
        if kind == "race":
            races.append({k: r[k] for k in ("ts", "kind", "aid", "margin")})
            races[-1]["players"] = [{k: v for k, v in p.items() if k != "sid"} for p in r["players"]]   # no Steam IDs in state/export
            for p in r["players"]:
                s = racers.setdefault(p["driver"], {"wins": 0, "losses": 0, "races": 0, "last": ""})
                s["races"] += 1
                s["wins" if p["pos"] == 1 else "losses"] += 1
                s["last"] = max(s["last"], r["ts"])
            print(f'  RACE {activity_name(c, r["kind"], r["aid"])}: ' + ", ".join(
                f'{p["pos"]}. {p["driver"]} {fmt(p["ms"]) if p["ms"] else "DNF"}' for p in r["players"]))
            continue
        b = boards.setdefault(key, {"kind": r["kind"], "aid": r["aid"], "best": {}, "runs": 0})
        b["runs"] += 1
        cur = b["best"].get(r["driver"])
        if cur is None or r["ms"] < cur["ms"]:
            b["best"][r["driver"]] = {"ms": r["ms"], "car": r["car"], "ts": r["ts"]}
            print(f'  PB {activity_name(c, r["kind"], r["aid"])}: {r["driver"]} {fmt(r["ms"])} ({r["car"] or "?"})')
        recent.append({"ts": r["ts"], "kind": r["kind"], "aid": r["aid"], "driver": r["driver"], "car": r["car"], "ms": r["ms"]})
        changed = True
    del recent[:-12]
    del races[:-KEEP_RACES]
    if len(seen) > 20000:
        seen = set(sorted(seen)[-12000:])
    state["processed"] = sorted(seen)
    return changed


def embed(c, state):
    medals = {0: "\U0001F947", 1: "\U0001F948", 2: "\U0001F949"}
    fields = []
    for key, b in sorted(state.get("boards", {}).items(), key=lambda kv: -kv[1]["runs"])[:20]:
        rows = sorted(b["best"].items(), key=lambda kv: kv[1]["ms"])[: c["top_n"]]
        lines = [f'{medals.get(i, f"`{i+1:>2}`")} **{_show(d)}** — `{fmt(v["ms"])}`' + (f'  *{v["car"]}*' if v.get("car") else "")
                 for i, (d, v) in enumerate(rows)]
        fields.append({"name": f'{activity_name(c, b["kind"], b["aid"])} · {b["runs"]} run{"s" if b["runs"] != 1 else ""}',
                       "value": "\n".join(lines) or "_no runs yet_", "inline": False})
    recent = state.get("recent") or []
    if recent:
        fields.append({"name": "Latest runs", "inline": False,
                       "value": "\n".join(f'`{r["ts"][11:16]}` {_show(r["driver"])} — {activity_name(c, r["kind"], r["aid"])} `{fmt(r["ms"])}`'
                                          for r in reversed(recent[-6:]))})
    e = {"title": f"\U0001F5FA\uFE0F Eifel Free Roam Boards — {c['server_label']}",
            "description": "Best run per driver per activity, straight from the server. Drive an activity to appear.",
            "color": 0xE10600, "fields": fields or [{"name": "Nobody yet", "value": "_Drive a Time Attack, sprint or checkpoint activity._"}],
            "footer": {"text": "AC Evo free roam · updates within a minute of a finished run"}}
    return evo_abuse.fit(e) if evo_abuse else e          # -- abuse -- never past Discord's limits


def _req(url, method, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", "User-Agent": "ChilledDVS-freeroam-board"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.status, r.read().decode("utf-8", "replace")


def post_or_update(e, state, webhook):
    payload = {"embeds": [e], "username": "ChilledDVS Free Roam", "allowed_mentions": {"parse": []}}
    msg_id = state.get("message_id")
    if msg_id:
        try:
            _req(f"{webhook}/messages/{msg_id}", "PATCH", payload)
            return msg_id
        except urllib.error.HTTPError as ex:
            if ex.code != 404:
                raise
    status, body = _req(f"{webhook}?wait=true", "POST", payload)
    return json.loads(body).get("id")


def export_doc(c, state):
    """The website's view: run boards (+ launch rows per activity), recent races and the race table."""
    boards, launch = state.get("boards", {}), state.get("launch", {})
    out = []
    for key in set(boards) | set(launch):
        b, lb = boards.get(key) or {}, launch.get(key) or {}
        kind, aid = (b or lb)["kind"], (b or lb)["aid"]
        rows = sorted((b.get("best") or {}).items(), key=lambda kv: kv[1]["ms"])
        lrows = sorted((lb.get("best") or {}).items(), key=lambda kv: kv[1]["ms"])
        out.append({"id": aid, "kind": kind, "name": activity_name(c, kind, aid), "runs": b.get("runs", 0),
                    "rows": [{"pos": i + 1, "driver": d, "time": fmt(v["ms"]), "ms": v["ms"], "car": v.get("car", ""), "at": v.get("ts")}
                             for i, (d, v) in enumerate(rows)],
                    "launches": lb.get("count", 0),
                    "launch": [{"pos": i + 1, "driver": d, "time": fmt_s(v["ms"]), "ms": v["ms"], "at": v.get("ts"),
                                **({"car": v["car"]} if v.get("car") else {})}            # routes: only when known
                               for i, (d, v) in enumerate(lrows)]})
    out.sort(key=lambda x: (-x["runs"], -x["launches"], x["name"]))
    races = [{"at": r["ts"], "id": r["aid"], "name": activity_name(c, r["kind"], r["aid"]),
              "winner": r["players"][0]["driver"], "margin": r.get("margin"),
              "players": [dict(p, time=fmt(p["ms"]) if p.get("ms") else "DNF") for p in r["players"]]}
             for r in reversed(state.get("races") or [])]
    racers = sorted(({"driver": d, **s} for d, s in (state.get("racers") or {}).items()),
                    key=lambda x: (-x["wins"], x["losses"], x["driver"].lower()))
    return {"updated": time.strftime("%Y-%m-%dT%H:%M:%S"), "server": c["server_label"], "boards": out,
            "recent": [dict(r, time=fmt(r["ms"]), name=activity_name(c, r["kind"], r["aid"])) for r in reversed(state.get("recent") or [])],
            "races": races, "racers": racers}


def export(c, state):
    save_json(EXPORT, export_doc(c, state))


_FOLLOWER = None
_TRACKER = None


def run(dry=False):
    global _FOLLOWER, _TRACKER
    c = cfg()
    hand = c["activity_names"]                              # config.json's own names (merged again after the career)
    c["activity_names"] = merged_names(hand)                # 6.1: + route_names.json + the learned names
    state = load_json(STATE, {"processed": [], "boards": {}, "recent": [], "message_id": None})
    if _FOLLOWER is None or _FOLLOWER.path != c["log_path"]:
        _FOLLOWER = LogFollower(c["log_path"], state.get("log_offset", 0))
        _TRACKER = Tracker(state.get("drivers"), log=lambda m: print("  " + m), sids=state.get("driver_ids"))
    t0, start = time.time(), _FOLLOWER.offset
    canary, health = Canary(presets_of(c.get("log_path"))), load_json(HEALTH, {})    # 6.2: + the car lines
    for line in _FOLLOWER.lines():
        _TRACKER.feed(line)
        canary.line(line)
    events = _TRACKER.take()
    acts = [e for e in events if e.get("type") == "activity"]          # 2026-12-20: for the career only
    events = [e for e in events if e.get("type") != "activity"]
    changed = build(c, state, events)
    career = None
    try:                                                    # 2026-12-15: EVO career (its own journal + export)
        import evo_career
        career = evo_career
        evo_career.update(events + acts, names=c.get("activity_names"), server=c["server_label"], log=lambda m: print("  " + m))
    except Exception as ex:                                 # noqa: BLE001 - the boards must keep running
        print("career error:", repr(ex))
        health_error(health, "career", ex, _now())          # R35: no longer only in the console
    # -- routes --
    try:                                                    # 2026-12-22: the car on the boards, the admin's route list
        import evo_routes
        evo_routes.registry(state, events + acts, NOT_EVENTS | NO_SPLITS)
        if hasattr(career, "LEDGER") and evo_routes.fill_cars(state, events, career, time.time()):
            changed = True
    except Exception as ex:                                 # noqa: BLE001 - extras: the boards must keep running
        print("routes error:", repr(ex))
        health_error(health, "routes", ex, _now())
    # -- routes --
    career_health(health, career)                           # 2026-12-20 (6.2) K49
    c["activity_names"] = merged_names(hand)                # 6.1 review (2026-12-20): names this update() learned
    state["log_offset"] = _FOLLOWER.offset                  # reach the boards and Discord now, not a scan later
    state["drivers"] = _TRACKER.drivers
    state["driver_ids"] = _TRACKER.sids
    export(c, state)
    read_mb = (_FOLLOWER.offset - start) / 1e6
    print(f'boards: {len(state["boards"])}, runs seen: {len(state["processed"])}, races: {len(state.get("races") or [])}'
          + (f", read {read_mb:.1f} MB in {time.time() - t0:.1f}s" if read_mb >= 1 else "") + (" (changed)" if changed else ""))
    if dry:
        print(json.dumps(embed(c, state), indent=2, ensure_ascii=False))
    elif changed or not state.get("message_id") or state.get("names_sig") != names_sig(c["activity_names"]) \
            or state.get("discord_retry"):
        # 6.1: a route got its name -> the message shows it. 6.1 review (2026-12-20): names_sig only once Discord
        # has the message, and a failed post (HTTP error, network, timeout) is tried again on the next scan; the
        # state (offset, boards) is saved either way, so a Discord outage never loses runs from the boards
        sig = names_sig(c["activity_names"])
        try:
            state["message_id"] = post_or_update(embed(c, state), state, c["webhook_url"])
            state["names_sig"] = sig
            state.pop("discord_retry", None)
            print("posted/updated Discord message:", state["message_id"])
        except urllib.error.HTTPError as ex:
            state["discord_retry"] = True
            try:                                            # 2026-12-20 (6.1 r3): reading the error body can fail
                body = ex.read().decode("utf-8", "replace")[:200]     # too (the run's state must still be saved)
            except (OSError, ValueError, http.client.HTTPException):
                body = ""
            print("Discord post failed:", ex.code, _URL_RE.sub("<url>", body))
            health_error(health, "discord", ex, _now())
        except (OSError, ValueError, http.client.HTTPException) as ex:     # URLError, timeout; a reply that is no
            state["discord_retry"] = True                   # JSON; 2026-12-20 (6.1 r3): a broken HTTP reply
            print("Discord post failed:", _URL_RE.sub("<url>", repr(ex))[:200])     # (IncompleteRead, BadStatusLine)
            health_error(health, "discord", ex, _now())
    save_json(STATE, state)
    health_update(health, canary, events, _now())
    health.update(log_offset=_FOLLOWER.offset, log_mb_read=round((_FOLLOWER.offset - start) / 1e6, 1))
    try:
        save_json(HEALTH, health)
    except OSError as ex:
        print("health file not written:", repr(ex))
    return changed


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--reset" in args and os.path.exists(STATE):
        os.remove(STATE)
    if "--watch" in args:
        every = int(args[args.index("--watch") + 1]) if len(args) > args.index("--watch") + 1 else 60
        fuel_state = {}
        while True:
            try:
                import evo_fuelprice              # 2026-12-20 roleplay: real fuel prices (nothing without a key)
                evo_fuelprice.board_tick(fuel_state, HERE)
            except Exception:                     # noqa: BLE001 - missing / broken module: the boards go on
                pass
            try:
                run()
            except Exception as ex:               # noqa: BLE001 - keep the watcher alive
                print("error:", repr(ex))
                try:                              # R35: the health file shows a scan that keeps failing
                    save_json(HEALTH, health_error(load_json(HEALTH, {}), "scan", ex, _now()))
                except Exception:                 # noqa: BLE001
                    pass
            time.sleep(every)
    else:
        run(dry="--dry" in args)
