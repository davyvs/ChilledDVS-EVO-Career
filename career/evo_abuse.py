"""Guards against cheating and griefing (21/12/2026): shared by the career engine, the website and the Discord boards.

- md(name), fit(embed): driver names are free text. In a Discord post they are shown as plain text (no formatting, no
  links, no pings) and a post never grows past Discord's limits, so one name cannot stop a board from updating.
- name_blocked(text): slurs and hate names, for the public lists. Only words nobody can have as a real name.
- Limit: how often one address may do something, and with how many different names.
- check_flow: a cap on money going from driver to driver through bets, backs and club races (friends, second
  accounts). Looked at only when a new bet is made: nothing already in the ledger changes.
- ends_*, check_place: a job's drive has to end at its last stop and start near its pickup, on the website's own feed.

Money rules need career_config.json "abuse": {"from": "YYYY-MM-DD HH:MM:SS"} (empty = off). Stdlib only, pure.
"""
import functools
import ipaddress
import math
import re
import threading
import unicodedata

DEFAULTS = {"from": "",                      # money and job rules count from this moment (local time); "" = off
            "pair_net_7d": 30000,            # most one driver can win from another in 7 days (net, bets)
            "recv_net_7d": 100000,           # most one driver can win from all others in 7 days (net)
            "end_m": 600, "start_m": 1500}   # job: how far from the last stop / pickup the feed may end / start
_FROM = re.compile(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?")

ES = {"exact": {"job not paid: the drive did not end at the last stop":
                "trabajo no pagado: el viaje no terminó en la última parada",
                "job not paid: the drive did not start at the pickup":
                "trabajo no pagado: el viaje no empezó en la recogida",
                "you reached the weekly limit for money from other drivers: try again in a few days":
                "llegaste al límite semanal de dinero de otros pilotos: prueba en unos días"},
      "templates": {"weekly bet limit with {0} reached: race someone else":
                    "límite semanal de apuestas con {0} alcanzado: corre contra otro",
                    "{0} reached the weekly limit for money from other drivers":
                    "{0} llegó al límite semanal de dinero de otros pilotos"}}


# ---------------------------------------------------------------- text
def visible(text, cap=40):
    """One line without hidden, control or direction characters, at most `cap` characters."""
    s = "".join(" " if ch.isspace() else ch for ch in str(text or "")
                if ch.isspace() or unicodedata.category(ch) not in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))
    return " ".join(s.split())[:cap]


_MD = re.compile(r"([\\*_~|\[\]()<>#])")
_AUTO = re.compile(r"(?i)(:)(?=//)|(?<=\w)(\.)(?=[a-z]{2,})")


def md(name, cap=40):
    """A driver name for a Discord embed: shown as typed, never as formatting, a link or a ping."""
    s = visible(name, cap)
    if not s:
        return "Unknown"
    if name_blocked(s):
        return "(name hidden)"
    s = _MD.sub(r"\\\1", s.replace("`", "'").replace("@", "@\u200b"))
    return _AUTO.sub(lambda m: m.group(0) + "\u200b", s)


def _lines(text, cap):
    """`text` cut at whole lines to `cap` characters."""
    if len(text) <= cap:
        return text
    out, n = [], 0
    for ln in text.split("\n"):
        if n + len(ln) + 1 > cap:
            break
        out.append(ln)
        n += len(ln) + 1
    return "\n".join(out) or text[:cap]


def fit(e, total=5900):
    """An embed inside Discord's limits: long lists lose their last lines, then the shortest boards go."""
    e = dict(e, title=str(e.get("title") or "")[:256], description=_lines(str(e.get("description") or ""), 4000))
    fields = [dict(f, name=str(f.get("name") or "-")[:256], value=_lines(str(f.get("value") or "-"), 1024))
              for f in e.get("fields") or []]

    def size():
        return len(e["title"]) + len(e["description"]) + len((e.get("footer") or {}).get("text") or "") + \
            sum(len(f["name"]) + len(f["value"]) for f in fields)
    cap = 1024
    while size() > total and cap > 256:             # first every list a little shorter, the leaders stay
        cap -= 128
        for f in fields:
            f["value"] = _lines(f["value"], cap)
    while size() > total and len(fields) > 1:       # then boards from the end; the last field ("Latest runs") stays
        del fields[-2]
    if "fields" in e or fields:
        e["fields"] = fields
    return e


_LOOK = str.maketrans({"а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ѕ": "s",
                       "ο": "o", "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ρ": "p", "τ": "t"})
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
_SLUR_IN = ("hitler", "nigger", "nigga", "faggot")
_SLUR_NUM = re.compile(r"(?<!\d)1488(?!\d)")                  # not a piece of a longer number (a Steam ID as a name)
_SLUR_WORD = ("kkk", "nazi", "nazis", "siegheil", "heilhitler", "nigg", "niggas", "gaskammer", "rapist", "whitepower")


