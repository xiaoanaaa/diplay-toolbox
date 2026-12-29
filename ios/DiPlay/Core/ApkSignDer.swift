import Foundation
import CryptoKit
import Security

// MARK: - DER / ASN.1 编码
//
// iOS 的 Security 框架能生成 RSA 密钥、能做 SHA256withRSA 签名，但没有「生成 X.509
// 证书」和「构造 PKCS#7」的接口。这两样东西本身只是 DER 拼装，所以这里自己写编码器。
//
// 所有字节序：DER 内部长度用大端（ASN.1 规定），APK 侧结构用小端（另有 LittleEndian）。

enum DER {

    /// 长度字段：< 0x80 单字节，否则 0x80|字节数 + 大端长度
    static func length(_ n: Int) -> Data {
        if n < 0x80 { return Data([UInt8(n)]) }
        var bytes: [UInt8] = []
        var v = n
        while v > 0 {
            bytes.insert(UInt8(v & 0xFF), at: 0)
            v >>= 8
        }
        return Data([0x80 | UInt8(bytes.count)] + bytes)
    }

    static func tlv(_ tag: UInt8, _ content: Data) -> Data {
        var d = Data([tag])
        d.append(length(content.count))
        d.append(content)
        return d
    }

    static func seq(_ items: [Data]) -> Data { tlv(0x30, items.reduce(Data(), +)) }
    static func set(_ items: [Data]) -> Data { tlv(0x31, items.reduce(Data(), +)) }
    static func octetString(_ b: Data) -> Data { tlv(0x04, b) }
    static func null() -> Data { tlv(0x05, Data()) }

    /// BIT STRING：首字节是「未使用位数」，证书里的公钥恒为 0
    static func bitString(_ b: Data) -> Data { tlv(0x03, Data([0x00]) + b) }

    /// 正整数（用于证书 serialNumber）：去掉多余前导零，最高位为 1 时补 0x00
    static func positiveInteger(_ raw: Data) -> Data {
        var b = Data(raw.drop(while: { $0 == 0 }))
        if b.isEmpty { b = Data([0]) }
        if b[0] & 0x80 != 0 { b.insert(0, at: 0) }
        return tlv(0x02, b)
    }

    static func integer(_ v: Int) -> Data {
        var bytes: [UInt8] = []
        var n = v
        if n == 0 { bytes = [0] }
        while n > 0 {
            bytes.insert(UInt8(n & 0xFF), at: 0)
            n >>= 8
        }
        return tlv(0x02, Data(bytes))
    }

    /// 用绝对值字节构造 INTEGER（serialNumber 常见为 8~20 字节十六进制）
    static func integerFromHex(_ hex: String) -> Data {
        positiveInteger(Data(hexBytes: hex))
    }

    static func oid(_ dotted: String) -> Data {
        let parts = dotted.split(separator: ".").compactMap { Int($0) }
        guard parts.count >= 2 else { return tlv(0x06, Data()) }
        var body: [UInt8] = [UInt8(parts[0] * 40 + parts[1])]
        for v in parts.dropFirst(2) {
            var chunk: [UInt8] = [UInt8(v & 0x7F)]
            var rest = v >> 7
            while rest > 0 {
                chunk.insert(UInt8((rest & 0x7F) | 0x80), at: 0)
                rest >>= 7
            }
            body.append(contentsOf: chunk)
        }
        return tlv(0x06, Data(body))
    }

    static func utf8String(_ s: String) -> Data { tlv(0x0C, Data(s.utf8)) }
    static func printableString(_ s: String) -> Data { tlv(0x13, Data(s.utf8)) }

    /// 证书时间：RFC 5280 规定 2050 年以前用 UTCTime（两位年），之后必须用 GeneralizedTime。
    /// 有效期给的是 10000 天，会把 notAfter 顶到 2054 年 —— 若仍用 UTCTime，"54" 会被
    /// 解析成 1954，证书直接变成已过期（踩过一次）。
    static func time(_ date: Date) -> Data {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "UTC") ?? TimeZone(secondsFromGMT: 0)!
        let year = cal.component(.year, from: date)
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        if year < 2050 {
            f.dateFormat = "yyMMddHHmmss'Z'"
            return tlv(0x17, Data(f.string(from: date).utf8))
        }
        f.dateFormat = "yyyyMMddHHmmss'Z'"
        return tlv(0x18, Data(f.string(from: date).utf8))
    }

    /// AlgorithmIdentifier：OID + NULL 参数
    static func algorithm(_ oidString: String) -> Data {
        seq([oid(oidString), null()])
    }

    /// Name（X.500）：每个 RDN 是一个 SET，内含一个 AttributeTypeAndValue
    static func name(_ pairs: [(String, String)]) -> Data {
        let rdns = pairs.map { oidString, value in
            set([seq([oid(oidString), printableString(value)])])
        }
        return seq(rdns)
    }
}

