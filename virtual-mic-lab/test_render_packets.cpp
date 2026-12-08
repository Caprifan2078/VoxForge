#include "render_packets.h"
#include <cstdio>
#define REQ(x) do{if(!(x)){std::printf("RENDER_PACKETS_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    voxmic::RenderPackets r;
    REQ(!r.ready(0,2));REQ(!r.commit(0,0));REQ(!r.commit(0,501));
    REQ(r.commit(0,2));REQ(r.ready(0,2));REQ(!r.ready(2,2));
    REQ(r.commit(2,2));REQ(!r.ready(0,2));r.consume(0,2);REQ(r.ready(2,2));
    r.consume(2,2);REQ(!r.ready(2,2));
    REQ(r.commit(3,2));r.reset();REQ(!r.ready(3,2));
    constexpr unsigned long long wrap=1ull<<32;
    REQ(r.commit(wrap-1,3));REQ(r.ready(wrap-1,3));REQ(!r.ready(wrap+2,3));
    REQ(r.commit(wrap+2,3));REQ(!r.ready(wrap-1,3));REQ(r.ready(wrap+2,3));
    for(unsigned slots=1;slots<=500;++slots){
        r.reset();
        for(unsigned long long k=0;k<2000;++k){
            REQ(!r.ready(k,slots));REQ(r.commit(k,slots));REQ(r.ready(k,slots));
            REQ(!r.ready(k+slots,slots));r.consume(k,slots);REQ(!r.ready(k,slots));
        }
    }
    unsigned long long end=0;
    REQ(voxmic::eosEnd(0,1920,0,end)&&end==0);
    REQ(voxmic::eosEnd(2,1920,960,end)&&end==4800);
    REQ(voxmic::eosBytes(3840,1920,end)==960);
    REQ(voxmic::eosBytes(4800,1920,end)==0);
    REQ(voxmic::eosBytes(0,1920,end)==1920);
    REQ(!voxmic::eosEnd(2,1920,1924,end));
    REQ(!voxmic::eosEnd(2,1920,3,end));
    REQ(!voxmic::eosEnd(~0ull,1920,0,end));
    for(unsigned packet=4;packet<=1920;packet+=4)
        for(unsigned tail=0;tail<=packet;tail+=4){
            REQ(voxmic::eosEnd(3,packet,tail,end));
            REQ(voxmic::eosBytes(3ull*packet,packet,end)==tail);
        }
    std::puts("RENDER_PACKETS_PASS: 1000000 epoch cycles, stale slots, wrap and reset");
}
