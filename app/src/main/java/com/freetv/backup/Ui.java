package com.freetv.backup;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.view.*;
import android.widget.*;

final class Ui {
    static final int BG=0xff101821,SURFACE=0xff1a2632,LINE=0xff2c3a48,TEXT=0xffedf5f5,
        MUTED=0xffa9bac8,ACCENT=0xffb9f269,ACCENT_DARK=0xff18270c,PINK=0xff80dbca,RED=0xffffb4a9;
    static int dp(Context c,float n){return (int)(c.getResources().getDisplayMetrics().density*n+0.5f);}
    static GradientDrawable shape(Context c,int color,int radius){
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(c,radius));return d;
    }
    static GradientDrawable outline(Context c,int fill,int stroke,int radius){
        GradientDrawable d=shape(c,fill,radius);d.setStroke(dp(c,1),stroke);return d;
    }
    static void clickable(Context c,View v,int color,int radius){
        StateListDrawable states=new StateListDrawable();
        states.addState(new int[]{android.R.attr.state_focused},outline(c,color,ACCENT,radius));
        states.addState(new int[]{},shape(c,color,radius));
        v.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33b9f269),states,shape(c,0xffffffff,radius)));
        v.setFocusable(true);v.setClickable(true);
    }
    static TextView text(Context c,String s,float size,int color,boolean bold){
        TextView t=new TextView(c);t.setText(s);t.setTextSize(size);t.setTextColor(color);
        if(bold)t.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));return t;
    }
    static TextView button(Context c,String s,boolean primary){
        TextView t=text(c,s,14,primary?ACCENT_DARK:TEXT,true);
        t.setGravity(Gravity.CENTER);t.setMinHeight(dp(c,46));t.setPadding(dp(c,13),dp(c,8),dp(c,13),dp(c,8));
        clickable(c,t,primary?ACCENT:SURFACE,12);return t;
    }
    static LinearLayout vertical(Context c){LinearLayout v=new LinearLayout(c);v.setOrientation(LinearLayout.VERTICAL);return v;}
    static LinearLayout horizontal(Context c){LinearLayout v=new LinearLayout(c);v.setOrientation(LinearLayout.HORIZONTAL);v.setGravity(Gravity.CENTER_VERTICAL);return v;}
    static LinearLayout.LayoutParams lp(int w,int h){return new LinearLayout.LayoutParams(w,h);}
    static LinearLayout.LayoutParams weighted(int h){return new LinearLayout.LayoutParams(0,h,1);}
    static void margin(Context c,View v,int l,int t,int r,int b){
        ViewGroup.MarginLayoutParams p=(ViewGroup.MarginLayoutParams)v.getLayoutParams();
        p.setMargins(dp(c,l),dp(c,t),dp(c,r),dp(c,b));v.setLayoutParams(p);
    }
    static void space(Context c,LinearLayout l,int amount){View v=new View(c); l.addView(v,lp(1,dp(c,amount)));}
}
