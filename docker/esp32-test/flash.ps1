# Flashes an image built by ".\run.ps1 build" to an ESP32 on a serial port, from Windows.
# Docker Desktop cannot reach a COM port, so flashing runs on the host.
#
#   .\flash.ps1 -Port COM5                                  flashes out\BenchTest-esp32dev.bin
#   .\flash.ps1 -Port COM5 -Image SolarStats-esp32-s3.bin
#   .\flash.ps1 -Port COM5 -Monitor                         flash, then open the serial monitor
#
# Needs Python with esptool 5 or later:   python -m pip install esptool
param(
  [Parameter(Mandatory = $true)][string]$Port,
  [string]$Image = "BenchTest-esp32dev.bin",
  [switch]$Monitor
)
$ErrorActionPreference = "Stop"
$path = if (Test-Path $Image) { (Resolve-Path $Image).Path } else { Join-Path $PSScriptRoot "out\$Image" }
if (-not (Test-Path $path)) { throw "Image not found: $path. Build it first with .\run.ps1 build" }

python -m esptool --port $Port --baud 460800 write-flash 0x0 $path
if ($LASTEXITCODE -ne 0) { throw "Flashing failed. Hold the BOOT button while it connects, and check the port." }

if ($Monitor) {
  Write-Host "Serial monitor at 115200 baud. Ctrl+] to quit."
  python -m serial.tools.miniterm $Port 115200
}
