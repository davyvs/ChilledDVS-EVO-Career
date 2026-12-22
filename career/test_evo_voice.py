"""evo_voice.py: the spoken queue (a turn is never late), the talk button, the phrases and what each one does, the F7
page and the HUD in English and Spanish. Two real hidden PowerShell children are used where Windows allows it: the
speaking one with its sound switched off, and the listening one with a stand-in recogniser (no microphone is opened)."""
import json
import os
import re
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import evo_drift as ed          # noqa: E402
import evo_i18n as I            # noqa: E402
import evo_rp as R              # noqa: E402
import evo_rp_app as A          # noqa: E402
import evo_voice as V           # noqa: E402
import test_evo_rp_app as TA    # noqa: E402

REAL_POPEN = subprocess.Popen
TALK = int(V.DEFAULT_KEY[2:])


def setUpModule():
    TA.setUpModule()                                  # no network, and no process but the ones a test asks for


def tearDownModule():
    TA.tearDownModule()


def said(acts):
    return [a[1]["en"] if a[0] == "say" else "stop " + a[1] for a in acts]


def wait_for(fn, secs=20.0):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


class LinesTest(unittest.TestCase):
    def add(self, q, text, now, key=None):
        return said(q.add(V.kind_of(text, key), text, text, now))

    def test_kinds(self):
        for text, kind in (("Now turn left onto Bachweg.", "now"), ("Now at the roundabout, take the second exit.", "now"),
                           ("Brake! Camera, limit 50.", "now"), ("In 300 metres, turn left.", "far"),
                           ("Speed camera ahead. Limit 50.", "cam"), ("Recalculating.", "gps"), ("Job paid.", "app"),
                           ("Now I feel sick.", "app"), ("In a hurry, please.", "app")):
            self.assertEqual(V.kind_of(text), kind, text)
        self.assertEqual(V.kind_of("Route to Adenau", "vc:"), "answer")

    def test_the_kinds_match_what_the_app_says(self):
        """The words come from evo_rp_app: every step of a route is a turn, none is app news."""
        for k in ("turn_left", "turn_right", "slight_left", "slight_right", "keep", "roundabout", "straight"):
            w = A.step_text({"kind": k, "road_name": "Bachweg"})
            self.assertEqual(V.kind_of(f"Now {w[0].lower()}{w[1:]}."), "now", w)
            self.assertEqual(V.kind_of(f"In 300 metres, {w[0].lower()}{w[1:]}."), "far", w)

    def test_a_turn_cuts_news_and_the_news_comes_again(self):
        q = V.Lines()
        self.assertEqual(self.add(q, "Job paid.", 0), ["Job paid."])
        self.assertEqual(self.add(q, "Now turn left.", 0.5), ["stop a", "Now turn left."])
        self.assertEqual(said(q.done(2, 1.5)), ["Job paid."])
        self.assertEqual(self.add(q, "Now turn right.", 2.0), ["stop a", "Now turn right."])
        self.assertEqual(said(q.done(3, 3.0)), [])                        # said again once, not for ever

    def test_news_never_cuts_a_turn_and_old_lines_are_dropped(self):
        q = V.Lines()
        self.add(q, "Now turn left.", 0)
        self.assertEqual(self.add(q, "Job paid.", 0.1), [])
        self.assertEqual(self.add(q, "In 300 metres, turn right.", 0.2), [])
        self.assertEqual(said(q.done(1, 1.0)), ["In 300 metres, turn right."])
        self.assertEqual(said(q.done(3, 20.0)), [])                       # "Job paid" waited 20 s

    def test_the_turn_itself_replaces_its_announcement(self):
        q = V.Lines()
        self.add(q, "Speed camera ahead.", 0)
        self.add(q, "In 300 metres, turn left.", 0.1)
        self.assertEqual(self.add(q, "Now turn left.", 1.0), ["stop g", "Now turn left."])
        self.assertEqual(said(q.done(3, 2.0)), [])

    def test_quiet_while_you_talk_but_not_for_a_turn(self):
        q = V.Lines()
        self.add(q, "Job paid.", 0)
        self.assertEqual(said(q.set_hold(True, 0.1)), ["stop a"])
        self.assertEqual(self.add(q, "In 300 metres, turn left.", 0.2), [])
        self.assertEqual(self.add(q, "Now turn left.", 0.5), ["Now turn left."])
        self.assertEqual(said(q.done(3, 1.0)), [])
        self.assertEqual(said(q.set_hold(False, 1.5)), ["Job paid."])

    def test_a_lost_answer_of_the_child_does_not_block(self):
        q = V.Lines()
        self.add(q, "Job paid.", 0)
        self.add(q, "Tank filled.", 1)
        self.assertEqual(said(q.tick(2)), [])
        self.assertEqual(said(q.tick(6)), ["Tank filled."])

    def test_at_most_four_news_lines_wait(self):
        q = V.Lines()
        for i in range(9):
            self.add(q, f"News {i}.", 0)
        self.assertEqual([w["en"] for w in q.wait], [f"News {i}." for i in range(5, 9)])


