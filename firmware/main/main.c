/* main.c - BOX3 hub firmware (v1.5.22)
 *
 * Transports (same line protocol over all of them, replies go to the most
 * recently active one):
 *   - USB Serial/JTAG (also used for flashing)
 *   - WiFi TCP server on port 8266 (UDP 8267 answers BOX3_DISCOVER)
 *   - BLE provisioning for WiFi credentials (see ble_prov.c)
 *
 * Line protocol (PC <-> BOX3), identical over USB and TCP:
 *   PC -> BOX3 : {"cpu":..} telemetry JSON, PING, VER, SHOT, WIFI, WIFI_SCAN,
 *                WB {json}, WB_BUSY, DB {json}, DB_BUSY, PAGE n, SCROLL d, KEY k0|k1|k2, TAP x y,
 *                SLEEP 0|1 (backlight off/on), SLEEP (query),
 *                VOICE_TEXT <utf8>, VOICE_SENT, VOICE_ERR <msg>
 *   BOX3 -> PC : PONG fw=.. board=.. alloc=.. mic=.. codec=.. page=.. heap=..
 *                     psram=.. wifi=.. ip=.. rssi=.. ble=.. tr=usb|tcp sleep=0|1
 *                     txf=.. txw=.. txb=.. txt=.. txus=.. txlock=..  (v1.5.20+
 *                     USB TX diagnostics: write_bytes failures, wait_tx_done
 *                     timeouts, last SHOT bytes accepted / wait result / send
 *                     time / s_tx_lock wait, all counter values accumulate
 *                     except txb/txt/txus/txlock which describe the last SHOT),
 *                SLEEP_STATE 0|1 (backlight changed by SLEEP or local key/touch wake),
 *                VER fw=.. project=.. date=.. time=.. idf=.. keys=.. net=..,
 *                WIFI state=.. ip=.. rssi=.. scan=0|1 ble=.. has=0|1 ssid=<rest>,
 *                SHOT w h bytes + raw RGB565,
 *                WB_REQ, DB_REQ, VOICE_START [doubao], AUDIO <nbytes>\n + raw mono PCM (16k s16le),
 *                VOICE_END, VOICE_CANCEL (recording discarded, e.g. page switched)
 * Buttons / touch:
 *   K0 (GPIO0, BOOT)   -> next page
 *   K2 (AW9523B P0_1)  -> previous page (same as swipe left / right arrow)
 *   K1 (AW9523B P0_0)  -> voice assistant: on the 豆包语音助手 page records for
 *                         DoubaoWork (豆包工作); on every other page it jumps to
 *                         the 腾讯语音助手 page (WorkBuddy) and starts recording;
 *                         press again to stop and send for recognition
 *   RES                -> hardware reset pin (EN), not usable as a function key
 *   touch              -> tap tabs / swipe left-right to switch pages (7 pages:
 *                         电脑监控 -> 腾讯语音助手 -> 豆包语音助手 -> 签腾讯 ->
 *                         豆包签到 -> 无线网络 -> 硬盘 -> back),
 *                         vertical swipe scrolls the 硬盘 list (5 disks per screen),
 *                         tap to talk, sync, or operate the WiFi list + keyboard
 */
/* On-board red/blue LED (AW9523B P1_1/P1_2) is kept OFF by default so the
 * back stays dark; set to 1 to restore the old blue "PC console online" LED. */
#define CONN_LED_ENABLE 0

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <math.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "freertos/queue.h"
#include "driver/usb_serial_jtag.h"
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_app_desc.h"
#include "esp_system.h"
#include "board.h"
#include "audio.h"
#include "ui.h"
#include "net.h"
#include "ble_prov.h"

#define RX_LINE_MAX 2048    /* telemetry JSON now carries a "disks" array */
#define LINK_TIMEOUT_US (6000 * 1000)  /* no line at all from the PC for 6 s -> wait screen */
#define REC_FRAME 1600          /* 100 ms @ 16 kHz mono = 3200 bytes */
#define REC_MAX_SECONDS 60      /* longest single voice recording; auto-stops here */
#define VTEXT_MAX 128

#define TR_USB 0
#define TR_TCP 1

static SemaphoreHandle_t s_lock;      /* protects shared state below */
static SemaphoreHandle_t s_tx_lock;   /* serialises writes to the active transport */
static SemaphoreHandle_t s_rx_lock;   /* serialises line assembly (USB + TCP) */
static ui_stats_t s_stats;
static uint32_t s_seq;
static int64_t s_last_rx_us;          /* last telemetry line (either transport) */
static volatile int64_t s_last_rx_usb;
static volatile int64_t s_last_rx_tcp;
static volatile bool s_shot_req;
/* TX diagnostics (reported in PONG, see handle_line): USB Serial/JTAG write
 * failures, wait_tx_done timeouts and the last screenshot's accepted bytes. */
static volatile uint32_t s_tx_fail_cnt;
static volatile uint32_t s_tx_wait_to_cnt;
static volatile uint32_t s_shot_tx_bytes;
static volatile int32_t s_shot_tx_wait;
static volatile uint32_t s_shot_tx_us;
static volatile uint32_t s_shot_lock_us;
/* Scheduled screen sleep: ui_task owns s_sleep, rx_task sets s_sleep_req,
 * input_task posts EV_WAKE on any key/touch while the backlight is off. */
static volatile bool s_sleep;
static volatile int s_sleep_req = -1;   /* -1 none, 0 wake, 1 sleep */
static bool s_board_ok;
static bool s_alloc_ok;
static uint16_t *s_fb[2];             /* double-buffered framebuffers (render while DMA sends) */
static int s_fb_idx;                  /* index of the buffer ui_frame() draws into */
static uint16_t *s_shadow;
static uint16_t *s_shot_buf;          /* screenshot snapshot, sent by shot_task */
static SemaphoreHandle_t s_shot_sem;  /* ui_task -> shot_task handoff */

/* pc -> box3, handed over to the ui task under s_lock */
static ui_wb_t s_wb_shared;
static bool s_wb_pending;
static bool s_wb_busy;
static ui_db_t s_db_shared;
static bool s_db_pending;
static bool s_db_busy;
static int s_voice_evt;                /* 0 none, 1 text, 2 sent, 3 error */
static char s_voice_msg[VTEXT_MAX];

/* input events: input_task (keys/touch) and PC debug commands -> ui_task */
enum {
    EV_PAGE_NEXT = 1,   /* K0 / swipe left / KEY k0 */
    EV_PAGE_PREV,       /* K2 / swipe right / KEY k2 */
    EV_KEY_VOICE,       /* K1 */
    EV_SWIPE_V,         /* a = +1 next disk screen / -1 previous */
    EV_TAP,             /* a = x, b = y */
    EV_PAGE,            /* a = page index (PAGE n) */
    EV_WAKE,            /* key/touch while the backlight is off: wake, swallow input */
};
typedef struct {
    uint8_t kind;
    int16_t a;
    int16_t b;
} ui_evt_t;
static QueueHandle_t s_evt_q;

