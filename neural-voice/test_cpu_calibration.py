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
    def test_cancel_and_silent(self):
        with self.assertRaises(InterruptedError):calibrate(lambda n:Model(),np.ones(22050,dtype=np.float32)*.1,[1],lambda:True)
        with self.assertRaises(ValueError):calibrate(lambda n:Model(),np.zeros(22050,dtype=np.float32),[1],lambda:False)
if __name__=="__main__":unittest.main()
