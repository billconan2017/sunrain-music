package cn.sunrain.music;

import android.content.Context;
import android.content.pm.PackageManager;
import android.content.res.Configuration;

/** Include generic Android boxes which do not advertise leanback. */
final class TvMode {
    private static boolean car(Context c) {
        return (c.getResources().getConfiguration().uiMode & Configuration.UI_MODE_TYPE_MASK)==Configuration.UI_MODE_TYPE_CAR
                || c.getPackageManager().hasSystemFeature(PackageManager.FEATURE_AUTOMOTIVE);
    }
    private static boolean detect(Context c,boolean manual) {
        Configuration config=c.getResources().getConfiguration();
        PackageManager pm=c.getPackageManager();
        boolean television=(config.uiMode & Configuration.UI_MODE_TYPE_MASK)==Configuration.UI_MODE_TYPE_TELEVISION
                || pm.hasSystemFeature(PackageManager.FEATURE_LEANBACK);
        return TvPolicy.enabled(car(c),television,pm.hasSystemFeature(PackageManager.FEATURE_TOUCHSCREEN),
                config.orientation==Configuration.ORIENTATION_LANDSCAPE,manual);
    }
    static boolean enabled(Context c) {
        return detect(c,c.getSharedPreferences("display",0).getBoolean("television",false));
    }
    static boolean optional(Context c) { return !car(c) && !detect(c,false); }
    static void manual(Context c,boolean enabled) {
        c.getSharedPreferences("display",0).edit().putBoolean("television",enabled).apply();
    }
}
