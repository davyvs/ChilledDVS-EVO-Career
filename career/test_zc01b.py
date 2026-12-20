"""ZC-01b: the presence gate on EVO 0.10 log lines (joins = "Creating Car", garage swaps, restarts)."""
import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evo_career as ec
SID, OTHER, LONE = "76561190000000001", "76561190000000002", "76561190000000003"
def ts(s):
    return time.mktime(time.strptime("2026-12-20 " + s, "%Y-%m-%d %H:%M:%S"))
def create(hms, sid, name="Test (Driver) x", cid="31883f9h01d2k931-i627d1g7g41645i6", n=2925):
    return (f"[2026-12-20 {hms}.316] [server] [info] [C:{n}|G:0] [ServerVehicleSystem][{cid}] Creating Car ({name}\t{sid})\n"
            f"[2026-12-20 {hms}.316] [server] [info] Car [{cid}] #0 for driver {name} [{sid}]\n")
def destroy(hms, sid, how, name="Test (Driver) x", cid="31883f9h01d2k931-i627d1g7g41645i6", n=2925):
    return (f"[2026-12-20 {hms}.153] [server] [info] [C:{n}|G:0] [ServerVehicleSystem][{cid}] Destroying Car(0) By {how} ({name}\t{sid})\r\n"
            f"[2026-12-20 {hms}.153] [server] [info] [C:{n}|G:0] [RemoteGameMode][{cid}] disconnectCar\n")
def build(hms):
    return f"[2026-12-20 {hms}.600] [others] [info] Build release 0.10.2, version 0.10.2+release.1, revision abc, steam appid 3058630, built on Dec 16 2026 10:00:00\n"
LOG = (
    f"[2026-12-20 09:59:55.000] [network] [info] [ConnectionRequest] Connection with user {SID} was successful\n"
    + create("10:00:00", SID)
    + destroy("10:15:00", SID, "ID") + create("10:15:00", SID)            # garage car swap: same session
    + destroy("10:30:00", SID, "ConnectionID")                              # leave
    + create("11:00:00", SID)                                               # open session ...
    + build("13:00:00")                                                     # ... ended by a server restart
    + f"[2026-12-20 13:20:00.000] [gameplay] [info] chat: {OTHER}: Build release Creating Car (x\t{OTHER})\n"   # chat text: no event
    + destroy("14:30:00", LONE, "ConnectionID", name="Lone")               # a leave whose join is not in the log
    + create("15:00:00", OTHER, name="Other")                              # open at the end of the log
)
class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fd, cls.path = tempfile.mkstemp(suffix=".log"); os.close(fd)
        with open(cls.path, "w", encoding="utf-8", newline="") as f:
            f.write(LOG)
    @classmethod
    def tearDownClass(cls):
        os.remove(cls.path)
    def on(self, t, sid=SID):
        ec._RP_NORDS.update(key=None, at=0.0, events={})
        return ec.rp_on_nords(sid, ts(t), path=self.path)
    def test_events_parsed(self):
        ec._RP_NORDS.update(key=None, at=0.0, events={})
        ev = ec._rp_nords_events(self.path)
        self.assertEqual([k for _, k in sorted(ev[SID])], ["join", "join", "leave", "join"])
        self.assertEqual(len(ev["*"]), 1)                    # the chat line is not a restart
        self.assertEqual([k for _, k in ev[OTHER]], ["join"])  # nor a join
        self.assertEqual([k for _, k in ev[LONE]], ["leave"])
    def test_010_session_and_swap(self):
        self.assertTrue(self.on("10:05:00"))
        self.assertTrue(self.on("10:15:00"))      # during the garage swap
        self.assertTrue(self.on("10:25:00"))
        self.assertTrue(self.on("09:56:00"))      # slack before the join
        self.assertFalse(self.on("09:54:00"))
        self.assertTrue(self.on("10:34:00"))      # slack after the leave
        self.assertFalse(self.on("10:40:00"))     # between sessions
    def test_010_online_now_without_a_leave_yet(self):
        # the bug ZC-01b fixes: a driver still on the server (no leave line yet) was refused
        self.assertTrue(self.on("11:30:00"))
        self.assertTrue(self.on("12:59:00"))
    def test_restart_ends_the_session(self):
        self.assertTrue(self.on("13:04:00"))      # slack after the restart
        self.assertFalse(self.on("13:30:00"))
        self.assertFalse(self.on("23:00:00"))
    def test_leave_without_join_starts_at_the_restart(self):
        self.assertTrue(self.on("14:00:00", LONE))
        self.assertTrue(self.on("13:00:00", LONE))
        self.assertFalse(self.on("12:50:00", LONE))   # before the restart: that session cannot have begun yet
        self.assertFalse(self.on("14:40:00", LONE))
    def test_open_at_the_end(self):
        self.assertTrue(self.on("15:30:00", OTHER))
        self.assertFalse(self.on("13:20:00", OTHER))
    def test_no_log(self):
        self.assertIsNone(ec.rp_on_nords(SID, ts("10:20:00"), path=self.path + ".missing"))
if __name__ == "__main__":
    unittest.main(verbosity=1)
