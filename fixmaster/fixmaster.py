#!/usr/bin/env python3
"""FixMaster: checks the PortMaster ports installed on a ZyperOS / dArkOS handheld
and fixes the known problems.

Rules of the engine:
  * scan and diagnose NEVER change anything and NEVER start a port;
  * every fix saves what it changes in <Ports>/.fixmaster-backup/<timestamp>/ first,
    so `undo` can put everything back;
  * nothing is deleted: "removing" a file means moving it into that backup.

Usage:
  fixmaster.py scan                         check every port (static, no launch)
  fixmaster.py port NAME [--symptom S]      check one port, S narrows the search
  fixmaster.py ports                        list the PortMaster ports (one per line)
  fixmaster.py fix FIX_ID [PORT]            apply one fix (from a finding)
  fixmaster.py issue-url NAME [--symptom S] print a prefilled GitHub issue URL (for the QR code)
  fixmaster.py history                      fixes installed (not yet removed), newest first
  fixmaster.py undo [SESSION]               remove one fix (default: the newest); a later fix on the same file must go first
  Options: --json / --tsv  machine readable output   --lang it|en   --ports DIR

Symptoms (S): black-home  black-audio  no-input  wont-start  portmaster-crash
"""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.parse

VERSION = "0.5.0"

ARM64, ARMHF = "aarch64", "armhf"
SYMPTOMS = ("black-home", "black-audio", "no-input", "wont-start", "portmaster-crash")
# findings that matter for each symptom ("*" = always shown)
SYMPTOM_TAGS = {
    "black-home": {"arch", "libs", "runtime", "script", "log", "portjson", "data"},
    "black-audio": {"video", "log", "runtime"},
    "no-input": {"input", "log"},
    "wont-start": {"script", "portjson", "runtime", "arch", "libs", "data", "log"},
    "portmaster-crash": {"portjson", "junk"},
}
SEV_ORDER = {"error": 0, "warn": 1, "info": 2}

# QR -> GitHub issue form: the title says port + symptom and the form gets the problem codes FixMaster found.
# The URL is kept under ~270 characters so the QR stays a coarse code that any phone reads from a 640x480 screen
# (QR version 10 with low error correction: 57 modules, 5 px each, 8 px full screen).
ISSUE_URL = "https://github.com/JostenSyon/FixMaster/issues/new"
ISSUE_TEMPLATE = "port-problem.yml"
ISSUE_URL_MAX = 270
SYMPTOM_TITLES = {
    "black-home": ("Ritorno alla home", "Returns to home"),
    "black-audio": ("Schermo nero con audio", "Black screen with audio"),
    "no-input": ("Gioco avviato, controlli assenti", "Game started, no controls"),
    "wont-start": ("Non parte (errore a schermo)", "Does not start (on-screen error)"),
    "portmaster-crash": ("Crash di PortMaster", "PortMaster crash"),
    "other": ("Altro problema", "Other problem"),
}
# exact option labels of the form's symptom dropdown (must match .github/ISSUE_TEMPLATE/port-problem.yml)
SYMPTOM_OPTIONS = {
    "black-home": "Ritorno alla home / Returns to home",
    "black-audio": "Schermo nero con audio / Black screen with audio",
    "no-input": "Gioco avviato, controlli assenti / Game started, no controls",
    "wont-start": "Non parte (errore a schermo) / Does not start (on-screen error)",
    "portmaster-crash": "Crash di PortMaster / PortMaster crash",
    "other": "Altro / Other",
}

# ----------------------------------------------------------------- texts (it, en)
TXT = {
    "pj_invalid": ("port.json non valido: PortMaster non riesce a leggerlo.",
                   "port.json is not valid JSON: PortMaster cannot read it."),
    "pj_runtime": ("port.json senza il campo \"runtime\": PortMaster va in crash (KeyError) all'avvio.",
                   "port.json has no \"runtime\" field: PortMaster crashes (KeyError) on start."),
    "pj_arch": ("port.json senza il campo \"arch\" (es. [\"aarch64\"]): PortMaster lo usa solo per scegliere su quali dispositivi proporre il port da scaricare. Il port installato funziona lo stesso: non e' un errore.",
                "port.json has no \"arch\" field (e.g. [\"aarch64\"]): PortMaster only uses it to decide which devices a downloadable port is offered to. The installed port runs fine: this is not an error."),
    "no_folder": ("La cartella del port manca: lo script non ha niente da avviare.",
                  "The port folder is missing: the script has nothing to run."),
    "rt_missing_users": ("{2}: manca la libreria \"{0}\" ({1}, si scarica con il Wi-Fi). Senza, questi port si chiudono o restano neri.",
                         "{2}: the library \"{0}\" is missing ({1}, downloaded over Wi-Fi). Without it these ports close or stay black."),
    "rt_missing": ("Serve il runtime \"{0}\" e non e' installato: senza, il port si chiude o resta nero. Si scarica ({1}, serve il Wi-Fi).",
                   "Needs the \"{0}\" runtime and it is not installed: without it the port closes or stays black. It can be downloaded ({1}, needs Wi-Fi)."),
    "rt_unknown": ("Serve il runtime {0} e non so dove scaricarlo: apri PortMaster una volta con il Wi-Fi. Oppure copia {0}.squashfs in {1}.",
                   "Needs the {0} runtime and I do not know where to download it: open PortMaster once with Wi-Fi. Or copy {0}.squashfs to {1}."),
    "armhf_ok": ("Port a 32 bit: il sistema ha il loader armhf e le librerie lib32, dovrebbe partire.",
                 "32-bit port: the system has the armhf loader and lib32 libraries, it should start."),
    "armhf_no": ("Port a 32 bit ma manca il loader armhf o la cartella lib32: non puo' partire.",
                 "32-bit port but the armhf loader or lib32 is missing: it cannot start."),
    "wrong_arch": ("{0} e' un eseguibile {1} ma il port dichiara {2}: \"exec format error\".",
                   "{0} is a {1} executable but the port says {2}: \"exec format error\"."),
    "libs_missing": ("{0} cerca librerie che non ci sono: {1}.",
                     "{0} needs libraries that are not there: {1}."),
    "script_splash": ("Lo script lancia lo splash del port (tools/splash) insieme al gioco: due programmi aprono lo schermo insieme e il gioco resta nero (\"Could not queue pageflip\"). Si risolve per tutti i port con una regola sola, senza toccare lo script.",
                      "The script starts the port splash (tools/splash) together with the game: two programs open the screen at once and the game stays black (\"Could not queue pageflip\"). One rule fixes it for all ports, without editing the script."),
    "script_weston": ("Questo port usa Weston (il pacchetto grafico di PortMaster) e su ZyperOS per ora non parte: resta sulla schermata di caricamento. Non e' un tuo errore e non c'e' una correzione da applicare: serve un aggiornamento di ZyperOS. Puoi chiudere il port con il tasto di uscita.",
                      "This port uses Weston (PortMaster's graphics package) and does not start on ZyperOS yet: it stays on the loading screen. It is not your mistake and there is no fix to apply: ZyperOS needs an update. You can leave the port with the exit key."),
    "script_weston_allegro": ("Questo port usa Weston, che su ZyperOS per ora non parte, ma il gioco e' fatto con Allegro 4: FixMaster lo avvia senza Weston, con una sua libreria SDL2 ({0}, serve il Wi-Fi). Non cambia nessun file del port: vale per tutti i giochi Allegro 4.",
                              "This port uses Weston, which does not start on ZyperOS yet, but the game is made with Allegro 4: FixMaster runs it without Weston, using its own SDL2 library ({0}, needs Wi-Fi). No file of the port is changed: it works for every Allegro 4 game."),
    "script_weston_allegro_ok": ("Questo port usa Weston, che su ZyperOS non parte: FixMaster lo avvia senza Weston con la sua libreria Allegro+SDL2 (gia' installata).",
                                 "This port uses Weston, which does not start on ZyperOS: FixMaster runs it without Weston using its Allegro+SDL2 library (already installed)."),
    "lib_gpu_blob": ("Il port contiene una libreria grafica di un altro dispositivo ({0}, {1}) che impedisce di aprire lo schermo: si sente l'audio ma l'immagine non compare. Posso metterla da parte (si annulla) e usare al suo posto una libreria vuota di FixMaster, di pochi KB.",
                     "The port ships a graphics driver library from another device ({0}, {1}) that stops the screen from opening: you hear audio but see no picture. I can set it aside (undoable) and use an empty FixMaster library of a few KB instead."),
    "script_retroarch": ("Lo script lancia RetroArch e su ZyperOS non c'e': il port non fa nulla. Si puo' far girare il core con diatom, il frontend di ZyperOS (vale per tutti i port libretro).",
                         "The script starts RetroArch, which does not exist on ZyperOS: the port does nothing. The core can run through diatom, ZyperOS's own frontend (works for every libretro port)."),
    "script_retroarch_nofix": ("Lo script lancia RetroArch, che non c'e' su questo sistema.",
                               "The script starts RetroArch, which this system does not have."),
    "script_syntax": ("Lo script ha un errore di sintassi e si ferma subito.",
                      "The script has a syntax error and stops at once."),
    "script_noexec_loader": ("Lo script usa {0} che non e' sul sistema.",
                             "The script uses {0}, which is not on this system."),
    "gptk_hat": ("I tasti direzionali vengono lasciati al gioco (hat SDL), ma il pad della R36S ha la croce "
                 "fatta di pulsanti: il gioco non vede la croce. Serve la mappa con le frecce da tastiera.",
                 "The d-pad is left to the game (SDL hat) but the R36S pad has its d-pad as buttons: the game "
                 "never sees it. It needs the keyboard-arrows map."),
    "junk_appledouble": ("{0} file spazzatura del Mac (\"._*\", .DS_Store, __MACOSX): PortMaster li segnala come errore. Si cancellano, non serve ripristinarli.",
                         "{0} Mac trash items (\"._*\", .DS_Store, __MACOSX): PortMaster reports them as errors. They are deleted, nothing to restore."),
    "data_needed": ("Questo port richiede i file del gioco originale (non inclusi). Senza, schermo nero o ritorno alla home.",
                    "This port needs the original game's files (not included). Without them: black screen or back to home."),
    "data_empty": ("La cartella del port e' quasi vuota: mancano i file del gioco.",
                   "The port folder is almost empty: game files are missing."),
    "log_pageflip": ("Il log dice \"Could not queue pageflip\": il gioco non riesce ad avere lo schermo (DRM). "
                     "Schermo nero con audio. Causa ancora in studio, nessuna correzione automatica sicura.",
                     "The log says \"Could not queue pageflip\": the game cannot get the display (DRM). "
                     "Black screen with sound. Cause still under study, no safe automatic fix."),
    "log_novideo": ("Il log dice \"No available video device\": SDL non ha trovato lo schermo.",
                    "The log says \"No available video device\": SDL found no display."),
    "log_game_file": ("Mancano i file del gioco ({0}): non sono inclusi nel port, vanno copiati dalla tua copia originale nella cartella del port. Da qui non c'e' niente da correggere.",
                      "Game files are missing ({0}): they are not included in the port, copy them from your own copy into the port folder. Nothing to fix from here."),
    "log_game_nofile": ("Mancano i file del gioco: non sono inclusi nel port, vanno copiati dalla tua copia originale nella cartella del port. Da qui non c'e' niente da correggere.",
                        "Game files are missing: they are not included in the port, copy them from your own copy into the port folder. Nothing to fix from here."),
    "log_missing_lib": ("Manca la libreria {0} e non so dove scaricarla. Copia il file (aarch64) in {1}.",
                        "Missing library {0} and I do not know where to download it. Copy the file (aarch64) to {1}."),
    "log_fontconfig": ("Il port cerca la configurazione dei font (fontconfig) e il sistema non ce l'ha: i testi potrebbero mancare. Si risolve per tutti i port con la regola \"Sistema RetroArch e splash per tutti i port\", che indica una configurazione minima con i font di ZyperOS.",
                       "The port looks for the font configuration (fontconfig) and the system has none: text may be missing. One rule fixes it for all ports (\"RetroArch system and splash for all ports\"), pointing to a minimal configuration with ZyperOS's fonts."),
    "log_missing_lib_dl": ("Manca la libreria {0}. Posso scaricarla ({1}, serve il Wi-Fi) in una cartella comune a tutti i port.",
                           "Missing library {0}. I can download it ({1}, needs Wi-Fi) into a folder shared by all ports."),
    "dl_manual": (" Se non riesce: scarica a mano {0}.squashfs e copialo in {1}.", " If it keeps failing: download {0}.squashfs yourself and copy it to {1}."),
    "log_exec": ("Il log dice \"Exec format error\": eseguibile per un'architettura sbagliata.",
                 "The log says \"Exec format error\": executable built for the wrong architecture."),
    "log_perm": ("Il log riporta \"Permission denied\": un file o uno schermo non e' accessibile.",
                 "The log reports \"Permission denied\": a file or the display is not accessible."),
    "log_segv": ("Il log riporta un crash (segmentation fault / illegal instruction).",
                 "The log reports a crash (segmentation fault / illegal instruction)."),
    "log_nofile": ("Il log riporta un file mancante: {0}.", "The log reports a missing file: {0}."),
    "log_none": ("Nessun log di questo port: probabilmente non e' mai stato avviato o lo script si ferma prima di crearlo.",
                 "No log for this port: it was probably never started, or the script stops before creating it."),
    "stick_dpad_info": ("Il pad e' collegato ma il port non ha una mappa tasti riconosciuta: se i tasti non rispondono "
                        "serve una mappa .gptk.",
                        "The pad is connected but this port has no recognised key map: if buttons do nothing it needs "
                        "a .gptk map."),
}

