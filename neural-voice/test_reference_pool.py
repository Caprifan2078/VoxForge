import tempfile,unittest
from pathlib import Path
import numpy as np
from reference_pool import RATE,reference_mode,select_windows,consensus,robust_embedding
from voice_gallery import resolve_reference,resolve_preview

class PoolTests(unittest.TestCase):
    def voice(self,n=3*RATE):
        return (.15*np.sin(np.arange(n)*.037)).astype(np.float32)
    def vector(self,i,scale=1.):
        x=np.zeros((1,256,1),np.float32);x[0,i,0]=scale;return x
    def test_windows_short_and_bounded(self):
        for seconds in (3,4,5,8,15,20):
            x=self.voice(seconds*RATE);old=x.copy()
            windows,total=select_windows(x)
            self.assertTrue(1<=len(windows)<=total<=5)
            self.assertEqual(len(windows),total)
            self.assertTrue(all(3*RATE<=len(seg)<=4*RATE and not np.shares_memory(x,seg) for _,seg,_ in windows))
            self.assertEqual(len({pos for pos,_,_ in windows}),len(windows))
            np.testing.assert_array_equal(x,old)
    def test_reject_silence_clipping_and_dc(self):
        for x in (np.zeros(3*RATE),np.ones(3*RATE),np.full(3*RATE,.1),np.full(3*RATE,np.nan),self.voice(3*RATE-1),self.voice(20*RATE+2)):
            with self.assertRaises(ValueError):select_windows(x)
        x=np.r_[np.zeros(6*RATE,np.float32),self.voice(9*RATE)]
        windows,total=select_windows(x)
        self.assertLess(len(windows),total)
        self.assertTrue(all(active>=.5 for _,_,active in windows))
    def test_consensus_and_outliers(self):
        a,b,c=self.vector(0,2.),self.vector(0,4.),self.vector(1)
        result,details=consensus([a,b,c],[1.,1.,1.])
        np.testing.assert_allclose(result,self.vector(0,3.))
        self.assertEqual(details["indices"],[0,1])
        for bad in ([a,c],[a,c,self.vector(2)],[a,a,c,c],[np.zeros_like(a)],[np.full_like(a,np.nan)]):
            with self.assertRaises(ValueError):consensus(bad,[1.]*len(bad))
        z,meta=consensus([a],[1.])
        np.testing.assert_array_equal(z,a);self.assertIsNone(meta["min_medoid_cosine"])
    def test_encode_once_per_window(self):
        x=self.voice(15*RATE);calls=[]
        def encode(segment):
            calls.append(len(segment))
            return self.vector(1 if len(calls)==5 else 0)
        z,meta=robust_embedding(x,encode)
        self.assertEqual(len(calls),5)
        self.assertEqual(meta["inliers"],4)
        self.assertEqual(meta["usable"],5)
        np.testing.assert_array_equal(z,self.vector(0))
    def test_mode_and_gallery_paths(self):
        self.assertEqual(reference_mode(False),"whole");self.assertEqual(reference_mode(True),"pooled")
        self.assertEqual(reference_mode("robust"),"robust")
        for bad in (0,1,None,"bad",[]):
            with self.assertRaises(ValueError):reference_mode(bad)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);ref=root/"warm-reference.wav";preview=root/"warm-preview.wav"
            ref.touch();preview.touch();row=("warm","Warm",ref,preview);custom=root/"custom.wav";custom.touch()
            self.assertEqual(resolve_reference([row],str(ref),"whole"),str(ref))
            self.assertEqual(resolve_reference([row],str(custom),"robust"),str(custom))
            with self.assertRaises(FileNotFoundError):resolve_reference([row],str(ref),"robust")
            long_ref=root/"warm-reference-extended.wav";long_preview=root/"warm-preview-extended.wav"
            long_ref.touch();long_preview.touch()
            self.assertEqual(resolve_reference([row],str(ref),"robust"),str(long_ref))
            self.assertEqual(resolve_preview(row,"robust"),long_preview)
            self.assertEqual(resolve_preview(row,"pooled"),preview)

if __name__=="__main__":unittest.main()
