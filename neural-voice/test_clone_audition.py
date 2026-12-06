"""Regression checks for matched voice audition presets; no model download."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from clone_audition import audition,audition_spectral_mix

class FakeModel:
    def __init__(self):
        self.calls=[]
    def convert(self,x,ref,seed,strength,match_volume):
        self.calls.append((seed,strength,match_volume))
        return np.full_like(x,strength*.1),{"seconds":1.,"inference_seconds":.01}

class AuditionTests(unittest.TestCase):
    def test_matched_presets(self):
        for strengths in ((.25,.65,1.),(.45,.65,1.)):
            with self.subTest(strengths=strengths), tempfile.TemporaryDirectory() as tmp:
                model=FakeModel();progress=[]
                with patch("clone_audition.read_wav",return_value=np.full(22050,.1,dtype=np.float32)):
                    rows=audition(model,"source","reference",tmp,progress=progress.append,strengths=strengths)
                self.assertEqual(model.calls,[(0,v,True) for v in strengths])
                self.assertEqual(progress,[1,2,3])
                self.assertEqual([r["strength"] for r in rows],[round(v*100) for v in strengths])
                self.assertTrue(all(r["wet_mix"]==1. for r in rows))
                self.assertEqual({p.name for p in Path(tmp).iterdir()},{f"voice-{round(v*100)}.wav" for v in strengths})
    def test_invalid_grid_rejected_before_io(self):
        for values in ((.25,.25,1.),(.25,.65),(.25,.251,1.),(0,.65,1.),(.25,.65,float("nan")), (True,.65,1.)):
            with self.subTest(values=values), tempfile.TemporaryDirectory() as tmp:
                model=FakeModel()
                with self.assertRaises(ValueError):
                    audition(model,"missing","missing",tmp,strengths=values)
                self.assertEqual(model.calls,[])
                self.assertEqual(list(Path(tmp).iterdir()),[])
    def test_spectral_mix_audition_reuses_one_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            model=FakeModel();progress=[]
            samples=np.full(22050,.1,dtype=np.float32)
            with patch("clone_audition.read_wav",return_value=samples):
                rows=audition_spectral_mix(model,"source","reference",tmp,strength=.45,progress=progress.append)
            self.assertEqual(model.calls,[(0,.45,True)])
            self.assertEqual(progress,[1,1,2,3,4])
            self.assertEqual([r["wet_mix"] for r in rows],[.25,.5,.75,1.])
            self.assertTrue(all(r["mix_type"]=="spectral" and r["strength"]==45 for r in rows))
            self.assertEqual({p.name for p in Path(tmp).iterdir()},
                             {"spectral-25.wav","spectral-50.wav","spectral-75.wav","spectral-100.wav"})

    def test_spectral_mix_invalid_strength_rejected_before_io(self):
        for value in (0,-.1,1.01,float("nan"),float("inf"),True,"0.5"):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as tmp:
                model=FakeModel()
                with patch("clone_audition.read_wav") as reader:
                    with self.assertRaises(ValueError):
                        audition_spectral_mix(model,"missing","missing",tmp,strength=value)
                    reader.assert_not_called()
                self.assertEqual(model.calls,[])
                self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_spectral_mix_cancelled_before_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            model=FakeModel()
            with patch("clone_audition.read_wav",return_value=np.zeros(22050,dtype=np.float32)):
                with self.assertRaises(InterruptedError):
                    audition_spectral_mix(model,"source","reference",tmp,cancel=lambda:True)
            self.assertEqual(model.calls,[])
            self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_dispose_attempts_all_steps(self):
        from clone_audition import dispose_audition
        from itertools import product
        from types import SimpleNamespace
        for failures in product((False,True),repeat=3):
            with self.subTest(failures=failures):
                events=[]
                def step(name,fail):
                    def run():
                        events.append(name)
                        if fail:raise RuntimeError(name)
                    return run
                args=(SimpleNamespace(cleanup=step("cleanup",failures[2])),
                      step("stop",failures[0]),step("destroy",failures[1]))
                if any(failures):
                    with self.assertRaises(RuntimeError):dispose_audition(*args)
                else:dispose_audition(*args)
                self.assertEqual(events,["stop","destroy","cleanup"])

    def test_cancel_before_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            model=FakeModel()
            with patch("clone_audition.read_wav",return_value=np.zeros(22050,dtype=np.float32)):
                with self.assertRaises(InterruptedError):
                    audition(model,"source","reference",tmp,cancel=lambda:True,strengths=(.25,.65,1.))
            self.assertEqual(model.calls,[])
            self.assertEqual(list(Path(tmp).iterdir()),[])

if __name__=="__main__":
    unittest.main()
