"""Bounded microphone capture to a new WAV; no playback, no network."""
from pathlib import Path
import tempfile
import os
import wave
RATE=48000
BLOCK=960

def record_wav(destination,seconds,read_block,cancel=lambda:False):
    if type(seconds) is not int or not 1<=seconds<=20:raise ValueError("Recording duration must be 1–20 seconds")
    dest=Path(destination)
    if dest.suffix.lower()!=".wav" or dest.exists():raise ValueError("Choose a new WAV file")
    fd,tmp=tempfile.mkstemp(prefix=".record-",suffix=".wav",dir=dest.parent);os.close(fd)
    try:
        with wave.open(tmp,"wb") as w:
            w.setparams((1,2,RATE,0,"NONE",""))
            remaining=seconds*RATE
            while remaining:
                if cancel():raise InterruptedError("Recording cancelled")
                count=min(BLOCK,remaining)
                pcm=read_block(count)
                if len(pcm)!=count*2:raise IOError("Incomplete microphone block")
                w.writeframesraw(pcm);remaining-=count
        if cancel():raise InterruptedError("Recording cancelled")
        # Hard link publishes only if the destination does not already exist.
        # Fail closed on filesystems that do not support this operation.
        os.link(tmp,dest)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def microphone_wav(destination,seconds,device,cancel):
    import sounddevice as sd
    sd.check_input_settings(device=device,channels=1,dtype="int16",samplerate=RATE)
    with sd.RawInputStream(device=device,channels=1,dtype="int16",samplerate=RATE,blocksize=BLOCK) as stream:
        def read(n):
            data,overflow=stream.read(n)
            if overflow:raise IOError("Microphone overflow; retry recording")
            return bytes(data)
        record_wav(destination,seconds,read,cancel)
