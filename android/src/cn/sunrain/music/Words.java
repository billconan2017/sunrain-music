package cn.sunrain.music;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.os.LocaleList;
import java.util.Locale;

/** Language is a device preference, independent of account and network sessions. */
final class Words {
    private static Resources strings;
    private static boolean english;
    private static SharedPreferences settings(Context context) {
        return context.getSharedPreferences("sunrain.interface",Context.MODE_PRIVATE);
    }
    static void load(Context context) {
        english=settings(context).getBoolean("english",false);
        Context app=context.getApplicationContext();
        Configuration configuration=new Configuration(app.getResources().getConfiguration());
        Locale locale=english?Locale.ENGLISH:Locale.SIMPLIFIED_CHINESE;
        configuration.setLocales(new LocaleList(locale));
        strings=app.createConfigurationContext(configuration).getResources();
    }
    static boolean english() { return english; }
    static void toggle(Context context) {
        settings(context).edit().putBoolean("english",!english).apply();
        load(context);
    }
    static String s(int key,Object... args) {
        return args.length==0 ? strings.getString(key) : strings.getString(key,args);
    }
    static String count(int key,int value) {
        return strings.getQuantityString(key,value,value);
    }
    static String title(Library.Item item) {
        return item.title.isEmpty()?s(R.string.untitled):item.title;
    }
    static String artist(Library.Item item) {
        return item.artist.isEmpty()?s(R.string.unknown_artist):item.artist;
    }
    static String describe(Library.Error error) {
        switch(error.issue) {
            case ADDRESS: return s(R.string.invalid_address);
            case SESSION: return s(R.string.missing_session);
            case EMPTY_LOGIN: return s(R.string.missing_login);
            case WRONG_LOGIN: return s(R.string.wrong_login);
            case REQUEST_NAME: return s(R.string.request_name);
            case REQUEST_PASSWORD: return s(R.string.request_password);
            case REQUEST_TAKEN: return s(R.string.request_taken);
            case REQUEST_LIMIT: return s(R.string.request_limit);
            case REQUEST_FAILED: return s(R.string.request_failed);
            case EXPIRED: return s(R.string.expired);
            case HTTP: return error.code==403?s(R.string.permission_denied):s(R.string.http_failure,error.code);
            case SIZE: return s(R.string.too_large);
            case REFRESH: return s(R.string.refresh_order);
            case API: return s(R.string.api_failure,error.code);
            default: return s(R.string.unreachable);
        }
    }
}
