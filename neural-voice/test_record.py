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
if __name__=="__main__":unittest.main()
