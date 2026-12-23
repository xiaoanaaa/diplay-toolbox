package com.shihab.car.installer;

/**
 * 纯 Java 的 Keccak-f[1600] 与 SHAKE256 可扩展输出函数。
 *
 * Android 5.1（API 22）的 MessageDigest 不提供 SHAKE256，
 * 而 DiPlay 云端资源用 SHAKE256 生成密钥流，这里自带实现。
 */
final class Keccak {

    private static final int RATE = 136;
    private static final byte PAD_SHAKE = 0x1F;

    private static final long[] RC = {
            0x0000000000000001L, 0x0000000000008082L, 0x800000000000808aL, 0x8000000080008000L,
            0x000000000000808bL, 0x0000000080000001L, 0x8000000080008081L, 0x8000000000008009L,
            0x000000000000008aL, 0x0000000000000088L, 0x0000000080008009L, 0x000000008000000aL,
            0x000000008000808bL, 0x800000000000008bL, 0x8000000000008089L, 0x8000000000008003L,
            0x8000000000008002L, 0x8000000000000080L, 0x000000000000800aL, 0x800000008000000aL,
            0x8000000080008081L, 0x8000000000008080L, 0x0000000080000001L, 0x8000000080008008L
    };

    private static final int[] RHO = {
            1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 2, 14,
            27, 41, 56, 8, 25, 43, 62, 18, 39, 61, 20, 44
    };

    private static final int[] PI = {
            10, 7, 11, 17, 18, 3, 5, 16, 8, 21, 24, 4,
            15, 23, 19, 13, 12, 2, 20, 14, 22, 9, 6, 1
    };

    private final long[] st = new long[25];
    private final long[] c = new long[5];
    private final long[] d = new long[5];
    private final byte[] buf = new byte[RATE];
    private int bufLen;
    private int squeezeAvail;
    private int squeezePos;

    void update(byte[] in, int off, int len) {
        while (len > 0) {
            int n = Math.min(RATE - bufLen, len);
            System.arraycopy(in, off, buf, bufLen, n);
            bufLen += n;
            off += n;
            len -= n;
            if (bufLen == RATE) {
                absorbBlock();
                bufLen = 0;
            }
        }
    }

    void finish() {
        for (int i = bufLen; i < RATE; i++) buf[i] = 0;
        buf[bufLen] = PAD_SHAKE;
        buf[RATE - 1] |= (byte) 0x80;
        absorbBlock();
        bufLen = 0;
        squeezeAvail = RATE;
        squeezePos = 0;
    }

    void squeeze(byte[] out, int off, int len) {
        while (len > 0) {
            if (squeezeAvail == 0) {
                keccakf(st, c, d);
                squeezeAvail = RATE;
                squeezePos = 0;
            }
            int n = Math.min(len, squeezeAvail);
            for (int i = 0; i < n; i++) {
                out[off + i] = (byte) (st[squeezePos >>> 3] >>> (8 * (squeezePos & 7)));
                squeezePos++;
            }
            squeezeAvail -= n;
            off += n;
            len -= n;
        }
    }

    private void absorbBlock() {
        for (int i = 0; i < RATE / 8; i++) {
            long v = 0;
            for (int b = 0; b < 8; b++) {
                v |= ((long) (buf[i * 8 + b] & 0xff)) << (8 * b);
            }
            st[i] ^= v;
        }
        keccakf(st, c, d);
    }

    static void shake256(byte[] in, int inLen, byte[] out, int outLen) {
        Keccak k = new Keccak();
        k.update(in, 0, inLen);
        k.finish();
        k.squeeze(out, 0, outLen);
    }

    static void keccakf(long[] st, long[] c, long[] d) {
        for (int round = 0; round < 24; round++) {
            // theta
            c[0] = st[0] ^ st[5] ^ st[10] ^ st[15] ^ st[20];
            c[1] = st[1] ^ st[6] ^ st[11] ^ st[16] ^ st[21];
            c[2] = st[2] ^ st[7] ^ st[12] ^ st[17] ^ st[22];
            c[3] = st[3] ^ st[8] ^ st[13] ^ st[18] ^ st[23];
            c[4] = st[4] ^ st[9] ^ st[14] ^ st[19] ^ st[24];
            d[0] = c[4] ^ Long.rotateLeft(c[1], 1);
            d[1] = c[0] ^ Long.rotateLeft(c[2], 1);
            d[2] = c[1] ^ Long.rotateLeft(c[3], 1);
            d[3] = c[2] ^ Long.rotateLeft(c[4], 1);
            d[4] = c[3] ^ Long.rotateLeft(c[0], 1);
            for (int i = 0; i < 25; i += 5) {
                st[i] ^= d[0]; st[i + 1] ^= d[1]; st[i + 2] ^= d[2];
                st[i + 3] ^= d[3]; st[i + 4] ^= d[4];
            }
            // rho + pi
            long t = st[1];
            for (int i = 0; i < 24; i++) {
                int j = PI[i];
                long tmp = st[j];
                st[j] = Long.rotateLeft(t, RHO[i]);
                t = tmp;
            }
            // chi
            for (int i = 0; i < 25; i += 5) {
                long t0 = st[i], t1 = st[i + 1], t2 = st[i + 2];
                long t3 = st[i + 3], t4 = st[i + 4];
                st[i] = t0 ^ (~t1 & t2);
                st[i + 1] = t1 ^ (~t2 & t3);
                st[i + 2] = t2 ^ (~t3 & t4);
                st[i + 3] = t3 ^ (~t4 & t0);
                st[i + 4] = t4 ^ (~t0 & t1);
            }
            // iota
            st[0] ^= RC[round];
        }
    }
}
