"""B9 (2026-12-20, 6.2): /evo/guide (evo-guide.html), the 6.2 chapters of INTEGRATION_62 4.5.

What it checks:
  * the chapters #new62, #cars, #packs, #progress, #challenges, #police and their table-of-contents links, in place;
  * the spec texts as written (CARS 4.6, packs 1.1 / 5.13, P2 12.2, C2 10.11, crews2 E9 + the dormancy line, the
    police2 texts of INTEGRATION_62 4.6, the 10 lines of "6.2 in players' words"), each visible only once its part is
    open, and the 6.1 line it replaces visible until then;
  * dark by default: with no 6.2 key on the public career board the page reads like the 6.1 guide, apart from the two
    changes that are true from the deploy (the dealer's 77 models, the car variants chapter);
  * the page script: which lines it shows for which public career answer (node, a small fake DOM, no network);
  * the packs honesty lint (release62/packs/make_packs62.py) over every new text; the page still parses; no inline
    handlers, no javascript:, no Steam ID; the F12 markers come in pairs.

Run: python -m unittest test_guide62_page -q   (EVO_GUIDE62_PAGE=<path> checks another copy, e.g. the 6.1 guide,
which fails: it has none of this)."""
import html
import html.parser
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.environ.get("EVO_GUIDE62_PAGE") or os.path.join(HERE, "evo-guide.html")
PAGE61 = os.path.join(HERE, os.pardir, "stage", "evo-guide.html")
PACKS = os.path.join(HERE, os.pardir, "release62", "packs")
FIX = os.path.join(HERE, "fixtures62")
NODE = shutil.which("node")
STEAM = re.compile(r"7656119\d{10}")

FLAGS = ("e", "c2", "c2gen", "c2com", "c2player", "c2events", "crews", "crewroles", "crewact", "crewrep", "scenes",
         "police", "policew", "plates", "stars")
ALL = {k: True for k in FLAGS}
# -- missions --
MS_FLAGS = ("msrep", "msdaily", "msclean", "msflash")
FLAGS += MS_FLAGS
# -- missions --
E = {"e": True, "c2": True}
MARKERS = ("<!-- cars -->", "<!-- progression 2.0 -->", "<!-- crews 2.0 -->", "<!-- challenges 2.0 -->", "<!-- police2 -->",
           "<!-- packs (D6) -->")
VOID = {"meta", "link", "br", "img", "input", "hr", "source", "wbr", "area", "base", "col", "embed", "param", "track"}

# INTEGRATION_62 section 0, "6.2 in players' words" (the plan's straight quotes; the page uses typographic ones)
WORDS = [
    'The server now sees which car you drive: cars you own (or your free starter) and cars you rent count as yours; any '
    'other car is "borrowed", always allowed, at standard pay.',
    "Day passes: rent any car until midnight for 1 % of its class price (street €50 to formula €1,000). Never charged "
    "automatically; buy the car the same day and the pass comes off the price.",
    "Realism bonus: drive realistically and your driving pay goes up, by as much as 15 %: +5 % when the car is yours "
    "(bought, your starter car, or rented for the day; a borrowed car gets normal pay), +5 % with a valid licence and "
    "+5 % once you have driven 20 km without a speed camera fine. It comes on top of what you earn "
    "(up to €1,000 and 30 XP a day). Never negative and never a lock: licence locks are gone, so jobs and police duty "
    "are open to everyone.",
    'Challenges 2.0: Route of the Day, personal picks, record bounties anyone can add to, "answer back" duels, Pioneer '
    "laurels and Together, a weekly goal the whole server drives for.",
    "Make your own challenge (a route, a time or a count; for friends, your crew or everyone) with prizes and stakes "
    "held safely until the result.",
    "Crews 2.0: emblems, ranks from Trial to Founder, a crew page, crew events on one calendar with check-in and €200 "
    "attendance pay, crew records and versus, crew Rep and Crew of the Month.",
    "Progression 2.0: scenes with levels and titles, a profile you choose to show, XP from every way you play, and "
    "Local Legends on every route.",
    "Police: the first speed-camera flash of each session is a warning (up to 3 a day). New, and your choice: a fake "
    "plate (€2,500) that cameras cannot read, but police can check it. Caught = fine, plate gone, car in the impound "
    "until you pay the release fee. No car is ever lost for good.",
    'In the app: a new F7 "You" section, a calmer HUD (at most 3 pills, one "Next" item, one toast queue); every new '
    "action also works on your own page on the website.",
    "Physics packs, honestly: EVO's official car variants are listed in the guide and owning or renting a model covers "
    "all its variants. Nothing you earned in 6.1 is taken away.",
]


def norm(s):
    s = html.unescape(s).replace("\u00a0", " ").replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2192", "->")
    s = re.sub(r"\s+", " ", s).strip()
    return re.sub(r"\s+([.,;:)])", r"\1", s)


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids = tag, dict(attrs), parent, []


