# Windows capture integration — research gate
The capture adapter is a device-independent float/PCM16 bridge around the existing local DSP. It is not a COM APO, driver, installer, virtual microphone, or Discord integration. Fixed 48 kHz mono only; other formats must be explicitly negotiated or rejected. Buffering adds 480 samples (10 ms) to the native algorithmic latency. No claim of physical latency or hard-real-time allocation safety inside the existing DSP.

Next gates: native adapter tests; allocation/deadline audit of the DSP in a realtime host; Windows APO COM interface and format negotiation in an isolated WDK project; endpoint registration with preservation of existing effects and rollback; signed installation and actual Windows capture/Discord verification. Do not change system registry/audio defaults or disable signing in normal user builds. Retain current cable route and cable-free local audition.

References:
- https://learn.microsoft.com/en-us/windows-hardware/drivers/audio/audio-processing-object-architecture
- https://learn.microsoft.com/en-us/windows-hardware/drivers/audio/implementing-audio-processing-objects
- https://learn.microsoft.com/en-us/windows-hardware/drivers/dashboard/driver-signing-offerings

Audit: all 12 modes, explicit silence/tails, missing buffers and 1,200 ten-millisecond callbacks per mode. Counts replaceable global C++ allocation calls on the processing thread (not C malloc, library-private allocation or OS calls); reports p95, max and 10 ms overruns, without claiming hard realtime scheduling on shared CI. Passing is necessary but not sufficient for an APO.

The experimental `windows-capture` shared library now exposes a versioned C ABI to a future host: explicit mono float 48 kHz negotiation, maximum 4,096 frames per call, atomic packed controls, and terminal stop requiring recreation. Processing must have one owner thread; destruction must wait for all callers. Stop cannot recall already submitted host buffers; no microphone is opened and no COM object or endpoint is registered. A bad oversized packet is rejected without touching its buffer; the host must discard it. Other valid-sized errors return silence. CI exercises the actual shared library, not Windows audio engine integration.

The Windows SDK prototype implements IAudioProcessingObjectRT and IAudioProcessingObjectConfiguration, directly instantiated in a standalone test. It negotiates a single 48 kHz float channel, tests lock/unlock, silence, overflow and a fixed Classic bass preset through the actual native DLL. It deliberately does not implement IAudioProcessingObject registration properties, COM activation, endpoint installation, or configuration IPC. It is not an installable APO. Windows SDK reference: https://learn.microsoft.com/en-us/windows/win32/api/audioenginebaseapo/nn-audioenginebaseapo-iaudioprocessingobjectrt .

The next isolated SDK prototype adds IAudioProcessingObject metadata, format negotiation, latency, channel count and Reset. Its Initialize accepts only the lab's empty payload, not Windows endpoint initialization structures. Reset reconstructs the DSP on a non-realtime lifecycle call; do not call concurrently with processing. The class remains unregistered and cannot be activated by the system audio engine. Registration properties are descriptive only.

SDK build at e49b059 compiled and linked, but isolated loading failed with Win32 126 while both native tests passed. The next run prints import names and stages the same UCRT64 libwinpthread dependency used in the existing Classic build. Secure DLL search flags remain unchanged. Added format out-parameter and in-place metadata regressions; the SDK prototype is still not a registered COM server.
