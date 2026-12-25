/* net.c - WiFi station + TCP/UDP transport for the BOX3 dashboard.
 *
 * WiFi credentials live in NVS (namespace "box3net"), so once the device has
 * joined a network it reconnects automatically on every boot. The PC console
 * finds the device through UDP broadcast (BOX3_DISCOVER -> BOX3_HERE) and then
 * uses TCP port 8266 with the exact same line protocol as the USB serial link.
 */
#include "net.h"
#include "ble_prov.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <errno.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_mac.h"
#include "esp_app_desc.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "lwip/sockets.h"
#include "lwip/inet.h"
#include "lwip/netdb.h"

#define NVS_NS       "box3net"
#define TCP_RX_CHUNK 1024
#define NET_RETRY_MAX 5

static SemaphoreHandle_t s_lock;
static SemaphoreHandle_t s_tx_lock;
static esp_netif_t *s_netif;
static esp_timer_handle_t s_retry_timer;
static TaskHandle_t s_scan_task;
static net_rx_cb_t s_rx_cb;

static net_state_t s_state = NET_STATE_NOCONF;
static char s_ssid[NET_SSID_MAX];
static char s_pass[NET_PASS_MAX];
static char s_ip[NET_IP_MAX] = "0.0.0.0";
static int8_t s_rssi;
static int s_reason;
static int s_retry;
static bool s_has_creds;
static bool s_scanning;
static bool s_wifi_started;
static char s_ble_name[NET_BLE_NAME];

static net_ap_t s_aps[NET_AP_MAX];
static int s_ap_count;

static volatile int s_client_fd = -1;
static volatile bool s_tcp_dead;

/* ------------------------------------------------------------------ */
/* helpers                                                             */
/* ------------------------------------------------------------------ */
const char *net_state_name(net_state_t st)
{
    switch (st) {
    case NET_STATE_CONNECTING: return "connecting";
    case NET_STATE_CONNECTED:  return "connected";
    case NET_STATE_FAILED:     return "failed";
    default:                   return "noconf";
    }
}

static bool is_auth_fail(int reason)
{
    switch (reason) {
    case WIFI_REASON_MIC_FAILURE:            /* 14 */
    case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT: /* 15 */
    case WIFI_REASON_AUTH_FAIL:              /* 202 */
    case WIFI_REASON_HANDSHAKE_TIMEOUT:      /* 204 */
        return true;
    default:
        /* AUTH_EXPIRE(2), ASSOC_FAIL(203), CONNECTION_FAIL(205) and the rest are
         * treated as transient: they often happen once right after a re-config or
         * when the AP is busy, so they go through the normal retry budget */
        return false;
    }
}

static bool creds_load(char *ssid, size_t sn, char *pass, size_t pn)
{
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READONLY, &h) != ESP_OK) return false;
    size_t sl = sn, pl = pn;
    bool ok = (nvs_get_str(h, "ssid", ssid, &sl) == ESP_OK) && sl > 1 && ssid[0];
    if (ok) {
        if (nvs_get_str(h, "pass", pass, &pl) != ESP_OK) { pass[0] = 0; }
    }
    nvs_close(h);
    return ok;
}

static void creds_save(const char *ssid, const char *pass)
{
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READWRITE, &h) != ESP_OK) return;
    nvs_set_str(h, "ssid", ssid);
    nvs_set_str(h, "pass", pass ? pass : "");
    nvs_commit(h);
    nvs_close(h);
}

static void creds_erase(void)
{
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READWRITE, &h) != ESP_OK) return;
    nvs_erase_key(h, "ssid");
    nvs_erase_key(h, "pass");
    nvs_commit(h);
    nvs_close(h);
}

/* ------------------------------------------------------------------ */
/* WiFi events                                                         */
/* ------------------------------------------------------------------ */
static void retry_timer_cb(void *arg)
{
    (void)arg;
    bool go = false;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    go = s_has_creds && s_state == NET_STATE_CONNECTING && s_wifi_started;
    xSemaphoreGive(s_lock);
    if (go) esp_wifi_connect();
}

