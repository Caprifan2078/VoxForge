"""Research-only bounded causal source conditioning smoother."""
import numpy as np

class SourceStability:
    def __init__(self,alpha=.35):
        if type(alpha) not in (int,float) or not np.isfinite(alpha) or not 0<alpha<=1:raise ValueError("Invalid smoothing coefficient")
        self.alpha=np.float32(alpha);self.previous=None
    def reset(self):
        self.previous=None
    def push(self,embedding):
        current=np.asarray(embedding,dtype=np.float32)
        if current.shape!=(1,256,1) or not np.isfinite(current).all():raise ValueError("Invalid source conditioning")
        # No identity data is written to disk. The state belongs to one utterance.
        value=current.copy() if self.previous is None else self.previous+(current-self.previous)*self.alpha
        if not np.isfinite(value).all():raise ValueError("Invalid smoothed conditioning")
        self.previous=value.copy()
        return value

def self_test():
    s=SourceStability(.35)
    a=np.full((1,256,1),.2,dtype=np.float32);b=np.full_like(a,.6)
    assert np.array_equal(s.push(a),a)
    y=s.push(b);assert np.allclose(y,.34)
    y.fill(0);assert np.allclose(s.push(b),.431)
    s.reset();assert np.array_equal(s.push(b),b)
    for invalid in (np.zeros(256),np.full_like(a,np.nan)):
        try:s.push(invalid)
        except ValueError:pass
        else:raise AssertionError("Invalid conditioning accepted")
    print("PASS source stability, reset, invalid data and mutation isolation")
