"""Run actual model on two synthetic Russian voices; no real person impersonation."""
import json
from pathlib import Path
import sys
import numpy as np
from voice_converter import read_wav,VoiceConverter,write_wav,spectrogram,RATE
models,source,ref,out=map(Path,sys.argv[1:])
x=read_wav(source);y=read_wav(ref)
s=spectrogram(x)
assert s.dtype==np.float32 and s.shape[1]==513 and s.shape[0]==len(x)//256
v=VoiceConverter(models)
a,stats=v.convert(x,y,0)
b,repeat=v.convert(x,y,0)
assert not stats["reference_cache_hit"] and repeat["reference_cache_hit"],"reference cache failure"
assert a.shape==x.shape and np.isfinite(a).all() and np.max(np.abs(a))<=.981
assert np.max(np.abs(a-b))<1e-4,"seeded inference not reproducible"
c,changed=v.convert(x,x,0)
assert not changed["reference_cache_hit"],"stale reference embedding"
assert float(np.sqrt(np.mean((a-c)**2)))>.001,"Reference voice has no effect"
assert float(np.sqrt(np.mean((a-x)**2)))>.001,"Output identical to input"
write_wav(out,a)
try:read_wav(out.with_name("missing.wav"))
except OSError:pass
else:raise AssertionError("Missing file accepted")
print("REAL OPENVOICE PASS",json.dumps(stats))
print("Reference-dependent waveform RMS difference",float(np.sqrt(np.mean((a-c)**2))))
# Export the self-reference control and objective, limited diagnostics.
write_wav(out.with_name("self-reference.wav"),c)
def dbfs(z):
    return float(20*np.log10(max(1e-10,np.sqrt(np.mean(z*z)))))
def cos(u,w):
    return float(np.sum(u*w)/max(1e-9,np.linalg.norm(u)*np.linalg.norm(w)))
src=v.embed(spectrogram(x));target=v.embed(spectrogram(y));converted=v.embed(spectrogram(a));control=v.embed(spectrogram(c))
metrics={"input_rms_dbfs":dbfs(x),"output_rms_dbfs":dbfs(a),
         "output_peak":float(np.max(np.abs(a))),
         "source_target_cosine":cos(src,target),
         "converted_target_cosine":cos(converted,target),
         "self_reference_target_cosine":cos(control,target),
         "rtf":stats["inference_seconds"]/stats["seconds"],
         "note":"Same-model embedding diagnostic, not independent speaker similarity or intelligibility."}
out.with_name("metrics.json").write_text(json.dumps(metrics,indent=2))
print("OPENVOICE DIAGNOSTICS",json.dumps(metrics))

# Sweep actual conditioning strengths and export listening samples.
results=[]
for amount in (0.,.25,.5,.75,1.):
    z,meta=v.convert(x,y,0,strength=amount)
    assert z.shape==x.shape and np.isfinite(z).all()
    if amount==0:assert np.array_equal(z,x),"zero strength must bypass conversion"
    else:assert np.max(np.abs(z))<=.981
    write_wav(out.with_name(f"strength-{round(amount*100):03}.wav"),z)
    results.append({"strength":amount,"target_cosine":cos(v.embed(spectrogram(z)),target),"inference_seconds":meta["inference_seconds"],"cache_hit":meta["reference_cache_hit"]})
for invalid in (-.1,1.1,float("nan"),float("inf")):
    try:v.convert(x,y,0,strength=invalid)
    except ValueError:pass
    else:raise AssertionError("Invalid strength accepted")
out.with_name("strength-sweep.json").write_text(json.dumps(results,indent=2))
print("OPENVOICE STRENGTH SWEEP",json.dumps(results))

# Paired actual-model experiment: edge trimming vs artificially padded reference.
from reference_quality import trim_reference_edges
padded=np.pad(y,(RATE*2,RATE*2))
trimmed,trim_meta=trim_reference_edges(padded,RATE)
assert trim_meta["removed_seconds"]>2.5
trim_wet,_=v.convert(x,trimmed,0)
padded_wet,_=v.convert(x,padded,0)
for z in (trim_wet,padded_wet):
    assert z.shape==x.shape and np.isfinite(z).all() and np.max(np.abs(z))<=.981
write_wav(out.with_name("reference-trimmed.wav"),trim_wet)
write_wav(out.with_name("reference-padded.wav"),padded_wet)
trim_report={**trim_meta,"padded_target_cosine":cos(v.embed(spectrogram(padded_wet)),target),
             "trimmed_target_cosine":cos(v.embed(spectrogram(trim_wet)),target),
             "original_target_cosine":cos(converted,target),"note":"Same-model diagnostic, no universal improvement asserted."}
out.with_name("reference-trim-report.json").write_text(json.dumps(trim_report,indent=2))
print("REFERENCE TRIM QA",json.dumps(trim_report))

