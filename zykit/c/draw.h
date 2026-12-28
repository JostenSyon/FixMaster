/* zyperos-kit: disegno veloce per le interfacce SDL. Va incluso dopo SDL.h e SDL_ttf.h. Vedi docs/ui-guide.md.
 *
 * PERCHE': il ridisegno a ogni tasto deve costare quasi niente. Creare di nuovo a ogni fotogramma il testo (TTF_Render + texture) e i
 * rettangoli arrotondati (riga per riga) rendeva lentissimo lo scorrimento sulla R36S. Qui entrambi si preparano UNA volta e si riusano.
 *
 *     zy_draw_init(ren);                                   // dopo SDL_CreateRenderer
 *     zy_text(font, "ciao", x, y, colore, ZY_LEFT);        // ZY_LEFT / ZY_CENTER / ZY_RIGHT (x e' il bordo scelto)
 *     zy_rrect(x, y, w, h, raggio, colore);                // rettangolo arrotondato pieno
 *     // lista che scorre come ZyperOS (placca che scivola + righe a pixel, 120 ms curva "out"):
 *     static ZyList L;                                     // una per ogni elenco
 *     zy_list_draw(&L, n, sel, top, x, y0, w, rowh, vis, zy_pill_color, riga_cb, dati);   // nel disegno
 *     // nel ciclo principale (vedi la guida): zy_loop_wait(&ev) al posto di SDL_WaitEvent, zy_nav_key(tasto) prima di muovere la selezione
 */
#ifndef ZY_DRAW_H
#define ZY_DRAW_H
#include <string.h>
#include "anim.h"
#include "job.h"

enum { ZY_LEFT = 0, ZY_CENTER = 1, ZY_RIGHT = 2 };

static SDL_Renderer *zy_ren;
static int zy_anim_moving;                 /* 1 se qualcosa si muove nel fotogramma appena disegnato: il ciclo allora ridisegna a 8 ms */
static int zy_glide_ms = AN_QUICK_MS;      /* durata della scorsa in corso (piu' corta a tasto tenuto) */
static int zy_list_gen;                    /* si aumenta quando cambia schermata o elenco: le liste ripartono ferme, senza scorrere dal vecchio */

static void zy_draw_init(SDL_Renderer *r) { zy_ren = r; }

/* ---- rettangoli arrotondati in cache (96 voci, la piu' vecchia viene sostituita) ---- */
typedef struct { int w, h, r; Uint32 rgb; SDL_Texture *t; } ZyRectCache;
static ZyRectCache zy_rc[96]; static int zy_rc_next;
static SDL_Texture *zy_rrect_tex(int w, int h, int r, SDL_Color c) {
    Uint32 rgb = ((Uint32)c.r << 16) | ((Uint32)c.g << 8) | c.b;
    for (int i = 0; i < 96; i++) if (zy_rc[i].t && zy_rc[i].w == w && zy_rc[i].h == h && zy_rc[i].r == r && zy_rc[i].rgb == rgb) return zy_rc[i].t;
    SDL_Surface *su = SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, SDL_PIXELFORMAT_ARGB8888); if (!su) return NULL;
    SDL_FillRect(su, NULL, 0);
    Uint32 px = SDL_MapRGBA(su->format, c.r, c.g, c.b, 255);
    for (int j = 0; j < h; j++) {   /* una striscia per riga: l'inset dell'angolo segue il cerchio */
        int d = j < r ? r - j : (j >= h - r ? j - (h - r - 1) : 0), in = 0;
        if (d > 0) { int q = r * r - d * d; in = r; while (in > 0 && (r - in) * (r - in) > q) in--; in = r - in; }
        if (w - 2 * in < 1) continue;
        SDL_Rect sp = {in, j, w - 2 * in, 1}; SDL_FillRect(su, &sp, px);
    }
    ZyRectCache *e = &zy_rc[zy_rc_next]; zy_rc_next = (zy_rc_next + 1) % 96;
    if (e->t) SDL_DestroyTexture(e->t);
    e->t = SDL_CreateTextureFromSurface(zy_ren, su); e->w = w; e->h = h; e->r = r; e->rgb = rgb;
    SDL_FreeSurface(su); return e->t;
}
static void zy_rrect(int x, int y, int w, int h, int r, SDL_Color c) {
    if (w < 2 || h < 2) return;
    if (r * 2 > h) r = h / 2;
    SDL_Texture *t = zy_rrect_tex(w, h, r, c); if (!t) return;
    SDL_Rect d = {x, y, w, h}; SDL_RenderCopy(zy_ren, t, NULL, &d);
}

