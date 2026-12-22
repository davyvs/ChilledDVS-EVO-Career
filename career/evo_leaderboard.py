#!/usr/bin/env python3
"""
ChilledDVS AC Evo - Nurburgring laptime leaderboard -> Discord webhook.

Reads SessionResults JSON files written by the AC Evo dedicated server,
keeps an all-time best-lap-per-driver leaderboard for the configured track,
and posts/updates a single embed in a Discord channel.

Real AC Evo result schema (observed):
  track_name, track_layout_name
  drivers[]          : { guid:{a,b}, first_name, last_name, nickname, player_id }
  driver_standings[] : [ {a,b}, ... ]   (parallel to time_standings)
  time_standings[]   : [ <best_lap_ms or 0>, ... ]
  laps[]             : individual laps (schema confirmed once a valid lap exists)
  cars[]             : { car_id:{a,b}, model_displayname }

Usage:
  python evo_leaderboard.py            # scan once, update leaderboard + Discord
  python evo_leaderboard.py --watch    # loop forever (poll every N seconds)
  python evo_leaderboard.py --dry      # parse + print, do NOT post to Discord
  python evo_leaderboard.py --reset    # forget processed files + leaderboard state

2026-12-17: the live log is read incrementally (byte offset + carId map kept in state.json, a rotated or
shrunk log is read from the top again), state is saved before anything is printed, and stdout can no
longer crash on a driver name the console code page lacks (Suzuka board froze on 24 Oct that way).
"""
import os, sys, json, time, glob, re, urllib.request, urllib.error

HERE   = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
STATE  = os.path.join(HERE, "state.json")
UA     = "ChilledDVS-EVO-Leaderboard/1.0 (+https://chilleddvs.com)"  # Cloudflare blocks default urllib UA

