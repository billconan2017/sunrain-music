// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import android.content.*;
import android.media.MediaDataSource;
import android.media.MediaPlayer;
import java.io.*;
import java.util.concurrent.*;

/** App-private storage shared by the service and foreground video player. */
final class MediaCache {
    // The owner detaches the instance and closes its range reader first. No
    // callback may operate on this instance again. Native teardown can wait
    // on the network or codec; don't hold the UI thread while it drains.
    private static final ExecutorService disposal=Executors.newSingleThreadExecutor();
    static void retire(MediaPlayer player,boolean audible) {
        if (audible) try { player.pause(); } catch (IllegalStateException ignored) {}
        disposal.execute(player::release);
    }
    private static MediaCache instance;
    static synchronized MediaCache get(Context context) {
        if (instance==null) instance=new MediaCache(context.getApplicationContext());
        return instance;
    }
    private final SharedPreferences prefs;
    final RangeStore audio,video;
    final ExecutorService maintenance=Executors.newSingleThreadExecutor();
    private MediaCache(Context context) {
        prefs=context.getSharedPreferences("sunrain.cache",0);
        audio=new RangeStore(new File(context.getCacheDir(),"audio"),prefs.getInt("audio",512)*RangeStore.MIB);
        video=new RangeStore(new File(context.getCacheDir(),"video"),prefs.getInt("video",1024)*RangeStore.MIB);
    }
    void resize(RangeStore store,int mib) {
        prefs.edit().putInt(store==audio?"audio":"video",mib).apply();
        store.resize(mib*RangeStore.MIB);
    }
    void clear() { maintenance.execute(() -> { audio.clear(); video.clear(); }); }
    Source open(Library api,Library.Item item) throws IOException {
        return new Source(new RangeReader(api,item,item.kind==Library.Section.VIDEOS?video:audio));
    }
    static final class Source extends MediaDataSource {
        private final RangeReader reader;
        Source(RangeReader reader) { this.reader=reader; }
        boolean rejected() { return reader.rejected(); }
        @Override public long getSize() throws IOException { return reader.size(); }
        @Override public int readAt(long p,byte[] b,int off,int len) throws IOException {
            return reader.readAt(p,b,off,len);
        }
        @Override public void close() { reader.close(); }
    }
}
