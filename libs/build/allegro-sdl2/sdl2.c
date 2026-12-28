/*
 *  SDL2 platform driver for Allegro 4.4.3.1 (Unix): window, keyboard and mouse through SDL2.
 *
 *  Written for FixMaster, to run Allegro 4 games on handhelds that have SDL2 but no X11 server
 *  (and no tty, so no fbcon). Same licence as Allegro (giftware / zlib-style, see readme.txt).
 *
 *  Design: SDL lives entirely in its own thread (window, renderer, texture, event pump). The game
 *  draws into a plain memory bitmap; the SDL thread uploads it ~60 times a second. Events travel
 *  to Allegro through a queue that is drained by Allegro's own background thread, exactly where
 *  the X11 driver delivers its events.
 */
#define SDL_MAIN_HANDLED
#include <SDL.h>
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <signal.h>
#include <unistd.h>

#include "allegro.h"
#include "allegro/internal/aintern.h"
#include "allegro/platform/aintunix.h"

/* ---------------------------------------------------------------- state */

enum { EV_KEYDOWN, EV_KEYUP, EV_MOUSE, EV_QUIT };
typedef struct { int type, a, b, c, d; } Ev;
#define QN 512
static Ev q[QN];
static int qh = 0, qt = 0;
static SDL_mutex *qmtx = NULL;

static struct {
   SDL_Thread *thread;
   volatile int run, ready, failed;
   SDL_Window *win;
   SDL_Renderer *ren;
   SDL_Texture *tex;
   unsigned char *buf;
   Uint32 *conv;                 /* 8 bpp -> XRGB8888 */
   int w, h, depth, bpp, pitch;
   Uint32 fmt;
   unsigned char pal[256][3];
   volatile unsigned frame;
   char title[128];
} S;

static void (*close_cb)(void) = NULL;
static int mouse_buttons = 0, mouse_minx = 0, mouse_miny = 0, mouse_maxx = 639, mouse_maxy = 479;

static void qpush(int type, int a, int b, int c, int d)
{
   int n;
   if (!qmtx) return;
   SDL_LockMutex(qmtx);
   n = (qt + 1) % QN;
   if (n != qh) { q[qt].type = type; q[qt].a = a; q[qt].b = b; q[qt].c = c; q[qt].d = d; qt = n; }
   SDL_UnlockMutex(qmtx);
}

static int qpop(Ev *e)
{
   int ok = 0;
   if (!qmtx) return 0;
   SDL_LockMutex(qmtx);
   if (qh != qt) { *e = q[qh]; qh = (qh + 1) % QN; ok = 1; }
   SDL_UnlockMutex(qmtx);
   return ok;
}

/* ------------------------------------------------------------ keyboard */

