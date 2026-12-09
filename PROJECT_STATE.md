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
