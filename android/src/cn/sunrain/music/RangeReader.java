// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.regex.*;

/** Validates access on every open, then fills aligned blocks strictly on demand. */
final class RangeReader implements Closeable {
    private static final Pattern CONTENT_RANGE=Pattern.compile("bytes (\\d+)-(\\d+)/(\\d+)",Pattern.CASE_INSENSITIVE);
    private final Library library;
    private final Library.Item item;
    private final RangeStore store;
    private final boolean video;
    private final byte[] block;
    private volatile boolean closed;
    private volatile boolean rejected;
    boolean rejected() { return rejected; }
    private volatile HttpURLConnection active;
    private long size=-1,offset=-1;
    private String prefix,version;
    RangeReader(Library library,Library.Item item,RangeStore store) throws IOException {
        video=item.kind==Library.Section.VIDEOS;
        this.library=library;
        this.item=item;
        this.store=store;
        if (video) library.videoBearer();
        block=new byte[video?1024*1024:512*1024];
    }
    private void check() throws IOException {
        if (closed || library.closed() || Thread.currentThread().isInterrupted()) throw new InterruptedIOException();
        if (video && !library.nativeAccess()) throw new Library.Error(Library.Issue.EXPIRED);
    }
    private static String key(String input) {
        try {
            byte[] digest=MessageDigest.getInstance("SHA-256").digest(input.getBytes(StandardCharsets.UTF_8));
            return new java.math.BigInteger(1,digest).toString(16);
        } catch (java.security.NoSuchAlgorithmException ex) { throw new AssertionError(ex); }
    }
    private void fetch(long start,int count) throws IOException {
        check();
        try {
            library.authorized(() -> { readRange(start,count); return null; });
        } catch (Library.Error failed) {
            rejected=Library.expired(failed);
            throw failed;
        } catch (IOException e) { throw e; }
        catch (Exception e) { throw new IOException(e); }
    }
    private void readRange(long start,int count) throws IOException {
        check();
        String bearer=video?library.videoBearer():null;
        URL endpoint=new URL(video?library.videoStream(item):library.stream(item,false));
        HttpURLConnection c=(HttpURLConnection)endpoint.openConnection();
        active=c;
        try {
            check();
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            c.setConnectTimeout(6500);
            c.setReadTimeout(14000);
            c.setRequestProperty("Range","bytes="+start+"-"+(start+count-1));
            c.setRequestProperty("Accept-Encoding","identity");
            if (bearer!=null) c.setRequestProperty("X-ND-Authorization","Bearer "+bearer);
            int code=c.getResponseCode();
            if (code==401 || (code==403 && bearer==null)) {
                library.expire(bearer);
                throw new Library.Error(Library.Issue.EXPIRED,code);
            }
            if (code!=206) throw new Library.Error(Library.Issue.HTTP,code);
            Matcher m=CONTENT_RANGE.matcher(String.valueOf(c.getHeaderField("Content-Range")));
            if (!m.matches()) throw new IOException();
            long total=Long.parseLong(m.group(3));
            String stamp=c.getHeaderField("ETag")+"|"+c.getHeaderField("Last-Modified");
            if (start!=Long.parseLong(m.group(1)) || start+count-1!=Long.parseLong(m.group(2)) ||
                    total<start+count || (size>=0 && (size!=total || !stamp.equals(version)))) throw new IOException();
            try (DataInputStream in=new DataInputStream(c.getInputStream())) { in.readFully(block,0,count); }
            check();
            if (size<0) {
                version=stamp;
                size=total;
                // No token, salt or URL query in a cache filename.
                prefix=key(library.base+"\0"+library.user+"\0"+item.kind+"\0"+item.id+"\0"+total+"\0"+stamp);
            }
        } catch (NumberFormatException e) { throw new IOException(); }
        finally { active=null; c.disconnect(); }
    }
    synchronized long size() throws IOException {
        check();
        if (size<0) fetch(0,1);
        return size;
    }
    synchronized int readAt(long position,byte[] dest,int start,int length) throws IOException {
        if (length==0) return 0;
        if (position<0 || position>=size()) return -1;
        long base=position-position%block.length;
        int count=(int)Math.min(block.length,size-base);
        if (offset!=base) {
            offset=-1;
            String id=prefix+"-"+base;
            int ticket=store.generation();
            if (!store.read(id,block,count)) {
                fetch(base,count);
                if (!closed && !library.closed()) store.write(id,block,count,ticket);
            }
            check();
            offset=base;
        }
        int from=(int)(position-base),n=Math.min(length,count-from);
        System.arraycopy(block,from,dest,start,n);
        return n;
    }
    @Override public void close() {
        closed=true;
        HttpURLConnection c=active;
        // The caller can be the main thread. Let a worker interrupt a pending read.
        if (c!=null) java.util.concurrent.ForkJoinPool.commonPool().execute(c::disconnect);
    }
}
