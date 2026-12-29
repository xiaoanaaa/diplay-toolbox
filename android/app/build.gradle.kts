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
        versionCode = 53
        versionName = "3.1.2"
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
