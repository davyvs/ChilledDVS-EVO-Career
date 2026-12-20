import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evo_career as ec
SID, OTHER = "76561190000000001", "76561190000000002"
def ts(s):
    return time.mktime(time.strptime("2026-12-20 " + s, "%Y-%m-%d %H:%M:%S"))
LOG = (
    f"[2026-12-20 10:00:00.100] [gameplay] [info] {SID} connected (true) on car ks_bmw_m2_coupe, with new carId aa11-bb22\n"
    f"[2026-12-20 10:00:00.200] [server] [info] Car [aa11-bb22] #0 for driver Test Driver [{SID}]\n"
    f"[2026-12-20 10:30:00.000] [server] [info] [C:5|G:0] [ServerVehicleSystem][aa11-bb22] Destroying Car(0) By ConnectionID (Test Driver\t{SID})\r\n"
    f"[2026-12-20 10:45:00.000] [server] [info] [C:5|G:0] [ServerVehicleSystem][cc33] Destroying Car(0) By ID (Test Driver\t{SID})\n"
    f"[2026-12-20 11:00:00.000] [gameplay] [info] {SID} connected (true) on car ks_ferrari_f40_lm, with new carId cc33-dd44\n"
)
class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fd, cls.path = tempfile.mkstemp(suffix=".log"); os.close(fd)
        with open(cls.path, "w", encoding="utf-8", newline="") as f:
            f.write(LOG)
        ec._RP_NORDS.update(key=None, at=0.0, events={})
    @classmethod
    def tearDownClass(cls):
        os.remove(cls.path)
    def on(self, t, sid=SID):
        ec._RP_NORDS.update(key=None, at=0.0, events={})
        return ec.rp_on_nords(sid, ts(t), path=self.path)
    def test_inside_and_slack(self):
        self.assertTrue(self.on("10:20:00"))
        self.assertTrue(self.on("09:55:30"))      # 4.5 min before the join: slack
        self.assertFalse(self.on("09:54:00"))
        self.assertTrue(self.on("10:34:00"))      # 4 min after the leave: slack
        self.assertFalse(self.on("10:40:00"))     # between sessions ("By ID" is no leave and no join)
    def test_open_session(self):
        self.assertTrue(self.on("11:30:00"))
        self.assertTrue(self.on("23:59:00"))
    def test_other_driver_and_no_log(self):
        self.assertFalse(self.on("10:20:00", OTHER))
        self.assertIsNone(ec.rp_on_nords(SID, ts("10:20:00"), path=self.path + ".missing"))
    def test_gate_in_rp_action(self):
        import inspect
        src = inspect.getsource(ec.rp_action)
        # 2026-12-20 (6.1 r3, D8e): a job claim is judged where its drive ended (the website's stamp, bounded); every
        # other kind at processing time (base["t"]), as in the hotfix. test_evo_fix61_engine drives both on a log.
        self.assertIn("t_on = base[\"t\"]", src)
        self.assertIn("rp_on_nords(sid, t_on) is False", src)
if __name__ == "__main__":
    unittest.main(verbosity=1)
