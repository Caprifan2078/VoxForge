"""Paired independent Russian intelligibility QA on human speech.
FLEURS ru_ru/test, CC BY 4.0, pinned source bytes reused from cross-project QA.
Public source clips, synthetic target voices only; no personal audio or model training.
"""
import argparse,hashlib,json,pathlib,subprocess,tempfile,time,urllib.parse,urllib.request
import numpy as np
import pyarrow.parquet as pq
from vosk import Model,SetLogLevel
from quality_eval import norm,edit,recognize,acoustic
from voice_converter import VoiceConverter,SilentConvertedVoice,read_wav,RATE,spectrogram,mix_rendered,mix_rendered_spectral
from streaming import Stitcher,SpeechWatchdog,FAST,STABLE,peak_frame_power

# Disjoint exploratory validation subset: never reuse the initial rows used
# to select the clarity strength. No dry waveform in this experiment.
HELDOUT_START=64
HELDOUT_END=256
HELDOUT_PER_GENDER=4
HELDOUT_GENDERS=("0","1")
CLARITY_STRENGTHS=(.25,.35,.45,.55,.65,1.)
LOW_STRENGTHS=(.05,.10,.15,.20)
CANDIDATE_REFERENCE_KEYS=("low_f","mage")

REVISION = "8d6448449ef85cacf10301f85c215be519e08061"
URL = f"https://huggingface.co/datasets/google/fleurs/resolve/{REVISION}/ru_ru/test-00000-of-00001.parquet"
LIMIT = 600_000_000
# Exact bytes observed in QA186 and independently pinned/decoded in Remix Player run 47185257237.
# This is an observed reproducibility pin, not a verified publisher LFS digest.
EXPECTED_SIZE = 564710562
EXPECTED_SHA256 = "1e5bbee150c05a219c6c318e95d765886d34b4d179e8ab06dbecdb2791ac9a5d"

def allowed(value):
    u = urllib.parse.urlparse(value)
    return u.scheme == "https" and (u.hostname in ("huggingface.co", "hf.co") or (u.hostname or "").endswith((".huggingface.co", ".hf.co")))

def download(destination):
    digest = hashlib.sha256()
    count = 0
    with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "VoxForge-HumanQA/1"}), timeout=90) as response:
        if not allowed(response.geturl()):
            raise ValueError("Unexpected redirect host")
        with destination.open("wb") as out:
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                count += len(block)
                if count > LIMIT:
                    raise ValueError("Parquet exceeds size bound")
                digest.update(block)
                out.write(block)
    if count != EXPECTED_SIZE:
        raise ValueError(f"Unexpected Parquet size: {count}")
    actual = digest.hexdigest()
    if actual != EXPECTED_SHA256:
        raise ValueError(f"Parquet checksum mismatch: {actual}")
    return actual

def select_rows(source):
    seen = set()
    index = 0
    for batch in pq.ParquetFile(source).iter_batches(batch_size=8, columns=["id", "audio", "transcription", "gender"]):
        for row in batch.to_pylist():
            current = index
            index += 1
            text = row["transcription"].strip()
            raw = row["audio"]["bytes"]
            if row["id"] in seen or not 5 <= len(text.split()) <= 35 or not raw or len(raw)>8_000_000:
                continue
            seen.add(row["id"])
            yield current, row, text, raw


def cosine(a,b):
    a=np.asarray(a,dtype=np.float32).reshape(-1)
    b=np.asarray(b,dtype=np.float32).reshape(-1)
    denom=float(np.linalg.norm(a)*np.linalg.norm(b))
    return float(np.dot(a,b)/denom) if denom>1e-12 else None

