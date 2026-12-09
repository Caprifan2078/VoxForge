package org.voxforge.lab;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.AudioRecordingConfiguration;
import android.os.Build;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;

/** Observe our own session without binder queries in the real-time loop. */
final class CaptureHealth implements AutoCloseable {
    private final AudioRecord record;
    private AudioManager.AudioRecordingCallback callback;
    private final AtomicBoolean silenced=new AtomicBoolean();
    CaptureHealth(AudioRecord record){
        this.record=record;
        if(record!=null&&Build.VERSION.SDK_INT>=29){
            final int session=record.getAudioSessionId();
            callback=new AudioManager.AudioRecordingCallback(){
                @Override public void onRecordingConfigChanged(List<AudioRecordingConfiguration> configs){
                    // The callback may run on any system dispatcher. No UI or
                    // audio processing here, only a one-way session-local latch.
                    for(AudioRecordingConfiguration config:configs)
                        if(config.getClientAudioSessionId()==session&&config.isClientSilenced())
                            silenced.set(true);
                }
            };
            record.registerAudioRecordingCallback(Runnable::run,callback);
        }
    }
    void check(){
        if(silenced.get())throw new IllegalStateException("Android заглушил наш микрофон. Закройте другой звонок или запись и запустите снова.");
    }
    @Override public void close(){
        if(Build.VERSION.SDK_INT>=29&&callback!=null){
            try{record.unregisterAudioRecordingCallback(callback);}catch(RuntimeException ignored){}
            callback=null;
        }
    }
}
