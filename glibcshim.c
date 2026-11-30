#include <fcntl.h>
#include <stdarg.h>
#include <resolv.h>
int fcntl64(int fd, int cmd, ...) { va_list ap; va_start(ap, cmd); void *arg = va_arg(ap, void *); va_end(ap); return fcntl(fd, cmd, arg); }
int __res_init(void) { return res_init(); }
