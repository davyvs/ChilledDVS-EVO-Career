"""2026-12-21: the reworked /evo/me: the start screen, the tabs, the pay list that says why, the question box and their
Spanish. The page's own script runs in Node with a tiny fake DOM (made-up data; no server, no config, no network).
Skips when node is not installed. Run: python run_test.py test_evo_mypage"""
import calendar
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "evo-me.html")
NODE = shutil.which("node")


def fixture(now=None):
    """A driver with a bit of everything. The server's clock is UTC here."""
    now = int(now or time.time())
    iso = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))  # noqa: E731
    day = iso(now)[:10]
    mid = calendar.timegm(time.strptime(day, "%Y-%m-%d"))
    row = lambda t, what, route, money, xp=0, **k: dict(at=iso(t), driver="Testdriver", what=what, route=route, money=money, xp=xp, **k)  # noqa: E731
    y = mid - 6 * 3600                                   # yesterday 18:00
    hist = [row(mid + 9, "fuel: 31.0 L in Adenau", "Fuel", -59),
            row(mid + 8, "finish + personal best", "Adenau Bergab", 450, 25),
            row(mid + 7, "Taxi: Nürburg to Adenau: done", "Job", 320, 10),
            row(mid + 6, "speed camera: 92 km/h where 50 is allowed, fine €320, 2 licence points", "Fines", -320),
            row(y + 9, "P2 of 5 in a race", "Race #1234", 600, 30), row(y + 8, "P5 of 5 in a race", "Race #1234", 0, 0),
            row(y + 7, "bet offer declined: stake back", "Bet", 500), row(y + 6, "offered a €500 race bet to Bravo", "Bet", -500),
            row(y + 5, "bought a BMW M3 E30", "Garage", -5000), row(y + 4, "achievement: Early Bird", "Achievement", 250, 5),
            row(y + 3, "silver medal (+ bronze)", "Adenau Bergab", 900, 20), row(y + 2, "finish (daily limit reached)", "Adenau Bergab", 0),
            row(y + 1, "daily contract: Finish 3 different routes", "Contract", 700, 20), row(y, "finish + new route", "Wimbach", 550, 30)]
    contract = dict(type="routes_count", title="Finish 3 different routes", tag="Routes", goal=3, progress=1, money=700, xp=20)
    return {"_status": 200, "signed_in": True, "known": True, "drivers": ["Bravo", "Carla"], "actions": [],
            "shop": {"classes": [{"id": "street", "name": "Street", "price": 5000}], "starter_class": "street", "sell_back": 0.6,
                     "cars": [{"id": "e30", "name": "BMW M3 E30", "class": "street", "price": 5000},
                              {"id": "ae86", "name": "Toyota AE86", "class": "street", "price": 5000}],
                     "titles": [{"id": "owl", "name": "Night Owl", "price": 1000}], "plate_price": 500, "routes_total": 17,
                     "bet": {"min": 500, "max": 10000, "offer_minutes": 30, "race_window_minutes": 120}},
            "car_live": {"name": "BMW M3 E30", "id": "e30", "state": "own", "pct": 5},
            "me": {"driver": "Testdriver", "pos": 7, "rank": "Local", "money": 4200, "xp": 420, "rank_xp": 300, "next_xp": 700, "next_rank": "Club Racer",
                   "routes": 4, "wins": 1, "races": 6, "drag_wins": 0, "finishes": 31, "pbs": 9, "records": 0, "badges": 1, "title": "", "plate": "EIF 7",
                   "titles": [], "bets": [], "starter_claimed": True, "history": hist,
                   "garage": [{"id": "e30", "name": "BMW M3 E30", "class": "street", "price": 5000, "paid": 5000, "finishes": 3}],
                   "routes_done": [{"name": "Adenau Bergab", "ms": 258500, "at": iso(y)}],
                   "contracts": {"date": day, "ends_epoch": mid + 86400, "done_today": 0, "earned_today": 0, "total": 5, "items": [
                       dict(type="race_win", title="Win a race", tag="Race", money=1500, xp=40, races_today=0), contract]},
                   "chapters": {"total": 2, "current": 2, "items": [
                       {"n": 1, "id": "a", "name": "First Steps", "state": "done", "at": iso(y), "money": 500, "goals": []},
                       {"n": 2, "id": "b", "name": "Regular", "state": "current", "money": 1500, "goals": [{"text": "Finish 10 different routes", "target": 10, "progress": 4}]}]},
                   "roleplay": {"on": {"jobs": True, "licence": True}, "licence": {"points": 10, "max": 12, "suspended": False}, "wanted_stars": 0,
                                "jobs": {"total": 4}, "debt": 0, "map": {"pct": 12.5}}}}


HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8'), X = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let src = /<script>([\s\S]*)<\/script>\s*<!-- i18n-es:start -->/.exec(html)[1];
const cut = src.lastIndexOf('})();');
src = src.slice(0, cut) + "globalThis.T={draw:draw,setD:function(x){D=x;},why:payWhy,load:load,send:send,free:function(){busy=false;}};" + src.slice(cut);
function El(tag, a) { this.tagName = tag; this.attrs = a || {}; this.id = this.attrs.id || ''; this.innerHTML = ''; this.textContent = ''; this.className = '';
  this.style = {}; this.ev = {}; this.value = this.attrs.value || ''; }
El.prototype = { getAttribute(n) { return n in this.attrs ? this.attrs[n] : null; }, setAttribute(n, v) { this.attrs[n] = String(v); }, hasAttribute(n) { return n in this.attrs; },
  addEventListener(t, f) { (this.ev[t] = this.ev[t] || []).push(f); }, querySelectorAll() { return []; }, querySelector() { return null; }, contains() { return false; }, focus() { this.focused = true; } };
const els = {}; for (const id of ['app', 'toast', 'nav', 'ask', 'askt', 'askb', 'asky', 'askn']) els[id] = new El('DIV', { id });
let opened = 0; els.ask.showModal = () => { opened++; els.ask.open = true; }; els.ask.close = () => { els.ask.open = false; fire(els.ask, 'close'); };
function fire(e, t, x) { (e.ev[t] || []).forEach((f) => f(Object.assign({ target: e }, x))); }
const win = {}, sent = [], doc = { title: '', visibilityState: 'visible', activeElement: null, addEventListener() {}, getElementById: (id) => els[id] || null };
let offline = false, writes = 0, inner = ''; Object.defineProperty(els.app, 'innerHTML', { get: () => inner, set: (v) => { writes++; inner = v; } });
const window = { location: { hash: '' }, addEventListener: (t, f) => { win[t] = f; }, scrollTo() {}, confirm() { throw new Error('window.confirm'); }, localStorage: { getItem: () => null } };
const ctx = vm.createContext({ document: doc, window, navigator: {}, console, setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0,
  fetch: (u, o) => { if (o && o.body) sent.push(JSON.parse(o.body)); if (offline) return Promise.reject(new Error('offline')); return new Promise(() => {}); } });
vm.runInContext(src, ctx);
const T = ctx.T, copy = (x) => JSON.parse(JSON.stringify(x)), out = {};
const draw = (f) => { const d = copy(X); if (f) f(d); T.setD(d); T.draw(); return inner; };
const go = (h) => { window.location.hash = h; win.hashchange(); return inner; };
const click = (a) => { T.free(); const b = new El('BUTTON', a); fire(els.app, 'click', { target: { closest: (q) => q[0] === 'a' ? null : b } }); };
const box = () => ({ title: els.askt.textContent, body: els.askb.innerHTML, yes: els.asky.textContent, cls: els.asky.className, open: els.ask.open });
out.start = draw(); const w = writes; T.draw(); out.sameWrites = writes - w;
out.pay = go('#pay'); out.titles = go('#titles'); out.odd = go('#nothing-like-this'); out.back = go('');
out.fresh = draw((d) => { d.me.starter_claimed = false; d.me.garage = []; d.me.history = []; d.car_live = null; d.me.roleplay = null; d.me.chapters = null; });
out.trouble = draw((d) => { const m = d.me; m.roleplay.licence = { points: 0, max: 12, suspended: true }; m.roleplay.wanted_stars = 2; m.roleplay.debt = 150;
  m.plates = { impounded: [{ car: 'e30', name: 'BMW M3 E30', fee: 1000 }] }; m.bets = [{ id: 'b1', role: 'to', other: 'Bravo', stake: 500, state: 'offered', expires: X.soon }]; });
