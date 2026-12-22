"""Is this car on a ChilledDVS server? (app 7.1.1)

Jobs only pay on the ChilledDVS Eifel free roam; the career checks that in its own server log. On somebody else's Eifel
server the app used to look the same and the pay never came. This says it, and stops a job there before the drive.

What it knows: the drag relay's answers name the ChilledDVS server this driver is on (or none), and /api/evo-status
carries "who": when home last read who is on (ts) and how many names it found on the Nords (nords). No answer, an old
list or a count that does not add up = unknown, and unknown never says or stops anything."""
import calendar
import json
import re
import threading
import time
import urllib.request

import evo_i18n

TEXT = "GPS works here. Jobs only pay on ChilledDVS"
NO_JOB = "jobs only pay on the ChilledDVS server: join it first"
NO_COURSE = "the licence course only counts on the ChilledDVS server: join it first"
evo_i18n.add({
    TEXT: "El GPS funciona aqu\u00ed. Los trabajos solo pagan en ChilledDVS",
    "Jobs only pay on the ChilledDVS server: join it first":
        "Los trabajos solo pagan en el servidor ChilledDVS: entra primero",
    "The licence course only counts on the ChilledDVS server: join it first":
        "El curso del carn\u00e9 solo cuenta en el servidor ChilledDVS: entra primero",
})
ASK_S = 40.0            # the status is asked this often, only while the relay does not know the car
FRESH_S = 15.0          # a relay answer older than this says nothing
LIST_MAX_S = 180.0      # home's list older than this says nothing
JOIN_S = 45.0           # a list made this soon after the car showed up may miss it
NEED = 2                # this many different lists without the driver


def norm(name):
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def judge(status, server_now):
    """ts of a list that can be trusted about the Nords, else None."""
    try:
        who = status["who"]
        ts, named = float(who["ts"]), who["nords"]
        nords = next(s for s in status["servers"] if s.get("key") == "nords")
        if type(named) is int and nords.get("clients") == named and -30 <= server_now - ts <= LIST_MAX_S:
            return ts
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
        pass
    return None


class Where:
    def __init__(self, net, url="https://chilleddvs.com/api/evo-status", clock=time.time, fetch=None):
        self.net, self.url, self.clock = net, url, clock          # net: the drag relay's DragNet
        self.fetch = fetch or self._ask
        self.answers = []                                          # (status, server clock - this clock)
        self.ours = None                                           # True, False (elsewhere) or None (unknown)
        self.reset()

    def reset(self):
        self.since, self.asked, self.lists, self.answers = None, -1e9, set(), []
        self.ours = None

    def _ask(self):
        threading.Thread(target=self._get, daemon=True, name="where").start()

    def _get(self):
        try:
            req = urllib.request.Request(self.url, headers={"User-Agent": "ChilledDVS-EVO-app"})
            with urllib.request.urlopen(req, timeout=8) as r:
                m = re.match(r"\w+, (\d+ \w+ \d+ [\d:]+) GMT", r.headers.get("Date") or "")
                now = calendar.timegm(time.strptime(m.group(1), "%d %b %Y %H:%M:%S"))
                self.answers.append((json.loads(r.read(65536).decode()), now - self.clock()))
        except Exception:                      # no answer = unknown
            pass

    def _server(self, now):
        """(known, server key or None) from the relay's last answer."""
        st = self.net.snapshot()
        if not isinstance(st, dict) or not isinstance(st.get("now"), (int, float)) or "me" not in st \
                or abs(now - self.net.server_to_local(st["now"])) > FRESH_S:
            return False, None
        return True, (st["me"] or {}).get("server")

    def tick(self, now, driving):
        """driving: the game is live on an online Eifel. -> ours"""
        known, server = self._server(now) if driving else (False, None)
        if server:
            self.reset()
            self.ours = True
            return True
        if not known:
            if self.since is not None or self.ours is not None:
                self.reset()
            return None
        if self.since is None or self.ours:
            self.reset()
            self.since = now
        while self.answers:
            status, off = self.answers.pop(0)
            ts = judge(status, now + off)
            if ts is None:
                self.lists.clear()
                self.ours = None
            elif ts - off >= self.since + JOIN_S:
                self.lists.add(ts)
                if len(self.lists) >= NEED:
                    self.ours = False
        if now - self.asked >= ASK_S:
            self.asked = now
            self.fetch()
        return self.ours
