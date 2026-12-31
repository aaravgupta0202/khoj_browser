import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// A key of your own goes in android/keystore.properties (never committed): file, password, alias. Without it, the debug key signs.
val signing = Properties().apply { rootProject.file("keystore.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) } }

android {
    namespace = "com.aarav.khojbrowser"
    compileSdk = 36
    defaultConfig {
        applicationId = "com.aarav.khojbrowser"
        minSdk = 26
        targetSdk = 36
        versionCode = 6
        versionName = "2.2.1"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    signingConfigs {
        if (signing.isNotEmpty()) create("own") {
            storeFile = rootProject.file(signing.getProperty("file"))
            storePassword = signing.getProperty("password")
            keyAlias = signing.getProperty("alias")
            keyPassword = signing.getProperty("password")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("own") ?: signingConfigs.getByName("debug")
        }
    }
    sourceSets["main"].assets.srcDir("../../desktop/khoj/assets/scripts")      // the reader is shared with the desktop app
    buildFeatures { compose = true; buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    packaging { resources.excludes += setOf("META-INF/*.version", "META-INF/**/LICENSE.txt", "kotlin/**", "DebugProbesKt.bin") }
    testOptions { unitTests.isReturnDefaultValues = true }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.03.01"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.13.0")
    implementation("androidx.core:core-ktx:1.18.0")
    implementation("androidx.webkit:webkit:1.14.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
