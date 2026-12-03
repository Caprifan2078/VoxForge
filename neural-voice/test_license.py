import unittest
from install_models import validate_license

class LicenseTests(unittest.TestCase):
    def test_upstream_without_heading(self):
        # Minimal representative clauses; actual original fetched separately.
        validate_license(b"Copyright 2024 MyShell.ai\nPermission is hereby granted to deal without restriction.\nThe copyright notice and this permission notice shall be included.\nWITHOUT WARRANTY. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE.")
    def test_reject_incomplete(self):
        for value in (b"",b"MIT License",b"<html>Permission is hereby granted</html>",b"x"*65537):
            with self.assertRaises(RuntimeError):validate_license(value)
if __name__=="__main__":unittest.main()
