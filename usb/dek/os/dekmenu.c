// dekmenu: the DEK launcher as a libretro core (Dan 12/02 "PWN IT c64 style"). Runs inside the FSR player (fsrvk play),
// so the C64-size frame (384x272: 40x25 text + border, PAL 50 Hz) is upscaled by FSR 3.1 on the GPU.
// Content = a .dek list: lines "sprite|LABEL|needs (path under DEKHOME, or -)|command|note". '#' starts a comment.
// ENV: DEKHOME kit dir, DEKCSS theme file(s) colon-separated (first = default; SELECT/TAB cycles), DEK_BOOT=1 boot show, DEK_ATTRACT=1 idle sprite show after 30 s (off by default),
//      DEK_OUT "WxH" (shown in the FSR test), DEK_AUDIO text for the sound test line, FONT 8x8 font (96 glyphs).
// Pick: writes the command to /tmp/dek_choice and asks the player to quit (RETRO_ENVIRONMENT_SHUTDOWN).
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <math.h>
#include <unistd.h>
#include <ctype.h>
#include <time.h>
#include <fcntl.h>
#include "dek_sprites.h"
struct retro_game_info { const char* path; const void* data; size_t size; const char* meta; };
struct retro_system_info { const char* library_name; const char* library_version; const char* valid_extensions; bool need_fullpath; bool block_extract; };
struct retro_game_geometry { unsigned base_width, base_height, max_width, max_height; float aspect_ratio; };
struct retro_system_timing { double fps, sample_rate; };
struct retro_system_av_info { struct retro_game_geometry geometry; struct retro_system_timing timing; };
typedef bool (*env_t)(unsigned, void*); typedef void (*vid_t)(const void*, unsigned, unsigned, size_t);
typedef size_t (*abatch_t)(const int16_t*, size_t); typedef void (*poll_t)(void); typedef int16_t (*inst_t)(unsigned, unsigned, unsigned, unsigned);
typedef void (*kbcb_t)(bool, unsigned, uint32_t, uint16_t); struct kbcb_s { kbcb_t cb; };
static env_t env; static vid_t vid; static abatch_t ab; static poll_t ip; static inst_t is;
// frame size + rate are runtime (Dan 12/04 "320x200 -> 720p console menu - 69.420 fps fsr1"): DEK_RES=320x200 drops the C64 border
// (screen = frame), DEK_FPS=69.420 runs the menu clock and audio at that rate. Defaults stay the C64 384x272 at 50 Hz.
#define FWMAX 384
#define FHMAX 272
static int FW = 384, FH = 272, SX = 32, SY = 36;
#define RATE 44100
static int FPS = 50; static double DFPS = 50, sacc;   // FPS: whole frames for timers; DFPS: the exact rate for pacing and audio
static uint32_t fb[FWMAX * FHMAX]; static uint8_t font[96][8], f_mu[8], f_not[8]; static int have_mu; static long T;   // frame counter
static int load_psf(const char* p) {   // PSF2 8x8 console font (e.g. cp850-8x8.psfu, gunzipped): ASCII + µ + ¬ through its Unicode table
  FILE* f = fopen(p, "rb"); if (!f) return 0; static uint8_t b[65536]; size_t n = fread(b, 1, sizeof b, f); fclose(f);
  if (n < 32 || b[0] != 0x72 || b[1] != 0xb5 || b[2] != 0x4a || b[3] != 0x86) return 0;
  uint32_t* h = (uint32_t*)(b + 8); uint32_t hs = h[0], fl = h[1], ng = h[2], bpg = h[3], ht = h[4], wd = h[5]; if (ht != 8 || wd != 8 || bpg != 8 || hs + ng * bpg > n) return 0;
  int map[256]; for (int i = 0; i < 256; i++) map[i] = -1;
  if (fl & 1) { size_t i = hs + ng * bpg; for (uint32_t g = 0; g < ng && i < n; g++) { int seq = 0; while (i < n && b[i] != 0xff) { if (b[i] == 0xfe) seq = 1;
        else if (!seq) { unsigned c = b[i]; if (c >= 0xc2 && c <= 0xc3 && i + 1 < n) { c = ((c & 0x1f) << 6) | (b[i + 1] & 0x3f); i++; } else if (c >= 0xc4) { while (i + 1 < n && (b[i + 1] & 0xc0) == 0x80) i++; c = 0x100; } if (c < 256 && map[c] < 0) map[c] = (int)g; } i++; } i++; } }
  else for (int i = 0; i < 256; i++) map[i] = i;
  for (int c = 32; c < 128; c++) if (map[c] >= 0) memcpy(font[c - 32], b + hs + map[c] * 8, 8);
  if (map[0xb5] >= 0) { memcpy(f_mu, b + hs + map[0xb5] * 8, 8); have_mu |= 1; } if (map[0xac] >= 0) { memcpy(f_not, b + hs + map[0xac] * 8, 8); have_mu |= 2; }
  return 1;
}
static unsigned rng = 1234567; static unsigned rnd(void) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }

// ---------- theme (.DEKCSS) ----------
typedef struct { char name[32], title[48], sub[48], ticker[200]; uint32_t border, screen, text, hibg, hitext, titlec, dim, accent; int glitch, bold, tscale, sscale, gsnd; } Theme;
static Theme th[8]; static int nth, cur;
static uint32_t col(const char* v) {
  static const char* nm[] = {"black","white","red","cyan","purple","green","blue","yellow","orange","brown","lightred","darkgrey","grey","lightgreen","lightblue","lightgrey"};
  while (*v == ' ') v++; if (*v == '#') return (uint32_t)strtoul(v + 1, 0, 16);
  for (int i = 0; i < 16; i++) if (!strncmp(v, nm[i], strlen(nm[i])) && !isalpha((unsigned char)v[strlen(nm[i])])) return dek_pal[i];
  return 0xffffff;
}
static void tdef(Theme* t) { memset(t, 0, sizeof *t); strcpy(t->name, "C64"); strcpy(t->title, "**** M.U.T.I.N.Y. DEK V0.2 ****"); strcpy(t->sub, "µ'S ¬ Q'B'N'R  FSR 3.1 RENDERED");
  t->border = 0x7869c4; t->screen = 0x40318d; t->text = 0xa59ee6; t->hibg = 0xa59ee6; t->hitext = 0x40318d; t->titlec = 0xffffff; t->dim = 0x7869c4; t->accent = 0xb8c76f;
  t->glitch = 2; t->bold = 1; t->tscale = 1; t->sscale = 4; t->gsnd = 1; strcpy(t->ticker, "M.U.T.I.N.Y.  MOTHBALLED UNITS TURNED INTO NETWORKED YIELD  ...  ALL YOUR HARDWARE ARE BELONG TO US  ...  "); }
