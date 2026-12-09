"""Regression checks for matched voice audition presets; no model download."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import clone_audition
from clone_audition import audition,audition_mix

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
    def test_spectral_mix_method_is_used_and_recorded(self):
        for compare in ("strengths","mixes"):
            with self.subTest(compare=compare), tempfile.TemporaryDirectory() as tmp:
                model=FakeModel();source=np.full(22050,.1,dtype=np.float32)
                with patch("clone_audition.read_wav",return_value=source), \
                     patch("clone_audition.mix_rendered_by_method",wraps=clone_audition.mix_rendered_by_method) as blend:
                    if compare=="strengths":
                        rows=audition(model,"source","reference",tmp,wet_mix=.5,
                                      strengths=(.25,.65,1.),mix_method="source_phase_spectral")
                    else:
                        rows=audition_mix(model,"source","reference",tmp,.45,
                                          mix_method="source_phase_spectral")
                    self.assertTrue(all(r["mix_method"]=="source_phase_spectral" for r in rows))
                    self.assertEqual(blend.call_count,3)
                    self.assertTrue(all(c.args[3]=="source_phase_spectral" for c in blend.call_args_list))

    def test_method_comparison_one_inference(self):
        from clone_audition import audition_methods
        from voice_converter import MIX_METHODS,read_wav,mix_rendered_by_method
        with tempfile.TemporaryDirectory() as tmp:
            model=FakeModel();source=np.full(22050,.1,np.float32);progress=[]
            with patch("clone_audition.read_wav",return_value=source):
                rows=audition_methods(model,"source","ref",tmp,.65,progress=progress.append)
            self.assertEqual(model.calls,[(0,.65,True)])
            self.assertEqual([r["mix_method"] for r in rows],list(MIX_METHODS))
            self.assertTrue(all(r["wet_mix"]==.75 for r in rows))
            self.assertEqual([r["compute"] for r in rows],[.01,0.,0.])
            for row in rows:
                expected=mix_rendered_by_method(source,np.full_like(source,.065),.75,row["mix_method"])
                np.testing.assert_allclose(read_wav(row["path"]),expected,atol=4e-5)
        with tempfile.TemporaryDirectory() as tmp:
            model=FakeModel()
            with patch("clone_audition.read_wav",return_value=np.full(22050,.1,np.float32)):
                with self.assertRaises(InterruptedError):audition_methods(model,"a","b",tmp,cancel=lambda:bool(model.calls))
            self.assertEqual(list(Path(tmp).iterdir()),[])
    def test_conditioning_ab_restores_shared_model(self):
        from clone_audition import audition_conditioning
        class Model(FakeModel):
            speech_mode=True
            def convert(self,x,ref,seed,strength,match_volume):
                self.calls.append((self.speech_mode,seed,strength,match_volume))
                return np.full_like(x,.2 if self.speech_mode else .1),{"seconds":1.,"inference_seconds":.01}
        for initial in (False,True):
            with tempfile.TemporaryDirectory() as tmp:
                model=Model();model.speech_mode=initial;progress=[]
                with patch("clone_audition.read_wav",return_value=np.full(22050,.1,np.float32)):
                    rows=audition_conditioning(model,"a","b",tmp,.45,progress=progress.append)
                self.assertEqual(model.calls,[(False,0,.45,True),(True,0,.45,True)])
                self.assertEqual(progress,[1,2])
                self.assertEqual(model.speech_mode,initial)
                self.assertEqual([r["speech_mode"] for r in rows],[False,True])
                self.assertTrue(all(r["wet_mix"]==1. for r in rows))
                self.assertEqual({p.name for p in Path(tmp).iterdir()},{"classic.wav","conditioned.wav"})
                from voice_converter import read_wav
                self.assertAlmostEqual(float(np.mean(read_wav(rows[0]["path"]))),.1,places=4)
                self.assertAlmostEqual(float(np.mean(read_wav(rows[1]["path"]))),.2,places=4)
        with tempfile.TemporaryDirectory() as tmp:
            model=Model();model.speech_mode=True
            with patch("clone_audition.read_wav",return_value=np.full(22050,.1,np.float32)), patch.object(model,"convert",side_effect=RuntimeError("decoder")):
                with self.assertRaises(RuntimeError):audition_conditioning(model,"a","b",tmp)
            self.assertTrue(model.speech_mode)
            self.assertEqual(list(Path(tmp).iterdir()),[])
        with tempfile.TemporaryDirectory() as tmp:
            model=Model();model.speech_mode=True
            with patch("clone_audition.read_wav",return_value=np.full(22050,.1,np.float32)):
                with self.assertRaises(InterruptedError):
                    audition_conditioning(model,"a","b",tmp,cancel=lambda:bool(model.calls))
            self.assertTrue(model.speech_mode)
            self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_invalid_grid_rejected_before_io(self):
        for values in ((.25,.25,1.),(.25,.65),(.25,.251,1.),(0,.65,1.),(.25,.65,float("nan")), (True,.65,1.)):
            with self.subTest(values=values), tempfile.TemporaryDirectory() as tmp:
                model=FakeModel()
                with self.assertRaises(ValueError):
                    audition(model,"missing","missing",tmp,strengths=values)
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