FIXES = {
    "pj_add_runtime": ("Aggiungi \"runtime\": [] a port.json", "Add \"runtime\": [] to port.json"),
    "gptk_force_arrows": ("Usa la mappa con le frecce nello script", "Use the arrows map in the script"),
    "junk_move": ("Cancella i file spazzatura del Mac", "Delete the Mac trash files"),
    "rt_download": ("Scarica i runtime mancanti", "Download the missing runtimes"),
    "allegro_sdl2": ("Avvia senza Weston", "Run without Weston"),
    "wayland_egl_stub": ("Sostituisci con la libreria vuota", "Replace with the empty library"),
    "lib_download": ("Scarica la libreria mancante", "Download the missing library"),
    "rt_download_one": ("Scarica questa libreria", "Download this library"),
    "retroarch_diatom": ("Sistema RetroArch e splash per tutti i port", "Fix RetroArch and splash for all ports"),
}


class Ctx:
    def __init__(self, ports_dir, lang="it"):
        self.ports = ports_dir
        self.lang = 0 if lang == "it" else 1
        self.pm = os.path.join(ports_dir, "PortMaster")
        self.libs = os.path.join(self.pm, "libs")
        self.machine = os.uname().machine
        self.zy_sd = os.environ.get("ZY_SD") or os.path.dirname(os.path.dirname(os.path.abspath(ports_dir)))
        self.arch = "aarch64" if self.machine in ("aarch64", "arm64") else self.machine

    def t(self, key, *a):
        s = TXT[key][self.lang]
        return s.format(*a) if a else s

    def fx(self, key):
        return FIXES[key][self.lang]


class Finding(dict):
    def __init__(self, ctx, sev, tag, port, key, *args, fix=None, **extra):
        super().__init__(sev=sev, tag=tag, port=port, id=key, text=ctx.t(key, *args), fix=None)
        if fix:
            self["fix"] = fix
            self["fix_label"] = ctx.fx(fix)
        self.update(extra)


# ----------------------------------------------------------------- helpers
def read_text(path, limit=400000):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return None


def elf_arch(path):
    """aarch64 / armhf / other / None (not ELF)."""
    try:
        with open(path, "rb") as f:
            h = f.read(20)
    except OSError:
        return None
    if len(h) < 20 or h[:4] != b"\x7fELF":
        return None
    machine = struct.unpack("<H", h[18:20])[0]
    return {183: ARM64, 40: ARMHF, 62: "x86_64", 3: "x86"}.get(machine, "other(%d)" % machine)


def iter_files(root, max_depth=3, cap=4000):
    n = 0
    base = root.rstrip("/").count("/")
    for d, dirs, files in os.walk(root):
        if d.count("/") - base >= max_depth:
            dirs[:] = []
        for fn in files:
            n += 1
            if n > cap:
                return
            yield os.path.join(d, fn)


