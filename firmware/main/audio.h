#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

/* ES7210 microphone ADC + I2S RX (16 kHz, 16-bit, mono mix-down to left channel) */
esp_err_t audio_init(void);

/* true when I2S + ES7210 initialised successfully */
bool audio_available(void);

/* codec 7-bit I2C address that answered (0 if none) */
uint8_t audio_codec_addr(void);

/* Read `frames` mono samples (blocks up to timeout_ms, returns 0 on timeout).
 * rms is normalised to 0..32767 (full-scale sine would be ~23170). */
int audio_read(int16_t *mono, int frames, int timeout_ms, float *rms);
