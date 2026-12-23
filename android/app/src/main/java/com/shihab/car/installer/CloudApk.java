package com.shihab.car.installer;

import android.content.Context;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.security.MessageDigest;
import java.util.Iterator;

/**
 * 云端 APK 下载，与 PC 端 DiPlay3.1 的 cloud_apk.py 行为一致：
 * 读取内置清单（可选远程验签刷新），按对象名从 OSS 下载加密资源，
 * 用 SHA-256 派生密钥 + SHAKE256 分块异或解密，并校验明文 SHA-256。
 */
final class CloudApk {

    private static final int MAX_RETRIES = 3;
    private static final int CONNECT_TIMEOUT = 15000;
    private static final int READ_TIMEOUT = 60000;

    interface Progress {
        void onProgress(long done, long total);
    }

    /** 内置清单已移除：只走联网签名清单。 */
    static RemoteManifest.Result loadBundled(Context ctx) {
        return null;
    }

    /** 最近一次远程清单失败原因（诊断用） */
    static String lastManifestError = "";

    /** best-effort 远程刷新：验签或网络失败时返回 null，调用方保留内置清单。 */
    static RemoteManifest.Result refreshRemote(String licenseKey) {
        lastManifestError = "";
        try {
            return RemoteManifest.fetch(RemoteManifest.DEFAULT_URL, licenseKey);
        } catch (Exception e) {
            lastManifestError = String.valueOf(e.getMessage());
            return null;
        }
    }

    private static RemoteManifest.Result parsePayload(JSONObject payload) throws Exception {
        if (payload.optInt("version", 0) != 1) throw new Exception("云端清单版本不支持");
        String baseUrl = payload.optString("base_url", "");
        if (!baseUrl.startsWith("https://")) throw new Exception("云端清单 base_url 非法");
        RemoteManifest.Result r = new RemoteManifest.Result();
        r.baseUrl = baseUrl.replaceAll("/+$", "") + "/";
        r.generatedAt = payload.optString("generated_at", "");
        JSONObject files = payload.optJSONObject("files");
        if (files == null || files.length() == 0) throw new Exception("云端清单为空");
        Iterator<String> it = files.keys();
        while (it.hasNext()) {
            String name = it.next();
            JSONObject o = files.getJSONObject(name);
            RemoteManifest.FileEntry fe = new RemoteManifest.FileEntry();
            fe.file = name;
            fe.object = o.optString("object", name);
            fe.nonce = o.optString("nonce", "");
            fe.sha256 = o.optString("sha256", "").toLowerCase();
            fe.size = o.optLong("size", 0);
            fe.pkg = o.optString("package", "");
            fe.version = o.optString("version", "");
            fe.hideCloud = o.optBoolean("hide_cloud", false);
            // 分发范围标记：只在车机商店上架的应用，不进云端应用列表
            if (fe.hideCloud) continue;
            validate(fe);
            r.files.put(name, fe);
        }
        return r;
    }

    private static void validate(RemoteManifest.FileEntry fe) throws Exception {
        String low = fe.file.toLowerCase();
        if (!low.endsWith(".apk") || fe.file.contains("/") || fe.file.contains("\\"))
            throw new Exception("APK 名称非法：" + fe.file);
        if (fe.size <= 0) throw new Exception("清单条目损坏：" + fe.file);
        if (!fe.sha256.matches("[0-9a-f]{64}")) throw new Exception("校验值非法：" + fe.file);
        // 明文体系（2026-12-22）：object 为 APK 文件名（含中文，如 55p-亿连手机互联.apk）；
        // 兼容旧的 64 位 hash 对象名。禁止路径穿越即可，不限制字符集。
        if (fe.object.isEmpty() || fe.object.contains("/") || fe.object.contains("\\")
                || fe.object.contains("..")) throw new Exception("对象名非法：" + fe.file);
        if (!fe.nonce.isEmpty()) {
            if (!fe.nonce.matches("[0-9a-f]{32}")) throw new Exception("随机量非法：" + fe.file);
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            md.update(fe.file.getBytes("UTF-8"));
            md.update((byte) '|');
            md.update(CloudCrypto.hexToBytes(fe.nonce));
            if (!CloudCrypto.hexDigest(md).equals(fe.object))
                throw new Exception("对象名与文件名不匹配：" + fe.file);
        }
    }