def safe_stdio():
    """Never let a print crash the watcher: under NSSM stdout is cp1252, and a driver name with a
    character it lacks (e.g. 'Ś') raised UnicodeEncodeError on every scan before state was saved."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass

# ---------------------------------------------------------------- config/state
def load_json(path, default):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default

def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
    os.replace(tmp, path)

def cfg():
    c = load_json(CONFIG, {})
    if not c.get("webhook_url"):
        sys.exit("config.json missing webhook_url")
    c.setdefault("track_filter", "Nurburgring")
    c.setdefault("top_n", 15)
    c.setdefault("server_label", "AC Evo")
    # result_globs: where to find result json. The server treats results_path as a
    # filename PREFIX, so files land as "<dir>\resultsresults_<ts>_<type>.json".
    if not c.get("result_globs"):
        sd = c.get("server_dir") or os.path.join(
            os.path.dirname(HERE), "Assetto Corsa EVO Dedicated Server")
        c["result_globs"] = [
            os.path.join(sd, "*results_*.json"),     # prefixed files in server root
            os.path.join(sd, "results", "*.json"),   # proper subfolder (if results_path fixed)
        ]
    if not c.get("log_path"):
        sd = c.get("server_dir") or os.path.join(
            os.path.dirname(HERE), "Assetto Corsa EVO Dedicated Server")
        c["log_path"] = os.path.join(sd, "serverConfig", "Assetto Corsa EVO Server.txt")
    # count_invalid_laps: the live server log lists EVERY completed lap but can't
    # mark validity. Default False = valid laps only (from disconnect result files).
    # Set True to also count live-log laps (includes dirty/cut laps, but updates live).
    c.setdefault("count_invalid_laps", False)
    return c

# ---------------------------------------------------------------- live log parsing
# The server logs every completed lap, e.g.:
#   [2026-06-08 22:44:32.116] [gameplay] [info] New lap carId <id>: 06:42.027
# and maps cars to drivers:
#   [server] [info] Car [<id>] #0 for driver Chilled DVS [76561198...]
# Parsing these gives LIVE laptimes without waiting for a disconnect/result file.
_LAP_RE = re.compile(r'^\[([0-9][0-9\- :.]+)\] (?:\[[^\]\n]*\] )*New lap carId (\S+):\s*([0-9:.]+)', re.M)
# -- abuse --
# A driver's name may hold anything, also "[123]" or a piece of another log line: the Steam ID is the bracket at the
# line's end, and a lap is only a line that starts as one.
_CAR_RE = re.compile(r'^(?:\[[^\]\n]*\] )*Car \[(\S+)\] #\d+ for driver ([^\n]+) \[[0-9]+\]\s*$', re.M)

def show_name(name):
    """A driver name for Discord: plain text, no formatting, link or ping."""
    s = "".join(ch for ch in str(name) if ch.isprintable())[:40].replace("`", "'").replace("@", "@\u200b")
    s = re.sub(r"([\\*_~|\[\]()<>#])", r"\\\1", s).replace("://", ":\u200b//")
    return re.sub(r"(?<=\w)\.(?=[A-Za-z]{2,})", ".\u200b", s) or "Unknown"
# -- abuse --
# The log also records the car MODEL when a driver spawns, e.g.:
#   <steamid> connected (true) on car ks_bmw_m4_csl, with new carId <id>
# so carId -> car model, which lets us attach the car to each driver's lap.
_MODEL_RE = re.compile(r'^(?:\[[^\]\n]*\] )*\S+ connected \(\w+\) on car (\S+?),?[ \t]+with new carId (\S+)', re.M)

def parse_lap_time(s):
    """ '6:42.027' / '06:42.027' -> ms """
    m = re.match(r'^(\d+):(\d{1,2})\.(\d{1,3})$', s.strip())
    if not m:
        return None
    ms = int(m.group(1)) * 60000 + int(m.group(2)) * 1000 + int(m.group(3).ljust(3, "0")[:3])
    return ms if 10000 < ms < 3600000 else None

# Incremental reading (2026-12-17). The nssm log is append-only and grows to 0.5-0.7 GB; reading it
# whole every scan cost Spa/Suzuka 14-18% of a core and up to 3.4 GB RAM. The state keeps how far we
# got (log_offset, always at a line start), the file's first bytes (log_head: a rotated or replaced
# log starts with another timestamp) and the carId -> driver/model maps the laps need.
LOG_CHUNK        = 16 * 1024 * 1024    # bytes per read: bounds memory
LOG_MAX_PER_SCAN = 128 * 1024 * 1024   # a big backlog (first run after the update) catches up over a few scans
LOG_LINE_MAX     = 1024 * 1024         # a "line" longer than this without a newline is junk: skipped
LOG_HEAD_BYTES   = 64                  # first line = start timestamp to the ms: identifies this file
LOG_CARS_MAX     = 1000                # carId entries kept in state (newest win)

def _log_blocks(f, start, budget):
    """(text, end) per block of COMPLETE lines from byte `start`, `budget` bytes at most in all.
    A trailing partial line is left for the next scan; `end` is the offset just after the block."""
    pos, carry = start, b""
    f.seek(start)
    while budget > 0:
        raw = f.read(min(LOG_CHUNK, budget))
        if not raw:
            break
        budget -= len(raw)
        buf = carry + raw
        cut = buf.rfind(b"\n")
        if cut < 0:
            if len(buf) > LOG_LINE_MAX:        # one absurd line without a newline: skip it, never stall on it
                pos, carry = pos + len(buf), b""
                yield "", pos
            else:
                carry = buf
            continue
        block, carry = buf[:cut + 1], buf[cut + 1:]
        pos += len(block)
        yield block.replace(b"\x00", b"").decode("utf-8", "replace"), pos

def _rotated_copy(path, head):
    """The renamed old log (nssm rotates 'x.log' to 'x-<time>.log') that starts with `head`, or None."""
    if not head:
        return None
    stem, ext = os.path.splitext(path)
    try:
        cands = sorted(glob.glob(glob.escape(stem) + "-*" + ext), key=os.path.getmtime, reverse=True)[:5]
    except OSError:
        return None
    for p in cands:
        try:
            with open(p, "rb") as g:
                if g.read(len(head)) == head:
                    return p
        except OSError:
            pass
    return None

def _scan_text(text, st, best, processed_laps, msgs):
    """One block of complete log lines: learn carId -> driver/model, then score the laps. Returns changed?"""
    cars, models = st["log_cars"], st["log_models"]
    for cid, drv in _CAR_RE.findall(text):          # carId -> driver (re-seen ids move to the newest end)
        cars.pop(cid, None); cars[cid] = drv.strip()
    for mdl, cid in _MODEL_RE.findall(text):        # carId -> car model
        models.pop(cid, None); models[cid] = mdl
    changed = False
    for ts, cid, t in _LAP_RE.findall(text):
        sig = f"{ts}|{cid}|{t}"
        if sig in processed_laps:
            continue
        processed_laps.add(sig)
        ms  = parse_lap_time(t)
        drv = cars.get(cid)
        if drv and ms:
            cur = best.get(drv)
            car = models.get(cid) or ""             # routes: never the car of an older lap (0.10 logs no car)
            if cur is None or ms < cur["ms"]:
                best[drv] = {"ms": ms, "car": car, "ts": int(time.time())}
                changed = True
                msgs.append(f"  LIVE LAP PB: {drv} {fmt_lap(ms)} ({car or '?'})")
            elif car and cur.get("car") != car:
                cur["car"] = car
                changed = True
    return changed

def scan_log(c, best, processed_laps, st=None, msgs=None):
    """Read the NEW part of the server log for completed laps; update best per driver. Returns changed?
    `st` is the state dict (log_offset/log_head/log_path/log_cars/log_models live there); without one the
    log is read from the top. Messages go to `msgs` when given (the caller prints them after saving)."""
    out = [] if msgs is None else msgs
    st = {} if st is None else st
    path = c.get("log_path")
    if not path or not os.path.exists(path):
        return False
    st["log_cars"] = st.get("log_cars") if isinstance(st.get("log_cars"), dict) else {}
    st["log_models"] = st.get("log_models") if isinstance(st.get("log_models"), dict) else {}
    budget, changed = int(c.get("log_max_per_scan") or LOG_MAX_PER_SCAN), False
    try:
        with open(path, "rb") as f:
            head = f.read(LOG_HEAD_BYTES)
            size = os.fstat(f.fileno()).st_size
            off = int(st.get("log_offset") or 0)
            try:
                old_head = bytes.fromhex(st.get("log_head") or "")
            except ValueError:
                old_head = b""
            same = (st.get("log_path") == path and 0 <= off <= size
                    and (head[:len(old_head)] == old_head if old_head else off == 0))
            if not same:
                old = _rotated_copy(path, old_head) if off and st.get("log_path") == path else None
                if old:                                     # finish the rotated file first: no lost laps
                    rest = off
                    try:
                        with open(old, "rb") as g:
                            for text, end in _log_blocks(g, off, budget):
                                changed |= _scan_text(text, st, best, processed_laps, out)
                                budget -= end - rest; rest = end
                        out.append(f"  log rotated: read the last {(rest - off) / 1048576:.1f} MB of {os.path.basename(old)}")
                    except OSError:
                        pass
                out.append(f"  {'log is new, rotated or shrank' if st.get('log_path') else 'first incremental read'}: "
                           f"reading {os.path.basename(path)} from the top")
                off = 0
            st.update(log_path=path, log_head=head.hex(), log_offset=off)
            start = off
            for text, end in _log_blocks(f, off, budget):
                changed |= _scan_text(text, st, best, processed_laps, out)
                st["log_offset"] = end
            if st["log_offset"] - start > 1024 * 1024:
                out.append(f"  log: read {(st['log_offset'] - start) / 1048576:.1f} MB, at "
                           f"{st['log_offset'] / 1048576:.1f} of {size / 1048576:.1f} MB")
    except OSError:
        return changed
    for key in ("log_cars", "log_models"):          # keep the newest entries only
        d = st[key]
        if len(d) > LOG_CARS_MAX:
            st[key] = dict(list(d.items())[-LOG_CARS_MAX:])
    # backfill the car for any driver already on the board whose car is blank
    models = st["log_models"]
    driver_car = {drv: models[cid] for cid, drv in st["log_cars"].items() if models.get(cid)}
    for drv, car in driver_car.items():
        cur = best.get(drv)
        if cur and car and not cur.get("car"):
            cur["car"] = car
            changed = True
            out.append(f"  car backfilled from log: {drv} -> {car}")
    if msgs is None:
        for m in out:
            print(m)
    return changed

# ---------------------------------------------------------------- result parsing
def gkey(g):
    if isinstance(g, dict):
        return f'{g.get("a")}:{g.get("b")}'
    return str(g)

def to_ms(v):
    """Normalise a lap time to integer ms. time_standings are ms; 0 = no time."""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    ms = int(n) if n > 10000 else int(round(n * 1000))   # >10000 already ms
    if ms < 30000 or ms > 3600000:    # 30s .. 60min sanity window
        return None
    return ms

def parse_result_file(path, track_filter):
    """Return list of (driver, car, ms) best laps for the target track."""
    data = load_json(path, None)
    if not isinstance(data, dict):
        return []
    track  = data.get("track_name", "")
    layout = data.get("track_layout_name", "")
    if track_filter and track_filter.lower() not in (track + " " + layout).lower():
        return []

    # guid -> display name
    names = {}
    for d in data.get("drivers", []):
        full = (f'{d.get("first_name","")} {d.get("last_name","")}').strip()
        nm = full or d.get("nickname") or "Unknown"
        names[gkey(d.get("guid", {}))] = nm
    # single car model best-effort
    models = [c.get("model_displayname", "") for c in data.get("cars", [])]
    car = models[0] if models else ""

    out = []
    # primary: parallel driver_standings[] + time_standings[]
    ds = data.get("driver_standings", [])
    ts = data.get("time_standings", [])
    for i, g in enumerate(ds):
        ms = to_ms(ts[i] if i < len(ts) else 0)
        if ms:
            out.append((names.get(gkey(g), "Unknown"), car, ms))

    # fallback: scan laps[] for valid lap entries (schema-tolerant)
    if not out:
        for lap in data.get("laps", []):
            if not isinstance(lap, dict):
                continue
            t = (lap.get("lap_time_ms") or lap.get("time_ms") or lap.get("laptime_ms")
                 or lap.get("lap_time") or lap.get("time"))
            valid = lap.get("valid", lap.get("is_valid", True))
            g = lap.get("driver_guid") or lap.get("guid") or lap.get("car_id")
            ms = to_ms(t)
            if ms and valid:
                out.append((names.get(gkey(g), "Unknown"), car, ms))
    return out

# ---------------------------------------------------------------- formatting
def fmt_lap(ms):
    m, rem = divmod(ms, 60000)
    s, mm  = divmod(rem, 1000)
    return f"{m}:{s:02d}.{mm:03d}"

def build_embed(best, c):
    rows = sorted(best.items(), key=lambda kv: kv[1]["ms"])[: c["top_n"]]
    medals = {0: "\U0001F947", 1: "\U0001F948", 2: "\U0001F949"}
    if rows:
        lines = []
        for i, (drv, info) in enumerate(rows):
            pos = medals.get(i, f"`{i+1:>2}`")
            car = f"  *{info['car']}*" if info.get("car") else ""
            lines.append(f"{pos} **{show_name(drv)}** — `{fmt_lap(info['ms'])}`{car}")
        desc = "\n".join(lines)
    elif c.get("count_invalid_laps"):
        desc = "_No laps recorded yet — be the first to set a time!_"
    else:
        desc = "_No clean laps recorded yet — be the first to set a time!_"
    # The live log cannot tell a cut lap from a clean one, so a board fed by it must not claim "clean".
    footer = ("AC Evo · best lap per driver, cuts not checked · updates live" if c.get("count_invalid_laps")
              else "AC Evo · best clean lap per driver · updates when a driver leaves")
    return {
        "title": f"🏁 {c.get('board_title') or c.get('track_filter') or 'Track'} Leaderboard — {c['server_label']}",
        "description": desc if len(desc) <= 4000 else desc[:4000].rsplit("\n", 1)[0],     # Discord takes 4096
        "color": 0xE10600,
        "footer": {"text": footer},
    }

# ---------------------------------------------------------------- discord
def _req(url, method, payload):
    data = json.dumps(payload).encode()
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(r, timeout=15) as resp:
        body = resp.read().decode()
        return resp.status, (json.loads(body) if body.strip() else {})

def post_or_update(embed, state, webhook):
    payload = {"embeds": [embed], "username": "ChilledDVS Timing", "allowed_mentions": {"parse": []}}
    msg_id = state.get("message_id")
    if msg_id:
        try:
            _req(f"{webhook}/messages/{msg_id}", "PATCH", payload)
            return msg_id
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    status, body = _req(f"{webhook}?wait=true", "POST", payload)
    return body.get("id")

# ---------------------------------------------------------------- main
def find_files(c):
    seen, files = set(), []
    for pat in c["result_globs"]:
        for f in glob.glob(pat):
            ap = os.path.abspath(f)
            if ap not in seen:
                seen.add(ap); files.append(ap)
    return sorted(files)

def run(dry=False):
    c = cfg()
    state = load_json(STATE, {"processed": [], "best": {}, "message_id": None})
    processed = set(state["processed"])
    processed_laps = set(state.get("processed_laps", []))
    best = state["best"]
    new = [f for f in find_files(c) if os.path.basename(f) not in processed]
    changed = False
    msgs = []     # printed only AFTER state is saved: a print can never again lose a scan
    # 1) result files (written on disconnect — clean laps only)
    for f in new:
        rows = parse_result_file(f, c["track_filter"])
        for drv, car, ms in rows:
            cur = best.get(drv)
            if cur is None or ms < cur["ms"]:
                best[drv] = {"ms": ms, "car": car, "ts": int(time.time())}
                changed = True
                msgs.append(f"  PB: {drv} {fmt_lap(ms)} ({car})")
            elif car and cur.get("car") != car:
                # not a new PB, but the result file knows the car — backfill it
                cur["car"] = car
                changed = True
                msgs.append(f"  car backfilled: {drv} -> {car}")
        msgs.append(f"  {os.path.basename(f)}: {len(rows)} valid time(s)")
        processed.add(os.path.basename(f))
    # 2) live server log (every completed lap, dirty included) — only if opted in; reads only the new part
    if c.get("count_invalid_laps") and scan_log(c, best, processed_laps, state, msgs):
        changed = True
    # -- routes --
    if os.path.exists(os.path.join(HERE, "career_ledger.jsonl")):      # only the server with the career: the car the app saw
        try:
            import evo_career, evo_routes
            n = evo_routes.fill_timing(dict(state, best=best, processed_laps=sorted(processed_laps)), HERE, evo_career, state)
            if n:
                changed = True
                msgs.append(f"  car known for {n} lap(s)")
        except Exception as ex:                     # the board goes on without cars
            msgs.append(f"  cars not read: {ex!r}")
    # -- routes --
    msgs.append(f"scanned {len(new)} new file(s); leaderboard has {len(best)} driver(s).")

    # cap processed_laps so it can't grow unbounded (a sig starts with the lap's timestamp: keep the newest)
    if len(processed_laps) > 5000:
        processed_laps = set(sorted(processed_laps)[-3000:])
    state.update(processed=sorted(processed), processed_laps=sorted(processed_laps), best=best)
    if changed and not dry:
        state["post_pending"] = True    # survives a failed post: retried next scan
    save_json(STATE, state)
    for m in msgs:
        print(m)
    if (state.get("post_pending") or not state.get("message_id")) and not dry:
        try:
            state["message_id"] = post_or_update(build_embed(best, c), state, c["webhook_url"])
            state["post_pending"] = False
            print("posted/updated Discord message:", state["message_id"])
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                state["post_pending"] = False   # refused (bad webhook...): not retried every scan
            print("Discord post failed:", e.code, e.read().decode(errors="replace")[:300])
        except (urllib.error.URLError, OSError, ValueError) as e:
            print("Discord post failed, retrying next scan:", e)
        save_json(STATE, state)
    elif dry:
        print("--dry would post:")
        print(json.dumps(build_embed(best, c), indent=2, ensure_ascii=False))
    return changed

if __name__ == "__main__":
    safe_stdio()
    args = sys.argv[1:]
    if "--reset" in args and os.path.exists(STATE):
        os.remove(STATE); print("state reset.")
    if "--watch" in args:
        interval = next((int(a) for a in args if a.isdigit()), 30)
        print(f"watching every {interval}s ...")
        while True:
            try: run(dry="--dry" in args)
            except Exception as ex: print("error:", ex)
            time.sleep(interval)
    else:
        run(dry="--dry" in args)
