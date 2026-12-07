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

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import install_models as m

NOTICE=b"Copyright 2024. Permission is hereby granted without restriction. copyright notice and this permission notice. without warranty. in no event shall the authors or copyright holders be liable"

class InstallerRegression(unittest.TestCase):
    def test_atomic_replace_failure_preserves_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"provenance.json"
            path.write_bytes(b"previous")
            with patch.object(m.os,"replace",side_effect=OSError("simulated disk failure")):
                with self.assertRaises(OSError):m.write_atomic(path,b"replacement",lambda:False)
            self.assertEqual(path.read_bytes(),b"previous")
            self.assertEqual(list(Path(tmp).glob("*.part")),[])

    def test_atomic_cancel_after_write_preserves_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"LICENSE.txt"
            path.write_bytes(b"previous")
            checks=iter([False,True])
            with self.assertRaises(InterruptedError):m.write_atomic(path,NOTICE,lambda:next(checks))
            self.assertEqual(path.read_bytes(),b"previous")
            self.assertEqual(list(Path(tmp).glob("*.part")),[])

    def test_atomic_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"LICENSE.txt"
            m.write_atomic(path,NOTICE,lambda:False)
            self.assertEqual(path.read_bytes(),NOTICE)
            self.assertEqual(list(Path(tmp).glob("*.part")),[])

    def test_invalid_second_model_does_not_download_first(self):
        names=["int8/ref_encoder.onnx","int8/converter.onnx"]
        pins={name:hashlib.sha256(name.encode()).hexdigest() for name in names}
        siblings=[{"rfilename":name,"size":len(name),"lfs":{"sha256":pins[name]}} for name in names]
        siblings[1]["lfs"]["sha256"]="0"*64
        meta={"id":m.REPO,"sha":"a"*40,"siblings":siblings}
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,"FILES",pins),patch.object(m.urllib.request,"urlopen",side_effect=[io.BytesIO(json.dumps(meta).encode())]) as net:
            with self.assertRaisesRegex(RuntimeError,"Published model revision changed"):m.install(tmp)
            self.assertEqual(net.call_count,1)
            self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_successful_download_then_offline(self):
        name="int8/ref_encoder.onnx";blob=b"model bytes"*10000
        pins={name:hashlib.sha256(blob).hexdigest()}
        meta={"id":m.REPO,"sha":"a"*40,"siblings":[{"rfilename":name,"size":len(blob),"lfs":{"sha256":pins[name]}},{"rfilename":"LICENSE.txt"}]}
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,"FILES",pins):
            with patch.object(m.urllib.request,"urlopen",side_effect=[io.BytesIO(json.dumps(meta).encode()),io.BytesIO(blob),io.BytesIO(NOTICE)]) as net:
                self.assertEqual(m.install(tmp),{"offline":False})
                self.assertEqual(net.call_count,3)
            with patch.object(m.urllib.request,"urlopen",side_effect=AssertionError("network not allowed")) as net:
                self.assertEqual(m.install(tmp),{"offline":True})
                net.assert_not_called()
            self.assertEqual(list(Path(tmp).glob("*.part")),[])

    def test_cancel_during_metadata_eof(self):
        cancelled=False
        class Stream(io.BytesIO):
            def read(self,n):
                nonlocal cancelled
                data=super().read(n)
                if not data:cancelled=True
                return data
        with self.assertRaises(InterruptedError):m.read_limited(Stream(b"metadata"),100,lambda:cancelled)


if __name__=="__main__":unittest.main()
