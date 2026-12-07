#include "identity_policy.h"
#include <cstdio>
#define REQ(x) do{if(!(x)){std::printf("IDENTITY_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    using namespace voxid;
    const wchar_t good[]=L"Root\\VOXFORGEVIRTUALMICLAB\0";
    const wchar_t multi[]=L"OTHER\0root\\voxforgevirtualmiclab\0";
    const wchar_t suffix[]=L"ROOT\\VoxForgeVirtualMicLab2\0";
    const wchar_t broken[]=L"ROOT\\VoxForgeVirtualMicLab\0\0OTHER\0";
    REQ(hasHardware(good,sizeof(good)/sizeof(wchar_t)));
    REQ(hasHardware(multi,sizeof(multi)/sizeof(wchar_t)));
    REQ(!hasHardware(suffix,sizeof(suffix)/sizeof(wchar_t)));
    REQ(!hasHardware(broken,sizeof(broken)/sizeof(wchar_t)));
    REQ(!hasHardware(good,sizeof(good)/sizeof(wchar_t)-1));
    REQ(!hasHardware(nullptr,100));REQ(!hasHardware(good,0));
    REQ(equal(service,L"VOXFORGEVIRTUALMICLAB"));REQ(!equal(service,L"VoxForgeVirtualMicLab2"));
    REQ(onePair({1,42},{1,42}));REQ(!onePair({1,42},{1,43}));
    REQ(!onePair({2,42},{1,42}));REQ(!onePair({1,42},{0,42}));
    std::puts("IDENTITY_POLICY_PASS: exact MULTI_SZ, malformed input, service and pair isolation");
}
