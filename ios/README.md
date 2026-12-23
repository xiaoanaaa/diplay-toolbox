# DiPlay 工具箱 iOS 版

由安卓版 `DiPlay工具箱-v1.5.3.apk`（`APP/CarInstaller`，6842 行 Java）移植的 SwiftUI 原生 iOS 工程。

当前版本：**1.5.4 (vc23)**，与安卓端 1.5.4 对齐版本号与更新清单。

## 〇、五个 Tab 的分工（1.5.4 起）

| Tab | 内容 | 授权 |
|---|---|---|
| 连接 | 无线 ADB 连车机、局域网扫描、本地 APK 安装（可重签名）、车机应用管理入口 | 不需要 |
| **云端** | 云端 APP 列表（当前平台 22 个，不含商店包） | **需要授权**，未授权时按钮显示「需授权」并拦截 |
| **商店** | DiPlay 商店安装包（`{平台}-DiPlayStore.apk`，取自同一份云端清单） | **不需要授权**，连上就能装 |
| 终端 | 常用命令 + 自由 shell | 不需要 |
| 我的 | 授权激活、更新检查、日志、免责声明 | — |

云端 APP 与商店包靠包名区分：`com.diplay.store` 判为商店包（`ManifestFile.isStorePackage`），其余全部算云端 APP。车机应用管理（启动/卸载）不再是独立 Tab，改从「连接」页已连接时的「车机应用管理」按钮弹窗进入。

## 一、先看这一段：iOS 与安卓的能力差异

| 功能 | 安卓版 | iOS 版 | 原因 |
|---|---|---|---|
| USB-OTG 直连车机 | ✅ 主力方式 | ❌ 不可用 | 苹果不允许第三方 App 访问任意 USB 设备（仅 MFi 硬件） |
| 无线 ADB (TCP 5555) | ✅ | ✅ 完整实现 | BSD socket + 自实现 ADB 协议 |
| 局域网扫描车机 | ✅ | ✅ | 扫 /24 网段 + 读 banner 认型号 |
| 云端 APP（验签+解密下载，需授权） | ✅ | ✅ | CryptoKit Ed25519 + 自带 SHAKE256 |
| 商店安装包（免授权直装） | ✅ | ✅（1.5.4 起） | 同一份清单里筛 `com.diplay.store` |
| 安装 APK 到车机 | ✅ | ✅ | sync push + `pm install` |
| 车机应用管理（启动/卸载） | ✅ | ✅ | `pm` / `monkey` / `dumpsys`（连接页入口） |
| 检查更新（签名清单） | ✅ | ✅（1.5.3 起） | 复用 Ed25519 验签，只提示不下载 APK |
| APK 重签名（改序列号） | ✅ | ✅（1.5.3 起） | 自写 DER/X.509/PKCS#7 + ZIP 重写 + v1/v2 签名块，官方 apksigner 验签通过 |
| 云端授权 | ✅ | ✅（设备码规则不同） | iOS 无 ANDROID_ID，改用 identifierForVendor + 机型 |

**结论：iOS 版 ≈ 安卓版 85% 功能，只差 USB 直连与 v3 签名（v3 仅用于密钥轮换）。**

## 二、工程结构

```
DiPlayIOS/
├── DiPlay.xcodeproj/project.pbxproj     # 手写工程文件，Xcode 14+ 可直接打开
└── DiPlay/
    ├── DiPlayApp.swift                  # 入口
    ├── Info.plist                       # 含本地网络权限、文件共享
    ├── cloud_manifest.json              # 内置云端清单（与安卓版同源）
    ├── Assets.xcassets                  # 图标（脚本生成的播放三角）
    ├── Core/                            # 逻辑层，与 Java 逐行对照移植
    │   ├── Keccak.swift                 # Keccak-f1600 + SHAKE256
    │   ├── CloudCrypto.swift            # SHA-256 派生密钥 + 分块异或解密
    │   ├── CanonicalJSON.swift          # Python json.dumps 等价的规范化序列化
    │   ├── Manifest.swift               # 清单验签 + 下载解密
    │   ├── StreamDownloader.swift       # 流式下载（边收边写盘）
    │   ├── License.swift                # 授权名单验签与校验
    │   ├── AdbKey.swift                 # RSA-2048 + ADB 公钥结构体（n0inv/rr）
    │   ├── AdbSocket.swift              # 带缓冲的 TCP 精确读
    │   ├── AdbClient.swift              # ADB 协议：CNXN/AUTH/OPEN/WRTE/OKAY/CLSE
    │   ├── WifiDiscovery.swift          # 局域网扫描 + banner 探测
    │   ├── ApkParser.swift              # ZIP + deflate + 二进制 AXML 解析
    │   ├── Platforms.swift              # 五平台定义（wt/fy/cs75p/unit/55p）
    │   └── CarApps.swift                # pm list / dumpsys 解析
    ├── State/
    │   └── AppState.swift               # 全局状态（连接/清单/授权/日志）
    └── UI/
        ├── Theme.swift                  # 配色、卡片、按钮、平台胶囊（两页共用）
        ├── RootView.swift               # 5 个 Tab：连接 / 云端 / 商店 / 终端 / 我的
        ├── HomeView.swift               # 连接 + 无线配置 + 本地安装（重签名）+ 车机应用入口
        ├── CloudView.swift              # 云端 APP（需授权）
        ├── StoreView.swift              # DiPlay 商店安装包（免授权）
        ├── AppsView.swift               # 车机应用管理（从连接页弹窗进入）
        ├── ConsoleView.swift            # 终端
        └── AboutView.swift              # 授权 / 日志 / 免责声明
```

