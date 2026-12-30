/* ui.c - hand-drawn 320x240 Chinese dashboard for the BOX3 PC monitor.
 *
 * Seven pages (tap the top tabs, swipe left/right, or press K2/K1/K0):
 *   page 0  电脑监控      - 顶部下载/上传网速，处理器/显卡/内存/显存四卡片，连接状态
 *   page 1  腾讯语音助手  - 麦克风状态、音量柱、中文字幕，点击说话（WorkBuddy）
 *   page 6  豆包语音助手  - 同语音页，识别文字发送到豆包工作 DoubaoWork
 *   page 2  签腾讯        - WorkBuddy(腾讯) 剩余积分、连续签到、今日签到、同步按钮
 *   page 3  无线网络      - WiFi 扫描列表、屏幕键盘输入密码、连接状态、忘记网络
 *   page 4  硬盘          - "负一屏"，位于电脑监控左侧：每屏 6 块硬盘的容量占用 +
 *                           读取/写入速度，超过 6 块时上下滑动翻页（右侧滚动条 + 标题页码）
 *   page 5  豆包签到      - 豆包工作累计获得额度、每日签到奖励、今日签到状态、同步按钮
 * Keys: K0 = next page, K2 = previous page, K1 = voice (resets page-specific).
 * All labels are Chinese. Digits / units (%, GB, MB/s) keep the bitmap fonts
 * in fonts.c; Chinese glyphs are 16x16 1-bit SimSun in fonts_cjk.c.
 */
#include "ui.h"
#include "fonts.h"
#include "fonts_cjk.h"
#include <string.h>
#include <stdio.h>
#include <math.h>
#include <stdlib.h>

#define PI_F 3.14159265358979f

/* ------------------------------------------------------------------ */
/* palette + framebuffer                                               */
/* ------------------------------------------------------------------ */
static uint16_t *FB;
static uint16_t *SHADOW;

static inline uint16_t rgb(unsigned r, unsigned g, unsigned b)
{
    return (uint16_t)(((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3));
}

#define C_BG       rgb(7, 10, 17)
#define C_CARD     rgb(15, 22, 36)
#define C_BORDER   rgb(30, 44, 68)
#define C_DIVIDER  rgb(24, 36, 57)
#define C_TRACK    rgb(27, 39, 60)
#define C_TXT      rgb(233, 239, 247)
#define C_DIM      rgb(139, 155, 179)
#define C_FAINT    rgb(88, 104, 128)
#define C_CYAN     rgb(45, 212, 238)
#define C_VIOLET   rgb(167, 139, 250)
#define C_AMBER    rgb(251, 191, 36)
#define C_GREEN    rgb(52, 211, 153)
#define C_PINK     rgb(244, 114, 182)
#define C_RED      rgb(248, 113, 113)
#define C_BLUE     rgb(96, 165, 250)
#define C_ORANGE   rgb(251, 146, 60)   /* 豆包语音助手 */

static inline uint16_t mix565(uint16_t dst, uint16_t src, uint32_t a)
{
    if (a == 0) return dst;
    if (a >= 255) return src;
    uint32_t ia = 255 - a;
    uint32_t r = (((dst >> 11) & 0x1F) * ia + ((src >> 11) & 0x1F) * a) / 255;
    uint32_t g = (((dst >> 5) & 0x3F) * ia + ((src >> 5) & 0x3F) * a) / 255;
    uint32_t b = ((dst & 0x1F) * ia + (src & 0x1F) * a) / 255;
    return (uint16_t)((r << 11) | (g << 5) | b);
}

static inline void blend_px(int x, int y, uint16_t c, uint32_t a)
{
    if ((unsigned)x >= UI_W || (unsigned)y >= UI_H) return;
    uint16_t *p = &FB[y * UI_W + x];
    *p = mix565(*p, c, a);
}

static void fill_row_a(int x, int y, int w, uint16_t c, uint32_t a)
{
    if ((unsigned)y >= UI_H || w <= 0) return;
    int x0 = x < 0 ? 0 : x;
    int x1 = x + w > UI_W ? UI_W : x + w;
    if (x1 <= x0) return;
    if (a >= 255) {
        uint16_t *p = &FB[y * UI_W + x0];
        for (int i = 0; i < x1 - x0; i++) p[i] = c;
    } else {
        for (int i = x0; i < x1; i++) blend_px(i, y, c, a);
    }
}

static void fill_rect(int x, int y, int w, int h, uint16_t c, uint32_t a)
{
    for (int iy = 0; iy < h; iy++) fill_row_a(x, y + iy, w, c, a);
}

/* anti-aliased rounded rectangle */
static void fill_rrect(int x, int y, int w, int h, int r, uint16_t c, uint32_t a)
{
    if (w <= 0 || h <= 0) return;
    if (a == 0) return;
    if (r > w / 2) r = w / 2;
    if (r > h / 2) r = h / 2;
    if (r <= 0) { fill_rect(x, y, w, h, c, a); return; }
    for (int iy = 0; iy < h; iy++) {
        int py = y + iy;
        if (iy >= r && iy < h - r) { fill_row_a(x, py, w, c, a); continue; }
        float dy = (iy < r) ? ((float)r - ((float)iy + 0.5f))
                            : (((float)iy + 0.5f) - (float)(h - r));
        float dx = sqrtf(fmaxf(0.0f, (float)r * (float)r - dy * dy));
        float edge = (float)r - dx;
        for (int ix = 0; ix < r; ix++) {
            float cov = (float)(ix + 1) - edge;
            if (cov <= 0.0f) continue;
            if (cov > 1.0f) cov = 1.0f;
            blend_px(x + ix, py, c, (uint32_t)(cov * (float)a));
        }
        fill_row_a(x + r, py, w - 2 * r, c, a);
        for (int ix = w - r; ix < w; ix++) {
            int rx = w - 1 - ix;
            float cov = (float)(rx + 1) - edge;
            if (cov <= 0.0f) continue;
            if (cov > 1.0f) cov = 1.0f;
            blend_px(x + ix, py, c, (uint32_t)(cov * (float)a));
        }
    }
}

static void fill_circle(int cx, int cy, float r, uint16_t c, uint32_t a)
{
    int x0 = (int)floorf((float)cx - r) - 1, x1 = (int)ceilf((float)cx + r) + 1;
    int y0 = (int)floorf((float)cy - r) - 1, y1 = (int)ceilf((float)cy + r) + 1;
    for (int py = y0; py <= y1; py++) {
        for (int px = x0; px <= x1; px++) {
            float dx = (float)px + 0.5f - (float)cx;
            float dy = (float)py + 0.5f - (float)cy;
            float cov = r - sqrtf(dx * dx + dy * dy) + 0.5f;
            if (cov <= 0.0f) continue;
            if (cov > 1.0f) cov = 1.0f;
            blend_px(px, py, c, (uint32_t)(cov * (float)a));
        }
    }
}

static void draw_ring(int cx, int cy, float r, float thick, uint16_t c, uint32_t a)
{
    int x0 = (int)floorf((float)cx - r - thick) - 1, x1 = (int)ceilf((float)cx + r + thick) + 1;
    int y0 = (int)floorf((float)cy - r - thick) - 1, y1 = (int)ceilf((float)cy + r + thick) + 1;
    for (int py = y0; py <= y1; py++) {
        for (int px = x0; px <= x1; px++) {
            float dx = (float)px + 0.5f - (float)cx;
            float dy = (float)py + 0.5f - (float)cy;
            float d = sqrtf(dx * dx + dy * dy);
            float cov = thick * 0.5f + 0.5f - fabsf(d - r);
            if (cov <= 0.0f) continue;
            if (cov > 1.0f) cov = 1.0f;
            blend_px(px, py, c, (uint32_t)(cov * (float)a));
        }
    }
}

/* arc from angle a0 to a1 (radians, 0 = top, clockwise), stamped with dots */
static void draw_arc(int cx, int cy, float r, float thick, float a0, float a1,
                     uint16_t c, uint32_t a)
{
    if (a1 < a0) return;
    float span = a1 - a0;
    int n = (int)(span * r / 0.7f) + 1;
    if (n < 2) n = 2;
    if (n > 400) n = 400;
    for (int i = 0; i <= n; i++) {
        float t = a0 + span * (float)i / (float)n;
        float px = (float)cx + r * sinf(t);
        float py = (float)cy - r * cosf(t);
        fill_circle((int)lroundf(px), (int)lroundf(py), thick * 0.5f, c, a);
    }
}

static void draw_thick_line(int x0, int y0, int x1, int y1, float thick, uint16_t c)
{
    float dx = (float)(x1 - x0), dy = (float)(y1 - y0);
    float len = sqrtf(dx * dx + dy * dy);
    int n = (int)len + 1;
    if (n < 1) n = 1;
    for (int i = 0; i <= n; i++) {
        float t = (float)i / (float)n;
        fill_circle((int)lroundf((float)x0 + dx * t), (int)lroundf((float)y0 + dy * t),
                    thick * 0.5f, c, 255);
    }
}

/* ------------------------------------------------------------------ */
/* text: ASCII bitmap fonts + 16px 1-bit CJK                           */
/* ------------------------------------------------------------------ */
static const glyph_t *glyph_for(const font_t *f, uint32_t cp)
{
    if (cp == 0xB0) return &f->glyphs[95];
    if (cp >= 32 && cp <= 126) return &f->glyphs[cp - 32];
    return NULL;
}

static uint32_t next_cp(const char **ps)
{
    const unsigned char *s = (const unsigned char *)*ps;
    uint32_t cp = *s++;
    if (cp >= 0xF0) {
        cp = ((cp & 0x07) << 18) | ((s[0] & 0x3F) << 12) | ((s[1] & 0x3F) << 6) | (s[2] & 0x3F);
        s += 3;
    } else if (cp >= 0xE0) {
        cp = ((cp & 0x0F) << 12) | ((s[0] & 0x3F) << 6) | (s[1] & 0x3F);
        s += 2;
    } else if (cp >= 0xC0) {
        cp = ((cp & 0x1F) << 6) | (s[0] & 0x3F);
        s += 1;
    }
    *ps = (const char *)s;
    return cp;
}

static const cjk_glyph_t *cjk_for(uint32_t cp)
{
    if (cp < 0x80) return NULL;
    int lo = 0, hi = font_cjk_count - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        uint16_t v = font_cjk[mid].cp;
        if ((uint32_t)v == cp) return &font_cjk[mid];
        if ((uint32_t)v < cp) lo = mid + 1;
        else hi = mid - 1;
    }
    return NULL;
}

static void draw_ascii_glyph(int pen, int y, const font_t *f, const glyph_t *g,
                             uint16_t c, uint32_t a)
{
    if (!g->w || !g->h) return;
    const uint8_t *rows = f->bitmap + g->off;
    int gx = pen + g->xoff;
    int gy = y + g->yoff;
    for (int row = 0; row < g->h; row++) {
        int py = gy + row;
        if ((unsigned)py >= UI_H) continue;
        const uint8_t *rp = rows + row * g->w;
        uint16_t *dp = &FB[py * UI_W];
        for (int col = 0; col < g->w; col++) {
            uint8_t av = rp[col];
            if (!av) continue;
            int px = gx + col;
            if ((unsigned)px >= UI_W) continue;
            dp[px] = mix565(dp[px], c, ((uint32_t)av * a) / 255);
        }
    }
}

static void draw_cjk_glyph(int x, int y, const cjk_glyph_t *g, uint16_t c, uint32_t a)
{
    for (int row = 0; row < 16; row++) {
        int py = y + row;
        if ((unsigned)py >= UI_H) continue;
        uint16_t bits = (uint16_t)(((uint16_t)g->rows[row * 2] << 8) | g->rows[row * 2 + 1]);
        if (!bits) continue;
        uint16_t *dp = &FB[py * UI_W];
        for (int col = 0; col < 16; col++) {
            if (!(bits & (uint16_t)(0x8000u >> col))) continue;
            int px = x + col;
            if ((unsigned)px >= UI_W) continue;
            dp[px] = mix565(dp[px], c, a);
        }
    }
}

/* ASCII-only width / draw (digits, units, timestamps) */
static int text_w(const font_t *f, const char *s)
{
    int w = 0;
    while (*s) {
        uint32_t cp = next_cp(&s);
        const glyph_t *g = glyph_for(f, cp);
        if (g) w += g->adv;
    }
    return w - 1 > 0 ? w - 1 : 0;
}

