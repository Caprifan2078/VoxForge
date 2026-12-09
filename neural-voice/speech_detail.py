"""Experimental offline spectral crossover: keep neural low-band speech,
recover bounded upper-band detail from the source. No LIVE or identity claim.
"""
import numpy as np
from scipy.fft import rfft, irfft

RATE=22050
FFT=1024
HOP=256
MAX_SAMPLES=RATE*120
_WINDOW=(.5-.5*np.cos(2*np.pi*np.arange(FFT)/FFT)).astype(np.float32)
_WINDOW.setflags(write=False)


def mix_detail(source,converted,wet_mix=.75):
    if type(wet_mix) not in (int,float) or not np.isfinite(wet_mix) or not 0<=wet_mix<=1:
        raise ValueError("Wet mix must be 0..1")
    x=np.asarray(source,dtype=np.float32)
    y=np.asarray(converted,dtype=np.float32)
    if x.ndim!=1 or x.shape!=y.shape or not 2<=len(x)<=MAX_SAMPLES or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Invalid hybrid WAV signals")
    if wet_mix==0:return x.copy()
    if wet_mix==1:return y.copy()
    # A smooth 2.2–4.2 kHz transition retains the neural fundamental and
    # lower formants more strongly than uniform mixing. Upper-band recovery
    # increases only when the source has appreciable missing spectral energy.
    t=np.clip((np.fft.rfftfreq(FFT,1/RATE)-2200.)/2000.,0.,1.).astype(np.float32)
    band=t*t*(3.-2.*t)
    pad=FFT//2
    xp=np.pad(x,(pad,pad),mode="reflect")
    yp=np.pad(y,(pad,pad),mode="reflect")
    xf=np.lib.stride_tricks.sliding_window_view(xp,FFT)
    yf=np.lib.stride_tricks.sliding_window_view(yp,FFT)
    count=(len(xp)-FFT)//HOP+1
    output=np.zeros_like(xp);weight=np.zeros_like(xp)
    window_power=_WINDOW*_WINDOW
    dry_base=np.float32((1.-wet_mix)**2)
    cross=np.float32(wet_mix*(1.-wet_mix))
    smoothed=0.
    for first in range(0,count,512):
        last=min(count,first+512)
        X=rfft(xf[first*HOP:last*HOP:HOP]*_WINDOW,axis=-1,workers=1)
        Y=rfft(yf[first*HOP:last*HOP:HOP]*_WINDOW,axis=-1,workers=1)
        px=X.real**2+X.imag**2;py=Y.real**2+Y.imag**2
        hx=np.sum(px*band,axis=1);hy=np.sum(py*band,axis=1)
        total=np.sum(px,axis=1)
        activity=np.clip((hx/np.maximum(total,1e-8)-.04)/.16,0.,1.)
        deficit=np.clip(1.-np.sqrt(hy/np.maximum(hx,1e-8)),0.,1.)
        gate=activity*deficit
        # Carry state across batch boundaries; no per-batch reset/click.
        for i,v in enumerate(gate):
            smoothed+=.25*(float(v)-smoothed);gate[i]=smoothed
        dry=np.clip(dry_base+cross*(.35+1.15*gate[:,None])*band,0.,1.)
        # Complementary complex crossover; unlike the source-phase mixer,
        # the neural low band keeps its phase. Partial cancellation remains
        # possible when the two waveforms are out of phase.
        frames=irfft(Y*(1.-dry)+X*dry,n=FFT,axis=-1,workers=1).astype(np.float32)
        for offset,frame in enumerate(frames):
            pos=(first+offset)*HOP
            output[pos:pos+FFT]+=frame*_WINDOW
            weight[pos:pos+FFT]+=window_power
    region=slice(pad,pad+len(x))
    if np.any(weight[region]<1e-6):raise ValueError("Incomplete hybrid overlap-add")
    z=output[region]/weight[region]
    if not np.isfinite(z).all():raise ValueError("Invalid hybrid blend")
    peak=float(np.max(np.abs(z)))
    if peak>.98:z*=np.float32(.98/peak)
    return z.astype(np.float32)
