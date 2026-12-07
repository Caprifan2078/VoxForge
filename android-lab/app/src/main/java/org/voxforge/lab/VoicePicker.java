package org.voxforge.lab;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.*;
final class VoicePicker extends LinearLayout {
    interface Change { void selected(int index); }
    private final Button[] buttons=new Button[VoiceCatalog.ALL.length];
    private final int[] painted=new int[buttons.length];
    private int paintCount;
    int paintCount(){return paintCount;}
    private final LinearLayout[] rows=new LinearLayout[(buttons.length+1)/2];
    private final Change change;
    private final SharedPreferences prefs;
    private int selected=0,liveMode=-1;
    void setLiveMode(int mode){liveMode=mode;paint();}
    private boolean onlyFavorites=false;
    private int category=0;
    void category(int n){category=n;filter(query,onlyFavorites);}
    private String query="";
    private final TextView empty,count;
    private int dp(int v){return Math.round(v*getResources().getDisplayMetrics().density);}
    VoicePicker(Context c,Change change){
        super(c);this.change=change;setOrientation(VERTICAL);
        java.util.Arrays.fill(painted,-1);
        prefs=c.getSharedPreferences("voice-favorites",Context.MODE_PRIVATE);
        count=new TextView(c);count.setTextColor(0xffb7c8d8);count.setPadding(dp(8),dp(4),dp(8),dp(4));addView(count);
        empty=new TextView(c);empty.setText("Нет подходящих голосов");empty.setTextColor(Color.WHITE);
        empty.setPadding(dp(8),dp(16),dp(8),dp(16));addView(empty);
        for(int i=0;i<buttons.length;i+=2){
            LinearLayout row=new LinearLayout(c);rows[i/2]=row;row.setOrientation(HORIZONTAL);addView(row);
            for(int j=i;j<Math.min(i+2,buttons.length);j++){
                final int k=j;VoiceCatalog.Voice v=VoiceCatalog.ALL[j];
                Button b=new Button(c);buttons[j]=b;b.setAllCaps(false);b.setTextSize(14);
                b.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
                b.setPadding(dp(12),dp(8),dp(8),dp(8));b.setMinHeight(dp(68));b.setMinimumHeight(dp(68));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);lp.setMargins(dp(3),dp(3),dp(3),dp(3));row.addView(b,lp);
                b.setOnClickListener(w->select(k));
            }
        }
        paint();filter("",false);
    }
    boolean favorite(int i){return prefs.getBoolean(VoiceCatalog.ALL[VoiceCatalog.valid(i)].id,false);}
    void toggleFavorite(int i){i=VoiceCatalog.valid(i);prefs.edit().putBoolean(VoiceCatalog.ALL[i].id,!favorite(i)).apply();paint();filter(query,onlyFavorites);}
    void select(int n){n=VoiceCatalog.valid(n);if(!VoiceCatalog.canSwitch(liveMode,n))return;selected=n;paint();change.selected(selected);}
    void filter(String s,boolean favorites){
        query=s==null?"":s;onlyFavorites=favorites;int found=0;
        String[] terms=VoiceCatalog.queryTerms(query);
        for(int i=0;i<buttons.length;i++){
            boolean match=(!favorites||favorite(i))&&VoiceCatalog.matches(i,terms)&&VoiceCatalog.inCategory(i,category);
            int visibility=match?VISIBLE:GONE;
            if(buttons[i].getVisibility()!=visibility)buttons[i].setVisibility(visibility);
            if(match)found++;
        }
        for(int i=0;i<rows.length;i++){boolean any=false;for(int j=i*2;j<Math.min(i*2+2,buttons.length);j++)any|=buttons[j].getVisibility()==VISIBLE;int visibility=any?VISIBLE:GONE;if(rows[i].getVisibility()!=visibility)rows[i].setVisibility(visibility);}
        String summary="Найдено: "+found+" / "+buttons.length;
        if(!summary.contentEquals(count.getText()))count.setText(summary);
        String message=favorites?"Нет подходящих избранных голосов":"Нет подходящих голосов";
        if(!message.contentEquals(empty.getText()))empty.setText(message);
        empty.setVisibility(found==0?VISIBLE:GONE);
    }
    void paint(){for(int i=0;i<buttons.length;i++){
        Button b=buttons[i];boolean chosen=i==selected;
        VoiceCatalog.Voice v=VoiceCatalog.ALL[i];
        boolean enabled=isEnabled()&&VoiceCatalog.canSwitch(liveMode,i),fav=favorite(i);
        int key=(chosen?1:0)|(enabled?2:0)|(fav?4:0);
        if(painted[i]==key)continue;
        painted[i]=key;paintCount++;
        b.setEnabled(enabled);
        String heading=(fav?"★ ":"")+v.name;
        android.text.SpannableString caption=new android.text.SpannableString(heading+"\n"+v.description);
        caption.setSpan(new android.text.style.StyleSpan(Typeface.BOLD),0,heading.length(),android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        caption.setSpan(new android.text.style.RelativeSizeSpan(.84f),heading.length()+1,caption.length(),android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        caption.setSpan(new android.text.style.ForegroundColorSpan(enabled?0xffb7c8d8:0xff81919e),heading.length()+1,caption.length(),android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        b.setText(caption);
        GradientDrawable bg=new GradientDrawable();bg.setCornerRadius(dp(14));bg.setColor(chosen?0xff20504f:0xff202d3b);
        bg.setStroke(dp(chosen?2:1),chosen?0xff69e4d7:0xff344657);
        b.setBackground(bg);b.setTextColor(!enabled?0xff81919e:chosen?0xffa6fff5:Color.WHITE);b.setTypeface(null,Typeface.NORMAL);
        b.setContentDescription(v.name+(chosen?", выбран":"")+(fav?", в избранном":"")+(!enabled?", остановите LIVE для смены движка":""));
    }}
    @Override public void setEnabled(boolean enabled){super.setEnabled(enabled);if(buttons!=null&&buttons.length>0&&buttons[buttons.length-1]!=null)paint();}
}
