/* net.h - WiFi station link, TCP/UDP transport and credential storage.
 *
 * The BOX3 talks the same line protocol over three transports:
 *   - USB Serial/JTAG (always available, fallback + flashing)
 *   - TCP  server on port BOX3_TCP_PORT (8266) once joined to a WiFi AP
 *   - UDP  discovery responder on port BOX3_UDP_PORT (8267)
 * WiFi credentials can be entered on the device touch screen or pushed over
 * BLE (see ble_prov.c) from the PC console. They are persisted in NVS.
 */
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>

#define BOX3_TCP_PORT   8266
#define BOX3_UDP_PORT   8267
#define NET_SSID_MAX    33
#define NET_PASS_MAX    65
#define NET_IP_MAX      16
#define NET_AP_MAX      12
#define NET_BLE_NAME    24

typedef enum {
    NET_STATE_NOCONF = 0,     /* no credentials saved */
    NET_STATE_CONNECTING,
    NET_STATE_CONNECTED,
    NET_STATE_FAILED,         /* wrong password / AP not found (reason in fail_reason) */
} net_state_t;

typedef struct {
    char   ssid[NET_SSID_MAX];
    int8_t rssi;
    bool   secure;
} net_ap_t;

typedef struct {
    net_state_t state;
    char        ssid[NET_SSID_MAX];   /* configured SSID */
    char        ip[NET_IP_MAX];       /* "0.0.0.0" until connected */
    int8_t      rssi;
    int         fail_reason;          /* last wifi disconnect reason code */
    bool        has_creds;
    bool        scanning;
    bool        ble_ready;
    char        ble_name[NET_BLE_NAME];
    int         ap_count;
    net_ap_t    aps[NET_AP_MAX];
} net_status_t;

typedef void (*net_rx_cb_t)(const uint8_t *data, size_t len);

/* Initialise NVS, WiFi STA, TCP/UDP servers and BLE provisioning. */
void net_init(net_rx_cb_t rx_cb);

void net_get_status(net_status_t *out);
const char *net_state_name(net_state_t st);

/* Start an asynchronous WiFi scan (result appears in net_status_t.aps). */
bool net_wifi_scan_start(void);
/* Save credentials (when save=true) and connect. */
void net_wifi_connect(const char *ssid, const char *pass, bool save);
void net_wifi_forget(void);

/* TCP transport */
bool net_client_connected(void);
void net_send(const void *data, size_t len);
