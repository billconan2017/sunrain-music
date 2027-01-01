// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import java.io.*;
import java.util.*;

/** One process-wide LRU per medium. Only complete byte ranges become visible. */
final class RangeStore {
    static final long MIB=1024L*1024;
    private final File dir;
    private final LinkedHashMap<File,Long> files=new LinkedHashMap<>(64,.75f,true);
    private boolean indexed;
    private long used;
    private volatile long limit;
    private volatile int generation;
    RangeStore(File dir,long limit) {
        this.dir=dir;
        this.limit=limit;
    }
    int generation() { return generation; }
    long limit() { return limit; }
    synchronized long used() {
        refresh();
        return used;
    }
    private void refresh() {
        indexed=true;
        files.clear();
        used=0;
        File[] all=dir.listFiles();
        if (all==null) return;
        Arrays.sort(all, Comparator.comparingLong(File::lastModified));
        for (File file:all) {
            if (!file.isFile()) continue;
            if (!file.getName().endsWith(".bin") && file.delete()) continue;
            long size=file.length();
            used+=size;
            files.put(file,size);
        }
        trim(limit);
    }
    synchronized void resize(long bytes) {
        limit=Math.max(0,bytes);
        if (limit==0) generation++;
        refresh();
    }
    synchronized void clear() {
        generation++;
        refresh();
        trim(0);
    }
    private void trim(long budget) {
        Iterator<Map.Entry<File,Long>> entries=files.entrySet().iterator();
        while (used>budget && entries.hasNext()) {
            Map.Entry<File,Long> entry=entries.next();
            File file=entry.getKey();
            if (!file.exists() || file.delete()) {
                used-=entry.getValue();
                entries.remove();
            }
        }
    }
    synchronized boolean read(String key,byte[] buffer,int count) {
        if (limit<=0) return false;
        if (!indexed) refresh();
        File block=new File(dir,key+".bin");
        Long bytes=files.get(block);
        if (bytes==null) return false;
        if (bytes==count && block.length()==count) {
            try (DataInputStream in=new DataInputStream(new FileInputStream(block))) {
                in.readFully(buffer,0,count);
                block.setLastModified(System.currentTimeMillis());
                return true;
            } catch (IOException missing) { /* Android may reclaim cache files at any time. */ }
        }
        if (!block.exists() || block.delete()) {
            used-=bytes;
            files.remove(block);
        }
        return false;
    }
    synchronized void write(String key,byte[] buffer,int count,int ticket) {
        if (ticket!=generation || limit<count || count<=0) return;
        if (!dir.isDirectory() && !dir.mkdirs()) return;
        if (!indexed) refresh();
        File block=new File(dir,key+".bin");
        if (files.containsKey(block)) return;
        // Keep a reserve for the OS. A full drive must never prevent playback.
        long space=dir.getUsableSpace();
        if (space<128*MIB+count) return;
        trim(limit-count);
        if (used+count>limit) return;
        File tmp=new File(dir,key+".part");
        try {
            try (FileOutputStream out=new FileOutputStream(tmp)) { out.write(buffer,0,count); }
            if (tmp.renameTo(block)) {
                used+=count;
                files.put(block,(long)count);
            }
        } catch(IOException ignored) {
            // The network buffer is still valid and can be consumed.
        } finally { if (tmp.exists()) tmp.delete(); }
    }
}
