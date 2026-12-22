"""Wheel and controller buttons for the ChilledDVS EVO app (the phone, evo_phone). Read only, through Windows' own
XInput (game pads) and WinMM joysticks (wheels, button boxes) with ctypes; nothing is ever sent to the game.

A button is a code: "x:a" (XInput pad) or "j046dc24f:b7" (joystick by its USB ids; b1..b32, d-pad up/right/down/left).
Pads.poll() is one look at every device; PadReader does that on its own thread, and only while somebody needs it
(the phone is open, a button is being learned, or an "open" button is set): else it sleeps and costs nothing.

Known limits: WinMM shows 32 buttons of a device and 16 devices; the game sees the same presses, an app cannot hide
them. So a joystick has no ready OK / Back button (on many wheels button 1 and 2 are the gear paddles): the player
picks them. Its d-pad works at once.
"""
import collections
import ctypes
import math
import re
import threading
import time

ACTIONS = ("open", "up", "down", "left", "right", "ok", "back")
DIRS = ("up", "right", "down", "left")
X_BITS = (("up", 0x1), ("down", 0x2), ("left", 0x4), ("right", 0x8), ("start", 0x10), ("select", 0x20), ("ls", 0x40),
          ("rs", 0x80), ("lb", 0x100), ("rb", 0x200), ("a", 0x1000), ("b", 0x2000), ("x", 0x4000), ("y", 0x8000))
X_OK = {"a": "ok", "b": "back"}
CODE_RE = re.compile(r"^(x:[a-z]{1,6}|j[0-9a-f]{8}:(b([1-9]|[12]\d|3[0-2])|up|right|down|left))$")
POLL_OPEN_S, POLL_IDLE_S, SCAN_S = 0.03, 0.05, 4.0   # looks while in use / only waiting for "open" / for new devices
REPEAT_AFTER_S, REPEAT_S = 0.45, 0.13                 # a held d-pad repeats
SAME_S = 0.08                                         # one press seen by XInput and WinMM both counts once
STICK_MIN = 0.45


def clean_binds(v):
    """{action: code} from a settings file: known actions, real codes, a code for one action only."""
    out = {}
    for a in ACTIONS:
        code = v.get(a) if isinstance(v, dict) else None
        if isinstance(code, str) and CODE_RE.match(code) and code not in out.values():
            out[a] = code
    return out


def bind(binds, action, code):
    """binds with action on code (taken from the action that had it). Junk changes nothing."""
    out = {a: c for a, c in clean_binds(binds).items() if c != code or a == action}
    if action in ACTIONS and isinstance(code, str) and CODE_RE.match(code):
        out[action] = code
    return clean_binds(out)


def action_of(code, binds):
    """-> (action, picked): what a press of code means; picked: the player chose it (else it is ready-made: a d-pad, A and
    B of a pad). A ready-made one goes away once the player picked another button of the same device for it."""
    for a, c in binds.items():
        if c == code:
            return a, True
    dev, _, key = str(code).partition(":")
    a = key if key in DIRS else X_OK.get(key) if dev == "x" else None
    if a is None or str(binds.get(a, "")).partition(":")[0] == dev:
        return None, False
    return a, False


def code_name(code):
    """Short words for a code: "Pad A", "Button 7", "D-pad up"."""
    dev, _, key = str(code or "").partition(":")
    if key in DIRS:
        return f"D-pad {key}"
    if dev == "x":
        return f"Pad {key.upper()}"
    return f"Button {key[1:]}" if key.startswith("b") else ""


# ------------------------------------------------------------------------------------------------ Windows
class _XPAD(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("buttons", ctypes.c_uint16), ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte),
                ("lx", ctypes.c_short), ("ly", ctypes.c_short), ("rx", ctypes.c_short), ("ry", ctypes.c_short)]


class _JOYINFOEX(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in ("size", "flags", "x", "y", "z", "r", "u", "v", "buttons", "number", "pov",
                                               "res1", "res2")]


class _JOYCAPS(ctypes.Structure):
    _fields_ = [("mid", ctypes.c_uint16), ("pid", ctypes.c_uint16), ("name", ctypes.c_wchar * 32)] + \
        [(f"u{i}", ctypes.c_uint32) for i in range(19)] + [("reg", ctypes.c_wchar * 32), ("oem", ctypes.c_wchar * 260)]


class WinPads:
    """The two Windows APIs. xinput(i) -> (button bits, rx, ry) or None; joy(i) -> (buttons, pov) or None; joy_id(i)."""
    JOYS = 16

    def __init__(self):
        self.x = self.j = None
        for name in ("xinput1_4", "xinput9_1_0", "xinput1_3"):
            try:
                self.x = ctypes.WinDLL(name).XInputGetState
                self.x.argtypes, self.x.restype = [ctypes.c_uint32, ctypes.POINTER(_XPAD)], ctypes.c_uint32
                break
            except (OSError, AttributeError):
                self.x = None
        try:
            w = ctypes.WinDLL("winmm")
            self.j, self.caps = w.joyGetPosEx, w.joyGetDevCapsW
            self.j.argtypes, self.j.restype = [ctypes.c_uint32, ctypes.POINTER(_JOYINFOEX)], ctypes.c_uint32
            self.caps.argtypes = [ctypes.c_size_t, ctypes.POINTER(_JOYCAPS), ctypes.c_uint32]
            self.caps.restype = ctypes.c_uint32
        except (OSError, AttributeError):
            self.j = None

    def xinput(self, i):
        st = _XPAD()
        if self.x is None or self.x(i, ctypes.byref(st)) != 0:
            return None
        return st.buttons, st.rx / 32767.0, st.ry / 32767.0

    def joy(self, i):
        st = _JOYINFOEX(size=ctypes.sizeof(_JOYINFOEX), flags=0x80 | 0x40)          # buttons and the d-pad only
        if self.j is None or self.j(i, ctypes.byref(st)) != 0:
            return None
        return st.buttons, st.pov

    def joy_id(self, i):
        c = _JOYCAPS()
        if self.j is None or self.caps(i, ctypes.byref(c), ctypes.sizeof(c)) != 0:
            return None
        return f"j{c.mid:04x}{c.pid:04x}"


