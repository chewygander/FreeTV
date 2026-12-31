import unittest
from freetv_flatpak.recovery import Recovery

class RecoveryTests(unittest.TestCase):
    def test_video_freeze_audio_continues(self):
        r=Recovery();r.begin(0);r.playing(2);r.frame(4)
        self.assertIsNone(r.problem(18,True,True))
        self.assertEqual(r.problem(19,True,True),'Video stopped updating')
        self.assertEqual(r.retry(),1);self.assertFalse(r.software)
        r.begin(20);r.playing(21);r.frame(22)
        self.assertIsNone(r.problem(30,True,True))
    def test_no_first_frame(self):
        r=Recovery();r.begin(0);r.playing(5)
        self.assertEqual(r.problem(20,True,True),'Video stopped updating')
        self.assertIsNone(r.problem(100,False,True))
    def test_pause_and_buffering(self):
        r=Recovery();r.begin(0);r.playing(2);r.frame(3)
        self.assertIsNone(r.problem(100,True,True,paused=True))
        r.buffering(True,4)
        self.assertIsNone(r.problem(25,True,False))
        self.assertEqual(r.problem(39,True,False),'Buffering timed out')
        r.buffering(False,40);r.playing(41)
        self.assertIsNone(r.problem(50,True,True))
    def test_start_timeout_and_retry_budget(self):
        r=Recovery();r.begin(1)
        self.assertIsNone(r.problem(40,True,False))
        self.assertEqual(r.problem(41,True,False),'Connection timed out')
        self.assertEqual([r.retry(),r.retry(),r.retry()],[1,2,None])
    def test_recovery_budget_resets_only_after_stable_playback(self):
        r=Recovery();r.retry();r.begin(0);r.playing(1);r.frame(55)
        self.assertIsNone(r.problem(60,True,True));self.assertEqual(r.retries,1)
        self.assertIsNone(r.problem(61,True,True));self.assertEqual(r.retries,0)
        self.assertFalse(r.software)
