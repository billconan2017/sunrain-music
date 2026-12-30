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

/** Store only the server-issued Subsonic credentials, never a password. */
final class Vault {
    private static final String NAME = "sunrain.session.1";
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
    static void clear(Context c) {
        c.getSharedPreferences(NAME,0).edit().clear().apply();
    }
    static void save(Context c, Library lib) throws Exception {
        Cipher aes = Cipher.getInstance(ALG);
        aes.init(Cipher.ENCRYPT_MODE,key());
        byte[] data = aes.doFinal(lib.session().toString().getBytes(StandardCharsets.UTF_8));
        c.getSharedPreferences(NAME,0).edit().putString("iv", Base64.encodeToString(aes.getIV(),Base64.NO_WRAP))
                .putString("body",Base64.encodeToString(data,Base64.NO_WRAP)).apply();
    }
    static Library load(Context c) {
        try {
            android.content.SharedPreferences p = c.getSharedPreferences(NAME,0);
            if (!p.contains("body")) return null;
            Cipher aes = Cipher.getInstance(ALG);
            aes.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(p.getString("iv",""),Base64.NO_WRAP)));
            byte[] bytes = aes.doFinal(Base64.decode(p.getString("body",""),Base64.NO_WRAP));
            JSONObject o = new JSONObject(new String(bytes,StandardCharsets.UTF_8));
            return new Library(o.getString("base"),o);
        } catch (Exception e) {
            clear(c);
            return null;
        }
    }
}
