"""Phase-preserving spectral blend tests; no model weights or audio devices."""
import unittest
import numpy as np
from voice_converter import mix_rendered_spectral, RATE


class SpectralBlendTests(unittest.TestCase):
    def setUp(self):
        t=np.arange(RATE*2,dtype=np.float32)/RATE
        self.source=(.12*np.sin(2*np.pi*180*t)+.04*np.sin(2*np.pi*360*t)).astype(np.float32)

    def test_zero_mix_is_exact_source(self):
        result=mix_rendered_spectral(self.source,-self.source,0.)
        np.testing.assert_array_equal(result,self.source)

    def test_identical_signals_reconstruct_for_all_mix_ratios(self):
        for ratio in (0.0,.25,.5,.75,1.0):
            with self.subTest(ratio=ratio):
                result=mix_rendered_spectral(self.source,self.source,ratio)
                np.testing.assert_allclose(result,self.source,rtol=0,atol=2e-6)

    def test_opposite_waveform_phase_does_not_cancel(self):
        # A naive waveform crossfade would erase this signal at 50% wet.
        result=mix_rendered_spectral(self.source,-self.source,.5)
        np.testing.assert_allclose(result,self.source,rtol=0,atol=2e-6)
        self.assertGreater(float(np.sqrt(np.mean(result**2))),.05)

    def test_magnitude_interpolation_with_source_phase(self):
        result=mix_rendered_spectral(self.source,2*self.source,.5)
        np.testing.assert_allclose(result,1.5*self.source,rtol=1e-5,atol=2e-6)

    def test_peak_is_bounded_and_output_is_finite(self):
        loud=self.source*8
        result=mix_rendered_spectral(loud,loud,.5)
        self.assertTrue(np.isfinite(result).all())
        self.assertLessEqual(float(np.max(np.abs(result))),.980001)

    def test_invalid_shapes_values_and_mix_are_rejected(self):
        bad=((self.source[:,None],self.source),
             (self.source,self.source[:-1]),
             (self.source,np.full_like(self.source,np.nan)),
             (np.array([],dtype=np.float32),np.array([],dtype=np.float32)))
        for x,y in bad:
            with self.subTest(shape=(x.shape,y.shape)):
                with self.assertRaises(ValueError):mix_rendered_spectral(x,y,.5)
        for ratio in (-.01,1.01,float("nan"),True):
            with self.subTest(ratio=ratio):
                with self.assertRaises(ValueError):mix_rendered_spectral(self.source,self.source,ratio)


if __name__=="__main__":
    unittest.main()
