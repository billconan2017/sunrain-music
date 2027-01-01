// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import android.app.*;
import android.content.*;
import android.media.*;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.util.concurrent.Executor;
import static cn.sunrain.music.Words.s;

/** Foreground only. No video URLs, queue entries or playback handles leave this dialog. */
final class VideoPlayer extends Dialog implements SurfaceHolder.Callback {
    private final Library api;
    private final Library.Item item;
    private final Executor worker;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ParkingGuard guard=new ParkingGuard();
    private final AudioManager audio;
    private final AudioAttributes attrs=new AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build();
    private final AudioFocusRequest focus;
    private MediaCache.Source source;
    private MediaPlayer player;
    private final FrameLayout stage;
    private final SurfaceView surface;
    private final TextView status,clock;
    private final SeekBar progress;
    private final ImageButton toggle;
    private boolean prepared,dragging,closed;
    private int width,height;
    private int dp(int value) { return Math.round(value*getContext().getResources().getDisplayMetrics().density); }
    private ImageButton action(int icon,int label,Runnable click) {
        ImageButton button=new ImageButton(getContext());
        button.setImageResource(icon);
        button.setBackgroundColor(Skin.PANEL);
        button.setColorFilter(Skin.MINT);
        button.setContentDescription(s(label));
        button.setOnClickListener(v -> click.run());
        if (TvMode.enabled(getContext())) Skin.remoteControl(button);
        return button;
    }
    VideoPlayer(Activity owner,Library api,Library.Item item,Executor worker) {
        super(owner,android.R.style.Theme_Material_NoActionBar_Fullscreen);
        this.api=api;
        this.item=item;
        this.worker=worker;
        audio=owner.getSystemService(AudioManager.class);
        focus=new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
            .setAudioAttributes(attrs).setWillPauseWhenDucked(true)
            .setOnAudioFocusChangeListener(state -> { if (state<0) dismiss(); },main).build();
        LinearLayout pane=new LinearLayout(owner);
        pane.setOrientation(LinearLayout.VERTICAL);
        pane.setBackgroundColor(0xff000000);
        pane.setFitsSystemWindows(true);
        LinearLayout header=new LinearLayout(owner);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setBackgroundColor(Skin.PANEL);
        pane.addView(header,-1,dp(52));
        header.addView(action(R.drawable.back,R.string.close,this::dismiss),dp(54),-1);
        TextView label=new TextView(owner);
        label.setText(item.title+(item.artist.isEmpty()?"":"   ·   "+item.artist));
        label.setTextColor(Skin.TEXT);
        label.setTextSize(17);
        label.setSingleLine(true);
        label.setEllipsize(android.text.TextUtils.TruncateAt.END);
        header.addView(label,new LinearLayout.LayoutParams(0,-2,1));
        stage=new FrameLayout(owner);
        pane.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        surface=new SurfaceView(owner);
        stage.addView(surface,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
        surface.getHolder().addCallback(this);
        stage.addOnLayoutChangeListener((v,l,t,r,b,oldL,oldT,oldR,oldB) -> resize());
        status=new TextView(owner);
        status.setText(s(R.string.buffering));
        status.setGravity(Gravity.CENTER);
        status.setTextColor(Skin.TEXT);
        stage.addView(status);
        LinearLayout controls=new LinearLayout(owner);
        controls.setGravity(Gravity.CENTER_VERTICAL);
        controls.setBackgroundColor(Skin.PANEL);
        pane.addView(controls,-1,dp(60));
        toggle=action(R.drawable.play,R.string.play,this::toggle);
        controls.addView(toggle,dp(62),-1);
        progress=new SeekBar(owner);
        if (TvMode.enabled(owner)) Skin.remoteControl(progress);
        progress.setContentDescription(s(R.string.position));
        controls.addView(progress,new LinearLayout.LayoutParams(0,-2,1));
        clock=new TextView(owner);
        clock.setTextColor(Skin.TEXT);
        clock.setTextSize(13);
        clock.setFontFeatureSettings("tnum");
        clock.setPadding(0,0,dp(16),0);
        controls.addView(clock,-2,-2);
        toggle.setEnabled(false);
        progress.setEnabled(false);
        progress.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onStartTrackingTouch(SeekBar bar) { dragging=true; }
            @Override public void onProgressChanged(SeekBar bar,int value,boolean user) {
                clock.setText(time(value)+"  /  "+time(bar.getMax()));
                if (user && !dragging && prepared && player!=null) try { player.seekTo(value); }
                catch(IllegalStateException error) { fail(R.string.video_error); }
            }
            @Override public void onStopTrackingTouch(SeekBar bar) {
                dragging=false;
                if (prepared && player!=null) try { player.seekTo(bar.getProgress()); }
                catch(IllegalStateException error) { fail(R.string.video_error); }
            }
        });
        setContentView(pane);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON|WindowManager.LayoutParams.FLAG_SECURE);
    }
    private static String time(int ms) {
        return String.format(java.util.Locale.ROOT,"%d:%02d",ms/60000,ms/1000%60);
    }
    private void resize() {
        if (width<1 || height<1 || stage.getWidth()==0 || stage.getHeight()==0) return;
        float scale=Math.min((float)stage.getWidth()/width,(float)stage.getHeight()/height);
        int w=Math.round(width*scale),h=Math.round(height*scale);
        if (surface.getLayoutParams().width!=w || surface.getLayoutParams().height!=h)
            surface.setLayoutParams(new FrameLayout.LayoutParams(w,h,Gravity.CENTER));
    }
    private void fail(int message) {
        if (closed) return;
        Toast.makeText(getContext(),s(message),Toast.LENGTH_LONG).show();
        dismiss();
    }
    private void toggle() {
        if (closed || !prepared || player==null) return;
        if (!guard.permitted()) { fail(R.string.video_restricted); return; }
        try {
            if (player.isPlaying()) player.pause();
            else player.start();
            toggle.setImageResource(player.isPlaying()?R.drawable.pause:R.drawable.play);
            toggle.setContentDescription(s(player.isPlaying()?R.string.pause:R.string.play));
        } catch (IllegalStateException error) { fail(R.string.video_error); }
    }
    private final Runnable poll=new Runnable() {
        @Override public void run() {
            if (closed) return;
            if (!guard.permitted()) { fail(R.string.video_restricted); return; }
            if (!api.nativeAccess()) { fail(R.string.expired); return; }
            try { if (prepared && !dragging) progress.setProgress(player.getCurrentPosition()); }
            catch (IllegalStateException error) { fail(R.string.video_error); return; }
            main.postDelayed(this,500);
        }
    };
    private final Runnable timeout=() -> fail(R.string.video_error);
    @Override public void surfaceCreated(SurfaceHolder holder) {
        if (closed || player!=null) return;
        if (!guard.allow(getContext(),() -> main.post(() -> fail(R.string.video_restricted)))) {
            fail(R.string.video_restricted);
            return;
        }
        if (audio.requestAudioFocus(focus)!=AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            fail(R.string.focus_loss);
            return;
        }
        main.post(poll);
        main.postDelayed(timeout,30000);
        try {
            MediaPlayer p=player=new MediaPlayer();
            p.setAudioAttributes(attrs);
            p.setDisplay(holder);
            p.setOnVideoSizeChangedListener((m,w,h) -> { width=w; height=h; resize(); });
            p.setOnErrorListener((m,what,extra) -> {
                fail(api.nativeAccess()?R.string.video_error:R.string.expired);
                return true;
            });
            p.setOnCompletionListener(m -> dismiss());
            p.setOnInfoListener((m,info,extra) -> {
                if (closed || m!=player || !prepared) return false;
                if (info==MediaPlayer.MEDIA_INFO_BUFFERING_START) status.setVisibility(View.VISIBLE);
                else if (info==MediaPlayer.MEDIA_INFO_BUFFERING_END) status.setVisibility(View.GONE);
                return false;
            });
            p.setOnPreparedListener(m -> {
                if (closed || m!=player) return;
                main.removeCallbacks(timeout);
                width=p.getVideoWidth();
                height=p.getVideoHeight();
                resize();
                prepared=true;
                status.setVisibility(View.GONE);
                toggle.setEnabled(true);
                if (TvMode.enabled(getContext())) toggle.requestFocus();
                progress.setMax(Math.max(1,p.getDuration()));
                progress.setEnabled(p.getDuration()>0);
                toggle();
            });
            MediaCache.Source stream=source=MediaCache.get(getContext()).open(api,item);
            worker.execute(() -> {
                try {
                    stream.getSize();
                    main.post(() -> {
                        if (closed || player!=p) return;
                        try { p.setDataSource(stream); p.prepareAsync(); }
                        catch (RuntimeException e) { fail(R.string.video_error); }
                    });
                } catch (Exception e) {
                    main.post(() -> fail(api.nativeAccess()?R.string.video_error:R.string.expired));
                }
            });
        } catch (Exception e) { fail(api.nativeAccess()?R.string.video_error:R.string.expired); }
    }
    @Override public void surfaceChanged(SurfaceHolder h,int format,int w,int height) {}
    @Override public void surfaceDestroyed(SurfaceHolder h) { if (!closed) dismiss(); }
    @Override public void dismiss() {
        if (closed) return;
        closed=true;
        main.removeCallbacksAndMessages(null);
        guard.close();
        audio.abandonAudioFocusRequest(focus);
        if (source!=null) source.close();
        if (player!=null) {
            MediaPlayer detached=player;
            player=null;
            MediaCache.retire(detached,prepared);
        }
        super.dismiss();
    }
}
