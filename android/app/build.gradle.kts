plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

val installerAssets = layout.buildDirectory.dir("generated/installer")
val packageInstaller by tasks.registering(Sync::class) {
    from(rootProject.file("../linux")) { include("install.sh", "exit.nft") }
    from(rootProject.file("../dist")) { include("proto-linux-amd64") }
    into(installerAssets)
    doLast {
        for (file in listOf("install.sh", "exit.nft", "proto-linux-amd64")) {
            check(destinationDir.resolve(file).isFile) { "Missing installer artifact: $file" }
        }
    }
}

android {
    namespace = "app.rdpi"
    compileSdk = 35
    defaultConfig {
        applicationId = "app.rdpi"
        minSdk = 26
        targetSdk = 35
        versionCode = 31
        versionName = "0.4.21"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    sourceSets["main"].assets.srcDir(installerAssets)
    androidResources.noCompress += "orbit"
    packaging.resources.excludes += "META-INF/versions/**"
}

kotlin { jvmToolchain(17) }

tasks.named("preBuild") {
    dependsOn(packageInstaller)
    doFirst {
        for (abi in listOf("arm64-v8a", "x86_64")) {
            check(file("src/main/jniLibs/$abi/librdpi_jni.so").isFile) {
                "Missing $abi native client. Run android/build-native.sh first."
            }
        }
    }
}

dependencies {
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.compose.material3:material3:1.3.2")
    implementation("androidx.compose.ui:ui:1.7.8")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("com.google.zxing:core:3.5.3")
    implementation("com.github.mwiede:jsch:2.28.9")
    testImplementation("junit:junit:4.13.2")
}
