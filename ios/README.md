# DiPlay 工具箱 iOS 版

作者：**抖音 · 智能化小安**

纯本地的车机 APK 安装辅助工具：连接已开启无线 ADB 的车机，把本地 APK 推过去安装、按平台重签名、开终端下命令。**不联网、无授权、无云端清单。**

> iOS 受系统限制不支持 USB ADB，只能连接已经开放无线 ADB（`adb tcpip` 或开发者选项里的无线调试）的车机。

## 一、功能

- **无线 ADB 连接**：局域网扫描车机 banner，直连 `IP:5555`，握手失败给完整诊断
- **本地 APK 直装**：从文件 App 选安装包，推送到车机安装并启动
- **按平台重签名**：梧桐 / 飞鱼 / CS75P / UNI-T / CS55PLUS 五平台固定签名，支持自定义序列号；纯 Swift 实现 APK v2/v3 签名
- **车机应用管理**：列出已装应用，一键启动 / 卸载
- **ADB 终端**：直接下发 shell 命令，带运行日志

## 二、工程结构

```
ios/
├── DiPlay.xcodeproj/project.pbxproj   # 手写工程文件，Xcode 14+ 可直接打开
├── push.sh                            # 推送到你自己的仓库、用 GitHub Actions 云端出 IPA
└── DiPlay/
    ├── DiPlayApp.swift                # 入口
    ├── Info.plist                     # 本地网络权限、文件共享
    ├── Assets.xcassets                # 应用图标
    ├── Core/                          # 逻辑层，与安卓版逐行对照移植
    │   ├── BinaryUtils.swift          # 十六进制/小端读写 + 分块读文件
    │   ├── AdbKey.swift               # RSA-2048 + ADB 公钥结构体（n0inv/rr）
    │   ├── AdbSocket.swift            # 带缓冲的 TCP 精确读
    │   ├── AdbClient.swift            # ADB 协议：CNXN/AUTH/OPEN/WRTE/OKAY/CLSE
    │   ├── WifiDiscovery.swift        # 局域网扫描 + banner 探测
    │   ├── ApkParser.swift            # ZIP + deflate + 二进制 AXML 解析
    │   ├── ApkSigner / ApkSignDer / ApkSignZip  # APK v2/v3 重签名
    │   ├── Platforms.swift            # 五平台定义（wt/fy/cs75p/unit/55p）
    │   ├── CarApps.swift              # pm list / dumpsys 解析
    │   └── SelfTest.swift             # 启动自检
    ├── State/AppState.swift           # 全局状态（连接 / 沙箱安装包 / 应用 / 日志）
    └── UI/
        ├── Theme.swift                # 配色、卡片、按钮、平台胶囊
        ├── RootView.swift             # 3 个 Tab：连接 / 终端 / 我的
        ├── HomeView.swift             # 无线连接 + 本地安装（重签名）+ 车机应用入口
        ├── AppsView.swift             # 车机应用管理（连接页弹窗）
        ├── ConsoleView.swift          # 终端
        ├── DocumentPicker.swift       # 文件选择
        └── AboutView.swift            # 运行日志 / 免责声明
```

## 三、出 IPA：两条路

### 方式 A：GitHub Actions 云端编译（不需要 Mac，推荐）

iOS 应用必须由 Apple 的 Xcode + iOS SDK 编译，而 Xcode 只跑在 macOS 上，Windows 上没有低成本本地方案，所以云端 macOS 是最省事的出包方式。

1. 在 GitHub 网页新建一个**空仓库**（不要勾 README / .gitignore / License）
2. 在本目录执行：

```bash
bash push.sh https://github.com/你的用户名/diplay-ios.git
```

3. 在你自己的仓库里配置一个 macOS runner 的编译工作流（`xcodebuild` 编译后用 `codesign` 做 ad-hoc 签名，产物打成 `.ipa` 作为 artifact）
4. 触发工作流，等几分钟后从 **Artifacts** 下载未签名 / ad-hoc 签名 IPA

未签名 IPA 用 **Sideloadly**（Windows / Mac 都能跑）或 AltStore 自签后装机。

### 方式 B：本地 Mac

用 Xcode 打开 `DiPlay.xcodeproj`，在 Signing & Capabilities 里配置自己的开发团队，直接 Run 或 Product → Archive。

## 四、车机上要先做的事

1. 车机开启 USB 调试 / 无线调试
2. 让车机进入 adb 监听状态（`adb tcpip 5555` 或系统设置里的无线调试）
3. 手机与车机处于同一局域网
4. App 里扫描或手动填入车机 IP 连接

## 五、车机 shell 密码

部分车机定制 shell 需要密码认证。本仓库**不内置任何口令**，需要时在连接页的密码入口自行填写。

## License

MIT — 详见仓库根目录 [LICENSE](../LICENSE)。
