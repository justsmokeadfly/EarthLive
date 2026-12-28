# Локальная сборка для Windows x64

Для сборки EarthLive 1.0.0 нужны Windows x64, Python 3.12 x64 и PyInstaller 6 из `requirements-dev.txt`. Для установщика дополнительно понадобится Inno Setup. Для запуска тестов и сборки Portable он не требуется.

[Устройство приложения](ARCHITECTURE.md) · [Наборы тестов и ручные проверки](tests/README.md) · [Проверки в CI](.github/workflows/ci.yml)

## Окружение и тесты

Выполняйте команды в одной сессии PowerShell из корня репозитория. Пропустите первую строку, если окружение `.venv` уже создано. При ошибке любой команды остановитесь и устраните причину.

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-dev.txt
& $py -m pip check
& $py -m ruff check .
& $py -m ruff check . --select S
& $py -m mypy --ignore-missing-imports --follow-imports=skip .
& $py -m pytest -q -rs
& $py main.py --help
& $py main.py --check-update-runtime v1.0.0
```

Команда `--check-update-runtime v1.0.0` проверяет номер стабильной версии, загрузку модулей обновления и наличие значка без запуска контроллера. Код возврата при успехе равен нулю.

Для пробного запуска используйте `& $py main.py --portable` в рабочей копии без прежней папки `data`. В этом режиме приложение само создаёт `data` рядом с исходниками, включая подкаталоги `cache`, `logs` и `wallpapers`. Параметр `--config` меняет только путь конфигурации. В новом профиле первое автоматическое обновление обоев запланировано через сутки. Для полного выхода используйте меню трея. Закрытие окна скрывает его.

## Сборка Portable

Начните с чистой рабочей копии без предыдущих `dist` и `build`. PyInstaller создаёт `dist\EarthLive` с исполняемым файлом и зависимостями. Упакуйте всю папку после проверки EXE. Пользовательский профиль `data` в поставку не входит.

```powershell
& $py -m PyInstaller --clean EarthLive.spec
$exe = Resolve-Path '.\dist\EarthLive\EarthLive.exe'
$check = Start-Process -FilePath $exe.Path -ArgumentList '--help' -WindowStyle Hidden -PassThru
if (-not $check.WaitForExit(30000) -or $check.ExitCode -ne 0) { throw 'EXE smoke test failed' }
$check = Start-Process -FilePath $exe.Path -ArgumentList '--check-update-runtime', 'v1.0.0' -WindowStyle Hidden -PassThru
if (-not $check.WaitForExit(30000) -or $check.ExitCode -ne 0) { throw 'Update runtime failed' }
if (Test-Path -LiteralPath 'dist\EarthLive\data') { throw 'Portable data present' }
New-Item -ItemType File -Path 'dist\EarthLive\portable.flag'
Compress-Archive -Path 'dist\EarthLive\*' -DestinationPath 'EarthLive-1.0.0-Portable.zip'
```

В архиве `EarthLive-1.0.0-Portable.zip` проверьте наличие `EarthLive.exe`, папки `_internal` с зависимостями и темами CustomTkinter, а также файла `portable.flag`. Распакуйте весь архив в отдельный каталог с правом записи для проверки запуска.

## Сборка установщика

После сборки Portable запустите компилятор Inno Setup. Сценарий [EarthLive.iss](installer/EarthLive.iss) исключает `portable.flag` и пользовательские данные. Если Inno Setup установлен в другом месте, укажите путь к своему `ISCC.exe`.

```powershell
$compiler = Get-ChildItem -Path "${env:ProgramFiles(x86)}\Inno Setup *\ISCC.exe", "$env:ProgramFiles\Inno Setup *\ISCC.exe" -File -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending | Select-Object -First 1
if (-not $compiler) { throw 'Inno Setup compiler not found' }
& $compiler.FullName 'installer\EarthLive.iss'
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed' }
```

Результат сборки находится в `installer\output\EarthLive-1.0.0-Setup.exe`. Сам установщик при сборке не запускается. Проверьте установку в Program Files и перенос данных на чистой виртуальной машине. Для установки потребуются права администратора.

[Правила Git](.gitignore) исключают каталоги `build`, `dist`, `installer/output`, локальный профиль, архивы Portable и манифесты обновления с подписями. Исходный файл `EarthLive.spec` и ресурсы приложения остаются под контролем версий.

## Перед релизом

Сверьте версию в `pyproject.toml`, `installer/EarthLive.iss`, `ui/about_dialog.py`, User-Agent загрузчика и константе `TARGET` в `application/releases.py`. Для стабильного релиза установите `IS_PREVIEW = False` и подставьте его тег в обе команды `--check-update-runtime`. Значения ProductVersion и FileVersion в свойствах Windows берутся из `pyproject.toml` при сборке EXE. Для 1.0.0 имена пакетов в workflow и клиенте совпадают с `EarthLive-1.0.0-Setup.exe` и `EarthLive-1.0.0-Portable.zip`. Для пересборки значка из `assets/orbit.svg` выполните `& $py tools/orbit_icon.py`.

[Windows Release](.github/workflows/release.yml) требует запуска с точного тега и разрешения `id-token: write`. Утилита `tools.release_manifest` распаковывает ZIP по правилам клиента, проверяет запуск и записывает размеры и SHA-256 двух пакетов. Workflow подписывает `EarthLive-1.0.0-update.json` через [Sigstore](https://docs.sigstore.dev/language_clients/python/), проверяет подпись тем же способом, что клиент, и прикладывает манифест и файл `.sigstore.json` к релизу. Перед выпуском проверить актуальность закреплённой версии Sigstore и корневых сертификатов. Подпись манифеста не является подписью Authenticode самого EXE.

Проверьте обновление и восстановление для обеих поставок в Windows. Отправка тега `vX.Y.Z` запускает публикацию на GitHub. При ручном запуске выберите сам тег и укажите его же в поле `release_tag`. Обычная отправка в `main` запускает только CI.
