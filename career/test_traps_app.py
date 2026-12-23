"""The app side end to end: a drive past a trap in the real RPCore, the thread's POST, the website's answer as a toast."""
import re, types, unittest
import evo_rp_app as A, evo_traps as T
from test_traps import line

class Flow(unittest.TestCase):
    def test_flow(self):
        sent = []; t = T.TRAPS[2]; now = [0.0]
        core = types.SimpleNamespace(gun=T.Gun(), toasts=[], act=object(), practice=False, elsewhere=False, clock=lambda: now[0])
        core.toast = lambda k, x: core.toasts.append((k, x))
        net = A.RPNet.__new__(A.RPNet); net.signed, net.pos_url = True, "https://x.test/api/evo-app/pos"
        import collections, queue, threading
        net._out, net.jobs, net.lock = collections.deque(), queue.Queue(), threading.Lock()
        net._post = lambda url, body: (sent.append((url, body)), (200, {"ok": True, "best": 200.0, "pos": 1, "of": 1, "new": True}, None))[1]
        cls = next(c for c in vars(A).values() if isinstance(c, type) and hasattr(c, "_trap") and hasattr(c, "on_trap"))
        def drive():
            for r in line(t, 200): cls._trap(core, now[0] + r[0], r[1], r[2], r[3])
            now[0] += 100
        drive(); self.assertEqual(core.toasts, [("info", "Speed trap Schwedenkreuz: 200 km/h")])
        w, = core.gun.due(now[0]); self.assertTrue(net.trap(w)); self.assertEqual(net.jobs.get_nowait()[0], "trap"); net.do_trap(w)
        (k, st, j, w2), = net.results(); cls.on_trap(core, st, j, w2)
        self.assertEqual(sent, [("https://x.test/api/evo-app/trap", {"trap": "schwedenkreuz", "kmh": 200.0})])
        self.assertEqual(core.toasts[-1], ("ok", "Record! You are first at Schwedenkreuz"))
        for k, v in (("elsewhere", True), ("practice", True), ("act", None)):
            old = getattr(core, k); setattr(core, k, v); drive(); setattr(core, k, old)
        self.assertEqual(core.gun.wait, [])                                            # never sent from somebody else's server
        src = open(A.__file__, encoding="utf-8").read(); self.assertEqual(len(re.findall(r"core\.gun\.due\(", src)), 1)
if __name__ == "__main__": unittest.main()
