#pragma once
namespace voxmic {
// Return the valid byte prefix before a terminal absolute byte position.
inline unsigned eosBytes(unsigned long long linear,unsigned bytes,unsigned long long end) noexcept {
    if(linear>=end)return 0;
    const auto remaining=end-linear;
    return remaining<bytes?static_cast<unsigned>(remaining):bytes;
}
inline bool eosEnd(unsigned long long packet,unsigned packetBytes,unsigned validBytes,unsigned long long& end) noexcept {
    constexpr auto max=~0ull;
    if(!packetBytes||packetBytes%4||validBytes>packetBytes||validBytes%4||packet>(max-validBytes)/packetBytes)return false;
    end=packet*packetBytes+validBytes;return true;
}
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
