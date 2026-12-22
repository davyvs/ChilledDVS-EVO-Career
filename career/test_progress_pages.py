"""2026-12-20 (6.2) leaderboards.html: the C2 Career blocks with Events, the P2 scene chips, Scenes tab, Local Legends and
public card, and the crews2 Rep ranking (P2 test 44, C2 10.9, crews2 E6). No wanted stars in any of them (D8h).
  * StaticTests: markers (F12, K38 order), no innerHTML / inline handlers / stars in the new blocks, the 6.1 pins kept.
  * RenderTests (need node): the main script runs in node with a small DOM stand-in, fed from fixtures62 (C2's public
    block, crews2's board block, P2's public block). A 6.1 export draws exactly what the 6.1 page draws (ship dark).
Pure: it reads the pages and fixtures and writes only to a temp folder. Run alone, at low priority:
python -m unittest test_progress_pages -q
"""
import copy
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "leaderboards.html")
PAGE61 = os.path.normpath(os.path.join(HERE, "..", "stage", "leaderboards.html"))
FX = os.path.join(HERE, "fixtures62")
NODE = shutil.which("node") or next((p for p in (r"C:\Program Files\nodejs\node.exe",) if os.path.exists(p)), None)
MARKERS = ("crews 2.0", "challenges 2.0", "progression 2.0")


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def _fx(name):
    with open(os.path.join(FX, name), encoding="utf-8") as f:
        return json.load(f)


def _blocks(page, kind):
    """The text between each pair of `// -- kind --` and `<!-- kind -->` markers."""
    out = []
    for m in ("// -- %s --" % kind, "<!-- %s -->" % kind):
        parts = page.split(m)
        out += parts[1::2]
    return out


def _c2_scene(ch):
    """2026-12-20 (6.2) review: challenges_public.json is B5's real module output and B5 regenerates it with its own
    scenario (12:30: its one event moved to a past date, no record had a legend, Yesterday was empty). Keep C2's real
    shape, but set the few values the page features need here; a key C2 drops still fails loudly."""
    ch = copy.deepcopy(ch)
    for obj, vals in ((ch["rotd"], {"yesterday": {"route": "Wimbach-Adenau", "fastest": "driver_c"}}),
                      (ch["records"][0], {"holder": "driver_a", "legend": "driver_b"}),
                      (ch["events"][0], {"start": "2027-01-17 20:00", "place": "Breidscheid", "going": 5, "tag": "2F4U"})):
        for k, v in vals.items():
            if k not in obj:
                raise AssertionError("challenges_public.json: C2 no longer exports " + k)
            obj[k] = v
    return ch


def exports():
    """(6.1 export, 6.2 export) of the career board, built from the fixtures (placeholders only)."""
    pub, ch, crews = _fx("progress_public.json"), _c2_scene(_fx("challenges_public.json")), _fx("crews_board.json")["crews"]
    rows = []
    for i, d in enumerate(pub["drivers"]):
        rows.append({"driver": d["driver"], "rank": "Rookie", "xp": d["xp"], "money": d["money"], "routes": 3 - i,
                     "races": i, "wins": 0, "title": "Night Owl" if i == 0 else "", "plate": "EIF 7" if i == 0 else ""})
    rows[0].update(crew_tag="NS", crew="Night Shift")
    v1 = {"rules": {k: v for k, v in crews["rules"].items() if k != "v2"},
          "list": [{k: v for k, v in x.items() if k != "v2"} for x in crews["list"]]}
    explorers = {"rows": [{"driver": "driver_a", "title": "Roamer", "cells": 820, "pct": 12.4}]}
    old = {"career": {"currency": "EUR", "routes_total": 17, "drivers": rows, "crews": v1, "explorers": explorers,
                      "recent": [], "earn": [], "ranks": [{"name": "Rookie", "xp": 0}]}}
    new = copy.deepcopy(old)
    c = new["career"]
    for r, d in zip(c["drivers"], pub["drivers"]):
        if d.get("scenes"):
            r["scenes"] = d["scenes"]
    c["drivers"][0]["scenes"] = c["drivers"][0]["scenes"] + [{"s": "drag", "l": 1}]       # a 4th chip is never drawn
    c["progress"] = pub["progress"]
    c["challenges"] = ch
    c["crews"] = {k: v for k, v in crews.items() if k != "pages"}
    return old, new


HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [page, dataFile] = process.argv.slice(2);
const html = fs.readFileSync(page, 'utf8');
const D = JSON.parse(fs.readFileSync(dataFile, 'utf8'));
let src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).find(s => s.includes('function drawCareer'));
const cut = src.lastIndexOf('})();');
src = src.slice(0, cut) + "globalThis.__t={drawCareer:drawCareer,openFile:openFile," +
  "set:function(d){evoData=d;evoBusy=false;evoSrvKey='nords';evoTab='career';}};" + src.slice(cut);

class El {
  constructor(tag) { this.tagName = String(tag).toUpperCase(); this.children = []; this.parentNode = null; this.attrs = {};
    this.className = ''; this.dataset = {}; this.style = {}; this.ev = {}; this.hidden = false; this.id = ''; this._t = '';
    this.nodeType = this.tagName === '#TEXT' ? 3 : 1; }
  get classList() { const me = this; const list = () => me.className.split(/\s+/).filter(Boolean);
    return { contains: (c) => list().includes(c), add: (c) => { if (!list().includes(c)) me.className = list().concat([c]).join(' '); },
      remove: (c) => { me.className = list().filter((x) => x !== c).join(' '); },
      toggle: (c, on) => { const has = list().includes(c); on = on === undefined ? !has : !!on;
        if (on && !has) me.className = list().concat([c]).join(' '); if (!on && has) me.className = list().filter((x) => x !== c).join(' '); return on; } }; }
  append(...xs) { for (const x of xs) { if (x == null) continue; const n = x instanceof El ? x : Object.assign(new El('#text'), { _t: String(x) });
    if (n.parentNode) n.parentNode.children = n.parentNode.children.filter((y) => y !== n); n.parentNode = this; this.children.push(n); } }
  appendChild(x) { this.append(x); return x; }
  get nextSibling() { const p = this.parentNode; if (!p) return null; const i = p.children.indexOf(this); return p.children[i + 1] || null; }
  get textContent() { return this.nodeType === 3 ? this._t : this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.children = []; if (v !== '' && v != null) this.append(String(v)); }
  set innerHTML(v) { USED.innerHTML = true; }
  setAttribute(n, v) { this.attrs[n] = String(v); if (n === 'id') this.id = String(v); }
  getAttribute(n) { return n in this.attrs ? this.attrs[n] : null; }
  addEventListener(t, f) { (this.ev[t] = this.ev[t] || []).push(f); }
  removeEventListener() {}
  matches(sel) { if (sel[0] === '.') return this.classList.contains(sel.slice(1)); if (sel[0] === '#') return this.id === sel.slice(1);
    const m = /^([a-z0-9]+)(?:\[data-([a-z-]+)\])?$/i.exec(sel); if (!m) return false;
    return this.tagName === m[1].toUpperCase() && (!m[2] || this.dataset[m[2]] != null); }
  all() { const out = []; const walk = (n) => { for (const c of n.children) { if (c.nodeType === 1) { out.push(c); walk(c); } } }; walk(this); return out; }
  querySelectorAll(sel) { return this.all().filter((n) => n.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  closest(sel) { let n = this; while (n) { if (n.nodeType === 1 && n.matches(sel)) return n; n = n.parentNode; } return null; }
  contains(x) { while (x) { if (x === this) return true; x = x.parentNode; } return false; }
  scrollIntoView() { USED.scrolled = this.id; }
  focus() {} showModal() { this.open = true; } close() { this.open = false; }
}
const USED = {};
const reg = {};
const doc = { hidden: false, createElement: (t) => new El(t), addEventListener: () => {},
  getElementById: (id) => { if (reg[id]) return reg[id];
    for (const k of Object.keys(reg)) { const f = reg[k].all().find((n) => n.id === id); if (f) return f; }
    const n = new El('div'); n.id = id; reg[id] = n; return n; } };
let replies = {};
const ctx = { document: doc, console, localStorage: { getItem: () => null, setItem: () => {} },
  location: { hash: '', search: '', pathname: '/leaderboards' }, history: { replaceState: () => {} },
  setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0, clearInterval: () => {},
  fetch: (url) => { for (const k of Object.keys(replies)) if (String(url).startsWith(k)) return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(replies[k]) });
    return new Promise(() => {}); } };
