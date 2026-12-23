package com.shihab.car.installer;

import android.content.Context;
import android.os.Build;
import android.provider.Settings;
import android.util.Base64;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.text.SimpleDateFormat;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;

/**
 * 云端功能授权：云端名单 + 16 位授权码。
 *
 * 名单由发码工具 DiPlayKeyGen 签发并上传到 OSS，结构为
 * {"payload":{"version":1,"generated_at":"...","licenses":{"<12位设备码>":
 *  {"key":"<16位授权码>","expire":"yyyy-MM-dd 或空串","note":""}}},"signature":"<base64>"}
 * 签名对象是 payload 的规范化 JSON 字节，只有验签通过的名单才会被采用。
 *
 * 激活必须联网：拉名单 → 验签 → 找本机 → 比对授权码 → 检查到期日。
 * 激活后整份签名名单缓存在本机，断网也能照常启动；每次启动再静默拉一次新名单，
 * 云端把本机删掉、换授权码或到期都会锁回未授权。
 *
 * 设备码 = Crockford Base32(SHA-256("diplay-lic-v1|"+ANDROID_ID|MODEL|MANUFACTURER|BRAND) 前 7 字节)，
 * 与发码工具使用同一套规则。公钥与云端清单同一把，App 里没有签发能力。
 */
final class License {

    /** 没有授权码时打开的购买页面 */
    static final String BUY_URL = "https://www.example.invalid/";

    /**
     * 工具箱授权名单地址（2026-12-21 起独立于应用商店）。
     * 名单由独立私钥 ed25519_toolbox_private.pem 签发，只给工具箱三端用；
     * 走国内反代链路(api.example.invalid → .163 → Worker → R2)，4G/WiFi 均可访问。
     * 不再读取 OSS 的 licenses.json（已删除，且与商店共用）。
     */
    static final String LIST_URL =
            "https://api.example.invalid/diplay/toolbox/licenses_toolbox.json";

    /** 设备码派生前缀，异或存储避免明文出现在 dex 里 */
    private static final String DEVICE_PREFIX = Obf.decode(new byte[]{
            0x63, 0x7d, 0x51, 0x42, 0x5a, 0x31, 0x78, 0x0e,
            0x06, 0x1f, (byte) 0xa4, (byte) 0xe0, (byte) 0x92, (byte) 0xcc
    });
    private static final String ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
    private static final String PREF = "car_installer";
    private static final String KEY_LICENSE_KEY = "license_key";
    private static final String KEY_CACHED_LIST = "license_list";
    private static final String KEY_LAST_SEEN = "last_seen_ms";
    private static final int MAX_SIZE = 1024 * 1024;
    private static final long DAY_MILLIS = 24L * 60 * 60 * 1000;

    private License() {
    }

    /** 名单里的一个授权条目 */
    static final class Entry {
        String key = "";      // 旧版明文名单（兼容）
        String digest = "";   // 新版指纹名单：SHA-256(授权码) 前16位 hex
        String expire = "";
        String note = "";
    }

    /** 本机设备码，形如 A1B2-C3D4-E5F6 */
    static String deviceCode(Context c) {
        try {
            String id = Settings.Secure.getString(c.getContentResolver(), Settings.Secure.ANDROID_ID);
            String raw = DEVICE_PREFIX + safe(id) + "|" + safe(Build.MODEL) + "|"
                    + safe(Build.MANUFACTURER) + "|" + safe(Build.BRAND);
            byte[] h = MessageDigest.getInstance("SHA-256").digest(raw.getBytes("UTF-8"));
            return group(base32(h, 7), 4);
        } catch (Exception e) {
            return "0000-0000-0000";
        }
    }

    /**
     * 拉取并验签云端名单，成功后写入本机缓存。
     *
     * <p>只拉 OSS 一份：发码工具 DiPlayKeyGen 也只写 OSS，读写同源，
     * 刚发出来的码立刻就能激活，不需要等任何同步。
     */
    static Map<String, Entry> fetchList(Context c) throws Exception {
        String blocked = Integrity.guard(c);
        if (blocked != null) throw new Exception(blocked);
        String json = httpGet(LIST_URL);
        Map<String, Entry> licenses = parseList(json);
        prefs(c).edit().putString(KEY_CACHED_LIST, json).apply();
        return licenses;
    }

