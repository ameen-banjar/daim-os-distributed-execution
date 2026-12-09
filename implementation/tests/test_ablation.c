#define _POSIX_C_SOURCE 200809L

/* Unit tests for the v1.5.0 ablation switches (P3 protocol, experiment E1)
   and daim_host_count(). Each module reads DAIM_ABLATION at its own init or
   create, so this one process switches modes by setenv() followed by a
   fresh init. Every ablated behavior is checked against the default
   (no ablation) behavior in the same test, so a switch that silently does
   nothing, or that leaks into the default path, fails here. */
#include "daim_core.h"
#include "daim_distributed_learning_app.h"
#include "daim_distributed_state.h"
#include "daim_peer_transport.h"
#include "daim_switch_adapter.h"

#include <assert.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static uint8_t MAC_X[MAC_ADDR_LEN] = {0x02, 0, 0, 0, 0, 0x01};
static uint8_t MAC_Y[MAC_ADDR_LEN] = {0x02, 0, 0, 0, 0, 0x02};
static uint8_t TRANSIT[MAC_ADDR_LEN] = {0x02, 0, 0, 0, 0, 0x42};
static uint8_t SOMEONE[MAC_ADDR_LEN] = {0x02, 0, 0, 0, 0, 0x43};

static struct daim_host_location upd(uint64_t origin, uint64_t epoch, uint64_t seq,
                                     const uint8_t mac[MAC_ADDR_LEN], uint64_t learned_at)
{
    struct daim_host_location u;
    memset(&u, 0, sizeof(u));
    memcpy(u.mac, mac, MAC_ADDR_LEN);
    u.origin_node_id = origin;
    u.owner_dpid = 100 + origin;
    u.owner_port = 1;
    u.owner_epoch = epoch;
    u.sequence = seq;
    u.learned_at_ns = learned_at;
    return u;
}

static void set_mode(const char *mode)
{
    if (mode) {
        assert(setenv("DAIM_ABLATION", mode, 1) == 0);
    } else {
        assert(unsetenv("DAIM_ABLATION") == 0);
    }
}

static void test_count_and_default(void)
{
    struct daim_host_location u;
    set_mode(NULL);
    assert(daim_host_state_init(1, 1) == 0);
    assert(daim_host_count() == 0);
    assert(daim_host_learn_local(MAC_X, 1, 1) == 1);
    u = upd(4, 1, 5, MAC_Y, 10);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_NEW);
    assert(daim_host_count() == 2);
    /* default: duplicate and stale rejected */
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_DUPLICATE);
    u = upd(4, 1, 3, MAC_Y, 10);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_STALE_REJECTED);
    /* default: cross-origin claim rejected, whatever its timestamp */
    u = upd(5, 1, 1, MAC_Y, 999);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_OWNERSHIP_CONFLICT);
    /* "none" and an unknown value both mean the default */
    set_mode("none");
    assert(daim_host_state_init(1, 1) == 0);
    u = upd(4, 1, 5, MAC_Y, 10);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_NEW);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_DUPLICATE);
    set_mode("no_such_mode");
    assert(daim_host_state_init(1, 1) == 0);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_NEW);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_DUPLICATE);
}

static void test_a2_no_version_check(void)
{
    struct daim_host_location u, out;
    set_mode("no_version_check");
    assert(daim_host_state_init(1, 1) == 0);
    u = upd(4, 1, 5, MAC_Y, 10);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_NEW);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_UPDATED); /* duplicate applied */
    u = upd(4, 1, 2, MAC_Y, 10);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_UPDATED); /* stale applied */
    assert(daim_host_lookup(MAC_Y, &out) == 1 && out.sequence == 2);
    u = upd(4, 0, 9, MAC_Y, 10);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_UPDATED); /* older epoch applied */
    /* conflicts and self-origin claims are untouched by A2 */
    u = upd(5, 1, 1, MAC_Y, 10);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_OWNERSHIP_CONFLICT);
    u = upd(1, 1, 1, MAC_X, 10);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_INVALID);
}

static void test_a3_lww_conflict(void)
{
    struct daim_host_location u, out;
    set_mode("lww_conflict");
    assert(daim_host_state_init(1, 1) == 0);
    u = upd(4, 1, 5, MAC_Y, 100);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_NEW);
    u = upd(5, 1, 1, MAC_Y, 50); /* earlier learn loses */
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_OWNERSHIP_CONFLICT);
    assert(daim_host_lookup(MAC_Y, &out) == 1 && out.origin_node_id == 4);
    u = upd(3, 1, 1, MAC_Y, 100); /* tie, lower origin id loses */
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_OWNERSHIP_CONFLICT);
    u = upd(5, 1, 1, MAC_Y, 100); /* tie, higher origin id wins */
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_UPDATED);
    assert(daim_host_lookup(MAC_Y, &out) == 1 && out.origin_node_id == 5 && out.sequence == 1);
    u = upd(4, 1, 6, MAC_Y, 200); /* later learn wins back */
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_UPDATED);
    assert(daim_host_lookup(MAC_Y, &out) == 1 && out.origin_node_id == 4 && out.sequence == 6);
    /* same-origin ordering still applies under A3 */
    u = upd(4, 1, 2, MAC_Y, 300);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_STALE_REJECTED);
    /* a later remote claim can replace this node's own local record */
    assert(daim_host_learn_local(MAC_X, 1, 1) == 1);
    assert(daim_host_lookup(MAC_X, &out) == 1 && out.is_local == 1);
    u = upd(4, 1, 7, MAC_X, out.learned_at_ns + 1);
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_UPDATED);
    assert(daim_host_lookup(MAC_X, &out) == 1 && out.origin_node_id == 4 && out.is_local == 0);
}

