"""Actual ONNX LIVE profile QA using the same CPU calibration and admission path as Studio."""
import argparse
import gc
import json
import os
import time
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from voice_converter import VoiceConverter,read_wav,write_wav,spectrogram,RATE
from cpu_calibration import calibrate
from buffer_replay import replay_startup, replay_callback
from streaming import (
    Stitcher,STABLE,FAST,RAPID,SHORT,CONTEXT_RAPID,LiveStrength,
    preflight_model_profile,auto_profile,SilentActiveOutput,
    AudioBuffers,OutputLevel,_decode_capture,_LIVE_FILTER,has_active_frame,peak_frame_power,
)


def auto_transport_soak(model, x, ref, config, seconds=30):
    """Measure selected profile's actual model + PCM transport, not hardware latency."""
    count = (seconds * 1000 + config.hop_ms - 1) // config.hop_ms
    source = np.resize(x, count * config.hop + config.overlap).astype(np.float32)
    captured = resample_poly(source, 320, 147, window=_LIVE_FILTER)
    pcm = np.clip(np.rint(captured * 32768), -32768, 32767).astype("<i2")
    pcm = np.pad(pcm, (config.device_context, 0))
    control = LiveStrength(.45)
    model_calls = 0

    def convert(window, seed):
        nonlocal model_calls
        model_calls += 1
        return model.convert(window, ref, seed=seed, strength=control.advance(),
                             match_volume=True)[0]

    stitch = Stitcher(convert, config)
    buffers = AudioBuffers(2, config, OutputLevel())
    times = []
    payloads = []
    active_hops = lost_active_hops = consecutive_lost = longest_loss = 0
    for i in range(count):
        control.set((.45, .65, .8, 1.)[min(3, 4 * i // count)])
        start = i * config.device_hop
        raw = pcm[start:start + config.device_window].tobytes()
        before = time.perf_counter()
        window = _decode_capture(raw, config)
        emitted = stitch.push(window)
        buffers.publish(emitted, 1.)
        elapsed = (time.perf_counter() - before) * 1000
        # Drain immediately: this is compute/transport QA, not device scheduling.
        output = buffers.output.get_nowait()
        payloads.append(output)
        assert len(output) == config.device_hop * 4
        stereo = np.frombuffer(output, dtype="<i2").reshape(-1, 2)
        assert np.array_equal(stereo[:, 0], stereo[:, 1])
        times.append(elapsed)
        active = has_active_frame(window[config.context:config.context + config.hop])
        if active:
            active_hops += 1
        lost = active and peak_frame_power(emitted) < .0001 ** 2
        if lost:
            lost_active_hops += 1
            consecutive_lost += 1
            longest_loss = max(longest_loss, consecutive_lost)
        else:
            consecutive_lost = 0
    assert len(times) == count and model_calls > 0 and active_hops > 0
    assert np.isfinite(times).all() and min(times) >= 0
    return {
        "audio_seconds": count * config.hop_ms / 1000,
        "hops": count, "actual_model_calls": model_calls,
        "active_hops": active_hops, "lost_active_hops": lost_active_hops,
        "longest_consecutive_loss": longest_loss,
        "watchdog_would_stop": longest_loss >= 3,
        "p95_compute_ms": float(np.percentile(times, 95)),
        "max_compute_ms": max(times),
        "misses_margin": sum(t > config.hop_ms * .8 for t in times),
        "misses_hop": sum(t > config.hop_ms for t in times),
        "nominal_startup_buffer_ms": 2 * config.hop_ms + config.overlap_ms,
        "actual_callback_replay": {
            name: {
                policy: replay_callback(trace, payloads, config, 2,
                                        low_latency=policy == "guarded")
                for policy in ("default", "guarded")
            }
            for name, trace in (
                ("measured", times),
                ("synthetic_periodic_80ms_spike",
                 [t + (80 if i % 10 == 5 else 0) for i, t in enumerate(times)]),
                ("synthetic_periodic_200ms_spike",
                 [t + (200 if i % 10 == 5 else 0) for i, t in enumerate(times)]),
            )
        },
        "buffer_policy_replay": {
            name: {
                f"{n}_hop_guard_{guard}ms": replay_startup(
                    trace, config.hop_ms, config.overlap_ms, n, guard)
                for n, guard in ((1, 0), (1, 40), (1, 80), (1, 160), (2, 0))
            }
            for name, trace in (
                ("measured", times),
                ("synthetic_periodic_80ms_spike",
                 [t + (80 if i % 10 == 5 else 0) for i, t in enumerate(times)]),
            )
        },
        "note": "Synthetic repeated source; stereo PCM capture decode, stitch and publication; no audio callback scheduling, physical I/O or subjective speech assessment.",
    }


def main():
    p=argparse.ArgumentParser()
    for k in ("models","source","reference","output","report"):
        p.add_argument("--"+k,required=True)
    a=p.parse_args()
    x=read_wav(a.source)
    ref=read_wav(a.reference)

    # Match Studio's Auto CPU candidates and settings (45% strength, RMS
    # matching on). The previous QA used VoiceConverter's 4-thread default,
    # which bypassed the application's calibration path and overstated risk.
    logical=os.cpu_count() or 1
    default_threads=min(4,logical)
    candidates=sorted({1,min(2,logical),default_threads})
    calibration=calibrate(
        lambda n:VoiceConverter(a.models,threads=n),
        ref,candidates,lambda:False,strength=.45,match_volume=True,
    )
    threads=calibration["threads"]
    model=VoiceConverter(a.models,threads=threads)
    model.reference_embedding(ref)

    # Run the same preflight as live_session: selected strength AND 100%
    # because the Studio slider can move during a call, plus PCM transport.
    # Stereo is used as the conservative output path.
    configs=(
        ("stable",STABLE),("fast",FAST),("rapid",RAPID),
        ("short600",SHORT),("context-rapid",CONTEXT_RAPID),
    )
    admission={}
    for name,config in configs:
        try:
            result=preflight_model_profile(
                model,ref,config,.45,True,True,
                transport_channels=2,
            )
            admission[name]=result
        except SilentActiveOutput as exc:
            admission[name]={"silent":True,"error":str(exc)}
    by_config={config:admission[name] for name,config in configs}

    def cached_probe(config):
        result=by_config[config]
        if result.get("silent"):
            raise SilentActiveOutput(result["error"])
        return result

    auto_selected=None
    auto_error=None
    try:
        auto_selected=auto_profile(cached_probe)
        auto_selected_name=next(name for name,config in configs if config==auto_selected)
    except RuntimeError as exc:
        auto_selected_name=None
        auto_error=str(exc)

    reports=[]
    for name,c in configs:
        count=round(8*RATE/c.hop)
        src=np.tile(x,5)[:c.hop*count+c.overlap]
        padded=np.pad(src,(c.context,0))
        def convert(v,i):
            return model.convert(v,ref,seed=i,strength=.45,match_volume=True)[0]
        stitch=Stitcher(convert,c)
        times=[]
        pieces=[]
        for i in range(count):
            t=time.perf_counter()
            z=stitch.push(padded[i*c.hop:i*c.hop+c.window])
            times.append(time.perf_counter()-t)
            pieces.append(z)
        wet=np.concatenate(pieces)
        assert wet.shape==(c.hop*count,) and np.isfinite(wet).all() and np.max(np.abs(wet))<=.981
        assert float(np.sqrt(np.mean((wet-src[:len(wet)])**2)))>.001
        out=Path(a.output) if name=="stable" else Path(a.output).with_name("streaming-"+name+".wav")
        write_wav(out,wet)
        target=model.embed(spectrogram(ref))
        converted=model.embed(spectrogram(wet))
        similarity=float(np.sum(target*converted)/max(1e-9,np.linalg.norm(target)*np.linalg.norm(converted)))
        seams=[float(abs(wet[i*c.hop]-wet[i*c.hop-1])) for i in range(1,count)]
        reports.append({
            "profile":name,"hops":count,"window_seconds":c.window/RATE,
            "hop_seconds":c.hop/RATE,"overlap_seconds":c.overlap/RATE,
            "context_seconds":c.context/RATE,
            "startup_buffer_seconds":(2*c.hop+c.overlap)/RATE,
            "offline_stitch_p95_seconds":float(np.percentile(times,95)),
            "offline_stitch_max_seconds":max(times),
            "offline_stitch_under_20_percent_margin":max(times)<=c.hop/RATE*.8,
            "studio_preflight":admission[name],
            "target_cosine":similarity,
            "max_boundary_jump":max(seams),
        })

    # Sustained 60-second Stable soak at the Studio-calibrated thread count.
    c=STABLE
    count=60
    source=np.resize(x,c.hop*count+c.overlap).astype(np.float32)
    padded=np.pad(source,(c.context,0))
    control=LiveStrength(.45)
    amounts=[]
    def render_stable(v,i):
        amount=control.advance()
        amounts.append(amount)
        return model.convert(v,ref,seed=i,strength=amount,match_volume=True)[0]
    stitch=Stitcher(render_stable,c)
    stable_times=[]
    stable_silent=0
    for i in range(count):
        if i%15==0:
            control.set((.45,.65,.8,1.)[(i//15)%4])
        t=time.perf_counter()
        z=stitch.push(padded[i*c.hop:i*c.hop+c.window])
        stable_times.append(time.perf_counter()-t)
        assert z.shape==(c.hop,) and np.isfinite(z).all() and np.max(np.abs(z))<=.981
        if not np.any(z):
            stable_silent+=1
    stable_soak={
        "audio_seconds":count*c.hop/RATE,"hops":count,
        "p95_compute_ms":float(np.percentile(stable_times,95))*1000,
        "p99_compute_ms":float(np.percentile(stable_times,99))*1000,
        "max_compute_ms":max(stable_times)*1000,
        "misses_800ms":sum(t>.8 for t in stable_times),
        "misses_1000ms":sum(t>1. for t in stable_times),
        "zero_output_hops":stable_silent,
        "strength_min":min(amounts),"strength_max":max(amounts),
    }

    # Keep SHORT600 as a negative control; it is deliberately not auto-selected.
    c=SHORT
    count=200
    source=np.resize(x,c.hop*count+c.overlap).astype(np.float32)
    padded=np.pad(source,(c.context,0))
    control=LiveStrength(.45)
    amounts=[]
    def render_short(v,i):
        amount=control.advance()
        amounts.append(amount)
        return model.convert(v,ref,seed=i,strength=amount,match_volume=True)[0]
    stitch=Stitcher(render_short,c)
    short_times=[]
    short_peaks=[]
    short_silent=0
    for i in range(count):
        if i%20==0:
            control.set((.45,.65,.8,1.,.5)[(i//20)%5])
        t=time.perf_counter()
        z=stitch.push(padded[i*c.hop:i*c.hop+c.window])
        short_times.append(time.perf_counter()-t)
        assert z.shape==(c.hop,) and np.isfinite(z).all() and np.max(np.abs(z))<=.981
        short_peaks.append(float(np.max(np.abs(z))))
        if not np.any(z):
            short_silent+=1
    short_soak={
        "audio_seconds":count*c.hop/RATE,"hops":count,
        "actual_model_calls":len(amounts),
        "p95_compute_ms":float(np.percentile(short_times,95))*1000,
        "p99_compute_ms":float(np.percentile(short_times,99))*1000,
        "max_compute_ms":max(short_times)*1000,
        "misses_240ms":sum(t>.24 for t in short_times),
        "misses_300ms":sum(t>.3 for t in short_times),
        "peak":max(short_peaks),"zero_output_hops":short_silent,
        "strength_min":min(amounts),"strength_max":max(amounts),
    }
    selected_soak = (auto_transport_soak(model, x, ref, auto_selected)
                     if auto_selected is not None else None)
    report={
        "auto_selected_transport_soak": selected_soak,
        "cpu_calibration":{"logical_cpus":logical,"candidates":candidates,
                           "selected_threads":threads,"measurements":calibration["profiles"]},
        "auto_profile":{"selected":auto_selected_name,"error":auto_error},
        "sustained_stable":stable_soak,
        "sustained_short600":short_soak,
        "profiles":reports,
        "note":"Uses Studio's actual CPU calibration and preflight, including output PCM transport, selected strength plus 100% slider ceiling. Offline stitch/soak timings still exclude physical microphone, driver, DAC and acoustic latency. CI results are not a guarantee for another PC.",
    }
    Path(a.report).write_text(json.dumps(report,indent=2))
    print("NEURAL STITCH PASS",json.dumps(report))
    del model
    gc.collect()


if __name__=="__main__":
    main()
