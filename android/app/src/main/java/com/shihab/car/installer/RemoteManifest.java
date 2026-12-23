package com.shihab.car.installer;

import android.util.Base64;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 远程签名清单：拉取并用内置 Ed25519 公钥验签。
 *
 * 清单由 PC 端 DiPlay 工具（cloud_prepare.py）签发，格式为
 * {"payload": {...}, "signature": "<base64>"}，签名对象是 payload 的
 * 规范化 JSON 字节。只有验签通过的资源信息才会被商店采用。
 */
final class RemoteManifest {

    static final String DEFAULT_URL =
            "https://api.example.invalid/diplay/apk/manifest.json";

    /** 更新清单/应用商店清单验签公钥（与 DiPlay/cloud_remote.py 一致）。 */
    static final String PUBLIC_KEY_HEX =
            "833a8bdcea8b748add49e9cc6706e8890c656795240ec4e73aa67a3b96f9521a";

    /**
     * 工具箱授权名单专用公钥（2026-12-21 起独立于应用商店）。
     * 工具箱三端(安卓/iOS/PC)共用这一把，名单由 ed25519_toolbox_private.pem 签发；
     * 与应用商店授权彻底隔离——商店公钥验不过工具箱名单，反之亦然。
     */
    static final String LICENSE_PUBLIC_KEY_HEX =
            "79553822893c55c95450f54283806dd1ec71c8446d50f6dcea4f89f51b691781";

    private static final int MAX_SIZE = 1024 * 1024;

    static final class FileEntry {
        String file;
        String object;
        String nonce;
        String sha256;
        long size;
        /** 清单里带的包名与版本号；用于判断车机上是否已装旧版本 */
        String pkg = "";
        String version = "";
        /**
         * 分发范围标记：true 表示这个应用只在车机的应用商店里上架，
         * 不出现在云端应用列表（车机商店照常显示、照常能装）。
         */
        boolean hideCloud = false;
    }

    static final class Result {
        String baseUrl = "";
        String generatedAt = "";
        final Map<String, FileEntry> files = new LinkedHashMap<String, FileEntry>();
    }

    static Result fetch(String url, String licenseKey) throws Exception {
        HttpURLConnection conn = null;
        try {
            URL u = new URL(bustCache(url));
            conn = (HttpURLConnection) u.openConnection();
            conn.setConnectTimeout(12000);
            conn.setReadTimeout(20000);
            conn.setRequestProperty("User-Agent", "DiPlay-Store");
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Cache-Control", "no-cache");
            if (licenseKey != null && !licenseKey.isEmpty()) {
                conn.setRequestProperty("X-License-Key", licenseKey);
            }
            int code = conn.getResponseCode();
            if (code != 200) throw new Exception("HTTP " + code);
            InputStream in = new BufferedInputStream(conn.getInputStream());
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int total = 0;
            int n;
            while ((n = in.read(buf)) > 0) {
                bos.write(buf, 0, n);
                total += n;
                if (total > MAX_SIZE) throw new Exception("清单过大");
            }
            in.close();
            return verify(new String(bos.toByteArray(), "UTF-8"));
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    /**
     * 清单 URL 追加时间戳，绕开 Cloudflare 对 R2 自定义域名的边缘缓存。
     * 不加这个参数，车机可能拉到 24 小时前的旧清单（新上架的应用看不到）。
     */
    static String bustCache(String url) {
        if (url == null || url.length() == 0) return url;
        String sep = url.indexOf('?') >= 0 ? "&" : "?";
        return url + sep + "t=" + System.currentTimeMillis();
    }

    static Result verify(String json) throws Exception {
        JSONObject wrapper = new JSONObject(json);
        JSONObject payload = wrapper.getJSONObject("payload");
        byte[] signature;
        try {
            signature = Base64.decode(wrapper.getString("signature"), Base64.DEFAULT);
        } catch (Exception e) {
            throw new Exception("清单签名编码错误");
        }

        byte[] message = CanonicalJson.canonicalize(payload);
        if (!Ed25519.verify(CloudCrypto.hexToBytes(PUBLIC_KEY_HEX), message, signature)) {
            throw new Exception("清单签名校验失败");
        }

        Result r = new Result();
        r.baseUrl = payload.optString("base_url", "");
        r.generatedAt = payload.optString("generated_at", "");
        JSONObject files = payload.optJSONObject("files");
        if (files != null) {
            Iterator<String> it = files.keys();
            while (it.hasNext()) {
                String name = it.next();
                JSONObject o = files.getJSONObject(name);
                FileEntry fe = new FileEntry();
                fe.file = name;
                fe.object = o.optString("object", name);
                fe.nonce = o.optString("nonce", "");
                fe.sha256 = o.optString("sha256", "");
                fe.size = o.optLong("size", 0);
                fe.pkg = o.optString("package", "");
                fe.version = o.optString("version", "");
                checkEntry(fe);
                r.files.put(name, fe);
            }
        }
        return r;
    }

    /**
     * 对象名核对。明文体系（2026-12-22）下 object 就是 APK 文件名（可含中文）、
     * 无 nonce；旧加密体系下 object 由「文件名 | nonce」派生，仍需核对防张冠李戴。
     * 两条路径共用同一份签名清单，必须同时兼容，否则明文清单会被整份判死。
     */
    private static void checkEntry(FileEntry fe) throws Exception {
        if (fe.sha256 == null || !fe.sha256.matches("[0-9a-f]{64}"))
            throw new Exception("校验值非法：" + fe.file);
        boolean isPlain = fe.nonce == null || fe.nonce.isEmpty();
        if (isPlain) {
            // 明文对象：只禁路径穿越，允许中文文件名
            if (fe.object == null || fe.object.isEmpty() || fe.object.contains("/")
                    || fe.object.contains("\\") || fe.object.contains(".."))
                throw new Exception("对象名非法：" + fe.file);
            return;
        }
        if (!fe.object.matches("[0-9a-f]{64}")) throw new Exception("对象名非法：" + fe.file);
        if (!fe.nonce.matches("[0-9a-f]{32}")) throw new Exception("随机量非法：" + fe.file);
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        md.update(fe.file.getBytes("UTF-8"));
        md.update((byte) '|');
        md.update(CloudCrypto.hexToBytes(fe.nonce));
        if (!CloudCrypto.hexDigest(md).equals(fe.object)) {
            throw new Exception("对象名与文件名不匹配：" + fe.file);
        }
    }
}
