#ifndef DAIM_ABLATION_H
#define DAIM_ABLATION_H

/* Ablation switches for the P3 strengthening experiments (protocol
   P3_STRENGTHENING_PROTOCOL.md, experiment E1), artifact v1.5.0.

   One environment variable, DAIM_ABLATION, selects at most one variant.
   Unset, empty, or "none" means no ablation: every module then behaves
   exactly as in v1.4.0. Each module reads the variable once, at its own
   init, so a running process never changes mode. An unknown value is
   treated as "none" by this parser; the Python layer refuses to start on
   an unknown value, so a typo cannot silently run the control. */

#include <stdlib.h>
#include <string.h>

enum daim_ablation {
    DAIM_ABLATION_NONE = 0,
    DAIM_ABLATION_NO_SNAPSHOT,        /* A1: empty snapshots, nothing imported */
    DAIM_ABLATION_NO_VERSION_CHECK,   /* A2: same-origin updates always applied */
    DAIM_ABLATION_LWW_CONFLICT,       /* A3: last-writer-wins on cross-origin claims */
    DAIM_ABLATION_NO_HOST_PORT_FILTER /* A4: learn sources on any ingress port */
};

static inline enum daim_ablation daim_ablation_from_env(void)
{
    const char *v = getenv("DAIM_ABLATION");
    if (!v || !*v || strcmp(v, "none") == 0) {
        return DAIM_ABLATION_NONE;
    }
    if (strcmp(v, "no_snapshot") == 0) {
        return DAIM_ABLATION_NO_SNAPSHOT;
    }
    if (strcmp(v, "no_version_check") == 0) {
        return DAIM_ABLATION_NO_VERSION_CHECK;
    }
    if (strcmp(v, "lww_conflict") == 0) {
        return DAIM_ABLATION_LWW_CONFLICT;
    }
    if (strcmp(v, "no_host_port_filter") == 0) {
        return DAIM_ABLATION_NO_HOST_PORT_FILTER;
    }
    return DAIM_ABLATION_NONE;
}

#endif
