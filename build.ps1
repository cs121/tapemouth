$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
$originalPath = $env:Path
$python = if ($env:AETHERFORGE_PYTHON) { $env:AETHERFORGE_PYTHON } else { "$PSScriptRoot\.venv\Scripts\python.exe" }
try {
    $python = (Get-Command $python -CommandType Application | Select-Object -First 1).Source  # its folder is needed below
    & $python native/build.py
    if ($LASTEXITCODE -ne 0) { throw "Audio engine build failed" }
    & $python packaging_hooks/licenses.py build/licenses
    if ($LASTEXITCODE -ne 0) { throw "Collecting the licence texts failed" }
    if (-not (Test-Path 'default-sounds\CREDITS.txt')) {
        & $python packaging_hooks/default_sounds.py
        if ($LASTEXITCODE -ne 0) { throw "Fetching the default sounds failed" }
    }
    # Resolve Windows and wheel DLLs without inheriting unrelated tools' DLL directories.
    $env:Path = "$(Split-Path $python);$env:WINDIR\System32;$env:WINDIR"
    & $python -m PyInstaller --noconfirm --onedir --windowed --name Tapemouth --collect-submodules uvicorn `
        --icon "gui/assets/tapemouth.ico" --add-data "gui/assets/tapemouth.ico;gui/assets" --add-data "gui/assets/help;gui/assets/help" `
        --add-binary "build/engine/aether-engine_artefacts/Release/aether-engine.exe;native" `
        --add-data "build/engine/VST3;VST3" --add-data "default-sounds;default-sounds" `
        --add-data "LICENSE;." --add-data "THIRD_PARTY.md;." --add-data "build/licenses;licenses" `
        --collect-all _soundfile_data --additional-hooks-dir packaging_hooks main.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

    # Qt links to Windows ICU. Remove any foreign ICU copied by a cached analysis.
    $internal = Join-Path $PSScriptRoot 'dist\Tapemouth\_internal'
    Get-ChildItem -LiteralPath $internal -File |
        Where-Object { $_.Name -match '^icu(?:uc|in|dt)[0-9]*\.dll$' } |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName }
} finally {
    $env:Path = $originalPath
    Pop-Location
}
