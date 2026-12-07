import struct
import unittest
from inspect_cab import inspect,NAMES

def fixture(names=None):
    if names is None:names=sorted(NAMES)
    h=bytearray(44);h[:4]=b"MSCF";struct.pack_into("<I",h,16,44)
    struct.pack_into("<5H",h,26,1,4,0,123,0)
    for name in names:
        h+=struct.pack("<IIHHHH",3,0,0,0,0,0)+name.encode("ascii")+b"\0"
    struct.pack_into("<I",h,8,len(h))
    return h

class TestCab(unittest.TestCase):
    def test_exact(self):self.assertEqual(inspect(fixture()),sorted(NAMES))
    def test_wrong_name(self):
        names=sorted(NAMES)
        for name in ("other.sys","../evil.sys","voxforgevirtualmiclab\\other.sys",names[1]):
            with self.assertRaises(ValueError):inspect(fixture([name,*names[1:]]))
    def test_truncation(self):
        b=fixture()
        for i in range(len(b)):
            with self.assertRaises(ValueError):inspect(b[:i])
    def test_header(self):
        for offset,fmt,value in [(16,"I",0),(26,"H",0),(28,"H",3),(30,"H",1),(34,"H",1),(44,"I",0),(52,"H",5)]:
            b=fixture();struct.pack_into("<"+fmt,b,offset,value)
            with self.assertRaises(ValueError):inspect(b)
if __name__=="__main__":unittest.main()
