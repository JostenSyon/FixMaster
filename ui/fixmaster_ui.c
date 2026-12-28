/* FixMaster: interfaccia (SDL2). Il lavoro vero lo fa fixmaster.py: questa finestra lo lancia, legge le righe TSV che stampa
 * e le mostra. Nessuna correzione parte senza A su "Correggi" e ogni correzione si puo' annullare.
 * Tasti (pad.h): croce su/giu, A = scegli, B = indietro. Prove senza console: FIXMASTER_KEYS="d,d,a" + FIXMASTER_SHOT=file.bmp,
 * ZY_PANEL=1280x720 simula quello schermo. */
#include <SDL.h>
#include <SDL_ttf.h>
#include <SDL_image.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include "../zykit/c/pad.h"
#include "../zykit/c/canvas.h"
#include "../zykit/c/draw.h"
#include "qrcodegen.h"   /* Nayuki, MIT: genera il QR della segnalazione (testina una volta sola, vedi make_qr) */

#define BW 640
#define BH 480
#define MAXP 160
#define MAXF 160

typedef struct { char sev[8], port[96], id[32], fix[32], fixlabel[128], text[512], arg[96]; } Finding;   /* arg: a chi si applica il fix (un port, o il nome di una libreria) */

static SDL_Window *win; static SDL_Renderer *ren; static ZyCanvas cv;
static TTF_Font *f_title, *f_row, *f_small;
static SDL_Color C_BG, C_CARD, C_TEXT, C_DIM, C_ACC, C_ACCTXT, C_ERR, C_WARN, C_OK;
static int lang_it = 1, dark = 0;
static char appdir[PATH_MAX] = ".";
static char ports[MAXP][96]; static int nports;
static Finding fnd[MAXF]; static int nf;
static char last_query[512];   /* argomenti con cui rifare la scansione dopo una correzione */

#define T(it, en) (lang_it ? (it) : (en))

/* ---------- disegno ---------- */
static void col(SDL_Color c) { SDL_SetRenderDrawColor(ren, c.r, c.g, c.b, 255); }
static void rrect(int x, int y, int w, int h, int r, SDL_Color c) { zy_rrect(x, y, w, h, r, c); }   /* cache nel kit (draw.h) */
static int text_w(TTF_Font *f, const char *s) { return zy_text_w(f, s); }   /* misura in cache (kit) */
static void text(TTF_Font *f, const char *s, int x, int y, SDL_Color c, int anchor) { zy_text(f, s, x, y, c, anchor); }   /* 0 sinistra, 1 centro, 2 destra */
static void text_fit(TTF_Font *f, const char *s, int x, int y, int maxw, SDL_Color c) { zy_text_fit(f, s, x, y, maxw, c, ZY_LEFT); }   /* accorcia con ..., in cache (kit) */
static int wrap(TTF_Font *f, const char *s, int maxw, int x, int y, int maxlines, SDL_Color c) {   /* a capo per parole, torna le righe usate */
    char line[600] = ""; int n = 0, lh = TTF_FontLineSkip(f);
    char buf[600]; snprintf(buf, sizeof buf, "%s", s);
    for (char *w = strtok(buf, " "); w; w = strtok(NULL, " ")) {
        char t[700]; snprintf(t, sizeof t, "%s%s%s", line, *line ? " " : "", w);
        if (*line && text_w(f, t) > maxw) {
            if (n < maxlines) text(f, line, x, y + n * lh, c, 0);
            n++; snprintf(line, sizeof line, "%s", w);
        } else snprintf(line, sizeof line, "%s", t);
    }
    if (*line) { if (n < maxlines) text(f, line, x, y + n * lh, c, 0); n++; }
    return n;
}

/* Come wrap(), ma dentro un riquadro alto boxh: se il testo e' piu' lungo scorre da solo (pausa, scorre, pausa, riparte).
   id = cosa si sta leggendo: quando cambia, lo scorrimento riparte dall'inizio. */
static void wrap_scroll(TTF_Font *f, const char *s, int maxw, int x, int y, int boxh, SDL_Color c, int id) {
    int lh = TTF_FontLineSkip(f), n = wrap(f, s, maxw, x, y, 0, c), total = n * lh;
    if (total <= boxh) { wrap(f, s, maxw, x, y, n, c); return; }
    static int last_id = -1; static Uint32 t_start = 0;
    Uint32 now = SDL_GetTicks();
    if (id != last_id) { last_id = id; t_start = now; }
    int over = total - boxh, pause = 1800, speed = 28;   /* px al secondo */
    Uint32 run = (Uint32)(over * 1000 / speed), cycle = 2 * pause + run, t = (now - t_start) % cycle;
    int off = t < (Uint32)pause ? 0 : t < (Uint32)pause + run ? (int)((t - pause) * speed / 1000) : over;
    SDL_Rect clip = {x - 4, y - 2, maxw + 8, boxh + 4};
    SDL_RenderSetClipRect(ren, &clip);
    wrap(f, s, maxw, x, y - off, n, c);
    SDL_RenderSetClipRect(ren, NULL);
    zy_anim_moving = 1;
}

static void theme_init(void) {
    const char *t = getenv("R36S_THEME_DEFAULT"); dark = t && atoi(t) == 1;
    int ar = 190, ag = 242, ab = 60; const char *a = getenv("R36S_ACCENT"); if (a) sscanf(a, "%d,%d,%d", &ar, &ag, &ab);
    C_ACC = (SDL_Color){ar, ag, ab, 255};
    int lum = (ar * 299 + ag * 587 + ab * 114) / 1000;
    C_ACCTXT = lum > 140 ? (SDL_Color){24, 26, 20, 255} : (SDL_Color){250, 250, 250, 255};
    if (dark) { C_BG = (SDL_Color){18, 20, 24, 255}; C_CARD = (SDL_Color){36, 40, 46, 255}; C_TEXT = (SDL_Color){238, 240, 236, 255}; C_DIM = (SDL_Color){150, 156, 150, 255}; }
    else { C_BG = (SDL_Color){232, 224, 208, 255}; C_CARD = (SDL_Color){248, 243, 232, 255}; C_TEXT = (SDL_Color){38, 34, 28, 255}; C_DIM = (SDL_Color){120, 112, 98, 255}; }
    C_ERR = (SDL_Color){214, 74, 64, 255}; C_WARN = (SDL_Color){226, 160, 40, 255}; C_OK = (SDL_Color){70, 170, 100, 255};
}
/* lingua: automatica (quella di ZyperOS, passata dal launcher come R36S_LANG), italiano o inglese; la scelta sta in Informazioni (tasto X)
 * e si salva in $USERDATA_PATH/fixmaster/language (auto | it | en) */
static int lang_mode, lang_auto_it = 1;   /* 0 automatica, 1 italiano, 2 inglese */
static const char *LANG_FILE[] = {"auto", "it", "en"};
static void lang_path(char *dst, size_t n) {
    const char *u = getenv("USERDATA_PATH");
    if (u && *u) snprintf(dst, n, "%s/fixmaster/language", u); else snprintf(dst, n, "%s/language", appdir);
}
static void lang_apply(void) { lang_it = lang_mode == 1 ? 1 : lang_mode == 2 ? 0 : lang_auto_it; }
static void lang_init(void) {
    const char *e = getenv("FIXMASTER_LANG"); if (!e || !*e) e = getenv("R36S_LANG");
    lang_auto_it = e && !strncmp(e, "it", 2);
    char p[PATH_MAX + 40], l[40] = ""; lang_path(p, sizeof p);
    FILE *f = fopen(p, "r");
    if (f) { if (fgets(l, sizeof l, f)) { l[strcspn(l, "\r\n")] = 0; for (int i = 0; i < 3; i++) if (!strcmp(l, LANG_FILE[i])) lang_mode = i; } fclose(f); }
    lang_apply();
}
static void lang_cycle(void) {
    lang_mode = (lang_mode + 1) % 3; lang_apply();
    char p[PATH_MAX + 40], d[PATH_MAX + 40]; lang_path(p, sizeof p);
    snprintf(d, sizeof d, "%s", p); char *sl = strrchr(d, '/'); if (sl) { *sl = 0; mkdir(d, 0755); }
    FILE *f = fopen(p, "w"); if (f) { fprintf(f, "%s\n", LANG_FILE[lang_mode]); fclose(f); }
}

