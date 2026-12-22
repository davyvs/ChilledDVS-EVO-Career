"""The app's log and the "Something is wrong" zip (21/12/2026).

* start_log(home): what the app prints also goes to home/app.log (the session before it: app_prev.log), one line with
  a time each, at most LOG_MAX per file. The 50-a-second "drifting" line is left out. Nothing here may stop the app.
* scrub(text, secrets, names): takes out keys, tokens, Steam IDs, IP and mail addresses, the Windows user and PC name,
  web address queries, sign-in codes and driver names.
* make_report(home, ...): the zip, made on this PC and never sent anywhere: the player gives it to us himself. Every
  file is scrubbed and then checked again; a file that still shows something private is left out."""
import os
import re
import sys
import threading
import time
import zipfile

LOG_NAME, LOG_PREV = "app.log", "app_prev.log"
LOG_MAX = 400_000                          # bytes per file; the oldest file goes when a new one starts
LINE_MAX = 600
KEEP_REPORTS = 5
SECRET_KEY = re.compile(r"secret|token|key|password|_fp$", re.I)
NOT_SECRET = ("menu_key", "drag_accept_key", "drag_decline_key")       # "F7" is no secret

_HEX = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{16,}(?![0-9A-Za-z])")
_LONG = re.compile(r"(?=[A-Za-z_\-]*\d)[A-Za-z0-9_\-]{32,}")
_ID = re.compile(r"(?<!\d)\d{15,20}(?!\d)")
_IP4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
_IP6 = re.compile(r"(?<![0-9A-Za-z:])(?:(?:[0-9A-Fa-f]{1,4}:){4,7}[0-9A-Fa-f]{1,4}|(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4})*)?"
                  r"::[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4})*)(?![0-9A-Za-z:])")
_MAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_QUERY = re.compile(r"(https?://[^\s\"'?]+)\?[^\s\"']*")
_HOME = re.compile(r"([A-Za-z]:[\\/]+Users[\\/]+)(?:[^\\/\"'\r\n]+(?=[\\/])|[^\\/\s\"']+)", re.I)
_CODE = re.compile(r"(type this code on the page:\s*)\S+", re.I)
PATTERNS = ((_QUERY, r"\1?<cut>"), (_MAIL, "<mail>"), (_CODE, r"\1<code>"), (_HOME, r"\1<user>"), (_ID, "<id>"),
            (_HEX, "<key>"), (_LONG, "<key>"), (_IP4, "<ip>"), (_IP6, "<ip>"))


def _words(items, least, s):
    """One regex for the texts of a list that are in s, as whole words, longest first; None when there is none. (Only
    those in s: a regex of 500 names for every log line would hold up the HUD.) "driver" itself is nobody's name."""
    ws = {x.strip() for x in items or () if isinstance(x, str)}
    ws = sorted((w for w in ws if len(w) >= least and w != "driver" and w in s), key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in ws) + r")(?!\w)") if ws else None


def secrets_of(c):
    """The secret values of the settings dict (relay key, sign-in token, fingerprints)."""
    return [str(v) for k, v in (c.items() if isinstance(c, dict) else ()) if isinstance(k, str) and k not in NOT_SECRET
            and SECRET_KEY.search(k) and isinstance(v, str) and len(v.strip()) >= 4]


def pc_words():
    """The Windows user and PC name (they identify somebody)."""
    out = [os.environ.get("USERNAME"), os.environ.get("COMPUTERNAME"), os.path.basename(os.environ.get("USERPROFILE") or "")]
    return [x for x in out if x and len(x) >= 3 and x.lower() != "driver"]


def scrub(text, secrets=(), names=()):
    s = str(text or "")
    for v in sorted({x.strip() for x in secrets if isinstance(x, str) and len(x.strip()) >= 4}, key=len, reverse=True):
        s = s.replace(v, "<key>")
    for rx, to in PATTERNS:
        s = rx.sub(to, s)
    for w in pc_words():
        s = re.sub(r"(?<!\w)" + re.escape(w) + r"(?!\w)", "<pc>", s, flags=re.I)
    rx = _words(names, 2, s)
    return rx.sub("<driver>", s) if rx else s


def leaks(text, secrets=(), names=()):
    """True when scrubbing would still change the text."""
    return scrub(text, secrets, names) != str(text or "")


