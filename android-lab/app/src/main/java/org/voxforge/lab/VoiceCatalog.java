package org.voxforge.lab;
final class VoiceCatalog {
    static final class Voice {
        final String id,name,description; final int mode,mix,effect; final float pitch,formant;
        Voice(String id,String name,String description,int mode,float pitch,float formant,int mix,int effect){
            this.id=id;this.name=name;this.description=description;this.mode=mode;this.pitch=pitch;this.formant=formant;this.mix=mix;this.effect=effect;
        }
    }
    // One immutable snapshot is published per UI operation, read once per audio block.
    static final class Settings {
        final float pitch,formant,mix;final int effect;
        Settings(float pitch,float formant,float mix,int effect){
            this.pitch=pitch;this.formant=formant;this.mix=mix;this.effect=effect;
        }
        Settings withPitch(float n){return new Settings(n,formant,mix,effect);}
        Settings withFormant(float n){return new Settings(pitch,n,mix,effect);}
        Settings withMix(float n){return new Settings(pitch,formant,n,effect);}
    }
    static Settings settings(Voice v){return new Settings(v.pitch,v.formant,v.mix/100f,v.effect);}
    static int pitchProgress(float value){return Math.round((value+12)*4);}
    static int formantProgress(float value){return Math.round((value+6)*4);}
    static float pitchValue(int progress){return progress/4f-12;}
    static float formantValue(int progress){return progress/4f-6;}
    private static final String[] ENGINE_NAMES={"Оригинал","Очистка","Студия","Студия + очистка","Быстрый","Быстрый + очистка","Адаптивный","Адаптивный + очистка","F0","F0 + очистка","Баланс","Баланс + очистка"};
    private static final int[] ENGINE_DELAY_MS={0,10,140,150,50,60,50,60,50,60,90,100};
    static int engineDelayMs(int mode){if(mode<0||mode>=ENGINE_DELAY_MS.length)throw new IllegalArgumentException("DSP mode");return ENGINE_DELAY_MS[mode];}
    static String engineLabel(int mode){return ENGINE_NAMES[mode]+" · DSP "+engineDelayMs(mode)+" мс";}
    static String testedEngineHint(Voice v,Settings cfg,int mode){
        if(cfg.pitch!=v.pitch||cfg.formant!=v.formant||cfg.effect!=v.effect||cfg.mix!=0)return "";
        if(v.id.equals("bass")&&mode!=8)return "По тесту речи: F0";
        if(v.id.equals("vader")&&mode!=4)return "По тесту речи: быстрый";
        return "";
    }
    static String[] engineLabels(){String[] a=new String[ENGINE_NAMES.length];for(int i=0;i<a.length;i++)a[i]=engineLabel(i);return a;}
    static boolean classicEngine(int mode){return mode==2||mode==4||mode==6||mode==8||mode==10;}
    static boolean canSwitch(int activeMode,int index){
        return index>=0&&index<ALL.length&&(activeMode<0||ALL[index].mode==activeMode||(classicEngine(activeMode)&&ALL[index].mode==4));
    }
    static boolean mixerCompatible(int mode,int index){return classicEngine(mode)&&index>=2&&canSwitch(mode,index);}
    static final Voice[] ALL={
        new Voice("original","Оригинал","Без изменения",0,0,0,0,0),
        new Voice("clear","Чистый голос","Убирает фоновый шум",1,0,0,100,0),
        new Voice("bass","Глубокий бас","Низкий, плотный",4,-5,-3,0,0),
        new Voice("narrator","Диктор","Спокойный низкий тембр",4,-2,-2,0,0),
        new Voice("giant","Великан","Очень низкий голос",4,-9,-5,0,0),
        new Voice("hero","Герой","Яркий, уверенный",4,2,-1,0,0),
        new Voice("light","Лёгкий голос","Светлый, высокий",4,4,2,0,0),
        new Voice("cartoon","Мультяшный","Высокий и звонкий",4,9,5,0,0),
        new Voice("goblin","Гоблин","Резкий высокий тембр",4,6,-3,0,0),
        new Voice("robot","Робот","Металлическая модуляция",4,-2,-1,0,1),
        new Voice("radio","Рация","Узкополосный радиозвук",4,0,0,0,2),
        new Voice("digital","8-бит","Цифровые искажения",4,3,1,0,3),
        new Voice("alien","Пришелец","Пульсирующий инопланетный голос",4,5,-4,0,4),
        new Voice("megaphone","Мегафон","Громкий, перегруженный звук",4,0,0,0,5),
        new Voice("spectre","Призрак","Дрожащий низкий тембр",4,-3,-4,0,6),
        new Voice("warm","Тёплый голос","Мягкий насыщенный тембр",4,-2,-1,0,7),
        new Voice("male","Низкий мужской","Низкий естественный тон",4,-4,-1,0,0),
        new Voice("female","Высокий женский","Светлый тембр",4,5,3,0,0),
        new Voice("child","Детский","Высокий лёгкий голос",4,7,4,0,0),
        new Voice("helium","Гелий","Очень высокий тон",4,12,6,0,0),
        new Voice("anime","Аниме · юный герой","Стилизованный голос",4,6,2,0,0),
        new Voice("orc","Фэнтези · орк","Грубый низкий голос",4,-7,-5,0,5),
        new Voice("lord","Космоопера · лорд","Мрачный металлический голос",4,-6,-2,0,1),
        new Voice("orator","Сатирический оратор","Условная пародийная манера",4,-1,-2,0,7),
        new Voice("vader","Дарт Вейдер · стиль","Кино · тёмный голос, резонанс шлема • не копия",4,-7,-3,0,10),
        new Voice("yoda","Йода · стиль","Кино · высокий шероховатый тембр • не копия",4,3,-5,0,7),
        new Voice("batman","Бэтмен · стиль","Кино · тёмный бас • не копия",4,-5,-4,0,7),
        new Voice("gollum","Голлум · стиль","Кино · резкий носовой оттенок • не копия",4,4,-5,0,5),
        new Voice("optimus","Оптимус Прайм · стиль","Кино · металлический резонанс • не копия",4,-4,-3,0,11),
        new Voice("shrek","Шрек · стиль","Мультфильм · широкий низкий тембр • не копия",4,-3,-4,0,0),
        new Voice("spongebob","Губка Боб · стиль","Мультфильм · высокий звонкий голос • не копия",4,10,4,0,0),
        new Voice("minion","Миньон · стиль","Мультфильм · сверхвысокий тон • не копия",4,11,5,0,0),
        new Voice("mickey","Микки Маус · стиль","Мультфильм · тонкий высокий голос • не копия",4,8,5,0,0),
        new Voice("naruto","Наруто · стиль","Аниме · энергичный юный тембр • не копия",4,5,1,0,7),
        new Voice("goku","Гоку · стиль","Аниме · яркий герой • не копия",4,2,1,0,7),
        new Voice("gojo","Годзё · стиль","Аниме · мягкий средний тембр • не копия",4,1,-1,0,7),
        new Voice("kratos","Кратос · стиль","Игры · суровый низкий голос • не копия",4,-8,-5,0,7),
        new Voice("geralt","Геральт · стиль","Игры · низкий сухой тембр, акцент речи • не копия",4,-4,-4,0,12),
        new Voice("doom","Палач Рока · стиль","Игры · тяжёлый шлемовый тембр • не копия",4,-6,-4,0,2),
        new Voice("glados","GLaDOS · стиль","Игры · электронный высокий голос • не копия",4,4,2,0,1),
        new Voice("sans","Санс · стиль","Игры · низкий мультяшный тембр • не копия",4,-6,2,0,3),
        new Voice("speech","Трибун · стиль","Пародия · выступление с трибуны • не копия",4,-2,0,0,2),
        new Voice("debate","Дебатёр · стиль","Пародия · плотный речевой тембр • не копия",4,1,-2,0,7),
        new Voice("echo","Эхо","Отражение 180 мс",4,0,0,0,8),
        new Voice("room","Малая комната","Короткие пространственные отражения",4,0,0,0,9),
        new Voice("gentlebass","Мягкий бас · F0","Мягкое понижение · проверенный вариант F0",8,-3.75f,-2.25f,0,0)
    };
    static boolean classic(int i){
        switch(valid(i)){case 0:case 1:case 2:case 6:case 7:case 9:case 10:case 11:case 16:case 17:case 18:case 19:case 43:case 44:case 45:return true;default:return false;}
    }
    static boolean inCategory(int i,int category){
        if(i<0||i>=ALL.length)return false;
        switch(category){
            case 0:return true;
            case 1:return classic(i);
            case 2:return !classic(i);
            case 3:return i>=24&&i<29;
            case 4:return i>=29&&i<33;
            case 5:return i>=33&&i<36;
            case 6:return i>=36&&i<41;
            case 7:return i>=41&&i<43;
            default:return false;
        }
    }
    static void blend(short[] a,short[] b,int percent){
        if(a.length!=b.length||percent<0||percent>100)throw new IllegalArgumentException("Invalid blend");
        for(int i=0;i<a.length;i++)a[i]=(short)Math.round((a[i]*(100-percent)+b[i]*percent)/100.0);
    }
    static void rampBlend(short[] a,short[] b,int start,int end){
        if(a.length!=b.length||a.length==0||start<0||start>100||end<0||end>100)throw new IllegalArgumentException("Invalid ramp");
        if(start==end){blend(a,b,end);return;}
        for(int i=0;i<a.length;i++){
            double w=start+(end-start)*(i+1.0)/a.length;
            a[i]=(short)Math.round((a[i]*(100-w)+b[i]*w)/100.0);
        }
    }
    // Search aliases follow stable voice IDs, never the translated display name or array position.
    private static String aliases(String id){
        switch(id){
            case "original":return "dry bypass natural обычный естественный без эффектов";
            case "clear":return "clean noise denoise rnnoise шумоподавление очистка микрофона";
            case "bass":return "deep bass low male низкий мужской глубокий";
            case "gentlebass":return "gentle soft bass f0 мягкий бас низкий";
            case "narrator":return "narrator announcer broadcast подкаст озвучка ведущий низкий";
            case "giant":return "giant monster deep low монстр низкий бас";
            case "hero":return "hero bright герой яркий";
            case "light":return "light high bright female высокий женский светлый";
            case "cartoon":return "cartoon high helium chipmunk мультфильм гелий бурундук высокий";
            case "goblin":return "goblin fantasy high фэнтези высокий";
            case "robot":return "robot robotic metal ring modulation робот металл модуляция";
            case "radio":return "radio walkie talkie telephone телефон рация радиосвязь";
            case "digital":return "digital 8bit 8 bit retro atari bitcrusher ретро биткрашер";
            case "alien":return "alien extraterrestrial sci fi инопланетянин космос";
            case "megaphone":return "megaphone speaker distortion громкоговоритель перегруз";
            case "spectre":return "spectre ghost phantom призрак фантом дух";
            case "warm":return "warm soft smooth теплый мягкий";
            case "male":return "male man deep мужской низкий";
            case "female":return "female woman bright женский высокий";
            case "child":return "child kid baby детский ребёнок";
            case "helium":return "helium chipmunk гелий бурундук";
            case "anime":return "anime cartoon аниме мультфильм герой";
            case "orc":return "orc fantasy game орк фэнтези игра";
            case "lord":return "space villain sci fi космос злодей";
            case "orator":return "orator parody satire оратор пародия сатира";
            case "vader":return "darth vader star wars звёздные войны";
            case "yoda":return "yoda star wars звёздные войны";
            case "batman":return "batman dc";
            case "gollum":return "gollum lotr властелин колец";
            case "optimus":return "optimus prime transformers трансформеры";
            case "shrek":return "shrek dreamworks";
            case "spongebob":return "spongebob sponge bob";
            case "minion":return "minion despicable me гадкий я";
            case "mickey":return "mickey mouse disney";
            case "naruto":return "naruto anime";
            case "goku":return "goku dragon ball";
            case "gojo":return "gojo jujutsu kaisen магическая битва";
            case "kratos":return "kratos god of war";
            case "geralt":return "geralt witcher ведьмак";
            case "doom":return "doom slayer doomguy";
            case "glados":return "glados portal";
            case "sans":return "sans undertale";
            case "speech":return "оратор политическая сатира speech parody";
            case "debate":return "дебаты политическая сатира debate parody";
            case "echo":return "echo delay отражение эхо";
            case "room":return "room reverb реверберация комната";
            default:return "";
        }
    }
    private static String normalize(String s){
        return s==null?"":s.toLowerCase(java.util.Locale.ROOT).replace('ё','е')
            .replaceAll("[^\\p{L}\\p{N}]+"," ").trim();
    }
    private static final String[] INDEX=new String[ALL.length];
    static{
        for(int i=0;i<ALL.length;i++){
            Voice v=ALL[i];INDEX[i]=normalize(v.id+" "+v.name+" "+v.description+" "+aliases(v.id));
        }
    }
    static String[] queryTerms(String query){
        String q=normalize(query);return q.isEmpty()?new String[0]:q.split(" +");
    }
    static boolean matches(int index,String[] terms){
        if(index<0||index>=INDEX.length)return false;
        for(String term:terms)if(!INDEX[index].contains(term))return false;
        return true;
    }
    static int valid(int i){return i>=0&&i<ALL.length?i:0;}
    static String[] labels(){String[] a=new String[ALL.length];for(int i=0;i<a.length;i++)a[i]=ALL[i].name;return a;}
}
