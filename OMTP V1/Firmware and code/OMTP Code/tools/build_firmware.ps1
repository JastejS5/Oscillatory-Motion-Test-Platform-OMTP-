# ============================================================================
#  build_firmware.ps1 - compile (and optionally upload) the OMTP firmware
#  using the arduino-cli bundled with Arduino IDE 2.x.
#
#  Usage (PowerShell, from the project folder):
#     .\tools\build_firmware.ps1                 # compile only
#     .\tools\build_firmware.ps1 -Port COM5      # compile + upload
#
#  The Arduino IDE does the same thing: open firmware\OMTP_Firmware\OMTP_Firmware.ino,
#  select Tools > Board > ESP32S3 Dev Module (USB Mode = USB-OTG (TinyUSB),
#  USB CDC On Boot = Disabled, Flash Size = 16MB, PSRAM = OPI PSRAM), then Upload via the UART port.
# ============================================================================
param(
    [string]$Port = "",
    # ESP32-S3 DevKitC-1 N16R8 (WiringDiagram_V3): USB-OTG (TinyUSB) mode, CDC on boot off,
    # 16 MB flash, OPI PSRAM. The native USB pins are used as USB host for the mouse.
    [string]$Fqbn = "esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=default,FlashSize=16M,PSRAM=opi"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$sketch = Join-Path $root "firmware\OMTP_Firmware"

$cli = Get-Command arduino-cli -ErrorAction SilentlyContinue
if ($cli) {
    $cliPath = $cli.Source
} else {
    $cliPath = Join-Path $env:LOCALAPPDATA "Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
}
if (-not (Test-Path $cliPath)) {
    throw "arduino-cli not found. Install Arduino IDE 2.x or put arduino-cli on PATH."
}

$cfg = Join-Path $env:USERPROFILE ".arduinoIDE\arduino-cli.yaml"
$cfgArgs = @()
if (Test-Path $cfg) { $cfgArgs = @("--config-file", $cfg) }

foreach ($lib in @("FastAccelStepper", "VL6180X")) {   # VL6180X = Pololu's library (ToF sensor)
    Write-Host "Checking for the $lib library..."
    $libs = & $cliPath @cfgArgs lib list $lib 2>$null
    if (-not ($libs -match $lib)) {
        Write-Host "Installing $lib..."
        & $cliPath @cfgArgs lib install $lib
    }
}

Write-Host "Compiling $sketch for $Fqbn ..."
& $cliPath @cfgArgs compile --fqbn $Fqbn --warnings default $sketch
if ($LASTEXITCODE -ne 0) { throw "Compile failed." }

if ($Port -ne "") {
    Write-Host "Uploading to $Port ..."
    & $cliPath @cfgArgs upload --fqbn $Fqbn --port $Port $sketch
    if ($LASTEXITCODE -ne 0) { throw "Upload failed." }
}
Write-Host "Done."
