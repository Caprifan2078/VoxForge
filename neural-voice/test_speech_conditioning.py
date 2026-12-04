import unittest
import numpy as np
from speech_conditioning import active_rms,condition_speech,match_active
class TestSpeechConditioning(unittest.TestCase):
    def test_quiet_and_silence(self):
        x=np.sin(np.arange(22050)*.07).astype(np.float32)*.02
        z,g=condition_speech(x)
        self.assertGreater(g,1.)
        self.assertLessEqual(g,10**.6)
        self.assertAlmostEqual(active_rms(z),active_rms(x)*g,places=6)
        self.assertTrue(np.allclose(x,np.sin(np.arange(22050)*.07)*.02))
        silent=np.zeros(22050,dtype=np.float32)
        y,g=condition_speech(silent);self.assertEqual(g,1.);self.assertEqual(float(np.max(y)),0)
        padded=np.pad(x,(22050,22050))
        self.assertAlmostEqual(active_rms(padded),active_rms(x),places=6)
    def test_peak_guard_and_match(self):
        x=np.full(22050,.02,dtype=np.float32);x[0]=.8
        z,g=condition_speech(x);self.assertLessEqual(float(np.max(np.abs(z))),.950001)
        y,db=match_active(x,x*.5)
        self.assertTrue(np.allclose(x,y,atol=1e-6));self.assertAlmostEqual(db,6.0206,places=3)
    def test_stress(self):
        rng=np.random.default_rng(42)
        for n in (1,439,441,22050,441000):
            for amplitude in (.001,.02,.1,.8):
                x=rng.uniform(-amplitude,amplitude,n).astype(np.float32)
                z,g=condition_speech(x)
                self.assertEqual(z.shape,x.shape);self.assertTrue(np.isfinite(z).all())
                self.assertLessEqual(float(np.max(np.abs(z))),.950001)
                self.assertGreater(g,0);self.assertLessEqual(g,10**.6+1e-6)
                y,_=match_active(x,z);self.assertEqual(y.shape,x.shape)
                self.assertLessEqual(float(np.max(np.abs(y))),.980001)
    def test_invalid(self):
        for x in ([],[float('nan')],[[.1]]):
            with self.assertRaises(ValueError):condition_speech(x)
        with self.assertRaises(ValueError):match_active(np.ones(2),np.ones(3))
if __name__=="__main__":unittest.main()
