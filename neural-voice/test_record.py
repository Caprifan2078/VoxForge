import tempfile
from pathlib import Path
import wave
import unittest
from record_audio import record_wav,RATE
class RecordTests(unittest.TestCase):
    def test_exact(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.wav";record_wav(p,2,lambda n:b"\x01\x00"*n)
            with wave.open(str(p),"rb") as w:
                self.assertEqual((w.getframerate(),w.getnchannels(),w.getnframes()),(RATE,1,2*RATE))
    def test_cancel_and_short(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.wav"
            with self.assertRaises(InterruptedError):record_wav(p,1,lambda n:bytes(n*2),lambda:True)
            with self.assertRaises(IOError):record_wav(p,1,lambda n:bytes(2))
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_existing(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.wav";p.write_bytes(b"keep")
            with self.assertRaises(ValueError):record_wav(p,1,lambda n:bytes(n*2))
            self.assertEqual(p.read_bytes(),b"keep")
    def test_race(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.wav"
            def read(n):
                p.write_bytes(b"keep")
                return bytes(n*2)
            with self.assertRaises(FileExistsError):record_wav(p,1,read)
            self.assertEqual(p.read_bytes(),b"keep")
    def test_microphone_admission_and_cleanup(self):
        import sys
        from unittest.mock import patch
        from record_audio import microphone_wav
        class Device:
            def __init__(self):
                self.checked=0;self.opened=0;self.closed=0;self.reads=0
                self.cancel=False;self.cancel_check=False;self.overflow=False
            def check_input_settings(self,**kwargs):
                self.checked+=1
                if self.cancel_check:self.cancel=True
            def RawInputStream(self,**kwargs):self.opened+=1;return self
            def __enter__(self):return self
            def __exit__(self,*args):self.closed+=1
            def read(self,n):self.reads+=1;return bytes(n*2),self.overflow
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);existing=root/"exists.wav";existing.write_bytes(b"keep")
            target=root/"new.wav"
            invalid=[(target,0),(target,21),(target,True),(root/"new.mp3",1),
                     (existing,1),(root/"missing"/"new.wav",1)]
            broken=root/"broken.wav"
            try:broken.symlink_to(root/"missing.wav")
            except (OSError,NotImplementedError):pass
            else:invalid.append((broken,1))
            for path,seconds in invalid:
                with self.subTest(path=path,seconds=seconds):
                    fake=Device()
                    with patch.dict(sys.modules,{"sounddevice":fake}):
                        with self.assertRaises(ValueError):microphone_wav(path,seconds,0,lambda:False)
                    self.assertEqual((fake.checked,fake.opened,fake.reads),(0,0,0))
            self.assertEqual(existing.read_bytes(),b"keep")
            for before in (True,False):
                fake=Device();fake.cancel=before;fake.cancel_check=not before
                with patch.dict(sys.modules,{"sounddevice":fake}):
                    with self.assertRaises(InterruptedError):microphone_wav(target,1,0,lambda:fake.cancel)
                self.assertEqual((fake.checked,fake.opened,fake.reads),(0 if before else 1,0,0))
                self.assertFalse(target.exists())
            for overflow in (False,True):
                fake=Device();fake.overflow=overflow
                with patch.dict(sys.modules,{"sounddevice":fake}):
                    if overflow:
                        with self.assertRaises(IOError):microphone_wav(target,1,0,lambda:False)
                        self.assertFalse(target.exists())
                    else:
                        microphone_wav(target,1,0,lambda:False)
                        with wave.open(str(target),"rb") as w:
                            self.assertEqual((w.getnchannels(),w.getframerate(),w.getnframes()),(1,RATE,RATE))
                        target.unlink()
                self.assertEqual((fake.checked,fake.opened,fake.closed),(1,1,1))
                self.assertEqual(fake.reads,1 if overflow else 50)
            self.assertFalse(list(root.glob(".record-*.wav")))

if __name__=="__main__":unittest.main()