约 3900 行 Swift。

## 三、出 IPA：两条路

### 方式 A：GitHub Actions 云端编译（不需要 Mac，推荐）

仓库里已配好 `.github/workflows/build-ipa.yml`：云端 macOS runner 用真 Xcode 编译，产出**未签名 ipa**，直接下载。

1. 在 GitHub 网页新建一个**空仓库**（不要勾 README / .gitignore / License）
2. 在本目录执行：

```bash
bash push.sh https://github.com/你的用户名/diplay-ios.git
```

3. 打开仓库的 **Actions** → 左侧「Build iOS IPA」→ 右侧 **Run workflow** → 选 `main` → 绿色按钮
4. 等 3~8 分钟，进那次运行，页面底部 **Artifacts** 下载：
   - `DiPlay-ipa-1.5.1` ← 解压得到 `DiPlay-1.5.1-unsigned.ipa`
   - `build-log` ← 编译失败时下这个，完整 `error:` 行都在里面

未签名 ipa 用 **Sideloadly**（Windows / Mac 都能跑）或 AltStore 自签后装机。

> 为什么本地不能直接出 ipa：iOS 应用必须由 Apple 的 Xcode + iOS SDK 编译，而 Xcode 只跑在 macOS 上。Windows 上装 macOS 虚拟机需要 KVM（Windows 没有），Docker-OSX 同理，所以云端 macOS 是唯一低成本方案。

### 方式 B：本地 Mac

1. 需要 macOS + Xcode 14 或更高（iOS 16 部署目标）。
2. 双击 `DiPlay.xcodeproj`。
3. 选中 `DiPlay` target → Signing & Capabilities：
   - 勾选 **Automatically manage signing**
   - **Team** 选你自己的 Apple ID（免费账号即可，真机 7 天有效；付费账号 1 年）
   - Bundle Identifier 默认 `com.xiaoan.diplay.ios`，如果被占用就改一个
4. 手机用数据线连 Mac，选中设备后 ⌘R。

命令行出未签名 ipa（不需要证书）：

```bash
xcodebuild -project DiPlay.xcodeproj -scheme DiPlay \
  -configuration Release -sdk iphoneos -destination 'generic/platform=iOS' \
  -derivedDataPath build \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" build

mkdir -p Payload && cp -R build/Build/Products/Release-iphoneos/DiPlay.app Payload/
zip -qry DiPlay-1.5.1-unsigned.ipa Payload
```

> 免费开发者账号的真机有效期是 7 天，到期需要重新 ⌘R。

## 四、车机上要先做的事

iOS 无法用 USB 打开无线调试，**第一次必须借一台安卓手机或电脑**：

```bash
adb shell setprop service.adb.tcp.port 5555
adb shell "stop adbd; start adbd"
adb shell ip -f inet addr show wlan0     # 记下车机 IP
```

之后在 iOS App 里输入车机 IP 点连接。首次连接车机会弹出「允许调试」，点允许（勾选"一律允许"更好）。

长安定制车机的 shell 密码默认是 `adb36987`，已在 `AdbClient.shellPassword` 里内置。

## 五、已做的验证（在 Windows 上完成的等价性测试）

因为没有 Mac/Swift 工具链，逻辑层用 Python 逐行复现后与标准实现对照：

| 项目 | 方法 | 结果 |
|---|---|---|
| SHAKE256 移植 | 复现 Swift 的 Keccak，与 `hashlib.shake_256` 对比 4 组输入 × 3 种长度 | **PASS** |
| canonical JSON | 复现 Swift 序列化，与 `json.dumps(ensure_ascii=False, sort_keys=True, separators=(',',':'))` 对比真实清单 | **PASS** |
| 云端清单验签 | 用线上 `manifest.json`（51 条）+ 内置公钥做 Ed25519 验签 | **PASS** |
| 清单自洽 | 45 条内置清单逐条校验 `object == SHA256(name\|nonce)` | **PASS** |
| ADB 公钥编码 | 8 组随机 2048 位模数校验 `n0inv == -n⁻¹ mod 2³²`、`rr == 2^4096 mod n`、blob 524 字节回读 | **PASS** |
| AXML 解析 | 解析真实 APK，得到 `com.shihab.car.installer` / `1.4` / `16` | **PASS** |

> 说明：以上验证的是**算法逻辑**（Python 与 Swift 写的是同一套步骤）。Swift 语法层面无法在 Windows 编译，首次在 Xcode 打开时如果有零星报错，基本都是类型推断或 API 可用性问题，按提示改即可。

## 六、已知限制

1. **USB 直连不可用** —— 系统限制，无解。
2. **首次无线调试必须借安卓/电脑开启** —— `setprop` 需要 shell 权限。
3. **iOS 设备码与安卓不通用** —— 授权名单要按 iOS 设备码单独登记，发码工具需要支持。
4. **identifierForVendor 会变** —— 卸载所有同厂商 App 后设备码会变，需要重新授权。
5. **大包下载占双份磁盘** —— 加密包与解密包同时在沙盒里，168MB 的包需要约 340MB。安装完成后可手动清理 `Documents/DiPlay`。
6. **未做后台下载** —— App 切到后台下载会暂停。

## 七、后续可做

- APK 重签名 v3（当前 v1+v2，官方 apksigner 验签通过）
- 后台下载（`URLSession` background configuration）
- 商店应用图标（从 APK 提取并缓存，`tools/make_app_icons.py` 已有安卓侧产物）
- 多语言

## 八、CI 实测记录（2026-12-05，首次跑通）

云端环境：**macOS 15 runner + Xcode 26.6 + iPhoneOS 26.5 SDK + arm64**。

