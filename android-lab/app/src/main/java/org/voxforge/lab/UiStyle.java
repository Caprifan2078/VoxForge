package org.voxforge.lab;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.widget.Button;
final class UiStyle {
    static int dp(Button b,int n){return Math.round(b.getResources().getDisplayMetrics().density*n);}
    static GradientDrawable bg(Button b,int color,int stroke){
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(b,10));d.setStroke(dp(b,1),stroke);return d;
    }
    static void action(Button b,boolean primary,boolean stop){
        int active=primary?0xff69e4d7:stop?0xff56303b:0xff243747;
        int stroke=primary?0xff69e4d7:stop?0xff875064:0xff40586a;
        StateListDrawable states=new StateListDrawable();
        states.addState(new int[]{-android.R.attr.state_enabled},bg(b,0xff1a252f,0xff273542));
        states.addState(new int[]{android.R.attr.state_pressed},bg(b,primary?0xff9af5e9:0xff3e586c,stroke));
        states.addState(new int[]{},bg(b,active,stroke));
        b.setBackground(states);b.setAllCaps(false);b.setTextSize(14);
        b.setTextColor(new ColorStateList(new int[][]{new int[]{-android.R.attr.state_enabled},new int[]{}},new int[]{0xff81919e,primary?0xff102323:Color.WHITE}));
        b.setMinHeight(dp(b,44));b.setMinimumHeight(dp(b,44));b.setPadding(dp(b,8),dp(b,5),dp(b,8),dp(b,5));
    }
}
