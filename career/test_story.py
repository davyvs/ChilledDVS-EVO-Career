"""The story Box 7 (evo_story.py): the texts, the fold through the real engine, the exports, the F7 page, the calls.
Made-up drivers only. The pages are drawn on a hidden root (test_menu2.PagesTest); nothing here talks to a network."""
import copy
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

import evo_i18n as I
import evo_story as S
import test_evo_me_page as ME
import test_evo_rp_career as RC
import test_menu2 as TM

ec, A, B = RC.ec, RC.A, RC.B
with open(os.path.join(RC.HERE, "i18n", "web", "out_me.json"), encoding="utf-8") as _f:
    PAGE_MAIN = json.load(_f)
START = "2026-12-20 15:00:00"
PAY = {1: (500, 10), 2: (1000, 15), 3: (1500, 20), 4: (2000, 25), 5: (3000, 30)}


def cfg(on=True, start=START, **over):
    c = RC.rp_cfg(**over)
    c["story"] = {"enabled": on, "start": start, "pay": {}}
    c["achievements"]["enabled"] = False
    c["crews"]["enabled"] = True
    return c


def setUpModule():
    TM.setUpModule()


def tearDownModule():
    TM.tearDownModule()


class TextTest(unittest.TestCase):
    def texts(self):
        for ch in S.CHAPTERS:
            yield ch["name"], 40
            yield ch["text"], 120
            if ch["title"]:
                yield ch["title"]["name"], 40
            for g in ch["goals"]:
                yield g["text"], 80
            for lines in ch["calls"].values():
                for _who, t in lines:
                    yield t, 130
        for _n, role in S.CAST.values():
            yield role, 40

    def test_every_text_is_short_and_has_spanish(self):
        for t, limit in self.texts():
            self.assertLessEqual(len(t), limit, t)
            self.assertIn(t, S.ES)
            self.assertLessEqual(len(S.ES[t]), limit + 10, S.ES[t])

    def test_the_story_is_well_formed(self):
        self.assertEqual(len(S.CHAPTERS), 5)
        self.assertEqual(sum(ch["money"] for ch in S.CHAPTERS), 8000)
        for ch in S.CHAPTERS:
            ids = [g["id"] for g in ch["goals"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(list(ch["calls"])[0], "open")
            self.assertEqual(list(ch["calls"])[-1], "close")
            self.assertLessEqual(set(ch["calls"]) - {"open", "close"}, set(ids))
            for lines in ch["calls"].values():
                self.assertLessEqual({w for w, _t in lines}, set(S.CAST))
            self.assertTrue(not ch["title"] or ec.ACH_ID_RE.match(ch["title"]["id"]))

    @unittest.skipUnless(RC.HAVE_WORLD, "no world file")
    def test_the_places_are_real_and_on_counted_roads(self):
        with open(RC.WORLD, encoding="utf-8") as f:
            text = f.read()
        counted = ec.rp_counted(RC.rp_cfg())
        for pid, name in (("adenau", "Adenau"), ("breidscheid", "Breidscheid"), ("honerath", "Honerath"),
                          ("doettinger", "D\u00f6ttinger H\u00f6he")):
            self.assertTrue(name in text or json.dumps(name)[1:-1] in text, name)
            self.assertGreaterEqual(len(S.place_cells(pid) & set(counted)), 8, name)

    def test_page_spanish_file_is_up_to_date(self):
        with open(os.path.join(RC.HERE, "i18n", "web", "out_me_story.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), dict(S.ES, **S.PAGE_ES, **S.WEB_ES))
        with open(os.path.join(RC.HERE, "evo-me.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn(S.ES["Four to go. And I could use a driver."], page)


class RulesTest(unittest.TestCase):
    def test_start_and_pay_are_bounded(self):
        self.assertEqual(S.start_of({}), "")
        self.assertEqual(S.start_of({"story": {"enabled": True, "start": "soon"}}), "")
        for bad in ("2026-13-45 00:00:00", "2026-12-20 25:00:00", "2026-02-30"):
            c = cfg(start=bad)
            self.assertEqual(S.start_of(c), "")
            self.assertIsNone(ec._story_start(c))               # both sides say the same: off
            self.assertIn("stays off", S.warnings(c, {})[0])
        self.assertEqual(S.start_of({"story": {"enabled": "yes", "start": START}}), "")
        self.assertEqual(S.start_of({"story": {"enabled": True, "start": "2026-12-20"}}), "2026-12-20 00:00:00")
        c = {"story": {"enabled": True, "start": START, "pay": {"key": {"money": 10 ** 9, "xp": -5}, "round": 3}}}
        self.assertEqual(S.pay_of(c, 1), (S.MAX_PAY, 0))
        self.assertEqual(S.pay_of(c, 2), (1000, 15))

    def test_km_in_tenths_add_up(self):
        f = S.Fold(cfg(), lambda p, m: sum([.1] * 150), lambda p: ())     # 14.999999999999979
        self.assertEqual(f.progress({}, {"base": {}}, S.CHAPTERS[1]["goals"][2]), (15, 15))

    def test_goal_waits_only_when_no_way_is_open(self):
        meet = S.CHAPTERS[3]["goals"][1]
        self.assertEqual(S.waits_for(meet, {}), "")             # a race always works
        self.assertEqual(S.waits_for(S.CHAPTERS[0]["goals"][0], {}), "map")
        self.assertEqual(S.waits_for(S.CHAPTERS[0]["goals"][0], {"map": True}), "")

    def test_warnings(self):
        c = cfg()
        self.assertEqual(S.warnings(c, {"crews": 1, "jobs": 1, "licence": 1, "map": 1, "contracts": 1}), [])
        self.assertIn("chapter 1", S.warnings(c, {})[0])
        self.assertIn("stays off", S.warnings(cfg(start="x"), {})[0])
        self.assertTrue([x for x in ec.config_warnings(cfg(map={"enabled": False}), now=ec._epoch(START) + 60) if "Box 7" in x])


@unittest.skipUnless(RC.HAVE_WORLD, "no world file")
class EngineTest(unittest.TestCase):
    """Entries are appended as the engine writes them (check_action only where the entry's shape matters)."""

    def setUp(self):
        self.w = RC.Career(cfg())
        self.n = 100

    def add(self, sid, typ, dt=60, **kw):
        self.w.tick(dt)
        self.n += 1
        ts = ec.now_ts(self.w.t)
        self.w.entries.append(dict({"sig": f"web|{typ}|{self.n}", "ts": ts, "seq": self.n, "sid": sid, "type": typ}, **kw))

    def run_(self, sid, ms=100000, aid="1001", dt=60):
        self.w.tick(dt)
        self.n += 1
        self.w.entries.append({"sig": f"run|{self.n}", "type": "run", "ts": ec.now_ts(self.w.t), "kind": "TIMEATTACK",
                               "aid": aid, "sid": sid, "driver": RC.NAMES[sid], "ms": ms})

    def cells(self, sid, pid):
        have = sorted(S.place_cells(pid) & set(ec.rp_counted(self.w.c)))
        self.w.act(sid, "rp_cells", {"cells": have[:1]})

    def job(self, sid, kind=None, km=1.05):
        done = {e.get("job_id") for e in self.w.entries}
        for j in self.w.jobs(sid, kind):
            if j["id"] not in done:
                try:
                    return self.w.act(sid, "rp_job", self.w.drive(j, stars=4 if j["kind"] == "taxi" else None, km=km), dt=1800)
                except ValueError:
                    continue
        raise AssertionError(f"no {kind} job")

    def st(self, sid=A):
        r = self.w.result()
        return ec.private_doc(r, self.w.c)["players"][ec.private_key(sid)]["story"]

    def paid(self, sid=A):
        h = self.w.result()["people"][sid]["history"]
        return [(x["what"], x["money"], x["xp"]) for x in h if x["what"].startswith("Box 7, chapter")]

    def test_off_is_byte_identical(self):
        self.w.tick(7200)
        self.run_(A)
        self.cells(A, "adenau")
        self.job(A)
        base = RC.rp_cfg()
        base["achievements"]["enabled"] = False
        base.pop("story", None)
        outs = []
        for story in (None, {"enabled": False, "start": START}, {"enabled": True, "start": ""},
                      {"enabled": True, "start": "2027-06-01"}):
            c = copy.deepcopy(base)
            c["new_route"], c["finish"] = self.w.c["new_route"], self.w.c["finish"]
            if story is not None:
                c["story"] = story
            r = ec.compute(self.w.entries, c, now=self.w.t)
            outs.append((json.dumps(ec.export_doc(r, c)["drivers"]), json.dumps(ec.private_doc(r, c)["players"]),
                         r.get("next_clock")))
        self.assertEqual(outs[0][:2], outs[1][:2])
        self.assertEqual(outs[0], outs[1])
        self.assertEqual(outs[0], outs[2])
        self.assertEqual(outs[0][:2], outs[3][:2])              # not started yet: nobody sees or gets anything

    def test_the_whole_story_paid_once_per_chapter(self):
        w = self.w
        w.tick(7200)
        self.run_(B)                                            # opens the story for everybody
        s = self.st()
        self.assertEqual((s["done"], s["goals"], s["beats"]), (0, [[0, 1, 0]] * 3, ["key:open"]))
        self.cells(A, "adenau")
        self.assertEqual(self.st()["beats"], ["key:open", "key:adenau"])
        self.cells(A, "breidscheid")
        self.assertEqual(self.paid(), [])
        self.run_(A)
        self.assertEqual(self.paid(), [("Box 7, chapter 1 done: Box 7", 500, 10)])
        s = self.st()
        self.assertEqual(s["done"], 1)
        self.assertEqual(s["beats"][-2:], ["key:close", "round:open"])
        # chapter 2
        self.job(A, "delivery")
        self.job(A, "delivery")
        self.job(A, "taxi")
        self.cells(A, "honerath")
        for _ in range(12):
            if self.st()["done"] == 2:
                break
            self.job(A)
        self.assertEqual(self.st()["done"], 2)
        # chapter 3
        self.job(A)
        self.job(A)
        self.job(A)
        self.run_(A)
        self.run_(A)
        s = self.st()
        self.assertEqual((s["done"], [g[2] for g in s["goals"]]), (2, [0, 1, 1, 1]))
        w.act(A, "buy_car", {"car": "ks_alpine_a290_b"})
        self.assertEqual(self.st()["done"], 3)
        self.assertIn("box7_driver", w.result()["people"][A]["titles"])
        w.act(A, "set_title", {"title": "box7_driver"})
        self.assertEqual(w.result()["people"][A]["title"], "box7_driver")
        # chapter 4: a crew of my own, 3 personal bests are for chapter 5
        w.act(A, "crew_create", {"name": "Box Seven", "tag": "BX"})
        self.run_(A, ms=99000)
        self.race(A)
        self.assertEqual((self.st()["done"], self.st()["goals"][:3]), (4, [[0, 1, 0], [0, 4, 0], [0, 5, 0]]))
        # chapter 5
        for _ in range(4):
            self.job(A)
        for _ in range(5):
            self.run_(A)
        self.cells(A, "doettinger")
        w.tick(86400)
        self.run_(A)
        self.assertEqual(self.st()["done"], 4)
        for ms in (98000, 97000, 96000):
            self.run_(A, ms=ms)
        s = self.st()
        self.assertEqual((s["done"], s["goals"], len(s["at"])), (5, [], 5))
        self.assertEqual(s["beats"], [b for b in S.BEATS])
        rows = [(m, x) for _w, m, x in self.paid()]
        self.assertEqual(sorted(rows), sorted(PAY.values()))
        self.assertIn("box7_keeper", w.result()["people"][A]["titles"])
        # the money is exactly the story's: the same entries without it
        off = copy.deepcopy(w.c)
        off["story"]["enabled"] = False
        entries = [e for e in w.entries if e["type"] != "set_title"]
        a = ec.compute(entries, w.c, now=w.t)["people"][A]
        b = ec.compute(entries, off, now=w.t)["people"][A]
        self.assertEqual((a["money"] - b["money"], a["xp"] - b["xp"]), (8000, 100))
        # nothing more to win
        self.run_(A, ms=90000)
        self.assertEqual(len(self.paid()), 5)
        # --config-diff names what switching it off takes back
        gone = json.dumps(ec.config_diff(w.entries, w.c, off, now=w.t), default=str)
        self.assertIn("Box 7", gone)

    def race(self, sid):
        self.w.tick()
        self.n += 1
        self.w.entries.append({"sig": f"R|{self.n}", "type": "race", "ts": ec.now_ts(self.w.t), "kind": "RACE", "aid": "5555",
                               "players": [{"sid": B, "driver": "Bert", "pos": 1, "status": "finished"},
                                           {"sid": sid, "driver": RC.NAMES[sid], "pos": 2, "status": "finished"}]})

    def test_what_happened_before_the_start_does_not_count(self):
        w = self.w                                              # 14:01; the story starts at 15:00
        for _ in range(3):
            self.run_(A)
        self.cells(A, "adenau")
        w.t = ec._epoch(START) + 60
        self.run_(B)
        s = self.st()
        self.assertEqual(s["done"], 0)
        self.assertEqual([g[0] for g in s["goals"]], [1, 0, 0])     # been there: yes; routes from before: no
        self.run_(A)
        self.assertEqual([g[2] for g in self.st()["goals"]], [1, 0, 1])

    def test_open_from_the_start_without_any_entry_and_the_clock(self):
        r = self.w.result()
        self.assertNotIn("story", ec.private_doc(r, self.w.c)["players"][ec.private_key(A)]) \
            if r.get("story") is None else self.assertIsNone(ec.private_doc(r, self.w.c)["players"][ec.private_key(A)].get("story"))
        self.assertLessEqual(r["next_clock"], ec._epoch(START) + 1)
        self.w.t = ec._epoch(START) + 5
        self.assertEqual(self.st()["beats"], ["key:open"])

    def test_a_missing_module_pauses_the_career(self):
        self.w.t = ec._epoch(START) + 60
        real = ec._mod62
        ec._mod62 = lambda n: None if n == "evo_story" else real(n)
        self.addCleanup(setattr, ec, "_mod62", real)
        self.assertTrue(ec.paused(self.w.c, self.w.t))
        with self.assertRaisesRegex(RuntimeError, "career paused: evo_story"):
            self.w.result()
        self.assertFalse(ec.paused(cfg(on=False), self.w.t))

    def test_the_shop_block_and_the_app_view(self):
        self.w.t = ec._epoch(START) + 60
        self.run_(A)
        r = self.w.result()
        doc = ec.private_doc(r, self.w.c)
        shop, me = doc["shop"], doc["players"][ec.private_key(A)]
        self.assertEqual(len(shop["story"]["chapters"]), 5)
        self.assertFalse([g for x in shop["story"]["chapters"] for g in x["goals"] if "waits" in g and "contracts" not in g])
        self.assertIn("box7_keeper", [t["id"] for t in shop["story_titles"]])
        self.assertNotRegex(json.dumps(shop["story"]), r"7656119\d{10}")
        v = S.view(json.loads(json.dumps(shop["story"])), json.loads(json.dumps(me["story"])))
        self.assertEqual((v["done"], v["total"], len(v["items"]), v["beats"][0]["kind"]), (0, 5, 5, "call"))
        self.assertEqual(v["items"][1]["goals"], [])            # no spoilers in a locked chapter
        self.assertLess(len(json.dumps(me["story"])), 1500)


def demo(done=0, met=(1, 0, 0)):
    c = cfg()
    cat = json.loads(json.dumps(S.catalog(c, {"crews": 1, "jobs": 1, "licence": 1, "map": 1, "contracts": 1})))
    beats = []
    for n, ch in enumerate(S.CHAPTERS[:done + 1]):
        beats += [f'{ch["id"]}:{k}' for k in ch["calls"] if n < done or k != "close"]
    goals = [[g["any"][0][1] if i % 2 else 0, g["any"][0][1], i % 2] for i, g in enumerate(S.CHAPTERS[done]["goals"])] \
        if done < 5 else []
    return cat, {"done": done, "at": [], "goals": goals, "beats": beats}


class ViewTest(unittest.TestCase):
    def test_junk_never_raises(self):
        cat, me = demo(2)
        for a, b in ((None, None), ([], {}), ({}, {}), ({"chapters": []}, me), ({"chapters": "x"}, me), (cat, [])):
            self.assertIsNone(S.view(a, b))
        for bad in (None, 7, "x", [], [None], {"a": 1}, [[1]], True, -3, 10 ** 12):
            for k in me:
                S.view(cat, dict(me, **{k: bad}))
            for k in cat:
                S.view(dict(cat, **{k: bad}), me)
            for k in cat["chapters"][2]:
                rows = copy.deepcopy(cat["chapters"])
                rows[2][k] = bad
                v = S.view(dict(cat, chapters=rows), me)
                self.assertEqual(len(v["items"]), 5)
        self.assertEqual(S.view(cat, dict(me, done=99))["done"], 5)


class Voice:
    enabled = True

    def __init__(self):
        self.said = []

    def say(self, text, key=None, every=0.0, now=None):
        self.said.append((round(now, 1), text))


class CallsTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="story_")
        self.addCleanup(shutil.rmtree, d, True)
        self.path = os.path.join(d, "story_calls.json")
        self.toasts = []

    def push(self, *a):
        self.toasts.append(a)

    def test_first_time_only_the_newest_then_each_new_one(self):
        c, voice = S.Calls(self.path), Voice()
        st = S.view(*demo(1))
        c.tick(0.0, "Anna", st, self.push, voice, busy=True)
        self.assertEqual(self.toasts, [])                       # a job is running: it waits
        t = 1.0
        while t < 60:
            c.tick(t, "Anna", st, self.push, voice)
            t += .5
        self.assertEqual(len(self.toasts), 1)
        self.assertEqual(self.toasts[0][0], "progress")
        self.assertRegex(self.toasts[0][2], r"^[A-Za-z0-9_.:\-]{1,120}$")
        self.assertEqual([x for _t, x in voice.said], [x for _w, x in st["beats"][-1]["lines"]])
        st2 = S.view(*demo(2))
        while t < 1000:
            c.tick(t, "Anna", st2, self.push, voice)
            t += .5
        new = len(st2["beats"]) - len(st["beats"])
        self.assertEqual(len(self.toasts), 1 + new)
        gaps = [b[0] - a[0] for a, b in zip(voice.said, voice.said[1:])]
        self.assertGreater(min(gaps), 2.0)                      # a line is never cut off by the next
        again = S.Calls(self.path)                              # the next start: all heard
        again.tick(2000.0, "Anna", st2, self.push, voice)
        self.assertEqual(len(self.toasts), 1 + new)

    def test_a_job_ends_a_call_and_a_wanted_replay_goes_on(self):
        c, voice, st = S.Calls(self.path), Voice(), S.view(*demo(0))
        call = st["beats"][0]
        c.tick(1.0, "Anna", dict(st, beats=[call]), self.push, voice)
        c.tick(1.5, "Anna", dict(st, beats=[call]), self.push, voice)
        self.assertEqual(len(voice.said), 1)
        for t in range(2, 60):
            c.tick(float(t), "Anna", dict(st, beats=[call]), self.push, voice, busy=True)
        self.assertEqual(len(voice.said), 1)
        c.play(call, 60.0)
        for t in range(60, 120):
            c.tick(float(t), "Anna", dict(st, beats=[call]), self.push, voice, busy=True)
        self.assertEqual(len(voice.said), 1 + len(call["lines"]))

    def test_the_voice_gets_english_and_finds_the_spanish(self):
        """Without a Spanish Windows voice the English half is said (evo_rp_app.Voice)."""
        I.set_lang("es")
        self.addCleanup(I.set_lang, "en")
        c, voice, st = S.Calls(None), Voice(), S.view(*demo(0))
        c.play(st["beats"][0], 0.0)
        c.tick(0.0, "Anna", None, self.push, voice)
        said, en = voice.said[0][1], st["beats"][0]["lines"][0][1]
        self.assertEqual((said, I.tr(said)), (en, S.ES[en]))

    def test_off_and_voice_off(self):
        c, st = S.Calls(self.path), S.view(*demo(0))
        c.set_on(False)
        c.tick(1.0, "Anna", st, self.push, Voice())
        c.set_on(True)
        c.tick(2.0, "Anna", st, self.push, Voice())
        self.assertEqual(self.toasts, [])                       # what came while it was off stays quiet
        d = S.Calls(None)
        v = Voice()
        v.enabled = False
        d.tick(1.0, "Bert", st, self.push, v)
        d.tick(1.5, "Bert", st, self.push, v)
        self.assertEqual((len(self.toasts), v.said, d.lines), (1, [], []))

    def test_broken_file(self):
        for junk in ("", "[]", "{\"heard\": 5}", "{\"heard\": {\"a\": 5}}", "\x00"):
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(junk)
            self.assertTrue(S.Calls(self.path).on)


@unittest.skipUnless(ME.NODE, "node is not installed")
class SitePageTest(unittest.TestCase):
    """evo-me.html drawn in node (test_evo_me_page's harness, only the first drawing): the story section."""

    def html(self, done):
        cat, me = demo(done)
        js = ME.HARNESS.split("// 1. first draw")[0] + """
const f = fixture([]); f.me.story = %s; f.shop.story = %s; T.setD(f); T.draw();
process.stdout.write(JSON.stringify({html: app.innerHTML}));""" % (json.dumps(me), json.dumps(cat))
        d = tempfile.mkdtemp(prefix="story_")
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, "h.js")
        with open(path, "w", encoding="utf-8") as f:
            f.write(js)
        with open(ME.PAGE, encoding="utf-8") as f:            # the harness wants the page's own script to be the last one
            page = re.sub(r"<!-- i18n-es:start -->.*?<!-- i18n-es:end -->", "", f.read(), flags=re.S)
        with open(path + ".html", "w", encoding="utf-8") as f:
            f.write(page)
        r = subprocess.run([ME.NODE, path, path + ".html"], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        return json.loads(r.stdout)["html"]

    def test_sections(self):
        with open(os.path.join(RC.HERE, "i18n", "web", "out_me_story.json"), encoding="utf-8") as f:
            es = json.load(f)
        for done in range(6):
            h = self.html(done)
            sec = h[h.index('<section id="box7">'):]
            sec = sec[:sec.index("</section>")]
            for n, ch in enumerate(S.CHAPTERS):
                self.assertEqual(ch["text"] in html.unescape(sec), n <= done, (done, ch["id"]))
            for t in re.findall(r">([^<>]*[A-Za-z][^<>]*)<", sec):    # every text piece has Spanish (names, pay apart)
                t = html.unescape(t).strip()
                if not re.match(r"^\+.*(XP|\d)$", t) and t not in [v[0] for v in S.CAST.values()] and not re.match(r"^[\d,/ ]+( of \d+)?$", t):
                    self.assertTrue(t in es or t in PAGE_MAIN, t)


class PageTest(TM.PagesTest):
    """Every chapter of the page through MenuUI, inside the content box (PagesTest.page checks that)."""

    def drawn(self, done, lang="en"):
        I.LANG = lang
        self.addCleanup(setattr, I, "LANG", "en")
        a = self.answer()
        cat, me = demo(done)
        a["private"]["story"], a["private"]["shop"]["story"] = me, cat
        return self.mode(a)

    def test_every_chapter(self):
        for lang in ("en", "es"):
            for done in range(6):
                mode = self.drawn(done, lang)
                for sel in range(5):
                    mode.nav.sel["story_ch"] = sel
                    mode.open_menu()
                    texts = self.page(mode, "chapters")
                    words = " ".join(texts)
                    if sel < done or (sel == done < 5):
                        name = S.CHAPTERS[sel]["name"]
                        self.assertIn((S.ES[name] if lang == "es" else name).upper(), words)
                        self.fits(mode, texts)
                    self.apart(mode)
                    mode.nav.sel["story_ch"] = sel

    def test_spanish_is_not_translated_a_second_time(self):
        """With the app's real table in: every longer text on the page is one of ours, whole or as a line of it."""
        I.set_lang("es")
        self.addCleanup(I.set_lang, "en")
        ours, n = " ".join(S.ALL_ES.values()).lower(), 0
        mode = self.drawn(4, "es")
        for sel in range(5):
            mode.nav.sel["story_ch"] = sel
            mode.open_menu()
            mode.go("chapters")
            mode.ui.render()
            ui, cv = mode.ui, mode.ui.cv
            for i in cv.find_all():
                b = cv.bbox(i) if cv.type(i) == "text" else None
                if b and b[0] >= ui.CX * ui.S and b[1] >= ui.CY * ui.S:
                    t = cv.itemcget(i, "text")
                    if len(t.split()) > 3 and "\u00b7" not in t and not t.startswith("+"):
                        self.assertIn(t.lower(), ours)
                        n += 1
            mode.close()
        self.assertGreater(n, 60)

    def fits(self, mode, texts):
        """No call text is cut: every last line is there with its last word."""
        cur = mode.data()["story"]["items"][mode.nav.sel["story_ch"]]
        words = re.sub(r"\s+", " ", " ".join(texts))
        for b in mode.data()["story"]["beats"]:
            if b["ch"] == cur["n"]:
                for _who, t in b["lines"]:
                    self.assertIn(S.tr(t), words)

    def apart(self, mode):
        """No two texts of the page lie over each other (drawn again: page() closed the menu)."""
        mode.open_menu()
        mode.go("chapters")
        mode.ui.render()
        ui, cv, k = mode.ui, mode.ui.cv, mode.ui.S
        box = [(cv.bbox(i), cv.itemcget(i, "text")) for i in cv.find_all() if cv.type(i) == "text"]
        box = [(b, t) for b, t in box if b and b[0] >= ui.CX * k and b[1] >= ui.CY * k and len(t) > 1]
        for n, (a, t) in enumerate(box):
            for b, u in box[n + 1:]:
                over = min(a[2], b[2]) - max(a[0], b[0]) > 2 * k and min(a[3], b[3]) - max(a[1], b[1]) > 5 * k
                self.assertFalse(over, (t, u, a, b))
        mode.close()

    def test_the_older_chapters_and_back(self):
        mode = self.drawn(1)
        self.assertIn("OLDER CHAPTERS", self.page(mode, "chapters"))
        mode.nav.sel["old_chapters"] = True
        texts = self.page(mode, "chapters")
        self.assertIn("BACK TO THE STORY", texts)

    def test_without_a_story_the_page_is_the_old_one(self):
        mode = self.mode(self.answer())
        self.assertNotIn("story", mode.data())
        self.assertNotIn("BACK TO THE STORY", self.page(mode, "chapters"))

    def test_tick_never_raises_and_plays_a_call(self):
        mode = self.drawn(0)
        got = []
        real = self.ed.TOASTS.push
        self.ed.TOASTS.push = lambda *a, **k: got.append(a)
        self.addCleanup(setattr, self.ed.TOASTS, "push", real)
        mode._story_tick(100.0)
        self.assertEqual([a[0] for a in got], ["progress"])
        self.assertIn("Message from Jo", got[0][1])


for _n in [n for n in dir(TM.PagesTest) if n.startswith("test_") and n not in vars(PageTest)]:
    setattr(PageTest, _n, None)


class PageTest1080(PageTest):
    SCREEN = TM.PagesTest1080.SCREEN


if __name__ == "__main__":
    unittest.main()
