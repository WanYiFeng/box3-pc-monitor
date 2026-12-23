#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

#define LCD_W 320
#define LCD_H 240

/* key bitmask returned by board_keys_raw() (bit set = pressed) */
#define BOARD_KEY_K0 (1u << 0)   /* K0 on GPIO0   */
#define BOARD_KEY_K1 (1u << 1)   /* K1 on AW9523B P0_0 */
#define BOARD_KEY_K2 (1u << 2)   /* K2 on AW9523B P0_1 */

/* I2C bus + AW9523B + ST7789 + touch controller */
esp_err_t board_init(void);

/* turn LCD backlight on/off (via AW9523B P1_0, active low) */
void board_set_backlight(bool on);

/* blue LED on/off (AW9523B P1_2, active low) */
void board_set_led_blue(bool on);

/* read all three user keys in one shot (bitmask of BOARD_KEY_*) */
uint32_t board_keys_raw(void);

/* capacitive touch (CHSC5432 @ 0x2E) */
bool board_touch_available(void);
bool board_touch_read(int *x, int *y);   /* screen coords 0..319 / 0..239, true while touched */
bool board_touch_dump(uint8_t out[28]);  /* raw 28-byte event frame for diagnostics */
bool board_touch_info(uint8_t out[16]);  /* raw 16-byte ID block for diagnostics */
void board_touch_id(uint8_t out[8]);     /* ID block captured during init */

/* shared I2C master bus (for audio codec init) */
void *board_i2c_bus(void);

/* Start pushing the whole 320x240 RGB565 frame over SPI DMA and return
 * immediately (non-blocking). Returns false when the panel is missing or the
 * previous transfer is still in flight. The buffer must stay untouched until
 * board_lcd_flush_busy() turns false (see on_color_trans_done callback). */
bool board_lcd_flush_async(const uint16_t *fb);

/* true while the SPI DMA transfer started by board_lcd_flush_async() is still running */
bool board_lcd_flush_busy(void);
