package cn.sunrain.music;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.text.Collator;
import java.util.HashSet;
import java.util.Set;
import java.util.Locale;

/** Authenticated requests only target the configured server. Never log request URLs. */
final class Library {
    static final int PAGE = 60;
    final String base, user;
    private String salt,token;
    private volatile String webToken;
    // This handle is sent only to the issuing server's device endpoints.
    private volatile String device;
    private volatile long expiresAt;
    private volatile boolean revoked;
    private final Object renewal=new Object();
    volatile Runnable onSessionChanged;
    String deviceToken() { return device; }
    private volatile long authRevision;
    long authRevision() { return authRevision; }
    private volatile boolean serverSorted, hasDirectoryFilters, restOnlyPaging;
    boolean directoryFilters() { return nativeAccess() && hasDirectoryFilters; }
    private final Set<String> reports=java.util.Collections.synchronizedSet(new HashSet<>());
    boolean nativeAccess() { return !closed && webToken!=null; }
    boolean closed() { return closed; }
    void authorize(String password) throws Exception {
        acceptVerification(login(base,user,password,storageId!=null));
    }
    void acceptVerification(Library fresh) throws Error {
        adopt(fresh,fresh.device);
    }
    private void adopt(Library fresh,String handle) throws Error {
        synchronized (this) {
            if (closed || !base.equals(fresh.base) || !user.equals(fresh.user) || !fresh.nativeAccess())
                throw new Error(Issue.SESSION);
            salt=fresh.salt;
            token=fresh.token;
            hasDirectoryFilters=fresh.hasDirectoryFilters;
            restOnlyPaging=false;
            webToken=fresh.webToken;
            expiresAt=fresh.expiresAt;
            revoked=false;
            device=handle;
            authRevision++;
        }
    }
    private void changed() {
        Runnable save=onSessionChanged;
        if (save!=null && !closed) save.run();
    }
    void expire(String previous) {
        synchronized (this) {
            if (previous==null || !previous.equals(webToken) || device!=null) return;
            webToken=null;
        }
        changed();
    }
    boolean reported(String id) { return reports.contains(id); }
    private volatile boolean closed;
    private volatile List<Item> index;
    private final Object scanLock=new Object();
    enum Issue { ADDRESS, SESSION, EMPTY_LOGIN, WRONG_LOGIN, EXPIRED, HTTP, SIZE, API, REFRESH,
        REQUEST_NAME, REQUEST_PASSWORD, REQUEST_TAKEN, REQUEST_LIMIT, REQUEST_FAILED }
    static final class Bookmark {
        final String id,title;
        final int position;
        Bookmark(String id,String title,int position) {
            this.id=id;
            this.title=title;
            this.position=Math.max(position,0);
        }
    }
    volatile String storageId;
    Bookmark bookmark;
    static final class Error extends IOException {
        final Issue issue;
        final int code;
        Error(Issue issue) { this(issue,0); }
        Error(Issue issue,int code) {
            super(issue.name());
            this.issue=issue;
            this.code=code;
        }
    }
    enum Retry { LOGIN, VERIFY, RELOAD }
    static boolean expired(Throwable reason) {
        return reason instanceof Error && ((Error)reason).issue==Issue.EXPIRED;
    }
    // Missing a web bearer after a cold start is expected. A rejected
    // Subsonic credential, however, cannot be fixed by replaying the request.
    static Retry retry(Exception reason,boolean needsWebToken) {
        if (expired(reason) && (((Error)reason).code!=0 || !needsWebToken)) return Retry.LOGIN;
        return needsWebToken?Retry.VERIFY:Retry.RELOAD;
    }
    static String address(String s) throws Error {
        try {
            URI parsed = new URI(s.trim()).normalize();
            String scheme = parsed.getScheme().toLowerCase(Locale.ROOT);
            if ((!scheme.equals("http") && !scheme.equals("https")) ||
                    parsed.getHost() == null || parsed.getUserInfo() != null ||
                    parsed.getPort() > 65535 || parsed.getPort() == 0 ||
                    parsed.getRawQuery() != null || parsed.getRawFragment() != null)
                throw new IllegalArgumentException();
            String path = parsed.getRawPath().replaceAll("/+$", "");
            if (path.equals("/app")) path = "";
            return scheme + "://" + parsed.getRawAuthority() + path;
        } catch (Exception e) {
            throw new Error(Issue.ADDRESS);
        }
    }
    Library(String endpoint, JSONObject result) throws Exception {
        base = address(endpoint);
        user = result.getString("username");
        salt = result.getString("subsonicSalt");
        token = result.getString("subsonicToken");
        if (user.isEmpty() || salt.isEmpty() || token.isEmpty()) throw new Error(Issue.SESSION);
    }
    static Library login(String endpoint, String name, String password) throws Exception {
        return login(endpoint,name,password,false);
    }
    static Library login(String endpoint, String name, String password, boolean remember) throws Exception {
        String base = address(endpoint);
        if (name.isEmpty() || password.isEmpty()) throw new Error(Issue.EMPTY_LOGIN);
        JSONObject body = new JSONObject().put("username",name).put("password",password);
        if (remember) body.put("remember",true);
        JSONObject logged = json(base+"/auth/login", body);
        Library result=issued(base,logged);
        if (remember && result.nativeAccess()) result.device=deviceHandle(logged);
        return result;
    }
    private static String deviceHandle(JSONObject o) {
        Object value=o.opt("deviceToken");
        return value instanceof String && ((String)value).matches("[0-9a-f]{64}")?(String)value:null;
    }
    private static String bearer(Object value) {
        return value instanceof String && ((String)value).matches("[a-zA-Z0-9_.-]{1,4096}")?(String)value:null;
    }
    private static Library issued(String base,JSONObject logged) throws Exception {
        Library result = new Library(base,logged);
        result.hasDirectoryFilters=logged.optInt("directoryFilters",0)==1;
        result.webToken=bearer(logged.opt("token"));
        int seconds=logged.optInt("expiresIn",21600);
        result.expiresAt=System.currentTimeMillis()+1000L*Math.max(1,Math.min(seconds,86400));
        return result;
    }
    static void register(String endpoint,String name,String password) throws Exception {
        String base=address(endpoint);
        if (!name.matches("[A-Za-z0-9\\u4e00-\\u9fff][A-Za-z0-9\\u4e00-\\u9fff_.-]{2,31}"))
            throw new Error(Issue.REQUEST_NAME);
        int length=password.codePointCount(0,password.length());
        if (length<6 || length>128 || !password.equals(password.trim())
                || !password.replace(" ","").matches("[^\\p{C}\\p{Z}]*"))
            throw new Error(Issue.REQUEST_PASSWORD);
        // The registration form has no playback credentials. Its only origin is
        // the selected server's scheme and authority, even under a reverse-proxy path.
        URI site=new URI(base);
        String origin=site.getScheme()+"://"+site.getRawAuthority();
        JSONObject body=new JSONObject().put("username",name).put("password",password);
        byte[] result=read(base+"/api/register",body,8192,null,origin);
        Object message=new JSONObject(new String(result,StandardCharsets.UTF_8)).opt("message");
        if (!(message instanceof String) || ((String)message).trim().isEmpty()) throw new Error(Issue.REQUEST_FAILED);
    }
    synchronized JSONObject session() throws Exception {
        return new JSONObject().put("base",base).put("username",user)
            .put("subsonicSalt",salt).put("subsonicToken",token);
    }
    // Used only inside the encrypted Vault, never as a network request.
    synchronized JSONObject persistedSession() throws Exception {
        if (closed) throw new Error(Issue.SESSION);
        JSONObject saved=session().put("directoryFilters",hasDirectoryFilters?1:0)
                .put("expiresAt",expiresAt).put("revoked",revoked?1:0);
        if (webToken!=null) saved.put("webToken",webToken);
        if (device!=null) saved.put("deviceToken",device);
        return saved;
    }
    static Library restore(JSONObject o) throws Exception {
        Library saved=new Library(o.getString("base"),o);
        saved.revoked=o.optInt("revoked",0)==1;
        if (!saved.revoked) {
            saved.webToken=bearer(o.opt("webToken"));
            saved.hasDirectoryFilters=o.optInt("directoryFilters",0)==1;
            if (saved.webToken!=null) saved.device=deviceHandle(o);
            Object expiry=o.opt("expiresAt");
            if (expiry instanceof Number) saved.expiresAt=((Number)expiry).longValue();
        }
        return saved;
    }
    static void logout(String server,String handle) throws Exception {
        deviceRequest(address(server),handle,false);
    }
    private static JSONObject deviceRequest(String server,String handle,boolean refresh) throws Exception {
        if (handle==null || !handle.matches("[0-9a-f]{64}")) throw new Error(Issue.SESSION);
        byte[] data=read(server+(refresh?"/auth/refresh":"/auth/logout"),new JSONObject(),16384,null,null,handle);
        return new JSONObject(new String(data,StandardCharsets.UTF_8));
    }
    // Only workers may enter this path. Never hold the library monitor over
    // I/O. One refresh serves concurrent requests made with the old revision.
    private void refresh(long revision) throws Exception {
        synchronized (renewal) {
            if (closed || revoked) throw new Error(Issue.EXPIRED,401);
            if (revision!=authRevision) return;
            String handle=device;
            if (handle==null) throw new Error(Issue.EXPIRED,401);
            Library fresh;
            try {
                fresh=issued(base,deviceRequest(base,handle,true));
            } catch (Error e) {
                if (e.issue==Issue.EXPIRED && e.code==401) {
                    synchronized (this) {
                        if (closed || revision!=authRevision) return;
                        webToken=device=null;
                        revoked=true;
                        index=null;
                    }
                    changed();
                }
                throw e;
            }
            synchronized (this) {
                if (closed) throw new Error(Issue.EXPIRED);
                if (revision!=authRevision) return;
                adopt(fresh,handle);
            }
            changed();
        }
    }
    interface Operation<T> { T run() throws Exception; }
    <T> T authorized(Operation<T> op) throws Exception {
        if (closed || revoked) throw new Error(Issue.EXPIRED,401);
        long before=authRevision;
        if (device!=null && System.currentTimeMillis()+90000>=expiresAt) refresh(before);
        long used=authRevision;
        try { return op.run(); }
        catch (Error e) {
            // Retry only a definitive authentication rejection. An unavailable
            // server, a denied action, or an ambiguous write is never replayed.
            if (device!=null && e.code==403) throw new Error(Issue.HTTP,403);
            if (e.issue!=Issue.EXPIRED || device==null || closed ||
                    (e.code!=401 && e.code!=40 && e.code!=41)) throw e;
            refresh(used);
            if (closed || revoked) throw new Error(Issue.EXPIRED,401);
            try { return op.run(); }
            catch (Error retry) {
                if (retry.issue==Issue.EXPIRED && device!=null) throw new Error(Issue.HTTP,retry.code);
                throw retry;
            }
        }
    }
    private static byte[] read(String address, JSONObject body, int limit) throws Exception {
        return read(address,body,limit,null);
    }
    // Scopes cancellation to one foreground browse action. Playback, lyrics,
    // favourites and other clients use separate requests, even for the same account.
    static final class BrowseRequest {
        private static final ThreadLocal<BrowseRequest> owner=new ThreadLocal<>();
        private volatile HttpURLConnection active;
        private volatile boolean cancelled;
        void cancel() {
            cancelled=true;
            HttpURLConnection old=active;
            if (old!=null) java.util.concurrent.ForkJoinPool.commonPool().execute(old::disconnect);
        }
        private void check() throws InterruptedIOException {
            if (cancelled) throw new InterruptedIOException();
        }
        <T> T run(java.util.concurrent.Callable<T> read) throws Exception {
            owner.set(this);
            try {
                check();
                T found=read.call();
                check();
                return found;
            } finally { owner.remove(); }
        }
    }
    private static byte[] read(String address, JSONObject body, int limit, String bearer) throws Exception {
        return read(address,body,limit,bearer,null);
    }
    private static byte[] read(String address, JSONObject body, int limit, String bearer, String origin) throws Exception {
        return read(address,body,limit,bearer,origin,null);
    }
    private static byte[] read(String address,JSONObject body,int limit,String bearer,String origin,String device) throws Exception {
        BrowseRequest page=device==null?BrowseRequest.owner.get():null;
        if (page!=null) page.check();
        HttpURLConnection c = (HttpURLConnection)new URL(address).openConnection();
        c.setConnectTimeout(6500);
        c.setReadTimeout(14000);
        c.setInstanceFollowRedirects(false);
        c.setUseCaches(false);
        if (origin!=null) c.setRequestProperty("Origin",origin);
        if (bearer!=null) c.setRequestProperty("X-ND-Authorization","Bearer "+bearer);
        if (device!=null) c.setRequestProperty("X-Xibao-Device",device);
        try {
            if (page!=null) { page.active=c; page.check(); }
            if (body != null) {
                byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type","application/json");
                c.setFixedLengthStreamingMode(data.length);
                try (OutputStream out = c.getOutputStream()) { out.write(data); }
            }
            int code = c.getResponseCode();
            if (page!=null) page.check();
            if (device!=null && code!=200)
                throw new Error(code==401?Issue.EXPIRED:Issue.HTTP,code);
            if (origin!=null && code!=200) {
                if (code==409) throw new Error(Issue.REQUEST_TAKEN);
                if (code==429) throw new Error(Issue.REQUEST_LIMIT);
                throw new Error(Issue.REQUEST_FAILED,code);
            }
            if (code==403 && bearer!=null) throw new Error(Issue.HTTP,403);
            if (code == 401 || code == 403)
                throw new Error(body != null && bearer==null ? Issue.WRONG_LOGIN : Issue.EXPIRED,code);
            if (code != 200) throw new Error(Issue.HTTP,code);
            try (InputStream in = c.getInputStream(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[16384];
                int n;
                while ((n = in.read(buffer)) != -1) {
                    if (page!=null) page.check();
                    if (out.size()+n > limit) throw new Error(Issue.SIZE);
                    out.write(buffer,0,n);
                }
                return out.toByteArray();
            }
        } finally {
            if (page!=null) page.active=null;
            c.disconnect();
        }
    }
    private static JSONObject json(String url, JSONObject body) throws Exception {
        return new JSONObject(new String(read(url,body,12*1024*1024),StandardCharsets.UTF_8));
    }
    private static String enc(String value) {
        try { return URLEncoder.encode(value, "UTF-8"); }
        catch (UnsupportedEncodingException ex) { throw new AssertionError(ex); }
    }
    private synchronized String url(String method, String... params) {
        StringBuilder s = new StringBuilder(base).append("/rest/").append(method)
            .append(".view?c=XibaoAndroid&v=1.16.1&f=json&u=").append(enc(user))
            .append("&s=").append(enc(salt)).append("&t=").append(enc(token));
        for (int i=0;i<params.length;i+=2)
            s.append('&').append(params[i]).append('=').append(enc(params[i+1]));
        return s.toString();
    }
    private JSONObject api(String method, String... params) throws Exception {
        return authorized(() -> rest(method,params));
    }
    private JSONObject rest(String method,String... params) throws Exception {
        JSONObject reply = json(url(method,params),null).getJSONObject("subsonic-response");
        if (!"ok".equals(reply.getString("status"))) {
            int code = reply.getJSONObject("error").optInt("code");
            if (code == 40 || code == 41) throw new Error(Issue.EXPIRED,code);
            throw new Error(Issue.API,code);
        }
        return reply;
    }
    private static String credit(JSONObject obj, String display, String fallback, String array, boolean composer) throws Exception {
        String direct = obj.optString(display,"").trim();
        if (direct.isEmpty() || direct.equals("null")) direct = obj.optString(fallback,"").trim();
        if (!direct.isEmpty() && !direct.equals("null")) return direct;
        JSONArray people = obj.optJSONArray(array);
        LinkedHashSet<String> names = new LinkedHashSet<>();
        for (int i=0; people!=null && i<people.length(); i++) {
            JSONObject person = people.getJSONObject(i);
            if (composer) {
                if (!"composer".equalsIgnoreCase(person.optString("role",""))) continue;
                person = person.optJSONObject("artist");
            }
            if (person == null) continue;
            String name = person.optString("name","").trim();
            if (!name.isEmpty() && !name.equals("null")) names.add(name);
        }
        return String.join(" / ",names);
    }
    static final class Item {
        final String id, title, artist, album, art, format, albumArtist, composer;
        final int duration;
        final Section kind;
        final long size;
        final int songs;
        final String artistGroup;
        final int bitRate;
        volatile boolean favorite;
        Item(JSONObject obj, boolean nativeSong) throws Exception {
            kind=Section.TRACKS;
            artistGroup="";
            int rate=obj.optInt("bitRate",0);
            bitRate=rate>0 && rate<100000?rate:0;
            size=0;
            songs=0;
            id = obj.getString("id");
            title = obj.optString("title","");
            artist = obj.optString("artist","");
            album = obj.optString("album","");
            Object starred=obj.opt("starred");
            favorite=Boolean.TRUE.equals(starred) ||
                    (starred instanceof String && !((String)starred).isEmpty() && !"false".equals(starred));
            albumArtist = credit(obj,"displayAlbumArtist","albumArtist","albumArtists",false);
            String names=credit(obj,"displayComposer","composer","contributors",true);
            JSONObject participants=obj.optJSONObject("participants");
            if (names.isEmpty() && participants!=null)
                names=credit(participants,"displayComposer","name","composer",false);
            composer=names;
            String cover=obj.optString(nativeSong?"sunrainCoverArt":"coverArt","");
            if (cover.equals("null")) cover="";
            if (nativeSong && cover.isEmpty() && Boolean.TRUE.equals(obj.opt("hasCoverArt"))) cover="mf-"+id;
            art=cover;
            duration = obj.optInt("duration",0);
            format = obj.optString("suffix","").toUpperCase(Locale.ROOT);
        }
        private Item(JSONObject obj,Section section) throws Exception {
            kind=section;
            boolean person=section==Section.ARTISTS;
            artistGroup=person?obj.optString("artist_type",""):"";
            bitRate=0;
            id=obj.getString("id");
            if (id.isEmpty() || (!person && !id.matches("[a-fA-F0-9]{32}"))) throw new Error(Issue.API);
            title=obj.optString(person?"name":"title","").trim();
            artist=person?obj.optString("initial",""):obj.optString("artist","");
            String cover=obj.optString("coverArt","");
            // A video cover uses its own 32-digit stream ID. Keep older servers
            // on the placeholder and never share a song's thumbnail cache key.
            if (!person && !cover.equals(id) && !cover.equals("mf-"+id)) cover="";
            art=cover.isEmpty() || cover.startsWith("mf-")?cover:"mf-"+cover;
            songs=person?Math.max(0,obj.optInt("count",0)):0;
            Object bytes=obj.opt("size");
            size=bytes instanceof Number?Math.max(0L,((Number)bytes).longValue()):0;
            album=format=albumArtist=composer="";
            duration=0;
        }
    }
    enum Section { TRACKS, ARTISTS, FAVORITES, VIDEOS, RANDOM }
    boolean currentAdmin() throws Exception {
        // Avoid trusting a role cached by an earlier login after an account change.
        JSONObject account = api("getUser","username",user).getJSONObject("user");
        return user.equals(account.optString("username","")) && Boolean.TRUE.equals(account.opt("adminRole"));
    }
    private List<Item> parse(JSONArray rows,boolean nativeSong) throws Exception {
        ArrayList<Item> result = new ArrayList<>();
        if (rows!=null) for(int i=0;i<rows.length();i++) result.add(new Item(rows.getJSONObject(i),nativeSong));
        return result;
    }
    private List<Item> search(String query,int offset,int count) throws Exception {
        JSONObject reply=api("search3","query",query.isEmpty()?"\"\"":query,"artistCount","0","albumCount","0",
                "songCount",Integer.toString(count),"songOffset",Integer.toString(offset));
        // The Xibao server also orders REST pages by title and a stable ID.
        // This is a display hint only, never an authorization decision.
        if ("sunrain".equals(reply.optString("type",""))) serverSorted=true;
        return parse(reply.getJSONObject("searchResult3").optJSONArray("song"),false);
    }
    private static void sort(List<Item> items) {
        Collator names=Collator.getInstance(Locale.SIMPLIFIED_CHINESE);
        names.setStrength(Collator.SECONDARY);
        items.sort((a,b) -> {
            int result=names.compare(a.title,b.title);
            if (result==0) result=names.compare(a.artist,b.artist);
            return result!=0?result:a.id.compareTo(b.id);
        });
    }
    void refreshIndex() { index=null; }
    synchronized void close() {
        closed=true; webToken=device=null; onSessionChanged=null; index=null; reports.clear();
    }
    private JSONObject studio(String route,JSONObject body) throws Exception {
        return authorized(() -> {
            // The personal summary may include many thousands of track IDs.
            int limit=body==null && route.equals("mine") ? 12*1024*1024 : 1024*1024;
            byte[] data=web(base+"/studio/api/"+route,body,limit);
            return new JSONObject(new String(data,StandardCharsets.UTF_8));
        });
    }
    private byte[] web(String route,JSONObject body,int limit) throws Exception {
        String bearer=webToken;
        if (closed || bearer==null) throw new Error(Issue.EXPIRED);
        try {
            return read(route,body,limit,bearer);
        } catch (Error error) {
            if (error.issue==Issue.EXPIRED) expire(bearer);
            throw error;
        }
    }
    private List<Item> directory(Section section, String query, int offset, String song,String initial,String group,String sort,String mvLang) throws Exception {
        String key=section==Section.ARTISTS?"artists":"videos";
        String route=key+"?title="+enc(query)+"&_start="+offset+"&_end="+(offset+PAGE)
                +(song.isEmpty()?"":"&song="+enc(song))
                +(initial.isEmpty()?"":"&initial="+enc(initial));
        // Older servers ignore unknown options. Ask for a filtered list only
        // when the server explicitly advertises support at sign-in.
        if (directoryFilters() && section==Section.ARTISTS)
            route+="&artist_type="+enc(group)+"&sort="+enc(sort);
        if (directoryFilters() && section==Section.VIDEOS && song.isEmpty() && !mvLang.isEmpty())
            route+="&mv_lang="+enc(mvLang);
        JSONArray rows=studio(route,null).optJSONArray(key);
        if (rows==null || rows.length()>PAGE) throw new Error(Issue.API);
        List<Item> list=new ArrayList<>();
        for(int i=0;i<rows.length();i++) list.add(new Item(rows.getJSONObject(i),section));
        return list;
    }
    List<Item> videosFor(Item song) throws Exception {
        if (song.kind!=Section.TRACKS || song.id.isEmpty()) throw new Error(Issue.API);
        return directory(Section.VIDEOS,"",0,song.id,"","","","");
    }
    String videoBearer() throws Error {
        String bearer=webToken;
        if (closed || bearer==null) throw new Error(Issue.EXPIRED);
        return bearer;
    }
    String videoStream(Item video) throws Error {
        if (video.kind!=Section.VIDEOS) throw new Error(Issue.API);
        return base+"/studio/api/videos/"+video.id+"/stream";
    }
    static final class Genre {
        final String id,name;
        final int count;
        Genre(JSONObject obj) throws Exception {
            id=obj.getString("id");
            name=obj.getString("name").trim();
            count=Math.max(0,obj.optInt("count",0));
        }
    }
    List<Genre> genres() throws Exception {
        JSONArray rows=studio("genres",null).optJSONArray("genres");
        if (rows==null) throw new Error(Issue.API);
        List<Genre> genres=new ArrayList<>();
        for(int i=0;i<rows.length();i++) {
            Genre entry=new Genre(rows.getJSONObject(i));
            if (!entry.id.isEmpty() && !entry.name.isEmpty()) genres.add(entry);
        }
        return genres;
    }
    private static List<String> songIds(JSONArray rows) throws Exception {
        if (rows==null) throw new Error(Issue.API);
        List<String> ids=new ArrayList<>(rows.length());
        for (int i=0;i<rows.length();i++) {
            String id=rows.getString(i);
            if (id.isEmpty() || id.equals("null")) throw new Error(Issue.API);
            ids.add(id);
        }
        return ids;
    }
    static final class Playlist {
        final int id;
        final String name;
        final List<String> ids;
        Playlist(JSONObject obj) throws Exception {
            id=obj.optInt("id",0);
            name=obj.optString("name","").trim();
            if (id<=0 || name.isEmpty()) throw new Error(Issue.API);
            ids=songIds(obj.optJSONArray("ids"));
        }
    }
    static final class Mine {
        final List<String> favorites,recent;
        final List<Playlist> lists=new ArrayList<>();
        Mine(JSONObject obj) throws Exception {
            favorites=songIds(obj.optJSONArray("favorites"));
            recent=songIds(obj.optJSONArray("recent"));
            JSONArray rows=obj.optJSONArray("lists");
            if (rows==null) throw new Error(Issue.API);
            for (int i=0;i<rows.length();i++) lists.add(new Playlist(rows.getJSONObject(i)));
        }
    }
    Mine mine() throws Exception {
        return new Mine(studio("mine",null));
    }
    List<Item> mineSongs(String view,int list,int offset) throws Exception {
        boolean playlist="list".equals(view);
        if ((playlist ? list<=0 : !("favorites".equals(view) || "recent".equals(view)))
                || offset<0 || offset>Integer.MAX_VALUE-PAGE) throw new Error(Issue.API);
        String route="mine?view="+view+(playlist?"&list="+list:"")
                +"&_start="+offset+"&_end="+(offset+PAGE);
        JSONArray rows=studio(route,null).optJSONArray("songs");
        if (rows==null || rows.length()>PAGE) throw new Error(Issue.API);
        // Preserve playlist order, including user-selected and recent tracks.
        List<Item> items=parse(rows,true);
        if ("favorites".equals(view)) for (Item song:items) song.favorite=true;
        return items;
    }
    private void updateMine(JSONObject body) throws Exception {
        if (!Boolean.TRUE.equals(studio("mine",body).opt("ok"))) throw new Error(Issue.API);
    }
    void createPlaylist(String name,String id) throws Exception {
        name=name==null?"":name.trim();
        if (name.isEmpty() || name.codePointCount(0,name.length())>48) throw new Error(Issue.API);
        JSONObject body=new JSONObject().put("action","new").put("name",name);
        if (id!=null && !id.isEmpty()) body.put("id",id);
        updateMine(body);
    }
    void changePlaylist(int list,String id,boolean add) throws Exception {
        if (list<=0 || id==null || id.isEmpty()) throw new Error(Issue.API);
        updateMine(new JSONObject().put("action",add?"add":"remove").put("list",list).put("id",id));
    }
    void played(String id) throws Exception {
        if (id==null || id.isEmpty()) throw new Error(Issue.API);
        updateMine(new JSONObject().put("action","played").put("id",id));
    }
    boolean reportLyrics(String id) throws Exception {
        JSONObject reply=studio("lyrics/report",new JSONObject().put("id",id));
        String scope=reply.optString("scope","");
        if (!Boolean.TRUE.equals(reply.opt("ok")) || !("library".equals(scope) || "personal".equals(scope)))
            throw new Error(Issue.API);
        reports.add(id);
        return "library".equals(scope);
    }
    private List<Item> indexed(int offset) throws Exception {
        // Older servers may return insertion order. Only those require a local index.
        synchronized (scanLock) {
            if (serverSorted) return search("",offset,PAGE);
            List<Item> cached=index;
            if (cached==null) {
                ArrayList<Item> songs=new ArrayList<>();
                Set<String> ids=new HashSet<>();
                int start=0;
                for (;;) {
                    if (Thread.currentThread().isInterrupted()) throw new InterruptedIOException();
                    List<Item> batch=search("",start,300);
                    if (serverSorted) {
                        if (closed) throw new Error(Issue.EXPIRED);
                        if (offset!=0) return search("",offset,PAGE);
                        return new ArrayList<>(batch.subList(0,Math.min(batch.size(),PAGE)));
                    }
                    if (batch.isEmpty()) break;
                    int previous=songs.size();
                    for (Item row:batch) if (ids.add(row.id)) songs.add(row);
                    if (songs.size()==previous || songs.size()>50000) throw new Error(Issue.SIZE);
                    start+=batch.size();
                    if (batch.size()<300) break;
                }
                sort(songs);
                if (closed) throw new Error(Issue.EXPIRED);
                index=cached=songs;
            }
            return new ArrayList<>(cached.subList(Math.min(offset,cached.size()),Math.min(offset+PAGE,cached.size())));
        }
    }
    List<Item> browse(Section section, String query, int offset) throws Exception {
        return browse(section,query,offset,"");
    }
    List<Item> browse(Section section, String query, int offset,String genre) throws Exception {
        return browse(section,query,offset,genre,"");
    }
    List<Item> browse(Section section, String query, int offset,String genre,String artist) throws Exception {
        return browse(section,query,offset,genre,artist,"");
    }
    List<Item> browse(Section section, String query, int offset,String genre,String artist,String initial) throws Exception {
        return browse(section,query,offset,genre,artist,initial,"solo","popular","");
    }
    List<Item> browse(Section section,String query,int offset,String genre,String artist,String initial,
                      String group,String sort,String mvLang) throws Exception {
        if (closed) throw new Error(Issue.EXPIRED);
        if (section==Section.ARTISTS || section==Section.VIDEOS)
            return directory(section,query,offset,"",section==Section.ARTISTS?initial:"",group,sort,mvLang);
        if (section==Section.RANDOM)
            return parse(api("getRandomSongs","size",Integer.toString(PAGE))
                    .getJSONObject("randomSongs").optJSONArray("song"),false);
        if (section==Section.FAVORITES) {
            List<Item> liked=parse(api("getStarred2").getJSONObject("starred2").optJSONArray("song"),false);
            for (Item row:liked) row.favorite=true;
            sort(liked);
            return liked;
        }
        if (restOnlyPaging && (!artist.isEmpty() || !genre.isEmpty())) throw new Error(Issue.HTTP,404);
        if (webToken!=null && !restOnlyPaging) {
            String endpoint=base+"/api/song?_sort=title&_order=ASC&missing=false&_start="+offset+"&_end="+(offset+PAGE)
                    +(query.isEmpty()?"":"&title="+enc(query))
                    +(genre.isEmpty()?"":"&sunrainGenre="+enc(genre))
                    +(artist.isEmpty()?"":"&sunrainArtist="+enc(artist));
            try {
                String body=new String(authorized(() -> web(endpoint,null,12*1024*1024)),StandardCharsets.UTF_8);
                return parse(new JSONArray(body),true);
            } catch (Error e) {
                if (e.issue!=Issue.EXPIRED && e.code!=404 && e.code!=405) throw e;
                if (revoked || device!=null && e.issue==Issue.EXPIRED) throw e;
                if (e.code==404 || e.code==405) {
                    restOnlyPaging=true;
                    if (!artist.isEmpty() || !genre.isEmpty()) throw e;
                }
                // Do not splice two incompatible sort orders into a single list.
                if (!artist.isEmpty()) throw new Error(Issue.EXPIRED);
                if (offset>0 || !genre.isEmpty()) throw new Error(Issue.REFRESH);
            }
        }
        if (!artist.isEmpty()) throw new Error(Issue.EXPIRED);
        if (!genre.isEmpty()) throw new Error(Issue.REFRESH);
        return query.isEmpty()?indexed(offset):search(query,offset,PAGE);
    }
    void favorite(Item song,boolean add) throws Exception {
        api(add?"star":"unstar","id",song.id);
        song.favorite=add;
        List<Item> cached=index;
        if (cached!=null) for (Item row:cached) if (row.id.equals(song.id)) row.favorite=add;
    }
    Item song(String id) throws Exception {
        Item row=new Item(api("getSong","id",id).getJSONObject("song"),false);
        if (!id.equals(row.id)) throw new Error(Issue.API);
        return row;
    }
    String stream(Item item, boolean transcode) {
        return transcode ? url("stream","id",item.id,"format","mp3","maxBitRate","256")
                         : url("stream","id",item.id,"format","raw");
    }
    Bitmap cover(Item item, int px) throws Exception {
        if (closed) return null;
        if (item.art.isEmpty()) return null;
        byte[] data = authorized(() -> read(url("getCoverArt","id",item.art,"size",Integer.toString(px),"square","true"),null,6*1024*1024));
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(data,0,data.length,o);
        if (o.outWidth < 1 || o.outHeight < 1 || o.outWidth > 16384 || o.outHeight > 16384) return null;
        o.inSampleSize = 1;
        while (Math.max(o.outWidth,o.outHeight)/o.inSampleSize > px*2) o.inSampleSize *= 2;
        o.inJustDecodeBounds = false;
        return BitmapFactory.decodeByteArray(data,0,data.length,o);
    }
    Lyrics lyrics(Item item) throws Exception {
        if (reported(item.id)) return Lyrics.parse(null,0);
        JSONArray all = api("getLyricsBySongId","id",item.id).getJSONObject("lyricsList").optJSONArray("structuredLyrics");
        return Lyrics.parse(all,item.duration,item.title,item.artist);
    }
}
