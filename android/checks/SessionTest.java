// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.json.JSONObject;
import static cn.sunrain.music.Library.Section.*;

/** Run in a fresh JVM. Every URL is handled in memory, including media requests. */
public final class SessionTest {
    private static final String ROOT="https://fixture.invalid:9443/music";
    private static final String SECRET=UUID.randomUUID().toString();
    private static final String DEVICE=(UUID.randomUUID()+""+UUID.randomUUID()).replace("-","");
    private static final String CLIP="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private static final AtomicInteger renewals=new AtomicInteger();
    private static volatile int generation,refreshStatus=200,accessStatus=200;
    private static volatile boolean remember,revoked;
    private static volatile CountDownLatch simultaneous;

    private static void check(boolean ok,String message) {
        if (!ok) throw new AssertionError(message);
    }
    private static String grant(int n) {
        return "{\"username\":\"listener\",\"subsonicSalt\":\"salt"+n+"\",\"subsonicToken\":\"rest"+n+
                "\",\"token\":\"access"+n+"\",\"directoryFilters\":1,\"expiresIn\":21600}";
    }
    private static final class Mock extends HttpURLConnection {
        private final ByteArrayOutputStream data=new ByteArrayOutputStream();
        private String reply="{}";
        Mock(URL u) { super(u); }
        public void connect() {}
        public void disconnect() {}
        public boolean usingProxy() { return false; }
        public OutputStream getOutputStream() { return data; }
        public InputStream getInputStream() { return new ByteArrayInputStream(reply.getBytes(StandardCharsets.UTF_8)); }
        public String getHeaderField(String key) { return "Content-Range".equals(key)?"bytes 0-0/1":null; }
        public int getResponseCode() throws IOException {
            check(url.toString().startsWith(ROOT+"/") && !getInstanceFollowRedirects(),"origin or redirects");
            String route=url.getPath().substring("/music".length());
            String body=data.toString(StandardCharsets.UTF_8);
            String device=getRequestProperty("X-Xibao-Device"),bearer=getRequestProperty("X-ND-Authorization");
            check(!url.toString().contains(DEVICE) && !body.contains(DEVICE),"device credential leaked");
            check(!url.toString().contains(SECRET) && (route.equals("/auth/login") || !body.contains(SECRET)),"password leaked");
            if (route.startsWith("/auth/")) {
                check(url.getQuery()==null && bearer==null && "POST".equals(getRequestMethod()),"auth endpoint");
                if (route.equals("/auth/login")) {
                    JSONObject request=new JSONObject(body);
                    check(device==null && SECRET.equals(request.getString("password")),"login");
                    check(remember==Boolean.TRUE.equals(request.opt("remember")),"remember opt-in");
                    reply=grant(generation);
                    if (remember) reply=reply.replace("}",",\"deviceToken\":\""+DEVICE+"\"}");
                    return 200;
                }
                check(DEVICE.equals(device) && "{}".equals(body),"device request");
                if (route.equals("/auth/logout")) { revoked=true; return 200; }
                check(route.equals("/auth/refresh"),"unexpected auth path");
                renewals.incrementAndGet();
                if (revoked) return 401;
                if (refreshStatus==200) reply=grant(++generation);
                return refreshStatus;
            }
            check(device==null,"device credential on library endpoint");
            boolean rest=route.startsWith("/rest/");
            String query=String.valueOf(url.getQuery());
            check(rest?bearer==null:!query.contains("access") && !query.contains("rest"),"mixed credentials");
            int n=generation;
            boolean valid=rest?query.contains("s=salt"+n+"&t=rest"+n):("Bearer access"+n).equals(bearer);
            if (!valid) {
                CountDownLatch group=simultaneous;
                if (group!=null) {
                    group.countDown();
                    try { check(group.await(4,TimeUnit.SECONDS),"requests did not overlap"); }
                    catch (InterruptedException ex) { throw new InterruptedIOException(); }
                }
                return 401;
            }
            if (accessStatus!=200) return accessStatus;
            switch(route) {
                case "/studio/api/artists": reply="{\"artists\":[]}"; break;
                case "/studio/api/videos": reply="{\"videos\":[{\"id\":\""+CLIP+"\"}]}"; break;
                case "/rest/getUser.view":
                    reply="{\"subsonic-response\":{\"status\":\"ok\",\"user\":{\"username\":\"listener\",\"adminRole\":false}}}";
                    break;
                case "/rest/stream.view":
                case "/studio/api/videos/"+CLIP+"/stream":
                    check("bytes=0-0".equals(getRequestProperty("Range")),"range");
                    reply="x";
                    return 206;
                default: throw new AssertionError("unexpected library path");
            }
            return 200;
        }
    }
    private static void parallelRejection(Library api) throws Exception {
        int before=renewals.get();
        generation++; // Invalidate both old handles, as on server restart.
        simultaneous=new CountDownLatch(2);
        ExecutorService workers=Executors.newFixedThreadPool(2);
        try {
            Future<?> artists=workers.submit(() -> api.browse(ARTISTS,"",0));
            Future<?> videos=workers.submit(() -> api.browse(VIDEOS,"",0));
            artists.get(8,TimeUnit.SECONDS);
            videos.get(8,TimeUnit.SECONDS);
            check(renewals.get()==before+1,"more than one refresh");
        } finally { simultaneous=null; workers.shutdownNow(); }
    }
    public static void main(String[] args) throws Exception {
        URL.setURLStreamHandlerFactory(protocol -> new URLStreamHandler() {
            protected URLConnection openConnection(URL url) { return new Mock(url); }
        });
        Library guest=Library.login(ROOT,"listener",SECRET,false);
        check(!DEVICE.equals(guest.deviceToken()),"unexpected device");
        remember=true;
        Library signed=Library.login(ROOT,"listener",SECRET,true);
        String stored=signed.persistedSession().toString();
        check(!stored.contains(SECRET) && DEVICE.equals(signed.deviceToken()),"remembered credentials");
        check(!Library.restore(signed.session()).nativeAccess(),"legacy session");
        Library api=Library.restore(new JSONObject(stored));
        check(api.directoryFilters() && api.nativeAccess(),"cold start");
        api.currentAdmin();
        api.browse(ARTISTS,"",0);
        Library.Item clip=api.browse(VIDEOS,"",0).get(0);
        check(renewals.get()==0,"valid session renewed too soon");
        api=Library.restore(new JSONObject(stored).put("expiresAt",System.currentTimeMillis()+1000));
        api.browse(ARTISTS,"",0);
        check(renewals.get()==1,"proactive refresh");
        parallelRejection(api);
        Library restored=Library.restore(api.persistedSession());
        restored.currentAdmin();
        restored.browse(VIDEOS,"",0);
        check(renewals.get()==2,"new credentials not persisted");
        Library.Item audio=new Library.Item(new JSONObject().put("id","abc"),false);
        for (Library.Item item:new Library.Item[]{audio,clip}) {
            try (RangeReader reader=new RangeReader(restored,item,new RangeStore(new File("build","unused-session-cache"),0))) {
                generation++;
                check(reader.size()==1 && !reader.rejected(),"media renewal");
            }
        }
        int before=renewals.get();
        accessStatus=403;
        try { restored.browse(ARTISTS,"",0); throw new AssertionError("403 ignored"); }
        catch (Library.Error ex) { check(ex.code==403 && renewals.get()==before && restored.nativeAccess(),"403 lost auth"); }
        accessStatus=200;
        generation++;
        refreshStatus=503;
        try { restored.browse(ARTISTS,"",0); throw new AssertionError("503 ignored"); }
        catch (IOException ex) { check(!Library.expired(ex) && DEVICE.equals(restored.deviceToken()),"outage lost auth"); }
        refreshStatus=200;
        Library afterOutage=Library.restore(restored.persistedSession());
        afterOutage.browse(VIDEOS,"",0);
        Library.logout(ROOT,afterOutage.deviceToken());
        check(revoked,"logout not sent");
        generation++;
        try { afterOutage.browse(ARTISTS,"",0); throw new AssertionError("revoked token accepted"); }
        catch (Library.Error ex) { check(Library.expired(ex) && !DEVICE.equals(afterOutage.deviceToken()),"401 not cleared"); }
        System.out.println("Remembered sessions: cold start, renewal, concurrent rejection, media, outage and revocation passed.");
    }
}
