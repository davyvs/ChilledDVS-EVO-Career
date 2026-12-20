"""SDC Underground: a signed-in driver's own actions from the browser (/sdc/me), 2026-11-30.

Flow (step C of "SDCU in the browser"):
  box   : the page POSTs /api/sdc-action -> Queue (a JSON file next to the pushed exports, outside the web root).
  home  : deploy/sdc-live-push.py calls Relay.once() every 5 s: pulls queued items from the box
          (/api/sdc-actions/pull, shared key), INSERTs them into game.db admin_ops as web_* ops, reads the
          server tick's verdict back, and POSTs it to /api/sdc-actions/result. The server Lua (main.lua
          admin_apply) enforces every rule; nothing here touches cash, cars or contracts.
  home server (no SDC_LEADERBOARD_FILE): the page writes admin_ops directly, no queue.

Steam IDs travel only box <-> home over the keyed relay; /api/sdc-actions/mine never returns them."""
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request

OPS = {"pay_fines": "web_pay_fines", "bank": "web_bank", "sell": "web_sell",
       "contract": "web_contract", "sms_clear": "web_sms_clear"}
LABELS = {"pay_fines": "Pay fines", "bank": "Bank", "sell": "Sell car", "contract": "Sign sponsor", "sms_clear": "Clear inbox"}
_ID = re.compile(r"^[A-Za-z0-9_\-\.]{1,80}$")
_STEAM = re.compile(r"^7656119\d{10}$")
MAX_OPEN_PER_PLAYER = 1      # one action in flight per driver
MAX_PER_DAY = 40
SENT_TIMEOUT = 180           # relay never answered: fail the item so the driver can retry
LATE_VERDICT = 600           # s after "sent": a timed-out item still holds the one-open slot and still takes the real verdict
TIMED_OUT_TEXT = "No answer from the career server yet: it may still go through, check again in a few minutes"
KEEP = 400                   # items kept in the queue file


def validate(action, params):
    """(op, payload) for the server Lua, or raise ValueError with a message the page can show."""
    if action not in OPS:
        raise ValueError("unknown action")
    params = params if isinstance(params, dict) else {}
    if action == "bank":
        mode = params.get("mode")
        if mode not in ("deposit", "withdraw"):
            raise ValueError("mode must be deposit or withdraw")
        try:
            value = int(params.get("value"))
        except (TypeError, ValueError):
            raise ValueError("amount must be a whole number")
        if not 1 <= value <= 1_000_000_000:
            raise ValueError("amount must be 1 - 1,000,000,000 CR")
        return OPS[action], {"mode": mode, "value": value}
    if action == "sell":
        model = str(params.get("model") or "")
        if not _ID.match(model):
            raise ValueError("pick a car")
        return OPS[action], {"model": model}
    if action == "contract":
        cid = str(params.get("id") or "")
        if not _ID.match(cid):
            raise ValueError("pick a sponsor")
        return OPS[action], {"id": cid}
    return OPS[action], {}


def describe(action, payload):
    if action == "bank":
        return f'{payload.get("mode", "")} {int(payload.get("value") or 0):,} CR'
    if action == "sell":
        return f'sell {payload.get("model", "")}'
    if action == "contract":
        return f'sign {payload.get("id", "")}'
    return LABELS.get(action, action)


def _public(item):
    """What the driver (and the page) may see: no steam id."""
    return {k: item.get(k) for k in ("id", "action", "label", "status", "result", "at", "done_at")}


def _open(item, now):
    """Still holds the driver's one-open slot: queued, sent, or timed out by us less than LATE_VERDICT s after it
    was sent (the relay may still apply it; a retry then could pay twice)."""
    if item.get("status") in ("queued", "sent"):
        return True
    return bool(item.get("timed_out")) and item.get("status") == "failed" and \
        now - float(item.get("sent_at") or item.get("done_at") or 0) < LATE_VERDICT


