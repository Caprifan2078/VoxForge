#pragma once
// Policy for the lab's fixed 48 kHz stereo PCM16/PCM32 buffers.
// This also bounds work if a malformed DMA interval requires zeroing.
namespace voxmic {
constexpr unsigned maxDmaFrames=24000; // 500 ms, not the queue latency
constexpr unsigned minNotifyFrames=48; // timer resolution is 1 ms
inline bool dmaRequest(unsigned bytes,unsigned align,unsigned notifications) noexcept {
    if((align!=4&&align!=8)||!bytes||bytes%align)return false;
    const unsigned frames=bytes/align;
    if(frames>maxDmaFrames)return false;
    if(!notifications)return true; // non-notification allocation
    return frames%notifications==0&&frames/notifications>=minNotifyFrames;
}
}
