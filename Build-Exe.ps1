param(
    [ValidateSet('Manual', 'Overwolf')]
    [string]$Edition = (Get-Content (Join-Path $PSScriptRoot 'edition.json') -Raw | ConvertFrom-Json).edition
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path .venv\Scripts\python.exe)) {
    py -3 -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
$Edition = (Get-Culture).TextInfo.ToTitleCase($Edition.ToLowerInvariant())
if ($Edition -eq 'Overwolf' -and !(Test-Path overwolf-bridge)) { throw 'Use the Overwolf source package.' }
& .\.venv\Scripts\python.exe prepare_ocr.py
if ($LASTEXITCODE -ne 0) { throw 'OCR setup failed.' }
$staging = Join-Path $PSScriptRoot '.build-edition'
try {
    New-Item -ItemType Directory -Force -Path $staging | Out-Null
    $config = Join-Path $staging 'edition.json'
    $editionValue = $Edition.ToLowerInvariant()
    Set-Content -LiteralPath $config -Value ('{"edition":"' + $editionValue + '"}') -Encoding Ascii
    & .\.venv\Scripts\python.exe -m PyInstaller --clean --onefile --windowed --name "TennoOverlayRU-$Edition" --add-data "$config;." --add-data "tessdata;tessdata" --collect-all tesserocr --add-binary ".venv\Lib\site-packages\tesserocr.libs\*.dll;tesserocr.libs" run.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
} finally {
    Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host "Built dist\TennoOverlayRU-$Edition.exe."
