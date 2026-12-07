#include "packet_clock.h"
#include <cstdio>
#define REQ(x) do{if(!(x)){std::printf("PACKET_CLOCK_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    using namespace voxmic;
    U64 x=0;
    REQ(packetQpc(1,1920,1920,0,192000,10000000,10000000,x)&&x==10000000);
    // 30 days of uptime: the sample's direct time*frequency overflows.
    constexpr U64 uptime=30ull*86400*hnsPerSecond;
    REQ(packetQpc(1,1920,2112,0,192000,uptime,10000000,x)&&x==uptime-10000);
    REQ(packetQpc(1,1920,2112,0,192000,uptime,24000000,x)&&x==(uptime-10000)/10*24);
    REQ(!packetQpc(2,1920,1919,0,192000,uptime,10000000,x));
    REQ(!packetQpc(1,1920,1920,10000,192000,uptime,10000000,x));
    REQ(!packetQpc(1,1920,1920,0,0,uptime,10000000,x));
    REQ(!packetQpc(1,1920,1920,0,192000,uptime,0,x));
    REQ(!packetQpc(1,1920,2112,0,192000,9999,10000000,x));
    REQ(!packetQpc(maxU64,1920,maxU64,0,192000,uptime,10000000,x));
    REQ(!mulDiv(maxU64,maxU64,1,x));REQ(!mulDiv(1,1,0,x));
    for(U64 day=0;day<=3650;++day){
        auto t=day*86400*hnsPerSecond+50000;
        REQ(packetQpc(2,1920,4032,0,192000,t,10000000,x)&&x==t-10000);
    }
    std::puts("PACKET_CLOCK_PASS: long uptime, invalid geometry, overflow boundaries, 3651 day cases");
}