class Tree(html.parser.HTMLParser):
    """The page as a tree (the page closes every element it opens; Tags-style check below)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", {}, None)
        self.cur, self.bad = self.root, []

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.cur.tag != tag:
            self.bad.append((tag, self.cur.tag, self.getpos()))
            n = self.cur
            while n is not None and n.tag != tag:
                n = n.parent
            if n is None:
                return
            self.cur = n
        self.cur = self.cur.parent

    def handle_data(self, data):
        self.cur.kids.append(data)


def parse(text):
    t = Tree()
    t.feed(text)
    t.close()
    return t


def hidden(n, flags):
    """The page script's rule: data-p62 shows with its flag, data-p62-pre hides with it; other elements keep the
    hidden attribute of the source."""
    if "data-p62" in n.attrs:
        return not flags.get(n.attrs["data-p62"])
    if "data-p62-pre" in n.attrs:
        return bool(flags.get(n.attrs["data-p62-pre"]))
    return "hidden" in n.attrs


def text_of(n, flags, skip=lambda n: False):
    out = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
            return
        if x.tag in ("script", "style") or hidden(x, flags) or skip(x):
            return
        if x.tag in ("p", "li", "tr", "h2", "h3", "summary", "td", "th", "div", "section", "br", "ol", "ul"):
            out.append(" ")
        for k in x.kids:
            walk(k)
        if x.tag in ("p", "li", "tr", "h2", "h3", "summary", "td", "th", "div", "section", "ol", "ul"):
            out.append(" ")

    walk(n)
    return norm("".join(out))


def find(n, pred):
    if isinstance(n, str):
        return []
    got = [n] if pred(n) else []
    for k in n.kids:
        got += find(k, pred)
    return got


def by_id(root, i):
    got = find(root, lambda n: n.attrs.get("id") == i)
    return got[0] if got else None


class GuidePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with io.open(PAGE, encoding="utf-8") as f:
            cls.page = f.read()
        cls.tree = parse(cls.page)
        cls.root = cls.tree.root

    def sec(self, i, flags):
        n = by_id(self.root, i)
        self.assertIsNotNone(n, "#" + i)
        return text_of(n, flags)

    def visible(self, flags):
        return text_of(self.root, flags)

    # ------------------------------------------------------------------ places and the table of contents
    def test_chapters_and_contents(self):
        p = self.page
        for i in ("new62", "cars", "packs", "progress", "challenges", "police", "crews"):
            self.assertIn('<section id="%s"' % i, p, i)
            self.assertRegex(p, r'<li[^>]*><a href="#%s">' % i, i)
        order = lambda a, b: self.assertLess(p.index('<section id="%s"' % a), p.index('<section id="%s"' % b), (a, b))
        order("new62", "new61")
        order("ranks", "progress")
        order("progress", "contracts")
        order("garage", "cars")
        order("cars", "packs")
        order("packs", "bets")
        order("weekly", "challenges")
        order("challenges", "sponsors")
        order("roleplay", "police")
        order("police", "fair")
        toc = text_of(find(self.root, lambda n: n.tag == "nav" and "toc" in n.attrs.get("class", ""))[0], ALL)
        for t in ("New in 6.2", "Scenes and the realism bonus", "Own, rent or borrow", "Car variants", "Challenges",
                  "Police: warnings, fake plates and the impound"):
            self.assertIn(t, toc)
        dark = text_of(find(self.root, lambda n: n.tag == "nav" and "toc" in n.attrs.get("class", ""))[0], {})
        for t in ("New in 6.2", "Own, rent or borrow", "realism", "Police: warnings"):
            self.assertNotIn(t, dark)
        self.assertIn("Car variants", dark)          # true from the deploy (D6: the honest statement)

    # ------------------------------------------------------------------ 6.2 in players' words
    def test_new62_is_the_ten_lines(self):
        t = self.sec("new62", ALL)
        for w in WORDS:
            self.assertIn(norm(w), t)
        self.assertEqual(self.sec("new62", {}), "")          # hidden until E (the section itself waits for "e")
        n = by_id(self.root, "new62")
        self.assertTrue(hidden(n, {}))
        e = self.sec("new62", E)
        for i in (0, 1, 2, 8, 9):
            self.assertIn(norm(WORDS[i]), e, i)
        for w in ("Route of the Day", "Make your own", "Crews 2.0", "Progression 2.0", "fake plate", "speed-camera"):
            self.assertNotIn(w, e)

    def test_new62_lines_follow_their_parts(self):
        gen = self.sec("new62", dict(E, c2gen=True))
        self.assertIn("Challenges 2.0: Route of the Day, personal picks.", gen)
        self.assertNotIn("bounties", gen)
        self.assertIn(norm(WORDS[3]), self.sec("new62", dict(E, c2gen=True, c2com=True)))
        crews = self.sec("new62", dict(E, crews=True))
        self.assertIn("Crews 2.0: emblems, a crew page.", crews)
        self.assertIn("Crews 2.0: emblems, ranks from Trial to Founder, a crew page.",
                      self.sec("new62", dict(E, crews=True, crewroles=True)))
        self.assertIn("Crews 2.0: emblems, ranks from Trial to Founder, a crew page, crew events on one calendar with "
                      "check-in and €200 attendance pay, crew records and versus.",
                      self.sec("new62", dict(E, crews=True, crewroles=True, crewact=True)))
        w = self.sec("new62", dict(E, police=True, policew=True))
        self.assertIn("Police: the first speed-camera flash of each session is a warning (up to 3 a day).", w)
        self.assertNotIn("fake plate", w)
        self.assertIn(norm(WORDS[7]), self.sec("new62", dict(E, police=True, policew=True, plates=True)))
        self.assertIn(norm(WORDS[4]), self.sec("new62", dict(E, c2player=True)))
        self.assertIn(norm(WORDS[6]), self.sec("new62", dict(E, scenes=True)))

    # ------------------------------------------------------------------ CARS 4.6
    CARS_TEXTS = [
        "Every car is free to drive. A car you own (or your free starter car) or rent for the day earns the realism bonus "
        "on your driving pay; any other car is borrowed and earns standard pay.",
        "Owned: bought at the dealer, or your free starter car. Yours for good; sells back for 60 % of what you paid.",
        "Rented: a day pass you buy yourself in F7 > Garage or on your page: 1 % of the car's price. It lasts until "
        "midnight, and a drive you start before midnight counts to its finish. Buy the car the same day and the pass is "
        "taken off the price.",
        "Borrowed: every other car. Allowed everywhere, never charged, standard pay.",
        "How the server knows your car: the drift & drag app (signed in, roleplay on) reads the car name from the game "
        "and sends it with your position. Without the app, or with roleplay off, every car counts as borrowed. The HUD "
        "shows YOUR CAR, RENTED, BORROWED or CAR NOT RECOGNISED.",
        "Nothing is ever taken for the car you drive. A day pass is only bought when you click Rent.",
        "Street €5,000 €50", "Sports €15,000 €150", "Super €40,000 €400", "Race €60,000 €600",
        "Formula and prototype €100,000 €1,000",
    ]

    def test_own_rent_or_borrow(self):
        t = self.sec("cars", E)
        self.assertTrue(t.startswith("Own, rent or borrow"))
        for want in self.CARS_TEXTS:
            self.assertIn(norm(want), t)
        self.assertEqual(self.sec("cars", {}), "")

    def test_cars_replacements(self):
        e, d = self.visible(E), self.visible({})
        new = [
            # a (merged with packs 5.13)
            "Every car is allowed. All 110 cars of the game can drive on the Nords (77 models, 27 of them in 2-4 "
            "variants: see car variants). Every car and every variant is free to drive; a car you own or rent for the "
            "day also earns the realism bonus: see own, rent or borrow.",
            # b
            "Selling a car gives back 60% of what you paid. The free starter car cannot be sold. Cars you own earn the "
            "realism bonus whenever the app sees you drive them; every other car stays free to drive as a borrowed car.",
            # c
            "The app is needed for roleplay and for the realism bonus: it tells the server which car you drive.",
            # d
            "Does it matter which car I drive? Every car is free to drive. With the drift & drag app running (roleplay "
            "on), the server links the car you drive: a car you own or rented today earns the realism bonus; any other "
            "car is borrowed and earns standard pay. Without the app every car counts as borrowed.",
            # e
            "Only by spending it (cars, day passes, titles, a plate, roleplay costs), by losing a race bet you agreed "
            "to, or by backing a driver who did not win. Nothing is ever taken for the car you drive: a day pass is "
            "only bought when you click Rent. Your XP never goes down.",
        ]
        old = [
            "Which one you drive does not change your career yet",
            "In the game every car stays free to drive, whatever is in your garage.",
            "Why does it not matter which car I drive?",
            "Only by spending it, by losing a race bet you agreed to, or by backing a driver who did not win. Nothing "
            "else in the career takes money from your wallet.",
        ]
        for want in new:
            self.assertIn(norm(want), e)
            self.assertNotIn(norm(want), d)
        for want in old:
            self.assertIn(norm(want), d)
            self.assertNotIn(norm(want), e)
        # the dealer: 77 models (22/24/10/18/3) from the deploy, the day pass column from E
        g = self.sec("garage", {})
        self.assertIn("There are 77 models in five classes:", g)
        self.assertIn("Class Price per car Models Street €5,000 22 Sports €15,000 24 Super €40,000 10 Race €60,000 18 "
                      "Formula and prototype €100,000 3", g)
        self.assertNotIn("Day pass", g)
        self.assertIn("Class Price per car Models Day pass Street €5,000 22 €50 Sports €15,000 24 €150 Super €40,000 "
                      "10 €400 Race €60,000 18 €600 Formula and prototype €100,000 3 €1,000", self.sec("garage", E))
        self.assertIn("Changing car is never charged.", e)             # CARS 3.8: unchanged, still true

    # ------------------------------------------------------------------ P2 12.2
    def test_realism_and_scenes(self):
        t = self.sec("progress", E)
        for want in (
            "Play however you want: every activity is open to everyone, in any car. Drive realistically and your "
            "driving pay grows, by up to 15 %:",
            "Your car (+5 %): a car you own, your free starter car, or one you rented for the day. The bonus starts "
            "here: in a borrowed car you get standard pay, with no realism bonus at all.",
            "Valid licence (+5 %): at least 1 licence point. At 0 points you can still do everything; the part comes "
            "back after 5 clean driving days, or at once with the driving course (€600, Adenau).",
            "No fines (+5 %): 20 km of driving since the count last restarted. A camera fine restarts it, and so do "
            "passing a camera far too fast without a fine report, the app going silent while you are online, and "
            "switching the realism rules off. Fines inside EVO events do not count.",
            "It is added to route finishes, races, club races, drag duels, jobs, convoys, police busts and crew event "
            "attendance: at most +20 % on one pay, €1,000 and 30 XP a day. It arrives as its own \"Realism bonus\" "
            "line a few minutes after the pay, once the app's data for that drive is in. It needs the drift & drag "
            "app with roleplay on (\"Realism rules\" on in app 6.2), so the server sees your drive. It is never "
            "negative and nothing is taken back. Only you see the line; your wallet and Career XP include it.",
        ):
            self.assertIn(norm(want), t)
        self.assertTrue(t.startswith("The realism bonus"))
        self.assertNotIn("Your profile and scenes", t)
        b = self.sec("progress", dict(E, scenes=True))
        self.assertTrue(b.startswith("Scenes and the realism bonus"))
        self.assertIn(norm(
            "There is no overall level. Your profile shows five sides of your career: who you are, what you own (only "
            "you see this), who you drive with, what you can do and what you leave behind. Every scene has three levels "
            "you keep for good: time attack, racing, drag, clean driving, jobs, police, exploring, cars and meets; drift "
            "follows. A level opens things in its own scene, such as a sponsor, and gives you a title. Nothing is locked "
            "behind another scene, your rank or your money. Scenes count with \"Share my drive\" on, even with the "
            "realism rules off. See F7 > You > Scenes or your page for what each level needs."), b)
        self.assertEqual(self.sec("progress", {}), "")
        for bad in ("penalt", "missed", "you lose", "lost"):
            self.assertNotIn(bad, t.lower())

    def test_p2_replacements(self):
        e, d, b = self.visible(E), self.visible({}), self.visible(dict(E, scenes=True))
        lic = ("At 0 points your licence is suspended: jobs and police duty stay open, but the licence part of the "
               "realism bonus is off until 5 clean driving days or the driving course (€600, Adenau).")
        pol = ("Anyone with a career can go on police duty, as long as you are not wanted yourself. Wanted stars fade "
               "after 10 minutes each.")
        xp = ("XP and your rank are a record of time and effort. They no longer open sponsors or police duty: scenes "
              "do. Jobs, busts, events, exploring and clean driving give XP too.")
        for want in (lic, pol):
            self.assertIn(norm(want), e)
            self.assertNotIn(norm(want), d)
        self.assertIn("At 0 your licence is suspended: no jobs and no police duty", d)
        self.assertNotIn("no jobs and no police duty", e)
        self.assertIn("With 300 XP, a valid licence and no wanted stars", d)
        self.assertNotIn("With 300 XP", e)
        self.assertIn("XP only goes up", e)                         # kept
        self.assertIn(norm(xp), b)
        self.assertNotIn(norm(xp), e)
        self.assertIn("the 25 % tier is called Roamer", b)
        # the sponsors table follows 4.2 from step B; the 6.1 table until then
        s = self.sec("sponsors", dict(E, scenes=True))
        for want in ("Graufalke Insurance anyone can sign", "Funkenflug Spark Plugs drag level 1, Green Light",
                     "Steilhang Energy time attack level 1, Apex Hunter", "Nachtschicht Motor Oil racing level 1, Contender",
                     "Schotterfrei Tyres cars level 2, Connoisseur", "Botengang Logistics jobs level 1, Courier",
                     "Kartenfuchs Maps exploring level 1, Wanderer", "you keep that right"):
            self.assertIn(want, s)
        self.assertNotIn("Weekend Driver or higher", s)
        self.assertIn("Weekend Driver or higher", self.sec("sponsors", E))
        self.assertNotIn("Botengang", self.sec("sponsors", E))

    # ------------------------------------------------------------------ C2 10.11
    def test_challenges_chapter(self):
        paras = {
            "c2": "Challenges. F7 -> Challenges in the 6.2 app, or Challenges on your own page. Update to the 6.2 app to "
                  "see challenges in the game; with an older app, use your page.",
            "c2gen": "Every day. Three contracts, the same for everyone. The first is the Route of the Day: it has its own "
                     "board, and when two or more drivers finish it, the fastest gets the \"Day's fastest\" mark.",
            "c2com": "Records and rivals. When someone takes a route record, a bounty opens for 7 days. Beat the new time "
                     "by a clear margin and you get €200 plus up to €50 for every other driver who tried and failed (at "
                     "most €400), on top of the record pay.",
            "c2player": "Make your own. Pick a route you have driven, a time you have driven, a deadline and who may "
                        "enter: everyone, your crew or up to 5 drivers.",
            "c2events": "A crew's open meet, drift session or cruise pays €200 to each driver who attended it, up to 3 a "
                        "week.",
        }
        everything = self.sec("challenges", ALL)
        for k, want in paras.items():
            self.assertIn(norm(want), everything, k)
        only = self.sec("challenges", {"e": True, "c2": True})
        self.assertIn(norm(paras["c2"]), only)
        self.assertIn("Money and fair play.", only)
        for k in ("c2gen", "c2com", "c2player", "c2events"):
            self.assertNotIn(norm(paras[k]), only, k)
            self.assertIn(norm(paras[k]), self.sec("challenges", {"e": True, "c2": True, k: True}), k)
        self.assertIn("Together: one goal for the whole server", everything)
        self.assertEqual(self.sec("challenges", {}), "")

    # ------------------------------------------------------------------ crews2 E9 + REVIEW_62 #29
    def test_crews_chapter(self):
        dorm = "A crew closes after 90 days with nobody playing; its founder gets a notice 14 days before."
        on = self.sec("crews", {"e": True, "crews": True})
        self.assertIn(dorm, on)
        self.assertIn("Crews. Found a crew or join one on /evo/me or in the app (F7 -> Crew). A crew has a name, a tag, "
                      "an emblem built from a shape, a symbol and two colours, a description, house rules and what it "
                      "is into.", on)
        self.assertNotIn("Ranks. Founder", on)
        d = self.sec("crews", {})
        self.assertNotIn(dorm, d)
        self.assertIn("joined first", d)                                 # the 6.1 rule until ranks open
        full = self.sec("crews", ALL)
        for want in (
            "Ranks. Founder, Leader, Officer, Recruiter, Member and Trial. New members start as Trial for a few days.",
            "Attending a crew's held open meet, drift session or cruise pays €200 (once a day, 3 times a week, from your "
            "3rd driving day; repeat visits to the same crew pay less). Hosting earns your crew Rep.",
            "Crew Rep. Six parts, up to 100 each: events held, guests welcomed, how many members take part, challenges "
            "completed, results against other crews, and events run together with other crews. It fades over 30 days.",
            "Tiers: Known, Respected, Renowned, Elite, Legendary.",
            "Public pages show numbers, not who came: your name appears in your crew's public results only if you turn "
            "that on. Nobody can buy Rep.",
            "When the Founder leaves, the member with the highest rank becomes Founder (the longest-serving one first)",
            dorm,
        ):
            self.assertIn(norm(want), full)
        self.assertNotIn("joined first", full)
        act = self.sec("crews", {"e": True, "crews": True, "crewroles": True, "crewact": True})
        self.assertNotIn("Rep", act)                                     # Rep is its own later step

    # ------------------------------------------------------------------ police2 (INTEGRATION_62 4.6)
    def test_police_chapter(self):
        w = ("The first speed camera flash of each session is a warning: no fine, no points, no star. A session starts "
             "when you join the server. Up to 3 warnings a day. After that, every flash is a fine as before.")
        f = ("Fake plates are a risk you choose. Fit one to a car you own (€2,500) and speed cameras cannot read it in "
             "that car while the app shares your drive. You get no realism bonus while it is fitted. Police players can "
             "check your plate when they stop you. If it is fake, your car goes to the impound and the plate is gone. "
             "You pay the bust fine, and the officer gets the usual share. Get the car back any time in F7 > Garage for "
             "the release fee (20 % of the car's price, at least €500). Cars are never lost for good.")
        hint = ("Stop next to a driver to check their plate. A fake plate: their car goes to the impound and you get the "
                "bust share.")
        t = self.sec("police", ALL)
        for want in (w, f, hint, "Check plate"):
            self.assertIn(norm(want), t)
        tw = self.sec("police", dict(E, police=True, policew=True))
        self.assertIn(norm(w), tw)
        self.assertNotIn("Fake plates", tw)
        self.assertEqual(self.sec("police", E), "")
        self.assertIn("An impounded car does not count for sponsor deals.", self.sec("sponsors", ALL))
        self.assertNotIn("impounded", self.sec("sponsors", E))
        self.assertIn("A car term checks your garage: a car you own counts, a rented one does not.", self.sec("sponsors", E))

    # ------------------------------------------------------------------ FAQ (4.5, CARS 4.6, P2 12.2, packs 5.13)
    def faq(self, flags):
        return {text_of(n.kids[[k.tag if not isinstance(k, str) else "" for k in n.kids].index("summary")], flags): n
                for n in find(by_id(self.root, "faq"), lambda n: n.tag == "details") if not hidden(n, flags)}

    def test_faq(self):
        e, d, a = self.faq(E), self.faq({}), self.faq(ALL)
        for q in ("Is a day pass charged automatically?", "Can I lose my car?", "Why did I get no realism bonus?",
                  "My HUD says CAR NOT RECOGNISED", "Can my crew share cars?", "Why is my realism bonus a separate line?",
                  "Do I lose anything without a licence?", "I drive a borrowed car. What do I get?",
                  "Does it matter which car I drive?"):
            self.assertIn(q, e, q)
            self.assertNotIn(q, d, q)
        for q in ("Do packs change my car?", "Can I buy engine, aero or suspension packs?"):
            self.assertIn(q, d, q)
        self.assertIn("Why does it not matter which car I drive?", d)
        self.assertNotIn("Why does it not matter which car I drive?", e)
        ans = lambda faqs, q, fl: text_of(faqs[q], fl)
        self.assertIn("No. A day pass is only bought when you click Rent", ans(e, "Is a day pass charged automatically?", E))
        self.assertIn("No. A car you own stays in your garage until you sell it", ans(e, "Can I lose my car?", E))
        self.assertNotIn("impound", ans(e, "Can I lose my car?", E))
        car = ans(a, "Can I lose my car?", ALL)
        self.assertIn("Never for good. A car goes to the impound only when the police catch your own fake plate on it.", car)
        self.assertIn("release fee (20 % of the car's price, at least €500)", car)
        self.assertNotIn("No. A car you own", car)
        why = ans(e, "Why did I get no realism bonus?", E)
        for part in ("your car", "valid licence", "no fines", "borrowed"):
            self.assertIn(part, why)
        self.assertIn("Some game names differ from the dealer's. We add them within a day, and the bonus is then added "
                      "to your pays in that car since the start.", ans(e, "My HUD says CAR NOT RECOGNISED", E))
        self.assertIn("Not yet: crew members cannot share cars.", ans(e, "Can my crew share cars?", E))
        self.assertIn("It is decided once the app's data for that drive has arrived, up to about 12 minutes after the "
                      "pay. Then it is written once and never changes.", ans(e, "Why is my realism bonus a separate line?", E))
        self.assertIn("No. Jobs and police duty stay open; you get standard pay without the licence part.",
                      ans(e, "Do I lose anything without a licence?", E))
        self.assertIn("Standard pay, the same as before. Take your free starter car, rent the car for the day or buy one, "
                      "and the realism bonus starts.", ans(e, "I drive a borrowed car. What do I get?", E))
        self.assertIn(norm("Not from us: EVO does not let a server change a car. On the Nords, EVO's own variants are free "
                           "for everyone in EVO's car list: real versions like the Dallara Stradale Track or the BMW M2 CS "
                           "Racing 450, and Kunos' own builds like the Supra MKIV Drift. EVO's setup menu tunes the rest."),
                      ans(d, "Can I buy engine, aero or suspension packs?", {}))
        self.assertTrue(ans(d, "Do packs change my car?", {}).startswith("Do packs change my car? No. We do not sell packs"))

    # ------------------------------------------------------------------ packs 1.1 / 5.13 (core, from the deploy)
    def test_car_variants_chapter(self):
        t = self.sec("packs", {})
        self.assertTrue(t.startswith("Car variants"))
        for lead in ("Kunos already built variants into EVO.", "EVO's setup menu is your tuning shop.", "We cannot add more.",
                     "What a ChilledDVS pack would be.", "Why there are no packs.", "Later."):
            self.assertIn(lead, t)
        for want in ("On the Nords every variant is free for everyone.", "Until then, a car you own covers all its variants.",
                     "your free starter car always covers all of its own", "Nothing is promised.",
                     "How to drive a variant Pick it in EVO's car list.",
                     "It would never make your car faster than anyone else's: every variant stays free for everyone.",
                     "Ratings of EVO 0.10.2, 17 Dec 2026"):
            self.assertIn(want, t)
        sec = self.page[self.page.index('<section id="packs">'):]
        sec = sec[:sec.index("</section>")]
        self.assertIn("<!-- packs (D6): make_packs62.py --guide-rows, EVO 0.10.2, 17 Dec 2026, 20 rows -->", sec)
        rows = re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td><td[^>]*>(.*?)</td><td>(.*?)</td></tr>", sec)
        self.assertEqual(len(rows), 20)
        self.assertIn(("Toyota Supra MKIV", "Drift", "10.04 → 12.80 (+2.76)", "Kunos drift build: engine, steering, suspension"),
                      rows)
        if os.path.exists(os.path.join(PACKS, "make_packs62.py")) and os.path.exists(os.path.join(PACKS, "packs62.json")):
            sys.path.insert(0, PACKS)
            try:
                import make_packs62 as mp
            finally:
                sys.path.remove(PACKS)
            with io.open(os.path.join(PACKS, "packs62.json"), encoding="utf-8") as f:
                doc = json.load(f)
            want, dated = mp.guide_rows(doc, doc["evo_build"], "17 Dec 2026")
            got = [(html.unescape(m), html.unescape(v), html.unescape(r), html.unescape(lb)) for m, v, r, lb in rows]
            self.assertEqual(got, [(x["model"], x["variant"], "{:.2f} → {:.2f} (+{:.2f})".format(x["base_pi"], x["pi"], x["gain"]),
                                    x["label"]) for x in want])

    def test_honesty_lint(self):
        if not os.path.exists(os.path.join(PACKS, "make_packs62.py")):
            self.skipTest("release62/packs/make_packs62.py is not next to the stage folder")
        sys.path.insert(0, PACKS)
        try:
            import make_packs62 as mp
        finally:
            sys.path.remove(PACKS)
        for fl in ({}, E, ALL):
            self.assertEqual(mp.lint(self.visible(fl), strict=False), [], fl)
        sec = by_id(self.root, "packs")
        for tr in find(sec, lambda n: n.tag == "tr" and n.parent.tag == "tbody"):
            self.assertEqual(mp.lint(text_of(tr, {})), [], text_of(tr, {}))          # strict: no euro, no "pack"
        self.assertNotRegex(self.page, r"(?i)upgrad")

    # ------------------------------------------------------------------ dark by default
    @unittest.skip("20/12 16:29: every 6.2 part is live (the owner: All 12 tonight), so the guide never ships dark; its app labels say 6.2 since 15:30")
    def test_dark_reads_like_61(self):
        if not os.path.exists(PAGE61):
            self.skipTest("the frozen 6.1 guide (stage/evo-guide.html) is not next to stage62")
        with io.open(PAGE61, encoding="utf-8") as f:
            old = parse(f.read()).root

        def deploy_only(n):          # the two changes that are true from the deploy
            if n.attrs.get("id") == "packs" or n.attrs.get("id") == "garage":
                return True
            if n.tag == "li" and find(n, lambda x: x.tag == "a" and x.attrs.get("href") == "#packs") and n.parent.tag == "ol":
                return True
            if n.tag == "details" and any(isinstance(k, Node) and k.tag == "summary" and "packs" in text_of(k, {})
                                          for k in n.kids):
                return True
            return False

        self.assertEqual(text_of(self.root, {}, deploy_only), text_of(old, {}, deploy_only))

    # ------------------------------------------------------------------ the page itself
    def test_page_is_clean(self):
        p = self.page
        self.assertEqual(self.tree.bad, [])
        self.assertEqual(re.findall(r"<[a-z][^>]*\son[a-z]+\s*=", p, re.I), [])
        self.assertEqual(re.findall(r"""[\s"'`]on[a-z]+\s*=\s*\\?["'`]""", p), [])
        self.assertNotRegex(p, r"(?i)javascript:")
        self.assertFalse(STEAM.search(p))
        for m in MARKERS:
            self.assertGreaterEqual(p.count(m), 2, m)
            self.assertEqual(p.count(m) % 2, 0, m)
        used = set(re.findall(r'data-p62(?:-pre)?="([^"]+)"', p))
        self.assertEqual(used - set(FLAGS), set())
        own = re.sub(r"<!-- i18n-es:start -->.*?<!-- i18n-es:end -->", "", p, flags=re.S)       # the Spanish block has its own script
        own = re.sub(r"<!-- i18n-es:start -->.*?<!-- i18n-es:end -->", "", p, flags=re.S)
        self.assertEqual(len(re.findall(r"<script[\s>]", own)), 2)       # the parts, and (21/12) the start page
        self.assertIn("/api/evo-leaderboard?server=nords", p)
        # every 6.2 line starts hidden; every 6.1 line it replaces starts visible
        for n in find(self.root, lambda n: "data-p62" in n.attrs):
            self.assertIn("hidden", n.attrs, n.attrs)
        for n in find(self.root, lambda n: "data-p62-pre" in n.attrs):
            self.assertNotIn("hidden", n.attrs, n.attrs)
        self.assertIn("[data-p62][hidden],[data-p62-pre][hidden]{display:none!important}", p)


def _fixture(name):
    with io.open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


HARNESS = r"""
const fs = require('fs');
const [page, cases] = [fs.readFileSync(process.argv[2], 'utf8'), JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))];
const src = page.match(/<script>([\s\S]*?)<\/script>/)[1];
(async () => {
  const out = [];
  for (const c of cases) {
    const els = c.els.map((e) => ({ attrs: e.attrs, hidden: !!e.hidden, scrolled: 0,
      getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }, scrollIntoView() { this.scrolled++; } }));
    const calls = [];
    const document = {
      querySelectorAll(q) { if (q !== '[data-p62],[data-p62-pre]') throw new Error('query ' + q);
        return els.filter((e) => 'data-p62' in e.attrs || 'data-p62-pre' in e.attrs); },
      getElementById(id) { return els.find((e) => e.attrs.id === id) || null; },
    };
    const fetch = (url, opt) => { calls.push([url, opt && opt.credentials]);
      if (c.fail) return Promise.reject(new Error('offline'));
      return Promise.resolve({ ok: c.status === 200, json: () => Promise.resolve(c.reply) }); };
    const window = { fetch };
    const location = { hash: c.hash || '' };
    new Function('window', 'document', 'fetch', 'location', src)(window, document, fetch, location);
    await new Promise((r) => setImmediate(() => setImmediate(() => setImmediate(r))));
    out.push({ hidden: els.map((e) => e.hidden), scrolled: els.filter((e) => e.scrolled).map((e) => e.attrs.id), calls });
  }
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""


@unittest.skipUnless(NODE, "node is not installed: the script checks need it")
class GuideScript(unittest.TestCase):
    """The page script against public career answers: the lines it shows must be the ones the flags of each step name."""

    @classmethod
    def setUpClass(cls):
        with io.open(PAGE, encoding="utf-8") as f:
            cls.page = f.read()
        root = parse(cls.page).root
        cls.nodes = find(root, lambda n: "data-p62" in n.attrs or "data-p62-pre" in n.attrs or "id" in n.attrs)
        chpub = {k: v for k, v in _fixture("challenges_public.json").items() if k != "_note"}
        board = _fixture("crews_board.json")
        prog = _fixture("progress_public.json")["progress"]
        off = dict(chpub, parts={k: False for k in chpub["parts"]})
        crews_a = json.loads(json.dumps(board["crews"]))
        crews_a["rules"]["v2"].update(roles=False, activities=False, rep=False)
        cls.cases = [
            ("6.1 board", {"career": {"drivers": [], "crews": {"rules": {"max": 8}, "list": []}}}, {}),
            ("E", {"career": {"challenges": off}}, E),
            ("step 2", {"career": {"challenges": dict(off, parts=dict(off["parts"], generated=True))}}, dict(E, c2gen=True)),
            ("step 3", {"career": {"challenges": off, "crews": crews_a}}, dict(E, crews=True)),
            ("police W only", {"career": {"police2": {"warning": True, "plates": False}}}, {"e": True, "police": True, "policew": True}),
            # -- missions -- the day's first flash takes the place of the session warning
            ("missions", {"career": {"police2": {"warning": True, "plates": False},
                                     "missions": {"repeat": [100, 100, 75], "daily": True, "first_flash": True,
                                                  "clean": {"need": 10, "minus": 3, "per_day": 3}}}},
             dict({k: True for k in MS_FLAGS}, e=True, police=True)),
            ("missions off", {"career": {"missions": {"repeat": [], "daily": False, "first_flash": False, "clean": None}}}, {}),
            ("everything", {"career": {"challenges": chpub, "crews": board["crews"], "progress": prog,
                                       "police2": {"warning": True, "plates": True}, "stars": {"enabled": True}}}, ALL),
        ]

    def run_cases(self, cases):
        els = [{"attrs": {k: v for k, v in n.attrs.items() if k in ("id", "data-p62", "data-p62-pre")},
                "hidden": "hidden" in n.attrs} for n in self.nodes]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            js, cj, pg = os.path.join(d, "h.js"), os.path.join(d, "cases.json"), os.path.join(d, "page.html")
            with io.open(js, "w", encoding="utf-8") as f:
                f.write(HARNESS)
            with io.open(cj, "w", encoding="utf-8") as f:
                json.dump([dict(c, els=els) for c in cases], f)
            with io.open(pg, "w", encoding="utf-8") as f:
                f.write(self.page)
            r = subprocess.run([NODE, js, pg, cj], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_each_step_shows_its_lines(self):
        res = self.run_cases([{"reply": reply, "status": 200} for _name, reply, _fl in self.cases])
        for (name, _reply, fl), got in zip(self.cases, res):
            want = [hidden(n, fl) for n in self.nodes]
            self.assertEqual(got["hidden"], want, name)
            self.assertEqual(got["calls"], [["/api/evo-leaderboard?server=nords", "same-origin"]], name)

    def test_no_answer_keeps_the_61_page(self):
        start = [hidden(n, {}) if ("data-p62" in n.attrs or "data-p62-pre" in n.attrs) else ("hidden" in n.attrs)
                 for n in self.nodes]
        res = self.run_cases([{"fail": True}, {"status": 503, "reply": {"error": "unavailable"}},
                              {"status": 200, "reply": {"timing": [], "drift": []}}, {"status": 200, "reply": None}])
        for got in res:
            self.assertEqual(got["hidden"], start)

    def test_a_link_lands_on_its_chapter(self):
        everything = self.cases[-1][1]
        res = self.run_cases([{"reply": everything, "status": 200, "hash": "#cars"},
                              {"reply": {"career": {}}, "status": 200, "hash": "#cars"},
                              {"reply": everything, "status": 200, "hash": "#x\"]"}])
        self.assertEqual(res[0]["scrolled"], ["cars"])
        self.assertEqual(res[1]["scrolled"], [])          # still hidden: no jump
        self.assertEqual(res[2]["scrolled"], [])


if __name__ == "__main__":
    unittest.main()
