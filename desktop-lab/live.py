"""Audio transport shared by the GUI and device-free integration tests."""
import threading
import time
from native import Engine, FRAME, RATE
from features import Soundboard, ramp_blend_pcm16, MonitorBuffer

class Live:
    def __init__(self,lib,input_id,output_id,channels,settings,mode,blend=None,monitor=None,*,audio):
        self.audio=audio
        self.stop_event=threading.Event()
        self.error=None
        self.blocks=0
        self.xruns=0
        self.max_ms=0.
        self.input_peak=0.
        self.engine=Engine(lib,mode)
        self.second=None;self.blend=blend;self.last_blend=blend[1] if blend else 0
        self.board=Soundboard()
        self.channels=channels
        self.settings=settings
        self.stream=None
        self.monitor_stream=None;self.monitor_buffer=None;self.monitor_error=None;self.monitor_xruns=0
        self.silence=bytes(FRAME*channels*2)
        try:
            if blend is not None:
                if mode!=4 or blend[0][1]!=4:raise ValueError("Микшер доступен для Classic DSP")
                self.second=Engine(lib,4)
                if self.second.delay_ms!=self.engine.delay_ms:raise ValueError("Разная задержка голосов")
                self.secondary_buffer=bytearray(FRAME*channels*2)
            if monitor is not None:
                device,monitor_channels=monitor
                self.monitor_buffer=MonitorBuffer(channels,monitor_channels)
                self.monitor_stream=self.audio.RawOutputStream(device=device,channels=monitor_channels,dtype="int16",
                    samplerate=RATE,blocksize=FRAME,latency="low",callback=self.monitor_callback)
                self.monitor_stream.start()
            self.stream=self.audio.RawStream(device=(input_id,output_id),channels=(1,channels),
                dtype="int16",samplerate=RATE,blocksize=FRAME,latency="low",callback=self.callback)
            self.stream.start()
        except BaseException:
            self.close()
            raise
    def callback(self,indata,outdata,frames,timing,status):
        if frames!=FRAME:
            outdata[:]=bytes(len(outdata))
            self.error="Unexpected audio block size"
            self.stop_event.set()
            raise self.audio.CallbackAbort
        outdata[:]=self.silence
        if self.stop_event.is_set(): raise self.audio.CallbackAbort
        try:
            started=time.perf_counter()
            samples=memoryview(indata).cast('h')
            self.input_peak=max(abs(min(samples)),abs(max(samples)))/32768
            settings=self.settings
            self.engine.process(indata,outdata,self.channels,*settings)
            if self.second is not None:
                p,percent=self.blend
                self.second.process(indata,self.secondary_buffer,self.channels,*p[2:],settings[-1])
                ramp_blend_pcm16(outdata,self.secondary_buffer,self.channels,self.last_blend,percent)
                self.last_blend=percent
            self.board.mix(outdata,self.channels,master_gain=settings[-1])
            if self.monitor_buffer is not None and not self.monitor_error:
                try:self.monitor_buffer.push(outdata)
                except Exception as e:self.monitor_error=str(e)
            self.max_ms=max(self.max_ms,(time.perf_counter()-started)*1000)
            self.blocks+=1
            if status: self.xruns+=1
        except Exception as e:
            outdata[:]=self.silence
            self.error=str(e)
            self.stop_event.set()
            raise self.audio.CallbackAbort
    def monitor_callback(self,outdata,frames,timing,status):
        if frames!=FRAME:
            outdata[:]=bytes(len(outdata));self.monitor_error="Unexpected monitor block size";raise self.audio.CallbackAbort
        outdata[:]=self.monitor_buffer.silence
        if self.stop_event.is_set() or self.monitor_error:raise self.audio.CallbackAbort
        try:
            if status:self.monitor_xruns+=1
            outdata[:]=self.monitor_buffer.pull()
        except Exception as e:
            outdata[:]=self.monitor_buffer.silence;self.monitor_error=str(e);raise self.audio.CallbackAbort
    def close(self):
        self.stop_event.set()
        try:
            if self.stream is not None:
                try: self.stream.abort()
                finally: self.stream.close()
        finally:
            self.stream=None
            try:
                if self.monitor_stream is not None:
                    try:self.monitor_stream.abort()
                    finally:self.monitor_stream.close()
            finally:
                self.monitor_stream=None
                try:self.engine.close()
                finally:
                    if self.second is not None:self.second.close();self.second=None
