"""ChilledDVS EVO Career: playing together (2026-12-22): quick messages, a short chat, roadside help, best-car votes and
sending money.

Two halves in one stdlib module, nothing imported from the other modules:
  Hub          the website's side. Fed by the position posts of POST /api/evo-app/pos ("soc" in the body, "soc" in the
               answer), so there is no new route, port or push. Everything lives in memory: a message is gone after
               MSG_KEEP_S, a vote after its result, a call for help after CALL_S. Only a REPORTED chat message goes to a
               file (REPORT_DAYS days), with who said it, so the owner can look:
                   python evo_social.py reports <evo_social_reports.json>
  money rules  the engine's side (evo_career loads this file by path, like evo_police2): check_send / check_help decide
               the amounts once and store them in the ledger entry, fold() only books what the entry says. So a later
               change of a number never changes money already moved.

What a "soc" block looks like (the app -> the site), every key optional but v:
  {"v": 1, "mode": "quick" | "chat", "ack": <last event id>, "ops": [{"k": <8-16 hex>, "op": ...}, ...]}
  ops: say {to: near|crew, q: <phrase id>} or {to, text}; report {id, why}; help_call, help_stop; help_go {id},
       help_leave; vote_start, vote_join; vote {n}
and back: {"v": 1, "near": n, "ev": [...], "res": [{"k", "ok", "msg"}], "calls": [...], "help": {...}, "vote": {...}}.
An app that sends no "soc" gets none, so older apps see exactly the answers they always got.

Privacy: a driver's position is never in an event. Only a driver who asks for help shows where they are, to drivers
within CALL_NEAR_M. A name is shown only when its driver speaks, asks or joins (or has "show me on the map" on).
Hidden drivers take no part. "w" is a keyed hash that lets an app mute somebody; it is no account id.
"""
import collections
import hashlib
import hmac
import json
import math
import os
import re
import sys
import threading
import time
import unicodedata

# ---------------------------------------------------------------------------------------------- phrases
PHRASES = ("hello", "thanks", "sorry", "follow", "wait", "pass", "nice", "race", "drift", "meet", "police", "camera",
           "careful", "hand", "fuel", "yes", "no", "bye")
TEXT_MAX = 120
WHYS = ("insult", "hate", "spam", "other")

# ---------------------------------------------------------------------------------------------- the site's limits
NEAR_M = 300.0
LIVE_S = 20.0                       # a driver takes part this long after a post (= the site's live time)
MSG_KEEP_S = 600.0                  # a message stays in memory this long (so it can still be reported)
EV_SEND_MAX, INBOX_MAX, OPS_MAX = 12, 40, 4
SAY_GAP_S, SAY_MIN, SAY_HOUR = 2.0, 8, 80            # one per 2 s, 8 a minute, 80 an hour
SAME_S = 30.0                       # the same message again within this: refused
BAD_MAX, BAD_S, BAD_QUIET_S = 3, 600.0, 900.0        # 3 refused words in 10 min = no chat for 15 min
REPORTS_DAY = 5                     # reports one driver can send a day
REPORT_SILENCE, REPORT_SILENCE_S = 3, 3600.0         # 3 different reporters in a day = no messages for an hour
REPORT_DAYS, REPORT_ROWS = 30, 500
CALL_S, CALL_NEAR_M, CALL_FUEL = 1200.0, 15000.0, 3.0       # call for help: 20 min, 15 km, tank at 3 % or less
CALL_AGAIN_S = 300.0
CALL_FUEL_OK, CALL_MOVED_M = 8.0, 150.0              # refuelled or gone: the call ends by itself
HELP_S, HELP_FAR_M, HELP_DROVE_M = 900.0, 400.0, 400.0      # a helper starts this far away and drives at least this
HELP_NEAR_M, HELP_STOP_KMH, HELP_HOLD_S = 25.0, 5.0, 8.0
VOTE_S, VOTE_M, VOTE_MIN, VOTE_CARS, VOTE_AGAIN_S = 90.0, 80.0, 3, 10, 600.0
VOTE_SHOW_S = 60.0                  # the result stays on the page this long
STEP_MS = 100.0                     # m/s: a faster "drive" between two posts is a teleport and adds no metres
_K = re.compile(r"^[0-9a-f]{8,16}\Z")
_ID = re.compile(r"^[0-9a-f]{10}\Z")
_CREW = re.compile(r"^[0-9a-f]{10}\Z")

# ---------------------------------------------------------------------------------------------- the word filter
# Slurs, sexual insults and threats in English, Spanish, German and Dutch. Mild swearing passes. Words that are normal
# in another language here stay out ("negro" is a car colour in Spanish).
_STEMS = ("nigger", "nigga", "faggot", "tranny", "wetback", "retarded", "whore", "cunt", "rapist", "raping", "pedophil",
          "paedophil", "maricon", "sudaca", "hijodeputa", "hijoputa", "pedofil", "violador", "neger", "schwuchtel",
          "hurensohn", "fotze", "kanake", "kankerlijer", "kankerhoer", "mongool", "hitler", "holocaust")
