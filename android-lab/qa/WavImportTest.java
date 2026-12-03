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
        raw.delete();System.out.println("WAV import: four formats, odd RIFF padding, truncation, cancellation and limit passed");
    }
}