class SpeakerTest(unittest.TestCase):
    def test_off_starts_nothing(self):
        calls = []
        s = V.Speaker(V.defaults({}), popen=lambda *a, **k: calls.append(a))
        self.assertFalse(s.say("Now turn left."))
        self.assertFalse(s.say(V.T("Your garage."), key="vc:"))
        s.stop()
        s.hold(True)
        s.apply()
        self.assertEqual((calls, s.thread), ([], None))

    def test_volume_off_says_nothing_for_that_part(self):
        s = V.Speaker(V.defaults({"rp_voice": True, "rp_vol_app": 0}))
        put = []
        s._put = put.append
        self.assertFalse(s.say("Job paid."))
        self.assertTrue(s.say("Now turn left."))
        s.quiet = True                                                    # a phrase is being done: only its answer
        self.assertFalse(s.say("Route to Adenau."))
        self.assertEqual(len(put), 1)

    def test_voice_and_language_choice(self):
        s = V.Speaker(V.defaults({"rp_voice_app": "Zed"}))
        s.voices = [("en-US", "Zira"), ("es-ES", "Helena"), ("en-GB", "Zed")]
        self.assertEqual((s.pick("g"), s.pick("a")), (("Zira", False), ("Zed", False)))
        I.LANG = "es"
        self.addCleanup(setattr, I, "LANG", "en")
        self.assertEqual((s.pick("g"), s.pick("a")), (("Helena", True), ("Helena", True)))
        s.voices = [("en-US", "Zira")]                                    # no Spanish voice: English words
        self.assertEqual(s.pick("g"), ("Zira", False))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_the_real_child_without_sound(self):
        sent = []
        s = V.Speaker(V.defaults({"rp_voice": True, "rp_vol_gps": 70}), popen=REAL_POPEN, mute=True)
        real = V.Child.send
        self.addCleanup(setattr, V.Child, "send", real)
        V.Child.send = lambda ch, line: (sent.append(line), real(ch, line))[1]
        s.warm()
        if not wait_for(lambda: s.lines.ready) or not s.voices:
            s.stop()
            self.skipTest("no Windows voice on this PC")
        self.assertIn("set g vol 70", sent)
        s.say("The car wash is open and this is a rather long line of news.")
        s.say("Now turn left.")
        self.assertTrue(wait_for(lambda: sum(x.startswith("say ") for x in sent) >= 2))
        self.assertTrue(wait_for(lambda: s.lines.cur is None and not s.lines.wait), sent)      # "done" came back
        child = s.child
        s.stop()
        self.assertTrue(wait_for(lambda: child.proc.poll() is not None, 6))


# the stand-in recogniser: "hears" what the test wrote into it between button down and button up
FAKE_REC = """Add-Type -TypeDefinition 'using System; using System.Globalization;
public class FInfo { public CultureInfo Culture; }
public class FRes { public string Text; public float Confidence; }
public class FArgs : EventArgs { public FRes Result; }
public class FRec : IDisposable {
  public event EventHandler<FArgs> SpeechRecognized; public event EventHandler<EventArgs> RecognizeCompleted;
  public int AudioLevel; public TimeSpan EndSilenceTimeout; public string Say; public bool Hang; public bool NoMic;
  public void UpdateRecognizerSetting(string a, int b) { }
  public void LoadGrammar(object g) { if (g == null) throw new Exception("grammar"); }
  public void SetInputToDefaultAudioDevice() { if (NoMic) throw new InvalidOperationException(); Console.Error.Write(""); }
  public void SetInputToNull() { AudioLevel = 0; }
  public void RecognizeAsync(object m) { AudioLevel = 40; }
  public void RecognizeAsyncStop() { if (Hang) return;
    if (!String.IsNullOrEmpty(Say)) SpeechRecognized(this, new FArgs { Result = new FRes { Text = Say, Confidence = 0.87f } });
    RecognizeCompleted(this, EventArgs.Empty); }
  public void RecognizeAsyncCancel() { }
  public void Dispose() { }
}'; $f=New-Object FInfo; $f.Culture=[System.Globalization.CultureInfo]::GetCultureInfo('en-GB'); $all={,$f}; """
FAKE_MK = "$mk={param($r) $n=New-Object FRec; %s; $n}; "


