"""Issue 3 (2026-12-20): sponsor deals with requires.any (old rank before a moment, or a scene level), the P2 weekly
terms (drive_days, models_week, jobs, villages, squares_week) and the terms of the signing day (P2 4.2, R11, R19)."""
import json
import unittest

import test_evo_career_part4 as t

ec = t.ec
BEFORE = "2026-12-20 12:00:00"
ANY = {"any": [{"rank": "Weekend Driver", "before": BEFORE}, {"scene": "ta", "level": 1}]}


def cfg(deals=None, changes=None):
    sp = {"deals": deals or {}}
    if changes:
        sp["changes"] = changes
    return t.ws_sp_cfg(**sp)


def late_runs(sid, name, day="2026-12-21"):          # 40 runs after BEFORE: enough XP for Weekend Driver
    return [t.ws_run(sid, name, 60000 + i, f"{day} 1{i % 10}:{i // 10}0:00", (t.ws_R1, t.ws_R2, t.ws_R3, t.ws_R4)[i % 4])
            for i in range(40)]


class BookTest(unittest.TestCase):
    def test_any_form_and_new_terms_parse(self):
        b = ec.sponsor_book(cfg({"kartenfuchs": {"name": "Kartenfuchs Maps", "requires": {"any": [{"scene": "explore", "level": 1}]},
                                                 "terms": {"squares_week": 15}, "weekly": {"money": 1500, "xp": 20}},
                                 "funkenflug": {"requires": ANY}}), "2026-12-21")
        d = b["deals"]["kartenfuchs"]
        self.assertEqual(d["terms"], {"squares_week": 15})
        self.assertEqual(d["requires"]["any"], [{"scene": "explore", "level": 1}])
        self.assertEqual(b["deals"]["funkenflug"]["requires"]["any"][0]["before"], BEFORE)
        self.assertIn("drive through 15 different map squares a week", ec.sponsor_terms_text(cfg(), d))
        cat = {x["id"]: x for x in ec.sponsor_catalog(cfg(), b)}
        self.assertEqual(cat["kartenfuchs"]["requires"], ["Exploration level Wanderer"])
        self.assertIn("rank Weekend Driver if you had it by 2026-12-20", cat["funkenflug"]["requires"][0])

    def test_bad_alternatives_skip_the_deal(self):
        for req in ({"any": [{"scene": "nope", "level": 1}]}, {"any": [{"scene": "ta", "level": 0}]},
                    {"any": [{"rank": "Ring Legnd"}]}, {"any": [{"rank": "Local", "before": "soon"}]}, {"any": []},
                    {"any": ["x"]}):
            b = ec.sponsor_book(cfg({"funkenflug": {"requires": req}}), "2026-12-21")
            self.assertNotIn("funkenflug", b["deals"], req)

    def test_new_count_keys_exist(self):
        cnt = ec.sponsor_counts()
        for k in ec.SPONSOR_P2_TERMS:
            self.assertEqual(cnt[k], 0)
        st = ec.sponsor_status(cfg(), {"terms": {"jobs": 8, "villages": 4}}, dict(cnt, jobs=8, villages=3), [])
        self.assertEqual([(x["term"], x["have"], x["ok"]) for x in st], [("jobs", 8, True), ("villages", 3, False)])


class GrandfatherTest(unittest.TestCase):
    def setUp(self):
        self.c = cfg({"funkenflug": {"requires": ANY}})
        self.e = t.ws_RICH + late_runs(t.ws_C, "Carl")
        self.ts = "2026-12-22 10:00:00"
        self.r = t.ws_comp(self.e, self.ts, self.c)

    def test_rank_before_the_moment_keeps_the_right(self):
        self.assertGreaterEqual(self.r["people"][t.ws_A]["xp"], 100)
        entry, _ = ec.check_action(self.r, self.c, t.ws_A, "sponsor_sign", {"sponsor": "funkenflug"}, now=t.ws_at(self.ts))
        self.assertEqual(entry["sponsor"], "funkenflug")

    def test_rank_reached_after_the_moment_needs_the_scene_level(self):
        self.assertGreaterEqual(self.r["people"][t.ws_C]["xp"], 100)
        with self.assertRaisesRegex(ValueError, "Time attack level Apex Hunter"):
            ec.check_action(self.r, self.c, t.ws_C, "sponsor_sign", {"sponsor": "funkenflug"}, now=t.ws_at(self.ts))

    def test_before_still_ahead_reads_the_rank_now(self):
        c = cfg({"funkenflug": {"requires": {"any": [{"rank": "Weekend Driver", "before": "2027-01-10"},
                                                     {"scene": "ta", "level": 1}]}}})
        r = t.ws_comp(self.e, self.ts, c)
        entry, _ = ec.check_action(r, c, t.ws_C, "sponsor_sign", {"sponsor": "funkenflug"}, now=t.ws_at(self.ts))
        self.assertEqual(entry["sponsor"], "funkenflug")


class SigningTermsTest(unittest.TestCase):
    def test_running_deal_keeps_its_signing_terms(self):
        # from Monday 21 Dec Kurvenkind asks for jobs instead of routes; Alice signed on the 15th and keeps "routes 3"
        c = cfg(changes=[{"from": "2026-12-21", "deals": {"kurvenkind": {"terms": {"jobs": 5}}}}])
        e = t.ws_RICH + [t.ws_act(t.ws_A, "2026-12-15 09:00:00", "sponsor_sign", sponsor="kurvenkind"),
                         t.ws_act(t.ws_B, "2026-12-22 09:00:00", "sponsor_sign", sponsor="kurvenkind")]
        e += [t.ws_run(t.ws_A, "Alice", 59000 - i, f"2026-12-2{2 + i} 10:00:00", rt) for i, rt in enumerate((t.ws_R1, t.ws_R2, t.ws_R3))]
        r = t.ws_comp(e, "2026-12-28 08:00:00", c)
        self.assertEqual([(h["at"], h["money"]) for h in t.ws_hist(r, t.ws_A, "Kurvenkind Coffee weekly bonus")][-1:],
                         [("2026-12-27 23:59:59", 1500)])     # her first paid week: no loyalty yet
        self.assertEqual(r["deals"][t.ws_B]["terms"], {"jobs": 5})
        row = next(d for d in r["drivers"] if d["driver"] == "Bob")
        self.assertEqual([(x["term"], x["need"]) for x in row["sponsor_terms"]], [("jobs", 5)])


if __name__ == "__main__":
    unittest.main()
