"""Run identical packaged-path contracts directly against both source helpers."""
import ast, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def helper(path):
    tree=ast.parse(path.read_text(encoding="utf-8"))
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="sibling_executable")
    scope={}
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(path),"exec"),scope)
    return scope["sibling_executable"]
class ModePaths(unittest.TestCase):
    def test_stop_releases_audio_before_catalog_failure(self):
        from types import SimpleNamespace
        tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
        node=next(m for n in tree.body if isinstance(n,ast.ClassDef)
                  for m in n.body if isinstance(m,ast.FunctionDef) and m.name=="stop")
        scope={}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"app.py","exec"),scope)
        events=[]
        def set_value(value):pass
        def fail_catalog(index):
            events.append("catalog")
            raise RuntimeError("widget destroyed")
        l=SimpleNamespace(close=lambda:events.append("audio closed"))
        app=SimpleNamespace(live=l,active_voice=1,visible_indices=[],idle_caption="idle",
            category=SimpleNamespace(set=set_value),search=SimpleNamespace(set=set_value),
            status=SimpleNamespace(set=set_value),telemetry=SimpleNamespace(set=set_value),
            update_catalog=fail_catalog)
        with self.assertRaisesRegex(RuntimeError,"widget destroyed"):scope["stop"](app)
        self.assertEqual(events,["audio closed","catalog"])
        self.assertIsNone(app.live);self.assertIsNone(app.active_voice)
    def test_stop_clears_session_even_if_status_fails(self):
        from types import SimpleNamespace
        tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
        node=next(m for n in tree.body if isinstance(n,ast.ClassDef)
                  for m in n.body if isinstance(m,ast.FunctionDef) and m.name=="stop")
        scope={}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"app.py","exec"),scope)
        for close_error in (False,True):
            events=[]
            def close():
                events.append("audio closed")
                if close_error:raise OSError("device removed")
            def status(value):
                events.append("status")
                raise RuntimeError("widget destroyed")
            app=SimpleNamespace(live=SimpleNamespace(close=close),active_voice=1,idle_caption="idle",
                                status=SimpleNamespace(set=status),telemetry=SimpleNamespace(set=lambda value:None))
            with self.assertRaisesRegex(RuntimeError,"widget destroyed"):scope["stop"](app)
            self.assertEqual(events,["audio closed","status"])
            self.assertIsNone(app.live);self.assertIsNone(app.active_voice)

    def test_poll_closes_audio_and_reschedules_on_ui_error(self):
        from types import SimpleNamespace
        tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
        node=next(m for n in tree.body if isinstance(n,ast.ClassDef)
                  for m in n.body if isinstance(m,ast.FunctionDef) and m.name=="poll")
        scope={}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"app.py","exec"),scope)
        events=[]
        class BrokenMeter:
            def __setitem__(self,key,value):raise RuntimeError("widget destroyed")
        app=SimpleNamespace(live=SimpleNamespace(health=lambda:(None,None),input_peak=.2),
                            meter=BrokenMeter(),root=SimpleNamespace(after=lambda ms,fn:events.append(("after",ms))))
        app.poll=lambda:scope["poll"](app)
        def stop():
            events.append("audio closed");app.live=None
            raise OSError("cleanup widget failed")
        app.stop=stop
        with self.assertRaisesRegex(RuntimeError,"widget destroyed"):app.poll()
        self.assertEqual(events,["audio closed",("after",250)])
        self.assertIsNone(app.live)

    def test_poll_keeps_status_and_updates_telemetry_only(self):
        from types import SimpleNamespace
        tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
        node=next(m for n in tree.body if isinstance(n,ast.ClassDef)
                  for m in n.body if isinstance(m,ast.FunctionDef) and m.name=="poll")
        scope={}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"app.py","exec"),scope)
        telemetry=[];status=[]
        live=SimpleNamespace(health=lambda:(None,None),input_peak=.2,
                             engine=SimpleNamespace(delay_ms=140),max_ms=1.25,xruns=0,
                             monitor_error=None,monitor_buffer=None,muted=False)
        app=SimpleNamespace(live=live,meter={},telemetry=SimpleNamespace(set=telemetry.append),
                            status=SimpleNamespace(set=status.append),idle_caption="idle",
                            root=SimpleNamespace(after=lambda ms,fn:None))
        app.poll=lambda:scope["poll"](app)
        app.poll()
        self.assertEqual(status,[])
        self.assertEqual(telemetry,["DSP 140 мс • обработка до 1.25 мс • сбои 0"])
        self.assertEqual(app.meter["value"],20)

    def test_change_profile_reports_actual_engine_delay(self):
        from types import SimpleNamespace
        from features import effective_preset, dsp_mode_label
        tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
        node=next(m for n in tree.body if isinstance(n,ast.ClassDef)
                  for m in n.body if isinstance(m,ast.FunctionDef) and m.name=="change_profile")
        scope={"effective_preset":effective_preset,"dsp_mode_label":dsp_mode_label}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"app.py","exec"),scope)
        presets=[("Оригинал",0,0,0,0,0),("Глубокий бас",4,-5,-3,0,0),("F0-голос",8,0,0,0,0)]
        def run(index,selection=(0,)):
            status=[]
            app=SimpleNamespace(live=None,wav_job=None,show_voice=lambda:None,
                profile_choice=SimpleNamespace(set=lambda v:None,get=lambda:"Студия"),
                profile_labels={"Студия":"studio"},dsp_profile="fast",
                preset=SimpleNamespace(curselection=lambda:selection),presets=presets,
                selected_index=lambda:index,status=SimpleNamespace(set=status.append),
                reconcile_mix=lambda:False)
            app.change_profile=lambda:scope["change_profile"](app)
            app.change_profile()
            return status
        self.assertEqual(run(0),
            ["Активно: Оригинал · DSP 0 мс · у этого голоса свой режим · без учёта устройств"])
        self.assertEqual(run(1),["Активно: Студия · DSP 140 мс · без учёта устройств"])
        self.assertEqual(run(2),
            ["Активно: F0 · DSP 50 мс · у этого голоса свой режим · без учёта устройств"])
        self.assertEqual(run(0,selection=()),["Выбери голос, чтобы увидеть задержку алгоритма."])

    def test_quit_destroys_window_even_when_stop_fails(self):
        from types import SimpleNamespace
        tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
        node=next(m for n in tree.body if isinstance(n,ast.ClassDef)
                  for m in n.body if isinstance(m,ast.FunctionDef) and m.name=="quit")
        scope={}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"app.py","exec"),scope)
        events=[]
        def stop():
            events.append("stop")
            raise RuntimeError("UI cleanup failed")
        app=SimpleNamespace(wav_job=None,stop=stop,root=SimpleNamespace(destroy=lambda:events.append("destroy")))
        with self.assertRaisesRegex(RuntimeError,"UI cleanup failed"):scope["quit"](app)
        self.assertEqual(events,["stop","destroy"])

    def test_both_modes(self):
        for path in (ROOT/"desktop-lab/app.py",ROOT/"neural-voice/studio.py"):
            fn=helper(path)
            with tempfile.TemporaryDirectory(prefix="Vox Forge ") as tmp:
                root=Path(tmp)
                a=root/"VoxForge-LIVE";b=root/"VoxForge-Neural";a.mkdir();b.mkdir()
                live=a/"VoxForge-LIVE.exe";neural=b/"VoxForge-Neural.exe"
                live.touch();neural.touch()
                self.assertEqual(fn(live,"Neural").resolve(),neural.resolve())
                self.assertEqual(fn(neural,"LIVE").resolve(),live.resolve())
                with self.assertRaises(ValueError):fn(live,"../bad")
                neural.unlink()
                with self.assertRaises(FileNotFoundError):fn(live,"Neural")
if __name__=="__main__":unittest.main()