/* ---- testo in cache (320 voci: font + stringa + colore) ---- */
typedef struct { TTF_Font *f; char s[200]; Uint32 rgb; SDL_Texture *t; int w, h; } ZyTextCache;
static ZyTextCache zy_tc[320]; static int zy_tc_next;
static void zy_text(TTF_Font *f, const char *s, int x, int y, SDL_Color c, int anchor) {
    if (!s || !*s) return;
    Uint32 rgb = ((Uint32)c.r << 16) | ((Uint32)c.g << 8) | c.b; ZyTextCache *e = NULL;
    for (int i = 0; i < 320; i++) if (zy_tc[i].t && zy_tc[i].f == f && zy_tc[i].rgb == rgb && !strncmp(zy_tc[i].s, s, sizeof zy_tc[i].s - 1)) { e = &zy_tc[i]; break; }
    if (!e) {
        SDL_Surface *su = TTF_RenderUTF8_Blended(f, s, c); if (!su) return;
        e = &zy_tc[zy_tc_next]; zy_tc_next = (zy_tc_next + 1) % 320;
        if (e->t) SDL_DestroyTexture(e->t);
        e->t = SDL_CreateTextureFromSurface(zy_ren, su); e->f = f; e->rgb = rgb; e->w = su->w; e->h = su->h;
        snprintf(e->s, sizeof e->s, "%s", s); SDL_FreeSurface(su);
        if (!e->t) return;
    }
    SDL_Rect d = {x, y, e->w, e->h};
    if (anchor == ZY_CENTER) d.x -= e->w / 2; else if (anchor == ZY_RIGHT) d.x -= e->w;
    SDL_RenderCopy(zy_ren, e->t, NULL, &d);
}
/* ---- misure di testo in cache: TTF_SizeUTF8 e' lento, e accorciare "a tentativi" a ogni fotogramma per ogni riga rende lenta la lista ---- */
typedef struct { TTF_Font *f; int maxw; char in[200], out[200]; int w; } ZyFitCache;
static ZyFitCache zy_fc[256]; static int zy_fc_next;
static int zy_text_w(TTF_Font *f, const char *s) {   /* larghezza in pixel, in cache */
    for (int i = 0; i < 256; i++) if (zy_fc[i].f == f && zy_fc[i].maxw == -1 && !strncmp(zy_fc[i].in, s, sizeof zy_fc[i].in - 1)) return zy_fc[i].w;
    int w = 0, h = 0; TTF_SizeUTF8(f, s, &w, &h);
    ZyFitCache *e = &zy_fc[zy_fc_next]; zy_fc_next = (zy_fc_next + 1) % 256;
    e->f = f; e->maxw = -1; snprintf(e->in, sizeof e->in, "%s", s); e->w = w; return w;
}
/* testo accorciato con "..." per entrare in maxw pixel (il risultato e' in cache: lo stesso testo non si rimisura a ogni fotogramma) */
static void zy_text_fit(TTF_Font *f, const char *s, int x, int y, int maxw, SDL_Color c, int anchor) {
    for (int i = 0; i < 256; i++) if (zy_fc[i].f == f && zy_fc[i].maxw == maxw && !strncmp(zy_fc[i].in, s, sizeof zy_fc[i].in - 1)) { zy_text(f, zy_fc[i].out, x, y, c, anchor); return; }
    char b[200]; snprintf(b, sizeof b, "%s", s);
    int w = 0, h = 0; TTF_SizeUTF8(f, b, &w, &h);
    if (w > maxw) {
        int dw = 0; TTF_SizeUTF8(f, "...", &dw, &h);
        size_t n = strlen(b);
        while (n > 1 && w + dw > maxw) { n--; while (n > 1 && (b[n] & 0xC0) == 0x80) n--; b[n] = 0; TTF_SizeUTF8(f, b, &w, &h); }
        strncat(b, "...", sizeof b - strlen(b) - 1);
    }
    ZyFitCache *e = &zy_fc[zy_fc_next]; zy_fc_next = (zy_fc_next + 1) % 256;
    e->f = f; e->maxw = maxw; snprintf(e->in, sizeof e->in, "%s", s); snprintf(e->out, sizeof e->out, "%s", b);
    zy_text(f, b, x, y, c, anchor);
}

