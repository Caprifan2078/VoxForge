#pragma once
#include <stdint.h>
#ifdef _WIN32
#ifdef VOX_CAPTURE_BUILD
#define VOX_CAPTURE __declspec(dllexport)
#else
#define VOX_CAPTURE __declspec(dllimport)
#endif
#else
#define VOX_CAPTURE __attribute__((visibility("default")))
#endif
#ifdef __cplusplus
extern "C" {
#endif
// Research C ABI v2, not a registered Windows audio component.
// 48 kHz float mono or interleaved stereo. Frame counts are per channel.
// One processing thread; configure/stop may run concurrently.
// Destroy only after all callers have returned. A new instance resets state.
VOX_CAPTURE uint32_t vox_capture_version(void);
VOX_CAPTURE void* vox_capture_create(int mode,uint32_t rate,uint32_t channels,uint32_t max_frames);
VOX_CAPTURE void vox_capture_destroy(void* host);
VOX_CAPTURE int vox_capture_delay(void* host);
// Pitch/formant are tenths of a semitone; mix is 0..100 percent.
VOX_CAPTURE int vox_capture_configure(void* host,int pitch,int formant,int mix,int effect);
// Terminal stop; never bypass to raw microphone. Recreate outside callback to resume.
VOX_CAPTURE void vox_capture_stop(void* host);
// silent=1 permits null input. For invalid count > negotiated max, no buffer
// is accessed; caller must discard the packet. Other valid-sized errors zero output.
VOX_CAPTURE int vox_capture_process(void* host,const float* input,float* output,uint32_t frames,int silent);
#ifdef __cplusplus
}
#endif
