import threading
import unittest
from unittest.mock import patch
from live import Live,LiveShutdownError
from native import FRAME

class FakeEngine:
    def __init__(self,*args):self.closed=False;self.delay_ms=0
    def close(self):self.closed=True

class Stream:
    def __init__(self,fail_close=False,fail_start=False,fail_abort=False):
        self.fail_close=fail_close;self.fail_start=fail_start;self.fail_abort=fail_abort
        self.active=False;self.closes=0;self.strict=[]
    def start(self):
        if self.fail_start:raise RuntimeError("start failed")
        self.active=True
    def abort(self,ignore_errors=True):
        self.strict.append(ignore_errors)
        if self.fail_abort:raise RuntimeError("abort failed")
        self.active=False
    def close(self,ignore_errors=True):
        self.strict.append(ignore_errors);self.closes+=1
        if self.fail_close:raise RuntimeError("close failed")
        self.active=False

class Audio:
    class CallbackAbort(Exception):pass
    def __init__(self,main,monitor=None):self.main=main;self.monitor=monitor;self.opens=0
    def RawStream(self,**kw):self.opens+=1;return self.main
    def RawOutputStream(self,**kw):return self.monitor

class ShutdownTests(unittest.TestCase):
    def make(self,audio,monitor=None,route_guard=None):
        with patch("live.Engine",FakeEngine):
            return Live("unused",0,1,1,(0,0,0,0,.5),0,monitor=monitor,audio=audio,route_guard=route_guard)
    def test_strict_success_idempotent(self):
        s=Stream();live=self.make(Audio(s))
        live.close();live.close()
        self.assertEqual(s.strict,[False,False])
        self.assertEqual(s.closes,1);self.assertTrue(live.engine.closed)
    def test_abort_failure_close_success(self):
        s=Stream(fail_abort=True);live=self.make(Audio(s))
        live.close();self.assertTrue(live.engine.closed)
        self.assertEqual(s.strict,[False,False])
    def test_close_failure_quarantines(self):
        s=Stream(fail_close=True,fail_abort=True);live=self.make(Audio(s))
        with self.assertRaises(LiveShutdownError) as err:live.close()
        self.assertIs(err.exception.owner,live)
        self.assertIs(live.stream,s);self.assertFalse(live.engine.closed)
        self.assertTrue(live.stop_event.is_set())
        out=bytearray([255])*(FRAME*2)
        with self.assertRaises(Audio.CallbackAbort):live.callback(bytes(FRAME*2),out,FRAME,None,False)
        self.assertFalse(any(out))
        with self.assertRaises(LiveShutdownError):live.close()
        self.assertEqual(s.closes,1)
    def test_main_failure_still_closes_monitor(self):
        s=Stream(fail_close=True);m=Stream()
        live=self.make(Audio(s,m),monitor=(2,1))
        with self.assertRaises(LiveShutdownError):live.close()
        self.assertIsNone(live.monitor_stream)
        self.assertEqual(m.closes,1);self.assertFalse(live.engine.closed)
    def test_failed_start_retains_owner(self):
        s=Stream(fail_close=True,fail_start=True)
        with self.assertRaises(LiveShutdownError) as err:self.make(Audio(s))
        live=err.exception.owner
        self.assertTrue(live.stop_event.is_set());self.assertFalse(live.engine.closed)
        self.assertIs(live.stream,s)
    def test_monitor_cleanup_failure_prevents_capture(self):
        m=Stream(fail_close=True,fail_start=True);a=Audio(Stream(),m)
        with self.assertRaises(LiveShutdownError) as err:self.make(a,monitor=(2,1))
        live=err.exception.owner
        self.assertEqual(a.opens,0);self.assertIs(live.monitor_stream,m)
        self.assertFalse(live.engine.closed);self.assertTrue(live.stop_event.is_set())
    def test_monitor_close_failure_retains_engine(self):
        s=Stream();m=Stream(fail_close=True);live=self.make(Audio(s,m),monitor=(2,1))
        with self.assertRaises(LiveShutdownError):live.close()
        self.assertIsNone(live.stream);self.assertFalse(live.engine.closed)
        self.assertIs(live.monitor_stream,m)
    def test_expired_guard_silences_callback(self):
        now=[10.]
        checks=[]
        with patch("live.time.monotonic",side_effect=lambda:now[0]):
            live=self.make(Audio(Stream()),route_guard=lambda:checks.append(now[0]))
            self.assertEqual(len(checks),3)
            now[0]=12.01
            out=bytearray([255])*(FRAME*2)
            with self.assertRaises(Audio.CallbackAbort):live.callback(bytes(FRAME*2),out,FRAME,None,False)
            self.assertFalse(any(out));self.assertTrue(live.stop_event.is_set())
            self.assertIsNotNone(live.health()[0])
            self.assertEqual(len(checks),3)
            live.close()
    def test_health_guard_failure_sticky(self):
        now=[10.];checks=[]
        def check():
            checks.append(now[0])
            if now[0]>10.:raise ValueError("device changed")
        with patch("live.time.monotonic",side_effect=lambda:now[0]):
            live=self.make(Audio(Stream()),route_guard=check)
            now[0]=10.8
            self.assertIn("device changed",live.health()[0])
            self.assertTrue(live.stop_event.is_set())
            self.assertIn("device changed",live.health()[0])
            self.assertEqual(len(checks),4)
            live.close()
    def test_guard_slow_start_never_opens(self):
        now=[10.]
        def check():now[0]+=2.1
        a=Audio(Stream())
        with patch("live.time.monotonic",side_effect=lambda:now[0]):
            with self.assertRaisesRegex(RuntimeError,"(?i)истекло"):
                self.make(a,route_guard=check)
        self.assertEqual(a.opens,0)
if __name__=="__main__":unittest.main()
