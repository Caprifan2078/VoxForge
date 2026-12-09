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
        app=SimpleNamespace(live=l,active_voice=1,visible_indices=[],
            category=SimpleNamespace(set=set_value),search=SimpleNamespace(set=set_value),
            status=SimpleNamespace(set=set_value),update_catalog=fail_catalog)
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
        from live import LiveShutdownError
        scope['LiveShutdownError']=LiveShutdownError
        for close_error in (False,True):
            events=[]
            def close():
                events.append("audio closed")
                if close_error:raise LiveShutdownError(app.live,"device removed")
            def status(value):
                events.append("status")
                raise RuntimeError("widget destroyed")
            owner=SimpleNamespace(close=close)
            app=SimpleNamespace(live=owner,active_voice=1,
                                status=SimpleNamespace(set=status),quarantine_live=lambda e:status(str(e)))
            with self.assertRaisesRegex(RuntimeError,"widget destroyed"):scope["stop"](app)
            self.assertEqual(events,["audio closed","status"])
            if close_error:
                self.assertIs(app.live,owner);self.assertEqual(app.active_voice,1)
            else:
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
        app=SimpleNamespace(live=SimpleNamespace(health=lambda:(None,None),input_peak=.2,_close_failure=None),
                            meter=BrokenMeter(),root=SimpleNamespace(after=lambda ms,fn:events.append(("after",ms))))
        app.poll=lambda:scope["poll"](app)
        def stop():
            events.append("audio closed");app.live=None
            raise OSError("cleanup widget failed")
        app.stop=stop
        with self.assertRaisesRegex(RuntimeError,"widget destroyed"):app.poll()
        self.assertEqual(events,["audio closed",("after",250)])
        self.assertIsNone(app.live)

    def test_quit_destroys_window_after_confirmed_close_even_when_ui_fails(self):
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
        app=SimpleNamespace(clip_job=None,wav_job=None,live=None,stop=stop,root=SimpleNamespace(destroy=lambda:events.append("destroy")))
        with self.assertRaisesRegex(RuntimeError,"UI cleanup failed"):scope["quit"](app)
        self.assertEqual(events,["stop","destroy"])
        events.clear();app.live=object();app.stop=lambda:False
        scope["quit"](app)
        self.assertEqual(events,[])
        self.assertIsNotNone(app.live)

    def test_clip_load_close_cancels_and_releases_audio(self):
        from types import SimpleNamespace
        tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
        nodes=[m for n in tree.body if isinstance(n,ast.ClassDef)
               for m in n.body if isinstance(m,ast.FunctionDef) and m.name in ("quit","poll_clip")]
        scope={};exec(compile(ast.Module(body=nodes,type_ignores=[]),"app.py","exec"),scope)
        events=[]
        app=SimpleNamespace(clip_job=SimpleNamespace(done=lambda:True),
            clip_cancel=SimpleNamespace(set=lambda:events.append("cancel")),
            closing_clip=False,wav_job=None,audition_cancel=None,stop=lambda:events.append("stop") or True,
            status=SimpleNamespace(set=lambda _:None),
            root=SimpleNamespace(destroy=lambda:events.append("destroy")))
        app.quit=lambda:scope["quit"](app)
        app.quit()
        self.assertEqual(events,["cancel","stop"])
        self.assertTrue(app.closing_clip)
        scope["poll_clip"](app,"unused","old")
        self.assertEqual(events,["cancel","stop","stop","destroy"])
        self.assertIsNone(app.clip_job)

    def test_mic_controller_sibling_path(self):
        tree=ast.parse((ROOT/"desktop-lab/app.py").read_text(encoding="utf-8"))
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="mic_controller_executable")
        scope={};exec(compile(ast.Module(body=[node],type_ignores=[]),"app.py","exec"),scope)
        fn=scope["mic_controller_executable"]
        with tempfile.TemporaryDirectory(prefix="Vox Forge ") as tmp:
            root=Path(tmp);live=root/"VoxForge-LIVE";live.mkdir();exe=live/"VoxForge-LIVE.exe";exe.touch()
            with self.assertRaises(FileNotFoundError):fn(exe)
            mic=root/"VoxForge-Voice-Mic";mic.mkdir();target=mic/"VoxForge-Mic-Control.exe";target.touch()
            self.assertEqual(fn(exe),target.resolve())
            target.unlink()
            with self.assertRaises(FileNotFoundError):fn(exe)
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
