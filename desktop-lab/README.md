# VoxForge Desktop LIVE lab
Independent experimental Windows/Linux frontend using the existing C++ RNNoise and Signalsmith engine. Not the full archived desktop 0.30 app and not an independent virtual audio driver.
- On Windows install Python 3.12, then `python -m pip install -r requirements.txt`; run `start.cmd`.
- Choose a physical microphone, and a separate output from the same host API. Use headphones or an installed virtual audio cable. No automatic fallback to speakers.
- With VB-CABLE: choose CABLE Input as VoxForge output and CABLE Output as microphone in Discord/OBS. Install the external driver from its official vendor; it is not redistributed here.
- Eight presets, local 48 kHz mono capture, mono/stereo output, smooth volume, DSP latency and callback error counters. Stop before changing presets or devices.
- CI tests 10 native DSP modes through the C ABI, 200 blocks per mode, bounds, stereo, gain and invalid inputs. Physical audio routing, callback latency, real microphone, GUI interaction and compatibility with Discord/OBS still require real hardware.
- The prototype uses Python/PortAudio callback transport and is not guaranteed hard real-time. No RVC conversion in this frontend. No packaged standalone EXE yet.

## Portable Windows build
CI now also attempts to package a directory-based portable Windows EXE via PyInstaller, with native DSP and PortAudio. Extract the entire ZIP (including `_internal`) and run `VoxForge-LIVE.exe`; no separate Python installation should be needed. The packaged self-test exercises the DLL, host API discovery and Tk initialization without microphone capture. The EXE remains unsigned and hardware routing is not yet verified.

Custom voices: create a named preset from pitch, formants, noise mix and the selected preset effect; uses the fixed hybrid DSP engine. Saved atomically in local user config. Soundboard: one imported PCM16 48 kHz WAV mono/stereo up to 10 seconds; mixed into the selected LIVE output with bounded volume, edge fades and saturation. No direct playback through an unrelated device; no physical routing test yet. Four feature tests include 2,000 start/mix/stop cycles on both desktop CI platforms.

Master output volume controls microphone and Soundboard together. At zero, clip playback advances silently; the clip gain remains a separate relative control. Verify both mono and stereo outputs on real hardware before deployment.

## LIVE Studio layout experiment
Visible voice library, separate physical microphone/output selectors with system default labels, explicit Discord cable pairing, mic activity and input peak meter, master volume percentage, and compact Soundboard. The microphone remains closed until explicit Start and safe output confirmation. The packaged self-test now opens the real window and checks controls at 820×610 and 940×650. Physical audio routing and end-to-end delay still require device tests.

Audio route memory: the last successfully started microphone/output pair is stored locally by exact name, API and capabilities. If a device is missing or ambiguous, select it again. The safe-output confirmation always resets; microphone never starts automatically.

In the full portable Windows package, the header mode button opens the other bundled application only when idle and then closes this window. Standalone packages require the sibling application; no microphone starts automatically.

F1–F12 select the first twelve built-in processed voices while the LIVE Studio window has focus. Keys are shown in the catalog. No global hotkeys and no automatic microphone start; modal dialogs and incompatible active modes are guarded.

20 LIVE presets: added original cave-dweller, ancient sage, space helmet and wizard effects. These are DSP character styles, not cloned actor voices. F1–F12 retain their previous mapping.

## Classic-first correction
Built-in pitch/character effects use Signalsmith PitchFast (mode 4) without RNNoise. Original is dry; Clean is explicitly RNNoise. Custom presets opt into RNNoise only with nonzero noise suppression. Saved custom presets retain existing settings. If multiple VB-CABLE pairs are available, explicitly select the wanted playback endpoint before clicking Configure Discord. XLR/USB input remains a physical recording endpoint; hardware loopback must be selected manually. Actual audio quality, end-to-end delay, and interface/Discord compatibility still need hardware verification.

## Voice studio: preview and mixer
The Classic/Characters/My library filter preserves F1–F12. The two-layer mixer runs two independent PitchFast engines with equal declared DSP latency, then combines PCM with bounded convex weights. It is not a chain of effects, and adds CPU load. Desktop Hear Myself uses explicitly chosen recognized headphones on the selected API; the Discord route is restored when stopped, with safety confirmation reset. Android LIVE is headphone monitoring, not a system-wide microphone. Character presets are generic stylizations, not celebrity voice clones. No hardware or listening verification yet.

## Fictional character styles
19 additional local DSP presets: 17 fictional-character inspirations and two generic political-satire speaking styles. Names indicate inspiration only, not authentic or licensed actor models. Grouped by film, cartoons, anime, games and parody; no real-person voice model is bundled. Native QA checks every desktop preset for bounded nonzero distinct output, and Android packages a rendered example for each voice.