@unittest.skipUnless(os.name == "nt", "Windows only")
class ListenerTest(unittest.TestCase):
    def rec(self, setup, lang="en", phrases=("taxi", "new job")):
        ls = V.Listener(popen=REAL_POPEN, script=V.ps_listen(FAKE_REC + FAKE_MK % setup))
        self.addCleanup(ls.stop)
        ls.start(lang, phrases, V.LEADS["en"], ["Adenau", "Nurburg"])
        self.assertTrue(wait_for(lambda: ls.state != "starting"), ls.state)
        return ls

    def hold(self, ls):
        self.assertTrue(ls.press())
        self.assertFalse(ls.press())
        time.sleep(0.15)
        self.assertTrue(ls.release())
        self.assertTrue(wait_for(lambda: ls.state == "ready", 6))
        out = []
        while not ls.events.empty():
            out.append(ls.events.get())
        return out

    def test_a_phrase_twice(self):
        ls = self.rec("$n.Say='take me to Adenau'")
        self.assertEqual((ls.state, ls.have), ("ready", ["en-GB"]))
        for _ in range(2):
            self.assertEqual(self.hold(ls), [("heard", 0.87, "take me to Adenau"), ("done", 40)])

    def test_nothing_heard_and_a_stuck_recogniser(self):
        self.assertEqual(self.hold(self.rec("$n.Say=$null")), [("done", 40)])
        self.assertEqual(self.hold(self.rec("$n.Hang=$true")), [("done", 40)])          # closed after 2 s by itself

    def test_no_microphone(self):
        ls = self.rec("$n.NoMic=$true")
        self.assertTrue(ls.press())
        self.assertTrue(wait_for(lambda: not ls.events.empty()))
        self.assertEqual((ls.events.get(), ls.state), (("nomic",), "ready"))

    def test_a_recogniser_that_breaks_ends_the_press(self):
        ls = self.rec("$n=$n|Add-Member -PassThru -Force -MemberType ScriptMethod -Name RecognizeAsync -Value {throw 'x'}")
        self.assertTrue(ls.press())
        self.assertTrue(wait_for(lambda: not ls.events.empty()))
        self.assertEqual((ls.events.get(), ls.state), (("done", 0), "failed"))

    def test_no_recogniser_for_the_language(self):
        ls = self.rec("$n.Say='taxi'", lang="es")
        self.assertEqual((ls.state, ls.have, ls.child), ("norec", ["en-GB"], None))
        self.assertFalse(ls.press())

    def test_the_real_child_says_what_this_pc_has(self):
        """Windows' own recogniser list, without opening the microphone: ready or "norec", never a crash."""
        ls = V.Listener(popen=REAL_POPEN)
        self.addCleanup(ls.stop)
        ls.start("en", [p for ps in V.PHRASES["en"].values() for p in ps], V.LEADS["en"], ["Adenau"])
        self.assertTrue(wait_for(lambda: ls.state != "starting"))
        self.assertEqual(ls.state, "ready" if any(h.startswith("en") for h in ls.have) else "norec")

    def test_windows_takes_the_grammars(self):
        """System.Speech compiles the phrase lists and every village of the map (this needs no recogniser)."""
        with open(os.path.join(HERE, "eifel_world.json"), encoding="utf-8") as fh:
            vill = sorted({V.say_name(p["name"]) for p in json.load(fh)["places"]})
        for v in vill:
            self.assertRegex(v, r"^[A-Za-z' ]{3,}$")
        for lang, cu in (("en", "en-US"), ("es", "es-ES")):
            words = [p for ps in V.PHRASES[lang].values() for p in ps]
            ps = ("$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Speech; "
                  "$in=New-Object System.IO.StreamReader([Console]::OpenStandardInput(),[System.Text.Encoding]::UTF8); "
                  "$a=$in.ReadToEnd().Split([char]10); $n=0; foreach($set in @(@($a[0]),@($a[1],$a[2]))){"
                  "$b=New-Object System.Speech.Recognition.GrammarBuilder; $b.Culture=[System.Globalization.CultureInfo]::"
                  f"GetCultureInfo('{cu}'); foreach($s in $set){{$b.Append((New-Object System.Speech.Recognition.Choices("
                  ",[string[]]$s.Split('|'))))}; $d=New-Object System.Speech.Recognition.SrgsGrammar.SrgsDocument($b); "
                  "$m=New-Object System.IO.MemoryStream; "
                  "[System.Speech.Recognition.SrgsGrammar.SrgsGrammarCompiler]::Compile($d,$m); if($m.Length -gt 100){$n++}}; $n")
            p = REAL_POPEN(V._popen_args(ps), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           creationflags=V.CREATE_NO_WINDOW)
            out, err = p.communicate("\n".join("|".join(x) for x in (words, V.LEADS[lang], vill)).encode("utf-8"), 60)
            self.assertEqual(out.strip(), b"2", err[-600:])


