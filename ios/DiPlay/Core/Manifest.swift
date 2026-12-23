import Foundation
import CryptoKit

// MARK: - URL 工具

/// 云端地址的缓存处理，两个坑都出在 Cloudflare 边缘缓存上：
///   1. 清单/名单地址追加 `t=<毫秒>`：绕开「对象尚不存在」的 404 负缓存（缓存 24 小时）
///      以及更新前的旧响应缓存（实测 R2 的更新清单不带 t= 时会返回上一版 version_code）。
///   2. 下载地址追加 `v=<对象名前8位>`：对象名即内容哈希，换包自动换参数；
///      同一对象参数不变，仍能复用缓存。
enum URLTools {

    /// 追加时间戳；已有参数时用 & 追加
    static func bustCache(_ url: String) -> String {
        guard !url.isEmpty else { return url }
        let sep = url.contains("?") ? "&" : "?"
        let stamp = Int(Date().timeIntervalSince1970 * 1000)
        return url + sep + "t=" + String(stamp)
    }

    /// 追加 v=<对象名前8位>；已有 v= 先剥掉，保证幂等
    static func appendVersion(_ url: String, tag: String) -> String {
        guard !url.isEmpty else { return url }
        var t = tag
        if t.count > 8 { t = String(t.prefix(8)) }
        let value = t.isEmpty ? "0" : t

        guard let q = url.firstIndex(of: "?") else {
            return url + "?v=" + value
        }
        let base = String(url[url.startIndex..<q])
        let query = String(url[url.index(after: q)...])
        var kept: [String] = []
        for part in query.split(separator: "&") where !part.hasPrefix("v=") {
            kept.append(String(part))
        }
        kept.append("v=" + value)
        return base + "?" + kept.joined(separator: "&")
    }
}

// MARK: - 云端清单

struct ManifestFile {
    let name: String
    let object: String
    let nonce: String
    let sha256: String
    let size: Int64
    let pkg: String
    let version: String

    /// 清单 display 块里的展示字段（与安卓端 app_meta 同源），缺省为空
    let title: String
    let category: String
    let summary: String

    /// 分发范围标记：true 表示这个应用只在车机的应用商店里上架，
    /// 不出现在云端应用列表（车机商店照常显示、照常能装）。
    let hideCloud: Bool

    /// 云端文件名前缀即车机平台：wt- / fy- / cs75p- / unit- / 55p-
    var platformId: String {
        guard let dash = name.firstIndex(of: "-") else { return "" }
        return String(name[name.startIndex..<dash])
    }

    var displayName: String {
        if !title.isEmpty { return title }
        return fileBaseName
    }

    /// 去掉平台前缀与 .apk 后缀的文件基名
    var fileBaseName: String {
        guard let dash = name.firstIndex(of: "-") else { return name }
        var base = String(name[name.index(after: dash)...])
        if base.lowercased().hasSuffix(".apk") {
            base = String(base.dropLast(4))
        }
        return base
    }

    /// DiPlay 商店安装包：包名是权威判据，文件名兜底。
    /// 这类包免授权即可安装，其余云端 APP 需要授权。
    var isStorePackage: Bool {
        if !pkg.isEmpty { return pkg == ManifestFile.storePackageName }
        return name.lowercased().contains("diplaystore")
    }

    static let storePackageName = "com.diplay.store"
}

struct Manifest {
    var baseURL: String = ""
    var generatedAt: String = ""
    var files: [ManifestFile] = []

    func file(named name: String) -> ManifestFile? {
        return files.first { $0.name == name }
    }
}

enum ManifestError: LocalizedError {
    case message(String)
    var errorDescription: String? {
        switch self {
        case .message(let m): return m
        }
    }
}

enum RemoteManifest {

    /// 1.5.4 起走 R2（与安卓端 RemoteManifest.DEFAULT_URL 一致）。
    /// ⚠ 必须配合 bustCache()：Cloudflare 对 R2 自定义域名会把「对象尚不存在」的 404
    /// 缓存 24 小时，只影响 GET；更新前的旧响应也会被缓存一段时间。
    static let defaultURL = "https://api.example.invalid/diplay/apk/manifest.json"