产物：`DiPlay-1.5.1-unsigned.ipa`，453 KB，可执行文件 1.8 MB（arm64 Mach-O）。

### 首次构建遇到并已修掉的三个坑

| 现象 | 原因 | 修法 |
|---|---|---|
| job 分配后 5 秒被 `cancelled`，`runner` 为空，零 step | **`macos-14` 标签已退役**，不是账号额度问题（同一账号 `ubuntu-latest` / `macos-15` / `macos-latest` 都正常） | `runs-on: macos-latest` |
| 编译全过（`BUILD SUCCEEDED`）但「打包 IPA」步骤 `exit 127`，报 `MARKETING_VERSION: command not found` | `Info.plist` 里 `CFBundleShortVersionString` 写的是 `$(MARKETING_VERSION)` 占位符，`PlistBuddy` 读到字面量，拼进 `run:` 后被 bash 当命令替换执行 | 版本号改从 `project.pbxproj` 里 sed 提取；同时用 `env:` 传值而非直接 `${{ }}` 插值，避免注入 |
| 打包步骤因 `unzip -l "$IPA" \| head -15` 失败 | GitHub Actions 的 bash 默认 `-eo pipefail`，`head` 提前关管道 → `unzip` 收到 SIGPIPE（141）→ 整步判失败 | 改用 `sed -n '1,15p'`（会读完输入，不产生 SIGPIPE） |

### 顺带确认的两件事

- **私有仓库可以用 macOS runner**。改成 public 再改回 private 各跑一次，都能成功；之前的失败与仓库可见性无关。
- **产物下载会 302 到 Azure Blob**，重定向后的请求若仍带 `Authorization` 头会被拒（`401 InvalidAuthenticationInfo`）。`ci_build.py` 里用自定义 `HTTPRedirectHandler` 在重定向时剥掉该头。

### 重新出包

改完代码后，在 `工具箱/` 目录执行：

```bash
export GITHUB_TOKEN=<你的 token>
python ci_build.py --repo diplay-ios
```

脚本会推送 → 触发 → 轮询 → 把 ipa 下载到 `工具箱/输出/`。仓库私有，token 只需 `repo` + `workflow` 两个 scope。

---

## 九、1.5.3 变更（对齐安卓端 vc20）

| 改动 | 说明 |
|---|---|
| 版本号 | 1.5.1 (1) → **1.5.3 (20)**，与安卓端 versionName/versionCode 一致 |
| 检查更新 | 新增 `Core/AppUpdate.swift`：拉 `app_update.json` → Ed25519 验签 → 字段校验 → 版本比对；「我的」页可点，内容弹窗按 `【】` 自动加粗（与安卓 `openNoteSheet` 同规则） |
| 备份策略 | `Documents/DiPlay` 标记 `isExcludedFromBackup`，对应安卓 `allowBackup=false` |
| 未移植 | 安卓 1.5.3 的 R8 混淆 / `Integrity` 证书指纹自校验 / USB 插入稳定性优化 —— 前两项是 JVM 或需固定签名证书（iOS 版走 Sideloadly 自签，指纹必然不同），第三项 iOS 无 USB 通道 |

## 九·二、平台补齐到 5 个（2026-12-08）

此前 `Platforms.swift` 只写了 3 个平台（wt / fy / cs75p），选 **unit** 或 **55p** 的车机在商店页会一个应用都拿不到。现按手机版工具箱 `Platform.java` 补齐：

| id | 名称 | 云端包前缀 | 证书序列号 |
|---|---|---|---|
| wt | 梧桐 | `wt-` | `ddb66eefd98476f3` |
| fy | 飞鱼 | `fy-` | `d42599c0446bdafc` |
| cs75p | 一代CS75P | `cs75p-` | `91ee0710f45b5e2e` |
| unit | UNI-T基础款 | `unit-` | `adf2a6e17d73b1e4` |
| 55p | CS55PLUS蓝鲸版 | `55p-` | `9eb35d3cdd129f1c` |

- 线上清单实测 **105 个包 = 5 平台 × 21 应用**；内置兜底 `cloud_manifest.json` 原来只有 51 条（3×17），已同步为线上全量。
- 平台选择器从 `Picker(.segmented)` 改成可横向滚动的胶囊按钮：5 个中文名（梧桐 / CS55PLUS蓝鲸版）在分段控件里必然挤成省略号。
- 序列号参与实际流程：安装前重签名时，证书序列号会改成所选平台的序列号（见九·四）。

## 九·三、ad-hoc 平台签名（2026-12-08）

流水线现在会真的签一次：`codesign --force --sign - --timestamp=none`，即 **ad-hoc 签名**。

- 它不需要证书，但产物是完整合法的 iOS 签名：`Signature=adhoc`、`_CodeSignature/CodeResources` 齐全，`codesign --verify --deep --strict` 通过。
- 与「有证书签名」的差别只剩**身份**：没有 Apple 签发的信任链，也没有 provisioning profile 授权设备，所以 `installd` 会拒装。
- 能装的环境：TrollStore、越狱设备；普通设备仍需 Sideloadly / AltStore 用你自己的 Apple ID 重签（免费账号 7 天）。
- 打包用 `ditto -c -k --sequesterRsrc --keepParent`（保留权限位与符号链接），压缩后还会解包复验一次签名，避免「签名只留在构建目录、没进 ipa」。

**为什么 ipa 不能自签、APK 能重签**：APK 是自签名模型，`keytool` 随手生成密钥即可，安装端不校验证书链；iOS 是 Apple 中心签发模型，签名身份必须是 Apple 证书，能自签的只有 ad-hoc 这个"无名"档位。

