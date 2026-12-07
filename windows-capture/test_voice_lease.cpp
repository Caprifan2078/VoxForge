#include "voice_lease.h"
#include <cstdio>
#include <random>
#include <thread>
#include <cstdlib>
using namespace voxlease;
#define REQ(x) do{if(!(x)){std::printf("LEASE_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    std::mt19937 rng(42);
    for(int i=0;i<200000;++i){
        std::uint64_t now=(std::uint64_t(rng())<<16)|rng()%65536;
        Command c{int(rng()%241)-120,int(rng()%121)-60,int(rng()%101),int(rng()%13),bool(i%2),0},d;
        if(c.enabled)c.deadline=now+1+rng()%maxMs;
        std::uint64_t wire=0;
        REQ(encode(c,now,wire)&&decode(wire,now,d));
        REQ(c.pitch==d.pitch&&c.formant==d.formant&&c.mix==d.mix&&c.effect==d.effect&&c.enabled==d.enabled&&c.deadline==d.deadline);
        REQ(!decode(wire^(1ull<<31),now,d));
        if(c.enabled)REQ(!decode(wire,c.deadline,d));
        else REQ(!decode(wire|(1ull<<32),now,d));
    }
    Command c{0,0,0,0,true,0x100000005ull},d;
    std::uint64_t wire=0;
    REQ(encode(c,0xfffffff0ull,wire)&&decode(wire,0xfffffff0ull,d)&&d.deadline==c.deadline);
    REQ(!decode(wire,0x100000005ull,d));
    c.pitch=121;REQ(!encode(c,0xfffffff0ull,wire));
    Gate gate;REQ(!gate.live(10)&&gate.renew(10,100)&&gate.live(99));
    REQ(gate.renew(90,200)&&!gate.live(200)&&!gate.renew(201,300));
    gate.off();REQ(gate.renew(201,300)&&gate.live(202));
    gate.invalidate();REQ(!gate.live(203)&&!gate.renew(203,400));
    gate.off();REQ(gate.renew(203,400));
    for(unsigned i=0;i<1000;++i){
        gate.off();REQ(gate.renew(100,200));
        std::thread a([&]{gate.live(200);});
        bool accepted=gate.renew(199,300);
        a.join();
        REQ(gate.live(200)==accepted);
    }
    std::puts("VOICE_LEASE_PASS: 200000 round trips, wrap, invalid fields, expiration latch, 1000 concurrent renew/expiry races");
}
