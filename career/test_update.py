import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from unittest import mock

import evo_update as U


def make_zip(extra=(), exe=b"MZnew"):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in U.FILES:
            z.writestr(n, exe if n == U.EXE else "new " + n)
        for n in extra:
            z.writestr(n, "x")
    return b.getvalue()


def info(z, **ch):
    return dict({"version": "9.0", "zip": "ChilledDVS-EVO-v9.0.zip", "size": len(z), "sha256": hashlib.sha256(z).hexdigest(),
                 "news": [["Hi", "Hola"]]}, **ch)


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.d, self.home = tempfile.mkdtemp(), tempfile.mkdtemp()
        for n in U.FILES[:3]:
            self.put("My App.exe" if n == U.EXE else n, "old " + n)
        self.z = make_zip()

    def put(self, n, t):
        with open(os.path.join(self.d, n), "w") as f:
            f.write(t)

    def get(self, n):
        with open(os.path.join(self.d, n)) as f:
            return f.read()

    def up(self, z=None, doc=None):
        z = self.z if z is None else z
        doc = info(z) if doc is None else doc
        p = mock.patch.object(U, "fetch", lambda url, ua, timeout=20: io.BytesIO(json.dumps(doc).encode() if "latest.json" in url else z))
        p.start()
        self.addCleanup(p.stop)
        u = U.Updater("7.3", self.home, "t", self.d, "My App.exe", True)
        u.check()
        return u

    def same(self):
        self.assertEqual(sorted(os.listdir(self.d)), sorted(["My App.exe", "eifel_world.json", "eifel_cells.json"]))
        self.assertEqual(self.get("My App.exe"), "old " + U.EXE)

    def test_the_whole_way_and_the_name_of_the_exe_stays(self):
        u = self.up()
        self.assertEqual((u.state, u.info["news"]), ("found", [("Hi", "Hola")]))
        u.state = "loading"
        u.load()
        self.assertEqual((u.state, u.pct, self.get("My App.exe")), ("ready", 100, "old " + U.EXE))
        self.assertTrue(u.apply())
        self.assertEqual((self.get("My App.exe"), self.get("My App.exe.old")), ("MZnew", "old " + U.EXE))
        n = U.Updater("9.0", self.home, "t", self.d, "My App.exe", True)
        self.assertEqual((n.just_updated(), n.just_updated()), (True, False))
        self.assertTrue(U.clean(self.d, "My App.exe"))
        self.assertEqual(sorted(os.listdir(self.d)), sorted(["My App.exe"] + list(U.FILES[1:])))
        self.assertEqual(os.listdir(self.home), [])

    def test_the_same_or_an_older_version_is_no_update(self):
        for v in ("7.3", "7.3.0", "7.2.9"):
            self.assertEqual(self.up(doc=info(self.z, version=v, zip=f"ChilledDVS-EVO-v{v}.zip")).state, "idle", v)
        self.assertTrue(U.newer("7.3.1", "7.3") and U.newer("7.10", "7.9"))

    def test_a_wrong_download_changes_nothing(self):
        for z, doc in ((self.z, info(self.z, sha256="0" * 64)), (self.z, info(self.z, size=len(self.z) + 1)), (self.z, info(self.z, size=9)),
                       (make_zip(["..\\evil.exe"]), None), (make_zip(exe=b"<html>"), None)):
            u = self.up(z, doc)
            u.state = "loading"
            u.load()
            self.assertEqual(u.state, "failed")
            self.same()

    def test_a_locked_file_puts_everything_back(self):
        u = self.up()
        u.state = "loading"
        u.load()
        real = os.rename

        def rename(a, b):
            if a.endswith("eifel_cells.json.new"):
                raise PermissionError(13, "locked")
            real(a, b)
        with mock.patch.object(U.os, "rename", rename):
            self.assertFalse(u.apply())
        self.assertEqual(u.state, "failed")
        self.same()

    def test_only_a_clean_latest_file_counts(self):
        good = info(self.z)
        U.read_info(json.dumps(good).encode())
        for ch in ({"version": "9.0;x"}, {"zip": "../a.zip"}, {"sha256": "A" * 64}, {"size": True}, {"size": U.MAX_ZIP + 1}):
            with self.assertRaises(ValueError):
                U.read_info(json.dumps(dict(good, **ch)).encode())

    def test_only_our_own_host(self):
        r = mock.Mock()
        r.geturl.return_value = "https://example.com/a.zip"
        with mock.patch.object(U.urllib.request, "urlopen", return_value=r), self.assertRaises(ValueError):
            U.fetch(U.BASE + "a.zip", "t")


if __name__ == "__main__":
    unittest.main()
