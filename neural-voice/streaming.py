"""Experimental buffered neural voice streaming. No audio I/O in the model worker."""
import math
import queue
import time
import numpy as np
from scipy.signal import resample_poly

RATE=22050
DEVICE_RATE=48000
HOP=RATE
OVERLAP=RATE//5
WINDOW=HOP+OVERLAP
DEVICE_HOP=DEVICE_RATE
DEVICE_OVERLAP=DEVICE_RATE//5
DEVICE_WINDOW=DEVICE_HOP+DEVICE_OVERLAP
BLOCK=960
BLOCKS_PER_HOP=DEVICE_HOP//BLOCK

class Stitcher:
    """One second hop, 200 ms overlap. Fixed crossfade, not phase-aligned SOLA."""
    def __init__(self,convert):
        self.convert=convert
        self.tail=None
        self.count=0
        # Complementary raised-cosine weights preserve a constant or identical signal.
        self.fade=(.5-.5*np.cos(np.linspace(0,np.pi,OVERLAP,dtype=np.float32))).astype(np.float32)
    def push(self,window):
        window=np.asarray(window,dtype=np.float32)
        if window.shape!=(WINDOW,) or not np.isfinite(window).all():
            raise ValueError("Invalid neural window")
        if float(np.sqrt(np.mean(window*window)))<.003:
            z=np.zeros(WINDOW,dtype=np.float32)
        else:
            z=np.asarray(self.convert(window,self.count),dtype=np.float32)
            if z.shape!=(WINDOW,) or not np.isfinite(z).all() or np.max(np.abs(z))>1.001:
                raise ValueError("Invalid neural output")
        out=z[:HOP].copy()
        if self.tail is not None:
            out[:OVERLAP]=self.tail*(1-self.fade)+out[:OVERLAP]*self.fade
        self.tail=z[HOP:].copy()
        self.count+=1
        return out
    def reset(self):
        self.tail=None;self.count=0

class AudioBuffers:
    """Bounded duplex transport; callback never runs inference or waits for worker."""
    def __init__(self,channels):
        if channels not in (1,2):raise ValueError("Expected mono or stereo")
        self.channels=channels
        self.input=queue.Queue(maxsize=150)
        self.output=queue.Queue(maxsize=3)
        self.current=b"";self.offset=0;self.started=False
        self.silence=bytes(BLOCK*channels*2)
        self.error=None
    def exchange(self,indata,outdata,frames):
        if frames!=BLOCK or len(indata)!=BLOCK*2 or len(outdata)!=len(self.silence):
            self.error="Unexpected audio block size"
            outdata[:]=bytes(len(outdata))
            return False
        outdata[:]=self.silence
        if self.error:return False
        try:self.input.put_nowait(bytes(indata))
        except queue.Full:
            self.error="Capture backlog; neural CPU too slow";return False
        if not self.started:
            # Buffer two complete processed hops to absorb inference jitter.
            if self.output.qsize()<2:return True
            self.started=True
        if self.offset==len(self.current):
            try:self.current=self.output.get_nowait();self.offset=0
            except queue.Empty:
                self.error="Neural output underrun; stopped instead of sending dry voice";return False
        end=self.offset+len(self.silence)
        outdata[:]=self.current[self.offset:end];self.offset=end
        return True
    def publish(self,mono,gain=.25):
        if not math.isfinite(gain) or not 0<=gain<=.5:raise ValueError("Unsafe output gain")
        mono=np.asarray(mono,dtype=np.float32)
        if mono.shape!=(HOP,) or not np.isfinite(mono).all():raise ValueError("Invalid output hop")
        x=resample_poly(mono,320,147)
        if x.shape!=(DEVICE_HOP,):raise ValueError("Output resampling length")
        pcm=np.rint(np.clip(x*gain,-.98,.98)*32767).astype("<i2")
        if self.channels==2:pcm=np.repeat(pcm,2)
        try:self.output.put_nowait(pcm.tobytes())
        except queue.Full:raise RuntimeError("Output backlog; stopped")

def live_session(model,reference,input_id,output_id,cancel,strength=1.,gain=.25):
    """Actual mic -> selected output. Delayed prototype; requires physical testing."""
    import sounddevice as sd
    if not 0<strength<=1:raise ValueError("LIVE neural strength must be positive")
    a=sd.query_devices(input_id);b=sd.query_devices(output_id)
    if input_id==output_id or a["hostapi"]!=b["hostapi"]:
        raise ValueError("Select distinct input/output on the same host API")
    sd.check_input_settings(device=input_id,channels=1,dtype="int16",samplerate=DEVICE_RATE)
    channels=1
    try:sd.check_output_settings(device=output_id,channels=1,dtype="int16",samplerate=DEVICE_RATE)
    except sd.PortAudioError:
        channels=2;sd.check_output_settings(device=output_id,channels=2,dtype="int16",samplerate=DEVICE_RATE)
    model.reference_embedding(reference)
    if cancel():return {"hops":0,"max_compute_seconds":0.}
    buffers=AudioBuffers(channels)
    stitch=Stitcher(lambda x,i:model.convert(x,reference,seed=i,strength=strength)[0])
    def callback(indata,outdata,frames,timing,status):
        if cancel():
            outdata[:]=bytes(len(outdata));raise sd.CallbackAbort
        if status.input_overflow or status.output_underflow or status.input_underflow or status.output_overflow:
            buffers.error="Audio device overflow/underflow"
            outdata[:]=bytes(len(outdata));raise sd.CallbackAbort
        if not buffers.exchange(indata,outdata,frames):raise sd.CallbackAbort
    # Worker holds at most one window plus a capture block. No unbounded queue.
    pending=bytearray();max_compute=0.
    with sd.RawStream(device=(input_id,output_id),channels=(1,channels),
                      dtype="int16",samplerate=DEVICE_RATE,blocksize=BLOCK,
                      latency="high",callback=callback) as stream:
        try:
            while not cancel():
                if buffers.error:raise RuntimeError(buffers.error)
                if not stream.active:raise RuntimeError("Audio stream stopped")
                try:pending.extend(buffers.input.get(timeout=.1))
                except queue.Empty:continue
                if len(pending)<DEVICE_WINDOW*2:continue
                begin=time.perf_counter()
                window=np.frombuffer(pending[:DEVICE_WINDOW*2],dtype="<i2").astype(np.float32)/32768
                del pending[:DEVICE_HOP*2]
                source=resample_poly(window,147,320).astype(np.float32)
                out=stitch.push(source)
                max_compute=max(max_compute,time.perf_counter()-begin)
                if cancel():break
                if buffers.error:raise RuntimeError(buffers.error)
                buffers.publish(out,gain)
        finally:
            # Never drain buffered transformed speech after Stop/error.
            stream.abort()
    return {"hops":stitch.count,"max_compute_seconds":max_compute}