# ------------------------------------------------------------------------------------------------------- the log
class Log:
    """app.log: whole lines, from any thread; full = moved to app_prev.log and started again."""

    def __init__(self, home, clock=time.time):
        self.path, self.prev, self.clock = os.path.join(home, LOG_NAME), os.path.join(home, LOG_PREV), clock
        self.lock, self.f, self.size, self.last = threading.Lock(), None, 0, ("", 0)
        self.secrets, self.names = [], ()                    # evo_appstart fills both
        try:
            os.makedirs(home, exist_ok=True)
            self._new()
        except OSError:
            self.f = None

    def _new(self):
        if self.f is not None:
            self.f.close()
            self.f = None
        if os.path.exists(self.path):
            os.replace(self.path, self.prev)
        self.f, self.size = open(self.path, "w", encoding="utf-8", errors="replace"), 0

    def line(self, text):
        text = text.rsplit("\r", 1)[-1].rstrip()
        if not text.strip() or text.startswith("  drifting:"):
            return
        with self.lock:
            if self.f is None:
                return
            try:
                if text == self.last[0]:                 # an error that comes back every 10 s: counted, not repeated
                    self.last = (text, self.last[1] + 1)
                    return
                if self.last[1]:
                    self._write(f"(the line above came {self.last[1]} more times)")
                self.last = (text, 0)
                self._write(scrub(text[:LINE_MAX], self.secrets, self.names))
            except (OSError, ValueError):
                self.f = None

    def _write(self, text):
        out = time.strftime("%m-%d %H:%M:%S ", time.localtime(self.clock())) + text + "\n"
        if self.size + len(out) > LOG_MAX:
            self._new()
        self.f.write(out)
        self.f.flush()
        self.size += len(out)

    def close(self):
        with self.lock:
            if self.f is not None:
                self.f.close()
                self.f = None


class Tee:
    """Stands in for sys.stdout / sys.stderr: prints as before and hands whole lines to the log."""

    def __init__(self, out, log):
        self._out, self._log, self._buf = out, log, ""

    def write(self, s):
        n = self._out.write(s) if self._out is not None else len(s)      # first: its UnicodeEncodeError is the caller's
        try:
            self._buf += s
            if "\n" in self._buf:
                *lines, self._buf = self._buf.split("\n")
                for x in lines:
                    self._log.line(x)
            elif len(self._buf) > 4000:
                self._buf = self._buf.rsplit("\r", 1)[-1][-1000:]
        except Exception:                                                # noqa: BLE001 - a log never stops the app
            self._buf = ""
        return n

    def flush(self):
        if self._out is not None:
            self._out.flush()

    def __getattr__(self, name):
        return getattr(self.__dict__["_out"], name)


LOG = None


def start_log(home):
    """Live mode, once: stdout and stderr also go to home/app.log. -> the Log. Never raises."""
    global LOG
    if LOG is None:
        try:
            LOG = Log(home)
            sys.stdout, sys.stderr = Tee(sys.stdout, LOG), Tee(sys.stderr, LOG)
        except Exception:                                                # noqa: BLE001
            LOG = None
    return LOG


# ------------------------------------------------------------------------------------------------------- the zip
def _tail(path, n=LOG_MAX):
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - n))
            return f.read(n).decode("utf-8", "replace")
    except OSError:
        return ""


def make_report(home, summary, settings=None, secrets=(), names=(), now=None):
    """home/reports/EVO-app-report-<time>.zip with report.txt (summary), settings.txt and the two logs. -> its path.
    OSError when it cannot be written."""
    now = time.time() if now is None else now
    folder = os.path.join(home, "reports")
    os.makedirs(folder, exist_ok=True)
    plain = {k: v for k, v in sorted((settings or {}).items()) if isinstance(k, str)
             and (k in NOT_SECRET or not SECRET_KEY.search(k)) and (v is None or isinstance(v, (bool, int, float, str)))}
    files = {"report.txt": summary, "settings.txt": "\n".join(f"{k} = {v}" for k, v in plain.items()),
             LOG_NAME: _tail(os.path.join(home, LOG_NAME)), LOG_PREV: _tail(os.path.join(home, LOG_PREV))}
    path = os.path.join(folder, time.strftime("EVO-app-report-%Y%m%d-%H%M%S.zip", time.localtime(now)))
    with zipfile.ZipFile(path + ".tmp", "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            text = scrub(text, secrets, names)
            if leaks(text, secrets, names):
                text = "left out: it still showed something private"
            if text:
                z.writestr(name, text)
    os.replace(path + ".tmp", path)
    old = sorted(x for x in os.listdir(folder) if x.startswith("EVO-app-report-") and x.endswith(".zip"))
    for x in old[:-KEEP_REPORTS]:
        try:
            os.remove(os.path.join(folder, x))
        except OSError:
            pass
    return path
