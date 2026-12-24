plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}
android {
    namespace = "com.knightmare.arcade"
    compileSdk = 34
    // Pinned so GitHub Actions builds the JNI frontend reproducibly;
    // the workflow installs this exact NDK version.
    ndkVersion = "26.3.11579264"
    defaultConfig {
        applicationId = "com.knightmare.arcade"
        minSdk = 24 // Fire OS 6+ / Android TV
        targetSdk = 34
        versionCode = 3
        versionName = "0.2.1"
        // Fire Stick is 32-bit armeabi-v7a; embedded core ships for that ABI.
        ndk { abiFilters += "armeabi-v7a" }
        externalNativeBuild {
            cmake { cppFlags += "-std=c++17" }
        }
    }
    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = "3.22.1"
        }
    }
    packaging {
        jniLibs {
            // Extract .so files to nativeLibraryDir so the bundled libretro
            // core can be dlopen()ed by path (M2 embedded SNES prototype).
            useLegacyPackaging = true
        }
    }
    buildTypes { release { isMinifyEnabled = false } }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
}
dependencies { implementation("androidx.core:core-ktx:1.13.1") }
