"""EVO Career checkpoints (2026-12-21, 500 drivers): the career is folded from two append-only files, oldest line first.
With months of play a full fold takes a minute, and one runs at every action. This module keeps the state of the fold
as it stood a few hours, a day and a week ago, so a compute only folds the lines after it.

A checkpoint is only a shortcut, never a source: the journal and the ledger stay the truth, every checkpoint can be
deleted at any time, and the engine then folds everything again. It is used only when all of this holds:
  - the bytes of both files it was made from are the same (hash of the whole old part, so any edit to an old line,
    a rebuilt or a trimmed file counts), and
  - the config, the route names, the engine and module files, the world files, Python and the time zone are the same, and
  - no newer line belongs before it (a late line), and no newer line changes something the old part looked up ahead of
    time (an event around an old fine, the car driven at an old pay).
Otherwise an older checkpoint is tried, then the full fold. Any error in here means the full fold too.

evo_career.py is the only user. Pure stdlib. The files (career_ckpt_*.bin in career_ckpt/ next to the exports) hold Steam IDs, like the
journal: home only, never pushed. They are read with a loader that builds plain data only.

Config (all optional): "engine": {"checkpoints": true, "min_entries": 5000}}.
By hand, next to the engine: `python evo_ckpt.py check` folds both ways and compares; `python evo_ckpt.py drop` deletes
the checkpoints."""
import array
import collections
import contextlib
import fractions
import gc
import hashlib
import io
import json
import os
import pickle
import platform
import struct
import threading
import time
import types

VERSION = 1                             # bump when the state's shape changes
MAGIC = b"EVOCKPT1"
LEVELS = ((3 * 3600, 1500), (30 * 3600, 6000), (8 * 86400, 30000))     # (seconds behind the newest line, lines that
#                                       must have passed the old checkpoint of the level before a new one is written)
MIN_ENTRIES = 5000                      # below this a full fold is quick: no checkpoint is read or written
KEEP_S = 90                             # the parsed files are kept in memory this long after their last use
OUT_KEYS = ("engine",)                  # config keys that change no result


@contextlib.contextmanager
def no_gc():
    """Millions of small objects are made and none is garbage: the collector would only walk them again and again."""
    was = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was:
            gc.enable()


# ------------------------------------------------------------------------------------------------ the two files
class Log(list):
    """all_entries(): the journal's entries, then the ledger's, and which bytes they came from. A plain list to
    everybody else; `log + [entry]` keeps the origin of the old part."""
    files = None                        # (journal _File, ledger _File)
    nj = nl = 0                         # entries of each file
    solid = False                       # both files end in a whole line and nothing was added

    def __add__(self, other):
        out = Log(self)
        out.files, out.nj, out.nl = self.files, self.nj, self.nl
        list.extend(out, other)
        return out


class _File:
    """One journal file: the entries of its whole lines and the hash of those bytes."""

    def __init__(self, path):
        self.path, self.end, self.n, self.bad = path, 0, 0, 0
        self.rows, self.hash, self.marks, self.stat = [], hashlib.blake2b(digest_size=20), {}, None
        self.tail, self.tail_bad = [], 0

    def digest_at(self, off):
        """The hash of the first `off` bytes, or None when the file does not have that many whole lines."""
        if off > self.end:
            return None
        if off not in self.marks:
            h = hashlib.blake2b(digest_size=20)
            with open(self.path, "rb") as f:
                _feed(h, f, off)
            self.marks[off] = h.hexdigest()
        return self.marks[off]


def _feed(h, f, n):
    while n > 0:
        b = f.read(min(n, 1 << 22))
        if not b:
            return False
        h.update(b)
        n -= len(b)
    return True


def _parse(data):
    """The lines of `data` exactly as evo_career.read_jsonl reads them -> (entries, unreadable lines)."""
    out, bad = [], 0
    for line in io.TextIOWrapper(io.BytesIO(data), encoding="utf-8", errors="replace"):
        line = line.replace("\x00", "").strip()
        if line:
            try:
                v = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if isinstance(v, dict):
                out.append(v)
            else:
                bad += 1
    return out, bad


_FILES = {}
_LOCK = threading.RLock()
_TIMER = [None, 0.0]


def _forget():
    with _LOCK:
        left = _TIMER[1] - time.monotonic()
        if left > 0.5:
            _arm(left)
        else:
            _FILES.clear()
            _MEM.clear()
            _TIMER[0] = None


