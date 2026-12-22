"""6.3 (21/12/2026): Spanish. The lookup (exact, ALL CAPS, templates with translated parts, dates, list items),
English untouched, and every F7 page drawn in Spanish at 1280x720 and 1920x1080 inside its box (no text spills)."""
import re
import time
import unittest

import evo_i18n as I
import evo_i18n_es as ES
import test_menu2 as TM

PAGES = [("home", None, None), ("contracts", "contracts", "now"), ("contracts", "contracts", "open"),
         ("contracts", "contracts", "crew"), ("contracts", "contracts", "make"), ("contracts", "contracts", "mine"),
         ("contracts", "contracts", "history"), ("medals", None, None), ("club", None, None),
         ("garage:cars", None, None), ("garage:dealer", None, None), ("garage:titles", None, None),
         ("chapters", None, None), ("badges", None, None), ("history", None, None), ("settings", None, None),
         ("manual", None, None), ("sec-drive", None, None), ("sec-vehicles", None, None), ("sec-story", None, None),
         ("sec-plus", None, None)] + [("crew", "crew", t) for t in ("hub", "members", "acts", "rep", "find", "tools",
                                                                    "settings")] + \
        [("you:realism", None, None), ("you:scenes", None, None), ("you:profile", None, None)]


def setUpModule():
    TM.setUpModule()


def tearDownModule():
    TM.tearDownModule()