static void tload(Theme* t, const char* path) {
  tdef(t); FILE* f = fopen(path, "r"); if (!f) return; static char all[8192]; size_t n = fread(all, 1, sizeof all - 1, f); all[n] = 0;
  const char* b = strrchr(path, '/'); snprintf(t->name, sizeof t->name, "%s", b ? b + 1 : path); char* d = strchr(t->name, '.'); if (d) *d = 0;
  for (char* c; (c = strstr(all, "/*")); ) { char* e = strstr(c + 2, "*/"); if (!e) { *c = 0; break; } memset(c, ' ', (size_t)(e + 2 - c)); }   // comments out
  for (char* p = all; *p; p++) if (*p == '{' || *p == '}' || *p == '\n' || *p == '\r') *p = ';';
  for (char* l = strtok(all, ";"); l; l = strtok(0, ";")) {   // one declaration "key: value" per ';'
    char* k = l; while (*k == ' ' || *k == '\t') k++; char* v = strchr(k, ':'); if (!v) continue; *v++ = 0; while (*v == ' ') v++;
    char* ve = v + strlen(v); while (ve > v && (ve[-1] == ' ' || ve[-1] == '\t')) *--ve = 0; char* ke = k + strlen(k); while (ke > k && (ke[-1] == ' ' || ke[-1] == '\t')) *--ke = 0;
    char* q = v; if (*q == '"') { q++; char* z = strrchr(q, '"'); if (z) *z = 0; }
    if (!strcmp(k, "border")) t->border = col(v); else if (!strcmp(k, "screen")) t->screen = col(v); else if (!strcmp(k, "text")) t->text = col(v);
    else if (!strcmp(k, "highlight-bg")) t->hibg = col(v); else if (!strcmp(k, "highlight-text")) t->hitext = col(v); else if (!strcmp(k, "title-color")) t->titlec = col(v);
    else if (!strcmp(k, "dim")) t->dim = col(v); else if (!strcmp(k, "accent")) t->accent = col(v); else if (!strcmp(k, "glitch")) t->glitch = atoi(v);
    else if (!strcmp(k, "font-bold")) t->bold = atoi(v); else if (!strcmp(k, "title-scale")) t->tscale = atoi(v); else if (!strcmp(k, "sprite-scale")) t->sscale = atoi(v);
    else if (!strcmp(k, "glitch-sound")) t->gsnd = atoi(v); else if (!strcmp(k, "name")) snprintf(t->name, sizeof t->name, "%s", q);
    else if (!strcmp(k, "title")) snprintf(t->title, sizeof t->title, "%s", q); else if (!strcmp(k, "subtitle")) snprintf(t->sub, sizeof t->sub, "%s", q);
    else if (!strcmp(k, "ticker")) snprintf(t->ticker, sizeof t->ticker, "%s   ...   ", q);
  }
  fclose(f); if (t->tscale < 1) t->tscale = 1; if (t->tscale > 2) t->tscale = 2; if (t->sscale < 2) t->sscale = 2; if (t->sscale > 5) t->sscale = 5;
}
static double lum(uint32_t c) { double v[3]; for (int i = 0; i < 3; i++) { double x = ((c >> (16 - 8 * i)) & 255) / 255.0; v[i] = x <= 0.03928 ? x / 12.92 : pow((x + 0.055) / 1.055, 2.4); } return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; }
static double cratio(uint32_t a, uint32_t b) { double x = lum(a), y = lum(b); return x > y ? (x + 0.05) / (y + 0.05) : (y + 0.05) / (x + 0.05); }
static uint32_t mix(uint32_t c, uint32_t t, double k) { uint32_t o = 0; for (int i = 0; i < 3; i++) { int sh = 16 - 8 * i; double a = (c >> sh) & 255, b = (t >> sh) & 255; o |= (uint32_t)(a + (b - a) * k + 0.5) << sh; } return o; }
static uint32_t fixc(uint32_t fg, uint32_t bg, double want) {   // move fg toward white or black (whichever contrasts more) until it passes
  uint32_t to = cratio(0xffffff, bg) >= cratio(0x000000, bg) ? 0xffffff : 0x000000; for (int k = 0; k <= 20 && cratio(fg, bg) < want; k++) fg = mix(fg, to, 0.1); return fg; }
static void tfix(Theme* t) {   // low vision (Dan 12/02 "near ADA compliant"): every text pair >= 4.5:1
  double w = getenv("DEK_CONTRAST") ? atof(getenv("DEK_CONTRAST")) : 4.5;
  t->text = fixc(t->text, t->screen, w); t->dim = fixc(t->dim, t->screen, w); t->accent = fixc(t->accent, t->screen, w); t->titlec = fixc(t->titlec, t->screen, w); t->hitext = fixc(t->hitext, t->hibg, w);
  fprintf(stderr, "DEKCSS %s contrast text %.1f dim %.1f accent %.1f title %.1f pick %.1f\n", t->name, cratio(t->text, t->screen), cratio(t->dim, t->screen), cratio(t->accent, t->screen), cratio(t->titlec, t->screen), cratio(t->hitext, t->hibg)); }
#define TH (th[cur])

// ---------- drawing ----------
static void px(int x, int y, uint32_t c) { if ((unsigned)x < FW && (unsigned)y < FH) fb[y * FW + x] = c; }
static void rect(int x, int y, int w, int h, uint32_t c) { for (int j = 0; j < h; j++) for (int i = 0; i < w; i++) px(x + i, y + j, c); }
// ---------- C64 mouse (Dan 12/03: "c64 style mouse ... just for menu, not in games"): the player sends a libretro mouse only with DEK_MOUSE=1
static float mxf = FWMAX / 2, myf = FHMAX / 2; static int mon, mb0; static long mT; static int m_y0, m_top, m_vis;   // m_*: menu rows, set by menu_page
static const char* ARROW[] = { "B.........", "BB........", "BWB.......", "BWWB......", "BWWWB.....", "BWWWWB....", "BWWWWWB...", "BWWWWWWB..",
  "BWWWWWWWB.", "BWWWWBBBBB", "BWBWWB....", "BB.BWWB...", "B...BWWB..", "....BWWB..", ".....BB..." };
static void arrow(void) { if (!mon || T - mT > FPS * 5) return; int x0 = (int)mxf, y0 = (int)myf;
  for (int j = 0; j < 15; j++) for (int i = 0; ARROW[j][i]; i++) { char c = ARROW[j][i]; if (c == 'B') px(x0 + i, y0 + j, 0x000000); else if (c == 'W') px(x0 + i, y0 + j, 0xFFFFFF); } }
