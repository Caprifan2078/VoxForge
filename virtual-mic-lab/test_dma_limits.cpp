#include "dma_limits.h"
#include <cstdio>
#include <initializer_list>
#include <climits>
#define REQ(x) do {if(!(x)){std::printf("DMA_LIMIT_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    using voxmic::dmaRequest;
    REQ(dmaRequest(1920,4,2));REQ(dmaRequest(3840,8,2));
    REQ(dmaRequest(4,4,0));REQ(dmaRequest(8,8,0));
    REQ(dmaRequest(96000,4,1));REQ(dmaRequest(192000,8,1));
    REQ(!dmaRequest(96004,4,0));REQ(!dmaRequest(192008,8,0));
    REQ(!dmaRequest(0,4,0));REQ(!dmaRequest(1,0,0));
    REQ(!dmaRequest(1920,2,2));REQ(!dmaRequest(UINT_MAX,4,0));
    REQ(!dmaRequest(1921,4,1));REQ(!dmaRequest(1920,4,7));
    REQ(!dmaRequest(1920,4,11));REQ(!dmaRequest(192,4,2));
    REQ(dmaRequest(192,4,1));REQ(!dmaRequest(4,4,UINT_MAX));
    unsigned long count=0;
    for(unsigned align: {4u,8u})for(unsigned frames=1;frames<=24001;++frames){
        for(unsigned n=0;n<65;++n){
            bool expected=frames<=24000&&(n==0||(frames%n==0&&frames/n>=48));
            REQ(dmaRequest(frames*align,align,n)==expected);++count;
        }
    }
    std::printf("DMA_LIMIT_PASS: %lu combinations plus boundary cases\n",count);
}
