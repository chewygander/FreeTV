package com.freetv.backup;
public class MenuSwipeTest {
 static void check(boolean x,String m){if(!x)throw new AssertionError(m);}
 public static void main(String[] args){
  MenuSwipe s=new MenuSwipe(19,8);
  s.down(200,300);
  check(s.move(201,297)==MenuSwipe.NONE,"tap slop");
  check(s.move(201,290)==MenuSwipe.NONE,"short drag");
  check(s.move(201,277)==MenuSwipe.HIDE,"swipe up hides");
  check(s.move(202,282)==MenuSwipe.NONE,"tiny reverse doesn't flicker");
  check(s.move(202,300)==MenuSwipe.SHOW,"reverse gesture reveals");
  s.cancel();check(s.move(202,330)==MenuSwipe.NONE,"gesture canceled");
  s.down(100,100);check(s.move(135,105)==MenuSwipe.NONE,"horizontal gesture");
  check(s.move(135,155)==MenuSwipe.NONE,"horizontal axis stays locked");
  s.down(100,100);check(s.move(100,127)==MenuSwipe.SHOW,"downward swipe shows");
  s.down(100,100);check(s.move(100,60)==MenuSwipe.HIDE,"fast upward swipe");
  s.down(100,100);check(s.move(100,101)==MenuSwipe.NONE,"stationary tap");
  s.cancel();check(s.move(100,20)==MenuSwipe.NONE,"no stale gesture");
  System.out.println("Swipe direction, reversal, threshold, horizontal rejection, and cancellation passed.");
 }
}
