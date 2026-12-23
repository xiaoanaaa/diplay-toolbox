import Foundation
import Security

/// ADB RSA 认证密钥。
///
/// ADB 首次连接会发 AUTH_TOKEN，主机必须用 RSA-2048 私钥做 SHA1 签名；
/// 车机不认这个签名时回第二个 AUTH_TOKEN，主机再送上公钥，由车机弹窗确认。
/// 公钥格式是 Android mincrypt 的 RSAPublicKey 结构（含 n0inv 与 rr 两个加速量），
/// 不能用标准 PKCS#1 代替。
enum AdbKey {

    private static let keychainService = "com.xiaoan.diplay.ios.adbkey"
    private static let keychainAccount = "adb_rsa_2048"

    enum KeyError: LocalizedError {
        case message(String)
        var errorDescription: String? {
            switch self {
            case .message(let m): return m
            }
        }
    }

    // MARK: 密钥存取

    static func loadOrCreate() throws -> SecKey {
        if let data = loadKeychainData() {
            var error: Unmanaged<CFError>?
            let attrs: [String: Any] = [
                kSecAttrKeyType as String: kSecAttrKeyTypeRSA,
                kSecAttrKeyClass as String: kSecAttrKeyClassPrivate
            ]
            if let key = SecKeyCreateWithData(data as CFData, attrs as CFDictionary, &error) {
                return key
            }
        }
        let key = try generate()
        if let exported = SecKeyCopyExternalRepresentation(key, nil) {
            saveKeychainData(exported as Data)
        }
        return key
    }

    private static func generate() throws -> SecKey {
        let attrs: [String: Any] = [
            kSecAttrKeyType as String: kSecAttrKeyTypeRSA,
            kSecAttrKeySizeInBits as String: 2048,
            kSecPrivateKeyAttrs as String: [
                kSecAttrIsPermanent as String: false
            ]
        ]
        var error: Unmanaged<CFError>?
        guard let key = SecKeyCreateRandomKey(attrs as CFDictionary, &error) else {
            throw KeyError.message("生成 ADB 密钥失败")
        }
        return key
    }

