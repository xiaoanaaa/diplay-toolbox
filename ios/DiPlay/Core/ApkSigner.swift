import Foundation
import CryptoKit

// MARK: - APK 重签名
//
// 与安卓版 ApkSignHelper / PC 端《三平台签名.py》同一套规则：
//   即时生成 RSA 2048 -> 自签证书（把平台序列号写进 serialNumber）-> V1 + V2
// 密钥只在内存，方法返回即释放。
//
// 算法细节是与官方 apksigner 逐个字段比对出来的（见 tools/apk_sign_ref.py 的注释）：
//   · v1：MANIFEST.MF 每段摘要 + CERT.SF 整清单与逐段摘要 + PKCS#7 detached
//   · v2：三段各自按 1MB 分块，但只做一次 0x5a 收尾，块数按三段合计
//   · EOCD 里有两个不同的 CD 偏移：写进文件的是真实 CD 位置，参与摘要的是签名块起点

enum ApkSigner {

    static let createdBy = "1.0 (DiPlay工具箱)"
    static let chunkSize = 1024 * 1024
    static let v2BlockID: UInt32 = 0x7109871A
    static let sigAlgRsaPkcs1Sha256: UInt32 = 0x0103
    static let signingBlockMagic = Data("APK Sig Block 42".utf8)

    struct Result {
        let data: Data
        let serialHex: String
        let certificateDN: String
        let entryCount: Int
        let storedCount: Int
    }

    /// 只读 APK 内已有证书序列号（用于提示「这个包属于哪个平台」）
    static func readSerial(of apk: Data) -> String? {
        guard let (entries, _, _, _) = try? ZipReader.parse(apk) else { return nil }
        for entry in entries where entry.isSignatureFile && !entry.name.uppercased().hasSuffix(".MF") {
            guard let derData = try? ZipReader.content(apk, entry: entry) else { continue }
            if let serial = PKCS7.issuerSerialHex(derData) { return serial }
        }
        return nil
    }

    // MARK: 主入口

    static func resign(apk: Data, serialHex: String) throws -> Result {
        let (allEntries, _, _, _) = try ZipReader.parse(apk)

        // 1) 读原条目（保持顺序与压缩方式），剔除旧签名
        var inputs: [ZipBuildInput] = []
        var manifestItems: [(String, Data)] = []
        var storedCount = 0
        for entry in allEntries {
            if entry.isSignatureFile { continue }
            if entry.name.hasSuffix("/") { continue }
            let content = try ZipReader.content(apk, entry: entry)
            // Android 要求 resources.arsc 必须未压缩，否则整包被拒
            let stored = (entry.name == "resources.arsc") ? true : entry.isStored
            if stored { storedCount += 1 }
            let align = stored ? (entry.name.hasSuffix(".so") ? 4096 : 4) : 0
            inputs.append(ZipBuildInput(name: entry.name, data: content, stored: stored, align: align))
            manifestItems.append((entry.name, content))
        }
        guard !inputs.isEmpty else { throw ApkSignError.message("APK 里没有可签名条目") }

        // 2) MANIFEST.MF 与 CERT.SF
        let (manifest, sections) = buildManifest(manifestItems)
        let sf = buildSF(manifest: manifest, items: manifestItems, sections: sections)

        // 3) 密钥与证书（内存，签完丢弃）
        let key = try SigningKey()
        let cert = try SelfSignedCertificate.make(serialHex: serialHex, key: key)
        let pkcs7 = try PKCS7.detachedSignedData(content: sf, key: key, cert: cert)

        // 4) 先不加签名块写一遍，拿到三段边界
        var withSig = inputs
        withSig.append(ZipBuildInput(name: "META-INF/MANIFEST.MF", data: manifest, stored: false, align: 0))
        withSig.append(ZipBuildInput(name: "META-INF/CERT.SF", data: sf, stored: false, align: 0))
        withSig.append(ZipBuildInput(name: "META-INF/CERT.RSA", data: pkcs7, stored: false, align: 0))
        let base = try ZipWriter.build(withSig)

        // 5) v2 签名块
        let entriesBytes = base.bytes.subdata(in: 0..<base.cdOffset)
        let cdBytes = base.bytes.subdata(in: base.cdOffset..<(base.cdOffset + base.cdSize))
        var digestEOCD = base.bytes.subdata(in: base.eocdOffset..<base.bytes.count)
        // 参与摘要的 EOCD：CD 偏移换成「签名块起点」= 原 CD 偏移
        writeU32(&digestEOCD, at: 16, value: UInt32(base.cdOffset))

        let digest = contentDigest([entriesBytes, cdBytes, digestEOCD])
        let block = try buildSigningBlock(digest: digest, key: key, cert: cert)

        // 6) 拼最终文件：条目 + 签名块 + CD + EOCD（CD 偏移指向块之后）
        var fileEOCD = base.bytes.subdata(in: base.eocdOffset..<base.bytes.count)
        writeU32(&fileEOCD, at: 16, value: UInt32(base.cdOffset + block.count))

        var out = Data()
        out.append(entriesBytes)
        out.append(block)
        out.append(cdBytes)
        out.append(fileEOCD)

        return Result(data: out, serialHex: cert.serialHex,
                      certificateDN: "C=CN, ST=Beijing, L=HaiDian, O=WTCL, OU=Android, CN=Android",
                      entryCount: inputs.count, storedCount: storedCount)
    }

