"""Crews 2.0 page tests (6.2, 2026-12-20, B3): evo-crew-emblem-v1.js, evo-crew.html and the crews 2.0 hunks of evo-map.html.

Static checks (always): the emblem data embedded byte for byte with EMBLEM_SHA, the chip text colours of evo_crews, crew
texts only as text nodes, no police state on the public crew page or in the map hunks (D8h), the map hunks sit
between even crews 2.0 markers, at most 2 crew events, #pick writes evo_pick.
Behaviour checks (when Node is installed): the page scripts run in a small fake DOM against the crews_* fixtures
(no browser, no network, no site import).

Run (idle priority): python -m unittest test_crews2_pages -q
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures62")
STEAM = re.compile(r"7656119\d{10}")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load("evo_crews_b3p", os.path.join(HERE, "evo_crews.py"))


def _read(name):
    with open(os.path.join(HERE, name), encoding="utf-8", newline="") as f:
        return f.read()


def _fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def _node():
    for c in (shutil.which("node"), r"C:\Program Files\nodejs\node.exe"):
        if c and os.path.exists(c):
            return c
    return None


NODE = _node()
POLICE = re.compile(r"\u2605|&#9733;|\\u2605|wanted|stars\(", re.I)

# A fake DOM: enough of document, window, canvas and fetch for the three scripts. Prints one JSON object.
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [mode, htmlPath, jsPath, dataPath] = process.argv.slice(2);
const html = (htmlPath ? fs.readFileSync(htmlPath, 'utf8') : '').replace(/<!-- i18n-es:start -->[\s\S]*?<!-- i18n-es:end -->\r?\n?/, '');   // the Spanish block has its own test
const data = JSON.parse(fs.readFileSync(dataPath, 'utf8'));
const out = {errors: [], fetches: [], posts: [], replace: [], storage: {}, innerHTML: 0};
class Txt { constructor(t){ this.nodeType = 3; this.textContent = String(t); } }
class El {
  constructor(tag, id){ this.nodeType = 1; this.tagName = String(tag).toUpperCase(); this.id = id || ''; this.kids = [];
    this.style = {}; this.attrs = {}; this.ls = {}; this.hidden = false; this.className = ''; this.disabled = false;
    this.value = ''; this.type = ''; this.title = ''; this.href = ''; this.width = 0; this.height = 0; }
  get textContent(){ return this.kids.map(k => k.textContent).join(''); }
  set textContent(v){ this.kids = (v === '' || v == null) ? [] : [new Txt(v)]; }
  set innerHTML(v){ out.innerHTML += 1; this.kids = v ? [new Txt(v)] : []; }
  get innerHTML(){ out.innerHTML += 1; return this.textContent; }
  get firstChild(){ return this.kids[0] || null; }
  get lastChild(){ return this.kids[this.kids.length - 1] || null; }
  get children(){ return this.kids.filter(k => k.nodeType === 1); }
  append(...ns){ for (const n of ns) this.kids.push(n && n.nodeType ? n : new Txt(n)); }
  appendChild(n){ this.kids.push(n); return n; }
  setAttribute(k, v){ this.attrs[k] = String(v); }
  getAttribute(k){ return k in this.attrs ? this.attrs[k] : null; }
  addEventListener(t, f){ (this.ls[t] = this.ls[t] || []).push(f); }
  fire(t, e){ for (const f of (this.ls[t] || [])) f(Object.assign({preventDefault(){}, key: '', pointerId: 1, clientX: 0,
    clientY: 0, deltaY: 0, deltaMode: 0, target: this}, e || {})); }
  getContext(){ return CTX; }
  getBoundingClientRect(){ return {left: 0, top: 0, width: 800, height: 600}; }
  setPointerCapture(){}
  closest(){ return null; }
  all(){ const r = [this]; for (const k of this.kids) if (k.nodeType === 1) r.push(...k.all()); return r; }
}
const CTX = new Proxy({}, {get(t, k){ if (k === 'measureText') return () => ({width: 10}); if (k in t) return t[k]; return () => {}; },
                           set(t, k, v){ t[k] = v; return true; }});
const reg = {};
const tagRe = /<([a-zA-Z0-9]+)\b([^>]*?)\sid="([^"]+)"([^>]*)>/g;
let m;
while ((m = tagRe.exec(html))) {
  const e = new El(m[1], m[3]), attrs = ' ' + m[2] + ' ' + m[4] + ' ';
  e.hidden = /\shidden[\s>]/.test(attrs); e.disabled = /\sdisabled[\s>]/.test(attrs);
  reg[m[3]] = e;
}
if (reg.scale) reg.scale.kids = [new El('i'), new El('span')];
let rafs = [];
const loc = {search: data.search || '', hash: data.hash || '', pathname: '/evo/page', href: ''};
const win = {location: loc, devicePixelRatio: 1, _ls: {},
  history: {replaceState(s, t, u){ u = String(u); out.replace.push(u); loc.hash = u.charAt(0) === '#' ? u : ''; }},
  localStorage: {setItem(k, v){ out.storage[k] = String(v); }, getItem(k){ return k in out.storage ? out.storage[k] : null; }},
  addEventListener(t, f){ (win._ls[t] = win._ls[t] || []).push(f); },
  setTimeout(){ return 1; }, clearTimeout(){},
  requestAnimationFrame(f){ rafs.push(f); return rafs.length; },
  confirm(){ return true; }, console, URLSearchParams,
  fetch(url, opts){ url = String(url); out.fetches.push(url); if (opts && opts.method === 'POST') out.posts.push(JSON.parse(opts.body));
    const r = respond(url); return Promise.resolve({status: r[0], ok: r[0] >= 200 && r[0] < 300,
      json: () => Promise.resolve(JSON.parse(JSON.stringify(r[1]))), headers: {get: () => null}}); }};
const doc = {hidden: false, title: '', _ls: {},
  getElementById: id => reg[id] || null, createElement: t => new El(t), createElementNS: (ns, t) => new El(t),
  addEventListener(t, f){ (doc._ls[t] = doc._ls[t] || []).push(f); }};
win.document = doc; win.window = win;
const NOW = Math.floor(Date.now() / 1000);
function respond(url){
  if (url.startsWith('/api/evo-crew?')) return [data.crew_status || 200, data.crew_answer || {}];
  if (url === '/api/evo-me') return [401, {signed_in: false}];
  if (url === '/api/evo-action') return [200, {ok: true, item: {id: 'a1'}}];
  if (url === '/evo/world.json') return [200, {roads: [{c: 2, pts: [[0, 0], [2000, 0], [2000, 2000]]}], places: [], fuel: [], cameras: [], pois: []}];
  if (url === '/api/evo-live') return [200, {ok: true, server_time: NOW, ttl_s: 30, drivers: [],
    events: (data.events || []).map(e => Object.assign({}, e, {t: NOW + e.dt}))}];
  if (url.startsWith('/api/evo-leaderboard')) return [200, {career: {crews: {rules: {v2: {zones: data.zones || []}}}}}];
  return [404, {}];
}
function flush(n){ let p = Promise.resolve(); for (let i = 0; i < (n || 30); i++) p = p.then(() => new Promise(r => setImmediate(r))); return p; }
function frames(){ const f = rafs; rafs = []; for (const cb of f) cb(); }
function el2(e){ return e ? {tag: e.tagName, attrs: e.attrs, style: e.style, text: e.textContent, className: e.className,
  kids: e.children.map(el2)} : null; }
const ctx = vm.createContext(win);
(async () => {
  try {
    if (jsPath) vm.runInContext(fs.readFileSync(jsPath, 'utf8'), ctx, {filename: 'evo-crew-emblem-v1.js'});
    const scripts = []; const re = /<script>([\s\S]*?)<\/script>/g; let s;
    while ((s = re.exec(html))) scripts.push(s[1]);
    for (const code of scripts) vm.runInContext(code, ctx, {filename: mode + '.js'});
    await flush();
    if (mode === 'emblem') {
      const E = win.crewEmblemSVG, C = win.crewChip, r = {};
      r.dark = el2(E({shape: 'hex', glyph: 'bolt', c1: 15, c2: 12}, 'NS', 120));
      r.light = el2(E({shape: 'shield', glyph: 'piston', c1: 1, c2: 12}, 'NS', 48));
      r.small = el2(E({shape: 'shield', glyph: 'piston', c1: 1, c2: 12}, 'NS', 32));
      r.badtag = el2(E({shape: 'round', glyph: 'arrow', c1: 1, c2: 15}, '<b>NS</b>', 120));
      r.junk = el2(E({shape: 'nope', glyph: 'nope', c1: 3, c2: 3}, '', 64));
      r.chips = [0, 1, 2, 3, 4, 5].map(t => el2(C('NS', 1, 15, t)));
      r.chipDark = el2(C('NS', 14, 12, 0));
      r.noTag = [C('', 1, 15, 0), C('<x>', 1, 15, 0), C('abcde', 1, 15, 0)];
      r.edges = Array.from({length: 16}, (_, i) => win.crewRingEdge(i));
      r.sha = win.CREW_EMBLEM_SHA; r.pairs = win.crewEmblemData().pairs.length;
      out.result = r;
    } else if (mode === 'crew') {
      const ids = {}; for (const [k, e] of Object.entries(reg)) ids[k] = {hidden: e.hidden, text: e.textContent};
      out.ids = ids; out.title = doc.title;
      out.members = reg.members.children.map(li => li.textContent);
      out.next = reg.next.children.map(li => li.textContent);
      out.results = reg.results.children.map(li => li.textContent);
      out.bars = reg.bars.children.length; out.joinHref = reg.joinBtn.href; out.joinText = reg.joinBtn.textContent;
      out.emb = reg.emb.children.map(el2);
      out.chip = (reg.line.children.filter(c => c.className === 'crew-chip')[0] || null) && el2(reg.line.children[0]);
      out.textNodes = reg.name.kids.map(k => k.nodeType); out.rulesKids = reg.rules.kids.map(k => k.nodeType);
      out.report = reg.repWhy.children.map(o => [o.value, o.disabled]);
      reg.repOpen.fire('click'); await flush();
      out.repMsg = reg.repMsg.textContent;
      out.alltext = Object.values(reg).map(e => e.textContent).join('\n');
    } else if (mode === 'map') {
      frames();
      out.side = reg.crewEv.children.map(li => li.textContent);
      out.sideHidden = reg.crewEvBox.hidden;
      out.clickLine = reg.ceClick ? reg.ceClick.hidden : null;
      out.chips = reg.crewEv.children.map(li => li.children[0].style);
      out.pickHidden = reg.pickBar.hidden; out.pickHead = reg.pickHead.textContent;
      for (const [x, y] of (data.clicks || [])) {
        reg.map.fire('pointerdown', {clientX: x, clientY: y}); reg.map.fire('pointerup', {clientX: x, clientY: y});
      }
      out.pickPts = reg.pickPts.textContent; out.hints = reg.pickHints.children.map(li => li.textContent);
      out.useDisabled = reg.pickUse.disabled;
      reg.pickUse.fire('click');
      out.saved = !reg.pickSaved.hidden;
      reg.pickCancel.fire('click'); frames();
      out.pickHiddenAfter = reg.pickBar.hidden;
      reg.map.fire('pointerdown', {clientX: 400, clientY: 300}); reg.map.fire('pointerup', {clientX: 400, clientY: 300});
      out.href = loc.href;
      out.alltext = Object.values(reg).map(e => e.textContent).join('\n');
    }
  } catch (e) { out.errors.push(String(e && e.stack || e)); }
  process.stdout.write(JSON.stringify(out));
})();
"""