class FakeJoys:
    def __init__(self):
        self.st = {}                                                       # "046dc24f" -> buttons

    def ids(self):
        return {d: i for i, d in enumerate(self.st)}

    def buttons(self, i):
        return list(self.st.values())[i] if i is not None and i < len(self.st) else None


class ButtonTest(unittest.TestCase):
    def setUp(self):
        self.keys, self.joys = set(), FakeJoys()
        self.b = V.Button("k:117", lambda vk: vk in self.keys, self.joys)

    def test_hold_and_release(self):
        b = self.b
        self.assertIsNone(b.poll(0))
        self.keys.add(117)
        self.assertEqual([b.poll(1), b.poll(2)], ["down", None])
        self.keys.clear()
        self.assertEqual([b.poll(3), b.poll(4)], ["up", None])
        self.keys.update((117, 0x11))                                      # Ctrl + F6 is not ours
        self.assertIsNone(b.poll(5))

    def test_not_allowed(self):
        b = self.b
        self.keys.add(117)
        self.assertIsNone(b.poll(1, False))
        self.assertIsNone(b.poll(2, True))                                 # pressed before: let go first
        self.keys.clear()
        b.poll(3)
        self.keys.add(117)
        self.assertEqual(b.poll(4), "down")
        self.assertEqual(b.poll(5, False), "up")                           # the game went away: the microphone too
        self.assertIsNone(b.poll(6, True))

    def test_a_wheel_button_also_after_plugging_in_again(self):
        b = self.b
        b.code = "j046dc24f:b7"
        self.assertIsNone(b.poll(0))
        self.joys.st = {"11112222": 0xFFFF, "046dc24f": 1 << 6}
        self.assertEqual(b.poll(6), "down")
        self.joys.st = {}
        self.assertEqual(b.poll(7), "up")
        self.joys.st = {"046dc24f": 1 << 6}
        self.assertIsNone(b.poll(8))
        self.assertEqual(b.poll(20), "down")

    def test_learning(self):
        b = self.b
        self.keys.add(0x41)
        self.joys.st = {"046dc24f": 0b1}
        b.learn(0)
        self.assertIsNone(b.poll(1))
        self.assertIsNone(b.learned)                                       # both were held already
        self.joys.st["046dc24f"] = 0b1001
        b.poll(2)
        self.assertEqual((b.learned, b.code), ("j046dc24f:b4", "j046dc24f:b4"))
        self.assertIsNone(b.poll(3))                                       # still down from learning: no talking yet
        b.taken = {118}
        b.learn(10)
        self.keys.add(118)
        b.poll(11)
        self.assertEqual((b.learned, b.code), ("taken", "j046dc24f:b4"))
        self.keys.clear()
        b.learn(20)
        b.poll(31)
        self.assertEqual(b.learned, "none")

    def test_codes_and_names(self):
        for ok in ("k:117", "k:254", "j046dc24f:b32"):
            self.assertTrue(V.free_ok("rp_vc_key", ok), ok)
        for bad in ("", "k:0", "k:255", "j046dc24f:b33", "F6", 117, None):
            self.assertFalse(V.free_ok("rp_vc_key", bad), bad)
        self.assertEqual([V.key_name(c) for c in ("k:117", "k:86", "k:32", "j046dc24f:b7")],
                         ["F6", "V", "Space", "wheel button 7"])


class FakeListener:
    def __init__(self):
        import queue
        self.state, self.have, self.events, self.started = "off", ["en-US"], queue.Queue(), []

    def start(self, lang, phrases, leads=(), villages=()):
        self.state = "ready"
        self.started.append((lang, list(phrases), list(leads), list(villages)))

    def press(self):
        self.state = "listening"
        return True

    def release(self):
        self.state = "thinking"
        return True

    def stop(self):
        self.state = "off"