def _squeeze(s):
    return re.sub(r"(.)\1+", r"\1\1", s)


@functools.lru_cache(maxsize=8192)
def name_blocked(text):
    """A slur or hate name? A short list on purpose: a normal name (Dick, Cockburn, Niggli, Nazir) must pass."""
    s = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", str(text or "")))
    s = "".join(ch for ch in s if unicodedata.category(ch) not in ("Mn", "Cf")).lower().translate(_LOOK)
    if _SLUR_NUM.search(s):
        return True
    for v in {s, s.translate(_LEET)}:
        words = re.findall(r"[a-z0-9]+", v)
        single = "".join(w for w in words if len(w) == 1)
        for w in words + ([single] if len(single) > 2 else []) + ["".join(words[i:i + 2]) for i in range(len(words) - 1)]:
            if w in _SLUR_WORD or _squeeze(w) in _SLUR_WORD:
                return True
        if any(x in _squeeze(w) for w in words + [single] for x in _SLUR_IN):
            return True
    return False


_LINK = re.compile(r"(?i)https?:|www\.|\b[a-z0-9-]+\.(gg|com|net|org|ru|tv|xyz)\b")


def label(text, cap=48):
    """Free text from an app that others will read (a car name): "" when it holds a slur or a link."""
    s = visible(text, cap)
    return "" if name_blocked(s) or _LINK.search(s) else s


# ---------------------------------------------------------------- how often
class Limit:
    """At most `n` calls per key in `secs`, and at most `names` different names per key in the same time."""

    def __init__(self, n, secs, names=0):
        self.n, self.secs, self.names = n, secs, names
        self.hits, self.seen, self.lock = {}, {}, threading.Lock()

    def ok(self, key, now, name=None):
        with self.lock:
            if len(self.hits) > 2000:
                self.hits = {k: v for k, v in self.hits.items() if now - v[-1] < self.secs}
                self.seen = {k: v for k, v in self.seen.items() if k in self.hits}
            ts = [t for t in self.hits.get(key, ()) if now - t < self.secs]
            if len(ts) >= self.n:
                self.hits[key] = ts
                return False
            if self.names and name is not None:
                mine = {k: t for k, t in self.seen.get(key, {}).items() if now - t < self.secs}
                self.seen[key] = mine
                if name not in mine and len(mine) >= self.names:
                    return False
                mine[name] = now
            self.hits[key] = ts + [now]
            return True


_CDN = [ipaddress.ip_network(n) for n in (          # Cloudflare's published addresses (cloudflare.com/ips)
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18", "108.162.192.0/18",
    "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22", "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32",
    "2405:b500::/32", "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32")]


def _addr(text):
    try:
        a = ipaddress.ip_address(str(text or "").strip())
    except ValueError:
        return None
    return getattr(a, "ipv4_mapped", None) or a


def caller(ip, forwarded=None):
    """Whose limit a request counts for, or None: do not limit. Hundreds of drivers arrive through the same Cloudflare
    or proxy address, so there the address Cloudflare names counts, and without one nobody is held back. Anybody else's
    header is ignored. An IPv6 line has a whole /64, so that counts as one."""
    a = _addr(ip)
    if a is None or a.is_loopback or any(a.version == n.version and a in n for n in _CDN):
        a = _addr(forwarded)
    if a is None or a.is_loopback:
        return None
    return str(ipaddress.ip_network((a, 64), strict=False)) if a.version == 6 else str(a)


def nearest(hits, me):
    """[(key, driver)] of drivers with the same name -> the one next to `me` (a copied name protects nobody)."""
    return min(hits, key=lambda h: (math.hypot(h[1]["x"] - me["x"], h[1]["z"] - me["z"]), h[0]))


# ---------------------------------------------------------------- money rules (engine)
def _num(v, d):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else d


def settings(c, ts):
    """The rules at local time `ts` ("YYYY-MM-DD HH:MM:SS"), or None while they are off."""
    a = c.get("abuse") if isinstance(c, dict) and isinstance(c.get("abuse"), dict) else {}
    f = a.get("from")
    if not isinstance(f, str) or not _FROM.fullmatch(f) or str(ts)[:19] < f:
        return None
    return {k: max(0.0, _num(a.get(k), d)) for k, d in DEFAULTS.items() if k != "from"}


