"""Experimental buffered neural voice streaming. No audio I/O in the model worker."""
import math
from collections import deque
from dataclasses import dataclass
import queue
import time
import numpy as np
from scipy.signal import firwin, resample_poly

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
LOW_LATENCY_GUARD_MS=160
# 147 samples at 22.05 kHz map to exactly 320 samples at 48 kHz.
# Retain this FIR guard between hops rather than zero-padding every boundary.
OUTPUT_RESAMPLE_CONTEXT=147
OUTPUT_RESAMPLE_CONTEXT_DEVICE=320
OUTPUT_RESAMPLER_DELAY_MS=OUTPUT_RESAMPLE_CONTEXT*1000/RATE

# Both 48 kHz <-> 22.05 kHz directions use the same reduced max factor.
# Match scipy.signal.resample_poly's default float32 Kaiser FIR exactly.
def _live_filter():
    taps=firwin(6401,1./320,window=('kaiser',5.)).astype(np.float32)
    taps.setflags(write=False)
    return taps

_LIVE_FILTER=_live_filter()

@dataclass(frozen=True)
class StreamConfig:
    hop_ms:int=1000
    overlap_ms:int=200
    context_ms:int=0
    def __post_init__(self):
        if any(type(n)!=int or n<0 or n%20 for n in (self.hop_ms,self.overlap_ms,self.context_ms)):
            raise ValueError("Invalid stream timing")
        if not 200<=self.hop_ms<=1000 or not 20<=self.overlap_ms<=self.hop_ms or not (1000<=self.hop_ms+self.overlap_ms+self.context_ms<=1400 or (self.hop_ms,self.overlap_ms,self.context_ms)==(300,60,240)):
            raise ValueError("Invalid neural context")
    @property
    def hop(self):return RATE*self.hop_ms//1000
    @property
    def overlap(self):return RATE*self.overlap_ms//1000
    @property
    def context(self):return RATE*self.context_ms//1000
    @property
    def window(self):return self.hop+self.overlap+self.context
    @property
    def device_hop(self):return DEVICE_RATE*self.hop_ms//1000
    @property
    def device_window(self):return DEVICE_RATE*(self.hop_ms+self.overlap_ms+self.context_ms)//1000
    @property
    def device_context(self):return DEVICE_RATE*self.context_ms//1000

STABLE=StreamConfig()
FAST=StreamConfig(600,120,280)
# Experimental: same one-second model context, shorter forward hop.
RAPID=StreamConfig(400,80,520)
# Explicit experimental profile, not eligible for automatic selection yet.
SHORT=StreamConfig(300,60,240)
# Research PR28: 1.4s past context recovered an active failure on RAPID.
# Explicit selection only; 320ms CPU margin can reject this profile.
CONTEXT_RAPID=StreamConfig(400,80,920)


def peak_frame_power(samples):
    """Peak 20 ms mean-square energy, including half-frame shifted windows.

    Overlap avoids suppressing brief activity merely because it straddles a
    frame boundary. No padding or audio from discarded context is introduced.
    All streaming profiles contain a whole number of 20 ms frames.
    """
    frame=RATE//50
    if samples.ndim!=1 or not len(samples) or len(samples)%frame:
        raise ValueError("Invalid activity frame length")
    frames=samples.reshape(-1,frame)
    peak=float(np.max(np.einsum("ij,ij->i",frames,frames,dtype=np.float64)/frame))
    if len(samples)>frame:
        shift=frame//2
        shifted=samples[shift:shift+len(samples)-frame].reshape(-1,frame)
        other=float(np.max(np.einsum("ij,ij->i",shifted,shifted,dtype=np.float64)/frame))
        if not math.isfinite(other):raise ValueError("Invalid activity audio")
        peak=max(peak,other)
    if not math.isfinite(peak):raise ValueError("Invalid activity audio")
    return peak

def has_active_frame(samples):
    """Energy gate only, not a speech classifier."""
    return peak_frame_power(samples)>=.003**2