static int draw_text(int x, int y, const font_t *f, uint16_t c, uint32_t a, const char *s)
{
    int pen = x;
    while (*s) {
        uint32_t cp = next_cp(&s);
        const glyph_t *g = glyph_for(f, cp);
        if (!g) continue;
        draw_ascii_glyph(pen, y, f, g, c, a);
        pen += g->adv;
    }
    return pen - x;
}

static void draw_text_right(int xr, int y, const font_t *f, uint16_t c, uint32_t a, const char *s)
{
    draw_text(xr - text_w(f, s), y, f, c, a, s);
}

/* mixed ASCII + CJK: advances one code point, CJK top-aligned to y,
 * ASCII baseline aligned to the bottom of the 16px CJK cell */
static int char_w(const font_t *f, uint32_t cp)
{
    if (cjk_for(cp)) return 16;
    const glyph_t *g = glyph_for(f, cp);
    return g ? g->adv : 8;
}

/* ASCII vertical offset inside a mixed run.  A fixed +3px only matches
 * font_sm (16px CJK cell); for font_md / font_lg the digits are taller and
 * would hang below the Chinese text (e.g. "正在聆听 0 秒"), so align the
 * bottom of glyph '0' to row 16 of the CJK cell instead. */
static int mix_shift(const font_t *f)
{
    const glyph_t *zero = glyph_for(f, '0');
    if (!zero || !zero->h) return 3;
    return 16 - ((int)zero->yoff + (int)zero->h);
}

static int draw_one(int x, int y, const font_t *f, uint32_t cp, uint16_t c, uint32_t a)
{
    const cjk_glyph_t *cg = cjk_for(cp);
    if (cg) {
        draw_cjk_glyph(x, y, cg, c, a);
        return 16;
    }
    const glyph_t *g = glyph_for(f, cp);
    if (!g) return 8;
    draw_ascii_glyph(x, y + mix_shift(f), f, g, c, a);
    return g->adv;
}

static int mixed_w(const font_t *f, const char *s)
{
    int w = 0;
    while (*s) {
        uint32_t cp = next_cp(&s);
        w += char_w(f, cp);
    }
    return w > 1 ? w - 1 : 0;
}

static int draw_mixed(int x, int y, const font_t *f, uint16_t c, uint32_t a, const char *s)
{
    int pen = x;
    while (*s) {
        uint32_t cp = next_cp(&s);
        if (cp == '\n') break;
        pen += draw_one(pen, y, f, cp, c, a);
    }
    return pen - x;
}

static void draw_mixed_center(int cx, int y, const font_t *f, uint16_t c, uint32_t a, const char *s)
{
    draw_mixed(cx - mixed_w(f, s) / 2, y, f, c, a, s);
}

static void draw_mixed_right(int xr, int y, const font_t *f, uint16_t c, uint32_t a, const char *s)
{
    draw_mixed(xr - mixed_w(f, s), y, f, c, a, s);
}

/* single-line draw clipped to maxw pixels (used for long SSIDs) */
static int draw_mixed_clip(int x, int y, const font_t *f, uint16_t c, uint32_t a,
                           const char *s, int maxw)
{
    int pen = x;
    while (*s) {
        uint32_t cp = next_cp(&s);
        if (cp == '\n') break;
        int w = char_w(f, cp);
        if (pen - x + w > maxw) break;
        pen += draw_one(pen, y, f, cp, c, a);
    }
    return pen - x;
}

/* horizontally centred single line clipped to maxw pixels */
static void draw_mixed_center_clip(int cx, int y, const font_t *f, uint16_t c, uint32_t a,
                                   const char *s, int maxw)
{
    int w = mixed_w(f, s);
    if (w > maxw) w = maxw;
    draw_mixed_clip(cx - w / 2, y, f, c, a, s, maxw);
}

/* small padlock icon (WiFi encryption hint) */
static void draw_lock(int cx, int cy, uint16_t c, uint32_t a)
{
    fill_rrect(cx - 5, cy - 2, 10, 9, 2, c, a);
    draw_arc(cx, cy - 2, 4.0f, 1.8f, -PI_F * 0.5f, PI_F * 0.5f, c, a);
}

/* solid left/right triangle for list paging buttons */
static void draw_tri(int cx, int cy, int dir, uint16_t c)
{
    for (int dy = -5; dy <= 5; dy++) {
        int w = 6 - (dy < 0 ? -dy : dy);
        if (w < 1) w = 1;
        int x = dir < 0 ? cx + 3 - w : cx - 3;
        fill_rect(x, cy + dy, w, 1, c, 255);
    }
}

/* word/char wrapped mixed text; returns number of lines drawn */
static int draw_wrapped(int x, int y, int maxw, int line_h, const font_t *f,
                        uint16_t c, uint32_t a, const char *s, int max_lines)
{
    int lines = 0;
    int ly = y;
    while (*s && lines < max_lines) {
        const char *line_start = s;
        const char *end = s;
        const char *space_end = NULL;
        int w = 0;
        bool overflow = false;
        while (*s && *s != '\n') {
            const char *p0 = s;
            uint32_t cp = next_cp(&s);
            int cw = char_w(f, cp);
            if (w + cw > maxw && end > line_start) {
                s = p0;
                overflow = true;
                break;
            }
            w += cw;
            end = s;
            if (cp == ' ') space_end = s;
        }
        if (!overflow) {
            if (*s == '\n') s++;
        } else if (space_end && space_end > line_start) {
            end = space_end;
            s = space_end;
        }
        int pen = x;
        const char *p = line_start;
        while (p < end) {
            uint32_t cp = next_cp(&p);
            if (cp == '\n') break;
            pen += draw_one(pen, ly, f, cp, c, a);
        }
        lines++;
        ly += line_h;
    }
    return lines;
}

static void copy_utf8(char *dst, size_t n, const char *src)
{
    if (!dst || n == 0) return;
    if (!src) { dst[0] = 0; return; }
    size_t len = strlen(src);
    if (len >= n) {
        len = n - 1;
        while (len > 0 && (((unsigned char)src[len]) & 0xC0) == 0x80) len--;
    }
    memcpy(dst, src, len);
    dst[len] = 0;
}

/* ------------------------------------------------------------------ */
/* misc shapes                                                         */
/* ------------------------------------------------------------------ */
static void draw_arrow(int x, int y, int w, int h, bool up, uint16_t c)
{
    int stem_h = h - 6;
    int sx = x + (w - 3) / 2;
    if (up) {
        for (int i = 0; i < 6; i++) {
            int tw = 1 + (w - 1) * (i + 1) / 6;
            if ((tw & 1) == 0) tw++;
            fill_row_a(x + (w - tw) / 2, y + i, tw, c, 255);
        }
        fill_rect(sx, y + 6, 3, stem_h, c, 255);
    } else {
        fill_rect(sx, y, 3, stem_h, c, 255);
        for (int i = 0; i < 6; i++) {
            int tw = w - (w - 1) * i / 6;
            if ((tw & 1) == 0) tw++;
            fill_row_a(x + (w - tw) / 2, y + stem_h + i, tw, c, 255);
        }
    }
}

static void draw_card(int x, int y, int w, int h, int r)
{
    fill_rrect(x, y, w, h, r, C_BORDER, 255);
    fill_rrect(x + 1, y + 1, w - 2, h - 2, r - 1, C_CARD, 255);
}

static void draw_bar(int x, int y, int w, int h, float pct, uint16_t color)
{
    if (pct < 0.0f) pct = 0.0f;
    if (pct > 100.0f) pct = 100.0f;
    fill_rrect(x, y, w, h, h / 2, C_TRACK, 255);
    int fw = (int)(pct * (float)w / 100.0f + 0.5f);
    if (fw < h && fw > 0) fw = h;
    if (fw > 0) fill_rrect(x, y, fw, h, h / 2, color, 255);
}

static void draw_spinner(int cx, int cy, float r, int64_t now_ms, uint16_t c)
{
    draw_ring(cx, cy, r, 3.0f, C_TRACK, 255);
    float t = fmodf((float)(now_ms % 60000) * 0.006f, 2.0f * PI_F);
    draw_arc(cx, cy, r, 3.4f, t, t + 1.9f, c, 255);
}

static void draw_mic(int cx, int cy, uint16_t c, uint32_t a)
{
    fill_rrect(cx - 6, cy - 24, 12, 22, 6, c, a);
    draw_arc(cx, cy - 15, 14.0f, 3.0f, PI_F * 0.5f, PI_F * 1.5f, c, a);
    fill_rrect(cx - 2, cy - 1, 4, 8, 1, c, a);
    fill_rrect(cx - 9, cy + 6, 18, 3, 1, c, a);
}

/* visual tab order on screen: 硬盘 (负一屏) is the leftmost tab, then 电脑监控 ... */
static const ui_page_t k_tab_order[UI_PAGE_COUNT] = {
    UI_PAGE_DISK, UI_PAGE_MONITOR, UI_PAGE_VOICE, UI_PAGE_DOUBAO_VOICE,
    UI_PAGE_WB, UI_PAGE_DB, UI_PAGE_WIFI
};
/* circular swipe order (K0/K2, swipe, next-page): matches the on-screen tabs
 * from 电脑监控 rightwards, wrapping 无线网络 -> 硬盘 -> 电脑监控 */
static const ui_page_t k_page_ring[UI_PAGE_COUNT] = {
    UI_PAGE_MONITOR, UI_PAGE_VOICE, UI_PAGE_DOUBAO_VOICE,
    UI_PAGE_WB, UI_PAGE_DB, UI_PAGE_WIFI, UI_PAGE_DISK
};
static void draw_pager(int active)
{
    const uint16_t cols[UI_PAGE_COUNT] = { C_PINK, C_CYAN, C_VIOLET, C_ORANGE, C_GREEN, C_BLUE, C_AMBER };
    const int w = 10, h = 4, gap = 3;
    int total = UI_PAGE_COUNT * w + (UI_PAGE_COUNT - 1) * gap;
    int x0 = (UI_W - total) / 2, y = 11;
    for (int i = 0; i < UI_PAGE_COUNT; i++) {
        int x = x0 + i * (w + gap);
        fill_rrect(x, y, w, h, 2, C_TRACK, 255);
        fill_rrect(x, y, w, h, 2, cols[i], k_tab_order[i] == (ui_page_t)active ? 255 : 110);
    }
}

static const char *page_title(ui_page_t p)
{
    switch (p) {
    case UI_PAGE_VOICE:        return "腾讯语音助手";
    case UI_PAGE_DOUBAO_VOICE: return "豆包语音助手";
    case UI_PAGE_WB:    return "签腾讯";
    case UI_PAGE_DB:    return "豆包签到";
    case UI_PAGE_WIFI:  return "无线网络";
    case UI_PAGE_DISK:  return "硬盘";
    default:            return "电脑监控";
    }
}

static uint16_t page_accent(ui_page_t p)
{
    switch (p) {
    case UI_PAGE_VOICE:        return C_VIOLET;
    case UI_PAGE_DOUBAO_VOICE: return C_ORANGE;
    case UI_PAGE_WB:    return C_GREEN;
    case UI_PAGE_DB:    return C_BLUE;
    case UI_PAGE_WIFI:  return C_AMBER;
    case UI_PAGE_DISK:  return C_PINK;
    default:            return C_CYAN;
    }
}

/* ------------------------------------------------------------------ */
/* formatting helpers                                                  */
/* ------------------------------------------------------------------ */
/* split a speed into numeric part + unit so callers can draw the number
 * large and style the unit separately (disk page colours units by scale) */
static void fmt_speed_parts(char *num, size_t nn, const char **unit, float bps)
{
    if (bps < 0.0f) bps = 0.0f;
    if (bps >= 1024.0f * 1024.0f * 1024.0f) {
        snprintf(num, nn, "%.2f", bps / (1024.0f * 1024.0f * 1024.0f));
        *unit = "GB/s";
    } else if (bps >= 1024.0f * 1024.0f * 100.0f) {
        snprintf(num, nn, "%.0f", bps / (1024.0f * 1024.0f));
        *unit = "MB/s";
    } else if (bps >= 1024.0f * 1024.0f) {
        snprintf(num, nn, "%.1f", bps / (1024.0f * 1024.0f));
        *unit = "MB/s";
    } else if (bps >= 1024.0f) {
        snprintf(num, nn, "%.0f", bps / 1024.0f);
        *unit = "KB/s";
    } else if (bps >= 100.0f) {
        snprintf(num, nn, "%.0f", bps);
        *unit = "B/s";
    } else {
        snprintf(num, nn, "0");
        *unit = "KB/s";
    }
}

