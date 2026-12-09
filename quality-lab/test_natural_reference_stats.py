import unittest
from natural_reference_stats import paired_stats


def row(index, gender, stock, candidate, words=10):
    return {"row":index, "gender":gender, "words":words, "conditions":[
        {"method":"stock", "word_errors":stock},
        {"method":"candidate", "word_errors":candidate}]}


class PairedTests(unittest.TestCase):
    def test_exact_sign_flip(self):
        rows=[row(i,str(i%2),4,2) for i in range(4)]
        r=paired_stats(rows,"candidate")
        self.assertEqual(r["delta_word_errors"],-8)
        self.assertAlmostEqual(r["delta_wer"],-.2)
        self.assertEqual(r["exact_two_sided_p"],.125)
        self.assertEqual(r["bootstrap_95_delta_wer"],[-.2,-.2])
        self.assertEqual(r["improved"],4)
        self.assertEqual(r["by_gender"]["0"]["clips"],2)

    def test_ties_and_mixed_results(self):
        rows=[row(0,"0",1,0),row(1,"1",0,1),row(2,"0",2,2)]
        r=paired_stats(rows,"candidate")
        self.assertEqual(r["exact_two_sided_p"],1.)
        self.assertEqual((r["improved"],r["tied"],r["worse"]),(1,1,1))
        self.assertEqual(paired_stats(rows,"candidate"),r)

    def test_paired_weighting(self):
        r=paired_stats([row(0,"0",2,0,5),row(1,"1",0,1,25)],"candidate")
        self.assertAlmostEqual(r["delta_wer"],-1/30)
        self.assertEqual(r["by_gender"]["1"]["delta_wer"],.04)

    def test_invalid_pairs(self):
        good=row(0,"0",2,1)
        for rows in ([],[good,good],[row(1,"0",1,0,0)],
                     [row(1,"0",1,-1)],[row(1,"x",1,0)],
                     [{**good,"conditions":good["conditions"][:1]}],
                     [{**good,"conditions":good["conditions"]+[good["conditions"][1]]}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                paired_stats(rows,"candidate")

if __name__=="__main__":
    unittest.main()