class Stitcher:
    """Fixed crossfade, not phase-aligned SOLA."""
    def __init__(self,convert,config=STABLE):
        self.convert=convert;self.config=config
        self.tail=None
        self.count=0
        # Complementary raised-cosine weights preserve a constant or identical signal.
        self.fade=(.5-.5*np.cos(np.linspace(0,np.pi,config.overlap,dtype=np.float32))).astype(np.float32)
    def push(self,window):
        window=np.asarray(window,dtype=np.float32)
        c=self.config
        if window.shape!=(c.window,) or not np.isfinite(window).all():
            raise ValueError("Invalid neural window")
        # Old voiced context alone must not trigger synthesis of a silent hop.
        if not has_active_frame(window[c.context:]):
            z=np.zeros(c.window,dtype=np.float32)
        else:
            z=np.asarray(self.convert(window,self.count),dtype=np.float32)
            if z.shape!=(c.window,) or not np.isfinite(z).all() or np.max(np.abs(z))>1.001:
                raise ValueError("Invalid neural output")
        # Drop left context before emitting the hop. The overlap belongs to
        # the same absolute source interval in both consecutive windows.
        out=z[c.context:c.context+c.hop].copy()
        if self.tail is not None:
            out[:c.overlap]=self.tail*(1-self.fade)+out[:c.overlap]*self.fade
        self.tail=z[c.context+c.hop:].copy()
        self.count+=1
        return out
    def reset(self):
        self.tail=None;self.count=0

class SpeechWatchdog:
    """Fail closed on sustained loss of active speech in the emitted hop.

    This is an amplitude sanity check, not VAD, ASR or perceptual quality.
    Brief losses and quiet pauses are tolerated; no dry signal is substituted.
    The watchdog belongs to a single worker/session.
    """
    def __init__(self,config):
        self.config=config
        self.lost_hops=0

    def observe(self,window,emitted):
        c=self.config
        source=np.asarray(window,dtype=np.float32)
        output=np.asarray(emitted,dtype=np.float32)
        if source.shape!=(c.window,) or output.shape!=(c.hop,):
            raise ValueError("Invalid speech watchdog framing")
        active=source[c.context:c.context+c.hop]
        # Match the short-activity gate: a whole-hop average can hide a
        # lost syllable, and can also misclassify valid short output as silence.
        try:
            input_power=peak_frame_power(active)
            output_power=peak_frame_power(output)
        except ValueError as exc:
            raise ValueError("Invalid speech watchdog audio") from exc
        if input_power>=.003**2 and output_power<.0001**2:
            self.lost_hops+=1
            if self.lost_hops>=3:
                raise RuntimeError("Нейросеть теряет активную речь. LIVE остановлен; исходный голос не передаётся.")
        else:
            self.lost_hops=0


def _decode_capture(pcm,config):
    if len(pcm)!=config.device_window*2:raise ValueError("Invalid capture window")
    window=np.frombuffer(pcm,dtype="<i2").astype(np.float32)/32768
    x=resample_poly(window,147,320,window=_LIVE_FILTER).astype(np.float32)
    if x.shape!=(config.window,):raise ValueError("Capture resampling length")
    return x


class CaptureAssembler:
    """Collect exact 20 ms PCM blocks, retaining only the required overlap/context."""
    def __init__(self,config=STABLE):
        self.config=config
        self.pending=bytearray(config.device_context*2)
    def push(self,pcm):
        if len(pcm)!=BLOCK*2:raise ValueError("Invalid capture block")
        self.pending.extend(pcm)
        c=self.config
        if len(self.pending)<c.device_window*2:return None
        if len(self.pending)!=c.device_window*2:raise ValueError("Capture framing drift")
        pcm=self.pending[:c.device_window*2]
        del self.pending[:c.device_hop*2]
        return _decode_capture(pcm,c)

