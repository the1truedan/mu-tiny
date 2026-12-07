// x11_libretro.so: a libretro "core" that shows an Xvfb screen (the -fbdir XWD file) and forwards keys to xkeys. No emulator in it.
// The content file is a text file holding the shared folder's path. WSAD arrive as arrows; the game keeps its own arrow keys.
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <arpa/inet.h>
typedef int (*Env)(unsigned, void*); typedef void (*Vid)(const void*, unsigned, unsigned, size_t);
static Env env; static Vid vid; static void (*poll_)(void); static const uint32_t* X; static unsigned w = 640, h = 480, line, off; static int kf = -1; static char dir[512];
static void key(_Bool d, unsigned k, uint32_t c, uint16_t m) { char b[32]; switch (k) { case 291: k = 292; break;   /* F10 reaches the game as F11 (its resolution key); the player keeps F11 for mute */ case 'w': k = 273; break; case 's': k = 274; break; case 'd': k = 275; break; case 'a': k = 276; break; } if (kf < 0) { char p[600]; snprintf(p, 600, "%s/keys", dir); kf = open(p, O_WRONLY | O_NONBLOCK); } if (kf >= 0) { int n = snprintf(b, 32, "%u %d\n", k, d); if (write(kf, b, n) < 0) { close(kf); kf = -1; } } }
static int openx(void) { char p[600]; struct stat st; snprintf(p, 600, "%s/Xvfb_screen0", dir); int f = open(p, O_RDONLY); if (f < 0) return 0; if (fstat(f, &st) || st.st_size < 100) { close(f); return 0; } X = mmap(0, st.st_size, PROT_READ, MAP_SHARED, f, 0); close(f); if (X == MAP_FAILED) { X = 0; return 0; }
  w = ntohl(X[4]); h = ntohl(X[5]); line = ntohl(X[12]); off = ntohl(X[0]) + ntohl(X[19]) * 12; if (ntohl(X[11]) != 32 || (uint64_t)off + (uint64_t)line * h > (uint64_t)st.st_size) { fprintf(stderr, "X11CORE needs a 32 bit screen\n"); X = 0; return 0; } return 1; }
void retro_set_environment(Env e) { env = e; struct { void (*cb)(_Bool, unsigned, uint32_t, uint16_t); } k = {key}; env(12, &k); }
void retro_set_video_refresh(Vid v) { vid = v; } void retro_set_audio_sample(void* p) {} void retro_set_audio_sample_batch(void* p) {} void retro_set_input_poll(void (*p)(void)) { poll_ = p; } void retro_set_input_state(void* p) {}
void retro_init(void) { int f = 1; env(10, &f); } void retro_deinit(void) {} unsigned retro_api_version(void) { return 1; }
struct G { const char* path; const void* d; size_t n; const char* m; };
_Bool retro_load_game(const struct G* g) { size_t n = g->n < 500 ? g->n : 500; memcpy(dir, g->d, n); while (n && dir[n - 1] <= ' ') n--; dir[n] = 0; for (int i = 0; i < 600; i++) { if (openx()) return 1; usleep(100000); } return 0; }
void retro_get_system_info(void* p) {} 
struct AV { unsigned bw, bh, mw, mh; float ar; double fps, rate; };
void retro_get_system_av_info(struct AV* a) { const char* hz = getenv("CORE_HZ"); double f = hz ? atof(hz) : 60; if (f < 10 || f > 240) f = 60; *a = (struct AV){w, h, w, h, 4 / 3.f, f, 44100}; }   /* CORE_HZ=30: the player paces at 30 and leaves the CPU to the game (Dan 12/02 30 fps lock) */
static uint32_t buf[2048 * 1536];
static const uint32_t* row(unsigned y) { return (const uint32_t*)((const char*)X + off + y * line); }
static int dark(unsigned x0, unsigned y0, unsigned x1, unsigned y1) { for (unsigned y = y0; y < y1; y += 7) for (unsigned x = x0; x < x1; x += 7) if (row(y)[x] & 0xffffff) return 0; return 1; }
// A 320x200 game mode lands in the top left corner of a bigger desktop: show just that corner while the rest is black. Waits 10 frames before switching.
void retro_run(void) { static int small, cnt; poll_(); if (w > 2048 || h > 1536) return; int s = w >= 640 && h >= 400 && dark(320, 0, w, h) && dark(0, 200, 320, h) && !dark(0, 0, 320, 200); if (s != small) { if (++cnt > 10) { small = s; cnt = 0; } } else cnt = 0;
  unsigned W = small ? 320 : w, H = small ? 200 : h; for (unsigned y = 0; y < H; y++) memcpy(buf + y * W, row(y), W * 4); vid(buf, W, H, W * 4); }
void retro_reset(void) {} void retro_unload_game(void) {} 
