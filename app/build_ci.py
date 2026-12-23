"""The build that GitHub Actions runs (see .github/workflows/build-app.yml). Works on any Windows PC too.

  python app/build_ci.py exe             app/pyi/dist/ChilledDVS-EVO.exe from career/*.py
  python app/build_ci.py zip SIGNED.exe  app/out/ChilledDVS-EVO-v<version>.zip with that exe + the map files

The relay address and key are not in this repo: the build takes them from the environment (EVO_RELAY_URL,
EVO_RELAY_KEY). The key is in every download, so it only keeps random bots out; it is no password.
Without them the exe builds, but it stops with "no built-in settings" (fine for testing a pull request)."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile

import build_app74 as B

HERE = os.path.dirname(os.path.abspath(__file__))
CAREER = os.path.join(os.path.dirname(HERE), "career")
SRC, PYI, OUT = os.path.join(HERE, "src"), os.path.join(HERE, "pyi"), os.path.join(HERE, "out")
SPEC, EXE = "ChilledDVS-EVO.spec", "ChilledDVS-EVO.exe"
INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName', 'ChilledDVS'), StringStruct('FileDescription', 'ChilledDVS EVO'),
    StringStruct('FileVersion', '{s}'), StringStruct('InternalName', 'ChilledDVS-EVO'),
    StringStruct('LegalCopyright', 'GPL-3.0'), StringStruct('OriginalFilename', '{exe}'),
    StringStruct('ProductName', 'ChilledDVS EVO'), StringStruct('ProductVersion', '{s}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"""


def version():
    with open(os.path.join(CAREER, "evo_drift.py"), encoding="utf-8") as f:
        return re.search(r'(?m)^APP_VERSION = "(\d+(?:\.\d+){1,3})"', f.read()).group(1)


def exe():
    v = version()
    for d in (SRC, PYI):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    for f in B.SOURCES:
        shutil.copyfile(os.path.join(CAREER, f), os.path.join(SRC, f))
    url, key = os.environ.get("EVO_RELAY_URL", ""), os.environ.get("EVO_RELAY_KEY", "")
    if bool(url) != bool(key):
        sys.exit("set both EVO_RELAY_URL and EVO_RELAY_KEY, or neither")
    with open(os.path.join(SRC, B.BUILTIN), "w", encoding="utf-8") as f:
        f.write("SETTINGS = " + repr({"relay_url": url, "relay_secret": key} if url else {}) + "\n")
    print("built-in settings:", "yes" if url else "NO (test build)")
    shutil.copyfile(os.path.join(HERE, "evo.ico"), os.path.join(PYI, "evo.ico"))
    nums = tuple((list(map(int, v.split("."))) + [0, 0, 0])[:4])
    with open(os.path.join(PYI, "version_info.txt"), "w", encoding="utf-8") as f:
        f.write(INFO.format(v=nums, s=v, exe=EXE))
    with open(os.path.join(HERE, SPEC), encoding="utf-8") as f:
        spec = f.read()
    assert spec.count("    icon='evo.ico',") == 1
    with open(os.path.join(PYI, SPEC), "w", encoding="utf-8") as f:
        f.write(spec.replace("    icon='evo.ico',", "    icon='evo.ico',\n    version='version_info.txt',"))
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", "dist", "--workpath", "work",
                    SPEC], cwd=PYI, check=True)
    print("version", v, "exe", os.path.getsize(os.path.join(PYI, "dist", EXE)))


def pack(path):
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, f"ChilledDVS-EVO-v{version()}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(path, EXE)
        for n in ("eifel_world.json", "eifel_cells.json"):
            z.write(os.path.join(CAREER, n), n)
        z.write(os.path.join(HERE, "READ ME.txt"), "READ ME.txt")
    with open(out, "rb") as f:
        print(os.path.basename(out), "sha256", hashlib.sha256(f.read()).hexdigest())


if __name__ == "__main__":
    if sys.argv[1:] == ["exe"]:
        exe()
    elif len(sys.argv) == 3 and sys.argv[1] == "zip":
        pack(sys.argv[2])
    else:
        sys.exit(__doc__)
