package com.shihab.car.installer;

import java.math.BigInteger;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;

/**
 * 纯 Java 的 Ed25519 验签。
 *
 * Android 5.1(API 22) 的 Conscrypt 不提供 Ed25519，商店必须自带实现，
 * 才能校验 PC 端 DiPlay 工具签发的远程清单。
 *
 * 校验规则同 RFC 8032：签名 = R(32 字节) || S(32 字节小端标量)，
 * 判断 [S]B 是否等于 R + [k]A，其中 k = SHA-512(R || A || 消息)。
 */
final class Ed25519 {

    private static final BigInteger Q = BigInteger.ONE.shiftLeft(255)
            .subtract(BigInteger.valueOf(19));
    private static final BigInteger L = BigInteger.ONE.shiftLeft(252)
            .add(new BigInteger("27742317777372353535851937790883648493"));
    private static final BigInteger D;
    private static final BigInteger TWO_D;
    private static final BigInteger SQRT_M1;
    private static final Point BASE;

    static {
        BigInteger num = BigInteger.valueOf(-121665).mod(Q);
        BigInteger den = BigInteger.valueOf(121666).mod(Q);
        D = num.multiply(den.modInverse(Q)).mod(Q);
        TWO_D = D.multiply(BigInteger.valueOf(2)).mod(Q);
        SQRT_M1 = BigInteger.valueOf(2).modPow(
                Q.subtract(BigInteger.ONE).divide(BigInteger.valueOf(4)), Q);
        BigInteger bx = new BigInteger(
                "15112221349535400772501151409588531511454012693041857206046113283949847762202");
        BigInteger by = new BigInteger(
                "46316835694926478169428394003475163141307993866256225615783033603165251855960");
        BASE = new Point(bx, by, BigInteger.ONE, bx.multiply(by).mod(Q));
    }

    /** 扩展坐标 (X:Y:Z:T)，x = X/Z，y = Y/Z，T = XY/Z。 */
    private static final class Point {
        final BigInteger x;
        final BigInteger y;
        final BigInteger z;
        final BigInteger t;

        Point(BigInteger x, BigInteger y, BigInteger z, BigInteger t) {
            this.x = x;
            this.y = y;
            this.z = z;
            this.t = t;
        }
    }

    private static final Point IDENTITY = new Point(
            BigInteger.ZERO, BigInteger.ONE, BigInteger.ONE, BigInteger.ZERO);

    static boolean verify(byte[] publicKey, byte[] message, byte[] signature) {
        if (publicKey == null || message == null || signature == null) return false;
        if (publicKey.length != 32 || signature.length != 64) return false;
        try {
            Point a = decodePoint(publicKey, 0);
            Point r = decodePoint(signature, 0);
            if (a == null || r == null) return false;
            BigInteger s = leToBigInteger(signature, 32, 32);
            if (s.compareTo(L) >= 0) return false;

            byte[] h = sha512(concat(signature, 0, 32, publicKey, message));
            BigInteger k = leToBigInteger(h, 0, 64).mod(L);

            byte[] lhs = encodePoint(mul(BASE, s));
            byte[] rhs = encodePoint(add(r, mul(a, k)));
            return Arrays.equals(lhs, rhs);
        } catch (Exception e) {
            return false;
        }
    }

    /** 加法公式对 a = -1 的爱德华曲线是完备的，倍点同样适用。 */
    private static Point add(Point p, Point q) {
        BigInteger a = p.y.subtract(p.x).multiply(q.y.subtract(q.x)).mod(Q);
        BigInteger b = p.y.add(p.x).multiply(q.y.add(q.x)).mod(Q);
        BigInteger c = p.t.multiply(TWO_D).multiply(q.t).mod(Q);
        BigInteger d = p.z.multiply(BigInteger.valueOf(2)).multiply(q.z).mod(Q);
        BigInteger e = b.subtract(a).mod(Q);
        BigInteger f = d.subtract(c).mod(Q);
        BigInteger g = d.add(c).mod(Q);
        BigInteger h = b.add(a).mod(Q);
        return new Point(e.multiply(f).mod(Q), g.multiply(h).mod(Q),
                f.multiply(g).mod(Q), e.multiply(h).mod(Q));
    }

    private static Point mul(Point p, BigInteger e) {
        Point r = IDENTITY;
        Point base = p;
        for (int i = 0; i < e.bitLength(); i++) {
            if (e.testBit(i)) r = add(r, base);
            base = add(base, base);
        }
        return r;
    }

    /** 解码压缩点；非法点返回 null。 */
    private static Point decodePoint(byte[] data, int off) {
        byte[] buf = new byte[32];
        System.arraycopy(data, off, buf, 0, 32);
        int sign = (buf[31] & 0x80) != 0 ? 1 : 0;
        buf[31] &= 0x7f;

        BigInteger y = leToBigInteger(buf, 0, 32);
        if (y.compareTo(Q) >= 0) return null;

        BigInteger y2 = y.multiply(y).mod(Q);
        BigInteger u = y2.subtract(BigInteger.ONE).mod(Q);
        BigInteger v = D.multiply(y2).add(BigInteger.ONE).mod(Q);
        BigInteger xx = u.multiply(v.modInverse(Q)).mod(Q);

        BigInteger x = xx.modPow(Q.add(BigInteger.valueOf(3)).divide(BigInteger.valueOf(8)), Q);
        if (!x.multiply(x).mod(Q).equals(xx)) {
            x = x.multiply(SQRT_M1).mod(Q);
            if (!x.multiply(x).mod(Q).equals(xx)) return null;
        }
        if (x.testBit(0) != (sign == 1)) x = Q.subtract(x);

        // 曲线方程：-x² + y² = 1 + d·x²·y²
        BigInteger x2 = x.multiply(x).mod(Q);
        if (!y2.subtract(x2).subtract(BigInteger.ONE).mod(Q)
                .equals(D.multiply(x2).multiply(y2).mod(Q))) {
            return null;
        }
        return new Point(x, y, BigInteger.ONE, x.multiply(y).mod(Q));
    }

    private static byte[] encodePoint(Point p) {
        BigInteger zi = p.z.modInverse(Q);
        BigInteger x = p.x.multiply(zi).mod(Q);
        BigInteger y = p.y.multiply(zi).mod(Q);
        byte[] out = toLe(y, 32);
        if (x.testBit(0)) out[31] |= (byte) 0x80;
        return out;
    }

    private static BigInteger leToBigInteger(byte[] data, int off, int len) {
        byte[] be = new byte[len];
        for (int i = 0; i < len; i++) be[i] = data[off + len - 1 - i];
        return new BigInteger(1, be);
    }

    private static byte[] toLe(BigInteger v, int len) {
        byte[] be = v.toByteArray();
        byte[] out = new byte[len];
        int n = Math.min(be.length, len);
        for (int i = 0; i < n; i++) out[i] = be[be.length - 1 - i];
        return out;
    }

    private static byte[] concat(byte[] a, int aOff, int aLen, byte[] b, byte[] c) {
        byte[] out = new byte[aLen + b.length + c.length];
        System.arraycopy(a, aOff, out, 0, aLen);
        System.arraycopy(b, 0, out, aLen, b.length);
        System.arraycopy(c, 0, out, aLen + b.length, c.length);
        return out;
    }

    private static byte[] sha512(byte[] data) throws NoSuchAlgorithmException {
        MessageDigest md = MessageDigest.getInstance("SHA-512");
        md.update(data);
        return md.digest();
    }
}