static void test_a4_no_host_port_filter(void)
{
    struct daim_switch_adapter adapter;
    struct no_rule_packet_info info;
    struct daim_distributed_learning_app_stats st;
    static const uint64_t chain[4] = {1, 2, 3, 4};
    int mode;
    for (mode = 0; mode < 2; ++mode) {
        memset(&adapter, 0, sizeof(adapter));
        set_mode(mode ? "no_host_port_filter" : NULL);
        assert(daim_mock_adapter_create(&adapter) == 0);
        assert(daim_host_state_init(1, 1) == 0);
        assert(daim_distributed_learning_app_init(&adapter, 1, 101, 1, chain, 4, 2, 3, NULL) == 0);
        memset(&info, 0, sizeof(info));
        info.in_port = 2; /* inter-switch port: transit traffic */
        memcpy(info.mac_src, TRANSIT, MAC_ADDR_LEN);
        memcpy(info.mac_dst, SOMEONE, MAC_ADDR_LEN);
        (void)daim_distributed_learning_app_packet_in("s1", &info);
        daim_distributed_learning_app_stats(&st);
        assert(st.local_hosts_learned == (mode ? 1u : 0u));
        assert(daim_host_lookup(TRANSIT, NULL) == mode);
        /* freed before the next iteration re-initializes the app with a new
           adapter; nothing uses the old one in between */
        adapter.ops->destroy(&adapter);
    }
}

/* --- A1: snapshot exchange between two transports in one process --- */

struct snap_log {
    pthread_mutex_t lock;
    int snapshot_received;
};
static struct snap_log g_snap;

static void on_apply_noop(void *c, uint64_t p, const struct daim_host_location *l, enum daim_host_apply_result r)
{
    (void)c; (void)p; (void)l; (void)r;
}

static void on_lifecycle_snap(void *context, const char *event_name, uint64_t peer, uint64_t detail)
{
    struct snap_log *log = context;
    (void)peer; (void)detail;
    if (strcmp(event_name, "snapshot_received") == 0) {
        pthread_mutex_lock(&log->lock);
        log->snapshot_received++;
        pthread_mutex_unlock(&log->lock);
    }
}

static int snapshots_done(void)
{
    int v;
    pthread_mutex_lock(&g_snap.lock);
    v = g_snap.snapshot_received;
    pthread_mutex_unlock(&g_snap.lock);
    return v >= 2; /* both ends finished their exchange */
}

static void run_snapshot_pair(const char *mode, int port_a, int port_b,
                              uint64_t *sent_out, uint64_t *received_out)
{
    struct daim_peer_transport_callbacks cb = {on_apply_noop, on_lifecycle_snap, &g_snap};
    struct daim_peer_transport *ta, *tb;
    struct daim_peer_transport_stats sa, sb;
    struct daim_host_location u;
    struct timespec pause = {0, 5000000L};
    int waited = 0;

    set_mode(mode);
    pthread_mutex_lock(&g_snap.lock);
    g_snap.snapshot_received = 0;
    pthread_mutex_unlock(&g_snap.lock);
    assert(daim_host_state_init(99, 1) == 0);
    u = upd(7, 1, 1, MAC_Y, 10); /* one record in the (shared) table to export */
    assert(daim_host_apply_remote(&u) == DAIM_HOST_APPLY_NEW);

    ta = daim_peer_transport_create(1, 1, port_a, &cb);
    tb = daim_peer_transport_create(2, 1, port_b, &cb);
    assert(ta && tb);
    assert(daim_peer_transport_add_peer(ta, "127.0.0.1", port_b) == 0);
    while (!snapshots_done() && waited < 3000) {
        nanosleep(&pause, NULL);
        waited += 5;
    }
    assert(snapshots_done());
    daim_peer_transport_get_stats(ta, &sa);
    daim_peer_transport_get_stats(tb, &sb);
    *sent_out = sa.snapshot_entries_sent + sb.snapshot_entries_sent;
    *received_out = sa.snapshot_entries_received + sb.snapshot_entries_received;
    daim_peer_transport_destroy(ta);
    daim_peer_transport_destroy(tb);
}

static void test_a1_no_snapshot(void)
{
    uint64_t sent, received;
    pthread_mutex_init(&g_snap.lock, NULL);
    run_snapshot_pair(NULL, 19120, 19121, &sent, &received);
    assert(sent == 2 && received == 2); /* control: each side exports the one record */
    run_snapshot_pair("no_snapshot", 19122, 19123, &sent, &received);
    assert(sent == 0 && received == 0); /* ablated: empty snapshots */
}

int main(void)
{
    assert(daim_init() == DAIM_CORE_OK);
    test_count_and_default();
    test_a2_no_version_check();
    test_a3_lww_conflict();
    test_a4_no_host_port_filter();
    test_a1_no_snapshot();
    set_mode(NULL);
    return 0;
}