_WORDS = frozenset((
    "fag", "fags", "coon", "coons", "spic", "spics", "chink", "chinks", "gook", "gooks", "kikes", "paki", "pakis", "retard",
    "retards", "rape", "raped", "kys", "nazi", "nazis", "kkk", "slut", "sluts", "puta", "putas", "puto", "putos", "zorra",
    "hure", "missgeburt", "hoer", "hoeren", "flikker", "flikkers", "1488", "heil", "porn", "porno", "nudes"))
_PAIRS = (("kill", "yourself"), ("hang", "yourself"), ("sieg", "heil"), ("hijo", "puta"), ("te", "mato"))
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
# letters of other alphabets that look like ours: a slur written with them reads the same
_ALIKE = str.maketrans("\u0430\u0435\u043e\u0440\u0441\u0445\u0443\u0456\u0458\u043a\u043c\u0442\u043d\u03bf\u03b1\u03b5\u03b9\u03ba\u03c1\u03c4\u03c5\u03bd\u0131",
                       "aeopcxyijkmthoaeikptuvi")
_LINK = re.compile(r"https?:|www\.|\b[a-z0-9\-]+\s?\.\s?(?:com|net|org|gg)\b|\b[a-z0-9\-]+\.(?:tv|io|me|es|de|be|nl|fr|"
                   r"ru|xyz|info|link|shop|app|co)\b|\S@\S+\.\S", re.I)
_DIGITS = re.compile(r"(?:\+?\d[\s\-()/]?){7,}")
_REFUSED_CAT = ("Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp")


def _shapes(w):
    """A word, and without its streeetched letters (3 or more in a row) as one and as two."""
    if not re.search(r"(.)\1\1", w):
        return (w,)
    return w, re.sub(r"(.)\1\1+", r"\1", w), re.sub(r"(.)\1\1+", r"\1\1", w)


def clean_text(v):
    """A chat text as it goes out, or ValueError with the reason for the player."""
    if not isinstance(v, str):
        raise ValueError("write a message first")
    t = unicodedata.normalize("NFKC", v)
    if any(unicodedata.category(ch) in _REFUSED_CAT and ch not in "\n\t" for ch in t):
        raise ValueError("that message has a character that is not allowed")
    t = " ".join(t.split())
    if not t:
        raise ValueError("write a message first")
    if len(t) > TEXT_MAX:
        raise ValueError(f"that message is too long: {TEXT_MAX} characters at most")
    if sum(1 for ch in t if unicodedata.combining(ch)) > 8:
        raise ValueError("that message has a character that is not allowed")
    if _LINK.search(t):
        raise ValueError("no links in the chat")
    if _DIGITS.search(t):
        raise ValueError("no phone numbers in the chat")
    return t


def bad_word(text):
    """True when the text holds a blocked word, also s p a c e d, l33t, accented or streeeetched."""
    s = "".join(ch for ch in unicodedata.normalize("NFKD", str(text)).casefold() if not unicodedata.combining(ch)).translate(_ALIKE)
    for form in {s, s.translate(_LEET)}:
        toks = [w for w in re.split(r"[^a-z0-9]+", form) if w]
        run = ""
        for w in list(toks) + ["  "]:                   # single letters in a row are one word
            if len(w) == 1:
                run += w
            else:
                if len(run) >= 3:
                    toks.append(run)
                run = ""
        for w in toks:
            if any(x in _WORDS or x.startswith(_STEMS) for x in _shapes(w)):
                return True
        if any((a, b) in _PAIRS for a, b in zip(toks, toks[1:])) or any(
                (a, b) == ("hijo", "puta") for a, b in zip(toks, toks[2:])):
            return True
        if any(st in "".join(toks) for st in ("nigger", "faggot", "hurensohn", "hijodeputa")):
            return True
    return False


