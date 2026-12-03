import tempfile
import unittest
from pathlib import Path
import wave
import numpy as np
from reference_quality import inspect_reference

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
if __name__=="__main__":unittest.main()
