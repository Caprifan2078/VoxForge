import unittest
from unittest.mock import MagicMock,Mock,patch
import threading
import live

class AuditionCancellationTests(unittest.TestCase):
    def setUp(self):
        self.audio=MagicMock();self.audio.PortAudioError=RuntimeError
        self.cancel=threading.Event();self.preset=('Original',0,0,0,0,0)
        self.pcm=b'\x10\x01'*480
        self.audio.RawInputStream.return_value.__enter__.return_value.read.return_value=(self.pcm,False)
        self.audio.RawOutputStream.return_value.__enter__.return_value.write.return_value=False
    def run_audition(self,source=None,check=lambda:None):
        with patch.object(live,'load_clip',return_value=self.pcm,create=True),patch.object(live,'render_clip',return_value=self.pcm,create=True):
            return live.quick_audition(None,self.preset,None,.25,source,1,2,self.cancel.is_set,audio=self.audio,check=check)
    def test_cancel_during_input_probe_never_opens_mic(self):
        self.audio.check_input_settings.side_effect=lambda **kw:self.cancel.set()
        with self.assertRaises(InterruptedError):self.run_audition()
        self.audio.RawInputStream.assert_not_called()
        self.audio.RawOutputStream.assert_not_called()
    def test_input_changed_during_probe(self):
        check=Mock(side_effect=[None,RuntimeError('route changed')])
        with self.assertRaisesRegex(RuntimeError,'route changed'):self.run_audition(check=check)
        self.audio.RawInputStream.assert_not_called()
    def test_output_changed_during_probe(self):
        check=Mock(side_effect=[None,RuntimeError('route changed')])
        with self.assertRaisesRegex(RuntimeError,'route changed'):self.run_audition('sample.wav',check)
        self.audio.RawOutputStream.assert_not_called()
    def test_cancel_during_final_playback_write_aborts(self):
        stream=self.audio.RawOutputStream.return_value.__enter__.return_value
        def write(block):self.cancel.set();return False
        stream.write.side_effect=write
        with self.assertRaises(InterruptedError):self.run_audition('sample.wav')
        stream.abort.assert_called_once_with()
    def test_cancel_during_final_record_read_aborts(self):
        stream=self.audio.RawInputStream.return_value.__enter__.return_value
        reads=0
        def read(n):
            nonlocal reads
            reads+=1
            if reads==300:self.cancel.set()
            return self.pcm,False
        stream.read.side_effect=read
        with self.assertRaises(InterruptedError):self.run_audition()
        stream.abort.assert_called_once_with()
        self.audio.RawOutputStream.assert_not_called()
    def test_successful_sample(self):
        stream=self.audio.RawOutputStream.return_value.__enter__.return_value
        stream.write.return_value=False
        self.assertEqual(self.run_audition('sample.wav'),{'seconds':.01,'input_peak':None})
        stream.abort.assert_not_called()
    def test_helium_trial_same_source_ab(self):
        old=('Гелий',4,10,5.5,0,0);new=('Гелий · проба',4,10,2.5,0,0)
        with patch.object(live,'load_clip',return_value=self.pcm),patch.object(live,'render_clip',return_value=self.pcm) as render:
            result=live.quick_audition(None,old,None,.25,'sample.wav',1,2,self.cancel.is_set,
                                       audio=self.audio,comparison=new,comparison_kind='variant')
            self.assertEqual(render.call_count,2)
            self.assertEqual(render.call_args_list[0].args[1],render.call_args_list[1].args[1])
            self.assertAlmostEqual(result['comparison_seconds'],.62)
            self.audio.RawInputStream.assert_not_called()
    def test_helium_wrong_comparison_rejected(self):
        old=('Гелий',4,10,5.5,0,0);other=('Йода · проба',4,10,2.5,0,0)
        with self.assertRaises(ValueError):
            live.quick_audition(None,old,None,.25,'sample.wav',1,2,self.cancel.is_set,
                                audio=self.audio,comparison=other,comparison_kind='variant')
        self.audio.RawOutputStream.assert_not_called()
if __name__=='__main__':unittest.main()
