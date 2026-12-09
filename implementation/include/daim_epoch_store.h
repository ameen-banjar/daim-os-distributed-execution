#ifndef DAIM_EPOCH_STORE_H
#define DAIM_EPOCH_STORE_H

/* Durable owner epoch (v1.5.0, P3 protocol experiment E4).

   daim_epoch_store_advance(path, &epoch) is called once at node start,
   before the node learns anything or dials a peer:
     - file missing (ENOENT): first start, stored epoch taken as 0;
     - file present: its content must be one unsigned decimal number,
       optionally followed by one newline, below UINT64_MAX;
     - the new epoch is stored + 1. It is written to "<path>.tmp", which is
       fsync'ed, renamed over <path>, and the containing directory is
       fsync'ed; only then is it returned.
   Any read, parse, write, fsync or rename failure returns -1 and leaves
   *epoch_out untouched: the caller must refuse to start and must never
   fall back to a default epoch. Returns 0 on success.

   Scope: protects against epoch reuse when one node process restarts with
   its storage intact. Storage loss or corruption is detected only as far
   as the content no longer parses; a file replaced by an older valid
   number is not detected. */

#include <stdint.h>

int daim_epoch_store_advance(const char *path, uint64_t *epoch_out);

#endif
