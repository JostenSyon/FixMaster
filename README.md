# FixMaster

Checks the PortMaster ports on a ZyperOS console (R36S and similar), explains what is wrong and fixes the known problems. It reads files and logs; every fix can be undone.

Controlla i port di PortMaster su una console ZyperOS, spiega cosa non va e ripara i problemi noti. Legge file e log; ogni correzione si può annullare.

## What it does / Cosa fa
- port.json, button maps, macOS `._` files, missing runtimes and libraries (`runtime` and shared libraries are downloaded after a confirmation).
- Ports that need Weston: Allegro 4 games are started without it, through an Allegro build with an SDL2 driver.
- A port that ships a GPU driver renamed `libwayland-egl.so` (screen stays black): the file is set aside and an empty library is used.
- Missing game files are reported as information: nothing to fix from here.
- "Report a port": shows a QR code that opens a GitHub issue already filled in (title, port, problem codes); `Y` shows it full screen.

## Where files come from / Da dove scarica
- Shared libraries: this repository, folder `libs/aarch64`, each checked against the SHA-256 in `libs/INDEX.tsv`.
- Runtimes: the address and MD5 that PortMaster itself keeps in `config/runtimes.json`.
- Nothing else is contacted.

## Layout
- `FixMaster.sh` launcher, `fixmaster/fixmaster.py` engine (Python standard library), `ui/` SDL2 interface, `zykit/` shared ZyperOS kit.
- `libs/` the libraries FixMaster downloads one at a time, only when a port needs them, each checked against its SHA-256 in `libs/INDEX.tsv`. Most are copied unchanged from the official Debian 11 (bullseye) arm64 packages and keep their licences; a few we build ourselves (FFmpeg 4.4.5 lean, Allegro 4.4.3.1 with an SDL2 driver, an empty `libwayland-egl.so`) with scripts and sources in `libs/build/`. Provenance, versions and licences: `libs/THIRD_PARTY.md`.
- `build.sh` builds the package in Docker (reproducible); tests: `python3 -I tests/test_engine.py`.

## Licence
MIT (see `LICENSE`). Third-party libraries keep their own licences. `ui/qrcodegen.c` and `ui/qrcodegen.h` are the QR Code generator library by Project Nayuki (MIT, https://www.nayuki.io/page/qr-code-generator-library), unmodified.
