"""R22 (2026-12-17): /evo/me page behaviour, run in Node with a tiny fake DOM (no server, no config, no network).
The page's own script runs unchanged in a vm sandbox; only its last line gets a hook that hands the test its inner
functions. Covers: no page-wide aria-live (EVO-07), the keyboard focus kept over a redraw, the bet-offer banner, tab
title and "new offer" status line (EVO-09), the lobby catch in the bets text and both confirm boxes (EVO-13), the
race that did not count (EVO-02, from the R24 export), and the drag token box: plain warning, hidden until "Show",
"Make a new token" only when /api/evo-me gives a same-site /api/ path (R23), and what that POST sends.
Skips when node is not installed. Run: python test_evo_me_page.py [-v]"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = next((x for x in (os.path.join(HERE, "evo-me.html"), os.path.join(HERE, os.pardir, "evo-me.html")) if os.path.exists(x)),
            os.path.join(HERE, "evo-me.html"))        # next to the page, or in the site's tests\ folder
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8').replace(/<!-- i18n-es:start -->[\s\S]*?<!-- i18n-es:end -->\r?\n?/, '');   // without the Spanish block (test_i18n_web tests that)
const m = /<script>([\s\S]*)<\/script>\s*<\/body>/.exec(html);
let src = m[1];
const cut = src.lastIndexOf('})();');
src = src.slice(0, cut) + "globalThis.__t={draw:draw,clubHtml:clubHtml,focusKey:focusKey,resetToken:resetToken,betState:betState," +
  "setD:function(x){D=x;},getD:function(){return D;}};" + src.slice(cut);

const out = {};
let confirmAnswer = true, asked = [], fetches = [], fetchReply = null;
function El(tag, attrs) { this.tagName = tag; this.attrs = attrs || {}; this.id = this.attrs.id || ''; this.innerHTML = '';
  this.textContent = ''; this.className = ''; this.style = {}; this.focused = false; this.inApp = true; this.q = {}; this.ev = {}; }
El.prototype.getAttribute = function (n) { return n in this.attrs ? this.attrs[n] : null; };
El.prototype.setAttribute = function (n, v) { this.attrs[n] = String(v); };
El.prototype.addEventListener = function (t, f) { this.ev[t] = f; };
El.prototype.querySelectorAll = function (sel) { return this.q[sel] || []; };
El.prototype.querySelector = function () { return null; };
El.prototype.contains = function (x) { return !!(x && x.inApp); };
El.prototype.focus = function () { this.focused = true; doc.activeElement = this; };
const els = { app: new El('MAIN', { id: 'app' }), toast: new El('DIV', { id: 'toast' }), nav: new El('NAV', { id: 'nav' }) };
// the page's question box: what it asks is noted, then answered like a player would (the button, or "Go back")
function askBoxes(els) {
  const text = () => (els.askt.textContent + ' ' + els.askb.innerHTML.replace(/<\/p><p/g, '</p> <p').replace(/<[^>]+>/g, '')).replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&').replace(/\s+/g, ' ').trim();
  const fire = (e) => [].concat(e.ev.click || []).forEach((f) => f({ target: e }));
  for (const id of ['ask', 'askt', 'askb', 'asky', 'askn']) els[id] = new El('DIV', { id });
  els.ask.close = () => { els.ask.open = false; };
  els.ask.showModal = () => { els.ask.open = true; asked.push(text()); fire(confirmAnswer ? els.asky : els.askn); };
}
askBoxes(els);
const doc = { title: 'My EVO Career - ChilledDVS', visibilityState: 'visible', activeElement: null,
  getElementById: (id) => els[id] || null };
const ctx = { document: doc, navigator: {}, console,
  window: { confirm: () => { throw new Error('window.confirm is not used any more'); } },
  fetch: (url, opts) => { fetches.push([url, opts]); return fetchReply ? Promise.resolve(fetchReply) : new Promise(() => {}); },
  setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0 };
vm.createContext(ctx);
vm.runInContext(src, ctx);
const T = ctx.__t, app = els.app;

const now = Date.now() / 1000, d0 = new Date();
const day = d0.toISOString().slice(0, 10);
const ends = Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth(), d0.getUTCDate() + 1) / 1000;   // server time = UTC here
const ts = (s) => new Date((now + s) * 1000).toISOString().slice(0, 19).replace('T', ' ');
const TOKEN = 'a'.repeat(64);
function fixture(bets, extra) {
  return Object.assign({ _status: 200, signed_in: true, known: true, drivers: ['Alpha', 'Bravo', 'Carla'], actions: [],
    shop: { bet: { min: 500, max: 10000, offer_minutes: 30, race_window_minutes: 120 } }, drag_token: TOKEN,
    me: { driver: 'Alpha', pos: 1, rank: 'Rookie', money: 5000, xp: 10, routes: 1, wins: 0, races: 0, drag_wins: 0, finishes: 1,
          pbs: 0, records: 0, history: [], routes_done: [], garage: [], titles: [], bets: bets,
          contracts: { date: day, ends_epoch: ends, items: [] } } }, extra || {});
}
const offerB = { id: 'b1', role: 'to', other: 'Bravo', stake: 1000, state: 'offered', offered: ts(-60), expires: ts(1200) };
const offerC = { id: 'b2', role: 'to', other: 'Carla', stake: 2000, state: 'offered', offered: ts(-30), expires: ts(1500) };

// 1. first draw with one offer: banner, title, no status line yet
T.setD(fixture([offerB])); T.draw();
out.first = { html: app.innerHTML, title: doc.title, toast: els.toast.textContent };
// 2. a second offer comes in while the page is open
T.setD(fixture([offerC, offerB])); T.draw();
out.second = { title: doc.title, toast: els.toast.textContent };
// 3. an offer whose time ran out: no banner, plain title
T.setD(fixture([Object.assign({}, offerB, { expires: ts(-120) })])); T.draw();
out.expired = { html: app.innerHTML, title: doc.title };
// 4. an accepted bet whose race did not count (R24 export), and the bets text
const active = { id: 'b3', role: 'from', other: 'Bravo', stake: 1000, state: 'active', offered: ts(-900), accepted: ts(-600),
  expires: ts(6000), missed: { at: ts(-300), start: ts(-700), route: 'Race #9999' } };
T.setD(fixture([active])); T.draw();
out.missed = { html: app.innerHTML };
// 5. focus: the focused Accept button gets the focus back after the redraw
const was = new El('BUTTON', { 'data-act': 'bet_accept', 'data-bet': 'b1' });
doc.activeElement = was;
const dec = new El('BUTTON', { 'data-act': 'bet_decline', 'data-bet': 'b1' }), acc = new El('BUTTON', { 'data-act': 'bet_accept', 'data-bet': 'b1' });
app.q['[data-act]'] = [dec, acc];
T.setD(fixture([offerB])); T.draw();
const summ = new El('SUMMARY', {}); summ.parentNode = { id: 'tokbox' };
const outside = new El('BUTTON', { 'data-act': 'x' }); outside.inApp = false;
out.focus = { accept: acc.focused, decline: dec.focused, summaryKey: T.focusKey(summ), outsideKey: T.focusKey(outside) };
app.q['[data-act]'] = []; doc.activeElement = null;
// 6. confirm boxes say the lobby catch (and "no" sends nothing)
confirmAnswer = false; asked = []; fetches = [];
const click = (attrs) => app.ev.click({ target: { closest: () => new El('BUTTON', attrs) } });
click({ 'data-act': 'bet_accept', 'data-bet': 'b1', 'data-stake': '1000' });
els.betto = { value: 'Bravo' }; els.betstake = { value: '1000' };
click({ 'data-act': 'bet_offer' });
out.confirms = { asked: asked.slice(), fetches: fetches.length };
// 7. token box without and with the reset path
T.setD(fixture([])); T.draw(); out.tokNoReset = app.innerHTML;
T.setD(fixture([], { drag_token_reset: '/api/evo-token/reset', drag_token_masked: 'aaaa…aaaa' })); T.draw(); out.tokReset = app.innerHTML;
T.setD(fixture([], { drag_token_reset: 'https://elsewhere.example/api/x' })); T.draw(); out.tokForeign = app.innerHTML;
// 8. the reset: confirm, POST, new token on the page
T.setD(fixture([], { drag_token_reset: '/api/evo-token/reset' }));
confirmAnswer = false; fetches = []; T.resetToken(); out.resetNo = fetches.length;
confirmAnswer = true; fetches = []; asked = [];
const NEW = 'b'.repeat(64);
fetchReply = { status: 200, json: () => Promise.resolve({ ok: true, drag_token: NEW, drag_token_masked: 'bbbb…bbbb', generation: 1 }) };
T.resetToken();
setImmediate(() => setImmediate(() => {
  out.reset = { asked: asked.slice(), fetches: fetches.map(([u, o]) => [u, o]), token: T.getD().drag_token === NEW,
                html: app.innerHTML, toast: els.toast.textContent };
  process.stdout.write(JSON.stringify(out));
}));
"""


