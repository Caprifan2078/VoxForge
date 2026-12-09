package org.voxforge.lab;
import java.io.*;

/** Bounded RIFF PCM16 mono/stereo reader. Never treats unsigned RIFF lengths as signed. */
final class WavImport {
    private static final long MAX_RIFF=16L*1024*1024;
    private static int u16(DataInput in)throws IOException{return in.readUnsignedByte()|(in.readUnsignedByte()<<8);}
    private static long u32(DataInput in)throws IOException{return (long)u16(in)|((long)u16(in)<<16);}
    private static void checkCancelled(StudioWav.Cancel cancel)throws InterruptedIOException{
        if(cancel.cancelled())throw new InterruptedIOException("Импорт отменён");
    }
    private static void skip(DataInputStream in,long n,byte[] scratch,StudioWav.Cancel cancel)throws IOException{
        // FileInputStream.skip can succeed past EOF. Read the declared bytes
        // in bounded chunks to validate metadata and padding on real files.
        while(n>0){
            checkCancelled(cancel);
            int k=in.read(scratch,0,(int)Math.min(n,scratch.length));
            if(k<=0)throw new EOFException("Повреждённый WAV");
            n-=k;
        }
        checkCancelled(cancel);
    }
    static int convert(InputStream source,File raw,StudioWav.Cancel cancel)throws IOException{
        DataInputStream in=new DataInputStream(new BufferedInputStream(source));
        if(in.readInt()!=0x52494646)throw new IOException("Ожидается RIFF WAV");
        long riff=u32(in);
        if(riff<4||riff>MAX_RIFF||in.readInt()!=0x57415645)throw new IOException("Неверный или слишком большой WAV");
        long left=riff-4;int channels=0,rate=0,align=0;boolean fmt=false;
        byte[] scratch=new byte[8192];
        while(left>=8){
            if(cancel.cancelled())throw new InterruptedIOException("Импорт отменён");
            int tag=in.readInt();long len=u32(in);left-=8;
            long padded=len+(len&1);
            if(padded>left)throw new EOFException("Повреждённый WAV");
            if(tag==0x666d7420){
                if(fmt||len<16)throw new IOException("Неверный fmt");
                int format=u16(in);channels=u16(in);long sr=u32(in),byteRate=u32(in);align=u16(in);int bits=u16(in);
                if(format!=1||bits!=16||(channels!=1&&channels!=2)||(sr!=44100&&sr!=48000)||align!=channels*2||byteRate!=sr*align)
                    throw new IOException("Поддерживается PCM16 WAV, моно/стерео, 44,1 или 48 кГц");
                rate=(int)sr;fmt=true;skip(in,padded-16,scratch,cancel);
            }else if(tag==0x64617461){
                if(!fmt||len==0||len%align!=0||len/align>rate*30L)throw new IOException("WAV: максимум 30 секунд, корректные PCM-кадры");
                int n=(int)(len/align);
                short[] mono=new short[n];
                byte[] block=new byte[4096*align];
                for(int start=0;start<n;start+=4096){
                    checkCancelled(cancel);
                    int frames=Math.min(4096,n-start);
                    in.readFully(block,0,frames*align);
                    for(int i=0,j=0;i<frames;i++,j+=align){
                        int a=(short)((block[j]&255)|(block[j+1]<<8));
                        mono[start+i]=(short)(channels==1?a:Math.round((a+(short)((block[j+2]&255)|(block[j+3]<<8)))/2f));
                    }
                }
                // Validate trailing RIFF chunks too, rather than accepting a truncated container.
                skip(in,padded-len,scratch,cancel);left-=padded;
                while(left>=8){checkCancelled(cancel);in.readInt();long k=u32(in);left-=8;long pad=k+(k&1);if(pad>left)throw new EOFException("Повреждённый WAV");skip(in,pad,scratch,cancel);left-=pad;}
                if(left!=0)throw new EOFException("Неверная граница RIFF");
                return writeMono(mono,n,rate,raw,cancel);
            }else skip(in,padded,scratch,cancel);
            left-=padded;
        }
        throw new IOException("Нет PCM-данных");
    }
    static int writeMono(short[] mono,int n,int rate,File raw,StudioWav.Cancel cancel)throws IOException{
        if(n<=0||n>mono.length||(rate!=44100&&rate!=48000)||n>rate*30L)throw new IOException("Неверная длительность или частота");
        if(cancel.cancelled())throw new InterruptedIOException("Импорт отменён");
        int outCount=rate==48000?n:(int)Math.round(n*160.0/147);
        try(DataOutputStream out=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(raw)))){
            if(rate==48000){
                for(int offset=0;offset<n;offset+=4096){
                    checkCancelled(cancel);
                    StudioWav.writeSamples(out,mono,offset,Math.min(4096,n-offset));
                }
            }else resample(mono,n,out,outCount,cancel);
            checkCancelled(cancel);
        }
        return outCount;
    }
    // Rational 160/147 upsampling, 48-tap Blackman-windowed sinc, precomputed phase kernels.
    private static final int RADIUS=24;
    private static final class Kernels {
        static final double[][] TABLE=buildKernel();
    }
    private static double[][] buildKernel(){
        final int radius=RADIUS;
        double[][] kernel=new double[160][radius*2];
        for(int p=0;p<160;p++){
            double sum=0;
            for(int j=0;j<radius*2;j++){
                double x=j-radius+1-p/160.0;
                double sinc=Math.abs(x)<1e-10?1:Math.sin(Math.PI*x)/(Math.PI*x);
                double window=.42+.5*Math.cos(Math.PI*x/radius)+.08*Math.cos(2*Math.PI*x/radius);
                kernel[p][j]=sinc*window;sum+=kernel[p][j];
            }
            for(int j=0;j<radius*2;j++)kernel[p][j]/=sum;
        }
        return kernel;
    }
    private static void resample(short[] a,int length,DataOutput out,int count,StudioWav.Cancel cancel)throws IOException{
        final double[][] kernel=Kernels.TABLE;
        for(int i=0;i<count;i++){
            if((i&1023)==0&&cancel.cancelled())throw new InterruptedIOException("Импорт отменён");
            int pos=i*147/160,phase=i*147%160,first=pos-RADIUS+1;
            double[] weights=kernel[phase];
            double v=0;
            if(first>=0&&first<=length-weights.length){
                for(int j=0;j<weights.length;j++)v+=a[first+j]*weights[j];
            }else{
                for(int j=0;j<weights.length;j++)v+=a[Math.max(0,Math.min(length-1,first+j))]*weights[j];
            }
            StudioWav.le16(out,(int)Math.max(-32768,Math.min(32767,Math.round(v))));
        }
    }
}