static int al_scancode(SDL_Scancode sc)
{
   if (sc >= SDL_SCANCODE_A && sc <= SDL_SCANCODE_Z) return KEY_A + (sc - SDL_SCANCODE_A);
   if (sc >= SDL_SCANCODE_1 && sc <= SDL_SCANCODE_9) return KEY_1 + (sc - SDL_SCANCODE_1);
   if (sc >= SDL_SCANCODE_F1 && sc <= SDL_SCANCODE_F12) return KEY_F1 + (sc - SDL_SCANCODE_F1);
   if (sc >= SDL_SCANCODE_KP_1 && sc <= SDL_SCANCODE_KP_9) return KEY_1_PAD + (sc - SDL_SCANCODE_KP_1);
   switch (sc) {
      case SDL_SCANCODE_0: return KEY_0;
      case SDL_SCANCODE_KP_0: return KEY_0_PAD;
      case SDL_SCANCODE_ESCAPE: return KEY_ESC;
      case SDL_SCANCODE_GRAVE: return KEY_TILDE;
      case SDL_SCANCODE_MINUS: return KEY_MINUS;
      case SDL_SCANCODE_EQUALS: return KEY_EQUALS;
      case SDL_SCANCODE_BACKSPACE: return KEY_BACKSPACE;
      case SDL_SCANCODE_TAB: return KEY_TAB;
      case SDL_SCANCODE_LEFTBRACKET: return KEY_OPENBRACE;
      case SDL_SCANCODE_RIGHTBRACKET: return KEY_CLOSEBRACE;
      case SDL_SCANCODE_RETURN: return KEY_ENTER;
      case SDL_SCANCODE_SEMICOLON: return KEY_COLON;
      case SDL_SCANCODE_APOSTROPHE: return KEY_QUOTE;
      case SDL_SCANCODE_BACKSLASH: return KEY_BACKSLASH;
      case SDL_SCANCODE_NONUSBACKSLASH: return KEY_BACKSLASH2;
      case SDL_SCANCODE_COMMA: return KEY_COMMA;
      case SDL_SCANCODE_PERIOD: return KEY_STOP;
      case SDL_SCANCODE_SLASH: return KEY_SLASH;
      case SDL_SCANCODE_SPACE: return KEY_SPACE;
      case SDL_SCANCODE_INSERT: return KEY_INSERT;
      case SDL_SCANCODE_DELETE: return KEY_DEL;
      case SDL_SCANCODE_HOME: return KEY_HOME;
      case SDL_SCANCODE_END: return KEY_END;
      case SDL_SCANCODE_PAGEUP: return KEY_PGUP;
      case SDL_SCANCODE_PAGEDOWN: return KEY_PGDN;
      case SDL_SCANCODE_LEFT: return KEY_LEFT;
      case SDL_SCANCODE_RIGHT: return KEY_RIGHT;
      case SDL_SCANCODE_UP: return KEY_UP;
      case SDL_SCANCODE_DOWN: return KEY_DOWN;
      case SDL_SCANCODE_KP_DIVIDE: return KEY_SLASH_PAD;
      case SDL_SCANCODE_KP_MULTIPLY: return KEY_ASTERISK;
      case SDL_SCANCODE_KP_MINUS: return KEY_MINUS_PAD;
      case SDL_SCANCODE_KP_PLUS: return KEY_PLUS_PAD;
      case SDL_SCANCODE_KP_PERIOD: return KEY_DEL_PAD;
      case SDL_SCANCODE_KP_ENTER: return KEY_ENTER_PAD;
      case SDL_SCANCODE_PRINTSCREEN: return KEY_PRTSCR;
      case SDL_SCANCODE_PAUSE: return KEY_PAUSE;
      case SDL_SCANCODE_LSHIFT: return KEY_LSHIFT;
      case SDL_SCANCODE_RSHIFT: return KEY_RSHIFT;
      case SDL_SCANCODE_LCTRL: return KEY_LCONTROL;
      case SDL_SCANCODE_RCTRL: return KEY_RCONTROL;
      case SDL_SCANCODE_LALT: return KEY_ALT;
      case SDL_SCANCODE_RALT: return KEY_ALTGR;
      case SDL_SCANCODE_LGUI: return KEY_LWIN;
      case SDL_SCANCODE_RGUI: return KEY_RWIN;
      case SDL_SCANCODE_APPLICATION: return KEY_MENU;
      case SDL_SCANCODE_SCROLLLOCK: return KEY_SCRLOCK;
      case SDL_SCANCODE_NUMLOCKCLEAR: return KEY_NUMLOCK;
      case SDL_SCANCODE_CAPSLOCK: return KEY_CAPSLOCK;
      default: return 0;
   }
}

static int al_shifts(int mod)
{
   int f = 0;
   if (mod & KMOD_SHIFT) f |= KB_SHIFT_FLAG;
   if (mod & KMOD_CTRL) f |= KB_CTRL_FLAG;
   if (mod & KMOD_ALT) f |= KB_ALT_FLAG;
   if (mod & KMOD_CAPS) f |= KB_CAPSLOCK_FLAG;
   if (mod & KMOD_NUM) f |= KB_NUMLOCK_FLAG;
   return f;
}

/* ASCII value of a key press (US layout), 0 for keys that give no character. */
static int al_ascii(SDL_Keycode k, int mod)
{
   int shift = (mod & KMOD_SHIFT) != 0, caps = (mod & KMOD_CAPS) != 0;
   if (k >= 'a' && k <= 'z') return (shift ^ caps) ? k - 32 : k;
   if (k == SDLK_RETURN || k == SDLK_KP_ENTER) return 13;
   if (k == SDLK_BACKSPACE) return 8;
   if (k == SDLK_TAB) return 9;
   if (k == SDLK_ESCAPE) return 27;
   if (k == SDLK_SPACE) return 32;
   if (k >= 32 && k < 127) {
      if (!shift) return k;
      switch (k) {
         case '1': return '!'; case '2': return '@'; case '3': return '#'; case '4': return '$';
         case '5': return '%'; case '6': return '^'; case '7': return '&'; case '8': return '*';
         case '9': return '('; case '0': return ')'; case '-': return '_'; case '=': return '+';
         case '[': return '{'; case ']': return '}'; case '\\': return '|'; case ';': return ':';
         case '\'': return '"'; case ',': return '<'; case '.': return '>'; case '/': return '?';
         case '`': return '~';
      }
      return k;
   }
   return 0;
}

