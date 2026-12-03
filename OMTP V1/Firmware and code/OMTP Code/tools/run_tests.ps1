# Run the host test suite (analysis, protocol, simulator end-to-end, UI smoke test).
#   .\tools\run_tests.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location (Join-Path $root "host")
try {
    python -m pytest -q @args
} finally {
    Pop-Location
}
