"""The app updates itself (7.3). Nothing happens without a click on Update.

latest.json next to the zips says the newest version: {"version", "zip", "size", "sha256", "news": [[en, es], ...]}.
Click: download the zip to APP_HOME, compare size + sha256, unpack the four known files next to the app as .new, swap
(the running exe may be renamed, not deleted: it becomes .old) and start again. Any error puts the old files back.
Only https on our own download host, also after a redirect."""
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile

HOST = "downloads.chilleddvs.com"
BASE = f"https://{HOST}/downloads/evo/"
EXE = "ChilledDVS-EVO.exe"
FILES = (EXE, "eifel_world.json", "eifel_cells.json", "READ ME.txt")
MAX_ZIP, MAX_FILE = 150_000_000, 200_000_000
EVERY_S = 1800.0
DONE = "updated.txt"                           # in APP_HOME: the next start opens the News tab


def parts(v):
    return tuple(int(x) for x in v.split("."))


def newer(a, b):
    n = max(len(parts(a)), len(parts(b)))
    pad = lambda v: parts(v) + (0,) * (n - len(parts(v)))
    return pad(a) > pad(b)


def read_info(raw):
    """The checked latest.json, or ValueError."""
    d = json.loads(raw.decode("utf-8"))
    v = d.get("version") if isinstance(d, dict) else None
    if not isinstance(v, str) or not re.fullmatch(r"\d{1,3}(\.\d{1,3}){1,3}", v):
        raise ValueError("version")
    if d.get("zip") != f"ChilledDVS-EVO-v{v}.zip":
        raise ValueError("zip")
    if not isinstance(d.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", d["sha256"]):
        raise ValueError("sha256")
    if type(d.get("size")) is not int or not 0 < d["size"] <= MAX_ZIP:
        raise ValueError("size")
    news = [tuple(x) for x in d.get("news") or [] if isinstance(x, list) and len(x) == 2
            and all(isinstance(t, str) and 0 < len(t) <= 160 for t in x)]
    return {"version": v, "zip": d["zip"], "size": d["size"], "sha256": d["sha256"], "news": news[:5]}


def fetch(url, ua, timeout=20):
    r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua}), timeout=timeout)
    if not r.geturl().startswith(BASE):
        r.close()
        raise ValueError("the download moved to another place")
    return r


def unpack(path, folder):
    """The four files of the zip as <name>.new in folder. Anything else in the zip = no update."""
    with zipfile.ZipFile(path) as z:
        if sorted(i.filename for i in z.infolist()) != sorted(FILES) or any(i.file_size > MAX_FILE for i in z.infolist()):
            raise ValueError("unexpected files in the zip")
        for n in FILES:
            with z.open(n) as src, open(os.path.join(folder, n + ".new"), "wb") as dst:
                while True:
                    b = src.read(1 << 20)
                    if not b:
                        break
                    dst.write(b)
    with open(os.path.join(folder, EXE + ".new"), "rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError("no program in the zip")


def swap(folder, exe):
    """.new over the files, the old ones stay as .old. exe = the name the running app has. All or nothing."""
    moved, names = [], [(n + ".new", exe if n == EXE else n) for n in FILES]
    try:
        for new, name in names:
            dst, old = os.path.join(folder, name), os.path.join(folder, name + ".old")
            if os.path.exists(old):
                os.remove(old)
            had = os.path.exists(dst)
            if had:
                os.rename(dst, old)
            moved.append((dst, old if had else None))
            os.rename(os.path.join(folder, new), dst)
    except OSError:
        for dst, old in reversed(moved):
            try:
                if os.path.exists(dst):
                    os.remove(dst)
                if old:
                    os.rename(old, dst)
            except OSError:
                pass
        clean(folder, exe, (".new",))
        raise


def clean(folder, exe, ends=(".old", ".new")):
    """Remove what an update left behind -> True when nothing is left."""
    left = False
    for n in {exe, *FILES}:
        for e in ends:
            p = os.path.join(folder, n + e)
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:                # the old app is still closing
                    left = True
    return not left


class Updater:
    """state: idle | found | loading | ready | failed. Threads only load; the swap is done by apply() on the main thread."""

    def __init__(self, version, home, ua, folder=None, exe=None, on=None):
        self.version, self.home, self.ua = version, home, ua
        self.on = bool(getattr(sys, "frozen", False)) if on is None else on
        self.folder = folder or os.path.dirname(os.path.abspath(sys.executable))
        self.exe = exe or os.path.basename(sys.executable)
        self.state, self.info, self.pct, self.error = "idle", None, 0, ""
        self.next_at, self.busy = 0.0, False
        self.clean_until = time.time() + 90.0
        self.clean_at = time.time() + 5.0

    def just_updated(self):
        """Once, at the first start after an update."""
        p = os.path.join(self.home, DONE)
        try:
            with open(p, encoding="utf-8") as f:
                v = f.read(20).strip()
            os.remove(p)
            return v == self.version
        except OSError:
            return False

    def _thread(self, fn):
        self.busy = True

        def run():
            try:
                fn()
            finally:
                self.busy = False
        threading.Thread(target=run, daemon=True).start()

    def tick(self, now):
        if not self.on:
            return
        if self.clean_at <= now < self.clean_until and self.state in ("idle", "found"):
            self.clean_at = 1e18 if clean(self.folder, self.exe) else now + 5.0
        if self.state in ("idle", "found") and not self.busy and now >= self.next_at:
            self.next_at = now + EVERY_S
            self._thread(self.check)

    def check(self):
        try:
            with fetch(f"{BASE}latest.json?t={int(time.time())}", self.ua) as r:
                info = read_info(r.read(20000))
        except Exception:                      # no internet or no file: the app works as it is
            return
        if self.state in ("idle", "found") and newer(info["version"], self.version):
            self.info, self.state = info, "found"

    def start(self):
        if self.info and self.state in ("found", "failed") and not self.busy:
            self.state, self.pct, self.error = "loading", 0, ""
            self._thread(self.load)

    def load(self):
        i, part = self.info, os.path.join(self.home, "update.zip.part")
        try:
            os.makedirs(self.home, exist_ok=True)
            h, n = hashlib.sha256(), 0
            with fetch(f"{BASE}{i['zip']}?v={i['version'].replace('.', '')}", self.ua) as r, open(part, "wb") as f:
                while True:
                    b = r.read(1 << 17)
                    if not b:
                        break
                    n += len(b)
                    if n > i["size"]:
                        raise ValueError("too big")
                    h.update(b)
                    f.write(b)
                    self.pct = int(100 * n / i["size"])
            if n != i["size"] or h.hexdigest() != i["sha256"]:
                raise ValueError("the download is not complete")
            unpack(part, self.folder)
            self.state = "ready"
        except Exception as e:
            clean(self.folder, self.exe, (".new",))
            self.error, self.state = repr(e), "failed"
        finally:
            try:
                os.remove(part)
            except OSError:
                pass

    def apply(self):
        """The swap -> True: start the app again now."""
        try:
            swap(self.folder, self.exe)
        except OSError as e:
            self.error, self.state = repr(e), "failed"
            return False
        self.state = "done"
        try:
            with open(os.path.join(self.home, DONE), "w", encoding="utf-8") as f:
                f.write(self.info["version"])
        except OSError:
            pass
        return True
