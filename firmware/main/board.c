/* board.c - ALIENTEK DNESP32S3 BOX3 board support:
 *   I2C, AW9523B IO-expander, ST7789 320x240 LCD, CHSC5432 touch, keys.
 */
#include "board.h"
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "driver/i2c_master.h"
#include "driver/spi_master.h"
#include "driver/gpio.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_st7789.h"
#include "esp_log.h"
#include "esp_check.h"
#include "esp_timer.h"

static const char *TAG = "board";

/* ---------------- BOX3 pin map (verified against ALIENTEK docs / xiaozhi) --- */
#define PIN_I2C_SCL       GPIO_NUM_2
#define PIN_I2C_SDA       GPIO_NUM_3
#define PIN_LCD_SCLK      GPIO_NUM_15
#define PIN_LCD_MOSI      GPIO_NUM_16
#define PIN_LCD_MISO      GPIO_NUM_17
#define PIN_LCD_CS        GPIO_NUM_47
#define PIN_LCD_DC        GPIO_NUM_48
#define PIN_KEY_K0        GPIO_NUM_0

#define AW9523B_ADDR      0x59
#define AW_REG_INPUT0     0x00
#define AW_REG_OUTPUT0    0x02
#define AW_REG_OUTPUT1    0x03
#define AW_REG_CONFIG0    0x04
#define AW_REG_CONFIG1    0x05
#define AW_REG_ID         0x10
#define AW_REG_CTL        0x11
#define AW_REG_LEDMODE0   0x12
#define AW_REG_LEDMODE1   0x13

/* AW9523B expanded pins (bit number in 16-bit map, same order as datasheet) */
#define AW_P0_4_ADC_SEL   (1u << 4)
#define AW_P0_5_PA_CTRL   (1u << 5)
#define AW_P1_0_LCD_BL    (1u << 8)   /* active low: 0 = backlight on */
#define AW_P1_1_LED_RED   (1u << 9)
#define AW_P1_2_LED_BLUE  (1u << 10)
#define AW_P1_3_VDD_3V3   (1u << 11)
#define AW_P1_4_VBAT_EN   (1u << 12)
#define AW_P1_5_VDDA_3V3  (1u << 13)
#define AW_P1_6_VDD_2V8   (1u << 14)
#define AW_P1_7_TP_RST    (1u << 15)

#define TOUCH_ADDR        0x2E        /* CHSC5432 7-bit address */
#define TOUCH_REG_INFO    0x20000080u
#define TOUCH_REG_TOUCH   0x2000002Cu

/* Touch orientation mapping. Native panel: 240 (x, raw) x 320 (y, raw).
 * Landscape (swap_xy + mirror_x) mapping follows ALIENTEK's reference driver:
 *   screen_x = raw_y,  screen_y = 240 - raw_x
 * If a future panel batch reports mirrored axes, flip these two switches. */
#define TOUCH_INVERT_X    0
#define TOUCH_INVERT_Y    0

static i2c_master_bus_handle_t s_i2c_bus;
static i2c_master_dev_handle_t s_aw;
static i2c_master_dev_handle_t s_touch;
static esp_lcd_panel_io_handle_t s_io;
static esp_lcd_panel_handle_t s_panel;
static volatile bool s_flush_busy;
static volatile int64_t s_flush_start_us;
static uint16_t s_aw_out;
static bool s_touch_ok;
static uint8_t s_touch_init_info[16];

static esp_err_t aw_write(uint8_t reg, uint8_t val)
{
    uint8_t buf[2] = { reg, val };
    return i2c_master_transmit(s_aw, buf, sizeof(buf), 100);
}

static esp_err_t aw_update(void)
{
    esp_err_t e1 = aw_write(AW_REG_OUTPUT0, (uint8_t)(s_aw_out & 0xFF));
    esp_err_t e2 = aw_write(AW_REG_OUTPUT1, (uint8_t)(s_aw_out >> 8));
    return e1 != ESP_OK ? e1 : e2;
}

