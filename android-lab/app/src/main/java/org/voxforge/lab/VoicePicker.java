package org.voxforge.lab;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.widget.*;
/** Compact grid of named effects. Selection is explicit, never automatically starts audio. */
final class VoicePicker extends LinearLayout {
    interface Change { void selected(int index); }
    private final Button[] buttons=new Button[VoiceCatalog.ALL.length];
    private final Change change;
    private int selected=0;
    private int dp(int v){return Math.round(v*getResources().getDisplayMetrics().density);}
    VoicePicker(Context c,Change change){
        super(c);this.change=change;setOrientation(VERTICAL);
        for(int i=0;i<buttons.length;i+=2){
            LinearLayout row=new LinearLayout(c);row.setOrientation(HORIZONTAL);addView(row);
            for(int j=i;j<Math.min(i+2,buttons.length);j++){
                final int k=j;VoiceCatalog.Voice v=VoiceCatalog.ALL[j];
                Button b=new Button(c);buttons[j]=b;b.setAllCaps(false);b.setTextSize(15);
                b.setText(v.name+"\n"+v.description);b.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
                b.setPadding(dp(12),dp(8),dp(8),dp(8));b.setMinHeight(dp(68));b.setMinimumHeight(dp(68));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);lp.setMargins(dp(3),dp(3),dp(3),dp(3));row.addView(b,lp);
                b.setOnClickListener(w->select(k));
            }
        }
        paint();
    }
    void select(int n){selected=VoiceCatalog.valid(n);paint();change.selected(selected);}
    void paint(){for(int i=0;i<buttons.length;i++){
        Button b=buttons[i];boolean chosen=i==selected;
        GradientDrawable bg=new GradientDrawable();bg.setCornerRadius(dp(14));bg.setColor(chosen?0xff20504f:0xff202d3b);
        bg.setStroke(dp(chosen?2:1),chosen?0xff69e4d7:0xff344657);
        b.setBackground(bg);b.setTextColor(chosen?0xffa6fff5:Color.WHITE);b.setTypeface(null,chosen?Typeface.BOLD:Typeface.NORMAL);
        b.setContentDescription(VoiceCatalog.ALL[i].name+(chosen?", выбран":""));
    }}
    @Override public void setEnabled(boolean enabled){super.setEnabled(enabled);for(Button b:buttons)if(b!=null)b.setEnabled(enabled);}
}
