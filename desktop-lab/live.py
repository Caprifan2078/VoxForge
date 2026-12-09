"""Audio transport shared by the GUI and device-free integration tests."""
import threading
import time
from native import Engine, FRAME, RATE
from features import Soundboard, ramp_blend_pcm16, MonitorBuffer, load_clip, validate_preset, MAX_CLIP
from contextlib import ExitStack
from concurrent.futures import Future
from pathlib import Path
import array
import os
import sys
import tempfile
import wave

def monitor_format(audio,device):
    """Probe only the already-confirmed monitor; never substitute another device."""
    for channels in (1,2):
        try:
            audio.check_output_settings(device=device,channels=channels,dtype="int16",samplerate=RATE)
            return (device,channels),None
        except audio.PortAudioError as exc:
            last_error=str(exc)
    return None,"Мониторинг недоступен: "+last_error


class LiveShutdownError(RuntimeError):
    """Stream closure was not confirmed. Owner must remain alive."""
    def __init__(self, owner, detail):
        super().__init__(detail)
        self.owner=owner


class Live:
    def __init__(self,lib,input_id,output_id,channels,settings,mode,blend=None,monitor=None,*,audio,route_guard=None):
        self.audio=audio
        self.stop_event=threading.Event()
        self.error=None
        self.route_guard=route_guard
        self._route_deadline=0.
        self._route_due=0.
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
        self._close_failure=None
        self.monitor_stream=None;self.monitor_error=None;self.monitor_xruns=0
        self._output_state=(False,None)
        self.silence=bytes(FRAME*channels*2)
        try:
            self._refresh_route(force=True)
            if blend is not None:
                if mode not in (2,4,8,10,12) or blend[0][1]!=mode:raise ValueError("Микшер требует одинаковый DSP без шумоподавления")
                self.second=Engine(lib,mode)
                if self.second.delay_ms!=self.engine.delay_ms:raise ValueError("Разная задержка голосов")
                self.secondary_buffer=bytearray(FRAME*channels*2)
            if monitor is not None:
                device,monitor_channels=monitor
                self._output_state=(False,MonitorBuffer(channels,monitor_channels))
                try:
                    self.monitor_stream=self.audio.RawOutputStream(device=device,channels=monitor_channels,dtype="int16",
                        samplerate=RATE,blocksize=FRAME,latency="low",callback=self.monitor_callback)
                    self.monitor_stream.start()
                except Exception as exc:
                    self.monitor_error=f"Не удалось запустить мониторинг: {exc}"
                    # Optional monitoring may fail independently. If cleanup
                    # itself fails, do not open the primary route.
                    self._close_stream("monitor_stream")
            self._refresh_route(force=True)
            self.stream=self.audio.RawStream(device=(input_id,output_id),channels=(1,channels),
                dtype="int16",samplerate=RATE,blocksize=FRAME,latency="low",callback=self.callback)
            self._refresh_route(force=True)
            self.stream.start()
        except BaseException as exc:
            try:self.close()
            except LiveShutdownError as cleanup:raise cleanup from exc
            raise
    def _refresh_route(self,force=False):
        if self.route_guard is None:return
        if self.stop_event.is_set():raise RuntimeError(self.error or "LIVE остановлен")
        now=time.monotonic()
        if not force and now<self._route_due:return
        self.route_guard()
        # A long verification cannot grant a new lease from its end time.
        if self.stop_event.is_set() or time.monotonic()>=now+2.:
            raise RuntimeError("Истекло подтверждение аудиомаршрута")
        self._route_deadline=now+2.
        self._route_due=now+.75

    def _route_expired(self):
        if self.route_guard is None:return False
        if time.monotonic()<self._route_deadline:return False
        self.error="Подтверждение аудиомаршрута истекло"
        self.stop_event.set()
        return True

    @property
    def monitor_buffer(self):return self._output_state[1]
    @property
    def muted(self):return self._output_state[0]
    def set_muted(self,muted):
        """One UI writer; immutable snapshot for each audio callback.
        Swap queue on transition, so queued pre-mute blocks cannot replay.
        Hardware buffers already submitted are outside this guarantee."""
        muted=bool(muted)
        old=self._output_state
        if muted==old[0]:return
        b=old[1]
        replacement=MonitorBuffer(b.source_channels,b.channels,b.queue.maxlen,b.prime) if b is not None else None
        if replacement is not None:
            replacement.underruns=b.underruns;replacement.overruns=b.overruns
        self._output_state=(muted,replacement)
        if muted:self.board.stop()
    def callback(self,indata,outdata,frames,timing,status):
        if frames!=FRAME or len(indata)!=FRAME*2 or len(outdata)!=len(self.silence):
            outdata[:]=bytes(len(outdata))
            self.error="Unexpected audio block size"
            self.stop_event.set()
            raise self.audio.CallbackAbort
        outdata[:]=self.silence
        if self.stop_event.is_set() or self._route_expired(): raise self.audio.CallbackAbort
        try:
            started=time.perf_counter()
            output_state=self._output_state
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
            if output_state[0] or self._output_state is not output_state:
                outdata[:]=self.silence
            elif output_state[1] is not None and not self.monitor_error:
                try:output_state[1].push(outdata)
                except Exception as e:self.monitor_error=str(e)
            if self._output_state is not output_state or self.stop_event.is_set() or self._route_expired():outdata[:]=self.silence
            self.max_ms=max(self.max_ms,(time.perf_counter()-started)*1000)
            self.blocks+=1
            if status: self.xruns+=1
        except Exception as e:
            outdata[:]=self.silence
            self.error=str(e)
            self.stop_event.set()
            raise self.audio.CallbackAbort
    def monitor_callback(self,outdata,frames,timing,status):
        state=self._output_state;buffer=state[1]
        if buffer is None or frames!=FRAME or len(outdata)!=len(buffer.silence):
            outdata[:]=bytes(len(outdata));self.monitor_error="Unexpected monitor block size";raise self.audio.CallbackAbort
        outdata[:]=buffer.silence
        if self.stop_event.is_set() or self.monitor_error or self._route_expired():raise self.audio.CallbackAbort
        try:
            if status:self.monitor_xruns+=1
            if not state[0]:outdata[:]=buffer.pull()
            if self._output_state is not state or self.stop_event.is_set() or self.monitor_error or self._route_expired():outdata[:]=buffer.silence
        except Exception as e:
            outdata[:]=buffer.silence;self.monitor_error=str(e);raise self.audio.CallbackAbort
    def health(self):
        """Poll device state on the UI thread; never let a driver error escape.
        The primary route fails closed; headphone monitoring is optional.
        Both error states are sticky until the user restarts LIVE.
        """
        if self._close_failure is not None:
            return str(self._close_failure),self.monitor_error
        if not self.error and self.route_guard is not None:
            try:
                if not self._route_expired():self._refresh_route()
            except Exception as exc:
                self.error=f"Аудиомаршрут больше не подтверждён: {exc}"
                self.stop_event.set()
        if not self.error:
            try:
                if self.stream is None or not self.stream.active:
                    self.error="Основной аудиопоток остановлен"
            except Exception as exc:
                self.error=f"Основное аудиоустройство недоступно: {exc}"
        if self.error:
            self.stop_event.set()
        if self.monitor_buffer is not None and not self.monitor_error:
            try:
                if self.monitor_stream is None or not self.monitor_stream.active:
                    self.monitor_error="Мониторинг остановлен"
            except Exception as exc:
                self.monitor_error=f"Устройство мониторинга недоступно: {exc}"
        return self.error,self.monitor_error

    def _close_stream(self,attr):
        stream=getattr(self,attr)
        if stream is None:return
        # sounddevice 0.5.3 otherwise ignores native abort/close errors.
        # A failed close also nulls its PaStream pointer, so never retry it.
        try:
            try:stream.abort(ignore_errors=False)
            except Exception:pass  # successful close is the final ownership barrier
            stream.close(ignore_errors=False)
        except Exception as exc:
            self.stop_event.set()
            if self._close_failure is None:
                self._close_failure=LiveShutdownError(self,f"Закрытие аудиопотока не подтверждено: {exc}")
            raise self._close_failure from exc
        setattr(self,attr,None)

    def close(self):
        self.stop_event.set()
        if self._close_failure is not None:raise self._close_failure
        failure=None
        for attr in ("stream","monitor_stream"):
            try:self._close_stream(attr)
            except LiveShutdownError as exc:failure=exc
        if failure is not None:raise failure
        # No DSP destruction while a native callback may still be in process().
        self.engine.close()
        if self.second is not None:self.second.close();self.second=None