static void header(const char *title, const char *sub) {
    text(f_title, title, 24, 18, C_TEXT, 0);
    if (sub) text(f_small, sub, 24, 58, C_DIM, 0);
}
static void footer(const char *hints) { text(f_small, hints, BW / 2, BH - 28, C_DIM, 1); }

static void begin_frame(void) {
    SDL_RenderSetViewport(ren, NULL);
    col(C_BG); SDL_RenderClear(ren);
    SDL_Rect b = zy_canvas_box(&cv); SDL_RenderSetViewport(ren, &b);
}

/* ---------- motore ---------- */
static void shq(char *dst, size_t n, const char *s) {   /* 'testo' per la shell */
    size_t o = 0; dst[o++] = '\'';
    for (; *s && o + 5 < n; s++) { if (*s == '\'') { memcpy(dst + o, "'\\''", 4); o += 4; } else dst[o++] = *s; }
    dst[o++] = '\''; dst[o] = 0;
}
static FILE *engine(const char *args) {
    char cmd[1400];
    snprintf(cmd, sizeof cmd, "cd '%s' && python3 -I fixmaster.py %s --lang %s 2>&1", appdir, args, lang_it ? "it" : "en");
    return popen(cmd, "r");
}
static void load_ports(void) {
    zy_list_gen++; nports = 0; FILE *p = engine("ports"); if (!p) return;
    char l[200]; while (fgets(l, sizeof l, p) && nports < MAXP) { l[strcspn(l, "\r\n")] = 0; if (*l) snprintf(ports[nports++], sizeof ports[0], "%s", l); }
    pclose(p);
}
/* controllo di tutti i port: il motore (opzione --progress) stampa "P<TAB>port<TAB>fatti<TAB>totale" prima di ogni port */
static void draw_scan(const char *name, long long done, long long total) {
    begin_frame(); header(T("Controllo dei port", "Checking ports"), "");
    int pct = total > 0 ? (int)(done * 100 / total) : 0;
    rrect(40, 200, BW - 80, 26, 13, C_CARD);
    if (pct > 0) rrect(40, 200, (BW - 80) * pct / 100 < 26 ? 26 : (BW - 80) * pct / 100, 26, 13, C_ACC);
    char b[80]; snprintf(b, sizeof b, "%lld / %lld  (%d%%)", done, total, pct);
    text(f_row, b, BW / 2, 245, C_TEXT, 1);
    text(f_small, name, BW / 2, 285, C_DIM, 1);
    SDL_RenderPresent(ren);
}
static void load_findings(const char *args) {
    zy_list_gen++; nf = 0; snprintf(last_query, sizeof last_query, "%s", args);
    char a[1500]; snprintf(a, sizeof a, "%s --tsv%s", args, strncmp(args, "scan", 4) ? "" : " --progress");
    FILE *p = engine(a); if (!p) return;
    char l[1400];
    while (fgets(l, sizeof l, p) && nf < MAXF) {
        l[strcspn(l, "\r\n")] = 0;
        if (l[0] == 'P' && l[1] == '\t') {
            char nm[96] = ""; long long d = 0, tt = 0; char *x = l + 2, *y = strchr(x, '\t');
            if (y) { *y = 0; snprintf(nm, sizeof nm, "%s", x); sscanf(y + 1, "%lld\t%lld", &d, &tt); draw_scan(nm, d, tt); SDL_PumpEvents(); }
            continue;
        }
        char *fld[7] = {0}; int k = 0; char *s = l;
        while (k < 7) { fld[k++] = s; char *t = strchr(s, '\t'); if (!t || k == 7) break; *t = 0; s = t + 1; }
        if (k < 7) continue;
        Finding *f = &fnd[nf++];
        snprintf(f->sev, sizeof f->sev, "%s", fld[0]); snprintf(f->port, sizeof f->port, "%s", fld[1]); snprintf(f->id, sizeof f->id, "%s", fld[2]);
        snprintf(f->fix, sizeof f->fix, "%s", fld[3]); snprintf(f->fixlabel, sizeof f->fixlabel, "%s", fld[4]); snprintf(f->text, sizeof f->text, "%s", fld[5]); snprintf(f->arg, sizeof f->arg, "%s", fld[6]);
    }
    pclose(p);
}
static int run_simple(const char *args, char *out, size_t n) {   /* fix / undo: una riga "OK: ..." o "ERRORE: ..." */
    out[0] = 0; FILE *p = engine(args); if (!p) return 0;
    char l[300]; while (fgets(l, sizeof l, p)) { l[strcspn(l, "\r\n")] = 0; if (*l) snprintf(out, n, "%s", l); }
    pclose(p); return !strncmp(out, "OK", 2);
}
static int run_issue_url(const char *args, char *out, size_t n) {   /* issue-url: una riga con l'URL GitHub gia' compilato */
    out[0] = 0; FILE *p = engine(args); if (!p) return 0;
    char l[2000];
    while (fgets(l, sizeof l, p)) { l[strcspn(l, "\r\n")] = 0; if (!strncmp(l, "https://", 8)) snprintf(out, n, "%s", l); }
    pclose(p); return out[0] != 0;
}
/* QR della segnalazione: la texture si fa una volta sola qui (mai nel disegno, che e' a 100 ms da fermo). */
static SDL_Texture *qr_tex; static int qr_dim, qr_cells, qr_full;   /* qr_full: Y = il QR a schermo intero */
static int qr_scale(int full) { int s = (full ? BH : 305) / (qr_cells ? qr_cells : 1); return s < 1 ? 1 : s; }   /* intero: i moduli restano nitidi */
static int make_qr(const char *url) {
    if (qr_tex) { SDL_DestroyTexture(qr_tex); qr_tex = NULL; }
    qr_dim = 0;
    uint8_t tmp[qrcodegen_BUFFER_LEN_MAX], qr[qrcodegen_BUFFER_LEN_MAX];
    if (!qrcodegen_encodeText(url, tmp, qr, qrcodegen_Ecc_LOW, 1, qrcodegen_VERSION_MAX, qrcodegen_Mask_AUTO, true)) return 0;
    int size = qrcodegen_getSize(qr), cells = size + 6, px = 1;   /* un pixel per modulo, bordo bianco di 3 moduli: la dimensione si sceglie quando si disegna (normale o intero schermo) */
    qr_cells = cells; qr_full = 0; qr_dim = cells;
    qr_tex = SDL_CreateTexture(ren, SDL_PIXELFORMAT_RGBA8888, SDL_TEXTUREACCESS_STREAMING, cells, cells);
    if (!qr_tex) return 0;
    SDL_SetTextureScaleMode(qr_tex, SDL_ScaleModeNearest);
    void *pix; int pitch;
    if (SDL_LockTexture(qr_tex, NULL, &pix, &pitch) != 0) { SDL_DestroyTexture(qr_tex); qr_tex = NULL; return 0; }
    SDL_PixelFormat *fmt = SDL_AllocFormat(SDL_PIXELFORMAT_RGBA8888);
    Uint32 white = SDL_MapRGBA(fmt, 255, 255, 255, 255), black = SDL_MapRGBA(fmt, 0, 0, 0, 255);
    for (int y = 0; y < cells; y++) for (int x = 0; x < cells; x++) {
        int dark = x >= 3 && y >= 3 && x < 3 + size && y < 3 + size && qrcodegen_getModule(qr, x - 3, y - 3);
        Uint32 *row = (Uint32 *)((char *)pix + y * px * pitch) + x * px;
        for (int j = 0; j < px; j++) for (int i = 0; i < px; i++) row[i + j * (pitch / 4)] = dark ? black : white;
    }
    SDL_UnlockTexture(qr_tex); SDL_FreeFormat(fmt);
    return 1;
}

