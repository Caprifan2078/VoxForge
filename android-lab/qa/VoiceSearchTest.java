package org.voxforge.lab;
public final class VoiceSearchTest {
    static void req(boolean b,String s){if(!b)throw new AssertionError(s);}
    static boolean match(int i,String q){return VoiceCatalog.matches(i,VoiceCatalog.queryTerms(q));}
    public static void main(String[] args){
        java.util.Set<String> ids=new java.util.HashSet<>();
        for(int i=0;i<VoiceCatalog.ALL.length;i++){
            VoiceCatalog.Voice v=VoiceCatalog.ALL[i];
            req(ids.add(v.id),"duplicate voice ID");
            if(i>=2)req(v.mode==(v.id.equals("gentlebass")?8:4)&&v.mix==0,"Classic voice must bypass RNNoise: "+v.id);
            req(match(i,v.id)&&match(i,v.name)&&match(i,""),"base search "+v.id);
            req(!match(i,"zxq-not-a-real-voice"),"unrelated query");
            req(v.mode>=0&&v.mode<=11&&Math.abs(v.pitch)<=12&&Math.abs(v.formant)<=6&&v.mix>=0&&v.mix<=100&&v.effect>=0&&v.effect<=12,"invalid DSP preset");
        }
        req(VoiceCatalog.canSwitch(4,2)&&VoiceCatalog.canSwitch(4,44),"live compatible switch");
        req(!VoiceCatalog.canSwitch(4,0)&&!VoiceCatalog.canSwitch(4,1)&&!VoiceCatalog.canSwitch(4,-1),"live mode guard");
        for(int engine:new int[]{2,4,6,8,10})for(int i=2;i<45;i++)req(VoiceCatalog.canSwitch(engine,i),"classic live switch");
        req(VoiceCatalog.canSwitch(8,45)&&!VoiceCatalog.canSwitch(4,45),"explicit F0 mode");
        req(VoiceCatalog.mixerCompatible(8,45)&&!VoiceCatalog.mixerCompatible(4,45)&&!VoiceCatalog.mixerCompatible(0,0),"mixer mode guard");
        VoiceCatalog.Voice gentle=VoiceCatalog.ALL[45];
        req(gentle.pitch==-3.75f&&gentle.formant==-2.25f&&gentle.mode==8,"exact tested gentle bass");
        req(VoiceCatalog.pitchValue(VoiceCatalog.pitchProgress(gentle.pitch))==gentle.pitch&&VoiceCatalog.formantValue(VoiceCatalog.formantProgress(gentle.formant))==gentle.formant,"quarter semitone roundtrip");
        for(int i=0;i<=96;i++)req(VoiceCatalog.pitchProgress(VoiceCatalog.pitchValue(i))==i,"pitch slider");
        for(int i=0;i<=48;i++)req(VoiceCatalog.formantProgress(VoiceCatalog.formantValue(i))==i,"formant slider");
        req(!VoiceCatalog.canSwitch(8,0)&&!VoiceCatalog.canSwitch(8,1)&&!VoiceCatalog.canSwitch(9,2)&&!VoiceCatalog.canSwitch(8,999),"tracked mode guard");
        req(VoiceCatalog.canSwitch(-1,0),"idle original");
        VoiceCatalog.Settings old=VoiceCatalog.settings(VoiceCatalog.ALL[2]);
        VoiceCatalog.Settings next=VoiceCatalog.settings(VoiceCatalog.ALL[9]);
        req(old.pitch==-5&&old.effect==0&&next.pitch==-2&&next.effect==1,"preset snapshot");
        req(old.withPitch(6).pitch==6&&old.pitch==-5&&old.withMix(.3f).effect==old.effect,"immutable updates");
        short[] rampA=new short[480],rampB=new short[480];
        java.util.Arrays.fill(rampA,(short)10000);java.util.Arrays.fill(rampB,(short)-10000);
        VoiceCatalog.rampBlend(rampA,rampB,0,100);
        req(rampA[0]>=9958&&rampA[479]==-10000,"ramp endpoints");
        for(int i=1;i<480;i++)req(rampA[i]<=rampA[i-1],"monotonic ramp");
        short[] a={32767,-32768,1000,-1000},b={-32768,32767,3000,-3000};
        VoiceCatalog.blend(a,b,25);req(a[0]==16383&&a[1]==-16384&&a[2]==1500&&a[3]==-1500,"PCM blend");
        VoiceCatalog.blend(a,b,100);req(java.util.Arrays.equals(a,b),"100% second");
        req(VoiceCatalog.ALL[24].effect==10&&VoiceCatalog.ALL[28].effect==11&&VoiceCatalog.ALL[37].effect==12,"dedicated character effects");
        req(VoiceCatalog.classic(16)&&!VoiceCatalog.classic(20),"categories");
        req(VoiceCatalog.engineLabels().length==12&&VoiceCatalog.engineLabel(8).equals("F0 · DSP 50 мс")&&VoiceCatalog.engineDelayMs(11)==100,"engine metadata");
        req(VoiceCatalog.testedEngineHint(VoiceCatalog.ALL[2],VoiceCatalog.settings(VoiceCatalog.ALL[2]),4).contains("F0"),"bass recommendation");
        req(VoiceCatalog.testedEngineHint(VoiceCatalog.ALL[2],VoiceCatalog.settings(VoiceCatalog.ALL[2]),8).isEmpty(),"bass already selected");
        req(VoiceCatalog.testedEngineHint(VoiceCatalog.ALL[2],VoiceCatalog.settings(VoiceCatalog.ALL[2]).withPitch(-4),4).isEmpty(),"modified preset no recommendation");
        req(VoiceCatalog.testedEngineHint(VoiceCatalog.ALL[24],VoiceCatalog.settings(VoiceCatalog.ALL[24]),2).contains("быстрый"),"Vader recommendation");
        req(VoiceCatalog.ALL.length==46,"expanded pack");
        req(match(24,"darth vader")&&VoiceCatalog.inCategory(24,3),"movie pack");
        req(match(33,"naruto")&&VoiceCatalog.inCategory(33,5),"anime pack");
        req(match(36,"kratos")&&VoiceCatalog.inCategory(36,6),"game pack");
        req(VoiceCatalog.inCategory(41,7)&&!VoiceCatalog.inCategory(41,3),"parody category");
        req(match(2,"deep НИЗКИЙ"),"mixed-language search");
        req(match(45,"gentle bass")&&VoiceCatalog.classic(45),"gentle bass search");
        req(match(15,"ТЕПЛЫЙ"),"Russian yo normalization");
        req(match(11,"8-бит")&&match(11,"8bit retro"),"numeric and hyphen");
        req(match(10,"  РАЦИЯ, radio  "),"punctuation and whitespace");
        req(match(1,"RNNoise очистка"),"technical alias");
        req(!match(0,"robot")&&!match(-1,""),"negative matching");
        for(int k=0;k<10000;k++)for(int i=0;i<VoiceCatalog.ALL.length;i++)
            req(match(i,VoiceCatalog.ALL[i].id),"repeat lookup");
        System.out.println("Voice search: "+ids.size()+" unique presets, multilingual aliases and repeat lookups passed");
    }
}
