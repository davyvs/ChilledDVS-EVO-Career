"""EVO action path for 500 drivers (2026-12-21). Used by both ends; stdlib only, no player texts of its own.

Website (box): queue_class() = evo_actions' queue, same file format, with
  * the file kept in memory (read again when somebody else changed it) and each item's JSON kept, so a submit does not
    parse and write megabytes; one owner index for the drivers' own lists;
  * bulk(): the minute's hand-over is one write. A driver's new map cells, cars, teleports and car pieces go into his
    item of that kind while it still waits (never past a later action of his, never into an item the relay has seen);
  * pull(holding=...): the relay names what it still holds; every other item it was handed before is handed out again (an
    answer lost on the way, a relay killed in the middle). The ledger's "ref" makes a second hand-out harmless;
  * results(): many verdicts, one write. A waiting item is never trimmed; each driver's newest finished items stay for
    KEEP_S whatever the others send, so the app reads its verdict.
Home: work() = one relay round on such a queue: the career is folded once per wave instead of once per item.

A wave (apply_waves): one lock, one read, one fold, many items through evo_actions.apply_once on that one fold, one
append to the ledger. An item joins only when nothing it looks at was changed by an item before it (footprint()); else it
waits for the next wave, and so does everything after it that touches the same: per driver, and between drivers for bets,
crews and challenges, the order stays. What footprint() leaves out is money that comes IN from others (a convoy bonus, a
bet stake back), so a driver action refused on a fold that others already added to is asked once more on a fresh one.
"""
import contextlib
import json
import os
import threading
import time

BULK_MERGE = {"rp_cells": ("cells", "RP_CELLS_MAX"), "rp_cars": ("cars", "RP_CARS_MAX"), "rp_tp": ("tps", "RP_TP_MAX"),
              "rp_car_use": ("pieces", "CAR_PIECES_MAX")}
MERGE_AGE_S = 86400          # an item older than this takes nothing new (one too old row would refuse the whole item)
KEEP_DRIVER = 10             # newest finished items per driver, and as many of the website's own, kept ...
KEEP_S = 1800                # ... this long (on top of the queue's old total numbers)
OLD_PULL_BYTES = 150_000     # a relay from before this reads 200,000 bytes of an answer
PULL_BYTES = 2_000_000
PULL_MAX = 4000
AGAIN_RP_S = 2 * 86400       # a roleplay / website item whose answer was lost is handed out again this long
RESULTS_MAX = 500            # verdicts in one request
LOCK_TRIES = 3
STALE_S = 540                # a driver's own action held here this long is not applied any more: his slot on the site is
#                              free again after LATE_VERDICT (600 s), so he may have made the same one a second time


