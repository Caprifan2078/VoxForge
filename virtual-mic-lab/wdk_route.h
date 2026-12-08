#pragma once
#include "vox_route_buffer.h"
#include "vox_dma_limits.h"
#include "vox_packet_clock.h"
#include "vox_dma_clock.h"

// Nonpaged state, one matching adapter pair. All operations serialized at
// <= DISPATCH_LEVEL; no user pointers, allocation or file I/O here.
// Nonpaged RAII guard, used only in packet callbacks that already run at
// PASSIVE_LEVEL and whose protected operations must not page fault.
struct VoxPositionGuard {
    KSPIN_LOCK* lock;KIRQL old;
    explicit VoxPositionGuard(KSPIN_LOCK* p):lock(p){KeAcquireSpinLock(lock,&old);}
    ~VoxPositionGuard(){KeReleaseSpinLock(lock,old);}
    VoxPositionGuard(const VoxPositionGuard&)=delete;
    VoxPositionGuard& operator=(const VoxPositionGuard&)=delete;
};
static KSPIN_LOCK g_voxLock;
static voxmic::RouteBuffer g_voxRoute{};
extern "C" void VoxInitializeRoute(){ KeInitializeSpinLock(&g_voxLock); }
static bool VoxFormat(PWAVEFORMATEXTENSIBLE f,bool capture){
    return f && f->Format.wFormatTag==WAVE_FORMAT_EXTENSIBLE &&
        f->Format.cbSize>=sizeof(WAVEFORMATEXTENSIBLE)-sizeof(WAVEFORMATEX) &&
        f->Format.nChannels==2 && f->Format.nSamplesPerSec==48000 &&
        f->Format.wBitsPerSample==(capture?32:16) &&
        f->Format.nBlockAlign==(capture?8:4) &&
        f->Format.nAvgBytesPerSec==(capture?384000u:192000u) &&
        f->dwChannelMask==KSAUDIO_SPEAKER_STEREO &&
        f->Samples.wValidBitsPerSample==(capture?32:16) &&
        IsEqualGUIDAligned(f->SubFormat,KSDATAFORMAT_SUBTYPE_PCM);
}
static bool VoxStart(const void* adapter,const void* stream,bool capture,volatile LONG* blocked){
    KIRQL old;KeAcquireSpinLock(&g_voxLock,&old);
    const bool started=!InterlockedCompareExchange(blocked,0,0)&&g_voxRoute.start(adapter,stream,capture);
    KeReleaseSpinLock(&g_voxLock,old);return started;
}
static void VoxStop(const void* stream){
    KIRQL old;KeAcquireSpinLock(&g_voxLock,&old);g_voxRoute.stop(stream);KeReleaseSpinLock(&g_voxLock,old);
}
static void VoxDiscard(const void* adapter,const void* stream){
    KIRQL old;KeAcquireSpinLock(&g_voxLock,&old);g_voxRoute.discard(adapter,stream);KeReleaseSpinLock(&g_voxLock,old);
}
static void VoxPush(const void* adapter,const void* stream,const unsigned char* src,ULONG bytes,volatile LONG* blocked){
    KIRQL old;KeAcquireSpinLock(&g_voxLock,&old);
    if(!InterlockedCompareExchange(blocked,0,0))g_voxRoute.push(adapter,stream,src,static_cast<unsigned>(bytes));
    else g_voxRoute.stop(stream);
    KeReleaseSpinLock(&g_voxLock,old);
}
static void VoxPull(const void* adapter,const void* stream,unsigned char* dst,ULONG bytes){
    KIRQL old;KeAcquireSpinLock(&g_voxLock,&old);g_voxRoute.pull(adapter,stream,dst,static_cast<unsigned>(bytes));KeReleaseSpinLock(&g_voxLock,old);
}
