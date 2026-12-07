"""Exercise actual Tk widgets. Native worker on Windows; deterministic fake on Linux."""
import sys
import time
import threading
import tkinter as tk
import unittest
from pathlib import Path
from control_panel import Panel
from control_client import Client

FOLDER = Path(sys.argv.pop(1)).resolve() if len(sys.argv)>1 else None

class Fake:
    def __init__(self, folder):
        self.closed = False
        self.armed = False
        self.params = None
    def open(self):
        return self
    def arm(self, *args):
        self.armed = True
        self.params = args
    def set_voice(self, *args):
        self.params = args
    def stop(self):
        self.armed = False
    def measure(self, blocks=40):
        return (12., 3.) if self.armed else (0., 0.)
    def close(self):
        self.closed = True
        self.armed = False

class PanelTest(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("460x340")
        self.panel = Panel(self.root, FOLDER or ".", Client if FOLDER else Fake)
        self.root.update()
    def wait(self):
        deadline = time.monotonic() + 15
        while self.panel.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertFalse(self.panel.busy, "UI operation timed out")
    def states(self):
        return tuple(str(b.cget("state")) for b in self.panel.buttons)
    def click(self, index):
        self.panel.buttons[index].invoke()
        self.wait()
    def test_buttons_lifecycle(self):
        p = self.panel
        self.assertEqual(self.states(), ("normal","disabled","disabled"))
        self.click(0)
        self.assertEqual(self.states(), ("normal","normal","disabled"))
        self.assertIn("Подключено", p.status.get())
        self.click(1)
        self.assertEqual(self.states(), ("normal","normal","normal"))
        self.assertIn("Тест пройден", p.status.get())
        p.select.current(2)
        self.click(1)
        self.assertIn("Тест пройден", p.status.get())
        self.click(2)
        self.assertEqual(self.states(), ("normal","normal","disabled"))
        self.assertIn("тишина", p.status.get())
        old = p.client
        self.click(0)
        self.assertTrue(old.closed)
        self.assertFalse(p.client.armed)
        self.root.update_idletasks()
        for b in p.buttons:
            self.assertTrue(b.winfo_ismapped())
            self.assertLessEqual(b.winfo_rooty()+b.winfo_height(),
                                 self.root.winfo_rooty()+self.root.winfo_height())
    def test_close_while_operation_active(self):
        p = self.panel
        self.click(0)
        client = p.client
        started = threading.Event()
        release = threading.Event()
        def work():
            started.set()
            release.wait(5)
            return "finished"
        p.submit(work)
        self.assertTrue(started.wait(2))
        p.close()
        p.close()
        self.assertEqual(self.states(), ("disabled",)*3)
        release.set()
        deadline = time.monotonic()+15
        while time.monotonic()<deadline and not client.closed:
            self.root.update()
            time.sleep(.02)
        self.assertTrue(client.closed)
    def tearDown(self):
        try:
            self.panel.close()
            deadline = time.monotonic()+15
            while time.monotonic()<deadline:
                self.root.update()
                if not self.root.winfo_exists():
                    break
                time.sleep(.02)
        except tk.TclError:
            pass

if __name__ == "__main__":
    unittest.main()