static int row_at(int x, int y) { if (x < SX + 8 || x >= SX + 8 + 27 * 8) return -1; int r = (y - (SY + m_y0) + 1); if (r < 0) return -1; r /= 9; return r < m_vis ? m_top + r : -1; }
static const uint8_t g_mu[8] = {0x00, 0x66, 0x66, 0x66, 0x66, 0x7c, 0x60, 0xc0}, g_not[8] = {0, 0, 0, 0x7e, 0x06, 0x06, 0, 0};
static const uint8_t* glyph(unsigned c) { static uint8_t z[8]; if (c == 0xb5) return have_mu & 1 ? f_mu : g_mu; if (c == 0xac) return have_mu & 2 ? f_not : g_not; if (c >= 'a' && c <= 'z') c -= 32; if (c < 32 || c > 127) return z; return font[c - 32]; }
static int chr(int x, int y, unsigned c, uint32_t fg, int s, int inv, uint32_t bg) {
  const uint8_t* g = glyph(c);
  for (int j = 0; j < 8; j++) { uint8_t r = g[j]; if (TH.bold) r |= r >> 1; if (inv) r = ~r; for (int i = 0; i < 8; i++) { if (r >> (7 - i) & 1) rect(x + i * s, y + j * s, s, s, fg); else if (inv) rect(x + i * s, y + j * s, s, s, bg); } }
  return 8 * s;
}
static int text(int x, int y, const char* t, uint32_t fg, int s) {   // UTF-8 aware for µ (C2 B5) and ¬ (C2 AC)
  for (const unsigned char* p = (const unsigned char*)t; *p; p++) { unsigned c = *p; if (c == 0xc2 && p[1]) c = *++p; else if (c >= 0x80) continue; x += chr(x, y, c, fg, s, 0, 0); }
  return x;
}
static int tlen(const char* t) { int n = 0; for (const unsigned char* p = (const unsigned char*)t; *p; p++) if (*p != 0xc2) n++; return n; }
static void ctext(int y, const char* t, uint32_t fg, int s) { text(SX + (320 - tlen(t) * 8 * s) / 2, y, t, fg, s); }
static void at(int cx, int cy, const char* t, uint32_t fg) { text(SX + cx * 8, SY + cy * 8, t, fg, 1); }
static void sprite(int k, int x, int y, int s) {   // multicolour: each sprite pixel is 2 wide
  for (int j = 0; j < 21; j++) for (int i = 0; i < 12; i++) { int v = dek_spr[k][j][i]; if (v) rect(x + i * 2 * s, y + j * s, 2 * s, s, dek_pal[dek_spr_col[k][v - 1]]); }
}
static int sprk(const char* n) { for (int i = 0; i < DEK_NSPR; i++) if (!strcmp(dek_spr_name[i], n)) return i; return -1; }
static void line(int x0, int y0, int x1, int y1, uint32_t c) { int dx = abs(x1 - x0), sx = x0 < x1 ? 1 : -1, dy = -abs(y1 - y0), sy = y0 < y1 ? 1 : -1, e = dx + dy; for (;;) { px(x0, y0, c); px(x0 + 1, y0, c); if (x0 == x1 && y0 == y1) break; int e2 = 2 * e; if (e2 >= dy) { e += dy; x0 += sx; } if (e2 <= dx) { e += dx; y0 += sy; } } }
static void frame_bg(void) { for (int i = 0; i < FW * FH; i++) fb[i] = TH.border; rect(SX, SY, 320, 200, TH.screen); }
static void cursor(int cx, int cy) { if ((T / 16) & 1) rect(SX + cx * 8, SY + cy * 8, 8, 8, TH.text); }

// ---------- SID-ish synth: 3 voices, pulse / triangle / noise ----------
typedef struct { double f, ph, vol, dec; int wave, left; unsigned lfsr; } Voice; static Voice vo[3]; static int16_t abuf[RATE / 20 * 2];
static void note(int v, double f, double ms, int wave, double vol) { vo[v].f = f; vo[v].ph = 0; vo[v].wave = wave; vo[v].vol = vol; vo[v].left = (int)(ms * RATE / 1000); vo[v].dec = pow(0.001, 1.0 / (vo[v].left + 1)); if (!vo[v].lfsr) vo[v].lfsr = 0x7ffff8; }
static void audio(void) {
  sacc += RATE / DFPS; int n = (int)sacc; sacc -= n;   // 69.420 fps: 635.27 samples a frame, carried so the sound keeps pitch
  for (int i = 0; i < n; i++) { double m = 0;
    for (int v = 0; v < 3; v++) { Voice* o = &vo[v]; if (o->left <= 0) continue; o->left--; o->ph += o->f / RATE; if (o->ph >= 1) { o->ph -= 1; if (o->wave == 2) { unsigned b = ((o->lfsr >> 22) ^ (o->lfsr >> 17)) & 1; o->lfsr = (o->lfsr << 1) | b; } }
      double s = o->wave == 0 ? (o->ph < 0.42 ? 1 : -1) : o->wave == 1 ? 4 * fabs(o->ph - 0.5) - 1 : ((o->lfsr >> 3) & 255) / 127.5 - 1; m += s * o->vol; o->vol *= o->dec; }
    int x = (int)(m * 9000); if (x > 32767) x = 32767; if (x < -32768) x = -32768; abuf[2 * i] = abuf[2 * i + 1] = (int16_t)x; }
  if (ab) ab(abuf, n);
}
static void click(void) { note(2, 3000, 18, 2, 0.35); }
static void blip(void) { note(1, 880, 40, 0, 0.30); }
static void buzz(void) { note(1, 110, 220, 0, 0.45); }
static void gsound(void) { if (TH.gsnd) note(2, 900 + rnd() % 2500, 70, 2, 0.18); }

// ---------- items ----------
typedef struct { int spr; char label[40], need[160], cmd[400], note[60]; int ok; } Item; static Item it[24]; static int nit, sel;
static const char* home(void) { const char* h = getenv("DEKHOME"); return h ? h : "/media/mudata/mu"; }
static void load_items(const char* p) {
  FILE* f = fopen(p, "r"); char l[800]; if (!f) return;
  while (nit < 24 && fgets(l, sizeof l, f)) { if (l[0] == '#' || l[0] == '\n') continue; l[strcspn(l, "\r\n")] = 0; char* fl[5] = {0}; int k = 0; char* s = l; fl[k++] = s; while (k < 5 && (s = strchr(s, '|'))) { *s++ = 0; fl[k++] = s; }
    if (k < 4) continue; Item* x = &it[nit++]; x->spr = sprk(fl[0]); snprintf(x->label, 40, "%s", fl[1]); snprintf(x->need, 160, "%s", fl[2]); snprintf(x->cmd, 400, "%s", fl[3]); snprintf(x->note, 60, "%s", k > 4 ? fl[4] : "");
    char pth[400]; snprintf(pth, 400, "%s/%s", home(), x->need); x->ok = !strcmp(x->need, "-") || access(x->need[0] == '/' ? x->need : pth, R_OK) == 0; }
  fclose(f);
}

// ---------- glitch ----------
static int gleft, gkind; static long gnext = 150;
static void stripes(void);
static void glitch_maybe(void) {
  if (!TH.glitch) return;
  if (!gleft && T >= gnext) { gleft = 3 + rnd() % (4 * TH.glitch + 4); gkind = rnd() % 4; gnext = T + FPS * (6 - TH.glitch) + rnd() % (FPS * 5); gsound(); }
  if (!gleft) return;   // low vision (Dan 12/02): text never wobbles or gets corrupted; glitches stay in the border and the sprite box
  gleft--;
  if (gkind == 0 || gkind == 3) { int x0 = SX + 228, y0 = SY + 44 + rnd() % 56, h = 3 + rnd() % 12, sh = (int)(rnd() % 13) - 6; uint32_t tmp[96]; for (int y = y0; y < y0 + h && y < SY + 108; y++) { memcpy(tmp, fb + y * FW + x0, sizeof tmp); for (int x = 0; x < 80; x++) fb[y * FW + x0 + x] = tmp[(x - sh + 80) % 80]; } }
  if (gkind == 1 || gkind == 3) for (int k = 0; k < 6 * TH.glitch; k++) { int x = SX + 230 + rnd() % 74, y = SY + 44 + rnd() % 62; rect(x, y, 2 + rnd() % 6, 1 + rnd() % 2, dek_pal[rnd() % 16]); }
  if (gkind == 2) stripes();   // border glitch = the slow dim stripes (flash-safe 12/04; was random colours every frame)
}
// Flash-safe (Dan 12/04 "no seizure enducing ... can't happen in a demo at spectrum store before a stranger"): the loader stripes keep
// the C64 look but change only every 0.4 s (20 frames), in dim colours, in wide bars. Was: new random colours over the whole border
// every frame (50 Hz). Never make any large area change colour more than 3 times a second.
static const int dimpal[5] = {0, 6, 9, 11, 12};
static void stripes(void) { uint32_t r = 0x9e3779b9u * (uint32_t)(T / 20 + 1); for (int y = 0; y < FH;) { r = r * 1664525u + 1013904223u; uint32_t c = dek_pal[dimpal[(r >> 24) % 5]]; int run = 8 + (r >> 8) % 24; for (int k = 0; k < run && y < FH; k++, y++) for (int x = 0; x < FW; x++) if (x < SX || x >= SX + 320 || y < SY || y >= SY + 200) fb[y * FW + x] = c; } }

