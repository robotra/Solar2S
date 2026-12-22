# Build-and-test image for the Solar2S ESP32 library.
#
#   docker build -t solar2s-esp32-test docker/esp32-test
#
# The image holds g++ (host tests), PlatformIO, the ESP32 Arduino toolchains and
# an Arduino core already compiled for the three boards, so a run only has to
# compile the library and the sketch.  The repository is mounted at run time;
# nothing from it is baked in.  See README.md.
FROM python:3.12-slim-bookworm

ARG PLATFORMIO_VERSION=6.1.18

ENV PLATFORMIO_CORE_DIR=/opt/platformio \
    PLATFORMIO_SETTING_ENABLE_TELEMETRY=No \
    PLATFORMIO_SETTING_CHECK_PLATFORMIO_INTERVAL=3650 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends g++ git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN pip install "platformio==${PLATFORMIO_VERSION}"

# One fixed project directory: every sketch is built in it, so the compiled
# Arduino core is reused.  Building an empty sketch here downloads the platform
# and toolchains and compiles the core for all three boards.
COPY project/ /opt/project/
RUN mkdir -p /opt/project/src /opt/libs \
 && printf '#include <Arduino.h>\nvoid setup() {}\nvoid loop() {}\n' > /opt/project/src/main.cpp \
 && pio run -d /opt/project \
 && rm -rf /opt/project/src

COPY entrypoint.sh /usr/local/bin/solar2s
RUN sed -i 's/\r$//' /usr/local/bin/solar2s && chmod +x /usr/local/bin/solar2s

WORKDIR /work
ENTRYPOINT ["solar2s"]
CMD ["test"]
