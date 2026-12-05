package org.voxforge.lab;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.widget.*;
import android.app.Dialog;
import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.text.TextWatcher;
import android.text.Editable;
final class UiStyle {
    static int dp(View b,int n){return Math.round(b.getResources().getDisplayMetrics().density*n);}
    static GradientDrawable bg(View b,int color,int stroke){
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(b,10));d.setStroke(dp(b,1),stroke);return d;
    }
    interface Selection { void selected(int index); }
    static void field(EditText v){
        v.setBackground(bg(v,0xff1a2635,0xff40586a));
        v.setTextColor(0xffedf5fb);v.setHintTextColor(0xffa4b7ca);
        v.setPadding(dp(v,12),dp(v,7),dp(v,12),dp(v,7));
    }
    static void slider(SeekBar s){
        s.setProgressTintList(ColorStateList.valueOf(0xff69e4d7));
        s.setThumbTintList(ColorStateList.valueOf(0xff69e4d7));
        s.setProgressBackgroundTintList(ColorStateList.valueOf(0xff40586a));
    }
    static void sheet(Context context,String title,String message,View body,String negative,String positive,Runnable apply){
        Dialog dialog=new Dialog(context);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout panel=new LinearLayout(context);panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackground(bg(panel,0xff141e2b,0xff40586a));
        panel.setPadding(dp(panel,16),dp(panel,16),dp(panel,16),dp(panel,12));
        TextView header=new TextView(context);header.setText(title);header.setTextColor(0xffedf5fb);header.setTextSize(21);header.setTypeface(null,Typeface.BOLD);panel.addView(header);
        if(message!=null&&!message.isEmpty()){
            TextView detail=new TextView(context);detail.setText(message);detail.setTextColor(0xffb7c8d8);detail.setTextSize(14);detail.setPadding(0,dp(panel,8),0,dp(panel,12));
            ScrollView scroll=new ScrollView(context);scroll.addView(detail);
            panel.addView(scroll,new LinearLayout.LayoutParams(-1,message.length()>500?Math.min(dp(panel,330),panel.getResources().getDisplayMetrics().heightPixels/3):-2));
        }
        if(body!=null)panel.addView(body,new LinearLayout.LayoutParams(-1,-2));
        LinearLayout actions=new LinearLayout(context);actions.setGravity(Gravity.END);panel.addView(actions);
        if(negative!=null){
            Button cancel=new Button(context);cancel.setText(negative);action(cancel,false,false);
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);lp.setMargins(0,dp(panel,6),dp(panel,6),0);actions.addView(cancel,lp);
            cancel.setOnClickListener(v->dialog.dismiss());
        }
        Button ok=new Button(context);ok.setText(positive);action(ok,true,false);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);lp.setMargins(0,dp(panel,6),0,0);actions.addView(ok,lp);
        ok.setOnClickListener(v->{dialog.dismiss();if(apply!=null)apply.run();});
        panel.setFocusableInTouchMode(true);panel.requestFocus();dialog.setContentView(panel);
        Window window=dialog.getWindow();
        if(window!=null){window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);}
        dialog.show();if(window!=null)window.setLayout(Math.min(dp(panel,520),Math.max(dp(panel,220),panel.getResources().getDisplayMetrics().widthPixels-dp(panel,24))),-2);
    }
    static void choose(Context context,String title,String subtitle,String[] names,int selected,Selection choice){
        Dialog dialog=new Dialog(context);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout panel=new LinearLayout(context);panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackground(bg(panel,0xff141e2b,0xff40586a));
        panel.setPadding(dp(panel,16),dp(panel,16),dp(panel,16),dp(panel,12));
        TextView header=new TextView(context);header.setText(title);header.setTextColor(0xffedf5fb);header.setTextSize(21);header.setTypeface(null,Typeface.BOLD);panel.addView(header);
        TextView detail=new TextView(context);detail.setText(subtitle);detail.setTextColor(0xffb7c8d8);detail.setTextSize(13);detail.setPadding(0,dp(panel,5),0,dp(panel,12));panel.addView(detail);
        EditText search=new EditText(context);search.setSingleLine(true);search.setHint("Поиск");field(search);
        if(names.length>8)panel.addView(search,new LinearLayout.LayoutParams(-1,dp(panel,46)));
        ScrollView scroll=new ScrollView(context);LinearLayout rows=new LinearLayout(context);rows.setOrientation(LinearLayout.VERTICAL);scroll.addView(rows);
        int height=Math.min(dp(panel,360),Math.max(dp(panel,80),panel.getResources().getDisplayMetrics().heightPixels/3));
        panel.addView(scroll,new LinearLayout.LayoutParams(-1,height));
        Runnable refresh=()->{
            rows.removeAllViews();
            String query=search.getText().toString().trim().toLowerCase(java.util.Locale.ROOT);
            for(int i=0;i<names.length;i++){
                if(!names[i].toLowerCase(java.util.Locale.ROOT).contains(query))continue;
                final int index=i;
                Button row=new Button(context);row.setText((i==selected?"✓  ":"")+names[i]);action(row,i==selected,false);
                row.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);row.setTextSize(14);
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.setMargins(0,dp(row,3),0,dp(row,3));rows.addView(row,lp);
                row.setOnClickListener(v->{dialog.dismiss();choice.selected(index);});
            }
            if(rows.getChildCount()==0){TextView empty=new TextView(context);empty.setText("Ничего не найдено");empty.setTextColor(0xffb7c8d8);rows.addView(empty);}
        };
        search.addTextChangedListener(new TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){refresh.run();}
            public void afterTextChanged(Editable e){}
        });
        refresh.run();
        Button cancel=new Button(context);cancel.setText("Отмена");action(cancel,false,false);panel.addView(cancel);cancel.setOnClickListener(v->dialog.dismiss());
        panel.setFocusableInTouchMode(true);panel.requestFocus();dialog.setContentView(panel);
        Window window=dialog.getWindow();
        if(window!=null){window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);}
        dialog.show();
        if(window!=null)window.setLayout(Math.min(dp(panel,520),Math.max(dp(panel,220),panel.getResources().getDisplayMetrics().widthPixels-dp(panel,24))),-2);
    }
    static final class Choice extends Button {
        private final String title;private final String[] names;private int selected=0;private Selection callback;
        Choice(Context c,String title,String[] names){
            super(c);this.title=title;this.names=names.clone();action(this,false,false);setGravity(Gravity.START|Gravity.CENTER_VERTICAL);
            setSelection(0);setOnClickListener(v->choose(c,title,"Выберите один вариант",this.names,selected,this::setSelection));
        }
        void setSelection(int index){
            if(index<0||index>=names.length)return;
            selected=index;setText(title+"  ·  "+names[index]+"  ⌄");setContentDescription(title+": "+names[index]);
            if(callback!=null)callback.selected(index);
        }
        int getSelectedItemPosition(){return selected;}
        void onChange(Selection c){callback=c;}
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
