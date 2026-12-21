"""6.3 (21/12/2026): Spanish. The lookup (exact, ALL CAPS, templates with translated parts, dates, list items),
English untouched, and every F7 page drawn in Spanish at 1280x720 and 1920x1080 inside its box (no text spills)."""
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
        import re
        ph = re.compile(r"\{(\d+)\}")
        for en, es in ES.TABLE["templates"].items():
            self.assertLessEqual(set(ph.findall(es)), set(ph.findall(en)), en)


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
