#define _GNU_SOURCE
#define _LARGEFILE64_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

/*
 * sts2hide: LD_PRELOAD shim for DroidDeck's Slay the Spire 2 container.
 *
 * The container keeps Android's /data and /system visible (DroidDeck path
 * fallback). MonoMod's PlatformDetection treats "Linux with /data and
 * /system/build.prop present" as Android and PlatformTriple.CreateCurrentSystem()
 * throws NotImplementedException. Hide exactly those two probes from the
 * game process so MonoMod selects the normal Linux x86_64 path.
 */

static int debug_on(void)
{
    static int cached = -1;
    if (cached < 0)
        cached = getenv("STS2HIDE_DEBUG") != NULL;
    return cached;
}

static int hidden_path(const char *path)
{
    if (!path)
        return 0;
    size_t n = strlen(path);
    while (n > 1 && path[n - 1] == '/')
        n--;
    if (n == 5 && memcmp(path, "/data", 5) == 0)
        return 1;
    if (n == 19 && memcmp(path, "/system/build.prop", 19) == 0)
        return 1;
    return 0;
}

static void dbg(const char *sym, const char *path)
{
    if (debug_on())
        fprintf(stderr, "[sts2hide] %s(%s) -> ENOENT\n", sym, path);
}

#define GET_REAL(name) \
    static __typeof__(name) *real_##name; \
    if (!real_##name) real_##name = (__typeof__(name) *)dlsym(RTLD_NEXT, #name)

/* old glibc stat entry points, still imported by .NET's System.Native */
int __xstat64(int ver, const char *path, struct stat64 *buf)
{
    GET_REAL(__xstat64);
    if (hidden_path(path)) { dbg("__xstat64", path); errno = ENOENT; return -1; }
    return real___xstat64(ver, path, buf);
}

int __lxstat64(int ver, const char *path, struct stat64 *buf)
{
    GET_REAL(__lxstat64);
    if (hidden_path(path)) { dbg("__lxstat64", path); errno = ENOENT; return -1; }
    return real___lxstat64(ver, path, buf);
}

int __fxstat64(int ver, int fd, struct stat64 *buf)
{
    GET_REAL(__fxstat64);
    return real___fxstat64(ver, fd, buf);
}

int __fxstatat64(int ver, int dirfd, const char *path, struct stat64 *buf, int flags)
{
    GET_REAL(__fxstatat64);
    if (hidden_path(path)) { dbg("__fxstatat64", path); errno = ENOENT; return -1; }
    return real___fxstatat64(ver, dirfd, path, buf, flags);
}

int __xstat(int ver, const char *path, struct stat *buf)
{
    GET_REAL(__xstat);
    if (hidden_path(path)) { dbg("__xstat", path); errno = ENOENT; return -1; }
    return real___xstat(ver, path, buf);
}

int __lxstat(int ver, const char *path, struct stat *buf)
{
    GET_REAL(__lxstat);
    if (hidden_path(path)) { dbg("__lxstat", path); errno = ENOENT; return -1; }
    return real___lxstat(ver, path, buf);
}

int __fxstatat(int ver, int dirfd, const char *path, struct stat *buf, int flags)
{
    GET_REAL(__fxstatat);
    if (hidden_path(path)) { dbg("__fxstatat", path); errno = ENOENT; return -1; }
    return real___fxstatat(ver, dirfd, path, buf, flags);
}

/* modern glibc entry points (.NET 9+ may use these) */
int stat(const char *path, struct stat *buf)
{
    GET_REAL(stat);
    if (hidden_path(path)) { dbg("stat", path); errno = ENOENT; return -1; }
    return real_stat(path, buf);
}

int lstat(const char *path, struct stat *buf)
{
    GET_REAL(lstat);
    if (hidden_path(path)) { dbg("lstat", path); errno = ENOENT; return -1; }
    return real_lstat(path, buf);
}

int fstatat(int dirfd, const char *path, struct stat *buf, int flags)
{
    GET_REAL(fstatat);
    if (hidden_path(path)) { dbg("fstatat", path); errno = ENOENT; return -1; }
    return real_fstatat(dirfd, path, buf, flags);
}

int statx(int dirfd, const char *path, int flags, unsigned int mask, struct statx *buf)
{
    GET_REAL(statx);
    if (hidden_path(path)) { dbg("statx", path); errno = ENOENT; return -1; }
    return real_statx(dirfd, path, flags, mask, buf);
}

int __access(const char *path, int mode)
{
    GET_REAL(__access);
    if (hidden_path(path)) { dbg("__access", path); errno = ENOENT; return -1; }
    return real___access(path, mode);
}

int access(const char *path, int mode)
{
    GET_REAL(access);
    if (hidden_path(path)) { dbg("access", path); errno = ENOENT; return -1; }
    return real_access(path, mode);
}

int faccessat(int dirfd, const char *path, int mode, int flags)
{
    GET_REAL(faccessat);
    if (hidden_path(path)) { dbg("faccessat", path); errno = ENOENT; return -1; }
    return real_faccessat(dirfd, path, mode, flags);
}

int open(const char *path, int flags, ...)
{
    GET_REAL(open);
    if (hidden_path(path)) { dbg("open", path); errno = ENOENT; return -1; }
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list ap;
        va_start(ap, flags);
        mode_t mode = va_arg(ap, mode_t);
        va_end(ap);
        return real_open(path, flags, mode);
    }
    return real_open(path, flags);
}

int open64(const char *path, int flags, ...)
{
    GET_REAL(open64);
    if (hidden_path(path)) { dbg("open64", path); errno = ENOENT; return -1; }
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list ap;
        va_start(ap, flags);
        mode_t mode = va_arg(ap, mode_t);
        va_end(ap);
        return real_open64(path, flags, mode);
    }
    return real_open64(path, flags);
}