static void fmt_speed(char *out, size_t n, float bps)
{
    char num[16];
    const char *unit = "";
    fmt_speed_parts(num, sizeof(num), &unit, bps);
    snprintf(out, n, "%s%s", num, unit);
}

static uint16_t speed_unit_color(float bps)
{
    if (bps >= 1024.0f * 1024.0f * 1024.0f) return C_RED;    /* GB/s */
    if (bps >= 1024.0f * 1024.0f) return C_AMBER;            /* MB/s */
    return C_DIM;
}

/* ------------------------------------------------------------------ */
/* state                                                               */
/* ------------------------------------------------------------------ */
#define SPLASH_MS 900
#define VTEXT_MAX 128

typedef enum {
    WVIEW_LIST = 0,       /* scanned AP list */
    WVIEW_PASS,           /* password keyboard */
    WVIEW_CONNECTING,     /* connecting / failed / connected card */
} wifi_view_t;

#define WPASS_MAX 64
#define WROWS_PER_PAGE 4
#define KB_Y0 86
#define KB_H 28
#define KB_STEP 31            /* key width 29 + gap 2 */
#define KB_X0 4

enum {
    K_NONE = 0,
    K_SHIFT = 0x100,
    K_SYM,
    K_ABC,
    K_DEL,
    K_CANCEL,
    K_SPACE,
    K_OK,
};

typedef struct {
    ui_stats_t st;
    bool       have_st;
    uint32_t   st_seq;
    ui_page_t  page;
    bool       live;
    bool       usb_link;          /* USB-Serial/JTAG host connected */
    int64_t    boot_ms;
    bool       splash;
    float      cpu, gpu, ram, vram, net_rx, net_tx;

    /* voice pages (腾讯语音助手 / 豆包语音助手 share one session state) */
    ui_voice_state_t vstate;
    ui_page_t  vpage;             /* page that started the current session */
    char       vtext[VTEXT_MAX];
    int        vsecs;
    float      vlevel, vlevel_tgt;
    bool       mic_ok;

    /* workbuddy page */
    ui_wb_t    wb;

    /* doubao check-in page */
    ui_db_t    db;

    /* wifi page */
    net_status_t net;
    wifi_view_t  wview;
    int          wsel;            /* selected AP index in net.aps */
    int          wpage;           /* list page (4 APs per page) */
    char         wpass[WPASS_MAX + 1];
    int          wlen;
    int          wkbd;            /* 0 lower, 1 upper, 2 symbols */

    /* disk page (负一屏) */
    int        dpage;             /* first visible row / UI_DISKS_PER_PAGE */

    /* redraw bookkeeping */
    int        anim;
    bool       dirty;
} ui_ctx_t;

static ui_ctx_t U;

/* top-bar status icons: WiFi, USB serial and console service are three
 * independent links, drawn as icons on the right.
 *   WiFi  green = joined AP, amber = connecting, red = failed, faint = no creds
 *   plug  green = USB-Serial/JTAG host connected, faint = not connected
 *   screen green = PC console pushing telemetry (any transport), faint = none */
static void draw_icon_wifi(int cx, int cy, uint16_t c)
{
    int by = cy + 4;
    fill_circle(cx, by, 1.7f, c, 255);
    draw_arc(cx, by, 3.6f, 1.35f, -PI_F * 0.5f, PI_F * 0.5f, c, 255);
    draw_arc(cx, by, 6.5f, 1.35f, -PI_F * 0.5f, PI_F * 0.5f, c, 255);
    draw_arc(cx, by, 9.4f, 1.35f, -PI_F * 0.5f, PI_F * 0.5f, c, 255);
}

static void draw_icon_usb(int cx, int cy, uint16_t c)
{
    fill_rrect(cx - 3, cy - 4, 9, 8, 2, c, 255);   /* plug body */
    fill_rect(cx - 7, cy - 2, 4, 2, c, 255);       /* top pin */
    fill_rect(cx - 7, cy + 1, 4, 2, c, 255);       /* bottom pin */
    fill_rect(cx + 6, cy - 1, 3, 2, c, 255);       /* cable stub */
}

static void draw_icon_service(int cx, int cy, uint16_t c)
{
    fill_rrect(cx - 7, cy - 6, 14, 9, 2, c, 255);      /* screen */
    fill_rrect(cx - 5, cy - 4, 10, 5, 1, C_BG, 255);   /* screen cut-out */
    fill_rect(cx - 2, cy + 3, 4, 2, c, 255);           /* neck */
    fill_rect(cx - 5, cy + 5, 10, 2, c, 255);          /* foot */
}

static void draw_links(void)
{
    uint16_t wcol;
    switch (U.net.state) {
    case NET_STATE_CONNECTED:  wcol = C_GREEN; break;
    case NET_STATE_CONNECTING: wcol = C_AMBER; break;
    case NET_STATE_FAILED:     wcol = C_RED;   break;
    default:                   wcol = C_FAINT; break;
    }
    uint16_t col[3] = { wcol, U.usb_link ? C_GREEN : C_FAINT, U.live ? C_GREEN : C_FAINT };
    const int gap = 26, cy = 15;
    int cx = 310 - 9;                  /* right-most icon centre, 9 px slot half-width */
    draw_icon_service(cx, cy, col[2]);
    cx -= gap;
    draw_icon_usb(cx, cy, col[1]);
    cx -= gap;
    draw_icon_wifi(cx, cy, col[0]);
}

/* shared top bar: Chinese title, 6-page pager, three status icons */
static void draw_top(const char *title, uint16_t accent, int page_idx)
{
    draw_mixed(10, 6, &font_md, accent, 255, title);
    draw_pager(page_idx);
    draw_links();
    fill_rect(0, 29, UI_W, 1, C_DIVIDER, 255);
}


static float ease(float cur, float tgt, float k, float snap_eps)
{
    float d = tgt - cur;
    if (fabsf(d) <= snap_eps) return tgt;
    return cur + d * k;
}

static float vram_pct_of(const ui_stats_t *st)
{
    if (!st->has_gpu || st->vram_total_gb <= 0.01f) return 0.0f;
    float p = st->vram_used_gb / st->vram_total_gb * 100.0f;
    if (p < 0.0f) p = 0.0f;
    if (p > 100.0f) p = 100.0f;
    return p;
}

/* ------------------------------------------------------------------ */
/* splash                                                              */
/* ------------------------------------------------------------------ */
static void render_splash(int64_t now_ms)
{
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);

    fill_rrect(140, 64, 40, 4, 2, C_CYAN, 255);
    draw_mixed_center(160, 80, &font_lg, C_TXT, 255, "桌面助手");
    draw_mixed_center(160, 108, &font_sm, C_DIM, 255, "电脑监控 · 双语音助手 · 签腾讯");

    int phase = (int)((now_ms / 80) % 12);
    for (int i = 0; i < 4; i++) {
        int lit = (i == phase / 3);
        fill_circle(146 + i * 10, 148, 2.2f, lit ? C_CYAN : C_FAINT, 255);
    }
    draw_mixed_center(160, 174, &font_sm, C_FAINT, 255, "正在启动");
}

/* ------------------------------------------------------------------ */
/* waiting screen (PC agent offline / WiFi not joined)                 */
/* ------------------------------------------------------------------ */
static const char *wifi_fail_text(int reason)
{
    switch (reason) {
    case 201: return "找不到该网络";
    case 2: case 14: case 15: case 202: case 204: return "密码错误";
    case 205: return "连接超时";
    default:  return "连接失败，请重试";
    }
}

static void render_wait(int64_t now_ms)
{
    char buf[96];
    const net_status_t *n = &U.net;
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    draw_top(page_title(U.page), page_accent(U.page), (int)U.page);

    draw_card(22, 42, 276, 150, 14);

    if (n->state == NET_STATE_CONNECTED) {
        /* pulse */
        int phase = (int)((now_ms / 85) % 22);
        float t = (float)phase / 22.0f;
        float rr = 15.0f + t * 14.0f;
        uint32_t ra = (uint32_t)((1.0f - t) * (1.0f - t) * 190.0f);
        draw_ring(160, 78, rr, 2.0f, C_CYAN, ra);
        fill_circle(160, 78, 10.0f, C_CYAN, 255);
        fill_circle(160, 78, 4.0f, C_BG, 255);

        draw_mixed_center(160, 102, &font_md, C_TXT, 255, "等待电脑连接");
        snprintf(buf, sizeof(buf), "WiFi %s", n->ssid);
        draw_mixed_center_clip(160, 124, &font_sm, C_GREEN, 255, buf, 240);
        snprintf(buf, sizeof(buf), "IP %s", n->ip);
        draw_text(160 - text_w(&font_sm, buf) / 2, 142, &font_sm, C_DIM, 255, buf);
        draw_mixed_center(160, 162, &font_sm, C_DIM, 255, "请打开电脑端 BOX3 控制台");
    } else if (n->state == NET_STATE_CONNECTING) {
        draw_spinner(160, 78, 17.0f, now_ms, C_CYAN);
        draw_mixed_center(160, 104, &font_md, C_TXT, 255, "正在连接无线网络");
        snprintf(buf, sizeof(buf), "%s", n->ssid);
        draw_mixed_center_clip(160, 128, &font_md, C_CYAN, 255, buf, 240);
        draw_mixed_center(160, 156, &font_sm, C_DIM, 255, "等待网络连接，请稍候");
    } else {
        uint16_t ic = n->state == NET_STATE_FAILED ? C_RED : C_AMBER;
        draw_ring(160, 74, 17.0f, 3.0f, ic, 230);
        fill_circle(160, 74, 4.0f, ic, 255);
        if (n->state == NET_STATE_FAILED) {
            draw_mixed_center(160, 100, &font_md, C_RED, 255, "连接无线网络失败");
            if (n->ssid[0]) {
                snprintf(buf, sizeof(buf), "%s %s", n->ssid, wifi_fail_text(n->fail_reason));
                draw_mixed_center_clip(160, 122, &font_sm, C_DIM, 255, buf, 250);
            } else {
                draw_mixed_center(160, 122, &font_sm, C_DIM, 255, wifi_fail_text(n->fail_reason));
            }
        } else {
            draw_mixed_center(160, 100, &font_md, C_TXT, 255, "尚未连接无线网络");
            draw_mixed_center(160, 124, &font_sm, C_DIM, 255, "点击屏幕，选择 WiFi 并输入密码");
        }
        if (n->ble_ready) {
            snprintf(buf, sizeof(buf), "也可用电脑蓝牙配网 · %s", n->ble_name);
        } else {
            snprintf(buf, sizeof(buf), "电脑蓝牙配网暂不可用");
        }
        draw_mixed_center(160, 154, &font_sm, C_AMBER, 230, buf);
        draw_mixed_center(160, 172, &font_sm, C_FAINT, 255, "连接 WiFi 后无需数据线即可连接电脑");
    }

    draw_mixed_center(160, 204, &font_sm, C_DIM, 255, "K2 上一页   K1 腾讯语音   K0 下一页");
    draw_mixed_center(160, 220, &font_sm, C_FAINT, 255, "左右滑动或点击顶部切换页面");
}

/* ------------------------------------------------------------------ */
/* page 0: PC monitor                                                  */
/* ------------------------------------------------------------------ */
/* Temperature colour thresholds (°C); keep in sync with pc/pcmon.py
 * TEMP_WARN/TEMP_HOT and pc/gui/src/components/MonitorTab.vue TEMP_RULES.
 * normal: temp < warn, warm: warn <= temp < hot, hot: temp >= hot */
#define TEMP_CPU_WARN 80.0f
#define TEMP_CPU_HOT  90.0f
#define TEMP_GPU_WARN 75.0f
#define TEMP_GPU_HOT  85.0f
#define TEMP_RAM_WARN 55.0f
#define TEMP_RAM_HOT  65.0f

static uint16_t temp_color(float t, float warn, float hot)
{
    if (t >= hot) return C_RED;
    if (t >= warn) return C_AMBER;
    return C_GREEN;
}

