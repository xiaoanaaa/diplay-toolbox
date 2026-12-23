package com.shihab.car.installer;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.database.Cursor;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.OpenableColumns;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.StyleSpan;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.FileProvider;

import com.google.android.material.bottomsheet.BottomSheetDialog;
import com.google.android.material.button.MaterialButton;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.TimeZone;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;

/**
 * DiPlay工具箱手机版：通用车机 APK 直装工具箱。
 *
 * 板块与交互沿用 v8 交互原型：
 *  直装 / 签名 / 云端 / 应用 / 终端 / 日志 / 教程 / 关于，
 *  顶部汉堡菜单切换板块，底部常驻版本与制作人。
 */
public class MainActivity extends AppCompatActivity {

    private static final int REQ_PICK_APK = 101;

    /** DiPlayStore 应用商店包名 */
    private static final String STORE_PKG = "com.diplay.store";
    private static final String PREF = "car_installer";
    private static final String KEY_DISCLAIMER_ACK = "disclaimer_ack";

    /**
     * 云端模块：清单文件后缀、显示名、包名。
     *
     * 这里只负责「显示名」和「排序」；清单里出现的其它条目也会自动列出来，
     * 名称取文件名，包名与版本取自云端清单，所以云端加新应用不用改 App。
     */
    private static final String[][] MODULES = {
            {"DiPlay-jyj", "DiPlay 九月季", "com.shihab.diplay.hudtest"},
            {"DiPlay-fxb", "DiPlay 发行版", "com.shihab.diplay"},
            {"CarUp", "CarUp", "com.carup.car"},
            {"carlink", "Carlink 互联", "com.wt.phonelink"},
            {"carlink飞屏版", "Carlink 飞屏版", "com.syncore.carlink"},
            {"ICCOACarlink", "ICCOA Carlink", "com.ucarhu.demo"},
            {"OpenHC", "OpenHC 互联", "io.github.gcbond.openhc"},
            {"Auto", "Auto 导航（高德）", "com.autonavi.amapauto"},
            {"BaiduMap", "百度地图车机版", "com.baidu.naviauto"},
            {"qsmusic", "QSMusic 汽水音乐", "com.luna.music.car"},
            {"qqmusiccar", "QQ音乐车机版", "com.tencent.qqmusiccar"},
            {"酷我音乐", "酷我音乐", "cn.kuwo.kwmusiccazz"},
            {"xbq", "悬浮球", "com.shere.assistivetouch"},
            {"氢桌面", "氢桌面", "com.mcar.auto"},
            {"卸载Hook", "卸载Hook", "com.changan.uninstallhook"},
            {"自启动软件", "自启动软件", "de.defim.apk.autostarter"},
    };

    /** 导航菜单：板块名、图标、页面 */
    private static final String[][] NAV_ITEMS = {
            {"直装", "ic_download", "home"},
            {"签名", "ic_shield_check", "sign"},
            {"终端", "ic_terminal", "terminal"},
            {"日志", "ic_doc", "log"},
            {"教程", "ic_doc", "guide"},
            {"关于", "ic_info", "about"},
    };

    /** 无线ADB 的逐级下发指令，与工程 AdbManager.enableWifiAdb 一致 */
    private static final String[][] WIFI_ADB_COMMANDS = {
            {"ip route get 1.1.1.1 / ip addr / ifconfig", "# 采集车机所有网卡 IP，默认出口优先"},
            {"tcpip:5555", "# 路径一：adb 协议直接切无线，不看回执，用 CNXN 握手验证"},
            {"setprop service.adb.tcp.port 5555 + ctl.restart adbd", "# 路径二：shell 设置端口并一次性重启 adbd"},
            {"settings put secure adb_wireless_enabled 1", "# 路径三：Android 11+ 无线调试开关后重试"},
            {"setprop persist.adb.tcp.port 5555", "# 路径四：有 root/su 时写持久属性；再试备用端口 5556/5554/5577"},
    };

    private static final String[][] GUIDE_STEPS = {
            {"连接车机", "用双公头数据线+OTG转接头把车机连到手机，插上后会自动连接；也可以在「设备列表」里点选车机。一直认不出来时，点「设备列表 → USB 检测」看手机有没有检测到设备。（双公头数据线+OTG转接头可以去智能化小安橱窗购买，感谢支持！）"},
            {"无线连接", "不想插线时用：让车机与手机处在同一网络（车机连手机热点、手机连车机热点、两者连同一个 WiFi 都可以）。"
                    + "先在直装页点「开启无线ADB」打开车机无线调试，再点「手动连接」，搜索到车机或直接填它的 IP，之后全程无线安装。"},
            {"装本地 APK", "「选择 APK」后点「安装到车机」，工具先校验车机 shell 权限，再推送安装。"},
            {"按平台重签", "签名页选平台完成签名后，点「安装到车机」可直接装上，无需再回直装页。"},
            {"排查问题", "终端页执行命令，日志页可一键分享诊断日志；连不上车机时用「设备列表 → USB 检测」。"},
            {"收尾", "安装完成后一定要关闭 ADB 或者切换 U 盘模式。"},
    };

    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    /** 局域网扫描单独一个线程，不占用 ADB 任务队列 */
    private final ExecutorService scanner = Executors.newSingleThreadExecutor();
    private final List<LogItem> logs = Collections.synchronizedList(new ArrayList<LogItem>());
    private final java.util.Set<String> installedPkgs = new java.util.HashSet<>();

    private AdbManager adbManager;
    private AdbTerminal terminal;

    // 页面
    private View[] pageViews;
    private LinearLayout navMenu;
    private View navScrim;
    private LinearLayout navMenuList;
    private View[] navItemViews;
    private String currentPage = "home";

    // 连接条
    private View connLed;
    private TextView connText;
    private TextView connAction;
    private TextView tvDeviceState;

    // 直装
    private View apkDetail;
    private TextView tvApkName;
    private TextView tvApkMeta;
    private TextView btnGotoSign;
    private TextView tvShellPwd;
    private TextView tvSignShellPwd;
    private MaterialButton btnPickApk;
    private MaterialButton btnInstallApk;
    private TextView depInstall;
    private View shellBox;
    private View apkProgress;
    private ProgressBar apkProgressBar;
    private TextView tvApkProgressText;
    private MaterialButton btnLaunchApk;
    private View apkLaunchBox;
    private TextView tvApkLaunchCmd;
    private TextView tvApkLaunchOut;

    // 云端
    private TextView cloudLockChip;
    private TextView cloudLockText;
    private View btnUnlock;
    private Spinner spinnerCloudPlatform;
    private TextView depCloud;
    private TextView tvCloudMeta;
    private LinearLayout cloudAppList;

    // 商店
    private Spinner spinnerStorePlatform;
    private TextView tvStoreInfo;
    private MaterialButton btnStoreInstall;
    private TextView depStore;
    private View storeProgress;
    private ProgressBar storeProgressBar;
    private TextView tvStoreProgressText;
    private EditText etStoreSerial;
    private MaterialButton btnStoreSignInstall;

    // 应用

    // 终端
    private TextView tvTerminalSub;
    private TextView btnTerminalMode;
    private ScrollView svTerminal;
    private TextView tvTerminal;
    private EditText etTerminal;

    // 日志
    private TextView tvLogCount;
    private LinearLayout logList;

    // 签名
    private View signApkDetail;
    private TextView tvSignApkName;
    private TextView tvSignApkMeta;
    private MaterialButton btnPickSignApk;
    private MaterialButton btnSignStart;
    private Spinner spinnerSignPlatform;
    private TextView depSign;
    private View signProgress;
    private ProgressBar signProgressBar;
    private TextView tvSignProgressText;
    private View signResult;
    private TextView tvSignResultFile;
    private MaterialButton btnInstallSigned;
    private MaterialButton btnResign;
    private View signShellBox;
    private View signInstallProgress;
    private ProgressBar signInstallProgressBar;
    private TextView tvSignInstallProgressText;
    private MaterialButton btnLaunchSigned;
    private View signLaunchBox;
    private View signCustomBox;
    private EditText etCustomSerial;
    private TextView tvSignLaunchCmd;
    private TextView tvSignLaunchOut;

    // 关于
    private LinearLayout aboutFacts;
    private LinearLayout aboutPlats;
    private TextView tvUpdateStatus;
    /** 最近一次从云端拉到并验签通过的更新清单，供关于页显示「更新内容」用 */
    private volatile AppUpdate.Info cachedUpdateInfo;
    private volatile boolean updateInfoLoading;

    // 使用教程
    private LinearLayout guideSteps;

    // 状态
    private File localApk;
    private String localApkPkg = "";
    private String localApkVersion = "";
    private long localApkSize;
    private File signApk;
    private String signApkPkg = "";
    private String signApkVersion = "";
    private long signApkSize;
    private File signedFile;
    private String signedFileName = "";
    private RemoteManifest.Result cloudManifest;
    private int cloudPlatformIndex = 0;
    /** 上次拉云端清单的时刻，用于进入云端页时做节流刷新 */
    private long manifestStamp = 0L;
    private boolean manifestLoading = false;
    /** 清单来源说明，展示在云端页元信息行 */
    private String manifestNote = "";
    private int signPlatformIndex = 0;
    private int storePlatformIndex = 0;
    /** 商店页「自定义签名并安装」选中的本地 APK */
    private boolean cloudUnlocked = false;
    private boolean autoCheckDone = false;
    private String licenseKey = "";
    private java.util.Map<String, License.Entry> licenseList;
    private String licenseReason = "";
    private String connectedDeviceName = "";
    private String pickTarget = "";
    private volatile boolean destroyed = false;

    /** 设备列表弹窗（USB 插拔时实时刷新行） */
    private BottomSheetDialog deviceSheet;
    private LinearLayout deviceSheetBody;
    /** 插上线后稍等一下再自动连：车机重新枚举比手机慢 */
    private final Runnable usbAttachRunnable = new Runnable() {
        @Override public void run() {
            if (destroyed) return;
            if (!getSharedPreferences(PREF, MODE_PRIVATE).getBoolean(KEY_DISCLAIMER_ACK, false)) return;
            if (adbManager.isConnected()) { renderConnBar(); return; }
            List<String> devices = adbManager.listDevices();
            if (devices.isEmpty()) {
                appendLog("检测到 USB 设备接入，但还没有可用的 ADB 调试接口");
                return;
            }
            appendLog("检测到车机接入，正在自动连接…");
            connectUsb();
        }
    };

    private final Runnable terminalPump = new Runnable() {
        @Override
        public void run() {
            if (destroyed) return;
            if (terminal != null) {
                String out = terminal.pump();
                if (out != null && !out.isEmpty()) appendTerminal(out);
            }
            main.postDelayed(this, 150L);
        }
    };

    // ==================== 安全提交与 UI 回调 ====================

    /**
     * 后台任务统一入口：Activity 已销毁、线程池已关闭时直接丢弃。
     * 原来 onDestroy 用 shutdownNow 关闭线程池，销毁后仍有回调往里提交，
     * 会在主线程抛 RejectedExecutionException 直接闪退。
     */
    private void submitWorker(Runnable task) {
        submit(worker, task, "worker");
    }

    private void submitScanner(Runnable task) {
        submit(scanner, task, "scanner");
    }

    private void submit(ExecutorService pool, Runnable task, String tag) {
        if (destroyed || pool == null || task == null) return;
        try {
            pool.execute(() -> {
                if (destroyed) return;
                try {
                    task.run();
                } catch (Throwable t) {
                    CrashLog.record(this, "bg-" + tag, t);
                    final String msg = String.valueOf(t);
                    postUi(() -> appendLog("error", "后台任务异常: " + msg));
                }
            });
        } catch (RejectedExecutionException ignored) {
            // 线程池已关闭，任务丢弃
        } catch (Throwable t) {
            CrashLog.record(this, "submit-" + tag, t);
        }
    }

    /** 主线程回调统一入口：已销毁则不再执行；异常只记日志，不让它变成闪退 */
    private void postUi(Runnable task) {
        if (destroyed || task == null) return;
        try {
            main.post(() -> {
                if (destroyed) return;
                try {
                    task.run();
                } catch (Throwable t) {
                    CrashLog.record(this, "ui", t);
                }
            });
        } catch (Throwable t) {
            CrashLog.record(this, "postUi", t);
        }
    }

    private void postUiDelayed(Runnable task, long delayMs) {
        if (destroyed || task == null) return;
        try {
            main.postDelayed(() -> {
                if (destroyed) return;
                try {
                    task.run();
                } catch (Throwable t) {
                    CrashLog.record(this, "ui-delayed", t);
                }
            }, delayMs);
        } catch (Throwable t) {
            CrashLog.record(this, "postUiDelayed", t);
        }
    }

