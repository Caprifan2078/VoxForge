import unittest
from classic_helium_qa import screen, VARIANTS, STOCK


class ScreenTests(unittest.TestCase):
    def test_quality_gate(self):
        checks=[dict(shift_semitones=9,coverage=.8,stock_coverage=.8)]*2
        self.assertTrue(screen(.55,.45,checks,True))
        self.assertFalse(screen(.55,.52,checks,True))
        self.assertFalse(screen(.55,.45,checks,False))
        self.assertFalse(screen(.55,.45,checks[:1],True))

    def test_effect_loss(self):
        for changes in (dict(shift_semitones=6),dict(shift_semitones=None),dict(coverage=.3),dict(stock_coverage=0)):
            p=dict(shift_semitones=9,coverage=.8,stock_coverage=.8);p.update(changes)
            self.assertFalse(screen(.6,.4,[p,p],True))

    def test_variant_contract(self):
        self.assertEqual(VARIANTS[0],('stock','fast',*STOCK[2:4]))
        self.assertEqual(len({v[0] for v in VARIANTS}),6)
        self.assertEqual(len({v[1] for v in VARIANTS}),3)


if __name__ == '__main__':
    unittest.main()