    /** 读取本机缓存的签名名单并验签；没有缓存时抛异常 */
    static Map<String, Entry> cachedList(Context c) throws Exception {
        String blocked = Integrity.guard(c);
        if (blocked != null) throw new Exception(blocked);
        String json = prefs(c).getString(KEY_CACHED_LIST, "");
        if (json == null || json.isEmpty()) throw new Exception("本机还没有授权名单");
        return parseList(json);
    }

    /** 解析并验签一份名单原文；签名不通过直接抛异常 */
    static Map<String, Entry> parseList(String json) throws Exception {
        JSONObject wrapper = new JSONObject(json);
        JSONObject payload = wrapper.getJSONObject("payload");
        byte[] signature;
        try {
            signature = Base64.decode(wrapper.getString("signature"), Base64.DEFAULT);
        } catch (Exception e) {
            throw new Exception("授权名单签名编码错误");
        }
        byte[] message = CanonicalJson.canonicalize(payload);
        if (!Ed25519.verify(CloudCrypto.hexToBytes(RemoteManifest.LICENSE_PUBLIC_KEY_HEX), message, signature)) {
            throw new Exception("授权名单签名校验失败");
        }

        Map<String, Entry> licenses = new LinkedHashMap<String, Entry>();
        JSONObject list = payload.optJSONObject("licenses");
        if (list == null) throw new Exception("授权名单缺少 licenses");
        Iterator<String> it = list.keys();
        while (it.hasNext()) {
            String device = it.next();
            JSONObject o = list.optJSONObject(device);
            if (o == null) continue;
            Entry e = new Entry();
            e.key = o.optString("key", "");
            e.digest = o.optString("digest", "");
            e.expire = o.optString("expire", "");
            e.note = o.optString("note", "");
            licenses.put(normalize(device), e);
        }
        return licenses;
    }

    /**
     * 用名单校验本机授权。
     *
     * @return null 表示通过；否则返回可直接展示给用户的原因
     */
    /** 授权码指纹：SHA-256 前 8 字节 hex（与发码工具/商店名单一致） */
    static String keyDigest(String key) {
        try {
            byte[] h = MessageDigest.getInstance("SHA-256").digest(key.getBytes("UTF-8"));
            StringBuilder sb = new StringBuilder(16);
            for (int i = 0; i < 8; i++) sb.append(String.format("%02x", h[i] & 0xFF));
            return sb.toString();
        } catch (Exception e) {
            return "";
        }
    }

    static String check(Context c, Map<String, Entry> licenses, String inputKey) {
        String blocked = Integrity.guard(c);
        if (blocked != null) return blocked;
        if (licenses == null) return "本机还没有授权名单";
        String device = normalize(deviceCode(c));
        if (device.length() != 12) return "本机设备码异常，无法校验授权";
        Entry entry = licenses.get(device);
        if (entry == null) return "云端授权名单里没有本机";
        String key = normalize(inputKey);
        if (key.length() != 16) return "授权码应为 16 位";
        // 安全加固：优先比对指纹（名单不再存明文授权码）；兼容旧明文名单。
        if (!entry.digest.isEmpty()) {
            String d = keyDigest(key);
            if (!d.equalsIgnoreCase(entry.digest)) return "授权码与云端记录不一致";
        } else if (!key.equals(normalize(entry.key))) {
            return "授权码与云端记录不一致";
        }
        long expire = expireAt(entry.expire);
        if (expire < 0) return "授权名单里的到期日格式不正确";
        if (expire > 0 && now(c) > expire) return "该授权已过期";
        return null;
    }

    /** 名单条目的到期时刻；expire 为空串时返回 0（永久），格式非法返回 -1 */
    static long expireAt(String expire) {
        if (expire == null || expire.trim().isEmpty()) return 0L;
        try {
            SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
            f.setTimeZone(TimeZone.getTimeZone("UTC"));  // 与 Worker UTC 到期判定对齐
            f.setLenient(false);
            // 到期日当天仍然有效
            return f.parse(expire.trim()).getTime() + DAY_MILLIS;
        } catch (Exception e) {
            return -1L;
        }
    }

