"""Load bench (21/12, 500 players): the action path with made-up drivers. Idle priority, temp files only, no network.
  python bench_relay500.py old|new [--drivers 500] [--history 12000]
One minute of a full server: every driver's map cells and car time, some cars, jobs, fines, refuels and purchases.
old = one apply_once per item and one verdict per request (a sample, scaled up); new = evo_bulk. Prints only times."""
import argparse
import ctypes
import json
import os
import random
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_actions as E  # noqa: E402
import evo_career as ec  # noqa: E402


def career(d, n, history):
    """A temp career: n drivers with one finish each and `history` roleplay entries of the last days."""
    for k in ("JOURNAL", "LEDGER", "CONFIG", "EXPORT", "PRIVATE", "LOCK", "RP_SEEN", "RP_SPOTS"):
        setattr(ec, k, os.path.join(d, os.path.basename(getattr(ec, k))))
    with open(os.path.join(HERE, "PROPOSED_ROLEPLAY.json"), encoding="utf-8") as f:
        cfg = {"roleplay": json.load(f)["roleplay"]}
    cfg["new_route"] = dict(ec.DEFAULTS["new_route"], money=50000)
    cfg["rent"] = {"enabled": True, "start": "2026-01-01 00:00:00"}
    with open(ec.CONFIG, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    with open(os.path.join(HERE, "eifel_cells.json"), encoding="utf-8") as f:
        cells = json.load(f)
    cells = cells if isinstance(cells, list) else cells["cells"]
    rnd, now = random.Random(5), time.time()
    sids = ["7656119" + str(8200000000 + i) for i in range(n)]
    runs = [{"sig": f"run|{i}", "type": "run", "ts": ec.now_ts(now - 5 * 86400 + i), "kind": "TIMEATTACK", "aid": "1001",
             "sid": s, "driver": "Load%04d" % i, "ms": 200000 + i} for i, s in enumerate(sids)]
    ec.append_jsonl(ec.JOURNAL, runs)
    out = []
    for k in range(history):
        t = now - 4 * 86400 + k * (4 * 86400 - 600) / max(1, history)
        s = rnd.choice(sids)
        b = {"sig": f"h|{k}", "ts": ec.now_ts(t), "seq": int(t * 1e9) + k, "sid": s, "t": round(t, 3), "ref": f"box|h{k}|1", "msg": "ok"}
        if k % 3:
            a = rnd.randrange(len(cells) - 40)
            out.append(dict(b, type="rp_cells", cells=cells[a:a + 40], counted=40, pct=1.0))
        else:
            out.append(dict(b, type="rp_fuel", litres=20.0, at_station=True, cost=38))
    ec.append_jsonl(ec.LEDGER, out)
    return sids, cells


def minute(sids, cells):
    """[(who, action, params, website item)] of one minute, mixed like the site hands it over."""
    rnd, now = random.Random(9), int(time.time())
    cars = [c["name"] for c in ec.shop(ec.config())["cars"].values()]
    ids = [c for c, v in ec.shop(ec.config())["cars"].items() if v["price"] < 20000] or [next(iter(ec.shop(ec.config())["cars"]))]
    out = []
    for i, s in enumerate(sids):
        who = E.app_ref(E.private_key(s))
        a = rnd.randrange(len(cells) - 30)
        out.append((who, "rp_cells", {"cells": cells[a:a + 25] + ["%d:%d" % (900 + i, k) for k in range(5)]}, True))
        out.append((who, "rp_car_use", {"pieces": [{"car": rnd.choice(cars), "from": now - 300, "to": now - 30, "mv": 200, "id": ""}]}, True))
        if i % 10 == 0:
            out.append((who, "rp_cars", {"cars": [rnd.choice(cars)]}, True))
    for i, s in enumerate(sids):
        who = E.app_ref(E.private_key(s))
        if i % 4 == 0:
            out.append((who, "rp_fuel", {"litres": 20 + i % 30, "at_station": True, "cid": "%016x" % i}, False))
        if i % 25 == 1:
            out.append((who, "buy_car", {"car": rnd.choice(ids)}, False))
    return out


class Box:
    """The website's side of the relay on a real queue file, in-process."""

    def __init__(self, q, bulk):
        self.q, self.calls = q, 0
        if bulk:
            self.pull_bulk = lambda holding: (self.hit(), json.loads(json.dumps(q.pull(holding=holding))))[1]
            self.results = lambda rows: (self.hit(), q.results(rows))[1]

    def hit(self):
        self.calls += 1

    def pull(self):
        self.hit()
        return self.q.pull()

    def result(self, i, status, msg, at=None):
        self.hit()
        self.q.result(i, status, msg, at=at)


def main():
    if os.name == "nt":
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x40)
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("old", "new"))
    ap.add_argument("--drivers", type=int, default=500)
    ap.add_argument("--history", type=int, default=12000)
    a = ap.parse_args()
    clock = time.perf_counter
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        sids, cells = career(d, a.drivers, a.history)
        t = clock(); entries = ec.all_entries(); t1 = clock() - t
        t = clock(); ec.compute(entries, ec.config(), {}); t2 = clock() - t
        t = clock(); ec.recompute({}, "bench"); t3 = clock() - t
        print("ledger %d entries: read %.2f s, fold %.2f s, whole export %.2f s, private file %.1f MB"
              % (len(entries), t1, t2, t3, os.path.getsize(ec.PRIVATE) / 1e6), flush=True)
        work = minute(sids, cells)
        path = os.path.join(d, "q.json")
        if a.mode == "old":
            q = E._queue_class()(path, validate_fn=E.validate_user, describe_fn=E.describe)
            t = clock()
            for who, op, p, sysitem in work:
                q.submit_system(who, op, p) if sysitem else q.submit(who, op, p)
            print("submit %d items: %.1f s" % (len(work), clock() - t), flush=True)
            box = Box(q, False)
            items = box.pull()
            print("pull answer: %d KB (the old relay reads at most 195)" % (len(json.dumps({"items": items}, ensure_ascii=False).encode()) // 1024))
            n, t = 6, clock()
            pick = items[::len(items) // n][:n]
            for it in pick:
                op, p = E.validate(it["action"], it["payload"])
                try:
                    E.apply_once(ec, it["steam"], op, p, names={}, server="b", ref=f"box|{it['id']}|{it['at']}", export=False)
                except ValueError:
                    pass
            one = (clock() - t) / n
            t = clock()
            for it in pick:
                box.result(it["id"], "done", "ok", it["at"])
            res = (clock() - t) / n
            print("apply %.2f s an item, verdict %.0f ms an item => %.0f s for this minute (without network)"
                  % (one, res * 1000, len(items) * (one + res)), flush=True)
            return
        import evo_bulk as B
        q = E.queue(path)
        t = clock()
        with q.bulk():
            for who, op, p, sysitem in work:
                if sysitem:
                    q.submit_system(who, op, p)
        t1 = clock() - t
        t, k = clock(), 0
        for who, op, p, sysitem in work:
            if not sysitem:
                q.submit(who, op, p)
                k += 1
        print("submit: %d website items %.2f s, %d driver items %.1f ms each" % (len(work) - k, t1, k, (clock() - t) / k * 1000), flush=True)
        box = Box(q, True)
        t = clock(); items = box.pull_bulk([]); print("pull %d items %.2f s" % (len(items), clock() - t), flush=True)
        t, waves, done = clock(), 0, 0
        for rows, _left in B.apply_waves(ec, E, items, {}, "b"):
            box.results([(it["id"], s, m, it["at"]) for it, s, m in rows])
            waves += 1
            done += sum(1 for r in rows if r[1] == "done")
        print("apply: %d items (%d done) in %.1f s, %d folds, %d requests" % (len(items), done, clock() - t, waves, box.calls), flush=True)
        t = clock(); ec.recompute({}, "bench"); print("export after it %.1f s; queue file %d KB" % (clock() - t, os.path.getsize(path) // 1024))
        k0, t = E.private_key(sids[0]), clock()
        for _ in range(100):
            q.mine_owner(k0)
        print("a driver's own list %.2f ms" % ((clock() - t) * 10))


if __name__ == "__main__":
    main()
