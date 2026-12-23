/* ble_prov.c - BLE provisioning via NimBLE GATT server (see ble_prov.h). */
#include "ble_prov.h"
#include "net.h"

#include <string.h>
#include <stdio.h>
#include <stdlib.h>

#include "esp_log.h"
#include "esp_app_desc.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "host/ble_hs.h"
#include "host/util/util.h"
#include "services/gap/ble_svc_gap.h"
#include "services/gatt/ble_svc_gatt.h"
#include "os/os_mbuf.h"

#define BLE_SCAN_MAX    8
#define BLE_SSID_MAX    14     /* bytes kept per SSID in the scan JSON (fits one ATT read) */

enum {
    CHR_INFO = 1,
    CHR_CTRL,
    CHR_SCAN,
    CHR_CRED,
};

static const ble_uuid128_t s_svc_uuid = BLE_UUID128_INIT(
    0x72, 0x70, 0x33, 0x78, 0x6f, 0x62, 0x10, 0x9f,
    0x8e, 0x4d, 0x7c, 0x6b, 0x01, 0x00, 0x9a, 0x8e);
static const ble_uuid128_t s_info_uuid = BLE_UUID128_INIT(
    0x72, 0x70, 0x33, 0x78, 0x6f, 0x62, 0x10, 0x9f,
    0x8e, 0x4d, 0x7c, 0x6b, 0x02, 0x00, 0x9a, 0x8e);
static const ble_uuid128_t s_ctrl_uuid = BLE_UUID128_INIT(
    0x72, 0x70, 0x33, 0x78, 0x6f, 0x62, 0x10, 0x9f,
    0x8e, 0x4d, 0x7c, 0x6b, 0x03, 0x00, 0x9a, 0x8e);
static const ble_uuid128_t s_scan_uuid = BLE_UUID128_INIT(
    0x72, 0x70, 0x33, 0x78, 0x6f, 0x62, 0x10, 0x9f,
    0x8e, 0x4d, 0x7c, 0x6b, 0x04, 0x00, 0x9a, 0x8e);
static const ble_uuid128_t s_cred_uuid = BLE_UUID128_INIT(
    0x72, 0x70, 0x33, 0x78, 0x6f, 0x62, 0x10, 0x9f,
    0x8e, 0x4d, 0x7c, 0x6b, 0x05, 0x00, 0x9a, 0x8e);

static bool s_started;
static volatile bool s_synced;
static int s_err;
static char s_name[24];
static char s_rbuf[300];      /* GATT read staging buffer (host task only) */
static char s_wbuf[192];      /* GATT write staging buffer (host task only) */

static int chr_access(uint16_t conn_handle, uint16_t attr_handle,
                      struct ble_gatt_access_ctxt *ctxt, void *arg);

static const struct ble_gatt_svc_def s_svcs[] = {
    {
        .type = BLE_GATT_SVC_TYPE_PRIMARY,
        .uuid = &s_svc_uuid.u,
        .characteristics = (struct ble_gatt_chr_def[]) {
            {
                .uuid = &s_info_uuid.u,
                .access_cb = chr_access,
                .arg = (void *)(intptr_t)CHR_INFO,
                .flags = BLE_GATT_CHR_F_READ,
            }, {
                .uuid = &s_ctrl_uuid.u,
                .access_cb = chr_access,
                .arg = (void *)(intptr_t)CHR_CTRL,
                .flags = BLE_GATT_CHR_F_WRITE,
            }, {
                .uuid = &s_scan_uuid.u,
                .access_cb = chr_access,
                .arg = (void *)(intptr_t)CHR_SCAN,
                .flags = BLE_GATT_CHR_F_READ,
            }, {
                .uuid = &s_cred_uuid.u,
                .access_cb = chr_access,
                .arg = (void *)(intptr_t)CHR_CRED,
                .flags = BLE_GATT_CHR_F_WRITE,
            }, {
                0,
            },
        },
    },
    {
        0,
    },
};

/* ------------------------------------------------------------------ */
/* tiny JSON helpers                                                   */
/* ------------------------------------------------------------------ */
static int json_escape(char *out, size_t n, const char *s)
{
    size_t o = 0;
    for (; *s && o + 2 < n; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\') {
            out[o++] = '\\';
            out[o++] = (char)c;
        } else if (c < 0x20) {
            out[o++] = ' ';
        } else {
            out[o++] = (char)c;
        }
    }
    out[o] = 0;
    return (int)o;
}