    /** 「关于」页展示的授权状态 */
    static String statusText(Context c, Map<String, Entry> licenses, String key) {
        if (check(c, licenses, key) != null) return "未授权";
        Entry entry = licenses.get(normalize(deviceCode(c)));
        long expire = expireAt(entry.expire);
        if (expire == 0) return "永久授权";
        return "有效期至 " + entry.expire.trim();
    }

    /** 记下本机授权码 */
    static void saveKey(Context c, String key) {
        prefs(c).edit().putString(KEY_LICENSE_KEY, normalize(key)).apply();
    }

    /** 本机保存的授权码 */
    static String storedKey(Context c) {
        String key = prefs(c).getString(KEY_LICENSE_KEY, "");
        return key == null ? "" : key;
    }

    /** 记录见过的最大时间戳，供回拨判断使用 */
    static void touch(Context c) {
        long real = System.currentTimeMillis();
        long last = prefs(c).getLong(KEY_LAST_SEEN, 0);
        if (real > last) prefs(c).edit().putLong(KEY_LAST_SEEN, real).apply();
    }

    /** 到期判断用的“现在”：取当前时间与历史最大时间的较大者 */
    static long now(Context c) {
        long real = System.currentTimeMillis();
        long last = prefs(c).getLong(KEY_LAST_SEEN, 0);
        return Math.max(real, last);
    }

    private static android.content.SharedPreferences prefs(Context c) {
        return c.getSharedPreferences(PREF, Context.MODE_PRIVATE);
    }

    /** 去掉分隔符并统一大小写，O→0、I/L→1，方便手抄录入 */
    static String normalize(String s) {
        if (s == null) return "";
        StringBuilder sb = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); i++) {
            char ch = Character.toUpperCase(s.charAt(i));
            if (ch == 'O') ch = '0';
            else if (ch == 'I' || ch == 'L') ch = '1';
            if (ALPHABET.indexOf(ch) >= 0) sb.append(ch);
        }
        return sb.toString();
    }

    /** 每 4 位插一个连字符，方便阅读 */
    static String group(String s, int step) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < s.length(); i++) {
            if (i > 0 && i % step == 0) sb.append('-');
            sb.append(s.charAt(i));
        }
        return sb.toString();
    }

    private static String base32(byte[] data, int use) {
        StringBuilder sb = new StringBuilder();
        int buffer = 0;
        int bits = 0;
        for (int i = 0; i < use && i < data.length; i++) {
            buffer = (buffer << 8) | (data[i] & 0xFF);
            bits += 8;
            while (bits >= 5) {
                sb.append(ALPHABET.charAt((buffer >> (bits - 5)) & 31));
                bits -= 5;
                buffer &= (1 << bits) - 1;
            }
        }
        if (bits > 0) sb.append(ALPHABET.charAt((buffer << (5 - bits)) & 31));
        return sb.toString();
    }

    private static String safe(String s) {
        return s == null ? "" : s;
    }

    private static String httpGet(String url) throws Exception {
        HttpURLConnection conn = null;
        try {
            // 追加时间戳，避免 Cloudflare 边缘缓存旧名单导致新授权迟迟不生效
            String sep = url.indexOf('?') >= 0 ? "&" : "?";
            conn = (HttpURLConnection) new URL(url + sep + "t=" + System.currentTimeMillis())
                    .openConnection();
            conn.setConnectTimeout(12000);
            conn.setReadTimeout(20000);
            conn.setRequestProperty("User-Agent", "DiPlay-Toolbox (Android)");
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Cache-Control", "no-cache");
            int code = conn.getResponseCode();
            if (code != 200) throw new Exception("云端验证失败：HTTP " + code);
            InputStream in = new BufferedInputStream(conn.getInputStream());
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int total = 0;
            int n;
            while ((n = in.read(buf)) > 0) {
                bos.write(buf, 0, n);
                total += n;
                if (total > MAX_SIZE) throw new Exception("授权名单过大");
            }
            in.close();
            return new String(bos.toByteArray(), "UTF-8");
        } finally {
            if (conn != null) conn.disconnect();
        }
    }
}
