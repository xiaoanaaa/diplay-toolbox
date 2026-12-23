import Foundation
import CryptoKit
import UIKit

/// 云端功能授权：云端签名名单 + 16 位授权码。
///
/// 规则与 Android 版一致，只有设备码来源不同：
/// 设备码 = Crockford Base32(SHA-256("diplay-lic-v1|" + 设备ID + 机型 + 厂商 + 品牌) 前 7 字节)
///
/// iOS 无法拿到 ANDROID_ID，改用 identifierForVendor + 机型标识，
/// 因此 iOS 设备码与安卓设备码互不相同，需要在发码工具里单独登记。
enum License {

    static let buyURL = "https://www.example.invalid/"

    /// 授权名单只走 OSS 单一源，与安卓端 1.5.4 一致：
    /// 发码工具（DiPlayKeyGen / cloud_manager）只写 OSS，单源闭环；
    /// R2 走 Cloudflare 隧道比 OSS 慢 5 倍，名单又是小文件，没必要双写。
    /// 工具箱授权名单（2026-12-21 起独立于应用商店，走国内反代链路，4G 可用）
    static let listURL = "https://api.example.invalid/diplay/toolbox/licenses_toolbox.json"

    private static let alphabet = Array("0123456789ABCDEFGHJKMNPQRSTVWXYZ")

    private static let keyLicense = "license_key"
    private static let keyCachedList = "license_list"
    private static let keyLastSeen = "last_seen_ms"

    private static let dayMillis: Int64 = 24 * 60 * 60 * 1000

    struct Entry {
        var key: String = ""      // 旧版明文名单（兼容）
        var digest: String = ""   // 新版指纹名单：SHA-256(授权码) 前16位 hex
        var expire: String = ""
        var note: String = ""
    }

    enum LicenseError: LocalizedError {
        case message(String)
        var errorDescription: String? {
            switch self {
            case .message(let m): return m
            }
        }
    }

    // MARK: 设备码

    static var deviceCode: String {
        let id = UIDevice.current.identifierForVendor?.uuidString ?? "unknown"
        let raw = "diplay-lic-v1|" + id + "|" + deviceModel + "|Apple|Apple"
        let digest = SHA256.hash(data: Data(raw.utf8))
        return group(base32(Array(digest), use: 7), step: 4)
    }

    /// 机型标识，如 iPhone14,2
    static var deviceModel: String {
        var info = utsname()
        uname(&info)
        let machine = withUnsafePointer(to: &info.machine) {
            $0.withMemoryRebound(to: CChar.self, capacity: 1) {
                String(cString: $0)
            }
        }
        return machine.isEmpty ? UIDevice.current.model : machine
    }

    // MARK: 名单

    static func fetchList() async throws -> [String: Entry] {
        let text = try await HTTP.getText(URLTools.bustCache(listURL), userAgent: "DiPlay-Toolbox (iOS)")
        let licenses = try parseList(text)
        UserDefaults.standard.set(text, forKey: keyCachedList)
        return licenses
    }

    static func cachedList() throws -> [String: Entry] {
        guard let text = UserDefaults.standard.string(forKey: keyCachedList), !text.isEmpty else {
            throw LicenseError.message("本机还没有授权名单")
        }
        return try parseList(text)
    }

    static func parseList(_ text: String) throws -> [String: Entry] {
        let root = try CanonicalJSON.parse(text)
        guard let payload = root.value("payload"), payload.objectValue != nil else {
            throw LicenseError.message("授权名单缺少 payload")
        }
        guard let signatureText = root.value("signature")?.stringValue,
              let signature = Data(base64Encoded: signatureText) else {
            throw LicenseError.message("授权名单签名编码错误")
        }

        let message = CanonicalJSON.canonicalize(payload)
        guard let keyBytes = Data.fromHex(RemoteManifest.licensePublicKeyHex),
              let publicKey = try? Curve25519.Signing.PublicKey(rawRepresentation: keyBytes),
              publicKey.isValidSignature(signature, for: message) else {
            throw LicenseError.message("授权名单签名校验失败")
        }

        guard let list = payload.value("licenses")?.objectValue else {
            throw LicenseError.message("授权名单缺少 licenses")
        }
        var out = [String: Entry]()
        for (device, value) in list {
            guard value.objectValue != nil else { continue }
            var entry = Entry()
            entry.key = value.string("key")
            entry.digest = value.string("digest")
            entry.expire = value.string("expire")
            entry.note = value.string("note")
            out[normalize(device)] = entry
        }
        return out
    }