def start_render_task(operation,*args):
    """Run one bounded file operation away from Tk; never access UI here."""
    future=Future()
    def work():
        if not future.set_running_or_notify_cancel():return
        try:future.set_result(operation(*args))
        except BaseException as exc:future.set_exception(exc)
    threading.Thread(target=work,name="vox-offline-render",daemon=False).start()
    return future

def render_clip(lib,source,preset,blend=None,gain=.25,*,cancel=lambda:False):
    """Render bounded PCM without opening devices; compensate declared DSP delay."""
    import math
    p=validate_preset(preset)
    if type(gain) not in (int,float) or not math.isfinite(gain) or not 0<=gain<=1:
        raise ValueError("Invalid gain")
    if not isinstance(source,bytes) or not 0<len(source)<=MAX_CLIP*2 or len(source)%2:
        raise ValueError("Invalid source PCM")
    with ExitStack() as stack:
        primary=stack.enter_context(Engine(lib,p[1]))
        secondary=None
        if blend is not None:
            extra,ratio=blend;extra=validate_preset(extra)
            if p[1] not in (2,4,8,10,12) or extra[1]!=p[1] or type(ratio)!=int or not 0<=ratio<=100:
                raise ValueError("Invalid Classic mixer")
            secondary=stack.enter_context(Engine(lib,p[1]))
            if secondary.delay_ms!=primary.delay_ms:raise ValueError("Incompatible delay")
        delay=round(primary.delay_ms*48)
        if not 0<=delay<=RATE:raise ValueError("Unexpected DSP delay")
        # Warm the gain ramp with silence before the actual source.
        silence=bytes(FRAME*2);out=bytearray(FRAME*2);other=bytearray(FRAME*2)
        primary.process(silence,out,1,*p[2:],gain)
        if secondary is not None:secondary.process(silence,other,1,*extra[2:],gain)
        n=len(source)//2
        total=((n+delay+FRAME-1)//FRAME)*FRAME
        padded=source+bytes(2*(total-n));rendered=bytearray()
        for start in range(0,len(padded),FRAME*2):
            if cancel():raise InterruptedError("Обработка WAV отменена")
            block=padded[start:start+FRAME*2]
            primary.process(block,out,1,*p[2:],gain)
            if secondary is not None:
                secondary.process(block,other,1,*extra[2:],gain)
                ramp_blend_pcm16(out,other,1,ratio,ratio)
            rendered.extend(out)
        return bytes(rendered[delay*2:(delay+n)*2])

def export_clip(lib,source,output,preset,blend=None,gain=.25):
    """Atomically export exact-duration 48 kHz mono WAV; never overwrite source."""
    src=Path(source).resolve();dest=Path(output).resolve()
    if src==dest or dest.suffix.lower()!=".wav" or not dest.parent.is_dir():
        raise ValueError("Choose a separate WAV output")
    data=render_clip(lib,load_clip(src),preset,blend,gain)
    if sys.byteorder!="little":
        pcm=array.array("h");pcm.frombytes(data);pcm.byteswap();data=pcm.tobytes()
    fd,tmp=tempfile.mkstemp(prefix=".vox-preview-",suffix=".wav",dir=dest.parent);os.close(fd)
    try:
        with wave.open(tmp,"wb") as w:
            w.setparams((1,2,RATE,0,"NONE",""));w.writeframes(data)
        os.replace(tmp,dest)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return len(data)//2


def quick_audition(lib,preset,blend,gain,source,mic,output,cancel,*,audio,check=lambda:None,comparison=None,comparison_kind="profile"):
    """Bounded in-memory sample or 3 s capture, then processed playback.
    Never open input and output concurrently. No recording saved to disk.
    """
    if comparison_kind not in ("profile","variant","retune"):raise ValueError("Invalid A/B kind")
    if comparison is not None:
        preset=validate_preset(preset);comparison=validate_preset(comparison)
        same_profile_parameters=((preset[1],comparison[1]) in ((4,10),(5,11),(12,4),(13,5)) and comparison[:1]+comparison[2:]==preset[:1]+preset[2:])
        same_variant_engine=(preset[1]==comparison[1] and preset[1] not in (0,1) and preset[0].endswith(" · стиль") and comparison[0]==preset[0][:-len(" · стиль")]+" · проба" and preset[2:]!=comparison[2:])
        same_retune_parameters=(preset[:2]==comparison[:2] and preset[1] not in (0,1) and preset[4]==comparison[4] and preset[2:]!=comparison[2:])
        valid={"profile":same_profile_parameters,"variant":same_variant_engine,"retune":same_retune_parameters}[comparison_kind]
        if (source is None and mic is None) or blend is not None or not valid:
            raise ValueError("A/B: нужна одна фраза, совместимые пресеты и выключенный микшер.")
    if cancel():raise InterruptedError("Тест отменён")
    if source is None:
        check()
        audio.check_input_settings(device=mic,channels=1,dtype="int16",samplerate=RATE)
        check()
        if cancel():raise InterruptedError("Тест отменён")
        parts=[]
        with audio.RawInputStream(device=mic,channels=1,dtype="int16",samplerate=RATE,blocksize=FRAME) as stream:
            for _ in range(300):
                if cancel():stream.abort();raise InterruptedError("Тест отменён")
                data,overflow=stream.read(FRAME)
                if cancel():stream.abort();raise InterruptedError("Тест отменён")
                if overflow or len(data)!=FRAME*2:raise RuntimeError("Сбой записи микрофона")
                parts.append(bytes(data))
        pcm=b"".join(parts)
        peak=max(abs(v) for v in array.array("h",pcm))
        if peak<100:raise ValueError("Микрофон почти не слышен. Проверьте разрешение и уровень входа.")
    else:
        pcm=load_clip(source,cancel=cancel);peak=None
    if cancel():raise InterruptedError("Тест отменён")
    result=render_clip(lib,pcm,preset,blend,min(.25,gain),cancel=cancel)
    if cancel():raise InterruptedError("Тест отменён")
    if comparison is not None:
        second=render_clip(lib,pcm,comparison,None,min(.25,gain),cancel=cancel)
        if cancel():raise InterruptedError("Тест отменён")
        # Same PCM and master gain. 600 ms silence makes the split audible.
        result+=bytes(int(RATE*.6)*2)+second
    check()
    channels=1
    try:audio.check_output_settings(device=output,channels=1,dtype="int16",samplerate=RATE)
    except audio.PortAudioError:
        channels=2;audio.check_output_settings(device=output,channels=2,dtype="int16",samplerate=RATE)
    check()
    if cancel():raise InterruptedError("Тест отменён")
    with audio.RawOutputStream(device=output,channels=channels,dtype="int16",samplerate=RATE,blocksize=FRAME) as stream:
        for i in range(0,len(result),FRAME*2):
            if cancel():stream.abort();raise InterruptedError("Тест отменён")
            block=result[i:i+FRAME*2]
            if channels==2:
                mono=array.array("h",block)
                block=array.array("h",(v for v in mono for _ in range(2))).tobytes()
            underflow=stream.write(block)
            if cancel():stream.abort();raise InterruptedError("Тест отменён")
            if underflow:raise RuntimeError("Сбой воспроизведения")
    report={"seconds":len(pcm)/2/RATE,"input_peak":peak}
    if comparison is not None:report["comparison_seconds"]=len(result)/2/RATE
    return report