/* voice session: ui_task owns the state machine, audio_task owns capture + TX */
static volatile int s_voice_state = UI_VOICE_IDLE;
static volatile ui_page_t s_voice_page = UI_PAGE_VOICE;  /* 腾讯语音 or 豆包语音 */
static volatile bool s_voice_stop_req;   /* ui_task asks audio_task to flush + send VOICE_END */
static volatile bool s_voice_stop_ack;   /* audio_task confirms VOICE_END went out */
static volatile float s_audio_level;     /* rms for the voice page bars */
static volatile int s_audio_secs;        /* recording length shown on screen */
static int16_t s_rec_buf[REC_FRAME];     /* audio_task only */
static int s_rec_n;                      /* audio_task only */

static void post_evt(uint8_t kind, int a, int b)
{
    if (!s_evt_q) return;
    ui_evt_t e = { kind, (int16_t)a, (int16_t)b };
    (void)xQueueSend(s_evt_q, &e, pdMS_TO_TICKS(20));
}

/* ------------------------------------------------------------------ */
/* tiny JSON field extractors (schema is produced by pc/pcmon.py)      */
/* ------------------------------------------------------------------ */
static const char *json_val(const char *json, const char *key)
{
    char pat[32];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return NULL;
    p += strlen(pat);
    while (*p == ' ' || *p == '\t') p++;
    if (*p != ':') return NULL;
    p++;
    while (*p == ' ' || *p == '\t') p++;
    return p;
}

static bool json_num(const char *json, const char *key, float *out)
{
    const char *p = json_val(json, key);
    if (!p) return false;
    char *end = NULL;
    double v = strtod(p, &end);
    if (end == p) return false;
    *out = (float)v;
    return true;
}

static bool json_str(const char *json, const char *key, char *out, size_t n)
{
    const char *p = json_val(json, key);
    if (!p || *p != '"') return false;
    p++;
    size_t i = 0;
    while (*p && *p != '"' && i + 1 < n) {
        if (*p == '\\' && p[1]) p++;
        out[i++] = *p++;
    }
    out[i] = 0;
    return true;
}

static int json_u8_array(const char *json, const char *key, uint8_t *out, int max)
{
    const char *p = json_val(json, key);
    if (!p || *p != '[') return 0;
    p++;
    int n = 0;
    while (*p && *p != ']' && n < max) {
        while (*p == ' ' || *p == ',' || *p == '\t') p++;
        if (*p == ']' || !*p) break;
        char *end = NULL;
        long v = strtol(p, &end, 10);
        if (end == p) break;
        out[n++] = (uint8_t)(v < 0 ? 0 : (v > 100 ? 100 : v));
        p = end;
    }
    return n;
}

static float clampf(float v, float lo, float hi)
{
    return v < lo ? lo : (v > hi ? hi : v);
}

/* parse "disks":[{"n":"C:","p":88.4,"u":822.8,"t":930.4,"r":123,"w":456}, ...] */
static int json_parse_disks(const char *json, ui_stats_t *s)
{
    const char *p = json_val(json, "disks");
    if (!p || *p != '[') return 0;
    p++;
    int n = 0;
    while (*p && n < UI_MAX_DISKS) {
        while (*p == ' ' || *p == ',' || *p == '\t') p++;
        if (*p == ']' || *p != '{') break;
        const char *start = p;
        int depth = 0;
        bool in_str = false;
        while (*p) {
            char c = *p;
            if (in_str) {
                if (c == '\\' && p[1]) { p += 2; continue; }
                if (c == '"') in_str = false;
            } else if (c == '"') {
                in_str = true;
            } else if (c == '{') {
                depth++;
            } else if (c == '}') {
                depth--;
                if (depth == 0) { p++; break; }
            }
            p++;
        }
        char obj[128];
        size_t len = (size_t)(p - start);
        if (len >= sizeof(obj)) len = sizeof(obj) - 1;
        memcpy(obj, start, len);
        obj[len] = 0;
        ui_disk_t *d = &s->disks[n];
        float v;
        if (json_str(obj, "n", d->name, sizeof(d->name)) && d->name[0]) {
            if (json_num(obj, "p", &v)) d->pct = clampf(v, 0.0f, 100.0f);
            json_num(obj, "u", &d->used_gb);
            json_num(obj, "t", &d->total_gb);
            json_num(obj, "r", &d->rd_bps);
            json_num(obj, "w", &d->wr_bps);
            if (d->rd_bps < 0.0f) d->rd_bps = 0.0f;
            if (d->wr_bps < 0.0f) d->wr_bps = 0.0f;
            n++;
        }
    }
    s->disk_count = (uint8_t)n;
    return n;
}

static bool parse_stats(const char *line, ui_stats_t *s)
{
    memset(s, 0, sizeof(*s));
    s->ctemp = -100.0f;
    s->gpu_temp = -100.0f;
    s->ram_temp = -100.0f;
    s->cpu_pwr = -100.0f;
    s->gpu_pwr = -100.0f;
    s->sys_pwr = -100.0f;
    float v;
    if (!json_num(line, "cpu", &v)) return false;
    s->cpu = clampf(v, 0.0f, 100.0f);
    s->valid = true;

    s->core_count = (uint8_t)json_u8_array(line, "cores", s->cores, UI_MAX_CORES);
    if (json_num(line, "freq", &v)) s->freq_mhz = (int)(v + 0.5f);
    if (json_num(line, "ctemp", &v)) s->ctemp = v;
    if (json_num(line, "ram", &v)) s->ram_pct = clampf(v, 0.0f, 100.0f);
    json_num(line, "ram_u", &s->ram_used_gb);
    json_num(line, "ram_t", &s->ram_total_gb);
    if (json_num(line, "rtemp", &v)) s->ram_temp = v;
    if (json_num(line, "gpu", &v)) {
        s->has_gpu = true;
        s->gpu_pct = clampf(v, 0.0f, 100.0f);
    }
    if (json_num(line, "gtemp", &v)) s->gpu_temp = v;
    json_num(line, "vram_u", &s->vram_used_gb);
    json_num(line, "vram_t", &s->vram_total_gb);
    json_str(line, "gpu_name", s->gpu_name, sizeof(s->gpu_name));
    json_num(line, "net_rx", &s->net_rx_bps);
    json_num(line, "net_tx", &s->net_tx_bps);
    if (json_num(line, "cpup", &v)) s->cpu_pwr = v;
    if (json_num(line, "gpup", &v)) s->gpu_pwr = v;
    if (json_num(line, "pwr", &v)) s->sys_pwr = v;
    if (json_num(line, "disk", &v)) s->disk_pct = clampf(v, 0.0f, 100.0f);
    json_num(line, "disk_u", &s->disk_used_gb);
    json_num(line, "disk_t", &s->disk_total_gb);
    json_parse_disks(line, s);
    if (json_num(line, "up", &v) && v > 0.0f) s->uptime_s = (uint32_t)v;
    json_str(line, "host", s->host, sizeof(s->host));
    return true;
}

