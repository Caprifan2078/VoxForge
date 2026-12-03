# VoxForge Android technology lab

A separate experimental application (package org.voxforge.lab), not the full VoxForge 0.29 desktop/mobile source. It uses actual RNNoise classic v0.1.1 and Signalsmith Stretch, pinned to exact commits, to test their integration with 48 kHz PCM16 audio. Monitoring routes include wired/USB headsets and experimental Bluetooth A2DP/BLE headsets; physical routing and latency remain unverified. Bluetooth adds transport latency. No Internet permission, no recording, no background capture, no celebrity voice models. Android AudioTrack is the output backend. Input defaults to AudioRecord, with optional Oboe 1.10.0 callback capture and bounded SPSC queue. If Oboe initialization fails, AudioRecord fallback is explicitly shown. Oboe physical device latency is not verified.

Modes: dry control, RNNoise, pitch with formant compensation, combined, plus experimental 40 ms spectral-window fast pitch and combined modes. Pitch changes live. Changing engines requires a restart. The app displays DSP time per 10 ms frame and estimated algorithm delay, not microphone-to-ear latency. Start with low volume. No guarantee of headset routing after hardware changes; the app explicitly silences and stops when the route is lost.

Build:
- bash android-lab/prepare_deps.sh
- cmake -S android-lab/native -B build-lab -DCMAKE_BUILD_TYPE=Release
- cmake --build build-lab --parallel 2 && ctest --test-dir build-lab --output-on-failure
- gradle -p android-lab :app:assembleDebug :app:lintDebug

Third-party licenses copied into app assets by prepare_deps.sh. The host test checks bit-exact bypass, pitch frequency, bounded output, 15000 processed frames and invalid pitch. It is not a subjective speech-quality evaluation. The original source-archive build workflow is unchanged.

0.2: independent formant control and an aligned dry/wet RNNoise mix. No new voice presets. The host test includes zero-mix alignment and an audible-signal difference for formant parameters.

0.3: optional Oboe microphone capture (output remains AudioTrack), 4096-sample SPSC ring, concurrent million-sample FIFO test, explicit overflow failure, no background capture.

QA: synthetic Russian speech plus fixed noise and hum is rendered by the actual C++ processor; artifacts include aligned WAV comparisons and scale-invariant SDR for noise-only modes. Android emulator smoke checks activity launch/relaunch and captures UI; it does not measure live microphone behavior.

0.4: route-loss latch prevents accidental re-enable after unplug; per-frame gain and noise-mix interpolation; reset controls; retry only transient Maven/transport failures. Physical route-switch testing remains required.

0.4 follow-up: transport controls moved above the sliders, inactive parameters disabled, accessibility labels added. Native test checks the actual sample-by-sample wet/dry ramp. Hardware volume updates are serialized against route loss and manual stop. Emulator test also checks the no-headphone start path; no claim of physical audio routing.

0.5: separate Studio Activity, maximum 30-second local recording, no simultaneous playback and microphone capture, offline DSP render with declared delay compensation, original/result playback and explicit WAV export. Temporary files in app cache, deleted on orderly activity destruction. No claim of physical capture verification.

Android instrumentation tests the actual packaged JNI library on the emulator (six modes, 1500 frames, exact dry PCM and WAV render), plus Studio navigation screenshot. This test deliberately does not access the microphone or speakers.

0.5.1: Android 64-bit native load segments must be 16 KiB aligned; CI checks ELF headers and APK zip alignment. This is a package compatibility check, not a physical 16 KiB device test.

0.6: SAF import of PCM16 mono/stereo WAV at 44.1 or 48 kHz (30 s maximum); rational 160/147 windowed-sinc resampling; previous recording preserved on rejected or cancelled import. CI explicitly recovers only the observed Pixel Launcher ANR, not app crashes.

0.7: named voice gallery, twelve actual synthesized DSP previews, selection passed to Studio, advanced sliders collapsed, three distinct post-effects (ring modulation, radio, sample/bit reduction). These are DSP styles, not cloned or learned speaker identities.

0.8: pinned transport and selected-voice preview, scrollable gallery, search, persistent favorites, four additional DSP styles, 16 bundled previews. UI checks use stable resource IDs rather than case-sensitive button text.

0.8.1: Studio can import and automatically process the bundled sample without microphone access; result identity stays visible after editing controls. Advanced Studio settings collapsed. Android instrumentation opens all bundled WAV previews and checks durations; emulator adds favorite and sample workflow checks.