## 九·四、iOS 端 APK 重签名（2026-12-08 已实现）

**结论先行：这件事 iOS 能做，之前 README 写「做不了」是错的。**

能力与安卓版 `ApkSignHelper` 完全一致：选一个本地 APK → 用**当场随机生成的 RSA 2048 密钥**重签 → 证书序列号写成所选平台的序列号 → 推送车机安装。密钥只活在内存里，签完即释放，和安卓版一样不落盘。

| 环节 | 实现 |
|---|---|
| DER / ASN.1 | `Core/ApkSignDer.swift` 自写编码器（无第三方库） |
| 自签 X.509 | 同文件，DN 与有效期沿用安卓版（`C=CN,ST=Beijing,L=HaiDian,O=WTCL,OU=Android,CN=Android`，10000 天） |
| PKCS#7 detached | 同文件，作为 v1 的 `META-INF/CERT.RSA` |
| ZIP 重写 | `Core/ApkSignZip.swift` 手写 local header/中央目录/EOCD，CRC32 自算，raw deflate 走 `Compression` 框架 |
| JAR 签名（v1） | `Core/ApkSigner.swift`：`MANIFEST.MF` 逐条 SHA-256 + `CERT.SF` |
| APK Signing Block（v2） | 同文件：1MB 分块摘要 + RSA 签名 + 块插入 |

**验证方式（不靠猜）**：`simulator.yml` 里把 707 字节的最小样本塞进 App 沙盒，用 `--selftest-sign` 启动让 App 真的签一遍，取出产物后用**官方 apksigner** 判定：

```
Verifies
Verified using v1 scheme (JAR signing): true
Verified using v2 scheme (APK Signature Scheme v2): true
Serial number: adf2a6e17d73b1e4
Valid from: 2026-12-07 until: 2054-04-25
```
耗时 0.13 秒。样本见 `testdata/sample.apk`（aapt2 现造，707 字节）。

**五个必须踩对的细节**（都是跟 apksigner 逐字段比出来的，记下来免得重蹈）：

1. `CERT.SF` 必须**逐条写 `Name:` 段**，只写整清单摘要时 apksig 判定所有条目「未签名」；而条目名**不能从 MANIFEST 文本回读**——长路径会按 72 字节折行，回读拿到截断的名字。
2. v2 摘要：entries / CD / EOCD **三段各自**按 1MB 分块，但最终只做**一次** `0x5a` 收尾，块数按三段合计；不是每段算完再拼哈希。
3. EOCD 里有两个**不同**的 CD 偏移：写进文件的是真实 CD 位置（签名块之后），参与摘要的是签名块起点（签名块之前）。
4. `resources.arsc` 必须 STORED 且 4 字节对齐，否则整包被拒（报 `resources.arsc entry not signed`）。
5. 证书 `notAfter` 跨过 2050 年必须用 **GeneralizedTime**；用 UTCTime 时 "54" 被解析成 1954，证书等于已过期。

**没做 / 边界**：
- 未实现 **v3**（主要服务于密钥轮换，安装不依赖；`targetSdk 34` 只要求 v2）。
- 未做「自定义序列号」输入框，自定义平台仍在 PC 端 `三平台签名.py` 处理。
- 大包（几十 MB）是整包读进内存再签，iPhone 上内存峰值约 2 倍包体；后续可改流式。

## 附录：为什么当时以为 iOS 做不了 APK 重签名

> 这一节保留为「难点清单」，但结论已被上一节推翻 —— 平台限制其实不存在，难的是每个环节都得自己造。

APK 重签名的完整链路有五步，iOS 上前四步没有任何现成库可用：

**1. 改包内容 → 重写 ZIP**
必须在**保持条目顺序、压缩方法、CRC**的前提下替换 `classes*.dex` / `resources.arsc`。iOS 的 `Foundation` 只有只读的 `Archive`（`unzip` 能力），没有可控的 ZIP 写入 API；要自己做就得手写 deflate + 中央目录，且必须保证：
- `resources.arsc` 必须 **STORED（不压缩）**
- 所有 STORED 条目按 **4 字节对齐**
- `.so` 用 `zipalign -p 4` 时按 **4096 页对齐**（否则 Android 11+ 加载失败）
`zipalign` 是 aapt 里的 C++ 工具，iOS 没有等价物。

**2. v1 签名（JAR Signing）**
要生成 `META-INF/MANIFEST.MF`、`CERT.SF`、`CERT.RSA`：对每个条目算 SHA-256 摘要，再对 `MANIFEST.MF` 整体摘要做 **SHA-256 with RSA（PKCS#1 v1.5）**。这一步 iOS 技术上可行（`SecKey` 支持该算法），但前置的第 1 步已经卡死。

**3. v2/v3 签名（APK Signing Block）**
在 ZIP 中央目录前插入一个**自定义二进制块**，结构是：
```
size(8) | ID-Value 序列 | size(8) | magic "APK Sig Block 42"
```
其中 v2 块 ID = `0x7109871a`，v3 块 ID = `0xf05368c0`。内容包含整个 APK 的**分块 SHA-256（每块 1MB，3 个前缀摘要）**、签名算法 ID、公钥、以及用私钥对「摘要 + 证书」做的 RSA 签名。这个格式在 `apksig` 库里是几百行严格的二进制拼装，纯 Swift 重写等于重造一遍 `apksig`。

**4. 私钥管理**
重签名需要**长期固定的 RSA 私钥**（换一次证书所有已装应用就得重装）。安卓版把私钥放在 PC 端 `diplay-apk/`，由 `三平台签名.py` 调用 `apksigner` 完成；iOS 沙盒里要导入 p12、存 Keychain、还要保证用户换手机时不丢——这条路本身就是个产品问题。

