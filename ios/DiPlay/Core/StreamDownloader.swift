import Foundation

/// 流式下载到文件，边收边写盘并回报进度。
///
/// 不用 URLSession.download(for:) 是因为它先把整个文件落到系统临时目录，
/// 再让我们解密，168MB 的包会额外占一份磁盘；这里直接写目标 .part 文件。
final class StreamDownloader: NSObject, URLSessionDataDelegate {

    enum DownloadFailure: LocalizedError {
        case http(Int)
        case writeFailed
        case empty

        var errorDescription: String? {
            switch self {
            case .http(let code): return "云端返回 HTTP \(code)"
            case .writeFailed: return "写入本地文件失败"
            case .empty: return "下载内容为空"
            }
        }
    }

    private let dest: URL
    private let onProgress: (Int64, Int64) -> Void

    private var handle: FileHandle?
    private var received: Int64 = 0
    private var expected: Int64 = 0
    private var failure: Swift.Error?
    private var continuation: CheckedContinuation<Void, Swift.Error>?
    private var finished = false
    private var session: URLSession?

    init(dest: URL, onProgress: @escaping (Int64, Int64) -> Void) {
        self.dest = dest
        self.onProgress = onProgress
        super.init()
    }

    /// 下载到 dest；返回实际写入字节数。失败抛错。
    @discardableResult
    func run(_ request: URLRequest) async throws -> Int64 {
        try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Void, Swift.Error>) in
            self.continuation = cont
            let config = URLSessionConfiguration.default
            config.timeoutIntervalForRequest = 60
            config.timeoutIntervalForResource = 900
            config.requestCachePolicy = .reloadIgnoringLocalCacheData
            let session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
            self.session = session
            session.dataTask(with: request).resume()
        }
        return received
    }

    private func finish(_ error: Swift.Error?) {
        guard !finished else { return }
        finished = true
        try? handle?.close()
        handle = nil
        session?.finishTasksAndInvalidate()
        session = nil
        let cont = continuation
        continuation = nil
        if let error = error {
            cont?.resume(throwing: error)
        } else {
            cont?.resume()
        }
    }

    // MARK: URLSessionDataDelegate

    func urlSession(_ session: URLSession,
                    dataTask: URLSessionDataTask,
                    didReceive response: URLResponse,
                    completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        if let http = response as? HTTPURLResponse {
            expected = http.expectedContentLength
            if http.statusCode != 200 {
                failure = DownloadFailure.http(http.statusCode)
                completionHandler(.cancel)
                return
            }
        }
        _ = FileManager.default.createFile(atPath: dest.path, contents: nil)
        handle = try? FileHandle(forWritingTo: dest)
        if handle == nil {
            failure = DownloadFailure.writeFailed
            completionHandler(.cancel)
            return
        }
        completionHandler(.allow)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard let handle = handle else { return }
        do {
            try handle.write(contentsOf: data)
        } catch {
            failure = DownloadFailure.writeFailed
            dataTask.cancel()
            return
        }
        received += Int64(data.count)
        onProgress(received, expected)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Swift.Error?) {
        if let failure = failure {
            finish(failure)
        } else if let error = error {
            finish(error)
        } else if received == 0 {
            finish(DownloadFailure.empty)
        } else {
            finish(nil)
        }
    }
}

// MARK: - 简单 GET

enum HTTP {

    static func getText(_ urlString: String, userAgent: String) async throws -> String {
        guard let url = URL(string: urlString) else {
            throw ManifestError.message("地址非法")
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 20
        request.setValue(userAgent, forHTTPHeaderField: "User-Agent")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("no-cache", forHTTPHeaderField: "Cache-Control")

        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, http.statusCode != 200 {
            throw ManifestError.message("云端验证失败：HTTP \(http.statusCode)")
        }
        if data.count > 1024 * 1024 {
            throw ManifestError.message("返回内容过大")
        }
        guard let text = String(data: data, encoding: .utf8) else {
            throw ManifestError.message("返回内容编码错误")
        }
        return text
    }
}
