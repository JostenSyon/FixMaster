#!/usr/bin/env python3
"""Icona di FixMaster (controllo e riparazione dei port): una nave da porto (come il logo di PortMaster) con la gru che solleva una chiave inglese, al tramonto, pixel art 64x64
ingrandita x4 = 256x256, sfondo trasparente. Solo libreria standard.
Uso: make_icon.py FILE.png [accent] [kraft|default|accent]
      kraft (o default) = predefinita: colori fissi di cartone, uguale su tema chiaro e scuro
      accent = nave bianca e colori dell'accent; solo il bordo scuro cambia tono col tema (R36S_THEME_DEFAULT: 1 scuro, altrimenti chiaro)
      accent = nome ZyperOS (lime, green, ...), "#rrggbb" oppure "auto" (quello di sistema)."""
import os, struct, sys, zlib

ACCENTS = {"lime": (190, 242, 60), "green": (94, 224, 138), "teal": (63, 212, 192), "blue": (116, 176, 255),
           "purple": (181, 155, 255), "pink": (255, 148, 200), "red": (255, 122, 112), "orange": (255, 160, 77),
           "yellow": (255, 216, 77), "silver": (211, 213, 207)}


def zyperos_accent():
    try:
        import sqlite3
        db = os.path.join(os.environ.get("USERDATA_PATH", ""), "zyperos.db")
        con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=1)
        row = con.execute("SELECT value FROM settings WHERE key='look.accent'").fetchone()
        con.close()
        return row[0] if row else "lime"
    except Exception:
        return "lime"


def parse(a):
    if a == "auto":
        a = zyperos_accent()
    a = (a or "lime").strip().lower()
    if a in ACCENTS:
        return ACCENTS[a]
    if a.startswith("#") and len(a) == 7:
        try:
            return tuple(int(a[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            pass
    return ACCENTS["lime"]


def render(accent=(190, 242, 60), kraft=False, dark=None):
    if dark is None: dark = (not kraft) and os.environ.get("R36S_THEME_DEFAULT") == "1"   # accent: sfondo chiaro o scuro in base al tema (1 = scuro)
    light = kraft or not dark   # solo il tono del bordo segue il tema; nave bianca, sole e accent restano quelli
    W = H = 64; C = [[None] * W for _ in range(H)]
    INK = (62, 46, 34, 255) if light else (20, 22, 32, 255)
    SUN = (232, 160, 82, 255) if kraft else (222, 184, 72, 255)
    SEA = (214, 178, 128, 255) if kraft else tuple(accent) + (255,)
    mix = lambda c, t, a: tuple(int(c[i] * (1 - a) + t[i] * a) for i in range(3)) + (255,)
    HI = mix(SEA, (255, 255, 255), 0.30)
    def put(cells, col):
        for (x, y) in cells:
            if 0 <= x < W and 0 <= y < H: C[y][x] = col
    def ring(cells):
        return {(x + a, y + b) for (x, y) in cells for a in (-1, 0, 1) for b in (-1, 0, 1)} - set(cells)
    def seg(ax, ay, bx, by, w):
        out = set()
        for y in range(H):
            for x in range(W):
                px, py = x + .5, y + .5
                t = ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)
                t = max(0.0, min(1.0, t))
                if ((px - ax - t * (bx - ax)) ** 2 + (py - ay - t * (by - ay)) ** 2) ** .5 <= w: out.add((x, y))
        return out
    SHIP = INK if kraft else (236, 236, 228, 255)
    # sole dietro la nave
    sun = {(x, y) for y in range(H) for x in range(W) if ((x + .5 - 34) ** 2 + (y + .5 - 27) ** 2) ** .5 <= 19 and y < 38}
    put(ring(sun), INK); put(sun, SUN)
    # mare: fasce sotto lo scafo
    sea = set()
    for i, y in enumerate((47, 48, 51, 52, 55, 56)):
        x0, x1 = (8, 58) if i < 2 else (13, 53) if i < 4 else (19, 47)
        for x in range(x0, x1): sea.add((x, y))
    put(ring(sea), INK); put(sea, SEA)
    # nave: scafo con prua a destra, cabina e gru
    hull = {(x, y) for y in range(38, 45) for x in range(6 + (y - 38) // 2, 60 - (y - 38) * 2)}
    cab = {(x, y) for y in range(32, 38) for x in range(47, 56)} | {(x, y) for y in range(29, 32) for x in range(50, 54)}
    boom = seg(47, 31, 20, 10, 1.1)                      # braccio della gru
    mast = {(x, y) for y in range(25, 38) for x in (40, 41)}
    cable = {(19, y) for y in range(11, 21)} | {(20, y) for y in range(11, 21)}
    sling = seg(19.5, 15, 15, 21, 0.45) | seg(19.5, 15, 24, 21, 0.45)
    ship = hull | cab | boom | mast | cable | sling
    put(ring(ship), INK); put(ship, SHIP)
    put({(x, y) for (x, y) in hull if y == 38}, SEA)          # ponte
    put({(51, 34), (52, 34), (51, 35), (52, 35)}, SUN)        # oblo'
    # cassa quadrata appesa al cavo, con una chiave inglese disegnata sopra
    crate = {(x, y) for y in range(21, 35) for x in range(13, 27)}
    put(ring(crate), INK)
    for (x, y) in crate:
        edge = x in (13, 26) or y in (21, 34)
        C[y][x] = mix(SEA, (0, 0, 0), 0.22) if edge else (HI if (x == 14 or y == 22) else SEA)
    # ingranaggio sulla cassa (area interna 12x12 da (14,22)): corpo tondo, 6 denti tozzi e squadrati, foro grande al centro
    import math
    for y in range(22, 34):
        for x in range(14, 26):
            px, py = x + .5 - 20, y + .5 - 28
            r = math.hypot(px, py); a = math.atan2(py, px)
            tooth = abs(((a / (math.pi / 3) + .5) % 1) - .5) < 0.30 and abs(px * math.sin(round(a / (math.pi / 3)) * math.pi / 3) - py * math.cos(round(a / (math.pi / 3)) * math.pi / 3)) < 1.7
            if (r <= 4.0 or (r <= 5.6 and tooth)) and r > 1.9: C[y][x] = INK
    return C


def png(C, scale=4):
    h, w = len(C) * scale, len(C[0]) * scale
    raw = bytearray()
    for srow in C:
        raw += (b"\x00" + b"".join(bytes(c or (0, 0, 0, 0)) * scale for c in srow)) * scale
    def ch(t, d):
        b = struct.pack(">I", len(d)) + t + d
        return b + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + ch(b"IDAT", zlib.compress(bytes(raw), 6)) + ch(b"IEND", b""))


if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    accent = parse(sys.argv[2] if len(sys.argv) > 2 else "lime")
    kraft = len(sys.argv) > 3 and sys.argv[3] in ("kraft", "default")
    open(sys.argv[1], "wb").write(png(render(accent, kraft), 4))