extension Data {
    init(hexBytes hex: String) {
        var out = [UInt8]()
        var hi: UInt8?
        for ch in hex.utf8 {
            let nibble: UInt8
            switch ch {
            case 0x30...0x39: nibble = ch - 0x30
            case 0x61...0x66: nibble = ch - 0x61 + 10
            case 0x41...0x46: nibble = ch - 0x41 + 10
            default: continue
            }
            if let h = hi {
                out.append(h << 4 | nibble)
                hi = nil
            } else {
                hi = nibble
            }
        }
        self.init(out)
    }
    // hexString 已由 BinaryUtils.swift 的 `extension Data` 提供，这里不再重复声明
}

// MARK: - OID 常量

enum OID {
    static let sha256WithRSA = "1.2.840.113549.1.1.11"
    static let sha256 = "2.16.840.1.101.3.4.2.1"
    static let rsaEncryption = "1.2.840.113549.1.1.1"
    static let commonName = "2.5.4.3"
    static let organizationName = "2.5.4.10"
    static let organizationalUnit = "2.5.4.11"
    static let countryName = "2.5.4.6"
    static let stateOrProvince = "2.5.4.8"
    static let localityName = "2.5.4.7"
    static let pkcs7SignedData = "1.2.840.113549.1.7.2"
    static let pkcs7Data = "1.2.840.113549.1.7.1"
}

// MARK: - RSA 密钥

/// 只存在于内存的临时签名密钥（与安卓版一致：签完即丢，不落盘）
final class SigningKey {

    let privateKey: SecKey
    let publicKeyDER: Data      // PKCS#1 RSAPublicKey
    let subjectPublicKeyInfo: Data

    init() throws {
        let attrs: [CFString: Any] = [
            kSecAttrKeyType: kSecAttrKeyTypeRSA,
            kSecAttrKeySizeInBits: 2048,
        ]
        var error: Unmanaged<CFError>?
        guard let key = SecKeyCreateRandomKey(attrs as CFDictionary, &error) else {
            throw ApkSignError.message("生成 RSA 密钥失败：\(String(describing: error))")
        }
        guard let pub = SecKeyCopyPublicKey(key) else {
            throw ApkSignError.message("取公钥失败")
        }
        guard let exported = SecKeyCopyExternalRepresentation(pub, &error) else {
            throw ApkSignError.message("导出公钥失败：\(String(describing: error))")
        }
        let pubDER = exported as Data
        privateKey = key
        publicKeyDER = pubDER
        // iOS 导出的 RSA 公钥是 PKCS#1（无 AlgorithmIdentifier），要手工包成 SPKI
        subjectPublicKeyInfo = DER.seq([
            DER.algorithm(OID.rsaEncryption),
            DER.bitString(pubDER),
        ])
    }

    /// SHA256withRSA（PKCS#1 v1.5）
    func sign(_ data: Data) throws -> Data {
        var error: Unmanaged<CFError>?
        guard let signature = SecKeyCreateSignature(
            privateKey, .rsaSignatureMessagePKCS1v15SHA256, data as CFData, &error) else {
            throw ApkSignError.message("RSA 签名失败：\(String(describing: error))")
        }
        return signature as Data
    }

    func signatureLength() -> Int { SecKeyGetBlockSize(privateKey) }
}

// MARK: - 自签证书

struct SelfSignedCertificate {
    let der: Data
    let serialHex: String
    let subjectName: Data       // 供 PKCS#7 的 issuerAndSerialNumber 复用

    /// 与安卓版 ApkSignHelper 完全相同的 DN 与有效期规则
    static let subjectPairs: [(String, String)] = [
        (OID.countryName, "CN"),
        (OID.stateOrProvince, "Beijing"),
        (OID.localityName, "HaiDian"),
        (OID.organizationName, "WTCL"),
        (OID.organizationalUnit, "Android"),
        (OID.commonName, "Android"),
    ]

