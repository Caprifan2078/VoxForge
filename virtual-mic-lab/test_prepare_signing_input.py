import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from prepare_signing_input import NAMES, digest, prepare

class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.stage=self.root/"stage";self.stage.mkdir()
        self.report=self.root/"report.json"
        self.lic=self.root/"license";self.lic.write_text("Test license")
        self.records=[]
        for i,name in enumerate(NAMES):
            name=name.lower() if i==2 else name
            data=("fixture"+name).encode()
            (self.stage/name).write_bytes(data)
            self.records.append({"name":name,"bytes":len(data),"sha256":digest(data).upper()})
        self.write_report()
    def write_report(self):
        self.report.write_text(json.dumps(self.records),encoding="utf-8-sig")
    def make(self,name="out.zip",source="a"*40):
        return prepare(self.stage,self.report,self.lic,source,self.root/name)
    def test_roundtrip_reproducibility(self):
        self.assertEqual(self.make(),self.make("second.zip"))
        with zipfile.ZipFile(self.root/"out.zip") as z:
            self.assertEqual(set(z.namelist()),set(NAMES)|{"manifest.json","LICENSE-Microsoft.txt","READ_ME_UNSIGNED.txt"})
            m=json.loads(z.read("manifest.json"))
            self.assertEqual(m["status"],"UNSIGNED_NOT_INSTALLED")
            for row in m["files"]:self.assertEqual(digest(z.read(row["name"])),row["sha256"])
    def test_changed_bytes(self):
        (self.stage/NAMES[0]).write_bytes(b"tamper")
        with self.assertRaises(ValueError):self.make()
        self.assertFalse((self.root/"out.zip").exists())
    def test_extra_file(self):
        (self.stage/"extra.exe").write_bytes(b"x")
        with self.assertRaises(ValueError):self.make()
    def test_traversal_and_duplicate(self):
        old=self.records[0]["name"]
        for invalid in ("../"+old,self.records[1]["name"].upper()):
            self.records[0]["name"]=invalid;self.write_report()
            with self.assertRaises(ValueError):self.make()
    def test_size_and_source(self):
        self.records[0]["bytes"]=True;self.write_report()
        with self.assertRaises(ValueError):self.make()
        with self.assertRaises(ValueError):self.make(source="main")
    def test_existing_output(self):
        self.make()
        with self.assertRaises(ValueError):self.make()
    def test_missing_file(self):
        (self.stage/NAMES[1]).unlink()
        with self.assertRaises(ValueError):self.make()
if __name__=="__main__":unittest.main()