    // ==================== 生命周期 ====================

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        adbManager = new AdbManager(this);
        adbManager.setLogCallback(this::appendLog);
        adbManager.setConnectionListener(reason -> postUi(() -> {
            appendLog("连接断开: " + reason);
            connectedDeviceName = "";
            installedPkgs.clear();
            renderConnBar();
            renderDeps();
            renderCloudList();
        }));
        adbManager.initDiagLog();
        adbManager.setUsbChangeListener(this::onUsbChanged);
        adbManager.startUsbWatch();

        bindViews();
        buildNavMenu();
        setupSpinners();
        setupActions();

        renderAll();
        loadCloudManifest();
        restoreLicense();
        appendLog("就绪。诊断日志: " + adbManager.getDiagLogPath());
        if (getIntent() != null
                && android.hardware.usb.UsbManager.ACTION_USB_DEVICE_ATTACHED.equals(getIntent().getAction())) {
            main.postDelayed(usbAttachRunnable, 1200);
        }
        if (getSharedPreferences(PREF, MODE_PRIVATE).getBoolean(KEY_DISCLAIMER_ACK, false)) {
            autoCheckUpdate();
        } else {
            showFreeNoticeDialog();
        }
    }

    /** 首次打开先提示基础功能免费，确认后再弹出免责声明 */
    private void showFreeNoticeDialog() {
        new MaterialAlertDialogBuilder(this)
                .setTitle("温馨提示")
                .setMessage(R.string.app_free_notice)
                .setCancelable(false)
                .setPositiveButton("我已知晓", (dialog, which) -> showDisclaimerDialog())
                .show();
    }

    /** 首次打开先让使用者知晓并确认免责声明，确认后才继续检查更新 */
    private void showDisclaimerDialog() {
        new MaterialAlertDialogBuilder(this)
                .setTitle("免责声明")
                .setMessage(R.string.app_disclaimer)
                .setCancelable(false)
                .setPositiveButton("我已知晓", (dialog, which) -> {
                    getSharedPreferences(PREF, MODE_PRIVATE).edit()
                            .putBoolean(KEY_DISCLAIMER_ACK, true).apply();
                    appendLog("已确认免责声明");
                    autoCheckUpdate();
                })
                .show();
    }

    /** 纯本地版：无云端授权 */
    private void restoreLicense() {
    }

    /** 纯本地版：无云端授权名单刷新 */
    private void refreshLicense() {
    }

    /** 纯本地版：无云端授权名单 */
    private void applyLicenseList(java.util.Map<String, License.Entry> list, String error) {
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (intent != null
                && android.hardware.usb.UsbManager.ACTION_USB_DEVICE_ATTACHED.equals(intent.getAction())) {
            main.removeCallbacks(usbAttachRunnable);
            main.postDelayed(usbAttachRunnable, 1200);
        }
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        main.removeCallbacks(terminalPump);
        main.removeCallbacks(usbAttachRunnable);
        // 先收掉挂在 Activity 上的弹窗，避免销毁后仍有窗口引用
        try {
            if (deviceSheet != null && deviceSheet.isShowing()) deviceSheet.dismiss();
        } catch (Throwable ignored) {
        }
        deviceSheet = null;
        deviceSheetBody = null;
        adbManager.stopUsbWatch();
        if (terminal != null) terminal.shutdown();
        adbManager.closeDiagLog();
        // shutdown 而不是 shutdownNow：已提交的任务跑完就退出，不再中断线程；
        // 销毁后的新提交由 submit() 挡掉，不会抛 RejectedExecutionException
        worker.shutdown();
        scanner.shutdown();
        super.onDestroy();
    }

    /** USB 插拔广播：刷新设备列表、按需自动连接 */
    private void onUsbChanged(String action) {
        postUi(() -> {
            if (destroyed) return;
            if (deviceSheetBody != null) fillDeviceSheet();
            if (!android.hardware.usb.UsbManager.ACTION_USB_DEVICE_ATTACHED.equals(action)) return;
            if (adbManager.isConnected()) return;
            main.removeCallbacks(usbAttachRunnable);
            main.postDelayed(usbAttachRunnable, 1200);
        });
    }

    private void bindViews() {
        pageViews = new View[]{
                findViewById(R.id.scrollHome),
                findViewById(R.id.scrollSign),
                findViewById(R.id.scrollTerminal),
                findViewById(R.id.scrollLog),
                findViewById(R.id.scrollGuide),
                findViewById(R.id.scrollAbout),
        };
        navMenu = findViewById(R.id.navMenu);
        navScrim = findViewById(R.id.navScrim);
        navMenuList = findViewById(R.id.navMenuList);
        // 页脚版本号由 APK 自身读取，避免每次发版忘记改 strings.xml
        ((android.widget.TextView) findViewById(R.id.tvMaker))
                .setText("版本 " + appVersion() + " · " + getString(R.string.app_maker));

        connLed = findViewById(R.id.connLed);
        connText = findViewById(R.id.connText);
        connAction = findViewById(R.id.connAction);
        tvDeviceState = findViewById(R.id.tvDeviceState);

        apkDetail = findViewById(R.id.apkDetail);
        tvApkName = findViewById(R.id.tvApkName);
        tvApkMeta = findViewById(R.id.tvApkMeta);
        btnGotoSign = findViewById(R.id.btnGotoSign);
        tvShellPwd = findViewById(R.id.tvShellPwd);
        tvSignShellPwd = findViewById(R.id.tvSignShellPwd);
        btnPickApk = findViewById(R.id.btnPickApk);
        btnInstallApk = findViewById(R.id.btnInstallApk);
        depInstall = findViewById(R.id.depInstall);
        shellBox = findViewById(R.id.shellBox);
        apkProgress = findViewById(R.id.apkProgress);
        apkProgressBar = findViewById(R.id.apkProgressBar);
        tvApkProgressText = findViewById(R.id.tvApkProgressText);
        btnLaunchApk = findViewById(R.id.btnLaunchApk);
        apkLaunchBox = findViewById(R.id.apkLaunchBox);
        tvApkLaunchCmd = findViewById(R.id.tvApkLaunchCmd);
        tvApkLaunchOut = findViewById(R.id.tvApkLaunchOut);

        cloudLockChip = findViewById(R.id.cloudLockChip);
        cloudLockText = findViewById(R.id.cloudLockText);
        btnUnlock = findViewById(R.id.btnUnlock);
        spinnerCloudPlatform = findViewById(R.id.spinnerCloudPlatform);
        depCloud = findViewById(R.id.depCloud);
        tvCloudMeta = findViewById(R.id.tvCloudMeta);
        cloudAppList = findViewById(R.id.cloudAppList);

        spinnerStorePlatform = findViewById(R.id.spinnerStorePlatform);
        tvStoreInfo = findViewById(R.id.tvStoreInfo);
        btnStoreInstall = findViewById(R.id.btnStoreInstall);
        depStore = findViewById(R.id.depStore);
        storeProgress = findViewById(R.id.storeProgress);
        storeProgressBar = findViewById(R.id.storeProgressBar);
        tvStoreProgressText = findViewById(R.id.tvStoreProgressText);
        etStoreSerial = findViewById(R.id.etStoreSerial);
        btnStoreSignInstall = findViewById(R.id.btnStoreSignInstall);


        tvTerminalSub = findViewById(R.id.tvTerminalSub);
        btnTerminalMode = findViewById(R.id.btnTerminalMode);
        svTerminal = findViewById(R.id.svTerminal);
        tvTerminal = findViewById(R.id.tvTerminal);
        etTerminal = findViewById(R.id.etTerminal);

        tvLogCount = findViewById(R.id.tvLogCount);
        logList = findViewById(R.id.logList);

        signApkDetail = findViewById(R.id.signApkDetail);
        tvSignApkName = findViewById(R.id.tvSignApkName);
        tvSignApkMeta = findViewById(R.id.tvSignApkMeta);
        btnPickSignApk = findViewById(R.id.btnPickSignApk);
        btnSignStart = findViewById(R.id.btnSignStart);
        spinnerSignPlatform = findViewById(R.id.spinnerSignPlatform);
        signCustomBox = findViewById(R.id.signCustomBox);
        etCustomSerial = findViewById(R.id.etCustomSerial);
        depSign = findViewById(R.id.depSign);
        signProgress = findViewById(R.id.signProgress);
        signProgressBar = findViewById(R.id.signProgressBar);
        tvSignProgressText = findViewById(R.id.tvSignProgressText);
        signResult = findViewById(R.id.signResult);
        tvSignResultFile = findViewById(R.id.tvSignResultFile);
        btnInstallSigned = findViewById(R.id.btnInstallSigned);
        btnResign = findViewById(R.id.btnResign);
        signShellBox = findViewById(R.id.signShellBox);
        signInstallProgress = findViewById(R.id.signInstallProgress);
        signInstallProgressBar = findViewById(R.id.signInstallProgressBar);
        tvSignInstallProgressText = findViewById(R.id.tvSignInstallProgressText);
        btnLaunchSigned = findViewById(R.id.btnLaunchSigned);
        signLaunchBox = findViewById(R.id.signLaunchBox);
        tvSignLaunchCmd = findViewById(R.id.tvSignLaunchCmd);
        tvSignLaunchOut = findViewById(R.id.tvSignLaunchOut);

        aboutFacts = findViewById(R.id.aboutFacts);
        aboutPlats = findViewById(R.id.aboutPlats);
        guideSteps = findViewById(R.id.guideSteps);
        tvUpdateStatus = findViewById(R.id.tvUpdateStatus);
    }

    // ==================== 导航菜单 ====================

    private void buildNavMenu() {
        navItemViews = new View[NAV_ITEMS.length];
        LayoutInflater inflater = LayoutInflater.from(this);
        for (int i = 0; i < NAV_ITEMS.length; i++) {
            View item = inflater.inflate(R.layout.item_nav, navMenuList, false);
            ImageViewHolder holder = new ImageViewHolder(item);
            holder.icon.setImageResource(drawableOf(NAV_ITEMS[i][1]));
            holder.text.setText(NAV_ITEMS[i][0]);
            final String page = NAV_ITEMS[i][2];
            item.setOnClickListener(v -> {
                closeNavMenu();
                goPage(page);
            });
            navMenuList.addView(item);
            navItemViews[i] = item;
        }
    }

    private int drawableOf(String name) {
        switch (name) {
            case "ic_download":
                return R.drawable.ic_download;
            case "ic_shield_check":
                return R.drawable.ic_shield_check;
            case "ic_folder":
                return R.drawable.ic_folder;
            case "ic_grid":
                return R.drawable.ic_grid;
            case "ic_terminal":
                return R.drawable.ic_terminal;
            case "ic_doc":
                return R.drawable.ic_doc;
            case "ic_store":
                return R.drawable.ic_store;
            default:
                return R.drawable.ic_info;
        }
    }

    private void openNavMenu() {
        navMenu.setVisibility(View.VISIBLE);
        navScrim.setVisibility(View.VISIBLE);
    }

    private void closeNavMenu() {
        navMenu.setVisibility(View.GONE);
        navScrim.setVisibility(View.GONE);
    }

    private void goPage(String page) {
        currentPage = page;
        for (int i = 0; i < NAV_ITEMS.length; i++) {
            boolean on = NAV_ITEMS[i][2].equals(page);
            pageViews[i].setVisibility(on ? View.VISIBLE : View.GONE);
            navItemViews[i].setSelected(on);
        }
        if ("terminal".equals(page)) ensureTerminal();
    }

    // ==================== 平台下拉 ====================

    private void setupSpinners() {
        spinnerCloudPlatform.setAdapter(new PlatformAdapter(this, Platform.ALL));
        spinnerSignPlatform.setAdapter(new PlatformAdapter(this, Platform.SIGN_ALL));
        spinnerStorePlatform.setAdapter(new PlatformAdapter(this, Platform.ALL));
        spinnerCloudPlatform.setSelection(0);
        spinnerSignPlatform.setSelection(0);
        spinnerStorePlatform.setSelection(0);

        spinnerCloudPlatform.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                if (cloudPlatformIndex == position) return;
                cloudPlatformIndex = position;
                renderCloudList();
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        });
        spinnerSignPlatform.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                if (signPlatformIndex == position) return;
                signPlatformIndex = position;
                signCustomBox.setVisibility(position == Platform.SIGN_ALL.length - 1
                        ? View.VISIBLE : View.GONE);
                resetSign();
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        });
        spinnerStorePlatform.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                if (storePlatformIndex == position) return;
                storePlatformIndex = position;
                refreshStoreState();
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        });
    }

    /** 平台下拉：名称 + 适用车型两行 */
    private static final class PlatformAdapter extends BaseAdapter {
        private final LayoutInflater inflater;
        private final Platform[] platforms;

        PlatformAdapter(Context context, Platform[] platforms) {
            inflater = LayoutInflater.from(context);
            this.platforms = platforms;
        }

        @Override
        public int getCount() {
            return platforms.length;
        }

        @Override
        public Object getItem(int position) {
            return platforms[position];
        }

        @Override
        public long getItemId(int position) {
            return position;
        }

        @Override
        public View getView(int position, View convertView, ViewGroup parent) {
            View view = convertView != null
                    ? convertView : inflater.inflate(R.layout.item_platform, parent, false);
            Platform platform = platforms[position];
            ((TextView) view.findViewById(R.id.tvPlatName)).setText(platform.name);
            // 车型说明统一放「关于」页，下拉里只留平台名
            view.findViewById(R.id.tvPlatModels).setVisibility(View.GONE);
            return view;
        }

        @Override
        public View getDropDownView(int position, View convertView, ViewGroup parent) {
            return getView(position, convertView, parent);
        }
    }

    // ==================== 交互绑定 ====================

    private void setupActions() {
        findViewById(R.id.btnNavMenu).setOnClickListener(v -> {
            if (navMenu.getVisibility() == View.VISIBLE) closeNavMenu();
            else openNavMenu();
        });
        navScrim.setOnClickListener(v -> closeNavMenu());

        connAction.setOnClickListener(v -> {
            if ("home".equals(currentPage)) openDeviceSheet();
            else {
                goPage("home");
                openDeviceSheet();
            }
        });
        findViewById(R.id.btnDevicePanel).setOnClickListener(v -> openDeviceSheet());
        findViewById(R.id.btnWifiEnable).setOnClickListener(v -> openWifiAdbSheet());
        findViewById(R.id.btnWifiConnect).setOnClickListener(v -> openWifiSheet());

        findViewById(R.id.btnShellPwd).setOnClickListener(v -> openShellPwdSheet());
        findViewById(R.id.btnSignShellPwd).setOnClickListener(v -> openShellPwdSheet());

        btnPickApk.setOnClickListener(v -> pickApk("home"));
        btnInstallApk.setOnClickListener(v -> installLocalApk());
        btnGotoSign.setOnClickListener(v -> gotoSign());
        btnLaunchApk.setOnClickListener(v -> launchApp(localApkPkg, apkLaunchBox, tvApkLaunchCmd, tvApkLaunchOut));

        btnTerminalMode.setOnClickListener(v -> toggleTerminalMode());

        findViewById(R.id.btnSend).setOnClickListener(v -> sendTerminalCommand());
        findViewById(R.id.btnClearTerminal).setOnClickListener(v -> {
            tvTerminal.setText("");
        });
        etTerminal.setOnEditorActionListener((v, actionId, event) -> {
            sendTerminalCommand();
            return true;
        });
        findViewById(R.id.chipHelp).setOnClickListener(v -> sendCommand("help"));
        findViewById(R.id.chipPm).setOnClickListener(v -> sendCommand("pm list packages"));
        findViewById(R.id.chipDf).setOnClickListener(v -> sendCommand("df -h"));
        findViewById(R.id.chipLs).setOnClickListener(v -> sendCommand("ls /sdcard"));

        findViewById(R.id.btnShareLog).setOnClickListener(v -> openShareSheet());
        findViewById(R.id.btnClearLog).setOnClickListener(v -> {
            logs.clear();
            renderLogs();
            toast("日志已清空");
        });

        btnPickSignApk.setOnClickListener(v -> pickApk("sign"));
        btnSignStart.setOnClickListener(v -> startSign());
        btnInstallSigned.setOnClickListener(v -> installSignedApk());

        btnResign.setOnClickListener(v -> resetSign());
        btnLaunchSigned.setOnClickListener(v -> launchApp(signApkPkg, signLaunchBox, tvSignLaunchCmd, tvSignLaunchOut));

    }

    // ==================== 渲染 ====================

    private void renderAll() {
        renderConnBar();
        renderDeps();
        renderApk();
        renderSign();
        renderCloudLock();
        renderCloudList();
        renderLogs();
        renderGuide();
        renderAbout();
    }

    private void renderConnBar() {
        boolean online = adbManager.isConnected();
        connLed.setBackgroundResource(online ? R.drawable.bg_led_on : R.drawable.bg_led_off);
        if (online) {
            String name = connectedDeviceName.isEmpty() ? "车机" : connectedDeviceName;
            connText.setText("已连接 " + name);
            connAction.setText("切换设备");
            tvDeviceState.setText(name);
        } else {
            connText.setText("未连接车机");
            connAction.setText("去连接");
            tvDeviceState.setText("设备列表");
        }
        // 副标题跟随终端当前模式，避免切到 shell 后又被连接栏覆盖回旧文案
        String termMode = (terminal != null && terminal.mode() == AdbTerminal.Mode.SHELL)
                ? "交互式 shell" : "ADB 命令";
        tvTerminalSub.setText(online
                ? termMode + " · " + (connectedDeviceName.isEmpty() ? "车机" : connectedDeviceName)
                : termMode + " · 等待连接车机");
    }

    /** 依赖关系：把每个板块的前置条件显式写在界面上 */
    private String depText(String kind) {
        boolean connected = adbManager.isConnected();
        List<String> missing = new ArrayList<>();
        switch (kind) {
            case "install":
                if (!connected) missing.add("连接车机");
                if (localApk == null) missing.add("选择安装包");
                return missing.isEmpty()
                        ? "依赖已满足：" + deviceLabel() + " · 可直接安装"
                        : "依赖：需要" + join(missing);
            case "cloud":
                if (!connected) missing.add("连接车机");
                if (!cloudUnlocked) missing.add("激活云端");
                return missing.isEmpty()
                        ? "依赖已满足：可直接安装云端应用"
                        : "依赖：需要" + join(missing);
            case "sign":
                if (signApk == null) missing.add("选择安装包");
                if (!connected) missing.add("连接车机（安装签名包时）");
                return missing.isEmpty()
                        ? "依赖已满足：可签名，签名后可直接装到车机"
                        : "依赖：需要" + join(missing);
            case "store":
                if (!connected) missing.add("连接车机");
                return missing.isEmpty()
                        ? "依赖已满足：" + deviceLabel() + " · 可直接安装 DiPlayStore"
                        : "依赖：需要" + join(missing);
            default:
                return "";
        }
    }

    private static String join(List<String> parts) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < parts.size(); i++) {
            if (i > 0) sb.append(" · ");
            sb.append(parts.get(i));
        }
        return sb.toString();
    }

    private String deviceLabel() {
        return connectedDeviceName.isEmpty() ? "车机" : connectedDeviceName;
    }

    private void renderDeps() {
        applyDep(depInstall, depText("install"));
        applyDep(depCloud, depText("cloud"));
        applyDep(depSign, depText("sign"));
        applyDep(depStore, depText("store"));
    }

    private void applyDep(TextView view, String text) {
        view.setText(text);
        boolean ready = text.startsWith("依赖已满足");
        view.setBackgroundResource(ready ? R.drawable.bg_dep_ready : R.drawable.bg_dep);
        view.setTextColor(getColor(ready ? R.color.success : R.color.text_3));
    }

    private void renderApk() {
        if (localApk == null) {
            apkDetail.setVisibility(View.GONE);
            btnInstallApk.setVisibility(View.GONE);
            btnPickApk.setText("选择 APK");
            btnPickApk.setVisibility(View.VISIBLE);
            btnGotoSign.setVisibility(View.GONE);
            return;
        }
        apkDetail.setVisibility(View.VISIBLE);
        tvApkName.setText(localApk.getName());
        tvApkMeta.setText("包名 " + localApkPkg + "\n版本 " + localApkVersion + "    大小 " + formatSize(localApkSize));
        btnInstallApk.setVisibility(View.VISIBLE);
        btnPickApk.setText("重新选择");
        btnPickApk.setVisibility(View.VISIBLE);
        btnGotoSign.setVisibility(View.VISIBLE);
        btnLaunchApk.setVisibility(View.GONE);
        apkLaunchBox.setVisibility(View.GONE);
    }

    private void renderSign() {
        boolean has = signApk != null;
        signApkDetail.setVisibility(has ? View.VISIBLE : View.GONE);
        btnSignStart.setVisibility(has ? View.VISIBLE : View.GONE);
        btnPickSignApk.setText(has ? "重新选择" : "选择 APK");
        btnPickSignApk.setVisibility(View.VISIBLE);
        if (has) {
            tvSignApkName.setText(signApk.getName());
            tvSignApkMeta.setText("包名 " + signApkPkg + "\n版本 " + signApkVersion + "    大小 " + formatSize(signApkSize));
        }
        signResult.setVisibility(signedFile == null ? View.GONE : View.VISIBLE);
        if (signedFile != null) tvSignResultFile.setText(signedFileName);
        boolean isDefault = adbManager.isDefaultShellPassword();
        tvShellPwd.setText(isDefault ? "默认" : "已自定义");
        tvSignShellPwd.setText(isDefault ? "默认" : "已自定义");
    }

    /** 纯本地版：无云端授权状态 */
    private void renderCloudLock() {
    }

    private void renderLogs() {
        tvLogCount.setText("共 " + logs.size() + " 条");
        logList.removeAllViews();
        if (logs.isEmpty()) {
            logList.addView(buildEmpty("暂无日志记录"));
            return;
        }
        LayoutInflater inflater = LayoutInflater.from(this);
        synchronized (logs) {
            boolean first = true;
            for (LogItem item : logs) {
                if (!first) {
                    View line = new View(this);
                    line.setLayoutParams(new LinearLayout.LayoutParams(
                            ViewGroup.LayoutParams.MATCH_PARENT, dp(1)));
                    line.setBackgroundColor(getColor(R.color.line));
                    logList.addView(line);
                }
                first = false;
                View row = inflater.inflate(R.layout.item_log, logList, false);
                ((TextView) row.findViewById(R.id.tvLogTime)).setText(item.time);
                TextView text = row.findViewById(R.id.tvLogText);
                text.setText(item.text);
                text.setTextColor(getColor(colorOfLevel(item.level)));
                logList.addView(row);
            }
        }
    }

    private int colorOfLevel(String level) {
        if ("error".equals(level)) return R.color.danger;
        if ("warn".equals(level)) return R.color.warn;
        return R.color.text_2;
    }

    private TextView buildEmpty(String text) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(13f);
        view.setTextColor(getColor(R.color.text_3));
        view.setPadding(0, dp(12), 0, dp(12));
        return view;
    }

    private void renderAbout() {
        aboutFacts.removeAllViews();
        addFact("应用名称", getString(R.string.app_name));
        addFact("版本", appVersion(), "更新内容", v -> showChangelogSheet());
        addFact("制作人", "智能化小安");

        // 崩溃日志：有记录才可点，用户反馈时直接复制发给作者，不用再猜闪退原因
        final int crashCount = CrashLog.count(this);
        addFact("崩溃日志",
                crashCount == 0 ? "无记录" : crashCount + " 份",
                crashCount == 0 ? null : "复制最近一份",
                crashCount == 0 ? null : v -> copyLatestCrash());

        prefetchChangelog();

        aboutPlats.removeAllViews();
        LayoutInflater inflater = LayoutInflater.from(this);
        for (Platform platform : Platform.ALL) {
            View row = inflater.inflate(R.layout.item_about_plat, aboutPlats, false);
            ((TextView) row.findViewById(R.id.tvPlatName)).setText(platform.name);
            ((TextView) row.findViewById(R.id.tvPlatModels)).setText(platform.models);
            aboutPlats.addView(row);
        }
    }

    /**
     * 关于页「更新内容」：显示云端清单里的说明，这样发新版本时说明自动跟着变，
     * 不用把文案编译进 APK（以前编译进 strings.xml，装完就永远滞后）。
     * 拿不到（无网/清单异常）时才回退到内置文案。
     */
    private void showChangelogSheet() {
        // 纯本地版：直接显示编译进 APK 的本地说明，不联网
        openNoteSheet("版本 " + appVersion() + " 说明", getString(R.string.app_changelog));
    }

    /** 纯本地版：无需预拉云端说明 */
    private void prefetchChangelog() {
    }

    /** 云端版本比本机新时标注「最新版本」，否则就是本机这份的说明 */
    private String changelogTitle(AppUpdate.Info info) {
        return (info.versionCode > appVersionCode() ? "最新版本 " : "版本 ")
                + info.version + " 更新内容";
    }

    private void finishChangelogSheet(AppUpdate.Info info) {
        postUi(() -> {
            if (destroyed) return;
            if (info != null && !info.notes.isEmpty()) {
                cachedUpdateInfo = info;
                openNoteSheet(changelogTitle(info), info.notes);
            } else {
                openNoteSheet("更新内容（离线）", getString(R.string.app_changelog));
            }
        });
    }

    private void renderGuide() {
        guideSteps.removeAllViews();
        LayoutInflater inflater = LayoutInflater.from(this);
        for (int i = 0; i < GUIDE_STEPS.length; i++) {
            View row = inflater.inflate(R.layout.item_step, guideSteps, false);
            ((TextView) row.findViewById(R.id.tvStepNo)).setText(String.valueOf(i + 1));
            ((TextView) row.findViewById(R.id.tvStepTitle)).setText(GUIDE_STEPS[i][0]);
            ((TextView) row.findViewById(R.id.tvStepDesc)).setText(GUIDE_STEPS[i][1]);
            guideSteps.addView(row);
        }
    }

    private void addFact(String name, String value) {
        addFact(name, value, null, null);
    }

    private void addFact(String name, String value, String extra, View.OnClickListener listener) {
        View row = LayoutInflater.from(this).inflate(R.layout.item_about_fact, aboutFacts, false);
        ((TextView) row.findViewById(R.id.tvFactName)).setText(name);
        ((TextView) row.findViewById(R.id.tvFactValue)).setText(value);
        TextView extraView = row.findViewById(R.id.tvFactExtra);
        if (extra == null) {
            extraView.setVisibility(View.GONE);
        } else {
            extraView.setVisibility(View.VISIBLE);
            extraView.setText(extra);
            extraView.setOnClickListener(listener);
        }
        aboutFacts.addView(row);
    }

    /** 复制最近一份崩溃日志，用户可直接贴给作者 */
    private void copyLatestCrash() {
        String text = CrashLog.latest(this);
        if (text.isEmpty()) {
            toast("还没有崩溃记录");
            return;
        }
        try {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            cm.setPrimaryClip(ClipData.newPlainText("crash-log", text));
            toast("崩溃日志已复制，发给作者即可定位");
        } catch (Throwable t) {
            toast("复制失败：" + t);
        }
    }

    private String appVersion() {        try {
            PackageInfo info = getPackageManager().getPackageInfo(getPackageName(), 0);
            return info.versionName == null ? "1.0" : info.versionName;
        } catch (Exception e) {
            return "1.0";
        }
    }

    private int appVersionCode() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionCode;
        } catch (Exception e) {
            return 0;
        }
    }

    // ==================== 版本更新 ====================

    /** 启动后静默检查一次更新，有新版本才弹出提醒；未获云端授权时不联网 */
    private void autoCheckUpdate() {
        // 纯本地版：移除启动联网检查更新
    }

    /** 拉取签名清单，比对版本号；未获云端授权时先去激活 */
    private void checkUpdate() {
        // 纯本地版：已移除云端更新检查，仅显示当前版本
        tvUpdateStatus.setText("当前版本 " + appVersion());
        appendLog("当前版本 " + appVersion());
    }

    private void showUpdateSheet(AppUpdate.Info info) {
        BottomSheetDialog dialog = openNoteSheet("发现新版本 " + info.version, info.notes);
        LinearLayout body = sheetBody(dialog);
        body.addView(buildSheetAction("新版本 " + info.version,
                "安装包 " + formatSize(info.entry.size), null));
        addSheetAction(dialog, "取消", false, v -> dialog.dismiss());
        addSheetAction(dialog, "下载并安装", true, v -> {
            dialog.dismiss();
            downloadUpdate(info);
        });
    }

    private void downloadUpdate(AppUpdate.Info info) {
        File dir = new File(getCacheDir(), "update");
        if (!dir.exists() && !dir.mkdirs()) {
            toast("无法创建缓存目录");
            return;
        }
        final File dest = new File(dir, info.file);
        tvUpdateStatus.setText("正在下载新版本…");
        submitWorker(() -> {
            try {
                AppUpdate.download(info, dest, (done, total) -> {
                    final int pct = total > 0 ? (int) (done * 100 / total) : 0;
                    postUi(() -> tvUpdateStatus.setText("下载中 " + pct + "%"));
                });
                postUi(() -> {
                    tvUpdateStatus.setText("下载完成，正在打开安装界面…");
                    installApkFile(dest);
                });
            } catch (Exception e) {
                postUi(() -> {
                    tvUpdateStatus.setText("更新包下载失败：" + e.getMessage());
                    toast("更新包下载失败");
                    appendLog("更新包下载失败: " + e.getMessage());
                });
            }
        });
    }

    /** 把本地 APK 交给系统安装器 */
    private void installApkFile(File apk) {
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O
                && !getPackageManager().canRequestPackageInstalls()) {
            toast("请先允许本工具安装未知来源应用");
            try {
                Intent it = new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getPackageName()));
                startActivity(it);
            } catch (Exception ignored) {
            }
            return;
        }
        try {
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", apk);
            Intent intent = new Intent(Intent.ACTION_VIEW);
            intent.setDataAndType(uri, "application/vnd.android.package-archive");
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(intent);
            appendLog("已打开系统安装界面：" + apk.getName());
        } catch (Exception e) {
            toast("无法打开系统安装界面");
            appendLog("打开安装界面失败: " + e.getMessage());
        }
    }

    // ==================== 设备与连接 ====================

    private void openDeviceSheet() {
        deviceSheet = openSheet("设备列表", null,
                "用双公头数据线 + OTG 转接头把车机连到手机，插上后会自动连接。"
                        + "如果一直认不出来，点最下面的「USB 检测」看手机有没有检测到设备。");
        deviceSheetBody = sheetBody(deviceSheet);
        deviceSheet.setOnDismissListener(d -> {
            if (deviceSheet == d) {
                deviceSheet = null;
                deviceSheetBody = null;
            }
        });
        fillDeviceSheet();
    }

    /** 设备列表内容：ADB 设备、非 ADB 设备、无线连接、USB 检测 */
    private void fillDeviceSheet() {
        LinearLayout body = deviceSheetBody;
        if (body == null) return;
        body.removeAllViews();
        LayoutInflater inflater = LayoutInflater.from(this);

        List<AdbManager.UsbInfo> adbDevices = new ArrayList<>();
        List<AdbManager.UsbInfo> others = new ArrayList<>();
        for (AdbManager.UsbInfo info : adbManager.scanUsbDevices()) {
            if (info.hasAdb()) adbDevices.add(info);
            else others.add(info);
        }

        if (adbDevices.isEmpty() && others.isEmpty()) {
            body.addView(buildEmpty("手机没有检测到任何 USB 设备。请确认数据线能传数据、手机的 OTG 开关已打开。"));
        }
        for (AdbManager.UsbInfo info : adbDevices) {
            View row = inflater.inflate(R.layout.item_device, body, false);
            ((TextView) row.findViewById(R.id.tvDeviceName)).setText(info.desc);
            ((TextView) row.findViewById(R.id.tvDeviceSub)).setText(adbManager.isConnected()
                    ? "已连接 · 点击重新连接"
                    : "USB 调试 · 点击连接（匹配度 " + info.score + "）");
            row.setOnClickListener(v -> {
                if (deviceSheet != null) deviceSheet.dismiss();
                if (adbManager.isConnected()) adbManager.disconnect("manual");
                connectUsb();
            });
            body.addView(row);
        }
        if (!others.isEmpty()) {
            body.addView(buildEmpty("以下设备已插入，但没有 ADB 调试接口："
                    + "说明线是通的，问题在车机侧（请在车机上开启 USB 调试，或在车机弹窗里选「传输文件」）。"));
            for (AdbManager.UsbInfo info : others) {
                View row = inflater.inflate(R.layout.item_device, body, false);
                ((TextView) row.findViewById(R.id.tvDeviceName)).setText(info.desc);
                TextView sub = row.findViewById(R.id.tvDeviceSub);
                sub.setText(String.format(Locale.US, "%04X:%04X · 无 ADB 接口",
                        info.vendorId, info.productId));
                row.setAlpha(0.6f);
                row.setOnClickListener(v -> toast("这个设备没有 ADB 调试接口，不能用来装应用"));
                body.addView(row);
            }
        }

        body.addView(buildSheetAction("重新扫描", "重新检测一次 USB 设备", v -> fillDeviceSheet()));

        // 插上后系统没自动弹授权窗时，让用户能手动触发一次
        body.addView(buildSheetAction("请求 USB 授权",
                "插上数据线后手机没弹授权窗？点这里手动让系统弹出授权框",
                v -> {
                    appendLog("正在请求 USB 授权…");
                    submitWorker(() -> {
                        final String reason = adbManager.requestUsbPermission();
                        postUi(() -> {
                            if (reason == null) {
                                appendLog("已请求 USB 授权，请在弹窗里点「允许」");
                                toast("请在弹窗里点「允许」");
                            } else {
                                appendLog("warn", "请求 USB 授权：" + reason);
                                toast(reason);
                            }
                            fillDeviceSheet();
                        });
                    });
                }));

        View wifi = inflater.inflate(R.layout.item_device, body, false);
        ((TextView) wifi.findViewById(R.id.tvDeviceName)).setText("无线连接");
        ((TextView) wifi.findViewById(R.id.tvDeviceSub)).setText("车机已开启无线 ADB 时使用");
        wifi.setOnClickListener(v -> {
            if (deviceSheet != null) deviceSheet.dismiss();
            openWifiSheet();
        });
        body.addView(wifi);

        body.addView(buildSheetAction("USB 检测", "查看手机 USB 主机状态与设备接口信息", v -> {
            if (deviceSheet != null) deviceSheet.dismiss();
            openUsbDiagSheet();
        }));
    }

    /** USB 检测页：把枚举结果、接口、失败原因摊开给人看 */
    private void openUsbDiagSheet() {
        final String text = adbManager.usbDiagnostics();
        BottomSheetDialog dialog = openSheet("USB 检测", null, null);
        LinearLayout body = sheetBody(dialog);
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(12f);
        view.setTextColor(getColor(R.color.text_2));
        view.setTypeface(android.graphics.Typeface.MONOSPACE);
        view.setTextIsSelectable(true);
        body.addView(view);
        addSheetAction(dialog, "关闭", true, v -> dialog.dismiss());
    }

    private void connectUsb() {
        if (adbManager.isConnected()) {
            adbManager.disconnect("manual");
            connectedDeviceName = "";
            renderConnBar();
            renderDeps();
            toast("已断开连接");
            return;
        }
        appendLog("正在连接车机…");
        submitWorker(() -> {
            final boolean ok = adbManager.connect();
            final String name = adbManager.currentDeviceName();
            postUi(() -> {
                if (ok) {
                    connectedDeviceName = name;
                    renderConnBar();
                    renderDeps();
                    toast("已连接 " + (name.isEmpty() ? "车机" : name));
                    appendLog("连接成功" + (name.isEmpty() ? "" : "：" + name));
                    refreshInstalledPkgs();
                } else {
                    connectedDeviceName = "";
                    renderConnBar();
                    renderDeps();
                    String reason = adbManager.getLastUsbErrorBrief();
                    if (reason.isEmpty()) reason = "连接失败，请检查 OTG 线与 USB 授权";
                    toast(reason);
                    appendLog("error", reason);
                    String detail = adbManager.getLastUsbError();
                    if (detail != null && detail.contains("\n")) appendLog(detail);
                }
            });
        });
    }

    private void openWifiSheet() {
        BottomSheetDialog dialog = openSheet("无线连接", null,
                "车机需先开启无线 ADB。三种组网都支持：车机连手机热点、手机连车机热点、两者连同一个 WiFi。"
                        + "搜索不到时直接填车机 IP（车机「设置 → 关于 → 状态」里可以看）。");
        LinearLayout body = sheetBody(dialog);
        View ipRow = LayoutInflater.from(this).inflate(R.layout.sheet_input, body, false);
        ((TextView) ipRow.findViewById(R.id.tvLabel)).setText("IP");
        EditText ipInput = ipRow.findViewById(R.id.etInput);
        ipInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        ipInput.setHint("例如 192.168.1.108");
        body.addView(ipRow);

        View portRow = LayoutInflater.from(this).inflate(R.layout.sheet_input, body, false);
        ((TextView) portRow.findViewById(R.id.tvLabel)).setText("端口");
        EditText portInput = portRow.findViewById(R.id.etInput);
        portInput.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        portInput.setText("5555");
        body.addView(portRow);

        final LinearLayout resultBox = new LinearLayout(this);
        resultBox.setOrientation(LinearLayout.VERTICAL);
        resultBox.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        body.addView(resultBox);

        View searchRow = buildSheetAction("搜索局域网设备", "扫描本机所在网段同一端口的设备", v ->
                searchLanDevices(portInput, resultBox));
        body.addView(searchRow);

        addSheetAction(dialog, "取消", false, v -> dialog.dismiss());
        addSheetAction(dialog, "连接", true, v -> {
            String ip = ipInput.getText().toString().trim();
            if (ip.isEmpty()) {
                toast("请输入车机 IP");
                return;
            }
            int port = parsePort(portInput);
            dialog.dismiss();
            connectWifi(ip, port);
        });
    }

    private int parsePort(EditText portInput) {
        try {
            int port = Integer.parseInt(portInput.getText().toString().trim());
            if (port > 0 && port <= 65535) return port;
        } catch (Exception ignored) {
        }
        return 5555;
    }

    /** 扫描同网段同端口的设备，命中后读一次车机 banner 认型号 */
    private void searchLanDevices(EditText portInput, LinearLayout resultBox) {
        final int port = parsePort(portInput);
        final List<String> locals = WifiDiscovery.localIpv4All(this);
        resultBox.removeAllViews();
        if (locals.isEmpty()) {
            resultBox.addView(buildEmpty("正在搜索局域网设备…"));
        } else {
            StringBuilder sb = new StringBuilder("正在搜索 ");
            for (int i = 0; i < locals.size(); i++) {
                if (i > 0) sb.append("、");
                sb.append(locals.get(i).replaceAll("\\.\\d+$", ".0/24"));
            }
            sb.append(" 网段的 ").append(port).append(" 端口…");
            resultBox.addView(buildEmpty(sb.toString()));
        }
        submitScanner(() -> {
            // 端口按用户填的优先，同时补扫常见端口，避免车机用 5554/5556 时找不到
            int[] ports = {port};
            for (int p : WifiDiscovery.COMMON_PORTS) {
                if (p != port) ports = appendInt(ports, p);
            }
            List<WifiDiscovery.Hit> hits = WifiDiscovery.scan(this, ports, 400);
            for (WifiDiscovery.Hit hit : hits) {
                String model = adbManager.probeTcpDevice(hit.ip, hit.port, 1500);
                if (model != null && !model.isEmpty()) hit.model = model;
            }
            postUi(() -> {
                if (destroyed) return;
                resultBox.removeAllViews();
                if (hits.isEmpty()) {
                    resultBox.addView(buildEmpty("没找到开着 " + port + " 端口的设备，"
                            + "请确认车机已开启无线 ADB 且与手机在同一个 WiFi"));
                    return;
                }
                LayoutInflater inflater = LayoutInflater.from(this);
                for (WifiDiscovery.Hit hit : hits) {
                    View row = inflater.inflate(R.layout.item_device, resultBox, false);
                    ((TextView) row.findViewById(R.id.tvDeviceName)).setText(
                            hit.model.isEmpty() ? hit.ip : hit.model + " · " + hit.ip);
                    ((TextView) row.findViewById(R.id.tvDeviceSub)).setText(
                            "端口 " + hit.port + " · 点击连接");
                    row.setOnClickListener(v -> {
                        portInput.setText(String.valueOf(hit.port));
                        connectWifi(hit.ip, hit.port);
                    });
                    resultBox.addView(row);
                }
            });
        });
    }

    private static int[] appendInt(int[] arr, int v) {
        int[] out = new int[arr.length + 1];
        System.arraycopy(arr, 0, out, 0, arr.length);
        out[arr.length] = v;
        return out;
    }

    private void connectWifi(String ip, int port) {
        if (adbManager.isConnected()) {
            adbManager.disconnect("manual");
        }
        appendLog("正在连接 " + ip + ":" + port + " …");
        submitWorker(() -> {
            boolean ok = adbManager.connectTcpWithRetry(ip, port, 3, 1500L);
            int usedPort = port;
            // 端口猜错时再试几个常见端口，避免车机用 5554/5556 时直接失败
            if (!ok) {
                for (int p : WifiDiscovery.COMMON_PORTS) {
                    if (p == port) continue;
                    if (adbManager.connectTcpWithRetry(ip, p, 1, 800L)) {
                        ok = true;
                        usedPort = p;
                        break;
                    }
                }
            }
            final int port2 = usedPort;
            final boolean done = ok;
            postUi(() -> {
                if (done) {
                    connectedDeviceName = "WiFi " + ip;
                    renderConnBar();
                    renderDeps();
                    toast("无线连接成功");
                    appendLog("无线 ADB 连接成功：" + ip + ":" + port2);
                    refreshInstalledPkgs();
                } else {
                    connectedDeviceName = "";
                    renderConnBar();
                    renderDeps();
                    toast("无线连接失败");
                    appendLog("无线连接失败：" + ip + ":" + port2);
                }
            });
        });
    }

    private void openWifiAdbSheet() {
        if (!adbManager.isConnected()) {
            toast("请先连接车机");
            appendLog("warn", "开启无线 ADB 需要已连接的车机");
            return;
        }
        BottomSheetDialog dialog = openSheet("开启无线 ADB", null,
                "逐级尝试 adb tcpip 服务、setprop 重启 adbd、无线调试开关、持久属性与备用端口，"
                        + "用真正的 ADB 握手确认端口已监听，成功后自动切到无线连接。"
                        + "过程会断开当前 USB 连接；失败时日志会输出每步回执与候选 IP。"
                        + "注意：车机需要先连上 WiFi 或手机热点。");
        LinearLayout body = sheetBody(dialog);
        LayoutInflater inflater = LayoutInflater.from(this);
        for (String[] item : WIFI_ADB_COMMANDS) {
            View row = inflater.inflate(R.layout.item_cmd, body, false);
            ((TextView) row.findViewById(R.id.tvCmd)).setText("$ " + item[0]);
            ((TextView) row.findViewById(R.id.tvCmdOut)).setText(item[1]);
            body.addView(row);
        }
        addSheetAction(dialog, "取消", false, v -> dialog.dismiss());
        addSheetAction(dialog, "执行", true, v -> {
            dialog.dismiss();
            enableWifiAdb();
        });
    }

    /** 一键开启无线ADB：多路径打开端口并做 CNXN 握手验证，再自动切到无线链路 */
    private void enableWifiAdb() {
        appendLog("正在开启无线 ADB…");
        adbManager.suppressAutoReconnect = true;
        submitWorker(() -> {
            final AdbManager.WifiAdbResult r = adbManager.enableWifiAdb(5555);
            final List<String> ips = new ArrayList<>(r.ips);
            // 输出完整诊断日志，便于区分「车机禁用 TCP 模式」和「网络不通」
            if (r.detail != null && !r.detail.isEmpty()) {
                appendLog("无线 ADB 诊断：\n" + r.detail);
            }
            if (!r.portSet) {
                postUi(() -> {
                    adbManager.suppressAutoReconnect = false;
                    connectedDeviceName = "";
                    renderConnBar();
                    appendLog("warn", r.message);
                    toast("无线 ADB 开启失败，详见日志");
                });
                return;
            }
            if (!r.ip.isEmpty()) {
                try {
                    Thread.sleep(1200L);
                } catch (InterruptedException ignored) {
                }
            }
            adbManager.disconnect("manual");
            // 优先连已通过 CNXN 握手验证的地址；失败再遍历所有候选 IP 与端口
            boolean ok = false;
            String usedIp = "";
            int usedPort = r.port;
            if (!r.ip.isEmpty() && adbManager.connectTcpWithRetry(r.ip, r.port, 3, 1200L)) {
                ok = true;
                usedIp = r.ip;
            } else {
                int[] ports = {r.port, 5556, 5554, 5577};
                outer:
                for (String ip : ips) {
                    for (int p : ports) {
                        if (adbManager.connectTcpWithRetry(ip, p, 2, 1200L)) {
                            ok = true;
                            usedIp = ip;
                            usedPort = p;
                            break outer;
                        }
                    }
                }
            }
            final String ip = usedIp;
            final int port = usedPort;
            final boolean done = ok;
            postUi(() -> {
                adbManager.suppressAutoReconnect = false;
                if (done) {
                    connectedDeviceName = "WiFi " + ip;
                    renderConnBar();
                    renderDeps();
                    String msg = "无线 ADB 已开启：" + ip + ":" + port
                            + (r.method.isEmpty() ? "" : "（" + r.method + "）");
                    toast(msg);
                    appendLog(msg);
                    refreshInstalledPkgs();
                } else {
                    connectedDeviceName = "";
                    renderConnBar();
                    toast("端口已开启，连接失败，可在「手动连接」填 " + r.ip + ":" + r.port);
                    appendLog("warn", "已尝试这些地址都连不上：" + ips);
                }
            });
        });
    }

    // ==================== 本地 APK 直装 ====================

    private void pickApk(String target) {
        pickTarget = target;
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("application/vnd.android.package-archive");
        try {
            startActivityForResult(intent, REQ_PICK_APK);
        } catch (Exception e) {
            intent.setType("*/*");
            startActivityForResult(intent, REQ_PICK_APK);
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_PICK_APK || resultCode != RESULT_OK || data == null || data.getData() == null) return;
        final Uri uri = data.getData();
        final String target = pickTarget;
        appendLog("正在读取安装包…");
        submitWorker(() -> {
            try {
                File apk = copyToCache(uri);
                PackageManager pm = getPackageManager();
                PackageInfo info = pm.getPackageArchiveInfo(apk.getAbsolutePath(), 0);
                if (info == null) throw new Exception("无法解析该安装包，请选择有效的 APK 文件");
                String pkg = info.packageName == null ? "" : info.packageName;
                String version = info.versionName == null ? "" : info.versionName;
                long size = apk.length();
                postUi(() -> onApkParsed(target, apk, pkg, version, size));
            } catch (Exception e) {
                postUi(() -> {
                    toast("读取失败: " + e.getMessage());
                    appendLog("安装包读取失败: " + e.getMessage());
                });
            }
        });
    }

    private void onApkParsed(String target, File apk, String pkg, String version, long size) {
        if ("sign".equals(target)) {
            signApk = apk;
            signApkPkg = pkg;
            signApkVersion = version;
            signApkSize = size;
            resetSign();
            renderSign();
            renderDeps();
            toast("已选择：" + apk.getName());
        } else {
            localApk = apk;
            localApkPkg = pkg;
            localApkVersion = version;
            localApkSize = size;
            renderApk();
            renderDeps();
            toast("已选择：" + apk.getName());
        }
        appendLog("已解析安装包：" + pkg + " " + version);
    }

    private void installLocalApk() {
        if (localApk == null) {
            toast("请先选择 APK 文件");
            return;
        }
        if (!adbManager.isConnected()) {
            toast("请先连接车机");
            appendLog("warn", "安装 APK 需要已连接的车机");
            return;
        }
        apkProgress.setVisibility(View.VISIBLE);
        apkProgressBar.setProgress(20);
        tvApkProgressText.setText("车机 shell 已连通，正在推送安装包到车机…");
        shellBox.setVisibility(View.VISIBLE);
        btnInstallApk.setEnabled(false);
        appendLog("开始安装：" + localApkPkg + " " + localApkVersion);
        submitWorker(() -> {
            final boolean ok = adbManager.installApk(localApk.getAbsolutePath(),
                    "ci_local_" + System.currentTimeMillis() + ".apk", localApkPkg);
            postUi(() -> {
                btnInstallApk.setEnabled(true);
                apkProgressBar.setProgress(100);
                tvApkProgressText.setText(ok ? "安装成功：" + localApkPkg : "安装失败，请查看日志");
                if (ok) {
                    installedPkgs.add(localApkPkg);
                    renderCloudList();
                    toast("已安装到车机");
                    appendLog("本地 APK 安装完成：" + localApkPkg + " " + localApkVersion);
                    btnLaunchApk.setVisibility(View.VISIBLE);
                } else {
                    toast("安装失败");
                    appendLog("error", "本地 APK 安装失败：" + localApkPkg);
                }
            });
        });
    }

    private void gotoSign() {
        if (localApk == null) return;
        signApk = localApk;
        signApkPkg = localApkPkg;
        signApkVersion = localApkVersion;
        signApkSize = localApkSize;
        resetSign();
        renderSign();
        renderDeps();
        goPage("sign");
        toast("已带入 " + localApk.getName() + "，选平台后即可签名");
    }

    private void launchApp(String pkg, View box, TextView cmd, TextView out) {
        if (pkg == null || pkg.isEmpty()) {
            toast("没有可启动的应用");
            return;
        }
        if (!adbManager.isConnected()) {
            toast("请先连接车机");
            appendLog("warn", "启动应用需要已连接的车机");
            return;
        }
        final String command = "monkey -p " + pkg + " -c android.intent.category.LAUNCHER 1";
        box.setVisibility(View.VISIBLE);
        cmd.setText("$ adb shell " + command);
        out.setText("Password: ******");
        appendLog("启动车机应用：" + command);
        submitWorker(() -> {
            final String result = CarApps.launch(adbManager, pkg);
            postUi(() -> {
                out.setText("Password: ******\n" + (result.isEmpty() ? "（车机未返回输出）" : result));
                reportLaunch(pkg, pkg, result);
            });
        });
    }

    /** 按车机真实回执反馈启动结果；没有回执时既不谎报成功也不谎报失败 */
    private void reportLaunch(String label, String pkg, String out) {
        if (out.contains("Events injected")) {
            toast("已启动 " + label);
            appendLog("已启动车机应用：" + pkg);
        } else if (out.isEmpty() || "命令已执行".equals(out)) {
            toast("已下发启动命令，未收到车机回执");
            appendLog("warn", "已下发启动命令，未收到车机回执：" + pkg);
        } else {
            toast("启动失败");
            appendLog("error", "启动失败：" + pkg + "（" + out + "）");
        }
    }

    private File copyToCache(Uri uri) throws Exception {
        String name = queryDisplayName(uri);
        if (name == null || !name.toLowerCase(Locale.US).endsWith(".apk")) name = "local.apk";
        name = name.replaceAll("[^A-Za-z0-9._-]", "_");
        File dir = new File(getCacheDir(), "apk");
        if (!dir.exists() && !dir.mkdirs()) throw new Exception("无法创建缓存目录");
        File dest = new File(dir, name);
        try (InputStream in = getContentResolver().openInputStream(uri);
             OutputStream out = new FileOutputStream(dest)) {
            if (in == null) throw new Exception("无法打开所选文件");
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            out.flush();
        }
        return dest;
    }

    private String queryDisplayName(Uri uri) {
        try (Cursor cursor = getContentResolver().query(uri, null, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) {
                int idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (idx >= 0) return cursor.getString(idx);
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    // ==================== 云端车机应用 ====================

    /** 进入云端页时的节流间隔：这段时间内不重复拉清单 */
    private static final long MANIFEST_MIN_INTERVAL = 30_000L;

    /** 纯本地版：无云端清单 */
    private void loadCloudManifest() {
    }

    /** 纯本地版：无云端清单 */
    private void loadCloudManifest(boolean force) {
    }

    /** 纯本地版：无云端应用列表 */
    private void renderCloudList() {
    }

    /** 云端页顶部那行小字：清单更新时间与本平台条目数，方便确认到底刷没刷到 */
    private void renderCloudMeta() {
        if (tvCloudMeta == null) return;
        if (cloudManifest == null) {
            tvCloudMeta.setText("云端清单加载中…");
            return;
        }
        String prefix = Platform.ALL[cloudPlatformIndex].prefix + "-";
        int count = 0;
        for (String fileName : cloudManifest.files.keySet()) {
            if (fileName.startsWith(prefix)) count++;
        }
        StringBuilder sb = new StringBuilder();
        sb.append("清单 ").append(formatManifestTime(cloudManifest.generatedAt))
                .append(" · 本平台 ").append(count).append(" 个应用");
        if (manifestNote != null && !manifestNote.isEmpty()) sb.append(" · ").append(manifestNote);
        tvCloudMeta.setText(sb.toString());
    }

    /** 清单里的 UTC 时间转成本机时区展示，解析失败就原样显示 */
    private String formatManifestTime(String iso) {
        if (iso == null || iso.isEmpty()) return "时间未知";
        try {
            SimpleDateFormat in = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
            in.setTimeZone(TimeZone.getTimeZone("UTC"));
            Date date = in.parse(iso.trim());
            SimpleDateFormat out = new SimpleDateFormat("MM-dd HH:mm", Locale.US);
            return date == null ? iso : out.format(date);
        } catch (Exception e) {
            return iso;
        }
    }

    private View buildCloudRow(LayoutInflater inflater, String name, String pkg,
                               RemoteManifest.FileEntry entry, String fileName) {
        View row = inflater.inflate(R.layout.item_app_row, cloudAppList, false);
        TextView icon = row.findViewById(R.id.tvAppIcon);
        icon.setText(name.isEmpty() ? "?" : name.substring(0, 1));
        ((TextView) row.findViewById(R.id.tvName)).setText(name);
        // 云端应用只展示名称、版本和大小
        row.findViewById(R.id.tvPkg).setVisibility(View.GONE);
        String ver = entry.version.isEmpty() ? "版本未知" : "版本 " + entry.version;
        ((TextView) row.findViewById(R.id.tvMeta)).setText(ver + " · 大小 " + formatSize(entry.size));

        boolean installed = !pkg.isEmpty() && installedPkgs.contains(pkg);
        TextView badge = row.findViewById(R.id.tvBadge);
        badge.setVisibility(installed ? View.VISIBLE : View.GONE);
        badge.setText("已安装");

        MaterialButton btnInstall = row.findViewById(R.id.btnAction1);
        MaterialButton btnLaunch = row.findViewById(R.id.btnAction2);
        btnLaunch.setVisibility(pkg.isEmpty() ? View.GONE : View.VISIBLE);
        btnLaunch.setText("启动");
        if (installed) {
            btnInstall.setVisibility(View.GONE);
            btnLaunch.setBackgroundTintList(ColorStateList.valueOf(getColor(R.color.primary_soft)));
            btnLaunch.setTextColor(getColor(R.color.primary_ink));
        } else {
            btnInstall.setVisibility(View.VISIBLE);
            btnInstall.setText("安装");
        }
        row.findViewById(R.id.tvActions).setAlpha(cloudUnlocked ? 1f : 0.45f);

        btnInstall.setOnClickListener(v -> {
            if (!cloudUnlocked) {
                openUnlockSheet();
                return;
            }
            installCloudApp(name, pkg, entry, fileName, btnInstall);
        });
        btnLaunch.setOnClickListener(v -> {
            if (!adbManager.isConnected()) {
                toast("请先连接车机");
                return;
            }
            submitWorker(() -> {
                final String result = CarApps.launch(adbManager, pkg);
                postUi(() -> reportLaunch(name, pkg, result));
            });
        });
        return row;
    }

    private void installCloudApp(String name, String pkg, RemoteManifest.FileEntry entry,
                                 String fileName, MaterialButton btnInstall) {
        if (!adbManager.isConnected()) {
            toast("请先连接车机");
            appendLog("warn", "安装云端应用需要已连接的车机");
            return;
        }
        btnInstall.setEnabled(false);
        submitWorker(() -> {
            try {
                RemoteManifest.Result manifest = cloudManifest;
                if (manifest == null) manifest = CloudApk.loadBundled(this);
                if (manifest == null) throw new Exception("云端清单未加载，请联网后重试");
                RemoteManifest.FileEntry fe = manifest.files.get(fileName);
                if (fe == null) throw new Exception("云端清单中没有该资源");

                File dir = new File(getCacheDir(), "cloud");
                if (!dir.exists() && !dir.mkdirs()) throw new Exception("无法创建缓存目录");
                File dest = new File(dir, fileName);

                CloudApk.Progress progress = (done, total) -> {
                    final int pct = total > 0 ? (int) (done * 100 / total) : 0;
                    postUi(() -> btnInstall.setText("下载 " + pct + "%"));
                };
                CloudApk.download(manifest, fileName, dest, progress, License.storedKey(MainActivity.this));
                postUi(() -> btnInstall.setText("安装中"));

                final boolean ok = adbManager.installApk(dest.getAbsolutePath(),
                        "ci_cloud_" + Math.abs(fileName.hashCode()) + ".apk", pkg);
                postUi(() -> {
                    btnInstall.setEnabled(true);
                    if (ok) {
                        if (!pkg.isEmpty()) installedPkgs.add(pkg);
                        renderCloudList();
                        toast(name + " 安装成功");
                        appendLog("云端安装完成：" + pkg + " " + fe.version);
                    } else {
                        toast("安装失败");
                        appendLog("error", "云端安装失败：" + pkg);
                    }
                });
            } catch (Exception e) {
                postUi(() -> {
                    btnInstall.setEnabled(true);
                    toast("失败: " + e.getMessage());
                    appendLog("error", "云端安装失败：" + e.getMessage());
                });
            }
        });
    }

    // ==================== 车机已装应用（仅内部状态） ====================

    /**
     * 只把车机已安装包名读进 installedPkgs，用来标记云端应用/商店是否已安装。
     * 原「应用」页已移除，不再渲染列表。
     */
    private void refreshInstalledPkgs() {
        if (adbManager == null || !adbManager.isConnected()) return;
        submitWorker(() -> {
            String out = adbManager.shell("pm list packages");
            final java.util.Set<String> pkgs = new java.util.HashSet<>();
            if (out != null) {
                for (String line : out.split("\n")) {
                    String t = line.trim();
                    if (t.startsWith("package:")) pkgs.add(t.substring("package:".length()).trim());
                }
            }
            postUi(() -> {
                if (pkgs.isEmpty()) return;
                installedPkgs.clear();
                installedPkgs.addAll(pkgs);
                renderCloudList();
                refreshStoreState();
            });
        });
    }

    // ==================== 交互终端 ====================

    private void ensureTerminal() {
        if (terminal != null) return;
        if (tvTerminal.length() == 0) {
            appendTerminal("ADB 命令模式 · 等待连接车机，输入 pm list packages 之类的命令。\n");
        }
        if (!adbManager.isConnected()) return;
        terminal = new AdbTerminal(adbManager, new AdbTerminal.Listener() {
            @Override
            public void onOutput(String text) {
                postUi(() -> appendTerminal(text));
            }

            @Override
            public void onStatus(String message, boolean error) {
                postUi(() -> appendTerminal((error ? "[!] " : "[*] ") + message + "\n"));
            }
        });
        terminal.open();
        btnTerminalMode.setText("切到 Shell");
        tvTerminalSub.setText("ADB 命令 · 每条单独执行");
        main.postDelayed(terminalPump, 150L);
    }

    /** ADB 命令模式 ⇄ 交互式 shell 模式 */
    private void toggleTerminalMode() {
        if (!adbManager.isConnected()) {
            toast("切换终端模式需要先连接车机");
            return;
        }
        if (terminal == null) ensureTerminal();
        if (terminal == null) return;
        boolean toShell = terminal.mode() == AdbTerminal.Mode.COMMAND;
        terminal.setMode(toShell ? AdbTerminal.Mode.SHELL : AdbTerminal.Mode.COMMAND);
        btnTerminalMode.setText(toShell ? "切到 ADB 命令" : "切到 Shell");
        tvTerminalSub.setText(toShell ? "交互式 shell · cd 等状态保留" : "ADB 命令 · 每条单独执行");
        appendTerminal("\n[*] " + (toShell ? "已切到交互式 shell 模式" : "已切到 ADB 命令模式") + "\n");
    }

    private void sendTerminalCommand() {
        if (!adbManager.isConnected()) {
            toast("使用终端需要先连接车机");
            return;
        }
        if (terminal == null) {
            ensureTerminal();
            if (terminal == null) return;
        }
        String cmd = etTerminal.getText().toString().trim();
        if (cmd.isEmpty()) return;
        etTerminal.setText("");
        terminal.send(cmd);
    }

    private void sendCommand(String cmd) {
        if (!adbManager.isConnected()) {
            toast("使用终端需要先连接车机");
            return;
        }
        if (terminal == null) {
            ensureTerminal();
            if (terminal == null) return;
        }
        etTerminal.setText(cmd);
        sendTerminalCommand();
    }

    private void appendTerminal(String text) {
        android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder(text);
        sb.setSpan(new android.text.style.ForegroundColorSpan(terminalColor(text)),
                0, sb.length(), android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        tvTerminal.append(sb);
        svTerminal.post(() -> svTerminal.fullScroll(ScrollView.FOCUS_DOWN));
    }

    private int terminalColor(String text) {
        String t = text.trim();
        if (t.startsWith("$")) return 0xFF7FD1FF;
        if (t.startsWith("Password:")) return 0xFF8C99AB;
        if (t.startsWith("[!]") || t.contains("失败")) return 0xFFFFC46B;
        if (t.startsWith("[*]") || t.startsWith("adb shell")) return 0xFF6FE3A5;
        return 0xFFDCE6F0;
    }

    // ==================== 日志与分享 ====================

    private void appendLog(String message) {
        appendLog(levelOf(message), message);
    }

    private void appendLog(String level, String message) {
        postUi(() -> {
            if (destroyed) return;
            logs.add(0, new LogItem(nowTime(), level, message));
            while (logs.size() > 500) logs.remove(logs.size() - 1);
            renderLogs();
        });
    }

    private String levelOf(String message) {
        if (message == null) return "info";
        if (message.contains("失败") || message.contains("异常")) return "error";
        if (message.contains("断开") || message.contains("未连接")) return "warn";
        if (message.contains("成功") || message.contains("完成")) return "ok";
        return "info";
    }

    private String nowTime() {
        java.util.Calendar c = java.util.Calendar.getInstance();
        return String.format(Locale.US, "%02d:%02d:%02d",
                c.get(java.util.Calendar.HOUR_OF_DAY),
                c.get(java.util.Calendar.MINUTE),
                c.get(java.util.Calendar.SECOND));
    }

    private void openShareSheet() {
        BottomSheetDialog dialog = openSheet("分享日志", null, null);
        LinearLayout body = sheetBody(dialog);
        body.addView(buildSheetAction("复制日志内容", "复制到剪贴板", v -> {
            dialog.dismiss();
            copyLogs();
        }));
        body.addView(buildSheetAction("分享诊断日志文件", "调用系统分享面板", v -> {
            dialog.dismiss();
            shareDiagFile();
        }));
    }

    private void copyLogs() {
        StringBuilder sb = new StringBuilder();
        synchronized (logs) {
            for (int i = logs.size() - 1; i >= 0; i--) {
                LogItem item = logs.get(i);
                sb.append(item.time).append("  ").append(item.level).append("  ").append(item.text).append("\n");
            }
        }
        try {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            cm.setPrimaryClip(ClipData.newPlainText("DiPlay工具箱 日志", sb.toString()));
            toast("日志已复制到剪贴板");
        } catch (Exception e) {
            toast("复制失败: " + e.getMessage());
        }
    }

    private void shareDiagFile() {
        adbManager.flushDiagLog();
        String path = adbManager.getDiagLogPath();
        if (path == null) {
            toast("暂无诊断日志");
            return;
        }
        File file = new File(path);
        if (!file.exists()) {
            toast("日志文件不存在");
            return;
        }
        try {
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", file);
            Intent send = new Intent(Intent.ACTION_SEND);
            send.setType("text/plain");
            send.putExtra(Intent.EXTRA_STREAM, uri);
            send.putExtra(Intent.EXTRA_SUBJECT, getString(R.string.app_name) + " 诊断日志");
            send.setClipData(ClipData.newRawUri("adb-log", uri));
            send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(send, "分享诊断日志"));
        } catch (Exception e) {
            try {
                Intent send = new Intent(Intent.ACTION_SEND);
                send.setType("text/plain");
                send.putExtra(Intent.EXTRA_TEXT, readText(file));
                startActivity(Intent.createChooser(send, "分享诊断日志"));
            } catch (Exception e2) {
                toast("分享失败: " + e2.getMessage());
            }
        }
    }

    private String readText(File file) {
        StringBuilder sb = new StringBuilder();
        try (InputStream in = new java.io.FileInputStream(file)) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) sb.append(new String(buf, 0, n, "UTF-8"));
        } catch (Exception ignored) {
        }
        return sb.toString();
    }

    // ==================== 云端授权 ====================

    private void openUnlockSheet() {
        BottomSheetDialog dialog = openSheet("激活云端应用", null, null);
        LinearLayout body = sheetBody(dialog);

        View codeRow = LayoutInflater.from(this).inflate(R.layout.sheet_input, body, false);
        ((TextView) codeRow.findViewById(R.id.tvLabel)).setText("本机设备码（不可修改，长按复制）");
        final EditText codeInput = codeRow.findViewById(R.id.etInput);
        codeInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        codeInput.setText(License.deviceCode(this));
        // 设备码由本机 ANDROID_ID + 机型算出，校验时也永远用本机值，
        // 锁成只读，避免被误导成“可以填别的设备码来激活”。
        codeInput.setKeyListener(null);
        codeInput.setFocusable(false);
        codeInput.setFocusableInTouchMode(false);
        codeInput.setCursorVisible(false);
        codeInput.setLongClickable(true);
        codeInput.setOnLongClickListener(v -> {
            copyToClipboard(License.deviceCode(this));
            toast("设备码已复制");
            return true;
        });
        body.addView(codeRow);

        View licRow = LayoutInflater.from(this).inflate(R.layout.sheet_input, body, false);
        ((TextView) licRow.findViewById(R.id.tvLabel)).setText("授权码");
        final EditText licInput = licRow.findViewById(R.id.etInput);
        licInput.setHint("XXXX-XXXX-XXXX-XXXX");
        licInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        body.addView(licRow);

        final TextView status = new TextView(this);
        status.setTextSize(13f);
        status.setTextColor(getColor(R.color.text_3));
        status.setPadding(0, dp(10), 0, 0);
        status.setText("激活需要联网，授权与设备绑定，换机或恢复出厂后需要重新激活。");
        body.addView(status);

        TextView buyLink = new TextView(this);
        buyLink.setText("获取授权：请联系「抖音-智能化小安」，说明设备码后获取授权码。");
        buyLink.setTextSize(13f);
        buyLink.setTextColor(getColor(R.color.primary));
        buyLink.setPadding(0, dp(10), 0, 0);
        body.addView(buyLink);

        addSheetAction(dialog, "取消", false, v -> dialog.dismiss());
        addSheetAction(dialog, "激活", true, v -> {
            final String key = License.normalize(licInput.getText().toString());
            if (key.length() != 16) {
                status.setText("授权码应为 16 位");
                return;
            }
            status.setText("正在联网校验授权…");
            submitWorker(() -> {
                String error;
                java.util.Map<String, License.Entry> list = null;
                try {
                    list = License.fetchList(this);
                    error = License.check(this, list, key);
                } catch (Exception e) {
                    error = e.getMessage();
                }
                final String err = error;
                final java.util.Map<String, License.Entry> fetched = list;
                postUi(() -> {
                    if (err != null) {
                        status.setText(err);
                        appendLog("warn", "云端授权失败：" + err);
                        return;
                    }
                    License.saveKey(this, key);
                    licenseKey = key;
                    licenseList = fetched;
                    licenseReason = "";
                    cloudUnlocked = true;
                    dialog.dismiss();
                    renderCloudLock();
                    renderCloudList();
                    renderAbout();
                    renderDeps();
                    autoCheckUpdate();
                    toast("激活成功");
                    appendLog("云端授权通过：" + License.statusText(this, licenseList, licenseKey));
                });
            });
        });
    }

    private void copyToClipboard(String text) {
        try {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            cm.setPrimaryClip(ClipData.newPlainText("device-code", text));
        } catch (Exception ignored) {
        }
    }

    // ==================== 车机 shell 密码 ====================

    private void openShellPwdSheet() {
        BottomSheetDialog dialog = openSheet("车机 shell 密码", null,
                "默认密码已内置在安装包里，界面上不显示明文；只有车机改过密码时才需要在这里覆盖。"
                        + "安装推送、签名后安装与终端命令前会自动输入该密码。");
        LinearLayout body = sheetBody(dialog);
        View row = LayoutInflater.from(this).inflate(R.layout.sheet_input, body, false);
        ((TextView) row.findViewById(R.id.tvLabel)).setText("密码");
        final EditText input = row.findViewById(R.id.etInput);
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        input.setHint("留空则继续使用默认密码");
        body.addView(row);

        addSheetAction(dialog, "恢复默认", false, v -> {
            adbManager.setShellPassword(null);
            closeTerminal();
            dialog.dismiss();
            renderSign();
            toast("已恢复默认密码");
        });
        addSheetAction(dialog, "保存", true, v -> {
            String pwd = input.getText().toString().trim();
            if (!pwd.isEmpty()) {
                adbManager.setShellPassword(pwd);
                closeTerminal();
            }
            dialog.dismiss();
            renderSign();
            toast(pwd.isEmpty() ? "继续使用默认密码" : "车机 shell 密码已更新");
        });
    }

    private void closeTerminal() {
        if (terminal != null) {
            terminal.shutdown();
            terminal = null;
        }
    }

    // ==================== 商店（DiPlayStore） ====================

    /** 商店安装包在云端清单里的文件名 */
    private static String storeFileName(Platform platform) {
        return platform.prefix + "-DiPlayStore.apk";
    }

    /** 刷新商店页的车机状态与云端商店包版本；本页不检查工具箱授权 */
    private void refreshStoreState() {
        if (tvStoreInfo == null) return;
        boolean installed = installedPkgs.contains(STORE_PKG);
        Platform platform = Platform.ALL[storePlatformIndex];
        String version = "";
        RemoteManifest.Result manifest = cloudManifest;
        if (manifest != null) {
            RemoteManifest.FileEntry entry = manifest.files.get(storeFileName(platform));
            if (entry != null && entry.version != null) version = entry.version.trim();
        }
        StringBuilder sb = new StringBuilder();
        sb.append("车机状态：").append(installed ? "已安装，再次安装即覆盖升级" : "未安装");
        sb.append('\n');
        if (!version.isEmpty()) {
            sb.append("云端商店版本：").append(version);
        } else {
            sb.append("云端商店版本：读取中…");
        }
        sb.append('\n');
        sb.append("安装包：").append(storeFileName(platform));
        tvStoreInfo.setText(sb.toString());
    }

    /** 下载（或取内置）当前平台商店包并装到车机 */
    private void installStoreApp() {
        final Platform platform = Platform.ALL[storePlatformIndex];
        final String fileName = storeFileName(platform);
        if (adbManager == null || !adbManager.isConnected()) {
            toast("请先连接车机");
            appendLog("warn", "安装商店需要已连接的车机");
            return;
        }
        btnStoreInstall.setEnabled(false);
        storeProgress.setVisibility(View.VISIBLE);
        storeProgressBar.setProgress(5);
        tvStoreProgressText.setText("准备「" + platform.name + "」平台商店包…");
        submitWorker(() -> {
            try {
                // 安全加固后无内置清单：进入商店页时若异步清单尚未加载完，
                // 这里同步拉一次，避免误报"清单里没有商店包"。
                if (cloudManifest == null) {
                    RemoteManifest.Result fresh = CloudApk.refreshRemote(License.storedKey(MainActivity.this));
                    if (fresh != null) cloudManifest = fresh;
                }
                File dir = new File(getCacheDir(), "store");
                if (!dir.exists() && !dir.mkdirs()) throw new Exception("无法创建商店缓存目录");
                File dest = new File(dir, fileName);
                RemoteManifest.Result manifest = cloudManifest;
                RemoteManifest.FileEntry entry = manifest == null ? null : manifest.files.get(fileName);
                String source;
                if (entry != null) {
                    final long total = entry.size > 0 ? entry.size : 1;
                    CloudApk.Progress progress = (done, size) -> {
                        final int pct = (int) (done * 100 / total);
                        postUi(() -> {
                            storeProgressBar.setProgress(Math.max(5, Math.min(70, pct * 7 / 10)));
                            tvStoreProgressText.setText("从云端下载商店包 " + pct + "%");
                        });
                    };
                    CloudApk.download(manifest, fileName, dest, progress, License.storedKey(MainActivity.this));
                    source = "云端 " + (entry.version == null || entry.version.isEmpty()
                            ? "" : entry.version);
                } else {
                    // 安全加固：已移除内置旧商店包，全部走云端签名清单
                    throw new Exception("云端清单里没有「" + platform.name
                            + "」的商店包，请联网后重试");
                }
                final String src = source.trim().isEmpty() ? "云端" : source.trim();
                postUi(() -> {
                    storeProgressBar.setProgress(80);
                    tvStoreProgressText.setText("已取到安装包（" + src + "），正在推送并安装…");
                });
                final boolean ok = adbManager.installApk(dest.getAbsolutePath(),
                        "ci_store_" + platform.prefix + ".apk", STORE_PKG);
                postUi(() -> {
                    btnStoreInstall.setEnabled(true);
                    storeProgressBar.setProgress(100);
                    tvStoreProgressText.setText(ok
                            ? "安装成功：DiPlayStore（" + src + "）"
                            : "安装失败，请查看日志页的 pm install 输出");
                    if (ok) {
                        installedPkgs.add(STORE_PKG);
                        refreshStoreState();
                        toast("DiPlayStore 已装到车机");
                        appendLog("商店安装完成：" + STORE_PKG + "（" + src + " · " + platform.name + "）");
                    } else {
                        toast("安装失败");
                        appendLog("error", "商店安装失败：" + platform.name + "（" + src + "）");
                    }
                });
            } catch (Exception e) {
                final String msg = e.getMessage();
                postUi(() -> {
                    btnStoreInstall.setEnabled(true);
                    storeProgressBar.setProgress(0);
                    tvStoreProgressText.setText("失败：" + msg);
                    toast("失败: " + msg);
                    appendLog("error", "商店安装失败：" + msg);
                });
            }
        });
    }

    /**
     * 自定义签名安装：取云端梧桐平台的商店包，按使用者填写的序列号重新签名后装到车机。
     *
     * 商店自身不钉死证书指纹（完整性只校验 dex），所以换证书重签后仍能正常运行。
     * 但车机上若已装过其他证书签的商店，覆盖安装会因签名不一致被系统拒绝，
     * 需要先卸载旧版——这种情况在日志里给出提示。
     */
    private void signAndInstallStoreApk() {
        if (adbManager == null || !adbManager.isConnected()) {
            toast("请先连接车机");
            appendLog("warn", "签名安装需要已连接的车机");
            return;
        }
        final String customSerial = etStoreSerial.getText().toString().trim();
        if (!customSerial.matches("(?i)[0-9a-f]{1,32}")) {
            toast("请填写 1-32 位十六进制证书序列号");
            etStoreSerial.requestFocus();
            return;
        }
        final String serialHex = customSerial.toLowerCase(Locale.US);
        btnStoreSignInstall.setEnabled(false);
        storeProgress.setVisibility(View.VISIBLE);
        storeProgressBar.setProgress(10);
        tvStoreProgressText.setText("正在取云端商店包…");
        submitWorker(() -> {
            try {
                // 与 installStoreApp 同理：无内置清单时同步兜底拉取
                if (cloudManifest == null) {
                    RemoteManifest.Result fresh = CloudApk.refreshRemote(License.storedKey(MainActivity.this));
                    if (fresh != null) cloudManifest = fresh;
                }
                File dir = new File(getCacheDir(), "store");
                if (!dir.exists() && !dir.mkdirs()) throw new Exception("无法创建商店缓存目录");
                final String fileName = storeFileName(Platform.ALL[0]);
                final File base = new File(dir, fileName);

                RemoteManifest.Result manifest = cloudManifest;
                RemoteManifest.FileEntry entry = manifest == null ? null : manifest.files.get(fileName);
                if (entry != null) {
                    final long total = entry.size > 0 ? entry.size : 1;
                    CloudApk.Progress progress = (done, size) -> {
                        final int pct = (int) (done * 100 / total);
                        postUi(() -> {
                            storeProgressBar.setProgress(Math.max(10, Math.min(50, pct / 2)));
                            tvStoreProgressText.setText("从云端下载商店包 " + pct + "%");
                        });
                    };
                    CloudApk.download(manifest, fileName, base, progress, License.storedKey(MainActivity.this));
                } else {
                    // 安全加固：已移除内置旧商店包，全部走云端签名清单
                    throw new Exception("云端清单里没有商店包「" + fileName + "」，请联网后重试");
                }

                postUi(() -> {
                    storeProgressBar.setProgress(55);
                    tvStoreProgressText.setText("正在按序列号 " + serialHex + " 生成密钥与证书…");
                });
                final File out = new File(dir, "store-custom-" + serialHex + ".apk");
                final ApkSignHelper.Result result = ApkSignHelper.sign(base, out,
                        serialHex, ApkSignHelper.readMinSdk(this, base));
                postUi(() -> {
                    storeProgressBar.setProgress(80);
                    tvStoreProgressText.setText("签名完成（序列号 " + result.serialHex + "），正在安装…");
                });

                final boolean ok = adbManager.installApk(out.getAbsolutePath(),
                        "ci_storesign_" + System.currentTimeMillis() + ".apk", STORE_PKG);
                postUi(() -> {
                    btnStoreSignInstall.setEnabled(true);
                    storeProgressBar.setProgress(100);
                    tvStoreProgressText.setText(ok
                            ? "自定义签名并安装完成：" + out.getName()
                            : "安装失败，请查看日志页的 pm install 输出");
                    if (ok) {
                        installedPkgs.add(STORE_PKG);
                        refreshStoreState();
                        toast("已签名并装到车机");
                        appendLog("自定义签名安装完成：" + STORE_PKG + "（序列号 " + serialHex + "）");
                    } else {
                        toast("安装失败");
                        appendLog("error", "自定义签名安装失败：" + STORE_PKG
                                + "（序列号 " + serialHex
                                + "；若车机上已装其它证书签的商店，需先卸载再装）");
                    }
                });
            } catch (Exception e) {
                final String msg = e.getMessage();
                postUi(() -> {
                    btnStoreSignInstall.setEnabled(true);
                    storeProgressBar.setProgress(0);
                    tvStoreProgressText.setText("失败：" + msg);
                    toast("失败: " + msg);
                    appendLog("error", "自定义签名失败：" + msg);
                });
            }
        });
    }

    // ==================== APK 平台签名 ====================

    private void startSign() {
        if (signApk == null) {
            toast("请先选择 APK 文件");
            return;
        }
        final Platform platform = Platform.SIGN_ALL[signPlatformIndex];
        final String customSerial = etCustomSerial.getText().toString().trim();
        final boolean custom = platform == Platform.CUSTOM;
        if (custom && !customSerial.matches("(?i)[0-9a-f]{1,32}")) {
            toast("请填写 1-32 位十六进制证书序列号");
            etCustomSerial.requestFocus();
            return;
        }
        final String serialHex = custom ? customSerial.toLowerCase(Locale.US) : platform.serial;
        signProgress.setVisibility(View.VISIBLE);
        signProgressBar.setProgress(10);
        tvSignProgressText.setText("正在为「" + platform.name + "」生成密钥与证书…");
        btnSignStart.setEnabled(false);
        submitWorker(() -> {
            try {
                File dir = new File(getCacheDir(), "sign");
                if (!dir.exists() && !dir.mkdirs()) throw new Exception("无法创建签名缓存目录");
                String base = signApk.getName();
                if (base.toLowerCase(Locale.US).endsWith(".apk")) {
                    base = base.substring(0, base.length() - 4);
                }
                String outName = platform.prefix + "-" + base + ".apk";
                File out = new File(dir, outName);
                int minSdk = ApkSignHelper.readMinSdk(this, signApk);
                ApkSignHelper.Result result = ApkSignHelper.sign(signApk, out, serialHex, minSdk);
                final String serial = result.serialHex;
                postUi(() -> {
                    btnSignStart.setEnabled(true);
                    signProgressBar.setProgress(100);
                    tvSignProgressText.setText("签名完成，证书序列号 " + serial);
                    signedFile = result.output;
                    signedFileName = outName;
                    renderSign();
                    renderDeps();
                    toast("签名完成：" + outName);
                    appendLog("APK 签名完成：" + outName + "（" + platform.name + " 平台）");
                });
            } catch (Exception e) {
                postUi(() -> {
                    btnSignStart.setEnabled(true);
                    signProgressBar.setProgress(0);
                    tvSignProgressText.setText("签名失败：" + e.getMessage());
                    toast("签名失败：" + e.getMessage());
                    appendLog("error", "APK 签名失败：" + e.getMessage());
                });
            }
        });
    }

    private void resetSign() {
        signedFile = null;
        signedFileName = "";
        signResult.setVisibility(View.GONE);
        signShellBox.setVisibility(View.GONE);
        signInstallProgress.setVisibility(View.GONE);
        signInstallProgressBar.setProgress(0);
        signProgress.setVisibility(View.GONE);
        signProgressBar.setProgress(0);
        btnLaunchSigned.setVisibility(View.GONE);
        signLaunchBox.setVisibility(View.GONE);
        renderSign();
        renderDeps();
    }

    private void installSignedApk() {
        if (signedFile == null) {
            toast("请先完成签名");
            return;
        }
        if (!adbManager.isConnected()) {
            toast("请先连接车机");
            appendLog("warn", "安装签名包需要已连接的车机");
            return;
        }
        signShellBox.setVisibility(View.VISIBLE);
        signInstallProgress.setVisibility(View.VISIBLE);
        signInstallProgressBar.setProgress(20);
        tvSignInstallProgressText.setText("车机 shell 已连通，正在推送 " + signedFileName + " 到车机…");
        btnInstallSigned.setEnabled(false);
        submitWorker(() -> {
            final boolean ok = adbManager.installApk(signedFile.getAbsolutePath(),
                    "ci_sign_" + System.currentTimeMillis() + ".apk", signApkPkg);
            postUi(() -> {
                btnInstallSigned.setEnabled(true);
                signInstallProgressBar.setProgress(100);
                tvSignInstallProgressText.setText(ok ? "安装成功" : "安装失败，请查看日志");
                if (ok) {
                    installedPkgs.add(signApkPkg);
                    renderCloudList();
                    toast("签名包已安装到车机");
                    appendLog("签名包安装完成：" + signedFileName);
                    btnLaunchSigned.setVisibility(View.VISIBLE);
                } else {
                    toast("安装失败");
                    appendLog("error", "签名包安装失败：" + signedFileName);
                }
            });
        });
    }

    // ==================== 底部面板 ====================

    private BottomSheetDialog openSheet(String title, View content, String note) {
        BottomSheetDialog dialog = new BottomSheetDialog(this);
        View view = LayoutInflater.from(this).inflate(R.layout.sheet_container, null, false);
        ((TextView) view.findViewById(R.id.tvSheetTitle)).setText(title);
        if (content != null) {
            ((LinearLayout) view.findViewById(R.id.sheetBody)).addView(content);
        }
        if (note != null) {
            TextView noteView = view.findViewById(R.id.tvSheetNote);
            noteView.setVisibility(View.VISIBLE);
            noteView.setText(note);
        }
        dialog.setContentView(view);
        dialog.show();
        return dialog;
    }

    /**
     * 更新说明专用弹窗：正文可滚动，【小节】自动加粗。
     * 普通弹窗仍走 openSheet（说明在按钮下方且不滚动，不适合长文案）。
     */
    private BottomSheetDialog openNoteSheet(String title, String note) {
        BottomSheetDialog dialog = new BottomSheetDialog(this);
        View view = LayoutInflater.from(this).inflate(R.layout.sheet_note, null, false);
        ((TextView) view.findViewById(R.id.tvSheetTitle)).setText(title);

        ScrollView scroll = view.findViewById(R.id.svSheetNote);
        TextView noteView = view.findViewById(R.id.tvSheetNote);
        boolean hasNote = note != null && !note.trim().isEmpty();
        if (!hasNote) {
            scroll.setVisibility(View.GONE);
        } else {
            noteView.setText(emphasizeSections(note.trim()));
            // 说明再长也不超过屏高的一半，保证下面的按钮始终可见
            final int maxHeight = (int) (getResources().getDisplayMetrics().heightPixels * 0.5f);
            noteView.post(() -> {
                if (noteView.getHeight() > maxHeight) {
                    ViewGroup.LayoutParams lp = scroll.getLayoutParams();
                    lp.height = maxHeight;
                    scroll.setLayoutParams(lp);
                }
            });
        }

        dialog.setContentView(view);
        dialog.show();
        return dialog;
    }

    /** 把【小节标题】整段加粗，让更新说明有层次 */
    private CharSequence emphasizeSections(String text) {
        SpannableString span = new SpannableString(text);
        Matcher m = Pattern.compile("【[^】]{1,14}】").matcher(span);
        while (m.find()) {
            span.setSpan(new StyleSpan(Typeface.BOLD), m.start(), m.end(),
                    Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        return span;
    }

    private LinearLayout sheetBody(BottomSheetDialog dialog) {
        View view = dialog.findViewById(R.id.sheetBody);
        return view instanceof LinearLayout ? (LinearLayout) view : null;
    }

    private void addSheetAction(BottomSheetDialog dialog, String text, boolean primary,
                                View.OnClickListener listener) {
        LinearLayout actions = dialog.findViewById(R.id.sheetActions);
        if (actions == null) return;
        MaterialButton button = (MaterialButton) LayoutInflater.from(this)
                .inflate(R.layout.item_sheet_action, actions, false);
        button.setText(text);
        if (primary) {
            button.setBackgroundTintList(ColorStateList.valueOf(getColor(R.color.primary)));
            button.setTextColor(getColor(android.R.color.white));
            button.setStrokeWidth(0);
        }
        button.setOnClickListener(listener);
        actions.addView(button);
    }

    private View buildSheetAction(String title, String sub, View.OnClickListener listener) {
        View row = LayoutInflater.from(this).inflate(R.layout.item_device, null, false);
        ((TextView) row.findViewById(R.id.tvDeviceName)).setText(title);
        ((TextView) row.findViewById(R.id.tvDeviceSub)).setText(sub);
        row.setOnClickListener(listener);
        return row;
    }

    // ==================== 工具 ====================

    private void toast(String msg) {
        Toast.makeText(this, msg, Toast.LENGTH_SHORT).show();
    }

    private void openUrl(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            toast("无法打开链接");
            appendLog("warn", "打开链接失败：" + e.getMessage());
        }
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }

    private static String formatSize(long bytes) {
        if (bytes <= 0) return "0B";
        if (bytes < 1024) return bytes + "B";
        if (bytes < 1024 * 1024) return String.format(Locale.US, "%.1fKB", bytes / 1024.0);
        if (bytes < 1024L * 1024 * 1024) return String.format(Locale.US, "%.1fMB", bytes / 1048576.0);
        return String.format(Locale.US, "%.2fGB", bytes / 1073741824.0);
    }

    private static final class LogItem {
        final String time;
        final String level;
        final String text;

        LogItem(String time, String level, String text) {
            this.time = time;
            this.level = level;
            this.text = text;
        }
    }

    /** 导航菜单行里的图标与文字 */
    private static final class ImageViewHolder {
        final android.widget.ImageView icon;
        final TextView text;

        ImageViewHolder(View row) {
            icon = row.findViewById(R.id.navIcon);
            text = row.findViewById(R.id.navText);
        }
    }
}
