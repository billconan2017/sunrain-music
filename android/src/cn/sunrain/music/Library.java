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
import java.util.Locale;

/** Authenticated requests only target the configured server. Never log request URLs. */
final class Library {
    static final int PAGE = 60;
    final String base, user, salt, token;
    enum Issue { ADDRESS, SESSION, EMPTY_LOGIN, WRONG_LOGIN, EXPIRED, HTTP, SIZE, API }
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
        return new Library(base, json(base+"/auth/login", body));
    }
    JSONObject session() throws Exception {
        return new JSONObject().put("base",base).put("username",user)
            .put("subsonicSalt",salt).put("subsonicToken",token);
    }
    private static byte[] read(String address, JSONObject body, int limit) throws Exception {
        HttpURLConnection c = (HttpURLConnection)new URL(address).openConnection();
        c.setConnectTimeout(6500);
        c.setReadTimeout(14000);
        c.setInstanceFollowRedirects(false);
        c.setUseCaches(false);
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
                throw new Error(body != null ? Issue.WRONG_LOGIN : Issue.EXPIRED);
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
        final int duration, count;
        final boolean collection;
        Item(JSONObject obj, boolean isAlbum) throws Exception {
            collection = isAlbum;
            id = obj.getString("id");
            title = obj.optString(isAlbum ? "name" : "title","");
            artist = obj.optString("artist","");
            album = obj.optString("album","");
            albumArtist = credit(obj,"displayAlbumArtist","albumArtist","albumArtists",false);
            composer = credit(obj,"displayComposer","composer","contributors",true);
            art = obj.optString("coverArt","");
            duration = obj.optInt("duration",0);
            count = obj.optInt("songCount",0);
            format = obj.optString("suffix","").toUpperCase(Locale.ROOT);
        }
    }
    enum Section { TRACKS, ALBUMS, FAVORITES, RANDOM, ALBUM }
    boolean currentAdmin() throws Exception {
        // Avoid trusting a role cached by an earlier login after an account change.
        JSONObject account = api("getUser","username",user).getJSONObject("user");
        return user.equals(account.optString("username","")) && Boolean.TRUE.equals(account.opt("adminRole"));
    }
    List<Item> browse(Section section, String query, int offset) throws Exception {
        JSONArray rows;
        String from = Integer.toString(offset), n = Integer.toString(PAGE);
        switch(section) {
            case ALBUMS:
                rows = api("getAlbumList2","type","newest","size",n,"offset",from)
                        .getJSONObject("albumList2").optJSONArray("album");
                break;
            case FAVORITES:
                rows = api("getStarred2").getJSONObject("starred2").optJSONArray("song");
                break;
            case RANDOM:
                rows = api("getRandomSongs","size",n).getJSONObject("randomSongs").optJSONArray("song");
                break;
            case ALBUM:
                rows = api("getAlbum","id",query).getJSONObject("album").optJSONArray("song");
                break;
            default:
                rows = api("search3","query",query.isEmpty() ? "\"\"" : query,
                        "artistCount","0","albumCount","0","songCount",n,"songOffset",from)
                        .getJSONObject("searchResult3").optJSONArray("song");
        }
        ArrayList<Item> result = new ArrayList<>();
        if (rows != null) for (int i=0; i<rows.length(); i++)
            result.add(new Item(rows.getJSONObject(i),section == Section.ALBUMS));
        return result;
    }
    String stream(Item item, boolean transcode) {
        return transcode ? url("stream","id",item.id,"format","mp3","maxBitRate","256")
                         : url("stream","id",item.id,"format","raw");
    }
    Bitmap cover(Item item, int px) throws Exception {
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
        JSONArray all = api("getLyricsBySongId","id",item.id).getJSONObject("lyricsList").optJSONArray("structuredLyrics");
        return Lyrics.parse(all,item.duration);
    }
}
