// SPDX-License-Identifier: GPL-2.0-only
// Included in the build copy of HarmoSail's provider.c. All accesses hold net_lock.
static uint16_t ports[17][2];

static int listen_locked(int host, int guest)
{
    struct in_addr loopback = { .s_addr = htonl(INADDR_LOOPBACK) }, target;
    inet_pton(AF_INET, "10.0.2.15", &target);
    int free_slot = -1;
    for (int i = 0; i < 17; ++i) {
        if (!ports[i][0]) {
            if (i > 0 && free_slot < 0) free_slot = i;
            continue;
        }
        if (ports[i][0] != host) continue;
        if (guest) return ports[i][1] == guest ? 0 : -2;
        if (slirp_remove_hostfwd(nat, 0, loopback, host) < 0) return -3;
        ports[i][0] = ports[i][1] = 0;
        return 0;
    }
    if (!guest) return 0;
    int slot = host == 8080 ? 0 : free_slot;
    if (slot < 0) return -4;
    if (slirp_add_hostfwd(nat, 0, loopback, host, target, guest) < 0) return -2;
    ports[slot][0] = host;
    ports[slot][1] = guest;
    return 0;
}

// (0,0) reads the current listeners. A zero guest port removes a developer rule.
API int dsh_tcp_ports(int host, int guest, uint16_t *pairs, int capacity)
{
    if (!pairs || capacity < 34 || host < 0 || host > 65535 || guest < 0 || guest > 65535 ||
        (host && host < 1024) || (!host && guest) || ((host == 8080) != (guest == 8080))) return -5;
    pthread_mutex_lock(&net_lock);
    int result = !nat ? -1 : host ? listen_locked(host, guest) : 0;
    if (result == 0) {
        for (int i = 0; i < 17; ++i) {
            if (!ports[i][0]) continue;
            pairs[result++] = ports[i][0];
            pairs[result++] = ports[i][1];
        }
    }
    pthread_mutex_unlock(&net_lock);
    return result;
}