// ---------- LAN (mu_lan.py writes /tmp/mu_lan.txt; Dan 12/02 VHS tape "DAYS LATE = nodes seen") ----------
typedef struct { char host[25], ip[16], st[6]; int age, ram; long up; } Peer; static Peer peer[16]; static int npeer, nready;
typedef struct { char hp[33], nodes[8]; } Clu; static Clu clu[8]; static int nclu; static char myhost[25];
static long myup = -1; static char myst[6] = "?"; static int myram;   // Dan 12/11: uptime + how many mu nodes are READY for compute jobs
static void fmt_up(long s, char* o) {   // 5 chars at most: 42M, 23H59, 3D04H
  if (s < 0) snprintf(o, 8, "?"); else if (s < 3600) snprintf(o, 8, "%ldM", s / 60); else if (s < 86400) snprintf(o, 8, "%ldH%02ld", s / 3600, s % 3600 / 60);
  else snprintf(o, 8, "%ldD%02ldH", s / 86400 > 99 ? 99 : s / 86400, s % 86400 / 3600); }
static void lan_read(void) {
  static long next; if (T < next) return; next = T + FPS;
  const char* p = getenv("MU_LAN_OUT"); FILE* f = fopen(p ? p : "/tmp/mu_lan.txt", "r"); char l[128]; npeer = nclu = nready = 0; if (!f) return;
  while (fgets(l, sizeof l, f)) {
    if (l[0] == 'M') sscanf(l, "M %ld %5s %d", &myup, myst, &myram);
    else if (l[0] == 'P' && npeer < 16) { Peer* q = &peer[npeer]; q->up = -1; q->ram = 0; strcpy(q->st, "?");
      if (sscanf(l, "P %24s %15s %d %ld %5s %d", q->host, q->ip, &q->age, &q->up, q->st, &q->ram) >= 3) { if (!strcmp(q->st, "READY") && q->age <= 10) nready++; npeer++; } }
    else if (l[0] == 'T' && nclu < 8 && sscanf(l, "T %32s %7s", clu[nclu].hp, clu[nclu].nodes) == 2) nclu++; }
  fclose(f);
}
static void tape(int x, int y, uint32_t c) {   // the little VHS tape, 22x8: shell, label, two reels
  rect(x, y, 22, 8, c); rect(x + 2, y + 1, 18, 2, dek_pal[1]); rect(x + 4, y + 4, 4, 3, dek_pal[15]); rect(x + 14, y + 4, 4, 3, dek_pal[15]);
}
static void lan_badge(void) {   // bottom right of the menu: flashing tape + DAYS LATE = N
  int on = (T / 25) & 1; char l[24]; int nn = npeer > 99 ? 99 : npeer; snprintf(l, 24, nn < 10 ? "DAYS LATE = %d" : "DAYS LATE=%d", nn);
  if (on) tape(SX + 23 * 8 + 1, SY + 22 * 8, dek_pal[0]); at(26, 22, l, on ? TH.accent : TH.text);
}
static void lan_page(void) {
  frame_bg(); int on = (T / 25) & 1; char l[48];
  ctext(SY + 4, "DANPARTY: BE KIND, REWIND", TH.titlec, 1);
  if (on) sprite(sprk("vhs"), SX + 320 - 60, SY + 18, 2);
  snprintf(l, 48, "DAYS LATE = %d", npeer); at(1, 3, l, on ? TH.accent : TH.text);
  char u[8]; fmt_up(myup, u); snprintf(l, 48, "THIS NODE: %.16s UP %s %s", myhost, u, myst); at(1, 4, l, TH.dim);
  snprintf(l, 48, "NODES ON THE LAN: %d READY FOR JOBS", nready); at(1, 6, l, TH.text);
  if (!npeer) at(2, 7, "NONE HEARD YET", TH.dim);
  for (int i = 0; i < npeer && i < 7; i++) { fmt_up(peer[i].up, u); snprintf(l, 48, "%-10.10s %-13.13s %5s %-5.5s", peer[i].host, peer[i].ip, u, peer[i].st);
    at(2, 7 + i, l, peer[i].age > 10 ? TH.dim : !strcmp(peer[i].st, "READY") ? TH.accent : TH.text); }
  at(1, 15, "TDARR CLUSTERS:", TH.text);
  if (!nclu) at(2, 16, "NONE FOUND (NO SERVER ON :8266)", TH.dim);
  for (int i = 0; i < nclu && i < 5; i++) { snprintf(l, 48, "%-24.24s NODES %.7s", clu[i].hp, clu[i].nodes); at(2, 16 + i, l, TH.text); }
  at(1, 23, "ANY KEY: BACK TO THE MENU", TH.dim);
}