static void handle_wb(const char *json)
{
    ui_wb_t wb;
    memset(&wb, 0, sizeof(wb));
    wb.valid = true;
    float v;
    if (json_num(json, "valid", &v)) wb.valid = v > 0.5f;
    wb.ok = json_num(json, "ok", &v) && v > 0.5f;
    json_num(json, "bal", &wb.bal);
    json_num(json, "tot", &wb.tot);
    if (json_num(json, "streak", &v)) wb.streak = (int)(v + 0.5f);
    if (json_num(json, "daily", &v)) wb.daily = (int)(v + 0.5f);
    if (json_num(json, "earned", &v)) wb.earned = (int)(v + 0.5f);
    if (json_num(json, "days", &v)) wb.days = (int)(v + 0.5f);
    if (json_num(json, "today", &v)) wb.today = v > 0.5f;
    if (json_num(json, "checked", &v)) wb.checked_now = v > 0.5f;
    json_str(json, "status", wb.status, sizeof(wb.status));
    json_str(json, "upd", wb.upd, sizeof(wb.upd));
    wb.loading = false;

    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_wb_shared = wb;
    s_wb_pending = true;
    s_wb_busy = false;
    xSemaphoreGive(s_lock);
}

static void handle_db(const char *json)
{
    ui_db_t db;
    memset(&db, 0, sizeof(db));
    db.valid = true;
    float v;
    if (json_num(json, "valid", &v)) db.valid = v > 0.5f;
    db.ok = json_num(json, "ok", &v) && v > 0.5f;
    if (json_num(json, "daily", &v)) db.daily = (int)(v + 0.5f);
    if (json_num(json, "earned", &v)) db.earned = (int)(v + 0.5f);
    if (json_num(json, "total", &v)) db.total = (int)(v + 0.5f);
    if (json_num(json, "plan", &v)) db.plan = (int)(v + 0.5f);
    if (json_num(json, "gift", &v)) db.gift = (int)(v + 0.5f);
    if (json_num(json, "today", &v)) db.today = v > 0.5f;
    if (json_num(json, "checked", &v)) db.checked_now = v > 0.5f;
    json_str(json, "status", db.status, sizeof(db.status));
    json_str(json, "upd", db.upd, sizeof(db.upd));
    db.loading = false;

    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_db_shared = db;
    s_db_pending = true;
    s_db_busy = false;
    xSemaphoreGive(s_lock);
}

/* ------------------------------------------------------------------ */
/* transports: USB serial / WiFi TCP                                   */
/* ------------------------------------------------------------------ */
static bool usb_alive(int64_t now)
{
    return s_last_rx_usb > 0 && (now - s_last_rx_usb) < LINK_TIMEOUT_US;
}

static bool tcp_alive(int64_t now)
{
    return net_client_connected() && s_last_rx_tcp > 0 &&
           (now - s_last_rx_tcp) < LINK_TIMEOUT_US;
}

/* Replies go to whichever transport the PC talked to most recently; when
 * neither has sent anything yet prefer TCP if a client is connected. */
static int active_tr(void)
{
    int64_t now = esp_timer_get_time();
    bool u = usb_alive(now);
    bool t = tcp_alive(now);
    if (u && t) return s_last_rx_tcp > s_last_rx_usb ? TR_TCP : TR_USB;
    if (t) return TR_TCP;
    if (u) return TR_USB;
    if (net_client_connected()) return TR_TCP;
    return TR_USB;
}

static size_t tx_raw(int tr, const void *data, size_t len)
{
    if (tr == TR_TCP) {
        net_send(data, len);
        return len;
    }
    const uint8_t *p = (const uint8_t *)data;
    size_t done = 0;
    while (len > 0) {
        size_t chunk = len > 2048 ? 2048 : len;
        int w = usb_serial_jtag_write_bytes(p, chunk, pdMS_TO_TICKS(500));
        if (w <= 0) { s_tx_fail_cnt++; break; }
        p += w;
        len -= (size_t)w;
        done += (size_t)w;
    }
    return done;
}

static void send_line(const char *s)
{
    int tr = active_tr();
    xSemaphoreTake(s_tx_lock, portMAX_DELAY);
    tx_raw(tr, s, strlen(s));
    xSemaphoreGive(s_tx_lock);
}

static void send_audio_frame(const int16_t *samples, int n)
{
    int tr = active_tr();
    char hdr[32];
    int hn = snprintf(hdr, sizeof(hdr), "AUDIO %d\n", n * 2);
    xSemaphoreTake(s_tx_lock, portMAX_DELAY);
    tx_raw(tr, hdr, (size_t)hn);
    tx_raw(tr, samples, (size_t)n * sizeof(int16_t));
    xSemaphoreGive(s_tx_lock);
}

static void send_screenshot(const uint16_t *fb)
{
    int tr = active_tr();
    int64_t tl = esp_timer_get_time();
    xSemaphoreTake(s_tx_lock, portMAX_DELAY);
    s_shot_lock_us = (uint32_t)(esp_timer_get_time() - tl);
    int64_t t0 = esp_timer_get_time();
    char hdr[64];
    int n = snprintf(hdr, sizeof(hdr), "SHOT %d %d %d\n", UI_W, UI_H, UI_W * UI_H * 2);
    size_t sent = tx_raw(tr, hdr, (size_t)n);
    sent += tx_raw(tr, fb, (size_t)UI_W * UI_H * 2);
    if (tr == TR_USB) {
        esp_err_t wr = usb_serial_jtag_wait_tx_done(pdMS_TO_TICKS(5000));
        if (wr != ESP_OK) s_tx_wait_to_cnt++;
        s_shot_tx_bytes = (uint32_t)sent;
        s_shot_tx_wait = (int32_t)wr;
        s_shot_tx_us = (uint32_t)(esp_timer_get_time() - t0);
    }
    xSemaphoreGive(s_tx_lock);
}

/* Screenshot transport runs in its own task: sending 153,600 bytes takes
 * 200 ms (USB) to 700 ms (WiFi), so it must never block the UI loop. */
static void shot_task(void *arg)
{
    (void)arg;
    for (;;) {
        if (xSemaphoreTake(s_shot_sem, portMAX_DELAY) != pdTRUE) continue;
        if (!s_shot_buf) continue;
        /* never interleave a 153 KB burst with live voice streaming: drop the
         * request instead of stalling and then corrupting the audio stream */
        if (s_voice_state == UI_VOICE_LISTENING) continue;
        send_screenshot(s_shot_buf);
    }
}

