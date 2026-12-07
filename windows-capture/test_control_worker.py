"""Cross-process test of the actual COM DLL using a private inherited pipe."""
import subprocess
import sys
import unittest
from pathlib import Path

EXE = Path(sys.argv.pop(1)).resolve()
DLL = Path(sys.argv.pop(1)).resolve()

class WorkerTests(unittest.TestCase):
    def run_worker(self, commands, expected=0):
        result = subprocess.run([str(EXE), str(DLL)], input=commands, text=True,
                                capture_output=True, timeout=30, cwd=EXE.parent)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines.pop(0), "READY 1")
        return lines

    def test_control_and_persistent_stop(self):
        commands = ["LOCK", "BLOCK 20", "UNLOCK", "ARM -50 -30 0 0", "LOCK",
                    "BLOCK 100", "SET 70 30 0 1", "BLOCK 100", "STOP", "BLOCK 20",
                    "RESET", "BLOCK 20", "UNLOCK", "LOCK", "BLOCK 20", "QUIT"]
        rows = self.run_worker("\n".join(commands) + "\n")
        self.assertEqual(len(rows), len(commands))
        audio = [tuple(map(float, s.split()[1:])) for s in rows if s.startswith("AUDIO ")]
        self.assertEqual(len(audio), 6)
        self.assertEqual(audio[0], (0., 0.))
        self.assertGreater(audio[1][0], 0.)
        self.assertGreater(audio[2][0], 0.)
        self.assertNotEqual(audio[1], audio[2])
        self.assertEqual(audio[3:], [(0., 0.)]*3)
        self.assertEqual(rows[-1], "BYE")
        self.assertNotIn("ERR", "\n".join(rows))

    def test_reject_invalid_and_disconnect(self):
        rows = self.run_worker("ARM 121 0 0 0\nARM -50 -30 0 0 extra\nLOCK\nBLOCK 101\nBLOCK 20\n")
        self.assertTrue(rows[0].startswith("ERR "))
        self.assertTrue(rows[1].startswith("ERR "))
        self.assertEqual(rows[2], "OK")
        self.assertTrue(rows[3].startswith("ERR "))
        self.assertEqual(tuple(map(float, rows[4].split()[1:])), (0., 0.))
        # EOF cleanly stops and releases the actual COM object.
        self.assertEqual(self.run_worker(""), [])

    def test_overlong_command(self):
        self.assertEqual(self.run_worker("X"*200+"\n", expected=5), ["ERR framing"])

if __name__ == "__main__":
    unittest.main()
