package org.json;

import com.google.gson.*;

/** Minimal JVM facade for testing Library with a local Gson jar. Not packaged in the APK. */
public final class JSONObject {
    private final JsonObject value;
    public JSONObject() { this(new JsonObject()); }
    public JSONObject(String json) { this(JsonParser.parseString(json).getAsJsonObject()); }
    JSONObject(JsonObject json) { value = json; }
    public JSONObject put(String key, Object data) {
        if (data instanceof Boolean) value.addProperty(key,(Boolean)data);
        else if (data instanceof Number) value.addProperty(key,(Number)data);
        else value.addProperty(key, (String)data);
        return this;
    }
    public String getString(String key) { return value.get(key).getAsString(); }
    public String optString(String key, String fallback) { return value.has(key) && value.get(key).isJsonPrimitive() ? getString(key) : fallback; }
    public Object opt(String key) {
        JsonElement element = value.get(key);
        if (element == null || !element.isJsonPrimitive()) return null;
        JsonPrimitive p = element.getAsJsonPrimitive();
        if (p.isBoolean()) return p.getAsBoolean();
        if (p.isNumber()) return p.getAsNumber();
        return p.getAsString();
    }
    public JSONObject optJSONObject(String key) {
        return value.has(key) && value.get(key).isJsonObject() ? getJSONObject(key) : null;
    }
    public int optInt(String key) { return optInt(key,0); }
    public int optInt(String key,int fallback) { return value.has(key) ? value.get(key).getAsInt() : fallback; }
    public JSONObject getJSONObject(String key) { return new JSONObject(value.getAsJsonObject(key)); }
    public JSONArray optJSONArray(String key) { return value.has(key) ? new JSONArray(value.getAsJsonArray(key)) : null; }
    @Override public String toString() { return value.toString(); }
}
