"""test_evo_guide.py (2026-12-21): the start page /evo/guide and evo_guide.py (the prices the public career passes on).

  * the short part comes first, every old chapter is still there, folded, and every #link on our pages and in the app
    points at something on the page;
  * the numbers written in the page are the config's, and the page script puts the live ones in (node, small fake DOM);
  * the search finds answers in English and Spanish; every text of the page has Spanish.
Run: python run_test.py test_evo_guide"""
import copy
import html
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_career as ec  # noqa: E402
import evo_guide  # noqa: E402
import evo_rp  # noqa: E402

NODE = shutil.which("node")
VOID = {"meta", "link", "br", "img", "input", "hr"}


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


PAGE = read("evo-guide.html")
BODY = PAGE[PAGE.index("<main"):PAGE.index("</main>")]


def config():
    with open(os.path.join(HERE, "career_config.json"), encoding="utf-8") as f:
        c = json.load(f)
    return ec.merged_config(c)


def career():
    """The public career's parts the page reads, from the real engine's own rules (roleplay as it runs live: 10 jobs)."""
    c = config()
    r = evo_rp.rules({"enabled": True, "jobs": {"daily_cap": 10}})
    doc = ec.rp_rules_doc(c, r, {}, 100)
    return {"earn": ec.rules(c)["earn"], "roleplay": evo_guide.pay(doc)}