/* fix lunghi (download): il motore stampa "P<TAB>nome<TAB>fatti<TAB>totale"; B annulla (file /tmp/fixmaster.cancel, controllato dal motore) */
static void draw_progress(const char *name, long long done, long long total) {
    begin_frame(); header(T("Download", "Download"), name);
    int pct = total > 0 ? (int)(done * 100 / total) : 0;
    rrect(40, 200, BW - 80, 26, 13, C_CARD);
    if (pct > 0) rrect(40, 200, (BW - 80) * pct / 100 < 26 ? 26 : (BW - 80) * pct / 100, 26, 13, C_ACC);
    char b[80]; snprintf(b, sizeof b, "%lld / %lld MB  (%d%%)", done >> 20, total >> 20, pct);
    text(f_row, b, BW / 2, 245, C_TEXT, 1);
    text(f_small, T("Non spegnere la console. Serve il Wi-Fi.", "Do not turn the console off. Wi-Fi is needed."), BW / 2, 295, C_DIM, 1);
    footer(T("B  Annulla", "B  Cancel")); SDL_RenderPresent(ren);
}
static int run_progress(const char *args, char *out, size_t n) {
    out[0] = 0; FILE *p = engine(args); if (!p) return 0;
    int fd = fileno(p); fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
    char buf[2048]; size_t len = 0; int eof = 0;
    draw_progress("", 0, 0);
    while (!eof) {
        ssize_t r = read(fd, buf + len, sizeof buf - 1 - len);
        if (r == 0) eof = 1; else if (r > 0) len += (size_t)r; else SDL_Delay(60);
        buf[len] = 0;
        char *nl;
        while ((nl = strchr(buf, '\n'))) {
            *nl = 0;
            if (buf[0] == 'P' && buf[1] == '\t') {
                char nm[96]; long long d = 0, t = 0; char *a = buf + 2, *b2 = strchr(a, '\t');
                if (b2) { *b2 = 0; snprintf(nm, sizeof nm, "%s", a); sscanf(b2 + 1, "%lld\t%lld", &d, &t); draw_progress(nm, d, t); }
            } else if (buf[0]) snprintf(out, n, "%s", buf);
            size_t rest = len - (size_t)(nl + 1 - buf); memmove(buf, nl + 1, rest + 1); len = rest;
        }
        if (len >= sizeof buf - 2) len = 0;
        SDL_Event e;
        while (SDL_PollEvent(&e)) if (e.type == SDL_KEYDOWN && e.key.keysym.sym == SDLK_ESCAPE) { FILE *c = fopen("/tmp/fixmaster.cancel", "w"); if (c) fclose(c); }
    }
    if (len && buf[0] && !(buf[0] == 'P' && buf[1] == '\t')) snprintf(out, n, "%s", buf);
    pclose(p); remove("/tmp/fixmaster.cancel");
    return !strncmp(out, "OK", 2);
}

/* ---------- icona dello scaffale (Informazioni, tasto Y) ----------
 * Scelta salvata in $USERDATA_PATH/fixmaster/icon-style (auto | default | accent); il launcher la legge a ogni avvio e uscita. */
static int icon_mode;   /* 0 automatica (segue il tema), 1 predefinita (cartone), 2 accent */
static const char *ICON_FILE[] = {"auto", "default", "accent"};
static void icon_path(char *dst, size_t n) {
    const char *u = getenv("USERDATA_PATH");
    if (u && *u) snprintf(dst, n, "%s/fixmaster/icon-style", u); else snprintf(dst, n, "%s/icon-style", appdir);
}
static void icon_load(void) {
    char p[PATH_MAX + 40], l[40] = ""; icon_path(p, sizeof p);
    FILE *f = fopen(p, "r"); if (!f) return;
    if (fgets(l, sizeof l, f)) { l[strcspn(l, "\r\n")] = 0; for (int i = 0; i < 3; i++) if (!strcmp(l, ICON_FILE[i])) icon_mode = i; }
    fclose(f);
}
static void icon_apply(void) {   /* salva e rifa subito l'icona, senza aspettare l'uscita */
    char p[PATH_MAX + 40], d[PATH_MAX + 40]; icon_path(p, sizeof p);
    snprintf(d, sizeof d, "%s", p); char *sl = strrchr(d, '/'); if (sl) { *sl = 0; mkdir(d, 0755); }
    FILE *f = fopen(p, "w"); if (f) { fprintf(f, "%s\n", ICON_FILE[icon_mode]); fclose(f); }
    const char *th = getenv("R36S_THEME_DEFAULT");
    const char *v = icon_mode == 1 ? "kraft" : icon_mode == 2 ? "accent" : (th && atoi(th) == 1 ? "accent" : "kraft");
    char cmd[PATH_MAX * 2 + 200], im[PATH_MAX + 20];
    snprintf(im, sizeof im, "%s/../images", appdir); mkdir(im, 0755);
    snprintf(cmd, sizeof cmd, "python3 '%s/make_icon.py' '%s/FixMaster-image.png' auto %s >/dev/null 2>&1", appdir, im, v);
    zy_job_run(cmd);   /* in background: Python sulla R36S ci mette mezzo secondo, lo schermo non deve fermarsi (kit job.h) */
}
static SDL_Texture *icon_tex; static int icon_tex_mode = -1;   /* -1 = da (ri)caricare: all'inizio e quando il lavoro in background finisce */
static void icon_preview_load(void) {   /* l'icona che c'e' ora sullo scaffale (o quella del pacchetto, se non e' ancora stata creata) */
    if (icon_tex) { SDL_DestroyTexture(icon_tex); icon_tex = NULL; }
    char p[PATH_MAX + 40]; SDL_Surface *su;
    snprintf(p, sizeof p, "%s/../images/FixMaster-image.png", appdir); su = IMG_Load(p);
    if (!su) { snprintf(p, sizeof p, "%s/icon.png", appdir); su = IMG_Load(p); }
    if (su) { icon_tex = SDL_CreateTextureFromSurface(ren, su); SDL_FreeSurface(su); }
    if (icon_tex) SDL_SetTextureScaleMode(icon_tex, SDL_ScaleModeNearest);
    icon_tex_mode = 0;
}
static const char *icon_label(void) {
    switch (icon_mode) { case 1: return T("Predefinita", "Default"); case 2: return "Accent"; default: return T("Automatica", "Auto"); }
}
static void draw_about(void) {
    begin_frame();
    if (icon_tex_mode == -1) icon_preview_load();
    char ver[40] = "?"; { char p[PATH_MAX + 20]; snprintf(p, sizeof p, "%s/version.txt", appdir); FILE *f = fopen(p, "r"); if (f) { if (fgets(ver, sizeof ver, f)) ver[strcspn(ver, "\r\n ")] = 0; fclose(f); } }
    text(f_row, T("Informazioni", "About"), BW / 2, 24, C_TEXT, 1);
    rrect(40, 74, 124, 124, 16, C_CARD);
    if (icon_tex) { SDL_Rect d = {48, 82, 108, 108}; SDL_RenderCopy(ren, icon_tex, NULL, &d); }
    text(f_title, "FixMaster", 188, 78, C_TEXT, 0);
    char v[60]; snprintf(v, sizeof v, "v%s", ver); text(f_row, v, 188, 126, C_DIM, 0);
    text(f_row, T("di JostenSyon", "by JostenSyon"), 188, 158, C_TEXT, 0);
    wrap(f_small, T("Legge i file e i log dei port di PortMaster, spiega cosa non va e ripara i problemi noti: port.json, mappa dei tasti, file ._ del Mac, runtime e librerie mancanti. Ogni correzione si puo' annullare. Fa parte di R36S Store.",
                    "Reads the files and logs of PortMaster ports, explains what is wrong and repairs known problems: port.json, button map, macOS ._ files, missing runtimes and libraries. Every fix can be undone. Part of R36S Store."), 560, 40, 222, 4, C_DIM);
    text(f_small, "github.com/JostenSyon/r36s-store", BW / 2, 338, C_DIM, 1);
    char ic[80]; snprintf(ic, sizeof ic, "%s: %s", T("Icona", "Icon"), icon_label());
    text(f_row, ic, BW / 2, 366, C_TEXT, 1);
    char lg[80]; snprintf(lg, sizeof lg, "%s: %s", T("Lingua", "Language"), lang_mode == 1 ? "Italiano" : lang_mode == 2 ? "English" : T("Automatica", "Automatic"));
    text(f_row, lg, BW / 2, 398, C_TEXT, 1);
    footer(T("X  Lingua    Y  Icona    B  Indietro", "X  Language    Y  Icon    B  Back"));
}