    /// 更新清单/应用商店清单验签公钥（与 cloud_remote.py 一致）
    static let publicKeyHex = "833a8bdcea8b748add49e9cc6706e8890c656795240ec4e73aa67a3b96f9521a"

    /// 工具箱授权名单专用公钥（2026-12-21 起独立于应用商店）。
    /// 工具箱三端共用，名单由 ed25519_toolbox_private.pem 签发。
    static let licensePublicKeyHex = "79553822893c55c95450f54283806dd1ec71c8446d50f6dcea4f89f51b691781"

    private static let maxSize = 1024 * 1024

    // MARK: 拉取 + 验签

    static func fetch(urlString: String = defaultURL) async throws -> Manifest {
        guard let url = URL(string: URLTools.bustCache(urlString)) else {
            throw ManifestError.message("清单地址非法")
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 20
        request.setValue("DiPlay-Store (iOS)", forHTTPHeaderField: "User-Agent")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("no-cache", forHTTPHeaderField: "Cache-Control")
        // 2026-12-22 Worker 侧对清单/资产加了 X-License-Key 鉴权（指纹名单比对），
        // 三端统一：本机已存授权码就带上，否则会 401（安卓 RemoteManifest 同款）。
        let key = License.storedKey
        if !key.isEmpty {
            request.setValue(key, forHTTPHeaderField: "X-License-Key")
        }

        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, http.statusCode != 200 {
            throw ManifestError.message("HTTP \(http.statusCode)")
        }
        if data.count > maxSize {
            throw ManifestError.message("清单过大")
        }
        guard let text = String(data: data, encoding: .utf8) else {
            throw ManifestError.message("清单编码错误")
        }
        return try verify(text)
    }

    /// 验签并解析 {"payload": {...}, "signature": "<base64>"}
    static func verify(_ text: String) throws -> Manifest {
        let root = try CanonicalJSON.parse(text)
        guard let payload = root.value("payload"),
              case .object = payload else {
            throw ManifestError.message("清单缺少 payload")
        }
        guard let signatureText = root.value("signature")?.stringValue,
              let signature = Data(base64Encoded: signatureText) else {
            throw ManifestError.message("清单签名编码错误")
        }

        let message = CanonicalJSON.canonicalize(payload)
        guard let keyBytes = Data.fromHex(publicKeyHex),
              let publicKey = try? Curve25519.Signing.PublicKey(rawRepresentation: keyBytes),
              publicKey.isValidSignature(signature, for: message) else {
            throw ManifestError.message("清单签名校验失败")
        }

        var manifest = Manifest()
        manifest.baseURL = payload.string("base_url")
        manifest.generatedAt = payload.string("generated_at")

        guard let filesObject = payload.value("files")?.objectValue else {
            return manifest
        }
        for (name, entry) in filesObject {
            let display = entry.value("display")
            let fe = ManifestFile(
                name: name,
                object: entry.string("object"),
                nonce: entry.string("nonce"),
                sha256: entry.string("sha256"),
                size: entry.int("size"),
                pkg: entry.string("package"),
                version: entry.string("version"),
                title: display?.string("name") ?? "",
                category: display?.string("category") ?? "",
                summary: display?.string("desc") ?? "",
                hideCloud: entry.bool("hide_cloud")
            )
            // 分发范围标记：只在车机商店上架的应用，不进云端应用列表
            if fe.hideCloud { continue }
            try checkEntry(fe)
            manifest.files.append(fe)
        }
        manifest.files.sort { $0.name < $1.name }
        return manifest
    }

    /// 对象名由「文件名 | nonce」派生，核对一次可挡住张冠李戴的条目
    private static func checkEntry(_ fe: ManifestFile) throws {
        // 明文体系（2026-12-22）：object 为 APK 文件名、无 nonce；兼容旧加密对象。
        let isPlain = fe.nonce.isEmpty
        // 明文对象名含中文（如 55p-亿连手机互联.apk），只禁路径穿越字符。
        let objectPattern = isPlain ? "^[^/\\\\]+$" : "^[0-9a-f]{64}$"
        guard fe.object.range(of: objectPattern, options: .regularExpression) != nil else {
            throw ManifestError.message("对象名非法：\(fe.name)")
        }
        guard fe.object.contains("/") == false && fe.object.contains("..") == false else {
            throw ManifestError.message("对象名非法（路径穿越）：\(fe.name)")
        }
        guard fe.sha256.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil else {
            throw ManifestError.message("校验值非法：\(fe.name)")
        }
        if isPlain { return }  // 明文包无需 nonce 派生校验
        guard fe.nonce.range(of: "^[0-9a-f]{32}$", options: .regularExpression) != nil,
              let nonce = Data.fromHex(fe.nonce) else {
            throw ManifestError.message("随机量非法：\(fe.name)")
        }
        var material = Data(fe.name.utf8)
        material.append(0x7C)
        material.append(nonce)
        let expect = Array(SHA256.hash(data: material)).hexString
        guard expect == fe.object else {
            throw ManifestError.message("对象名与文件名不匹配：\(fe.name)")
        }
    }

    // MARK: 内置清单（安全加固 2026-12-22：已移除，不再打包全量 object+nonce）

    static func loadBundled() throws -> Manifest {
        throw ManifestError.message("内置清单已移除，请联网加载云端清单")
    }

    static func parsePayload(_ data: Data) throws -> Manifest {
        let payload = try CanonicalJSON.parse(data)
        guard payload.int("version") == 1 else {
            throw ManifestError.message("云端清单版本不支持")
        }
        var manifest = Manifest()
        var base = payload.string("base_url")
        guard base.hasPrefix("https://") else {
            throw ManifestError.message("云端清单 base_url 非法")
        }
        while base.hasSuffix("/") { base.removeLast() }
        manifest.baseURL = base + "/"
        manifest.generatedAt = payload.string("generated_at")

        guard let filesObject = payload.value("files")?.objectValue, !filesObject.isEmpty else {
            throw ManifestError.message("云端清单为空")
        }
        for (name, entry) in filesObject {
            let display = entry.value("display")
            let fe = ManifestFile(
                name: name,
                object: entry.string("object", default: name),
                nonce: entry.string("nonce"),
                sha256: entry.string("sha256").lowercased(),
                size: entry.int("size"),
                pkg: entry.string("package"),
                version: entry.string("version"),
                title: display?.string("name") ?? "",
                category: display?.string("category") ?? "",
                summary: display?.string("desc") ?? "",
                hideCloud: entry.bool("hide_cloud")
            )
            // 分发范围标记：只在车机商店上架的应用，不进云端应用列表
            if fe.hideCloud { continue }
            try validate(fe)
            manifest.files.append(fe)
        }
        manifest.files.sort { $0.name < $1.name }
        return manifest
    }

    private static func validate(_ fe: ManifestFile) throws {
        let lower = fe.name.lowercased()
        guard lower.hasSuffix(".apk"), !fe.name.contains("/"), !fe.name.contains("\\") else {
            throw ManifestError.message("APK 名称非法：\(fe.name)")
        }
        guard fe.size > 0 else {
            throw ManifestError.message("清单条目损坏：\(fe.name)")
        }
        guard fe.sha256.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil else {
            throw ManifestError.message("校验值非法：\(fe.name)")
        }
        guard fe.object.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil else {
            throw ManifestError.message("对象名非法：\(fe.name)")
        }
        if !fe.nonce.isEmpty {
            try checkEntry(fe)
        }
    }
}

// MARK: - 下载解密

enum CloudApk {