**5. 最关键：重签名解决不了真正的问题**
真正让商店应用装不上车机的，不是"签名不一致"，而是**长安系统的白名单校验**（`com.vecentek.security2.WhiteListHelper.checkWhiteList`）。1.9.24 起安卓版走的是 **Hook 白名单 + 车机卸载服务**，而不是靠重签名绕过。也就是说：即使 iOS 上把重签名做出来了，在梧桐/飞鱼这些车型上仍然装不上。

**iOS 上的正确做法**：需要重签名的包在 PC 端用 `工具箱/diplay-apk/三平台签名.py` 或 `预装卸载.exe` 处理，iOS 版只负责推送与安装已经处理好的包。


## 十、1.5.3 出包踩的两个坑（2026-12-08）

| 现象 | 根因 | 修法 |
|---|---|---|
| job 排队 15 分钟后 `cancelled`，`runner` 为空，一个 step 都没跑 | `runs-on: macos-latest` 这个别名当时解析不到可用机器；同一时刻 `macos-15` 的对照 job 秒接 | **固定写 `macos-15`**，不要用 `macos-latest` |
| 构建与打包都 success，只有「上传 IPA」失败：`Contains the following character: Carriage return \r` | `project.pbxproj` 存成 CRLF，`sed` 提取 `MARKETING_VERSION` 时把行尾 `\r` 一起带进文件名 | 版本号清洗用 `tr -d '[:space:]'`（不是 `tr -d ' '`）；pbxproj 统一转 LF |

排查顺序记一下：**看到 queued 很久 → 先用一个 `macos-15` 探针 job 对照**，能立刻区分「账号额度」和「标签别名」。看到「构建成功但某步失败」→ 先看该步日志里的 `##[error]`，不要怀疑代码。

另外本机 `git push` 走 https 会偶发 `CONNECT tunnel failed, response 502`（代理拦截），已加 `ci_push_api.py`：用 Git Data API 建 blob → tree → commit → 更新 ref，绕开 git 传输层。

## 十一、1.5.4 变更（对齐安卓端 vc23，2026-12-09）

安卓端 1.5.4（versionCode 23）的改动，用 dex 字符串池差集对比 `v1.5.3-加固.apk` 与 `v1.5.4-licensefix.apk` 得到（`tools/diff_apk_strings.py`），iOS 版按同样口径对齐：

| 改动 | 安卓 1.5.4 | iOS 1.5.4 |
|---|---|---|
| 版本号 | 1.5.4 (23) | **1.5.4 (23)**（`MARKETING_VERSION` / `CURRENT_PROJECT_VERSION`） |
| 商店清单 | `d12.example.invalid/diplay/apk/manifest.json` | 同（`RemoteManifest.defaultURL`） |
| 工具箱更新清单 | `d12.example.invalid/diplay/toolbox/app_update.json?t=` | 同（`AppUpdate.manifestURL`） |
| 授权名单 | 仍是 OSS `.../licenses.json?t=` | **保持 OSS 单源**，只加 `?t=` |
| 安装包下载地址 | 运行时拼 `?v=<对象名前8位>` | 同（`URLTools.appendVersion`） |
| USB 盲试 / 请求授权 / 多候选接口 | 新增 | 不适用（iOS 无 USB 通道） |
| 车机多 IP 逐一尝试 | 新增 | 扫描侧对齐（见下） |

### 切 R2 必须同时做的三件事

Cloudflare 对 R2 自定义域名的边缘缓存有两个坑，**少做任何一件都会拿到脏数据**（实测见 `tools/check_cloud_signatures.py`）：

| 地址 | 不带 `?t=` | 带 `?t=` |
|---|---|---|
| R2 商店清单 | **HTTP 404** | 200，105 项，验签 PASS |
| R2 工具箱更新清单 | **version_code 22（旧版）** | version_code 23，验签 PASS |
| OSS 两份 | 正常 | 正常 |

1. **清单 / 名单 URL 加 `t=<毫秒>`**（`URLTools.bustCache`）：既绕开「对象尚不存在」的 404 负缓存（缓存 24 小时、只影响 GET），也绕开更新前的旧响应缓存。
2. **下载地址加 `v=<对象名前8位>`**（`URLTools.appendVersion`）：对象名即内容哈希，换包自动换参数，同一对象仍复用缓存。已有 `v=` 先剥掉，保证幂等。
3. **授权名单不切 R2**：发码工具（DiPlayKeyGen / cloud_manager）只写 OSS，单源闭环；名单又是小文件，没必要双写。

### 无线发现对齐安卓

`WifiDiscovery` 重写，与安卓端 `WifiDiscovery.java` 同口径：

- **本机全部局域网 IPv4**：iOS 上 Wi-Fi 是 `en0`、个人热点是 `ap1`、对等网络是 `bridge100`；手机同时开 Wi-Fi 和热点时只取一个地址会漏掉另一个网段上的车机。
- **多端口**：5555 / 5554 / 5556 / 5557 / 5037。先扫 5555（绝大多数车机用它），扫不到再试其余端口，避免每次都跑满 5 个端口拖慢等待。
- **兜底网段**：本机地址取不到时，改扫 192.168.43 / 192.168.42 / 172.20.10 / 192.168.137（安卓热点、iPhone 热点、Windows 热点）。

### 顺带修的文案

授权页原来写死「永久授权 20 元」，与官网 30（商店 APP）/ 15（云端 APP）两档都对不上。现按用户 2026-12-13 要求改为「**永久授权 10 元**」，购买仍走上方「获取授权」跳官方页面。