class ControlTest(unittest.TestCase):
    def make(self, menu=None, mnet=None, root=None, **kw):
        self.clock = TA.Clock()
        w, counted, src = TA.world()
        c = TA.cfg(**dict({"rp_vc_on": True}, **kw))
        rp = A.RPMode(c, ed, A.DemoTele(A.DemoDrive(w, [(0, 0), (800, 0), (800, 400)], t0=self.clock())), menu=menu, root=root,
                      net=A.DemoRPNet(self.clock), act_net=mnet, clock=self.clock, demo=True, loader=A.DemoLoader(w, counted, src),
                      hud=False)
        self.out = []
        rp.voice._put = lambda ev: self.out.append(ev) if ev[0] == "line" else None       # the worker is not started
        self.ls, self.keys = FakeListener(), set()
        rp.vc = V.Control(rp, listener=self.ls, button=V.Button(rp.vc.key(), lambda vk: vk in self.keys, FakeJoys()), threads=False)
        self.rp, self.core = rp, rp.core
        self.addCleanup(rp.vc.close)
        self.ticks(20)
        self.core.driver_key = ""
        self.core.board = R.make_jobs(w, self.core.rules, TA.DAY, "", routes=False)
        self.core.board_key = self.core.board_wanted()
        return rp

    def ticks(self, n):
        for _ in range(n):
            self.clock.t += 0.1
            self.rp.tick(self.clock.t)

    def hear(self, text, conf=0.9):
        """The whole way: button down, the phrase, button up -> the answer on the HUD."""
        del self.out[:]
        self.rp.vc.allowed = True
        self.keys.add(TALK)
        self.rp.vc.poll_button(self.clock.t)
        self.assertEqual(self.ls.state, "listening")
        self.keys.clear()
        self.rp.vc.poll_button(self.clock.t)
        if text:
            self.ls.events.put(("heard", conf, text))
        self.ls.state = "ready"
        self.ls.events.put(("done", 30))
        self.ticks(1)
        return self.core.vc_line[1]

    def test_off_by_default_and_nothing_runs(self):
        rp = self.make(rp_vc_on=False)
        self.assertIs(V.defaults({})["rp_vc_on"], False)
        self.assertNotIn(V.key_name(V.DEFAULT_KEY), ("F6", "F7", "F9", "F10"))     # phone, menu, duels
        self.assertEqual((self.ls.started, rp.vc.thread, rp.vc.on), ([], None, False))
        rp.set_setting("rp_vc_on", True)
        self.ticks(5)
        self.assertEqual(len(self.ls.started), 1)
        rp.set_setting("rp_vc_on", False)
        self.ticks(1)
        self.assertEqual(self.ls.state, "off")

    def test_the_button_thread_lives_only_while_needed(self):
        rp = self.make(rp_vc_on=False)
        vc = rp.vc
        vc.threads = True
        self.ticks(1)
        self.assertIsNone(vc.thread)
        rp.set_setting("rp_vc_on", True)
        self.ticks(1)
        self.assertIsNotNone(vc.thread)
        vc.allowed = True
        self.keys.add(TALK)
        self.assertTrue(wait_for(lambda: self.ls.state == "listening", 3))
        self.keys.clear()
        self.assertTrue(wait_for(lambda: self.ls.state == "thinking", 3))
        rp.set_setting("rp_vc_on", False)
        self.ticks(1)
        self.assertTrue(wait_for(lambda: vc.thread is None, 3))

    def test_one_start_with_the_villages(self):
        self.make()
        self.assertEqual(len(self.ls.started), 1)
        lang, phrases, leads, vill = self.ls.started[0]
        self.assertEqual(lang, "en")
        self.assertIn("nearest fuel", phrases)
        self.assertTrue(vill)
        self.rp.set_setting("rp_vc_lang", "es")
        self.ticks(1)
        self.assertEqual((self.ls.started[-1][0], self.ls.started[-1][2]), ("es", list(V.LEADS["es"])))

    def test_every_phrase_has_an_answer(self):
        for lang in V.PHRASES:
            self.make(rp_vc_lang=lang)
            seen = {}
            for cmd, ps in V.PHRASES[lang].items():
                for p in ps:
                    self.assertEqual(seen.setdefault(V._norm(p), cmd), cmd, p)          # one phrase, one meaning
                    text = self.hear(p)
                    self.assertNotIn("Pardon", text, p)
                    self.assertTrue(text)

    def test_new_job_accept_cancel(self):
        self.make()
        a = self.hear("new job")
        b = self.hear("new job")
        self.assertNotEqual(a, b)                                          # the next one
        self.assertIn("Say accept", b)
        job = self.rp.vc.offer[0]
        self.assertIn("Job accepted", self.hear("accept"))
        self.assertEqual(self.core.job["id"], job["id"])
        self.assertEqual(self.hear("taxi"), "Finish or cancel your job first.")
        self.assertEqual(self.hear("cancel"), "Cancel the job? Say yes or no.")
        self.assertIsNotNone(self.core.run)
        self.assertEqual(self.hear("no"), "OK, it stays.")
        self.assertEqual(self.hear("yes"), "There is no question open.")
        self.assertIsNotNone(self.core.run)
        self.hear("cancel")
        self.assertEqual(self.hear("yes"), "Job cancelled.")
        self.assertIsNone(self.core.run)
        self.assertEqual(self.hear("accept"), "Say new job first.")

    def test_an_old_question_is_not_answered(self):
        self.make()
        self.hear("delivery")
        self.assertEqual(self.rp.vc.offer[0]["kind"], "delivery")
        self.hear("accept")
        self.hear("cancel")
        self.clock.t += V.ASK_S + 1
        self.assertEqual(self.hear("yes"), "There is no question open.")
        self.assertIsNotNone(self.core.run)

    def test_a_place_goes_before_the_job_and_back(self):
        self.make()
        name = next(n for n, rows in self.rp.vc._vill.values() if rows)
        self.hear("new job")
        self.hear("accept")
        self.assertEqual(self.core.target()["kind"], "job")
        self.assertIn("Your job waits", self.hear("take me to " + name))
        self.assertEqual(self.core.target()["kind"], "gps")
        self.assertIn("You are going to", self.hear("where am I going"))
        self.assertEqual(self.hear("cancel"), "Route cleared.")
        self.assertEqual(self.core.target()["kind"], "job")
        self.assertIn("Your job waits", self.hear("nearest fuel"))
        self.core.set_gps({"name": "x", "x": 0, "z": 0})                   # a place picked in F7 is as before
        self.assertEqual(self.core.target()["kind"], "job")

    def test_a_job_taken_in_the_menu(self):
        """An offer or a place from before it must not get in its way."""
        self.make()
        self.hear("new job")
        first = self.rp.vc.offer[0]["id"]
        self.assertTrue(self.core.accept(first, self.clock.t)[0])
        self.assertEqual(self.hear("cancel"), "Cancel the job? Say yes or no.")
        self.hear("no")
        self.assertIn("Your job waits", self.hear("nearest fuel"))
        self.assertEqual(self.core.target()["kind"], "gps")
        self.core.cancel_job(self.clock.t)
        self.assertEqual(self.core.target()["kind"], "gps")
        other = next(j["id"] for j in self.core.board if j["id"] != first and j["kind"] in ("taxi", "delivery")
                     and R.job_open(j, self.clock.t, self.core.rules))
        self.assertTrue(self.core.accept(other, self.clock.t)[0])
        self.assertEqual(self.core.target()["kind"], "job")                # its own route, not the old petrol station
        self.assertEqual(self.hear("cancel"), "Cancel the job? Say yes or no.")

    def test_where_in_spanish(self):
        self.make()
        self.hear("nearest fuel")
        self.core.prog = {"dist_left": 3100.0}
        en, es = self.rp.vc.do_where(self.clock.t)
        self.assertIn(". About 3 kilometres to go.", en)
        self.assertIn(", a unos 3 kil\u00f3metros.", es)

    def test_the_gps_never_stays_quiet(self):
        self.make()
        vc, holds = self.rp.vc, []
        self.rp.voice.hold = holds.append

        def press():
            self.ls.state = "ready"
            vc.allowed = True
            self.keys.add(TALK)
            vc.poll_button(self.clock.t)
            self.assertIs(holds[-1], True)
        press()
        self.rp.set_setting("rp_vc_lang", "es")                            # the recogniser restarts in mid press
        self.ticks(2)
        self.assertIs(holds[-1], False)
        self.keys.clear()
        vc.poll_button(self.clock.t)
        press()                                                            # Windows never answers
        self.ticks(1)
        self.assertIs(holds[-1], True)
        vc.down_at -= vc.STUCK_S + 1
        self.ticks(1)
        self.assertEqual((holds[-1], self.ls.state), (False, "failed"))
        self.keys.clear()
        vc.poll_button(self.clock.t)
        press()                                                            # switched off in mid press, the thread late
        self.rp.set_setting("rp_vc_on", False)
        self.ticks(1)
        vc.holding = True
        holds.append(True)
        self.ticks(1)
        self.assertIs(holds[-1], False)

    def test_a_new_map_loads_its_villages(self):
        self.make()
        n = len(self.ls.started)
        self.rp.vc._world = None
        self.ticks(200)
        self.assertEqual(len(self.ls.started), n + 1)

    def test_a_broken_answer_box_leaves_the_hud(self):
        V.draw_hud(object(), ("ok", "x", 1), 0)

    def test_a_village_off_the_known_roads(self):
        self.make()
        name = next(n for n, _rows in self.rp.vc._vill.values())
        self.rp.vc.places["take me to " + V._norm(name)] = (name, [])
        self.assertEqual(self.hear("take me to " + name), f"No route to {name}: nobody has driven there in the game yet.")
        self.assertIsNone(self.core.gps)

    def test_money(self):
        self.make()
        self.core.money = None
        self.assertIn("Sign in", self.hear("how much money do I have"))
        self.core.money = 12450
        self.assertEqual(self.hear("how much money do I have"), "You have 12,450 euros.")
        self.assertEqual(self.out[-1][2:4], ("You have 12,450 euros.", "Tienes 12.450 euros."))

    def test_the_app_never_fills_the_tank(self):
        self.make()
        litres = self.core.tank.litres
        self.assertIn("in the game", self.hear("fill the tank"))
        self.assertLessEqual(self.core.tank.litres, litres)
        self.assertEqual(self.core.refuels, [])

    def test_unsure_unknown_silent_and_no_microphone(self):
        self.make()
        for text, conf in (("taxi", 0.3), ("accept", 0.55), ("something else", 0.9), (None, 0)):
            self.assertEqual(self.hear(text, conf), "Pardon? Say it again.")
        self.ls.events.put(("nomic",))
        self.ticks(1)
        self.assertIn("No microphone", self.core.vc_line[1])
        self.rp.vc.got, self.rp.vc.held_s = False, 0.2                     # a tap: the microphone is not blamed
        self.ls.events.put(("done", 0))
        self.ticks(1)
        self.assertEqual(self.core.vc_line[1], "Pardon? Say it again.")
        self.rp.vc.got, self.rp.vc.held_s = False, 2.0
        self.ls.events.put(("done", 0))
        self.ticks(1)
        self.assertIn("gives no sound", self.core.vc_line[1])

    def test_one_answer_spoken_also_with_the_rest_off(self):
        self.make(rp_voice=False)
        self.hear("nearest fuel")
        self.assertEqual([ev[1] for ev in self.out], ["answer"])
        self.rp.voice.enabled = True
        self.hear("nearest fuel")
        self.assertEqual([ev[1] for ev in self.out], ["answer"])           # not "Route to ..." a second time

    def test_what_you_say_is_kept_nowhere(self):
        said_, real = [], ed._say
        ed._say = lambda *a, **k: said_.append(" ".join(map(str, a)))
        self.addCleanup(setattr, ed, "_say", real)
        self.make()
        self.hear("how much money do I have")
        self.hear("something private", 0.9)
        self.assertNotIn("private", " ".join(said_))
        self.assertNotIn("private", json.dumps(self.rp.c, default=str))


