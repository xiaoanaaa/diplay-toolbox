package com.shihab.car.installer;

import com.android.apksig.ApkSigner;

import org.bouncycastle.asn1.x500.X500Name;
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter;
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder;
import org.bouncycastle.operator.ContentSigner;
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder;

import java.io.File;
import java.math.BigInteger;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.cert.X509Certificate;
import java.util.Collections;
import java.util.Date;

/**
 * 车机 APK 三平台重签名。
 *
 * 与 PC 端《三平台签名.py》保持同一套规则：
 * RSA 2048 密钥即时生成 → 自签证书（注入平台序列号）→ apksigner V1+V2+V3 签名（关闭 V4）。
 * 证书主题固定为 /C=CN/ST=Beijing/L=HaiDian/O=WTCL/OU=Android/CN=Android，有效期 10000 天。
 * 密钥只在内存中存在，签名结束即丢弃，因此三个平台包之间只有序列号不同。
 */
final class ApkSignHelper {

    private static final String SUBJECT = "C=CN,ST=Beijing,L=HaiDian,O=WTCL,OU=Android,CN=Android";
    private static final long VALID_DAYS = 10000L;
    private static final long DAY_MILLIS = 24L * 60 * 60 * 1000;

    private ApkSignHelper() {
    }

    /** 签名结果：输出文件与证书序列号 */
    static final class Result {
        File output;
        String serialHex = "";
        String signerDn = "";
    }

    /**
     * 按证书序列号签名。
     *
     * @param input   待签名的 APK
     * @param output  签名后的 APK
     * @param serialHex 证书序列号（十六进制），自定义平台时由使用者填写
     * @param apkMinSdk 待签名 APK 声明的 minSdkVersion；低于 24 时按 24 处理，
     *                  以便能加上 V2/V3 签名（V1 始终保留，低版本车机仍可安装）
     */
    static Result sign(File input, File output, String serialHex, int apkMinSdk) throws Exception {
        KeyPair keyPair = generateKeyPair();
        X509Certificate certificate = buildCertificate(keyPair, serialHex);

        if (output.exists() && !output.delete()) {
            throw new Exception("无法覆盖已有文件：" + output.getName());
        }

        ApkSigner.SignerConfig signerConfig = new ApkSigner.SignerConfig.Builder(
                "CERT", keyPair.getPrivate(), Collections.singletonList(certificate)).build();

        ApkSigner signer = new ApkSigner.Builder(Collections.singletonList(signerConfig))
                .setInputApk(input)
                .setOutputApk(output)
                .setCreatedBy("DiPlay工具箱")
                .setMinSdkVersion(Math.max(apkMinSdk, 24))
                .setV1SigningEnabled(true)
                .setV2SigningEnabled(true)
                .setV3SigningEnabled(true)
                .setV4SigningEnabled(false)
                .build();
        signer.sign();

        Result r = new Result();
        r.output = output;
        r.serialHex = certificate.getSerialNumber().toString(16);
        r.signerDn = certificate.getSubjectX500Principal().getName();
        return r;
    }

    private static KeyPair generateKeyPair() throws Exception {
        KeyPairGenerator generator = KeyPairGenerator.getInstance("RSA");
        generator.initialize(2048);
        return generator.generateKeyPair();
    }

    private static X509Certificate buildCertificate(KeyPair keyPair, String serialHex) throws Exception {
        X500Name dn = new X500Name(SUBJECT);
        BigInteger serial = new BigInteger(serialHex, 16);
        long now = System.currentTimeMillis();
        Date notBefore = new Date(now - DAY_MILLIS);
        Date notAfter = new Date(now + VALID_DAYS * DAY_MILLIS);

        JcaX509v3CertificateBuilder builder = new JcaX509v3CertificateBuilder(
                dn, serial, notBefore, notAfter, dn, keyPair.getPublic());
        ContentSigner signer = new JcaContentSignerBuilder("SHA256withRSA").build(keyPair.getPrivate());
        return new JcaX509CertificateConverter().getCertificate(builder.build(signer));
    }

    /** 读取 APK 声明的 minSdkVersion，解析失败时按 24 处理 */
    static int readMinSdk(android.content.Context context, File apk) {
        try {
            android.content.pm.PackageInfo info = context.getPackageManager()
                    .getPackageArchiveInfo(apk.getAbsolutePath(), 0);
            if (info != null && info.applicationInfo != null) {
                return info.applicationInfo.minSdkVersion;
            }
        } catch (Exception ignored) {
        }
        return 24;
    }

    /** 读取 APK 内已有证书的序列号（十六进制，无 0x 前缀） */
    static String apkSerial(File apk) {
        try (java.util.zip.ZipFile zip = new java.util.zip.ZipFile(apk)) {
            java.util.Enumeration<? extends java.util.zip.ZipEntry> entries = zip.entries();
            while (entries.hasMoreElements()) {
                java.util.zip.ZipEntry entry = entries.nextElement();
                String name = entry.getName().toUpperCase(java.util.Locale.US);
                if (!name.startsWith("META-INF/")) continue;
                if (!name.endsWith(".RSA") && !name.endsWith(".DSA") && !name.endsWith(".EC")) continue;
                try (java.io.InputStream in = zip.getInputStream(entry)) {
                    java.security.cert.CertificateFactory factory =
                            java.security.cert.CertificateFactory.getInstance("X.509");
                    java.security.cert.Certificate cert = factory.generateCertificate(in);
                    if (cert instanceof X509Certificate) {
                        return ((X509Certificate) cert).getSerialNumber().toString(16);
                    }
                }
            }
        } catch (Exception ignored) {
        }
        return "";
    }
}
