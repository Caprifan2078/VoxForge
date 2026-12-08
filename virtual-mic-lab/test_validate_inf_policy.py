import unittest
from validate_inf_policy import check,SECTIONS

SECTION=r"""HKR,EP\0,%PKEY_AudioEndpoint_Association%,,%KSNODETYPE_ANY%
HKR,EP\0,%PKEY_AudioDevice_NeverSetAsDefaultEndpoint%,0x00010001,0x00000307
"""
BASE="\n".join("["+name+"]\n"+SECTION for name in SECTIONS)+"""
[Strings]
PKEY_AudioEndpoint_Association="{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E},2"
PKEY_AudioDevice_NeverSetAsDefaultEndpoint="{F3E80BEF-1723-4FF2-BCC4-7F83DC5E46D4},3"
KSNODETYPE_ANY="{00000000-0000-0000-0000-000000000000}"
"""
class TestInfPolicy(unittest.TestCase):
    def test_exact(self):self.assertTrue(check(BASE))
    def test_mask(self):
        for mask in ("0x00000107","0x00000305","0x0","0x00000306"):
            with self.assertRaises(ValueError):check(BASE.replace("0x00000307",mask,1))
    def test_missing_association(self):
        with self.assertRaises(ValueError):check(BASE.replace(SECTION.splitlines()[0],"",1))
    def test_bad_key(self):
        with self.assertRaises(ValueError):check(BASE.replace("F3E80BEF","FFFFFFFF"))
    def test_duplicate(self):
        with self.assertRaises(ValueError):check(BASE.replace(SECTION,SECTION+SECTION,1))
    def test_wrong_section(self):
        with self.assertRaises(ValueError):check(BASE.replace(SECTIONS[0],"other"))
if __name__=="__main__":unittest.main()