static void schedule_retry(int delay_ms)
{
    if (s_retry_timer) esp_timer_start_once(s_retry_timer, (uint64_t)delay_ms * 1000);
}

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        s_wifi_started = true;
        bool go = false;
        xSemaphoreTake(s_lock, portMAX_DELAY);
        go = s_has_creds && s_state == NET_STATE_CONNECTING;
        xSemaphoreGive(s_lock);
        if (go) esp_wifi_connect();
        return;
    }
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        const wifi_event_sta_disconnected_t *ev = (const wifi_event_sta_disconnected_t *)data;
        int reason = ev ? ev->reason : 0;
        if (reason == WIFI_REASON_ASSOC_LEAVE || reason == WIFI_REASON_STA_LEAVING) {
            /* our own esp_wifi_disconnect() (re-config or forget) */
            return;
        }
        bool retry = false;
        int delay = 1000;
        xSemaphoreTake(s_lock, portMAX_DELAY);
        s_reason = reason;
        s_rssi = 0;
        snprintf(s_ip, sizeof(s_ip), "0.0.0.0");
        if (s_has_creds && s_state != NET_STATE_NOCONF && s_state != NET_STATE_FAILED) {
            if (s_state == NET_STATE_CONNECTED) s_retry = 0;   /* link drop: fresh budget */
            if (is_auth_fail(reason)) {
                /* wrong password: stop immediately, let the UI show the error */
                s_state = NET_STATE_FAILED;
            } else {
                s_retry++;
                int limit = (reason == WIFI_REASON_NO_AP_FOUND) ? 4 : NET_RETRY_MAX;
                if (s_retry > limit) {
                    s_state = NET_STATE_FAILED;
                } else {
                    s_state = NET_STATE_CONNECTING;
                    retry = true;
                    delay = (reason == WIFI_REASON_NO_AP_FOUND) ? 2200 : 1000;
                }
            }
        }
        xSemaphoreGive(s_lock);
        if (retry) schedule_retry(delay);
        return;
    }
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        const ip_event_got_ip_t *ev = (const ip_event_got_ip_t *)data;
        wifi_ap_record_t ap;
        int8_t rssi = 0;
        if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) rssi = (int8_t)ap.rssi;
        xSemaphoreTake(s_lock, portMAX_DELAY);
        snprintf(s_ip, sizeof(s_ip), IPSTR, IP2STR(&ev->ip_info.ip));
        s_rssi = rssi;
        s_reason = 0;
        s_retry = 0;
        s_state = NET_STATE_CONNECTED;
        xSemaphoreGive(s_lock);
    }
}

/* ------------------------------------------------------------------ */
/* public: status / connect / scan                                     */
/* ------------------------------------------------------------------ */
void net_get_status(net_status_t *out)
{
    if (!out) return;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    out->state = s_state;
    memcpy(out->ssid, s_ssid, sizeof(out->ssid));
    memcpy(out->ip, s_ip, sizeof(out->ip));
    out->rssi = s_rssi;
    out->fail_reason = s_reason;
    out->has_creds = s_has_creds;
    out->scanning = s_scanning;
    out->ble_ready = ble_prov_ready();
    memcpy(out->ble_name, s_ble_name, sizeof(out->ble_name));
    out->ap_count = s_ap_count;
    if (s_ap_count > 0) memcpy(out->aps, s_aps, (size_t)s_ap_count * sizeof(net_ap_t));
    xSemaphoreGive(s_lock);
}

bool net_wifi_scan_start(void)
{
    if (!s_scan_task) return false;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    if (s_scanning) {
        xSemaphoreGive(s_lock);
        return false;
    }
    s_scanning = true;
    xSemaphoreGive(s_lock);
    xTaskNotifyGive(s_scan_task);
    return true;
}

static void apply_sta_config(const char *ssid, const char *pass)
{
    wifi_config_t wc;
    memset(&wc, 0, sizeof(wc));
    strlcpy((char *)wc.sta.ssid, ssid ? ssid : "", sizeof(wc.sta.ssid));
    strlcpy((char *)wc.sta.password, pass ? pass : "", sizeof(wc.sta.password));
    wc.sta.scan_method = WIFI_ALL_CHANNEL_SCAN;
    wc.sta.sort_method = WIFI_CONNECT_AP_BY_SIGNAL;
    wc.sta.threshold.authmode = WIFI_AUTH_OPEN;
    wc.sta.pmf_cfg.capable = true;
    wc.sta.pmf_cfg.required = false;
    esp_wifi_set_config(WIFI_IF_STA, &wc);
}

