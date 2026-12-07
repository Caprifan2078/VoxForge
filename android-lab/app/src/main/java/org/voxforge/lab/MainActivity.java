package org.voxforge.lab;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.media.*;
import android.os.Bundle;
import android.os.Process;
import android.view.View;
import android.widget.*;
import java.util.Arrays;

public final class MainActivity extends Activity {
    private static final int RATE=48000, FRAME=480, PERMISSION=12;
    static { System.loadLibrary("voxlab"); }
    static native long create(int mode);
    static native int delay(long h);
    static native boolean process(long h,short[] in,short[] out,float pitch,float formants,float noiseMix);
    static native void destroy(long h);
    static native boolean processStyled(long h,short[] in,short[] out,float pitch,float formants,float noiseMix,int effect);
    private static native long openOboe();
    private static native boolean startOboe(long h);
    private static native int readOboe(long h,short[] dst,int offset,int count);
    private static native void closeOboe(long h);
    private volatile boolean running;
    private volatile float gain=0.25f;
    private volatile VoiceCatalog.Settings settings=new VoiceCatalog.Settings(0,0,1,0);
    private int liveMode=-1;
    private volatile AudioTrack activeOutput;
    private final RouteGuard routeGuard=new RouteGuard();
    private final Object outputGate=new Object();
    private final RouteGuard.MonitorMute monitorMute=new RouteGuard.MonitorMute();
    // Guarded by outputGate; avoid redundant AudioTrack volume calls each frame.
    private boolean outputAudible;
    private Thread worker;
    private boolean visible;
    private UiStyle.Choice mode;
    private int pendingRoute=-2;
    private Button routeButton;
    private int selectedRoute=-2;
    private String selectedRouteLabel="Авто / выбрать";
    private CheckBox oboeInput;
    private Button start, stop, studio, demo, favorite, mixButton;
    private int mixIndex=-1;
    private volatile int mixPercent=35;
    private VoicePicker picker;
    private MediaPlayer preview;
    private int voiceIndex=0;
    private TextView status, meter;
    private ProgressBar signal,inputSignal;
    private TextView inputLevel,outputLevel;
    private ScrollView mainScroll;
    private LinearLayout transportHeader;
    private boolean returnToTransport;
    private SeekBar monitorLevel;
    private TextView monitorLabel;
    private Button muteButton;
    private int dp(int x){return Math.round(x*getResources().getDisplayMetrics().density);}
    private TextView text(String s,int size,int color){
        TextView v=new TextView(this);v.setText(s);v.setTextSize(size);v.setTextColor(color);return v;
    }
    private ProgressBar levelBar(LinearLayout card,String description,int tint){
        ProgressBar bar=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);bar.setProgress(0);bar.setProgressTintList(android.content.res.ColorStateList.valueOf(tint));
        bar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(0xff344657));bar.setContentDescription(description);
        card.addView(bar,new LinearLayout.LayoutParams(-1,dp(6)));return bar;
    }
    private static int percent(int peak){return Math.min(100,Math.round(peak*100f/32768));}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        LinearLayout shell=new LinearLayout(this);shell.setOrientation(LinearLayout.VERTICAL);shell.setBackgroundColor(0xff101923);
        shell.setPadding(dp(12),dp(8),dp(12),dp(8));setContentView(shell);
        shell.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(dp(12)+i.getSystemWindowInsetLeft(),dp(8)+i.getSystemWindowInsetTop(),
                dp(12)+i.getSystemWindowInsetRight(),dp(8)+i.getSystemWindowInsetBottom());return i;
        });
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);
        android.content.res.Configuration config=getResources().getConfiguration();
        boolean compact=config.screenHeightDp<600||config.fontScale>1.2f;
        // A fixed full-height LIVE panel can push search below the IME.
        // Keep only the transport pinned on tall displays; all other
        // controls share one scroll viewport, including the keyboard case.
        LinearLayout header=new LinearLayout(this);transportHeader=header;header.setOrientation(LinearLayout.VERTICAL);header.setFocusableInTouchMode(true);
        ScrollView full=new ScrollView(this);mainScroll=full;full.setFillViewport(true);full.addView(root);
        if(compact)root.addView(header);else shell.addView(header);
        shell.addView(full,new LinearLayout.LayoutParams(-1,0,1));
        shell.setFocusableInTouchMode(true);shell.requestFocus();
        TextView title=text("VoxForge",27,0xff69e4d7);title.setId(R.id.main_title);header.addView(title);
        header.addView(text("CLASSIC · OFFLINE  /  Голосовая студия",13,0xffb7c8d8));
        LinearLayout liveCard=new LinearLayout(this);liveCard.setOrientation(LinearLayout.VERTICAL);liveCard.setBackground(UiStyle.bg(liveCard,0xff172431,0xff304252));liveCard.setPadding(dp(9),dp(6),dp(9),dp(6));
        LinearLayout.LayoutParams liveCardLp=new LinearLayout.LayoutParams(-1,-2);liveCardLp.setMargins(0,dp(6),0,dp(6));root.addView(liveCard,liveCardLp);
        status=text("Готов к запуску",14,0xffedf5fb);status.setId(R.id.live_status);status.setMaxLines(3);header.addView(status);
        LinearLayout transport=new LinearLayout(this);transport.setOrientation(LinearLayout.HORIZONTAL);
        start=new Button(this);start.setId(R.id.live_start);start.setText("● LIVE");UiStyle.action(start,true,false);
        stop=new Button(this);stop.setText("■ Стоп");stop.setId(R.id.live_stop);UiStyle.action(stop,false,true);stop.setEnabled(false);
        studio=new Button(this);studio.setId(R.id.main_studio);studio.setText("Студия");UiStyle.action(studio,false,false);
        for(Button b:new Button[]{start,stop,studio}){
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,dp(46),1);lp.setMargins(dp(2),dp(3),dp(2),dp(3));transport.addView(b,lp);
        }
        header.addView(transport);
        routeButton=new Button(this);routeButton.setId(R.id.live_route);routeButton.setText("Где слышать себя? ⌄");UiStyle.action(routeButton,false,false);routeButton.setMaxLines(2);header.addView(routeButton);
        routeButton.setOnClickListener(v->chooseRoute(false));
        studio.setOnClickListener(v->{if(worker==null){stopDemo();startActivity(new android.content.Intent(this,StudioActivity.class).putExtra("voice",voiceIndex));}});
        start.setOnClickListener(v->requestStart());stop.setOnClickListener(v->halt());
        Button otherApps=new Button(this);otherApps.setText("Discord / другие приложения");UiStyle.action(otherApps,false,false);root.addView(otherApps);
        otherApps.setOnClickListener(v->{
            if(worker!=null){status.setText("Сначала остановите LIVE.");return;}
            UiStyle.sheet(this,"Голос в других приложениях",
                "LIVE на обычном Android меняет звук только внутри VoxForge. Android не предоставляет APK возможность заменить микрофон Discord или игр. Для записи с эффектом откройте Студию, обработайте голос и нажмите «Поделиться». Системный режим пока не поддерживается.",
                null,"Закрыть","Открыть студию",()->{if(worker==null){stopDemo();startActivity(new android.content.Intent(this,StudioActivity.class).putExtra("voice",voiceIndex));}});
        });
        meter=text("DSP · микрофон выключен",11,0xffb7c8d8);meter.setMaxLines(2);liveCard.addView(meter);
        inputLevel=text("Микрофон · нет сигнала",12,0xffb7c8d8);liveCard.addView(inputLevel);
        inputSignal=levelBar(liveCard,"Уровень микрофона",0xff8ba9ed);
        outputLevel=text("Голос после обработки · нет сигнала",12,0xffb7c8d8);liveCard.addView(outputLevel);
        signal=levelBar(liveCard,"Уровень обработанного сигнала",0xff69e4d7);
        LinearLayout monitorRow=new LinearLayout(this);monitorRow.setGravity(android.view.Gravity.CENTER_VERTICAL);liveCard.addView(monitorRow);
        monitorLabel=text("Мониторинг · 25%",12,0xffb7c8d8);monitorRow.addView(monitorLabel,new LinearLayout.LayoutParams(0,-2,1));
        muteButton=new Button(this);muteButton.setId(R.id.live_mute);muteButton.setText("Без звука");UiStyle.action(muteButton,false,false);muteButton.setEnabled(false);monitorRow.addView(muteButton,new LinearLayout.LayoutParams(-2,dp(44)));
        muteButton.setOnClickListener(v->toggleMute());
        monitorLevel=new SeekBar(this);monitorLevel.setId(R.id.live_volume);monitorLevel.setMax(100);monitorLevel.setProgress(25);monitorLevel.setEnabled(false);monitorLevel.setContentDescription("Громкость мониторинга");UiStyle.slider(monitorLevel);liveCard.addView(monitorLevel,new LinearLayout.LayoutParams(-1,dp(38)));
        monitorLevel.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onProgressChanged(SeekBar s,int n,boolean user){if(user)gain=n/100f;updateMonitorLabel();}
            public void onStartTrackingTouch(SeekBar s){}public void onStopTrackingTouch(SeekBar s){}
        });
        updateMonitorLabel();
        TextView selectedVoice=text("Выбран: Оригинал",18,0xffedf5fb);selectedVoice.setTypeface(null,android.graphics.Typeface.BOLD);selectedVoice.setMaxLines(2);root.addView(selectedVoice);
        TextView selectedEngine=text(VoiceCatalog.engineLabel(0),13,0xffb7c8d8);root.addView(selectedEngine);
        Runnable refreshEngine=()->{int n=mode==null?0:mode.getSelectedItemPosition();String hint=VoiceCatalog.testedEngineHint(VoiceCatalog.ALL[voiceIndex],settings,n);selectedEngine.setText(VoiceCatalog.engineLabel(n)+(hint.isEmpty()?"":"\n"+hint));};
        LinearLayout audition=new LinearLayout(this);root.addView(audition);
        demo=new Button(this);demo.setAllCaps(false);demo.setId(R.id.preview_voice);demo.setText("▶ Пример пресета");audition.addView(demo,new LinearLayout.LayoutParams(0,dp(48),3));demo.setOnClickListener(v->playDemo());UiStyle.action(demo,false,false);
        favorite=new Button(this);favorite.setAllCaps(false);favorite.setId(R.id.favorite_voice);favorite.setText("☆");audition.addView(favorite,new LinearLayout.LayoutParams(0,dp(48),1));
        UiStyle.action(favorite,false,false);
        favorite.setOnClickListener(v->{picker.toggleFavorite(voiceIndex);updateFavorite();});
        LinearLayout filters=new LinearLayout(this);filters.setGravity(android.view.Gravity.CENTER_VERTICAL);root.addView(filters);
        EditText search=new EditText(this);search.setId(R.id.voice_search);search.setSingleLine(true);search.setTextSize(14);search.setHint("Поиск голоса");UiStyle.field(search);filters.addView(search,new LinearLayout.LayoutParams(0,dp(46),3));
        search.setOnFocusChangeListener((v,focused)->{if(focused)search.postDelayed(()->{if(search.hasFocus())search.requestRectangleOnScreen(new android.graphics.Rect(0,0,search.getWidth(),search.getHeight()),false);},250);});
        CheckBox favorites=new CheckBox(this);favorites.setText("★");favorites.setContentDescription("Только избранные");filters.addView(favorites,new LinearLayout.LayoutParams(0,dp(46),1));
        LinearLayout library=new LinearLayout(this);library.setOrientation(LinearLayout.VERTICAL);
        root.addView(library);
        TextView libraryTitle=text("БИБЛИОТЕКА  ·  "+VoiceCatalog.ALL.length,14,0xffb7c8d8);libraryTitle.setPadding(dp(4),dp(8),0,dp(4));library.addView(libraryTitle);
        UiStyle.Choice category=new UiStyle.Choice(this,"Категория",new String[]{"Все голоса","Обычные","Персонажи","Кино","Мультфильмы","Аниме","Игры","Пародии"});library.addView(category);
        category.onChange(n->{if(picker!=null)picker.category(n);});
        mixButton=new Button(this);mixButton.setText("Микшер · выкл.");UiStyle.action(mixButton,false,false);library.addView(mixButton);mixButton.setOnClickListener(v->chooseMix());
        
        LinearLayout catalog=new LinearLayout(this);catalog.setOrientation(LinearLayout.VERTICAL);
        Button advancedToggle=new Button(this);advancedToggle.setText("Настроить голос ⌄");UiStyle.action(advancedToggle,false,false);library.addView(advancedToggle);
        LinearLayout advanced=new LinearLayout(this);advanced.setOrientation(LinearLayout.VERTICAL);advanced.setVisibility(View.GONE);library.addView(advanced);
        advancedToggle.setOnClickListener(v->{boolean open=advanced.getVisibility()!=View.VISIBLE;advanced.setVisibility(open?View.VISIBLE:View.GONE);advancedToggle.setText(open?"Настроить голос ⌃":"Настроить голос ⌄");});
        mode=new UiStyle.Choice(this,"Движок",VoiceCatalog.engineLabels());
        advanced.addView(mode);
        oboeInput=new CheckBox(this);oboeInput.setText("Oboe: экспериментальный захват микрофона");oboeInput.setTextColor(Color.WHITE);
        advanced.addView(oboeInput);
        TextView pitchLabel=text("Высота: 0 полутонов",16,Color.WHITE);advanced.addView(pitchLabel);
        SeekBar p=new SeekBar(this);p.setMax(96);p.setProgress(48);advanced.addView(p);
        p.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onProgressChanged(SeekBar s,int n,boolean user){if(user){settings=settings.withPitch(VoiceCatalog.pitchValue(n));refreshEngine.run();}pitchLabel.setText("Высота: "+VoiceCatalog.pitchValue(n)+" полутонов");}
            public void onStartTrackingTouch(SeekBar s){} public void onStopTrackingTouch(SeekBar s){}
        });
        TextView timbre=text("Тембр: 0 полутонов",16,Color.WHITE);advanced.addView(timbre);
        SeekBar f=new SeekBar(this);f.setMax(48);f.setProgress(24);advanced.addView(f);
        f.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onProgressChanged(SeekBar s,int n,boolean user){if(user){settings=settings.withFormant(VoiceCatalog.formantValue(n));refreshEngine.run();}timbre.setText("Тембр: "+VoiceCatalog.formantValue(n)+" полутонов");}
            public void onStartTrackingTouch(SeekBar s){} public void onStopTrackingTouch(SeekBar s){}
        });
        TextView strength=text("Очистка: 100%",16,Color.WHITE);advanced.addView(strength);
        SeekBar mix=new SeekBar(this);mix.setMax(100);mix.setProgress(100);advanced.addView(mix);
        mix.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onProgressChanged(SeekBar s,int n,boolean user){if(user){settings=settings.withMix(n/100f);refreshEngine.run();}strength.setText("Очистка: "+n+"%");}
            public void onStartTrackingTouch(SeekBar s){} public void onStopTrackingTouch(SeekBar s){}
        });
        mode.onChange(n->{
            refreshEngine.run();
            boolean pitchEnabled=n>=2, noiseEnabled=n==1||n==3||n==5||n==7||n==9||n==11;
            p.setEnabled(pitchEnabled);f.setEnabled(pitchEnabled);mix.setEnabled(noiseEnabled);
            if(worker==null&&mixIndex>=0&&!VoiceCatalog.mixerCompatible(n,mixIndex)){
                mixIndex=-1;mixButton.setText("Микшер · выкл.");status.setText("Второй голос отключён: изменился движок.");
            }
        });
        for(SeekBar slider:new SeekBar[]{p,f,mix})UiStyle.slider(slider);
        p.setContentDescription("Высота голоса");f.setContentDescription("Форманты");
        mix.setContentDescription("Интенсивность шумоподавления");
        Button reset=new Button(this);reset.setText("Восстановить параметры голоса");UiStyle.action(reset,false,false);advanced.addView(reset);
        reset.setOnClickListener(v->{
            VoiceCatalog.Voice chosen=VoiceCatalog.ALL[voiceIndex];
            settings=VoiceCatalog.settings(chosen);refreshEngine.run();
            p.setProgress(VoiceCatalog.pitchProgress(chosen.pitch));f.setProgress(VoiceCatalog.formantProgress(chosen.formant));mix.setProgress(chosen.mix);
            gain=monitorLevel.getMax()==10?.10f:.25f;monitorLevel.setProgress(Math.round(gain*100));updateMonitorLabel();
        });
        advanced.addView(text("48 кГц • кадры 10 мс • локально, без записи и Интернета. Не системный микрофон. Быстрые режимы экспериментальные. Голоса одного движка можно менять на ходу. Смена движка требует остановки.",14,0xffb7c8d8));
        library.addView(catalog);
        picker=new VoicePicker(this,index->{
            if(!VoiceCatalog.canSwitch(liveMode,index))return;
            stopDemo();voiceIndex=index;VoiceCatalog.Voice v=VoiceCatalog.ALL[index];
            settings=VoiceCatalog.settings(v);
            if(worker==null)mode.setSelection(VoiceCatalog.classicEngine(mode.getSelectedItemPosition())&&v.mode==4?mode.getSelectedItemPosition():v.mode);
            p.setProgress(VoiceCatalog.pitchProgress(v.pitch));f.setProgress(VoiceCatalog.formantProgress(v.formant));mix.setProgress(v.mix);
            selectedVoice.setText("Выбран: "+v.name);refreshEngine.run();updateFavorite();
            getPreferences(MODE_PRIVATE).edit().putInt("voice",index).apply();
        });catalog.addView(picker);picker.select(getPreferences(MODE_PRIVATE).getInt("voice",0));
        search.addTextChangedListener(new android.text.TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){picker.filter(s.toString(),favorites.isChecked());}
            public void afterTextChanged(android.text.Editable e){}
        });
        favorites.setOnCheckedChangeListener((b,on)->picker.filter(search.getText().toString(),on));
        Button licenses=new Button(this);licenses.setText("Лицензии библиотек");UiStyle.action(licenses,false,false);library.addView(licenses);
        licenses.setOnClickListener(v->{
            StringBuilder b=new StringBuilder();
            for(String name:new String[]{"RNNoise.txt","Signalsmith-Stretch.txt","Signalsmith-Linear.txt","Oboe.txt","Silero-VAD.txt","ONNX-Runtime.txt"}){
                try(java.io.InputStream in=getAssets().open("licenses/"+name)){
                    java.io.ByteArrayOutputStream data=new java.io.ByteArrayOutputStream();
                    byte[] buf=new byte[4096];int count;while((count=in.read(buf))!=-1)data.write(buf,0,count);
                    b.append(name).append("\n").append(new String(data.toByteArray(),java.nio.charset.StandardCharsets.UTF_8)).append("\n\n");
                }catch(Exception e){b.append(name).append(": недоступно\n");}
            }
            UiStyle.sheet(this,"Открытые лицензии",b.toString(),null,null,"Закрыть",null);
        });
    }
    private void chooseMix(){
        if(worker!=null){
            if(mixIndex<0||!running)return;
            SeekBar slider=new SeekBar(this);slider.setMax(100);slider.setProgress(mixPercent);
            LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(dp(20),dp(10),dp(20),dp(10));
            TextView label=text("Второй голос: "+mixPercent+"%",16,Color.WHITE);panel.addView(label);panel.addView(slider);
            slider.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
                public void onProgressChanged(SeekBar s,int v,boolean user){if(user&&running){mixPercent=v;label.setText("Второй голос: "+v+"%");mixButton.setText("Микшер · "+v+"%");}}
                public void onStartTrackingTouch(SeekBar s){}public void onStopTrackingTouch(SeekBar s){}
            });
            UiStyle.slider(slider);UiStyle.sheet(this,VoiceCatalog.ALL[mixIndex].name,"Баланс меняется во время LIVE",panel,null,"Готово",null);return;
        }
        final int engine=mode.getSelectedItemPosition();
        java.util.ArrayList<Integer> indices=new java.util.ArrayList<>();
        indices.add(-1);
        for(int i=2;i<VoiceCatalog.ALL.length;i++)if(VoiceCatalog.mixerCompatible(engine,i))indices.add(i);
        String[] names=new String[indices.size()];names[0]="Выключить микшер";
        for(int i=1;i<indices.size();i++)names[i]=VoiceCatalog.ALL[indices.get(i)].name;
        UiStyle.choose(this,"Второй голос","Совместимые голоса · тот же DSP",names,Math.max(0,indices.indexOf(mixIndex)),n->{
            if(n==0){mixIndex=-1;mixButton.setText("Микшер · выкл.");return;}
            int next=indices.get(n);SeekBar slider=new SeekBar(this);slider.setMax(100);slider.setProgress(mixPercent);
            LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(dp(20),dp(10),dp(20),dp(10));
            TextView label=text("Второй голос: "+mixPercent+"%",16,Color.WHITE);panel.addView(label);panel.addView(slider);
            slider.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){public void onProgressChanged(SeekBar s,int v,boolean u){label.setText("Второй голос: "+v+"%");}public void onStartTrackingTouch(SeekBar s){}public void onStopTrackingTouch(SeekBar s){}});
            UiStyle.slider(slider);UiStyle.sheet(this,names[n],"Выберите долю второго голоса",panel,"Отмена","Применить",()->{if(worker!=null||mode.getSelectedItemPosition()!=engine||!VoiceCatalog.mixerCompatible(engine,next))return;mixIndex=next;mixPercent=slider.getProgress();mixButton.setText("Микшер · "+mixPercent+"%");});
        });
    }
    private void updateFavorite(){if(picker==null)return;boolean saved=picker.favorite(voiceIndex);favorite.setText(saved?"★":"☆");favorite.setContentDescription(saved?"Убрать из избранного":"Добавить в избранное");}
    private void revealTransport(){
        if(transportHeader==null||mainScroll==null)return;
        transportHeader.requestFocus();
        ((android.view.inputmethod.InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(transportHeader.getWindowToken(),0);
        mainScroll.scrollTo(0,0);
        mainScroll.post(()->{if(visible)mainScroll.scrollTo(0,0);});
    }
    @Override protected void onStart(){
        super.onStart();visible=true;
        if(returnToTransport&&mainScroll!=null){
            returnToTransport=false;
            mainScroll.post(()->{if(visible)revealTransport();});
        }
    }
    @Override protected void onStop(){
        returnToTransport=worker!=null||running;
        visible=false;pendingRoute=-2;stopDemo();halt();super.onStop();
    }
    private void stopDemo(){MediaPlayer m=preview;preview=null;if(m!=null)m.release();if(demo!=null)demo.setText("▶ Послушать пример");}
    private void playDemo(){
        if(worker!=null||!visible)return;
        if(preview!=null){stopDemo();return;}
        try(android.content.res.AssetFileDescriptor fd=getAssets().openFd("voices/"+VoiceCatalog.ALL[voiceIndex].id+".wav")){
            MediaPlayer m=new MediaPlayer();preview=m;m.setDataSource(fd.getFileDescriptor(),fd.getStartOffset(),fd.getLength());m.setVolume(.45f,.45f);
            m.setOnPreparedListener(x->{if(preview==x&&visible)x.start();});m.setOnCompletionListener(x->{if(preview==x)stopDemo();});
            m.setOnErrorListener((x,a,b)->{if(preview==x)stopDemo();status.setText("Не удалось воспроизвести пример");return true;});
            m.prepareAsync();demo.setText("■ Остановить пример");
        }catch(Exception e){stopDemo();status.setText("Пример недоступен: "+e.getMessage());}
    }
    private boolean isHeadphone(AudioDeviceInfo d){
        int t=d.getType();return t==AudioDeviceInfo.TYPE_WIRED_HEADPHONES||t==AudioDeviceInfo.TYPE_WIRED_HEADSET||t==AudioDeviceInfo.TYPE_USB_HEADSET||t==AudioDeviceInfo.TYPE_BLUETOOTH_A2DP||t==AudioDeviceInfo.TYPE_BLE_HEADSET;
    }
    private AudioDeviceInfo[] outputs(){
        return ((AudioManager)getSystemService(Context.AUDIO_SERVICE)).getDevices(AudioManager.GET_DEVICES_OUTPUTS);
    }
    private AudioDeviceInfo findOutput(int id){
        for(AudioDeviceInfo d:outputs())if(d.getId()==id&&(isHeadphone(d)||d.getType()==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER))return d;
        return null;
    }
    private void setOutputAudible(AudioTrack track,boolean audible){
        if(outputAudible==audible)return;
        if(track.setVolume(audible?1f:0f)!=AudioTrack.SUCCESS)throw new IllegalStateException("Не удалось изменить громкость выхода");
        outputAudible=audible;
    }
    private void toggleMute(){
        synchronized(outputGate){
            AudioTrack track=activeOutput;
            if(!running||track==null||routeGuard.isStopped())return;
            try{
                setOutputAudible(track,false);
                monitorMute.toggle(track.getBufferSizeInFrames()+FRAME);
                muteButton.setText(monitorMute.muted()?"Вернуть звук":"Без звука");
                muteButton.setContentDescription(monitorMute.muted()?"Вернуть звук мониторинга":"Отключить звук мониторинга");
            }catch(RuntimeException e){routeGuard.stop();running=false;}
        }
    }
    private void updateMonitorLabel(){
        if(monitorLabel==null||monitorLevel==null)return;
        monitorLabel.setText(selectedRoute==-2?"Сначала выберите аудиовыход":selectedRoute==-1?"Без звука: слышать себя нельзя":"Громкость себя · "+monitorLevel.getProgress()+"%"+(monitorLevel.getMax()==10?" (макс. 10% для динамика)":""));
    }
    private void chooseRoute(boolean launch){
        if(worker!=null)return;
        java.util.ArrayList<Integer> ids=new java.util.ArrayList<>();
        java.util.ArrayList<String> labels=new java.util.ArrayList<>();
        for(AudioDeviceInfo d:outputs())if(isHeadphone(d)||d.getType()==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER){
            ids.add(d.getId());labels.add(d.getType()==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER?"Динамик телефона · тихий мониторинг":("Наушники · "+d.getProductName()));
        }
        ids.add(-1);labels.add("Без звука · LIVE + индикатор (только проверка)");
        UiStyle.choose(this,"Где слышать изменённый голос?","Выберите динамик или наушники, чтобы слышать себя. Без звука — только проверка микрофона и DSP.",labels.toArray(new String[0]),ids.indexOf(selectedRoute),n->{
            int id=ids.get(n);
            AudioDeviceInfo device=id<0?null:findOutput(id);
            if(id>=0&&device==null){status.setText("Устройство отключено. Выберите снова.");return;}
            Runnable apply=()->{
                selectedRoute=id;selectedRouteLabel=labels.get(n);routeButton.setText("Аудиовыход · "+selectedRouteLabel+" ⌄");
                if(!launch)status.setText(id==-1?"Без звука: нажмите LIVE для проверки микрофона":"Выход выбран. Нажмите LIVE.");
                int limit=device!=null&&device.getType()==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER?10:100;
                gain=Math.min(gain,limit/100f);monitorLevel.setMax(limit);monitorLevel.setProgress(Math.round(gain*100));monitorLevel.setEnabled(id!=-1);updateMonitorLabel();
                if(launch)requestStart();
            };
            if(device!=null&&device.getType()==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER){
                UiStyle.sheet(this,"Тихий динамик","Микрофон может слышать динамик и вызвать свист. Уменьшите системную громкость. Мониторинг ограничен 10%. При смене маршрута звук остановится.",null,"Отмена","Включить динамик",apply);
            }else apply.run();
        });
    }
    private void requestStart(){
        if(worker!=null||!visible)return;
        if(selectedRoute==-2||(selectedRoute>=0&&findOutput(selectedRoute)==null)){chooseRoute(true);return;}
        pendingRoute=selectedRoute;
        if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},PERMISSION);return;
        }
        begin();
    }
    @Override public void onRequestPermissionsResult(int r,String[] p,int[] a){
        super.onRequestPermissionsResult(r,p,a);
        if(r==PERMISSION&&visible&&a.length>0&&a[0]==PackageManager.PERMISSION_GRANTED)begin();
        else if(r==PERMISSION){pendingRoute=-2;status.setText("Нет разрешения на микрофон.");}
    }
    private void begin(){
        if(!visible||worker!=null||pendingRoute==-2)return;
        int requested=pendingRoute;pendingRoute=-2;
        AudioDeviceInfo d=requested<0?null:findOutput(requested);
        if(requested>=0&&d==null){selectedRoute=-2;status.setText("Аудиовыход изменился. Выберите снова.");return;}
        boolean speaker=d!=null&&d.getType()==AudioDeviceInfo.TYPE_BUILTIN_SPEAKER;
        int selected=mode.getSelectedItemPosition();
        if(mixIndex>=0&&!VoiceCatalog.mixerCompatible(selected,mixIndex)){status.setText("Микшер требует Classic DSP без шумоподавления");return;}
        mixButton.setEnabled(mixIndex>=0);
        boolean useOboe=oboeInput.isChecked()&&!speaker;oboeInput.setEnabled(false);
        stopDemo();liveMode=selected;picker.setLiveMode(selected);demo.setEnabled(false);favorite.setEnabled(false);routeGuard.reset();synchronized(outputGate){monitorMute.reset();}muteButton.setText("Без звука");muteButton.setEnabled(d!=null);running=true;studio.setEnabled(false);start.setEnabled(false);stop.setEnabled(true);mode.setEnabled(false);routeButton.setEnabled(false);
        status.setText("Запуск…");revealTransport();
        worker=new Thread(()->loop(selected,d,useOboe,speaker),"VoxLabAudio");worker.start();
    }
    private void halt(){
        routeGuard.stop();running=false;
        synchronized(outputGate){
            AudioTrack t=activeOutput;
            if(t!=null)try{setOutputAudible(t,false);}catch(RuntimeException ignored){}
        }
        if(worker!=null){stop.setEnabled(false);muteButton.setEnabled(false);status.setText("Остановка…");}
    }
    private boolean safeRoute(AudioTrack t,AudioDeviceInfo target){
        AudioDeviceInfo d=t.getRoutedDevice();return d!=null&&d.getId()==target.getId();
    }
    private void loop(int selected,AudioDeviceInfo target,boolean useOboe,boolean speaker){
        AudioRecord rec=null;CaptureHealth health=null;AudioTrack out=null;android.media.audiofx.AcousticEchoCanceler aec=null;long h=0, second=0, capture=0;
        String end="Остановлено";
        try{
            Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO);
            h=create(selected);if(h==0)throw new IllegalStateException("Движок не запустился");
            final int alg=delay(h);
            final VoiceCatalog.Voice extra=mixIndex<0?null:VoiceCatalog.ALL[mixIndex];
            int lastBlend=mixPercent;
            if(extra!=null){second=create(selected);if(second==0||delay(second)!=alg)throw new IllegalStateException("Микшер: несовместимая задержка");}
            int minIn=AudioRecord.getMinBufferSize(RATE,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT);
            int minOut=AudioTrack.getMinBufferSize(RATE,AudioFormat.CHANNEL_OUT_MONO,AudioFormat.ENCODING_PCM_16BIT);
            if(minIn<=0||(target!=null&&minOut<=0))throw new IllegalStateException("Устройство не поддерживает 48 кГц PCM16");
            AudioFormat inf=new AudioFormat.Builder().setSampleRate(RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_IN_MONO).build();
            AudioFormat outf=new AudioFormat.Builder().setSampleRate(RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build();
            if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)
                throw new SecurityException("Разрешение микрофона отозвано");
            if(useOboe)capture=openOboe();
            if(capture==0)rec=new AudioRecord.Builder().setAudioSource(speaker?MediaRecorder.AudioSource.VOICE_COMMUNICATION:MediaRecorder.AudioSource.VOICE_RECOGNITION).setAudioFormat(inf).setBufferSizeInBytes(Math.max(minIn,FRAME*4)).build();
            boolean echoCancel=false;
            if(speaker&&rec!=null&&rec.getState()==AudioRecord.STATE_INITIALIZED){
                try{
                    if(android.media.audiofx.AcousticEchoCanceler.isAvailable()){
                        aec=android.media.audiofx.AcousticEchoCanceler.create(rec.getAudioSessionId());
                        echoCancel=aec!=null&&aec.setEnabled(true)==android.media.audiofx.AudioEffect.SUCCESS&&aec.getEnabled();
                    }
                }catch(RuntimeException ignored){}
            }
            final String backend=capture!=0?"Oboe":useOboe?"AudioRecord (резерв)":speaker?(echoCancel?"AudioRecord · AEC":"AudioRecord · без AEC"):"AudioRecord";
            if(rec!=null&&rec.getState()!=AudioRecord.STATE_INITIALIZED)throw new IllegalStateException("Не удалось открыть микрофон");
            if(target!=null){
            out=new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(speaker?AudioAttributes.USAGE_VOICE_COMMUNICATION:AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()).setAudioFormat(outf).setTransferMode(AudioTrack.MODE_STREAM).setBufferSizeInBytes(Math.max(minOut,FRAME*4)).setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY).build();
            if((rec!=null&&rec.getState()!=AudioRecord.STATE_INITIALIZED)||out.getState()!=AudioTrack.STATE_INITIALIZED||!out.setPreferredDevice(target))throw new IllegalStateException("Не удалось открыть выбранное аудиоустройство");
            synchronized(outputGate){
                if(out.setVolume(0)!=AudioTrack.SUCCESS)throw new IllegalStateException("Не удалось отключить выход при запуске");
                outputAudible=false;activeOutput=out;
            }
            final AudioTrack tracked=out;
            out.addOnRoutingChangedListener((router)->{
                synchronized(outputGate){
                    if(activeOutput==tracked&&!routeGuard.observe(safeRoute(tracked,target))){
                        try{setOutputAudible(tracked,false);}catch(RuntimeException ignored){}
                    }
                }
            },new android.os.Handler(getMainLooper()));
            out.play();
            }
            if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)
                throw new SecurityException("Разрешение микрофона отозвано");
            health=new CaptureHealth(rec);
            if(rec!=null)rec.startRecording();
            else if(!startOboe(capture))throw new IllegalStateException("Oboe: микрофон не запустился");
            short[] in=new short[FRAME], wet=new short[FRAME], zeros=new short[FRAME], other=new short[FRAME];
            int pos=0,blocks=0,over=0,routeMiss=0,peakWindow=0,inputPeak=0;long sum=0;
            GainRamp ramp=new GainRamp();
            RouteGuard.Overload overload=new RouteGuard.Overload();
            long lastInput=System.nanoTime();
            while(running){
                health.check();
                int n=capture!=0?readOboe(capture,in,pos,FRAME-pos):rec.read(in,pos,FRAME-pos,AudioRecord.READ_NON_BLOCKING);
                if(n<0)throw new IllegalStateException("Ошибка микрофона: "+n);
                if(n==0){
                    if(System.nanoTime()-lastInput>3_000_000_000L)throw new IllegalStateException("Нет данных микрофона");
                    Thread.sleep(1);continue;
                }
                lastInput=System.nanoTime();health.check();
                pos+=n;if(pos<FRAME)continue;pos=0;
                for(short sample:in)inputPeak=Math.max(inputPeak,Math.abs((int)sample));
                if(speaker&&overload.observe(in)){
                    routeGuard.stop();synchronized(outputGate){if(out!=null)setOutputAudible(out,false);}
                    throw new IllegalStateException("Длительная перегрузка микрофона. Уменьшите громкость динамика.");
                }
                long a=System.nanoTime();
                final VoiceCatalog.Settings cfg=settings;
                if(!processStyled(h,in,wet,cfg.pitch,cfg.formant,cfg.mix,cfg.effect))throw new IllegalStateException("Ошибка DSP");
                if(extra!=null){if(!processStyled(second,in,other,extra.pitch,extra.formant,0,extra.effect))throw new IllegalStateException("Ошибка второго DSP");int targetBlend=mixPercent;VoiceCatalog.rampBlend(wet,other,lastBlend,targetBlend);lastBlend=targetBlend;}
                long dt=System.nanoTime()-a;sum+=dt;if(dt>10_000_000L)over++;
                for(short sample:wet)peakWindow=Math.max(peakWindow,Math.abs((int)sample));
                boolean route=target==null||routeGuard.observe(safeRoute(out,target));
                if(target!=null){
                if(!route){if(routeGuard.isStopped()||++routeMiss>100)throw new IllegalStateException("Аудиомаршрут потерян. Выберите выход снова; звук отключён.");}
                else routeMiss=0;
                synchronized(outputGate){
                    ramp.apply(wet,route&&running&&monitorMute.allowsSound()?RouteGuard.monitorGain(gain,speaker):0);
                }
                int offset=0;long lastWrite=System.nanoTime();
                while(running&&offset<FRAME){
                    int w;
                    // Nonblocking write and hardware mute are serialized with the
                    // UI mute action, so a stale callback cannot restore volume.
                    synchronized(outputGate){
                        boolean allowed=routeGuard.observe(safeRoute(out,target))&&running&&monitorMute.allowsSound();
                        setOutputAudible(out,allowed);
                        w=out.write(allowed?wet:zeros,offset,FRAME-offset,AudioTrack.WRITE_NON_BLOCKING);
                        if(!allowed&&w>0)monitorMute.wroteSilence(w);
                    }
                    if(w<0)throw new IllegalStateException("Ошибка выхода: "+w);
                    if(w==0){
                        if(System.nanoTime()-lastWrite>1_000_000_000L)throw new IllegalStateException("Выход не принимает аудио");
                        Thread.sleep(1);continue;
                    }
                    lastWrite=System.nanoTime();offset+=w;
                }
                }
                if(++blocks==50){
                    final String label=String.format(java.util.Locale.ROOT,"DSP %.2f мс / 10 мс • просрочено %d • алгоритм %.1f мс",sum/50e6,over,alg/48.0);
                    final boolean active=route;
                    final int level=peakWindow,mic=inputPeak;peakWindow=0;inputPeak=0;
                    runOnUiThread(()->{if(running){status.setText(active?(target==null?"LIVE · без звука":speaker?"LIVE · динамик (тихо)":"LIVE · наушники"):"Ожидание маршрута…");meter.setText(backend+" • "+label);signal.setProgress(percent(level));inputSignal.setProgress(percent(mic));inputLevel.setText("Микрофон · "+percent(mic)+"%");outputLevel.setText("После DSP · "+percent(level)+"%"+(target==null?" · без звука":""));}});
                    blocks=0;sum=0;over=0;
                }
            }
        }catch(SecurityException e){end="Нет разрешения на микрофон";}catch(Exception e){end="Ошибка: "+e.getMessage();}
        finally{
            routeGuard.stop();running=false;
            synchronized(outputGate){
                activeOutput=null;monitorMute.reset();
                if(out!=null){try{out.setVolume(0);}catch(RuntimeException ignored){}}outputAudible=false;
            }
            if(out!=null){try{out.pause();out.flush();}catch(RuntimeException ignored){}try{out.release();}catch(RuntimeException ignored){}}
            if(aec!=null){try{aec.release();}catch(RuntimeException ignored){}}
            if(health!=null)health.close();
            if(rec!=null){try{rec.stop();}catch(RuntimeException ignored){}try{rec.release();}catch(RuntimeException ignored){}}
            if(capture!=0)closeOboe(capture);
            if(second!=0)destroy(second);
            if(h!=0)destroy(h);
            String msg=end;runOnUiThread(()->{worker=null;liveMode=-1;mixButton.setEnabled(true);picker.setLiveMode(-1);demo.setEnabled(true);favorite.setEnabled(true);studio.setEnabled(true);mode.setEnabled(true);routeButton.setEnabled(true);oboeInput.setEnabled(true);start.setEnabled(true);stop.setEnabled(false);muteButton.setEnabled(false);muteButton.setText("Без звука");signal.setProgress(0);inputSignal.setProgress(0);inputLevel.setText("Микрофон · выключен");outputLevel.setText("Голос после обработки · выключен");meter.setText("DSP · микрофон выключен");status.setText(msg);});
        }
    }
}