static void draw_metric_card(int x, int y, int w, int h, const char *label, uint16_t accent,
                             bool avail, float pct, const char *sub, const char *na_text,
                             bool show_temp, float temp, float t_warn, float t_hot)
{
    char buf[24];
    draw_card(x, y, w, h, 12);
    draw_mixed(x + 10, y + 4, &font_md, accent, 255, label);
    if (avail && sub && sub[0])
        draw_text_right(x + w - 10, y + 7, &font_sm, C_DIM, 255, sub);

    if (!avail) {
        draw_mixed(x + 10, y + 30, &font_lg, C_FAINT, 255, na_text ? na_text : "不可用");
        draw_bar(x + 10, y + 56, w - 20, 6, 0.0f, accent);
        return;
    }

    int pi = (int)lroundf(pct);
    if (pi < 0) pi = 0;
    if (pi > 100) pi = 100;
    snprintf(buf, sizeof(buf), "%d", pi);
    int bw = draw_text(x + 8, y + 11, &font_big, C_TXT, 255, buf);
    draw_text(x + 8 + bw + 1, y + 35, &font_lg, C_DIM, 255, "%");

    /* temperature on the right of the big percentage (CPU / GPU / RAM cards) */
    if (show_temp) {
        if (temp > -50.0f) {
            snprintf(buf, sizeof(buf), "%d°C", (int)lroundf(temp));
            draw_text_right(x + w - 10, y + 36, &font_lg, temp_color(temp, t_warn, t_hot), 255, buf);
        } else {
            draw_text_right(x + w - 10, y + 38, &font_sm, C_FAINT, 255, "--°C");
        }
    }

    uint16_t col = pi >= 90 ? C_RED : (pi >= 75 ? C_AMBER : accent);
    draw_bar(x + 10, y + 56, w - 20, 6, pct, col);
}

/* CPU / GPU power tag in the top-right corner of a metric card: just "NN W" */
static void draw_power_tag(int x, int y, int w, float pwr)
{
    char buf[16];
    if (pwr > -50.0f) {
        snprintf(buf, sizeof(buf), "%d W", (int)lroundf(pwr));
        draw_text_right(x + w - 10, y + 4, &font_md, C_TXT, 255, buf);
    } else {
        draw_text_right(x + w - 10, y + 5, &font_sm, C_FAINT, 255, "-- W");
    }
}

static void render_monitor(const ui_stats_t *st, int64_t now_ms)
{
    char buf[40], sub[28];
    (void)now_ms;
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    draw_top("电脑监控", C_CYAN, 0);

    /* ---------------- network + power strip (top) ---------------- */
    const int nx = 8, ny = 33, nw = 304, nh = 50;
    draw_card(nx, ny, nw, nh, 12);

    /* three columns: download | upload | whole-machine power */
    draw_mixed(nx + 8, ny + 6, &font_md, C_GREEN, 255, "下载");
    draw_arrow(nx + 8, ny + 28, 9, 12, false, C_GREEN);
    fmt_speed(buf, sizeof(buf), U.net_rx);
    draw_text(nx + 21, ny + 22, &font_lg, C_TXT, 255, buf);

    fill_rect(nx + 104, ny + 9, 1, nh - 18, C_DIVIDER, 255);

    draw_mixed(nx + 112, ny + 6, &font_md, C_PINK, 255, "上传");
    draw_arrow(nx + 112, ny + 28, 9, 12, true, C_PINK);
    fmt_speed(buf, sizeof(buf), U.net_tx);
    draw_text(nx + 125, ny + 22, &font_lg, C_TXT, 255, buf);

    fill_rect(nx + 208, ny + 9, 1, nh - 18, C_DIVIDER, 255);

    draw_mixed(nx + 216, ny + 6, &font_md, C_AMBER, 255, "整机功耗");
    if (st->sys_pwr > -50.0f) {
        snprintf(buf, sizeof(buf), "%d W", (int)lroundf(st->sys_pwr));
        draw_text(nx + 216, ny + 22, &font_lg, C_TXT, 255, buf);
    } else {
        draw_text(nx + 216, ny + 24, &font_lg, C_FAINT, 255, "-- W");
    }

    /* ---------------- 2x2 metric cards ---------------- */
    const int cw = 148, ch = 70, x1 = 8, x2 = 164, y1 = 88, y2 = 163;

    draw_metric_card(x1, y1, cw, ch, "处理器", C_CYAN, true, U.cpu, NULL, NULL,
                     true, st->ctemp, TEMP_CPU_WARN, TEMP_CPU_HOT);
    draw_power_tag(x1, y1, cw, st->cpu_pwr);

    draw_metric_card(x2, y1, cw, ch, "显卡", C_VIOLET, st->has_gpu, U.gpu, NULL, "未检测到显卡",
                     true, st->gpu_temp, TEMP_GPU_WARN, TEMP_GPU_HOT);
    draw_power_tag(x2, y1, cw, st->gpu_pwr);

    if (st->ram_total_gb >= 100.0f)
        snprintf(sub, sizeof(sub), "%.0f/%.0f GB", st->ram_used_gb, st->ram_total_gb);
    else
        snprintf(sub, sizeof(sub), "%.1f/%.1f GB", st->ram_used_gb, st->ram_total_gb);
    draw_metric_card(x1, y2, cw, ch, "内存", C_AMBER, true, U.ram, sub, NULL,
                     true, st->ram_temp, TEMP_RAM_WARN, TEMP_RAM_HOT);

    bool vram_ok = st->has_gpu && st->vram_total_gb > 0.01f;
    if (vram_ok) {
        if (st->vram_total_gb >= 100.0f)
            snprintf(sub, sizeof(sub), "%.0f/%.0f GB", st->vram_used_gb, st->vram_total_gb);
        else
            snprintf(sub, sizeof(sub), "%.1f/%.1f GB", st->vram_used_gb, st->vram_total_gb);
    } else {
        sub[0] = 0;
    }
    draw_metric_card(x2, y2, cw, ch, "显存", C_PINK, vram_ok, U.vram, sub, "未检测到显存",
                     false, 0.0f, 0.0f, 0.0f);
}

/* ------------------------------------------------------------------ */
/* page 4: disks (负一屏, sits left of the monitor page)               */
/* ------------------------------------------------------------------ */
static void render_disk(const ui_stats_t *st, int64_t now_ms)
{
    char buf[48], title[32];
    (void)now_ms;
    int cnt = st->disk_count;
    if (cnt < 0) cnt = 0;
    if (cnt > UI_MAX_DISKS) cnt = UI_MAX_DISKS;
    int pages = cnt > 0 ? (cnt + UI_DISKS_PER_PAGE - 1) / UI_DISKS_PER_PAGE : 0;
    if (U.dpage > pages - 1) U.dpage = pages > 0 ? pages - 1 : 0;
    if (U.dpage < 0) U.dpage = 0;

    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    if (pages > 1) snprintf(title, sizeof(title), "硬盘 %d/%d", U.dpage + 1, pages);
    else snprintf(title, sizeof(title), "硬盘");
    draw_top(title, C_PINK, (int)UI_PAGE_DISK);

    if (cnt == 0) {
        draw_card(30, 60, 260, 118, 14);
        draw_mixed_center(160, 78, &font_md, C_TXT, 255, "暂无硬盘信息");
        draw_mixed_center(160, 106, &font_sm, C_DIM, 255, "请确认电脑端控制台已连接并推送数据");
        draw_mixed_center(160, 132, &font_sm, C_FAINT, 255, "每屏 5 块硬盘 · 容量占用 + 读写速度");
        draw_mixed_center(160, 154, &font_sm, C_FAINT, 255, "超过 5 块时上下滑动查看");
        return;
    }

    int first = U.dpage * UI_DISKS_PER_PAGE;
    for (int i = 0; i < UI_DISKS_PER_PAGE; i++) {
        int idx = first + i;
        if (idx >= cnt) break;
        const ui_disk_t *d = &st->disks[idx];
        const int x = 6, w = UI_W - 12, h = 39, ry = 30 + i * 41;

        draw_card(x, ry, w, h, 9);

        float pct = d->pct;
        if (pct < 0.0f) pct = 0.0f;
        if (pct > 100.0f) pct = 100.0f;
        uint16_t col = pct >= 90.0f ? C_RED : (pct >= 75.0f ? C_AMBER : C_GREEN);
        int fw = (int)((float)(w - 2) * pct / 100.0f + 0.5f);
        if (fw > 0) fill_rrect(x + 1, ry + 1, fw < w - 2 ? fw : w - 2, h - 2, 8, col, 34);

        /* left column: volume name + used percent (font_lg), capacity under it */
        int pen = x + 10;
        pen += draw_mixed(pen, ry + 2, &font_lg, C_PINK, 255, d->name);
        snprintf(buf, sizeof(buf), " %d%%", (int)lroundf(pct));
        draw_mixed(pen, ry + 2, &font_lg, col, 255, buf);

        snprintf(buf, sizeof(buf), "%.1f/%.1f GB", d->used_gb, d->total_gb);
        const font_t *capf = &font_md;
        int capw = mixed_w(capf, buf);
        if (capw > 104) {                      /* 5-digit GB: drop to font_sm */
            capf = &font_sm;
            capw = mixed_w(capf, buf);
        }
        draw_mixed(x + 10, ry + 20, capf, C_DIM, 255, buf);

        /* right side: read / write on fixed columns so changing digit
         * counts never shift the labels; numbers are right-aligned in a
         * 44 px field, units start at a fixed x (font_sm) and are coloured
         * by magnitude (<MB dim, MB amber, GB red) */
        char rsp[16], wsp[16];
        const char *runit = "", *wunit = "";
        fmt_speed_parts(rsp, sizeof(rsp), &runit, d->rd_bps);
        fmt_speed_parts(wsp, sizeof(wsp), &wunit, d->wr_bps);
        const int sy = ry + 11;
        const int numw = 44;
        const int rlab = 120, rnum = 181;   /* read:  label 120..135, value right edge 181 */
        const int wlab = 217, wnum = 278;   /* write: label 217..232, value right edge 278 */
        const font_t *rf = text_w(&font_lg, rsp) > numw ? &font_md : &font_lg;
        const font_t *wf = text_w(&font_lg, wsp) > numw ? &font_md : &font_lg;
        draw_mixed(rlab, sy, &font_md, C_GREEN, 255, "读");
        draw_mixed(rnum - text_w(rf, rsp), sy, rf, C_TXT, 255, rsp);
        draw_mixed(rnum + 2, sy, &font_sm, speed_unit_color(d->rd_bps), 255, runit);
        draw_mixed(wlab, sy, &font_md, C_PINK, 255, "写");
        draw_mixed(wnum - text_w(wf, wsp), sy, wf, C_TXT, 255, wsp);
        draw_mixed(wnum + 2, sy, &font_sm, speed_unit_color(d->wr_bps), 255, wunit);
    }

    /* slim scroll bar in the right margin when there is more than one screen */
    if (pages > 1) {
        const int sx = UI_W - 5, sy = 32, sh = 200;
        fill_rrect(sx, sy, 3, sh, 1, C_TRACK, 255);
        int th = sh / pages;
        if (th < 18) th = 18;
        int ty = sy + (sh - th) * U.dpage / (pages - 1);
        fill_rrect(sx, ty, 3, th, 1, C_PINK, 255);
    }
}

/* ------------------------------------------------------------------ */
/* page 1: voice                                                       */
/* ------------------------------------------------------------------ */

/* Real microphone-driven bars: per-bar gains and staggered envelopes turn
 * the shared RMS into a lively but genuinely sound-responsive strip. */
#define VOICE_BARS 23
static float s_bar_lvl[VOICE_BARS];
static const float s_bar_gain[VOICE_BARS] = {
    0.62f, 0.90f, 0.72f, 1.02f, 0.68f, 0.96f, 0.80f, 1.08f,
    0.70f, 0.94f, 0.84f, 0.64f, 1.00f, 0.78f, 1.04f, 0.74f,
    0.90f, 0.66f, 0.98f, 0.82f, 1.02f, 0.76f, 0.92f,
};

static void voice_bars_reset(void)
{
    for (int i = 0; i < VOICE_BARS; i++) s_bar_lvl[i] = 0.0f;
}

