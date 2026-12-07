import unittest
from types import SimpleNamespace
import numpy as np
import verify_route as v

class Tests(unittest.TestCase):
    def test_delayed_gain(self):
        x=v.signal();y=np.zeros_like(x);delay=1234
        y[delay:]=np.rint(x[:-delay]*.6).astype(np.int16)
        r=v.evaluate(y);self.assertTrue(r['pass'],r)
        self.assertAlmostEqual(r['channels'][0]['lag_ms'],delay/48)
        self.assertAlmostEqual(r['channels'][1]['gain'],.6,places=3)
    def test_mute_swap_mono_and_prior(self):
        x=v.signal()
        for y in (np.zeros_like(x),x[:,::-1].copy(),np.repeat(x[:,:1],2,axis=1)):
            self.assertFalse(v.evaluate(y)['pass'])
        x[0,0]=1000;self.assertFalse(v.evaluate(x)['pass'])
    def test_inverted_lag_and_gain(self):
        x=v.signal();self.assertFalse(v.evaluate(-x)['pass'])
        y=x.copy();y[500:,1]=x[:-500,1];self.assertFalse(v.evaluate(y)['pass'])
        self.assertFalse(v.evaluate((x*.01).astype(np.int16))['pass'])
    def test_invalid_shape(self):
        with self.assertRaises(ValueError):v.evaluate(np.zeros((3,2),dtype=np.int16))
    def test_select_refuses_physical_and_swapped(self):
        rows=[(1,'VoxForge Lab Microphone','Windows WASAPI',2,0),(2,'VoxForge Lab Input','Windows WASAPI',0,2),(3,'Physical microphone','Windows WASAPI',2,0)]
        self.assertEqual(v.select(rows,1,2),(rows[0],rows[1]))
        for a,b in ((3,2),(2,1),(1,1),(0,2)):
            with self.assertRaises(ValueError):v.select(rows,a,b)
    def test_no_default_or_open_after_device_change(self):
        class Audio:
            def __init__(self):self.calls=0
            def query_hostapis(self):return [{'name':'Windows WASAPI'}]
            def query_devices(self):
                self.calls+=1
                return [{'name':'VoxForge Lab Microphone' if self.calls==1 else 'Physical mic','hostapi':0,'max_input_channels':2,'max_output_channels':0},{'name':'VoxForge Lab Input','hostapi':0,'max_input_channels':0,'max_output_channels':2}]
            def check_input_settings(self,**kw):self.inp=kw
            def check_output_settings(self,**kw):self.out=kw
            def RawStream(self,**kw):raise AssertionError('must not open')
        with self.assertRaises(ValueError):v.run(Audio(),0,1)
    def test_actual_callback_contract_mock(self):
        class Stop(Exception):pass
        class Abort(Exception):pass
        class Audio:
            CallbackStop=Stop;CallbackAbort=Abort
            def query_hostapis(self):return [{'name':'Windows WASAPI'}]
            def query_devices(self):return [{'name':'VoxForge Lab Microphone','hostapi':0,'max_input_channels':2,'max_output_channels':0},{'name':'VoxForge Lab Input','hostapi':0,'max_input_channels':0,'max_output_channels':2}]
            def check_input_settings(self,**kw):pass
            def check_output_settings(self,**kw):pass
            def RawStream(self,**kw):
                self.kw=kw
                class Stream:
                    def __enter__(self):
                        old=bytes(v.BLOCK*4)
                        for _ in range(v.TOTAL//v.BLOCK):
                            out=bytearray(v.BLOCK*4)
                            try:kw['callback'](old,out,v.BLOCK,None,False)
                            except Stop:kw['finished_callback']();return self
                            old=bytes(out)
                        raise AssertionError('did not stop')
                    def __exit__(self,*exc):pass
                return Stream()
        a=Audio();report=v.run(a,0,1);self.assertTrue(report['pass'],report)
        self.assertEqual(report['channels'][0]['lag_ms'],10.)
        self.assertEqual(a.kw['device'],(0,1))
if __name__=='__main__':unittest.main()
