package cn.sunrain.music;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import org.json.JSONObject;
import static cn.sunrain.music.Library.Section.*;

/** Only in-memory connections. No sockets, accounts or music needed. */
public final class LibraryTest {
    private static final String SERVER="https://fixture.invalid";
    private static final String NAME="测 +&"+UUID.randomUUID();
    private static final String PASS=UUID.randomUUID().toString();
    private static int count;
    private static String payload="", path="", query="";
    private static int code=200;
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Failed check "+(count+1));
        count++;
    }
    private static class Connection extends HttpURLConnection {
        final ByteArrayOutputStream request=new ByteArrayOutputStream();
        Connection(URL url) { super(url); }
        @Override public void connect() {}
        @Override public void disconnect() {}
        @Override public boolean usingProxy() { return false; }
        @Override public OutputStream getOutputStream() { return request; }
        @Override public int getResponseCode() {
            check(!getInstanceFollowRedirects() && !getUseCaches());
            check(url.getHost().equals("fixture.invalid"));
            path=url.getPath();
            query=url.getQuery();
            if (path.equals("/auth/login")) {
                JSONObject login=new JSONObject(request.toString(StandardCharsets.UTF_8));
                check(getRequestMethod().equals("POST"));
                check(NAME.equals(login.getString("username")) && PASS.equals(login.getString("password")));
            } else {
                check(query.contains("u=%E6%B5%8B+%2B%26") && query.contains("s=abc&t=def"));
                check(!query.contains(PASS));
            }
            return code;
        }
        @Override public InputStream getInputStream() {
            return new ByteArrayInputStream(payload.getBytes(StandardCharsets.UTF_8));
        }
    }
    private static void success(String data) {
        payload="{\"subsonic-response\":{\"status\":\"ok\","+data+"}}";
    }
    public static void main(String[] args) throws Exception {
        URL.setURLStreamHandlerFactory(protocol -> new URLStreamHandler() {
            @Override protected URLConnection openConnection(URL u) { return new Connection(u); }
        });
        for (String bad : new String[]{"ftp://test","server:8000","https://user@test","https://test?u=abc","https://test#secret"}) {
            try { Library.address(bad); throw new AssertionError(); }
            catch (Library.Error expected) { check(expected.issue==Library.Issue.ADDRESS); }
        }
        check(Library.address("  "+SERVER+"/app/ ").equals(SERVER));
        payload=new JSONObject().put("username",NAME).put("subsonicSalt","abc")
                .put("subsonicToken","def").put("token","unneeded").toString();
        Library api=Library.login(SERVER,NAME,PASS);
        check(!api.session().toString().contains(PASS) && !api.session().toString().contains("unneeded"));
        String songs="{\"song\":[{\"id\":\"a &b\",\"title\":\"测试\",\"duration\":42,\"suffix\":\"flac\",\"coverArt\":\"c1\"}]}";
        success("\"searchResult3\":"+songs);
        Library.Item item=api.browse(TRACKS,"",0).get(0);
        check(path.equals("/rest/search3.view") && query.contains("query=%22%22"));
        check(item.title.equals("测试") && item.duration==42 && item.format.equals("FLAC"));
        api.browse(TRACKS,"a+b&c",60);
        check(query.contains("query=a%2Bb%26c") && query.contains("songOffset=60"));
        check(api.stream(item,false).endsWith("id=a+%26b&format=raw"));
        check(api.stream(item,true).endsWith("format=mp3&maxBitRate=256"));
        success("\"albumList2\":{\"album\":[{\"id\":\"a\",\"name\":\"专辑\",\"songCount\":1}]}");
        check(api.browse(ALBUMS,"",0).get(0).count==1 && path.equals("/rest/getAlbumList2.view"));
        success("\"album\":"+songs);
        check(api.browse(ALBUM,"a",0).size()==1 && path.equals("/rest/getAlbum.view"));
        success("\"randomSongs\":"+songs);
        check(api.browse(RANDOM,"",0).size()==1 && path.equals("/rest/getRandomSongs.view"));
        success("\"starred2\":{}");
        check(api.browse(FAVORITES,"",0).isEmpty() && path.equals("/rest/getStarred2.view"));
        success("\"lyricsList\":{\"structuredLyrics\":[{\"line\":[{\"value\":\"1\"},{\"value\":\"2\"}]}]}");
        check(api.lyrics(item).text.equals("1\n2") && path.equals("/rest/getLyricsBySongId.view"));
        success("\"lyricsList\":{}");
        check(api.lyrics(item).text.isEmpty());
        success("\"user\":{\"username\":\""+NAME+"\"}");
        check(!api.currentAdmin());
        success("\"user\":{\"username\":\"甲\",\"adminRole\":true}");
        check(!api.currentAdmin());
        success("\"user\":{\"username\":\""+NAME+"\",\"adminRole\":true}");
        check(api.currentAdmin());
        success("\"user\":{\"username\":\""+NAME+"\",\"adminRole\":\"true\"}");
        check(!api.currentAdmin());
        Library.Item credits = new Library.Item(new JSONObject("{\"id\":\"甲\",\"displayComposer\":\"甲\",\"displayAlbumArtist\":\"乙\"}"),false);
        check(credits.composer.equals("甲") && credits.albumArtist.equals("乙"));
        credits = new Library.Item(new JSONObject("{\"id\":\"甲\",\"albumArtists\":[{\"name\":\"乙\"}],\"contributors\":["
                +"{\"role\":\"lyricist\",\"artist\":{\"name\":\"乙\"}},{\"role\":\"Composer\",\"artist\":{\"name\":\"丙\"}}]}"),false);
        check(credits.composer.equals("丙") && credits.albumArtist.equals("乙"));
        success("\"lyricsList\":{\"structuredLyrics\":[{\"line\":[{\"value\":\"甲\"}]},"
                +"{\"synced\":true,\"offset\":100,\"line\":[{\"start\":200,\"value\":\"甲\"},"
                +"{\"start\":200,\"value\":\"乙\"},{\"start\":500,\"value\":\"丙\"}]}]}");
        Lyrics timed = api.lyrics(item);
        check(timed.synced() && timed.lineAt(99)==-1 && timed.lineAt(100)==0 && timed.lineAt(400)==1);
        check(timed.text.substring(timed.begin(0),timed.end(0)).equals("甲\n乙"));
        check(timed.text.substring(timed.begin(1),timed.end(1)).equals("丙") && timed.lineAt(399)==0);
        for (String bad : new String[]{"0","42000","-2","null","false","1.5","\"甲\""}) {
            success("\"lyricsList\":{\"structuredLyrics\":[{\"synced\":true,\"line\":["
                    +"{\"start\":100,\"value\":\"甲\"},{\"start\":"+bad+",\"value\":\"乙\"}]}]}");
            Lyrics plain = api.lyrics(item);
            check(!plain.synced() && plain.text.equals("甲\n乙") && plain.lineAt(4000)==-1);
        }
        payload="{\"subsonic-response\":{\"status\":\"failed\",\"error\":{\"code\":40}}}";
        try { api.browse(TRACKS,"",0); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.EXPIRED); }
        code=401;
        try { Library.login(SERVER,NAME,PASS); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.WRONG_LOGIN); }
        code=503;
        try { api.browse(ALBUMS,"",0); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.HTTP && ex.code==503); }
        code=200;
        payload="{\"subsonic-response\":{\"status\":\"failed\",\"error\":{\"code\":70}}}";
        try { api.browse(TRACKS,"",0); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.API && ex.code==70); }
        try { Library.login(SERVER,NAME,""); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.EMPTY_LOGIN); }
        success("\"searchResult3\":{\"song\":[{\"id\":\"no-tags\"}]}");
        Library.Item bare=api.browse(TRACKS,"",0).get(0);
        check(bare.artist.isEmpty() && bare.title.isEmpty());
        System.out.println("Library mock checks passed: "+count);
    }
}
