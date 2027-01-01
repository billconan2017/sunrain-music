// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

import org.json.JSONArray;
import org.json.JSONObject;
import java.util.Arrays;

/** A pre-indexed OpenSubsonic transcript. Plain text never gets invented times. */
final class Lyrics {
    final String text;
    private final int[] starts, offsets;
    private Lyrics(String text, int[] starts, int[] offsets) {
        this.text = text;
        this.starts = starts;
        this.offsets = offsets;
    }
    private static Lyrics plain(String text) { return new Lyrics(text, new int[0], new int[0]); }
    boolean synced() { return starts.length != 0; }
    int lineAt(int positionMs) {
        int index = Arrays.binarySearch(starts, positionMs);
        return index < 0 ? -index - 2 : index;
    }
    int begin(int line) { return offsets[line]; }
    int end(int line) { return line+1 == offsets.length ? text.length() : offsets[line+1]-1; }
    /** Map a wrapped visual line (or its translation) to the adjusted media clock. */
    int seekTime(int offset,int delayMs) {
        if (!synced() || offset<0 || offset>=text.length()) return -1;
        int n=Arrays.binarySearch(offsets,offset);
        long ms=(long)starts[n<0?-n-2:n]+delayMs;
        return (int)Math.max(0,Math.min(ms,Integer.MAX_VALUE));
    }

    private static int millis(Object value) {
        if (!(value instanceof Number)) return Integer.MIN_VALUE;
        double ms = ((Number)value).doubleValue();
        return (int)ms == ms ? (int)ms : Integer.MIN_VALUE;
    }
    static Lyrics parse(JSONArray versions, int seconds) throws Exception {
        return parse(versions,seconds,"","");
    }
    private static String normalized(String value) {
        return java.text.Normalizer.normalize(value,java.text.Normalizer.Form.NFKC)
                .toLowerCase(java.util.Locale.ROOT).replaceAll("[\\p{Z}\\p{P}\\s]+","");
    }
    private static boolean mismatch(JSONObject version,String field,String expected) {
        Object name=version.opt(field);
        return name instanceof String && !((String)name).trim().isEmpty() && !expected.isEmpty() &&
                !normalized((String)name).equals(normalized(expected));
    }
    static Lyrics parse(JSONArray versions,int seconds,String title,String artist) throws Exception {
        Lyrics fallback = plain("");
        for (int n=0; versions!=null && n<versions.length(); n++) {
            JSONObject version = versions.getJSONObject(n);
            // Old servers may return unrelated versions first. Never infer a title from the first line.
            if (mismatch(version,"displayTitle",title) || mismatch(version,"displayArtist",artist)) continue;
            JSONArray lines = version.optJSONArray("line");
            if (lines == null || lines.length() > 10000) continue;
            int offset = version.opt("offset")==null ? 0 : millis(version.opt("offset"));
            boolean valid = Boolean.TRUE.equals(version.opt("synced")) && offset!=Integer.MIN_VALUE;
            StringBuilder text = new StringBuilder();
            int[] starts = new int[lines.length()], indices = new int[lines.length()];
            int count=0;
            for (int i=0; i<lines.length(); i++) {
                JSONObject line = lines.getJSONObject(i);
                Object value = line.opt("value");
                if (!(value instanceof String)) { valid=false; continue; }
                String body = ((String)value).trim();
                if (body.isEmpty()) continue;
                if (text.length()>0) text.append('\n');
                if (valid) {
                    int stamp = millis(line.opt("start"));
                    long start = (long)stamp - offset;
                    if (stamp<0 || start<0 || start>Integer.MAX_VALUE ||
                            (seconds>0 && start>=seconds*1000L) || (count>0 && start<starts[count-1])) {
                        valid=false;
                    } else if (count==0 || start!=starts[count-1]) {
                        // Consecutive translations with one timestamp highlight together.
                        starts[count]=(int)start;
                        indices[count++]=text.length();
                    }
                }
                text.append(body);
                if (text.length()>256000) throw new Library.Error(Library.Issue.SIZE);
            }
            if (text.length()==0) continue;
            if (valid && count>0)
                return new Lyrics(text.toString(),Arrays.copyOf(starts,count),Arrays.copyOf(indices,count));
            if (fallback.text.isEmpty()) fallback=plain(text.toString());
        }
        return fallback;
    }
}
