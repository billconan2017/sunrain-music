package org.json;
import com.google.gson.JsonArray;
public final class JSONArray {
    private final JsonArray value;
    public JSONArray(String json) { this(com.google.gson.JsonParser.parseString(json).getAsJsonArray()); }
    JSONArray(JsonArray list) { value=list; }
    public int length() { return value.size(); }
    public String getString(int index) { return value.get(index).getAsString(); }
    public JSONObject getJSONObject(int index) { return new JSONObject(value.get(index).getAsJsonObject()); }
}
