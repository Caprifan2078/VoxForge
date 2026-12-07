#include "lease_publisher.h"
#include <cstdio>
using namespace voxlease;
struct Store {
    std::optional<std::uint64_t> value;
    bool failRead=false,failWrite=false,partialWrite=false,corruptWrite=false;
    int writes=0;
    ReadResult read(std::uint64_t& out){
        if(failRead)return ReadResult::error;
        if(!value)return ReadResult::absent;
        out=*value;return ReadResult::present;
    }
    bool write(std::uint64_t v){
        ++writes;
        if(failWrite&&!partialWrite)return false;
        value=corruptWrite?v^1:v;return !failWrite;
    }
};
#define REQ(x) do{if(!(x)){std::printf("PUBLISHER_FAIL line %d\n",__LINE__);return 1;}}while(0)
int main(){
    const Command bass{-50,-30,0,0,false,0};Command decoded;
    {Store s;Publisher p;REQ(p.start(s,bass,1234));REQ(decode(*s.value,1234,decoded)&&decoded.deadline==9000);REQ(p.renew(s,3234));REQ(decode(*s.value,3234,decoded)&&decoded.deadline==11000);REQ(p.stop(s,4000)&&decode(*s.value,4000,decoded)&&!decoded.enabled);REQ(p.stop(s,4001)&&s.writes==3);}
    {Store s;Publisher p,q;REQ(p.start(s,bass,0));REQ(!q.start(s,bass,1)&&s.writes==1);REQ(!p.renew(s,8000));REQ(!q.start(s,bass,8001));REQ(p.stop(s,8001));REQ(q.start(s,bass,8002));REQ(q.stop(s,8003));}
    {Store s;Publisher p;REQ(p.start(s,bass,0));s.value=*s.value^1;REQ(!p.renew(s,1000));REQ(!p.stop(s,1000)&&s.writes==1);}
    {Store s;Publisher p;s.failRead=true;REQ(!p.start(s,bass,0)&&s.writes==0);}
    {Store s;Publisher p;s.value=123;REQ(!p.start(s,bass,0)&&s.writes==0);}
    {Store s;Publisher p;s.failWrite=true;s.partialWrite=true;REQ(!p.start(s,bass,0)&&!p.running());s.failWrite=false;REQ(p.stop(s,1)&&decode(*s.value,1,decoded)&&!decoded.enabled);}
    {Store s;Publisher p;REQ(p.start(s,bass,0));s.failWrite=true;REQ(!p.renew(s,1000));s.failWrite=false;REQ(p.stop(s,1001));}
    {Store s;Publisher p;s.corruptWrite=true;REQ(!p.start(s,bass,0));REQ(!p.stop(s,1)&&s.writes==1);}
    {Store s;Publisher p;REQ(p.start(s,bass,2000));REQ(!p.renew(s,0));REQ(p.stop(s,2001));}
    {Store s;Publisher p;REQ(!p.start(s,bass,UINT64_MAX-1)&&s.writes==0);}
    {Store s;Publisher p;REQ(p.start(s,bass,0));s.failRead=true;REQ(!p.stop(s,1));s.failRead=false;REQ(p.stop(s,2));}
    {Store s;Publisher p,q;REQ(p.start(s,bass,0));REQ(!recoverExpired(s,7999)&&s.writes==1);REQ(recoverExpired(s,8000));REQ(decode(*s.value,8000,decoded)&&!decoded.enabled);REQ(q.start(s,bass,8001));REQ(!p.stop(s,8001));REQ(q.stop(s,8002));}
    {Store s;REQ(!recoverExpired(s,1000));s.value=123;REQ(!recoverExpired(s,1000)&&s.writes==0);}
    {Store s;Publisher p;REQ(p.start(s,bass,0));s.failWrite=true;REQ(!recoverExpired(s,8001));s.failWrite=false;REQ(recoverExpired(s,8002));}
    std::puts("LEASE_PUBLISHER_PASS: 14 scenarios, ownership, expiry, uncertain writes, explicit crash recovery");
}