    /** 下载并解密一个 APK 到 dest；失败自动重试，不遗留 .part 文件。 */
    static void download(RemoteManifest.Result manifest, String name, File dest, Progress progress,
                         String licenseKey) throws Exception {
        RemoteManifest.FileEntry fe = manifest.files.get(name);
        if (fe == null) throw new Exception("云端清单中没有：" + name);
        // 1.5.4：下载地址带对象哈希前 8 位，绕开 Cloudflare 对 R2 的 404 负缓存。
        // 对象名即内容哈希，同一对象参数不变（仍可复用缓存），换包自动换参数。
        String url = appendVersion(manifest.baseUrl + URLEncoder.encode(fe.object, "UTF-8"),
                fe.object);
        File part = new File(dest.getAbsolutePath() + ".part");
        Exception last = null;
        for (int attempt = 1; attempt <= MAX_RETRIES; attempt++) {
            try {
                downloadOnce(url, fe, dest, part, progress, licenseKey);
                return;
            } catch (Exception e) {
                last = e;
                //noinspection ResultOfMethodCallIgnored
                part.delete();
                if (attempt < MAX_RETRIES) {
                    try {
                        Thread.sleep(1500L * attempt);
                    } catch (InterruptedException ie) {
                        Thread.currentThread().interrupt();
                        break;
                    }
                }
            }
        }
        throw last != null ? last : new Exception("下载失败");
    }

    /** 给 URL 追加 v=<对象名前8位>；已有 v= 先剥掉，保证幂等。 */
    private static String appendVersion(String url, String tag) {
        if (url == null || url.length() == 0) return url;
        String t = tag == null ? "" : tag;
        if (t.length() > 8) t = t.substring(0, 8);
        int q = url.indexOf('?');
        String base = q >= 0 ? url.substring(0, q) : url;
        String query = q >= 0 ? url.substring(q + 1) : "";
        StringBuilder sb = new StringBuilder();
        for (String p : query.split("&")) {
            if (p.length() == 0 || p.startsWith("v=")) continue;
            if (sb.length() > 0) sb.append('&');
            sb.append(p);
        }
        if (sb.length() > 0) sb.append('&');
        sb.append("v=").append(t.length() == 0 ? "0" : t);
        return base + "?" + sb;
    }

    private static void downloadOnce(String url, RemoteManifest.FileEntry fe, File dest,
                                     File part, Progress progress, String licenseKey) throws Exception {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(url).openConnection();
            conn.setConnectTimeout(CONNECT_TIMEOUT);
            conn.setReadTimeout(READ_TIMEOUT);
            conn.setRequestProperty("User-Agent", "DiPlay-Toolbox/3.1 (Android)");
            conn.setRequestProperty("Accept-Encoding", "identity");
            if (licenseKey != null && !licenseKey.isEmpty()) {
                conn.setRequestProperty("X-License-Key", licenseKey);
            }
            int code = conn.getResponseCode();
            if (code != 200) throw new Exception("云端返回 HTTP " + code);
            long declared = conn.getContentLengthLong();
            if (declared > 0 && declared != fe.size) throw new Exception("云端文件大小与清单不一致");

            CloudCrypto.Progress cp = progress == null ? null
                    : (done, total) -> progress.onProgress(done, total);
            try (InputStream in = new BufferedInputStream(conn.getInputStream());
                 OutputStream out = new FileOutputStream(part)) {
                if (!fe.nonce.isEmpty()) {
                    byte[] key = CloudCrypto.deriveKey(CloudCrypto.hexToBytes(fe.nonce), fe.file);
                    CloudCrypto.Result r = CloudCrypto.decrypt(in, out, key, fe.size, cp);
                    if (r.bytes != fe.size) throw new Exception("下载不完整：" + r.bytes + "/" + fe.size);
                    if (!r.sha256.equals(fe.sha256)) throw new Exception("安装包 SHA-256 校验失败");
                } else {
                    MessageDigest md = MessageDigest.getInstance("SHA-256");
                    byte[] buf = new byte[CloudCrypto.CHUNK_SIZE];
                    long done = 0;
                    int n;
                    while ((n = in.read(buf)) > 0) {
                        out.write(buf, 0, n);
                        md.update(buf, 0, n);
                        done += n;
                        if (progress != null) progress.onProgress(done, fe.size);
                    }
                    out.flush();
                    if (done != fe.size) throw new Exception("下载不完整：" + done + "/" + fe.size);
                    if (!CloudCrypto.hexDigest(md).equals(fe.sha256)) throw new Exception("安装包 SHA-256 校验失败");
                }
            }
            if (dest.exists()) {
                //noinspection ResultOfMethodCallIgnored
                dest.delete();
            }
            if (!part.renameTo(dest)) throw new Exception("无法保存安装包");
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static String readAll(InputStream is) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = is.read(buf)) > 0) bos.write(buf, 0, n);
        return new String(bos.toByteArray(), "UTF-8");
    }
}