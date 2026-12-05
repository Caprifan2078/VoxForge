"""Adapter contract tests with a synthetic subprocess, not a real MeanVC2 model."""
import sys,tempfile,unittest,wave
from pathlib import Path
from unittest.mock import patch
from meanvc2_adapter import convert

def fixture(path,n=16000):
    with wave.open(str(path),"wb") as w:
        w.setparams((1,2,16000,0,"NONE","not compressed"));w.writeframes(b"\x01\x10"*n)

class AdapterTest(unittest.TestCase):
    def test_contract(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);entry=root/"src/infer/infer_e2e.py";entry.parent.mkdir(parents=True);entry.touch()
            source=root/"source.wav";reference=root/"reference.wav";output=root/"out.wav"
            fixture(source);fixture(reference)
            original=source.read_bytes()
            args=(root,sys.executable,source,reference,output)
            def process(argv,**kw):
                self.assertEqual(argv[1],str(entry))
                self.assertEqual(argv[argv.index("--source-wav")+1],str(source))
                self.assertEqual(argv[argv.index("--target-wav")+1],str(reference))
                self.assertFalse(kw["shell"]);self.assertEqual(kw["env"]["HF_HUB_OFFLINE"],"1")
                fixture(Path(argv[argv.index("--output-wav")+1]))
            with patch("meanvc2_adapter.subprocess.run",side_effect=process) as run:
                with self.assertRaises(ValueError):convert(*args)
                self.assertEqual(run.call_count,0)
                report=convert(*args,consent=True)
                self.assertEqual(report["engine"],"MeanVC2");self.assertEqual(report["output_seconds"],1)
                self.assertEqual(run.call_count,1)
                with self.assertRaises(ValueError):convert(*args,consent=True)
                self.assertEqual(run.call_count,1)
                self.assertEqual(source.read_bytes(),original)
                self.assertTrue(output.is_file())
                output.unlink()
                with self.assertRaises(ValueError):convert(*args,model="invalid",consent=True)
            with patch("meanvc2_adapter.subprocess.run",return_value=None):
                with self.assertRaises(ValueError):convert(*args,consent=True)
                self.assertFalse(output.exists())
            def wrong_length(argv,**kw):fixture(Path(argv[argv.index("--output-wav")+1]),32000)
            with patch("meanvc2_adapter.subprocess.run",side_effect=wrong_length):
                with self.assertRaises(ValueError):convert(*args,consent=True)
                self.assertFalse(output.exists())
            self.assertFalse(list(root.glob(".vox-meanvc2-*")))
if __name__=="__main__":unittest.main()
