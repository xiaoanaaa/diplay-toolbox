package com.shihab.car.installer;

/**
 * 轻量字符串隐藏：把敏感常量以逐字节异或后的 byte[] 存在源码里，
 * 避免明文直接出现在 dex 字符串池（strings / 反编译 grep 一把梭）。
 * 注意这只是提高门槛，不是密码学保护。
 */
final class Obf {

    private Obf() {
    }

    static String decode(byte[] enc) {
        char[] out = new char[enc.length];
        for (int i = 0; i < enc.length; i++) {
            out[i] = (char) ((enc[i] & 0xFF) ^ ((i * 13 + 7) & 0xFF));
        }
        return new String(out);
    }
}
