package com.shihab.car.installer;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Debug;

import java.security.MessageDigest;

/**
 * 运行时完整性自检。
 *
 * <p>release 构建时由 Gradle 读取签名证书，把 SHA-256 指纹异或后写进
 * BuildConfig.SIGNATURE_FP；这里还原并与本包实际签名比对。二次签名（破解者
 * 改完 smali 再用自己的证书签名）会直接判定为篡改，授权路径随之拒绝工作。
 *
 * <p>另附一层调试器检测：仅在授权校验路径启用，不影响 adb shell / USB 调试。
 */
final class Integrity {

    private static volatile Boolean cachedValid;

    private Integrity() {
    }

    /** Application.onCreate 预热，避免第一次授权校验时才读签名 */
    static void warmUp(Context ctx) {
        valid(ctx);
    }

    /**
     * 发现异常时返回给用户的原因；正常返回 null。
     */
    static String guard(Context ctx) {
        if (!valid(ctx)) return "应用完整性校验失败，请卸载后重装官方版本";
        if (Debug.isDebuggerConnected() || Debug.waitingForDebugger()) {
            return "检测到调试器，授权校验已暂停";
        }
        return null;
    }

    private static boolean valid(Context ctx) {
        Boolean v = cachedValid;
        if (v == null) {
            v = verifySignature(ctx);
            cachedValid = v;
        }
        return v;
    }

    private static boolean verifySignature(Context ctx) {
        try {
            PackageManager pm = ctx.getPackageManager();
            PackageInfo info = pm.getPackageInfo(ctx.getPackageName(), PackageManager.GET_SIGNATURES);
            Signature[] sigs = info.signatures;
            if (sigs == null || sigs.length == 0) return false;

            String expected = expectedFingerprint();
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            for (Signature sig : sigs) {
                if (hex(md.digest(sig.toByteArray())).equals(expected)) return true;
            }
            return false;
        } catch (Throwable t) {
            return false;
        }
    }

    /** 还原构建期异或混淆的证书指纹 */
    private static String expectedFingerprint() {
        String s = BuildConfig.SIGNATURE_FP;
        int n = s.length() / 2;
        byte[] out = new byte[n];
        for (int i = 0; i < n; i++) {
            int v = Integer.parseInt(s.substring(i * 2, i * 2 + 2), 16);
            out[i] = (byte) (v ^ ((i * 37 + 11) & 0xFF));
        }
        return hex(out);
    }

    private static String hex(byte[] data) {
        char[] digits = "0123456789abcdef".toCharArray();
        char[] out = new char[data.length * 2];
        for (int i = 0; i < data.length; i++) {
            int v = data[i] & 0xFF;
            out[i * 2] = digits[v >>> 4];
            out[i * 2 + 1] = digits[v & 0x0F];
        }
        return new String(out);
    }
}
