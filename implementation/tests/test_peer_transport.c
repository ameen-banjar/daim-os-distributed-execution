#define _POSIX_C_SOURCE 200809L

/* Wire-level unit test for daim_peer_transport.c: connection setup,
   snapshot exchange, and live dissemination between two transport
   instances in one process over 127.0.0.1.

   daim_distributed_state.c is a per-process singleton (like
   daim_learning_app.c's g_app -- one node per process, by design), so a
   single test binary cannot host two independent nodes' state tables to
   verify cross-node convergence; that is exercised for real by the
   multi-process E1-E6 gate run (distributed_prototype_gate.py). This test
   verifies the transport's own responsibility: that a message sent on one
   transport is correctly framed, received, decoded, and handed to the
   apply path on the other end. */
#include "daim_distributed_state.h"
#include "daim_peer_protocol.h"
#include "daim_peer_transport.h"

#include <arpa/inet.h>
#include <assert.h>
#include <netinet/in.h>
#include <pthread.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define TRANSPORT_A_PORT 19100
#define TRANSPORT_B_PORT 19101
#define TRANSPORT_C_PORT 19102
#define TRANSPORT_D_PORT 19103
#define TRANSPORT_E_PORT 19104

struct event_log {
    pthread_mutex_t lock;
    int applied_count;
    uint64_t last_applied_origin;
    uint8_t last_applied_mac[MAC_ADDR_LEN];
    enum daim_host_apply_result last_result;
    int connected_count;
    int snapshot_events;
};

struct sender_arg {
    struct daim_peer_transport *transport;
    struct daim_host_location location;
    int sends;
};

static struct event_log g_log_a;
static struct event_log g_log_b;

static void on_apply(void *context, uint64_t from_peer_node_id,
                      const struct daim_host_location *loc, enum daim_host_apply_result result)
{
    struct event_log *log = context;
    (void)from_peer_node_id;
    pthread_mutex_lock(&log->lock);
    log->applied_count++;
    log->last_applied_origin = loc->origin_node_id;
    memcpy(log->last_applied_mac, loc->mac, MAC_ADDR_LEN);
    log->last_result = result;
    pthread_mutex_unlock(&log->lock);
}

static void on_lifecycle(void *context, const char *event_name, uint64_t peer_node_id, uint64_t detail)
{
    struct event_log *log = context;
    (void)peer_node_id;
    (void)detail;
    pthread_mutex_lock(&log->lock);
    if (strcmp(event_name, "connected") == 0) {
        log->connected_count++;
    } else if (strcmp(event_name, "snapshot_received") == 0 || strcmp(event_name, "snapshot_sent") == 0) {
        log->snapshot_events++;
    }
    pthread_mutex_unlock(&log->lock);
}

static int wait_until(int (*predicate)(void), int timeout_ms)
{
    int waited = 0;
    struct timespec pause = {0, 5000000L}; /* 5ms; usleep is not in POSIX.1-2008 */
    while (waited < timeout_ms) {
        if (predicate()) {
            return 1;
        }
        nanosleep(&pause, NULL);
        waited += 5;
    }
    return 0;
}

static int a_connected(void)
{
    int v;
    pthread_mutex_lock(&g_log_a.lock);
    v = g_log_a.connected_count;
    pthread_mutex_unlock(&g_log_a.lock);
    return v >= 1;
}

static int b_connected(void)
{
    int v;
    pthread_mutex_lock(&g_log_b.lock);
    v = g_log_b.connected_count;
    pthread_mutex_unlock(&g_log_b.lock);
    return v >= 1;
}

static int b_applied(void)
{
    int v;
    pthread_mutex_lock(&g_log_b.lock);
    v = g_log_b.applied_count;
    pthread_mutex_unlock(&g_log_b.lock);
    return v >= 1;
}

/* Minimal raw-socket peer for the deferred-update-overflow test below: it
   speaks just enough of the wire protocol (daim_peer_protocol.h's pure
   encode/decode, no sockets of its own) to complete the HELLO handshake and
   then deliberately never sends STATE_SNAPSHOT_END, holding the real
   transport under test inside exchange_snapshots()'s receive loop so
   MAX_DEFERRED_UPDATES + 1 HOST_LOCATION_UPDATE frames can be pushed at it
   while it is still "mid-setup". */
static int raw_send_frame(int fd, uint8_t message_type, uint64_t origin_node_id,
                           const uint8_t *payload, uint32_t payload_len)
{
    uint8_t buf[DAIM_PEER_HEADER_SIZE + DAIM_PEER_MAX_PAYLOAD_SIZE];
    struct daim_peer_header hdr;
    hdr.protocol_version = DAIM_PEER_PROTOCOL_VERSION;
    hdr.message_type = message_type;
    hdr.origin_node_id = origin_node_id;
    hdr.message_id = 0;
    hdr.payload_length = payload_len;
    hdr.send_time_ns = 0;
    daim_peer_encode_header(buf, &hdr);
    if (payload_len > 0) {
        memcpy(buf + DAIM_PEER_HEADER_SIZE, payload, payload_len);
    }
    return send(fd, buf, DAIM_PEER_HEADER_SIZE + payload_len, 0) ==
                   (ssize_t)(DAIM_PEER_HEADER_SIZE + payload_len)
               ? 0 : -1;
}