class OutputResampler:
    """Continuous 22.05 -> 48 kHz resampling across independently published hops.

    A 147-sample (6.67 ms) guard is carried between calls. The first hop
    starts with 320 silent output samples; later hops emit the preceding held
    tail before current audio. Concatenated output therefore matches one
    continuous resample shifted by 6.67 ms. Stop intentionally discards the
    final held tail instead of draining audio after cancellation.
    """
    def __init__(self):
        self.left=None
        self.pending=None

    def process(self,samples):
        x=np.asarray(samples,dtype=np.float32)
        if (x.ndim!=1 or x.size<2*OUTPUT_RESAMPLE_CONTEXT or
                x.size%OUTPUT_RESAMPLE_CONTEXT or not np.isfinite(x).all()):
            raise ValueError("Invalid output resampler input")
        device_size=x.size*320//147
        if x.size*320%147 or device_size<=OUTPUT_RESAMPLE_CONTEXT_DEVICE:
            raise ValueError("Invalid output resampler framing")
        if self.pending is None:
            y=resample_poly(x,320,147,window=_LIVE_FILTER,padtype="line")
            out=np.concatenate((np.zeros(OUTPUT_RESAMPLE_CONTEXT_DEVICE,dtype=np.float32),
                                y[:-OUTPUT_RESAMPLE_CONTEXT_DEVICE]))
        else:
            if self.left is None:
                raise RuntimeError("Output resampler context is incomplete")
            extended=np.concatenate((self.left,self.pending,x))
            y=resample_poly(extended,320,147,window=_LIVE_FILTER)
            start=OUTPUT_RESAMPLE_CONTEXT_DEVICE
            out=y[start:start+device_size]
        if out.shape!=(device_size,) or not np.isfinite(out).all():
            raise ValueError("Output resampling length or content")
        self.left=x[-2*OUTPUT_RESAMPLE_CONTEXT:-OUTPUT_RESAMPLE_CONTEXT].copy()
        self.pending=x[-OUTPUT_RESAMPLE_CONTEXT:].copy()
        return out


class OutputLevel:
    """UI writes one validated scalar; audio callback reads it at each block."""
    def __init__(self,gain=.25):self.set(gain)
    def set(self,gain):
        if type(gain) not in (int,float) or not math.isfinite(gain) or not 0<=gain<=.5:raise ValueError("Unsafe output gain")
        self.gain=float(gain)

def _model_stage_metrics(stats):
    """Expose finite, non-negative model-stage timings without retaining audio."""
    if not isinstance(stats,dict):return {}
    result={}
    for output,key in (("stft_ms","spectrogram_seconds"),("encoder_ms","embedding_seconds"),
                       ("decoder_ms","decoder_seconds"),("model_ms","inference_seconds")):
        value=stats.get(key)
        if isinstance(value,(int,float,np.integer,np.floating)) and not isinstance(value,(bool,np.bool_)):
            value=float(value)
            if math.isfinite(value) and value>=0:result[output]=round(value*1000,1)
    return result


class LiveStrength:
    """A positive target shared by UI/worker, smoothed per voiced inference.
    Only the model worker advances the current value; UI only writes target.
    No strength-zero dry bypass during LIVE.
    """
    def __init__(self,value):
        self.set(value);self.current=self.target
    def set(self,value):
        if type(value) not in (int,float) or not math.isfinite(value) or not .01<=value<=1:
            raise ValueError("LIVE strength must be 1–100%")
        self.target=float(value)
    def advance(self):
        target=self.target
        self.current+=max(-.15,min(.15,target-self.current))
        return self.current

