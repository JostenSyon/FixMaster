# zyperos-kit: launcher comune delle app ZyperOS. Si include (source) dal launcher dell'app, che resta di poche righe:
#
#   #!/bin/bash
#   HERE="$(cd "$(dirname "$0")" && pwd)"; ZY_DIR="$HERE/miaapp"
#   . "$ZY_DIR/zy-launch.sh"
#   zy_launch "MiaApp" "miaapp-ui" ["Testo se manca ZyperOS"]
#   exit 0
#
# Cosa fa (le regole di zy-compat, in un posto solo): controlla che ci sia ZyperOS, legge la console da portmaster/device.txt,
# prepara la mappa dei tasti (R36S_PAD=1), legge accent/tema/lingua (zy_look.py), prova i driver video (quello di ZyperOS per la
# console, poi kmsdrm, poi il default di SDL; si riprova quando l'interfaccia esce con 3) e scrive crash.log se si chiude male.
# Mai valori fissi di una console: driver, cartella dati e mappa pad li da' ZyperOS (docs/consoles.md).
#
# Variabili che l'app puo' impostare prima di zy_launch:
#   ZY_DIR      cartella dell'app con l'eseguibile dell'interfaccia (obbligatoria)
#   ZY_HERE     cartella del launcher (default: il genitore di ZY_DIR); li' va images/ per l'icona dello scaffale
#   ZY_SD       radice della SD (default /mnt/SDCARD; cambia solo nelle prove)
# Funzione opzionale dell'app, chiamata dopo aver preparato l'ambiente e prima di avviare l'interfaccia:
#   zy_app_env  (es. export FILES_BACKUP="$USERDATA_PATH/files-boot-backup")
# Dopo zy_launch: ZY_RC = codice di uscita dell'interfaccia, ZY_DEVICE = nome della console.

ZY_SD="${ZY_SD:-/mnt/SDCARD}"

zy_dev() {   # zy_dev VARIABILE: valore di una variabile di portmaster/device.txt (vuoto se manca)
  [ -r "$ZY_SD/ZyperOS/portmaster/device.txt" ] || return 0
  ( . "$ZY_SD/ZyperOS/portmaster/device.txt" > /dev/null 2>&1; eval "printf '%s' \"\${$1:-}\"" )
}

zy_make_icon() {   # icona dello scaffale: tema chiaro = variante kraft, scuro = accent; solo se l'app ha make_icon.py
  [ -f "$ZY_DIR/make_icon.py" ] || return 0
  local v=kraft name; name="$(basename "$0" .sh)"
  [ "${R36S_THEME_DEFAULT:-2}" = 1 ] && v=accent
  mkdir -p "$ZY_HERE/images" && python3 "$ZY_DIR/make_icon.py" "$ZY_HERE/images/$name-image.png" auto "$v" > /dev/null 2>&1 || true
}

zy_crash_log() {   # zy_crash_log TITOLO BINARIO: crash.log (+ .1) con quello che serve per capire, senza dati personali
  local crash="$ZY_DIR/crash.log" title="$1" bin="$2"
  [ -f "$crash" ] && mv -f "$crash" "$crash.1"
  {
    echo "$title crash report"
    echo "date: $(date '+%F %T')"
    echo "version: $(head -1 "$ZY_DIR/version.txt" 2>/dev/null)   kit: $(head -1 "$ZY_DIR/KIT_VERSION" 2>/dev/null)"
    echo "exit code: $ZY_RC$( [ "$ZY_RC" -gt 128 ] 2>/dev/null && echo " (signal $((ZY_RC - 128)): $(kill -l $((ZY_RC - 128)) 2>/dev/null))" )"
    echo "device: ${ZY_DEVICE:-unknown} ($(uname -m), kernel $(uname -r))"
    echo "video drivers tried:$ZY_TRIED (system said: '${ZY_SYSDRV:-}')"
    echo "SDL_RENDER_DRIVER: ${SDL_RENDER_DRIVER:-}"
    echo "gamecontroller line: $( [ -s /tmp/gamecontrollerdb.txt ] && echo present || echo missing )"
    echo "--- missing libraries"
    if command -v ldd > /dev/null 2>&1; then ldd "$ZY_DIR/$bin" 2>&1 | grep -i "not found" || echo none; else echo "(no ldd)"; fi
    echo "--- ui.log (last 40 lines)"
    tail -n 40 "$ZY_DIR/ui.log" 2>/dev/null
    echo "--- kernel (last relevant lines)"
    dmesg 2> /dev/null | grep -iE "segfault|$bin|killed process|out of memory|drm|pvr|mali|fb[0-9]|sdl" | tail -n 15
  } > "$crash" 2>&1
}

zy_launch() {   # zy_launch TITOLO BINARIO [MESSAGGIO]
  local title="$1" bin="$2" msg="${3:-$1 needs ZyperOS.}"
  : "${ZY_DIR:?ZY_DIR non impostata}"
  : "${ZY_HERE:=$(dirname "$ZY_DIR")}"
  if [ ! -d "$ZY_SD/ZyperOS" ]; then   # altri sistemi: la Brick non ha il terminale, quindi si scrive solo se c'e'
    [ -w /dev/tty1 ] && { printf '\033c\n  %s\n' "$msg" > /dev/tty1; sleep 3; printf '\033c' > /dev/tty1; }
    return 0
  fi
  chmod 755 "$ZY_DIR/$bin" 2>/dev/null
  ZY_DEVICE="$(zy_dev PM_NAME)"
  # mappa dei tasti dal PortMaster di ZyperOS (vuota sulle console senza: pad.h usa quella documentata da ZyperOS)
  printf '%s\n' "$(zy_dev PM_SDL_LINE)" > /tmp/gamecontrollerdb.txt
  export SDL_GAMECONTROLLERCONFIG_FILE=/tmp/gamecontrollerdb.txt R36S_PAD=1 PYTHONDONTWRITEBYTECODE=1
  # la cartella dati la da' ZyperOS per ogni console; il valore dell'R36S solo come ultima risorsa
  export USERDATA_PATH="${USERDATA_PATH:-$ZY_SD/.userdata/r36s}"
  [ -f "$ZY_DIR/zy_look.py" ] && eval "$(python3 "$ZY_DIR/zy_look.py" 2>/dev/null)"   # R36S_ACCENT, R36S_THEME_DEFAULT, R36S_CORNERS, R36S_TONE, R36S_LANG
  zy_make_icon
  type zy_app_env > /dev/null 2>&1 && zy_app_env
  # video: il driver lo sceglie ZyperOS (pvrfb sulla Brick, kmsdrm sull'R36S); kmsdrm solo se nessuno l'ha impostato.
  ZY_SYSDRV="${SDL_VIDEODRIVER:-}"; ZY_TRIED=""
  local drv
  for drv in "${SDL_VIDEODRIVER:-kmsdrm}" kmsdrm "-"; do
    case " $ZY_TRIED " in *" $drv "*) continue ;; esac
    ZY_TRIED="$ZY_TRIED $drv"
    if [ "$drv" = "-" ]; then unset SDL_VIDEODRIVER; else export SDL_VIDEODRIVER="$drv"; fi
    "$ZY_DIR/$bin" "$ZY_DIR" < /dev/null > "$ZY_DIR/ui.log" 2>&1
    ZY_RC=$?
    [ "$ZY_RC" = 3 ] || break   # 3 = SDL non e' partito: si riprova con un altro driver
  done
  [ "$ZY_RC" != 0 ] && zy_crash_log "$title" "$bin"
  zy_make_icon
  return 0
}
