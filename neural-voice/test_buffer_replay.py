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

if __name__=='__main__':unittest.main()
