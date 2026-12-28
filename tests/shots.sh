#!/bin/bash
# Screenshot delle schermate in Docker (SDL dummy, nessuna console): tests/shots.sh CARTELLA_FONT CARTELLA_PORTS CARTELLA_USCITA
# FONT = cartella con title.ttf e menu.ttf; PORTS = cartella di port di prova (viene copiata, i fix non toccano l'originale).
set -e
cd "$(dirname "$0")/.."
FONTS="$1"; PORTS="$2"; OUT="$3"; mkdir -p "$OUT"
run() {  # nome  tasti  pannello  tema
  docker run --rm --platform linux/arm64 -v "$PWD":/app:ro -v "$FONTS":/fonts:ro -v "$OUT":/out \
    -e SDL_VIDEODRIVER=dummy -e FIXMASTER_FONTS=/fonts -e FIXMASTER_SHOT="/out/$1.bmp" -e FIXMASTER_KEYS="$2" -e ZY_PANEL="$3" -e R36S_THEME_DEFAULT="$4" -e FIXMASTER_LANG=it -e ZY_SD=/sd \
    -v "$PORTS":/sdsrc:ro fixmaster-test sh -c 'mkdir -p /sd/Roms && cp -r /sdsrc /sd/Roms/Ports && cp -r /app /work && cd /work && ./build/fixmaster-ui /work/fixmaster' 2>&1 | grep -v "^schermo" || true
}
for P in 640x480 1280x720; do for TH in 1 2; do
  run "home-$P-t$TH" "" $P $TH
  run "ports-$P-t$TH" "da" $P $TH
  run "sym-$P-t$TH" "dada" $P $TH
  run "scan-$P-t$TH" "a" $P $TH
  run "fixconfirm-$P-t$TH" "aa" $P $TH
done; done
