import unittest
from install_models import validate_license

class LicenseTests(unittest.TestCase):
    def test_upstream_without_heading(self):
        # Minimal representative clauses; actual original fetched separately.
        validate_license(b"Copyright 2024 MyShell.ai\nPermission is hereby granted to deal without restriction.\nThe copyright notice and this permission notice shall be included.\nWITHOUT WARRANTY. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE.")
    def test_reject_incomplete(self):
        for value in (b"",b"MIT License",b"<html>Permission is hereby granted</html>",b"x"*65537):
            with self.assertRaises(RuntimeError):validate_license(value)
class InstallerTests(unittest.TestCase):
    def test_verified_local_offline_and_corruption(self):
        import hashlib,json,tempfile
        from pathlib import Path
        from unittest.mock import patch
        import install_models as m
        data={"int8/ref_encoder.onnx":b"encoder","int8/converter.onnx":b"converter"}
        pins={k:hashlib.sha256(v).hexdigest() for k,v in data.items()}
        license=b"Copyright 2024. Permission is hereby granted without restriction. copyright notice and this permission notice. without warranty. in no event shall the authors or copyright holders be liable"
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,"FILES",pins):
            root=Path(tmp)
            for k,v in data.items():(root/Path(k).name).write_bytes(v)
            (root/"LICENSE.txt").write_bytes(license)
            (root/"provenance.json").write_text(json.dumps({"repository":m.REPO,"revision":"a"*40,"files":pins}))
            events=[]
            with patch.object(m.urllib.request,"urlopen",side_effect=AssertionError("network not allowed")) as net:
                self.assertEqual(m.install(root,progress=events.append),{"offline":True})
                net.assert_not_called()
                self.assertEqual(events[-1],{"phase":"model_ready","offline":True})
                with self.assertRaises(InterruptedError):m.install(root,cancel=lambda:True)
                (root/"converter.onnx").write_bytes(b"corrupted")
                with self.assertRaisesRegex(AssertionError,"network not allowed"):m.install(root)
    def test_download_cancel_removes_partial(self):
        import hashlib,json,tempfile,io
        from pathlib import Path
        from unittest.mock import patch
        import install_models as m
        blob=b"test data"*20000;name="int8/ref_encoder.onnx"
        pins={name:hashlib.sha256(blob).hexdigest()}
        meta={"id":m.REPO,"sha":"b"*40,"siblings":[{"rfilename":name,"size":len(blob),"lfs":{"sha256":pins[name]}}]}
        cancelled=False
        def progress(p):
            nonlocal cancelled
            if p["phase"]=="model_download" and p["done"]>0:cancelled=True
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,"FILES",pins),patch.object(m.urllib.request,"urlopen",side_effect=[io.BytesIO(json.dumps(meta).encode()),io.BytesIO(blob)]):
            root=Path(tmp)
            with self.assertRaises(InterruptedError):m.install(root,cancel=lambda:cancelled,progress=progress)
            self.assertFalse(list(root.glob("*.part")))
            self.assertFalse((root/"ref_encoder.onnx").exists())
if __name__=="__main__":unittest.main()
