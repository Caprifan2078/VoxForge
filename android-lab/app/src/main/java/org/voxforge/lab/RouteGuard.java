package org.voxforge.lab;
import java.util.concurrent.atomic.AtomicInteger;
/** A confirmed audio route may never silently resume after loss. */
final class RouteGuard {
    static float monitorGain(float value,boolean speaker){if(!Float.isFinite(value))return 0;return Math.max(0,Math.min(speaker?.10f:1f,value));}
    /** Conservative overload stop, not an acoustic feedback detector.
     * A heavily clipped input for 300 ms requires explicit restart. */
    static final class Overload {
        private int consecutive;
        boolean observe(short[] pcm){
            int clipped=0;
            for(short value:pcm)if(Math.abs((int)value)>=32000)clipped++;
            consecutive=clipped*4>=pcm.length&&pcm.length>0?Math.min(30,consecutive+1):0;
            return consecutive>=30;
        }
    }
    private static final int WAIT=0, CONFIRMED=1, STOPPED=2;
    private final AtomicInteger state=new AtomicInteger(WAIT);
    void reset(){state.set(WAIT);}
    void stop(){state.set(STOPPED);}
    boolean isStopped(){return state.get()==STOPPED;}
    boolean observe(boolean correct){
        while(true){
            int s=state.get();
            if(s==STOPPED)return false;
            if(correct){
                if(s==CONFIRMED)return true;
                if(state.compareAndSet(WAIT,CONFIRMED))return true;
            }else{
                if(s==WAIT)return false;
                if(state.compareAndSet(CONFIRMED,STOPPED))return false;
            }
        }
    }
}
