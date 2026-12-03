import tempfile
import unittest
from pathlib import Path
import wave
import numpy as np
from reference_quality import inspect_reference,trim_reference_edges

class ReferenceQualityTests(unittest.TestCase):
    def write(self,path,x,rate=16000):
        x=np.asarray(x)
        if x.ndim==1:x=x[:,None]
        pcm=np.clip(np.rint(x*32768),-32768,32767).astype("<i2")
        with wave.open(str(path),"wb") as w:
            w.setparams((x.shape[1],2,rate,0,"NONE",""));w.writeframes(pcm.tobytes())
    def test_clean(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ref.wav"
            x=.2*np.sin(np.arange(16000*4)*.03)
            self.write(p,x);r=inspect_reference(p)
            self.assertEqual(r["warnings"],[])
            self.assertAlmostEqual(r["active_seconds"],4)
    def test_quiet_and_clipped(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ref.wav"
            self.write(p,np.zeros(48000));r=inspect_reference(p)
            self.assertIn("very_quiet",r["warnings"]);self.assertIn("short_active",r["warnings"])
            self.write(p,np.ones(48000));r=inspect_reference(p)
            self.assertIn("clipping",r["warnings"]);self.assertIn("dc_offset",r["warnings"])
    def test_stereo_cancellation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ref.wav";x=.2*np.sin(np.arange(48000)*.03)
            self.write(p,np.column_stack((x,-x)))
            self.assertIn("stereo_cancellation",inspect_reference(p)["warnings"])
    def test_leading_silence_and_limits(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ref.wav";self.write(p,np.r_[np.zeros(48000),.2*np.sin(np.arange(16000)*.03)])
            r=inspect_reference(p);self.assertAlmostEqual(r["active_seconds"],1)
            self.assertIn("mostly_quiet",r["warnings"])
            self.write(p,np.zeros(16000*21))
            with self.assertRaises(ValueError):inspect_reference(p)
            self.write(p,np.ones(32000));p.write_bytes(p.read_bytes()[:-100])
            with self.assertRaises(ValueError):inspect_reference(p)
    def test_trim_preserves_internal_pause(self):
        sr=22050;voice=(.2*np.sin(np.arange(sr)*.03)).astype(np.float32)
        original=np.concatenate([np.zeros(sr),voice,np.zeros(sr),voice,np.zeros(sr)]).astype(np.float32)
        before=original.copy()
        z,m=trim_reference_edges(original,sr)
        self.assertTrue(np.array_equal(original,before))
        self.assertGreater(m["removed_seconds"],1.5)
        self.assertEqual(int(np.count_nonzero(z)),int(np.count_nonzero(original)))
        self.assertTrue(np.any(np.convolve((z==0).astype(np.float32),np.ones(100),mode="valid")>=100))
        self.assertGreaterEqual(len(z),3*sr)
    def test_trim_short_and_invalid(self):
        sr=22050;x=np.zeros(sr*3,dtype=np.float32);x[-sr//10:]=.2
        y,m=trim_reference_edges(x,sr)
        self.assertEqual(len(y),sr)
        self.assertEqual(float(y[-1]),float(x[-1]))
        for x in (np.zeros(sr),np.zeros(sr-1),np.full(sr,np.nan)):
            with self.assertRaises(ValueError):trim_reference_edges(x,sr)
if __name__=="__main__":unittest.main()