class Queue:
    """Box-side queue file. Every method is atomic under a process lock and a tmp+replace write."""

    def __init__(self, path, validate_fn=None, describe_fn=None):
        self.path = str(path)
        self.lock = threading.Lock()
        self.validate = validate_fn or validate          # 2026-12-15: evo_actions.py reuses this queue
        self.describe = describe_fn or describe

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return data
        except (OSError, ValueError):
            pass
        return {"next_id": 1, "items": []}

    def _save(self, data):
        data["items"] = data["items"][-KEEP:]
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def submit(self, steam, action, params, now=None):
        """-> public item, or raise ValueError."""
        if not _STEAM.match(str(steam or "")):
            raise ValueError("not signed in")
        op, payload = self.validate(action, params)
        now = now or time.time()
        with self.lock:
            data = self._load()
            mine = [i for i in data["items"] if i.get("steam") == steam]
            if sum(1 for i in mine if _open(i, now)) >= MAX_OPEN_PER_PLAYER:
                raise ValueError("one action at a time: wait for the previous one to finish")
            if sum(1 for i in mine if now - float(i.get("at") or 0) < 86400) >= MAX_PER_DAY:
                raise ValueError("daily action limit reached")
            item = {"id": int(data["next_id"]), "steam": steam, "action": action, "op": op, "payload": payload,
                    "label": self.describe(action, payload), "status": "queued", "result": "", "at": int(now), "done_at": None}
            data["next_id"] = item["id"] + 1
            data["items"].append(item)
            self._save(data)
            return _public(item)

    def mine(self, steam, limit=10):
        with self.lock:
            items = [i for i in self._load()["items"] if i.get("steam") == steam]
        return [_public(i) for i in items[-limit:]][::-1]

    def pull(self, now=None):
        """Relay side: hand out queued items (with steam ids) and mark them sent; time out stale ones."""
        now = now or time.time()
        with self.lock:
            data = self._load()
            out = []
            for i in data["items"]:
                if i.get("status") == "queued":
                    i["status"], i["sent_at"] = "sent", int(now)
                    out.append({k: i.get(k) for k in ("id", "steam", "op", "payload", "action", "at")})
                elif i.get("status") == "sent" and now - float(i.get("sent_at") or now) > SENT_TIMEOUT:
                    # 2026-12-16 (web-security-2): the relay may have applied it and only lost the verdict. Fail it for the
                    # page, but keep it open to the real verdict (result() below) and keep the driver's slot for a while.
                    i["status"], i["result"], i["done_at"], i["timed_out"] = "failed", TIMED_OUT_TEXT, int(now), True
            if out or any(i.get("status") == "failed" and i.get("done_at") == int(now) for i in data["items"]):
                self._save(data)
            return out

    def result(self, item_id, status, result, now=None, at=None):
        """The relay's verdict. Also lands on an item this queue timed out itself (the real verdict wins over
        "no answer"). `at` (the item's submit time, sent back by newer relays) must match when given, so a stale
        verdict can never close a different item that got the same id after a queue reset."""
        if status not in ("done", "failed"):
            raise ValueError("status must be done or failed")
        with self.lock:
            data = self._load()
            for i in data["items"]:
                if i.get("id") != int(item_id):
                    continue
                if at not in (None, "") and str(i.get("at")) != str(at):
                    continue
                if i.get("status") in ("queued", "sent") or (i.get("status") == "failed" and i.get("timed_out")):
                    i["status"], i["result"], i["done_at"] = status, str(result or "")[:300], int(now or time.time())
                    i.pop("timed_out", None)
                    self._save(data)
                    return True
        return False


