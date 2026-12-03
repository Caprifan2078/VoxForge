# VoxForge

Free, local-first voice processing for Windows and Android.

## Status
This repository is being initialized from the existing 0.29 Live Precision source archive. Until the source import is complete, this is a build bootstrap, not the complete application.

- Priority: first installable Android debug APK and Windows test build.
- Existing release: native C++ DSP, live monitoring, 164 DSP presets, experimental local AI transport.
- Next technical evaluations: RNNoise, Oboe, Signalsmith Stretch, ONNX Runtime. No claim of implementation until build and audio tests pass.

## Source import
Upload the prepared `VoxForge-source.zip` to the root of this repository. The build workflow extracts it, builds the Android and Windows targets independently and publishes their test artifacts under Actions. The original source archive remains the source of truth until import is verified.

Android debug APK is for personal testing only. Real-device microphone and latency tests remain necessary.
