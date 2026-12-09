"""Offline pre/postprocessing regressions. Real ONNX execution is a separate test."""
import tempfile
import unittest
import wave
from pathlib import Path
import numpy as np
from voice_converter import read_wav,write_wav,spectrogram,run,RATE,VoiceConverter,mix_rendered,mix_rendered_spectral,mix_rendered_by_method,validate_mix_method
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
    def test_pcm16_decode_exact(self):
        rng=np.random.default_rng(42)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"pcm.wav"
            for channels in (1,2):
                for n in (RATE,RATE+1,2*RATE,20*RATE):
                    data=rng.integers(-32768,32768,(n,channels),dtype=np.int16).astype("<i2")
                    data[0]=-32768;data[-1]=32767
                    with wave.open(str(p),"wb") as w:
                        w.setparams((channels,2,RATE,0,"NONE",""))
                        w.writeframes(data.tobytes())
                    expected=data.astype(np.float32).mean(axis=1)/32768
                    actual=read_wav(p)
                    self.assertEqual(actual.dtype,np.float32)
                    np.testing.assert_array_equal(actual,expected)
    def test_spectrogram_float32_equivalence(self):
        rng=np.random.default_rng(42)
        for seconds in (1,2,20):
            n=RATE*seconds
            time=np.arange(n,dtype=np.float64)/RATE
            for x in (np.zeros(n,dtype=np.float32),(.4*np.sin(2*np.pi*123*time)).astype(np.float32),rng.normal(0,.1,n).astype(np.float32)):
                padded=np.pad(x,(384,384),mode="reflect")
                frames=np.lib.stride_tricks.sliding_window_view(padded,1024)[::256]
                win=(.5-.5*np.cos(2*np.pi*np.arange(1024)/1024)).astype(np.float32)
                z=np.fft.rfft(frames*win,axis=-1)
                expected=np.sqrt(z.real*z.real+z.imag*z.imag+1e-6).astype(np.float32)
                result=spectrogram(x)
                self.assertEqual(result.dtype,np.float32)
                self.assertEqual(result.shape,expected.shape)
                np.testing.assert_allclose(result,expected,rtol=3e-4,atol=5e-5)
    def test_decoder_noise_scale_preserves_default_and_only_changes_noise(self):
        class Decoder:
            def __init__(self):self.inputs=[]
            def run(self,unused,inputs):
                self.inputs.append({k:v.copy() for k,v in inputs.items()})
                return [np.full((1,1,inputs["spec"].shape[-1]*256),.1,np.float32)]
        model=VoiceConverter.__new__(VoiceConverter)
        model.threads=1;model.hashes={};model.reference_mode="whole";model.speech_mode=False
        model.embed=lambda spec:np.ones((1,256,1),np.float32)
        model.reference_embedding=lambda ref:(np.full((1,256,1),.5,np.float32),True)
        model.vc=Decoder()
        x=np.full(RATE,.1,np.float32)
        for kwargs in ({},{"noise_scale":1.},{"noise_scale":.5},{"noise_scale":0.}):
            y,stats=model.convert(x,x,seed=42,strength=.45,**kwargs)
            self.assertEqual(y.shape,x.shape)
            self.assertEqual(stats["noise_scale"],kwargs.get("noise_scale",1.))
        original,explicit,half,zero=model.vc.inputs
        expected=np.random.default_rng(42).standard_normal(original["noise"].shape,dtype=np.float32)
        np.testing.assert_array_equal(original["noise"],expected)
        np.testing.assert_array_equal(explicit["noise"],expected)
        np.testing.assert_array_equal(half["noise"],expected*.5)
        self.assertFalse(np.any(zero["noise"]))
        for inputs in (explicit,half,zero):
            for k in ("spec","src_se","tgt_se"):
                np.testing.assert_array_equal(inputs[k],original[k])
        for bad in (True,None,".5",-.1,1.1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):model.convert(x,x,noise_scale=bad)
        self.assertEqual(len(model.vc.inputs),4)

    def test_invalid_thread_count(self):
        for threads in (0,-1,9,1.5,True):
            with self.assertRaisesRegex(ValueError,"CPU threads"):VoiceConverter("unused",threads=threads)
    def test_bad_audio(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.wav"
            for args in ({"silent":True},{"n":10},{"channels":3},{"sr":1000}):
                self.make_wav(p,**args)
                with self.assertRaises(ValueError):read_wav(p)
            self.make_wav(p)
            data=p.read_bytes();p.write_bytes(data[:-100])
            with self.assertRaises(ValueError):read_wav(p)
    def test_dry_wet(self):
        x=np.array([.2,-.4,.6,-.8],dtype=np.float32)
        y=np.array([-.2,.4,-.6,.8],dtype=np.float32)
        np.testing.assert_array_equal(mix_rendered(x,y,0),x)
        np.testing.assert_array_equal(mix_rendered(x,y,1),y)
        np.testing.assert_allclose(mix_rendered(x,y,.75),x*-.5,atol=1e-7)
        for value in (True,-.01,1.01,float("nan"),float("inf"),"0.5"):
            with self.assertRaises(ValueError):mix_rendered(x,y,value)
        with self.assertRaises(ValueError):mix_rendered(x,y[:1],.5)
        with self.assertRaises(ValueError):mix_rendered(x,np.array([0,0,np.nan,0]),.5)
        self.assertLessEqual(float(np.max(np.abs(mix_rendered(np.ones(4),np.ones(4),.5)))),.981)
    def test_spectral_mix_max_duration_chunking(self):
        n=120*RATE
        time=np.arange(n,dtype=np.float32)/RATE
        source=(.12*np.sin(2*np.pi*185*time)+.035*np.sin(2*np.pi*370*time)).astype(np.float32)
        converted=-source
        result=mix_rendered_spectral(source,converted,.5)
        self.assertEqual(result.shape,source.shape)
        self.assertEqual(result.dtype,np.float32)
        self.assertTrue(np.isfinite(result).all())
        np.testing.assert_allclose(result,source,atol=5e-5,rtol=0)

    def test_spectral_dry_wet(self):
        rng=np.random.default_rng(2026)
        x=rng.normal(0,.1,RATE).astype(np.float32)
        y=(-x).copy()
        np.testing.assert_array_equal(mix_rendered_spectral(x,y,0),x)
        np.testing.assert_array_equal(mix_rendered_spectral(x,y,1),y)
        # Magnitude blending with source phase avoids waveform cancellation.
        opposite_phase=mix_rendered_spectral(x,y,.5)
        self.assertEqual(opposite_phase.shape,x.shape)
        self.assertEqual(opposite_phase.dtype,np.float32)
        self.assertTrue(np.isfinite(opposite_phase).all())
        self.assertGreater(float(np.corrcoef(x,opposite_phase)[0,1]),.999)
        np.testing.assert_allclose(mix_rendered_spectral(x,x,.5),x,atol=2e-6,rtol=0)
        shifted=np.roll(x,17)
        shifted_mix=mix_rendered_spectral(x,shifted,.5)
        self.assertEqual(shifted_mix.shape,x.shape)
        self.assertTrue(np.isfinite(shifted_mix).all())
        self.assertLessEqual(float(np.max(np.abs(shifted_mix))),.981)
        for value in (True,-.01,1.01,float("nan"),float("inf"),"0.5"):
            with self.assertRaises(ValueError):mix_rendered_spectral(x,y,value)
        with self.assertRaises(ValueError):mix_rendered_spectral(x,y[:1],.5)
        with self.assertRaises(ValueError):mix_rendered_spectral(x,np.array([0]* (RATE-1)+[np.nan],dtype=np.float32),.5)
        np.testing.assert_array_equal(mix_rendered_by_method(x,y,.5,"source_phase_spectral"),opposite_phase)
        with self.assertRaises(ValueError):validate_mix_method("automatic")
        with self.assertRaises(ValueError):mix_rendered_by_method(x,y,.5,"automatic")

    def test_mixed_render_transaction(self):
        class Fixture:
            threads=1
            def convert(self,x,ref,*args,**kwargs):
                return -x.copy(),{"seconds":len(x)/RATE,"inference_seconds":0.}
        from long_render import run_extended
        from clone_audition import audition
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);a=root/"a.wav";b=root/"b.wav";out=root/"out.wav"
            self.make_wav(a,sr=RATE);self.make_wav(b,sr=RATE)
            model=Fixture();x=read_wav(a)
            stats=run_extended(a,b,out,root,model=model,wet_mix=.75)
            self.assertEqual(stats["wet_mix"],.75)
            np.testing.assert_allclose(read_wav(out),-.5*x,atol=4e-5)
            preview=root/"preview";preview.mkdir()
            rows=audition(model,a,b,preview,wet_mix=.75)
            self.assertEqual([r["strength"] for r in rows],[45,65,100])
            np.testing.assert_array_equal(read_wav(rows[0]["path"]),read_wav(out))
            old=out.read_bytes()
            with self.assertRaises(ValueError):run_extended(a,b,out,root,model=model,wet_mix=1.1)
            self.assertEqual(out.read_bytes(),old)
            self.make_wav(a,sr=RATE,n=21*RATE)
            stats=run_extended(a,b,out,root,model=model,wet_mix=.75)
            self.assertTrue(stats["long_render"])
            np.testing.assert_allclose(read_wav(out,max_seconds=120),-.5*read_wav(a,max_seconds=120),atol=4e-5)
            stats=run_extended(a,b,out,root,model=model,wet_mix=.5,mix_method="source_phase_spectral")
            self.assertEqual(stats["mix_method"],"source_phase_spectral")
            np.testing.assert_allclose(read_wav(out,max_seconds=120),read_wav(a,max_seconds=120),atol=5e-5)
            stats=run_extended(a,b,out,root,model=model,wet_mix=.75,mix_method="speech_detail_hybrid")
            self.assertEqual(stats["mix_method"],"speech_detail_hybrid")
            from speech_detail import mix_detail
            original=read_wav(a,max_seconds=120)
            np.testing.assert_allclose(read_wav(out,max_seconds=120),mix_detail(original,-original,.75),atol=5e-5)
    def test_long_render_preserves_brief_activity(self):
        from long_render import render_long,HOP,OVERLAP
        class Model:
            def __init__(self):self.calls=[]
            def convert(self,x,reference,**kw):
                self.calls.append(kw);return x.copy(),{}
        ref=np.full(RATE,.1,np.float32)
        frame=RATE//50
        for offset in (0,1,frame-110,2*frame,OVERLAP-110,OVERLAP+110,HOP//2,HOP-220,HOP-110):
            for amp in (.005,.009,.02):
                with self.subTest(offset=offset,amp=amp):
                    x=np.zeros(3*HOP+123,np.float32);x[:RATE]=.1
                    start=HOP+offset;x[start:start+220]=amp
                    out,_=render_long(x,ref,Model(),.65,True)
                    np.testing.assert_allclose(out,x,atol=1e-5,rtol=0)
        for tail in (1,110,220,441,OVERLAP):
            with self.subTest(tail=tail):
                x=np.zeros(3*HOP+tail,np.float32);x[:RATE]=.1;x[-tail:]=.02
                out,_=render_long(x,ref,Model(),.65,True)
                np.testing.assert_allclose(out,x,atol=1e-5,rtol=0)
        for amp in (0.,.001,.002):
            with self.subTest(quiet=amp):
                x=np.zeros(3*HOP,np.float32);x[:RATE]=.1;x[HOP:2*HOP]=amp
                out,stats=render_long(x,ref,Model(),.65,True)
                self.assertEqual(stats["model_calls"],1)
                self.assertFalse(np.any(out[HOP+OVERLAP:2*HOP]))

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
