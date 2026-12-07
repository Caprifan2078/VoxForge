import struct
import unittest
from inspect_driver import inspect


def fixture():
    b=bytearray(1024);b[:2]=b'MZ';struct.pack_into('<I',b,60,64)
    b[64:68]=b'PE\0\0';struct.pack_into('<HH',b,68,0x8664,1)
    struct.pack_into('<HH',b,84,240,2)
    o=88;struct.pack_into('<H',b,o,0x20b)
    struct.pack_into('<I',b,o+16,4096);struct.pack_into('<II',b,o+56,8192,512)
    struct.pack_into('<H',b,o+68,1);struct.pack_into('<I',b,o+108,16)
    s=o+240;b[s:s+5]=b'.text';struct.pack_into('<IIII',b,s+8,512,4096,512,512)
    struct.pack_into('<I',b,s+36,0x60000020);return b

class TestDriver(unittest.TestCase):
    def test_native(self):
        self.assertEqual(inspect(fixture())['machine'],'AMD64')
    def test_truncation(self):
        b=fixture()
        for n in range(len(b)):
            with self.assertRaises(ValueError):inspect(b[:n])
    def test_header_and_sections(self):
        for offset,fmt,value in [(60,'I',0xffffffff),(68,'H',0x14c),(70,'H',97),(84,'H',4),
              (86,'H',0),(88,'H',0x10b),(104,'I',0),(156,'H',3),(196,'I',17),
              (232,'I',1),(236,'I',1),(364,'I',0xe0000020),(340,'I',0xffffff00),
              (348,'I',1),(144,'I',100),(148,'I',128)]:
            b=fixture();struct.pack_into('<'+fmt,b,offset,value)
            with self.subTest(offset=offset),self.assertRaises(ValueError):inspect(b)
    def test_random_bytes(self):
        import random
        rng=random.Random(12)
        for _ in range(5000):
            b=rng.randbytes(rng.randrange(1024))
            with self.assertRaises(ValueError):inspect(b)

if __name__=='__main__':unittest.main()
