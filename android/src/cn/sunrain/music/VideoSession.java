// SPDX-License-Identifier: GPL-3.0-only
package cn.sunrain.music;

/** UI thread only. Resuming never authorizes a tap from a previous foreground session. */
final class VideoSession {
    private boolean resumed;
    private int ticket;
    void resume() { resumed=true; }
    void pause() { resumed=false; ticket++; }
    int request() { return resumed ? ++ticket : 0; }
    boolean current(int request) { return resumed && request!=0 && ticket==request; }

    /** Largest complete picture inside the visible area. Never crop or stretch. */
    static int[] frame(int width,int height,int availableWidth,int availableHeight) {
        if (width<1 || height<1 || availableWidth<1 || availableHeight<1) return new int[]{0,0};
        double factor=Math.min((double)availableWidth/width,(double)availableHeight/height);
        return new int[]{Math.max(1,(int)Math.round(width*factor)),Math.max(1,(int)Math.round(height*factor))};
    }

    /** A Surface replacement is temporary. Only a tap changes the viewer's play intent. */
    static final class Output {
        private boolean attached, requested=true;
        void attach() { attached=true; }
        void detach() { attached=false; }
        void toggle() { requested=!requested; }
        boolean shouldPlay(boolean prepared) { return attached && requested && prepared; }
    }
}
