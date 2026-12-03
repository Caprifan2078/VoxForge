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
        new Voice("bass","Глубокий бас","Низкий, плотный",5,-5,-3,75,0),
        new Voice("narrator","Диктор","Спокойный низкий тембр",5,-2,-2,65,0),
        new Voice("giant","Великан","Очень низкий голос",5,-9,-5,50,0),
        new Voice("hero","Герой","Яркий, уверенный",5,2,-1,65,0),
        new Voice("light","Лёгкий голос","Светлый, высокий",5,4,2,70,0),
        new Voice("cartoon","Мультяшный","Высокий и звонкий",5,9,5,50,0),
        new Voice("goblin","Гоблин","Резкий высокий тембр",5,6,-3,50,0),
        new Voice("robot","Робот","Металлическая модуляция",5,-2,-1,60,1),
        new Voice("radio","Рация","Узкополосный радиозвук",5,0,0,50,2),
        new Voice("digital","8-бит","Цифровые искажения",5,3,1,50,3),
        new Voice("alien","Пришелец","Пульсирующий инопланетный голос",5,5,-4,45,4),
        new Voice("megaphone","Мегафон","Громкий, перегруженный звук",5,0,0,60,5),
        new Voice("spectre","Призрак","Дрожащий низкий тембр",5,-3,-4,35,6),
        new Voice("warm","Тёплый голос","Мягкий насыщенный тембр",5,-2,-1,65,7)
    };
    static int valid(int i){return i>=0&&i<ALL.length?i:0;}
    static String[] labels(){String[] a=new String[ALL.length];for(int i=0;i<a.length;i++)a[i]=ALL[i].name;return a;}
}