    static func make(serialHex: String, key: SigningKey, validDays: Int = 10000) throws -> SelfSignedCertificate {
        let name = DER.name(subjectPairs)
        let serial = DER.integerFromHex(serialHex)
        let now = Date()
        let notBefore = DER.time(now.addingTimeInterval(-24 * 60 * 60))
        let notAfter = DER.time(now.addingTimeInterval(Double(validDays) * 24 * 60 * 60))
        let sigAlg = DER.algorithm(OID.sha256WithRSA)

        // TBSCertificate（v3）
        var tbsItems: [Data] = []
        tbsItems.append(DER.tlv(0xA0, DER.integer(2)))       // version [0] EXPLICIT v3
        tbsItems.append(serial)
        tbsItems.append(sigAlg)
        tbsItems.append(name)                                 // issuer
        tbsItems.append(DER.seq([notBefore, notAfter]))        // validity
        tbsItems.append(name)                                 // subject
        tbsItems.append(key.subjectPublicKeyInfo)
        let tbs = DER.seq(tbsItems)

        let signature = try key.sign(tbs)
        let cert = DER.seq([tbs, sigAlg, DER.bitString(signature)])

        return SelfSignedCertificate(der: cert, serialHex: serialHex, subjectName: name)
    }
}

// MARK: - PKCS#7 detached SignedData（JAR 签名的 CERT.RSA）

enum PKCS7 {

    static func detachedSignedData(content: Data, key: SigningKey, cert: SelfSignedCertificate) throws -> Data {
        // digest 算法是纯 SHA-256（2.16.840.1.101.3.4.2.1），不是 sha256WithRSA
        let digestAlg = DER.algorithm(OID.sha256)
        let signerInfo = try signerInfo(content: content, key: key, cert: cert, digestAlg: digestAlg)

        let signedData = DER.seq([
            DER.integer(1),                                  // version
            DER.set([digestAlg]),                            // digestAlgorithms
            DER.seq([DER.oid(OID.pkcs7Data)]),               // encapContentInfo（detached，无内容）
            DER.tlv(0xA0, cert.der),                         // certificates [0] IMPLICIT
            DER.set([signerInfo]),                           // signerInfos
        ])

        return DER.seq([
            DER.oid(OID.pkcs7SignedData),
            DER.tlv(0xA0, signedData),                       // content [0] EXPLICIT
        ])
    }

    private static func signerInfo(content: Data, key: SigningKey,
                                   cert: SelfSignedCertificate, digestAlg: Data) throws -> Data {
        let signature = try key.sign(content)
        // issuerAndSerialNumber = SEQUENCE { issuer Name, serialNumber INTEGER }
        let issuerAndSerial = DER.seq([cert.subjectName, DER.integerFromHex(cert.serialHex)])
        return DER.seq([
            DER.integer(1),                                  // version
            issuerAndSerial,
            digestAlg,
            DER.algorithm(OID.rsaEncryption),
            DER.octetString(signature),
        ])
    }

    /// 从已有 PKCS#7（APK 的 META-INF/*.RSA）里读第一个证书的序列号
    static func issuerSerialHex(_ der: Data) -> String? {
        let contentInfo = DERReader.children(der)                     // OID, [0]
        guard contentInfo.count >= 2 else { return nil }
        let signedData = DERReader.children(contentInfo[1].content)    // version, digests, content, [0]certs, signerInfos
        guard let certsField = signedData.first(where: { $0.tag == 0xA0 }),
              let cert = DERReader.children(certsField.content).first,
              let tbs = DERReader.children(cert.content).first else { return nil }
        let fields = DERReader.children(tbs.content)
        guard let serial = fields.first(where: { $0.tag == 0x02 }) else { return nil }
        var hex = serial.content.hexString
        while hex.hasPrefix("00") && hex.count > 2 { hex.removeFirst(2) }
        return hex
    }
}

// MARK: - 极简 DER 遍历（只用于从已有 PKCS#7 里取证书序列号）

enum DERReader {

    static func children(_ data: Data) -> [(tag: UInt8, content: Data)] {
        var out: [(UInt8, Data)] = []
        var i = 0
        while i + 2 <= data.count {
            let tag = data[i]
            var len = Int(data[i + 1])
            var header = 2
            if len & 0x80 != 0 {
                let n = len & 0x7F
                guard n > 0, i + 2 + n <= data.count else { break }
                len = 0
                for k in 0..<n { len = (len << 8) | Int(data[i + 2 + k]) }
                header = 2 + n
            }
            let start = i + header
            guard len >= 0, start + len <= data.count else { break }
            out.append((tag, data.subdata(in: start..<(start + len))))
            i = start + len
        }
        return out
    }
}

// MARK: - 错误

enum ApkSignError: LocalizedError {
    case message(String)
    var errorDescription: String? {
        switch self {
        case .message(let m): return m
        }
    }
}
