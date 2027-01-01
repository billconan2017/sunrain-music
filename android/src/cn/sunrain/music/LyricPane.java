// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import android.animation.ObjectAnimator;
import android.content.Context;
import android.graphics.Typeface;
import android.os.SystemClock;
import android.text.Layout;
import android.text.Spannable;
import android.text.style.ForegroundColorSpan;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.animation.DecelerateInterpolator;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.function.IntConsumer;
import static cn.sunrain.music.Skin.*;

/** One indexed text layout for the entire lyric. A drag temporarily leaves follow mode. */
final class LyricPane extends ScrollView {
    private final TextView text;
    private final ForegroundColorSpan highlight=new ForegroundColorSpan(MINT);
    private final GestureDetector gestures;
    private final int inset;
    private final ObjectAnimator scroll;
    private Lyrics lyrics;
    private int selected=-1;
    private boolean follow, touching, first;
    private long manualUntil;

    LyricPane(Context context,boolean split,IntConsumer onLine) {
        super(context);
        inset=Math.round(8*getResources().getDisplayMetrics().density);
        setVerticalScrollBarEnabled(false);
        setVerticalFadingEdgeEnabled(true);
        setFadingEdgeLength(5*inset);
        setOverScrollMode(OVER_SCROLL_NEVER);
        text=new TextView(context);
        text.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);
        int width=getResources().getConfiguration().screenWidthDp;
        boolean compact=split && getResources().getConfiguration().screenHeightDp<470;
        text.setTextSize(compact?17:split?(width>=820?25:19):(width>=380?24:21));
        text.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        text.setLineSpacing(inset*(compact?.9f:1.7f),1.07f);
        text.setBreakStrategy(Layout.BREAK_STRATEGY_SIMPLE);
        text.setHyphenationFrequency(Layout.HYPHENATION_FREQUENCY_NONE);
        setFillViewport(true);
        addView(text);
        scroll=ObjectAnimator.ofInt(this,"scrollY",0,0);
        scroll.setInterpolator(new DecelerateInterpolator());
        gestures=new GestureDetector(context,new GestureDetector.SimpleOnGestureListener() {
            @Override public boolean onDown(MotionEvent event) { return true; }
            @Override public boolean onSingleTapUp(MotionEvent event) {
                Layout layout=text.getLayout();
                int y=(int)event.getY()+getScrollY()-text.getTotalPaddingTop();
                if (lyrics==null || !lyrics.synced() || layout==null || y<0 || y>=layout.getHeight())
                    return false;
                onLine.accept(layout.getLineStart(layout.getLineForVertical(y)));
                manualUntil=0;
                return true;
            }
        });
        gestures.setIsLongpressEnabled(false);
    }
    private void spaceLines(int height) {
        int space=lyrics!=null && lyrics.synced()?Math.max(0,(height-text.getLineHeight())/2):2*inset;
        text.setPadding(inset,space,inset,space);
    }
    @Override protected void onSizeChanged(int w,int h,int oldW,int oldH) {
        super.onSizeChanged(w,h,oldW,oldH);
        spaceLines(h);
        follow=first=true;
    }
    @Override protected void onDetachedFromWindow() {
        scroll.cancel();
        super.onDetachedFromWindow();
    }
    void display(Lyrics value) {
        scroll.cancel();
        lyrics=value;
        selected=-1;
        manualUntil=0;
        follow=touching=false;
        first=true;
        text.setTextColor(value!=null && value.synced()?0xff99aaba:TEXT);
        text.setText(value==null?"":value.text,TextView.BufferType.SPANNABLE);
        spaceLines(getHeight());
        scrollTo(0,0);
    }
    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        int key=event.getKeyCode();
        if (event.getAction()==KeyEvent.ACTION_DOWN &&
                (key==KeyEvent.KEYCODE_DPAD_UP || key==KeyEvent.KEYCODE_DPAD_DOWN)) {
            scroll.cancel();
            manualUntil=SystemClock.uptimeMillis()+4000;
            follow=true;
        }
        return super.dispatchKeyEvent(event);
    }
    @Override public boolean dispatchTouchEvent(MotionEvent event) {
        int action=event.getActionMasked();
        if (action==MotionEvent.ACTION_DOWN) { scroll.cancel(); touching=true; }
        if (action==MotionEvent.ACTION_UP || action==MotionEvent.ACTION_CANCEL) {
            touching=false;
            manualUntil=SystemClock.uptimeMillis()+4000;
            follow=true;
        }
        gestures.onTouchEvent(event);
        return super.dispatchTouchEvent(event);
    }
    void update(int positionMs) {
        if (lyrics==null || !lyrics.synced() || !isShown()) return;
        int line=lyrics.lineAt(positionMs);
        if (line!=selected) {
            selected=line;
            Spannable body=(Spannable)text.getText();
            body.removeSpan(highlight);
            if (line>=0) body.setSpan(highlight,lyrics.begin(line),lyrics.end(line),Spannable.SPAN_EXCLUSIVE_EXCLUSIVE);
            follow=true;
        }
        Layout layout=text.getLayout();
        if (!follow || touching || SystemClock.uptimeMillis()<manualUntil || layout==null ||
                getHeight()<=0 || text.isLayoutRequested()) return;
        follow=false;
        int to=0;
        if (line>=0) {
            int top=layout.getLineTop(layout.getLineForOffset(lyrics.begin(line)));
            int bottom=layout.getLineBottom(layout.getLineForOffset(lyrics.end(line)-1));
            int middle=text.getTotalPaddingTop()+(top+Math.min(top+getHeight(),bottom))/2;
            to=Math.max(0,Math.min(text.getHeight()-getHeight(),middle-getHeight()/2));
        }
        scroll.cancel();
        if (first || Math.abs(to-getScrollY())>getHeight()*2) scrollTo(0,to);
        else if (getScrollY()!=to) {
            scroll.setIntValues(getScrollY(),to);
            scroll.setDuration(340);
            scroll.start();
        }
        first=false;
    }
}
