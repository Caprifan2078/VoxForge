import unittest
from natural_reference_selection import confirmation_rows, PRIOR_ROWS


def row(index, ident, raw):
    return index, {'id': ident}, 'text', raw


class SelectionTests(unittest.TestCase):
    def test_excludes_pilot_and_failed_extension(self):
        rows = [row(0, 1, b'a'), row(639, 2, b'b'), row(640, 3, b'c'),
                row(767, 4, b'd'), row(768, 5, b'e')]
        self.assertEqual([x[0] for x in confirmation_rows(lambda: iter(rows), {768})], [0, 639])

    def test_excludes_audio_and_id_overlap_across_ranges(self):
        rows = [row(0, 1, b'a'), row(1, 2, b'b'), row(2, 3, b'c'),
                row(641, 1, b'd'), row(768, 4, b'b')]
        self.assertEqual([x[0] for x in confirmation_rows(lambda: iter(rows), {641, 768})], [2])

    def test_deduplicates_earlier_candidates(self):
        rows = [row(0, 1, b'a'), row(1, 1, b'b'), row(2, 2, b'a'), row(3, 3, b'c')]
        self.assertEqual([x[0] for x in confirmation_rows(lambda: iter(rows), set())], [0, 3])

    def test_empty_pool(self):
        self.assertEqual(list(confirmation_rows(lambda: iter([row(768, 1, b'a')]), {768})), [])

    def test_missing_prior_record_fails(self):
        with self.assertRaisesRegex(ValueError, 'Prior narrator'):
            list(confirmation_rows(lambda: iter([row(0, 1, b'a')])))
        self.assertEqual(len(PRIOR_ROWS), 8)


if __name__ == '__main__':
    unittest.main()
