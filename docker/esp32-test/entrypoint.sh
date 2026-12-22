#!/usr/bin/env bash
# Entry point of the Solar2S ESP32 test image.  See README.md next to the Dockerfile.
#
#   solar2s test                      host tests + compile every sketch for every board
#   solar2s build [SKETCH] [BOARD]    build one sketch, write a flashable image to /out
#   solar2s <anything else>           run that command in the container (e.g. bash)
set -uo pipefail

REPO=${REPO:-/work}          # the repository, mounted read-only
OUT=${OUT:-/out}             # where "build" puts the image
PROJECT=/opt/project         # fixed PlatformIO project; its compiled core is reused
LIBS=/opt/libs               # the library copy PlatformIO builds from
STAGE=/opt/stage             # writable copy of the whole library (host tests)
ALL_BOARDS="esp32dev esp32-s3 esp32-c3"
BOARDS=${BOARDS:-$ALL_BOARDS}
FAILED=0

say()  { printf '\n== %s\n' "$*"; }
pass() { printf '  PASS  %s\n' "$*"; }
fail() { printf '  FAIL  %s\n' "$*"; FAILED=$((FAILED + 1)); }

need_repo() {
  if [ ! -d "$REPO/Solar2S/src" ]; then
    echo "The repository is not mounted at $REPO."
    echo "Run:  docker run --rm -v \"<repo>:/work:ro\" -v \"<repo>/docker/esp32-test/out:/out\" solar2s-esp32-test"
    exit 2
  fi
}

# The container can stay running between commands, and every build uses the one
# project directory, so only one test or build may run at a time.
one_at_a_time() {
  exec 9>/tmp/solar2s.lock
  if ! flock -n 9; then
    echo "Another test or build is still running in this container. Wait for it to finish,"
    echo "or start again with a fresh container:  .\\run.ps1 reset"
    exit 2
  fi
}

# Copies the library out of the read-only mount.  File times are kept, so a build in a
# container that stayed running recompiles only what changed since the last one.
stage_library() {
  rm -rf "$STAGE" "$LIBS"
  mkdir -p "$STAGE" "$LIBS/Solar2S"
  cp -rp "$REPO/Solar2S" "$STAGE/Solar2S"
  cp -rp "$REPO/Solar2S/src" "$REPO/Solar2S/library.json" "$REPO/Solar2S/library.properties" "$LIBS/Solar2S/"
}

chip_of() {
  case "$1" in
    esp32dev) echo esp32 ;;
    esp32-s3) echo esp32s3 ;;
    esp32-c3) echo esp32c3 ;;
    *) echo "unknown" ;;
  esac
}

# Prints the path of a sketch given by name or by path.
find_sketch() {
  local n=$1 p
  for p in "$n" "$REPO/$n" "$REPO/Solar2S/examples/$n/$n.ino" "$REPO/docker/esp32-test/$n/$n.ino"; do
    if [ -f "$p" ]; then echo "$p"; return 0; fi
  done
  return 1
}

# build_one SKETCH_FILE BOARD   -> 0 on success; prints the end of the log on failure
build_one() {
  local sketch=$1 board=$2
  local log="/tmp/build-$(basename "${sketch%.*}")-$board.log"
  rm -rf "$PROJECT/src"
  mkdir -p "$PROJECT/src"
  cp "$sketch" "$PROJECT/src/"
  rm -f "$PROJECT/.pio/build/$board/"firmware*
  local flags=""
  [ -n "${ALRT_PIN:-}" ] && flags="$flags -DALRT_PIN=$ALRT_PIN"
  [ -n "${CELL_CAPACITY_MAH:-}" ] && flags="$flags -DCELL_CAPACITY_MAH=$CELL_CAPACITY_MAH"
  [ -n "${SDA_PIN:-}" ] && flags="$flags -DSDA_PIN=$SDA_PIN"
  [ -n "${SCL_PIN:-}" ] && flags="$flags -DSCL_PIN=$SCL_PIN"
  if PLATFORMIO_BUILD_SRC_FLAGS="$flags" pio run -d "$PROJECT" -e "$board" >"$log" 2>&1 \
     && [ -f "$PROJECT/.pio/build/$board/firmware_merged.bin" ]; then
    SIZES=$(grep -E '^(RAM|Flash):' "$log" | sed -E 's/ +/ /g; s/\[[= ]*\] *//' | tr '\n' ' ')
    return 0
  fi
  echo "---- last lines of $log"
  tail -n 40 "$log"
  echo "----"
  return 1
}