    // MARK: 校验

    /// 授权码指纹：SHA-256 前 8 字节 hex（与发码工具/商店名单一致）
    static func keyDigest(_ key: String) -> String {
        let d = SHA256.hash(data: Data(key.utf8))
        return Array(d.prefix(8)).map { String(format: "%02x", $0) }.joined()
    }

    /// 返回 nil 表示通过；否则是可直接展示给用户的原因
    static func check(licenses: [String: Entry]?, inputKey: String) -> String? {
        if !Integrity.guardOK() { return "检测到设备环境异常，云端功能不可用" }
        guard let licenses = licenses else { return "本机还没有授权名单" }
        let device = normalize(deviceCode)
        guard device.count == 12 else { return "本机设备码异常，无法校验授权" }
        guard let entry = licenses[device] else { return "云端授权名单里没有本机" }
        let key = normalize(inputKey)
        guard key.count == 16 else { return "授权码应为 16 位" }
        // 安全加固：优先比对指纹（名单不再存明文授权码）；兼容旧明文名单。
        if !entry.digest.isEmpty {
            guard keyDigest(key).lowercased() == entry.digest.lowercased() else {
                return "授权码与云端记录不一致"
            }
        } else if key != normalize(entry.key) {
            return "授权码与云端记录不一致"
        }
        let expire = expireAt(entry.expire)
        if expire < 0 { return "授权名单里的到期日格式不正确" }
        if expire > 0 && nowMillis > expire { return "该授权已过期" }
        return nil
    }

    static func expireAt(_ expire: String) -> Int64 {
        let trimmed = expire.trimmingCharacters(in: .whitespaces)
        if trimmed.isEmpty { return 0 }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(secondsFromGMT: 0)  // 与 Worker UTC 到期判定对齐
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.isLenient = false
        guard let date = formatter.date(from: trimmed) else { return -1 }
        return Int64(date.timeIntervalSince1970 * 1000) + dayMillis
    }

    static func statusText(licenses: [String: Entry]?, key: String) -> String {
        if check(licenses: licenses, inputKey: key) != nil { return "未授权" }
        guard let entry = licenses?[normalize(deviceCode)] else { return "未授权" }
        let expire = expireAt(entry.expire)
        if expire == 0 { return "永久授权" }
        return "有效期至 " + entry.expire.trimmingCharacters(in: .whitespaces)
    }

    // MARK: 存取

    static var storedKey: String {
        UserDefaults.standard.string(forKey: keyLicense) ?? ""
    }

    static func saveKey(_ key: String) {
        UserDefaults.standard.set(normalize(key), forKey: keyLicense)
    }

    /// 记录见过的最大时间戳，防止把系统时间往回调来续期
    static func touch() {
        let real = Int64(Date().timeIntervalSince1970 * 1000)
        let last = Int64(UserDefaults.standard.double(forKey: keyLastSeen))
        if real > last {
            UserDefaults.standard.set(Double(real), forKey: keyLastSeen)
        }
    }

    static var nowMillis: Int64 {
        let real = Int64(Date().timeIntervalSince1970 * 1000)
        let last = Int64(UserDefaults.standard.double(forKey: keyLastSeen))
        return max(real, last)
    }

    // MARK: 编码

    /// 去掉分隔符并统一大小写，O→0、I/L→1，方便手抄录入
    static func normalize(_ s: String) -> String {
        var out = ""
        for ch in s.uppercased() {
            var c = ch
            if c == "O" { c = "0" }
            else if c == "I" || c == "L" { c = "1" }
            if alphabet.contains(c) { out.append(c) }
        }
        return out
    }

    static func group(_ s: String, step: Int) -> String {
        var out = ""
        for (i, ch) in s.enumerated() {
            if i > 0 && i % step == 0 { out.append("-") }
            out.append(ch)
        }
        return out
    }

    static func base32(_ data: [UInt8], use: Int) -> String {
        var out = ""
        var buffer = 0
        var bits = 0
        for i in 0..<min(use, data.count) {
            buffer = (buffer << 8) | Int(data[i])
            bits += 8
            while bits >= 5 {
                out.append(alphabet[(buffer >> (bits - 5)) & 31])
                bits -= 5
                buffer &= (1 << bits) - 1
            }
        }
        if bits > 0 {
            out.append(alphabet[(buffer << (5 - bits)) & 31])
        }
        return out
    }
}
