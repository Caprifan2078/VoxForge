"""Experimental bounded input conditioning for quiet active neural windows."""
import numpy as np

def condition(x,context):
    x=np.asarray(x,dtype=np.float32)
    if x.ndim!=1 or not len(x) or type(context)!=int or not 0<=context<len(x) or not np.isfinite(x).all():
        raise ValueError("Invalid input window")
    active=float(np.sqrt(np.mean(x[context:].astype(np.float64)**2)))
    peak=float(np.max(np.abs(x)))
    if active<.003 or active>=.035 or peak>=.95:return x.copy(),1.
    gain=max(1.,min(4.,.035/active,.95/max(peak,1e-9)))
    return (x*gain).astype(np.float32),gain

def self_test():
    x=np.full(13230,.01,dtype=np.float32)
    y,g=condition(x,5292)
    assert 3.49<g<3.51 and np.allclose(y,.035)
    assert np.allclose(x,.01)
    for value in (0.,.001,.05,.97):
        a=np.full(13230,value,dtype=np.float32)
        z,g=condition(a,5292)
        assert g==1 and np.array_equal(a,z)
    a=np.full(13230,.0031,dtype=np.float32);z,g=condition(a,5292)
    assert g==4 and np.max(np.abs(z))<=.95
    a=np.full(13230,.01,dtype=np.float32);a[0]=.8
    z,g=condition(a,5292)
    assert 1<g<1.2 and np.max(np.abs(z))<=.950001
    print("PASS quiet speech conditioning, bounded gain and silence preservation")
