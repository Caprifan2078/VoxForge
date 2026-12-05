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