首页安装区的重签名说明文字全部删掉，只保留功能：开关「安装前重签名」+ 平台下拉（对应安卓版的序列号选择），不再解释 RSA/序列号/丢弃密钥等实现细节，也**不再显示平台序列号**。「iOS 版与安卓版的差别」里过时的「不提供 APK 重签名功能」一条也删掉。

### 2026-12-13：Tab 重构（云端 / 商店）与授权门禁

用户要求把两个 Tab 的语义调正：

| 改动前 | 改动后 | 授权 |
|---|---|---|
| 商店（105/115 项云端清单全列） | **云端 APP**：`cloudFiles` = 当前平台条目里排除 `com.diplay.store` | 需要授权 |
| 应用（车机已装应用管理） | **商店**：只放 `{平台}-DiPlayStore.apk`，一键安装 | 不需要 |

实现要点：

- `ManifestFile` 新增 `title` / `category` / `summary`（取清单 `display` 块，与安卓端 `app_meta` 同源），`displayName` 优先用它，列表才显示「百度 CarLife」而不是「CarLife」。
- 新增 `ManifestFile.isStorePackage`：**包名 `com.diplay.store` 是权威判据**，文件名含 `diplaystore` 兜底；`storePackageName` 常量供 UI 判断已装。
- `AppState` 新增 `cloudFiles` / `storeFile` / `isLicensed` / `selectedTab` / `goActivate()`；`installCloudFile(_:requireLicense:)` 默认需要授权，未授权直接拦下并 toast，商店页走 `installStore()`（`requireLicense: false`）。
- 未授权时云端页列表按钮文案变「需授权」并整行提示，顶部黄色条带「去激活」直接跳「我的」Tab。
- 车机应用管理不再占 Tab，改为「连接」页已连接时的 `车机应用管理` 按钮，以 sheet 弹出 `AppsView(showsCloseButton: true)`。
- `Theme.swift` 抽出 `PlatformChips` / `PlatformCard`，云端与商店两页共用，避免第三份平台选择器代码。
- 内置兜底清单同步到线上现状 **115 项（5 平台 × 23）**。

模拟器实测（未登录授权状态）：云端页 `可安装应用 22 个`、每行按钮「需授权」；商店页 `DiPlay 商店 v2.0.27 22.9 MB com.diplay.store`、按钮「先连接车机」、说明写明不需要授权。

### 2026-12-13 现场 BUG 修复（真机 iOS 18 + 飞鱼车机）

**① 点「选择 APK 文件」选不中任何文件**（用户实机录屏：文件选择器打开、能看见 APK，点下去选择器不返回，App 也没反应）

两个原因叠加：

1. App 没声明 `CFBundleDocumentTypes`。SwiftUI 的 `.fileImporter` 走 in-place 打开路径，系统文档系统没有「本 App 能处理这种文件」的映射，选中文件后流程走不下去，选择器就一直停在那儿。
2. `.fileImporter` 与 `.sheet` 挂在同一个视图上，SwiftUI 的呈现上下文互相抢占，选取器弹得出、结果回不来。

改法：

- 自建 `UI/DocumentPicker.swift`：UIKit `UIDocumentPickerViewController(forOpeningContentTypes: [.data], asCopy: true)`，用空 `UIViewController` 做锚点 present。**拷贝模式**下系统把文件复制进沙盒，拿到的 URL 直接可读，不再依赖 security-scoped URL；`.fileImporter` 没法指定 `asCopy`，这是换掉它的主要原因。
- `AppState` 加 `AppSheet` 枚举 + `sheet` 状态，**全 App 只有一个 `.sheet(item:)` 呈现点**（RootView），导入与车机应用管理都从这里弹。
- `Info.plist` 补 `CFBundleDocumentTypes`（`LSItemContentTypes: public.data`，role Viewer）。
- 兜底：新增「**App 目录里的安装包**」卡片。App 已开 `UIFileSharingEnabled`，用户在「文件」App 里把 APK 放进 `DiPlay工具箱` 文件夹，首页就能直接看到并安装，**完全不依赖系统文件选择器**。

**② 明明装上了，却提示「安装失败，请查看日志」**（日志里是 `avc: denied { read } ... tcontext=u:object_r:sdcardfs:s0 ... permissive=1`）

`pm install` 的回显不可靠：这台车机 SELinux 是 permissive，`avc denied` 只是审计记录不是拦截，而且它被塞进了 shell 输出里，把真正的结果行冲掉了。原来的判定「输出含 Success / Failure / Error」就误判成失败。

改法（`AdbClient.installApk`）：

- 过滤 `avc:` / `audit:` / `permissive=` 审计行后再判成败，并在日志里注明那是审计记录。
- **以车机上的实际包为准**：没有回显 Success 时用 `pm list packages` + `pm path` 复查，最多 3 次、间隔 1.5s（包注册有延迟）。查到就算成功。
- 推包路径改为**优先 `/data/local/tmp`**（adb install 的标准路径，enforcing 模式的车机也允许 system_server 读），明确失败才退回 `/storage/emulated/0`。这条同时修掉「enforcing 车机上因为 sdcardfs 权限装不上」的隐患。
- 两个路径的远端文件都会在结束后删除。

**③ 二轮：改完 ② 又翻车**（真机飞鱼车机，日志 `Error: Unable to open file: /data/local/tmp/fy-DiPlayStore.apk`）

