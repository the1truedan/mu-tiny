/* cs_dump.c: LD_PRELOAD shim that saves every radeon command submission (DRM_IOCTL_RADEON_CS) to $CSDUMP.
 * Dan 12/14 "go command stream dump, disaggregate mate": compare what the r600 driver sends for an OpenCL global store
 * (dropped) and a GL SSBO store (lands) on the HD 7570. Read-only: the ioctl goes through unchanged.
 * Record: "CSD1" u32 seq, u32 num_chunks, then per chunk: u32 id, u32 length_dw, length_dw * u32.
 * Chunk ids (radeon_drm.h): 1 relocs (4 dw each: handle, read_domains, write_domain, flags), 2 IB, 3 flags, 4 const IB.
 * Build: gcc -O2 -shared -fPIC -o cs_dump.so cs_dump.c -ldl */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define DRM_IOCTL_RADEON_CS 0xC0206466u   /* _IOWR('d', 0x40 + 0x26, struct drm_radeon_cs), 32 bytes */

struct drm_radeon_cs_chunk { uint32_t chunk_id, length_dw; uint64_t chunk_data; };
struct drm_radeon_cs { uint32_t num_chunks, cs_id; uint64_t chunks, gart_limit, vram_limit; };

static int (*real_ioctl)(int, unsigned long, void *);
static uint32_t seq;

int ioctl(int fd, unsigned long req, ...)
{
	va_list ap; va_start(ap, req); void *arg = va_arg(ap, void *); va_end(ap);
	if (!real_ioctl) real_ioctl = (int (*)(int, unsigned long, void *))dlsym(RTLD_NEXT, "ioctl");
	if ((uint32_t)req == DRM_IOCTL_RADEON_CS && arg) {
		const char *path = getenv("CSDUMP");
		FILE *f = path ? fopen(path, "ab") : NULL;
		if (f) {
			struct drm_radeon_cs *cs = arg; uint64_t *ptrs = (uint64_t *)(uintptr_t)cs->chunks;
			uint32_t hdr[3] = {0x31445343u /* "CSD1" */, seq++, cs->num_chunks};
			fwrite(hdr, 4, 3, f);
			for (uint32_t i = 0; i < cs->num_chunks; i++) {
				struct drm_radeon_cs_chunk *c = (struct drm_radeon_cs_chunk *)(uintptr_t)ptrs[i];
				uint32_t h[2] = {c->chunk_id, c->length_dw};
				fwrite(h, 4, 2, f);
				fwrite((void *)(uintptr_t)c->chunk_data, 4, c->length_dw, f);
			}
			fclose(f);
		}
	}
	return real_ioctl(fd, req, arg);
}
