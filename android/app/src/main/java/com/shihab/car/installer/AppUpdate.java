package com.shihab.car.installer;

import android.util.Base64;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * 应用更新：拉取 Ed25519 签名的更新清单，比对版本号后下载新包并交给系统安装器。
 *
 * 清单格式与云端 APK 清单同源：
 * {"payload": {...}, "signature": "<base64>"}
 * 签名对象是 payload 的规范化 JSON 字节，只有验签通过的信息才会被采用。
 * 更新包同样走 CloudApk 的加密下载链路，OSS 默认域名不允许直接下 .apk。
 */
final class AppUpdate {

    /**
     * 更新清单地址，由 PC 端 toolbox_update.py 签名后上传。
     * 1.5.7 起改走 api.example.invalid（国内轻量服务器 .163 反代到 Worker → R2）：
     * 中国移动网络对 Cloudflare 全 IP 段下发 TCP RST，直连 CF 的域名（含 R2 自定义域
     * toolbox.example.invalid）在 4G 下 Connection reset，改走国内入口后 4G/WiFi 均可用。
     */
    static final String MANIFEST_URL =
            "https://api.example.invalid/diplay/toolbox/app_update.json";

    private static final int MAX_SIZE = 256 * 1024;

    /** 更新清单内容 */
    static final class Info {
        String version = "";
        int versionCode = 0;
        String notes = "";
        String file = "";
        String baseUrl = "";
        final RemoteManifest.FileEntry entry = new RemoteManifest.FileEntry();
    }

    private AppUpdate() {
    }

    /** 拉取并验签更新清单 */
    static Info fetch() throws Exception {
        // Cloudflare 会把 R2 自定义域名的 404 负缓存 24 小时，带时间戳保证每次是新缓存键
        String json = httpGet(bustCache(MANIFEST_URL));
        JSONObject wrapper = new JSONObject(json);
        JSONObject payload = wrapper.getJSONObject("payload");
        byte[] signature;
        try {
            signature = Base64.decode(wrapper.getString("signature"), Base64.DEFAULT);
        } catch (Exception e) {
            throw new Exception("更新清单签名编码错误");
        }
        byte[] message = CanonicalJson.canonicalize(payload);
        if (!Ed25519.verify(CloudCrypto.hexToBytes(RemoteManifest.PUBLIC_KEY_HEX), message, signature)) {
            throw new Exception("更新清单签名校验失败");
        }

        Info info = new Info();
        info.version = payload.optString("version", "");
        info.versionCode = payload.optInt("version_code", 0);
        info.notes = payload.optString("notes", "");
        info.file = payload.optString("file", "");
        info.baseUrl = payload.optString("base_url", "");
        info.entry.file = info.file;
        info.entry.object = payload.optString("object", "");
        info.entry.nonce = payload.optString("nonce", "");
        info.entry.sha256 = payload.optString("sha256", "");
        info.entry.size = payload.optLong("size", 0);

        if (info.versionCode <= 0) throw new Exception("更新清单缺少版本号");
        if (!info.file.endsWith(".apk") || info.file.contains("/") || info.file.contains("\\"))
            throw new Exception("更新清单文件名非法");
        if (!info.baseUrl.startsWith("https://")) throw new Exception("更新清单下载地址非法");
        if (!info.entry.sha256.matches("[0-9a-f]{64}")) throw new Exception("更新清单校验值非法");
        if (!info.entry.object.matches("[0-9a-f]{64}")) throw new Exception("更新清单对象名非法");
        if (!info.entry.nonce.isEmpty() && !info.entry.nonce.matches("[0-9a-f]{32}"))
            throw new Exception("更新清单随机量非法");
        if (info.entry.size <= 0) throw new Exception("更新清单缺少文件大小");
        return info;
    }

    /** 把更新清单拼成只含一个文件的云端清单，复用 CloudApk 的下载解密链路 */
    static RemoteManifest.Result toManifest(Info info) {
        RemoteManifest.Result r = new RemoteManifest.Result();
        r.baseUrl = info.baseUrl.replaceAll("/+$", "") + "/";
        r.files.put(info.file, info.entry);
        return r;
    }

    /** 下载更新包到 dest */
    static void download(Info info, File dest, CloudApk.Progress progress) throws Exception {
        // 工具箱自身更新包不需要授权码（toolbox/assets 走公开链路）
        CloudApk.download(toManifest(info), info.file, dest, progress, "");
    }

    /** 清单 URL 加时间戳，绕开 CDN 边缘的 404 负缓存；已有参数时追加 &t= */
    private static String bustCache(String url) {
        if (url == null || url.length() == 0) return url;
        String sep = url.indexOf('?') >= 0 ? "&" : "?";
        return url + sep + "t=" + System.currentTimeMillis();
    }

    private static String httpGet(String url) throws Exception {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setConnectTimeout(12000);
            conn.setReadTimeout(20000);
            conn.setRequestProperty("User-Agent", "DiPlay-Toolbox (Android)");
            conn.setRequestProperty("Cache-Control", "no-cache");
            int code = conn.getResponseCode();
            if (code != 200) throw new Exception("更新服务器返回 HTTP " + code);
            InputStream in = new BufferedInputStream(conn.getInputStream());
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int total = 0;
            int n;
            while ((n = in.read(buf)) > 0) {
                bos.write(buf, 0, n);
                total += n;
                if (total > MAX_SIZE) throw new Exception("更新清单过大");
            }
            in.close();
            return new String(bos.toByteArray(), "UTF-8");
        } finally {
            if (conn != null) conn.disconnect();
        }
    }
}
