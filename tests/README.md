# Testing EarthLive on Windows

Run the full suite on Windows x64. [CI](../.github/workflows/ci.yml) uses Python 3.12 on `windows-latest` for pushes to `main` and pull requests targeting it.

## Run the checks

Open PowerShell at the repository root. Skip the first command if you already have a Python 3.12 virtual environment in `.venv`.

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-dev.txt
& $py -m pip check
& $py -m ruff check . --output-format=concise
& $py -m ruff check . --select S --output-format=concise
& $py -m mypy --ignore-missing-imports --follow-imports=skip .
& $py -m pytest -q -rs
```

The `-rs` option prints the reason for each skip. Some tests guard Windows imports, but [the updater tests](infrastructure/test_software_update.py) import `win32crypt` and `win32event` during collection. Running the entire suite on Linux or macOS can therefore fail before any tests run.

## Run a focused check

Use the same PowerShell session and choose the command for the feature you changed.

| Area | Command |
| --- | --- |
| Wallpaper scheduling, downloads and history | `& $py -m pytest -q tests/application tests/infrastructure/test_himawari_provider.py tests/infrastructure/test_http_tile_downloader.py` |
| Exoplanet count and cache | `& $py -m pytest -q tests/infrastructure/test_exoplanets.py tests/ui/test_live_card.py` |
| Settings and localization | `& $py -m pytest -q tests/ui tests/test_config_validation.py tests/test_settings_release.py` |
| Release checks and updates | `& $py -m pytest -q tests/infrastructure/test_github_releases.py tests/infrastructure/test_software_update.py` |
| Windows integration | `& $py -m pytest -q tests/infrastructure/test_autostart_smoke.py tests/infrastructure/test_displays.py` |

## What the tests exercise

- [Wallpaper updates](application/test_update_wallpaper_use_case.py) use substitute downloaders, assemblers and wallpaper setters. [History deletion](application/test_app_controller_delete.py) uses a test repository and temporary files.
- [Autostart](infrastructure/test_autostart_smoke.py) uses the real Windows registry. Each test redirects operations to a unique key under `HKCU\Software\EarthLive-Test-…` and removes that key during teardown. Existing login entries stay in place.
- [Display tests](infrastructure/test_displays.py) check the COM interface layout, filtering of disconnected monitors and handling of changes between selection and application.
- [Updater tests](infrastructure/test_software_update.py) cover rejected packages, settings backups, a failed Portable launch and rollback. They use simulated downloads and installer actions.

[The live card test](ui/test_live_card.py) creates an off-screen window with a temporary profile. It verifies both languages and the sidebar layout breakpoints, including the compact sidebar. A browser mock checks the destination before and after a refresh without opening a browser.

## Manual checks before a release

Use a disposable Windows profile or VM for desktop, startup and installer checks. Follow [the Windows build guide](../BUILD.md) for the packaged EXE checks.

1. Launch with a fresh profile. Confirm the wallpaper stays unchanged until you request an update. Try a manual update, change a single monitor and inspect the actual desktop.
2. Switch between English and Russian. Check the tray menu, Settings, About and the exoplanet card. Refreshing the count should leave the wallpaper unchanged.
3. Verify startup at sign-in. Test upgrades of both the installed and Portable editions with a copy of a profile. Check settings, saved images and recovery after an interrupted update.
