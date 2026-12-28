/* zyperos-kit: tela che segue la forma dello schermo. REGOLA: mai presupporre una risoluzione, si legge dal sistema.
 *
 * L'app disegna su una scena di base (es. 640x480, 4:3). Su uno schermo piu' largo la tela si allarga (cv.w > bw), su uno piu' alto
 * si allunga (cv.h > bh); la scena sta al centro (cv.ox, cv.oy) e lo sfondo del tema copre tutta la tela. Su 4:3 non cambia niente.
 *
 * Uso (dopo SDL_CreateRenderer):
 *     ZyCanvas cv;  zy_canvas_init(&cv, ren, 640, 480);
 *     // a ogni fotogramma: sfondo su TUTTA la tela (SDL_RenderClear ignora il viewport), poi la scena nel suo riquadro:
 *     SDL_Rect box = zy_canvas_box(&cv);  SDL_RenderSetViewport(ren, &box);   // coordinate della scena: 0..bw, 0..bh
 *     // oppure, per le liste che si allungano sugli schermi alti: zy_canvas_tall_box(&cv) (altezza = tutta la tela)
 * Prove senza console: ZY_PANEL=1280x720 simula quello schermo (zy_panel_size per la finestra / la superficie dello screenshot).
 * Va incluso dopo SDL.h. */
#ifndef ZY_CANVAS_H
#define ZY_CANVAS_H
#include <SDL.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { int bw, bh, w, h, ox, oy, sw, sh; } ZyCanvas;   /* scena base, tela, scarto della scena, schermo letto */

/* dimensione finta dalle prove (ZY_PANEL=WxH), 1 se c'e' */
static int zy_panel_size(int *w, int *h) {
    const char *p = getenv("ZY_PANEL"); int a, b;
    if (p && sscanf(p, "%dx%d", &a, &b) == 2 && a > 0 && b > 0) { *w = a; *h = b; return 1; }
    return 0;
}

/* solo la geometria: schermo sw x sh, scena bw x bh -> tela (testabile senza SDL) */
static void zy_canvas_fit(ZyCanvas *c, int sw, int sh, int bw, int bh) {
    c->bw = bw; c->bh = bh; c->sw = sw; c->sh = sh;
    if (sw < 1 || sh < 1) { sw = bw; sh = bh; }
    if ((long)sw * bh >= (long)sh * bw) { c->h = bh; c->w = (int)((long)bh * sw / sh); if (c->w < bw) c->w = bw; }   /* piu' largo del 4:3 */
    else { c->w = bw; c->h = (int)((long)bw * sh / sw); if (c->h < bh) c->h = bh; }                                    /* piu' alto */
    c->ox = (c->w - bw) / 2; c->oy = (c->h - bh) / 2;
}

/* legge la dimensione vera dello schermo dal renderer (o ZY_PANEL), calcola la tela e la imposta come dimensione logica */
static void zy_canvas_init(ZyCanvas *c, SDL_Renderer *ren, int bw, int bh) {
    int sw = bw, sh = bh;
    if (!zy_panel_size(&sw, &sh) && (SDL_GetRendererOutputSize(ren, &sw, &sh) != 0 || sw < 1 || sh < 1)) { sw = bw; sh = bh; }
    zy_canvas_fit(c, sw, sh, bw, bh);
    fprintf(stderr, "schermo %dx%d, tela %dx%d\n", c->sw, c->sh, c->w, c->h);
    SDL_RenderSetLogicalSize(ren, c->w, c->h);
}

static SDL_Rect zy_canvas_box(const ZyCanvas *c) { SDL_Rect r = {c->ox, c->oy, c->bw, c->bh}; return r; }        /* scena 4:3 al centro */
static SDL_Rect zy_canvas_tall_box(const ZyCanvas *c) { SDL_Rect r = {c->ox, 0, c->bw, c->h}; return r; }       /* larga bw, alta tutta la tela */
#endif
