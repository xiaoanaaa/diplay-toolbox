import Foundation
import Compression

/// 读取 APK 里的包名与版本号。
///
/// iOS 没有 PackageManager，只能自己拆 zip 取出 AndroidManifest.xml（二进制 AXML），
/// 再用 deflate 解压并解析属性表。
enum ApkParser {

    struct Info {
        var packageName: String = ""
        var versionName: String = ""
        var label: String = ""

        var isEmpty: Bool {
            packageName.isEmpty && versionName.isEmpty
        }
    }

    enum ParseError: LocalizedError {
        case message(String)
        var errorDescription: String? {
            switch self {
            case .message(let m): return m
            }
        }
    }

    static func parse(url: URL) -> Info {
        guard let handle = try? FileHandle(forReadingFrom: url) else { return Info() }
        defer { try? handle.close() }

        guard let manifest = extractManifest(handle: handle) else { return Info() }
        return parseAXML(manifest)
    }

    // MARK: ZIP

    private static func extractManifest(handle: FileHandle) -> [UInt8]? {
        let fileSize = (try? handle.seekToEnd()) ?? 0
        guard fileSize > 22 else { return nil }

        let tailSize = Int(min(fileSize, 66 * 1024))
        let tail = readAt(handle, offset: fileSize - UInt64(tailSize), count: tailSize)
        guard !tail.isEmpty else { return nil }

        // 从尾部找 EOCD 签名 0x06054b50
        var eocdIndex = -1
        var i = tail.count - 22
        while i >= 0 {
            if tail[i] == 0x50, tail[i + 1] == 0x4B, tail[i + 2] == 0x05, tail[i + 3] == 0x06 {
                eocdIndex = i
                break
            }
            i -= 1
        }
        guard eocdIndex >= 0, eocdIndex + 22 <= tail.count else { return nil }

        let entryCount = Int(LE.readU16(tail, eocdIndex + 10))
        let cdOffset = Int(LE.readU32(tail, eocdIndex + 16))
        guard entryCount > 0, cdOffset > 0, cdOffset < tailSize else { return nil }

        // 中央目录从 cdOffset 开始，可能跨越 tail 窗口，这里直接按偏移重读
        let cd = readAt(handle, offset: UInt64(cdOffset), count: tailSize - cdOffset + 22)
        guard !cd.isEmpty else { return nil }

        var pos = 0
        for _ in 0..<entryCount {
            guard pos + 46 <= cd.count else { break }
            guard cd[pos] == 0x50, cd[pos + 1] == 0x4B, cd[pos + 2] == 0x01, cd[pos + 3] == 0x02 else { break }

            let method = Int(LE.readU16(cd, pos + 10))
            let compressedSize = Int(LE.readU32(cd, pos + 20))
            let uncompressedSize = Int(LE.readU32(cd, pos + 24))
            let nameLen = Int(LE.readU16(cd, pos + 28))
            let extraLen = Int(LE.readU16(cd, pos + 30))
            let commentLen = Int(LE.readU16(cd, pos + 32))
            let localOffset = Int(LE.readU32(cd, pos + 42))

            guard pos + 46 + nameLen <= cd.count else { break }
            let nameBytes = Array(cd[(pos + 46)..<(pos + 46 + nameLen)])
            let name = String(decoding: nameBytes, as: UTF8.self)

            if name == "AndroidManifest.xml" {
                return readEntry(handle: handle,
                                 localOffset: localOffset,
                                 compressedSize: compressedSize,
                                 uncompressedSize: uncompressedSize,
                                 method: method)
            }

            pos += 46 + nameLen + extraLen + commentLen
        }
        return nil
    }

    private static func readEntry(handle: FileHandle,
                                  localOffset: Int,
                                  compressedSize: Int,
                                  uncompressedSize: Int,
                                  method: Int) -> [UInt8]? {
        guard compressedSize > 0, compressedSize < 8 * 1024 * 1024 else { return nil }
        let localHeader = readAt(handle, offset: UInt64(localOffset), count: 30)
        guard localHeader.count == 30 else { return nil }
        guard localHeader[0] == 0x50, localHeader[1] == 0x4B, localHeader[2] == 0x03, localHeader[3] == 0x04 else {
            return nil
        }
        let nameLen = Int(LE.readU16(localHeader, 26))
        let extraLen = Int(LE.readU16(localHeader, 28))
        let dataOffset = UInt64(localOffset + 30 + nameLen + extraLen)

        let raw = readAt(handle, offset: dataOffset, count: compressedSize)
        guard !raw.isEmpty else { return nil }
        if method == 0 { return raw }
        guard method == 8 else { return nil }
        return inflate(raw, expected: max(uncompressedSize, 4096))
    }

    private static func readAt(_ handle: FileHandle, offset: UInt64, count: Int) -> [UInt8] {
        guard count > 0 else { return [] }
        do {
            try handle.seek(toOffset: offset)
            guard let data = try handle.read(upToCount: count) else { return [] }
            return Array(data)
        } catch {
            return []
        }
    }