static esp_err_t aw9523b_init(void)
{
    i2c_device_config_t dev = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = AW9523B_ADDR,
        .scl_speed_hz = 400000,
    };
    ESP_RETURN_ON_ERROR(i2c_master_bus_add_device(s_i2c_bus, &dev, &s_aw), TAG, "add aw9523b");

    uint8_t reg = AW_REG_ID, id = 0;
    if (i2c_master_transmit_receive(s_aw, &reg, 1, &id, 1, 100) != ESP_OK) {
        ESP_LOGE(TAG, "AW9523B not responding");
        return ESP_FAIL;
    }
    ESP_LOGI(TAG, "AW9523B id=0x%02X", id);
    if (id != 0x23) {
        ESP_LOGE(TAG, "AW9523B id mismatch");
        return ESP_FAIL;
    }

    /* all ports GPIO mode, push-pull outputs */
    esp_err_t err = ESP_OK;
    err |= aw_write(AW_REG_LEDMODE0, 0xFF);
    err |= aw_write(AW_REG_LEDMODE1, 0xFF);
    err |= aw_write(AW_REG_CTL, 0x10);
    err |= aw_write(AW_REG_CONFIG0, 0x03);   /* P0_0/P0_1 = K1/K2 inputs */
    err |= aw_write(AW_REG_CONFIG1, 0x00);   /* P1 all outputs */

    /* power rails on, backlight off, LEDs off, touch/camera held in reset */
    s_aw_out = AW_P0_4_ADC_SEL | AW_P0_5_PA_CTRL |
               AW_P1_0_LCD_BL | AW_P1_1_LED_RED | AW_P1_2_LED_BLUE |
               AW_P1_3_VDD_3V3 | AW_P1_4_VBAT_EN | AW_P1_5_VDDA_3V3 | AW_P1_6_VDD_2V8;
    err |= aw_update();
    ESP_RETURN_ON_ERROR(err, TAG, "aw9523b config");
    return ESP_OK;
}

void board_set_backlight(bool on)
{
    if (on) s_aw_out &= (uint16_t)~AW_P1_0_LCD_BL;
    else    s_aw_out |= AW_P1_0_LCD_BL;
    aw_update();
}

void board_set_led_blue(bool on)
{
    if (on) s_aw_out &= (uint16_t)~AW_P1_2_LED_BLUE;
    else    s_aw_out |= AW_P1_2_LED_BLUE;
    aw_update();
}

uint32_t board_keys_raw(void)
{
    uint32_t mask = 0;
    if (gpio_get_level(PIN_KEY_K0) == 0) mask |= BOARD_KEY_K0;
    uint8_t reg = AW_REG_INPUT0, val = 0xFF;
    if (i2c_master_transmit_receive(s_aw, &reg, 1, &val, 1, 20) == ESP_OK) {
        if ((val & 0x01) == 0) mask |= BOARD_KEY_K1;
        if ((val & 0x02) == 0) mask |= BOARD_KEY_K2;
    }
    return mask;
}

/* ---------------- CHSC5432 capacitive touch ------------------------------- */
static esp_err_t touch_read_reg(uint32_t addr, uint8_t *buf, size_t len)
{
    uint8_t a[4] = { (uint8_t)(addr >> 24), (uint8_t)(addr >> 16), (uint8_t)(addr >> 8), (uint8_t)addr };
    return i2c_master_transmit_receive(s_touch, a, sizeof(a), buf, len, 60);
}