static int sdl2_key_init(void) { return 0; }
static void sdl2_key_exit(void) { }

static KEYBOARD_DRIVER keyboard_sdl2 =
{
   KEYBOARD_SDL2,
   "SDL2 keyboard", "SDL2 keyboard", "SDL2 keyboard",
   FALSE,
   sdl2_key_init, sdl2_key_exit,
   NULL, NULL, NULL, NULL, NULL, NULL, NULL
};

static _DRIVER_INFO sdl2_keyboard_driver_list[] =
{
   {  KEYBOARD_SDL2, &keyboard_sdl2, TRUE  },
   {  0,             NULL,           0     }
};

/* --------------------------------------------------------------- mouse */

static int sdl2_mouse_init(void) { mouse_minx = mouse_miny = 0; mouse_maxx = (S.w ? S.w : 640) - 1; mouse_maxy = (S.h ? S.h : 480) - 1; return 3; }
static void sdl2_mouse_exit(void) { }
static void sdl2_mouse_position(int x, int y) { _mouse_x = x; _mouse_y = y; }
static void sdl2_mouse_set_range(int x1, int y1, int x2, int y2)
{
   mouse_minx = x1; mouse_miny = y1; mouse_maxx = x2; mouse_maxy = y2;
   _mouse_x = CLAMP(mouse_minx, _mouse_x, mouse_maxx);
   _mouse_y = CLAMP(mouse_miny, _mouse_y, mouse_maxy);
}
static void sdl2_mouse_set_speed(int xs, int ys) { (void)xs; (void)ys; }
static void sdl2_mouse_get_mickeys(int *mx, int *my) { *mx = 0; *my = 0; }

static MOUSE_DRIVER mouse_sdl2 =
{
   MOUSE_SDL2,
   empty_string, empty_string, "SDL2 mouse",
   sdl2_mouse_init, sdl2_mouse_exit,
   NULL, NULL,
   sdl2_mouse_position, sdl2_mouse_set_range, sdl2_mouse_set_speed, sdl2_mouse_get_mickeys,
   NULL, NULL, NULL
};

static _DRIVER_INFO sdl2_mouse_driver_list[] =
{
   {  MOUSE_SDL2, &mouse_sdl2, TRUE  },
   {  0,          NULL,        0     }
};

static _DRIVER_INFO sdl2_timer_driver_list[] =
{
   {  TIMERDRV_UNIX_PTHREADS, &timerdrv_unix_pthreads, TRUE  },
   {  0,                      NULL,                    0     }
};

/* Allegro's background thread: hand the queued SDL events to Allegro. */
static void sdl2_bg_handler(int threaded)
{
   Ev e;
   (void)threaded;
   while (qpop(&e)) {
      switch (e.type) {
         case EV_KEYDOWN:
            _key_shifts = e.c;
            _handle_key_press(e.a, e.b);
            break;
         case EV_KEYUP:
            _key_shifts = e.c;
            _handle_key_release(e.b);
            break;
         case EV_MOUSE:
            _mouse_x = CLAMP(mouse_minx, e.a, mouse_maxx);
            _mouse_y = CLAMP(mouse_miny, e.b, mouse_maxy);
            _mouse_b = e.c;
            _mouse_z += e.d;
            _handle_mouse_input();
            break;
         case EV_QUIT:
            if (close_cb) close_cb();
            break;
      }
   }
}

/* ------------------------------------------------------------ SDL thread */

