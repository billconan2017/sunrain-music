package cn.sunrain.music;

import java.util.function.IntPredicate;

/** Rules for a D-pad session. A network reply is not permission to start playback. */
final class TvPolicy {
    static boolean enabled(boolean automotive,boolean television,boolean touch,boolean landscape,boolean manual) {
        return !automotive && (television || (!touch && landscape) || manual);
    }

    // Preserve the row count near the desired density and spread unused pixels over
    // all the visible rows, rather than putting a clipped song below the last one.
    static int rowHeight(int space,int minimum) {
        if (space<minimum) return minimum;
        return space/(space/minimum);
    }

    // Zero-based last visible song index. The list's extra footer isn't a song.
    static int prefetchAt(int loaded,int visible,boolean tv) {
        return loaded-(tv?Math.max(8,visible+4):4);
    }

    // A single key-down advances at most one available control, including across
    // the ends. Hidden controls may change while a request is in flight.
    static int next(int start,int size,int step,IntPredicate available) {
        int index=start;
        for (int i=1;i<size;i++) {
            index=(index+step+size)%size;
            if (available.test(index)) return index;
        }
        return start;
    }

    static final class Horizontal {
        private long last;
        private int direction;
        boolean move(int step,boolean down,int repeat,long time) {
            if (!down) return false;
            // Keep every discrete tap. Throttle hardware repeats across focus
            // changes, with no delayed work left to run after release.
            if (repeat>0 && direction==step && time-last<100) return false;
            direction=step;
            last=time;
            return true;
        }
    }

    private int generation;
    int ticket() { return generation; }
    void cancel() { generation++; }
    boolean allow(int ticket,boolean active) { return active && ticket==generation; }
}
