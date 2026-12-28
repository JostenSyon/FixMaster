#!/bin/bash
# Builds dist/fixmaster-<version>.zip: the aarch64 program (compiled in Docker, Debian 12 like the console) + launcher + engine.
# Needs Docker running. Usage: ./build.sh
set -e
cd "$(dirname "$0")"
VER="$(head -1 fixmaster/version.txt | tr -d '\r ')"
IMG=fixmaster-build
docker build -q -t "$IMG" docker >/dev/null
mkdir -p build dist
docker run --rm -v "$PWD":/src:ro -v "$PWD/build":/out "$IMG" sh -c '
  gcc -std=gnu11 -O2 -Wall -Wno-unused-function -Wno-format-truncation -Iui -Iui/compat -I/usr/include/SDL2 \
    -o /out/fixmaster-ui ui/fixmaster_ui.c ui/qrcodegen.c -lSDL2 -l:libSDL2_ttf-2.0.so.0 -l:libSDL2_image-2.0.so.0 -lm && strip /out/fixmaster-ui'
python3 - "$VER" <<'PY'
import sys, zipfile, os
ver = sys.argv[1]
out = f"dist/fixmaster-{ver}.zip"
files = [("FixMaster.sh", "FixMaster.sh", 0o755), ("build/fixmaster-ui", "fixmaster/fixmaster-ui", 0o755)]
if os.path.exists("icon.png"): files.append(("icon.png", "fixmaster/icon.png", 0o644))
for n in ("version.txt", "fixmaster.py", "retroarch-diatom.sh", "zy-esudo", "fonts.conf", "make_icon.py", "zy-launch.sh", "zy_look.py", "KIT_VERSION"):
    files.append((f"fixmaster/{n}", f"fixmaster/{n}", 0o644))
files.append(("libs/INDEX.tsv", "fixmaster/libs-index.tsv", 0o644))   # the list of downloadable libraries (the files themselves are not in the package)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for src, dst, mode in files:
        i = zipfile.ZipInfo(dst, date_time=(2026, 1, 1, 0, 0, 0))
        i.external_attr = mode << 16
        i.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(i, open(src, "rb").read())
print(out)
PY
shasum -a 256 "dist/fixmaster-$VER.zip"
