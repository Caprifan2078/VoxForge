package org.voxforge.lab;
import java.util.Arrays;
public final class RouteGuardTest {
    static void req(boolean b,String s){if(!b)throw new AssertionError(s);}
    public static void main(String[] args) throws Exception {
        req(RouteGuard.monitorGain(1,true)==.10f,"speaker cap");
        req(RouteGuard.monitorGain(.03f,true)==.03f,"lower gain");
        req(RouteGuard.monitorGain(Float.NaN,true)==0&&RouteGuard.monitorGain(-1,false)==0,"invalid gain");
        RouteGuard.Overload overload=new RouteGuard.Overload();
        short[] hot=new short[480],quiet=new short[480];Arrays.fill(hot,Short.MIN_VALUE);
        for(int i=0;i<29;i++)req(!overload.observe(hot),"transient overload");
        req(!overload.observe(quiet),"quiet resets counter");
        for(int i=0;i<29;i++)req(!overload.observe(hot),"not premature");
        req(overload.observe(hot),"300 ms overload stop");
        RouteGuard.MonitorMute mute=new RouteGuard.MonitorMute();
        req(mute.allowsSound(),"new session audible");
        for(int i=0;i<10000;i++){
            mute.toggle(960);req(mute.muted()&&!mute.allowsSound(),"hard mute");
            mute.wroteSilence(960);req(!mute.allowsSound(),"no automatic resume");
            mute.toggle(960);req(!mute.muted()&&!mute.allowsSound(),"buffer drain");
            mute.wroteSilence(959);req(!mute.allowsSound(),"incomplete drain");
            mute.wroteSilence(1);req(mute.allowsSound(),"explicit resume after drain");
        }
        mute.toggle(960);mute.reset();req(mute.allowsSound(),"fresh session reset");
        RouteGuard g=new RouteGuard();
        req(!g.observe(false)&&!g.isStopped(),"startup may wait");
        req(g.observe(true),"confirm");
        req(!g.observe(false)&&g.isStopped(),"loss latches");
        for(int i=0;i<10000;i++)req(!g.observe(true),"no unsafe automatic restart");
        g.reset();req(g.observe(true),"new session");
        Thread t=new Thread(g::stop);t.start();t.join();
        req(!g.observe(true),"manual stop is terminal");
        GainRamp ramp=new GainRamp();short[] a=new short[480];Arrays.fill(a,(short)12000);
        ramp.apply(a,1);req(a[0]==25&&a[479]==12000,"startup ramp");
        for(int i=1;i<a.length;i++)req(a[i]>=a[i-1],"monotonic gain");
        Arrays.fill(a,(short)12000);ramp.apply(a,0);
        req(a[0]==11975&&a[479]==0,"fade down");
        Arrays.fill(a,(short)12000);ramp.apply(a,Float.NaN);
        for(short x:a)req(x==0,"invalid gain");
        System.out.println("Route latch: 10000 blocked resumes; gain ramp checks passed");
    }
}
