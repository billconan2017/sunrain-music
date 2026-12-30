package org.json;
import com.google.gson.JsonArray;
public final class JSONArray {
    private final JsonArray value;
    JSONArray(JsonArray list) { value=list; }
    public int length() { return value.size(); }
    public JSONObject getJSONObject(int index) { return new JSONObject(value.get(index).getAsJsonObject()); }
}