# ── home side: the real write path (admin_ops), used directly by the home server and by the relay ──
def home_submit(db, steam, action, params, requested_by=None):
    """INSERT one web_* op; returns the admin_ops row id. ValueError on bad input or unknown player."""
    if not _STEAM.match(str(steam or "")):
        raise ValueError("not signed in")
    op, payload = validate(action, params)
    con = sqlite3.connect(db, timeout=8)
    try:
        if not con.execute("SELECT 1 FROM players WHERE steam_id=?", (steam,)).fetchone():
            raise ValueError("no career on this Steam account yet")
        if con.execute("SELECT 1 FROM admin_ops WHERE player_id=? AND requested_by LIKE 'web:%' AND status='pending'",
                       (steam,)).fetchone():
            raise ValueError("one action at a time: wait for the previous one to finish")
        cur = con.execute("INSERT INTO admin_ops(player_id, op, payload, requested_by, created_utc, status) VALUES(?,?,?,?,?,'pending')",
                          (steam, op, json.dumps(payload), (requested_by or "web:" + steam)[:80], int(time.time())))
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def home_status(db, ids):
    """{admin_ops id: (status, result)} for the given ids."""
    ids = [int(i) for i in ids]
    if not ids:
        return {}
    con = sqlite3.connect("file:%s?mode=ro" % str(db).replace("\\", "/"), uri=True, timeout=8)
    try:
        rows = con.execute("SELECT id,status,result FROM admin_ops WHERE id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall()
    finally:
        con.close()
    return {r[0]: (r[1], r[2] or "") for r in rows}


def home_mine(db, steam, limit=10):
    """The home page's own list: web ops for this steam id, newest first, no steam id in the output."""
    con = sqlite3.connect("file:%s?mode=ro" % str(db).replace("\\", "/"), uri=True, timeout=8)
    try:
        rows = con.execute("SELECT id,op,payload,status,result,created_utc,applied_utc FROM admin_ops "
                           "WHERE player_id=? AND requested_by LIKE 'web:%' ORDER BY id DESC LIMIT ?", (steam, limit)).fetchall()
    finally:
        con.close()
    back = {v: k for k, v in OPS.items()}
    out = []
    for r in rows:
        action = back.get(r[1], r[1])
        try:
            payload = json.loads(r[2] or "{}")
        except ValueError:
            payload = {}
        out.append({"id": r[0], "action": action, "label": describe(action, payload if isinstance(payload, dict) else {}),
                    "status": "queued" if r[3] == "pending" else r[3], "result": r[4] or "", "at": r[5], "done_at": r[6]})
    return out


def load_key(path, create=False):
    """Shared relay key (32 url-safe bytes). Home creates it; the sync pushes it; the box only reads it."""
    try:
        with open(path, encoding="ascii") as f:
            k = f.read().strip()
        if len(k) >= 32:
            return k
    except (OSError, ValueError):
        pass
    if not create:
        return ""
    k = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(k)
    return k


class Relay:
    """Home side: box queue -> admin_ops -> verdict back to the box. State (box id -> admin id) in a small file."""

    def __init__(self, db, base_url, key, state_path, log=print, sync_trigger=None):
        self.db, self.base, self.key, self.state_path, self.log = db, base_url.rstrip("/"), key, state_path, log
        self.sync_trigger = sync_trigger      # callable: refresh the pushed exports after a done op
        self.state = self._load_state()
        self.last_sync = 0.0

    def _load_state(self):
        try:
            with open(self.state_path, encoding="utf-8") as f:
                st = json.load(f)
            return st if isinstance(st, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.state_path)

    def _call(self, path, body=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode("utf-8") if body is not None else None,
                                     headers={"X-SDC-Relay": self.key, "Content-Type": "application/json",
                                              "User-Agent": "ChilledDVS-home-relay"}, method="POST" if body is not None else "GET")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read(200_000).decode("utf-8"))

    def once(self):
        """One relay round. Never raises: the live-push loop must keep running."""
        try:
            pulled = self._call("/api/sdc-actions/pull").get("items") or []
        except (OSError, ValueError) as e:
            self.log(f"relay pull failed: {e!r}")
            return
        for it in pulled:
            try:
                admin_id = home_submit(self.db, it.get("steam"), it.get("action"), it.get("payload"),
                                       requested_by="web:" + str(it.get("steam") or "")[-17:])
                self.state[str(it["id"])] = {"admin": admin_id, "at": time.time()}
            except (ValueError, sqlite3.Error) as e:
                try:
                    self._call("/api/sdc-actions/result", {"id": it.get("id"), "status": "failed", "result": str(e)[:200]})
                except (OSError, ValueError) as e2:
                    self.log(f"relay result failed: {e2!r}")
        if pulled:
            self._save_state()
        if not self.state:
            return
        try:
            verdicts = home_status(self.db, [v["admin"] for v in self.state.values()])
        except sqlite3.Error as e:
            self.log(f"relay status failed: {e!r}")
            return
        finished = False
        for box_id, v in list(self.state.items()):
            st = verdicts.get(v["admin"])
            if st and st[0] in ("done", "failed"):
                try:
                    self._call("/api/sdc-actions/result", {"id": int(box_id), "status": st[0], "result": st[1]})
                    del self.state[box_id]
                    finished = finished or st[0] == "done"
                except (OSError, ValueError) as e:
                    self.log(f"relay result failed: {e!r}")
            elif time.time() - float(v.get("at") or 0) > 600:
                del self.state[box_id]          # the box has timed it out by now
        self._save_state()
        if finished and self.sync_trigger and time.time() - self.last_sync > 30:
            self.last_sync = time.time()
            try:
                self.sync_trigger()
            except Exception as e:              # noqa: BLE001 - a failed refresh only delays the new numbers
                self.log(f"sync trigger failed: {e!r}")
