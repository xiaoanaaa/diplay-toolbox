package com.shihab.car.installer;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.Charset;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/**
 * DiPlay 云端加密资源的解密，与 PC 端 apk_pack.py 的加密算法完全一致：
 *
 * <pre>
 * key   = SHA-256(SECRET | 0x7C | nonce | 0x7C | 原始APK文件名)
 * 密文块 = 明文块 XOR SHAKE256(key | 小端 uint64 块序号)
 * </pre>
 *
 * 双方按 1 MiB 分块，故最后一块的密钥流长度等于该块实际长度。
 */
final class CloudCrypto {

    static final int CHUNK_SIZE = 1024 * 1024;

    /**
     * 与 apk_pack.py 的 SECRET 保持一致；两端必须同步修改。
     * 以逐字节异或形式存放，避免明文常量出现在 dex 里。
     */
    private static final String SECRET = Obf.decode(new byte[]{
            0x33, 0x77, 0x45, 0x1e, 0x5d, 0x70, 0x31, 0x57, 0x0e, 0x19,
            (byte) 0xb9, (byte) 0xf2, (byte) 0x9b, (byte) 0x83, (byte) 0x8f, (byte) 0xae, (byte) 0xe6, (byte) 0xd5, (byte) 0xc1, (byte) 0xc6,
            0x33, 0x79, 0x14, 0x00, 0x0a, 0x75, 0x68, 0x02, 0x12, (byte) 0xe4,
            (byte) 0xbd, (byte) 0xfe, (byte) 0x97, (byte) 0x81, (byte) 0xa0, (byte) 0xab, (byte) 0xef, (byte) 0x8d, (byte) 0xc5, 0x64,
            0x39, 0x78, 0x4f, 0x06, 0x26, 0x36, 0x6a, 0x5d, 0x13, (byte) 0xb2,
            (byte) 0xf0, (byte) 0xac, (byte) 0x9f, (byte) 0x8f, (byte) 0xa7, (byte) 0xea, (byte) 0xe8, (byte) 0xdf, (byte) 0xcb, 0x32,
            0x2a, 0x19, 0x1a, 0x0f
    });

    interface Progress {
        void onProgress(long done, long total);
    }

    static final class Result {
        long bytes;
        String sha256;
    }

    static byte[] hexToBytes(String hex) {
        if (hex == null) throw new IllegalArgumentException("hex 为空");
        String s = hex.trim();
        if (s.length() % 2 != 0) throw new IllegalArgumentException("hex 长度非法");
        byte[] out = new byte[s.length() / 2];
        for (int i = 0; i < out.length; i++) {
            int hi = Character.digit(s.charAt(i * 2), 16);
            int lo = Character.digit(s.charAt(i * 2 + 1), 16);
            if (hi < 0 || lo < 0) throw new IllegalArgumentException("hex 含非法字符");
            out[i] = (byte) ((hi << 4) | lo);
        }
        return out;
    }

    private static final Charset UTF8 = Charset.forName("UTF-8");

    static byte[] deriveKey(byte[] nonce, String fileName) throws NoSuchAlgorithmException {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        md.update(SECRET.getBytes(UTF8));
        md.update((byte) '|');
        md.update(nonce);
        md.update((byte) '|');
        md.update(fileName.getBytes(UTF8));
        return md.digest();
    }

    /**
     * 边读边解密，把明文写入 out，同时累积明文的 SHA-256。
     */
    static Result decrypt(InputStream in, OutputStream out, byte[] key, long total,
                          Progress progress) throws IOException {
        MessageDigest md = newSha256();
        byte[] cipher = new byte[CHUNK_SIZE];
        byte[] plain = new byte[CHUNK_SIZE];
        byte[] stream = new byte[key.length + 8];
        System.arraycopy(key, 0, stream, 0, key.length);

        long done = 0;
        long chunkIndex = 0;
        while (true) {
            int n = readFully(in, cipher, CHUNK_SIZE);
            if (n <= 0) break;

            for (int i = 0; i < 8; i++) {
                stream[key.length + i] = (byte) (chunkIndex >>> (8 * i));
            }
            Keccak.shake256(stream, stream.length, plain, n);
            for (int i = 0; i < n; i++) {
                plain[i] ^= cipher[i];
            }

            out.write(plain, 0, n);
            md.update(plain, 0, n);
            done += n;
            chunkIndex++;
            if (progress != null) progress.onProgress(done, total);
        }
        out.flush();

        Result r = new Result();
        r.bytes = done;
        r.sha256 = hexDigest(md);
        return r;
    }

    static String hexDigest(MessageDigest md) {
        byte[] d = md.digest();
        StringBuilder sb = new StringBuilder(d.length * 2);
        for (byte b : d) {
            sb.append(Character.forDigit((b >> 4) & 0xf, 16));
            sb.append(Character.forDigit(b & 0xf, 16));
        }
        return sb.toString();
    }

    private static MessageDigest newSha256() throws IOException {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IOException("系统不支持 SHA-256", e);
        }
    }

    /** 读满 len 字节或到流末尾；返回实际读到的字节数。 */
    private static int readFully(InputStream in, byte[] buf, int len) throws IOException {
        int total = 0;
        while (total < len) {
            int n = in.read(buf, total, len - total);
            if (n < 0) break;
            total += n;
        }
        return total;
    }
}
