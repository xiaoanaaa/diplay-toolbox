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

// MARK: - 分块文件读取（ADB 推送安装包用）

enum BinIO {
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