/* ---------- schermo dei giochi libretro (RetroArch -> diatom) ----------
 * Scelta salvata in $USERDATA_PATH/fixmaster/display-mode (blur | bars | stretch); la legge retroarch-diatom.sh a ogni avvio di un port. */
static int disp_mode;   /* 0 blur (predefinito), 1 bande nere, 2 tutto schermo */
static const char *DISP_FILE[] = {"blur", "bars", "stretch"};
static void disp_path(char *dst, size_t n) {
    const char *u = getenv("USERDATA_PATH");
    if (u && *u) snprintf(dst, n, "%s/fixmaster/display-mode", u); else snprintf(dst, n, "%s/display-mode", appdir);
}
static void disp_load(void) {
    char p[PATH_MAX + 40], l[40] = ""; disp_path(p, sizeof p);
    FILE *f = fopen(p, "r"); if (!f) return;
    if (fgets(l, sizeof l, f)) { l[strcspn(l, "\r\n")] = 0; for (int i = 0; i < 3; i++) if (!strcmp(l, DISP_FILE[i])) disp_mode = i; }
    fclose(f);
}
static void disp_save(void) {
    char p[PATH_MAX + 40], d[PATH_MAX + 40]; disp_path(p, sizeof p);
    snprintf(d, sizeof d, "%s", p); char *sl = strrchr(d, '/'); if (sl) { *sl = 0; mkdir(d, 0755); }
    FILE *f = fopen(p, "w"); if (f) { fprintf(f, "%s\n", DISP_FILE[disp_mode]); fclose(f); }
}
static const char *disp_label(int i) {
    static char b[120];
    const char *t = i == 0 ? T("Bordo sfocato", "Blurred border") : i == 1 ? T("Bande nere", "Black bars") : T("Tutto schermo (si deforma)", "Full screen (stretched)");
    snprintf(b, sizeof b, "%s%s", i == disp_mode ? "> " : "   ", t); return b;
}

/* ---------- schermate ---------- */
enum { S_HOME, S_PORTS, S_SYMPTOM, S_RESULTS, S_MSG, S_CONFIRM, S_ABOUT, S_DISPLAY, S_FIXES, S_REMOVE, S_LIBS, S_LIBDEL, S_QR };
static int screen = S_HOME, sel[16], top[16];   /* una voce per schermata: l'indice e' S_xxx */
static char msg_title[160], msg_body[600];
static int msg_back = S_HOME;
static int pending_fix = -1;
static int quit = 0;
static int cur_port = -1, cur_sym = -1, report_mode;   /* report_mode: la patria e' il QR (S_QR), non i risultati */

static const char *SYM_ARG[] = {"black-home", "black-audio", "no-input", "wont-start", "portmaster-crash", NULL};
static const char *sym_label(int i) {
    switch (i) {
    case 0: return T("Schermo nero, poi torna alla home", "Black screen, then back to home");
    case 1: return T("Schermo nero ma si sente il gioco", "Black screen but I hear the game");
    case 2: return T("Parte ma i tasti non rispondono", "It starts but buttons do nothing");
    case 3: return T("Non parte proprio", "It does not start at all");
    case 4: return T("PortMaster va in crash", "PortMaster crashes");
    default: return T("Non so: controlla tutto", "No idea: check everything");
    }
}
#define NSYM 6

static void show_msg(const char *t, const char *b, int back) { snprintf(msg_title, sizeof msg_title, "%s", t); snprintf(msg_body, sizeof msg_body, "%s", b); msg_back = back; screen = S_MSG; }
static int flush_keys;   /* dopo un'attesa lunga i tasti accumulati vanno scartati */
static void busy(const char *s) {
    flush_keys = 1;
    begin_frame(); header("FixMaster", NULL);
    text(f_row, s, BW / 2, BH / 2 - 16, C_TEXT, 1); SDL_RenderPresent(ren);
}

static void list_nav(int idx, int n, int key) {   /* su / giu / pagina */
    if (n < 1) return;
    if (key == SDLK_UP) sel[idx] = (sel[idx] + n - 1) % n;
    else if (key == SDLK_DOWN) sel[idx] = (sel[idx] + 1) % n;
    else if (key == SDLK_PAGEUP) sel[idx] = sel[idx] - 6 < 0 ? 0 : sel[idx] - 6;
    else if (key == SDLK_PAGEDOWN) sel[idx] = sel[idx] + 6 >= n ? n - 1 : sel[idx] + 6;
    int vis = 6; if (sel[idx] < top[idx]) top[idx] = sel[idx]; if (sel[idx] >= top[idx] + vis) top[idx] = sel[idx] - vis + 1;
}
/* liste con scorrimento da sistema operativo (stessa animazione di ZManager, anim.h): la placca scivola alla riga scelta, le righe scorrono a pixel */
static ZyList zl[16]; static int cur_rowh = 52;
typedef void (*RowFn)(int k, int y, int near, int pass);
static RowFn cur_fn;
static void row_tramp(void *ud, int i, int y, int near, int pass) { (void)ud; cur_fn(i, y, near, pass); }
static void glide_list(int idx, int n, int y0, int rowh, int vis, RowFn fn) {   /* scorrimento come il sistema: zy_list_draw (kit) */
    cur_rowh = rowh; cur_fn = fn;
    zy_list_draw(&zl[idx], n, sel[idx], top[idx], 16, y0, BW - 32, rowh, vis, C_ACC, row_tramp, NULL);
}
static const char *(*row_label)(int);
static void row_simple(int k, int y, int near, int pass) {
    if (pass == 0) { rrect(24, y, BW - 48, cur_rowh - 6, 12, C_CARD); return; }
    text_fit(f_row, row_label(k), 44, y + (cur_rowh - 6 - TTF_FontHeight(f_row)) / 2, BW - 90, near ? C_ACCTXT : C_TEXT);
}
static void draw_rows(int idx, int n, const char *(*label)(int), int y0, int rowh, int vis) { row_label = label; glide_list(idx, n, y0, rowh, vis, row_simple); }

static const char *home_label(int i) {
    switch (i) {
    case 0: return T("Controlla tutti i port", "Check all ports");
    case 1: return T("Un port non va", "A port does not work");
    case 2: return T("Schermo dei giochi libretro", "Libretro games screen");
    case 3: return T("Correzioni installate", "Installed fixes");
    case 4: return T("Librerie installate", "Installed libraries");
    case 5: return T("Segnala un port", "Report a port");
    default: return T("Informazioni", "About");
    }
}
static const char *port_label(int i) { return ports[i]; }
static const char *sym_lab(int i) { return sym_label(i); }

static void go_results(const char *args) {
    busy(T("Controllo in corso...", "Checking..."));
    load_findings(args); sel[S_RESULTS] = top[S_RESULTS] = 0; screen = S_RESULTS;
}

