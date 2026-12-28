<p align="center">
  <img src="assets/icon.png" width="88" height="88" alt="">
</p>
<h1 align="center">EarthLive 1.0.0</h1>
<p align="center">
  <strong>English</strong> · <a href="README_RU.md">Русский</a>
</p>

EarthLive sets your Windows desktop to a recent Himawari-8/9 satellite image of Earth. Pick an update interval, choose an image for each monitor or export a sequence of saved views as a time-lapse GIF.

## Get started on Windows 10 or 11 (x64)

| Edition | How to run it |
| --- | --- |
| Installer | Run `EarthLive-1.0.0-Setup.exe` and open EarthLive from the Start menu. Windows may ask for administrator permission. |
| Portable | Extract `EarthLive-1.0.0-Portable.zip` to a writable folder. Keep `_internal` and `portable.flag` next to `EarthLive.exe`. Run the EXE. |
| From source | Follow the [build guide](BUILD.md) and run `python main.py --portable` from your environment. |

EarthLive has its own Windows profile and login entry. For a separate Portable profile, use a fresh folder. The app does not import settings from other installations automatically.

1. Choose **Home → Update now** to set your first wallpaper. A fresh profile waits 24 hours before the first scheduled update. Adjust the interval in **Settings → Wallpaper**.
2. Open **Monitors** to apply saved views to individual displays. Use **Gallery**, **Favorites** and **History** to revisit images. Choose at least two frames in **Timelapse** to export a GIF.
3. Switch between English and Russian in **Settings** (`Ctrl+7`) and save with `Ctrl+S`. Use `Ctrl+P` to pause or resume wallpaper updates.
4. Closing the window hides EarthLive in the system tray. Choose **Quit** in the tray menu to stop it.

## Explore a new exoplanet

The sidebar shows the confirmed planet count and one of the newest entries in the [NASA Exoplanet Archive](https://exoplanetarchive.ipac.caltech.edu/). Select the planet name **↗** to open its NASA overview in your browser. In a narrow window, select the count first.

The date by the name is the planet’s first appearance in the archive. NASA can add several planets on the same day. EarthLive shows one of them. The lower date records the last successful check. Use the small refresh button to check both the name and the total without changing your wallpaper. The app also checks daily while the window is visible and keeps the last successful reading offline. No API key is required.

## Application updates

Open **About → Check for updates**. When a newer stable release is available, review it and choose **Update → Download and install**. EarthLive verifies the signed release manifest and package checksum and backs up the current settings before installation. Optional startup checks only notify you. For Portable upgrades, preserve your `data` folder.

## Project

[Changelog](CHANGELOG.md) · [Windows build guide](BUILD.md) · [Architecture](ARCHITECTURE.md) · [Tests](tests/README.md)

Created by [justsmokeadfly](https://github.com/justsmokeadfly). The source is available under the [MIT License](LICENSE). Satellite imagery is subject to [NICT’s terms of use](https://himawari8.nict.go.jp/himawari8-help.htm).
