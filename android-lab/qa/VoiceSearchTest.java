package org.voxforge.lab;
public final class VoiceSearchTest {
    static void req(boolean b,String s){if(!b)throw new AssertionError(s);}
    static boolean match(int i,String q){return VoiceCatalog.matches(i,VoiceCatalog.queryTerms(q));}
    public static void main(String[] args){
        java.util.Set<String> ids=new java.util.HashSet<>();
        for(int i=0;i<VoiceCatalog.ALL.length;i++){
            VoiceCatalog.Voice v=VoiceCatalog.ALL[i];
            req(ids.add(v.id),"duplicate voice ID");
            if(i>=2)req(v.mode==4&&v.mix==0,"Classic voice must bypass RNNoise: "+v.id);
            req(match(i,v.id)&&match(i,v.name)&&match(i,""),"base search "+v.id);
            req(!match(i,"zxq-not-a-real-voice"),"unrelated query");
            req(v.mode>=0&&v.mode<=9&&Math.abs(v.pitch)<=12&&Math.abs(v.formant)<=6&&v.mix>=0&&v.mix<=100&&v.effect>=0&&v.effect<=9,"invalid DSP preset");
        }
        short[] a={32767,-32768,1000,-1000},b={-32768,32767,3000,-3000};
        VoiceCatalog.blend(a,b,25);req(a[0]==16383&&a[1]==-16384&&a[2]==1500&&a[3]==-1500,"PCM blend");
        VoiceCatalog.blend(a,b,100);req(java.util.Arrays.equals(a,b),"100% second");
        req(VoiceCatalog.classic(16)&&!VoiceCatalog.classic(20),"categories");
        req(VoiceCatalog.ALL.length==45,"expanded pack");
        req(match(24,"darth vader")&&VoiceCatalog.inCategory(24,3),"movie pack");
        req(match(33,"naruto")&&VoiceCatalog.inCategory(33,5),"anime pack");
        req(match(36,"kratos")&&VoiceCatalog.inCategory(36,6),"game pack");
        req(VoiceCatalog.inCategory(41,7)&&!VoiceCatalog.inCategory(41,3),"parody category");
        req(match(2,"deep НИЗКИЙ"),"mixed-language search");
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
