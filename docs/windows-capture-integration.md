# Windows capture integration — research gate
The capture adapter is a device-independent float/PCM16 bridge around the existing local DSP. It is not a COM APO, driver, installer, virtual microphone, or Discord integration. Fixed 48 kHz mono only; other formats must be explicitly negotiated or rejected. Buffering adds 480 samples (10 ms) to the native algorithmic latency. No claim of physical latency or hard-real-time allocation safety inside the existing DSP.

Next gates: native adapter tests; allocation/deadline audit of the DSP in a realtime host; Windows APO COM interface and format negotiation in an isolated WDK project; endpoint registration with preservation of existing effects and rollback; signed installation and actual Windows capture/Discord verification. Do not change system registry/audio defaults or disable signing in normal user builds. Retain current cable route and cable-free local audition.

References:
- https://learn.microsoft.com/en-us/windows-hardware/drivers/audio/audio-processing-object-architecture
- https://learn.microsoft.com/en-us/windows-hardware/drivers/audio/implementing-audio-processing-objects
- https://learn.microsoft.com/en-us/windows-hardware/drivers/dashboard/driver-signing-offerings

Audit: all 12 modes, explicit silence/tails, missing buffers and 1,200 ten-millisecond callbacks per mode. Counts replaceable global C++ allocation calls on the processing thread (not C malloc, library-private allocation or OS calls); reports p95, max and 10 ms overruns, without claiming hard realtime scheduling on shared CI. Passing is necessary but not sufficient for an APO.
