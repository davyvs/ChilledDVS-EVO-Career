"""Speed traps (7.4): the app's measuring, the website's check, the board, the Discord text."""
import json, math, os, random, tempfile, types, unittest
import evo_i18n, evo_ring, evo_rp as R, evo_traps as T, evo_world

HERE = os.path.dirname(os.path.abspath(__file__))
def line(t, kmh, sign=1, off=0.0, hz=10, secs=16):
    """samples of a straight pass over trap t"""
    dx, dz = t[4]; v = kmh / 3.6; n = int(secs * hz)
    return [(i / hz, t[2] + dx * sign * v * (i / hz - secs / 2) - dz * off, t[3] + dz * sign * v * (i / hz - secs / 2) + dx * off, kmh) for i in range(n + 1)]
def run(rows, g=None):
    g = g or T.Gun(); return [h for h in (g.feed(*r) for r in rows) if h]

class App(unittest.TestCase):
    def test_every_trap_both_ways_once(self):
        for t in T.TRAPS:
            for sign in (1, -1):
                h = run(line(t, 200, sign)); self.assertEqual([(x[0][0], x[1]) for x in h], [(t[0], 200.0)])
    def test_speed_is_the_one_at_the_line(self):
        t = T.TRAPS[0]; dx, dz = t[4]; rows = []; s, v = -300.0, 60.0
        for i in range(200):
            rows.append((i / 10, t[2] + dx * s, t[3] + dz * s, v * 3.6)); s += v * .1 + .02; v += .4
        (_t, got), = run(rows)
        self.assertAlmostEqual(got, math.sqrt(60 ** 2 + 2 * 4 * 300) * 3.6, delta=1.5)
    def test_nothing(self):
        t = T.TRAPS[0]
        for rows in (line(t, 60), line(t, 200, off=20), line(t, 200, off=-20), [r[:1] + (t[2], t[3]) + r[3:] for r in line(t, 200)]): self.assertEqual(run(rows), [])
        self.assertEqual(run([(0, t[2] - 300, t[3], 200), (.1, t[2] + 300, t[3], 200)]), [])           # a teleport
        dx, dz = t[4]; self.assertEqual(run([(i / 10, t[2] - dz * (i * 5 - 200), t[3] + dx * (i * 5 - 200), 180) for i in range(80)]), [])   # over it
    def test_positions(self):
        w = evo_world.load_world(os.path.join(HERE, "eifel_world.json")); cams = R.active_cameras(w, {})
        sec = R.average_sections(w, {"enabled": True, "cameras": {"enabled": True, "average": {"enabled": True}}})
        for t in T.TRAPS:
            self.assertAlmostEqual(math.hypot(*t[4]), 1, delta=.002)
            self.assertGreater(min(math.hypot(c["x"] - t[2], c["z"] - t[3]) for c in cams), 200, t[0])
            for s in sec: self.assertGreater(min(R._seg_closest(t[2], t[3], p[0], p[1], q[0], q[1])[0] for p, q in zip(s["pts"], s["pts"][1:])), 60)
            d = min((R._seg_closest(t[2], t[3], p[0], p[1], q[0], q[1])[0] for r in w.roads for p, q in zip(r["pts"], r["pts"][1:])))
            self.assertLess(d, 3, t[0])
        self.assertTrue(sec)
        tr = evo_ring.track("nords")                     # the road trap never sees a car on the Nordschleife next to it
        self.assertGreater(tr.project(*T.BY_ID["meuspath"][2:4], 0, tr.length)[1], T.HALF_M + 8)
    def test_whole_nordschleife_gives_five(self):
        tr = evo_ring.track("nords"); v = 50.0
        h = run([(i / 10, *tr.at(i * v / 10), v * 3.6) for i in range(int(tr.length / v * 10) + 60)])
        self.assertEqual(sorted({x[0][0] for x in h}), sorted(t[0] for t in T.TRAPS[:5]))
    def test_answers(self):
        g = T.Gun(); t = T.TRAPS[0]; g.queue(10, t, 250.0); self.assertEqual(g.due(15.9), []); w, = g.due(16)
        self.assertIsNone(g.answer(16, w, None, None)); self.assertEqual(g.due(21), []); w, = g.due(22)
        self.assertIsNone(g.answer(22, w, 400, {"error": "not_seen"})); w, = g.due(28)
        self.assertEqual(g.answer(28, w, 400, {"error": "not_seen"})[0], "info"); self.assertEqual(g.wait, [])
        w = {"left": 3, "body": {"trap": t[0]}}
        self.assertIn("first", g.answer(0, dict(w), 200, {"ok": True, "best": 250.0, "pos": 1, "of": 2, "new": True})[1])
        self.assertIn("place 2 of 5", g.answer(0, dict(w), 200, {"ok": True, "best": 250.0, "pos": 2, "of": 5, "new": True})[1])
        self.assertIsNone(g.answer(0, dict(w), 200, {"ok": True, "best": 250.0, "pos": 2, "of": 5, "new": False}))
        self.assertIsNone(g.answer(0, dict(w), 200, {"ok": True, "pos": "x", "new": True})); self.assertIsNone(g.answer(0, dict(w), 404, None))
        self.assertIn("(your best: 250)", g.text(t, 240.4))
    def test_spanish(self):
        self.assertEqual(evo_i18n.problems(T.ES), []); old = evo_i18n.LANG
        try:
            evo_i18n.set_lang("es")
            self.assertEqual(evo_i18n.tr("Speed trap Kesselchen: 210 km/h (your best: 230)"), "Radar Kesselchen: 210 km/h (tu mejor: 230)")
            self.assertIn("puesto 2 de 5", evo_i18n.tr("Your new best at Kesselchen: place 2 of 5"))
        finally: evo_i18n.set_lang(old)

