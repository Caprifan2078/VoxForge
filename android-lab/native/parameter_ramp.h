#pragma once
#include <algorithm>
#include <cmath>

namespace voxlab {
// One update per 10 ms block. The first valid target is applied immediately;
// subsequent changes settle in five blocks, with no sample buffering.
// Retargeting starts from the current value, never from a stale endpoint.
class ParameterRamp {
    float current_=0, target_=0;
    int remaining_=0;
    bool initialized_=false;
public:
    float update(float target,float limit,int blocks=5) {
        target=std::isfinite(target)?std::clamp(target,-limit,limit):0.f;
        if(!initialized_){
            initialized_=true;
            current_=target_=target;
            return current_;
        }
        if(target!=target_){target_=target;remaining_=std::clamp(blocks,1,20);}
        if(remaining_>0){
            current_+=(target_-current_)/remaining_;
            if(--remaining_==0)current_=target_;
        }
        return current_;
    }
};
}
