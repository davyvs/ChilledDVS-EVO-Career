"""The public live map (evo-map.html, 2026-12-21) and what feeds it besides the drivers (evo_mapdata.py).

evo_mapdata: the fuel table for the page, from made-up player blocks. Page, static: the job places match evo_rp's tables,
every text the script writes has Spanish, no markup is built from data. Page, running (Node, the fake DOM of
test_crews2_pages): 500 drivers become bubbles and names, cars move without jumps, search, follow, cards, links, layers.

Run: python run_test.py test_evo_map_page
"""
import json
import os
import re
import subprocess
import tempfile
import unittest

import evo_mapdata as MD
import evo_rp
import test_crews2_pages as C

HERE = os.path.dirname(os.path.abspath(__file__))
NOW = 1_800_000_000
with open(os.path.join(HERE, "evo-map.html"), encoding="utf-8") as _f:
    PAGE = _f.read()
SCRIPT = next(s for s in re.findall(r"<script>([\s\S]*?)</script>", PAGE) if "var JOBAT=" in s)
HOOK = "\n/* ---------- start ---------- */"
API = ("t,fold,take,aim,pos,group,find,search,open,pick,card,share,linkOf,startFollow,stopFollow,frame,priceAt,cheapest,euro,"
       "jobLines,dropSpot,openGroup,side,ceTake,hold,getFuel,readHash,setHash,D,L,V,JOBAT,ES")


