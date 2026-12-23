"""EVO app 7.4 build (2026-12-20 (6.2)): the 6.1 build (release61/app/build_app61.py) for 6.2. Copies the reviewed
stage62 sources into src\\ (evo_drift.py, evo_rp.py, evo_rp_app.py, evo_world.py and the new evo_menu2.py), builds
ChilledDVS-EVO.exe with PyInstaller at IDLE priority (only while nobody is on EVO or the AC servers), smoke-tests the
exe (the roleplay demo, a few seconds, nothing sent) and writes ChilledDVS-EVO-v7.4.zip (exe + eifel_world.json +
eifel_cells.json + READ ME.txt, NO config.json) into the home downloads folder.
The built-in relay settings (src\\evo_app_builtin.py) are taken the way 6.1 took them: 6.1's file (itself 6.0's),
copied byte for byte. This script never opens or prints it. Prints names, sizes and sha256 only.

  python -I build_app74.py            the build (refuses while players are online)
  python -I build_app74.py --check    no build, nothing written: sources, versions, the spec, READ ME, the world
                                      files and the zip's file list
  --stage DIR / --out ZIP             other folders (tests)
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import re
import sys
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STAGE = os.path.join(ROOT, "career")
SRC, PYI = os.path.join(HERE, "src"), os.path.join(HERE, "pyi")
SPEC = "ChilledDVS-EVO.spec"
EXE = os.path.join(PYI, "dist", "ChilledDVS-EVO.exe")
OUT = os.path.join(os.environ.get("EVO_APP_OUT", os.path.join(HERE, "out")), "ChilledDVS-EVO-v7.4.zip")
SOURCES = ['evo_abuse.py', 'evo_appstart.py', 'evo_cards.py', 'evo_condition.py', 'evo_customers.py', 'evo_drift.py', 'evo_groups.py', 'evo_groups_app.py', 'evo_i18n.py', 'evo_i18n_es.py', 'evo_mapedit.py', 'evo_menu2.py', 'evo_missions.py', 'evo_nav.py', 'evo_nav_data.py', 'evo_newjobs.py', 'evo_pad.py', 'evo_passengers.py', 'evo_phone.py', 'evo_property.py', 'evo_report.py', 'evo_ring.py', 'evo_ring_app.py', 'evo_routes.py', 'evo_rp.py', 'evo_rp_app.py', 'evo_social.py', 'evo_social_app.py', 'evo_speedrules.py', 'evo_stars.py', 'evo_stars_app.py', 'evo_stops.py', 'evo_stops_app.py', 'evo_story.py', 'evo_traps.py', 'evo_update.py', 'evo_voice.py', 'evo_where.py', 'evo_window.py', 'evo_world.py']
VERSIONS = {"evo_drift.py": 'APP_VERSION = "7.4"', "evo_rp_app.py": 'RP_VERSION = "7.4"', "evo_menu2.py": 'VERSION = "7.4"'}
BUILTIN = "evo_app_builtin.py"
BUILTIN_FROM = os.path.join(SRC, BUILTIN)
HIDDEN = ('evo_abuse', 'evo_appstart', 'evo_cards', 'evo_condition', 'evo_customers', 'evo_groups', 'evo_groups_app', 'evo_i18n', 'evo_i18n_es', 'evo_mapedit', 'evo_menu2', 'evo_missions', 'evo_nav', 'evo_nav_data', 'evo_newjobs', 'evo_pad', 'evo_passengers', 'evo_phone', 'evo_property', 'evo_report', 'evo_ring', 'evo_ring_app', 'evo_routes', 'evo_rp', 'evo_rp_app', 'evo_social', 'evo_social_app', 'evo_speedrules', 'evo_stars', 'evo_stars_app', 'evo_stops', 'evo_stops_app', 'evo_story', 'evo_traps', 'evo_update', 'evo_voice', 'evo_where', 'evo_window', 'evo_world', 'evo_app_builtin')
ZIP_NAMES = ("ChilledDVS-EVO.exe", "eifel_world.json", "eifel_cells.json", "READ ME.txt")
WORLD_SHA = "701097C8E60D"
IDLE = 0x00000040


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


def text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def players_online():
    """EVO + the 30 AC servers (a build stutters the server PC); no answer = do not guess: refuse."""
    try:
        with urllib.request.urlopen("http://localhost:8080/api/evo-status", timeout=10) as r:
            n = int(json.load(r).get("clients") or 0)
        with urllib.request.urlopen("http://localhost:8080/api/status", timeout=10) as r:
            for e in json.load(r).values():
                if isinstance(e, dict):
                    c = e.get("clients", 0)
                    n += len(c) if isinstance(c, list) else int(c or 0)
        return n
    except Exception as e:
        sys.exit(f"player check failed ({type(e).__name__}): nothing built")


def check(stage, out, readme=None, spec=None, builtin_from=BUILTIN_FROM):
    """Everything a build needs, read only. -> problems (empty = ready)"""
    readme = readme or os.path.join(HERE, "READ ME.txt")
    spec = spec or os.path.join(PYI, SPEC)
    bad = []
    for f in SOURCES:
        p = os.path.join(stage, f)
        if not os.path.isfile(p):
            bad.append(f"career/{f} missing")
            continue
        try:
            compile(text(p), f, "exec")
        except (SyntaxError, UnicodeDecodeError, ValueError):
            bad.append(f"career/{f} does not compile")
            continue
        if f in VERSIONS and VERSIONS[f] not in text(p):
            bad.append(f"career/{f} is not 6.2 ({VERSIONS[f]})")
    for f in SOURCES:                      # 7.2: a module of ours that is imported but not in the list = a broken exe
        if os.path.isfile(os.path.join(stage, f)):
            for h in set(re.findall(r"^\s*(?:import|from) (evo_\w+)", text(os.path.join(stage, f)), re.M)):
                if h + ".py" not in SOURCES + [BUILTIN] and os.path.isfile(os.path.join(stage, h + ".py")):
                    bad.append(f"{f} imports {h}: not in SOURCES")
    drift = os.path.join(stage, "evo_drift.py")
    if os.path.isfile(drift) and "evo_menu2" not in text(drift):
        bad.append("career/evo_drift.py does not use evo_menu2 yet")
    if not os.path.isfile(spec):
        bad.append(f"pyi/{SPEC} missing")
    else:
        s = text(spec)
        for h in HIDDEN:
            if f"'{h}'" not in s:
                bad.append(f"pyi/{SPEC}: hiddenimports lack {h}")
    if not os.path.isfile(readme):
        bad.append("READ ME.txt missing")
    elif "7.4" not in text(readme).splitlines()[0]:
        bad.append("READ ME.txt is not the 6.2 one")
    if not (os.path.isfile(os.path.join(SRC, BUILTIN)) or os.path.isfile(builtin_from)):
        bad.append(f"no {BUILTIN} (6.1's built-in relay settings) to build with")
    world = os.path.join(stage, "eifel_world.json")
    if not os.path.isfile(world) or not sha(world).startswith(WORLD_SHA):
        bad.append(f"career/eifel_world.json is not the live world {WORLD_SHA}")
    if not os.path.isfile(os.path.join(stage, "eifel_cells.json")):
        bad.append("career/eifel_cells.json missing")
    if not os.path.isdir(os.path.dirname(out)):
        bad.append("the downloads folder for the zip is missing")
    if os.path.basename(out) != "ChilledDVS-EVO-v7.4.zip":
        bad.append("the zip must be named ChilledDVS-EVO-v7.4.zip")
    return bad


def zip_files(stage):
    """(path, name in the zip) in the zip's order: no config.json, ever."""
    return [(EXE, "ChilledDVS-EVO.exe"), (os.path.join(stage, "eifel_world.json"), "eifel_world.json"),
            (os.path.join(stage, "eifel_cells.json"), "eifel_cells.json"), (os.path.join(HERE, "READ ME.txt"), "READ ME.txt")]