static void handle_line(char *line)
{
    /* Any line from the PC proves the console is still alive: PING / WIFI /
     * PAGE ... keep the link connected between telemetry frames (a paused
     * stream or a slow screenshot must not make the device show "等待电脑连接"). */
    int64_t now_us = esp_timer_get_time();
    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_last_rx_us = now_us;
    xSemaphoreGive(s_lock);

    if (strncmp(line, "PING", 4) == 0) {
        const esp_app_desc_t *app = esp_app_get_description();
        net_status_t ns;
        net_get_status(&ns);
        char msg[320];
        snprintf(msg, sizeof(msg),
                 "PONG fw=%s board=%d alloc=%d mic=%d codec=0x%02x page=%d heap=%u psram=%u"
                 " wifi=%s ip=%s rssi=%d ble=%s bleerr=%d tr=%s sleep=%d"
                 " txf=%u txw=%u txb=%u txt=%d txus=%u txlock=%u\n",
                 app->version, s_board_ok ? 1 : 0, s_alloc_ok ? 1 : 0,
                 audio_available() ? 1 : 0, (unsigned)audio_codec_addr(),
                 (int)ui_get_page(),
                 (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
                 (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
                 net_state_name(ns.state), ns.ip, (int)ns.rssi, ns.ble_name, ble_prov_err(),
                 active_tr() == TR_TCP ? "tcp" : "usb", s_sleep ? 1 : 0,
                 (unsigned)s_tx_fail_cnt, (unsigned)s_tx_wait_to_cnt,
                 (unsigned)s_shot_tx_bytes, (int)s_shot_tx_wait,
                 (unsigned)s_shot_tx_us, (unsigned)s_shot_lock_us);
        send_line(msg);
    } else if (strncmp(line, "VER", 3) == 0 && (line[3] == 0 || line[3] == ' ')) {
        const esp_app_desc_t *app = esp_app_get_description();
        char date[24], tim[24], idf[48];
        size_t i;
        for (i = 0; i < sizeof(date) - 1 && app->date[i]; i++)
            date[i] = app->date[i] == ' ' ? '_' : app->date[i];
        date[i] = 0;
        for (i = 0; i < sizeof(tim) - 1 && app->time[i]; i++)
            tim[i] = app->time[i] == ' ' ? '_' : app->time[i];
        tim[i] = 0;
        for (i = 0; i < sizeof(idf) - 1 && app->idf_ver[i]; i++)
            idf[i] = app->idf_ver[i] == ' ' ? '_' : app->idf_ver[i];
        idf[i] = 0;
        char msg[256];
        snprintf(msg, sizeof(msg),
                 "VER fw=%s project=%s date=%s time=%s idf=%s keys=K0:NEXT,K1:VOICE,K2:PREV net=wifi+ble\n",
                 app->version, app->project_name, date, tim, idf);
        send_line(msg);
    } else if (strncmp(line, "REBOOT", 6) == 0) {
        esp_restart();
    } else if (strncmp(line, "WIFI_SCAN", 9) == 0) {
        net_wifi_scan_start();
    } else if (strncmp(line, "WIFI", 4) == 0 && (line[4] == 0 || line[4] == ' ')) {
        net_status_t ns;
        net_get_status(&ns);
        char msg[256];
        /* ssid is last on the line because it may contain spaces */
        snprintf(msg, sizeof(msg),
                 "WIFI state=%s ip=%s rssi=%d scan=%d ble=%s has=%d ap=%d rsn=%d ssid=%s\n",
                 net_state_name(ns.state), ns.ip, (int)ns.rssi, ns.scanning ? 1 : 0,
                 ns.ble_name, ns.has_creds ? 1 : 0, ns.ap_count, (int)ns.fail_reason, ns.ssid);
        send_line(msg);
    } else if (strncmp(line, "TAP ", 4) == 0) {
        int tx = 0, ty = 0;
        if (sscanf(line + 4, "%d %d", &tx, &ty) == 2) post_evt(EV_TAP, tx, ty);
    } else if (strncmp(line, "SHOT", 4) == 0) {
        s_shot_req = true;
    } else if (strncmp(line, "SLEEP", 5) == 0 && (line[5] == 0 || line[5] == ' ')) {
        if (line[5] == 0) {
            /* query: report current backlight state */
            char msg[32];
            snprintf(msg, sizeof(msg), "SLEEP_STATE %d\n", s_sleep ? 1 : 0);
            send_line(msg);
        } else {
            /* ui_task applies the change and acknowledges with SLEEP_STATE */
            s_sleep_req = atoi(line + 6) ? 1 : 0;
        }
    } else if (strncmp(line, "WB ", 3) == 0) {
        handle_wb(line + 3);
    } else if (strncmp(line, "WB_BUSY", 7) == 0) {
        xSemaphoreTake(s_lock, portMAX_DELAY);
        s_wb_busy = true;
        xSemaphoreGive(s_lock);
    } else if (strncmp(line, "DB ", 3) == 0) {
        handle_db(line + 3);
    } else if (strncmp(line, "DB_BUSY", 7) == 0) {
        xSemaphoreTake(s_lock, portMAX_DELAY);
        s_db_busy = true;
        xSemaphoreGive(s_lock);
    } else if (strncmp(line, "PAGE ", 5) == 0) {
        int p = atoi(line + 5);
        if (p >= 0 && p < (int)UI_PAGE_COUNT) post_evt(EV_PAGE, p, 0);
    } else if (strncmp(line, "SCROLL ", 7) == 0) {
        int d = atoi(line + 7);
        if (d != 0) post_evt(EV_SWIPE_V, d < 0 ? -1 : 1, 0);
    } else if (strncmp(line, "TOUCH", 5) == 0) {
        uint8_t b[28] = { 0 };
        bool ok = s_board_ok && board_touch_dump(b);
        uint8_t info[16] = { 0 }, id[8] = { 0 };
        if (s_board_ok) {
            board_touch_info(info);
            board_touch_id(id);
        }
        int x = -1, y = -1;
        bool down = s_board_ok && board_touch_read(&x, &y);
        char msg[240];
        int p = snprintf(msg, sizeof(msg), "TOUCH ok=%d down=%d x=%d y=%d raw=",
                         ok ? 1 : 0, down ? 1 : 0, x, y);
        for (int i = 0; i < 12 && p < (int)sizeof(msg) - 4; i++)
            p += snprintf(msg + p, sizeof(msg) - (size_t)p, "%02X", b[i]);
        p += snprintf(msg + p, sizeof(msg) - (size_t)p, " now=");
        for (int i = 0; i < 8 && p < (int)sizeof(msg) - 4; i++)
            p += snprintf(msg + p, sizeof(msg) - (size_t)p, "%02X", info[i]);
        p += snprintf(msg + p, sizeof(msg) - (size_t)p, " id=");
        for (int i = 0; i < 8 && p < (int)sizeof(msg) - 4; i++)
            p += snprintf(msg + p, sizeof(msg) - (size_t)p, "%02X", id[i]);
        snprintf(msg + p, sizeof(msg) - (size_t)p, "\n");
        send_line(msg);
    } else if (strncmp(line, "KEY ", 4) == 0) {
        uint32_t m = 0;
        const char *k = line + 4;
        if (strstr(k, "k0") || strstr(k, "K0")) m |= BOARD_KEY_K0;
        if (strstr(k, "k1") || strstr(k, "K1")) m |= BOARD_KEY_K1;
        if (strstr(k, "k2") || strstr(k, "K2")) m |= BOARD_KEY_K2;
        if (m) {
            if (m & BOARD_KEY_K0) post_evt(EV_PAGE_NEXT, 0, 0);
            if (m & BOARD_KEY_K1) post_evt(EV_KEY_VOICE, 0, 0);
            if (m & BOARD_KEY_K2) post_evt(EV_PAGE_PREV, 0, 0);
        }
    } else if (strncmp(line, "VOICE_TEXT ", 11) == 0) {
        xSemaphoreTake(s_lock, portMAX_DELAY);
        snprintf(s_voice_msg, sizeof(s_voice_msg), "%s", line + 11);
        s_voice_evt = 1;
        xSemaphoreGive(s_lock);
    } else if (strncmp(line, "VOICE_SENT", 10) == 0) {
        xSemaphoreTake(s_lock, portMAX_DELAY);
        s_voice_msg[0] = 0;
        s_voice_evt = 2;
        xSemaphoreGive(s_lock);
    } else if (strncmp(line, "VOICE_ERR", 9) == 0) {
        const char *msg = line + 9;
        while (*msg == ' ') msg++;
        xSemaphoreTake(s_lock, portMAX_DELAY);
        if (*msg) snprintf(s_voice_msg, sizeof(s_voice_msg), "%s", msg);
        else snprintf(s_voice_msg, sizeof(s_voice_msg), "电脑端处理失败");
        s_voice_evt = 3;
        xSemaphoreGive(s_lock);
    } else if (line[0] == '{') {
        ui_stats_t tmp;
        if (parse_stats(line, &tmp)) {
            xSemaphoreTake(s_lock, portMAX_DELAY);
            tmp.seq = ++s_seq;
            tmp.valid = true;
            s_stats = tmp;
            s_last_rx_us = esp_timer_get_time();
            xSemaphoreGive(s_lock);
        }
    }
}

/* Line assembly shared by the USB and TCP transports. */
static char s_line_buf[RX_LINE_MAX];
static size_t s_line_len;

static void feed_bytes(int tr, const uint8_t *data, int n)
{
    int64_t now = esp_timer_get_time();
    if (tr == TR_TCP) s_last_rx_tcp = now;
    else s_last_rx_usb = now;

    xSemaphoreTake(s_rx_lock, portMAX_DELAY);
    for (int i = 0; i < n; i++) {
        char c = (char)data[i];
        if (c == '\r') continue;
        if (c == '\n') {
            s_line_buf[s_line_len] = 0;
            if (s_line_len > 0) handle_line(s_line_buf);
            s_line_len = 0;
        } else if (s_line_len < RX_LINE_MAX - 1) {
            s_line_buf[s_line_len++] = c;
        } else {
            s_line_len = 0;   /* oversized garbage: drop */
        }
    }
    xSemaphoreGive(s_rx_lock);
}

static void net_rx_callback(const uint8_t *data, size_t len)
{
    feed_bytes(TR_TCP, data, (int)len);
}

static void rx_task(void *arg)
{
    (void)arg;
    uint8_t chunk[128];
    for (;;) {
        int n = usb_serial_jtag_read_bytes(chunk, sizeof(chunk), pdMS_TO_TICKS(100));
        if (n <= 0) continue;
        feed_bytes(TR_USB, chunk, n);
    }
}

/* ------------------------------------------------------------------ */
/* link / voice helpers                                                */
/* ------------------------------------------------------------------ */
static bool link_connected_now(void)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    int64_t lr = s_last_rx_us;
    xSemaphoreGive(s_lock);
    return lr > 0 && (esp_timer_get_time() - lr) < LINK_TIMEOUT_US;
}

static void wb_request(bool connected)
{
    if (!connected) return;
    ui_set_wb_loading(true);
    send_line("WB_REQ\n");
}

static void db_request(bool connected)
{
    if (!connected) return;
    ui_set_db_loading(true);
    send_line("DB_REQ\n");
}

/* Ask audio_task to end the recording. It flushes the pending tail frame,
 * sends VOICE_END and sets s_voice_stop_ack; ui_task then switches to THINKING. */
static void voice_stop(bool connected)
{
    if (s_voice_state != UI_VOICE_LISTENING) return;
    if (s_voice_stop_req) return;
    if (connected) {
        s_voice_stop_req = true;
    } else {
        s_voice_state = UI_VOICE_THINKING;
        ui_set_voice(UI_VOICE_THINKING, "", 0);
    }
}

/* Discard the voice recording in progress without sending it for recognition
 * (used when the user leaves the voice page while still listening). */
static void voice_cancel(bool connected)
{
    if (s_voice_state != UI_VOICE_LISTENING) return;
    s_voice_stop_req = false;
    s_voice_stop_ack = false;
    s_voice_state = UI_VOICE_IDLE;
    s_audio_level = 0.0f;
    s_audio_secs = 0;
    ui_set_voice_level(0.0f);
    ui_set_voice(UI_VOICE_IDLE, "", 0);
    if (connected) send_line("VOICE_CANCEL\n");
}

static void voice_start(bool connected, int64_t now_us, ui_page_t page)
{
    if (!connected) return;
    if (page != UI_PAGE_VOICE && page != UI_PAGE_DOUBAO_VOICE) page = UI_PAGE_VOICE;
    if (!audio_available()) {
        ui_set_voice_page(page);
        s_voice_state = UI_VOICE_ERROR;
        ui_set_voice(UI_VOICE_ERROR, "麦克风不可用", 0);
        return;
    }
    s_voice_page = page;
    ui_set_voice_page(page);
    ui_set_page(page);
    /* bare VOICE_START = 腾讯语音助手 (WorkBuddy); 豆包语音助手 appends target */
    if (page == UI_PAGE_DOUBAO_VOICE) send_line("VOICE_START doubao\n");
    else send_line("VOICE_START\n");
    s_voice_stop_req = false;
    s_voice_stop_ack = false;
    s_audio_level = 0.0f;
    s_audio_secs = 0;
    s_voice_state = UI_VOICE_LISTENING;
    (void)now_us;
    ui_set_voice(UI_VOICE_LISTENING, "", 0);
    ui_set_voice_level(0.0f);
}

static void handle_tap(int x, int y, bool *want_toggle, bool *want_wb, bool *want_db)
{
    ui_action_t act = ui_tap(x, y);
    if (act == UI_ACT_TOGGLE_VOICE) {
        *want_toggle = true;
    } else if (act == UI_ACT_WB_REFRESH) {
        *want_wb = true;
    } else if (act == UI_ACT_DB_REFRESH) {
        *want_db = true;
    } else if (act == UI_ACT_WIFI_SCAN) {
        net_wifi_scan_start();
    } else if (act == UI_ACT_WIFI_CONNECT) {
        char ssid[NET_SSID_MAX], pass[NET_PASS_MAX];
        if (ui_wifi_creds(ssid, sizeof(ssid), pass, sizeof(pass))) {
            net_wifi_connect(ssid, pass, true);
        }
    } else if (act == UI_ACT_WIFI_FORGET) {
        net_wifi_forget();
    }
}

/* ------------------------------------------------------------------ */
/* input task: keys + touch polled every 15 ms, posts events to ui     */
/* ------------------------------------------------------------------ */
static void input_task(void *arg)
{
    (void)arg;
    uint32_t keys_raw_prev = 0, keys_stable = 0, keys_prev_stable = 0;
    bool touch_raw_last = false, touch_stable = false;
    bool poll_primed = false;       /* first key/touch sample after boot is baseline only */
    bool touch_swallow = false;     /* swallow the release of a touch already down at boot */
    int touch_lx = 0, touch_ly = 0;
    int touch_start_x = 0, touch_start_y = 0;
    int64_t touch_down_us = 0;
    int64_t next_poll_us = 0;
    const int64_t boot_us = esp_timer_get_time();

    for (;;) {
        int64_t now_us = esp_timer_get_time();
        if (s_board_ok && now_us >= next_poll_us && now_us - boot_us > 1200 * 1000) {
            next_poll_us = now_us + 15 * 1000;

            uint32_t raw = board_keys_raw();
            /* touch: debounce (2 equal samples), resolve tap/swipe on release */
            int tx = 0, ty = 0;
            bool touched = board_touch_available() && board_touch_read(&tx, &ty);
            if (touched) { touch_lx = tx; touch_ly = ty; }

            if (!poll_primed) {
                /* baseline: whatever is asserted at power-on is not a user action */
                poll_primed = true;
                keys_raw_prev = keys_stable = keys_prev_stable = raw;
                touch_raw_last = touch_stable = touched;
                touch_swallow = touched;
                if (touched) {
                    touch_start_x = touch_lx;
                    touch_start_y = touch_ly;
                    touch_down_us = now_us;
                }
            } else {
                if (raw == keys_raw_prev) keys_stable = raw;
                else keys_raw_prev = raw;
                uint32_t pressed = keys_stable & ~keys_prev_stable;
                keys_prev_stable = keys_stable;

                if (s_sleep) {
                    /* During scheduled sleep a key/touch only wakes the screen:
                     * swallow that same input so it never flips a page. */
                    if (pressed || touched) post_evt(EV_WAKE, 0, 0);
                    pressed = 0;
                    touched = false;
                    touch_raw_last = touch_stable = false;
                }

                if (pressed & BOARD_KEY_K0) post_evt(EV_PAGE_NEXT, 0, 0);
                if (pressed & BOARD_KEY_K1) post_evt(EV_KEY_VOICE, 0, 0);
                if (pressed & BOARD_KEY_K2) post_evt(EV_PAGE_PREV, 0, 0);

                if (touched == touch_raw_last) {
                    if (touched != touch_stable) {
                        touch_stable = touched;
                        if (touch_stable) {
                            touch_start_x = touch_lx;
                            touch_start_y = touch_ly;
                            touch_down_us = now_us;
                        } else if (touch_swallow) {
                            touch_swallow = false;
                        } else {
                            int dx = touch_lx - touch_start_x;
                            int dy = touch_ly - touch_start_y;
                            int64_t dur = now_us - touch_down_us;
                            int adx = abs(dx), ady = abs(dy);
                            if (adx >= 40 && adx > ady * 3 / 2) {
                                /* horizontal swipe: to the left => next page, right => previous */
                                post_evt(dx < 0 ? EV_PAGE_NEXT : EV_PAGE_PREV, 0, 0);
                            } else if (ady >= 26 && ady > adx * 3 / 2) {
                                /* vertical swipe on the disk page: up => next screen, down => previous */
                                post_evt(EV_SWIPE_V, dy < 0 ? 1 : -1, 0);
                            } else if (adx < 18 && ady < 18 && dur < 900 * 1000) {
                                post_evt(EV_TAP, touch_start_x, touch_start_y);
                            }
                        }
                    }
                } else {
                    touch_raw_last = touched;
                }
            }
        }
        vTaskDelay(pdMS_TO_TICKS(15));
    }
}

/* ------------------------------------------------------------------ */
/* audio task: microphone capture + AUDIO frames while LISTENING       */
/* ------------------------------------------------------------------ */
static void audio_task(void *arg)
{
    (void)arg;
    bool active = false;
    bool tail_sent = false;
    int64_t rec_start_us = 0;

    for (;;) {
        if (s_voice_state != UI_VOICE_LISTENING) {
            active = false;
            tail_sent = false;
            s_rec_n = 0;
            vTaskDelay(pdMS_TO_TICKS(15));
            continue;
        }

        /* stop requested (K1 / 60 s limit): flush tail + send VOICE_END once */
        if (s_voice_stop_req) {
            if (!tail_sent) {
                tail_sent = true;
                if (link_connected_now()) {
                    if (s_rec_n > 0) send_audio_frame(s_rec_buf, s_rec_n);
                    send_line("VOICE_END\n");
                }
                s_rec_n = 0;
                s_voice_stop_ack = true;
            }
            vTaskDelay(pdMS_TO_TICKS(5));
            continue;
        }

        if (!active) {
            active = true;
            tail_sent = false;
            rec_start_us = esp_timer_get_time();
            s_rec_n = 0;
            s_audio_secs = 0;
            s_audio_level = 0.0f;
        }

        if (!link_connected_now()) {
            /* ui_task drops the state to IDLE on link loss */
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }

        for (int k = 0; k < 3; k++) {
            int16_t chunk[320];
            float rms = 0.0f;
            int got = audio_read(chunk, 320, 0, &rms);
            if (got <= 0) break;
            s_audio_level = rms;
            if (s_rec_n + got > REC_FRAME) got = REC_FRAME - s_rec_n;
            memcpy(&s_rec_buf[s_rec_n], chunk, (size_t)got * sizeof(int16_t));
            s_rec_n += got;
            if (s_rec_n >= REC_FRAME) {
                send_audio_frame(s_rec_buf, s_rec_n);
                s_rec_n = 0;
            }
        }

        int secs = (int)((esp_timer_get_time() - rec_start_us) / 1000000);
        s_audio_secs = secs;
        if (secs >= REC_MAX_SECONDS) {
            /* auto-stop: same handshake as a K1 stop request */
            s_voice_stop_req = true;
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

/* ------------------------------------------------------------------ */
/* ui task: state aggregation + rendering only                         */
/* ------------------------------------------------------------------ */
static void ui_task(void *arg)
{
    ui_stats_t local;
    memset(&local, 0, sizeof(local));
    local.ctemp = -100.0f;
    local.gpu_temp = -100.0f;
    local.ram_temp = -100.0f;
    local.cpu_pwr = -100.0f;
    local.gpu_pwr = -100.0f;
    local.sys_pwr = -100.0f;

    uint32_t last_seq = 0;
    bool bl_on = false;
    bool conn_led = false;
    bool was_connected = false;
    ui_page_t prev_page = ui_get_page();
    int voice_secs_shown = 0;
    int64_t last_loop_us = esp_timer_get_time();
    int64_t next_net_us = 0;
    int64_t last_scan_us = -100000000;
    int64_t connect_done_us = 0;
    bool net_boot_done = false;
    bool pending_flush = false;      /* rendered frame waiting for the previous DMA to finish */
    net_state_t prev_net_state = NET_STATE_NOCONF;

    ui_set_mic_ok(audio_available());

    for (;;) {
        int64_t now_us = esp_timer_get_time();
        float dt = (float)(now_us - last_loop_us) * 1e-6f;
        last_loop_us = now_us;

        xSemaphoreTake(s_lock, portMAX_DELAY);
        local = s_stats;
        uint32_t seq = s_seq;
        int64_t last_rx = s_last_rx_us;
        bool wb_new = s_wb_pending;
        ui_wb_t wb_tmp = s_wb_shared;
        s_wb_pending = false;
        bool wb_busy = s_wb_busy;
        s_wb_busy = false;
        bool db_new = s_db_pending;
        ui_db_t db_tmp = s_db_shared;
        s_db_pending = false;
        bool db_busy = s_db_busy;
        s_db_busy = false;
        int vevt = s_voice_evt;
        s_voice_evt = 0;
        char vmsg[VTEXT_MAX];
        memcpy(vmsg, s_voice_msg, sizeof(vmsg));
        vmsg[VTEXT_MAX - 1] = 0;
        xSemaphoreGive(s_lock);

        last_seq = seq;
        local.seq = last_seq;
        bool connected = (last_rx > 0) && ((now_us - last_rx) < LINK_TIMEOUT_US);
        local.valid = connected;

        /* -------- link edges -------- */
        if (connected && !was_connected) {
            ui_set_wb_loading(true);
            send_line("WB_REQ\n");
            ui_set_db_loading(true);
            send_line("DB_REQ\n");
        }
        if (!connected && was_connected) {
            if (s_voice_state != UI_VOICE_IDLE) {
                s_voice_stop_req = false;
                s_voice_stop_ack = false;
                s_voice_state = UI_VOICE_IDLE;
                s_audio_level = 0.0f;
                s_audio_secs = 0;
                ui_set_voice_level(0.0f);
                ui_set_voice(UI_VOICE_IDLE, "", 0);
            }
        }
        was_connected = connected;

        /* -------- workbuddy snapshot from pc -------- */
        if (wb_new) ui_set_wb(&wb_tmp);
        else if (wb_busy) ui_set_wb_loading(true);

        /* -------- doubao check-in snapshot from pc -------- */
        if (db_new) ui_set_db(&db_tmp);
        else if (db_busy) ui_set_db_loading(true);

        /* -------- voice result from pc -------- */
        if (vevt == 1) {
            if (s_voice_state == UI_VOICE_THINKING) ui_set_voice(UI_VOICE_THINKING, vmsg, 0);
        } else if (vevt == 2) {
            if (s_voice_state == UI_VOICE_THINKING) {
                s_voice_state = UI_VOICE_SENT;
                ui_set_voice(UI_VOICE_SENT, NULL, 0);
            }
        } else if (vevt == 3) {
            if (s_voice_state != UI_VOICE_IDLE) {
                s_voice_state = UI_VOICE_ERROR;
                ui_set_voice(UI_VOICE_ERROR, vmsg, 0);
            }
        }

        /* -------- scheduled screen sleep (SLEEP 0|1 from the console) -------- */
        int sleep_req = s_sleep_req;
        if (sleep_req >= 0) {
            s_sleep_req = -1;
            bool want = (sleep_req == 1);
            if (want != s_sleep) {
                s_sleep = want;
                board_set_backlight(!want);
                bl_on = !want;
            }
            char msg[32];
            snprintf(msg, sizeof(msg), "SLEEP_STATE %d\n", want ? 1 : 0);
            send_line(msg);
        }

        /* -------- input events: keys / touch / PC debug commands -------- */
        bool want_toggle = false;
        bool want_wb = false;
        bool want_db = false;
        ui_evt_t e;
        while (xQueueReceive(s_evt_q, &e, 0) == pdTRUE) {
            switch (e.kind) {
            case EV_PAGE_NEXT: ui_next_page(1); break;
            case EV_PAGE_PREV: ui_next_page(-1); break;
            case EV_KEY_VOICE: want_toggle = true; break;
            case EV_SWIPE_V: ui_scroll_page(e.a); break;
            case EV_TAP: handle_tap(e.a, e.b, &want_toggle, &want_wb, &want_db); break;
            case EV_PAGE:
                if (e.a >= 0 && e.a < (int)UI_PAGE_COUNT) ui_set_page((ui_page_t)e.a);
                break;
            case EV_WAKE:
                /* local key/touch during scheduled sleep: only wake up, never
                 * let that same press flip a page or start a recording */
                if (s_sleep) {
                    s_sleep = false;
                    board_set_backlight(true);
                    bl_on = true;
                    send_line("SLEEP_STATE 0\n");
                }
                break;
            default: break;
            }
        }

        /* leaving the active voice page mid-recording throws the recording away */
        if (s_voice_state == UI_VOICE_LISTENING && ui_get_page() != s_voice_page) {
            voice_cancel(connected);
        }

        if (want_toggle) {
            if (s_voice_state == UI_VOICE_LISTENING) {
                voice_stop(connected);
            } else if (s_voice_state == UI_VOICE_THINKING) {
                /* busy recognising: just bring the owning voice page back to front */
                ui_set_page(s_voice_page);
            } else if (s_voice_state == UI_VOICE_IDLE || s_voice_state == UI_VOICE_SENT ||
                       s_voice_state == UI_VOICE_ERROR) {
                /* K1 on the 豆包语音助手 page talks to DoubaoWork; elsewhere -> 腾讯语音 */
                ui_page_t vp = (ui_get_page() == UI_PAGE_DOUBAO_VOICE)
                             ? UI_PAGE_DOUBAO_VOICE : UI_PAGE_VOICE;
                voice_start(connected, now_us, vp);
                if (s_voice_state == UI_VOICE_LISTENING) voice_secs_shown = 0;
            }
        }
        if (want_wb) {
            if (ui_get_page() == UI_PAGE_WB) wb_request(connected);
            else ui_set_page(UI_PAGE_WB);
        }
        if (want_db) {
            if (ui_get_page() == UI_PAGE_DB) db_request(connected);
            else ui_set_page(UI_PAGE_DB);
        }
        ui_page_t page = ui_get_page();
        if (connected && page == UI_PAGE_WB && prev_page != UI_PAGE_WB) wb_request(connected);
        if (connected && page == UI_PAGE_DB && prev_page != UI_PAGE_DB) db_request(connected);
        prev_page = page;

        /* -------- voice session bookkeeping (capture runs in audio_task) -------- */
        if (s_voice_state == UI_VOICE_LISTENING) {
            if (!connected) {
                s_voice_stop_req = false;
                s_voice_stop_ack = false;
                s_voice_state = UI_VOICE_IDLE;
                s_audio_level = 0.0f;
                s_audio_secs = 0;
                ui_set_voice_level(0.0f);
                ui_set_voice(UI_VOICE_IDLE, "", 0);
            } else {
                ui_set_voice_level(s_audio_level);
                int secs = s_audio_secs;
                if (secs != voice_secs_shown) {
                    voice_secs_shown = secs;
                    ui_set_voice(UI_VOICE_LISTENING, NULL, secs);
                }
                if (s_voice_stop_req && s_voice_stop_ack) {
                    s_voice_stop_req = false;
                    s_voice_stop_ack = false;
                    s_voice_state = UI_VOICE_THINKING;
                    ui_set_voice(UI_VOICE_THINKING, "", 0);
                }
            }
        }

        /* -------- wifi status + page transitions (4 Hz) -------- */
        if (now_us >= next_net_us) {
            next_net_us = now_us + 250 * 1000;
            net_status_t ns;
            net_get_status(&ns);
            bool was_conn_view = ui_wifi_connecting();
            if (ui_get_page() == UI_PAGE_WIFI && ns.ap_count == 0 && !ns.scanning &&
                ns.state != NET_STATE_CONNECTING && now_us - last_scan_us > 8 * 1000000) {
                if (net_wifi_scan_start()) last_scan_us = now_us;
            }
            ui_set_net(&ns);
            ui_set_usb_link(usb_serial_jtag_is_connected() || usb_alive(now_us));
            if (!net_boot_done) {
                net_boot_done = true;
                if (!ns.has_creds && ns.state != NET_STATE_CONNECTED) ui_set_page(UI_PAGE_WIFI);
            }
            if (ns.state == NET_STATE_CONNECTED && prev_net_state != NET_STATE_CONNECTED &&
                was_conn_view) {
                connect_done_us = now_us;
            }
            if (connect_done_us && ui_get_page() == UI_PAGE_WIFI &&
                now_us - connect_done_us > 900 * 1000) {
                ui_set_page(UI_PAGE_MONITOR);
                connect_done_us = 0;
            }
            if (ns.state != NET_STATE_CONNECTED && ns.state != NET_STATE_CONNECTING) {
                connect_done_us = 0;
            }
            prev_net_state = ns.state;
        }

        /* -------- render: double buffered, drawing overlaps the previous SPI DMA -------- */
        bool drew = false;
        if (s_sleep) {
            /* backlight off: stop pushing frames, but keep polling keys/touch
             * (input_task runs independently) and keep the link alive */
            if (bl_on) {
                board_set_backlight(false);
                bl_on = false;
            }
            pending_flush = false;
        } else if (s_board_ok) {
            if (!pending_flush && !board_lcd_flush_busy()) {
                if (ui_frame(&local, connected, now_us / 1000, dt)) {
                    drew = true;
                    if (board_lcd_flush_async(s_fb[s_fb_idx])) {
                        s_fb_idx ^= 1;
                        ui_set_fb(s_fb[s_fb_idx]);
                        if (!bl_on) {
                            board_set_backlight(true);
                            bl_on = true;
                        }
                    } else {
                        pending_flush = true;
                    }
                }
            } else if (pending_flush && !board_lcd_flush_busy()) {
                /* previous DMA finished: hand the already rendered buffer over now */
                if (board_lcd_flush_async(s_fb[s_fb_idx])) {
                    pending_flush = false;
                    s_fb_idx ^= 1;
                    ui_set_fb(s_fb[s_fb_idx]);
                    if (!bl_on) {
                        board_set_backlight(true);
                        bl_on = true;
                    }
                }
            }
        } else {
            if (ui_frame(&local, connected, now_us / 1000, dt)) drew = true;
        }

        if (s_shot_req) {
            s_shot_req = false;
            if (s_shot_buf && s_shot_sem) {
                /* s_shadow always mirrors the most recently rendered frame */
                memcpy(s_shot_buf, s_shadow, (size_t)UI_W * UI_H * sizeof(uint16_t));
                xSemaphoreGive(s_shot_sem);
            }
        }

        /* On-board red/blue LED is off by default (see CONN_LED_ENABLE). */
#if CONN_LED_ENABLE
        if (s_board_ok) {
            if (connected != conn_led) {
                board_set_led_blue(connected);
                conn_led = connected;
            }
        }
#else
        (void)conn_led;
#endif

        int wait_ms = 25;
        if (s_voice_state == UI_VOICE_LISTENING) wait_ms = 10;
        else if (pending_flush || board_lcd_flush_busy()) wait_ms = 5;
        else if (drew) wait_ms = 10;
        vTaskDelay(pdMS_TO_TICKS(wait_ms));
    }
}

/* ------------------------------------------------------------------ */
void app_main(void)
{
    esp_log_level_set("*", ESP_LOG_NONE);

    s_lock = xSemaphoreCreateMutex();
    s_tx_lock = xSemaphoreCreateMutex();
    s_rx_lock = xSemaphoreCreateMutex();
    s_evt_q = xQueueCreate(24, sizeof(ui_evt_t));

    usb_serial_jtag_driver_config_t cfg = {
        .tx_buffer_size = 8192,
        .rx_buffer_size = 2048,
    };
    usb_serial_jtag_driver_install(&cfg);

    const size_t fb_bytes = (size_t)UI_W * UI_H * 2;
    /* framebuffers live in PSRAM (LCD panel IO uses psram_dma_direct), which
     * keeps ~150 KB of internal DMA RAM free for the WiFi + BLE stacks */
    s_fb[0] = heap_caps_aligned_alloc(64, fb_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_fb[0]) s_fb[0] = heap_caps_aligned_alloc(64, fb_bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    s_fb[1] = heap_caps_aligned_alloc(64, fb_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_fb[1]) s_fb[1] = heap_caps_aligned_alloc(64, fb_bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    s_shadow = heap_caps_aligned_alloc(64, fb_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_shadow) s_shadow = heap_caps_aligned_alloc(64, fb_bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    s_alloc_ok = (s_fb[0] && s_fb[1] && s_shadow);
    if (s_alloc_ok) {
        memset(s_fb[0], 0, fb_bytes);
        memset(s_fb[1], 0, fb_bytes);
        memset(s_shadow, 0, fb_bytes);
        s_shot_buf = heap_caps_aligned_alloc(64, fb_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!s_shot_buf) s_shot_buf = heap_caps_aligned_alloc(64, fb_bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
        if (s_shot_buf) memset(s_shot_buf, 0, fb_bytes);
        s_shot_sem = xSemaphoreCreateBinary();
        if (s_shot_buf && s_shot_sem) {
            xTaskCreatePinnedToCore(shot_task, "shot", 4096, NULL, 4, NULL, 0);
        }
    }

    s_board_ok = (board_init() == ESP_OK);
    if (s_board_ok) {
        audio_init();   /* non-fatal: sets audio_available() for the voice page */
    }
    s_fb_idx = 0;
    if (s_alloc_ok) ui_init(s_fb[0], s_shadow);

    net_init(net_rx_callback);   /* WiFi STA + TCP/UDP transport + BLE provisioning */

    /* core 0: network / transport / microphone; core 1: UI + input */
    xTaskCreatePinnedToCore(rx_task, "rx", 4096, NULL, 6, NULL, 0);
    xTaskCreatePinnedToCore(audio_task, "audio", 6144, NULL, 7, NULL, 0);
    xTaskCreatePinnedToCore(input_task, "input", 4096, NULL, 4, NULL, 1);
    xTaskCreatePinnedToCore(ui_task, "ui", 8192, NULL, 5, NULL, 1);
}