out.evil = draw((d) => { d.me.history[0].what = '<img src=x>'; d.me.history[1].route = '"><u>'; d.me.driver = '<i>x'; d.me.contracts.items[1].title = '<img src=y>'; });
out.empty = draw((d) => { d.me = { driver: 'Bare', contracts: null }; d.shop = {}; });
// the question box: Go back sends nothing, Buy sends once, Esc counts as Go back
draw(); click({ 'data-act': 'buy_car', 'data-car': 'ae86', 'data-price': '3000' }); out.buy = box(); fire(els.askn, 'click'); out.afterNo = [sent.length, els.ask.open];
click({ 'data-act': 'buy_car', 'data-car': 'ae86', 'data-price': '3000' }); els.ask.close(); fire(els.asky, 'click'); out.afterEsc = sent.length;
click({ 'data-act': 'buy_car', 'data-car': 'ae86', 'data-price': '3000' }); fire(els.asky, 'click'); fire(els.asky, 'click'); out.afterYes = copy(sent);
T.free(); window.performance = { now: () => 1000 }; click({ 'data-act': 'buy_car', 'data-car': 'ae86', 'data-price': '3000' });   // a double click, a held Enter
fire(els.asky, 'click', { timeStamp: 1200 }); out.early = [sent.length, els.ask.open]; let stopped = 0;
fire(els.ask, 'keydown', { key: 'Enter', repeat: true, preventDefault() { stopped++; } }); fire(els.ask, 'keydown', { key: 'Enter', repeat: false, preventDefault() { stopped++; } }); out.held = stopped;
fire(els.asky, 'click', { timeStamp: 1500 }); out.later = sent.length; delete window.performance;
T.free(); click({ 'data-act': 'fake_plate', 'data-car': 'e30', 'data-on': '1' }); T.free(); els.ask.close();
draw((d) => { d.me.money = 100; }); click({ 'data-act': 'fake_plate', 'data-car': 'e30', 'data-on': '1' }); out.poor = box(); fire(els.askn, 'click'); draw();
out.debt = draw((d) => { d.me.history = [{ at: d.me.history[0].at, what: 'fuel: 31.0 L (€59 added to your debt)', route: 'Fuel', money: 0, xp: 0 }]; d.me.roleplay.wanted_stars = 1.5; });
click({ 'data-act': 'sell_car', 'data-car': 'e30', 'data-refund': '3000' }); out.sell = box(); fire(els.askn, 'click');
els.betto = new El('INPUT'); els.betto.value = 'What?'; els.betstake = new El('INPUT'); els.betstake.value = '9000';
click({ 'data-act': 'bet_offer' }); out.bet = box(); fire(els.askn, 'click'); out.opened = opened;
draw(); click({ 'data-act': 'pay_show', 'data-f': 'out' }); out.payOut = inner; click({ 'data-act': 'pay_show', 'data-f': 'all' }); click({ 'data-act': 'pay_all' }); out.payAll = inner;
out.why = X.rows.map((r) => T.why(r));
// the Spanish block's own lookup, over every text the page drew
const es = /<!-- i18n-es:start -->\s*<script>([\s\S]*?)<\/script>/.exec(html)[1];
const c2 = vm.createContext({ window: {}, document: { readyState: 'loading', addEventListener() {}, createElement: () => ({ style: {}, setAttribute() {} }) }, console, WeakMap, Map });
vm.runInContext(es.slice(0, es.lastIndexOf('})();')) + 'globalThis.tr=full;})();', c2);
const un = (s) => s.replace(/&ldquo;/g, '\u201c').replace(/&rdquo;/g, '\u201d').replace(/&middot;/g, '\u00b7').replace(/&rarr;/g, '\u2192').replace(/&rsquo;/g, '\u2019').replace(/&hellip;/g, '\u2026').replace(/&ndash;/g, '\u2013')
  .replace(/&#(\d+);/g, (m, n) => String.fromCharCode(n)).replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
const seen = {}; const add = (h) => h.replace(/<svg[\s\S]*?<\/svg>/g, '').split(/<[^>]+>/).forEach((t) => { t = un(t).replace(/\s+/g, ' ').trim(); if (/[A-Za-z]{2}/.test(t)) seen[t] = c2.tr(t); });
const grp = (h, id) => { const a = h.indexOf('id="tab-' + id + '"'), b = h.indexOf('<div class="grp"', a + 9); return h.slice(a, b < 0 ? undefined : b).replace(/^[^>]*>/, ''); };
for (const h of [out.start, out.fresh, out.trouble]) add(grp(h, 'start')); add(out.start.slice(0, out.start.indexOf('<div class="grp"'))); add(grp(out.payAll, 'money')); add(grp(out.payAll, 'me'));
for (const q of [out.buy, out.sell, out.bet]) { add('<p>' + q.title.replace('What?', 'Bravo') + '</p>' + q.body); add(q.yes); }
for (const r of X.rows) { const y = T.why(r); add(y[0]); add(y[1]); }
out.es = seen;
draw(); offline = true; T.free(); T.load().then(() => { out.offline = [inner === draw(), els.toast.textContent]; process.stdout.write(JSON.stringify(out)); });
"""

# (what, route, money) as evo_career and evo_challenges write them -> (kind, a piece of the reason)
WHY = [
    ("finish + new route + route record + Kurvenkind Coffee bonus", "Wimbach", 900, "Route", "first time on a route pays extra. You are the fastest of everyone. Your sponsor paid extra."),
    ("race not paid: only 1 of 4 drivers finished", "Race #1", 0, "Race", "Too few drivers"),
    ("race (daily limit reached)", "Race #1", 0, "Race", "all your paid races"),
    ("won a race against 3 drivers", "Race #1", 900, "Race", "for the win"),
    ("P4 of 4 in a race + Kurvenkind Coffee bonus", "Race #1", 50, "Race", "sponsor paid extra"),
    ("weekly challenge: Drive on 4 days", "Weekly", 900, "Weekly", "every Monday"),
    ("story chapter 2 done: Regular", "Story", 900, "Story", "pays once"),
    ("map driven: 10% of the Eifel roads, title Local", "Map", 500, "Map", "more of the map"),
    ("convoy bonus: 2 drivers delivered Parts together", "Job", 90, "Job", "together"),
    ("average speed check: 92 km/h where 50 is allowed, fine €90", "Fines", -90, "Fine", "between two cameras"),
    ("paid off €90 of fine debt", "Fines", -90, "Fine", "off your next money"),
    ("driving course passed: licence points back", "Licence", -600, "Licence", "points back"),
    ("police bust of Bravo not counted: too far", "Police", 0, "Police", "did not count"),
    ("police bust: Bravo (2 stars)", "Police", 350, "Police", "wanted driver"),
    ("pulled over by Bravo: fine €700, 1 licence point", "Police", -700, "Police", "stopped you"),
    ("plate check: fake plate on the BMW M3 E30, fine €1,200, car impounded", "Police", -1200, "Police", "found your fake plate"),
    ("plate check: Bravo's plate was fake, car impounded", "Police", 600, "Police", "You found"),
    ("sold the BMW M3 E30", "Garage", 3000, "Car", "part of what you paid"),
    ("day pass: BMW M3 E30 (until midnight)", "Rental", -50, "Car", "for today"),
    ("no race with Bravo in time: bet stake back", "", 500, "Money back", "own money"),
    ("no Gold club race in time: entry fee back", "Club race", 500, "Money back", "own money"),
    ("Bravo did not race in time: back stake returned", "Back", 500, "Money back", "own money"),
    ("challenge cancelled: money back: Beat it", "Challenge", 500, "Money back", "own money"),
    ("challenge ended: unclaimed prize back: Beat it", "Challenge", 500, "Money back", "own money"),
    ("duel stake held: Beat it", "Challenge", -500, "Challenge", "Set aside"),
    ("challenge won: Beat it", "Challenge", 500, "Challenge", "You did a challenge"),
    ("won a €500 bet against Bravo", "Race #1", 1000, "Bet", "theirs too"),
    ("lost a €500 bet to Bravo", "Race #1", 0, "Bet", "keep both stakes"),
    ("backed Bravo to win their next race", "Back", -500, "Bet", "set aside"),
    ("won €900 backing Bravo (€1,400 pool)", "Race #1", 900, "Bet", "share the pot"),
    ("lost €500 backing Bravo (Carla won)", "Race #1", 0, "Bet", "did not win"),
    ("entered the Gold club race", "Club race", -500, "Club race", "goes into the pot"),
    ("P3 of 4 in the Gold club race: entry fee lost", "Race #1", 0, "Club race", "fee is gone"),
    ("won the Gold club race (€2,000 pot, 4 entered)", "Race #1", 1000, "Club race", "share of the pot"),
    ("club race finish bonus (3 entered drivers finished)", "Race #1", 100, "Club race", "enough drivers"),
    ("Kurvenkind Coffee weekly bonus (+10% loyalty)", "Sponsor", 1500, "Sponsor", "all your sponsor asked"),
    ("Kurvenkind Coffee: terms missed this week (races), no bonus", "Sponsor", 0, "Sponsor", "did not do all"),
    ("drag duel won against Bravo (daily limit reached)", "Drag", 0, "Drag", "for today"),
    ("Realism bonus · 1 pay · car, licence, no fines", "Realism", 83, "Realism", "by the rules"),
    ("fake plates closed: €2,500 back", "Police", 2500, "Money back", "own money"),
    ("a bigger top-up took your place: Beat it", "Challenge", 500, "Money back", "own money"),
    ("something new nobody knows", "Newthing", 5, "Other", ""),
]


@unittest.skipUnless(NODE, "node is not installed")
class MyPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            js, data = os.path.join(d, "h.js"), os.path.join(d, "d.json")
            with open(js, "w", encoding="utf-8") as f:
                f.write(HARNESS)
            with open(data, "w", encoding="utf-8") as f:
                json.dump(dict(fixture(), soon=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + 1200)), rows=[dict(what=w, route=r, money=m) for w, r, m, _k, _y in WHY]), f)
            p = subprocess.run([NODE, js, PAGE, data], capture_output=True, text=True, encoding="utf-8", timeout=60)
        if p.returncode:
            raise AssertionError(p.stderr[-2500:])
        cls.o = json.loads(p.stdout)

    def tab(self, html, name):
        a = html.index(f'<div class="grp" id="tab-{name}"')
        b = html.find('<div class="grp"', a + 9)
        return html[a:b if b > 0 else None]

    def open_tabs(self, html):
        return re.findall(r'<div class="grp" id="tab-(\w+)">', html)

    def text(self, h):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).replace("&middot;", "·").strip()

    def test_start_answers_the_five_questions(self):
        t = self.text(self.tab(self.o["start"], "start"))
        for want in ("Money €4,200", "Level Local 280 XP to Club Racer", "Licence 10 of 12", "Wanted No", "You drive now BMW M3 E30 Yours",
                     "Do this next Finish 3 different routes Today’s contract · 1 of 3 · +€700", "Story · 4 of 10 · +€1,500"):
            self.assertIn(want, t)
        last = t[t.index("Last pay"):]
        self.assertIn("Last pay +€450 New personal best · Adenau Bergab You finished the route. You beat your own best time. Today 00:00", last)
        self.assertIn("Last cost -€59", last)

    def test_one_tab_at_a_time_and_links_open_theirs(self):
        self.assertEqual(self.open_tabs(self.o["start"]), ["start"])
        self.assertEqual(self.open_tabs(self.o["pay"]), ["money"])
        self.assertEqual(self.open_tabs(self.o["titles"]), ["me"])
        self.assertEqual(self.open_tabs(self.o["odd"]), ["me"])            # an unknown name changes nothing
        self.assertEqual(self.open_tabs(self.o["back"]), ["start"])        # the Back button
        self.assertNotIn("tab-crew", self.o["start"])                      # no crews in the export: no tab
        self.assertEqual(self.o["start"].count('aria-current="page"'), 1)
        for s in ("contracts", "story", "garage", "bets", "pay", "titles", "plate", "routes", "numbers"):
            self.assertEqual(self.o["start"].count(f'<section id="{s}"'), 1, s)   # nothing got lost

    def test_the_same_data_leaves_the_page_alone(self):
        self.assertEqual(self.o["sameWrites"], 0)

    def test_a_newcomer_and_a_driver_in_trouble(self):
        t = self.text(self.tab(self.o["fresh"], "start"))
        self.assertIn("None yet Your first one is free", t)
        self.assertIn("Do this next Pick your free car", t)
        self.assertIn("Finish a route and your first pay shows here.", t)
        self.assertNotIn("Licence", t)                                     # no roleplay: no licence, no stars
        t = self.text(self.tab(self.o["trouble"], "start"))
        self.assertIn("Do this next Get your car back BMW M3 E30 · €1,000", t)
        self.assertIn("Get your licence back", t)
        self.assertIn("€150 of fines still to pay", t)
        self.assertIn("Taken away", t)
        self.assertIn("Police can stop you", t)
        self.assertIn("Bet offer from Bravo", t)
        self.assertIn("Races<i>1</i>", self.o["trouble"])
        self.assertIn(">Bare</h1>", self.o["empty"])                       # an almost empty career still draws

    def test_pay_list(self):
        t = self.text(self.tab(self.o["pay"], "money"))
        self.assertIn("Today €770 in · €379 out", t)
        self.assertIn("Yesterday €", t)
        self.assertIn("Nobody finished behind you, so no pay.", t)
        self.assertIn("no pay", t)
        self.assertIn("Show all 14", t)
        self.assertNotIn("+€450", self.tab(self.o["payOut"], "money"))
        self.assertIn("-€5,000", self.tab(self.o["payOut"], "money"))
        self.assertIn("Wimbach", self.tab(self.o["payAll"], "money"))

    def test_every_kind_of_pay_has_its_reason(self):
        for (what, _r, _m, kind, why), got in zip(WHY, self.o["why"]):
            self.assertEqual(got[0], kind, what)
            self.assertTrue(why in got[1] if why else got[1] == "", (what, got))

    def test_question_box(self):
        b = self.o["buy"]
        self.assertEqual((b["title"], b["yes"], b["open"]), ("Buy the Toyota AE86 for €3,000?", "Buy", True))
        self.assertIn("Money now €4,200 Money after €1,200", self.text(b["body"]))
        self.assertEqual(self.o["afterNo"], [0, False])
        self.assertEqual(self.o["afterEsc"], 0)
        self.assertEqual(self.o["afterYes"], [{"action": "buy_car", "params": {"car": "ae86"}}])     # two clicks, one action
        self.assertEqual(self.o["sell"]["yes"], "Sell")
        self.assertIn("red", self.o["sell"]["cls"])
        self.assertIn('class="r low"', self.o["bet"]["body"])              # more than the wallet holds
        self.assertEqual(self.o["opened"], 8)

    def test_a_double_click_or_a_held_key_does_not_spend(self):
        self.assertEqual(self.o["early"], [1, True])
        self.assertEqual(self.o["held"], 1)                                # only the repeat
        self.assertEqual(self.o["later"], 2)
        self.assertIn('class="r low"><span>Wallet after</span> <b>-€2,400</b>', self.o["poor"]["body"])

    def test_no_network_keeps_the_page(self):
        self.assertEqual(self.o["offline"], [True, "No connection, try again"])

    def test_a_cost_that_became_debt_is_not_no_pay(self):
        self.assertNotIn("no pay", self.tab(self.o["debt"], "money"))

    def test_names_and_texts_are_escaped(self):
        self.assertNotRegex(self.o["evil"], r'<img|"><u>|<i>x')

    def test_no_window_confirm_and_csp(self):
        with open(PAGE, encoding="utf-8") as f:
            page = f.read().split("<!-- i18n-es:start -->")[0]
        self.assertEqual(page.count("window.confirm("), 1)                 # only for a browser without <dialog>
        self.assertNotRegex(page, r"<[a-z][^>]*\son[a-z]+\s*=")

    def test_everything_new_is_spanish(self):
        names = {"Testdriver", "BMW M3 E30", "Toyota AE86", "Local", "Adenau Bergab", "Wimbach", "Race #1234", "EIF 7", "EVO", "XP", "Drag", "Adenau", "Nürburg",
                 "Bravo", "Drift", "Roleplay", "Night Owl", "No"}
        left = [en for en, es in self.o["es"].items() if es == en and en not in names and not re.fullmatch(r"[+\d,.]+ XP|.* · Race #1234", en)]
        self.assertEqual(left, [])
        half = [(en, es) for en, es in self.o["es"].items() if re.search(r"\b(the|your|you|and|with|for|of|next|pays?)\b", es)]
        self.assertEqual(half, [])


if __name__ == "__main__":
    unittest.main()
