# DiPlay 工具箱（开源版）

车机应用安装辅助工具箱，纯本地功能，无需联网、无需授权。三个平台源码同仓：

| 目录 | 平台 | 版本 | 技术栈 |
|---|---|---|---|
| `android/` | 安卓手机端 | v3.1.0 (vc51) | Java / Gradle / USB ADB |
| `ios/` | iOS 端 | v3.0.0 (build 30) | Swift / SwiftUI / 无线 ADB |
| `pc/` | Windows 电脑版 | v4.1 | Python / Tkinter / Nuitka |

## 功能

- **直装本地 APK**：选择本地安装包，校验车机 shell 权限后推送安装
- **按平台签名**：按车机平台（梧桐/飞鱼/CS75P/UNI-T/CS55PLUS）生成签名包，支持自定义序列号
- **开启无线 ADB**（安卓/PC）：USB 已连接时多路径尝试 `adb tcpip` / `setprop ctl.restart adbd` / 开发者选项 / `persist.adb.tcp.port` / 备用端口，并用真正的 ADB CNXN 握手验证成功后自动切无线；失败输出完整诊断日志
- **ADB 终端 / 诊断日志 / 设备连接管理**（无线 ADB、USB 检测、手动连接）

> iOS 受系统限制不支持 USB ADB，只能连接已经开放无线 ADB 的车机。

## 已移除的功能

云端应用列表、在线商店、云端授权、检查更新、官网网址均已移除；发布包中相关代码经 R8 / 编译器剥离，不产生任何云端网络请求。仓库内保留的部分历史云模块源码已停用，不参与运行，其中的域名已脱敏为 `example.invalid` 占位符。

## 构建

### 安卓

```bash
cd android
./gradlew assembleDebug          # 无需签名即可构建
```

构建正式签名包需自行准备 `android/keystore/signing.properties`（格式见下）与对应 `.jks`，仓库不含任何签名密钥：

```properties
storeFile=keystore/your.jks
storePassword=你的keystore密码
keyAlias=你的别名
keyPassword=你的key密码
```

### iOS

用 Xcode 打开 `ios/DiPlay.xcodeproj`，配置自己的开发团队签名后编译。仓库 `.github/workflows/build-ipa.yml` 为 ad-hoc 打包流水线示例。

### PC

```bash
cd pc
# 需要 Python 3.7+、PyInstaller/Nuitka、Pillow，以及 adb.exe + AdbWinApi.dll + AdbWinUsbApi.dll
# 将 adb 工具放到 pc/ 目录后：
python build_offline.py --onefile --no-lto
```

`pc/keystore/` 下的平台签名证书与私钥未包含在仓库中，如需平台签名功能请自行准备对应 keystore 目录（每个平台 `cert.pem` + `private.pk8`）。

## 安全说明

1. **签名密钥**：本仓库不包含任何发布签名私钥、keystore、证书或云端凭证，请自行生成并妥善保管。
2. **车机 shell 密码**：源码中为兼容特定车机定制 shell 保留了内置认证密码（按原样开源，未做移除）。若用于其它环境或二次分发，请自行评估并替换。
3. **来源与授权**：代码按 MIT License 开源，使用者需自行承担车机操作风险；请仅用于自有设备。

## License

MIT — 详见 [LICENSE](LICENSE)。
