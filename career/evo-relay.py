"""evo-relay.py - EVO Career part 2 (2026-12-15): applies /evo/me actions and drag duel pay at home, and pushes
each driver's own-page data to the box.

evo-sync.ps1 (task ChilledDVS-Evo, every minute, user Davyv) starts this after its own push; it runs ~50 s and
exits, and a second copy exits at once (mutex). So a changed script is live the next minute; nothing to restart.

Every 4 s:
  box queue   GET  <site>/api/evo-actions/pull   (header X-SDC-Relay: the SDC relay key, same key file)
              -> evo_actions.apply_once -> evo_career.check_action (every money rule is checked here, against the live career)
              POST <site>/api/evo-actions/result
(The home website applies its own actions directly under evo_career.locked(); only the box needs this relay.)
Once a run:   drag duel wins -> small capped pay (evo_career.drag_entries). Which duels pay is the box's switch
              (server.py _EVO_DRAG_VERIFIED_PAY, told in the "verified_pay" of <site>/api/drag-verified, same relay
              key):
                off (default, and when the box has no such endpoint yet): the public <site>/api/drag-board, matched
                    by driver name (only when a name maps to one career), as live since 15/12;
                on: ONLY the duels the box VERIFIED. 2026-12-16, web-security-1: anyone with the app's shared secret
                    can post a duel on the public board under any two names. A verified duel has both drivers' own
                    drag tokens (from /evo/me), matched to their careers; pay goes by that key. Switch it on only
                    once the drift & drag app that sends "drag_token" has shipped and the owner said yes.
Every round:  when career_board.json / evo_private.json are older than the journal or ledger (an export failed
              after an action was written), export again.
When evo_private.json changed since the last push: scp + chmod 600 + mv to /home/admin/evo_private.json.

2026-12-16 (web-security-2, correctness-10): actions are applied with evo_actions.apply_once (a box item already in
the ledger is never applied twice), the verdict goes back with the item's submit time, verdicts the box did not
get are saved to the state file at once (and the file is rewritten when they are all delivered), and any error
of one round is logged instead of ending the run.

2026-12-20 (6.2, INTEGRATION_62 K47 and 2.9):
  * evo_career.paused() is asked before each pull: while it gives a reason the round is skipped (nothing pulled,
    nothing applied; the box keeps the items queued). Drag pay and the re-export wait as well.
  * Items a pause stopped in the middle of a round: roleplay and website kinds (evo_actions.is_rp) are kept in
    RETRY, saved to the state file at once ("retry", in order) and applied first, in order, once the pause ends;
    driver kinds get "failed" with the pause answer (evo_actions.PAUSED). A kept item keeps its box id, submit time
    and cid, so it is applied once whatever happens (apply_once answers a known ref or cid from the ledger).
  * A round is one batch: every item with apply_once(..., export=False) (append + the engine's .dirty mark), then one
    recompute() under the lock. .dirty is removed only when recompute() exported (True; a 6.1 engine's (result, c)
    counts as exported). False (crews2 degraded: the engine wrote .dirty itself) keeps it, and refresh_if_stale then
    tries again at most once a minute.
2026-12-21 (500 drivers): with evo_bulk.py next to evo_actions.py a round is evo_bulk.work(): items judged many at a time on
one fold of the career, verdicts in batches (POST <site>/api/evo-actions/pull and /results; the two calls above on an
older site), a pull answer that got lost comes again, a big evo_private.json is exported and pushed less often.
EVO_BULK=0 switches it off.

Usage: pythonw evo-relay.py --box admin@<host> --key <ssh key> [--seconds 50]   (--once: one round, no push)
"""
import argparse
import ctypes
import hashlib
import inspect
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

BOARD = os.environ.get("EVO_BOARD_DIR", r"C:\Users\Davyv\Desktop\ACESERVERS\ChilledDvs - Nords\evo-leaderboard")
SITE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.environ.get("EVO_RELAY_URL", "https://chilleddvs.com")
KEY_FILE = os.environ.get("SDC_RELAY_KEY_FILE", r"C:\Users\Davyv\sdc_relay.key")
STATE = os.environ.get("EVO_RELAY_STATE", os.path.join(os.path.expanduser("~"), "evo_relay_state.json"))
LOG = os.environ.get("EVO_RELAY_LOG", os.path.join(os.path.expanduser("~"), "evo-relay.log"))
REMOTE = "/home/admin/evo_private.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROUND = 4

