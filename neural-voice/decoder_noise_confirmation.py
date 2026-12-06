"""Fresh-row, seed-paired confirmation of the half-noise OpenVoice candidate."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from vosk import Model, SetLogLevel

from human_speech_qa import download, select_rows, cosine, paired_conditions, REVISION, URL
from quality_eval import norm, edit, recognize, acoustic
from voice_converter import VoiceConverter, SilentConvertedVoice, read_wav, RATE, spectrogram

START, END, PER_GENDER = 256, 512, 6
TARGETS = ("warm", "soft_f")
SEEDS = (0, 42)
SCALES = (1., .5)
STRENGTH = .45


def exact_paired_pvalue(deltas):
    """Two-sided sign-flip test with one observation per source clip."""
    values = tuple(d for d in deltas if d != 0)
    if not values:
        return 1.
    observed = abs(sum(values))
    extreme = sum(abs(sum(s*d for s,d in zip(signs,values))) >= observed
                  for signs in itertools.product((-1,1), repeat=len(values)))
    return extreme / (2 ** len(values))


def summarize(rows):
    results = []
    clip_deltas = [0] * len(rows)
    for target, seed in itertools.product(TARGETS, SEEDS):
        full = paired_conditions(rows, "conditions", target=target, seed=seed, noise_scale=1.)
        half = paired_conditions(rows, "conditions", target=target, seed=seed, noise_scale=.5)
        deltas = [b["word_errors"]-a["word_errors"] for a,b in zip(full,half)]
        clip_deltas = [a+b for a,b in zip(clip_deltas,deltas)]
        words = sum(r["reference_words"] for r in rows)
        for scale, records in ((1.,full),(.5,half)):
            errors = sum(c["word_errors"] for c in records)
            similarities = [c["cosine"] for c in records if c["cosine"] is not None]
            results.append({"target":target,"seed":seed,"noise_scale":scale,
                            "reference_words":words,"word_errors":errors,
                            "wer":errors/words if words else None,
                            "failed_clips":sum(c["failed"] for c in records),
                            "mean_same_model_cosine":sum(similarities)/len(similarities) if similarities else None})
    return {"conditions":results,"clip_clustered_delta_errors":sum(clip_deltas),
            "clip_clustered_deltas":clip_deltas,
            "clip_clustered_exact_p":exact_paired_pvalue(clip_deltas)}


def main():
    p=argparse.ArgumentParser()
    for name in ("models","gallery","asr","report"):
        p.add_argument("--"+name,required=True)
    a=p.parse_args()
    SetLogLevel(-1)
    asr=Model(a.asr)
    converter=VoiceConverter(Path(a.models))
    converter.speech_mode=True
    refs={k:read_wav(Path(a.gallery)/(k+"-reference.wav")) for k in TARGETS}
    rows=[]; quotas={"0":0,"1":0}; screened=[]
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp); parquet=tmp/"test.parquet"; digest=download(parquet)
        for index,row,expected,raw in select_rows(parquet):
            if index < START:continue
            if index >= END:break
            gender=str(row.get("gender"))
            if gender not in quotas or quotas[gender]>=PER_GENDER:continue
            truth=norm(expected)
            if len(truth)<5:continue
            src=tmp/"source.audio";src.write_bytes(raw);wav=tmp/"source.wav"
            subprocess.run(["ffmpeg","-v","error","-y","-i",str(src),"-ac","1","-ar",str(RATE),"-c:a","pcm_s16le",str(wav)],check=True)
            try:x=read_wav(wav)
            except ValueError:continue
            if not 3*RATE<=len(x)<=15*RATE:continue
            baseline=edit(truth,norm(recognize(asr,x,RATE)))
            screened.append({"row":index,"id":row["id"],"gender":gender,"baseline_errors":baseline,"words":len(truth)})
            if baseline/len(truth)>.25:continue
            record={"row":index,"id":row["id"],"gender":gender,"reference_words":len(truth),
                    "baseline_word_errors":baseline,"source_sha256":hashlib.sha256(raw).hexdigest(),
                    "conditions":[]}
            for target,seed,scale in itertools.product(TARGETS,SEEDS,SCALES):
                ref=refs[target]
                failed=False
                try:wet,stats=converter.convert(x,ref,seed=seed,strength=STRENGTH,match_volume=True,noise_scale=scale)
                except SilentConvertedVoice:
                    wet=np.zeros_like(x);failed=True
                if wet.shape!=x.shape or not np.isfinite(wet).all():
                    raise ValueError("Invalid confirmation output")
                if not failed:
                    audio=acoustic(wet,RATE)
                    failed=audio["voiced_fraction"]<=.05 or audio["clipped_samples"]>0
                transcript="" if failed else recognize(asr,wet,RATE)
                similarity=None if failed else cosine(converter.embed(spectrogram(wet)),converter.reference_embedding(ref)[0])
                record["conditions"].append({"target":target,"seed":seed,"noise_scale":scale,
                    "failed":bool(failed),"word_errors":edit(truth,norm(transcript)),
                    "cosine":similarity})
            rows.append(record);quotas[gender]+=1
            if all(n==PER_GENDER for n in quotas.values()):break
    complete=all(n==PER_GENDER for n in quotas.values())
    report={"revision":REVISION,"source":URL,"parquet_sha256":digest,"row_range":[START,END],
            "strength":STRENGTH,"accepted_by_gender":quotas,"complete":complete,
            "screened":screened,"rows":rows,"summary":summarize(rows),
            "note":"Disjoint row range from previous 64–256 exploration; not guaranteed speaker-disjoint. Seeds and voices repeat each clip, so sign flips are clustered by clip. ASR and same-model cosine are proxies, not listening quality. No dry audio or default changes."}
    out=Path(a.report);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    print("NOISE CONFIRMATION",json.dumps(report["summary"],ensure_ascii=False),flush=True)
    if not complete:raise SystemExit("Insufficient balanced fresh rows; no confirmation conclusion")


if __name__=="__main__":main()
