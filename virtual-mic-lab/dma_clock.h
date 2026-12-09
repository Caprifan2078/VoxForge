#pragma once
#include "packet_clock.h"
namespace voxmic {
// 48 kHz stereo only. Millisecond precision matches the sample's simulated
// DMA timer; preserve fractional milliseconds without 32-bit intermediates.
struct DmaAdvance {
    U64 bytes=0, carry=0, linear=0, presentation=0;
    unsigned offset=0;
    bool discontinuity=false;
};
inline bool dmaAdvance(U64 now,U64 last,U64 carry,unsigned align,unsigned buffer,
                       U64 linear,U64 presentation,DmaAdvance& out) noexcept {
    if((align!=4&&align!=8)||!buffer||buffer%align||linear%align||presentation%align||
       carry>=10000||now<last||now-last>maxU64-carry)return false;
    const U64 elapsed=now-last+carry, ms=elapsed/10000;
    const unsigned perMs=48*align;
    if(ms>maxU64/perMs)return false;
    const U64 bytes=ms*perMs;
    if(linear>maxU64-bytes||presentation>maxU64-bytes)return false;
    out={bytes,elapsed%10000,linear+bytes,presentation+bytes,
         static_cast<unsigned>((linear+bytes)%buffer),bytes>buffer||ms>60};
    return true;
}
}