@unittest.skipUnless(NODE, "node is not installed")
class EvoMePageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        js = os.path.join(cls.tmp, "harness.js")
        with open(js, "w", encoding="utf-8") as f:
            f.write(HARNESS)
        p = subprocess.run([NODE, js, PAGE], capture_output=True, text=True, encoding="utf-8", timeout=60)
        if p.returncode != 0:
            raise AssertionError("harness failed: " + p.stderr[-2000:])
        cls.o = json.loads(p.stdout)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_no_page_wide_live_region(self):
        with open(PAGE, encoding="utf-8") as f:
            page = f.read()
        main = re.search(r"<main[^>]*>", page).group(0)
        self.assertNotIn("aria-live", main)                     # the whole page is rebuilt every minute
        self.assertRegex(page, r'<div id="toast" role="status">')  # short news goes to the status line instead

    def test_offer_banner_title_and_news(self):
        f = self.o["first"]
        self.assertIn('class="offer" href="#bets"', f["html"])
        self.assertIn("Bet offer from Bravo: €1,000", f["html"])
        self.assertIn("open a <b>new</b> race lobby together", f["html"])
        self.assertTrue(f["title"].startswith("(1) My EVO Career"))
        self.assertEqual(f["toast"], "")                       # what was there on load is in the banner, not announced
        s = self.o["second"]
        self.assertTrue(s["title"].startswith("(2) "))
        self.assertTrue(s["toast"].startswith("New bet offer from Carla: €2,000."))
        e = self.o["expired"]
        self.assertNotIn('class="offer"', e["html"])
        self.assertEqual(e["title"], "My EVO Career - ChilledDVS")

    def test_lobby_catch_and_the_race_that_did_not_count(self):
        h = self.o["missed"]["html"]
        self.assertIn("your next race together in a <b>new</b> lobby decides", h)
        self.assertIn("did not count: its lobby was already open at the accept", h)
        asked = self.o["confirms"]["asked"]
        self.assertEqual(len(asked), 2)
        self.assertIn("a lobby that is already open does not count", asked[0])       # Accept
        self.assertIn("a lobby that was already open does not count", asked[1])     # Offer
        self.assertEqual(self.o["confirms"]["fetches"], 0)                           # "Cancel" sends nothing

    def test_focus_comes_back_after_a_redraw(self):
        fo = self.o["focus"]
        self.assertEqual((fo["accept"], fo["decline"]), (True, False))
        self.assertEqual(fo["summaryKey"], "s:tokbox")
        self.assertIsNone(fo["outsideKey"])

    def test_token_box_is_honest_and_hidden(self):
        h = self.o["tokNoReset"]
        self.assertIn("anyone can spend your career money", h)
        self.assertIn("There is no button to make a new one yet", h)
        self.assertNotIn("token_reset", h)
        self.assertIn('type="password"', h)
        self.assertIn("token aaaa…aaaa", h)                     # masked in the heading
        self.assertEqual(h.count("a" * 64), 1)                  # the full token only in the (hidden) field
        r = self.o["tokReset"]
        self.assertIn('data-act="token_reset"', r)
        self.assertIn("make a new one here", r)
        self.assertNotIn("token_reset", self.o["tokForeign"])   # only a same-site /api/ path

    def test_reset_posts_once_and_shows_the_new_token(self):
        self.assertEqual(self.o["resetNo"], 0)
        r = self.o["reset"]
        self.assertEqual(len(r["asked"]), 1)
        self.assertEqual(len(r["fetches"]), 1)
        url, opts = r["fetches"][0]
        self.assertEqual(url, "/api/evo-token/reset")
        self.assertEqual((opts["method"], opts["credentials"], opts["body"]), ("POST", "same-origin", "{}"))
        self.assertEqual(opts["headers"]["X-SDC-Action"], "1")
        self.assertTrue(r["token"])
        self.assertIn("b" * 64, r["html"])
        self.assertTrue(r["toast"].startswith("New drag token made"))



class EvoMeStaticTest(unittest.TestCase):
    """The stage3 site suite's page checks (test_evo_me.py), mirrored here because that suite imports server.py and
    its config: no inline event handlers (the CSP nonce allows only the page's own script), and the token box only
    with a token."""

    def setUp(self):
        with open(PAGE, encoding="utf-8") as f:
            self.page = f.read()

    def test_no_inline_handlers(self):
        self.assertEqual(re.findall(r"<[a-z][^>]*\son[a-z]+\s*=", self.page, re.I), [])
        self.assertEqual(re.findall(r"""[\s"'`]on[a-z]+\s*=\s*\\?["'`]""", self.page), [])

    def test_drag_token_box_only_with_a_token(self):
        body = self.page[self.page.index("function tokenHtml(){"):]
        self.assertTrue(body.split("\n", 2)[1].strip().startswith("if(!D.drag_token)return '';"))
        self.assertIn("esc(D.drag_token)", body[:body.index("function copyToken")])

if __name__ == "__main__":
    unittest.main()
