import unittest
from ultra_window_qa import ANCHOR, WINDOWS, window_source, replace_once

class WindowTests(unittest.TestCase):
    def test_exact_patch(self):
        source="before\n"+ANCHOR+"\nafter"
        for window in WINDOWS.values():
            self.assertEqual(window_source(source,window),"before\n"+f"stretch.configure(1,{window},192,true);"+"\nafter")
    def test_wrong_anchor(self):
        for source in ("missing",ANCHOR+ANCHOR):
            with self.assertRaises(ValueError):window_source(source,1152)
    def test_unregistered(self):
        with self.assertRaises(ValueError):window_source(ANCHOR,0)
    def test_seed_anchor(self):
        self.assertEqual(replace_once("a OLD b","OLD","NEW"),"a NEW b")
        with self.assertRaises(ValueError):replace_once("OLD OLD","OLD","NEW")

if __name__=="__main__":
    unittest.main()