# ── website: the queue ──
def queue_class(base, E, S):
    """base = evo_actions' EvoQueue, E = evo_actions, S = sdc_actions."""

    class BulkQueue(base):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._mem, self._sig = None, None        # the file's content and the file it belongs to
            self._unsaved = False                    # memory is ahead of the file (bulk)
            self._enc, self._enc_days = {}, {}       # id -> (state, JSON) of the items; owner -> (state, JSON) of the days
            self._own = (None, 0, {})                # (items list, its length, owner -> items)
            self._tls = threading.local()

        # -- file --
        def _stat(self):
            try:
                st = os.stat(self.path)
                return st.st_mtime_ns, st.st_size, st.st_ino
            except OSError:
                return None

        def _load(self):
            sig = self._stat()
            if self._mem is not None and (self._unsaved or sig == self._sig):
                return self._mem
            if sig is not None:                      # there is a file: unreadable for a moment is not "empty"
                with open(self.path, encoding="utf-8"):
                    pass
            data = super()._load()
            data["items"] = [i for i in data["items"] if isinstance(i, dict)]
            self._mem, self._sig, self._enc, self._enc_days = data, sig, {}, {}
            return data

        def _save(self, data):
            try:
                data["items"] = self._trim(data.get("items") or [])
                text = self._dump(data)
                tmp = self.path + ".tmp"
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(tmp, self.path)
            except Exception:
                if not self._unsaved:                # the caller answers "unavailable": forget the change too
                    self._mem = None
                raise
            self._mem, self._sig, self._unsaved = data, self._stat(), False

        def _dump(self, data):
            enc, parts = {}, []
            for i in data["items"]:
                state = (i.get("status"), i.get("done_at"), i.get("sent_at"), i.get("timed_out"), i.get("result"))
                old = self._enc.get(id(i))
                if old is None or old[0] != state or old[2] is not i:
                    old = (state, json.dumps(i, ensure_ascii=False), i)
                enc[id(i)] = old
                parts.append(old[1])
            self._enc = enc
            out = []
            for k, v in data.items():
                if k == "items":
                    text = "[" + ", ".join(parts) + "]"
                elif k == "days" and isinstance(v, dict):
                    text = self._dump_days(v)
                else:
                    text = json.dumps(v, ensure_ascii=False)
                out.append(json.dumps(k, ensure_ascii=False) + ": " + text)
            return "{" + ", ".join(out) + "}"

        def _dump_days(self, days):
            enc, parts = {}, []
            for o, rows in days.items():
                old = self._enc_days.get(o)
                if old is None or old[0] is not rows:      # _day_note makes a new dict for a driver it changes
                    old = (rows, json.dumps(str(o)) + ": " + json.dumps(rows))
                enc[o] = old
                parts.append(old[1])
            self._enc_days = enc
            return "{" + ", ".join(parts) + "}"

        def _trim(self, items):
            now = time.time()
            other = rp = 0
            per, keep = {}, []
            for i in reversed(items):                # the newest first
                rpk = E.is_rp(i.get("action"))
                if rpk:
                    rp += 1
                    ok = rp <= E.RP_KEEP
                else:
                    other += 1
                    ok = other <= S.KEEP
                k = (str(i.get("steam")), bool(i.get("sys")))
                per[k] = per.get(k, 0) + 1
                if ok or self._waiting(i, now) or (per[k] <= KEEP_DRIVER and now - E_num(i.get("done_at")) < KEEP_S):
                    keep.append(i)
            keep.reverse()
            return keep

        @staticmethod
        def _lost(i, now):
            """Handed out, no verdict yet: may be handed out again when the relay does not hold it. A driver's own career
            action only while it still holds his one-open slot: after that he may have made a new one."""
            if i.get("status") == "sent":
                return True
            if i.get("status") != "failed" or not i.get("timed_out"):
                return False
            if E.is_rp(i.get("action")):
                return now - E_num(i.get("at")) < AGAIN_RP_S
            return now - E_num(i.get("sent_at") or i.get("done_at")) < S.LATE_VERDICT

        def _waiting(self, i, now):
            return i.get("status") == "queued" or self._lost(i, now)

        def _of(self, data, owner):
            """The driver's items, oldest first."""
            items = data["items"]
            if self._own[0] is not items or self._own[1] != len(items):
                idx, memo = {}, {}
                for i in items:
                    who = str(i.get("steam"))
                    if who not in memo:
                        memo[who] = E.owner_of(who)
                    idx.setdefault(memo[who], []).append(i)
                self._own = (items, len(items), idx)
            return self._own[2].get(owner) or []

        def mine_owner(self, owner, limit=10):
            with self.lock:
                items = self._of(self._load(), owner) if owner else []
                return [S._public(i) for i in items if not i.get("sys") or i.get("action") in E.LISTED_SYSTEM][-limit:][::-1]

        def save_now(self):
            """The site is stopping: write what only the memory holds (a hand-over in the middle). -> written?"""
            if not self.lock.acquire(timeout=5):
                return False
            try:
                if not self._unsaved:
                    return False
                self._save(self._mem)
                return True
            finally:
                self.lock.release()

        # -- the website's own items --
        @contextlib.contextmanager
        def bulk(self):
            """This thread's submit_system calls inside: merged, and written once at the end. Anybody else's save in
            between writes them too. A failed write keeps them in memory for the next one."""
            self._tls.on = True
            try:
                yield self
            finally:
                self._tls.on = False
                with self.lock:
                    if self._unsaved:
                        self._save(self._mem)

        def submit_system(self, who, action, params, now=None):
            if not getattr(self._tls, "on", False):
                return super().submit_system(who, action, params, now)
            who = str(who or "")
            owner = E.owner_of(who) if who.startswith(E.APP_PREFIX) else ""
            if not owner:
                raise ValueError("bad key")
            if action not in E.SYSTEM_ACTIONS:
                raise ValueError("unknown action")
            op, payload = E.validate(action, params)
            now = now or time.time()
            with self.lock:
                data = self._load()
                mine = self._of(data, owner)
                item = self._merge(mine, action, payload, now)
                if item is None:
                    item = {"id": int(data["next_id"]), "steam": who, "action": action, "op": op, "payload": payload,
                            "label": E.describe(action, payload), "status": "queued", "result": "", "at": int(now),
                            "done_at": None, "sys": True}
                    data["next_id"] = item["id"] + 1
                    data["items"].append(item)
                    if mine:
                        mine.append(item)
                    else:
                        self._own[2][owner] = [item]
                    self._own = (data["items"], len(data["items"]), self._own[2])
                self._unsaved = True
                return S._public(item)

        def _merge(self, mine, action, payload, now):
            """The driver's waiting item of this kind with `payload` added, else None."""
            if action not in BULK_MERGE:
                return None
            key, most = BULK_MERGE[action]
            for i in reversed(mine):
                if not i.get("sys") or i.get("action") not in BULK_MERGE:
                    return None                      # an action of his own after it: the order stays
                if i.get("action") != action:
                    continue
                if i.get("status") != "queued" or now - E_num(i.get("at")) > MERGE_AGE_S:
                    return None
                have = (i.get("payload") or {}).get(key) or []
                old = set(have) if action in ("rp_cells", "rp_cars") else have
                add = [v for v in payload[key] if v not in old]
                if len(have) + len(add) > getattr(E, most):
                    return None
                _op, i["payload"] = E.validate(action, {key: have + add})
                i["label"] = E.describe(action, i["payload"])
                self._enc.pop(id(i), None)
                return i
            return None

        # -- relay --
        def pull(self, now=None, holding=None, limit=PULL_MAX, max_bytes=None):
            """What waits, oldest first, at most limit items / max_bytes; the rest comes with the next pull. holding
            (a relay from 21/12 on): [[id, at], ...] it still has; anything else it was handed is handed out again."""
            now = now or time.time()
            room = max_bytes or (OLD_PULL_BYTES if holding is None else PULL_BYTES)
            held = {(str(h[0]), str(h[1])) for h in holding or [] if isinstance(h, (list, tuple)) and len(h) == 2}
            with self.lock:
                data, out, changed = self._load(), [], False
                for i in data["items"]:
                    if i.get("status") == "sent" and now - E_num(i.get("sent_at") or now) > S.SENT_TIMEOUT:
                        i.update(status="failed", result=S.TIMED_OUT_TEXT, done_at=int(now), timed_out=True)
                        changed = True
                    if room <= 0 or len(out) >= limit:
                        continue
                    if i.get("status") != "queued" and (holding is None or not self._lost(i, now)
                                                        or (str(i.get("id")), str(i.get("at"))) in held):
                        continue
                    row = {k: i.get(k) for k in ("id", "steam", "op", "payload", "action", "at")}
                    room -= len(json.dumps(row, ensure_ascii=False).encode("utf-8")) + 2
                    if room <= 0 and out:            # one item always goes, however big it is
                        continue
                    i.update(status="sent", sent_at=int(now), result="", done_at=None)
                    i.pop("timed_out", None)
                    out.append(row)
                if out or changed:
                    self._save(data)
                return json.loads(json.dumps(out))   # never the queue's own payload objects

        def results(self, rows, now=None):
            """[[id, status, result, at], ...] -> how many landed. A row out of shape is skipped."""
            now, n = int(now or time.time()), 0
            with self.lock:
                data, by = self._load(), {}
                for i in data["items"]:
                    by.setdefault(i.get("id"), []).append(i)
                for r in rows:
                    if not isinstance(r, (list, tuple)) or len(r) != 4 or r[1] not in ("done", "failed") \
                            or not isinstance(r[0], int):
                        continue
                    for i in by.get(r[0], ()):
                        if r[3] not in (None, "") and str(i.get("at")) != str(r[3]):
                            continue
                        if i.get("status") in ("queued", "sent") or (i.get("status") == "failed" and i.get("timed_out")):
                            i.update(status=r[1], result=str(r[2] or "")[:300], done_at=now)
                            i.pop("timed_out", None)
                            if i.get("sys"):         # applied or refused for good: its cells are no longer needed
                                i["payload"] = {}
                                self._enc.pop(id(i), None)
                            n += 1
                            break
                if n:
                    self._save(data)
            return n

        def result(self, item_id, status, result, now=None, at=None):
            if status not in ("done", "failed"):
                raise ValueError("status must be done or failed")
            return self.results([(int(item_id), status, result, at)], now) == 1

    return BulkQueue


