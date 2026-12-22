"""R51 (2026-12-17): /evo/guide content checks. The new "On the server" part (every car allowed, the server's 110-car list,
traffic Low with traffic collisions off, how to find a numbered route), the bet lobby catch, the honest drag token text,
the two new questions, and that the page still parses (every section / list / details closed). When the Nords server's
cars.json is on this PC the car list must match it name for name. Run: python test_evo_guide_r51.py [-v]"""
import html.parser
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = next((x for x in (os.path.join(HERE, "evo-guide.html"), os.path.join(HERE, os.pardir, "evo-guide.html")) if os.path.exists(x)),
            os.path.join(HERE, "evo-guide.html"))        # next to the page, or in the site's tests\ folder
CARS = r"C:\Users\Davyv\Desktop\ACESERVERS\ChilledDvs - Nords\Assetto Corsa EVO Dedicated Server\cars.json"


class Tags(html.parser.HTMLParser):
    VOID = {"meta", "link", "br", "img", "input", "hr", "source", "wbr"}
    CHECK = {"section", "ul", "ol", "li", "details", "summary", "div", "p", "table", "nav", "main"}

    def __init__(self):
        super().__init__()
        self.stack, self.bad = [], []

    def handle_starttag(self, tag, attrs):
        if tag in self.CHECK:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.CHECK:
            if not self.stack or self.stack[-1] != tag:
                self.bad.append((tag, self.getpos(), list(self.stack[-3:])))
            else:
                self.stack.pop()


class GuideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(PAGE, encoding="utf-8") as f:
            cls.page = f.read()
        cls.server = re.search(r'<section id="server">(.*?)</section>', cls.page, re.S).group(1)

    def test_page_still_parses(self):
        t = Tags()
        t.feed(self.page)
        self.assertEqual(t.bad, [])
        self.assertEqual(t.stack, [])

    def test_server_part_in_the_contents(self):
        self.assertIn('<li><a href="#server">On the server: cars, traffic, route names</a></li>', self.page)
        self.assertLess(self.page.index('<section id="start">'), self.page.index('<section id="server">'))
        self.assertLess(self.page.index('<section id="server">'), self.page.index('<section id="earn">'))

    def test_cars_traffic_and_slots(self):
        s = self.server
        self.assertIn("<b>Every car is allowed.</b>", s)
        self.assertIn("all <b>110</b> cars", s)
        self.assertIn("<b>Traffic is set to Low</b> (realistic traffic mode) and <b>collisions with traffic are off</b>", s)
        self.assertIn("Up to <b>500 drivers</b>", s)
        cars = re.findall(r"<li>([^<]+)</li>", re.search(r'<ul class="cars">(.*?)</ul>', s, re.S).group(1))
        self.assertEqual(len(cars), 110)
        self.assertEqual(len(set(cars)), 110)
        self.assertEqual(cars, sorted(cars, key=str.lower))

    @unittest.skipUnless(os.path.exists(CARS), "the Nords server's cars.json is not on this PC")
    def test_car_list_is_the_servers(self):
        import html as h
        with open(CARS, encoding="utf-8-sig") as f:
            want = sorted({c["display_name"] for c in json.load(f)["cars"]}, key=str.lower)
        got = [h.unescape(x) for x in re.findall(r"<li>([^<]+)</li>", re.search(r'<ul class="cars">(.*?)</ul>', self.server, re.S).group(1))]
        self.assertEqual(got, want)

    def test_numbered_routes(self):
        s = self.server
        self.assertIn("Route names like &ldquo;Time Attack #2815&rdquo;", s)
        self.assertIn("<b>last 4 digits</b>", s)
        self.assertIn('href="/evo/me#pay"', s)
        self.assertIn("the game itself does not show that number", s)

    def test_bet_lobby_catch(self):
        bets = re.search(r'<section id="bets">(.*?)</section>', self.page, re.S).group(1)
        self.assertIn("whose lobby opens <b>after</b> the accept decides it", bets)
        self.assertIn("A race lobby that was already open when the bet was accepted does not count", bets)
        self.assertNotIn("that starts after the accept decides it", bets)
        self.assertIn("My bet race (or club race) did not count", self.page)

    def test_token_text_is_honest(self):
        drag = re.search(r'<section id="drag">(.*?)</section>', self.page, re.S).group(1)
        self.assertNotIn("cannot be changed per driver yet", drag)
        self.assertIn("spend your career money", drag)
        self.assertIn("<b>Make a new token</b>", drag)
        # 6.1 (2026-12-20): the button works on the site now (POST /api/evo-token/reset, 3 a day): no "not yet" text
        self.assertNotIn("no such button yet", drag)
        self.assertIn("(up to 3 a day). The old one stops working at once", drag)
        self.assertIn("<b>type the check code the app shows</b>", drag)


    def test_stage3_site_checks_still_hold(self):
        """As test_evo_part4_site.py checks the real page: no inline handlers, no javascript: links, no Steam ID."""
        self.assertEqual(re.findall(r"<[a-z][^>]*\son[a-z]+\s*=", self.page, re.I), [])
        self.assertEqual(re.findall(r"""[\s"'`]on[a-z]+\s*=\s*\\?["'`]""", self.page), [])
        self.assertNotRegex(self.page, r"(?i)javascript:")
        self.assertNotRegex(self.page, r"7656119\d{10}")

if __name__ == "__main__":
    unittest.main()
