"""Non-blocking, validated WAV preview for the VoxForge Studio."""
import sys
from pathlib import Path


class PreviewOwnershipError(RuntimeError):
    """Playback failed and cleanup failed; backend may still own the device."""
    def __init__(self, backend, message):
        super().__init__(message)
        self.backend = backend


def _load_preview(path, read_audio=None):
    """Read and validate the bounded PCM16 WAV before opening any output backend."""
    import numpy as np
    from voice_converter import RATE
    if read_audio is None:
        from voice_converter import read_wav
        samples = read_wav(path, max_seconds=120)
    else:
        samples = np.asarray(read_audio(path), dtype=np.float32)
    if (samples.ndim != 1 or samples.size < RATE or
            not np.isfinite(samples).all() or
            float(np.max(np.abs(samples))) > 1.0):
        raise ValueError("Invalid preview audio")
    return samples, RATE


def play_preview(path, platform=None, winsound_module=None,
                 sounddevice_module=None, read_audio=None):
    """Validate first, then play one bounded mono WAV asynchronously."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError("WAV preview file is unavailable")
    # Do not let the native Windows backend bypass PCM16, duration, channel,
    # truncation and amplitude checks performed by the shared WAV reader.
    samples, samplerate = _load_preview(path, read_audio)
    platform = sys.platform if platform is None else platform
    native_error = None
    if platform == "win32":
        native = winsound_module
        try:
            if native is None:
                import winsound as native
            flags = (native.SND_FILENAME |
                     native.SND_ASYNC |
                     native.SND_NODEFAULT)
            native.PlaySound(str(path.resolve()), flags)
            return "winsound"
        except (ImportError, OSError, RuntimeError) as exc:
            native_error = exc
            # A backend may fail after partially accepting a request. Stop it
            # before falling back so two output paths cannot overlap.
            if native is not None:
                try:
                    native.PlaySound(None, 0)
                except Exception as stop_exc:
                    # Do not start a second backend if the first one may still
                    # own the output device.
                    raise PreviewOwnershipError(
                        "winsound", f"Windows WAV playback failed ({exc}); "
                        f"could not stop native playback ({stop_exc})"
                    ) from stop_exc
    try:
        if sounddevice_module is None:
            import sounddevice as sounddevice_module
        sounddevice_module.play(samples, samplerate=samplerate, blocking=False)
        return "sounddevice"
    except Exception as exc:
        if sounddevice_module is not None:
            try:
                sounddevice_module.stop()
            except Exception as stop_exc:
                raise PreviewOwnershipError(
                    "sounddevice", f"Audio-device playback failed ({exc}); "
                    f"could not stop audio-device playback ({stop_exc})"
                ) from stop_exc
        if native_error is not None:
            raise RuntimeError(
                f"Windows WAV playback failed ({native_error}); "
                f"audio-device playback failed ({exc})"
            ) from exc
        raise


def stop_preview(backend, winsound_module=None, sounddevice_module=None):
    """Stop only the backend that owns the current preview."""
    if backend == "winsound":
        if winsound_module is None:
            import winsound as winsound_module
        winsound_module.PlaySound(None, 0)
    elif backend == "sounddevice":
        if sounddevice_module is None:
            import sounddevice as sounddevice_module
        sounddevice_module.stop()
    elif backend is not None:
        raise ValueError("Unknown preview backend")
