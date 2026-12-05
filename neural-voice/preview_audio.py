"""Non-blocking, validated WAV preview for the VoxForge Studio."""
import sys
from pathlib import Path


def play_preview(path, platform=None, winsound_module=None,
                 sounddevice_module=None, read_audio=None):
    """Play one validated mono WAV; prefer native Windows playback."""
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise FileNotFoundError("WAV preview file is unavailable")
    platform = sys.platform if platform is None else platform
    native_error = None
    if platform == "win32":
        try:
            if winsound_module is None:
                import winsound as winsound_module
            flags = (winsound_module.SND_FILENAME |
                     winsound_module.SND_ASYNC |
                     winsound_module.SND_NODEFAULT)
            winsound_module.PlaySound(str(path.resolve()), flags)
            return "winsound"
        except (ImportError, OSError, RuntimeError) as exc:
            native_error = exc
    try:
        if sounddevice_module is None:
            import sounddevice as sounddevice_module
        if read_audio is None:
            from voice_converter import read_wav
            read_audio = read_wav
        import numpy as np
        from voice_converter import RATE
        samples = np.asarray(read_audio(path), dtype=np.float32)
        if (samples.ndim != 1 or samples.size < RATE or
                not np.isfinite(samples).all() or
                float(np.max(np.abs(samples))) > 1.0):
            raise ValueError("Invalid preview audio")
        sounddevice_module.play(samples, samplerate=RATE, blocking=False)
        return "sounddevice"
    except Exception as exc:
        if sounddevice_module is not None:
            try:
                sounddevice_module.stop()
            except Exception:
                pass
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
