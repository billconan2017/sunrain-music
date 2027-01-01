package cn.sunrain.music;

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

    private int generation;
    int ticket() { return generation; }
    void cancel() { generation++; }
    boolean allow(int ticket,boolean active) { return active && ticket==generation; }
}
