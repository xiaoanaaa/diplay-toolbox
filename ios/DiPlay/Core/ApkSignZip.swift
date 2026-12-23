import Foundation
import Compression

// MARK: - CRC32

enum CRC32 {
    private static let table: [UInt32] = {
        (0..<256).map { i -> UInt32 in
            var c = UInt32(i)
            for _ in 0..<8 {
                c = (c & 1) != 0 ? (0xEDB88320 ^ (c >> 1)) : (c >> 1)
            }
            return c
        }
    }()

    static func compute(_ data: Data) -> UInt32 {
        var crc: UInt32 = 0xFFFFFFFF
        data.withUnsafeBytes { raw in
            for byte in raw.bindMemory(to: UInt8.self) {
                crc = table[Int((crc ^ UInt32(byte)) & 0xFF)] ^ (crc >> 8)
            }
        }
        return crc ^ 0xFFFFFFFF
    }
}

// MARK: - raw deflate（ZIP 用的是无 zlib 头的 deflate 流）

enum Deflate {

    static func compress(_ data: Data) -> Data? {
        if data.isEmpty { return Data() }
        // 最坏情况约 1.001x + 12 字节，给 2 倍余量
        let capacity = max(data.count + data.count / 2 + 64, 128)
        var out = Data(count: capacity)
        let written = out.withUnsafeMutableBytes { dst -> Int in
            data.withUnsafeBytes { src -> Int in
                compression_encode_buffer(
                    dst.bindMemory(to: UInt8.self).baseAddress!, capacity,
                    src.bindMemory(to: UInt8.self).baseAddress!, data.count,
                    nil, COMPRESSION_ZLIB)
            }
        }
        guard written > 0 else { return nil }
        out.removeSubrange(written..<out.count)
        return out
    }

    static func decompress(_ data: Data, expectedSize: Int) -> Data? {
        if expectedSize == 0 { return Data() }
        if data.isEmpty { return Data() }
        var out = Data(count: expectedSize)
        let written = out.withUnsafeMutableBytes { dst -> Int in
            data.withUnsafeBytes { src -> Int in
                compression_decode_buffer(
                    dst.bindMemory(to: UInt8.self).baseAddress!, expectedSize,
                    src.bindMemory(to: UInt8.self).baseAddress!, data.count,
                    nil, COMPRESSION_ZLIB)
            }
        }
        guard written == expectedSize else { return nil }
        return out
    }
}

// MARK: - ZIP 读取

struct ZipEntry {
    let name: String
    let method: UInt16          // 0 = STORED, 8 = DEFLATED
    let crc: UInt32
    let compressedSize: UInt32
    let uncompressedSize: UInt32
    let localHeaderOffset: UInt32

    var isStored: Bool { method == 0 }
    var isSignatureFile: Bool {
        let upper = name.uppercased()
        if upper == "META-INF/MANIFEST.MF" { return true }
        return upper.hasPrefix("META-INF/") && upper.hasSuffix(".SF")
            || upper.hasPrefix("META-INF/") && (upper.hasSuffix(".RSA") || upper.hasSuffix(".DSA") || upper.hasSuffix(".EC"))
    }
}

enum ZipReader {

    static func u16(_ d: Data, _ off: Int) -> UInt16 {
        UInt16(d[off]) | (UInt16(d[off + 1]) << 8)
    }
    static func u32(_ d: Data, _ off: Int) -> UInt32 {
        UInt32(d[off]) | (UInt32(d[off + 1]) << 8) | (UInt32(d[off + 2]) << 16) | (UInt32(d[off + 3]) << 24)
    }

    /// 返回 (条目列表, 中央目录起始, 中央目录长度, EOCD 起始)
    static func parse(_ data: Data) throws -> ([ZipEntry], Int, Int, Int) {
        // 从尾部找 EOCD：PK\x05\x06
        let eocdSig: [UInt8] = [0x50, 0x4B, 0x05, 0x06]
        var eocd = -1
        var i = data.count - 22
        while i >= 0 {
            if data[i] == eocdSig[0], data[i + 1] == eocdSig[1],
               data[i + 2] == eocdSig[2], data[i + 3] == eocdSig[3] {
                eocd = i
                break
            }
            i -= 1
        }
        guard eocd >= 0 else { throw ApkSignError.message("找不到 EOCD，可能不是合法 ZIP") }

        let count = Int(u16(data, eocd + 10))
        let cdSize = Int(u32(data, eocd + 12))
        let cdOffset = Int(u32(data, eocd + 16))

        var entries: [ZipEntry] = []
        var p = cdOffset
        for _ in 0..<count {
            guard p + 46 <= data.count, u32(data, p) == 0x02014B50 else {
                throw ApkSignError.message("中央目录记录损坏 @\(p)")
            }
            let method = u16(data, p + 10)
            let crc = u32(data, p + 16)
            let csize = u32(data, p + 20)
            let usize = u32(data, p + 24)
            let nameLen = Int(u16(data, p + 28))
            let extraLen = Int(u16(data, p + 30))
            let commentLen = Int(u16(data, p + 32))
            let localOffset = u32(data, p + 42)
            let nameData = data.subdata(in: (p + 46)..<(p + 46 + nameLen))
            let name = String(data: nameData, encoding: .utf8) ?? ""
            entries.append(ZipEntry(name: name, method: method, crc: crc,
                                    compressedSize: csize, uncompressedSize: usize,
                                    localHeaderOffset: localOffset))
            p += 46 + nameLen + extraLen + commentLen
        }
        return (entries, cdOffset, cdSize, eocd)
    }

