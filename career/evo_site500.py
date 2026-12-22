"""EVO Career website for 500 drivers (2026-12-21): the parts server.py uses so the position feed holds a full server.

  * LiveIndex: an index beside the dict of live drivers (server._EVO_RP_LIVE stays the truth). Who is near and who is
    wanted near an officer come from a 500 m grid, and drivers who stopped sending from a heap, instead of three walks
    over every driver per post. The answers are the same as those walks gave, ties included (test_evo_site500.py).
  * submit_batch: one round of the website's own queue items in one read and one write of the queue file (it was one
    read and one write per item). It refuses the round while QUEUE_WAIT_MAX items still wait, so a home side that is
    away or slow gets a few large items per driver later instead of a file that only grows.
  * pull_capped: the relay reads at most 200 kB of one answer, so one pull hands out at most PULL_BYTES.
  * SiteServer: ThreadingHTTPServer with room for a burst of new connections (the default queue holds 5).

The index has no lock of its own: every call is made under server._EVO_RP_LOCK. Stdlib only."""
import heapq
import json
import math
import time
from http.server import ThreadingHTTPServer

CELL_M = 500.0
RINGS = 6                    # rings of cells looked at before a plain walk over everybody is the cheaper way
WALK = 48                    # with no more drivers than this the plain walk is the cheaper way at once
QUEUE_WAIT_MAX = 2000        # items still waiting for the home side: no new round on top of them
PULL_BYTES = 150_000


class QueueBusy(Exception):
    """The home side is behind: this round stays with the website and goes along with a later one."""


def _cell(x, z):
    return math.floor(x / CELL_M), math.floor(z / CELL_M)


class _Grid:
    """key -> (seq, state) of some drivers, also by cell."""

    def __init__(self):
        self.all, self.cells, self.where = {}, {}, {}

    def put(self, key, cell, row):
        old = self.where.get(key)
        if old != cell:
            if old is not None:
                self._leave(key, old)
            self.where[key] = cell
            self.cells.setdefault(cell, {})[key] = row
        else:
            self.cells[cell][key] = row
        self.all[key] = row

    def _leave(self, key, cell):
        box = self.cells[cell]
        del box[key]
        if not box:
            del self.cells[cell]

    def drop(self, key):
        cell = self.where.pop(key, None)
        if cell is not None:
            self._leave(key, cell)
            del self.all[key]


class LiveIndex:
    def __init__(self):
        self._reset(None)

    def _reset(self, live):
        self.live, self.seq, self.next = live, {}, 0
        self.shown, self.wanted = _Grid(), _Grid()
        self.due, self.heap = {}, []         # key -> the heap entry that counts; older entries of it are skipped

    def sync(self, live):
        """Build again when the dict was swapped, emptied or filled by someone else (a restart, the tests)."""
        if self.live is live and len(self.seq) == len(live):
            return
        self._reset(live)
        for key, st in live.items():
            self.put(key, st)

    def put(self, key, st):
        """After live[key] = st, and again when st changed. seq = the driver's place in the dict: it breaks ties."""
        seq = self.seq.get(key)
        if seq is None:
            seq = self.seq[key] = self.next
            self.next += 1
        due = self.due.get(key)
        if due is None or st["t"] < due:
            self.due[key] = st["t"]
            heapq.heappush(self.heap, (st["t"], key))
        named = bool(st["name"]) and not st["hidden"]
        cell, row = _cell(st["x"], st["z"]), (seq, st)
        for grid, on in ((self.shown, named and st["show"]), (self.wanted, named and st["wanted"] > 0)):
            if on:
                grid.put(key, cell, row)
            else:
                grid.drop(key)

    def purge(self, now, ttl):
        """Drop every driver whose last post is older than ttl. A driver is looked at once per ttl, not once per post."""
        heap, live = self.heap, self.live
        while heap and now - heap[0][0] > ttl:
            t, key = heapq.heappop(heap)
            if self.due.get(key) != t:
                continue                      # a newer entry of this driver counts
            st = live.get(key)
            if st is None:
                continue
            if now - st["t"] > ttl:
                del live[key], self.seq[key], self.due[key]
                self.shown.drop(key)
                self.wanted.drop(key)
            else:
                self.due[key] = st["t"]
                heapq.heappush(heap, (st["t"], key))

    def near(self, me, x, z, now, ttl, most):
        """The nearest shown drivers -> [(whole metres, seq, state)], nearest first, at most `most`."""
        hypot, grid = math.hypot, self.shown

        def add(rows):
            for key, (seq, st) in rows:
                if key != me and now - st["t"] < ttl:
                    out.append((int(hypot(st["x"] - x, st["z"] - z)), seq, st))
        out = []
        if len(grid.all) > WALK:
            cells = grid.cells
            cx, cz = _cell(x, z)
            for r in range(RINGS + 1):
                for i in range(cx - r, cx + r + 1):
                    for j in (range(cz - r, cz + r + 1) if i in (cx - r, cx + r) else (cz - r, cz + r)):
                        box = cells.get((i, j))
                        if box:
                            add(box.items())
                if len(out) >= most:          # nobody outside these cells is closer than their edge
                    edge = int(max(0.0, min(x - (cx - r) * CELL_M, (cx + r + 1) * CELL_M - x,
                                            z - (cz - r) * CELL_M, (cz + r + 1) * CELL_M - z) - 0.001))
                    if sum(1 for row in out if row[0] < edge) >= most:
                        return heapq.nsmallest(most, out)
            out = []
        add(grid.all.items())
        return heapq.nsmallest(most, out)

    def wanted_near(self, me, x, z, now, ttl, radius):
        """Wanted drivers within radius -> [(metres, seq, state)], in no particular order."""
        grid, span = self.wanted, int(math.ceil(radius / CELL_M))
        if len(grid.all) <= (2 * span + 1) ** 2:
            rows = grid.all.items()
        else:
            cx, cz = _cell(x, z)
            rows = [kv for i in range(cx - span, cx + span + 1) for j in range(cz - span, cz + span + 1)
                    for kv in grid.cells.get((i, j), {}).items()]
        out = []
        for key, (seq, st) in rows:
            if key != me and now - st["t"] < ttl:
                d = math.hypot(st["x"] - x, st["z"] - z)
                if d <= radius:
                    out.append((d, seq, st))
        return out