/* ---------- correzioni installate (come gli aggiornamenti di Windows): elenco e rimozione di una qualsiasi ---------- */
typedef struct { char id[40], when[24], title[200], detail[320], blocked[40]; } Applied;
static Applied applied[64]; static int napplied, cur_applied;
static void load_applied(void) {
    zy_list_gen++; napplied = 0;
    FILE *p = engine("history --tsv"); if (!p) return;
    char l[900];
    while (fgets(l, sizeof l, p) && napplied < 64) {
        l[strcspn(l, "\r\n")] = 0;
        char *fld[5] = {0}; int k = 0; char *s = l;
        while (k < 5) { fld[k++] = s; char *t = strchr(s, '\t'); if (!t || k == 5) break; *t = 0; s = t + 1; }
        if (k < 4) continue;
        Applied *a = &applied[napplied++];
        snprintf(a->id, sizeof a->id, "%s", fld[0]); snprintf(a->when, sizeof a->when, "%s", fld[1]); snprintf(a->title, sizeof a->title, "%s", fld[2]);
        snprintf(a->detail, sizeof a->detail, "%s", fld[3]); snprintf(a->blocked, sizeof a->blocked, "%s", k > 4 ? fld[4] : "");
    }
    pclose(p);
}
typedef struct { char name[80], size[24], users[300]; int mine; } Lib;
static Lib libl[64]; static int nlibs, cur_lib;
static void load_libs(void) {
    zy_list_gen++; nlibs = 0;
    FILE *p = engine("libs --tsv"); if (!p) return;
    char l[600];
    while (fgets(l, sizeof l, p) && nlibs < 64) {
        l[strcspn(l, "\r\n")] = 0;
        char *fld[4] = {0}; int k = 0; char *q = l;
        while (k < 4) { fld[k++] = q; char *t = strchr(q, '\t'); if (!t || k == 4) break; *t = 0; q = t + 1; }
        if (k < 4) continue;
        Lib *b = &libl[nlibs++];
        snprintf(b->name, sizeof b->name, "%s", fld[0]); snprintf(b->size, sizeof b->size, "%s", fld[1]);
        snprintf(b->users, sizeof b->users, "%s", fld[2]); b->mine = fld[3][0] == '1';
    }
    pclose(p);
}
static void row_lib(int k, int y, int near, int pass) {
    if (pass == 0) { rrect(24, y, BW - 48, cur_rowh - 6, 12, C_CARD); return; }
    text_fit(f_small, libl[k].name, 44, y + 14, BW - 190, near ? C_ACCTXT : C_TEXT);
    text(f_small, libl[k].size, BW - 40, y + 14, near ? C_ACCTXT : C_DIM, 2);
}
static void draw_libs(void) {
    begin_frame();
    char sub[120]; snprintf(sub, sizeof sub, nlibs ? T("%d installate: A per rimuoverne una", "%d installed: A to remove one") : T("Nessuna", "None"), nlibs);
    header(T("Librerie installate", "Installed libraries"), sub);
    if (!nlibs) {
        wrap(f_row, T("Nessuna libreria installata. Le librerie servono ai port per partire: quando ne manca una, FixMaster la propone dalla lista dei problemi.", "No libraries installed. Ports need them to start: when one is missing FixMaster offers it in the problem list."), BW - 100, 50, 170, 5, C_TEXT);
        footer(T("B  Indietro", "B  Back")); return;
    }
    int vis = 4, rowh = 52, y0 = 90;
    glide_list(S_LIBS, nlibs, y0, rowh, vis, row_lib);
    Lib *b = &libl[sel[S_LIBS]]; char d[460];
    snprintf(d, sizeof d, *b->users ? T("Usata da: %s.", "Used by: %s.") : T("Nessun port installato la usa.", "No installed port uses it."), b->users);
    rrect(24, 90 + vis * rowh + 4, BW - 48, 110, 12, C_CARD);
    wrap(f_small, d, BW - 90, 40, 90 + vis * rowh + 14, 4, C_TEXT);
    text(f_small, b->mine ? T("Scaricata con FixMaster", "Downloaded with FixMaster") : T("Gia' presente (PortMaster)", "Already there (PortMaster)"), 44, 90 + vis * rowh + 90, C_DIM, 0);
    footer(T("A  Rimuovi    B  Indietro", "A  Remove    B  Back"));
}
static void row_applied(int k, int y, int near, int pass) {
    if (pass == 0) { rrect(24, y, BW - 48, cur_rowh - 6, 12, C_CARD); return; }
    text_fit(f_small, applied[k].title, 44, y + 14, BW - 190, near ? C_ACCTXT : C_TEXT);
    text(f_small, applied[k].when, BW - 40, y + 14, near ? C_ACCTXT : C_DIM, 2);
}
static void draw_fixes(void) {
    begin_frame();
    char sub[120]; snprintf(sub, sizeof sub, napplied ? T("%d installate: A per rimuoverne una", "%d installed: A to remove one") : T("Nessuna", "None"), napplied);
    header(T("Correzioni installate", "Installed fixes"), sub);
    if (!napplied) {
        wrap(f_row, T("Nessuna correzione installata. Quando ne applichi una dall'elenco dei problemi compare qui, e da qui puoi toglierla.", "No fixes installed. When you apply one from the problem list it shows up here, and you can remove it from here."), BW - 100, 50, 170, 5, C_TEXT);
        footer(T("B  Indietro", "B  Back")); return;
    }
    int vis = 4, rowh = 52, y0 = 90;
    glide_list(S_FIXES, napplied, y0, rowh, vis, row_applied);
    Applied *a = &applied[sel[S_FIXES]];
    rrect(24, 90 + vis * rowh + 4, BW - 48, 110, 12, C_CARD);
    wrap_scroll(f_small, *a->blocked ? T("Prima va rimossa la correzione successiva sullo stesso file.", "The later fix on the same file has to be removed first.") : a->detail, BW - 90, 40, 90 + vis * rowh + 14, 4 * TTF_FontLineSkip(f_small), C_TEXT, sel[S_FIXES] + 5000 * napplied);
    footer(T("A  Rimuovi    B  Indietro", "A  Remove    B  Back"));
}

static void row_result(int k, int y, int near, int pass) {
    Finding *f = &fnd[k];
    if (pass == 0) { rrect(24, y, BW - 48, cur_rowh - 6, 12, C_CARD); return; }
    SDL_Color sc = !strcmp(f->sev, "error") ? C_ERR : !strcmp(f->sev, "warn") ? C_WARN : C_OK;
    rrect(34, y + 14, 14, 14, 7, sc);
    char t[640]; snprintf(t, sizeof t, "%s%s%s", strcmp(f->port, "*") ? f->port : "", strcmp(f->port, "*") ? ": " : "", f->text);
    text_fit(f_small, t, 60, y + 10, BW - 130 - (*f->fix ? 110 : 0), near ? C_ACCTXT : C_TEXT);
    if (*f->fix) text(f_small, T("Correggibile", "Fixable"), BW - 36, y + 10, near ? C_ACCTXT : C_ACC, 2);
}
static void draw_results(void) {
    begin_frame();
    int bad = 0; for (int i = 0; i < nf; i++) if (strcmp(fnd[i].sev, "info")) bad++;
    char sub[120]; snprintf(sub, sizeof sub, bad ? T("%d cose da guardare", "%d things to look at") : T("Nessun problema noto", "No known problems"), bad);
    header(T("Risultato", "Result"), sub);
    if (nf == 0) { text(f_row, T("Tutto a posto (per quello che so controllare).", "All clear (as far as I can check)."), BW / 2, 200, C_TEXT, 1); footer(T("B  Indietro", "B  Back")); return; }
    int vis = 4, rowh = 52, y0 = 90;
    glide_list(S_RESULTS, nf, y0, rowh, vis, row_result);
    /* dettaglio della riga scelta */
    Finding *f = &fnd[sel[S_RESULTS]];
    rrect(24, 90 + vis * rowh + 4, BW - 48, 110, 12, C_CARD);
    wrap_scroll(f_small, f->text, BW - 90, 40, 90 + vis * rowh + 14, 4 * TTF_FontLineSkip(f_small), C_TEXT, sel[S_RESULTS] + 1000 * nf);
    footer(*f->fix ? T("A  Correggi    B  Indietro", "A  Fix    B  Back") : T("B  Indietro", "B  Back"));
}

