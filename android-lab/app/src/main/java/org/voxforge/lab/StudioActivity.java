package org.voxforge.lab;
import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.media.*;
import android.os.Bundle;
import android.widget.*;
import java.io.*;

public final class StudioActivity extends Activity {
    private static final int MIC=32, EXPORT=33, IMPORT=34;
    private File directory,raw,original,processed;
    private int samples;
    private volatile boolean recording,cancel,dead;
    private Thread worker;
    private MediaPlayer player;
    private boolean visible;
    private TextView status;
    private Button record,stop,render,neural,playDry,playWet,export,share,clearShares,erase,importWav,tryDemo;
    private TextView resultInfo;
    private String renderedVoice="";
    private UiStyle.Choice mode, voice;
    private int effect;
    private SeekBar pitch,formant,mix,neuralDepth;
    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private TextView label(String t,int size){TextView v=new TextView(this);v.setText(t);v.setTextSize(size);v.setTextColor(Color.WHITE);return v;}
    private Button button(LinearLayout root,String t,Runnable run){Button b=new Button(this);b.setText(t);UiStyle.action(b,t.startsWith("Обработать")||t.startsWith("● Записать"),t.startsWith("■"));LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.setMargins(0,dp(3),0,dp(3));root.addView(b,lp);b.setOnClickListener(v->run.run());return b;}
    private LinearLayout section(LinearLayout root,String title,String subtitle){
        LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackground(UiStyle.bg(panel,0xff172431,0xff304252));panel.setPadding(dp(12),dp(10),dp(12),dp(10));
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.setMargins(0,dp(8),0,dp(4));root.addView(panel,lp);
        TextView heading=label(title,17);heading.setTypeface(null,android.graphics.Typeface.BOLD);panel.addView(heading);
        if(subtitle!=null){TextView info=label(subtitle,12);info.setTextColor(0xffb7c8d8);info.setPadding(0,dp(4),0,dp(6));panel.addView(info);}
        return panel;
    }
    private SeekBar slider(LinearLayout root,String name,int min,int max,int value){return slider(root,name,min,max,value,1);}
    private SeekBar slider(LinearLayout root,String name,int min,int max,int value,int steps){
        TextView t=label(name+": "+value,16);root.addView(t);
        SeekBar s=new SeekBar(this);s.setMax((max-min)*steps);s.setProgress((value-min)*steps);s.setContentDescription(name);UiStyle.slider(s);root.addView(s);
        s.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onProgressChanged(SeekBar bar,int v,boolean user){t.setText(name+": "+(steps==1?Integer.toString(v+min):Float.toString(v/(float)steps+min)));}
            public void onStartTrackingTouch(SeekBar b){} public void onStopTrackingTouch(SeekBar b){}
        });return s;
    }
    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        try{
            directory=StudioCache.open(getCacheDir());
            raw=new File(directory,"capture.pcm");original=new File(directory,"original.wav");processed=new File(directory,"processed.wav");
        }catch(IOException e){Toast.makeText(this,"Нет доступа к кэшу",Toast.LENGTH_LONG).show();finish();return;}
        ScrollView scroll=new ScrollView(this);LinearLayout root=new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);root.setPadding(dp(12),dp(12),dp(12),dp(12));root.setBackgroundColor(0xff101923);
        // Insets belong to the viewport, not to content that scrolls away.
        scroll.setBackgroundColor(0xff101923);scroll.setClipToPadding(true);
        scroll.setOnApplyWindowInsetsListener((v,i)->{v.setPadding(i.getSystemWindowInsetLeft(),i.getSystemWindowInsetTop(),i.getSystemWindowInsetRight(),i.getSystemWindowInsetBottom());return i;});
        scroll.addView(root);setContentView(scroll);
        TextView title=label("VOXFORGE / STUDIO",25);title.setTextColor(0xff69e4d7);title.setTypeface(null,android.graphics.Typeface.BOLD);root.addView(title);
        TextView subtitle=label("Запись и обработка · локально",13);subtitle.setTextColor(0xffb7c8d8);root.addView(subtitle);
        LinearLayout input=section(root,"01  Источник","Запишите голос или откройте готовое аудио.");
        status=label("Нет записи",15);input.addView(status);
        record=button(input,"● Записать голос",this::askRecord);
        importWav=button(input,"Открыть аудио • до 30 с",this::requestImport);
        tryDemo=button(input,"Попробовать на примере",()->importSource(()->getAssets().open("voices/original.wav"),true));
        stop=button(input,"■ Стоп",()->{recording=false;cancel=true;stopPlayback();});
        LinearLayout processing=section(root,"02  Голос","Выберите эффект, затем обработайте запись.");
        voice=new UiStyle.Choice(this,"Голос",VoiceCatalog.labels());processing.addView(voice);
        LinearLayout advanced=new LinearLayout(this);advanced.setOrientation(LinearLayout.VERTICAL);advanced.setVisibility(android.view.View.GONE);
        Button settings=button(processing,"Ручные настройки ⌄",()->advanced.setVisibility(advanced.getVisibility()==android.view.View.VISIBLE?android.view.View.GONE:android.view.View.VISIBLE));
        processing.addView(advanced);
        mode=new UiStyle.Choice(this,"Движок",VoiceCatalog.engineLabels());mode.setSelection(3);advanced.addView(mode);
        pitch=slider(advanced,"Высота", -12,12,0,4);formant=slider(advanced,"Тембр",-6,6,0,4);mix=slider(advanced,"Очистка, %",0,100,100);
        voice.onChange(n->{
            VoiceCatalog.Voice v=VoiceCatalog.ALL[n];effect=v.effect;mode.setSelection(v.mode==4&&VoiceCatalog.classicEngine(mode.getSelectedItemPosition())?mode.getSelectedItemPosition():v.mode);pitch.setProgress(VoiceCatalog.pitchProgress(v.pitch));formant.setProgress(VoiceCatalog.formantProgress(v.formant));mix.setProgress(v.mix);
        });
        voice.setSelection(VoiceCatalog.valid(getIntent().getIntExtra("voice",0)));
        render=button(processing,"Обработать запись",this::render);
        LinearLayout result=section(root,"03  Результат","Сравните оригинал и обработанный голос перед экспортом.");
        resultInfo=label("Результат ещё не создан",14);resultInfo.setId(R.id.studio_result);result.addView(resultInfo);
        LinearLayout playback=new LinearLayout(this);result.addView(playback);
        playDry=button(playback,"▶ Оригинал",()->play(original));playDry.setLayoutParams(new LinearLayout.LayoutParams(0,-2,1));
        playWet=button(playback,"▶ Результат",()->play(processed));playWet.setId(R.id.studio_play_wet);
        LinearLayout.LayoutParams wetLp=new LinearLayout.LayoutParams(0,-2,1);wetLp.setMargins(dp(6),0,0,0);playWet.setLayoutParams(wetLp);
        export=button(result,"Сохранить WAV",this::requestExport);
        share=button(result,"Поделиться обработанным голосом",this::shareResult);share.setId(R.id.studio_share);
        clearShares=button(result,"Очистить временные отправки",this::confirmClearShares);
        erase=button(result,"Удалить запись",()->{if(worker==null){stopPlayback();clear();status.setText("Запись удалена");refresh();}});
        LinearLayout ai=section(root,"04  Очистка пауз","Silero VAD · локальная модель, не клонирует голос.");
        neural=button(ai,"ИИ: приглушить шум в паузах",this::neuralRender);neural.setId(R.id.studio_neural);
        neuralDepth=slider(ai,"Приглушение пауз, дБ",0,30,18);neuralDepth.setId(R.id.studio_neural_depth);
        root.addView(label("Записи хранятся локально. При закрытии Студии временная запись удаляется. Копии для отправки доступны до 24 ч; их можно удалить вручную. Экспортированные файлы не затрагиваются.",14));
        refresh();
    }
    @Override protected void onStart(){super.onStart();visible=true;}
    @Override protected void onStop(){visible=false;recording=false;cancel=true;stopPlayback();super.onStop();}
    @Override protected void onDestroy(){dead=true;recording=false;cancel=true;stopPlayback();if(worker==null)cleanup();super.onDestroy();}
    private void refresh(){
        if(dead||record==null)return;
        boolean idle=worker==null&&player==null, has=samples>0&&original.isFile(),wet=processed.isFile();
        record.setEnabled(idle);importWav.setEnabled(idle);tryDemo.setEnabled(idle);stop.setEnabled(!idle);render.setEnabled(idle&&has);neural.setEnabled(idle&&has);neuralDepth.setEnabled(idle);
        playDry.setEnabled(idle&&has);playWet.setEnabled(idle&&wet);export.setEnabled(idle&&wet);share.setEnabled(idle&&wet);clearShares.setEnabled(idle);erase.setEnabled(idle&&has);
        voice.setEnabled(idle);mode.setEnabled(idle);pitch.setEnabled(idle);formant.setEnabled(idle);mix.setEnabled(idle);
        if(resultInfo!=null)resultInfo.setText(wet?"Сохранённый результат: "+renderedVoice:"Результат ещё не создан");
    }
    private void clear(){samples=0;renderedVoice="";raw.delete();original.delete();processed.delete();}
    private void cleanup(){if(directory==null)return;clear();StudioCache.release(directory);directory=null;}
    private void askRecord(){
        if(worker!=null||player!=null||!visible)return;
        if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},MIC);return;}
        beginRecord();
    }
    @Override public void onRequestPermissionsResult(int r,String[] p,int[] a){
        super.onRequestPermissionsResult(r,p,a);
        if(r==MIC&&visible&&a.length>0&&a[0]==PackageManager.PERMISSION_GRANTED)beginRecord();
        else if(r==MIC)status.setText("Нет разрешения на микрофон");
    }
    private void beginRecord(){
        if(worker!=null||player!=null||!visible)return;
        recording=true;cancel=false;status.setText("Запись…");
        worker=new Thread(this::capture,"VoxStudioCapture");refresh();worker.start();
    }
    private void capture(){
        AudioRecord rec=null;CaptureHealth health=null;StudioWav.Take take=null;int nTotal=0;String result;
        try{
            int min=AudioRecord.getMinBufferSize(StudioWav.RATE,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT);
            if(min<=0)throw new IOException("48 кГц недоступно");
            if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)throw new SecurityException();
            rec=new AudioRecord.Builder().setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION)
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(StudioWav.RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_IN_MONO).build())
                .setBufferSizeInBytes(Math.max(min,StudioWav.FRAME*8)).build();
            if(rec.getState()!=AudioRecord.STATE_INITIALIZED)throw new IOException("Микрофон недоступен");
            if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)throw new SecurityException();
            if(!recording)throw new InterruptedIOException("Отменено");
            take=new StudioWav.Take(directory);
            health=new CaptureHealth(rec);
            rec.startRecording();
            short[] block=new short[StudioWav.FRAME];long last=System.nanoTime();int reported=0;
            try(DataOutputStream out=new DataOutputStream(new BufferedOutputStream(new FileOutputStream(take.raw)))){
                while(recording&&nTotal<StudioWav.LIMIT){
                    health.check();
                    int n=rec.read(block,0,Math.min(block.length,StudioWav.LIMIT-nTotal),AudioRecord.READ_NON_BLOCKING);
                    if(n<0)throw new IOException("Ошибка микрофона: "+n);
                    if(n==0){if(System.nanoTime()-last>3_000_000_000L)throw new IOException("Нет данных микрофона");Thread.sleep(4);continue;}
                    health.check();last=System.nanoTime();StudioWav.writeSamples(out,block,0,n);nTotal+=n;
                    if(nTotal-reported>=StudioWav.RATE/4){reported=nTotal;final int done=nTotal;runOnUiThread(()->{if(recording&&!dead)status.setText(String.format(java.util.Locale.ROOT,"Запись %.1f / 30 с",done/(float)StudioWav.RATE));});}
                }
            }
            if(nTotal==0)throw new IOException("Пустая запись");
            take.finish(nTotal);
            take.retain();
            result=String.format(java.util.Locale.ROOT,"Записано %.2f с",nTotal/(float)StudioWav.RATE);
        }catch(Exception e){nTotal=0;result="Запись не сохранена: "+e.getMessage();}
        finally{if(take!=null)take.close();recording=false;if(health!=null)health.close();if(rec!=null){try{rec.stop();}catch(RuntimeException ignored){}try{rec.release();}catch(RuntimeException ignored){}}}
        final int count=nTotal;final StudioWav.Take ready=take;
        finishWorker(result,()->{if(count>0)adoptTake(ready,count);});
    }
    private void adoptTake(StudioWav.Take take,int count){
        clear();raw=take.raw;original=take.wav;samples=count;
    }
    private void finishWorker(String message,Runnable update){
        runOnUiThread(()->{worker=null;if(dead){cleanup();return;}status.setText(message);update.run();refresh();});
    }
    private void render(){
        if(worker!=null||samples<=0||player!=null||!visible)return;
        final int m=mode.getSelectedItemPosition();final float p=VoiceCatalog.pitchValue(pitch.getProgress()),f=VoiceCatalog.formantValue(formant.getProgress());
        final float strength=mix.getProgress()/100f;final int fx=effect;
        final String chosen=VoiceCatalog.ALL[voice.getSelectedItemPosition()].name+" · "+VoiceCatalog.engineLabel(m)+" (тон "+p+", тембр "+f+")";
        final int count=samples;cancel=false;status.setText("Обработка…");
        worker=new Thread(()->{
            long h=0;File tmp=new File(directory,"render.tmp");String message;
            try{
                h=MainActivity.create(m);if(h==0)throw new IOException("Движок недоступен");
                final long engine=h;
                StudioWav.render(raw,tmp,count,MainActivity.delay(h),(in,out)->{
                    if(!MainActivity.processStyled(engine,in,out,p,f,strength,fx))throw new IOException("Ошибка DSP");
                },()->cancel||dead);
                if(cancel||dead)throw new InterruptedIOException("Отменено");
                java.nio.file.Files.move(tmp.toPath(),processed.toPath(),java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                message="Готово: сравни оригинал и результат";
            }catch(Exception e){tmp.delete();message="Обработка не завершена: "+e.getMessage();}
            finally{if(h!=0)MainActivity.destroy(h);}
            final boolean ok=message.startsWith("Готово:");finishWorker(message,()->{if(ok)renderedVoice=chosen;});
        },"VoxStudioRender");refresh();worker.start();
    }
    private void neuralRender(){
        if(worker!=null||samples<=0||player!=null||!visible)return;
        final int count=samples,depth=neuralDepth.getProgress();cancel=false;status.setText("Подготовка локальной модели…");
        worker=new Thread(()->{
            File tmp=new File(directory,"neural.tmp");String message;String details="";
            try{
                byte[] model;
                try(InputStream in=getAssets().open("models/silero_vad.onnx")){model=NeuralSpeech.readModel(in,()->cancel||dead);}
                runOnUiThread(()->{if(!dead&&!cancel)status.setText("ИИ анализирует речь…");});
                SpeechMask.Result stats=NeuralSpeech.render(model,raw,tmp,count,depth,()->cancel||dead);
                details=String.format(java.util.Locale.ROOT,"Silero • речь %.1f с • паузы %.1f с • −%d дБ",stats.speechSeconds(),stats.pauseSeconds(),depth);
                if(cancel||dead)throw new InterruptedIOException("Отменено");
                java.nio.file.Files.move(tmp.toPath(),processed.toPath(),java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                message="Готово: ИИ приглушил паузы";
            }catch(Exception|LinkageError e){tmp.delete();message="ИИ недоступен: "+e.getMessage();}
            final boolean ok=message.startsWith("Готово:");
            final String resultDetails=details;
            finishWorker(message,()->{if(ok)renderedVoice=resultDetails;});
        },"VoxStudioNeural");refresh();worker.start();
    }
    private void play(File file){
        if(worker!=null||player!=null||!file.isFile()||!visible)return;
        try{
            MediaPlayer m=new MediaPlayer();player=m;
            m.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
            m.setDataSource(file.getAbsolutePath());m.setVolume(.5f,.5f);
            m.setOnCompletionListener(x->{if(player==x){stopPlayback();status.setText("Прослушивание завершено");}});
            m.setOnErrorListener((x,a,b)->{if(player==x){stopPlayback();status.setText("Ошибка воспроизведения");}return true;});
            m.setOnPreparedListener(x->{if(player==x&&visible)x.start();});
            m.prepareAsync();status.setText("Воспроизведение…");refresh();
        }catch(Exception e){stopPlayback();status.setText("Ошибка воспроизведения: "+e.getMessage());}
    }
    private void stopPlayback(){MediaPlayer m=player;player=null;if(m!=null)m.release();refresh();}
    private void requestImport(){
        if(worker!=null||player!=null||!visible)return;
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("audio/*").addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(i,IMPORT);
    }
    private interface Source {InputStream open()throws IOException;}
    private void importAudio(android.net.Uri uri){importSource(()->getContentResolver().openInputStream(uri),false);}
    private void importSource(Source source,boolean autoRender){
        if(worker!=null||player!=null)return;
        cancel=false;status.setText("Импорт аудио…");
        worker=new Thread(()->{
            try(StudioWav.Take take=new StudioWav.Take(directory)){
                int n;
                try(InputStream in=source.open()){
                    if(in==null)throw new IOException("Файл недоступен");
                    n=AudioImport.convert(in,take.raw,()->cancel||dead,(phase,bytes)->runOnUiThread(()->{
                        if(dead||cancel)return;
                        status.setText(phase.equals("wav")?"Чтение PCM WAV…":phase.equals("decode")?"Декодирование аудио…":String.format(java.util.Locale.ROOT,"Чтение аудио: %.1f МБ",bytes/1048576.0));
                    }));
                }
                take.finish(n);
                if(cancel||dead)throw new InterruptedIOException("Импорт отменён");
                take.retain();
                finishWorker(String.format(java.util.Locale.ROOT,"Импортировано %.2f с",n/48000f),()->{
                    if(cancel){take.raw.delete();take.wav.delete();status.setText("Импорт отменён");return;}
                    adoptTake(take,n);
                    if(autoRender&&visible)render();
                });
            }catch(Exception e){finishWorker("Импорт не завершён: "+e.getMessage(),()->{});}
        },"VoxStudioImport");refresh();worker.start();
    }
    private void confirmClearShares(){
        if(worker!=null||player!=null||!visible)return;
        UiStyle.sheet(this,"Очистить временные отправки",
            "Удалить локальные копии и отозвать доступ к ним? Уже сохранённые другими приложениями файлы не удаляются.",
            null,"Отмена","Очистить",()->{
                if(worker!=null||player!=null||!visible)return;
                status.setText("Очистка временных отправок…");
                worker=new Thread(()->{
                    String message;
                    try{message="Удалено временных копий: "+VoiceShareProvider.purge(this);}
                    catch(IOException ex){message="Не все временные копии удалось удалить";}
                    finishWorker(message,()->{});
                },"VoxShareCleanup");refresh();worker.start();
            });
    }
    private void shareResult(){
        if(worker!=null||player!=null||!visible||!processed.isFile())return;
        cancel=false;status.setText("Подготовка WAV для отправки…");
        worker=new Thread(()->{
            android.net.Uri uri=null;
            try{
                uri=VoiceShareProvider.snapshot(this,processed,()->cancel||dead);
                if(cancel||dead)throw new InterruptedIOException("Отменено");
                final android.net.Uri ready=uri;
                runOnUiThread(()->{
                    worker=null;
                    if(dead||!visible||cancel){
                        VoiceShareProvider.discard(this,ready);
                        if(dead)cleanup();else{status.setText("Отправка отменена");refresh();}
                        return;
                    }
                    status.setText("Готово к отправке");refresh();
                    Intent send=new Intent(Intent.ACTION_SEND).setType("audio/wav")
                        .putExtra(Intent.EXTRA_STREAM,ready)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    send.setClipData(android.content.ClipData.newRawUri("VoxForge.wav",ready));
                    try{startActivity(Intent.createChooser(send,"Поделиться голосом"));}
                    catch(android.content.ActivityNotFoundException|SecurityException ex){VoiceShareProvider.discard(this,ready);status.setText("Нет доступного приложения для отправки WAV.");}
                });
            }catch(Exception ex){
                if(uri!=null)VoiceShareProvider.discard(this,uri);
                finishWorker("Не удалось подготовить WAV: "+ex.getMessage(),()->{});
            }
        },"VoxShare");refresh();worker.start();
    }
    private void requestExport(){
        if(worker!=null||player!=null||!processed.isFile())return;
        Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("audio/wav").addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,"VoxForge.wav");startActivityForResult(i,EXPORT);
    }
    @Override protected void onActivityResult(int req,int code,Intent data){
        super.onActivityResult(req,code,data);
        if(req==IMPORT){
            if(code==RESULT_OK&&data!=null&&data.getData()!=null)importAudio(data.getData());
            return;
        }
        if(req!=EXPORT||code!=RESULT_OK||data==null||data.getData()==null||worker!=null||!processed.isFile())return;
        final android.net.Uri uri=data.getData();cancel=false;status.setText("Сохранение…");
        worker=new Thread(()->{
            String msg="WAV сохранён";
            try{
                StudioTransfer.check(()->cancel||dead);
                long expected=processed.length();
                if(expected<44||expected>StudioTransfer.MAX_BYTES)throw new IOException("Некорректный размер WAV");
                try(InputStream in=new FileInputStream(processed);OutputStream out=getContentResolver().openOutputStream(uri,"wt")){
                    if(out==null)throw new IOException("Недоступный файл");
                    StudioTransfer.copyExact(in,out,expected,()->cancel||dead);
                }
            }catch(InterruptedIOException e){msg="Экспорт отменён. Созданный файл может быть неполным.";
            }catch(Exception e){msg="Не удалось сохранить; созданный файл может быть неполным: "+e.getMessage();}
            finishWorker(msg,()->{});
        },"VoxStudioExport");refresh();worker.start();
    }
}
