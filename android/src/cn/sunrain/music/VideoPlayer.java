// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import android.app.*;
import android.content.*;
import android.content.pm.ActivityInfo;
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
    private final AudioManager audio;
    private final AudioAttributes attrs=new AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build();
    private final AudioFocusRequest focus;
    private MediaCache.Source source;
    private MediaPlayer player;
    private final FrameLayout stage;
    private final boolean tv;
    private final FrameLayout overlay;
    private final Activity host;
    private final int originalOrientation;
    private final TextView rotate;
    private boolean orientationChanged,rotationUnavailable;
    private int requestedDirection;
    private final SurfaceView surface;
    private final TextView status,clock;
    private final SeekBar progress;
    private final ImageButton toggle;
    private final VideoSession.Output output=new VideoSession.Output();
    private boolean prepared,dragging,closed,playing;
    private int width,height;
    private int dp(int value) { return Math.round(value*getContext().getResources().getDisplayMetrics().density); }
    private ImageButton action(int icon,int label,Runnable click) {
        ImageButton button=new ImageButton(getContext());
        button.setImageResource(icon);
        button.setBackgroundColor(tv?Skin.PANEL:0);
        button.setColorFilter(Skin.MINT);
        button.setContentDescription(s(label));
        button.setOnClickListener(v -> click.run());
        if (tv) Skin.remoteControl(button);
        return button;
    }
    VideoPlayer(Activity owner,Library api,Library.Item item,Executor worker) {
        super(owner,android.R.style.Theme_Material_NoActionBar_Fullscreen);
        this.api=api;
        this.item=item;
        this.worker=worker;
        tv=TvMode.enabled(owner);
        host=owner;
        originalOrientation=owner.getRequestedOrientation();
        audio=owner.getSystemService(AudioManager.class);
        focus=new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
            .setAudioAttributes(attrs).setWillPauseWhenDucked(true)
            .setOnAudioFocusChangeListener(state -> { if (state<0) dismiss(); },main).build();
        LinearLayout header=new LinearLayout(owner);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setBackgroundColor(tv?Skin.PANEL:0x99000000);
        header.addView(action(R.drawable.back,R.string.close,this::dismiss),dp(54),-1);
        TextView label=new TextView(owner);
        label.setText(item.title+(item.artist.isEmpty()?"":"   ·   "+item.artist));
        label.setTextColor(Skin.TEXT);
        label.setTextSize(17);
        label.setSingleLine(true);
        label.setEllipsize(android.text.TextUtils.TruncateAt.END);
        header.addView(label,new LinearLayout.LayoutParams(0,-2,1));
        rotate=new TextView(owner);
        rotate.setGravity(Gravity.CENTER);
        rotate.setTextColor(Skin.MINT);
        rotate.setSingleLine(true);
        rotate.setAutoSizeTextTypeUniformWithConfiguration(11,15,1,android.util.TypedValue.COMPLEX_UNIT_SP);
        rotate.setOnClickListener(v -> rotateWindow());
        stage=new FrameLayout(owner);
        stage.setBackgroundColor(0xff000000);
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
        controls.setBackgroundColor(tv?Skin.PANEL:0x99000000);
        toggle=action(R.drawable.play,R.string.play,this::toggle);
        controls.addView(toggle,dp(62),-1);
        progress=new SeekBar(owner);
        if (tv) Skin.remoteControl(progress);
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
            @Override public void onStartTrackingTouch(SeekBar bar) {
                dragging=true;
                main.removeCallbacks(hideControls);
            }
            @Override public void onProgressChanged(SeekBar bar,int value,boolean user) {
                clock.setText(time(value)+"  /  "+time(bar.getMax()));
                if (user && !dragging && prepared && player!=null) try { player.seekTo(value); }
                catch(IllegalStateException error) { fail(R.string.video_error); }
            }
            @Override public void onStopTrackingTouch(SeekBar bar) {
                dragging=false;
                showControls();
                if (prepared && player!=null) try { player.seekTo(bar.getProgress()); }
                catch(IllegalStateException error) { fail(R.string.video_error); }
            }
        });
        if (tv) {
            // Keep focusable controls and the established remote path on TVs.
            overlay=null;
            LinearLayout pane=new LinearLayout(owner);
            pane.setOrientation(LinearLayout.VERTICAL);
            pane.setBackgroundColor(0xff000000);
            pane.setFitsSystemWindows(true);
            pane.addView(header,-1,dp(52));
            pane.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
            pane.addView(controls,-1,dp(60));
            setContentView(pane);
        } else {
            header.addView(rotate,dp(88),-1);
            overlay=new FrameLayout(owner);
            overlay.addView(header,new FrameLayout.LayoutParams(-1,dp(52),Gravity.TOP));
            overlay.addView(controls,new FrameLayout.LayoutParams(-1,dp(60),Gravity.BOTTOM));
            stage.addView(overlay,new FrameLayout.LayoutParams(-1,-1));
            stage.setOnClickListener(v -> {
                if (playing && overlay.isShown()) hideControls.run();
                else showControls();
            });
            stage.setOnApplyWindowInsetsListener((v,insets) -> {
                // The controls and the complete image share the safe rectangle.
                // FrameLayout centers its children inside padding, including a
                // notch on only one side in landscape.
                DisplayCutout notch=Build.VERSION.SDK_INT>=28?insets.getDisplayCutout():null;
                if (notch!=null) stage.setPadding(notch.getSafeInsetLeft(),notch.getSafeInsetTop(),
                        notch.getSafeInsetRight(),notch.getSafeInsetBottom());
                else stage.setPadding(0,0,0,0);
                resize();
                return insets;
            });
            Window window=getWindow();
            if (Build.VERSION.SDK_INT>=28) {
                WindowManager.LayoutParams params=window.getAttributes();
                params.layoutInDisplayCutoutMode=Build.VERSION.SDK_INT>=30?
                        WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS:
                        WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
                window.setAttributes(params);
            }
            if (Build.VERSION.SDK_INT>=30) window.setDecorFitsSystemWindows(false);
            setContentView(stage);
        }
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON|WindowManager.LayoutParams.FLAG_SECURE);
    }
    @Override protected void onStart() {
        super.onStart();
        getWindow().setLayout(-1,-1);
        immersive();
    }
    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused) immersive();
    }
    private void immersive() {
        if (tv || closed) return;
        Window window=getWindow();
        if (Build.VERSION.SDK_INT>=30) {
            WindowInsetsController bars=window.getInsetsController();
            if (bars==null) return;
            bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            bars.hide(WindowInsets.Type.systemBars());
        } else {
            window.getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY|
                    View.SYSTEM_UI_FLAG_LAYOUT_STABLE|View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|
                    View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|
                    View.SYSTEM_UI_FLAG_FULLSCREEN);
        }
    }
    private final Runnable hideControls=this::hideOverlay;
    private void hideOverlay() {
        main.removeCallbacks(hideControls);
        if (overlay!=null && !closed && playing && !dragging) {
            overlay.setVisibility(View.INVISIBLE);
            immersive();
        }
    }
    private void showControls() {
        if (overlay==null || closed) return;
        main.removeCallbacks(hideControls);
        overlay.setVisibility(View.VISIBLE);
        android.view.accessibility.AccessibilityManager access=getContext().getSystemService(
                android.view.accessibility.AccessibilityManager.class);
        if (playing && !dragging && (access==null || !access.isTouchExplorationEnabled()))
            main.postDelayed(hideControls,3200);
    }
    private static String time(int ms) {
        return String.format(java.util.Locale.ROOT,"%d:%02d",ms/60000,ms/1000%60);
    }
    void onConfigurationChanged() {
        if (closed) return;
        immersive();
        stage.requestApplyInsets();
        stage.requestLayout();
        stage.post(this::resize);
    }
    private boolean rotationAllowed() {
        return !tv && !rotationUnavailable && !host.isFinishing() && !host.isDestroyed() &&
                !host.isInMultiWindowMode() && !host.isInPictureInPictureMode();
    }
    private boolean landscape() { return stage.getWidth()>stage.getHeight(); }
    private void updateRotateButton() {
        if (tv || closed) return;
        rotate.setVisibility(rotationAllowed()?View.VISIBLE:View.GONE);
        rotate.setText(s(landscape()?R.string.mv_portrait:R.string.mv_landscape));
    }
    private void rotateWindow() {
        if (closed || !rotationAllowed()) return;
        showControls();
        main.removeCallbacks(verifyRotation);
        requestedDirection=landscape()?ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT:
                ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE;
        try {
            host.setRequestedOrientation(requestedDirection);
            orientationChanged=true;
            // A large display may silently ignore an orientation request. Keep
            // playing at the measured size and release the ignored request.
            main.postDelayed(verifyRotation,1800);
        } catch (RuntimeException unsupported) {
            rotationUnavailable=true;
            restoreOrientation();
            updateRotateButton();
        }
    }
    private final Runnable verifyRotation=() -> {
        if (closed || !orientationChanged) return;
        if (landscape()!=(requestedDirection==ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE)) {
            rotationUnavailable=true;
            restoreOrientation();
        }
        updateRotateButton();
    };
    private void restoreOrientation() {
        if (!orientationChanged) return;
        orientationChanged=false;
        if (host.isDestroyed()) return;
        try { host.setRequestedOrientation(originalOrientation); }
        catch (RuntimeException ignored) { /* Orientation is controlled by the display. */ }
    }
    private void resize() {
        if (closed) return;
        updateRotateButton();
        int[] size=VideoSession.frame(width,height,
                stage.getWidth()-stage.getPaddingLeft()-stage.getPaddingRight(),
                stage.getHeight()-stage.getPaddingTop()-stage.getPaddingBottom());
        int w=size[0],h=size[1];
        if (w==0 || h==0) return;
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
        output.toggle();
        try { syncPlayback(); }
        catch (IllegalStateException error) { fail(R.string.video_error); }
    }
    private void syncPlayback() {
        boolean next=output.shouldPlay(prepared);
        if (next==playing) return;
        if (next) player.start();
        else player.pause();
        playing=next;
        toggle.setImageResource(playing?R.drawable.pause:R.drawable.play);
        toggle.setContentDescription(s(playing?R.string.pause:R.string.play));
        showControls();
    }
    private final Runnable poll=new Runnable() {
        @Override public void run() {
            if (closed) return;
            if (!api.nativeAccess()) { fail(R.string.expired); return; }
            try { if (prepared && !dragging) progress.setProgress(player.getCurrentPosition()); }
            catch (IllegalStateException error) { fail(R.string.video_error); return; }
            main.postDelayed(this,500);
        }
    };
    private final Runnable timeout=() -> fail(R.string.video_error);
    @Override public void surfaceCreated(SurfaceHolder holder) {
        if (closed) return;
        output.attach();
        if (player!=null) {
            // Rotation may replace only the output surface. Keep the existing
            // decoder, source and seek position, even if prepareAsync is pending.
            try {
                player.setDisplay(holder);
                resize();
                syncPlayback();
                if (prepared && !playing && !dragging)
                    player.seekTo(player.getCurrentPosition(),MediaPlayer.SEEK_CLOSEST);
            } catch (RuntimeException e) { fail(R.string.video_error); }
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
                prepared=true;
                resize();
                status.setVisibility(View.GONE);
                toggle.setEnabled(true);
                if (tv) toggle.requestFocus();
                progress.setMax(Math.max(1,p.getDuration()));
                progress.setEnabled(p.getDuration()>0);
                try { syncPlayback(); }
                catch (IllegalStateException e) { fail(R.string.video_error); }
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
    @Override public void surfaceDestroyed(SurfaceHolder h) {
        if (closed || player==null) return;
        output.detach();
        try {
            syncPlayback();
            player.setDisplay(null);
        } catch (RuntimeException e) { fail(R.string.video_error); }
        // MainActivity.onPause, back, focus loss and completion still dismiss.
    }
    @Override public void dismiss() {
        if (closed) return;
        closed=true;
        main.removeCallbacksAndMessages(null);
        audio.abandonAudioFocusRequest(focus);
        if (source!=null) source.close();
        if (player!=null) {
            MediaPlayer detached=player;
            player=null;
            MediaCache.retire(detached,prepared);
        }
        try { super.dismiss(); }
        finally { restoreOrientation(); }
    }
}
