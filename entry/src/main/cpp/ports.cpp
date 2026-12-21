// SPDX-License-Identifier: GPL-2.0-only
#include <napi/native_api.h>
#include <cmath>
#include <cstdint>

#ifdef HARMOSAIL_NATIVE_LINUX
extern "C" int dsh_tcp_ports(int host, int guest, uint16_t *pairs, int capacity);
#endif

static napi_value tcpPorts(napi_env env, napi_callback_info info)
{
    napi_value args[2];
    size_t count = 2;
    double host, guest;
    if (napi_get_cb_info(env, info, &count, args, nullptr, nullptr) != napi_ok || count != 2 ||
        napi_get_value_double(env, args[0], &host) != napi_ok ||
        napi_get_value_double(env, args[1], &guest) != napi_ok ||
        host != std::floor(host) || guest != std::floor(guest) ||
        host < 0 || guest < 0 || host > 65535 || guest > 65535) {
        napi_throw_type_error(env, nullptr, "Expected two TCP port numbers");
        return nullptr;
    }
    uint16_t pairs[34];
#ifdef HARMOSAIL_NATIVE_LINUX
    const int length = dsh_tcp_ports(static_cast<int>(host), static_cast<int>(guest), pairs, 34);
#else
    const int length = -1;
#endif
    const int size = length < 0 ? 1 : length;
    napi_value result;
    napi_create_array_with_length(env, size, &result);
    for (int i = 0; i < size; ++i) {
        napi_value value;
        napi_create_int32(env, length < 0 ? length : pairs[i], &value);
        napi_set_element(env, result, i, value);
    }
    return result;
}

void registerPorts(napi_env env, napi_value exports)
{
    napi_property_descriptor method = {"terminalTcpPorts", nullptr, tcpPorts};
    napi_define_properties(env, exports, 1, &method);
}
