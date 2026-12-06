"""Bounded causal speech preparation for 160 ms MeanVC2 input blocks."""
import numpy as np
from speech_conditioning import active_rms


class CausalSpeechGain:
    def __init__(self):
        self.reset()

    def reset(self):
        self.gain = 1.

    def process(self, chunk):
        x = np.asarray(chunk, dtype=np.float32)
        if x.shape != (2560,) or not np.isfinite(x).all() or np.max(np.abs(x)) > 1.:
            raise ValueError("Expected one finite 16 kHz PCM block")
        rms = active_rms(x, 16000)
        if rms == 0:
            # Keep pauses quiet and do not chase their noise floor.
            return x.copy(), 1.
        bound = 10 ** .6
        desired = float(np.clip(.075 / rms, 1 / bound, bound))
        previous = self.gain
        # Per-block slew: gain rises at most 3 dB, falls at most 6 dB,
        # except that the peak guard always takes precedence.
        end = float(np.clip(desired, previous / 10 ** .3, previous * 10 ** .15))
        ceiling = .95 / max(float(np.max(np.abs(x))), 1e-9)
        start = min(previous, ceiling)
        end = min(end, ceiling)
        self.gain = end
        weights = np.linspace(start, end, len(x), dtype=np.float32)
        return x * weights, end


class SlowSpeechGain:
    """Conservative causal envelope: limit gain pumping across syllables."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.gain = 1.
        self.level = 0.

    def process(self, chunk):
        x = np.asarray(chunk, dtype=np.float32)
        if x.shape != (2560,) or not np.isfinite(x).all() or np.max(np.abs(x)) > 1.:
            raise ValueError("Expected one finite 16 kHz PCM block")
        rms = active_rms(x, 16000)
        if rms == 0:
            return x.copy(), 1.
        # Hold a slowly decaying active-level envelope; silence cannot raise gain.
        level = max(rms, self.level * .98)
        desired = float(np.clip(.075 / level, 10 ** -.6, 10 ** .3))
        previous = self.gain
        end = float(np.clip(desired, previous / 10 ** .05, previous * 10 ** .025))
        ceiling = .95 / max(float(np.max(np.abs(x))), 1e-9)
        start = min(previous, ceiling)
        end = min(end, ceiling)
        self.level = level
        self.gain = end
        return x * np.linspace(start, end, len(x), dtype=np.float32), end