    private static func inflate(_ data: [UInt8], expected: Int) -> [UInt8]? {
        var capacity = max(expected, 4096)
        for _ in 0..<3 {
            var out = [UInt8](repeating: 0, count: capacity)
            let written = data.withUnsafeBufferPointer { src -> Int in
                guard let srcBase = src.baseAddress else { return 0 }
                return out.withUnsafeMutableBufferPointer { dst -> Int in
                    guard let dstBase = dst.baseAddress else { return 0 }
                    return compression_decode_buffer(dstBase, capacity,
                                                     srcBase, data.count,
                                                     nil, COMPRESSION_ZLIB)
                }
            }
            if written > 0 { return Array(out[0..<written]) }
            capacity *= 4
        }
        return nil
    }

    // MARK: AXML

    private static func parseAXML(_ data: [UInt8]) -> Info {
        var info = Info()
        guard data.count > 8 else { return info }
        guard LE.readU16(data, 0) == 0x0003 else { return info }

        var strings: [String] = []
        var pos = 8

        while pos + 8 <= data.count {
            let type = LE.readU16(data, pos)
            let headerSize = Int(LE.readU16(data, pos + 2))
            let chunkSize = Int(LE.readU32(data, pos + 4))
            guard chunkSize > 0, pos + chunkSize <= data.count else { break }

            if type == 0x0001 {
                strings = parseStringPool(data, start: pos, headerSize: headerSize, size: chunkSize)
            } else if type == 0x0102 {
                // 第一个 start element 就是 <manifest>
                readManifestElement(data, start: pos, headerSize: headerSize, strings: strings, info: &info)
                break
            }
            pos += chunkSize
        }
        return info
    }

    private static func parseStringPool(_ data: [UInt8],
                                        start: Int,
                                        headerSize: Int,
                                        size: Int) -> [String] {
        guard start + 28 <= data.count else { return [] }
        let count = Int(LE.readU32(data, start + 8))
        let flags = LE.readU32(data, start + 16)
        let stringsStart = Int(LE.readU32(data, start + 20))
        let isUTF8 = (flags & 0x100) != 0
        guard count > 0, count < 100_000 else { return [] }

        var out: [String] = []
        out.reserveCapacity(count)

        for i in 0..<count {
            let offsetPos = start + headerSize + i * 4
            guard offsetPos + 4 <= data.count else { break }
            var cursor = start + stringsStart + Int(LE.readU32(data, offsetPos))
            guard cursor < start + size, cursor < data.count else { break }

            if isUTF8 {
                // 两段长度：字符数、字节数
                _ = readUTF8Length(data, &cursor)
                let byteLen = readUTF8Length(data, &cursor)
                guard byteLen >= 0, cursor + byteLen <= data.count else { break }
                let bytes = Array(data[cursor..<(cursor + byteLen)])
                out.append(String(decoding: bytes, as: UTF8.self))
            } else {
                var charLen = Int(LE.readU16(data, cursor))
                cursor += 2
                if charLen & 0x8000 != 0 {
                    let low = Int(LE.readU16(data, cursor))
                    cursor += 2
                    charLen = ((charLen & 0x7FFF) << 16) | low
                }
                guard charLen >= 0, cursor + charLen * 2 <= data.count else { break }
                var scalars: [UInt16] = []
                scalars.reserveCapacity(charLen)
                for k in 0..<charLen {
                    scalars.append(LE.readU16(data, cursor + k * 2))
                }
                out.append(String(decoding: scalars, as: UTF16.self))
            }
        }
        return out
    }

    private static func readUTF8Length(_ data: [UInt8], _ cursor: inout Int) -> Int {
        guard cursor < data.count else { return -1 }
        var value = Int(data[cursor])
        cursor += 1
        if value & 0x80 != 0 {
            guard cursor < data.count else { return -1 }
            value = ((value & 0x7F) << 8) | Int(data[cursor])
            cursor += 1
        }
        return value
    }

    private static func readManifestElement(_ data: [UInt8],
                                            start: Int,
                                            headerSize: Int,
                                            strings: [String],
                                            info: inout Info) {
        // ResXMLTree_node(16) 之后是 attrExt：ns(4) name(4) attributeStart(2) ...
        let extStart = start + headerSize
        guard extStart + 20 <= data.count else { return }
        let attributeStart = Int(LE.readU16(data, extStart + 8))
        let attributeCount = Int(LE.readU16(data, extStart + 12))
        guard attributeCount > 0, attributeCount < 500 else { return }

        let attrsBase = extStart + attributeStart
        for i in 0..<attributeCount {
            let attr = attrsBase + i * 20
            guard attr + 20 <= data.count else { break }
            let nameIndex = Int(LE.readU32(data, attr + 4))
            guard nameIndex < strings.count else { continue }
            let name = strings[nameIndex]

            let dataType = data[attr + 15]
            let value = Int(LE.readU32(data, attr + 16))

            if dataType == 0x03 {
                guard value < strings.count else { continue }
                let text = strings[value]
                if name == "package" { info.packageName = text }
                else if name == "versionName" { info.versionName = text }
                else if name == "label" { info.label = text }
            } else if dataType == 0x10 {
                if name == "versionCode" && info.versionName.isEmpty {
                    info.versionName = String(value)
                }
            }
        }
    }
}