# ---------------------------------------------------------------------------------------------- the site's hub
def _num(v, d=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return d
    return float(v)


def _dist(a, b):
    return math.hypot(a["x"] - b["x"], a["z"] - b["z"])


class Hub:
    """Who can talk to whom, in memory. step() is called with every position post that carries "soc" and gives the "soc"
    of its answer. take() hands the finished helps to the caller (the site's own career items)."""

    def __init__(self, secret=b"", path=None, clock=time.time, log=None):
        self.secret = secret if isinstance(secret, bytes) else str(secret).encode()
        self.path, self.clock, self.log = path, clock, log
        self.stale = False              # the file still holds reports that are too old
        self.lock = threading.RLock()
        self.who = {}                   # private key -> the driver's row
        self.seq = 0
        self.calls = {}                 # call id -> {"id", "pk", "x", "z", "t", "helper", ...}
        self.votes = {}                 # vote id -> {...}
        self.done = []                  # finished helps for the career
        self.purged = 0.0
        self.called, self.voted = {}, {}
        self.quiet = {}                 # private key -> no messages until
        self.reports = []
        self._load()

    # -- small things
    def tag(self, pk):
        return hmac.new(self.secret, b"soc|" + str(pk).encode(), hashlib.sha256).hexdigest()[:12]

    def _next(self, now):
        self.seq = max(self.seq + 1, int(now * 1000))   # goes on rising over a restart, so an old ack hides nothing
        return self.seq

    def _new_id(self, pk, now):
        return hashlib.sha256(self.secret + f"{pk}|{self._next(now)}".encode()).hexdigest()[:10]

    def _push(self, pk, now, ev, src=None):
        o = self.who.get(pk)
        if o is not None:
            o["in"].append((self._next(now), now, ev, src))

    def _fresh(self, now):
        return [(k, o) for k, o in self.who.items() if now - o["t"] <= LIVE_S and o["name"]]

    def _purge(self, now):
        if 0 <= now - self.purged < 5.0:
            return
        self.purged = now
        for k in [k for k, o in self.who.items() if now - o["t"] > MSG_KEEP_S]:
            del self.who[k]
        for o in self.who.values():
            while o["in"] and now - o["in"][0][1] > MSG_KEEP_S:
                o["in"].popleft()
        for d, keep in ((self.called, CALL_AGAIN_S), (self.voted, VOTE_AGAIN_S)):
            for k in [k for k, t in d.items() if now - t > keep]:
                del d[k]
        for k in [k for k, t in self.quiet.items() if now >= t]:
            del self.quiet[k]
        for c in list(self.calls.values()):
            self._call_check(c, now)
        for v in list(self.votes.values()):
            self._vote_check(v, now)

    # -- one post
    def step(self, pk, soc, ctx, now=None):
        """soc = the app's block, ctx = {name, crew, x, z, v, fuel, show, car} from the site itself (never from the app's
        "soc"). -> the answer's "soc" block, or None when this driver takes no part."""
        now = self.clock() if now is None else now
        if not isinstance(soc, dict) or soc.get("v") != 1 or soc.get("mode") not in ("quick", "chat"):
            return None
        name = ctx.get("name")
        if not name:
            return None
        with self.lock:
            o = self.who.get(pk)
            if o is None:
                if len(self.who) >= 2000:
                    return None
                o = self.who[pk] = {"in": collections.deque(maxlen=INBOX_MAX), "said": collections.deque(maxlen=SAY_HOUR),
                                    "bad": [], "res": collections.OrderedDict(), "last": ("", 0.0), "open": False,
                                    "drove": 0.0, "x": ctx["x"], "z": ctx["z"], "t": now}
            dt = max(0.0, now - o["t"])
            step = math.hypot(ctx["x"] - o["x"], ctx["z"] - o["z"])
            crew = ctx.get("crew")
            o.update(name=str(name)[:40], crew=crew if isinstance(crew, str) and _CREW.match(crew) else "", x=ctx["x"],
                     z=ctx["z"], v=_num(ctx.get("v"), 0.0), fuel=_num(ctx.get("fuel")), show=ctx.get("show") is True,
                     car=str(ctx.get("car") or "")[:48], mode=soc["mode"], t=now)
            if step <= STEP_MS * dt + 50:
                o["drove"] += step
            self._purge(now)
            res = []
            ops = soc.get("ops")
            for op in ops[:OPS_MAX] if isinstance(ops, list) else []:
                if not isinstance(op, dict) or not isinstance(op.get("k"), str) or not _K.match(op["k"]):
                    continue
                k = op["k"]
                if k not in o["res"]:               # sent again after a lost answer: its first result, not done twice
                    try:
                        o["res"][k] = (True, self._do(pk, o, op, now) or "")
                    except ValueError as e:
                        o["res"][k] = (False, str(e)[:160])
                    while len(o["res"]) > 30:
                        o["res"].popitem(last=False)
                ok, msg = o["res"][k]
                res.append({"k": k, "ok": ok, "msg": msg})
            c = next((c for c in self.calls.values() if pk in (c["pk"], c["helper"])), None)
            if c is not None:
                self._call_check(c, now)
            v = next((v for v in self.votes.values() if self._in_vote(v, o)), None)
            if v is not None:
                self._vote_check(v, now)
            ack = soc.get("ack")
            ack = ack if isinstance(ack, int) and not isinstance(ack, bool) and ack <= self.seq else 0
            ev = [dict(e, id=i, age=int(max(0, now - t))) for i, t, e, _src in o["in"] if i > ack][:EV_SEND_MAX]
            out = {"v": 1, "near": len(self._near(pk, o, now)), "crew": bool(o["crew"]), "ev": ev, "res": res,
                   "calls": self._calls_for(pk, o, now), "help": self._help_for(pk, o, now), "vote": self._vote_for(pk, o, now)}
            if self.quiet.get(pk, 0) > now:
                out["quiet_s"] = int(self.quiet[pk] - now) + 1
            return out

    def _do(self, pk, o, op, now):
        fn = {"say": self._say, "report": self._report, "help_call": self._help_call, "help_stop": self._help_stop,
              "help_go": self._help_go, "help_leave": self._help_leave, "vote_start": self._vote_start,
              "vote_join": self._vote_join, "vote": self._vote}.get(op.get("op") if isinstance(op.get("op"), str) else "")
        if fn is None:
            raise ValueError("update the app for this")
        return fn(pk, o, op, now)

    # -- messages
    def _near(self, pk, o, now, r=NEAR_M):
        x, z = o["x"], o["z"]                       # runs with every post: the cheap tests first
        return [k for k, q in self.who.items() if -r <= q["x"] - x <= r and -r <= q["z"] - z <= r and now - q["t"] <= LIVE_S
                and k != pk and q["name"] and _dist(o, q) <= r]

    def _say(self, pk, o, op, now):
        if self.quiet.get(pk, 0) > now:
            raise ValueError(f"no messages for you for {int((self.quiet[pk] - now) // 60) + 1} min")
        said = [t for t in o["said"] if now - t < 3600]
        if said and now - said[-1] < SAY_GAP_S or sum(1 for t in said if now - t < 60) >= SAY_MIN or len(said) >= SAY_HOUR:
            raise ValueError("slow down: too many messages")
        to = op.get("to")
        if to not in ("near", "crew"):
            raise ValueError("pick who should read it")
        if to == "crew" and not o["crew"]:
            raise ValueError("you are not in a crew")
        q, text = op.get("q"), None
        if q is not None:
            if q not in PHRASES:
                raise ValueError("update the app for this message")
        else:
            if o["mode"] != "chat":
                raise ValueError("switch the chat on first")
            text = clean_text(op.get("text"))
            if bad_word(text):
                o["bad"] = [t for t in o["bad"] if now - t < BAD_S] + [now]
                if len(o["bad"]) >= BAD_MAX:
                    self.quiet[pk], o["bad"] = now + BAD_QUIET_S, []
                raise ValueError("not sent: that word is not allowed here")
        same = f"{to}|{q or text.casefold()}"
        if o["last"][0] == same and now - o["last"][1] < SAME_S:
            raise ValueError("you just said that")
        got = self._near(pk, o, now) if to == "near" else [k for k, x in self._fresh(now) if k != pk and x["crew"] == o["crew"]]
        if text is not None:                        # free text only reaches drivers who switched the chat on
            got = [k for k in got if self.who[k]["mode"] == "chat"]
        if not got:
            raise ValueError("nobody near you can read that right now" if to == "near" else "nobody of your crew is online")
        o["said"].append(now)
        o["last"], o["open"] = (same, now), True
        ev = {"kind": "say", "ch": to, "name": o["name"], "w": self.tag(pk)}
        ev.update({"q": q} if q is not None else {"text": text})
        for k in got:
            self._push(k, now, ev, pk)
        self._push(pk, now, dict(ev, me=True))
        return ""

    def _report(self, pk, o, op, now):
        why = op.get("why") if op.get("why") in WHYS else "other"
        hit = next((r for r in o["in"] if r[0] == op.get("id") and r[2].get("kind") == "say" and r[3]), None)
        if hit is None:
            raise ValueError("that message is gone")
        if "text" not in hit[2]:
            raise ValueError("a quick message cannot be reported: mute the driver instead")
        me = self.tag(pk)
        today = [r for r in self.reports if now - r["t"] < 86400]
        if any(r["by"] == me and r["id"] == hit[0] for r in today):
            return "reported"
        if sum(1 for r in today if r["by"] == me) >= REPORTS_DAY:
            raise ValueError(f"{REPORTS_DAY} reports a day at most")
        src = hit[3]
        self.reports.append({"t": int(now), "id": hit[0], "pk": src, "name": hit[2]["name"], "text": hit[2]["text"],
                             "why": why, "by": me, "ch": hit[2]["ch"]})
        if len({r["by"] for r in self.reports if r["pk"] == src and now - r["t"] < 86400}) >= REPORT_SILENCE:
            self.quiet[src] = max(self.quiet.get(src, 0), now + REPORT_SILENCE_S)
        self._save(now)
        return "reported"

    # -- roadside help
    def _help_call(self, pk, o, op, now):
        if any(c["pk"] == pk for c in self.calls.values()):
            return ""
        if o["fuel"] is None or o["fuel"] > CALL_FUEL:
            raise ValueError("you still have fuel: help is for an empty tank")
        if o["v"] > HELP_STOP_KMH:
            raise ValueError("stop the car first")
        if now - self.called.get(pk, -1e9) < CALL_AGAIN_S:
            raise ValueError("you just called for help: try again in a few minutes")
        self.called[pk] = now
        o["open"] = True
        cid = self._new_id(pk, now)
        self.calls[cid] = {"id": cid, "pk": pk, "x": o["x"], "z": o["z"], "t": now, "helper": None, "go": 0.0, "hold": None}
        n = 0
        for k in self._near(pk, o, now, CALL_NEAR_M):
            self._push(k, now, {"kind": "call", "name": o["name"], "w": self.tag(pk), "km": round(_dist(o, self.who[k]) / 1000, 1)})
            n += 1
        return f"{n} driver{'' if n == 1 else 's'} asked" if n else "nobody is close right now: drivers who come near will see it"

    def _help_stop(self, pk, o, op, now):
        for c in [c for c in self.calls.values() if c["pk"] == pk]:
            self._call_end(c, now, "off")
        return ""

    def _help_go(self, pk, o, op, now):
        c = self.calls.get(op.get("id") if isinstance(op.get("id"), str) else "")
        if c is None or c["pk"] == pk:
            raise ValueError("that driver no longer needs help")
        if c["helper"] == pk:
            return ""
        if c["helper"]:
            raise ValueError("somebody else is already on the way")
        if any(x["helper"] == pk for x in self.calls.values()):
            raise ValueError("you are already helping somebody")
        if o["fuel"] is not None and o["fuel"] <= CALL_FUEL:
            raise ValueError("your own tank is empty")
        if math.hypot(o["x"] - c["x"], o["z"] - c["z"]) > CALL_NEAR_M:
            raise ValueError("that is too far away")
        far = math.hypot(o["x"] - c["x"], o["z"] - c["z"]) >= HELP_FAR_M
        o["open"] = True
        c.update(helper=pk, go=now, hold=None, drove0=o["drove"], far=far)
        self._push(c["pk"], now, {"kind": "coming", "name": o["name"], "w": self.tag(pk)})
        return "" if far else "you are too close for a reward, but thanks for helping"

    def _help_leave(self, pk, o, op, now):
        for c in self.calls.values():
            if c["helper"] == pk:
                c.update(helper=None, hold=None)
                self._push(c["pk"], now, {"kind": "left", "name": o["name"], "w": self.tag(pk)})
        return ""

    def _call_end(self, c, now, why):
        self.calls.pop(c["id"], None)
        if c["helper"] and why != "done":
            s = self.who.get(c["pk"])
            self._push(c["helper"], now, {"kind": "call_off", "name": s["name"] if s else ""})

    def _call_check(self, c, now):
        s = self.who.get(c["pk"])
        if c["id"] not in self.calls:
            return
        if s is None or now - c["t"] > CALL_S or now - s["t"] > 120 or math.hypot(s["x"] - c["x"], s["z"] - c["z"]) > CALL_MOVED_M \
                or (s["fuel"] is not None and s["fuel"] >= CALL_FUEL_OK):
            return self._call_end(c, now, "over")
        if not c["helper"]:
            return
        h = self.who.get(c["helper"])
        if h is None or now - h["t"] > 120 or now - c["go"] > HELP_S:
            if h is not None:
                self._push(c["helper"], now, {"kind": "call_off", "name": s["name"]})
            c.update(helper=None, hold=None)
            return
        both = _dist(h, s) <= HELP_NEAR_M and h["v"] <= HELP_STOP_KMH and s["v"] <= HELP_STOP_KMH \
            and now - h["t"] <= LIVE_S and now - s["t"] <= LIVE_S
        if not both:
            c["hold"] = None
        elif c["hold"] is None:
            c["hold"] = now
        elif now - c["hold"] >= HELP_HOLD_S:
            km = (h["drove"] - c["drove0"]) / 1000.0
            paid = bool(c["far"] and km * 1000 >= HELP_DROVE_M)
            self._push(c["helper"], now, {"kind": "helped", "name": s["name"], "paid": paid})
            self._push(c["pk"], now, {"kind": "got_help", "name": h["name"], "paid": paid})
            if paid:
                self.done.append({"helper": c["helper"], "payload": {"help": c["id"], "target": s["name"], "target_pk": c["pk"],
                                                                     "km": round(min(km, 99.0), 1)}, "tries": 0, "at": now})
                del self.done[:-500]
            self._call_end(c, now, "done")

    def _calls_for(self, pk, o, now):
        out = []
        for c in self.calls.values():
            s = self.who.get(c["pk"])
            if c["pk"] == pk or s is None or c["helper"] not in (None, pk):
                continue
            d = math.hypot(o["x"] - c["x"], o["z"] - c["z"])
            if d <= CALL_NEAR_M or c["helper"] == pk:
                out.append({"id": c["id"], "name": s["name"], "w": self.tag(c["pk"]), "x": round(c["x"], 1), "z": round(c["z"], 1),
                            "d": int(d), "mine": c["helper"] == pk})
        return sorted(out, key=lambda r: (not r["mine"], r["d"]))[:6]

    def _help_for(self, pk, o, now):
        c = next((c for c in self.calls.values() if c["pk"] == pk), None)
        if c is None:
            return None
        h = self.who.get(c["helper"]) if c["helper"] else None
        return {"left_s": int(max(0, CALL_S - (now - c["t"]))), "helper": h["name"] if h else "",
                "d": int(_dist(h, o)) if h else None}

    def take(self, now=None):
        """The finished helps waiting for the career, each once: [{"helper", "payload", "tries", "at"}]."""
        now = self.clock() if now is None else now
        with self.lock:
            out = [d for d in self.done if d["at"] <= now]
            self.done = [d for d in self.done if d["at"] > now]
            return out

    def back(self, row, now=None):
        """The career could not take it (paused, busy): again in 30 s, 20 times. The help id is paid once at most."""
        now = self.clock() if now is None else now
        with self.lock:
            if row["tries"] < 20:
                self.done.append(dict(row, tries=row["tries"] + 1, at=now + 30))

    # -- best car
    def _in_vote(self, v, o):
        return math.hypot(o["x"] - v["x"], o["z"] - v["z"]) <= VOTE_M * 1.5

    def _parked(self, o):
        return o["v"] <= HELP_STOP_KMH and bool(o["car"])

    @staticmethod
    def _car(o):
        """The car's name for a vote. It comes from the app, so it passes the same filter as a chat text."""
        try:
            return "Car" if bad_word(o["car"]) else clean_text(o["car"])
        except ValueError:
            return "Car"

    def _vote_start(self, pk, o, op, now):
        if any(self._in_vote(v, o) for v in self.votes.values()):
            raise ValueError("there is already a vote here")
        if not self._parked(o):
            raise ValueError("park your car first")
        near = [k for k in self._near(pk, o, now, VOTE_M)]
        if len(near) + 1 < VOTE_MIN:
            raise ValueError(f"a vote needs {VOTE_MIN} drivers close together")
        if now - self.voted.get(pk, -1e9) < VOTE_AGAIN_S:
            raise ValueError("you started a vote a moment ago: let somebody else start the next one")
        self.voted[pk] = now
        o["open"] = True
        vid = self._new_id(pk, now)
        # in it at once: who started it, and parked drivers who show their name anyway; anybody else can join
        cars = [pk] + [k for k in near if self._parked(self.who[k]) and (self.who[k]["show"] or self.who[k]["open"])]
        self.votes[vid] = {"id": vid, "x": o["x"], "z": o["z"], "t": now, "end": now + VOTE_S, "result": None, "votes": {},
                           "cars": [{"pk": k, "name": self.who[k]["name"], "car": self._car(self.who[k])} for k in cars[:VOTE_CARS]]}
        for k in near:
            self._push(k, now, {"kind": "vote", "name": o["name"], "w": self.tag(pk)})
        return ""

    def _my_vote(self, o):
        v = next((v for v in self.votes.values() if v["result"] is None and self._in_vote(v, o)), None)
        if v is None:
            raise ValueError("there is no vote here")
        return v

    def _vote_join(self, pk, o, op, now):
        v = self._my_vote(o)
        if any(c["pk"] == pk for c in v["cars"]):
            return ""
        if not self._parked(o):
            raise ValueError("park your car first")
        if len(v["cars"]) >= VOTE_CARS:
            raise ValueError("the vote is full")
        o["open"] = True
        v["cars"].append({"pk": pk, "name": o["name"], "car": self._car(o)})
        return ""

    def _vote(self, pk, o, op, now):
        v = self._my_vote(o)
        n = op.get("n")
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < len(v["cars"]):
            raise ValueError("pick a car")
        if v["cars"][n]["pk"] == pk:
            raise ValueError("you cannot vote for your own car")
        v["votes"][pk] = n
        self._vote_check(v, now)
        return ""

    def _vote_check(self, v, now):
        if v["result"] is not None:
            if now - v["end"] > VOTE_SHOW_S:
                self.votes.pop(v["id"], None)
            return
        if now < v["end"]:
            return
        count = collections.Counter(v["votes"].values())
        top = max(count.values()) if count else 0
        win = [v["cars"][i] for i in sorted(count) if count[i] == top] if len(v["votes"]) >= 2 else []
        v["result"] = [{"name": c["name"], "car": c["car"]} for c in win]
        v["end"] = now
        ev = {"kind": "voted", "win": v["result"][:3], "n": top}
        for k, o in self._fresh(now):
            if self._in_vote(v, o):
                self._push(k, now, ev)

    def _vote_for(self, pk, o, now):
        v = next((v for v in self.votes.values() if self._in_vote(v, o)), None)
        if v is None:
            return None
        out = {"id": v["id"], "in": any(c["pk"] == pk for c in v["cars"]), "mine": v["votes"].get(pk),
               "left_s": int(max(0, v["end"] - now)) if v["result"] is None else 0, "voted": len(v["votes"]),
               "cars": [{"name": c["name"], "car": c["car"], "own": c["pk"] == pk} for c in v["cars"]]}
        if v["result"] is not None:                 # how many votes each got only shows when it is over
            out["result"] = v["result"]
        return out

    # -- reports (the only thing written down)
    def _load(self):
        if not self.path:
            return
        try:
            with open(self.path, "rb") as f:
                doc = json.loads(f.read(4 * 1024 * 1024).decode("utf-8"))
            now = self.clock()
            rows = doc.get("rows") or []
            self.reports = [r for r in rows if isinstance(r, dict) and all(k in r for k in ("t", "id", "pk", "by"))
                            and isinstance(r["t"], int) and now - r["t"] < REPORT_DAYS * 86400][-REPORT_ROWS:]
            self.stale = len(self.reports) < len(rows)          # tidy() writes the file again without them
            self.quiet = {k: float(t) for k, t in (doc.get("quiet") or {}).items() if _num(t) and t > now}
        except FileNotFoundError:
            pass
        except Exception as e:                      # noqa: BLE001 - a broken file never stops the site
            if self.log:
                self.log(f"reports not read: {type(e).__name__}")

    def _save(self, now):
        self.reports = [r for r in self.reports if now - r["t"] < REPORT_DAYS * 86400][-REPORT_ROWS:]
        if not self.path:
            return
        try:
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(json.dumps({"v": 1, "rows": self.reports, "quiet": self.quiet}, ensure_ascii=False).encode("utf-8"))
            os.replace(tmp, self.path)
        except OSError as e:
            if self.log:
                self.log(f"report not saved: {type(e).__name__}")

    def tidy(self, now=None):
        """Old reports leave the file even when nobody reports anything new (the site calls this now and then)."""
        now = self.clock() if now is None else now
        with self.lock:
            if self.stale or any(now - r["t"] >= REPORT_DAYS * 86400 for r in self.reports):
                self.stale = False
                self._save(now)


# ---------------------------------------------------------------------------------------------- the engine's money rules
KINDS = ("soc_send", "soc_help")
DEFAULTS = {
    # enabled false or from "" = off. min / max = euros at a time; fee_pct = what the sender pays on top (gone: a money sink); days_out /
    # days_in = days with a finish before a driver can send / get money. Money a driver got in the last 7 days cannot be
    # sent on, and never back to who sent it: a gift goes one step.
    "send": {"enabled": False, "from": "", "min": 100, "max": 5000, "fee_pct": 5, "per_day": 5, "day_out": 10000, "day_in": 10000,
             "week_in": 25000, "week_pair": 10000, "days_out": 5, "days_in": 2},
    # pay = the helper's reward, litres = what the stranded driver gets, as money at today's fuel price
    "help": {"enabled": False, "from": "", "pay": 200, "litres": 10, "per_day": 3, "got_day": 2, "pair_days": 7}}
BOUNDS = {"min": (1, 10000), "max": (1, 100000), "fee_pct": (0, 50), "per_day": (0, 20), "day_out": (0, 200000),
          "day_in": (0, 200000), "week_in": (0, 1000000), "week_pair": (0, 1000000), "days_out": (0, 60),
          "days_in": (0, 60), "pay": (0, 1000), "litres": (0, 50), "got_day": (0, 10), "pair_days": (1, 60)}
WEEK_S = 7 * 86400
KEEP_S = 61 * 86400                 # rows for the limits: as long as the longest one (pair_days)


def _epoch_of(v):
    v = v.strip() if isinstance(v, str) else ""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return time.mktime(time.strptime(v, fmt))
        except (ValueError, OverflowError):
            pass
    return None


def rules(c, part, t):
    """The rules of "send" or "help" at t, or None while it is off or its date has not come."""
    blk = c.get("social") if isinstance(c, dict) else None
    row = blk.get(part) if isinstance(blk, dict) else None
    f = _epoch_of(row.get("from")) if isinstance(row, dict) and row.get("enabled") is True else None
    if f is None or t < f:
        return None
    out = dict(DEFAULTS[part], **{"from": row["from"]})
    for k, v in row.items():
        if k in BOUNDS and k in out and _num(v) is not None:
            out[k] = max(BOUNDS[k][0], min(BOUNDS[k][1], int(v)))
    return out


def started(c, t):
    """True once a part's "from" has passed, switched off again or not: the ledger can hold its entries."""
    blk = c.get("social") if isinstance(c, dict) else None
    for part in ("send", "help"):
        row = blk.get(part) if isinstance(blk, dict) else None
        f = _epoch_of(row.get("from")) if isinstance(row, dict) else None
        if f is not None and f <= t:
            return True
    return False


def euro(n):
    return "€" + f"{int(n):,}"


def _st(p):
    s = p.get("soc") if isinstance(p.get("soc"), dict) else {}
    return {k: s.get(k) or [] for k in ("out", "in", "help", "got", "ids")}


def _sum(rows, t, day=None, who=None):
    """Money in rows [t, day, other sid, amount] of the last 7 days, or of one day, with one driver or all."""
    return sum(r[3] for r in rows if (r[1] == day if day is not None else t - r[0] < WEEK_S) and (who is None or r[2] == who))


def fee_of(r, amount):
    return int(math.ceil(amount * r["fee_pct"] / 100.0))


def can_send(p, r, t, day):
    """(the most this driver can send now, "why not more")."""
    s = _st(p)
    if len(p.get("days") or ()) < r["days_out"]:
        return 0, f"finish routes on {r['days_out']} different days first"
    if ((p.get("rp") or {}).get("debt") or 0) > 0:
        return 0, "pay your fines first"
    if sum(1 for x in s["out"] if x[1] == day) >= r["per_day"]:
        return 0, f"you can send money {r['per_day']} times a day: try again tomorrow"
    left = r["day_out"] - _sum(s["out"], t, day)
    if left < r["min"]:
        return 0, f"you can send {euro(r['day_out'])} a day: try again tomorrow"
    own = p["money"] - _sum(s["in"], t)             # what others gave this week stays here
    own = int(own * 100 // (100 + r["fee_pct"]))
    if own < r["min"]:
        return 0, "you can only send money you earned yourself"
    return max(0, min(r["max"], left, own)), ""


def check_send(c, p, q, amount, t, day):
    """-> the entry's own keys (amount, fee), or ValueError. p sends, q gets."""
    r = rules(c, "send", t)
    if r is None:
        raise ValueError("sending money is not open yet")
    if p["sid"] == q["sid"]:
        raise ValueError("you cannot send money to yourself")
    if isinstance(amount, bool) or not isinstance(amount, int) or not r["min"] <= amount <= r["max"]:
        raise ValueError(f"you can send {euro(r['min'])} to {euro(r['max'])} at a time")
    most, why = can_send(p, r, t, day)
    if not most:
        raise ValueError(why)
    fee = fee_of(r, amount)
    if p["money"] < amount + fee:
        raise ValueError(f"not enough money: it costs {euro(amount + fee)} with the fee")
    if amount > most:
        raise ValueError(f"you can send {euro(most)} at most right now")
    a, b = _st(p), _st(q)
    if any(x[2] == q["sid"] and t - x[0] < WEEK_S for x in a["in"]):
        raise ValueError("that driver sent you money this week: you cannot send it back")
    if len(q.get("days") or ()) < r["days_in"]:
        raise ValueError("that driver is too new to get money")
    if _sum(a["out"], t, who=q["sid"]) + amount > r["week_pair"]:
        raise ValueError(f"you can send one driver {euro(r['week_pair'])} a week")
    if _sum(b["in"], t, day) + amount > r["day_in"] or _sum(b["in"], t) + amount > r["week_in"]:
        raise ValueError("that driver cannot get more money right now")
    return {"amount": amount, "fee": fee}


def check_help(c, p, q, params, t, day, litre_price):
    """-> the entry's own keys (help, km, pay, gift), or ValueError. p helped, q was out of fuel."""
    r = rules(c, "help", t)
    if r is None:
        raise ValueError("roadside help is not paid yet")
    if p["sid"] == q["sid"]:
        raise ValueError("you cannot help yourself")
    s, g = _st(p), _st(q)
    hid = str(params.get("help") or "")
    if not _ID.match(hid) or hid in s["ids"]:
        raise ValueError("that help is already paid")
    if sum(1 for x in s["help"] if x[1] == day) >= r["per_day"]:
        raise ValueError(f"{r['per_day']} paid helps a day: thanks anyway")
    if sum(1 for x in g["got"] if x[1] == day) >= r["got_day"]:
        raise ValueError("that driver had enough help today: no reward")
    span = r["pair_days"] * 86400
    if any(x[2] == q["sid"] and t - x[0] < span for x in s["help"] + s["got"]):
        raise ValueError(f"you two helped each other in the last {r['pair_days']} days: no reward")
    gift = int(math.ceil(r["litres"] * max(0.0, min(5.0, _num(litre_price, 0.0)))))
    return {"help": hid, "km": round(max(0.0, min(99.0, _num(params.get("km"), 0.0))), 1), "pay": r["pay"], "gift": gift}


def entry_ok(e):
    """The shape of a ledger entry (evo_career._entry_ok)."""
    keys = ("amount", "fee") if e.get("type") == "soc_send" else ("pay", "gift")
    return isinstance(e.get("to"), str) and all(isinstance(e.get(k), int) and not isinstance(e.get(k), bool) and
                                                0 <= e[k] <= 1000000 for k in keys)


def fold(e, p, q, t, pay):
    """Book one entry: exactly the amounts it holds. pay = the engine's pay(). Nothing here is public or earns XP, and
    neither counts as income (src "refund")."""
    ts, day = e["ts"], e["ts"][:10]

    def note(x, key, other, n):
        rows = x.setdefault("soc", {}).setdefault(key, [])
        rows.append([t, day, other, n])             # by age, not by number: many small gifts must not push a limit out
        rows[:] = [r for r in rows if t - r[0] <= KEEP_S]
    if e["type"] == "soc_send":
        pay(p, ts, f"sent {euro(e['amount'])} to {q['driver']}" + (f" ({euro(e['fee'])} fee)" if e["fee"] else ""), "Send",
            -(e["amount"] + e["fee"]), 0, public=False)
        pay(q, ts, f"got {euro(e['amount'])} from {p['driver']}", "Send", e["amount"], 0, public=False, src="refund")
        note(p, "out", q["sid"], e["amount"])
        note(q, "in", p["sid"], e["amount"])
        return
    ids = p.setdefault("soc", {}).setdefault("ids", [])
    if e.get("help") in ids:
        return
    ids.append(e.get("help"))
    del ids[:-100]
    pay(p, ts, f"roadside help for {q['driver']}", "Send", e["pay"], 0, public=False, src="refund")
    if e["gift"]:
        pay(q, ts, f"fuel money from {p['driver']}", "Send", e["gift"], 0, public=False, src="refund")
    note(p, "help", q["sid"], e["pay"])
    note(q, "got", p["sid"], e["gift"])


def rules_doc(c, t):
    """What the app shows (shop.social): the rules that are on now, else None."""
    out = {k: {a: b for a, b in rules(c, k, t).items() if a in BOUNDS} for k in ("send", "help") if rules(c, k, t)}
    return out or None


def private(c, p, t, day):
    """me.social: how much this driver can send now, and why not."""
    r = rules(c, "send", t)
    if r is None:
        return None
    most, why = can_send(p, r, t, day)
    return {"send_max": most, "why": why}


# ---------------------------------------------------------------------------------------------- the owner's look
def main(argv):
    if len(argv) != 2 or argv[0] != "reports":
        print("usage: python evo_social.py reports <evo_social_reports.json>")
        return 2
    with open(argv[1], encoding="utf-8") as f:
        rows = json.load(f).get("rows") or []
    for r in rows:
        print(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(r['t']))}  {r.get('why', ''):7s} {r.get('ch', ''):5s} "
              f"{r.get('name', '')}: {r.get('text', '')}")
    print(f"{len(rows)} reports in the last {REPORT_DAYS} days")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