def _arm(s):
    t = threading.Timer(s, _forget)
    t.daemon = True
    t.start()
    _TIMER[0] = t


def _read(path):
    """The file as it is now. The part read before is hashed again (an edit to it means reading all of it again) and
    only the new lines are parsed. A last line without its newline is read, but not kept: it may still grow."""
    f = _FILES.get(path) or _File(path)
    try:
        st = os.stat(path)
    except OSError:
        _FILES.pop(path, None)
        return _File(path)
    now = (st.st_size, st.st_mtime_ns)
    if f.stat == now:
        return f
    with open(path, "rb") as fh:
        h = hashlib.blake2b(digest_size=20)
        if f.end and not (st.st_size >= f.end and _feed(h, fh, f.end) and h.digest() == f.hash.digest()):
            f, h = _File(path), hashlib.blake2b(digest_size=20)
            fh.seek(0)
        data = fh.read()
    cut = data.rfind(b"\n") + 1
    rows, bad = _parse(data[:cut])
    f.tail, f.tail_bad = _parse(data[cut:])
    h.update(data[:cut])
    f.rows += rows
    f.bad += bad
    f.end, f.n, f.hash, f.stat = f.end + cut, len(f.rows), h, now
    f.marks[f.end] = h.hexdigest()
    _FILES[path] = f
    return f


def load(journal, ledger, skipped=None):
    """-> the Log of both files. skipped: evo_career.SKIPPED (unreadable lines per path)."""
    with _LOCK, no_gc():
        a, b = _read(journal), _read(ledger)
        out = Log(a.rows)
        list.extend(out, a.tail)
        list.extend(out, b.rows)
        list.extend(out, b.tail)
        # the objects go on being used by this Log when a later read replaces them: only counts are kept here
        out.files = (_view(a), _view(b))
        out.nj, out.nl = len(a.rows) + len(a.tail), len(b.rows) + len(b.tail)
        out.solid = not (a.tail or b.tail or a.tail_bad or b.tail_bad)
        if skipped is not None:
            skipped[journal], skipped[ledger] = a.bad + a.tail_bad, b.bad + b.tail_bad
        _TIMER[1] = time.monotonic() + KEEP_S
        if _TIMER[0] is None:
            _arm(KEEP_S)
        return out


def _view(f):
    v = types.SimpleNamespace(path=f.path, n=f.n, end=f.end, digest=f.marks.get(f.end) or f.hash.hexdigest(), file=f)
    return v


# ------------------------------------------------------------------------------------------------ the state's bytes
class _Pickler(pickle.Pickler):
    """Plain data as it is; the engine's three small classes (a driver's P2 state, a licence, its rules) as named rows
    that evo_career builds again. Anything else that is code fails: no checkpoint is then written."""

    def reducer_override(self, o):
        n = type(o).__name__
        if n == "_Drv":
            return types.SimpleNamespace, (), {"_evo": n, "v": {k: getattr(o, k) for k in o.__slots__}}
        if n == "Licence":
            return types.SimpleNamespace, (), {"_evo": n, "day": getattr(o.r, "day", None),
                                               "v": {k: v for k, v in vars(o).items() if k != "r"}}
        return NotImplemented


_SAFE = {("types", "SimpleNamespace"): types.SimpleNamespace, ("fractions", "Fraction"): fractions.Fraction,
         ("collections", "deque"): collections.deque, ("builtins", "set"): set,
         ("array", "_array_reconstructor"): array._array_reconstructor, ("array", "array"): array.array,
         ("builtins", "frozenset"): frozenset, ("builtins", "bytearray"): bytearray}


class _Unpickler(pickle.Unpickler):
    def find_class(self, module, name):
        try:
            return _SAFE[(module, name)]
        except KeyError:
            raise pickle.UnpicklingError(f"not career data: {module}.{name}") from None


def dumps(o):
    b = io.BytesIO()
    _Pickler(b, 5).dump(o)
    return b.getvalue()


def loads(b):
    return _Unpickler(io.BytesIO(b)).load()


_MEM = {}                               # path -> ((size, mtime), header, body or None): at most one body is kept


def _digest(b):
    return hashlib.blake2b(b, digest_size=20).digest()


def _keep(path, key, head, body):
    if body is not None:
        for k, v in list(_MEM.items()):
            _MEM[k] = (v[0], v[1], None)
    _MEM[path] = (key, head, body)