    /// 取条目的原始（压缩后）字节
    static func rawData(_ data: Data, entry: ZipEntry) throws -> Data {
        let lo = Int(entry.localHeaderOffset)
        guard lo + 30 <= data.count, u32(data, lo) == 0x04034B50 else {
            throw ApkSignError.message("本地头损坏：\(entry.name)")
        }
        let nameLen = Int(u16(data, lo + 26))
        let extraLen = Int(u16(data, lo + 28))
        let start = lo + 30 + nameLen + extraLen
        let end = start + Int(entry.compressedSize)
        guard end <= data.count else { throw ApkSignError.message("数据越界：\(entry.name)") }
        return data.subdata(in: start..<end)
    }

    static func content(_ data: Data, entry: ZipEntry) throws -> Data {
        let raw = try rawData(data, entry: entry)
        if entry.isStored {
            guard raw.count == Int(entry.uncompressedSize) else {
                throw ApkSignError.message("STORED 条目长度不符：\(entry.name)")
            }
            return raw
        }
        guard let out = Deflate.decompress(raw, expectedSize: Int(entry.uncompressedSize)) else {
            throw ApkSignError.message("解压失败：\(entry.name)")
        }
        return out
    }
}

// MARK: - ZIP 写入

struct ZipBuildInput {
    let name: String
    let data: Data
    let stored: Bool
    let align: Int          // 0 表示不对齐
}

struct ZipBuildResult {
    let bytes: Data
    let cdOffset: Int
    let cdSize: Int
    let eocdOffset: Int
}

enum ZipWriter {

    static func little16(_ v: UInt16) -> Data { withUnsafeBytes(of: v.littleEndian) { Data($0) } }
    static func little32(_ v: UInt32) -> Data { withUnsafeBytes(of: v.littleEndian) { Data($0) } }

    /// 生成对齐用的 extra 字段（0xD935），长度正好是需要的 padding
    private static func alignExtra(base: Int, align: Int) -> Data {
        var pad = (align - (base % align)) % align
        while pad < 6 { pad += align }
        let bodyLen = pad - 4                    // 去掉 id(2) + len(2)
        var body = little16(UInt16(align))
        body.append(Data(count: bodyLen - 2))
        var extra = little16(0xD935)
        extra.append(little16(UInt16(bodyLen)))
        extra.append(body)
        return extra
    }

    static func build(_ inputs: [ZipBuildInput]) throws -> ZipBuildResult {
        var out = Data()
        var central: [(ZipBuildInput, UInt32, UInt32, UInt32, UInt32, Data)] = []  // 条目、offset、crc、csize、usize、extra

        for input in inputs {
            let nameData = Data(input.name.utf8)
            let method: UInt16 = input.stored ? 0 : 8
            let payload: Data
            if input.stored {
                payload = input.data
            } else {
                guard let deflated = Deflate.compress(input.data) else {
                    throw ApkSignError.message("压缩失败：\(input.name)")
                }
                payload = deflated
            }
            let crc = CRC32.compute(input.data)
            let offset = out.count

            var extra = Data()
            if input.align > 0 {
                extra = alignExtra(base: offset + 30 + nameData.count, align: input.align)
            }
            let dataStart = offset + 30 + nameData.count + extra.count
            if input.align > 0, dataStart % input.align != 0 {
                throw ApkSignError.message("对齐计算错误：\(input.name) start=\(dataStart)")
            }

            // local file header
            out.append(little32(0x04034B50))
            out.append(little16(20))            // version needed
            out.append(little16(0))             // flags
            out.append(little16(method))
            out.append(little16(0))             // time
            out.append(little16(0x21))          // date: 1980-01-01，固定值保证可复现
            out.append(little32(crc))
            out.append(little32(UInt32(payload.count)))
            out.append(little32(UInt32(input.data.count)))
            out.append(little16(UInt16(nameData.count)))
            out.append(little16(UInt16(extra.count)))
            out.append(nameData)
            out.append(extra)
            out.append(payload)

            central.append((input, UInt32(offset), crc, UInt32(payload.count), UInt32(input.data.count), extra))
        }

        let cdOffset = out.count
        for (input, offset, crc, csize, usize, extra) in central {
            let nameData = Data(input.name.utf8)
            let method: UInt16 = input.stored ? 0 : 8
            out.append(little32(0x02014B50))
            out.append(little16(20))            // version made by
            out.append(little16(20))            // version needed
            out.append(little16(0))
            out.append(little16(method))
            out.append(little16(0))
            out.append(little16(0x21))
            out.append(little32(crc))
            out.append(little32(csize))
            out.append(little32(usize))
            out.append(little16(UInt16(nameData.count)))
            out.append(little16(UInt16(extra.count)))
            out.append(little16(0))             // comment len
            out.append(little16(0))             // disk
            out.append(little16(0))             // internal attrs
            out.append(little32(0))             // external attrs
            out.append(little32(offset))
            out.append(nameData)
            out.append(extra)
        }
        let cdSize = out.count - cdOffset
        let eocdOffset = out.count
        out.append(little32(0x06054B50))
        out.append(little16(0))
        out.append(little16(0))
        out.append(little16(UInt16(central.count)))
        out.append(little16(UInt16(central.count)))
        out.append(little32(UInt32(cdSize)))
        out.append(little32(UInt32(cdOffset)))
        out.append(little16(0))

        return ZipBuildResult(bytes: out, cdOffset: cdOffset, cdSize: cdSize, eocdOffset: eocdOffset)
    }
}