0.9: experimental adaptive formant-base modes (existing fixed modes retained); bounded local Android MediaCodec compressed audio import in addition to strict PCM WAV. Supports decoded mono/stereo PCM16 at 44.1/48 kHz, max 30 s and 16 MiB source. MP3/AAC fixture decoding and frequency checks run on emulator. No RVC model yet.

0.9 follow-up: compact transport and search, themed action buttons; synthetic harmonic-envelope A/B benchmark at 100/160/240/320 Hz and ±5 semitones. Fixed formants remain the default pending evaluation.

0.9.1: port of VoxForge 0.30's anti-alias normalized-autocorrelation pitch estimator, used for two additional experimental formant modes. Confident estimates are smoothed, unvoiced frames use a bounded fallback, no extra audio buffer delay. The comparison renderer uses a fixed random seed for reproducibility. The existing fixed modes remain default.

0.9.1 follow-up: experimental tracked formants compare interpolated autocorrelation peaks with a tighter tolerance to reduce octave errors on dominant second harmonics. Invalid samples are sanitized before anti-alias filtering. Adds 324 frequency/noise cases, 20 harmonic cases and invalid-sample recovery to the native regression suite. Synthetic fixtures do not establish natural-speech quality; fixed modes remain the default.

0.9.1 import hardening: cancellation checked during large RIFF metadata skips, trailing chunks and direct 48 kHz PCM writes. Resampling consumes the logical decoded sample count without allocating a redundant full-size array. JVM regression fixtures check early cancellation and isolation from unused decoder buffer tails.

0.9.1 Studio hardening: new recordings and imports stage a separate PCM/WAV pair, retaining the current recording and processed result until the new pair is successfully finalized. Failed or cancelled candidates are discarded. JVM tests exercise 100 discarded candidates and one retained take; microphone failure and lifecycle behavior still require Android device verification.

0.9.1 catalog: local RU/EN voice search supports mixed-language terms, punctuation, Russian ё/е equivalence and curated technical aliases. The gallery displays a result count and distinguishes an empty favorites filter. All 16 DSP presets and IDs are preserved. JVM regression includes 160000 repeated lookups; screenshots and physical-device UX remain to be checked.

0.10 experimental neural Studio: actual pretrained Silero VAD v6.2 (MIT) plus ONNX Runtime Android 1.27.0. SHA-256 verified bundled model, 48 kHz to 16 kHz anti-alias FIR, recurrent state and 64-sample context, offline speech-aware pause attenuation with 224 ms padding, -18 dB floor and smooth ramps. Original and timing stay intact; no confident speech or cancelled jobs leave the existing result alone. Android instrumentation runs the actual bundled model, checks speech/silence discrimination, deterministic reset, cancellation and WAV duration. No RVC or speaker identity conversion, no claim of LIVE inference or physical-device performance. Native APK alignment checks include ONNX libraries.

0.10 QA: the desktop Java ONNX package is tested with the same NeuralSpeech implementation before Android build. ONNX notices are extracted from the corresponding desktop package or exact upstream release source, not assumed present in the Android AAR.

0.10 Studio: adjustable pause attenuation 0–30 dB, asymmetric smooth gain ramps, estimated speech and attenuated-pause durations after processing. Pure JVM speech-mask tests cover 84 length/strength combinations including 30-second input, exact preservation of detected speech, padding and cancellation. The model still needs confirmed actual inference and Android validation.

0.10 CI: after one successful host ONNX execution, a separate run hit Maven HTTP 429. Cache the pinned JVM runtime and notice wheel, back off on temporary download failures, and transfer validated model/license assets to the Android job instead of downloading them twice. SHA-256 remains mandatory in both jobs.

Desktop LIVE lab: separate experimental Windows/Linux frontend uses the same native DSP through an exported C ABI; explicit microphone/output selection, eight presets, smooth gain and optional external virtual cable. Separate Linux/Windows CI verifies native PCM behavior. Not a system driver, not yet physical-device verified.

0.10 end-to-end neural QA: stable resource IDs and emulator UI workflow import the bundled recording, press the real neural processing button, verify speech/pause statistics and enabled result playback, and capture a screenshot. Instrumentation logs actual model inference probabilities and elapsed time explicitly. No physical microphone verification yet.

0.10 compact Studio ordering: render result and playback controls precede the experimental neural tools so the primary result is easier to reach. A previous emulator run passed JNI but failed the one-shot visible-text assertion after the new controls expanded the page. The replacement scrolls in both directions and polls actual sample and neural completion; this does not suppress app errors or assert success before the result is available.
