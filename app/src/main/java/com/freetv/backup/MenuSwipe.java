package com.freetv.backup;

/** Direction detector for a vertical swipe. Uses raw screen coordinates, not a moving list's coordinates. */
final class MenuSwipe {
    static final int NONE=0,HIDE=1,SHOW=2;
    private final float threshold,slop;
    private float startX,startY,lastY,distance;
    private int axis,direction;
    private boolean active;
    MenuSwipe(float threshold,float slop){this.threshold=threshold;this.slop=slop;}
    void down(float x,float y){startX=x;startY=lastY=y;distance=0;axis=direction=0;active=true;}
    void cancel(){active=false;distance=0;axis=direction=0;}
    int move(float x,float y){
        if(!active)return NONE;
        float dx=x-startX,dy=y-startY,step=y-lastY;lastY=y;
        if(axis==0){
            if(Math.max(Math.abs(dx),Math.abs(dy))<slop)return NONE;
            if(Math.abs(dx)>Math.abs(dy)*1.2f){axis=-1;return NONE;}
            if(Math.abs(dy)<Math.abs(dx)*1.1f)return NONE;
            axis=1;step=dy;
        }
        if(axis<0||Math.abs(step)<0.5f)return NONE;
        int next=step<0?HIDE:SHOW;
        if(next!=direction){direction=next;distance=0;}
        distance+=Math.abs(step);
        if(distance<threshold)return NONE;
        distance=0;return direction;
    }
}
