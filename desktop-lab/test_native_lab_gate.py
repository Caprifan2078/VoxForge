import unittest
from unittest.mock import Mock
from native_lab_gate import require_verified_lab_route

MIC=(0,'USB Mic',0,'WASAPI',1,0)
OUT=(1,'VoxForge Lab Input',0,'WASAPI',0,2)
IN=(2,'VoxForge Lab Microphone',0,'WASAPI',2,0)
HEAD=(3,'Headphones',0,'WASAPI',0,2)
ROWS=[MIC,OUT,IN,HEAD]

class NativeGateTests(unittest.TestCase):
    def test_exact_indices(self):
        checker=Mock(return_value=0)
        require_verified_lab_route(None,ROWS,0,1,checker)
        checker.assert_called_once_with(None,0,1,2)
    def test_other_routes_unchanged(self):
        checker=Mock(side_effect=RuntimeError)
        require_verified_lab_route(None,ROWS,0,3,checker)
        checker.assert_not_called()
    def test_missing_duplicate_wrong_source(self):
        for rows,source in ((ROWS[:2],0),(ROWS+[(4,*IN[1:])],0),(ROWS,2),(ROWS+[OUT],0)):
            checker=Mock(return_value=0)
            with self.assertRaises(ValueError):require_verified_lab_route(None,rows,source,1,checker)
            checker.assert_not_called()
    def test_reject_all_native_errors(self):
        for code in (-1,1,2,3,4,5,6,7,8,None,False,'0'):
            with self.subTest(code=code),self.assertRaises(ValueError):
                require_verified_lab_route(None,ROWS,0,1,Mock(return_value=code))
    def test_unavailable(self):
        with self.assertRaises(ValueError):
            require_verified_lab_route(None,ROWS,0,1,Mock(side_effect=OSError))
    def test_missing_output(self):
        with self.assertRaises(ValueError):require_verified_lab_route(None,ROWS,0,99,Mock())
if __name__=="__main__":unittest.main()
