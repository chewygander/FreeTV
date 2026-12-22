package com.freetv.backup;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Rect;
import android.view.*;
import android.view.accessibility.AccessibilityManager;
import android.view.animation.DecelerateInterpolator;
import android.widget.AbsListView;
import android.widget.LinearLayout;
import java.util.*;
import static com.freetv.backup.Ui.*;

/** Slides a panel upwards while releasing its measured height to the scrolling catalogue. */
final class ScrollMenus {
    static final class Panel extends ViewGroup {
        final LinearLayout content;
        private float fraction=1f;
        private int naturalHeight;
        Panel(Context c){super(c);setClipChildren(true);setClipToPadding(true);content=vertical(c);addView(content,new LayoutParams(-1,-2));}
        void fraction(float value){fraction=Math.max(0f,Math.min(1f,value));requestLayout();}
        @Override protected void onMeasure(int widthSpec,int heightSpec){
            int width=MeasureSpec.getSize(widthSpec);
            content.measure(MeasureSpec.makeMeasureSpec(width,MeasureSpec.EXACTLY),MeasureSpec.makeMeasureSpec(0,MeasureSpec.UNSPECIFIED));
            naturalHeight=content.getMeasuredHeight();
            setMeasuredDimension(resolveSize(width,widthSpec),resolveSize(Math.round(naturalHeight*fraction),heightSpec));
        }
        @Override protected void onLayout(boolean changed,int l,int t,int r,int b){
            int bottom=getMeasuredHeight();content.layout(0,bottom-naturalHeight,r-l,bottom);
        }
        void interactive(boolean value){
            setDescendantFocusability(value?FOCUS_BEFORE_DESCENDANTS:FOCUS_BLOCK_DESCENDANTS);
            setImportantForAccessibility(value?IMPORTANT_FOR_ACCESSIBILITY_AUTO:IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        }
    }
    private final Context context;
    private final Panel[] panels;
    private final Runnable onHide;
    private final MenuSwipe swipe;
    private final Rect bounds=new Rect();
    private ValueAnimator animator;
    private float fraction=1f;
    private boolean expanded=true,tracking,disposed;
    ScrollMenus(Context context,Runnable onHide,Panel... panels){
        this.context=context;this.panels=panels;this.onHide=onHide;
        swipe=new MenuSwipe(dp(context,19),dp(context,8));
    }
    boolean expanded(){return expanded;}
    private boolean accessibility(){AccessibilityManager m=(AccessibilityManager)context.getSystemService(Context.ACCESSIBILITY_SERVICE);return m!=null&&m.isTouchExplorationEnabled();}
    void open(){set(true,true);}
    void immediate(boolean open){set(open,false);}
    void close(){set(false,true);}
    private void set(boolean value,boolean animate){
        if(disposed)return;if(!value&&accessibility())value=true;
        float target=value?1f:0f;
        if(expanded==value&&((animator!=null&&animator.isRunning())||Math.abs(fraction-target)<0.001f))return;
        expanded=value;
        if(animator!=null){animator.cancel();animator=null;}
        if(!value&&onHide!=null)onHide.run();
        for(Panel panel:panels)panel.interactive(value);
        if(!animate||Math.abs(target-fraction)<0.01f){apply(target);return;}
        animator=ValueAnimator.ofFloat(fraction,target);
        animator.setDuration(Math.max(95,Math.round(180*Math.abs(target-fraction))));
        animator.setInterpolator(new DecelerateInterpolator(1.3f));
        animator.addUpdateListener(a->apply((Float)a.getAnimatedValue()));animator.start();
    }
    private void apply(float value){fraction=value;for(Panel p:panels)p.fraction(value);}
    private boolean inside(AbsListView list,MotionEvent event){
        if(list==null||!list.isShown()||!list.getGlobalVisibleRect(bounds))return false;
        // Global visible rect and raw coordinates both include the activity's location on screen.
        int[] location=new int[2];list.getLocationOnScreen(location);
        float x=event.getRawX(),y=event.getRawY();
        return x>=location[0]&&x<location[0]+list.getWidth()&&y>=location[1]&&y<location[1]+list.getHeight();
    }
    private boolean scrollable(AbsListView list){return list!=null&&list.getCount()>0&&(list.canScrollVertically(1)||list.canScrollVertically(-1));}
    void touch(MotionEvent e,AbsListView list){
        if(disposed)return;
        int a=e.getActionMasked();
        if(a==MotionEvent.ACTION_DOWN){tracking=inside(list,e);if(tracking)swipe.down(e.getRawX(),e.getRawY());else swipe.cancel();return;}
        if(a==MotionEvent.ACTION_SCROLL&&inside(list,e)){wheel(e,list);return;}
        if(!tracking)return;
        if(a==MotionEvent.ACTION_CANCEL||a==MotionEvent.ACTION_UP||a==MotionEvent.ACTION_POINTER_DOWN||e.getPointerCount()>1){tracking=false;swipe.cancel();return;}
        if(a!=MotionEvent.ACTION_MOVE)return;
        int direction=swipe.move(e.getRawX(),e.getRawY());
        if(direction==MenuSwipe.SHOW)open();else if(direction==MenuSwipe.HIDE&&scrollable(list))close();
    }
    void wheel(MotionEvent e,AbsListView list){
        if(e.getActionMasked()!=MotionEvent.ACTION_SCROLL||!inside(list,e))return;
        float y=e.getAxisValue(MotionEvent.AXIS_VSCROLL);if(y>0)open();else if(y<0&&scrollable(list))close();
    }
    void key(KeyEvent e,AbsListView list){
        if(e.getAction()!=KeyEvent.ACTION_DOWN)return;
        if(e.getKeyCode()==KeyEvent.KEYCODE_DPAD_UP&&!expanded)open();
        else if(e.getKeyCode()==KeyEvent.KEYCODE_DPAD_DOWN&&list!=null&&list.hasFocus()&&scrollable(list)&&list.canScrollVertically(1))close();
    }
    void dispose(){disposed=true;tracking=false;swipe.cancel();if(animator!=null){animator.cancel();animator=null;}}
}
