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
    final String base, user, salt, token;
    private volatile String webToken;
    private final Set<String> reports=java.util.Collections.synchronizedSet(new HashSet<>());
    boolean nativeAccess() { return !closed && webToken!=null; }
    boolean reported(String id) { return reports.contains(id); }
    private volatile boolean closed;
    private volatile List<Item> index;
    private final Object scanLock=new Object();
    enum Issue { ADDRESS, SESSION, EMPTY_LOGIN, WRONG_LOGIN, EXPIRED, HTTP, SIZE, API, REFRESH }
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
        String base = address(endpoint);
        if (name.isEmpty() || password.isEmpty()) throw new Error(Issue.EMPTY_LOGIN);
        JSONObject body = new JSONObject().put("username",name).put("password",password);
        JSONObject logged = json(base+"/auth/login", body);
        Library result = new Library(base,logged);
        // Native title pagination requires the web bearer. Never persist it or send it to /rest.
        Object jwt=logged.opt("token");
        if (jwt instanceof String && ((String)jwt).matches("[a-zA-Z0-9_.-]+"))
            result.webToken=(String)jwt;
        return result;
    }
    JSONObject session() throws Exception {
        return new JSONObject().put("base",base).put("username",user)
            .put("subsonicSalt",salt).put("subsonicToken",token);
    }
    private static byte[] read(String address, JSONObject body, int limit) throws Exception {
        return read(address,body,limit,null);
    }
    private static byte[] read(String address, JSONObject body, int limit, String bearer) throws Exception {
        HttpURLConnection c = (HttpURLConnection)new URL(address).openConnection();
        c.setConnectTimeout(6500);
        c.setReadTimeout(14000);
        c.setInstanceFollowRedirects(false);
        c.setUseCaches(false);
        if (bearer!=null) c.setRequestProperty("X-ND-Authorization","Bearer "+bearer);
        try {
            if (body != null) {
                byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type","application/json");
                c.setFixedLengthStreamingMode(data.length);
                try (OutputStream out = c.getOutputStream()) { out.write(data); }
            }
            int code = c.getResponseCode();
            if (code == 401 || code == 403)
                throw new Error(body != null && bearer==null ? Issue.WRONG_LOGIN : Issue.EXPIRED);
            if (code != 200) throw new Error(Issue.HTTP,code);
            try (InputStream in = c.getInputStream(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[16384];
                int n;
                while ((n = in.read(buffer)) != -1) {
                    if (out.size()+n > limit) throw new Error(Issue.SIZE);
                    out.write(buffer,0,n);
                }
                return out.toByteArray();
            }
        } finally { c.disconnect(); }
    }
    private static JSONObject json(String url, JSONObject body) throws Exception {
        return new JSONObject(new String(read(url,body,12*1024*1024),StandardCharsets.UTF_8));
    }
    private static String enc(String value) {
        try { return URLEncoder.encode(value, "UTF-8"); }
        catch (UnsupportedEncodingException ex) { throw new AssertionError(ex); }
    }
    private String url(String method, String... params) {
        StringBuilder s = new StringBuilder(base).append("/rest/").append(method)
            .append(".view?c=SunrainAndroid&v=1.16.1&f=json&u=").append(enc(user))
            .append("&s=").append(enc(salt)).append("&t=").append(enc(token));
        for (int i=0;i<params.length;i+=2)
            s.append('&').append(params[i]).append('=').append(enc(params[i+1]));
        return s.toString();
    }
    private JSONObject api(String method, String... params) throws Exception {
        if (closed) throw new Error(Issue.EXPIRED);
        JSONObject reply = json(url(method,params),null).getJSONObject("subsonic-response");
        if (!"ok".equals(reply.getString("status"))) {
            int code = reply.getJSONObject("error").optInt("code");
            if (code == 40 || code == 41) throw new Error(Issue.EXPIRED);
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
        volatile boolean favorite;
        Item(JSONObject obj, boolean nativeSong) throws Exception {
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
    }
    enum Section { TRACKS, FAVORITES, RANDOM }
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
        return parse(api("search3","query",query.isEmpty()?"\"\"":query,"artistCount","0","albumCount","0",
                "songCount",Integer.toString(count),"songOffset",Integer.toString(offset))
                .getJSONObject("searchResult3").optJSONArray("song"),false);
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
    void close() { closed=true; webToken=null; index=null; reports.clear(); }
    private JSONObject studio(String route,JSONObject body) throws Exception {
        String bearer=webToken;
        if (closed || bearer==null) throw new Error(Issue.EXPIRED);
        try {
            byte[] data=read(base+"/studio/api/"+route,body,1024*1024,bearer);
            return new JSONObject(new String(data,StandardCharsets.UTF_8));
        } catch (Error error) {
            if (error.issue==Issue.EXPIRED) webToken=null;
            throw error;
        }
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
    boolean reportLyrics(String id) throws Exception {
        JSONObject reply=studio("lyrics/report",new JSONObject().put("id",id));
        String scope=reply.optString("scope","");
        if (!Boolean.TRUE.equals(reply.opt("ok")) || !("library".equals(scope) || "personal".equals(scope)))
            throw new Error(Issue.API);
        reports.add(id);
        return "library".equals(scope);
    }
    private List<Item> indexed(int offset) throws Exception {
        // search3 with an empty query is in database insertion order. Merge by ID and
        // sort globally before taking a page. Never return a truncated or repeated scan.
        synchronized (scanLock) {
            List<Item> cached=index;
            if (cached==null) {
                ArrayList<Item> songs=new ArrayList<>();
                Set<String> ids=new HashSet<>();
                int start=0;
                for (;;) {
                    if (Thread.currentThread().isInterrupted()) throw new InterruptedIOException();
                    List<Item> batch=search("",start,300);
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
        if (closed) throw new Error(Issue.EXPIRED);
        if (section==Section.RANDOM)
            return parse(api("getRandomSongs","size",Integer.toString(PAGE))
                    .getJSONObject("randomSongs").optJSONArray("song"),false);
        if (section==Section.FAVORITES) {
            List<Item> liked=parse(api("getStarred2").getJSONObject("starred2").optJSONArray("song"),false);
            for (Item row:liked) row.favorite=true;
            sort(liked);
            return liked;
        }
        String bearer=webToken;
        if (bearer!=null) {
            String endpoint=base+"/api/song?_sort=title&_order=ASC&missing=false&_start="+offset+"&_end="+(offset+PAGE)
                    +(query.isEmpty()?"":"&title="+enc(query))
                    +(genre.isEmpty()?"":"&sunrainGenre="+enc(genre));
            try {
                String body=new String(read(endpoint,null,12*1024*1024,bearer),StandardCharsets.UTF_8);
                return parse(new JSONArray(body),true);
            } catch (Error e) {
                if (e.issue!=Issue.EXPIRED && e.code!=404 && e.code!=405) throw e;
                webToken=null;
                // Do not splice two incompatible sort orders into a single list.
                if (offset>0 || !genre.isEmpty()) throw new Error(Issue.REFRESH);
            }
        }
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
        byte[] data = read(url("getCoverArt","id",item.art,"size",Integer.toString(px),"square","true"),null,6*1024*1024);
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
        return Lyrics.parse(all,item.duration);
    }
}
