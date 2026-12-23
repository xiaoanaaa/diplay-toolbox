package com.shihab.car.installer;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.UnsupportedEncodingException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Iterator;
import java.util.List;

/**
 * 生成与 Python {@code json.dumps(payload, ensure_ascii=False, sort_keys=True,
 * separators=(',', ':'))} 完全一致的字节，用于 Ed25519 验签。
 *
 * org.json 自带的转义规则与 Python 不一致（例如它会把 '/' 转义成 '\/'），
 * 所以这里自己实现序列化，不能用 JSONObject.toString()。
 */
final class CanonicalJson {

    private CanonicalJson() {
    }

    static byte[] canonicalize(JSONObject root) throws JSONException, UnsupportedEncodingException {
        StringBuilder sb = new StringBuilder();
        write(sb, root);
        return sb.toString().getBytes("UTF-8");
    }

    private static void write(StringBuilder sb, Object value) throws JSONException {
        if (value == null || value == JSONObject.NULL) {
            sb.append("null");
        } else if (value instanceof JSONObject) {
            writeObject(sb, (JSONObject) value);
        } else if (value instanceof JSONArray) {
            writeArray(sb, (JSONArray) value);
        } else if (value instanceof String) {
            writeString(sb, (String) value);
        } else if (value instanceof Boolean) {
            sb.append(((Boolean) value) ? "true" : "false");
        } else if (value instanceof Integer || value instanceof Long) {
            sb.append(value.toString());
        } else {
            throw new IllegalArgumentException("清单含不支持的数值类型："
                    + value.getClass().getName());
        }
    }

    private static void writeObject(StringBuilder sb, JSONObject obj) throws JSONException {
        List<String> keys = new ArrayList<String>();
        Iterator<String> it = obj.keys();
        while (it.hasNext()) keys.add(it.next());
        Collections.sort(keys, new Comparator<String>() {
            @Override public int compare(String a, String b) {
                // Python 按码点排序，Java 默认按 UTF-16 码元排序，补充字符时两者不一致。
                int i = 0, j = 0;
                while (i < a.length() && j < b.length()) {
                    int ca = a.codePointAt(i);
                    int cb = b.codePointAt(j);
                    if (ca != cb) return ca < cb ? -1 : 1;
                    i += Character.charCount(ca);
                    j += Character.charCount(cb);
                }
                return Integer.compare(a.length() - i, b.length() - j);
            }
        });

        sb.append('{');
        boolean first = true;
        for (String key : keys) {
            if (!first) sb.append(',');
            first = false;
            writeString(sb, key);
            sb.append(':');
            write(sb, obj.opt(key));
        }
        sb.append('}');
    }

    private static void writeArray(StringBuilder sb, JSONArray arr) throws JSONException {
        sb.append('[');
        for (int i = 0; i < arr.length(); i++) {
            if (i > 0) sb.append(',');
            write(sb, arr.get(i));
        }
        sb.append(']');
    }

    /** Python 的字符串转义：只转义引号、反斜杠和控制字符，非 ASCII 原样输出。 */
    private static void writeString(StringBuilder sb, String s) {
        sb.append('"');
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"':
                    sb.append("\\\"");
                    break;
                case '\\':
                    sb.append("\\\\");
                    break;
                case '\b':
                    sb.append("\\b");
                    break;
                case '\t':
                    sb.append("\\t");
                    break;
                case '\n':
                    sb.append("\\n");
                    break;
                case '\f':
                    sb.append("\\f");
                    break;
                case '\r':
                    sb.append("\\r");
                    break;
                default:
                    if (c < 0x20) {
                        sb.append("\\u");
                        sb.append(HEX[(c >> 12) & 0xF]);
                        sb.append(HEX[(c >> 8) & 0xF]);
                        sb.append(HEX[(c >> 4) & 0xF]);
                        sb.append(HEX[c & 0xF]);
                    } else {
                        sb.append(c);
                    }
                    break;
            }
        }
        sb.append('"');
    }

    private static final char[] HEX = "0123456789abcdef".toCharArray();
}
