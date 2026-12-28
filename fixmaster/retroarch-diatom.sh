# FixMaster: RetroArch -> diatom. ZyperOS non ha RetroArch (la partizione di sistema e' in sola lettura); il suo frontend, diatom,
# esegue i core libretro. Questo file si carica (source) dal mod_ZyperOS.txt, che ogni port legge prima di partire, e definisce una
# funzione col nome del comando dei port libretro: "/usr/bin/retroarch -L core [contenuto]" diventa "diatom --core core [--rom contenuto]".
# Nessun file di sistema e nessun port viene toccato. Come mostrare l'immagine lo sceglie l'utente in FixMaster ($USERDATA_PATH/fixmaster/display-mode):
#   stretch = tutto schermo (l'immagine si deforma), bars = bande nere (proporzioni giuste), blur = bande riempite dall'immagine sfocata (predefinito)
# --- splash dei port (vedi zy-esudo): "$ESUDO ./tools/splash" non parte piu', tutto il resto di "$ESUDO ..." passa invariato.
_fm_dir="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"
# Cartella condivisa di librerie che il sistema non ha (le mette FixMaster): in fondo alla ricerca, mai davanti a quelle di sistema o del port
if [ -d "$_fm_dir/libs" ]; then
  case ":${LD_LIBRARY_PATH:-}:" in *":$_fm_dir/libs:"*) ;; *) export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}$_fm_dir/libs" ;; esac
fi
# fontconfig: il sistema non ha /etc/fonts e le librerie dei port se ne lamentano ("Cannot load default config file"). Si indica una configurazione minima.
if [ -z "${FONTCONFIG_FILE:-}" ] && [ ! -e /etc/fonts/fonts.conf ] && [ -r "$_fm_dir/fonts.conf" ]; then export FONTCONFIG_FILE="$_fm_dir/fonts.conf"; fi
if [ -r "$_fm_dir/zy-esudo" ] && [ -z "${FM_ESUDO_ORIG+x}" ]; then
  export FM_ESUDO_ORIG="$ESUDO"; ESUDO="sh $_fm_dir/zy-esudo"
fi
# --- Weston dei port (crusty): senza CRUSTY_LIBUDEV la sua libudev cerca "libudev.so", che qui non esiste (c'e' solo libudev.so.1),
# richiama se stessa all'infinito e Weston va in segmentation fault. Si indica la libudev vera, se c'e' e se nessuno l'ha gia' impostata.
_fm_udev="${FM_LIBUDEV:-/usr/lib/libudev.so.1}"
if [ -z "${CRUSTY_LIBUDEV:-}" ] && [ -r "$_fm_udev" ]; then export CRUSTY_LIBUDEV="$_fm_udev"; fi
# Se il sistema ha un RetroArch vero, questo file non fa niente: vince il vero (FM_RETROARCH serve solo alle prove).
[ -x "${FM_RETROARCH:-/usr/bin/retroarch}" ] && return 0
/usr/bin/retroarch() {
  local core="" rom="" mode="blur" dia="${ZYPEROS_DIR:-/mnt/SDCARD/ZyperOS}/diatom" f="${USERDATA_PATH:-}/fixmaster/display-mode"
  [ -r "$f" ] && mode="$(head -1 "$f")"
  while [ $# -gt 0 ]; do
    case "$1" in
      -L|--libretro) core="$2"; shift 2 ;;
      -c|--config|--appendconfig|-s|--save|-S|--savestate|--max-frames|--size|--connect|--port) shift 2 ;;
      -*) shift ;;
      *) rom="$1"; shift ;;
    esac
  done
  [ -f "$core" ] || { echo "retroarch (diatom): core not found: $core"; return 1; }
  [ -x "$dia" ] || { echo "retroarch (diatom): missing $dia"; return 1; }
  local view=(--display square --border blur)
  case "$mode" in stretch) view=(--display stretch) ;; bars) view=(--display square) ;; esac
  "$dia" --core "$core" "${view[@]}" ${rom:+--rom "$rom"}
}
