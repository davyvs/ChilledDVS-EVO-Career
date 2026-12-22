"""The Spanish block of evo-me.html, evo-map.html and evo-guide.html (i18n/web/inject.py). The block runs in Node with a small
fake page; without Node only the static checks run. No browser, no network."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "i18n", "web"))
import inject  # noqa: E402

NODE = shutil.which("node")
PAGES = {"evo-me.html": (("out_me.json", "out_me_story.json", "out_showcase_me.json", "out_missions.json", "out_routes.json"), True),
         "evo-map.html": (("out_map.json",), False),
         "evo-guide.html": (("out_guide.json", "out_guide_start.json", "out_missions.json", "out_routes.json"), False)}

# argv: page, cases {texts, asks}. A fake body with one text node, one title= and the document title; the ES/EN button is clicked
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const code = /<!-- i18n-es:start -->\s*<script>([\s\S]*?)<\/script>/.exec(fs.readFileSync(process.argv[2], 'utf8'))[1];
const cases = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
class El { constructor(n){ this.nodeName = n; this.nodeType = 1; this.style = {}; this.kids = []; this.at = {}; this.parentNode = null; }
  appendChild(k){ this.kids.push(k); k.parentNode = this; return k; }
  setAttribute(k, v){ this.at[k] = v; } getAttribute(k){ return k in this.at ? this.at[k] : null; }
  closest(){ let e = this; while (e) { if ('data-no-es' in e.at) return e; e = e.parentNode; } return null; } }
const text = v => ({nodeType: 3, nodeName: '#text', nodeValue: v, parentNode: null});
function flat(r, out){ for (const k of r.kids || []) { out.push(k); flat(k, out); } return out; }
const asked = [], body = new El('BODY'), seen = new El('P'), name = new El('P'), store = {};
let made = null, observe = null;
name.setAttribute('data-no-es', ''); name.appendChild(text('Gold'));
const nodes = cases.texts.map(t => seen.appendChild(text('\n ' + t + ' ')));
seen.setAttribute('title', cases.texts[0]); body.appendChild(seen); body.appendChild(name);
const document = {readyState: 'complete', title: cases.title || '', body, documentElement: {}, addEventListener(){},
  createElement(n){ return made = new El(n.toUpperCase()); },
  createTreeWalker(r){ const all = flat(r, []); let i = 0; return {nextNode: () => all[i++] || null}; }};
const window = {confirm(t){ asked.push(t); return true; }, MutationObserver: true};
const ctx = vm.createContext({window, document, navigator: {language: 'es-ES'}, location: {search: ''}, URLSearchParams, console,
  NodeFilter: {SHOW_ELEMENT: 1, SHOW_TEXT: 4}, localStorage: {getItem: k => k in store ? store[k] : null, setItem(k, v){ store[k] = v; }},
  MutationObserver: class { constructor(f){ observe = f; } observe(){} disconnect(){ observe = null; } }});
vm.runInContext(code, ctx);
const r = {es: nodes.map(n => n.nodeValue), attr: seen.at.title, title: document.title, name: name.kids[0].nodeValue, lang: document.documentElement.lang};
for (const a of cases.asks) window.confirm(a);
r.asks = asked.splice(0);
const late = seen.appendChild(text(cases.texts[0]));                       // the page draws something new
observe([{type: 'childList', addedNodes: [late], target: seen}]); r.late = late.nodeValue;
nodes[0].nodeValue = cases.texts[1]; observe([{type: 'characterData', target: nodes[0]}]); r.changed = nodes[0].nodeValue;
nodes[0].nodeValue = cases.texts[0]; observe([{type: 'characterData', target: nodes[0]}]);
made.onclick();
r.en = nodes.map(n => n.nodeValue.trim()); r.attrEn = seen.at.title; r.titleEn = document.title; r.saved = store.dvs_lang;
for (const a of cases.asks) window.confirm(a);
r.asksEn = asked;
process.stdout.write(JSON.stringify(r));
"""


def run(page, texts, asks=(), title=""):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        js, cs = os.path.join(d, "h.js"), os.path.join(d, "c.json")
        with open(js, "w", encoding="utf-8") as f:
            f.write(HARNESS)
        with open(cs, "w", encoding="utf-8") as f:
            json.dump({"texts": texts, "asks": list(asks), "title": title}, f)
        r = subprocess.run([NODE, js, os.path.join(HERE, page), cs], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout)


class StaticTest(unittest.TestCase):
    def test_the_pages_hold_the_words_of_the_sources(self):
        """Edited i18n/web/out_*.json, extra.json or inject.py? Inject the page again."""
        for page, (src, app) in PAGES.items():
            with open(os.path.join(HERE, page), encoding="utf-8", newline="") as f:
                s = f.read()
            self.assertEqual((s.count(inject.START), s.count(inject.END)), (1, 1), page)
            block = s[s.index(inject.START):s.index(inject.END) + len(inject.END)]
            d = inject.words([os.path.join(HERE, "i18n", "web", x) for x in src], app)
            self.assertTrue(block == inject.block(d).strip(), page + ": inject it again (i18n/GUIDE.md)")

    def test_placeholders(self):
        for page, (src, app) in PAGES.items():
            for en, es in inject.words([os.path.join(HERE, "i18n", "web", x) for x in src], app).items():
                a, b = (set(re.findall(r"\{\d+\}", x)) for x in (en, es))
                self.assertLessEqual(b, a, (page, en, es))


