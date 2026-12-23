import Foundation

/// 裸 TCP 封装：带内部缓冲的精确读、可超时、SO_NOSIGPIPE。
///
/// 缓冲必须留在对象里——ADB 是长连接字节流，一次读超时若把半截数据丢掉，
/// 后续所有消息都会错位。
final class AdbSocket {

    enum SocketError: LocalizedError {
        case connect(String)
        case timeout
        case closed
        case send(String)

        var errorDescription: String? {
            switch self {
            case .connect(let m): return "连接失败：\(m)"
            case .timeout: return "读取超时"
            case .closed: return "连接已断开"
            case .send(let m): return "发送失败：\(m)"
            }
        }
    }

    private var fd: Int32 = -1
    private var buffer = [UInt8]()
    private let writeLock = NSLock()

    var isOpen: Bool { fd >= 0 }

    // MARK: 连接

    func connect(host: String, port: UInt16, timeout: TimeInterval) throws {
        var hints = addrinfo()
        hints.ai_family = AF_INET
        hints.ai_socktype = SOCK_STREAM
        hints.ai_protocol = IPPROTO_TCP

        var result: UnsafeMutablePointer<addrinfo>?
        let status = getaddrinfo(host, String(port), &hints, &result)
        guard status == 0, let info = result else {
            throw SocketError.connect("地址解析失败")
        }
        defer { freeaddrinfo(result) }

        let sock = socket(info.pointee.ai_family, info.pointee.ai_socktype, info.pointee.ai_protocol)
        guard sock >= 0 else {
            throw SocketError.connect("无法创建套接字")
        }

        // 非阻塞 connect + poll 实现连接超时
        let originalFlags = fcntl(sock, F_GETFL, 0)
        _ = fcntl(sock, F_SETFL, originalFlags | O_NONBLOCK)

        let rc = Darwin.connect(sock, info.pointee.ai_addr, info.pointee.ai_addrlen)
        if rc != 0 {
            if errno != EINPROGRESS {
                Darwin.close(sock)
                throw SocketError.connect("目标不可达")
            }
            var pfd = pollfd(fd: sock, events: Int16(POLLOUT), revents: 0)
            let ready = poll(&pfd, 1, Int32(timeout * 1000))
            if ready <= 0 {
                Darwin.close(sock)
                throw SocketError.connect("连接超时")
            }
            var soError: Int32 = 0
            var len = socklen_t(MemoryLayout<Int32>.size)
            getsockopt(sock, SOL_SOCKET, SO_ERROR, &soError, &len)
            if soError != 0 {
                Darwin.close(sock)
                throw SocketError.connect("端口未开放")
            }
        }

        _ = fcntl(sock, F_SETFL, originalFlags)

        var one: Int32 = 1
        setsockopt(sock, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
        setsockopt(sock, IPPROTO_TCP, TCP_NODELAY, &one, socklen_t(MemoryLayout<Int32>.size))

        fd = sock
        buffer.removeAll(keepingCapacity: true)
    }

    func close() {
        writeLock.lock()
        let sock = fd
        fd = -1
        writeLock.unlock()
        if sock >= 0 {
            Darwin.close(sock)
        }
        buffer.removeAll(keepingCapacity: false)
    }

    // MARK: 写

    func writeAll(_ bytes: [UInt8]) throws {
        guard !bytes.isEmpty else { return }
        writeLock.lock()
        defer { writeLock.unlock() }
        guard fd >= 0 else { throw SocketError.closed }

        var offset = 0
        while offset < bytes.count {
            let sent = bytes[offset...].withUnsafeBytes { ptr -> Int in
                guard let base = ptr.baseAddress else { return -1 }
                return send(fd, base, ptr.count, 0)
            }
            if sent <= 0 {
                if errno == EINTR { continue }
                throw SocketError.send("写入被中断")
            }
            offset += sent
        }
    }

    // MARK: 读

    /// 读满 count 字节；超时抛错，已收到的部分保留在缓冲里下次继续。
    func readExact(_ count: Int, timeout: TimeInterval) throws -> [UInt8] {
        guard fd >= 0 else { throw SocketError.closed }
        let deadline = Date().addingTimeInterval(timeout)
        var scratch = [UInt8](repeating: 0, count: 64 * 1024)

        while buffer.count < count {
            let remain = deadline.timeIntervalSinceNow
            if remain <= 0 { throw SocketError.timeout }

            var pfd = pollfd(fd: fd, events: Int16(POLLIN), revents: 0)
            let ready = poll(&pfd, 1, Int32(max(1, remain * 1000)))
            if ready == 0 { throw SocketError.timeout }
            if ready < 0 {
                if errno == EINTR { continue }
                throw SocketError.closed
            }

            let want = min(scratch.count, max(4096, count - buffer.count))
            let got = scratch.withUnsafeMutableBytes { ptr -> Int in
                guard let base = ptr.baseAddress else { return -1 }
                return recv(fd, base, want, 0)
            }
            if got <= 0 {
                if got < 0 && errno == EINTR { continue }
                throw SocketError.closed
            }
            buffer.append(contentsOf: scratch[0..<got])
        }

        let out = Array(buffer[0..<count])
        buffer.removeFirst(count)
        return out
    }
}
