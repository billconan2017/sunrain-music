package cn.sunrain.music;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONObject;

/** Encrypt the Subsonic session and separate playback bookmark. Never persist the web token. */
final class Vault {
    private static final String NAME = "sunrain.session.1";
    private static final String SERVER = "xibao.server.1";
    private static final String ALG = "AES/GCM/NoPadding";
    private static SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(NAME)) return (SecretKey)store.getKey(NAME,null);
        KeyGenerator gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(NAME,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }
    static synchronized void clear(Context c) {
        c.getSharedPreferences(NAME,0).edit().clear().apply();
    }
    // A server is a device setting. It must survive logout, but must never
    // restore an account, a password, a stream token or a playback bookmark.
    static synchronized boolean rememberServer(Context c,String endpoint) {
        android.content.SharedPreferences p=c.getSharedPreferences(SERVER,0);
        try {
            String base=Library.address(endpoint);
            Cipher aes=Cipher.getInstance(ALG);
            aes.init(Cipher.ENCRYPT_MODE,key());
            aes.updateAAD(SERVER.getBytes(StandardCharsets.UTF_8));
            byte[] data=aes.doFinal(base.getBytes(StandardCharsets.UTF_8));
            p.edit().clear().putString("iv",Base64.encodeToString(aes.getIV(),Base64.NO_WRAP))
                    .putString("body",Base64.encodeToString(data,Base64.NO_WRAP)).apply();
            return true;
        } catch (Exception unavailable) {
            p.edit().clear().apply();
            return false;
        }
    }
    static synchronized String lastServer(Context c) {
        android.content.SharedPreferences p=c.getSharedPreferences(SERVER,0);
        if (!p.contains("body")) return BuildOptions.DEFAULT_SERVER;
        try {
            Cipher aes=Cipher.getInstance(ALG);
            aes.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(p.getString("iv",""),Base64.NO_WRAP)));
            aes.updateAAD(SERVER.getBytes(StandardCharsets.UTF_8));
            byte[] bytes=aes.doFinal(Base64.decode(p.getString("body",""),Base64.NO_WRAP));
            return Library.address(new String(bytes,StandardCharsets.UTF_8));
        } catch (Exception unavailable) {
            return BuildOptions.DEFAULT_SERVER;
        }
    }
    static synchronized void save(Context c, Library lib) throws Exception {
        Cipher aes = Cipher.getInstance(ALG);
        aes.init(Cipher.ENCRYPT_MODE,key());
        byte[] data = aes.doFinal(lib.session().toString().getBytes(StandardCharsets.UTF_8));
        lib.storageId=Base64.encodeToString(aes.getIV(),Base64.NO_WRAP);
        c.getSharedPreferences(NAME,0).edit().clear().putString("iv",lib.storageId)
                .putString("body",Base64.encodeToString(data,Base64.NO_WRAP)).apply();
    }
    static synchronized void remember(Context context, Library library, Library.Bookmark mark) {
        android.content.SharedPreferences p=context.getSharedPreferences(NAME,0);
        if (library.storageId==null || !library.storageId.equals(p.getString("iv",""))) return;
        if (mark==null) { p.edit().remove("mark").remove("nonce").apply(); return; }
        try {
            Cipher aes=Cipher.getInstance(ALG);
            aes.init(Cipher.ENCRYPT_MODE,key());
            aes.updateAAD(library.storageId.getBytes(StandardCharsets.UTF_8));
            JSONObject data=new JSONObject().put("id",mark.id).put("title",mark.title).put("ms",mark.position);
            byte[] encrypted=aes.doFinal(data.toString().getBytes(StandardCharsets.UTF_8));
            p.edit().putString("nonce",Base64.encodeToString(aes.getIV(),Base64.NO_WRAP))
                    .putString("mark",Base64.encodeToString(encrypted,Base64.NO_WRAP)).apply();
        } catch (Exception ignored) {} // A failed bookmark must not disrupt playback.
    }
    static synchronized Library load(Context c) {
        try {
            android.content.SharedPreferences p = c.getSharedPreferences(NAME,0);
            if (!p.contains("body")) return null;
            Cipher aes = Cipher.getInstance(ALG);
            aes.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(p.getString("iv",""),Base64.NO_WRAP)));
            byte[] bytes = aes.doFinal(Base64.decode(p.getString("body",""),Base64.NO_WRAP));
            JSONObject o = new JSONObject(new String(bytes,StandardCharsets.UTF_8));
            Library lib=new Library(o.getString("base"),o);
            // Older APKs stored the server only inside the session. Migrate
            // before the very first request, which might itself be rejected.
            if (!lib.base.equals(lastServer(c))) rememberServer(c,lib.base);
            lib.storageId=p.getString("iv","");
            if (p.contains("mark")) try {
                Cipher bookmark=Cipher.getInstance(ALG);
                bookmark.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(p.getString("nonce",""),Base64.NO_WRAP)));
                bookmark.updateAAD(lib.storageId.getBytes(StandardCharsets.UTF_8));
                byte[] payload=bookmark.doFinal(Base64.decode(p.getString("mark",""),Base64.NO_WRAP));
                JSONObject data=new JSONObject(new String(payload,StandardCharsets.UTF_8));
                lib.bookmark=new Library.Bookmark(data.getString("id"),data.getString("title"),data.optInt("ms"));
            } catch (Exception ignored) { p.edit().remove("mark").remove("nonce").apply(); }
            return lib;
        } catch (Exception e) {
            clear(c);
            return null;
        }
    }
}