class AudioBuffers:
    """Bounded duplex transport; callback never runs inference or waits for worker."""
    def __init__(self,channels,config=STABLE,output_level=None,*,low_latency=False):
        if channels not in (1,2):raise ValueError("Expected mono or stereo")
        if type(low_latency)!=bool:raise ValueError("Invalid startup policy")
        self.low_latency=low_latency
        self.first_ready_block=None
        self.channels=channels;self.config=config;self.output_level=output_level
        self.output_resampler=OutputResampler()
        self.input=queue.Queue(maxsize=150)
        self.output=queue.Queue(maxsize=3)
        self.current=b"";self.offset=0;self.started=False
        self.silence=bytes(BLOCK*channels*2)
        self.error=None
        self.captured_blocks=0;self.played_blocks=0
        self._software_delay_ms=None
        # A short sample-wise ramp avoids a gain step on the processed audio.
        # Callback owns the last applied gain; mute still takes effect immediately.
        self.applied_gain=0.
        self.ramp_frames=DEVICE_RATE//200  # 5 ms, inside one 20 ms block
        self.ramp=np.linspace(0.,1.,self.ramp_frames,dtype=np.float32)
    @property
    def software_delay_ms(self):
        # Approximate buffered software audio (callback queue plus FIR guard),
        # not end-to-end or acoustic latency; no device/driver delay is included.
        return None if self.error or self._software_delay_ms is None else round(self._software_delay_ms+OUTPUT_RESAMPLER_DELAY_MS)
    def exchange(self,indata,outdata,frames):
        if frames!=BLOCK or len(indata)!=BLOCK*2 or len(outdata)!=len(self.silence):
            self.error="Unexpected audio block size"
            outdata[:]=bytes(len(outdata))
            return False
        outdata[:]=self.silence
        if self.error:return False
        try:self.input.put_nowait(bytes(indata));self.captured_blocks+=1
        except queue.Full:
            self.error="Capture backlog; neural CPU too slow";return False
        if not self.started:
            # Default: two processed hops. Experimental: one hop plus
            # 160 ms of callback-clock guard; never publish dry input.
            ready=self.output.qsize()
            if ready<2:
                if not self.low_latency or not ready:return True
                if self.first_ready_block is None:
                    self.first_ready_block=self.captured_blocks
                if self.captured_blocks-self.first_ready_block<LOW_LATENCY_GUARD_MS//20:
                    return True
            self.started=True
        if self.offset==len(self.current):
            try:self.current=self.output.get_nowait();self.offset=0
            except queue.Empty:
                self.error="Neural output underrun; stopped instead of sending dry voice";return False
        end=self.offset+len(self.silence)
        block=self.current[self.offset:end];self.offset=end;self.played_blocks+=1
        if self.output_level is None:outdata[:]=block
        else:
            gain=self.output_level.gain
            if gain==0:
                self.applied_gain=0.
            else:
                pcm=np.frombuffer(block,dtype="<i2").reshape(BLOCK,self.channels).astype(np.float32)
                if gain!=self.applied_gain:
                    n=self.ramp_frames
                    weights=self.applied_gain+(gain-self.applied_gain)*self.ramp
                    pcm[:n]*=weights[:,None]
                    pcm[n:]*=gain
                else:
                    pcm*=gain
                outdata[:]=np.rint(pcm).astype("<i2").tobytes()
                self.applied_gain=gain
                # A concurrent mute request must not be overwritten by the
                # gain ramp. Audio already handed to the driver is irrevocable.
                if self.output_level.gain==0:
                    outdata[:]=self.silence
                    self.applied_gain=0.
        self._software_delay_ms=(self.captured_blocks-self.played_blocks)*BLOCK*1000//DEVICE_RATE
        return True
    def publish(self,mono,gain=.25):
        if not math.isfinite(gain) or not 0<=gain<=(1. if self.output_level is not None else .5):raise ValueError("Unsafe output gain")
        mono=np.asarray(mono,dtype=np.float32)
        if mono.shape!=(self.config.hop,) or not np.isfinite(mono).all():raise ValueError("Invalid output hop")
        x=self.output_resampler.process(mono)
        if x.shape!=(self.config.device_hop,):raise ValueError("Output resampling length")
        pcm=np.rint(np.clip(x*gain,-.98,.98)*32767).astype("<i2")
        if self.channels==2:pcm=np.repeat(pcm,2)
        try:self.output.put_nowait(pcm.tobytes())
        except queue.Full:raise RuntimeError("Output backlog; stopped")

class SilentActiveOutput(ValueError):
    """A valid model buffer lost speech in this profile's emitted interval."""


