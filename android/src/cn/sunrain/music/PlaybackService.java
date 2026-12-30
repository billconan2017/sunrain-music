package cn.sunrain.music;

import android.app.*;
import android.content.*;
import android.graphics.Bitmap;
import android.media.*;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.*;
import java.util.*;
import java.util.concurrent.*;
import static cn.sunrain.music.Library.Item;
import static cn.sunrain.music.Words.s;

/** One player and one media session, shared between the foreground activity and notification. */
public final class PlaybackService extends Service {
    private static final String CHANNEL = "music";
    private static final int ID = 1;
    final class Local extends Binder { PlaybackService get() { return PlaybackService.this; } }
    @Override public IBinder onBind(Intent intent) { return new Local(); }

    Library library;
    Runnable onChange;
    Item current;
    Bitmap artwork;
    private int errorId;
    String error() { return errorId==0?"":s(errorId); }
    boolean playing, buffering, repeat, converted;
    private boolean resumeAfterFocus, ready, foreground, wantPlay;
    private int index;
    private volatile int revision;
    private List<Item> queue = Collections.emptyList();
    private MediaPlayer player;
    private MediaSession session;
    private AudioManager audio;
    private AudioFocusRequest focus;
    private final AudioAttributes attrs = new AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService images = Executors.newFixedThreadPool(2);
    private final BroadcastReceiver unplugged = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent intent) { pause(); }
    };
    @Override public void onCreate() {
        super.onCreate();
        Words.load(this);
        refreshLanguage();
        audio = getSystemService(AudioManager.class);
        focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                .setAudioAttributes(attrs).setWillPauseWhenDucked(true)
                .setOnAudioFocusChangeListener(change -> {
                    if (change == AudioManager.AUDIOFOCUS_GAIN) {
                        if (resumeAfterFocus) resume();
                    } else if (change == AudioManager.AUDIOFOCUS_LOSS) pause();
                    else if (playing || wantPlay) {
                        wantPlay = false;
                        resumeAfterFocus = true;
                        if (playing && player != null) player.pause();
                        playing = false;
                        publish();
                    }
                },main).build();
        session = new MediaSession(this,"Sunrain");
        session.setSessionActivity(openApp());
        session.setCallback(new MediaSession.Callback() {
            @Override public void onPlay() { resume(); }
            @Override public void onPause() { pause(); }
            @Override public void onStop() { end(); }
            @Override public void onSkipToNext() { skip(1); }
            @Override public void onSkipToPrevious() { skip(-1); }
            @Override public void onSeekTo(long position) { seek((int) position); }
        },main);
        IntentFilter filter = new IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY);
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(unplugged,filter,Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(unplugged,filter);
    }
    void refreshLanguage() {
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(CHANNEL,s(R.string.channel),NotificationManager.IMPORTANCE_LOW));
        if (current!=null) { metadata(); publish(); }
    }
    private PendingIntent openApp() {
        return PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP),
                PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
    }
    private Notification.Action command(int icon, String label, String action) {
        PendingIntent pi = PendingIntent.getService(this,0,new Intent(this,PlaybackService.class)
                .setAction(action), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Action.Builder(android.graphics.drawable.Icon.createWithResource(this,icon),label,pi).build();
    }
    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if (action != null) {
            if (current == null) stopSelf(startId);
            else switch (action) {
                case "next": skip(1); break;
                case "prev": skip(-1); break;
                case "toggle": toggle(); break;
                case "stop": end(); break;
            }
        }
        return START_NOT_STICKY;
    }
    private Notification notification() {
        return new Notification.Builder(this,CHANNEL)
                .setSmallIcon(R.drawable.note).setLargeIcon(artwork).setContentIntent(openApp())
                .setContentTitle(Words.title(current)).setContentText(errorId==0 ? Words.artist(current) : error())
                .setOnlyAlertOnce(true).setOngoing(playing||buffering).setCategory(Notification.CATEGORY_TRANSPORT)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setColor(Skin.MINT)
                .addAction(command(R.drawable.prev,s(R.string.previous),"prev"))
                .addAction(command(wantPlay ? R.drawable.pause:R.drawable.play,wantPlay?s(R.string.pause):s(R.string.play),"toggle"))
                .addAction(command(R.drawable.next,s(R.string.next),"next"))
                .addAction(command(R.drawable.stop,s(R.string.stop),"stop"))
                .setStyle(new Notification.MediaStyle().setMediaSession(session.getSessionToken())
                        .setShowActionsInCompactView(0,1,2)).build();
    }
    private void metadata() {
        MediaMetadata.Builder info = new MediaMetadata.Builder()
                .putString(MediaMetadata.METADATA_KEY_TITLE,Words.title(current))
                .putString(MediaMetadata.METADATA_KEY_ARTIST,Words.artist(current))
                .putString(MediaMetadata.METADATA_KEY_ALBUM,current.album)
                .putLong(MediaMetadata.METADATA_KEY_DURATION,duration());
        if (artwork!=null) info.putBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART,artwork);
        session.setMetadata(info.build());
    }
    private void publish() {
        if (current == null) return;
        int state = errorId!=0?PlaybackState.STATE_ERROR:
                buffering ? PlaybackState.STATE_BUFFERING : playing ? PlaybackState.STATE_PLAYING : PlaybackState.STATE_PAUSED;
        long actions = PlaybackState.ACTION_PLAY|PlaybackState.ACTION_PAUSE|PlaybackState.ACTION_PLAY_PAUSE
                |PlaybackState.ACTION_STOP|PlaybackState.ACTION_SKIP_TO_NEXT|PlaybackState.ACTION_SKIP_TO_PREVIOUS;
        if (ready && !converted) actions |= PlaybackState.ACTION_SEEK_TO;
        PlaybackState.Builder status = new PlaybackState.Builder().setActions(actions)
                .setState(state,position(),playing ? 1f : 0f);
        if (errorId!=0) status.setErrorMessage(error());
        session.setPlaybackState(status.build());
        if (!foreground) {
            startForeground(ID,notification());
            foreground = true;
        } else getSystemService(NotificationManager.class).notify(ID,notification());
        if (onChange != null) onChange.run();
    }
    void play(List<Item> items, int start) {
        if (library == null || start < 0 || start >= items.size()) return;
        queue = new ArrayList<>(items);
        index = start;
        select();
    }
    void skip(int step) {
        if (queue.isEmpty()) return;
        index = (index + step + queue.size()) % queue.size();
        select();
    }
    String number() { return (index+1)+" / "+queue.size(); }
    List<Item> tracks() { return Collections.unmodifiableList(queue); }
    int index() { return index; }
    void go(int position) {
        if (position<0 || position>=queue.size()) return;
        index=position;
        select();
    }
    private void select() {
        current = queue.get(index);
        artwork = null;
        int ticket = ++revision;
        Item item = current;
        Library api = library;
        session.setActive(true);
        images.execute(() -> {
            if (ticket != revision) return;
            try {
                Bitmap image = api.cover(item,512);
                if (image != null) main.post(() -> {
                    if (ticket == revision) { artwork = image; metadata(); publish(); }
                });
            } catch (Exception ignored) {}
        });
        wantPlay = true;
        resumeAfterFocus = false;
        prepare(false);
    }
    private void prepare(boolean mp3) {
        releasePlayer();
        errorId = 0;
        converted = mp3;
        buffering = true;
        metadata();
        publish();
        MediaPlayer p = new MediaPlayer();
        player = p;
        try {
            p.setAudioAttributes(attrs);
            p.setWakeMode(this,PowerManager.PARTIAL_WAKE_LOCK);
            p.setOnPreparedListener(m -> {
                if (m != player) return;
                ready = true;
                buffering = false;
                metadata();
                if (wantPlay) resume(); else publish();
            });
            p.setOnCompletionListener(m -> {
                if (m != player) return;
                playing = false;
                if (repeat) select();
                else if (index+1<queue.size()) skip(1);
                else {
                    releasePlayer();
                    pause();
                }
            });
            p.setOnErrorListener((m,what,extra) -> {
                if (m == player) failed();
                return true;
            });
            p.setOnSeekCompleteListener(m -> { if (m==player) publish(); });
            p.setDataSource(this,android.net.Uri.parse(library.stream(current,mp3)),
                    Collections.singletonMap("android-allow-cross-domain-redirect","0"));
            p.prepareAsync();
        } catch (Exception e) { failed(); }
    }
    private void failed() {
        if (!converted && !ready) { prepare(true); return; }
        releasePlayer();
        errorId = R.string.failed_playback;
        pause();
    }
    void toggle() { if (wantPlay) pause(); else resume(); }
    private void resume() {
        if (current == null) return;
        resumeAfterFocus = false;
        wantPlay = true;
        if (player == null) { select(); return; }
        if (!ready || playing) { publish(); return; }
        if (audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            errorId = R.string.focus_loss;
            wantPlay = false;
        } else {
            try { player.start(); playing = true; errorId = 0; }
            catch (IllegalStateException e) { failed(); return; }
        }
        publish();
    }
    private void pause() {
        wantPlay = resumeAfterFocus = false;
        if (playing && player != null) {
            try { player.pause(); } catch (IllegalStateException ignored) {}
        }
        playing = false;
        audio.abandonAudioFocusRequest(focus);
        publish();
    }
    boolean requested() { return wantPlay; }
    boolean seekable() { return ready && !converted; }
    void seek(int ms) {
        if (seekable()) player.seekTo(Math.max(0,ms),MediaPlayer.SEEK_CLOSEST_SYNC);
    }
    int position() {
        if (ready) try { return Math.max(0,player.getCurrentPosition()); }
        catch (IllegalStateException ignored) {}
        return 0;
    }
    int duration() {
        if (ready) try {
            int duration = player.getDuration();
            if (duration>0) return duration;
        } catch (IllegalStateException ignored) {}
        return current == null ? 0 : current.duration * 1000;
    }
    private void releasePlayer() {
        ready = playing = buffering = false;
        if (player != null) {
            MediaPlayer old = player;
            player = null;
            old.release();
        }
    }
    void end() {
        revision++;
        releasePlayer();
        wantPlay = resumeAfterFocus = false;
        audio.abandonAudioFocusRequest(focus);
        session.setActive(false);
        session.setMetadata(null);
        queue = Collections.emptyList();
        current = null;
        artwork = null;
        stopForeground(STOP_FOREGROUND_REMOVE);
        foreground = false;
        stopSelf();
        if (onChange != null) onChange.run();
    }
    @Override public void onDestroy() {
        onChange = null;
        end();
        unregisterReceiver(unplugged);
        session.release();
        images.shutdownNow();
        super.onDestroy();
    }
}