def flows(result, since):
    """(pair {(payer, winner): money}, recv {driver: net money from others}) of what ended after `since`."""
    pair, recv = {}, {}

    def got(sid, n):
        recv[sid] = recv.get(sid, 0) + n
    for b in (result.get("bets") or {}).values():
        if b.get("state") == "won" and str(b.get("ended") or "") > since:
            w = b["winner"]
            lose = b["to"] if w == b["from"] else b["from"]
            pair[(lose, w)] = pair.get((lose, w), 0) + b["stake"]
            got(w, b["stake"])
            got(lose, -b["stake"])
    for b in (result.get("backs") or {}).values():
        if b.get("result") in ("won", "lost") and str(b.get("ended") or "") > since:
            got(b["sid"], (b.get("payout") or 0) - b["stake"])
    for x in (result.get("club") or {}).values():         # the finish bonus is the server's money, not a driver's
        if x.get("state") != "open" and x.get("result") not in ("", "refunded") and str(x.get("ended") or "") > since:
            got(x["sid"], (x.get("payout") or 0) - x["fee"])
    return pair, recv


def check_flow(result, c, sid, ts, since, t, other=None, stake=0):
    """ValueError when a new bet against `other`, or without one a back or club entry, could take a driver over the
    weekly caps. `since` = 7 days before the epoch `t`, as local time."""
    r = settings(c, ts)
    if r is None:
        return
    pair, recv = flows(result, since)
    book, cap = result.get("c2_book"), r["recv_net_7d"]

    def name(s):
        return (result["people"].get(s) or {}).get("driver") or "that driver"

    def total(s):
        n = recv.get(s, 0)
        try:                                              # challenge prizes and duels count too
            n += book._recv_net(s, t) if book is not None else 0
        except Exception:                                 # noqa: BLE001 - no Book, or an older one
            pass
        return n
    mine = "you reached the weekly limit for money from other drivers: try again in a few days"
    if other is None:
        if total(sid) >= cap:
            raise ValueError(mine)
        return
    net = pair.get((sid, other), 0) - pair.get((other, sid), 0)
    if abs(net) + stake > r["pair_net_7d"]:
        raise ValueError(f"weekly bet limit with {name(other)} reached: race someone else")
    if total(sid) + stake > cap:
        raise ValueError(mine)
    if total(other) + stake > cap:
        raise ValueError(f"{name(other)} reached the weekly limit for money from other drivers")


# ---------------------------------------------------------------- where a job was driven
def ends_note(odo, jid, s):
    """The website: the first and last point its feed saw of a job's paid part, next to the job's own record."""
    rec = odo["jobs"][jid]
    ends = odo.setdefault("ends", {})
    t0, x, z = round(rec[0], 4), round(s["x"], 1), round(s["z"], 1)
    e = ends.get(jid)
    if e is None or abs(e[0] - t0) > 0.01:                # another start time: a new attempt
        ends[jid] = [t0, x, z, x, z]
    else:
        e[3:] = [x, z]
    for k in [k for k in ends if k not in odo["jobs"]]:
        del ends[k]


def ends_load(raw, jobs):
    """The saved "ends" of a state file, only the rows that fit a job record of it."""
    out = {}
    for jid, e in raw.items() if isinstance(raw, dict) else ():
        if jid in jobs and isinstance(e, list) and len(e) == 5 and None not in [_num(v, None) for v in e] \
                and abs(e[0] - jobs[jid][0]) <= 0.01:
            out[jid] = [float(v) for v in e]
    return out


def stamp(site, odo, jid):
    """The website's job stamp plus "a" (first point) and "b" (last point) when it saw them."""
    e = ((odo or {}).get("ends") or {}).get(str(jid))
    return dict(site, a=[e[1], e[2]], b=[e[3], e[4]]) if e else site


def clean_ends(site):
    """The shape check of "a" and "b" in a stamp -> only what is there and sane."""
    out = {}
    for k in ("a", "b"):
        v = site.get(k)
        if isinstance(v, (list, tuple)) and len(v) == 2 and None not in [_num(x, None) for x in v] \
                and all(abs(x) <= 100000 for x in v):
            out[k] = [round(float(x), 1) for x in v]
    return out


def check_place(job, site, c, ts):
    """ValueError when the feed of a job did not start near the pickup or end at the last stop. What the feed missed
    (a dropped connection) is added to the distance allowed; a stamp without points is not judged."""
    r = settings(c, ts)
    if r is None or not isinstance(site, dict):
        return
    miss = max(0.0, _num(job.get("route_km"), 0.0) - _num(site.get("km"), 0.0)) * 1000.0
    pts = clean_ends(site)
    for key, stop, cap, why in (("b", (job.get("drops") or [None])[-1], r["end_m"], "end at the last stop"),
                                ("a", job.get("pickup"), r["start_m"], "start at the pickup")):
        if key in pts and isinstance(stop, dict) and "x" in stop and "z" in stop:
            if math.hypot(pts[key][0] - stop["x"], pts[key][1] - stop["z"]) > cap + miss:
                raise ValueError(f"job not paid: the drive did not {why}")
