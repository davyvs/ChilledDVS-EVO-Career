"""2026-12-20 (6.2) B9: /evo/me 6.2 blocks, run in Node with a tiny fake DOM (no server, no config, no network).

The page's own script runs unchanged in a vm sandbox; only its last line gets a hook that hands the test a few inner
functions. The data are the builders' fixtures in fixtures62/ (B2 cars + police2, B3 crews2, B4 progression, B5
challenges). Covers INTEGRATION_62 4.4 and 4.6:
- a 6.1-shaped answer draws exactly what the 6.1 page draws (every switch off);
- every 6.2 block hides itself while its key is missing;
- CARS: the "Driving now" strip, today's passes, Rent buttons from the start on, the rent confirm with "We have not
  seen your car from the app yet", the paid drives per car, the shop texts in the car confirms, the sponsor sentence;
- the 6.2 banner from the config step until start + 7 days;
- P2 step A: the Realism card texts (never "missed", "penalty" or "lost"); step B: the profile, scenes, showcase;
- C2: the tabs, check-in = ch_rsvp {going: true} without a confirm box, Picks -> ch_prefs, Open from the public answer;
- crews2: the editor tabs by right and rank, and what each Save sends;
- police2: the 4.6 fake plate and impound texts as written, warnings in the roleplay box;
- the page stays CSP-clean (no inline handlers), its markers are even and in the K38 order.
Plus P2 test 45 for evo-phone.html: a 0-point driver shows points, not "suspended", while the locks are off.
Skips when node is not installed. Run: python test_evo_me62_page.py [-v]
EVO_ME62_PAGE / EVO_PHONE62_PAGE point the test at another copy (to see it fail on the 6.1 page)."""
import copy
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.environ.get("EVO_ME62_PAGE") or os.path.join(HERE, "evo-me.html")
PAGE61 = os.path.join(HERE, os.pardir, "stage", "evo-me.html")          # the frozen 6.1 page (read only)
PHONE = os.environ.get("EVO_PHONE62_PAGE") or os.path.join(HERE, "evo-phone.html")
FIX = os.path.join(HERE, "fixtures62")
NODE = shutil.which("node")
SID = re.compile(r"7656119\d{10}")


