#include "packet_clock.h"
#include <cstdio>
#define REQ(x) do{if(!(x)){std::printf("PACKET_CLOCK_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    using namespace voxmic;
    U64 x=0;
    REQ(packetQpc(1,1920,1920,0,192000,10000000,10000000,x)&&x==9900000);
    // 30 days of uptime: the sample's direct time*frequency overflows.
    constexpr U64 uptime=30ull*86400*hnsPerSecond;
    REQ(packetQpc(1,1920,2112,0,192000,uptime,10000000,x)&&x==uptime-110000);
    REQ(packetQpc(1,1920,2112,0,192000,uptime,24000000,x)&&x==(uptime-110000)/10*24);
    REQ(!packetQpc(2,1920,1919,0,192000,uptime,10000000,x));
    REQ(!packetQpc(1,1920,1920,10000,192000,uptime,10000000,x));
    REQ(!packetQpc(1,1920,1920,0,0,uptime,10000000,x));
    REQ(!packetQpc(1,1920,1920,0,192000,uptime,0,x));
    REQ(!packetQpc(1,1920,2112,0,192000,9999,10000000,x));
    REQ(!packetQpc(maxU64,1920,maxU64,0,192000,uptime,10000000,x));
    REQ(!mulDiv(maxU64,maxU64,1,x));REQ(!mulDiv(1,1,0,x));
    for(U64 day=0;day<=3650;++day){
        auto t=day*86400*hnsPerSecond+150000;
        REQ(packetQpc(2,1920,4032,0,192000,t,10000000,x)&&x==t-110000);
    }
    REQ(packetQpc(1,3840,3840,9999,384000,109999,10000000,x)&&x==0);
    REQ(packetQpc(2,3840,7680,1,384000,200001,10000000,x)&&x==100000);
    REQ(!packetQpc(1,3840,3839,9999,384000,200000,10000000,x));
    REQ(!packetQpc(1,3840,3840,1,384000,100000,10000000,x));
    REQ(completedPackets(0,3840,2,x)&&x==0);
    REQ(completedPackets(1919,3840,2,x)&&x==0);
    REQ(completedPackets(1920,3840,2,x)&&x==1);
    REQ(completedPackets(19200+1919,3840,2,x)&&x==10);
    REQ(completedPackets(1920ull*(1ull<<32),3840,2,x)&&x==(1ull<<32));
    REQ(!completedPackets(0,0,2,x));REQ(!completedPackets(0,3840,0,x));
    REQ(!completedPackets(0,3841,2,x));REQ(!completedPackets(maxU64,1,1,x));
    for(unsigned n=1;n<100;n++)for(unsigned k=0;k<1000;k++){
        unsigned packet=n*48*4;
        REQ(completedPackets(static_cast<U64>(k)*packet+packet-1,packet*2,2,x)&&x==k);
    }
    std::puts("PACKET_CLOCK_PASS: long uptime, invalid geometry, overflow boundaries, 3651 day cases");
}