@unittest.skipUnless(NODE, "needs Node")
class PageTest(unittest.TestCase):
    def check(self, page, want, **kw):
        got = run(page, list(want), **kw)
        self.assertEqual([x.strip() for x in got["es"]], list(want.values()))
        self.assertTrue(all(x.startswith("\n ") for x in got["es"]))        # the spaces around a text stay
        self.assertEqual(got["en"], list(want))                              # the button gives the English back
        return got

    def test_map_texts_made_of_pieces(self):
        self.check("evo-map.html", {
            "drivers on the map \u00b7 every 3 s": "pilotos en el mapa \u00b7 cada 3 s",
            "driver on the map \u00b7 every 3 s": "piloto en el mapa \u00b7 cada 3 s",
        })

    def test_guide_numbers_and_pieces(self):
        self.check("evo-guide.html", {"\u20ac0\u201325,000": "0\u201325.000 \u20ac", ", a": ", un", "\u20ac1,500": "1.500 \u20ac"})

    def test_me_texts_switch_and_redraw(self):
        got = self.check("evo-me.html", {
            "Beat 4:07.5 on Adenau Bergab": "Baja de 4:07.5 en Adenau Bergab",
            "3 text changes left today.": "Hoy puedes cambiar textos 3 veces m\u00e1s.",
            "until midnight (\u20ac1,150)": "hasta medianoche (1.150 \u20ac)",
            "trial until 02-17 21:30": "prueba hasta 17/02 21:30",
            "Sun 21 Dec, 20:00": "dom 21 dic, 20:00",
            "2026-12-20 21:00": "20/12/2026 21:00",
            "Night Shift \u00b7 Boss": "Night Shift \u00b7 Boss",
        })
        self.assertEqual((got["lang"], got["saved"], got["name"]), ("es", "en", "Gold"))        # data-no-es stays
        self.assertEqual((got["attr"], got["attrEn"]), ("Baja de 4:07.5 en Adenau Bergab", "Beat 4:07.5 on Adenau Bergab"))
        self.assertEqual((got["late"], got["changed"]), ("Baja de 4:07.5 en Adenau Bergab", "Hoy puedes cambiar textos 3 veces m\u00e1s."))

    def test_the_questions_of_the_page(self):
        """The questions evo-me.html asks with window.confirm(), with a made-up car in them; in English as written."""
        asks = ["Make a new drag token? Your old one stops working at once, in every app that has it: drag duels and the in-game "
                "menu work again after you sign in again in your app (F7 > Settings > Sign in with Steam; older apps: the new "
                "token in config.json and a restart).",
                "Take the Testcar GT as your free starter car? It is yours for good, earns the realism bonus whenever you drive it, "
                "and cannot be sold. You can only pick one.",
                "Rent the Testcar GT until midnight for \u20ac1,250?\n\nEarns the realism bonus (+5 %) on driving pay in the "
                "Testcar GT until midnight. Not refunded. The app (roleplay on) has to see your car."]
        got = run("evo-me.html", ["Gold", "Silver"], asks)
        self.assertEqual(got["asksEn"], asks)
        for en, es in zip(asks, got["asks"]):
            self.assertEqual("Testcar GT" in en, "Testcar GT" in es)
            for a, b in zip(en.split("\n"), es.split("\n")):
                if re.search("[a-z]{3}", a):
                    self.assertNotEqual(a, b)
            self.assertNotRegex(es, r"\b(the|you|your|and|will)\b")
        self.assertIn("1.250 \u20ac", got["asks"][2])

    def test_questions_with_awkward_names_and_rules(self):
        want = {
            "Apply to St. Vith? The application waits up to 7 days.": "\u00bfSolicitar entrar en St. Vith? La solicitud espera hasta 7 d\u00edas.",
            "Remove Dr. No from Night Shift? They can only come back with an invite.":
                "\u00bfEchar a Dr. No de Night Shift? Solo puede volver con una invitaci\u00f3n.",
            "Make Driver Two Officer?": "\u00bfHacer Oficial a Driver Two?",
            "Save the rules: open: anyone joins at once?": "\u00bfGuardar las normas (abierta: entra cualquiera)?",
            "Who can enter: driver_2 only": "Qui\u00e9n puede participar: solo driver_2",
        }
        self.assertEqual(run("evo-me.html", ["Gold", "Silver"], list(want))["asks"], list(want.values()))

    def test_a_failed_action_and_the_pay_heading(self):
        self.check("evo-me.html", {"Not done: not enough money for the stake": "No hecho: no te llega el dinero para la apuesta",
                                   "last 20": "\u00faltimos 20", "any": "cualquiera"})


if __name__ == "__main__":
    unittest.main()