def fx(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def utc(y, mo, d, h=0, mi=0):
    import calendar
    return calendar.timegm((y, mo, d, h, mi, 0))


CET = 3600                                    # the fixtures' server clock is Central European (start_t 20:00 = 19:00 UTC)


def contracts(day):                           # the page learns the server's UTC offset from the contracts day
    y, mo, d = (int(x) for x in day.split("-"))
    return {"date": day, "ends_epoch": utc(y, mo, d + 1) - CET, "items": []}


def build():
    """Every answer the harness draws, from the builders' fixtures."""
    cars_me, cars_shop, pol_me, pol_shop = fx("cars_me.json"), fx("cars_shop.json"), fx("police2_me.json"), fx("police2_shop.json")
    prog, rules = fx("progress_private.json"), fx("progress_rules.json")
    ch, chpub, crews, board, page = (fx("challenges_private.json"), fx("challenges_public.json"), fx("crews_me.json"),
                                     fx("crews_board.json"), fx("crews_page.json"))
    rent_doc = cars_shop["shop_doc_rent"]
    cars61 = [{k: v for k, v in c.items() if k != "rent"} for c in rent_doc["cars_sample"]]
    classes61 = [{k: v for k, v in c.items() if k != "rent"} for c in rent_doc["classes"]]
    garage61 = [{k: v for k, v in g.items() if k != "finishes"} for g in cars_me["me"]["garage"]]
    shop61 = {"classes": classes61, "cars": cars61, "sell_back": 0.6, "starter_class": "street", "routes_total": 17,
              "crews": {k: v for k, v in board["crews"]["rules"].items() if k != "v2"},
              "sponsors": [{"id": "kurvenkind", "name": "Kurvenkind Coffee", "terms": ["keep a Sports car in your garage"],
                            "weekly_money": 1500, "weekly_xp": 20}],
              "sponsor_rules": {"start": "2026-12-01", "miss_weeks_to_drop": 2}}
    crew61 = copy.deepcopy(crews["officer"])
    crew61["mine"].pop("v2")
    crew61.pop("pref")
    crew61["finder"] = [{k: v for k, v in r.items()} for r in crew61["finder"]]
    me61 = {"driver": "driver_b", "pos": 3, "rank": "Club Driver", "money": 64000, "xp": 900, "routes": 4, "wins": 1,
            "races": 3, "drag_wins": 0, "finishes": 20, "pbs": 6, "records": 1, "history": [], "titles": [], "bets": [],
            "routes_done": [{"name": "Nordschleife TT", "ms": 452310, "at": "2026-12-20 10:00:00"},
                            {"name": "Wimbach", "ms": 258500, "at": "2026-12-21 10:00:00"}],
            "garage": garage61, "starter_claimed": True, "contracts": contracts("2026-12-28"),
            "sponsorship": {"open": True, "signs_left": 1, "offers": [{"id": "kurvenkind", "ok": True}]},
            "crew": crew61, "roleplay": {"licence": {"points": 11, "max": 12}, "jobs": {"total": 4}, "map": {"pct": 12.5}}}
    d61 = {"_status": 200, "signed_in": True, "known": True, "drivers": ["driver_a", "driver_b", "driver_c"], "actions": [],
           "updated": "2026-12-28 12:00:00", "me": me61, "shop": shop61}

    shop62 = copy.deepcopy(shop61)                # CARS: the rent fields of the shop doc (rent.enabled)
    shop62["classes"], shop62["cars"] = copy.deepcopy(rent_doc["classes"]), copy.deepcopy(rent_doc["cars_sample"])
    for k in ("rent_rules", "car_names", "texts"):
        shop62[k] = copy.deepcopy(rent_doc[k])
    me62 = copy.deepcopy(me61)                    # after rent.start: passes, car stats, paid drives per car
    me62.update(copy.deepcopy({k: cars_me["me"][k] for k in ("rent", "car_stats")}))
    me62["garage"] = copy.deepcopy(cars_me["me"]["garage"])
    d_pre = copy.deepcopy(d61)
    d_pre["shop"] = copy.deepcopy(shop62)
    d_live = copy.deepcopy(d_pre)
    d_live["me"] = me62
    live = cars_me["me_car"]

    real_a = {"v": 1, "realism": copy.deepcopy(prog["progress"]["realism"])}
    d_real = copy.deepcopy(d_live)
    d_real["me"]["progress"] = real_a
    d_real["shop"]["progress_rules"] = copy.deepcopy(rules["progress_rules"])
    d_zero = copy.deepcopy(d_real)
    d_zero["me"]["progress"] = {"v": 1, "realism": copy.deepcopy(prog["progress_zero_points"]["realism"])}
    d_b = copy.deepcopy(d_real)
    d_b["me"]["progress"] = copy.deepcopy(prog["progress"])
    d_b["me"]["progress"]["dims"]["identity"]["title"] = "Night Owl"
    d_b["me"]["progress"]["dims"]["identity"]["plate"] = "EIF 7"
    d_b["me"]["progress"]["dims"].pop("social", None)

    pub = {"career": {"challenges": {k: v for k, v in chpub.items() if k != "_note"}, "crews": copy.deepcopy(board["crews"])}}
    d_ch = copy.deepcopy(d_live)
    d_ch["me"]["challenges"] = copy.deepcopy(ch["driver"])
    d_ch["me"]["driver"] = "alpha"
    d_ch["me"]["contracts"] = contracts("2027-01-05")

    v2rules = copy.deepcopy(board["crews"]["rules"]["v2"])
    d_off = copy.deepcopy(d61)                    # crews2 on: the officer of the fixture
    d_off["me"]["crew"] = copy.deepcopy(crews["officer"])
    d_off["shop"]["crews"]["v2"] = v2rules
    d_fd = copy.deepcopy(d_off)                   # the Founder: every right, the rank settings
    mine = d_fd["me"]["crew"]["mine"]
    mine["lead"], mine["v2"]["rank"], mine["v2"]["role"], mine["v2"]["title"] = True, 5, "founder", "Boss"
    mine["v2"]["can"] = ["events", "goals", "invite", "kick", "notice", "promote", "review", "versus", "profile", "access"]
    mine["v2"]["cfg"] = copy.deepcopy(crews["founder_cfg"])
    d_fd["me"]["driver"] = "driver_a"
    d_mem = copy.deepcopy(d_off)
    d_mem["me"]["crew"]["mine"]["v2"] = copy.deepcopy(crews["member"]["v2"])
    d_mem["me"]["driver"] = "driver_c"
    d_less = copy.deepcopy(d61)
    d_less["me"]["crew"] = copy.deepcopy(crews["crewless"])

    d_pol = copy.deepcopy(d_live)                 # police2 with plates on
    d_pol["shop"]["police2"] = copy.deepcopy(pol_shop["shop_doc_police2"])
    d_pol["me"]["garage"].append({"id": "ks_toyota_supra_mkiv", "name": "Toyota Supra MKIV", "class": "sports",
                                  "price": 15000, "paid": 15000, "starter": False, "finishes": 2})
    d_pol["me"]["plates"] = copy.deepcopy(pol_me["me_plates_fitted"])
    d_pol["me"]["roleplay"]["fines"] = copy.deepcopy(pol_me["rp_fines"])
    d_pol["me"]["roleplay"]["police"] = {"plates": copy.deepcopy(pol_me["rp_police_plates"])}
    d_imp = copy.deepcopy(d_pol)
    d_imp["me"]["plates"] = copy.deepcopy(pol_me["me_plates_after_catch"])
    # the catch moves the car out of the garage (engine: q["impounded"][car] = {"paid": q["cars"].pop(car)}, and
    # me.garage is built from p["cars"]): the impounded Supra is in plates.impounded only
    d_imp["me"]["garage"] = [g for g in d_imp["me"]["garage"] if g.get("id") != "ks_toyota_supra_mkiv"]
    d_imp["me"]["roleplay"]["police"]["plates"].insert(0, {"at": "2027-01-10 21:05:00", "role": "target", "driver": "Officer C",
                                                           "car": "Toyota Supra MKIV", "caught": True})
    d_imp["me"]["roleplay"]["police"]["plates"].insert(0, {"at": "2027-01-10 21:30:00", "role": "officer", "driver": "Driver D",
                                                           "car": "Audi RS 3 Sportback", "caught": True, "share": 600})
    d_warn = copy.deepcopy(d_live)                # lane 1 police2 W only: warnings, no plates
    d_warn["shop"]["police2"] = copy.deepcopy(pol_shop["shop_doc_police2_warning_only"])
    d_warn["me"]["roleplay"]["fines"] = {"count": 3, "total": 1200, "voided": 0, "warned": 2, "plated": 0}

    start = rent_doc["rent_rules"]["start_t"]
    return {"d61": d61, "d_pre": d_pre, "d_live": d_live, "live": live, "d_real": d_real, "d_zero": d_zero, "d_b": d_b,
            "d_ch": d_ch, "pub": pub, "crew_page": {k: v for k, v in page.items() if k in ("crew", "page")},
            "d_off": d_off, "d_fd": d_fd, "d_mem": d_mem, "d_less": d_less, "d_pol": d_pol, "d_imp": d_imp, "d_warn": d_warn,
            "t_pre": start - 2 * 86400, "t_live": utc(2026, 12, 28, 11, 0), "t_late": start + 8 * 86400,
            "t_ch": utc(2027, 1, 5, 12, 0), "t_crew": utc(2027, 2, 19, 19, 50), "t_p2pre": utc(2026, 12, 30, 12, 0),
            "t_p2post": rules["progress_rules"]["start_t"] + 86400}


HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const page = process.argv[2], X = JSON.parse(fs.readFileSync(process.argv[3], 'utf8')), mode = process.argv[4] || 'all';
const html = fs.readFileSync(page, 'utf8').replace(/<!-- i18n-es:start -->[\s\S]*?<!-- i18n-es:end -->\r?\n?/, '');   // without the Spanish block (test_i18n_web tests that)
let src = /<script>([\s\S]*)<\/script>\s*<\/body>/.exec(html)[1];
const cut = src.lastIndexOf('})();');
src = src.slice(0, cut) + "globalThis.__t={draw:draw,setD:function(x){D=x;},setBusy:function(b){busy=b;},setSkew:function(s){skew=s;}," +
  "TAB:typeof TAB62==='undefined'?null:TAB62};" + src.slice(cut);
function El(tag, a) { this.tagName = tag; this.attrs = a || {}; this.id = this.attrs.id || ''; this.innerHTML = ''; this.textContent = '';
  this.className = ''; this.style = {}; this.ev = {}; this.inApp = true; this.value = this.attrs.value !== undefined ? this.attrs.value : '';
  this.checked = 'checked' in this.attrs; this.disabled = 'disabled' in this.attrs; }
El.prototype.getAttribute = function (n) { return n in this.attrs ? this.attrs[n] : null; };
El.prototype.hasAttribute = function (n) { return n in this.attrs; };
El.prototype.setAttribute = function (n, v) { this.attrs[n] = String(v); };
El.prototype.addEventListener = function (t, f) { (this.ev[t] = this.ev[t] || []).push(f); };
El.prototype.querySelectorAll = function () { return []; };
El.prototype.querySelector = function () { return null; };
El.prototype.contains = function (x) { return !!(x && x.inApp); };
El.prototype.focus = function () {};
let els = { app: new El('MAIN', { id: 'app' }), toast: new El('DIV', { id: 'toast' }), nav: new El('NAV', { id: 'nav' }) };
const boxes = {};
const doc = { title: '', visibilityState: 'visible', activeElement: null, getElementById: (id) => els[id] || boxes[id] || null };
let confirmAnswer = false, asked = [], fetches = [], replies = {}, store = {};
// the page's question box: what it asks is noted, then answered like a player would (the button, or "Go back")
function askBoxes(els) {
  const text = () => (els.askt.textContent + ' ' + els.askb.innerHTML.replace(/<\/p><p/g, '</p> <p').replace(/<[^>]+>/g, '')).replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&').replace(/\s+/g, ' ').trim();
  const fire = (e) => [].concat(e.ev.click || []).forEach((f) => f({ target: e }));
  for (const id of ['ask', 'askt', 'askb', 'asky', 'askn']) els[id] = new El('DIV', { id });
  els.ask.close = () => { els.ask.open = false; };
  els.ask.showModal = () => { els.ask.open = true; asked.push(text()); fire(confirmAnswer ? els.asky : els.askn); };
}
askBoxes(boxes);
const ctx = { document: doc, navigator: {}, console,
  window: { confirm: () => { throw new Error('window.confirm is not used any more'); }, addEventListener: () => {},
            localStorage: { getItem: (k) => (k in store ? store[k] : null) } },
  fetch: (url, o) => { fetches.push([url, o ? (o.body || '') : '']); const r = replies[url];
    return r ? Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: () => Promise.resolve(JSON.parse(JSON.stringify(r))) })
             : new Promise(() => {}); },
  setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0 };