void net_wifi_connect(const char *ssid, const char *pass, bool save)
{
    if (!ssid || !ssid[0]) return;
    if (!pass) pass = "";

    if (save) creds_save(ssid, pass);

    xSemaphoreTake(s_lock, portMAX_DELAY);
    strlcpy(s_ssid, ssid, sizeof(s_ssid));
    strlcpy(s_pass, pass, sizeof(s_pass));
    s_has_creds = true;
    s_state = NET_STATE_CONNECTING;
    s_reason = 0;
    s_retry = 0;
    s_rssi = 0;
    snprintf(s_ip, sizeof(s_ip), "0.0.0.0");
    xSemaphoreGive(s_lock);

    if (s_retry_timer) esp_timer_stop(s_retry_timer);
    esp_wifi_disconnect();
    vTaskDelay(pdMS_TO_TICKS(80));
    apply_sta_config(ssid, pass);
    esp_wifi_connect();
}

void net_wifi_forget(void)
{
    if (s_retry_timer) esp_timer_stop(s_retry_timer);
    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_has_creds = false;
    s_state = NET_STATE_NOCONF;
    s_ssid[0] = 0;
    s_pass[0] = 0;
    s_reason = 0;
    s_retry = 0;
    s_rssi = 0;
    snprintf(s_ip, sizeof(s_ip), "0.0.0.0");
    xSemaphoreGive(s_lock);
    creds_erase();
    esp_wifi_disconnect();
}

/* ------------------------------------------------------------------ */
/* async scan task                                                     */
/* ------------------------------------------------------------------ */
static int ap_cmp_desc(const void *a, const void *b)
{
    const wifi_ap_record_t *x = (const wifi_ap_record_t *)a;
    const wifi_ap_record_t *y = (const wifi_ap_record_t *)b;
    return (int)y->rssi - (int)x->rssi;
}

static void scan_task(void *arg)
{
    (void)arg;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        wifi_scan_config_t sc;
        memset(&sc, 0, sizeof(sc));
        sc.show_hidden = false;
        esp_err_t err = esp_wifi_scan_start(&sc, true);
        if (err == ESP_OK) {
            uint16_t n = 0;
            esp_wifi_scan_get_ap_num(&n);
            if (n > 32) n = 32;
            wifi_ap_record_t *recs = NULL;
            if (n > 0) {
                recs = calloc(n, sizeof(wifi_ap_record_t));
                if (recs) {
                    uint16_t got = n;
                    if (esp_wifi_scan_get_ap_records(&got, recs) != ESP_OK) got = 0;
                    n = got;
                } else {
                    n = 0;
                }
            }
            if (recs && n > 1) qsort(recs, n, sizeof(wifi_ap_record_t), ap_cmp_desc);
            net_ap_t tmp[NET_AP_MAX];
            int cnt = 0;
            for (int i = 0; i < (int)n && cnt < NET_AP_MAX; i++) {
                if (!recs[i].ssid[0]) continue;
                /* drop duplicates (same SSID on 2.4G with several BSSIDs) */
                bool dup = false;
                for (int j = 0; j < cnt; j++) {
                    if (strcmp(tmp[j].ssid, (const char *)recs[i].ssid) == 0) {
                        dup = true;
                        break;
                    }
                }
                if (dup) continue;
                memset(&tmp[cnt], 0, sizeof(tmp[cnt]));
                strlcpy(tmp[cnt].ssid, (const char *)recs[i].ssid, sizeof(tmp[cnt].ssid));
                tmp[cnt].rssi = (int8_t)recs[i].rssi;
                tmp[cnt].secure = recs[i].authmode != WIFI_AUTH_OPEN;
                cnt++;
            }
            free(recs);
            esp_wifi_clear_ap_list();
            xSemaphoreTake(s_lock, portMAX_DELAY);
            /* an empty result usually means the radio was busy with a connection
             * attempt / reconnect: keep the list we already have instead of blanking it */
            if (cnt > 0) {
                s_ap_count = cnt;
                memcpy(s_aps, tmp, (size_t)cnt * sizeof(net_ap_t));
            }
            s_scanning = false;
            xSemaphoreGive(s_lock);
        } else {
            xSemaphoreTake(s_lock, portMAX_DELAY);
            s_scanning = false;
            xSemaphoreGive(s_lock);
        }
    }
}

