# ESP32 test set-up in Docker

Builds and tests the Solar2S library without installing a compiler, PlatformIO or the
Arduino IDE on your computer. You need Docker Desktop, and Python only for flashing.

It does three things:

| Command | What it does |
|---|---|
| `.\run.ps1` | Checks that the two library copies are identical, runs the host test suite (simulated MAX17261 and INA226), then compiles all five examples and BenchTest for ESP32, ESP32-S3 and ESP32-C3 |
| `.\run.ps1 build` | Builds **BenchTest** for a classic ESP32 and writes one flashable file to `out\BenchTest-esp32dev.bin` |
| `.\flash.ps1 -Port COM5 -Monitor` | Flashes that file from Windows and opens the serial monitor |

The first run builds the image, which downloads the ESP32 toolchains and compiles the
Arduino core. That takes several minutes and about 5 GB of disk. Later runs only compile
the library and the sketches: the full test takes about a minute and one build about
ten seconds.

## The container stays running

`run.ps1` starts one container, `solar2s-esp32-test`, and leaves it running. Each command
is sent to that container. It idles between commands and comes back by itself whenever
Docker starts, until you remove it.

| Command | What it does |
|---|---|
| `.\run.ps1 status` | Shows whether the container is running |
| `.\run.ps1 bash` | Opens a shell in it. The repository is at `/work` (read-only) |
| `.\run.ps1 reset` | Replaces it with a fresh container |
| `.\run.ps1 down` | Stops and removes it. The image stays, so the next command starts it again in seconds |

What that means in practice:

- Edits to the library or a sketch on the host are picked up by the next command. There
  is nothing to restart.
- The full log of each build stays in the container under `/tmp`, for example
  `/tmp/build-BenchTest-esp32dev.log`. Read one with
  `.\run.ps1 cat /tmp/build-BenchTest-esp32dev.log`.
- One test or build runs at a time. A second one started meanwhile stops with a message.
- A change to the `Dockerfile`, `entrypoint.sh` or `project\` rebuilds the image and
  replaces the container on the next command. That and `reset` clear the logs.
- Docker Desktop has to be running. To have the container ready after a reboot, turn on
  "Start Docker Desktop when you sign in to your computer" in Docker Desktop's settings.

## BenchTest: stage 3 of the test plan on a real board

[BenchTest](BenchTest/BenchTest.ino) runs the I²C and firmware steps of
[TEST_PLAN.md](../../docs/TEST_PLAN.md) and prints a line for each:

| Step | What BenchTest does |
|---|---|
| 3.1 | Scans the bus. PASS when 0x36 and 0x40 answer and nothing else does |
| 3.2 | Prints the ModelCfg register (0xDB) and whether bit 3 is set, for the results sheet |
| 3.3 | Reports whether the library's fuel-gauge set-up completed, with the error code if not |
| 3.4–3.6 | Prints pack voltage, cell voltage and current every 2 s for you to compare with a meter |
| 3.7 | Reports whether the solar monitor answers, and prints the panel voltage |
| 3.9 | Press `a`: sets a voltage alert just above the pack voltage and checks that ALRT goes low and releases |

Step 3.8 (the Qwiic sockets) is the same test with the wires moved: press `r` to repeat
the checks.

Wiring, from the board's J4 header:

| J4 pin | To the ESP32 |
|---|---|
| 2 GND | GND |
| 4 SDA | GPIO 21 (classic ESP32) or GPIO 8 (S3 and C3 dev boards) |
| 5 SCL | GPIO 22 (classic ESP32) or GPIO 9 (S3 and C3 dev boards) |
| 6 ALRT | GPIO 4, only for step 3.9 |
| 1 5V | 5V / VIN, optional. Leave it off if the ESP32 is on USB power and you want step 3.6 (idle current) to be valid |
| 3 3V3 | **Not connected** |

BenchTest has not been run on hardware yet. It compiles for all three boards.

## Other sketches and boards

```powershell
.\run.ps1 build SolarStats            # any example by name, for a classic ESP32
.\run.ps1 build BenchTest esp32-s3    # boards: esp32dev, esp32-s3, esp32-c3
.\flash.ps1 -Port COM5 -Image BenchTest-esp32-s3.bin
```

Settings are environment variables, set before the call:

| Variable | Effect | Default |
|---|---|---|
| `BOARDS` | Boards for the test run | `esp32dev esp32-s3 esp32-c3` |
| `ALRT_PIN`, `SDA_PIN`, `SCL_PIN` | BenchTest pins | 4, and the board's default I²C pins |
| `CELL_CAPACITY_MAH` | Capacity of one cell, for BenchTest | 3000 |

## Flashing

Docker Desktop on Windows cannot reach a COM port, so flashing runs on the host:

```powershell
python -m pip install esptool        # once (version 5 or later)
.\flash.ps1 -Port COM5 -Monitor
```

The file in `out\` holds the bootloader, partition table and application, and goes to
offset 0. Find the port in Device Manager under "Ports (COM & LPT)". If the connection
fails, hold the board's BOOT button while it starts.

## Without PowerShell

With the long-running container, from this folder:

```sh
docker compose up -d --build                           # start it
docker compose exec esp32-test solar2s test            # test
docker compose exec esp32-test solar2s build           # BenchTest image
docker compose down                                    # remove it
```

Or one container per run, removed afterwards, from the repository root:

```sh
docker build -t solar2s-esp32-test docker/esp32-test
docker run --rm -v "$PWD:/work:ro" -v "$PWD/docker/esp32-test/out:/out" solar2s-esp32-test          # test
docker run --rm -v "$PWD:/work:ro" -v "$PWD/docker/esp32-test/out:/out" solar2s-esp32-test build    # BenchTest image
```

Either way the command exits with a non-zero status when a check fails, so it can serve
as a CI step. The one-container-per-run form is the one to use there.

## What it does not do

- It does not emulate an ESP32. The host tests run the library against simulated
  chips, and the ESP32 builds only prove that the code compiles and links.
- It does not test the board. That needs the hardware; BenchTest is the firmware for it.
