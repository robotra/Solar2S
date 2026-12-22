# After each build, join bootloader + partition table + boot_app0 + application
# into one image that is flashed at offset 0:  firmware_merged.bin
Import("env")  # noqa: F821  (provided by PlatformIO)

APP_BIN = "$BUILD_DIR/${PROGNAME}.bin"
MERGED_BIN = "$BUILD_DIR/${PROGNAME}_merged.bin"
board = env.BoardConfig()  # noqa: F821


def merge_bin(source, target, env):
    images = env.Flatten(env.get("FLASH_EXTRA_IMAGES", [])) + ["$ESP32_APP_OFFSET", APP_BIN]
    env.Execute(" ".join(['"$PYTHONEXE"', '"$OBJCOPY"', "--chip", board.get("build.mcu", "esp32"),
                          "merge_bin", "-o", MERGED_BIN] + images))


env.AddPostAction(APP_BIN, merge_bin)  # noqa: F821
