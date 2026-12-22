package com.freetv.backup;
final class VideoSizing {
    static int[] dimensions(int w,int h,int vw,int vh,float pixel,int mode){
        if(mode==1||vw<=0||vh<=0||pixel<=0||Float.isNaN(pixel)||Float.isInfinite(pixel))return new int[]{w,h};
        double ratio=(double)vw*pixel/vh;if(ratio<0.05||ratio>20)return new int[]{w,h};
        double available=(double)w/h;
        if(mode==2)return available>ratio?new int[]{w,Math.max(1,(int)Math.round(w/ratio))}:new int[]{Math.max(1,(int)Math.round(h*ratio)),h};
        return available>ratio?new int[]{Math.max(1,(int)Math.round(h*ratio)),h}:new int[]{w,Math.max(1,(int)Math.round(w/ratio))};
    }
}
