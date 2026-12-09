import unittest
import numpy as np
from meanvc2_gain import CausalSpeechGain, SlowSpeechGain


class GainTests(unittest.TestCase):
    def test_quiet_convergence_and_ramp(self):
        g=CausalSpeechGain();x=np.full(2560,.02,np.float32)
        previous=1.
        for _ in range(8):
            y,end=g.process(x)
            self.assertAlmostEqual(float(y[0]),float(x[0])*previous,places=6)
            self.assertAlmostEqual(float(y[-1]),float(x[-1])*end,places=6)
            self.assertLessEqual(end,previous*10**.15+1e-9)
            previous=end
        self.assertAlmostEqual(float(y[-1]),.075,places=6)
        self.assertTrue(np.all(x==np.float32(.02)))

    def test_peak_guard_and_reset(self):
        g=CausalSpeechGain();quiet=np.full(2560,.02,np.float32)
        first,_=g.process(quiet)
        for _ in range(8):g.process(quiet)
        loud=np.full(2560,.99,np.float32)
        y,_=g.process(loud)
        self.assertLessEqual(float(np.max(np.abs(y))),.950001)
        g.reset();again,_=g.process(quiet)
        np.testing.assert_array_equal(first,again)

    def test_silence_holds_gain_without_boost(self):
        g=CausalSpeechGain();g.process(np.full(2560,.02,np.float32));saved=g.gain
        for amplitude in (0.,.001):
            x=np.full(2560,amplitude,np.float32);y,end=g.process(x)
            np.testing.assert_array_equal(y,x)
            self.assertEqual(end,1.)
            self.assertEqual(g.gain,saved)

    def test_invalid_is_transactional(self):
        g=CausalSpeechGain();g.process(np.full(2560,.02,np.float32));saved=g.gain
        for x in ([],np.zeros(2559),np.zeros((2560,1)),np.full(2560,np.nan),np.full(2560,1.1)):
            with self.assertRaises(ValueError):g.process(x)
            self.assertEqual(g.gain,saved)

    def test_stress(self):
        g=CausalSpeechGain();rng=np.random.default_rng(42)
        for i in range(1000):
            x=rng.uniform(-1,1,2560).astype(np.float32)*(.001,.01,.1,1.)[i%4]
            y,end=g.process(x)
            self.assertEqual(y.shape,x.shape)
            self.assertTrue(np.isfinite(y).all())
            self.assertLessEqual(float(np.max(np.abs(y))),.950001)
            self.assertGreater(end,0)
            self.assertLessEqual(end,10**.6+1e-8)

class SlowGainTests(unittest.TestCase):
    def test_slow_rise_limit_and_convergence(self):
        g=SlowSpeechGain();x=np.full(2560,.02,np.float32)
        previous=1.
        for _ in range(20):
            y,end=g.process(x)
            self.assertLessEqual(end,previous*10**.025+1e-9)
            self.assertLessEqual(end,10**.3+1e-9)
            self.assertAlmostEqual(float(y[0]),float(x[0])*previous,places=6)
            previous=end
        self.assertAlmostEqual(g.gain,10**.3,places=6)

    def test_envelope_holds_across_short_quiet_syllables(self):
        g=SlowSpeechGain()
        for _ in range(5):g.process(np.full(2560,.1,np.float32))
        for _ in range(4):g.process(np.full(2560,.01,np.float32))
        self.assertGreater(g.level,.09)
        self.assertLess(g.gain,1.)
        before=(g.level,g.gain)
        quiet=np.full(2560,.001,np.float32)
        y,_=g.process(quiet)
        np.testing.assert_array_equal(y,quiet)
        self.assertEqual((g.level,g.gain),before)

    def test_peak_guard_state_and_reset(self):
        g=SlowSpeechGain();x=np.full(2560,.02,np.float32)
        first,_=g.process(x)
        for _ in range(20):g.process(x)
        y,_=g.process(np.full(2560,.99,np.float32))
        self.assertLessEqual(float(np.max(np.abs(y))),.950001)
        before=(g.level,g.gain)
        for invalid in (np.zeros(1),np.full(2560,np.nan),np.full(2560,1.1)):
            with self.assertRaises(ValueError):g.process(invalid)
            self.assertEqual((g.level,g.gain),before)
        g.reset();again,_=g.process(x)
        np.testing.assert_array_equal(first,again)

    def test_stress(self):
        rng=np.random.default_rng(42);g=SlowSpeechGain()
        for i in range(1000):
            x=rng.uniform(-1,1,2560).astype(np.float32)*(.001,.01,.1,1.)[i%4]
            y,end=g.process(x)
            self.assertEqual(y.shape,x.shape)
            self.assertTrue(np.isfinite(y).all())
            self.assertLessEqual(float(np.max(np.abs(y))),.950001)
            self.assertGreater(end,0)
            self.assertLessEqual(end,10**.3+1e-9)

if __name__=='__main__':unittest.main()
