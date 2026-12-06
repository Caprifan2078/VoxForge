"""Cross-platform WAV preview tests; all audio backends are mocked."""
import tempfile
import wave
import unittest
from pathlib import Path
from unittest.mock import Mock
import numpy as np
from preview_audio import play_preview, stop_preview, PreviewOwnershipError
from voice_converter import RATE


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "preview.wav"
        self.path.write_bytes(b"test")

    def tearDown(self):
        self.temp.cleanup()

    def test_windows_uses_native_async_backend(self):
        native = Mock()
        native.SND_FILENAME = 1
        native.SND_ASYNC = 2
        native.SND_NODEFAULT = 4
        self.assertEqual(play_preview(self.path, "win32", native,
                                      read_audio=lambda _: np.full(RATE, 0.1, dtype=np.float32)), "winsound")
        native.PlaySound.assert_called_once_with(str(self.path.resolve()), 7)

    def test_non_windows_uses_sounddevice_nonblocking(self):
        audio = Mock()
        samples = np.full(RATE, 0.1, dtype=np.float32)
        backend = play_preview(self.path, "linux", sounddevice_module=audio,
                               read_audio=lambda _: samples)
        self.assertEqual(backend, "sounddevice")
        args, kwargs = audio.play.call_args
        np.testing.assert_array_equal(args[0], samples)
        self.assertEqual(kwargs, {"samplerate": RATE, "blocking": False})

    def _write_pcm16(self, path, frames=RATE, channels=1, truncate=0, amplitude=4096):
        with wave.open(str(path), "wb") as w:
            w.setnchannels(channels)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(np.full((frames, channels), amplitude, dtype="<i2").tobytes())
        if truncate:
            path.write_bytes(path.read_bytes()[:-truncate])

    def test_windows_native_uses_bounded_pcm16_reader(self):
        native = Mock()
        native.SND_FILENAME = 1
        native.SND_ASYNC = 2
        native.SND_NODEFAULT = 4
        valid = Path(self.temp.name) / "valid.wav"
        self._write_pcm16(valid, channels=2)
        self.assertEqual(play_preview(valid, "win32", native), "winsound")
        native.PlaySound.assert_called_once_with(str(valid.resolve()), 7)
        long_source=Path(self.temp.name)/"long-source.wav"
        self._write_pcm16(long_source,frames=RATE*21)
        native.reset_mock()
        self.assertEqual(play_preview(long_source,"win32",native),"winsound")
        native.PlaySound.assert_called_once_with(str(long_source.resolve()),7)
        for label,frames,channels,truncate,amplitude in (
            ("short", RATE-1, 1, 0, 4096),
            ("over-limit", RATE*120+1, 1, 0, 4096),
            ("stereo-too-short", RATE-1, 2, 0, 4096),
            ("truncated", RATE, 1, 4, 4096),
            ("silent", RATE, 1, 0, 0),
        ):
            with self.subTest(case=label):
                bad=Path(self.temp.name)/(label+".wav")
                self._write_pcm16(bad,frames,channels,truncate,amplitude)
                native.reset_mock()
                with self.assertRaises((ValueError, EOFError)):
                    play_preview(bad,"win32",native)
                native.PlaySound.assert_not_called()

    def test_windows_rejects_malformed_wav_before_native_or_fallback(self):
        native = Mock()
        native.SND_FILENAME = 1
        native.SND_ASYNC = 2
        native.SND_NODEFAULT = 4
        audio = Mock()
        for samples in (np.zeros(RATE - 1), np.zeros((RATE, 2)),
                        np.full(RATE, np.nan), np.full(RATE, 1.1)):
            with self.subTest(shape=samples.shape):
                native.reset_mock()
                audio.reset_mock()
                with self.assertRaises(ValueError):
                    play_preview(self.path, "win32", native, audio,
                                 lambda _, x=samples: x)
                native.PlaySound.assert_not_called()
                audio.play.assert_not_called()
                audio.stop.assert_not_called()

    def test_wav_validation_happens_before_backend_import(self):
        calls = []
        def read(_):
            calls.append("read")
            return np.full(RATE, 0.1, dtype=np.float32)
        native = Mock()
        native.SND_FILENAME = 1
        native.SND_ASYNC = 2
        native.SND_NODEFAULT = 4
        self.assertEqual(play_preview(self.path, "win32", native, read_audio=read), "winsound")
        self.assertEqual(calls, ["read"])
        native.PlaySound.assert_called_once()

    def test_windows_native_failure_falls_back(self):
        native = Mock()
        native.SND_FILENAME = 1
        native.SND_ASYNC = 2
        native.SND_NODEFAULT = 4
        native.PlaySound.side_effect = [RuntimeError("unsupported WAV"), None]
        audio = Mock()
        self.assertEqual(play_preview(self.path, "win32", native, audio,
                                      lambda _: np.full(RATE, 0.1, dtype=np.float32)),
                         "sounddevice")
        native.PlaySound.assert_any_call(None, 0)
        self.assertEqual(native.PlaySound.call_count, 2)
        audio.play.assert_called_once()

    def test_native_stop_failure_prevents_overlapping_fallback(self):
        native = Mock()
        native.SND_FILENAME = 1
        native.SND_ASYNC = 2
        native.SND_NODEFAULT = 4
        native.PlaySound.side_effect = [RuntimeError("play failed"), OSError("stop failed")]
        audio = Mock()
        with self.assertRaisesRegex(PreviewOwnershipError, "could not stop native playback") as error:
            play_preview(self.path, "win32", native, audio,
                         lambda _: np.full(RATE, 0.1, dtype=np.float32))
        self.assertEqual(error.exception.backend,"winsound")
        self.assertEqual(native.PlaySound.call_count, 2)
        audio.play.assert_not_called()

    def test_sounddevice_stop_failure_retains_owner(self):
        for platform in ("linux","win32"):
            with self.subTest(platform=platform):
                native=Mock()
                native.SND_FILENAME=1;native.SND_ASYNC=2;native.SND_NODEFAULT=4
                native.PlaySound.side_effect=[RuntimeError("native failed"),None]
                audio=Mock()
                audio.play.side_effect=RuntimeError("partially started")
                audio.stop.side_effect=[RuntimeError("stop failed"),None]
                with self.assertRaisesRegex(PreviewOwnershipError,"could not stop audio-device playback") as error:
                    play_preview(self.path,platform,native,audio,
                                 lambda _:np.full(RATE,.1,np.float32))
                self.assertEqual(error.exception.backend,"sounddevice")
                stop_preview(error.exception.backend,native,audio)
                self.assertEqual(audio.stop.call_count,2)

    def test_cleaned_backend_failure_has_no_retained_owner(self):
        audio=Mock()
        audio.play.side_effect=RuntimeError("start failed")
        with self.assertRaisesRegex(RuntimeError,"start failed") as error:
            play_preview(self.path,"linux",sounddevice_module=audio,
                         read_audio=lambda _:np.full(RATE,.1,np.float32))
        self.assertNotIsInstance(error.exception,PreviewOwnershipError)
        audio.stop.assert_called_once()

    def test_invalid_audio_never_reaches_output(self):
        audio = Mock()
        for samples in (np.zeros(RATE - 1), np.zeros((RATE, 2)),
                        np.full(RATE, np.nan), np.full(RATE, 1.1)):
            with self.subTest(shape=samples.shape):
                audio.reset_mock()
                with self.assertRaises(ValueError):
                    play_preview(self.path, "linux", sounddevice_module=audio,
                                 read_audio=lambda _, x=samples: x)
                audio.play.assert_not_called()
                audio.stop.assert_not_called()

    def test_missing_path_rejected_and_symlink_is_supported(self):
        audio = Mock()
        with self.assertRaises(FileNotFoundError):
            play_preview(self.path.with_name("missing.wav"), "linux",
                          sounddevice_module=audio)
        self.assertEqual(audio.play.call_count, 0)
        link = Path(self.temp.name) / "link.wav"
        try:
            link.symlink_to(self.path)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        self.assertEqual(play_preview(link, "linux", sounddevice_module=audio,
                                      read_audio=lambda _: np.full(RATE, 0.1, dtype=np.float32)),
                         "sounddevice")
        audio.play.assert_called_once()

    def test_stop_only_targets_active_backend(self):
        native, audio = Mock(), Mock()
        stop_preview("winsound", native, audio)
        native.PlaySound.assert_called_once_with(None, 0)
        audio.stop.assert_not_called()
        stop_preview("sounddevice", native, audio)
        audio.stop.assert_called_once_with()
        with self.assertRaises(ValueError):
            stop_preview("unknown", native, audio)


if __name__ == "__main__":
    unittest.main()