ctx.window = ctx;
vm.createContext(ctx);
const NOW = new Date(2027, 0, 14, 12, 0, 0).getTime();
vm.runInContext('Date.now=function(){return ' + NOW + ';};', ctx);
vm.runInContext(src, ctx);
const T = ctx.__t, rows = () => doc.getElementById('evoRows');

function dump(n) { if (n.nodeType === 3) return n._t;
  return '<' + n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + (n.className ? '.' + n.className.trim().replace(/\s+/g, '.') : '') +
    (n.hidden ? '[hidden]' : '') + (n.title ? '{' + n.title + '}' : '') + '>' + n.children.map(dump).join('') + '</>'; }
function draw(data) { T.set(JSON.parse(JSON.stringify(data))); T.drawCareer(); return rows(); }
function texts(box, sel) { return box.querySelectorAll(sel).map((n) => n.textContent); }
function click(btn) { let n = btn; while (n) { for (const f of (n.ev.click || [])) f({ target: btn, preventDefault: () => {} }); n = n.parentNode; } }
const out = {};

// 1. the 6.1 export: the 6.1 drawing (compared with the 6.1 page by the Python side)
let box = draw(D.old);
out.old = { dump: dump(box), sub: doc.getElementById('evoSub').textContent };

// 2. the 6.2 export, Career XP view (the default)
box = draw(D.new);
const sw = box.querySelector('.cv');
out.full = { text: box.textContent, sub: doc.getElementById('evoSub').textContent,
  ids: box.all().map((n) => n.id).filter(Boolean),
  cv: sw ? sw.querySelectorAll('button').map((b) => [b.textContent, b.classList.contains('on'), b.getAttribute('aria-pressed')]) : null,
  order: box.children.map((n) => n.textContent.slice(0, 40)),
  chips: box.querySelectorAll('.row').filter((r) => r.querySelector('.sc')).map((r) => [r.querySelector('button') ? r.querySelector('button').textContent : '', texts(r, '.sc')]),
  cc: box.querySelectorAll('.cc').map((n) => [n.textContent, n.style.background || '', n.style.color || '', n.style.outline || '']),
  cotm: texts(box, '.cotm'), heads: texts(box, '.hd'),
  ev: (box.querySelector('.evs') ? box.querySelector('.evs').querySelectorAll('.row') : []).filter((r) => r.id).map((r) => [r.id, r.dataset.crew, r.textContent]),
  filters: (box.querySelector('.evs') && box.querySelector('.evs').querySelector('.sw') ? texts(box.querySelector('.evs').querySelector('.sw'), 'button') : []),
  used: Object.assign({}, USED) };
if (D.only12) { process.stdout.write(JSON.stringify(out)); process.exit(0); }