sys.path.insert(0, BOARD)
sys.path.insert(0, SITE_DIR)
import evo_career  # noqa: E402  (next to the Nords board)
import sdc_actions  # noqa: E402  (website repo: load_key, Queue)
import evo_actions  # noqa: E402  (website repo: the shape check the website used)

# -- relay500 --
try:                                                 # 2026-12-21 (500 drivers): items in waves, verdicts in batches
    import evo_bulk  # noqa: E402
except Exception:                                    # noqa: BLE001 - not there (yet) or half copied: one at a time, as before
    evo_bulk = None
if os.environ.get("EVO_BULK", "1").strip() == "0":
    evo_bulk = None
# -- relay500 --

PAUSED = getattr(evo_actions, "PAUSED", "the career is paused for a moment: nothing was done, try again in a few minutes")
try:                                                 # 6.2 evo_actions: the batch (export=False); an older one exports
    BATCH = "export" in inspect.signature(evo_actions.apply_once).parameters
except (TypeError, ValueError):
    BATCH = False


def log(msg):
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 512_000:
            os.replace(LOG, LOG + ".1")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def board_names():
    """activity_names + server_label from the board's config.json (it also holds a webhook: read only these).
    2026-12-16: names from route_names.json too, when the engine has route_names_map (route-names design)."""
    try:
        with open(os.path.join(BOARD, "config.json"), encoding="utf-8") as f:
            c = json.load(f)
        names = c.get("activity_names") or {}
        label = str(c.get("server_label") or "")
    except (OSError, ValueError, AttributeError):
        names, label = {}, ""
    merge = getattr(evo_career, "route_names_map", None)
    if merge:
        try:
            names = merge(names)
        except Exception as e:                       # noqa: BLE001 - names are cosmetic: keep the config's
            log(f"route names unreadable: {e!r}")
    return names, label


class Remote:
    def __init__(self, base, key):
        self.base, self.key = base.rstrip("/"), key

    def _call(self, path, body=None, most=200_000, timeout=10):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-SDC-Relay": self.key, "Content-Type": "application/json",
                                              "User-Agent": "ChilledDVS-home-relay"}, method="POST" if body is not None else "GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(most).decode("utf-8"))

    # -- relay500 --
    old_site = False                                 # the site has no batch calls yet (404): asked again next run

    def pull_bulk(self, holding):
        """The waiting items; `holding` ([[id, at], ...]) = what this relay still has. The site hands out again what it
        gave us before and we do not have (an answer lost on the way)."""
        if not self.old_site:
            try:
                return self._call("/api/evo-actions/pull", {"holding": holding}, 16_000_000, 30).get("items") or []
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                self.old_site = True
        return self.pull()

    def results(self, rows):
        """Verdicts [(id, status, msg, at), ...]: one request, or one each on an older site."""
        if not self.old_site:
            try:
                self._call("/api/evo-actions/results", {"results": [list(r) for r in rows]}, timeout=30)
                return
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                self.old_site = True
        for r in rows:
            self.result(*r)
    # -- relay500 --

    def pull(self):
        return self._call("/api/evo-actions/pull").get("items") or []

    def result(self, item_id, status, msg, at=None):
        body = {"id": item_id, "status": status, "result": msg}
        if at is not None:
            body["at"] = at                          # the box only closes the item that was submitted then
        self._call("/api/evo-actions/result", body)

    def drag_verified(self):
        """The box's answer: {"duels": [verified duels], "verified_pay": the box's switch}."""
        return self._call("/api/drag-verified?server=nords")

    def drag_board(self):
        """The public drag board's duels (no key sent: it is a public page)."""
        return fetch_drag_board(self.base)


