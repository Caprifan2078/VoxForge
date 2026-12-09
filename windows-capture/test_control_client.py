import sys
import io
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch
from control_client import Client, WorkerError

FOLDER = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else None

class LocalTests(unittest.TestCase):
    def test_validate_without_process(self):
        c = Client(".")
        for args in ((121,0,0,0), (0,-61,0,0), (0,0,101,0), (0,0,0,13), (True,0,0,0)):
            with self.assertRaises(ValueError):
                c.arm(*args)
        c.close()
        with self.assertRaises(WorkerError):
            c.open()

    def test_timeout_and_protocol_failure(self):
        c = Client(".", timeout=.01)
        with self.assertRaises(WorkerError):
            c._receive()
        with patch.object(c, "_request", return_value="AUDIO nan 0"):
            with self.assertRaises(WorkerError):
                c.measure()
        self.assertTrue(c.closed)

    def test_nonzero_unarmed_fails_closed(self):
        c = Client(".")
        with patch.object(c, "_request", return_value="AUDIO 1 0"):
            with self.assertRaises(WorkerError):
                c.measure()
        self.assertTrue(c.closed)

    def test_reader_failure_invalidates_queued_replies(self):
        for data in ("OK\n", "OK\n" + "x"*129, "OK\nOK\nOK\n"):
            with self.subTest(data=data):
                c = Client(".", timeout=.01)
                c.proc = SimpleNamespace(stdout=io.StringIO(data))
                c._read()
                with self.assertRaises(WorkerError):
                    c._receive()

    def test_active_reader_still_delivers_reply(self):
        c = Client(".", timeout=.01)
        c.replies.put_nowait("OK")
        self.assertEqual(c._receive(), "OK")

@unittest.skipUnless(FOLDER is not None, "Actual Windows worker required")
class LiveTests(unittest.TestCase):
    def test_incremental_roundtrip(self):
        with Client(FOLDER) as c:
            self.assertEqual(c.measure(), (0, 0))
            c.arm(-50, -30)
            a = c.measure(100)
            self.assertGreater(a[0], 0)
            c.set_voice(70, 30, 0, 1)
            b = c.measure(100)
            self.assertGreater(b[0], 0)
            self.assertNotEqual(a, b)
            c.stop()
            self.assertEqual(c.measure(), (0, 0))
            c.arm(-30, -10)
            self.assertGreater(c.measure(100)[0], 0)
            p = c.proc
        self.assertEqual(p.poll(), 0)
        self.assertTrue(c.closed)

    def test_crash_requires_new_session(self):
        with Client(FOLDER) as c:
            c.arm(-50, -30)
            c.proc.kill()
            c.proc.wait(timeout=3)
            with self.assertRaises(WorkerError):
                c.measure()
            self.assertTrue(c.closed)
            with self.assertRaises(WorkerError):
                c.open()

if __name__ == "__main__":
    unittest.main()
