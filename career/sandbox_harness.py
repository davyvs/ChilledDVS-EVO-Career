"""Sandbox for the /evo/me browser test: the real WebsiteHandler (no server.main, no background jobs) on 127.0.0.1:8098,
box mode with sandbox files, a sandbox career (copies + two test drivers) and a sandbox relay thread. Touches nothing real."""
import importlib.util, json, os, shutil, sys, tempfile, threading, time
SITE = os.path.dirname(os.path.abspath(__file__))  # stage copy (2026-12-16)
BOARD = SITE
sys.path.insert(0, SITE)
os.chdir(SITE)
sb = tempfile.mkdtemp(prefix="evo_me_sandbox_")
shutil.copy(os.path.join(BOARD, "career_config.json"), sb)
spec = importlib.util.spec_from_file_location("ec_sb", os.path.join(BOARD, "evo_career.py"))
ec = importlib.util.module_from_spec(spec); spec.loader.exec_module(ec)
for k, n in (("JOURNAL", "j.jsonl"), ("LEDGER", "l.jsonl"), ("CONFIG", "career_config.json"), ("EXPORT", "b.json"),
             ("PRIVATE", "evo_private.json"), ("LOCK", "lock")):
    setattr(ec, k, os.path.join(sb, n))
A, B = "76561190000000101", "76561190000000202"
base = time.time() - 3600
runs = [{"sig": f"t{i}", "type": "run", "ts": ec.now_ts(base + i), "kind": "TIMEATTACK", "aid": f"r{i}", "sid": A,
         "driver": "Test Driver", "ms": 300000 + i * 1111} for i in range(40)]
runs += [{"sig": f"u{i}", "type": "run", "ts": ec.now_ts(base + 100 + i), "kind": "SPRINT", "aid": f"s{i}", "sid": B,
          "driver": "Rival Racer", "ms": 200000 + i} for i in range(6)]
ec.append_jsonl(ec.JOURNAL, runs)
ec.recompute({}, "sandbox")
import server, evo_actions
server._EVO_PRIVATE_FILE = ec.PRIVATE
server._EVO_ACTIONS_FILE = os.path.join(sb, "evo_actions.json")
server._SDC_SESSION_KEY_FILE = os.path.join(sb, "session.key")
server._SDC_SESSION_KEY["key"] = None
server._check_score_rate = lambda ip: True
cookies = {"A": server._sdc_session_make(A), "B": server._sdc_session_make(B)}
with open(os.path.join(sb, "cookies.json"), "w") as f:
    json.dump(cookies, f)

def relay():
    while True:
        q = server._evo_queue()
        for it in q.pull():
            try:
                op, payload = evo_actions.validate(it["action"], it["payload"])
                q.result(it["id"], "done", ec.apply_action(it["steam"], op, payload))
            except ValueError as e:
                q.result(it["id"], "failed", str(e))
        cmd = os.path.join(sb, "race.cmd")
        if os.path.exists(cmd):          # the test asks for a race between the two drivers (A wins)
            os.remove(cmd)
            ec.update([], log=lambda m: None, extra=[])
            ec.append_jsonl(ec.JOURNAL, [{"sig": f"race{time.time()}", "type": "race", "ts": ec.now_ts(), "kind": "RACE", "aid": "x1",
                                          "players": [{"sid": A, "driver": "Test Driver", "pos": 1, "status": "finished"},
                                                      {"sid": B, "driver": "Rival Racer", "pos": 2, "status": "finished"}]}])
            ec.recompute({}, "sandbox")
        time.sleep(1.5)

threading.Thread(target=relay, daemon=True).start()
from http.server import ThreadingHTTPServer
print("SANDBOX", sb, flush=True)
ThreadingHTTPServer(("127.0.0.1", 8098), server.WebsiteHandler).serve_forever()