    private static func loadKeychainData() -> Data? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService,
            kSecAttrAccount as String: keychainAccount,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]
        var result: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        guard status == errSecSuccess else { return nil }
        return result as? Data
    }

    private static func saveKeychainData(_ data: Data) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService,
            kSecAttrAccount as String: keychainAccount
        ]
        SecItemDelete(query as CFDictionary)
        var add = query
        add[kSecValueData as String] = data
        add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlock
        SecItemAdd(add as CFDictionary, nil)
    }

    // MARK: 签名与公钥

    /// 用私钥对 token 做 SHA1withRSA
    static func sign(token: [UInt8], privateKey: SecKey) throws -> Data {
        var error: Unmanaged<CFError>?
        let result = SecKeyCreateSignature(
            privateKey,
            .rsaSignatureMessagePKCS1v15SHA1,
            Data(token) as CFData,
            &error
        )
        guard let signature = result else {
            throw KeyError.message("ADB 签名失败")
        }
        return signature as Data
    }

    /// 生成 ADB 公钥载荷：base64(结构体) + " adb@diplay\0"
    static func publicKeyPayload(privateKey: SecKey) throws -> [UInt8] {
        guard let publicKey = SecKeyCopyPublicKey(privateKey) else {
            throw KeyError.message("无法取到 ADB 公钥")
        }
        guard let exported = SecKeyCopyExternalRepresentation(publicKey, nil) else {
            throw KeyError.message("无法导出 ADB 公钥")
        }
        guard let modulus = parseRSAModulus(exported as Data) else {
            throw KeyError.message("无法解析 RSA 模数")
        }

        let modLen = modulus.count          // 256
        let wordLen = modLen / 4            // 64
        // modulus 是大端，最低 4 字节在末尾，末字节是最低位
        let n0 = UInt32(modulus[modLen - 1])
            | (UInt32(modulus[modLen - 2]) << 8)
            | (UInt32(modulus[modLen - 3]) << 16)
            | (UInt32(modulus[modLen - 4]) << 24)
        let n0inv = montgomeryN0Inv(n0)
        let rr = montgomeryRSquared(modulus, bits: modLen * 8)

        var blob = [UInt8]()
        blob.append(contentsOf: LE.u32(UInt32(wordLen)))
        blob.append(contentsOf: LE.u32(n0inv))
        blob.append(contentsOf: modulus.reversed())   // 小端模数
        blob.append(contentsOf: rr.reversed())        // 小端 rr
        blob.append(contentsOf: LE.u32(65537))

        let base64 = Data(blob).base64EncodedString()
        var out = Array((base64 + " adb@diplay").utf8)
        out.append(0)
        return out
    }

    // MARK: RSA 公钥 DER 解析

    /// PKCS#1 RSAPublicKey: SEQUENCE { INTEGER n, INTEGER e }
    private static func parseRSAModulus(_ der: Data) -> [UInt8]? {
        let bytes = [UInt8](der)
        var i = 0

        func readLength() -> Int? {
            guard i < bytes.count else { return nil }
            let first = bytes[i]
            i += 1
            if first < 0x80 { return Int(first) }
            let count = Int(first & 0x7F)
            guard count > 0, i + count <= bytes.count else { return nil }
            var len = 0
            for _ in 0..<count {
                len = (len << 8) | Int(bytes[i])
                i += 1
            }
            return len
        }

        // SEQUENCE
        guard i < bytes.count, bytes[i] == 0x30 else { return nil }
        i += 1
        guard readLength() != nil else { return nil }

        // INTEGER n
        guard i < bytes.count, bytes[i] == 0x02 else { return nil }
        i += 1
        guard let nLen = readLength(), i + nLen <= bytes.count else { return nil }
        var n = Array(bytes[i..<(i + nLen)])
        while n.first == 0 && n.count > 1 { n.removeFirst() }
        // 固定 2048 位：去掉前导 0 后应正好 256 字节
        guard n.count == 256 else { return nil }
        return n
    }

    // MARK: Montgomery 常量

    /// -n⁻¹ mod 2³²，Newton 迭代 5 轮即可从 mod 2 收敛到 mod 2³²
    private static func montgomeryN0Inv(_ n0: UInt32) -> UInt32 {
        var x: UInt32 = 1
        for _ in 0..<5 {
            x = x &* (2 &- n0 &* x)
        }
        return 0 &- x
    }

    /// rr = 2^(2·bits) mod n，按大端字节逐位左移并约减
    private static func montgomeryRSquared(_ n: [UInt8], bits: Int) -> [UInt8] {
        let count = n.count
        var r = [UInt8](repeating: 0, count: count)
        r[count - 1] = 1
        for _ in 0..<(bits * 2) {
            var carry: UInt8 = 0
            var i = count - 1
            while i >= 0 {
                let next = r[i] >> 7
                r[i] = (r[i] << 1) | carry
                carry = next
                if i == 0 { break }
                i -= 1
            }
            if carry != 0 || compareBytes(r, n) >= 0 {
                subtractBytes(&r, n)
            }
        }
        return r
    }

    private static func compareBytes(_ a: [UInt8], _ b: [UInt8]) -> Int {
        for i in 0..<min(a.count, b.count) {
            if a[i] != b[i] { return a[i] > b[i] ? 1 : -1 }
        }
        return 0
    }

    private static func subtractBytes(_ a: inout [UInt8], _ b: [UInt8]) {
        var borrow = 0
        var i = a.count - 1
        while i >= 0 {
            let diff = Int(a[i]) - Int(b[i]) - borrow
            if diff < 0 {
                a[i] = UInt8(diff + 256)
                borrow = 1
            } else {
                a[i] = UInt8(diff)
                borrow = 0
            }
            if i == 0 { break }
            i -= 1
        }
    }
}