// ---------- PWNED live meter (Dan 12/02): flashing PWNED, GPU ring, CPU bars per core, spinning vector cube bottom right ----------
// Reads /proc and the GPU's own counters twice a second. GPU load: NVIDIA driver = nvidia-smi streaming (-lms 500, started once);
// amdgpu = gpu_busy_percent; i915 = 100 - RC6 (idle) share. nouveau has no load sensor: the ring shows core clock / top level
// (debugfs pstate) and says CLOCK (earmarked fix: the player's own GPU time per frame).
static int ncpu; static double cpub[32], cpu_all; static long long cpu_t[33][2]; static double ram_used, ram_tot;
static double gpu_v = -1, gpu_disp; static char gpu_lbl[40], gpu_kind[8]; static int gcard = -1, gdrv; static double rc6_last, rc6_t; static FILE* smi;
static int rdl(const char* p, char* b, int n) { FILE* f = fopen(p, "r"); if (!f) return 0; int k = (int)fread(b, 1, n - 1, f); fclose(f); b[k > 0 ? k : 0] = 0; return k > 0; }
static void gpu_pick(void) {   // 1 amdgpu, 2 i915, 3 nouveau, 4 nvidia; DEK_GPU=NVK means the player draws on the NVIDIA card
  const char* g = getenv("DEK_GPU"); int want = g && strstr(g, "NVK") ? 3 : 0; char p[96], l[256];
  for (int pass = 0; pass < 2 && gcard < 0; pass++) for (int c = 0; c < 4; c++) {
    snprintf(p, 96, "/sys/class/drm/card%d/device/driver", c); ssize_t n = readlink(p, l, sizeof l - 1); if (n <= 0) continue; l[n] = 0;
    const char* b = strrchr(l, '/'); b = b ? b + 1 : l; int d = !strcmp(b, "amdgpu") ? 1 : !strcmp(b, "i915") ? 2 : !strcmp(b, "nouveau") ? 3 : !strcmp(b, "nvidia") ? 4 : 0;
    if (d && (pass || !want || d == want || (want == 3 && d == 4))) { gcard = c; gdrv = d; snprintf(gpu_lbl, 40, "%s", d == 1 ? "AMDGPU" : d == 2 ? "INTEL I915" : d == 3 ? "NVIDIA NOUVEAU" : "NVIDIA"); break; } }
  if (gdrv == 4 && (smi = popen("exec nvidia-smi -i 0 --query-gpu=utilization.gpu,clocks.gr --format=csv,noheader,nounits -lms 500 2>/dev/null", "r")))
    fcntl(fileno(smi), F_SETFL, fcntl(fileno(smi), F_GETFL) | O_NONBLOCK);
}
static void pw_read(void) {
  static long next; if (T < next) return; next = T + FPS / 2; char b[4096], p[128];
  FILE* f = fopen("/proc/stat", "r"); int i = 0;
  if (f) { char l[256]; while (fgets(l, sizeof l, f) && i < 33) { if (strncmp(l, "cpu", 3)) break; char* q = l + 3; while (*q && *q != ' ') q++;
      long long v[8] = {0}; sscanf(q, "%lld %lld %lld %lld %lld %lld %lld %lld", v, v + 1, v + 2, v + 3, v + 4, v + 5, v + 6, v + 7);
      long long idle = v[3] + v[4], tot = 0; for (int k = 0; k < 8; k++) tot += v[k];
      long long dt = tot - cpu_t[i][0], di = idle - cpu_t[i][1]; double u = dt > 0 ? 100.0 * (dt - di) / dt : 0; cpu_t[i][0] = tot; cpu_t[i][1] = idle;
      if (i == 0) cpu_all = u; else cpub[i - 1] = u; i++; } fclose(f); ncpu = i > 1 ? i - 1 : 0; }
  if (rdl("/proc/meminfo", b, sizeof b)) { long t = 0, a = 0; char* q = strstr(b, "MemTotal:"); if (q) t = atol(q + 9); q = strstr(b, "MemAvailable:"); if (q) a = atol(q + 13); ram_tot = t / 1048576.0; ram_used = (t - a) / 1048576.0; }
  if (gcard < 0) gpu_pick();
  gpu_v = -1;
  if (gdrv == 4 && smi) { char l[128]; int u = -1, mhz = 0; while (fgets(l, sizeof l, smi)) sscanf(l, "%d, %d", &u, &mhz); clearerr(smi);   // keep the newest line
    static double last = -1; if (u >= 0) { last = u; snprintf(gpu_lbl, 40, "NVIDIA %d MHZ", mhz); } if (last >= 0) { gpu_v = last; strcpy(gpu_kind, "BUSY"); } }
  else if (gdrv == 1) { snprintf(p, 128, "/sys/class/drm/card%d/device/gpu_busy_percent", gcard); if (rdl(p, b, 64)) { gpu_v = atof(b); strcpy(gpu_kind, "BUSY"); } }
  else if (gdrv == 2) { snprintf(p, 128, "/sys/class/drm/card%d/gt/gt0/rc6_residency_ms", gcard); if (!rdl(p, b, 64)) { snprintf(p, 128, "/sys/class/drm/card%d/power/rc6_residency_ms", gcard); if (!rdl(p, b, 64)) b[0] = 0; }
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); double now = ts.tv_sec * 1e3 + ts.tv_nsec / 1e6, r = atof(b);
    static double held = -1; if (b[0] && rc6_t > 0 && now > rc6_t) { double idle = (r - rc6_last) / (now - rc6_t); held = 100.0 * (1 - (idle < 0 ? 0 : idle > 1 ? 1 : idle)); }
    if (held >= 0) { gpu_v = held; strcpy(gpu_kind, "BUSY"); } rc6_last = r; rc6_t = now;
    char f1[64]; snprintf(p, 128, "/sys/class/drm/card%d/gt_act_freq_mhz", gcard); if (rdl(p, f1, 64)) snprintf(gpu_lbl, 40, "INTEL %d MHZ", atoi(f1)); }
  else if (gdrv == 3) { snprintf(p, 128, "/sys/kernel/debug/dri/%d/pstate", gcard);
    if (rdl(p, b, sizeof b)) { int top = 0, cur = 0; char* q = b; while ((q = strstr(q, "core "))) { q += 5; int v = atoi(q); char* dash = strchr(q, '-'); char* nl = strchr(q, '\n'); if (dash && (!nl || dash < nl)) v = atoi(dash + 1); if (v > top) top = v; }
      q = strstr(b, "AC: core "); if (q) cur = atoi(q + 9); if (top > 0 && cur > 0) { gpu_v = 100.0 * cur / top; strcpy(gpu_kind, "CLOCK"); snprintf(gpu_lbl, 40, "NOUVEAU %d/%d MHZ", cur, top); } } }
}
static uint32_t heat(double v) { return v < 50 ? dek_pal[13] : v < 80 ? dek_pal[7] : dek_pal[10]; }   // light green, yellow, light red
static void ring(int cx, int cy, int r0, int r1, double v) {   // ticked ring; fills clockwise from the top; a bright tick runs round the filled part
  double fill = v < 0 ? 0 : v > 100 ? 360 : v * 3.6; int run = v > 0 ? (int)(T * 4) % (int)(fill > 6 ? fill : 6) : -99;
  for (int d = 0; d < 360; d++) { if (d % 6 > 3) continue; double a = (d - 90) * M_PI / 180, c = cos(a), sn = sin(a);
    uint32_t col = v < 0 ? ((d + (int)(T * 6)) % 360 < 40 ? TH.dim : TH.border) : d < fill ? (abs(d - run) < 4 ? dek_pal[1] : heat(v)) : TH.border;
    for (int r = r0; r <= r1; r++) px(cx + (int)(c * r), cy + (int)(sn * r), col); }
}
static void cube(int cx, int cy, double sz, uint32_t c) {   // wireframe vector cube, perspective
  static const signed char V[8][3] = {{-1,-1,-1},{1,-1,-1},{1,1,-1},{-1,1,-1},{-1,-1,1},{1,-1,1},{1,1,1},{-1,1,1}};
  static const unsigned char E[12][2] = {{0,1},{1,2},{2,3},{3,0},{4,5},{5,6},{6,7},{7,4},{0,4},{1,5},{2,6},{3,7}};
  double a = T * 0.035, b = T * 0.022, ca = cos(a), sa = sin(a), cb = cos(b), sb = sin(b); int X[8], Y[8];
  for (int i = 0; i < 8; i++) { double x = V[i][0], y = V[i][1], z = V[i][2]; double x1 = x * ca - z * sa, z1 = x * sa + z * ca; double y1 = y * cb - z1 * sb, z2 = y * sb + z1 * cb;
    double k = sz * 3.2 / (z2 + 4.5); X[i] = cx + (int)(x1 * k); Y[i] = cy + (int)(y1 * k); }
  for (int e = 0; e < 12; e++) line(X[E[e][0]], Y[E[e][0]], X[E[e][1]], Y[E[e][1]], c);
}
static void pwned_page(void) {
  pw_read(); frame_bg(); char l[48]; gpu_disp += ((gpu_v < 0 ? 0 : gpu_v) - gpu_disp) * 0.12;   // eases up from 0 when the page opens: the ring draws itself round
  snprintf(l, 48, "%.24s", myhost); at(1, 0, l, TH.dim);
  snprintf(l, 48, "CPU %3.0f%%  RAM %.1f/%.1f GB", cpu_all, ram_used, ram_tot); at(1, 1, l, TH.text);
  if (gpu_v < 0) snprintf(l, 48, "GPU %.20s: NO LOAD SENSOR", gpu_lbl[0] ? gpu_lbl : "NONE"); else snprintf(l, 48, "GPU %3.0f%% %s  %.20s", gpu_disp, gpu_kind, gpu_lbl);
  at(1, 2, l, gpu_v < 0 ? TH.dim : heat(gpu_disp));
  int cx = SX + 164, cy = SY + 106; ring(cx, cy, 66, 74, gpu_v < 0 ? -1 : gpu_disp);
  uint32_t fc = (T / 25) & 1 ? TH.accent : TH.titlec;   /* once a second (flash-safe 12/04; was ~2/s) */ text(cx - 60, cy - 14, "PWNED", fc, 3);
  if (gpu_v >= 0) { snprintf(l, 16, "%s %.0f%%", gpu_kind, gpu_disp); text(cx - tlen(l) * 4, cy + 22, l, heat(gpu_disp), 1); }
  int bh = ncpu > 12 ? 6 : 8;   // one bar per core, left column beside the ring
  snprintf(l, 24, "%d CORES", ncpu); text(SX + 8, SY + 40, l, TH.dim, 1);
  for (int i = 0; i < ncpu && i < 16; i++) { int y = SY + 52 + i * (bh + 2), w = (int)(cpub[i] * 0.64); rect(SX + 8, y, 64, bh, TH.border); rect(SX + 8, y, w, bh, heat(cpub[i])); }
  cube(SX + 292, SY + 172, 16, TH.accent);   // the vector cube spins bottom right (Dan 12/02)
  text(SX + 292 - 4, SY + 168, "\xc2\xb5", TH.titlec, 1);
}

