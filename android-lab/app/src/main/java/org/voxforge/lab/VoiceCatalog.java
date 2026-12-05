package org.voxforge.lab;
final class VoiceCatalog {
    static final class Voice {
        final String id,name,description; final int mode,pitch,formant,mix,effect;
        Voice(String id,String name,String description,int mode,int pitch,int formant,int mix,int effect){
            this.id=id;this.name=name;this.description=description;this.mode=mode;this.pitch=pitch;this.formant=formant;this.mix=mix;this.effect=effect;
        }
    }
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
        new Voice("orator","Сатирический оратор","Условная пародийная манера",4,-1,-2,0,7)
    };
    static boolean classic(int i){
        switch(valid(i)){case 0:case 1:case 2:case 6:case 7:case 9:case 10:case 11:case 16:case 17:case 18:case 19:return true;default:return false;}
    }
    static void blend(short[] a,short[] b,int percent){
        if(a.length!=b.length||percent<0||percent>100)throw new IllegalArgumentException("Invalid blend");
        for(int i=0;i<a.length;i++)a[i]=(short)Math.round((a[i]*(100-percent)+b[i]*percent)/100.0);
    }
    // Search aliases follow stable voice IDs, never the translated display name or array position.
    private static String aliases(String id){
        switch(id){
            case "original":return "dry bypass natural обычный естественный без эффектов";
            case "clear":return "clean noise denoise rnnoise шумоподавление очистка микрофона";
            case "bass":return "deep bass low male низкий мужской глубокий";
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
