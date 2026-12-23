package com.shihab.car.installer;

/**
 * 车机平台：云端安装包前缀、APK 签名证书序列号与适用车型。
 *
 * 与 PC 端《三平台签名.py》的平台表保持一致（当前 5 个平台）：
 * 同一套规则生成证书，只有序列号不同，车机按序列号区分平台。
 */
final class Platform {

    final String id;
    final String name;
    /** 云端安装包与签名产出的文件名前缀 */
    final String prefix;
    /** 签名证书序列号（十六进制） */
    final String serial;
    /** 适用车型 */
    final String models;

    private Platform(String id, String name, String prefix, String serial, String models) {
        this.id = id;
        this.name = name;
        this.prefix = prefix;
        this.serial = serial;
        this.models = models;
    }

    /** 平台顺序即下拉顺序；新增平台追加在末尾，避免老索引错位 */
    static final Platform[] ALL = {
            new Platform("wt", "梧桐", "wt", "ddb66eefd98476f3",
                    "2021-2022 款 UNI-T、二代 / 三代 CS75PLUS、CS55PLUS、23 款 CS85"),
            new Platform("fy", "飞鱼", "fy", "d42599c0446bdafc",
                    "UNI-K、UNI-V、二代 / 三代 CS55PLUS、锐程PLUS、锐程CC、22-25 款逸动PLUS、"
                            + "22-23 款 CS75 蓝鲸版、22-23 款 CS35PLUS、逸达、启源 A05 / A06 / Q05、二代 UNI-T"),
            new Platform("cs75p", "一代CS75P", "cs75p", "91ee0710f45b5e2e",
                    "仅一代 CS75PLUS"),
            new Platform("unit", "UNI-T基础款", "unit", "adf2a6e17d73b1e4",
                    "仅 2020 款 UNI-T 及之前款型"),
            new Platform("55p", "CS55PLUS蓝鲸版", "55p", "9eb35d3cdd129f1c",
                    "仅 CS55PLUS 蓝鲸版"),
    };

    /** 签名页额外提供的自定义平台：序列号由使用者填写 */
    static final Platform CUSTOM = new Platform("custom", "自定义", "custom", "",
            "自行填写证书序列号");

    /** 签名页下拉的完整列表：全部固定平台 + 自定义 */
    static final Platform[] SIGN_ALL = {
            ALL[0], ALL[1], ALL[2], ALL[3], ALL[4], CUSTOM,
    };

    static Platform byId(String id) {
        for (Platform p : ALL) {
            if (p.id.equals(id)) return p;
        }
        return ALL[0];
    }

    static Platform byIndex(int index) {
        if (index < 0 || index >= ALL.length) return ALL[0];
        return ALL[index];
    }
}