// 3. the crew filter: pick one crew, then all again
{ const data = JSON.parse(JSON.stringify(D.new)), ev = data.career.challenges.events;
  ev.push(Object.assign({}, ev[0], { id: 'aa11bb22cc', crew: 'c9', tag: 'RR', c1: 1, c2: 15, title: 'Ring Rats drift', start: '2027-01-18 21:00', going: 2 }));
  ev.push(Object.assign({}, ev[0], { id: 'dd33ee44ff', crew: '', tag: '', title: 'Open cruise', start: '2027-01-16 19:00', going: 1 }));
  ev.push(Object.assign({}, ev[0], { id: 'past000001', title: 'Old meet', start: '2027-01-12 20:00' }));
  ev.push(Object.assign({}, ev[0], { id: 'far0000001', title: 'Far meet', start: '2027-01-29 20:00' }));
  ev.push(Object.assign({}, ev[0], { id: 'crew000001', title: 'Members only', scope: 'crew' }));
  box = draw(data);
  const ew = box.querySelector('.evs'), state = () => ew.children.filter((r) => r.classList.contains('row') && !r.classList.contains('hd'))
    .map((r) => [r.id || ('day:' + r.textContent), r.hidden]);
  out.filter = { before: state(), buttons: texts(ew.querySelector('.sw'), 'button'), chips: ew.querySelectorAll('.cc').map((n) => [n.textContent, n.style.background]) };
  click(ew.querySelector('.sw').querySelectorAll('button').find((b) => b.textContent === '[2F4U]'));
  out.filter.c7 = state();
  click(ew.querySelector('.sw').querySelectorAll('button')[0]);
  out.filter.all = state(); }

// 4. the Scenes tab, then back
box = draw(D.new);
click(box.querySelector('.cv').querySelectorAll('button')[1]);
box = rows();
out.scenes = { text: box.textContent, sub: doc.getElementById('evoSub').textContent, groups: texts(box, 'h4'), heads: texts(box, '.hd'),
  cv: box.querySelector('.cv').querySelectorAll('button').map((b) => [b.textContent, b.classList.contains('on')]),
  rows: box.querySelectorAll('.row').filter((r) => !r.classList.contains('hd')).length };
const link = box.querySelectorAll('a').find((a) => a.getAttribute && a.href === '#crews');
out.scenes.link = !!link;
if (link) { click(link); out.scenes.linked = { scrolled: USED.scrolled || '', cv: rows().querySelector('.cv').querySelectorAll('button').map((b) => b.classList.contains('on')) }; }
box = draw(D.new);   // the view stays as the visitor left it
out.scenes.kept = box.querySelector('.cv').querySelectorAll('button').map((b) => b.classList.contains('on'));
click(box.querySelector('.cv').querySelectorAll('button')[0]);

// 5. crews: before rep is on; without cotm; with the emblem script's chip
{ const d1 = JSON.parse(JSON.stringify(D.new)); d1.career.crews.rules.v2.rep = false; box = draw(d1); out.norep = box.textContent; }
{ const d2 = JSON.parse(JSON.stringify(D.new)); delete d2.career.crews.cotm; box = draw(d2); out.nocotm = { text: box.textContent, cotm: texts(box, '.cotm') }; }
ctx.crewChip = function (tag, c1, c2, tier) { const n = new El('i'); n.className = 'stub'; n.textContent = 'STUB ' + tag + ' ' + c1 + ' ' + c2 + ' ' + tier; return n; };
box = draw(D.new); out.stubchip = texts(box, '.stub'); delete ctx.crewChip;

// 6. Route of the Day laurel texts
{ const d3 = JSON.parse(JSON.stringify(D.new)), r = d3.career.challenges.rotd; r.laurel = false; r.count = 1; r.board = r.board.slice(0, 1);
  box = draw(d3); out.laurel1 = box.textContent; }

