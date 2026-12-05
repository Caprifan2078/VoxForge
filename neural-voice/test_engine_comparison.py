import unittest
from engine_comparison import summarize,validate
class PairedTests(unittest.TestCase):
    def row(self,n,b,e):
        return {"words":n,"baseline_errors":b,"outputs":{"A":{"errors":e,"silent":False,"duration_mismatch":False}}}
    def test_weighted(self):
        r=summarize([self.row(4,1,2),self.row(16,0,2),self.row(4,4,0)],["A"])["A"]
        self.assertEqual((r["eligible"],r["excluded"],r["words"]),(2,1,20))
        self.assertAlmostEqual(r["delta_wer"],.15)
    def test_unreliable(self):
        r=summarize([self.row(4,3,1)],["A"])["A"]
        self.assertIsNone(r["wer"]);self.assertEqual(r["eligible"],0)
    def test_pairing(self):
        row={"id":"a","source":"a.wav","reference":"r.wav","text":"тест","outputs":{"A":"o.wav"}}
        self.assertEqual(validate([row]),["A"])
        for bad in ([row,row],[row,dict(row,id="b",outputs={"B":"o.wav"})],[]):
            with self.assertRaises(ValueError):validate(bad)
if __name__=="__main__":unittest.main()