# ------------------------------------------------------------------------------------------------ the action queue
def submit_batch(queue, rows, now=None):
    """queue.submit_system for many rows [(who, action, params)] with one read and one write of the file.
    -> one public item or the error per row: a row that cannot be made or written never holds up the other drivers.
    QueueBusy: nothing was added. Any other error raised: nothing was added either (the file is only ever replaced
    whole)."""
    import evo_actions
    import sdc_actions
    now = now or time.time()
    out, made = [], []
    for who, action, params in rows:              # the same checks as submit_system
        try:
            who = str(who or "")
            if not who.startswith(evo_actions.APP_PREFIX) or not evo_actions.owner_of(who):
                raise ValueError("bad key")
            if action not in evo_actions.SYSTEM_ACTIONS:
                raise ValueError("unknown action")
            op, payload = evo_actions.validate(action, params)
            item = {"id": 0, "steam": who, "action": action, "op": op, "payload": payload,
                    "label": evo_actions.describe(action, payload), "status": "queued", "result": "", "at": int(now),
                    "done_at": None, "sys": True}
            json.dumps(item, ensure_ascii=False).encode("utf-8")     # text the file cannot hold: this row only
            made.append(item)
            out.append(item)
        except Exception as e:                    # noqa: BLE001 - ValueError: dropped, anything else: kept (server.py)
            out.append(e)
    if made:
        with queue.lock:
            data = queue._load()
            waiting = sum(1 for i in data["items"] if i.get("status") in ("queued", "sent"))
            if waiting >= QUEUE_WAIT_MAX:
                raise QueueBusy(f"{waiting} items wait for the home side")
            for item in made:
                item["id"] = int(data["next_id"])
                data["next_id"] = item["id"] + 1
                data["items"].append(item)
            queue._save(data)
    return [r if isinstance(r, Exception) else sdc_actions._public(r) for r in out]


def pull_capped(queue, now=None, most=None):
    """queue.pull(), but at most `most` bytes of items in one answer; the rest stays queued for the next pull (the
    relay asks again 4 s later). The oldest go first, at least one always goes."""
    import sdc_actions
    if hasattr(queue, "bulk"):                    # a queue that already keeps its own answers small
        return queue.pull(now=now)
    now, most = now or time.time(), PULL_BYTES if most is None else most
    with queue.lock:
        data = queue._load()
        out, size, changed = [], 0, False
        for i in data["items"]:
            if i.get("status") == "queued" and size < most:
                row = {k: i.get(k) for k in ("id", "steam", "op", "payload", "action", "at")}
                size += len(json.dumps(row, ensure_ascii=False).encode("utf-8")) + 2
                if out and size > most:
                    continue
                i["status"], i["sent_at"] = "sent", int(now)
                out.append(row)
            elif i.get("status") == "sent" and now - float(i.get("sent_at") or now) > sdc_actions.SENT_TIMEOUT:
                i["status"], i["result"], i["done_at"], i["timed_out"] = "failed", sdc_actions.TIMED_OUT_TEXT, int(now), True
                changed = True
        if out or changed:
            queue._save(data)
        return out


class SiteServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256         # every post is a new connection, and 500 apps can come in the same moment
    #                                  (Linux: also net.core.somaxconn, 4096 since kernel 5.4; Windows holds 200)