static esp_err_t touch_init(void)
{
    /* proper reset pulse on AW9523B P1_7: high 5ms -> low 5ms -> high 100ms */
    s_aw_out |= AW_P1_7_TP_RST;
    aw_update();
    vTaskDelay(pdMS_TO_TICKS(5));
    s_aw_out &= (uint16_t)~AW_P1_7_TP_RST;
    aw_update();
    vTaskDelay(pdMS_TO_TICKS(5));
    s_aw_out |= AW_P1_7_TP_RST;
    aw_update();
    vTaskDelay(pdMS_TO_TICKS(100));

    i2c_device_config_t dev = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = TOUCH_ADDR,
        .scl_speed_hz = 400000,
    };
    ESP_RETURN_ON_ERROR(i2c_master_bus_add_device(s_i2c_bus, &dev, &s_touch), TAG, "add touch");

    /* ID/info block: 16 bytes (reads must be a multiple of 4) */
    uint8_t info[16] = { 0 };
    if (touch_read_reg(TOUCH_REG_INFO, info, sizeof(info)) != ESP_OK) {
        ESP_LOGW(TAG, "touch (CHSC5432) not responding");
        return ESP_FAIL;
    }
    ESP_LOGI(TAG, "touch id=0x%02X info=%02X %02X %02X %02X %02X %02X %02X %02X",
             info[0], info[0], info[1], info[2], info[3], info[4], info[5], info[6], info[7]);
    /* known CHSC5xxx family ids: 0x00..0x05, 0x10, 0x11 */
    if (!(info[0] <= 0x05 || info[0] == 0x10 || info[0] == 0x11)) {
        ESP_LOGW(TAG, "unexpected touch id 0x%02X, touch disabled", info[0]);
        return ESP_FAIL;
    }
    memcpy(s_touch_init_info, info, sizeof(s_touch_init_info));
    s_touch_ok = true;
    return ESP_OK;
}

bool board_touch_available(void)
{
    return s_touch_ok;
}

bool board_touch_dump(uint8_t out[28])
{
    if (!s_touch_ok) {
        memset(out, 0, 28);
        return false;
    }
    return touch_read_reg(TOUCH_REG_TOUCH, out, 28) == ESP_OK;
}

bool board_touch_info(uint8_t out[16])
{
    if (!s_touch_ok) {
        memset(out, 0, 16);
        return false;
    }
    return touch_read_reg(TOUCH_REG_INFO, out, 16) == ESP_OK;
}

void board_touch_id(uint8_t out[8])
{
    memcpy(out, s_touch_init_info, 8);
}

/* CHSC5xxx protocol (Zephyr input_chsc5x + ALIENTEK 14_touch reference):
 *   b[0]      = event type, 0xFF = touch event (0xFE = gesture, others = idle)
 *   b[6] bit6 = 1 => release frame, 0 => finger down
 *   x_raw = b[2] | ((b[5] & 0x0F) << 8)   (panel column)
 *   y_raw = b[3] | ((b[5] & 0xF0) << 4)   (panel row)
 *   landscape: sx = y_raw, sy = 240 - x_raw.  Out-of-panel samples are noise. */
bool board_touch_read(int *x, int *y)
{
    if (!s_touch_ok) return false;
    uint8_t b[28];
    if (touch_read_reg(TOUCH_REG_TOUCH, b, sizeof(b)) != ESP_OK) return false;
    if (b[0] != 0xFF) return false;          /* not a touch event */
    if (b[6] & 0x40) return false;           /* finger released (idle frame is all 0xFF) */
    uint16_t x_raw = (uint16_t)b[2] | ((uint16_t)(b[5] & 0x0F) << 8);
    uint16_t y_raw = (uint16_t)b[3] | ((uint16_t)(b[5] & 0xF0) << 4);

    int sx = (int)y_raw;
    int sy = LCD_H - (int)x_raw;
    if (x_raw >= LCD_H || y_raw >= LCD_W) return false;
    if (sx < 0 || sx >= LCD_W || sy < 0 || sy >= LCD_H) return false;
#if TOUCH_INVERT_X
    sx = LCD_W - 1 - sx;
#endif
#if TOUCH_INVERT_Y
    sy = LCD_H - 1 - sy;
#endif
    *x = sx;
    *y = sy;
    return true;
}

/* ---------------- LCD ----------------------------------------------------- */
static bool IRAM_ATTR on_color_done(esp_lcd_panel_io_handle_t io,
                                    esp_lcd_panel_io_event_data_t *edata, void *ctx)
{
    (void)io;
    (void)edata;
    (void)ctx;
    s_flush_busy = false;
    return false;
}