def fetch_drag_board(base=SITE):
    req = urllib.request.Request(base.rstrip("/") + "/api/drag-board?server=nords",
                                 headers={"User-Agent": "ChilledDVS-home-relay"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read(500_000).decode("utf-8")).get("duels") or []


UNSENT = []          # verdicts the box did not get yet: (id, status, msg, at), retried every round
STATE_REF = {"state": None}      # main()'s state dict, so a change to UNSENT is saved at once
RETRY = []           # 2026-12-20 (6.2, K47): box items a pause stopped (roleplay and website kinds), in order
QUIET = {"pause": None, "until": 0.0}    # the last pause reason logged; no re-export try before "until" (degraded)


def save_unsent():
    """Write UNSENT to the state file now (also when it just became empty), so a killed run loses nothing."""
    state = STATE_REF["state"]
    if state is None:
        return
    if UNSENT:
        state["unsent"] = [list(v) for v in UNSENT]
    else:
        state.pop("unsent", None)
    try:
        save_state(state)
    except OSError as e:
        log(f"state save failed: {e!r}")


def save_retry():
    """Write RETRY to the state file now (also when it just became empty), like save_unsent."""
    state = STATE_REF["state"]
    if state is None:
        return
    if RETRY:
        state["retry"] = [dict(i) for i in RETRY]
    else:
        state.pop("retry", None)
    try:
        save_state(state)
    except OSError as e:
        log(f"state save failed: {e!r}")


def restore(state):
    """main(): the verdicts the box did not get and the kept items of the last run, from the state file."""
    saved = state.get("unsent") if isinstance(state.get("unsent"), list) else []
    UNSENT.extend((tuple(v) + (None,))[:4] for v in saved if isinstance(v, list) and len(v) in (3, 4))
    kept = state.get("retry") if isinstance(state.get("retry"), list) else []
    RETRY.extend(dict(v) for v in kept if isinstance(v, dict))


def paused():
    """2026-12-20 (6.2, K47): evo_career.paused() -> its reason, or None. An engine without it never pauses. It never
    raises by contract; if it does anyway, that counts as paused (nothing is applied while the engine cannot say).
    A new reason is logged once."""
    fn = getattr(evo_career, "paused", None)
    if fn is None:
        return None
    try:
        why = fn()
    except Exception as e:                           # noqa: BLE001
        why = f"career paused: paused() failed ({type(e).__name__})"
    why = str(why) if why else None
    if why != QUIET["pause"]:
        log(f"{why}: the relay waits" if why else "the career runs again")
        QUIET["pause"] = why
    return why


def is_pause(e):
    """The engine's K29 / K47 pause: RuntimeError("career paused: <module>")."""
    return isinstance(e, RuntimeError) and str(e).startswith("career paused")


def exported(r):
    """recompute()'s answer -> True when it exported: True (6.2), or a 6.1 engine's (result, c)."""
    return r is True or (isinstance(r, tuple) and len(r) == 2)


def resend(source):
    changed = False
    for v in UNSENT[:]:
        try:
            source.result(*v)
        except Exception as e:                       # noqa: BLE001 - http.client errors are not OSError
            log(f"resend failed, will retry: {e!r}")
            break
        UNSENT.remove(v)
        changed = True
    if changed:
        save_unsent()


def box_ref(it):
    """The ledger reference of one box item: its id and submit time (a reset queue reuses ids, not times)."""
    return f'box|{it.get("id")}|{it.get("at") or ""}'


def apply_item(it, names, server):
    """One box item -> (status, message); None when the career is paused (K47: nothing was applied)."""
    try:
        op, payload = evo_actions.validate(it.get("action"), it.get("payload"))
        msg = evo_actions.apply_once(evo_career, it.get("steam"), op, payload, names=names, server=server,
                                     ref=box_ref(it), log=log, **({"export": False} if BATCH else {}))
        return "done", msg
    except ValueError as e:
        return "failed", str(e)[:200]
    except Exception as e:                           # noqa: BLE001 - one bad item must not stop the rest
        if is_pause(e):
            return None
        log(f"action {it.get('action')} crashed: {e!r}")
        return "failed", "the career server hit an error; try again"


def verdict(source, it, status, msg):
    log(f"{it.get('action')}: {status} ({msg})")
    try:
        source.result(it.get("id"), status, msg, it.get("at"))
    except Exception as e:                           # noqa: BLE001 - IncompleteRead etc. are not OSError
        log(f"result failed, will retry: {e!r}")
        UNSENT.append((it.get("id"), status, msg, it.get("at")))
        save_unsent()


def hold(source, rest):
    """K47: a pause stopped the round at rest[0]. Roleplay and website kinds are kept (RETRY, saved at once, in
    order); driver kinds get "failed" with the pause answer."""
    keep = [dict(it) for it in rest if evo_actions.is_rp(it.get("action"))]
    if keep:
        RETRY.extend(keep)
        save_retry()
        log(f"career paused: {len(keep)} roleplay item(s) kept for later")
    for it in rest:
        if not evo_actions.is_rp(it.get("action")):
            verdict(source, it, "failed", PAUSED)


def export_round(names, server):
    """2.9: the round's one export, under the lock. -> True when the engine exported; only then is .dirty removed
    (inside the lock, so another writer's mark is never lost). False, None or an error keep the mark: the board or
    refresh_if_stale exports later."""
    dirty = getattr(evo_career, "_dirty_path", None)
    try:
        with evo_career.locked():
            ok = exported(evo_career.recompute(names, server))
            if ok and dirty:
                try:
                    os.remove(dirty())
                except OSError:
                    pass
    except Exception as e:                           # noqa: BLE001 - the items are in the ledger: they count
        log(f"round export failed, exported later: {e!r}")
        return False
    if not ok:
        QUIET["until"] = time.time() + 60
    return ok


def work(source, names, server):
    """Apply what the box queue holds. -> number of items applied.
    2026-12-20 (6.2): nothing while the career is paused; the kept items (RETRY) first, in order; one export for the
    round (see the module docstring)."""
    # -- relay500 --
    if evo_bulk is not None and BATCH and hasattr(source, "pull_bulk"):
        return evo_bulk.work(globals(), source, names, server)
    # -- relay500 --
    resend(source)
    if paused():
        return 0
    n, stopped = 0, False
    try:
        while RETRY:                                 # K47: kept items first, in order; stop at the first pause
            it = RETRY[0]
            got = apply_item(it, names, server)
            if got is None:
                stopped = True
                break
            RETRY.pop(0)
            save_retry()
            if got[0] == "done":
                n += 1
            verdict(source, it, *got)
        items = [] if stopped else source.pull()
        items = [it for it in items if isinstance(it, dict)]    # security review 21/12: a corrupt line never stops a round
        for i, it in enumerate(items):
            got = apply_item(it, names, server)
            if got is None:
                hold(source, items[i:])
                stopped = True
                break
            if got[0] == "done":
                n += 1
            verdict(source, it, *got)
    finally:                                         # also when the pull failed after kept items were applied
        if n and BATCH and not stopped:              # a pause keeps the .dirty mark: the board exports afterwards
            export_round(names, server)
    return n


def drag_pay(source, names, server):
    """Pay drag duel wins. The box says which duels pay ("verified_pay" on /api/drag-verified, its server.py switch):
    on -> only the duels it verified (pay_verified); off -> the public drag board by driver name (pay_board).
    Any failure, a 404 included (20/12: fail closed), pays nothing this run:
    the duels stay on the box and the next run (a minute later) pays them; a duel's sig is never paid twice.
    No source (no relay key): nothing, since without the key the switch cannot be read. -> number of wins paid."""
    if source is None:
        return 0
    if paused():                                     # 6.2 (K47): the duels stay on the box until the pause ends
        return 0
    try:
        reply = source.drag_verified()
    except Exception as e:                           # noqa: BLE001 - http.client errors are not OSError
        log(f"drag pay switch unreadable, no drag pay this run: {e!r}")      # 20/12: a 404 pays nothing too
        return 0
    if not isinstance(reply, dict):
        reply = {}
    if reply.get("verified_pay") is True:
        duels = reply.get("duels")
        return pay_verified(duels if isinstance(duels, list) else [], names, server)
    try:
        duels = source.drag_board()
    except Exception as e:                           # noqa: BLE001
        log(f"drag board fetch failed: {e!r}")
        return 0
    return pay_board(duels if isinstance(duels, list) else [], names, server)


def pay_board(duels, names, server):
    """Public-board duels -> pay by driver name: only when the winner's and the loser's names each map to one
    career (the engine's drag_entries; an engine that takes `result` also checks the winner had that name when the
    duel was raced). -> number of wins paid."""
    if not duels:
        return 0
    try:
        takes_result = "result" in inspect.signature(evo_career.drag_entries).parameters
    except (TypeError, ValueError):
        takes_result = False
    with evo_career.locked():
        c = evo_career.config()
        result = evo_career.compute(evo_career.all_entries(), c, names)
        by_name = {}
        for sid, p in result["people"].items():
            if p["name_ts"]:
                by_name.setdefault(p["driver"].strip().lower(), set()).add(sid)
        known = {e.get("sig") for e in evo_career.read_jsonl(evo_career.LEDGER)}
        if takes_result:
            entries = evo_career.drag_entries(duels, by_name, known, result=result)
        else:
            entries = evo_career.drag_entries(duels, by_name, known)
    if entries:
        evo_career.update([], names=names, server=server, log=log, extra=entries)
    return len(entries)


def pay_verified(duels, names, server):
    """Pay drag duel wins the box verified (both drivers proved their Steam account with their own drag token).
    Both drivers are found by key (private_key of the Steam ID), never by name; the engine's drag_entries then
    applies its own rules (two different careers, caps). -> number of wins paid."""
    if not duels:
        return 0
    with evo_career.locked():
        c = evo_career.config()
        result = evo_career.compute(evo_career.all_entries(), c, names)
        by_key = {evo_career.private_key(sid): sid for sid, p in result["people"].items() if p["name_ts"]}
        known = {e.get("sig") for e in evo_career.read_jsonl(evo_career.LEDGER)}
        entries = []
        for d in duels:
            if not isinstance(d, dict):
                continue
            wk, keys = str(d.get("winner_key") or ""), d.get("keys") if isinstance(d.get("keys"), dict) else {}
            sids = {str(n): by_key.get(str(k)) for n, k in keys.items()}
            if len(keys) != 2 or len(set(map(str, keys.values()))) != 2 or wk not in keys.values() \
                    or not all(sids.values()) or str(d.get("winner") or "") not in sids:
                continue
            entries += evo_career.drag_entries([d], {n.strip().lower(): {s} for n, s in sids.items()},
                                               known | {e["sig"] for e in entries})
    if entries:
        evo_career.update([], names=names, server=server, log=log, extra=entries)
    return len(entries)


def refresh_if_stale(names, server):
    """Export again after an export failed once an action was already written (file held open, disk full), so the
    pages do not stay stale until the next payout. -> True when it re-exported.
    An engine with the "export failed" file (evo_career._dirty_path, 2026-12-16) marks that itself and only writes an
    export that changed, so its file (or a missing export) is the sign; an older engine rewrites both exports on
    every recompute, so there an export older than the journal or the ledger is."""
    dirty = getattr(evo_career, "_dirty_path", None)
    if time.time() < QUIET["until"] or paused():     # 2026-12-20 (6.2): not while paused or just after "not exported"
        return False

    def mtime(path):
        try:
            return os.path.getmtime(path)
        except OSError:
            return None

    def stale():
        src = [t for t in (mtime(evo_career.JOURNAL), mtime(evo_career.LEDGER)) if t is not None]
        out = [mtime(evo_career.EXPORT), mtime(evo_career.PRIVATE)]
        if not src:
            return False
        if dirty:
            return None in out or os.path.exists(dirty())
        return None in out or max(src) > min(out)

    if not stale():
        return False
    with evo_career.locked():
        if not stale():                              # the writer that held the lock exported already
            return False
        ok = exported(evo_career.recompute(names, server))
        if dirty and ok:                             # 6.2 (2.9): only after the export (a degraded engine kept it)
            try:
                os.remove(dirty())
            except OSError:
                pass
    if not ok:
        QUIET["until"] = time.time() + 60            # degraded: one try a minute, not one a round
        log("re-export: the career did not export (degraded), tried again in a minute")
        return False
    log("an export had failed or was missing: exported again")
    return True


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


def push_private(box, key, state):
    """Push evo_private.json when it changed since the last good push."""
    try:
        with open(evo_career.PRIVATE, "rb") as f:
            data = f.read()
    except OSError:
        return False
    h = hashlib.sha256(data).hexdigest()
    if h == state.get("pushed"):
        return False
    # -- relay500 --
    if evo_bulk is not None and evo_bulk.push_wait(state, len(data)) > 0:
        return False                                 # a big file goes less often (some megabytes with 500 drivers)
    began = time.time()
    # -- relay500 --
    tmp = os.path.join(os.environ.get("TEMP", os.path.expanduser("~")), "evo_private.push.json")
    with open(tmp, "wb") as f:
        f.write(data)
    ssh = ["-i", key, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "StrictHostKeyChecking=accept-new"]
    try:
        a = subprocess.run(["scp", "-C"] + ssh + [tmp, f"{box}:{REMOTE}.new"], capture_output=True, timeout=60, creationflags=NO_WINDOW)
        if a.returncode == 0:
            a = subprocess.run(["ssh"] + ssh + [box, f"chmod 600 {REMOTE}.new && mv -f {REMOTE}.new {REMOTE}"],
                               capture_output=True, timeout=60, creationflags=NO_WINDOW)
    finally:
        # relay500: also after a failed or timed-out push, so a big file is not sent again every round
        state["push_at"], state["push_s"] = began, round(time.time() - began, 1)
        try:
            os.remove(tmp)
        except OSError:
            pass
    if a.returncode:
        log(f"private push failed ({a.returncode}): {a.stderr.decode('utf-8', 'replace')[:200]}")
        return False
    state["pushed"] = h
    save_state(state)
    return True


def save_state(state):
    tmp_state = STATE + ".tmp"
    with open(tmp_state, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp_state, STATE)


def single_instance():
    if os.name != "nt":
        return
    ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\ChilledDVS-EVO-Relay")
    if ctypes.windll.kernel32.GetLastError() == 183:      # ERROR_ALREADY_EXISTS
        sys.exit(0)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--box", default="")
    ap.add_argument("--key", default=os.path.join(os.path.expanduser("~"), ".ssh", "id_ed25519"))
    ap.add_argument("--seconds", type=float, default=50)
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    single_instance()
    key = sdc_actions.load_key(KEY_FILE)
    sources = [Remote(SITE, key)] if key else []
    if not key:
        log("no relay key: box actions are off")
    names, server = board_names()
    state = load_state()
    STATE_REF["state"] = state
    restore(state)                                   # unsent verdicts and (6.2) the kept items
    end = time.time() + (0 if a.once else a.seconds)
    try:
        paid = drag_pay(sources[0] if sources else None, names, server)
        if paid:
            log(f"drag pay: {paid} duel win(s)")
    except Exception as e:                           # noqa: BLE001
        log(f"drag pay crashed: {e!r}")
    remote_failed = export_failed = False
    while True:
        for src in sources:
            try:
                work(src, names, server)
            except Exception as e:                   # noqa: BLE001 - one bad round must not end the run
                if not remote_failed:                # once a run is enough in the log
                    log(f"{type(src).__name__} pull failed: {e!r}")
                    remote_failed = True
        try:
            refresh_if_stale(names, server)
        except Exception as e:                       # noqa: BLE001
            if not export_failed:
                log(f"re-export failed: {e!r}")
                export_failed = True
        if a.box:
            try:
                push_private(a.box, a.key, state)
            except Exception as e:                   # noqa: BLE001
                log(f"private push crashed: {e!r}")
        if time.time() + ROUND > end:
            break
        time.sleep(ROUND)
    if UNSENT or "unsent" in state:                  # also rewrite it once everything was delivered
        save_unsent()
    if RETRY or "retry" in state:                    # 6.2: the kept items, once more at the end of the run
        save_retry()


if __name__ == "__main__":
    main(sys.argv[1:])
