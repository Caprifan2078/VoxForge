package org.voxforge.lab;
/** Bounded, allocation-free gain automation. Route failure is independently hard-muted. */
final class GainRamp {
    private float last=0;
    void apply(short[] data,float target){
        if(!Float.isFinite(target))target=0;
        target=Math.max(0,Math.min(1,target));
        if(data.length==0)return;
        float start=last;
        for(int i=0;i<data.length;i++){
            float g=start+(target-start)*(i+1)/data.length;
            data[i]=(short)Math.round(data[i]*g);
        }
        last=target;
    }
}