def run_node(mode, html=None, js=None, data=None):
    with tempfile.TemporaryDirectory() as tmp:
        h = os.path.join(tmp, "harness.js")
        d = os.path.join(tmp, "data.json")
        with open(h, "w", encoding="utf-8") as f:
            f.write(HARNESS)
        with open(d, "w", encoding="utf-8") as f:
            json.dump(data or {}, f)
        args = [NODE, h, mode, os.path.join(HERE, html) if html else "", os.path.join(HERE, js) if js else "", d]
        p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if p.returncode != 0:
        raise AssertionError(p.stderr[-2000:])
    return json.loads(p.stdout)


def strip_hunks(text, html_marker, js_marker):
    """The file with every marker-bracketed block (markers included) removed."""
    out, inside = [], None
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if s in (html_marker, js_marker):
            inside = None if inside == s else (s if inside is None else inside)
            continue
        if inside is None:
            out.append(line)
    return "".join(out)


def hunks(text, html_marker, js_marker):
    blocks, cur, inside = [], [], None
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if s in (html_marker, js_marker):
            if inside is None:
                inside, cur = s, []
            elif inside == s:
                blocks.append("".join(cur))
                inside = None
            continue
        if inside is not None:
            cur.append(line)
    return blocks


# ------------------------------------------------------------------------------------------------- the emblem script
class EmblemScriptTest(unittest.TestCase):
    def setUp(self):
        self.js = _read("evo-crew-emblem-v1.js")

    def test_embedded_data_is_the_canonical_json(self):
        m = re.search(r"/\*emblem-json\*/(.*?)/\*end-emblem-json\*/", self.js, re.S)
        self.assertIsNotNone(m)
        raw = m.group(1).encode("utf-8")
        self.assertEqual(len(raw), 8590)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), M.EMBLEM_SHA)
        self.assertEqual(m.group(1), M.canonical(M.emblem_doc()))
        self.assertIn("var SHA='%s';" % M.EMBLEM_SHA, self.js)

    def test_chip_colours_follow_the_engine(self):
        m = re.search(r"var CHIP_TEXT=(\[[^\]]*\]);", self.js)
        self.assertEqual(json.loads(m.group(1)), [M.chip_text_colour(i) for i in range(16)])

    def test_tag_only_through_text_content(self):
        code = self.js.split("/*end-emblem-json*/", 1)[1]
        self.assertNotRegex(code, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function")
        self.assertIn("t.textContent=tag;", code)
        self.assertIn("TAG_RE=/^[A-Z0-9]{1,4}$/", code)
        self.assertIsNone(POLICE.search(code))

    def test_file_is_lf_and_ascii_outside_the_data(self):
        with open(os.path.join(HERE, "evo-crew-emblem-v1.js"), "rb") as f:
            raw = f.read()
        self.assertNotIn(b"\r", raw)
        raw.decode("ascii")

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_drawing_in_a_fake_dom(self):
        r = run_node("emblem", js="evo-crew-emblem-v1.js")
        self.assertEqual(r["errors"], [])
        res, doc = r["result"], M.emblem_doc()
        self.assertEqual((res["sha"], res["pairs"]), (M.EMBLEM_SHA, 132))

        def polys(svg):
            return [k["attrs"]["fill"] for k in svg["kids"] if k["tag"] == "POLYGON"]

        def texts(svg):
            return [k["text"] for k in svg["kids"] if k["tag"] == "TEXT"]

        pal = doc["palette"]
        dark = res["dark"]                       # graphite/black shape: the silver edge first, then shape and symbol
        self.assertEqual((dark["attrs"]["width"], dark["attrs"]["viewBox"]), ("120", "0 0 100 100"))
        want = ["#AEB7C2", pal[15]] + [pal[12] if role == "g" else pal[15] for role, _ in doc["glyphs"]["bolt"]]
        self.assertEqual(polys(dark), want)
        self.assertEqual(texts(dark), ["NS"])
        light = res["light"]
        self.assertEqual(polys(light)[0], pal[1])
        self.assertEqual(len(polys(light)), 1 + len(doc["glyphs"]["piston"]))
        self.assertEqual(texts(light), ["NS"])                      # 48 px: the tag shows
        self.assertEqual(texts(res["small"]), [])                   # 32 px: no tag
        self.assertEqual(texts(res["badtag"]), [])                  # not a tag: never drawn
        junk = res["junk"]                                          # unknown pieces: shield, bolt, c2 = black
        self.assertEqual(len(polys(junk)), 1 + len(doc["glyphs"]["bolt"]))
        self.assertEqual(polys(junk)[0], pal[3])
        text_el = [k for k in res["dark"]["kids"] if k["tag"] == "TEXT"][0]
        self.assertEqual(text_el["attrs"]["y"], str(doc["layout"]["hex"]["tag_y"]))
        # chips: [TAG], background c1, the engine's text colour, tier outlines of D6
        c0 = res["chips"][0]
        self.assertEqual(c0["text"], "[NS]")
        self.assertEqual((c0["style"]["background"], c0["style"]["color"]), (pal[1], M.chip_text_colour(1)))
        self.assertNotIn("outline", c0["style"])
        outlines = [c["style"].get("outline") for c in res["chips"][1:]]
        self.assertEqual(outlines, ["1px solid " + pal[15], "2px solid " + pal[15], "2px solid #AEB7C2",
                                    "2px solid #F5C542", "3px solid #F5C542"])
        self.assertIn("700", res["chips"][0]["style"]["font"])
        self.assertEqual(res["chipDark"]["style"]["border"], "1px solid #AEB7C2")
        self.assertEqual(res["noTag"], [None, None, None])
        self.assertEqual(res["edges"], [M.chip_text_colour(i) for i in range(14)] + ["#AEB7C2", "#AEB7C2"])


# ------------------------------------------------------------------------------------------------- the crew page
class CrewPageTest(unittest.TestCase):
    def setUp(self):
        self.html = _read("evo-crew.html")
        page = _fixture("crews_page.json")
        self.answer = {"crew": page["crew"], "page": page["page"]}

    def test_no_police_state_and_no_markup_from_data(self):
        self.assertIsNone(POLICE.search(self.html))                          # D8h
        self.assertNotRegex(self.html, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(")
        self.assertIn(".txt{overflow-wrap:anywhere;unicode-bidi:isolate}", self.html)
        self.assertIn('<script src="/evo-crew-emblem-v1.js"></script>', self.html)
        self.assertIsNone(STEAM.search(self.html))

    def test_the_url_carries_only_the_crew_id(self):
        self.assertIn("fetch('/api/evo-crew?id='+ID,", self.html)
        self.assertIn("b.href='/evo/me#crew='+ID;", self.html)
        self.assertNotRegex(self.html, r"history\.(push|replace)State|location\.(hash|search|href)\s*=")
        self.assertIn("/^[0-9a-f]{10}$/.test(v)?v:''", self.html)

    def test_sections_in_the_e6_order(self):
        order = ["sAbout", "sRules", "sMembers", "sNext", "sResults", "sRep", "sJoin", "sReport"]
        pos = [self.html.index(f'id="{s}"') for s in order]
        self.assertEqual(pos, sorted(pos))

    def test_texts_promise_only_what_the_server_sees(self):
        """2026-12-20 (6.2) review: the site cuts acts below 20 (and pages_doc trims to 10, 5, 0), attendance is seen
        only through the app's position posts, and the name switch has a different label in the app and on the site."""
        self.assertNotIn("the last 20", self.html)
        self.assertIn("keep the app running: the server sees you at the place only through the app", self.html)
        self.assertIn("only when they chose to show it in their crew settings", self.html)

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_the_fixture_page(self):
        r = run_node("crew", html="evo-crew.html", js="evo-crew-emblem-v1.js",
                     data={"search": "?id=a1b2c3d4e5", "crew_answer": self.answer})
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["innerHTML"], 0)
        self.assertEqual(r["fetches"][:1], ["/api/evo-crew?id=a1b2c3d4e5"])
        ids = r["ids"]
        for s in ("hero", "sAbout", "sRules", "sMembers", "sNext", "sResults", "sRep", "sJoin", "sReport"):
            self.assertFalse(ids[s]["hidden"], s)
        self.assertTrue(ids["msg"]["hidden"])
        self.assertEqual(ids["name"]["text"], "Night Shift")
        self.assertEqual(r["title"], "Night Shift - ChilledDVS EVO crew")
        self.assertEqual(r["members"], ["Bossdriver_a", "Officerdriver_b", "Trialdriver_c"])   # custom title: Founder only
        self.assertEqual(len(r["next"]), 1)
        self.assertIn("Friday meet", r["next"][0])
        self.assertIn("(server 21:00)", r["next"][0])
        self.assertEqual(len(r["results"]), 1)
        self.assertIn("6 came \u00b7 3 guests from 1 other crew", r["results"][0])
        self.assertIn("driver_b and 5 more", r["results"][0])
        self.assertEqual(r["bars"], 6)
        self.assertEqual(r["joinHref"], "/evo/me#crew=a1b2c3d4e5")
        self.assertEqual(r["emb"][0]["tag"], "SVG")
        self.assertEqual(r["emb"][0]["attrs"]["width"], "120")
        self.assertEqual(r["chip"]["text"], "[NS]")
        self.assertIn("1px solid", r["chip"]["style"]["outline"])           # tier 1: Known
        self.assertIn("Car culture & meets", ids["specs"]["text"])
        self.assertIn("Multi", ids["specs"]["text"])
        self.assertIn("169 Rep", ids["line"]["text"])
        self.assertIn("Active", ids["line"]["text"])
        self.assertEqual([w for w, dis in r["report"]], ["name", "emblem", "text", "event", "cheating", "other"])
        self.assertIn("sign in through Steam", r["repMsg"])
        self.assertIsNone(STEAM.search(r["alltext"]))
        self.assertIsNone(POLICE.search(r["alltext"]))
        self.assertTrue(all(k == 3 for k in r["textNodes"]))                  # the name is one text node

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_hostile_texts_stay_text(self):
        a = json.loads(json.dumps(self.answer))
        a["crew"]["name"] = '<img src=x onerror="alert(1)">Crew'
        a["page"]["rules"] = "Be fair.\n\u202eSTOP\u202c no ramming\n<script>alert(1)</script>"
        r = run_node("crew", html="evo-crew.html", js="evo-crew-emblem-v1.js",
                     data={"search": "?id=a1b2c3d4e5", "crew_answer": a})
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["innerHTML"], 0)
        self.assertEqual(r["ids"]["name"]["text"], a["crew"]["name"])
        self.assertEqual(r["ids"]["rules"]["text"], a["page"]["rules"])
        self.assertEqual(r["rulesKids"], [3])
        self.assertIn('class="body txt pre" id="rules"', self.html)

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_blocks_hide_when_keys_are_missing(self):
        crew = {k: v for k, v in self.answer["crew"].items() if k != "v2"}
        r = run_node("crew", html="evo-crew.html", js="evo-crew-emblem-v1.js",
                     data={"search": "?id=a1b2c3d4e5", "crew_answer": {"crew": crew, "page": {}}})
        self.assertEqual(r["errors"], [])
        ids = r["ids"]
        for s in ("hero", "sMembers", "sJoin"):
            self.assertFalse(ids[s]["hidden"], s)
        for s in ("sAbout", "sRules", "sNext", "sResults", "sRep", "sReport"):
            self.assertTrue(ids[s]["hidden"], s)
        self.assertEqual(r["members"], ["Leaderdriver_a", "Membersdriver_b, driver_c"])

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_unknown_and_bad_ids(self):
        r = run_node("crew", html="evo-crew.html", js="evo-crew-emblem-v1.js",
                     data={"search": "?id=a1b2c3d4e5", "crew_status": 404, "crew_answer": {}})
        self.assertIn("does not exist, or it has closed", r["ids"]["msg"]["text"])
        self.assertTrue(r["ids"]["hero"]["hidden"])
        r = run_node("crew", html="evo-crew.html", js="evo-crew-emblem-v1.js",
                     data={"search": "?id=../../etc&x=1", "crew_answer": self.answer})
        self.assertEqual(r["fetches"], ["/api/evo-me"])                      # no crew fetch; only the report click
        self.assertIn("No crew picked.", r["ids"]["msg"]["text"])


# ------------------------------------------------------------------------------------------------- evo-map.html hunks
class MapHunksTest(unittest.TestCase):
    H, J = "<!-- crews 2.0 -->", "// -- crews 2.0 --"

    def setUp(self):
        self.html = re.sub(r"<!-- i18n-es:start -->.*?<!-- i18n-es:end -->\n?", "", _read("evo-map.html"), flags=re.S)   # test_i18n_web

    def test_hunks_stay_between_their_markers(self):
        lines = [ln.strip() for ln in self.html.splitlines()]
        self.assertEqual(lines.count(self.H) % 2, 0)
        self.assertEqual(lines.count(self.J) % 2, 0)
        self.assertEqual((lines.count(self.H), lines.count(self.J)), (6, 2))
        # 2026-12-21: the page around the hunks was rewritten (test_evo_map_page): no longer the 6.1 file byte for byte
        self.assertNotIn("function ceTake", strip_hunks(self.html, self.H, self.J))
        self.assertNotIn("\r", self.html)

    def test_hunks_show_no_police_state_and_no_markup(self):
        blocks = hunks(self.html, self.H, self.J)
        self.assertEqual(len(blocks), 4)
        for b in blocks:
            self.assertIsNone(POLICE.search(b))                              # D8h: the stars stay the map's own
            self.assertNotRegex(b, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(")
        js = blocks[-1]
        self.assertIn("out=out.slice(0,2);", js)                             # at most 2 crew events
        self.assertIn("localStorage.setItem('evo_pick',JSON.stringify(v))", js)
        self.assertIn("/^#pick=(meet|drift|cruise)$/", js)
        self.assertIn("location.href='/evo/crew?id='+h.e.crew", js)
        self.assertIn("a.href='/evo/crew?id='+e.crew", js)

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_events_picker_and_storage(self):
        events = [
            {"id": "e1e1e1e1e1", "crew": "a1b2c3d4e5", "tag": "NS", "c1": 1, "c2": 12, "title": "Friday meet",
             "fmt": "meet", "x": 1000, "z": 1000, "r": 100, "wps": [], "start": "2027-02-19 21:00:00", "dt": 1200,
             "mins": 60},
            {"id": "e2e2e2e2e2", "crew": "b2c3d4e5f6", "tag": "RR", "c1": 1, "c2": 15, "title": "Ring run",
             "fmt": "cruise", "x": 300, "z": 300, "r": 60, "wps": [[300, 300], [600, 300], [900, 600]],
             "start": "2027-02-19 20:30:00", "dt": -600, "mins": 60},
            {"id": "e3e3e3e3e3", "crew": "c3d4e5f6a7", "tag": "ZZ", "c1": 5, "c2": 15, "title": "Late one",
             "fmt": "drift", "x": 1500, "z": 1500, "r": 200, "wps": [], "start": "2027-02-19 22:00:00", "dt": 3000,
             "mins": 60},
        ]
        r = run_node("map", html="evo-map.html", data={
            "hash": "#pick=cruise", "events": events, "zones": [[1000, 1000, 150]],
            "clicks": [[400, 300], [500, 300]]})
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["innerHTML"], 0)
        self.assertFalse(r["sideHidden"])
        self.assertIs(r["clickLine"], False)                                 # rows with a crew id: "Click a ring" shows
        self.assertEqual(len(r["side"]), 2)                                  # soonest first, at most 2
        self.assertTrue(r["side"][0].startswith("[RR]Ring run"))
        self.assertTrue(r["side"][1].startswith("[NS]Friday meet"))
        self.assertIn("on now", r["side"][0])
        self.assertIn("starts in", r["side"][1])
        self.assertEqual(r["chips"][0]["background"], "#E8002D")
        self.assertEqual(r["chips"][1]["background"], "#F2F4F7")             # same c1 as the first: shows its c2
        self.assertFalse(r["pickHidden"])
        self.assertEqual(r["pickHead"], "Pick the place \u00b7 Cruise")
        self.assertIn("1: x 1000, z 1000", r["pickPts"])
        self.assertTrue(any("no-event zone" in h for h in r["hints"]))
        self.assertTrue(any("from the nearest road" in h for h in r["hints"]))
        self.assertTrue(any("within 400 m of a crew event" in h for h in r["hints"]))
        self.assertFalse(r["useDisabled"])
        self.assertTrue(r["saved"])
        pick = json.loads(r["storage"]["evo_pick"])
        self.assertEqual(sorted(pick), ["at", "fmt", "wps", "x", "z"])
        self.assertEqual((pick["fmt"], pick["x"], pick["z"], len(pick["wps"])), ("cruise", 1000, 1000, 2))
        self.assertEqual(pick["wps"][0], [1000, 1000])
        self.assertTrue(r["pickHiddenAfter"])
        self.assertEqual(r["replace"], ["/evo/page"])                        # the picker leaves only the path
        self.assertEqual(r["href"], "/evo/crew?id=a1b2c3d4e5")               # a click on a ring opens the crew page
        self.assertIn("/api/evo-leaderboard?server=nords", r["fetches"])
        self.assertIsNone(STEAM.search(r["alltext"]))

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_rows_without_a_crew_id_promise_no_click(self):
        """2026-12-20 (6.2) review: crews2 E5 rows carry no `crew` key; then a ring opens nothing, the side list has
        no crew page link and the "Click a ring" line stays hidden."""
        events = [{"id": "e1e1e1e1e1", "tag": "NS", "c1": 1, "c2": 12, "title": "Friday meet", "fmt": "meet",
                   "x": 1000, "z": 1000, "r": 100, "wps": [], "start": "2027-02-19 21:00:00", "dt": 1200, "mins": 60}]
        r = run_node("map", html="evo-map.html", data={"events": events, "zones": [], "clicks": [[400, 300]]})
        self.assertEqual(r["errors"], [])
        self.assertFalse(r["sideHidden"])
        self.assertIs(r["clickLine"], True)
        self.assertNotIn("Crew page", r["side"][0])
        self.assertEqual(r["href"], "")                                       # the click on the ring stays on the map

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_meet_picker_takes_one_point(self):
        r = run_node("map", html="evo-map.html", data={"hash": "#pick=meet", "events": [], "zones": [],
                                                       "clicks": [[400, 300], [500, 300]]})
        self.assertEqual(r["errors"], [])
        self.assertTrue(r["sideHidden"])
        pick = json.loads(r["storage"]["evo_pick"])
        self.assertEqual(sorted(pick), ["at", "fmt", "x", "z"])
        self.assertEqual(pick["fmt"], "meet")
        self.assertNotEqual(pick["x"], 1000)                                  # the second click replaced the first


if __name__ == "__main__":
    unittest.main()
