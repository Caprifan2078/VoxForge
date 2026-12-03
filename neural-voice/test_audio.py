"""Offline pre/postprocessing regressions. Real ONNX execution is a separate test."""
import tempfile
import unittest
import wave
from pathlib import Path
import numpy as np
from voice_converter import read_wav,write_wav,spectrogram,run,RATE
class AudioTests(unittest.TestCase):
    def make_wav(self,p,sr=48000,channels=1,n=None,silent=False):
        if n is None:n=sr*2
        x=np.zeros(n) if silent else np.sin(np.arange(n)*2*np.pi*220/sr)*10000
        a=np.repeat(x.astype("<i2"),channels)
        with wave.open(str(p),"wb") as w:
            w.setparams((channels,2,sr,0,"NONE",""));w.writeframes(a.tobytes())
    def test_rates(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.wav"
            for rate in (8000,16000,22050,44100,48000,96000):
                for ch in (1,2):
                    self.make_wav(p,rate,ch)
                    x=read_wav(p)
                    self.assertEqual(len(x),RATE*2)
                    s=spectrogram(x)
                    self.assertEqual(s.shape,(len(x)//256,513))
                    self.assertTrue(np.isfinite(s).all())
    def test_bad_audio(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.wav"
            for args in ({"silent":True},{"n":10},{"channels":3},{"sr":1000}):
                self.make_wav(p,**args)
                with self.assertRaises(ValueError):read_wav(p)
            self.make_wav(p)
            data=p.read_bytes();p.write_bytes(data[:-100])
            with self.assertRaises(ValueError):read_wav(p)
    def test_transaction(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.wav";q=Path(d)/"b.wav"
            self.make_wav(p);self.make_wav(q)
            old=q.read_bytes()
            for a in (np.array([np.nan]),np.zeros((2,2)),np.array([])):
                with self.assertRaises(ValueError):write_wav(q,a)
                self.assertEqual(q.read_bytes(),old)
            with self.assertRaises(ValueError):run(p,q,p,d)
            with self.assertRaises(InterruptedError):run(p,p,q,d,cancel=lambda:True)
            self.assertEqual(q.read_bytes(),old)
            x=read_wav(p);write_wav(q,x)
            self.assertEqual(read_wav(q).shape,x.shape)
if __name__=="__main__":unittest.main()
