// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import android.content.Context;
import android.os.SystemClock;
import android.text.Layout;
import android.text.Spannable;
import android.text.style.ForegroundColorSpan;
import android.view.Gravity;
import android.view.MotionEvent;
import android.widget.ScrollView;
import android.widget.TextView;
import static cn.sunrain.music.Skin.*;
import static cn.sunrain.music.Words.s;

/** Preserve manual scrolling until the listener releases the lyrics and waits a few seconds. */
final class LyricPane extends ScrollView {
    private final TextView text;
    private final ForegroundColorSpan highlight = new ForegroundColorSpan(MINT);
    private Lyrics lyrics;
    private int selected=-1;
    private boolean follow, touching;
    private long manualUntil;

    LyricPane(Context context, boolean wide) {
        super(context);
        int padding=Math.round(12*getResources().getDisplayMetrics().density);
        setBackground(surface(0x80143444,0x3a214858,padding*2,0x1859baa8));
        setVerticalScrollBarEnabled(false);
        text=new TextView(context);
        text.setGravity(Gravity.CENTER);
        text.setTextSize(wide?21:18);
        text.setLineSpacing(padding,1.15f);
        text.setPadding(padding,2*padding,padding,2*padding);
        setFillViewport(true);
        addView(text);
    }
    void display(Lyrics value, boolean failed) {
        display(value,failed,false);
    }
    void display(Lyrics value, boolean failed, boolean hidden) {
        lyrics=value;
        selected=-1;
        manualUntil=0;
        follow=false;
        touching=false;
        text.setTextColor(value!=null && value.synced()?DIM:TEXT);
        String body = hidden?s(R.string.lyrics_hidden):failed?s(R.string.failed_lyrics):value==null?s(R.string.loading_lyrics):
                value.text.isEmpty()?s(R.string.no_lyrics):value.text;
        text.setText(body, TextView.BufferType.SPANNABLE);
        scrollTo(0,0);
    }
    @Override public boolean dispatchTouchEvent(MotionEvent event) {
        int action=event.getActionMasked();
        if (action==MotionEvent.ACTION_DOWN) touching=true;
        if (action==MotionEvent.ACTION_UP || action==MotionEvent.ACTION_CANCEL) {
            touching=false;
            manualUntil=SystemClock.uptimeMillis()+4000;
            follow=true;
        }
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
        if (line<0) { smoothScrollTo(0,0); return; }
        int row=layout.getLineForOffset(lyrics.begin(line));
        int middle=text.getTotalPaddingTop()+(layout.getLineTop(row)+layout.getLineBottom(row))/2;
        smoothScrollTo(0,Math.max(0,middle-getHeight()/2));
    }
}