/* ------------------------------------------------------------------ */
/* TCP server + UDP discovery                                          */
/* ------------------------------------------------------------------ */
bool net_client_connected(void)
{
    return s_client_fd >= 0 && !s_tcp_dead;
}

void net_send(const void *data, size_t len)
{
    if (!data || len == 0) return;
    if (xSemaphoreTake(s_tx_lock, pdMS_TO_TICKS(1000)) != pdTRUE) return;
    int fd = s_client_fd;
    if (fd < 0 || s_tcp_dead) {
        xSemaphoreGive(s_tx_lock);
        return;
    }
    const uint8_t *p = (const uint8_t *)data;
    size_t off = 0;
    TickType_t last_progress = xTaskGetTickCount();
    while (off < len) {
        int n = send(fd, p + off, len - off, 0);
        if (n > 0) {
            off += (size_t)n;
            last_progress = xTaskGetTickCount();
            continue;
        }
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) {
            /* TCP window / lwIP send buffer momentarily full (a 150 KB SHOT
             * frame over WiFi hits this constantly).  Retry for ~1.2 s of
             * zero progress instead of giving up after 60 ms, which used to
             * truncate the frame and close the client connection ("断链"). */
            if ((xTaskGetTickCount() - last_progress) > pdMS_TO_TICKS(1200)) {
                s_tcp_dead = true;
                break;
            }
            vTaskDelay(pdMS_TO_TICKS(2));
            continue;
        }
        s_tcp_dead = true;
        break;
    }
    xSemaphoreGive(s_tx_lock);
}

static void udp_reply(int udp, const struct sockaddr_in *from, const char *ip)
{
    const esp_app_desc_t *app = esp_app_get_description();
    char rep[160];
    int n = snprintf(rep, sizeof(rep),
                     "BOX3_HERE name=%s fw=%s ip=%s port=%d proto=1\n",
                     s_ble_name, app->version, ip, BOX3_TCP_PORT);
    sendto(udp, rep, (size_t)n, 0, (const struct sockaddr *)from, sizeof(*from));
}

