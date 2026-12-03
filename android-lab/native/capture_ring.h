#pragma once
#include <array>
#include <atomic>
#include <algorithm>
#include <cstdint>
#include <cstddef>
namespace voxlab {
// One producer (audio callback), one consumer (audio worker). No locks or allocation.
template<size_t N> class CaptureRing {
    static_assert(N>0&&(N&(N-1))==0&&N<0x80000000u);
    static_assert(std::atomic<uint32_t>::is_always_lock_free);
    std::array<int16_t,N> data{};
    alignas(64) std::atomic<uint32_t> write{0};
    alignas(64) std::atomic<uint32_t> read{0};
public:
    bool push(const int16_t* src,size_t n) noexcept {
        uint32_t w=write.load(std::memory_order_relaxed),r=read.load(std::memory_order_acquire);
        if(n>N-(w-r))return false;
        size_t first=std::min(n,N-(w&(N-1)));
        std::copy_n(src,first,data.data()+(w&(N-1)));
        std::copy_n(src+first,n-first,data.data());
        write.store(w+static_cast<uint32_t>(n),std::memory_order_release);
        return true;
    }
    size_t pop(int16_t* dst,size_t n) noexcept {
        uint32_t r=read.load(std::memory_order_relaxed),w=write.load(std::memory_order_acquire);
        n=std::min(n,size_t(w-r));
        size_t first=std::min(n,N-(r&(N-1)));
        std::copy_n(data.data()+(r&(N-1)),first,dst);
        std::copy_n(data.data(),n-first,dst+first);
        read.store(r+static_cast<uint32_t>(n),std::memory_order_release);
        return n;
    }
};
}