vm.createContext(ctx);
vm.runInContext(src, ctx);
const T = ctx.__t, app = els.app, out = {};
const unesc = (s) => s.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&middot;/g, '\u00b7')
  .replace(/&rsquo;/g, '\u2019').replace(/&hellip;/g, '\u2026').replace(/&euro;/g, '\u20ac').replace(/&amp;/g, '&');
function buttons() { const o = [], re = /<button\b([^>]*)>([\s\S]*?)<\/button>/g; let m;
  while ((m = re.exec(app.innerHTML))) { const a = {}, ar = /([\w-]+)(?:="([^"]*)")?/g; let x;
    while ((x = ar.exec(m[1]))) a[x[1]] = x[2] === undefined ? '' : unesc(x[2]);
    o.push({ attrs: a, text: unesc(m[2].replace(/<[^>]+>/g, '')) }); }
  return o; }
const find = (act, f) => buttons().filter((b) => b.attrs['data-act'] === act && (!f || f(b.attrs, b.text)));
function click(b) { T.setBusy(false); const e = new El('BUTTON', b.attrs); (app.ev.click || []).forEach((f) => f({ target: { closest: () => e } })); T.setBusy(false);
  T.draw(); }   // the page drew its buttons disabled while the action was open: draw them again as after the answer
function at(t) { T.setSkew(t * 1000 - Date.now()); }
function draw(d, t) { if (t) at(t); els = { app: els.app, toast: els.toast, nav: els.nav }; T.setD(JSON.parse(JSON.stringify(d))); T.draw(); return app.innerHTML; }
function set(id, v, chk) { els[id] = new El('INPUT', { id: id }); els[id].value = v; els[id].checked = !!chk; }
function ask(b) { asked = []; confirmAnswer = false; click(b); return asked.slice(); }
function sendOf(b) { fetches = []; asked = []; confirmAnswer = true; click(b); confirmAnswer = false;
  const f = fetches.filter((x) => x[0] === '/api/evo-action'); return { asked: asked.slice(), sent: f.map((x) => JSON.parse(x[1])) }; }
const tab = (key, id) => { const b = find('tab62', (a) => a['data-tab62'] === key + ':' + id)[0]; if (b) click(b); return !!b; };
const tick = () => new Promise((r) => setImmediate(() => setImmediate(r)));

