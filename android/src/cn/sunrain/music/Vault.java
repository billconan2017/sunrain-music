package cn.sunrain.music;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.SecureRandom;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONObject;

/** Remembered sessions, bookmarks, device settings and deferred revocations have separate scopes. */
final class Vault {
    private static final String NAME = "sunrain.session.1";
    private static final String SERVER = "xibao.server.1";
    private static final String LOGOUTS = "xibao.pending.logouts.1";
    private static final int LOGOUT_LIMIT=16;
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
    private static void encrypt(SharedPreferences.Editor editor,String nonce,String scope,JSONObject data)
            throws Exception {
        Cipher aes=Cipher.getInstance(ALG);
        aes.init(Cipher.ENCRYPT_MODE,key());
        aes.updateAAD(scope.getBytes(StandardCharsets.UTF_8));
        byte[] bytes=aes.doFinal(data.toString().getBytes(StandardCharsets.UTF_8));
        editor.putString(nonce,Base64.encodeToString(aes.getIV(),Base64.NO_WRAP))
                .putString("body",Base64.encodeToString(bytes,Base64.NO_WRAP)).apply();
    }
    private static JSONObject decrypt(SharedPreferences p,String nonce,String scope) throws Exception {
        Cipher aes=Cipher.getInstance(ALG);
        aes.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(p.getString(nonce,""),Base64.NO_WRAP)));
        if (scope!=null) aes.updateAAD(scope.getBytes(StandardCharsets.UTF_8));
        byte[] bytes=aes.doFinal(Base64.decode(p.getString("body",""),Base64.NO_WRAP));
        return new JSONObject(new String(bytes,StandardCharsets.UTF_8));
    }
    // "iv" is also the existing bookmark's associated data. Keep this generation
    // stable through refreshes and use a fresh encryption nonce for every body.
    private static void attach(Context context,Library lib,String generation,SharedPreferences p) {
        Context app=context.getApplicationContext();
        lib.storageId=generation;
        lib.onSessionChanged=new Runnable() {
            private String expectedNonce=p.getString("sessionIv","");
            @Override public void run() {
                synchronized (Vault.class) {
                    if (lib.closed() || lib.onSessionChanged!=this || !generation.equals(lib.storageId)) return;
                    SharedPreferences current=app.getSharedPreferences(NAME,0);
                    if (!generation.equals(current.getString("iv","")) ||
                            !expectedNonce.equals(current.getString("sessionIv",""))) return;
                    try {
                        encrypt(current.edit(),"sessionIv",NAME+"\0"+generation,lib.persistedSession());
                        expectedNonce=current.getString("sessionIv","");
                    } catch (Exception ignored) { /* Keep the previous complete record. */ }
                }
            }
        };
    }
    static synchronized void save(Context c, Library lib) throws Exception {
        SharedPreferences p=c.getSharedPreferences(NAME,0);
        if (lib.closed()) return;
        String generation=lib.storageId;
        SharedPreferences.Editor editor=p.edit();
        if (generation==null) {
            byte[] random=new byte[16];
            new SecureRandom().nextBytes(random);
            generation=Base64.encodeToString(random,Base64.NO_WRAP);
            editor.clear().putString("iv",generation);
        } else if (!generation.equals(p.getString("iv",""))) return;
        encrypt(editor,"sessionIv",NAME+"\0"+generation,lib.persistedSession());
        attach(c,lib,generation,p);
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
            String generation=p.getString("iv","");
            if (generation.isEmpty()) return null;
            JSONObject data=p.contains("sessionIv")?decrypt(p,"sessionIv",NAME+"\0"+generation):
                    decrypt(p,"iv",null);
            Library lib=Library.restore(data);
            if (lib==null) return null;
            // Older APKs stored the server only inside the session. Migrate
            // before the very first request, which might itself be rejected.
            if (!lib.base.equals(lastServer(c))) rememberServer(c,lib.base);
            attach(c,lib,generation,p);
            if (p.contains("mark")) try {
                Cipher bookmark=Cipher.getInstance(ALG);
                bookmark.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(p.getString("nonce",""),Base64.NO_WRAP)));
                bookmark.updateAAD(lib.storageId.getBytes(StandardCharsets.UTF_8));
                byte[] payload=bookmark.doFinal(Base64.decode(p.getString("mark",""),Base64.NO_WRAP));
                JSONObject mark=new JSONObject(new String(payload,StandardCharsets.UTF_8));
                lib.bookmark=new Library.Bookmark(mark.getString("id"),mark.getString("title"),mark.optInt("ms"));
            } catch (Exception ignored) { p.edit().remove("mark").remove("nonce").apply(); }
            return lib;
        } catch (Exception e) {
            // A temporarily unavailable keystore is not a sign-out.
            return null;
        }
    }
    private static LinkedHashMap<String,String> readLogouts(SharedPreferences p) throws Exception {
        LinkedHashMap<String,String> pending=new LinkedHashMap<>();
        if (!p.contains("body")) return pending;
        JSONObject queue=decrypt(p,"iv",LOGOUTS);
        int count=Math.min(LOGOUT_LIMIT,queue.optInt("count",0));
        for (int i=0;i<count;i++)
            pending.put(queue.getString("token"+i),Library.address(queue.getString("base"+i)));
        return pending;
    }
    private static void writeLogouts(SharedPreferences p,Map<String,String> pending) throws Exception {
        if (pending.isEmpty()) { p.edit().clear().apply(); return; }
        JSONObject data=new JSONObject().put("count",pending.size());
        int i=0;
        for (Map.Entry<String,String> row:pending.entrySet()) {
            data.put("token"+i,row.getKey()).put("base"+i,row.getValue());
            i++;
        }
        encrypt(p.edit(),"iv",LOGOUTS,data);
    }
    // The queue is never an authentication source. Only the server that issued
    // each credential may receive its revocation, even after account changes.
    static synchronized boolean queueLogout(Context c,String base,String deviceToken) {
        if (deviceToken==null || deviceToken.trim().isEmpty()) return false;
        try {
            String server=Library.address(base);
            SharedPreferences p=c.getSharedPreferences(LOGOUTS,0);
            LinkedHashMap<String,String> pending=readLogouts(p);
            if (pending.containsKey(deviceToken)) return server.equals(pending.get(deviceToken));
            if (pending.size()>=LOGOUT_LIMIT) pending.remove(pending.keySet().iterator().next());
            pending.put(deviceToken,server);
            writeLogouts(p,pending);
            return true;
        } catch (Exception unavailable) { return false; }
    }
    static synchronized Map<String,String> pendingLogouts(Context c) {
        try { return readLogouts(c.getSharedPreferences(LOGOUTS,0)); }
        catch (Exception unavailable) { return new LinkedHashMap<>(); }
    }
    static synchronized boolean finishLogout(Context c,String deviceToken) {
        try {
            SharedPreferences p=c.getSharedPreferences(LOGOUTS,0);
            Map<String,String> pending=readLogouts(p);
            if (pending.remove(deviceToken)!=null) writeLogouts(p,pending);
            return true;
        } catch (Exception unavailable) { return false; }
    }
}
