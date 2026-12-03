# VoxForge Desktop LIVE lab
Independent experimental Windows/Linux frontend using the existing C++ RNNoise and Signalsmith engine. Not the full archived desktop 0.30 app and not an independent virtual audio driver.
- On Windows install Python 3.12, then `python -m pip install -r requirements.txt`; run `start.cmd`.
- Choose a physical microphone, and a separate output from the same host API. Use headphones or an installed virtual audio cable. No automatic fallback to speakers.
- With VB-CABLE: choose CABLE Input as VoxForge output and CABLE Output as microphone in Discord/OBS. Install the external driver from its official vendor; it is not redistributed here.
- Eight presets, local 48 kHz mono capture, mono/stereo output, smooth volume, DSP latency and callback error counters. Stop before changing presets or devices.
- CI tests 10 native DSP modes through the C ABI, 200 blocks per mode, bounds, stereo, gain and invalid inputs. Physical audio routing, callback latency, real microphone, GUI interaction and compatibility with Discord/OBS still require real hardware.
- The prototype uses Python/PortAudio callback transport and is not guaranteed hard real-time. No RVC conversion in this frontend. No packaged standalone EXE yet.
