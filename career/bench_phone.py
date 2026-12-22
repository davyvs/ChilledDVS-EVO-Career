"""bench_phone.py: what the phone costs, in ms of CPU. Idle priority, about 20 s, its window sits far off the screen. The
made-up world and career of the tests; no game, no network. The game's own FPS can only be seen in the game."""
import ctypes
import time

import evo_cards
import evo_pad
import evo_phone as P
import test_evo_fix61_app as F
import test_phone as TP
from test_evo_fix61_app import ed


def each(fn, n):
    """(average ms, worst ms) of n calls."""
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t) * 1000.0)
    return sum(ts) / n, max(ts)


def show(name, r):
    print(f"{name:<52} {r[0]:8.4f} ms   worst {r[1]:8.3f} ms", flush=True)


def main():
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x40)
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    for sw, sh in ((1280, 720), (1920, 1080)):
        ph, clock, _ = TP.rig()
        ph.ui = ui = P.PhoneUI(ph, root, (sw, sh))
        core = ph.core
        core.board = P.R.make_jobs(core.world, core.rules, "2026-12-22", "de30", routes=False)
        core.board_key = core.board_wanted()
        ui._build()
        ui.win.geometry = lambda g=None, _o=ui.win.geometry: _o(g.split("+")[0] + "+-9000+-9000") if g else _o()
        print(f"-- {sw}x{sh}")

        def tick():
            clock.t += 0.02
            ph.tick(clock(), 60.0)
        show("closed: one tick (50 a second)", each(tick, 3000))
        ph.show("pad")
        root.update()
        n = ui.draws
        r = each(tick, 1500)
        show("open, nothing changes: one tick", r)
        print(f"   redraws in those 30 s of phone time: {ui.draws - n}")
        for page in ("home", "jobs", "settings", "bank"):
            ph.stack = ["home"] if page == "home" else ["home", page]

            def redraw():
                ph.seen = None
                ph.redraw()
                root.update()
            show(f"redraw {page}, Windows painting included", each(redraw, 60))
        ph.hide()
        ui.win.destroy()
    hb = ed.HudBar(root, {}, screen=(1920, 1080), click_through=False)
    hb.win.withdraw()
    pills = TP.CardsTest.PILLS
    st = P.clean({"layouts": {"all": {"cards": {"main": [0.2, 0.8, 1.2]}}}})
    with F.hidden():
        cards = evo_cards.Cards(ed, {}, st, lambda: None, root)
        cards.apply()
        cards.take(hb, pills)
        show("a moved HUD card, nothing changed", each(lambda: cards.take(hb, pills), 2000))
        n = [0]

        def changed():
            n[0] += 1
            cards.take(hb, [("main", [("t", str(n[0]), "num", 16, "#fff")])])
        show("a moved HUD card, new text", each(changed, 200))
        cards.close()
    pads = evo_pad.Pads()
    pads.poll(0.0)
    show("wheel/pad: one look (33 a second while open)", each(lambda: pads.poll(1.0), 300))
    show("wheel/pad: look for new ones (every 4 s)", each(lambda: (setattr(pads, "_scan", None), pads.poll(0.0)), 10))
    print("pads here:", len(pads._xs), "XInput,", len(pads._js), "joystick")
    root.destroy()


if __name__ == "__main__":
    main()