static void voice_bars_step(float lvl, float dt_s)
{
    if (dt_s <= 0.0f) dt_s = 0.02f;
    for (int i = 0; i < VOICE_BARS; i++) {
        float tgt = lvl * s_bar_gain[i];
        if (tgt > 1.0f) tgt = 1.0f;
        float tc = tgt > s_bar_lvl[i] ? (0.014f + 0.0010f * (float)i)
                                      : (0.050f + 0.0035f * (float)i);
        float k = 1.0f - expf(-dt_s / tc);
        s_bar_lvl[i] += (tgt - s_bar_lvl[i]) * k;
    }
}

static void render_voice(int64_t now_ms)
{
    const bool is_db = (U.page == UI_PAGE_DOUBAO_VOICE);
    const char *title = is_db ? "豆包语音助手" : "腾讯语音助手";
    const uint16_t accent = is_db ? C_ORANGE : C_VIOLET;
    /* the shared session state is only shown on the page that owns it */
    const ui_voice_state_t vs = (U.vpage == U.page) ? U.vstate : UI_VOICE_IDLE;
    char mainbuf[40];
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    draw_top(title, accent, (int)U.page);

    /* smaller disc so the status text below has room to breathe */
    const int cx = 160, cy = 74, R = 28;
    uint16_t col = C_DIM;
    const char *main_t = "点击说话";
    const char *hint = "按 K1 键或点击屏幕开始";
    const char *card_t = is_db ? "说话 · 识别 · 发送到豆包工作"
                               : "说话 · 识别 · 发送到 WorkBuddy";
    bool show_mic = true;

    switch (vs) {
    case UI_VOICE_LISTENING:
        col = C_CYAN;
        snprintf(mainbuf, sizeof(mainbuf), "正在聆听 %d 秒", U.vsecs);
        main_t = mainbuf;
        hint = "再按一下或点击屏幕结束";
        card_t = is_db ? "正在录音，将发送到豆包工作" : "正在录音，将发送到 WorkBuddy";
        break;
    case UI_VOICE_THINKING:
        col = accent;
        main_t = "正在识别...";
        hint = "本地识别，请稍候";
        card_t = "正在识别语音";
        break;
    case UI_VOICE_SENT:
        col = C_GREEN;
        main_t = "已发送";
        hint = is_db ? "文字已送入豆包工作当前对话" : "文字已送入 WorkBuddy 当前对话";
        card_t = is_db ? "已发送到豆包工作" : "已发送到 WorkBuddy";
        show_mic = false;
        break;
    case UI_VOICE_ERROR:
        col = C_RED;
        main_t = "语音失败";
        hint = "请查看电脑端提示";
        card_t = "请查看电脑端程序提示";
        show_mic = false;
        break;
    default:
        col = accent;
        break;
    }
    if (!U.mic_ok) {
        col = C_AMBER;
        main_t = "麦克风不可用";
        hint = "未检测到板载麦克风";
        card_t = "请检查麦克风硬件";
        show_mic = false;
    }

    /* disc background + state ring */
    fill_circle(cx, cy, (float)R, C_CARD, 255);
    draw_ring(cx, cy, (float)R, 3.0f, C_TRACK, 255);

    if (U.mic_ok && vs == UI_VOICE_LISTENING) {
        for (int k = 0; k < 3; k++) {
            float t = fmodf((float)(now_ms % 2100) / 2100.0f + (float)k / 3.0f, 1.0f);
            float rr = (float)R + t * 10.0f;
            uint32_t aa = (uint32_t)((1.0f - t) * (1.0f - t) * 165.0f);
            draw_ring(cx, cy, rr, 2.2f, C_CYAN, aa);
        }
        draw_ring(cx, cy, (float)R, 3.0f, C_CYAN, 255);
        uint32_t glow = (uint32_t)(18.0f + U.vlevel * 52.0f);
        fill_circle(cx, cy, (float)(R - 3), C_CYAN, glow);
    } else if (U.mic_ok && vs == UI_VOICE_THINKING) {
        draw_spinner(cx, cy, (float)R, now_ms, accent);
    } else {
        draw_ring(cx, cy, (float)R, 3.0f, col, (vs == UI_VOICE_IDLE && U.mic_ok) ? 150 : 255);
    }

    /* center icon */
    if (show_mic) {
        uint16_t mc = vs == UI_VOICE_IDLE ? C_DIM : col;
        draw_mic(cx, cy + 5, mc, 255);
    } else if (vs == UI_VOICE_SENT && U.mic_ok) {
        draw_thick_line(cx - 12, cy, cx - 4, cy + 9, 4.5f, C_GREEN);
        draw_thick_line(cx - 4, cy + 9, cx + 13, cy - 10, 4.5f, C_GREEN);
    } else {
        draw_thick_line(cx - 10, cy - 10, cx + 10, cy + 10, 4.5f, col);
        draw_thick_line(cx + 10, cy - 10, cx - 10, cy + 10, 4.5f, col);
    }

    /* volume bars: real mic envelopes, symmetric around y = 122 */
    const int nbars = 23, bw = 5, gap = 4, bx0 = 59, bcy = 122, maxh = 18;
    float lvl = U.mic_ok ? U.vlevel : 0.0f;
    for (int i = 0; i < nbars; i++) {
        int bh;
        uint16_t bc;
        uint32_t ba;
        if (vs == UI_VOICE_LISTENING && U.mic_ok) {
            bh = 4 + (int)(s_bar_lvl[i] * (float)(maxh - 4) + 0.5f);
            bc = lvl > 0.62f ? accent : C_CYAN;
            ba = 255;
        } else {
            bh = (vs == UI_VOICE_THINKING) ? 3 : 2;
            bc = U.mic_ok ? C_DIM : C_FAINT;
            ba = 120;
        }
        if (bh < 3) bh = 3;
        if (bh > maxh) bh = maxh;
        int bx = bx0 + i * (bw + gap);
        fill_rrect(bx, bcy - bh / 2, bw, bh, 2, bc, ba);
    }

    /* state text */
    uint16_t mcol = (vs == UI_VOICE_IDLE && U.mic_ok) ? C_TXT : col;
    if (U.mic_ok && vs == UI_VOICE_IDLE) mcol = C_TXT;
    draw_mixed_center(160, 135, &font_lg, mcol, 255, main_t);
    draw_mixed_center(160, 157, &font_sm, C_DIM, 255, hint);

    /* subtitle / transcript card */
    draw_card(10, 185, 300, 47, 10);
    if (U.vtext[0] && vs != UI_VOICE_IDLE) {
        draw_wrapped(20, 190, 280, 20, &font_md, C_TXT, 255, U.vtext, 2);
    } else {
        draw_mixed_center(160, 200, &font_sm, C_FAINT, 255, card_t);
    }
}

/* ------------------------------------------------------------------ */
/* page 2: workbuddy credits + check-in                                */
/* ------------------------------------------------------------------ */
static void render_wb(int64_t now_ms)
{
    char buf[72], num[24];
    const ui_wb_t *w = &U.wb;
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    draw_top("签腾讯", C_GREEN, 2);

    if (!w->valid) {
        draw_card(36, 46, 248, 148, 14);
        if (w->loading) {
            draw_spinner(160, 88, 20.0f, now_ms, C_GREEN);
            draw_mixed_center(160, 120, &font_lg, C_TXT, 255, "正在查询积分");
            draw_mixed_center(160, 144, &font_sm, C_DIM, 255, "正在读取账户数据");
        } else {
            fill_circle(160, 80, 16.0f, C_AMBER, 255);
            draw_mixed_center(160, 72, &font_lg, C_BG, 255, "!");
            draw_mixed_center(160, 108, &font_lg, C_TXT, 255, "暂无积分数据");
            draw_mixed_center(160, 132, &font_sm, C_DIM, 255, "按 K0 键或点击屏幕同步");
            if (w->status[0])
                draw_mixed_center(160, 154, &font_sm, C_AMBER, 255, w->status);
        }
        draw_mixed_center(160, 210, &font_sm, C_FAINT, 255, "每日自动签到");
        return;
    }

    uint16_t acc = w->ok ? C_GREEN : C_AMBER;

    /* ---- credits hero card ---- */
    draw_card(8, 34, 304, 94, 12);
    draw_mixed(20, 42, &font_md, C_DIM, 255, "剩余积分");
    if (w->earned > 0) {
        draw_mixed_right(300, 40, &font_sm, C_DIM, 255, "本期已得");
        snprintf(buf, sizeof(buf), "+%d", w->earned);
        const font_t *ef = &font_lg;
        int ew = text_w(ef, buf);
        if (ew > 76) { ef = &font_md; ew = text_w(ef, buf); }
        draw_text(300 - ew, ef == &font_lg ? 54 : 59, ef, C_GREEN, 255, buf);
    }

    float bal = w->bal < 0.0f ? 0.0f : w->bal;
    int ipart = (int)bal;
    int fpart = (int)((bal - (float)ipart) * 100.0f + 0.5f);
    if (fpart >= 100) { ipart++; fpart -= 100; }
    snprintf(num, sizeof(num), "%d", ipart);
    int bw = draw_text(18, 56, &font_big, C_TXT, 255, num);
    snprintf(buf, sizeof(buf), ".%02d", fpart);
    draw_text(18 + bw + 1, 80, &font_lg, C_DIM, 255, buf);
    if (w->tot > 0.0f) {
        draw_mixed_right(300, 78, &font_sm, C_DIM, 255, "总额");
        snprintf(buf, sizeof(buf), "%.0f", w->tot);
        const font_t *tf = &font_lg;
        int tw = text_w(tf, buf);
        if (tw > 76) { tf = &font_md; tw = text_w(tf, buf); }
        draw_text(300 - tw, tf == &font_lg ? 92 : 97, tf, C_TXT, 255, buf);
    }
    float pct = w->tot > 0.0f ? (bal / w->tot) * 100.0f : 0.0f;
    draw_bar(20, 114, 280, 6, pct, bal <= 0.0f ? C_RED : (acc == C_GREEN ? C_GREEN : C_AMBER));

    /* ---- streak card: labels left, big value right ---- */
    draw_card(8, 134, 148, 58, 10);
    draw_mixed(16, 142, &font_md, C_AMBER, 255, "连续签到");
    /* subtitle: digits one size up (font_lg, 15 px ink) so they read the
     * same height as the 16 px Chinese characters around them */
    int sx = 16;
    sx += draw_mixed(sx, 167, &font_sm, C_FAINT, 255, "累计 ");
    snprintf(buf, sizeof(buf), "%d", w->days);
    sx += draw_mixed(sx, 167, &font_lg, C_DIM, 255, buf);
    draw_mixed(sx, 167, &font_sm, C_FAINT, 255, " 天");

    snprintf(buf, sizeof(buf), "%d", w->streak);
    int vadv = text_w(&font_val, buf) + 1;
    int vx = 147 - (vadv + 4 + 16);          /* right edge inside card = x 147 */
    draw_text(vx, 145, &font_val, C_TXT, 255, buf);
    draw_mixed(vx + vadv + 4, 157, &font_md, C_DIM, 255, "天");

    /* ---- today card: labels left, big points right ---- */
    draw_card(164, 134, 148, 58, 10);
    draw_mixed(172, 142, &font_md, C_GREEN, 255, "今日签到");
    snprintf(buf, sizeof(buf), "+%d", w->daily);
    if (w->today) {
        draw_mixed(172, 167, &font_sm, w->checked_now ? C_GREEN : C_DIM, 255,
                   w->checked_now ? "刚刚签到" : "已签到");
    } else {
        draw_mixed(172, 167, &font_sm, C_AMBER, 255, "待签到");
    }
    int pw = text_w(&font_val, buf);
    if (pw <= 60) {
        draw_text(302 - pw, 145, &font_val, w->today ? C_TXT : C_AMBER, 255, buf);
    } else {
        int p2 = text_w(&font_lg, buf);
        draw_text(302 - p2, 151, &font_lg, w->today ? C_TXT : C_AMBER, 255, buf);
    }

    /* ---- footer: status + last-sync time (big digits) + sync button ---- */
    if (w->status[0]) draw_mixed(12, 196, &font_sm, acc, 255, w->status);
    if (w->upd[0]) {
        int ux = 12;
        ux += draw_mixed(ux, 214, &font_sm, C_FAINT, 255, "上次同步 ");
        ux += draw_mixed(ux, 214, &font_lg, C_DIM, 255, w->upd);
        draw_mixed(ux + 5, 214, &font_sm, C_FAINT, 255, "自动签到");
    } else {
        draw_mixed(12, 214, &font_sm, C_FAINT, 255, "每日自动签到");
    }

    const int bx = 246, by = 198, bwid = 60, bh = 30;
    if (w->loading) {
        fill_rrect(bx, by, bwid, bh, 15, C_BORDER, 255);
        fill_rrect(bx + 1, by + 1, bwid - 2, bh - 2, 14, C_CARD, 255);
        draw_spinner(276, 213, 9.0f, now_ms, C_GREEN);
    } else {
        fill_rrect(bx, by, bwid, bh, 15, C_GREEN, 255);
        draw_mixed_center(276, 205, &font_md, C_BG, 255, "同步");
    }
}

