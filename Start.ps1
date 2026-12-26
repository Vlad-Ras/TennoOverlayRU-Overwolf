$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path .venv\Scripts\python.exe)) {
    py -3 -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {throw 'Cannot install dependencies'}
& .\.venv\Scripts\python.exe prepare_ocr.py
if ($LASTEXITCODE -ne 0) {throw 'OCR setup failed'}
& .\.venv\Scripts\python.exe run.py
