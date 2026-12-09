import array
import json
from pathlib import Path
import tempfile
import unittest
import wave
from features import *

class FeatureTests(unittest.TestCase):
    def test_live_device_health(self):
        from live import Live
        from threading import Event
        from types import SimpleNamespace
        class Broken:
            @property
            def active(self):raise OSError("device removed")
        def session(main,monitor=None,enabled=False):
            l=Live.__new__(Live)
            l.error=l.monitor_error=None
            l._close_failure=None;l.route_guard=None
            l.stop_event=Event()
            l.stream=main;l.monitor_stream=monitor
            l._output_state=(False,object() if enabled else None)
            return l
        for main in (None,SimpleNamespace(active=False),Broken()):
            with self.subTest(main=main):
                l=session(main)
                error,monitor_error=l.health()
                self.assertTrue(error);self.assertIsNone(monitor_error)
                self.assertTrue(l.stop_event.is_set())
                l.stream=SimpleNamespace(active=True)
                self.assertEqual(l.health(),(error,None))
        for monitor in (None,SimpleNamespace(active=False),Broken()):
            with self.subTest(monitor=monitor):
                l=session(SimpleNamespace(active=True),monitor,True)
                error,monitor_error=l.health()
                self.assertIsNone(error);self.assertTrue(monitor_error)
                self.assertFalse(l.stop_event.is_set())
                l.monitor_stream=SimpleNamespace(active=True)
                self.assertEqual(l.health(),(None,monitor_error))
                l.stream=Broken()
                self.assertTrue(l.health()[0])
                self.assertTrue(l.stop_event.is_set())
        l=session(SimpleNamespace(active=True),Broken(),False)
        for _ in range(1000):
            self.assertEqual(l.health(),(None,None))
        self.assertFalse(l.stop_event.is_set())
        l=session(SimpleNamespace(active=True),SimpleNamespace(active=True),True)
        self.assertEqual(l.health(),(None,None))
        l.error="DSP callback failed";l.monitor_error="Monitor callback failed"
        self.assertEqual(l.health(),("DSP callback failed","Monitor callback failed"))
        self.assertTrue(l.stop_event.is_set())

    def test_measured_hints(self):
        bass=("Глубокий бас",4,-5,-3,0,0)
        vader=("Дарт Вейдер · стиль",4,-7,-3,0,10)
        self.assertEqual(tested_profile_hint(bass)[0],"tracked")
        self.assertEqual(tested_profile_hint(vader)[0],"fast")
        self.assertIsNone(tested_profile_hint(("Глубокий бас",4,-4,-3,0,0)))
        self.assertIsNone(tested_profile_hint(("Дарт Вейдер · стиль",4,-7,-3,0,0)))
        self.assertIsNone(tested_profile_hint(("Робот",4,-2,-1,0,1)))
    def test_dsp_labels(self):
        self.assertEqual(len(DSP_MODE_INFO),14)
        self.assertEqual(dsp_mode_label(8),"F0 · DSP 50 мс")
        self.assertEqual(dsp_mode_label(11),"Баланс + очистка · DSP 100 мс")
        self.assertEqual(dsp_mode_label(12),"Минимальная задержка · DSP 20 мс")
        self.assertEqual(dsp_mode_label(13),"Минимальная задержка + очистка · DSP 30 мс")
        for invalid in (-1,14,True,"4"):
            with self.assertRaises(ValueError):dsp_mode_label(invalid)
    def test_effective_f0_mode(self):
        a=("Bass",4,-5,-3,0,0);b=("Robot",4,4,2,0,1)
        self.assertEqual(effective_preset(a,"fast"),a)
        self.assertEqual(effective_preset(a,"tracked"),("Bass",8,-5,-3,0,0))
        for mode in range(14):
            p=("QA",mode,0,0,0,0)
            self.assertEqual(effective_preset(p,"tracked")[1],{4:8,5:9}.get(mode,mode))
        self.assertEqual(effective_blend((b,35),"tracked"),(("Robot",8,4,2,0,1),35))
        self.assertIsNone(effective_blend(None,"tracked"))
        self.assertTrue(live_voice_choice(a,("Tracked",8,0,0,0,0),"tracked"))
        self.assertFalse(live_voice_choice(a,("Tracked",8,0,0,0,0)))
        self.assertFalse(live_voice_choice(a,("Hybrid",5,0,0,0,0),"tracked"))
        for mode in range(14):
            p=("QA",mode,0,0,0,0)
            self.assertEqual(effective_preset(p,"studio")[1],{4:2,5:3}.get(mode,mode))
        self.assertEqual(effective_blend((b,35),"studio")[0][1],2)
        for mode in range(14):
            self.assertEqual(effective_preset(("QA",mode,0,0,0,0),"balanced")[1],{4:10,5:11}.get(mode,mode))
        self.assertEqual(mixer_candidates([a,b],a,"balanced"),[a,b])
        for mode in range(14):
            p=("QA",mode,0,0,0,0)
            self.assertEqual(effective_preset(p,"ultra")[1],mode if mode<2 or mode>=12 else 12+mode%2)
        self.assertEqual(mixer_candidates([a,b],a,"ultra"),[a,b])
        self.assertIsNone(compatible_blend(a,(("Clean",5,0,0,1,0),35),"ultra"))
        blend=(b,35)
        for profile in DSP_PROFILES:self.assertEqual(compatible_blend(a,blend,profile),blend)
        self.assertIsNone(compatible_blend(("Dry",0,0,0,0,0),blend))
        self.assertIsNone(compatible_blend(a,(("Gentle",8,-3.75,-2.25,0,0),35),"balanced"))
        self.assertIsNone(compatible_blend(a,None))
        with self.assertRaises(ValueError):compatible_blend(a,(b,101))
        self.assertTrue(live_voice_choice(a,("Studio",2,0,0,0,0),"studio"))
        with self.assertRaises(ValueError):effective_preset(a,"invalid")
        gentle=("Gentle",8,-3.75,-2.25,0,0)
        self.assertEqual(mixer_candidates([a,b,gentle],gentle,"fast"),[gentle])
        self.assertEqual(mixer_candidates([a,b,gentle],gentle,"tracked"),[a,b,gentle])
        self.assertEqual(mixer_candidates([a,b,gentle],a,"studio"),[a,b])
        self.assertEqual(mixer_candidates([a,b,gentle],("Dry",0,0,0,0,0)),[])
    def test_low_pitch_hint(self):
        from features import pitch_quality_hint
        p=("Демон",4,-8,-4,0,6)
        self.assertIn("Баланс",pitch_quality_hint(p,"fast"))
        self.assertIn("90 мс",pitch_quality_hint(p,"ultra"))
        self.assertIsNone(pitch_quality_hint(p,"balanced"))
        self.assertIsNone(pitch_quality_hint(("Демон",4,-7,-4,0,6),"fast"))
    def test_existing_voice_retunes(self):
        import ast
        from voice_quality import BASELINE, ROUND3, ROUND4, retuned_pairs, latest_retuned_pairs, find_retune
        tree=ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        catalog=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PRESETS" for t in n.targets))
        self.assertEqual(len(catalog),56)
        pairs=retuned_pairs(catalog)
        self.assertEqual(len(pairs),16)
        self.assertEqual(len({before[0] for before,_ in pairs}),16)
        for before,after in pairs:
            self.assertEqual(before[:2],after[:2])
            self.assertEqual(before[4],after[4])
            self.assertNotEqual(before[2:],after[2:])
            self.assertEqual(find_retune(after,catalog),(before,after))
        self.assertEqual(len(BASELINE),9)
        self.assertEqual(latest_retuned_pairs(catalog),list(ROUND4))
        self.assertEqual(len(ROUND4),4)
        for before,after in ROUND4:
            self.assertNotEqual(before[2:4]!=after[2:4],before[5]!=after[5])
        self.assertEqual(len(ROUND3),5)
        for before,after in ROUND3:
            self.assertEqual(before[4:],after[4:])
            self.assertNotEqual(before[2:4],after[2:4])
        corrupt=list(catalog)
        i=corrupt.index(ROUND3[0][1]);corrupt[i]=ROUND3[0][0]
        with self.assertRaises(ValueError):retuned_pairs(corrupt)
    def test_character_variants(self):
        import ast
        tree=ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        catalog=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PRESETS" for t in n.targets))
        variants=[p for p in catalog if p[0].endswith(" · проба")]
        self.assertEqual(len(variants),6)
        for v in variants:
            a,b=character_variant_pair(v,catalog)
            self.assertEqual(b,v);self.assertEqual(character_variant_pair(a,catalog),(a,b))
            for profile in DSP_PROFILES:self.assertEqual(effective_preset(a,profile)[1],effective_preset(b,profile)[1])
        helium=("Гелий",4,10,5.5,0,0);trial=("Гелий · проба",4,10,2.5,0,0)
        self.assertEqual(character_variant_pair(helium,catalog),(helium,trial))
        self.assertEqual(character_variant_pair(trial,catalog),(helium,trial))
        self.assertIsNone(character_variant_pair(("Гелий · проба",4,9,2.5,0,0),catalog))
        from features import tested_profile_hint
        self.assertEqual(tested_profile_hint(helium)[0],"fast")
        self.assertEqual(tested_profile_hint(trial)[0],"fast")
        self.assertIsNone(character_variant_pair(catalog[0],catalog))
        self.assertIsNone(character_variant_pair(variants[0],variants))
    def test_gallery_coverage_tracks_catalog(self):
        import ast
        from character_gallery import gallery_pairs,check_coverage
        tree=ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        catalog=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PRESETS" for t in n.targets))
        pairs=gallery_pairs(catalog)
        self.assertEqual(len(pairs),6)
        names=[a[0] for a,_ in pairs]
        self.assertIn("Гелий",names)
        profiles=("fast","balanced","ultra")
        rows=[{"source":i,"name":name,"profile":profile} for i in range(2) for name in names for profile in profiles]
        self.assertEqual(len(rows),36)
        check_coverage(rows,2,names,profiles)
        for invalid in (rows[:-1],rows[:-1]+[rows[0]],rows+[rows[0]]):
            with self.assertRaises(ValueError):check_coverage(invalid,2,names,profiles)
        with self.assertRaises(ValueError):gallery_pairs([p for p in catalog if p[0]!="Гелий"])
        with self.assertRaises(ValueError):gallery_pairs(list(catalog)+[pairs[-1][1]])
    def test_preset_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"presets.json"
            values=[("Голос "+str(i),5,-2,3,.6,i%15) for i in range(64)]
            save_presets(p,values)
            self.assertEqual(load_presets(p),values)
            old=p.read_bytes()
            for bad in [("bad",14,0,0,0,0),("bad",5,float("nan"),0,0,0),("bad",5,0,7,0,0),("bad",5,0,0,2,0),("bad",4,0,0,0,15),("bad",4,0,0,0,-1)]:
                with self.assertRaises(ValueError):save_presets(p,[bad])
            with self.assertRaises(ValueError):save_presets(p,[values[0],values[0]])
            self.assertEqual(p.read_bytes(),old)
    def test_favorites_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"favorites.json"
            self.assertEqual(load_favorites(p),set())
            save_favorites(p,["Бас","VADER","бас"])
            self.assertEqual(load_favorites(p),{"бас","vader"})
            old=p.read_bytes()
            for invalid in ([1],[""],["a\n"],["x"*49],["x"]*129):
                with self.assertRaises(ValueError):save_favorites(p,invalid)
                self.assertEqual(p.read_bytes(),old)
            p.write_text("{}")
            with self.assertRaises(ValueError):load_favorites(p)
    def test_clip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"clip.wav"
            with wave.open(str(p),"wb") as w:
                w.setparams((2,2,48000,0,"NONE",""))
                w.writeframes(array.array("h",[2000,-1000]*500).tobytes())
            self.assertEqual(array.array("h",load_clip(p)).tolist(),[500]*500)
            with wave.open(str(p),"wb") as w:
                w.setparams((1,2,44100,0,"NONE",""));w.writeframes(bytes(960))
            self.assertEqual(len(load_clip(p)),2*round(480*48000/44100))
            with wave.open(str(p),"wb") as w:
                w.setparams((1,2,12345,0,"NONE",""));w.writeframes(bytes(960))
            with self.assertRaises(ValueError):load_clip(p)
    def test_clip_cancel_and_accelerated_dot(self):
        from unittest.mock import patch
        import time
        samples=array.array("h",(round(15000*math.sin(2*math.pi*1234*i/44100)) for i in range(44100)))
        start=time.perf_counter()
        with patch.object(math,"sumprod",None,create=True):
            reference=resample_clip(samples,44100)
        old=time.perf_counter()-start
        start=time.perf_counter()
        accelerated=resample_clip(samples,44100)
        new=time.perf_counter()-start
        self.assertEqual(len(reference),len(accelerated))
        self.assertLessEqual(max(abs(x-y) for x,y in zip(reference,accelerated)),1)
        print(f"RESAMPLE_COMPARE old_ms={old*1000:.2f} new_ms={new*1000:.2f} native_dot={hasattr(math,'sumprod')}")
        calls=0
        def cancelled():
            nonlocal calls
            calls+=1
            return calls>=5
        with self.assertRaises(InterruptedError):resample_clip(samples,44100,cancel=cancelled)
        self.assertEqual(calls,5)
        with self.assertRaises(InterruptedError):resample_clip(samples,48000,cancel=lambda:True)
    def test_resample_clip(self):
        for rate in CLIP_RATES:
            for n in (1,37,rate//20):
                s=array.array("h",[1234])*n
                out=resample_clip(s,rate)
                self.assertEqual(len(out),max(1,(n*48000+rate//2)//rate))
                self.assertEqual(set(out),{1234})
        original=array.array("h",[-32768,32767,0,123])
        self.assertIs(resample_clip(original,48000),original)
        def tone(rate,hz):
            return array.array("h",(round(10000*math.sin(2*math.pi*hz*i/rate)) for i in range(rate//4)))
        def rms(x):
            x=x[200:-200];return math.sqrt(sum(v*v for v in x)/len(x))
        for rate in (8000,16000,44100,96000):
            y=resample_clip(tone(rate,1000),rate)
            self.assertEqual(len(y),12000)
            self.assertAlmostEqual(rms(y),7071,delta=100)
        # 32 kHz would alias into audible 16 kHz after naive 96→48 kHz conversion.
        alias=resample_clip(tone(96000,32000),96000)
        self.assertLess(rms(alias),100)
        with self.assertRaises(ValueError):resample_clip(array.array("h",[1]),12345)
    def test_mix(self):
        b=Soundboard();clip=array.array("h",[20000]*1000).tobytes()
        for ch in (1,2):
            b.play(clip,.5)
            blocks=[]
            for _ in range(4):
                out=bytearray(FRAME*ch*2);b.mix(out,ch);blocks.extend(array.array("h",out)[::ch])
            self.assertLess(blocks[0],100);self.assertEqual(blocks[300],10000)
            self.assertEqual(blocks[1000:], [0]*(1920-1000))
            b.play(clip,.5);out=bytearray(array.array("h",[32000]*(FRAME*ch)).tobytes());b.mix(out,ch)
            self.assertEqual(max(array.array("h",out)),32767)
            b.stop();out=bytearray(FRAME*ch*2);b.mix(out,ch);self.assertFalse(any(out))
        with self.assertRaises(ValueError):b.play(b"1")
        with self.assertRaises(ValueError):b.play(clip,1)
    def test_soundboard_headroom_preserves_voice_and_stereo(self):
        for channels in (1,2):
            for sign in (-1,1):
                with self.subTest(channels=channels,sign=sign):
                    b=Soundboard()
                    clip=array.array("h",[sign*(10000+20*(i%FRAME)) for i in range(FRAME*5)]).tobytes()
                    b.play(clip,.5)
                    voice=array.array("h",([sign*32000] if channels==1 else [sign*32000,sign*1000])*FRAME)
                    out=bytearray(voice.tobytes())
                    b.mix(out,channels)
                    mixed=array.array("h",out)
                    delta=[a-v for a,v in zip(mixed,voice)]
                    self.assertTrue(all(0<=sign*d<=768 for d in delta))
                    self.assertGreater(len(set(delta[::channels])),20)
                    if channels==2:self.assertEqual(delta[::2],delta[1::2])
                    limited=b.clip_gain
                    self.assertLess(limited,.1)
                    out=bytearray(FRAME*channels*2)
                    b.mix(out,channels)
                    self.assertAlmostEqual(b.clip_gain,limited+.1)
                    self.assertTrue(any(out))
                    b.stop()
                    out=bytearray(voice.tobytes())
                    b.mix(out,channels)
                    self.assertEqual(out,voice.tobytes())
    def test_soundboard_random_headroom_stress(self):
        import random
        rng=random.Random(42)
        for channels in (1,2):
            b=Soundboard()
            for _ in range(50):
                clip=array.array("h",(rng.randint(-32768,32767) for _ in range(FRAME*3+13)))
                b.play(clip.tobytes(),.5)
                for _ in range(4):
                    voice=array.array("h",(rng.randint(-32768,32767) for _ in range(FRAME*channels)))
                    out=bytearray(voice.tobytes())
                    b.mix(out,channels)
                    delta=[a-v for a,v in zip(array.array("h",out),voice)]
                    if channels==2:self.assertEqual(delta[::2],delta[1::2])
                    self.assertTrue(all(abs(v)<=16384 for v in delta))
                    self.assertTrue(0<=b.clip_gain<=1)
    def test_master_gain_controls_soundboard(self):
        clip=array.array("h",[20000]*1000).tobytes()
        for channels in (1,2):
            b=Soundboard()
            b.play(clip,.5)
            out=bytearray(FRAME*channels*2)
            b.mix(out,channels,master_gain=0)
            self.assertFalse(any(out))
            self.assertEqual(b.position,FRAME)
            b.mix(out,channels,master_gain=.5)
            self.assertEqual(max(array.array("h",out)),5000)
            self.assertEqual(b.position,FRAME*2)
            b.play(clip,.5)
            with self.assertRaises(ValueError):
                b.mix(out,channels,master_gain=float("nan"))
    def test_blend_pcm(self):
        a=array.array("h",[32767,-32768,1000,-1000]);b=array.array("h",[-32768,32767,3000,-3000])
        blend_pcm16(a,b,25);self.assertEqual(a.tolist(),[16383,-16384,1500,-1500])
        blend_pcm16(a,b,100);self.assertEqual(a.tolist(),b.tolist())
        blend_pcm16(a,b,0);self.assertEqual(a.tolist(),b.tolist())
        with self.assertRaises(ValueError):blend_pcm16(a,b,101)
        with self.assertRaises(ValueError):blend_pcm16(a,b[:1],50)
    def test_ramp_blend(self):
        for ch in (1,2):
            a=array.array("h",[10000]*(FRAME*ch));b=array.array("h",[-10000]*(FRAME*ch))
            ramp_blend_pcm16(a,b,ch,0,100)
            self.assertLessEqual(abs(a[0]-10000),42)
            self.assertEqual(a[-1],-10000)
            self.assertTrue(all(x>=y for x,y in zip(a,a[1:])))
            if ch==2:self.assertEqual(a[::2],a[1::2])
            with self.assertRaises(ValueError):ramp_blend_pcm16(a,b,ch,0,101)
        a=array.array("h",[0]*4);b=array.array("h",[100]*4)
        ramp_blend_pcm16(a,b,1,25,25);self.assertEqual(a.tolist(),[25]*4)
    def test_monitor_buffer(self):
        for src in (1,2):
            for dst in (1,2):
                q=MonitorBuffer(src,dst,capacity=6,prime=2)
                block=lambda n:array.array("h",[n]*(FRAME*src)).tobytes()
                self.assertEqual(q.pull(),q.silence)
                q.push(block(2000));self.assertEqual(q.pull(),q.silence)
                q.push(block(4000))
                self.assertEqual(array.array("h",q.pull()).tolist(),[1000]*(FRAME*dst))
                self.assertEqual(array.array("h",q.pull()).tolist(),[2000]*(FRAME*dst))
                self.assertEqual(q.pull(),q.silence);self.assertEqual(q.underruns,1)
                for k in range(1000):q.push(block(k*2))
                self.assertEqual(len(q.queue),6);self.assertEqual(q.overruns,994)
                self.assertEqual(array.array("h",q.pull())[0],994)
                with self.assertRaises(ValueError):q.push(bytes(2))
    def test_monitor_choices(self):
        rows=[(0,"XLR mic",1,"WASAPI",1,0),(1,"CABLE Input",1,"WASAPI",0,2),
              (2,"Headphones",1,"WASAPI",0,2),(3,"Speakers",1,"WASAPI",0,2),
              (4,"Virtual Headset",1,"WASAPI",0,2),(5,"Headset",2,"MME",0,2)]
        self.assertEqual(monitor_choices(rows,0,1),[2])
        self.assertEqual(monitor_choices(rows,0,2),[])
        rows += [(6,"Speakers (USB XLR Interface)",1,"WASAPI",0,2),(7,"VoiceMeeter Input",1,"WASAPI",0,2),(8,"Stereo Mix",1,"WASAPI",0,2)]
        self.assertEqual(monitor_choices(rows,0,1,manual=True),[2,3,6])
        self.assertEqual(monitor_choices(rows,0,6,manual=True),[2,3])
        self.assertEqual(monitor_choices(rows,99,1,manual=True),[])
    def test_voice_search(self):
        self.assertTrue(voice_matches("Дарт Вейдер · стиль","darth vader"))
        self.assertTrue(voice_matches("Годзё · стиль","годзе"))
        self.assertTrue(voice_matches("Геральт · стиль","witcher геральт"))
        self.assertFalse(voice_matches("Робот","vader"))
        self.assertTrue(voice_matches("Свой голос",""))
    def test_device_catalog(self):
        raw=[{"name":"USB Mic","hostapi":0,"max_input_channels":1,"max_output_channels":0},
             {"name":"CABLE Input","hostapi":0,"max_input_channels":0,"max_output_channels":2},
             {"name":"CABLE Output","hostapi":0,"max_input_channels":2,"max_output_channels":0},
             {"name":"Headphones","hostapi":0,"max_input_channels":0,"max_output_channels":2},
             {"name":"CABLE Output","hostapi":1,"max_input_channels":2,"max_output_channels":0}]
        rows,inputs,outputs=device_catalog(raw,[{"name":"WASAPI"},{"name":"MME"}],(0,3))
        self.assertEqual(len(inputs),3);self.assertEqual(len(outputs),2)
        self.assertEqual(next(k for k,v in inputs.items() if v==0),"Системный · USB Mic · WASAPI · #0")
        self.assertEqual(discord_output(rows,0),(1,"CABLE Output"))
        self.assertIsNone(discord_output(rows,2))
        self.assertIsNone(discord_output(rows[:2],0))
        self.assertIsNone(discord_output(rows+[(5,"CABLE Output",0,"WASAPI",2,0)],0))
        for _ in range(1000):
            self.assertEqual(discord_output(rows,0),(1,"CABLE Output"))
    def test_classic_catalog_avoids_rnnoise(self):
        import ast
        tree=ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        catalog=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="PRESETS" for t in n.targets))
        self.assertEqual(catalog[0][1],0)
        self.assertEqual(catalog[1][1],1)
        for p in catalog[2:]:
            self.assertEqual(p[4],0,p[0])
            self.assertEqual(p[1],8 if p[0]=="Мягкий бас · F0" else 4,p[0])
        self.assertIn(("Мягкий бас · F0",8,-3.75,-2.25,0,0),catalog)
    def test_discord_actionable_diagnostics(self):
        mic=(0,"USB Mic",0,"WASAPI",1,0)
        self.assertIn("не обнаружен",discord_diagnostic([mic],0))
        pair=[(1,"CABLE Input",1,"MME",0,2),(2,"CABLE Output",1,"MME",2,0)]
        alt=(3,"USB Mic",1,"MME",1,0)
        rows=[mic,*pair,alt]
        self.assertIn("USB Mic · MME · #3",discord_diagnostic(rows,0))
        self.assertIsNone(discord_output(rows,0))
        self.assertEqual(discord_output(rows,3),(1,"CABLE Output"))
        self.assertIn("полной однозначной",discord_diagnostic([mic,*pair],0))
        self.assertIn("физический",discord_diagnostic(rows,2))
        virtual=(4,"Virtual Microphone",1,"MME",1,0)
        self.assertIsNone(discord_output(rows+[virtual],4))
        self.assertIn("физический",discord_diagnostic(rows+[virtual],4))
        rows += [(5,"CABLE-A Input",1,"MME",0,2),(6,"CABLE-A Output",1,"MME",2,0)]
        self.assertIn("несколько пар",discord_diagnostic(rows,3))
        self.assertEqual(discord_output(rows,3,5),(5,"CABLE-A Output"))

    def test_confirm_cable_route_peer_identity(self):
        rows=[(0,"USB Mic",0,"WASAPI",1,0),(1,"CABLE Input",0,"WASAPI",0,2),
              (2,"CABLE Output",0,"WASAPI",2,0),(3,"Headphones",0,"WASAPI",0,2)]
        self.assertEqual(confirm_cable_route(rows,rows,0,1),"CABLE Output")
        self.assertIsNone(confirm_cable_route(rows,rows,0,3))
        self.assertEqual(route_gain_limit(confirm_cable_route(rows,rows,0,1)),100)
        self.assertEqual(route_gain_limit(confirm_cable_route(rows,rows,0,3)),25)
        # Unrelated changes do not prevent an otherwise identical route.
        self.assertEqual(confirm_cable_route(rows,rows[:3],0,1),"CABLE Output")
        cases=(rows[:2], rows[:2]+[(2,"CABLE Output (changed)",0,"WASAPI",2,0)],
               rows+[(4,"CABLE Output",0,"WASAPI",2,0)],
               rows+[(4,"CABLE Input",0,"WASAPI",0,2)],
               rows[:2]+[(2,"CABLE Output",1,"MME",2,0)],
               rows[:2]+[(2,"CABLE Output",0,"WASAPI",1,0)])
        for current in cases:
            with self.subTest(current=current),self.assertRaises(ValueError):
                confirm_cable_route(rows,current,0,1)
        self.assertIsNone(discord_output(cases[3],0,1))
        with self.assertRaises(ValueError):
            confirm_cable_route(rows,rows[1:],0,1)

    def test_active_cable_route_revalidation(self):
        rows=[(0,"USB Mic",0,"WASAPI",1,0),(1,"CABLE Input",0,"WASAPI",0,2),(2,"CABLE Output",0,"WASAPI",2,0),(3,"Headphones",0,"WASAPI",0,2)]
        check_active_route(rows,rows,0,1,"CABLE Output",3)
        check_active_route(rows,rows[:3],0,1,"CABLE Output")
        for changed in (rows[:2],rows[:3],rows+[(4,"CABLE Output",0,"WASAPI",2,0)],rows[:3]+[(3,"Other headphones",0,"WASAPI",0,2)]):
            with self.assertRaises(ValueError):check_active_route(rows,changed,0,1,"CABLE Output",3)
        with self.assertRaises(ValueError):check_active_route(rows,rows,0,1,"Other Output",3)
    def test_multiple_cables_explicit_selection(self):
        rows=[(0,"XLR Interface",0,"WASAPI",2,0),(1,"CABLE Input",0,"WASAPI",0,2),(2,"CABLE Output",0,"WASAPI",2,0),(3,"CABLE-A Input",0,"WASAPI",0,2),(4,"CABLE-A Output",0,"WASAPI",2,0)]
        self.assertIsNone(discord_output(rows,0))
        self.assertEqual(discord_output(rows,0,3),(3,"CABLE-A Output"))
        self.assertEqual(discord_output(rows,0,1),(1,"CABLE Output"))
        self.assertIsNone(discord_output(rows,0,4))
    def test_live_voice_choice(self):
        a=("Bass",5,-5,-3,.75,0);b=("Robot",5,-2,-1,.6,1)
        self.assertTrue(live_voice_choice(a,b))
        self.assertFalse(live_voice_choice(a,("Dry",0,0,0,0,0)))
        self.assertFalse(live_voice_choice(a,("Clean",1,0,0,1,0)))
        for _ in range(1000):self.assertTrue(live_voice_choice(b,a))
    def test_own_lab_pair_and_cable_coexistence(self):
        rows=[(0,"USB Mic",0,"WASAPI",1,0),(1,"VoxForge Lab Input",0,"WASAPI",0,2),
              (2,"VoxForge Lab Microphone",0,"WASAPI",2,0),(3,"Headphones",0,"WASAPI",0,2)]
        self.assertEqual(discord_output(rows,0),(1,"VoxForge Lab Microphone"))
        self.assertEqual(confirm_cable_route(rows,rows,0,1),"VoxForge Lab Microphone")
        self.assertEqual(monitor_choices(rows,0,-1,manual=True),[3])
        self.assertFalse(physical_discord_source(rows[2]))
        self.assertIsNone(discord_output(rows,2))
        with self.assertRaises(ValueError):confirm_cable_route(rows,rows,2,3)
        with self.assertRaises(ValueError):confirm_cable_route(rows,rows[:2],0,1)
        both=rows+[(4,"CABLE Input",0,"WASAPI",0,2),(5,"CABLE Output",0,"WASAPI",2,0)]
        self.assertIsNone(discord_output(both,0))
        self.assertEqual(discord_output(both,0,1),(1,"VoxForge Lab Microphone"))
        self.assertEqual(discord_output(both,0,4),(4,"CABLE Output"))
        self.assertEqual(confirm_cable_route(both,both,0,4),"CABLE Output")
        self.assertIn("VoxForge Lab",discord_diagnostic(rows[:2],0))
    def test_route_memory(self):
        rows=[(0,"USB Mic",0,"WASAPI",1,0),(1,"Headphones",0,"WASAPI",0,2)]
        value={"input":route_key(rows[0]),"output":route_key(rows[1])}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"route.json"
            self.assertIsNone(load_route(p));save_route(p,value)
            self.assertEqual(load_route(p),value)
            shifted=[(10,*rows[0][1:]),(20,*rows[1][1:])]
            self.assertEqual(resolve_route(shifted,load_route(p)),(10,20))
            self.assertIsNone(resolve_route(shifted[:1],value))
            self.assertIsNone(resolve_route(shifted+[(11,*rows[0][1:])],value))
            self.assertIsNone(resolve_route([shifted[0],(20,"Headphones",1,"WASAPI",0,2)],value))
            old=p.read_bytes()
            with self.assertRaises(ValueError):save_route(p,{"input":value["input"],"output":value["input"]})
            self.assertEqual(p.read_bytes(),old)
            p.write_text("{}")
            with self.assertRaises(ValueError):load_route(p)
    def test_stress(self):
        b=Soundboard();clip=array.array("h",[-30000]*480).tobytes()
        for i in range(2000):
            b.play(clip,.25);out=bytearray(1920);b.mix(out,2);b.stop()
            self.assertEqual(array.array("h",out)[::2],array.array("h",out)[1::2])
if __name__=="__main__":unittest.main()
