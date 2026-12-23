idf_component_register(
    SRCS "main.c" "board.c" "audio.c" "ui.c" "fonts.c" "fonts_cjk.c" "net.c" "ble_prov.c"
    INCLUDE_DIRS "."
    REQUIRES esp_driver_i2c esp_driver_spi esp_driver_i2s esp_driver_usb_serial_jtag esp_lcd esp_timer esp_app_format heap
             esp_wifi esp_netif esp_event lwip nvs_flash bt
)