/* da chiamare se si cambiano i font (o il tema, se il colore non e' nella chiave): svuota le cache */
static void zy_draw_flush(void) {
    for (int i = 0; i < 96; i++) { if (zy_rc[i].t) SDL_DestroyTexture(zy_rc[i].t); zy_rc[i].t = NULL; }
    for (int i = 0; i < 320; i++) { if (zy_tc[i].t) SDL_DestroyTexture(zy_tc[i].t); zy_tc[i].t = NULL; }
    memset(zy_fc, 0, sizeof zy_fc);
}

/* ---- ciclo principale e tasti ---- */
/* Al posto di SDL_WaitEvent: finche' qualcosa si muove aspetta 8 ms (si ridisegna), con un lavoro in background 40 ms, da fermo 100 ms: con KMS un solo fotogramma puo' non arrivare a video (doppio buffer), quindi anche da fermi si ridisegna ogni tanto, come fa ZManager. */
static int zy_loop_wait(SDL_Event *ev) { return SDL_WaitEventTimeout(ev, zy_anim_moving ? 8 : zy_job_busy() ? 40 : 100); }
/* Da chiamare a ogni pressione di Su/Giu/Pagina (anche le ripetizioni): a tasto tenuto la scorsa si accorcia, cosi' non si accumula ritardo. */
static void zy_nav_key(void) { static Uint32 last = 0; Uint32 now = SDL_GetTicks(); zy_glide_ms = an_glide_ms(now - last); last = now; }
/* All'inizio di ogni disegno: azzera il "si muove", e se la schermata e' cambiata le liste ripartono ferme. */
static void zy_frame_begin(int screen_id) { static int last = -1; if (screen_id != last) { last = screen_id; zy_list_gen++; } zy_anim_moving = 0; }

/* ---- lista che scorre ---- */
typedef struct { Glide sel, top; int seen; } ZyList;
/* Disegna una riga: pass 0 = la scheda sotto (sotto la placca), pass 1 = il contenuto (sopra); near = 1 sulla riga della placca (testo on-accent). */
typedef void (*ZyRowFn)(void *ud, int i, int y, int near, int pass);
/* sel/top = riga scelta e prima riga visibile (li gestisce l'app); la placca di focus ha il colore "pill". */
static void zy_list_draw(ZyList *L, int n, int sel, int top, int x, int y0, int w, int rowh, int vis, SDL_Color pill, ZyRowFn fn, void *ud) {
    unsigned tn = SDL_GetTicks();
    if (L->seen != zy_list_gen + 1) { L->seen = zy_list_gen + 1; gl_snap(&L->sel, (float)(sel * rowh)); gl_snap(&L->top, (float)(top * rowh)); }
    int big = abs(top * rowh - (int)L->top.to) > vis * rowh || abs(sel * rowh - (int)L->sel.to) > vis * rowh;   /* salti grandi: niente effetto */
    int dur = big ? 0 : zy_glide_ms;
    float vt = gl_to(&L->top, (float)(top * rowh), tn, dur), vs = gl_to(&L->sel, (float)(sel * rowh), tn, dur);
    if (gl_active(&L->top) || gl_active(&L->sel)) zy_anim_moving = 1;
    SDL_Rect clip = {x, y0, w, vis * rowh}; SDL_RenderSetClipRect(zy_ren, &clip);
    int first = (int)(vt / rowh), shift = (int)(vt + 0.5f), near = (int)(vs / rowh + 0.5f);
    for (int i = first; i < n && i <= first + vis; i++) fn(ud, i, y0 + i * rowh - shift, 0, 0);
    if (n) zy_rrect(x + 8, y0 + (int)(vs + 0.5f) - shift, w - 16, rowh - 6, 12, pill);
    for (int i = first; i < n && i <= first + vis; i++) fn(ud, i, y0 + i * rowh - shift, i == near, 1);
    SDL_RenderSetClipRect(zy_ren, NULL);
    if (n > vis) { int h = vis * rowh, th = h * vis / n; if (th < 20) th = 20; int ty = y0 + (int)((h - th) * (vt / rowh) / (n - vis)); zy_rrect(x + w - 6, ty, 4, th, 2, (SDL_Color){128, 128, 128, 255}); }
}
#endif