    // MARK: v1

    /// JAR 规范：一行最多 72 字节（含换行），续行以单个空格开头；不能切断 UTF-8 字符
    static func wrapLine(_ line: String) -> String {
        let bytes = Array(line.utf8)
        if bytes.count <= 72 { return line }
        var pieces: [String] = []
        var index = 0
        var first = true
        while index < bytes.count {
            let limit = first ? 72 : 71
            var end = min(index + limit, bytes.count)
            while end > index, end < bytes.count, (bytes[end] & 0xC0) == 0x80 { end -= 1 }
            let chunk = String(decoding: bytes[index..<end], as: UTF8.self)
            pieces.append(first ? chunk : " " + chunk)
            index = end
            first = false
        }
        return pieces.joined(separator: "\r\n")
    }

    static func buildManifest(_ items: [(String, Data)]) -> (Data, [String]) {
        var head = "Manifest-Version: 1.0\r\nCreated-By: \(createdBy)\r\n\r\n"
        var sections: [String] = []
        for (name, data) in items {
            let digest = Data(SHA256.hash(data: data)).base64EncodedString()
            let sec = wrapLine("Name: " + name) + "\r\n"
                + wrapLine("SHA-256-Digest: " + digest) + "\r\n\r\n"
            sections.append(sec)
        }
        head += sections.joined()
        return (Data(head.utf8), sections)
    }

    static func buildSF(manifest: Data, items: [(String, Data)], sections: [String]) -> Data {
        let whole = Data(SHA256.hash(data: manifest)).base64EncodedString()
        var body = "Signature-Version: 1.0\r\nCreated-By: \(createdBy)\r\n"
            + "SHA-256-Digest-Manifest: \(whole)\r\n\r\n"
        for (idx, item) in items.enumerated() {
            let secDigest = Data(SHA256.hash(data: Data(sections[idx].utf8))).base64EncodedString()
            body += wrapLine("Name: " + item.0) + "\r\n"
                + wrapLine("SHA-256-Digest: " + secDigest) + "\r\n\r\n"
        }
        return Data(body.utf8)
    }

    // MARK: v2

    static func lp(_ data: Data) -> Data {
        var d = withUnsafeBytes(of: UInt32(data.count).littleEndian) { Data($0) }
        d.append(data)
        return d
    }

    static func chunkDigests(_ data: Data) -> [Data] {
        var out: [Data] = []
        var index = 0
        while index < data.count {
            let end = min(index + chunkSize, data.count)
            var hasher = SHA256()
            hasher.update(data: Data([0xA5]))
            hasher.update(data: withUnsafeBytes(of: UInt32(end - index).littleEndian) { Data($0) })
            hasher.update(data: data.subdata(in: index..<end))
            out.append(Data(hasher.finalize()))
            index = end
        }
        return out
    }

    static func contentDigest(_ parts: [Data]) -> Data {
        var all: [Data] = []
        for part in parts { all.append(contentsOf: chunkDigests(part)) }
        var hasher = SHA256()
        hasher.update(data: Data([0x5A]))
        hasher.update(data: withUnsafeBytes(of: UInt32(all.count).littleEndian) { Data($0) })
        for d in all { hasher.update(data: d) }
        return Data(hasher.finalize())
    }

    static func buildSigningBlock(digest: Data, key: SigningKey, cert: SelfSignedCertificate) throws -> Data {
        let alg = withUnsafeBytes(of: sigAlgRsaPkcs1Sha256.littleEndian) { Data($0) }
        let digests = lp(alg + lp(digest))
        let certs = lp(cert.der)
        let signedData = lp(digests) + lp(certs) + lp(Data())
        let signature = try key.sign(signedData)
        let signatures = lp(alg + lp(signature))
        let signer = lp(signedData) + lp(signatures) + lp(key.subjectPublicKeyInfo)
        let value = lp(lp(signer))

        var pair = withUnsafeBytes(of: UInt64(4 + value.count).littleEndian) { Data($0) }
        pair.append(withUnsafeBytes(of: v2BlockID.littleEndian) { Data($0) })
        pair.append(value)

        let size = UInt64(pair.count + 8 + 16)
        var block = withUnsafeBytes(of: size.littleEndian) { Data($0) }
        block.append(pair)
        block.append(withUnsafeBytes(of: size.littleEndian) { Data($0) })
        block.append(signingBlockMagic)
        return block
    }

    static func writeU32(_ data: inout Data, at offset: Int, value: UInt32) {
        let bytes = withUnsafeBytes(of: value.littleEndian) { Array($0) }
        for (i, b) in bytes.enumerated() where offset + i < data.count {
            data[offset + i] = b
        }
    }
}