def E_num(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


# ── home: waves ──
class LockBusy(Exception):
    """The career lock (or the ledger) was not free: nothing is lost, the items are kept for the next round."""


OWN_ONLY = ("buy_car", "starter_car", "sell_car", "buy_title", "set_title", "plate", "rent_car", "fake_plate", "impound_release",
            "sponsor_sign", "sponsor_quit", "prog_show", "rp_fine", "rp_fuel", "rp_course", "rp_job")


def footprint(E, it, owner):
    """-> (what the career reads to decide this item, what the item changes), as sets."""
    a, p = it.get("action"), it.get("payload") if isinstance(it.get("payload"), dict) else {}
    own, me = {(owner, "own")}, lambda k: (owner, k)
    if a == "rp_tp":
        return {me("tp")}, {me("tp")}
    if a in ("rp_cells", "rp_cars", "ch_att"):       # the driver's own cells / cars / attendance decide; they may pay
        return {me(a)}, {me(a)} | own
    if a == "rp_car_use":
        return {me(a)}, {me(a)} | own
    if a == "rp_job" and p.get("group"):             # a convoy: the answer counts the others with that code
        both = own | {("convoy", "".join(str(p.get("group")).split()).upper())}
        return both, both
    if a in OWN_ONLY:
        return own, own
    if a in ("ch_rsvp", "ch_prefs"):
        return own | {"between"}, own | {me("ch_att")}
    if a in ("rp_bust", "rp_plate"):                 # the officer and the target
        both = own | {(str(p.get("target_pk") or ""), "own")}
        return both, both
    both = own | {"between"}                         # bets, backs, clubs, crews, challenges: one a wave
    return both, both


class _Fold:
    """The engine as apply_once sees it inside one wave: one fold for all, entries collected instead of written."""

    def __init__(self, ec, E, names, now):
        self.ec, self.E, self.names, self.now = ec, E, names, now
        self.LEDGER, self._SEEN = ec.LEDGER, None
        self.entries, self.new, self.result, self.keys = ec.all_entries(), [], None, {}
        self.by_ref, self.by_cid, self.offers = {}, {}, []
        for e in self.entries:
            self._note(e)
        self.look, self.broken = (), None

    def __getattr__(self, name):                     # anything else apply_once may ask of the engine
        if name.startswith("__") or name == "ec":
            raise AttributeError(name)
        return getattr(self.ec, name)

    def _note(self, e):
        if e.get("ref"):
            self.by_ref.setdefault(e["ref"], e)
        if e.get("cid"):
            self.by_cid.setdefault(str(e["cid"]), []).append(e)
        if e.get("type") == "bet_offer":
            self.offers.append(e)

    def item(self, it, ref):
        """The few entries apply_once looks for with this item (its ref, its cid, today's bet offers)."""
        p = it.get("payload") if isinstance(it.get("payload"), dict) else {}
        hit = self.by_ref.get(ref)
        self.look = ([hit] if hit else []) + self.by_cid.get(str(p.get("cid") or ""), []) \
            + (self.offers if it.get("action") == "bet_offer" else [])

    # what apply_once uses of the engine
    @contextlib.contextmanager
    def locked(self):
        yield

    def all_entries(self):
        return self.look

    def config(self):
        if self.result is None:
            self.c = self.ec.config()
        return self.c

    def compute(self, _entries, c, _names=None, _now=None):
        if self.broken is not None:                  # the same fold breaks the same way: not once more per item
            raise self.broken
        if self.result is None:
            try:
                self.result = self.ec.compute(self.entries, c, self.names, self.now)
            except Exception as e:                   # noqa: BLE001
                self.broken = e
                raise
        return self.result

    def private_key(self, sid):
        k = self.keys.get(sid)
        if k is None:
            k = self.keys[sid] = getattr(self.ec, "private_key", self.E.private_key)(sid)
        return k

    def check_action(self, result, c, sid, action, params, now=None):
        entry, msg = self.ec.check_action(result, c, sid, action, params, now)
        if isinstance(entry.get("seq"), int):        # the next entry of this fold comes after this one
            result["max_seq"] = max(result.get("max_seq") or 0, entry["seq"])
        result["max_ledger_ts"] = max(result.get("max_ledger_ts") or "", str(entry.get("ts") or ""))
        return entry, msg

    def append_jsonl(self, _path, entries):
        self.new.extend(entries)
        for e in entries:
            self._note(e)

    def recompute(self, *_a, **_k):
        raise RuntimeError("no export inside a wave")

    def _dirty_path(self):
        return os.devnull                            # the wave writes the real mark once


@contextlib.contextmanager
def _locked(ec):
    for n in range(LOCK_TRIES):                      # each try waits ~10 s itself
        try:
            cm = ec.locked()
            cm.__enter__()
            break
        except OSError as e:
            if n == LOCK_TRIES - 1:
                raise LockBusy(repr(e))
    try:
        yield
    finally:
        cm.__exit__(None, None, None)


def apply_waves(ec, E, items, names, server, log=None, now=None):
    """Apply box items in waves -> yields (rows, left) after each wave: rows = [(item, "done" | "failed", message)] that
    are final and already on disk, left = the items not judged yet, in order. When the career pauses, the last left is
    not empty. LockBusy: nothing of that wave was written (or its lines are found by ref next time)."""
    left, asked = list(items), set()
    while left:
        rows, later, paused = [], [], False
        dirty, wrote = set(), set()                  # what this wave's items (or the ones put off) touch; who wrote
        with _locked(ec):
            fold = _Fold(ec, E, names, now)
            for n, it in enumerate(left):
                owner = E.owner_of(it.get("steam"))
                reads, writes = footprint(E, it, owner)
                if not dirty.isdisjoint(reads):
                    later.append(it)
                    dirty |= reads | writes
                    continue
                before = len(fold.new)
                ref = f'box|{it.get("id")}|{it.get("at") or ""}'
                fold.item(it, ref)
                if ref not in fold.by_ref and it.get("action") not in E.SYSTEM_ACTIONS and not E.is_rp(it.get("action")) \
                        and it.get("got") and (now or time.time()) - E_num(it["got"]) > STALE_S:
                    rows.append((it, "failed", E.PAUSED))
                    continue
                try:
                    op, payload = E.validate(it.get("action"), it.get("payload"))
                    msg = E.apply_once(fold, it.get("steam"), op, payload, names=names, server=server, ref=ref, now=now,
                                       log=log, export=False)
                    rows.append((it, "done", msg))
                except ValueError as e:
                    if it.get("action") not in E.SYSTEM_ACTIONS and wrote - {owner} and id(it) not in asked:
                        asked.add(id(it))            # others changed something since the fold: ask again on a new one
                        later.append(it)
                        dirty |= reads | writes
                        continue
                    rows.append((it, "failed", str(e)[:200]))
                except Exception as e:               # noqa: BLE001 - one bad item must not stop the rest
                    if isinstance(e, RuntimeError) and str(e).startswith("career paused"):
                        later, paused = later + left[n:], True
                        break
                    if log:
                        log(f"action {it.get('action')} crashed: {e!r}")
                    rows.append((it, "failed", "the career server hit an error; try again"))
                if len(fold.new) > before:
                    dirty |= writes
                    wrote.add(owner)
            if fold.new:
                try:
                    E._mark_dirty(ec)
                    ec.append_jsonl(ec.LEDGER, fold.new, sync=True)
                except OSError as e:
                    raise LockBusy(repr(e))
                seen = getattr(ec, "_SEEN", None)
                if seen is not None:
                    seen.update(e["sig"] for e in fold.new)
        order = {id(i): k for k, i in enumerate(left)}
        left = sorted(later, key=lambda i: order[id(i)])
        yield rows, left
        if paused:
            return


# ── home: one relay round ──
def work(R, source, names, server):
    """evo-relay.work() for a source with pull_bulk(holding) and results(rows). R = the relay's own names (its globals:
    UNSENT, RETRY, STATE_REF, save_state, paused, export_round, ...). -> number of items applied.
    Whatever was pulled is in RETRY (on disk) until its verdict is in UNSENT (on disk), so a run killed anywhere loses
    nothing; the box hands out again what is in neither."""
    E, ec, unsent, retry = R["evo_actions"], R["evo_career"], R["UNSENT"], R["RETRY"]

    def save():
        state = R["STATE_REF"]["state"]
        if state is None:
            return
        for key, rows in (("unsent", [list(v) for v in unsent]), ("retry", [dict(i) for i in retry])):
            if rows:
                state[key] = rows
            else:
                state.pop(key, None)
        try:
            R["save_state"](state)
        except OSError as e:
            R["log"](f"state save failed: {e!r}")

    away = []

    def send():
        if away:                                     # not a new 30 s wait after every wave
            return
        try:
            while unsent:
                rows = unsent[:RESULTS_MAX]
                source.results(rows)
                del unsent[:len(rows)]
        except Exception as e:                       # noqa: BLE001 - http.client errors are not OSError
            away.append(1)
            R["log"](f"{len(unsent)} verdict(s) not delivered, will retry: {e!r}")

    if unsent:
        send()
        save()
    if R["paused"]():
        return 0
    lost = None
    if len(retry) < PULL_MAX:
        try:
            have = {(str(v[0]), str(v[3])) for v in unsent} | {(str(i.get("id")), str(i.get("at"))) for i in retry}
            asked = round(time.time(), 1)
            got = source.pull_bulk([[i, at] for i, at in sorted(have)])
            retry.extend(dict(i, action=str(i.get("action") or ""), got=asked) for i in got
                         if isinstance(i, dict) and (str(i.get("id")), str(i.get("at"))) not in have)
        except Exception as e:                       # noqa: BLE001 - what is kept is applied all the same
            lost = e
    done = 0
    if retry:
        save()
        left = list(retry)
        try:
            for rows, left in apply_waves(ec, E, retry, names, server, log=R["log"]):
                done += sum(1 for r in rows if r[1] == "done")
                site = [r for r in rows if r[0].get("action") in E.SYSTEM_ACTIONS]
                if site:
                    R["log"](f"website items: {sum(1 for r in site if r[1] == 'done')} done, "
                             f"{sum(1 for r in site if r[1] != 'done')} refused")
                for it, status, msg in rows:
                    if it.get("action") not in E.SYSTEM_ACTIONS:
                        R["log"](f"{it.get('action')}: {status} ({msg})")
                    unsent.append((it.get("id"), status, msg, it.get("at")))
                retry[:] = left
                save()
                send()
                save()
        except LockBusy as e:
            R["log"](f"the career was busy, {len(retry)} item(s) wait for the next round: {e}")
        else:
            if left:                                 # paused: roleplay and website kinds wait, a driver hears it
                R["log"](f"career paused: {sum(1 for i in left if E.is_rp(i.get('action')))} roleplay item(s) kept for later")
                unsent.extend((i.get("id"), "failed", R["PAUSED"], i.get("at")) for i in left if not E.is_rp(i.get("action")))
                retry[:] = [i for i in left if E.is_rp(i.get("action"))]
                send()
                save()
                if lost is not None:
                    raise lost
                return done
    if done and time.time() >= R["QUIET"]["until"]:  # else the engine's .dirty mark keeps it for refresh_if_stale
        t = time.perf_counter()
        if R["export_round"](names, server):
            took = time.perf_counter() - t
            R["QUIET"]["until"] = time.time() + (min(30.0, 3 * took) if took > 1 else 0)
    if lost is not None:
        raise lost
    return done


def push_wait(state, size, now=None):
    """Seconds until evo_private.json may be pushed again: at once while it is small and quick, else four times the last
    push's own time and 3 s a megabyte (a minute at most), so a big file is not on the line all the time."""
    now = time.time() if now is None else now
    at, took = E_num(state.get("push_at")), E_num(state.get("push_s"))
    wait = min(60.0, max(4 * took if took > 2 else 0.0, 3 * size / 1e6 if size > 1e6 else 0.0))
    return max(0.0, wait - (now - at)) if 0 <= now - at else 0.0
