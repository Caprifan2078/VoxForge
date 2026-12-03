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
b,_=v.convert(x,y,0)
assert a.shape==x.shape and np.isfinite(a).all() and np.max(np.abs(a))<=.981
assert np.max(np.abs(a-b))<1e-4,"seeded inference not reproducible"
c,_=v.convert(x,x,0)
assert float(np.sqrt(np.mean((a-c)**2)))>.001,"Reference voice has no effect"
assert float(np.sqrt(np.mean((a-x)**2)))>.001,"Output identical to input"
write_wav(out,a)
try:read_wav(out.with_name("missing.wav"))
except OSError:pass
else:raise AssertionError("Missing file accepted")
print("REAL OPENVOICE PASS",json.dumps(stats))
print("Reference-dependent waveform RMS difference",float(np.sqrt(np.mean((a-c)**2))))