def build(stage, out):
    n = players_online()
    if n:
        sys.exit(f"{n} player(s) online: no build now (it stutters the server PC)")
    bad = check(stage, out)
    if bad:
        for b in bad:
            print("PROBLEM:", b)
        sys.exit("nothing built")
    os.makedirs(SRC, exist_ok=True)
    for f in SOURCES:
        shutil.copyfile(os.path.join(stage, f), os.path.join(SRC, f))
    if not os.path.isfile(os.path.join(SRC, BUILTIN)):
        shutil.copyfile(BUILTIN_FROM, os.path.join(SRC, BUILTIN))         # bytes only, never read here
    for f in SOURCES:
        print(f"  src {f:16} {sha(os.path.join(SRC, f))[:12]}")
    for d in ("dist", "work"):
        shutil.rmtree(os.path.join(PYI, d), ignore_errors=True)
    t = time.time()
    with open(os.path.join(PYI, "build.log"), "w", encoding="utf-8") as log:
        r = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", "dist",
                            "--workpath", "work", SPEC], cwd=PYI, stdout=log, stderr=subprocess.STDOUT,
                           creationflags=IDLE)
    if r.returncode or not os.path.exists(EXE):
        sys.exit(f"PyInstaller failed ({r.returncode}): see pyi\\build.log")
    print(f"  exe {os.path.getsize(EXE):,} B in {time.time() - t:.0f} s  sha {sha(EXE)[:12]}")
    # smoke: the roleplay demo runs the real modules (world, HUD, minimap) for a few seconds and exits by itself
    home = os.path.join(HERE, "smoke_home")
    os.makedirs(home, exist_ok=True)
    env = dict(os.environ, EVO_APP_HOME=home)
    s = subprocess.run([EXE, "--rp-demo", "--seconds", "6"], cwd=home, env=env, capture_output=True, timeout=120,
                       creationflags=IDLE)
    tail = (s.stdout + s.stderr).decode("utf-8", "replace").strip().splitlines()[-3:]
    print(f"  smoke --rp-demo exit {s.returncode}:", " | ".join(x[:120] for x in tail))
    if s.returncode:
        sys.exit("smoke test failed: no zip written")
    # 7.2: the real start: its window comes up (hidden here), it waits for the game and app.log says no error
    p = subprocess.Popen([EXE], cwd=home, env=dict(env, EVO_WINDOW_HIDDEN="1"), creationflags=IDLE)
    time.sleep(12)
    alive = p.poll() is None
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)      # only the copy started here
    log = text(os.path.join(home, "app.log"))
    print("  smoke start:", "alive" if alive else f"ended {p.returncode}", "|", " | ".join(x[15:120] for x in log.splitlines()[-4:]))
    if not alive or "Waiting for AC EVO" not in log or "window disabled" in log or "[window]" in log:
        sys.exit("the app's window did not start: no zip written")
    tmp = out + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for p, name in zip_files(stage):
            z.write(p, name)
    with zipfile.ZipFile(tmp) as z:
        names = z.namelist()
        if z.testzip() is not None or "config.json" in names or tuple(names) != ZIP_NAMES:
            os.remove(tmp)
            sys.exit("the zip is not as it must be: nothing written")
        for i in z.infolist():
            print(f"  {i.filename:22} {i.file_size:>11,} B")
    os.replace(tmp, out)
    print(os.path.basename(out), f"{os.path.getsize(out):,} B", "sha256", sha(out))


def main(argv=None):
    try:
        sys.stdout.reconfigure(errors="replace")   # the smoke tail may hold the map's (c) line on a cp1252 console
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(description="EVO app 7.4 build")
    ap.add_argument("--check", action="store_true", help="no build, nothing written: say what a build would use")
    ap.add_argument("--stage", default=STAGE)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    if a.check:
        bad = check(a.stage, a.out)
        print("app 7.4 check: sources " + ", ".join(SOURCES))
        print("zip " + os.path.basename(a.out) + ": " + ", ".join(n for _, n in zip_files(a.stage)) + " (no config.json)")
        for b in bad:
            print("PROBLEM:", b)
        print("ready to build" if not bad else f"{len(bad)} problem(s)")
        return 1 if bad else 0
    build(a.stage, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