static void thread_events(void)
{
   SDL_Event e;
   while (SDL_PollEvent(&e)) {
      switch (e.type) {
         case SDL_QUIT:
            qpush(EV_QUIT, 0, 0, 0, 0);
            break;
         case SDL_KEYDOWN:
            if (e.key.repeat) break;   /* Allegro makes its own repeats (autorepeat = FALSE) */
            {
               int sc = al_scancode(e.key.keysym.scancode);
               if (sc) qpush(EV_KEYDOWN, al_ascii(e.key.keysym.sym, e.key.keysym.mod), sc, al_shifts(e.key.keysym.mod), 0);
            }
            break;
         case SDL_KEYUP:
            {
               int sc = al_scancode(e.key.keysym.scancode);
               if (sc) qpush(EV_KEYUP, 0, sc, al_shifts(e.key.keysym.mod), 0);
            }
            break;
         case SDL_MOUSEMOTION:
            qpush(EV_MOUSE, e.motion.x, e.motion.y, mouse_buttons, 0);
            break;
         case SDL_MOUSEBUTTONDOWN:
         case SDL_MOUSEBUTTONUP:
            {
               int bit = e.button.button == SDL_BUTTON_LEFT ? 1 : e.button.button == SDL_BUTTON_RIGHT ? 2 : e.button.button == SDL_BUTTON_MIDDLE ? 4 : 0;
               if (e.type == SDL_MOUSEBUTTONDOWN) mouse_buttons |= bit; else mouse_buttons &= ~bit;
               qpush(EV_MOUSE, e.button.x, e.button.y, mouse_buttons, 0);
            }
            break;
         case SDL_MOUSEWHEEL:
            qpush(EV_MOUSE, _mouse_x, _mouse_y, mouse_buttons, e.wheel.y);
            break;
      }
   }
}

static void thread_upload(void)
{
   if (S.depth == 8) {
      int i, n = S.w * S.h;
      Uint32 lut[256];
      unsigned char *src = S.buf;
      for (i = 0; i < 256; i++)
         lut[i] = (0xFFu << 24) | ((Uint32)S.pal[i][0] << 16) | ((Uint32)S.pal[i][1] << 8) | S.pal[i][2];
      for (i = 0; i < n; i++) S.conv[i] = lut[src[i]];
      SDL_UpdateTexture(S.tex, NULL, S.conv, S.w * 4);
   }
   else
      SDL_UpdateTexture(S.tex, NULL, S.buf, S.pitch);
}

static int sdl_thread_fn(void *arg)
{
   Uint32 flags = SDL_WINDOW_SHOWN, t0;
   (void)arg;

   if (SDL_InitSubSystem(SDL_INIT_VIDEO | SDL_INIT_EVENTS) != 0) {
      fprintf(stderr, "allegro-sdl2: SDL_Init: %s\n", SDL_GetError());
      S.failed = 1; return 1;
   }
   SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY, "nearest");
   if (!getenv("ALLEGRO_SDL2_WINDOWED")) flags |= SDL_WINDOW_FULLSCREEN_DESKTOP;
   S.win = SDL_CreateWindow(S.title, SDL_WINDOWPOS_UNDEFINED, SDL_WINDOWPOS_UNDEFINED, S.w, S.h, flags);
   if (!S.win) { fprintf(stderr, "allegro-sdl2: window: %s\n", SDL_GetError()); S.failed = 1; SDL_QuitSubSystem(SDL_INIT_VIDEO | SDL_INIT_EVENTS); return 1; }
   S.ren = SDL_CreateRenderer(S.win, -1, SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
   if (!S.ren) S.ren = SDL_CreateRenderer(S.win, -1, SDL_RENDERER_SOFTWARE);
   if (!S.ren) { fprintf(stderr, "allegro-sdl2: renderer: %s\n", SDL_GetError()); S.failed = 1; goto out; }
   SDL_RenderSetLogicalSize(S.ren, S.w, S.h);
   SDL_ShowCursor(SDL_DISABLE);
   S.tex = SDL_CreateTexture(S.ren, S.fmt, SDL_TEXTUREACCESS_STREAMING, S.w, S.h);
   if (!S.tex) { fprintf(stderr, "allegro-sdl2: texture: %s\n", SDL_GetError()); S.failed = 1; goto out; }
   S.ready = 1;

   while (S.run) {
      t0 = SDL_GetTicks();
      thread_events();
      thread_upload();
      SDL_RenderClear(S.ren);
      SDL_RenderCopy(S.ren, S.tex, NULL, NULL);
      SDL_RenderPresent(S.ren);
      S.frame++;
      if (SDL_GetTicks() - t0 < 12) SDL_Delay(12 - (SDL_GetTicks() - t0));   /* ~60 Hz even without vsync */
   }

out:
   if (S.tex) { SDL_DestroyTexture(S.tex); S.tex = NULL; }
   if (S.ren) { SDL_DestroyRenderer(S.ren); S.ren = NULL; }
   if (S.win) { SDL_DestroyWindow(S.win); S.win = NULL; }
   SDL_QuitSubSystem(SDL_INIT_VIDEO | SDL_INIT_EVENTS);
   return 0;
}

