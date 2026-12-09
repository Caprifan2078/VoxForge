"""Bounded private worker client. Synthetic signal only; not a system APO controller."""
import math
import queue
import subprocess
import threading
from pathlib import Path

class WorkerError(RuntimeError):
    pass

class Client:
    """Single caller thread. No automatic reconnect or rearming."""
    def __init__(self, folder, timeout=5.0):
        self.folder = Path(folder).resolve()
        self.timeout = float(timeout)
        if not math.isfinite(self.timeout) or not 0 < self.timeout <= 30:
            raise ValueError("Invalid timeout")
        self.proc = None
        self.reader = None
        self.replies = queue.Queue(maxsize=2)
        self.reader_failed = threading.Event()
        self.closed = False
        self.armed = False
        self.locked = False

    def open(self):
        if self.closed or self.proc is not None:
            raise WorkerError("Client is single-use")
        exe = self.folder / "vox_control_worker.exe"
        dll = self.folder / "vox_apo_lab.dll"
        if not all(p.is_file() and not p.is_symlink() and p.resolve().parent == self.folder
                   for p in (exe, dll)):
            raise WorkerError("Missing or redirected lab components")
        try:
            self.proc = subprocess.Popen([str(exe), str(dll)], cwd=self.folder,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="ascii", errors="strict", bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.reader = threading.Thread(target=self._read, daemon=True)
            self.reader.start()
            if self._receive() != "READY 1":
                raise WorkerError("Worker protocol mismatch")
            self._ok("LOCK")
            self.locked = True
            return self
        except Exception:
            self.close()
            raise

    def _read(self):
        try:
            while True:
                row = self.proc.stdout.readline(129)
                if not row or not row.endswith("\n") or len(row) > 128:
                    break
                self.replies.put_nowait(row.rstrip("\r\n"))
        except (OSError, UnicodeError, ValueError, queue.Full):
            pass
        finally:
            # Invalidate buffered replies even when the bounded queue is full.
            self.reader_failed.set()
            try:
                self.replies.put_nowait(None)
            except queue.Full:
                pass

    def _receive(self):
        if self.reader_failed.is_set():
            raise WorkerError("Worker disconnected")
        try:
            row = self.replies.get(timeout=self.timeout)
        except queue.Empty as exc:
            raise WorkerError("Worker response timed out") from exc
        if row is None or self.reader_failed.is_set():
            raise WorkerError("Worker disconnected")
        return row

    def _request(self, command):
        if (self.closed or self.reader_failed.is_set() or self.proc is None
                or self.proc.poll() is not None):
            self.close()
            raise WorkerError("Worker unavailable; start a new session")
        try:
            self.proc.stdin.write(command + "\n")
            self.proc.stdin.flush()
            return self._receive()
        except (OSError, ValueError, WorkerError):
            self.close()
            raise WorkerError("Worker connection failed; session stopped") from None

    def _ok(self, command):
        if self._request(command) != "OK":
            self.close()
            raise WorkerError("Worker rejected command; session stopped")

    @staticmethod
    def _voice(pitch, formant, mix, effect):
        args = (pitch, formant, mix, effect)
        if not all(type(v) is int for v in args) or not (
            -120 <= pitch <= 120 and -60 <= formant <= 60 and
            0 <= mix <= 100 and 0 <= effect <= 12):
            raise ValueError("Invalid voice parameters")
        return " ".join(map(str, args))

    def arm(self, pitch, formant, mix=0, effect=0):
        args = self._voice(pitch, formant, mix, effect)
        if self.armed or not self.locked:
            raise WorkerError("Stop before rearming")
        self._ok("UNLOCK")
        self.locked = False
        self._ok("ARM " + args)
        self._ok("LOCK")
        self.locked = self.armed = True

    def set_voice(self, pitch, formant, mix=0, effect=0):
        args = self._voice(pitch, formant, mix, effect)
        if not self.armed:
            raise WorkerError("Voice is not armed")
        self._ok("SET " + args)

    def stop(self):
        self._ok("STOP")
        self.armed = False

    def measure(self, blocks=40):
        if type(blocks) is not int or not 1 <= blocks <= 100:
            raise ValueError("Invalid block count")
        row = self._request("BLOCK " + str(blocks))
        try:
            tag, energy, weighted = row.split()
            energy, weighted = float(energy), float(weighted)
            if (tag != "AUDIO" or not math.isfinite(energy) or not math.isfinite(weighted)
                    or not 0 <= energy <= blocks * 480 or abs(weighted) > blocks * 480 * 19):
                raise ValueError("Invalid metrics")
            if not self.armed and (energy != 0 or weighted != 0):
                raise ValueError("Unarmed worker emitted signal")
            return energy, weighted
        except ValueError as exc:
            self.close()
            raise WorkerError("Invalid or unsafe worker response") from exc

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.armed = self.locked = False
        p = self.proc
        if p is None:
            return
        # EOF requests orderly teardown. Escalate only for this owned child.
        try:
            if p.stdin:
                p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=3)
        if self.reader is not None:
            self.reader.join(timeout=1)
        if p.stdout:
            p.stdout.close()

    def __enter__(self):
        return self.open()

    def __exit__(self, *_):
        self.close()