def pov_dir(pov):
    """The d-pad's angle (1/100 degree) as a direction; between two directions: none (no wrong step on a sloppy push)."""
    return DIRS[pov // 9000] if isinstance(pov, int) and 0 <= pov < 36000 and pov % 9000 == 0 else None


# ------------------------------------------------------------------------------------------------ polling
class Pads:
    """poll(now) -> the codes pressed since the last look. held: every code down now. vec: (x, y) of the right stick or the
    d-pad (y down), None in the middle: the selection wheel reads it."""

    def __init__(self, api=None):
        self.api = api if api is not None else WinPads()
        self.held, self.vec = set(), None
        self._xs, self._js, self._scan = set(), {}, None

    def _devices(self, now):
        if self._scan is not None and now - self._scan < SCAN_S:
            return
        self._scan = now
        self._xs = {i for i in range(4) if self.api.xinput(i) is not None}
        js = {}
        for i in range(self.api.JOYS):
            if self.api.joy(i) is not None:
                dev = self.api.joy_id(i)
                if dev:
                    js[i] = dev
        self._js = js

    def poll(self, now):
        first = self._scan is None
        self._devices(now)
        held, vec = set(), None
        for i in list(self._xs):
            st = self.api.xinput(i)
            if st is None:
                self._xs.discard(i)
                continue
            held.update("x:" + n for n, bit in X_BITS if st[0] & bit)
            if math.hypot(st[1], st[2]) >= STICK_MIN:
                vec = (st[1], -st[2])
        for i, dev in list(self._js.items()):
            st = self.api.joy(i)
            if st is None:
                self._js.pop(i, None)
                continue
            held.update(f"{dev}:b{b + 1}" for b in range(32) if st[0] >> b & 1)
            d = pov_dir(st[1])
            if d:
                held.add(f"{dev}:{d}")
            if vec is None and isinstance(st[1], int) and 0 <= st[1] < 36000:
                a = math.radians(st[1] / 100.0)
                vec = (math.sin(a), -math.cos(a))
        if vec is None:
            x = ("x:right" in held) - ("x:left" in held)
            y = ("x:down" in held) - ("x:up" in held)
            vec = (float(x), float(y)) if x or y else None
        new = sorted(held - self.held, key=lambda c: c[0] != "x")        # XInput first: it names the button better
        self.held, self.vec = held, vec
        return [] if first else new                                     # what was down before we looked is no press


class PadReader:
    """Pads on a thread of its own. want("open" | "idle" | None): how often to look. events() -> [(action, picked)] for the
    binds; learn(action) waits for one press and puts it in learned. never raises; dead API = no events."""

    def __init__(self, pads=None, binds=None, clock=time.monotonic, thread=True):
        self.pads, self.binds, self.clock = pads, clean_binds(binds or {}), clock
        self.mode, self.learning, self.learned = None, None, None
        self.q = collections.deque(maxlen=32)
        self._last, self._rep, self._skip = {}, {}, True
        self._threaded, self._th, self._go = thread, None, threading.Event()

    def want(self, mode):
        if mode == self.mode:
            return
        self.mode = mode
        if mode is None:
            self._go.clear()
            self.q.clear()
            self._rep.clear()
            self._skip = True                       # what is down when we look again is no press
            return
        self._go.set()
        if self._threaded and self._th is None:
            self._th = threading.Thread(target=self._loop, daemon=True, name="pad-reader")
            self._th.start()

    def _loop(self):
        while True:
            self._go.wait()
            try:
                self.step(self.clock())
            except Exception:
                time.sleep(2.0)
            time.sleep(POLL_OPEN_S if self.mode == "open" else POLL_IDLE_S)

    def step(self, now):
        if self.pads is None:
            self.pads = Pads()
        new = self.pads.poll(now)
        if self._skip:
            self._skip, new = False, []
        if self.learning is not None:
            if new:
                self.learned, self.learning = (self.learning, new[0]), None
                self._last = {a: now for a in ACTIONS}                    # the learned press itself does nothing
            return
        for code in new:
            a, picked = action_of(code, self.binds)
            if a is None or now - self._last.get(a, -9.0) < SAME_S:
                continue
            self._last[a] = now
            self.q.append((a, picked))
            if a in DIRS:
                self._rep[code] = (a, picked, now + REPEAT_AFTER_S)
        for code, (a, picked, at) in list(self._rep.items()):
            if code not in self.pads.held:
                del self._rep[code]
            elif now >= at:
                self._rep[code] = (a, picked, now + REPEAT_S)
                if now - self._last.get(a, -9.0) >= SAME_S:
                    self._last[a] = now
                    self.q.append((a, picked))

    def events(self):
        out = []
        while self.q:
            try:
                out.append(self.q.popleft())
            except IndexError:
                break
        return out

    def learn(self, action):
        self.learned, self.learning = None, action if action in ACTIONS else None

    def holding(self, action):
        """The button the player picked for action is down now."""
        return self.pads is not None and self.binds.get(action) in self.pads.held

    def vector(self):
        return self.pads.vec if self.pads is not None else None