- 这台飞鱼的定制策略**不允许 system_server 读 `/data/local/tmp`**，而且旧代码把 `Error` 不算「明确失败」，所以没触发路径回退，直接停在第一个路径上。
- 照安卓版 `AdbManager.installApk` 的口径重排：**主路径回到 `/storage/emulated/0`**（安卓版一直只用这个路径，实测多台车机可行），`/data/local/tmp` 作为兜底；**`Error` 与 `Failure` / `INSTALL_FAILED` 同等对待**，一律换路径重试。
- 顺带修掉文件名带空格：用户从 QQ 下载的包名是 ` yl.apk`（前导空格），推过去变成 `/data/local/tmp/ yl-fy.apk`，车机 shell 直接跑不通。现在**远端文件名统一走 `safeRemoteName()`**（只留字母数字下划线连字符，其余替换），日志同时打印本地名与远端路径；沙盒里的文件名与重签名输出名也去首尾空格。

### ④ 三轮：两个路径都读不了**（还是这台飞鱼）

完整日志显示 pm 的标准报错是 `Unable to open file: <path>. Consider using a file under /data/local/tmp/` —— 也就是说 **system_server 连 `/storage/emulated/0` 也读不了**：这台车的 SELinux 策略把我们能写的目录全禁了，而 pm 恰恰只肯读 `/data/local/tmp`。两个路径撞成死结。

根治办法：**stdin 直传安装**。

```
pm install -r -d -t -S <APK 字节数>
```

APK 内容直接写进 shell 流的 stdin，**不在车机文件系统落地**，system_server 从管道里读，彻底绕开「读不了文件」这一类限制（`installApkViaStdin`）。实现要点：

- ADB 的 shell 流用 WRTE 分块发送，每块等 OKAY；写完后读输出判定。
- 定制 adbd 会把 stdin 第一行当密码消费掉，标准 adbd 不会（那行会被 pm 当成 APK 数据）。两种都试，用「车机上到底装没装上」判定：`带密码行` → `不带密码行`。
- 同步部分放在后台队列（`runBlocking`），不阻塞主线程。
- 路径方式仍保留为兜底。

### ⑤ 五轮：真凶是「sync 落盘的文件 system_server 读不了」

日志里的 `Can't open file` **不是 SELinux 拒绝**，而是文件根本打不开。查车机商店源码（`DiPlayStore-src-v1.1.0-unhookdemo/src/com/diplay/store/AdbClient.java:773` `pushViaShell`）拿到了确凿结论（该仓库 12-12 v77/v78 真机实证）：

> sync push 写出的文件，**adbd 以 root 身份落盘**，而这台定制 adbd 的 umask 把 mode 削成 root 独占，system_server（uid 1000）打开必然失败。实测 SELinux=Permissive、目录 777、shell 自写自读都正常，**唯独 sync 写的文件读不了**。

所以问题不在路径、不在权限策略，而在我们**用 sync 协议推的文件这台车机读不了**。车机商店早就为此改成「shell 自己写文件」，iOS 版照搬：

- **raw shell 流 + `cat > 目标文件`**：开 `shell,raw:cat > <path>`，把 APK 字节喂进这条流的 stdin。写文件的进程是 shell 自己（uid=2000）→ 文件属主 shell、权限正常 → system_server 读得到。
- **必须用 `shell,raw:`**：普通 shell 流带 PTY，行缓冲会按行切分并改写字节，APK 会被写坏（`pm install -S` 的 stdin 直传同理，之前用普通 `shell:` 是错的）。
- **必须先送 shell 密码**：这台定制 adbd 建 shell 会话时会把 stdin 第一行读走当密码校验；密码是纯 ASCII 一行，落在 `cat` 启动之前，不会混进文件内容。不送 → shell 根本没起来 → 文件是空的。
- **必须关流**（A_CLSE）：adbd 收到 A_CLSE 才给 stdin 发 EOF，`cat` 退出、文件才落盘完整。
- **关流后必须重连**：这台 adbd 常在流关闭后把整条 TCP 丢掉，复用半死连接发回读命令会「连接已断开」→ 拿不到校验结果。
- 回读 `wc -c < <path>` **精确校验字节数**，不符重写（最多 3 次）。

推送顺序现在是：**stdin 直传（raw）→ shell 自写文件（raw + cat）→ sync 协议**（前两条都失败才用 sync）。

顺带把「我的 → 运行日志」加上**一键复制**按钮（排查时直接粘贴全文，比截图高效）；同时把 AboutView 的三个 `.sheet` 合并成一个入口（同一视图挂多个 sheet 会互相抢呈现上下文，只留最后一个能弹 —— 和之前「选文件选不了」是同一类问题）。

### ⑥ 七轮：完整日志暴露的两个真 bug（12-14）

用户给了完整日志（`车机空间 /data 9GB 可用` → 排除空间问题）：

```
11:54:17  推送安装包：酷我音乐HD_9.0.3.0-wt.apk → /data/local/tmp/____HD_9_0_3_0-wt.apk
11:55:17  写入 ... 字节数不符：期望 80066877，实得 8587264      ← 写了 60 秒只有 8.5MB
11:56:06  写入 ... 失败（实得 8650752 / 期望 80066877）：cat: -: I/O error
11:57:00  读取负载失败（1919954543 字节）                       ← 长度值是 APK 内容片段
```

**Bug 1：`syncWrite` 把「流被 adbd 掐断」当成「这块写成功了」**

```swift
let acked = stream.ackCount >= target || stream.closed   // ← 元凶
```

adbd 在传到 8.5MB 时掐了流，`stream.closed` 变 true，这个判断却认为"写成功了"，于是把**剩下 71MB 继续往死流里灌** —— 白等 60 秒，车机上的文件只有开头一小截。已改为：`closed` 直接抛错，并在错误信息里带上"已发送 X / Y 字节"，下次能一眼看出断在哪。

