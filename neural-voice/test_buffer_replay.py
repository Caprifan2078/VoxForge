import unittest
from buffer_replay import replay_startup

class ReplayTests(unittest.TestCase):
    def test_constant_compute(self):
        a=replay_startup([180]*75,400,80,1)
        b=replay_startup([180]*75,400,80,2)
        self.assertEqual((a['startup_ms'],b['startup_ms']),(660,1060))
        self.assertEqual((a['late_hops'],b['late_hops']),(0,0))
    def test_jitter_can_break_one_hop(self):
        times=[100,180,120,320,100]
        a=replay_startup(times,400,80,1)
        b=replay_startup(times,400,80,2)
        self.assertEqual((a['late_hops'],b['late_hops']),(3,0))
        self.assertEqual(a['first_late_hop'],2)
        self.assertEqual(a['worst_slack_ms'],-220)
    def test_guard_and_serial_backlog(self):
        a=replay_startup([100,900,100,100],400,80,1,guard_ms=80)
        self.assertEqual(a['startup_ms'],660)
        self.assertEqual(a['late_hops'],3)
        self.assertEqual(a['worst_slack_ms'],-720)
    def test_invalid(self):
        for args in (([],400,80,1),([1],400,80,2),([float('nan')],400,80,1),([-1],400,80,1),([1],401,80,1),([1],400,80,0),([1],400,80,1,1)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                replay_startup(*args)

class CallbackReplayTests(unittest.TestCase):
    def payloads(self, config, channels, n):
        import numpy as np
        return [np.full(config.device_hop * channels, i + 100, dtype="<i2").tobytes()
                for i in range(n)]

    def test_constant_timing_all_profiles_and_channels(self):
        from buffer_replay import replay_callback
        from streaming import STABLE, FAST, RAPID, SHORT, CONTEXT_RAPID
        for c in (STABLE, FAST, RAPID, SHORT, CONTEXT_RAPID):
            for channels in (1, 2):
                with self.subTest(profile=c, channels=channels):
                    times = [100] * 8
                    pcm = self.payloads(c, channels, len(times))
                    default = replay_callback(times, pcm, c, channels)
                    reduced = replay_callback(times, pcm, c, channels, low_latency=True)
                    self.assertTrue(default["completed"])
                    self.assertTrue(reduced["completed"])
                    self.assertEqual(default["startup_ms"], 2*c.hop_ms+c.overlap_ms+100)
                    self.assertEqual(reduced["startup_ms"], c.hop_ms+c.overlap_ms+260)
                    self.assertEqual(reduced["played_blocks"], 8*c.hop_ms//20)

    def test_late_hop_stops_reduced_but_not_default(self):
        from buffer_replay import replay_callback
        from streaming import RAPID
        times = [100, 320, 100]
        pcm = self.payloads(RAPID, 2, len(times))
        reduced = replay_callback(times, pcm, RAPID, 2, low_latency=True)
        default = replay_callback(times, pcm, RAPID, 2)
        self.assertFalse(reduced["completed"])
        self.assertEqual(reduced["startup_ms"], 740)
        self.assertEqual(reduced["played_blocks"], 20)
        self.assertEqual(reduced["stopped_at_ms"], 1140)
        self.assertIn("underrun", reduced["error"])
        self.assertTrue(default["completed"])
        self.assertEqual(default["startup_ms"], 1200)

    def test_invalid_trace_and_payload(self):
        from buffer_replay import replay_callback
        from streaming import RAPID
        pcm = self.payloads(RAPID, 1, 2)
        for times, payload in (([100], pcm), ([100, -1], pcm),
                               ([100, 100], [pcm[0], b"bad"])):
            with self.assertRaises(ValueError):
                replay_callback(times, payload, RAPID, 1)

if __name__=='__main__':unittest.main()
