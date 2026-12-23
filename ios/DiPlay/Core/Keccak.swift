import Foundation

/// Keccak-f[1600] + SHAKE256，与 Android 版 Keccak.java 逐行等价。
/// DiPlay 云端 APK 用 SHAKE256 生成密钥流，iOS 的 CryptoKit 不提供 SHAKE，故自带实现。
final class Keccak {

    private static let rate = 136
    private static let padSHAKE: UInt8 = 0x1F

    private static let RC: [UInt64] = [
        0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
        0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
        0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
        0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
        0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
        0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008
    ]

    private static let RHO: [Int] = [
        1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 2, 14,
        27, 41, 56, 8, 25, 43, 62, 18, 39, 61, 20, 44
    ]

    private static let PI: [Int] = [
        10, 7, 11, 17, 18, 3, 5, 16, 8, 21, 24, 4,
        15, 23, 19, 13, 12, 2, 20, 14, 22, 9, 6, 1
    ]

    private var st = [UInt64](repeating: 0, count: 25)
    private var cbuf = [UInt64](repeating: 0, count: 5)
    private var dbuf = [UInt64](repeating: 0, count: 5)
    private var buf = [UInt8](repeating: 0, count: Keccak.rate)
    private var bufLen = 0
    private var squeezeAvail = 0
    private var squeezePos = 0

    func update(_ input: [UInt8]) {
        var off = 0
        var len = input.count
        while len > 0 {
            let n = min(Keccak.rate - bufLen, len)
            for i in 0..<n {
                buf[bufLen + i] = input[off + i]
            }
            bufLen += n
            off += n
            len -= n
            if bufLen == Keccak.rate {
                absorbBlock()
                bufLen = 0
            }
        }
    }

    func finish() {
        for i in bufLen..<Keccak.rate { buf[i] = 0 }
        buf[bufLen] = Keccak.padSHAKE
        buf[Keccak.rate - 1] |= 0x80
        absorbBlock()
        bufLen = 0
        squeezeAvail = Keccak.rate
        squeezePos = 0
    }

    func squeeze(_ count: Int) -> [UInt8] {
        var out = [UInt8](repeating: 0, count: count)
        var off = 0
        var len = count
        while len > 0 {
            if squeezeAvail == 0 {
                Keccak.keccakf(&st, &cbuf, &dbuf)
                squeezeAvail = Keccak.rate
                squeezePos = 0
            }
            let n = min(len, squeezeAvail)
            for i in 0..<n {
                let word = st[squeezePos >> 3]
                let shift = UInt64(8 * (squeezePos & 7))
                out[off + i] = UInt8(truncatingIfNeeded: word >> shift)
                squeezePos += 1
            }
            squeezeAvail -= n
            off += n
            len -= n
        }
        return out
    }

    private func absorbBlock() {
        for i in 0..<(Keccak.rate / 8) {
            var v: UInt64 = 0
            for b in 0..<8 {
                v |= UInt64(buf[i * 8 + b]) << UInt64(8 * b)
            }
            st[i] ^= v
        }
        Keccak.keccakf(&st, &cbuf, &dbuf)
    }

    /// 一次性 SHAKE256
    static func shake256(_ input: [UInt8], outLen: Int) -> [UInt8] {
        let k = Keccak()
        k.update(input)
        k.finish()
        return k.squeeze(outLen)
    }

    static func keccakf(_ st: inout [UInt64], _ c: inout [UInt64], _ d: inout [UInt64]) {
        for round in 0..<24 {
            // theta
            c[0] = st[0] ^ st[5] ^ st[10] ^ st[15] ^ st[20]
            c[1] = st[1] ^ st[6] ^ st[11] ^ st[16] ^ st[21]
            c[2] = st[2] ^ st[7] ^ st[12] ^ st[17] ^ st[22]
            c[3] = st[3] ^ st[8] ^ st[13] ^ st[18] ^ st[23]
            c[4] = st[4] ^ st[9] ^ st[14] ^ st[19] ^ st[24]
            d[0] = c[4] ^ rotl(c[1], 1)
            d[1] = c[0] ^ rotl(c[2], 1)
            d[2] = c[1] ^ rotl(c[3], 1)
            d[3] = c[2] ^ rotl(c[4], 1)
            d[4] = c[3] ^ rotl(c[0], 1)
            var i = 0
            while i < 25 {
                st[i] ^= d[0]; st[i + 1] ^= d[1]; st[i + 2] ^= d[2]
                st[i + 3] ^= d[3]; st[i + 4] ^= d[4]
                i += 5
            }
            // rho + pi
            var t = st[1]
            for k in 0..<24 {
                let j = PI[k]
                let tmp = st[j]
                st[j] = rotl(t, RHO[k])
                t = tmp
            }
            // chi
            i = 0
            while i < 25 {
                let t0 = st[i], t1 = st[i + 1], t2 = st[i + 2]
                let t3 = st[i + 3], t4 = st[i + 4]
                st[i] = t0 ^ (~t1 & t2)
                st[i + 1] = t1 ^ (~t2 & t3)
                st[i + 2] = t2 ^ (~t3 & t4)
                st[i + 3] = t3 ^ (~t4 & t0)
                st[i + 4] = t4 ^ (~t0 & t1)
                i += 5
            }
            // iota
            st[0] ^= RC[round]
        }
    }

    private static func rotl(_ v: UInt64, _ n: Int) -> UInt64 {
        if n == 0 { return v }
        let s = UInt64(n)
        return (v << s) | (v >> (64 - s))
    }
}
