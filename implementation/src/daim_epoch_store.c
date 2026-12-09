#define _POSIX_C_SOURCE 200809L

#include "daim_epoch_store.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define EPOCH_FILE_MAX 32 /* 20 digits + newline, with room to detect garbage */

/* 0 and *out set on success; -1 if `buf` is not exactly digits plus an
   optional single trailing newline, or the value is UINT64_MAX or more. */
static int parse_epoch(const char *buf, size_t len, uint64_t *out)
{
    uint64_t v = 0;
    size_t i, digits = len;
    if (len > 0 && buf[len - 1] == '\n') {
        digits = len - 1;
    }
    if (digits == 0 || digits > 20) {
        return -1;
    }
    for (i = 0; i < digits; ++i) {
        unsigned d;
        if (buf[i] < '0' || buf[i] > '9') {
            return -1;
        }
        d = (unsigned)(buf[i] - '0');
        if (v > (UINT64_MAX - d) / 10) {
            return -1;
        }
        v = v * 10 + d;
    }
    if (v == UINT64_MAX) {
        return -1; /* no room for stored + 1 */
    }
    *out = v;
    return 0;
}

static int read_stored(const char *path, uint64_t *stored)
{
    char buf[EPOCH_FILE_MAX + 1];
    size_t len = 0;
    int fd = open(path, O_RDONLY);
    if (fd < 0) {
        if (errno == ENOENT) {
            *stored = 0; /* first start */
            return 0;
        }
        return -1;
    }
    for (;;) {
        ssize_t n = read(fd, buf + len, sizeof(buf) - 1 - len);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            close(fd);
            return -1;
        }
        if (n == 0) {
            break;
        }
        len += (size_t)n;
        if (len >= sizeof(buf) - 1) {
            close(fd);
            return -1; /* too long to be an epoch */
        }
    }
    close(fd);
    return parse_epoch(buf, len, stored);
}

static int fsync_parent_dir(const char *path)
{
    char dir[4096];
    const char *slash = strrchr(path, '/');
    int fd, rc;
    if (!slash) {
        strcpy(dir, ".");
    } else if (slash == path) {
        strcpy(dir, "/");
    } else {
        size_t n = (size_t)(slash - path);
        if (n >= sizeof(dir)) {
            return -1;
        }
        memcpy(dir, path, n);
        dir[n] = '\0';
    }
    fd = open(dir, O_RDONLY);
    if (fd < 0) {
        return -1;
    }
    rc = fsync(fd);
    close(fd);
    return rc == 0 ? 0 : -1;
}

static int write_durable(const char *path, uint64_t epoch)
{
    char tmp[4096];
    char text[32];
    int fd, len;
    size_t off = 0;
    if (snprintf(tmp, sizeof(tmp), "%s.tmp", path) >= (int)sizeof(tmp)) {
        return -1;
    }
    len = snprintf(text, sizeof(text), "%llu\n", (unsigned long long)epoch);
    fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) {
        return -1;
    }
    while (off < (size_t)len) {
        ssize_t n = write(fd, text + off, (size_t)len - off);
        if (n < 0) {
            if (errno == EINTR) {
                continue;
            }
            close(fd);
            unlink(tmp);
            return -1;
        }
        off += (size_t)n;
    }
    if (fsync(fd) != 0) {
        close(fd);
        unlink(tmp);
        return -1;
    }
    if (close(fd) != 0) {
        unlink(tmp);
        return -1;
    }
    if (rename(tmp, path) != 0) {
        unlink(tmp);
        return -1;
    }
    return fsync_parent_dir(path);
}

int daim_epoch_store_advance(const char *path, uint64_t *epoch_out)
{
    uint64_t stored;
    if (!path || !*path || !epoch_out) {
        return -1;
    }
    if (read_stored(path, &stored) != 0) {
        return -1;
    }
    if (write_durable(path, stored + 1) != 0) {
        return -1;
    }
    *epoch_out = stored + 1;
    return 0;
}
