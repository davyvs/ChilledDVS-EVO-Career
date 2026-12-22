#!/usr/bin/env python3
"""
ChilledDVS AC Evo - local DRIFT scorer -> Discord.

Runs on the machine where the AC Evo *game client* is running (your gaming PC),
reads the car's shared-memory telemetry, scores drifts, and posts your best run
to a Discord channel. No server-side plugin needed (Evo doesn't allow them) -
drift only needs your own car's heading + velocity, which the sim shares locally.

MODES
  python evo_drift.py --simulate   # fake a drift run, score it, post to Discord
                                    # (works anywhere - no game needed; for testing)
  python evo_drift.py --probe      # dump live telemetry so we can confirm the
                                    # shared-memory layout on the gaming PC
  python evo_drift.py --drag-demo  # the drag windows with made-up data (no game, no network)
  python evo_drift.py --career-demo   # the EVO Career strip with made-up data (no game, no network)
  python evo_drift.py --career-check  # one GET of your public career card, printed (no game)
  python evo_drift.py --menu-demo     # the F7 career menu with made-up data (no game, no network)
                                      #   --signed-out: as without a drag token; --seconds N: close after N s
                                      #   --no-crew: the demo driver is not in a crew (Drive > Crew shows Join / Apply / Found)
                                      #   --crew-member: a member of a crew somebody else leads (default 5.2: he leads one)
  python evo_drift.py --rp-demo       # 6.0: EVO Roleplay (HUD, F7 > Drive/Driver/Police) on a made-up drive (no game, no network)
                                      #   --seconds N: close after N s
  python evo_drift.py --hud-demo      # 6.1: the HUD bar (design B) in every state, then F7 > Sponsors and the small card
                                      #   --part hud|menu|all (default all); --shots DIR: grab each state into DIR/hud_*.png
                                      #   (needs Pillow, only for --shots)
  python evo_drift.py              # live: score real drifts while you drive ("roleplay": true adds EVO Roleplay)

Telemetry: AC/ACC-style shared memory map "acpmf_physics". Drift angle is derived
from car heading vs. world velocity direction (both early/stable struct fields).
"""
import sys, os, re, json, time, math, struct, threading, queue, collections, random, weakref, urllib.request, urllib.error, urllib.parse, ctypes, ctypes.wintypes as _wt
import hashlib
import hmac
try:
    import evo_i18n                     # 6.3 (21/12): English / Español at draw time
    # -- abuse --
    try:
        import evo_abuse
        getattr(evo_i18n, "add", lambda table: None)(evo_abuse.ES)
    except Exception:
        pass
    # -- abuse --
except Exception:                       # pragma: no cover - the app works in English without it
    class evo_i18n:
        LANGS = ("auto", "en", "es")
        LANG_NAMES = {"auto": "Automatic", "en": "English", "es": "Espa\u00f1ol"}
        LANG = "en"
        tr = staticmethod(lambda s: s)
        set_lang = staticmethod(lambda lang: "en")
        hook_tk = staticmethod(lambda: None)

HERE   = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
         else os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
STATE  = os.path.join(HERE, "state.json")
APP_VERSION = "7.2.1"     # 6.2 (2026-12-20): own, rent or borrow (the car link), the realism bonus, Challenges, crews 2.0, police 2.0,
                        # one toast queue and the 3-pill HUD bar, F7 > Settings > Share my drive (INTEGRATION_62)
                        # 6.1 (2026-12-20): the HUD bar (design B, top or bottom centre), the drag timer arms on a deliberate launch only (revs)
                        # 6.0 (2026-12-20): EVO Roleplay for everyone + zero config (no config.json); 3.0 (2026-12-14): drag timing + 1v1 drag duels; 4.0 (2026-12-16): EVO Career strip + drag token
                        # 5.0 (2026-12-16): the F7 EVO Career menu (signed in with the drag token)
                        # 5.1 (2026-12-17): accepted bets shown, bet-offer alert, lobby note, drag token https guard, menu keys
                        # 5.2 (2026-12-17): back a driver (pool), crews fully in game (found, rules, invite, remove)
UA     = f"ChilledDVS-EVO-Drift/{APP_VERSION} (+https://chilleddvs.com)"

# ---- shared-memory field offsets (AC1/ACC SPageFilePhysics, early stable region)
OFF_PACKET_ID    = 0      # int
OFF_BRAKE        = 8      # float 0..1 (2026-12-20 (6.1): on the 19/12 probe 1.00 stopping, 0.68 held + revved, 0.00 driving)
OFF_GEAR         = 16     # int   (6.1: verified by our probe, AC1 layout: 0 = R, 1 = N, 2 = 1st; gas @4 is unused)
OFF_RPM          = 20     # int   (6.1: verified by our probe) - the drag timer arms on revs at a standstill
OFF_SPEED_KMH    = 28     # float
OFF_VELOCITY     = 32     # float[3] world velocity x,y,z
OFF_HEADING      = 208    # float (radians)
OFF_TYRES_OUT    = 244    # int
SHM_NAMES = ["acevo_pmf_physics", "acpmf_physics", "Local\\acpmf_physics", "AcTools.CSP.ModuleLDR.physics"]
SHM_SIZE  = 4096

# ---- GRAPHICS page: lap position lives here (not in physics). Confirmed on EVO
#      with the full-scan lap probe (Aug 2026, Suzuka): offset 1244 is a float
#      normalizedCarPosition — 0.0 at the start/finish line, ramping to ~1.0 just
#      before it, resetting cleanly each lap. Same offset on every track.
GFX_SHM_NAMES = ["acevo_pmf_graphics", "acpmf_graphics", "Local\\acevo_pmf_graphics",
                 "Local\\acpmf_graphics", "AcTools.CSP.ModuleLDR.graphics"]
OFF_LAP_POS   = 1244   # float — normalised lap position [0..1]
LAP_CROSS_HI  = 0.80   # a lap counts as crossed when pos falls from >HI to <LO
LAP_CROSS_LO  = 0.20

# ---- tunables (your AC1 drift feel; adjust freely) -------------------------
MIN_ANGLE   = 12.0    # deg - below this you're not "drifting"
MIN_SPEED   = 20.0    # km/h - below this drifts don't score
SPIN_ANGLE  = 150.0   # deg - beyond this = spin -> run ends (only true backward spins now)
DROP_GRACE  = 2.5     # s   - angle below MIN this long -> bank the run (higher = links more)
BASE        = 10.0    # points = angle * speed * BASE * mult * dt
MULT_RATE   = 0.70    # multiplier gain per second while drifting (combo builds faster)
MULT_CAP    = 10.0    # higher ceiling -> long linked drifts pay off big

# ---------------------------------------------------------------- config/discord
def load_json(p, d):
    try:
        with open(p, encoding="utf-8-sig") as f: return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError): return d

def save_json(p, o):
    with open(p + ".tmp", "w", encoding="utf-8") as f: json.dump(o, f, indent=2)
    os.replace(p + ".tmp", p)

def load_json_safe(p, d):
    """2026-12-20 (6.1): load_json that also takes a locked, unreadable or binary-junk file as missing (the files in
    APP_HOME are read at every start: none of them may stop the app)."""
    try:
        return load_json(p, d)
    except (OSError, ValueError):
        return d

# ---- 6.0 zero config (2026-12-20, the owner: "get rid of the config file"): nothing to type or paste. The built-in
# settings come inside the app (evo_app_builtin, written by the build), the driver name from the game (graphics @3020
# first name + @3053 last name, 33 bytes each: verified on the owner's 19/12 probe, "Chilled" + "DVS"), the sign-in from
# F7 > Settings > Sign in with Steam (kept per Windows user in SIGNIN_FILE). config.json is only for overrides.
APP_HOME = os.environ.get("EVO_APP_HOME") or os.path.join(os.environ.get("LOCALAPPDATA") or HERE, "ChilledDVS", "EVO-App")
SIGNIN_FILE = os.path.join(APP_HOME, "signin.json")
# 2026-12-20 (6.1, ZC-03 / LINK-4): Sign out while an old config.json held a drag_token switches that token off for
# this Windows user (its fingerprint goes here); config.json itself is never rewritten.
CONFIG_TOKEN_OFF = os.path.join(APP_HOME, "config_token_off.json")
G_FIRST_NAME, G_LAST_NAME, G_NAME_LEN = 3020, 3053, 33
PLACEHOLDER_NAMES = ("yourname", "your evo name here")


def builtin_cfg():
    """The settings built into this copy of the app (relay address and key): {} when run from source."""
    try:
        import evo_app_builtin
        s = getattr(evo_app_builtin, "SETTINGS", None)
        return dict(s) if isinstance(s, dict) else {}
    except Exception:
        return {}


def read_signin(path=None):
    """The token "Sign in with Steam" stored, or ""."""
    d = load_json_safe(path or SIGNIN_FILE, {})
    tok = str(d.get("token") or "").strip() if isinstance(d, dict) else ""
    return tok if tok and len(tok) <= DRAG_TOKEN_MAX and tok.isprintable() else ""


def save_signin(token, name="", path=None):
    p = path or SIGNIN_FILE
    os.makedirs(os.path.dirname(p), exist_ok=True)
    save_json(p, {"token": str(token), "name": _txt(name, 40), "at": int(time.time())})


def forget_signin(path=None):
    try:
        os.remove(path or SIGNIN_FILE)
        return True
    except OSError:
        return False


def token_fp(tok):
    """A short one-way fingerprint of a token (never the token itself on disk or on screen)."""
    return hashlib.sha256(str(tok or "").encode("utf-8")).hexdigest()[:16]


def token_owner_fp(tok):
    """2026-12-20 (6.1 r3 follow-up): a short one-way fingerprint of the DRIVER part of a token (its first 32 hex: the
    website's private key, the same in every token "Make a new token" makes; only the rest changes), "" for anything
    else. An outbox entry held under an older token of the same driver is sent under the new one (with its own cid:
    the career answers a repeated cid once, D8d); another driver's entries are never sent here."""
    t = str(tok or "").strip().lower()
    if len(t) != 64 or any(ch not in "0123456789abcdef" for ch in t):
        return ""
    return hashlib.sha256(("owner:" + t[:32]).encode("utf-8")).hexdigest()[:16]


def config_token_is_off(fp, path=None):
    """6.1: was the config.json token with this fingerprint signed out of by this Windows user (APP_HOME)?"""
    d = load_json_safe(path or CONFIG_TOKEN_OFF, {})
    off = d.get("off") if isinstance(d, dict) else None
    return bool(fp) and isinstance(off, list) and fp in off


def switch_off_config_token(fp, path=None):
    """6.1: Sign out with a drag_token in config.json: ignore that token from now on (config.json stays as it is).
    -> True when saved."""
    if not fp:
        return True
    p = path or CONFIG_TOKEN_OFF
    d = load_json_safe(p, {})
    off = [x for x in (d.get("off") if isinstance(d, dict) and isinstance(d.get("off"), list) else []) if isinstance(x, str)]
    if fp not in off:
        off = (off + [fp])[-20:]
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        save_json(p, {"off": off, "at": int(time.time())})
        return True
    except OSError:
        return False


def _cname(b, off):
    """One name field -> (text, how). 2026-12-20 (6.1, ZC-05): strict UTF-8 first (the server log carries names as
    UTF-8); a field cut inside a letter keeps the whole letters ("cut"); other bytes that are not UTF-8 are read as the
    Windows ANSI code page ("mbcs", then "cp1252"), never silently dropped ("dropped" is the very last resort)."""
    raw = bytes(b[off:off + G_NAME_LEN]).split(b"\0", 1)[0]
    clean = lambda s: "".join(ch for ch in s if ch.isprintable() and ch != "\ufffd").strip()   # noqa: E731
    try:
        return clean(raw.decode("utf-8")), ""
    except UnicodeDecodeError as e:
        if e.reason == "unexpected end of data" and len(raw) >= G_NAME_LEN - 1 and e.start >= len(raw) - 3:
            try:
                return clean(raw[:e.start].decode("utf-8")), "cut"
            except UnicodeDecodeError:
                pass
    for enc in ("mbcs", "cp1252"):
        try:
            return clean(raw.decode(enc)), enc
        except (UnicodeDecodeError, LookupError):
            continue
    return clean(raw.decode("utf-8", "replace")), "dropped"


NAME_NOTES = {"cut": "AC EVO cut it at 32 bytes, so its last letter is left out",
              "mbcs": "it is not UTF-8, so it was read as Windows text (ANSI code page)",
              "cp1252": "it is not UTF-8, so it was read as Windows text (cp1252)",
              "dropped": "some of its bytes could not be read and are left out"}


def name_from_graphics(b, say=None):
    """"First Last" from the graphics page bytes, as the server log and the boards show it ("" before the game has it).
    say: gets one warning line when a byte had to be guessed (6.1, ZC-05)."""
    if b is None or len(b) < G_LAST_NAME + G_NAME_LEN:
        return ""
    parts = [_cname(b, G_FIRST_NAME), _cname(b, G_LAST_NAME)]
    name = " ".join(t for t, _ in parts if t)[:40]
    how = next((h for _, h in parts if h), "")
    if how and name and callable(say):
        say(f"Note: your name in AC EVO is read as \"{name}\": {NAME_NOTES[how]}. If it looks wrong, tell us on "
            "Discord (your career, boards and duels use this name).")
    return name


def cfg():
    c = load_json(CONFIG, {})                   # optional: only what someone wants to override
    c = c if isinstance(c, dict) else {}
    for k, v in builtin_cfg().items():
        c.setdefault(k, v)
    if not c.get("relay_url") or not c.get("relay_secret"):
        sys.exit("This copy of the app has no built-in settings: download it again from chilleddvs.com/evo/guide")
    name = str(c.get("driver_name") or "").strip()
    c["driver_name"] = "" if name.lower() in PLACEHOLDER_NAMES else name   # "": run_live takes it from the game
    # roleplay is for everyone from 6.0 (2026-12-20). The old "roleplay": false of the example config is ignored;
    # F7 > Settings can switch it off (menu_settings.json "roleplay_off"), so can "roleplay_off": true here.
    saved = read_menu_settings()
    c["roleplay"] = not (c.get("roleplay_off") is True or saved.get("roleplay_off") is True)
    # -- 6.2 shared --
    # 2026-12-20 (6.2, INTEGRATION_62 4.3): Share my drive, Realism rules, Events and challenges, Crewmate rings and
    # Event positions; an old "roleplay_off" is Share off + Rules off. c["roleplay"] (the module loads) follows them.
    settings62(c, saved)
    # -- 6.2 shared --
    c.setdefault("invert_angle", False)
    c.setdefault("per_lap", True)          # score resets each lap (needs the graphics page)
    c.setdefault("overlay", True)          # in-game on-screen score overlay
    c.setdefault("overlay_pos", "+40+40")  # "+X+Y" screen position (from top-left); 6.1: unused, the HUD bar is centred
    # drag (3.0): standing-start timing + 1v1 duels through the website relay
    c.setdefault("drag", True)
    relay = str(c.get("relay_url") or "")
    c.setdefault("drag_url", relay.split("/webhook/")[0] + "/webhook/drag" if "/webhook/" in relay
                 else "https://chilleddvs.com/webhook/drag")
    c.setdefault("drag_overlay", True)        # start lights + times on screen
    c.setdefault("drag_overlay_pos", "+40+175")       # 6.1: unused (the drag pill is on the HUD bar)
    c.setdefault("drag_window", True)         # the window to challenge / accept (alt-tab or 2nd screen)
    c.setdefault("drag_accept_key", "F9")     # accept a challenge while in the game
    c.setdefault("drag_decline_key", "F10")
    c.setdefault("drag_distance", 402)        # 402 = 1/4 mile, 201 = 1/8 mile (your challenges)
    # drag token (4.0): your own, from chilleddvs.com/evo/me (Steam login). A duel pays into the EVO Career only when
    # both drivers' apps send theirs. Goes to drag_url only: never to the career card, never with a drift run.
    c.setdefault("drag_token", "")
    conf = str(c["drag_token"] or "").strip()  # a pasted token often brings a space or a newline
    steam = read_signin()                      # 6.0: the token "Sign in with Steam" stored for this Windows user
    # 2026-12-20 (6.1, ZC-03 / LINK-4): a Steam sign-in on this PC wins over an old config.json token (so Sign in with
    # Steam can replace a refused or a friend's token), and a config.json token this Windows user signed out of stays
    # off (CONFIG_TOKEN_OFF). config.json is never rewritten.
    c["config_token_fp"] = token_fp(conf) if conf else ""
    c["config_token_off"] = bool(conf) and config_token_is_off(c["config_token_fp"])
    if steam:
        c["drag_token"], c["signed_via"] = steam, "steam"
    elif conf and not c["config_token_off"]:
        c["drag_token"], c["signed_via"] = conf, "config"
    else:
        c["drag_token"], c["signed_via"] = "", ""
    # career (4.0): your EVO Career from chilleddvs.com on screen (read only, public data, no secret sent)
    career_defaults(c)
    # menu (5.0): F7 opens your EVO Career over the game; signed in with drag_token (header only, https only)
    menu_defaults(c)
    # 6.1 (2026-12-20): what F7 > Settings saved (menu_settings.json), already here: the HUD bar and the drag timer start
    # before the menu does (make_menu applies it again: same values)
    load_menu_settings(c)
    # -- routes --
    try:
        import evo_routes                              # the learned route names in Spanish
        evo_routes.register_es()
    except ImportError:
        pass
    # -- routes --
    evo_i18n.set_lang(c.get("lang", "auto"))           # 6.3: before any window is drawn
    evo_i18n.hook_tk()
    return c

def drift_proof(c, player, score, now=None):
    """20/12 (issue 13 step 1): who sent this drift run, without the token: {"pk", "ts", "mac"} where pk is the
    token's first half (the player key) and mac an HMAC-SHA256 over the run made with its second half. The website
    rebuilds that half for pk and checks the mac (step 2, not yet switched on). None when not signed in."""
    t = str(c.get("drag_token") or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", t):
        return None
    ts = int(time.time() if now is None else now)
    msg = f"drift|{player}|{int(score)}|{ts}".encode("utf-8")
    return {"pk": t[:32], "ts": ts, "mac": hmac.new(t[32:].encode("ascii"), msg, hashlib.sha256).hexdigest()[:32]}


def submit_to_relay(c, run_snap):
    """Send a finished run to the website relay, which keeps the COMBINED leaderboard
    across all players and posts the single Discord message. No webhook in the client."""
    payload = json.dumps({
        "secret":    c["relay_secret"],
        "player":    c["driver_name"],
        "score":     int(run_snap["score"]),
        "max_angle": round(run_snap["max_angle"], 1),
        "max_speed": round(run_snap["max_speed"], 1),
        "max_mult":  round(run_snap["max_mult"], 2),
        "proof":     drift_proof(c, c["driver_name"], int(run_snap["score"])),     # 20/12 (issue 13 step 1)
    }).encode()
    req = urllib.request.Request(c["relay_url"], data=payload, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            r = json.loads(resp.read().decode() or "{}")
        best = r.get("best", 0)
        print(f"  submitted — {'NEW leaderboard PB! ' if r.get('pb') else ''}your best on the board: {best:,} pts")
    except urllib.error.HTTPError as e:
        print(f"  relay rejected: {e.code} {e.read().decode()[:160]}")
    except Exception as e:
        print(f"  relay unreachable: {e}")

# ---------------------------------------------------------------- telemetry
_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_k32.OpenFileMappingW.restype  = _wt.HANDLE
_k32.MapViewOfFile.restype     = ctypes.c_void_p
_k32.UnmapViewOfFile.argtypes  = [ctypes.c_void_p]
_FILE_MAP_READ = 0x0004

class _ShmView:
    def __init__(self, handle, view):
        self._h = handle; self._v = view
    def read(self, size):
        return (ctypes.c_char * size).from_address(self._v).raw
    def close(self):
        _k32.UnmapViewOfFile(self._v); _k32.CloseHandle(self._h)

def open_named(names):
    for name in names:
        h = _k32.OpenFileMappingW(_FILE_MAP_READ, False, name)
        if not h:
            continue
        v = _k32.MapViewOfFile(h, _FILE_MAP_READ, 0, 0, SHM_SIZE)
        if not v:
            _k32.CloseHandle(h); continue
        return _ShmView(h, v), name
    return None, None

def open_shm():
    return open_named(SHM_NAMES)

def open_graphics():
    return open_named(GFX_SHM_NAMES)

def read_lap_pos(gm):
    """Normalised lap position [0..1] from the graphics page (0 at start/finish)."""
    b = gm.read(OFF_LAP_POS + 4)
    return struct.unpack_from("<f", b, OFF_LAP_POS)[0]

def read_telemetry(m):
    b = m.read(512)
    speed   = struct.unpack_from("<f", b, OFF_SPEED_KMH)[0]
    vx, vy, vz = struct.unpack_from("<3f", b, OFF_VELOCITY)
    heading = struct.unpack_from("<f", b, OFF_HEADING)[0]
    tyres_out = struct.unpack_from("<i", b, OFF_TYRES_OUT)[0]
    return speed, (vx, vy, vz), heading, tyres_out

def engine_rpm(rpm):
    """rpm, or None when the number is no engine speed: under DRAG_RPM_MIN (EVO says 1-37 with the engine off and
    115-590 while it cranks: 2026-12-20 (6.1) round 2), a page not filled yet, or junk."""
    ok = isinstance(rpm, (int, float)) and not isinstance(rpm, bool) and DRAG_RPM_MIN <= rpm < 30000
    return rpm if ok else None


def read_launch(m):
    """2026-12-20 (6.1): (rpm | None, gear, brake 0..1 | None) from one read of the physics page: what the drag timer
    needs to tell a deliberate launch (brake held or a gear in) from a brisk pull-away (neutral, brake off)."""
    b = m.read(OFF_RPM + 4)
    brake = struct.unpack_from("<f", b, OFF_BRAKE)[0]
    gear, rpm = struct.unpack_from("<ii", b, OFF_GEAR)
    return engine_rpm(rpm), gear, (brake if math.isfinite(brake) and -0.01 <= brake <= 1.01 else None)


def read_engine(m):
    """6.1: (rpm | None, gear) from the physics page. None when the number is no engine speed (see engine_rpm)."""
    rpm, gear, _ = read_launch(m)
    return rpm, gear

def drift_angle(velocity, heading, invert):
    vx, vy, vz = velocity
    if (vx*vx + vz*vz) < 0.5:   # basically stationary
        return 0.0
    vel_dir = math.atan2(vx, vz)
    # EVO's heading field is sign-flipped vs atan2(vx,vz): driving straight,
    # vel_dir == -heading, so the slip angle is vel_dir + heading (not minus).
    diff = math.degrees(vel_dir + heading)
    if invert: diff = -diff
    diff = (diff + 180) % 360 - 180   # normalise to [-180,180]
    return abs(diff)

# ---------------------------------------------------------------- scoring core
class DriftRun:
    def __init__(self):
        self.reset()
    def reset(self):
        self.active=False; self.score=0.0; self.mult=1.0
        self.max_angle=0.0; self.max_speed=0.0; self.max_mult=1.0
        self.start=None; self.below=0.0
    def snapshot(self, now):
        return {"score": self.score, "max_angle": self.max_angle,
                "max_speed": self.max_speed, "max_mult": self.max_mult,
                "dur": (now - self.start) if self.start else 0.0}

def score_step(run, angle, speed, crashed, dt, now, lap_mode=False):
    """Advance the drift state machine one tick. Returns a finished-run dict or None.

    lap_mode=False (classic): a run banks + resets when you stop drifting, spin, or crash.
    lap_mode=True  (per-lap):  the score accumulates across the WHOLE lap — stopping,
                   spinning or crashing only breaks the combo (mult -> 1), the lap total
                   carries through straights. The run only banks + resets at the start/
                   finish line, handled by the caller (see run_live)."""
    drifting = (angle >= MIN_ANGLE) and (speed >= MIN_SPEED) and (angle < SPIN_ANGLE)
    if crashed or angle >= SPIN_ANGLE:
        if lap_mode:
            # spin / crash: break the combo but keep the lap's score (banks at the line)
            run.mult = 1.0; run.below = 0.0
            return None
        # classic: bank whatever we had (no bonus), reset
        if run.active and run.score > 0:
            snap = run.snapshot(now); run.reset(); return snap
        run.reset(); return None
    if drifting:
        if not run.active:
            run.active=True; run.start=now; run.below=0.0
        run.below=0.0
        run.mult=min(MULT_CAP, run.mult + MULT_RATE*dt)
        run.score += angle * speed * BASE * run.mult * dt
        run.max_angle=max(run.max_angle, angle)
        run.max_speed=max(run.max_speed, speed)
        run.max_mult=max(run.max_mult, run.mult)
    elif run.active:
        run.below += dt
        if run.below >= DROP_GRACE:
            if lap_mode:
                # stopped mid-lap: combo breaks, but the lap score carries on
                run.mult = 1.0; run.below = 0.0
            else:
                snap = run.snapshot(now); run.reset(); return snap
    return None

# ---------------------------------------------------------------- DRAG (3.0, 2026-12-14)
# AC EVO has no mod support, so drag racing lives here: the car's speed (physics page,
# offset 28) is integrated into distance, standing starts are timed by this app, and the
# start lights are drawn in this app's own window. 1v1 duels meet on the website relay
# (/webhook/drag): it hands both players the same green time, each PC times its own car
# from its own green, and the relay compares reaction + elapsed time. The two cars do
# not have to be next to each other.
DRAG_MOVE_KMH  = 1.5     # above this the car has launched
DRAG_STILL_KMH = 0.8     # below this the car stands still
DRAG_STILL_S   = 1.0     # stand still this long to arm a run (and to count as staged); 6.1: duels only (solo: revs)
# 6.1 (2026-12-20, tester: "why every time I start to drive the drag starts?"): the solo timer no longer arms on every
# stop. It arms on a deliberate launch only: the car stands still (< 1 km/h) and the engine is revved (brake / clutch held)
# to max(3000 rpm, 2.5 x the lowest rpm of this standstill) for 0.5 s without a break. It disarms when the car rolls away
# without the revs (no launch), after 30 s armed, or when the revs stay under 1.5 x that idle for 2 s. F7 > Settings >
# Drag timer: off = no solo timing at all. Duels keep their own arming (DragTimer auto="still").
# 2026-12-20 (6.1) round 2, on the real 19/12 probe: in EVO the car waits in neutral and a brisk pull-away free-revs to
# ~7,900 rpm at 0 km/h for 0.5-1 s before 1st goes in, so revs alone armed every pull-away. The half second now counts
# ONLY while the brake (@8) is at least 0.2 down OR a forward gear (@16 >= 2) is in: a free rev in neutral with the
# brake off never arms. Under 600 rpm is no engine speed (engine off / cranking), and the idle is learned only from
# settled revs (within 5 % for 0.3 s, under the 3000 floor), never from a crank, a spin-down or the limiter.
# 2026-12-20 (6.1 r3, D8c): the half second is for a launch held on the BRAKE only. In gear WITHOUT the brake the revs
# must be held a full second: on the 19/12 probe a slow clutch had 0.3 s of 1st-gear revs under 1 km/h before the car
# rolled, so 0.5 s left only 0.2 s of margin before a pull-away would be timed as a launch.
DRAG_REV_KMH   = 1.0     # "stationary" for the rev rule
DRAG_REV_MIN   = 3000    # rpm floor of a launch ...
DRAG_REV_X     = 2.5     # ... or 2.5 x the idle of this standstill (a high-idle race engine)
DRAG_REV_HOLD_S = 0.5    # revs held this long, without a break, with the brake down: armed
DRAG_REV_GEAR_HOLD_S = 1.0   # 6.1 r3 (D8c): ... with a gear in and the brake off (or brake and gear in turn): this long
DRAG_REV_BRAKE = 0.2     # brake (physics @8, 0..1) at least this far down ...
DRAG_REV_GEAR  = 2       # ... or this gear or higher (physics @16: 0 = R, 1 = N, 2 = 1st)
DRAG_RPM_MIN   = 600     # under this the number is no engine speed
DRAG_IDLE_SETTLE = 0.05  # idle = revs that stay within 5 % ...
DRAG_IDLE_SETTLE_S = 0.3  # ... for this long, at a standstill, under DRAG_REV_MIN
DRAG_IDLE_GUESS = 1000   # the idle while this standstill showed none yet (only for the two disarm rules)
DRAG_ARM_MAX_S = 30.0    # armed this long without a launch: disarmed
DRAG_IDLE_X    = 1.5     # revs under 1.5 x idle ...
DRAG_IDLE_S    = 2.0     # ... this long: the launch was given up, disarmed
DRAG_TIMER_MODES = ("auto", "off")   # F7 > Settings > Drag timer (menu_settings.json "drag_timer")
DRAG_LIFT_KMH  = 25.0    # this far below the run's top speed before the line = lifted, no run
DRAG_MAX_S     = 45.0    # longer than this is not a drag run
M_60FT, M_EIGHTH, M_QUARTER = 18.288, 201.168, 402.336
TREE_AMBERS    = (1.5, 1.0, 0.5)   # seconds before green the three ambers light
DUEL_DNF_S     = 30.0    # no finish this long after green = did not finish
SHOW_RESULT_S  = 10.0
VK_CODES = {f"F{i}": 0x6F + i for i in range(1, 13)}


def fmt_s(ms):
    return "-" if ms is None else f"{ms / 1000:.3f}"


def drag_auto(c):
    """6.1: how the solo timer arms: "revs" (F7 > Settings > Drag timer: auto, the default) or "off"."""
    return "off" if str((c or {}).get("drag_timer") or "auto") == "off" else "revs"


class DragTimer:
    """Times one standing start from speed samples. step(kmh, now, rpm=None, brake=None, gear=None) returns the
    finished run once (dict of ms / km/h values, None where not reached), otherwise None.
    idle -> armed -> (speed > DRAG_MOVE_KMH) running -> done. How it arms (auto):
      "still" (3.0, the duel's timer): standing still for DRAG_STILL_S
      "revs"  (6.1, the solo timer): standing still with the engine revved while the brake is down (0.5 s) or a gear
              is in (r3, D8c: 1.0 s without the brake) (see DRAG_REV_*; brake / gear unknown = never), disarms again
              (disarmed = the reason: "rolled away" | "timeout" | "revs dropped")
      "off"   never by itself (arm() still works)"""

    def __init__(self, target=M_QUARTER, lift_abort=True, auto="still"):
        self.target, self.lift_abort, self.auto = target, lift_abort, auto
        self.still = 0.0
        self.prev = None          # (t, kmh) of the last sample
        self.disarmed = ""        # 6.1: why the last arming ended without a launch
        self.settle_rpm, self.settle_t = None, 0.0   # 6.1 round 2: revs within DRAG_IDLE_SETTLE of this, this long
        self.reset()

    def reset(self):
        self.state = "idle"
        self.t0 = None
        self.dist = 0.0
        self.top = 0.0
        self.marks = {}
        self.low_rpm = None       # 6.1 rev rule: the idle of this standstill (lowest settled revs), None = none seen yet
        self.rev_t = 0.0          # ... how long the revs have been up without a break (brake down or a gear in)
        self.brake_t = 0.0        # ... r3 (D8c): of that, how long with the brake down, without a break
        self.armed_t = 0.0        # ... how long armed
        self.low_t = 0.0          # ... how long armed with the revs under DRAG_IDLE_X x idle
        self.held = False         # ... timed out with the revs still up: they must fall once before they arm again

    def arm(self):
        self.reset(); self.state = "armed"

    def _launch(self, kmh_prev, kmh, t_prev, now, dt):
        f = (DRAG_MOVE_KMH - kmh_prev) / (kmh - kmh_prev) if kmh > kmh_prev else 0.0
        self.t0 = t_prev + max(0.0, min(1.0, f)) * dt
        self.state = "running"
        self.top = kmh
        self.dist = (DRAG_MOVE_KMH + kmh) / 2 / 3.6 * (now - self.t0)

    def _disarm(self, why):
        low = self.low_rpm
        self.reset()
        self.low_rpm, self.disarmed = low, why    # the standstill (and its idle) goes on
        self.held = why == "timeout"              # sitting on the limiter does not re-arm every 30 s

    def _rev_step(self, kmh, kmh_prev, t_prev, now, dt, rpm, brake=None, gear=None):
        """6.1: the solo timer arms on a deliberate launch only (DRAG_REV_*)."""
        rpm = engine_rpm(rpm)
        if rpm is None:                               # round 2: the idle is learned from settled revs only
            self.settle_rpm, self.settle_t = None, 0.0
        elif self.settle_rpm is None or abs(rpm - self.settle_rpm) > DRAG_IDLE_SETTLE * self.settle_rpm:
            self.settle_rpm, self.settle_t = rpm, 0.0
        else:
            self.settle_t += dt
        if (kmh < DRAG_REV_KMH and rpm is not None and rpm < DRAG_REV_MIN
                and self.settle_t >= DRAG_IDLE_SETTLE_S - 1e-9):
            self.low_rpm = rpm if self.low_rpm is None else min(self.low_rpm, rpm)
        if self.state == "idle":
            if kmh >= DRAG_REV_KMH:                   # driving: a new standstill starts the next time
                self.low_rpm, self.rev_t, self.brake_t, self.held = None, 0.0, 0.0, False
                return None
            need = max(DRAG_REV_MIN, DRAG_REV_X * (self.low_rpm or 0))
            revs = rpm is not None and rpm >= need
            num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)          # noqa: E731
            braked = num(brake) and brake >= DRAG_REV_BRAKE
            staged = braked or (num(gear) and gear >= DRAG_REV_GEAR)
            up = revs and staged                      # round 2: a free rev in neutral, brake off, never counts
            if self.held:
                self.held, self.rev_t, self.brake_t = revs, 0.0, 0.0
                return None
            self.rev_t = self.rev_t + dt if up else 0.0
            self.brake_t = self.brake_t + dt if up and braked else 0.0     # r3 (D8c): the brake's own half second
            if self.brake_t >= DRAG_REV_HOLD_S - 1e-9 or self.rev_t >= DRAG_REV_GEAR_HOLD_S - 1e-9:
                self.state, self.armed_t, self.low_t, self.disarmed = "armed", 0.0, 0.0, ""
            return None
        # armed
        self.armed_t += dt
        revved = rpm is not None and rpm >= DRAG_IDLE_X * (self.low_rpm or DRAG_IDLE_GUESS)
        if kmh >= DRAG_MOVE_KMH and revved:
            self._launch(kmh_prev, kmh, t_prev, now, dt)
        elif kmh >= DRAG_REV_KMH and not revved:
            self._disarm("rolled away")               # off the brake without the revs: no launch
        elif self.armed_t > DRAG_ARM_MAX_S:
            self._disarm("timeout")
        else:
            self.low_t = 0.0 if revved else self.low_t + dt
            if self.low_t >= DRAG_IDLE_S - 1e-9:
                self._disarm("revs dropped")
        return None

    def elapsed(self, now):
        return (now - self.t0) if self.t0 is not None else 0.0

    def _cross(self, key, a, b, mark, t_a, t_b, kmh_a, kmh_b, speed_key=None):
        """Record when the value went from a to b across mark (linear between samples)."""
        if key in self.marks or not (a < mark <= b):
            return
        f = (mark - a) / (b - a) if b != a else 1.0
        self.marks[key] = int(round((t_a + f * (t_b - t_a) - self.t0) * 1000))
        if speed_key:
            self.marks[speed_key] = round(kmh_a + f * (kmh_b - kmh_a), 1)

    def _finish(self):
        m = self.marks
        run = {k: m.get(k) for k in ("t_60ft", "et_201", "trap_201", "et_402", "trap_402", "t_100", "t_200")}
        run["top"] = round(self.top, 1)
        run["dist"] = round(self.dist, 1)
        self.reset()
        self.still = 0.0
        return run

    def step(self, kmh, now, rpm=None, brake=None, gear=None):
        prev, self.prev = self.prev, (now, kmh)
        if prev is None:
            return None
        t_prev, kmh_prev = prev
        dt = now - t_prev
        if dt <= 0 or dt > 0.5:              # the game or this app hung: this run can't be trusted
            if self.state == "running":
                self.reset()
            self.still = 0.0
            self.rev_t = self.brake_t = 0.0  # 6.1: revs "held" across a hang are not held
            self.settle_rpm, self.settle_t = None, 0.0     # ... nor settled
            return None
        if self.state != "running":
            if self.auto == "revs":
                return self._rev_step(kmh, kmh_prev, t_prev, now, dt, rpm, brake, gear)
            self.still = self.still + dt if kmh < DRAG_STILL_KMH else 0.0
            if self.state == "idle" and self.auto == "still" and self.still >= DRAG_STILL_S:
                self.state = "armed"
            if self.state == "armed" and kmh >= DRAG_MOVE_KMH:
                self._launch(kmh_prev, kmh, t_prev, now, dt)
            return None
        d_prev = self.dist
        self.dist += (kmh_prev + kmh) / 2 / 3.6 * dt
        self.top = max(self.top, kmh)
        self._cross("t_60ft", d_prev, self.dist, M_60FT, t_prev, now, kmh_prev, kmh)
        self._cross("et_201", d_prev, self.dist, M_EIGHTH, t_prev, now, kmh_prev, kmh, "trap_201")
        self._cross("et_402", d_prev, self.dist, M_QUARTER, t_prev, now, kmh_prev, kmh, "trap_402")
        self._cross("t_100", kmh_prev, kmh, 100.0, t_prev, now, kmh_prev, kmh)
        self._cross("t_200", kmh_prev, kmh, 200.0, t_prev, now, kmh_prev, kmh)
        if self.dist >= self.target:
            return self._finish()
        lifted = self.lift_abort and kmh < self.top - DRAG_LIFT_KMH
        if lifted or kmh < DRAG_STILL_KMH or self.elapsed(now) > DRAG_MAX_S:
            if self.lift_abort and "et_201" in self.marks:
                return self._finish()           # lifted after the 1/8: keep what was timed
            self.reset()
            self.still = 0.0
        return None


class Duel:
    """One 1v1 duel on this PC: green comes from the relay, this app times its own car."""

    def __init__(self, mid, distance, go_local, opponent):
        self.mid, self.distance, self.go, self.opponent = mid, distance, go_local, opponent
        self.timer = DragTimer(M_EIGHTH if distance == 201 else M_QUARTER, lift_abort=False)
        self.timer.arm()                         # the relay only starts the tree once we stand still
        self.false_start = False
        self.t0 = None                           # launch moment of the current attempt
        self.result = None                       # what we report
        self.sent = False

    def step(self, kmh, now):
        if self.result is not None:
            return self.result
        if now < self.go and kmh >= DRAG_MOVE_KMH:
            self.false_start = True              # rolled before green
        run = self.timer.step(kmh, now)
        key = "201" if self.distance == 201 else "402"
        if run is None:
            if self.timer.state == "running":
                self.t0 = self.timer.t0
            elif self.timer.state == "idle":     # stopped again after a creep: time the next launch
                self.t0 = None
                self.timer.arm()
        if run is not None and run.get(f"et_{key}") is not None and self.t0 is not None:
            reaction = int(round((self.t0 - self.go) * 1000))
            self.result = {"reaction": max(-5000, min(15000, reaction)),
                           f"et_{key}": run[f"et_{key}"], f"trap_{key}": run.get(f"trap_{key}"),
                           "false_start": self.false_start or reaction < 0, "dnf": False}
        elif now > self.go + DUEL_DNF_S:
            self.result = {"reaction": None, "false_start": self.false_start, "dnf": True}
        return self.result


# Drag token (4.0, 2026-12-16). The relay secret ships in every copy of this app, so it cannot tell WHO posts; the
# driver's own drag token (chilleddvs.com/evo/me) can. The website pays a duel only when both apps sent their own.
# Every relay reply says what it made of ours in "auth"; a name that was used with its token is refused without it.
DRAG_TOKEN_MAX = 128          # a real token is 64 characters; the relay takes 2 KB per request
DRAG_AUTH_SHORT = {           # the "ChilledDVS Drag" window, under your name
    "verified":      "drag token OK: your duel wins can pay",
    "no_token":      "duels NOT paid: sign in (F7 > Settings)",
    "bad_token":     "duels NOT paid: sign in again (F7 > Settings)",
    "name_mismatch": "duels NOT paid: signed in as another driver",
}


def drag_auth_text(auth, name="", refused=""):
    """The console line for the relay's verdict on the drag token (said once per session per verdict)."""
    if auth == "verified":
        return "drag token OK: your duel wins can pay into your EVO Career (your opponent's app needs its own token too)"
    if auth == "no_token":                  # 2026-12-20 (6.1 r3): the page asks for the app's code (LINK-1)
        return ("drag duels are NOT paid: the app is not signed in. Press F7 > Settings > Sign in with Steam "
                "(your browser opens: sign in there and type the code the app shows).")
    if auth == "bad_token":
        return ("drag duels are NOT paid: the website did not take this app's sign-in. Press F7 > Settings > "
                "Sign in with Steam again.")
    if auth == "name_mismatch":
        return (f'drag duels are NOT paid: this app is signed in to another career than "{_trunc(name, 24)}" '
                "(your name in AC EVO). Sign in with the Steam account you play with (F7 > Settings), or finish a "
                "route on Nords first if you have no career yet.")
    if auth == "refused":
        return (f"the website refused this driver name: {refused or 'it needs a sign-in'}. "
                "Sign in with Steam: F7 > Settings.")
    return f"drag duels may not be paid (drag token: {_trunc(auth, 20)})"


def drag_me_text(name, me, auth=None, refused=""):
    """(text, colour) of the top label of the "ChilledDVS Drag" window: where you are + whether duels can pay.
    auth None = the relay does not check tokens (older website): nothing is said about pay."""
    if refused:
        return f"{name}: refused by the website\n{refused}", "#ff8c1a"
    text = (f"{name} on {me['label']}" if me else
            f"{name}: not seen on a ChilledDVS EVO server yet (join one; it can take a minute)")
    if not auth:
        return text, "#00e0ff"
    note = DRAG_AUTH_SHORT.get(auth) or f"duels may not be paid ({_trunc(auth, 20)})"
    return text + "\n" + note, "#00e0ff" if auth == "verified" else "#ff8c1a"


DRAG_RELAY_REFUSED = "the drift relay refused this app: update the app"   # 6.1 (ZC-07): the key is built in


class DragNet:
    """Talks to the relay on its own thread, so the 50 Hz loop never waits on the network."""

    def __init__(self, url, secret, name, token=""):
        self.url, self.secret, self.name = url, secret, name
        tok = str(token or "").strip()[:DRAG_TOKEN_MAX]           # drag_url only (this class posts nowhere else)
        # 5.1: the same guard as the menu's (token_url_ok): never over plain http or to a URL with a query
        self.token = tok if tok and token_url_ok(url) else ""
        self.token_off = "drag_url must be https: the drag token is not sent" if tok and not self.token else ""
        self.auth = None                        # the relay's verdict: verified | no_token | bad_token | name_mismatch
                                                # | refused (name protected); None = the relay does not check tokens
        self.refused = ""                       # the relay's refusal text while it refuses this driver name
        self.lock = threading.Lock()
        self.state = {}
        self.error, self.error_at = "", 0.0
        self.staged = False
        self.fast = False
        self.offset_ms = None                   # server clock - local clock
        self._samples = collections.deque(maxlen=12)
        self.outbox = queue.Queue()
        self.replies = queue.Queue()            # replies to actions (not polls), for the UI
        threading.Thread(target=self._loop, daemon=True).start()

    def send(self, action, **fields):
        self.outbox.put(dict(fields, action=action))

    def snapshot(self):
        with self.lock:
            return self.state

    def server_to_local(self, server_ms):
        off = self.offset_ms if self.offset_ms is not None else 0
        return (server_ms - off) / 1000.0

    def _set_error(self, text):
        with self.lock:
            self.error, self.error_at = text, time.time()

    def _post(self, body):
        body = dict(body, secret=self.secret, player=self.name, staged=bool(self.staged))
        if self.token:                          # only when set (no key at all = a 3.0 app to the relay)
            body["drag_token"] = self.token
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": UA})
        t1 = time.time()
        with urllib.request.urlopen(req, timeout=8) as resp:
            r = json.loads(resp.read().decode() or "{}")
        t2 = time.time()
        if isinstance(r.get("now"), (int, float)):
            self._samples.append((t2 - t1, r["now"] - (t1 + t2) / 2 * 1000))
            self.offset_ms = min(self._samples)[1]         # the fastest round trip is the most exact
        with self.lock:
            auth = r.get("auth")
            if isinstance(auth, str) and auth:
                self.auth = auth[:20]
            if r.get("ok") is False:
                self.error, self.error_at = str(r.get("error") or "refused")[:160], time.time()
                if "drag_token" in self.error or "protected" in self.error:
                    if "config.json" in self.error:   # 6.1 (ZC-07): a 6.0 website's words; nothing to put in a file now
                        self.error = "this name is protected: sign in with Steam in the app (F7 > Settings)"
                    self.auth, self.refused = "refused", self.error   # every request, polls too, until signed in
            elif "match" in r:
                self.state = r
                self.refused = ""
        return r

    def _loop(self):
        next_poll = 0.0
        while True:
            try:
                item = self.outbox.get(timeout=0.05)
            except queue.Empty:
                item = None
            if item is not None:
                for attempt in range(3):
                    try:
                        self.replies.put((item.get("action"), self._post(item)))
                        break
                    except urllib.error.HTTPError as e:
                        self._set_error(DRAG_RELAY_REFUSED if e.code == 401
                                        else f"relay said {e.code}")
                        break
                    except Exception:
                        self._set_error("relay unreachable, retrying")
                        time.sleep(1.0)
                next_poll = 0.0
                continue
            if time.time() >= next_poll:
                try:
                    self._post({"action": "poll"})
                except urllib.error.HTTPError as e:
                    self._set_error(DRAG_RELAY_REFUSED if e.code == 401
                                    else f"relay said {e.code}")
                except Exception:
                    self._set_error("relay unreachable")
                next_poll = time.time() + (0.35 if self.fast else 1.5)


class DragMode:
    """Solo runs + duels + what the drag windows show. tick() runs every loop."""

    def __init__(self, c, root=None, net=None):
        self.c = c
        self.net = net or DragNet(c["drag_url"], c["relay_secret"], c["driver_name"], c.get("drag_token") or "")
        self.solo = DragTimer(M_QUARTER, auto=drag_auto(c))     # 6.1: arms on revs at a standstill (or never: "off")
        self.duel = None
        self.shown = set()            # match ids whose end we already showed
        self.said_auth = set()        # drag token verdicts already said on the console (once per session each)
        self.banner, self.banner_until, self.banner_color = "", 0.0, "#ffffff"
        self.banner_kind, self.banner_hud = "", None   # 6.1: "solo" = a solo result: (drag pill text, toast text)
        self.toasted_errs, self.err_toast = set(), None # 6.1: relay / website messages, each once on the HUD bar
        self.best = {}                # session bests: et_402, et_201, t_100
        self.still = 0.0
        self.last_t = None
        self.kmh = 0.0
        self.rpm = None               # 6.1: engine speed of the last tick (None: unknown)
        self.keys_down = set()
        self.ui = DragUI(root, c, self) if root is not None else None

    # -- helpers
    def say(self, text, color="#ffffff", seconds=SHOW_RESULT_S, kind="", hud=None):
        self.banner, self.banner_until, self.banner_color = text, time.time() + seconds, color
        self.banner_kind, self.banner_hud = kind, hud
        print("\n  [drag] " + text)

    def challenge(self, target, distance):
        self.net.send("challenge", target=target, distance=int(distance))

    def respond(self, accept):
        inv = self.net.snapshot().get("invite")
        if inv:
            self.net.send("respond", match=inv["id"], accept=bool(accept))

    def cancel(self):
        self.net.send("cancel")

    def _auth_note(self):
        """Say on the console, once per session per verdict, whether this app's drag duels can pay (drag token)."""
        auth = getattr(self.net, "auth", None)
        if not auth or auth in self.said_auth:
            return
        self.said_auth.add(auth)
        off = getattr(self.net, "token_off", "")
        if auth == "no_token" and off:          # the token IS in config.json, but drag_url would expose it
            _say(f"\n  [drag] drag duels are NOT paid: {off}. Fix drag_url in config.json and restart the app.")
            return
        _say("\n  [drag] " + drag_auth_text(auth, self.c.get("driver_name"), getattr(self.net, "refused", "")))

    def _key_pressed(self, name):
        vk = VK_CODES.get(str(name).upper())
        if vk is None:
            return False
        try:
            down = bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
        except Exception:
            return False
        was = vk in self.keys_down
        (self.keys_down.add if down else self.keys_down.discard)(vk)
        return down and not was

    def _solo_done(self, run):
        if not run.get("t_100"):
            return                      # never reached 100 km/h: pulling away in traffic, not a drag run
        parts = []
        if run.get("et_402"):
            parts.append(f"1/4 {fmt_s(run['et_402'])} s @ {run['trap_402']:.0f} km/h")
        elif run.get("et_201"):
            parts.append(f"1/8 {fmt_s(run['et_201'])} s @ {run['trap_201']:.0f} km/h")
        extra = []
        if run.get("t_60ft"):
            extra.append(f"60ft {fmt_s(run['t_60ft'])}")
        if run.get("et_402") and run.get("et_201"):
            extra.append(f"1/8 {fmt_s(run['et_201'])}")
        if run.get("t_100"):
            extra.append(f"0-100 {fmt_s(run['t_100'])}")
        if run.get("t_200"):
            extra.append(f"0-200 {fmt_s(run['t_200'])}")
        if not parts:
            return
        better = [k for k in ("et_402", "et_201", "t_100")
                  if run.get(k) and run[k] < self.best.get(k, 10 ** 9)]
        for k in better:
            self.best[k] = run[k]
        head, tail = "  ".join(parts), " · ".join(extra)
        # 6.1: on the HUD bar the drag pill keeps the headline (1/4 time @ trap speed), the toast pill the rest
        self.say(head + ("   " + tail if tail else "") + ("   SESSION PB" if better else ""), "#ffd24a" if better else "#ffffff",
                 kind="solo", hud=(head, " · ".join(x for x in (tail, "SESSION PB" if better else "") if x)))
        if better:                      # the board keeps all-time PBs; session PBs are enough to send
            self.net.send("run", **{k: v for k, v in run.items()
                                    if k in ("et_402", "et_201", "trap_402", "trap_201", "t_60ft", "t_100", "t_200")
                                    and v is not None})

    # -- every loop
    def tick(self, kmh, now, rpm=None, brake=None, gear=None):
        """rpm / brake / gear (6.1, read_launch): the solo timer arms on held revs with the brake down (0.5 s) or a gear
        in (6.1 r3, D8c: 1.0 s without the brake)."""
        dt = (now - self.last_t) if self.last_t is not None else 0.0
        self.last_t, self.kmh, self.rpm = now, kmh, rpm
        self.still = self.still + dt if kmh < DRAG_STILL_KMH and 0 < dt < 0.5 else 0.0
        self.net.staged = self.still >= DRAG_STILL_S
        auto = drag_auto(self.c)                   # 6.1: F7 > Settings > Drag timer, live
        if auto != self.solo.auto:
            self.solo.auto = auto
            if self.solo.state == "armed":
                self.solo.reset()
        st = self.net.snapshot()
        m, inv = st.get("match"), st.get("invite")
        self.net.fast = bool(inv) or bool(m and m["state"] in ("invited", "staging", "racing"))
        self._auth_note()

        if (m and m["state"] == "racing" and m.get("go") and not m.get("reported")
                and m["id"] not in self.shown and (self.duel is None or self.duel.mid != m["id"])):
            self.duel = Duel(m["id"], m["distance"], self.net.server_to_local(m["go"]), m["opponent"])
            self.solo.reset()
            print(f"\n  [drag] DUEL vs {m['opponent']} — {'1/8' if m['distance'] == 201 else '1/4'} mile, watch the lights")

        if self.duel is not None:
            res = self.duel.step(kmh, now)
            if res is not None and not self.duel.sent:
                self.duel.sent = True
                self.net.send("result", match=self.duel.mid, **res)
                key = "et_201" if self.duel.distance == 201 else "et_402"
                if res.get("dnf"):
                    print("\n  [drag] no finish")
                else:
                    print(f"\n  [drag] finished {fmt_s(res.get(key))} s, reaction {res['reaction'] / 1000:+.3f} s"
                          + ("  (RED LIGHT)" if res.get("false_start") else ""))
            if m is None or m["id"] != self.duel.mid:
                if now > self.duel.go + DUEL_DNF_S + 60:
                    self.duel = None
        else:
            run = self.solo.step(kmh, now, rpm, brake, gear)
            if run is not None:
                self._solo_done(run)

        if m and m["state"] in ("done", "cancelled") and m["id"] not in self.shown:
            self.shown.add(m["id"])
            if m["state"] == "cancelled":
                self.say(f"Duel off: {m.get('reason') or 'cancelled'}", "#aaaaaa", 6)
            elif m.get("you_won"):
                margin = f" by {fmt_s(m['margin'])} s" if m.get("margin") is not None else ""
                self.say(f"YOU WIN vs {m['opponent']}{margin}", "#3cff6e")
            elif m.get("winner"):
                margin = f" by {fmt_s(m['margin'])} s" if m.get("margin") is not None else ""
                self.say(f"{m['winner']} wins{margin}", "#ff5a4a")
            else:
                self.say(f"No winner: {m.get('reason') or 'no clean run'}", "#aaaaaa")
            if self.duel is not None and self.duel.mid == m["id"]:
                self.duel = None
            self.solo.reset()

        if inv and self._key_pressed(self.c.get("drag_accept_key", "F9")):
            self.respond(True)
        if inv and self._key_pressed(self.c.get("drag_decline_key", "F10")):
            self.respond(False)
        err, err_at = getattr(self.net, "error", ""), getattr(self.net, "error_at", 0.0)   # 6.1: a new relay / website
        if err and err not in self.toasted_errs and time.time() - err_at < 8:            # message: once as a HUD toast
            self.toasted_errs.add(err)
            self.err_toast = (str(err), time.time() + SHOW_RESULT_S)
        if self.ui is not None:
            self.ui.update(self.view(now), st)

    def view(self, now):
        """What the overlay shows: title, detail, lights (amber x3, green, red), colours."""
        st = self.net.snapshot()
        m, inv = st.get("match"), st.get("invite")
        lights = [False] * 5
        title, detail, tcol, dcol = "DRAG", "", "#00e0ff", "#dddddd"
        if self.duel is not None and self.duel.result is None:
            d = self.duel
            dist_name = "1/8" if d.distance == 201 else "1/4"
            title = f"DUEL vs {d.opponent} · {dist_name} mile"
            left = d.go - now
            for i, t in enumerate(TREE_AMBERS):
                lights[i] = left <= t
            if left > 0:
                detail = "staged, wait for green" if left > TREE_AMBERS[0] else "..."
            else:
                lights[3] = True
                detail = f"GO!  {d.timer.dist:4.0f} m   {d.timer.elapsed(now):5.2f} s   {self.kmh:3.0f} km/h"
            if d.false_start:
                lights[4] = True
                detail, dcol = "RED LIGHT — jumped the start", "#ff5a4a"
        elif self.duel is not None:
            r = self.duel.result
            key = "et_201" if self.duel.distance == 201 else "et_402"
            title = f"DUEL vs {self.duel.opponent}"
            detail = ("no finish" if r.get("dnf") else
                      f"you: {fmt_s(r.get(key))} s  RT {r['reaction'] / 1000:+.3f}") + f" — waiting for {self.duel.opponent}"
            lights[3] = not r.get("false_start")
            lights[4] = bool(r.get("false_start"))
        elif inv:
            dist_name = "1/8" if inv.get("distance") == 201 else "1/4"
            title, tcol = f"CHALLENGE from {inv['from']} · {dist_name} mile", "#ffd24a"
            detail = (f"{self.c.get('drag_accept_key', 'F9')} accept · {self.c.get('drag_decline_key', 'F10')} "
                      f"decline  ({inv.get('expires_in', 0):.0f} s)")
        elif m and m["state"] == "invited":
            title, detail = f"Challenge sent to {m['opponent']}", "waiting for an answer..."
        elif m and m["state"] == "staging":
            title, tcol = f"DUEL vs {m['opponent']}", "#ffd24a"
            me = "READY" if m.get("me_staged") else "stop the car on a straight"
            them = "READY" if m.get("them_staged") else "not ready"
            detail = f"you: {me}  ·  {m['opponent']}: {them}  ({m.get('stage_left', 0):.0f} s)"
        elif self.solo.state == "running":
            detail = f"{self.solo.dist:4.0f} m   {self.solo.elapsed(now):5.2f} s   {self.kmh:3.0f} km/h"
            tcol = "#ff8c1a"
        elif now < self.banner_until:
            detail, dcol = self.banner, self.banner_color
        else:
            if self.solo.state == "armed":
                detail = "armed — launch when you want"
            else:
                pb = self.best.get("et_402")
                detail = (f"session best 1/4: {fmt_s(pb)} s" if pb else
                          "solo timer off (F7 > Settings > Drag timer)" if self.solo.auto == "off" else
                          "stop, hold the brake and the revs, then launch to time it")     # 6.1: arms on revs
            with self.net.lock:
                err = self.net.error if time.time() - self.net.error_at < 8 else ""
            if err:
                if len(err) > 60:             # e.g. the protected-name refusal: the server's words on two lines
                    err = err.replace(": ", ":\n", 1)
                detail, dcol = err, "#ff8c1a"
        return {"title": title, "detail": detail, "lights": lights, "tcol": tcol, "dcol": dcol}

    def hud(self, now):
        """6.1 (2026-12-20): the drag part of the HUD bar (design B). -> {"pill": None | {"lights", "head", "hcol",
        "text", "tcol"}, "toasts": [(text, colour), ...]}. The pill only while the solo timer is armed, running or
        shows its result, and for duels; a challenge to you, a duel's end, the rest of a solo result and each new relay
        message are toasts (timed like the 3.0 panel)."""
        st = self.net.snapshot()
        m, inv = st.get("match"), st.get("invite")
        lights, pill, toasts = [False] * 5, None, []
        soft = "#dddddd"
        solo_result = now < self.banner_until and self.banner_kind == "solo" and bool(self.banner_hud)
        if self.duel is not None and self.duel.result is None:
            d = self.duel
            left = d.go - now
            for i, t in enumerate(TREE_AMBERS):
                lights[i] = left <= t
            head, hcol = f"DUEL vs {d.opponent}", "#ffd24a"
            if left > 0:
                text = f"{'1/8' if d.distance == 201 else '1/4'} mile · " + ("staged, wait for green" if left > TREE_AMBERS[0]
                                                                              else "watch the lights")
            else:
                lights[3] = True
                head, hcol = "GO", "#28ff5a"
                text = f"{d.timer.dist:.0f} m   {d.timer.elapsed(now):.2f} s   {self.kmh:.0f} km/h"
            if d.false_start:
                lights[4], head, hcol, text = True, "RED LIGHT", "#ff5a4a", "jumped the start"
            pill = {"head": head, "hcol": hcol, "text": text, "tcol": soft}
        elif self.duel is not None:
            r = self.duel.result
            key = "et_201" if self.duel.distance == 201 else "et_402"
            lights[3], lights[4] = not r.get("false_start"), bool(r.get("false_start"))
            mine = "no finish" if r.get("dnf") else f"{fmt_s(r.get(key))} s · RT {r['reaction'] / 1000:+.3f}"
            pill = {"head": f"DUEL vs {self.duel.opponent}", "hcol": "#ffd24a", "text": f"{mine} · waiting for them",
                    "tcol": soft}
        elif m and m["state"] == "invited":
            pill = {"head": "DUEL", "hcol": "#ffd24a", "text": f"challenge sent to {m['opponent']} · waiting", "tcol": soft}
        elif m and m["state"] == "staging":
            lights[:3] = [bool(m.get("me_staged"))] * 3
            me = "READY" if m.get("me_staged") else "stop on a straight"
            them = "ready" if m.get("them_staged") else "not ready"
            pill = {"head": f"DUEL vs {m['opponent']}", "hcol": "#ffd24a",
                    "text": f"you {me} · them {them} ({m.get('stage_left', 0):.0f} s)", "tcol": soft}
        elif self.solo.state == "running":
            lights[3] = True
            pill = {"head": "1/4" if self.solo.target >= M_QUARTER else "1/8", "hcol": "#ff8c1a",
                    "text": f"{self.solo.dist:.0f} m   {self.solo.elapsed(now):.2f} s   {self.kmh:.0f} km/h", "tcol": "#eeeeee"}
        elif self.solo.state == "armed":              # armed again right after a run: the next run comes first
            lights[:3] = [True] * 3
            pill = {"head": "DRAG", "hcol": "#00e0ff", "text": "armed · launch when you want", "tcol": soft}
        elif solo_result:
            lights[3] = True
            pill = {"head": "RUN", "hcol": "#00e0ff", "text": self.banner_hud[0], "tcol": self.banner_color}
        if solo_result and self.banner_hud[1]:
            toasts.append((self.banner_hud[1], self.banner_color))
        if inv:
            dist_name = "1/8" if inv.get("distance") == 201 else "1/4"
            toasts.insert(0, (f"CHALLENGE from {inv['from']} · {dist_name} mile · {self.c.get('drag_accept_key', 'F9')} accept · "
                              f"{self.c.get('drag_decline_key', 'F10')} decline ({inv.get('expires_in', 0):.0f} s)", "#ffd24a"))
        if now < self.banner_until and self.banner_kind != "solo" and self.banner:
            toasts.append((self.banner, self.banner_color))
        if self.err_toast and time.time() < self.err_toast[1]:
            toasts.append((self.err_toast[0], "#ff8c1a"))
        if pill is not None:
            pill["lights"] = lights
        return {"pill": pill, "toasts": toasts}


class DragUI:
    """The drag pill on the HUD bar (6.1; 3.0-6.0: a click-through panel of its own) and a normal control window
    (online drivers, challenge, accept/decline) for alt-tab or a second screen."""

    def __init__(self, root, c, mode):
        import tkinter as tk
        self.tk, self.mode, self.c = tk, mode, c
        self.root = root
        self.ov = None                    # 6.1: the HUD bar (HudBar) the drag pill and the drag toasts go to
        self.win = None
        self._online_names = None
        if c.get("drag_overlay", True):
            self._make_overlay()
        if c.get("drag_window", True):
            self._make_window()

    def _make_overlay(self):
        """6.1 (2026-12-20): no panel of its own any more: the lights and times are the drag pill of the HUD bar."""
        self.ov = hud_for(self.root, self.c)

    def _make_window(self):
        tk = self.tk
        fg, bg = "#eeeeee", "#141414"
        if WINDOW is not None:                # 7.2: the Drag tab of the app's window
            w = WINDOW.drag_frame()
            bg = w["bg"]
        else:
            w = tk.Toplevel(self.root)
            w.title("ChilledDVS Drag")
            w.configure(bg="#141414")
            w.geometry("+60+420")
            w.protocol("WM_DELETE_WINDOW", w.iconify)       # closing it only minimises it
        self.me_lbl = tk.Label(w, text="connecting...", fg="#00e0ff", bg=bg, font=("Segoe UI", 10, "bold"),
                               wraplength=300, justify="left")
        self.me_lbl.pack(anchor="w", padx=10, pady=(8, 2))
        tk.Label(w, text="Drivers with the app on your server:", fg=fg, bg=bg, font=("Segoe UI", 9)).pack(anchor="w", padx=10)
        self.lst = tk.Listbox(w, height=7, width=34, bg="#1e1e1e", fg=fg, selectbackground="#00a0c0",
                              activestyle="none", font=("Segoe UI", 10))
        self.lst.pack(padx=10, pady=4, fill="x")
        row = tk.Frame(w, bg=bg)
        row.pack(anchor="w", padx=10)
        self.dist = tk.IntVar(w, value=201 if int(self.c.get("drag_distance") or 402) == 201 else 402)
        for val, txt in ((201, "1/8 mile"), (402, "1/4 mile")):
            tk.Radiobutton(row, text=txt, variable=self.dist, value=val, fg=fg, bg=bg, selectcolor="#333333",
                           activebackground=bg, activeforeground=fg).pack(side="left", padx=(0, 8))
        btns = tk.Frame(w, bg=bg)
        btns.pack(anchor="w", padx=10, pady=6)
        self.b_ch = tk.Button(btns, text="Challenge", width=10, command=self._on_challenge)
        self.b_ok = tk.Button(btns, text="Accept", width=8, command=lambda: self.mode.respond(True))
        self.b_no = tk.Button(btns, text="Decline", width=8, command=lambda: self.mode.respond(False))
        self.b_x = tk.Button(btns, text="Cancel duel", width=10, command=self.mode.cancel)
        for b in (self.b_ch, self.b_ok, self.b_no, self.b_x):
            if WINDOW is not None:
                b.config(bg="#1a202a", fg="#eef0f3", activebackground="#273040", activeforeground="#eef0f3", relief="flat", bd=0,
                         disabledforeground="#5c6573", font=(WINDOW.TEXT, 10), padx=6, pady=6)
            b.pack(side="left", padx=(0, 6))
        self.status = tk.Label(w, text="", fg="#bbbbbb", bg=bg, font=("Segoe UI", 9), wraplength=300, justify="left")
        self.status.pack(anchor="w", padx=10, pady=(0, 8))
        self.win = w

    def _on_challenge(self):
        sel = self.lst.curselection()
        names = self._online_names or []
        if not sel or sel[0] >= len(names):
            self.status.config(text="Pick a driver in the list first.")
            return
        self.mode.challenge(names[sel[0]], self.dist.get())
        self.status.config(text=f"Challenge sent to {names[sel[0]]}...")

    def update(self, v, st):
        if self.ov is not None:
            self.ov.set_drag(self.mode.hud(self.mode.last_t if self.mode.last_t is not None else time.time()))
        now = time.time()
        if self.win is not None and now - getattr(self, "_win_at", 0) >= 0.2:   # 5x a second is plenty
            self._win_at = now
            me = st.get("me")
            text, fg = drag_me_text(self.c["driver_name"], me, getattr(self.mode.net, "auth", None),
                                    getattr(self.mode.net, "refused", ""))
            self.me_lbl.config(text=text, fg=fg)
            names = [o["name"] for o in st.get("online") or [] if me and o.get("server") == me.get("server")]
            if names != self._online_names:
                self._online_names = names
                self.lst.delete(0, "end")
                for n in names:
                    self.lst.insert("end", n)
                if not names:
                    self.lst.insert("end", "(nobody else has the app open here)")
            m, inv = st.get("match"), st.get("invite")
            busy = bool(m and m["state"] in ("invited", "staging", "racing"))
            self.b_ch.config(state="disabled" if busy or not me else "normal")
            self.b_ok.config(state="normal" if inv else "disabled")
            self.b_no.config(state="normal" if inv else "disabled")
            self.b_x.config(state="normal" if busy else "disabled")
            if inv:
                self.status.config(text=f"{inv['from']} challenges you ({'1/8' if inv['distance'] == 201 else '1/4'} mile). "
                                        f"Accept here or press {self.c.get('drag_accept_key', 'F9')} in the game.")
            elif v["detail"] and (busy or time.time() < self.mode.banner_until):
                self.status.config(text=v["title"] + ": " + v["detail"])


def make_drag(c, overlay):
    """DragMode for run_live, or None when drag is off. Shares the drift HUD's Tk root
    (or makes a hidden one when the drift HUD is off)."""
    if not c.get("drag", True):
        return None, None
    root, own = None, None
    if c.get("drag_overlay", True) or c.get("drag_window", True):
        try:
            if overlay is not None:
                root = overlay["root"]
            else:
                import tkinter as tk
                root = own = tk.Tk()
                root.withdraw()
        except Exception as e:
            print("drag windows disabled:", e)
            root = own = None
    try:
        return DragMode(c, root), own
    except Exception as e:
        print("drag disabled:", e)
        return None, None


# ---------------------------------------------------------------- CAREER (4.0, 2026-12-16)
# The EVO Career (chilleddvs.com, /evo/me) is computed by the website from the EVO server log. This app only SHOWS
# it: a daemon thread GETs the public career card (/api/evo-career-card?name=<driver_name>&server=nords; no secret,
# about 1.3 KB) once at start and then once a minute while you are on a ChilledDVS EVO server, and a click-through
# strip under the drag overlay shows rank, wallet, XP and today's contracts, and flashes payouts, rank-ups and
# finished contracts. A payout shows 1-3 minutes after the finish (log -> board -> push -> card cache -> poll).
# 6.1 (2026-12-20): the strip is now part of the HUD bar (HUD BAR below): money + position + XP in the main pill, the
# next contract in the Next pill, the flashes as toasts. CareerView.lines() stays (console, tests), .hud() feeds the bar.
# The app sends nothing to the career, so it cannot be used to earn anything. The game loop only reads a snapshot.
CAREER_POLL_MIN, CAREER_POLL_MAX = 30, 600     # s  clamp for career_poll_s and the website's next_poll_s
CAREER_JITTER = 0.08                           # +-8 % so many apps don't poll in the same second
CAREER_BACKOFF = (60, 120, 240, 480, 600)      # s  after 1, 2, 3, 4, 5+ failures in a row
CAREER_OFFLINE_AFTER = 2                       # failures in a row before the strip says "offline"
CAREER_FIRST_DELAY = 2.0                       # s  first poll after start (let the game loop settle)
CAREER_RECONNECT_GAP = 30.0                    # s  joining a server polls at once if the last try is this old
CAREER_TIMEOUT = 8                             # s  per GET
CAREER_MAX_BYTES = 65536                       # the card is ~1.3 KB; anything bigger is not a card
CAREER_STALE_S = 600                           # s  website data older than this -> "career data N m old"
CAREER_ALIVE_S = 30.0                          # s  drag off: the game counts as live while its packet id moved
CAREER_UI_S = 0.25                             # s  strip refresh (4 Hz)
CAREER_LINE_MAX = 46                           # characters per strip line
FLASH_PAY_S, FLASH_RANK_S, FLASH_SPEND_S = 8.0, 10.0, 5.0
C_BG, C_RANK, C_TEXT, C_SOFT, C_DIM = "#0a0a0a", "#00e0ff", "#eeeeee", "#bbbbbb", "#777777"
C_PAY, C_GOLD, C_WARN = "#3cff6e", "#ffd24a", "#ff8c1a"
C_NEXT = "#ffb000"                             # 6.1: the "Next" label of the HUD bar (EVO amber)


def career_defaults(c):
    """The career keys of config.json (cfg() calls this; setdefault, like the drag keys)."""
    relay = str(c.get("relay_url") or "")
    c.setdefault("career", True)                       # master switch: false = no polls, no strip, no thread
    c.setdefault("career_url", relay.split("/webhook/")[0] + "/api/evo-career-card" if "/webhook/" in relay
                 else "https://chilleddvs.com/api/evo-career-card")
    c.setdefault("career_server", "nords")
    c.setdefault("career_overlay", True)               # the strip on screen (false: console lines only); 6.1: on the HUD bar
    c.setdefault("career_overlay_pos", "+40+290")      # under the drag overlay (+40+175); 6.1: unused (HUD bar)
    c.setdefault("career_poll_s", 60)                  # clamped 30..600
    return c


def career_url(c):
    """The card URL for this driver: only the name (max 40 characters) and the server, never the secret or the
    drag token."""
    q = urllib.parse.urlencode({"name": str(c.get("driver_name") or "").strip()[:40],
                                "server": str(c.get("career_server") or "nords")})
    base = str(c.get("career_url") or "")
    return base + ("&" if "?" in base else "?") + q


def _cint(v):
    """A number from the card, 0 for anything that is not one (the card comes from the network)."""
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return 0


def fmt_money(cur, n):
    """fmt_money("EUR", 5150) -> "€5,150", fmt_money("EUR", -5000) -> "-€5,000"."""
    n, cur = _cint(n), str(cur or "EUR")
    return ("-" if n < 0 else "") + ("€" if cur == "EUR" else cur[:4] + " ") + f"{abs(n):,}"


def fmt_left(s):
    """Seconds as "6 h 54 m" or "4 m" (at least 1 m)."""
    s = max(0, _cint(s))
    return f"{s // 3600} h {s % 3600 // 60:02d} m" if s >= 3600 else f"{max(1, s // 60)} m"


def _trunc(text, n=CAREER_LINE_MAX):
    """One strip line: printable characters only (Tk and the console), cut to n characters with "…"."""
    text = str(text if text is not None else "")
    if not (text.isprintable() and (text.isascii() or max(text) <= "￿")):   # fast path: already clean
        text = "".join(ch if ch.isprintable() and ord(ch) < 0x10000 else ("?" if ch.isprintable() else " ")
                       for ch in text)
    return text if len(text) <= n else text[:n - 1] + "…"


def _say(text):
    """print() that never fails on a console that can't show "→" or a player's name."""
    try:
        print(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(enc, "replace").decode(enc, "replace"))


def _rows(v):
    return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []


def _contract_items(card):
    k = card.get("contracts") if isinstance(card, dict) else None
    return _rows(k.get("items")) if isinstance(k, dict) else []


class CareerNet:
    """GETs the public career card on its own daemon thread; the game loop only calls set_connected() and
    snapshot(). step() runs one poll synchronously (tests, --career-check); start() runs the loop."""

    def __init__(self, url, poll_s=60, clock=time.time, opener=None, rand=random.random):
        self.url, self.clock, self.rand = url, clock, rand
        self.poll_s = max(CAREER_POLL_MIN, min(CAREER_POLL_MAX, _cint(poll_s) or 60))
        self.opener = opener or urllib.request.urlopen
        self.lock = threading.Lock()
        self.version = 0                  # +1 on every new card or status change
        self.card, self.card_at = None, 0.0
        self.status, self.error = "starting", ""   # starting | ok | missing | offline | bad_name
        self.fails = 0                    # failures in a row
        self.connected = False            # seen on a ChilledDVS EVO server (run_live decides)
        self.tried_at = 0.0               # last poll attempt
        self.next_at = clock() + CAREER_FIRST_DELAY
        self.stopped = False              # the website refused the name (400): no polls until restart
        self._wake = threading.Event()

    # -- main thread
    def set_connected(self, on):
        on = bool(on)
        if on and not self.connected and self.tried_at and self.clock() - self.tried_at >= CAREER_RECONNECT_GAP:
            self.next_at = self.clock()   # just joined a server: fresh card now
            self._wake.set()
        self.connected = on

    def snapshot(self):
        with self.lock:
            return self.version, self.card, self.card_at, self.status, self.error

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="career-net").start()
        return self

    # -- network thread
    def due(self):
        """Poll now? The first poll always (shows the wallet at start); after that only while connected."""
        if self.stopped or self.clock() < self.next_at:
            return False
        return self.connected or not self.tried_at

    def _jitter(self, s):
        return s * (1 + CAREER_JITTER * (2 * self.rand() - 1))

    def _set(self, **kw):
        with self.lock:
            changed = any(getattr(self, k) != v for k, v in kw.items())
            for k, v in kw.items():
                setattr(self, k, v)
            if changed:
                self.version += 1

    def step(self):
        now = self.clock()
        self.tried_at = now
        try:
            req = urllib.request.Request(self.url, headers={"User-Agent": UA, "Accept": "application/json"})
            with self.opener(req, timeout=CAREER_TIMEOUT) as resp:
                card = json.loads(resp.read(CAREER_MAX_BYTES).decode("utf-8"))
            if not isinstance(card, dict) or card.get("ok") is not True:
                raise ValueError("not a career card")
        except urllib.error.HTTPError as e:
            if e.code == 400:             # empty / too long name or unknown career_server: retrying won't help
                self.stopped = True
                self._set(status="bad_name", error=self._refused(e))
                return
            return self._failed(now, "career not on the website yet" if e.code == 404 else f"website said {e.code}")
        except ValueError:
            return self._failed(now, "website sent no career card")
        except Exception:
            return self._failed(now, "website unreachable")
        self.fails = 0
        hint, wait = card.get("next_poll_s"), self.poll_s
        if isinstance(hint, (int, float)) and not isinstance(hint, bool):
            wait = max(self.poll_s, min(CAREER_POLL_MAX, hint))
        self.next_at = now + self._jitter(wait)
        self._set(card=card, card_at=now, status="ok" if card.get("found") else "missing", error="")

    @staticmethod
    def _refused(e):
        try:
            msg = json.loads(e.read(1024).decode("utf-8", "replace")).get("error")
        except Exception:
            msg = None
        return _trunc(f"website: {msg}" if isinstance(msg, str) and msg else "website refused driver_name / career_server", 80)

    def _failed(self, now, text):
        self.fails += 1
        self.next_at = now + self._jitter(CAREER_BACKOFF[min(self.fails, len(CAREER_BACKOFF)) - 1])
        if self.fails >= CAREER_OFFLINE_AFTER or self.card is None:
            self._set(status="offline", error=text)   # one miss keeps the last card quietly

    def _loop(self):
        while True:
            try:
                if self.due():
                    self.step()
            except Exception:             # never let the thread die; never hammer the website either
                self.next_at = self.clock() + CAREER_BACKOFF[-1]
            self._wake.wait(1.0)
            self._wake.clear()


class CareerView:
    """Pure (no Tk, no network): cards in, three strip lines out. feed() for every new snapshot version,
    lines() at each strip refresh. Console lines for run_live collect in .events."""

    def __init__(self, name):
        self.name = str(name or "").strip()
        self.prev = None                  # last card with found=True
        self.flash = {}                   # line -> (until, text, colour): a rank-up and a payout show together
        self.events = collections.deque() # console lines, printed by CareerMode
        self.hinted = False               # loose name match hint given
        self.said_missing = None          # reason of the last "not found" console line
        self.last_status, self.last_error = None, None
        self.rental = None                # 2026-12-20 (6.2): the newest private "Rental" row (CareerMode sets it), or None
        self.rental_seen = None           # ... the "at" of the last one flashed

    def _event(self, text):
        self.events.append("[career] " + _trunc(text, 160))

    def _flash(self, until, line, text, colour):
        self.flash[line] = (until, _trunc(text), colour)
        self._event(text)

    def missing_text(self, card, strip=False):
        """Why there is no card. The console gets the whole sentence; on the strip the name is on line 1, so line 3
        stays under CAREER_LINE_MAX characters."""
        name, n = _trunc(self.name, 40), _cint(card.get("count")) or 2
        if strip:
            return {"unknown": "No career yet: finish a route on Nords",
                    "ambiguous": f"{n} drivers use this name: pick a unique one",
                    "placeholder": "Default name: change your name in AC EVO",
                    "unavailable": "Career data not available right now"}.get(card.get("reason"), "No career data")
        return {"unknown": f'No career for "{name}" yet: finish a route on Nords',
                "ambiguous": f'{n} drivers use "{name}": pick a unique name',
                "placeholder": f'"{name}" is a default name: change your name in AC EVO, then restart the app',
                "unavailable": "career data not available right now"}.get(card.get("reason"), "no career data")

    def note(self, status, error):
        """Status changes worth a console line (the strip shows them too)."""
        if (status, error) == (self.last_status, self.last_error):
            return
        before, self.last_status, self.last_error = self.last_status, status, error
        if status == "offline":
            self._event(f"offline: {error} (keeps the last card, tries again later)")
        elif status == "bad_name":
            self._event(f"{error}: restart the app (it takes your name from AC EVO)")
        elif status in ("ok", "missing") and before == "offline":
            self._event("back online")

    def summary(self, card):
        cur = card.get("currency") or "EUR"
        nxt = f" · {_cint(card.get('xp')):,}/{_cint(card.get('next_xp')):,} XP → {card.get('next_rank')}" \
            if card.get("next_xp") else f" · {_cint(card.get('xp')):,} XP"
        return (f"{card.get('driver')}: {card.get('rank')} · {fmt_money(cur, card.get('money'))}"
                f" · P{_cint(card.get('pos'))} of {_cint(card.get('of'))}{nxt}")

    def feed(self, card, now):
        if not isinstance(card, dict):
            return
        if not card.get("found"):
            if card.get("ok") and card.get("reason") != self.said_missing:
                self.said_missing = card.get("reason")
                self._event(self.missing_text(card))
            return
        self.said_missing = None
        p, self.prev = self.prev, card
        if card.get("match") == "loose" and not self.hinted:
            self.hinted = True
            self._event(f'your EVO name on the board is "{_trunc(card.get("driver"), 40)}": drag duel pay only '
                      "matches the exact name, so use the same name in AC EVO")
        if p is None or p.get("driver") != card.get("driver"):
            self._event(self.summary(card))  # baseline: no flash for what happened before the app started
            return
        cur = card.get("currency") or "EUR"
        dm = _cint(card.get("money")) - _cint(p.get("money"))
        dx = _cint(card.get("xp")) - _cint(p.get("xp"))
        if dx < 0:
            return                        # the career was rebuilt or reset: new baseline, no flash
        seen = max([str(r.get("at") or "") for r in _rows(p.get("last_pay"))] or [""])
        new = [r for r in _rows(card.get("last_pay")) if str(r.get("at") or "") > seen]
        earned = [r for r in new if _cint(r.get("money")) > 0 or _cint(r.get("xp")) > 0]
        spent = [r for r in new if _cint(r.get("money")) < 0]
        kc, kp = card.get("contracts"), p.get("contracts")
        same_day = isinstance(kc, dict) and isinstance(kp, dict) and kc.get("date") == kp.get("date")
        done_before = {_cint(i.get("slot")) for i in _contract_items(p) if i.get("done")} if same_day else set()
        k_new = [i for i in _contract_items(card) if i.get("done") and _cint(i.get("slot")) not in done_before]
        if card.get("rank") != p.get("rank") and dx > 0:
            self._flash(now + FLASH_RANK_S, 1, f"RANK UP → {card.get('rank')}", C_GOLD)
        pay = None
        if dx > 0 or dm > 0:
            parts = ([("+" if dm > 0 else "") + fmt_money(cur, dm)] if dm else []) + ([f"+{dx} XP"] if dx > 0 else [])
            what = str(earned[0].get("what") or "") if earned else ""
            if len(earned) > 1:
                what += f" (+{len(earned) - 1} more)"
            pay = "  ".join(parts + ([what] if what else []))
        if k_new:
            k = k_new[0]
            money = f"  +{fmt_money(cur, k.get('money'))}" if _cint(k.get("money")) > 0 else ""
            self._flash(now + FLASH_PAY_S, 3, f"CONTRACT DONE: {k.get('title') or 'contract'}{money}", C_GOLD)
            if pay:
                self._event(pay)            # the payout itself still goes to the console
        elif pay:
            self._flash(now + FLASH_PAY_S, 3, pay, C_PAY)
        elif dm < 0:
            what = str(spent[0].get("what") or "") if spent else ""
            day_pass = None if spent else self._day_pass(cur, dm)      # 2026-12-20 (6.2, CARS 3.5)
            if day_pass:
                self._flash(now + FLASH_SPEND_S, 3, day_pass, C_DIM)
            else:
                self._flash(now + FLASH_SPEND_S, 3, f"{fmt_money(cur, dm)}  {what or 'spent on chilleddvs.com'}", C_DIM)
        old_badges = {str(b.get("id")) for b in _rows(p.get("badges"))}
        for b in _rows(card.get("badges")):
            if str(b.get("id")) not in old_badges:
                self._event(f"badge: {b.get('name') or b.get('id')}")

    # -- cars --
    def _day_pass(self, cur, dm):
        """2026-12-20 (6.2, CARS 3.5): a drop that is exactly the newest private "Rental" row (a day pass: private, so
        the public card has no row for it) -> "DAY PASS · <car> · −€X" once, else None (6.1's "spent" line)."""
        r = self.rental if isinstance(self.rental, dict) else {}
        at, money = _txt(r.get("at"), 40), _cint(r.get("money"))
        if not at or money >= 0 or money != dm or at == self.rental_seen:
            return None
        self.rental_seen = at
        price = f" · −{fmt_money(cur, -money)}"         # the car name is cut, never the price (one strip line)
        return f"DAY PASS · {_txt(r.get('name'), max(8, CAREER_LINE_MAX - 11 - len(price))) or 'a car'}{price}"
    # -- cars --

    def lines(self, now, card, card_at, status, error):
        """-> {"l1", "c1", "l2", "c2", "l3", "c3", "bar"} (bar = 0..1 or None = no bar)."""
        out = {"l1": "EVO CAREER", "c1": C_RANK, "l2": "", "c2": C_DIM, "l3": "", "c3": C_SOFT, "bar": None}
        found = isinstance(card, dict) and bool(card.get("found"))
        if card is None and status == "starting":
            out["l3"] = "connecting to chilleddvs.com..."
        if found:
            cur = card.get("currency") or "EUR"
            pos, of = _cint(card.get("pos")), _cint(card.get("of"))
            out["l1"] = _trunc(f"{str(card.get('rank') or 'driver').upper()} · {fmt_money(cur, card.get('money'))}"
                               + (f" · P{pos} of {of}" if pos else ""))
            xp, lo, hi = _cint(card.get("xp")), _cint(card.get("rank_xp")), _cint(card.get("next_xp"))
            if hi > lo:
                out["bar"] = max(0.0, min(1.0, (xp - lo) / (hi - lo)))
                out["l2"] = _trunc(f"{xp:,}/{hi:,} XP → {card.get('next_rank') or ''}", 30)
            else:
                out["bar"], out["l2"] = 1.0, _trunc(f"{xp:,} XP · top rank", 30)
            k, items = card.get("contracts"), _contract_items(card)
            total = _cint(k.get("total")) if isinstance(k, dict) else 0
            if total and items:
                done, todo = _cint(k.get("done")), [i for i in items if not i.get("done")]
                if not todo:
                    ends = k.get("ends_in_s")
                    left = _cint(ends) - (now - card_at) if isinstance(ends, (int, float)) else None
                    out["l3"] = _trunc(f"Contracts {done}/{total} done"
                                       + (f" · new in {fmt_left(left)}" if left is not None and left > 0 else ""))
                    out["c3"] = C_PAY
                else:
                    i = todo[0]
                    goal, prog = _cint(i.get("goal")), i.get("progress")
                    extra = f" ({_cint(prog)}/{goal})" if goal > 1 and isinstance(prog, (int, float)) else ""
                    head = f"Contracts {done}/{total} · "       # cut the title, never the progress
                    title = _trunc(i.get("title") or "", max(8, CAREER_LINE_MAX - len(head) - len(extra)))
                    out["l3"], out["c3"] = _trunc(head + title + extra), C_TEXT
            else:
                out["l3"] = _trunc(f"Routes {_cint(card.get('routes'))}/{_cint(card.get('routes_total'))}"
                                   f" · drag wins {_cint(card.get('drag_wins'))}")
        elif isinstance(card, dict):
            out["l1"] = _trunc(f"EVO CAREER · {self.name}" if self.name else "EVO CAREER")
            out["l3"], out["c3"] = _trunc(self.missing_text(card, strip=True)), C_TEXT
        if status in ("offline", "bad_name"):
            if status == "offline":                 # cut the reason, never the age of what is on screen
                head = "" if str(error).startswith("career") else "offline: "
                tail = f" · last {fmt_left(now - card_at)} ago" if card_at else ""
                text = head + _trunc(error, max(8, CAREER_LINE_MAX - len(head) - len(tail))) + tail
            else:
                text = f"career off: {error}"
            out["l3"], out["c3"] = _trunc(text), C_WARN
            if found:
                out["c1"] = C_DIM         # last known values stay on screen, dimmed
        elif found and _cint(card.get("data_age_s")) > CAREER_STALE_S:
            out["l3"], out["c3"] = _trunc(f"career data {fmt_left(card.get('data_age_s'))} old"), C_WARN
        for line, (until, text, colour) in self.flash.items():
            if now < until:
                out[f"l{line}"], out[f"c{line}"] = text, colour
        return out

    def hud(self, now, card, card_at, status, error, medal=None, more=None):
        """6.1 (2026-12-20): the career part of the HUD bar (pure). -> {"money", "pos", "xp" (0..1 | None), "dim",
        "next": (label, text, progress, label colour) | None, "toasts": [(text, colour), ...]}. medal: what the F7 menu
        knows about your closest medal ({"text", "prog"} | None), the Next pill once today's contracts are done.
        2026-12-20 (6.2): more = {"live": RPMode.live_pill(), "items": evo_menu2.next_items(), "events": the setting}
        (MenuMode.hud_next62): the Next pill takes the first item of C2's list (next62()); None = exactly 6.1's."""
        out = {"money": "", "pos": "", "xp": None, "dim": False, "next": None, "toasts": []}
        found = isinstance(card, dict) and bool(card.get("found"))
        src = "status"                          # 6.2: where the 6.1 Next came from (contract, medal, done, routes)
        if card is None and status == "starting":
            out["next"] = ("Career", "connecting to chilleddvs.com…", "", C_DIM)
        if found:
            cur = card.get("currency") or "EUR"
            pos, of = _cint(card.get("pos")), _cint(card.get("of"))
            out["money"] = fmt_money(cur, card.get("money"))
            out["pos"] = f"P{pos}/{of}" if pos and of else (f"P{pos}" if pos else "")
            xp, lo, hi = _cint(card.get("xp")), _cint(card.get("rank_xp")), _cint(card.get("next_xp"))
            out["xp"] = max(0.0, min(1.0, (xp - lo) / (hi - lo))) if hi > lo else 1.0
            k, items = card.get("contracts"), _contract_items(card)
            total = _cint(k.get("total")) if isinstance(k, dict) else 0
            if total and items:
                done, todo = _cint(k.get("done")), [i for i in items if not i.get("done")]
                if todo:
                    i = todo[0]
                    goal, prog = _cint(i.get("goal")), i.get("progress")
                    out["next"] = ("Next", _trunc(i.get("title") or "contract", 80),
                                   f"{_cint(prog)}/{goal}" if goal > 1 and isinstance(prog, (int, float)) else f"{done}/{total}",
                                   C_NEXT)
                    src = "contract"
                elif isinstance(medal, dict) and medal.get("text"):
                    out["next"] = ("Next", _trunc(medal["text"], 80), _trunc(medal.get("prog") or "", 30), C_NEXT)
                    src = "medal"
                else:
                    ends = k.get("ends_in_s")
                    left = _cint(ends) - (now - card_at) if isinstance(ends, (int, float)) else None
                    out["next"] = ("Done", f"Contracts {done}/{total}",
                                   f"new in {fmt_left(left)}" if left is not None and left > 0 else "", C_PAY)
                    src = "done"
            else:
                out["next"] = ("Routes", f"{_cint(card.get('routes'))}/{_cint(card.get('routes_total'))}",
                               f"drag wins {_cint(card.get('drag_wins'))}", C_RANK)
                src = "routes"
        elif isinstance(card, dict):
            out["next"] = ("Career", self.missing_text(card, strip=True), "", C_RANK)
        if status in ("offline", "bad_name"):
            src = "status"
            if status == "offline":
                tail = f"last {fmt_left(now - card_at)} ago" if card_at else ""
                out["next"] = ("Offline", _trunc(str(error), 80), tail, C_WARN)
            else:
                out["next"] = ("Career off", _trunc(str(error), 80), "", C_WARN)
            out["dim"] = found                  # last known values stay on screen, dimmed
        elif found and _cint(card.get("data_age_s")) > CAREER_STALE_S:
            src = "status"
            out["next"] = ("Career", f"data {fmt_left(card.get('data_age_s'))} old", "", C_WARN)
        for line in sorted(self.flash):         # rank up first, then the payout / contract / bet offer
            until, text, colour = self.flash[line]
            if now < until:
                out["toasts"].append((text, colour))
        if more is not None and src != "status":
            next62(out, src, medal, more)       # 2026-12-20 (6.2): C2's Next list
        return out


# -- challenges 2.0 --
def _next_col(v, default):
    """A Next label colour: "#rrggbb", or a colour key of NEXT62_COL, else default."""
    if isinstance(v, str) and _HEX_COL.match(v):
        return v
    return NEXT62_COL.get(v, default) if isinstance(v, str) else default


def _next_split(text, prog):
    """A text without its own progress: a short last " · " part becomes the progress (never cut, like 6.1's 0/3)."""
    if prog or " · " not in text:
        return text, prog
    head, _, tail = text.rpartition(" · ")
    return (head, tail) if head and tail and len(tail) <= 14 else (text, prog)


def next62(out, src, medal, more):
    """Pure (2026-12-20, 6.2, INTEGRATION_62 4.2, C2 10.10): the Next pill from C2's list into out (CareerView.hud()):
    1 the live event (RPMode.live_pill()), then evo_menu2.next_items() by their "order" (2 duel or bet window, 3 a
    challenge ending within 24 h, 4 contract or Route of the Day, 5 personal, 6 public near me, 7 pick, 8 Together,
    10 progress.next). "Events and challenges" (more["events"]): off drops C2's items 1-8, mine drops 6 and every item
    marked public. 6.1's own Next takes its place in the list where C2 gives nothing of that order (the contract as 4,
    the closest medal as 9, "Done" or "Routes" as 10), so the setting never hides what 6.1 showed. No C2 item at all
    = 6.1's Next untouched. Sets out["next_order"] (1-10), and out["next62"] when C2's item won."""
    more = _dct(more)
    ev = more.get("events") if more.get("events") in ("all", "mine", "off") else "all"
    cands = []                                     # (order, label, text, prog, colour, public)
    live = _hud_pair(more.get("live"))
    if live:
        text, prog = _next_split(_trunc(live[0], 80), "")
        cands.append((1, "Live", text, _trunc(prog, 30), _next_col(live[1], C_RANK), False))
    items = more.get("items") if isinstance(more.get("items"), (list, tuple)) else []
    for it in items[:12]:
        if not isinstance(it, dict):
            continue
        order = it.get("order")
        if isinstance(order, bool) or not isinstance(order, int) or not 1 <= order <= 10:
            continue
        s = lambda k, n: _txt(it[k], n) if isinstance(it.get(k), str) else ""      # noqa: E731 (texts only)
        text = s("text", 80)
        if not text.strip():
            continue
        text, prog = _next_split(text, s("prog", 30))
        cands.append((order, s("label", 16) or "Next", text, prog, _next_col(it.get("colour"), C_NEXT),
                      it.get("public") is True))
    if not cands:
        return out
    keep = [c + (True,) for c in cands if not ((ev == "off" and c[0] <= 8) or (ev == "mine" and (c[0] == 6 or c[5])))]
    have = {c[0] for c in keep}
    fill = {"contract": 4, "done": 10, "routes": 10}.get(src)
    if fill and fill not in have and out.get("next"):
        keep.append((fill,) + tuple(out["next"]) + (False, False))
    if isinstance(medal, dict) and medal.get("text") and 9 not in have:
        keep.append((9, "Next", _trunc(medal["text"], 80), _trunc(medal.get("prog") or "", 30), C_NEXT, False, False))
    if not keep:
        return out
    best = min(keep, key=lambda c: c[0])           # the first of the list (min keeps the first of equal orders)
    out["next"], out["next_order"] = tuple(best[1:5]), best[0]
    if best[6]:
        out["next62"] = True
    return out
# -- challenges 2.0 --


class CareerHUD:
    """6.1 (2026-12-20): the career part of the HUD bar (money, position, XP, the Next pill, career toasts); 4.0-6.0 it
    was a strip of its own. update(v) gets CareerView.lines() plus "hud" (CareerView.hud())."""

    def __init__(self, root, c):
        self.ov = hud_for(root, c)

    def update(self, v):
        self.ov.set_career(v.get("hud"))


class CareerMode:
    """Glue for run_live: tick() every loop reads one snapshot, feeds a new card to the view, prints its console
    lines and refreshes the strip at most 4x a second."""

    def __init__(self, c, root=None, net=None, clock=time.time):
        self.c = c
        self.view = CareerView(c["driver_name"])
        self.hud = None
        if root is not None and c.get("career_overlay", True):
            try:
                self.hud = CareerHUD(root, c)
            except Exception as e:        # no strip, but the console lines still come
                print("career strip disabled:", e)
        self.net = net or CareerNet(career_url(c), c.get("career_poll_s", 60), clock=clock).start()
        self.seen, self.ui_at = -1, 0.0
        self.medal = None                 # 6.1: () -> the F7 menu's closest medal for the HUD's Next pill (run_live sets it)
        self.next62 = None                # 2026-12-20 (6.2): () -> MenuMode.hud_next62() for C2's Next list (wire_hud)
        self.rental = None                # 2026-12-20 (6.2): () -> the newest private Rental row, the DAY PASS flash (wire_hud)

    @staticmethod
    def _hook(fn):
        if not callable(fn):
            return None
        try:
            return fn()
        except Exception:                 # a broken hook never stops the tick
            return None

    def tick(self, now, connected):
        self.net.set_connected(connected)
        ver, card, card_at, status, error = self.net.snapshot()
        if ver != self.seen:
            self.seen = ver
            self.view.note(status, error)
            if self.rental is not None:
                self.view.rental = self._hook(self.rental)      # 6.2: the DAY PASS flash (CARS 3.5)
            self.view.feed(card, now)
        while self.view.events:
            _say("\n  " + self.view.events.popleft())
        if self.hud is not None and now - self.ui_at >= CAREER_UI_S:
            self.ui_at = now
            v = self.view.lines(now, card, card_at, status, error)
            medal = None
            if callable(self.medal):
                try:
                    medal = self.medal()
                except Exception:
                    medal = None
            more = self._hook(self.next62) if self.next62 is not None else None      # 6.2: C2's Next list
            v["hud"] = self.view.hud(now, card, card_at, status, error, medal, more)  # 6.1: the HUD bar
            self.hud.update(v)


class GameLive:
    """Drag off, so no relay presence: the game counts as live while the physics packet id (offset 0) changed in
    the last CAREER_ALIVE_S seconds. Reads it at most once a second."""

    def __init__(self, read_pid, window=CAREER_ALIVE_S, every=1.0):
        self.read_pid, self.window, self.every = read_pid, window, every
        self.pid, self.read_at, self.moved_at = None, None, None

    def step(self, now):
        if self.read_at is None or now - self.read_at >= self.every:
            self.read_at = now
            pid = self.read_pid()
            if self.pid is not None and pid != self.pid:
                self.moved_at = now
            self.pid = pid
        return self.moved_at is not None and now - self.moved_at < self.window


def read_packet_id(m):
    return struct.unpack_from("<i", m.read(4), OFF_PACKET_ID)[0]


def make_career(c, overlay=None, drag_root=None):
    """(CareerMode | None, own Tk root | None) for run_live. The strip shares the drift HUD's Tk root, else the
    drag root, else gets a hidden root of its own (run_live updates that one). Never stops the scorer."""
    if not c.get("career", True):
        return None, None
    root, own = None, None
    try:
        if c.get("career_overlay", True):
            if overlay is not None:
                root = overlay["root"]
            elif drag_root is not None:
                root = drag_root
            else:
                try:
                    import tkinter as tk
                    root = own = tk.Tk()
                    root.withdraw()
                except Exception as e:
                    print("career strip disabled:", e)
        return CareerMode(c, root), own
    except Exception as e:
        print("career disabled:", e)
        if own is not None:
            try:
                own.destroy()
            except Exception:
                pass
        return None, None


# ---------------------------------------------------------------- HUD BAR (6.1, 2026-12-20)
# Design B (testers on 6.0: three boxes stacked top left, under the roleplay map, and one of them never went away):
# one bar in the top centre of the screen (F7 > Settings > HUD position: bottom), made of small rounded pills:
#     [ 12,450 x1.4 | €5,150 P2/9 | XP bar ]      main: drift score + multiplier, money + position, XP to the next rank
#       [ Next  Finish Adenau Bergab  0/3 ]       the next contract (or medal); offline / no career say it here
#        [ lights  1/4  312 m  9.84 s ]           drag: only while the timer is armed, running or shows a result; duels
#   [ RANK UP → Local | +€650 +20 XP finish ]     toasts: drag results, challenges, payouts, rank-ups (timed as before)
# One window over the centre half of the screen (HUD_BAND_H tall), see-through except the pills, click-through, always
# on top. The roleplay overlay keeps to a corner (contract with evo_rp_app); if a player moves it over the pills, the
# bar takes the other edge. The drift scorer, the drag timer and the career feed it (set_drift / set_drag / set_career).
HUD_BAND_H = 150           # design px (x hud_scale(): 1.0 at 1080p): the band the bar lives in, top or bottom centre
HUD_EDGE, HUD_GAP = 10, 6  # from the screen edge / between two pills
HUD_H = {"main": 34, "next": 26, "drag": 28, "toast": 28}
HUD_PAD = {"main": 14, "next": 12, "drag": 12, "toast": 14}
HUD_MAX_W = {"main": 560, "next": 420, "drag": 420, "toast": 560}   # longer text is cut with "…"
HUD_SEP_W, HUD_LAMP, HUD_LAMP_GAP = 25, 10, 4
HUD_UI_S = 0.05            # redraw at most 20x a second, and only when something on it changed
HUD_PLACE_S = 0.5          # check the position setting and the roleplay overlay twice a second
HUD_KEY = "#010203"        # the see-through colour of the window
HUD_BG, HUD_LINE, HUD_SEP, HUD_TRACK = "#0f1216", "#232a35", "#2e3643", "#232a35"
HUD_FG, HUD_SOFT, HUD_DIM, HUD_MONEY = "#eef0f3", "#bbbbbb", "#8d96a3", "#3ddc84"
HUD_LAMP_OFF = ("#3a2a00", "#3a2a00", "#3a2a00", "#003a10", "#3a0000")
HUD_LAMP_ON = ("#ffb000", "#ffb000", "#ffb000", "#28ff5a", "#ff2a2a")
HUD_BARS = weakref.WeakSet()   # every HUD bar of this app: F7 > Settings changes reach them at once
# -- 6.2 shared --
# 2026-12-20 (6.2, INTEGRATION_62 4.2): the 3-pill rule. With any 6.2 data (a car pill, a toast of the queue, a 6.2 Next
# item) the bar shows at most 3 pills: main (560 px), Next (420 px with two pills, 340 px with three) and slot 3 = the
# first of drag > toast > car (340 px). Those kinds live here; the 6.1 kinds keep HUD_H / HUD_PAD / HUD_MAX_W (stage
# test_evo_hud61 pins them and the envelope). No 6.2 data = the 6.1 bar exactly.
HUD62_H = {"next3": 26, "drag3": 28, "toast3": 28, "car": 28}
HUD62_PAD = {"next3": 12, "drag3": 12, "toast3": 14, "car": 12}
HUD62_MAX_W = {"next3": 340, "drag3": 340, "toast3": 340, "car": 340}
HUD_CAR_NAME = 24          # the car name in the car pill: 24 characters + "…"
HUD_CAR_COL = {"ok": HUD_MONEY, "fg": HUD_FG, "muted": HUD_DIM}     # never amber or red (D2): anything else is fg
# the Next pill's label colour from a colour key of evo_menu2 / evo_rp_app (or a "#rrggbb")
NEXT62_COL = {"accent": C_NEXT, "next": C_NEXT, "ok": C_PAY, "money": C_PAY, "gold": C_GOLD, "rank": C_RANK,
              "live": C_RANK, "warn": C_WARN, "fg": HUD_FG, "muted": HUD_DIM, "dim": HUD_DIM}
_HEX_COL = re.compile(r"^#[0-9a-fA-F]{6}$")


def _hud_h(kind):
    return HUD_H[kind] if kind in HUD_H else HUD62_H[kind]


def _hud_pad(kind):
    return HUD_PAD[kind] if kind in HUD_PAD else HUD62_PAD[kind]


def _hud_max(kind):
    return HUD_MAX_W[kind] if kind in HUD_MAX_W else HUD62_MAX_W[kind]
# -- 6.2 shared --


def hud_scale(sw, sh):
    """The HUD bar's scale: 1.0 at 1080p, 1.33 at 1440p, 2.0 at 4K (like the menu); at least 0.75 on smaller screens,
    and its widest pill always fits the centre half of the screen."""
    s = min(2.0, max(0.75, min(sw / 1920, sh / 1080)))
    return max(0.4, min(s, sw / 2 / (HUD_MAX_W["toast"] + 8)))


def hud_band(sw, sh, S, pos="top"):
    """(x, y, w, h) of the HUD bar's window on the screen: the centre half of the screen, at its top or bottom edge."""
    w, h = int(sw // 2), int(round(HUD_BAND_H * S))
    return int(sw // 4), (sh - h if pos == "bottom" else 0), w, h


def _rects_meet(a, b):
    """Two (x, y, w, h) rectangles overlap (touching edges do not count)."""
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _rect4(r):
    """(x, y, w, h) as ints, or None for anything else (the roleplay overlay's hud_rect() is someone else's code)."""
    try:
        x, y, w, h = (int(v) for v in r)
    except Exception:
        return None
    return (x, y, w, h) if w > 0 and h > 0 else None


def hud_pills(drift=None, career=None, drag=None, more=None):
    """Pure: the pills of the HUD bar, the main pill first. drift: {"active", "score", "mult", "best"} | None (the drift
    HUD is off); career: CareerView.hud() | None; drag: DragMode.hud() | None. -> [(kind, parts)]; parts:
    ("t", text, font, px, colour) text / ("cut", text, font, px, colour) text cut with "…" first when the pill is too wide /
    ("gap", px) / ("sep",) a thin divider / ("bar", w, h, 0..1, colour) / ("lamps", (5 bools)). font: num | head | text.
    2026-12-20 (6.2): more = hud_more()'s {"car": (text, colour key) | None, "toast": (text, kind) | None}; with a car
    pill, a queued toast or a 6.2 Next item (career["next62"]) the bar keeps to 3 pills (hud_pills62), else 6.1's."""
    pills, main = [], []
    if drift is not None:
        if drift.get("active"):
            main += [("t", f"{_cint(drift.get('score')):,}", "num", 17, C_RANK), ("gap", 6),
                     ("t", f"x{float(drift.get('mult') or 1.0):.1f}", "text", 12, HUD_DIM)]
        else:
            best = _cint(drift.get("best"))
            main += [("t", f"{best:,}", "num", 17, C_RANK), ("gap", 6), ("t", "best" if best else "ready", "text", 12, HUD_DIM)]
    if career:
        dim = bool(career.get("dim"))
        if career.get("money"):
            main += ([("sep",)] if main else []) + [("t", career["money"], "num", 14, HUD_DIM if dim else HUD_MONEY)]
            if career.get("pos"):
                main += [("gap", 7), ("t", career["pos"], "text", 12, HUD_DIM if dim else HUD_SOFT)]
        if isinstance(career.get("xp"), (int, float)):
            main += ([("sep",)] if main else []) + [("bar", 38, 4, max(0.0, min(1.0, float(career["xp"]))),
                                                     HUD_DIM if dim else C_RANK)]
    if main:
        pills.append(("main", main))
    nxt = (career or {}).get("next")
    if nxt:
        label, text, prog, col = nxt
        parts = [("t", label, "head", 12, col), ("gap", 8), ("cut", text, "text", 12, HUD_FG)]
        if prog:
            parts += [("gap", 8), ("t", prog, "text", 12, HUD_DIM)]
        pills.append(("next", parts))
    pill = (drag or {}).get("pill")
    if pill:
        lights = tuple(bool(x) for x in (list(pill.get("lights") or []) + [False] * 5)[:5])
        parts = [("lamps", lights), ("gap", 10), ("t", pill.get("head") or "DRAG", "head", 12, pill.get("hcol") or C_RANK)]
        if pill.get("text"):
            parts += [("gap", 8), ("cut", pill["text"], "text", 12, pill.get("tcol") or HUD_FG)]
        pills.append(("drag", parts))
    toasts = list((drag or {}).get("toasts") or []) + list((career or {}).get("toasts") or [])
    if toasts:
        parts = []
        for text, col in toasts[:3]:
            parts += ([("sep",)] if parts else []) + [("cut", str(text), "head", 12.5, col)]
        pills.append(("toast", parts))
    if more is not None or (career or {}).get("next62"):
        return hud_pills62(pills, career, more)
    return pills


# -- 6.2 shared --
def _hud_pair(v):
    """(text, key) of RPMode.car_pill() / live_pill() / a toast of the queue, or None for anything else."""
    if not isinstance(v, (tuple, list)) or len(v) != 2 or not isinstance(v[0], str):
        return None
    text = _trunc(" ".join(v[0].split()), 200)
    return (text, v[1] if isinstance(v[1], str) else "") if text else None


def hud_car_text(text):
    """The car pill's text with the car name (the part after the first " · " of a "YOUR CAR · name · ..." text) cut
    to HUD_CAR_NAME characters + "…" (INTEGRATION_62 4.2); a text without one stays as it is."""
    bits = str(text or "").split(" · ")
    if len(bits) >= 3 and len(bits[1]) > HUD_CAR_NAME:
        bits[1] = bits[1][:HUD_CAR_NAME].rstrip() + "…"
    return " · ".join(bits)


def hud_pills62(pills, career=None, more=None):
    """Pure (2026-12-20, 6.2): the 3-pill rule over hud_pills()'s 6.1 pills (INTEGRATION_62 4.2). Slot 1 main, slot 2
    Next ("next" up to 420 px with two pills, "next3" up to 340 px with three), slot 3 the first of drag ("drag3") >
    toast ("toast3": the drag and career toasts, at most 2, else the queue's toast) > car ("car"). The car pill hides
    while a drag pill or a Next item 1-3 shows (career["next_order"]) and when there is none; F7 open = no bar at all
    (HudBar.hide_when). No car pill, no queued toast and no 6.2 Next item: the 6.1 pills unchanged."""
    more = more if isinstance(more, dict) else {}
    car, queued = _hud_pair(more.get("car")), _hud_pair(more.get("toast"))
    if not (car or queued or (career or {}).get("next62")):
        return pills
    have = dict(pills)
    out = [("main", have["main"])] if "main" in have else []
    slot3 = None
    if "drag" in have:
        slot3 = ("drag3", have["drag"])
    elif "toast" in have:
        parts = have["toast"]
        cut = [i for i, p in enumerate(parts) if p[0] == "sep"]
        slot3 = ("toast3", parts[:cut[1]] if len(cut) > 1 else parts)          # two toasts at most in 340 px
    elif queued:
        text, kind = queued
        slot3 = ("toast3", [("cut", text, "head", 12.5, TOAST62_COL.get(kind, HUD_FG))])
    elif car and _cint((career or {}).get("next_order")) not in (1, 2, 3):
        text, key = car
        slot3 = ("car", [("cut", hud_car_text(text), "head", 12, HUD_CAR_COL.get(key, HUD_FG))])
    if "next" in have:
        out.append(("next3" if slot3 else "next", have["next"]))
    if slot3:
        out.append(slot3)
    return out
# -- 6.2 shared --


def _hud_cut(text, maxw, measure):
    """text, or its longest start + "…" that measures <= maxw ("" when not even that fits)."""
    text = str(text)
    if measure(text) <= maxw:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(text[:mid].rstrip() + "…") <= maxw:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…" if lo else ""


def hud_part_w(p, S, measure):
    k = p[0]
    if k in ("t", "cut"):
        return measure(p[2], p[3], p[1]) if p[1] else 0
    if k == "gap":
        return p[1] * S
    if k == "sep":
        return HUD_SEP_W * S
    if k == "bar":
        return p[1] * S
    if k == "lamps":
        return (5 * HUD_LAMP + 4 * HUD_LAMP_GAP) * S
    return 0


def hud_fit(kind, parts, S, measure, room=None):
    """Pure: (parts, width px) of one pill at scale S, its text cut so the pill is at most HUD_MAX_W[kind] (and room px)
    wide: the "cut" texts first (the last one first), plain texts only if that is not enough.
    measure(font, px, text) -> px at this scale."""
    maxw = _hud_max(kind) * S if room is None else min(_hud_max(kind) * S, room)     # 6.2: also the 6.2 kinds
    parts = list(parts)
    ws = [hud_part_w(p, S, measure) for p in parts]
    total = 2 * _hud_pad(kind) * S + sum(ws)
    for kinds in (("cut",), ("t",)):
        for i in reversed(range(len(parts))):
            if total <= maxw:
                break
            p = parts[i]
            if p[0] not in kinds or not p[1]:
                continue
            text = _hud_cut(p[1], max(0.0, ws[i] - (total - maxw)), lambda t, p=p: measure(p[2], p[3], t))
            nw = measure(p[2], p[3], text) if text else 0
            total -= ws[i] - nw
            ws[i] = nw
            parts[i] = (p[0], text) + tuple(p[2:])
    return parts, min(total, maxw)


def hud_layout(sizes, S, band_w, band_h, pos="top"):
    """Pure: [(kind, w px)] -> [(x, y, w, h)] of each pill in the band window, centred; top: the main pill nearest the
    top edge, bottom: nearest the bottom edge (the stack mirrors)."""
    out, y = [], HUD_EDGE * S
    for kind, w in sizes:
        h = _hud_h(kind) * S
        out.append((int(round((band_w - w) / 2)), int(round(y if pos != "bottom" else band_h - y - h)),
                    int(round(w)), int(round(h))))
        y += h + HUD_GAP * S
    return out


class HudBar:
    """6.1 (2026-12-20): the HUD bar (design B, see above). Tk only touched when what it shows changed (at most every
    HUD_UI_S); the window is created once and stays (empty = fully see-through), so it never takes the game's focus."""

    def __init__(self, root, c, screen=None, scale=None, click_through=True):
        import tkinter as tk
        import tkinter.font as tkfont
        self.tk, self.root, self.c = tk, root, c
        self.sw, self.sh = screen or (root.winfo_screenwidth(), root.winfo_screenheight())
        self.S = scale or hud_scale(self.sw, self.sh)
        fam = set(tkfont.families(root))
        pick = lambda *names: next((n for n in names if n in fam), names[-1])          # noqa: E731
        self.FONT = {"num": (pick("Bahnschrift", "Segoe UI"), "bold"),
                     "head": (pick("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold", "Segoe UI"), "normal"),
                     "text": (pick("Bahnschrift", "Segoe UI"), "normal")}
        self._tkfont, self.fonts = tkfont, {}
        self.drift = self.career = self.drag = None
        self.rp_rect = None        # () -> the roleplay overlay's (x, y, w, h) on the screen or None (run_live sets it)
        self.hide_when = None      # () -> True while the bar stays empty (the F7 menu is open)
        self.more_fn = None        # 2026-12-20 (6.2): (drag, career) -> hud_more()'s car pill and toast (wire_hud sets it)
        self.pos, self.sizes, self.boxes = None, [], []   # boxes: the pills on the screen as last drawn
        self.drawn_key, self.drawn_at, self.placed_at, self._after = None, 0.0, 0.0, None
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=HUD_KEY)
        try:
            self.win.attributes("-transparentcolor", HUD_KEY)
        except Exception:
            pass
        self.cv = tk.Canvas(self.win, bg=HUD_KEY, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self._place(force=True)
        self.win.deiconify()
        self.win.update_idletasks()
        self.win.lift()                             # over the app's other always-on-top windows made before it
        if click_through:
            self._click_through()
        HUD_BARS.add(self)

    def _click_through(self):
        try:
            u = _u32()
            hwnd = _frame_hwnd(self.win)
            ex = u.GetWindowLongW(hwnd, -20)
            u.SetWindowLongW(hwnd, -20, ex | 0x80000 | 0x20 | 0x08000000)   # LAYERED | TRANSPARENT | NOACTIVATE
            key = int(HUD_KEY[1:3], 16) | int(HUD_KEY[3:5], 16) << 8 | int(HUD_KEY[5:7], 16) << 16
            u.SetLayeredWindowAttributes(hwnd, key, 235, 0x1 | 0x2)          # LWA_COLORKEY | LWA_ALPHA
        except Exception:
            pass

    # -- what feeds it
    def set_drift(self, active, score, mult, best):
        self.drift = {"active": bool(active), "score": int(score), "mult": round(float(mult), 1), "best": int(best)}
        self.tick()

    def set_drag(self, v):
        self.drag = v if isinstance(v, dict) else None
        self.tick()

    def set_career(self, v):
        self.career = v if isinstance(v, dict) else None
        self.tick()

    # -- where
    def band(self):
        """(x, y, w, h) on the screen of the band the bar uses now (the F7 card keeps clear of it)."""
        return hud_band(self.sw, self.sh, self.S, self.pos or "top")

    def _rp(self):
        if not callable(self.rp_rect):
            return None
        try:
            return _rect4(self.rp_rect())
        except Exception:
            return None

    def envelope(self, pos):
        """(x, y, w, h) on the screen of the most the pills can cover at that edge (all four, the widest width). The
        bar's edge is judged by this, not by what shows right now, so it never jumps as toasts come and go."""
        bx, by, bw, bh = hud_band(self.sw, self.sh, self.S, pos)
        ew = min(max(HUD_MAX_W.values()) * self.S, bw - 8)
        eh = (sum(HUD_H.values()) + HUD_GAP * (len(HUD_H) - 1)) * self.S
        y = HUD_EDGE * self.S if pos != "bottom" else bh - HUD_EDGE * self.S - eh
        return int(bx + (bw - ew) / 2), int(by + y), int(ew), int(round(eh))

    def _place(self, force=False):
        want = "bottom" if self.c.get("hud_pos") == "bottom" else "top"
        pos, rp = want, self._rp()
        if rp is not None:
            other = "top" if want == "bottom" else "bottom"
            if _rects_meet(self.envelope(want), rp) and not _rects_meet(self.envelope(other), rp):
                pos = other                     # the roleplay overlay reaches where the pills go: the other edge
        if pos != self.pos or force:
            self.pos = pos
            x, y, w, h = hud_band(self.sw, self.sh, self.S, pos)
            self.win.geometry(f"{w}x{h}+{x}+{y}")
            self.cv.configure(width=w, height=h)
            self.drawn_key = None
        # 2026-12-20 (6.1): back on top twice a second. Closing the F7 menu gives the focus back to the window that had
        # it (SetForegroundWindow), which puts an always-on-top window over the bar; it never got lifted again.
        # Click-through and WS_EX_NOACTIVATE: lifting never takes the focus from the game.
        self.win.lift()

    def restyle(self):
        """F7 > Settings changed (HUD position): place and draw again now."""
        self.placed_at = 0.0
        self.drawn_at = 0.0
        self.tick()

    def close(self):
        """Gone for good (demo end, tests): no late redraw, no window."""
        HUD_BARS.discard(self)
        try:
            if self._after is not None:
                self.root.after_cancel(self._after)
            self._after = None
            self.win.destroy()
        except Exception:
            pass

    # -- drawing
    def font(self, key, px):
        f = self.fonts.get((key, px))
        if f is None:
            fam, weight = self.FONT[key]
            f = self.fonts[(key, px)] = self._tkfont.Font(root=self.root, family=fam, size=-max(7, int(round(px * self.S))),
                                                           weight=weight)
        return f

    def measure(self, key, px, text):
        return self.font(key, px).measure(text)

    def tick(self, now=None):
        now = time.time() if now is None else now
        try:
            if now - self.placed_at >= HUD_PLACE_S:
                self.placed_at = now
                self._place()
            if now - self.drawn_at < HUD_UI_S:
                if self._after is None:             # draw the last change too, even if nothing else comes
                    self._after = self.root.after(int(HUD_UI_S * 1000) + 5, self._flush)
                return
            self.drawn_at = now
            self.draw()
        except Exception as e:                      # the bar must never stop the scorer
            if now - getattr(self, "_err_at", 0.0) > 10:
                self._err_at = now
                _say(f"\n  [hud] error: {e!r}")

    def _flush(self):
        self._after = None
        self.tick()

    def pills(self):
        hidden = False
        if callable(self.hide_when):
            try:
                hidden = bool(self.hide_when())
            except Exception:
                hidden = False
        if hidden:
            return []
        more = None
        if callable(self.more_fn):                  # 2026-12-20 (6.2): the car pill and the toast queue (3-pill rule)
            try:
                more = self.more_fn(self.drag, self.career)
            except Exception:
                more = None
        return hud_pills(self.drift, self.career, self.drag, more)

    def draw(self):
        pills = self.pills()
        # -- phoneui -- the cards the player moved draw in windows of their own (evo_cards)
        if getattr(self, "cards", None) is not None:
            pills = self.cards.take(self, pills)
        # -- phoneui --
        key = (repr(pills), self.pos, self.S)
        if key == self.drawn_key:
            return
        self.drawn_key = key
        bx, by, bw, bh = hud_band(self.sw, self.sh, self.S, self.pos)
        fitted = [(kind,) + hud_fit(kind, parts, self.S, self.measure, room=bw - 8) for kind, parts in pills]
        self.sizes = [(kind, w) for kind, _, w in fitted]
        boxes = hud_layout(self.sizes, self.S, bw, bh, self.pos)
        self.cv.delete("all")
        for (kind, parts, _), (x, y, w, h) in zip(fitted, boxes):
            self._pill(kind, parts, x, y, w, h)
        self.boxes = [(bx + x, by + y, w, h) for x, y, w, h in boxes]

    def _round(self, x, y, w, h, fill, outline=""):
        r = min(w, h) / 2
        x2, y2 = x + w, y + h
        pts = [x + r, y, x2 - r, y, x2, y, x2, y + r, x2, y2 - r, x2, y2, x2 - r, y2, x + r, y2, x, y2,
               x, y2 - r, x, y + r, x, y]
        return self.cv.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=1 if outline else 0)

    def _pill(self, kind, parts, x, y, w, h):
        cv, S = self.cv, self.S
        self._round(x, y, w, h, HUD_BG, HUD_LINE)
        cx, cy = x + _hud_pad(kind) * S, y + h / 2
        for p in parts:
            k = p[0]
            if k in ("t", "cut"):
                if p[1]:
                    f = self.font(p[2], p[3])
                    cv.create_text(cx, cy, text=p[1], font=f, fill=p[4], anchor="w")
                    cx += f.measure(p[1])
            elif k == "gap":
                cx += p[1] * S
            elif k == "sep":
                lx = round(cx + HUD_SEP_W * S / 2)
                cv.create_line(lx, cy - 8 * S, lx, cy + 8 * S, fill=HUD_SEP, width=1)
                cx += HUD_SEP_W * S
            elif k == "bar":
                bw, bh = p[1] * S, max(3.0, p[2] * S)
                self._round(cx, cy - bh / 2, bw, bh, HUD_TRACK)
                if p[3] > 0:
                    self._round(cx, cy - bh / 2, max(bh, bw * p[3]), bh, p[4])
                cx += bw
            elif k == "lamps":
                d, g = HUD_LAMP * S, HUD_LAMP_GAP * S
                for i, on in enumerate(p[1]):
                    cv.create_oval(cx, cy - d / 2, cx + d, cy + d / 2, fill=HUD_LAMP_ON[i] if on else HUD_LAMP_OFF[i],
                                   outline="")
                    cx += d + (g if i < 4 else 0)


def hud_for(root, c):
    """6.1: the one HUD bar of this Tk root: the drift score, the drag timer and the career strip share it."""
    hb = getattr(root, "_evo_hud", None)
    if hb is None:
        hb = HudBar(root, c, click_through=c.get("overlay_clickthrough", True) is not False)
        root._evo_hud = hb
    return hb


# -- 6.2 shared --
# 2026-12-20 (6.2, INTEGRATION_62 4.3): ONE toast queue for every 6.2 part (C2, crews2, P2, CARS, police2). Each pushes
# push(kind, text, key); the HUD bar shows one toast at a time in its third slot (hud_more). evo_rp_app pushes through
# the module function toast() below (its host is this module).
TOAST62_KINDS = ("money", "challenge", "crew", "progress", "realism", "public")    # the highest priority first
TOAST62_GAP_S, TOAST62_SESSION = 120.0, 8                   # 1 toast every 2 minutes, 8 a session
TOAST62_PUBLIC_GAP_S, TOAST62_PUBLIC_SESSION = 1200.0, 3    # public ones: 1 every 20 minutes, 3 a session
TOAST62_PER_EVENT = 2                                       # at most 2 per event ("ch:<id>:<step>", "crew:<...>:<step>")
TOAST62_BORROWED_DAY = 3                                    # the borrowed-car toast ("car:borrowed:<car>:<day>"): 3 a day
TOAST62_SHOW_S = 8.0                                        # on screen this long
TOAST62_TTL_S = 1800.0                                      # a toast that waited longer than this is dropped
TOAST62_PENDING = 20
TOAST62_EVENT_KINDS = ("challenge", "crew", "public")       # what "Events and challenges" filters (off: all three; mine: public)
TOAST62_COL = {"money": C_GOLD, "challenge": C_NEXT, "crew": C_RANK, "progress": C_PAY, "realism": HUD_FG,
               "public": HUD_SOFT}                          # realism is never a warning: never amber or red (D2)
_TOAST_KEY = re.compile(r"^[A-Za-z0-9_.:\-]{1,120}$")


class ToastQueue:
    """The app's one toast queue (2026-12-20, 6.2, INTEGRATION_62 4.3). push() never raises and never blocks; current()
    (the HUD bar, main thread) gives the toast on screen. Kinds by priority: money > challenge > crew > progress >
    realism > public. At most 1 toast every 2 minutes and 8 a session; public ones 1 every 20 minutes and 3 a session;
    at most 2 per event; each key once; the borrowed-car toast once per car per day and 3 a day. A toast waits while
    the slot is busy (a drag pill, a career toast, the F7 menu: hold) and is dropped after TOAST62_TTL_S.
    settings: the app's settings dict ("events": all | mine | off filters challenge, crew and public toasts)."""

    def __init__(self, clock=time.time, settings=None, say=None):
        self.clock, self.settings, self.say = clock, settings, say
        self.lock = threading.Lock()
        self.pending = []                  # [(priority, seq, kind, text, key, at)]
        self.keys = set()                  # every key pushed (each one once)
        self.per_event = collections.Counter()
        self.borrowed = collections.Counter()   # day -> borrowed-car toasts taken
        self.shown = self.shown_public = 0
        self.last_at = self.last_public_at = None
        self.on = None                     # (kind, text, until): the toast on screen
        self.seq = 0

    def _events(self):
        v = _dct(self.settings).get("events")
        return v if v in ("all", "mine", "off") else "all"

    def _filtered(self, kind):
        ev = self._events()
        return (ev == "off" and kind in TOAST62_EVENT_KINDS) or (ev == "mine" and kind == "public")

    def push(self, kind, text, key=None):
        """One toast. kind: one of TOAST62_KINDS; key: "<part>:<...>" (each key is taken once). -> True when queued."""
        try:
            if kind not in TOAST62_KINDS:
                return False
            text = _trunc(" ".join(str(text or "").split()), 160)
            key = key if isinstance(key, str) and _TOAST_KEY.match(key) else None
            if not text or self._filtered(kind):
                return False
            with self.lock:
                if key is not None:
                    if key in self.keys:
                        return False
                    bits = key.split(":")
                    event = ":".join(bits[:-1]) if bits[0] in ("ch", "crew") and len(bits) >= 3 else None
                    if event is not None and self.per_event[event] >= TOAST62_PER_EVENT:
                        return False
                    day = bits[-1] if key.startswith("car:borrowed:") and len(bits) >= 4 else None
                    if day is not None and self.borrowed[day] >= TOAST62_BORROWED_DAY:
                        return False
                    self.keys.add(key)
                    if event is not None:
                        self.per_event[event] += 1
                    if day is not None:
                        self.borrowed[day] += 1
                self.seq += 1
                self.pending.append((TOAST62_KINDS.index(kind), self.seq, kind, text, key, self.clock()))
                if len(self.pending) > TOAST62_PENDING:          # the lowest priority, then the newest, goes
                    self.pending.remove(max(self.pending))
            return True
        except Exception:
            return False

    def current(self, now=None, hold=False):
        """-> (kind, text) on screen now, or None. A new toast starts only when nothing holds the slot and the limits
        allow it; once on screen it stays TOAST62_SHOW_S."""
        now = self.clock() if now is None else now
        with self.lock:
            if self.on is not None:
                if now < self.on[2]:
                    return self.on[:2]
                self.on = None
            self.pending = [p for p in self.pending if now - p[5] < TOAST62_TTL_S and not self._filtered(p[2])]
            if hold or not self.pending or self.shown >= TOAST62_SESSION:
                return None
            if self.last_at is not None and now - self.last_at < TOAST62_GAP_S:
                return None
            for p in sorted(self.pending):
                kind = p[2]
                if kind == "public" and (self.shown_public >= TOAST62_PUBLIC_SESSION or (
                        self.last_public_at is not None and now - self.last_public_at < TOAST62_PUBLIC_GAP_S)):
                    continue
                self.pending.remove(p)
                self.shown += 1
                self.last_at = now
                if kind == "public":
                    self.shown_public += 1
                    self.last_public_at = now
                self.on = (kind, p[3], now + TOAST62_SHOW_S)
                if callable(self.say):
                    self.say(f"\n  [{kind}] {p[3]}")
                return kind, p[3]
            return None


TOASTS = ToastQueue(say=_say)


def toast(kind, text, key=None):
    """2026-12-20 (6.2): evo_rp_app's way into the one toast queue (C-4: the host's toast(kind, text, key))."""
    return TOASTS.push(kind, text, key)


def hud_more(rp=None, drag=None, career=None, now=None, queue=None):
    """2026-12-20 (6.2): the 6.2 part of the HUD bar for hud_pills(): {"car": RPMode.car_pill(), "toast": (text, kind)
    of the queue}. The queue waits while a drag pill or a career toast has the third slot. Never raises."""
    queue = TOASTS if queue is None else queue
    car = None
    fn = getattr(rp, "car_pill", None)
    if callable(fn):
        try:
            car = _hud_pair(fn())
        except Exception:
            car = None
    busy = bool(_dct(drag).get("pill") or _dct(drag).get("toasts") or _dct(career).get("toasts"))
    try:
        t = queue.current(now, hold=busy)
    except Exception:
        t = None
    return {"car": car, "toast": (t[1], t[0]) if t else None}
# -- 6.2 shared --


# ---------------------------------------------------------------- IN-GAME MENU (5.0, 2026-12-16)
# F7 (config "menu_key") opens the EVO Career menu over the game, drawn with Tk like mockup/ingame-menu.html: a rail
# (Drive / Vehicles / Story / More), a header and picture tiles, EVO amber (Racing red in Settings). While the car
# moves (> 5 km/h) F7 shows only a small read-only card; an open menu closes to that card after 1 s of driving.
# Signed out (no "drag_token") the menu shows the public career card the strip already reads, read only, and says
# how to get a token. Signed in it POSTs /api/evo-app/me with the drag token in the X-EVO-Token header (never in a
# URL, never printed) and can buy, sell, bet, enter club races and sign sponsors through POST /api/evo-app/action,
# always after a confirm box; the website checks and queues them exactly like the /evo/me page. Every request runs
# on the menu's own thread; the game loop only reads snapshots and draws. Tk + ctypes only, no new packages.
MENU_PARK_KMH = 5.0            # above this the car moves: F7 shows the small read-only card, never the full menu
MENU_PARK_CLOSE_S = 1.0        # an open menu closes to that card after this long above MENU_PARK_KMH
MENU_PEEK_PLACE_S = 0.5        # 6.1: the small card checks its spot (roleplay overlay, HUD bar) twice a second
MENU_POLL_OPEN_S = 15          # s  /api/evo-app/me while the menu or the card is on screen
MENU_POLL_IDLE_S = 120         # s  5.1: ... while closed, only signed in + on a ChilledDVS EVO server + menu_offer_alerts
                               #    (a bet offer for you lasts 30 min; without this it was seen only in the open menu)
MENU_POLL_PENDING_S = 5        # s  ... while an action of yours waits on the website
MENU_POLL_MAX_S = 300
MENU_POLL_GAP_S = 4.2          # the website answers one read per 4 s per key
MENU_RETRY_S = (15, 30, 60, 120, 300)
MENU_TIMEOUT = 8               # s  per request
MENU_MAX_BYTES = 262144        # the private answer is ~20-60 KB (history, shop)
MENU_WAIT_LONG_S = 180         # an action still waiting after 3 min: "still waiting" (amber)
MENU_TOAST_S = 4.0
MENU_OFFER_FLASH_S = 20.0      # s  5.1: a new bet offer for you shows on the career strip this long (and once on the console)
MENU_KEEP_SENT = 10            # the last actions of this app, listed in Pay history
MENU_BADGES_MAX = 400          # 2026-12-20 (6.1 r3): badges read from the catalogue (6.0: 40; 6.1 has 110, the site sends
                               # up to 400: _EVO_ACH_MAX); the Badges page shows them 25 a page
# 5.1: the catch every bet / club text must say (evo_career counts only a race whose lobby opened after the accept/entry)
BET_LOBBY_NOTE = "Open a new race lobby after the accept: a lobby that was already open does not count."
MENU_UI_S = 0.25               # s  at most 4 redraws a second for new data
# what Settings changes; config.json is never rewritten. 2026-12-20 (6.1, ZC-06): in APP_HOME (an exe in Program Files or
# a protected folder could not keep it: "Turn roleplay off" did nothing); 6.0's file next to the exe is read until the
# first change is saved here (then that one is used)
MENU_SETTINGS = os.path.join(APP_HOME, "menu_settings.json")
OLD_MENU_SETTINGS = os.path.join(HERE, "menu_settings.json")
MENU_W, MENU_H, MENU_RAIL, MENU_HEAD = 1280, 720, 224, 60  # design pixels: 1280x720 at 1080p, scaled for the screen
MENU_ACCENTS = {"amber": ("#ffb000", "#0b0b0d", "EVO amber"), "red": ("#e8002d", "#ffffff", "Racing red")}
MENU_SIZES = {"auto": 1.0, "small": 0.85, "large": 1.15}
MENU_SET_KEYS = {"menu_accent": tuple(MENU_ACCENTS), "menu_size": tuple(MENU_SIZES), "menu_dim": (True, False),
                 "menu_peek_pos": ("right", "left"),
                 # 6.1 (2026-12-20): F7 > Settings > HUD position (the HUD bar, top or bottom centre) and Drag timer
                 "hud_pos": ("top", "bottom"), "drag_timer": DRAG_TIMER_MODES,
                 "lang": tuple(evo_i18n.LANGS)}                  # 6.3: F7 > Settings > Language
MENU_NEEDS_SIGNIN = ("garage", "club", "chapters", "history", "crew", "you")   # private: the public card does not have these
MENU_TIERS = ("bronze", "silver", "gold")
MENU_PAL = {"accent": "#ffb000", "on_accent": "#0b0b0d", "bg": "#0a0c11", "rail": "#0c0e13", "panel": "#11151c",
            "raised": "#171c25", "line": "#232a35", "line2": "#2e3643", "fg": "#eef0f3", "muted": "#8d96a3",
            "dim": "#5d6672", "money": "#3ddc84", "warn": "#ff8c1a", "danger": "#ff3b55", "gold": "#f5c542",
            "gold2": "#b8902a", "silver": "#c7d0da", "silver2": "#8c96a3", "bronze": "#cf8a4e", "bronze2": "#8e5a2e",
            "sky": "#121822", "h1": "#1a2230", "h2": "#151c27", "road": "#0b0f15", "body": "#2b3340",
            "plate": "#f2c400", "eu": "#1d3c9a", "k": "#06080b", "w": "#ffffff", "track": "#1c222c", "head": "#0d1016"}
MENU_ICON = {"back": "\ue72b", "home": "\ue80f", "drive": "\ue7c1", "car": "\ue804", "book": "\ue8f1", "plus": "\ue710",
             "gear": "\ue713", "help": "\ue897", "close": "\ue711", "check": "\ue73e", "lock": "\ue72e", "warn": "\ue7ba",
             "globe": "\ue774", "key": "\ue8d7", "left": "\ue76b", "right": "\ue76c", "minus": "\ue738",
             # 2026-12-20 (6.2, 4.1): the You section. Segoe MDL2 has no "Trophy" glyph on Windows 10 (checked on this
             # PC): FavoriteStarFill, which no other section uses (not the "person" glyph of Driver)
             "trophy": "\ue735"}
MENU_ICON_TEXT = {"back": "<", "home": "H", "drive": "D", "car": "V", "book": "S", "plus": "+", "gear": "*", "help": "?",
                  "close": "x", "check": "v", "lock": "#", "warn": "!", "globe": "@", "key": "k", "left": "<", "right": ">", "minus": "-",
                  "trophy": "Y"}
MENU_SCREENS = {"home": ("", "Career"), "contracts": ("drive", "Contracts & weekly"), "medals": ("drive", "Medals"),
                "club": ("drive", "Races, bets & sponsors"), "garage": ("vehicles", "Garage"),
                "chapters": ("story", "Chapters"), "badges": ("story", "Badges"), "history": ("story", "Pay history"),
                "settings": ("plus", "Settings"), "manual": ("plus", "How it works"),
                # -- first day --
                "help": ("plus", "Help"), "firstday": ("plus", "Your first day"),
                # -- first day --
                "sec-drive": ("drive", "Drive"),
                "sec-vehicles": ("vehicles", "Vehicles"), "sec-story": ("story", "Story"), "sec-plus": ("plus", "More"),
                "crew": ("drive", "Crew"),
                # 2026-12-20 (6.2, 4.1): You (Realism, Scenes, Profile; drawn by evo_menu2 while progress is on)
                "you": ("you", "You"), "sec-you": ("you", "You")}
MENU_SECTIONS = (
    ("drive", "Drive", "D", "drive", (("contracts", "Contracts & weekly", "contracts"), ("medals", "Medals", "medals"),
                                      ("club", "Races, bets & sponsors", "races"))),
    ("vehicles", "Vehicles", "V", "car", (("garage:cars", "My garage", "garage"), ("garage:dealer", "Dealer", "dealer"),
                                          ("garage:titles", "Titles & plate", "titles"))),
    ("story", "Story", "S", "book", (("chapters", "Chapters", "story"), ("badges", "Badges", "badges"),
                                     ("history", "Pay history", "history"))),
    ("plus", "More", "+", "plus", (("settings", "Settings", "settings"), ("manual", "How it works", "manual"),
                                   ("help", "Help", "key"),          # -- first day -- (evo_appstart)
                                   ("web", "My page (website)", "website"))))
MENU_CONTRACT_TAG = {"finish_route": "Route", "beat_time": "Time", "routes_count": "Tour"}
# crews (2026-12-17): a fourth Drive page, only while the website says features.crews.enabled (else the rail, the
# Drive tiles and every screen are exactly as before). 5.2: everything in game, nothing needs the website: found a
# crew (name + tag boxes in its confirm box), and for the leader the rules, invites and removing members.
MENU_CREW_PAGE = ("crew", "Crew", "crew")
CREW_STATES = ("pending", "joined", "withdrawn", "expired", "closed")
CREW_CAN = ("join", "apply", "invite_only", "full")
CREW_DEFAULTS = {"max_members": 8, "create_fee": 0, "max_requirements": 3, "apply_days": 7, "invite_hours": 48}
# the career's own shapes (evo_career.CREW_NAME_RE / CREW_TAG_RE / CREW_REQ_RE, evo_actions._CREW_*): the app checks
# them before it sends, the career checks them again (and that the name and tag are free)
CREW_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '&.!\-]{1,22}[A-Za-z0-9!.]$")       # 3 to 24 characters
CREW_TAG_RE = re.compile(r"^[A-Z0-9]{0,4}$")
CREW_REQ_RE = re.compile(r"^(?:time:([A-Z]{2,12}):([A-Za-z0-9_\-]{1,40})|stat:([a-z_]{2,20}):(\d{1,7}))$")
CREW_ROUTE_KEY_RE = re.compile(r"^[A-Z]{2,12}:[A-Za-z0-9_\-]{1,40}$")              # shop.crews.routes[].key
CREW_STAT_RE = re.compile(r"^[a-z_]{2,20}$")
CREW_STATS = (("routes", "routes"), ("finishes", "finishes"), ("pbs", "personal bests"), ("records", "records taken"),
              ("race_finishes", "races finished"), ("wins", "wins"), ("drag_wins", "drag wins"), ("contracts", "contracts"),
              ("days", "days"), ("rank", "XP"))           # an older website without shop.crews.stats: the engine's list
CREW_UNIT_ONE = {"routes": "route", "finishes": "finish", "pbs": "personal best", "records": "record taken",
                 "race_finishes": "race finished", "wins": "win", "drag_wins": "drag win", "contracts": "contract", "days": "day"}
CREW_MODE_WORD = {"open": "open", "invite": "invite only", "test": "entry test"}
# back a driver (5.2, the owner 2026-12-17 "Pool"): a stake on ANOTHER driver's next race. Every back one race decides is
# one pool; the backers of its winner share it by stake. Not in d["on"]: off and never used = the menu as before.
BACK_DEFAULTS = {"min": 500, "max": 10000, "window_minutes": 60, "per_day": 10, "open_max": 3}
BACK_RESULTS = ("won", "lost", "refunded")
MENU_ENTRY_H = {"plate": 58, "crew": 96}      # the text boxes a confirm box can have: the plate box, crew name + tag


def menu_sections(mode=None):
    """6.0: the rail sections. While roleplay is on (mode.rp is evo_rp_app's page object): Jobs + GPS at the end of
    Drive, and Driver + Police before More. Roleplay off = exactly MENU_SECTIONS, as in 5.2.
    2026-12-20 (6.2): then evo_menu2's sections and page labels (MenuMode.sections62): You before Story, or inside
    Story as "You & story" when 7 sections do not fit the rail. Nothing from evo_menu2 = the 6.1 sections."""
    rp = getattr(mode, "rp", None)
    extra, drive = tuple(getattr(rp, "SECTIONS", None) or ()), tuple(getattr(rp, "DRIVE_PAGES", None) or ())
    if not extra and not drive:
        base = MENU_SECTIONS
    else:
        out = []
        for s in MENU_SECTIONS:
            if s[0] == "plus":
                out.extend(extra)
            out.append(s[:4] + (tuple(s[4]) + drive,) if s[0] == "drive" else s)
        base = tuple(out)
    fn = getattr(mode, "sections62", None)
    if callable(fn):
        try:
            return fn(base)
        except Exception:
            return base
    return base


# -- 6.2 shared --
MENU_RAIL_TOP, MENU_RAIL_SEC, MENU_RAIL_END = 138, 42, 560     # draw_rail: the first section, one section, the line
_SEC62_ID = re.compile(r"^[a-z][a-z0-9_]{0,19}$")


def menu_rail_fits(secs, d):
    """2026-12-20 (6.2, 4.1): True when the rail holds these sections with the biggest one open (draw_rail's rows:
    42 px a section; an open one adds 32 px a page, 27 with 6 or more, and 8)."""
    worst = 0
    for s in secs:
        n = len(menu_pages(d, s[0], secs))
        worst = max(worst, n * ((30 if n <= 5 else 25) + 2) + 8)
    return MENU_RAIL_TOP + MENU_RAIL_SEC * len(secs) + worst <= MENU_RAIL_END


def _pages62(pages):
    """evo_menu2's pages of one section: [(target, label, art)], only screens the menu knows (MenuNav.go)."""
    out = []
    for pg in (pages if isinstance(pages, (list, tuple)) else ())[:8]:
        if isinstance(pg, (list, tuple)) and len(pg) == 3 and all(isinstance(v, str) for v in pg) \
                and pg[0].partition(":")[0] in MENU_SCREENS and 0 < len(pg[0]) <= 40:
            out.append((pg[0], _txt(pg[1], 30), _txt(pg[2], 20)))
    return tuple(out)


def menu_sections62(base, add=None, labels=None, d=None):
    """Pure (2026-12-20, 6.2): base sections + evo_menu2's sections() (new ids only, before Story) and labels()
    ({screen or target: label}). When the rail cannot hold them all (4.1: 7 sections with roleplay on), You goes
    into Story as "You & story" (its pages first). Nothing to add or rename = base itself."""
    new = []
    have = {s[0] for s in base}
    for s in (add if isinstance(add, (list, tuple)) else ())[:3]:
        if not (isinstance(s, (list, tuple)) and len(s) == 5 and all(isinstance(v, str) for v in s[:4])):
            continue
        sid, pages = s[0], _pages62(s[4])
        if _SEC62_ID.match(sid) and sid not in have and pages:
            new.append((sid, _txt(s[1], 16) or sid.title(), _txt(s[2], 2) or sid[0].upper(), _txt(s[3], 20), pages))
            have.add(sid)
    names = {k: _txt(v, 30) for k, v in (labels.items() if isinstance(labels, dict) else ()) if isinstance(k, str)
             and isinstance(v, str) and v.strip()}
    if not new and not names:
        return base
    out = []
    for s in base:
        if s[0] == "story":
            out.extend(new)
        out.append(s)
    if not any(s[0] == "story" for s in base):
        out.extend(new)
    if new and not menu_rail_fits(out, d or {}):
        you = [s for s in out if s in new]
        out = [s for s in out if s not in new]
        out = [(s[0], "You & story", s[2], s[3], tuple(p for y in you for p in y[4]) + tuple(s[4])) if s[0] == "story" else s
               for s in out]
    if names:
        out = [s[:4] + (tuple((t, names.get(t, lab), a) for t, lab, a in s[4]),) for s in out]
    return tuple(out)


def garage62(d):
    """2026-12-20 (6.2): My cars and the dealer get their 6.2 layout while the car link is live or police2 has
    something to show; else they are 6.1's, byte for byte."""
    pl = _dct(d.get("plates"))
    return bool(_dct(d.get("rent")).get("on") or _dct(d.get("police2")).get("on") or pl.get("fake") or pl.get("impounded"))


def menu_sec_of(sec, secs):
    """The rail section a screen's section shows under: "you" is inside Story while You & story is merged."""
    if sec == "you" and not any(s[0] == "you" for s in secs):
        return "story"
    return sec
# -- 6.2 shared --


def menu_pages(d, sid, sections=None):
    """The rail pages of one section (pure): MENU_SECTIONS, plus Crew at the end of Drive while crews are on."""
    sec = next((s for s in (sections or MENU_SECTIONS) if s[0] == sid), None)
    pages = tuple(sec[4]) if sec else ()
    if sid == "drive" and _dct(_dct(d).get("crew")).get("on") is True:
        pages += (MENU_CREW_PAGE,)
    return pages


def mix(c1, c2, f):
    """c1 at opacity f over c2 (Tk has no alpha: the mockup's transparent fills become pre-blended colours)."""
    x = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    y = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(p * f + q * (1 - f)) for p, q in zip(x, y))


def site_base(c):
    """https://chilleddvs.com, or the site relay_url points at (a test server)."""
    relay = str(c.get("relay_url") or "")
    return relay.split("/webhook/")[0] if "/webhook/" in relay else "https://chilleddvs.com"


def menu_defaults(c):
    """The menu keys of config.json (cfg() calls this; a v4 config without them gets the menu on F7)."""
    base = site_base(c)
    c.setdefault("menu", True)                         # false = no F7 menu, no hotkey, no requests
    c.setdefault("menu_key", "F7")
    c.setdefault("menu_accent", "amber")               # amber | red
    c.setdefault("menu_size", "auto")                  # auto | small | large
    c.setdefault("menu_dim", True)                     # dim the game behind the menu
    c.setdefault("menu_peek_pos", "right")             # where the small card shows while driving
    c.setdefault("menu_offer_alerts", True)            # 5.1: signed in + on a server: check for bet offers every 2 min
    c.setdefault("hud_pos", "top")                     # 6.1: the HUD bar: top | bottom centre of the screen
    c.setdefault("drag_timer", "auto")                 # 6.1: auto = the solo drag timer arms on revs at a standstill | off
    c.setdefault("lang", "auto")                       # 6.3: auto (Windows in Spanish -> es) | en | es
    c.setdefault("menu_url", base + "/api/evo-app/me")
    c.setdefault("menu_action_url", base + "/api/evo-app/action")
    c.setdefault("menu_web_url", base + "/evo/me")
    return c


def token_url_ok(url):
    """The drag token only travels over https (or to this PC, for a test server), and never to a URL with a query."""
    try:
        u = urllib.parse.urlsplit(str(url or ""))
        host = u.hostname
    except ValueError:
        return False
    if u.query or u.fragment or u.username or u.password or not host:
        return False
    return u.scheme == "https" or (u.scheme == "http" and host in ("127.0.0.1", "localhost"))


def read_menu_settings(path=None):
    """menu_settings.json as a dict ({} when missing or junk). Without a path: APP_HOME's, else 6.0's next to the exe."""
    p = path or MENU_SETTINGS
    if path is None and not os.path.exists(p):
        p = OLD_MENU_SETTINGS
    d = load_json_safe(p, {})
    return d if isinstance(d, dict) else {}


def write_menu_settings(d, path=None):
    """-> True when saved (APP_HOME is made when missing)."""
    p = path or MENU_SETTINGS
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        save_json(p, d)
        return True
    except OSError:
        return False


def load_menu_settings(c, path=None):
    """What the menu's Settings saved (menu_settings.json, see MENU_SETTINGS) goes over config.json's menu keys."""
    saved = read_menu_settings(path)
    if isinstance(saved, dict):
        for k, ok in MENU_SET_KEYS.items():
            if k in saved and any(saved[k] is v or (saved[k] == v and type(saved[k]) is type(v)) for v in ok):
                c[k] = saved[k]
    return c


def save_menu_setting(key, value, path=None):
    """One Settings change into menu_settings.json (never config.json: that one holds the relay secret)."""
    if key not in MENU_SET_KEYS or not any(value is v or (value == v and type(value) is type(v)) for v in MENU_SET_KEYS[key]):
        return False
    cur = read_menu_settings(path)
    cur[key] = value
    return write_menu_settings(cur, path)


# -- 6.2 shared --
# 2026-12-20 (6.2, INTEGRATION_62 4.3): the five settings of F7 > Settings (Share my drive and the others), saved in
# menu_settings.json beside the 6.1 keys; evo_rp_app reads them from the settings dict (c) as in 6.1. They are not in
# MENU_SET_KEYS: load_menu_settings would put a saved "realism_rules" back on while Share my drive is off.
SET62_KEYS = {"share_drive": (True, False), "realism_rules": (True, False), "events": ("all", "mine", "off"),
              "crew_rings": (True, False), "event_positions": (True, False)}
SET62_LABELS = {"share_drive": "Share my drive", "realism_rules": "Realism rules", "events": "Events and challenges",
                "crew_rings": "Crewmate rings", "event_positions": "Send my position at events I joined"}
SET62_RULES_OFF = ("Realism rules off: no cameras or fuel, no jobs or police duty, and no realism bonus. Scenes, events "
                   "and the car link still count.")


def _set62_ok(key, value):
    return key in SET62_KEYS and any(value is v or (value == v and type(value) is type(v)) for v in SET62_KEYS[key])


ME_CAR_FRESH_S = 300.0      # F7 shows the car of the position answers only while they are this fresh
NEXT62_EVERY_S = 2.0        # evo_menu2.next_items() at most this often (the HUD asks 4 times a second)


def set62(c):
    """The 4.3 settings in effect, from the settings dict: {share_drive, realism_rules, events, crew_rings,
    event_positions}. Keys cfg() has not set yet (tests, demos) follow 6.1: roleplay_off = Share and Rules off."""
    c = _dct(c)
    old_off = c.get("roleplay_off") is True
    share = c["share_drive"] if isinstance(c.get("share_drive"), bool) else not old_off
    rules = c["realism_rules"] if isinstance(c.get("realism_rules"), bool) else not old_off
    return {"share_drive": share, "realism_rules": share and rules,
            "events": c.get("events") if c.get("events") in SET62_KEYS["events"] else "all",
            "crew_rings": c.get("crew_rings") is not False,
            "event_positions": c["event_positions"] if isinstance(c.get("event_positions"), bool) else not old_off}


def settings62(c, saved=None):
    """The 4.3 settings into c (cfg(); saved: menu_settings.json as a dict, None = read it) -> c. Defaults: all on,
    events "all". 6.0/6.1's roleplay_off (saved, or in config.json) is Share my drive off and Realism rules off; Event
    positions stay off too until the player picks them (he had switched roleplay off). c["realism_rules"] keeps the
    saved switch (in effect only with Share my drive, set62); c["roleplay_off"] follows Share my drive, as evo_rp_app
    reads both. c["roleplay"] (the module loads at start) = Share my drive or Event positions."""
    saved = read_menu_settings() if saved is None else (saved if isinstance(saved, dict) else {})
    old_off = c.get("roleplay_off") is True or saved.get("roleplay_off") is True
    legacy = old_off and "share_drive" not in saved                    # 6.1's switch, nothing picked in 6.2 yet

    def pick(k, dflt):
        return saved[k] if k in saved and _set62_ok(k, saved[k]) else dflt

    share = pick("share_drive", not old_off)
    c["share_drive"], c["roleplay_off"] = share, not share
    c["realism_rules"] = pick("realism_rules", not legacy)
    c["events"] = pick("events", "all")
    c["crew_rings"] = pick("crew_rings", True)
    c["event_positions"] = pick("event_positions", not legacy)
    c["roleplay"] = bool(share or c["event_positions"])
    return c


def save_setting62(key, value, path=None):
    """One 4.3 setting into menu_settings.json; Share my drive also writes 6.0/6.1's roleplay_off (an older app then
    keeps the player's choice). -> the saved dict, or None when it could not be saved."""
    if not _set62_ok(key, value):
        return None
    cur = read_menu_settings(path)
    cur[key] = value
    if key == "share_drive":
        cur["roleplay_off"] = not value
    return cur if write_menu_settings(cur, path) else None
# -- 6.2 shared --


def menu_scale(sw, sh, size="auto"):
    """1280x720 design pixels at 1080p, x 1.33 at 1440p, x 2 at 4K; below 1080p 90 % of the screen (0.9 at 720p:
    text stays readable), never bigger than the screen."""
    fit = min(sw / MENU_W, sh / MENU_H)
    s = min(2.0, max(min(sw / 1920, sh / 1080), min(0.9 * fit, 1.0))) * MENU_SIZES.get(size, 1.0)
    return max(0.4, min(s, fit))


# -- pure helpers: everything below reads network data, so junk becomes an empty value, never an exception
def _dct(v):
    return v if isinstance(v, dict) else {}


def _txt(v, n=60):
    return _trunc("" if v is None or isinstance(v, (dict, list, bool)) else v, n)


def _frac(a, b):
    a, b = _cint(a), _cint(b)
    return max(0.0, min(1.0, a / b)) if b > 0 else 0.0


def fmt_num(n):
    return f"{_cint(n):,}"


def fmt_lap(ms):
    ms = _cint(ms)
    return f"{ms // 60000}:{ms % 60000 / 1000:06.3f}" if ms > 0 else "--:--.---"


def fmt_gap(ms):
    return f"{abs(_cint(ms)) / 1000:.3f} s"


def fmt_ago(s):
    if s is None or isinstance(s, bool) or not isinstance(s, (int, float)):
        return ""
    s = max(0, int(s))
    return f"{s} s" if s < 60 else f"{s // 60} m" if s < 3600 else f"{s // 3600} h"


def fmt_left_long(s):
    """Seconds as "3 d 05 h" from a day up, else like the strip ("6 h 54 m")."""
    s = max(0, _cint(s))
    return f"{s // 86400} d {s % 86400 // 3600:02d} h" if s >= 86400 else fmt_left(s)


def _hhmm(ts):
    ts = _txt(ts, 40)
    return ts[11:16] if len(ts) >= 16 else ts


def _feature(me, feats, card, name, card_key):
    """(on, block) of one part 4 feature: from the private answer when signed in, else the public card (a card key
    that is there with null = the feature is on, nothing to show yet)."""
    if me is not None:
        f = _dct(feats.get(name))
        return f.get("enabled") is True, f
    return card_key in card, _dct(card.get(card_key))


def _crew_id(v):
    """A crew id (10 hex digits, like a bet id) or "": a button only ever sends an id of that shape."""
    v = _txt(v, 10)
    return v if len(v) == 10 and all(ch in "0123456789abcdef" for ch in v) else ""


def _crew_reqs(v):
    """A crew's requirements. ok is None where the data has no progress for this driver (my own crew)."""
    out = []
    for r in _rows(v)[:5]:
        typ = r.get("type")
        if typ not in ("time", "stat"):
            continue
        bench_ms, have_ms = (min(10 ** 9, max(0, _cint(r.get(k)))) for k in ("bench_ms", "have_ms"))
        code = _txt(r.get("code"), 80)                 # 5.2: the leader's rules editor starts from the crew's own codes
        row = {"type": typ, "code": code if CREW_REQ_RE.match(code) else "",
               "text": _txt(r.get("text"), 80) or ("a time to beat" if typ == "time" else "a career total"),
               "route": _txt(r.get("route"), 60), "ok": (r.get("ok") is True) if "ok" in r else None,
               "bench": _txt(r.get("bench"), 12) or (fmt_lap(bench_ms) if bench_ms else ""), "bench_ms": bench_ms}
        if typ == "time":
            row.update(have=_txt(r.get("have"), 12) or (fmt_lap(have_ms) if have_ms else ""), have_ms=have_ms, need=0)
        else:
            row.update(have=max(0, _cint(r.get("have"))), have_ms=0, need=max(0, _cint(r.get("need"))))
        out.append(row)
    return out


def _crew_head(x):
    """What every crew row has: id, name, [TAG], leader, who can join, size."""
    return {"id": _crew_id(x.get("id")), "name": _txt(x.get("name"), 24) or "?", "tag": _txt(x.get("tag"), 4),
            "leader": _txt(x.get("leader"), 40), "mode": x.get("mode") if x.get("mode") in ("open", "invite", "test") else "open",
            "gate": "any" if x.get("gate") == "any" else "all", "size": max(0, _cint(x.get("size"))),
            "max": max(0, _cint(x.get("max"))), "reqs": _crew_reqs(x.get("reqs"))}


def crew_data(block, shop_rules):
    """features.crews (or private.crew) and private.shop.crews -> the Crew screen's data (pure; junk -> empty)."""
    b = _dct(block)
    r = _dct(shop_rules)
    rules = {k: (min(10 ** 6, max(0, _cint(r.get(k)))) if k == "create_fee" else
                 (min(10 ** 6, _cint(r.get(k))) if _cint(r.get(k)) > 0 else v)) for k, v in CREW_DEFAULTS.items()}
    out = {"on": True, "mine": None, "application": None, "invites": [], "finder": [], "rules": rules,
           "routes": crew_routes(r.get("routes")), "stats": crew_stats(r.get("stats"))}
    m = b.get("mine")
    if isinstance(m, dict):
        mine = _crew_head(m)
        mine.update(lead=m.get("lead") is True, founded=_txt(m.get("founded"), 19),
                    members=[{"driver": _txt(x.get("driver"), 40), "since": _txt(x.get("since"), 19),
                              "leader": x.get("leader") is True, "xp": max(0, _cint(x.get("xp")))}
                             for x in _rows(m.get("members")) if _txt(x.get("driver"), 40)][:50],
                    invited=[{"driver": _txt(x.get("driver"), 40), "until": _txt(x.get("until"), 19)}
                             for x in _rows(m.get("invited")) if _txt(x.get("driver"), 40)][:20],
                    applying=[{"driver": _txt(x.get("driver"), 40), "since": _txt(x.get("since"), 19),
                               "until": _txt(x.get("until"), 19)} for x in _rows(m.get("applying")) if _txt(x.get("driver"), 40)][:20])
        mine["size"] = len(mine["members"]) or mine["size"]
        mine["max"] = mine["max"] or rules["max_members"]
        out["mine"] = mine
    a = b.get("application")
    if isinstance(a, dict):
        out["application"] = {"crew": _crew_id(a.get("crew")), "name": _txt(a.get("name"), 24) or "?",
                              "state": a.get("state") if a.get("state") in CREW_STATES else "closed",
                              "since": _txt(a.get("since"), 19), "until": _txt(a.get("until"), 19), "ended": _txt(a.get("ended"), 19),
                              "gate": "any" if a.get("gate") == "any" else "all", "full": a.get("full") is True,
                              "reqs": _crew_reqs(a.get("reqs"))}
    out["invites"] = [{"crew": _crew_id(x.get("crew")), "name": _txt(x.get("name"), 24) or "?", "tag": _txt(x.get("tag"), 4),
                       "from": _txt(x.get("from"), 40), "until": _txt(x.get("until"), 19)} for x in _rows(b.get("invites"))[:20]]
    for x in _rows(b.get("finder"))[:60]:
        row = _crew_head(x)
        row.update(invited=x.get("invited") is True, can=x.get("can") if x.get("can") in CREW_CAN else "invite_only")
        row["max"] = row["max"] or rules["max_members"]
        out["finder"].append(row)
    return out


def crew_routes(v):
    """shop.crews.routes: the routes a leader's time test can use (somebody has a time there) -> [{key, name, kind}]."""
    out = []
    for x in _rows(v)[:100]:
        key = _txt(x.get("key"), 60)
        if CREW_ROUTE_KEY_RE.match(key) and all(r["key"] != key for r in out):
            out.append({"key": key, "name": _txt(x.get("name"), 50).strip() or key, "kind": _txt(x.get("kind"), 12)})
    return out


def crew_stats(v):
    """shop.crews.stats: the career totals a requirement can ask for -> [{id, unit}] (the engine's list when missing)."""
    out = []
    for x in _rows(v)[:20]:
        sid = _txt(x.get("id"), 20)
        if CREW_STAT_RE.match(sid) and all(s["id"] != sid for s in out):
            out.append({"id": sid, "unit": _txt(x.get("unit"), 30).strip() or sid})
    return out or [{"id": i, "unit": u} for i, u in CREW_STATS]


def back_data(feat, own, shop_backs, today=""):
    """features.backs, private.backs and private.shop.backs -> the Back a driver tab's data (pure; junk -> empty).
    on: the website says backing is switched on; show: on, or backs of mine to show (a switch-off keeps them)."""
    f = _dct(feat)
    blk = own if isinstance(own, dict) else (f if "mine" in f else {})
    sb = _dct(shop_backs)
    r = _dct(sb.get("rules"))
    rules = {k: (min(10 ** 7, _cint(r.get(k))) if _cint(r.get(k)) > 0 else v) for k, v in BACK_DEFAULTS.items()}
    rules["max"] = max(rules["min"], rules["max"])
    num = lambda v: min(10 ** 9, max(0, _cint(v)))                                # noqa: E731
    mine = []
    for x in _rows(blk.get("mine"))[:12]:
        on = _txt(x.get("on"), 40)
        if not on.strip():
            continue
        st = "open" if x.get("state") == "open" else "done"
        m = x.get("missed")
        mine.append({"id": _txt(x.get("id"), 10), "on": on, "stake": num(x.get("stake")), "state": st,
                     "result": x.get("result") if st == "done" and x.get("result") in BACK_RESULTS else "",
                     "why": _txt(x.get("why"), 60), "placed": _txt(x.get("placed"), 19), "ended": _txt(x.get("ended"), 19),
                     "race": _txt(x.get("race"), 60), "payout": num(x.get("payout")), "pool": num(x.get("pool")),
                     "winner": _txt(x.get("winner"), 40), "expires": _txt(x.get("expires"), 19) if st == "open" else "",
                     # the last race of that driver that started BEFORE the back, so it did not count
                     "missed": {"at": _txt(m.get("at"), 19), "start": _txt(m.get("start"), 19), "route": _txt(m.get("route"), 60)}
                     if st == "open" and isinstance(m, dict) and _txt(m.get("at"), 19) else None})
    n_open = max(min(100, num(blk.get("open"))), sum(1 for b in mine if b["state"] == "open"))
    n_today = max(min(1000, num(blk.get("today"))), sum(1 for b in mine if today and b["placed"][:10] == today))
    money = [{"driver": _txt(x.get("driver"), 40), "total": num(x.get("total")), "backers": num(x.get("backers")),
              "until": _txt(x.get("until"), 19)} for x in _rows(sb.get("open"))[:50] if _txt(x.get("driver"), 40).strip()][:20]
    results = [{"at": _txt(x.get("at"), 19), "route": _txt(x.get("route"), 60), "winner": _txt(x.get("winner"), 40),
                "pool": num(x.get("pool")), "backers": num(x.get("backers")), "winners": num(x.get("winners")),
                "paid": x.get("paid") is True, "why": _txt(x.get("why"), 60)} for x in _rows(sb.get("results"))[:10]]
    on = f.get("enabled") is True
    return {"on": on, "show": on or bool(mine), "rules": rules, "mine": mine, "open": n_open, "today": n_today,
            "money": money, "results": results}


def back_block(d, to, stake=None):
    """Why the Back button is off, in plain words ("" = it is on). The career checks every rule again."""
    b = _dct(d.get("backs"))
    cash = lambda n: fmt_money(d.get("currency"), n)                              # noqa: E731
    if not d.get("private"):
        return "sign in first"
    if not b.get("on"):
        return "backing drivers is not switched on yet"
    r = b["rules"]
    if d["money"] < r["min"]:
        return f"you need at least {cash(r['min'])} to back a driver"
    if b["open"] >= r["open_max"]:
        return f"you have {r['open_max']} back{'' if r['open_max'] == 1 else 's'} open: wait until a race decides one"
    if b["today"] >= r["per_day"]:
        return f"you can back {r['per_day']} time{'' if r['per_day'] == 1 else 's'} a day: try again tomorrow"
    who = str(to or "").strip()
    if not who:
        return "no other drivers to back yet" if not d.get("drivers") else "pick a driver"
    if who.casefold() == str(d.get("driver") or "").strip().casefold():
        return "you cannot back yourself: offer a bet to the driver you race instead"
    if any(x["state"] == "open" and x["on"].strip().casefold() == who.casefold() for x in b["mine"]):
        return f"you already backed {who}: their next race decides it"
    if stake is not None and _cint(stake) > d["money"]:
        return "not enough money for that stake"
    return ""


def back_row(b, cur):
    """One of my backs in plain words -> (headline, line, pill, pill kind, warn)."""
    cash = lambda n: fmt_money(cur, n)                                            # noqa: E731
    head = f"On {b['on']} · {cash(b['stake'])}"
    if b["state"] == "open":
        until = f" · until {_hhmm(b['expires'])}" if b["expires"] else ""
        if b["missed"]:
            return (head, f"Their race at {_hhmm(b['missed']['at'])} did not count: its lobby opened before your back" + until,
                    "open", "accent", True)
        return head, f"Open: the next race {b['on']} starts decides it" + until, "open", "accent", False
    race = f" in {b['race']}" if b["race"] else ""
    when = f" · {b['ended'][5:16]}" if len(b["ended"]) >= 16 else ""
    if b["result"] == "won":
        return head, f"Won {cash(b['payout'])} from a {cash(b['pool'])} pool{race}{when}", "won", "ok", False
    if b["result"] == "lost":
        return head, f"Lost: {b['winner'] or 'another driver'} won{race}{when}", "lost", "bad", False
    return head, f"Stake back: {b['why'] or 'the race did not decide it'}" + (f" ({b['race']})" if b["race"] else "") + when, \
        "back", "grey", False


def back_pool_line(x, cur):
    """One decided pool (the last 10 on the server) in plain words -> (left, right)."""
    cash = lambda n: fmt_money(cur, n)                                            # noqa: E731
    left = (x["at"][5:16] + "  " if len(x["at"]) >= 16 else "") + (x["route"] or "a race")
    n = x["backers"]
    if x["paid"]:
        return left, f"{x['winner'] or '?'} won · {cash(x['pool'])} to {x['winners']} of {n} backer{'' if n == 1 else 's'}"
    return left, f"{cash(x['pool'])} back to {n} backer{'' if n == 1 else 's'}: {x['why'] or 'no winner'}"


def menu_data(card, me, now=None, token=False, menu2=None):
    """Pure: the public career card (CareerNet) and the private answer of /api/evo-app/me (MenuNet, or None) -> the
    one dict every screen reads. token: a drag token is configured (signed in, maybe not answered yet).
    2026-12-20 (6.2): + d["features"] and the car link, police2 and drift keys (data62); menu2: evo_menu2 (its
    normalize() bounds me.challenges, me.progress and the crew v2 keys), None = 6.1's pages."""
    now = time.time() if now is None else now
    card = card if isinstance(card, dict) and card.get("found") is True else {}
    me = me if isinstance(me, dict) and me.get("known") is True and isinstance(me.get("private"), dict) else None
    pv = me["private"] if me is not None else {}
    feats = _dct(me.get("features")) if me is not None else {}
    shop = _dct(pv.get("shop"))
    src = pv if me is not None else card
    d = {"private": me is not None, "token": bool(token), "known": me is not None or bool(card),
         "driver": _txt(src.get("driver") or card.get("driver"), 40), "rank": _txt(src.get("rank"), 30),
         "rank_xp": _cint(src.get("rank_xp")), "xp": _cint(src.get("xp")), "next_rank": _txt(src.get("next_rank"), 30),
         "next_xp": _cint(src.get("next_xp")), "money": _cint(src.get("money")),
         "currency": _txt(shop.get("currency") or card.get("currency") or "EUR", 4), "pos": _cint(src.get("pos")),
         "of": _cint(card.get("of")), "title": _txt(src.get("title"), 40), "plate": _txt(pv.get("plate"), 8),
         "routes": _cint(src.get("routes")), "routes_total": _cint(shop.get("routes_total") or card.get("routes_total")),
         "races": _cint(src.get("races")), "wins": _cint(src.get("wins")), "drag_wins": _cint(src.get("drag_wins")),
         "age": (me if me is not None else card).get("data_age_s"), "updated": _txt((me or card).get("updated"), 19),
         "actions": me is not None and me.get("actions") is True, "on": {}}
    if me is not None and not d["rank_xp"] and card:
        d["rank_xp"] = _cint(card.get("rank_xp"))
    # contracts (today)
    k = _dct(pv.get("contracts")) if me is not None else _dct(card.get("contracts"))
    items = []
    for x in _rows(k.get("items"))[:5]:
        goal = max(1, _cint(x.get("goal")) or 1)
        done = x.get("done") is True
        prog = x.get("progress")
        items.append({"slot": _cint(x.get("slot")), "tag": _txt(x.get("tag") or MENU_CONTRACT_TAG.get(x.get("type"), "Contract"), 14),
                      "title": _txt(x.get("title"), 70), "money": _cint(x.get("money")), "xp": _cint(x.get("xp")),
                      "done": done, "goal": goal, "at": _hhmm(x.get("at")), "by": _cint(x.get("done_by")),
                      "progress": goal if done else (None if prog is None else max(0, min(goal, _cint(prog))))})
    ends = k.get("ends_epoch")
    left = (_cint(ends) - now) if me is not None and ends else k.get("ends_in_s")
    d["contracts"] = {"date": _txt(k.get("date"), 10), "items": items, "left": _cint(left) if left is not None else None,
                      "earned": _cint(k.get("earned_today")) if "earned_today" in k else sum(i["money"] for i in items if i["done"])}
    # part 4 features
    on, wk = _feature(me, feats, card, "weekly", "weekly")
    d["on"]["weekly"] = on
    wends = wk.get("ends_epoch")
    wleft = (_cint(wends) - now) if me is not None and wends else wk.get("ends_in_s")
    witems = []
    for x in _rows(wk.get("items"))[:4]:
        goal = max(1, _cint(x.get("goal")) or 1)
        done = x.get("done") is True
        witems.append({"title": _txt(x.get("title"), 70), "money": _cint(x.get("money")), "xp": _cint(x.get("xp")),
                       "done": done, "goal": goal,
                       "progress": goal if done else (None if x.get("progress") is None else max(0, min(goal, _cint(x.get("progress")))))})
    d["weekly"] = {"label": _txt(wk.get("label"), 20), "left": _cint(wleft) if wleft is not None else None, "items": witems}
    on, sp = _feature(me, feats, card, "sponsors", "sponsor")
    d["on"]["sponsors"] = on
    if me is not None:
        deal = _dct(sp.get("deal"))
        d["sponsor"] = {"name": _txt(deal.get("name"), 40), "id": _txt(deal.get("id"), 60),
                        "terms": [{"text": _txt(t.get("text"), 70), "have": _cint(t.get("have")), "need": _cint(t.get("need")),
                                   "ok": t.get("ok") is True} for t in _rows(deal.get("terms"))[:4]],
                        "bonus": _cint(deal.get("next_bonus")), "weeks": _cint(deal.get("weeks_paid")),
                        "open": sp.get("open") is True, "signs_left": _cint(sp.get("signs_left")),
                        "offers": {_txt(o.get("id"), 60): (o.get("ok") is True, _txt(o.get("why"), 80)) for o in _rows(sp.get("offers"))}}
    else:
        d["sponsor"] = {"name": _txt(sp.get("name"), 40), "id": "", "bonus": 0, "weeks": _cint(sp.get("weeks")),
                        "terms": [{"text": _txt(t.get("text"), 70), "have": _cint(t.get("have")), "need": _cint(t.get("need")),
                                   "ok": t.get("ok") is True} for t in _rows(sp.get("terms"))[:4]],
                        "open": False, "signs_left": 0, "offers": {}}
    d["sponsors"] = [{"id": _txt(s.get("id"), 60), "name": _txt(s.get("name"), 40), "tagline": _txt(s.get("tagline"), 120),
                      "terms": [_txt(t, 70) for t in (s.get("terms") or [])[:3]] if isinstance(s.get("terms"), list) else [],
                      "per": [_txt(t, 70) for t in (s.get("per") or [])[:2]] if isinstance(s.get("per"), list) else [],
                      "requires": [_txt(t, 70) for t in (s.get("requires") or [])[:2]] if isinstance(s.get("requires"), list) else [],
                      "money": _cint(s.get("weekly_money")), "xp": _cint(s.get("weekly_xp"))} for s in _rows(shop.get("sponsors"))[:12]]
    on, md = _feature(me, feats, card, "medals", "medals")
    d["on"]["medals"] = on
    counts = _dct(md.get("counts")) if me is not None else md
    pay = _dct(md.get("pay"))
    d["medals"] = {"counts": {t: _cint(counts.get(t)) for t in MENU_TIERS},
                   "pay": {t: _cint(_dct(pay.get(t)).get("money")) for t in MENU_TIERS}, "routes": []}
    for r in _rows(md.get("routes"))[:200] if me is not None else []:
        d["medals"]["routes"].append({
            "route": _txt(r.get("route"), 50), "kind": _txt(r.get("kind"), 14), "best": _cint(r.get("my_best_ms")),
            "t": {t: _cint(r.get(t + "_ms")) for t in MENU_TIERS},
            "tier": r.get("tier") if r.get("tier") in MENU_TIERS else "", "next": r.get("next") if r.get("next") in MENU_TIERS else "",
            "gap": _cint(r.get("gap_ms")) if r.get("gap_ms") is not None else None,
            "needs": _cint(r.get("needs")) if r.get("needs") is not None else None})     # 6.2.1: drivers before times
    on, ch = _feature(me, feats, card, "chapters", "chapter")
    d["on"]["chapters"] = on
    if me is not None:
        d["chapters"] = {"total": _cint(ch.get("total")), "done": _cint(ch.get("done")), "current": _cint(ch.get("current")),
                         "items": [{"n": _cint(x.get("n")), "name": _txt(x.get("name"), 40), "text": _txt(x.get("text"), 300),
                                    "money": _cint(x.get("money")), "xp": _cint(x.get("xp")), "title": _txt(x.get("title"), 40),
                                    "state": x.get("state") if x.get("state") in ("done", "current", "locked") else "locked",
                                    "goals": [{"text": _txt(g.get("text"), 80), "target": max(1, _cint(g.get("target"))),
                                               "progress": _cint(g.get("progress")), "done": g.get("done") is True,
                                               "waits": _txt(g.get("waits"), 80)} for g in _rows(x.get("goals"))[:6]]}
                                   for x in _rows(ch.get("items"))[:8]]}
    else:
        d["chapters"] = {"total": _cint(ch.get("of")), "done": _cint(ch.get("done")), "current": _cint(ch.get("done")) + 1,
                         "name": _txt(ch.get("name"), 40), "goals_done": _cint(ch.get("goals_done")),
                         "goals_of": _cint(ch.get("goals_of")), "items": []}
    on, cl = _feature(me, feats, card, "club", "club")
    sclub = _dct(shop.get("club"))
    d["on"]["club"] = on and (me is None or sclub.get("enabled") is True or bool(cl.get("open")))
    opn = _dct(cl.get("open")) if me is not None else {}
    today = _dct(cl.get("today"))
    d["club"] = {"open": {"id": _txt(opn.get("id"), 10), "level": _txt(opn.get("level"), 60), "name": _txt(opn.get("name"), 30),
                          "fee": _cint(opn.get("fee"))} if opn.get("id") else None,
                 "entry": _dct(cl.get("entry")) if me is None else {}, "races": _cint(cl.get("races")), "wins": _cint(cl.get("wins")),
                 "today": _cint(today.get("entries")), "today_max": _cint(today.get("entries_max")),
                 "window": _cint(sclub.get("window_minutes")) or 120, "enabled": sclub.get("enabled") is True,
                 "levels": [{"id": _txt(lv.get("id"), 60), "name": _txt(lv.get("name"), 30), "fee": _cint(lv.get("fee")),
                             "entered": [_txt(e.get("driver"), 40) for e in _rows(lv.get("entered"))][:40]}
                            for lv in _rows(sclub.get("levels"))[:6]]}
    # garage, dealer, titles, bets (signed in only)
    classes = [{"id": _txt(c.get("id"), 30), "name": _txt(c.get("name"), 20), "price": _cint(c.get("price")),
                "rent": _whole(c.get("rent"), 0, 10 ** 8) or 0}                 # 2026-12-20 (6.2): the day pass
               for c in _rows(shop.get("classes"))[:8]]
    d["classes"] = classes
    d["cars"] = [{"id": _txt(c.get("id"), 60), "name": _txt(c.get("name"), 50), "class": _txt(c.get("class"), 30),
                  "price": _cint(c.get("price")), "rent": _whole(c.get("rent"), 0, 10 ** 8) or 0}     # 6.2: + rent
                 for c in _rows(shop.get("cars"))[:200]]
    d["garage"] = [{"id": _txt(g.get("id"), 60), "name": _txt(g.get("name") or g.get("id"), 50), "class": _txt(g.get("class"), 30),
                    "paid": _cint(g.get("paid")), "starter": g.get("starter") is True,
                    # 2026-12-20 (6.2, CARS 2.4.4): the list price and the paid finishes in it since the car link
                    "price": _cint(g.get("price")), "finishes": _whole(g.get("finishes"), 0, 10 ** 7)}
                   for g in _rows(pv.get("garage"))[:60]]
    d["starter_class"] = _txt(shop.get("starter_class"), 30)
    d["starter_claimed"] = pv.get("starter_claimed") is True or any(g["starter"] for g in d["garage"])
    sb = shop.get("sell_back")
    d["sell_back"] = float(sb) if isinstance(sb, (int, float)) and not isinstance(sb, bool) and 0 <= sb <= 1 else 0.6
    d["plate_price"] = _cint(shop.get("plate_price"))
    owned = [_txt(t, 60) for t in pv.get("titles") or [] if isinstance(t, str)] if isinstance(pv.get("titles"), list) else []
    d["title_id"] = _txt(pv.get("title_id"), 60)
    d["titles"] = ([{"id": _txt(t.get("id"), 60), "name": _txt(t.get("name"), 40), "price": _cint(t.get("price")),
                     "story": False} for t in _rows(shop.get("titles"))[:20]]
                   + [{"id": _txt(t.get("id"), 60), "name": _txt(t.get("name"), 40), "price": 0, "story": True,
                       "chapter": _cint(t.get("chapter"))} for t in _rows(shop.get("story_titles"))[:10]])
    for t in d["titles"]:
        t["owned"] = t["id"] in owned
    bet = _dct(shop.get("bet"))
    d["bet"] = {"min": _cint(bet.get("min")) or 500, "max": _cint(bet.get("max")) or 10000,
                "offer_minutes": _cint(bet.get("offer_minutes")) or 30, "window": _cint(bet.get("race_window_minutes")) or 120,
                "per_day": _cint(bet.get("offers_per_day")) or 10}
    # 5.1: the career engine calls an accepted bet "active" (evo_career compute); "accepted" (the 5.0 demo) reads the same
    d["bets"] = [{"id": _txt(b.get("id"), 10), "role": "to" if b.get("role") == "to" else "from",
                  "other": _txt(b.get("other"), 40), "stake": _cint(b.get("stake")),
                  "state": "active" if b.get("state") in ("active", "accepted") else _txt(b.get("state"), 12),
                  "expires": _hhmm(b.get("expires")),
                  # 5.1 (EVO-02): the career names the last race that did not count (its lobby opened before the accept)
                  "missed": _hhmm((b.get("missed") or {}).get("at")) if isinstance(b.get("missed"), dict) else ""}
                 for b in _rows(pv.get("bets"))[:20]]
    d["offers"] = bet_lists(d)[0]
    me_name = d["driver"].strip().lower()
    d["drivers"] = [n for n in ((_txt(x, 40) for x in me.get("drivers") or []) if me is not None and isinstance(me.get("drivers"), list) else [])
                    if n and n.strip().lower() != me_name][:300]
    # history and badges
    if me is not None:
        d["history"] = [{"at": _txt(h.get("at"), 40)[5:16], "what": _txt(h.get("what"), 80), "route": _txt(h.get("route"), 40),
                         "money": _cint(h.get("money")), "xp": _cint(h.get("xp"))} for h in _rows(pv.get("history"))[:10]]
    else:
        d["history"] = [{"at": _txt(h.get("at"), 40)[5:16], "what": _txt(h.get("what"), 80), "route": _txt(h.get("route"), 40),
                         "money": _cint(h.get("money")), "xp": _cint(h.get("xp"))} for h in _rows(card.get("last_pay"))[:10]]
    got = {_txt(a.get("id"), 60): a for a in _rows(pv.get("achievements"))}
    d["badges"] = [{"id": _txt(a.get("id"), 60), "group": _txt(a.get("group"), 20), "name": _txt(a.get("name"), 40),
                    "desc": _txt(a.get("desc"), 80), "target": max(1, _cint(a.get("target"))), "hidden": a.get("hidden") is True,
                    "earned": _txt(_dct(got.get(_txt(a.get("id"), 60))).get("earned"), 40)[:10],
                    "progress": _cint(_dct(got.get(_txt(a.get("id"), 60))).get("progress"))}
                   for a in _rows(shop.get("achievements"))[:MENU_BADGES_MAX]]
    d["badges_latest"] = [_txt(b.get("name"), 40) for b in _rows(card.get("badges"))[:3]]
    # crews (2026-12-17): signed in only, and only while features.crews.enabled (not in d["on"]: off = exactly as before)
    fc = _dct(feats.get("crews"))
    if me is not None and fc.get("enabled") is True:
        blk = fc if any(k in fc for k in ("mine", "application", "invites", "finder")) else _dct(pv.get("crew"))
        d["crew"] = crew_data(blk, shop.get("crews"))
    else:
        d["crew"] = {"on": False, "mine": None, "application": None, "invites": [], "finder": [], "rules": dict(CREW_DEFAULTS),
                     "routes": [], "stats": []}
    # back a driver (5.2): signed in only; features.backs says on / off, private.backs = mine, private.shop.backs = the
    # rules, the money on each driver now and the last pools. Not in d["on"]: off and never used = the menu as before.
    if me is not None:
        try:
            today = time.strftime("%Y-%m-%d", time.localtime(now))
        except (TypeError, ValueError, OverflowError, OSError):
            today = ""
        d["backs"] = back_data(feats.get("backs"), pv.get("backs"), shop.get("backs"), today)
    else:
        d["backs"] = back_data(None, None, None)
    d["pending"] = [{"id": _cint(i.get("id")), "label": _txt(i.get("label"), 60), "status": _txt(i.get("status"), 10),
                     "result": _txt(i.get("result"), 120), "at": _cint(i.get("at"))}
                    for i in _rows(me.get("pending") if me is not None else None)[:MENU_KEEP_SENT]]
    # -- 6.2 shared --
    data62(d, pv, feats if me is not None else {}, shop, now)
    if me is not None and menu2 is not None:          # evo_menu2: me.challenges, me.progress, crew v2 (C-4)
        fn = getattr(menu2, "normalize", None)
        if callable(fn):
            try:
                fn(me, d)
            except Exception as e:                     # a broken 6.2 module never takes the 6.1 menu down
                _say(f"\n  [menu] 6.2 data: {e!r}")
    # -- 6.2 shared --
    # -- story --
    stm = story_mod()                          # d["story"] only while the career sends one
    st = stm.view(shop.get("story"), pv.get("story")) if stm is not None and me is not None else None
    if st:
        d["story"] = st
    # -- story --
    return d


# -- story --
def story_mod():
    """evo_story (the story Box 7), None when it does not load (the menu is then as before)."""
    try:
        import evo_story
        return evo_story
    except Exception:
        return None
# -- story --


# -- 6.2 shared --
# 2026-12-20 (6.2, INTEGRATION_62 2.4, CARS 3.5, REVIEW_62 #24): what menu_data adds for 6.2. This app normalizes every
# features.* key (rent, progress, challenges, police2, crews); evo_menu2 bounds me.challenges, me.progress and the
# crew v2 keys. Missing or junk = off: with the server's switches off every screen is exactly 6.1's.
FEAT62_KEY = re.compile(r"^[a-z][a-z0-9_]{0,19}$")
CAR62_STATES = ("own", "starter", "rented", "borrowed", "unknown")
_CAR62_ID = re.compile(r"^[A-Za-z0-9_.\-]{1,80}$")       # me.car.id (the position answer)
_CAR62_KEY = re.compile(r"^[a-z0-9_]{1,60}$")             # a dealer id (evo_actions: rent_car, fake_plate, ...)
TEXT62_MAX = 200                                         # a served text longer than this keeps the built-in one
POLICE62_DEFAULTS = {"price": 2500, "release_pct": 20, "release_min": 500, "fine": 1200, "points": 2}
DRIFT62_DEFAULTS = {"min_secs": 5, "max_secs": 600, "max_runs_per_day": 120}
# -- cars --
# CARS 4 as served in shop.texts (evo_cars.RENT_TEXTS, copied: the app has no engine module; a test keeps them equal).
# A served text replaces one of these when it is a string of 1 to TEXT62_MAX characters.
RENT62_TEXTS = {
    "pill_own": "YOUR CAR · {name} · REALISM +{total} %",
    "pill_rented": "RENTED · {name} · REALISM +{total} %",
    "pill_own_full": "YOUR CAR · {name} · REALISM COMPLETE",
    "pill_rented_full": "RENTED · {name} · REALISM COMPLETE",
    "pill_borrowed": "BORROWED · standard pay · rent it for €{rent} today",
    "pill_borrowed_starter": "BORROWED · standard pay · free starter: F7",
    "pill_unknown": "CAR NOT RECOGNISED · standard pay",
    "pill_own_off": "YOUR CAR · {name} · realism rules off",
    "pill_rented_off": "RENTED · {name} · realism rules off",
    "pill_borrowed_off": "BORROWED · {name} · realism rules off",
    "pill_own_plain": "YOUR CAR · {name} · +{pct} %",
    "pill_own_nopct": "YOUR CAR · {name} · realism bonus",
    "pill_rented_plain": "RENTED · {name} · +{pct} % until midnight",
    "toast_borrowed": "Borrowed car: standard pay. Rent the {name} until midnight for €{rent} (F7 > Garage) for the "
                      "realism bonus, or buy it for €{price}.",
    "toast_borrowed_starter": 'Borrowed car: normal pay. Make it your free starter car in F7 > Garage.',
    "toast_rented": "Rented: {name} until midnight · +{pct} %",
    "garage_note": 'Own or rent a car: +bonus pay. Any other car is free to drive, normal pay.',
    "dealer_line": "€{price} · or rent today €{rent}",
    "dealer_foot": 'Rent: 1 % of the price, until midnight. Sell back: {sell_back} %. One free starter car ({starter_class} class).',
    "rent_note": '+{pct} % pay in the {name} until midnight. No refund.',
    "buy_note": "Yours for good: every drive in it earns the realism bonus. Sells back for {sell_back} % ({back}).",
    "buy_note_credit": "Today's day pass (€{rent}) is taken off the price.",
    "sell_note": 'After selling, the {name} pays normal again. Buying back costs full price.',
    "starter_note": "Your one free starter car: yours for good, earns the realism bonus, cannot be sold.",
    "settings_rp_off": "With roleplay off the server cannot see your car: every car pays standard (no realism bonus).",
    "update_note": "Cars are linked from {date}: own or rent a car for +{pct} % pay. Update the app: "
                   "chilleddvs.com/evo",
    "banner": "From {date} {time}: own it or rent it. Every car stays free to drive; cars you own or rent for the day "
              "earn +{pct} % on driving pay. How it works",
    "starter_confirm": "Take the {name} as your free starter car? It is yours for good, earns the realism bonus "
                       "whenever you drive it, and cannot be sold. You can only pick one.",
    "garage_count": "{n} car(s) in your garage",
    "dealer_count": "{n} EVO cars in {k} classes · buy or rent",
    "garage_hint": "Cars you own or rent earn the realism bonus while the app sees you drive them; every other car is "
                   "free to drive (standard pay).",
    "shop_hint": "Buy or rent cars, titles and a number plate, bet on a race or back a driver: here (signed in) or on "
                 "chilleddvs.com/evo/me.",
    "row_pass": "day pass: {name} (until midnight)",
    "row_buy_credit": " (today's €{rent} day pass taken off)",
    "sponsor_rental": " (a rental does not count)",
}
_ROW_PASS = re.compile(r"^day pass: (.+?) \(until midnight\)$")
# -- cars --


def _whole(v, lo=0, hi=10 ** 12):
    """A whole number within lo..hi from network data (no bool, NaN or infinity), else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= v <= hi:
        return None
    return int(v)


def _ver_ge(a, b):
    """Version a >= version b ("6.2" >= "6.0"); a b without digits is no limit."""
    def parts(s):
        return tuple(int(x) for x in re.findall(r"\d+", str(s or ""))[:4])
    return not parts(b) or parts(a) >= parts(b)


def _on62(v):
    return v is True or (isinstance(v, dict) and v.get("enabled") is True)


def say62(texts, key, **kw):
    """One CARS text (d["texts"]) with its fields filled in; a served text that does not format falls back to the
    built-in one (never an exception, never a raw "{name}")."""
    for src in (_dct(texts).get(key), RENT62_TEXTS.get(key, "")):
        if isinstance(src, str):
            try:
                return src.format(**kw)
            except (KeyError, IndexError, ValueError, AttributeError):
                continue
    return ""


def norm_me_car(v):
    """me.car of the position answer (CARS 2.4.3), as evo_rp_app keeps it -> {name, id, cls, state, until, rent,
    price, starter_free, pct}, or None (missing, state "off", junk)."""
    if not isinstance(v, dict) or v.get("state") not in CAR62_STATES:
        return None
    name = _txt(v.get("name"), 60)
    if not name and v["state"] != "unknown":
        return None
    cid = v.get("id")
    return {"name": name, "id": cid if isinstance(cid, str) and _CAR62_ID.match(cid) else None,
            "cls": _txt(v.get("cls"), 20), "state": v["state"], "until": _whole(v.get("until"), 0, 4e9),
            "rent": _whole(v.get("rent"), 0, 10 ** 8), "price": _whole(v.get("price"), 0, 10 ** 9),
            "starter_free": v.get("starter_free") is True, "pct": _whole(v.get("pct"), 0, 1000)}


def features62(feats, shop, now):
    """Every 6.2 features.* key (REVIEW_62 #24: this app normalizes them, evo_menu2 does not) -> {rent: {enabled,
    start_t, min_app, live}, progress: {enabled, realism, scenes, profile, start_t}, challenges: {enabled, part
    switches}, police2: {enabled, warning, plates}, crews: {enabled}}. Absent or junk = off."""
    f, shop = _dct(feats), _dct(shop)
    fr, rr = _dct(f.get("rent")), _dct(shop.get("rent_rules"))
    start_t = _whole(fr.get("start_t"), 0, 4e9)
    if start_t is None:
        start_t = _whole(rr.get("start_t"), 0, 4e9)
    min_app = _txt(fr.get("min_app") or rr.get("min_app"), 10)
    r_on = fr.get("enabled") is True
    out = {"rent": {"enabled": r_on, "start_t": start_t, "min_app": min_app,
                    # live: the server links cars now (its start passed) and serves this app version
                    "live": r_on and start_t is not None and now >= start_t and _ver_ge(APP_VERSION, min_app)}}
    fp = _dct(f.get("progress"))
    p_on = fp.get("enabled") is True
    out["progress"] = {"enabled": p_on, "realism": p_on and _on62(fp.get("realism")),
                       "scenes": p_on and _on62(fp.get("scenes")), "profile": p_on and _on62(fp.get("profile")),
                       "start_t": _whole(fp.get("start_t"), 0, 4e9)}
    fc = _dct(f.get("challenges"))              # the server may send its whole block: only the switches are kept
    parts = [(k, v) for k, v in list(fc.items())[:60] if isinstance(k, str) and k != "enabled" and isinstance(v, bool)
             and FEAT62_KEY.match(k)][:12]
    out["challenges"] = dict(parts, enabled=fc.get("enabled") is True)
    fp2, sp = _dct(f.get("police2")), _dct(shop.get("police2"))
    warning = fp2["warning"] is True if "warning" in fp2 else sp.get("warning") is True
    plates = fp2["plates"] is True if "plates" in fp2 else sp.get("plates") is True
    on2 = fp2.get("enabled") is not False and (fp2.get("enabled") is True or warning or plates)
    out["police2"] = {"enabled": on2, "warning": on2 and warning, "plates": on2 and plates}
    out["crews"] = {"enabled": _dct(f.get("crews")).get("enabled") is True}
    return out


# -- cars --
def rent62(pv, shop, feat, now):
    """CARS 3.5: the car link's data -> {rent, rent_rules, car_names (<= 300), texts (each <= TEXT62_MAX), car_stats,
    rental_last}. feat: features62()["rent"]."""
    pv, shop, feat = _dct(pv), _dct(shop), _dct(feat)
    rr = _dct(shop.get("rent_rules"))
    servers = rr.get("servers") if isinstance(rr.get("servers"), list) else []
    rules = {"start": _txt(rr.get("start"), 19), "start_t": _whole(rr.get("start_t"), 0, 4e9),
             "pct": _whole(rr.get("pct"), 0, 100), "bonus_pct": _whole(rr.get("bonus_pct"), 0, 1000),
             "grace_s": _whole(rr.get("grace_s"), 0, 86400), "gap_s": _whole(rr.get("gap_s"), 0, 86400),
             "piece_s": _whole(rr.get("piece_s"), 0, 86400), "min_app": _txt(rr.get("min_app"), 10),
             "servers": [_txt(x, 20) for x in servers[:8] if isinstance(x, str)]}
    names = {}
    cn = shop.get("car_names")
    for k, v in (list(cn.items())[:600] if isinstance(cn, dict) else []):
        if len(names) >= 300:
            break
        if isinstance(k, str) and isinstance(v, str) and 0 < len(k.strip()) <= 60 and k.isprintable() and _CAR62_KEY.match(v):
            names[k] = v
    texts = dict(RENT62_TEXTS)
    tx = shop.get("texts")
    for k, v in (list(tx.items())[:120] if isinstance(tx, dict) else []):
        if isinstance(k, str) and FEAT62_KEY.match(k) and isinstance(v, str) and 0 < len(v) <= TEXT62_MAX:
            texts[k] = "".join(ch if ch.isprintable() else " " for ch in v)
    rb = _dct(pv.get("rent"))
    passes = []
    for x in _rows(rb.get("passes"))[:20]:
        car = x.get("car")
        if isinstance(car, str) and _CAR62_KEY.match(car):
            passes.append({"car": car, "name": _txt(x.get("name"), 50) or car, "cls": _txt(x.get("cls"), 20),
                           "price": _whole(x.get("price"), 0, 10 ** 9) or 0, "day": _txt(x.get("day"), 10),
                           "until": _whole(x.get("until"), 0, 4e9) or 0})
    cs = _dct(pv.get("car_stats"))
    last = _dct(cs.get("last"))
    classes = cs.get("classes") if isinstance(cs.get("classes"), list) else []
    stats = {"driven": _whole(cs.get("driven"), 0, 10 ** 6) or 0, "rent_days": _whole(cs.get("rent_days"), 0, 10 ** 6) or 0,
             "classes": [_txt(x, 20) for x in classes[:10] if isinstance(x, str)],
             "last": {"car": _txt(last.get("car"), 60), "name": _txt(last.get("name"), 50), "cls": _txt(last.get("cls"), 20),
                      "state": last.get("state") if last.get("state") in CAR62_STATES else "",
                      "at": _whole(last.get("at"), 0, 4e9)} if last else None}
    rental = None                               # the newest private "Rental" row: the DAY PASS flash (CARS 3.5)
    for h in _rows(pv.get("history"))[:10]:
        if h.get("route") == "Rental" and _cint(h.get("money")) < 0:
            what = _txt(h.get("what"), 80)
            m = _ROW_PASS.match(what)
            rental = {"at": _txt(h.get("at"), 40), "name": _txt(m.group(1) if m else what, 50), "money": _cint(h.get("money"))}
            break
    return {"rent": {"on": feat.get("live") is True, "enabled": feat.get("enabled") is True, "start_t": feat.get("start_t"),
                     "start": rules["start"], "pct": rules["pct"], "bonus_pct": rules["bonus_pct"], "passes": passes,
                     "today": sorted({p["car"] for p in passes if p["until"] > now})},
            "rent_rules": rules, "car_names": names, "texts": texts, "car_stats": stats, "rental_last": rental}
# -- cars --


# -- police2 --
def police62(pv, shop, feat):
    """2.10 / 4.6: (d["police2"] = the shop's police2 numbers with the switches, d["plates"] = {"fake": {car, name,
    since} | None, "impounded": [{car, name, at, fee}] <= 20})."""
    sp, feat = _dct(_dct(shop).get("police2")), _dct(feat)
    pol = {"on": feat.get("plates") is True, "warning": feat.get("warning") is True}
    for k, dflt in POLICE62_DEFAULTS.items():
        v = _whole(sp.get(k), 0, 10 ** 8)
        pol[k] = dflt if v is None else v
    pl = _dct(_dct(pv).get("plates"))
    fk = _dct(pl.get("fake"))
    fake = ({"car": fk["car"], "name": _txt(fk.get("name"), 50) or fk["car"], "since": _txt(fk.get("since"), 19)}
            if isinstance(fk.get("car"), str) and _CAR62_KEY.match(fk["car"]) else None)
    imp = []
    for x in _rows(pl.get("impounded"))[:20]:
        car = x.get("car")
        if isinstance(car, str) and _CAR62_KEY.match(car):
            imp.append({"car": car, "name": _txt(x.get("name"), 50) or car, "at": _txt(x.get("at"), 19),
                        "fee": _whole(x.get("fee"), 0, 10 ** 9) or 0})
    return pol, {"fake": fake, "impounded": imp}


def release_fee(d, car):
    """The impound fee of one car: the server's, else max(release_min, list price x release_pct %) (2.10 I)."""
    hit = next((x for x in _dct(d.get("plates")).get("impounded") or [] if x["car"] == car), None)
    if hit and hit["fee"]:
        return hit["fee"]
    pol = _dct(d.get("police2"))
    c = _car_of(d, car) or {}
    price = _cint(c.get("price")) or _cint(c.get("paid"))
    return max(_cint(pol.get("release_min")) or 500, price * (_cint(pol.get("release_pct")) or 20) // 100)
# -- police2 --


def data62(d, pv, feats, shop, now):
    """menu_data's 6.2 part (d is changed): features, the car link, police2, the drift rules (P2 step B)."""
    d["features"] = features62(feats, shop, now)
    d.update(rent62(pv, shop, d["features"]["rent"], now))
    d["police2"], d["plates"] = police62(pv, shop, d["features"]["police2"])
    dr = _dct(_dct(_dct(shop).get("progress_rules")).get("drift"))
    if d["features"]["progress"]["scenes"] and dr:              # P2 step B: the drift shadow
        d["drift62"] = {"shadow": dr.get("shadow") is not False,
                        **{k: max(1, min(_whole(dr.get(k), 1, 10 ** 4) or v, 10 ** 4)) for k, v in DRIFT62_DEFAULTS.items()}}
    else:
        d["drift62"] = None
    return d
# -- 6.2 shared --


def bet_lists(d):
    """(offers for you to answer, your open bets: own offers still waiting + accepted ones) from menu_data's "bets".
    5.1: an accepted bet is "active" (as the career engine writes it); 5.0 looked for "accepted" and lost every one."""
    bets = d.get("bets") or []
    offers = [b for b in bets if b["role"] == "to" and b["state"] == "offered"]
    mine = [b for b in bets if not (b["role"] == "to" and b["state"] == "offered") and b["state"] in ("offered", "active")]
    return offers, mine


def page_slice(items, per, page):
    """-> (the items on that page, the page clamped, the number of pages >= 1)."""
    per = max(1, per)
    pages = max(1, -(-len(items) // per))
    page = max(0, min(_cint(page), pages - 1))
    return items[page * per:(page + 1) * per], page, pages


MEDAL_RANK = {"bronze": 1, "silver": 2, "gold": 3}


def medal_beaten(r):
    """6.2.1: the best medal a route's best time already beats (a best driven before the route had medal times
    earns nothing until it is driven again; the career's own words: "one more run like it earns it")."""
    return next((t for t in ("gold", "silver", "bronze") if r["t"].get(t) and r["best"] <= r["t"][t]), r["next"])


def medal_wait(r):
    """6.2.1: a route without medal times yet, in the website's words (shorter): automatic times need enough
    different drivers to finish it and start the day after (r["needs"] from the career; None = set times only)."""
    n = r.get("needs")
    if n is None:
        return "No medal times yet"
    if n > 0:
        return f"No times yet: {n} more driver{'s' if n != 1 else ''}"
    return "Medal times start tomorrow"


def next_medal(d):
    """The medal you are closest to (smallest gap compared to its time) on a route you drove, or None."""
    best = None
    for r in d["medals"]["routes"]:
        if not r["best"] or not r["next"] or r["tier"] == "gold":
            continue
        need = r["t"].get(r["next"]) or 0
        if need <= 0:
            continue
        gap = max(0, r["best"] - need)
        if best is None or gap / need < best[0]:
            best = (gap / need, r, r["next"], gap)
    return None if best is None else {"route": best[1], "tier": best[2], "gap": best[3]}


def peek_view(d, key="F7"):
    """The small read-only card while driving (pure): lines and numbers, no Tk."""
    lo, hi = d["rank_xp"], d["next_xp"]
    xp_line = (f"{fmt_num(d['xp'])} / {fmt_num(hi)} XP -> {d['next_rank']}" if d["next_rank"] and hi
               else f"{fmt_num(d['xp'])} XP · top rank")
    k = d["contracts"]["items"]
    rows = [(i["done"], i["title"], "" if i["done"] else (f"{i['progress']}/{i['goal']}" if i["progress"] is not None else ""))
            for i in k[:3]]
    week = ""
    if d["on"]["weekly"] and d["weekly"]["items"]:
        w = d["weekly"]["items"][0]
        week = f"Week: {w['progress'] if w['progress'] is not None else '?'}/{w['goal']} · {w['title']}"
    if d["on"]["sponsors"] and d["sponsor"]["name"]:
        t = d["sponsor"]["terms"][:1]
        week = (week + " · " if week else "") + d["sponsor"]["name"] + (f" {t[0]['have']}/{t[0]['need']}" if t else "")
    nm = next_medal(d)
    medal = (f"Next medal: {nm['tier']} on {nm['route']['route']} · {fmt_lap(nm['route']['t'][nm['tier']])}" if nm else "")
    pos = f"P{d['pos']} of {d['of']}" if d["pos"] and d["of"] else (f"P{d['pos']}" if d["pos"] else "")
    offers = d.get("offers") or []                     # 5.1: a bet offer for you lasts minutes: say it here too
    offer = ""
    if offers:
        b = offers[0]
        offer = (f"Bet offer: {b['other']} {fmt_money(d['currency'], b['stake'])}" + (f" +{len(offers) - 1}" if len(offers) > 1 else "")
                 + (f" · answer by {b['expires']}" if b["expires"] else ""))
    return {"rank": (d["rank"] or "EVO Career").upper(), "pos": pos, "money": fmt_money(d["currency"], d["money"]),
            "xp": _frac(d["xp"] - lo, hi - lo) if hi else 1.0, "xp_line": xp_line, "contracts": rows, "week": week,
            "medal": medal, "known": d["known"], "offer": offer,
            "foot": f"Read only. Park and press {key} for the full menu · {key} hides this card"}


def peek_spot(sw, sh, W, H, side="right", S=1.0, rp=None, band=None):
    """6.1 (2026-12-20, tester: "the F7 card sits on top of the roleplay map"): (x, y) of the small card (W x H px) that
    never covers the roleplay overlay (rp: its (x, y, w, h) on the screen, None = not shown) nor the HUD bar's band.
    The 5.0 spot (right: 290 down, left: 440 down) whenever it is free (roleplay in its default top-left corner leaves
    it free); else the player's side vertically centred, the other side, then just under / over the overlay. Nothing
    free at all: the 5.0 spot."""
    m = int(40 * S)
    def at(sd, y):
        return (sw - W - m if sd == "right" else m), max(0, min(int(y), sh - H))
    other = "left" if side == "right" else "right"
    old = at(side, (290 if side == "right" else 440) * S)
    cands = [old, at(side, (sh - H) / 2), at(other, (sh - H) / 2), at(other, (290 if other == "right" else 440) * S)]
    if rp is not None:
        for sd in (side, other):
            cands += [at(sd, rp[1] + rp[3] + 16 * S), at(sd, rp[1] - H - 16 * S)]
    for x, y in cands:
        box = (x, y, W, H)
        if (rp is None or not _rects_meet(box, rp)) and (band is None or not _rects_meet(box, band)):
            return x, y
    return old


def _car_of(d, cid):
    return next((c for c in d["cars"] if c["id"] == cid), None) or next((g for g in d["garage"] if g["id"] == cid), None)


def confirm_for(action, params, d, menu2=None):
    """The confirm box of one action (pure): {title, rows: [(label, value)], note, ok, bad}. The numbers come from
    the menu's data; the website checks every rule again and has the last word.
    2026-12-20 (6.2): evo_menu2's box first (C-4: challenges, crews 2.0, prog_show), then the car link (rent_car; buy,
    sell and starter with the CARS texts while rent is live) and police2 (fake_plate, impound_release)."""
    p = params if isinstance(params, dict) else {}
    cur = d["currency"]
    cash = lambda n: fmt_money(cur, n)                                          # noqa: E731
    after = lambda n: cash(d["money"] - n)                                      # noqa: E731
    box = confirm62(action, p, d, cash, after, menu2)       # 2026-12-20 (6.2)
    if box is not None:
        return box
    if action in ("buy_car", "starter_car"):
        car = _car_of(d, p.get("car")) or {"name": _txt(p.get("car"), 50), "class": "", "price": 0}
        if action == "starter_car":
            return {"title": f"Take the {car['name']}", "rows": [("Class", car["class"]), ("Price", "free")],
                    "note": "Your one free starter car. It cannot be sold.", "ok": "Take it", "bad": False}
        back = int(car.get("price", 0) * d["sell_back"])
        return {"title": f"Buy the {car['name']}", "rows": [("Price", cash(car.get("price", 0))), ("Wallet now", cash(d["money"])),
                                                           ("Wallet after", after(car.get("price", 0)))],
                "note": f"Sells back for {int(d['sell_back'] * 100)} % ({cash(back)}). Your garage is your collection for now: "
                        "from 6.2 the server links the car you drive.", "ok": f"Buy · {cash(car.get('price', 0))}", "bad": False}
    if action == "sell_car":
        g = next((x for x in d["garage"] if x["id"] == p.get("car")), None) or {"name": _txt(p.get("car"), 50), "paid": 0}
        get = int(g["paid"] * d["sell_back"])
        return {"title": f"Sell the {g['name']}", "rows": [("You paid", cash(g["paid"])), ("You get", cash(get)),
                                                          ("Wallet after", cash(d["money"] + get))],
                "note": "This cannot be undone: buying it again costs the full price.", "ok": f"Sell · {cash(get)}", "bad": True}
    if action in ("buy_title", "set_title"):
        t = next((x for x in d["titles"] if x["id"] == p.get("title")), None)
        name = t["name"] if t else "no title"
        if action == "set_title":
            return {"title": f"Show {name}" if t else "Show no title", "rows": [("Now shown", d["title"] or "none")],
                    "note": "Free. You can change it again any time.", "ok": "Show it", "bad": False}
        price = t["price"] if t else 0
        return {"title": f"Buy the title {name}", "rows": [("Price", cash(price)), ("Wallet after", after(price))],
                "note": "Bought titles are yours for good and shown at once.", "ok": f"Buy · {cash(price)}", "bad": False}
    if action == "plate":
        return {"title": "New number plate", "rows": [("Plate", _txt(p.get("text"), 8).upper()), ("Price", cash(d["plate_price"])),
                                                     ("Wallet after", after(d["plate_price"]))],
                "note": "1 to 8 letters, digits, spaces or dashes. Shown on the career board and your card.",
                "ok": f"Make it · {cash(d['plate_price'])}", "bad": False}
    if action in ("bet_offer", "bet_accept"):
        if action == "bet_offer":
            who, stake = _txt(p.get("to"), 40), _cint(p.get("stake"))
        else:
            b = next((x for x in d["bets"] if x["id"] == p.get("bet")), None) or {"other": "?", "stake": 0}
            who, stake = b["other"], b["stake"]
        return {"title": f"Bet {cash(stake)} {'with' if action == 'bet_accept' else 'against'} {who}",
                "rows": [("Your stake", cash(stake)), ("Winner takes", cash(stake * 2)), ("Wallet after", after(stake))],
                "note": (f"They have {d['bet']['offer_minutes']} minutes to accept; you can cancel until then. "
                         if action == "bet_offer" else "")
                + f"The winner of your next race together (within {d['bet']['window']} minutes) takes both stakes. "
                  + BET_LOBBY_NOTE + " A DNF loses; both DNF = money back.",
                "ok": "Offer bet" if action == "bet_offer" else "Accept bet", "bad": False}
    if action in ("bet_decline", "bet_cancel"):
        b = next((x for x in d["bets"] if x["id"] == p.get("bet")), None) or {"other": "?", "stake": 0}
        return {"title": ("Decline the bet from " if action == "bet_decline" else "Cancel your bet with ") + b["other"],
                "rows": [("Stake", cash(b["stake"]))], "note": "Nothing is paid; your stake comes back." if action == "bet_cancel"
                else "Nothing is paid.", "ok": "Decline" if action == "bet_decline" else "Cancel bet", "bad": False}
    if action == "club_enter":
        lv = next((x for x in d["club"]["levels"] if x["id"] == p.get("level")), None) or {"name": "?", "fee": 0, "entered": []}
        return {"title": f"Enter the {lv['name']} club race", "rows": [("Entry fee", cash(lv["fee"])), ("Wallet after", after(lv["fee"])),
                                                                      ("Entered now", str(len(lv["entered"])))],
                "note": f"Races that start in the next {d['club']['window']} minutes count: join a race in EVO on this "
                        "server. Prize pool to the top finishers; you can leave for the fee back while nobody else is entered.",
                "ok": f"Enter · {cash(lv['fee'])}", "bad": False}
    if action == "club_leave":
        o = d["club"]["open"] or {"name": "?", "fee": 0}
        return {"title": f"Leave the {o['name']} club race", "rows": [("Fee back", cash(o["fee"]))],
                "note": "Only while no other driver is entered at your level.", "ok": "Leave", "bad": False}
    if action in ("sponsor_sign", "sponsor_quit"):
        s = next((x for x in d["sponsors"] if x["id"] == p.get("sponsor")), None) or {"name": d["sponsor"]["name"] or "?", "money": 0}
        if action == "sponsor_sign":
            return {"title": f"Sign with {s['name']}", "rows": [("Weekly bonus", cash(s.get("money", 0))),
                                                               ("Signs left this week", str(d["sponsor"]["signs_left"]))],
                    "note": "Free. One sponsor at a time; the deal pays every week you meet its terms.", "ok": "Sign", "bad": False}
        return {"title": f"End the deal with {s['name']}", "rows": [("Weeks paid", str(d["sponsor"]["weeks"]))],
                "note": "Signing a sponsor again uses one of this week's signs.", "ok": "End deal", "bad": True}
    if action == "back":                     # 5.2: back a driver (pool)
        bk = _dct(d.get("backs"))
        win = _dct(bk.get("rules")).get("window_minutes") or BACK_DEFAULTS["window_minutes"]
        who, stake = _txt(p.get("to"), 40).strip() or "?", max(0, _cint(p.get("stake")))
        now = next((x for x in bk.get("money") or [] if x["driver"].strip().casefold() == who.casefold()), None)
        return {"title": f"Back {who} with {cash(stake)}",
                "rows": [("Your stake", cash(stake)),
                         ("On them now", f"{cash(now['total'])} from {now['backers']} backer{'' if now['backers'] == 1 else 's'}"
                          if now else "nobody yet"), ("Wallet after", after(stake))],
                "note": f"There is no cancel. The first race {who} starts after this, within {win} minutes, decides it: "
                        "every stake on that race is one pool and the winner's backers share it by stake. Your stake comes "
                        "back if nobody or everybody backed the winner, the race did not count, no race came in time or you "
                        "raced in it. A lobby opened before your back does not count.",
                "ok": f"Back · {cash(stake)}", "bad": False}
    if action.startswith("crew_"):
        return _crew_confirm(action, p, d, cash)
    return {"title": ACTION_LABELS.get(action, action), "rows": [], "note": "", "ok": "OK", "bad": False}


# -- 6.2 shared --
def box62(box):
    """A confirm box from evo_menu2 in the shape draw_modal reads ({title, rows, note, ok, bad} + its own keys), or None
    when it is not one (then this app's own box is used)."""
    if not isinstance(box, dict) or not isinstance(box.get("title"), str) or not box["title"].strip() \
            or not isinstance(box.get("ok"), str) or not box["ok"].strip():
        return None
    rows = box.get("rows") if isinstance(box.get("rows"), (list, tuple)) else []
    rows = [(_txt(r[0], 40), _txt(r[1], 60)) for r in rows[:8] if isinstance(r, (list, tuple)) and len(r) == 2]
    return dict(box, title=_txt(box["title"], 80), rows=rows, note=_txt(box.get("note"), 600), ok=_txt(box["ok"], 30),
                bad=box.get("bad") is True)


PLATE62_NOTE = ("In this car, speed cameras cannot read your plate while the app shares your drive: no camera fines. No "
                "realism bonus while it is fitted. Police can check your plate when they stop you. If the plate is fake, "
                "the car goes to the impound until you pay the release fee ({fee}), and the plate is gone. An impounded "
                "car does not count for sponsor deals.")


def confirm62(action, p, d, cash, after, menu2=None):
    """The 6.2 confirm boxes (INTEGRATION_62 4.6, CARS 3.5), or None (then 6.1's box). evo_menu2.confirm_for first."""
    fn = getattr(menu2, "confirm_for", None) if menu2 is not None else None
    if callable(fn):
        try:
            box = box62(fn(action, p, d))
        except Exception as e:                 # a broken 6.2 module: this app's own box
            _say(f"\n  [menu] 6.2 confirm: {e!r}")
            box = None
        if box is not None:
            return box
    rent, texts = _dct(d.get("rent")), d.get("texts") or RENT62_TEXTS
    money = _cint(d.get("money"))
    # -- cars --
    if action == "rent_car":
        car = _car_of(d, p.get("car")) or {"id": "", "name": _txt(p.get("car"), 50), "class": "", "price": 0, "rent": 0}
        price = _cint(car.get("rent"))
        pct = rent.get("bonus_pct") if rent.get("bonus_pct") is not None else 5
        return {"title": f"Rent the {car['name']} for today",
                "rows": [("Price", cash(price)), ("Wallet now", cash(money)), ("Wallet after", after(price)),
                         ("Valid", "until midnight")],
                "note": say62(texts, "rent_note", pct=pct, name=car["name"]), "ok": f"Rent · {cash(price)}", "bad": False}
    if rent.get("on") and action in ("buy_car", "starter_car", "sell_car"):
        if action == "sell_car":
            g = next((x for x in d["garage"] if x["id"] == p.get("car")), None) or {"name": _txt(p.get("car"), 50), "paid": 0}
            get = int(g["paid"] * d["sell_back"])
            return {"title": f"Sell the {g['name']}", "rows": [("You paid", cash(g["paid"])), ("You get", cash(get)),
                                                              ("Wallet after", cash(money + get))],
                    "note": say62(texts, "sell_note", name=g["name"]), "ok": f"Sell · {cash(get)}", "bad": True}
        car = _car_of(d, p.get("car")) or {"id": "", "name": _txt(p.get("car"), 50), "class": "", "price": 0}
        if action == "starter_car":
            return {"title": f"Take the {car['name']}", "rows": [("Class", car.get("class", "")), ("Price", "free")],
                    "note": say62(texts, "starter_note", name=car["name"]), "ok": "Take it", "bad": False}
        price = _cint(car.get("price"))
        ps = next((x for x in rent.get("passes") or [] if x["car"] == car.get("id") and x["car"] in (rent.get("today") or [])), None)
        credit = min(price, ps["price"]) if ps else 0          # the server takes today's pass off (pass_credit)
        back = int((price - credit) * d["sell_back"])
        rows = [("Price", cash(price))] + ([("Day pass taken off", "−" + cash(credit))] if credit else []) \
            + [("Wallet now", cash(money)), ("Wallet after", after(price - credit))]
        note = say62(texts, "buy_note", sell_back=int(d["sell_back"] * 100), back=cash(back))
        if credit:
            note += " " + say62(texts, "buy_note_credit", rent=f"{credit:,}")
        return {"title": f"Buy the {car['name']}", "rows": rows, "note": note, "ok": f"Buy · {cash(price - credit)}",
                "bad": False}
    # -- cars --
    # -- police2 --
    if action == "fake_plate":
        pol, cid = _dct(d.get("police2")), p.get("car") if isinstance(p.get("car"), str) else ""
        name = (_car_of(d, cid) or {}).get("name") or _txt(cid, 50) or "car"
        if p.get("on") is True:
            price = _cint(pol.get("price")) or POLICE62_DEFAULTS["price"]
            return {"title": f"Fit a fake plate to the {name}?",
                    "rows": [("Price", cash(price)), ("Wallet now", cash(money)), ("Wallet after", after(price))],
                    "note": PLATE62_NOTE.format(fee=cash(release_fee(d, cid))), "ok": f"Fit · {cash(price)}", "bad": False}
        return {"title": "Remove the fake plate?", "rows": [("Car", name)], "note": "It is destroyed. No refund.",
                "ok": "Remove", "bad": True}
    if action == "impound_release":
        cid = p.get("car") if isinstance(p.get("car"), str) else ""
        hit = next((x for x in _dct(d.get("plates")).get("impounded") or [] if x["car"] == cid), None)
        name = (hit or {}).get("name") or (_car_of(d, cid) or {}).get("name") or _txt(cid, 50) or "car"
        fee = release_fee(d, cid)
        return {"title": f"Release the {name}",
                "rows": [("Release fee", cash(fee)), ("Wallet now", cash(money)), ("Wallet after", after(fee))],
                "note": f"Pay the impound fee and get the {name} back in your garage.", "ok": f"Release · {cash(fee)}",
                "bad": False}
    # -- police2 --
    return None
# -- 6.2 shared --


def crew_next_leader(mine):
    """Who leads a crew after its leader leaves: the member who joined first (the engine keeps members in join
    order; since is that time). None when the leader is the last member."""
    rest = [m for m in (mine or {}).get("members") or [] if not m["leader"]]
    return sorted(rest, key=lambda m: m["since"] or "9999")[0]["driver"] if rest else None


def crew_mode_text(mode, gate, n, rules):
    """Who can join a crew, in words."""
    if mode == "invite":
        return f"Invite only: drivers the leader invites join (an invite lasts {rules['invite_hours']} hours)."
    if mode == "test":
        need = ("the requirement" if n == 1 else "all of the requirements" if gate == "all" else "any one of the requirements")
        return (f"Entry test: drivers who meet {need} join by themselves. Not there yet? Apply: you join the moment a "
                f"run makes you pass (an application waits up to {rules['apply_days']} days). An invite skips the test.")
    return "Open: anyone joins at once while there is a free place."


def crew_progress(r, short=True):
    """My progress on one requirement, in words (pure). short: the finder card ("you 2:05 · beat 2:00"); long: the
    application row, whose right side already shows the time to beat ("your best 2:05 · 5.000 s to find")."""
    if r["type"] == "time":
        bench, have = r["bench"], r["have"]
        if r["ok"] is None:
            return f"beat {bench}" if bench else "any finish passes"
        if short:
            return f"you {have or 'no time yet'} · " + (f"beat {bench}" if bench else "any finish passes")
        mine = f"your best {have}" if have else "no time of yours yet"
        if r["have_ms"] and r["bench_ms"]:
            gap = r["bench_ms"] - r["have_ms"]
            return mine + (f" · {fmt_gap(gap)} faster" if r["ok"] else f" · {fmt_gap(gap)} to find")
        return mine + ("" if bench else " · any finish passes")
    if r["ok"] is None:
        return "a career total"
    return f"{fmt_num(r['have'])} / {fmt_num(r['need'])}" + (" · done" if r["ok"] else f" · {fmt_num(max(0, r['need'] - r['have']))} to go")


def _crew_confirm(action, p, d, cash):
    """The confirm boxes of every crew action. 5.2: the app sends all seven (crew_create from the box with the name
    and tag boxes, crew_rules / crew_invite / crew_kick from the leader's tools); nothing needs the website."""
    cr = _dct(d.get("crew"))
    rules = dict(CREW_DEFAULTS, **_dct(cr.get("rules")))
    mine, app = cr.get("mine"), cr.get("application")
    cid = _crew_id(p.get("crew"))
    f = next((x for x in cr.get("finder") or [] if cid and x["id"] == cid), None)
    inv = next((x for x in cr.get("invites") or [] if cid and x["crew"] == cid), None)
    name = (f or inv or (app if app and cid and app["crew"] == cid else None) or {}).get("name") or "this crew"
    if action == "crew_join":
        rows = []
        if f:
            rows += [("Leader", f["leader"] or "-"), ("Drivers", f"{f['size']} / {f['max']}")]
        if inv:
            rows += [("Invited by", inv["from"] or "-")] + ([("Invite until", inv["until"][:16])] if inv["until"] else [])
        if inv or (f and f["invited"]):
            return {"title": f"Join {name}", "rows": rows, "note": "Your invite skips the entry test: you join at once. "
                    "One crew at a time.", "ok": "Join", "bad": False}
        if f and f["can"] == "apply":
            n_ok = sum(1 for r in f["reqs"] if r["ok"])
            other = app["name"] if app and app["state"] == "pending" and app["crew"] != cid else ""
            return {"title": f"Apply to {name}", "rows": rows + [("Requirements met", f"{n_ok} of {len(f['reqs'])}"),
                                                                ("Waits up to", f"{rules['apply_days']} days")],
                    "note": ("You do not pass its entry test yet" + (" or it is full" if f["size"] >= f["max"] > 0 else "")
                             + ". Applying is free: you join by yourself the moment a run makes you pass and a place is free."
                             + (f" Your application to {other} is withdrawn." if other else "")), "ok": "Apply", "bad": False}
        how = {"open": "An open crew: you join at once.", "test": "You meet its entry test: you join at once."}.get(
            f["mode"] if f else "", "The career checks the crew's rules and says what happened.")
        return {"title": f"Join {name}", "rows": rows, "note": how + " One crew at a time.", "ok": "Join", "bad": False}
    if action == "crew_withdraw":
        a = app if app and app["crew"] == cid else None
        return {"title": f"Withdraw your application to {name}",
                "rows": ([("Applied", a["since"][:16]), ("Waits until", a["until"][:16])] if a else []),
                "note": "Nothing is paid. You can apply again later.", "ok": "Withdraw", "bad": False}
    if action == "crew_leave":
        m = mine or {"name": "your crew", "tag": "", "lead": False, "leader": "", "size": 0, "max": 0, "members": []}
        me_name = str(d.get("driver") or "").strip().lower()
        others = [x for x in m["members"] if x["driver"].strip().lower() != me_name]
        nxt = crew_next_leader(m)
        if m["members"] and not others:
            note = "You are its last member: the crew closes and its name is free again."
        elif m["lead"]:
            note = f"You lead it: {nxt or 'the member who joined first'} leads it after you" + \
                   (" (the member who joined first)." if nxt else ".")
        else:
            note = f"{m['leader'] or 'The leader'} keeps leading it."
        return {"title": f"Leave {m['name']}", "rows": [("Crew", m["name"] + (f" [{m['tag']}]" if m["tag"] else "")),
                                                        ("Drivers now", f"{m['size']} / {m['max']}" if m["max"] else str(m["size"])),
                                                        ("You are", "the leader" if m["lead"] else "a member")],
                "note": note + " Coming back later goes by the crew's rules (an open place, an invite or its test).",
                "ok": "Leave crew", "bad": True}
    crew = (mine or {}).get("name") or "your crew"
    if action == "crew_create":
        fee = rules["create_fee"]
        name = " ".join(_txt(p.get("name"), 24).split())
        tag = entry_filter("crew_tag", _txt(p.get("tag"), 8))
        money = _cint(d.get("money"))
        return {"title": (f"Found the crew {name}" + (f" [{tag}]" if tag else "")) if name else "Found a crew",
                "rows": [("Founding fee", cash(fee) if fee else "free")] + ([("Wallet after", cash(money - fee))] if fee else []),
                "note": "A name is 3 to 24 letters, digits, spaces or ' & . ! - (a letter or digit first); the tag is up to 4 "
                        "letters or digits and can stay empty. You lead the crew and it starts open: anyone can join until "
                        "you change who can join. The career checks that the name and tag are free.",
                "ok": f"Found crew · {cash(fee)}" if fee else "Found crew", "bad": False}
    if action == "crew_rules":
        mode = p.get("mode") if p.get("mode") in ("open", "invite", "test") else "open"
        gate = "any" if p.get("gate") == "any" else "all"
        reqs = [str(c) for c in p.get("reqs") if isinstance(c, str)][:5] if isinstance(p.get("reqs"), list) else []
        rows = [("Who can join", {"open": "anyone", "invite": "invited drivers", "test": "entry test"}[mode])]
        if mode == "test":
            if len(reqs) > 1:
                rows.append(("Pass", "all of them" if gate == "all" else "any one of them"))
            rows += [(f"Requirement {i}", crew_req_label(c, cr)) for i, c in enumerate(reqs, 1)]
        applying = len((mine or {}).get("applying") or [])
        note = crew_mode_text(mode, gate, len(reqs), rules)
        if mode == "test" and any(c.startswith("time:") for c in reqs):
            note += " A time test means beating the slowest member's best on that route."
        if mode == "invite" and applying:
            note += f" Going invite only closes the {applying} open application{'' if applying == 1 else 's'}."
        return {"title": f"New rules for {crew}", "rows": rows, "note": note, "ok": "Save rules", "bad": False}
    to = _txt(p.get("to"), 40).strip() or "?"
    if action == "crew_invite":
        return {"title": f"Invite {to} to {crew}", "rows": [("Invite lasts", f"{rules['invite_hours']} hours")],
                "note": "An invite skips the entry test; ignored, it runs out by itself. They join from Crew > Invites in "
                        "the app or on their own page.", "ok": "Invite", "bad": False}
    if action == "crew_kick":
        m = mine or {"size": 0, "max": 0}
        return {"title": f"Remove {to} from {crew}",
                "rows": [("Crew", crew)] + ([("Drivers after", f"{max(0, m['size'] - 1)} / {m['max']}")] if m["max"] else []),
                "note": "They are out at once and can only come back with an invite from you. Nothing is paid.",
                "ok": "Remove", "bad": True}
    return {"title": ACTION_LABELS.get(action, action), "rows": [], "note": "", "ok": "OK", "bad": False}


def crew_req_label(code, cr):
    """A requirement code in short words (the confirm box, the editor): "beat the time on Adenau Climb", "3,000 XP"."""
    m = CREW_REQ_RE.match(str(code or ""))
    if not m:
        return "?"
    if m.group(1):
        key = f"{m.group(1)}:{m.group(2)}"
        return "beat the time on " + (next((r["name"] for r in _dct(cr).get("routes") or [] if r["key"] == key), "") or key)
    sid, n = m.group(3), int(m.group(4))
    if sid == "rank":
        return f"{n:,} XP"
    unit = (CREW_UNIT_ONE.get(sid) if n == 1 else None) or next(
        (s["unit"] for s in _dct(cr).get("stats") or [] if s["id"] == sid), "") or dict(CREW_STATS).get(sid, sid)
    return f"{n:,} {unit}"


def entry_filter(kind, s):
    """What a confirm box's text box keeps of the typing (per field): plate = A-Z 0-9 space dash, 8 max (as 5.0);
    crew_name = letters, digits, space ' & . ! - (one space at a time, none first), 24 max; crew_tag = A-Z 0-9, 4 max."""
    s = str(s or "")
    if kind == "plate":
        return "".join(ch for ch in s.upper() if ch.isalnum() and ch.isascii() or ch in " -")[:8]
    if kind == "crew_name":
        t = "".join(ch for ch in s if ch.isascii() and ch.isalnum() or ch in " '&.!-")
        return re.sub(" {2,}", " ", t).lstrip()[:24]
    if kind == "crew_tag":
        return "".join(ch for ch in s.upper() if ch.isascii() and ch.isalnum())[:4]
    return _txt(s, 40)


def crew_found_problem(name, tag):
    """Why the found-a-crew box cannot be sent yet ("" = it can): the career's name and tag shapes."""
    name, tag = " ".join(str(name or "").split()), str(tag or "")
    if not name:
        return "Type a name for your crew"
    if len(name) < 3:
        return "A crew name has at least 3 characters"
    if not (name[0].isascii() and name[0].isalnum()):
        return "Start the name with a letter or digit"
    if not (name[-1].isascii() and name[-1].isalnum() or name[-1] in "!."):
        return "End the name with a letter, a digit, ! or ."
    if not CREW_NAME_RE.match(name):
        return "A name is 3 to 24 letters, digits, spaces or ' & . ! -"
    if not CREW_TAG_RE.match(tag):
        return "A tag is up to 4 letters or digits"
    return ""


def crew_found_block(d):
    """Why the Found a crew button is off ("" = on)."""
    cr = _dct(d.get("crew"))
    if not d.get("private"):
        return "sign in first"
    if not cr.get("on"):
        return "crews are not switched on yet"
    if cr.get("mine"):
        return f"you are in {cr['mine']['name']}: leave it first"
    fee = _dct(cr.get("rules")).get("create_fee") or 0
    if fee and d["money"] < fee:
        return f"founding a crew costs {fmt_money(d['currency'], fee)}"
    return ""


def crew_invite_names(d):
    """The drivers the leader can invite: not in the crew, not invited already, not me."""
    m = _dct(d.get("crew")).get("mine")
    if not m:
        return []
    taken = {x["driver"].strip().casefold() for x in m["members"] + (m.get("invited") or [])}
    taken.add(str(d.get("driver") or "").strip().casefold())
    return [n for n in d.get("drivers") or [] if n.strip() and n.strip().casefold() not in taken]


def crew_invite_block(d, to):
    """Why the Invite button is off ("" = on)."""
    cr = _dct(d.get("crew"))
    m = cr.get("mine")
    if not d.get("private"):
        return "sign in first"
    if not m or not m.get("lead"):
        return "only the crew's leader can invite"
    n = len(m.get("invited") or [])
    if n >= cr["rules"]["max_members"]:
        return f"{n} invites are open: wait until some are answered or run out"
    who = str(to or "").strip().casefold()
    if not who:
        return "no driver to invite: everybody else is in your crew or invited" if d.get("drivers") else "no other drivers yet"
    if any(x["driver"].strip().casefold() == who for x in m["members"]):
        return f"{to} is in your crew already"
    if any(x["driver"].strip().casefold() == who for x in m.get("invited") or []):
        return f"{to} is invited already"
    return ""


def crew_kick_block(d, to):
    """Why a Remove button is off ("" = on): only the leader, only another member."""
    m = _dct(d.get("crew")).get("mine")
    who = str(to or "").strip().casefold()
    if not m or not m.get("lead"):
        return "only the crew's leader can remove members"
    if who == str(d.get("driver") or "").strip().casefold():
        return "that is you: use Leave crew"
    if not any(x["driver"].strip().casefold() == who for x in m["members"]):
        return "pick a member of your crew"
    return ""


def crew_slot_of(code):
    """A requirement code -> one slot of the rules editor ({type: time|stat|none, route, stat, n}), None if bad."""
    m = CREW_REQ_RE.match(str(code or ""))
    if not m:
        return None
    if m.group(1):
        return {"type": "time", "route": f"{m.group(1)}:{m.group(2)}", "stat": "", "n": 0}
    n = int(m.group(4))
    return {"type": "stat", "route": "", "stat": m.group(3), "n": n} if n >= 1 else None


def crew_slot_code(s):
    """One editor slot -> its requirement code ("" = no requirement)."""
    s = _dct(s)
    if s.get("type") == "time" and s.get("route"):
        code = "time:" + str(s["route"])
    elif s.get("type") == "stat" and s.get("stat") and _cint(s.get("n")) >= 1:
        code = f"stat:{s['stat']}:{_cint(s['n'])}"
    else:
        return ""
    return code if CREW_REQ_RE.match(code) else ""


def crew_rules_base(mine):
    """What the crew's rules are now (mode, gate, codes): the editor starts over when the career changes them."""
    m = _dct(mine)
    return [m.get("mode") or "open", m.get("gate") or "all", [r.get("code") or "" for r in m.get("reqs") or []]]


def crew_rules_init(mine, cr):
    """The leader's rules editor, filled with the crew's own rules: mode, gate and max_requirements slots."""
    n = max(1, min(5, _cint(_dct(_dct(cr).get("rules")).get("max_requirements")) or 3))
    m = _dct(mine)
    slots = [s for s in (crew_slot_of(r.get("code")) for r in m.get("reqs") or []) if s][:n]
    slots += [{"type": "none", "route": "", "stat": "", "n": 0} for _ in range(n - len(slots))]
    return {"crew": m.get("id") or "", "base": crew_rules_base(m), "mode": m.get("mode") if m.get("mode") in CREW_MODE_WORD else "open",
            "gate": "any" if m.get("gate") == "any" else "all", "slots": slots}


def crew_rules_params(st, mine):
    """The editor -> (crew_rules params, why Save is off or ""). Requirements only go with an entry test."""
    st, m = _dct(st), _dct(mine)
    mode = st.get("mode") if st.get("mode") in CREW_MODE_WORD else "open"
    gate = "any" if st.get("gate") == "any" else "all"
    reqs = []
    if mode == "test":
        for s in st.get("slots") or []:
            code = crew_slot_code(s)
            if code and code not in reqs:
                reqs.append(code)
    params = {"mode": mode, "gate": gate, "reqs": reqs}
    if not m.get("lead"):
        return params, "only the crew's leader can change its rules"
    if mode == "test" and not reqs:
        return params, "an entry test needs at least one requirement"
    if [mode, gate, reqs] == crew_rules_base(m):
        return params, "these are the rules already"
    return params, ""


def crew_stat_step(metric, n, delta):
    """The - / + of a total in the rules editor: small steps for small numbers (1, 5, 10, 50, 100; XP 500, 1,000,
    5,000), never below 1 (100 XP) or above the career's 7 digits."""
    steps = ((10000, 500), (50000, 1000), (10 ** 9, 5000)) if metric == "rank" else \
        ((10, 1), (50, 5), (200, 10), (1000, 50), (10 ** 9, 100))
    low = 100 if metric == "rank" else 1
    n = max(low, min(9999999, _cint(n) or low))
    step_at = lambda v: next(s for lim, s in steps if v < lim)                    # noqa: E731
    if delta > 0:
        st = step_at(n)
        n = (n + st) // st * st
    elif delta < 0:
        n = (n - 1) // step_at(n - 1) * step_at(n - 1)
    return max(low, min(9999999, n))


ACTION_LABELS = {"soc_send": "Send money",                              # -- social --
                 "buy_car": "Buy car", "starter_car": "Free starter car", "sell_car": "Sell car", "buy_title": "Buy title",
                 "set_title": "Show title", "plate": "Number plate", "bet_offer": "Offer a bet", "bet_accept": "Accept bet",
                 "bet_decline": "Decline bet", "bet_cancel": "Cancel bet", "sponsor_sign": "Sign sponsor",
                 "sponsor_quit": "End sponsor deal", "club_enter": "Enter club race", "club_leave": "Leave club race",
                 "crew_create": "Found a crew", "crew_rules": "Crew rules", "crew_join": "Join crew",     # crews 2026-12-17
                 "crew_withdraw": "Withdraw application", "crew_invite": "Invite to crew", "crew_leave": "Leave crew",
                 "crew_kick": "Remove from crew", "back": "Back a driver",                                  # backs 5.2
                 # 2026-12-20 (6.2): the new kinds, the same labels as evo_actions.ACTIONS (a test pins them equal)
                 # -- cars --
                 "rent_car": "Rent a car for today",
                 # -- cars --
                 # -- crews 2.0 --
                 "crew_look": "Crew emblem", "crew_text": "Crew text", "crew_profile": "Crew profile",
                 "crew_rename": "Rename crew", "crew_setup": "Crew ranks", "crew_role": "Change rank",
                 "crew_lead": "Make Founder", "crew_review": "Answer application", "crew_report": "Report crew",
                 "crew_pref": "Crew settings",
                 # -- crews 2.0 --
                 # -- challenges 2.0 --
                 "ch_create": "Make a challenge", "ch_cancel": "Cancel a challenge", "ch_enter": "Enter a challenge",
                 "ch_leave": "Leave a challenge", "ch_accept": "Accept a challenge", "ch_decline": "Decline a challenge",
                 "ch_rsvp": "Going to an event / Check in", "ch_roster": "Pick a crew roster",
                 "ch_fund": "Add to a bounty", "ch_prefs": "Challenge picks",
                 # -- challenges 2.0 --
                 # -- progression 2.0 --
                 "prog_show": "Choose what your card shows",
                 # -- progression 2.0 --
                 # -- police2 --
                 "fake_plate": "Fake plate", "impound_release": "Release from impound",
                 # -- police2 --
                 # -- condition --
                 "car_repair": "Repair car", "car_insure": "Insure car",
                 # -- condition --
                 # -- property --
                 "prop_buy": "Buy a place", "prop_sell": "Sell a place", "prop_show": "Place on the map",
                 # -- property --
                 # -- showcase --
                 "page_set": "Public driver page",
                 # -- showcase --
                 }


class MenuNav:
    """Where the menu is (pure): the screen, its back stack, tabs, pages, selections and the open confirm box."""

    def __init__(self):
        self.screen, self.stack, self.modal = "home", [], None
        self.tab = {"garage": "cars", "club": "club", "crew": "mine"}
        self.page, self.sel = {}, {}

    def go(self, target):
        scr, _, tab = str(target).partition(":")
        if scr not in MENU_SCREENS:
            return False
        if scr != self.screen:
            self.stack.append(self.screen)
            del self.stack[:-20]
        self.screen = scr
        if tab:
            self.tab[scr] = tab
        return True

    def back(self):
        """Esc: the confirm box first, then the previous screen, then Home, then "close"."""
        if self.modal is not None:
            self.modal = None
            return "modal"
        if self.stack:
            self.screen = self.stack.pop()
            return "back"
        if self.screen != "home":
            self.screen = "home"
            return "home"
        return "close"

    def turn(self, key, delta, pages):
        self.page[key] = max(0, min(max(1, pages) - 1, self.page.get(key, 0) + delta))
        return self.page[key]

    def section(self):
        return MENU_SCREENS.get(self.screen, ("", ""))[0]


# ---- 2026-12-20 (6.1, F3): the roleplay outbox. A roleplay action ("rp_*": a job claim, a refuel, a fine, map cells)
# that fails in transport (no network, a timeout, 429, 5xx, the box queue's "wait for your last roleplay actions") is
# never "failed": it shows "retry" (Pay history: waiting) and goes again with the SAME cid (the website applies a cid
# once) after 5 s, 10 s, 20 s ... 5 min while the app runs. Every rp_* action the website has not taken yet is kept in
# APP_HOME/rp_outbox.json and sent again with its cid after a restart (only for the driver it was made for: under
# the token it was made with, or another sign-in of the same driver, D8g). A 401 holds it (no re-sends while the
# sign-in is refused; a start tries one once; a sign-in of the same driver sends them). Final stays final: "done",
# or "failed" with the website's own words (a 4xx other than 401 and 429).
# Other actions: as in 5.x.
MENU_SIGNIN_REFUSED = "the website refused this PC's sign-in: F7 > Settings > Sign in with Steam"   # 6.1 (ZC-07)
RP_OUTBOX_NAME = "rp_outbox.json"
RP_OUTBOX_FILE = None                  # live mode sets APP_HOME/rp_outbox.json (__main__); None = nothing on disk
RP_RETRY_S = (5, 10, 20, 40, 80, 160, 300)
RP_RESEND_GAP_S = 12.0                 # at most one re-send per 12 s (the website takes 5 actions a minute per address)
RP_HOLD_429_S = 60.0                   # after a 429 nothing is sent again for a minute
RP_OUTBOX_MAX = 100                    # entries kept (the oldest go first)
RP_OUTBOX_KEEP_S = 2 * 86400           # an entry this old is given up
RP_RESTART_DELAY_S = 2.0               # after a start the first re-send waits this long
RP_BUSY_400 = ("wait for your last", "one action at a time")   # the queue is full for a moment: not a refusal
RP_HELD_SIGNIN = "held: sign in again (F7 > Settings)"   # 6.1 r3: a refused sign-in (401) stops the re-sends
# -- ring --
ACTION_LABELS.update({"ring_ticket": "Ring ticket", "ring_school": "Racing school"})
# -- ring --
_CID_RE = re.compile(r"^[0-9a-f]{16}\Z")   # \Z: "$" also takes a newline at the end


def is_rp_action(action):
    return isinstance(action, str) and action.startswith("rp_")


class MenuNet:
    """The signed-in half of the menu: POST /api/evo-app/me (your private career) and /api/evo-app/action on its own
    daemon thread. The drag token goes in the X-EVO-Token header of those POSTs only: never in a URL, a body, the
    console or an error text. The main thread calls want(), act() and snapshot() and never waits.
    6.1: roleplay actions go through the outbox (RP_* above); outbox: its file (None: RP_OUTBOX_FILE)."""

    def __init__(self, me_url, action_url, token, clock=time.time, opener=None, sleep=time.sleep, outbox=None):
        tok = str(token or "").strip()
        ok = bool(tok) and len(tok) <= DRAG_TOKEN_MAX and tok.isprintable() and token_url_ok(me_url) and token_url_ok(action_url)
        self.me_url, self.action_url, self._token = me_url, action_url, tok if ok else ""
        self.signed = bool(self._token)
        self.why_off = "" if ok or not tok else "menu_url / menu_action_url must be https: the token is not sent"
        self.clock, self.opener, self.sleep = clock, opener or urllib.request.urlopen, sleep
        self.lock = threading.Lock()
        self.version = 0
        self.me, self.me_at, self.v = None, 0.0, ""
        self.status = "starting" if self.signed else "signed_out"   # ok unknown bad_key off busy slow offline
        self.error = ""
        self.actions = "unknown"           # on | off (the website's EVO_APP_ACTIONS switch, from the answers)
        self.sent = collections.OrderedDict()   # cid -> {label, action, at, state, result, id}
        self.events = collections.deque()   # (kind, text) toasts for the UI
        self.open = False
        self.idle_s = 0                    # 5.1: > 0 = also poll this often while closed (MenuMode sets it: bet offers)
        self.fails = 0
        self.tried_at, self.next_at = 0.0, 0.0
        self.jobs = queue.Queue()
        self._wake = threading.Event()
        # 6.1 (F3): cid -> {action, params, label, at, tries, next_at (None: sending or the website has it), taken
        # (the website has it: kept here for its answer, no longer on disk)}
        self.outbox = collections.OrderedDict()
        self.outbox_path = outbox if outbox is not None else RP_OUTBOX_FILE
        self.fp = token_fp(self._token) if self._token else ""
        self.ofp = token_owner_fp(self._token) if self._token else ""     # 6.1 r3 follow-up: the driver part
        self.hold_until = self.resent_at = 0.0
        self._others = []                  # entries of another sign-in on this PC: kept in the file, never sent here
        self._dirty = False
        self._file_lock = threading.Lock()
        if self.signed and self.outbox_path:
            self._load_outbox()

    def __repr__(self):                    # never the token, also not in a traceback's locals
        return f"<MenuNet {self.status} signed={self.signed}>"

    # -- main thread
    def start(self):
        if self.signed:
            threading.Thread(target=self._loop, daemon=True, name="menu-net").start()
        return self

    def want(self, on):
        """The menu or the card is on screen (polls) or not (no requests, except the slow bet-offer check: idle_s)."""
        on = bool(on)
        if on and not self.open and self.signed and self.clock() - self.tried_at >= MENU_POLL_GAP_S:
            self.next_at = self.clock()
            self._wake.set()
        self.open = on

    def act(self, action, params, label=""):
        """Queue one action (after its confirm box). -> its id (16 hex; a retry with the same id is never applied
        twice by the website)."""
        cid = os.urandom(8).hex()
        params = dict(params or {})
        with self.lock:
            self.sent[cid] = {"label": _txt(label or ACTION_LABELS.get(action, action), 60), "action": action,
                              "at": self.clock(), "state": "sending", "result": "", "id": None}
            if is_rp_action(action):           # 6.1 (F3): kept until the website gives a final answer
                self.outbox[cid] = {"action": action, "params": params, "label": self.sent[cid]["label"],
                                    "at": self.clock(), "tries": 0, "next_at": None}
                self._dirty = True
            self._trim()
            self.version += 1
        self.jobs.put((cid, action, params))
        self._wake.set()
        return cid

    def _trim(self):
        """(lock held) The last MENU_KEEP_SENT actions; a roleplay action still in the outbox is never dropped (the
        roleplay module reads its answer from this list), and the outbox keeps at most RP_OUTBOX_MAX.
        2026-12-20 (6.1 r3): the limit counts only the rows outside the outbox, newest kept. Round 2 counted the outbox
        rows too: with 10 roleplay actions waiting, a new purchase was dropped in the same act() (no row, no toast)."""
        while len(self.outbox) > RP_OUTBOX_MAX:
            cid, _ = self.outbox.popitem(last=False)
            s = self.sent.get(cid)
            if s is not None and s["state"] not in ("done", "failed"):
                s["state"], s["result"] = "failed", "given up: too many roleplay actions waiting to be sent"
        others = [k for k in self.sent if k not in self.outbox]
        for cid in others[:max(0, len(others) - MENU_KEEP_SENT)]:
            del self.sent[cid]

    # -- 6.1 (F3): the roleplay outbox
    def _load_outbox(self):
        d = load_json_safe(self.outbox_path, {})
        items = d.get("items") if isinstance(d, dict) else None
        now = self.clock()
        n = 0
        for it in items if isinstance(items, list) else []:
            if not isinstance(it, dict) or not is_rp_action(it.get("action")) or not _CID_RE.match(str(it.get("cid") or "")):
                continue
            at = it.get("at") if isinstance(it.get("at"), (int, float)) and not isinstance(it.get("at"), bool) else 0.0
            if now - at > RP_OUTBOX_KEEP_S:
                continue                           # given up: too old
            if it.get("fp") != self.fp and not (self.ofp and it.get("ofp") == self.ofp):
                self._others.append(it)            # another driver's (signed in on this PC before): not under this token
                continue                           # (the same driver's older token, after a token reset: sent here)
            cid, label = it["cid"], _txt(it.get("label") or it["action"], 60)
            tries = max(0, min(_cint(it.get("tries")), 50))
            self.outbox[cid] = {"action": it["action"], "params": it.get("params") if isinstance(it.get("params"), dict) else {},
                                "label": label, "at": at, "tries": tries,
                                "next_at": now + RP_RESTART_DELAY_S + n * RP_RESEND_GAP_S}
            self.sent[cid] = {"label": label, "action": it["action"], "at": at, "state": "retry",
                              "result": "app closed before an answer: trying again", "id": None}
            n += 1
        self._others = self._others[-RP_OUTBOX_MAX:]
        with self.lock:
            self._trim()

    def _save_outbox(self):
        """The outbox on disk (net thread, or flush() at the end). Never the token: its fingerprint only.
        2026-12-20 (6.1 review): an action the website already took (queued / sent) is not written: after a restart
        the box queue may no longer hold its cid (it keeps the last RP_KEEP roleplay items of everybody), and a new
        item with that cid would be applied again (a second refuel or fine)."""
        if not self.outbox_path:
            self._dirty = False
            return
        with self.lock:
            mine = [{"cid": cid, "action": o["action"], "params": o["params"], "label": o["label"], "at": o["at"],
                     "tries": o["tries"], "fp": self.fp, "ofp": self.ofp}
                    for cid, o in self.outbox.items() if not o.get("taken")]
            self._dirty = False
        with self._file_lock:
            try:
                os.makedirs(os.path.dirname(self.outbox_path) or ".", exist_ok=True)
                save_json(self.outbox_path, {"items": self._others + mine, "saved": int(time.time())})
            except (OSError, TypeError, ValueError):
                self._dirty = True                 # tried again at the next change or at the end

    def flush(self):
        """run_live's end / restart_app: the outbox on disk if it changed."""
        if self._dirty:
            self._save_outbox()

    def _retry(self, cid, why, after=None):
        """A roleplay action got no final answer: \"retry\" with backoff (the same cid each time)."""
        now = self.clock()
        with self.lock:
            o = self.outbox.get(cid)
            if o is None:
                return
            o["tries"] += 1
            o["next_at"] = now + max(RP_RETRY_S[min(o["tries"], len(RP_RETRY_S)) - 1], after or 0)
            s = self.sent.get(cid)
            held = self.status == "bad_key"    # 6.1 r3: after a 401 nothing is re-sent (_resend_due): say so
            if s is not None:
                was = s["result"]
                s["state"], s["result"] = "retry", (RP_HELD_SIGNIN if held else _txt(f"{why}: trying again", 120))
                if o["tries"] == 1 or (held and was != RP_HELD_SIGNIN):     # r3 follow-up: a 401 on a re-send too
                    self.events.append(("wait", _txt(f"{s['label']}: {why}, " + ("held until you sign in again (F7 > "
                                                     "Settings)" if held else "the app sends it again by itself"), 160)))
            self._dirty = True
            self.version += 1
        self._save_outbox()

    def _resend_due(self):
        """Send the oldest roleplay action whose retry time has come. -> True when one went.
        2026-12-20 (6.1 r3): nothing while the website refuses this sign-in (status bad_key, a 401): every re-send would
        carry the refused token only to be refused again. The entries stay as they are (on disk too) and run out after
        RP_OUTBOX_KEEP_S; the next start sends them only under the sign-in that made them (the fingerprint rule), or
        a new token of the same driver (token_owner_fp, 6.1 r3 follow-up)."""
        now = self.clock()
        if self.status == "bad_key" or now < self.hold_until or now - self.resent_at < RP_RESEND_GAP_S:
            return False
        with self.lock:
            due = next(((cid, o) for cid, o in self.outbox.items() if o["next_at"] is not None and o["next_at"] <= now), None)
            if due is None:
                return False
            cid, o = due
            o["next_at"] = None
            s = self.sent.get(cid)
            if s is not None and s["state"] not in ("done", "failed"):
                s["state"] = "sending"
            self.version += 1
        self.resent_at = now
        self.send(cid, o["action"], o["params"])
        return True

    def _signin_refused(self):
        """2026-12-20 (6.1 r3, net thread): a 401: status bad_key (no polls, no re-sends), and the roleplay actions still
        waiting for a re-send say why they wait now (Pay history; RP keeps waiting on "retry")."""
        with self.lock:
            self.status, self.error = "bad_key", MENU_SIGNIN_REFUSED
            n = 0
            for cid in self.outbox:
                s = self.sent.get(cid)
                if s is not None and s["state"] == "retry":
                    n += s["result"] != RP_HELD_SIGNIN
                    s["result"] = RP_HELD_SIGNIN
            if n:                              # r3 follow-up: they said "the app sends it again by itself" before
                self.events.append(("wait", f"{n} roleplay action{'' if n == 1 else 's'} waiting: held until you "
                                    "sign in again (F7 > Settings)"))
            self.version += 1

    def snapshot(self):
        with self.lock:
            return {"version": self.version, "status": self.status, "error": self.error, "me": self.me,
                    "me_at": self.me_at, "actions": self.actions, "signed": self.signed,
                    "sent": [dict(v, cid=k) for k, v in reversed(self.sent.items())]}

    def pop_events(self):
        out = []
        with self.lock:
            while self.events:
                out.append(self.events.popleft())
        return out

    # -- network thread
    def _set(self, **kw):
        with self.lock:
            for k, v in kw.items():
                setattr(self, k, v)
            self.version += 1

    def _event(self, kind, text):
        with self.lock:
            self.events.append((kind, _txt(text, 160)))

    def busy(self):
        """An action of yours is on its way or waiting on the website: poll every 5 s (6.1: "retry" waits on this app)."""
        with self.lock:
            local = any(s["state"] in ("sending", "queued", "sent") for s in self.sent.values())
        pend = any(_dct(i).get("status") in ("queued", "sent") for i in (_dct(self.me).get("pending") or []))
        return local or pend

    def due(self):
        if not self.signed or self.status == "bad_key":
            return False
        now = self.clock()
        if self.open:
            return now >= self.next_at
        # closed: nothing at all, unless MenuMode asked for the slow bet-offer check (never faster than idle_s)
        return self.idle_s > 0 and now >= max(self.next_at, self.tried_at + self.idle_s)

    def _post(self, url, payload):
        """-> (status, JSON object or None, Retry-After seconds or None). The token only in this header."""
        # -- 6.2 shared --
        try:            # 2026-12-20 (6.2): raw UTF-8, so a crew text with accents stays inside the 2,048-byte action body
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:                     # a lone surrogate (Tk text): escaped, as before
            data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers={"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json",
                                              "X-EVO-Token": self._token})
        # -- 6.2 shared --
        try:
            with self.opener(req, timeout=MENU_TIMEOUT) as resp:
                status, raw, after = getattr(resp, "status", 200) or 200, resp.read(MENU_MAX_BYTES + 1), None
        except urllib.error.HTTPError as e:
            status, after = e.code, None
            try:
                after = _cint((e.headers or {}).get("Retry-After")) or None
                raw = e.read(2048)
            except Exception:
                raw = b""
        if len(raw) > MENU_MAX_BYTES:
            raise ValueError("too large")
        try:
            j = json.loads(raw.decode("utf-8")) if raw else None
        except (ValueError, UnicodeDecodeError):
            j = None
        return status, (j if isinstance(j, dict) else None), after

    def poll(self):
        now = self.clock()
        self.tried_at = now
        try:
            status, j, after = self._post(self.me_url, {"v": self.v})
        except Exception:                 # network, timeout, junk: never the exception text (it may hold the URL)
            self.fails += 1
            self.next_at = now + MENU_RETRY_S[min(self.fails, len(MENU_RETRY_S)) - 1]
            return self._set(status="offline", error="chilleddvs.com unreachable")
        if status == 200 and j and j.get("ok") is True:
            self.fails = 0
            if j.get("known") is not True:
                self.next_at = now + max(MENU_POLL_OPEN_S, min(MENU_POLL_MAX_S, _cint(j.get("next_poll_s")) or 300))
                return self._set(status="unknown", error="", me=None, v="", actions="unknown")
            if j.get("unchanged") is True and self.me:      # same data: keep it, take the new head (pending, actions)
                me = dict({k: v for k, v in self.me.items() if k not in ("actions", "pending")},
                          **{k: v for k, v in j.items() if k != "unchanged"})
            else:
                me = j
            v = j.get("v") if isinstance(j.get("v"), str) else ""
            self._set(status="ok", error="", me=me, me_at=now, v=v, actions="on" if j.get("actions") is True else "off")
            self._settle(j.get("pending"))
            wait = MENU_POLL_PENDING_S if self.busy() else max(MENU_POLL_OPEN_S, min(MENU_POLL_MAX_S, _cint(j.get("next_poll_s")) or MENU_POLL_OPEN_S))
            self.next_at = now + max(wait, MENU_POLL_GAP_S)
            return
        self.fails += 1
        if status == 401:
            self.next_at = now + 10 ** 9      # until the app restarts with a new token
            return self._signin_refused()     # 6.1 r3: the roleplay outbox holds too
        if status in (403, 404):
            self.next_at = now + MENU_POLL_MAX_S
            return self._set(status="off", error="the website does not take app sign-ins yet")
        if status == 429:
            self.next_at = now + max(MENU_POLL_GAP_S, min(60, after or MENU_POLL_GAP_S))
            return self._set(status=self.status if self.me else "slow", error="")
        self.next_at = now + MENU_RETRY_S[min(self.fails, len(MENU_RETRY_S)) - 1]
        return self._set(status="busy", error="the website is busy (not ready)" if status == 503 else f"website said {status}")

    def _settle(self, pending):
        """Match the website's list of your actions to the ones this app sent (by item id)."""
        by_id = {_cint(_dct(i).get("id")): _dct(i) for i in pending or [] if isinstance(i, dict)}
        with self.lock:
            for cid, s in self.sent.items():
                it = by_id.get(s.get("id")) if s.get("id") is not None else None
                if it and it.get("status") in ("done", "failed") and s["state"] not in ("done", "failed"):
                    s["state"], s["result"] = it["status"], _txt(it.get("result"), 120)
                    self.events.append(("ok" if it["status"] == "done" else "err",
                                        _txt(f"{s['label']}: {s['result'] or it['status']}", 160)))
                    if self.outbox.pop(cid, None) is not None:     # 6.1: final, out of the roleplay outbox
                        self._dirty = True
                elif it and it.get("status") in ("queued", "sent"):
                    s["state"] = it["status"]
            self.version += 1
        if self._dirty:
            self._save_outbox()

    def send(self, cid, action, params, attempt=0):
        """One action POST. A network failure is retried once with the same id (the website applies it once).
        6.1 (F3): a roleplay action is not given up on a transport failure: the outbox sends it again (RP_RETRY_S)."""
        rp = cid in self.outbox
        if rp and self._dirty:
            self._save_outbox()                # on disk before it leaves: a crash now still sends it after a start
        try:
            status, j, after = self._post(self.action_url, {"action": action, "params": params, "cid": cid})
        except Exception:
            if rp:
                return self._retry(cid, "no answer from chilleddvs.com")
            if attempt == 0:
                self.sleep(3)
                return self.send(cid, action, params, 1)
            return self._done(cid, "failed", "chilleddvs.com unreachable: check Pay history before you try again", "err")
        if rp:
            err = _txt((j or {}).get("error"), 120).lower()
            ok = status == 200 and j and j.get("ok") is True and isinstance(j.get("item"), dict)
            if status == 429:
                self.hold_until = self.clock() + max(RP_HOLD_429_S, after or 0)
                return self._retry(cid, "chilleddvs.com said slow down", after)
            if status in (408, 425) or status >= 500 or (status == 200 and not ok) \
                    or (status == 400 and any(k in err for k in RP_BUSY_400)):
                return self._retry(cid, "the career is busy" if status == 400 else "chilleddvs.com did not answer")
        if status == 200 and j and j.get("ok") is True and isinstance(j.get("item"), dict):
            it = j["item"]
            state = it.get("status") if it.get("status") in ("done", "failed", "queued", "sent") else "queued"
            with self.lock:
                if cid in self.sent:
                    self.sent[cid]["id"] = _cint(it.get("id"))
            self.actions = "on"
            if state in ("done", "failed"):
                self._done(cid, state, it.get("result") or state, "ok" if state == "done" else "err")
            else:
                self._done(cid, state, "waiting for the career server", "wait")
            self.next_at = min(self.next_at, max(self.clock(), self.tried_at + MENU_POLL_GAP_S))
            return
        if status == 401:                      # 6.1 (ZC-07): the zero-config words (no config.json to copy into)
            self._signin_refused()             # 6.1 r3: and the rest of the roleplay outbox holds (no re-sends)
            if rp:                             # 6.1 r3 follow-up (D8g): a roleplay action is held too, never lost:
                return self._retry(cid, "your sign-in was refused")    # the next sign-in of this driver sends it
            return self._done(cid, "failed", "your sign-in was refused: F7 > Settings > Sign in with Steam", "err")
        if status in (403, 404):
            self.actions = "off"
            if rp:                             # 6.1: a job or a refuel is no purchase: the website's own words
                return self._done(cid, "failed", _txt((j or {}).get("error"), 120)
                                  or "chilleddvs.com does not take roleplay actions now", "err")
            return self._done(cid, "failed", "buying in the app is not switched on yet: use chilleddvs.com/evo/me", "err")
        if status == 429:
            return self._done(cid, "failed", "slow down: wait a minute, then try again", "err")
        if status == 400 and j:
            return self._done(cid, "failed", _txt(j.get("error"), 120) or "refused", "err")
        if rp:                                 # 6.1: any other 4xx is the website's final no
            return self._done(cid, "failed", _txt((j or {}).get("error"), 120) or f"refused by chilleddvs.com ({status})", "err")
        return self._done(cid, "failed", "the website is busy: try again in a minute", "err")

    def _done(self, cid, state, result, kind):
        with self.lock:
            s = self.sent.get(cid)
            if s is not None:
                s["state"], s["result"] = state, _txt(result, 120)
                self.events.append((kind, _txt(f"{s['label']}: {s['result']}", 160)))
            o = self.outbox.get(cid)
            if o is not None:                  # 6.1 (F3): final -> out of the outbox; queued / sent: the website has it
                if state in ("done", "failed"):
                    del self.outbox[cid]
                else:
                    o["next_at"] = None
                    o["taken"] = True          # 2026-12-20 (6.1 review): off the disk, never sent again after a start
                self._dirty = True
            self.version += 1
        if self._dirty:
            self._save_outbox()

    def _loop(self):
        while True:
            try:
                try:
                    job = self.jobs.get_nowait()
                except queue.Empty:
                    job = None
                if job is not None:
                    self.send(*job)
                elif self._resend_due():       # 6.1 (F3): one roleplay action from the outbox
                    pass
                elif self.due():
                    self.poll()
            except Exception:             # never let the thread die; never hammer the website either
                self.next_at = self.clock() + MENU_RETRY_S[-1]
            self._wake.wait(0.5)
            self._wake.clear()


def _user32():
    """user32 with argtypes of its own (64-bit window handles), apart from ctypes.windll.user32 the rest uses."""
    u = ctypes.WinDLL("user32", use_last_error=True)
    for name, res, args in (("GetForegroundWindow", _wt.HWND, []), ("SetForegroundWindow", _wt.BOOL, [_wt.HWND]),
                            ("BringWindowToTop", _wt.BOOL, [_wt.HWND]), ("IsWindow", _wt.BOOL, [_wt.HWND]),
                            ("GetWindowThreadProcessId", _wt.DWORD, [_wt.HWND, ctypes.POINTER(_wt.DWORD)]),
                            ("AttachThreadInput", _wt.BOOL, [_wt.DWORD, _wt.DWORD, _wt.BOOL]),
                            ("GetParent", _wt.HWND, [_wt.HWND]), ("GetAsyncKeyState", ctypes.c_short, [ctypes.c_int]),
                            ("RegisterHotKey", _wt.BOOL, [_wt.HWND, ctypes.c_int, _wt.UINT, _wt.UINT]),
                            ("UnregisterHotKey", _wt.BOOL, [_wt.HWND, ctypes.c_int]),
                            ("GetMessageW", _wt.BOOL, [ctypes.POINTER(_wt.MSG), _wt.HWND, _wt.UINT, _wt.UINT]),
                            ("GetWindowLongW", ctypes.c_long, [_wt.HWND, ctypes.c_int]),
                            ("SetWindowLongW", ctypes.c_long, [_wt.HWND, ctypes.c_int, ctypes.c_long]),
                            ("SetLayeredWindowAttributes", _wt.BOOL, [_wt.HWND, _wt.DWORD, _wt.BYTE, _wt.DWORD])):
        f = getattr(u, name)
        f.restype, f.argtypes = res, args
    return u


_U32 = {}


def _u32():
    if "u" not in _U32:
        _U32["u"] = _user32()
    return _U32["u"]


def _key_is_down(vk):
    try:
        return bool(_u32().GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


class MenuHotkey:
    """The menu key, also while EVO has focus: RegisterHotKey(MOD_NOREPEAT) on its own thread (EVO then never sees
    that key), else GetAsyncKeyState polling (another program owns the key). pressed() is True once per press."""
    HOTKEY_ID = 0x4537

    def __init__(self, key="F7"):
        self.vk = VK_CODES.get(str(key).upper(), VK_CODES["F7"])
        self.q = queue.Queue()
        self.mode, self._down = "starting", False
        threading.Thread(target=self._run, daemon=True, name="menu-hotkey").start()

    def _run(self):
        try:
            u = _user32()                 # this thread's own copy: GetMessageW blocks here only
            if not u.RegisterHotKey(None, self.HOTKEY_ID, 0x4000, self.vk):     # MOD_NOREPEAT
                self.mode = "poll"
                return
            self.mode = "hotkey"
            msg = _wt.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312:                                       # WM_HOTKEY
                    self.q.put(time.time())
            u.UnregisterHotKey(None, self.HOTKEY_ID)
        except Exception:
            self.mode = "poll"

    def pressed(self):
        hit = False
        while True:
            try:
                self.q.get_nowait()
                hit = True
            except queue.Empty:
                break
        if self.mode == "poll":
            down = _key_is_down(self.vk)
            if down and not self._down:
                # 6.1 (2026-12-20): Ctrl + the menu key is the roleplay minimap's 2D / 3D switch (evo_rp_app); the
                # hotkey above only fires without Ctrl, so polling skips a press made with Ctrl held too
                hit = hit or not _key_is_down(0x11)                             # VK_CONTROL
            self._down = down
        return hit


def _frame_hwnd(win):
    try:
        return int(win.wm_frame(), 16) or win.winfo_id()
    except Exception:
        return 0


def take_focus(hwnd):
    """Bring our window to the front with the keyboard (EVO had it). -> the window that had it, or 0."""
    try:
        u = _u32()
        prev = u.GetForegroundWindow() or 0
        if not hwnd or prev == hwnd:
            return prev
        if not u.SetForegroundWindow(hwnd) or u.GetForegroundWindow() != hwnd:
            me = ctypes.windll.kernel32.GetCurrentThreadId()
            them = u.GetWindowThreadProcessId(prev, None) if prev else 0
            if them and them != me and u.AttachThreadInput(me, them, True):
                try:
                    u.BringWindowToTop(hwnd)
                    u.SetForegroundWindow(hwnd)
                finally:
                    u.AttachThreadInput(me, them, False)
        return prev
    except Exception:
        return 0


def give_focus(prev):
    try:
        if prev and _u32().IsWindow(prev):
            _u32().SetForegroundWindow(prev)
    except Exception:
        pass


def _click_through(win, alpha=235):
    try:
        u = _u32()
        hwnd = _frame_hwnd(win)
        ex = u.GetWindowLongW(hwnd, -20)
        u.SetWindowLongW(hwnd, -20, ex | 0x80000 | 0x20)       # WS_EX_LAYERED | WS_EX_TRANSPARENT
        u.SetLayeredWindowAttributes(hwnd, 0, alpha, 0x2)
    except Exception:
        pass


APP_LINK_TTL_S = 600                     # the website keeps a link code 10 minutes (6.1: + 30 s, for the last poll)
APP_LINK_EVERY_S = 4.0
APP_LINK_GRACE_S = 60.0                  # 6.1 (LINK-5): after an answer was lost, ask again this long (also past the
                                         # 10 minutes): the website hands a confirmed token out again for ~60 s


class AppLink:
    """F7 > Settings > Sign in with Steam (6.0, zero config): a random code, the browser at /evo/link#<code> (the # part
    never reaches a server log) and a quiet POST /api/evo-app/link {code} every 4 s until the website hands over this
    driver's token (the one /evo/me shows), at most 10 minutes. The token goes to SIGNIN_FILE only: never on screen,
    in the console or in an error text. done -> MenuMode restarts the app once, signed in."""

    def __init__(self, c, opener=None, clock=time.time, browser=None, sleep=time.sleep, path=None):
        base = site_base(c)
        self.url, self.page = base + "/api/evo-app/link", base + "/evo/link"
        self.opener, self.clock, self.sleep, self.path = opener or urllib.request.urlopen, clock, sleep, path
        self.browser = browser
        self.code, self.state, self.error, self.name, self.started = "", "idle", "", "", 0.0   # idle waiting done failed
        self.lock = threading.Lock()
        self.last_try, self.grace_until = False, 0.0     # 6.1 (LINK-5): the poll after the TTL; a lost answer's grace

    def __repr__(self):
        return f"<AppLink {self.state}>"

    @property
    def check(self):
        """The 8 characters the player types on the /evo/link page ("ABCD-1234"; 6.1, LINK-1: the page asks for them)."""
        return (self.code[:4] + "-" + self.code[4:8]).upper() if self.code else ""

    def _open_page(self):
        try:
            (self.browser or __import__("webbrowser").open)(self.page + "#" + self.code)
        except Exception:
            pass

    def start(self, thread=True):
        if self.state == "waiting":            # the page again (closed by mistake): same code
            self._open_page()
            return self
        if not token_url_ok(self.url):
            self.state, self.error = "failed", "sign-in needs https"
            return self
        self.code, self.state, self.error, self.started = os.urandom(16).hex(), "waiting", "", self.clock()
        self.last_try, self.grace_until = False, 0.0
        self._open_page()
        if thread:
            threading.Thread(target=self._loop, daemon=True, name="app-link").start()
        return self

    def _loop(self):
        while self.state == "waiting":
            wait = self.step()
            self.sleep(wait)

    def _lost(self, now):
        """An ask got no usable answer (maybe the token was in it): ask again for a minute, at most 90 s past the TTL."""
        self.grace_until = min(now + APP_LINK_GRACE_S, self.started + APP_LINK_TTL_S + APP_LINK_GRACE_S + 30)

    def step(self):
        """One ask -> seconds to the next one. 6.1 (LINK-5): past the 10 minutes it asks once more (a Link pressed in
        the last seconds is still fetched), and for APP_LINK_GRACE_S after an answer that never arrived."""
        now = self.clock()
        if now - self.started > APP_LINK_TTL_S and now > self.grace_until:
            if self.last_try:
                self.state, self.error = "failed", "the sign-in ran out (10 minutes): press Sign in with Steam again"
                return 0
            self.last_try = True
        req = urllib.request.Request(self.url, data=json.dumps({"code": self.code}).encode("ascii"), method="POST",
                                     headers={"User-Agent": UA, "Accept": "application/json",
                                              "Content-Type": "application/json"})
        try:
            with self.opener(req, timeout=10) as resp:
                raw = resp.read(4096)
            j = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                return 30.0
            if e.code == 404:
                self.state, self.error = "failed", "chilleddvs.com does not take app sign-ins yet"
                return 0
            self._lost(now)
            return APP_LINK_EVERY_S * 2
        except Exception:                      # offline, junk, an answer lost on the way: try again, never the text
            self._lost(now)
            return APP_LINK_EVERY_S * 2
        if not isinstance(j, dict) or j.get("ok") is not True:
            self._lost(now)
            return APP_LINK_EVERY_S * 2
        if j.get("state") == "done":
            tok = str(j.get("token") or "").strip()
            if not tok or len(tok) > DRAG_TOKEN_MAX or not tok.isprintable():
                self.state, self.error = "failed", "the website sent no usable sign-in: try again"
                return 0
            try:
                save_signin(tok, j.get("name") or "", self.path)
            except OSError:
                self.state, self.error = "failed", "could not save the sign-in on this PC"
                return 0
            self.name, self.state = _txt(j.get("name") or "", 40), "done"
            return 0
        return APP_LINK_EVERY_S


# ---- 2026-12-20 (6.1, ZC-04 / ZC-10): one copy at a time, and nothing unsaved when it ends
APP_MUTEX = "Local\\ChilledDVS-EVO-App"   # one running copy per Windows session (two copies charged every refuel twice)
APP_MUTEX_WAIT_S = 10.0                    # a restarted copy waits this long for the old one to end
RESTART_ENV = "EVO_APP_RESTARTED"          # set for the copy restart_app starts
_INSTANCE = {}                             # "h": the mutex handle this copy holds
_EXIT_HOOKS = []                           # what must be saved before the app ends (roleplay state, the outbox)
_CLOSING = threading.Event()               # the console window is being closed: the game loop saves and ends
_CLOSED = threading.Event()                # ... it did


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype, k.CreateMutexW.argtypes = _wt.HANDLE, [ctypes.c_void_p, _wt.BOOL, _wt.LPCWSTR]
    k.WaitForSingleObject.restype, k.WaitForSingleObject.argtypes = _wt.DWORD, [_wt.HANDLE, _wt.DWORD]
    k.ReleaseMutex.restype, k.ReleaseMutex.argtypes = _wt.BOOL, [_wt.HANDLE]
    k.CloseHandle.restype, k.CloseHandle.argtypes = _wt.BOOL, [_wt.HANDLE]
    return k


def single_instance(name=APP_MUTEX, wait_s=0.0):
    """Take the app's named mutex. -> True (this copy runs) or False (another copy holds it for wait_s seconds).
    Windows hands it on when the holder ends, also by os._exit or a crash (abandoned = ours)."""
    try:
        k = _kernel32()
        h = k.CreateMutexW(None, False, name)
        if not h:
            return True                        # cannot tell: never block a start on a Windows quirk
        r = k.WaitForSingleObject(h, int(max(0.0, wait_s) * 1000))
        if r in (0, 0x80):                     # WAIT_OBJECT_0, WAIT_ABANDONED
            _INSTANCE["h"], _INSTANCE["k"] = h, k
            return True
        k.CloseHandle(h)
        return False
    except Exception:
        return True


def release_instance():
    """Let the mutex go now (restart_app: the new copy may take it at once)."""
    h, k = _INSTANCE.pop("h", None), _INSTANCE.pop("k", None)
    if h and k is not None:
        try:
            k.ReleaseMutex(h)
            k.CloseHandle(h)
        except Exception:
            pass


def on_exit(fn):
    """Run fn (no arguments) once before the app ends: restart_app, the end of run_live, closing the window."""
    if callable(fn):
        _EXIT_HOOKS.append(fn)
    return fn


def run_exit_hooks():
    while _EXIT_HOOKS:
        fn = _EXIT_HOOKS.pop()
        try:
            fn()
        except Exception as e:                 # one failed save must not stop the others
            _say(f"\n  could not save before closing: {e!r}")


def hold_window(seconds=10.0, kbhit=None, getch=None, sleep=time.sleep, clock=time.time):
    """Keep the console open so a last message can be read: until Enter or `seconds`."""
    try:
        import msvcrt
        kbhit, getch = kbhit or msvcrt.kbhit, getch or msvcrt.getwch
    except ImportError:
        kbhit = kbhit or (lambda: False)
    end = clock() + seconds
    while clock() < end:
        if kbhit() and getch() in ("\r", "\n"):
            return
        sleep(0.1)


def _console_event(kind, wait_s=4.0):
    """The console control handler (on a thread of its own): closing the console window (CTRL_CLOSE_EVENT) ->
    _CLOSING for the game loop, then wait (at most wait_s) until it saved. -> False: the next handler decides (Ctrl-C /
    Ctrl-Break stay Python's KeyboardInterrupt).
    2026-12-20 (6.1 r3, corrected): Windows does not call a console handler for CTRL_LOGOFF_EVENT / CTRL_SHUTDOWN_EVENT
    in a process that loaded user32 / gdi32, and this app loads both (its ctypes window calls, Tk for the HUD bar and
    the menu), so logging off and shutting down never come here: they come to a top-level window as
    WM_QUERYENDSESSION / WM_ENDSESSION (watch_session_end). The two kinds stay below: harmless when they never come."""
    if kind in (2, 5, 6):                      # CTRL_CLOSE_EVENT (+ CTRL_LOGOFF_EVENT, CTRL_SHUTDOWN_EVENT: see above)
        _CLOSING.set()
        _CLOSED.wait(wait_s)
    return False


def watch_console_close():
    """Closing the console window gives a process ~5 s: the game loop sees _CLOSING, saves and sets _CLOSED; the
    handler waits for that (at most 4 s). Logging off / shutting down: watch_session_end (6.1 r3). -> True when the
    handler is set."""
    try:
        proto = ctypes.WINFUNCTYPE(_wt.BOOL, _wt.DWORD)
        cb = _INSTANCE["close_cb"] = proto(lambda kind: _console_event(kind))   # kept: Windows calls it later
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.SetConsoleCtrlHandler.restype, k.SetConsoleCtrlHandler.argtypes = _wt.BOOL, [proto, _wt.BOOL]
        return bool(k.SetConsoleCtrlHandler(cb, True))
    except Exception:
        return False


# 2026-12-20 (6.1 r3): logging off or shutting down reaches this app only through top-level windows (WM_QUERYENDSESSION,
# then WM_ENDSESSION), not through the console handler (see _console_event). Microsoft's documented way for a console
# program: a hidden window (CreateWindowEx, dwExStyle 0). Ours lives on a thread with its own message loop and turns
# WM_ENDSESSION into the same _CLOSING / _CLOSED handshake as closing the console window. Tk's windows are not touched,
# and the app never blocks or delays the end of a session beyond that save (at most 4 s).
WM_QUERYENDSESSION, WM_ENDSESSION = 0x0011, 0x0016
SESSION_CLASS = "ChilledDVS-EVO-App-session"


def _session_message(msg, wparam, wait_s=4.0):
    """The hidden session window's own answer to msg, or None (not ours: DefWindowProcW answers).
    WM_QUERYENDSESSION -> 1 (yes, end it). WM_ENDSESSION with wparam set (the session really ends; 0 = it was called
    off) -> _CLOSING for the game loop, wait at most wait_s until it saved (_CLOSED) -> 0."""
    if msg == WM_QUERYENDSESSION:
        return 1
    if msg == WM_ENDSESSION:
        if wparam:
            _CLOSING.set()
            _CLOSED.wait(wait_s)
        return 0
    return None


def _session_window(box, ready):
    """(its own thread) Make the hidden window, then pump its messages for the life of the app."""
    try:
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        lresult = ctypes.c_ssize_t
        proto = ctypes.WINFUNCTYPE(lresult, _wt.HWND, _wt.UINT, _wt.WPARAM, _wt.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", _wt.UINT), ("lpfnWndProc", proto), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", _wt.HINSTANCE), ("hIcon", _wt.HICON),
                        ("hCursor", _wt.HANDLE), ("hbrBackground", _wt.HBRUSH), ("lpszMenuName", _wt.LPCWSTR),
                        ("lpszClassName", _wt.LPCWSTR)]
        u.DefWindowProcW.restype, u.DefWindowProcW.argtypes = lresult, [_wt.HWND, _wt.UINT, _wt.WPARAM, _wt.LPARAM]
        u.RegisterClassW.restype, u.RegisterClassW.argtypes = _wt.ATOM, [ctypes.POINTER(WNDCLASSW)]
        u.CreateWindowExW.restype = _wt.HWND
        u.CreateWindowExW.argtypes = [_wt.DWORD, _wt.LPCWSTR, _wt.LPCWSTR, _wt.DWORD, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, _wt.HWND, _wt.HMENU, _wt.HINSTANCE, _wt.LPVOID]
        u.GetMessageW.restype, u.GetMessageW.argtypes = _wt.BOOL, [ctypes.POINTER(_wt.MSG), _wt.HWND, _wt.UINT, _wt.UINT]
        u.TranslateMessage.restype, u.TranslateMessage.argtypes = _wt.BOOL, [ctypes.POINTER(_wt.MSG)]
        u.DispatchMessageW.restype, u.DispatchMessageW.argtypes = lresult, [ctypes.POINTER(_wt.MSG)]
        k.GetModuleHandleW.restype, k.GetModuleHandleW.argtypes = _wt.HMODULE, [_wt.LPCWSTR]

        def proc(hwnd, msg, wp, lp):
            try:
                r = _session_message(msg, wp)
            except Exception:                  # never let an error escape into Windows
                r = None
            return r if r is not None else u.DefWindowProcW(hwnd, msg, wp, lp)
        cb = box["cb"] = proto(proc)           # kept for the life of the process: the class points at it
        hinst = k.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=cb, hInstance=hinst, lpszClassName=SESSION_CLASS)
        if not u.RegisterClassW(ctypes.byref(wc)):
            return                             # (also: registered before in this process; watch_session_end runs once)
        hwnd = u.CreateWindowExW(0, SESSION_CLASS, "ChilledDVS EVO session", 0, 0, 0, 0, 0, None, None, hinst, None)
        if not hwnd:
            return
        box["hwnd"] = hwnd
    except Exception:
        return
    finally:
        ready.set()
    msg = _wt.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(msg))
        u.DispatchMessageW(ctypes.byref(msg))


def watch_session_end(wait_s=2.0):
    """Live mode (start_live): the hidden session window (once per process). -> its HWND, or 0 when it could not be
    made (then nothing else changes: closing the console window still saves)."""
    if "session" not in _INSTANCE:
        box, ready = {}, threading.Event()
        _INSTANCE["session"] = box
        threading.Thread(target=_session_window, args=(box, ready), daemon=True, name="session-end").start()
        ready.wait(wait_s)
    return _INSTANCE["session"].get("hwnd") or 0


def restart_app(popen=None, hold=None, exit_=None):
    """Start this app again (same arguments) and end this one: after Sign in with Steam / Sign out / Roleplay on-off.
    6.1 (ZC-10): saves first (roleplay state, the roleplay outbox); a copy that cannot start keeps this window open
    with its message (10 s or Enter). (ZC-04): lets the mutex go; the new copy waits for it up to 10 s."""
    import subprocess
    run_exit_hooks()
    args = sys.argv[1:]
    cmd = [sys.executable] + (args if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])] + args)
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")   # a fresh one-file unpack, not this one's
    env[RESTART_ENV] = "1"
    release_instance()
    try:
        (popen or subprocess.Popen)(cmd, cwd=HERE, env=env, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    except OSError as e:
        _say(f"\n  could not restart by itself ({type(e).__name__}): start the app again. "
             "(This window closes in 10 s, or press Enter.)")
        (hold or hold_window)(10.0)
    (exit_ or os._exit)(0)


class MenuMode:
    """Glue for run_live: tick() every loop reads the menu key and the speed, opens / closes the menu or the small
    card, and redraws when new data arrived. ui: a factory (mode -> object with open/close/render/peek...), so the
    tests run without Tk."""

    def __init__(self, c, career, net=None, hotkey=None, ui=None, clock=time.time, demo=False, menu2=None):
        self.c, self.career, self.clock, self.demo = menu_defaults(c), career, clock, demo
        # 2026-12-20 (6.2, C-4): evo_menu2 draws Challenges, Crew v2 and You. None = import it the first time a screen
        # needs it; False = none. Missing or broken = the 6.1 pages.
        self._menu2, self._m2_said, self._sec62, self._next62 = menu2, set(), None, None
        self._t62 = self._real_full = None     # what the 6.2 toast watchers saw last (None = the baseline is next)
        self.key = str(c.get("menu_key") or "F7").upper()
        if self.key not in VK_CODES:
            self.key = "F7"
        self.net = net if net is not None else MenuNet(c["menu_url"], c["menu_action_url"], c.get("drag_token", ""), clock=clock).start()
        self.hotkey = hotkey if hotkey is not None else MenuHotkey(self.key)
        self.ui_factory, self.ui = ui, None
        self.state = "closed"                  # closed | menu | peek
        self.nav = MenuNav()
        self.moving_since = None
        self.seen, self.drawn_at = None, 0.0
        self.toast = None                      # (kind, text, until)
        self.warned = set()
        self._esc = False
        self._data, self._data_key = None, None
        self.alerts = c.get("menu_offer_alerts", True) is not False   # 5.1: bet offers for you, also while closed
        self.offers_seen, self._offer_ver = set(), None
        self.rp = None                         # 6.0: evo_rp_app's Roleplay pages while roleplay is on (else None)
        self.rp_mode = None                    # 6.1: evo_rp_app's RPMode (run_live): the small card keeps off its overlay
        self.peek_at = 0.0                     # 6.1: when the small card's spot was last checked
        self.link = AppLink(self.c)            # 6.0: Sign in with Steam (zero config)
        self.restart_at = None
        self.restart = restart_app
        self.start = None                      # -- first day -- evo_appstart's AppStart (run_live sets it)

    def sign_in(self):
        """Settings > Sign in with Steam: the browser opens, the app waits for the website (6.1, LINK-1: the player
        types the app's check code on that page; nothing to copy or paste)."""
        if self.demo:
            return
        self.link.start()
        _say(f"\n  [menu] Sign in with Steam: finish it in your browser and type this code on the page: {self.link.check}")
        self.redraw(force=True)

    def sign_out(self):
        """Settings > Sign out: forget this PC's sign-in, restart signed out. 6.1 (ZC-03 / LINK-4): a drag_token in an
        old config.json is switched off for this Windows user too (config.json is never rewritten), and the toast says
        so; when that cannot be saved, nothing restarts and the toast says what to do."""
        if self.demo:
            return
        forget_signin()
        now = self.clock()
        if read_signin():
            self.toast = ("err", "Could not sign out: this PC's sign-in file could not be deleted", now + MENU_TOAST_S * 2)
            return self.redraw(force=True)
        fp = self.c.get("config_token_fp") or ""
        if fp and not self.c.get("config_token_off"):
            if not switch_off_config_token(fp):
                self.toast = ("err", "Could not sign out: delete \"drag_token\" from config.json next to the app, then "
                              "restart it", now + MENU_TOAST_S * 3)
                return self.redraw(force=True)
            self.restart_at = now + 2.5
            # 2026-12-20 (6.1 r3): the switch-off sits in APP_HOME (%LOCALAPPDATA%): it holds for this Windows user,
            # while config.json next to the app is shared, so another Windows user on the PC still signs in with it
            self.toast = ("info", "Signed out. The drag_token in config.json is ignored for this Windows user: the app "
                          "restarts", now + 3)
            _say("\n  [menu] signed out: the drag_token in config.json is ignored for this Windows user from now on "
                 "(other Windows users on this PC still use it; Sign in with Steam signs in again)")
            return self.redraw(force=True)
        self.restart_at = now + 1.0
        self.toast = ("info", "Signed out: the app restarts", now + 3)
        self.redraw(force=True)

    def set_roleplay(self, on):
        """Settings > Roleplay on/off (menu_settings.json "roleplay_off"), then a restart (the module loads at start)."""
        if self.demo:
            return
        cur = read_menu_settings()
        cur["roleplay_off"] = not on
        for k in ("share_drive", "realism_rules", "event_positions"):     # 2026-12-20 (6.2): the 6.1 switch means
            cur.pop(k, None)                                              # all of them again (settings62)
        if not write_menu_settings(cur):       # 6.1 (ZC-06): say it, never a silent no
            self.toast = ("err", "Could not save the setting: roleplay stays " + ("off" if on else "on"),
                          self.clock() + MENU_TOAST_S * 2)
            return self.redraw(force=True)
        self.restart_at = self.clock() + 1.0
        self.toast = ("info", f"Roleplay {'on' if on else 'off'}: the app restarts", self.clock() + 3)
        self.redraw(force=True)

    def _link_tick(self, now):
        if self.link.state == "done" and self.restart_at is None:
            self.link.state = "used"
            who = f" as {self.link.name}" if self.link.name else ""
            _say(f"\n  [menu] signed in{who}: the app restarts once")
            self.toast = ("ok", f"Signed in{who}: the app restarts once", now + 3)
            self.restart_at = now + 2.0
            self.redraw(force=True)
        elif self.link.state == "failed" and self.link.error:
            self.toast = ("err", self.link.error, now + MENU_TOAST_S * 2)
            self.link.error = ""
            self.redraw(force=True)
        if self.restart_at is not None and now >= self.restart_at:
            self.restart_at = None
            self.restart()

    # -- data
    def data(self):
        cv = self.career.net.snapshot() if self.career is not None else (0, None, 0.0, "", "")
        ns = self.net.snapshot()
        key = (cv[0], ns["version"])
        if key != self._data_key:
            self._data_key = key
            self._data = menu_data(cv[1], ns["me"], self.clock(), token=self.net.signed, menu2=self.menu2())
            self._data["net"] = ns
            self._data["card_status"] = cv[3]
            self._data["settings"] = set62(self.c)          # 2026-12-20 (6.2): F7 > Settings for evo_menu2 (You)
        return self._data

    def versions(self):
        cv = self.career.net.snapshot()[0] if self.career is not None else 0
        return cv, self.net.snapshot()["version"]

    def active(self):
        return self.state != "closed"

    # -- the loop
    def tick(self, now, kmh):
        moving = kmh > MENU_PARK_KMH
        self.moving_since = (self.moving_since or now) if moving else None
        if self.hotkey.pressed():
            self.toggle(moving)
        if self.state == "menu" and moving and now - self.moving_since >= MENU_PARK_CLOSE_S:
            self.close(peek=True)
        if self.state == "menu":
            self._esc_poll()
        for kind, text in self.net.pop_events():
            _say(f"\n  [menu] {text}")
            self.toast = (kind, text, now + MENU_TOAST_S * (2 if kind == "err" else 1))
            self.redraw(force=True)
        self._idle_poll()
        self._offer_alerts(now)
        self._toasts62(now)                    # 2026-12-20 (6.2): the one toast queue
        self._story_tick(now)                  # -- story --
        self._still_waiting(now)
        self._link_tick(now)
        if self.toast and now >= self.toast[2]:
            self.toast = None
            self.redraw(force=True)
        if self.state != "closed" and self.versions() != self.seen and now - self.drawn_at >= MENU_UI_S:
            self.redraw()
        if self.state == "peek" and now - self.peek_at >= MENU_PEEK_PLACE_S:   # 6.1: the roleplay overlay can move
            self.peek_at = now
            place = getattr(self.ui, "place_peek", None)
            if callable(place):
                place()

    def rp_rect(self):
        """6.1: the roleplay overlay's (x, y, w, h) on the screen, or None (no roleplay, hidden, or an older module)."""
        rp = self.rp_mode if self.rp_mode is not None else getattr(self.rp, "rp", None)
        fn = getattr(rp, "hud_rect", None)
        if not callable(fn):
            return None
        try:
            return _rect4(fn())
        except Exception:
            return None

    # -- 6.2 shared --
    def menu2(self):
        """evo_menu2 (C-4) or None. Imported once, the first time it is needed; missing or broken = the 6.1 pages."""
        if self._menu2 is None:
            try:
                import evo_menu2
                self._menu2 = evo_menu2
            except Exception as e:
                self._menu2 = False
                _say(f"\n  [menu] the 6.2 pages are off: {e!r}")
        return self._menu2 or None

    def m2(self, name, *args, default=None):
        """One evo_menu2 call: its answer, or default when the module or the function is missing or raises (said once)."""
        mod = self.menu2()
        fn = getattr(mod, name, None) if mod is not None else None
        if not callable(fn):
            return default
        try:
            return fn(*args)
        except Exception as e:
            if name not in self._m2_said:
                self._m2_said.add(name)
                _say(f"\n  [menu] 6.2 {name}: {e!r}")
            return default

    def sections62(self, base):
        """menu_sections() with evo_menu2's sections and labels (cached per data version)."""
        if self.menu2() is None:
            return base
        d = self.data()
        key = (base, self._data_key)
        if self._sec62 is None or self._sec62[0] != key:
            self._sec62 = (key, menu_sections62(base, self.m2("sections", d, default=()), self.m2("labels", d, default={}), d))
        return self._sec62[1]

    def label62(self, scr):
        """evo_menu2's name for a screen ({"contracts": "Challenges"} while C2 is live), else None."""
        v = self.m2("labels", self.data(), default={}) if self.menu2() is not None else None
        v = v.get(scr) if isinstance(v, dict) else None
        return _txt(v, 30) if isinstance(v, str) and v.strip() else None

    def owns62(self, scr):
        """The evo_menu2 screen id ("contracts", "crew", "you:realism", ...) when evo_menu2 draws this screen, else None."""
        if self.menu2() is None:
            return None
        sid = "you:" + (self.nav.tab.get("you") or "realism") if scr == "you" else scr
        return sid if self.m2("owns", sid, self.data(), default=False) is True else None

    def me_car(self):
        """me.car of the position answers (evo_rp_app keeps it), normalized; None without roleplay, before the first
        answer, or older than ME_CAR_FRESH_S."""
        rp = self.rp_mode if self.rp_mode is not None else getattr(self.rp, "rp", None)
        core = getattr(rp, "core", None)
        # 2026-12-20 (6.2 review): only evo_rp_app's own core.car, which it keeps only while Share my drive is on (P2
        # 5.7: hidden with Share off). No fallback to the raw last answer (server_me): that bypassed the Share switch.
        if core is None or getattr(core, "share", True) is False:
            return None
        car = getattr(core, "car", None)
        t, clock = getattr(core, "car_t", None), getattr(core, "clock", None)
        try:
            if isinstance(t, (int, float)) and t > 0 and callable(clock) and clock() - t > ME_CAR_FRESH_S:
                return None
        except Exception:
            pass
        return norm_me_car(car)

    def hud_next62(self):
        """For CareerView.hud(more=...): {"live": RPMode.live_pill(), "items": evo_menu2.next_items(), "events"}, or
        None while there is nothing of 6.2 (the HUD's Next is then exactly 6.1's)."""
        live = None
        fn = getattr(self.rp_mode, "live_pill", None)
        if callable(fn):
            try:
                live = fn()
            except Exception:
                live = None
        items, events = [], set62(self.c)["events"]
        if getattr(self.net, "signed", False) and self.menu2() is not None:
            now = self.clock()
            if self._next62 is None or self._next62[0] != self._data_key or now - self._next62[1] >= NEXT62_EVERY_S:
                v = self._next_items62(self.data(), now, events)
                self._next62 = (self._data_key, now, list(v)[:12] if isinstance(v, (list, tuple)) else [])
            items = self._next62[2]
        if live is None and not items:
            return None
        return {"live": live, "items": items, "events": events}

    def _next_items62(self, d, now, events):
        """evo_menu2.next_items(data, now, events=, here=): here = (x, z) of this app's own position (item 6, public
        near me; it never leaves the app). A next_items(data, now) without the extras is called without them."""
        fn = getattr(self.menu2(), "next_items", None)
        if not callable(fn):
            return []
        core = getattr(self.rp_mode if self.rp_mode is not None else getattr(self.rp, "rp", None), "core", None)
        s = getattr(core, "sample", None) if getattr(core, "live", False) else None
        here = None
        if isinstance(s, dict) and all(isinstance(s.get(k), (int, float)) and not isinstance(s.get(k), bool) for k in ("x", "z")):
            here = (float(s["x"]), float(s["z"]))
        try:
            try:
                return fn(d, now, events=events, here=here)
            except TypeError:
                return fn(d, now)
        except Exception as e:
            if "next_items" not in self._m2_said:
                self._m2_said.add("next_items")
                _say(f"\n  [menu] 6.2 next_items: {e!r}")
            return []

    def rental_last(self):
        """The newest private "Rental" row ({at, name, money}) for the DAY PASS flash, or None."""
        try:
            return self.data().get("rental_last") if getattr(self.net, "signed", False) else None
        except Exception:
            return None

    def _toasts62(self, now):
        """The 6.2 toasts of the menu's data into the one queue: evo_menu2.toasts(old, new, now) on each new answer,
        "Today's realism bonus is complete" (P2 11.1) and the borrowed-car toast (CARS 4.1 as P2 5.7 amends it). The
        first data after the start is only the baseline: nothing that happened before shows as new."""
        if not getattr(self.net, "signed", False):
            return
        try:
            d = self.data()
            day = time.strftime("%Y-%m-%d", time.localtime(now))
        except Exception:
            return
        if d is not self._t62:
            old, self._t62 = self._t62, d
            if old is not None and self.menu2() is not None:
                new = self.m2("toasts", old, d, now, default=[])
                for t in list(new)[:10] if isinstance(new, (list, tuple)) else []:
                    if isinstance(t, (list, tuple)) and len(t) == 3:
                        TOASTS.push(t[0], t[1], t[2])
        rp = self.rp_mode if self.rp_mode is not None else getattr(self.rp, "rp", None)
        real = getattr(getattr(rp, "core", None), "real", None)
        full = isinstance(real, dict) and real.get("full") is True
        if full and self._real_full is False:
            TOASTS.push("realism", "Today's realism bonus is complete", f"pg:real:full:{day}")
        self._real_full = full if isinstance(real, dict) else self._real_full
        car = self.me_car()
        if car and car["state"] == "borrowed" and _dct(d.get("rent")).get("on"):
            tag = re.sub(r"[^A-Za-z0-9_.\-]", "_", car["id"] or car["name"])[:60] or "car"
            if car["starter_free"]:
                text = say62(d.get("texts"), "toast_borrowed_starter", name=car["name"])
            elif car["rent"] is not None and car["price"] is not None:
                text = say62(d.get("texts"), "toast_borrowed", name=car["name"], rent=f"{car['rent']:,}",
                             price=f"{car['price']:,}")
            else:
                text = ""
            if text:
                TOASTS.push("realism", text, f"car:borrowed:{tag}:{day}")

    # -- story --
    def story_voice(self):
        return getattr(self.rp_mode if self.rp_mode is not None else getattr(self.rp, "rp", None), "voice", None)

    def story_calls(self):
        """evo_story.Calls, made the first time a story shows; its heard list sits in the app's own folder."""
        if getattr(self, "_calls", None) is None:
            self._calls = story_mod().Calls(None if self.demo else os.path.join(APP_HOME, "story_calls.json"))
        return self._calls

    def _story_tick(self, now):
        """New calls of the story: a toast and the Windows voice, never during a job. A fault never stops the menu."""
        try:
            d = self.data() if getattr(self.net, "signed", False) else {}
            if not d.get("story"):
                return
            core = getattr(self.rp_mode if self.rp_mode is not None else getattr(self.rp, "rp", None), "core", None)
            run = getattr(core, "run", None)
            self.story_calls().tick(now, d["driver"], d["story"], TOASTS.push, self.story_voice(),
                                    run is not None and not run.finished)
        except Exception as e:
            if "story" not in self._m2_said:
                self._m2_said.add("story")
                _say(f"\n  [menu] story: {e!r}")
    # -- story --

    def set_setting62(self, key, value):
        """F7 > Settings (2026-12-20, 6.2, 4.3): one of the five switches. Saved in menu_settings.json (Share my drive
        also as 6.0/6.1's roleplay_off) and into the settings dict at once: evo_rp_app reads it every loop. The app
        restarts only when the roleplay module has to load or unload (Share my drive or event positions)."""
        if not _set62_ok(key, value):
            return
        now = self.clock()
        self.c[key] = value
        if key == "share_drive":
            self.c["roleplay_off"] = not value
        if not self.demo and save_setting62(key, value) is None:
            self.toast = ("err", "Could not save the setting: it is back to before at the next start", now + MENU_TOAST_S * 2)
            return self.redraw(force=True)
        st = set62(self.c)
        need = bool(st["share_drive"] or st["event_positions"])
        if not self.demo and key in ("share_drive", "event_positions") and need != (self.c.get("roleplay") is True):
            self.restart_at = now + 1.0
            self.toast = ("info", f"{SET62_LABELS[key]} {'on' if value is True else 'off'}: the app restarts", now + 3)
        self._data_key = None                  # d["settings"] follows
        self.redraw(force=True)
    # -- 6.2 shared --

    def hud_next(self):
        """6.1: for the HUD bar's Next pill once today's contracts are done: the medal you are closest to, as
        {"text", "prog"}, or None (signed out, medals off, none to chase)."""
        try:
            if not getattr(self.net, "signed", False):
                return None
            d = self.data()
            nm = next_medal(d) if d["on"]["medals"] else None
        except Exception:
            return None
        if not nm:
            return None
        return {"text": f"{nm['tier'].capitalize()} on {nm['route']['route']}", "prog": f"{fmt_gap(nm['gap'])} to find"}

    def _idle_poll(self):
        """5.1: while the menu is closed MenuNet checks for bet offers every MENU_POLL_IDLE_S, only when signed in, on a
        ChilledDVS EVO server (the career strip's 'connected') and menu_offer_alerts is not false."""
        on = self.alerts and self.career is not None and bool(getattr(getattr(self.career, "net", None), "connected", False))
        idle = MENU_POLL_IDLE_S if on else 0
        if self.rp is not None:                # 6.0: roleplay follows its fuel / tow / job actions and the career's rules
            try:
                idle = self.rp.idle_s(idle)
            except Exception:
                pass
        try:
            self.net.idle_s = idle
        except AttributeError:
            pass

    def offer_text(self, d, offers):
        """(console/toast sentence, career strip line) for new bet offers to you."""
        b = offers[0]
        more = f" (+{len(offers) - 1} more)" if len(offers) > 1 else ""
        until = f" by {b['expires']}" if b["expires"] else ""
        money = fmt_money(d["currency"], b["stake"])
        return (f"Bet offer from {b['other']}: {money}{more}. Park and press {self.key} to answer{until}.",
                _trunc(f"BET OFFER: {b['other']} {money} · {self.key}{until}"))

    def _offer_alerts(self, now):
        """5.1 (EVO-09): a bet offer FOR you lasts offer_minutes and showed only inside the open menu. Now each new one
        says so once: the console, the career strip (line 3, MENU_OFFER_FLASH_S) and, with the menu or card open, a toast."""
        if not self.alerts or not getattr(self.net, "signed", False):
            return
        ver = self.versions()
        if ver == self._offer_ver:
            return
        self._offer_ver = ver
        d = self.data()
        new = [b for b in d.get("offers") or [] if b["id"] not in self.offers_seen]
        if not new:
            return
        self.offers_seen.update(b["id"] for b in new)
        text, strip = self.offer_text(d, new)
        _say(f"\n  [menu] {text}")
        flash = getattr(getattr(self.career, "view", None), "flash", None)
        if isinstance(flash, dict):
            flash[3] = (now + MENU_OFFER_FLASH_S, strip, C_GOLD)
        if self.state != "closed":
            self.toast = ("info", text, now + MENU_TOAST_S * 2)
            self.redraw(force=True)

    def _still_waiting(self, now):
        if not getattr(self.net, "sent", None):
            return
        snap = self.net.snapshot()
        held = snap.get("status") == "bad_key"    # 2026-12-20 (6.1 r3): a refused sign-in sends nothing more (401)
        for s in snap["sent"]:
            if s["state"] in ("queued", "sent", "sending", "retry") and now - s["at"] >= MENU_WAIT_LONG_S and s["cid"] not in self.warned:
                self.warned.add(s["cid"])
                self.toast = ("warn", f"{s['label']}: " + ("held until you sign in again (F7 > Settings)" if held and
                                                           s["state"] == "retry" else
                                                           "chilleddvs.com did not take it yet: the app keeps sending it"
                                                           if s["state"] == "retry" else "still waiting for the career server"),
                              now + MENU_TOAST_S * 2)
                self.redraw(force=True)

    def _esc_poll(self):
        """Esc while the game kept the keyboard (focus did not move): read the key itself."""
        ui = self.ui
        if ui is None or ui.focused():
            self._esc = False
            return
        down = _key_is_down(0x1B)
        if down and not self._esc:
            self.back()
        self._esc = down

    def _ui(self):
        if self.ui is None and self.ui_factory is not None:
            self.ui = self.ui_factory(self)
        return self.ui

    def toggle(self, moving):
        if self.state == "menu":
            self.close()
        elif moving:
            self.close() if self.state == "peek" else self.open_peek()
        else:
            self.open_menu()

    def open_menu(self):
        ui = self._ui()
        if ui is None:
            return
        if self.state == "peek":
            ui.hide_peek()
        self.state = "menu"
        self.net.want(True)
        self.seen = self.versions()
        self.drawn_at = self.clock()
        ui.open()

    def open_peek(self):
        ui = self._ui()
        if ui is None:
            return
        self.state = "peek"
        self.net.want(True)
        self.seen = self.versions()
        self.drawn_at = self.clock()
        ui.show_peek()

    def close(self, peek=False):
        ui = self.ui
        if ui is not None and self.state == "menu":
            self.nav.modal = None
            ui.close()
        if ui is not None and self.state == "peek" and not peek:
            ui.hide_peek()
        self.state = "closed"
        self.net.want(False)
        if peek:
            self.open_peek()

    def back(self):
        if self.nav.back() == "close":
            self.close()
        else:
            self.redraw(force=True)

    def redraw(self, force=False):
        if self.ui is None or self.state == "closed":
            return
        self.seen, self.drawn_at = self.versions(), self.clock()
        if self.state == "menu":
            self.ui.render()
        else:
            self.ui.render_peek()

    # -- what the screens call
    def go(self, target):
        if target == "web":
            url = self.c.get("menu_web_url") or "https://chilleddvs.com/evo/me"
            if not self.demo and token_url_ok(url):
                try:
                    import webbrowser
                    webbrowser.open(url)
                except Exception:
                    pass
            self.toast = ("info", "Opened chilleddvs.com/evo/me in your web browser (Steam login there)." if not self.demo
                          else "(demo) would open chilleddvs.com/evo/me", self.clock() + MENU_TOAST_S)
            return self.redraw(force=True)
        if self.nav.go(target):
            self.redraw(force=True)

    def ask(self, action, params):
        """An action button: open its confirm box (the request goes only after OK)."""
        d = self.data()
        if not d["private"]:
            return
        if self.net.snapshot()["actions"] == "off":
            self.toast = ("err", "Buying in the app is not switched on yet: use chilleddvs.com/evo/me", self.clock() + MENU_TOAST_S)
            return self.redraw(force=True)
        box = confirm_for(action, params, d, self.menu2())     # 6.2: evo_menu2's box first (C-4)
        box.update(action=action, params=dict(params or {}))
        self.nav.modal = box
        self.redraw(force=True)

    def confirm(self):
        box, self.nav.modal = self.nav.modal, None
        if not box:
            return
        cid = self.net.act(box["action"], box["params"], box["title"])
        then = box.get("then")                 # 6.0: a roleplay box follows its action (fuel goes in once it is paid)
        if callable(then):
            try:
                then(cid)
            except Exception as e:
                _say(f"\n  [menu] error: {e!r}")
        self.toast = ("wait", f"{box['title']}: sent to chilleddvs.com", self.clock() + MENU_TOAST_S)
        self.redraw(force=True)

    def set_setting(self, key, value):
        if key not in MENU_SET_KEYS or not any(value is v or (value == v and type(value) is type(v)) for v in MENU_SET_KEYS[key]):
            return                             # 6.1: only the values the Settings page offers (as save_menu_setting)
        self.c[key] = value
        if not self.demo and not save_menu_setting(key, value):      # 6.1 (ZC-06): works now, lost at the next start
            self.toast = ("err", "Could not save the setting: it is back to before at the next start",
                          self.clock() + MENU_TOAST_S * 2)
        if key == "lang":                      # 6.3: every text is translated as it is drawn: a redraw is enough
            evo_i18n.set_lang(value)
        if self.ui is not None:
            self.ui.restyle()
        if key == "hud_pos":                   # 6.1: the HUD bar moves at once (the drag timer reads its key each tick)
            for hb in list(HUD_BARS):
                if hb.c is self.c:             # the bars of this app (they share its settings)
                    hb.restyle()
        self.redraw(force=True)


class _Paint:
    """Canvas drawing in design pixels (x S). Fonts are cached; text is cut to fit with "…" (never spills)."""

    def __init__(self, ui, cv):
        self.ui, self.cv = ui, cv
        self.kids = []

    @property
    def S(self):
        return self.ui.S

    @property
    def P(self):
        return self.ui.pal

    def X(self, v):
        return v * self.ui.S

    def font(self, fam, px, bold=False):
        return self.ui.font(fam, px, bold)

    def clear(self):
        self.cv.delete("all")
        for k in self.kids:
            try:
                k.destroy()
            except Exception:
                pass
        self.kids = []

    def rect(self, x, y, w, h, fill, outline="", r=0, width=1, tags=()):
        X = self.X
        x1, y1, x2, y2 = X(x), X(y), X(x + w), X(y + h)
        if r <= 0:
            return self.cv.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline, width=width if outline else 0, tags=tags)
        r = min(X(r), (x2 - x1) / 2, (y2 - y1) / 2)
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
               x1, y2 - r, x1, y1 + r, x1, y1]
        return self.cv.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=width if outline else 0, tags=tags)

    def fit(self, text, f, maxw):
        text = _trunc(evo_i18n.tr(text), 400)
        if maxw is None or f.measure(text) <= maxw:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.measure(text[:mid].rstrip() + "…") <= maxw:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "…" if lo else ""

    def text(self, x, y, s, fam, px, fill, anchor="nw", maxw=None, bold=False, tags=()):
        f = self.font(fam, px, bold)
        return self.cv.create_text(self.X(x), self.X(y), text=self.fit(s, f, self.X(maxw) if maxw else None), font=f,
                                   fill=fill, anchor=anchor, tags=tags)

    def wrap(self, x, y, s, fam, px, fill, w, lines=2, lh=1.35, tags=()):
        """Word-wrapped text in at most `lines` lines (the last one cut with "…"). -> the design height used."""
        f = self.font(fam, px)
        out = self.lines(s, fam, px, w, lines)
        for n, line in enumerate(out):
            self.cv.create_text(self.X(x), self.X(y + n * px * lh), text=line, font=f, fill=fill, anchor="nw", tags=tags)
        return len(out) * px * lh

    def lines(self, s, fam, px, w, lines=2):
        """The lines wrap() draws (nothing drawn)."""
        f = self.font(fam, px)
        maxw = self.X(w)
        words, out, cur = _trunc(evo_i18n.tr(s), 600).split(), [], ""
        for i, wd in enumerate(words):
            t = (cur + " " + wd).strip()
            if f.measure(t) <= maxw or not cur:
                cur = t
                continue
            out.append(cur)
            cur = wd
            if len(out) == lines:
                cur = ""
                out[-1] = self.fit(out[-1] + " " + " ".join(words[i:]), f, maxw)
                break
        if cur:
            out.append(self.fit(cur, f, maxw))
        return [self.fit(line, f, maxw) for line in out[:lines]]

    def icon(self, x, y, name, px, fill, tags=()):
        fam = self.ui.ICONF
        ch = MENU_ICON.get(name, "") if fam else MENU_ICON_TEXT.get(name, "")
        return self.cv.create_text(self.X(x), self.X(y), text=ch, font=self.font(fam or self.ui.HEAD, px), fill=fill,
                                   anchor="center", tags=tags)

    def bar(self, x, y, w, h, f, col=None, tags=()):
        self.rect(x, y, w, h, self.P["track"], r=h / 2, tags=tags)
        if f > 0:
            self.rect(x, y, max(h, w * min(1.0, f)), h, col or self.P["accent"], r=h / 2, tags=tags)

    def bind(self, tag, cb, hover=None):
        if cb is None:
            return
        self.cv.tag_bind(tag, "<Button-1>", lambda e: self.ui.click(cb))
        self.ui.focus_add(tag, cb)              # 5.1: Tab / arrows reach it, Enter presses it
        if hover:
            item, normal, lit = hover
            self.cv.tag_bind(tag, "<Enter>", lambda e: self.cv.itemconfigure(item, fill=lit))
            self.cv.tag_bind(tag, "<Leave>", lambda e: self.cv.itemconfigure(item, fill=normal))

    def button(self, x, y, w, h, label, cb=None, kind="primary", px=13, enabled=True, icon=None):
        P = self.P
        tag = self.ui.tag()
        if not enabled or cb is None:
            bg, fg, ol, lit = P["raised"], P["dim"], P["line"], None
        elif kind == "ghost":
            bg, fg, ol, lit = P["panel"], P["fg"], P["line2"], P["raised"]
        elif kind == "bad":
            bg, fg, ol, lit = mix(P["danger"], P["panel"], .18), P["danger"], P["danger"], mix(P["danger"], P["panel"], .32)
        else:
            bg, fg, ol, lit = P["accent"], P["on_accent"], "", mix(P["w"], P["accent"], .18)
        item = self.rect(x, y, w, h, bg, outline=ol, r=5, tags=(tag,))
        if icon:
            self.icon(x + w / 2, y + h / 2, icon, px, fg, tags=(tag,))
        else:
            self.text(x + w / 2, y + h / 2, label.upper(), self.ui.HEAD, px, fg, anchor="center", maxw=w - 12, tags=(tag,))
        if enabled and cb is not None:
            self.bind(tag, cb, (item, bg, lit))
        return tag

    def chip(self, x, y, label, on, cb=None, extra=""):
        P = self.P
        label, extra = evo_i18n.tr(label), evo_i18n.tr(extra)
        f = self.font(self.ui.HEAD, 12)
        tw = (f.measure(label.upper()) + (f.measure(extra) + self.X(8) if extra else 0)) / self.S + 22
        tag = self.ui.tag()
        bg = mix(P["accent"], P["panel"], .18) if on else P["panel"]
        item = self.rect(x, y, tw, 30, bg, outline=P["accent"] if on else P["line2"], r=15, tags=(tag,))
        self.text(x + 11, y + 15, label.upper(), self.ui.HEAD, 12, P["accent"] if on else P["fg"], anchor="w", tags=(tag,))
        if extra:
            self.text(x + tw - 11, y + 15, extra, self.ui.HEAD, 12, P["muted"], anchor="e", tags=(tag,))
        self.bind(tag, cb, None if on else (item, bg, P["raised"]))
        return tw

    def pill(self, x, y, label, kind="accent", px=11, anchor="w"):
        """A small tag (accent / grey / ok / warn / bad). -> its width; anchor "e" ends it at x."""
        P = self.P
        label = evo_i18n.tr(label)
        f = self.font(self.ui.HEAD, px)
        tw = f.measure(label.upper()) / self.S + 14
        x = x - tw if anchor == "e" else x
        col = {"accent": P["accent"], "grey": P["muted"], "ok": P["money"], "warn": P["warn"], "bad": P["danger"]}.get(kind, P["accent"])
        self.rect(x, y, tw, px + 9, mix(col, P["panel"], .16), outline=mix(col, P["panel"], .55))
        self.text(x + tw / 2, y + (px + 9) / 2, label.upper(), self.ui.HEAD, px, col, anchor="center")
        return tw

    def art(self, x, y, w, h, key, base=None, dim=0.0, cb=None, meet=False):
        import tkinter as tk
        base = base or self.P["sky"]
        c = tk.Canvas(self.cv, width=max(1, int(round(self.X(w)))), height=max(1, int(round(self.X(h)))), bg=base,
                      highlightthickness=0, bd=0)
        draw_art(c, key, self.X(w), self.X(h), self.P, base, dim, meet or str(key).startswith("car_"), self.font(self.ui.COND, 14, True).cget("family"))
        self.cv.create_window(self.X(x), self.X(y), window=c, anchor="nw", tags=("art",))
        self.kids.append(c)
        if cb is not None:
            c.bind("<Button-1>", lambda e: self.ui.click(cb))
        return c

    def medal(self, cx, cy, r, tier):
        P, X = self.P, self.X
        if tier not in MENU_TIERS:
            self.cv.create_oval(X(cx - r), X(cy - r), X(cx + r), X(cy + r), outline=P["line2"], width=max(1, X(2)), dash=(3, 3))
            return
        self.cv.create_polygon(X(cx - r * .6), X(cy - r * 1.75), X(cx - r * .1), X(cy - r * 1.75), X(cx + r * .2), X(cy - r * .8),
                               X(cx - r * .3), X(cy - r * .8), fill=P["accent"], outline="")
        self.cv.create_oval(X(cx - r), X(cy - r), X(cx + r), X(cy + r), fill=P[tier + "2"], width=0)
        self.cv.create_oval(X(cx - r * .8), X(cy - r * .8), X(cx + r * .8), X(cy + r * .8), fill=P[tier], width=0)
        self.cv.create_polygon(*[X(v) for v in _star(cx, cy, r * .46, r * .2, 5)], fill=P[tier + "2"], outline="")

    def shield(self, cx, cy, r, got, hidden):
        P, X = self.P, self.X
        pts = [(0, -1), (.85, -.7), (.75, .4), (0, 1.1), (-.75, .4), (-.85, -.7)]
        self.cv.create_polygon(*[X(v) for px_, py_ in pts for v in (cx + px_ * r, cy + py_ * r)],
                               fill=P["accent"] if got else P["raised"], outline=P["line2"])
        if hidden:
            self.text(cx, cy + 1, "?", self.ui.COND, r, P["muted"], anchor="center", bold=True)
        else:
            self.cv.create_polygon(*[X(v) for v in _star(cx, cy, r * .45, r * .2, 5)], fill=P["k"] if got else P["line2"], outline="")

    def plate(self, x, y, text, px=17, anchor="w"):
        P = self.P
        f = self.font(self.ui.MONO, px, True)
        w = f.measure(text or "-") / self.S + 30
        h = px + 10
        x = x - w / 2 if anchor == "center" else x
        self.rect(x, y, w, h, P["plate"], outline="#111111", width=2, r=3)
        self.rect(x, y, 12, h, P["eu"])
        self.text(x + 12 + (w - 12) / 2, y + h / 2, text or "-", self.ui.MONO, px, "#111111", anchor="center", bold=True)
        return w


def _star(cx, cy, r1, r2, n):
    pts = []
    for i in range(n * 2):
        a = -math.pi / 2 + i * math.pi / n
        r = r2 if i % 2 else r1
        pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
    return pts


def _gear(cx, cy, r1, r2, n):
    pts = []
    for i in range(n * 4):
        a = (i + .5) * math.pi * 2 / (n * 4)
        r = r2 if i % 4 < 2 else r1
        pts.append(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}")
    return " ".join(pts)


def _hills():
    return [["rect", 0, 0, 200, 120, "sky"], ["circ", 150, 44, 15, "a~"],
            ["poly", "0,72 28,56 58,64 92,44 128,60 160,48 200,62 200,120 0,120", "h1"],
            ["poly", "0,90 36,76 76,86 118,72 158,84 200,76 200,120 0,120", "h2"]]


def _shift(shapes, dx, dy):
    out = []
    for s in shapes:
        s = list(s)
        if s[0] in ("poly", "pl"):
            s[1] = " ".join(f"{float(p.split(',')[0]) + dx:g},{float(p.split(',')[1]) + dy:g}" for p in s[1].split())
        elif s[0] in ("rect", "circ", "ring", "text"):
            s[1] += dx
            s[2] += dy
        elif s[0] == "line":
            s[1] += dx
            s[2] += dy
            s[3] += dx
            s[4] += dy
        out.append(s)
    return out


def _car_shapes(cls, dx=0, dy=0):
    """A side view per car class (street / sports / super / race / formula), the same lists as the mockup."""
    B = {"street": "22,76 24,62 46,56 64,40 120,38 142,52 172,56 180,66 180,76",
         "sports": "14,76 16,64 44,58 78,42 124,42 156,58 184,62 190,70 190,76",
         "super": "10,76 12,68 56,60 92,45 132,45 170,60 192,64 194,76", "race": "10,76 12,68 56,60 92,45 132,45 170,60 192,64 194,76",
         "formula": "16,72 60,66 92,58 120,54 160,58 190,62 192,72"}
    W = {"street": "68,44 116,42 132,54 56,56", "sports": "84,46 122,46 146,58 62,58", "super": "98,49 130,49 152,60 74,60",
         "race": "98,49 130,49 152,60 74,60", "formula": "100,54 112,40 124,40 126,54"}
    cls = cls if cls in B else "sports"
    wh = [(44, 72, 14), (162, 70, 16)] if cls == "formula" else [(56, 78, 12), (150, 78, 12)] if cls == "street" else [(52, 78, 13), (158, 78, 13)]
    sh = [["poly", B[cls], "body"], ["poly", W[cls], "k"]]
    if cls != "formula":
        sh.append(["rect", 30, 64 if cls == "street" else 66, 150, 3, "a"])
    if cls == "race":
        sh += [["rect", 166, 40, 28, 4, "a"], ["line", 176, 44, 176, 58, "m", 2], ["line", 188, 44, 188, 60, "m", 2],
               ["rect", 4, 74, 30, 3, "a"], ["circ", 108, 66, 8, "f"], ["text", 108, 70.5, 11, "k", "7", "middle"]]
    if cls == "super":
        sh.append(["poly", "120,64 140,64 136,71 118,71", "k"])
    if cls == "formula":
        sh += [["rect", 2, 66, 32, 6, "a"], ["rect", 176, 40, 20, 6, "a"], ["line", 186, 46, 186, 62, "m", 2], ["circ", 108, 50, 5, "a"],
               ["pl", "96,52 108,45 124,45", "m", 2]]
    for x, y, r in wh:
        sh += [["circ", x, y, r, "k"], ["circ", x, y, r * .45, "m"]]
    return _shift(sh, dx, dy)


def _menu_art():
    """Picture-tile art: the shape lists of mockup/ingame-menu.html (ART there), drawn by draw_art."""
    A = {
        "hero": {"vb": (1000, 200), "s": [["rect", 0, 0, 1000, 200, "sky"], ["circ", 780, 70, 46, "a~"],
                 ["poly", "0,120 90,92 190,108 300,70 420,100 540,64 660,96 780,74 900,98 1000,80 1000,200 0,200", "h1"],
                 ["poly", "0,150 120,126 260,144 400,118 540,140 680,116 820,138 1000,122 1000,200 0,200", "h2"],
                 ["poly", "560,200 860,200 700,128 684,128", "road"], ["line", 700, 196, 697, 180, "a", 5],
                 ["line", 696, 170, 694, 158, "a", 4], ["line", 693, 150, 692, 142, "a", 3], ["line", 691, 137, 690, 132, "a", 2]]},
        "drive": {"s": _hills() + [["poly", "58,120 142,120 104,78 96,78", "road"], ["line", 100, 117, 100, 106, "a", 3],
                  ["line", 100, 100, 100, 92, "a", 2.4], ["line", 100, 88, 100, 83, "a", 1.8], ["line", 40, 32, 40, 82, "f", 2]]
                  + [["rect", 40 + i * 7, 32 + j * 7, 7, 7, "k" if (i + j) % 2 else "f"] for i in range(4) for j in range(2)]},
        "vehicles": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "70,0 130,0 176,98 24,98", "w~~"],
                     ["poly", "0,98 200,98 200,120 0,120", "h2"]] + _car_shapes("sports", 0, 20)},
        "story": {"s": [["rect", 0, 0, 200, 120, "sky"], ["pl", "6,32 40,22 80,32 120,18 170,28 196,20", "l", 1.5],
                  ["pl", "4,62 50,50 92,64 140,48 196,58", "l", 1.5], ["pl", "0,98 40,88 100,102 150,86 200,96", "l", 1.5],
                  ["pl", "24,100 52,84 72,92 98,70 122,76 142,52 168,40", "a", 4, (7, 6)], ["circ", 24, 100, 6, "a"],
                  ["circ", 72, 92, 6, "a"], ["ring", 122, 76, 9, "a", 3], ["circ", 122, 76, 4, "a"], ["circ", 168, 40, 6, "d"],
                  ["line", 168, 40, 168, 18, "f", 2], ["poly", "168,18 184,23 168,28", "a"]]},
        "plus": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", _gear(92, 62, 30, 40, 8), "r"], ["circ", 92, 62, 13, "sky"],
                 ["line", 150, 28, 150, 52, "a", 5], ["line", 138, 40, 162, 40, "a", 5]]},
        "contracts": {"s": [["rect", 0, 0, 200, 120, "sky"], ["rect", 62, 14, 76, 98, "r", 6], ["rect", 84, 8, 32, 14, "m", 3],
                      ["rect", 74, 36, 13, 13, "g", 2], ["pl", "77,42.5 80,46 85,39", "k", 2], ["line", 96, 42.5, 126, 42.5, "m", 3],
                      ["rect", 74, 58, 13, 13, "g", 2], ["pl", "77,64.5 80,68 85,61", "k", 2], ["line", 96, 64.5, 126, 64.5, "m", 3],
                      ["rect", 74, 80, 13, 13, "l", 2], ["line", 96, 86.5, 120, 86.5, "m", 3], ["circ", 150, 84, 16, "a"],
                      ["text", 150, 90, 17, "k", "W", "middle"]]},
        "medals": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "80,6 95,6 108,54 93,54", "a"], ["poly", "120,6 105,6 92,54 107,54", "a~"],
                   ["circ", 100, 76, 31, "gold2"], ["circ", 100, 76, 26, "gold"], ["poly", " ".join(
                       f"{a:.1f},{b:.1f}" for a, b in zip(_star(100, 76, 15, 6.5, 5)[::2], _star(100, 76, 15, 6.5, 5)[1::2])), "gold2"],
                   ["circ", 44, 86, 17, "silver2"], ["circ", 44, 86, 13, "silver"], ["circ", 156, 86, 17, "bronze2"],
                   ["circ", 156, 86, 13, "bronze"]]},
        "races": {"s": [["rect", 0, 0, 200, 120, "sky"], ["rect", 40, 74, 40, 40, "r"], ["rect", 80, 56, 40, 58, "a"],
                  ["rect", 120, 86, 40, 28, "r"], ["text", 60, 98, 18, "m", "2", "middle"], ["text", 100, 86, 22, "k", "1", "middle"],
                  ["text", 140, 106, 16, "m", "3", "middle"], ["poly", "88,18 112,18 109,36 91,36", "gold"], ["rect", 96, 36, 8, 8, "gold"],
                  ["rect", 90, 44, 20, 5, "gold"], ["ring", 86, 25, 5, "gold", 3], ["ring", 114, 25, 5, "gold", 3]]},
        "garage": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "16,48 100,16 184,48 184,112 16,112", "r"], ["rect", 40, 56, 120, 56, "k"]]
                   + _car_shapes("street", 30, 30) + [["line", 40, 64, 160, 64, "l", 2], ["line", 40, 72, 160, 72, "l", 2]]},
        "dealer": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "0,98 200,98 200,120 0,120", "h2"]] + _car_shapes("super", -10, 20)
                   + [["poly", "128,8 172,8 188,24 188,44 144,44 128,28", "a"], ["circ", 138, 18, 4, "sky"],
                      ["text", 164, 36, 22, "k", "€", "middle"]]},
        "titles": {"s": [["rect", 0, 0, 200, 120, "sky"], ["rect", 58, 16, 84, 20, "a~", 4], ["text", 100, 30.5, 11, "a", "TITLE", "middle"],
                   ["rect", 34, 52, 132, 44, "plate", 6], ["rect", 34, 52, 18, 44, "eu", 4], ["text", 109, 82, 22, "k", "DVS 1", "middle"]]},
        "badges": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "100,10 138,22 134,68 100,100 66,68 62,22", "r"],
                   ["poly", "100,22 126,31 123,64 100,86 77,64 74,31", "a"],
                   ["poly", " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(_star(100, 54, 16, 7, 5)[::2], _star(100, 54, 16, 7, 5)[1::2])), "k"],
                   ["poly", "44,50 60,55 58,74 44,86 30,74 28,55", "l"], ["poly", "156,50 172,55 170,74 156,86 142,74 140,55", "l"]]},
        "history": {"s": [["rect", 0, 0, 200, 120, "sky"], ["rect", 36, 78, 16, 30, "a~"], ["rect", 60, 66, 16, 42, "a~"],
                    ["rect", 84, 70, 16, 38, "a~"], ["rect", 108, 52, 16, 56, "a~"], ["rect", 132, 40, 16, 68, "a~"],
                    ["rect", 156, 24, 16, 84, "a"], ["pl", "44,74 68,62 92,66 116,48 140,36 164,20", "f", 2.5],
                    ["line", 28, 108, 180, 108, "l", 2]]},
        "settings": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", _gear(100, 60, 32, 43, 9), "r"], ["circ", 100, 60, 14, "sky"],
                     ["ring", 100, 60, 14, "a", 3]]},
        "manual": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "28,26 98,36 98,106 28,96", "r"], ["poly", "172,26 102,36 102,106 172,96", "r"],
                   ["line", 40, 46, 88, 52, "l", 3], ["line", 40, 58, 88, 64, "l", 3], ["line", 40, 70, 76, 74, "l", 3],
                   ["line", 112, 52, 160, 46, "l", 3], ["line", 112, 64, 160, 58, "l", 3], ["circ", 136, 82, 10, "a"],
                   ["text", 136, 87, 14, "k", "?", "middle"]]},
        "website": {"s": [["rect", 0, 0, 200, 120, "sky"], ["circ", 100, 60, 40, "r"], ["ring", 100, 60, 40, "a", 3],
                    ["line", 60, 60, 140, 60, "l", 2], ["pl", "100,20 84,40 80,60 84,80 100,100", "l", 2],
                    ["pl", "100,20 116,40 120,60 116,80 100,100", "l", 2], ["line", 68, 40, 132, 40, "l", 2], ["line", 68, 80, 132, 80, "l", 2]]},
        "key": {"s": [["rect", 0, 0, 200, 120, "sky"], ["ring", 74, 60, 24, "a", 8], ["line", 96, 60, 160, 60, "a", 8],
                ["line", 140, 60, 140, 78, "a", 8], ["line", 156, 60, 156, 72, "a", 8], ["circ", 74, 60, 8, "sky"]]},
        "sponsor": {"s": [["rect", 0, 0, 200, 120, "sky"], ["circ", 100, 60, 30, "r"], ["ring", 100, 60, 30, "a", 3],
                    ["poly", " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(_star(100, 60, 16, 7, 5)[::2], _star(100, 60, 16, 7, 5)[1::2])), "a"]]},
        "crew": {"s": [["rect", 0, 0, 200, 120, "sky"], ["poly", "0,106 200,106 200,120 0,120", "h2"],         # crews 2026-12-17
                 ["circ", 56, 62, 15, "r"], ["poly", "28,114 34,88 56,80 78,88 84,114", "r"], ["rect", 45, 57, 22, 7, "k", 3],
                 ["circ", 144, 62, 15, "r"], ["poly", "116,114 122,88 144,80 166,88 172,114", "r"], ["rect", 133, 57, 22, 7, "k", 3],
                 ["circ", 100, 50, 19, "a"], ["poly", "66,118 73,84 100,73 127,84 134,118", "a"], ["rect", 86, 44, 28, 9, "k", 4],
                 ["rect", 72, 8, 56, 18, "a~", 4], ["text", 100, 22.5, 11, "a", "CREW", "middle"]]},
    }
    for cls in ("street", "sports", "super", "race", "formula"):
        A["car_" + cls] = {"vb": (200, 100), "s": [["rect", 0, 0, 200, 100, "sky"], ["poly", "0,86 200,86 200,100 0,100", "h2"]]
                           + _car_shapes(cls, 0, 4)}
    A["story_map"] = None
    return A


MENU_ART = _menu_art()
_ART_TOK = {"a": "accent", "f": "fg", "m": "muted", "d": "dim", "p": "panel", "r": "raised", "l": "line2", "g": "money"}


def _art_colour(tok, pal, base, dim):
    f = .07 if tok.endswith("~~") else .32 if tok.endswith("~") else 1.0
    name = tok.rstrip("~")
    c = pal.get(_ART_TOK.get(name, name), name if name.startswith("#") else pal["fg"])
    c = c if f == 1.0 else mix(c, base, f)
    return mix(c, base, 1 - dim) if dim else c


def draw_art(cv, key, w, h, pal, base, dim=0.0, meet=False, family="Arial"):
    """MENU_ART[key] into canvas cv (w x h px) like SVG preserveAspectRatio "xMidYMid slice" ("meet" for cars).
    dim: every colour blended that far toward the base (Tk has no alpha)."""
    a = MENU_ART.get(key) or MENU_ART["drive"]
    vw, vh = a.get("vb", (200, 120))
    k = (min if meet else max)(w / vw, h / vh)
    ox, oy = (w - vw * k) / 2, (h - vh * k) / 2
    col = lambda t: _art_colour(t, pal, base, dim)          # noqa: E731

    def P(x, y):
        return ox + x * k, oy + y * k

    def pts(s):
        return [c for p in s.split() for c in P(*map(float, p.split(",")))]

    for s in a["s"]:
        t = s[0]
        if t == "rect":
            (x1, y1), (x2, y2) = P(s[1], s[2]), P(s[1] + s[3], s[2] + s[4])
            r = min((s[6] if len(s) > 6 else 0) * k, (x2 - x1) / 2, (y2 - y1) / 2)
            if r > 0.5:
                cv.create_polygon(x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
                                  x1, y2 - r, x1, y1 + r, x1, y1, smooth=True, fill=col(s[5]), outline="")
            else:
                cv.create_rectangle(x1, y1, x2, y2, fill=col(s[5]), width=0)
        elif t == "poly":
            cv.create_polygon(pts(s[1]), fill=col(s[2]), outline="")
        elif t in ("circ", "ring"):
            cx, cy = P(s[1], s[2])
            r = s[3] * k
            if t == "circ":
                cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=col(s[4]), width=0)
            else:
                cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline=col(s[4]), width=max(1, s[5] * k))
        elif t == "line":
            cv.create_line(*P(s[1], s[2]), *P(s[3], s[4]), fill=col(s[5]), width=max(1, s[6] * k), capstyle="round")
        elif t == "pl":
            cv.create_line(pts(s[1]), fill=col(s[2]), width=max(1, s[3] * k), capstyle="round", joinstyle="round",
                           dash=s[4] if len(s) > 4 else "")
        elif t == "text":
            x, y = P(s[1], s[2])
            cv.create_text(x, y, text=s[5], fill=col(s[4]), font=(family, -max(6, int(s[3] * k)), "bold"),
                           anchor="s" if s[6] == "middle" else "sw")


class MenuUI:
    """The Tk side: the menu window (with a dimmed backdrop) and the small card while driving. Created on the first
    F7, then only hidden and shown. Every screen is drawn on one Canvas in design pixels (1280x720 at 1080p)."""

    def __init__(self, mode, root, scale=None, screen=None):
        import tkinter as tk
        import tkinter.font as tkfont
        self.tk, self.mode, self.root = tk, mode, root
        self.sw, self.sh = screen or (root.winfo_screenwidth(), root.winfo_screenheight())
        self.fixed_scale = scale
        fam = set(tkfont.families(root))
        pick = lambda *names: next((n for n in names if n in fam), names[-1])          # noqa: E731
        self.COND = pick("Bahnschrift SemiBold Condensed", "Bahnschrift Condensed", "Arial Narrow", "Arial")
        self.HEAD = pick("Bahnschrift SemiBold", "Bahnschrift", "Segoe UI Semibold", "Arial")
        self.TEXT = pick("Segoe UI", "Arial")
        self.MONO = pick("Consolas", "Courier New")
        self.ICONF = next((n for n in ("Segoe MDL2 Assets", "Segoe Fluent Icons") if n in fam), None)
        self._tkfont, self.fonts, self.n = tkfont, {}, 0
        self.win = self.scrim = self.peek = None
        self._plate_e = self._entry_for = None          # the plate box: kept while its confirm box is open
        # 5.2: a confirm box can have more text boxes (crew name + tag): [(field, Entry, StringVar)], kept like the plate
        # box; _plate_e / _entry_var stay the first box (the plate box behaves exactly as in 5.0)
        self._boxes, self._entry_var, self._entry_hint = [], None, None
        self.prev_fg = 0
        # 5.1 keyboard (EVO-08): everything clickable in draw order, the focused one (index in the current scope: the
        # confirm box only while it is open), where the page content starts, and what Left/Right do without pages
        self.focusables, self.focus_i, self._focus_key, self._focus_saved = [], None, None, None
        self._content_from, self._modal_from, self._side, self._pager = 0, None, None, None
        self.restyle()

    # -- look
    def restyle(self):
        c = self.mode.c
        acc = MENU_ACCENTS.get(c.get("menu_accent"), MENU_ACCENTS["amber"])
        self.pal = dict(MENU_PAL, accent=acc[0], on_accent=acc[1])
        self.S = self.fixed_scale or menu_scale(self.sw, self.sh, c.get("menu_size", "auto"))
        # -- phoneui -- text size 100-150 %: the whole menu grows with it, never bigger than the screen
        if not self.fixed_scale and isinstance(c.get("text_size"), int):
            self.S = max(self.S, min(self.S * c["text_size"] / 100.0, self.sw / MENU_W, self.sh / MENU_H))
        # -- phoneui --
        self.fonts = {}
        if self.win is not None:
            self._place()
        if self.scrim is not None and not c.get("menu_dim", True):
            self.scrim.withdraw()
        elif self.scrim is not None and self.mode.state == "menu":
            self.scrim.deiconify()
            self.win.lift()

    def font(self, fam, px, bold=False):
        key = (fam, px, bold, self.S)
        f = self.fonts.get(key)
        if f is None:
            f = self.fonts[key] = self._tkfont.Font(root=self.root, family=fam, size=-max(8, int(round(px * self.S))),
                                                     weight="bold" if bold else "normal")
        return f

    def tag(self):
        self.n += 1
        return f"t{self.n}"

    def click(self, cb):
        try:
            cb()
        except Exception as e:            # a broken button must not kill the game loop
            _say(f"\n  [menu] error: {e!r}")

    def focused(self):
        try:
            return self.win is not None and self.win.focus_displayof() is not None
        except Exception:
            return False

    # -- windows
    def _place(self):
        w, h = int(round(MENU_W * self.S)), int(round(MENU_H * self.S))
        self.win.geometry(f"{w}x{h}+{(self.sw - w) // 2}+{(self.sh - h) // 2}")
        self.cv.configure(width=w, height=h)

    def _build(self):
        tk = self.tk
        self.scrim = tk.Toplevel(self.root)
        self.scrim.withdraw()
        self.scrim.overrideredirect(True)
        self.scrim.attributes("-topmost", True)
        self.scrim.configure(bg="#000000")
        self.scrim.geometry(f"{self.sw}x{self.sh}+0+0")
        try:
            self.scrim.attributes("-alpha", 0.55)
        except Exception:
            pass
        self.scrim.bind("<Button-1>", lambda e: self.mode.close())
        self.win = tk.Toplevel(self.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=self.pal["bg"])
        self.cv = tk.Canvas(self.win, bg=self.pal["bg"], highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.paint = _Paint(self, self.cv)
        self._place()
        self.win.bind("<Escape>", lambda e: self.mode.back())
        # 5.1 (EVO-08): the whole menu works from the keyboard too (wheel rigs, VR): Tab / Shift+Tab / Up / Down move a
        # focus ring over everything clickable, Enter or Space presses it (Enter with nothing focused confirms a box),
        # Left / Right turn pages where there are pages (else they move too). Esc goes back, as before.
        for seq, fn in (("<Tab>", lambda e: self._key_move(1)), ("<Shift-Tab>", lambda e: self._key_move(-1)),
                        ("<Down>", lambda e: self._key_move(1)), ("<Up>", lambda e: self._key_move(-1)),
                        ("<Return>", lambda e: self._key_activate()), ("<KP_Enter>", lambda e: self._key_activate()),
                        ("<space>", lambda e: self._key_activate(space=True)),
                        ("<Left>", lambda e: self._key_side(-1)), ("<Right>", lambda e: self._key_side(1))):
            self.win.bind(seq, fn)
        self.win.bind("<MouseWheel>", lambda e: self._page(-1 if e.delta > 0 else 1))

    def open(self):
        if self.win is None:
            self._build()
        self.render()
        if self.mode.c.get("menu_dim", True):
            self.scrim.deiconify()
        self.win.deiconify()
        self.win.lift()
        self.win.attributes("-topmost", True)
        self.win.update_idletasks()
        try:
            self.win.focus_force()
        except Exception:
            pass
        self.prev_fg = take_focus(_frame_hwnd(self.win))

    def close(self):
        if self.win is not None:
            self.win.withdraw()
            self.scrim.withdraw()
            give_focus(self.prev_fg)
        self.prev_fg = 0

    def _page(self, delta):
        key = getattr(self, "_pager", None)
        if key and not self.mode.nav.modal:
            self.mode.nav.turn(key[0], delta, key[1])
            self.render()

    # -- keyboard (5.1, EVO-08)
    def focus_add(self, tag, cb):
        if cb is not None:
            self.focusables.append((tag, cb))

    def _focus_scope(self):
        if self.mode.nav.modal and self._modal_from is not None:
            return self.focusables[self._modal_from:]
        return self.focusables

    def _typing(self):
        """A text box (the plate box, 5.2 also the crew name / tag boxes) has the keyboard: its own keys win."""
        try:
            f = self.win.focus_get()
            return f is not None and any(f is e for _f, e, _v in self._boxes)
        except Exception:
            return False

    def _key_move(self, delta):
        if self._typing():
            return None
        items = self._focus_scope()
        if not items:
            return "break"
        if self.focus_i is None or self.focus_i >= len(items):
            first = self._content_from if not self.mode.nav.modal and self._content_from < len(items) else 0
            self.focus_i = first if delta > 0 else len(items) - 1
        else:
            self.focus_i = (self.focus_i + delta) % len(items)
        self._draw_focus()
        return "break"

    def _key_activate(self, space=False):
        if self._typing():
            return None
        items = self._focus_scope()
        if self.focus_i is not None and self.focus_i < len(items):
            self.click(items[self.focus_i][1])
        elif self.mode.nav.modal and not space:
            self._confirm()
        return "break"

    def _key_side(self, delta):
        if self._typing():
            return None
        if self._pager and not self.mode.nav.modal:
            self._page(delta)
        elif self._side is not None and not self.mode.nav.modal:
            self.click(lambda: self._side(delta))
        else:
            self._key_move(delta)
        return "break"

    def _focus_follow(self):
        """Keep the focus on the same screen (a redraw for new data, a tab change); a confirm box gets its own and gives
        the old one back when it closes; another screen starts with nothing focused."""
        nav = self.mode.nav
        key, old = (nav.screen, bool(nav.modal)), self._focus_key
        if key != old:
            if old and old[0] == key[0] and key[1]:
                self._focus_saved, self.focus_i = self.focus_i, None
            elif old and old[0] == key[0] and old[1]:
                self.focus_i = self._focus_saved
            else:
                self.focus_i = None
            self._focus_key = key

    def _draw_focus(self):
        self.cv.delete("focusring")
        items = self._focus_scope()
        if self.focus_i is None or self.focus_i >= len(items):
            return
        box = self.cv.bbox(items[self.focus_i][0])
        if not box:
            return
        pad = max(2, int(round(3 * self.S)))
        self.cv.create_rectangle(box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad, outline=self.pal["accent"],
                                 width=max(2, int(round(2 * self.S))), tags=("focusring",))
        self.cv.tag_raise("focusring")

    # -- the menu
    def render(self):
        if self.win is None:
            return
        P, p = self.pal, self.paint
        nav = self.mode.nav
        if self._boxes and nav.modal is not self._entry_for:
            self._drop_boxes()
        self._pager = None
        self._side = None
        self.focusables, self._modal_from = [], None
        p.clear()
        self.cv.configure(bg=P["bg"])
        try:
            d = self.mode.data()
            p.rect(0, 0, MENU_W, MENU_H, P["bg"])
            self.draw_rail(d)
            self.draw_header(d)
            self._content_from = len(self.focusables)
            scr = nav.screen
            rp = getattr(self.mode, "rp", None)
            try:
                sid62 = None if scr in MENU_NEEDS_SIGNIN and not d["private"] else self.mode.owns62(scr)
                if scr in MENU_NEEDS_SIGNIN and not d["private"]:
                    self.scr_signin(d)
                elif sid62 is not None:                        # 2026-12-20 (6.2, C-4): Challenges, Crew v2, You
                    self._draw62(d, scr, sid62)
                elif rp is not None and rp.owns(scr):          # 6.0: the Roleplay pages (evo_rp_app)
                    rp.draw(self, d, scr)
                elif scr.startswith("sec-"):
                    self.scr_section(d, scr[4:])
                else:
                    getattr(self, "scr_" + scr, self.scr_home)(d)
            except Exception as e:         # junk from the network must never take the game loop down
                p.text(MENU_RAIL + 24, 90, f"This page could not be drawn ({type(e).__name__}).", self.TEXT, 14, P["warn"])
            if nav.modal:
                self._modal_from = len(self.focusables)
                self.draw_modal(d, nav.modal)
            if self.mode.toast:
                self.draw_toast(*self.mode.toast[:2])
        except Exception as e:
            p.clear()
            self.focusables = []
            p.rect(0, 0, MENU_W, MENU_H, P["bg"])
            p.text(40, 40, f"The menu could not be drawn ({type(e).__name__}). {self.mode.key} closes it.", self.TEXT, 15, P["warn"])
        self._focus_follow()
        self._draw_focus()

    def draw_rail(self, d):
        P, p, R = self.pal, self.paint, MENU_RAIL
        nav = self.mode.nav
        p.rect(0, 0, R, MENU_H, P["rail"])
        p.rect(R - 1, 0, 1, MENU_H, P["line"])
        p.text(18, 22, "C H I L L E D", self.HEAD, 11, P["muted"])
        for i, (ch, col) in enumerate((("D", P["fg"]), ("V", P["accent"]), ("S", P["fg"]))):
            p.text(108 + i * 26, 12, ch, self.COND, 31, col)
        p.text(18, 50, "E V O   C A R E E R", self.HEAD, 11, P["accent"])
        p.rect(12, 72, R - 24, 1, P["line"])
        for i, (ic, lab, cb, on) in enumerate((("back", "BACK", self.mode.back, True),
                                               ("home", "HOME", lambda: self.mode.go("home"), nav.screen != "home"))):
            x = 12 + i * 103
            tag = self.tag()
            bg = p.rect(x, 84, 97, 40, P["panel"], outline=P["line"], r=6, tags=(tag,))
            col = P["muted"] if on else P["dim"]
            p.icon(x + 24, 104, ic, 15, col, tags=(tag,))
            p.text(x + 40, 104, lab, self.HEAD, 13, col, anchor="w", tags=(tag,))
            if on:
                p.bind(tag, cb, (bg, P["panel"], P["raised"]))
        y = 138
        secs = menu_sections(self.mode)
        sec = menu_sec_of(nav.section(), secs)      # 6.2: You inside Story while "You & story" is merged
        for sid, name, letter, ic, pages in secs:
            on = sec == sid
            tag = self.tag()
            bg = p.rect(12, y, R - 24, 38, mix(P["accent"], P["rail"], .12) if on else P["rail"], r=6, tags=(tag,))
            if on:
                p.rect(12, y + 6, 3, 26, P["accent"])
            col = P["fg"] if on else P["muted"]
            p.icon(32, y + 19, ic, 16, P["accent"] if on else P["muted"], tags=(tag,))
            p.text(54, y + 19, name.upper(), self.HEAD, 14, col, anchor="w", tags=(tag,))
            p.text(R - 24, y + 19, letter, self.COND, 17, P["accent"] if on else P["dim"], anchor="e", tags=(tag,))
            p.bind(tag, lambda s=sid: self.mode.go("sec-" + s), None if on else (bg, P["rail"], P["panel"]))
            y += 42
            if on:
                pages = menu_pages(d, sid, secs)
                rh = 30 if len(pages) <= 5 else 25           # 6.0: Drive has 6 pages with roleplay + crews: shorter rows
                for target, label, _art in pages:
                    scr, _, tab = target.partition(":")
                    cur = nav.screen == scr and (not tab or nav.tab.get(scr) == tab)
                    tag = self.tag()
                    bg = p.rect(30, y, R - 42, rh, P["panel"] if cur else P["rail"], r=5, tags=(tag,))
                    p.text(44, y + rh / 2, label, self.TEXT, 13, P["fg"] if cur else P["muted"], anchor="w", maxw=R - 70, tags=(tag,))
                    n = self._rail_count(d, target)
                    if n:
                        p.rect(R - 40, y + rh / 2 - 8, 22, 16, P["accent"], r=8)
                        p.text(R - 29, y + rh / 2, str(n), self.HEAD, 11, P["on_accent"], anchor="center")
                    p.bind(tag, lambda t=target: self.mode.go(t), None if cur else (bg, P["rail"], P["panel"]))
                    y += rh + 2
                y += 8
        p.rect(12, 560, R - 24, 1, P["line"])
        for i, (ic, lab, target) in enumerate((("help", "MANUAL", "manual"), ("gear", "SETTINGS", "settings"))):
            x = 14 + i * 100
            tag = self.tag()
            p.rect(x, 572, 94, 28, P["rail"], tags=(tag,))
            p.icon(x + 12, 586, ic, 14, P["muted"], tags=(tag,))
            p.text(x + 26, 586, lab, self.HEAD, 12, P["muted"], anchor="w", tags=(tag,))
            p.bind(tag, lambda t=target: self.mode.go(t))
        p.rect(12, 606, R - 24, 102, P["panel"], outline=P["line"], r=8)
        if d["known"]:
            w = p.pill(24, 616, d["rank"] or "EVO", "accent", 11)
            if d["pos"]:
                p.text(R - 24, 626, f"P{d['pos']}" + (f" of {d['of']}" if d["of"] else ""), self.HEAD, 12, P["muted"], anchor="e",
                       maxw=R - 60 - w)
            p.text(24, 642, fmt_money(d["currency"], d["money"]), self.COND, 26, P["fg"], maxw=R - 48)
            p.bar(24, 676, R - 48, 7, _frac(d["xp"] - d["rank_xp"], d["next_xp"] - d["rank_xp"]) if d["next_xp"] else 1.0)
            p.text(24, 690, f"{fmt_num(d['xp'])} XP", self.TEXT, 11.5, P["muted"])
            if d["next_rank"]:
                p.text(R - 24, 690, f"{d['next_rank']} at {fmt_num(d['next_xp'])}", self.TEXT, 11.5, P["muted"], anchor="ne", maxw=110)
        else:
            p.text(24, 620, "NO CAREER YET", self.HEAD, 12, P["muted"])
            p.wrap(24, 642, "Finish a free-roam route on the Nords server: your career starts with the first finish.",
                   self.TEXT, 11.5, P["muted"], R - 48, 4)

    def _rail_count(self, d, target):
        if target == "contracts":
            return sum(1 for i in d["contracts"]["items"] if not i["done"])
        if target == "club":
            return len(bet_lists(d)[0])
        if target == "crew":                # invites you can take (in a crew you would have to leave it first)
            cr = d["crew"]
            return len(cr["invites"]) if cr["on"] and not cr["mine"] else 0
        return 0

    # -- 6.2 shared --
    def _draw62(self, d, scr, sid):
        """2026-12-20 (6.2, C-4): an evo_menu2 page. If it raises, what it drew goes and the 6.1 page shows (said once
        on the console): a broken 6.2 module never takes the 6.1 menu down."""
        items = self.cv.find_all()
        mark, focus = (items[-1] if items else 0), len(self.focusables)
        try:
            self.mode.menu2().draw(self, d, sid)
        except Exception as e:
            for i in self.cv.find_all():
                if i > mark:
                    self.cv.delete(i)
            del self.focusables[focus:]
            said = getattr(self.mode, "_m2_said", set())
            if "draw" not in said:
                said.add("draw")
                _say(f"\n  [menu] 6.2 page {sid}: {e!r} (the 6.1 page shows)")
            getattr(self, "scr_" + scr, self.scr_home)(d)
    # -- 6.2 shared --

    def draw_header(self, d):
        P, p, x0 = self.pal, self.paint, MENU_RAIL
        nav = self.mode.nav
        p.rect(x0, 0, MENU_W - x0, MENU_HEAD, P["head"])
        p.rect(x0, MENU_HEAD - 1, MENU_W - x0, 1, P["line"])
        sec, title = MENU_SCREENS.get(nav.screen, ("", "Career"))
        title = self.mode.label62(nav.screen) or title      # 2026-12-20 (6.2): "Challenges" while C2 is live
        x = x0 + 24
        if sec and not nav.screen.startswith("sec-"):
            secs = menu_sections(self.mode)
            sec = menu_sec_of(sec, secs)
            name = next((s[1] for s in secs if s[0] == sec), "")
        if sec and not nav.screen.startswith("sec-") and name.strip().lower() != str(title).strip().lower():
            # 20/12 (issue 10): never "YOU / YOU" (section and page with the same name)
            t = p.text(x, 31, name.upper(), self.HEAD, 12, P["accent"], anchor="w")
            x = self.cv.bbox(t)[2] / self.S + 8
            t = p.text(x, 31, "/", self.HEAD, 14, P["dim"], anchor="w")
            x = self.cv.bbox(t)[2] / self.S + 8
        p.text(x, 30, title.upper(), self.COND, 29, P["fg"], anchor="w", maxw=MENU_W - 470 - x)
        ns = d.get("net") or {}
        st = ns.get("status")
        if d["private"]:
            label, dot = "Nords · signed in", P["money"]
        elif st == "bad_key":
            label, dot = "Nords · sign-in refused", P["danger"]          # 6.1 (ZC-07): no token to copy any more
        elif st in ("offline", "busy", "off", "slow") and d["token"]:
            label, dot = "Nords · public card (sign-in " + {"off": "not on yet", "offline": "offline", "busy": "busy", "slow": "busy"}[st] + ")", P["warn"]
        elif d["token"] and st == "unknown":
            label, dot = "Nords · no career for this token yet", P["warn"]
        elif d["token"]:
            label, dot = "Nords · signing in…", P["muted"]
        else:
            label, dot = "Nords · public card only", P["dim"]
        age = fmt_ago(d["age"])
        t = p.text(MENU_W - 104, 30, label + (f"    updated {age} ago" if age else ""), self.TEXT, 12.5, P["muted"], anchor="e", maxw=360)
        bx = self.cv.bbox(t)
        if bx:
            x1 = bx[0] / self.S - 14
            p.rect(x1, 26, 8, 8, dot, r=4)
        p.rect(MENU_W - 92, 19, 28, 22, P["raised"], outline=P["line2"], r=4)
        p.text(MENU_W - 78, 30, self.mode.key, self.HEAD, 11.5, P["fg"], anchor="center")
        tag = self.tag()
        bg = p.rect(MENU_W - 54, 12, 36, 36, P["panel"], outline=P["line"], r=6, tags=(tag,))
        p.icon(MENU_W - 36, 30, "close", 13, P["muted"], tags=(tag,))
        p.bind(tag, self.mode.close, (bg, P["panel"], P["raised"]))

    # -- screens: the content area is x 248..1256, y 78..698 (design pixels)
    CX, CY, CW = MENU_RAIL + 24, 78, MENU_W - MENU_RAIL - 48

    def card(self, x, y, w, h, accent=False):
        P = self.pal
        self.paint.rect(x, y, w, h, P["panel"], outline=P["line"], r=8)
        if accent:
            self.paint.rect(x, y + 4, 3, h - 8, P["accent"])

    def colhead(self, x, y, w, title, right=""):
        P, p = self.pal, self.paint
        t = p.text(x, y, title.upper(), self.COND, 20, P["fg"])
        if right:
            tw = self.cv.bbox(t)[2] / self.S - x if self.cv.bbox(t) else 80
            p.text(x + w, y + 4, right, self.TEXT, 12.5, P["muted"], anchor="ne", maxw=w - tw - 16)

    def notice(self, x, y, w, h, title, text, icon="lock", button=None):
        """A placeholder card: a feature that is off, a page that needs sign-in, no data yet."""
        P, p = self.pal, self.paint
        self.card(x, y, w, h)
        p.icon(x + 34, y + 34, icon, 20, P["muted"])
        p.text(x + 60, y + 22, title.upper(), self.COND, 20, P["fg"], maxw=w - 80)
        used = p.wrap(x + 60, y + 52, text, self.TEXT, 13.5, P["muted"], w - 84, max(1, int((h - 70 - (46 if button else 0)) // 18)))
        if button:
            p.button(x + 60, y + 60 + used + 6, 200, 34, button[0], button[1], "ghost", 12)

    def hero_overlay(self, c, d, bw):
        P, S = self.pal, self.S
        X = lambda v: v * S                                                       # noqa: E731
        f = self.font
        c.create_text(X(22), X(18), text="E V O   C A R E E R   ·   N O R D S   F R E E   R O A M", font=f(self.HEAD, 10),
                      fill=P["accent"], anchor="nw")
        name = d["driver"] or "Your EVO Career"
        fn = f(self.COND, 50)
        c.create_text(X(22), X(40), text=self.paint.fit(name.upper(), fn, X(bw - 520)), font=fn, fill=P["fg"], anchor="nw")
        x = X(22)
        for label, fg, bg, ol in ((d["rank"].upper(), P["on_accent"], P["accent"], ""),
                                  (d["title"].upper(), P["accent"], "", P["accent"])):
            if not label:
                continue
            fl = f(self.HEAD, 11)
            label = self.paint.fit(label, fl, X(170))
            tw = fl.measure(label) + X(16)
            c.create_rectangle(x, X(118), x + tw, X(138), fill=bg, outline=ol)
            c.create_text(x + tw / 2, X(128), text=label, font=fl, fill=fg)
            x += tw + X(10)
        if d["plate"]:
            fp = f(self.MONO, 17, True)
            pw = fp.measure(d["plate"]) + X(30)
            c.create_rectangle(x, X(115), x + pw, X(141), fill=P["plate"], outline="#111111", width=2)
            c.create_rectangle(x, X(115), x + X(12), X(141), fill=P["eu"], outline="")
            c.create_text(x + X(12) + (pw - X(12)) / 2, X(128), text=d["plate"], font=fp, fill="#111111")
        if not d["known"]:
            c.create_text(X(22), X(160), text="No career yet: finish a free-roam route on the Nords server.",
                          font=f(self.TEXT, 13), fill=P["muted"], anchor="nw")
            return
        stats = ((fmt_money(d["currency"], d["money"]), "WALLET"), (fmt_num(d["xp"]), "XP"),
                 (f"P{d['pos']}" + (f" /{d['of']}" if d["of"] else "") if d["pos"] else "-", "CAREER BOARD"),
                 (f"{d['routes']}" + (f" /{d['routes_total']}" if d["routes_total"] else ""), "ROUTES"))
        sx0, sw = X(bw - 470 + 22), X((470 - 44 - 24) / 4)
        c.create_rectangle(sx0 - X(12), X(8), X(bw - 10), X(136), fill=mix(P["bg"], "#0c0f15", .6), outline="")
        for i, (v, lab) in enumerate(stats):
            x1 = sx0 + i * (sw + X(8))
            c.create_rectangle(x1, X(18), x1 + sw, X(80), fill="#0b0e13", outline=P["line"])
            fv = f(self.COND, 25)
            c.create_text(x1 + X(10), X(26), text=self.paint.fit(v, fv, sw - X(16)), font=fv, fill=P["fg"], anchor="nw")
            c.create_text(x1 + X(10), X(62), text=lab, font=f(self.HEAD, 9.5), fill=P["muted"], anchor="nw")
        fx = _frac(d["xp"] - d["rank_xp"], d["next_xp"] - d["rank_xp"]) if d["next_xp"] else 1.0
        c.create_rectangle(sx0, X(96), X(bw - 22), X(106), fill=P["track"], outline="")
        c.create_rectangle(sx0, X(96), sx0 + (X(bw - 22) - sx0) * fx, X(106), fill=P["accent"], outline="")
        c.create_text(sx0, X(114), text=f"{fmt_num(d['xp'])} / {fmt_num(d['next_xp'])} XP" if d["next_xp"] else f"{fmt_num(d['xp'])} XP",
                      font=f(self.TEXT, 12.5), fill=P["muted"], anchor="nw")
        c.create_text(X(bw - 22), X(114), text=f"next rank: {d['next_rank']}" if d["next_rank"] else "top rank",
                      font=f(self.TEXT, 12.5), fill=P["fg"], anchor="ne")

    def tile(self, x, y, w, h, art, title, line, cb, art_h=168, locked=False, title_px=32):
        P, p = self.pal, self.paint
        tag = self.tag()
        bg = p.rect(x, y, w, h, P["panel"], outline=P["line"], r=8, tags=(tag,))
        top = p.rect(x + 4, y, w - 8, 3, P["line2"], tags=(tag,))
        c = p.art(x + 1, y + 3, w - 2, art_h, art, cb=cb)
        if locked:
            p.pill(x + w - 12, y + art_h + 14, "sign in", "grey", 10.5, anchor="e")
        p.text(x + 16, y + art_h + 16, title.upper(), self.COND, title_px, P["fg"], maxw=w - 32 - (70 if locked else 0), tags=(tag,))
        p.wrap(x + 16, y + art_h + 18 + title_px * 1.25, line, self.TEXT, 14, P["muted"], w - 32,
               max(1, int((h - art_h - 30 - title_px * 1.25) // 19)), tags=(tag,))
        on = lambda e: (self.cv.itemconfigure(bg, fill=P["raised"]), self.cv.itemconfigure(top, fill=P["accent"]))   # noqa: E731
        off = lambda e: (self.cv.itemconfigure(bg, fill=P["panel"]), self.cv.itemconfigure(top, fill=P["line2"]))   # noqa: E731
        self.cv.tag_bind(tag, "<Enter>", on)
        self.cv.tag_bind(tag, "<Leave>", off)
        self.cv.tag_bind(tag, "<Button-1>", lambda e: self.click(cb))
        self.focus_add(tag, cb)
        c.bind("<Enter>", on)
        c.bind("<Leave>", off)

    def section_line(self, d, sid):
        k = d["contracts"]["items"]
        rp = getattr(self.mode, "rp", None)
        if rp is not None and sid in {s[0] for s in rp.SECTIONS}:     # 6.0: the Driver / Police tiles
            return rp.section_line(d, sid)
        if sid == "drive":
            parts = [f"Contracts {sum(i['done'] for i in k)}/{len(k)}" if k else "No contracts today"]
            if rp is not None and rp.section_line(d, "drive"):
                parts.append(rp.section_line(d, "drive"))
            if d["on"]["weekly"] and d["weekly"]["items"]:
                w = d["weekly"]["items"][0]
                parts.append(f"week {w['progress'] if w['progress'] is not None else '?'}/{w['goal']}")
            n = self._rail_count(d, "club")
            if n:
                parts.append(f"{n} bet{'s' if n > 1 else ''} for you")
            n = self._rail_count(d, "crew")
            if n:
                parts.append(f"{n} crew invite{'s' if n > 1 else ''}")
            return " · ".join(parts)
        if sid == "vehicles":
            if not d["private"]:
                return "Your garage, the dealer, titles and your plate (sign in)"
            return f"{len(d['garage'])} car{'s' if len(d['garage']) != 1 else ''}" + (f" · showing {d['title']}" if d["title"] else "") \
                + (f" · {d['plate']}" if d["plate"] else "")
        if sid == "story":
            ch = d["chapters"]
            parts = [f"Chapter {min(ch['current'], ch['total']) or 1} of {ch['total']}"] if d["on"]["chapters"] and ch["total"] else []
            if d.get("story"):                 # -- story --
                parts = [story_mod().line(d["story"])]
            if d["badges"]:
                parts.append(f"{sum(1 for b in d['badges'] if b['earned'])} of {len(d['badges'])} badges")
            return " · ".join(parts) or "Chapters, badges and your pay history"
        return f"Settings, key {self.mode.key}, how it works"

    def scr_home(self, d):
        P, p = self.pal, self.paint
        x, y, w = self.CX, self.CY, self.CW
        base = "#0c0f15"
        c = p.art(x, y, w, 196, "hero", base=base, dim=.55)
        self.hero_overlay(c, d, w)
        secs = menu_sections(self.mode)          # 6.0: six tiles (+ Driver, Police) while roleplay is on
        n = len(secs)
        tw, ty, th = (w - 12 * (n - 1)) / n, y + 208, 300
        for i, (sid, name, _l, _ic, _pg) in enumerate(secs):
            self.tile(x + i * (tw + 12), ty, tw, th, {"drive": "drive", "vehicles": "vehicles", "story": "story", "plus": "plus"}.get(sid, sid),
                      "+ More" if sid == "plus" else name, self.section_line(d, sid), lambda s=sid: self.mode.go("sec-" + s),
                      title_px=32 if n <= 4 else 26 if n == 5 else 22)
        ny = ty + th + 12
        self.card(x, ny, w, 64, accent=True)
        p.text(x + 18, ny + 32, "NEXT UP", self.HEAD, 11, P["accent"], anchor="w")
        nm = next_medal(d) if d["on"]["medals"] else None
        todo = next((i for i in d["contracts"]["items"] if not i["done"]), None)
        if nm:
            r = nm["route"]
            p.medal(x + 108, ny + 34, 12, nm["tier"])
            p.text(x + 132, ny + 32, f"{nm['tier']} on {r['route']}".upper(), self.COND, 18, P["fg"], anchor="w", maxw=300)
            p.text(x + 440, ny + 32, f"beat {fmt_lap(r['t'][nm['tier']])} · your best {fmt_lap(r['best'])} · {fmt_gap(nm['gap'])} to find",
                   self.TEXT, 13.5, P["muted"], anchor="w", maxw=w - 440 - 210)
            pay = d["medals"]["pay"].get(nm["tier"])
            if pay:
                p.text(x + w - 150, ny + 32, "+" + fmt_money(d["currency"], pay), self.HEAD, 13, P["money"], anchor="e")
            p.button(x + w - 140, ny + 14, 128, 36, "Show route", lambda: self._show_route(r["route"]))
        elif todo:
            p.text(x + 108, ny + 32, todo["title"].upper(), self.COND, 18, P["fg"], anchor="w", maxw=w - 108 - 300)
            p.text(x + w - 150, ny + 32, "+" + fmt_money(d["currency"], todo["money"]), self.HEAD, 13, P["money"], anchor="e")
            p.button(x + w - 140, ny + 14, 128, 36, "Contracts", lambda: self.mode.go("contracts"))
        else:
            p.text(x + 108, ny + 32, "Drive a free-roam route on the Nords server: every finish pays." if d["known"]
                   else "Your career starts with your first finish on the Nords free roam.", self.TEXT, 14, P["muted"], anchor="w",
                   maxw=w - 130)

    def _show_route(self, route):
        nav = self.mode.nav
        routes = self.mode.data()["medals"]["routes"]
        idx = next((i for i, r in enumerate(routes) if r["route"] == route), 0)
        nav.sel["route"] = route
        nav.page["medals"] = idx // 9
        self.mode.go("medals")

    def scr_section(self, d, sid):
        secs = menu_sections(self.mode)
        sid = menu_sec_of(sid, secs)              # 6.2: "sec-you" opens You & story while merged
        sec = next((s for s in secs if s[0] == sid), MENU_SECTIONS[0])
        lines = self._page_lines(d)
        rp = getattr(self.mode, "rp", None)
        if rp is not None:
            lines.update(rp.page_lines(d))
        x, y, w = self.CX, self.CY, self.CW
        pages = menu_pages(d, sec[0], secs)       # 3 tiles; 4 under Drive while crews are on; + Jobs, GPS with roleplay
        n = max(1, len(pages))
        cols = n if n <= 4 else 3                 # 5 or 6 tiles: two rows of three
        rows = -(-n // cols)
        tw, th = (w - 12 * (cols - 1)) / cols, (400 - 12 * (rows - 1)) / rows
        for i, (target, label, art) in enumerate(pages):
            locked = not d["private"] and target.split(":")[0] in MENU_NEEDS_SIGNIN
            r, col = divmod(i, cols)
            self.tile(x + col * (tw + 12), y + r * (th + 12), tw, th, art, label, lines.get(target, ""), lambda t=target: self.mode.go(t),
                      art_h=230 if n <= 3 else 200 if rows == 1 else 96, locked=locked, title_px=28 if n <= 3 else 23 if rows == 1 else 21)
        hint = {"drive": "Contracts and weekly challenges pay automatically from the server log; medals pay once per route.",
                "vehicles": "Your garage is your collection for now, shown on your card. From 6.2 the server links the car you drive.",
                "story": "Chapter goals tick off by themselves a minute or two after you finish.",
                "plus": f"{self.mode.key} opens and closes this menu; Esc goes back. Tab or the arrow keys move, Enter picks."}.get(sid, "")
        if sid == "vehicles" and _dct(d.get("rent")).get("on"):      # 2026-12-20 (6.2, CARS 4.2)
            hint = say62(d["texts"], "garage_hint")
        self.paint.wrap(x, y + 420, hint, self.TEXT, 13.5, self.pal["muted"], w, 2)

    def _page_lines(self, d):
        k = d["contracts"]["items"]
        m = d["medals"]["counts"]
        ch = d["chapters"]
        out = {"contracts": f"{sum(i['done'] for i in k)} of {len(k)} done today" if k else "No contracts today",
               "medals": f"{m['gold']} gold · {m['silver']} silver · {m['bronze']} bronze" if d["on"]["medals"] else "Medal times: not switched on yet",
               "club": "Club races, race bets, backing drivers and sponsor deals" if d["backs"]["show"]
               else "Club races, race bets and sponsor deals", "garage:cars": f"{len(d['garage'])} car{'' if len(d['garage']) == 1 else 's'} in your collection" if d["private"]
               else "Your cars (sign in)",
               "garage:dealer": f"{len(d['cars'])} EVO cars in {len(d['classes'])} classes" if d["cars"] else "Buy cars for your collection",
               "garage:titles": (f"Showing {d['title']}" if d["title"] else "No title shown") + (f" · plate {d['plate']}" if d["plate"] else ""),
               "chapters": (f"Chapter {min(ch['current'], ch['total']) or 1} of {ch['total']}" if ch["total"] else "Story chapters")
               if d["on"]["chapters"] else "Story chapters: not switched on yet",
               "badges": f"{sum(1 for b in d['badges'] if b['earned'])} of {len(d['badges'])} earned" if d["badges"]
               else ("Newest: " + ", ".join(d["badges_latest"]) if d["badges_latest"] else "Badges to earn"),
               "history": (f"Last: {d['history'][0]['what']}" if d["history"] else "Your last payouts and purchases"),
               "settings": f"Menu key {self.mode.key} · accent {MENU_ACCENTS.get(self.mode.c.get('menu_accent'), MENU_ACCENTS['amber'])[2]}",
               "manual": "Earn, spend, medals, chapters, club races",
               "help": "What is wrong, what to do, what is new",            # -- first day --
               "web": "Your own page, Steam login: chilleddvs.com/evo/me"}
        if _dct(d.get("rent")).get("on"):           # 2026-12-20 (6.2, CARS 4.2): the car link's page lines
            if d["private"]:
                out["garage:cars"] = say62(d["texts"], "garage_count", n=len(d["garage"]))
            if d["cars"]:
                out["garage:dealer"] = say62(d["texts"], "dealer_count", n=len(d["cars"]), k=len(d["classes"]))
        if d.get("story"):                          # -- story --
            out["chapters"] = story_mod().line(d["story"])
        cr = d["crew"]
        if cr["on"]:
            m, a, n = cr["mine"], cr["application"], len(cr["invites"])
            out["crew"] = (f"{m['name']}" + (f" [{m['tag']}]" if m["tag"] else "") + f" · {m['size']} of {m['max']} drivers"
                           + (" · you lead it" if m["lead"] else "") if m else
                           f"Applied to {a['name']}" if a and a["state"] == "pending" else
                           f"{n} invite{'s' if n != 1 else ''} for you" if n else
                           f"Not in a crew yet · {len(cr['finder'])} crew{'s' if len(cr['finder']) != 1 else ''} to join, "
                           "or found your own")
        return out

    def scr_contracts(self, d):
        P, p = self.pal, self.paint
        x, y = self.CX, self.CY
        lw, rx, rw = 560, self.CX + 572, self.CW - 572
        k = d["contracts"]
        left = f" · new contracts in {fmt_left(k['left'])}" if k["left"] is not None else ""
        self.colhead(x, y, lw, "Today", (k["date"] or "") + left)
        if not k["items"]:
            self.notice(x, y + 32, lw, 150, "No contracts today", "The daily contracts start with the first route of the day."
                        if d["known"] else "Your contracts show here once your career has started.", "drive")
        for n, i in enumerate(k["items"][:3]):
            cy = y + 32 + n * 134
            self.card(x, cy, lw, 124)
            if i["done"]:
                p.rect(x + 16, cy + 18, 34, 34, P["money"], r=17)
                p.icon(x + 33, cy + 35, "check", 15, P["k"])
            else:
                p.rect(x + 16, cy + 18, 34, 34, P["raised"], outline=P["line2"], r=17)
                p.text(x + 33, cy + 35, str(n + 1), self.COND, 18, P["fg"], anchor="center")
            tx = x + 66
            wpill = p.pill(tx, cy + 16, i["tag"], "accent", 10.5)
            if i["done"]:
                p.text(tx + wpill + 10, cy + 25, f"DONE {i['at']}".strip(), self.HEAD, 11.5, P["money"], anchor="w")
            elif i["by"]:
                p.text(tx + wpill + 10, cy + 25, f"{i['by']} driver{'s' if i['by'] != 1 else ''} did it today", self.TEXT, 12, P["dim"], anchor="w")
            p.text(tx, cy + 42, i["title"], self.TEXT, 15.5, P["fg"], maxw=lw - 90, bold=True)
            prog = i["progress"]
            p.bar(tx, cy + 76, lw - 90, 7, _frac(prog or 0, i["goal"]), P["money"] if i["done"] else None)
            p.text(tx, cy + 92, f"{prog if prog is not None else '?'} / {i['goal']}", self.TEXT, 12.5, P["muted"])
            p.text(x + lw - 24, cy + 92, f"{fmt_money(d['currency'], i['money'])} · {i['xp']} XP", self.HEAD, 12.5, P["money"], anchor="ne")
        if k["items"]:
            sy = y + 32 + 3 * 134
            self.card(x, sy, lw, 74)
            done = sum(1 for i in k["items"] if i["done"])
            p.text(x + 18, sy + 14, f"{done} of {len(k['items'])} done", self.COND, 18, P["fg"])
            p.text(x + 200, sy + 16, f"{fmt_money(d['currency'], k['earned'])} earned from contracts today", self.TEXT, 13, P["muted"], maxw=lw - 220)
            p.text(x + 18, sy + 44, "Same contracts for every driver; they pay automatically from the server log.", self.TEXT, 12.5,
                   P["dim"], maxw=lw - 36)
        # this week + sponsor
        wk = d["weekly"]
        if not d["on"]["weekly"]:
            self.colhead(rx, y, rw, "This week")
            self.notice(rx, y + 32, rw, 130, "Not switched on yet", "Weekly challenges start when the server switches them on.", "lock")
            wy = y + 172
        else:
            self.colhead(rx, y, rw, "This week", (wk["label"] or "") + (f" · ends in {fmt_left_long(wk['left'])}" if wk["left"] is not None else ""))
            wy = y + 32
            if not wk["items"]:
                self.notice(rx, wy, rw, 110, "Nothing this week", "This week's challenges show here.", "drive")
                wy += 120
            for i in wk["items"][:3]:
                self.card(rx, wy, rw, 76)
                p.text(rx + 16, wy + 12, i["title"], self.TEXT, 14, P["fg"], maxw=rw - 130, bold=True)
                p.text(rx + rw - 16, wy + 12, fmt_money(d["currency"], i["money"]), self.HEAD, 13, P["money"], anchor="ne")
                p.bar(rx + 16, wy + 40, rw - 32, 6, _frac(i["progress"] or 0, i["goal"]), P["money"] if i["done"] else None)
                p.text(rx + 16, wy + 52, f"{i['progress'] if i['progress'] is not None else '?'} / {i['goal']}", self.TEXT, 12, P["muted"])
                p.text(rx + rw - 16, wy + 52, f"{i['xp']} XP", self.TEXT, 12, P["muted"], anchor="ne")
                wy += 84
        sy = wy + 10
        self.colhead(rx, sy, rw, "Your sponsor", "this week" if d["on"]["sponsors"] else "")
        sp = d["sponsor"]
        if not d["on"]["sponsors"]:
            self.notice(rx, sy + 32, rw, 120, "Not switched on yet", "Sponsor deals start when the server switches them on.", "lock")
        elif not sp["name"]:
            self.notice(rx, sy + 32, rw, 130, "No sponsor", "Sign a sponsor deal: a weekly bonus when you meet its terms.", "drive",
                        ("Sponsors", lambda: self.mode.go("club:sponsors")))
        else:
            self.card(rx, sy + 32, rw, 150)
            p.art(rx + 1, sy + 33, 108, 148, "sponsor")
            tx = rx + 124
            p.text(tx, sy + 46, sp["name"], self.COND, 20, P["fg"], maxw=rw - 140)
            ty = sy + 76
            for t in sp["terms"][:2]:
                p.text(tx, ty, t["text"], self.TEXT, 12.5, P["muted"], maxw=rw - 140)
                p.bar(tx, ty + 20, rw - 140 - 60, 6, _frac(t["have"], t["need"]), P["money"] if t["ok"] else None)
                p.text(rx + rw - 16, ty + 16, f"{t['have']}/{t['need']}", self.TEXT, 12, P["muted"], anchor="ne")
                ty += 34
            p.button(rx + rw - 120, sy + 140, 104, 30, "Sponsors", lambda: self.mode.go("club:sponsors"), "ghost", 11.5)

    def scr_medals(self, d):
        P, p = self.pal, self.paint
        x, y = self.CX, self.CY
        nav = self.mode.nav
        md = d["medals"]
        gw = 656
        if not d["on"]["medals"]:
            return self.notice(x, y, self.CW, 160, "Medal times are not switched on yet",
                               "Every route will get a bronze, silver and gold time; a medal pays once per route.", "lock")
        cx = x
        for t in ("gold", "silver", "bronze"):
            p.medal(cx + 12, y + 18, 10, t)
            tt = p.text(cx + 28, y + 18, f"{md['counts'][t]}", self.COND, 20, P["fg"], anchor="w")
            p.text(self.cv.bbox(tt)[2] / self.S + 6, y + 19, t, self.TEXT, 13, P["muted"], anchor="w")
            cx += 110
        routes = md["routes"]
        if not d["private"]:
            return self.notice(x, y + 48, self.CW, 160, "Sign in to see every route",
                               'Sign in with Steam (F7 > Settings) to see your medal times.', "key", ("How to sign in", lambda: self.mode.go("settings")))
        p.text(x + gw, y + 19, f"driven {sum(1 for r in routes if r['best'])} of {len(routes)} routes", self.TEXT, 13, P["muted"], anchor="e")
        items, page, pages = page_slice(routes, 9, nav.page.get("medals", 0))
        nav.page["medals"] = page
        self._pager = ("medals", pages)
        sel = next((r for r in routes if r["route"] == nav.sel.get("route")), None) or (items[0] if items else None)
        tw, th = (gw - 20) / 3, 148
        for n, r in enumerate(items):
            tx, ty = x + (n % 3) * (tw + 10), y + 42 + (n // 3) * (th + 10)
            on = sel is r
            tag = self.tag()
            bg = p.rect(tx, ty, tw, th, P["raised"] if on else P["panel"], outline=P["accent"] if on else P["line"], r=8, tags=(tag,))
            p.pill(tx + 12, ty + 12, r["kind"] or "Route", "accent" if r["kind"] == "Race" else "grey", 10)
            p.medal(tx + tw - 26, ty + 26, 13, r["tier"])
            p.text(tx + 12, ty + 50, r["route"], self.COND, 18, P["fg"] if r["best"] else P["muted"], maxw=tw - 24, tags=(tag,))
            p.text(tx + 12, ty + 78, fmt_lap(r["best"]) if r["best"] else "not driven yet", self.MONO, 14, P["fg"] if r["best"] else P["dim"], tags=(tag,))
            if not r["best"]:
                nx = f"Bronze at {fmt_lap(r['t']['bronze'])}"
            elif r["tier"] == "gold":
                nx = "All medals on this route"
            elif not r["t"].get("bronze"):     # 6.2.1 (the owner 20/12): no medal times on this route yet
                nx = medal_wait(r)
            elif r["next"] and r["best"] > (r["t"].get(r["next"]) or 0):
                nx = f"{r['next'].capitalize()}: {fmt_gap(r['best'] - r['t'][r['next']])} to go"
            elif r["next"]:                    # 6.2.1 (the owner 20/12): a best from before the route had medal times
                nx = f"Drive it again: your best beats {medal_beaten(r)}"
            else:
                nx = ""
            p.text(tx + 12, ty + 112, nx, self.TEXT, 12.5, P["muted"], maxw=tw - 24, tags=(tag,))
            p.bind(tag, lambda rr=r: self._pick_route(rr["route"]), None if on else (bg, P["panel"], P["raised"]))
        py = y + 42 + 3 * (th + 10) + 2
        self.pager(x, py, gw, "medals", page, pages)
        # the detail column
        dx, dw = x + gw + 12, self.CW - gw - 12
        self.card(dx, y, dw, 620)
        if sel is None:
            p.wrap(dx + 20, y + 20, "No routes with medal times yet.", self.TEXT, 14, P["muted"], dw - 40, 2)
            return
        p.pill(dx + 20, y + 18, sel["kind"] or "Route", "accent" if sel["kind"] == "Race" else "grey", 10.5)
        p.text(dx + 20, y + 48, sel["route"].upper(), self.COND, 26, P["fg"], maxw=dw - 40)
        self.card(dx + 16, y + 90, dw - 32, 70)
        p.medal(dx + 46, y + 128, 16, sel["tier"])
        p.text(dx + 76, y + 104, "YOUR BEST", self.HEAD, 10.5, P["muted"])
        p.text(dx + 76, y + 120, fmt_lap(sel["best"]), self.MONO, 22, P["fg"], bold=True)
        ly = y + 176
        have = MEDAL_RANK.get(sel["tier"], 0)  # 6.2.1 (the owner 20/12): the career's medal, never "the best beats it"
        for t in ("gold", "silver", "bronze"):
            got = have >= MEDAL_RANK[t]
            beats = bool(sel["best"]) and bool(sel["t"][t]) and sel["best"] <= sel["t"][t]
            self.card(dx + 16, ly, dw - 32, 64)
            if got:
                p.rect(dx + 16, ly + 4, 3, 56, P["money"])
            p.medal(dx + 44, ly + 34, 13, t)
            p.text(dx + 70, ly + 14, t.upper(), self.COND, 18, P["fg"])
            if got:
                note = "earned"
            elif not sel["t"][t]:              # 6.2.1 (the owner 20/12: "133.521 s to go" on a route without times)
                note = medal_wait(sel).lower()
            elif beats:
                note = "drive it again: your best beats it"
            elif sel["best"]:
                note = f"{fmt_gap(sel['best'] - sel['t'][t])} to go"
            else:
                note = "not driven yet"
            p.text(dx + 70, ly + 38, note, self.TEXT, 12.5,
                   P["money"] if got else (P["warn"] if sel["best"] and sel["t"][t] else P["muted"]))
            p.text(dx + dw - 32, ly + 14, fmt_lap(sel["t"][t]), self.MONO, 15, P["fg"], anchor="ne")
            pay = d["medals"]["pay"].get(t)
            p.text(dx + dw - 32, ly + 38, "paid" if got else (f"+{fmt_money(d['currency'], pay)}" if pay else ""), self.TEXT, 12,
                   P["muted"] if got else P["money"], anchor="ne")
            ly += 72
        p.wrap(dx + 20, ly + 14, 'Beat the time, get the medal. Each medal pays once per route.', self.TEXT, 12.5, P["muted"], dw - 40, 6)

    def _pick_route(self, route):
        self.mode.nav.sel["route"] = route
        self.render()

    def pager(self, x, y, w, key, page, pages):
        P, p = self.pal, self.paint
        if pages <= 1:
            return
        p.button(x, y, 40, 30, "<", (lambda: self._turn(key, -1, pages)) if page > 0 else None, "ghost", 13, icon="left")
        p.text(x + 54, y + 15, f"Page {page + 1} / {pages}", self.TEXT, 13, P["muted"], anchor="w")
        for i in range(min(pages, 12)):
            p.rect(x + 150 + i * 14, y + 11, 8, 8, P["accent"] if i == page else P["line2"], r=4)
        p.button(x + w - 40, y, 40, 30, ">", (lambda: self._turn(key, 1, pages)) if page < pages - 1 else None, "ghost", 13, icon="right")

    def _turn(self, key, delta, pages):
        self.mode.nav.turn(key, delta, pages)
        self.render()

    def scr_chapters(self, d):
        P, p = self.pal, self.paint
        x, y, w = self.CX, self.CY, self.CW
        ch = d["chapters"]
        # -- story --
        if d.get("story"):
            if not (d["on"]["chapters"] and self.mode.nav.sel.get("old_chapters")):
                return story_mod().draw(self, d, self.mode.story_calls(), self.mode.clock(), self.mode.story_voice())
        # -- story --
        if not d["on"]["chapters"]:
            return self.notice(x, y, w, 160, "Story chapters are not switched on yet",
                               "Five chapters with a few goals each; the goals tick off by themselves from the server log.", "lock")
        items = ch["items"]
        if not items:
            if d.get("story"):                     # -- story --
                self.mode.nav.sel.pop("old_chapters", None)
            return self.notice(x, y, w, 160, "No chapters yet", "The chapters show here once the server sends them.", "book")
        nav = self.mode.nav
        cur = next((c for c in items if c["n"] == nav.sel.get("chapter")), None) or next((c for c in items if c["state"] == "current"), None) or items[-1]
        # the map
        mc = self.tk.Canvas(self.cv, width=int(w * self.S), height=int(178 * self.S), bg=P["sky"], highlightthickness=0, bd=0)
        self.cv.create_window(x * self.S, y * self.S, window=mc, anchor="nw", tags=("art",))
        p.kids.append(mc)
        k = w / 1008 * self.S
        X = lambda v: v * k                                                       # noqa: E731
        Y = lambda v: v * self.S                                                  # noqa: E731
        mc.create_polygon(*[c for pt in "0,150 160,130 330,148 520,126 700,150 880,128 1008,140 1008,176 0,176".split()
                            for c in (X(float(pt.split(",")[0])), Y(float(pt.split(",")[1])))], fill=P["h2"], outline="")
        path = [c for pt in "30,140 110,96 200,70 300,62 390,74 500,112 600,96 700,58 800,66 880,92 990,72".split()
                for c in (X(float(pt.split(",")[0])), Y(float(pt.split(",")[1])))]
        mc.create_line(path, fill=P["road"], width=max(2, Y(14)), capstyle="round", joinstyle="round", smooth=True)
        mc.create_line(path, fill=P["line2"], width=max(1, Y(2)), dash=(6, 5), smooth=True)
        spots = [(110, 96), (300, 62), (500, 112), (700, 58), (880, 92)]
        fn = self.font(self.COND, 15, True)
        for i, c in enumerate(items[:5]):
            cx, cy = X(spots[i][0]), Y(spots[i][1])
            r = Y(20)
            if c is cur:
                mc.create_oval(cx - Y(27), cy - Y(27), cx + Y(27), cy + Y(27), outline=P["accent"], width=max(1, Y(2)))
            if c["state"] == "done":
                mc.create_oval(cx - r, cy - r, cx + r, cy + r, fill=P["accent"], width=0)
                mc.create_text(cx, cy, text=MENU_ICON["check"] if self.ICONF else "v", font=self.font(self.ICONF or self.HEAD, 15),
                               fill=P["k"])
            elif c["state"] == "current":
                mc.create_oval(cx - r, cy - r, cx + r, cy + r, fill=P["panel"], outline=P["accent"], width=max(1, Y(4)))
                mc.create_text(cx, cy, text=str(c["n"]), font=self.font(self.COND, 20, True), fill=P["accent"])
            else:
                mc.create_oval(cx - r, cy - r, cx + r, cy + r, fill=P["raised"], outline=P["line2"], width=max(1, Y(2)))
                mc.create_text(cx, cy, text=MENU_ICON["lock"] if self.ICONF else "#", font=self.font(self.ICONF or self.HEAD, 13),
                               fill=P["muted"])
            ty = cy - Y(32) if spots[i][1] > 90 else cy + Y(32)
            mc.create_text(cx, ty, text=self.paint.fit(f"{c['n']} · {c['name'].upper()}", fn, X(190)), font=fn,
                           fill=P["muted"] if c["state"] == "locked" else P["fg"], anchor="center")
        mc.bind("<Button-1>", lambda e, cc=items[:5]: self._pick_chapter(e, cc, spots, k))
        self._side = lambda delta, cc=items[:5], n=cur["n"]: self._step_chapter(cc, n, delta)
        # the chapter
        ly, lw = y + 190, 600
        self.card(x, ly, lw, 430)
        state = {"done": "done", "current": "now playing", "locked": "locked"}[cur["state"]]
        p.text(x + 20, ly + 18, f"CHAPTER {cur['n']} OF {ch['total'] or len(items)} · {state.upper()}", self.HEAD, 11, P["accent"])
        p.text(x + 20, ly + 38, cur["name"].upper(), self.COND, 30, P["fg"] if cur["state"] != "locked" else P["muted"], maxw=lw - 40)
        used = p.wrap(x + 20, ly + 80, cur["text"], self.TEXT, 13.5, P["muted"], lw - 40, 3)
        gy = ly + 92 + used
        for g in cur["goals"][:5]:
            done = g["done"]
            p.rect(x + 20, gy, 22, 22, P["money"] if done else P["raised"], outline="" if done else P["line2"], r=5)
            if done:
                p.icon(x + 31, gy + 11, "check", 11, P["k"])
            p.text(x + 54, gy + 2, g["text"], self.TEXT, 14, P["fg"] if not done else P["muted"], maxw=lw - 160)
            p.text(x + lw - 20, gy + 2, f"{min(g['progress'], g['target'])} / {g['target']}", self.TEXT, 13, P["muted"], anchor="ne")
            if g["target"] > 1 and not done:
                p.bar(x + 54, gy + 24, lw - 160, 5, _frac(g["progress"], g["target"]))
            gy += 50 if g["target"] > 1 and not done else 40
        rx, rw = x + lw + 12, w - lw - 12
        self.card(rx, ly, rw, 132)
        p.text(rx + 18, ly + 16, "CHAPTER REWARD", self.COND, 18, P["fg"])
        p.text(rx + 18, ly + 46, f"{fmt_money(d['currency'], cur['money'])} · {cur['xp']} XP", self.COND, 30, P["money"], maxw=rw - 36)
        if cur["title"]:
            p.text(rx + 18, ly + 90, f"+ title {cur['title']}", self.TEXT, 13, P["muted"], maxw=rw - 36)
        self.card(rx, ly + 144, rw, 132)
        n_ok = sum(1 for g in cur["goals"] if g["done"])
        n_all = max(1, len(cur["goals"]))
        cxr, cyr, rr = rx + 66, ly + 210, 34
        self.cv.create_oval((cxr - rr) * self.S, (cyr - rr) * self.S, (cxr + rr) * self.S, (cyr + rr) * self.S, outline=P["line"], width=7 * self.S)
        if n_ok:
            self.cv.create_arc((cxr - rr) * self.S, (cyr - rr) * self.S, (cxr + rr) * self.S, (cyr + rr) * self.S, start=90,
                               extent=-359.9 * n_ok / n_all, style="arc", outline=P["accent"], width=7 * self.S)
        p.text(cxr, cyr, f"{n_ok}/{n_all}", self.COND, 20, P["fg"], anchor="center")
        p.text(rx + 118, ly + 166, {"done": "CHAPTER DONE", "current": "GOALS DONE", "locked": "LOCKED"}[cur["state"]], self.COND, 18, P["fg"])
        p.wrap(rx + 118, ly + 192, {"done": "Reward paid. Every goal still counts for your badges.",
                                     "current": "Goals tick off by themselves from the server log, a minute or two after you finish.",
                                     "locked": "Finish the chapter before it first."}[cur["state"]], self.TEXT, 12.5, P["muted"], rw - 136, 4)
        self.card(rx, ly + 288, rw, 142)
        p.text(rx + 18, ly + 304, "THEN", self.COND, 18, P["fg"])
        nxt = next((c for c in items if c["n"] == cur["n"] + 1), None)
        p.text(rx + 18, ly + 336, f"Chapter {nxt['n']} · {nxt['name']}".upper() if nxt else "THE END, FOR NOW", self.COND, 20, P["fg"], maxw=rw - 36)
        p.wrap(rx + 18, ly + 368, "One chapter at a time; you never lose a chapter you finished.", self.TEXT, 12.5, P["muted"], rw - 36, 3)
        if d.get("story"):                         # -- story --
            story_mod().draw_back(self)

    def _step_chapter(self, items, n, delta):
        """Left / Right on the chapters screen (5.1): the previous / next chapter on the map."""
        ns = [c["n"] for c in items]
        i = ns.index(n) if n in ns else 0
        self.mode.nav.sel["chapter"] = ns[max(0, min(len(ns) - 1, i + delta))]
        self.render()

    def _pick_chapter(self, e, items, spots, k):
        best = min(range(len(items)), key=lambda i: (spots[i][0] * k - e.x) ** 2 + (spots[i][1] * self.S - e.y) ** 2)
        self.mode.nav.sel["chapter"] = items[best]["n"]
        self.render()

    def tabs(self, key, tabs, right=""):
        P, p = self.pal, self.paint
        x, y = self.CX, self.CY
        nav = self.mode.nav
        cur = nav.tab.get(key)
        tx = x
        for tid, label, extra in tabs:
            on = cur == tid
            f = self.font(self.HEAD, 14)
            tw = (f.measure(label.upper()) + (f.measure(str(extra)) + 10 * self.S if extra else 0)) / self.S + 32
            tag = self.tag()
            bg = p.rect(tx, y, tw, 40, P["raised"] if on else P["bg"], outline=P["line"] if on else "", r=6, tags=(tag,))
            p.text(tx + 16, y + 20, label.upper(), self.HEAD, 14, P["fg"] if on else P["muted"], anchor="w", tags=(tag,))
            if extra:
                p.text(tx + tw - 16, y + 20, str(extra), self.HEAD, 12, P["accent"], anchor="e", tags=(tag,))
            if on:
                p.rect(tx + 10, y + 37, tw - 20, 3, P["accent"])
            p.bind(tag, lambda t=tid: self._tab(key, t), None if on else (bg, P["bg"], P["panel"]))
            tx += tw + 6
        p.rect(x, y + 44, self.CW, 1, P["line"])
        if right:
            t = p.text(x + self.CW, y + 20, right, self.COND, 18, P["fg"], anchor="e")
            bx = self.cv.bbox(t)
            if bx:
                p.text(bx[0] / self.S - 8, y + 21, "Wallet", self.TEXT, 12.5, P["muted"], anchor="e")

    def _tab(self, key, tid):
        self.mode.nav.tab[key] = tid
        self.render()

    def _can_act(self, d):
        """-> (allowed, why not): buttons that spend or change something."""
        ns = d.get("net") or {}
        if not d["private"]:
            return False, "sign in first"
        if ns.get("actions") == "off":
            return False, "buying in the app is not switched on yet: use chilleddvs.com/evo/me"
        return True, ""

    def act_note(self, d, y, w=None):
        ok, why = self._can_act(d)
        w = w or self.CW
        if not ok and d["private"]:
            self.paint.rect(self.CX, y, w, 34, mix(self.pal["warn"], self.pal["panel"], .12), outline=mix(self.pal["warn"], self.pal["panel"], .5), r=6)
            self.paint.icon(self.CX + 20, y + 17, "warn", 13, self.pal["warn"])
            self.paint.wrap(self.CX + 38, y + (9 if w == self.CW else 3), why[0].upper() + why[1:] + ". You can still look around here.",
                            self.TEXT, 12.5, self.pal["warn"], w - 50, 1 if w == self.CW else 2)

    def scr_garage(self, d):
        P, p = self.pal, self.paint
        x, y, w = self.CX, self.CY, self.CW
        nav = self.mode.nav
        self.tabs("garage", (("cars", "My cars", len(d["garage"])), ("dealer", "Dealer", ""), ("titles", "Titles & plate", "")),
                  fmt_money(d["currency"], d["money"]))
        ok, _why = self._can_act(d)
        t = nav.tab.get("garage")
        top = y + 56
        if t in ("cars", "dealer") and garage62(d):     # 2026-12-20 (6.2): the car link and police2; else 6.1 exactly
            return (self._cars62 if t == "cars" else self._dealer62)(d, top, ok)
        if t == "cars":
            cars = d["garage"]
            cells = cars + [None]
            items, page, pages = page_slice(cells, 8, nav.page.get("cars", 0))
            nav.page["cars"] = page
            self._pager = ("cars", pages)
            tw, th = (w - 36) / 4, 226
            for n, g in enumerate(items):
                tx, ty = x + (n % 4) * (tw + 12), top + (n // 4) * (th + 10)
                if g is None:
                    tag = self.tag()
                    bg = p.rect(tx, ty, tw, th, P["panel"], outline=P["line2"], r=8, tags=(tag,))
                    p.icon(tx + tw / 2, ty + 80, "plus", 30, P["accent"], tags=(tag,))
                    label = "FREE STARTER CAR" if not d["starter_claimed"] else "BUY ANOTHER CAR"
                    p.text(tx + tw / 2, ty + 130, label, self.COND, 20, P["fg"], anchor="center", maxw=tw - 20, tags=(tag,))
                    p.text(tx + tw / 2, ty + 160, f"{len(d['cars'])} EVO cars at the dealer", self.TEXT, 12.5, P["muted"], anchor="center", tags=(tag,))
                    p.bind(tag, lambda: self._tab("garage", "dealer"), (bg, P["panel"], P["raised"]))
                    continue
                self.card(tx, ty, tw, th)
                p.art(tx + 1, ty + 1, tw - 2, 104, "car_" + (g["class"] if ("car_" + g["class"]) in MENU_ART else "sports"))
                p.text(tx + 14, ty + 116, g["name"], self.COND, 18, P["fg"], maxw=tw - 28)
                wp = p.pill(tx + 14, ty + 146, g["class"] or "car", "grey", 10)
                p.text(tx + 22 + wp, ty + 156, "free starter car" if g["starter"] else f"paid {fmt_money(d['currency'], g['paid'])}",
                       self.TEXT, 12, P["muted"], anchor="w", maxw=tw - 40 - wp)
                if g["starter"]:
                    p.text(tx + 14, ty + 194, "not for sale", self.TEXT, 12, P["dim"], anchor="w")
                else:
                    p.text(tx + 14, ty + 194, f"sells for {fmt_money(d['currency'], int(g['paid'] * d['sell_back']))}", self.TEXT, 12,
                           P["muted"], anchor="w", maxw=tw - 110)
                    p.button(tx + tw - 84, ty + 180, 70, 28, "Sell", (lambda gid=g["id"]: self.mode.ask("sell_car", {"car": gid})) if ok else None,
                             "bad", 11.5)
            py = top + 2 * (th + 10)
            if pages > 1:
                self.pager(x, py, w, "cars", page, pages)
            else:
                p.icon(x + 10, py + 16, "warn", 13, P["warn"])
                # 6.1 (2026-12-20, DECISIONS D3): the server can see your car; linking it to the garage comes with 6.2
                p.text(x + 28, py + 16, 'Your cars. Own, rent or borrow one to drive it in the career.', self.TEXT, 12.5, P["muted"], anchor="w", maxw=w - 30)
            self.act_note(d, py + 42)
        elif t == "dealer":
            classes = d["classes"] or [{"id": c, "name": c.title(), "price": 0} for c in sorted({c["class"] for c in d["cars"]})]
            cls = nav.sel.get("dclass") or (d["starter_class"] if not d["starter_claimed"] and d["starter_class"] else (classes[0]["id"] if classes else ""))
            cx = x
            for c in classes:
                cx += self.paint.chip(cx, top, c["name"], c["id"] == cls, lambda cid=c["id"]: self._dclass(cid),
                                      fmt_money(d["currency"], c["price"]) if c["price"] else "") + 8
            lst = [c for c in d["cars"] if c["class"] == cls]
            items, page, pages = page_slice(lst, 8, nav.page.get("dealer", 0))
            nav.page["dealer"] = page
            self._pager = ("dealer", pages)
            tw, th = (w - 36) / 4, 210
            owned = {g["id"] for g in d["garage"]}
            for n, c in enumerate(items):
                tx, ty = x + (n % 4) * (tw + 12), top + 42 + (n // 4) * (th + 10)
                self.card(tx, ty, tw, th)
                p.art(tx + 1, ty + 1, tw - 2, 96, "car_" + (c["class"] if ("car_" + c["class"]) in MENU_ART else "sports"))
                p.text(tx + 14, ty + 106, c["name"], self.COND, 18, P["fg"], maxw=tw - 28)
                p.text(tx + 14, ty + 134, f"{c['class']} class", self.TEXT, 12, P["muted"])
                free = not d["starter_claimed"] and c["class"] == d["starter_class"]
                p.text(tx + 14, ty + 178, "FREE" if free else fmt_money(d["currency"], c["price"]), self.COND, 20, P["money"] if free else P["fg"], anchor="w")
                if c["id"] in owned:
                    p.pill(tx + tw - 14, ty + 168, "owned", "ok", 10.5, anchor="e")
                elif free:
                    p.button(tx + tw - 98, ty + 162, 84, 30, "Take it", (lambda cid=c["id"]: self.mode.ask("starter_car", {"car": cid})) if ok else None, px=11.5)
                elif c["price"] > d["money"] and d["private"]:
                    p.button(tx + tw - 128, ty + 162, 114, 30, f"Need {fmt_money(d['currency'], c['price'] - d['money'])}", None, px=11)
                else:
                    p.button(tx + tw - 84, ty + 162, 70, 30, "Buy", (lambda cid=c["id"]: self.mode.ask("buy_car", {"car": cid})) if ok else None, px=11.5)
            py = top + 42 + 2 * (th + 10)
            if pages > 1:
                self.pager(x, py, w, "dealer", page, pages)
            else:
                p.text(x, py + 14, f"Sell back for {int(d['sell_back'] * 100)} % of what you paid. One free starter car per driver"
                       + (f" ({d['starter_class']} class)." if d["starter_class"] else "."), self.TEXT, 12.5, P["muted"], maxw=w)
            self.act_note(d, py + 40)
        else:
            lw = 430
            self.card(x, top, lw, 300)
            p.text(x + 20, top + 18, "NUMBER PLATE", self.COND, 20, P["fg"])
            p.plate(x + lw / 2, top + 76, d["plate"] or "-", 30, anchor="center")
            p.button(x + lw / 2 - 110, top + 160, 220, 38, f"Change · {fmt_money(d['currency'], d['plate_price'])}",
                     self._plate_box if ok else None)
            p.wrap(x + 24, top + 214, "1 to 8 letters, digits, spaces or dashes. Shown on the career board and your card.", self.TEXT,
                   12.5, P["muted"], lw - 48, 3)
            rx, rw = x + lw + 12, w - lw - 12
            self.card(rx, top, rw, 562)
            p.text(rx + 20, top + 18, "TITLES", self.COND, 20, P["fg"])
            ty = top + 52
            shown = d["title_id"]
            rows = d["titles"][:12]
            for t in rows:
                p.rect(rx + 16, ty + 39, rw - 32, 1, P["line"])
                p.text(rx + 20, ty + 10, t["name"], self.TEXT, 14, P["fg"] if t["owned"] else P["muted"], maxw=rw - 330, bold=True)
                p.text(rx + rw - 200, ty + 11, "owned" if t["owned"] else ("from the story" if t["story"] else fmt_money(d["currency"], t["price"])),
                       self.TEXT, 12.5, P["muted"], anchor="ne")
                if shown and t["id"] == shown:
                    tw = p.pill(rx + rw - 20, ty + 8, "shown", "accent", 10.5, anchor="e")
                    p.button(rx + rw - 30 - tw - 70, ty + 5, 64, 26, "Hide", (lambda: self.mode.ask("set_title", {"title": ""})) if ok else None, "ghost", 10.5)
                elif t["owned"]:
                    p.button(rx + rw - 110, ty + 5, 90, 26, "Show", (lambda tid=t["id"]: self.mode.ask("set_title", {"title": tid})) if ok else None, "ghost", 10.5)
                elif t["story"]:
                    pass
                elif t["price"] > d["money"]:
                    p.button(rx + rw - 140, ty + 5, 120, 26, f"Need {fmt_money(d['currency'], t['price'] - d['money'])}", None, px=10.5)
                else:
                    p.button(rx + rw - 110, ty + 5, 90, 26, "Buy", (lambda tid=t["id"]: self.mode.ask("buy_title", {"title": tid})) if ok else None, px=10.5)
                ty += 40
            if not ok and d["private"]:
                self.act_note(d, top + 312, lw)

    def _dclass(self, cid):
        self.mode.nav.sel["dclass"] = cid
        self.mode.nav.page["dealer"] = 0
        self.render()

    def _plate_box(self):
        d = self.mode.data()
        self.mode.nav.modal = dict(confirm_for("plate", {"text": d["plate"] or ""}, d), action="plate", params={"text": d["plate"] or ""},
                                   entry="plate")
        self.render()

    # -- cars --
    def _this_car62(self, d, top, ok):
        """CARS 3.5: the This car strip from me.car (the position answers): name, state, [Rent today] [Buy] or
        [Take it free]. 50 px high."""
        P, p = self.pal, self.paint
        x, w, cash = self.CX, self.CW, (lambda n: fmt_money(d["currency"], n))
        self.card(x, top, w, 50)
        p.text(x + 16, top + 7, "THIS CAR", self.HEAD, 11, P["muted"])
        car = self.mode.me_car()
        if car is None:
            p.text(x + 16, top + 22, "No car linked yet", self.COND, 19, P["fg"], maxw=300)
            p.text(x + 330, top + 33, "Drive on the Nords free roam with Share my drive on: the server links the car you drive.",
                   self.TEXT, 12.5, P["muted"], anchor="w", maxw=w - 346)
            return
        st = car["state"]
        p.text(x + 16, top + 22, car["name"] or "Car not recognised", self.COND, 19, P["fg"], maxw=330)
        label, kind = {"own": ("yours", "ok"), "starter": ("your free starter", "ok"), "rented": ("rented until midnight", "ok"),
                       "borrowed": ("borrowed · standard pay", "grey"),
                       "unknown": ("not recognised · standard pay", "grey")}[st]
        p.pill(x + 360, top + 16, label, kind, 10.5)
        dealer = _car_of(d, car["id"]) if car["id"] else None
        if not dealer or st in ("own", "starter", "unknown"):
            return
        bx = x + w - 16
        if any(x2["car"] == dealer["id"] for x2 in d["plates"]["impounded"]):
            # 2026-12-20 (6.2 review, K52): your own model is in the impound (so it counts as borrowed): release it,
            # never buy, rent or take it again (the website refuses buy and starter for an impounded id)
            fee = release_fee(d, dealer["id"])
            p.pill(bx - 178, top + 16, "in the impound", "bad", 10.5, anchor="e")
            p.button(bx - 170, top + 9, 170, 32, f"Release · {cash(fee)}",
                     (lambda: self.mode.ask("impound_release", {"car": dealer["id"]})) if ok and fee <= d["money"] else None, px=11)
            return
        rent_ids = set(d["rent"]["today"])
        price = _cint(dealer.get("price"))
        if st == "borrowed" and car["starter_free"] and not d["starter_claimed"]:
            p.button(bx - 150, top + 9, 150, 32, "Take it free", (lambda: self.mode.ask("starter_car", {"car": dealer["id"]}))
                     if ok else None, px=11.5)
            return
        bw = 150
        credit = min(price, next((x["price"] for x in d["rent"]["passes"] if x["car"] == dealer["id"]), 0)) \
            if dealer["id"] in rent_ids else 0
        p.button(bx - bw, top + 9, bw, 32, f"Buy · {cash(price - credit)}", (lambda: self.mode.ask("buy_car", {"car": dealer["id"]}))
                 if ok and price - credit <= d["money"] else None, "ghost", 11)
        rent = car["rent"] if car["rent"] is not None else _cint(dealer.get("rent"))
        if st == "borrowed" and rent and dealer["id"] not in rent_ids:
            p.button(bx - bw - 8 - 170, top + 9, 170, 32, f"Rent today · {cash(rent)}",
                     (lambda: self.mode.ask("rent_car", {"car": dealer["id"]})) if ok and rent <= d["money"] else None, px=11)

    def _cars62(self, d, top, ok):
        """My cars with the car link (CARS 3.5) and police2 (4.6): the This car strip, owned cars with their finishes,
        today's day passes, the fake plate (fit / remove) and the impounded cars with Release. 1280x720, no scrolling."""
        P, p = self.pal, self.paint
        x, w, nav, cash = self.CX, self.CW, self.mode.nav, (lambda n: fmt_money(d["currency"], n))
        rent_on, pol, plates = d["rent"]["on"], d["police2"], d["plates"]
        if rent_on:
            self._this_car62(d, top, ok)
            top += 56
        owned = {g["id"] for g in d["garage"]}
        fake = plates["fake"]
        cells = ([("own", g) for g in d["garage"]]
                 + [("rent", x2) for x2 in d["rent"]["passes"] if x2["car"] in d["rent"]["today"] and x2["car"] not in owned]
                 + [("imp", x2) for x2 in plates["impounded"]] + [("add", None)])
        items, page, pages = page_slice(cells, 8, nav.page.get("cars", 0))
        nav.page["cars"] = page
        self._pager = ("cars", pages)
        tw, th = (w - 36) / 4, 206 if rent_on else 226
        for n, (kind, g) in enumerate(items):
            tx, ty = x + (n % 4) * (tw + 12), top + (n // 4) * (th + 10)
            if kind == "add":
                tag = self.tag()
                bg = p.rect(tx, ty, tw, th, P["panel"], outline=P["line2"], r=8, tags=(tag,))
                p.icon(tx + tw / 2, ty + 70, "plus", 30, P["accent"], tags=(tag,))
                label = "FREE STARTER CAR" if not d["starter_claimed"] else ("BUY OR RENT A CAR" if rent_on else "BUY ANOTHER CAR")
                p.text(tx + tw / 2, ty + 120, label, self.COND, 20, P["fg"], anchor="center", maxw=tw - 20, tags=(tag,))
                p.text(tx + tw / 2, ty + 150, f"{len(d['cars'])} EVO cars at the dealer", self.TEXT, 12.5, P["muted"], anchor="center", tags=(tag,))
                p.bind(tag, lambda: self._tab("garage", "dealer"), (bg, P["panel"], P["raised"]))
                continue
            cid = g["id"] if kind == "own" else g["car"]
            cls = g["class"] if kind == "own" else (_car_of(d, cid) or {}).get("class", "")
            self.card(tx, ty, tw, th)
            p.art(tx + 1, ty + 1, tw - 2, 76, "car_" + (cls if ("car_" + cls) in MENU_ART else "sports"), dim=0.55 if kind == "imp" else 0.0)
            p.text(tx + 14, ty + 84, g["name"], self.COND, 18, P["fg"], maxw=tw - 28)
            if kind == "imp":
                p.pill(tx + 14, ty + 112, "in the impound", "bad", 10)
                p.text(tx + 14, ty + 140, f"since {g['at'][:16]}" if g["at"] else "impounded", self.TEXT, 12, P["muted"], maxw=tw - 28)
                fee = release_fee(d, cid)
                p.button(tx + 14, ty + th - 32, tw - 28, 24, f"Release · {cash(fee)}",
                         (lambda c=cid: self.mode.ask("impound_release", {"car": c})) if ok and fee <= d["money"] else None, px=10.5)
                continue
            if kind == "rent":
                wp = p.pill(tx + 14, ty + 112, "rented", "ok", 10)
                p.text(tx + 22 + wp, ty + 122, "until midnight", self.TEXT, 12, P["muted"], anchor="w", maxw=tw - 40 - wp)
                p.text(tx + 14, ty + 140, f"day pass {cash(g['price'])}", self.TEXT, 12, P["muted"], maxw=tw - 28)
                dealer = _car_of(d, cid)
                if dealer and dealer["id"] not in owned and all(x2["car"] != cid for x2 in plates["impounded"]):  # K52
                    price = _cint(dealer.get("price")) - min(_cint(dealer.get("price")), g["price"])
                    p.button(tx + 14, ty + th - 32, tw - 28, 24, f"Buy · {cash(price)}",
                             (lambda c=cid: self.mode.ask("buy_car", {"car": c})) if ok and price <= d["money"] else None, px=10.5)
                continue
            wp = p.pill(tx + 14, ty + 112, g["class"] or "car", "grey", 10)
            p.text(tx + 22 + wp, ty + 122, "free starter car" if g["starter"] else f"paid {cash(g['paid'])}",
                   self.TEXT, 12, P["muted"], anchor="w", maxw=tw - 40 - wp)
            line = []
            if g.get("finishes") is not None and rent_on:
                line.append(f"{g['finishes']} finish{'' if g['finishes'] == 1 else 'es'} in it")
            if fake and fake["car"] == cid:
                line.append("fake plate fitted")
            p.text(tx + 14, ty + 136, " · ".join(line), self.TEXT, 12, P["warn"] if fake and fake["car"] == cid else P["muted"],
                   maxw=tw - 28)
            sy = ty + 150 if pol["on"] else ty + th - 32
            if g["starter"]:
                p.text(tx + 14, sy + 12, "not for sale", self.TEXT, 12, P["dim"], anchor="w")
            else:
                p.text(tx + 14, sy + 12, f"sells for {cash(int(g['paid'] * d['sell_back']))}", self.TEXT, 12, P["muted"],
                       anchor="w", maxw=tw - 100)
                p.button(tx + tw - 74, sy, 60, 24, "Sell", (lambda c=cid: self.mode.ask("sell_car", {"car": c})) if ok else None,
                         "bad", 11)
            if pol["on"]:                       # police2 (4.6): one fake plate at a time, on a car you own
                py2 = ty + th - 30
                if fake and fake["car"] == cid:
                    p.button(tx + 14, py2, tw - 28, 24, "Remove fake plate",
                             (lambda c=cid: self.mode.ask("fake_plate", {"car": c, "on": False})) if ok else None, "ghost", 10.5)
                elif not fake:
                    p.button(tx + 14, py2, tw - 28, 24, f"Fit fake plate · {cash(pol['price'])}",
                             (lambda c=cid: self.mode.ask("fake_plate", {"car": c, "on": True}))
                             if ok and pol["price"] <= d["money"] else None, "ghost", 10.5)
        py = top + 2 * (th + 10)
        if pages > 1:
            self.pager(x, py, w, "cars", page, pages)
        elif rent_on:
            p.icon(x + 10, py + 16, "car", 13, P["muted"])
            p.wrap(x + 28, py + 6, say62(d["texts"], "garage_note"), self.TEXT, 12, P["muted"], w - 30, 2)
        else:
            p.icon(x + 10, py + 16, "warn", 13, P["warn"])
            p.text(x + 28, py + 16, 'Your cars. Own, rent or borrow one to drive it in the career.', self.TEXT, 12.5, P["muted"], anchor="w", maxw=w - 30)
        self.act_note(d, py + 42)

    def _dealer62(self, d, top, ok):
        """The dealer with the car link (CARS 4.2): the dealer line, Rent next to Buy (not on owned cars; a "rented" pill
        when rented today), the dealer foot; an impounded model says "in the impound" instead of Buy (K52)."""
        P, p = self.pal, self.paint
        x, w, nav, cash = self.CX, self.CW, self.mode.nav, (lambda n: fmt_money(d["currency"], n))
        rent_on = d["rent"]["on"]
        classes = d["classes"] or [{"id": c, "name": c.title(), "price": 0} for c in sorted({c["class"] for c in d["cars"]})]
        cls = nav.sel.get("dclass") or (d["starter_class"] if not d["starter_claimed"] and d["starter_class"] else (classes[0]["id"] if classes else ""))
        cx = x
        for c in classes:
            cx += self.paint.chip(cx, top, c["name"], c["id"] == cls, lambda cid=c["id"]: self._dclass(cid),
                                  fmt_money(d["currency"], c["price"]) if c["price"] else "") + 8
        lst = [c for c in d["cars"] if c["class"] == cls]
        items, page, pages = page_slice(lst, 8, nav.page.get("dealer", 0))
        nav.page["dealer"] = page
        self._pager = ("dealer", pages)
        tw, th = (w - 36) / 4, 210
        owned = {g["id"] for g in d["garage"]}
        held = {x2["car"] for x2 in d["plates"]["impounded"]}
        rented = set(d["rent"]["today"])
        for n, c in enumerate(items):
            tx, ty = x + (n % 4) * (tw + 12), top + 42 + (n // 4) * (th + 10)
            self.card(tx, ty, tw, th)
            p.art(tx + 1, ty + 1, tw - 2, 96, "car_" + (c["class"] if ("car_" + c["class"]) in MENU_ART else "sports"))
            p.text(tx + 14, ty + 106, c["name"], self.COND, 18, P["fg"], maxw=tw - 28)
            free = not d["starter_claimed"] and c["class"] == d["starter_class"]
            if rent_on and c["rent"] and not free:
                p.text(tx + 14, ty + 134, say62(d["texts"], "dealer_line", price=f"{c['price']:,}", rent=f"{c['rent']:,}"),
                       self.TEXT, 12, P["muted"], maxw=tw - 28)
            else:
                p.text(tx + 14, ty + 134, f"{c['class']} class", self.TEXT, 12, P["muted"])
                p.text(tx + 14, ty + 178, "FREE" if free else cash(c["price"]), self.COND, 20, P["money"] if free else P["fg"], anchor="w")
            if c["id"] in held:                                # K52: the model is in the impound
                p.pill(tx + tw - 14, ty + 168, "in the impound", "bad", 10.5, anchor="e")
                continue
            if c["id"] in owned:
                p.pill(tx + tw - 14, ty + 168, "owned", "ok", 10.5, anchor="e")
                continue
            if free:
                p.button(tx + tw - 98, ty + 162, 84, 30, "Take it", (lambda cid=c["id"]: self.mode.ask("starter_car", {"car": cid})) if ok else None, px=11.5)
                continue
            credit = min(c["price"], next((x2["price"] for x2 in d["rent"]["passes"] if x2["car"] == c["id"]), 0)) if c["id"] in rented else 0
            if c["price"] - credit > d["money"] and d["private"]:
                p.button(tx + tw - 128, ty + 162, 114, 30, f"Need {cash(c['price'] - credit - d['money'])}", None, px=11)
            else:
                p.button(tx + tw - 84, ty + 162, 70, 30, "Buy", (lambda cid=c["id"]: self.mode.ask("buy_car", {"car": cid})) if ok else None, px=11.5)
            if rent_on and c["rent"]:
                if c["id"] in rented:
                    p.pill(tx + 14, ty + 168, "rented", "ok", 10.5)
                elif rent_on:
                    p.button(tx + 14, ty + 162, 84, 30, "Rent", (lambda cid=c["id"]: self.mode.ask("rent_car", {"car": cid}))
                             if ok and c["rent"] <= d["money"] else None, "ghost", 11.5)
        py = top + 42 + 2 * (th + 10)
        if pages > 1:
            self.pager(x, py, w, "dealer", page, pages)
        elif rent_on:
            p.wrap(x, py + 4, say62(d["texts"], "dealer_foot", sell_back=int(d["sell_back"] * 100),
                                    starter_class=d["starter_class"] or "Street"), self.TEXT, 12, P["muted"], w, 2)
        else:
            p.text(x, py + 14, f"Sell back for {int(d['sell_back'] * 100)} % of what you paid. One free starter car per driver"
                   + (f" ({d['starter_class']} class)." if d["starter_class"] else "."), self.TEXT, 12.5, P["muted"], maxw=w)
        self.act_note(d, py + 40)
    # -- cars --

    def scr_club(self, d):
        P, p = self.pal, self.paint
        x, y, w = self.CX, self.CY, self.CW
        nav = self.mode.nav
        offers, my_bets = bet_lists(d)
        bk = d["backs"]
        tabs = [("club", "Club races", ""), ("bets", "Bets", f"{len(offers)} new" if offers else "")]
        if bk["show"]:                     # 5.2: only while backing is on or there are backs of mine to show
            tabs.append(("backs", "Back a driver", f"{bk['open']} open" if bk["open"] else ""))
        if nav.tab.get("club") == "backs" and not bk["show"]:
            nav.tab["club"] = "bets"
        self.tabs("club", tabs + [("sponsors", "Sponsors", "")], fmt_money(d["currency"], d["money"]))
        ok, _why = self._can_act(d)
        t = nav.tab.get("club")
        top = y + 56
        if t == "backs":
            self._club_backs(d, top, ok, _why)
        elif t == "club":
            cl = d["club"]
            if not d["on"]["club"]:
                return self.notice(x, top, w, 150, "Club races are not switched on yet",
                                   "Pay an entry fee, race on the server in the next two hours, and the top finishers share the pool.", "lock")
            mine = cl["open"]
            ry = top
            for lv in cl["levels"][:4]:
                here = bool(mine and mine["level"] == lv["id"])
                self.card(x, ry, w, 96, accent=here)
                p.text(x + 24, ry + 16, lv["name"].upper(), self.COND, 26, P["fg"], maxw=300)
                p.text(x + 24, ry + 54, f"entry fee {fmt_money(d['currency'], lv['fee'])} · races that start within {cl['window']} min of entering count",
                       self.TEXT, 13, P["muted"], maxw=w - 330)
                n = len(lv["entered"])
                names = ", ".join(lv["entered"][:4]) + (f" +{n - 4}" if n > 4 else "")
                p.text(x + 330, ry + 22, f"{n} entered" + (f": {names}" if names else ""), self.TEXT, 13, P["fg"] if n else P["dim"], maxw=w - 330 - 250)
                if here:
                    p.pill(x + w - 210, ry + 18, "entered", "ok", 11)
                    p.button(x + w - 210, ry + 48, 190, 32, "Leave · fee back", (lambda: self.mode.ask("club_leave", {"entry": mine["id"]})) if ok else None, "ghost", 11.5)
                elif mine:
                    p.text(x + w - 24, ry + 48, "one club race at a time", self.TEXT, 12, P["dim"], anchor="e")
                else:
                    p.button(x + w - 210, ry + 30, 190, 36, f"Enter · {fmt_money(d['currency'], lv['fee'])}",
                             (lambda lid=lv["id"]: self.mode.ask("club_enter", {"level": lid})) if ok and cl["enabled"] else None, px=12)
                ry += 106
            info = (f"Today {cl['today']} of {cl['today_max']} entries used · " if cl["today_max"] else "") + \
                   f"{cl['races']} club races, {cl['wins']} wins. Be on the Nords server and join a race in EVO; the result comes from the server log."
            p.wrap(x, ry + 6, info, self.TEXT, 13, P["muted"], w, 2)
            self.act_note(d, ry + 52)
        elif t == "bets":
            lw = 600
            self.colhead(x, top, lw, "Offers for you", f"accept within {d['bet']['offer_minutes']} minutes")
            by = top + 32
            if not offers:
                p.text(x, by + 6, "No offers right now.", self.TEXT, 13.5, P["dim"])
                by += 34
            for b in offers[:2]:
                self.card(x, by, lw, 72, accent=True)
                p.text(x + 18, by + 12, f"{b['other']} bets {fmt_money(d['currency'], b['stake'])}", self.TEXT, 15, P["fg"], maxw=lw - 220, bold=True)
                p.text(x + 18, by + 40, f"Winner of your next race together takes {fmt_money(d['currency'], b['stake'] * 2)}"
                       + (f" · until {b['expires']}" if b["expires"] else ""), self.TEXT, 12.5, P["muted"], maxw=lw - 220)
                p.button(x + lw - 196, by + 20, 86, 32, "Decline", (lambda bid=b["id"]: self.mode.ask("bet_decline", {"bet": bid})) if ok else None, "ghost", 11.5)
                p.button(x + lw - 100, by + 20, 86, 32, "Accept", (lambda bid=b["id"]: self.mode.ask("bet_accept", {"bet": bid})) if ok else None, px=11.5)
                by += 80
            self.colhead(x, by + 10, lw, "My bets", f"{d['bet']['per_day']} offers a day")
            by += 42
            if not my_bets:
                p.text(x, by + 6, "No open bets.", self.TEXT, 13.5, P["dim"])
            for b in my_bets[:3]:
                self.card(x, by, lw, 62)
                p.text(x + 18, by + 10, f"vs {b['other']} · {fmt_money(d['currency'], b['stake'])}", self.TEXT, 14.5, P["fg"], maxw=lw - 150, bold=True)
                if b["state"] == "active" and b.get("missed"):
                    line, col = f"Race at {b['missed']} did not count: its lobby opened before the accept", P["warn"]
                elif b["state"] == "active":
                    line, col = "Accepted: open a new race lobby together", P["muted"]
                else:
                    line, col = f"Waiting for {b['other']}", P["muted"]
                p.text(x + 18, by + 36, line + (f" · until {b['expires']}" if b["expires"] else ""), self.TEXT, 12.5, col, maxw=lw - 150)
                if b["state"] == "active":
                    p.pill(x + lw - 18, by + 20, "active", "ok", 11, anchor="e")
                else:
                    p.button(x + lw - 104, by + 16, 86, 30, "Cancel", (lambda bid=b["id"]: self.mode.ask("bet_cancel", {"bet": bid})) if ok else None, "ghost", 11)
                by += 70
            # the new bet form
            fx, fw = x + lw + 12, w - lw - 12
            self.card(fx, top, fw, 562)
            p.text(fx + 20, top + 18, "NEW BET", self.COND, 20, P["fg"])
            drivers = d["drivers"]
            sel = nav.sel.get("bet_to")
            if drivers and sel not in drivers:
                sel = nav.sel["bet_to"] = drivers[0]
            p.text(fx + 20, top + 60, "DRIVER", self.HEAD, 11, P["muted"])
            p.rect(fx + 20, top + 80, fw - 40, 40, P["raised"], outline=P["line2"], r=6)
            p.text(fx + fw / 2, top + 100, sel or ("no other drivers yet" if d["private"] else "sign in first"), self.TEXT, 14,
                   P["fg"] if sel else P["dim"], anchor="center", maxw=fw - 140)
            if len(drivers) > 1:
                p.button(fx + 24, top + 84, 34, 32, "<", lambda: self._bet_to(-1), "ghost", 13, icon="left")
                p.button(fx + fw - 58, top + 84, 34, 32, ">", lambda: self._bet_to(1), "ghost", 13, icon="right")
            stake = max(d["bet"]["min"], min(d["bet"]["max"], _cint(nav.sel.get("stake")) or 1000))
            nav.sel["stake"] = stake
            p.text(fx + 20, top + 140, "STAKE", self.HEAD, 11, P["muted"])
            p.rect(fx + 20, top + 160, fw - 40, 44, P["raised"], outline=P["line2"], r=6)
            p.button(fx + 24, top + 166, 40, 32, "-", (lambda: self._stake(-500)) if stake > d["bet"]["min"] else None, "ghost", 13, icon="minus")
            p.text(fx + fw / 2, top + 182, fmt_money(d["currency"], stake), self.COND, 22, P["fg"], anchor="center")
            p.button(fx + fw - 64, top + 166, 40, 32, "+", (lambda: self._stake(500)) if stake < d["bet"]["max"] else None, "ghost", 13, icon="plus")
            used = p.wrap(fx + 20, top + 222, f"{fmt_money(d['currency'], d['bet']['min'])} to {fmt_money(d['currency'], d['bet']['max'])}. "
                          f"The winner of your next race together (within {d['bet']['window']} minutes of accepting) takes both stakes. "
                          + BET_LOBBY_NOTE + " A DNF loses; both DNF = money back.", self.TEXT, 12.5, P["muted"], fw - 40, 8)
            p.button(fx + 20, top + 236 + used, fw - 40, 40, f"Offer bet · {fmt_money(d['currency'], stake)}",
                     (lambda: self.mode.ask("bet_offer", {"to": sel, "stake": stake})) if ok and sel else None)
            if not drivers and d["private"] and (d.get("net") or {}).get("actions") != "on":
                p.wrap(fx + 20, top + 290 + used, "The driver list comes with in-app actions; until then offer bets on chilleddvs.com/evo/me.",
                       self.TEXT, 12, P["dim"], fw - 40, 3)
        else:
            if not d["on"]["sponsors"]:
                return self.notice(x, top, w, 150, "Sponsor deals are not switched on yet",
                                   "Sign one sponsor at a time: a weekly bonus when you meet its terms.", "lock")
            sp = d["sponsor"]
            lst = d["sponsors"]
            items, page, pages = page_slice(lst, 6, nav.page.get("sponsors", 0))
            nav.page["sponsors"] = page
            self._pager = ("sponsors", pages)
            tw, th = (w - 24) / 3, 250
            for n, s in enumerate(items):
                tx, ty = x + (n % 3) * (tw + 12), top + (n // 3) * (th + 10)
                mine = sp["id"] == s["id"]
                self.card(tx, ty, tw, th, accent=mine)
                p.text(tx + 18, ty + 14, s["name"].upper(), self.COND, 21, P["fg"], maxw=tw - 36)
                used = p.wrap(tx + 18, ty + 46, s["tagline"], self.TEXT, 12.5, P["muted"], tw - 36, 2)
                ly = ty + 52 + used
                for line in (s["terms"] + s["per"])[:3]:
                    p.text(tx + 18, ly, "· " + line, self.TEXT, 12.5, P["fg"], maxw=tw - 36)
                    ly += 20
                # 6.1 (2026-12-20): the money line sits higher, so a card that cannot be signed has room for the reason
                p.text(tx + 18, ty + th - 98, f"{fmt_money(d['currency'], s['money'])} a week" + (f" · {s['xp']} XP" if s["xp"] else ""),
                       self.COND, 18, P["money"], maxw=tw - 36)
                if mine:
                    p.pill(tx + 18, ty + th - 44, "your sponsor", "ok", 10.5)
                    p.button(tx + tw - 128, ty + th - 50, 110, 32, "End deal", (lambda sid=s["id"]: self.mode.ask("sponsor_quit", {"sponsor": sid})) if ok else None, "bad", 11)
                else:
                    can, why = sp["offers"].get(s["id"], (True, ""))
                    if not can and why:         # 6.1: why not (the server's words, e.g. "Opens Monday 21 Dec") over a grey button
                        p.icon(tx + 25, ty + th - 64, "lock", 11, P["muted"])
                        p.text(tx + 36, ty + th - 64, why, self.TEXT, 11.5, P["muted"], anchor="w", maxw=tw - 54)
                    p.button(tx + 18, ty + th - 50, tw - 36, 32, "Sign for this week",
                             (lambda sid=s["id"]: self.mode.ask("sponsor_sign", {"sponsor": sid})) if ok and can else None, px=11.5)
            py = top + 2 * (th + 10)
            if pages > 1:
                self.pager(x, py, w, "sponsors", page, pages)
            else:
                p.text(x, py + 6, f"One sponsor at a time. Signing is free ({sp['signs_left']} left this week).",
                       self.TEXT, 12.5, P["muted"], maxw=w)

    def _bet_to(self, delta):
        nav, drivers = self.mode.nav, self.mode.data()["drivers"]
        if drivers:
            i = drivers.index(nav.sel["bet_to"]) if nav.sel.get("bet_to") in drivers else 0
            nav.sel["bet_to"] = drivers[(i + delta) % len(drivers)]
            self.render()

    def _stake(self, delta):
        d = self.mode.data()
        nav = self.mode.nav
        nav.sel["stake"] = max(d["bet"]["min"], min(d["bet"]["max"], _cint(nav.sel.get("stake")) + delta))
        self.render()

    # -- back a driver (5.2, the owner 2026-12-17 "Pool"): the form (driver, stake), the money on each driver now, my backs
    # (state and result in plain words) and the last pools. No cancel, on purpose: the career has none.
    def _back_range(self, d):
        r = d["backs"]["rules"]
        hi = min(r["max"], d["money"]) if d["money"] >= r["min"] else r["max"]
        return r["min"], max(r["min"], hi)

    def _back_stake(self, delta):
        d = self.mode.data()
        lo, hi = self._back_range(d)
        nav = self.mode.nav
        nav.sel["back_stake"] = max(lo, min(hi, (_cint(nav.sel.get("back_stake")) or lo) + delta))
        self.render()

    def _back_to(self, delta):
        nav, drivers = self.mode.nav, self.mode.data()["drivers"]
        if drivers:
            i = drivers.index(nav.sel["back_to"]) if nav.sel.get("back_to") in drivers else 0
            nav.sel["back_to"] = drivers[(i + delta) % len(drivers)]
            self.render()

    def _club_backs(self, d, top, ok, why_off):
        P, p = self.pal, self.paint
        x, w = self.CX, self.CW
        nav = self.mode.nav
        bk, cur = d["backs"], d["currency"]
        r = bk["rules"]
        cash = lambda n: fmt_money(cur, n)                                        # noqa: E731
        lw, bottom = 600, top + 562
        # money on each driver right now (names of the BACKED drivers only, never who backed them)
        money = bk["money"]
        mine_open = {b["on"].strip().casefold() for b in bk["mine"] if b["state"] == "open"}
        self.colhead(x, top, lw, "Money on drivers now", f"{len(money)} driver{'' if len(money) == 1 else 's'} backed" if money else "")
        by = top + 32
        if not money:
            p.text(x, by + 6, "Nobody is backed right now.", self.TEXT, 13.5, P["dim"])
            by += 32
        for m in money[:3]:
            you = m["driver"].strip().casefold() in mine_open
            self.card(x, by, lw, 34, accent=you)
            t = p.text(x + 18, by + 17, m["driver"], self.TEXT, 14, P["fg"], anchor="w", maxw=lw - 360, bold=True)
            bx = self.cv.bbox(t)
            if you and bx:
                p.pill(bx[2] / self.S + 8, by + 7, "you too", "accent", 10)
            p.text(x + lw - 130, by + 17, f"{m['backers']} backer{'' if m['backers'] == 1 else 's'}"
                   + (f" · until {_hhmm(m['until'])}" if m["until"] else ""), self.TEXT, 12, P["muted"], anchor="e", maxw=190)
            p.text(x + lw - 16, by + 17, cash(m["total"]), self.COND, 18, P["money"], anchor="e")
            by += 38
        if len(money) > 3:
            p.text(x, by, f"+{len(money) - 3} more: " + ", ".join(m["driver"] for m in money[3:8]), self.TEXT, 12, P["dim"], maxw=lw)
            by += 20
        # my backs, newest first, three a page
        self.colhead(x, by + 8, lw, "My backs", f"{bk['open']} of {r['open_max']} open · {bk['today']} of {r['per_day']} today")
        by += 40
        rows = bk["mine"]
        items, page, pages = page_slice(rows, 3, nav.page.get("backs", 0))
        nav.page["backs"] = page
        if pages > 1:                      # Left / Right turn My backs; with one page they move like on Bets
            self._pager = ("backs", pages)
        if not rows:
            p.text(x, by + 6, "You have not backed anybody yet.", self.TEXT, 13.5, P["dim"])
            by += 34
        for b in items:
            head, line, pill, kind, warn = back_row(b, cur)
            self.card(x, by, lw, 62, accent=b["state"] == "open")
            p.text(x + 18, by + 10, head, self.TEXT, 14.5, P["fg"], maxw=lw - 130, bold=True)
            p.text(x + 18, by + 36, line, self.TEXT, 12.5, P["warn"] if warn else P["muted"], maxw=lw - 36)
            p.pill(x + lw - 18, by + 10, pill, kind, 11, anchor="e")
            by += 68
        if pages > 1:
            self.pager(x, by, lw, "backs", page, pages)
            by += 36
        # the last pools on the server, if there is room
        res = bk["results"]
        if res and by + 72 <= bottom:
            self.colhead(x, by + 6, lw, "Last pools", "everyone's, newest first")
            by += 38
            for q in res:
                if by + 26 > bottom:
                    break
                left, right = back_pool_line(q, cur)
                p.text(x, by + 4, left, self.TEXT, 12.5, P["fg"], maxw=lw / 2 - 12)
                p.text(x + lw, by + 4, right, self.TEXT, 12.5, P["money"] if q["paid"] else P["muted"], anchor="ne", maxw=lw / 2)
                p.rect(x, by + 24, lw, 1, P["line"])
                by += 28
        # the form
        fx, fw = x + lw + 12, w - lw - 12
        self.card(fx, top, fw, 562)
        p.text(fx + 20, top + 18, "BACK A DRIVER", self.COND, 20, P["fg"])
        drivers = d["drivers"]
        sel = nav.sel.get("back_to")
        if drivers and sel not in drivers:
            sel = nav.sel["back_to"] = drivers[0]
        p.text(fx + 20, top + 60, "DRIVER", self.HEAD, 11, P["muted"])
        p.rect(fx + 20, top + 80, fw - 40, 40, P["raised"], outline=P["line2"], r=6)
        p.text(fx + fw / 2, top + 100, sel or "no other drivers yet", self.TEXT, 14, P["fg"] if sel else P["dim"], anchor="center",
               maxw=fw - 140)
        if len(drivers) > 1:
            p.button(fx + 24, top + 84, 34, 32, "<", lambda: self._back_to(-1), "ghost", 13, icon="left")
            p.button(fx + fw - 58, top + 84, 34, 32, ">", lambda: self._back_to(1), "ghost", 13, icon="right")
        on_sel = next((m for m in money if sel and m["driver"].strip().casefold() == sel.strip().casefold()), None)
        p.text(fx + 20, top + 128, (f"{cash(on_sel['total'])} on {sel} now from {on_sel['backers']} backer"
                                    f"{'' if on_sel['backers'] == 1 else 's'}" if on_sel else
                                    f"Nobody has backed {sel} yet" if sel else ""), self.TEXT, 12, P["muted"], maxw=fw - 40)
        lo, hi = self._back_range(d)
        stake = max(lo, min(hi, _cint(nav.sel.get("back_stake")) or min(hi, max(lo, 1000))))
        nav.sel["back_stake"] = stake
        p.text(fx + 20, top + 156, "STAKE", self.HEAD, 11, P["muted"])
        p.rect(fx + 20, top + 176, fw - 40, 44, P["raised"], outline=P["line2"], r=6)
        p.button(fx + 24, top + 182, 40, 32, "-", (lambda: self._back_stake(-500)) if stake > lo else None, "ghost", 13, icon="minus")
        p.text(fx + fw / 2, top + 198, cash(stake), self.COND, 22, P["fg"], anchor="center")
        p.button(fx + fw - 64, top + 182, 40, 32, "+", (lambda: self._back_stake(500)) if stake < hi else None, "ghost", 13, icon="plus")
        used = p.wrap(fx + 20, top + 236, f"{cash(r['min'])} to {cash(r['max'])}. Their next race within {r['window_minutes']} min decides. "
                      "Winner's backers share the pot. No race? You get your money back.",
                      self.TEXT, 12.5, P["muted"], fw - 40, 10)
        why = why_off if not ok else back_block(d, sel, stake)
        by = top + 250 + used
        p.button(fx + 20, by, fw - 40, 40, f"Back · {cash(stake)}",
                 (lambda: self.mode.ask("back", {"to": sel, "stake": stake})) if ok and not why else None)
        if why:
            p.icon(fx + 30, by + 58, "warn", 12, P["warn"])
            p.wrap(fx + 44, by + 50, why[0].upper() + why[1:] + ".", self.TEXT, 12.5, P["warn"], fw - 64, 3)

    # -- crews (2026-12-17): see my crew and leave it, take an invite, follow / withdraw my application, join or apply
    # from the finder. 5.2: all in game: found a crew (name + tag boxes), and the leader's tools (rules, invite a
    # driver, remove a member).
    def scr_crew(self, d):
        x, y, w = self.CX, self.CY, self.CW
        cr = d["crew"]
        if not cr["on"]:
            return self.notice(x, y, w, 160, "Crews are not switched on yet",
                               "Team up with other drivers on the career board. Crews start when the server switches them on.", "lock")
        nav = self.mode.nav
        n_inv = len(cr["invites"])
        lead = bool(cr["mine"] and cr["mine"]["lead"])
        if nav.tab.get("crew") == "lead" and not lead:
            nav.tab["crew"] = "mine"
        self.tabs("crew", (("mine", "My crew", ""),) + ((("lead", "Leader tools", ""),) if lead else ()) +
                  (("invites", "Invites & application", str(n_inv) if n_inv else ""),
                   ("find", "Find a crew", str(len(cr["finder"])) if cr["finder"] else "")))
        ok, _why = self._can_act(d)
        top = y + 56
        t = nav.tab.get("crew")
        if t == "invites":
            self._crew_invites(d, cr, top, ok)
        elif t == "find":
            self._crew_find(d, cr, top, ok)
        elif t == "lead":
            self._crew_lead(d, cr, top, ok)
        elif cr["mine"]:
            self._crew_mine(d, cr, top, ok)
        else:
            self._crew_none(d, cr, top, ok)
        self._crew_foot(d, top + 532)

    def _crew_foot(self, d, fy):
        ok, _why = self._can_act(d)
        if not ok:
            return self.act_note(d, fy)
        P, p = self.pal, self.paint
        m = d["crew"]["mine"]
        text = ("You lead this crew: its rules and invites are under Leader tools; Remove on My crew takes a member out."
                if m and m["lead"] else
                f"{m['leader'] or 'The leader'} sets the rules and invites drivers; you can leave any time." if m else
                "Join a crew from Find a crew, take an invite, or found your own on My crew: all here in the game.")
        p.icon(self.CX + 10, fy + 16, "drive", 14, P["muted"])
        p.text(self.CX + 28, fy + 16, text, self.TEXT, 12.5, P["muted"], anchor="w", maxw=self.CW - 30)

    def _crew_found_box(self):
        """5.2: the found-a-crew confirm box with its name and tag boxes (Enter founds, Esc cancels)."""
        d = self.mode.data()
        if not d["private"] or crew_found_block(d):
            return
        params = {"name": "", "tag": ""}
        self.mode.nav.modal = dict(confirm_for("crew_create", params, d), action="crew_create", params=params, entry="crew")
        self.render()

    def _crew_name(self, x, y, name, tag, px, maxw):
        """A crew's name with its [TAG] pill right after it."""
        P, p = self.pal, self.paint
        tw = (self.font(self.HEAD, 11).measure(tag.upper()) / self.S + 26) if tag else 0
        t = p.text(x, y, name.upper(), self.COND, px, P["fg"], maxw=maxw - tw)
        bx = self.cv.bbox(t)
        if tag and bx:
            p.pill(bx[2] / self.S + 12, y + px * 0.62 - 10, tag, "accent", 11)

    def _crew_req(self, x, y, w, r, h=54):
        """One requirement: what it asks, the benchmark, and (application / finder data) whether I meet it."""
        P, p = self.pal, self.paint
        self.card(x, y, w, h)
        cy, rw = y + h / 2, 120
        if r["ok"] is None:
            p.icon(x + 26, cy, "drive" if r["type"] == "time" else "book", 14, P["muted"])
        elif r["ok"]:
            p.rect(x + 13, cy - 13, 26, 26, P["money"], r=13)
            p.icon(x + 26, cy, "check", 12, P["k"])
        else:
            p.rect(x + 13, cy - 13, 26, 26, P["raised"], outline=P["line2"], r=13)
        tx, tw = x + 50, w - 50 - rw - 10
        p.text(tx, y + 9, r["text"], self.TEXT, 13.5, P["fg"], maxw=tw, bold=True)
        if r["type"] == "time":
            if r["ok"] is None:
                sub = (f"on {r['route']} · " if r["route"] and r["route"] not in r["text"] else "") + \
                      ("the slowest member's best there: faster gets in" if r["bench"] else "no member has a time there yet: any finish passes")
            else:
                sub = crew_progress(r, short=False)
            p.text(tx, y + 31, sub, self.TEXT, 12, P["muted"], maxw=tw)
            p.text(x + w - 16, y + 8, r["bench"] or "any finish", self.MONO if r["bench"] else self.TEXT, 15 if r["bench"] else 12.5,
                   P["fg"], anchor="ne", bold=bool(r["bench"]))
            p.text(x + w - 16, y + 32, "MET" if r["ok"] else "TO BEAT", self.HEAD, 9.5, P["money"] if r["ok"] else P["muted"], anchor="ne")
        elif r["ok"] is None:
            p.text(tx, y + 31, "a career total", self.TEXT, 12, P["muted"], maxw=tw)
        else:
            p.bar(tx, y + 36, tw, 5, _frac(r["have"], r["need"]), P["money"] if r["ok"] else None)
            p.text(x + w - 16, y + 8, f"{fmt_num(r['have'])} / {fmt_num(r['need'])}", self.HEAD, 13.5, P["fg"], anchor="ne", maxw=rw)
            p.text(x + w - 16, y + 32, "MET" if r["ok"] else "NOT YET", self.HEAD, 9.5, P["money"] if r["ok"] else P["muted"], anchor="ne")

    def _crew_mine(self, d, cr, top, ok):
        P, p = self.pal, self.paint
        x, w, H = self.CX, self.CW, 516
        m, rules = cr["mine"], cr["rules"]
        lw = 560
        rx, rw = x + lw + 12, w - lw - 12
        # the crew: name, leader, who can join, requirements with today's benchmark
        self.card(x, top, lw, H, accent=True)
        p.text(x + 20, top + 18, "YOUR CREW · YOU LEAD IT" if m["lead"] else "YOUR CREW", self.HEAD, 11, P["accent"])
        self._crew_name(x + 20, top + 36, m["name"], m["tag"], 34, lw - 40)
        info = " · ".join(s for s in (f"led by {m['leader']}" if m["leader"] and not m["lead"] else "",
                                      f"founded {m['founded'][:10]}" if m["founded"] else "",
                                      f"{m['size']} of {m['max']} drivers") if s)
        p.text(x + 20, top + 88, info[:1].upper() + info[1:], self.TEXT, 13, P["muted"], maxw=lw - 40)
        p.rect(x + 16, top + 118, lw - 32, 1, P["line"])
        p.text(x + 20, top + 134, "WHO CAN JOIN", self.HEAD, 11, P["muted"])
        word = {"open": "open", "invite": "invite only", "test": "entry test"}[m["mode"]]
        if m["mode"] == "test" and len(m["reqs"]) > 1:
            word += " · all" if m["gate"] == "all" else " · any one"
        p.pill(x + 124, top + 131, word, "accent", 11)
        if m["lead"]:                      # 5.2: the leader changes them right here (Leader tools)
            p.button(x + lw - 150, top + 126, 130, 28, "Change rules", lambda: self._tab("crew", "lead"), "ghost", 11)
        used = p.wrap(x + 20, top + 160, crew_mode_text(m["mode"], m["gate"], len(m["reqs"]), rules), self.TEXT, 13, "#c9ced6", lw - 40, 3)
        ry = top + 160 + used + 14
        if m["reqs"]:
            p.text(x + 20, ry, "REQUIREMENTS", self.HEAD, 11, P["muted"])
            p.text(x + lw - 20, ry, "times move with the slowest member", self.TEXT, 11.5, P["dim"], anchor="ne")
            ry += 22
            for r in m["reqs"][:3]:
                self._crew_req(x + 16, ry, lw - 32, r)
                ry += 62
        # members (the leader also sees who is invited and who applied) + leave
        self.card(rx, top, rw, H)
        p.text(rx + 20, top + 16, "MEMBERS", self.COND, 20, P["fg"])
        p.text(rx + rw - 20, top + 20, f"{m['size']} of {m['max']}", self.TEXT, 12.5, P["muted"], anchor="ne")
        rows = [("m", r) for r in m["members"]]
        if m["lead"]:
            rows += [("invited", r) for r in m["invited"]] + [("applying", r) for r in m["applying"]]
        show = rows if len(rows) <= 9 else rows[:8]
        me_name = d["driver"].strip().lower()
        my = top + 52
        for kind, r in show:
            p.rect(rx + 16, my + 33, rw - 32, 1, P["line"])
            if kind == "m":
                you = r["driver"].strip().lower() == me_name
                kick = m["lead"] and not you and not r["leader"]       # 5.2: the leader removes a member here
                t = p.text(rx + 20, my + 8, r["driver"], self.TEXT, 14, P["fg"], bold=True,
                           maxw=rw - 200 - (62 if r["leader"] else 0) - (40 if you else 0) - (72 if kick else 0))
                bx = self.cv.bbox(t)
                nx = (bx[2] / self.S + 8) if bx else rx + 20
                if r["leader"]:
                    nx += p.pill(nx, my + 9, "leader", "accent", 10) + 6
                if you:
                    p.pill(nx, my + 9, "you", "grey", 10)
                rgt = rx + rw - 20 - (74 if kick else 0)
                if r["since"][5:10]:
                    p.text(rgt - 80, my + 10, f"since {r['since'][5:10]}", self.TEXT, 11.5, P["dim"], anchor="ne")
                p.text(rgt, my + 9, f"{fmt_num(r['xp'])} XP", self.HEAD, 12.5, P["muted"], anchor="ne")
                if kick:
                    p.button(rx + rw - 86, my + 4, 66, 26, "Remove",
                             (lambda n=r["driver"]: self.mode.ask("crew_kick", {"to": n})) if ok and not crew_kick_block(d, r["driver"])
                             else None, "bad", 10.5)
            else:
                p.text(rx + 20, my + 8, r["driver"], self.TEXT, 13.5, P["muted"], maxw=rw - 220)
                p.text(rx + rw - 20, my + 10, kind + (f" · until {r['until'][5:16]}" if r["until"] else ""), self.TEXT, 12,
                       P["dim"], anchor="ne", maxw=190)
            my += 36
        if len(rows) > len(show):
            p.text(rx + 20, my + 8, f"+{len(rows) - len(show)} more" + (" (invited and applying: Leader tools)" if m["lead"] else ""),
                   self.TEXT, 12, P["dim"], maxw=rw - 40)
        by = top + H - 112
        p.rect(rx + 16, by, rw - 32, 1, P["line"])
        p.button(rx + 20, by + 16, 150, 34, "Leave crew", (lambda: self.mode.ask("crew_leave", {})) if ok else None, "bad", 12)
        nxt = crew_next_leader(m)
        hint = ("You are its last member: leaving closes the crew." if len(m["members"]) <= 1 else
                f"You lead it: {nxt} leads after you (joined first)." if m["lead"] and nxt else
                f"Free. {m['leader'] or 'The leader'} keeps leading the crew.")
        p.wrap(rx + 184, by + 16, hint, self.TEXT, 12, P["muted"], rw - 204, 3)
        p.text(rx + 20, by + 68, f"Crew total {fmt_num(sum(r['xp'] for r in m['members']))} XP: the career board ranks crews by it.",
               self.TEXT, 12, P["dim"], maxw=rw - 40)

    # -- leader tools (5.2): the rules editor (who can join; for an entry test all / any and up to max_requirements
    # requirements, each a route time or a career total) and invite a driver. Remove a member is on My crew.
    def _rules(self, cr):
        """The editor's state in nav.sel, started from the crew's own rules (again when the career changed them)."""
        nav, m = self.mode.nav, cr["mine"]
        st = nav.sel.get("crew_rules")
        if not isinstance(st, dict) or st.get("crew") != m["id"] or st.get("base") != crew_rules_base(m):
            st = nav.sel["crew_rules"] = crew_rules_init(m, cr)
        return st

    def _rules_set(self, key, value):
        cr = self.mode.data()["crew"]
        if cr["mine"]:
            self._rules(cr)[key] = value
        self.render()

    def _rules_reset(self):
        self.mode.nav.sel.pop("crew_rules", None)
        self.render()

    def _slot_set(self, i, typ):
        cr = self.mode.data()["crew"]
        if not cr["mine"]:
            return
        s = self._rules(cr)["slots"][i]
        s["type"] = typ
        if typ == "time" and not any(r["key"] == s["route"] for r in cr["routes"]):
            s["route"] = cr["routes"][0]["key"] if cr["routes"] else ""
        if typ == "stat" and not any(x["id"] == s["stat"] for x in cr["stats"]):
            s["stat"] = cr["stats"][0]["id"] if cr["stats"] else ""
            s["n"] = 1000 if s["stat"] == "rank" else 5
        self.render()

    def _slot_cycle(self, i, delta):
        """< / > of a requirement: the next route (time) or career total (stat)."""
        cr = self.mode.data()["crew"]
        if not cr["mine"]:
            return
        s = self._rules(cr)["slots"][i]
        keys = [r["key"] for r in cr["routes"]] if s["type"] == "time" else [x["id"] for x in cr["stats"]]
        if not keys:
            return
        field = "route" if s["type"] == "time" else "stat"
        k = keys[((keys.index(s[field]) if s[field] in keys else -1) + delta) % len(keys)]
        if field == "stat" and (k == "rank") != (s["stat"] == "rank"):
            s["n"] = 1000 if k == "rank" else 5                # XP and counts live on other scales
        s[field] = k
        self.render()

    def _slot_n(self, i, delta):
        cr = self.mode.data()["crew"]
        if cr["mine"]:
            s = self._rules(cr)["slots"][i]
            s["n"] = crew_stat_step(s["stat"], s["n"], delta)
        self.render()

    def _inv_to(self, delta):
        nav, names = self.mode.nav, crew_invite_names(self.mode.data())
        if names:
            i = names.index(nav.sel["crew_inv"]) if nav.sel.get("crew_inv") in names else 0
            nav.sel["crew_inv"] = names[(i + delta) % len(names)]
            self.render()

    def _picker(self, x, y, w, label, cb, h=32, px=13.5, fill=None):
        """< label >: a value picked with two buttons (mouse and keyboard)."""
        P, p = self.pal, self.paint
        p.rect(x, y, w, h, P["raised"], outline=P["line2"], r=6)
        p.text(x + w / 2, y + h / 2, label, self.TEXT, px, fill or P["fg"], anchor="center", maxw=w - 76)
        p.button(x + 3, y + 3, 30, h - 6, "<", (lambda: cb(-1)) if cb else None, "ghost", 12, icon="left")
        p.button(x + w - 33, y + 3, 30, h - 6, ">", (lambda: cb(1)) if cb else None, "ghost", 12, icon="right")

    def _crew_lead(self, d, cr, top, ok):
        P, p = self.pal, self.paint
        x, w, H = self.CX, self.CW, 516
        m, rules = cr["mine"], cr["rules"]
        nav = self.mode.nav
        st = self._rules(cr)
        lw = 600
        rx, rw = x + lw + 12, w - lw - 12
        # the rules
        self.card(x, top, lw, H, accent=True)
        p.text(x + 20, top + 16, "RULES", self.COND, 20, P["fg"])
        p.text(x + lw - 20, top + 20, f"now: {CREW_MODE_WORD[m['mode']]}", self.TEXT, 12.5, P["muted"], anchor="ne")
        p.text(x + 20, top + 52, "WHO CAN JOIN", self.HEAD, 11, P["muted"])
        cx = x + 20
        for mode, label in (("open", "Open"), ("invite", "Invite only"), ("test", "Entry test")):
            cx += p.chip(cx, top + 70, label, st["mode"] == mode, lambda v=mode: self._rules_set("mode", v)) + 8
        filled = [s for s in st["slots"] if crew_slot_code(s)]
        used = p.wrap(x + 20, top + 110, crew_mode_text(st["mode"], st["gate"], max(1, len(filled)), rules), self.TEXT, 12.5,
                      "#c9ced6", lw - 40, 3)
        ry = top + 110 + used + 10
        if st["mode"] == "test":
            p.text(x + 20, ry + 15, "PASS", self.HEAD, 11, P["muted"], anchor="w")
            gx = x + 64
            for g, label in (("all", "All of them"), ("any", "Any one")):
                gx += p.chip(gx, ry, label, st["gate"] == g, lambda v=g: self._rules_set("gate", v)) + 8
            p.text(x + lw - 20, ry + 15, f"up to {len(st['slots'])} requirement{'' if len(st['slots']) == 1 else 's'}"
                   + ("" if cr["routes"] else " · no route times yet"), self.TEXT, 12, P["dim"], anchor="e", maxw=lw - gx + x - 30)
            ry += 40
            for i, s in enumerate(st["slots"]):
                self._rules_slot(cr, x + 16, ry, lw - 32, i, s)
                ry += 44
        else:
            p.wrap(x + 20, ry, "Requirements only count with an entry test. An invite always works and skips the test.",
                   self.TEXT, 12.5, P["dim"], lw - 40, 2)
        params, why = crew_rules_params(st, m)
        start = crew_rules_init(m, cr)
        look = lambda e: (e["mode"], e["gate"], [crew_slot_code(s) for s in e["slots"]])     # noqa: E731
        changed = look(st) != look(start)
        by = top + H - 50
        p.button(x + 20, by, 160, 36, "Save rules", (lambda: self.mode.ask("crew_rules", params)) if ok and not why else None, px=12)
        p.button(x + 190, by, 96, 36, "Undo", self._rules_reset if changed else None, "ghost", 11.5)
        if why and ok and changed:
            p.wrap(x + 300, by + 2, why[0].upper() + why[1:] + ".", self.TEXT, 12, P["warn"], lw - 320, 2)
        elif not changed:
            p.wrap(x + 300, by + 2, "Pick new rules above, then Save: the career checks them and says what happened.",
                   self.TEXT, 12, P["dim"], lw - 320, 2)
        # invite a driver + open invites + who is applying
        self.card(rx, top, rw, H)
        p.text(rx + 20, top + 16, "INVITE A DRIVER", self.COND, 20, P["fg"])
        names = crew_invite_names(d)
        sel = nav.sel.get("crew_inv")
        if names and sel not in names:
            sel = nav.sel["crew_inv"] = names[0]
        if not names:
            sel = ""
        self._picker(rx + 20, top + 54, rw - 40, sel or "nobody to invite", self._inv_to if len(names) > 1 else None, h=40, px=14,
                     fill=P["fg"] if sel else P["dim"])
        why = crew_invite_block(d, sel)
        p.button(rx + 20, top + 104, rw - 40, 36, f"Invite {sel}" if sel else "Invite",
                 (lambda: self.mode.ask("crew_invite", {"to": sel})) if ok and not why else None, px=12)
        iy = top + 150
        used = p.wrap(rx + 20, iy, (why[0].upper() + why[1:] + "." if why and ok else
                                    f"An invite lasts {rules['invite_hours']} hours and skips the entry test. A driver you "
                                    "removed can only come back with an invite."),
                      self.TEXT, 12, P["warn"] if why and ok else P["muted"], rw - 40, 3)
        iy += used + 14
        inv, ap = m.get("invited") or [], m.get("applying") or []
        for title, lst, empty in (("OPEN INVITES", inv, "No open invites."), ("APPLYING", ap, "Nobody is applying right now.")):
            if iy + 40 > top + H:
                break
            p.text(rx + 20, iy, f"{title} · {len(lst)}" if lst else title, self.HEAD, 11, P["muted"])
            iy += 22
            if not lst:
                p.text(rx + 20, iy, empty, self.TEXT, 12.5, P["dim"])
                iy += 28
            for r in lst:
                if iy + 26 > top + H - 8:
                    p.text(rx + 20, iy, "…", self.TEXT, 12.5, P["dim"])
                    iy += 22
                    break
                p.text(rx + 20, iy, r["driver"], self.TEXT, 13, P["fg"], maxw=rw - 190)
                p.text(rx + rw - 20, iy + 1, ("until " + r["until"][5:16]) if r["until"] else "", self.TEXT, 12, P["dim"], anchor="ne")
                p.rect(rx + 16, iy + 22, rw - 32, 1, P["line"])
                iy += 28
            iy += 8
        if ap and iy + 34 <= top + H:
            p.wrap(rx + 20, iy, "Applicants join by themselves the moment they pass and a place is free: nothing to approve.",
                   self.TEXT, 11.5, P["dim"], rw - 40, 2)

    def _rules_slot(self, cr, x, y, w, i, s):
        """One requirement of the editor: none / time / total, then the route (time) or the total and its number."""
        P, p = self.pal, self.paint
        p.rect(x, y, w, 38, P["bg"], outline=P["line"], r=6)
        p.text(x + 12, y + 19, f"{i + 1}.", self.HEAD, 13, P["muted"], anchor="w")
        cx = x + 34
        for typ, label in (("none", "None"), ("time", "Time"), ("stat", "Total")):
            can = typ != "time" or bool(cr["routes"])
            cx += p.chip(cx, y + 4, label, s["type"] == typ, (lambda t=typ: self._slot_set(i, t)) if can else None) + 6
        px0 = cx + 4
        if s["type"] == "time":
            name = next((r["name"] for r in cr["routes"] if r["key"] == s["route"]), "") or s["route"] or "pick a route"
            self._picker(px0, y + 3, x + w - 6 - px0, name, (lambda dl: self._slot_cycle(i, dl)) if len(cr["routes"]) > 1 else None,
                         h=32, px=12.5)
        elif s["type"] == "stat":
            unit = next((x_["unit"] for x_ in cr["stats"] if x_["id"] == s["stat"]), s["stat"])
            self._picker(px0, y + 3, x + w - 150 - px0, "XP (rank)" if s["stat"] == "rank" else unit,
                         (lambda dl: self._slot_cycle(i, dl)) if len(cr["stats"]) > 1 else None, h=32, px=12.5)
            sx = x + w - 140
            p.rect(sx, y + 3, 134, 32, P["raised"], outline=P["line2"], r=6)
            p.button(sx + 3, y + 6, 28, 26, "-", lambda: self._slot_n(i, -1), "ghost", 12, icon="minus")
            p.text(sx + 67, y + 19, fmt_num(s["n"]), self.HEAD, 13, P["fg"], anchor="center", maxw=70)
            p.button(sx + 103, y + 6, 28, 26, "+", lambda: self._slot_n(i, 1), "ghost", 12, icon="plus")
        else:
            p.text(px0 + 6, y + 19, "no requirement here", self.TEXT, 12.5, P["dim"], anchor="w")

    def _crew_none(self, d, cr, top, ok=True):
        P, p = self.pal, self.paint
        x, w = self.CX, self.CW
        a, invs, finder = cr["application"], cr["invites"], cr["finder"]
        fee = cr["rules"]["create_fee"]
        self.card(x, top, w, 300)
        p.art(x + 1, top + 1, 360, 298, "crew")
        tx, tw = x + 390, w - 420
        p.text(tx, top + 30, "NO CREW YET", self.HEAD, 11, P["accent"])
        p.text(tx, top + 52, "JOIN OR FOUND A CREW", self.COND, 34, P["fg"], maxw=tw)
        used = p.wrap(tx, top + 104, f"A crew is a team of up to {cr['rules']['max_members']} drivers on the career board. Open crews "
                      "take you at once, an invite always works, and a crew with an entry test takes you by itself the moment a run "
                      "makes you pass. Or found your own: you lead it and pick who can join"
                      + (f" (founding costs {fmt_money(d['currency'], fee)})." if fee else " (free)."), self.TEXT, 14, "#c9ced6", tw, 5)
        by = top + 116 + used
        p.button(tx, by, 176, 36, f"Find a crew · {len(finder)}" if finder else "Find a crew", lambda: self._tab("crew", "find"))
        why = crew_found_block(d)          # 5.2: founding is in game too (name and tag boxes in its confirm box)
        p.button(tx + 188, by, 176, 36, "Found a crew", self._crew_found_box if ok and not why else None, "ghost", 12)
        if invs or a:
            p.button(tx + 376, by, 210, 36, "Invites & application", lambda: self._tab("crew", "invites"), "ghost", 12)
        if why and ok:
            p.text(tx, by + 44, why[0].upper() + why[1:] + ".", self.TEXT, 12.5, P["warn"], maxw=tw)
        ry = top + 312
        if a:
            n_ok = sum(1 for r in a["reqs"] if r["ok"])
            self.card(x, ry, w, 64, accent=a["state"] == "pending")
            p.text(x + 20, ry + 12, f"Applied to {a['name']}" if a["state"] == "pending" else f"Application to {a['name']}: {a['state']}",
                   self.TEXT, 14.5, P["fg"], maxw=w - 220, bold=True)
            p.text(x + 20, ry + 38, f"{n_ok} of {len(a['reqs'])} requirements met" + (f" · waits until {a['until'][5:16]}" if a["until"]
                                                                                       and a["state"] == "pending" else ""),
                   self.TEXT, 12.5, P["muted"], maxw=w - 220)
            p.button(x + w - 170, ry + 16, 150, 32, "Progress", lambda: self._tab("crew", "invites"), "ghost", 11.5)
            ry += 74
        if invs:
            self.card(x, ry, w, 64, accent=True)
            p.text(x + 20, ry + 12, f"{len(invs)} invite{'s' if len(invs) != 1 else ''} for you", self.TEXT, 14.5, P["fg"], bold=True)
            p.text(x + 20, ry + 38, ", ".join(i["name"] + (f" (from {i['from']})" if i["from"] else "") for i in invs[:3]),
                   self.TEXT, 12.5, P["muted"], maxw=w - 220)
            p.button(x + w - 170, ry + 16, 150, 32, "Invites", lambda: self._tab("crew", "invites"), "ghost", 11.5)

    def _crew_invites(self, d, cr, top, ok):
        P, p = self.pal, self.paint
        x, w = self.CX, self.CW
        lw = 560
        rx, rw = x + lw + 12, w - lw - 12
        a, rules = cr["application"], cr["rules"]
        # my application: progress per requirement, withdraw
        self.colhead(x, top, lw, "Your application", f"waits up to {rules['apply_days']} days")
        if not a:
            self.notice(x, top + 32, lw, 160, "No application", "Apply to a crew with an entry test in Find a crew: you join by "
                        "yourself the moment a run makes you pass.", "drive", ("Find a crew", lambda: self._tab("crew", "find")))
        else:
            H = 484
            self.card(x, top + 32, lw, H, accent=a["state"] == "pending")
            word, kind = {"pending": ("waiting", "accent"), "joined": ("joined", "ok"), "withdrawn": ("withdrawn", "grey"),
                          "expired": ("ran out", "warn"), "closed": ("closed", "grey")}[a["state"]]
            pw = p.pill(x + lw - 20, top + 52, word, kind, 11, anchor="e")
            p.text(x + 20, top + 46, a["name"].upper(), self.COND, 26, P["fg"], maxw=lw - 60 - pw)
            info = (f"applied {a['since'][5:16]}" + (f" · waits until {a['until'][5:16]}" if a["until"] else "")) if a["state"] == "pending" \
                else f"{word} {a['ended'][5:16]}".strip()
            p.text(x + 20, top + 86, info[:1].upper() + info[1:], self.TEXT, 12.5, P["muted"], maxw=lw - 40)
            n, n_ok = len(a["reqs"]), sum(1 for r in a["reqs"] if r["ok"])
            need = ("" if not n else "You need it." if n == 1 else "You need all of them." if a["gate"] == "all" else "You need any one of them.")
            p.text(x + 20, top + 110, (f"{n_ok} of {n} requirement{'s' if n != 1 else ''} met. {need}" if n else "No requirements to show.")
                   + (" It is full: a place must be free too." if a["full"] else ""), self.TEXT, 13, P["fg"], maxw=lw - 40)
            ry = top + 140
            for r in a["reqs"][:4]:
                self._crew_req(x + 16, ry, lw - 32, r, 58)
                ry += 66
            by = top + 32 + H - 58
            if a["state"] == "pending" and a["crew"]:
                p.button(x + 20, by, 160, 34, "Withdraw", (lambda cid=a["crew"]: self.mode.ask("crew_withdraw", {"crew": cid})) if ok else None,
                         "ghost", 12)
                p.wrap(x + 196, by + 1, "No button to join: a run that makes you pass (and a free place) is enough.",
                       self.TEXT, 12, P["muted"], lw - 216, 2)
            else:
                p.wrap(x + 20, by + 1, "Shown for a day after it ended. Apply again from Find a crew.", self.TEXT, 12, P["muted"], lw - 40, 2)
        # invites to me
        self.colhead(rx, top, rw, "Invites for you", f"an invite lasts {rules['invite_hours']} h")
        iy = top + 32
        invs = cr["invites"]
        if not invs:
            p.text(rx, iy + 6, "No invites right now.", self.TEXT, 13.5, P["dim"])
            iy += 34
        shown, page, pages = page_slice(invs, 4, self.mode.nav.page.get("crew_inv", 0))     # 5.2: pages, not the website
        self.mode.nav.page["crew_inv"] = page
        if pages > 1:
            self._pager = ("crew_inv", pages)
        for i in shown:
            self.card(rx, iy, rw, 84, accent=True)
            self._crew_name(rx + 18, iy + 12, i["name"], i["tag"], 20, rw - 36 - 130)
            p.text(rx + 18, iy + 50, (f"from {i['from']}" if i["from"] else "an invite") + (f" · until {i['until'][5:16]}" if i["until"] else ""),
                   self.TEXT, 12.5, P["muted"], maxw=rw - 36 - 130)
            if cr["mine"]:
                p.text(rx + rw - 18, iy + 42, "leave your crew first", self.TEXT, 12, P["dim"], anchor="e")
            elif i["crew"]:
                p.button(rx + rw - 114, iy + 26, 96, 32, "Join", (lambda cid=i["crew"]: self.mode.ask("crew_join", {"crew": cid})) if ok else None,
                         px=11.5)
            iy += 92
        if pages > 1:
            self.pager(rx, iy, rw, "crew_inv", page, pages)
            iy += 36
        p.wrap(rx, iy + 8, "An invite skips the entry test. Ignore it and it runs out by itself.", self.TEXT, 12.5, P["muted"], rw, 2)

    def _crew_find(self, d, cr, top, ok):
        P, p = self.pal, self.paint
        x, w = self.CX, self.CW
        nav = self.mode.nav
        lst = cr["finder"]
        if not lst:
            if cr["mine"]:
                return self.notice(x, top, w, 150, "No other crews yet", "Yours is the only crew on the server so far.", "drive")
            why = crew_found_block(d)
            return self.notice(x, top, w, 150, "No crews yet", "Found the first one: you lead it and pick who can join.", "drive",
                               ("Found a crew", self._crew_found_box if ok and not why else None))
        items, page, pages = page_slice(lst, 6, nav.page.get("crews", 0))
        nav.page["crews"] = page
        self._pager = ("crews", pages)
        tw, th = (w - 24) / 3, 240
        for n, c in enumerate(items):
            self._crew_card(cr, c, x + (n % 3) * (tw + 12), top + (n // 3) * (th + 10), tw, th, ok)
        py = top + 2 * (th + 10)
        if pages > 1:
            self.pager(x, py, w, "crews", page, pages)
        else:
            p.text(x, py + 8, "Sorted by the crews' total XP. Full and invite-only crews take new drivers by invite.", self.TEXT, 12.5,
                   P["muted"], maxw=w)

    def _crew_card(self, cr, c, tx, ty, tw, th, ok):
        P, p = self.pal, self.paint
        self.card(tx, ty, tw, th, accent=c["invited"])
        self._crew_name(tx + 18, ty + 12, c["name"], c["tag"], 21, tw - 36)
        p.text(tx + 18, ty + 44, (f"{c['leader']} leads · " if c["leader"] else "") + f"{c['size']} / {c['max']} drivers", self.TEXT, 12.5,
               P["muted"], maxw=tw - 36)
        word = {"open": "open", "invite": "invite only", "test": "entry test"}[c["mode"]]
        if c["mode"] == "test" and len(c["reqs"]) > 1:
            word += " · all" if c["gate"] == "all" else " · any one"
        pw = p.pill(tx + 18, ty + 68, word, "accent" if c["mode"] == "test" else "grey", 10.5)
        if c["invited"]:
            p.pill(tx + 26 + pw, ty + 68, "invited you", "ok", 10.5)
        ly = ty + 96
        if c["mode"] == "test" and c["reqs"]:
            for r in c["reqs"][:3]:
                if r["ok"]:
                    p.icon(tx + 26, ly + 8, "check", 11, P["money"])
                else:
                    p.icon(tx + 26, ly + 8, "minus", 11, P["dim"])
                p.text(tx + 40, ly, r["text"], self.TEXT, 12, P["fg"], maxw=tw - 58)
                p.text(tx + 40, ly + 16, crew_progress(r), self.TEXT, 11.5, P["money"] if r["ok"] else P["muted"], maxw=tw - 58)
                ly += 34
        else:
            p.wrap(tx + 18, ly, {"open": "Anyone joins at once while there is a free place.", "invite": "Only drivers its leader "
                                 "invites can join.", "test": "An entry test without requirements yet."}[c["mode"]],
                   self.TEXT, 12.5, P["muted"], tw - 36, 2)
        by = ty + th - 44
        a = cr["application"]
        if cr["mine"]:
            p.text(tx + 18, by + 16, "leave your crew first", self.TEXT, 12, P["dim"], anchor="w")
        elif a and a["state"] == "pending" and a["crew"] and a["crew"] == c["id"]:
            wp = p.pill(tx + 18, by + 7, "applied", "accent", 10.5)
            p.text(tx + 28 + wp, by + 16, "you join when you pass", self.TEXT, 12, P["muted"], anchor="w", maxw=tw - 46 - wp)
        elif c["id"] and c["can"] in ("join", "apply"):
            p.button(tx + 18, by, tw - 36, 32, "Join" if c["can"] == "join" else "Apply",
                     (lambda cid=c["id"]: self.mode.ask("crew_join", {"crew": cid})) if ok else None,
                     "primary" if c["can"] == "join" else "ghost", 11.5)
        elif c["can"] == "full":
            p.text(tx + 18, by + 16, f"full ({c['size']} of {c['max']})", self.TEXT, 12, P["dim"], anchor="w")
        elif c["can"] == "invite_only":
            p.text(tx + 18, by + 16, "invite only: ask its leader for an invite", self.TEXT, 12, P["dim"], anchor="w", maxw=tw - 36)

    def scr_badges(self, d):
        P, p = self.pal, self.paint
        x, y, w = self.CX, self.CY, self.CW
        nav = self.mode.nav
        bs = d["badges"]
        if not bs:
            return self.notice(x, y, w, 170, "Sign in to see all your badges" if not d["private"] else "No badges yet",
                               ("Newest: " + ", ".join(d["badges_latest"]) + ". " if d["badges_latest"] else "")
                               + ("Your badges and their progress are private: sign in with Steam (F7 > Settings) to see them."
                                  if not d["private"] else "Badges show here once the server sends them."), "key" if not d["private"] else "book",
                               ("How to sign in", lambda: self.mode.go("settings")) if not d["private"] else None)
        groups = ["All"] + sorted({b["group"] for b in bs if b["group"]})
        g = nav.sel.get("bgroup", "All")
        cx = x
        for name in groups:
            n = len(bs) if name == "All" else sum(1 for b in bs if b["group"] == name)
            cx += p.chip(cx, y, name, g == name, lambda nm=name: self._bgroup(nm), str(n)) + 6
            if cx > x + w - 200:
                break
        p.text(x + w, y + 15, f"{sum(1 for b in bs if b['earned'])} of {len(bs)} earned", self.TEXT, 13, P["muted"], anchor="e")
        items, page, pages = page_slice(bs, 25, nav.page.get("badges", 0))
        nav.page["badges"] = page
        self._pager = ("badges", pages)
        tw, th = (w - 40) / 5, 100
        for n, b in enumerate(items):
            tx, ty = x + (n % 5) * (tw + 10), y + 44 + (n // 5) * (th + 10)
            got, hid = bool(b["earned"]), b["hidden"] and not b["earned"]
            dimmed = g != "All" and b["group"] != g
            self.card(tx, ty, tw, th)
            p.shield(tx + 28, ty + 34, 16, got, hid)
            col = P["dim"] if dimmed else P["fg"]
            p.text(tx + 52, ty + 12, "Secret badge" if hid else b["name"], self.TEXT, 13, col, maxw=tw - 62, bold=True)
            p.wrap(tx + 52, ty + 32, "Earn it to see what it was" if hid else b["desc"], self.TEXT, 11, P["dim"] if dimmed else P["muted"], tw - 62, 2)
            if got:
                p.text(tx + 52, ty + 76, f"earned {b['earned'][5:] or b['earned']}", self.TEXT, 11, P["dim"] if dimmed else P["accent"], bold=True)
            elif not hid:
                p.bar(tx + 52, ty + 82, tw - 66, 5, _frac(b["progress"], b["target"]), P["line2"] if dimmed else None)
        if pages > 1:
            self.pager(x, y + 44 + 5 * (th + 10), w, "badges", page, pages)

    def _bgroup(self, name):
        self.mode.nav.sel["bgroup"] = name
        self.render()

    def scr_history(self, d):
        P, p = self.pal, self.paint
        x, y = self.CX, self.CY
        lw = 700
        self.card(x, y, lw, 500)
        cols = ((x + 16, "WHEN", "nw"), (x + 120, "WHAT", "nw"), (x + 380, "WHERE", "nw"), (x + lw - 70, "MONEY", "ne"), (x + lw - 16, "XP", "ne"))
        for cx, lab, an in cols:
            p.text(cx, y + 14, lab, self.HEAD, 11, P["muted"], anchor=an)
        p.rect(x + 12, y + 38, lw - 24, 1, P["line"])
        ry = y + 46
        if not d["history"]:
            p.text(x + 16, ry + 10, "Nothing yet: your payouts and purchases show here.", self.TEXT, 13.5, P["dim"])
        for h in d["history"][:10]:
            p.text(x + 16, ry + 12, h["at"], self.MONO, 12.5, P["muted"])
            p.text(x + 120, ry + 12, h["what"], self.TEXT, 13.5, P["fg"], maxw=250)
            p.text(x + 380, ry + 12, h["route"], self.TEXT, 13, P["muted"], maxw=lw - 380 - 150)
            if h["money"]:
                p.text(x + lw - 70, ry + 12, ("+" if h["money"] > 0 else "") + fmt_money(d["currency"], h["money"]), self.HEAD, 13,
                       P["money"] if h["money"] > 0 else P["danger"], anchor="ne")
            if h["xp"]:
                p.text(x + lw - 16, ry + 12, f"+{h['xp']}", self.HEAD, 13, P["muted"], anchor="ne")
            p.rect(x + 12, ry + 43, lw - 24, 1, P["line"])
            ry += 44
        p.wrap(x, y + 512, "The last 10 lines; your full history is on chilleddvs.com/evo/me.", self.TEXT, 12.5, P["muted"], lw, 2)
        # what this app sent
        rx, rw = x + lw + 12, self.CW - lw - 12
        self.card(rx, y, rw, 620)
        p.text(rx + 18, y + 16, "SENT FROM THIS APP", self.COND, 18, P["fg"])
        sent = (d.get("net") or {}).get("sent") or []
        ry = y + 52
        if not sent:
            p.wrap(rx + 18, ry, "Your last 10 actions from this menu show here with what the website said.", self.TEXT, 12.5, P["dim"], rw - 36, 3)
        now = time.time()
        for s in sent[:MENU_KEEP_SENT]:
            st = s["state"]
            long_wait = st in ("queued", "sent", "sending", "retry") and now - s["at"] >= MENU_WAIT_LONG_S
            col = {"done": P["money"], "failed": P["danger"]}.get(st, P["warn"] if long_wait else P["muted"])
            p.text(rx + 18, ry, s["label"], self.TEXT, 13, P["fg"], maxw=rw - 120, bold=True)
            p.text(rx + rw - 18, ry, {"sending": "sending", "queued": "waiting", "sent": "waiting", "retry": "waiting"}.get(st, st),
                   self.HEAD, 11.5, col, anchor="ne")              # 6.1: "retry" (the roleplay outbox) reads as waiting
            p.text(rx + 18, ry + 20, (s["result"] if st == "retry" else "still waiting for the career server" if long_wait
                                      else s["result"]) or "", self.TEXT, 11.5, P["muted"], maxw=rw - 36)
            ry += 54

    def scr_settings(self, d):
        P, p = self.pal, self.paint
        x, y = self.CX, self.CY
        cw = (self.CW - 12) / 2
        c = self.mode.c
        self.card(x, y, cw, 620)
        p.text(x + 20, y + 18, "SIGN-IN", self.COND, 20, P["fg"])
        st = (d.get("net") or {}).get("status")
        link = getattr(self.mode, "link", None)
        waiting = link is not None and link.state == "waiting"
        conf = c.get("signed_via") == "config"     # 6.1 (ZC-03): the token came from an old config.json
        if d["private"]:
            title, text, ic, col = f"Signed in as {d['driver']}", ("with the drag_token in config.json next to the app; "
                                                                   "Sign in with Steam replaces it" if conf else
                                                                   "with Steam, on this PC (nothing to copy, ever)"), "check", P["money"]
        elif waiting:                              # 6.1 (LINK-1): the page makes you type the code, it no longer shows it
            title, text, ic, col = "Type this code on the page", "Your browser shows chilleddvs.com/evo/link: sign in with " \
                "Steam there, type the code below and press Link this app.", "globe", P["accent"]
        elif d["token"] and st == "bad_key":
            title, text, ic, col = "Sign-in refused", ("The website did not take the drag_token in config.json" if conf else
                                                       "The website did not take this PC's sign-in") + \
                ": press Sign in with Steam again.", "warn", P["danger"]
        elif d["token"] and st == "off":
            title, text, ic, col = "App sign-in not on yet", "The website does not take app sign-ins yet: you see your public card.", "warn", P["warn"]
        elif d["token"] and st == "unknown":
            title, text, ic, col = "No career for this token yet", "Finish a free-roam route on the Nords server first.", "warn", P["warn"]
        elif d["token"]:
            title, text, ic, col = "Signing in…", ((d.get("net") or {}).get("error") or "talking to chilleddvs.com"), "globe", P["muted"]
        else:
            title, text, ic, col = "Not signed in", ("Sign in with Steam to get paid. The drag_token in config.json is switched "
                                                     "off for this Windows user." if c.get("config_token_off") else
                                                     "You see your public card only. Sign in with Steam to get paid, buy, bet "
                                                     "and enter races."), "warn", P["warn"]
        self.card(x + 16, y + 52, cw - 32, 76)
        p.icon(x + 40, y + 90, ic, 18, col)
        p.text(x + 62, y + 66, title, self.TEXT, 15, P["fg"], maxw=cw - 100, bold=True)
        p.wrap(x + 62, y + 90, text, self.TEXT, 12, P["muted"], cw - 100, 2)
        sy = y + 142
        # 6.1 (ZC-08): the same rule as the sign-in page: Sign in with Steam whenever not signed in, refused or waiting,
        # with Sign out next to it while a token is there
        if not d["token"] or st == "bad_key" or waiting:
            p.button(x + 20, sy, 230, 36, "Open the page again" if waiting else "Sign in with Steam",
                     lambda: self.mode.sign_in(), "ghost" if waiting else "primary", 12.5)
            if d["token"]:
                p.button(x + 262, sy, 150, 36, "Sign out", lambda: self.mode.sign_out(), "ghost", 11.5)
        else:
            p.button(x + 20, sy, 150, 36, "Sign out", lambda: self.mode.sign_out(), "ghost", 11.5)
            p.button(x + 182, sy, 230, 36, "My page on chilleddvs.com", lambda: self.mode.go("web"), "ghost", 11.5)
        sy += 50
        if waiting:                                # 6.1 (LINK-1 / LINK-5): the code big, to type on the page
            p.text(x + 20, sy, "YOUR CODE", self.HEAD, 11, P["accent"])
            p.text(x + 20, sy + 14, link.check, self.COND, 44, P["fg"])
            sy += 74
            sy += p.wrap(x + 20, sy, "Type this code on chilleddvs.com/evo/link. Didn't ask for it? Ignore it.",
                         self.TEXT, 12, P["muted"], cw - 40, 3) + 10
        else:
            sy += p.wrap(x + 20, sy, "Your browser opens: sign in with Steam and type the code. That's it.", self.TEXT, 12, P["muted"], cw - 40, 4) + 10
        sy = self._settings62(d, x, sy, cw)              # 2026-12-20 (6.2, 4.3): replaces 6.1's Roleplay row
        keys = (f"{self.mode.key} opens and closes this menu, also while EVO has focus "
                f"({'RegisterHotKey' if getattr(self.mode.hotkey, 'mode', '') == 'hotkey' else 'key polling'}); full menu only "
                f"when parked (above {int(MENU_PARK_KMH)} km/h: the small read-only card). Drag duels keep F9 and F10.")
        if sy + len(p.lines(keys, self.TEXT, 12, cw - 40, 4)) * 12 * 1.35 <= y + 612:     # only when it fits whole
            p.wrap(x + 20, sy, keys, self.TEXT, 12, P["muted"], cw - 40, 4)
        # look
        rx = x + cw + 12
        self.card(rx, y, cw, 620)
        p.text(rx + 20, y + 18, "LOOK", self.COND, 20, P["fg"])
        ry = y + 60

        def row(label, sub):
            p.text(rx + 20, ry, label, self.TEXT, 14, P["fg"], bold=True)
            p.text(rx + 20, ry + 22, sub, self.TEXT, 12, P["muted"], maxw=cw - 230)
            p.rect(rx + 16, ry + 50, cw - 32, 1, P["line"])
        lang = c.get("lang", "auto") if c.get("lang") in evo_i18n.LANGS else "auto"     # 6.3 (21/12)
        row("Language", evo_i18n.LANG_NAMES.get(evo_i18n.LANG, "English") + (" (Windows)" if lang == "auto" else "")
            + " \u00b7 Language / Idioma")
        cx = rx + cw - 20
        for name in ("es", "en", "auto"):
            f = self.font(self.HEAD, 12)
            wch = f.measure(evo_i18n.tr(name).upper()) / self.S + 22
            cx -= wch
            p.chip(cx, ry + 4, name, lang == name, lambda n=name: self.mode.set_setting("lang", n))
            cx -= 6
        ry += 66
        row("Accent colour", MENU_ACCENTS.get(c.get("menu_accent"), MENU_ACCENTS["amber"])[2])
        sx = rx + cw - 20 - len(MENU_ACCENTS) * 40
        for name, (col, _on, label) in MENU_ACCENTS.items():
            tag = self.tag()
            on = c.get("menu_accent", "amber") == name
            p.rect(sx, ry + 2, 32, 32, col, outline=P["fg"] if on else P["line2"], width=3 if on else 1, r=6, tags=(tag,))
            p.bind(tag, lambda n=name: self.mode.set_setting("menu_accent", n))
            sx += 40
        ry += 66
        row("Menu size", "auto = 1280x720 at 1080p, scaled for 1440p / 4K")
        cx = rx + cw - 20
        for name in reversed(tuple(MENU_SIZES)):
            f = self.font(self.HEAD, 12)
            wch = f.measure(evo_i18n.tr(name).upper()) / self.S + 22
            cx -= wch
            p.chip(cx, ry + 4, name, c.get("menu_size", "auto") == name, lambda n=name: self.mode.set_setting("menu_size", n))
            cx -= 6
        ry += 66
        row("Dim the game behind the menu", "click the dimmed game to close")
        self.toggle(rx + cw - 72, ry + 4, c.get("menu_dim", True), lambda: self.mode.set_setting("menu_dim", not c.get("menu_dim", True)))
        ry += 66
        row("Small card position", "where the read-only card shows while driving")
        cx = rx + cw - 20
        for name in ("left", "right"):
            f = self.font(self.HEAD, 12)
            wch = f.measure(evo_i18n.tr(name).upper()) / self.S + 22
            cx -= wch
            p.chip(cx, ry + 4, name, c.get("menu_peek_pos", "right") == name, lambda n=name: self.mode.set_setting("menu_peek_pos", n))
            cx -= 6
        ry += 66
        # 6.1 (2026-12-20): the HUD bar (score, wallet, next contract, drag lights) and the solo drag timer
        row("HUD position", "the bar with score, wallet and next contract")
        cx = rx + cw - 20
        for name in ("bottom", "top"):
            f = self.font(self.HEAD, 12)
            wch = f.measure(evo_i18n.tr(name).upper()) / self.S + 22
            cx -= wch
            p.chip(cx, ry + 4, name, c.get("hud_pos", "top") == name, lambda n=name: self.mode.set_setting("hud_pos", n))
            cx -= 6
        ry += 66
        row("Drag timer", "auto: arms on brake + revs at a standstill" if c.get("drag_timer", "auto") != "off"
            else "off: no solo timing (duels still work)")
        cx = rx + cw - 20
        for name in ("off", "auto"):
            f = self.font(self.HEAD, 12)
            wch = f.measure(evo_i18n.tr(name).upper()) / self.S + 22
            cx -= wch
            p.chip(cx, ry + 4, name, c.get("drag_timer", "auto") == name, lambda n=name: self.mode.set_setting("drag_timer", n))
            cx -= 6
        ry += 66
        row("App version", f"ChilledDVS EVO {APP_VERSION}" + (" · demo" if self.mode.demo else ""))
        p.button(rx + cw - 160, ry + 6, 140, 32, "How it works", lambda: self.mode.go("manual"), "ghost", 11.5)
        ry += 66
        if ry + 34 <= y + 612:                         # 6.3: the Language row took its place when it does not fit
            p.wrap(rx + 20, ry, "Settings are saved on this PC by themselves: there is no config file to edit.",
                   self.TEXT, 12, P["dim"], cw - 40, 2)

    def toggle(self, x, y, on, cb):
        P, p = self.pal, self.paint
        tag = self.tag()
        p.rect(x, y, 52, 28, P["accent"] if on else P["raised"], outline="" if on else P["line2"], r=14, tags=(tag,))
        p.rect(x + (28 if on else 4), y + 4, 20, 20, P["on_accent"] if on else P["muted"], r=10, tags=(tag,))
        p.bind(tag, cb)

    # -- 6.2 shared --
    def _settings62(self, d, x, sy, cw):
        """F7 > Settings, YOUR DRIVE (2026-12-20, 6.2, 4.3): Share my drive, Realism rules (with the text under the two
        switches), Events and challenges, Crewmate rings, Send my position at events I joined. -> the next y."""
        P, p = self.pal, self.paint
        st, m = set62(self.mode.c), self.mode
        p.text(x + 20, sy, "YOUR DRIVE", self.COND, 20, P["fg"])
        sy += 30

        def line(label, on, cb, enabled=True):
            p.text(x + 20, sy + 14, label, self.TEXT, 13, P["fg"] if enabled else P["dim"], anchor="w", maxw=cw - 110, bold=True)
            if enabled:
                self.toggle(x + cw - 72, sy, on, cb)
            else:                                       # Realism rules need Share my drive (drawn off, not clickable)
                p.rect(x + cw - 72, sy, 52, 28, P["raised"], outline=P["line"], r=14)
                p.rect(x + cw - 68, sy + 4, 20, 20, P["dim"], r=10)
        line(SET62_LABELS["share_drive"], st["share_drive"], lambda: m.set_setting62("share_drive", not st["share_drive"]))
        sy += 32
        line(SET62_LABELS["realism_rules"], st["realism_rules"], lambda: m.set_setting62("realism_rules", not st["realism_rules"]),
             st["share_drive"])
        sy += 32
        sy += p.wrap(x + 20, sy, SET62_RULES_OFF, self.TEXT, 12, P["muted"], cw - 40, 3) + 6
        if _dct(d.get("rent")).get("on") and not st["share_drive"]:      # CARS 3.5: honest about the car link
            sy += p.wrap(x + 20, sy, say62(d.get("texts"), "settings_rp_off"), self.TEXT, 12, P["warn"], cw - 40, 2) + 6
        p.text(x + 20, sy + 14, SET62_LABELS["events"], self.TEXT, 13, P["fg"], anchor="w", maxw=cw - 230, bold=True)
        f = self.font(self.HEAD, 12)
        cx = x + cw - 20
        for name in ("off", "mine", "all"):
            cx -= f.measure(evo_i18n.tr(name).upper()) / self.S + 22
            p.chip(cx, sy, name, st["events"] == name, lambda n=name: m.set_setting62("events", n))
            cx -= 6
        sy += 32
        line(SET62_LABELS["crew_rings"], st["crew_rings"], lambda: m.set_setting62("crew_rings", not st["crew_rings"]))
        sy += 32
        line(SET62_LABELS["event_positions"], st["event_positions"],
             lambda: m.set_setting62("event_positions", not st["event_positions"]))
        return sy + 40
    # -- 6.2 shared --

    def scr_manual(self, d):
        P, p = self.pal, self.paint
        x, y, w = self.CX, self.CY, self.CW
        tw, th = (w - 24) / 3, 300
        M = (("contracts", "Earn by driving", "Finish the timed routes on the Nords free roam: first finish, personal bests, route records, "
              "contracts and races against players all pay. The server log is the referee."),
             ("garage", "Spend it", say62(d.get("texts"), "shop_hint") if _dct(d.get("rent")).get("on") else    # 6.2: CARS 4.2
              "Buy cars for your collection, titles and a number plate, bet on a race or back a driver: "
              "here (signed in) or on chilleddvs.com/evo/me."),
             ("medals", "Medals", "Every route has a bronze, silver and gold time. Beat it and the medal is yours for good. Each medal pays once."),
             ("story", "Chapters", "Five chapters with a few goals each. Goals tick off by themselves; finish all of them for the chapter reward."),
             ("races", "Races, bets, backs", "Club race: pay the fee and race; the top finishers share the pool. Bet: two drivers, "
              "one race, the winner takes both stakes. Back a driver: all the money on one race is one pot for the winner's backers. "
              "Only a race that starts after counts."),
             ("website", "Your page", "chilleddvs.com/evo/me shows all of this with your full history. Crews: found and run one there "
              "or here (Drive > Crew). Sign in with Steam; your drag token lives there."))
        for n, (art, title, text) in enumerate(M):
            tx, ty = x + (n % 3) * (tw + 12), y + (n // 3) * (th + 12)
            self.card(tx, ty, tw, th)
            p.art(tx + 1, ty + 1, tw - 2, 140, art)
            p.text(tx + 18, ty + 154, title.upper(), self.COND, 22, P["fg"], maxw=tw - 36)
            p.wrap(tx + 18, ty + 188, text, self.TEXT, 12.5, P["muted"], tw - 36, 6)

    # -- first day --
    def scr_help(self, d):
        import evo_appstart
        evo_appstart.draw(self, d, "help", getattr(self.mode, "start", None))

    def scr_firstday(self, d):
        import evo_appstart
        evo_appstart.draw(self, d, "firstday", getattr(self.mode, "start", None))
    # -- first day --

    def scr_signin(self, d):
        P, p = self.pal, self.paint
        x, y, w = self.CX, self.CY, self.CW
        st = (d.get("net") or {}).get("status")
        self.card(x, y, w, 420)
        p.art(x + 1, y + 1, 360, 418, "key", meet=True)
        tx, tw = x + 390, w - 420
        link = getattr(self.mode, "link", None)
        waiting = link is not None and link.state == "waiting"
        if waiting:                              # 6.1 (LINK-1): the page makes you type this code (it no longer shows it)
            kick, title, text = "Type this code on the page", "", "Your browser shows chilleddvs.com/evo/link: sign in " \
                "with Steam there, type the code above (no dash needed) and press Link this app. The app signs in by itself " \
                "and restarts once. Did not ask for it? Do not type it anywhere."
        elif d["token"] and st == "bad_key":         # 6.1 r3: the page asks for the app's code (LINK-1), nothing to copy
            kick, title, text = "Your sign-in was refused", "Sign in again", "The website did not accept this PC's sign-in. " \
                "Press Sign in with Steam, sign in in your browser and type the code the app shows."
        elif d["token"] and st in ("off", "busy", "offline", "slow", "starting"):
            kick = "Signed in, but no answer"
            title = {"off": "App sign-in is not on yet", "starting": "Signing in…"}.get(st, "The website is not answering")
            text = ("The website does not take app sign-ins yet, so this page (private: garage, bets, club races, chapters, pay history) "
                    "is not available in the app. Everything is on chilleddvs.com/evo/me.") if st == "off" else \
                "Your private career did not load yet. The menu tries again by itself; the public card still works."
        elif d["token"] and st == "unknown":
            kick, title, text = "No career yet", "Finish a route first", "Your token is fine, but there is no career on that Steam account " \
                "yet. Finish a free-roam route on the Nords server: the career starts with the first finish."
        else:
            kick, title, text = "This page is yours only", "Sign the app in", "Your garage, bets, club races, sponsors and " \
                "chapters are private. Sign in with Steam once: your browser opens, you type the code the app shows, done."
        p.text(tx, y + 36, kick.upper(), self.HEAD, 11, P["accent"])
        if waiting:                              # the code big: 8 characters to type on the website
            p.text(tx, y + 50, link.check, self.COND, 64, P["fg"], maxw=tw)
            used = p.wrap(tx, y + 136, text, self.TEXT, 14, "#c9ced6", tw, 4)
            sy = y + 150 + used
        else:
            p.text(tx, y + 58, title.upper(), self.COND, 34, P["fg"], maxw=tw)
            used = p.wrap(tx, y + 110, text, self.TEXT, 14.5, "#c9ced6", tw, 4)
            sy = y + 124 + used
        if not d["token"] or st == "bad_key" or waiting:
            p.button(tx, sy, 240, 40, "Open the page again" if waiting else "Sign in with Steam", lambda: self.mode.sign_in(),
                     "ghost" if waiting else "primary", 13)
            sy += 56
        p.wrap(tx, sy + 10, 'No password. We only see your public Steam ID.', self.TEXT, 12.5, P["muted"], tw, 3)
        p.button(tx, sy + 62, 240, 36, "My page on chilleddvs.com", lambda: self.mode.go("web"), "ghost", 11.5)

    # -- confirm box and toast
    def draw_modal(self, d, m):
        P, p = self.pal, self.paint
        self.cv.itemconfigure("art", state="hidden")          # child canvases always paint over canvas items
        self.cv.itemconfigure(p.rect(0, 0, MENU_W, MENU_H, "#000000"), stipple="gray50")
        w = 470
        rows = m.get("rows") or []
        note_h = len(p.lines(m.get("note") or "", self.TEXT, 12.5, w - 48, 6)) * 12.5 * 1.35   # 5.1: 6 lines (bet notes)
        h = 144 + 32 * len(rows) + note_h + MENU_ENTRY_H.get(m.get("entry"), 0)
        x, y = (MENU_W - w) / 2, (MENU_H - h) / 2
        p.rect(x, y, w, h, P["panel"], outline=P["line2"], r=10)
        p.rect(x, y, w, 3, P["danger"] if m.get("bad") else P["accent"])
        p.text(x + 24, y + 20, "CONFIRM", self.HEAD, 11, P["danger"] if m.get("bad") else P["accent"])
        p.text(x + 24, y + 38, m.get("title") or "", self.COND, 24, P["fg"], maxw=w - 48)
        ry = y + 80
        if m.get("entry") == "plate":
            ry = self._entry(x + 24, ry, w - 48, m) + 10
        elif m.get("entry") == "crew":
            ry = self._entry_crew(x + 24, ry, w - 48, m) + 10
        for label, val in rows:
            p.text(x + 24, ry + 6, label, self.TEXT, 13, P["muted"])
            p.text(x + w - 24, ry + 6, val, self.HEAD, 13.5, P["fg"], anchor="ne", maxw=w / 2)
            p.rect(x + 20, ry + 30, w - 40, 1, P["line"])
            ry += 32
        used = p.wrap(x + 24, ry + 10, m.get("note") or "", self.TEXT, 12.5, P["muted"], w - 48, 6)
        by = ry + 22 + used
        p.button(x + w - 24 - 170 - 12 - 150, by, 150, 38, "Cancel  [Esc]", lambda: self.mode.back(), "ghost", 12)
        p.button(x + w - 24 - 170, by, 170, 38, f"{m.get('ok') or 'OK'}  [Enter]", self._confirm, "bad" if m.get("bad") else "primary", 12)

    def _drop_boxes(self):
        """The text boxes of a confirm box that closed (or was replaced) go."""
        for _f, e, _v in self._boxes:
            try:
                e.destroy()
            except Exception:
                pass
        self._boxes, self._plate_e, self._entry_for, self._entry_hint = [], None, None, None

    def _box(self, m, field, kind, **style):
        """One text box of confirm box m (5.2: generalised from the 5.0 plate box): made once per box and kept across
        redraws (focus and cursor stay). Every change is cut to what the field takes (entry_filter) and lands in
        m["params"][field]. Enter confirms, Esc cancels; both return "break" (5.1 review: else the menu window's own
        Enter / Esc ran too after the box closed: Enter pressed the focused button again, Esc went back one too far)."""
        tk = self.tk
        var = tk.StringVar(value=entry_filter(kind, (m.get("params") or {}).get(field, "")))
        e = tk.Entry(self.cv, textvariable=var, **style)

        def changed(*_a):
            t = entry_filter(kind, var.get())
            if t != var.get():
                var.set(t)
            if self.mode.nav.modal is m:
                m["params"] = dict(m.get("params") or {}, **{field: t})
                self._hint(m)
        var.trace_add("write", changed)
        e.bind("<Return>", lambda ev: (self._confirm(), "break")[1])
        e.bind("<KP_Enter>", lambda ev: (self._confirm(), "break")[1])
        e.bind("<Escape>", lambda ev: (self.mode.back(), "break")[1])
        if not self._boxes:
            self._plate_e, self._entry_var = e, var
        self._boxes.append((field, e, var))
        return e

    def _entry(self, x, y, w, m):
        """The plate text box. Made once per confirm box and kept across redraws (focus and cursor stay)."""
        if self._plate_e is None or self._entry_for is not m:
            self._drop_boxes()
            self._entry_for = m
            e = self._box(m, "text", "plate", font=self.font(self.MONO, 20, True), justify="center", bg=self.pal["plate"],
                          fg="#111111", insertbackground="#111111", relief="flat", width=10)
            self.win.after(10, lambda: self._plate_e is e and e.focus_set())
        self.cv.create_window((x + w / 2) * self.S, (y + 22) * self.S, window=self._plate_e, anchor="center")
        return y + 48

    def _entry_crew(self, x, y, w, m):
        """5.2: the found-a-crew box: a name box and a tag box (Tab / Shift+Tab go from one to the other, Enter confirms,
        Esc cancels) and one line under them that says what is still wrong, live."""
        P, p, S = self.pal, self.paint, self.S
        tw = 104
        nw = w - tw - 12
        if self._plate_e is None or self._entry_for is not m:
            self._drop_boxes()
            self._entry_for = m
            style = dict(font=self.font(self.TEXT, 16), bg=P["raised"], fg=P["fg"], insertbackground=P["fg"], relief="flat",
                         highlightthickness=1, highlightbackground=P["line2"], highlightcolor=P["accent"])
            name = self._box(m, "name", "crew_name", **style)
            tag = self._box(m, "tag", "crew_tag", justify="center", **style)
            for a, b in ((name, tag), (tag, name)):          # the two boxes only: Tab never leaves them by surprise
                a.bind("<Tab>", lambda ev, b=b: (b.focus_set(), "break")[1])
                a.bind("<Shift-Tab>", lambda ev, b=b: (b.focus_set(), "break")[1])
            self.win.after(10, lambda: self._plate_e is name and name.focus_set())
        boxes = dict((f, e) for f, e, _v in self._boxes)
        p.text(x, y, "CREW NAME  (3 to 24)", self.HEAD, 10.5, P["muted"])
        p.text(x + nw + 12, y, "TAG  (up to 4)", self.HEAD, 10.5, P["muted"])
        self.cv.create_window(x * S, (y + 18) * S, window=boxes["name"], anchor="nw", width=nw * S, height=40 * S)
        self.cv.create_window((x + nw + 12) * S, (y + 18) * S, window=boxes["tag"], anchor="nw", width=tw * S, height=40 * S)
        self._entry_hint = p.text(x, y + 66, "", self.TEXT, 12, P["muted"], tags=("entryhint",))
        self._hint(m, maxw=w)
        return y + 86

    def _hint(self, m, maxw=None, why=None):
        """The line under the crew name / tag boxes: what is still wrong (amber), else what will be sent."""
        if self._entry_hint is None or m.get("entry") != "crew":
            return
        prm = m.get("params") or {}
        name, tag = " ".join(str(prm.get("name") or "").split()), str(prm.get("tag") or "")
        why = why if why is not None else crew_found_problem(name, tag)
        text = why or (f"{name}" + (f" [{tag}]" if tag else " (no tag)") + ": the career checks the name is free")
        try:
            f = self.font(self.TEXT, 12)
            self.cv.itemconfigure(self._entry_hint, text=self.paint.fit(text, f, (maxw or 422) * self.S),
                                  fill=self.pal["warn"] if why else self.pal["money"])
        except Exception:                 # the item went with a redraw: the next draw shows it again
            pass

    def _confirm(self):
        m = self.mode.nav.modal
        if m and m.get("entry") == "plate":
            t = (m.get("params") or {}).get("text", "").strip()
            if not (1 <= len(t) <= 8) or t == (self.mode.data()["plate"] or ""):
                return
        elif m and m.get("entry") == "crew":           # 5.2: found a crew: only a name (and tag) the career can take
            prm = m.get("params") or {}
            name, tag = " ".join(str(prm.get("name") or "").split()), entry_filter("crew_tag", prm.get("tag"))
            why = crew_found_problem(name, tag)
            if why:
                return self._hint(m, why=why)
            m["params"] = {"name": name, "tag": tag}
            m["title"] = confirm_for("crew_create", m["params"], self.mode.data())["title"]
        self.mode.confirm()

    def draw_toast(self, kind, text):
        P, p = self.pal, self.paint
        f = self.font(self.TEXT, 13.5)
        w = min(760, f.measure(text) / self.S + 70)
        x, y = MENU_RAIL + (MENU_W - MENU_RAIL - w) / 2, MENU_H - 58
        col = {"ok": P["money"], "err": P["danger"], "warn": P["warn"], "wait": P["accent"]}.get(kind, P["muted"])
        p.rect(x, y, w, 42, P["raised"], outline=col, r=21)
        p.icon(x + 24, y + 21, {"ok": "check", "err": "warn", "warn": "warn"}.get(kind, "globe"), 14, col)
        p.text(x + 44, y + 21, text, self.TEXT, 13.5, P["fg"], anchor="w", maxw=w - 60)

    # -- the small card while driving
    def show_peek(self):
        tk = self.tk
        if self.peek is None:
            self.peek = tk.Toplevel(self.root)
            self.peek.withdraw()
            self.peek.overrideredirect(True)
            self.peek.attributes("-topmost", True)
            self.peek.configure(bg=self.pal["bg"])
            self.pcv = tk.Canvas(self.peek, bg=self.pal["panel"], highlightthickness=0, bd=0)
            self.pcv.pack(fill="both", expand=True)
            self.ppaint = _Paint(self, self.pcv)
            self.render_peek()
            self.peek.deiconify()
            self.peek.update_idletasks()
            _click_through(self.peek, 235)
        else:
            self.render_peek()
        self.peek.deiconify()
        self.peek.lift()

    def hide_peek(self):
        if self.peek is not None:
            self.peek.withdraw()

    def render_peek(self):
        if self.peek is None:
            return
        P, p = self.pal, self.ppaint
        v = peek_view(self.mode.data(), self.mode.key)
        p.clear()
        w = 400
        rows = len(v["contracts"])
        h = 150 + 26 * rows + (24 if v["week"] else 0) + (22 if v["medal"] else 0) + (0 if v["known"] else 20) \
            + (24 if v["offer"] and v["known"] else 0)
        p.rect(0, 0, w, h, P["panel"], outline=P["line2"])
        p.rect(0, 0, w, 3, P["accent"])
        if not v["known"]:
            p.text(18, 18, "EVO CAREER", self.HEAD, 12, P["accent"])
            p.wrap(18, 44, "No career yet: finish a free-roam route on the Nords server.", self.TEXT, 13, P["muted"], w - 36, 3)
            p.wrap(18, h - 40, v["foot"], self.TEXT, 11, P["dim"], w - 36, 2)
        else:
            wp = p.pill(18, 16, v["rank"], "accent", 11)
            p.text(26 + wp, 26, v["pos"], self.HEAD, 12, P["muted"], anchor="w")
            p.text(w - 18, 10, v["money"], self.COND, 26, P["fg"], anchor="ne")
            p.bar(18, 54, w - 36, 6, v["xp"])
            p.text(18, 66, v["xp_line"], self.TEXT, 12, P["muted"], maxw=w - 36)
            y = 94
            for done, title, prog in v["contracts"]:
                if done:
                    p.icon(28, y + 9, "check", 12, P["money"])
                else:
                    p.rect(21, y + 2, 14, 14, P["panel"], outline=P["line2"], r=3)
                p.text(44, y, title, self.TEXT, 13, P["dim"] if done else P["fg"], maxw=w - 110)
                p.text(w - 18, y, prog, self.HEAD, 12.5, P["muted"], anchor="ne")
                y += 26
            if v["week"]:
                p.rect(18, y + 2, w - 36, 1, P["line"])
                p.text(18, y + 8, v["week"], self.TEXT, 12, P["muted"], maxw=w - 36)
                y += 24
            if v["medal"]:
                p.text(18, y + 4, v["medal"], self.TEXT, 12, P["muted"], maxw=w - 36)
                y += 22
            if v["offer"]:
                p.text(18, y + 4, v["offer"], self.TEXT, 12.5, P["accent"], maxw=w - 36, bold=True)
                y += 24
            p.wrap(18, y + 14, v["foot"], self.TEXT, 11, P["dim"], w - 36, 2)
        self._peek_size = (int(round(w * self.S)), int(round(h * self.S)))
        self.pcv.configure(width=self._peek_size[0], height=self._peek_size[1])
        self.place_peek(force=True)

    def place_peek(self, force=False):
        """6.1: the small card's spot: off the roleplay overlay and the HUD bar (peek_spot); moves only when it changed."""
        if self.peek is None or not getattr(self, "_peek_size", None):
            return
        W, H = self._peek_size
        hb = getattr(self.root, "_evo_hud", None)
        try:
            band = hb.band() if hb is not None else hud_band(self.sw, self.sh, hud_scale(self.sw, self.sh),
                                                             "bottom" if self.mode.c.get("hud_pos") == "bottom" else "top")
        except Exception:
            band = None
        rp = self.mode.rp_rect() if callable(getattr(self.mode, "rp_rect", None)) else None
        side = "left" if self.mode.c.get("menu_peek_pos", "right") == "left" else "right"
        x, y = peek_spot(self.sw, self.sh, W, H, side, self.S, rp, band)
        geo = f"{W}x{H}+{x}+{y}"
        if force or geo != getattr(self, "_peek_geo", None):
            self._peek_geo = geo
            self.peek.geometry(geo)


def make_menu(c, career, overlay=None, drag_root=None, career_root=None):
    """(MenuMode | None, a Tk root run_live must update for the menu | None). The menu shares the drift HUD's root,
    else the drag root, else the career strip's root, else gets a hidden root of its own. Never stops the scorer."""
    if not c.get("menu", True) or career is None:
        return None, None
    own = pump = None
    try:
        import tkinter as tk
        if overlay is not None:
            root = overlay["root"]
        elif drag_root is not None:
            root = drag_root
        elif career_root is not None:
            root = pump = career_root
        else:
            root = own = pump = tk.Tk()
            root.withdraw()
        load_menu_settings(c)
        return MenuMode(c, career, ui=lambda mode: MenuUI(mode, root)), pump
    except Exception as e:
        print("menu disabled:", e)
        if own is not None:
            try:
                own.destroy()
            except Exception:
                pass
        return None, None


def wire_hud(overlay=None, drag=None, career=None, menu=None, rp=None):
    """6.1 (2026-12-20): the HUD bar keeps clear of the roleplay overlay and stays empty while the F7 menu is open; the
    F7 small card keeps clear of both; the bar's Next pill gets the menu's closest medal. Never stops the scorer."""
    try:
        bars = []
        for ui in (overlay or {}, getattr(drag, "ui", None), getattr(career, "hud", None)):
            hb = ui.get("hud") if isinstance(ui, dict) else getattr(ui, "ov", None)
            if isinstance(hb, HudBar) and hb not in bars:
                bars.append(hb)
        rect = getattr(rp, "hud_rect", None)
        for hb in bars:
            if callable(rect):
                hb.rp_rect = rect
            if menu is not None:
                hb.hide_when = lambda menu=menu: menu.state == "menu"
            # 2026-12-20 (6.2, 4.2): the car pill (RPMode.car_pill) and the one toast queue in the bar's third slot
            hb.more_fn = lambda drag_v, career_v, rp=rp: hud_more(rp, drag_v, career_v)
        if menu is not None:
            menu.rp_mode = rp
            TOASTS.settings = menu.c               # 6.2: "Events and challenges" filters the queue
            if career is not None and callable(getattr(menu, "hud_next", None)):
                career.medal = menu.hud_next
            if career is not None and callable(getattr(menu, "hud_next62", None)):
                career.next62 = menu.hud_next62    # 6.2: C2's Next list (the live event first)
                career.rental = menu.rental_last   # 6.2: the DAY PASS flash
    except Exception as e:
        print(f"hud wiring: {e!r}")


def make_rp(c, m, gm=None, menu=None, roots=()):
    """6.0: EVO Roleplay (evo_rp_app) or None. Only with "roleplay": true in config.json; off, the module is never
    imported and the app is exactly 5.2. A missing or broken module is one line: the scorer keeps running."""
    if c.get("roleplay") is not True:
        return None
    try:
        import evo_rp_app
        rp = evo_rp_app.make(c, sys.modules[__name__], m, gm, menu, roots)
    except Exception as e:
        print(f"roleplay disabled: {e!r}")
        return None
    if rp is not None and getattr(rp, "app", None) is None:
        try:                                   # 2026-12-20 (6.2, C-4): its toasts go into this app's one queue
            rp.app = sys.modules[__name__]
        except Exception:
            pass
    return rp


# ---------------------------------------------------------------- runners
# -- phoneui --
def make_phone(c, menu, rp=None):
    """The phone (evo_phone): the menu's pages small, over the game, also while driving. None when "phone" is false in
    config.json, without the F7 menu, or when it cannot start. Never stops the scorer."""
    if menu is None or c.get("phone", True) is False:
        return None
    try:
        import evo_phone
        return evo_phone.make(c, sys.modules[__name__], menu, rp)
    except Exception as e:
        print(f"phone disabled: {e!r}")
        return None
# -- phoneui --


def finish(run_snap, c, menu=None, rp=None):
    if run_snap["score"] < 1: return
    print(f"RUN ENDED: {int(run_snap['score']):,} pts "
          f"(angle {run_snap['max_angle']:.0f}, {run_snap['max_speed']:.0f}km/h, "
          f"{run_snap['dur']:.1f}s)")
    # async so the scoring loop never freezes on the HTTP post
    threading.Thread(target=submit_to_relay, args=(c, run_snap), daemon=True).start()
    if menu is not None:
        drift_shadow(run_snap, c, menu, rp)    # 2026-12-20 (6.2, P2 11.2): the signed drift runs, shadow mode


# -- progression 2.0 --
# 2026-12-20 (6.2, P2 10.5 / 11.2, step B): after each finished DriftRun the app posts {t0, t1, score, ang, vmax, x,
# z} to /api/evo-app/drift (the drag token in X-EVO-Token, never in a URL). While the site answers "shadow" it only
# counts; the app shows nothing new. Only signed in, with Share my drive on (the site checks the run against the
# position feed), while the site serves progress_rules.drift (step B), 5 s to 10 min, at most 120 a day.
DRIFT62 = {"day": "", "n": 0}
DRIFT62_LOCK = threading.Lock()


def drift_shadow_body(run_snap, now, rules, xz=None):
    """Pure: the drift post's body, or None when the run does not qualify (rules: menu_data's d["drift62"])."""
    rules = _dct(rules)
    if not rules:
        return None
    dur = run_snap.get("dur") if isinstance(run_snap, dict) else None
    if not isinstance(dur, (int, float)) or isinstance(dur, bool) or not rules["min_secs"] <= dur <= rules["max_secs"]:
        return None
    t1 = int(now)
    body = {"t0": int(round(now - dur)), "t1": t1, "score": max(0, int(run_snap.get("score") or 0)),
            "ang": round(float(run_snap.get("max_angle") or 0.0), 1), "vmax": round(float(run_snap.get("max_speed") or 0.0), 1)}
    if body["t0"] >= t1 or body["score"] < 1:
        return None
    x, z = xz if isinstance(xz, (tuple, list)) and len(xz) == 2 else (None, None)
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) < 1e6 for v in (x, z)):
        return None                            # no position: the site could not check the run against the feed
    body["x"], body["z"] = round(float(x), 1), round(float(z), 1)
    return body


def drift_shadow(run_snap, c, menu, rp=None, now=None, spawn=True):
    """Post one finished drift run (shadow mode). -> the body sent (in a thread), or None. Never raises."""
    try:
        if not getattr(menu.net, "signed", False) or not set62(c)["share_drive"]:
            return None
        d = menu.data()
        rules = d.get("drift62")
        core = getattr(rp, "core", None)
        sample = getattr(core, "sample", None) if core is not None and getattr(core, "live", True) else None
        xz = (sample.get("x"), sample.get("z")) if isinstance(sample, dict) else None
        now = time.time() if now is None else now
        body = drift_shadow_body(run_snap, now, rules, xz)
        url = site_base(c) + "/api/evo-app/drift"
        if body is None or not token_url_ok(url):
            return None
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        with DRIFT62_LOCK:
            if DRIFT62["day"] != day:
                DRIFT62["day"], DRIFT62["n"] = day, 0
            if DRIFT62["n"] >= rules["max_runs_per_day"]:
                return None
            DRIFT62["n"] += 1

        def post():
            try:
                menu.net._post(url, body)      # the shadow answer {"ok", "signed": false, "shadow": true}: nothing to show
            except Exception:
                pass
        if spawn:
            threading.Thread(target=post, daemon=True).start()
        else:
            post()
        return body
    except Exception:
        return None
# -- progression 2.0 --

def _closing_while_waiting():
    """2026-12-20 (6.1 r3 follow-up): the session ends (WM_ENDSESSION) or the console closes while the app still waits
    for the game. Nothing to save yet (run_live registers its exit hooks later): tell the waiting handler, then end.
    Before: the flag stayed set and the app quit at its first game-loop turn once EVO started."""
    if _CLOSING.is_set():
        _CLOSED.set()
        raise SystemExit(0)


def wait_for_game(c, opener=None, gfx=None, sleep=time.sleep, said=None, tries=None):
    """6.0 zero config: wait for AC EVO (no "is the game running?" exit) and take the driver name from the game when
    config.json has none. -> the physics view and its name. tries: test hook (None = forever).
    6.1 (ZC-09): said defaults to _say (a name the console's code page cannot show never ends the app)."""
    said = said or _say
    opener, gfx = opener or open_shm, gfx or open_graphics
    m, name = opener()
    n = 0
    while not m:
        _closing_while_waiting()
        if n == 0:
            said("Waiting for AC EVO: start the game, this window can stay open (Ctrl-C stops the app).")
        n += 1
        if n == 40:                            # -- first day -- two minutes
            import evo_appstart                # brings its Spanish
            said(evo_appstart.evo_i18n.tr("Still waiting for AC EVO. Start the game and get into a car: this goes on by itself."))
        if tries is not None and n >= tries:
            return None, None
        sleep(3.0)
        m, name = opener()
    if not c.get("driver_name"):
        gm, k = None, 0
        while True:
            _closing_while_waiting()
            if gm is None:
                gm, _ = gfx()
            nm = name_from_graphics(gm.read(G_LAST_NAME + G_NAME_LEN), say=said) if gm is not None else ""
            if nm:
                c["driver_name"] = nm
                said(f"Driver: {nm} (your name in AC EVO)")
                break
            if k == 0:
                said("Waiting for your driver name: get into a car on a server.")
            k += 1
            if tries is not None and k >= tries:
                break
            sleep(2.0)
        if gm is not None:
            try:
                gm.close()
            except Exception:
                pass
    return m, name


WINDOW = None                              # 7.2: evo_window.Window (live only): the app's own window


def start_live(run=None):
    """Live mode (the app without arguments). 2026-12-20 (6.1): one copy at a time (ZC-04; the copy restart_app starts
    waits for the old one to end), the roleplay outbox on disk (F3), closing the window saves first (ZC-10).
    -> 1 when another copy runs (nothing else happened)."""
    global RP_OUTBOX_FILE, WINDOW
    restarted = os.environ.pop(RESTART_ENV, "") == "1"
    if not single_instance(APP_MUTEX, APP_MUTEX_WAIT_S if restarted else 0.0):
        _say("ChilledDVS EVO is already running (look for its other window). This one closes in 10 s, or press Enter.")
        if run is None and sys.stdout is None:       # 7.2: no console: the open window comes to the front
            import evo_window
            evo_window.show_other()
        else:
            hold_window(10.0)
        return 1
    RP_OUTBOX_FILE = os.path.join(APP_HOME, RP_OUTBOX_NAME)
    watch_console_close()
    # -- first day --
    if run is None:                            # live only: tests and demos write no log
        import evo_report
        evo_report.start_log(APP_HOME)         # app.log for F7 > More > Help > Something is wrong
        _say(f"ChilledDVS EVO app {APP_VERSION}")
    # -- first day --
    watch_session_end()                        # 2026-12-20 (6.1 r3): logging off / shutting down saves first too
    c = cfg()
    if run is None:                            # 7.2
        import evo_window
        WINDOW = evo_window.make(c, sys.modules[__name__])
    (run or run_live)(c)
    return 0


def run_live(c):
    m, name = wait_for_game(c, sleep=WINDOW.sleep) if WINDOW is not None else wait_for_game(c)
    print(f"connected to shared memory '{name}'. Drifting scores live.  Ctrl-C to stop.")
    # Per-lap mode needs the graphics page (lap position). If it's there and not
    # disabled in config, the score banks + resets at every start/finish line;
    # otherwise we fall back to the classic per-drift-run scoring.
    gm, gname = open_graphics()
    lap_mode = (gm is not None) and c.get("per_lap", True)
    if lap_mode:
        print(f"PER-LAP mode ON (graphics '{gname}'): drift score builds all lap and banks at the line.")
    elif c.get("per_lap", True):
        print("per-lap mode OFF: couldn't open the graphics page — scoring per drift run instead.")
    else:
        print("per-lap mode disabled in config — scoring per drift run.")
    overlay = make_overlay(c) if c.get("overlay", True) else None
    if overlay:
        print(f"in-game HUD bar ON ({'bottom' if c.get('hud_pos') == 'bottom' else 'top'} centre; F7 > Settings moves it).")
    drag, drag_root = make_drag(c, overlay)
    if drag is not None:
        print((f"DRAG ON: stop, hold the brake and rev to {DRAG_REV_MIN} rpm or more for half a second to arm the timer "
               f"(in gear without the brake: a full second), then launch (needs 100 km/h). " if drag_auto(c) != "off" else
               "DRAG ON, solo timer off (F7 > Settings > Drag timer). ")
              + f"Duels: the Drag tab of the app; {c.get('drag_accept_key', 'F9')} accepts a challenge in the game.")
    career, career_root = make_career(c, overlay, drag_root)
    if career is not None:
        print("CAREER ON: your EVO Career (rank, wallet, payouts) from chilleddvs.com, updated about once a minute "
              "while you are on a ChilledDVS EVO server.")
    menu, menu_root = make_menu(c, career, overlay, drag_root, career_root)
    if menu is not None:
        print(f"MENU ON: {menu.key} opens your EVO Career menu while you are parked; while driving it shows a small "
              "read-only card. " + ("Signed in." if menu.net.signed else
                                    (f"Not signed in: {menu.net.why_off}." if menu.net.why_off else
                                     f"Not signed in yet: {menu.key} > Settings > Sign in with Steam (your browser opens: "
                                     "type the code the app shows there).")))
    rp = make_rp(c, m, gm, menu, (overlay["root"] if overlay else None, drag_root, career_root, menu_root))   # 6.0
    wire_hud(overlay, drag, career, menu, rp)                                                                # 6.1
    if rp is not None and drag is not None:             # -- where -- the drag relay knows which server this driver is on
        try:
            import evo_where
            rp.where = evo_where.Where(drag.net, c["drag_url"].split("/webhook/")[0] + "/api/evo-status")
        except Exception as e:
            print(f"server check disabled: {e!r}")
    # -- first day --
    try:
        import evo_appstart
        evo_appstart.make(c, sys.modules[__name__], menu, rp, drag,
                          (overlay["root"] if overlay else None) or drag_root or career_root or menu_root)
    except Exception as e:
        print(f"first day and help disabled: {e!r}")
    # -- first day --
    phone = make_phone(c, menu, rp)                                                                          # phoneui
    if WINDOW is not None:
        WINDOW.attach(menu, rp, drag)
    # 6.1 (ZC-10): what a restart, Ctrl-C, an error or closing the window must save first (the last hook runs first)
    if menu is not None:
        on_exit(getattr(menu.net, "flush", None))
    if rp is not None:
        act_net = getattr(rp, "act_net", None)          # with the menu off, roleplay runs a MenuNet of its own
        if act_net is not None and (menu is None or act_net is not menu.net):
            on_exit(getattr(act_net, "flush", None))
        on_exit(getattr(rp, "close", None))
    try:
        _live_loop(c, m, gm, lap_mode, overlay, drag, drag_root, career, career_root, menu, menu_root, rp, phone)
    finally:
        run_exit_hooks()
        _CLOSED.set()


def _live_loop(c, m, gm, lap_mode, overlay, drag, drag_root, career, career_root, menu, menu_root, rp, phone=None):
    """run_live's loop (6.1: on its own, so run_live can save in a finally around it)."""
    drag_err, career_err, menu_err, rp_err = {"t": 0.0}, {"t": 0.0, "ui": 0.0}, {"t": 0.0, "ui": 0.0}, {"t": 0.0}
    live = GameLive(lambda: read_packet_id(m)) if career is not None and drag is None else None
    session_best = 0
    run = DriftRun(); last = time.time(); last_speed = 0.0
    prev_pos = None
    while True:
        if _CLOSING.is_set():                  # 6.1: the console window is closing: save (run_live's finally), end
            raise SystemExit(0)
        now = time.time(); dt = now - last; last = now
        if dt <= 0 or dt > 1: dt = 0.016
        speed, vel, heading, tyres_out = read_telemetry(m)
        angle = drift_angle(vel, heading, c["invert_angle"])
        crashed = (tyres_out >= 4) or (last_speed - speed > 80)   # all wheels off / hard wall hit only
        last_speed = speed
        snap = score_step(run, angle, speed, crashed, dt, now, lap_mode=lap_mode)
        if snap:
            session_best = max(session_best, int(snap["score"]))
            finish(snap, c, menu, rp)          # 6.2: + the drift shadow post
        if lap_mode:
            pos = read_lap_pos(gm)
            # crossing the start/finish line: position falls from near-1 back to near-0
            if prev_pos is not None and prev_pos > LAP_CROSS_HI and pos < LAP_CROSS_LO:
                if run.active and run.score >= 1:
                    snap = run.snapshot(now)
                    session_best = max(session_best, int(snap["score"]))
                    print(f"\n  LAP DONE — banking {int(snap['score']):,} pts")
                    finish(snap, c, menu, rp)
                run.reset()
            prev_pos = pos
        update_overlay(overlay, run, angle, session_best)
        if drag is not None:
            try:                         # drag must never stop the drift scorer
                rpm, gear, brake = read_launch(m)          # 6.1: the solo timer arms on held revs at a standstill,
                drag.tick(speed, now, rpm, brake=brake, gear=gear)   # with the brake down or a gear in
                if drag_root is not None:
                    drag_root.update()
            except Exception as e:
                if now - drag_err["t"] > 10:
                    drag_err["t"] = now
                    print(f"\n  [drag] error: {e!r}")
        if career is not None:
            try:                         # the career strip must never stop the drift scorer either
                connected = bool(drag.net.snapshot().get("me")) if drag is not None else live.step(now)
                career.tick(now, connected)
                if career_root is not None and now - career_err["ui"] >= 0.1:
                    career_err["ui"] = now
                    career_root.update()
            except Exception as e:
                if now - career_err["t"] > 10:
                    career_err["t"] = now
                    print(f"\n  [career] error: {e!r}")
        if menu is not None:
            try:                         # the menu must never stop the drift scorer either
                menu.tick(now, speed)
                if menu_root is not None and now - menu_err["ui"] >= (0.03 if menu.active() or phone and phone.open_ else 0.1):
                    menu_err["ui"] = now
                    menu_root.update()
            except Exception as e:
                if now - menu_err["t"] > 10:
                    menu_err["t"] = now
                    print(f"\n  [menu] error: {e!r}")
        if rp is not None:
            try:                         # 6.0: roleplay must never stop the drift scorer either
                rp.tick(now, speed)
            except Exception as e:
                if now - rp_err["t"] > 10:
                    rp_err["t"] = now
                    print(f"\n  [roleplay] error: {e!r}")
        # -- first day --
        if menu is not None and getattr(menu, "start", None) is not None:
            menu.start.tick(now, speed)        # catches its own errors
        # -- first day --
        # -- phoneui --
        if phone is not None:
            phone.safe_tick(now, speed)        # never raises
        # -- phoneui --
        if WINDOW is not None:
            WINDOW.tick(now)                   # 7.2: never raises
        if run.active:
            print(f"\r  drifting: {int(run.score):>7,} pts  angle {angle:4.0f}  "
                  f"{speed:3.0f}km/h  x{run.mult:.1f}   ", end="")
        time.sleep(0.02)

# ---------------------------------------------------------------- in-game overlay
def make_overlay(c):
    """The drift score on the HUD bar (6.1: the main pill of the bar, top or bottom centre; 3.0-6.0 a box of its own top
    left). -> {"root": the app's Tk root (hidden; the drag, career, menu and roleplay windows hang on it), "hud"}."""
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        return {"root": root, "hud": hud_for(root, c)}
    except Exception as e:
        print("overlay disabled:", e)
        return None

def update_overlay(ov, run, angle, session_best):
    if ov is None:
        return
    try:
        ov["hud"].set_drift(run.active, run.score if run.active else 0, run.mult, session_best)
        ov["root"].update()
    except Exception:
        pass

def run_probe():
    m, name = open_shm()
    if not m:
        print("No Evo shared memory found. Tried:", ", ".join(SHM_NAMES))
        print("If the game is running and this still fails, Evo uses a different map name -")
        print("tell me and we'll find it.")
        return
    print(f"connected to '{name}'. Live telemetry (Ctrl-C to stop):")
    inv = False
    while True:
        speed, vel, heading, tyres_out = read_telemetry(m)
        angle = drift_angle(vel, heading, inv)
        pid = struct.unpack_from("<i", m.read(4), 0)[0]
        print(f"\r packet {pid}  speed {speed:6.1f}km/h  heading {math.degrees(heading):7.1f}deg  "
              f"vel({vel[0]:6.1f},{vel[2]:6.1f})  drift {angle:5.1f}deg  tyresOut {tyres_out}   ", end="")
        time.sleep(0.05)

def run_simulate(c):
    """Fake a drift: ramp angle up, hold a long slide, then straighten -> banks a run."""
    print("simulating a drift run...")
    state = load_json(STATE, {})
    run = DriftRun(); now = 0.0; dt = 0.02
    # profile: (seconds, angle, speed)
    profile = ([(0.5, 5, 60)]            # entry, not yet drifting
               + [(3.0, 45, 75)]         # big sustained slide
               + [(2.0, 55, 70)]         # deeper
               + [(1.5, 8, 65)])         # straighten out -> ends run
    for dur, ang, spd in profile:
        steps = int(dur/dt)
        for _ in range(steps):
            now += dt
            snap = score_step(run, float(ang), float(spd), False, dt, now)
            if snap: finish(snap, c)
    # flush a still-active run
    snap = run.snapshot(now)
    if run.active: finish(snap, c)
    print("simulation done.")

def run_calib():
    """Dump velocity-range floats so we can find the local sideways-velocity (true slip) field.
    Paste ONE line while driving DEAD STRAIGHT, and ONE while HOLDING A DRIFT."""
    m, name = open_shm()
    if not m:
        print("No Evo shared memory. Start the game, get on track."); return
    print(f"connected '{name}'.  CALIB — paste a line STRAIGHT and a line MID-DRIFT.  Ctrl-C.\n")
    while True:
        b = m.read(400)
        speed = struct.unpack_from("<f", b, 28)[0]
        parts = []
        for off in range(28, 320, 4):
            v = struct.unpack_from("<f", b, off)[0]
            if v == v and 0.3 < abs(v) < 350:      # velocity-ish floats only
                parts.append(f"{off}:{v:.1f}")
        print(f"spd={speed:.0f} | " + " ".join(parts))
        time.sleep(0.7)

def run_overlay_test(c):
    """Show the HUD with a demo counter for ~20s — verifies the overlay appears (no game needed)."""
    print("overlay test: the HUD bar should appear top centre for ~20s. Ctrl-C to stop early.")
    ov = make_overlay(c)
    if not ov:
        print("overlay FAILED to create."); return
    run = DriftRun(); run.active = True
    t0 = time.time()
    while time.time() - t0 < 20:
        run.score += 600; run.mult = min(MULT_CAP, 1 + run.score / 18000.0)
        update_overlay(ov, run, 45, max(0, int(run.score) - 2000))
        time.sleep(0.04)
    ov["root"].destroy(); print("overlay test done.")

class _DemoNet:
    """Stands in for DragNet in --drag-demo: no network, the demo script sets the state."""
    def __init__(self):
        self.lock = threading.Lock()
        self.state, self.error, self.error_at = {}, "", 0.0
        self.staged = self.fast = False
        self.auth, self.refused = None, ""     # like a relay that does not check drag tokens
    def send(self, action, **fields):
        print(f"  (demo) would send {action} {fields}")
    def snapshot(self):
        with self.lock:
            return self.state
    def server_to_local(self, server_ms):
        return server_ms / 1000.0


def run_drag_demo(c):
    """Shows the drag windows for ~30 s with made-up data (no game, no network): a
    challenge, staging, the lights, a duel, then a solo standing start."""
    import tkinter as tk
    c = dict(c, drag_overlay=True, drag_window=True)
    root = tk.Tk(); root.withdraw()
    net = _DemoNet()
    mode = DragMode(c, root, net=net)
    me = {"name": c["driver_name"], "server": "nords", "label": "Nordschleife"}
    online = [{"name": "Rival Racer", "server": "nords", "label": "Nordschleife"}]
    t0 = time.time()
    go = t0 + 13.0
    def phase(t):
        if t < 4:
            return {"me": me, "online": online, "invite": {"id": "demo", "from": "Rival Racer", "distance": 402,
                                                           "expires_in": 30 - t}, "match": None}
        if t < 8:
            return {"me": me, "online": online, "invite": None,
                    "match": {"id": "demo", "state": "staging", "distance": 402, "opponent": "Rival Racer",
                              "me_staged": t > 5, "them_staged": t > 6.5, "stage_left": 60 - t}}
        if t < 24:
            return {"me": me, "online": online, "invite": None,
                    "match": {"id": "demo", "state": "racing", "distance": 402, "opponent": "Rival Racer",
                              "go": int(go * 1000), "reported": False}}
        return {"me": me, "online": online, "invite": None,
                "match": {"id": "demo", "state": "done", "distance": 402, "opponent": "Rival Racer",
                          "you_won": True, "winner": c["driver_name"], "margin": 187}}
    kmh, last = 0.0, time.time()
    while time.time() - t0 < 42:
        now = time.time(); t = now - t0; dt = now - last; last = now
        with net.lock:
            net.state = phase(t)
        if go + 0.21 < now and t < 25:            # duel: launch 0.21 s after green, pull ~0.75 g
            kmh = min(260.0, kmh + 26.0 * dt)
        elif 25 <= t < 28.5:                      # brake and stand still: arms a solo run
            kmh = max(0.0, kmh - 120.0 * dt)
        elif t >= 28.5:                           # solo standing start
            kmh = min(280.0, kmh + 38.0 * dt)
        rpm = 6500 if t >= 28.5 else 5200 if t >= 27.0 else 900   # 6.1: the solo timer arms on held revs, then the launch
        brake = 0.7 if 25 <= t < 28.5 else 0.0                    # ... with the brake held (6.1 round 2)
        mode.tick(kmh, now, rpm, brake=brake, gear=2 if t >= 28.5 else 1)
        root.update()
        time.sleep(0.02)
    root.destroy()
    print("drag demo done.")


class _DemoCareerNet:
    """Stands in for CareerNet in --career-demo: no network, the demo script sets the card and the status."""
    def __init__(self):
        self.lock = threading.Lock()
        self.version, self.card, self.card_at, self.status, self.error = 0, None, 0.0, "starting", ""
    def set_connected(self, on):
        pass
    def snapshot(self):
        with self.lock:
            return self.version, self.card, self.card_at, self.status, self.error
    def put(self, card, status, error, at):
        with self.lock:
            if card is not None:
                self.card, self.card_at = card, at
            self.status, self.error = status, error
            self.version += 1


def _demo_card(name, money, xp, rank, pay, done=(), ends_in_s=24840):
    """A made-up career card in the website's format (for --career-demo and the tests)."""
    ranks = {"Weekend Driver": (100, "Local", 300), "Local": (300, "Ring Regular", 700)}
    rank_xp, next_rank, next_xp = ranks[rank]
    items = [(1, "finish_route", "Finish Adenau Bergab", 250, 10, 1),
             (2, "beat_time", "Beat 2:31.400 on Quiddelbach Sprint", 400, 15, 1),
             (3, "routes_count", "Finish 3 different routes", 500, 20, 3)]
    return {"ok": True, "v": 1, "server": "nords", "name": name, "data_age_s": 42, "found": True, "match": "exact",
            "driver": name, "pos": 2, "of": 9, "rank": rank, "rank_xp": rank_xp, "xp": xp, "next_rank": next_rank,
            "next_xp": next_xp, "money": money, "currency": "EUR", "title": "Ring Rookie", "routes": 4,
            "routes_total": 17, "races": 0, "wins": 0, "drag_wins": 1, "last": pay[0]["at"] if pay else "",
            "last_pay": pay,
            "contracts": {"date": "2026-12-16", "ends_in_s": ends_in_s, "done": len(done), "total": 3,
                          "items": [{"slot": s, "type": t, "title": ti, "money": mo, "xp": x, "done": s in done,
                                     "progress": goal if s in done else (2 if goal > 1 else 0), "goal": goal}
                                    for s, t, ti, mo, x, goal in items]},
            "badges": [], "updated": "2026-12-16T17:00:00", "next_poll_s": 60}


def _career_demo_steps(name):
    """(t, card | None, status, error): baseline -> payout -> rank up -> contract -> spend -> offline -> recover."""
    p1 = {"at": "2026-12-16 16:40:00", "what": "finish", "route": "Quiddelbach Sprint", "money": 400, "xp": 10}
    p2 = {"at": "2026-12-16 16:58:01", "what": "finish + personal best", "route": "Adenau Bergab", "money": 550, "xp": 15}
    p3 = {"at": "2026-12-16 16:59:30", "what": "finish + new route", "route": "Hocheichen Climb", "money": 650, "xp": 20}
    p4 = {"at": "2026-12-16 17:01:10", "what": "finish", "route": "Adenau Bergab", "money": 400, "xp": 10}
    p5 = {"at": "2026-12-16 17:03:00", "what": "bought a BMW M2 Coupe", "route": "Garage", "money": -5000, "xp": 0}
    base = _demo_card(name, 5150, 280, "Weekend Driver", [p1])
    paid = _demo_card(name, 5700, 295, "Weekend Driver", [p2, p1])
    rank = _demo_card(name, 6350, 315, "Local", [p3, p2, p1])
    contract = _demo_card(name, 7000, 335, "Local", [p4, p3, p2], done=(1,))
    spend = _demo_card(name, 2000, 335, "Local", [p5, p4, p3], done=(1,))
    return [(0.0, None, "starting", ""), (2.0, base, "ok", ""), (6.0, paid, "ok", ""), (12.0, rank, "ok", ""),
            (19.0, contract, "ok", ""), (26.0, spend, "ok", ""), (31.0, None, "offline", "website unreachable"),
            (37.0, spend, "ok", "")]


def run_career_demo(c, speed=1.0, seconds=42.0):
    """Shows the career strip for ~40 s with made-up data (no game, no network): wallet, a payout, a rank-up, a
    finished contract, a purchase on the website, the website going offline and coming back."""
    import tkinter as tk
    c = dict(c, career=True, career_overlay=True)
    root = tk.Tk(); root.withdraw()
    net = _DemoCareerNet()
    mode = CareerMode(c, root, net=net)
    steps = _career_demo_steps(c["driver_name"])
    print(f"career demo: the career part of the HUD bar ({'bottom' if c.get('hud_pos') == 'bottom' else 'top'} centre) "
          f"for ~{seconds / speed:.0f} s.")
    t0, i = time.time(), 0
    while True:
        now = time.time(); t = (now - t0) * speed
        if t >= seconds:
            break
        while i < len(steps) and t >= steps[i][0]:
            net.put(steps[i][1], steps[i][2], steps[i][3], now)
            i += 1
        mode.tick(now, True)
        root.update()
        time.sleep(0.05)
    root.destroy()
    print("career demo done.")


class _DemoMenuNet:
    """Stands in for MenuNet in --menu-demo: no network. An action shows "waiting" and is "done" 1.5 s later; nothing
    is sent and the made-up career does not change."""

    def __init__(self, signed=True, clock=time.time, me=None):
        self.signed, self.clock = signed, clock
        self.lock = threading.Lock()
        self.version = 1
        self.me = (me or _demo_private()) if signed else None
        self.status = "ok" if signed else "signed_out"
        self.actions = "on" if signed else "unknown"
        self.sent = collections.OrderedDict()
        self.events = collections.deque()
        self.open = False

    def want(self, on):
        self.open = bool(on)

    def act(self, action, params, label=""):
        cid = os.urandom(8).hex()
        with self.lock:
            self.sent[cid] = {"label": _txt(label or ACTION_LABELS.get(action, action), 60), "action": action, "at": self.clock(),
                              "state": "queued", "result": "waiting for the career server", "id": len(self.sent) + 1}
            self.version += 1
        print(f"  (demo) would send {action} {params}")
        return cid

    def snapshot(self):
        with self.lock:
            return {"version": self.version, "status": self.status, "error": "", "me": self.me, "me_at": self.clock(),
                    "actions": self.actions, "signed": self.signed, "sent": [dict(v, cid=k) for k, v in reversed(self.sent.items())]}

    def pop_events(self):
        out = []
        with self.lock:
            for s in self.sent.values():
                if s["state"] == "queued" and self.clock() - s["at"] >= 1.5:
                    s["state"], s["result"] = "done", "(demo) nothing was sent"
                    out.append(("ok", f"{s['label']}: {s['result']}"))
                    self.version += 1
        return out


def _demo_crew(today, now, in_crew=True):
    """The made-up crews block (features.crews / private.crew as the website sends it). in_crew: Max is a member of
    Green Hell Crew (the finder and the invite then say "leave your crew first"); False: no crew, so Join / Apply show.
    The pending application is there in both, so the demo shows every part (the engine closes the applications of a
    driver who is in a crew)."""
    at = lambda s: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now + s))          # noqa: E731
    adenau = {"code": "time:TIMEATTACK:8105", "type": "time", "text": "beat the slowest member on Adenau Climb",
              "route": "Adenau Climb", "bench_ms": 156100, "bench": "2:36.100"}
    rank = {"code": "stat:rank:3000", "type": "stat", "text": "reach Eifel Hero (3,000 XP)"}
    drags = {"code": "stat:drag_wins:5", "type": "stat", "text": "5 drag wins"}
    nsr_reqs = [dict(adenau, ok=True, have_ms=154612, have="2:34.612"), dict(rank, ok=False, have=1720, need=3000)]
    mine = {"id": "6c1e0f9a42", "name": "Green Hell Crew", "tag": "GHC", "lead": False, "leader": "Kai.R",
            "founded": "2026-12-16 19:02:00", "mode": "test", "gate": "all", "max": 8, "size": 4,
            "reqs": [{"code": "time:TIMEATTACK:8122", "type": "time", "text": "beat the slowest member on Adenau Bergab",
                      "route": "Adenau Bergab", "bench_ms": 191250, "bench": "3:11.250"},
                     {"code": "stat:routes:5", "type": "stat", "text": "5 routes"}],
            "members": [{"driver": "Kai.R", "since": "2026-12-16 19:02:00", "leader": True, "xp": 2310},     # join order
                        {"driver": "Max Eifel", "since": "2026-12-16 19:40:00", "leader": False, "xp": 1720},
                        {"driver": "Lotte_88", "since": "2026-12-16 20:15:00", "leader": False, "xp": 1180},
                        {"driver": "Nora V.", "since": "2026-12-17 09:05:00", "leader": False, "xp": 640}]}
    finder = [
        {"id": "9e4d2b7c10", "name": "Night Shift Racing", "tag": "NSR", "leader": "TurboTim", "size": 6, "max": 8, "mode": "test",
         "gate": "all", "invited": False, "can": "apply", "reqs": nsr_reqs},
        {"id": "4f8a1c2e9b", "name": "Hatzenbach Heroes", "tag": "HZB", "leader": "Ronny GT", "size": 3, "max": 8, "mode": "invite",
         "gate": "all", "invited": True, "can": "join", "reqs": []},
        {"id": "b7d03e5a61", "name": "Kurve & Kaffee", "tag": "KUK", "leader": "Lena W.", "size": 2, "max": 8, "mode": "test",
         "gate": "any", "invited": False, "can": "join",
         "reqs": [dict(drags, ok=True, have=7, need=5), {"code": "time:TIMEATTACK:8133", "type": "time",
                  "text": "beat the slowest member on Breidscheid Run", "route": "Breidscheid Run", "bench_ms": 131400,
                  "bench": "2:11.400", "ok": False, "have_ms": None, "have": ""}]},
        {"id": "2a9c7f0e3d", "name": "Sunday Drivers", "tag": "SUN", "leader": "Sven <3 Eifel", "size": 2, "max": 8, "mode": "open",
         "gate": "all", "invited": False, "can": "join", "reqs": []},
        {"id": "e1f2a3b4c5", "name": "Ring Wolves", "tag": "WOLF", "leader": "Mia K.", "size": 5, "max": 8, "mode": "invite",
         "gate": "all", "invited": False, "can": "invite_only", "reqs": []},
        {"id": "5d6e7f8091", "name": "Apex Hunters", "tag": "APX", "leader": "Jonas_T", "size": 8, "max": 8, "mode": "open",
         "gate": "all", "invited": False, "can": "full", "reqs": []},
        {"id": "0c1d2e3f4a", "name": "Late Brakers", "tag": "", "leader": "Pit Stop Pete", "size": 1, "max": 8, "mode": "open",
         "gate": "all", "invited": False, "can": "join", "reqs": []}]
    if in_crew == "lead":                  # 5.2: Max founded it and leads it (the leader's tools, Remove on My crew)
        mine = dict(mine, lead=True, leader="Max Eifel", founded="2026-12-16 19:02:00",
                    members=[{"driver": "Max Eifel", "since": "2026-12-16 19:02:00", "leader": True, "xp": 1720},
                             {"driver": "Kai.R", "since": "2026-12-16 19:40:00", "leader": False, "xp": 2310},
                             {"driver": "Lotte_88", "since": "2026-12-16 20:15:00", "leader": False, "xp": 1180},
                             {"driver": "Nora V.", "since": "2026-12-17 09:05:00", "leader": False, "xp": 640}],
                    invited=[{"driver": "Ronny GT", "until": at(36 * 3600)}],
                    applying=[{"driver": "TurboTim", "since": at(-5400), "until": at(7 * 86400 - 5400)}])
        return {"mine": mine, "application": None, "invites": [], "finder": finder}
    return {"mine": mine if in_crew else None,
            "application": {"crew": "9e4d2b7c10", "name": "Night Shift Racing", "state": "pending", "since": at(-5400),
                            "until": at(7 * 86400 - 5400), "ended": None, "gate": "all", "full": False, "reqs": nsr_reqs},
            "invites": [{"crew": "4f8a1c2e9b", "name": "Hatzenbach Heroes", "tag": "HZB", "from": "Ronny GT", "until": at(36 * 3600)}],
            "finder": finder}


def _demo_backs(today, now):
    """5.2: the made-up backs: (private.backs, private.shop.backs) as the website sends them. Two open (one with a race
    that started before the back), one won, one lost, two stakes back; money on three drivers; three decided pools."""
    at = lambda s: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now + s))          # noqa: E731
    mine = [{"id": "a1b2c3d4e5", "on": "Kai.R", "stake": 1500, "state": "open", "result": "", "why": "", "placed": at(-1200),
             "ended": "", "race": "", "payout": 0, "pool": 0, "winner": "", "expires": at(2400)},
            {"id": "b2c3d4e5f6", "on": "TurboTim", "stake": 1000, "state": "open", "result": "", "why": "", "placed": at(-2100),
             "ended": "", "race": "", "payout": 0, "pool": 0, "winner": "", "expires": at(1500),
             "missed": {"at": at(-600), "start": at(-2280), "route": "Nürburg Rennen"}},
            {"id": "c3d4e5f6a7", "on": "Lotte_88", "stake": 2000, "state": "done", "result": "won", "why": "", "placed": f"{today} 14:02:00",
             "ended": f"{today} 14:41:00", "race": "Nürburg Castle Loop", "payout": 4333, "pool": 6500, "winner": "Lotte_88"},
            {"id": "d4e5f6a7b8", "on": "Ronny GT", "stake": 1000, "state": "done", "result": "lost", "why": "", "placed": "2026-12-15 21:30:00",
             "ended": "2026-12-15 21:58:00", "race": "Müllenbach Race", "payout": 0, "pool": 4000, "winner": "Kai.R"},
            {"id": "e5f6a7b8c9", "on": "Nora V.", "stake": 500, "state": "done", "result": "refunded", "why": "nobody backed the winner",
             "placed": "2026-12-15 21:05:00", "ended": "2026-12-15 21:20:00", "race": "Aremberg Race", "payout": 0, "pool": 2500,
             "winner": "Mia K."},
            {"id": "f6a7b8c9d0", "on": "Sven <3 Eifel", "stake": 1000, "state": "done", "result": "refunded", "why": "no race in time",
             "placed": "2026-12-15 19:00:00", "ended": "2026-12-15 20:00:00", "race": "", "payout": 0, "pool": 0, "winner": ""}]
    shop = {"rules": {"enabled": True, "min": 500, "max": 10000, "window_minutes": 60, "per_day": 10, "open_max": 3},
            "open": [{"driver": "Kai.R", "total": 4500, "backers": 3, "until": at(2400)},
                     {"driver": "Lotte_88", "total": 1500, "backers": 1, "until": at(3000)},
                     {"driver": "TurboTim", "total": 1000, "backers": 1, "until": at(1500)}],
            "results": [{"at": f"{today} 14:41:00", "route": "Nürburg Castle Loop", "winner": "Lotte_88", "pool": 6500, "backers": 4,
                         "winners": 2, "paid": True, "why": ""},
                        {"at": "2026-12-15 21:58:00", "route": "Müllenbach Race", "winner": "Kai.R", "pool": 4000, "backers": 3,
                         "winners": 1, "paid": True, "why": ""},
                        {"at": "2026-12-15 21:20:00", "route": "Aremberg Race", "winner": "Mia K.", "pool": 2500, "backers": 2,
                         "winners": 0, "paid": False, "why": "nobody backed the winner"}]}
    return {"mine": mine, "open": 2, "today": 3}, shop


def _demo_private(crew=True):
    """A made-up /api/evo-app/me answer (every name is invented) for --menu-demo, the screenshots and the tests.
    crew: the demo driver is in a crew somebody else leads (False: not in one; the crew finder then shows its Join /
    Apply buttons and My crew its Found a crew button; "lead": 5.2, he leads his own crew and has the leader's tools).
    5.2: backs (two open, four decided, money on three drivers, the last pools) are always in."""
    today = time.strftime("%Y-%m-%d")
    now = int(time.time())
    classes = [("street", "Street", 5000), ("sports", "Sports", 15000), ("super", "Super", 40000), ("race", "Race", 60000),
               ("formula", "Formula", 100000)]
    cars = [("ks_toyota_ae86_sprinter_trueno", "Toyota Sprinter Trueno AE86", "street"), ("ks_volkswagen_golf_r_mk8", "Volkswagen Golf R (Mk8)", "street"),
            ("ks_alpine_a290_b", "Alpine A290", "street"), ("ks_honda_s2000_ap1", "Honda S2000 (AP1)", "street"),
            ("ks_mazda_rx7_fd", "Mazda RX-7 (FD)", "street"), ("ks_toyota_supra_mkiv", "Toyota Supra (Mk IV)", "sports"),
            ("ks_bmw_m2_coupe", "BMW M2 Coupe", "sports"), ("ks_bmw_m3_e46_csl", "BMW M3 CSL (E46)", "sports"),
            ("ks_bmw_m4_csl", "BMW M4 CSL", "sports"), ("ks_honda_nsx_r", "Honda NSX-R", "sports"), ("ks_audi_rs_6_avant", "Audi RS 6 Avant", "sports"),
            ("ks_chevrolet_camaro_zl1", "Chevrolet Camaro ZL1", "sports"), ("ks_porsche_964_turbo_3_6", "Porsche 911 Turbo 3.6 (964)", "sports"),
            ("ks_porsche_992_gt3_rs", "Porsche 911 GT3 RS (992)", "super"), ("ks_ferrari_daytona_sp3", "Ferrari Daytona SP3", "super"),
            ("ks_bmw_m4_gt3", "BMW M4 GT3", "race"), ("ks_ferrari_296_gt3", "Ferrari 296 GT3", "race"), ("ks_dallara_exp", "Dallara EXP", "formula")]
    price = {c[0]: c[2] for c in classes}
    routes = [("Hatzenbach Sprint", "Time Attack", 72481, (80000, 74000, 70500)), ("Adenau Climb", "Time Attack", 154612, (165000, 154500, 148000)),
              ("Adenau Bergab", "Time Attack", 185880, (195000, 182000, 176000)), ("Brünnchen Run", "Time Attack", 58204, (65000, 60000, 57500)),
              ("Nürburg Castle Loop", "Race", 401300, (430000, 410000, 395000)), ("Döttinger Höhe Dash", "Time Attack", 44010, (50000, 46000, 44500)),
              ("Breidscheid Run", "Time Attack", 0, (140000, 131000, 126000)), ("Wehrseifen Drop", "Time Attack", 0, (98000, 92000, 88500)),
              ("Nürburg Rennen", "Race", 0, (520000, 500000, 486000)), ("Kesselchen Climb", "Time Attack", 0, (110000, 103000, 99000)),
              ("Flugplatz Dash", "Time Attack", 0, (76000, 71000, 68000)), ("Müllenbach Race", "Race", 0, (610000, 590000, 572000)),
              ("Hohe Acht Hillclimb", "Time Attack", 0, (134000, 126000, 121000)), ("Aremberg Race", "Race", 0, (450000, 433000, 421000))]
    mroutes = []
    for name, kind, best, (b, s, g) in routes:
        tier = "gold" if best and best <= g else "silver" if best and best <= s else "bronze" if best and best <= b else ""
        nxt = {"": "bronze", "bronze": "silver", "silver": "gold", "gold": ""}[tier]
        mroutes.append({"route": name, "kind": kind, "bronze_ms": b, "silver_ms": s, "gold_ms": g, "my_best_ms": best or None, "tier": tier,
                        "next": nxt, "next_ms": {"bronze": b, "silver": s, "gold": g}.get(nxt), "gap_ms": (best - {"bronze": b, "silver": s, "gold": g}[nxt]) if best and nxt else None})
    counts = {t: sum(1 for r in mroutes if r["tier"] == t) for t in ("bronze", "silver", "gold")}
    chapters = [
        (1, "First Gear", "done", "New in the Eifel. Drive one of the timed routes, pick up your first set of keys and get a plate with your name on it.",
         [("Finish any route", 1, 1), ("Claim your free starter car", 1, 1), ("Set your own number plate", 1, 1)], 1000, 20, ""),
        (2, "Local Knowledge", "done", "The regulars drive more than one road. Learn a few more routes and take on the daily contracts.",
         [("Finish 3 different routes", 3, 3), ("Complete 3 daily contracts", 3, 3), ("Earn a bronze medal", 1, 1)], 2000, 30, ""),
        (3, "Against the Clock", "current", "Knowing the roads is not the same as being fast on them. Chase the medal times until the timing screens remember your name.",
         [("Set 5 personal bests", 5, 5), ("Earn a gold medal", 1, 1), ("Silver or better on 5 routes", 4, 5), ("Finish Adenau Climb in 2:34.500 or faster", 0, 1)], 3000, 50, "Clock Watcher"),
        (4, "Club Night", "locked", "Fast alone is one thing. Now line up against other drivers: club races, bets and a drag duel or two.",
         [("Enter a club race", 0, 1), ("Finish a race against 2 or more drivers", 0, 1), ("Win a drag duel", 0, 1), ("Win a race bet", 0, 1)], 4000, 60, ""),
        (5, "Legend of the Eifel", "locked", "The last chapter. Gold everywhere you can, a record of your own and a rank everybody knows.",
         [("Gold on 5 routes", 0, 5), ("Take a route record", 0, 1), ("Reach the rank Eifel Hero", 0, 1)], 10000, 100, "Eifel Legend")]
    badges = [("first_route", "Routes", "First Finish", "Finish any free-roam route", 1, 1, "2026-12-15"), ("routes_5", "Routes", "Explorer", "Finish 5 different routes", 6, 5, "2026-12-15"),
              ("routes_10", "Routes", "Route Collector", "Finish 10 different routes", 6, 10, ""), ("routes_all", "Routes", "Every Corner", "Finish every free-roam route on the map", 6, 17, ""),
              ("pbs_10", "Speed", "Chasing Tenths", "Beat your own best time 10 times", 8, 10, ""), ("record_1", "Speed", "Record Breaker", "Take a route record from another driver", 1, 1, "2026-12-15"),
              ("records_3", "Speed", "King of the Eifel", "Hold the record on 3 routes at the same time", 1, 3, ""), ("race_1", "Racing", "Lights Out", "Finish a race against another player", 1, 1, "2026-12-15"),
              ("win_1", "Racing", "First Win", "Win a race against other players", 1, 1, "2026-12-15"), ("wins_10", "Racing", "Ten Wins", "Win 10 races against other players", 4, 10, ""),
              ("secret_1", "Racing", "Photo Finish", "Win a race by less than 0.1 s", 0, 1, "", True), ("drag_1", "Drag", "Off the Line", "Win a drag duel in the drift & drag app", 1, 1, "2026-12-14"),
              ("drag_25", "Drag", "Strip Regular", "Win 25 drag duels", 7, 25, ""), ("bet_1", "Bets", "Called It", "Win a race bet", 1, 1, "2026-12-15"),
              ("secret_2", "Bets", "High Roller", "Win a 10,000 bet", 0, 1, "", True), ("car_1", "Garage", "Keys in Hand", "Get your first car", 1, 1, "2026-12-15"),
              ("cars_5", "Garage", "Collector", "Have 5 cars in your garage at the same time", 3, 5, ""), ("secret_3", "Garage", "Car Flipper", "Sell 3 cars", 0, 3, "", True),
              ("rank_2", "Ranks", "Rank: Local", "Reach the rank Local", 1, 1, "2026-12-15"), ("rank_3", "Ranks", "Rank: Club Racer", "Reach the rank Club Racer", 1, 1, "2026-12-16"),
              ("rank_top", "Ranks", "Rank: Ring Legend", "Reach the rank Ring Legend", 1720, 6000, ""), ("days_3", "Loyalty", "Coming Back", "Drive on the Eifel server on 3 different days", 3, 3, "2026-12-16"),
              ("days_7", "Loyalty", "Regular", "Drive on the Eifel server on 7 different days", 3, 7, ""), ("days_30", "Loyalty", "Eifel Resident", "Drive on the Eifel server on 30 different days", 3, 30, ""),
              ("secret_4", "Loyalty", "Night Shift", "Finish a route between 2 and 5 at night", 0, 1, "", True)]
    shop = {"currency": "EUR", "routes_total": 17, "starter_class": "street", "sell_back": 0.6, "plate_price": 2000,
            "classes": [{"id": i, "name": n, "price": p} for i, n, p in classes],
            "cars": [{"id": i, "name": n, "class": c, "price": price[c]} for i, n, c in cars],
            "titles": [{"id": "rookie", "name": "Ring Rookie", "price": 1000}, {"id": "climber", "name": "Hill Climber", "price": 3000},
                       {"id": "nightowl", "name": "Night Owl", "price": 4000}, {"id": "launch", "name": "Launch Control", "price": 6000},
                       {"id": "greenhell", "name": "Green Hell Regular", "price": 10000}, {"id": "spender", "name": "Big Spender", "price": 25000}],
            "story_titles": [{"id": "story_clock", "name": "Clock Watcher", "chapter": 3}, {"id": "story_legend", "name": "Eifel Legend", "chapter": 5}],
            "bet": {"min": 500, "max": 10000, "offer_minutes": 30, "race_window_minutes": 120, "offers_per_day": 10},
            "sponsors": [{"id": "ridgeline", "name": "Ridgeline Tyres", "tagline": "Tyres for drivers who know every apex of the valley.",
                          "terms": ["finish 10 Time Attack routes a week"], "per": ["+€50 on every Time Attack finish"], "weekly_money": 2500, "weekly_xp": 30},
                         {"id": "nightshift", "name": "Nightshift Energy", "tagline": "For the ones who race after dark.",
                          "terms": ["win 3 races a week"], "per": ["+€100 on every race finish against players"], "weekly_money": 3000, "weekly_xp": 40},
                         {"id": "torque", "name": "Torque & Co. Oil", "tagline": "Medal hunters run on our oil.",
                          "terms": ["earn 3 new medals a week"], "per": ["+€300 on every new medal"], "weekly_money": 2000, "weekly_xp": 25},
                         {"id": "kurvenkind", "name": "Kurvenkind Coffee", "tagline": "A roastery that likes drivers who see a lot of road.",
                          "terms": ["finish 3 different routes a week"], "per": ["+€50 per paid route finish"], "weekly_money": 1500, "weekly_xp": 20},
                         {"id": "graufalke", "name": "Graufalke Insurance", "tagline": "Pays for steady drivers who bring the car home.",
                          "terms": ["drive on 3 different days a week", "no race DNF"], "per": [], "weekly_money": 2500, "weekly_xp": 30},
                         {"id": "eifelblick", "name": "Eifelblick Hotel", "tagline": "Rooms with a view of the Hohe Acht.",
                          "terms": ["finish a route on 5 different days a week"], "per": [], "weekly_money": 3500, "weekly_xp": 40}],
            "club": {"enabled": True, "window_minutes": 120, "levels": [
                {"id": "club", "name": "Club", "fee": 500, "entered": [{"driver": "Kai.R"}, {"driver": "Lotte_88"}]},
                {"id": "pro", "name": "Pro", "fee": 2000, "entered": [{"driver": "Max Eifel"}]},
                {"id": "elite", "name": "Elite", "fee": 5000, "entered": []}]},
            "achievements": [{"id": b[0], "group": b[1], "name": b[2], "desc": b[3], "target": b[5], "hidden": len(b) > 7} for b in badges],
            "crews": {"max_members": 8, "create_fee": 0, "max_requirements": 3, "apply_days": 7, "invite_hours": 48,
                      "stats": [{"id": "routes", "unit": "routes"}, {"id": "drag_wins", "unit": "drag wins"}, {"id": "rank", "unit": "XP"}],
                      "routes": [{"key": "TIMEATTACK:8105", "name": "Adenau Climb", "kind": "TIMEATTACK"},
                                 {"key": "TIMEATTACK:8122", "name": "Adenau Bergab", "kind": "TIMEATTACK"}]}}
    crews = _demo_crew(today, now, crew)
    backs, shop["backs"] = _demo_backs(today, now)
    private = {"driver": "Max Eifel", "rank": "Club Racer", "rank_xp": 1500, "xp": 1720, "next_rank": "Eifel Hero", "next_xp": 3000,
               "money": 12450, "pos": 3, "routes": 6, "races": 9, "wins": 4, "drag_wins": 7, "title": "Hill Climber", "title_id": "climber",
               "plate": "MAX 77", "starter_claimed": True, "titles": ["rookie", "climber"],
               "garage": [{"id": "ks_toyota_ae86_sprinter_trueno", "name": "Toyota Sprinter Trueno AE86", "class": "street", "paid": 0, "starter": True},
                          {"id": "ks_volkswagen_golf_r_mk8", "name": "Volkswagen Golf R (Mk8)", "class": "street", "paid": 5000},
                          {"id": "ks_bmw_m2_coupe", "name": "BMW M2 Coupe", "class": "sports", "paid": 15000}],
               "bets": [{"id": "b1a2c3d4e5", "role": "to", "other": "Kai.R", "stake": 1000, "state": "offered", "expires": f"{today} 23:40:00"},
                        {"id": "c2b3d4e5f6", "role": "from", "other": "Lotte_88", "stake": 500, "state": "active", "expires": f"{today} 17:05:00"},
                        {"id": "d3c4e5f6a7", "role": "from", "other": "TurboTim", "stake": 2000, "state": "offered", "expires": f"{today} 23:12:00"}],
               "history": [{"at": f"{today} 15:03:00", "what": "Contract: Finish Adenau Climb in 2:40.000", "route": "Adenau Climb", "money": 400, "xp": 15},
                           {"at": f"{today} 15:03:00", "what": "Personal best", "route": "Adenau Climb", "money": 150, "xp": 5},
                           {"at": f"{today} 15:03:00", "what": "Route finish", "route": "Adenau Climb", "money": 400, "xp": 10},
                           {"at": f"{today} 14:22:00", "what": "Contract: Finish Hatzenbach Sprint", "route": "Hatzenbach Sprint", "money": 250, "xp": 10},
                           {"at": f"{today} 14:22:00", "what": "Route finish", "route": "Hatzenbach Sprint", "money": 400, "xp": 10},
                           {"at": f"{today} 13:40:00", "what": "Drag duel win vs Kai.R", "route": "Drag", "money": 150, "xp": 5},
                           {"at": f"{today} 13:10:00", "what": "Bought BMW M2 Coupe", "route": "Garage", "money": -15000, "xp": 0},
                           {"at": "2026-12-15 22:41:00", "what": "Race win (2 drivers beaten)", "route": "Nürburg Castle Loop", "money": 700, "xp": 30},
                           {"at": "2026-12-15 22:05:00", "what": "Route record taken", "route": "Döttinger Höhe Dash", "money": 500, "xp": 15},
                           {"at": "2026-12-15 21:52:00", "what": "Badge: Explorer", "route": "Badges", "money": 2000, "xp": 25}],
               "contracts": {"date": today, "ends_epoch": now + 6 * 3600 + 54 * 60, "earned_today": 650, "items": [
                   {"slot": 1, "type": "finish_route", "tag": "Route", "title": "Finish Hatzenbach Sprint", "money": 250, "xp": 10, "done": True,
                    "at": f"{today} 14:22:00", "done_by": 21, "goal": 1, "progress": 1},
                   {"slot": 2, "type": "beat_time", "tag": "Time", "title": "Finish Adenau Climb in 2:40.000 or faster", "money": 400, "xp": 15,
                    "done": True, "at": f"{today} 15:03:00", "done_by": 9, "goal": 1, "progress": 1},
                   {"slot": 3, "type": "routes_count", "tag": "Tour", "title": "Finish 3 different routes", "money": 500, "xp": 20, "done": False,
                    "at": "", "done_by": 6, "goal": 3, "progress": 2}]},
               "achievements": [{"id": b[0], "earned": b[6], "progress": b[4]} for b in badges if b[6] or b[4]],
               "crew": crews, "shop": shop, "backs": backs}
    features = {"weekly": {"enabled": True, "label": "2026-W51", "ends_epoch": now + 3 * 86400 + 5 * 3600, "items": [
                    {"title": "Finish 15 routes", "progress": 9, "goal": 15, "money": 1500, "xp": 30, "done": False},
                    {"title": "Earn 2 silver medals", "progress": 1, "goal": 2, "money": 1200, "xp": 25, "done": False},
                    {"title": "Win 3 races or drag duels", "progress": 0, "goal": 3, "money": 2000, "xp": 40, "done": False}]},
                "sponsors": {"enabled": True, "open": True, "signs_left": 1,
                             "deal": {"id": "ridgeline", "name": "Ridgeline Tyres", "weeks_paid": 2, "next_bonus": 2500,
                                      "terms": [{"text": "finish 10 Time Attack routes a week", "have": 6, "need": 10, "ok": False}]},
                             "offers": [{"id": "ridgeline", "ok": False, "why": "your sponsor"},
                                        # 6.1: the reasons the server gives, shown over a grey Sign button
                                        {"id": "nightshift", "ok": False, "why": "Opens Monday 21 Dec"},
                                        {"id": "torque", "ok": False, "why": "From rank Local: 230/300 XP"},
                                        {"id": "graufalke", "ok": False, "why": "end your deal with Ridgeline Tyres first"}]},
                "medals": {"enabled": True, "counts": counts, "routes": mroutes,
                           "pay": {"bronze": {"money": 300, "xp": 5}, "silver": {"money": 600, "xp": 10}, "gold": {"money": 1200, "xp": 20}}},
                "chapters": {"enabled": True, "total": 5, "done": 2, "current": 3, "items": [
                    {"n": n, "name": nm, "state": st, "text": tx, "money": mo, "xp": xp, "title": ti,
                     "goals": [{"text": g, "progress": p, "target": t, "done": p >= t} for g, p, t in goals]}
                    for n, nm, st, tx, goals, mo, xp, ti in chapters]},
                "club": {"enabled": True, "open": {"id": "5d41a4a282", "level": "pro", "name": "Pro", "fee": 2000}, "races": 9, "wins": 4,
                         "today": {"entries": 1, "entries_max": 6}},
                "crews": dict(crews, enabled=True), "backs": dict(backs, enabled=True)}
    return {"ok": True, "known": True, "v": "demo", "data_age_s": 40, "next_poll_s": 15, "pending": [], "updated": f"{today}T15:04:00",
            "unchanged": False, "driver": "Max Eifel", "server": "nords", "actions": True,
            "drivers": ["Kai.R", "Lotte_88", "Ronny GT", "TurboTim", "Nora V.", "Sven <3 Eifel", "Max Eifel"],
            "private": private, "features": features}


def run_menu_demo(c, seconds=None, signed=True, crew="lead"):
    """The F7 menu with made-up data (no game, no network, no shared memory). The real menu key opens and closes it;
    F8 toggles a pretend speed of 80 km/h to show the small card. Settings are not saved. Ctrl-C ends it.
    crew="lead" (5.2 default): the demo driver leads his crew (Leader tools, Remove); True (--crew-member): a member of
    a crew somebody else leads; False (--no-crew): not in a crew (Drive > Crew shows Join / Apply / Found a crew)."""
    import tkinter as tk
    c = menu_defaults(career_defaults(dict(c)))
    root = tk.Tk()
    root.withdraw()
    card = _demo_card(c.get("driver_name") or "Max Eifel", 12450, 1720, "Local", [])
    card.update(driver="Max Eifel", rank="Club Racer", rank_xp=1500, next_rank="Eifel Hero", next_xp=3000, pos=3, of=14,
                weekly=None, sponsor={"name": "Ridgeline Tyres", "weeks": 2, "ok": False, "terms": []},
                medals={"bronze": 2, "silver": 3, "gold": 1}, chapter={"done": 2, "of": 5, "name": "Against the Clock"}, club=None)
    cnet = _DemoCareerNet()
    cnet.put(card, "ok", "", time.time())
    career = collections.namedtuple("DemoCareer", "net")(cnet)
    mode = MenuMode(c, career, net=_DemoMenuNet(signed, me=_demo_private(crew=crew) if signed else None),
                    ui=lambda m: MenuUI(m, root), demo=True)
    print(f"menu demo: {mode.key} opens / closes the menu, F8 pretends to drive (80 km/h), Ctrl-C ends it.")
    kmh, f8 = 0.0, False
    mode.open_menu()
    t0 = time.time()
    try:
        while seconds is None or time.time() - t0 < seconds:
            now = time.time()
            down = _key_is_down(VK_CODES["F8"])
            if down and not f8:
                kmh = 0.0 if kmh else 80.0
                print(f"  (demo) speed {kmh:.0f} km/h")
            f8 = down
            mode.tick(now, kmh)
            root.update()
            time.sleep(0.02)
    except KeyboardInterrupt:
        pass
    root.destroy()
    print("menu demo done.")


class _NoHotkey:
    """--hud-demo: no menu key at all (the demo opens and closes the menu itself; F7 stays free on the desktop)."""
    mode = "demo"

    def pressed(self):
        return False


class _DemoRP:
    """Stands in for evo_rp_app's RPMode in --hud-demo: a plain window the size and place of the 6.1 roleplay overlay
    (contract 3: a corner column, wholly outside the centre 50 % of the screen width, at most half the screen high;
    design 468 x 282 with the M minimap, 340 x 494 with L, margin 12 at 1080p), with the 6.1 hud_rect()."""

    def __init__(self, root, sw, sh, corner="top-left", big=False):
        import tkinter as tk
        dw, dh = (340, 494) if big else (468, 282)
        mg = max(6, int(round(12 * sh / 1080)))
        k = max(0.25, min(1.0, (sw * 0.25 - mg) / dw, (sh * 0.5 - mg) / dh))
        w, h = int(dw * k), int(dh * k)
        self.rect = (mg if corner.endswith("left") else sw - mg - w, mg if corner.startswith("top") else sh - mg - h, w, h)
        x, y = self.rect[:2]
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        cv = tk.Canvas(self.win, width=w, height=h, bg="#0b0f15", highlightthickness=1, highlightbackground="#2e3643")
        cv.pack(fill="both", expand=True)
        cv.create_text(w / 2, h / 2 - 8, text="ROLEPLAY OVERLAY", fill="#8d96a3", font=("Segoe UI", 11, "bold"))
        cv.create_text(w / 2, h / 2 + 12, text="(stand-in: map + panel)", fill="#5d6672", font=("Segoe UI", 9))

    def hud_rect(self):
        return self.rect


def _demo_backdrop(root, sw, sh):
    """--hud-demo: a plain made-up "game" behind the HUD (so the shots show the bar, never what is on the desktop)."""
    import tkinter as tk
    win = tk.Toplevel(root)
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.geometry(f"{sw}x{sh}+0+0")
    cv = tk.Canvas(win, width=sw, height=sh, highlightthickness=0, bd=0, bg="#2a3a52")
    cv.pack(fill="both", expand=True)
    for i in range(32):                                    # sky to road
        t = i / 31
        col = "#%02x%02x%02x" % (int(70 - 50 * t), int(96 - 70 * t), int(128 - 96 * t))
        cv.create_rectangle(0, sh * t * 0.62, sw, sh * (t + 1 / 31) * 0.62 + 1, fill=col, outline="")
    cv.create_rectangle(0, sh * 0.62, sw, sh, fill="#20301f", outline="")
    cv.create_polygon(sw * 0.47, sh * 0.62, sw * 0.53, sh * 0.62, sw * 0.95, sh, sw * 0.05, sh, fill="#3b3e43", outline="")
    for k in range(8):
        a, b = 0.62 + 0.38 * (k / 8) ** 1.6, 0.62 + 0.38 * ((k + 0.5) / 8) ** 1.6
        cv.create_polygon(sw * (0.5 - 0.004 - 0.02 * (a - 0.62) / 0.38), sh * a, sw * (0.5 + 0.004 + 0.02 * (a - 0.62) / 0.38), sh * a,
                          sw * (0.5 + 0.004 + 0.02 * (b - 0.62) / 0.38), sh * b, sw * (0.5 - 0.004 - 0.02 * (b - 0.62) / 0.38), sh * b,
                          fill="#d8d8d0", outline="")
    cv.create_text(12, sh - 12, text="--hud-demo backdrop (no game running)", anchor="sw", fill="#9aa3ad", font=("Segoe UI", 9))
    return win


def run_hud_demo(c=None, shots=None, part="all", scale=None, say=print):
    """6.1 (2026-12-20): the HUD bar in every state with made-up data (no game, no network, nothing saved), then
    F7 > Club > Sponsors (a grey Sign button with its reason) and the small F7 card beside a stand-in roleplay overlay.
    About 15 s; closes everything it opened. shots: a folder: each state is grabbed into hud_<state>.png (Pillow).
    -> the list of files written."""
    import tkinter as tk
    c = menu_defaults(career_defaults(dict(c or {}, overlay=True, drag=True, drag_overlay=True, drag_window=False,
                                            career=True, career_overlay=True)))
    c.setdefault("driver_name", "Max Eifel")
    c["hud_pos"], c["drag_timer"] = "top", "auto"
    grab = None
    if shots:
        from PIL import ImageGrab                  # only for --shots
        os.makedirs(shots, exist_ok=True)
        grab = ImageGrab.grab
    written = []
    root = tk.Tk()
    root.withdraw()
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    back = _demo_backdrop(root, sw, sh)
    root.update()                                  # the backdrop is on screen before the bar (the bar goes over it)
    hb = HudBar(root, c, scale=scale)
    root._evo_hud = hb
    overlay = {"root": root, "hud": hb}
    net = _DemoNet()
    drag = DragMode(c, root, net=net)
    cnet = _DemoCareerNet()
    t_card = time.time()
    p1 = {"at": "2026-12-20 16:40:00", "what": "finish", "route": "Quiddelbach Sprint", "money": 400, "xp": 10}
    cnet.put(_demo_card(c["driver_name"], 5150, 290, "Weekend Driver", [p1]), "ok", "", t_card)
    career = CareerMode(c, root, net=cnet)
    run, best, kmh, rpm = DriftRun(), 12450, 80.0, 2400.0
    brake, gear = 0.0, 4                                    # 6.1 round 2: the timer arms only with the brake held
    me = {"name": c["driver_name"], "server": "nords", "label": "Nordschleife"}

    def pump(seconds):
        nonlocal kmh
        end = time.time() + seconds
        while time.time() < end:
            now = time.time()
            if run.active:
                run.score += 37
            drag.tick(kmh, now, rpm, brake=brake, gear=gear)
            career.tick(now, True)
            update_overlay(overlay, run, 38, best)
            time.sleep(0.02)

    def shot(name, box):
        root.update()
        if grab is None:
            return
        x, y, w, h = box
        path = os.path.join(shots, f"hud_{name}.png")
        grab(bbox=(int(x), int(y), int(x + w), int(y + h)), all_screens=False).save(path)
        written.append(path)
        say(f"  (demo) {path}")

    try:
        if part in ("all", "hud"):
            pump(1.0)
            shot("cruising", hb.band())                                      # 1: score best, wallet, Next contract
            run.active, run.score, run.mult = True, 8240, 1.4
            pump(0.8)
            shot("drifting", hb.band())                                      # 2: a drift going on
            run.active, kmh, rpm = False, 0.0, 850.0                          # 3: stop, idle, then hold the revs
            brake, gear = 0.7, 1                                              # ... on the brake
            pump(0.6)
            rpm = 5200.0
            pump(0.9)
            shot("drag_armed", hb.band())
            rpm, brake, gear = 6800.0, 0.0, 2                                 # 4: launch
            t_go = time.time()
            while time.time() - t_go < 1.2:
                kmh = min(260.0, (time.time() - t_go) * 42.0 + 2.0)
                pump(0.02)
            shot("drag_running", hb.band())
            drag.solo.reset()                                                 # 5: a finished run (made-up times)
            kmh, rpm = 140.0, 4200.0
            drag._solo_done({"et_402": 11842, "trap_402": 196.4, "et_201": 7512, "trap_201": 158.0, "t_60ft": 1912,
                             "t_100": 3840, "t_200": None})
            pump(0.8)
            shot("drag_result", hb.band())
            drag.banner_until = 0.0                                           # 6: a challenge (toast)
            with net.lock:
                net.state = {"me": me, "online": [], "match": None,
                             "invite": {"id": "demo", "from": "Rival Racer", "distance": 402, "expires_in": 25.0}}
            pump(0.8)
            shot("toast_challenge", hb.band())
            go = time.time() + 1.6                                            # 7: the duel's tree (ambers coming on)
            with net.lock:
                net.state = {"me": me, "online": [], "invite": None,
                             "match": {"id": "demo", "state": "racing", "distance": 402, "opponent": "Rival Racer",
                                       "go": int(go * 1000), "reported": False}}
            kmh = 0.0
            pump(0.7)
            shot("duel", hb.band())
            with net.lock:
                net.state = {"me": me, "online": [], "invite": None, "match": None}
            drag.duel = None
            kmh = 90.0
            p2 = {"at": "2026-12-20 16:58:01", "what": "finish + new route", "route": "Adenau Bergab", "money": 650, "xp": 20}
            cnet.put(_demo_card(c["driver_name"], 5800, 310, "Local", [p2, p1]), "ok", "", time.time())   # 8: rank up + pay
            pump(0.9)
            shot("toast_career", hb.band())
            c["hud_pos"] = "bottom"                                           # 9: F7 > Settings > HUD position: bottom
            hb.restyle()
            run.active, run.score, run.mult = True, 15620, 1.8
            pump(0.8)
            shot("bottom", hb.band())
            run.active = False
            c["hud_pos"] = "top"
            hb.restyle()
            cnet.put(None, "offline", "chilleddvs.com did not answer", time.time())   # 10: offline: last values dimmed
            pump(0.7)
            shot("offline", hb.band())
            cnet.put(None, "ok", "", time.time())
        if part in ("all", "menu"):
            me_data = _demo_private()
            mode = MenuMode(c, career, net=_DemoMenuNet(True, me=me_data), hotkey=_NoHotkey(), ui=lambda m: MenuUI(m, root),
                            demo=True)
            hb.hide_when = lambda: mode.state == "menu"
            mode.open_menu()                                                  # 11: F7 > Club > Sponsors
            mode.go("club:sponsors")
            pump(0.8)
            w = mode.ui.win
            shot("sponsors", (w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()))
            mode.go("settings")                                               # F7 > Settings: HUD position, Drag timer
            pump(0.6)
            shot("settings", (w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()))
            mode.close()
            kmh = 80.0
            for name, corner, big in (("peek_rp", "top-left", False), ("peek_rp_moved", "top-right", True)):
                rp = _DemoRP(root, sw, sh, corner, big)                       # 12: the small card beside the roleplay
                mode.rp_mode = rp                                             # overlay (its default corner), 13: the
                hb.rp_rect = rp.hud_rect                                      # overlay moved over the card's spot
                hb.restyle()
                mode.open_peek()
                pump(0.8)
                mode.tick(time.time(), kmh)
                root.update()
                shot(name, (0, 0, sw, sh))
                mode.close()
                rp.win.destroy()
    finally:
        try:
            back.destroy()
            root.destroy()
        except Exception:
            pass
    say("hud demo done." + (f" {len(written)} shots in {shots}" if shots else ""))
    return written


def run_career_check(c, opener=None):
    """One GET of the public career card (career_url from config.json, so it can point at a test server).
    Prints what the strip would show. No game, no Tk. Returns 0 when the website answered with a card."""
    url = career_url(c)
    print(f"career check: GET {url}")
    net = CareerNet(url, c.get("career_poll_s", 60), opener=opener)
    net.step()
    _, card, card_at, status, error = net.snapshot()
    view = CareerView(c["driver_name"])
    now = time.time()
    view.note(status, error)
    view.feed(card, now)
    v = view.lines(now, card, card_at, status, error)
    _say(f"  status: {status}" + (f" ({error})" if error else ""))
    if isinstance(card, dict):
        if card.get("found"):
            _say(f"  match: {card.get('match')} -> \"{_trunc(card.get('driver'), 40)}\"")
        else:
            _say(f"  not found: {_trunc(card.get('reason'), 20)}")
        _say(f"  website data age: {card.get('data_age_s')} s · next poll in {card.get('next_poll_s')} s")
    _say("  strip:")
    for n in (1, 2, 3):
        if v[f"l{n}"]:
            _say(f"    {v[f'l{n}']}")
    while view.events:
        _say("  " + view.events.popleft())
    return 0 if status in ("ok", "missing") else 1


def _named(c):
    """Demo / test modes: a name when neither config.json nor the game gave one (live mode waits for the game)."""
    if not c.get("driver_name"):
        gm, _ = open_graphics()
        c["driver_name"] = (name_from_graphics(gm.read(G_LAST_NAME + G_NAME_LEN)) if gm is not None else "") or "EVO Driver"
    return c


if __name__ == "__main__":
    args = sys.argv[1:]
    if args:                                   # 7.2: the exe has no console of its own
        import evo_window
        evo_window.borrow_console()
    if "--drag-demo" in args:
        run_drag_demo(_named(cfg()))
    elif "--career-demo" in args:
        run_career_demo(_named(cfg()))
    elif "--career-check" in args:
        sys.exit(run_career_check(_named(cfg())))
    elif "--menu-demo" in args:          # no relay secret needed: nothing is sent
        demo_cfg = load_json(CONFIG, {})
        secs = args[args.index("--seconds") + 1] if "--seconds" in args and args.index("--seconds") + 1 < len(args) else None
        run_menu_demo(demo_cfg if isinstance(demo_cfg, dict) else {}, seconds=float(secs) if secs else None,
                      signed="--signed-out" not in args,
                      crew=False if "--no-crew" in args else True if "--crew-member" in args else "lead")
    elif "--hud-demo" in args:           # 6.1: no relay secret, no config.json: nothing is read, sent or saved
        def _arg(name, default=None):
            return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default
        run_hud_demo({}, shots=_arg("--shots"), part=_arg("--part", "all"),
                     scale=float(_arg("--scale")) if _arg("--scale") else None)
    elif "--rp-demo" in args:            # 6.0: no relay secret needed: nothing is sent
        import evo_rp_app
        demo_cfg = load_json(CONFIG, {})
        secs = args[args.index("--seconds") + 1] if "--seconds" in args and args.index("--seconds") + 1 < len(args) else None
        evo_rp_app.run_demo(demo_cfg if isinstance(demo_cfg, dict) else {}, sys.modules[__name__],
                            seconds=float(secs) if secs else None)
    elif "--report" in args:             # -- first day -- the "Something is wrong" file without the game
        import evo_appstart
        evo_appstart.report_only(sys.modules[__name__], cfg())
        hold_window(30.0)
    elif "--probe" in args:
        run_probe()
    elif "--simulate" in args:
        run_simulate(_named(cfg()))
    elif "--overlay" in args:
        run_overlay_test(_named(cfg()))
    elif "--calib" in args:
        run_calib()
    else:
        sys.exit(start_live())