def probe_profile(convert,reference,config,cancel=lambda:False,clock=time.perf_counter,rounds=3,transport_channels=None,stop_on_overrun=False):
    """Warmup plus 3 timed calls on the selected reference, before mic opens.
    This is a conservative screening test, not a hardware latency guarantee."""
    if type(rounds)!=int or not 3<=rounds<=12:raise ValueError("Invalid preflight rounds")
    x=np.asarray(reference,dtype=np.float32)
    if x.ndim!=1 or not len(x) or not np.isfinite(x).all():
        raise ValueError("Invalid reference for LIVE preflight")
    # Include real speech near either edge without repeating the recording.
    # Select by energy in the emitted hop, not the discarded context.
    if len(x)>RATE*20+1:raise ValueError("Reference too long")
    x=np.pad(x,(config.context,config.overlap))
    if len(x)<config.window:x=np.pad(x,(0,config.window-len(x)))
    energy=np.concatenate(([0.],np.cumsum(x.astype(np.float64)**2)))
    full=energy[config.window:]-energy[:-config.window]
    active=energy[config.context+config.hop:config.context+config.hop+len(full)]-energy[config.context:config.context+len(full)]
    peak=float(np.max(active))
    if peak<config.hop*.003**2:raise ValueError("Reference is too quiet; choose a clear voice sample")
    start_index=int(np.argmax(np.where(active>=peak-max(1e-12,peak*1e-10),full,-1.)))
    sample=x[start_index:start_index+config.window].copy()
    # A finite, correctly sized buffer can still contain no usable audio.
    # Check only the interval actually emitted by the stitcher, and only if
    # its input has energy. Quiet/paused input is not a failed conversion.
    active=sample[config.context:config.context+config.hop]
    input_rms=float(np.sqrt(np.mean(active.astype(np.float64)**2)))
    if input_rms<.003:raise ValueError("Reference is too quiet; choose a clear voice sample")
    # For microphone admission, time the actual capture resampler and PCM
    # publication as well as inference. Build a repeatable device-rate fixture
    # outside the timed interval; no hardware is opened here.
    device_pcm=None;publisher=None
    if transport_channels is not None:
        publisher=AudioBuffers(transport_channels,config,OutputLevel())
        device_sample=resample_poly(sample,320,147,window=_LIVE_FILTER)
        device_pcm=np.clip(np.rint(device_sample*32768),-32768,32767).astype("<i2").tobytes()
    limit=config.hop_ms*.8/1000
    times=[]
    for i in range(rounds+1):
        if cancel():raise InterruptedError("LIVE cancelled before microphone opened")
        start=clock()
        source=sample if device_pcm is None else _decode_capture(device_pcm,config)
        z=np.asarray(convert(source,i),dtype=np.float32)
        if z.shape!=(config.window,) or not np.isfinite(z).all() or np.max(np.abs(z))>1.001:
            raise ValueError("Invalid preflight output")
        emitted=z[config.context:config.context+config.hop]
        output_rms=float(np.sqrt(np.mean(emitted.astype(np.float64)**2)))
        if output_rms<.0001:
            raise SilentActiveOutput("Neural LIVE preflight produced effectively silent active audio")
        if publisher is not None:
            publisher.publish(emitted,1.)
            publisher.output.get_nowait()
        elapsed=clock()-start
        if elapsed<0 or not math.isfinite(elapsed):raise ValueError("Invalid preflight timing")
        if cancel():raise InterruptedError("LIVE cancelled before microphone opened")
        if i:
            times.append(elapsed)
            if stop_on_overrun and elapsed>limit:break
    # Reserve 20% for scheduling, stitching, callbacks and variation.
    return {"max_seconds":max(times),"limit_seconds":limit,"eligible":max(times)<=limit,"measured_calls":len(times)}

def auto_profile(probe,cancel=lambda:False):
    """Admit only profiles that passed their own emitted-speech and CPU checks.

    RAPID and FAST share a model window length but emit different intervals.
    A successful RAPID probe cannot establish FAST output quality or timing.
    Only a profile-specific loss of speech is recoverable; malformed output,
    device/model errors and cancellation must never be treated as fallback.
    """
    failures=[]
    for profile in (RAPID,FAST,STABLE):
        if cancel():raise InterruptedError("LIVE cancelled before microphone opened")
        try:
            result=probe(profile)
        except SilentActiveOutput:
            if cancel():raise InterruptedError("LIVE cancelled before microphone opened")
            failures.append(f"{profile.hop_ms} мс: потеря активной речи")
            continue
        if cancel():raise InterruptedError("LIVE cancelled before microphone opened")
        elapsed=result["max_seconds"]
        if not math.isfinite(elapsed) or elapsed<0:raise ValueError("Invalid preflight timing")
        limit=profile.hop_ms*.8/1000
        if elapsed<=limit:return profile
        failures.append(f"{profile.hop_ms} мс: CPU {elapsed*1000:.0f}/{limit*1000:.0f} мс")
    raise RuntimeError("Ни один автоматический профиль LIVE не прошёл проверку ("+
                       "; ".join(failures)+"). Микрофон не открыт. Используйте быстрый DSP LIVE.")