/* -------------------------------------------------------------- graphics */

static BITMAP *sdl2_gfx_init(GFX_DRIVER *drv, int w, int h, int vw, int vh, int depth)
{
   BITMAP *bmp;
   int i;

   if ((vw > w) || (vh > h)) {
      ustrzcpy(allegro_error, ALLEGRO_ERROR_SIZE, get_config_text("Virtual screens are not supported"));
      return NULL;
   }
   if (w < 1 || h < 1 || w > 4096 || h > 4096) {
      ustrzcpy(allegro_error, ALLEGRO_ERROR_SIZE, get_config_text("Resolution not supported"));
      return NULL;
   }
   switch (depth) {
      case 8:  S.fmt = SDL_PIXELFORMAT_ARGB8888; S.bpp = 1; break;
      case 15: S.fmt = SDL_PIXELFORMAT_RGB555;   S.bpp = 2; break;
      case 16: S.fmt = SDL_PIXELFORMAT_RGB565;   S.bpp = 2; break;
      case 24: S.fmt = SDL_PIXELFORMAT_BGR24;    S.bpp = 3; break;
      case 32: S.fmt = SDL_PIXELFORMAT_ARGB8888; S.bpp = 4; break;
      default:
         ustrzcpy(allegro_error, ALLEGRO_ERROR_SIZE, get_config_text("Color depth not supported"));
         return NULL;
   }
   S.w = w; S.h = h; S.depth = depth; S.pitch = w * S.bpp;
   S.buf = calloc((size_t)S.pitch, (size_t)h);
   S.conv = (depth == 8) ? malloc((size_t)w * h * 4) : NULL;
   if (!S.buf || (depth == 8 && !S.conv)) {
      free(S.buf); free(S.conv); S.buf = NULL; S.conv = NULL;
      ustrzcpy(allegro_error, ALLEGRO_ERROR_SIZE, get_config_text("Not enough memory"));
      return NULL;
   }
   for (i = 0; i < 256; i++) S.pal[i][0] = S.pal[i][1] = S.pal[i][2] = (i < 16) ? i * 17 : 0;
   S.ready = S.failed = 0; S.run = 1; S.frame = 0;
   if (!qmtx) qmtx = SDL_CreateMutex();
   qh = qt = 0;
   S.thread = SDL_CreateThread(sdl_thread_fn, "allegro-sdl2", NULL);
   if (!S.thread) {
      free(S.buf); free(S.conv); S.buf = NULL; S.conv = NULL;
      ustrzcpy(allegro_error, ALLEGRO_ERROR_SIZE, get_config_text("Cannot start the SDL thread"));
      return NULL;
   }
   for (i = 0; i < 1000 && !S.ready && !S.failed; i++) usleep(10000);   /* up to 10 s */
   if (!S.ready) {
      S.run = 0; SDL_WaitThread(S.thread, NULL); S.thread = NULL;
      free(S.buf); free(S.conv); S.buf = NULL; S.conv = NULL;
      ustrzcpy(allegro_error, ALLEGRO_ERROR_SIZE, get_config_text("SDL could not open the window"));
      return NULL;
   }
   bmp = _make_bitmap(w, h, (uintptr_t)S.buf, drv, depth, S.pitch);
   if (!bmp) {
      S.run = 0; SDL_WaitThread(S.thread, NULL); S.thread = NULL;
      free(S.buf); free(S.conv); S.buf = NULL; S.conv = NULL;
      ustrzcpy(allegro_error, ALLEGRO_ERROR_SIZE, get_config_text("Not enough memory"));
      return NULL;
   }
   drv->w = bmp->cr = w;
   drv->h = bmp->cb = h;
   drv->vid_mem = (long)w * h * S.bpp;
   return bmp;
}

static void sdl2_gfx_exit(BITMAP *bmp)
{
   (void)bmp;
   if (S.thread) {
      S.run = 0;
      SDL_WaitThread(S.thread, NULL);
      S.thread = NULL;
   }
   /* the bitmap struct is destroyed by Allegro right after this; keep the pixels valid until then */
   free(S.conv); S.conv = NULL;
   /* S.buf is intentionally freed late: destroy_bitmap() does not touch the pixels, so freeing now is safe */
   free(S.buf); S.buf = NULL;
}

