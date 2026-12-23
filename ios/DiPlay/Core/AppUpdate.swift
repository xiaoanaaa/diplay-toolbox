import Foundation
import CryptoKit

/// 应用更新：拉取 Ed25519 签名的更新清单，比对版本号后给出提示。
///
/// 清单格式与安卓端 `AppUpdate.java` 完全同源，由 PC 端 toolbox_update.py 签名上传：
/// `{"payload": {...}, "signature": "<base64>"}`
/// 签名对象是 payload 的规范化 JSON 字节，只有验签通过的信息才会被采用。
///
/// iOS 版不下载安装包（iOS 不能安装 APK，也不能自我更新 ipa），
/// 这里只用于展示最新版本号与更新内容，与安卓端「关于 → 更新内容」一致。
enum AppUpdate {

    /// 1.6.0 起统一走 api.example.invalid 国内链路（.163 反代 → Worker → R2），
    /// 与安卓端一致，4G/WiFi 都可达；旧 d12 / toolbox.CF 域名已弃用。
    /// ⚠ 必须配合 bustCache()：不带 ?t= 时边缘可能返回旧清单。
    static let manifestURL =
        "https://api.example.invalid/diplay/toolbox/app_update.json"

    private static let maxSize = 256 * 1024

    struct Info {
        var version: String = ""
        var versionCode: Int = 0
        var notes: String = ""
        var file: String = ""
        var baseURL: String = ""
        var object: String = ""
        var nonce: String = ""
        var sha256: String = ""
        var size: Int64 = 0
    }

    enum UpdateError: LocalizedError {
        case message(String)
        var errorDescription: String? {
            switch self {
            case .message(let m): return m
            }
        }
    }

    /// 本机版本号，取自 Info.plist 的 MARKETING_VERSION（构建时已替换）
    static var localVersion: String {
        return Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
    }

    static var localVersionCode: Int {
        guard let text = Bundle.main.infoDictionary?["CFBundleVersion"] as? String else { return 0 }
        return Int(text) ?? 0
    }

    // MARK: 拉取 + 验签

    static func fetch() async throws -> Info {
        guard let url = URL(string: URLTools.bustCache(manifestURL)) else {
            throw UpdateError.message("更新清单地址非法")
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 20
        request.setValue("DiPlay-Toolbox (iOS)", forHTTPHeaderField: "User-Agent")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("no-cache", forHTTPHeaderField: "Cache-Control")

        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, http.statusCode != 200 {
            throw UpdateError.message("更新服务器返回 HTTP \(http.statusCode)")
        }
        if data.count > maxSize {
            throw UpdateError.message("更新清单过大")
        }
        guard let text = String(data: data, encoding: .utf8) else {
            throw UpdateError.message("更新清单编码错误")
        }
        return try verify(text)
    }

    /// 验签并解析，逻辑与 RemoteManifest.verify 一致，只换字段
    static func verify(_ text: String) throws -> Info {
        let root = try CanonicalJSON.parse(text)
        guard let payload = root.value("payload"),
              case .object = payload else {
            throw UpdateError.message("更新清单缺少 payload")
        }
        guard let signatureText = root.value("signature")?.stringValue,
              let signature = Data(base64Encoded: signatureText) else {
            throw UpdateError.message("更新清单签名编码错误")
        }

        let message = CanonicalJSON.canonicalize(payload)
        guard let keyBytes = Data.fromHex(RemoteManifest.publicKeyHex),
              let publicKey = try? Curve25519.Signing.PublicKey(rawRepresentation: keyBytes),
              publicKey.isValidSignature(signature, for: message) else {
            throw UpdateError.message("更新清单签名校验失败")
        }

        var info = Info()
        info.version = payload.string("version")
        info.versionCode = Int(payload.int("version_code"))
        info.notes = payload.string("notes")
        info.file = payload.string("file")
        info.baseURL = payload.string("base_url")
        info.object = payload.string("object")
        info.nonce = payload.string("nonce")
        info.sha256 = payload.string("sha256")
        info.size = payload.int("size")

        // 与安卓端同样的字段校验，防止被篡改的清单触发异常路径
        if info.versionCode <= 0 {
            throw UpdateError.message("更新清单缺少版本号")
        }
        if !info.baseURL.hasPrefix("https://") {
            throw UpdateError.message("更新清单下载地址非法")
        }
        guard info.sha256.count == 64, info.sha256.allSatisfy(isLowerHex) else {
            throw UpdateError.message("更新清单校验值非法")
        }
        guard info.object.count == 64, info.object.allSatisfy(isLowerHex) else {
            throw UpdateError.message("更新清单对象名非法")
        }
        if !info.nonce.isEmpty {
            guard info.nonce.count == 32, info.nonce.allSatisfy(isLowerHex) else {
                throw UpdateError.message("更新清单随机量非法")
            }
        }
        if info.size <= 0 {
            throw UpdateError.message("更新清单缺少文件大小")
        }
        return info
    }

    private static func isLowerHex(_ c: Character) -> Bool {
        return (c >= "0" && c <= "9") || (c >= "a" && c <= "f")
    }

    // MARK: 版本比较

    /// 是否比本机新：先比 versionCode，缺失时回落版本号分段比较
    static func isNewer(_ info: Info) -> Bool {
        if info.versionCode > 0 && localVersionCode > 0 {
            return info.versionCode > localVersionCode
        }
        return compareVersion(info.version, localVersion) > 0
    }

    /// 分段比较 "1.5.3" 与 "1.5.1"，返回 1 / 0 / -1
    static func compareVersion(_ a: String, _ b: String) -> Int {
        let pa = a.split(separator: ".").map { Int($0) ?? 0 }
        let pb = b.split(separator: ".").map { Int($0) ?? 0 }
        let count = max(pa.count, pb.count)
        for i in 0..<count {
            let x = i < pa.count ? pa[i] : 0
            let y = i < pb.count ? pb[i] : 0
            if x != y { return x > y ? 1 : -1 }
        }
        return 0
    }
}
