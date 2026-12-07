package org.voxforge.lab;
import android.media.AudioRecord;
import android.media.AudioRecordingConfiguration;
import android.os.Build;

/** Checks only our own AudioRecord session, never other applications' audio. */
final class CaptureHealth {
    private long next;
    void check(AudioRecord record,long now){
        if(record==null||Build.VERSION.SDK_INT<29||now<next)return;
        next=now+250_000_000L;
        AudioRecordingConfiguration config=record.getActiveRecordingConfiguration();
        if(config!=null&&config.isClientSilenced())
            throw new IllegalStateException("Android заглушил наш микрофон. Закройте другой звонок или запись и запустите снова.");
    }
}
