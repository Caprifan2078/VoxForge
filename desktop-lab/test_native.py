import array
import math
import sys
import unittest
from native import Engine, FRAME

LIB=sys.argv.pop(1)
class DesktopDSP(unittest.TestCase):
    def test_bad_mode(self):
        with self.assertRaises(ValueError):Engine(LIB,12)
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
                def abort(self):self.active=False
                def close(self):self.active=False;self.closed=True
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
    def test_close(self):
        engine=Engine(LIB,0);engine.close();engine.close()
        with self.assertRaises(RuntimeError):engine.process(bytes(960),bytearray(960),1)
if __name__=="__main__":unittest.main()
