package org.voxforge.lab;
import java.io.*;
/** PCM16 mono 48 kHz WAV, bounded to 30 seconds; aligned, streaming offline DSP. */
final class StudioWav {
    static final int RATE=48000, FRAME=480, LIMIT=RATE*30;
    interface Dsp { void process(short[] input,short[] output) throws IOException; }
    interface Cancel { boolean cancelled(); }
    /** Stage a recording independently of the currently displayed take. */
    static final class Take implements AutoCloseable {
        final File raw,wav;
        private boolean retained,finished;
        Take(File directory)throws IOException{
            raw=File.createTempFile("take-",".pcm",directory);
            try{wav=File.createTempFile("take-",".wav",directory);}
            catch(IOException|RuntimeException e){raw.delete();throw e;}
        }
        void finish(int samples)throws IOException{
            finishRaw(raw,wav,samples);finished=true;
        }
        void retain(){
            if(!finished)throw new IllegalStateException("unfinished take");
            retained=true;
        }
        @Override public void close(){if(!retained){raw.delete();wav.delete();}}
    }
    static void le16(DataOutput out,int n)throws IOException{out.writeByte(n);out.writeByte(n>>>8);}
    static void le32(DataOutput out,int n)throws IOException{le16(out,n);le16(out,n>>>16);}
    static void header(DataOutput o,int samples)throws IOException{
        if(samples<0||samples>LIMIT)throw new IOException("invalid sample count");
        o.writeBytes("RIFF");le32(o,36+samples*2);o.writeBytes("WAVEfmt ");le32(o,16);
        le16(o,1);le16(o,1);le32(o,RATE);le32(o,RATE*2);le16(o,2);le16(o,16);
        o.writeBytes("data");le32(o,samples*2);
    }
    static void writeSamples(DataOutput out,short[] a,int start,int n)throws IOException{
        for(int i=start;i<start+n;i++)le16(out,a[i]);
    }
    static short readSample(DataInput in)throws IOException{return (short)(in.readUnsignedByte()|(in.readUnsignedByte()<<8));}
    static void finishRaw(File raw,File wav,int samples)throws IOException{
        if(raw.length()!=2L*samples||samples<=0||samples>LIMIT)throw new IOException("invalid recording");
        try(DataOutputStream out=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(wav)));
            InputStream in=new BufferedInputStream(new FileInputStream(raw))){
            header(out,samples);byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)out.write(b,0,n);
        }
    }
    static void render(File raw,File wav,int samples,int delay,Dsp dsp,Cancel cancel)throws IOException{
        if(samples<=0||samples>LIMIT||raw.length()!=2L*samples||delay<0||delay>RATE)
            throw new IOException("invalid render input");
        short[] in=new short[FRAME],out=new short[FRAME];
        int written=0;
        try(DataInputStream src=new DataInputStream(new BufferedInputStream(new FileInputStream(raw)));
            DataOutputStream dst=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(wav)))){
            header(dst,samples);
            for(int offset=0;offset<samples+delay;offset+=FRAME){
                if(cancel.cancelled())throw new InterruptedIOException("render cancelled");
                for(int i=0;i<FRAME;i++)in[i]=offset+i<samples?readSample(src):0;
                dsp.process(in,out);
                int start=Math.max(0,delay-offset);
                int end=Math.min(FRAME,samples+delay-offset);
                if(end>start){writeSamples(dst,out,start,end-start);written+=end-start;}
            }
        }
        if(written!=samples)throw new IOException("render length mismatch");
    }
}
