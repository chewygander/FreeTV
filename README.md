# freeTV

A lightweight live television player for Android phones, tablets, Android TV and Linux, built around publicly listed internet television streams.

## Download

**[freeTV 1.1.1 APK](freeTV-1.1.1.apk)** (Android 6.0 / API 23 or newer).

- Package: `com.freetv.backup`
- SHA-256: `5c57ad925448b84804207c1499e05b32d7827a4b0bd01e3a4a56a47e5a418f5c`

Transfer the APK to your device and install it using the device's normal sideloading controls. Android TV launcher support is included, but physical-TV testing is still pending. The first launch requires internet to download the channel catalogue. Subsequent launches use the locally cached catalogue while refreshing it. Version 1.1.1 is the public build with no prebundled stream listings.

## Linux / Bazzite (Flatpak)

A native Linux desktop edition is in [linux/flatpak](linux/flatpak/README.md). Download an installable Flatpak from a successful [Build Linux Flatpak workflow run](https://github.com/chewygander/FreeTV/actions). The Linux edition uses GTK4 and embedded libmpv; it does not require Distrobox or changes to Bazzite's host OS.

## Android features

- Browse public channels by language, country and category; remember your preferred language.
- Channel logos and Now/Next programme information where available.
- Remote-control channel selection during playback, or touch controls on a phone.
- HLS/DASH playback via AndroidX Media3, available audio and embedded subtitle tracks, and fit, stretch and zoom modes.
- Hide menus while scrolling and reveal them when scrolling back.

Stream availability, audio languages, subtitles, guide coverage and regional access depend on the source. The app does not host content. Use only streams you are entitled to watch.

## Build from source

Open this repository in Android Studio with Android SDK 35, JDK 17 and compatible Gradle (8.9 for the included Android Gradle Plugin configuration), or run:

```sh
gradle :app:assembleDebug
```

The debug APK is written to `app/build/outputs/apk/debug/`. The provided APK was built and signed separately using the Android SDK tools; the Gradle configuration has not been built in this environment. A debug APK is signed with a different key and will not update the distributed signed installation. Signing passwords and private signing keys are intentionally excluded.

### Core logic tests (JDK)

Tests use synthetic example.com entries; no real stream URLs or credentials are necessary.

```sh
mkdir -p build/test-classes
javac -d build/test-classes app/src/main/java/com/freetv/backup/{PlaylistParser,LanguageIndex,Guide,VideoSizing,MenuSwipe}.java tests/*.java
java -cp build/test-classes com.freetv.backup.UpgradeTest
java -cp build/test-classes com.freetv.backup.MenuSwipeTest
```

## Data and dependencies

- Public channel playlists: [IPTV-org](https://github.com/iptv-org/iptv), downloaded on first launch, cached locally and refreshed online. No playlist snapshot or private stream credentials are included in this repository or APK.
- Programme guide: [Freeview EPG](https://github.com/dp247/Freeview-EPG), [Kanya](https://epg.kanya.io), and [EPG.PW](https://epg.pw).
- Player: [AndroidX Media3](https://github.com/androidx/media).

Third-party data, logos and dependencies remain subject to their respective terms and rights. No redistribution licence is specified for the original app source.
