package org.voxforge.lab;
import java.io.*;
import java.nio.file.*;
public final class WavImportTest {
    static void req(boolean b,String s){if(!b)throw new AssertionError(s);}
    static byte[] fixture(int rate,int channels,int n)throws IOException{
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();DataOutputStream o=new DataOutputStream(bytes);
        o.writeBytes("RIFF");StudioWav.le32(o,36+10+n*channels*2);o.writeBytes("WAVEfmt ");StudioWav.le32(o,16);
        StudioWav.le16(o,1);StudioWav.le16(o,channels);StudioWav.le32(o,rate);StudioWav.le32(o,rate*channels*2);
        StudioWav.le16(o,channels*2);StudioWav.le16(o,16);
        o.writeBytes("JUNK");StudioWav.le32(o,1);o.writeByte(5);o.writeByte(0);
        o.writeBytes("data");StudioWav.le32(o,n*channels*2);
        for(int i=0;i<n;i++){
            int a=(int)Math.round(10000*Math.sin(2*Math.PI*1000*i/rate));
            StudioWav.le16(o,a);if(channels==2)StudioWav.le16(o,a);
        }
        return bytes.toByteArray();
    }
    public static void main(String[] args)throws Exception{
        File raw=Files.createTempFile("vox-import-test",".pcm").toFile();
        for(int sr:new int[]{44100,48000})for(int ch:new int[]{1,2}){
            byte[] wave=fixture(sr,ch,sr);
            req(WavImport.convert(new ByteArrayInputStream(wave),raw,()->false)==48000,"duration");
            req(raw.length()==96000,"raw size");
            double error=0;
            try(DataInputStream in=new DataInputStream(new BufferedInputStream(new FileInputStream(raw)))){
                for(int i=0;i<48000;i++){
                    double expected=10000*Math.sin(2*Math.PI*1000*i/48000);
                    int sample=StudioWav.readSample(in);
                    if(i>=32&&i<47968)error+=(sample-expected)*(sample-expected);
                }
            }
            double rmse=Math.sqrt(error/47936);req(rmse<3,"sine accuracy: "+rmse);
            System.out.println(sr+" Hz "+ch+" ch -> 48 kHz, RMSE "+rmse);
            try{WavImport.convert(new ByteArrayInputStream(java.util.Arrays.copyOf(wave,wave.length-1)),raw,()->false);throw new AssertionError("truncation");}catch(EOFException expected){}
        }
        try{WavImport.convert(new ByteArrayInputStream(fixture(48000,1,1)),raw,()->true);throw new AssertionError("cancel");}catch(InterruptedIOException expected){}
        try{WavImport.convert(new ByteArrayInputStream(fixture(48000,1,48000*30+1)),raw,()->false);throw new AssertionError("duration cap");}catch(IOException expected){}
        // Cancellation must interrupt a large trailing RIFF chunk, not just
        // reject after the entire metadata block has already been consumed.
        byte[] small=fixture(48000,1,1);
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        DataOutputStream extra=new DataOutputStream(bytes);
        extra.write(small);extra.writeBytes("JUNK");StudioWav.le32(extra,1024*1024);
        extra.write(new byte[1024*1024]);extra.flush();
        byte[] extended=bytes.toByteArray();int riff=extended.length-8;
        for(int i=0;i<4;i++)extended[4+i]=(byte)(riff>>>(8*i));
        ByteArrayInputStream source=new ByteArrayInputStream(extended);
        try{
            WavImport.convert(source,raw,()->extended.length-source.available()>65536);
            throw new AssertionError("metadata cancellation");
        }catch(InterruptedIOException expected){
            req(extended.length-source.available()<131072,"metadata cancellation too late");
        }
        // A real file stream can seek beyond EOF; skipBytes alone cannot prove chunk integrity.
        File disk=Files.createTempFile("vox-riff-tail",".wav").toFile();
        try{
            Files.write(disk.toPath(),extended);
            try(InputStream in=new FileInputStream(disk)){
                req(WavImport.convert(in,raw,()->false)==1,"valid trailing chunk");
            }
            for(int length:new int[]{small.length+8+1,extended.length-1}){
                Files.write(disk.toPath(),java.util.Arrays.copyOf(extended,length));
                Files.write(raw.toPath(),new byte[]{1,2,3});
                try(InputStream in=new FileInputStream(disk)){
                    try{WavImport.convert(in,raw,()->false);throw new AssertionError("truncated disk metadata accepted");}
                    catch(EOFException expected){}
                }
                req(java.util.Arrays.equals(Files.readAllBytes(raw.toPath()),new byte[]{1,2,3}),"invalid input overwrote raw");
            }
        }finally{disk.delete();}
        // Direct 48 kHz PCM copying is cancellable too.
        java.util.concurrent.atomic.AtomicInteger checks=new java.util.concurrent.atomic.AtomicInteger();
        try{
            WavImport.writeMono(new short[48000],48000,48000,raw,()->checks.incrementAndGet()>=4);
            throw new AssertionError("PCM cancellation");
        }catch(InterruptedIOException expected){req(raw.length()<96000,"PCM cancellation too late");}
        // Resampling must ignore any unused tail in the decoder's allocated buffer.
        short[] withTail=new short[44100];
        java.util.Arrays.fill(withTail,0,22050,(short)1234);
        java.util.Arrays.fill(withTail,22050,44100,(short)-30000);
        req(WavImport.writeMono(withTail,22050,44100,raw,()->false)==24000,"logical length");
        try(DataInputStream in=new DataInputStream(new FileInputStream(raw))){
            for(int i=0;i<24000;i++)req(Math.abs(StudioWav.readSample(in)-1234)<=1,"unused decoder tail leaked");
        }
        byte[] full=fixture(44100,2,44100*30);
        long started=System.nanoTime();
        req(WavImport.convert(new ByteArrayInputStream(full),raw,()->false)==1440000,"full 30s duration");
        req(raw.length()==2880000,"full 30s PCM size");
        System.out.printf(java.util.Locale.ROOT,"WAV_IMPORT_30S ms=%.1f%n",(System.nanoTime()-started)/1e6);
        raw.delete();System.out.println("WAV import: four formats, odd RIFF padding, truncation, cancellation and limit passed");
    }
}
