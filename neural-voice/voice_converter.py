"""Bounded local audio-to-audio voice conversion with OpenVoice V2 ONNX.
No remote inference, no downloaded Python code, no pickle, no custom ONNX ops.
Model contract: Moonbox int8 export of MyShell OpenVoice V2.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import wave
import numpy as np
from scipy.signal import resample_poly
from scipy.fft import rfft,irfft
import onnxruntime as ort
from math import gcd
from level import match_level
from speech_conditioning import condition_speech,match_active
from reference_quality import trim_reference_edges
from speech_detail import mix_detail
from reference_pool import REFERENCE_MODES,robust_embedding

RATE=22050
HOP=256
FFT=1024
_HANN=(.5-.5*np.cos(2*np.pi*np.arange(FFT)/FFT)).astype(np.float32)
_HANN.setflags(write=False)
MAX_SECONDS=20
MODELS={"ref_encoder.onnx":"2e8b8b34c880b6f5759b31e7a8ee4ac0a5eeeca2362ec5d1270c10793703ad02","converter.onnx":"17c254cb33ca437f192d80e3bdc9cfdde39620aeb995a472345352e393955b64"}

def verify_model(path,prefix):
    path=Path(path)
    if not path.is_file() or path.stat().st_size>100_000_000:raise ValueError("Missing or oversized model: "+path.name)
    digest=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):digest.update(chunk)
    value=digest.hexdigest()
    if value!=prefix:raise ValueError("Model checksum mismatch: "+path.name)
    return value

def read_wav(path,max_seconds=MAX_SECONDS):
    if max_seconds not in (MAX_SECONDS,120):raise ValueError('Invalid WAV duration limit')
    with wave.open(str(path),"rb") as f:
        sr=f.getframerate();n=f.getnframes();ch=f.getnchannels()
        if f.getsampwidth()!=2 or ch not in (1,2) or not 8000<=sr<=96000 or not sr<=n<=sr*max_seconds or n*ch*2>32*1024*1024:
            raise ValueError(f"WAV PCM16 mono/stereo, 1–{max_seconds} seconds, 8–96 kHz, max 32 MiB required")
        data=f.readframes(n)
        if len(data)!=n*ch*2:raise ValueError("Truncated WAV")
    # PCM16 values and their two-channel sums are exact in float32.
    # Avoid a full stereo float32 temporary and a redundant mono copy.
    samples=np.frombuffer(data,dtype="<i2").reshape(n,ch)
    if ch==1:x=samples[:,0].astype(np.float32)
    else:
        x=np.add(samples[:,0],samples[:,1],dtype=np.float32)
        x*=.5
    x*=1/32768
    if sr!=RATE:
        d=gcd(sr,RATE);x=resample_poly(x,RATE//d,sr//d).astype(np.float32)
    if not np.isfinite(x).all() or np.sqrt(np.mean(x*x))<0.003:raise ValueError("Audio too quiet, silent or invalid")
    return x

def spectrogram(x):
    x=np.asarray(x,dtype=np.float32)
    if x.ndim!=1 or not (len(x)==RATE*600//1000 or RATE<=len(x)<=RATE*MAX_SECONDS+1) or not np.isfinite(x).all():
        raise ValueError("Invalid signal")
    padded=np.pad(x,(384,384),mode="reflect")
    frames=np.lib.stride_tricks.sliding_window_view(padded,FFT)[::HOP]
    # scipy.fft keeps float32 -> complex64; avoid a double-precision
    # temporary and reuse the immutable analysis window.
    z=rfft(frames*_HANN,axis=-1,workers=1)
    power=z.real*z.real+z.imag*z.imag
    power+=np.float32(1e-6)
    np.sqrt(power,out=power)
    return power

class SilentConvertedVoice(ValueError):
    """Model returned a valid but effectively silent waveform."""


class VoiceConverter:
    def __init__(self,model_dir,threads=None):
        if threads is not None and (type(threads)!=int or not 1<=threads<=8):raise ValueError('CPU threads must be 1–8')
        self.threads=min(4,os.cpu_count() or 1) if threads is None else threads
        root=Path(model_dir)
        self.hashes={k:verify_model(root/k,v) for k,v in MODELS.items()}
        self.reference_mode="whole"
        self.speech_mode=False
        self._reference_key=None
        self._reference_embedding=None
        self._reference_diagnostics=None
        options=ort.SessionOptions()
        options.intra_op_num_threads=self.threads
        options.inter_op_num_threads=1
        self.ref=ort.InferenceSession(str(root/"ref_encoder.onnx"),sess_options=options,providers=["CPUExecutionProvider"])
        self.vc=ort.InferenceSession(str(root/"converter.onnx"),sess_options=options,providers=["CPUExecutionProvider"])
        if {v.name for v in self.ref.get_inputs()}!={"spec"} or {v.name for v in self.vc.get_inputs()}!={"spec","noise","src_se","tgt_se"}:
            raise ValueError("Unsupported ONNX input contract")
    def embed(self,spec):
        se=self.ref.run(None,{"spec":spec[None,:,:]})[0]
        if se.size!=256 or not np.isfinite(se).all():raise ValueError("Invalid embedding")
        return np.asarray(se,dtype=np.float32).reshape(1,256,1)
    def reference_embedding(self,reference):
        ref=np.asarray(reference,dtype=np.float32)
        # Cache only the embedding and exact audio digest in RAM. No voice
        # samples or embeddings are persisted or sent to external services.
        mode=self.reference_mode
        if mode not in REFERENCE_MODES:raise ValueError("Invalid reference mode")
        if ref.ndim!=1 or not RATE<=len(ref)<=RATE*MAX_SECONDS+1 or not np.isfinite(ref).all():raise ValueError("Invalid reference")
        if mode=="pooled" and len(ref)<15*RATE:raise ValueError("Для усреднения нужен эталон 15–20 с после обрезки тишины")
        key=(mode,self.speech_mode,hashlib.sha256(ref.tobytes()).digest())
        if key==self._reference_key and self._reference_embedding is not None:
            return self._reference_embedding,True
        diagnostics=None
        if mode=="robust":
            def encode_segment(segment):
                if self.speech_mode:segment,_=condition_speech(segment,RATE)
                return self.embed(spectrogram(segment))
            tgt,diagnostics=robust_embedding(ref,encode_segment,RATE)
        elif mode=="pooled":
            if self.speech_mode:ref,_=condition_speech(ref,RATE)
            parts=np.array_split(ref,3)
            if any(float(np.sqrt(np.mean(p*p)))<.003 for p in parts):raise ValueError("Один из фрагментов слишком тихий")
            tgt=np.mean(np.stack([self.embed(spectrogram(p)) for p in parts]),axis=0,dtype=np.float32)
        else:
            if self.speech_mode:ref,_=condition_speech(ref,RATE)
            tgt=self.embed(spectrogram(ref))
        self._reference_key=key;self._reference_embedding=tgt;self._reference_diagnostics=diagnostics
        return tgt,False
    def convert(self,source,reference,seed=0,strength=1.0,match_volume=False,*,noise_scale=1.0):
        # Diagnostic control only. Normal conversion retains exactly the old noise.
        if type(noise_scale) not in (int,float) or not np.isfinite(noise_scale) or not 0<=noise_scale<=1:
            raise ValueError("Decoder noise scale must be 0..1")
        if not isinstance(strength,(int,float)) or not np.isfinite(strength) or not 0<=strength<=1:
            raise ValueError("Strength must be 0..1")
        start=time.perf_counter()
        model_source,input_gain=condition_speech(source,RATE) if self.speech_mode and strength>0 else (source,1.)
        s=spectrogram(model_source)
        after_spec=time.perf_counter()
        src=self.embed(s);tgt,cache_hit=self.reference_embedding(reference)
        after_embed=time.perf_counter()
        similarity=float(np.sum(src*tgt)/max(1e-9,np.linalg.norm(src)*np.linalg.norm(tgt)))
        stats={"seconds":len(source)/RATE,"source_reference_cosine":similarity,"model_sha256":self.hashes,
               "strength":strength,"reference_mode":self.reference_mode,"reference_cache_hit":cache_hit,"cpu_threads":self.threads,
               "spectrogram_seconds":after_spec-start,"embedding_seconds":after_embed-after_spec}
        if self.reference_mode=="robust" and getattr(self,"_reference_diagnostics",None) is not None:
            stats["reference_diagnostics"]=dict(self._reference_diagnostics)
        if strength==0:
            stats["inference_seconds"]=time.perf_counter()-start
            return np.asarray(source,dtype=np.float32).copy(),stats
        # Interpolate conditioning in embedding space, not two misaligned
        # waveforms. The midpoint is experimental, not a calibrated identity score.
        conditioned=np.asarray(src+(tgt-src)*strength,dtype=np.float32) if strength!=1 else tgt
        # Standard normal sampling input; the exported converter applies tau internally.
        noise=np.random.default_rng(seed).standard_normal((1,192,len(s)),dtype=np.float32)
        if noise_scale!=1.:noise*=np.float32(noise_scale)
        stats["noise_scale"]=float(noise_scale)
        before_decoder=time.perf_counter()
        wav=self.vc.run(None,{"spec":np.ascontiguousarray(s.T[None,:,:]),"noise":noise,"src_se":src,"tgt_se":conditioned})[0]
        stats["decoder_seconds"]=time.perf_counter()-before_decoder
        if wav.shape!=(1,1,HOP*len(s)) or not np.isfinite(wav).all():raise ValueError("Invalid model output")
        wav=wav.reshape(-1)
        if np.sqrt(np.mean(wav*wav))<.001:raise SilentConvertedVoice("Silent converted voice")
        if len(wav)<len(source):wav=np.pad(wav,(0,len(source)-len(wav)))
        wav=wav[:len(source)]
        # Avoid hard clipping without boosting quiet recordings.
        peak=float(np.max(np.abs(wav)))
        wav=wav*min(1.,.98/max(peak,1e-9))
        if self.speech_mode:
            wav=wav/np.float32(input_gain)
            peak=float(np.max(np.abs(wav)))
            wav*=min(1.,.98/max(peak,1e-9))
            if match_volume:wav,stats["level_gain_db"]=match_active(source,wav,RATE)
        elif match_volume:
            wav,stats["level_gain_db"]=match_level(source,wav)
        stats["speech_mode"]=self.speech_mode
        stats["input_gain_db"]=float(20*np.log10(input_gain))
        stats["inference_seconds"]=time.perf_counter()-start
        return wav,stats

def validate_wet_mix(value):
    if type(value) not in (int,float) or not np.isfinite(value) or not 0<=value<=1:
        raise ValueError("Wet mix must be 0..1")
    return float(value)

def mix_rendered(source,converted,wet_mix=1.):
    """Experimental dry/wet blend for recordings only, no identity claim.
    Both signals share the same sample rate and length; phase is not aligned."""
    mix=validate_wet_mix(wet_mix)
    x=np.asarray(source,dtype=np.float32);y=np.asarray(converted,dtype=np.float32)
    if x.ndim!=1 or x.shape!=y.shape or not len(x) or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Invalid dry/wet signals")
    if mix==1:return y.copy()
    if mix==0:return x.copy()
    z=x*np.float32(1-mix)+y*np.float32(mix)
    peak=float(np.max(np.abs(z)))
    if peak>.98:z*=np.float32(.98/peak)
    return z

def mix_rendered_spectral(source,converted,wet_mix=.5):
    """Experimental source-phase / blended-magnitude mix, for WAV only.

    Frames are processed in bounded batches to cap spectral intermediates;
    input, padded audio and overlap buffers still scale with WAV duration.
    This does not align phonemes or claim voice identity.
    """
    mix=validate_wet_mix(wet_mix)
    x=np.asarray(source,dtype=np.float32);y=np.asarray(converted,dtype=np.float32)
    if x.ndim!=1 or x.shape!=y.shape or len(x)<2 or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Invalid spectral dry/wet signals")
    if mix==0:return x.copy()
    if mix==1:return y.copy()
    pad=FFT//2
    xp=np.pad(x,(pad,pad),mode="reflect")
    yp=np.pad(y,(pad,pad),mode="reflect")
    xframes=np.lib.stride_tricks.sliding_window_view(xp,FFT)
    yframes=np.lib.stride_tricks.sliding_window_view(yp,FFT)
    count=(len(xp)-FFT)//HOP+1
    output=np.zeros_like(xp);weight=np.zeros_like(xp)
    window_power=_HANN*_HANN
    # At most ~6 seconds of spectral intermediates, even for 120-second WAVs.
    batch_frames=512
    for first in range(0,count,batch_frames):
        last=min(count,first+batch_frames)
        start=first*HOP;stop=last*HOP
        X=rfft(xframes[start:stop:HOP]*_HANN,axis=-1,workers=1)
        Y=rfft(yframes[start:stop:HOP]*_HANN,axis=-1,workers=1)
        ax=np.abs(X);ay=np.abs(Y)
        phase=np.ones_like(X)
        np.divide(X,ax,out=phase,where=ax>1e-8)
        fallback=(ax<=1e-8)&(ay>1e-8)
        np.divide(Y,ay,out=phase,where=fallback)
        magnitude=ax*np.float32(1.-mix)+ay*np.float32(mix)
        frames=irfft(magnitude*phase,n=FFT,axis=-1,workers=1).astype(np.float32)
        for offset,frame in enumerate(frames):
            pos=(first+offset)*HOP
            output[pos:pos+FFT]+=frame*_HANN
            weight[pos:pos+FFT]+=window_power
    region=slice(pad,pad+len(x))
    if np.any(weight[region]<1e-6):raise ValueError("Incomplete spectral overlap-add")
    z=output[region]/weight[region]
    if not np.isfinite(z).all():raise ValueError("Invalid spectral blend")
    peak=float(np.max(np.abs(z)))
    if peak>.98:z*=np.float32(.98/peak)
    return z.astype(np.float32)


MIX_METHODS=("waveform","source_phase_spectral","speech_detail_hybrid")


def validate_mix_method(value):
    if value not in MIX_METHODS:
        raise ValueError("Invalid WAV mix method")
    return value


def mix_rendered_by_method(source,converted,wet_mix=1.,mix_method="waveform"):
    method=validate_mix_method(mix_method)
    if method=="source_phase_spectral":
        return mix_rendered_spectral(source,converted,wet_mix)
    if method=="speech_detail_hybrid":
        return mix_detail(source,converted,wet_mix)
    return mix_rendered(source,converted,wet_mix)


def write_wav(path,x,max_seconds=MAX_SECONDS):
    if max_seconds not in (MAX_SECONDS,120):raise ValueError('Invalid WAV duration limit')
    x=np.asarray(x,dtype=np.float32)
    if x.ndim!=1 or not 1<=len(x)<=RATE*max_seconds+1 or not np.isfinite(x).all():raise ValueError("Invalid output audio")
    path=Path(path)
    if path.suffix.lower()!=".wav":raise ValueError("Choose .wav output")
    if not path.parent.is_dir():raise ValueError("Output directory missing")
    fd,tmp=tempfile.mkstemp(prefix=".vox-",suffix=".wav",dir=path.parent);os.close(fd)
    try:
        pcm=np.rint(np.clip(x,-1,1)*32767).astype("<i2")
        with wave.open(tmp,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(RATE);w.writeframes(pcm.tobytes())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def run(source,reference,output,model_dir,seed=0,model=None,cancel=None,strength=1.0,match_volume=False,trim_reference=False,wet_mix=1.,mix_method="waveform"):
    wet_mix=validate_wet_mix(wet_mix);mix_method=validate_mix_method(mix_method)
    out=Path(output).resolve()
    if out in (Path(source).resolve(),Path(reference).resolve()):raise ValueError("Output must not overwrite original or reference")
    if cancel is not None and cancel():raise InterruptedError("Cancelled")
    x=read_wav(source);ref=read_wav(reference)
    trim_stats=None
    if trim_reference:ref,trim_stats=trim_reference_edges(ref,RATE)
    if cancel is not None and cancel():raise InterruptedError("Cancelled")
    if model is None:model=VoiceConverter(model_dir)
    if cancel is not None and cancel():raise InterruptedError("Cancelled")
    result,stats=model.convert(x,ref,seed,strength,match_volume)
    if cancel is not None and cancel():raise InterruptedError("Cancelled")
    if wet_mix!=1:result=mix_rendered_by_method(x,result,wet_mix,mix_method)
    stats['wet_mix']=wet_mix;stats['mix_method']=mix_method
    if cancel is not None and cancel():raise InterruptedError("Cancelled")
    write_wav(out,result)
    if trim_stats is not None:stats['reference_trim']=trim_stats
    return stats

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="VoxForge local OpenVoice V2 Studio")
    parser.add_argument("source");parser.add_argument("reference");parser.add_argument("output")
    parser.add_argument("--models",required=True);parser.add_argument("--seed",type=int,default=0)
    parser.add_argument("--strength",type=float,default=1.0)
    parser.add_argument("--match-volume",action="store_true")
    parser.add_argument("--trim-reference",action="store_true")
    parser.add_argument("--wet-mix",type=float,default=1.,help="Experimental offline dry/wet proportion")
    parser.add_argument("--mix-method",choices=MIX_METHODS,default="waveform")
    args=parser.parse_args()
    print(json.dumps(run(args.source,args.reference,args.output,args.models,args.seed,strength=args.strength,match_volume=args.match_volume,trim_reference=args.trim_reference,wet_mix=args.wet_mix,mix_method=args.mix_method),indent=2))