/* ------------------------------------------------------------------ */
/* page 5: 豆包工作（DoubaoWork）check-in                              */
/* ------------------------------------------------------------------ */
static void render_db(int64_t now_ms)
{
    char buf[72], num[24];
    const ui_db_t *w = &U.db;
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    draw_top("豆包签到", C_BLUE, (int)UI_PAGE_DB);

    if (!w->valid) {
        draw_card(36, 46, 248, 148, 14);
        if (w->loading) {
            draw_spinner(160, 88, 20.0f, now_ms, C_BLUE);
            draw_mixed_center(160, 120, &font_lg, C_TXT, 255, "正在查询豆包额度");
            draw_mixed_center(160, 144, &font_sm, C_DIM, 255, "正在读取豆包工作登录态");
        } else {
            fill_circle(160, 80, 16.0f, C_AMBER, 255);
            draw_mixed_center(160, 72, &font_lg, C_BG, 255, "!");
            draw_mixed_center(160, 108, &font_lg, C_TXT, 255, "暂无豆包数据");
            draw_mixed_center(160, 132, &font_sm, C_DIM, 255, "按 K0 键或点击屏幕同步");
            if (w->status[0])
                draw_mixed_center(160, 154, &font_sm, C_AMBER, 255, w->status);
        }
        draw_mixed_center(160, 210, &font_sm, C_FAINT, 255, "每日自动签到");
        return;
    }

    uint16_t acc = w->ok ? C_BLUE : C_AMBER;

    /* ---- available credits hero card (total = plan + gift); old PC: fall back to earned ---- */
    int have_total = (w->total > 0 || w->plan > 0 || w->gift > 0);
    draw_card(8, 34, 304, 94, 12);
    if (have_total) {
        int avail = w->total > 0 ? w->total : (w->plan + w->gift);
        draw_mixed(20, 42, &font_md, C_DIM, 255, "可用总额度");
        if (avail > 99999) avail = 99999;
        snprintf(num, sizeof(num), "%d", avail);
        int bw = draw_text(18, 56, &font_big, C_TXT, 255, num);
        draw_mixed(18 + bw + 4, 80, &font_md, C_DIM, 255, "点");
    } else {
        draw_mixed(20, 42, &font_md, C_DIM, 255, "累计获得额度");
        if (w->earned > 0) {
            int ipart = w->earned;
            if (ipart > 99999) ipart = 99999;
            snprintf(num, sizeof(num), "%d", ipart);
            int bw = draw_text(18, 56, &font_big, C_TXT, 255, num);
            draw_mixed(18 + bw + 4, 80, &font_md, C_DIM, 255, "点");
        } else {
            draw_mixed(18, 68, &font_md, C_FAINT, 255, "暂无额度数据");
        }
    }
    if (w->daily > 0) {
        draw_mixed_right(300, 42, &font_sm, C_DIM, 255, "每日签到");
        snprintf(buf, sizeof(buf), "+%d 额度", w->daily);
        draw_mixed_right(300, 64, &font_lg, w->today ? C_GREEN : C_AMBER, 255, buf);
    }
    if (have_total) {
        snprintf(buf, sizeof(buf), "套餐 %d · 赠送 %d · 累计 %d", w->plan, w->gift, w->earned);
        draw_mixed(20, 106, &font_sm, C_FAINT, 255, buf);
    } else {
        draw_mixed(20, 106, &font_sm, C_FAINT, 255, "每周一签到额度翻倍");
    }

    /* ---- today's check-in card: labels left, big reward right ---- */
    draw_card(8, 134, 304, 58, 10);
    draw_mixed(16, 142, &font_md, w->today ? C_GREEN : C_AMBER, 255, "今日签到");
    if (w->today) {
        draw_mixed(16, 167, &font_sm, w->checked_now ? C_GREEN : C_DIM, 255,
                   w->checked_now ? "刚刚签到" : "已签到 · 明日可再签");
    } else {
        draw_mixed(16, 167, &font_sm, C_AMBER, 255, "待签到 · 将自动签到");
    }
    snprintf(buf, sizeof(buf), "+%d", w->daily > 0 ? w->daily : 200);
    int pw = text_w(&font_val, buf);
    if (pw <= 90) {
        draw_text(302 - pw, 145, &font_val, w->today ? C_TXT : C_AMBER, 255, buf);
    } else {
        int p2 = text_w(&font_lg, buf);
        draw_text(302 - p2, 151, &font_lg, w->today ? C_TXT : C_AMBER, 255, buf);
    }

    /* ---- footer: status + last-sync time (big digits) + sync button ---- */
    if (w->status[0]) draw_mixed(12, 196, &font_sm, acc, 255, w->status);
    if (w->upd[0]) {
        int ux = 12;
        ux += draw_mixed(ux, 214, &font_sm, C_FAINT, 255, "上次同步 ");
        ux += draw_mixed(ux, 214, &font_lg, C_DIM, 255, w->upd);
        draw_mixed(ux + 5, 214, &font_sm, C_FAINT, 255, "自动签到");
    } else {
        draw_mixed(12, 214, &font_sm, C_FAINT, 255, "每日自动签到");
    }

    const int bx = 246, by = 198, bwid = 60, bh = 30;
    if (w->loading) {
        fill_rrect(bx, by, bwid, bh, 15, C_BORDER, 255);
        fill_rrect(bx + 1, by + 1, bwid - 2, bh - 2, 14, C_CARD, 255);
        draw_spinner(276, 213, 9.0f, now_ms, C_BLUE);
    } else {
        fill_rrect(bx, by, bwid, bh, 15, C_BLUE, 255);
        draw_mixed_center(276, 205, &font_md, C_BG, 255, "同步");
    }
}

/* ------------------------------------------------------------------ */
/* page 3: wireless network (scan list + on-screen keyboard)           */
/* ------------------------------------------------------------------ */
static void draw_key(int x, int y, int w, const char *label, int style)
{
    uint16_t bg = C_CARD, edge = C_BORDER, fg = C_TXT;
    if (style == 1) { bg = C_CYAN; edge = C_CYAN; fg = C_BG; }
    else if (style == 2) { bg = C_TRACK; edge = C_TRACK; fg = C_DIM; }
    else if (style == 3) { bg = C_GREEN; edge = C_GREEN; fg = C_BG; }
    fill_rrect(x, y, w, KB_H, 6, edge, 255);
    fill_rrect(x + 1, y + 1, w - 2, KB_H - 2, 5, bg, 255);
    const font_t *f = &font_md;
    if (style == 2) f = &font_sm;
    if (label[1] == 0) {
        draw_text(x + (w - text_w(f, label)) / 2, y + 5, f, fg, 255, label);
    } else if ((unsigned char)label[0] < 0x80) {
        draw_text(x + (w - text_w(f, label)) / 2, y + 5, f, fg, 255, label);
    } else {
        draw_mixed_center(x + w / 2, y + 5, f, fg, 255, label);
    }
}

static char kb_char_at(int row, int col)
{
    static const char *rows_lower[3] = { "1234567890", "qwertyuiop", "asdfghjkl" };
    static const char *sym1 = "!@#$%^&*()";
    static const char *sym2 = "-_=+[]{}\\|";
    static const char *sym3 = ";:'\",.<>/?";
    char ch = 0;
    if (row == 0) {
        ch = rows_lower[0][col];
    } else if (U.wkbd == 2) {
        if (row == 1) ch = sym1[col];
        else if (row == 2) ch = sym2[col];
        else if (row == 3) ch = sym3[col];
    } else if (row == 1) {
        ch = rows_lower[1][col];
        if (U.wkbd == 1) ch = (char)(ch - 32);
    } else if (row == 2) {
        if (col < 9) {
            ch = rows_lower[2][col];
            if (U.wkbd == 1) ch = (char)(ch - 32);
        }
    } else if (row == 3) {
        static const char *r3 = "zxcvbnm";
        ch = r3[col];
        if (U.wkbd == 1) ch = (char)(ch - 32);
    }
    return ch;
}

/* decoder for keyboard area; returns char (>0), special K_*, or 0 */
static int kb_hit(int x, int y)
{
    const int row_span = 30;
    if (y < KB_Y0 || y >= KB_Y0 + 5 * row_span) return K_NONE;
    int row = (y - KB_Y0) / row_span;
    if ((y - KB_Y0) % row_span >= KB_H) return K_NONE;

    if (row <= 1) {
        int col = (x - KB_X0) / KB_STEP;
        if (col < 0 || col > 9) return K_NONE;
        if (x - KB_X0 - col * KB_STEP >= KB_H) return K_NONE;
        return (unsigned char)kb_char_at(row, col);
    }
    if (row == 2) {
        if (U.wkbd == 2) {
            int col = (x - KB_X0) / KB_STEP;
            if (col < 0 || col > 9) return K_NONE;
            if (x - KB_X0 - col * KB_STEP >= KB_H) return K_NONE;
            return (unsigned char)kb_char_at(2, col);
        }
        if (x >= 283 && x <= 313) return K_DEL;
        int col = (x - KB_X0) / KB_STEP;
        if (col < 0 || col > 8) return K_NONE;
        if (x - KB_X0 - col * KB_STEP >= KB_H) return K_NONE;
        return (unsigned char)kb_char_at(2, col);
    }
    if (row == 3) {
        if (U.wkbd == 2) {
            int col = (x - KB_X0) / KB_STEP;
            if (col < 0 || col > 9) return K_NONE;
            if (x - KB_X0 - col * KB_STEP >= KB_H) return K_NONE;
            return (unsigned char)kb_char_at(3, col);
        }
        if (x >= 4 && x <= 48) return K_SHIFT;
        if (x >= 50 && x <= 265) {
            int col = (x - 50) / KB_STEP;
            if (col < 0 || col > 6) return K_NONE;
            if (x - 50 - col * KB_STEP >= KB_H) return K_NONE;
            return (unsigned char)kb_char_at(3, col);
        }
        if (x >= 267 && x <= 315) return K_SYM;
        return K_NONE;
    }
    /* row 4 */
    if (U.wkbd == 2) {
        if (x >= 4 && x <= 62) return K_ABC;
        if (x >= 258 && x <= 316) return K_DEL;
        return K_NONE;
    }
    if (x >= 4 && x <= 62) return K_CANCEL;
    if (x >= 66 && x <= 216) return K_SPACE;
    if (x >= 220 && x <= 316) return K_OK;
    return K_NONE;
}