def preflight_model_profile(model,reference,profile,strength,adjustable,match_volume,cancel=lambda:False,clock=time.perf_counter,transport_channels=None):
    """Check selected strength and, for an adjustable control, full strength.

    Only explicitly silent model output is eligible for automatic profile
    fallback. Invalid model data and arbitrary errors propagate unchanged.
    The two strengths are screening points, not proof for every slider value.
    """
    from voice_converter import SilentConvertedVoice
    if not math.isfinite(strength) or not 0<strength<=1:raise ValueError("Invalid LIVE strength")
    strengths=(strength,1.) if adjustable and strength!=1. else (strength,)
    results=[]
    for amount in strengths:
        def convert(x,i):
            try:return model.convert(x,reference,seed=i,strength=amount,match_volume=match_volume)[0]
            except SilentConvertedVoice as exc:
                raise SilentActiveOutput(f"Neural LIVE preflight produced effectively silent active audio ({amount*100:.0f}%)") from exc
        result=probe_profile(convert,reference,profile,cancel,clock,
                             rounds=12 if profile in (SHORT,CONTEXT_RAPID) else 3,transport_channels=transport_channels,stop_on_overrun=True)
        results.append(result)
        if not result["eligible"]:break
    return {"max_seconds":max(r["max_seconds"] for r in results),
            "limit_seconds":results[0]["limit_seconds"],
            "eligible":len(results)==len(strengths) and all(r["eligible"] for r in results),
            "measured_calls":sum(r["measured_calls"] for r in results)}

def _exchange_live_block(buffers,indata,outdata,frames,status,cancel):
    if cancel():
        outdata[:]=bytes(len(outdata));return False
    if status.input_overflow or status.output_underflow or status.input_underflow or status.output_overflow:
        buffers.error="Audio device overflow/underflow"
        outdata[:]=bytes(len(outdata));return False
    if not buffers.exchange(indata,outdata,frames) or cancel():
        outdata[:]=bytes(len(outdata));return False
    return True


