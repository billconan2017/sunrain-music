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
    private static JSONObject mineRequest;
    private static int code=200;
    private static String tailPage;
    private static final String MV="0123456789abcdef0123456789abcdef";
    private static final int STREAM_SIZE=1024*1024+31;
    private static int ranges;
    private static boolean invalidRange;
    private static Library.BrowseRequest interrupt;
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Failed check "+(count+1));
        count++;
    }
    private static class Connection extends HttpURLConnection {
        int start,end;
        final ByteArrayOutputStream request=new ByteArrayOutputStream();
        Connection(URL url) { super(url); }
        @Override public void connect() {}
        @Override public void disconnect() {}
        @Override public boolean usingProxy() { return false; }
        @Override public OutputStream getOutputStream() { return request; }
        @Override public int getResponseCode() {
            if (interrupt!=null) { interrupt.cancel(); interrupt=null; }
            check(!getInstanceFollowRedirects() && !getUseCaches());
            check(url.getHost().equals("fixture.invalid"));
            path=url.getPath();
            query=url.getQuery();
            if (path.equals("/auth/login")) {
                JSONObject login=new JSONObject(request.toString(StandardCharsets.UTF_8));
                check(getRequestMethod().equals("POST"));
                check(NAME.equals(login.getString("username")) && PASS.equals(login.getString("password")));
                check(getRequestProperty("Origin")==null);
            } else if (path.endsWith("/api/register")) {
                check(query==null && getRequestMethod().equals("POST"));
                check(getRequestProperty("X-ND-Authorization")==null);
                check("application/json".equals(getRequestProperty("Content-Type")));
                check((SERVER+(url.getPort()==-1?"":":"+url.getPort())).equals(getRequestProperty("Origin")));
                check(request.toString(StandardCharsets.UTF_8).equals(new JSONObject()
                    .put("username","新听众").put("password",PASS.substring(0,6)).toString()));
            } else if (path.equals("/api/song")) {
                check("Bearer unneeded".equals(getRequestProperty("X-ND-Authorization")));
                check(query.contains("missing=false") && query.contains("_sort=title&_order=ASC"));
                check(!query.contains("unneeded") && !query.contains("u="));
            } else if (path.startsWith("/studio/api/")) {
                check("Bearer unneeded".equals(getRequestProperty("X-ND-Authorization")));
                if (path.equals("/studio/api/videos/"+MV+"/stream")) {
                    check(query==null);
                    return rangeStatus();
                } else if (path.equals("/studio/api/artists") || path.equals("/studio/api/videos")) {
                    check("GET".equals(getRequestMethod()) && query.contains("_start=") && query.contains("_end="));
                } else if (path.equals("/studio/api/genres")) {
                    check(query==null);
                    check(getRequestMethod().equals("GET") && request.size()==0);
                } else if (path.equals("/studio/api/mine")) {
                    check(query==null || (!query.contains("unneeded") && !query.contains("u=")));
                    if (getRequestMethod().equals("POST")) {
                        check(query==null && "application/json".equals(getRequestProperty("Content-Type")));
                        mineRequest=new JSONObject(request.toString(StandardCharsets.UTF_8));
                    } else {
                        check(getRequestMethod().equals("GET") && request.size()==0);
                        mineRequest=null;
                    }
                } else {
                    check(query==null);
                    check(path.equals("/studio/api/lyrics/report") && getRequestMethod().equals("POST"));
                    check("application/json".equals(getRequestProperty("Content-Type")));
                    String body=request.toString(StandardCharsets.UTF_8);
                    check(body.equals("{\"id\":\"甲\"}") || body.equals("{\"id\":\"b\"}"));
                }
            } else {
                check(getRequestProperty("X-ND-Authorization")==null);
                check(query.contains("u=%E6%B5%8B+%2B%26") && query.contains("s=abc&t=def"));
                check(!query.contains(PASS));
                if (path.equals("/rest/stream.view")) return rangeStatus();
            }
            return code;
        }
        private int rangeStatus() {
            check(getRequestProperty("Accept-Encoding").equals("identity"));
            String[] bytes=getRequestProperty("Range").substring(6).split("-");
            start=Integer.parseInt(bytes[0]);
            end=Integer.parseInt(bytes[1]);
            check(start>=0 && end>=start && end<STREAM_SIZE);
            ranges++;
            return code==200?206:code;
        }
        @Override public String getHeaderField(String name) {
            if (name.equals("Content-Range"))
                return "bytes "+(invalidRange?start+1:start)+"-"+end+"/"+STREAM_SIZE;
            if (name.equals("ETag")) return "fixture";
            return null;
        }
        @Override public InputStream getInputStream() {
            if (getRequestProperty("Range")!=null) {
                byte[] data=new byte[end-start+1];
                for(int i=0;i<data.length;i++) data[i]=(byte)(start+i);
                return new ByteArrayInputStream(data);
            }
            String data=tailPage!=null && query!=null && query.contains("songOffset=300")?tailPage:payload;
            return new ByteArrayInputStream(data.getBytes(StandardCharsets.UTF_8));
        }
    }
    private static void success(String data) {
        payload="{\"subsonic-response\":{\"status\":\"ok\","+data+"}}";
    }
    private static void personalTests(Library api) throws Exception {
        payload="{\"genres\":[{\"id\":\"source:01 华语歌手\",\"name\":\"华语歌手\",\"count\":300}]}";
        Library.Genre folder=new Library.BrowseRequest().run(api::genres).get(0);
        check(folder.id.equals("source:01 华语歌手") && folder.name.equals("华语歌手"));
        Library.BrowseRequest loading=interrupt=new Library.BrowseRequest();
        try { loading.run(api::genres); throw new AssertionError(); }
        catch (InterruptedIOException expected) { check(interrupt==null && api.nativeAccess()); }
        payload="[]";
        api.browse(TRACKS,"",0,folder.id);
        check(query.endsWith("&sunrainGenre=source%3A01+%E5%8D%8E%E8%AF%AD%E6%AD%8C%E6%89%8B"));
        payload="{\"favorites\":[\"b\"],\"recent\":[\"b\",\"a\"],"
                +"\"lists\":[{\"id\":7,\"name\":\"车载\",\"ids\":[\"a\",\"b\"]}]}";
        Library.Mine mine=new Library.BrowseRequest().run(api::mine);
        check(query==null && mineRequest==null && mine.favorites.equals(java.util.List.of("b")));
        check(mine.recent.equals(java.util.List.of("b","a")) && mine.lists.size()==1);
        Library.Playlist list=mine.lists.get(0);
        check(list.id==7 && list.name.equals("车载") && list.ids.equals(java.util.List.of("a","b")));
        payload="{\"songs\":[{\"id\":\"b\",\"title\":\"Z\",\"starred\":true},"
                +"{\"id\":\"a\",\"title\":\"A\",\"hasCoverArt\":true}],\"total\":62}";
        java.util.List<Library.Item> songs=api.mineSongs("list",7,60);
        check(query.equals("view=list&list=7&_start=60&_end=120"));
        check(songs.size()==2 && songs.get(0).id.equals("b") && songs.get(0).favorite);
        check(songs.get(1).art.equals("mf-a") && !songs.get(1).favorite);
        check(api.mineSongs("favorites",0,0).get(1).favorite && query.equals("view=favorites&_start=0&_end=60"));
        check(api.mineSongs("recent",0,0).get(0).id.equals("b") && query.equals("view=recent&_start=0&_end=60"));
        payload="{\"ok\":true}";
        api.createPlaylist(" 车载 ","");
        check(mineRequest.getString("action").equals("new") && mineRequest.getString("name").equals("车载")
                && mineRequest.opt("id")==null);
        api.createPlaylist("歌".repeat(48),"a");
        check(mineRequest.getString("id").equals("a") && mineRequest.getString("name").length()==48);
        for (String bad:new String[]{"  ","歌".repeat(49)}) {
            try { api.createPlaylist(bad,null); throw new AssertionError(); }
            catch (Library.Error e) { check(e.issue==Library.Issue.API); }
        }
        for (boolean add:new boolean[]{true,false}) {
            api.changePlaylist(7,"b",add);
            check(mineRequest.getString("action").equals(add?"add":"remove"));
            check(mineRequest.opt("list") instanceof Number && mineRequest.optInt("list")==7);
            check(mineRequest.getString("id").equals("b"));
        }
        api.played("a");
        check(mineRequest.getString("action").equals("played") && mineRequest.getString("id").equals("a"));
        payload="{\"ok\":false}";
        try { api.played("b"); throw new AssertionError(); }
        catch (Library.Error e) { check(e.issue==Library.Issue.API); }
        code=404;
        try { api.mine(); throw new AssertionError(); }
        catch (Library.Error e) { check(e.issue==Library.Issue.HTTP && e.code==404 && api.nativeAccess()); }
        code=200;
    }
    private static void mediaTests(Library api,Library.Item audio) throws Exception {
        // Phone video dimensions use the window, with no 112dp player bar deduction.
        check(java.util.Arrays.equals(VideoSession.frame(1920,1080,800,450),new int[]{800,450}));
        check(java.util.Arrays.equals(VideoSession.frame(1920,1080,800,360),new int[]{640,360}));
        check(java.util.Arrays.equals(VideoSession.frame(1920,1080,360,800),new int[]{360,203}));
        check(java.util.Arrays.equals(VideoSession.frame(1080,1920,360,800),new int[]{360,640}));
        check(java.util.Arrays.equals(VideoSession.frame(1080,1920,800,360),new int[]{203,360}));
        check(java.util.Arrays.equals(VideoSession.frame(640,480,800,360),new int[]{480,360}));
        check(java.util.Arrays.equals(VideoSession.frame(1920,1080,0,360),new int[]{0,0}));
        for (int[] clip:new int[][]{{3840,2160},{480,640},{2048,858},{720,720},{1080,1920}})
            for (int[] viewport:new int[][]{{1080,2400},{2400,1080},{2304,1080},{768,1024},{1920,928}}) {
                int[] image=VideoSession.frame(clip[0],clip[1],viewport[0],viewport[1]);
                check(image[0]<=viewport[0] && image[1]<=viewport[1]);
                check(image[0]==viewport[0] || image[1]==viewport[1]);
                check(Math.abs(image[0]*clip[1]-image[1]*clip[0])<=Math.max(clip[0],clip[1])/2);
            }
        VideoSession.Output output=new VideoSession.Output();
        check(!output.shouldPlay(true));
        output.attach();
        check(!output.shouldPlay(false));
        output.detach(); // Preparation completed without a surface.
        check(!output.shouldPlay(true));
        output.attach();
        check(output.shouldPlay(true));
        output.detach(); // Rotate during playback.
        check(!output.shouldPlay(true));
        output.attach();
        check(output.shouldPlay(true));
        output.toggle(); // Rotate after pausing.
        output.detach();
        output.attach();
        check(!output.shouldPlay(true));
        output.toggle();
        check(output.shouldPlay(true));
        VideoSession session=new VideoSession();
        check(session.request()==0 && !session.current(0));
        session.resume();
        int matching=session.request();
        check(session.current(matching));
        int selected=session.request();
        check(session.current(selected) && !session.current(matching));
        session.pause();
        check(!session.current(selected) && session.request()==0);
        session.resume();
        check(!session.current(selected) && !session.current(0));
        check(session.current(session.request()));
        payload="{\"artists\":[{\"id\":\"a &b\",\"name\":\"甲\",\"count\":12,\"coverArt\":\"mf-123\",\"initial\":\"J\"}]}";
        Library.Item artist=api.browse(ARTISTS,"甲 &",60,"","","#").get(0);
        check(artist.kind==ARTISTS && artist.songs==12 && artist.title.equals("甲") && artist.art.equals("mf-123"));
        check(query.equals("title=%E7%94%B2+%26&_start=60&_end=120&initial=%23"));
        payload="[]";
        api.browse(TRACKS,"",0,"pop",artist.id);
        check(query.endsWith("&sunrainGenre=pop&sunrainArtist=a+%26b"));
        payload="{\"videos\":[{\"id\":\""+MV+"\",\"title\":\"test\",\"artist\":\"A\",\"size\":4294967296}]}";
        Library.Item clip=api.videosFor(audio).get(0);
        check(clip.kind==VIDEOS && clip.size==4294967296L && query.endsWith("&song=%E7%94%B2"));
        check(api.videoStream(clip).equals(SERVER+"/studio/api/videos/"+MV+"/stream"));
        check(clip.art.isEmpty() && api.cover(clip,144)==null);
        String posterId="56696430"+MV.substring(8);
        String poster="{\"videos\":[{\"id\":\""+posterId+"\",\"coverArt\":";
        payload=poster+"\"mf-"+posterId+"\"}]}";
        Library.Item withArt=api.browse(VIDEOS,"",0).get(0);
        check(withArt.art.equals("mf-"+posterId));
        // Stop before android.graphics decoding. The in-memory connection
        // verifies the host, credentials and redirect policy of this request.
        code=404;
        try { api.cover(withArt,144); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.HTTP); }
        finally { code=200; }
        check(path.equals("/rest/getCoverArt.view") && query.endsWith("&id=mf-"+posterId+"&size=144&square=true"));
        payload=poster+"\""+posterId+"\"}]}";
        check(api.videosFor(audio).get(0).art.equals(withArt.art));
        for (String invalid:new String[]{"null","\"\"","\"mf-"+MV+"\"","\"mf-"+posterId.substring(8)+"\"","\"https://fixture.invalid/art\""}) {
            payload=poster+invalid+"}]}";
            check(api.browse(VIDEOS,"",0).get(0).art.isEmpty());
        }
        api.browse(VIDEOS,"+&",0);
        check(query.equals("title=%2B%26&_start=0&_end=60"));
        payload="{\"videos\":[{\"id\":\"../../private\"}]}";
        try { api.browse(VIDEOS,"",0); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.API); }
        try { api.videoStream(artist); throw new AssertionError(); }
        catch (Library.Error ex) { check(ex.issue==Library.Issue.API); }
        File parent=new File(System.getProperty("sunrain.testRoot","build"));
        File root=java.nio.file.Files.createTempDirectory(parent.toPath(),"cache-test-").toFile();
        File audioDir=new File(root,"a"),videoDir=new File(root,"v");
        RangeStore songs=new RangeStore(audioDir,RangeStore.MIB),videos=new RangeStore(videoDir,2*RangeStore.MIB);
        byte[] buffer=new byte[32];
        try (RangeReader src=new RangeReader(api,clip,videos)) {
            check(src.size()==STREAM_SIZE && ranges==1);
            check(src.readAt(253,buffer,1,7)==7 && buffer[1]==-3 && buffer[7]==3);
            check(src.readAt(0,buffer,0,1)==1 && ranges==2);
            check(src.readAt(STREAM_SIZE-2,buffer,0,30)==2 && ranges==3);
            check(src.readAt(STREAM_SIZE,buffer,0,1)==-1 && videos.used()==STREAM_SIZE);
        }
        try (RangeReader src=new RangeReader(api,clip,new RangeStore(videoDir,2*RangeStore.MIB))) {
            check(src.readAt(9,buffer,0,8)==8 && ranges==4 && buffer[0]==9);
        }
        try (RangeReader src=new RangeReader(api,audio,songs)) {
            check(src.readAt(0,buffer,0,2)==2 && ranges==6 && songs.used()==512*1024);
            check(src.readAt(524288,buffer,0,2)==2 && songs.used()==RangeStore.MIB);
            check(src.readAt(0,buffer,0,2)==2 && ranges==7);
            check(src.readAt(STREAM_SIZE-1,buffer,0,2)==1 && songs.used()==524288+31);
            check(src.readAt(0,buffer,0,2)==2 && ranges==8);
        }
        for (File block:audioDir.listFiles()) check(block.getName().matches("[0-9a-f]+-[0-9]+\\.bin"));
        for (File block:videoDir.listFiles()) check(block.getName().matches("[0-9a-f]+-[0-9]+\\.bin"));
        int previous=songs.generation();
        songs.clear();
        songs.write("old",buffer,4,previous);
        check(songs.used()==0 && videos.used()==STREAM_SIZE);
        videos.resize(0);
        check(videos.used()==0);
        invalidRange=true;
        try (RangeReader src=new RangeReader(api,clip,videos)) { src.size(); throw new AssertionError(); }
        catch (IOException expected) { check(videos.used()==0); }
        invalidRange=false;
        code=403;
        try { api.browse(VIDEOS,"",0); throw new AssertionError(); }
        catch (Library.Error denied) { check(denied.code==403 && api.nativeAccess()); }
        code=401;
        try (RangeReader src=new RangeReader(api,audio,songs)) {
            try { src.size(); throw new AssertionError(); }
            catch (Library.Error expired) { check(src.rejected() && Library.expired(expired)); }
        }
        try (RangeReader src=new RangeReader(api,clip,videos)) { src.size(); throw new AssertionError(); }
        catch (Library.Error expired) { check(expired.issue==Library.Issue.EXPIRED && !api.nativeAccess()); }
        code=200;
        check(audioDir.delete() && videoDir.delete() && root.delete());
        payload=new JSONObject().put("username",NAME).put("subsonicSalt","abc")
                .put("subsonicToken","def").put("token","unneeded").toString();
        api.authorize(PASS);
        check(api.nativeAccess() && !api.session().toString().contains("unneeded"));
    }
    private static void loginRecovery(Library api) throws Exception {
        String auth=payload;
        JSONObject stored=api.session();
        for (Library.Section section:new Library.Section[]{TRACKS,FAVORITES,RANDOM}) {
            Library restored=new Library(SERVER,stored);
            check(!restored.nativeAccess() && NAME.equals(restored.user));
            for (int status:new int[]{40,41,401,403}) {
                code=status>=400?status:200;
                payload="{\"subsonic-response\":{\"status\":\"failed\",\"error\":{\"code\":"+status+"}}}";
                try { restored.browse(section,"",0); throw new AssertionError(); }
                catch (Library.Error rejected) {
                    check(Library.retry(rejected,false)==Library.Retry.LOGIN);
                    check(Library.retry(rejected,true)==Library.Retry.LOGIN);
                }
            }
            code=200;
            payload=auth;
            restored.close();
            Library fresh=Library.login(restored.base,restored.user,PASS);
            payload="[{\"id\":\"restored\"}]";
            check(fresh.browse(TRACKS,"",0).get(0).id.equals("restored"));
        }
        payload=auth;
        Library saved=new Library(SERVER,stored);
        try { saved.browse(ARTISTS,"",0); throw new AssertionError(); }
        catch (Library.Error absent) { check(Library.retry(absent,true)==Library.Retry.VERIFY); }
        long previous=saved.authRevision();
        saved.authorize(PASS);
        check(saved.nativeAccess() && saved.authRevision()!=previous);
        code=401;
        try { saved.browse(RANDOM,"",0); throw new AssertionError(); }
        catch (Library.Error rejected) { check(saved.nativeAccess() && Library.retry(rejected,false)==Library.Retry.LOGIN); }
        code=503;
        try { saved.browse(TRACKS,"",0); throw new AssertionError(); }
        catch (Library.Error down) { check(Library.retry(down,false)==Library.Retry.RELOAD); }
        check(Library.retry(new SocketTimeoutException(),false)==Library.Retry.RELOAD);
        code=200;
        payload=auth;
    }
    private static void televisionChecks(Library api) throws Exception {
        check(TvPolicy.enabled(false,true,true,true,false));       // Android TV
        check(TvPolicy.enabled(false,false,false,true,false));     // generic box
        check(TvPolicy.enabled(false,false,true,true,true));       // manual mode
        check(!TvPolicy.enabled(false,false,true,true,false));     // phone landscape
        check(!TvPolicy.enabled(true,true,false,true,true));       // car wins
        // A five-tab strip wraps in either direction, even across repeated laps.
        for (int step:new int[]{1,-1}) {
            int at=0;
            for (int i=1;i<=50;i++) {
                at=TvPolicy.next(at,5,step,j -> true);
                check(at==Math.floorMod(step*i,5));
            }
        }
        check(TvPolicy.next(0,6,-1,i -> i==0 || i==3)==3);
        check(TvPolicy.next(3,6,1,i -> i==0 || i==3)==0);
        check(TvPolicy.next(1,4,1,i -> i==1)==1);
        check(TvPolicy.next(0,1,-1,i -> false)==0);
        check(TvPolicy.next(0,2,1,i -> true)==1 && TvPolicy.next(1,2,1,i -> true)==0);
        TvPolicy.Horizontal keys=new TvPolicy.Horizontal();
        check(keys.move(1,true,0,1000));         // initial down
        check(!keys.move(1,false,0,1010));       // up on the newly focused button
        check(keys.move(1,true,0,1020));         // rapid second tap
        check(keys.move(1,true,1,1320));         // long press
        check(!keys.move(1,true,2,1340));        // hardware burst
        check(keys.move(1,true,3,1420));
        check(!keys.move(1,false,3,1610));       // release after a repeat
        check(keys.move(-1,true,0,1611));
        int selected=0;
        for (int i=0;i<=49;i++) {
            if (keys.move(1,true,i,2000+20*i))
                selected=TvPolicy.next(selected,5,1,j -> true);
        }
        check(selected==0); // 10 moves at 100 ms, two complete laps
        for (int visible:new int[]{3,6,8,12}) {
            // Simulate a held down key. A response taking one screen of
            // movement still arrives before the footer on both page changes.
            int loaded=60,arrival=-1,fetches=0;
            for (int last=visible-1;last<145;last++) {
                if (last==arrival) { loaded+=60; arrival=-1; }
                if (arrival<0 && last>=TvPolicy.prefetchAt(loaded,visible,true)) {
                    arrival=last+visible;
                    fetches++;
                }
                if (last>=loaded) throw new AssertionError("reached footer before next page");
            }
            check(fetches==2 && loaded==180);
            check(TvPolicy.prefetchAt(60,visible,false)==56);
        }
        TvPolicy playback=new TvPolicy();
        int ticket=playback.ticket();
        check(playback.allow(ticket,true) && !playback.allow(ticket,false));
        playback.cancel();
        check(!playback.allow(ticket,true)); // late shuffle reply after Home and re-entry
        check(playback.allow(playback.ticket(),true));
        for (int h:new int[]{180,213,310,342,504,590,749,1080,1432}) {
            for (int min:new int[]{60,68,90,102,136}) {
                int row=TvPolicy.rowHeight(h,min);
                check(row>=min && h/row==h/min && h%row<h/min);
            }
        }
        Library.BrowseRequest before=new Library.BrowseRequest();
        before.cancel();
        try { before.run(() -> { throw new AssertionError("ran cancelled page"); }); throw new AssertionError(); }
        catch (InterruptedIOException expected) { check(true); }
        Library.BrowseRequest during=interrupt=new Library.BrowseRequest();
        try { during.run(() -> api.browse(TRACKS,"",0)); throw new AssertionError(); }
        catch (InterruptedIOException expected) { check(interrupt==null); }
        check(new Library.BrowseRequest().run(() -> api.browse(TRACKS,"",0)).size()==2);
        check(api.browse(TRACKS,"",0).size()==2);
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
        String six=PASS.substring(0,6);
        for (String invalid:new String[]{six.substring(0,5),six+" "," "+six,six+"\u200B",PASS.repeat(4)}) {
            try { Library.register(SERVER,"新听众",invalid); throw new AssertionError(); }
            catch (Library.Error bad) { check(bad.issue==Library.Issue.REQUEST_PASSWORD); }
        }
        try { Library.register(SERVER,"bad name",six); throw new AssertionError(); }
        catch (Library.Error bad) { check(bad.issue==Library.Issue.REQUEST_NAME); }
        payload="{\"message\":\"accepted\"}";
        Library.register(SERVER+"/app/","新听众",six);
        check(path.equals("/api/register"));
        Library.register(SERVER+":8843/play/","新听众",six);
        check(path.equals("/play/api/register"));
        for (int status:new int[]{302,403,409,429}) {
            code=status;
            try { Library.register(SERVER,"新听众",six); throw new AssertionError(); }
            catch (Library.Error bad) { check(bad.issue==(status==409?Library.Issue.REQUEST_TAKEN:
                status==429?Library.Issue.REQUEST_LIMIT:Library.Issue.REQUEST_FAILED)); }
        }
        code=200;
        payload="{}";
        try { Library.register(SERVER,"新听众",six); throw new AssertionError(); }
        catch (Library.Error bad) { check(bad.issue==Library.Issue.REQUEST_FAILED); }
        payload=new JSONObject().put("username",NAME).put("subsonicSalt","abc")
                .put("subsonicToken","def").put("token","unneeded").toString();
        Library api=Library.login(SERVER,NAME,PASS);
        loginRecovery(api);
        check(!api.session().toString().contains(PASS) && !api.session().toString().contains("unneeded"));
        payload="[{\"id\":\"甲\",\"title\":\"乙\",\"sunrainCoverArt\":\"al-a\",\"starred\":true,"
                +"\"participants\":{\"composer\":[{\"name\":\"丙\"}]}},{\"id\":\"b\",\"hasCoverArt\":true}]";
        java.util.List<Library.Item> page=api.browse(TRACKS,"",0);
        check(query.endsWith("_start=0&_end=60") && page.size()==2);
        check(page.get(0).art.equals("al-a") && page.get(0).favorite && page.get(0).composer.equals("丙"));
        check(page.get(1).art.equals("mf-b") && !page.get(1).favorite);
        televisionChecks(api);
        mediaTests(api,page.get(0));
        check(!api.directoryFilters());
        payload=new JSONObject().put("username",NAME).put("subsonicSalt","abc")
                .put("subsonicToken","def").put("token","unneeded").put("directoryFilters",1).toString();
        Library modern=Library.login(SERVER,NAME,PASS);
        check(modern.directoryFilters());
        personalTests(modern);
        payload="{\"artists\":[{\"id\":\"band\",\"name\":\"Band\",\"artist_type\":\"band\"}]}";
        check(modern.browse(ARTISTS,"",0,"","","B","band","name","en").get(0).artistGroup.equals("band"));
        check(query.equals("title=&_start=0&_end=60&initial=B&artist_type=band&sort=name"));
        modern.browse(ARTISTS,"",60);
        check(query.endsWith("&artist_type=solo&sort=popular"));
        payload="{\"videos\":[]}";
        modern.browse(VIDEOS,"",60,"","","B","ensemble","name","en");
        check(query.equals("title=&_start=60&_end=120&mv_lang=en"));
        check(new Library.Item(new JSONObject().put("id","01").put("bitRate",320),true).bitRate==320);
        modern.close();
        check(!modern.directoryFilters());
        payload="[]";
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
        Library restored=new Library(SERVER,api.session());
        success("\"type\":\"sunrain\",\"searchResult3\":{\"song\":["+rows+"]}");
        java.util.List<Library.Item> first=restored.browse(TRACKS,"",0);
        check(first.size()==60 && first.get(0).title.equals("Z299") && query.contains("songOffset=0"));
        success("\"type\":\"sunrain\",\"searchResult3\":{\"song\":[{\"id\":\"next\",\"title\":\"Next page\"}]}");
        check(restored.browse(TRACKS,"",60000).get(0).id.equals("next") &&
                query.contains("songOffset=60000") && query.contains("songCount=60"));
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
        success("\"lyricsList\":{\"structuredLyrics\":[{\"displayTitle\":\"other\",\"line\":[{\"value\":\"A\"}]},"
                +"{\"displayTitle\":\"测试\",\"line\":[{\"value\":\"B\"}]}]}");
        check(api.lyrics(item).text.equals("B"));
        success("\"lyricsList\":{\"structuredLyrics\":[{\"displayArtist\":\"other\",\"line\":[{\"value\":\"A\"}]}]}");
        Library.Item labeled=new Library.Item(new JSONObject("{\"id\":\"qa\",\"title\":\"test\",\"artist\":\"artist\"}"),false);
        check(api.lyrics(labeled).text.isEmpty());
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