def _write(path, head, body):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h = dumps(head)
    tmp = f"{path}.{os.getpid()}-{threading.get_ident()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(MAGIC + struct.pack("<QQ", len(h), len(body)) + _digest(h) + _digest(body))
            f.write(h)
            f.write(body)
        os.replace(tmp, path)
    except OSError:                     # disk full, or another process reads the old one just now: next time
        _remove(tmp)
        raise
    st = os.stat(path)
    _keep(path, (st.st_size, st.st_mtime_ns), head, body)


def _remove(path):
    _MEM.pop(path, None)
    try:
        os.remove(path)
    except OSError:
        pass


def _open(path, body=False):
    """-> the header (body=True: the state's bytes), or None: no file, a torn or damaged one, another version."""
    try:
        st = os.stat(path)
        key = (st.st_size, st.st_mtime_ns)
        hit = _MEM.get(path)
        if hit and hit[0] == key and (hit[2] is not None or not body):
            return hit[2] if body else hit[1]
        with open(path, "rb") as f:
            top = f.read(64)
            if top[:8] != MAGIC:
                return None
            nh, nb = struct.unpack("<QQ", top[8:24])
            if nh + nb + 64 != st.st_size:
                return None
            h = f.read(nh)
            if _digest(h) != top[24:44]:
                return None
            head, data = loads(h), None
            if body:
                data = f.read(nb)
                if _digest(data) != top[44:64]:
                    return None
        _keep(path, key, head, data)
        return data if body else head
    except Exception:                   # noqa: BLE001 - a bad file is no checkpoint
        _MEM.pop(path, None)
        return None


# ------------------------------------------------------------------------------------------------ choosing one
def settings(c):
    e = c.get("engine") if isinstance(c, dict) and isinstance(c.get("engine"), dict) else {}

    def num(k, d):
        v = e.get(k)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else d
    lv = e.get("levels")
    return {"on": e.get("checkpoints", True) is True, "min": num("min_entries", MIN_ENTRIES),
            "levels": [tuple(x) for x in lv] if isinstance(lv, list) and lv else LEVELS}


def fingerprint(c, names, files, more):
    """Everything besides the two journals that the fold reads."""
    st = []
    for p in files:
        try:
            s = os.stat(p)
            st.append([p, s.st_size, s.st_mtime_ns])
        except OSError:
            st.append([p, None, None])
    doc = [VERSION, platform.python_version(), time.tzname, time.timezone, time.altzone, st,
           {k: v for k, v in c.items() if k not in OUT_KEYS}, sorted((str(k), str(v)) for k, v in (names or {}).items()), more]
    return hashlib.blake2b(json.dumps(doc, ensure_ascii=False).encode("utf-8", "surrogatepass"), digest_size=20).hexdigest()


def sort_key(e):
    """evo_career's fold order."""
    try:
        seq = int(e.get("seq"))
    except (TypeError, ValueError):
        seq = 0
    return str(e.get("ts") or ""), seq, str(e.get("sig") or "")