static void render_wifi_pass(void)
{
    char buf[96];
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    draw_top("无线网络", C_AMBER, 3);

    if (U.wsel >= 0 && U.wsel < U.net.ap_count) {
        snprintf(buf, sizeof(buf), "连接 %s", U.net.aps[U.wsel].ssid);
    } else {
        snprintf(buf, sizeof(buf), "连接无线网络");
    }
    draw_mixed_clip(10, 34, &font_md, C_TXT, 255, buf, 300);

    /* password field */
    draw_card(8, 54, 304, 28, 9);
    if (U.wlen == 0) {
        draw_mixed(18, 60, &font_md, C_FAINT, 255, "输入无线密码");
    } else {
        int shown = U.wlen > 24 ? 24 : U.wlen;
        int start = U.wlen - shown;
        char m[40];
        for (int i = 0; i < shown; i++) m[i] = (start + i == U.wlen - 1) ? U.wpass[start + i] : '*';
        m[shown] = 0;
        int tw = draw_text(18, 60, &font_md, C_TXT, 255, m);
        draw_text(18 + tw + 1, 60, &font_md, C_CYAN, 255, "_");
    }
    if (U.wlen == 0 && U.net.ap_count > 0 && U.wsel >= 0 && U.wsel < U.net.ap_count &&
        U.net.aps[U.wsel].secure) {
        draw_mixed_right(308, 36, &font_sm, C_FAINT, 255, "至少 8 位");
    }

    /* keyboard */
    for (int row = 0; row < 5; row++) {
        int y = KB_Y0 + row * 30;
        char lbl[3] = { 0, 0, 0 };
        if (row <= 2) {
            for (int col = 0; col < 10; col++) {
                int x = KB_X0 + col * KB_STEP;
                if (row == 2 && U.wkbd != 2 && col == 9) {
                    draw_key(x, y, 29, "删", 2);
                    continue;
                }
                char ch = kb_char_at(row, col);
                lbl[0] = ch;
                draw_key(x, y, 29, lbl, 0);
            }
        } else if (row == 3) {
            if (U.wkbd == 2) {
                static const char *s3 = ";:'\",.<>/?";
                for (int col = 0; col < 10; col++) {
                    lbl[0] = s3[col];
                    draw_key(KB_X0 + col * KB_STEP, y, 29, lbl, 0);
                }
            } else {
                draw_key(4, y, 44, "^", U.wkbd == 1 ? 1 : 2);
                static const char *r3 = "zxcvbnm";
                for (int col = 0; col < 7; col++) {
                    lbl[0] = (char)(U.wkbd == 1 ? r3[col] - 32 : r3[col]);
                    draw_key(50 + col * KB_STEP, y, 29, lbl, 0);
                }
                draw_key(267, y, 48, "?123", 2);
            }
        } else {
            if (U.wkbd == 2) {
                draw_key(4, y, 58, "abc", 2);
                draw_key(258, y, 58, "删", 2);
            } else {
                draw_key(4, y, 58, "取消", 2);
                draw_key(66, y, 150, "空格", 0);
                draw_key(220, y, 96, "确定", 3);
            }
        }
    }
}

static void render_wifi_connecting(int64_t now_ms)
{
    char buf[96];
    const net_status_t *n = &U.net;
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    draw_top("无线网络", C_AMBER, 3);
    draw_card(28, 46, 264, 164, 14);

    const char *ssid = n->ssid;
    if (U.wsel >= 0 && U.wsel < n->ap_count) ssid = n->aps[U.wsel].ssid;
    draw_mixed_clip(160 - 118, 56, &font_md, C_TXT, 255, ssid, 236);

    if (n->state == NET_STATE_CONNECTED) {
        fill_circle(160, 98, 17.0f, C_GREEN, 255);
        draw_thick_line(151, 98, 158, 106, 4.0f, C_BG);
        draw_thick_line(158, 106, 170, 91, 4.0f, C_BG);
        draw_mixed_center(160, 124, &font_lg, C_GREEN, 255, "已连接");
        snprintf(buf, sizeof(buf), "IP %s", n->ip);
        draw_text(160 - text_w(&font_sm, buf) / 2, 148, &font_sm, C_DIM, 255, buf);
        draw_mixed_center(160, 170, &font_sm, C_FAINT, 255, "正在进入电脑监控页");
    } else if (n->state == NET_STATE_FAILED) {
        fill_circle(160, 98, 17.0f, C_RED, 255);
        draw_thick_line(152, 90, 168, 106, 4.0f, C_BG);
        draw_thick_line(168, 90, 152, 106, 4.0f, C_BG);
        draw_mixed_center(160, 124, &font_lg, C_RED, 255, "连接失败");
        draw_mixed_center(160, 148, &font_sm, C_TXT, 255, wifi_fail_text(n->fail_reason));
        draw_mixed_center(160, 172, &font_sm, C_DIM, 255, "点击屏幕返回重新选择");
    } else {
        draw_spinner(160, 98, 18.0f, now_ms, C_CYAN);
        draw_mixed_center(160, 124, &font_md, C_TXT, 255, "正在连接...");
        draw_mixed_center(160, 148, &font_sm, C_DIM, 255, "等待路由器分配地址");
        draw_mixed_center(160, 172, &font_sm, C_FAINT, 255, "请稍候");
    }
}

static void render_wifi_list(int64_t now_ms)
{
    char buf[96];
    const net_status_t *n = &U.net;
    fill_rect(0, 0, UI_W, UI_H, C_BG, 255);
    draw_top("无线网络", C_AMBER, 3);

    /* current link line */
    if (n->state == NET_STATE_CONNECTED) {
        snprintf(buf, sizeof(buf), "已连接 %s", n->ssid);
        draw_mixed_clip(10, 34, &font_sm, C_GREEN, 255, buf, 220);
        draw_text_right(310, 36, &font_sm, C_DIM, 255, n->ip);
    } else if (n->state == NET_STATE_CONNECTING) {
        snprintf(buf, sizeof(buf), "正在连接 %s", n->ssid);
        draw_mixed_clip(10, 34, &font_sm, C_AMBER, 255, buf, 296);
    } else if (n->state == NET_STATE_FAILED) {
        snprintf(buf, sizeof(buf), "连接失败: %s", wifi_fail_text(n->fail_reason));
        draw_mixed(10, 34, &font_sm, C_RED, 255, buf);
    } else {
        draw_mixed(10, 34, &font_sm, C_DIM, 255, "未连接 WiFi，请选择网络");
    }

    /* AP list card: 4 rows x 29px */
    draw_card(8, 54, 304, 124, 12);
    if (n->ap_count == 0) {
        if (n->scanning) {
            draw_spinner(160, 100, 15.0f, now_ms, C_CYAN);
            draw_mixed_center(160, 128, &font_md, C_TXT, 255, "正在扫描无线网络");
            draw_mixed_center(160, 152, &font_sm, C_DIM, 255, "请稍候");
        } else {
            draw_mixed_center(160, 96, &font_md, C_TXT, 255, "未找到无线网络");
            draw_mixed_center(160, 122, &font_sm, C_DIM, 255, "点击下方刷新重新扫描");
            draw_mixed_center(160, 146, &font_sm, C_FAINT, 255, "请确认设备附近有 2.4G WiFi");
        }
    } else {
        for (int i = 0; i < WROWS_PER_PAGE; i++) {
            int idx = U.wpage * WROWS_PER_PAGE + i;
            if (idx >= n->ap_count) break;
            const net_ap_t *ap = &n->aps[idx];
            int ry = 58 + i * 29;
            fill_rrect(12, ry, 296, 27, 7, C_TRACK, 90);
            draw_lock(24, ry + 13, ap->secure ? C_DIM : C_FAINT, 230);
            draw_mixed_clip(38, ry + 5, &font_md, C_TXT, 255, ap->ssid, 208);
            /* signal bars */
            int lit = ap->rssi >= -55 ? 4 : (ap->rssi >= -67 ? 3 : (ap->rssi >= -78 ? 2 : 1));
            for (int b = 0; b < 4; b++) {
                int bh = 4 + b * 3;
                fill_rrect(268 + b * 7, ry + 20 - bh, 5, bh, 1,
                           b < lit ? C_GREEN : C_TRACK, b < lit ? 255 : 255);
            }
        }
    }

    /* footer buttons: refresh | prev | page | next | forget */
    int by = 184, bh = 32;
    if (n->scanning) {
        fill_rrect(8, by, 70, bh, 10, C_BORDER, 255);
        fill_rrect(9, by + 1, 68, bh - 2, 9, C_CARD, 255);
        draw_spinner(43, by + bh / 2, 8.0f, now_ms, C_CYAN);
    } else {
        draw_key(8, by, 70, "刷新", 0);
    }
    draw_key(86, by, 34, "<", 0);
    draw_key(170, by, 34, ">", 0);
    {
        int pages = (n->ap_count + WROWS_PER_PAGE - 1) / WROWS_PER_PAGE;
        if (pages < 1) pages = 1;
        int cur = U.wpage + 1;
        if (cur > pages) cur = pages;
        snprintf(buf, sizeof(buf), "%d/%d", cur, pages);
        draw_text(143 - text_w(&font_sm, buf) / 2, by + 8, &font_sm, C_DIM, 255, buf);
    }
    if (n->has_creds) draw_key(212, by, 100, "忘记网络", 2);

    /* BLE provisioning hint */
    if (n->ble_ready) {
        snprintf(buf, sizeof(buf), "电脑蓝牙配网设备名 %s", n->ble_name);
        draw_mixed_center(160, 222, &font_sm, C_FAINT, 255, buf);
    } else {
        draw_mixed_center(160, 222, &font_sm, C_FAINT, 255, "蓝牙配网未就绪");
    }
}

static void render_wifi(int64_t now_ms)
{
    if (U.wview == WVIEW_PASS) {
        render_wifi_pass();
    } else if (U.wview == WVIEW_CONNECTING) {
        render_wifi_connecting(now_ms);
    } else {
        render_wifi_list(now_ms);
    }
}

/* wifi page tap handling; returns an action for main.c when needed */
static ui_action_t wifi_tap(int x, int y)
{
    if (U.wview == WVIEW_PASS) {
        int k = kb_hit(x, y);
        if (k >= 0x20 && k < 0x7f) {
            if (U.wlen < WPASS_MAX) {
                U.wpass[U.wlen++] = (char)k;
                U.wpass[U.wlen] = 0;
            }
        } else if (k == K_DEL) {
            if (U.wlen > 0) U.wpass[--U.wlen] = 0;
        } else if (k == K_SHIFT) {
            U.wkbd = (U.wkbd == 1) ? 0 : 1;
        } else if (k == K_SYM) {
            U.wkbd = 2;
        } else if (k == K_ABC) {
            U.wkbd = 0;
        } else if (k == K_SPACE) {
            if (U.wlen < WPASS_MAX) {
                U.wpass[U.wlen++] = ' ';
                U.wpass[U.wlen] = 0;
            }
        } else if (k == K_CANCEL) {
            U.wview = WVIEW_LIST;
            U.wlen = 0;
            U.wpass[0] = 0;
        } else if (k == K_OK) {
            U.wview = WVIEW_CONNECTING;
            return UI_ACT_WIFI_CONNECT;
        }
        return UI_ACT_NONE;
    }

    if (U.wview == WVIEW_CONNECTING) {
        if (U.net.state == NET_STATE_FAILED) {
            U.wview = WVIEW_LIST;
            U.wlen = 0;
            U.wpass[0] = 0;
            if (U.wsel >= U.net.ap_count) U.wsel = 0;
        }
        return UI_ACT_NONE;
    }

    /* list view */
    if (y >= 54 && y < 178) {
        int row = (y - 58) / 29;
        int idx = U.wpage * WROWS_PER_PAGE + row;
        if (row >= 0 && row < WROWS_PER_PAGE && idx < U.net.ap_count) {
            U.wsel = idx;
            U.wlen = 0;
            U.wpass[0] = 0;
            if (U.net.aps[idx].secure) {
                U.wview = WVIEW_PASS;
                U.wkbd = 0;
                return UI_ACT_NONE;
            }
            U.wview = WVIEW_CONNECTING;
            return UI_ACT_WIFI_CONNECT;
        }
        return UI_ACT_NONE;
    }
    if (y >= 184 && y < 216) {
        if (x >= 8 && x <= 78) {
            if (!U.net.scanning) return UI_ACT_WIFI_SCAN;
        } else if (x >= 86 && x <= 120) {
            if (U.wpage > 0) U.wpage--;
        } else if (x >= 170 && x <= 204) {
            if ((U.wpage + 1) * WROWS_PER_PAGE < U.net.ap_count) U.wpage++;
        } else if (x >= 212 && x <= 312 && U.net.has_creds) {
            U.wview = WVIEW_LIST;
            U.wpage = 0;
            U.wlen = 0;
            U.wpass[0] = 0;
            return UI_ACT_WIFI_FORGET;
        }
    }
    return UI_ACT_NONE;
}

/* ------------------------------------------------------------------ */
/* public API                                                          */
/* ------------------------------------------------------------------ */
void ui_init(uint16_t *fb, uint16_t *shadow)
{
    FB = fb;
    SHADOW = shadow;
    memset(&U, 0, sizeof(U));
    U.page = UI_PAGE_MONITOR;
    U.boot_ms = -1;
    U.splash = true;
    U.vstate = UI_VOICE_IDLE;
    U.vpage = UI_PAGE_VOICE;
    U.dirty = true;
    U.anim = 8;
    U.wb.daily = 100;
    U.db.daily = 200;
    U.wview = WVIEW_LIST;
    U.wsel = 0;
}

void ui_set_fb(uint16_t *fb)
{
    if (fb) FB = fb;
}

