import unittest
import numpy as np
from speech_detail import mix_detail, RATE, MAX_SAMPLES

class DetailTests(unittest.TestCase):
    def test_endpoints_and_identity(self):
        x=np.random.default_rng(42).normal(0,.1,RATE+137).astype(np.float32)
        y=np.roll(x,17)
        np.testing.assert_array_equal(mix_detail(x,y,0),x)
        np.testing.assert_array_equal(mix_detail(x,y,1),y)
        np.testing.assert_allclose(mix_detail(x,x,.75),x,atol=2e-6,rtol=0)
        z=mix_detail(x,y,.75)
        self.assertEqual(z.shape,x.shape);self.assertEqual(z.dtype,np.float32)
        self.assertFalse(np.shares_memory(z,x));self.assertTrue(np.isfinite(z).all())
    def test_neural_low_band_and_missing_upper_detail(self):
        t=np.arange(3*RATE,dtype=np.float64)/RATE
        x=(.12*np.sin(2*np.pi*170*t)+.18*np.sin(2*np.pi*5500*t)).astype(np.float32)
        y=(.12*np.sin(2*np.pi*260*t)).astype(np.float32)
        z=mix_detail(x,y,.75)
        uniform=.25*x+.75*y
        def amp(s,f):
            part=s[RATE:2*RATE];return abs(2*np.mean(part*np.exp(-2j*np.pi*f*t[RATE:2*RATE])))
        self.assertLess(amp(z,170),amp(uniform,170)*.35)
        self.assertGreater(amp(z,260),amp(uniform,260)*1.15)
        self.assertGreater(amp(z,5500),amp(uniform,5500)*1.15)
        self.assertLessEqual(float(np.max(np.abs(z))),.981)
        print('DETAIL_BANDS',[(f,round(amp(uniform,f),6),round(amp(z,f),6)) for f in (170,260,5500)])
    def test_silence_short_and_invalid(self):
        for n in (2,3,1023,1024,1025,4097):
            x=np.zeros(n,np.float32);np.testing.assert_array_equal(mix_detail(x,x,.5),x)
        x=np.ones(RATE,np.float32)
        self.assertLessEqual(float(np.max(np.abs(mix_detail(x,x,.5)))),.981)
        for bad in (True,-.1,1.1,float('nan'),float('inf'),'0.5'):
            with self.assertRaises(ValueError):mix_detail(x,x,bad)
        for bad in (x[:2],x.reshape(1,-1),np.full_like(x,np.nan)):
            with self.assertRaises(ValueError):mix_detail(x,bad,.5)
        with self.assertRaises(ValueError):mix_detail(np.zeros(MAX_SAMPLES+1,np.float32),np.zeros(MAX_SAMPLES+1,np.float32),.5)
    def test_long_bounded_and_batch_boundaries(self):
        t=np.arange(MAX_SAMPLES,dtype=np.float64)/RATE
        x=(.12*np.sin(2*np.pi*185*t)+.04*np.sin(2*np.pi*370*t)).astype(np.float32)
        y=x.copy()
        z=mix_detail(x,y,.5)
        np.testing.assert_allclose(z,x,atol=3e-6,rtol=0)
        self.assertEqual(z.dtype,np.float32)

if __name__=='__main__':unittest.main()