class Run:
    """One compute with checkpoints. state: the restored state or None. walk(get): the entries to fold, in order."""

    def __init__(self, log, key, folder, cfg, today, now, ok, blocks):
        self.log, self.key, self.dir, self.cfg = log, key, folder, cfg
        self.today, self.now, self.ok = today, now, ok
        self.state, self.head, self.new, self.seen = None, None, [], None
        self.bad, self.skipped, self.at, self.saved, self.level = [], 0, None, [], None
        heads = []
        for i in range(len(cfg["levels"])):
            got = _open(self.path(i))
            heads.append(got if got and self._fits(got) else None)
        self.heads = heads
        for i in range(len(heads)):     # the newest that fits
            if heads[i] is None:
                continue
            new = self._new(heads[i], blocks)
            if new is None:
                self.heads[i] = None
                continue
            try:
                with no_gc():
                    self.state = loads(_open(self.path(i), True))
            except Exception:           # noqa: BLE001 - damaged: away with it, or every compute would trip over it again
                _remove(self.path(i))
                self.heads[i] = None
                continue
            self.head, self.level = heads[i], i
            self.new, self.skipped = new
            break
        self._plan()

    def path(self, i):
        return os.path.join(self.dir, f"career_ckpt_{self.key[:10]}_{i}.bin")

    def _fits(self, h):
        fj, fl = self.log.files
        try:
            if h["key"] != self.key or h["now"] > self.now:
                return False
            if not (h["day"] < h["today"] and h["day"] < self.today) and h["today"] != self.today:
                return False            # the old part reached its "today": good for that day only
            return (h["nj"] <= fj.n and h["nl"] <= fl.n and fj.file.digest_at(h["ej"]) == h["dj"]
                    and fl.file.digest_at(h["el"]) == h["dl"])
        except (KeyError, TypeError, OSError):
            return False

    def _new(self, h, blocks):
        """The entries that came after checkpoint h was made -> ([those to fold], damaged ones among the rest), None
        when one of them belongs before the checkpoint or changes what the old part looked up."""
        log, nj = self.log, self.log.nj
        new, out, bad, cut = log[h["nj"]:nj] + log[nj + h["nl"]:], [], 0, tuple(h["cut"])
        for e in new:
            if sort_key(e) > cut:
                out.append(e)
            elif self.ok(e):
                return None
            else:
                bad += 1                # a damaged line only counts, wherever it sorts
        if blocks(new, h["asked"], lambda: {e.get("sig") for e in log[:h["nj"]]} | {e.get("sig") for e in log[nj:nj + h["nl"]]}):
            return None
        return out, bad

    # -------------------------------------------------------------------------------- what is folded, what is saved
    def _plan(self):
        """The rows still to fold as (key, position in the log, entry), in fold order, and where to save."""
        log, h = self.log, self.head
        if h is None:
            idx = range(len(log))
        else:
            nj = log.nj
            idx = list(h["hj"]) + list(range(h["nj"], nj)) + [nj + i for i in h["hl"]] + list(range(nj + h["nl"], len(log)))
        rows = [(sort_key(log[i]), i) for i in idx]
        if h is not None:
            cut = tuple(h["cut"])
            self.bad = [i if i < h["nj"] else log.nj + (i - h["nj"]) for i in h["bad"]]
            self.bad += [i for k, i in rows if k <= cut]            # damaged lines that came in later (see _new)
            rows = [r for r in rows if r[0] > cut]
        rows.sort(key=lambda r: r[0])
        self.rows, self.saves = rows, {}
        if not (log.solid and rows and len(log) == log.nj + log.nl):
            return
        newest = min(self.now, next((t for t in (_epoch(r[0][0]) for r in reversed(rows)) if t and t <= self.now), self.now))
        used = set()
        for i, (lag, step) in enumerate(self.cfg["levels"]):
            lim = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(newest - lag))
            k = _first(rows, lim)
            if k <= 0 or k in used:
                continue
            old = self.heads[i]
            before = len(log) - len(rows) + k                       # lines in front of the new cut
            if old is None or before - old["count"] >= max(1, step):
                self.saves.setdefault(k, i)
                used.add(k)

    def walk(self, get):
        """Yields the entries in fold order; at a planned place the state so far (get()) becomes a checkpoint."""
        for n, (_key, i) in enumerate(self.rows):
            if n in self.saves:
                self._save(self.saves[n], n, get)
            self.at = i
            yield self.log[i]
        self.at = None

    def damaged(self):
        self.bad.append(self.at)

    def seen_sigs(self):
        """The sigs folded before the checkpoint."""
        h, log = self.head, self.log
        skip = set(h["hj"]) | {log.nj + i for i in h["hl"]} | set(self.bad)
        nj, nl, off = h["nj"], h["nl"], log.nj
        out = {e.get("sig") for i, e in enumerate(log[:nj]) if i not in skip}
        out |= {e.get("sig") for i, e in enumerate(log[off:off + nl], off) if i not in skip}
        return out

    def _save(self, level, n, get):
        try:
            with no_gc():
                if n < len(self.rows) and self.rows[n][0] == self.rows[n - 1][0]:
                    return              # two lines with one key: never cut between them
                st, day, asked = get()
                log, fj, fl = self.log, *self.log.files
                held = sorted(i for _k, i in self.rows[n:])
                head = {"key": self.key, "now": self.now, "today": self.today, "day": day, "cut": self.rows[n - 1][0],
                        "nj": fj.n, "ej": fj.end, "dj": fj.digest, "nl": fl.n, "el": fl.end, "dl": fl.digest,
                        "hj": [i for i in held if i < log.nj], "hl": [i - log.nj for i in held if i >= log.nj],
                        "bad": [i if i < log.nj else fj.n + (i - log.nj) for i in self.bad],
                        "count": len(log) - len(self.rows) + n, "asked": asked}
                body = dumps(st)
                self._shift(level)
                _write(self.path(level), head, body)
                self.heads[level] = head
                _tidy(self.dir, self.key[:10])
                self.saved.append(level)
        except Exception as ex:         # noqa: BLE001 - no checkpoint this time; the fold goes on
            self.error = f"{type(ex).__name__}: {ex}"[:200]

    def discard(self):
        """The checkpoint of this compute failed in the fold: this config's set starts over."""
        for i in range(len(self.cfg["levels"])):
            _remove(self.path(i))

    def _shift(self, i):
        """The checkpoint that is about to be replaced moves one level back when that one is due: the older levels
        stay fresh without ever being folded again."""
        lv, h = self.cfg["levels"], self.heads[i]
        if h is None or i + 1 >= len(lv) or i + 1 in self.saves.values():
            return
        up = self.heads[i + 1]
        if up is None or h["count"] - up["count"] >= max(1, lv[i + 1][1]):
            self._shift(i + 1)
            os.replace(self.path(i), self.path(i + 1))
            hit = _MEM.pop(self.path(i), None)
            if hit:
                _MEM[self.path(i + 1)] = hit
            self.heads[i + 1], self.heads[i] = h, None

    error = ""