# Actual ONNX pooled reference mode: cache must invalidate when method changes.
long_ref=np.tile(y,int(np.ceil(15*RATE/len(y))))[:15*RATE]
v.reference_mode="whole"
whole,hit=v.reference_embedding(long_ref);assert not hit
v.reference_mode="pooled"
pooled,hit=v.reference_embedding(long_ref);assert not hit
expected=np.mean(np.stack([v.embed(spectrogram(p)) for p in np.array_split(long_ref,3)]),axis=0,dtype=np.float32)
assert np.allclose(pooled,expected) and pooled.shape==(1,256,1)
_,hit=v.reference_embedding(long_ref);assert hit
z,stats=v.convert(x,long_ref,seed=0,strength=.8);assert z.shape==x.shape and np.isfinite(z).all() and stats["reference_mode"]=="pooled"
v.reference_mode="whole";_,hit=v.reference_embedding(long_ref);assert not hit
v.reference_mode="pooled"
try:v.reference_embedding(long_ref[:RATE*10])
except ValueError:pass
else:raise AssertionError("Short pooled reference accepted")
print("POOLED REFERENCE PASS")
# Actual model: robust pooling, cache separation, valid output and short rejection.
v.reference_mode="robust"
robust,hit=v.reference_embedding(long_ref)
assert not hit and robust.shape==(1,256,1) and np.isfinite(robust).all()
assert v._reference_diagnostics["windows"]<=5
_,hit=v.reference_embedding(long_ref);assert hit
z,stats=v.convert(x,long_ref,seed=0,strength=.65)
assert z.shape==x.shape and np.isfinite(z).all() and stats["reference_mode"]=="robust"
assert stats["reference_diagnostics"]["inliers"]>=1 and stats["reference_cache_hit"]
v.reference_mode="whole";_,hit=v.reference_embedding(long_ref);assert not hit
v.reference_mode="robust"
try:v.reference_embedding(long_ref[:RATE*2])
except ValueError:pass
else:raise AssertionError("Short robust reference accepted")
v.reference_mode="whole"
print("ROBUST REFERENCE PASS",json.dumps(stats["reference_diagnostics"]))

# Actual comparison workflow: three real conversions with identical source/reference.
import tempfile
from clone_audition import audition
with tempfile.TemporaryDirectory() as td:
    v.reference_mode="whole"
    steps=[]
    rows=audition(v,source,ref,td,progress=steps.append)
    assert steps==[1,2,3] and [r["strength"] for r in rows]==[45,65,100]
    assert all(read_wav(r["path"]).shape==x.shape for r in rows)
    assert len({r["path"].read_bytes() for r in rows})==3
with tempfile.TemporaryDirectory() as td:
    try:audition(v,source,ref,td,cancel=lambda:True)
    except InterruptedError:pass
    else:raise AssertionError("Cancelled audition ran")
    assert not list(Path(td).iterdir())
from clone_audition import audition_mix
from voice_converter import mix_rendered
class CountedModel:
    def __init__(self,model):self.model=model;self.calls=0;self.converted=None
    def convert(self,*args,**kwargs):
        self.calls+=1
        z,stats=self.model.convert(*args,**kwargs);self.converted=z.copy();return z,stats
with tempfile.TemporaryDirectory() as td:
    counted=CountedModel(v)
    rows=audition_mix(counted,source,ref,td,.45)
    assert counted.calls==1 and [r["wet_mix"] for r in rows]==[.5,.75,1.]
    for row in rows:
        expected=mix_rendered(read_wav(source),counted.converted,row["wet_mix"])
        actual=read_wav(row["path"])
        assert actual.shape==expected.shape and np.max(np.abs(actual-expected))<=2/32768
    assert len({r["path"].read_bytes() for r in rows})==3
with tempfile.TemporaryDirectory() as td:
    counted=CountedModel(v)
    try:audition_mix(counted,source,ref,td,cancel=lambda:True)
    except InterruptedError:pass
    else:raise AssertionError("Cancelled mix audition ran")
    assert counted.calls==0 and not list(Path(td).iterdir())
print("AUDITION REAL MODEL PASS; wet comparison uses one model call")

# Long offline render must preserve the exact sample count, never replace originals.
from long_render import run_extended,render_long
with tempfile.TemporaryDirectory() as td:
    root=Path(td);long_source=root/"source-long.wav";long_out=root/"result.wav"
    long_x=np.resize(x,RATE*25+123).astype(np.float32)
    write_wav(long_source,long_x,max_seconds=120)
    original=long_source.read_bytes();steps=[]
    v.reference_mode="whole"
    stats=run_extended(long_source,ref,long_out,models,model=v,strength=.8,progress=lambda n,total:steps.append((n,total)))
    z=read_wav(long_out,max_seconds=120)
    assert z.shape==long_x.shape and np.isfinite(z).all()
    assert stats["long_render"] and stats["blocks"]==4 and steps==[(1,4),(2,4),(3,4),(4,4)]
    assert np.sqrt(np.mean((z-long_x)**2))>.001 and long_source.read_bytes()==original
    prior=long_out.read_bytes()
    try:run_extended(long_source,ref,long_out,models,model=v,cancel=lambda:True)
    except InterruptedError:pass
    else:raise AssertionError("Cancelled long render ran")
    assert long_out.read_bytes()==prior
    try:read_wav(long_source)
    except ValueError:pass
    else:raise AssertionError("Long reference accepted by normal loader")
    copy,meta=render_long(long_x,y,v,0.,False)
    assert np.array_equal(copy,long_x) and meta["model_calls"]==0
print("LONG RENDER REAL MODEL PASS")