// ---------- pages ----------
enum { BOOT, MENU, SHOW, READY, PICK, LAN, PWN }; static int page = MENU; static long pt0, idle0; static int attract; static char status[64]; static long statusT;
static int pad[16], pad0[16], kbq[16], nkb;
static void kb(bool down, unsigned k, uint32_t ch, uint16_t m) { (void)ch; (void)m; if (down && nkb < 16) kbq[nkb++] = (int)k; }
static int pressed(int id) { return pad[id] && !pad0[id]; }
static const double DBAC[4] = {587.33, 493.88, 440.0, 523.25};
static void boot_page(void) {
  long t = T - pt0; char ram[64] = "64K RAM SYSTEM"; static long memkb = -1;
  if (memkb < 0) { FILE* f = fopen("/proc/meminfo", "r"); memkb = 0; if (f) { if (fscanf(f, "MemTotal: %ld", &memkb) != 1) memkb = 0; fclose(f); } }
  static long freekb = -1; if (freekb < 0) { FILE* f = fopen("/proc/meminfo", "r"); char l[128]; freekb = 0; if (f) { while (fgets(l, sizeof l, f)) if (sscanf(l, "MemAvailable: %ld", &freekb) == 1) break; fclose(f); } }
  if (memkb) snprintf(ram, sizeof ram, "%ldMB RAM SYSTEM  %ldMB FREE", memkb / 1024, freekb / 1024);   // fits 40 columns
  if (t < 20) { for (int i = 0; i < FW * FH; i++) fb[i] = 0; return; }
  frame_bg();
  ctext(SY + 8, "**** M.U.T.I.N.Y. DEK V0.2 ****", TH.text, 1); ctext(SY + 24, ram, TH.text, 1); at(0, 5, "READY.", TH.text);
  const char* cmd = "LOAD\"DEK\",8,1"; int typed = (int)((t - 70) / 6); if (typed < 0) typed = 0; if (typed > 13) typed = 13;
  if (t >= 70 && t < 70 + 13 * 6 && (t - 70) % 6 == 0) click();
  char b[20]; memcpy(b, cmd, typed); b[typed] = 0; at(0, 6, b, TH.text);
  if (t < 150) { cursor(typed, 6); return; }
  at(0, 8, "SEARCHING FOR DEK", TH.text);
  if (t >= 175) { at(0, 9, "LOADING", TH.text); if (t < 280) { stripes(); if (t % 3 == 0) note(2, 400 + rnd() % 3000, 40, 2, 0.12); } }
  if (t < 280) return;
  at(0, 10, "READY.", TH.text); at(0, 11, "RUN", TH.text);
  long s = t - 300; if (s < 0) { cursor(3, 11); return; }
  // sound test: D B A C, one note each half second
  char l[64]; const char* aud = getenv("DEK_AUDIO"); at(0, 13, "SOUND TEST:", TH.accent); { static const char* nn[4] = {"D", "B", "A", "C"}; int pl = (int)((T - pt0 - 300) / 25); for (int q = 0; q < 4; q++) at(12 + q * 3, 13, nn[q], q == pl ? TH.accent : TH.text); } at(0, 14, aud ? aud : "", TH.dim);
  int ni = (int)(s / 25); if (ni < 4) { if (s % 25 == 0) { note(0, DBAC[ni], 420, 0, 0.32); note(1, DBAC[ni] / 2, 420, 1, 0.25); } }
  // FSR 3.1 render test: a spinning wireframe µ cube
  const char* o = getenv("DEK_OUT"); const char* md = getenv("DEK_MODE"); snprintf(l, 64, "%s TEST: %dX%d > %s", md ? md : "FSR", FW, FH, o ? o : "PANEL"); at(0, 16, l, TH.accent);
  double a = s * 0.06, c = cos(a), sn = sin(a), cb = cos(0.5), sb = sin(0.5); int P[8][2];
  for (int i = 0; i < 8; i++) { double x = (i & 1) ? 1 : -1, y = (i & 2) ? 1 : -1, z = (i & 4) ? 1 : -1; double x1 = x * c + z * sn, z1 = -x * sn + z * c; double y1 = y * cb - z1 * sb, z2 = y * sb + z1 * cb; double k = 34 / (3.2 - z2 * 0.6); P[i][0] = SX + 250 + (int)(x1 * k); P[i][1] = SY + 150 + (int)(y1 * k); }
  static const int E[12][2] = {{0,1},{2,3},{4,5},{6,7},{0,2},{1,3},{4,6},{5,7},{0,4},{1,5},{2,6},{3,7}};
  for (int e = 0; e < 12; e++) line(P[E[e][0]][0], P[E[e][0]][1], P[E[e][1]][0], P[E[e][1]][1], e < 4 ? TH.accent : TH.text);
  chr(SX + 242, SY + 142, 0xb5, 0xffffff, 2, 0, 0);
  if (s >= 150) { page = MENU; pt0 = idle0 = T; note(0, 523.25, 120, 0, 0.3); note(1, 659.25, 160, 0, 0.25); note(2, 783.99, 220, 1, 0.3); }
}
static void menu_page(void) {
  frame_bg(); int s = TH.tscale;
  ctext(SY + 4, TH.title, TH.titlec, s); ctext(SY + 6 + 9 * s, TH.sub, TH.dim, 1);
  int y0 = (4 + (s == 2 ? 1 : 0)) * 8 + 2;
  // the list scrolls inside the rows above the footer (row 21), so items never print over the footer (Dan 12/02 "two layers")
  int vis = (21 * 8 - 2 - y0) / 9, top = sel >= vis ? sel - vis + 1 : 0; if (vis < 1) vis = 1;
  m_y0 = y0; m_top = top; m_vis = vis;
  for (int k = 0; k < 3; k++) {   // small triangles in the left margin: more items above / below
    if (top > 0) rect(SX + 3 - k, SY + y0 + 1 + k, 1 + 2 * k, 1, TH.dim);
    if (top + vis < nit) rect(SX + 3 - k, SY + y0 + (vis - 1) * 9 + 5 - k, 1 + 2 * k, 1, TH.dim); }
  for (int i = top; i < nit && i < top + vis; i++) { char l[48]; snprintf(l, 48, "%2d %-24.24s", i + 1, it[i].label); int y = SY + y0 + (i - top) * 9;
    if (i == sel) { rect(SX + 8, y - 1, 27 * 8, 10, TH.hibg); text(SX + 8, y, l, TH.hitext, 1); }
    else text(SX + 8, y, l, it[i].ok ? TH.text : TH.dim, 1); }
  // the picked item's sprite, big, in a frame on the right
  int ss = TH.sscale, bx = SX + 320 - 24 * (ss > 3 ? 3 : ss) - 14, by = SY + 44;   // below the subtitle
  int sw = 24 * (ss > 3 ? 3 : ss), sh = 21 * (ss > 3 ? 3 : ss); rect(bx - 4, by - 4, sw + 8, sh + 8, TH.dim); rect(bx - 2, by - 2, sw + 4, sh + 4, TH.screen);
  if (nit && it[sel].spr >= 0) sprite(it[sel].spr, bx, by + (int)(sin(T * 0.08) * 2), ss > 3 ? 3 : ss);
  if (nit) {   // note under the box: ONE line, never wrapped (Dan 12/02 "no line wrap, shorten words"); menu.dek notes are written to fit (11 chars)
    char ln[16]; int n = npeer > 99 ? 99 : npeer; snprintf(ln, 16, n < 10 ? "%d DAYS LATE" : "%d LATE", n);
    const char* nt = !strcmp(it[sel].cmd, "@lan") ? ln : it[sel].note[0] ? it[sel].note : (it[sel].ok ? "READY" : "NOT HERE");
    int w = (SX + 320 - (bx - 4)) / 8; char l[64]; snprintf(l, 64, "%.*s", w < 63 ? w : 63, nt); text(bx - 4, by + sh + 8, l, it[sel].ok ? TH.accent : TH.dim, 1); }
  at(1, 21, "ENTER PLAYS  TAB THEME  HOLD ESC: SHELL", TH.dim);
  char l[64], u[8]; fmt_up(myup, u);   // row 22 alternates every 4 s: the theme, then uptime + mu nodes READY for jobs (Dan 12/11)
  if ((T / (FPS * 4)) & 1) snprintf(l, 64, "UP %s READY %d/%d", u, nready, npeer); else snprintf(l, 64, "THEME: %.12s", TH.name);
  at(1, 22, l, TH.dim); lan_badge();
  if (status[0] && T - statusT < FPS * 4) at(1, 23, status, TH.accent); else cursor(1, 23);
  int tl = tlen(TH.ticker) * 8, off = (int)((T * 2) % (tl ? tl : 1)); const int ty = FH - SY - 200 >= 20 ? FH - 22 : SY + 192;   // in the bottom border, or (DEK_RES=320x200, no border) on screen row 24 under the status line
  for (int k = 0; k < 2; k++) text(SX - off + k * tl, ty, TH.ticker, TH.accent, 1);
  for (int y = ty - 2; y < ty + 10 && y < FH; y++) for (int x = 0; x < SX; x++) fb[y * FW + x] = TH.border;   // keep the ticker inside the screen width
  for (int y = ty - 2; y < ty + 10 && y < FH; y++) for (int x = SX + 320; x < FW; x++) fb[y * FW + x] = TH.border;
}
static void show_page(void) {   // the sprite show: every sprite, no glitches
  frame_bg(); ctext(SY + 4, "SPRITE SHOW", TH.titlec, 1); ctext(SY + 14, "C64 MULTICOLOUR, 24X21, FSR 3.1", TH.dim, 1);
  for (int i = 0; i < DEK_NSPR; i++) { int cx = i % 5, cy = i / 5; int x = SX + 12 + cx * 62, y = SY + 30 + cy * 56 + (int)(sin((T + i * 9) * 0.1) * 2);
    sprite(i, x, y, 2); char n[16]; snprintf(n, 16, "%.7s", dek_spr_name[i]); text(x, y + 44, n, TH.text, 1); }
}
static void ready_page(void) { frame_bg(); ctext(SY + 8, TH.title, TH.text, 1); at(0, 4, "READY.", TH.text); long t = T - pt0; if (t > 40) at(0, 5, "RUN", TH.text); cursor(t > 40 ? 3 : 0, 5); }