class LookupTest(unittest.TestCase):
    def setUp(self):
        I.load(ES.TABLE)
        I.LANG = "es"
        self.addCleanup(setattr, I, "LANG", "en")

    def test_english_is_untouched(self):
        I.LANG = "en"
        self.assertEqual(I.tr("Back"), "Back")
        self.assertIs(I.tr(None), None)

    def test_exact_caps_template_date_and_list_item(self):
        self.assertEqual(I.tr("Back"), "Atr\u00e1s")
        self.assertEqual(I.tr("SETTINGS"), "AJUSTES")
        self.assertEqual(I.tr("Turn left onto Bachweg"), "Gira a la izquierda hacia Bachweg")
        self.assertEqual(I.tr("At the roundabout, take the second exit onto B 257"),
                         "En la rotonda, toma la segunda salida hacia B 257")
        self.assertEqual(I.tr("Mon 4 Jan"), "lun 4 ene")
        self.assertTrue(I.tr("you joined 2 crews in the last 30 days: you can join again on Mon 4 Jan").endswith("lun 4 ene"))
        self.assertEqual(I.tr("\u00b7 no race DNF"), "\u00b7 ning\u00fan abandono en carrera")

    def test_names_and_unknown_text_stay(self):
        for s in ("Adenau Bergab 4:18.4", "Porsche 911 GT3 RS (992)", "ChilledDVS", "xyzzy plugh"):
            self.assertEqual(I.tr(s), s)

    def test_every_template_keeps_its_placeholders(self):
        ph = re.compile(r"\{(\d+)\}")
        for en, es in ES.TABLE["templates"].items():
            self.assertLessEqual(set(ph.findall(es)), set(ph.findall(en)), en)

    def test_a_plural_never_eats_half_a_word(self):
        # "{0} car{1}" is for "cars", not for the Spanish "carrera" that goes through tr() a second time
        self.assertEqual(I.tr("Acaba una carrera"), "Acaba una carrera")
        self.assertEqual((I.tr("1 car"), I.tr("4 cars")), ("1 coche", "4 coches"))
        self.assertEqual(I.tr("foo of bar"), "foo of bar")                  # no "foo de bar"

    def test_spanish_goes_through_twice_unchanged(self):
        for kind in ("exact", "templates"):
            for en, es in ES.TABLE[kind].items():
                s = re.sub(r"\{(\d+)\}", lambda m: str(int(m.group(1)) + 3), es)
                self.assertEqual(I.tr(s), s, en)

    def test_numbers_money_and_dates(self):
        for en, es in (("\u20ac1,250", "1.250 \u20ac"), ("+\u20ac60", "+60 \u20ac"), ("1,500 XP", "1.500 XP"), ("2.5 km", "2,5 km"),
                       ("21 Dec 20:30", "21 dic 20:30"), ("21 December", "21 de diciembre"), ("4:18.4", "4:18.4"),
                       ("app 6.2.1", "app 6.2.1"), ("Jan", "Jan"), ("chilleddvs.com", "chilleddvs.com")):
            self.assertEqual(I.tr(en), es)
            self.assertEqual(I.tr(es), es)

    def test_glued_texts_come_out_whole(self):
        """A text of several pieces: each piece in Spanish, and never half of one."""
        for en, es in {
            "Try: 10 % of the map \u2192 Wanderer": "Prueba: 10 % del mapa \u2192 Trotamundos",
            "\u20ac9,621 in the wallet \u00b7 1 car": "9.621 \u20ac en la cartera \u00b7 1 coche",
            "Today 1 of 6 entries used \u00b7 street class": "Hoy 1 de 6 inscripciones usadas \u00b7 clase calle",
            "Beat 4:07.0": "Baja de 4:07.0", "Beat driver_a": "Bate a driver_a",
            "Chapter 3 of 5": "Cap\u00edtulo 3 de 5", "CHAPTER 3 OF 5": "CAP\u00cdTULO 3 DE 5",
            "meet \u00b7 2027-02-14 20:00": "quedada \u00b7 14/02/2027 20:00",
            "\u20ac250\u2013500": "250\u2013500 \u20ac",
            "evo-2026-12-20.log": "evo-2026-12-20.log",                          # a file name, not a date
        }.items():
            self.assertEqual(I.tr(en), es)
            self.assertEqual(I.tr(es), es)

    def test_names_with_a_dot_and_plain_labels(self):
        for en, es in {"Remove Dr. No from St. Vith Racers": "Echar a Dr. No de St. Vith Racers",
                       "Race at Adenau": "Carreras: Adenau", "\u20ac500 to \u20ac10,000": "500 \u20ac hasta 10.000 \u20ac",
                       "250 to Respected": "faltan 250 para Respetada",
                       "Signed in. Low fuel.": "Sesi\u00f3n iniciada. Poca gasolina."}.items():
            self.assertEqual(I.tr(en), es)
            self.assertEqual(I.tr(es), es)

    def test_a_long_text_of_a_player_never_stops_the_hud(self):
        """A notice full of "in the of to at for" took seconds; the lookup is per frame on the drawing thread."""
        for s in ("in the of to at for " * 100, "1 of 2 in 3 at 4 for 5 to 6 by 7, " * 58, "a, b of c. D in e: f at g " * 76):
            I._CACHE.clear()
            t = time.perf_counter()
            I.tr(s[:1000])
            self.assertLess(time.perf_counter() - t, 1.0, s[:20])

    def test_the_words_we_agreed_on(self):
        """i18n/GUIDE.md: one word for one thing, and "carrera" is a race, never the EVO Career."""
        for kind in ("exact", "templates"):
            for en, es in ES.TABLE[kind].items():
                self.assertNotRegex(es, r"(?i)\bcarnet\b|\bautoescuela|\bpaga est\u00e1ndar|\bcartera de carrera|\bcarrera wallet"
                                        r"|\b(usted|ustedes|haga|pulse|elija|vosotras)\b|\(e?s\)", en)
                self.assertNotRegex(es, r"\u20ac[\d{]", en)