static esp_err_t lcd_init(void)
{
    spi_bus_config_t buscfg = {
        .sclk_io_num = PIN_LCD_SCLK,
        .mosi_io_num = PIN_LCD_MOSI,
        .miso_io_num = PIN_LCD_MISO,
        .quadwp_io_num = GPIO_NUM_NC,
        .quadhd_io_num = GPIO_NUM_NC,
        .max_transfer_sz = LCD_W * LCD_H * 2 + 64,
    };
    ESP_RETURN_ON_ERROR(spi_bus_initialize(SPI2_HOST, &buscfg, SPI_DMA_CH_AUTO), TAG, "spi bus");

    esp_lcd_panel_io_spi_config_t io_config = {
        .cs_gpio_num = PIN_LCD_CS,
        .dc_gpio_num = PIN_LCD_DC,
        .spi_mode = 0,
        .pclk_hz = 60 * 1000 * 1000,
        .trans_queue_depth = 10,
        .lcd_cmd_bits = 8,
        .lcd_param_bits = 8,
        /* framebuffer lives in PSRAM (saves ~150 KB internal RAM for WiFi+BLE) */
        .flags = { .psram_dma_direct = 1 },
    };
    ESP_RETURN_ON_ERROR(esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)SPI2_HOST, &io_config, &s_io), TAG, "panel io");

    esp_lcd_panel_dev_config_t panel_config = {
        .reset_gpio_num = GPIO_NUM_NC,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16,
        /* Framebuffer pixels are native little-endian uint16_t. ST7789 must be told
         * to latch the low byte first (RAMCTL EPF=1), otherwise every colour is
         * byte-swapped and the whole panel looks garbled. */
        .data_endian = LCD_RGB_DATA_ENDIAN_LITTLE,
    };
    ESP_RETURN_ON_ERROR(esp_lcd_new_panel_st7789(s_io, &panel_config, &s_panel), TAG, "st7789");

    const esp_lcd_panel_io_callbacks_t cbs = { .on_color_trans_done = on_color_done };
    ESP_RETURN_ON_ERROR(esp_lcd_panel_io_register_event_callbacks(s_io, &cbs, NULL), TAG, "callbacks");

    ESP_RETURN_ON_ERROR(esp_lcd_panel_reset(s_panel), TAG, "reset");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_init(s_panel), TAG, "init");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_invert_color(s_panel, true), TAG, "invert");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_swap_xy(s_panel, true), TAG, "swap_xy");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_mirror(s_panel, true, false), TAG, "mirror");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_disp_on_off(s_panel, true), TAG, "disp on");
    return ESP_OK;
}

esp_err_t board_init(void)
{
    /* K0 (BOOT key) is on GPIO0, active low */
    gpio_config_t k0 = {
        .pin_bit_mask = 1ULL << PIN_KEY_K0,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&k0);

    i2c_master_bus_config_t bus_cfg = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = PIN_I2C_SDA,
        .scl_io_num = PIN_I2C_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = 1,
    };
    ESP_RETURN_ON_ERROR(i2c_new_master_bus(&bus_cfg, &s_i2c_bus), TAG, "i2c bus");
    ESP_RETURN_ON_ERROR(aw9523b_init(), TAG, "aw9523b");
    if (lcd_init() != ESP_OK) return ESP_FAIL;
    touch_init();   /* non-fatal: UI still works with keys if touch is absent */
    return ESP_OK;
}

void *board_i2c_bus(void)
{
    return (void *)s_i2c_bus;
}

bool board_lcd_flush_async(const uint16_t *fb)
{
    if (!s_panel || !fb) return false;
    if (s_flush_busy) return false;
    s_flush_start_us = esp_timer_get_time();
    s_flush_busy = true;
    if (esp_lcd_panel_draw_bitmap(s_panel, 0, 0, LCD_W, LCD_H, fb) != ESP_OK) {
        s_flush_busy = false;
        return false;
    }
    return true;
}

bool board_lcd_flush_busy(void)
{
    if (s_flush_busy && (esp_timer_get_time() - s_flush_start_us) > 400 * 1000) {
        /* safety valve: never let a lost callback freeze the renderer forever */
        ESP_LOGW(TAG, "flush callback timeout, releasing busy flag");
        s_flush_busy = false;
    }
    return s_flush_busy;
}
