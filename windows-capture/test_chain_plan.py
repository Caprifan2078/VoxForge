import unittest
from dataclasses import replace
from chain_plan import Snapshot, plan_add, VOX
A = "{11111111-1111-1111-1111-111111111111}"
B = "{22222222-2222-2222-2222-222222222222}"

class ChainPlanTests(unittest.TestCase):
    def setUp(self):
        self.base = Snapshot("fixture-capture", "capture", True, False, None, (A, B))

    def test_preserve_order_and_exact_rollback(self):
        p = plan_add(self.base)
        self.assertEqual(p.apply_to(self.base).composite, (A, B, VOX))
        self.assertEqual(p.rollback_from(p.after), self.base)

    def test_absent_and_empty_are_distinct(self):
        for old in (None, ()):
            base = replace(self.base, composite=old)
            p = plan_add(base)
            self.assertEqual(p.after.composite, (VOX,))
            self.assertEqual(p.rollback_from(p.after).composite, old)

    def test_existing_is_idempotent(self):
        p = plan_add(replace(self.base, composite=(A, VOX.lower())))
        self.assertEqual(p.before, p.after)

    def test_refuse_legacy_disabled_unsupported_render(self):
        for bad in (replace(self.base, legacy=A), replace(self.base, effects_disabled=True),
                    replace(self.base, composite_supported=False), replace(self.base, direction="render")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan_add(bad)

    def test_stale_snapshot_and_wrong_device(self):
        p = plan_add(self.base)
        for current in (replace(self.base, composite=(B, A)), replace(self.base, endpoint="other")):
            with self.assertRaises(ValueError):
                p.apply_to(current)
        with self.assertRaises(ValueError):
            p.rollback_from(replace(p.after, composite=(A, VOX)))

    def test_malformed_and_duplicate(self):
        for old in (("bad",), (A, A.lower()), tuple("bad" for _ in range(65)), [A]):
            with self.subTest(old=old), self.assertRaises(ValueError):
                plan_add(replace(self.base, composite=old))

if __name__ == "__main__":
    unittest.main()
