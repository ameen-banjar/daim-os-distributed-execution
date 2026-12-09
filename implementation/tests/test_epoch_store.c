#define _POSIX_C_SOURCE 200809L
#define _DARWIN_C_SOURCE /* mkdtemp on macOS; no effect on Linux */

/* Unit tests for daim_epoch_store_advance (v1.5.0, P3 E4), including every
   storage-failure path the protocol says must refuse to start: unreadable
   file, unparseable content, and a failed write. */
#include "daim_epoch_store.h"

#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static char g_dir[256];

static void path_in_dir(char *out, size_t cap, const char *name)
{
    snprintf(out, cap, "%s/%s", g_dir, name);
}

static void write_raw(const char *path, const char *text, size_t len)
{
    FILE *f = fopen(path, "wb");
    assert(f);
    assert(fwrite(text, 1, len, f) == len);
    assert(fclose(f) == 0);
}

static void read_raw(const char *path, char *buf, size_t cap)
{
    FILE *f = fopen(path, "rb");
    size_t n;
    assert(f);
    n = fread(buf, 1, cap - 1, f);
    buf[n] = '\0';
    fclose(f);
}

static void expect_refused(const char *content, size_t len)
{
    char path[512], after[64];
    uint64_t epoch = 777;
    path_in_dir(path, sizeof(path), "bad");
    write_raw(path, content, len);
    assert(daim_epoch_store_advance(path, &epoch) == -1);
    assert(epoch == 777); /* untouched: no default epoch */
    read_raw(path, after, sizeof(after));
    assert(len >= sizeof(after) - 1 || memcmp(after, content, len) == 0); /* not overwritten */
    unlink(path);
}

int main(void)
{
    char path[512], buf[64], tmp_path[600];
    uint64_t epoch = 0;
    const char *base = getenv("TMPDIR");
    snprintf(g_dir, sizeof(g_dir), "%s/daim_epoch_test_XXXXXX", base && *base ? base : "/tmp");
    assert(mkdtemp(g_dir) != NULL);
    path_in_dir(path, sizeof(path), "epoch");

    /* first start: missing file gives epoch 1, stored durably */
    assert(daim_epoch_store_advance(path, &epoch) == 0 && epoch == 1);
    read_raw(path, buf, sizeof(buf));
    assert(strcmp(buf, "1\n") == 0);
    snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", path);
    assert(access(tmp_path, F_OK) != 0); /* temporary renamed away */

    /* each restart advances by one */
    assert(daim_epoch_store_advance(path, &epoch) == 0 && epoch == 2);
    assert(daim_epoch_store_advance(path, &epoch) == 0 && epoch == 3);
    read_raw(path, buf, sizeof(buf));
    assert(strcmp(buf, "3\n") == 0);

    /* content without a trailing newline is accepted */
    write_raw(path, "41", 2);
    assert(daim_epoch_store_advance(path, &epoch) == 0 && epoch == 42);
    unlink(path);

    /* unparseable or out-of-range content: refuse, never default */
    expect_refused("", 0);
    expect_refused("\n", 1);
    expect_refused("abc\n", 4);
    expect_refused("12x\n", 4);
    expect_refused("-1\n", 3);
    expect_refused(" 5\n", 3);
    expect_refused("5\n\n", 3);
    expect_refused("18446744073709551615\n", 21); /* UINT64_MAX: no room for +1 */
    expect_refused("99999999999999999999\n", 21); /* overflow */
    expect_refused("123456789012345678901234567890123456789\n", 40); /* too long */

    /* unreadable: the path is a directory */
    {
        char dir_path[512];
        path_in_dir(dir_path, sizeof(dir_path), "is_a_dir");
        assert(mkdir(dir_path, 0755) == 0);
        epoch = 777;
        assert(daim_epoch_store_advance(dir_path, &epoch) == -1 && epoch == 777);
        rmdir(dir_path);
    }

    /* write fails: the containing directory does not exist */
    {
        char missing[512];
        path_in_dir(missing, sizeof(missing), "no_such_dir/epoch");
        epoch = 777;
        assert(daim_epoch_store_advance(missing, &epoch) == -1 && epoch == 777);
    }

    /* write fails: directory not writable (skipped as root, who bypasses modes) */
    if (geteuid() != 0) {
        char ro_dir[512], ro_path[600];
        path_in_dir(ro_dir, sizeof(ro_dir), "ro");
        assert(mkdir(ro_dir, 0755) == 0);
        snprintf(ro_path, sizeof(ro_path), "%s/epoch", ro_dir);
        write_raw(ro_path, "7\n", 2);
        assert(chmod(ro_dir, 0555) == 0);
        epoch = 777;
        assert(daim_epoch_store_advance(ro_path, &epoch) == -1 && epoch == 777);
        assert(chmod(ro_dir, 0755) == 0);
        read_raw(ro_path, buf, sizeof(buf));
        assert(strcmp(buf, "7\n") == 0); /* stored value unchanged */
        unlink(ro_path);
        rmdir(ro_dir);
    }

    /* bad arguments */
    assert(daim_epoch_store_advance(NULL, &epoch) == -1);
    assert(daim_epoch_store_advance("", &epoch) == -1);
    assert(daim_epoch_store_advance(path, NULL) == -1);

    rmdir(g_dir);
    return 0;
}
