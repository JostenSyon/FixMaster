#!/bin/sh
# FixMaster: FFmpeg 4.4.5 leggero, solo parti LGPL e senza librerie esterne, per i port che il loro loader lega a libavcodec.so.58 & co.
# Si esegue in un Debian 11 (bullseye) arm64:  docker run --rm --platform linux/arm64 -v "$PWD":/w debian:bullseye-slim sh /w/build-ffmpeg-lean.sh
# Il sorgente ufficiale (ffmpeg-4.4.5.tar.xz, SHA-256 f9514e0d3515aee5a271283df71636e1d1ff7274b15853bcd84e144be416ab07) va messo accanto a questo script.
set -e
echo "deb http://archive.debian.org/debian bullseye main" > /etc/apt/sources.list; echo "deb http://archive.debian.org/debian-security bullseye-security main" >> /etc/apt/sources.list; rm -f /etc/apt/sources.list.d/*
echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99a
apt-get update -qq 2>&1 | tail -2
apt-get install -y -qq --no-install-recommends gcc make xz-utils libc6-dev 2>&1 | tail -3
echo "f9514e0d3515aee5a271283df71636e1d1ff7274b15853bcd84e144be416ab07  /w/ffmpeg-4.4.5.tar.xz" | sha256sum -c -
mkdir -p /build && cd /build && tar xf /w/ffmpeg-4.4.5.tar.xz && cd ffmpeg-4.4.5
./configure --prefix=/build/out --enable-shared --disable-static --disable-programs --disable-doc --disable-autodetect \
  --disable-everything --disable-network --disable-debug --disable-avdevice --disable-avfilter --disable-postproc \
  --enable-small --enable-pic \
  --enable-decoder=h264,vp8,vp9,mpeg4,vorbis,mp3,mp3float,aac,flac,opus,pcm_s16le,pcm_u8,pcm_s16be,pcm_f32le \
  --enable-parser=h264,vp8,vp9,mpeg4video,vorbis,mpegaudio,aac,flac,opus \
  --enable-demuxer=mov,matroska,ogg,mp3,wav,flac,aac,avi \
  --enable-protocol=file
make -j"$(nproc)" >/build/make.log 2>&1 || { tail -20 /build/make.log; exit 1; }
make install >/dev/null 2>&1
mkdir -p /w/out && for f in libavcodec.so.58 libavformat.so.58 libswresample.so.3 libswscale.so.5 libavutil.so.56; do cp -L /build/out/lib/$f /w/out/$f; strip --strip-unneeded /w/out/$f; done
ls -la /w/out