def run(code, data=None, html=PAGE):
    """`code` (an async function body) inside the page: M = its own functions, ids = elements by id."""
    hook = ("\nwindow.M={" + ",".join(API.split(",")) + ",get GR(){return GR;},get SEL(){return SEL;},get follow(){return follow;},"
            "get wants(){return wantFollow;},set FU(v){FU=v;},set FIL(v){FIL=v;},get order(){return order;}};")
    assert html.count(HOOK) == 1
    js = C.HARNESS.replace("  closest(){ return null; }", "  closest(){ return null; } contains(){ return false; } focus(){} select(){} blur(){}\n"
                           "  querySelectorAll(t){ return this.all().filter(e => e !== this && e.tagName === t.toUpperCase()); }")
    js = js.replace("  } catch (e) { out.errors", "    out.value = await vm.runInContext('(async()=>{' + data.code + '\\n})()', ctx);\n  } catch (e) { out.errors")
    js = js.replace("const doc = {hidden: false,", "win.ids = reg; win.flush = flush; win.frames = frames; win.out = out; win.origin = 'https://x.test'; loc.origin = 'https://x.test';\n"
                    "const doc = {documentElement: {lang: data.lang || 'en'}, hidden: false,")
    assert js != C.HARNESS and "data.code" in js and "documentElement" in js
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (("h.js", js), ("p.html", html.replace(HOOK, hook + HOOK)), ("d.json", json.dumps(dict(data or {}, code=code)))):
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                f.write(text)
        p = subprocess.run([C.NODE] + [os.path.join(tmp, n) for n in ("h.js",)] + ["page", os.path.join(tmp, "p.html"), "", os.path.join(tmp, "d.json")],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
    if p.returncode:
        raise AssertionError(p.stderr[-2000:])
    r = json.loads(p.stdout)
    if r["errors"]:
        raise AssertionError(r["errors"][0])
    return r["value"]


CAR = "const car=(name,x,z,o)=>Object.assign({name,x,z,h:0,v:0,car:'Test car',duty:false,wanted_stars:0,job_kind:null},o||{});"


class DataTest(unittest.TestCase):
    RULES = {"on": {"fuel": True}, "fuel": {"price_per_l": 1.89}, "currency": "EUR"}

    def real(self, at, price=1.7, **kw):
        return {"roleplay": {"fuel": {"real": {"at": at, "stations": [dict({"x": 10.4, "z": -20.6, "brand": "Demo", "name": "Demo long",
                                                                             "place": "Adenau", "price": price}, **kw)]}}}}

    def test_the_newest_fresh_table_wins(self):
        d = MD.map_doc({"a": self.real(NOW - 900, 1.7), "b": self.real(NOW - 60, 1.8), "c": {"roleplay": {}}, "d": None}, self.RULES, NOW)
        self.assertEqual(d, {"ok": True, "server_time": NOW, "fuel": {
            "at": NOW - 60, "attribution": MD.ATTRIBUTION, "near_m": 3000, "fixed": 1.89, "currency": "EUR",
            "stations": [{"x": 10, "z": -21, "price": 1.8, "name": "Demo", "place": "Adenau"}]}})

    def test_only_the_fixed_price_without_a_fresh_table(self):
        for players in ({"a": self.real(NOW - 7 * 3600)}, {"a": self.real(NOW + 9999)}, {}, None, {"a": self.real("x")}):
            f = MD.fuel_doc(players, self.RULES, NOW)
            self.assertEqual((f["fixed"], f["stations"], f["at"], f["attribution"]), (1.89, [], 0, ""))

    def test_nothing_while_fuel_is_off(self):
        for rules in (None, {}, {"on": {"fuel": False}, "fuel": {"price_per_l": 1.89}}, {"on": True}):
            self.assertIsNone(MD.fuel_doc({"a": self.real(NOW)}, rules, NOW))

    def test_junk_rows_and_secrets_stay_out(self):
        p = self.real(NOW, id="f" * 32, steam="secret")
        p["roleplay"]["fuel"]["real"]["stations"] += [{"x": "1", "z": 2, "price": 1.5}, {"x": 1, "z": 2, "price": 99}, 7,
                                                      {"x": True, "z": 2, "price": 1.5}, {"x": 1, "z": float("nan"), "price": 1.5}]
        p["money"], p["driver"] = 5, "Somebody"
        d = json.dumps(MD.map_doc({"k" * 32: p}, self.RULES, NOW))
        self.assertEqual(len(json.loads(d)["fuel"]["stations"]), 1)
        for bad in ("secret", "f" * 32, "k" * 32, "Somebody", "money"):
            self.assertNotIn(bad, d)

    def test_same_rules_as_the_price_that_is_charged(self):
        import evo_fuelprice as FP
        self.assertEqual((MD.NEAR_M, MD.FRESH_S, MD.ATTRIBUTION), (FP.MAX_KM * 1000, FP.FRESH_S, FP.ATTRIBUTION))


class StaticTest(unittest.TestCase):
    def test_job_places_are_the_job_tables(self):
        src = re.search(r"var JOBAT=\{([\s\S]*?)\};", SCRIPT).group(1)
        got = {k: v for k, v in re.findall(r"'([a-z ]+)':'([a-z, ]*)'", src)}
        with open(os.path.join(HERE, "eifel_world.json"), encoding="utf-8") as f:
            kinds = {p["kind"] for p in json.load(f)["pois"]}
        for k in kinds:
            cargo = ",".join(i for i, c in evo_rp.CARGO.items() if k in c["from"])
            how = "".join(c for c, on in (("t", k in evo_rp.TAXI_FROM), ("c", k in evo_rp.CONVOY_FROM),
                                          ("e", any(k in c["to"] for c in evo_rp.CARGO.values()))) if on)
            self.assertEqual(got.get(k, " "), cargo + " " + how, k)
        names = dict(re.findall(r"(\w+):'([^']+)'", re.search(r"var CARGO=\{(.*?)\};", SCRIPT).group(1)))
        self.assertEqual(names, {i: c["name"] for i, c in evo_rp.CARGO.items()})

    def test_every_text_of_the_script_has_spanish(self):
        es = json.loads("{" + re.search(r"var ES=\{([\s\S]*?)\};\nfunction es", SCRIPT).group(1) + "}")
        used = {json.loads('"' + s + '"') for s in re.findall(r"(?<![\w.])t\('((?:[^'\\]|\\u[0-9a-f]{4})*)'", SCRIPT)}
        used |= {"Town", "Village", "Hamlet", "All", "Wanted", "Meet", "Drift session", "Cruise", "Race", "Record", "Delivery", "Tow"}
        used |= {c["name"] for c in evo_rp.CARGO.values()}
        with open(os.path.join(HERE, "eifel_world.json"), encoding="utf-8") as f:
            used |= {p["kind"][0].upper() + p["kind"][1:] for p in json.load(f)["pois"]}
        self.assertEqual(sorted(used - set(es)), [])
        for k, v in es.items():
            self.assertEqual(sorted(re.findall(r"\{\d\}", k)), sorted(re.findall(r"\{\d\}", v)), k)

    def test_the_standing_text_has_spanish(self):
        with open(os.path.join(HERE, "i18n", "web", "out_map.json"), encoding="utf-8") as f:
            es = json.load(f)
        body = re.search(r"<main[\s\S]*?</main>", PAGE).group(0)
        texts = {re.sub(r"\s+", " ", x).strip() for x in re.findall(r">([^<>]+)<", body)}
        texts |= set(re.findall(r'(?:aria-label|placeholder)="([^"]+)"', body))
        import html
        texts = {html.unescape(x) for x in texts}
        self.assertEqual(sorted(x for x in texts if re.search(r"[A-Za-z]{2}", x) and x not in es), [])

    def test_text_is_never_markup(self):
        self.assertNotRegex(SCRIPT, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(")
        self.assertNotIn("X-EVO-Token", PAGE)


@unittest.skipUnless(C.NODE, "Node is not installed")
class RunTest(unittest.TestCase):
    def test_500_drivers_become_bubbles_and_nobody_is_lost(self):
        r = run(CAR + """
          const l=[];for(let i=0;i<500;i++)l.push(car('D'+i,(i%25)*80,Math.floor(i/25)*100,{wanted_stars:i===7?2:0,duty:i===9}));
          M.take(l);M.V.s=0.05;M.group(Date.now());const far=M.GR,n=far.one.length+far.many.reduce((a,c)=>a+c.m.length,0);
          M.V.s=0.6;M.group(Date.now());
          return {n,far:far.one.length+far.many.length,min:Math.min(...far.many.map(c=>c.m.length)),w:far.many.filter(c=>c.w).length,p:far.many.filter(c=>c.p).length,
            near:M.GR.one.length,rows:ids.drivers.children.length,more:ids.moreBtn.textContent,live:ids.liveN.textContent,last:M.GR.one[499].n};""")
        self.assertEqual((r["n"], r["near"], r["live"]), (500, 500, "500"))
        self.assertLess(r["far"], 40)
        self.assertGreaterEqual(r["min"], 3)
        self.assertEqual((r["w"], r["p"], r["last"]), (1, 1, "D7"))          # wanted is drawn last: on top
        self.assertEqual((r["rows"], r["more"]), (60, "Show more (440)"))

    def test_a_car_moves_smoothly_and_a_teleport_does_not_slide(self):
        r = run(CAR + """
          let T=1e12;Date.now=()=>T;const R=300,w=0.08;   // a car on a circle of 300 m, 24 m/s, an answer every 3 s
          const at=s=>car('A',R*Math.cos(w*s),R*Math.sin(w*s),{h:w*s+Math.PI/2,v:24*3.6});
          let far=0,step=0,off=0,last=null;
          for(let k=0;k<20;k++){M.take([at(k*3)]);for(let f=0;f<60;f++){T+=50;const p=M.pos(M.D.A,T);
            if(k>2){off=Math.max(off,Math.abs(Math.hypot(p.x,p.z)-R));step=Math.max(step,Math.hypot(p.x-last[0],p.z-last[1]));}last=[p.x,p.z];}}
          M.take([car('A',9000,9000)]);T+=1;const j=M.pos(M.D.A,T);T+=3000;M.take([car('A',9000,9000)]);T+=5000;const e=M.pos(M.D.A,T);
          return {off,step,j:[j.x,j.z],e:[e.x,e.z]};""")
        self.assertLess(r["off"], 3.0)                 # a straight line between the answers is 2.2 m inside plus the corner cut
        self.assertLess(r["step"], 2.4)                # 1.2 m a frame of 50 ms: never more than twice that
        self.assertEqual((r["j"], r["e"]), ([9000, 9000], [9000, 9000]))

    def test_search_follow_card_and_link(self):
        r = run(CAR + """
          const o={};M.take([car('Zoë Test',100,100,{v:90,job_kind:'taxi'}),car('Bob <b>',900,900)]);
          o.find=M.find('zoe').map(h=>h.n);o.none=M.find('nobody').length;
          M.open(M.find('zoe')[0]);o.follow=M.follow;o.card=ids.card.textContent;o.hash=location.hash;o.link=M.linkOf(M.SEL);
          M.take([car('Bob <b>',900,900)]);o.gone=[M.follow,M.wants,ids.card.textContent];
          M.take([car('Zoë Test',150,100)]);o.back=M.follow;
          M.stopFollow();o.stop=[M.follow,M.wants,location.hash];
          ids.map.fire('pointerdown',{clientX:400,clientY:300,button:0});
          return o;""")
        self.assertEqual((r["find"], r["none"], r["follow"]), (["Zoë Test"], 0, "Zoë Test"))
        self.assertIn("90 km/h", r["card"])
        self.assertIn("Taxi", r["card"])
        self.assertEqual(r["link"], "https://x.test/evo/page#follow=Zo%C3%AB%20Test")
        self.assertEqual(r["hash"], "#follow=Zo%C3%AB%20Test")
        self.assertEqual(r["gone"][:2], [None, "Zoë Test"])
        self.assertIn("Not on the map right now", r["gone"][2])
        self.assertEqual((r["back"], r["stop"]), ("Zoë Test", [None, None, ""]))

    def test_a_shared_driver_who_is_not_there_and_a_shared_spot(self):
        r = run("return [M.wants,M.follow,ids.followBar.hidden,ids.followBar.className,ids.card.hidden];", {"hash": "#follow=Nobody%20Here"})
        self.assertEqual(r, ["Nobody Here", None, False, "follow wait", True])
        r = run("return [M.V.cx,M.V.cz,M.V.s,ids.card.textContent,M.linkOf(M.SEL)];", {"hash": "#at=500,1500,0.8"})
        self.assertEqual((r[:3], r[4]), ([500, 1500, 0.8], "https://x.test/evo/page#at=500,1500,0.80"))
        self.assertIn("This spot", r[3])
        for bad in ("#at=1,2,x", "#at=99999999,2", "#follow=%E0%A4%A", "#at="):
            self.assertIsNone(run("return M.SEL;", {"hash": bad}), bad)

    def test_fuel_prices_and_layers(self):
        r = run("""
          M.FU={at:1800000000,near_m:3000,fixed:1.89,currency:'EUR',attribution:'src',stations:[{x:0,z:0,price:1.739,name:'Demo',place:'X'}]};
          return [M.priceAt(100,0).price,M.priceAt(2999,0).price,M.priceAt(3100,0).price,M.euro(1.739),M.euro(1.8),
            (ids.lyCams.checked=false,ids.lyCams.fire('change'),M.L.cams),JSON.parse(out.storage.evo_map_layers).cams];""")
        self.assertEqual(r, [1.739, 1.739, 1.89, "\u20ac1.739", "\u20ac1.80", False, False])
        self.assertEqual(run("M.FU=null;return M.priceAt(0,0);"), None)
        self.assertEqual(run("return [M.euro(1.739),M.t('Near {0}','$& <b>'),M.jobLines('bakery')];", {"lang": "es"}),
                         ["1,739\u00a0\u20ac", "Cerca de $& <b>", ["Aquí empiezan repartos: Bollería fresca"]])

    def test_a_filter_hides_the_others_but_not_the_one_followed(self):
        r = run(CAR + """M.take([car('A',0,0),car('B',500,500,{wanted_stars:1}),car('C',900,900)]);M.startFollow('A');M.FIL='wanted';M.side();
          M.group(Date.now());return [M.GR.one.map(d=>d.n).sort(),ids.drivers.children.map(l=>l.textContent)];""")
        self.assertEqual(r[0], ["A", "B"])
        self.assertEqual(len(r[1]), 1)

    def test_the_card_is_left_alone_while_it_is_used(self):
        r = run(CAR + """
          let T=1e12;Date.now=()=>T;const o={},ev=[{id:'e1',tag:'AB',c1:1,c2:2,title:'Meet up',fmt:'meet',x:5,z:5,r:100,t:T/1000+600,mins:60}];
          const btn=()=>ids.card.querySelectorAll('button')[0],inputs=()=>ids.card.querySelectorAll('input').length;
          M.take([car('A',0,0)]);M.open(M.find('a')[0]);let b=btn();
          ids.card.fire('pointerdown');T+=100;M.take([car('A',9,0)]);o.pressed=btn()===b;T+=3000;M.take([car('A',9,0)]);o.later=btn()===b;
          M.ceTake({server_time:T/1000,events:ev});M.pick(400+5*M.V.s,300);ids.crewEv.children[0].querySelectorAll('button')[0].fire('click');
          o.type=M.SEL.t;M.share();M.share();o.link=inputs();T+=3000;M.ceTake({server_time:T/1000,events:ev});o.kept=inputs();
          return o;""")
        self.assertEqual(r, {"pressed": True, "later": False, "type": "event", "link": 1, "kept": 1})

    def test_a_slow_tap_still_picks_a_place(self):
        r = run("""ids.map.fire('pointerdown',{clientX:400,clientY:300,button:0});M.hold();ids.map.fire('contextmenu',{clientX:400,clientY:300});
          ids.map.fire('pointerup',{clientX:400,clientY:300,button:0});return [ids.pickPts.textContent,ids.pickUse.disabled,M.SEL];""", {"hash": "#pick=meet"})
        self.assertTrue(r[0].startswith("x "), r[0])
        self.assertEqual(r[1:], [False, None])

    def test_a_tab_opened_in_the_background_gets_the_prices_when_it_is_looked_at(self):
        r = run("""const n=()=>out.fetches.filter(u=>u==='/api/evo-map').length,show=()=>document._ls.visibilitychange.forEach(f=>f());
          const o=[n()];show();o.push(n());M.getFuel.at=0;document.hidden=true;show();M.getFuel();o.push(n());document.hidden=false;show();o.push(n());return o;""")
        self.assertEqual(r, [1, 1, 1, 2])

    def test_odd_names_and_rows_do_no_harm(self):
        r = run(CAR + """M.take([car('__proto__',0,0),car('constructor',9,9),{name:5},null,car('x',NaN,0),car('toString',50,50,{h:null})]);
          frames();return M.order;""")
        self.assertEqual(sorted(r), ["__proto__", "constructor", "toString"])


if __name__ == "__main__":
    unittest.main()