cmd_test() {
  need_repo
  one_at_a_time
  stage_library

  say "Library copies"
  if diff -r -q -x .pio "$REPO/Solar2S" "$REPO/solar_2s_pcb/firmware/Solar2S" >/tmp/copies.log 2>&1; then
    pass "Solar2S/ and solar_2s_pcb/firmware/Solar2S/ are identical"
  else
    cat /tmp/copies.log
    fail "the two library copies differ"
  fi

  say "Host tests (simulated MAX17261 and INA226)"
  if (cd "$STAGE/Solar2S/extras/test" \
      && g++ -std=c++17 -Imocks -I../../src test_solar2s.cpp ../../src/Solar2S.cpp -o /tmp/host_tests) >/tmp/host_build.log 2>&1; then
    if /tmp/host_tests >/tmp/host_run.log 2>&1; then
      tail -n 3 /tmp/host_run.log | sed 's/^/    /'
      pass "host test suite"
    else
      tail -n 40 /tmp/host_run.log
      fail "host test suite"
    fi
  else
    tail -n 40 /tmp/host_build.log
    fail "host test suite did not compile"
  fi

  say "ESP32 builds (boards: $BOARDS)"
  local sketches=() s
  for s in "$REPO"/Solar2S/examples/*/*.ino "$REPO"/docker/esp32-test/BenchTest/BenchTest.ino; do
    [ -f "$s" ] && sketches+=("$s")
  done
  local board name
  for s in "${sketches[@]}"; do
    name=$(basename "${s%.*}")
    for board in $BOARDS; do
      if build_one "$s" "$board"; then pass "$name / $board   $SIZES"; else fail "$name / $board"; fi
    done
  done

  say "Result"
  if [ "$FAILED" -eq 0 ]; then
    echo "  All checks passed."
  else
    echo "  $FAILED check(s) failed."
  fi
  return "$FAILED"
}

cmd_build() {
  need_repo
  one_at_a_time
  stage_library
  local name=${1:-BenchTest} board=${2:-esp32dev} sketch
  case " $ALL_BOARDS " in
    *" $board "*) ;;
    *) echo "Unknown board '$board'. Use one of: $ALL_BOARDS"; exit 2 ;;
  esac
  if ! sketch=$(find_sketch "$name"); then
    echo "Sketch '$name' not found. Give an example name (BasicReadings, SolarStats, ...), BenchTest, or a path to a .ino file."
    exit 2
  fi
  name=$(basename "${sketch%.*}")
  say "Building $name for $board"
  if ! build_one "$sketch" "$board"; then
    fail "$name / $board"
    return 1
  fi
  pass "$name / $board   $SIZES"
  if [ ! -d "$OUT" ] || ! touch "$OUT/.write-test" 2>/dev/null; then
    echo "  $OUT is not a writable mount, so the image stays in the container."
    echo "  Add:  -v \"<repo>/docker/esp32-test/out:/out\""
    return 1
  fi
  rm -f "$OUT/.write-test"
  local image="$name-$board.bin"
  cp "$PROJECT/.pio/build/$board/firmware_merged.bin" "$OUT/$image"
  say "Image written: docker/esp32-test/out/$image"
  echo "  Flash it from the host (offset 0):"
  echo "    python -m esptool --chip $(chip_of "$board") --port <PORT> --baud 460800 write-flash 0x0 docker/esp32-test/out/$image"
  echo "  or:  docker/esp32-test/flash.ps1 -Port <PORT> -Image $image"
}

case "${1:-test}" in
  test)  shift || true; cmd_test "$@" ;;
  build) shift; cmd_build "$@" ;;
  *)     exec "$@" ;;
esac
