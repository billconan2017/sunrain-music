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
    CarBrowserService browser;
    void setLibrary(Library value) {
        if (value==library) return;
        library=value;
        if (browser!=null) browser.refresh();
    }
    MediaSession.Token token() { return session.getSessionToken(); }
    Runnable onChange;
    Item current;
    Bitmap artwork;
    private int errorId;
    private long streamAuth;
    boolean loginRequired() {
        return current!=null && library!=null && errorId==R.string.expired && streamAuth==library.authRevision();
    }
    String error() { return errorId==0?"":s(errorId); }
    boolean playing, buffering, repeat, converted;
    private boolean resumeAfterFocus, ready, foreground, wantPlay;
    private int index;
    private int attempts, resumePoint;
    private boolean waitingToSeek;
    private long stableSince;
    private volatile int revision;
    private List<Item> queue = Collections.emptyList();
    private MediaPlayer player;
    private MediaCache.Source source;
    private boolean direct;
    private final ExecutorService opening=Executors.newSingleThreadExecutor();
    private MediaSession session;
    private AudioManager audio;
    private AudioFocusRequest focus;
    private final AudioAttributes attrs = new AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService images = Executors.newFixedThreadPool(2);
    private final ExecutorService bookmarks = Executors.newSingleThreadExecutor();
    // Serialize actual starts in playback order. A slow server must not block a
    // skip, playback startup, cover loads or local resume-point persistence.
    private final ExecutorService history = Executors.newSingleThreadExecutor();
    private boolean reportedStart;
    private long savedAt;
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
                        if (playing && player != null) {
                            try { player.pause(); } catch (IllegalStateException ignored) {}
                        }
                        cancelRecovery();
                        playing = false;
                        publish();
                    }
                },main).build();
        session = new MediaSession(this,"Xibao Music");
        session.setFlags(MediaSession.FLAG_HANDLES_MEDIA_BUTTONS | MediaSession.FLAG_HANDLES_TRANSPORT_CONTROLS);
        session.setSessionActivity(openApp());
        session.setCallback(new MediaSession.Callback() {
            @Override public void onPlay() { resume(); }
            @Override public void onPause() { pause(); }
            @Override public void onStop() { end(); }
            @Override public void onSkipToNext() { skip(1); }
            @Override public void onSkipToPrevious() { skip(-1); }
            @Override public void onSeekTo(long position) { seek((int)Math.min(Integer.MAX_VALUE,position)); }
            @Override public void onFastForward() { seek(position()+15000); }
            @Override public void onRewind() { seek(position()-15000); }
            @Override public void onPlayFromMediaId(String mediaId, Bundle extras) {
                if (browser!=null) browser.play(mediaId);
            }
        },main);
        idle();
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
    @Override public void onTaskRemoved(Intent rootIntent) {
        if (TvMode.enabled(this)) end();
        super.onTaskRemoved(rootIntent);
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
    private void idle() {
        session.setPlaybackState(new PlaybackState.Builder().setActions(PlaybackState.ACTION_PLAY_FROM_MEDIA_ID)
                .setState(PlaybackState.STATE_NONE,0,0).build());
    }
    private void metadata() {
        MediaMetadata.Builder info = new MediaMetadata.Builder()
                .putString(MediaMetadata.METADATA_KEY_TITLE,Words.title(current))
                .putString(MediaMetadata.METADATA_KEY_ARTIST,Words.artist(current))
                .putString(MediaMetadata.METADATA_KEY_ALBUM,current.album)
                .putString(MediaMetadata.METADATA_KEY_ALBUM_ARTIST,current.albumArtist)
                .putString(MediaMetadata.METADATA_KEY_COMPOSER,current.composer)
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
        actions |= PlaybackState.ACTION_PLAY_FROM_MEDIA_ID;
        if (seekable()) actions |= PlaybackState.ACTION_SEEK_TO | PlaybackState.ACTION_FAST_FORWARD | PlaybackState.ACTION_REWIND;
        PlaybackState.Builder status = new PlaybackState.Builder().setActions(actions)
                .setState(state,position(),playing ? 1f : 0f);
        if (errorId!=0) status.setErrorMessage(error());
        session.setPlaybackState(status.build());
        if (!foreground) {
            try { startForeground(ID,notification()); }
            catch (IllegalStateException | SecurityException denied) { end(); return; }
            foreground = true;
        } else getSystemService(NotificationManager.class).notify(ID,notification());
        if (onChange != null) onChange.run();
    }
    void play(List<Item> items, int start) {
        if (library == null || start < 0 || start >= items.size()) return;
        queue = Collections.unmodifiableList(new ArrayList<>(items));
        index = start;
        select();
    }
    void skip(int step) {
        if (queue.isEmpty()) return;
        index = (index + step + queue.size()) % queue.size();
        select();
    }
    String number() { return (index+1)+" / "+queue.size(); }
    List<Item> tracks() { return queue; }
    int index() { return index; }
    void go(int position) {
        if (position<0 || position>=queue.size()) return;
        index=position;
        select();
    }
    void continueFrom(Item song,int ms) {
        if (library==null || current!=null) return;
        queue=Collections.singletonList(song);
        index=0;
        select(ms);
    }
    private void select() { select(0); }
    private void select(int at) {
        current = queue.get(index);
        reportedStart=false;
        direct=false;
        attempts=0;
        resumePoint=at;
        savedAt=0;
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
        streamAuth=library.authRevision();
        converted = mp3;
        buffering = true;
        metadata();
        publish();
        if (current==null) return;
        MediaPlayer p = new MediaPlayer();
        player = p;
        try {
            p.setAudioAttributes(attrs);
            p.setWakeMode(this,PowerManager.PARTIAL_WAKE_LOCK);
            p.setOnPreparedListener(m -> {
                if (m != player) return;
                ready = true;
                if (!mp3 && resumePoint>0) {
                    waitingToSeek=true;
                    try { m.seekTo(resumePoint,MediaPlayer.SEEK_CLOSEST_SYNC); }
                    catch (IllegalStateException e) { failed(); }
                    return;
                }
                main.removeCallbacks(timeout);
                buffering = false;
                metadata();
                if (wantPlay) resume(); else publish();
            });
            p.setOnCompletionListener(m -> {
                if (m != player) return;
                playing = false;
                if (!wantPlay) { releasePlayer(); pause(); }
                else if (repeat) select();
                else if (index+1<queue.size()) skip(1);
                else {
                    releasePlayer();
                    resumePoint=0;
                    remember(null);
                    pause();
                }
            });
            p.setOnErrorListener((m,what,extra) -> {
                if (m == player) {
                    if (extra==MediaPlayer.MEDIA_ERROR_IO || extra==MediaPlayer.MEDIA_ERROR_TIMED_OUT ||
                            what==MediaPlayer.MEDIA_ERROR_SERVER_DIED) networkFailure();
                    else failed();
                }
                return true;
            });
            p.setOnSeekCompleteListener(m -> {
                if (m!=player) return;
                main.removeCallbacks(timeout);
                resumePoint=position();
                if (waitingToSeek) {
                    waitingToSeek=buffering=false;
                    metadata();
                    if (wantPlay) { resume(); return; }
                }
                publish();
            });
            p.setOnInfoListener((m,info,extra) -> {
                if (m!=player || !ready || waitingToSeek) return false;
                if (info==MediaPlayer.MEDIA_INFO_BUFFERING_START && playing) armTimeout();
                else if (info==MediaPlayer.MEDIA_INFO_BUFFERING_END) main.removeCallbacks(timeout);
                return false;
            });
            MediaCache disk=MediaCache.get(this);
            // Keep the renewable range transport even when disk caching is off.
            if (!mp3 && !direct && (disk.audio.limit()>0 || library.deviceToken()!=null)) {
                MediaCache.Source stream=disk.open(library,current);
                source=stream;
                armTimeout();
                opening.execute(() -> {
                    try {
                        stream.getSize();
                        main.post(() -> {
                            if (p!=player) return;
                            try {
                                p.setDataSource(stream);
                                p.prepareAsync();
                                armTimeout();
                            } catch (RuntimeException ex) { fallback(); }
                        });
                    } catch (Exception ex) {
                        main.post(() -> {
                            if (p!=player) return;
                            if (Library.expired(ex)) expiredStream();
                            else if (library.deviceToken()!=null && (ex instanceof java.io.IOException) &&
                                    (!(ex instanceof Library.Error) || ((Library.Error)ex).code>=500))
                                retryNetwork();
                            else fallback();
                        });
                    }
                });
                return;
            }
            p.setDataSource(this,android.net.Uri.parse(library.stream(current,mp3)),
                    Collections.singletonMap("android-allow-cross-domain-redirect","0"));
            p.prepareAsync();
            armTimeout();
        } catch (java.io.IOException e) { networkFailure(); }
        catch (RuntimeException e) { failed(); }
    }
    // MediaPlayer can stop exposing position after an I/O error. Keep a main-thread
    // checkpoint while playing. Do not restart a transcoded track from the beginning.
    private final Runnable checkpoint = new Runnable() {
        @Override public void run() {
            if (!playing || !ready) return;
            resumePoint=position();
            if (savedAt==0 || SystemClock.elapsedRealtime()-savedAt>=15000) savePosition();
            if (SystemClock.elapsedRealtime()-stableSince>=30000) attempts=0;
            main.postDelayed(this,1000);
        }
    };
    private final Runnable reconnect = () -> {
        if (wantPlay && current!=null && player==null) prepare(converted);
    };
    private final Runnable timeout = () -> {
        if (wantPlay && player!=null) networkFailure();
    };
    private void armTimeout() {
        main.removeCallbacks(timeout);
        main.postDelayed(timeout,20000);
    }
    boolean recovering() { return buffering && attempts>0; }
    private void cancelRecovery() {
        main.removeCallbacks(reconnect);
        main.removeCallbacks(timeout);
        main.removeCallbacks(checkpoint);
        buffering=false;
    }
    private void expiredStream() {
        if (library!=null && streamAuth!=library.authRevision() && wantPlay) {
            prepare(false);
            return;
        }
        releasePlayer();
        errorId=R.string.expired;
        pause();
    }
    private void networkFailure() {
        if (source!=null && source.rejected()) { expiredStream(); return; }
        if (source!=null && !ready && wantPlay && library.deviceToken()==null) { fallback(); return; }
        retryNetwork();
    }
    private void retryNetwork() {
        releasePlayer();
        if (!wantPlay || attempts>=3 || (converted && resumePoint>0)) { failClosed(); return; }
        buffering=true;
        attempts++;
        main.postDelayed(reconnect,attempts==1?1500:attempts==2?4000:9000);
        publish();
    }
    private void failed() {
        if (source!=null && source.rejected()) { expiredStream(); return; }
        if (source!=null && !ready && wantPlay) { fallback(); return; }
        if (!converted && !ready && resumePoint==0 && wantPlay) { prepare(true); return; }
        failClosed();
    }
    private void fallback() {
        direct=true;
        if (wantPlay) prepare(false); else releasePlayer();
    }
    private void failClosed() {
        releasePlayer();
        errorId = R.string.failed_playback;
        pause();
    }
    void toggle() { if (wantPlay) pause(); else resume(); }
    private void resume() {
        if (current == null || loginRequired()) return;
        resumeAfterFocus = false;
        wantPlay = true;
        if (player == null) {
            if (recovering()) return;
            attempts=0;
            if (library.deviceToken()!=null) direct=false;
            if (converted) resumePoint=0;
            prepare(converted);
            return;
        }
        if (!ready || waitingToSeek) { buffering=true; armTimeout(); publish(); return; }
        if (playing) { publish(); return; }
        if (audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            errorId = R.string.focus_loss;
            wantPlay = false;
        } else {
            try {
                player.start();
                playing = true;
                if (!reportedStart && current.kind==Library.Section.TRACKS && library!=null && library.nativeAccess()) {
                    reportedStart=true;
                    Library owner=library;
                    String id=current.id;
                    history.execute(() -> {
                        try { if (owner.nativeAccess()) owner.played(id); }
                        catch (Exception ignored) { /* Optional on older servers and offline. */ }
                    });
                }
                errorId = 0;
                stableSince=SystemClock.elapsedRealtime();
                main.removeCallbacks(checkpoint);
                main.postDelayed(checkpoint,1000);
            }
            catch (IllegalStateException e) { failed(); return; }
        }
        publish();
    }
    private void remember(Library.Bookmark mark) {
        Library owner=library;
        if (owner==null) return;
        owner.bookmark=mark;
        savedAt=SystemClock.elapsedRealtime();
        if (owner.storageId!=null) bookmarks.execute(() -> Vault.remember(this,owner,mark));
    }
    private void savePosition() {
        if (current==null || !ready || waitingToSeek) return;
        int pos=position();
        if (pos>0) remember(new Library.Bookmark(current.id,current.title,converted?0:pos));
    }
    void pause() {
        savePosition();
        wantPlay = resumeAfterFocus = false;
        cancelRecovery();
        if (playing && player != null) {
            try { player.pause(); } catch (IllegalStateException ignored) {}
        }
        playing = false;
        audio.abandonAudioFocusRequest(focus);
        publish();
    }
    boolean requested() { return wantPlay; }
    boolean seekable() { return ready && !converted && !waitingToSeek; }
    void seek(int ms) {
        if (seekable()) try {
            int end=duration();
            player.seekTo(Math.max(0,end>0?Math.min(ms,end):ms),MediaPlayer.SEEK_CLOSEST_SYNC);
        } catch (IllegalStateException ignored) {}
    }
    int position() {
        if (ready && !waitingToSeek) try { return Math.max(0,player.getCurrentPosition()); }
        catch (IllegalStateException ignored) {}
        return converted?0:resumePoint;
    }
    int duration() {
        if (ready) try {
            int duration = player.getDuration();
            if (duration>0) return duration;
        } catch (IllegalStateException ignored) {}
        return current == null ? 0 : current.duration * 1000;
    }
    private void releasePlayer() {
        cancelRecovery();
        boolean audible=playing;
        ready = playing = buffering = waitingToSeek = false;
        if (source!=null) { source.close(); source=null; }
        if (player != null) {
            MediaPlayer old = player;
            player = null;
            MediaCache.retire(old,audible);
        }
    }
    void end() {
        savePosition();
        revision++;
        releasePlayer();
        wantPlay = resumeAfterFocus = false;
        audio.abandonAudioFocusRequest(focus);
        session.setActive(false);
        session.setMetadata(null);
        idle();
        attempts=resumePoint=0;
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
        opening.shutdownNow();
        bookmarks.shutdown();
        history.shutdownNow();
        super.onDestroy();
    }
}
