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
}
