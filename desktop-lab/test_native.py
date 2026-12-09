import array
import math
import sys
import unittest
from native import Engine, FRAME

LIB=sys.argv.pop(1)
class DesktopDSP(unittest.TestCase):
    def test_bad_mode(self):
        with self.assertRaises(ValueError):Engine(LIB,14)
    def test_mono_stereo_and_gain(self):
        source=array.array("h",[16000]*FRAME).tobytes()
        with Engine(LIB,0) as engine:
            self.assertEqual(engine.delay_ms,0)
            for channels in (1,2):
                out=bytearray(FRAME*channels*2)
                engine.process(source,out,channels,gain=1)
                engine.process(source,out,channels,gain=1)
                self.assertEqual(array.array("h",out).tolist(),[16000]*(FRAME*channels))
                engine.process(source,out,channels,gain=0)
                self.assertEqual(array.array("h",out)[-1],0)
            with self.assertRaises(ValueError):engine.process(source,bytearray(3),1)
    def test_all_modes(self):
        from features import DSP_MODE_INFO
        for mode,(_,delay) in enumerate(DSP_MODE_INFO):
            with Engine(LIB,mode) as engine:
                self.assertEqual(engine.delay_ms,delay)
                energy=0
                out=bytearray(FRAME*4)
                for k in range(200):
                    source=array.array("h",[int(12000*math.sin(2*math.pi*220*(k*FRAME+i)/48000)) for i in range(FRAME)]).tobytes()
                    engine.process(source,out,2,7,-2,1,0,.5)
                    a=array.array("h",out)
                    self.assertEqual(a[::2],a[1::2])
                    self.assertLessEqual(max(abs(v) for v in a),16384)
                    energy+=sum(v*v for v in a)
                self.assertGreater(energy,0)
    def test_ultra_pitch_and_latency(self):
        # Actual PCM, positive and negative shifts, not just a UI delay label.
        # 440 Hz is deliberately within the short-window spectral resolution.
        for shift in (-5,7):
            with Engine(LIB,12) as engine:
                self.assertEqual(engine.delay_ms,20)
                out=bytearray(FRAME*2);samples=[]
                for k in range(120):
                    source=array.array('h',(round(9000*math.sin(2*math.pi*440*(k*FRAME+i)/48000)) for i in range(FRAME))).tobytes()
                    engine.process(source,out,1,shift,0,0,0,.5)
                    if k>=40:samples.extend(array.array('h',out))
                def power(hz):
                    w=2*math.pi*hz/48000
                    return sum(x*math.cos(w*i) for i,x in enumerate(samples))**2+sum(x*math.sin(w*i) for i,x in enumerate(samples))**2
                target=440*2**(shift/12)
                self.assertGreater(power(target),power(440)*2)
                print('ULTRA_PITCH_PASS shift=%d target=%.2f delay_ms=%d'%(shift,target,engine.delay_ms))
        with Engine(LIB,13) as engine:self.assertEqual(engine.delay_ms,30)
        from features import effective_preset,effective_blend
        from live import render_clip
        p=('Bass',4,-5,-3,0,0);b=('Robot',4,4,2,0,1)
        pcm=array.array('h',(round(8000*math.sin(2*math.pi*220*i/48000)) for i in range(48000))).tobytes()
        ultra=render_clip(LIB,pcm,effective_preset(p,'ultra'),effective_blend((b,35),'ultra'),.5)
        self.assertEqual(len(ultra),len(pcm));self.assertTrue(any(ultra))
    def test_same_engine_voice_changes(self):
        # Actual native engine, continuous samples and no device open/close.
        with Engine(LIB,5) as engine:
            effects=[(-5,-3,.75,0,.4),(4,2,.7,0,.4),(9,5,.5,0,.4),(-2,-1,.6,1,.4)]
            energies=[0]*len(effects)
            out=bytearray(FRAME*4)
            for block in range(400):
                i=(block//50)%len(effects)
                source=array.array("h",[int(10000*math.sin(2*math.pi*220*(block*FRAME+k)/48000)) for k in range(FRAME)]).tobytes()
                engine.process(source,out,2,*effects[i])
                samples=array.array("h",out)
                self.assertEqual(samples[::2],samples[1::2])
                self.assertLessEqual(max(abs(v) for v in samples),16384)
                energies[i]+=sum(v*v for v in samples)
            self.assertTrue(all(v>0 for v in energies))
            self.assertGreater(len(set(energies)),1)
    def test_catalog_outputs(self):
        # Read the actual production catalog without importing audio devices.
        import ast
        from pathlib import Path
        from features import validate_preset
        tree=ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        node=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(v,ast.Name) and v.id=="PRESETS" for v in n.targets))
        presets=ast.literal_eval(node.value)
        self.assertGreaterEqual(len(presets),49)
        self.assertEqual(len({p[0] for p in presets}),len(presets))
        self.assertEqual(len({tuple(p[1:]) for p in presets}),len(presets))
        outputs=[]
        for p in presets:
            name,mode,pitch,formant,mix,effect=validate_preset(p)
            out=bytearray(FRAME*2);energy=0;record=[]
            with Engine(LIB,mode) as engine:
                for k in range(150):
                    src=array.array("h",[int(8000*math.sin(2*math.pi*155*(k*FRAME+i)/48000)+2000*math.sin(2*math.pi*310*(k*FRAME+i)/48000)) for i in range(FRAME)]).tobytes()
                    engine.process(src,out,1,pitch,formant,mix,effect,.5)
                    samples=array.array("h",out)
                    self.assertLessEqual(max(abs(v) for v in samples),16384,name)
                    energy+=sum(v*v for v in samples)
                    if k>=100:record.append(bytes(out))
            self.assertGreater(energy,0,name)
            outputs.append(b"".join(record))
        self.assertEqual(len(set(outputs[2:])),len(presets)-2)
    def test_two_voice_mixer_stress(self):
        from features import ramp_blend_pcm16
        import time
        times=[]
        for channels in (1,2):
            out=bytearray(FRAME*channels*2);other=bytearray(len(out))
            with Engine(LIB,4) as a, Engine(LIB,4) as b:
                self.assertEqual(a.delay_ms,b.delay_ms)
                energy=0
                for k in range(1500):
                    src=array.array("h",[int(8000*math.sin(2*math.pi*155*(k*FRAME+i)/48000)) for i in range(FRAME)]).tobytes()
                    t=time.perf_counter()
                    a.process(src,out,channels,-5,-3,0,0,.5)
                    b.process(src,other,channels,4,2,0,1,.5)
                    original=array.array("h",out);secondary=array.array("h",other)
                    ratio=(k//15)%101
                    previous=((k-1)//15)%101 if k else ratio
                    ramp_blend_pcm16(out,other,channels,previous,ratio)
                    times.append((time.perf_counter()-t)*1000)
                    mixed=array.array("h",out)
                    self.assertLessEqual(max(abs(v) for v in mixed),16384)
                    if channels==2:self.assertEqual(mixed[::2],mixed[1::2])
                    for j in (0,len(mixed)-1):
                        weight=previous+(ratio-previous)*(j//channels+1)/FRAME
                        self.assertEqual(mixed[j],round((original[j]*(100-weight)+secondary[j]*weight)/100))
                    energy+=sum(v*v for v in mixed)
                self.assertGreater(energy,0)
        times.sort()
        print("Two-engine mixer: 3000 blocks, p95 %.3f ms, max %.3f ms (CI compute only)"%(times[int(len(times)*.95)],times[-1]))
    def test_live_transport(self):
        from live import Live
        class FakeAudio:
            class CallbackAbort(Exception):pass
            def __init__(self):self.opened=[];self.fail_main=False
            class Stream:
                def __init__(self,owner,kind,config):
                    self.owner=owner;self.kind=kind;self.config=config
                    self.active=False;self.closed=False;owner.opened.append(self)
                def start(self):
                    if self.kind=="main" and self.owner.fail_main:raise RuntimeError("Device busy")
                    self.active=True
                def abort(self,ignore_errors=True):self.active=False
                def close(self,ignore_errors=True):self.active=False;self.closed=True
            def RawStream(self,**kw):return self.Stream(self,"main",kw)
            def RawOutputStream(self,**kw):return self.Stream(self,"monitor",kw)
        audio=FakeAudio()
        source=array.array("h",[12000]*FRAME).tobytes()
        live=Live(LIB,1,2,2,(0,0,0,0,.5),0,monitor=(3,1),audio=audio)
        try:
            self.assertEqual(len(audio.opened),2)
            self.assertEqual(live.stream.config["device"],(1,2))
            self.assertEqual(live.monitor_stream.config["device"],3)
            out=bytearray(FRAME*4);monitor=bytearray(FRAME*2)
            for _ in range(1000):
                live.callback(source,out,FRAME,None,False)
                live.monitor_callback(monitor,FRAME,None,False)
            self.assertEqual(array.array("h",out).tolist(),[6000]*(FRAME*2))
            self.assertEqual(array.array("h",monitor).tolist(),[3000]*FRAME)
            self.assertEqual(live.blocks,1000)
            self.assertEqual(live.monitor_buffer.overruns,0)
            # Queue an audible block, mute both outputs and ensure it cannot replay.
            old=live.monitor_buffer;live.callback(source,out,FRAME,None,False)
            live.set_muted(True)
            self.assertIsNot(old,live.monitor_buffer)
            for _ in range(100):
                live.callback(source,out,FRAME,None,False)
                live.monitor_callback(monitor,FRAME,None,False)
                self.assertFalse(any(out));self.assertFalse(any(monitor))
            live.set_muted(False)
            live.monitor_callback(monitor,FRAME,None,False)
            self.assertFalse(any(monitor))
            live.callback(source,out,FRAME,None,False)
            self.assertEqual(array.array("h",out)[-1],6000)
            live.monitor_callback(monitor,FRAME,None,False)
            self.assertFalse(any(monitor))
            live.callback(source,out,FRAME,None,False)
            live.monitor_callback(monitor,FRAME,None,False)
            self.assertEqual(array.array("h",monitor)[-1],3000)
            for _ in range(1000):
                live.set_muted(True)
                live.callback(source,out,FRAME,None,False)
                live.monitor_callback(monitor,FRAME,None,False)
                self.assertFalse(any(out));self.assertFalse(any(monitor))
                live.set_muted(False)
            # Inject a transition during the actual callback after native DSP.
            process=live.engine.process
            def race(*args):
                process(*args);live.set_muted(True)
            live.engine.process=race
            live.callback(source,out,FRAME,None,False)
            self.assertFalse(any(out))
            live.engine.process=process;live.set_muted(False)
            live.monitor_buffer.push=lambda _:(_ for _ in ()).throw(RuntimeError("Monitor failure"))
            live.callback(source,out,FRAME,None,False)
            self.assertEqual(live.monitor_error,"Monitor failure")
            self.assertFalse(live.stop_event.is_set())
            self.assertEqual(array.array("h",out)[-1],6000)
            with self.assertRaises(audio.CallbackAbort):live.monitor_callback(monitor,FRAME,None,False)
            self.assertFalse(any(monitor))
            with self.assertRaises(audio.CallbackAbort):live.callback(source,out,FRAME-1,None,False)
            self.assertFalse(any(out));self.assertTrue(live.stop_event.is_set())
        finally:live.close()
        self.assertTrue(all(s.closed for s in audio.opened))
        audio=FakeAudio();audio.fail_main=True
        with self.assertRaisesRegex(RuntimeError,"Device busy"):
            Live(LIB,1,2,1,(0,0,0,0,.5),0,monitor=(3,1),audio=audio)
        self.assertTrue(all(s.closed for s in audio.opened))
    def test_monitor_format_negotiation(self):
        from live import monitor_format
        class Audio:
            class PortAudioError(Exception):pass
            def __init__(self,allowed):self.allowed=allowed;self.calls=[]
            def check_output_settings(self,**kw):
                self.calls.append(kw)
                if kw["channels"] not in self.allowed:raise self.PortAudioError("Unsupported channel count")
        for allowed,expected,calls in (({1},(7,1),[1]),({2},(7,2),[1,2]),(set(),None,[1,2])):
            audio=Audio(allowed)
            route,warning=monitor_format(audio,7)
            self.assertEqual(route,expected)
            self.assertEqual([x["channels"] for x in audio.calls],calls)
            self.assertTrue(all(x["device"]==7 and x["samplerate"]==48000 and x["dtype"]=="int16" for x in audio.calls))
            self.assertEqual(bool(warning),expected is None)
        class Broken(Audio):
            def check_output_settings(self,**kw):raise ValueError("Unexpected programming error")
        with self.assertRaisesRegex(ValueError,"Unexpected programming error"):
            monitor_format(Broken(set()),7)

    def test_optional_monitor_start_failure_and_stop_race(self):
        from live import Live
        class Audio:
            class CallbackAbort(Exception):pass
            def __init__(self,fault):
                self.fault=fault;self.opened=[];self.main_opens=0
            class Stream:
                def __init__(self,owner,kind):
                    self.owner=owner;self.kind=kind;self.active=False;self.closed=False
                    owner.opened.append(self)
                def start(self):
                    if self.kind=="monitor" and self.owner.fault in ("start","cleanup"):
                        raise RuntimeError("Monitor busy")
                    self.active=True
                def abort(self,ignore_errors=True):self.active=False
                def close(self,ignore_errors=True):
                    self.closed=True;self.active=False
                    if self.kind=="monitor" and self.owner.fault=="cleanup":
                        raise RuntimeError("Monitor close failed")
            def RawOutputStream(self,**kw):
                if self.fault=="open":raise RuntimeError("Monitor unavailable")
                return self.Stream(self,"monitor")
            def RawStream(self,**kw):
                self.main_opens+=1;return self.Stream(self,"main")
        source=array.array("h",[12000]*FRAME).tobytes()
        for fault in ("open","start"):
            for channels in (1,2):
                audio=Audio(fault)
                live=Live(LIB,1,2,channels,(0,0,0,0,.5),0,monitor=(3,1),audio=audio)
                try:
                    self.assertIsNone(live.monitor_stream)
                    self.assertIn("мониторинг",live.monitor_error)
                    self.assertEqual(audio.main_opens,1)
                    self.assertEqual(live.health(),(None,live.monitor_error))
                    out=bytearray(FRAME*channels*2)
                    live.callback(source,out,FRAME,None,False)
                    # Native gain ramps from zero during the first block.
                    self.assertEqual(array.array("h",out)[-1],6000)
                    live.callback(source,out,FRAME,None,False)
                    self.assertEqual(array.array("h",out).tolist(),[6000]*(FRAME*channels))
                    monitor=bytearray([255])*(FRAME*2)
                    with self.assertRaises(Audio.CallbackAbort):live.monitor_callback(monitor,FRAME,None,False)
                    self.assertFalse(any(monitor))
                    process=live.engine.process
                    def stop_mid_callback(*args):
                        process(*args);live.stop_event.set()
                    live.engine.process=stop_mid_callback
                    live.callback(source,out,FRAME,None,False)
                    self.assertFalse(any(out))
                finally:live.close()
                self.assertTrue(all(s.closed for s in audio.opened))
        audio=Audio("cleanup")
        with self.assertRaisesRegex(RuntimeError,"Monitor close failed"):
            Live(LIB,1,2,1,(0,0,0,0,.5),0,monitor=(3,1),audio=audio)
        self.assertEqual(audio.main_opens,0)
        audio=Audio(None)
        live=Live(LIB,1,2,1,(0,0,0,0,.5),0,monitor=(3,1),audio=audio)
        try:
            def stop_mid_monitor():
                live.stop_event.set()
                return array.array("h",[3000]*FRAME).tobytes()
            live.monitor_buffer.pull=stop_mid_monitor
            out=bytearray(FRAME*2)
            live.monitor_callback(out,FRAME,None,False)
            self.assertFalse(any(out))
        finally:live.close()

    def test_full_live_compute_budget(self):
        import time
        from live import Live
        class Audio:
            class CallbackAbort(Exception):pass
            class Stream:
                def start(self):self.active=True
                def abort(self,ignore_errors=True):self.active=False
                def close(self,ignore_errors=True):self.active=False
            def RawStream(self,**kw):return self.Stream()
            def RawOutputStream(self,**kw):return self.Stream()
        source=[array.array("h",[int(22000*math.sin(2*math.pi*155*(k*FRAME+i)/48000))
                      for i in range(FRAME)]).tobytes() for k in range(32)]
        clip=array.array("h",[22000,-22000]*(FRAME*25)).tobytes()
        for mode in (2,4,8,10,12):
            for channels in (1,2):
                live=Live(LIB,1,2,channels,(-5,-3,.5,0,.8),mode,
                          blend=(("Robot",mode,4,2,.5,1),50),monitor=(3,2),audio=Audio())
                times=[];energy=0
                try:
                    out=bytearray(FRAME*channels*2);mon=bytearray(FRAME*4)
                    for k in range(400):
                        if k%50==0:live.board.play(clip,.5)
                        if k%100==75:live.set_muted(True)
                        if k%100==80:live.set_muted(False)
                        live.blend=(live.blend[0],k%101)
                        t=time.perf_counter()
                        live.callback(source[k%32],out,FRAME,None,False)
                        live.monitor_callback(mon,FRAME,None,False)
                        times.append((time.perf_counter()-t)*1000)
                        a=array.array("h",out);b=array.array("h",mon)
                        self.assertEqual(len(a),FRAME*channels)
                        self.assertEqual(b[::2],b[1::2])
                        if channels==2:self.assertEqual(a[::2],a[1::2])
                        if live.muted:self.assertFalse(any(out) or any(mon))
                        energy+=sum(v*v for v in a)
                    self.assertGreater(energy,0)
                    self.assertEqual(live.health(),(None,None))
                    self.assertEqual(live.blocks,400)
                    self.assertEqual(live.monitor_buffer.overruns,0)
                    times.sort()
                    print("Full LIVE mode=%d channels=%d blocks=%d p95_ms=%.3f max_ms=%.3f over_10ms=%d (simulated devices)"%
                          (mode,channels,len(times),times[int(len(times)*.95)],times[-1],sum(t>10 for t in times)))
                finally:live.close()

    def test_malformed_callback_byte_lengths(self):
        from live import Live
        class Audio:
            class CallbackAbort(Exception):pass
            class Stream:
                def start(self):self.active=True
                def abort(self,ignore_errors=True):self.active=False
                def close(self,ignore_errors=True):self.active=False
            def RawStream(self,**kw):return self.Stream()
            def RawOutputStream(self,**kw):return self.Stream()
        for channels in (1,2):
            for input_bytes,output_bytes in ((FRAME*2-2,FRAME*channels*2),
                                             (FRAME*2,FRAME*channels*2-2),
                                             (FRAME*2,FRAME*channels*2+2)):
                live=Live(LIB,1,2,channels,(0,0,0,0,.5),0,audio=Audio())
                try:
                    out=bytearray([255])*output_bytes
                    with self.assertRaises(Audio.CallbackAbort):
                        live.callback(bytes(input_bytes),out,FRAME,None,False)
                    self.assertEqual(len(out),output_bytes)
                    self.assertFalse(any(out))
                    self.assertTrue(live.stop_event.is_set())
                    self.assertEqual(live.blocks,0)
                finally:live.close()
            live=Live(LIB,1,2,channels,(0,0,0,0,.5),0,monitor=(3,2),audio=Audio())
            try:
                out=bytearray([255])*(FRAME*4-2)
                with self.assertRaises(Audio.CallbackAbort):live.monitor_callback(out,FRAME,None,False)
                self.assertEqual(len(out),FRAME*4-2)
                self.assertFalse(any(out))
                self.assertFalse(live.stop_event.is_set())
                self.assertTrue(live.monitor_error)
                main=bytearray(FRAME*channels*2)
                live.callback(array.array("h",[12000]*FRAME).tobytes(),main,FRAME,None,False)
                self.assertEqual(live.blocks,1)
            finally:live.close()

    def test_background_render_task(self):
        import threading
        from live import start_render_task
        gate=threading.Event()
        entered=threading.Event()
        def render(v):
            entered.set()
            if not gate.wait(5):raise RuntimeError("Test timeout")
            return v+1
        future=start_render_task(render,41)
        try:
            self.assertTrue(entered.wait(2))
            self.assertFalse(future.done())
        finally:gate.set()
        self.assertEqual(future.result(timeout=5),42)
        def fail():raise ValueError("Invalid WAV")
        with self.assertRaisesRegex(ValueError,"Invalid WAV"):
            start_render_task(fail).result(timeout=5)
    def test_offline_preview(self):
        import tempfile,wave
        from pathlib import Path
        from live import render_clip,export_clip
        n=480*101+17
        data=array.array("h",[int(10000*math.sin(2*math.pi*220*i/48000)) for i in range(n)]).tobytes()
        dry=("Dry",0,0,0,0,0);classic=("Bass",4,-5,-3,0,0);other=("Robot",4,4,2,0,1)
        self.assertEqual(render_clip(LIB,data,dry,gain=1),data)
        self.assertEqual(render_clip(LIB,data,dry,gain=0),bytes(len(data)))
        z=render_clip(LIB,data,classic,(other,35),.5)
        self.assertEqual(len(z),len(data));self.assertTrue(any(z))
        self.assertLessEqual(max(abs(v) for v in array.array("h",z)),16384)
        from features import effective_preset,effective_blend
        tracked=render_clip(LIB,data,effective_preset(classic,"tracked"),effective_blend((other,35),"tracked"),.5)
        self.assertEqual(len(tracked),len(data));self.assertTrue(any(tracked))
        studio=render_clip(LIB,data,effective_preset(classic,"studio"),effective_blend((other,35),"studio"),.5)
        self.assertEqual(len(studio),len(data));self.assertTrue(any(studio))
        balanced=render_clip(LIB,data,effective_preset(classic,"balanced"),effective_blend((other,35),"balanced"),.5)
        self.assertEqual(len(balanced),len(data));self.assertTrue(any(balanced))
        self.assertLessEqual(max(abs(v) for v in array.array("h",balanced)),16384)
        for mode,delay in ((10,90),(11,100)):
            with Engine(LIB,mode) as engine:self.assertEqual(engine.delay_ms,delay)
        self.assertLessEqual(max(abs(v) for v in array.array("h",studio)),16384)
        self.assertLessEqual(max(abs(v) for v in array.array("h",tracked)),16384)
        with self.assertRaises(ValueError):render_clip(LIB,data,effective_preset(classic,"tracked"),(other,35))
        with self.assertRaises(ValueError):render_clip(LIB,data,dry,(other,50))
        with self.assertRaises(ValueError):render_clip(LIB,data,classic,gain=float("nan"))
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/"source.wav";out=Path(d)/"result.wav"
            with wave.open(str(src),"wb") as w:
                w.setparams((1,2,48000,0,"NONE",""));w.writeframes(data)
            self.assertEqual(export_clip(LIB,src,out,dry,gain=1),n)
            with wave.open(str(out),"rb") as w:
                self.assertEqual((w.getnchannels(),w.getframerate(),w.getnframes()),(1,48000,n))
                self.assertEqual(w.readframes(n),data)
            original=src.read_bytes();saved=out.read_bytes()
            with self.assertRaises(ValueError):export_clip(LIB,src,src,dry)
            with self.assertRaises(ValueError):export_clip(LIB,src,out,dry,(other,50))
            self.assertEqual(src.read_bytes(),original);self.assertEqual(out.read_bytes(),saved)
    def test_quick_audition_sequential_capture_playback(self):
        from live import quick_audition
        from unittest.mock import Mock
        events=[];active=set()
        data=array.array("h",[4000]*FRAME).tobytes()
        class Stream:
            def __init__(self,kind):self.kind=kind
            def __enter__(self):
                self_outer.assertFalse(active)
                active.add(self.kind);events.append(self.kind+" open");return self
            def __exit__(self,*exc):
                active.remove(self.kind);events.append(self.kind+" close")
            def read(self,n):return data,False
            def write(self,b):
                self_outer.assertEqual(active,{"output"})
                self_outer.assertEqual(len(b),FRAME*4)
                x=array.array("h",b)
                self_outer.assertEqual(x[::2],x[1::2])
                self_outer.assertLessEqual(max(abs(v) for v in x),1001)
                return False
            def abort(self,ignore_errors=True):events.append("abort")
        self_outer=self
        audio=Mock();audio.PortAudioError=RuntimeError
        audio.RawInputStream.side_effect=lambda **kw:Stream("input")
        audio.RawOutputStream.side_effect=lambda **kw:Stream("output")
        audio.check_output_settings.side_effect=[RuntimeError("stereo only"),None]
        report=quick_audition(LIB,("Original",0,0,0,0,0),None,1,None,0,1,lambda:False,audio=audio)
        self.assertEqual(report,{"seconds":3.0,"input_peak":4000})
        self.assertEqual(events,["input open","input close","output open","output close"])
        self.assertFalse(active)
        audio.reset_mock()
        with self.assertRaises(InterruptedError):
            quick_audition(LIB,("Original",0,0,0,0,0),None,1,None,0,1,lambda:True,audio=audio)
        audio.RawInputStream.assert_not_called();audio.RawOutputStream.assert_not_called()

    def test_quick_audition_ab_same_source_and_gain(self):
        import tempfile,wave,math
        from pathlib import Path
        from live import quick_audition,render_clip
        from unittest.mock import Mock
        pcm=array.array("h",(round(5000*math.sin(2*math.pi*123*i/48000)) for i in range(48000))).tobytes()
        fast=("Bass",4,-5,-3,0,0);balanced=("Bass",10,-5,-3,0,0)
        collected=[]
        class Output:
            def __enter__(self):return self
            def __exit__(self,*exc):pass
            def write(self,block):collected.append(bytes(block));return False
            def abort(self,ignore_errors=True):pass
        audio=Mock();audio.PortAudioError=RuntimeError
        audio.RawOutputStream.return_value=Output()
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"speech.wav"
            with wave.open(str(source),"wb") as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(48000);w.writeframes(pcm)
            report=quick_audition(LIB,fast,None,1,source,None,1,lambda:False,audio=audio,comparison=balanced)
            a=render_clip(LIB,pcm,fast,None,.25)
            b=render_clip(LIB,pcm,balanced,None,.25)
            self.assertNotEqual(a,b)
            self.assertEqual(b"".join(collected),a+bytes(28800*2)+b)
            self.assertAlmostEqual(report["comparison_seconds"],2.6)
            audio.RawInputStream.assert_not_called()
            self.assertEqual(audio.RawOutputStream.call_count,1)
            collected.clear()
            ultra=("Bass",12,-5,-3,0,0)
            report=quick_audition(LIB,ultra,None,1,source,None,1,lambda:False,audio=audio,comparison=fast)
            self.assertEqual(b"".join(collected),render_clip(LIB,pcm,ultra,None,.25)+bytes(28800*2)+a)
            self.assertAlmostEqual(report["comparison_seconds"],2.6)
            collected.clear()
            orig=("Йода · стиль",4,2,-3.5,0,12);alt=("Йода · проба",4,1,-4,0,12)
            report=quick_audition(LIB,orig,None,1,source,None,1,lambda:False,audio=audio,comparison=alt,comparison_kind="variant")
            self.assertAlmostEqual(report["comparison_seconds"],2.6)
            self.assertEqual(b"".join(collected),render_clip(LIB,pcm,orig,None,.25)+bytes(28800*2)+render_clip(LIB,pcm,alt,None,.25))
            with self.assertRaises(ValueError):quick_audition(LIB,orig,None,1,source,None,1,lambda:False,audio=audio,comparison=alt)
            with self.assertRaises(ValueError):quick_audition(LIB,orig,None,1,source,None,1,lambda:False,audio=audio,comparison=alt[:1]+(12,)+alt[2:],comparison_kind="variant")
            with self.assertRaises(ValueError):
                quick_audition(LIB,fast,None,1,source,None,1,lambda:False,audio=audio,
                    comparison=("Bass",10,-7,-3,0,0))
    def test_recorded_character_ab_one_capture(self):
        from live import quick_audition,render_clip
        from unittest.mock import Mock
        events=[];pcm=array.array("h",[4000]*FRAME).tobytes();collected=[]
        class Input:
            def __enter__(self):events.append("mic open");return self
            def __exit__(self,*exc):events.append("mic closed")
            def read(self,n):return pcm,False
        class Output:
            def __enter__(self):
                self_outer.assertEqual(events,["mic open","mic closed"]);events.append("output open");return self
            def __exit__(self,*exc):events.append("output closed")
            def write(self,b):collected.append(bytes(b));return False
        self_outer=self;audio=Mock();audio.PortAudioError=RuntimeError
        audio.RawInputStream.return_value=Input();audio.RawOutputStream.return_value=Output()
        orig=("Йода · стиль",4,2,-3.5,0,12);alt=("Йода · проба",4,1,-4,0,12)
        report=quick_audition(LIB,orig,None,1,None,0,1,lambda:False,audio=audio,comparison=alt,comparison_kind="variant")
        source=pcm*300
        self.assertEqual(b"".join(collected),render_clip(LIB,source,orig,None,.25)+bytes(28800*2)+render_clip(LIB,source,alt,None,.25))
        self.assertEqual(events,["mic open","mic closed","output open","output closed"])
        self.assertAlmostEqual(report["comparison_seconds"],6.6)
        self.assertEqual(report["input_peak"],4000)
        audio.RawInputStream.assert_called_once();audio.RawOutputStream.assert_called_once()
        with self.assertRaises(ValueError):quick_audition(LIB,orig,None,1,None,None,1,lambda:False,audio=audio,comparison=alt,comparison_kind="variant")
    def test_stock_parameter_retune_ab(self):
        from live import quick_audition,render_clip
        from voice_quality import ROUND3,ROUND4
        from unittest.mock import Mock,patch
        pcm=array.array("h",[int(8000*math.sin(2*math.pi*155*i/48000)) for i in range(48000)]).tobytes()
        audio=Mock();audio.PortAudioError=RuntimeError
        collected=[]
        class Output:
            def __enter__(self):return self
            def __exit__(self,*exc):pass
            def write(self,b):collected.append(bytes(b));return False
        audio.RawOutputStream.return_value=Output()
        with patch("live.load_clip",return_value=pcm):
            for old,new in (ROUND3[0],)+ROUND4:
                collected.clear()
                report=quick_audition(LIB,old,None,1,"fixture.wav",None,1,lambda:False,audio=audio,comparison=new,comparison_kind="retune")
                self.assertAlmostEqual(report["comparison_seconds"],2.6)
                self.assertEqual(b"".join(collected),render_clip(LIB,pcm,old,None,.25)+bytes(28800*2)+render_clip(LIB,pcm,new,None,.25))
                audio.RawInputStream.assert_not_called()
                self.assertNotEqual(render_clip(LIB,pcm,old,None,.25),render_clip(LIB,pcm,new,None,.25))
                for bad in (old,("Other",)+new[1:],new[:1]+(12,)+new[2:],new[:4]+(.5,)+new[5:]):
                    with self.assertRaises(ValueError):
                        quick_audition(LIB,old,None,1,"fixture.wav",None,1,lambda:False,audio=audio,comparison=bad,comparison_kind="retune")
    def test_retuned_robot_and_retro_keep_direct_speech(self):
        from live import render_clip
        pcm=array.array("h",[int(8000*math.sin(2*math.pi*173*i/48000)+2000*math.sin(2*math.pi*1700*i/48000)) for i in range(48000)]).tobytes()
        dry=render_clip(LIB,pcm,("plain",4,0,0,0,0),None,.5)
        reference=array.array("h",dry)
        for old,new in ((1,13),(3,14)):
            before=array.array("h",render_clip(LIB,pcm,("fx",4,0,0,0,old),None,.5))
            after=array.array("h",render_clip(LIB,pcm,("fx",4,0,0,0,new),None,.5))
            self.assertEqual(len(before),len(reference));self.assertEqual(len(after),len(reference))
            self.assertNotEqual(before,after)
            self.assertLess(sum((x-y)**2 for x,y in zip(reference,after)),sum((x-y)**2 for x,y in zip(reference,before)))
            self.assertLessEqual(max(abs(v) for v in after),16384)
    def test_render_cancel_between_blocks(self):
        from live import render_clip
        data=bytes(48000*2)
        calls=0
        def cancel():
            nonlocal calls
            calls+=1
            return calls>=4
        with self.assertRaises(InterruptedError):
            render_clip(LIB,data,("Original",0,0,0,0,0),cancel=cancel)
        self.assertEqual(calls,4)
    def test_close(self):
        engine=Engine(LIB,0);engine.close();engine.close()
        with self.assertRaises(RuntimeError):engine.process(bytes(960),bytearray(960),1)
if __name__=="__main__":unittest.main()
