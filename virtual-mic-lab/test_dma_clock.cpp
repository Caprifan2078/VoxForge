#include "dma_clock.h"
#include <cstdio>
#define REQ(x) do{if(!(x)){std::printf("DMA_CLOCK_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    using namespace voxmic;
    DmaAdvance a;
    REQ(dmaAdvance(9999,0,0,4,3840,0,0,a)&&!a.bytes&&a.carry==9999);
    REQ(dmaAdvance(10001,9999,9999,4,3840,0,0,a)&&a.bytes==192&&a.carry==1);
    REQ(dmaAdvance(600000,0,0,8,23040,0,0,a)&&a.bytes==23040&&!a.discontinuity);
    REQ(dmaAdvance(610000,0,0,8,23040,0,0,a)&&a.discontinuity);
    REQ(dmaAdvance(210000,0,0,4,3840,0,0,a)&&a.discontinuity&&a.offset==192);
    constexpr U64 day=86400ull*10000000;
    REQ(dmaAdvance(day,0,0,8,192000,0,0,a)&&a.bytes==33177600000ull&&a.offset==0&&a.discontinuity);
    REQ(!dmaAdvance(5,6,0,4,3840,0,0,a));
    REQ(!dmaAdvance(maxU64,0,1,4,3840,0,0,a));
    REQ(!dmaAdvance(10000,0,10000,4,3840,0,0,a));
    REQ(!dmaAdvance(10000,0,0,2,3840,0,0,a));
    REQ(!dmaAdvance(10000,0,0,4,0,0,0,a));
    REQ(!dmaAdvance(10000,0,0,4,3841,0,0,a));
    REQ(!dmaAdvance(10000,0,0,4,3840,maxU64-3,0,a));
    REQ(!dmaAdvance(10000,0,0,4,3840,0,maxU64-3,a));
    REQ(!dmaAdvance(10000,0,0,4,3840,1,0,a));
    unsigned long count=0;
    for(unsigned align=4;align<=8;align+=4){
        U64 last=0,carry=0,position=0;
        for(unsigned step=1;step<=500000;++step){
            U64 now=last+(step*7919ull)%1000000;
            REQ(dmaAdvance(now,last,carry,align,480*align,position,position,a));
            REQ(a.linear==(now/10000)*48*align&&a.offset==a.linear%(480*align));
            REQ(a.carry==now%10000&&a.bytes%align==0);
            last=now;carry=a.carry;position=a.linear;++count;
        }
    }
    std::printf("DMA_CLOCK_PASS: %lu jittered steps, long stalls, overflow and reset boundaries\n",count);
}