static void sdl2_set_palette_range(AL_CONST PALETTE p, int from, int to, int vsync)
{
   int i;
   if (vsync) {
      unsigned f = S.frame; int n = 0;
      while (S.frame == f && S.run && n++ < 40) usleep(1000);
   }
   for (i = from; i <= to && i < 256; i++) {
      S.pal[i][0] = (p[i].r << 2) | (p[i].r >> 4);
      S.pal[i][1] = (p[i].g << 2) | (p[i].g >> 4);
      S.pal[i][2] = (p[i].b << 2) | (p[i].b >> 4);
   }
}

static void sdl2_vsync(void)
{
   unsigned f = S.frame; int n = 0;
   while (S.frame == f && S.run && n++ < 40) usleep(1000);   /* waits for the next frame, at most 40 ms */
}

static BITMAP *sdl2_gfx_init_win(int w, int h, int vw, int vh, int depth);
static BITMAP *sdl2_gfx_init_full(int w, int h, int vw, int vh, int depth);

#define SDL2_GFX(ID, NAME, INIT, WINDOWED)                                            \
   {                                                                                  \
      ID, empty_string, empty_string, NAME,                                           \
      INIT, sdl2_gfx_exit, NULL, sdl2_vsync, sdl2_set_palette_range,                  \
      NULL, NULL, NULL,                                                               \
      NULL, NULL, NULL, NULL,                                                         \
      NULL, NULL,                                                                     \
      NULL, NULL, NULL, NULL,                                                         \
      NULL, NULL, NULL,                                                               \
      NULL, NULL,                                                                     \
      640, 480, TRUE, 0, 0, 0x10000, 0, WINDOWED                                      \
   }

static GFX_DRIVER gfx_sdl2_window = SDL2_GFX(GFX_SDL2, "SDL2 window", sdl2_gfx_init_win, TRUE);
static GFX_DRIVER gfx_sdl2_full = SDL2_GFX(GFX_SDL2_FULLSCREEN, "SDL2 fullscreen", sdl2_gfx_init_full, FALSE);

static BITMAP *sdl2_gfx_init_win(int w, int h, int vw, int vh, int depth) { return sdl2_gfx_init(&gfx_sdl2_window, w, h, vw, vh, depth); }
static BITMAP *sdl2_gfx_init_full(int w, int h, int vw, int vh, int depth) { return sdl2_gfx_init(&gfx_sdl2_full, w, h, vw, vh, depth); }

static _DRIVER_INFO sdl2_gfx_driver_list[] =
{
   {  GFX_SDL2_FULLSCREEN, &gfx_sdl2_full,   TRUE  },
   {  GFX_SDL2,            &gfx_sdl2_window, TRUE  },
   {  0,                   NULL,             0     }
};

/* ---------------------------------------------------------------- system */

static int sdl2_sysdrv_init(void);
static void sdl2_sysdrv_exit(void);

static void sdl2_sysdrv_set_window_title(AL_CONST char *name)
{
   char title[128];
   do_uconvert(name, U_CURRENT, title, U_ASCII, sizeof(title));
   strncpy(S.title, title, sizeof(S.title) - 1);
   S.title[sizeof(S.title) - 1] = 0;
   if (S.win) SDL_SetWindowTitle(S.win, S.title);
}
static int sdl2_sysdrv_set_close_button_callback(void (*proc)(void)) { close_cb = proc; return 0; }
static void sdl2_sysdrv_message(AL_CONST char *msg)
{
   char buf[ALLEGRO_MESSAGE_SIZE + 1];
   fputs(uconvert(msg, U_CURRENT, buf, U_ASCII, ALLEGRO_MESSAGE_SIZE), stderr);
   fputc('\n', stderr);
}
static int sdl2_sysdrv_display_switch_mode(int mode) { return (mode == SWITCH_BACKGROUND) ? 0 : -1; }
static int sdl2_sysdrv_desktop_color_depth(void) { return 32; }
static int sdl2_sysdrv_get_desktop_resolution(int *width, int *height) { *width = 640; *height = 480; return 0; }
static void sdl2_sysdrv_get_gfx_safe_mode(int *driver, struct GFX_MODE *mode)
{
   *driver = GFX_SDL2;
   mode->width = 320; mode->height = 200; mode->bpp = 8;
}
static _DRIVER_INFO *sdl2_sysdrv_gfx_drivers(void) { return _unix_gfx_driver_list; }
static _DRIVER_INFO *sdl2_sysdrv_digi_drivers(void) { return _unix_digi_driver_list; }
static _DRIVER_INFO *sdl2_sysdrv_midi_drivers(void) { return _unix_midi_driver_list; }
static _DRIVER_INFO *sdl2_sysdrv_keyboard_drivers(void) { return sdl2_keyboard_driver_list; }
static _DRIVER_INFO *sdl2_sysdrv_mouse_drivers(void) { return sdl2_mouse_driver_list; }
#ifdef ALLEGRO_HAVE_LINUX_JOYSTICK_H
static _DRIVER_INFO *sdl2_sysdrv_joystick_drivers(void) { return _linux_joystick_driver_list; }
#endif
static _DRIVER_INFO *sdl2_sysdrv_timer_drivers(void) { return sdl2_timer_driver_list; }

