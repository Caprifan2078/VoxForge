VoxForge native virtual route diagnostic — experimental, Windows x64 only.

Read-only: run_probe.ps1 -Mode Probe
Exit 0 = one known lab pair and its no-default policy; 3/4 = absent/unresolved.
No driver or certificate installation, default changes or audio capture in Probe mode.

Only inside an authorized isolated driver-test VM with an already installed
appropriate signed driver:
run_probe.ps1 -Mode Verify -ConfirmVirtualOnly -Runs 3 -TestManifest <path-to-TEST-SIGNATURE.json>

Each run checks the exact PnP pair and system default policy, sends independent
fresh low-level synthetic stereo markers, and rejects stale audio, cross-channel
leakage, clipping, discontinuity, incomplete capture or timeout.
No physical microphone is opened, no audio files are written, no raw IDs logged.
Marker alignment is NOT calibrated physical round-trip latency.
Do not install an experimental driver on your everyday PC.

Verify requires the manifest from the exact test-signed CI artifact. It checks
running service, unique healthy PnP hardware ID, installed SYS SHA256 and valid
Authenticode signer before each audio run. No automatic trust or installation.
A production Microsoft-signed package needs a separate provenance policy.