static void draw(void) {
    zy_frame_begin(screen);
    begin_frame();
    if (screen == S_HOME) {
        header("FixMaster", T("Controlla e ripara i port di PortMaster", "Check and repair PortMaster ports"));
        draw_rows(S_HOME, 7, home_label, 92, 54, 6); footer(T("A  Scegli    B  Esci", "A  Select    B  Quit"));
    } else if (screen == S_PORTS) {
        header(T("Quale port?", "Which port?"), NULL);
        if (!nports) text(f_row, T("Nessun port trovato.", "No ports found."), BW / 2, 200, C_TEXT, 1);
        else draw_rows(S_PORTS, nports, port_label, 90, 56, 6);
        footer(T("A  Scegli    B  Indietro", "A  Select    B  Back"));
    } else if (screen == S_SYMPTOM) {
        header(T("Cosa succede?", "What happens?"), cur_port >= 0 ? ports[cur_port] : NULL);
        draw_rows(S_SYMPTOM, NSYM, sym_lab, 90, 56, 6); footer(T("A  Scegli    B  Indietro", "A  Select    B  Back"));
    } else if (screen == S_RESULTS) draw_results();
    else if (screen == S_ABOUT) draw_about();
    else if (screen == S_FIXES) draw_fixes();
    else if (screen == S_LIBS) draw_libs();
    else if (screen == S_LIBDEL) {
        header(T("Rimuovere la libreria?", "Remove the library?"), NULL); rrect(24, 90, BW - 48, 280, 14, C_CARD);
        Lib *b = &libl[cur_lib];
        int n = wrap(f_row, b->name, BW - 90, 44, 110, 2, C_TEXT);
        int y2 = 120 + n * TTF_FontLineSkip(f_row);
        char d[460]; snprintf(d, sizeof d, *b->users ? T("La usano: %s. Questi port non partiranno finche' non la scarichi di nuovo (FixMaster te la propone).", "Used by: %s. These ports will not start until you download it again (FixMaster offers it).") : T("Nessun port installato la usa. Si puo' scaricare di nuovo quando serve.", "No installed port uses it. You can download it again when needed."), b->users);
        wrap(f_small, d, BW - 90, 44, y2, 6, C_TEXT);
        footer(T("A  Rimuovi    B  Annulla", "A  Remove    B  Cancel"));
    }
    else if (screen == S_REMOVE) {
        header(T("Rimuovere?", "Remove it?"), NULL); rrect(24, 90, BW - 48, 280, 14, C_CARD);
        Applied *a = &applied[cur_applied];
        int n = wrap(f_row, a->title, BW - 90, 44, 110, 3, C_TEXT);
        int y2 = 120 + n * TTF_FontLineSkip(f_row);
        int m = wrap(f_small, a->detail, BW - 90, 44, y2, 4, C_TEXT);
        int lib = !strncmp(a->detail, "Cancella", 8) || !strncmp(a->detail, "Deletes", 7);
        wrap(f_small, lib ? T("Il file viene cancellato. I port che usano questa libreria non partiranno finche' non la riscarichi. Non viene toccato altro.", "The file is deleted. Ports that use this library will not start until you download it again. Nothing else is touched.")
                          : T("Si rimette la situazione di prima. Non viene toccato altro.", "Things go back to how they were. Nothing else is touched."), BW - 90, 44, y2 + (m + 1) * TTF_FontLineSkip(f_small), 6, C_DIM);
        footer(T("A  Rimuovi    B  Annulla", "A  Remove    B  Cancel"));
    }
    else if (screen == S_DISPLAY) {
        header(T("Schermo dei giochi libretro", "Libretro games screen"), T("Come si vedono i giochi che girano con diatom", "How games run through diatom are shown"));
        draw_rows(S_DISPLAY, 3, disp_label, 100, 62, 3);
        wrap(f_small, T("Il 2048 e altri giochi hanno un'immagine con proporzioni diverse dallo schermo: con le bande nere restano giuste, il bordo sfocato riempie le bande, tutto schermo stira l'immagine.",
                         "Some games have a different aspect from the screen: black bars keep it right, the blurred border fills the bars, full screen stretches the image."), BW - 60, 30, 300, 4, C_DIM);
        footer(T("A  Scegli    B  Indietro", "A  Select    B  Back"));
    }
    else if (screen == S_QR) {
        int k = qr_scale(qr_full), dim = qr_cells * k; qr_dim = dim;
        if (qr_full) {   /* tutto lo schermo bianco col QR al centro: il piu' grosso possibile */
            SDL_SetRenderDrawColor(ren, 255, 255, 255, 255); SDL_RenderClear(ren);
            if (qr_tex) { SDL_Rect d = {(BW - dim) / 2, (BH - dim) / 2, dim, dim}; SDL_RenderCopy(ren, qr_tex, NULL, &d); }
        } else {
            header(T("Segnala il problema", "Report the problem"), NULL);
            text(f_small, T("Inquadra il QR con il telefono", "Scan the QR code with your phone"), BW / 2, 58, C_DIM, 1);
            if (qr_tex) { SDL_Rect d = {(BW - dim) / 2, 84, dim, dim}; SDL_RenderCopy(ren, qr_tex, NULL, &d); }
            wrap(f_small, T("GitHub si apre gia' compilato: accedi e invia. Se puoi, incolla le ultime righe di log.txt del port.",
                            "GitHub opens already filled in: log in and send. If you can, paste the last lines of the port's log.txt."),
                 BW - 90, 40, 84 + dim + 8, 2, C_TEXT);
            footer(T("Y  Schermo intero    A / B  Chiudi", "Y  Full screen    A / B  Close"));
        }
    }
    else if (screen == S_MSG) {
        header(msg_title, NULL); rrect(24, 90, BW - 48, 280, 14, C_CARD);
        wrap(f_row, msg_body, BW - 90, 44, 110, 8, C_TEXT); footer(T("A / B  Chiudi", "A / B  Close"));
    } else if (screen == S_CONFIRM) {
        header(T("Correggere?", "Fix it?"), NULL); rrect(24, 90, BW - 48, 280, 14, C_CARD);
        Finding *f = &fnd[pending_fix];
        int n = wrap(f_row, f->fixlabel, BW - 90, 44, 110, 3, C_TEXT);
        int y2 = 120 + n * TTF_FontLineSkip(f_row);
        int m = wrap(f_small, f->text, BW - 90, 44, y2, 4, C_TEXT);
        int dl = !strncmp(f->fix, "rt_download", 11), junk = !strcmp(f->fix, "junk_move"), lib = !strcmp(f->fix, "lib_download") || !strcmp(f->fix, "allegro_sdl2") || !strcmp(f->fix, "wayland_egl_stub");
        wrap(f_small, junk ? T("Sono avanzi del Mac (file ._, .DS_Store): non servono a nessuno. Vengono cancellati, senza backup e senza bisogno di ripristinarli.", "These are Mac leftovers (._ files, .DS_Store): nobody needs them. They are deleted, with no backup and nothing to restore.")
                : lib ? T("Il file arriva dal repository GitHub di FixMaster ed e' verificato con SHA-256. Resta in una cartella comune (fixmaster/libs) che usano tutti i port; non sostituisce mai una libreria del sistema.",
                             "The file comes from FixMaster's GitHub repository and is SHA-256-checked. It stays in a shared folder (fixmaster/libs) used by all ports; it never replaces a system library.")
                : dl ? T("Il file arriva da GitHub (lo stesso indirizzo di PortMaster) ed e' verificato con md5. Si puo' togliere da \"Librerie installate\".",
                             "The file comes from GitHub (the same address PortMaster uses) and is md5-checked. You can remove it from \"Installed libraries\".")
                : T("Prima di cambiare qualcosa viene fatto un backup: si puo' annullare da \"Correzioni installate\". Non viene cancellato niente.",
                    "A backup is made before anything changes: you can undo it from \"Installed fixes\". Nothing is deleted."), BW - 90, 44, y2 + (m + 1) * TTF_FontLineSkip(f_small), 5, C_DIM);
        footer(T("A  Correggi    B  Annulla", "A  Fix    B  Cancel"));
    }
}

static void start_check(int sym_idx) {
    if (report_mode) {   /* stessa scelta port+sintomo: esce il QR con la segnalazione pronta per GitHub */
        char a[700], q[200], o[1800];
        shq(q, sizeof q, ports[cur_port]);
        if (sym_idx >= 0 && sym_idx < 5) snprintf(a, sizeof a, "issue-url %s --symptom %s", q, SYM_ARG[sym_idx]);
        else snprintf(a, sizeof a, "issue-url %s", q);
        busy(T("Preparo la segnalazione...", "Preparing the report..."));
        int ok = run_issue_url(a, o, sizeof o) && make_qr(o);
        report_mode = 0;
        if (ok) screen = S_QR;
        else show_msg(T("Non riuscito", "Failed"), T("Non sono riuscito a preparare la segnalazione per questo port.", "I could not prepare the report for this port."), S_HOME);
        return;
    }
    char a[600], q[200];
    if (sym_idx == 4) { go_results("scan --symptom portmaster-crash"); return; }
    shq(q, sizeof q, ports[cur_port]);
    if (sym_idx >= 0 && sym_idx < 5) snprintf(a, sizeof a, "port %s --symptom %s", q, SYM_ARG[sym_idx]); else snprintf(a, sizeof a, "port %s", q);
    go_results(a);
}

