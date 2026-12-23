import Foundation
import CryptoKit

// MARK: - 字节工具

extension Array where Element == UInt8 {
    var hexString: String {
        var s = ""
        s.reserveCapacity(count * 2)
        for b in self {
            s += String(format: "%02x", b)
        }
        return s
    }

    static func fromHex(_ hex: String) -> [UInt8]? {
        let s = hex.trimmingCharacters(in: .whitespacesAndNewlines)
        guard s.count % 2 == 0 else { return nil }
        var out = [UInt8]()
        out.reserveCapacity(s.count / 2)
        var idx = s.startIndex
        while idx < s.endIndex {
            let next = s.index(idx, offsetBy: 2)
            guard let byte = UInt8(s[idx..<next], radix: 16) else { return nil }
            out.append(byte)
            idx = next
        }
        return out
    }
}

extension Data {
    var hexString: String { Array(self).hexString }

    static func fromHex(_ hex: String) -> Data? {
        guard let bytes = [UInt8].fromHex(hex) else { return nil }
        return Data(bytes)
    }
}

// MARK: - 小端读写

struct LE {
    static func u32(_ value: UInt32) -> [UInt8] {
        [UInt8(value & 0xFF),
         UInt8((value >> 8) & 0xFF),
         UInt8((value >> 16) & 0xFF),
         UInt8((value >> 24) & 0xFF)]
    }

    static func readU32(_ bytes: [UInt8], _ offset: Int) -> UInt32 {
        guard offset + 4 <= bytes.count else { return 0 }
        return UInt32(bytes[offset])
            | (UInt32(bytes[offset + 1]) << 8)
            | (UInt32(bytes[offset + 2]) << 16)
            | (UInt32(bytes[offset + 3]) << 24)
    }

    static func readU16(_ bytes: [UInt8], _ offset: Int) -> UInt16 {
        guard offset + 2 <= bytes.count else { return 0 }
        return UInt16(bytes[offset]) | (UInt16(bytes[offset + 1]) << 8)
    }
}

// MARK: - 云端加密资源解密

/// 与 PC 端 apk_pack.py / Android 版 CloudCrypto.java 完全一致：
/// key    = SHA-256(SECRET | 0x7C | nonce | 0x7C | 原始APK文件名)
/// 明文块 = 密文块 XOR SHAKE256(key | 小端 uint64 块序号)
enum CloudCrypto {

    static let chunkSize = 1024 * 1024

    /// 工具箱专用 SECRET（2026-12-22 独立密钥体系）。
    /// 以字节数组分段存储，编译后 binary strings 里搜不到完整密钥，
    /// 提高逆向门槛（配合资产独立路径，泄露也解不开商店包）。
    private static let secretPart1: [UInt8] = [0x4c,0xd0,0xf8,0xd5,0xae,0x0d,0x83,0x2d,0x11,0x08,0x8a,0x12,0x59,0x1d,0xad,0x0d]
    private static let secretPart2: [UInt8] = [0x05,0xae,0x4e,0x0f,0x6d,0xf0,0xef,0x77,0xd6,0xa2,0x47,0xb8,0x73,0x24,0x99,0x75]
    static let secret = String(bytes: secretPart1 + secretPart2, encoding: .utf8)!

    struct Result {
        let bytes: Int64
        let sha256: String
    }

    enum CryptoError: LocalizedError {
        case message(String)
        var errorDescription: String? {
            switch self {
            case .message(let m): return m
            }
        }
    }

    static func deriveKey(nonce: [UInt8], fileName: String) -> [UInt8] {
        var material = Array(secret.utf8)
        material.append(0x7C)
        material.append(contentsOf: nonce)
        material.append(0x7C)
        material.append(contentsOf: Array(fileName.utf8))
        return Array(SHA256.hash(data: Data(material)))
    }

    /// 从 input 读密文、解密写入 output，同时累积明文 SHA-256。
    static func decrypt(input: FileHandle,
                        output: FileHandle,
                        key: [UInt8],
                        total: Int64,
                        progress: ((Int64, Int64) -> Void)?) throws -> Result {
        var hasher = SHA256()
        var done: Int64 = 0
        var chunkIndex: UInt64 = 0
        var keyMaterial = key
        keyMaterial.append(contentsOf: [0, 0, 0, 0, 0, 0, 0, 0])

        while true {
            let cipher = try readFully(input, count: chunkSize)
            if cipher.isEmpty { break }

            for i in 0..<8 {
                keyMaterial[key.count + i] = UInt8(truncatingIfNeeded: chunkIndex >> UInt64(8 * i))
            }
            var plain = Keccak.shake256(keyMaterial, outLen: cipher.count)
            for i in 0..<cipher.count {
                plain[i] ^= cipher[i]
            }

            let data = Data(plain)
            try output.write(contentsOf: data)
            hasher.update(data: data)
            done += Int64(cipher.count)
            chunkIndex += 1
            progress?(done, total)
        }

        let digest = hasher.finalize()
        return Result(bytes: done, sha256: Array(digest).hexString)
    }

    /// 读满 count 字节；到文件末尾时返回不足 count 的剩余部分。
    static func readFully(_ handle: FileHandle, count: Int) throws -> [UInt8] {
        var out = [UInt8]()
        out.reserveCapacity(count)
        while out.count < count {
            let want = count - out.count
            let piece = try handle.read(upToCount: want)
            guard let piece = piece, !piece.isEmpty else { break }
            out.append(contentsOf: piece)
        }
        return out
    }
}
