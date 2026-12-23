(function () {
  'use strict';

  /* 车机 shell 凭据：真实默认密码只存在于工程 AdbManager.java 的常量里，
     原型不落地明文；这里只保留「默认 / 已自定义」的演示状态。 */
  var SHELL_PWD = '<DEFAULT_SHELL_PWD>';

  var PLATFORMS = [
    {
      id: 'wt', name: '梧桐', prefix: 'wt', serial: 'ddb66eefd98476f3',
      models: '2020-2022 款 UNI-T、二代 / 三代 CS75PLUS、CS55PLUS、23 款 CS85'
    },
    {
      id: 'fy', name: '飞鱼', prefix: 'fy', serial: 'd42599c0446bdafc',
      models: 'UNI-K、UNI-V、二代 / 三代 CS55PLUS、锐程PLUS、锐程CC、22-25 款逸动PLUS、22-23 款 CS75 蓝鲸版、22-23 款 CS35PLUS、逸达、启源 A05 / A06 / Q05、二代 UNI-T'
    },
    {
      id: 'cs75p', name: '一代 CS75P', prefix: 'cs75p', serial: '91ee0710f45b5e2e',
      models: '仅一代 CS75PLUS'
    }
  ];

  /* 签名页额外提供的自定义平台：序列号由使用者填写 */
  var CUSTOM_PLATFORM = {
    id: 'custom', name: '自定义', prefix: 'custom', serial: '',
    models: '自行填写证书序列号'
  };
  var SIGN_PLATFORMS = PLATFORMS.concat([CUSTOM_PLATFORM]);

  var APPS = [
    { id: 'diplay-jyj', key: 'DiPlay-jyj', name: 'DiPlay 九月季', pkg: 'com.shihab.diplay.hudtest', ver: '0.2.31-hud-test', size: '19.8 MB' },
    { id: 'diplay-fxb', key: 'DiPlay-fxb', name: 'DiPlay 发行版', pkg: 'com.shihab.diplay', ver: '0.2.22', size: '18.3 MB' },
    { id: 'carup', key: 'CarUp', name: 'CarUp', pkg: 'com.carup.car', ver: '5.0', size: '5.8 MB' },
    { id: 'carlink', key: 'carlink', name: 'Carlink 互联', pkg: 'com.wt.phonelink', ver: '1.0.9.x', size: '8.0 MB' },
    { id: 'openhc', key: 'OpenHC', name: 'OpenHC 互联', pkg: 'io.github.gcbond.openhc', ver: '0.3.0', size: '11.0 MB' },
    { id: 'auto', key: 'Auto', name: 'Auto 导航（高德）', pkg: 'com.autonavi.amapauto', ver: '9.5.0.600013', size: '156.8 MB' },
    { id: 'baidu', key: 'BaiduMap', name: '百度地图车机版', pkg: 'com.baidu.naviauto', ver: '22.1.3', size: '157.0 MB' },
    { id: 'qsmusic', key: 'qsmusic', name: 'QSMusic 汽水音乐', pkg: 'com.luna.music.car', ver: '1.0.9', size: '37.2 MB' },
    { id: 'qqmusiccar', key: 'qqmusiccar', name: 'QQ音乐车机版', pkg: 'com.tencent.qqmusiccar', ver: '3.16.0.2', size: '82.5 MB' },
    { id: 'xbq', key: 'xbq', name: '悬浮球', pkg: 'com.shere.assistivetouch', ver: '4.6.1', size: '4.4 MB' },
    { id: 'qing', key: '氢桌面', name: '氢桌面', pkg: 'com.mcar.auto', ver: '1.3.2.1', size: '12.9 MB' }
  ];

  var SYSTEM_APPS = [
    { name: '设置', pkg: 'com.android.settings', ver: '11' },
    { name: '系统桌面', pkg: 'com.android.launcher3', ver: '11' },
    { name: '时钟', pkg: 'com.android.deskclock', ver: '6.1' }
  ];

  var INSTALLED_SEED = ['diplay-jyj', 'carup', 'openhc', 'qqmusiccar', 'xbq'];

  var LOCAL_APKS = [
    { file: 'DiPlay-jyj-0.2.31.apk', appName: 'DiPlay-jyj', name: 'DiPlay 九月季', pkg: 'com.shihab.diplay.hudtest', ver: '0.2.31', size: '19.8 MB' },
    { file: 'DiPlayStore-1.0.0.apk', appName: 'DiPlayStore', name: 'DiPlay 工具箱', pkg: 'com.shihab.diplay.toolbox', ver: '1.0.0', size: '12.4 MB' },
    { file: 'QSMusic-1.0.9.apk', appName: 'QSMusic', name: 'QSMusic 汽水音乐', pkg: 'com.luna.music.car', ver: '1.0.9', size: '37.2 MB' }
  ];

  var DEVICES = [
    { id: 'caru1', name: 'CarU1', ip: '0B8B:2D2D', sub: 'USB 调试已授权 · 点击连接' },
    { id: 'caru2', name: 'CarU2', ip: '18D1:4C40', sub: 'USB 调试已授权 · 点击连接' },
    { id: 'self', name: '本机', ip: '10.188.151.146:5555', sub: '点击连接本机 · 长按复制 IP' }
  ];

  /* 演示用：搜索同一局域网下开着同一端口的设备 */
  var LAN_HITS = [
    { ip: '192.168.1.108', model: 'CarU1', port: 5555 },
    { ip: '192.168.1.137', model: 'CS75PLUS 车机', port: 5555 }
  ];

  /* 演示用：检查更新读到的远程清单 */
  var APP_VERSION = '1.1';
  var APP_VERSION_CODE = 11;
  var APP_UPDATE = {
    version: '1.2',
    versionCode: 12,
    size: '9.8 MB',
    notes: [
      '1. 修复选择 APK 后无法再次选择的问题',
      '2. 无线连接支持搜索同一局域网下的设备',
      '3. 签名平台新增自定义，可自行填写证书序列号',
      '4. 云端应用授权改为云端名单校验',
      '5. 关于页新增检查更新与免责声明'
    ]
  };

  /* 本版本更新内容：与工程 strings.xml 的 app_changelog 一致 */
  var APP_CHANGELOG = [
    '1. 修复选择 APK 后无法再次选择的问题，新增「重新选择」',
    '2. 无线连接新增「搜索局域网设备」，可扫描同一局域网下开着同一端口的车机',
    '3. 签名平台新增「自定义」，可自行填写 1-32 位十六进制证书序列号',
    '4. 云端应用授权改为云端名单校验：16 位授权码 + 本机设备码，支持到期与失效提示',
    '5. 新增版本更新：启动自动检查并在有新版本时弹提醒，关于页可手动「检查更新」',
    '6. 关于页新增免责声明，版本行可点「更新内容」查看本版本变更',
    '7. 新增「教程」板块，第 1 步说明用双公头数据线 + OTG 转接头连接车机'
  ];

  /* 免责声明：与工程 strings.xml 的 app_disclaimer 一致；关于页卡片与首次打开弹层共用同一份 */
  var APP_DISCLAIMER = [
    '本工具用于在自有车机上安装应用，安装过程需要用户本人确认授权，并承担使用风险。',
    '一、本工具只做安装包推送与安装，不修改、不破解车机系统，也不提供任何第三方应用的下载与破解服务。',
    '二、通过本工具安装的应用由用户自行选择，由此引发的兼容问题、功能异常或行车安全风险，由使用者自行承担。',
    '三、本工具不收集、不上传任何个人信息，诊断日志仅保存在本机，可随时在日志页清除。',
    '四、本工具为自主实现，界面、配色与素材均为自有，未包含任何第三方应用的设计、代码或素材。'
  ];

  /* 云端授权：与发码工具 DiPlayKeyGen 同一套「云端名单 + 16 位授权码」模型。
     名单地址 https://assets.example.invalid/diplay/apk/licenses.json，
     键是 normalize 后的 12 位设备码，值含 key（16 位授权码）、expire（yyyy-MM-dd，空串为永久）、note。
     激活必须联网：拉名单 → Ed25519 验签 → 找本机 → 比对授权码 → 检查到期日；
     激活后整份签名名单缓存本机，断网也能启动。 */
  var LICENSE = {
    deviceCode: 'GY3W-7B4J-PT30',
    buyUrl: 'https://www.example.invalid/',
    listUrl: 'https://assets.example.invalid/diplay/apk/licenses.json',
    list: {
      'GY3W7B4JPT30': { key: 'K7M2Q9X4V8BN3R5T', expire: '', note: '演示账号' },
      'AB12CD34EF56': { key: 'P3W8N6Y2H4JM7Q9R', expire: '2027-06-30', note: '' }
    }
  };

  /* 无线 ADB 的实际下发指令：与工程 AdbManager.enableWifiAdb 一致 */
  var WIFI_ADB_COMMANDS = [
    { c: 'getprop dhcp.wlan0.ipaddress', o: '# 读取车机无线网卡 IP' },
    { c: 'setprop service.adb.tcp.port 5555', o: '# 打开无线调试端口' },
    { c: 'stop adbd; start adbd', o: '# 重启 adbd，会断开当前 USB 连接' }
  ];

  var TERMINAL_REPLIES = {
    'help': '可用命令（演示）：\n  pm list packages   查看车机已安装应用\n  df -h              查看存储空间\n  ls /sdcard         查看外部存储\n  am start <包名>    启动车机应用\n  clear              清空终端',
    'pm list packages': 'package:com.shihab.diplay.hudtest\npackage:com.carup.car\npackage:io.github.gcbond.openhc\npackage:com.tencent.qqmusiccar\npackage:com.shere.assistivetouch',
    'df -h': '/dev/block/dm-9     1.8G   512M   1.3G   28%   /data\n/dev/block/dm-11   16.0G   4.2G  11.8G   26%   /sdcard',
    'ls /sdcard': 'Android\nDownload\nMovies\nMusic\nPictures\nDiPlay',
    'clear': null
  };

  var LOG_SEED = [
    ['10:20:58', 'info', '车机直装助手启动，等待 USB 设备接入'],
    ['10:21:02', 'info', '检测到 USB 设备 CarU1（0B8B:2D2D）'],
    ['10:21:04', 'info', 'ADB 连接成功，设备端 Android 11'],
    ['10:21:05', 'warn', '无线 ADB 未开启，如需 WiFi 连接请先执行开启无线 ADB'],
    ['10:21:09', 'info', '云端清单校验通过，共 11 个应用'],
    ['10:21:12', 'error', '读取车机 /data 分区剩余空间失败，已回退到 df -h 结果']
  ];

  var PAGES = ['mobile-home', 'mobile-cloud', 'mobile-apps', 'mobile-terminal', 'mobile-log', 'mobile-sign', 'mobile-guide', 'mobile-about'];

  var state = {
    page: 'mobile-home',
    connected: false,
    device: null,
    platform: 'wt',
    cloudUnlocked: false,
    licenseCode: '',
    licenseExpire: 0,
    showAllApps: false,
    installed: INSTALLED_SEED.slice(),
    selectedApk: null,
    installing: false,
    shellPassword: SHELL_PWD,
    shellPasswordCustom: false,
    signApk: null,
    signPlatform: 'wt',
    signing: false,
    signedFile: '',
    signInstalling: false,
    pendingDeviceSheet: false,
    logs: LOG_SEED.map(function (row) { return { time: row[0], level: row[1], text: row[2] }; }),
    terminal: []
  };

  var el = {};
  function $(id) { return document.getElementById(id); }

  function esc(value) {
    return String(value).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function platformById(id) {
    return PLATFORMS.filter(function (p) { return p.id === id; })[0] || PLATFORMS[0];
  }

  function signPlatformById(id) {
    return SIGN_PLATFORMS.filter(function (p) { return p.id === id; })[0] || SIGN_PLATFORMS[0];
  }

  function isInstalled(appId) { return state.installed.indexOf(appId) >= 0; }

  function appById(appId) {
    return APPS.filter(function (a) { return a.id === appId; })[0];
  }

  /* ---------------- routing ---------------- */

  function pageFromHash() {
    var id = (location.hash || '').replace('#', '').trim();
    return PAGES.indexOf(id) >= 0 ? id : 'mobile-home';
  }

  function go(id) {
    if (!el.dialog.hidden) { closeDialog(); }
    if (location.hash === '#' + id) { render(); return; }
    location.hash = '#' + id;
  }

  function render() {
    var page = pageFromHash();
    state.page = page;

    Array.prototype.forEach.call(document.querySelectorAll('.view'), function (view) {
      view.hidden = view.getAttribute('data-page') !== page;
    });
    Array.prototype.forEach.call(document.querySelectorAll('.navmenu-item'), function (item) {
      item.classList.toggle('is-active', item.getAttribute('data-target') === page);
    });

    el.content.scrollTop = 0;
    renderConnBar();
    renderCloudPlatSelect();
    renderDevices();
    renderConnection();
    renderCloudLock();
    renderCloudApps();
    renderApps();
    renderLogs();
    renderTerminal();
    renderApk();
    renderSign();
    renderAbout();
    renderDeps();

    if (state.pendingDeviceSheet) {
      state.pendingDeviceSheet = false;
      openDeviceSheet();
    }
  }

  /* ---------------- rendering ---------------- */

  function renderConnBar() {
    var on = state.connected && state.device;
    el.connbar.classList.toggle('is-online', !!on);
    el.connText.textContent = on
      ? '已连接 ' + state.device.name + ' · ' + state.device.ip + ' · Android 11'
      : '未连接车机';
    el.connAction.textContent = on ? '切换设备' : '去连接';
  }

  /* 依赖关系：把每个板块的前置条件显式写在界面上 */
  function depText(kind) {
    var missing = [];
    if (kind === 'install') {
      if (!state.connected) { missing.push('连接车机'); }
      if (!state.selectedApk) { missing.push('选择安装包'); }
      return missing.length
        ? '依赖：需要' + missing.join(' · ')
        : '依赖已满足：' + state.device.name + ' · 可直接安装';
    }
    if (kind === 'cloud') {
      if (!state.connected) { missing.push('连接车机'); }
      if (!state.cloudUnlocked) { missing.push('激活云端'); }
      return missing.length
        ? '依赖：需要' + missing.join(' · ')
        : '依赖已满足：可直接安装云端应用';
    }
    if (kind === 'apps') {
      if (!state.connected) { missing.push('连接车机'); }
      return missing.length
        ? '依赖：需要' + missing.join(' · ')
        : '依赖已满足：' + state.device.name + ' · Android 11';
    }
    if (kind === 'sign') {
      if (!state.signApk) { missing.push('选择安装包'); }
      if (!state.connected) { missing.push('连接车机（安装签名包时）'); }
      return missing.length
        ? '依赖：需要' + missing.join(' · ')
        : '依赖已满足：可签名，签名后可直接装到车机';
    }
    return '';
  }

  function renderDeps() {
    [['depInstall', 'install'], ['depCloud', 'cloud'], ['depApps', 'apps'], ['depSign', 'sign']]
      .forEach(function (pair) {
        var node = el[pair[0]];
        if (!node) { return; }
        var text = depText(pair[1]);
        node.textContent = text;
        node.classList.toggle('is-ready', text.indexOf('依赖已满足') === 0);
      });
  }

  function renderCloudPlatSelect() {
    var current = platformById(state.platform);
    el.cloudPlatName.textContent = current.name;
    el.cloudPlatModels.textContent = '适用车型：' + current.models;
    el.cloudPlatOptions.innerHTML = PLATFORMS.map(function (p) {
      var on = p.id === state.platform;
      return '<li class="sel-option" role="option" aria-selected="' + (on ? 'true' : 'false') + '" data-cloud-platform="' + p.id + '">' +
        '<span class="sel-opt-name">' + esc(p.name) + '</span>' +
        '<span class="sel-opt-models">适用车型：' + esc(p.models) + '</span>' +
        '</li>';
    }).join('');
  }

  function openCloudPlatSelect() {
    el.cloudPlatOptions.hidden = false;
    el.cloudPlatTrigger.setAttribute('aria-expanded', 'true');
  }

  function closeCloudPlatSelect() {
    el.cloudPlatOptions.hidden = true;
    el.cloudPlatTrigger.setAttribute('aria-expanded', 'false');
  }

  function deviceRowsHtml() {
    return DEVICES.map(function (d) {
      var on = state.connected && state.device && state.device.id === d.id;
      return '<li>' +
        '<button class="device-row' + (on ? ' is-connected' : '') + '" type="button" data-device="' + d.id + '">' +
        '<span class="device-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="6.6" y="2.8" width="10.8" height="18.4" rx="2.4"></rect><path d="M10.4 5.4h3.2"></path><path d="M10.8 18.2h2.4"></path></svg></span>' +
        '<span class="device-main">' +
        '<span class="device-name">' + esc(d.name) + '<span class="device-ip">' + esc(d.ip) + '</span></span>' +
        '<span class="device-sub">' + (on ? '已连接 · Android 11' : esc(d.sub)) + '</span>' +
        '</span>' +
        '<span class="device-trailing" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M13.4 2.6L5.6 13.4h5.2l-1.2 8 8-11h-5.4z"></path></svg></span>' +
        '</button></li>';
    }).join('');
  }

  function renderDevices() {
    if (!el.deviceList) { return; }
    el.deviceList.innerHTML = deviceRowsHtml();
  }

  function renderConnection() {
    var on = state.connected && state.device;
    el.devicePanelState.textContent = on ? state.device.name : '设备列表';
    el.devicePanelState.parentNode.classList.toggle('is-online', !!on);
    el.terminalSub.textContent = on
      ? 'adb shell · ' + state.device.name + '（Android 11）'
      : 'adb shell · 等待连接车机';
  }

  function renderCloudLock() {
    var unlocked = state.cloudUnlocked;
    el.cloudLockChip.textContent = unlocked ? '已授权' : '未授权';
    el.cloudLockChip.classList.toggle('is-locked', !unlocked);
    el.cloudLockChip.classList.toggle('is-open', unlocked);
    el.cloudLockBanner.classList.toggle('is-open', unlocked);
    el.cloudLockBanner.querySelector('span').textContent = unlocked
      ? '云端应用已授权，可直接安装'
      : '云端应用需授权后使用';
    el.btnUnlock.hidden = unlocked;
  }

  function renderAbout() {
    el.aboutLicense.textContent = licenseStatusText();
    el.aboutDeviceCode.textContent = LICENSE.deviceCode;
    $('about-version-num').textContent = APP_VERSION;
    $('about-disclaimer').innerHTML = APP_DISCLAIMER.map(function (line) {
      return '<p>' + esc(line) + '</p>';
    }).join('');
    el.aboutPlats.innerHTML = PLATFORMS.map(function (p) {
      return '<li><strong>' + esc(p.name) + '</strong><span>' + esc(p.models) + '</span></li>';
    }).join('');
  }

  function licenseStatusText() {
    if (!state.licenseCode) { return '未授权'; }
    if (state.licenseExpire === 0) { return '永久授权'; }
    var d = new Date(state.licenseExpire);
    return '有效期至 ' + d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }

  function pad2(n) { return (n < 10 ? '0' : '') + n; }

  function appRow(app, opts) {
    var options = opts || {};
    var installed = isInstalled(app.id);
    var actions = installed
      ? '<button class="btn tiny soft" type="button" data-action="launch" data-app="' + app.id + '">启动</button>'
      : '<button class="btn tiny primary" type="button" data-action="install" data-app="' + app.id + '">安装</button>' +
        '<button class="btn tiny ghost" type="button" data-action="launch" data-app="' + app.id + '">启动</button>';
    var badge = installed ? '<span class="badge">已安装</span>' : '';
    var meta = '版本 ' + esc(app.ver) + ' · 大小 ' + esc(app.size);
    // 云端应用只展示名称、版本和大小，不显示包名与文件名
    var pkgLine = options.compact ? '' : '<span class="pkg">' + esc(app.pkg) + '</span>';
    return '<li class="app-row' + (options.locked ? ' is-locked' : '') + '" data-app="' + app.id + '">' +
      '<span class="app-icon" aria-hidden="true">' + esc(app.name.charAt(0)) + '</span>' +
      '<span class="app-info"><strong>' + esc(app.name) + badge + '</strong>' +
      pkgLine +
      '<span>' + meta + '</span></span>' +
      '<span class="app-actions">' + actions + '</span></li>';
  }

  function renderCloudApps() {
    el.cloudApps.innerHTML = APPS.map(function (app) {
      return appRow(app, { compact: true, locked: !state.cloudUnlocked });
    }).join('');
  }

  function renderApps() {
    var third = APPS.filter(function (app) { return isInstalled(app.id); });
    var rows = third.map(function (app) {
      return '<li class="app-row" data-app="' + app.id + '">' +
        '<span class="app-icon" aria-hidden="true">' + esc(app.name.charAt(0)) + '</span>' +
        '<span class="app-info"><strong>' + esc(app.name) + '<span class="badge">已安装</span></strong>' +
        '<span class="pkg">' + esc(app.pkg) + '</span>' +
        '<span>' + esc(app.ver) + ' · ' + esc(app.size) + '</span></span>' +
        '<span class="app-actions">' +
        '<button class="btn tiny soft" type="button" data-action="launch" data-app="' + app.id + '">启动</button>' +
        '<button class="btn tiny ghost" type="button" data-action="uninstall" data-app="' + app.id + '">卸载</button>' +
        '</span></li>';
    });

    if (state.showAllApps) {
      rows = rows.concat(SYSTEM_APPS.map(function (app) {
        return '<li class="app-row" data-app="' + esc(app.pkg) + '">' +
          '<span class="app-icon" aria-hidden="true">' + esc(app.name.charAt(0)) + '</span>' +
          '<span class="app-info"><strong>' + esc(app.name) + '<span class="badge">系统应用</span></strong>' +
          '<span class="pkg">' + esc(app.pkg) + '</span>' +
          '<span>版本 ' + esc(app.ver) + '</span></span>' +
          '<span class="app-actions">' +
          '<button class="btn tiny soft" type="button" data-action="launch" data-app="' + esc(app.pkg) + '">启动</button>' +
          '</span></li>';
      }));
    }

    el.appsCount.textContent = '车机已安装 ' + (state.showAllApps ? rows.length : third.length) + ' 个应用';
    el.appsScope.textContent = state.showAllApps ? '全部' : '第三方';
    el.appsInstalledList.innerHTML = rows.length
      ? rows.join('')
      : '<li class="empty">车机暂无已安装应用</li>';
  }

  function renderLogs() {
    el.logCount.textContent = '共 ' + state.logs.length + ' 条';
    el.logList.innerHTML = state.logs.length
      ? state.logs.map(function (item) {
        return '<li class="log-item ' + item.level + '"><span class="log-time">' + esc(item.time) + '</span>' +
          '<span class="log-text">' + esc(item.text) + '</span></li>';
      }).join('')
      : '<li class="empty">暂无日志记录</li>';
  }

  function renderTerminal() {
    el.terminalOut.innerHTML = state.terminal.map(function (line) {
      if (line.kind === 'cmd') { return '<div class="cmd">$ ' + esc(line.text) + '</div>'; }
      if (line.kind === 'auth') { return '<div class="auth">' + esc(line.text) + '</div>'; }
      if (line.kind === 'ok') { return '<div class="ok">' + esc(line.text) + '</div>'; }
      if (line.kind === 'warn') { return '<div class="warn">' + esc(line.text) + '</div>'; }
      return '<div>' + esc(line.text) + '</div>';
    }).join('');
    el.terminalOut.scrollTop = el.terminalOut.scrollHeight;
  }

  function renderApk() {
    renderShellPassword();
    el.apkLaunchRow.hidden = true;
    el.apkLaunchBox.hidden = true;
    if (!state.selectedApk) {
      el.apkDetail.hidden = true;
      el.btnInstallApk.hidden = true;
      el.btnPickApk.textContent = '选择 APK';
      el.btnPickApk.hidden = false;
      el.btnGotoSign.hidden = true;
      return;
    }
    el.apkDetail.hidden = false;
    el.apkName.textContent = state.selectedApk.name;
    el.apkPkg.textContent = state.selectedApk.pkg;
    el.apkVer.textContent = '版本 ' + state.selectedApk.ver;
    el.apkSize.textContent = state.selectedApk.size;
    el.btnInstallApk.hidden = false;
    el.btnPickApk.textContent = '重新选择';
    el.btnPickApk.hidden = false;
    el.btnGotoSign.hidden = false;
  }

  function renderShellPassword() {
    var text = state.shellPasswordCustom ? '已自定义' : '默认';
    el.shellPwdValue.textContent = text;
    el.signShellPwdValue.textContent = text;
  }

  function renderSign() {
    var apk = state.signApk;
    el.signApkDetail.hidden = !apk;
    el.btnSignStart.hidden = !apk;
    el.btnPickSignApk.textContent = apk ? '重新选择' : '选择 APK';
    el.btnPickSignApk.hidden = false;
    if (apk) {
      el.signApkName.textContent = apk.name;
      el.signApkPkg.textContent = apk.pkg;
      el.signApkVer.textContent = '版本 ' + apk.ver;
      el.signApkSize.textContent = apk.size;
    }
    el.signResult.hidden = !state.signedFile;
    if (state.signedFile) {
      el.signResultFile.textContent = state.signedFile;
    }
    renderPlatSelect();
  }

  function renderPlatSelect() {
    var current = signPlatformById(state.signPlatform);
    el.platName.textContent = current.name;
    el.platModels.textContent = '适用车型：' + current.models;
    el.platOptions.innerHTML = SIGN_PLATFORMS.map(function (p) {
      var on = p.id === state.signPlatform;
      return '<li class="sel-option" role="option" aria-selected="' + (on ? 'true' : 'false') + '" data-sign-platform="' + p.id + '">' +
        '<span class="sel-opt-name">' + esc(p.name) + '</span>' +
        '<span class="sel-opt-models">适用车型：' + esc(p.models) + '</span>' +
        '</li>';
    }).join('');
    el.signCustomBox.hidden = current.id !== 'custom';
  }

  function openPlatSelect() {
    el.platOptions.hidden = false;
    el.platTrigger.setAttribute('aria-expanded', 'true');
  }

  function closePlatSelect() {
    el.platOptions.hidden = true;
    el.platTrigger.setAttribute('aria-expanded', 'false');
  }

  /* ---------------- dialog ---------------- */

  /* locked：必须点面板里的确认按钮才能关闭（点遮罩、ESC、右上关闭都无效） */
  var dialogLocked = false;

  function openDialog(opts) {
    var o = opts || {};
    if (toastTimer) { clearTimeout(toastTimer); }
    el.toast.hidden = true;
    dialogLocked = !!o.locked;
    $('dialog-close').hidden = dialogLocked;
    el.dialog.classList.toggle('sheet', o.mode === 'sheet');
    if (o.title) {
      el.dialogHead.hidden = false;
      el.dialogTitle.textContent = o.title;
    } else {
      el.dialogHead.hidden = true;
    }
    el.dialogBody.innerHTML = o.html || '';
    el.scrim.hidden = false;
    el.dialog.hidden = false;
    var focusable = el.dialog.querySelector('button, input');
    if (focusable) { focusable.focus(); }
  }

  function closeDialog() {
    if (dialogLocked) { return; }
    dialogLocked = false;
    $('dialog-close').hidden = false;
    el.scrim.hidden = true;
    el.dialog.hidden = true;
    el.dialogBody.innerHTML = '';
    el.deviceList = null;
  }

  function openWifiSheet() {
    var html =
      '<label class="field search"><span>IP</span><input id="wifi-ip" type="text" value="192.168.1.108" autocomplete="off"></label>' +
      '<label class="field search"><span>端口</span><input id="wifi-port" type="text" value="5555" autocomplete="off"></label>' +
      '<div class="sheet-list">' +
      '<button class="sheet-item" type="button" id="btn-wifi-scan"><span><strong>搜索局域网设备</strong>' +
      '<span>扫描本机所在网段同一端口的设备</span></span></button>' +
      '</div>' +
      '<div id="wifi-scan-result"></div>' +
      '<div class="sheet-actions"><button class="btn outline" type="button" data-close-dialog>取消</button>' +
      '<button class="btn primary" type="button" id="btn-wifi-connect">连接</button></div>' +
      '<p class="sheet-note">WiFi 连接需要车机已开启无线 ADB。可以直接填 IP，也可以搜索同一局域网下开着同一端口的设备。</p>';
    openDialog({ title: '无线连接', html: html, mode: 'sheet' });
  }

  function lanHitRowsHtml(hits) {
    return '<ul class="device-list">' + hits.map(function (h) {
      return '<li><button class="device-row" type="button" data-wifi-hit="' + esc(h.ip) + ':' + esc(h.port) + '">' +
        '<span class="device-main">' +
        '<span class="device-name">' + esc(h.model) + '<span class="device-ip">' + esc(h.ip) + '</span></span>' +
        '<span class="device-sub">端口 ' + esc(h.port) + ' · 点击连接</span>' +
        '</span>' +
        '<span class="device-trailing" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M13.4 2.6L5.6 13.4h5.2l-1.2 8 8-11h-5.4z"></path></svg></span>' +
        '</button></li>';
    }).join('') + '</ul>';
  }

  function searchLanDevices() {
    var box = $('wifi-scan-result');
    var port = $('wifi-port').value.trim() || '5555';
    if (!box) { return; }
    box.innerHTML = '<p class="sheet-note">正在搜索 192.168.1.0/24:' + esc(port) + ' …</p>';
    log('info', '开始搜索局域网设备，端口 ' + port);
    setTimeout(function () {
      var hits = LAN_HITS.filter(function (h) { return String(h.port) === port; });
      box.innerHTML = hits.length
        ? lanHitRowsHtml(hits)
        : '<p class="sheet-note">没有发现开着 ' + esc(port) + ' 端口的设备。</p>';
    }, 900);
  }

  function connectWifi(ip, port) {
    toast('正在连接 ' + ip + ':' + port + ' …');
    setTimeout(function () {
      state.device = { id: 'wifi', name: 'WiFi ' + ip, ip: ip + ':' + port, sub: '' };
      state.connected = true;
      renderDevices();
      renderConnection();
      renderConnBar();
      renderDeps();
      toast('WiFi 连接成功');
      log('info', '无线 ADB 连接成功：' + ip + ':' + port);
    }, 700);
  }

  function openChangelogSheet() {
    var html = APP_CHANGELOG.map(function (line) {
      return '<p class="sheet-note">' + esc(line) + '</p>';
    }).join('') +
      '<div class="sheet-actions"><button class="btn primary" type="button" data-close-dialog>知道了</button></div>';
    openDialog({ title: '版本 ' + APP_VERSION + ' 更新内容', html: html, mode: 'sheet' });
  }

  function openUpdateSheet() {
    var html =
      '<p class="sheet-note">新版本 ' + esc(APP_UPDATE.version) + ' · 安装包 ' + esc(APP_UPDATE.size) + '</p>' +
      APP_UPDATE.notes.map(function (line) {
        return '<p class="sheet-note">' + esc(line) + '</p>';
      }).join('') +
      '<div class="sheet-actions"><button class="btn outline" type="button" data-close-dialog>取消</button>' +
      '<button class="btn primary" type="button" id="btn-update-download">下载并安装</button></div>' +
      '<p class="sheet-note">下载完成后交给系统安装器安装；演示不会真实下载。</p>';
    openDialog({ title: '发现新版本', html: html, mode: 'sheet' });
  }

  function checkUpdate() {
    var status = $('update-status');
    status.textContent = '正在检查更新…';
    log('info', '开始检查应用更新');
    setTimeout(function () {
      if (APP_UPDATE.versionCode <= APP_VERSION_CODE) {
        status.textContent = '当前版本 ' + APP_VERSION + '，已是最新版本';
        toast('已是最新版本');
        return;
      }
      status.textContent = '发现新版本 ' + APP_UPDATE.version;
      openUpdateSheet();
    }, 700);
  }

  /* 启动后静默检查一次更新，有新版本才弹出提醒 */
  function autoCheckUpdate() {
    setTimeout(function () {
      if (APP_UPDATE.versionCode <= APP_VERSION_CODE) { return; }
      var status = $('update-status');
      if (status) { status.textContent = '发现新版本 ' + APP_UPDATE.version; }
      log('info', '启动检查：发现新版本 ' + APP_UPDATE.version);
      openUpdateSheet();
    }, 900);
  }

  /* ---------------- 首次打开的免费提示与免责声明 ---------------- */

  var FREE_NOTICE = '本工具箱基础功能免费，如付费购买请申请退款，欢迎关注抖音智能化小安';
  var DISCLAIMER_ACK_KEY = 'diplay_disclaimer_ack';

  function disclaimerAcked() {
    try { return window.localStorage.getItem(DISCLAIMER_ACK_KEY) === '1'; } catch (e) { return false; }
  }

  function openFreeNoticeSheet() {
    var html = '<p class="sheet-note">' + esc(FREE_NOTICE) + '</p>' +
      '<div class="sheet-actions"><button class="btn primary" type="button" id="btn-notice-ack">我已知晓</button></div>';
    openDialog({ title: '温馨提示', html: html, mode: 'sheet', locked: true });
  }

  function ackFreeNotice() {
    dialogLocked = false;
    closeDialog();
    log('info', '已确认免费提示');
    openDisclaimerSheet();
  }

  function openDisclaimerSheet() {
    var html = APP_DISCLAIMER.map(function (line) {
      return '<p class="sheet-note">' + esc(line) + '</p>';
    }).join('') +
      '<div class="sheet-actions"><button class="btn primary" type="button" id="btn-disclaimer-ack">我已知晓</button></div>';
    openDialog({ title: '免责声明', html: html, mode: 'sheet', locked: true });
  }

  function ackDisclaimer() {
    try { window.localStorage.setItem(DISCLAIMER_ACK_KEY, '1'); } catch (e) { /* 无痕模式下忽略 */ }
    dialogLocked = false;
    closeDialog();
    log('info', '已确认免责声明');
    autoCheckUpdate();
  }

  function downloadUpdate() {
    var status = $('update-status');
    var percent = 0;
    status.textContent = '正在下载 0%';
    log('info', '开始下载更新包 ' + APP_UPDATE.version);
    var timer = setInterval(function () {
      percent += 20;
      if (percent >= 100) {
        clearInterval(timer);
        status.textContent = '更新包已下载，请按系统提示完成安装';
        toast('更新包已下载完成');
        log('info', '更新包下载完成：' + APP_UPDATE.version);
        return;
      }
      status.textContent = '正在下载 ' + percent + '%';
    }, 300);
  }

  function openApkSheet() {
    var html = '<div class="sheet-list">' + LOCAL_APKS.map(function (apk, index) {
      return '<button class="sheet-item" type="button" data-apk="' + index + '"><span><strong>' + esc(apk.file) + '</strong>' +
        '<span>' + esc(apk.pkg) + ' · ' + esc(apk.ver) + ' · ' + esc(apk.size) + '</span></span></button>';
    }).join('') + '</div><p class="sheet-note">演示用文件列表，模拟系统文件选择器返回结果。</p>';
    openDialog({ title: '选择 APK', html: html, mode: 'sheet' });
  }

  function openShareSheet() {
    var html = '<div class="sheet-list">' +
      '<button class="sheet-item" type="button" data-share="copy"><span><strong>复制日志内容</strong><span>复制到剪贴板（演示）</span></span></button>' +
      '<button class="sheet-item" type="button" data-share="wecom"><span><strong>分享到企业微信</strong><span>调用系统分享面板（演示）</span></span></button>' +
      '<button class="sheet-item" type="button" data-share="file"><span><strong>导出为文件</strong><span>保存到手机（演示）</span></span></button>' +
      '</div>';
    openDialog({ title: '分享日志', html: html, mode: 'sheet' });
  }

  function openUninstallSheet(appId) {
    var app = appById(appId);
    if (!app) { return; }
    var html = '<p class="sheet-note">将卸载车机上的「' + esc(app.name) + '」，卸载后可从云端重新安装。</p>' +
      '<div class="sheet-actions"><button class="btn outline" type="button" data-close-dialog>取消</button>' +
      '<button class="btn primary" type="button" id="btn-confirm-uninstall" data-app="' + app.id + '">确认卸载</button></div>';
    openDialog({ title: '卸载应用', html: html, mode: 'sheet' });
  }

  function openShellPwdSheet() {
    var html =
      '<label class="field search"><span>密码</span><input id="shell-pwd-input" type="password" placeholder="留空则继续使用默认密码" autocomplete="off"></label>' +
      '<div class="sheet-actions"><button class="btn outline" type="button" id="btn-shell-pwd-default">恢复默认</button>' +
      '<button class="btn primary" type="button" id="btn-shell-pwd-save">保存</button></div>' +
      '<p class="sheet-note">默认密码已内置在安装包里，界面上不显示明文；只有车机改过密码时才需要在这里覆盖。安装推送、签名后安装与终端命令前会自动输入该密码，终端里以 ****** 显示。</p>';
    openDialog({ title: '车机 shell 密码', html: html, mode: 'sheet' });
  }

  function openDeviceSheet() {
    var html = '<ul class="device-list" id="device-list">' + deviceRowsHtml() + '</ul>' +
      '<div class="sheet-actions"><button class="btn outline" type="button" data-close-dialog>关闭</button></div>' +
      '<p class="sheet-note">用数据线把车机连到手机，在这里点选车机即可连接。</p>';
    openDialog({ title: '设备列表', html: html, mode: 'sheet' });
    el.deviceList = $('device-list');
  }

  function openWifiAdbSheet() {
    var html = '<div class="cmd-list">' + WIFI_ADB_COMMANDS.map(function (item) {
      return '<div class="c">$ ' + esc(item.c) + '</div><div class="o">' + esc(item.o) + '</div>';
    }).join('') + '</div>' +
      '<div class="sheet-actions"><button class="btn outline" type="button" data-close-dialog>取消</button>' +
      '<button class="btn primary" type="button" id="btn-wifi-adb-run">执行</button></div>' +
      '<p class="sheet-note">执行顺序与工程一致：先读车机 IP，再设置端口，最后重启 adbd。重启 adbd 会断开当前 USB 连接，随后请用无线方式重新连接。</p>';
    openDialog({ title: '开启无线 ADB', html: html, mode: 'sheet' });
  }

  function openUnlockSheet() {
    var html =
      '<div class="lic-code"><span class="lic-code-label">本机设备码（点一下复制）</span>' +
      '<span class="lic-code-value" id="lic-device-code">' + esc(LICENSE.deviceCode) + '</span></div>' +
      '<label class="field search"><span>授权码</span><input id="unlock-code" type="text" placeholder="XXXX-XXXX-XXXX-XXXX" autocomplete="off"></label>' +
      '<p class="lic-error" id="lic-error" hidden></p>' +
      '<div class="sheet-actions"><button class="btn outline" type="button" data-close-dialog>取消</button>' +
      '<button class="btn primary" type="button" id="btn-unlock-confirm">激活</button></div>' +
      '<ol class="lic-steps">' +
      '<li>把设备码发给作者换取 16 位授权码，授权码与本机绑定。</li>' +
      '<li>激活需要联网：拉取云端名单 → 验签 → 找本机 → 比对授权码 → 检查到期日。</li>' +
      '<li>激活后整份签名名单缓存本机，断网也能启动；云端删本机、换授权码或到期会锁回未授权。</li>' +
      '</ol>' +
      '<p class="sheet-note">演示授权码：K7M2-Q9X4-V8BN-3R5T（永久）</p>' +
      '<p class="sheet-note">获取授权：<a href="' + esc(LICENSE.buyUrl) + '" target="_blank" rel="noopener">' + esc(LICENSE.buyUrl) + '</a></p>';
    openDialog({ title: '激活云端应用', html: html, mode: 'sheet' });
  }

  /* 授权码与设备码都按同一套规则归一：大写、O→0、I/L→1、丢弃字母表外字符 */
  var LIC_ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
  function normalizeLic(value) {
    var out = '';
    String(value || '').toUpperCase().split('').forEach(function (ch) {
      if (ch === 'O') { ch = '0'; }
      if (ch === 'I' || ch === 'L') { ch = '1'; }
      if (LIC_ALPHABET.indexOf(ch) >= 0) { out += ch; }
    });
    return out;
  }

  /* 模拟「拉云端名单 → 验签 → 找本机 → 比对授权码 → 检查到期日」 */
  function verifyLicense(input) {
    var key = normalizeLic(input);
    if (!key) { return { error: '请输入授权码' }; }
    if (key.length !== 16) { return { error: '授权码应为 16 位' }; }
    var entry = LICENSE.list[normalizeLic(LICENSE.deviceCode)];
    if (!entry) { return { error: '云端授权名单里没有本机' }; }
    if (key !== normalizeLic(entry.key)) { return { error: '授权码与云端记录不一致' }; }
    var expire = entry.expire ? new Date(entry.expire + 'T23:59:59').getTime() : 0;
    if (expire && Date.now() > expire) { return { error: '该授权已过期' }; }
    return { error: null, expire: expire, expireText: entry.expire };
  }

  /* ---------------- nav menu ---------------- */

  function openNavMenu() {
    el.navmenu.hidden = false;
    el.btnNavmenu.setAttribute('aria-expanded', 'true');
  }

  function closeNavMenu() {
    el.navmenu.hidden = true;
    el.btnNavmenu.setAttribute('aria-expanded', 'false');
  }

  /* ---------------- toast ---------------- */

  var toastTimer = null;
  function toast(message) {
    el.toast.textContent = message;
    el.toast.hidden = false;
    if (toastTimer) { clearTimeout(toastTimer); }
    toastTimer = setTimeout(function () { el.toast.hidden = true; }, 1900);
  }

  function log(level, text) {
    var now = new Date();
    var time = ('0' + now.getHours()).slice(-2) + ':' + ('0' + now.getMinutes()).slice(-2) + ':' + ('0' + now.getSeconds()).slice(-2);
    state.logs.unshift({ time: time, level: level, text: text });
    renderLogs();
  }

  /* ---------------- dependency guard ---------------- */

  function needConnection(action) {
    if (state.connected && state.device) { return true; }
    toast('请先连接车机后再' + action);
    log('warn', '操作被拦截：' + action + ' 需要已连接的车机');
    return false;
  }

  /* ---------------- actions ---------------- */

  function installCloudApp(appId) {
    var app = appById(appId);
    if (!app || isInstalled(appId)) { return; }
    if (!state.cloudUnlocked) {
      toast('云端应用需激活后使用');
      openUnlockSheet();
      return;
    }
    if (!needConnection('安装云端应用')) { return; }
    toast('正在安装 ' + app.name + ' …');
    setTimeout(function () {
      state.installed.push(appId);
      renderApps();
      renderCloudApps();
      toast(app.name + ' 安装成功');
      log('info', '云端安装完成：' + app.pkg + ' ' + app.ver);
    }, 900);
  }

  function launchApp(appId) {
    var app = appById(appId);
    if (!app) { toast('已发送启动指令：' + appId); return; }
    if (!needConnection('启动车机应用')) { return; }
    toast('已发送启动指令：' + app.pkg);
    log('info', '发送启动指令：' + app.pkg);
  }

  function sendCommand(raw) {
    var command = (raw || '').trim();
    if (!command) { return; }
    if (!needConnection('使用终端')) { return; }
    state.terminal.push({ kind: 'cmd', text: command });
    state.terminal.push({ kind: 'auth', text: 'Password: ******' });
    if (command === 'clear') {
      state.terminal = [];
    } else if (TERMINAL_REPLIES[command] !== undefined) {
      if (TERMINAL_REPLIES[command] !== null) {
        state.terminal.push({ kind: 'ok', text: TERMINAL_REPLIES[command] });
      }
    } else if (command.indexOf('am start') === 0) {
      state.terminal.push({ kind: 'ok', text: 'Starting: ' + command.replace('am start', '').trim() });
    } else {
      state.terminal.push({ kind: 'warn', text: '未识别的命令：' + command + '\n输入 help 查看可用命令' });
    }
    renderTerminal();
    log('info', '终端执行：' + command);
  }

  function connectDevice(device) {
    state.device = device;
    state.connected = true;
    renderDevices();
    renderConnection();
    renderConnBar();
    renderDeps();
    toast('已连接 ' + device.name);
    log('info', 'ADB 连接成功：' + device.name + '（' + device.ip + '）');
  }

  function enableWifiAdb() {
    if (!needConnection('开启无线 ADB')) { return; }
    toast('正在开启无线 ADB…');
    log('info', '下发指令：' + WIFI_ADB_COMMANDS.map(function (item) { return item.c; }).join(' / '));
    setTimeout(function () {
      toast('无线 ADB 已开启，端口 5555');
      log('info', '无线 ADB 已开启，端口 5555');
    }, 800);
  }

  function installLocalApk() {
    var apk = state.selectedApk;
    if (!apk || state.installing) { return; }
    if (!needConnection('安装 APK')) { return; }
    state.installing = true;
    el.apkProgress.hidden = false;
    el.apkProgress.classList.remove('done');
    el.apkProgressText.textContent = '正在校验车机 shell 权限…';
    el.btnInstallApk.disabled = true;
    el.shellBox.hidden = false;
    el.shellAuth.textContent = 'Password: ******';
    var bar = el.apkProgressBar;
    var step = 0;
    var timer = setInterval(function () {
      step += 20;
      bar.style.width = step + '%';
      if (step === 20) {
        el.apkProgressText.textContent = '车机 shell 已连通，正在推送安装包到车机…';
        log('info', '安装前校验车机 shell：adb shell（已输入密码）');
      }
      if (step >= 100) {
        clearInterval(timer);
        state.installing = false;
        el.btnInstallApk.disabled = false;
        el.apkProgress.classList.add('done');
        el.apkProgressText.textContent = '安装成功：' + apk.name + '（' + apk.ver + '）';
        toast(apk.name + ' 已安装到车机');
        log('info', '本地 APK 安装完成：' + apk.pkg + ' ' + apk.ver);
        markInstalled(apk);
        el.apkLaunchRow.hidden = false;
      }
    }, 220);
  }

  function markInstalled(apk) {
    var app = APPS.filter(function (a) { return a.pkg === apk.pkg; })[0];
    if (app && !isInstalled(app.id)) { state.installed.push(app.id); }
    renderApps();
    renderCloudApps();
  }

  function gotoSign() {
    if (!state.selectedApk) { return; }
    state.signApk = state.selectedApk;
    state.signedFile = '';
    el.signProgress.hidden = true;
    el.signProgress.classList.remove('done');
    el.signProgressBar.style.width = '0%';
    el.signResult.hidden = true;
    renderSign();
    go('mobile-sign');
    toast('已带入 ' + state.selectedApk.file + '，选平台后即可签名');
  }

  function startSign() {
    var apk = state.signApk;
    if (!apk || state.signing) { return; }
    var platform = signPlatformById(state.signPlatform);
    var custom = platform.id === 'custom';
    var serial = custom ? (el.signCustomSerial.value || '').trim().toLowerCase() : platform.serial;
    if (custom && !/^[0-9a-f]{1,32}$/.test(serial)) {
      toast('请填写 1-32 位十六进制证书序列号');
      el.signCustomSerial.focus();
      return;
    }
    state.signing = true;
    state.signedFile = '';
    el.signResult.hidden = true;
    el.signProgress.hidden = false;
    el.signProgress.classList.remove('done');
    el.signProgressText.textContent = '正在为「' + platform.name + '」生成密钥与证书…';
    el.btnSignStart.disabled = true;
    var bar = el.signProgressBar;
    bar.style.width = '0%';
    var step = 0;
    var timer = setInterval(function () {
      step += 20;
      bar.style.width = step + '%';
      if (step >= 100) {
        clearInterval(timer);
        state.signing = false;
        el.btnSignStart.disabled = false;
        var out = platform.prefix + '-' + apk.appName + '.apk';
        state.signedFile = out;
        el.signProgress.classList.add('done');
        el.signProgressText.textContent = '签名完成，证书序列号 ' + serial;
        toast('签名完成：' + out);
        log('info', 'APK 签名完成：' + out + '（' + platform.name + ' 平台，序列号 ' + serial + '）');
        renderSign();
        renderDeps();
      }
    }, 180);
  }

  /* 签名产出直接装到车机：复用与本地直装一致的 shell 校验 → 推送 → 安装链路 */
  function installSignedApk() {
    if (!state.signedFile || state.signInstalling) { return; }
    if (!needConnection('安装签名包')) { return; }
    var apk = state.signApk;
    state.signInstalling = true;
    el.signShellBox.hidden = false;
    el.signShellAuth.textContent = 'Password: ******';
    el.signInstallProgress.hidden = false;
    el.signInstallProgress.classList.remove('done');
    el.signInstallProgressText.textContent = '正在校验车机 shell 权限…';
    el.btnInstallSigned.disabled = true;
    var bar = el.signInstallProgressBar;
    var step = 0;
    var timer = setInterval(function () {
      step += 20;
      bar.style.width = step + '%';
      if (step === 20) {
        el.signInstallProgressText.textContent = '车机 shell 已连通，正在推送 ' + state.signedFile + ' 到车机…';
        log('info', '安装签名包前校验车机 shell：adb shell（已输入密码）');
      }
      if (step >= 100) {
        clearInterval(timer);
        state.signInstalling = false;
        el.btnInstallSigned.disabled = false;
        el.signInstallProgress.classList.add('done');
        el.signInstallProgressText.textContent = '安装成功：' + apk.name + '（' + apk.ver + '）';
        toast(apk.name + ' 已安装到车机');
        log('info', '签名包安装完成：' + state.signedFile + ' → ' + apk.pkg + ' ' + apk.ver);
        markInstalled(apk);
        el.signLaunchRow.hidden = false;
      }
    }, 220);
  }

  /* 启动刚装到车机的应用：与工程 CarApps.launch 一致，用 monkey 拉起 LAUNCHER */
  function launchInstalledApp(apk, boxEl, cmdEl, outEl) {
    if (!apk) { return; }
    if (!needConnection('启动应用')) { return; }
    var command = 'monkey -p ' + apk.pkg + ' -c android.intent.category.LAUNCHER 1';
    boxEl.hidden = false;
    cmdEl.textContent = '$ adb shell ' + command;
    outEl.textContent = 'Password: ******';
    log('info', '启动车机应用：' + command);
    setTimeout(function () {
      outEl.textContent = 'Password: ******\nEvents injected: 1';
      toast('已启动 ' + apk.name);
      log('info', '已启动车机应用：' + apk.pkg);
    }, 700);
  }

  function resetSign() {
    state.signedFile = '';
    el.signResult.hidden = true;
    el.signShellBox.hidden = true;
    el.signInstallProgress.hidden = true;
    el.signInstallProgress.classList.remove('done');
    el.signInstallProgressBar.style.width = '0%';
    el.signProgress.hidden = true;
    el.signProgress.classList.remove('done');
    el.signProgressBar.style.width = '0%';
    el.signLaunchRow.hidden = true;
    el.signLaunchBox.hidden = true;
    renderSign();
  }

  /* ---------------- wiring ---------------- */

  function bind() {
    el.screen = $('screen');
    el.content = $('content');
    el.connbar = $('connbar');
    el.connText = $('conn-text');
    el.connAction = $('conn-action');
    el.cloudPlatTrigger = $('cloud-plat-trigger');
    el.cloudPlatOptions = $('cloud-plat-options');
    el.cloudPlatName = $('cloud-plat-name');
    el.cloudPlatModels = $('cloud-plat-models');
    el.cloudApps = $('cloud-app-list');
    el.cloudLockChip = $('cloud-lock-chip');
    el.cloudLockBanner = $('cloud-lock-banner');
    el.btnUnlock = $('btn-unlock');
    el.appsInstalledList = $('apps-installed-list');
    el.appsCount = $('apps-count');
    el.appsScope = $('apps-scope');
    el.deviceList = null;
    el.devicePanelState = $('device-panel-state');
    el.aboutLicense = $('about-license');
    el.aboutDeviceCode = $('about-device-code');
    el.aboutPlats = $('about-plats');
    el.logList = $('log-list');
    el.logCount = $('log-count');
    el.terminalOut = $('terminal-out');
    el.terminalSub = $('terminal-sub');
    el.apkDetail = $('apk-detail');
    el.apkName = $('apk-name');
    el.apkPkg = $('apk-pkg');
    el.apkVer = $('apk-ver');
    el.apkSize = $('apk-size');
    el.btnPickApk = $('btn-pick-apk');
    el.btnInstallApk = $('btn-install-apk');
    el.btnGotoSign = $('btn-goto-sign');
    el.apkProgress = $('apk-progress');
    el.apkProgressBar = $('apk-progress-bar');
    el.apkProgressText = $('apk-progress-text');
    el.shellBox = $('shell-box');
    el.shellAuth = $('shell-auth');
    el.apkLaunchRow = $('apk-launch-row');
    el.apkLaunchBox = $('apk-launch-box');
    el.apkLaunchCmd = $('apk-launch-cmd');
    el.apkLaunchOut = $('apk-launch-out');
    el.shellPwdValue = $('shell-pwd-value');
    el.signApkDetail = $('sign-apk-detail');
    el.signApkName = $('sign-apk-name');
    el.signApkPkg = $('sign-apk-pkg');
    el.signApkVer = $('sign-apk-ver');
    el.signApkSize = $('sign-apk-size');
    el.btnPickSignApk = $('btn-pick-sign-apk');
    el.btnSignStart = $('btn-sign-start');
    el.btnSignShellPwd = $('btn-sign-shell-pwd');
    el.signShellPwdValue = $('sign-shell-pwd-value');
    el.signProgress = $('sign-progress');
    el.signProgressBar = $('sign-progress-bar');
    el.signProgressText = $('sign-progress-text');
    el.signResult = $('sign-result');
    el.signResultFile = $('sign-result-file');
    el.btnInstallSigned = $('btn-install-signed');
    el.signLaunchRow = $('sign-launch-row');
    el.signLaunchBox = $('sign-launch-box');
    el.signLaunchCmd = $('sign-launch-cmd');
    el.signLaunchOut = $('sign-launch-out');
    el.btnResign = $('btn-resign');
    el.signShellBox = $('sign-shell-box');
    el.signShellAuth = $('sign-shell-auth');
    el.signInstallProgress = $('sign-install-progress');
    el.signInstallProgressBar = $('sign-install-progress-bar');
    el.signInstallProgressText = $('sign-install-progress-text');
    el.depInstall = $('dep-install');
    el.depCloud = $('dep-cloud');
    el.depApps = $('dep-apps');
    el.depSign = $('dep-sign');
    el.platTrigger = $('plat-trigger');
    el.platOptions = $('plat-options');
    el.platName = $('plat-name');
    el.platModels = $('plat-models');
    el.signCustomBox = $('sign-custom-box');
    el.signCustomSerial = $('sign-custom-serial');
    el.navmenu = $('navmenu');
    el.btnNavmenu = $('btn-navmenu');
    el.scrim = $('scrim');
    el.dialog = $('dialog');
    el.dialogHead = $('dialog-head');
    el.dialogTitle = $('dialog-title');
    el.dialogBody = $('dialog-body');
    el.toast = $('toast');
    el.terminalInput = $('terminal-input');

    el.btnNavmenu.addEventListener('click', function (event) {
      event.stopPropagation();
      if (el.navmenu.hidden) { openNavMenu(); } else { closeNavMenu(); }
    });

    el.navmenu.addEventListener('click', function (event) {
      var item = event.target.closest('.navmenu-item');
      if (item) {
        closeNavMenu();
        go(item.getAttribute('data-target'));
      }
    });

    el.connAction.addEventListener('click', function () {
      if (state.page === 'mobile-home') {
        openDeviceSheet();
        return;
      }
      state.pendingDeviceSheet = true;
      go('mobile-home');
    });

    $('btn-device-panel').addEventListener('click', function () { openDeviceSheet(); });

    el.cloudPlatTrigger.addEventListener('click', function (event) {
      event.stopPropagation();
      if (el.cloudPlatOptions.hidden) { openCloudPlatSelect(); } else { closeCloudPlatSelect(); }
    });

    el.platTrigger.addEventListener('click', function (event) {
      event.stopPropagation();
      if (el.platOptions.hidden) { openPlatSelect(); } else { closePlatSelect(); }
    });

    document.addEventListener('click', function (event) {
      var target = event.target;

      if (!el.navmenu.hidden && !target.closest('#navmenu')) { closeNavMenu(); }
      if (!el.platOptions.hidden && !target.closest('#sign-platform-select')) { closePlatSelect(); }
      if (!el.cloudPlatOptions.hidden && !target.closest('#cloud-platform-select')) { closeCloudPlatSelect(); }

      var cloudPlatform = target.closest('[data-cloud-platform]');
      if (cloudPlatform) {
        state.platform = cloudPlatform.getAttribute('data-cloud-platform');
        closeCloudPlatSelect();
        renderCloudPlatSelect();
        renderCloudApps();
        return;
      }

      var signPlatform = target.closest('[data-sign-platform]');
      if (signPlatform) {
        state.signPlatform = signPlatform.getAttribute('data-sign-platform');
        resetSign();
        closePlatSelect();
        renderPlatSelect();
        return;
      }

      var action = target.closest('[data-action]');
      if (action) {
        var appId = action.getAttribute('data-app');
        var kind = action.getAttribute('data-action');
        if (kind === 'install') { installCloudApp(appId); }
        if (kind === 'launch') { launchApp(appId); }
        if (kind === 'uninstall') {
          if (needConnection('卸载车机应用')) { openUninstallSheet(appId); }
        }
        return;
      }

      var device = target.closest('[data-device]');
      if (device) {
        var picked = DEVICES.filter(function (d) { return d.id === device.getAttribute('data-device'); })[0];
        closeDialog();
        connectDevice(picked);
        return;
      }

      var apk = target.closest('[data-apk]');
      if (apk) {
        var pickedApk = LOCAL_APKS[Number(apk.getAttribute('data-apk'))];
        closeDialog();
        if (state.page === 'mobile-sign') {
          state.signApk = pickedApk;
          resetSign();
          renderSign();
          toast('已选择：' + pickedApk.file);
          return;
        }
        state.selectedApk = pickedApk;
        renderApk();
        renderDeps();
        return;
      }

      var share = target.closest('[data-share]');
      if (share) {
        var shareKind = share.getAttribute('data-share');
        closeDialog();
        toast(shareKind === 'copy' ? '日志已复制到剪贴板（演示）' : '已打开系统分享面板（演示）');
        return;
      }

      var chip = target.closest('[data-cmd]');
      if (chip) {
        el.terminalInput.value = chip.getAttribute('data-cmd');
        sendCommand(chip.getAttribute('data-cmd'));
        return;
      }

      if (target.closest('[data-close-dialog]')) { closeDialog(); }
    });

    $('btn-wifi-enable').addEventListener('click', openWifiAdbSheet);
    $('btn-wifi').addEventListener('click', openWifiSheet);
    $('btn-check-update').addEventListener('click', checkUpdate);
    $('about-version').addEventListener('click', openChangelogSheet);
    $('btn-shell-pwd').addEventListener('click', openShellPwdSheet);
    $('btn-sign-shell-pwd').addEventListener('click', openShellPwdSheet);
    $('btn-unlock').addEventListener('click', openUnlockSheet);
    $('btn-pick-apk').addEventListener('click', openApkSheet);
    $('btn-install-apk').addEventListener('click', installLocalApk);
    $('btn-launch-apk').addEventListener('click', function () {
      launchInstalledApp(state.selectedApk, el.apkLaunchBox, el.apkLaunchCmd, el.apkLaunchOut);
    });
    $('btn-goto-sign').addEventListener('click', gotoSign);
    $('btn-pick-sign-apk').addEventListener('click', openApkSheet);
    $('btn-sign-start').addEventListener('click', startSign);
    $('btn-install-signed').addEventListener('click', installSignedApk);
    $('btn-launch-signed').addEventListener('click', function () {
      launchInstalledApp(state.signApk, el.signLaunchBox, el.signLaunchCmd, el.signLaunchOut);
    });
    $('btn-resign').addEventListener('click', resetSign);
    $('btn-refresh-apps').addEventListener('click', function () {
      if (!needConnection('刷新车机应用')) { return; }
      renderApps();
      toast('已刷新车机应用列表');
    });
    $('btn-all-apps').addEventListener('click', function () {
      state.showAllApps = !state.showAllApps;
      $('btn-all-apps').textContent = state.showAllApps ? '隐藏系统应用' : '显示全部应用';
      renderApps();
    });
    $('btn-share-log').addEventListener('click', openShareSheet);
    $('btn-clear-log').addEventListener('click', function () {
      state.logs = [];
      renderLogs();
      toast('日志已清空');
    });
    $('btn-clear-terminal').addEventListener('click', function () {
      state.terminal = [];
      renderTerminal();
    });
    $('btn-send').addEventListener('click', function () { sendCommand(el.terminalInput.value); el.terminalInput.value = ''; });
    $('dialog-close').addEventListener('click', closeDialog);
    el.scrim.addEventListener('click', closeDialog);

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        if (!el.platOptions.hidden) { closePlatSelect(); return; }
        if (!el.cloudPlatOptions.hidden) { closeCloudPlatSelect(); return; }
        if (!el.navmenu.hidden) { closeNavMenu(); return; }
        if (!el.dialog.hidden) { closeDialog(); }
      }
      if (event.key === 'Enter' && event.target === el.terminalInput) {
        sendCommand(el.terminalInput.value);
        el.terminalInput.value = '';
      }
    });

    el.dialogBody.addEventListener('click', function (event) {
      var noticeAck = event.target.closest('#btn-notice-ack');
      if (noticeAck) {
        ackFreeNotice();
        return;
      }
      var disclaimerAck = event.target.closest('#btn-disclaimer-ack');
      if (disclaimerAck) {
        ackDisclaimer();
        return;
      }
      var wifiConnect = event.target.closest('#btn-wifi-connect');
      if (wifiConnect) {
        var ip = $('wifi-ip').value.trim() || '192.168.1.108';
        var port = $('wifi-port').value.trim() || '5555';
        closeDialog();
        connectWifi(ip, port);
        return;
      }
      var wifiScan = event.target.closest('#btn-wifi-scan');
      if (wifiScan) {
        searchLanDevices();
        return;
      }
      var wifiHit = event.target.closest('[data-wifi-hit]');
      if (wifiHit) {
        var addr = wifiHit.getAttribute('data-wifi-hit').split(':');
        closeDialog();
        connectWifi(addr[0], addr[1]);
        return;
      }
      var updateDownload = event.target.closest('#btn-update-download');
      if (updateDownload) {
        closeDialog();
        downloadUpdate();
        return;
      }
      var pwdSave = event.target.closest('#btn-shell-pwd-save');
      if (pwdSave) {
        var pwd = $('shell-pwd-input').value.trim();
        if (!pwd) {
          closeDialog();
          toast(state.shellPasswordCustom ? '已保留当前密码' : '继续使用默认密码');
          return;
        }
        state.shellPassword = pwd;
        state.shellPasswordCustom = (pwd !== SHELL_PWD);
        closeDialog();
        renderShellPassword();
        toast('车机 shell 密码已更新');
        return;
      }
      var pwdDefault = event.target.closest('#btn-shell-pwd-default');
      if (pwdDefault) {
        state.shellPassword = SHELL_PWD;
        state.shellPasswordCustom = false;
        closeDialog();
        renderShellPassword();
        toast('已恢复默认密码');
        return;
      }
      var unlockConfirm = event.target.closest('#btn-unlock-confirm');
      if (unlockConfirm) {
        var errNode = $('lic-error');
        var result = verifyLicense($('unlock-code').value);
        if (result.error) {
          errNode.textContent = result.error;
          errNode.hidden = false;
          log('warn', '云端授权失败：' + result.error);
          return;
        }
        errNode.textContent = '正在联网校验授权…';
        errNode.hidden = false;
        unlockConfirm.disabled = true;
        setTimeout(function () {
          unlockConfirm.disabled = false;
          state.licenseCode = normalizeLic($('unlock-code').value);
          state.licenseExpire = result.expire;
          state.cloudUnlocked = true;
          closeDialog();
          renderCloudLock();
          renderCloudApps();
          renderAbout();
          renderDeps();
          toast('激活成功');
          log('info', '云端授权通过：' + licenseStatusText());
        }, 600);
        return;
      }
      var deviceCode = event.target.closest('#lic-device-code');
      if (deviceCode) {
        toast('设备码已复制：' + LICENSE.deviceCode);
        log('info', '已复制本机设备码');
        return;
      }
      var wifiAdbRun = event.target.closest('#btn-wifi-adb-run');
      if (wifiAdbRun) {
        closeDialog();
        enableWifiAdb();
        return;
      }
      var confirmUninstall = event.target.closest('#btn-confirm-uninstall');
      if (confirmUninstall) {
        var appId = confirmUninstall.getAttribute('data-app');
        var app = appById(appId);
        state.installed = state.installed.filter(function (id) { return id !== appId; });
        closeDialog();
        renderApps();
        renderCloudApps();
        toast((app ? app.name : '应用') + ' 已卸载');
        log('info', '卸载完成：' + (app ? app.pkg : appId));
      }
    });

    window.addEventListener('hashchange', render);
  }

  function terminalWelcome() {
    return [{ kind: 'ok', text: 'adb shell · 等待连接车机，输入 help 查看可用命令。' }];
  }

  function init() {
    bind();
    state.terminal = terminalWelcome();
    renderApk();
    render();
    if (disclaimerAcked()) {
      autoCheckUpdate();
    } else {
      openFreeNoticeSheet();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
