package org.voxforge.lab;
import java.io.*;
import java.nio.file.*;
public final class StudioWavTest {
    static void req(boolean b,String s){if(!b)throw new AssertionError(s);}
    public static void main(String[] args)throws Exception{
        File dir=Files.createTempDirectory("voxwavtest").toFile(), raw=new File(dir,"raw"), wav=new File(dir,"result");
        int[] counts={1,479,480,481,991,48000,StudioWav.LIMIT};
        for(int n:counts){
            try(DataOutputStream o=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(raw)))){
                for(int i=0;i<n;i++)StudioWav.le16(o,i%20000-10000);
            }
            StudioWav.finishRaw(raw,wav,n);req(wav.length()==44L+n*2,"original length");
            // Simulate exact 480-sample algorithm delay.
            short[] last=new short[480];
            StudioWav.render(raw,wav,n,480,(in,out)->{System.arraycopy(last,0,out,0,480);System.arraycopy(in,0,last,0,480);},()->false);
            req(wav.length()==44L+n*2,"render length");
            try(DataInputStream in=new DataInputStream(new BufferedInputStream(new FileInputStream(wav)))){
                req(in.readInt()==0x52494646,"RIFF signature");in.skipBytes(40);
                for(int i=0;i<n;i++)req(StudioWav.readSample(in)==(short)(i%20000-10000),"sample alignment");
            }
        }
        try{StudioWav.render(raw,wav,StudioWav.LIMIT,0,(a,b)->{},()->true);throw new AssertionError("cancel accepted");}catch(InterruptedIOException expected){}
        try{StudioWav.render(raw,wav,100,0,(a,b)->{},()->false);throw new AssertionError("length accepted");}catch(IOException expected){}
        raw.delete();wav.delete();dir.delete();System.out.println("Studio WAV: 7 durations through 30s, exact delay alignment, cancellation and invalid length passed");
    }
}