/* find "key":"value" in a flat JSON object, unescape \\ and \" */
static bool json_get_str(const char *json, const char *key, char *out, size_t n)
{
    char pat[24];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return false;
    p += strlen(pat);
    while (*p == ' ' || *p == '\t') p++;
    if (*p != ':') return false;
    p++;
    while (*p == ' ' || *p == '\t') p++;
    if (*p != '"') return false;
    p++;
    size_t o = 0;
    while (*p && *p != '"' && o + 1 < n) {
        if (*p == '\\' && p[1]) p++;
        out[o++] = *p++;
    }
    out[o] = 0;
    return true;
}

static void build_info(char *out, size_t n)
{
    net_status_t st;
    net_get_status(&st);
    const esp_app_desc_t *app = esp_app_get_description();
    char ssid[96];
    json_escape(ssid, sizeof(ssid), st.ssid);
    snprintf(out, n,
             "{\"name\":\"%s\",\"fw\":\"%s\",\"st\":\"%s\",\"ssid\":\"%s\",\"ip\":\"%s\","
             "\"rssi\":%d,\"rsn\":%d,\"sc\":%d,\"ble\":%d}",
             s_name, app->version, net_state_name(st.state), ssid, st.ip,
             (int)st.rssi, st.fail_reason, st.scanning ? 1 : 0, st.ble_ready ? 1 : 0);
}

static void build_scan(char *out, size_t n)
{
    net_status_t st;
    net_get_status(&st);
    int p = snprintf(out, n, "{\"sc\":%d,\"l\":[", st.scanning ? 1 : 0);
    int cnt = st.ap_count;
    if (cnt > BLE_SCAN_MAX) cnt = BLE_SCAN_MAX;
    for (int i = 0; i < cnt; i++) {
        char raw[BLE_SSID_MAX + 1];
        size_t len = strlen(st.aps[i].ssid);
        if (len > BLE_SSID_MAX) {
            len = BLE_SSID_MAX;
            /* don't cut a UTF-8 sequence in half */
            while (len > 0 && ((unsigned char)st.aps[i].ssid[len] & 0xC0) == 0x80) len--;
        }
        memcpy(raw, st.aps[i].ssid, len);
        raw[len] = 0;
        char esc[BLE_SSID_MAX * 2 + 4];
        json_escape(esc, sizeof(esc), raw);
        int need = snprintf(NULL, 0, "%s[\"%s\",%d,%d]", i ? "," : "", esc,
                            (int)st.aps[i].rssi, st.aps[i].secure ? 1 : 0);
        if (p + need + 4 >= (int)n) break;
        p += snprintf(out + p, n - (size_t)p, "%s[\"%s\",%d,%d]", i ? "," : "", esc,
                      (int)st.aps[i].rssi, st.aps[i].secure ? 1 : 0);
    }
    snprintf(out + p, n - (size_t)p, "]}");
}

static int chr_access(uint16_t conn_handle, uint16_t attr_handle,
                      struct ble_gatt_access_ctxt *ctxt, void *arg)
{
    (void)conn_handle;
    (void)attr_handle;
    int which = (int)(intptr_t)arg;

    if (ctxt->op == BLE_GATT_ACCESS_OP_READ_CHR) {
        if (which == CHR_INFO) build_info(s_rbuf, sizeof(s_rbuf));
        else if (which == CHR_SCAN) build_scan(s_rbuf, sizeof(s_rbuf));
        else return BLE_ATT_ERR_UNLIKELY;
        int rc = os_mbuf_append(ctxt->om, s_rbuf, (uint16_t)strlen(s_rbuf));
        return rc == 0 ? 0 : BLE_ATT_ERR_INSUFFICIENT_RES;
    }