    private static let maxRetries = 3

    enum DownloadError: LocalizedError {
        case message(String)
        var errorDescription: String? {
            switch self {
            case .message(let m): return m
            }
        }
    }

    /// 下载并解密一个 APK 到 dest；失败自动重试，不遗留 .part 文件。
    static func download(manifest: Manifest,
                         file: ManifestFile,
                         dest: URL,
                         progress: ((Double) -> Void)?) async throws {
        let part = dest.appendingPathExtension("part")
        var lastError: Error = DownloadError.message("下载失败")

        for attempt in 1...maxRetries {
            do {
                try await downloadOnce(manifest: manifest, file: file, dest: dest, part: part, progress: progress)
                return
            } catch {
                lastError = error
                try? FileManager.default.removeItem(at: part)
                // 失败时清掉目标文件，避免下次把残缺文件当成已下载
                try? FileManager.default.removeItem(at: dest)
                if attempt < maxRetries {
                    try? await Task.sleep(nanoseconds: UInt64(1_500_000_000 * attempt))
                }
            }
        }
        throw lastError
    }

    private static func downloadOnce(manifest: Manifest,
                                     file: ManifestFile,
                                     dest: URL,
                                     part: URL,
                                     progress: ((Double) -> Void)?) async throws {
        // 1.5.4：下载地址带对象哈希前 8 位，绕开 Cloudflare 对 R2 的 404 负缓存。
        // 对象名即内容哈希，同一对象参数不变（仍可复用缓存），换包自动换参数。
        let raw = manifest.baseURL + file.object
        let urlString = URLTools.appendVersion(raw, tag: file.object)
        guard let url = URL(string: urlString) else {
            throw DownloadError.message("下载地址非法")
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 60
        request.setValue("DiPlay-Toolbox/3.1 (iOS)", forHTTPHeaderField: "User-Agent")
        request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        // Worker 对 /diplay/apk/assets/<hash> 同样要求 X-License-Key（与清单一致）
        let key = License.storedKey
        if !key.isEmpty {
            request.setValue(key, forHTTPHeaderField: "X-License-Key")
        }

        if FileManager.default.fileExists(atPath: part.path) {
            try? FileManager.default.removeItem(at: part)
        }
        let downloader = StreamDownloader(dest: part) { written, expected in
            guard expected > 0 else { return }
            progress?(min(1.0, Double(written) / Double(expected)) * 0.75)
        }
        let written = try await downloader.run(request)
        if written != file.size {
            throw DownloadError.message("云端文件大小与清单不一致：\(written)/\(file.size)")
        }

        // 解密
        let input = try FileHandle(forReadingFrom: part)
        defer { try? input.close() }
        if FileManager.default.fileExists(atPath: dest.path) {
            try? FileManager.default.removeItem(at: dest)
        }
        _ = FileManager.default.createFile(atPath: dest.path, contents: nil)
        let output = try FileHandle(forWritingTo: dest)
        defer { try? output.close() }

        if !file.nonce.isEmpty {
            guard let nonce = Data.fromHex(file.nonce) else {
                throw DownloadError.message("随机量非法：\(file.name)")
            }
            let key = CloudCrypto.deriveKey(nonce: Array(nonce), fileName: file.name)
            let result = try CloudCrypto.decrypt(input: input, output: output, key: key, total: file.size) { done, total in
                guard total > 0 else { return }
                progress?(0.75 + min(1.0, Double(done) / Double(total)) * 0.25)
            }
            if result.bytes != file.size {
                throw DownloadError.message("下载不完整：\(result.bytes)/\(file.size)")
            }
            if result.sha256 != file.sha256 {
                throw DownloadError.message("安装包 SHA-256 校验失败")
            }
        } else {
            var hasher = SHA256()
            var done: Int64 = 0
            while true {
                let chunk = try CloudCrypto.readFully(input, count: CloudCrypto.chunkSize)
                if chunk.isEmpty { break }
                let data = Data(chunk)
                try output.write(contentsOf: data)
                hasher.update(data: data)
                done += Int64(chunk.count)
                if file.size > 0 {
                    progress?(0.75 + min(1.0, Double(done) / Double(file.size)) * 0.25)
                }
            }
            if done != file.size {
                throw DownloadError.message("下载不完整：\(done)/\(file.size)")
            }
            if Array(hasher.finalize()).hexString != file.sha256 {
                throw DownloadError.message("安装包 SHA-256 校验失败")
            }
        }

        try? FileManager.default.removeItem(at: part)
        progress?(1.0)
    }
}