def diagnose_silent_window(converter,window,ref,strength,index,config):
    """Offline counterfactuals only; never feed retries into production audio."""
    active=window[config.context:config.context+config.hop]
    report={"hop":index,"input_peak":float(np.max(np.abs(window))),
            "input_rms":float(np.sqrt(np.mean(window.astype(np.float64)**2))),
            "emitted_input_peak_frame_rms":float(np.sqrt(peak_frame_power(active))),
            "lookahead_peak_frame_rms":float(np.sqrt(peak_frame_power(window[-config.overlap:]))),
            "attempts":[]}
    boost=max(1.,min(4.,.95/max(report["input_peak"],1e-9)))
    for label,seed,gain in (("alternate_seed",index+100000,1.),("bounded_gain",index,boost)):
        start=time.perf_counter()
        try:
            z,_=converter.convert(window*np.float32(gain),ref,seed=seed,strength=strength,match_volume=True)
            z=np.asarray(z,dtype=np.float32)
            if z.shape!=window.shape or not np.isfinite(z).all() or np.max(np.abs(z))>1.001:
                raise ValueError("Invalid diagnostic model output")
            power=peak_frame_power(z[config.context:config.context+config.hop]/np.float32(gain))
            usable=power>=.0001**2
            detail={"usable_emitted_energy":usable,"output_peak_frame_rms":float(np.sqrt(power))}
        except SilentConvertedVoice:
            detail={"usable_emitted_energy":False,"output_peak_frame_rms":0.}
        report["attempts"].append({"kind":label,"gain":gain,"seed":seed,
                                   "compute_ms":(time.perf_counter()-start)*1000,**detail})
    return report

def render_streaming(converter,x,ref,strength,config=FAST):
    """Same model windows and crossfade as LIVE, without driver or dry audio."""
    c=config
    count=(len(x)+c.hop-1)//c.hop
    padded=np.pad(x,(c.context,count*c.hop-len(x)+c.overlap))
    converter.reference_embedding(ref)
    silent_model_hops=[]
    def diagnostic_convert(v,i):
        try:return converter.convert(v,ref,seed=i,strength=strength,match_volume=True)[0]
        except SilentConvertedVoice:
            # Only in offline QA: retain position and record a fatal LIVE event.
            # Never substitute source audio or swallow any other model error.
            silent_model_hops.append(i)
            return np.zeros_like(v)
    stitch=Stitcher(diagnostic_convert,c)
    watchdog=SpeechWatchdog(c)
    pieces=[];times=[];lost=0;would_stop=0
    for i in range(count):
        window=padded[i*c.hop:i*c.hop+c.window]
        start=time.perf_counter()
        z=stitch.push(window)
        try:
            watchdog.observe(window,z)
            if watchdog.lost_hops:lost+=1
        except RuntimeError:
            # Offline diagnostic continues to collect comparable WER; actual
            # LIVE would stop and not publish this third lost hop.
            lost+=1;would_stop+=1
            watchdog=SpeechWatchdog(c)
        times.append(time.perf_counter()-start)
        pieces.append(z)
    wet=np.concatenate(pieces)[:len(x)]
    # Run after collecting original timing and output. Retries are never used
    # to improve the reported baseline WER or erase a failed LIVE condition.
    diagnostics=[]
    for i in silent_model_hops:
        item=diagnose_silent_window(converter,padded[i*c.hop:i*c.hop+c.window],ref,strength,i,c)
        item["original_compute_ms"]=times[i]*1000
        for attempt in item["attempts"]:
            attempt["combined_with_original_ms"]=item["original_compute_ms"]+attempt["compute_ms"]
            attempt["within_margin"]=attempt["combined_with_original_ms"]<=c.hop_ms*.8
        diagnostics.append(item)
    return wet,{"inference_seconds":sum(times),"seconds":len(x)/RATE,
                "input_gain_db":None,"hops":count,"lost_hops":lost,
                "would_stop":would_stop,"silent_model_hops":silent_model_hops,
                "live_failed":bool(would_stop or silent_model_hops),"silent_diagnostics":diagnostics,
                "p95_ms":float(np.percentile(times,95))*1000,
                "max_ms":max(times)*1000,
                "misses_margin":sum(t>c.hop_ms*.8/1000 for t in times),
                "misses_hop":sum(t>c.hop_ms/1000 for t in times)}

def check_streaming_diagnostic():
    """Exercise failure bookkeeping for both the stress and auto-selected profiles."""
    class Fake:
        def reference_embedding(self,ref):return None
        def convert(self,v,ref,seed,strength,match_volume):
            if seed in (1,2,3):raise SilentConvertedVoice("Silent converted voice")
            return np.full_like(v,.02),{}
    for config in (FAST,STABLE):
        x=np.full(config.hop*5,.1,dtype=np.float32)
        wet,stats=render_streaming(Fake(),x,x,.25,config)
        assert wet.shape==x.shape and np.isfinite(wet).all()
        assert stats["silent_model_hops"]==[1,2,3] and stats["live_failed"]
        assert len(stats["silent_diagnostics"])==3
        for item in stats["silent_diagnostics"]:
            seed,gain=item["attempts"]
            assert seed["usable_emitted_energy"] and not gain["usable_emitted_energy"]
            assert seed["seed"]==item["hop"]+100000 and gain["gain"]==4.
            assert seed["combined_with_original_ms"]>=seed["compute_ms"]
        assert np.max(np.abs(wet))<=.020001  # Never the .1 dry source.
    class Broken(Fake):
        def convert(self,*args,**kwargs):raise ValueError("Malformed output")
    x=np.full(STABLE.hop*5,.1,dtype=np.float32)
    try:render_streaming(Broken(),x,x,.25,STABLE)
    except ValueError as exc:
        assert str(exc)=="Malformed output"
    else:raise AssertionError("Unexpected model failure was swallowed")
    print("STREAMING DIAGNOSTIC SELFTEST PASS",flush=True)

