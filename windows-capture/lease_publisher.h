#pragma once
#include "voice_lease.h"
#include <optional>
namespace voxlease {
// Single cooperative writer, non-RT. Read/compare/write is NOT atomic CAS.
// Store::read returns a raw value (even expired), absent, or error.
enum class ReadResult { absent, present, error };
// Explicit crash recovery: only a structurally valid, already expired ON
// command is eligible. Never clear an active or malformed foreign command.
template<class Store> bool recoverExpired(Store& store,std::uint64_t now){
    std::uint64_t wire=0,check=0,off=0;
    if(store.read(wire)!=ReadResult::present)return false;
    const auto end=(wire>>32)*1000;
    Command old;
    if(!end||now<end||!decode(wire,end-1,old)||!old.enabled)return false;
    if(store.read(check)!=ReadResult::present||check!=wire)return false;
    old.enabled=false;old.deadline=0;
    return encode(old,now,off)&&store.write(off)&&
        store.read(check)==ReadResult::present&&check==off;
}
class Publisher {
    std::optional<std::uint64_t> last_, attempted_;
    bool running_=false;
    std::uint64_t deadline_=0;
    Command voice_{};
    static bool nextWire(Command c,std::uint64_t now,std::uint64_t& wire){
        if(now>UINT64_MAX-8000)return false;
        c.enabled=true;c.deadline=(now/1000+8)*1000;
        return encode(c,now,wire);
    }
    template<class Store> bool publish(Store& store,std::uint64_t wire){
        attempted_=wire;
        std::uint64_t actual=0;
        if(!store.write(wire)||store.read(actual)!=ReadResult::present||actual!=wire){
            running_=false;return false;
        }
        last_=wire;attempted_.reset();return true;
    }
public:
    Publisher()=default;
    Publisher(const Publisher&)=delete;
    Publisher& operator=(const Publisher&)=delete;
    bool running()const{return running_;}
    template<class Store> bool start(Store& store,Command voice,std::uint64_t now){
        if(last_||attempted_||!valid(voice))return false;
        std::uint64_t old=0,wire=0;
        auto result=store.read(old);Command previous;
        if(result==ReadResult::error||(result==ReadResult::present&&
           (!decode(old,now,previous)||previous.enabled)))return false;
        if(!nextWire(voice,now,wire)||!publish(store,wire))return false;
        voice_=voice;deadline_=(wire>>32)*1000;running_=true;return true;
    }
    template<class Store> bool renew(Store& store,std::uint64_t now){
        if(!running_||!last_||now>=deadline_){running_=false;return false;}
        std::uint64_t current=0,wire=0;
        if(store.read(current)!=ReadResult::present||current!=*last_||
           !nextWire(voice_,now,wire)||(wire>>32)*1000<deadline_){running_=false;return false;}
        if(!publish(store,wire))return false;
        deadline_=(wire>>32)*1000;return true;
    }
    // Only clear our exact last/attempted command. A failed commit may have
    // changed the store, so retain ownership candidates until stop/readback.
    template<class Store> bool stop(Store& store,std::uint64_t now){
        running_=false;
        if(!last_&&!attempted_)return true;
        std::uint64_t current=0,off=0;auto state=store.read(current);
        if(state==ReadResult::error)return false;
        if(state==ReadResult::absent||
           ((!last_||current!=*last_)&&(!attempted_||current!=*attempted_))) {
            last_.reset();attempted_.reset();return false;
        }
        Command c=voice_;c.enabled=false;c.deadline=0;
        if(!encode(c,now,off)||!store.write(off))return false;
        if(store.read(current)!=ReadResult::present||current!=off)return false;
        last_.reset();attempted_.reset();return true;
    }
};
}
