import unittest
from meanvc2_onnx_smoke import host_quality


class HostQualityTests(unittest.TestCase):
    def test_vnni_variants(self):
        for flag in ("avx512_vnni","avx_vnni","avxvnni"):
            with self.subTest(flag=flag):
                result=host_quality({"machine":"x86_64","cpu_flags":["avx2",flag]})
                self.assertEqual(result["category"],"vnni_reported")
                self.assertFalse(result["quality_approved"])

    def test_non_vnni_warning(self):
        result=host_quality({"machine":"AMD64","cpu_flags":["avx","avx2"]})
        self.assertEqual(result["category"],"avx2_without_reported_vnni")
        self.assertIn("Compare with OpenVoice",result["warning"])
        self.assertFalse(result["quality_approved"])

    def test_unknown_not_confused_with_avx2_only(self):
        for env in ({},{"machine":"AMD64","cpu_flags":[]},
                    {"machine":"aarch64","cpu_flags":["avx2"]}):
            with self.subTest(env=env):
                result=host_quality(env)
                self.assertEqual(result["category"],"unknown")
                self.assertFalse(result["quality_approved"])

    def test_other_x86(self):
        result=host_quality({"machine":"x86_64","cpu_flags":["sse2"]})
        self.assertEqual(result["category"],"other_x86")
        self.assertFalse(result["quality_approved"])

if __name__=="__main__":unittest.main()
