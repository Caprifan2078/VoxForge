import unittest
from virtual_mic_route import *

MIC=(0,'USB Mic',1,'Windows WASAPI',1,0)
OUT=(1,'Speakers (VoxForge Lab Input)',1,'Windows WASAPI',0,2)
IN=(2,'Microphone (VoxForge Lab Microphone)',1,'Windows WASAPI',2,0)
ROWS=[MIC,OUT,IN]

class LabRouteTests(unittest.TestCase):
    def test_pair(self):
        self.assertEqual(lab_pair(ROWS,0),(OUT,IN))
        self.assertEqual(confirm_lab_route(ROWS,ROWS,0,1),IN[1])
    def test_virtual_exclusion(self):
        for name in (OUT[1],IN[1],'VoxForge Virtual Mic','VB-CABLE','Stereo Mix'):
            self.assertTrue(virtual_audio_name(name))
        self.assertFalse(virtual_audio_name(MIC[1]))
        self.assertIsNone(lab_pair(ROWS,2))
    def test_missing_duplicate_wrong_api(self):
        for rows in (ROWS[:2],ROWS+[ (4,*IN[1:]) ],ROWS+[(3,*OUT[1:])],
                     [MIC,OUT,(2,IN[1],2,'MME',2,0)],
                     [MIC,OUT,(2,IN[1],1,'Windows WASAPI',1,0)],
                     [MIC,OUT,(2,IN[1],1,'Windows WASAPI',2,2)],
                     [MIC,OUT,(2,IN[1]+' VoxForge Lab Input',1,'Windows WASAPI',2,0)],
                     ROWS+[(2,'Other',0,'MME',1,0)]):
            with self.subTest(rows=rows): self.assertIsNone(lab_pair(rows,0))
    def test_stale(self):
        for rows in ([MIC,OUT,(3,*IN[1:])],[(0,'New mic',1,'Windows WASAPI',1,0),OUT,IN],ROWS[:2]):
            with self.assertRaises(ValueError):confirm_lab_route(ROWS,rows,0,1)
        with self.assertRaises(ValueError):confirm_lab_route(ROWS,ROWS,0,2)
    def test_other_api_does_not_block(self):
        self.assertEqual(lab_pair(ROWS+[(3,OUT[1],2,'MME',0,2)],0),(OUT,IN))
    def test_names_not_substrings(self):
        for name in ('VoxForge Lab Input2','fakevoxforge Lab Input','VoxForge Lab Input and VoxForge Lab Microphone'):
            self.assertIsNone(lab_endpoint(name))
        self.assertEqual(lab_endpoint(OUT[1]),(LAB,'input'))
    def test_reject_non_wasapi_source_and_virtual_source(self):
        for mic in ((0,'USB Mic',1,'MME',1,0),(0,'Virtual mic',1,'Windows WASAPI',1,0),
                    (0,'VoxForge microphone',1,'Windows WASAPI',1,0)):
            self.assertIsNone(lab_pair([mic,OUT,IN],0))

if __name__=='__main__':unittest.main()