static void key(SDL_Keycode k) {
    int a = k == SDLK_RETURN, b = k == SDLK_ESCAPE;
    switch (screen) {
    case S_HOME:
        if (b) { quit = 1; break; }
        list_nav(S_HOME, 7, k);
        if (a) {
            if (sel[S_HOME] == 0) go_results("scan");
            else if (sel[S_HOME] == 1) { report_mode = 0; busy(T("Cerco i port...", "Looking for ports...")); load_ports(); sel[S_PORTS] = top[S_PORTS] = 0; screen = S_PORTS; }
            else if (sel[S_HOME] == 2) { sel[S_DISPLAY] = disp_mode; screen = S_DISPLAY; }
            else if (sel[S_HOME] == 3) { busy(T("Leggo le correzioni...", "Reading fixes...")); load_applied(); sel[S_FIXES] = top[S_FIXES] = 0; screen = S_FIXES; }
            else if (sel[S_HOME] == 4) { busy(T("Leggo le librerie...", "Reading libraries...")); load_libs(); sel[S_LIBS] = top[S_LIBS] = 0; screen = S_LIBS; }
            else if (sel[S_HOME] == 5) { report_mode = 1; busy(T("Cerco i port...", "Looking for ports...")); load_ports(); sel[S_PORTS] = top[S_PORTS] = 0; screen = S_PORTS; }
            else screen = S_ABOUT;
        }
        break;
    case S_PORTS:
        if (b) { report_mode = 0; screen = S_HOME; break; }
        list_nav(S_PORTS, nports, k);
        if (a && nports) { cur_port = sel[S_PORTS]; sel[S_SYMPTOM] = top[S_SYMPTOM] = 0; screen = S_SYMPTOM; }
        break;
    case S_SYMPTOM:
        if (b) { screen = S_PORTS; break; }
        list_nav(S_SYMPTOM, NSYM, k);
        if (a) { cur_sym = sel[S_SYMPTOM]; start_check(cur_sym == 5 ? -1 : cur_sym); }
        break;
    case S_RESULTS:
        if (b) { screen = S_HOME; break; }
        list_nav(S_RESULTS, nf, k);
        { int v = 4; if (nf) { if (sel[S_RESULTS] < top[S_RESULTS]) top[S_RESULTS] = sel[S_RESULTS]; if (sel[S_RESULTS] >= top[S_RESULTS] + v) top[S_RESULTS] = sel[S_RESULTS] - v + 1; } }
        if (a && nf && *fnd[sel[S_RESULTS]].fix) { pending_fix = sel[S_RESULTS]; screen = S_CONFIRM; }
        break;
    case S_CONFIRM:
        if (b) { screen = S_RESULTS; break; }
        if (a) {
            Finding *f = &fnd[pending_fix]; char args[500], q[200], o[300];
            if (*f->arg) { shq(q, sizeof q, f->arg); snprintf(args, sizeof args, "fix %s %s", f->fix, q); } else snprintf(args, sizeof args, "fix %s", f->fix);
            busy(T("Correggo...", "Fixing..."));
            int ok = (!strncmp(f->fix, "rt_download", 11) || !strcmp(f->fix, "lib_download") || !strcmp(f->fix, "allegro_sdl2") || !strcmp(f->fix, "wayland_egl_stub")) ? run_progress(args, o, sizeof o) : run_simple(args, o, sizeof o);
            char again[512]; snprintf(again, sizeof again, "%s", last_query);
            load_findings(again); sel[S_RESULTS] = top[S_RESULTS] = 0;
            show_msg(ok ? T("Fatto", "Done") : T("Non riuscito", "Failed"), ok ? T("Correzione applicata. Se qualcosa non va, \"Correzioni installate\" rimette tutto com'era.", "Fix applied. If anything is wrong, \"Installed fixes\" puts everything back.") : o, S_RESULTS);
        }
        break;
    case S_QR:
        if (k == SDLK_y) qr_full = !qr_full;
        else if (a || b) { if (qr_full) qr_full = 0; else screen = S_HOME; }   /* da intero schermo si torna prima alla vista normale */
        break;
    case S_MSG:
        if (a || b) screen = msg_back;
        break;
    case S_DISPLAY:
        if (b) { screen = S_HOME; break; }
        list_nav(S_DISPLAY, 3, k);
        if (a) { disp_mode = sel[S_DISPLAY]; disp_save();
            show_msg(T("Fatto", "Done"), T("Vale dal prossimo port libretro che avvii (per esempio 2048), non serve riavviare.", "It applies to the next libretro port you start (for example 2048); no restart needed."), S_HOME); }
        break;
    case S_FIXES:
        if (b) { screen = S_HOME; break; }
        list_nav(S_FIXES, napplied, k);
        { int v = 4; if (napplied) { if (sel[S_FIXES] < top[S_FIXES]) top[S_FIXES] = sel[S_FIXES]; if (sel[S_FIXES] >= top[S_FIXES] + v) top[S_FIXES] = sel[S_FIXES] - v + 1; } }
        if (a && napplied) {
            cur_applied = sel[S_FIXES];
            if (*applied[cur_applied].blocked) show_msg(T("Non ancora", "Not yet"), T("Prima va rimossa la correzione successiva che riguarda lo stesso file (e' quella sopra nell'elenco).", "The later fix on the same file has to be removed first (the one above in the list)."), S_FIXES);
            else screen = S_REMOVE;
        }
        break;
    case S_LIBS:
        if (b) { screen = S_HOME; break; }
        list_nav(S_LIBS, nlibs, k);
        { int v = 4; if (nlibs) { if (sel[S_LIBS] < top[S_LIBS]) top[S_LIBS] = sel[S_LIBS]; if (sel[S_LIBS] >= top[S_LIBS] + v) top[S_LIBS] = sel[S_LIBS] - v + 1; } }
        if (a && nlibs) { cur_lib = sel[S_LIBS]; screen = S_LIBDEL; }
        break;
    case S_LIBDEL:
        if (b) { screen = S_LIBS; break; }
        if (a) {
            char args[160], q[100], o[400]; shq(q, sizeof q, libl[cur_lib].name); snprintf(args, sizeof args, "libremove %s", q);
            busy(T("Rimuovo...", "Removing..."));
            int ok = run_simple(args, o, sizeof o);
            const char *why = strstr(o, ": "); why = why ? why + 2 : o;
            load_libs(); if (sel[S_LIBS] >= nlibs) sel[S_LIBS] = nlibs ? nlibs - 1 : 0; top[S_LIBS] = 0;
            show_msg(ok ? T("Fatto", "Done") : T("Non riuscito", "Failed"), ok ? T("Libreria rimossa.", "Library removed.") : why, S_LIBS);
        }
        break;
    case S_REMOVE:
        if (b) { screen = S_FIXES; break; }
        if (a) {
            char args[120], q[80], o[400]; shq(q, sizeof q, applied[cur_applied].id); snprintf(args, sizeof args, "undo %s", q);
            busy(T("Rimuovo...", "Removing..."));
            int ok = run_simple(args, o, sizeof o);
            const char *why = strstr(o, ": "); why = why ? why + 2 : o;
            load_applied(); if (sel[S_FIXES] >= napplied) sel[S_FIXES] = napplied ? napplied - 1 : 0; top[S_FIXES] = 0;
            show_msg(ok ? T("Fatto", "Done") : T("Non riuscito", "Failed"), ok ? T("Correzione rimossa: e' tornato tutto com'era.", "Fix removed: everything is back as it was.") : why, S_FIXES);
        }
        break;
    case S_ABOUT:
        if (a || b) screen = S_HOME;
        else if (k == SDLK_y) { icon_mode = (icon_mode + 1) % 3; icon_apply(); }
        else if (k == SDLK_x) lang_cycle();
        break;
    }
}

