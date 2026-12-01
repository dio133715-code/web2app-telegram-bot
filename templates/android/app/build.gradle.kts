plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.web2app.template"
    compileSdk = 34

    defaultConfig {
        applicationId = "__PACKAGE_NAME__"
        minSdk = 24
        targetSdk = 34
        versionCode = 1
        versionName = "1.0.0"

        buildConfigField("String", "WEBSITE_URL", "\"__WEBSITE_URL__\"")
        buildConfigField("String", "APP_TITLE", "\"__APP_NAME__\"")
        buildConfigField("String", "SPLASH_COLOR", "\"__SPLASH_COLOR__\"")
        buildConfigField("boolean", "JS_ENABLED", "__JS_ENABLED__")
        buildConfigField("boolean", "PULL_TO_REFRESH", "__PULL_TO_REFRESH__")
        buildConfigField("boolean", "UNIVERSAL_APK", "__UNIVERSAL_APK__")
    }

    signingConfigs {
        create("release") {
            val ksPath = System.getenv("WEB2APP_STORE_FILE")
            if (!ksPath.isNullOrBlank()) {
                storeFile = file(ksPath)
                storePassword = System.getenv("WEB2APP_STORE_PASSWORD") ?: ""
                keyAlias = System.getenv("WEB2APP_KEY_ALIAS") ?: "web2app_release"
                keyPassword = System.getenv("WEB2APP_KEY_PASSWORD") ?: ""
            }
        }
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            if (!System.getenv("WEB2APP_STORE_FILE").isNullOrBlank()) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
    }

    // Secara default menghasilkan APK universal yang kompatibel dengan perangkat Android umum (ARMv7, ARM64, x86, x86_64)
    splits {
        abi {
            isEnable = false
            isUniversalApk = "__UNIVERSAL_APK__".toBoolean()
        }
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("androidx.webkit:webkit:1.11.0")
}