static void pick(void) {
  Item* x = &it[sel]; if (!x->ok) { snprintf(status, 64, "?NOT ON THIS NODE: %.20s", x->note[0] ? x->note : x->need); statusT = T; buzz(); return; }
  if (!strcmp(x->cmd, "@lan")) { page = LAN; pt0 = T; blip(); return; }
  if (!strcmp(x->cmd, "@pwned")) { page = PWN; pt0 = T; gpu_disp = 0; blip(); return; }
  FILE* f = fopen("/tmp/dek_choice", "w"); if (f) { fprintf(f, "%s\n", x->cmd); fclose(f); }
  note(0, 523.25, 90, 0, 0.3); note(1, 783.99, 140, 0, 0.25); note(2, 1046.5, 200, 1, 0.3); page = PICK; pt0 = T;
}
static void save_theme(void) { char p[300]; snprintf(p, 300, "%s/dek/os/theme.cur", home()); FILE* f = fopen(p, "w"); if (f) { fprintf(f, "%d\n", cur); fclose(f); } }

// ---------- libretro ----------
void retro_set_environment(env_t e) { env = e; }
void retro_set_video_refresh(vid_t v) { vid = v; }
void retro_set_audio_sample(void* a) { (void)a; } void retro_set_audio_sample_batch(abatch_t a) { ab = a; }
void retro_set_input_poll(poll_t p) { ip = p; } void retro_set_input_state(inst_t s) { is = s; }
void retro_init(void) { int w, h; const char* r = getenv("DEK_RES"); if (r && sscanf(r, "%dx%d", &w, &h) == 2 && w >= 320 && h >= 200 && w <= FWMAX && h <= FHMAX) { FW = w; FH = h; SX = (w - 320) / 2; SY = (h - 200) / 2; }
  const char* f = getenv("DEK_FPS"); if (f && atof(f) >= 20 && atof(f) <= 240) { DFPS = atof(f); FPS = (int)(DFPS + 0.5); } mxf = FW / 2; myf = FH / 2; } void retro_deinit(void) {} unsigned retro_api_version(void) { return 1; }
