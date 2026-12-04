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
    def test_silent_source_still_applies_peak_guard(self):
        for amplitude in (0.,.001):
            x=np.full(22050,amplitude,dtype=np.float32)
            wet=np.full_like(x,1.2)
            y,db=match_active(x,wet)
            self.assertLessEqual(float(np.max(np.abs(y))),.980001)
            self.assertLess(db,0.)
            y,db=match_active(x,wet*.5)
            np.testing.assert_array_equal(y,wet*.5)
            self.assertEqual(db,0.)
    def test_rms_reference_equivalence(self):
        rng=np.random.default_rng(42)
        for rate in (8000,16000,22050,44100,48000,96000):
            frame=rate//50
            for n in (1,frame-1,frame,frame+1,rate,rate*3+13):
                for amplitude in (.001,.003,.02,.1,.8):
                    x=rng.uniform(-amplitude,amplitude,n).astype(np.float32)
                    rms=np.array([np.sqrt(np.mean(x[i:i+frame].astype(np.float64)**2)) for i in range(0,n,frame)])
                    peak=float(np.max(rms))
                    active=rms[rms>=max(.003,peak*.10)]
                    expected=float(np.sqrt(np.mean(active**2))) if len(active) else 0.
                    np.testing.assert_allclose(active_rms(x,rate),expected,rtol=1e-12,atol=1e-14)
    def test_invalid(self):
        for x in ([],[float('nan')],[[.1]]):
            with self.assertRaises(ValueError):condition_speech(x)
        with self.assertRaises(ValueError):match_active(np.ones(2),np.ones(3))
if __name__=="__main__":unittest.main()
