import tempfile,unittest,wave
from pathlib import Path
from voice_bank import add,load,select,remove,save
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
if __name__=="__main__":unittest.main()