static void net_task(void *arg)
{
    (void)arg;
    uint8_t *buf = malloc(TCP_RX_CHUNK);
    int srv = socket(AF_INET, SOCK_STREAM, 0);
    int udp = socket(AF_INET, SOCK_DGRAM, 0);
    int one = 1;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in a;
    memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET;
    a.sin_port = htons(BOX3_TCP_PORT);
    a.sin_addr.s_addr = htonl(INADDR_ANY);
    bind(srv, (struct sockaddr *)&a, sizeof(a));
    listen(srv, 2);
    struct sockaddr_in u;
    memset(&u, 0, sizeof(u));
    u.sin_family = AF_INET;
    u.sin_port = htons(BOX3_UDP_PORT);
    u.sin_addr.s_addr = htonl(INADDR_ANY);
    setsockopt(udp, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    bind(udp, (struct sockaddr *)&u, sizeof(u));

    int client = -1;
    for (;;) {
        if (s_tcp_dead && client >= 0) {
            xSemaphoreTake(s_tx_lock, portMAX_DELAY);
            close(client);
            if (s_client_fd == client) s_client_fd = -1;
            xSemaphoreGive(s_tx_lock);
            client = -1;
            s_tcp_dead = false;
        }
        fd_set rf;
        FD_ZERO(&rf);
        FD_SET(srv, &rf);
        FD_SET(udp, &rf);
        int maxfd = (srv > udp ? srv : udp);
        if (client >= 0) {
            FD_SET(client, &rf);
            if (client > maxfd) maxfd = client;
        }
        struct timeval tv;
        tv.tv_sec = 0;
        tv.tv_usec = 200000;
        int r = select(maxfd + 1, &rf, NULL, NULL, &tv);
        if (r <= 0) continue;

        if (FD_ISSET(udp, &rf)) {
            char q[64];
            struct sockaddr_in from;
            socklen_t fl = sizeof(from);
            int n = recvfrom(udp, q, sizeof(q) - 1, 0, (struct sockaddr *)&from, &fl);
            if (n > 0) {
                q[n] = 0;
                if (strstr(q, "BOX3_DISCOVER")) {
                    char ip[NET_IP_MAX];
                    xSemaphoreTake(s_lock, portMAX_DELAY);
                    strlcpy(ip, s_ip, sizeof(ip));
                    xSemaphoreGive(s_lock);
                    udp_reply(udp, &from, ip);
                }
            }
        }

        if (FD_ISSET(srv, &rf)) {
            struct sockaddr_in peer;
            socklen_t pl = sizeof(peer);
            int fd = accept(srv, (struct sockaddr *)&peer, &pl);
            if (fd >= 0) {
                int nd = 1;
                setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &nd, sizeof(nd));
                struct timeval stv = { 2, 0 };
                setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &stv, sizeof(stv));
                xSemaphoreTake(s_tx_lock, portMAX_DELAY);
                if (client >= 0) close(client);
                s_tcp_dead = false;
                client = fd;
                s_client_fd = fd;
                xSemaphoreGive(s_tx_lock);
            }
        }

        if (client >= 0 && FD_ISSET(client, &rf)) {
            int n = recv(client, buf, TCP_RX_CHUNK, 0);
            if (n > 0) {
                if (s_rx_cb) s_rx_cb(buf, (size_t)n);
            } else if (n == 0 || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) {
                xSemaphoreTake(s_tx_lock, portMAX_DELAY);
                close(client);
                if (s_client_fd == client) s_client_fd = -1;
                xSemaphoreGive(s_tx_lock);
                client = -1;
                s_tcp_dead = false;
            }
        }
    }
}

/* ------------------------------------------------------------------ */
/* init                                                                */
/* ------------------------------------------------------------------ */
void net_init(net_rx_cb_t rx_cb)
{
    s_rx_cb = rx_cb;
    s_lock = xSemaphoreCreateMutex();
    s_tx_lock = xSemaphoreCreateMutex();

    uint8_t mac[6] = { 0 };
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    snprintf(s_ble_name, sizeof(s_ble_name), "BOX3-%02X%02X", mac[4], mac[5]);

    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        nvs_flash_erase();
        nvs_flash_init();
    }
    esp_netif_init();
    esp_event_loop_create_default();
    s_netif = esp_netif_create_default_wifi_sta();
    (void)s_netif;

    wifi_init_config_t wcfg = WIFI_INIT_CONFIG_DEFAULT();
    esp_wifi_init(&wcfg);
    esp_wifi_set_storage(WIFI_STORAGE_RAM);
    esp_wifi_set_ps(WIFI_PS_NONE);
    esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event_handler, NULL, NULL);
    esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event_handler, NULL, NULL);

    const esp_timer_create_args_t targs = {
        .callback = retry_timer_cb,
        .name = "net_retry",
    };
    esp_timer_create(&targs, &s_retry_timer);

    char ssid[NET_SSID_MAX] = { 0 }, pass[NET_PASS_MAX] = { 0 };
    if (creds_load(ssid, sizeof(ssid), pass, sizeof(pass))) {
        strlcpy(s_ssid, ssid, sizeof(s_ssid));
        strlcpy(s_pass, pass, sizeof(s_pass));
        s_has_creds = true;
        s_state = NET_STATE_CONNECTING;
    } else {
        s_state = NET_STATE_NOCONF;
    }

    esp_wifi_set_mode(WIFI_MODE_STA);
    if (s_has_creds) apply_sta_config(s_ssid, s_pass);  /* STA_START handler calls esp_wifi_connect() */
    esp_wifi_start();

    xTaskCreate(scan_task, "net_scan", 4096, NULL, 4, &s_scan_task);
    xTaskCreate(net_task, "net_srv", 4096, NULL, 4, NULL);

    ble_prov_init(s_ble_name);
}
