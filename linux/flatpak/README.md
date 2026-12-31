# freeTV for Linux / Bazzite — Flatpak

A native GTK4 live-television browser on the GNOME 50 Flatpak runtime, with libmpv for embedded playback on Wayland and X11. No Distrobox or host package installation is necessary to run a finished bundle.

## Installing a finished bundle on Bazzite

Download the x86-64 Flatpak bundle from a successful [Build Linux Flatpak workflow run](https://github.com/chewygander/FreeTV/actions) and extract the artifact ZIP if needed. From Desktop Mode, open the .flatpak file with your software installer, or in a terminal in its folder run:

    flatpak install --user --reinstall ./freeTV-Linux-x86_64.flatpak

The GNOME runtime and codecs extension may need to download from Flathub the first time. If necessary, add the Flathub user remote using:

    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

After installing, open freeTV in your application menu or use:

    flatpak run io.github.chewygander.FreeTV

The Flatpak has network, desktop display, audio and graphics permissions only. No broad home/host filesystem access is needed. Preferences and cached public listings are stored in the app's per-user Flatpak directory.

## Automatic updates

After the first successful Pages deployment, open [freeTV for Linux](https://chewygander.github.io/FreeTV/) to install the signed Flatpak from the official update repository. The repository uses the same app ID and branch as the standalone bundle. For existing bundle installs, migrate **once** to the new origin:

    flatpak list --app --columns=application,installation | grep FreeTV

If the existing app is installed system-wide, use:

    flatpak remote-add --system --if-not-exists freetv https://chewygander.github.io/FreeTV/freetv.flatpakrepo
    flatpak install --system --reinstall freetv io.github.chewygander.FreeTV

If it is installed per-user, replace both instances of `--system` with `--user`. This changes the update origin without deleting the application's saved data. Verify via `flatpak info --show-origin io.github.chewygander.FreeTV` (expected: freetv). Thereafter KDE Discover and `flatpak update` can find new releases. Standalone bundles remain available from Actions.

### Repository owner: one-time setup

On Fedora, install GitHub CLI and GnuPG if needed (`sudo dnf install gh gnupg2`). Review and run `bash linux/flatpak/setup-updates.sh` locally as the GitHub account owner. It enables Pages with the GitHub Actions source, creates a dedicated signing key locally, stores its private part in the repository's encrypted Actions secret, and records the public fingerprint as a repository variable. It then triggers the workflow. Never share the private key; keep a secure backup of the keyring. Re-running the setup retains an existing key.

Every Linux build first passes the existing playback tests, then generates and verifies a signed repository with a real local install. Until the owner secret is configured, the workflow tests with a disposable key and does not deploy anything. After the secret is configured, successful default-branch builds deploy to Pages automatically. The Android APK remains separate from this workflow.

## Embedded and native MPV playback (1.1.6)

The numeric locale is normalized before creating libmpv, preventing initialization failures on localized Linux desktops without changing the application language or saved preferences.

Double-click the video or press F11 to open a dedicated video-only fullscreen view. Move the pointer to reveal the controls; they hide after three seconds of inactivity, even if GTK generates repeated motion events at the same pointer position. Escape or double-click returns to the mini player without reopening the stream. Fit, Zoom and Stretch apply in both layouts.

If video stops arriving or libmpv reports a playback error, freeTV now attempts to reconnect to the same channel automatically. Retries are bounded and preserve the selected decoder (including GPU-only modes). You can also use **Reconnect** or select **Software decode** before playing or reconnecting; software decoding may use more CPU. Buffering is handled without resuming a user-paused stream. The status line shows a diagnostic error domain/code without stream credentials.

For older Intel Chromebooks, choose **Low-power Intel mode** and press Reconnect. It uses VA-API copy-back and lightweight scaling, avoiding extra GPU rendering passes. Normal modes restore MPV's original scaling settings. The status line displays actual decoding mode, software OpenGL (if detected), render FPS, source FPS when reported, and cumulative MPV video-output drops. Render FPS counts new frames drawn by the embedded surface, not physical display refresh. The low-power mode trades some scaling quality for lower load and does not guarantee smooth playback on every codec or machine.

Frame updates are now scheduled directly from MPV notifications, and frequently changing playback properties are observed asynchronously instead of blocking the GUI with repeated property requests. The GTK smoke test exercises this rendering path with synthetic CPU-decoded video; real Intel GPU playback requires physical hardware.

For persistent embedded rendering stalls, select **Native MPV (Intel)** and Reconnect. MPV opens its own native OpenGL window (Wayland only), bypassing the GTK video surface and trying direct VA-API before copy-back. The browser retains its channel guide, favourites, playback controls, subtitle/audio selection and aspect settings. Use Fullscreen in the browser or the native window's F/Esc keys; closing the native window stops playback, and Play/Reconnect opens it again. Select any other decoder mode to return to integrated playback. Use the normal Fedora Wayland desktop session for this mode; embedded playback remains available on X11. This alternative does not display embedded render-FPS statistics; it reports an estimate of decoded FPS and MPV output drops instead. Hardware playback still requires testing on the target machine.

### Experimental integrated Intel GPU mode

Choose **Integrated Intel GPU (experimental)** and press Reconnect on a Wayland session. This passes GTK's borrowed native Wayland display to libmpv while its EGL context is current, enabling the direct VA-API interop path in the existing embedded video panel. It requests VA-API without copy-back or sustained CPU fallback and retains lightweight scaling and the existing fullscreen controls. The status displays the active decoder and measured embedded render FPS. If it is unavailable or stutters, select **Native MPV (Intel)** and Reconnect; its independent backend is unchanged. Other saved modes are preserved, and the selector remembers the user's choice. CI tests the EGL/Wayland integration and fullscreen transitions with synthetic CPU-decoded video, not physical Intel hardware. Smooth GPU playback is not guaranteed until tested on the target device.

## Features

- First-run language chooser with remembered preference, channel search, categories, countries, favourites and logos.
- Programme listings from the public XMLTV sources; available guide coverage varies.
- Native integrated video using GTK4 and libmpv playback, Fit/Zoom/Stretch, pause, stop, fullscreen, volume and available audio/subtitle tracks.
- Public channel data downloads on first launch; no bundled channel snapshot or provider credentials.

Audio and subtitle options depend on the stream. Availability, codec and regional constraints vary. Use only sources you are entitled to watch.

## Build from source

With flatpak and flatpak-builder available (or the Flathub org.flatpak.Builder app), run from this directory:

    flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak-builder --user --install-deps-from=flathub --force-clean --repo=repo builddir io.github.chewygander.FreeTV.json
    flatpak build-bundle repo freeTV-Linux-x86_64.flatpak io.github.chewygander.FreeTV --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo

This version builds libmpv into the Flatpak rather than launching a separate player or installing MPV on the host. The GTK OpenGL surface remains attached during fullscreen transitions. MPV uses its audio clock, frame dropping, and GPU-first decoding: direct VA-API, VA-API copy-back, then automatic hardware or CPU fallback. The status shows actual decoder use and flags software OpenGL. Intel / VA-API only and VA-API copy-back only prevent sustained CPU fallback; select a different channel or explicitly choose software decoding if a codec is unsupported. The GNOME runtime supplies FFmpeg libraries. Dependency sources and pinned versions are in the manifest. The Flatpak workflow tests core parsing, recovery timing, and synthetic decoding and continuous OpenGL frame rendering across fullscreen changes in its own runtime. Live playback on actual Bazzite hardware remains to be tested. The Android APK is a separate build and is not changed by this project.

Upstream data: https://github.com/iptv-org/iptv and public XMLTV guide feeds from Freeview EPG, EPG.PW and Kanya. The runtime provides GTK; libmpv, libass and libplacebo are built from the pinned upstream sources and their license texts are installed under /app/share/licenses. No source redistribution licence has been selected for freeTV itself.

## Intel Chromebook / Fedora hardware video decoding

The ASUS C523NA uses Apollo Lake Intel graphics. The Flatpak now requires compiled VA-API, DRM and EGL support, rather than silently building without VA-API. The GNOME runtime's Intel VA-API extension supplies the modern iHD media driver; keep your Flatpak runtime and graphics extensions updated with `flatpak update`. An old i965 driver is not bundled. Choose **Intel / VA-API only** and then **Reconnect** to avoid CPU decoding. If direct rendering is unreliable choose **VA-API copy-back only**. The status must say `GPU decoding · VA-API` or `GPU decoding · VA-API copy-back` to confirm actual hardware decoding. Older Intel chips cannot decode all modern codecs (e.g. AV1), so try another channel or lower-resolution source if needed. No firmware changes required. GPU use depends on the actual host driver and stream and cannot be verified by the software-OpenGL CI runner.
