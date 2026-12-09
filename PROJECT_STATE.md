# VoxForge — engineering checkpoint (2026-12-08)

Goal: local Windows/Android voice processing, Classic DSP and experimental Neural, with explicit device routing and safe local audition. No automatic driver installation, no changes to main, no production release.

## Exact evidence

| Area | Source | CI / evidence |
|---|---|---|
| Classic + Neural Windows kit | 2fa745eba62f545ac31c1da9b7c772fb119a6cb4 | [successful build](https://github.com/Caprifan2078/VoxForge/actions/runs/47720531677), [kit](https://github.com/Caprifan2078/VoxForge/actions/runs/47720531677/artifacts/16018685875) |
| APO repeat-attach validation | e6a8214c0212d0d0d4b247d2f062bc5c36fbeb7c | [successful Windows CI](https://github.com/Caprifan2078/VoxForge/actions/runs/48116297593) |
| WASAPI audition: 25% amplitude, 10 ms fades | d64069393219122483481f32ca233d3cd467ff06 | [successful Windows CI](https://github.com/Caprifan2078/VoxForge/actions/runs/48117588114), [controller preview](https://github.com/Caprifan2078/VoxForge/actions/runs/48117588114/artifacts/16191584230) |
| Audition ownership / safety-off | 68949e0a32cad8acccf93d4d5f6ede5a706633ad | [CI running at checkpoint](https://github.com/Caprifan2078/VoxForge/actions/runs/48118223673) |
| MeanVC2 stream-level experiment | 43ef028c6ffca5bd3be56ff26bba42a7f57ec21d (PR 71, separate branch) | [CI running at checkpoint](https://github.com/Caprifan2078/VoxForge/actions/runs/48118012235) |

Local isolated C++ attenuation helper passed ASan/UBSan, 126 valid cases across seven rates and mono/stereo, 3,260,172 samples, four invalid inputs. Windows CI separately exercised actual packaged helper self-test and controller; no physical capture. APO offline benchmark on e6a8214: three continuous 120-second streams (44.1 kHz stereo / 48 kHz mono / 96 kHz stereo), processing 1.982 / 0.908 / 2.639 s respectively, zero observed channel leakage and tested silent-tail RMS. Not end-to-end latency.

Prior MeanVC2 CI 47705052246 actually ran input-level, not stream-level. 12 eligible clips, 2 synthetic targets, 366 word instances: INT8 WER 113/366, whole-utterance conditioning 103/366, OpenVoice Clarity 79/366, OpenVoice Full 111/366. ASR intelligibility proxy only, exploratory; no naturalness or production readiness claim. 80 s synthetic streaming soak: 500 chunks, p95 54.19 ms, zero 160 ms deadline misses, peak RSS 709 MiB; no physical live path. New workflow selects stream-level on PR 71 branch and checks all 144 paired conversions, gain flags and timing evidence.

## Next priorities

1. Check both new run conclusions, exact artifacts and failures. Do not equate green input-level with streaming experiment coverage.
2. Compare causal / slow / offline variants on paired per-clip WER and compute deadlines; keep opt-in until independent evidence. No model training completed in this cycle.
3. On actual Windows hardware, compare explicit capture GUID, ordinary and Communications modes, Discord, 48 kHz, USB, unplug/replug, permissions, stop, and effect-off. Measure round-trip latency with loopback/correlation, not offline CPU timing.
4. Own virtual microphone remains experimental: require signed installable driver, safe rollback, device identity and physical route tests. Do not disable OS security.
5. Keep passing preview artifact separate from pending source. Main remains untouched.

Current code checkpoint is 68949e0; this documentation-only commit does not change compiled inputs. Recheck run state rather than treating this snapshot as live status.


## 2026-12-09 Windows follow-up

- Ultra source 5e1cbc376bd2e082f3dfc5eed0cd6843e8a1813f, Windows/Linux CI 48196423821 passed. Actual declared 20 ms DSP (30 ms cleanup), tested ± pitch shifts at 440 Hz, simulated 400 callbacks mono/stereo p95 1.336/1.475 ms, no 10 ms misses. Not physical round-trip latency.
- Checkbox removal and Ultra/Fast audition e25c6689446a72ae39952917ac11adecdcbdaa17: Windows/Linux CI 48199461819 passed; [LIVE package](https://github.com/Caprifan2078/VoxForge/actions/runs/48199461819/artifacts/16235108341). Physical Discord and own driver still not verified.
- Controller CI 48118223673 and causal MeanVC2 CI 48118012235 both passed; model metrics need review before any selection changes.
- Next source adds five opt-in character alternatives and matched gallery; inspect CI before claiming a new package. No old preset replaced. No likeness claim.

- Character gallery source 50806544: Linux/Windows CI 48200753887 both passed. 30 paired comparisons (60 renders), peak 4996–16056 PCM at .5 master gain, all non-silent and same duration. Mean band-fraction distance Yoda .1109, Batman .1228, SpongeBob .0506, Minion .0122, GLaDOS .0248; descriptive, not likeness scores. Gallery artifact 16236346379.
- MeanVC2 stream-level run 48118012235 verified: baseline 50/366 errors (13.66%), INT8 112/366 (30.60%), whole-level 99/366 (27.05%), causal 119/366 (32.51%), slow 117/366 (31.97%), OpenVoice Clarity 79/366 (21.58%), Full 112/366 (30.60%). No 160 ms deadline misses. Keep causal and slow opt-in; no independent quality advantage.
- Next commit: explicit cable/APO routes, active cable revalidation, same-user-recording A/B. Recheck exact CI; no physical Discord proof.

- 7d1b20d: CI 48201714526 failed in test_live_shutdown because message capitalization changed; prior checks (including new route and recorded A/B tests) were green. Case-insensitive match retains original expiry assertion. Windows was skipped; no artifact promotion.
- Next source retunes four existing desktop presets (same 55 voices) with tested effect types, exact before/after parameters, independent paired Russian ASR regression gate and synthetic listening gallery. New quality release must await its gate. No main changes or release.

- 4d5d1fe: run 48202504432 all three jobs success. WER 145 words, 12 eligible clips, Helmet 129→28, GLaDOS 48→25, Batman 41→37, Yoda 57→56; gate PASS. Verified LIVE 16237407132, human report 16235199792, synthetic 16235319137. Two synthetic sources × 13 voices × 5 native DSP modes = 130 local renders; e.g. Batman mean of per-source median absolute pitch error Fast 319 cents vs Balance 3 cents, Ultra 349 cents. Not an intelligibility or character identity score. New effects FX13/14 local isolated sanitizer helper passed; full native/Windows/ASR run required before promoting next source. Keep first verified package available.

- 0fae0ba: all 4 workflows (desktop 48203785854, Android 48203785984 including emulator, plugin 48203785894, capture adapter 48203785938) passed. 12 eligible clips, 164 words, Robot 35→24 errors, Alien 73→41, Cyborg 66→40, Space Lord 50→32, Sans 151→70. Human gate PASS. Verified LIVE 16236958603, QA 16236484304; gallery 16236158941, native 16236353753. Current device testing limitation unchanged.
- Third pass local exact verified native artifact 16236353753: 56 renders (28 settings × 2 fixed sources); average per-source voiced coverage/median abs cents Sans .660/320.7→.770/256.6, Yoda .829/12.67→.923/5.70, Gollum .827/24.75→.912/9.46. Minion gross error fraction .053→.009, SpongeBob .044→.012, coverage .976→.967 and .969→.967. Synthetic per-source all-voiced-frame diagnostics, not matched-common-frame significance or human likeness. Kratos/Mickey unchanged. New source has fresh human WER gate and common-frame pitch audit; do not promote before verified results. Same native C++ and 55 catalog entries; only desktop workflow should trigger.

- bf005ffe8: desktop CI 48205842119 all three jobs success. 12 eligible clips, 177 words, Sans 81→51, Yoda 61→40, Gollum 65→38, Minion 93→61, SpongeBob 67→38 errors. Human gate PASS. Verified LIVE artifact 16238228054, human report 16239182066, pitch report 16238797249, native 16237827228, speech 16237612700. Last screened row 489. 12 unique retuned voices.
- Round four measured on exact prior native library (192 exploratory renders: 96 parameter scan + 96 repeated candidate-pair renders) and two fixed synthetic sources. Four candidates retained: Helium 10/+5.5, Goblin +5/-3, Shrek -2.5/-3.5, Wizard FX13. Old/new pitch parameters and effects preserved in ROUND4; 16 unique retuned voices in new source; fresh human cohort row 512 onward. New local RMS-matched audition ZIP has eight pairs and raw diagnostics; no listening/identity claim. Do not promote until CI passes. Physical Discord and low-voice short-window accuracy remain unresolved. Main untouched.

- New neural development cycle: round-four Classic run 48286196647 all three jobs success; exact artifact and WER to be recorded from run. Hybrid WAV method added to existing OpenVoice Studio, with exact local tests (4 passed) and A/B/C same-model-output comparison. Test-only independent WavLM verifier and FLEURS paired QA; no model training, no LIVE change, no identity/naturalness claim. Prior MeanVC2 stream-level result did not justify enabling it by default. Keep last verified Classic and Neural packages. No main modifications or public release.

- 7d56089: Hybrid real-model, independent-audio, Windows portable, hybrid-quality and Piper jobs passed (48288195390); older human-russian sweep still active at checkpoint. New verified Neural artifact 16275247052; Hybrid QA 16275647881. 8 clips, 132 words each target: ordinary waveform 73/264 errors, spectral 49/264, hybrid 75/264, model-only 75/264. Mean independent target cosine .18274/.09885/.20221/.20753 respectively. Hybrid screen PASS (noninferiority tolerance), not better intelligibility; keep optional. Classic round4 48286196647 all jobs passed on 153 words: Helium 111→88, Goblin 48→39, Shrek 26→22, Wizard 59→25; LIVE 16273849825. Next source adds robust reference pooling and extended multi-phrase gallery under unchanged voice IDs and optional explicit selection; source not yet validated. No main modifications.

- 3165a519: robust mode and extended 14-voice gallery committed; exact Git blob copies fd64a14f/ca23dcb/e6ef5b0 tested locally, 5/5 reference tests PASS (0.118 s). Full neural run 48290533641 started. Prior Hybrid run: legacy human sweep cancelled, other 5 jobs completed success; do not describe entire run as success. Independent reference QA added as separate workflow reusing prior verified model/gallery artifacts (48288195390), exact model hashes and gallery report, no new model build, FLEURS rows 576–767 with 3 source-screened clips/gender, two targets, short whole/extended whole/extended robust, different target evaluation sentence. Synthetic-only contamination previews; no identity/naturalness claim. New source pending CI. No main modifications.

- 3165a519 Neural real-model and Windows jobs passed; 14 extended references/previews generated, artifact 16278725527 (113333955 bytes), gallery 16276861733. Reference QA 48291286959 completed: six clips, 106 words each target; warm short/extended whole/robust 15/14/14 errors and cosine .1881/.1734/.1598; soft_f 18/14/12 errors and cosine .1236/.1453/.1233. Overall screen FAIL due to warm cosine drop. Keep robust opt-in; no claim naturalness or speaker authentication. Contamination synthetic test improved target margins vs whole but soft_f wrong-target still higher. New natural narrator candidate uses two exact verified Piper Dmitri synthetic phrases from artifact 16275366804, holds out third; CC0 dataset according to pinned model card, no model weights distributed. Local deterministic recipe, 123037 samples at 22050 Hz, 5.5799 s, peak .90, checksum e6af40f9..., tamper rejection PASS. Optional reference pack; independent quality comparison scheduled via separate workflow reusing prior verified artifacts, no replacement of stock voices, no main change.

## 2026-12-09 — narrator confirmation and Helium lab

- 00088a3: capture adapter client fix; Windows/Linux CI 48296029407 success. Diagnostic artifact 16280475820 is a lab probe, not a full updated EXE.
- 656c675: narrator extension 48306468321 failed coverage (2 clips, 32 words; 14/9/11 errors for stock/Piper whole/robust); never promote on incomplete data. Pilot 48292583156: 6 clips, 113 words, 33/24/25 errors.
- 20efc47: corrected source range to [0,640), excludes 8 previously evaluated narrator records by ID/audio and checks balanced coverage before inference; five exact-blob local regression tests passed. Run 48309097126 pending at checkpoint. Earlier corpus may overlap other voice experiments; speaker independence unverified.
- Classic baseline b11de69 (run 48286196647) retained: Helium 88/153 WER after previous retune. New exploratory six-condition Helium sweep compares pitch/formants and fast/tracked/ultra using unchanged native artifact 16275195209; verified compare between b11de69 and 20efc47 shows no DSP or desktop-lab modifications. Three gate/contract local tests and syntax check passed; real audio evaluation pending. Stock catalog untouched.
- Main untouched; no physical Discord/mic validation, no end-to-end latency claim, no naturalness/MOS or production approval. Preserve last verified Windows builds until real evaluation completes.

## 2026-12-09 — verified narrator / Helium results and Classic opt-in

- Narrator run 48309097126 SUCCESS: 24 balanced clips, 443 words, stock 103 errors, Piper whole 92, robust 83. Primary whole p=.3495; robust exploratory p=.1004; strict confirmation gate FAIL. Preserve stock, do not claim statistical significance or naturalness. Blind synthetic audition artifact 16287814560.
- Helium run 48309503947 SUCCESS: 12 balanced clips, 145 words; stock 96 errors, formant +3.5: 57, +2.5: 52, pitch +8.5: 82, tracked: 101, Ultra: 119. Formant +2.5 preserved +10 semitones on two synthetic sources; algorithm delay 50 ms, offline RTF p95 .01269. Ultra failed both clarity and pitch; do not make default. Artifact 16287927206.
- Append opt-in Classic preset Гелий · проба (10/+2.5), keep original and indices, permit same-source A/B, add explicit profile hint and GUI/unit regressions. 56 built-ins. New packaging/CI pending; no device run, no main modifications.

- 56d4014 desktop CI 48312592731: 90 tests (21+31+7+6+10+7+8) passed, but gallery generation failed on obsolete fixed five-variant count. Windows/quality jobs skipped. Fix dynamic expected Cartesian coverage, reject missing/duplicate pairs, add catalog-based regression. New CI pending.

- d9200f9: gallery coverage repair committed; desktop run 48313001560 in progress. Ultra experiment adds isolated seeded 16/24/32 ms window builds (same 4 ms hop), fast control, two synthetic speech files and four harmonic sources, both positive and negative pitch, actual measured DSP delay and offline RTF. 48 planned renders; no stock native changes or hardware validation. Candidate must be validated on real speech before any product integration. CI pending.