/* ---------- avvio ---------- */
static int open_fonts(void) {
    char p[PATH_MAX + 32];
    const char *fe = getenv("FIXMASTER_FONTS");
    const char *dirs[] = {fe && *fe ? fe : NULL, appdir, "/mnt/SDCARD/ZyperOS", ".", NULL};
    for (int i = 0; dirs[i] || i < 4; i++) {
        if (!dirs[i]) continue;
        snprintf(p, sizeof p, "%s/title.ttf", dirs[i]); f_title = TTF_OpenFont(p, 38);
        snprintf(p, sizeof p, "%s/menu.ttf", dirs[i]); f_row = TTF_OpenFont(p, 28); f_small = TTF_OpenFont(p, 20);
        if (f_title && f_row && f_small) return 1;
    }
    const char *fb[] = {getenv("FIXMASTER_FONT"), "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", NULL};
    for (int i = 0; fb[i] || i < 2; i++) {
        if (!fb[i] || !*fb[i]) continue;
        f_title = TTF_OpenFont(fb[i], 34); f_row = TTF_OpenFont(fb[i], 24); f_small = TTF_OpenFont(fb[i], 17);
        if (f_title && f_row && f_small) return 1;
    }
    return 0;
}
static void save_shot(const char *path) {
    int w, h; SDL_RenderSetViewport(ren, NULL); SDL_GetRendererOutputSize(ren, &w, &h);
    SDL_Surface *s = SDL_CreateRGBSurfaceWithFormat(0, w, h, 32, SDL_PIXELFORMAT_ARGB8888);
    if (s && SDL_RenderReadPixels(ren, NULL, SDL_PIXELFORMAT_ARGB8888, s->pixels, s->pitch) == 0) SDL_SaveBMP(s, path);
    if (s) SDL_FreeSurface(s);
}

int main(int argc, char **argv) {
    if (argc > 1) snprintf(appdir, sizeof appdir, "%s", argv[1]);
    const char *shot = getenv("FIXMASTER_SHOT"), *keys = getenv("FIXMASTER_KEYS");
    lang_init(); theme_init(); icon_load(); disp_load();
    int nowin = getenv("FIXMASTER_NOWIN") != NULL;   /* prova di velocita' senza schermo: renderer software su una superficie in memoria */
    if (SDL_Init(nowin ? SDL_INIT_EVENTS | SDL_INIT_TIMER : SDL_INIT_VIDEO) != 0) { fprintf(stderr, "SDL: %s\n", SDL_GetError()); return 3; }
    if (!nowin) pad_init();
    TTF_Init(); IMG_Init(IMG_INIT_PNG);
    int sw = BW, sh = BH; zy_panel_size(&sw, &sh);
    if (!shot) { SDL_DisplayMode dm; if (!zy_panel_size(&sw, &sh) && SDL_GetDesktopDisplayMode(0, &dm) == 0) { sw = dm.w; sh = dm.h; } }
    if (nowin) { SDL_Surface *sf = SDL_CreateRGBSurfaceWithFormat(0, sw, sh, 32, SDL_PIXELFORMAT_ARGB8888); ren = SDL_CreateSoftwareRenderer(sf); goto have_ren; }
    win = SDL_CreateWindow("FixMaster", SDL_WINDOWPOS_UNDEFINED, SDL_WINDOWPOS_UNDEFINED, shot ? sw : BW, shot ? sh : BH, shot ? 0 : SDL_WINDOW_FULLSCREEN_DESKTOP);
    if (!win) { fprintf(stderr, "window: %s\n", SDL_GetError()); return 3; }
    ren = SDL_CreateRenderer(win, -1, shot ? SDL_RENDERER_SOFTWARE : SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
    if (!ren) ren = SDL_CreateRenderer(win, -1, SDL_RENDERER_SOFTWARE);
    have_ren:
    zy_draw_init(ren);
    if (!ren) { fprintf(stderr, "renderer: %s\n", SDL_GetError()); return 3; }
    zy_canvas_init(&cv, ren, BW, BH);
    if (!open_fonts()) { fprintf(stderr, "font non trovato (FIXMASTER_FONTS o FIXMASTER_FONT)\n"); return 3; }
    SDL_ShowCursor(SDL_DISABLE);
    SDL_Event e;
    if (keys) {   /* prova: tasti scritti a mano, poi screenshot */
        for (const char *k = keys; *k; k++) {
            SDL_Keycode c = 0; switch (*k) { case 'u': c = SDLK_UP; break; case 'd': c = SDLK_DOWN; break; case 'a': c = SDLK_RETURN; break; case 'b': c = SDLK_ESCAPE; break; case 'y': c = SDLK_y; break; case 'x': c = SDLK_x; break; }
            if (c) key(c);
        }
        if (getenv("FIXMASTER_BENCH")) {   /* prova di velocita': preme Giu' e misura i fotogrammi dell'animazione (tempo e posizione della placca) */
            draw(); SDL_RenderPresent(ren); key(SDLK_DOWN);
            Uint32 t0 = SDL_GetTicks(), last = t0; int n = 0;
            while (SDL_GetTicks() - t0 < 400) {
                draw(); SDL_RenderPresent(ren); Uint32 now = SDL_GetTicks(); n++;
                if (n <= 12) fprintf(stderr, "frame %d: t=%u ms, durata %u ms, placca=%.1f\n", n, now - t0, now - last, zl[S_HOME].sel.cur);
                last = now;
            }
            fprintf(stderr, "totale: %d fotogrammi in 400 ms (%.1f ms ciascuno)\n", n, 400.0 / n); return 0;
        }
        draw(); if (shot) save_shot(shot); return 0;
    }
    /* registro delle prestazioni, solo se esiste il file perf-on accanto all'app: renderer in uso, durata di disegno e di Present per fotogramma */
    FILE *perf = NULL; char pp[PATH_MAX + 20]; snprintf(pp, sizeof pp, "%s/perf-on", appdir);
    if (access(pp, F_OK) == 0) {
        snprintf(pp, sizeof pp, "%s/perf.log", appdir); perf = fopen(pp, "w");
        if (perf) { SDL_RendererInfo ri; SDL_GetRendererInfo(ren, &ri); const char *vd = SDL_GetCurrentVideoDriver();
            fprintf(perf, "video=%s renderer=%s flags=0x%x accelerated=%d vsync=%d\n", vd ? vd : "?", ri.name, ri.flags, !!(ri.flags & SDL_RENDERER_ACCELERATED), !!(ri.flags & SDL_RENDERER_PRESENTVSYNC)); fflush(perf); }
    }
    int pframes = 0; Uint32 pkey = 0;
    while (!quit) {
        Uint32 t0 = SDL_GetTicks(); draw(); Uint32 t1 = SDL_GetTicks(); SDL_RenderPresent(ren); Uint32 t2 = SDL_GetTicks();
        if (zy_job_poll()) icon_tex_mode = -1;   /* l'icona e' stata rifatta in background: ricarica l'anteprima */
        if (perf && pframes < 600 && (pkey || t2 - t0 > 20)) { fprintf(perf, "t=%u screen=%d moving=%d draw=%ums present=%ums dopo_tasto=%ums\n", t2, screen, zy_anim_moving, t1 - t0, t2 - t1, pkey ? t2 - pkey : 0); fflush(perf); pframes++; if (!zy_anim_moving) pkey = 0; }
        if (!zy_loop_wait(&e)) continue;
        do {
            if (e.type == SDL_QUIT) quit = 1;
            else if (e.type == SDL_KEYDOWN) {
                SDL_Keycode kc = e.key.keysym.sym;
                /* A, B, Y si leggono una volta per pressione: il kit ripete ogni tasto tenuto oltre 400 ms, e una ripetizione di A
                   arrivata nella schermata appena aperta la farebbe agire da sola */
                if (e.key.repeat && (kc == SDLK_RETURN || kc == SDLK_ESCAPE || kc == SDLK_y)) continue;
                pkey = SDL_GetTicks();
                if (kc == SDLK_UP || kc == SDLK_DOWN || kc == SDLK_PAGEUP || kc == SDLK_PAGEDOWN) zy_nav_key();   /* tasto tenuto: scorsa piu' corta */
                key(kc);
                if (flush_keys) { flush_keys = 0; SDL_PumpEvents(); SDL_FlushEvents(SDL_KEYDOWN, SDL_KEYUP); }
            }
        } while (!quit && SDL_PollEvent(&e));
    }
    TTF_Quit(); SDL_Quit();
    return 0;
}
