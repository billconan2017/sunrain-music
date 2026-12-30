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
    private static String tailPage;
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
            } else if (path.equals("/api/song")) {
                check("Bearer unneeded".equals(getRequestProperty("X-ND-Authorization")));
                check(query.contains("missing=false") && query.contains("_sort=title&_order=ASC"));
                check(!query.contains("unneeded") && !query.contains("u="));
            } else if (path.startsWith("/studio/api/")) {
                check("Bearer unneeded".equals(getRequestProperty("X-ND-Authorization")));
                check(query==null);
                if (path.equals("/studio/api/genres")) {
                    check(getRequestMethod().equals("GET") && request.size()==0);
                } else {
                    check(path.equals("/studio/api/lyrics/report") && getRequestMethod().equals("POST"));
                    check("application/json".equals(getRequestProperty("Content-Type")));
                    String body=request.toString(StandardCharsets.UTF_8);
                    check(body.equals("{\"id\":\"甲\"}") || body.equals("{\"id\":\"b\"}"));
                }
            } else {
                check(getRequestProperty("X-ND-Authorization")==null);
                check(query.contains("u=%E6%B5%8B+%2B%26") && query.contains("s=abc&t=def"));
                check(!query.contains(PASS));
            }
            return code;
        }
        @Override public InputStream getInputStream() {
            String data=tailPage!=null && query!=null && query.contains("songOffset=300")?tailPage:payload;
            return new ByteArrayInputStream(data.getBytes(StandardCharsets.UTF_8));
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
        payload="[{\"id\":\"甲\",\"title\":\"乙\",\"sunrainCoverArt\":\"al-a\",\"starred\":true,"
                +"\"participants\":{\"composer\":[{\"name\":\"丙\"}]}},{\"id\":\"b\",\"hasCoverArt\":true}]";
        java.util.List<Library.Item> page=api.browse(TRACKS,"",0);
        check(query.endsWith("_start=0&_end=60") && page.size()==2);
        check(page.get(0).art.equals("al-a") && page.get(0).favorite && page.get(0).composer.equals("丙"));
        check(page.get(1).art.equals("mf-b") && !page.get(1).favorite);
        api.browse(TRACKS,"a+b&c",60);
        check(query.endsWith("_start=60&_end=120&title=a%2Bb%26c"));
        api.browse(TRACKS,"a+b&c",60,"+x &c");
        check(query.endsWith("_start=60&_end=120&title=a%2Bb%26c&sunrainGenre=%2Bx+%26c"));
        check(api.nativeAccess());
        payload="{\"genres\":[{\"id\":\"+x &c\",\"name\":\"甲\",\"count\":123}]}";
        Library.Genre genre=api.genres().get(0);
        check(genre.id.equals("+x &c") && genre.name.equals("甲") && genre.count==123);
        payload="{\"ok\":false,\"scope\":\"library\"}";
        try { api.reportLyrics("甲"); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.API && !api.reported("甲")); }
        payload="{\"ok\":true,\"scope\":\"personal\"}";
        check(!api.reportLyrics("甲") && api.reported("甲") && api.lyrics(page.get(0)).text.isEmpty());
        payload="{\"ok\":true,\"scope\":\"library\"}";
        check(api.reportLyrics("b") && api.reported("b"));
        code=401;
        try { api.browse(TRACKS,"",60); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.REFRESH); }
        code=200;
        api=new Library(SERVER,api.session());
        check(!api.nativeAccess());
        try { api.genres(); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.EXPIRED); }
        try { api.reportLyrics("甲"); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.EXPIRED && !api.reported("甲")); }
        try { api.browse(TRACKS,"",0,"x"); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.REFRESH); }
        StringBuilder rows=new StringBuilder();
        for (int i=0;i<300;i++) {
            if (i>0) rows.append(',');
            rows.append(String.format(java.util.Locale.ROOT,"{\"id\":\"%d\",\"title\":\"Z%03d\"}",i,299-i));
        }
        success("\"searchResult3\":{\"song\":[{\"id\":\"x\",\"title\":\"A\"}]}");
        tailPage=payload;
        success("\"searchResult3\":{\"song\":["+rows+"]}");
        page=api.browse(TRACKS,"",0);
        check(page.size()==60 && page.get(0).title.equals("A") && page.get(59).title.equals("Z058"));
        check(api.browse(TRACKS,"",60).get(0).title.equals("Z059"));
        check(api.browse(TRACKS,"",300).size()==1);
        tailPage=null;
        api.refreshIndex();
        String songs="{\"song\":[{\"id\":\"a &b\",\"title\":\"测试\",\"duration\":42,\"suffix\":\"flac\",\"coverArt\":\"c1\"}]}";
        success("\"searchResult3\":"+songs);
        Library.Item item=api.browse(TRACKS,"",0).get(0);
        check(path.equals("/rest/search3.view") && query.contains("query=%22%22"));
        check(item.title.equals("测试") && item.duration==42 && item.format.equals("FLAC"));
        api.browse(TRACKS,"a+b&c",60);
        check(query.contains("query=a%2Bb%26c") && query.contains("songOffset=60"));
        check(api.stream(item,false).endsWith("id=a+%26b&format=raw"));
        check(api.stream(item,true).endsWith("format=mp3&maxBitRate=256"));
        success("\"song\":{\"id\":\"a &b\",\"title\":\"甲\"}");
        check(api.song("a &b").title.equals("甲") && path.equals("/rest/getSong.view"));
        try { api.song("missing"); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.API); }
        api.favorite(item,true);
        check(path.equals("/rest/star.view") && query.endsWith("&id=a+%26b") && item.favorite);
        code=503;
        try { api.favorite(item,false); throw new AssertionError(); }
        catch (Library.Error ex) { check(item.favorite); }
        code=200;
        api.favorite(item,false);
        check(path.equals("/rest/unstar.view") && !item.favorite);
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
        check(timed.seekTime(0,0)==100 && timed.seekTime(2,0)==100 && timed.seekTime(4,0)==400);
        check(timed.seekTime(-1,0)==-1 && timed.seekTime(timed.text.length(),0)==-1);
        check(timed.seekTime(4,-500)==0 && timed.seekTime(4,500)==900);
        check(timed.seekTime(4,Integer.MAX_VALUE)==Integer.MAX_VALUE);
        check(timed.text.substring(timed.begin(0),timed.end(0)).equals("甲\n乙"));
        check(timed.text.substring(timed.begin(1),timed.end(1)).equals("丙") && timed.lineAt(399)==0);
        for (String bad : new String[]{"0","42000","-2","null","false","1.5","\"甲\""}) {
            success("\"lyricsList\":{\"structuredLyrics\":[{\"synced\":true,\"line\":["
                    +"{\"start\":100,\"value\":\"甲\"},{\"start\":"+bad+",\"value\":\"乙\"}]}]}");
            Lyrics plain = api.lyrics(item);
            check(!plain.synced() && plain.text.equals("甲\n乙") && plain.lineAt(4000)==-1);
            check(plain.seekTime(1,0)==-1);
        }
        api.refreshIndex();
        payload="{\"subsonic-response\":{\"status\":\"failed\",\"error\":{\"code\":40}}}";
        try { api.browse(TRACKS,"",0); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.EXPIRED); }
        code=401;
        try { Library.login(SERVER,NAME,PASS); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.WRONG_LOGIN); }
        code=503;
        try { api.browse(FAVORITES,"",0); throw new AssertionError(); }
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
        api.close();
        try { api.browse(TRACKS,"",0); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.EXPIRED); }
        try { api.favorite(item,true); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.EXPIRED); }
        check(new Library.Bookmark("甲","乙",-1).position==0);
        System.out.println("Library mock checks passed: "+count);
    }
}
