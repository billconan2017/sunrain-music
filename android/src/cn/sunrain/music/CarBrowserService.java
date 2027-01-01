// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import android.content.*;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.media.MediaDescription;
import android.media.browse.MediaBrowser.MediaItem;
import android.os.*;
import android.service.media.MediaBrowserService;
import java.util.*;
import java.util.concurrent.*;
import static cn.sunrain.music.Library.*;
import static cn.sunrain.music.Words.s;

/** Opt-in Android Auto bridge. The player itself remains private. */
public final class CarBrowserService extends MediaBrowserService {
    private static final String AUTO="com.google.android.projection.gearhead";
    private static final String GMS="com.google.android.gms";
    private static final String ROOT="library", OPT_IN="auto.enabled";
    private static final Map<String,Section> sections=new LinkedHashMap<>();
    static {
        sections.put("tracks",Section.TRACKS);
        sections.put("artists",Section.ARTISTS);
        sections.put("favorites",Section.FAVORITES);
        sections.put("random",Section.RANDOM);
    }
    private static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("sunrain.interface",MODE_PRIVATE);
    }
    static boolean enabled(Context context) { return preferences(context).getBoolean(OPT_IN,false); }
    static void setEnabled(Context context, boolean enable) {
        preferences(context).edit().putBoolean(OPT_IN,enable).apply();
    }
    // The system verifies the package/uid pair before calling onGetRoot. Check the
    // UID again, and require a signing match with the system copy of Play services.
    private boolean trusted(String pkg,int uid) {
        if (!AUTO.equals(pkg) || !enabled(this)) return false;
        PackageManager pm=getPackageManager();
        try {
            ApplicationInfo google=pm.getApplicationInfo(GMS,0);
            return (google.flags & (ApplicationInfo.FLAG_SYSTEM|ApplicationInfo.FLAG_UPDATED_SYSTEM_APP))!=0 &&
                    pm.getPackageUid(pkg,0)==uid && pm.checkSignatures(pkg,GMS)==PackageManager.SIGNATURE_MATCH;
        } catch (PackageManager.NameNotFoundException | SecurityException ignored) { return false; }
    }

    private final ExecutorService tasks=Executors.newFixedThreadPool(2);
    private final Handler main=new Handler(Looper.getMainLooper());
    private final Map<String,Integer> loads=new HashMap<>();
    private final Map<String,Selection> choices=new HashMap<>();
    private final Map<String,String> artists=new HashMap<>();
    private PlaybackService player;
    private boolean bound;
    private int sequence;
    private final SharedPreferences.OnSharedPreferenceChangeListener changed=(prefs,key) -> {
        if (OPT_IN.equals(key)) refresh();
    };
    private final ServiceConnection connection=new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName name,IBinder binder) {
            player=((PlaybackService.Local)binder).get();
            player.browser=CarBrowserService.this;
            setSessionToken(player.token());
            if (player.library!=null || !enabled(CarBrowserService.this)) return;
            int request=sequence;
            tasks.execute(() -> {
                Library saved=Vault.load(getApplicationContext());
                main.post(() -> {
                    if (player!=null && player.library==null && enabled(CarBrowserService.this) &&
                            request==sequence && saved!=null) player.setLibrary(saved);
                });
            });
        }
        @Override public void onServiceDisconnected(ComponentName name) { player=null; refresh(); }
    };
    @Override public void onCreate() {
        super.onCreate();
        Words.load(this);
        preferences(this).registerOnSharedPreferenceChangeListener(changed);
    }
    @Override public BrowserRoot onGetRoot(String pkg,int uid,Bundle hints) {
        if (!trusted(pkg,uid)) return null;
        if (!bound) bound=bindService(new Intent(this,PlaybackService.class),connection,BIND_AUTO_CREATE);
        return bound ? new BrowserRoot(ROOT,null) : null;
    }
    void refresh() {
        sequence++;
        loads.clear();
        choices.clear();
        artists.clear();
        notifyChildrenChanged(ROOT);
        for (String key:sections.keySet()) notifyChildrenChanged(key);
    }
    private static MediaItem entry(String id,String title,String subtitle,int kind) {
        return new MediaItem(new MediaDescription.Builder().setMediaId(id)
                .setTitle(title).setSubtitle(subtitle).build(),kind);
    }
    @Override public void onLoadChildren(String parent,Result<List<MediaItem>> result) {
        if (!enabled(this) || player==null) { result.sendResult(Collections.emptyList()); return; }
        Library api=player.library;
        if (ROOT.equals(parent)) {
            List<MediaItem> roots=new ArrayList<>();
            if (api==null) roots.add(entry("signin",s(R.string.car_login),null,MediaItem.FLAG_BROWSABLE));
            else {
                roots.add(entry("tracks",s(R.string.songs),null,MediaItem.FLAG_BROWSABLE));
                if (api.nativeAccess()) roots.add(entry("artists",s(R.string.artists),null,MediaItem.FLAG_BROWSABLE));
                roots.add(entry("favorites",s(R.string.favorites),null,MediaItem.FLAG_BROWSABLE));
                roots.add(entry("random",s(R.string.shuffle),null,MediaItem.FLAG_BROWSABLE));
            }
            result.sendResult(roots);
            return;
        }
        String artist=artists.get(parent);
        Section section=artist==null?sections.get(parent):Section.TRACKS;
        if (api==null || section==null) { result.sendResult(Collections.emptyList()); return; }
        int request=++sequence;
        loads.put(parent,request);
        result.detach();
        tasks.execute(() -> {
            List<Item> items=new ArrayList<>();
            try {
                List<Item> found=api.browse(section,"",0,"",artist==null?"":artist);
                items.addAll(found.subList(0,Math.min(found.size(),PAGE)));
            } catch (Exception ignored) {}
            main.post(() -> {
                List<MediaItem> output=new ArrayList<>();
                if (player!=null && player.library==api && enabled(this) && Objects.equals(loads.get(parent),request)) {
                    if (section==Section.ARTISTS) {
                        choices.values().removeIf(choice -> artists.containsKey(choice.parent));
                        loads.keySet().removeAll(artists.keySet());
                        artists.clear();
                    }
                    choices.values().removeIf(choice -> choice.parent.equals(parent));
                    for (int i=0;i<items.size();i++) {
                        Item song=items.get(i);
                        // Opaque handles expire on refresh. Never send stream URLs or account IDs to a controller.
                        String handle=UUID.randomUUID().toString();
                        if (song.kind==Section.ARTISTS) {
                            artists.put(handle,song.id);
                            output.add(entry(handle,song.title,Words.count(R.plurals.track_count,song.songs),MediaItem.FLAG_BROWSABLE));
                            continue;
                        }
                        if (song.kind!=Section.TRACKS) continue;
                        choices.put(handle,new Selection(parent,items,i));
                        output.add(entry(handle,Words.title(song),Words.artist(song),MediaItem.FLAG_PLAYABLE));
                    }
                }
                result.sendResult(output);
            });
        });
    }
    private static final class Selection {
        final String parent;
        final List<Item> queue;
        final int index;
        Selection(String parent,List<Item> queue,int index) {
            this.parent=parent;
            this.queue=queue;
            this.index=index;
        }
    }
    void play(String id) {
        Selection choice=choices.get(id);
        if (choice==null || player==null || player.library==null || !enabled(this)) return;
        try {
            startForegroundService(new Intent(this,PlaybackService.class));
        } catch (IllegalStateException | SecurityException denied) { return; }
        player.play(choice.queue,choice.index);
    }
    @Override public void onDestroy() {
        preferences(this).unregisterOnSharedPreferenceChangeListener(changed);
        if (player!=null && player.browser==this) player.browser=null;
        if (bound) unbindService(connection);
        player=null;
        choices.clear();
        artists.clear();
        tasks.shutdownNow();
        super.onDestroy();
    }
}