class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = TA.tk_root()
        except Exception as e:
            raise unittest.SkipTest(f"no Tk: {e}")

    def test_the_page_fits_in_both_languages(self):
        import evo_i18n_es
        self.addCleanup(setattr, I, "LANG", "en")
        saved = (dict(ed.MENU_SCREENS), dict(ed.MENU_ART))
        for lang in ("en", "es"):
            for screen in ((1280, 720), (1920, 1080)):
                I.load(evo_i18n_es.TABLE)
                I.LANG = lang
                clock = TA.Clock()
                mode, mnet = TA.demo_menu(self.root, clock)
                mode.ui.close()
                mode.ui = ed.MenuUI(mode, self.root, screen=screen)
                mode.ui._build()
                rp = TA.rp_mode(mode, mnet, clock)
                rp.vc = V.Control(rp, listener=FakeListener(), threads=False,
                                  button=V.Button("k:117", lambda vk: False, FakeJoys()))
                sp = V.Speaker(rp.c)
                sp._put = lambda ev: None
                sp.voices = [("en-US", "Microsoft Zira Desktop"), ("es-ES", "Microsoft Helena Desktop"), ("en-GB", "Zed")]
                rp.vc.sp = sp
                rp.c["rp_voice_gps"] = "Microsoft Helena Desktop with a very long name indeed"
                for st in ("off", "ready", "listening", "failed", "norec", "learn"):
                    rp.c["rp_vc_on"] = st != "off"
                    rp.vc.listener.state = st
                    rp.vc.listener.have = ["en-US", "es-ES"]
                    if st == "learn":
                        rp.vc.button.learn(clock.t)
                    mode.go("rp_voice")
                    mode.ui.render()
                    cv, ui = mode.ui.cv, mode.ui
                    S = ui.S
                    texts, boxes = [], []
                    for i in cv.find_all():
                        b = cv.bbox(i)
                        if not b or b[0] < (ed.MENU_RAIL + 20) * S or b[1] < (ui.CY - 1) * S:
                            continue
                        self.assertLessEqual(b[2], (ui.CX + ui.CW + 2) * S, (lang, st))
                        self.assertLessEqual(b[3], (ui.CY + 602) * S, (lang, st, cv.itemcget(i, "text") if cv.type(i) == "text" else ""))
                        if cv.type(i) == "text" and cv.itemcget(i, "text").strip():
                            texts.append(cv.itemcget(i, "text"))
                            boxes.append((b, texts[-1]))
                    self.assertFalse([t for t in texts if "could not be drawn" in t], (lang, st))
                    self.assertIn("LA APP HABLA" if lang == "es" else "SPEAKING", texts)
                    self.assertFalse([t for t in texts if t.endswith("\u2026") and "very long" not in t and "Helena" not in t
                                      and t not in ("Listening\u2026", "Escuchando\u2026")], (lang, st))         # nothing cut
                    for n, (a, ta) in enumerate(boxes):
                        for b, tb in boxes[n + 1:]:
                            over = min(a[2], b[2]) - max(a[0], b[0]) > 2 * S and min(a[3], b[3]) - max(a[1], b[1]) > 4 * S
                            self.assertFalse(over, (lang, st, screen, ta, tb))
                    mode.nav.screen = "home"
                mode.go("rp_settings")
                mode.ui.render()
                self.assertFalse([1 for i in mode.ui.cv.find_all() if mode.ui.cv.type(i) == "text"
                                  and "could not be drawn" in mode.ui.cv.itemcget(i, "text")])
                mode.ui.close()
        ed.MENU_SCREENS.clear()
        ed.MENU_SCREENS.update(saved[0])
        ed.MENU_ART.clear()
        ed.MENU_ART.update(saved[1])

    def test_the_answer_on_the_minimap(self):
        core, _, clock = TA.make_core()
        core.feed(TA.sample(clock.t, 10.0, 0.0, 20.0), True)
        longest = max((v for v in V.ES.values() if "{" in v), key=len)
        for size in ("S", "M", "L"):
            hud = A.RPHud(self.root, core, TA.cfg(rp_map_size=size), ed, None, screen=(1280, 720))
            try:
                core.vc_line = ("ok", longest, clock.t + 5)
                hud.render(clock.t)
                M = hud.lay["M"]
                hit = [hud.mv.bbox(i) for i in hud.mv.find_all() if hud.mv.type(i) == "text" and hud.mv.itemcget(i, "text")
                       and hud.mv.itemcget(i, "text").rstrip("\u2026") in longest and len(hud.mv.itemcget(i, "text")) > 5]
                self.assertGreater(len(hit), 1)
                for b in hit:
                    self.assertTrue(b[0] >= 0 and b[2] <= M and b[3] <= M, (size, b, M))
                core.vc_line = None
                hud.render(clock.t)
            finally:
                hud.destroy()

    def test_garage_and_map_open_the_menu_only_when_parked(self):
        clock = TA.Clock()
        mode, mnet = TA.demo_menu(self.root, clock)
        opened = []
        mode.state, mode.open_menu = "closed", lambda: (opened.append(1), setattr(mode, "state", "menu"))
        rp = TA.rp_mode(mode, mnet, clock)
        vc = V.Control(rp, listener=FakeListener(), threads=False, button=V.Button("k:117", lambda vk: False, FakeJoys()))
        rp.core.live, rp.core.sample = True, TA.sample(clock.t, 0, 0, 60.0)
        self.assertEqual(vc.do_garage(clock.t)[0], "Stop the car first.")
        self.assertEqual(opened, [])
        rp.core.sample = TA.sample(clock.t, 0, 0, 0.0)
        self.assertEqual(vc.do_garage(clock.t)[0], "Your garage.")
        self.assertEqual((opened, mode.nav.screen), ([1], "garage"))
        vc.do_map(clock.t)
        self.assertEqual(mode.nav.screen, "rp_map")
        mode.ui.close()


class WordsTest(unittest.TestCase):
    def test_every_text_has_spanish(self):
        with open(os.path.join(HERE, "evo_voice.py"), encoding="utf-8") as fh:
            src = fh.read()
        src = re.sub(r'"\s*\n\s*"', "", src)                               # joined strings
        used = set(re.findall(r'\b[TL]\("((?:[^"\\]|\\.)+)"', src)) | set(re.findall(r'else "([A-Z][^"]+\{0\}[^"]*)"', src))
        self.assertGreater(len(used), 50)
        self.assertEqual({u for u in used if u not in V.ES}, set())
        ph = re.compile(r"\{\d+\}")
        for en, es in V.ES.items():
            self.assertEqual(sorted(ph.findall(en)), sorted(ph.findall(es)), en)

    def test_settings(self):
        for k, v in V.defaults({}).items():
            self.assertTrue(A.set_ok(k, v), k)
        self.assertFalse(A.set_ok("rp_vol_gps", 55))
        self.assertFalse(A.set_ok("rp_voice_gps", "a\nb"))
        self.assertTrue(A.set_ok("rp_voice", True))


if __name__ == "__main__":
    unittest.main()