class Site(unittest.TestCase):
    def track(self, t, kmh, dt=2.0, jitter=0.0, lie=None):
        rows = line(t, kmh, hz=1 / dt, secs=16); rnd = random.Random(1)
        return [(1000 + r[0] + rnd.uniform(0, jitter), r[1], r[2], lie or r[3], None) for r in rows]
    def test_seen(self):
        for t in T.TRAPS:
            for kmh in (90, 200, 330):
                self.assertEqual(T.seen(self.track(t, kmh, jitter=.6), t, kmh + 8, 1022)[0], "")
        t = T.TRAPS[0]; tr = self.track(t, 200)
        self.assertEqual(T.seen(tr, t, 300, 1022)[0], "speed"); self.assertEqual(T.seen(tr, T.TRAPS[2], 200, 1022)[0], "not_seen")
        self.assertEqual(T.seen(tr, t, 200, 1100)[0], "not_seen"); self.assertEqual(T.seen([], t, 200, 1022)[0], "not_seen")
        self.assertEqual(T.seen(self.track(t, 100, lie=480), t, 470, 1022)[0], "speed")
    def test_real_nordschleife_feed(self):                 # bends, a post every 2 s, every phase
        tr = evo_ring.track("nords")
        for t in T.TRAPS[:5]:
            s0 = tr.project(t[2], t[3], 0, tr.length)[0]
            for ph in range(10):
                f = [(1000 + i * 2, *tr.at(s0 - 400 + (i + ph / 10) * 120), 216.0, None) for i in range(8)]
                self.assertEqual(T.seen(f, t, 216.0, 1016)[0], "", t[0])
    def test_board(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.json"); b = T.Board(p); t = T.TRAPS[0]; n = [0]
            def go(pk, name, kmh, dt=1000, hidden=None):
                n[0] += dt; return b.add(pk, name, t, kmh, "Car", n[0], n[0], hidden)
            a = go("a", "Ann", 200); self.assertEqual((a["pos"], a["new"], a["post"]["lead"]), (1, True, None))
            self.assertIsNone(b.add("a", "Ann", t, 400, "Car", n[0], n[0]))              # the same pass twice
            self.assertIsNone(go("a", "Ann", 190)["post"])
            x = go("b", "Bob", 210); self.assertIn("faster than Ann", T.discord(x["post"])["content"])
            self.assertIsNone(go("a", "Ann", 205)["post"])                               # second and stays second
            self.assertTrue(go("b", "Bob", 212)["post"]["own"]); self.assertIsNone(go("b", "Bob", 213, 60)["post"])     # not again so soon
            self.assertEqual(go("c", "Cas", 201)["post"]["pos"], 3); self.assertIsNone(go("d", "Dan", 150)["post"])
            self.assertEqual(go("d", "Dan", 213)["pos"], 2)                              # a tie: the earlier one stays in front
            hid = lambda x: x == "Bob"
            self.assertNotIn("Bob", json.dumps(b.public(hid))); e = go("e", "Eve", 214, hidden=hid)
            self.assertNotIn("Bob", T.discord(e["post"])["content"])
            self.assertEqual(T.Board(p).public(), b.public()); self.assertNotIn('"a"', json.dumps(b.public()))
    def test_a_broken_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "b.json"); open(p, "w").write("{oops")
            with self.assertRaises(ValueError): T.Board(p).add("a", "A", T.TRAPS[0], 200, "", 1, 1)
            self.assertEqual(open(p).read(), "{oops")
    def test_discord_is_safe(self):
        m = T.discord({"driver": "@everyone **x** <@1> [a](http://x.y)", "trap": T.BY_ID["meuspath"], "kmh": 187.4, "car": "BMW", "pos": 1, "own": False, "lead": {"driver": "Z", "kmh": 187.0}})
        self.assertEqual(m["allowed_mentions"], {"parse": []}); self.assertIn("(limit 100)", m["content"]); self.assertIn("0.4 km/h", m["content"])
        for bad in ("@everyone **x", "<@1>", "http://"): self.assertNotIn(" " + bad, m["content"].replace("\\", "\\ "))
if __name__ == "__main__": unittest.main()