// 7. the driver file's public card
replies = { '/api/driver?': { found: true, summary: { servers: 1, wins: 0, podiums: 0 } } };
T.set(JSON.parse(JSON.stringify(D.new))); T.openFile('driver_a');
setImmediate(() => setImmediate(() => {
  out.card = doc.getElementById('fileBody').textContent;
  T.set(JSON.parse(JSON.stringify(D.old))); T.openFile('driver_a');
  setImmediate(() => setImmediate(() => {
    out.card61 = doc.getElementById('fileBody').textContent;
    process.stdout.write(JSON.stringify(out));
  }));
}));
"""


def render(page, data):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        js, fx = os.path.join(d, "h.js"), os.path.join(d, "data.json")
        with open(js, "w", encoding="utf-8") as f:
            f.write(HARNESS)
        with open(fx, "w", encoding="utf-8") as f:
            json.dump(data, f)
        r = subprocess.run([NODE, js, page, fx], capture_output=True, text=True, encoding="utf-8", timeout=120)
    if r.returncode != 0:
        raise AssertionError(r.stderr[-2000:])
    return json.loads(r.stdout)


class StaticTests(unittest.TestCase):
    def setUp(self):
        self.p = _read(PAGE)

    def test_markers_even_and_in_k38_order(self):
        for k in MARKERS:
            for m in ("// -- %s --" % k, "<!-- %s -->" % k):
                n = self.p.count(m)
                self.assertTrue(n >= 2 and n % 2 == 0, (m, n))
        js = [self.p.index("// -- %s --" % k) for k in MARKERS]
        css = [self.p.index("<!-- %s -->" % k) for k in MARKERS]
        self.assertEqual(js, sorted(js))
        self.assertEqual(css, sorted(css))
        self.assertIn('<script src="/evo-crew-emblem-v1.js" defer></script>', self.p)

    def test_new_blocks_are_safe_and_starless(self):
        for k in MARKERS:
            blocks = _blocks(self.p, k)
            self.assertTrue(blocks, k)
            for b in blocks:
                self.assertNotIn("innerHTML", b)
                self.assertNotIn("javascript:", b)
                self.assertIsNone(re.search(r"\son[a-z]+\s*=", b), k)
                self.assertIsNone(re.search(r"wanted|stars|\u2605|\u2606", b, re.I), k)     # D8h
                self.assertIsNone(re.search(r"7656119\d{10}", b))

    @unittest.skipUnless(os.path.exists(PAGE61), 'compares with the 6.1 page, not in this repo')
    def test_61_pins_kept(self):
        p = self.p
        self.assertIn("function drawCrews(box,cr){", p)
        self.assertIn("drawCrews(box,cr);", p[p.index("function drawCareer(){"):])
        self.assertIn("var k=cr.crews;if(!k||typeof k!=='object')return;", p)
        self.assertIn("if(d.crew_tag){var cw=el('i','cw','['+d.crew_tag+']');", p)
        self.assertEqual(p.count("ChilledDVS-Drift-v6.1.zip?v=61"), 2)
        self.assertTrue(re.search(r"function drawRoleplay\(box,cr,cur\)\{(.*?)\n  \}", p, re.S))
        for fn in ("drawCrews2", "drawChallenges", "drawScenesTab", "drawScenes", "sceneBoard", "evoCard"):
            self.assertTrue(re.search(r"function %s\([^)]*\)\{.*?\n  \}\n" % fn, p, re.S), fn)
        # the 6.1 lines are all still there, in order: the 6.2 change only inserts
        old = [x for x in _read(PAGE61).split("\n")
               if not any(k in x for k in ("var tm=el('span','t',r.time)", "row.append(el('span','p','P'+(i+1)),d,", "block(b.name+'"))]   # 22/12: cars
        new = p.split("\n")
        it = iter(new)
        self.assertTrue(all(any(x == y for y in it) for x in old))

    @unittest.skipUnless(NODE, "node is not installed")
    def test_script_parses(self):
        js = [m for m in re.findall(r"<script>(.*?)</script>", self.p, re.S) if "function drawCareer" in m][0]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            f = os.path.join(d, "lb.js")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(js)
            r = subprocess.run([NODE, "--check", f], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])


@unittest.skipUnless(NODE, "node is not installed")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old, cls.new = exports()
        cls.r = render(PAGE, {"old": cls.old, "new": cls.new})

    @unittest.skipUnless(os.path.exists(PAGE61), 'compares with the 6.1 page, not in this repo')
    def test_ship_dark_61_export_draws_as_61(self):
        r61 = render(PAGE61, {"old": self.old, "new": self.new, "only12": True})
        self.assertEqual(self.r["old"], r61["old"])                          # a 6.1 export: the same drawing, byte for byte
        self.assertNotIn("Route of the Day", r61["full"]["text"])           # the 6.1 page ignores the new keys
        self.assertIn("by total XP", r61["full"]["text"])
        self.assertIn("Route of the Day", self.r["full"]["text"])           # and the 6.2 page draws the new blocks

    def test_c2_blocks_after_the_contracts(self):
        f = self.r["full"]
        t = f["text"]
        ch, ev0 = self.new["career"]["challenges"], self.new["career"]["challenges"]["events"][0]
        tg = ch["together"]          # 2026-12-20 (6.2) review: printed values come from C2's fixture, not pinned copies
        self.assertTrue(ch["open"] and ch["rotd"].get("laurel") is True and tg.get("metric") == "finishes")
        for s in ("Route of the Day \u00b7 " + ch["rotd"]["route"],
                  "Together: %d/%d route finishes \u00b7 %d drivers in \u00b7 \u20ac%s each when done (%d finishes each)"
                  % (tg["total"], tg["target"], tg["drivers"], "{:,}".format(tg["money"]), tg["need"]),
                  "Open challenges", "Records to beat", "Local Legend: driver_b",
                  "Events \u00b7 open to everyone \u00b7 next 7 days", ev0["title"], "Breidscheid", "5 going", "20:00 server time",
                  "Sunday 17 January", "Yesterday: Wimbach-Adenau, fastest driver_c.") + tuple(x["title"] for x in ch["open"]):
            self.assertIn(s, t)
        self.assertNotIn("no mark today", t)                                  # laurel met
        self.assertIn("events", f["ids"])
        self.assertEqual([x[0] for x in f["ev"]], ["ev-" + ev0["id"]])
        self.assertEqual(f["filters"], ["All crews", "[2F4U]"])
        names = ("Route of the Day", "Open challenges", "Records to beat", "Events")
        order = [x for h in f["heads"] for x in names if h.startswith(x)]
        self.assertEqual(order, list(names))
        self.assertLess(f["heads"].index([h for h in f["heads"] if h.startswith("Events")][0]),
                        f["heads"].index([h for h in f["heads"] if h.startswith("Pos")][0]))     # before the standings
        self.assertIn("1 finisher: no mark today.", self.r["laurel1"])

    def test_events_filter_window_and_chips(self):
        ft = self.r["filter"]
        e0 = "ev-" + self.new["career"]["challenges"]["events"][0]["id"]
        ids = [x[0] for x in ft["before"] if not x[0].startswith("day:")]
        self.assertEqual(ids, ["ev-dd33ee44ff", e0, "ev-aa11bb22cc"])     # by start; no past, far or crew-scope
        days = [x[0] for x in ft["before"] if x[0].startswith("day:")]
        self.assertEqual(days, ["day:Saturday 16 January", "day:Sunday 17 January", "day:Monday 18 January"])
        self.assertEqual(ft["buttons"], ["All crews", "[2F4U]", "[RR]"])
        c7 = dict(ft["c7"])
        self.assertTrue(c7["ev-dd33ee44ff"] and c7["ev-aa11bb22cc"] and not c7[e0])
        self.assertTrue(c7["day:Saturday 16 January"] and c7["day:Monday 18 January"] and not c7["day:Sunday 17 January"])
        self.assertFalse(any(h for _x, h in ft["all"]))
        chips = dict(ft["chips"])
        self.assertEqual(chips["[2F4U]"], "#E8002D")          # c1 red
        self.assertEqual(chips["[RR]"], "#0B0D12")            # the same c1 on one screen: the later crew shows its c2 (A3)

    def test_scene_chips_and_switch(self):
        f = self.r["full"]
        self.assertEqual(f["cv"], [["Career XP", True, "true"], ["Scenes", False, "false"]])     # first and the default
        chips = dict(f["chips"])
        self.assertEqual(chips["driver_a"], ["Apex Hunter", "Courier", "Steady Hands"])       # at most 3
        self.assertEqual(chips["driver_b"], ["Green Light"])
        self.assertIn("Career \u00b7 3 drivers", f["sub"])

    def test_scenes_tab_grouped_by_dimension(self):
        s = self.r["scenes"]
        self.assertEqual(s["groups"], ["Skill", "Social", "Legacy"])
        self.assertEqual(s["cv"], [["Career XP", False], ["Scenes", True]])
        self.assertEqual(s["sub"], "Career \u00b7 Scenes")
        heads = [h.split("Level")[0] for h in s["heads"]]
        for name in ("Time attack", "Racing", "Drag", "Clean driving", "Jobs & navigation", "Police", "Meets & organizing",
                     "Exploration", "Cars & collecting"):
            self.assertIn(name, heads)
        self.assertLess(heads.index("Police"), heads.index("Meets & organizing"))
        self.assertLess(heads.index("Meets & organizing"), heads.index("Exploration"))
        for x in ("Explorers \u00b7 most of the Eifel map driven", "Records held now", "Local Legends \u00b7 the most days on a route lately"):
            self.assertIn(x, s["text"])
        self.assertIn("Hohe Acht Climb", s["text"])
        self.assertIn("Only drivers who show it on their card.", s["text"])
        self.assertNotIn("Route of the Day", s["text"])                       # a tab of its own
        self.assertTrue(s["link"])
        self.assertEqual(s["linked"], {"scrolled": "crews", "cv": [True, False]})
        self.assertEqual(s["kept"], [True, False])

    def test_crews_rep_ranking(self):
        t = self.r["full"]["text"]
        self.assertIn("Crew ranking \u00b7 by Rep", t)
        self.assertIn("Ranked by Rep: events held, guests welcomed, participation, challenges, competition and collaborations. Not by size.", t)
        self.assertNotIn("by total XP", t)                                    # replaced once rep is on
        self.assertIn("crews", self.r["full"]["ids"])
        self.assertEqual(self.r["full"]["cotm"], ["Crew of the Month 2027-01: [NS] Night Shift \u00b7 201 Rep"])
        self.assertIn("(server 21:00)", t)                                    # the next event: viewer time + server time
        self.assertNotIn("Ring Rats", t.split("Crew ranking")[1].split("Ranked by Rep")[0])   # forming: not ranked
        cc = [x for x in self.r["full"]["cc"] if x[0] == "[NS]"][0]
        self.assertEqual(cc[1:], ["#E8002D", "#F2F4F7", "1px solid #F2F4F7"])   # red, light text, Known: 1 px in c2 (white)
        self.assertIn("Crew ranking starts on 2027-01-26.", self.r["norep"])
        self.assertIn("by total XP", self.r["norep"])
        self.assertEqual(self.r["nocotm"]["cotm"], [])
        self.assertIn("STUB NS 1 12 1", self.r["stubchip"])

    def test_public_card(self):
        c = self.r["card"]
        self.assertIn("AC EVO career", c)
        for x in ("Night Owl", "plate EIF 7", "[NS]", "Apex Hunter", "Courier", "Steady Hands", "1 record held now",
                  "Local Legend: Adenau Bergab, Hohe Acht Climb"):
            self.assertIn(x, c)
        self.assertNotIn("Green Light", c)                                    # the 4th chip is never shown
        self.assertNotIn("\u20ac", c)                                         # never wealth
        self.assertNotIn("AC EVO career", self.r["card61"])

    def test_no_stars_rendered(self):
        for k in ("full", "scenes"):
            self.assertIsNone(re.search(r"wanted|\u2605|\u2606", json.dumps(self.r[k], ensure_ascii=False), re.I))
        self.assertFalse(self.r["full"]["used"].get("innerHTML"))


if __name__ == "__main__":
    unittest.main()
