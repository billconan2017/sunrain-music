package org.json;

import com.google.gson.*;

/** Minimal JVM facade for testing Library with a local Gson jar. Not packaged in the APK. */
public final class JSONObject {
    private final JsonObject value;
    public JSONObject() { this(new JsonObject()); }
    public JSONObject(String json) { this(JsonParser.parseString(json).getAsJsonObject()); }
    JSONObject(JsonObject json) { value = json; }
    public JSONObject put(String key, Object data) { value.addProperty(key, (String)data); return this; }
    public String getString(String key) { return value.get(key).getAsString(); }
    public String optString(String key, String fallback) { return value.has(key) ? getString(key) : fallback; }
    public int optInt(String key) { return optInt(key,0); }
    public int optInt(String key,int fallback) { return value.has(key) ? value.get(key).getAsInt() : fallback; }
    public JSONObject getJSONObject(String key) { return new JSONObject(value.getAsJsonObject(key)); }
    public JSONArray optJSONArray(String key) { return value.has(key) ? new JSONArray(value.getAsJsonArray(key)) : null; }
    @Override public String toString() { return value.toString(); }
}
