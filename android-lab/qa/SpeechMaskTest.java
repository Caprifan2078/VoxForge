package org.voxforge.lab;
import java.io.*;
import java.util.Arrays;
public final class SpeechMaskTest {
    static void req(boolean x,String m){if(!x)throw new AssertionError(m);}
    public static void main(String[] args)throws Exception{
        for(int depth:new int[]{0,6,12,18,24,30})for(int count:new int[]{1,1535,1536,1537,48000,48001,StudioWav.LIMIT}){
            short[] pcm=new short[count];Arrays.fill(pcm,(short)12000);
            float[] p=new float[(count+SpeechMask.WINDOW-1)/SpeechMask.WINDOW];
            SpeechMask.Result stats=SpeechMask.apply(pcm,p,depth,()->false);
            int expected=(int)Math.round(12000*Math.pow(10,-depth/20.));
            for(short v:pcm)req(Math.abs(v-expected)<=1,"attenuation");
            req(stats.samples==count&&stats.protectedSamples==0&&stats.speechSamples==0,"silence stats");
            Arrays.fill(pcm,(short)-32768);Arrays.fill(p,1);
            stats=SpeechMask.apply(pcm,p,depth,()->false);
            for(short v:pcm)req(v==-32768,"speech altered");
            req(stats.speechSamples==count&&stats.protectedSamples==count,"speech stats");
        }
        short[] pcm=new short[48*SpeechMask.WINDOW];Arrays.fill(pcm,(short)10000);
        float[] p=new float[48];p[24]=.8f;
        SpeechMask.Result stats=SpeechMask.apply(pcm,p,18,()->false);
        req(stats.speechSamples==SpeechMask.WINDOW&&stats.protectedSamples==15*SpeechMask.WINDOW,"padding stats");
        req(pcm[24*SpeechMask.WINDOW]==10000&&pcm[0]<1300&&pcm[pcm.length-1]<1300,"speech/pause separation");
        for(int i=1;i<pcm.length;i++)req(Math.abs(pcm[i]-pcm[i-1])<=70,"gain discontinuity");
        try{SpeechMask.apply(pcm,p,18,()->true);throw new AssertionError("cancel accepted");}catch(InterruptedIOException expected){}
        p[0]=Float.NaN;
        try{SpeechMask.apply(pcm,p,18,()->false);throw new AssertionError("invalid probability accepted");}catch(IOException expected){}
        System.out.println("Speech mask: 84 length/depth cases, exact speech preservation, ramp bounds, padding and cancellation PASS");
    }
}
