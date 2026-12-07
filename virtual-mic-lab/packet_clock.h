#pragma once
namespace voxmic {
using U64=unsigned long long;
constexpr U64 maxU64=~U64{0};
constexpr U64 hnsPerSecond=10000000;
// Position is already frame aligned. Derive completed packets from the
// absolute linear byte position, not the number of timer callbacks.
inline bool completedPackets(U64 linear,unsigned buffer,unsigned notifications,U64& out) noexcept {
    if(!buffer||!notifications||buffer%notifications)return false;
    const auto packet=buffer/notifications;
    if(!packet)return false;
    out=linear/packet;
    return out<=maxU64/2;
}
inline bool mulDiv(U64 v,U64 m,U64 d,U64& out) noexcept {
    if(!d)return false;
    const auto q=v/d,r=v%d;
    if(m&&(q>maxU64/m||r>maxU64/m))return false;
    const auto whole=q*m,frac=r*m/d;
    if(whole>maxU64-frac)return false;
    out=whole+frac;return true;
}
// Timestamp of end of last completed packet, consistent with the pinned
// sample's packet counter convention. Reject inconsistent state rather than
// unsigned subtraction/overflow producing a timestamp in the far future.
inline bool packetQpc(U64 completed,U64 packetBytes,U64 linear,U64 carryHns,
    U64 byteRate,U64 timeHns,U64 frequency,U64& out) noexcept {
    if(!completed||!packetBytes||!byteRate||!frequency||carryHns>=10000)return false;
    U64 carry=0,deltaHns=0;
    if(!mulDiv(carryHns,byteRate,hnsPerSecond,carry)||linear>maxU64-carry)return false;
    const auto pos=linear+carry;
    if(completed>pos/packetBytes)return false;
    const auto delta=pos-completed*packetBytes;
    if(!mulDiv(delta,hnsPerSecond,byteRate,deltaHns)||deltaHns>timeHns)return false;
    return mulDiv(timeHns-deltaHns,frequency,hnsPerSecond,out);
}
}