static int raw_recv_frame(int fd, struct daim_peer_header *hdr, uint8_t *payload_buf, size_t cap)
{
    uint8_t header_buf[DAIM_PEER_HEADER_SIZE];
    if (recv(fd, header_buf, DAIM_PEER_HEADER_SIZE, MSG_WAITALL) != DAIM_PEER_HEADER_SIZE) {
        return -1;
    }
    if (daim_peer_decode_header(header_buf, DAIM_PEER_HEADER_SIZE, hdr) != 0) {
        return -1;
    }
    if (hdr->payload_length > 0) {
        if (hdr->payload_length > cap ||
            recv(fd, payload_buf, hdr->payload_length, MSG_WAITALL) != (ssize_t)hdr->payload_length) {
            return -1;
        }
    }
    return 0;
}

static void *concurrent_sender(void *context)
{
    struct sender_arg *arg = context;
    int i;
    for (i = 0; i < arg->sends; ++i) {
        assert(daim_peer_transport_disseminate(arg->transport, &arg->location) == 1);
    }
    return NULL;
}

int main(void)
{
    struct daim_peer_transport_callbacks cb_a = {on_apply, on_lifecycle, &g_log_a};
    struct daim_peer_transport_callbacks cb_b = {on_apply, on_lifecycle, &g_log_b};
    struct daim_peer_transport *ta, *tb;
    struct daim_host_location loc;
    struct daim_peer_transport_stats stats_a, stats_b;

    pthread_mutex_init(&g_log_a.lock, NULL);
    pthread_mutex_init(&g_log_b.lock, NULL);

    /* Single shared table for this process; node_id=99 is neither peer's
       origin, so neither side's disseminated records collide with "this
       is my own state, reject the remote claim" (see daim_distributed_
       state.c's apply_locked). */
    assert(daim_host_state_init(99, 1) == 0);

    ta = daim_peer_transport_create(1, 1, TRANSPORT_A_PORT, &cb_a);
    assert(ta != NULL);
    tb = daim_peer_transport_create(2, 1, TRANSPORT_B_PORT, &cb_b);
    assert(tb != NULL);

    assert(daim_peer_transport_add_peer(ta, "127.0.0.1", TRANSPORT_B_PORT) == 0);

    assert(wait_until(a_connected, 2000));
    assert(wait_until(b_connected, 2000));

    daim_peer_transport_get_stats(ta, &stats_a);
    daim_peer_transport_get_stats(tb, &stats_b);
    assert(stats_a.active_connections == 1);
    assert(stats_b.active_connections == 1);
    assert(stats_a.configured_peers == 1);

    /* Live dissemination: A sends a record it did not necessarily learn
       itself (constructed directly, exercising the transport's own
       responsibility rather than daim_host_learn_local's). */
    memset(&loc, 0, sizeof(loc));
    loc.mac[0] = 0x00; loc.mac[5] = 0x04;
    loc.origin_node_id = 1;
    loc.owner_dpid = 101;
    loc.owner_port = 3;
    loc.owner_epoch = 1;
    loc.sequence = 1;
    loc.is_local = 1;
    loc.learned_at_ns = 12345;

    assert(daim_peer_transport_disseminate(ta, &loc) == 1);
    assert(wait_until(b_applied, 2000));

    pthread_mutex_lock(&g_log_b.lock);
    assert(g_log_b.last_applied_origin == 1);
    assert(memcmp(g_log_b.last_applied_mac, loc.mac, MAC_ADDR_LEN) == 0);
    assert(g_log_b.last_result == DAIM_HOST_APPLY_NEW || g_log_b.last_result == DAIM_HOST_APPLY_UPDATED);
    pthread_mutex_unlock(&g_log_b.lock);

    /* Multiple application threads may disseminate concurrently on the
       same TCP connection. Frames must remain serialized and decodable. */
    {
        enum { SENDERS = 4, SENDS_PER_THREAD = 25 };
        pthread_t senders[SENDERS];
        struct sender_arg args[SENDERS];
        int i;
        for (i = 0; i < SENDERS; ++i) {
            args[i].transport = ta;
            args[i].location = loc;
            args[i].location.sequence = (uint64_t)(1000 + i);
            args[i].sends = SENDS_PER_THREAD;
            assert(pthread_create(&senders[i], NULL, concurrent_sender, &args[i]) == 0);
        }
        for (i = 0; i < SENDERS; ++i) {
            assert(pthread_join(senders[i], NULL) == 0);
        }
        /* Give the receiver time to decode all frames before teardown. */
        {
            struct timespec pause = {0, 100000000L};
            nanosleep(&pause, NULL);
        }
        pthread_mutex_lock(&g_log_b.lock);
        assert(g_log_b.applied_count >= 1 + SENDERS * SENDS_PER_THREAD);
        pthread_mutex_unlock(&g_log_b.lock);
    }

    /* The record disseminated over the wire is now visible through the
       (shared, in this single-process test) state table's own lookup. */
    {
        struct daim_host_location out;
        assert(daim_host_lookup(loc.mac, &out) == 1);
        assert(out.owner_dpid == 101);
    }

    daim_peer_transport_get_stats(ta, &stats_a);
    assert(stats_a.messages_sent >= 2); /* HELLO + the disseminated update, at least */

    daim_peer_transport_destroy(ta);
    daim_peer_transport_destroy(tb);

    /* Peer-count boundary: MAX_CONFIGURED_PEERS is 31, sized for a 32-node
       full-mesh cluster (node 1 dials all 31 higher-numbered peers).
       Configuring up to the cap must succeed; the next call must fail
       cleanly (-1, no crash) rather than overflowing peers[]. Targets need
       not be reachable -- this only exercises add_peer's own bookkeeping. */
    {
        struct daim_peer_transport *tc;
        struct daim_peer_transport_stats stats_c;
        int i;

        tc = daim_peer_transport_create(3, 1, TRANSPORT_C_PORT, &cb_a);
        assert(tc != NULL);

        for (i = 0; i < 31; ++i) {
            assert(daim_peer_transport_add_peer(tc, "127.0.0.1", 20000 + i) == 0);
        }
        assert(daim_peer_transport_add_peer(tc, "127.0.0.1", 20031) == -1);

        daim_peer_transport_get_stats(tc, &stats_c);
        assert(stats_c.configured_peers == 31);

        daim_peer_transport_destroy(tc);
    }

    /* Deferred-update queue overflow: a peer that never finishes its own
       snapshot phase (never sends STATE_SNAPSHOT_END) but sends more than
       MAX_DEFERRED_UPDATES HOST_LOCATION_UPDATE frames must not have the
       overflowing update silently dropped. exchange_snapshots() aborts the
       connection instead -- verify that abort actually happens (the
       connection is torn down and the forced-reconnect stat increments)
       rather than the update vanishing with no observable effect. */
    {
        struct daim_peer_transport *td;
        struct daim_peer_transport_stats stats_d;
        struct sockaddr_in addr;
        int fd, i;
        struct timeval rcv_timeout = {2, 0};
        struct daim_peer_header hdr;
        uint8_t payload[DAIM_PEER_MAX_PAYLOAD_SIZE];
        struct daim_host_location loc;

        td = daim_peer_transport_create(4, 1, TRANSPORT_D_PORT, &cb_a);
        assert(td != NULL);

        fd = socket(AF_INET, SOCK_STREAM, 0);
        assert(fd >= 0);
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &rcv_timeout, sizeof(rcv_timeout));
        memset(&addr, 0, sizeof(addr));
        addr.sin_family = AF_INET;
        addr.sin_port = htons(TRANSPORT_D_PORT);
        inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
        assert(connect(fd, (struct sockaddr *)&addr, sizeof(addr)) == 0);

        /* HELLO handshake: td sends its HELLO first (run_connection), then
           waits to receive ours. */
        assert(raw_recv_frame(fd, &hdr, payload, sizeof(payload)) == 0);
        assert(hdr.message_type == DAIM_PEER_MSG_HELLO);
        assert(raw_send_frame(fd, DAIM_PEER_MSG_HELLO, 999, payload, 8) == 0);

        /* td now enters exchange_snapshots(): it sends us its own
           STATE_SNAPSHOT_REQUEST and starts waiting for frames. Drain that
           request (payload-less) and never answer it with our own
           STATE_SNAPSHOT_END, so td stays inside the receive loop. */
        assert(raw_recv_frame(fd, &hdr, payload, sizeof(payload)) == 0);
        assert(hdr.message_type == DAIM_PEER_MSG_STATE_SNAPSHOT_REQUEST);

        memset(&loc, 0, sizeof(loc));
        loc.mac[0] = 0x00; loc.mac[5] = 0x05;
        loc.origin_node_id = 999;
        loc.owner_dpid = 505;
        loc.owner_port = 1;
        loc.owner_epoch = 1;
        loc.sequence = 1;
        loc.is_local = 1;
        loc.learned_at_ns = 1;

        /* MAX_DEFERRED_UPDATES (16) fit in the queue; the 17th must push
           exchange_snapshots() past the bound. */
        for (i = 0; i < 17; ++i) {
            uint8_t wire[DAIM_PEER_HOST_LOCATION_WIRE_SIZE];
            loc.sequence = (uint64_t)(i + 1);
            daim_peer_encode_host_location(wire, &loc);
            assert(raw_send_frame(fd, DAIM_PEER_MSG_HOST_LOCATION_UPDATE, 999,
                                   wire, DAIM_PEER_HOST_LOCATION_WIRE_SIZE) == 0);
        }

        /* td must close the connection in response, not stay open and
           silently discard the 17th update. */
        {
            uint8_t one_byte;
            ssize_t n = recv(fd, &one_byte, 1, 0);
            assert(n == 0); /* EOF: td closed its end */
        }
        close(fd);

        {
            struct timespec pause = {0, 100000000L};
            nanosleep(&pause, NULL);
        }
        daim_peer_transport_get_stats(td, &stats_d);
        assert(stats_d.deferred_updates_overflow_forced_reconnects >= 1);
        assert(stats_d.active_connections == 0);

        daim_peer_transport_destroy(td);
    }

    /* Snapshot-to-ready window (external audit, 2026-11-29). A local learn
       that happens after this node has copied its table for a peer's
       snapshot request, but before this side's own snapshot exchange has
       finished, must still reach that peer. Before v1.4.0 the connection
       became eligible for live updates only after the whole exchange, so
       such a learn was in neither the snapshot nor the live stream. The raw
       peer below holds the transport in exactly that window: it requests
       and fully receives the snapshot, but does not yet send its own
       STATE_SNAPSHOT_END. */
    {
        struct daim_peer_transport *te;
        struct sockaddr_in addr;
        int fd, got_update = 0;
        struct timeval rcv_timeout = {2, 0};
        struct daim_peer_header hdr;
        uint8_t payload[DAIM_PEER_MAX_PAYLOAD_SIZE];
        const uint8_t window_mac[MAC_ADDR_LEN] = {0x02, 0x77, 0x00, 0x00, 0x00, 0x01};
        struct daim_host_location learned;

        te = daim_peer_transport_create(5, 1, TRANSPORT_E_PORT, &cb_a);
        assert(te != NULL);

        fd = socket(AF_INET, SOCK_STREAM, 0);
        assert(fd >= 0);
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &rcv_timeout, sizeof(rcv_timeout));
        memset(&addr, 0, sizeof(addr));
        addr.sin_family = AF_INET;
        addr.sin_port = htons(TRANSPORT_E_PORT);
        inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
        assert(connect(fd, (struct sockaddr *)&addr, sizeof(addr)) == 0);

        assert(raw_recv_frame(fd, &hdr, payload, sizeof(payload)) == 0);
        assert(hdr.message_type == DAIM_PEER_MSG_HELLO);
        assert(raw_send_frame(fd, DAIM_PEER_MSG_HELLO, 998, payload, 8) == 0);

        /* te's own snapshot request to us; leave it unanswered for now. */
        assert(raw_recv_frame(fd, &hdr, payload, sizeof(payload)) == 0);
        assert(hdr.message_type == DAIM_PEER_MSG_STATE_SNAPSHOT_REQUEST);

        /* Ask te for its snapshot and read it to the end: te's table copy
           for this peer is now taken. */
        assert(raw_send_frame(fd, DAIM_PEER_MSG_STATE_SNAPSHOT_REQUEST, 998, NULL, 0) == 0);
        for (;;) {
            assert(raw_recv_frame(fd, &hdr, payload, sizeof(payload)) == 0);
            if (hdr.message_type == DAIM_PEER_MSG_STATE_SNAPSHOT_END) {
                break;
            }
        }

        /* A local learn inside the window, disseminated as the learning
           application does. */
        assert(daim_host_learn_local(window_mac, 505, 7) != 0);
        assert(daim_host_lookup(window_mac, &learned) == 1);
        assert(daim_peer_transport_disseminate(te, &learned) == 1);

        /* The peer must receive it as a live update. */
        while (raw_recv_frame(fd, &hdr, payload, sizeof(payload)) == 0) {
            struct daim_host_location got;
            if (hdr.message_type == DAIM_PEER_MSG_HOST_LOCATION_UPDATE &&
                daim_peer_decode_host_location(payload, hdr.payload_length, &got) == 0 &&
                memcmp(got.mac, window_mac, MAC_ADDR_LEN) == 0 &&
                got.sequence == learned.sequence) {
                got_update = 1;
                break;
            }
        }
        assert(got_update);

        assert(raw_send_frame(fd, DAIM_PEER_MSG_STATE_SNAPSHOT_END, 998, NULL, 0) == 0);
        close(fd);
        daim_peer_transport_destroy(te);
    }

    return 0;
}
