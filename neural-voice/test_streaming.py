import unittest
import numpy as np
from scipy.signal import resample_poly
from streaming import Stitcher,AudioBuffers,RATE,HOP,WINDOW,OVERLAP,BLOCK,DEVICE_HOP,FAST,RAPID,SHORT,CONTEXT_RAPID,STABLE,StreamConfig,probe_profile,CaptureAssembler,auto_profile,OutputLevel,LiveStrength,OUTPUT_RESAMPLER_DELAY_MS,_LIVE_FILTER,_model_stage_metrics
class StreamingTests(unittest.TestCase):
    def test_model_stage_metrics_are_finite_and_optional(self):
        measured=_model_stage_metrics({"spectrogram_seconds":.0125,
            "embedding_seconds":np.float32(.034),"decoder_seconds":.456,
            "inference_seconds":.512})
        self.assertEqual(measured,{"stft_ms":12.5,"encoder_ms":34.0,
                                   "decoder_ms":456.0,"model_ms":512.0})
        self.assertEqual(_model_stage_metrics(None),{})
        self.assertEqual(_model_stage_metrics({"spectrogram_seconds":-1,
            "embedding_seconds":float("nan"),"decoder_seconds":True,
            "inference_seconds":"bad"}),{})
    def test_identity(self):
        x=np.sin(np.arange(HOP*4+OVERLAP)*.03).astype(np.float32)*.2
        s=Stitcher(lambda v,i:v.copy())
        z=np.concatenate([s.push(x[i*HOP:i*HOP+WINDOW]) for i in range(4)])
        self.assertTrue(np.allclose(z,x[:4*HOP],atol=1e-7))
        s.reset();self.assertEqual(s.count,0)
    def test_crossfade(self):
        s=Stitcher(lambda v,i:np.full(WINDOW,.3 if i==0 else -.3,dtype=np.float32))
        a=s.push(np.ones(WINDOW,dtype=np.float32)*.1)
        b=s.push(np.ones(WINDOW,dtype=np.float32)*.1)
        self.assertAlmostEqual(float(b[0]),float(a[-1]),places=6)
        self.assertAlmostEqual(float(b[OVERLAP-1]),-.3,places=6)
        self.assertLess(float(np.max(np.abs(np.diff(b)))),.001)
    def test_silence_and_invalid(self):
        s=Stitcher(lambda v,i:np.ones(WINDOW,dtype=np.float32)*2)
        self.assertFalse(np.any(s.push(np.zeros(WINDOW,dtype=np.float32))))
        with self.assertRaises(ValueError):s.push(np.ones(WINDOW,dtype=np.float32))
        with self.assertRaises(ValueError):s.push(np.zeros(10,dtype=np.float32))
    def test_guarded_startup_and_fail_closed(self):
        for config in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            for channels in (1,2):
                with self.subTest(profile=config,channels=channels):
                    b=AudioBuffers(channels,config,low_latency=True)
                    inp=bytes([0x22,0x33])*BLOCK
                    out=bytearray(BLOCK*channels*2)
                    def tick():
                        ok=b.exchange(inp,out,BLOCK)
                        if ok:b.input.get_nowait()
                        return ok
                    # Guard begins only when a processed hop exists.
                    for _ in range(12):
                        self.assertTrue(tick())
                        self.assertFalse(any(out))
                        self.assertFalse(b.started)
                    pcm=np.full((config.device_hop,channels),12000,dtype="<i2").tobytes()
                    b.output.put_nowait(pcm)
                    for _ in range(8):
                        self.assertTrue(tick())
                        self.assertFalse(any(out))
                        self.assertFalse(b.started)
                    self.assertTrue(tick())
                    self.assertTrue(b.started)
                    self.assertEqual(bytes(out),pcm[:len(out)])
                    for _ in range(config.device_hop//BLOCK-1):
                        self.assertTrue(tick())
                    self.assertFalse(tick())
                    self.assertFalse(any(out))
                    self.assertIn("underrun",b.error)
                    self.assertIsNone(b.software_delay_ms)
                    # A second available hop permits the ordinary startup.
                    b=AudioBuffers(channels,config,low_latency=True)
                    b.output.put_nowait(pcm);b.output.put_nowait(pcm)
                    self.assertTrue(tick());self.assertTrue(b.started)
                    self.assertEqual(bytes(out),pcm[:len(out)])
        for bad in (1,None,"yes"):
            with self.assertRaises(ValueError):AudioBuffers(1,low_latency=bad)

    def test_transport(self):
        for channels in (1,2):
            b=AudioBuffers(channels);inp=bytes([1,0])*BLOCK;out=bytearray(BLOCK*channels*2)
            self.assertTrue(b.exchange(inp,out,BLOCK));self.assertFalse(any(out));b.input.get_nowait()
            b.publish(np.full(HOP,.2,dtype=np.float32))
            self.assertTrue(b.exchange(inp,out,BLOCK));self.assertFalse(any(out));b.input.get_nowait()
            b.publish(np.full(HOP,.2,dtype=np.float32))
            for _ in range(100):
                self.assertTrue(b.exchange(inp,out,BLOCK));b.input.get_nowait()
                self.assertTrue(any(out))
                if channels==2:
                    v=np.frombuffer(out,dtype="<i2");self.assertTrue(np.array_equal(v[::2],v[1::2]))
            self.assertFalse(b.exchange(inp,out,BLOCK));self.assertFalse(any(out))
            self.assertIn("underrun",b.error)
    def test_output_resampler_continuity(self):
        # The emitted PCM must equal one continuous 22.05 -> 48 kHz resample,
        # delayed by its explicit 6.67 ms guard. Each profile runs for 60 s so
        # the retained FIR context crosses many hops without accumulating drift.
        # Independent block padding creates a transient at every hop boundary.
        for config in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            for channels in (1,2):
                with self.subTest(profile=config,channels=channels):
                    count=60000//config.hop_ms
                    rng=np.random.default_rng(config.hop_ms+channels)
                    source=rng.normal(0,.03,config.hop*count).astype(np.float32)
                    buffers=AudioBuffers(channels,config)
                    blocks=[]
                    for i in range(count):
                        part=source[i*config.hop:(i+1)*config.hop]
                        buffers.publish(part)
                        raw=buffers.output.get_nowait()
                        pcm=np.frombuffer(raw,dtype="<i2")
                        if channels==2:
                            self.assertTrue(np.array_equal(pcm[::2],pcm[1::2]))
                            pcm=pcm[::2]
                        blocks.append(pcm.copy())
                    actual=np.concatenate(blocks)
                    full=resample_poly(source,320,147,window=_LIVE_FILTER,padtype="line")
                    delayed=np.concatenate((np.zeros(320,dtype=np.float32),full[:-320]))
                    expected=np.rint(np.clip(delayed*.25,-.98,.98)*32767).astype("<i2")
                    np.testing.assert_array_equal(actual,expected)

    def test_context_profiles(self):
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            x=np.sin(np.arange(c.hop*10+c.overlap)*.03).astype(np.float32)*.2
            padded=np.pad(x,(c.context,0))
            s=Stitcher(lambda v,i:v.copy(),c)
            wet=np.concatenate([s.push(padded[i*c.hop:i*c.hop+c.window]) for i in range(10)])
            self.assertTrue(np.allclose(wet,x[:len(wet)],atol=1e-7))
            for channels in (1,2):
                b=AudioBuffers(channels,c)
                for _ in range(2):b.publish(np.ones(c.hop,dtype=np.float32)*.1)
                out=bytearray(BLOCK*channels*2)
                for _ in range(2*c.device_hop//BLOCK):
                    self.assertTrue(b.exchange(bytes(BLOCK*2),out,BLOCK));b.input.get_nowait()
                    self.assertTrue(any(out))
                self.assertFalse(b.exchange(bytes(BLOCK*2),out,BLOCK))
        for args in ((500,100,0),(600,140,261),(600,700,0)):
            with self.assertRaises(ValueError):StreamConfig(*args)
    def test_preflight(self):
        for elapsed,eligible in ((.1,True),(.47,True),(.5,False),(.7,False)):
            values=iter([v for i in range(4) for v in (float(i),float(i)+elapsed)])
            result=probe_profile(lambda x,i:x,np.full(FAST.window,.1,dtype=np.float32),FAST,clock=lambda:next(values))
            self.assertEqual(result["eligible"],eligible)
        with self.assertRaises(InterruptedError):
            probe_profile(lambda x,i:x,np.full(FAST.window,.1,dtype=np.float32),FAST,cancel=lambda:True)
    def test_rapid_profile_preflight(self):
        self.assertEqual(RAPID.window,RATE)
        self.assertEqual((2*RAPID.hop+RAPID.overlap)/RATE,.88)
        for elapsed,eligible in ((.1,True),(.31,True),(.33,False),(.6,False)):
            values=iter([v for i in range(4) for v in (float(i),float(i)+elapsed)])
            result=probe_profile(lambda x,i:x,np.full(RAPID.window,.1,dtype=np.float32),RAPID,clock=lambda:next(values))
            self.assertEqual(result["eligible"],eligible)
    def test_short_profile(self):
        self.assertEqual(SHORT.window,13230)
        self.assertEqual(SHORT.device_window,28800)
        self.assertEqual((2*SHORT.hop+SHORT.overlap)/RATE,.66)
        for elapsed,eligible in ((.1,True),(.239,True),(.241,False),(.3,False)):
            values=iter([v for i in range(4) for v in (float(i),float(i)+elapsed)])
            result=probe_profile(lambda x,i:x,np.full(SHORT.window,.1,dtype=np.float32),SHORT,clock=lambda:next(values))
            self.assertEqual(result["eligible"],eligible)
    def test_extended_short_preflight_late_miss(self):
        times=[.1]+[.18]*11+[.25]
        values=iter([v for i,elapsed in enumerate(times) for v in (float(i),float(i)+elapsed)])
        calls=[]
        result=probe_profile(lambda x,i:(calls.append(i),x)[1],np.full(SHORT.window,.1,dtype=np.float32),SHORT,clock=lambda:next(values),rounds=12)
        self.assertEqual(calls,list(range(13)))
        self.assertEqual(result["measured_calls"],12)
        self.assertFalse(result["eligible"])
        self.assertAlmostEqual(result["max_seconds"],.25)
        for bad in (0,2,13,True):
            with self.assertRaises(ValueError):probe_profile(lambda x,i:x,np.full(SHORT.window,.1,dtype=np.float32),SHORT,rounds=bad)
    def test_context_rapid_profile(self):
        c=CONTEXT_RAPID
        self.assertEqual(c.window,30870)
        self.assertEqual(c.context,20286)
        self.assertAlmostEqual((2*c.hop+c.overlap)/RATE,.88)
        for elapsed,eligible in ((.31,True),(.33,False)):
            values=iter([v for i in range(13) for v in (float(i),float(i)+elapsed)])
            result=probe_profile(lambda x,i:x,np.full(c.window,.1,dtype=np.float32),c,clock=lambda:next(values),rounds=12)
            self.assertEqual(result["eligible"],eligible)
            self.assertEqual(result["measured_calls"],12)
    def test_auto_profile(self):
        for rapid,fast,stable,expected in ((.1,.9,.9,RAPID),(.32,.9,.9,RAPID),(.4,.4,.9,FAST),(.48,.48,.9,FAST),(.6,.6,.7,STABLE),(.4,.55,.7,STABLE)):
            calls=[]
            def measure(c):
                calls.append(c)
                return {"max_seconds":{RAPID:rapid,FAST:fast,STABLE:stable}[c]}
            self.assertEqual(auto_profile(measure),expected)
            self.assertEqual(calls,list((RAPID,FAST,STABLE)[:(RAPID,FAST,STABLE).index(expected)+1]))
        with self.assertRaises(RuntimeError):auto_profile(lambda _:{"max_seconds":.9})
        with self.assertRaises(ValueError):auto_profile(lambda _:{"max_seconds":float("nan")})
        with self.assertRaises(InterruptedError):auto_profile(lambda _:{"max_seconds":.1},lambda:True)

    def test_auto_profile_exhaustive_timing_and_silence(self):
        from itertools import product
        from streaming import SilentActiveOutput
        profiles=(RAPID,FAST,STABLE)
        for timings in product((0.,.32,.48,.8,1.,None),repeat=3):
            calls=[]
            def probe(c):
                calls.append(c)
                t=timings[profiles.index(c)]
                if t is None:raise SilentActiveOutput("silent")
                return {"max_seconds":t}
            expected=next((c for c,t in zip(profiles,timings) if t is not None and t<=c.hop_ms*.8/1000),None)
            if expected is None:
                with self.assertRaises(RuntimeError):auto_profile(probe)
            else:
                self.assertEqual(auto_profile(probe),expected)
            self.assertEqual(calls,list(profiles[:profiles.index(expected)+1] if expected else profiles))
        for stop_after in range(1,4):
            for silent in (False,True):
                calls=[]
                def probe(c):
                    calls.append(c)
                    if silent:raise SilentActiveOutput("silent")
                    return {"max_seconds":1.}
                with self.assertRaises(InterruptedError):auto_profile(probe,lambda:len(calls)>=stop_after)
                self.assertEqual(len(calls),stop_after)

    def test_auto_profile_emitted_speech_fallback(self):
        from streaming import SilentActiveOutput
        calls=[]
        def probe(config):
            calls.append(config)
            if config==RAPID:raise SilentActiveOutput("silent active audio")
            return {"max_seconds":.1}
        self.assertEqual(auto_profile(probe),FAST)
        self.assertEqual(calls,[RAPID,FAST])
        def all_silent(config):
            raise SilentActiveOutput("silent active audio")
        with self.assertRaisesRegex(RuntimeError,"потеря активной речи"):auto_profile(all_silent)
        for error in (ValueError("Invalid neural output"),RuntimeError("Model failure"),InterruptedError("Cancelled")):
            calls=[]
            def fatal(config):
                calls.append(config);raise error
            with self.assertRaises(type(error)):auto_profile(fatal)
            self.assertEqual(calls,[RAPID])
        calls=[]
        def cancelled(config):
            calls.append(config);raise SilentActiveOutput("silent active audio")
        with self.assertRaises(InterruptedError):auto_profile(cancelled,lambda:bool(calls))
        self.assertEqual(calls,[RAPID])

    def test_auto_profile_checks_actual_different_active_intervals(self):
        # Equal context length does not imply equal emitted speech. Simulate
        # a model that loses the RAPID crop, but emits valid FAST audio.
        calls=[]
        ref=np.full(RATE*2,.15,dtype=np.float32)
        def probe(config):
            calls.append(config)
            ticks=iter([v for i in range(4) for v in (float(i),float(i)+.05)])
            def model(x,i):
                z=x.copy()
                if config==RAPID:z[config.context:config.context+config.hop]=0
                return z
            return probe_profile(model,ref,config,clock=lambda:next(ticks))
        self.assertEqual(auto_profile(probe),FAST)
        self.assertEqual(calls,[RAPID,FAST])

    def test_preflight_rejects_unplayable_output(self):
        ref=np.full(FAST.window,.1,dtype=np.float32)
        for amplitude in (1.01,2.,-1.01):
            with self.assertRaises(ValueError):
                probe_profile(lambda x,i:np.full(x.shape,amplitude,dtype=np.float32),ref,FAST)
        calls=[]
        def convert(x,i):
            calls.append(i)
            return x
        with self.assertRaises(InterruptedError):
            probe_profile(convert,ref,FAST,cancel=lambda:len(calls)>=4)
        self.assertEqual(len(calls),4)

    def test_preflight_rejects_silent_active_interval(self):
        for config in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            ref=np.full(config.window,.1,dtype=np.float32)
            with self.assertRaisesRegex(ValueError,"silent active audio"):
                probe_profile(lambda x,i:np.zeros_like(x),ref,config)
            def context_only(x,i):
                z=x.copy()
                z[config.context:config.context+config.hop]=0
                return z
            with self.assertRaisesRegex(ValueError,"silent active audio"):
                probe_profile(context_only,ref,config)
            values=iter([v for i in range(4) for v in (float(i),float(i)+.05)])
            self.assertTrue(probe_profile(lambda x,i:x*.1,ref,config,clock=lambda:next(values))["eligible"])

    def test_preflight_model_strength_and_silent_fallback(self):
        from streaming import preflight_model_profile,SilentActiveOutput
        from voice_converter import SilentConvertedVoice
        from itertools import count
        ref=np.full(STABLE.window,.1,dtype=np.float32)
        class Model:
            def __init__(self):self.calls=[];self.failure=None
            def convert(self,x,reference,seed,strength,match_volume):
                self.calls.append((len(x),strength,seed,match_volume))
                if self.failure:self.failure(strength,seed)
                return x.copy(),{}
        def clock():
            ticks=count()
            return lambda:next(ticks)*.01
        for profile in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            rounds=12 if profile in (SHORT,CONTEXT_RAPID) else 3
            for strength,adjustable in ((.25,True),(.65,True),(1.,True),(.25,False)):
                with self.subTest(profile=profile,strength=strength,adjustable=adjustable):
                    model=Model()
                    r=preflight_model_profile(model,ref,profile,strength,adjustable,True,clock=clock())
                    amounts=(strength,1.) if adjustable and strength!=1. else (strength,)
                    self.assertTrue(r["eligible"])
                    self.assertEqual(r["measured_calls"],rounds*len(amounts))
                    self.assertEqual(model.calls,[(profile.window,v,i,True) for v in amounts for i in range(rounds+1)])
        for fail_amount in (.25,1.):
            model=Model()
            def fail(amount,seed):
                if amount==fail_amount:raise SilentConvertedVoice("silent")
            model.failure=fail
            with self.assertRaises(SilentActiveOutput):
                preflight_model_profile(model,ref,FAST,.25,True,False,clock=clock())
        model=Model()
        def malformed(amount,seed):raise ValueError("Malformed output")
        model.failure=malformed
        with self.assertRaisesRegex(ValueError,"Malformed output"):
            preflight_model_profile(model,ref,FAST,.25,True,False,clock=clock())
        calls=[]
        def measure(profile):
            calls.append(profile)
            model=Model()
            if profile==RAPID:model.failure=lambda a,i:(_ for _ in ()).throw(SilentConvertedVoice("silent"))
            return preflight_model_profile(model,ref,profile,.25,True,False,clock=clock())
        self.assertEqual(auto_profile(measure),FAST)
        self.assertEqual(calls,[RAPID,FAST])
        model=Model()
        with self.assertRaises(InterruptedError):
            preflight_model_profile(model,ref,FAST,.25,True,False,lambda:len(model.calls)>=4,clock=clock())
        self.assertEqual(len(model.calls),4)

    def test_preflight_includes_pcm_transport_budget(self):
        import streaming
        from unittest.mock import patch
        actual_resample=streaming.resample_poly
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            budget=c.hop_ms/1000
            for channels in (1,2):
                for cost,eligible in ((.65,True),(.75,False)):
                    with self.subTest(profile=c,channels=channels,cost=cost):
                        now=[0.];events=[]
                        def resample(x,up,down,**kwargs):
                            events.append((up,down))
                            now[0]+=.04*budget
                            return actual_resample(x,up,down,**kwargs)
                        def model(x,i):
                            self.assertEqual(x.shape,(c.window,))
                            self.assertEqual(x.dtype,np.float32)
                            now[0]+=cost*budget
                            events.append("model")
                            return x.copy()
                        ref=np.full(c.window,.15,dtype=np.float32)
                        baseline=probe_profile(model,ref,c,clock=lambda:now[0])
                        self.assertTrue(baseline["eligible"])
                        events.clear()
                        with patch.object(streaming,"resample_poly",side_effect=resample):
                            result=probe_profile(model,ref,c,clock=lambda:now[0],transport_channels=channels)
                        self.assertEqual(result["eligible"],eligible)
                        self.assertAlmostEqual(result["max_seconds"],(cost+.08)*budget)
                        self.assertEqual(events,[(320,147)]+[(147,320),"model",(320,147)]*4)

    def test_preflight_stops_after_definitive_overrun(self):
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            rounds=12 if c in (SHORT,CONTEXT_RAPID) else 3
            for channels in (1,2):
                for slow in (None,0,1,2,rounds):
                    with self.subTest(profile=c,channels=channels,slow=slow):
                        def measure(early):
                            now=[0.];calls=[]
                            def convert(x,i):
                                calls.append(i)
                                now[0]+=(.95 if i==slow else .50)*c.hop_ms/1000
                                return x.copy()
                            result=probe_profile(convert,np.full(c.window,.15,np.float32),c,
                                clock=lambda:now[0],rounds=rounds,transport_channels=channels,
                                stop_on_overrun=early)
                            return result,calls
                        original,old_calls=measure(False)
                        optimized,calls=measure(True)
                        self.assertEqual(original["eligible"],slow in (None,0))
                        self.assertEqual(optimized["eligible"],original["eligible"])
                        self.assertAlmostEqual(optimized["max_seconds"],original["max_seconds"])
                        self.assertEqual(len(old_calls),rounds+1)
                        self.assertEqual(len(calls),slow+1 if slow not in (None,0) else rounds+1)
                for case in ("bad","cancel"):
                    now=[0.];calls=[]
                    def convert(x,i):
                        calls.append(i)
                        now[0]+=.95*c.hop_ms/1000
                        return np.full_like(x,np.nan) if case=="bad" and i==1 else x.copy()
                    with self.assertRaises(ValueError if case=="bad" else InterruptedError):
                        probe_profile(convert,np.full(c.window,.15,np.float32),c,
                            cancel=lambda:case=="cancel" and len(calls)>=2,
                            clock=lambda:now[0],rounds=rounds,transport_channels=channels,
                            stop_on_overrun=True)

    def test_preflight_leading_silence(self):
        ref=np.concatenate((np.zeros(2*RATE,dtype=np.float32),np.full(FAST.window,.2,dtype=np.float32),np.zeros(RATE,dtype=np.float32)))
        calls=[]
        def convert(x,i):
            calls.append(i);self.assertTrue(np.allclose(x,.2));return x
        values=iter([v for i in range(4) for v in (float(i),float(i)+.1)])
        self.assertTrue(probe_profile(convert,ref,FAST,clock=lambda:next(values))["eligible"])
        self.assertEqual(calls,[0,1,2,3])
        with self.assertRaises(ValueError):probe_profile(convert,np.zeros(FAST.window,dtype=np.float32),FAST)
    def test_preflight_speech_at_reference_edges(self):
        for config in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            for edge in ("left","right"):
                with self.subTest(profile=config,edge=edge):
                    ref=np.zeros(config.window,dtype=np.float32)
                    if edge=="left":ref[:max(1,config.context or config.hop//10)]=.2
                    else:ref[-config.overlap:]=.2
                    with self.assertRaisesRegex(ValueError,"silent active audio"):
                        probe_profile(lambda x,i:np.zeros_like(x),ref,config)
                    def identity(x,i):
                        self.assertGreaterEqual(float(np.sqrt(np.mean(x[config.context:config.context+config.hop]**2))),.003)
                        return x
                    values=iter([v for i in range(4) for v in (float(i),float(i)+.05)])
                    self.assertTrue(probe_profile(identity,ref,config,clock=lambda:next(values))["eligible"])
    def test_live_speech_watchdog(self):
        from streaming import SpeechWatchdog
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            with self.subTest(profile=c):
                check=SpeechWatchdog(c)
                voiced=np.full(c.window,.15,dtype=np.float32)
                wet=np.full(c.hop,.02,dtype=np.float32)
                silent=np.zeros(c.hop,dtype=np.float32)
                pause=np.zeros(c.window,dtype=np.float32)
                pause[:c.context]=.5
                pause[c.context+c.hop:]=.5
                for _ in range(50):
                    check.observe(voiced,silent)
                    check.observe(voiced,silent)
                    self.assertEqual(check.lost_hops,2)
                    check.observe(voiced,wet)
                    self.assertEqual(check.lost_hops,0)
                for _ in range(10):
                    check.observe(voiced,silent)
                    check.observe(pause,silent)
                    self.assertEqual(check.lost_hops,0)
                check.observe(voiced,silent)
                check.observe(voiced,silent)
                with self.assertRaisesRegex(RuntimeError,"теряет активную речь"):
                    check.observe(voiced,silent)
                self.assertEqual(check.lost_hops,3)
                fresh=SpeechWatchdog(c)
                self.assertEqual(fresh.lost_hops,0)
                with self.assertRaises(ValueError):fresh.observe(voiced,silent[:-1])
                with self.assertRaises(ValueError):fresh.observe(voiced,np.full(c.hop,np.nan))

    def test_watchdog_short_active_speech(self):
        from streaming import SpeechWatchdog
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            for offset in (0,220,c.hop//2,c.hop-220):
                with self.subTest(profile=c,offset=offset):
                    source=np.zeros(c.window,dtype=np.float32)
                    source[c.context+offset:c.context+offset+220]=.009
                    silent=np.zeros(c.hop,dtype=np.float32)
                    good=silent.copy()
                    good[offset:offset+220]=.0002
                    watchdog=SpeechWatchdog(c)
                    for _ in range(3):watchdog.observe(source,good)
                    self.assertEqual(watchdog.lost_hops,0)
                    watchdog.observe(source,silent)
                    watchdog.observe(source,silent)
                    with self.assertRaisesRegex(RuntimeError,"теряет активную речь"):
                        watchdog.observe(source,silent)
            # Loud discarded context and lookahead do not trigger the watchdog.
            pause=np.zeros(c.window,dtype=np.float32)
            pause[:c.context]=.5
            pause[c.context+c.hop:]=.5
            watchdog=SpeechWatchdog(c)
            for _ in range(3):watchdog.observe(pause,np.zeros(c.hop,dtype=np.float32))
            self.assertEqual(watchdog.lost_hops,0)
            for bad in (np.nan,np.inf):
                for source_bad in (False,True):
                    source=np.full(c.window,.15,dtype=np.float32)
                    output=np.zeros(c.hop,dtype=np.float32)
                    if source_bad:source[c.context]=bad
                    else:output[0]=bad
                    with self.assertRaises(ValueError):watchdog.observe(source,output)

    def test_live_watchdog_uses_actual_stitched_output(self):
        from streaming import SpeechWatchdog
        c=FAST
        def model(window,index):
            # A non-silent model output can hide entirely in discarded context.
            output=np.zeros_like(window)
            output[:c.context]=.2
            return output
        stitch=Stitcher(model,c)
        check=SpeechWatchdog(c)
        source=np.full(c.window,.15,dtype=np.float32)
        for _ in range(2):
            check.observe(source,stitch.push(source))
        with self.assertRaisesRegex(RuntimeError,"теряет активную речь"):
            check.observe(source,stitch.push(source))

    def test_activity_straddling_frame_boundary(self):
        from streaming import peak_frame_power,SpeechWatchdog
        frame=RATE//50
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            with self.subTest(profile=c):
                window=np.zeros(c.window,dtype=np.float32)
                start=frame-110
                window[c.context+start:c.context+start+220]=.005
                active=window[c.context:c.context+c.hop]
                # Both non-overlapping frames fall below the old threshold.
                self.assertLess(float(np.max(np.mean(active.reshape(-1,frame)**2,axis=1))),.003**2)
                self.assertGreaterEqual(peak_frame_power(active),.003**2)
                calls=[]
                stitch=Stitcher(lambda w,i:(calls.append(i),w.copy())[1],c)
                out=stitch.push(window)
                self.assertEqual(calls,[0])
                np.testing.assert_array_equal(out,active)
                good=np.zeros(c.hop,dtype=np.float32)
                good[start:start+220]=.00017
                self.assertLess(float(np.max(np.mean(good.reshape(-1,frame)**2,axis=1))),.0001**2)
                check=SpeechWatchdog(c)
                check.observe(window,good)
                self.assertEqual(check.lost_hops,0)
                for _ in range(2):check.observe(window,np.zeros_like(good))
                with self.assertRaisesRegex(RuntimeError,"теряет активную речь"):
                    check.observe(window,np.zeros_like(good))
        self.assertAlmostEqual(peak_frame_power(np.full(frame,.1,dtype=np.float32)),.01)
        for bad in (np.zeros(0),np.zeros(frame-1),np.zeros((1,frame)),np.full(frame,np.nan),np.full(frame,np.inf)):
            with self.assertRaises(ValueError):peak_frame_power(bad)

    def test_short_activity_survives_silence_gate(self):
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            frame=RATE//50
            for offset in (0,frame//2,c.hop-frame//2,c.hop+c.overlap-frame):
                with self.subTest(profile=c,offset=offset):
                    calls=[]
                    def convert(w,i):
                        calls.append(i);return w.copy()
                    window=np.zeros(c.window,dtype=np.float32)
                    start=c.context+offset
                    window[start:start+frame//2]=.009
                    # Reproduce the old whole-window rejection.
                    self.assertLess(float(np.sqrt(np.mean(window[c.context:]**2))),.003)
                    stitch=Stitcher(convert,c)
                    emitted=stitch.push(window)
                    self.assertEqual(calls,[0])
                    np.testing.assert_array_equal(emitted,window[c.context:c.context+c.hop])
                    np.testing.assert_array_equal(stitch.tail,window[c.context+c.hop:])
            calls=[]
            def convert(w,i):
                calls.append(i);return w.copy()
            quiet=np.full(c.window,.002,dtype=np.float32)
            quiet[:c.context]=.5
            stitch=Stitcher(convert,c)
            self.assertFalse(np.any(stitch.push(quiet)))
            self.assertEqual(calls,[])

    def test_past_context_silence(self):
        def forbidden(x,i):
            self.fail("Silent hop should not call model")
        w=np.zeros(FAST.window,dtype=np.float32);w[:FAST.context]=.5
        stitch=Stitcher(forbidden,FAST)
        self.assertFalse(np.any(stitch.push(w)))
    def test_assembler_alignment(self):
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            a=CaptureAssembler(c)
            count=0
            for i in range(6000):
                raw=(np.arange(BLOCK,dtype=np.int32)+i*BLOCK)%1000-500
                x=a.push(raw.astype("<i2").tobytes())
                self.assertLess(len(a.pending),c.device_window*2)
                if x is not None:
                    self.assertEqual(x.shape,(c.window,));count+=1
            expected=(6000*BLOCK+c.device_context-c.device_window)//c.device_hop+1
            self.assertEqual(count,expected)
            with self.assertRaises(ValueError):a.push(b"x")
    def test_software_delay_follows_callback_timeline(self):
        for config in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            for channels in (1,2):
                for extra in (0,1,7):
                    with self.subTest(profile=config,channels=channels,extra=extra):
                        level=OutputLevel()
                        b=AudioBuffers(channels,config,level)
                        inp=bytes(BLOCK*2)
                        out=bytearray(BLOCK*channels*2)
                        startup=(2*config.hop_ms+config.overlap_ms)//20+extra
                        for _ in range(startup):
                            self.assertTrue(b.exchange(inp,out,BLOCK))
                            b.input.get_nowait()
                            self.assertIsNone(b.software_delay_ms)
                            self.assertFalse(any(out))
                        pcm=np.full((config.device_hop,channels),12000,dtype="<i2").tobytes()
                        b.output.put_nowait(pcm);b.output.put_nowait(pcm)
                        for i in range(2*config.hop_ms//20):
                            level.set(0. if i%2 else .25)
                            self.assertTrue(b.exchange(inp,out,BLOCK))
                            b.input.get_nowait()
                            self.assertEqual(b.software_delay_ms,round(startup*20+OUTPUT_RESAMPLER_DELAY_MS))
                            if i%2:self.assertFalse(any(out))
                        self.assertFalse(b.exchange(inp,out,BLOCK))
                        self.assertIsNone(b.software_delay_ms)

    def test_live_callback_cancellation_and_faults(self):
        from types import SimpleNamespace
        from streaming import _exchange_live_block
        flags=("input_overflow","output_underflow","input_underflow","output_overflow")
        for channels in (1,2):
            for case in ("normal","cancel-before","cancel-during","exchange-fail",*flags):
                with self.subTest(channels=channels,case=case):
                    state={"cancel":case=="cancel-before","calls":0}
                    status=SimpleNamespace(**{key:case==key for key in flags})
                    class Buffers:
                        error=None
                        def exchange(self,indata,outdata,frames):
                            state["calls"]+=1
                            outdata[:]=b"\x11"*len(outdata)
                            if case=="cancel-during":state["cancel"]=True
                            return case!="exchange-fail"
                    b=Buffers()
                    out=bytearray(b"\x22"*(BLOCK*channels*2))
                    ok=_exchange_live_block(b,bytes(BLOCK*2),out,BLOCK,status,lambda:state["cancel"])
                    self.assertEqual(ok,case=="normal")
                    self.assertEqual(bool(any(out)),case=="normal")
                    self.assertEqual(state["calls"],0 if case in ("cancel-before",*flags) else 1)
                    self.assertEqual(b.error is not None,case in flags)

    def test_virtual_clock_jitter(self):
        # 60 s per profile/channel, deterministic 20 ms callback clock.
        # This is simulated scheduling, not a physical audio latency test.
        for c in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            for channels in (1,2):
                b=AudioBuffers(channels,c);a=CaptureAssembler(c)
                s=Stitcher(lambda x,i:x,c);pending=None;ready=0;submitted=0
                inp=np.full(BLOCK,3000,dtype="<i2").tobytes()
                out=bytearray(BLOCK*channels*2)
                for tick in range(3000):
                    if pending is not None and tick>=ready:
                        b.publish(pending);pending=None
                    self.assertTrue(b.exchange(inp,out,BLOCK),b.error)
                    if pending is None:
                        while not b.input.empty():
                            x=a.push(b.input.get_nowait())
                            if x is not None:
                                pending=s.push(x);submitted+=1
                                # Deterministic compute jitter up to 440 ms.
                                ready=tick+5+(submitted*7)%(5 if c==SHORT else 11 if c in (RAPID,CONTEXT_RAPID) else 18)
                                break
                self.assertGreater(b.played_blocks,2700)
                self.assertIsNone(b.error)
                self.assertLessEqual(b.output.qsize(),3)
                self.assertGreater(submitted,50)
    def test_buffered_volume_changes(self):
        for channels in (1,2):
            level=OutputLevel(.25);b=AudioBuffers(channels,FAST,level)
            out=bytearray(BLOCK*channels*2);inp=bytes(BLOCK*2)
            b.publish(np.full(FAST.hop,.4,dtype=np.float32),1.)
            b.publish(np.full(FAST.hop,-.4,dtype=np.float32),1.)
            self.assertTrue(b.exchange(inp,out,BLOCK));b.input.get_nowait()
            self.assertGreater(max(np.frombuffer(out,dtype="<i2")),2500)
            level.set(0)
            # Mute consumes the queued first hop, never delays it until unmute.
            for _ in range(FAST.device_hop//BLOCK-1):
                self.assertTrue(b.exchange(inp,out,BLOCK));b.input.get_nowait();self.assertFalse(any(out))
            level.set(.5)
            # The continuous FIR resampler intentionally carries 6.67 ms of
            # the previous hop into this output hop. Check that transition
            # separately, then require the following full block to be negative.
            self.assertTrue(b.exchange(inp,out,BLOCK));b.input.get_nowait()
            transition=float(np.mean(np.frombuffer(out,dtype="<i2")))
            self.assertLess(transition,0)
            self.assertGreater(transition,-5000)
            self.assertTrue(b.exchange(inp,out,BLOCK));b.input.get_nowait()
            self.assertLess(float(np.mean(np.frombuffer(out,dtype="<i2"))),-5000)
            with self.assertRaises(ValueError):level.set(.51)
            with self.assertRaises(ValueError):level.set(float("nan"))
            self.assertEqual(level.gain,.5)
    def test_volume_ramp_and_immediate_mute(self):
        for config in (STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID):
            for channels in (1,2):
                with self.subTest(profile=config,channels=channels):
                    level=OutputLevel(.25)
                    b=AudioBuffers(channels,config,level)
                    pcm=np.full((config.device_hop,channels),12000,dtype="<i2").tobytes()
                    b.output.put_nowait(pcm);b.output.put_nowait(pcm)
                    out=bytearray(BLOCK*channels*2)
                    def exchange():
                        self.assertTrue(b.exchange(bytes(BLOCK*2),out,BLOCK))
                        b.input.get_nowait()
                        data=np.frombuffer(out,dtype="<i2").reshape(BLOCK,channels).copy()
                        if channels==2:np.testing.assert_array_equal(data[:,0],data[:,1])
                        return data[:,0]
                    n=b.ramp_frames
                    self.assertEqual(n,240)
                    a=exchange()
                    self.assertEqual(a[0],0)
                    self.assertEqual(a[n-1],3000)
                    self.assertTrue(np.all(np.diff(a[:n])>=0))
                    self.assertTrue(np.all(a[n:]==3000))
                    self.assertTrue(np.all(exchange()==3000))
                    level.set(.5)
                    a=exchange()
                    self.assertEqual(a[0],3000)
                    self.assertEqual(a[n-1],6000)
                    self.assertTrue(np.all(np.diff(a[:n])>=0))
                    self.assertTrue(np.all(a[n:]==6000))
                    level.set(.1)
                    a=exchange()
                    self.assertEqual(a[0],6000)
                    self.assertEqual(a[n-1],1200)
                    self.assertTrue(np.all(np.diff(a[:n])<=0))
                    level.set(0)
                    offset=b.offset
                    self.assertFalse(np.any(exchange()))
                    self.assertGreater(b.offset,offset)
                    self.assertEqual(b.applied_gain,0)
                    level.set(.5)
                    a=exchange()
                    self.assertEqual(a[0],0)
                    self.assertEqual(a[n-1],6000)
                    self.assertTrue(np.all(a[n:]==6000))

    def test_live_strength_slew(self):
        control=LiveStrength(.65)
        control.set(1.)
        up=[control.advance() for _ in range(4)]
        self.assertTrue(np.allclose(up,[.8,.95,1.,1.]))
        control.set(.01)
        down=[control.advance() for _ in range(10)]
        self.assertTrue(all(.01-1e-12<=x<=1 for x in down))
        self.assertTrue(all(abs(a-b)<=.150000001 for a,b in zip([1.]+down,down)))
        self.assertAlmostEqual(down[-1],.01)
        for bad in (0,-1,1.01,float("nan"),float("inf"),True,"0.5"):
            with self.assertRaises(ValueError):control.set(bad)
        self.assertEqual(control.target,.01)
    def test_capture_bound(self):
        b=AudioBuffers(1);out=bytearray(BLOCK*2)
        for _ in range(150):self.assertTrue(b.exchange(bytes(BLOCK*2),out,BLOCK))
        self.assertFalse(b.exchange(bytes(BLOCK*2),out,BLOCK));self.assertFalse(any(out))
        self.assertIn("backlog",b.error)

class LiveTimingTests(unittest.TestCase):
    def test_final_route_check_blocks_stale_or_cancelled_stream(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch, Mock
        import streaming as st
        from audio_devices import AudioDevice, confirm_live_route
        mic=AudioDevice(0,"Mic",0,"WASAPI",1,0)
        out=AudioDevice(1,"CABLE Input",0,"WASAPI",0,2)
        peer=AudioDevice(2,"CABLE Output",0,"WASAPI",2,0)
        for auto in (False,True):
            for case in ("changed","cancelled","valid"):
                with self.subTest(auto=auto,case=case):
                    events=[];current=[mic,out,peer];cancelled=False
                    def probe(*args,**kwargs):
                        events.append("probe")
                        if case=="changed":current.pop()
                        return {"eligible":True}
                    def guard():
                        nonlocal cancelled
                        events.append("guard")
                        confirm_live_route(mic,out,current,peer)
                        if case=="cancelled":cancelled=True
                    raw=Mock(side_effect=RuntimeError("OPEN_SENTINEL"))
                    sd=SimpleNamespace(query_devices=lambda _:{"hostapi":0},
                        check_input_settings=lambda **_:None,
                        check_output_settings=lambda **_:None,
                        RawStream=raw,PortAudioError=RuntimeError)
                    model=SimpleNamespace(reference_embedding=lambda _:None)
                    with patch.dict(sys.modules,{"sounddevice":sd}), patch.object(
                            st,"preflight_model_profile",side_effect=probe), patch.object(
                            st,"auto_profile",side_effect=lambda measure,cancel:(measure(st.RAPID),st.RAPID)[1]):
                        def run():
                            return st.live_session(model,np.ones(st.RATE,dtype=np.float32),
                                0,1,lambda:cancelled,config=None if auto else st.RAPID,
                                pre_open_check=guard)
                        if case=="valid":
                            with self.assertRaisesRegex(RuntimeError,"OPEN_SENTINEL"):run()
                            raw.assert_called_once()
                        elif case=="changed":
                            with self.assertRaisesRegex(RuntimeError,"Аудиоустройство"):run()
                            raw.assert_not_called()
                        else:
                            self.assertEqual(run()["hops"],0)
                            raw.assert_not_called()
                    self.assertEqual(events,["probe","guard"])

    def test_silence_does_not_inherit_model_timings(self):
        import sys
        import time
        from types import SimpleNamespace
        from unittest.mock import patch
        import streaming as st
        c = st.RAPID
        events = []
        stopped = False
        stream = None
        voiced = np.full(st.BLOCK, 4000, dtype='<i2').tobytes()
        silent = bytes(st.BLOCK * 2)
        status = SimpleNamespace(input_overflow=False, output_underflow=False,
                                 input_underflow=False, output_overflow=False)

        class FakeStream:
            active = True
            def __init__(self, callback, **kwargs):
                nonlocal stream
                stream = self
                self.callback = callback
            def feed(self, blocks):
                for block in blocks:
                    self.callback(block, bytearray(st.BLOCK * 2), st.BLOCK, None, status)
            def __enter__(self):
                self.feed([voiced] * (c.device_hop // st.BLOCK) +
                          [silent] * (c.overlap_ms // 20))
                return self
            def __exit__(self, *exc):
                return False
            def abort(self):
                self.active = False

        class Model:
            def reference_embedding(self, reference):
                return None
            def convert(self, x, reference, **kwargs):
                return x.copy(), {'inference_seconds': .1, 'decoder_seconds': .08}

        def progress(event):
            nonlocal stopped
            if 'stages_ms' not in event:
                return
            events.append(event)
            if len(events) == 1:
                stream.feed([silent] * (c.device_hop // st.BLOCK))
            elif len(events) == 2:
                stream.feed([voiced] * (c.device_hop // st.BLOCK))
            else:
                stopped = True

        sd = SimpleNamespace(query_devices=lambda _: {'hostapi': 0},
                             check_input_settings=lambda **_: None,
                             check_output_settings=lambda **_: None,
                             RawStream=FakeStream, PortAudioError=RuntimeError)
        deadline = time.monotonic() + 10
        with patch.dict(sys.modules, {'sounddevice': sd}), patch.object(
                st, 'preflight_model_profile', return_value={'eligible': True}):
            result = st.live_session(Model(), np.ones(st.RATE, dtype=np.float32),
                                     0, 1, lambda: stopped or time.monotonic() > deadline,
                                     config=c, progress=progress)
        self.assertEqual(len(events), 3)
        self.assertEqual(events[0]['stages_ms']['model_ms'], 100.0)
        self.assertEqual(events[0]['stages_ms']['decoder_ms'], 80.0)
        self.assertEqual(set(events[1]['stages_ms']), {'transport_ms'})
        self.assertAlmostEqual(events[1]['stages_ms']['transport_ms'],
                               events[1]['compute_ms'], delta=.051)
        self.assertEqual(events[2]['stages_ms']['model_ms'], 100.0)
        self.assertEqual(result['last_stage_ms']['model_ms'], 100.0)
        self.assertEqual(result['hops'], 3)
        self.assertFalse(stream.active)

    def test_low_latency_policy_requests_low_device_latency(self):
        import sys, time
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        import streaming as st
        for low_latency, expected in ((False, "high"), (True, "low")):
            with self.subTest(low_latency=low_latency):
                raw = Mock(side_effect=RuntimeError("OPEN_SENTINEL"))
                sd = SimpleNamespace(query_devices=lambda _: {"hostapi": 0},
                    check_input_settings=lambda **_: None,
                    check_output_settings=lambda **_: None,
                    RawStream=raw, PortAudioError=RuntimeError)
                model = SimpleNamespace(reference_embedding=lambda _: None)
                with patch.dict(sys.modules, {"sounddevice": sd}), patch.object(
                        st, "preflight_model_profile", return_value={"eligible": True}):
                    with self.assertRaisesRegex(RuntimeError, "OPEN_SENTINEL"):
                        st.live_session(model, np.ones(st.RATE, dtype=np.float32), 0, 1,
                            lambda: False, config=st.RAPID, low_latency=low_latency)
                raw.assert_called_once()
                self.assertEqual(raw.call_args.kwargs["latency"], expected)

if __name__=="__main__":unittest.main()