    if (ctxt->op == BLE_GATT_ACCESS_OP_WRITE_CHR) {
        uint16_t len = 0;
        if (ble_hs_mbuf_to_flat(ctxt->om, s_wbuf, sizeof(s_wbuf) - 1, &len) != 0) {
            return BLE_ATT_ERR_INVALID_ATTR_VALUE_LEN;
        }
        s_wbuf[len] = 0;
        if (which == CHR_CTRL) {
            if (strcmp(s_wbuf, "SCAN") == 0) {
                net_wifi_scan_start();
            } else if (strcmp(s_wbuf, "FORGET") == 0) {
                net_wifi_forget();
            }
            return 0;
        }
        if (which == CHR_CRED) {
            char ssid[NET_SSID_MAX] = { 0 }, pass[NET_PASS_MAX] = { 0 };
            if (json_get_str(s_wbuf, "ssid", ssid, sizeof(ssid))) {
                if (!json_get_str(s_wbuf, "pass", pass, sizeof(pass))) pass[0] = 0;
                net_wifi_connect(ssid, pass, true);
                return 0;
            }
            return BLE_ATT_ERR_INVALID_ATTR_VALUE_LEN;
        }
        return BLE_ATT_ERR_UNLIKELY;
    }
    return BLE_ATT_ERR_UNLIKELY;
}

/* ------------------------------------------------------------------ */
/* GAP / advertising                                                   */
/* ------------------------------------------------------------------ */
static int ble_gap_event(struct ble_gap_event *event, void *arg);

static void ble_advertise(void)
{
    struct ble_hs_adv_fields fields;
    memset(&fields, 0, sizeof(fields));
    fields.flags = BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP;
    fields.name = (uint8_t *)s_name;
    fields.name_len = (uint8_t)strlen(s_name);
    fields.name_is_complete = 1;
    int rc = ble_gap_adv_set_fields(&fields);
    if (rc != 0) return;

    struct ble_gap_adv_params params;
    memset(&params, 0, sizeof(params));
    params.conn_mode = BLE_GAP_CONN_MODE_UND;
    params.disc_mode = BLE_GAP_DISC_MODE_GEN;
    ble_gap_adv_start(BLE_OWN_ADDR_PUBLIC, NULL, BLE_HS_FOREVER, &params, ble_gap_event, NULL);
}

static int ble_gap_event(struct ble_gap_event *event, void *arg)
{
    (void)arg;
    switch (event->type) {
    case BLE_GAP_EVENT_CONNECT:
        if (event->connect.status == 0) {
            struct ble_gap_upd_params p;
            memset(&p, 0, sizeof(p));
            p.itvl_min = BLE_GAP_INITIAL_CONN_ITVL_MIN;
            p.itvl_max = BLE_GAP_INITIAL_CONN_ITVL_MAX;
            p.latency = 0;
            p.supervision_timeout = 400;
            p.min_ce_len = 0;
            p.max_ce_len = 0;
            ble_gap_update_params(event->connect.conn_handle, &p);
        } else {
            ble_advertise();
        }
        break;
    case BLE_GAP_EVENT_DISCONNECT:
        ble_advertise();
        break;
    default:
        break;
    }
    return 0;
}

static void on_sync(void)
{
    uint8_t addr_type = 0;
    ble_hs_id_infer_auto(0, &addr_type);
    s_synced = true;
    ble_advertise();
}

static void on_reset(int reason)
{
    (void)reason;
    s_synced = false;
}

static void host_task(void *param)
{
    (void)param;
    nimble_port_run();
    nimble_port_freertos_deinit();
}

void ble_prov_init(const char *name)
{
    if (s_started) return;
    s_err = 700;
    strlcpy(s_name, name, sizeof(s_name));

    esp_err_t err = nimble_port_init();
    if (err != ESP_OK) {
        s_err = 100 + (int)err;
        return;
    }

    s_err = 710;
    ble_hs_cfg.reset_cb = on_reset;
    ble_hs_cfg.sync_cb = on_sync;
    ble_hs_cfg.store_status_cb = ble_store_util_status_rr;

    s_err = 720;
    ble_svc_gap_init();
    ble_svc_gatt_init();
    ble_svc_gap_device_name_set(s_name);

    int rc = ble_gatts_count_cfg(s_svcs);
    if (rc != 0) {
        s_err = 1000 + rc;
        return;
    }
    rc = ble_gatts_add_svcs(s_svcs);
    if (rc != 0) {
        s_err = 2000 + rc;
        return;
    }

    s_err = 730;
    nimble_port_freertos_init(host_task);
    s_started = true;
    s_err = 1;   /* started, waiting for sync */
}

bool ble_prov_ready(void)
{
    return s_started && s_synced;
}

int ble_prov_err(void)
{
    if (s_started && s_synced) return 0;
    return s_err ? s_err : -1;
}
