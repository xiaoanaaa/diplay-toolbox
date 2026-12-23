import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.X509Certificate
import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
}

// 签名配置可选：仓库不含 keystore，外部开发者可直接编译 debug 包；
// 需要发布正式包时，按 README 说明自行准备 keystore/signing.properties。
val signingFile = rootProject.file("keystore/signing.properties")
val signingProps = Properties().apply {
    if (signingFile.exists()) signingFile.inputStream().use { load(it) }
}
val hasReleaseSigning = signingFile.exists()

// 构建期读取 release 证书指纹并做简单异或混淆，明文不会出现在 dex 的字符串池里。
// 运行时由 Integrity.java 还原后与自身签名比对，重签名包直接判定为篡改。
val signatureFingerprintObfuscated: String = if (hasReleaseSigning) {
    val ks = KeyStore.getInstance("JKS")
    val pwd = signingProps.getProperty("storePassword").toCharArray()
    rootProject.file(signingProps.getProperty("storeFile")).inputStream().use { ks.load(it, pwd) }
    val cert = ks.getCertificate(signingProps.getProperty("keyAlias")) as X509Certificate
    val fp = MessageDigest.getInstance("SHA-256").digest(cert.encoded)
    fp.mapIndexed { i, b -> String.format("%02x", (b.toInt() and 0xFF) xor ((i * 37 + 11) and 0xff)) }
            .joinToString("")
} else {
    // 无签名配置时用固定占位值，保证 debug 构建可通过
    "0".repeat(64)
}

android {
    namespace = "com.shihab.car.installer"
    compileSdk = 34
    buildToolsVersion = "34.0.0"

    signingConfigs {
        if (hasReleaseSigning) {
            create("release") {
                storeFile = rootProject.file(signingProps.getProperty("storeFile"))
                storePassword = signingProps.getProperty("storePassword")
                keyAlias = signingProps.getProperty("keyAlias")
                keyPassword = signingProps.getProperty("keyPassword")
                enableV1Signing = true
                enableV2Signing = true
                enableV3Signing = true
                enableV4Signing = false
            }
        }
    }

    defaultConfig {
        applicationId = "com.shihab.car.installer"
        minSdk = 24
        targetSdk = 34
        versionCode = 51
        versionName = "3.1.0"
        buildConfigField("String", "SIGNATURE_FP", "\"$signatureFingerprintObfuscated\"")
    }

    buildFeatures {
        buildConfig = true
    }

    buildTypes {
        release {
            if (hasReleaseSigning) signingConfig = signingConfigs.getByName("release")
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }

    aaptOptions {
        noCompress += listOf("apk")
    }

    packaging {
        resources {
            // BouncyCastle 是多版本 jar，Java 9+ 的覆盖类在 Android 上用不到
            excludes += setOf(
                "META-INF/versions/**",
                "META-INF/*.SF",
                "META-INF/*.DSA",
                "META-INF/*.RSA",
                "META-INF/DEPENDENCIES",
                "META-INF/LICENSE*",
                "META-INF/NOTICE*"
            )
        }
    }
}

dependencies {
    implementation(libs.appcompat)
    implementation(libs.material)
    implementation(libs.constraintlayout)
    implementation("com.android.tools.build:apksig:8.9.0")
    implementation("org.bouncycastle:bcprov-jdk18on:1.86")
    implementation("org.bouncycastle:bcpkix-jdk18on:1.86")
}
