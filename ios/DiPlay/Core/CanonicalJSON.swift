import Foundation
import CoreFoundation

/// JSON 值的可排序表示，用于生成与 Python
/// `json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))`
/// 完全一致的字节，供 Ed25519 验签使用。
indirect enum JSONValue {
    case null
    case bool(Bool)
    case int(Int64)
    case double(Double)
    case string(String)
    case array([JSONValue])
    case object([String: JSONValue])

    // MARK: 取值便捷方法

    var stringValue: String {
        if case .string(let s) = self { return s }
        return ""
    }

    var intValue: Int64 {
        switch self {
        case .int(let v): return v
        case .double(let v): return Int64(v)
        default: return 0
        }
    }

    var boolValue: Bool {
        if case .bool(let v) = self { return v }
        return false
    }

    var objectValue: [String: JSONValue]? {
        if case .object(let o) = self { return o }
        return nil
    }

    var arrayValue: [JSONValue]? {
        if case .array(let a) = self { return a }
        return nil
    }

    func value(_ key: String) -> JSONValue? {
        return objectValue?[key]
    }

    func string(_ key: String, default def: String = "") -> String {
        guard let v = value(key) else { return def }
        return v.stringValue
    }

    func int(_ key: String, default def: Int64 = 0) -> Int64 {
        guard let v = value(key) else { return def }
        return v.intValue
    }

    func bool(_ key: String, default def: Bool = false) -> Bool {
        guard let v = value(key) else { return def }
        return v.boolValue
    }
}

enum CanonicalJSON {

    enum ParseError: LocalizedError {
        case invalid(String)
        var errorDescription: String? {
            switch self {
            case .invalid(let m): return m
            }
        }
    }

    // MARK: 解析

    static func parse(_ data: Data) throws -> JSONValue {
        let any: Any
        do {
            any = try JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed])
        } catch {
            throw ParseError.invalid("JSON 解析失败")
        }
        return convert(any)
    }

    static func parse(_ text: String) throws -> JSONValue {
        guard let data = text.data(using: .utf8) else {
            throw ParseError.invalid("JSON 编码错误")
        }
        return try parse(data)
    }

    private static func convert(_ any: Any) -> JSONValue {
        if any is NSNull { return .null }
        if let num = any as? NSNumber {
            // Bool 在 ObjC 里也是 NSNumber，必须先按 CFBoolean 类型判断
            if CFGetTypeID(num) == CFBooleanGetTypeID() {
                return .bool(num.boolValue)
            }
            if CFNumberIsFloatType(num) {
                return .double(num.doubleValue)
            }
            return .int(num.int64Value)
        }
        if let s = any as? String { return .string(s) }
        if let arr = any as? [Any] {
            return .array(arr.map { convert($0) })
        }
        if let dict = any as? [String: Any] {
            var out = [String: JSONValue]()
            for (k, v) in dict { out[k] = convert(v) }
            return .object(out)
        }
        return .null
    }

    // MARK: 序列化

    /// 规范化字节：键按码点排序、无空格、非 ASCII 原样 UTF-8。
    static func canonicalize(_ value: JSONValue) -> Data {
        var out = ""
        write(&out, value)
        return Data(out.utf8)
    }

    private static func write(_ out: inout String, _ value: JSONValue) {
        switch value {
        case .null:
            out += "null"
        case .bool(let b):
            out += b ? "true" : "false"
        case .int(let i):
            out += String(i)
        case .double(let d):
            out += formatDouble(d)
        case .string(let s):
            writeString(&out, s)
        case .array(let items):
            out += "["
            for (i, item) in items.enumerated() {
                if i > 0 { out += "," }
                write(&out, item)
            }
            out += "]"
        case .object(let dict):
            out += "{"
            let keys = dict.keys.sorted { $0 < $1 }
            for (i, key) in keys.enumerated() {
                if i > 0 { out += "," }
                writeString(&out, key)
                out += ":"
                write(&out, dict[key] ?? .null)
            }
            out += "}"
        }
    }

    /// Python repr(float) 的近似：最短往返表示，整数补 .0
    private static func formatDouble(_ d: Double) -> String {
        if d == d.rounded() && abs(d) < 1e16 {
            return String(format: "%.1f", d)
        }
        return String(d)
    }

    /// Python 的字符串转义规则：只转义引号、反斜杠与控制字符
    private static func writeString(_ out: inout String, _ s: String) {
        out += "\""
        for scalar in s.unicodeScalars {
            switch scalar.value {
            case 0x22:
                out += "\\\""
            case 0x5C:
                out += "\\\\"
            case 0x08:
                out += "\\b"
            case 0x09:
                out += "\\t"
            case 0x0A:
                out += "\\n"
            case 0x0C:
                out += "\\f"
            case 0x0D:
                out += "\\r"
            default:
                if scalar.value < 0x20 {
                    out += String(format: "\\u%04x", scalar.value)
                } else {
                    out.unicodeScalars.append(scalar)
                }
            }
        }
        out += "\""
    }
}