class Tree(html.parser.HTMLParser):
    """The page as a list of nodes for the fake DOM: tag, attributes, parent, texts in order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.nodes, self.stack = [], [None]

    def add(self, **n):
        n["parent"] = self.stack[-1]
        self.nodes.append(n)
        return len(self.nodes) - 1

    def handle_starttag(self, tag, attrs):
        i = self.add(tag=tag, attrs={k: v or "" for k, v in attrs})
        if tag not in VOID:
            self.stack.append(i)

    def handle_endtag(self, tag):
        if tag not in VOID:
            self.stack.pop()

    def handle_data(self, data):
        self.add(text=data)


class PageTest(unittest.TestCase):
    def test_the_short_part_comes_first(self):
        order = [BODY.index('<section id="%s">' % i) for i in ("start", "first10", "income", "costs", "faq", "details")]
        self.assertEqual(order, sorted(order))
        self.assertLess(order[-1], BODY.index('<details class="chap"'))
        start = BODY[order[0]:order[1]]
        self.assertEqual(start.count("<li>"), 3)

    def test_every_chapter_is_folded_and_listed(self):
        chaps = re.findall(r'<details class="chap"([^>]*)><summary>.*?</summary>\n<section id="([a-z0-9]+)"([^>]*)>', BODY)
        self.assertEqual([x[1] for x in chaps], [
            "new62", "new61", "server", "earn", "ranks", "progress", "contracts", "achievements", "garage", "cars", "packs",
            "bets", "backs", "drag", "story", "medals", "weekly", "challenges", "sponsors", "club", "crews", "roleplay",
            "police", "fair"])
        toc = re.search(r'<nav class="toc".*?</nav>', BODY, re.S).group(0)
        self.assertEqual(re.findall(r'href="#([a-z0-9]+)"', toc), [x[1] for x in chaps])
        for wrap, sid, own in chaps:             # a chapter that waits for its part: its fold waits too
            self.assertEqual(re.findall(r'data-p62="\w+" hidden', wrap), re.findall(r'data-p62="\w+" hidden', own), sid)

    def test_every_link_lands(self):
        ids = re.findall(r'\sid="([^"]+)"', BODY)
        self.assertEqual(len(ids), len(set(ids)))
        for x in re.findall(r'href="#([^"]*)"', BODY):
            self.assertIn(x, ids)
        for name in ("evo-me.html", "evo-map.html", "evo-phone.html", "evo-crew.html", "leaderboards.html", "evo-link.html",
                     "evo_drift.py", "evo_rp_app.py", "evo_menu2.py", "server.py"):
            for x in re.findall(r"/evo/guide#([a-z0-9]+)", read(name)):
                self.assertIn(x, ids, name)

    def test_spanish_is_complete(self):
        es = json.loads(re.search(r"var ES=(\{.*?\});\n", PAGE, re.S).group(1).replace("<\\/", "</"))
        with open(os.path.join(HERE, "i18n", "web", "out_guide.json"), encoding="utf-8") as f:
            known = json.load(f)
        with open(os.path.join(HERE, "i18n", "web", "out_guide_start.json"), encoding="utf-8") as f:
            known.update(json.load(f))
        for more in ("out_missions.json", "out_routes.json"):       # the feature chapters bring their own words
            with open(os.path.join(HERE, "i18n", "web", more), encoding="utf-8") as f:
                known.update({k: v for k, v in json.load(f).items() if k not in known})
        t = Tree()
        t.feed(PAGE[PAGE.index("<body>"):PAGE.index("<!-- i18n-es:start -->")])
        inside = {i for i, n in enumerate(t.nodes) if n.get("tag") in ("script", "style")}
        texts = [n["text"] for n in t.nodes if "text" in n and n["parent"] not in inside]
        texts += [n["attrs"][a] for n in t.nodes for a in ("title", "placeholder", "aria-label") if a in n.get("attrs", {})]
        for s in texts:
            s = re.sub(r"\s+", " ", s).strip()
            if re.search(r"[A-Za-z]{2}", s):
                self.assertIn(s, known)
                if known[s] != s:
                    self.assertEqual(es.get(s), known[s])

    def test_written_numbers_are_the_configs(self):
        c, r = config(), career()["roleplay"]
        types = lambda b: [t["money"] for t in c[b]["types"].values() if t.get("weight", 1) or b == "weekly"]
        want = {"finish": c["finish"]["money"], "first": c["new_route"]["money"], "pb": c["personal_best"]["money"],
                "record": c["route_record"]["money"], "win": c["race_win"]["money"], "beat": c["race_per_driver_beaten"]["money"],
                "drag": c["drag_win"]["money"], "first_total": c["finish"]["money"] + c["new_route"]["money"],
                "job_km": r["jobs"]["delivery"]["per_km"], "job_stop": r["jobs"]["delivery"]["per_drop"],
                "taxi_km": r["jobs"]["taxi"]["per_km"], "jobs_cap": 10, "fuel": r["fuel"]["price_per_l"],
                "course": r["licence"]["course_fee"], "fine_min": r["fines"][0]["money"], "fine_max": r["fines"][-1]["money"],
                "bust_min": r["police"]["bust_fine"][0], "bust_max": r["police"]["bust_fine"][-1]}
        want.update({"fine%d" % i: b["money"] for i, b in enumerate(r["fines"])})
        got = re.findall(r'data-n="(\w+)">([^<]*)<', BODY)
        self.assertGreater(len(got), 30)
        for k, text in got:
            n = float(re.search(r"[\d.,]*\d", html.unescape(text)).group(0).replace(",", ""))
            if k.endswith("_xp"):
                continue
            self.assertEqual(n, want[k], k)
        for block, sec in (("contracts", "contracts"), ("weekly", "weekly")):
            row = re.search(r'href="#%s">[^<]*</a></td><td class="n">([^<]*)<' % sec, BODY).group(1)
            m = types(block)
            self.assertEqual(html.unescape(row), "€{:,}–{:,}".format(min(m), max(m)))


class PayTest(unittest.TestCase):
    def test_only_the_numbers(self):
        p = career()["roleplay"]
        self.assertEqual(p["jobs"], {"delivery": {"per_km": 90, "per_drop": 60}, "taxi": {"per_km": 110, "night_pct": 30},
                                     "daily_cap": 10})
        self.assertEqual(p["police"], {"bust_fine": [300, 700, 1200]})
        self.assertEqual(evo_guide.pay(copy.deepcopy(p)), p)          # the box filters home's filtered copy again
        self.assertLess(len(json.dumps(p)), 600)

    def test_junk(self):
        for v in (None, [], "x", {"jobs": 3, "fines": "x", "fuel": {"price_per_l": "1"}, "police": {"bust_fine": [1, "x"]}},
                  {"fuel": {"price_per_l": 10 ** 400}},
                  {"fuel": {"price_per_l": float("nan")}, "licence": {"points": True, "course_fee": -5}, "name": "Anna"}):
            p = evo_guide.pay(v)
            self.assertEqual((p["fuel"], p["licence"], p["police"], p["fines"]), ({}, {}, {}, []))
            self.assertNotIn("Anna", json.dumps(p))


HARNESS = r"""
const fs=require('fs');const A=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
class N{constructor(tag,attrs){this.nodeName=(tag||'#text').toUpperCase();this.nodeType=tag?1:3;this.a=Object.assign({},attrs);this.kids=[];
  this.parentNode=null;this.open='open' in this.a;this.hidden='hidden' in this.a;this.value='';this.ev={};this.scrolled=0;
  const s=new Set((this.a['class']||'').split(/\s+/).filter(Boolean));
  this.classList={add:x=>s.add(x),contains:x=>s.has(x),toggle:(x,on)=>{on?s.add(x):s.delete(x);}};}
 get id(){return this.a.id||'';}
 get href(){return this.a.href;} set href(v){this.a.href=v;}
 get firstChild(){return this.kids[0]||null;} get lastChild(){return this.kids[this.kids.length-1]||null;}
 get nextSibling(){const k=this.parentNode.kids;return k[k.indexOf(this)+1]||null;}
 getAttribute(k){return k in this.a?this.a[k]:null;} hasAttribute(k){return k in this.a;} setAttribute(k,v){this.a[k]=v;}
 appendChild(x){x.parentNode=this;this.kids.push(x);} removeChild(x){this.kids.splice(this.kids.indexOf(x),1);}
 get textContent(){return this.nodeType===3?this.nodeValue:this.kids.map(k=>k.textContent).join('');}
 set textContent(v){this.kids=[];const t=new N();t.nodeValue=v;this.appendChild(t);}
 scrollIntoView(){this.scrolled++;} addEventListener(k,f){this.ev[k]=f;}
 one(q){const m=q.match(/^([a-z]+)?(?:#([\w-]+))?((?:\.[\w-]+)*)((?:\[[^\]]+\])*)$/);if(!m)throw new Error('selector '+q);
  if(this.nodeType!==1||(m[1]&&this.nodeName!==m[1].toUpperCase())||(m[2]&&this.id!==m[2]))return false;
  if(!m[3].split('.').filter(Boolean).every(c=>this.classList.contains(c)))return false;
  return (m[4].match(/\[[^\]]+\]/g)||[]).every(t=>{const x=t.match(/^\[([\w-]+)(?:(\*|\^)?="([^"]*)")?\]$/);if(x[1]==='open')return this.open;
   const v=this.getAttribute(x[1]);return v!==null&&(x[3]===undefined||(x[2]==='*'?v.includes(x[3]):x[2]==='^'?v.startsWith(x[3]):v===x[3]));});}
 is(q){const p=q.split(' ');if(!this.one(p.pop()))return false;let e=this.parentNode;
  while(p.length){const w=p.pop();while(e&&!e.one(w))e=e.parentNode;if(!e)return false;e=e.parentNode;}return true;}
 querySelectorAll(q){const out=[];const go=n=>n.kids.forEach(k=>{if(k.nodeType===1&&k.is(q))out.push(k);go(k);});go(this);return out;}
 querySelector(q){return this.querySelectorAll(q)[0]||null;}}
const root=new N('html'),made=[];
A.nodes.forEach(n=>{const e=new N(n.tag,n.attrs);if(!n.tag)e.nodeValue=n.text;(n.parent===null?root:made[n.parent]).appendChild(e);made.push(e);});
const document={documentElement:root,body:root.querySelector('body'),ev:{},querySelector:q=>root.querySelector(q),querySelectorAll:q=>root.querySelectorAll(q),
 getElementById:i=>root.querySelectorAll('[id="'+i+'"]')[0]||null,createElement:t=>new N(t),addEventListener(k,f){this.ev[k]=f;}};
const window={ev:{},addEventListener(k,f){this.ev[k]=f;}},location={hash:A.hash||''};
if(A.early)window.evoGuideCareer=A.career;
new Function('window','document','location','setTimeout','clearTimeout',A.src)(window,document,location,f=>{f();return 1;},()=>{});
const D=document,on=()=>D.querySelectorAll('#faq details.faq').filter(f=>!f.classList.contains('off')&&!f.hidden),
 q=f=>f.querySelector('summary').textContent,open=()=>D.querySelectorAll('.chap[open]').map(c=>c.querySelector('section').id);
const out={start:on().map(q),open0:open(),scroll0:D.querySelectorAll('[id]').concat(D.querySelectorAll('.chap')).filter(x=>x.scrolled).length};
out.dl=D.querySelector('[data-dl]').href;
out.search={};A.words.forEach(w=>{const b=D.getElementById('q');b.value=w;b.ev.input();
 out.search[w]={q:on().map(q),chap:D.querySelectorAll('#q-in a').map(a=>a.href),none:D.getElementById('q-none').classList.contains('on')};});
const chip=g=>D.querySelector('#q-groups button[data-g="'+g+'"]');
chip('jobs').ev.click();out.jobs=on().length;out.cleared=D.getElementById('q').value;chip('all').ev.click();out.all=on().length;
out.go={};A.go.forEach(h=>{location.hash='#'+h;window.ev.hashchange();out.go[h]=open();});
if(!A.early)window.evoGuideLive(A.career);
out.n=D.querySelectorAll('[data-n]').map(e=>[e.a['data-n'],e.textContent]);
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node is not installed: the script checks need it")
class ScriptTest(unittest.TestCase):
    def run_page(self, **kw):
        t = Tree()
        t.feed(PAGE[PAGE.index("<body>"):PAGE.index("<!-- i18n-es:start -->")])
        if kw.pop("all_open", False):                # every part open, as the other script leaves it
            for n in t.nodes:
                if "data-p62" in n.get("attrs", {}):
                    n["attrs"].pop("hidden", None)
        src = re.findall(r"<script>\n(.*?)</script>", PAGE, re.S)[1]
        arg = dict({"nodes": t.nodes, "src": src, "career": None, "words": [], "go": []}, **kw)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            js, aj = os.path.join(d, "h.js"), os.path.join(d, "a.json")
            with open(js, "w", encoding="utf-8") as f:
                f.write(HARNESS)
            with open(aj, "w", encoding="utf-8") as f:
                json.dump(arg, f)
            r = subprocess.run([NODE, js, aj], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)

    def test_answers_and_search(self):
        o = self.run_page(all_open=True, words=["fuel", "GASOLINA", "job pay", "Policía", "Tankerkoenig", "zzqx", "rennsport"])
        self.assertTrue(8 <= len(o["start"]) <= 18, len(o["start"]))
        s = o["search"]
        self.assertIn("How much does fuel cost?", s["fuel"]["q"])
        self.assertIn("How much does fuel cost?", s["GASOLINA"]["q"])
        self.assertIn("Why did my job not pay?", s["job pay"]["q"])
        self.assertIn("How do I play as police?", s["Policía"]["q"])
        self.assertIn("#roleplay", s["fuel"]["chap"])
        self.assertEqual(s["rennsport"]["q"], [])
        self.assertIn("#server", s["rennsport"]["chap"])
        self.assertEqual((s["zzqx"]["q"], s["zzqx"]["chap"], s["zzqx"]["none"]), ([], [], True))
        self.assertFalse(s["fuel"]["none"])
        self.assertEqual(o["cleared"], "")
        self.assertGreater(o["jobs"], 5)
        self.assertGreater(o["all"], 35)

    def test_closed_parts_are_not_found(self):
        o = self.run_page(words=["day pass"])
        self.assertNotIn("Is a day pass charged automatically?", o["search"]["day pass"]["q"])

    def test_links_open_their_chapter(self):
        o = self.run_page(hash="#backs", go=["roleplay", "fuel", "crews", "faq", "nothing"])
        self.assertEqual((o["open0"], o["scroll0"]), (["backs"], 1))
        self.assertEqual(o["go"], {"roleplay": ["roleplay"], "fuel": ["roleplay"], "crews": ["crews"], "faq": ["crews"],
                                   "nothing": ["crews"]})
        s = PAGE[PAGE.index("function show(f){"):]      # the parts script scrolls to the fold too, not under its title
        self.assertIn("if(t&&t.parentNode&&t.parentNode.nodeName==='DETAILS')t=t.parentNode;", s[:900])
        self.assertRegex(o["dl"], r"^https://downloads\.chilleddvs\.com/downloads/evo/ChilledDVS-Drift-v[\d.]+\.zip")

    def test_live_numbers(self):
        written = self.run_page()["n"]
        self.assertEqual(self.run_page(career=career())["n"], written)          # today's config: nothing changes
        self.assertEqual(self.run_page(career={"earn": "x", "roleplay": []})["n"], written)
        c = career()
        for e in c["earn"]:
            e["money"], e["xp"] = e["money"] + 1000, e["xp"] + 7
        c["roleplay"]["fuel"]["price_per_l"] = 2.1
        c["roleplay"]["fines"][-1]["money"] = 1550
        c["roleplay"]["jobs"]["daily_cap"] = 12
        for early in (False, True):              # the answer may come before or after this script
            n = dict(self.run_page(career=c, early=early)["n"])
            self.assertEqual((n["finish"], n["first"], n["first_total"]), ("€1,400", "+€1,250", "€2,650"))
            self.assertEqual((n["fuel"], n["fine_max"], n["fine4"], n["jobs_cap"], n["finish_xp"]),
                             ("€2.10", "1,550", "€1,550", "12", "17"))
        for k, v in (("fuel", "€2.10"), ("jobs_cap", "12")):       # the same number everywhere on the page, chapters too
            got = {x[1] for x in self.run_page(career=c)["n"] if x[0] == k}
            self.assertEqual(got, {v})
        self.assertNotIn("&euro;1.89 a litre", BODY)

    def test_police_answer_names_what_you_need(self):
        self.assertIn('<span data-p62-pre="e">You need 300 XP and a valid licence.</span>', BODY)


if __name__ == "__main__":
    unittest.main()