**Bug 2：写块用了 256KB**

`maxData` 协商出来是 256KB，我们按它分块；安卓版车机商店固定用 **64KB**（`min(64KB, maxData-64)`）。大块 WRTE 这台定制 adbd 扛不住。已改为固定 64KB。

**Bug 3：sync 协议推送会直接搞崩连接**

日志里的 `读取负载失败（1919954543 字节）`（1919954543 = 0x72746E6F = "rtno"，是 APK 内容片段）说明**读线程把 APK 字节当成了 ADB 消息头**。原因：读线程一律按 ADB 消息（24 字节头）解析，而 **sync 协议的响应是 8 字节头的 SYNC 包** → 必然错位 → 连接崩。已把 sync 推送这条路径彻底停用（`push()` 标注不可用），推文件只走 shell 自写。

另外新增**内容级校验**：写完在车机上跑 `md5sum`，和本地流式算的 md5 比对。raw 模式若没生效（这台定制 adbd 可能退回 PTY），二进制会被行处理改写 —— 大小对得上、内容却是坏的，只有 md5 才看得出来。

### ⑦ 八轮：真根因 —— 心跳把流关了（12-14 下午）

用户又给完整日志，小包（4MB）也装不上了，而且**连第一块 64KB 都没发出去**：

```
13:57:52  ADB 已连接
13:58:00  shell 写入异常：车机中断了数据流（已发送 0 / 65536 字节）
13:58:08  shell 写入异常：车机中断了数据流（已发送 0 / 65536 字节）
13:58:17  shell 写入异常：车机中断了数据流（已发送 0 / 65536 字节）
13:58:25  ... 13:58:34 ... 13:58:44      ← 间隔精确 8 秒
```

**间隔精确等于心跳周期（`heartbeatInterval = 8`）**，这就是铁证。

**根因**：我们的心跳每 8 秒给车机发一个 `A_CNXN`（标准 adb 的保活做法）。**这台定制 adbd 收到 host 的 CNXN 会把当前 shell 流直接关掉**。于是：

- 传大包（写超过 8 秒）→ 中途必被自己的心跳打断；
- 之前那版把「流被关」误判成「写入成功」，把剩下的几十 MB 继续往死流里灌 → 白等一分钟、车机文件只剩开头一小截；
- 这一版修好误判后，就变成「第一块都没发出去就断」（reconnect 后正好撞上心跳窗口）。

**修法**：有 shell 活动（写文件 / 执行命令 / 等输出）时**暂停心跳**，结束后自动恢复。用 `busyCount` 计数器实现（`beginBusy()` / `endBusy()` / `isBusyForHeartbeat`），`shellBlocking()` 与 `pushViaShell()` 的传输段都包上。

这一条同时解释了前面几个怪现象：stdin 直传 2~3 秒就空输出、`pm install` 偶尔不回显 Success，都是心跳在关流。

### 安装通道对照（排查用）

| 通道 | 命令 | 状态 |
|---|---|---|
| ~~stdin 直传~~ | `pm install -r -d -t -S <字节数>` | **停用**：adbd 的 shell 流扛不住 APK 数据，1.8MB 与 84MB 都是 2~3 秒断流 |
| ~~sync 协议推送~~ | `sync:` + SYNC_SEND | **停用**：sync 响应格式与 ADB 消息不同，读线程解析必然错位、连接崩 |
| **落盘 + `/data/local/tmp`（首选）** | `cat > /data/local/tmp/<名>.apk` → `pm install -r -d -t <路径>` | 当前唯一路径。真实文件系统、无 FUSE 缓存，大文件不会被 writeback 坑 |
| 落盘 + `/storage/emulated/0` | 同上，换路径 | FUSE（sdcardfs），小包实测可装；大文件要等 writeback |

落盘一律用 **raw shell 流 + `cat >`**（`pushViaShell`）：sync 落盘的文件属主 root、mode 被削成独占，system_server 打开必然 `Can't open file`；shell 自己写的文件属主 shell、权限正常。

写完文件的三道保险：①`wc -c` 精确校验字节数（不符重写，最多 3 次）②`md5sum` 与本地 md5 比对内容 ③`sync <文件>` 刷盘 + 等 0.8 秒。另外 `pm install` 若报 `Can't open file`，等 4 秒再试一次（FUSE writeback 有延迟）；写前会打一次 `df`，`cat` 的 stderr 单独收进 `.err` 文件。

### 各次构建包含什么（对着装机时间查）

| 出包时间 | 包含 | 对应日志特征 |
|---|---|---|
| 18:22 | 选文件修复（UIKit 选取器 + 单一 sheet 入口） | 首页「选择 APK 文件」能弹出选取器 |
| 18:45 | 路径回退 + `safeRemoteName` + `Error` 计入明确失败 | 「推送安装包：xxx → /storage/emulated/0/xxx.apk」 |
| 19:33 | stdin 直传（**实测无效**：adbd 2~3 秒就断流） | 「用 stdin 直传安装」 |
| 20:40 | raw shell 流 + `cat >` 自写文件 + 关流重连 + 字节数校验 | 「写入 xxx 字节数不符」 |
| 22:20 | 停用 stdin；落盘改 `/data/local/tmp` 优先；写后 sync + 延迟重试 | 「车机空间：」 |
| 12-14 12:30 | 修 syncWrite 断流误判；块大小 64KB；停用 sync 推送；加 md5 内容校验 | 「内容校验通过（md5 …）」 |
| **12-14 14:30（当前）** | **★ 暂停心跳（有 shell 活动时不发 CNXN）—— 这才是断流的真根因** | 「已发送 N MB / M MB」进度行 |
