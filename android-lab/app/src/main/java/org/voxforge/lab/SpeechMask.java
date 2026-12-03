package org.voxforge.lab;

import java.io.IOException;
import java.io.InterruptedIOException;
import java.util.Arrays;

/** Duration-preserving, padded speech mask. No native dependency. */
final class SpeechMask {
    static final int WINDOW=1536, PADDING=7;
    static final class Result {
        final int samples,speechSamples,protectedSamples;
        Result(int samples,int speechSamples,int protectedSamples){
            this.samples=samples;this.speechSamples=speechSamples;this.protectedSamples=protectedSamples;
        }
        double speechSeconds(){return speechSamples/(double)StudioWav.RATE;}
        double pauseSeconds(){return (samples-protectedSamples)/(double)StudioWav.RATE;}
    }
    static Result apply(short[] pcm,float[] p,int depthDb,StudioWav.Cancel cancel)throws IOException{
        if(pcm.length<=0||pcm.length>StudioWav.LIMIT||p.length!=(pcm.length+WINDOW-1)/WINDOW||depthDb<0||depthDb>30)
            throw new IOException("Invalid speech mask");
        boolean[] keep=new boolean[p.length];
        int speech=0,protectedCount=0;
        for(int i=0;i<p.length;i++){
            if(!Float.isFinite(p[i])||p[i]<0||p[i]>1)throw new IOException("Invalid speech probability");
            if(p[i]>=.5f)speech+=Math.min(WINDOW,pcm.length-i*WINDOW);
            if(p[i]>=.35f)Arrays.fill(keep,Math.max(0,i-PADDING),Math.min(keep.length,i+PADDING+1),true);
        }
        for(int i=0;i<keep.length;i++)if(keep[i])protectedCount+=Math.min(WINDOW,pcm.length-i*WINDOW);
        final float floor=(float)Math.pow(10,-depthDb/20.);
        float gain=keep[0]?1:floor;
        // A 12 ms release and 3 ms attack, with protected speech boundaries.
        final float down=(1-floor)/(StudioWav.RATE*.012f),up=(1-floor)/(StudioWav.RATE*.003f);
        for(int i=0;i<pcm.length;i++){
            if((i&4095)==0&&cancel.cancelled())throw new InterruptedIOException("Отменено");
            float target=keep[i/WINDOW]?1:floor;
            gain+=Math.max(-down,Math.min(up,target-gain));
            pcm[i]=(short)Math.round(pcm[i]*gain);
        }
        if(cancel.cancelled())throw new InterruptedIOException("Отменено");
        return new Result(pcm.length,speech,protectedCount);
    }
}
