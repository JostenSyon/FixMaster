#!/bin/sh
# FixMaster: Allegro 4.4.3.1 con driver SDL2 (finestra, tastiera, mouse) al posto di X11, per i port Allegro 4 su console senza server X.
# Si esegue in un Debian 11 (bullseye) arm64:
#   docker run --rm --platform linux/arm64 -v "$PWD":/w debian:bullseye-slim sh /w/build-allegro-sdl2.sh
# In /w servono: allegro4.4_4.4.3.1.orig.tar.gz (da Debian, SHA-256 ec19dbc9a021244582b4819b3583ee594b50141f9fcf6944a4ed8069cbf8d4d4),
# sdl2.c (il driver) e allegro-sdl2.patch (modifiche a CMakeLists.txt, alunix.h, usystem.c).
set -e
echo "deb http://archive.debian.org/debian bullseye main" > /etc/apt/sources.list
echo "deb http://archive.debian.org/debian-security bullseye-security main" >> /etc/apt/sources.list
rm -f /etc/apt/sources.list.d/*
echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99a
apt-get update -qq 2>&1 | tail -2
apt-get install -y -qq --no-install-recommends gcc g++ make cmake patch pkg-config libsdl2-dev libasound2-dev libc6-dev 2>&1 | tail -2
echo "ec19dbc9a021244582b4819b3583ee594b50141f9fcf6944a4ed8069cbf8d4d4  /w/allegro4.4_4.4.3.1.orig.tar.gz" | sha256sum -c -
mkdir -p /build && cd /build && tar xzf /w/allegro4.4_4.4.3.1.orig.tar.gz && cd allegro-4.4.3.1
mkdir -p src/sdl2 && cp /w/sdl2.c src/sdl2/sdl2.c
patch -p1 < /w/allegro-sdl2.patch
mkdir _b && cd _b
cmake .. -DCMAKE_BUILD_TYPE=Release -DSHARED=ON -DWANT_SDL2=ON -DWANT_X11=OFF -DWANT_MODULES=OFF \
  -DWANT_ALLEGROGL=OFF -DWANT_LOADPNG=OFF -DWANT_LOGG=OFF -DWANT_JPGALLEG=OFF \
  -DWANT_EXAMPLES=OFF -DWANT_TOOLS=OFF -DWANT_TESTS=OFF -DWANT_DEMO=OFF -DWANT_DOCS=OFF > /build/cmake.log 2>&1 || { tail -30 /build/cmake.log; exit 1; }
make -j"$(nproc)" > /build/make.log 2>&1 || { tail -40 /build/make.log; exit 1; }
mkdir -p /w/out && cp -L lib/liballeg.so.4.4* /w/out/ 2>/dev/null || cp -L $(find . -name 'liballeg.so*' | head -1) /w/out/
strip --strip-unneeded /w/out/liballeg.so.4.4* || true
ls -la /w/out
