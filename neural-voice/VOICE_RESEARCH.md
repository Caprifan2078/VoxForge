# Voice conversion research — 2026-12-05

## Decision
Keep Classic DSP model-free. Existing OpenVoice V2 is a compact reference baseline, not a low-latency solution. Separate identity similarity, clarity, naturalness and latency. Fictional presets are illustrative DSP styles, not verified character identities. Use only permitted reference voices; do not bundle unlicensed real-person voice models.

## Candidates and evidence
- RT-VC (ACL 2025): articulatory content separation plus DDSP vocoder. Authors report 61.4 ms CPU latency in their setup. Source: https://aclanthology.org/2025.acl-demo.37/ ; implementation https://github.com/Berkeley-Speech-Group/RT-VC . Verify code and checkpoint terms, runtime and Russian support before adoption.
- MeanVC2 (2026): streaming recognition/synthesis with timbre tokens and future-receptive chunks. Authors report 110 ms first-packet pipeline latency, not Windows microphone round-trip. Source: https://github.com/ASLP-lab/MeanVC2 ; preprint https://arxiv.org/abs/2606.09050 . Verify weights and deployment terms; benchmark CPU and Android separately.
- Seed-VC: diffusion-based reference conversion; upstream reports better speaker similarity and WER than baselines in its study. The example RTX 3060 laptop configuration is 430 ms total latency, 150 ms processing per 180 ms chunk. Not a CPU/Android promise. https://arxiv.org/abs/2411.09943 ; https://github.com/Plachtaa/seed-vc .
- RVC and RMVPE: learned content representation and pitch extraction; useful for authorized trained voices. https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI .
- w-okada: useful real-time transport UX and chunk/context controls. https://github.com/w-okada/voice-changer .
- Evaluation review: ASR error, F0/energy and listening measures capture different phenomena; no acoustic metric alone demonstrates naturalness or identity. https://www.frontiersin.org/journals/signal-processing/articles/10.3389/frsip.2024.1339159/full .

## Reproducible comparison
Use same held-out Russian and English utterances, authorized target references, same input level and recorded environment. Record model/revision/license, hardware, runtime, precision and buffer configuration. Keep source/target speaker splits distinct. Report paired ASR baseline and delta WER (exclude baseline WER >25% before comparing engines), independent speaker similarity with a separately trained verifier, blinded naturalness and similarity listening ratings, F0 diagnostics, clipping, duration mismatch, dropout, peak RSS, CPU/GPU, p50/p95/p99 per-block time and measured acoustic round-trip. Never equate first-packet or inference times with end-to-end hardware latency. Do not rank engines if common evidence is missing.
First compare on Windows CPU, then GPU where available, then Android actual devices; keep Classic unaffected. Proposed project targets (not measurements): p95 DSP compute <5 ms per 10 ms block; neural p95 <80% of hop and no dropouts in 30-minute test. Measure output latency independently.
The new engine_comparison.py accepts a JSON array with id, source, reference, text (Russian ground truth), and outputs mapping engine names to local mono PCM16 WAV files. It reports paired ASR and acoustic diagnostics with strict matched cases; it does not run other engines or measure identity. Example:
```json
[{"id":"ru-01","source":"source.wav","reference":"reference.wav","text":"проверка голоса","outputs":{"openvoice":"output-a.wav","candidate":"output-b.wav"}}]
```
```sh
python neural-voice/engine_comparison.py --manifest cases.json --asr vosk-model-small-ru-0.22 --report comparison.json
```
Use current QA dependencies (NumPy, SciPy, Praat, Vosk). No external audio upload. Human listening and independent verifier are separate future gates. No new candidate is claimed integrated or benchmarked.

## Competitor follow-up
Voicemod VoiceLab provides independent real-time effects and self-monitoring (https://support.voicemod.net/hc/en-us/articles/360014369639-VoiceLab-How-does-it-work). w-okada exposes chunk, crossfade and RVC protect controls (https://github.com/w-okada/voice-changer/blob/master/tutorials/tutorial_rvc_en_latest.md). Seed-VC publishes real-time model tradeoffs (https://github.com/Plachtaa/seed-vc). OpenVoiceChanger documents silence saving and selectable F0 methods (https://github.com/sioaeko/OpenVoiceChanger). These features are documented by vendors, not independently benchmarked here. This change implements bounded native echo and short room reflections, per-effect state isolation and a 10 ms effect-transition ramp. No new neural model or claim of improved speaker similarity. Native and Android regression coverage expanded; subjective audition remains required.