def paired_conditions(rows, field, **criteria):
    """Require exactly one matching condition per eligible utterance."""
    selected = []
    seen = set()
    for row in rows:
        row_id = row["row"]
        if row_id in seen:
            raise ValueError(f"Duplicate eligible utterance: {row_id}")
        seen.add(row_id)
        matches = [c for c in row.get(field, ())
                   if all(c.get(key) == value for key, value in criteria.items())]
        if len(matches) != 1:
            raise ValueError(f"Expected one {field} match for row {row_id}, "
                             f"got {len(matches)}: {criteria}")
        selected.append(matches[0])
    return selected


def check_paired_conditions():
    """Reject missing/duplicate conditions even when their counts cancel."""
    a = {"target": "warm", "word_errors": 2}
    b = {"target": "warm", "word_errors": 3}
    def select(rows):
        return paired_conditions(rows, "conditions", target="warm")
    assert select([{"row": 1, "conditions": [a]}, {"row": 2, "conditions": [b]}]) == [a, b]
    assert select([]) == []
    for invalid in (
        [{"row": 1, "conditions": []}],
        [{"row": 1, "conditions": [a, a]}],
        [{"row": 1, "conditions": [a, b]}, {"row": 2, "conditions": []}],
        [{"row": 1, "conditions": [a]}, {"row": 1, "conditions": [b]}],
        [{"row": 1}],
    ):
        try:
            select(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid pairing accepted")
    print("PAIRED CONDITIONS SELFTEST PASS", flush=True)


def main():
    check_paired_conditions()
    p=argparse.ArgumentParser()
    p.add_argument("--models",required=True);p.add_argument("--gallery",required=True)
    p.add_argument("--asr",required=True);p.add_argument("--report",required=True)
    p.add_argument("--heldout",action="store_true",help="Disjoint Russian clarity validation with baseline-only row selection")
    p.add_argument("--streaming",action="store_true",help="Paired FAST LIVE-window simulation on the heldout corpus")
    p.add_argument("--streaming-profile",choices=("fast","stable"),default="stable",help="Profile for heldout LIVE-window simulation; stable mirrors the automatic safe fallback")
    p.add_argument("--dry-wet-mix",action="store_true",help="Post-conversion dry/wet WER experiment on the same heldout clips")
    p.add_argument("--low-strength-sweep",action="store_true",help="Test 5–20% conditioned conversion on heldout Russian speech")
    p.add_argument("--candidate-reference-sweep",action="store_true",help="Test low_f and mage references on heldout Russian speech at 25% strength")
    p.add_argument("--decoder-noise-sweep",action="store_true",help="Paired offline half-noise experiment; requires heldout dry/wet baseline")
    a=p.parse_args()
    if a.decoder_noise_sweep and not (a.heldout and a.dry_wet_mix):p.error("--decoder-noise-sweep requires --heldout --dry-wet-mix")
    if a.streaming and not a.heldout:p.error("--streaming requires --heldout")
    if a.dry_wet_mix and not a.heldout:p.error("--dry-wet-mix requires --heldout")
    if a.low_strength_sweep and not a.heldout:p.error("--low-strength-sweep requires --heldout")
    if a.candidate_reference_sweep and not a.heldout:p.error("--candidate-reference-sweep requires --heldout")
    if a.streaming:check_streaming_diagnostic()
    SetLogLevel(-1);asr=Model(a.asr);converter=VoiceConverter(pathlib.Path(a.models))
    references={key:read_wav(pathlib.Path(a.gallery)/(key+"-reference.wav")) for key in ("warm","soft_f")}
    candidate_references={key:read_wav(pathlib.Path(a.gallery)/(key+"-reference.wav")) for key in CANDIDATE_REFERENCE_KEYS} if a.candidate_reference_sweep else {}
    rows=[];groups={};screened=[]
    grid=tuple((v,"conditioned") for v in CLARITY_STRENGTHS) if a.heldout else ((.45,"classic"),(.65,"classic"),(.8,"classic"),(1.,"classic"),(.45,"conditioned"),(.65,"conditioned"),(.8,"conditioned"),(1.,"conditioned"))
    if a.streaming:grid=tuple((v,mode) for v in (.25,.65) for mode in ("classic","conditioned"))
    with tempfile.TemporaryDirectory() as tmp:
        tmp=pathlib.Path(tmp);parquet=tmp/"test.parquet";source_hash=download(parquet)
        for index,row,expected,raw in select_rows(parquet):
            gender=str(row.get("gender","unknown"))
            if a.heldout:
                if index<HELDOUT_START:continue
                if index>=HELDOUT_END:break
                if gender not in HELDOUT_GENDERS or groups.get(gender,0)>=HELDOUT_PER_GENDER:continue
            truth=norm(expected)
            if len(truth)<5:continue
            source=tmp/"source.audio";source.write_bytes(raw);wav=tmp/"source.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-i",str(source),"-ac","1","-ar",str(RATE),"-c:a","pcm_s16le",str(wav)],check=True)
            try:x=read_wav(wav)
            except ValueError:continue
            if not 3*RATE<=len(x)<=15*RATE:continue
            original=recognize(asr,x,RATE)
            baseline_errors=edit(truth,norm(original))
            base=baseline_errors/len(truth)
            # Eligibility depends only on the unmodified source, never on a
            # conversion outcome. Rejected rows do not consume gender quotas.
            if a.heldout:
                screened.append({"row":index,"id":row["id"],"gender":gender,
                                 "words":len(truth),"baseline_word_errors":baseline_errors,
                                 "eligible":base<=.25})
                if base>.25:continue
            record={"row":index,"id":row["id"],"expected":expected,"source_sha256":hashlib.sha256(raw).hexdigest(),
                    "baseline_transcript":original,"baseline_word_errors":baseline_errors,"reference_words":len(truth),
                    "baseline_wer":base,"baseline_reliable":base<=.25,"conditions":[],
                    "gender":gender,"decoded_pcm_sha256":hashlib.sha256(np.ascontiguousarray(x,dtype="<f4").tobytes()).hexdigest()}
            conditioned_wet={}
            for key,ref in references.items():
                for strength,mode in grid:
                    converter.speech_mode=(mode=="conditioned")
                    if a.streaming:
                        wet,stats=render_streaming(converter,x,ref,strength,STABLE if a.streaming_profile=="stable" else FAST)
                    else:
                        wet,stats=converter.convert(x,ref,seed=0,strength=strength,match_volume=True)
                    if not a.heldout and strength==.45 and mode=="conditioned":
                        conditioned_wet[(key,.45)]=wet.copy()
                    elif a.dry_wet_mix and not a.streaming and strength in (.25,.45) and mode=="conditioned":
                        conditioned_wet[(key,strength)]=wet.copy()
                    assert wet.shape==x.shape and np.isfinite(wet).all()
                    m=acoustic(wet,RATE);assert m["clipped_samples"]==0
                    if not a.streaming:assert m["voiced_fraction"]>.05
                    elif m["voiced_fraction"]<=.05:stats["live_failed"]=True
                    words=recognize(asr,wet,RATE);errors=edit(truth,norm(words))
                    target_embedding,_=converter.reference_embedding(ref)
                    converted_embedding=converter.embed(spectrogram(wet))
                    record["conditions"].append({"target":key,"strength":strength,"mode":mode,"transcript":words,
                        "same_model_target_cosine":cosine(converted_embedding,target_embedding),
                        "f0_hz":m["f0_median_hz"],"voiced_fraction":m["voiced_fraction"],
                        "word_errors":errors,"wer":errors/len(truth),"delta_wer":(errors-baseline_errors)/len(truth),
                        "seconds":m["seconds"],"rms_dbfs":m["rms_dbfs"],"peak":m["peak"],
                        "rtf":stats["inference_seconds"]/stats["seconds"],"input_gain_db":stats["input_gain_db"],
                        "streaming":stats if a.streaming else None})
            if a.dry_wet_mix and a.streaming:
                # The LIVE simulation and offline blend experiment stay separate:
                # obtain full-utterance wet signals, then blend only after inference.
                for key,ref in references.items():
                    converter.speech_mode=True
                    for strength in (.25,.45):
                        wet,_=converter.convert(x,ref,seed=0,strength=strength,match_volume=True)
                        if wet.shape!=x.shape or not np.isfinite(wet).all():
                            raise ValueError("Invalid offline dry/wet source")
                        wet_quality=acoustic(wet,RATE)
                        if wet_quality["clipped_samples"] or wet_quality["voiced_fraction"]<=.05:
                            raise ValueError("Unusable offline dry/wet source")
                        conditioned_wet[(key,strength)]=wet.copy()
            record["mix_conditions"]=[]
            for (key,strength),wet in conditioned_wet.items():
                converter.speech_mode=True
                target_embedding,_=converter.reference_embedding(references[key])
                for wet_mix in (.25,.5,.75,1.):
                    mixed=mix_rendered(x,wet,wet_mix)
                    audio=acoustic(mixed,RATE)
                    if audio["clipped_samples"]!=0 or not np.isfinite(mixed).all():
                        raise ValueError("Invalid dry/wet blend")
                    transcript=recognize(asr,mixed,RATE)
                    errors=edit(truth,norm(transcript))
                    embedding=converter.embed(spectrogram(mixed))
                    record["mix_conditions"].append({"target":key,"strength":strength,"mode":"conditioned",
                        "wet_mix":wet_mix,"transcript":transcript,"word_errors":errors,
                        "wer":errors/len(truth),"delta_wer":(errors-baseline_errors)/len(truth),
                        "same_model_target_cosine":cosine(embedding,target_embedding),
                        "rms_dbfs":audio["rms_dbfs"],"peak":audio["peak"]})
            record["spectral_mix_conditions"]=[]
            for (key,strength),wet in conditioned_wet.items():
                converter.speech_mode=True
                target_embedding,_=converter.reference_embedding(references[key])
                for wet_mix in (.25,.5,.75):
                    mixed=mix_rendered_spectral(x,wet,wet_mix)
                    audio=acoustic(mixed,RATE)
                    if audio["clipped_samples"]!=0 or not np.isfinite(mixed).all():
                        raise ValueError("Invalid spectral dry/wet blend")
                    transcript=recognize(asr,mixed,RATE)
                    errors=edit(truth,norm(transcript))
                    embedding=converter.embed(spectrogram(mixed))
                    record["spectral_mix_conditions"].append({"target":key,"strength":strength,
                        "mode":"conditioned","wet_mix":wet_mix,"transcript":transcript,
                        "word_errors":errors,"wer":errors/len(truth),
                        "delta_wer":(errors-baseline_errors)/len(truth),
                        "same_model_target_cosine":cosine(embedding,target_embedding),
                        "rms_dbfs":audio["rms_dbfs"],"peak":audio["peak"]})
            record["decoder_noise_conditions"]=[]
            if a.decoder_noise_sweep:
                for key,ref in references.items():
                    converter.speech_mode=True
                    target_embedding,_=converter.reference_embedding(ref)
                    for strength in (.25,.45):
                        baseline=conditioned_wet[(key,strength)]
                        for noise_scale in (1.,.5):
                            failed=False
                            if noise_scale==1.:
                                wet=baseline
                            else:
                                try:
                                    wet,_=converter.convert(x,ref,seed=0,strength=strength,
                                                            match_volume=True,noise_scale=noise_scale)
                                except SilentConvertedVoice:
                                    wet=np.zeros_like(x);failed=True
                            if wet.shape!=x.shape or not np.isfinite(wet).all():
                                raise ValueError("Invalid decoder noise experiment output")
                            audio=acoustic(wet,RATE) if not failed else None
                            failed=failed or audio["voiced_fraction"]<=.05 or audio["clipped_samples"]>0
                            transcript=recognize(asr,wet,RATE) if not failed else ""
                            errors=edit(truth,norm(transcript))
                            record["decoder_noise_conditions"].append({
                                "target":key,"strength":strength,"noise_scale":noise_scale,
                                "failed":bool(failed),"transcript":transcript,"word_errors":errors,
                                "wer":errors/len(truth),
                                "same_model_target_cosine":cosine(converter.embed(spectrogram(wet)),target_embedding) if not failed else None})
            record["low_strength_conditions"]=[]
            if a.low_strength_sweep:
                for key,ref in references.items():
                    converter.speech_mode=True
                    target_embedding,_=converter.reference_embedding(ref)
                    for strength in LOW_STRENGTHS:
                        wet,stats=converter.convert(x,ref,seed=0,strength=strength,match_volume=True)
                        audio=acoustic(wet,RATE)
                        if wet.shape!=x.shape or not np.isfinite(wet).all() or audio["clipped_samples"] or audio["voiced_fraction"]<=.05:
                            raise ValueError("Unusable low-strength conversion")
                        transcript=recognize(asr,wet,RATE)
                        errors=edit(truth,norm(transcript))
                        embedding=converter.embed(spectrogram(wet))
                        record["low_strength_conditions"].append({"target":key,"strength":strength,
                            "mode":"conditioned","transcript":transcript,"word_errors":errors,
                            "wer":errors/len(truth),"delta_wer":(errors-baseline_errors)/len(truth),
                            "same_model_target_cosine":cosine(embedding,target_embedding),
                            "rms_dbfs":audio["rms_dbfs"],"peak":audio["peak"],
                            "rtf":stats["inference_seconds"]/stats["seconds"]})
            record["candidate_reference_conditions"]=[]
            for key,ref in candidate_references.items():
                converter.speech_mode=True
                target_embedding,_=converter.reference_embedding(ref)
                wet,stats=converter.convert(x,ref,seed=0,strength=.25,match_volume=True)
                audio=acoustic(wet,RATE)
                if wet.shape!=x.shape or not np.isfinite(wet).all() or audio["clipped_samples"] or audio["voiced_fraction"]<=.05:
                    raise ValueError("Unusable candidate-reference conversion")
                transcript=recognize(asr,wet,RATE)
                errors=edit(truth,norm(transcript))
                embedding=converter.embed(spectrogram(wet))
                record["candidate_reference_conditions"].append({"target":key,"strength":.25,
                    "mode":"conditioned","transcript":transcript,"word_errors":errors,
                    "wer":errors/len(truth),"delta_wer":(errors-baseline_errors)/len(truth),
                    "same_model_target_cosine":cosine(embedding,target_embedding),
                    "rms_dbfs":audio["rms_dbfs"],"peak":audio["peak"],
                    "rtf":stats["inference_seconds"]/stats["seconds"]})
            rows.append(record);groups[gender]=groups.get(gender,0)+1
            print("HUMAN QA",json.dumps(record,ensure_ascii=False),flush=True)
            if len(rows)==8:break
    reliable=[r for r in rows if r["baseline_reliable"]]
    aggregates=[]
    for target in references:
        for strength,mode in grid:
            n=sum(r["reference_words"] for r in reliable)
            before=sum(r["baseline_word_errors"] for r in reliable)
            selected=paired_conditions(reliable,"conditions",target=target,strength=strength,mode=mode)
            after=sum(c["word_errors"] for c in selected)
            cosines=[c["same_model_target_cosine"] for c in selected if c["same_model_target_cosine"] is not None]
            aggregates.append({"target":target,"strength":strength,"mode":mode,"eligible_clips":len(reliable),"reference_words":n,
                "baseline_wer":before/n if n else None,"converted_wer":after/n if n else None,
                "delta_wer":(after-before)/n if n else None,
                "mean_same_model_target_cosine":sum(cosines)/len(cosines) if cosines else None,
                "streaming":({"hops":sum(c["streaming"]["hops"] for c in selected),
                    "lost_hops":sum(c["streaming"]["lost_hops"] for c in selected),
                    "would_stop":sum(c["streaming"]["would_stop"] for c in selected),
                    "silent_model_hops":sum(len(c["streaming"]["silent_model_hops"]) for c in selected),
                    "failed_clips":sum(c["streaming"]["live_failed"] for c in selected),
                    "retry_diagnostics":{kind:{"attempts":sum(1 for c in selected for h in c["streaming"]["silent_diagnostics"] for t in h["attempts"] if t["kind"]==kind),
                        "energy_recovered":sum(t["usable_emitted_energy"] for c in selected for h in c["streaming"]["silent_diagnostics"] for t in h["attempts"] if t["kind"]==kind),
                        "energy_recovered_within_margin":sum(t["usable_emitted_energy"] and t["within_margin"] for c in selected for h in c["streaming"]["silent_diagnostics"] for t in h["attempts"] if t["kind"]==kind)}
                        for kind in ("alternate_seed","bounded_gain")},
                    "worst_clip_p95_ms":max(c["streaming"]["p95_ms"] for c in selected),
                    "max_ms":max(c["streaming"]["max_ms"] for c in selected),
                    "misses_margin":sum(c["streaming"]["misses_margin"] for c in selected),
                    "misses_hop":sum(c["streaming"]["misses_hop"] for c in selected)}
                    if a.streaming and selected else None)})
    mix_aggregates=[]
    mix_targets=references if (not a.heldout or a.dry_wet_mix) else ()
    mix_strengths=(.25,.45) if a.dry_wet_mix else (.45,)
    for target in mix_targets:
        for strength in mix_strengths:
            for wet_mix in (.25,.5,.75,1.):
                n=sum(r["reference_words"] for r in reliable)
                before=sum(r["baseline_word_errors"] for r in reliable)
                selected=paired_conditions(reliable,"mix_conditions",target=target,strength=strength,wet_mix=wet_mix)
                after=sum(c["word_errors"] for c in selected)
                cosines=[c["same_model_target_cosine"] for c in selected if c["same_model_target_cosine"] is not None]
                mix_aggregates.append({"target":target,"strength":strength,"mode":"conditioned","wet_mix":wet_mix,
                    "eligible_clips":len(selected),"reference_words":n,"baseline_wer":before/n if n else None,
                    "mixed_wer":after/n if n else None,"delta_wer":(after-before)/n if n else None,
                    "mean_same_model_target_cosine":sum(cosines)/len(cosines) if cosines else None,
                    "note":"Post-conversion blend only; signals are not phase-aligned; same-model embedding is diagnostic, not independent speaker similarity."})
    spectral_mix_aggregates=[]
    for target in mix_targets:
        for strength in mix_strengths:
            for wet_mix in (.25,.5,.75):
                n=sum(r["reference_words"] for r in reliable)
                before=sum(r["baseline_word_errors"] for r in reliable)
                selected=paired_conditions(reliable,"spectral_mix_conditions",target=target,strength=strength,wet_mix=wet_mix)
                after=sum(c["word_errors"] for c in selected)
                cosines=[c["same_model_target_cosine"] for c in selected if c["same_model_target_cosine"] is not None]
                spectral_mix_aggregates.append({"target":target,"strength":strength,"mode":"conditioned",
                    "wet_mix":wet_mix,"eligible_clips":len(selected),"reference_words":n,
                    "baseline_wer":before/n if n else None,"mixed_wer":after/n if n else None,
                    "delta_wer":(after-before)/n if n else None,
                    "mean_same_model_target_cosine":sum(cosines)/len(cosines) if cosines else None,
                    "note":"Experimental STFT magnitude blend using dry-source phase; not a waveform mix or human listening."})
    low_strength_aggregates=[]
    if a.low_strength_sweep:
        for target in references:
            for strength in LOW_STRENGTHS:
                n=sum(r["reference_words"] for r in reliable)
                before=sum(r["baseline_word_errors"] for r in reliable)
                selected=paired_conditions(reliable,"low_strength_conditions",target=target,strength=strength)
                after=sum(c["word_errors"] for c in selected)
                cosines=[c["same_model_target_cosine"] for c in selected if c["same_model_target_cosine"] is not None]
                low_strength_aggregates.append({"target":target,"strength":strength,"mode":"conditioned",
                    "eligible_clips":len(selected),"reference_words":n,
                    "baseline_wer":before/n if n else None,"converted_wer":after/n if n else None,
                    "delta_wer":(after-before)/n if n else None,
                    "mean_same_model_target_cosine":sum(cosines)/len(cosines) if cosines else None})
    candidate_reference_aggregates=[]
    for target in candidate_references:
        n=sum(r["reference_words"] for r in reliable)
        before=sum(r["baseline_word_errors"] for r in reliable)
        selected=paired_conditions(reliable,"candidate_reference_conditions",target=target)
        after=sum(c["word_errors"] for c in selected)
        cosines=[c["same_model_target_cosine"] for c in selected if c["same_model_target_cosine"] is not None]
        candidate_reference_aggregates.append({"target":target,"strength":.25,"mode":"conditioned",
            "eligible_clips":len(selected),"reference_words":n,
            "baseline_wer":before/n if n else None,"converted_wer":after/n if n else None,
            "delta_wer":(after-before)/n if n else None,
            "mean_same_model_target_cosine":sum(cosines)/len(cosines) if cosines else None})
    decoder_noise_aggregates=[]
    if a.decoder_noise_sweep:
        for target in references:
            for strength in (.25,.45):
                n=sum(r["reference_words"] for r in reliable)
                baseline=paired_conditions(reliable,"decoder_noise_conditions",target=target,strength=strength,noise_scale=1.)
                candidate=paired_conditions(reliable,"decoder_noise_conditions",target=target,strength=strength,noise_scale=.5)
                for scale,selected in ((1.,baseline),(.5,candidate)):
                    errors=sum(c["word_errors"] for c in selected)
                    cosines=[c["same_model_target_cosine"] for c in selected if c["same_model_target_cosine"] is not None]
                    decoder_noise_aggregates.append({"target":target,"strength":strength,"noise_scale":scale,
                        "eligible_clips":len(selected),"reference_words":n,"word_errors":errors,
                        "wer":errors/n if n else None,"failed_clips":sum(c["failed"] for c in selected),
                        "paired_delta_errors":errors-sum(c["word_errors"] for c in baseline),
                        "mean_same_model_target_cosine":sum(cosines)/len(cosines) if cosines else None})
    report={"dataset":"google/fleurs","license":"CC BY 4.0","split":"ru_ru/test","source":URL,"revision":REVISION,
            "parquet_sha256":source_hash,"rows":rows,"aggregate":aggregates,"dry_wet_mix_aggregate":mix_aggregates,"spectral_dry_wet_mix_aggregate":spectral_mix_aggregates,
            "heldout":a.heldout,"dry_wet_mix_experiment":a.dry_wet_mix,"low_strength_sweep":a.low_strength_sweep,"candidate_reference_sweep":a.candidate_reference_sweep,"low_strength_aggregate":low_strength_aggregates,"candidate_reference_aggregate":candidate_reference_aggregates,"streaming_profile":a.streaming_profile.upper() if a.streaming else None,"row_range":[HELDOUT_START,HELDOUT_END] if a.heldout else None,
            "decoder_noise_aggregate":decoder_noise_aggregates,
            "baseline_screening":screened if a.heldout else None,"accepted_by_gender":groups,
            "reference_pcm_sha256":{k:hashlib.sha256(np.ascontiguousarray(v,dtype="<f4").tobytes()).hexdigest() for k,v in {**references,**candidate_references}.items()},
            "note":"Vosk is an ASR proxy, not MOS or human listening; eight heldout clips are exploratory and selected by source-only baseline screening. Optional waveform dry/wet blends are applied after conversion and are not phase-aligned. The experimental spectral blend retains dry-source phase while mixing converted magnitudes; low-strength and candidate-reference sweeps are heldout diagnostic experiments only. None of these ASR metrics is a human listening assessment. Same-model cosine is diagnostic only. Streaming uses actual model windows and watchdog, no driver; diagnostic WER includes silence substituted for fatal silent model blocks and audio after a simulated stop; failed_clips must be zero for any LIVE candidate. All other errors remain fatal."}
    out=pathlib.Path(a.report);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("HUMAN AGGREGATE",json.dumps(aggregates,ensure_ascii=False))
    print("HUMAN MIX AGGREGATE",json.dumps(mix_aggregates,ensure_ascii=False))
    print("HUMAN SPECTRAL MIX AGGREGATE",json.dumps(spectral_mix_aggregates,ensure_ascii=False))
    print("HUMAN LOW STRENGTH AGGREGATE",json.dumps(low_strength_aggregates,ensure_ascii=False))
    print("HUMAN CANDIDATE REFERENCE AGGREGATE",json.dumps(candidate_reference_aggregates,ensure_ascii=False))
    print("HUMAN DECODER NOISE AGGREGATE",json.dumps(decoder_noise_aggregates,ensure_ascii=False))
    if a.heldout:
        if len(reliable)!=8 or any(groups.get(g,0)!=HELDOUT_PER_GENDER for g in HELDOUT_GENDERS):
            raise SystemExit("Insufficient balanced eligible heldout speech; no quality conclusion")
    elif len(rows)!=8 or len(reliable)<4:
        raise SystemExit("Insufficient reliable human-speech baseline; no quality conclusion")
if __name__=="__main__":main()