class AddTest(unittest.TestCase):
    """evo_i18n.add(): a module brings its own Spanish."""

    def setUp(self):
        self.addCleanup(setattr, I, "LANG", "en")
        self.addCleanup(I.load, ES.TABLE)
        self.addCleanup(I._ADDED.__setitem__, slice(None), list(I._ADDED))
        del I._ADDED[:]
        I.load(ES.TABLE)
        I.LANG = "es"

    def test_exact_and_templates(self):
        self.assertEqual(I.add({"Zorb ready": "Zorb listo", "{0} zorb left near {1}": "Quedan {0} zorb cerca de {1}"}), 2)
        self.assertEqual(I.tr("Zorb ready"), "Zorb listo")
        self.assertEqual(I.tr("ZORB READY"), "ZORB LISTO")
        self.assertEqual(I.tr("3 zorb left near Adenau"), "Quedan 3 zorb cerca de Adenau")
        I.LANG = "en"
        self.assertEqual(I.tr("Zorb ready"), "Zorb ready")

    def test_the_two_part_form(self):
        I.add({"exact": {"Zorb": "Zorba"}, "templates": {"Zorb {0}": "Zorba {0}"}})
        self.assertEqual((I.tr("Zorb"), I.tr("Zorb 7")), ("Zorba", "Zorba 7"))

    def test_nobody_changes_the_words_of_another(self):
        self.assertEqual(I.add({"Back": "Espalda"}), 0)
        self.assertEqual(I.tr("Back"), "Atr\u00e1s")
        I.add({"Zorb": "uno"}); I.add({"Zorb": "dos"})
        self.assertEqual(I.tr("Zorb"), "uno")

    def test_before_the_language_is_set_and_across_a_reload(self):
        I._EXACT.clear()
        I.LANG = "en"
        I.add({"Zorb": "Zorba", "Back": "Espalda"})
        self.assertEqual(I.set_lang("es"), "es")
        self.assertEqual((I.tr("Zorb"), I.tr("Back")), ("Zorba", "Atr\u00e1s"))
        I.load(ES.TABLE)
        self.assertEqual(I.tr("Zorb"), "Zorba")

    def test_bad_input_never_raises(self):
        for bad in (None, 7, [], {"a": None, 3: "x", "": "y"}, {"Zorb {0}": "Zorba {1}"}, {"{0}": "{0}"}):
            I.add(bad)
        self.assertEqual(I.tr("Zorb 7"), "Zorb 7")
        self.assertEqual(I.add({"Zorb": "Zorba"}), 1)
        self.assertEqual(I.add({"Zorb": "Zorba"}), 0)        # imported twice

    def test_problems_names_what_would_be_left_out(self):
        self.assertEqual(I.problems({"Zorb": "Zorba", "Zorb {0}": "Zorba {0}"}), [])
        self.assertTrue(I.problems({"Zorb {0}": "Zorba {1}"}))
        self.assertEqual(I.problems(ES.TABLE), [])


class SpanishPagesTest(TM.PagesTest):
    """Every page in Spanish: drawn (never "could not be drawn") and inside the content box."""

    def setUp(self):
        super().setUp()
        I.load(ES.TABLE)
        I.LANG = "es"
        self.addCleanup(setattr, I, "LANG", "en")

    def test_every_page_in_spanish(self):
        mode = self.mode(self.answer())
        seen = []
        for target, key, tab in PAGES:
            seen += self.page(mode, target, key, tab)
        words = " ".join(seen)
        for es in ("AJUSTES", "Idioma", "Garaje", "Banda"):
            self.assertIn(es.upper(), words.upper(), es)

    def test_language_switch_saves_and_redraws(self):
        mode = self.mode(self.answer())
        I.LANG = "en"
        mode.set_setting("lang", "es")
        self.assertEqual((mode.c["lang"], I.LANG), ("es", "es"))
        mode.set_setting("lang", "en")
        self.assertEqual(I.LANG, "en")

    # the English page tests of PagesTest are not run again here
    test_challenges_tabs = test_crew_v2_tabs = None


for _n in [n for n in dir(TM.PagesTest) if n.startswith("test_") and n not in vars(SpanishPagesTest)]:
    setattr(SpanishPagesTest, _n, None)


class SpanishPagesTest1080(SpanishPagesTest):
    SCREEN = TM.PagesTest1080.SCREEN


if __name__ == "__main__":
    unittest.main()