SYSTEM_DRIVER system_sdl2 =
{
   SYSTEM_SDL2,
   empty_string,
   empty_string,
   "SDL2",
   sdl2_sysdrv_init,
   sdl2_sysdrv_exit,
   _unix_get_executable_name,
   _unix_find_resource,
   sdl2_sysdrv_set_window_title,
   sdl2_sysdrv_set_close_button_callback,
   sdl2_sysdrv_message,
   NULL, /* assert */
   NULL, /* save_console_state */
   NULL, /* restore_console_state */
   NULL, /* create_bitmap */
   NULL, /* created_bitmap */
   NULL, /* create_sub_bitmap */
   NULL, /* created_sub_bitmap */
   NULL, /* destroy_bitmap */
   NULL, /* read_hardware_palette */
   NULL, /* set_palette_range */
   NULL, /* get_vtable */
   sdl2_sysdrv_display_switch_mode,
   NULL, /* display_switch_lock */
   sdl2_sysdrv_desktop_color_depth,
   sdl2_sysdrv_get_desktop_resolution,
   sdl2_sysdrv_get_gfx_safe_mode,
   _unix_yield_timeslice,
#ifdef ALLEGRO_HAVE_LIBPTHREAD
   _unix_create_mutex,
   _unix_destroy_mutex,
   _unix_lock_mutex,
   _unix_unlock_mutex,
#else
   NULL, NULL, NULL, NULL,
#endif
   sdl2_sysdrv_gfx_drivers,
   sdl2_sysdrv_digi_drivers,
   sdl2_sysdrv_midi_drivers,
   sdl2_sysdrv_keyboard_drivers,
   sdl2_sysdrv_mouse_drivers,
#ifdef ALLEGRO_HAVE_LINUX_JOYSTICK_H
   sdl2_sysdrv_joystick_drivers,
#else
   NULL,
#endif
   sdl2_sysdrv_timer_drivers
};

static int sdl2_sysdrv_init(void)
{
   char tmp[256];

   /* Only take over when this really is a machine meant for SDL: ALLEGRO_SDL2=0 hands over to the other drivers. */
   {
      const char *off = getenv("ALLEGRO_SDL2");
      if (off && off[0] == '0') return -1;
   }
   _unix_read_os_type();
   _unix_driver_lists_init();
   if (_unix_gfx_driver_list)
      _driver_list_append_list(&_unix_gfx_driver_list, sdl2_gfx_driver_list);
   _unix_load_modules(SYSTEM_SDL2);
#ifdef ALLEGRO_HAVE_LIBPTHREAD
   _unix_bg_man = &_bg_man_pthreads;
#else
   _unix_bg_man = &_bg_man_sigalrm;
#endif
   if (_unix_bg_man->init()) {
      sdl2_sysdrv_exit();
      return -1;
   }
   memset(&S, 0, sizeof S);
   get_executable_name(tmp, sizeof(tmp));
   sdl2_sysdrv_set_window_title(get_filename(tmp));
   if (_unix_bg_man->register_func(sdl2_bg_handler)) {
      sdl2_sysdrv_exit();
      return -1;
   }
   set_display_switch_mode(SWITCH_BACKGROUND);
   return 0;
}

static void sdl2_sysdrv_exit(void)
{
   _unix_bg_man->unregister_func(sdl2_bg_handler);
   if (S.thread) { S.run = 0; SDL_WaitThread(S.thread, NULL); S.thread = NULL; }
   _unix_bg_man->exit();
   _unix_unload_modules();
   _unix_driver_lists_shutdown();
   close_cb = NULL;
}
