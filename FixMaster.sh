#!/bin/bash
# FixMaster: controlla e ripara i port di PortMaster (il lavoro lo fa fixmaster.py, la finestra e' fixmaster-ui).
HERE="$(cd "$(dirname "$0")" && pwd)"; ZY_DIR="$HERE/fixmaster"
. "$ZY_DIR/zy-launch.sh"
# icona dello scaffale: "Informazioni > Y" salva la scelta (auto | default | accent) in $USERDATA_PATH/fixmaster/icon-style.
# zy_launch la rifa a ogni avvio e uscita con la variante del tema: qui la scelta dell'utente ha la precedenza (il kit resta com'e').
zy_make_icon() {
  [ -f "$ZY_DIR/make_icon.py" ] || return 0
  local v=kraft s=""
  [ "${R36S_THEME_DEFAULT:-2}" = 1 ] && v=accent
  [ -r "${USERDATA_PATH:-}/fixmaster/icon-style" ] && s="$(head -1 "$USERDATA_PATH/fixmaster/icon-style")"
  case "$s" in default) v=kraft ;; accent) v=accent ;; esac
  mkdir -p "$ZY_HERE/images" && python3 "$ZY_DIR/make_icon.py" "$ZY_HERE/images/$(basename "$0" .sh)-image.png" auto "$v" > /dev/null 2>&1 || true
}
zy_launch "FixMaster" "fixmaster-ui" "FixMaster needs ZyperOS."
exit 0
