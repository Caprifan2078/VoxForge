#pragma once
#include <atomic>
#include <cstdint>
#include <limits>

namespace voxlease {
constexpr std::uint64_t maxMs=10000;
constexpr std::uint64_t expired=std::numeric_limits<std::uint64_t>::max();
struct Command {
    int pitch=-50,formant=-30,mix=0,effect=0;
    bool enabled=false;
    std::uint64_t deadline=0; // absolute monotonic ms, reconstructed from wire
};
inline bool valid(const Command& c) noexcept {
    return c.pitch>=-120&&c.pitch<=120&&c.formant>=-60&&c.formant<=60&&
           c.mix>=0&&c.mix<=100&&c.effect>=0&&c.effect<=12;
}
// One VT_UI8 property: 26 voice bits, bit26 enable, bits27..31 version=2,
// upper 32 bits absolute monotonic seconds. No modulo wrap/replay after 49d.
// OFF has zero deadline. ON deadline is rounded down by the caller.
inline bool encode(const Command& c,std::uint64_t now,std::uint64_t& wire) noexcept {
    if(!valid(c)||(c.enabled?(c.deadline<=now||c.deadline-now>maxMs||c.deadline%1000||
       c.deadline/1000>std::numeric_limits<std::uint32_t>::max()):c.deadline!=0))return false;
    const auto low=std::uint32_t(c.pitch+120)|(std::uint32_t(c.formant+60)<<8)|
        (std::uint32_t(c.mix)<<15)|(std::uint32_t(c.effect)<<22)|
        (std::uint32_t(c.enabled)<<26)|(2u<<27);
    wire=(std::uint64_t(std::uint32_t(c.deadline/1000))<<32)|low;return true;
}
inline bool decode(std::uint64_t wire,std::uint64_t now,Command& out) noexcept {
    const auto low=std::uint32_t(wire),end=std::uint32_t(wire>>32);
    if((low>>27)!=2)return false;
    Command c;
    c.pitch=int(low&255)-120;c.formant=int((low>>8)&127)-60;
    c.mix=int((low>>15)&127);c.effect=int((low>>22)&15);
    c.enabled=(low&(1u<<26))!=0;
    if(!valid(c))return false;
    if(c.enabled){
        c.deadline=std::uint64_t(end)*1000;
        if(c.deadline<=now||c.deadline-now>maxMs)return false;
    }else if(end)return false;
    out=c;return true;
}
// One serialized control writer, RT readers may latch expiration. No allocation,
// lock or unbounded retry. Expiry cannot be undone by a late heartbeat; OFF
// explicitly releases it. This is authorization state, not a DSP fault reset.
class Gate {
    std::atomic<std::uint64_t> deadline_{0};
public:
    bool renew(std::uint64_t now,std::uint64_t next) noexcept {
        if(next<=now||next-now>maxMs||next==expired)return false;
        auto old=deadline_.load(std::memory_order_acquire);
        if(old==expired)return false;
        if(old&&now>=old){
            deadline_.compare_exchange_strong(old,expired,std::memory_order_acq_rel);
            return false;
        }
        return deadline_.compare_exchange_strong(old,next,std::memory_order_acq_rel);
    }
    bool live(std::uint64_t now) noexcept {
        for(int i=0;i<2;++i){
            auto old=deadline_.load(std::memory_order_acquire);
            if(!old||old==expired)return false;
            if(now<old)return true;
            if(deadline_.compare_exchange_strong(old,expired,std::memory_order_acq_rel))return false;
        }
        return false;
    }
    void invalidate() noexcept {deadline_.store(expired,std::memory_order_release);}
    void off() noexcept {deadline_.store(0,std::memory_order_release);}
};
}