def _first(rows, ts):
    lo, hi = 0, len(rows)
    while lo < hi:
        m = (lo + hi) // 2
        if rows[m][0][0] < ts:
            lo = m + 1
        else:
            hi = m
    return lo


def _epoch(ts):
    try:
        return time.mktime(time.strptime(ts[:19], "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return 0.0


def check(ec, names=None, now=None):
    """The career with a checkpoint against a full fold -> (same, text). A difference writes BAD next to the
    checkpoints: none is used again until that file is deleted."""
    c, now = ec.config(), now or time.time()
    log = ec.all_entries()
    if names is None:                       # the names the board, the site and the relay compute with: other names, other checkpoints
        names = ec._learned_names(log, c, ec._merged_names(None))
    docs, info = [], {}
    for entries in (log, list(log)):
        r = ec.compute(entries, c, names, now)
        info = info or dict(ec.LAST_CKPT)
        out = [ec.export_doc(r, c, ""), ec.private_doc(r, c)]
        for d in out:
            d.pop("updated", None)
        docs.append(json.dumps(out, ensure_ascii=False))
    if info.get("level") is None:
        return True, "no checkpoint fits now: nothing to compare" + (f" ({info['error']})" if info.get("error") else "")
    if docs[0] == docs[1]:
        return True, f"same: {info['folded']} of {len(log)} lines folded from checkpoint {info['level']}"
    folder = os.path.join(os.path.dirname(os.path.abspath(ec.EXPORT)), "career_ckpt")
    with open(os.path.join(folder, "BAD"), "w", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S"))
    return False, "DIFFERENT: checkpoints are off until career_ckpt/BAD is deleted"


def _tidy(folder, key):
    """Two sets at most: this config's (and route names') and the one used before it, for a day: a process that
    still holds the old names must not make the other one start over."""
    old = {}
    for n in os.listdir(folder):
        if n.endswith(".tmp"):          # left by a process that was killed while it wrote (100 MB each)
            try:
                if os.path.getmtime(os.path.join(folder, n)) < time.time() - 3600:
                    os.remove(os.path.join(folder, n))
            except OSError:
                pass
            continue
        if n.startswith("career_ckpt_") and not n.startswith(f"career_ckpt_{key}_"):
            t = os.path.getmtime(os.path.join(folder, n))
            old.setdefault(n.split("_")[2], []).append((t, n))
    rank = sorted(old.values(), key=max, reverse=True)
    for i, lst in enumerate(rank):
        if i or max(lst)[0] < time.time() - 86400:
            for _t, n in lst:
                _MEM.pop(os.path.join(folder, n), None)
                os.remove(os.path.join(folder, n))


def drop(folder):
    """Deletes every checkpoint in the folder."""
    try:
        names = [n for n in os.listdir(folder) if n.startswith("career_ckpt_")]
    except OSError:
        return
    for n in names:
        _MEM.pop(os.path.join(folder, n), None)
        try:
            os.remove(os.path.join(folder, n))
        except OSError:
            pass


if __name__ == "__main__":
    import sys

    import evo_career as _ec
    if sys.argv[1:] == ["check"]:
        _ok, _text = check(_ec, _ec._merged_names({}))
        print(_text)
        sys.exit(0 if _ok else 1)
    elif sys.argv[1:] == ["drop"]:
        drop(os.path.join(os.path.dirname(os.path.abspath(_ec.EXPORT)), "career_ckpt"))
    else:
        print(__doc__)
