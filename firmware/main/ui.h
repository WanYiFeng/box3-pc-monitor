#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include "net.h"

#define UI_W 320
#define UI_H 240
#define UI_MAX_CORES 32
#define UI_MAX_DISKS 12        /* keep in sync with pc/pcmon.py DiskReader.MAX_VOLUMES */
#define UI_DISKS_PER_PAGE 5    /* disk rows shown per screen on the disk page */

/* one disk / volume row shown on the disk page */
typedef struct {
    char     name[8];          /* "C:", "D:", "/home", ... */
    float    pct;              /* used percent, 0..100 */
    float    used_gb, total_gb;
    float    rd_bps;           /* read bytes per second */
    float    wr_bps;           /* write bytes per second */
} ui_disk_t;

/* one telemetry snapshot, filled by the serial protocol parser */
typedef struct {
    bool     valid;
    float    cpu;               /* total cpu usage, 0..100 */
    uint8_t  core_count;
    uint8_t  cores[UI_MAX_CORES]; /* per logical core usage, 0..100 */
    int      freq_mhz;          /* current cpu frequency */
    float    ctemp;             /* cpu package temp, < -50 => not available */
    float    ram_pct;
    float    ram_used_gb, ram_total_gb;
    float    ram_temp;          /* memory (DIMM) temp, < -50 => not available */
    bool     has_gpu;
    float    gpu_pct;
    float    gpu_temp;          /* < -50 => not available */
    float    vram_used_gb, vram_total_gb;
    char     gpu_name[24];
    float    net_rx_bps;        /* download bytes per second */
    float    net_tx_bps;        /* upload bytes per second */
    float    cpu_pwr;           /* CPU package power (W), < -50 => not available */
    float    gpu_pwr;           /* GPU power (W), < -50 => not available */
    float    sys_pwr;           /* whole-machine power estimate (W), < -50 => n/a */
    float    disk_pct;
    float    disk_used_gb, disk_total_gb;
    uint8_t  disk_count;       /* 0..UI_MAX_DISKS rows in disks[] (disk page) */
    ui_disk_t disks[UI_MAX_DISKS];
    uint32_t uptime_s;
    char     host[24];
    uint32_t seq;               /* increments on every received packet */
} ui_stats_t;

/* pages in swipe order: monitor -> voice (腾讯语音助手) -> doubao voice
 * (豆包语音助手) -> wb -> db -> wifi -> disk -> monitor.
 * UI_PAGE_DISK (4) is the "negative one screen": sitting to the LEFT of 电脑监控,
 * swipe right on the monitor page (or tap the leftmost top tab) to reach it.
 * UI_PAGE_DB (5) is 豆包签到, shown right after 签腾讯 (wb) on the screen.
 * UI_PAGE_DOUBAO_VOICE (6) is 豆包语音助手 (speech -> ASR -> DoubaoWork). */
typedef enum {
    UI_PAGE_MONITOR = 0,
    UI_PAGE_VOICE = 1,
    UI_PAGE_WB = 2,
    UI_PAGE_WIFI = 3,
    UI_PAGE_DISK = 4,
    UI_PAGE_DB = 5,
    UI_PAGE_DOUBAO_VOICE = 6,
    UI_PAGE_COUNT = 7,
} ui_page_t;

typedef enum {
    UI_VOICE_IDLE = 0,
    UI_VOICE_LISTENING,
    UI_VOICE_THINKING,
    UI_VOICE_SENT,
    UI_VOICE_ERROR,
} ui_voice_state_t;

/* action returned by ui_tap() so main.c can drive serial/audio side effects */
typedef enum {
    UI_ACT_NONE = 0,
    UI_ACT_TOGGLE_VOICE,
    UI_ACT_WB_REFRESH,
    UI_ACT_DB_REFRESH,
    UI_ACT_WIFI_OPEN,        /* tap on the waiting screen */
    UI_ACT_WIFI_SCAN,        /* refresh AP list */
    UI_ACT_WIFI_CONNECT,     /* password confirmed -> read ui_wifi_creds() */
    UI_ACT_WIFI_FORGET,      /* forget saved network */
} ui_action_t;

typedef struct {
    bool  valid;            /* at least one WB snapshot received */
    bool  ok;               /* last query/check-in succeeded */
    bool  loading;          /* query in flight */
    float bal;              /* remaining credits */
    float tot;              /* total credits in current cycle */
    int   streak;           /* consecutive check-in days */
    int   daily;            /* today's reward */
    int   earned;           /* credits earned this season */
    int   days;             /* cumulative check-in days */
    bool  today;            /* already checked in today */
    bool  checked_now;      /* this refresh performed a check-in */
    char  status[64];       /* status line, UTF-8 Chinese */
    char  upd[12];          /* "HH:MM:SS" of last update */
} ui_wb_t;

typedef struct {
    bool  valid;            /* at least one DoubaoWork snapshot received */
    bool  ok;               /* last query/check-in succeeded */
    bool  loading;          /* query in flight */
    int   daily;            /* today's reward (credits) */
    int   earned;           /* cumulative credits earned */
    int   total;            /* available total credits (plan + gift) */
    int   plan;             /* remaining plan credits */
    int   gift;             /* remaining gifted credits */
    bool  today;            /* already checked in today */
    bool  checked_now;      /* this refresh performed a check-in */
    char  status[64];       /* status line, UTF-8 Chinese */
    char  upd[12];          /* "HH:MM:SS" of last update */
} ui_db_t;

/* fb and shadow must both hold UI_W*UI_H uint16_t pixels (RGB565) */
void ui_init(uint16_t *fb, uint16_t *shadow);
/* switch the framebuffer ui_frame() draws into (double-buffered async flush) */
void ui_set_fb(uint16_t *fb);

void ui_set_page(ui_page_t p);
ui_page_t ui_get_page(void);
void ui_next_page(int dir);
/* vertical swipe on the disk page: dir > 0 = next screen of disks, dir < 0 = previous */
void ui_scroll_page(int dir);
ui_action_t ui_tap(int x, int y);

void ui_set_wb(const ui_wb_t *wb);
void ui_set_wb_loading(bool loading);
void ui_set_db(const ui_db_t *db);
void ui_set_db_loading(bool loading);
void ui_set_voice(ui_voice_state_t st, const char *text, int seconds);
/* which of the two voice pages owns the current session (so results only show
 * on the page that started the recording) */
void ui_set_voice_page(ui_page_t page);
void ui_set_voice_level(float rms);
void ui_set_mic_ok(bool ok);

/* WiFi status + scan results shown on the wireless page / waiting screen */
void ui_set_net(const net_status_t *net);
/* top-bar indicator: USB serial (USB-Serial/JTAG) host link is up.
 * WiFi comes from ui_set_net(), console service ("服务") from ui_frame(connected). */
void ui_set_usb_link(bool connected);
/* SSID + password currently entered on the WiFi page (password may be "") */
bool ui_wifi_creds(char *ssid, size_t sn, char *pass, size_t pn);
/* true while the password keyboard / connecting card is showing */
bool ui_wifi_connecting(void);

/* Draw one frame if needed. connected=false shows offline variants.
 * Returns true when the framebuffer changed and must be flushed to the panel. */
bool ui_frame(const ui_stats_t *st, bool connected, int64_t now_ms, float dt_s);
