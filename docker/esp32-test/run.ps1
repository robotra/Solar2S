# Sends a command to the Solar2S test container.
#
# The container is started on the first call and then stays running, so later calls
# only compile.  It comes back by itself when Docker starts.
#
#   .\run.ps1                       host tests + compile every sketch for every board
#   .\run.ps1 build                 build BenchTest for a classic ESP32 -> out\BenchTest-esp32dev.bin
#   .\run.ps1 build SolarStats esp32-s3
#   .\run.ps1 bash                  a shell in the container
#
#   .\run.ps1 status                is the container running?
#   .\run.ps1 reset                 replace the container with a fresh one
#   .\run.ps1 down                  stop and remove the container (the image stays)
#
# Optional settings, as environment variables before the call:
#   $env:BOARDS = "esp32dev"        boards for the test run (default: esp32dev esp32-s3 esp32-c3)
#   $env:ALRT_PIN, $env:SDA_PIN, $env:SCL_PIN, $env:CELL_CAPACITY_MAH    for BenchTest
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$composeFile = Join-Path $here "compose.yaml"
$container = "solar2s-esp32-test"
$command = if ($args.Count -gt 0) { $args[0] } else { "test" }

if ($command -eq "status") {
  docker compose -f $composeFile ps --all
  exit $LASTEXITCODE
}
if ($command -eq "down") {
  docker compose -f $composeFile down
  exit $LASTEXITCODE
}

# Start the container, or replace it when the image has changed.  With nothing to do
# this takes about a second.
New-Item -ItemType Directory -Force (Join-Path $here "out") | Out-Null
if (-not (docker images -q $container)) {
  Write-Host "Building the image. The first time this downloads the ESP32 toolchains and takes several minutes."
}
$up = @("up", "-d", "--build")
if ($command -eq "reset") { $up += "--force-recreate" }
docker compose -f $composeFile --progress quiet @up
if ($LASTEXITCODE -ne 0) { throw "Could not start the container. Is Docker Desktop running?" }
if ($command -eq "reset") {
  docker compose -f $composeFile ps --all
  exit $LASTEXITCODE
}

# Settings that are set on the host go into the container for this command only.
$settings = @()
foreach ($name in "BOARDS", "ALRT_PIN", "SDA_PIN", "SCL_PIN", "CELL_CAPACITY_MAH") {
  $value = [Environment]::GetEnvironmentVariable($name)
  if ($value) { $settings += @("-e", "$name=$value") }
}

# With a terminal attached, Ctrl+C reaches the command in the container.  Without one
# (output piped or redirected) Ctrl+C only detaches and the command runs to its end.
$tty = @()
if (-not [Console]::IsInputRedirected -and -not [Console]::IsOutputRedirected) { $tty = @("-it") }

docker exec @tty @settings $container solar2s @args
exit $LASTEXITCODE