def live_session(model,reference,input_id,output_id,cancel,strength=1.,gain=.25,config=STABLE,match_volume=False,progress=None,output_level=None,strength_control=None,*,low_latency=False,pre_open_check=None):
    """Actual mic -> selected output. Delayed prototype; requires physical testing."""
    if type(low_latency)!=bool:raise ValueError("Invalid startup policy")
    if pre_open_check is not None and not callable(pre_open_check):raise ValueError("Invalid pre-open route check")
    import sounddevice as sd
    if not 0<strength<=1:raise ValueError("LIVE neural strength must be positive")
    if strength_control is not None and not isinstance(strength_control,LiveStrength):raise ValueError("Invalid live strength control")
    if not math.isfinite(gain) or not 0<=gain<=.5:raise ValueError("Unsafe output gain")
    a=sd.query_devices(input_id);b=sd.query_devices(output_id)
    if input_id==output_id or a["hostapi"]!=b["hostapi"]:
        raise ValueError("Select distinct input/output on the same host API")
    sd.check_input_settings(device=input_id,channels=1,dtype="int16",samplerate=DEVICE_RATE)
    channels=1
    try:sd.check_output_settings(device=output_id,channels=1,dtype="int16",samplerate=DEVICE_RATE)
    except sd.PortAudioError:
        channels=2;sd.check_output_settings(device=output_id,channels=2,dtype="int16",samplerate=DEVICE_RATE)
    if progress:progress({"phase":"preflight","hops":0})
    model.reference_embedding(reference)
    if cancel():return {"hops":0,"max_compute_seconds":0.}
    def measure(profile):
        return preflight_model_profile(model,reference,profile,strength,strength_control is not None,match_volume,cancel,transport_channels=channels)
    if config is None:
        config=auto_profile(measure,cancel)
    else:
        try:probe=measure(config)
        except SilentActiveOutput as exc:
            raise RuntimeError("Выбранный профиль LIVE теряет речь. Микрофон не открыт. Выберите авто или более стабильный режим.") from exc
        if not probe["eligible"]:
            raise RuntimeError(f"CPU не успевает: {probe['max_seconds']*1000:.0f} мс; бюджет {probe['limit_seconds']*1000:.0f} мс. Выберите авто или более стабильный режим. Микрофон не открыт.")
    if cancel():return {"hops":0,"max_compute_seconds":0.}
    level=OutputLevel(gain) if output_level is None else output_level
    if not isinstance(level,OutputLevel):raise ValueError("Invalid output control")
    buffers=AudioBuffers(channels,config,level,low_latency=low_latency)
    def convert_live(x,i):
        nonlocal stage_latest
        amount=strength if strength_control is None else strength_control.advance()
        converted,model_stats=model.convert(x,reference,seed=i,strength=amount,match_volume=match_volume)
        stage_latest=_model_stage_metrics(model_stats)
        return converted
    stitch=Stitcher(convert_live,config)
    watchdog=SpeechWatchdog(config)
    stage_latest={}
    last_transport_ms=0.
    compute_history=deque(maxlen=50)
    misses_margin=0;misses_hop=0
    def callback(indata,outdata,frames,timing,status):
        if not _exchange_live_block(buffers,indata,outdata,frames,status,cancel):
            raise sd.CallbackAbort
    # Worker holds at most one window plus a capture block. No unbounded queue.
    assembler=CaptureAssembler(config);max_compute=0.
    if progress:progress({"phase":"buffering","hops":0,"profile_ms":config.hop_ms})
    if cancel():return {"hops":0,"max_compute_seconds":0.}
    # Profile preflight can take seconds. Revalidate the selected snapshots
    # after it, immediately before PortAudio receives device indices.
    if pre_open_check is not None:pre_open_check()
    if cancel():return {"hops":0,"max_compute_seconds":0.}
    with sd.RawStream(device=(input_id,output_id),channels=(1,channels),
                      dtype="int16",samplerate=DEVICE_RATE,blocksize=BLOCK,
                      latency=("low" if low_latency else "high"),callback=callback) as stream:
        try:
            while not cancel():
                if buffers.error:raise RuntimeError(buffers.error)
                if not stream.active:raise RuntimeError("Audio stream stopped")
                try:pcm=buffers.input.get(timeout=.1)
                except queue.Empty:continue
                if cancel():break
                begin=time.perf_counter()
                source=assembler.push(pcm)
                if source is None:continue
                # The silence gate may skip convert_live; never reuse the previous hop's timings.
                stage_latest={}
                out=stitch.push(source)
                watchdog.observe(source,out)
                if cancel():break
                if buffers.error:raise RuntimeError(buffers.error)
                buffers.publish(out,1.)
                # Include output resampling, PCM conversion and queue publication.
                compute=time.perf_counter()-begin
                compute_ms=compute*1000
                model_ms=stage_latest.get("model_ms",0.)
                last_transport_ms=round(max(0.,compute_ms-model_ms),1)
                max_compute=max(max_compute,compute)
                compute_history.append(compute_ms)
                misses_margin+=compute_ms>config.hop_ms*.8
                misses_hop+=compute_ms>config.hop_ms
                if cancel():break
                if progress:
                    stages={**stage_latest,"transport_ms":last_transport_ms}
                    progress({"phase":"playing" if buffers.started else "buffering","hops":stitch.count,
                              "compute_ms":compute_ms,"budget_ms":config.hop_ms,
                              "p95_compute_ms":round(float(np.percentile(compute_history,95)),1),
                              "misses_margin":misses_margin,"misses_hop":misses_hop,
                              "timing_samples":len(compute_history),"stages_ms":stages,
                              "queued_input_ms":buffers.input.qsize()*20,"software_delay_ms":buffers.software_delay_ms,
                              "played_seconds":buffers.played_blocks*.02})
        finally:
            # Never drain buffered transformed speech after Stop/error.
            stream.abort()
    return {"hops":stitch.count,"max_compute_seconds":max_compute,"hop_ms":config.hop_ms,
            "p95_compute_ms":round(float(np.percentile(compute_history,95)),1) if compute_history else None,
            "misses_margin":misses_margin,"misses_hop":misses_hop,"timing_samples":len(compute_history),
            "last_stage_ms":{**stage_latest,"transport_ms":last_transport_ms}}