def loader_for(arch):
    cands = {ARM64: ["/lib/ld-linux-aarch64.so.1", "/lib64/ld-linux-aarch64.so.1"],
             ARMHF: ["/lib/ld-linux-armhf.so.3"]}.get(arch, [])   # other architectures (x86_64 files shipped in many ports): nothing to check
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def missing_libs(binary, arch, extra_paths):
    """Ask the dynamic loader which libraries it cannot find."""
    ld = loader_for(arch)
    if not ld:
        return None
    lp = list(extra_paths)
    lp += ["/usr/lib32", "/lib32"] if arch == ARMHF else ["/usr/lib", "/lib"]
    try:
        r = subprocess.run([ld, "--library-path", ":".join(lp), "--list", binary],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.decode("utf-8", "replace")
    return sorted(set(re.findall(r"^\s*(\S+)\s*=>\s*not found", out, re.M)))


# ----------------------------------------------------------------- runtimes
def human_size(n):
    return "%.0f MB" % (n / 1048576.0) if n >= 1048576 else "%d KB" % max(1, n // 1024)


def runtime_installed(ctx, base):
    return os.path.isdir(ctx.libs) and os.path.isfile(os.path.join(ctx.libs, base + ".squashfs"))


def runtime_remote(ctx, base):
    """{url, md5, size} that PortMaster itself keeps in config/runtimes.json, or None."""
    try:
        with open(os.path.join(ctx.pm, "config", "runtimes.json")) as f:
            d = json.load(f)
        r = d[base + ".squashfs"]["remote"]
        r = r.get(ctx.arch) or r.get("aarch64")
        if r and r.get("url") and r.get("md5"):
            return {"url": r["url"], "md5": r["md5"], "size": int(r.get("size") or 0)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


CANCEL_FILE = "/tmp/fixmaster.cancel"


def download_runtime(ctx, base, sess, progress):
    """Downloads one runtime into PortMaster/libs, md5-checked like PortMaster does. Returns "ok" or an error text."""
    import hashlib
    import urllib.request
    info = runtime_remote(ctx, base)
    if not info:
        return ("runtime sconosciuto: " if ctx.lang == 0 else "unknown runtime: ") + base + ctx.t("dl_manual", base, ctx.libs)
    os.makedirs(ctx.libs, exist_ok=True)
    dst = os.path.join(ctx.libs, base + ".squashfs")
    part = dst + ".fixmaster-part"
    try:
        free = shutil.disk_usage(ctx.libs).free
    except OSError:
        free = 1 << 60
    if info["size"] and free < info["size"] + (64 << 20):
        return ("spazio insufficiente: servono %s" if ctx.lang == 0 else "not enough space: %s needed") % human_size(info["size"])
    if os.path.exists(CANCEL_FILE):
        os.remove(CANCEL_FILE)
    md5 = hashlib.md5()
    done = 0
    try:
        req = urllib.request.Request(info["url"], headers={"User-Agent": "FixMaster/" + VERSION})
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as out:
            total = int(r.headers.get("content-length") or info["size"] or 0)
            last = 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                md5.update(chunk)
                done += len(chunk)
                if os.path.exists(CANCEL_FILE):
                    raise KeyboardInterrupt
                if time.time() - last > 0.4:
                    last = time.time()
                    progress(base, done, total)
        progress(base, done, total)
    except KeyboardInterrupt:
        _rm(part)
        return "annullato" if ctx.lang == 0 else "cancelled"
    except Exception as e:
        _rm(part)
        return ("download non riuscito (%s): controlla il Wi-Fi" if ctx.lang == 0 else "download failed (%s): check Wi-Fi") % type(e).__name__ + ctx.t("dl_manual", base, ctx.libs)
    if md5.hexdigest() != info["md5"]:
        _rm(part)
        return ("md5 non corrisponde: file scartato." if ctx.lang == 0 else "md5 mismatch: file discarded.") + ctx.t("dl_manual", base, ctx.libs)
    os.replace(part, dst)
    log_action(sess, {"type": "delete_new", "file": os.path.relpath(dst, ctx.ports)})
    return "ok"


LIBS_URL = "https://raw.githubusercontent.com/JostenSyon/FixMaster/main/libs/aarch64"
SYSLIB_DIRS = ["/usr/lib", "/lib", "/usr/lib64", "/lib64"]


def libs_url():
    return (os.environ.get("FIXMASTER_LIBS_URL") or LIBS_URL).rstrip("/")


def shared_libs_dir(ctx):
    return os.path.join(ctx.ports, "fixmaster", "libs")


def libs_index():
    """soname -> {sha, size}: the list of single libraries FixMaster knows how to download (libs-index.tsv next to the engine, or libs/INDEX.tsv in the repo)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "libs-index.tsv"), os.path.join(here, "..", "libs", "INDEX.tsv")):
        t = read_text(cand)
        if t is None:
            continue
        idx = {}
        for line in t.splitlines():
            c = line.split("\t")
            if len(c) >= 3 and re.fullmatch(r"[A-Za-z0-9._+-]+(/[A-Za-z0-9._+-]+)?", c[0]) and ".." not in c[0] and re.fullmatch(r"[0-9a-f]{64}", c[1]):
                idx[c[0]] = {"sha": c[1], "size": int(c[2] or 0)}
        return idx
    return {}


def elf_needed(path):
    """DT_NEEDED names of a little-endian ELF64 file ([] if it is not one)."""
    import struct
    try:
        with open(path, "rb") as f:
            d = f.read()
        if d[:4] != b"\x7fELF" or d[4] != 2 or d[5] != 1:
            return []
        shoff, = struct.unpack_from("<Q", d, 0x28)
        shentsize, shnum = struct.unpack_from("<HH", d, 0x3A)
        secs = [struct.unpack_from("<IIQQQQIIQQ", d, shoff + i * shentsize) for i in range(shnum)]
        out = []
        for sh in secs:
            if sh[1] == 6:   # SHT_DYNAMIC
                stroff = secs[sh[6]][4]
                for o in range(sh[4], sh[4] + sh[5], 16):
                    tag, val = struct.unpack_from("<qQ", d, o)
                    if tag == 0:
                        break
                    if tag == 1:
                        e = d.index(b"\0", stroff + val)
                        out.append(d[stroff + val:e].decode("ascii", "replace"))
        return out
    except Exception:
        return []


def syslib_present(ctx, so):
    dirs = os.environ.get("FIXMASTER_SYSLIBS")
    dirs = dirs.split(":") if dirs is not None else SYSLIB_DIRS
    return any(os.path.exists(os.path.join(d, so)) for d in dirs + [shared_libs_dir(ctx)])


def download_lib(ctx, so, sess, progress, seen=None):
    """One library (and what it needs and the system lacks) into fixmaster/libs, sha256-checked. Returns "ok" or an error text."""
    import hashlib
    import urllib.request
    seen = seen if seen is not None else set()
    if so in seen:
        return "ok"
    seen.add(so)
    idx = libs_index()
    info = idx.get(so)
    if not info:
        return ("libreria sconosciuta: " if ctx.lang == 0 else "unknown library: ") + so
    d = shared_libs_dir(ctx)
    dst = os.path.join(d, so)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    part = dst + ".fixmaster-part"
    if not os.path.exists(dst):
        sha = hashlib.sha256()
        done = 0
        try:
            req = urllib.request.Request(libs_url() + "/" + so, headers={"User-Agent": "FixMaster/" + VERSION})
            with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as out:
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    sha.update(chunk)
                    done += len(chunk)
                    progress(so, done, info["size"])
        except Exception as e:
            _rm(part)
            return (("download non riuscito (%s): controlla il Wi-Fi. Se non riesce: procurati il file %s (per aarch64) e copialo in %s"
                     if ctx.lang == 0 else "download failed (%s): check Wi-Fi. If it keeps failing: get the file %s (for aarch64) and copy it to %s")
                    % (type(e).__name__, so, d))
        if sha.hexdigest() != info["sha"]:
            _rm(part)
            return ("sha256 non corrisponde per %s: file scartato" if ctx.lang == 0 else "sha256 mismatch for %s: file discarded") % so
        os.chmod(part, 0o755)
        os.replace(part, dst)
        log_action(sess, {"type": "delete_new", "file": os.path.relpath(dst, ctx.ports)})
    for n in elf_needed(dst):
        if not syslib_present(ctx, n) and n in idx:
            r = download_lib(ctx, n, sess, progress, seen)
            if r != "ok":
                return r
    return "ok"


ALLEGRO_SDL2 = "allegro-sdl2/liballeg.so.4.4"


def allegro_sdl2_lib(ctx):
    return os.path.join(shared_libs_dir(ctx), ALLEGRO_SDL2)


def uses_allegro4(p):
    """True if the port brings Allegro 4 (liballeg.so.4.4 in its folder, two levels deep at most)."""
    if not p.folder:
        return False
    base = p.folder.rstrip("/")
    for root, dirs, files in os.walk(base):
        if root[len(base):].count(os.sep) >= 2:
            dirs[:] = []
        if "liballeg.so.4.4" in files:
            return True
    return False


def fix_allegro_sdl2(ctx, p, sess):
    def progress(n, done, total):
        print("P\t%s\t%d\t%d" % (os.path.basename(n), done, total), flush=True)
    r = download_lib(ctx, ALLEGRO_SDL2, sess, progress)
    if r != "ok":
        return r
    if not shim_installed(ctx) and os.path.isfile(mod_file(ctx)):
        return fix_retroarch_diatom(ctx, p, sess)   # the launch filter lives in the same rule
    return "ok"


def fix_lib_download(ctx, p, sess):
    names = [f["lib"] for f in check_log(ctx, p) if f.get("lib")]
    if not names:
        return "nothing to download"

    def progress(n, done, total):
        print("P\t%s\t%d\t%d" % (n, done, total), flush=True)
    for so in names:
        r = download_lib(ctx, so, sess, progress)
        if r != "ok":
            return r
    return "ok"


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


# ----------------------------------------------------------------- retroarch -> diatom
SHIM_MARK = "# FixMaster: retroarch via diatom"


def diatom_path(ctx):
    return os.path.join(ctx.zy_sd, "ZyperOS", "diatom")


def mod_file(ctx):
    """The file ZyperOS copies to PortMaster/mod_ZyperOS.txt before each port; every port script sources it."""
    return os.path.join(ctx.zy_sd, "ZyperOS", "portmaster", "mod_ZyperOS.txt")


def shim_installed(ctx):
    t = read_text(mod_file(ctx)) or ""
    return SHIM_MARK in t


def fix_retroarch_diatom(ctx, p, sess):
    """One guarded line in mod_ZyperOS.txt that loads FixMaster's retroarch->diatom function. Undo restores the file."""
    mf = mod_file(ctx)
    shim = os.path.join(ctx.ports, "fixmaster", "retroarch-diatom.sh")
    if not os.path.isfile(mf):
        return "ZyperOS files not found"
    if not os.path.isfile(shim):
        return "retroarch-diatom.sh missing"
    text = read_text(mf)
    if SHIM_MARK in text:
        return "already installed"
    rel = save_original(ctx, sess, mf)
    block = ('\n%s (diatom runs the libretro core; see Ports/fixmaster/retroarch-diatom.sh). Remove this line to undo.\n'
             '[ -r "$controlfolder/../fixmaster/retroarch-diatom.sh" ] && . "$controlfolder/../fixmaster/retroarch-diatom.sh"\n') % SHIM_MARK
    with open(mf, "a") as f:
        f.write(block)
    r = subprocess.run(["bash", "-n", mf], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        shutil.copy2(stored(sess, rel), mf)
        return "syntax check failed, reverted"
    log_action(sess, {"type": "restore", "file": rel})
    return "ok"


# ----------------------------------------------------------------- port discovery
class Port:
    def __init__(self, name, script, folder, meta, meta_path):
        self.name, self.script, self.folder = name, script, folder
        self.meta, self.meta_path = meta, meta_path   # meta: dict | None | "invalid"

    @property
    def attr(self):
        return self.meta.get("attr", {}) if isinstance(self.meta, dict) else {}


SKIP_SCRIPTS = {"PortMaster.sh"}


def discover(ctx):
    ports = []
    for fn in sorted(os.listdir(ctx.ports)):
        if not fn.endswith(".sh") or fn.startswith("._") or fn in SKIP_SCRIPTS:
            continue
        script = os.path.join(ctx.ports, fn)
        if not os.path.isfile(script):
            continue
        text = read_text(script) or ""
        folder = None
        m = re.search(r'GAMEDIR\s*=\s*"?/\$\{?directory\}?/ports/([^"\s/]+)', text) \
            or re.search(r'^\s*(?:export\s+)?\w+\s*=\s*"?/\$\{?directory\}?/ports/([^"\s/]+)', text, re.M)   # some scripts name it otherwise (CONFIGFOLDER...)
        if m:
            folder = os.path.join(ctx.ports, m.group(1))
        meta, meta_path = None, None
        # port.json: next to the folder of the port
        cands = [folder] if folder else []
        for d in cands:
            p = os.path.join(d, "port.json")
            if os.path.isfile(p):
                meta_path = p
                try:
                    meta = json.loads(read_text(p))
                except (ValueError, TypeError):
                    meta = "invalid"
        ports.append(Port(fn[:-3], script, folder, meta, meta_path))
    return ports


def is_portmaster_script(text):
    return "control.txt" in text and "controlfolder" in text


# ----------------------------------------------------------------- checks
def script_runtimes(p):
    """Runtimes the launch script itself names (runtime="frt_3.2.3", libs/xxx.squashfs), without $variables."""
    text = read_text(p.script) if getattr(p, "script", None) else None
    if not text or "\x00" in text[:400000]:
        return []
    names = []
    code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
    for line in code.splitlines():
        for m in re.finditer(r"\b(\w*runtime\w*)=[\"']?([A-Za-z0-9][A-Za-z0-9_.\-]*?)(?:\.squashfs)?[\"']?(?=\s|$|;)", line):
            # only when the script mounts it as <name>.squashfs: Songo5's runtime="sbc_4_3_rcv12" is a program inside the port, not a library
            if re.search(r"\$\{?%s\}?\.squashfs" % re.escape(m.group(1)), code) and m.group(2) not in names:
                names.append(m.group(2))
        for m in re.finditer(r"libs/([A-Za-z0-9][A-Za-z0-9_.\-]*?)\.squashfs", line):
            if m.group(1) not in names:
                names.append(m.group(1))
    return names


GPU_BLOB_NAME = "libwayland-egl.so"


def gpu_blobs(p):
    """Some PortMaster ports bundle a 30+ MB Mali GPU driver renamed libwayland-egl.so (the real one is ~10 KB). It takes the place of the system's EGL and SDL can then not open a window."""
    out = []
    if not p.folder:
        return out
    base = p.folder.rstrip("/")
    for root, dirs, files in os.walk(base):
        if root[len(base):].count(os.sep) >= 2:
            dirs[:] = []
        for f in files:
            if f.startswith(GPU_BLOB_NAME):
                fp = os.path.join(root, f)
                try:
                    if os.path.getsize(fp) > 1 << 20:
                        out.append(fp)
                except OSError:
                    pass
    return out


def check_gpu_blob(ctx, p):
    out = []
    for fp in gpu_blobs(p):
        sz = os.path.getsize(fp)
        info = libs_index().get(GPU_BLOB_NAME)
        out.append(Finding(ctx, "error", "libs", p.name, "lib_gpu_blob", os.path.relpath(fp, p.folder), human_size(sz),
                           fix="wayland_egl_stub" if info else None))
        break
    return out


def check_placeholder(ctx, p):
    """Ports ship an empty folder with a note file 'Put game files here': while that is all it holds, the game files are still to be copied."""
    base = p.folder.rstrip("/")
    for root, dirs, files in os.walk(base):
        if root[len(base):].count(os.sep) >= 2:
            dirs[:] = []
        notes = [f for f in files if f.lower().startswith("put game files here") or f.lower().startswith("put_game_files_here")]
        if notes and len([f for f in files if f not in notes and not f.startswith(".")]) == 0 and not dirs:
            return [Finding(ctx, "info", "data", p.name, "log_game_file", os.path.relpath(root, base) if root != base else ".")]
    # the port's main data folders (data/, gfx/, gamedata/) holding nothing but a .gitkeep: the game's files were never copied in
    empty = []
    for name in ("data", "gfx", "gamedata", "assets"):
        d = os.path.join(base, name)
        if os.path.isdir(d):
            fs = [f for _, _, fl in os.walk(d) for f in fl]
            if fs and all(f in (".gitkeep", ".keep") for f in fs):
                empty.append(name + "/")
    if empty:
        return [Finding(ctx, "info", "data", p.name, "log_game_file", ", ".join(empty))]
    return []


def check_port(ctx, p):
    out = []
    text = read_text(p.script) or ""
    pm_script = is_portmaster_script(text)
    bundled = []   # tag, finding
    # --- port.json
    if p.meta == "invalid":
        out.append(Finding(ctx, "error", "portjson", p.name, "pj_invalid"))
    elif isinstance(p.meta, dict):
        attr = p.meta.get("attr")
        if not isinstance(attr, dict) or "runtime" not in attr:
            out.append(Finding(ctx, "error", "portjson", p.name, "pj_runtime", fix="pj_add_runtime"))
        if isinstance(attr, dict) and "arch" not in attr:
            out.append(Finding(ctx, "info", "portjson", p.name, "pj_arch"))
    if not pm_script:
        return out   # a store app / not a PortMaster launcher: only the port.json checks apply
    # --- folder
    if p.folder and not os.path.isdir(p.folder):
        out.append(Finding(ctx, "error", "script", p.name, "no_folder"))
        return out
    # --- runtime
    rts = p.attr.get("runtime") or []
    if isinstance(rts, str):
        rts = [rts]
    # port.json is sometimes out of date (Hijinx: "godot-3.2.3" there, but the script really uses frt_3.2.3): the script decides
    declared = script_runtimes(p)
    if declared:
        have = [d for d in declared if runtime_installed(ctx, d)]
        rts = [] if (len(declared) > 1 and have) else declared
    for rt in rts:
        base = re.sub(r"\.squashfs$", "", str(rt))
        if runtime_installed(ctx, base):
            continue
        info = runtime_remote(ctx, base)
        if info:
            out.append(Finding(ctx, "error", "runtime", p.name, "rt_missing", base, human_size(info["size"]), fix="rt_download", runtime=base, size=human_size(info["size"])))
        else:
            out.append(Finding(ctx, "error", "runtime", p.name, "rt_unknown", base, ctx.libs, runtime=base))
    # --- script
    try:
        with open(p.script, "rb") as fh:
            has_payload = b"\x00" in fh.read(400000)   # self-extracting scripts carry a binary payload
        if not has_payload:
            r = subprocess.run(["bash", "-n", p.script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
            if r.returncode != 0:
                out.append(Finding(ctx, "error", "script", p.name, "script_syntax", detail=r.stdout.decode("utf-8", "replace")[:300]))
    except (OSError, subprocess.SubprocessError):
        pass
    if re.search(r"(/usr/(local/)?bin/|\$raloc/|\./)?retroarch\b", text) and not shutil.which("retroarch") \
            and not any(os.path.exists(x) for x in ("/usr/bin/retroarch", "/usr/local/bin/retroarch")) and not shim_installed(ctx):
        if os.path.isfile(diatom_path(ctx)) and os.path.isfile(mod_file(ctx)):
            out.append(Finding(ctx, "error", "script", p.name, "script_retroarch", fix="retroarch_diatom"))
        else:
            out.append(Finding(ctx, "error", "script", p.name, "script_retroarch_nofix"))
    if re.search(r"^[^#\n]*(tools/splash|ESUDO\"?\s+splash\b)", text, re.M) and not shim_installed(ctx) \
            and os.path.isfile(mod_file(ctx)):
        out.append(Finding(ctx, "error", "script", p.name, "script_splash", fix="retroarch_diatom"))
    if re.search(r"^[^#\n]*(westonwrap\.sh|weston_pkg)", text, re.M):
        if uses_allegro4(p):
            info = libs_index().get(ALLEGRO_SDL2)
            if os.path.exists(allegro_sdl2_lib(ctx)) and shim_installed(ctx):
                out.append(Finding(ctx, "info", "script", p.name, "script_weston_allegro_ok"))
            elif info:
                out.append(Finding(ctx, "warn", "script", p.name, "script_weston_allegro", human_size(info["size"]), fix="allegro_sdl2"))
            else:
                out.append(Finding(ctx, "warn", "script", p.name, "script_weston"))
        elif re.search(r"^[^#\n]*westonwrap\.sh\s+drm\b", text, re.M):
            # only Weston's "drm" mode hangs on ZyperOS; "headless ... crusty_*" (Search and Rescue II, Fire Madness, Crop and Claw 2) start fine
            out.append(Finding(ctx, "warn", "script", p.name, "script_weston"))
    # --- gptk d-pad / hat
    out += check_gptk(ctx, p, text)
    # --- binaries
    if p.folder and os.path.isdir(p.folder):
        out += check_binaries(ctx, p)
        out += check_data(ctx, p)
        out += check_placeholder(ctx, p)
        out += check_gpu_blob(ctx, p)
    # --- last log
    log = check_log(ctx, p)
    if any(f["id"] == "log_game_file" for f in out):
        log = [f for f in log if f["id"] != "log_segv"]   # a crash while the game data is missing is a consequence of that, not a separate fault
    out += log
    return out


def check_gptk(ctx, p, text):
    """The Cave Story case: ANALOG_STICKS picks a .gptk that gives the d-pad to the game."""
    out = []
    if not p.folder:
        return out
    m = re.search(r'^(?P<ind>[ \t]*)\[\s*"\$ANALOG_STICKS"\s*=\s*"0"\s*\]\s*&&\s*GPTK_FILE="(?P<f>[^"]+\.gptk\.0)"[ \t]*$',
                  text, re.M)
    if not m:
        return out
    zero = os.path.join(p.folder, m.group("f"))
    base = os.path.join(p.folder, re.sub(r"\.0$", "", m.group("f")))
    if not (os.path.isfile(zero) and os.path.isfile(base)):
        return out
    z, b = read_text(zero) or "", read_text(base) or ""

    def dpad(t):
        res = {}
        for k in ("up", "down", "left", "right"):
            mm = re.search(r"^\s*%s\s*=\s*(\S+)" % k, t, re.M)
            res[k] = mm.group(1) if mm else None
        return res
    zd, bd = dpad(z), dpad(b)
    arrows = all(zd[k] and zd[k].strip('"').startswith(k) for k in zd)
    handed = all(bd[k] in ('"', None) or bd[k] == '\\"' for k in bd)
    if arrows and handed:
        out.append(Finding(ctx, "error", "input", p.name, "gptk_hat", fix="gptk_force_arrows",
                           file=m.group("f")))
    return out


def check_binaries(ctx, p):
    out = []
    declared = [a for a in (p.attr.get("arch") or [])] or []
    seen = {}
    for f in iter_files(p.folder):
        base = os.path.basename(f)
        if base.endswith((".so", ".png", ".ogg", ".wav", ".txt", ".json", ".gptk")) or ".so." in base:
            continue
        try:
            if not os.access(f, os.X_OK) and not base.endswith((".aarch64", ".armhf")) and os.path.getsize(f) < 4096:
                continue
        except OSError:
            continue
        a = elf_arch(f)
        if a:
            seen[f] = a
    if not seen:
        return out
    armhf_bins = [f for f, a in seen.items() if a == ARMHF]
    armhf_ready = bool(armhf_bins) and os.path.exists("/lib/ld-linux-armhf.so.3") and (os.path.isdir("/usr/lib32") or os.path.isdir("/lib32"))
    if armhf_bins:
        ok = armhf_ready
        out.append(Finding(ctx, "info" if ok else "error", "arch", p.name, "armhf_ok" if ok else "armhf_no"))
    stext = read_text(p.script) or ""
    emulated = "box64" in stext or "box86" in stext   # the port runs x86 files through the emulator it ships
    for f, a in seen.items():
        if a not in (ARM64, ARMHF):
            # an x86 file is only a problem if the script actually runs it (many ports ship files for several architectures) and no emulator is used
            if declared and ARM64 in declared and not emulated and os.path.basename(f) in stext:
                out.append(Finding(ctx, "error", "arch", p.name, "wrong_arch", os.path.relpath(f, p.folder), a, "/".join(declared)))
            continue
        if a == ARMHF and declared and ARMHF not in declared:
            stem = os.path.splitext(f)[0]
            if f.endswith(".armhf") and os.path.isfile(stem + ".aarch64"):
                continue   # the armhf copy is for armhf consoles: the script picks the file of the right architecture
            if armhf_ready:
                continue   # a 32-bit file runs here anyway: the system has the armhf loader (reported as info above)
            out.append(Finding(ctx, "warn", "arch", p.name, "wrong_arch", os.path.relpath(f, p.folder), a, "/".join(declared)))
    # libraries: only if no runtime is expected to provide them
    if p.attr.get("runtime"):
        return out
    paths = [p.folder, os.path.join(p.folder, "libs"), os.path.join(p.folder, "lib"),
             os.path.join(p.folder, "libs.aarch64"), os.path.join(p.folder, "libs.armhf"),
             os.path.join(p.folder, "lib", "arm64-v8a")]
    for f, a in sorted(seen.items()):
        if not os.access(f, os.X_OK) and not f.endswith((".aarch64", ".armhf")):
            continue
        ml = missing_libs(f, a, paths)
        if ml:
            out.append(Finding(ctx, "error", "libs", p.name, "libs_missing", os.path.relpath(f, p.folder),
                               ", ".join(ml), libs=ml))
    return out


def check_data(ctx, p):
    out = []
    if p.attr.get("rtr") is False:
        out.append(Finding(ctx, "info", "data", p.name, "data_needed"))
    try:
        n = sum(1 for _ in iter_files(p.folder, max_depth=2, cap=30))
        if n < 3:
            out.append(Finding(ctx, "warn", "data", p.name, "data_empty"))
    except OSError:
        pass
    return out


LOG_RULES = [
    (r"Could not queue pageflip", "error", "video", "log_pageflip", False),
    (r"No available video device", "error", "video", "log_novideo", False),
    (r"error while loading shared libraries: (\S+)", "error", "libs", "log_missing_lib", True),
    (r"([^\s:]+): cannot open shared object file", "error", "libs", "log_missing_lib", True),
    (r"Exec format error|cannot execute binary file", "error", "arch", "log_exec", False),
    (r"Cannot open assembly '([^']+)'", "info", "data", "log_game_file", True),
    (r"Unable to find game!*:?\s*(\S+)", "info", "data", "log_game_file", True),
    (r"Unable to find startup scene file", "info", "data", "log_game_nofile", False),
    (r"BOX(?:64|86)\S*\s*Error: File is not found\. \(([^)]+)\)", "info", "data", "log_game_file", True),
    (r"Looking for (\S+)\s*\n[^\n]*Error: file is not found", "info", "data", "log_game_file", True),
    (r"chmod: ([^\s:]+): No such file or directory", "info", "data", "log_game_file", True),
    (r"Failure opening APK '([^']+)'", "info", "data", "log_game_file", True),
    (r"cannot open directory: No such file or directory \[([^\]]+)\]", "info", "data", "log_game_file", True),
    (r"SETUP FAILED: no game files in ([^\s:]+)", "info", "data", "log_game_file", True),
    (r"No data, no installer", "info", "data", "log_game_nofile", False),
    (r"Fontconfig error: Cannot load default config file", "warn", "libs", "log_fontconfig", False),
    (r"Segmentation fault|Illegal instruction|Bus error|Aborted", "error", "log", "log_segv", False),
    (r"Permission denied", "warn", "log", "log_perm", False),
]


def check_log(ctx, p):
    out = []
    if not p.folder:
        return out
    path = os.path.join(p.folder, "log.txt")
    text = read_text(path)
    # a few ports prepare their game on the first run and write that to a log of its own (Hotline Miami: setup_log.txt)
    setup = read_text(os.path.join(p.folder, "setup_log.txt"))
    if setup and "FAILED" in setup:
        text = (text or "") + "\n" + setup
    if text is None:
        out.append(Finding(ctx, "info", "log", p.name, "log_none"))
        return out
    tail = text[-60000:]
    seen_libs = set()
    for rx, sev, tag, key, has_arg in LOG_RULES:
        m = None
        for cand in re.finditer(rx, tail):
            # "libGL.so.1: cannot open ... / System does not have libGL, using included Mesa libs": the port brings its own, not a problem
            if key == "log_missing_lib" and re.search(r"using (included|bundled)", tail[cand.end():cand.end() + 200]):
                continue
            # "chmod: .../tools/patchscript: No such file": a helper of the port, the game itself started (Pull Chain)
            if key == "log_game_file" and re.search(r"chmod: \S*/tools/", cand.group(0)):
                continue
            # "has monolibtic? no (libs/x.so: cannot open shared object file...)": the program probes for an optional file and carries on
            if key == "log_missing_lib" and re.search(r"\bhas [^\n]*\? +no\b[^\n]*$", tail[tail.rfind("\n", 0, cand.start()) + 1:cand.end()]):
                continue
            m = cand
            break
        if m and key == "log_game_file" and any(f["id"] == "log_game_file" for f in out):
            continue   # several lines of the same log say the same thing: one finding
        if m and key == "log_missing_lib":
            libname = m.group(1).rstrip(":")
            if libname in seen_libs:
                continue   # the two patterns saw the same library: one finding
            seen_libs.add(libname)
            if os.path.exists(os.path.join(shared_libs_dir(ctx), libname)):
                continue   # already in the shared folder: the log is from before, the port has to be started again
        if m:
            args = [m.group(1).rstrip(":")] if has_arg else []
            if key == "log_missing_lib":
                sub = next((d for d in sorted(os.listdir(p.folder)) if d.lower().startswith("libs") and os.path.isdir(os.path.join(p.folder, d))), "libs.aarch64")
                args.append(os.path.join(os.path.relpath(p.folder, ctx.ports), sub))
            fx = "retroarch_diatom" if key == "log_fontconfig" and not shim_installed(ctx) and os.path.isfile(mod_file(ctx)) else None
            extra = {}
            if key == "log_missing_lib":
                name = m.group(1).rstrip(":")
                extra = {"lib": name}
                known = libs_index().get(name)
                if known and not os.path.exists(os.path.join(shared_libs_dir(ctx), name)):
                    key, args, fx, extra = "log_missing_lib_dl", [name, human_size(known["size"])], "lib_download", {"lib": name}
            out.append(Finding(ctx, sev, tag, p.name, key, *args, fix=fx, source="log.txt", **extra))
    return out


JUNK_DIRS = {"__MACOSX"}


def _is_junk_name(n):
    return n.startswith("._") or n == ".DS_Store"


def check_global(ctx, ports):
    """Mac leftovers inside Ports (._* files, .DS_Store, __MACOSX folders): PortMaster reports them as errors, they are plain trash."""
    out = []
    junk = []
    try:
        for f in os.listdir(ctx.ports):
            if _is_junk_name(f) or f in JUNK_DIRS:
                junk.append(os.path.join(ctx.ports, f))
    except OSError:
        pass
    for p in ports:
        if p.folder and os.path.isdir(p.folder):
            junk += [f for f in iter_files(p.folder, 2, 1500) if _is_junk_name(os.path.basename(f))]
            if os.path.isdir(os.path.join(p.folder, "__MACOSX")):
                junk.append(os.path.join(p.folder, "__MACOSX"))
    if junk:
        out.append(Finding(ctx, "warn", "junk", "*", "junk_appledouble", len(junk), fix="junk_move", files=junk[:300]))
    return out


# ----------------------------------------------------------------- fixes
def backup_root(ctx):
    return os.path.join(ctx.ports, ".fixmaster-backup")


def new_session(ctx):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    d, n = os.path.join(backup_root(ctx), stamp), 1
    while os.path.exists(d) or os.path.exists(d + ".undone"):
        n += 1
        d = os.path.join(backup_root(ctx), "%s-%02d" % (stamp, n))
    os.makedirs(d)
    return d


def stored(sess, token):
    """Where a saved original lives inside a backup session (token = path relative to Ports, or absolute for files outside it)."""
    return os.path.join(sess, "files", token.lstrip("/"))


def save_original(ctx, sess, path):
    rel = os.path.relpath(path, ctx.ports)
    if rel.startswith(".."):
        rel = os.path.abspath(path)   # outside the Ports folder: keep the absolute path, never a ".." that escapes the session
    dst = stored(sess, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(path, dst)
    return rel


def log_action(sess, action):
    p = os.path.join(sess, "actions.json")
    acts = []
    if os.path.exists(p):
        with open(p) as f:
            acts = json.load(f)
    acts.append(action)
    with open(p, "w") as f:
        json.dump(acts, f, indent=1)


def fix_pj_add_runtime(ctx, p, sess):
    if not p.meta_path or not isinstance(p.meta, dict):
        return "no port.json"
    rel = save_original(ctx, sess, p.meta_path)
    attr = p.meta.setdefault("attr", {})
    attr["runtime"] = []
    with open(p.meta_path, "w") as f:
        json.dump(p.meta, f, indent=4)
    log_action(sess, {"type": "restore", "file": rel})
    return "ok"


def fix_gptk_force_arrows(ctx, p, sess):
    text = read_text(p.script)
    rx = re.compile(r'^([ \t]*)\[\s*"\$ANALOG_STICKS"\s*=\s*"0"\s*\]\s*&&\s*(GPTK_FILE="[^"]+\.gptk\.0")[ \t]*$', re.M)
    if not rx.search(text):
        return "pattern not found"
    rel = save_original(ctx, sess, p.script)
    new = rx.sub(r"\1\2", text, count=1)
    with open(p.script, "w") as f:
        f.write(new)
    r = subprocess.run(["bash", "-n", p.script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        shutil.copy2(stored(sess, rel), p.script)
        return "syntax check failed, reverted"
    log_action(sess, {"type": "restore", "file": rel})
    return "ok"


def fix_junk_move(ctx, ports, sess):
    """Deletes the Mac trash for good: no backup, nothing to restore, no entry in the installed-fixes list."""
    f = check_global(ctx, ports)
    n = 0
    for path in (f[0]["files"] if f else []):
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            n += 1
        except OSError:
            pass
    return "removed %d" % n


def fix_wayland_egl_stub(ctx, p, sess):
    blobs = gpu_blobs(p)
    if not blobs:
        return "nothing to do"
    def progress(n, done, total):
        print("P\t%s\t%d\t%d" % (os.path.basename(n), done, total), flush=True)
    r = download_lib(ctx, GPU_BLOB_NAME, sess, progress)   # first: if it fails, the port is left as it was
    if r != "ok":
        return r
    for fp in blobs:
        rel = save_original(ctx, sess, fp)
        os.remove(fp)
        log_action(sess, {"type": "restore", "file": rel})
    return "ok"


def fix_rt_download(ctx, p, sess):
    res = "ok"
    n = 0

    def progress(name, done, total):
        print("P\t%s\t%d\t%d" % (name, done, total), flush=True)
    for f in check_port(ctx, p):
        if f["id"] == "rt_missing":
            res = download_runtime(ctx, f["runtime"], sess, progress)
            if res != "ok":
                return res
            n += 1
    return "ok" if n else "nothing to download"


def fix_rt_download_one(ctx, name, sess):
    """Download a single library by name (the argument is the runtime name, not a port)."""
    if not name or not re.fullmatch(r"[A-Za-z0-9._+-]+", name) or not runtime_remote(ctx, name):
        return "unknown runtime"
    if runtime_installed(ctx, name):
        return "already installed"

    def progress(n, done, total):
        print("P\t%s\t%d\t%d" % (n, done, total), flush=True)
    return download_runtime(ctx, name, sess, progress)


def apply_fix(ctx, fix_id, port_name=None):
    ports = discover(ctx)
    byname = {p.name: p for p in ports}
    sess = new_session(ctx)
    if fix_id == "junk_move":
        res = fix_junk_move(ctx, ports, sess)
    elif fix_id == "rt_download_one":
        res = fix_rt_download_one(ctx, port_name, sess)
    else:
        p = byname.get(port_name)
        if not p:
            return {"ok": False, "msg": "unknown port"}
        fn = {"pj_add_runtime": fix_pj_add_runtime, "gptk_force_arrows": fix_gptk_force_arrows, "rt_download": fix_rt_download, "lib_download": fix_lib_download, "allegro_sdl2": fix_allegro_sdl2, "wayland_egl_stub": fix_wayland_egl_stub, "retroarch_diatom": fix_retroarch_diatom}.get(fix_id)
        if not fn:
            return {"ok": False, "msg": "unknown fix"}
        res = fn(ctx, p, sess)
    ok = res == "ok" or res.startswith("removed")
    if not ok:
        shutil.rmtree(sess, ignore_errors=True)
    elif fix_id == "junk_move":
        shutil.rmtree(sess, ignore_errors=True)   # trash: nothing to undo, so no session
        return {"ok": True, "msg": res, "session": None}
    else:
        with open(os.path.join(sess, "meta.json"), "w") as f:
            json.dump({"fix": fix_id, "arg": port_name or ""}, f)
    return {"ok": ok, "msg": res, "session": os.path.basename(sess) if ok else None}


def _active_sessions(ctx):
    root = backup_root(ctx)
    if not os.path.isdir(root):
        return []
    return sorted(d for d in os.listdir(root) if not d.endswith(".undone") and os.path.isfile(os.path.join(root, d, "actions.json")))


def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _session_title(ctx, d, acts):
    """What this fix was, in words. New sessions carry meta.json; older ones are recognised from the files they touched."""
    meta = _load(os.path.join(d, "meta.json"), {})
    fix, arg = meta.get("fix"), meta.get("arg") or ""
    if not fix:
        files = [a["file"] for a in acts]
        base = os.path.basename(files[0]) if files else ""
        if files and all(a["type"] == "delete_new" for a in acts) and base.endswith(".squashfs"):
            fix, arg = "rt_download_one", base[:-len(".squashfs")]
        elif files and all(os.path.basename(f).startswith("._") for f in files):
            fix = "junk_move"
        elif base == "port.json":
            fix, arg = "pj_add_runtime", os.path.basename(os.path.dirname(files[0]))
        elif base.endswith(".sh"):
            fix, arg = "gptk_force_arrows", base[:-3]
        elif base == "mod_ZyperOS.txt":
            fix = "retroarch_diatom"
    if fix in ("rt_download", "rt_download_one"):
        label = "Libreria scaricata" if ctx.lang == 0 else "Library downloaded"
    else:
        label = ctx.fx(fix) if fix in FIXES else None
    if not label:
        label = "Correzione" if ctx.lang == 0 else "Fix"
    return label + (": " + arg if arg else "")


def history(ctx):
    """Active (not yet removed) fixes, newest first: id, when, title, what removing it does, and which later fix blocks its removal."""
    root = backup_root(ctx)
    names = _active_sessions(ctx)
    info = {n: _load(os.path.join(root, n, "actions.json"), []) for n in names}
    out = []
    for n in reversed(names):
        acts = info[n]
        if _is_lib_session(acts):
            continue   # downloaded libraries are listed apart (libs), they are not corrections
        files = {a["file"] for a in acts}
        later = [m for m in names if m > n and files & {a["file"] for a in info[m]}]
        parts = []
        for a in acts[:3]:
            if a["type"] == "delete_new":
                fp = os.path.join(ctx.ports, a["file"])
                sz = human_size(os.path.getsize(fp)) if os.path.isfile(fp) else "?"
                parts.append(("Cancella: %s (%s)" if ctx.lang == 0 else "Deletes: %s (%s)") % (os.path.basename(a["file"]), sz))
            else:
                parts.append(("Rimette com'era: %s" if ctx.lang == 0 else "Restores: %s") % os.path.basename(a["file"]))
        if len(acts) > 3:
            parts.append("+%d" % (len(acts) - 3))
        try:
            when = time.strftime("%d/%m %H:%M", time.strptime(n[:15], "%Y%m%d-%H%M%S"))
        except ValueError:
            when = n[:15]
        out.append({"id": n, "when": when, "title": _session_title(ctx, os.path.join(root, n), acts),
                    "detail": "; ".join(parts), "blocked_by": later[-1] if later else ""})
    return out


def _is_lib_session(acts):
    return bool(acts) and all(a["type"] == "delete_new" and (a["file"].endswith(".squashfs") or a["file"].startswith("fixmaster/libs/")) for a in acts)


def libraries(ctx):
    """Runtime libraries in PortMaster/libs: name, size, ports that use it, and whether FixMaster downloaded it."""
    out = []
    if not os.path.isdir(ctx.libs):
        return out
    uses = {}
    for pt in discover(ctx):
        rt = pt.attr.get("runtime")
        for r in ([rt] if isinstance(rt, str) else rt if isinstance(rt, list) else []):
            if isinstance(r, str):
                uses.setdefault(r[:-9] if r.endswith(".squashfs") else r, []).append(pt.name)
    root = backup_root(ctx)
    mine = {}
    for n in _active_sessions(ctx):
        for a in _load(os.path.join(root, n, "actions.json"), []):
            if a["type"] == "delete_new" and a["file"].endswith(".squashfs"):
                mine[os.path.basename(a["file"])] = n
    for fn in sorted(os.listdir(ctx.libs)):
        if not fn.endswith(".squashfs") or fn.startswith("._"):
            continue
        name = fn[:-9]
        out.append({"name": name, "size": human_size(os.path.getsize(os.path.join(ctx.libs, fn))),
                    "users": sorted(uses.get(name, [])), "by_fixmaster": fn in mine})
    return out


def lib_remove(ctx, name):
    """Deletes one library file (it can be downloaded again). Only a plain file name inside PortMaster/libs."""
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", name or "") or name.startswith("."):
        return {"ok": False, "msg": "invalid name"}
    fp = os.path.join(ctx.libs, name + ".squashfs")
    if not os.path.isfile(fp):
        return {"ok": False, "msg": "not installed"}
    os.remove(fp)
    root = backup_root(ctx)   # a download session for this file is now meaningless: close it, like an undo
    for n in _active_sessions(ctx):
        if any(a["type"] == "delete_new" and os.path.basename(a["file"]) == name + ".squashfs" for a in _load(os.path.join(root, n, "actions.json"), [])):
            try:
                os.rename(os.path.join(root, n), os.path.join(root, n + ".undone"))
            except OSError:
                pass
    return {"ok": True, "msg": ("Libreria rimossa: %s" if ctx.lang == 0 else "Library removed: %s") % name}


def undo_session(ctx, name=None):
    """Remove one fix: put back what it changed, or delete what it added. No name = the newest one."""
    root = backup_root(ctx)
    names = _active_sessions(ctx)
    if not names:
        return {"ok": False, "msg": "nothing to undo"}
    name = name or names[-1]
    if name not in names:
        return {"ok": False, "msg": "unknown fix"}
    last = os.path.join(root, name)
    acts = _load(os.path.join(last, "actions.json"), [])
    files = {a["file"] for a in acts}
    for m in names:
        if m > name and files & {a["file"] for a in _load(os.path.join(root, m, "actions.json"), [])}:
            t = _session_title(ctx, os.path.join(root, m), _load(os.path.join(root, m, "actions.json"), []))
            return {"ok": False, "msg": ("Prima rimuovi: %s" if ctx.lang == 0 else "Remove first: %s") % t, "blocked_by": m}
    for a in acts:
        if a["type"] == "delete_new":
            _rm(os.path.join(ctx.ports, a["file"]))
        if a["type"] == "restore":
            src = stored(last, a["file"])
            dst = os.path.join(ctx.ports, a["file"])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
    os.rename(last, last + ".undone")
    return {"ok": True, "msg": "restored %d" % len(acts), "session": name}


def undo_last(ctx):
    return undo_session(ctx)


# ----------------------------------------------------------------- report: QR -> GitHub issue form
LOG_IMPORTANT = re.compile(r"segmentation|segfault|illegal instruction|bus error|aborted|exec format|cannot execute|"
                           r"error while loading shared libraries|cannot open shared object|permission denied|fatal|panic|exception", re.I)
LOG_INTERESTING = re.compile(r"error|failed|failure|cannot|can't|not found|no such file|unable|missing", re.I)


def _issue_redact(ctx, text):
    """The report goes to a public issue: hide the console's own absolute paths."""
    reps = [(ctx.libs, "<PortMaster/libs>"), (ctx.ports, "<Ports>"), (ctx.zy_sd, "<SD>"),
            (os.path.expanduser("~"), "<home>")]
    for a, b in sorted(reps, key=lambda x: -len(x[0] if x[0] else "")):
        if a and len(a) > 1:
            text = text.replace(a, b)
    return re.sub(r"/(home|Users)/[^/\s:'\"]+", r"/\1/<user>", text)


def _issue_log_candidates(ctx, p):
    """(relevant, tail) log lines for the report: the lines that say what went wrong first, then the end of the log."""
    def one(path):
        t = read_text(path)
        return [] if t is None else [re.sub(r"\s+", " ", ln.strip()) for ln in t[-60000:].splitlines() if ln.strip()]
    lines = one(os.path.join(p.folder, "log.txt")) if p.folder else []
    if p.folder:
        setup_t = read_text(os.path.join(p.folder, "setup_log.txt")) or ""
        if "FAILED" in setup_t:
            lines += one(os.path.join(p.folder, "setup_log.txt"))
    lines = [_issue_redact(ctx, ln)[:220] for ln in lines]
    seen, relevant = set(), []
    for ln in lines:
        if ln not in seen and (LOG_IMPORTANT.search(ln) or LOG_INTERESTING.search(ln)):
            seen.add(ln)
            relevant.append(ln)
    tail, seen = [], set()
    for ln in lines[-120:]:
        if ln not in seen:
            seen.add(ln)
            tail.append(ln)
    return relevant, tail


def build_issue_url(ctx, port, symptom=None):
    """Prefilled GitHub issue URL for the QR code. Kept SHORT on purpose: a long URL makes a dense QR that phones cannot read from a 640x480 screen.
    It carries only the title (port + symptom), the port name and the codes of the problems FixMaster found (no log lines).

    Returns (url, None) or (None, error). Purely reads files: a report never changes a port.
    """
    p = next((x for x in discover(ctx) if x.name == port), None)
    if not p:
        return None, "unknown port: %s" % port
    code = symptom if symptom in SYMPTOM_TITLES and symptom != "other" else "other"
    title = "%s - %s" % (p.name, SYMPTOM_TITLES[code][ctx.lang])
    ids = []
    for f in check_port(ctx, p):
        if f["sev"] not in ("error", "warn"):
            continue
        detail = f.get("lib") or f.get("runtime") or ",".join((f.get("libs") or [])[:2])   # the datum that matters: which library / runtime
        item = f["id"] + (":" + detail if detail else "")
        if item not in ids:
            ids.append(item)

    def make_url(codes):
        info = "FixMaster %s" % VERSION + (": " + "; ".join(codes) if codes else "")
        params = [("template", ISSUE_TEMPLATE), ("title", title), ("port", p.name), ("logs", info)]
        return ISSUE_URL + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote_plus)

    codes = []
    for c in ids:
        if len(make_url(codes + [c])) <= ISSUE_URL_MAX:
            codes.append(c)
    return make_url(codes), None


# ----------------------------------------------------------------- front: run checks
def merge_runtimes(ctx, res):
    """One finding per missing library (runtime) listing every port that uses it, instead of one per port: you see who needs it, then fix it once."""
    by, out = {}, []
    for f in res:
        if f["id"] == "rt_missing":
            by.setdefault(f["runtime"], []).append(f)
        else:
            out.append(f)
    for rt, fs in by.items():
        users = sorted({f["port"] for f in fs})
        out.append(Finding(ctx, "error", "runtime", "*", "rt_missing_users", rt, fs[0]["size"], ", ".join(users),
                           fix="rt_download_one", runtime=rt, users=users, arg=rt))
    return out


def run_scan(ctx, only=None, symptom=None, progress=False):
    ports = discover(ctx)
    res = []
    todo = [p for p in ports if not only or p.name == only]
    for n, p in enumerate(todo):
        if progress:   # "P<TAB>port<TAB>done<TAB>total": the UI draws a bar from these lines
            print("P\t%s\t%d\t%d" % (p.name.replace("\t", " "), n, len(todo)), flush=True)
        res += check_port(ctx, p)
    if progress:
        print("P\t\t%d\t%d" % (len(todo), len(todo)), flush=True)
    if not only:
        res += check_global(ctx, ports)
    elif symptom == "portmaster-crash":
        res += check_global(ctx, ports)
    if symptom:
        tags = SYMPTOM_TAGS[symptom]
        res = [f for f in res if f["tag"] in tags]
    res = merge_runtimes(ctx, res)
    res.sort(key=lambda f: (SEV_ORDER[f["sev"]], f["port"]))
    return {"ports": [p.name for p in ports if not only or p.name == only], "findings": res,
            "machine": ctx.machine, "version": VERSION}


def render(ctx, data):
    sym = {"error": "[X]", "warn": "[!]", "info": "[i]"}
    lines = []
    lines.append("FixMaster %s - %d port, %s" % (VERSION, len(data["ports"]), data["machine"]))
    by = {}
    for f in data["findings"]:
        by.setdefault(f["port"], []).append(f)
    clean = [n for n in data["ports"] if not any(f["sev"] != "info" for f in by.get(n, []))]
    for name, fs in by.items():
        if all(f["sev"] == "info" for f in fs):
            continue
        lines.append("")
        lines.append("== %s ==" % ("(generale)" if name == "*" and ctx.lang == 0 else name))
        for f in fs:
            lines.append("%s %s" % (sym[f["sev"]], f["text"]))
            if f.get("fix"):
                lines.append("    -> fix: %s  [fix %s]" % (f["fix_label"], (f["fix"] + " " + (f.get("arg") or f["port"])) if (f.get("arg") or f["port"] != "*") else f["fix"]))
    if clean:
        lines.append("")
        lines.append(("Senza problemi noti: " if ctx.lang == 0 else "No known problems: ") + ", ".join(clean))
    return "\n".join(lines)


WESTON_OPTS = {"drm", "gl", "kiosk", "system", "gles", "desktop", "wayland", "x11"}


def weston_run(args):
    """Called by zy-esudo for '$ESUDO [env VAR=..] .../westonwrap.sh drm gl kiosk system [VAR=..] PROGRAM args'.
    If PROGRAM is an Allegro 4 game and FixMaster's SDL2 build of Allegro is installed, run PROGRAM directly with that library
    (SDL2 draws, no Weston, no X11). Anything else runs exactly as the script asked."""
    here = os.path.dirname(os.path.abspath(__file__))
    lib = os.path.join(here, "libs", ALLEGRO_SDL2)

    def fallback():
        orig = os.environ.get("FM_ESUDO_ORIG", "").split()
        full = orig + list(args)
        if os.environ.get("FIXMASTER_DRYRUN"):   # tests: say what would run instead of running it
            print(json.dumps({"mode": "as-is", "cmd": full}))
            sys.exit(0)
        os.execvp(full[0], full)
    ww = [i for i, a in enumerate(args) if a.endswith("westonwrap.sh")]
    if not ww or not os.path.exists(lib):
        fallback()
    i = ww[0]
    before, after = args[:i], args[i + 1:]
    env = dict(os.environ)
    for a in before:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", a):
            k, v = a.split("=", 1)
            env[k] = v
    j = 0
    while j < len(after) and after[j] in WESTON_OPTS:
        j += 1
    while j < len(after) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", after[j]):
        k, v = after[j].split("=", 1)
        env[k] = v
        j += 1
    cmd = after[j:]
    if not cmd or "liballeg.so.4.4" not in elf_needed(cmd[0]):
        fallback()
    ld = [os.path.dirname(lib), env.get("WRAPPED_LIBRARY_PATH", ""), os.environ.get("LD_LIBRARY_PATH", "")]
    env["LD_LIBRARY_PATH"] = ":".join(x for x in ld if x)
    for k in ("weston_backendlib", "weston_preload", "WRAPPED_LIBRARY_PATH"):
        env.pop(k, None)
    if os.environ.get("FIXMASTER_DRYRUN"):
        print(json.dumps({"mode": "direct", "cmd": cmd, "ld": env["LD_LIBRARY_PATH"], "env": {k: env[k] for k in env if k in ("ULTRADIR", "XDG_DATA_HOME")}}))
        sys.exit(0)
    os.execvpe(cmd[0], cmd, env)


def main(argv):
    if argv and argv[0] == "weston-run":
        weston_run(argv[1:])
        return 1
    lang = os.environ.get("LANG", "it")[:2]
    lang = "it" if lang == "it" else "en"
    ports_dir = None
    as_json = False
    as_tsv = False
    progress = False
    symptom = None
    args = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            as_json = True
        elif a == "--tsv":
            as_tsv = True
        elif a == "--progress":
            progress = True
        elif a in ("--lang", "--ports", "--symptom") and i + 1 < len(argv):
            i += 1
            if a == "--lang":
                lang = argv[i]
            elif a == "--ports":
                ports_dir = argv[i]
            else:
                symptom = argv[i]
        else:
            args.append(a)
        i += 1
    if symptom and symptom not in SYMPTOMS:
        print("symptom must be one of: " + " ".join(SYMPTOMS), file=sys.stderr)
        return 2
    if not ports_dir:
        sd = os.environ.get("ZY_SD", "/mnt/SDCARD")
        for c in (sd + "/Roms/Ports", "/roms/ports", "/roms2/ports"):
            if os.path.isdir(c):
                ports_dir = c
                break
    if not ports_dir or not os.path.isdir(ports_dir):
        print("Ports folder not found", file=sys.stderr)
        return 2
    ctx = Ctx(ports_dir, lang)
    cmd = args[0] if args else "scan"
    if cmd == "ports":
        for p in discover(ctx):
            if is_portmaster_script(read_text(p.script) or ""):
                print(p.name)
        return 0
    if cmd == "issue-url" and len(args) >= 2:
        url, err = build_issue_url(ctx, args[1], symptom)
        if err:
            print(err, file=sys.stderr)
            return 2
        print(url)
        return 0
    if cmd in ("scan", "port"):
        only = args[1] if cmd == "port" and len(args) > 1 else None
        data = run_scan(ctx, only, symptom, progress and as_tsv)
        if as_tsv:
            for f in data["findings"]:
                print("\t".join([f["sev"], f["port"], f["id"], f.get("fix") or "", f.get("fix_label") or "", f["text"].replace("\t", " ").replace("\n", " "), f.get("arg") or (f["port"] if f["port"] != "*" else "")]))
        else:
            print(json.dumps(data, indent=1, ensure_ascii=False) if as_json else render(ctx, data))
        return 0
    if cmd == "fix" and len(args) >= 2:
        r = apply_fix(ctx, args[1], args[2] if len(args) > 2 else None)
    elif cmd == "history":
        h = history(ctx)
        if as_tsv:
            for x in h:
                print("\t".join([x["id"], x["when"], x["title"].replace("\t", " "), x["detail"].replace("\t", " "), x["blocked_by"]]))
        else:
            print(json.dumps(h, indent=1, ensure_ascii=False) if as_json else "\n".join("%s  %s  %s" % (x["id"], x["when"], x["title"]) for x in h) or ("Nessuna correzione installata." if ctx.lang == 0 else "No fixes installed."))
        return 0
    elif cmd == "libs":
        L = libraries(ctx)
        if as_tsv:
            for x in L:
                print("\t".join([x["name"], x["size"], ", ".join(x["users"]), "1" if x["by_fixmaster"] else "0"]))
        else:
            print(json.dumps(L, indent=1, ensure_ascii=False) if as_json else "\n".join("%s  %s  %s" % (x["name"], x["size"], ", ".join(x["users"])) for x in L) or ("Nessuna libreria." if ctx.lang == 0 else "No libraries."))
        return 0
    elif cmd == "libremove" and len(args) >= 2:
        r = lib_remove(ctx, args[1])
    elif cmd == "undo":
        r = undo_session(ctx, args[1] if len(args) > 1 else None)
    else:
        print(__doc__)
        return 2
    print(json.dumps(r, ensure_ascii=False) if as_json else ("OK: " if r["ok"] else "ERRORE: ") + r["msg"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