static bool ap_same(const net_ap_t *a, const net_ap_t *b)
{
    return a->rssi == b->rssi && a->secure == b->secure && strcmp(a->ssid, b->ssid) == 0;
}

static bool net_same(const net_status_t *a, const net_status_t *b)
{
    if (a->state != b->state || a->rssi != b->rssi || a->fail_reason != b->fail_reason ||
        a->has_creds != b->has_creds || a->scanning != b->scanning ||
        a->ble_ready != b->ble_ready || a->ap_count != b->ap_count ||
        strcmp(a->ssid, b->ssid) != 0 || strcmp(a->ip, b->ip) != 0 ||
        strcmp(a->ble_name, b->ble_name) != 0)
        return false;
    for (int i = 0; i < a->ap_count; i++) {
        if (!ap_same(&a->aps[i], &b->aps[i])) return false;
    }
    return true;
}

void ui_set_usb_link(bool connected)
{
    if (U.usb_link != connected) {
        U.usb_link = connected;
        U.dirty = true;
        U.anim = 4;
    }
}

void ui_set_net(const net_status_t *net)
{
    if (!net) return;
    if (net_same(&U.net, net)) return;
    net_state_t old_state = U.net.state;
    U.net = *net;
    if (U.net.ap_count == 0) {
        U.wpage = 0;
        U.wsel = 0;
    } else {
        int pages = (U.net.ap_count + WROWS_PER_PAGE - 1) / WROWS_PER_PAGE;
        if (U.wpage >= pages) U.wpage = pages - 1;
        if (U.wsel >= U.net.ap_count) U.wsel = 0;
    }
    if (U.net.state == NET_STATE_CONNECTED && U.wview == WVIEW_CONNECTING) {
        U.wview = WVIEW_LIST;
        U.wlen = 0;
        U.wpass[0] = 0;
    }
    /* a fresh selection point: if the list was rescanned while connecting failed, keep view */
    (void)old_state;
    U.dirty = true;
    U.anim = 6;
}

bool ui_wifi_creds(char *ssid, size_t sn, char *pass, size_t pn)
{
    if (U.wsel < 0 || U.wsel >= U.net.ap_count) return false;
    if (ssid && sn) {
        strncpy(ssid, U.net.aps[U.wsel].ssid, sn - 1);
        ssid[sn - 1] = 0;
    }
    if (pass && pn) {
        size_t l = strlen(U.wpass);
        if (l >= pn) l = pn - 1;
        memcpy(pass, U.wpass, l);
        pass[l] = 0;
    }
    return true;
}

bool ui_wifi_connecting(void)
{
    return U.wview == WVIEW_PASS || U.wview == WVIEW_CONNECTING;
}

void ui_set_page(ui_page_t p)
{
    if (p >= UI_PAGE_COUNT) p = UI_PAGE_MONITOR;
    if (p == UI_PAGE_WIFI && U.page != UI_PAGE_WIFI) {
        bool busy = U.wview == WVIEW_CONNECTING &&
                    (U.net.state == NET_STATE_CONNECTING || U.net.state == NET_STATE_FAILED);
        if (!busy) U.wview = WVIEW_LIST;
    }
    if (U.page != p) {
        if (p == UI_PAGE_DISK) U.dpage = 0;
        U.page = p;
        U.dirty = true;
        U.anim = 6;
    }
}

ui_page_t ui_get_page(void)
{
    return U.page;
}

void ui_next_page(int dir)
{
    /* don't swipe away while the password keyboard is open */
    if (U.page == UI_PAGE_WIFI && U.wview == WVIEW_PASS) return;
    int cur = 0;
    for (int i = 0; i < UI_PAGE_COUNT; i++) {
        if (k_page_ring[i] == U.page) { cur = i; break; }
    }
    int p = (cur + (dir < 0 ? -1 : 1)) % (int)UI_PAGE_COUNT;
    if (p < 0) p += (int)UI_PAGE_COUNT;
    ui_set_page(k_page_ring[p]);
}

void ui_scroll_page(int dir)
{
    if (U.page != UI_PAGE_DISK) return;
    int cnt = U.st.disk_count;
    if (cnt > UI_MAX_DISKS) cnt = UI_MAX_DISKS;
    int pages = (cnt + UI_DISKS_PER_PAGE - 1) / UI_DISKS_PER_PAGE;
    if (pages <= 1) return;
    int p = U.dpage + (dir < 0 ? -1 : 1);
    if (p < 0) p = 0;
    if (p > pages - 1) p = pages - 1;
    if (p != U.dpage) {
        U.dpage = p;
        U.dirty = true;
        U.anim = 6;
    }
}

ui_action_t ui_tap(int x, int y)
{
    if (x < 0 || x >= UI_W || y < 0 || y >= UI_H) return UI_ACT_NONE;
    U.dirty = true;
    U.anim = 6;
    if (y < 29) {
        /* top bar: seven page tabs (left to right = 硬盘/监控/腾讯语音/豆包语音/签腾讯/豆包签到/网络) */
        int idx = x / (UI_W / UI_PAGE_COUNT);
        if (idx < 0) idx = 0;
        if (idx >= UI_PAGE_COUNT) idx = UI_PAGE_COUNT - 1;
        ui_set_page(k_tab_order[idx]);
        return UI_ACT_NONE;
    }
    if (!U.live && U.page != UI_PAGE_WIFI) {
        /* waiting screen: tap anywhere opens the wireless page */
        ui_set_page(UI_PAGE_WIFI);
        return UI_ACT_NONE;
    }
    switch (U.page) {
    case UI_PAGE_VOICE:
    case UI_PAGE_DOUBAO_VOICE:
        return UI_ACT_TOGGLE_VOICE;
    case UI_PAGE_WB:
        if (!U.wb.loading) return UI_ACT_WB_REFRESH;
        return UI_ACT_NONE;
    case UI_PAGE_DB:
        if (!U.db.loading) return UI_ACT_DB_REFRESH;
        return UI_ACT_NONE;
    case UI_PAGE_WIFI:
        return wifi_tap(x, y);
    default:
        return UI_ACT_NONE;
    }
}

void ui_set_wb(const ui_wb_t *wb)
{
    if (!wb) return;
    U.wb = *wb;
    U.wb.status[sizeof(U.wb.status) - 1] = 0;
    U.wb.upd[sizeof(U.wb.upd) - 1] = 0;
    U.dirty = true;
    U.anim = 6;
}

void ui_set_wb_loading(bool loading)
{
    if (U.wb.loading != loading) {
        U.wb.loading = loading;
        U.dirty = true;
        U.anim = 6;
    }
}

void ui_set_db(const ui_db_t *db)
{
    if (!db) return;
    U.db = *db;
    U.db.status[sizeof(U.db.status) - 1] = 0;
    U.db.upd[sizeof(U.db.upd) - 1] = 0;
    U.dirty = true;
    U.anim = 6;
}

void ui_set_db_loading(bool loading)
{
    if (U.db.loading != loading) {
        U.db.loading = loading;
        U.dirty = true;
        U.anim = 6;
    }
}

void ui_set_voice(ui_voice_state_t st, const char *text, int seconds)
{
    if (st > UI_VOICE_ERROR) st = UI_VOICE_IDLE;
    if (U.vstate != st) {
        U.vstate = st;
        if (st == UI_VOICE_LISTENING) {
            U.vlevel_tgt = 0.0f;
            U.vlevel = 0.0f;
            voice_bars_reset();
        }
    }
    if (text) copy_utf8(U.vtext, sizeof(U.vtext), text);
    else if (st == UI_VOICE_IDLE || st == UI_VOICE_LISTENING) U.vtext[0] = 0;
    U.vsecs = seconds;
    U.dirty = true;
    U.anim = 6;
}

void ui_set_voice_page(ui_page_t page)
{
    if (page != UI_PAGE_VOICE && page != UI_PAGE_DOUBAO_VOICE) page = UI_PAGE_VOICE;
    if (U.vpage != page) {
        U.vpage = page;
        U.dirty = true;
        U.anim = 6;
    }
}

void ui_set_voice_level(float rms)
{
    float lvl = rms / 1200.0f;
    if (lvl < 0.0f) lvl = 0.0f;
    if (lvl > 1.0f) lvl = 1.0f;
    U.vlevel_tgt = sqrtf(lvl);
}

void ui_set_mic_ok(bool ok)
{
    if (U.mic_ok != ok) {
        U.mic_ok = ok;
        U.dirty = true;
        U.anim = 6;
    }
}

bool ui_frame(const ui_stats_t *st, bool connected, int64_t now_ms, float dt_s)
{
    if (U.boot_ms < 0) U.boot_ms = now_ms;
    if (dt_s <= 0.0f) dt_s = 0.05f;
    if (dt_s > 0.5f) dt_s = 0.5f;

    bool live = connected && st && st->valid;
    U.live = live;
    bool splash = U.splash && ((now_ms - U.boot_ms) < SPLASH_MS);
    if (!splash) U.splash = false;

    if (live) {
        if (st->seq != U.st_seq) {
            if (!U.have_st) {
                /* fresh data link: snap to targets */
                U.cpu = st->cpu;
                U.gpu = st->gpu_pct;
                U.ram = st->ram_pct;
                U.vram = vram_pct_of(st);
                U.net_rx = st->net_rx_bps;
                U.net_tx = st->net_tx_bps;
                U.have_st = true;
            }
            U.st_seq = st->seq;
            U.st = *st;
            U.anim = 10;
        } else if (U.have_st) {
            U.st = *st;
        }

        if (U.have_st) {
            float k = 1.0f - expf(-dt_s / 0.16f);
            U.cpu = ease(U.cpu, st->cpu, k, 0.08f);
            U.gpu = ease(U.gpu, st->has_gpu ? st->gpu_pct : 0.0f, k, 0.08f);
            U.ram = ease(U.ram, st->ram_pct, k, 0.05f);
            U.vram = ease(U.vram, vram_pct_of(st), k, 0.05f);
            U.net_rx = ease(U.net_rx, st->net_rx_bps, k, fmaxf(64.0f, st->net_rx_bps * 0.004f));
            U.net_tx = ease(U.net_tx, st->net_tx_bps, k, fmaxf(64.0f, st->net_tx_bps * 0.004f));
        }
        /* smooth microphone level: fast attack, slower release */
        float vk = 1.0f - expf(-dt_s / (U.vlevel_tgt > U.vlevel ? 0.020f : 0.080f));
        U.vlevel += (U.vlevel_tgt - U.vlevel) * vk;
    } else {
        U.have_st = false;
    }

    /* redraw only when something changed or an animation is running */
    bool voice_page = (U.page == UI_PAGE_VOICE || U.page == UI_PAGE_DOUBAO_VOICE);
    bool voice_active = voice_page && U.vpage == U.page;
    bool need = U.dirty || (U.anim > 0) || splash || !live
             || (voice_active &&
                 (U.vstate == UI_VOICE_LISTENING || U.vstate == UI_VOICE_THINKING))
             || (U.page == UI_PAGE_WB && U.wb.loading)
             || (U.page == UI_PAGE_DB && U.db.loading)
             || (U.page == UI_PAGE_WIFI &&
                 (U.net.scanning || U.net.state == NET_STATE_CONNECTING ||
                  U.wview == WVIEW_CONNECTING));
    if (U.anim > 0) U.anim--;
    if (voice_active && U.vstate == UI_VOICE_LISTENING && U.mic_ok) {
        voice_bars_step(U.vlevel, dt_s);
    }
    if (!need) return false;

    if (splash) {
        render_splash(now_ms);
    } else if (U.page == UI_PAGE_WIFI) {
        render_wifi(now_ms);
    } else if (!live) {
        render_wait(now_ms);
    } else {
        switch (U.page) {
        case UI_PAGE_VOICE:        render_voice(now_ms); break;
        case UI_PAGE_DOUBAO_VOICE: render_voice(now_ms); break;
        case UI_PAGE_WB:    render_wb(now_ms);    break;
        case UI_PAGE_DB:    render_db(now_ms);    break;
        case UI_PAGE_DISK:  render_disk(&U.st, now_ms); break;
        default:            render_monitor(&U.st, now_ms); break;
        }
    }
    U.dirty = false;

    if (memcmp(FB, SHADOW, (size_t)UI_W * UI_H * sizeof(uint16_t)) != 0) {
        memcpy(SHADOW, FB, (size_t)UI_W * UI_H * sizeof(uint16_t));
        return true;
    }
    return false;
}