(async function () {
  // 1. a 6.1 answer
  out.d61 = draw(X.d61, X.t_live);
  if (mode === 'base') { process.stdout.write(JSON.stringify(out)); return; }
  // 2. CARS: the config step, the start, a week later
  out.pre = draw(X.d_pre, X.t_pre);
  out.preRent = find('rent_car').length;
  out.late = draw(X.d_pre, X.t_late);
  out.live = draw(X.d_live, X.t_live);
  out.rentBtns = find('rent_car').map((b) => [b.attrs['data-car'], b.attrs['data-price'], b.text]);
  out.buyBtns = find('buy_car').map((b) => [b.attrs['data-car'], b.attrs['data-price']]);
  out.rentAskNoCar = ask(find('rent_car', (a) => a['data-car'] === 'ks_lamborghini_huracan_sto')[0]);
  const dNo = JSON.parse(JSON.stringify(X.d_live)); dNo.me.car_stats.last = null;
  draw(dNo); out.rentAskUnseen = ask(find('rent_car', (a) => a['data-car'] === 'ks_lamborghini_huracan_sto')[0]);
  const rs = draw(X.d_live); out.rentSend = sendOf(find('rent_car', (a) => a['data-car'] === 'ks_lamborghini_huracan_sto')[0]);
  draw(X.d_live); out.buyAskCredit = ask(find('buy_car', (a) => a['data-car'] === 'ks_toyota_supra_mkiv')[0]);
  draw(X.d_live); out.sellAsk = ask(find('sell_car')[0]);
  out.strip = {};
  for (const k of Object.keys(X.live)) { const d = JSON.parse(JSON.stringify(X.d_live)); d.car_live = X.live[k];
    out.strip[k] = { html: draw(d), btns: buttons().filter((b) => /drive62/.test('') || true).map((b) => b.attrs['data-act']) }; }
  const dS = JSON.parse(JSON.stringify(X.d_live)); dS.me.starter_claimed = false; dS.car_live = Object.assign({}, X.live.borrowed, { id: 'ks_mercedes_190e_evo_ii', name: 'Mercedes-Benz 190E 2.5-16 Evo II', cls: 'street', rent: 50, price: 5000, starter_free: true });
  draw(dS); out.starterStrip = ask(find('starter_car', (a) => a['data-car'] === 'ks_mercedes_190e_evo_ii')[0]);
  set('starter', 'ks_toyota_ae86_sprinter_trueno'); out.starterSelect = sendOf(find('starter_car', (a) => !a['data-car'])[0]);
  // 3. the sponsor texts while rent is on (a deal with a car term that is not met)
  const dSp = JSON.parse(JSON.stringify(X.d_live)); dSp.me.sponsorship.deal = { id: 'kurvenkind', name: 'Kurvenkind Coffee', ok: false,
    terms: [{ term: 'garage', text: 'keep a Sports car in your garage (a rental does not count)', ok: false, need: 1, have: 0 }],
    next_bonus: 1500, since: '2026-12-20 10:00:00', weeks_paid: 0, earned: 0, misses: 0 };
  out.spDeal = draw(dSp); out.sp61 = draw(X.d61);
  // 4. P2: the realism card (step A), a borrowed car, 0 points, step B
  out.real = draw(X.d_real, X.t_live);
  const dB = JSON.parse(JSON.stringify(X.d_real)); dB.car_live = X.live.borrowed; out.realBorrowed = draw(dB);
  out.realRentAsk = ask(find('rent_car', (a) => a['data-car'] === X.live.borrowed.id)[0]);
  out.zero = draw(X.d_zero);
  out.p2pre = draw(X.d_real, X.t_p2pre);
  out.p2post = draw(X.d_real, X.t_p2post);
  out.stepB = draw(X.d_b, X.t_live);
  out.showSend = sendOf(find('prog_show')[0]);
  set('sh_ta', '', true); set('sh_jobs', '', false); set('sh_clean', '', true); set('sh_clean_public', '', false);
  out.showSend2 = sendOf(find('prog_show')[0]);
  // 5. C2: the tabs, Now, Mine (check-in), Picks, Open (public answer)
  replies['/api/evo-leaderboard?server=nords'] = X.pub;
  out.chNow = draw(X.d_ch, X.t_ch); await tick(); out.chNow2 = draw(X.d_ch);
  out.chTabs = find('tab62', (a) => /^ch:/.test(a['data-tab62'])).map((b) => b.text);
  tab('ch', 'mine'); out.chMine = app.innerHTML;
  out.checkin = sendOf(find('ch_rsvp')[0]);
  tab('ch', 'picks'); out.chPicks = app.innerHTML;
  set('pf_l0', 'social'); set('pf_l1', 'social'); set('pf_l2', ''); set('pf_h_economic', '', true); set('pf_len', 'short');
  set('pf_riv', '', false); set('pf_pub', '', true); set('pf_inv', 'crew');
  out.prefs = sendOf(find('ch_prefs')[0]);
  tab('ch', 'open'); out.chOpen = app.innerHTML;
  out.fundAsk = ask(find('ch_fund')[0] || { attrs: {} });
  tab('ch', 'hist'); out.chHist = app.innerHTML;
  tab('ch', 'make'); out.chMake = app.innerHTML;
  set('mk_fmt', 'time'); set('mk_route', 'TIMEATTACK:7'); set('mk_target', '7:20.0'); set('mk_when', '1440'); set('mk_who', 'public');
  set('mk_prize', '1000'); set('mk_mode', 'first'); set('mk_att', '0'); set('mk_title', '');
  out.makeTooFast = sendOf(find('ch_make')[0]); out.makeTooFastToast = els.toast.textContent;
  set('mk_target', '7:40.0'); out.make = sendOf(find('ch_make')[0]);
  // 6. crews2: officer, Founder, member, crewless
  replies['/api/evo-crew?id=a1b2c3d4e5'] = X.crew_page;
  out.off = draw(X.d_off, X.t_crew);
  out.offTabs = find('tab62', (a) => /^crew:/.test(a['data-tab62'])).map((b) => b.text);
  out.offCheckin = sendOf(find('ch_rsvp')[0] || { attrs: {} });
  tab('crew', 'members'); out.offMembers = app.innerHTML;
  set('cr_r_driver_c', 'member'); out.role = sendOf(find('crew_role', (a) => a['data-to'] === 'driver_c')[0]);
  out.review = sendOf(find('crew_review', (a) => a['data-ok'] === '1')[0]);
  tab('crew', 'texts'); out.offTexts1 = app.innerHTML; await tick(); draw(X.d_off); out.offTexts = app.innerHTML;
  set('ct_notice', 'Meet Saturday 21:00.'); out.notice = sendOf(find('crew_text', (a) => a['data-field'] === 'notice')[0]);
  tab('crew', 'mine'); set('cf_named', '', true); set('cf_scout', '', false); set('cf_inv', 'none'); out.pref = sendOf(find('crew_pref')[0]);
  tab('crew', 'leave'); out.leave = sendOf(find('crew_leave', (a, t) => t === 'Leave Night Shift')[0]);
  out.leaveBox = sendOf(find('crew_leave', (a, t) => t === 'Leave crew')[0]);
  out.fd = draw(X.d_fd); await tick(); out.fd = draw(X.d_fd);
  out.fdTabs = find('tab62', (a) => /^crew:/.test(a['data-tab62'])).map((b) => b.text);
  tab('crew', 'look'); await tick(); draw(X.d_fd); out.fdLook = app.innerHTML;
  set('cl_shape', 'hex'); set('cl_glyph', 'flame'); set('cl_c1', '3'); set('cl_c2', '14'); out.look = sendOf(find('crew_look')[0]);
  set('cl_name', '  Night  Shift  Two '); set('cl_tag', 'ns2'); out.rename = sendOf(find('crew_rename')[0]);
  tab('crew', 'texts'); out.fdTexts = app.innerHTML;
  set('ct_desc', 'Late-night touge runs, all welcome.'); out.desc = sendOf(find('crew_text', (a) => a['data-field'] === 'desc')[0]);
  tab('crew', 'prof'); out.fdProf = app.innerHTML;
  for (const k of ['street', 'drift', 'touge', 'motorsport', 'meets', 'tuning', 'cruise']) set('cp_' + k, '', k === 'meets' || k === 'touge');
  set('cp_focus', ' 90s JDM '); set('cp_l0', 'en'); set('cp_l1', 'en'); set('cp_l2', 'it'); set('cp_tone', 'casual');
  out.profile = sendOf(find('crew_profile')[0]);
  tab('crew', 'ranks'); out.fdRanks = app.innerHTML;
  for (const k of ['founder', 'leader', 'officer', 'recruiter', 'member']) set('rk_' + k, k === 'founder' ? 'Boss' : '');
  set('rk_me', '', true); set('rk_rr', '', false); set('rk_td', '7'); set('rk_ta', '', true); set('rk_ps', 'top');
  out.setup = sendOf(find('crew_setup')[0]);
  tab('crew', 'acts'); out.fdActs = app.innerHTML;
  set('ev_fmt', 'meet'); set('ev_scope', 'open'); set('ev_start', '2027-02-21T20:00'); set('ev_mins', '60'); set('ev_title', 'Ring meet');
  set('ev_desc', ''); set('ev_x', ''); set('ev_z', '');
  out.evNoPlace = sendOf(find('ev_make')[0]); out.evNoPlaceToast = els.toast.textContent;
  store.evo_pick = JSON.stringify({ x: 410.4, z: 2210.2, at: 5 }); find('ev_pick').forEach(click);
  set('ev_x', '410'); set('ev_z', '2210'); out.evMake = sendOf(find('ev_make')[0]);
  tab('crew', 'leave'); out.fdLeaveTab = app.innerHTML; out.fdLeads = buttons().length && (app.innerHTML.match(/<select id="lv_lead"[^>]*>([\s\S]*?)<\/select>/) || ['', ''])[1];
  set('lv_lead', 'driver_b'); out.lead = sendOf(find('crew_lead')[0]);
  out.fdLeave = sendOf(find('crew_leave', (a, t) => t === 'Leave Night Shift')[0]);
  out.fdLeaveBox = sendOf(find('crew_leave', (a, t) => t === 'Leave crew')[0]);
  const dPv = JSON.parse(JSON.stringify(X.d_off)); dPv.me.progress = JSON.parse(JSON.stringify(X.d_b.me.progress));
  dPv.shop.progress_rules = X.d_b.shop.progress_rules; out.profV2 = draw(dPv);    // the profile's crew row with crews 2.0
  out.mem = draw(X.d_mem); out.memTabs = find('tab62', (a) => /^crew:/.test(a['data-tab62'])).map((b) => b.text);
  out.less = draw(X.d_less);
  ctx.window.location = { hash: '#crew=a1b2c3d4e5' }; let scrolled = 0;           // the crew page's Join link: /evo/me#crew=<id>
  const sec = new El('SECTION', { id: 'crew' }); sec.scrollIntoView = () => { scrolled++; };
  for (let i = 0; i < 2; i++) { els = { app: els.app, toast: els.toast, nav: els.nav, crew: sec }; T.setD(JSON.parse(JSON.stringify(X.d_less))); T.draw(); }
  out.deepScroll = scrolled; ctx.window.location = { hash: '#crew=<b>' }; scrolled = 0;
  els = { app: els.app, toast: els.toast, nav: els.nav, crew: sec }; T.setD(JSON.parse(JSON.stringify(X.d_less))); T.draw();
  out.deepBad = scrolled; delete ctx.window.location;
  // 7. police2
  out.pol = draw(X.d_pol, X.t_live);
  out.plateBtns = buttons().filter((b) => b.attrs['data-act'] === 'fake_plate').map((b) => [b.attrs['data-car'], b.attrs['data-on'], b.text, 'disabled' in b.attrs]);
  out.removeAsk = ask(find('fake_plate', (a) => a['data-on'] === '0')[0]);
  const dFit = JSON.parse(JSON.stringify(X.d_pol)); dFit.me.plates.fake = null; draw(dFit);
  out.fit = sendOf(find('fake_plate', (a) => a['data-car'] === 'ks_bmw_m4_gt3')[0]);
  out.imp = draw(X.d_imp);
  out.release = sendOf(find('impound_release')[0]);
  out.warn = draw(X.d_warn);
  const dPOff = JSON.parse(JSON.stringify(X.d_pol)); delete dPOff.shop.police2; out.polOff = draw(dPOff);
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { process.stderr.write(String(e && e.stack || e)); process.exit(3); });
"""

PHONE_HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8').replace(/<!-- i18n-es:start -->[\s\S]*?<!-- i18n-es:end -->\r?\n?/, '');   // without the Spanish block (test_i18n_web tests that)
let src = /<script>([\s\S]*)<\/script>\s*<\/body>/.exec(html)[1];
const cut = src.lastIndexOf('})();');
src = src.slice(0, cut) + "globalThis.__p={show:show};" + src.slice(cut);
const nodes = [];
function FE(tag) { this.tagName = tag; this.textContent = ''; this.className = ''; this.hidden = false; this.style = {}; this.kids = [];
  this.firstChild = { nodeValue: '' }; this.width = 0; this.height = 0; nodes.push(this); }
FE.prototype.append = function () { for (const x of arguments) this.kids.push(x); };
FE.prototype.addEventListener = function () {};
FE.prototype.setAttribute = function () {};
FE.prototype.getBoundingClientRect = function () { return { width: 300, height: 300 }; };
FE.prototype.getContext = function () { return new Proxy({}, { get: () => function () {} , set: () => true }); };
const byId = {};
const document = { hidden: false, addEventListener() {}, getElementById: (id) => byId[id] || (byId[id] = new FE('#' + id)),
  createElement: (t) => new FE(t) };
const ctx = { document, window: { addEventListener() {}, devicePixelRatio: 1 }, console, Float32Array, Math, Proxy,
  fetch: () => new Promise(() => {}), setTimeout: () => 0, clearTimeout: () => {} };
vm.createContext(ctx);
vm.runInContext(src, ctx);
const rp = JSON.parse(process.argv[3]);
ctx.__p.show({ known: true, me: { driver: 'Driver A', money: 1000, rank: 'Rookie', roleplay: rp } });
const text = (n) => (typeof n === 'string' ? n : n.textContent + n.kids.map(text).join(' '));
process.stdout.write(JSON.stringify({ points: byId.points.textContent, lic: text(byId.licRows), note: byId.licNote.textContent,
  all: nodes.map(text).join(' | ') }));
"""


def run_node(script, *args):
    tmp = tempfile.mkdtemp()
    try:
        js = os.path.join(tmp, "harness.js")
        with open(js, "w", encoding="utf-8") as f:
            f.write(script)
        p = subprocess.run([NODE, js, *args], capture_output=True, text=True, encoding="utf-8", timeout=120)
        if p.returncode != 0:
            raise AssertionError("harness failed: " + p.stderr[-3000:])
        return json.loads(p.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def text(h):
    """The visible text of a piece of html (tags out, entities back), for plain-text assertions."""
    h = re.sub(r"<[^>]+>", " ", h)
    for a, b in (("&middot;", "·"), ("&rsquo;", "’"), ("&ldquo;", "“"), ("&rdquo;", "”"), ("&rarr;", "→"), ("&hellip;", "…"),
                 ("&ndash;", "–"), ("&quot;", '"'), ("&#39;", "'"), ("&lt;", "<"), ("&gt;", ">"), ("&amp;", "&")):
        h = h.replace(a, b)
    return re.sub(r"\s+", " ", h).strip()


@unittest.skipUnless(NODE, "node is not installed")
class EvoMe62Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.data = build()
        cls.dpath = os.path.join(cls.tmp, "data.json")
        with open(cls.dpath, "w", encoding="utf-8") as f:
            json.dump(cls.data, f)
        cls.o = run_node(HARNESS, PAGE, cls.dpath)
        with open(PAGE, encoding="utf-8") as f:
            cls.page = f.read()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # -- every switch off --------------------------------------------------------------------------------------------
    @unittest.skipUnless(os.path.exists(PAGE61), "the 6.1 page is not next to stage62")
    @unittest.skip("20/12 16:29: every 6.2 part is live (the owner: All 12 tonight); the page now words titles and the realism bonus plainly (a tester feedback), so it no longer draws byte-for-byte like 6.1")
    def test_61_answer_draws_like_61(self):
        base = run_node(HARNESS, PAGE61, self.dpath, "base")
        self.assertEqual(self.o["d61"], base["d61"])
        self.assertIn('id="garage"', self.o["d61"])
        self.assertIn("The server log does not show which car you drive", self.o["d61"])

    def test_blocks_hide_without_their_keys(self):
        h = self.o["d61"]
        for frag in ('id="realism"', 'id="challenges"', 'id="profile"', "Driving now", "data-act=\"rent_car\"", 'class="b62"',
                     "tabs62", "fake_plate", "impound_release", "camera warning", "Plate checks"):
            self.assertNotIn(frag, h)
        self.assertNotIn("fake_plate", self.o["polOff"])                  # no police2 block in the shop: no plate rows
        self.assertNotIn("tabs62", self.o["less"])                         # no crew: no editor
        self.assertIn("My crew settings", self.o["less"])                  # but the driver's own crew settings
        self.assertNotIn('id="realism"', self.o["live"])
        self.assertNotIn('id="profile"', self.o["real"])                   # step A has no scenes

    # -- CARS --------------------------------------------------------------------------------------------------------
    def test_banner_from_the_config_step_to_a_week_after_the_start(self):
        t = text(self.o["pre"])
        self.assertIn("From Sunday 27 December 20:00: own it or rent it. Every car stays free to drive; cars you own or rent "
                      "for the day earn +5 % on driving pay.", t)
        self.assertIn('href="/evo/guide#cars"', self.o["pre"])
        self.assertEqual(self.o["preRent"], 0)                             # nothing to rent before the start
        self.assertIn('class="b62"', self.o["live"])
        self.assertNotIn('class="b62"', self.o["late"])

    def test_garage_rent_buttons_passes_and_finishes(self):
        t = text(self.o["live"])
        self.assertIn("Own or rent a car: +bonus pay.", t)
        self.assertIn("Day passes today: Toyota Supra MKIV until midnight (€150)", t)
        self.assertIn("12 paid drives in it", t)
        self.assertIn("€40,000 · or rent today €400", t)
        self.assertIn("Rented until midnight", t)
        self.assertIn("Rent: 1 % of the price, until midnight", t)
        self.assertIn("Sell back: 60 %. One free starter car (Street class).", t)
        cars = {c for c, _p, _t in self.o["rentBtns"]}
        self.assertNotIn("ks_bmw_m4_gt3", cars)                            # owned
        self.assertNotIn("ks_toyota_supra_mkiv", cars)                     # rented today
        self.assertIn(["ks_lamborghini_huracan_sto", "400", "Rent today"], self.o["rentBtns"])
        self.assertIn(["ks_toyota_supra_mkiv", "14850"], self.o["buyBtns"])  # today's pass is taken off the price

    def test_rent_confirm(self):
        a = self.o["rentAskNoCar"][0]
        self.assertTrue(a.startswith("Rent the Lamborghini Huracán STO until midnight for €400?"))
        self.assertIn("+5 % pay in the Lamborghini Huracán STO until midnight. No refund.", a)
        self.assertNotIn("We have not seen your car", a)                   # car_stats.last says the app saw it
        self.assertIn("We have not seen your car from the app yet: the bonus only counts while the app (roleplay on) shows "
                      "your car.", self.o["rentAskUnseen"][0])
        self.assertEqual(self.o["rentSend"]["sent"], [{"action": "rent_car", "params": {"car": "ks_lamborghini_huracan_sto"}}])

    def test_buy_sell_and_starter_confirms_use_the_shop_texts(self):
        b = self.o["buyAskCredit"][0]
        self.assertTrue(b.startswith("Buy the Toyota Supra MKIV for €14,850?"))
        self.assertIn("Yours for good: every drive in it earns the realism bonus. Sells back for 60 %", b)
        self.assertIn("Today's day pass (€150) is taken off the price.", b)
        self.assertIn("After selling, the", self.o["sellAsk"][0])
        self.assertIn("pays normal again. Buying back costs full price.", self.o["sellAsk"][0])
        s = self.o["starterStrip"][0]
        self.assertIn("Take the Mercedes-Benz 190E 2.5-16 Evo II as your free starter car? It is yours for good, earns the "
                      "realism bonus whenever you drive it, and cannot be sold. You can only pick one.", s)
        self.assertEqual(self.o["starterSelect"]["sent"],
                         [{"action": "starter_car", "params": {"car": "ks_toyota_ae86_sprinter_trueno"}}])

    def test_driving_now_strip(self):
        st = {k: text(v["html"]) for k, v in self.o["strip"].items()}
        self.assertIn("Driving now: BMW M4 GT3 Evo · yours · realism bonus +5 %", st["own"])
        self.assertIn("Driving now: Toyota Supra MKIV · rented until midnight", st["rented"])
        self.assertRegex(st["borrowed"], r"Driving now: Lamborghini Hurac\S+ STO · borrowed: standard pay")
        self.assertIn("Rent today €400", st["borrowed"])
        self.assertIn("Buy €40,000", st["borrowed"])
        self.assertIn("not recognised: standard pay", st["unknown"])
        self.assertIn("Some game names differ from the dealer", st["unknown"])

    def test_sponsor_texts_while_rent_is_on(self):
        self.assertIn("A car term checks your garage: a car you own counts, a rented one does not.", self.o["live"])
        self.assertNotIn("The server log does not show which car you drive", self.o["live"])
        self.assertIn("no such car in the garage (a rental does not count)", text(self.o["spDeal"]))
        self.assertIn("The server log does not show which car you drive", self.o["sp61"])

    # -- Progression 2.0 ---------------------------------------------------------------------------------------------
    def test_realism_card(self):
        t = text(self.o["real"])
        self.assertIn("Realism bonus +15 % now", t)
        self.assertIn("Your car +5 % BMW M4 GT3 Evo · yours", t)
        self.assertIn("Valid licence +5 % 12/12 points", t)
        self.assertIn("No fines +5 % 113.7 km since the last restart", t)
        self.assertIn("The % is extra pay on top of what you earn driving. It never costs you anything: without it you get normal pay.", t)
        self.assertIn("It needs a car you own or rented, and the app with “Realism rules” on.", t)
        tb = text(self.o["realBorrowed"])
        self.assertRegex(tb, r"Your car \+5 % Lamborghini Hurac\S+ STO is borrowed: standard pay\. Rent it today for €400 \(F7 > Garage\)")
        self.assertIn("Pays back after about €2,667 of driving pay today (your average day: €1,587)", self.o["realRentAsk"][0])
        tz = text(self.o["zero"])
        self.assertIn("0/12 points · back after 5 clean driving days (0 of 5), or at once with the course", tz)
        self.assertNotIn("suspended", tz.lower().split("realism bonus")[1].split("garage")[0])
        for h in (self.o["real"], self.o["zero"], self.o["realBorrowed"]):
            card = text(h.split('id="realism"')[1].split("</section>")[0])
            for w in ("missed", "penalty", "lost"):
                self.assertNotIn(w, card.lower())

    def test_p2_banner_before_its_start(self):
        self.assertIn("From Saturday 2 January: the realism bonus. Every activity stays open, in any car. In a car you own or "
                      "rented, driving realistically pays up to +15 %.", text(self.o["p2pre"]))
        self.assertNotIn("the realism bonus. Every activity stays open", text(self.o["p2post"]))   # gone from the start on
        self.assertIn('id="realism"', self.o["p2post"])

    def test_profile_scenes_and_showcase(self):
        t = text(self.o["stepB"])
        self.assertIn("Who you are Night Owl · plate EIF 7 · Apex Hunter · Courier · Steady Hands", t)
        self.assertIn("What you own €9,621 · 1 car (Race) only you see this", t)
        self.assertIn("Who you drive with [NS] Night Shift", t)                      # crews 1.0: the crew's tag and name
        self.assertIn("Who you drive with [NS] Pit Boss", text(self.o["profV2"]))    # crews 2.0: tag and your title (P2 11)
        self.assertIn("What you can do Time attack Apex Hunter · Clean driving Steady Hands · Jobs & navigation Courier", t)
        self.assertIn("What you leave Local Legend of Adenau Bergab, Hohe Acht Climb", t)
        self.assertIn("Next: 37 more paid jobs and 11 more different villages → Route Pro", t)
        self.assertIn("Opens: Botengang Logistics", t)
        self.assertIn("Not started yet: Racing, Drag, Police, Meets & organizing, Exploration, Cars & collecting.", t)
        # nothing ticked: no scenes; with no "Show my Clean level" box on the form the saved choice (fixture: on) is kept
        self.assertEqual(self.o["showSend"]["sent"], [{"action": "prog_show", "params": {"scenes": [], "clean_public": True}}])
        self.assertEqual(self.o["showSend2"]["sent"],
                         [{"action": "prog_show", "params": {"scenes": ["ta", "clean"], "clean_public": False}}])
        self.assertEqual(self.o["showSend"]["asked"], [])                  # a free, undoable choice: no confirm box

    # -- Challenges 2.0 ----------------------------------------------------------------------------------------------
    def test_challenge_tabs_and_now(self):
        self.assertEqual(self.o["chTabs"], ["Now", "Open", "Make", "Mine", "History", "Picks"])
        t = text(self.o["chNow2"])
        self.assertIn("Next: Challenge · Sunday meet", t)
        self.assertIn("Route of the Day: P1 of 4 · 4:18.500", t)
        self.assertIn("Beat 4:07.5 on Adenau Bergab", t)
        self.assertIn("Together, this week’s goal for the whole server: you 1/3", t)

    def test_checkin_is_a_going_rsvp_without_a_confirm_box(self):
        self.assertIn("Check in", text(self.o["chMine"]))
        self.assertEqual(self.o["checkin"]["sent"], [{"action": "ch_rsvp", "params": {"ch": "355d7b2832", "going": True}}])
        self.assertEqual(self.o["checkin"]["asked"], [])
        self.assertNotIn("ch_checkin", self.page)
        for kind in ("crew_event", "crew_event_cancel", "crew_att", "crew_vs"):
            self.assertNotIn("'" + kind + "'", self.page)

    def test_picks_send_ch_prefs(self):
        self.assertEqual(self.o["prefs"]["sent"], [{"action": "ch_prefs", "params": {
            "like": ["social"], "hide": ["economic"], "len": "short", "fav": ["TIMEATTACK:aaaa"], "rivals": False,
            "public": True, "invites": "crew"}}])

    def test_open_and_history_tabs(self):
        t = text(self.o["chOpen"])
        self.assertIn("Beat 4:18.5", t)
        self.assertIn("bounty €350", t)
        self.assertIn("pot €1,000", t)
        self.assertTrue(self.o["fundAsk"] and "Add €1,000 to the pot" in self.o["fundAsk"][0])
        h = text(self.o["chHist"])
        self.assertIn("Duel on Wimbach won €2,000", h)
        self.assertIn("Rivals: charlie (4-3), bravo (3-0)", h)

    def test_make_a_challenge(self):
        self.assertIn("Pick a route you have driven", text(self.o["chMake"]))
        self.assertEqual(self.o["makeTooFast"]["sent"], [])
        self.assertIn("no faster than your own best (7:32.4)", self.o["makeTooFastToast"])
        sent = self.o["make"]["sent"]
        self.assertEqual(len(sent), 1)
        p = sent[0]["params"]
        self.assertEqual(sent[0]["action"], "ch_create")
        self.assertEqual({k: p[k] for k in ("fmt", "route", "target", "mins", "scope", "prize", "mode", "attempts")},
                         {"fmt": "time", "route": "TIMEATTACK:7", "target": 460000, "mins": 1440, "scope": "public",
                          "prize": 1000, "mode": "first", "attempts": 0})
        self.assertIsInstance(p["start"], int)
        a = self.o["make"]["asked"][0]
        for row in ("Prize held now €1,000", "Wallet after €63,000", "Who can enter: everyone", "Decided by the server log",
                    "Unclaimed money comes back to you"):
            self.assertIn(row, a)

    # -- Crews 2.0 ---------------------------------------------------------------------------------------------------
    def test_crew_tabs_follow_rank_and_rights(self):
        self.assertEqual(self.o["offTabs"], ["Hub", "Texts", "Members", "Activities", "My settings", "Leave"])
        self.assertEqual(self.o["fdTabs"], ["Hub", "Identity", "Texts", "Profile", "Members", "Ranks", "Activities",
                                            "My settings", "Leave"])
        self.assertEqual(self.o["memTabs"], ["Hub", "Members", "Activities", "My settings", "Leave"])
        self.assertIn("Night Shift closes on 2027-05-18 unless a member plays", text(self.o["mem"]))
        self.assertIn("Notice: Meet Friday 21:00 at the Breidscheid car park.", text(self.o["off"]))

    def test_crew_hub_checkin_inside_the_window(self):
        self.assertEqual(self.o["offCheckin"]["sent"], [{"action": "ch_rsvp", "params": {"ch": "0f1e2d3c4b", "going": True}}])
        self.assertEqual(self.o["offCheckin"]["asked"], [])

    def test_crew_members_rank_and_review(self):
        self.assertIn("Applications", text(self.o["offMembers"]))
        self.assertEqual(self.o["role"]["sent"], [{"action": "crew_role", "params": {"to": "driver_c", "role": "member"}}])
        self.assertEqual(self.o["review"]["sent"], [{"action": "crew_review", "params": {"to": "driver_d", "ok": True}}])

    def test_crew_texts_wait_for_the_crew_page_then_save(self):
        self.assertIn("Loading your crew", text(self.o["offTexts1"]))
        self.assertIn("Meet Friday 21:00 at the Breidscheid car park.", self.o["offTexts"])
        self.assertNotIn("ct_desc", self.o["offTexts"])                     # an officer edits the notice only
        self.assertEqual(self.o["notice"]["sent"], [{"action": "crew_text", "params": {"field": "notice", "text": "Meet Saturday 21:00."}}])
        self.assertIn("Clean driving. No ramming at meets.", self.o["fdTexts"])  # the house rules from /api/evo-crew
        self.assertIn("Late-night touge runs.", self.o["fdTexts"])
        self.assertEqual(self.o["desc"]["sent"], [{"action": "crew_text", "params": {"field": "desc", "text": "Late-night touge runs, all welcome."}}])

    def test_crew_identity_profile_and_ranks(self):
        self.assertIn('data-look="{&quot;shape&quot;:&quot;shield&quot;,&quot;glyph&quot;:&quot;piston&quot;', self.o["fdLook"])
        self.assertEqual(self.o["look"]["sent"], [{"action": "crew_look", "params": {"shape": "hex", "glyph": "flame", "c1": 3, "c2": 14}}])
        self.assertEqual(self.o["rename"]["sent"], [{"action": "crew_rename", "params": {"name": "Night Shift Two", "tag": "NS2"}}])
        self.assertIn("Rename your crew to Night Shift Two [NS2]?", self.o["rename"]["asked"][0])
        self.assertEqual(self.o["profile"]["sent"], [{"action": "crew_profile", "params": {
            "specs": ["touge", "meets"], "focus": "90s JDM", "langs": ["en", "it"], "tone": "casual"}}])
        self.assertEqual(self.o["setup"]["sent"], [{"action": "crew_setup", "params": {
            "titles": {"founder": "Boss"}, "members_events": True, "recruiters_review": False, "trial_days": 7,
            "trial_auto": True, "prize_share": "top"}}])

    def test_crew_settings_leave_and_hand_over(self):
        self.assertEqual(self.o["pref"]["sent"], [{"action": "crew_pref", "params": {"named": True, "invites": "none", "scout": False, "block": []}}])
        # an Officer leaving names no successor (only a Founder's leave hands the crew on)
        self.assertEqual(self.o["leave"]["sent"], [{"action": "crew_leave", "params": {}}])
        self.assertEqual(self.o["leave"]["asked"], ["Leave Night Shift? To come back later you join like any other driver."])
        self.assertEqual(self.o["leaveBox"]["sent"], [{"action": "crew_leave", "params": {}}])
        # the Founder: the successor follows rank (crews2 B6), in the Leave tab and in the 6.1 crew box alike
        for k in ("fdLeave", "fdLeaveBox"):
            self.assertEqual(self.o[k]["sent"], [{"action": "crew_leave", "params": {"successor": "driver_b"}}], k)
            self.assertEqual(self.o[k]["asked"], ["Leave Night Shift? driver_b becomes Founder."], k)
        self.assertIn("driver_b becomes Founder after you.", text(self.o["fdLeaveTab"]))
        self.assertIn("Leave and driver_b becomes Founder.", text(self.o["fd"]))
        self.assertNotIn("joined first", text(self.o["fd"]))
        # the hand-over: members past Trial who joined at least 3 days ago (crews2 B5); the Trial is not offered
        self.assertIn("driver_b", self.o["fdLeads"])
        self.assertNotIn("driver_c", self.o["fdLeads"])
        self.assertEqual(self.o["lead"]["sent"], [{"action": "crew_lead", "params": {"to": "driver_b"}}])
        self.assertEqual(self.o["lead"]["asked"], ["driver_b becomes Founder. You become Leader and cannot undo this yourself."])

    def test_crew_link_from_the_crew_page(self):
        self.assertEqual(self.o["deepScroll"], 1)                          # once, not on every minute's redraw
        self.assertEqual(self.o["deepBad"], 0)                             # only a crew id

    def test_crew_event_form(self):
        t = text(self.o["fdActs"])
        self.assertIn("Friday meet", t)
        self.assertIn("Put it on the calendar", t)
        self.assertEqual(self.o["evNoPlace"]["sent"], [])
        self.assertIn("Pick the place on the map first", self.o["evNoPlaceToast"])
        sent = self.o["evMake"]["sent"]
        self.assertEqual(len(sent), 1)
        p = sent[0]["params"]
        self.assertEqual({k: p[k] for k in ("fmt", "scope", "mins", "x", "z", "title")},
                         {"fmt": "meet", "scope": "open", "mins": 60, "x": 410, "z": 2210, "title": "Ring meet"})
        self.assertIsInstance(p["start"], int)
        self.assertIn('href="/evo/map#pick=meet"', self.o["fdActs"])

    # -- police2 -----------------------------------------------------------------------------------------------------
    def test_fake_plate_texts_as_written(self):
        btn = {c: (on, t, dis) for c, on, t, dis in self.o["plateBtns"]}
        self.assertEqual(btn["ks_toyota_supra_mkiv"][:2], ("0", "Remove fake plate"))
        self.assertEqual(btn["ks_bmw_m4_gt3"][1], "Fit fake plate · €2,500")
        self.assertTrue(btn["ks_bmw_m4_gt3"][2])                           # one fake plate at a time
        self.assertEqual(self.o["removeAsk"], ["Remove the fake plate? It is destroyed. No refund."])
        a = self.o["fit"]["asked"][0]
        self.assertTrue(a.startswith("Fit a fake plate to the BMW M4 GT3 Evo?"))
        for row in ("Price €2,500", "Wallet now €64,000", "Wallet after €61,500"):
            self.assertIn(row, a)
        self.assertIn("In this car, speed cameras cannot read your plate while the app shares your drive: no camera fines. "
                      "No realism bonus while it is fitted. Police can check your plate when they stop you. If the plate is "
                      "fake, the car goes to the impound until you pay the release fee (€12,000), and the plate is gone. "
                      "An impounded car does not count for sponsor deals.", a)
        self.assertEqual(self.o["fit"]["sent"], [{"action": "fake_plate", "params": {"car": "ks_bmw_m4_gt3", "on": True}}])

    def test_impound_release(self):
        t = text(self.o["imp"])
        self.assertIn("Release · €3,000", t)
        self.assertIn("In the impound", t)
        self.assertIn("An impounded car does not count for sponsor deals.", t)
        h = self.o["imp"]
        self.assertIn('<div class="card imp62">', h)                         # the release button sits right of the car
        self.assertRegex(h, r'(?s)<div class="item"><b>Toyota Supra MKIV</b>(?:(?!<div class="item">).)*?<span class="tag">In the impound</span>')
        # a day pass for the impounded model (renting it is allowed) gives no credit there: it cannot be bought now
        self.assertRegex(h, r'(?s)<div class="item"><b>Toyota Supra MKIV</b>(?:(?!<div class="item">).)*?'
                            r'<span class="price">€15,000</span><span class="tag">In the impound</span>')
        self.assertNotIn('data-act="buy_car" data-car="ks_toyota_supra_mkiv"', h)   # the dealer offers no second Supra
        self.assertNotIn('data-act="fake_plate" data-car="ks_toyota_supra_mkiv"', h)
        self.assertIn("Pay the impound fee and get the Toyota Supra MKIV back in your garage.", self.o["release"]["asked"][0])
        self.assertEqual(self.o["release"]["sent"], [{"action": "impound_release", "params": {"car": "ks_toyota_supra_mkiv"}}])

    def test_warnings_and_plate_log_in_the_roleplay_box(self):
        self.assertIn("2 camera warnings (no fine)", text(self.o["warn"]))
        self.assertNotIn("fake_plate", self.o["warn"])                     # warnings only (lane 1): no plate buttons
        t = text(self.o["pol"])
        self.assertIn("1 camera flash your fake plate hid", t)
        self.assertIn("Plate check: Driver B’s plate was fake. Car impounded.", t)
        self.assertNotIn("Driver B’s plate was fake. Car impounded. Your share", t)   # the row has no share: the pay row has it
        self.assertIn("Plate check: Driver D’s plate was fake. Car impounded. Your share: €600.", text(self.o["imp"]))
        self.assertIn("The police checked your plate: all fine.", t)
        self.assertIn("fake plate removed: Audi RS 3 Sportback", t)
        # the target's catch (4.6), with the fee stored with the impounded car
        self.assertIn("Plate check: fake plate on the Toyota Supra MKIV. Car impounded, fine €1,200, 2 licence points. "
                      "Get it back in F7 > Garage for €3,000. An impounded car does not count for sponsor deals.", text(self.o["imp"]))

    # -- the page as a whole -----------------------------------------------------------------------------------------
    def test_csp_clean_and_markers(self):
        self.assertNotRegex(self.page, r"<[a-z][^>]*\son[a-z]+\s*=")
        self.assertNotRegex(self.page, r"""[\s"'`]on[a-z]+\s*=\s*\\?["'`]""")
        self.assertNotIn("javascript:", self.page)
        self.assertIsNone(SID.search(self.page))
        js = ["// -- 6.2 shared --", "// -- cars --", "// -- progression 2.0 --", "// -- crews 2.0 --",
              "// -- challenges 2.0 --", "// -- police2 --"]
        for mk in js + ["<!-- cars -->", "<!-- progression 2.0 -->", "<!-- crews 2.0 -->", "<!-- challenges 2.0 -->", "<!-- police2 -->"]:
            n = self.page.count(mk)
            self.assertTrue(n and n % 2 == 0, (mk, n))
        firsts = [self.page.index(mk) for mk in js]                        # K38: shared, cars, P2, crews2, C2, (P2 B), police2
        self.assertEqual(firsts, sorted(firsts))
        script = self.page[self.page.index("<script>"):]
        b = [m.start() for m in re.finditer(r"// -- progression 2\.0 --", script)]
        self.assertGreater(b[2], script.index("// -- challenges 2.0 --"))   # step B after C2

    def test_no_steam_id_or_live_names_in_output(self):
        for k, v in self.o.items():
            self.assertIsNone(SID.search(json.dumps(v)), k)

    def test_emblem_script_and_text_safety(self):
        self.assertIn('<script src="/evo-crew-emblem-v1.js" defer></script>', self.page)
        self.assertIn("unicode-bidi:isolate", self.page)


class EvoMe62LintTest(unittest.TestCase):
    """The packs honesty lint (release62/packs/make_packs62.py, packs test 3, non-strict) over every player text in the
    page's 6.2 blocks (INTEGRATION_62 4.6: it runs over every new page text)."""

    def test_new_texts_pass_the_honesty_lint(self):
        packs = os.path.join(HERE, os.pardir, "release62", "packs")
        if not os.path.exists(os.path.join(packs, "make_packs62.py")):
            self.skipTest("release62/packs/make_packs62.py is not next to the stage folder")
        import sys
        sys.path.insert(0, packs)
        try:
            import make_packs62 as mp
        finally:
            sys.path.remove(packs)
        with open(PAGE, encoding="utf-8") as f:
            page = f.read()
        blocks = []
        for mk in ("// -- 6.2 shared --", "// -- cars --", "// -- progression 2.0 --", "// -- crews 2.0 --",
                   "// -- challenges 2.0 --", "// -- police2 --"):
            parts = page.split(mk)
            self.assertGreaterEqual(len(parts), 3, mk)
            blocks += parts[1::2]
        lits = []
        for b in blocks:
            lits += re.findall(r"'((?:[^'\\\n]|\\.)*)'", b)
        self.assertGreater(len(lits), 500)
        import html as h
        words = " ".join(h.unescape(re.sub(r"<[^>]+>", " ", x)).replace("\\u2019", "'") for x in lits)
        self.assertEqual(mp.lint(words, strict=False), [])
        self.assertNotRegex(words, r"(?i)upgrad|penalt|you lose your")


@unittest.skipUnless(NODE, "node is not installed")
class EvoPhoneZeroPointsTest(unittest.TestCase):
    """P2 test 45: while the licence locks are off a 0-point driver shows points, not "suspended". evo-phone.html takes
    "suspended" from the export's flag, which the engine keeps False while the locks are off, so the 6.1 page passes
    unchanged (B9: no change to evo-phone.html)."""

    def test_zero_points_show_points(self):
        o = run_node(PHONE_HARNESS, PHONE, json.dumps({"licence": {"points": 0, "max": 12, "suspended": False, "zero": True, "locks": False}}))
        self.assertEqual(o["points"], "0/12")
        self.assertIn("0 of 12", o["lic"])
        self.assertNotIn("suspended", o["all"])
        self.assertEqual(o["note"], "")

    def test_suspended_flag_still_shows(self):                             # once the locks are on, the flag decides
        o = run_node(PHONE_HARNESS, PHONE, json.dumps({"licence": {"points": 0, "max": 12, "suspended": True}}))
        self.assertIn("suspended", o["lic"])


if __name__ == "__main__":
    unittest.main()
