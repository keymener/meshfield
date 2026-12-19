buildscript {
    dependencies {
        // Remonter le KGP au-delà du 2.2.10 embarqué par AGP 9 (stdlib 2.4.x ailleurs).
        classpath("org.jetbrains.kotlin:kotlin-gradle-plugin:2.4.21")
    }
}

plugins {
    id("com.android.application") version "9.1.1" apply false
    // Compose compiler : plugin Kotlin séparé (Kotlin applicatif = built-in AGP).
    id("org.jetbrains.kotlin.plugin.compose") version "2.4.21" apply false
}
