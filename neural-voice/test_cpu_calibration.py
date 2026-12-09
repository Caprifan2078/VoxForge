import unittest
import numpy as np
from cpu_calibration import choose_threads,calibrate,AutoThreads
class Model:
    def convert(self,x,ref,**kwargs):return x.copy(),{}
class CpuTests(unittest.TestCase):
    def test_choice(self):
        self.assertEqual(choose_threads({1:[.6]*3,2:[.3]*3,4:[.35]*3}),2)
        self.assertEqual(choose_threads({1:[.31]*3,2:[.3]*3}),1)
        for bad in ({},{2:[.1]},{0:[.1]*3},{2:[float("nan")]*3}):
            with self.assertRaises(ValueError):choose_threads(bad)
    def test_calibration(self):
        clock=iter([v for i in range(8) for v in (float(i),float(i)+(.4 if i<4 else .2))])
        ref=np.r_[np.zeros(22050),np.full(22050,.1)].astype(np.float32)
        result=calibrate(lambda n:Model(),ref,[1,2],lambda:False,clock=lambda:next(clock))
        self.assertEqual(result["threads"],2)
        self.assertEqual(len(result["profiles"]),2)
    def test_session_cache(self):
        cache=AutoThreads();calls=[]
        def measure():
            calls.append(1);return {"threads":2}
        self.assertEqual(cache.select("a",measure,lambda:False),2)
        self.assertEqual(cache.select("a",measure,lambda:False),2)
        self.assertEqual(len(calls),1)
        self.assertEqual(cache.select("b",measure,lambda:False),2)
        self.assertEqual(len(calls),2)
        with self.assertRaises(InterruptedError):cache.select("b",measure,lambda:True)
        with self.assertRaises(ValueError):cache.select("c",lambda:{"threads":0},lambda:False)
        self.assertEqual(cache.select("b",measure,lambda:False),2)
        self.assertEqual(len(calls),2)
    def test_live_calibration_settings(self):
        from itertools import product
        ref=np.full(22050,.1,dtype=np.float32)
        for strength,volume in product((.01,.25,.45,.65,1.),(False,True)):
            now=[0.];calls=[]
            class TimedModel:
                def __init__(self,n):self.n=n
                def convert(self,x,ref,seed,strength,match_volume=False):
                    calls.append((strength,match_volume))
                    now[0]+=.1 if self.n==(2 if match_volume else 1) else .3
                    return x.copy(),{}
            result=calibrate(TimedModel,ref,[1,2],lambda:False,clock=lambda:now[0],
                             strength=strength,match_volume=volume)
            self.assertEqual(calls,[(strength,volume)]*8)
            self.assertEqual(result["threads"],2 if volume else 1)
        for strength in (0,-.1,1.1,float("nan"),float("inf"),True,"0.5"):
            with self.assertRaises(ValueError):
                calibrate(lambda n:None,ref,[1],lambda:False,strength=strength)
        for volume in (1,0,None,"yes"):
            with self.assertRaises(ValueError):
                calibrate(lambda n:None,ref,[1],lambda:False,match_volume=volume)

    def test_live_calibration_cache_identity(self):
        from cpu_calibration import live_calibration_key
        ref=np.full(22050,.1,np.float32)
        base=("path",[1,2],ref,False,False,.45,True)
        key=live_calibration_key(*base)
        self.assertEqual(key,live_calibration_key("path",[1,2],ref.copy(),False,False,.45,True))
        self.assertEqual(key,live_calibration_key("path",[1,2],ref,"whole",False,.45,True))
        self.assertNotEqual(live_calibration_key("path",[1,2],ref,"robust",False,.45,True),live_calibration_key("path",[1,2],ref,"pooled",False,.45,True))
        for i,value in ((0,"other"),(1,[1,4]),(2,ref+.001),(3,True),(4,True),(5,.25),(6,False)):
            args=list(base);args[i]=value
            self.assertNotEqual(live_calibration_key(*args),key)
        cache=AutoThreads();calls=[]
        def measure():
            calls.append(1);return {"threads":2}
        self.assertEqual(cache.select(key,measure,lambda:False),2)
        self.assertEqual(cache.select(key,measure,lambda:False),2)
        self.assertEqual(len(calls),1)
        changed=live_calibration_key("path",[1,2],ref,False,False,.25,True)
        self.assertEqual(cache.select(changed,measure,lambda:False),2)
        self.assertEqual(len(calls),2)

    def test_cancel_and_silent(self):
        with self.assertRaises(InterruptedError):calibrate(lambda n:Model(),np.ones(22050,dtype=np.float32)*.1,[1],lambda:True)
        with self.assertRaises(ValueError):calibrate(lambda n:Model(),np.zeros(22050,dtype=np.float32),[1],lambda:False)
if __name__=="__main__":unittest.main()
