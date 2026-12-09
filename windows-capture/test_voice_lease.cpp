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
        std::uint64_t now=(std::uint64_t(rng())*500u+rng()%500u);
        Command c{int(rng()%241)-120,int(rng()%121)-60,int(rng()%101),int(rng()%13),bool(i%2),0},d;
        if(c.enabled)c.deadline=(now/1000+1+rng()%10)*1000;
        std::uint64_t wire=0;
        REQ(encode(c,now,wire)&&decode(wire,now,d));
        REQ(c.pitch==d.pitch&&c.formant==d.formant&&c.mix==d.mix&&c.effect==d.effect&&c.enabled==d.enabled&&c.deadline==d.deadline);
        REQ(!decode(wire^(1ull<<31),now,d));
        if(c.enabled)REQ(!decode(wire,c.deadline,d));
        else REQ(!decode(wire|(1ull<<32),now,d));
    }
    const std::uint64_t oldNow=0xfffffff0ull;
    Command c{0,0,0,0,true,(oldNow/1000+5)*1000},d;
    std::uint64_t wire=0;
    REQ(encode(c,oldNow,wire)&&decode(wire,oldNow,d)&&d.deadline==c.deadline);
    REQ(!decode(wire,c.deadline,d));
    REQ(!decode(wire,oldNow+(1ull<<32),d)); // no replay at the old ms-wrap boundary
    c.pitch=121;REQ(!encode(c,oldNow,wire));
    c.pitch=0;c.deadline=(std::uint64_t(UINT32_MAX)+1)*1000;
    REQ(!encode(c,c.deadline-1000,wire)); // no wrap at 136 years either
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
    std::puts("VOICE_LEASE_PASS: 200000 round trips, long-uptime replay rejection, invalid fields, expiration latch, 1000 concurrent renew/expiry races");
}