Android LIVE now permits switching presets that share the active native DSP mode, while incompatible cards remain disabled. The UI publishes immutable parameter snapshots so the audio thread reads one coherent preset per frame; changing native engine mode still requires stop. Windows native QA now exercises two simultaneous engines and the actual PCM mixer for 3,000 blocks (30 seconds of signal, mono/stereo), reports compute timing, checks endpoints, gain bounds and stereo consistency. No hardware round-trip or subjective similarity claim.

## Dual output monitoring (experimental)
Before LIVE, select the primary output (e.g. VB-CABLE Input), then use Монитор to explicitly confirm separate headphones on the same host API. The second RawOutputStream plays the actual processed mix at half the primary digital amplitude, with a two-block prime and six-block bounded queue (20–60 ms queue scale, not measured latency). No automatic fallback or persistent monitor device. Monitor underflow is silent and reprimes; overflow discards oldest audio. Clock drift is not compensated by resampling; physical driver compatibility, acoustic feedback safety and end-to-end delay must be tested. The separate stream never invokes the DSP twice. Python callbacks are best effort, not hard real-time. Design references: https://python-sounddevice.readthedocs.io/en/latest/api/raw-streams.html and https://github.com/PortAudio/portaudio/wiki/BufferingLatencyAndTimingImplementationGuidelines .

Desktop voice search supports Cyrillic/Latin aliases for built-in character styles, multiword queries and ё/е normalization. Search is frozen while a microphone stream runs; keyboard presets F1–F12 restore the full catalog, and filtering does not activate the microphone. Packaged GUI self-test covers an alias, empty results and shortcut recovery. Monitor transport exceptions now disable the secondary stream rather than abort the primary DSP path.

LIVE mixer balance can now be changed on Windows and Android after starting with a selected second voice; 0–100% slider, one-block (10 ms) sample-level interpolation, no device restart. Both engines remain running even at 0% to retain continuity. Choosing a different second engine or enabling an unconfigured mixer still requires stop. Stress tests now cover ramp endpoints and stereo matching with actual native audio. Physical listening remains unverified.

Desktop filtering is now available while LIVE is running. Searching or browsing a category never applies a voice automatically; the active voice remains visible in the status label even if hidden by the filter. Explicit selection still checks compatible engine modes. Packaged GUI smoke tests cover empty results, hidden active voice, category browsing, compatible selection and rejected mode changes. This supersedes the earlier freeze-search note.

## Distinct character DSP layers
Vader-style and Optimus-style presets now use separate native effects (10 and 11) rather than the shared aggressive ring-modulation effect. The helmet layer uses a direct path, band coloration and a 6.6 ms reflection; the metallic layer uses a direct path, filtered 4.8 ms comb reflection and mild modulation. Both preserve a direct speech component and are preallocated, without extra capture buffering or synthetic actor samples. Existing effect IDs and preset counts unchanged. Native tests compare harmonic retention against the generic ring filter and stress 1,600 rapidly changing/silent blocks; these are synthetic diagnostics, not measured identity or naturalness. Android and Windows rebuild and generate previews through existing workflows.

The reproducible speech evaluation now exports three matched WAVs per character (pitch-only, previous generic ring, new dedicated layer) and reports sample count, declared latency, RMS, peak and SI-SDR relative to pitch-only audio. These are auditable A/B fixtures, not a subjective likeness score. They are included in the existing VoxForge-Lab-Speech-Evaluation artifact.

Desktop voice controls: local favorite names are stored atomically in favorites.json; a separate favorites filter and star action work during LIVE without selecting another voice. The main panel includes pitch/formant sliders and preset reset. Adjustments update one settings tuple, keep the current voice through filters, and seed custom preset creation. Dry/clean modes disable tuning. Selecting another voice resets the temporary adjustments; saving a custom preset persists them. GUI smoke covers the controls and filtering. No claim of subjective UI quality or visual screenshot review.

The audio transport was separated into live.py (no Tk dependency), with the actual audio backend passed by the GUI. A device-free integration test drives 1,000 blocks through the production callback, actual native engine and secondary monitor, then injects monitor failure, invalid frame size and primary-device startup failure. Verifies secondary failure does not interrupt main output, abort silences the buffers and all opened streams close. This simulates the driver, not a physical audio interface. The portable and source kit workflows include the new module.

WAV-test renders an existing 48 kHz PCM16 mono/stereo WAV (up to 10 seconds) using the selected voice, temporary pitch/formants, gain and optional Classic mixer. No microphone or audio device opens. Declared DSP delay is compensated, output duration matches source; stereo is downmixed and effect tails after the original duration are cropped. Output is an atomic separate mono WAV; source cannot be overwritten. Use a media player for playback. Native regression exercises dry exactness, muted output, two-engine mix, non-frame-aligned duration, invalid input and transactional export. Not a real-time or listening-quality claim.