void retro_get_system_info(struct retro_system_info* i) { memset(i, 0, sizeof *i); i->library_name = "dekmenu"; i->library_version = "0.2"; i->valid_extensions = "dek"; i->need_fullpath = true; }
void retro_get_system_av_info(struct retro_system_av_info* a) { memset(a, 0, sizeof *a); a->geometry.base_width = a->geometry.max_width = FW; a->geometry.base_height = a->geometry.max_height = FH; a->geometry.aspect_ratio = (float)FW / FH; a->timing.fps = DFPS; a->timing.sample_rate = RATE; }
bool retro_load_game(const struct retro_game_info* g) {
  int fmt = 1; env(10, &fmt); struct kbcb_s k = {kb}; env(12, &k);
  const char* fp = getenv("FONT"); FILE* f = fopen(fp ? fp : "/media/mudata/mu/fsr/font8x8.bin", "rb"); if (f) { if (fread(font, 1, 768, f) != 768) memset(font, 0, sizeof font); fclose(f); }
  if (getenv("DEK_FONT")) load_psf(getenv("DEK_FONT"));   // crisp console 8x8 (cp850) over the kit font
  const char* css = getenv("DEKCSS"); if (css) { char b[1024]; snprintf(b, sizeof b, "%s", css); char* sv = 0; for (char* p = strtok_r(b, ":", &sv); p && nth < 8; p = strtok_r(0, ":", &sv)) tload(&th[nth++], p); }
  if (!nth) tdef(&th[nth++]);
  for (int i = 0; i < nth; i++) tfix(&th[i]);
  cur = getenv("DEK_THEME") ? atoi(getenv("DEK_THEME")) : 0; if (cur < 0 || cur >= nth) cur = 0;   // default theme index; theme.cur (last TAB pick) wins
  char p[300]; snprintf(p, 300, "%s/dek/os/theme.cur", home()); if ((f = fopen(p, "r"))) { if (fscanf(f, "%d", &cur) != 1 || cur < 0 || cur >= nth) cur = 0; fclose(f); }
  attract = getenv("DEK_ATTRACT") && atoi(getenv("DEK_ATTRACT")); load_items(g->path); gethostname(myhost, sizeof myhost - 1); rng ^= (unsigned)getpid() * 2654435761u;
  if (getenv("DEK_BOOT") && atoi(getenv("DEK_BOOT"))) page = BOOT; pt0 = idle0 = 0; return nit > 0;
}
void retro_run(void) {
  if (ip) ip(); memcpy(pad0, pad, sizeof pad); for (int i = 0; i < 12; i++) pad[i] = is ? is(0, 1, 0, (unsigned)i) : 0;
  int any = 0; for (int i = 0; i < 12; i++) if (pressed(i)) any = 1; if (nkb) any = 1;
  if (page == BOOT) { int c0 = cur; cur = 0; if (any && T - pt0 > 30) { cur = c0; page = MENU; pt0 = idle0 = T; } else { boot_page(); if (page == BOOT) { cur = c0; vid(fb, FW, FH, FW * 4); audio(); T++; return; } cur = c0; } }   // boot is always C64 (theme 0)
  lan_read();
  if (page == SHOW || page == READY || ((page == LAN || page == PWN) && T - pt0 > 10)) { if (any) { page = MENU; idle0 = T; blip(); any = 0; nkb = 0; } }
  if (page == MENU && is) {   // C64 mouse: hover picks the row, left click plays it
    static float sc = 0; if (!sc) { const char* o = getenv("DEK_OUT"); int ow = o ? atoi(o) : 0; sc = ow > 0 ? (float)FW / ow : 0.3f; }
    int dx = is(0, 2, 0, 0), dy = is(0, 2, 0, 1), lb = is(0, 2, 0, 2);
    if (dx || dy) { mxf += dx * sc; myf += dy * sc; if (mxf < 0) mxf = 0; if (myf < 0) myf = 0; if (mxf > FW - 1) mxf = FW - 1; if (myf > FH - 1) myf = FH - 1;
      mon = 1; mT = idle0 = T; int r = row_at((int)mxf, (int)myf); if (r >= 0 && r < nit && r != sel) { sel = r; blip(); } }
    if (lb && !mb0) { mon = 1; mT = idle0 = T; int r = row_at((int)mxf, (int)myf); if (r >= 0 && r < nit) { sel = r; pick(); } } mb0 = lb; }
  if (page == MENU) {
    if (pressed(4)) { sel = (sel + nit - 1) % nit; blip(); } if (pressed(5)) { sel = (sel + 1) % nit; blip(); }
    if (pressed(2) || pressed(6) || pressed(7)) { int d = pressed(6) ? -1 : 1; cur = (cur + nth + d) % nth; save_theme(); note(0, 330 + cur * 60, 90, 1, 0.3); gnext = T + 20; }
    for (int i = 0; i < nkb; i++) { int k = kbq[i]; if (k >= '1' && k <= '9' && k - '1' < nit) { sel = k - '1'; blip(); } if (k == 't') { cur = (cur + 1) % nth; save_theme(); } if (k == 's') { page = SHOW; pt0 = T; } if (k == 'p') { page = PWN; pt0 = T; gpu_disp = 0; } }
    if (pressed(3) || pressed(8)) pick();
    if (any) idle0 = T; if (attract && page == MENU && T - idle0 > FPS * 30) { page = SHOW; pt0 = T; }   // idle attract show only with DEK_ATTRACT=1: it overlaid and flickered on its own (Dan 12/02 CVE)
  }
  nkb = 0;
  if (page == SHOW && T - pt0 > FPS * 12) { page = READY; pt0 = T; }
  if (page == READY && T - pt0 > FPS * 3) { page = MENU; pt0 = idle0 = T; }
  if (page == MENU) { menu_page(); glitch_maybe(); arrow(); } else if (page == SHOW) show_page(); else if (page == LAN) lan_page(); else if (page == PWN) pwned_page(); else if (page == READY) { ready_page(); glitch_maybe(); }
  else if (page == PICK) { menu_page(); stripes(); char l[48]; snprintf(l, 48, "LOADING %.24s", it[sel].label); rect(SX + 8, SY + 23 * 8, 36 * 8, 8, TH.screen); at(1, 23, l, TH.accent);
    if (T - pt0 == 1 || (T - pt0) % 4 == 0) note(2, 300 + rnd() % 2000, 40, 2, 0.1); if (T - pt0 > 30) { bool b = true; env(7, &b); } }
  vid(fb, FW, FH, FW * 4); audio(); T++;
}
void retro_unload_game(void) {}
void retro_reset(void) {} unsigned retro_get_region(void) { return 1; }
void* retro_get_memory_data(unsigned i) { (void)i; return 0; } size_t retro_get_memory_size(unsigned i) { (void)i; return 0; }
size_t retro_serialize_size(void) { return 0; } bool retro_serialize(void* d, size_t s) { (void)d; (void)s; return false; } bool retro_unserialize(const void* d, size_t s) { (void)d; (void)s; return false; }
void retro_cheat_reset(void) {} void retro_cheat_set(unsigned i, bool e, const char* c) { (void)i; (void)e; (void)c; }
bool retro_load_game_special(unsigned t, const struct retro_game_info* g, size_t n_) { (void)t; (void)g; (void)n_; return false; }
void retro_set_controller_port_device(unsigned p, unsigned d) { (void)p; (void)d; }
