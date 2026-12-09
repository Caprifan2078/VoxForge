package org.voxforge.lab;
import java.io.*;

/** Bounded, cancellable streaming copy. Does not own or close caller streams. */
final class StudioTransfer {
    static final long MAX_BYTES=44L+StudioWav.LIMIT*2L;
    static void check(StudioWav.Cancel cancel)throws InterruptedIOException {
        if(cancel.cancelled())throw new InterruptedIOException("Отменено");
    }
    static void copyExact(InputStream in,OutputStream out,long expected,StudioWav.Cancel cancel)throws IOException {
        if(expected<44||expected>MAX_BYTES)throw new IOException("Некорректный размер WAV");
        byte[] buffer=new byte[8192];
        long count=0;
        while(count<expected){
            check(cancel);
            int n=in.read(buffer,0,(int)Math.min(buffer.length,expected-count));
            if(n<=0)throw new EOFException("Неполный WAV");
            check(cancel);
            out.write(buffer,0,n);count+=n;
        }
        check(cancel);
        if(in.read()!=-1)throw new IOException("Размер WAV изменился");
        out.flush();
        check(cancel);
    }
}
