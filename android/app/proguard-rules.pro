# ---------------------------------------------------------------------------
# DiPlay 工具箱 release 混淆规则
#
# 目标：把业务代码（授权校验、云端清单验签、设备码算法）的名字打乱，提高逆向门槛；
# 同时保留 Android 组件与第三方库反射所需的成员，保证车机上不出现运行期崩溃。
# ---------------------------------------------------------------------------

# 保留栈帧行号，方便把用户回传的 crash 日志用 mapping.txt 还原
-keepattributes SourceFile, LineNumberTable, InnerClasses, EnclosingMethod, Signature, Exceptions, Annotation
-renamesourcefileattribute SourceFile

# 入口类（Manifest / 系统实例化）必须保留类名与无参构造
-keep class com.shihab.car.installer.DiPlayApp { <init>(); }
-keep class com.shihab.car.installer.MainActivity { <init>(); }

# apksig / BouncyCastle 内部会按算法名查 JCA Provider，保留相关类与成员
-keep class com.android.apksig.** { *; }
-keep class org.bouncycastle.** { *; }

# AndroidX / Material 自带 consumer rules，这里只压掉无关告警
-dontwarn android.support.**
-dontwarn javax.annotation.**
-dontwarn javax.naming.**
-dontwarn org.bouncycastle.**
