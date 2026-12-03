import unittest
import numpy as np
from level import match_level

class LevelTests(unittest.TestCase):
    def test_exact(self):
        x=np.sin(np.arange(48000)*.03).astype(np.float32)*.2
        for scale in (.8,1.,1.2):
            y,db=match_level(x,x*scale)
            self.assertTrue(np.allclose(x,y,atol=1e-6))
    def test_bound_and_peak(self):
        x=np.full(1000,.4,dtype=np.float32);y=np.full(1000,.01,dtype=np.float32)
        z,db=match_level(x,y);self.assertAlmostEqual(db,3.,places=5)
        z,db=match_level(x,np.full(1000,1.2,dtype=np.float32))
        self.assertLessEqual(float(np.max(np.abs(z))),.980001)
    def test_invalid(self):
        for x,y in [(np.zeros(2),np.ones(2)),(np.ones(2),np.ones(3)),(np.ones(2),np.array([.1,np.nan]))]:
            with self.assertRaises(ValueError):match_level(x,y)
    def test_stress(self):
        rng=np.random.default_rng(42)
        for n in (1,256,1024,22050,441000):
            for gain in (.02,.1,.5,1.,2.):
                x=rng.uniform(-.3,.3,n).astype(np.float32)
                if np.sqrt(np.mean(x*x))<.001 or np.sqrt(np.mean((x*gain)**2))<.001:continue
                y,db=match_level(x,x*gain)
                self.assertEqual(y.shape,x.shape)
                self.assertTrue(np.isfinite(y).all())
                self.assertLessEqual(float(np.max(np.abs(y))),.980001)
                self.assertLessEqual(db,3.00001)
if __name__=='__main__':unittest.main()
