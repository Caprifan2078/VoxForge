import tempfile,unittest,wave
from pathlib import Path
from voice_bank import add,load,select,remove,save,add_many,find,update_profile,relink
class VoiceBankTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);bank=root/"bank.json";wav=root/"Голос.wav"
            with wave.open(str(wav),"wb") as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b"\x01\x00"*8000)
            row=add(bank,"Мой голос",wav,80)
            self.assertEqual(load(bank),[row]);self.assertEqual(select(row),(wav.resolve(),80))
            before=bank.read_bytes()
            with self.assertRaises(ValueError):add(bank,"мой голос",wav,65)
            self.assertEqual(bank.read_bytes(),before)
            self.assertNotIn("consent",row)
            wav.write_bytes(b"changed")
            with self.assertRaises(ValueError):select(row)
            remove(bank,row["name"]);self.assertEqual(load(bank),[]);self.assertEqual(wav.read_bytes(),b"changed")
            with self.assertRaises(ValueError):remove(bank,row["name"])
    def test_bad_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bank.json"
            with self.assertRaises(ValueError):save(p,[{"consent":True}])
            self.assertFalse(p.exists())
            p.write_text("{}")
            with self.assertRaises(ValueError):load(p)
    def test_batch_and_search(self):
        import math,struct
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);bank=root/"bank.json"
            def fixture(name,hz,quiet=False):
                p=root/name
                with wave.open(str(p),"wb") as w:
                    w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
                    w.writeframes(b"".join(struct.pack("<h",0 if quiet else int(6000*math.sin(2*math.pi*hz*i/8000))) for i in range(16000)))
                return p
            a=fixture("Тёплый Голос.wav",170);b=fixture("Высокий голос.wav",280)
            dup=root/"duplicate.wav";dup.write_bytes(a.read_bytes())
            silent=fixture("silence.wav",200,True)
            bad=root/"bad.wav";bad.write_bytes(b"not wav")
            result=add_many(bank,[a,b,dup,silent,bad],80)
            self.assertEqual(len(result["added"]),2)
            self.assertEqual(len(result["skipped"]),3)
            self.assertEqual([r["name"] for r in find(load(bank),"голос тёплый")],["Тёплый Голос"])
            self.assertEqual(len(find(load(bank),"ГОЛОС")),2)
            self.assertEqual(find(load(bank),"нет"),[])
            before=bank.read_bytes()
            result=add_many(bank,[dup,silent],80)
            self.assertFalse(result["added"]);self.assertEqual(before,bank.read_bytes())
            with self.assertRaises(ValueError):add_many(bank,[a]*13)
            self.assertEqual(before,bank.read_bytes())
    def test_edit_and_relink_preserve_identity(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);bank=root/"bank.json";a=root/"a.wav";b=root/"b.wav"
            for p,pcm in ((a,b"\x01\x00"),(b,b"\x02\x00")):
                with wave.open(str(p),"wb") as w:
                    w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(pcm*8000)
            original=add(bank,"Первый",a,65)
            add(bank,"Второй",b,80)
            before=bank.read_bytes()
            with self.assertRaises(ValueError):update_profile(bank,"Первый","второй",90)
            with self.assertRaises(ValueError):update_profile(bank,"Первый","Первый",101)
            self.assertEqual(bank.read_bytes(),before)
            renamed=update_profile(bank,"Первый","Новый голос",90)
            self.assertEqual(renamed["sha256"],original["sha256"])
            self.assertEqual(select(renamed),(a.resolve(),90))
            moved=root/"перемещённый.wav";a.rename(moved)
            with self.assertRaises(ValueError):select(renamed)
            before=bank.read_bytes()
            with self.assertRaises(ValueError):relink(bank,"Новый голос",b)
            self.assertEqual(bank.read_bytes(),before)
            repaired=relink(bank,"Новый голос",moved)
            self.assertEqual(select(repaired),(moved.resolve(),90))
            self.assertEqual(repaired["sha256"],original["sha256"])
            self.assertEqual(len(load(bank)),2)
            self.assertTrue(moved.exists() and b.exists())
if __name__=="__main__":unittest.main()
