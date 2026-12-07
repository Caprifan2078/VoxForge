#pragma once
namespace voxmic {
// Absolute packet epochs prevent a stale DMA slot from being replayed.
// Access serialized by WaveRT position lock.
class RenderPackets {
    static constexpr unsigned capacity=500;
    unsigned long long tags_[capacity]{};
    bool valid_[capacity]{};
public:
    void reset() noexcept {for(unsigned i=0;i<capacity;++i)valid_[i]=false;}
    bool commit(unsigned long long packet,unsigned slots) noexcept {
        if(!slots||slots>capacity)return false;
        const unsigned slot=static_cast<unsigned>(packet%slots);
        tags_[slot]=packet;valid_[slot]=true;return true;
    }
    bool ready(unsigned long long packet,unsigned slots) const noexcept {
        if(!slots||slots>capacity)return false;
        const unsigned slot=static_cast<unsigned>(packet%slots);
        return valid_[slot]&&tags_[slot]==packet;
    }
    void consume(unsigned long long packet,unsigned slots) noexcept {
        if(ready(packet,slots))valid_[static_cast<unsigned>(packet%slots)]=false;
    }
};
}
