#!/bin/sh
# Libreria vuota con soname "libwayland-egl.so" (si esegue in un Debian 11 arm64 con gcc):
#   gcc -shared -fPIC -Wl,-soname,libwayland-egl.so -o libwayland-egl.so stub.c && strip libwayland-egl.so
set -e
gcc -shared -fPIC -Wl,-soname,libwayland-egl.so -o libwayland-egl.so "$(dirname "$0")/stub.c"
strip libwayland-egl.so
