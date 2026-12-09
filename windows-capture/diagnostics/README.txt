VoxForge microphone diagnostics (Windows x64)

1. Check-microphone.cmd: read-only list of capture formats and CAPX context availability. No stream opened.
2. Check-communications.cmd: optional test, asks before initializing the default communications input. No Start, GetBuffer, or audio recording. Prints aggregate effect counts and whether the VoxForge effect is present. It does not change settings or upload reports.
Reports contain no device names or persistent IDs. Share only if you choose.
An absent VoxForge effect means the system did not report it for this stream; the experimental APO is not installed by this kit. This test does not prove Discord compatibility. An unavailable effects manager or microphone may reflect OS, driver, access or hardware limitations.
