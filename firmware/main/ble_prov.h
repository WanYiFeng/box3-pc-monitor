/* ble_prov.h - BLE GATT provisioning service (NimBLE peripheral).
 *
 * PC console connects over Bluetooth LE and uses four characteristics:
 *   8e9a0001-...   service
 *   8e9a0002-...   INFO  read   {"name","fw","st","ssid","ip","rssi","rsn","sc"}
 *   8e9a0003-...   CTRL  write  "SCAN" | "FORGET"
 *   8e9a0004-...   SCAN  read   {"sc":0|1,"l":[["ssid",rssi,secure],...]}
 *   8e9a0005-...   CRED  write  {"ssid":"...","pass":"..."}
 */
#pragma once
#include <stdbool.h>

void ble_prov_init(const char *name);
bool ble_prov_ready(void);
int  ble_prov_err(void);   /* 0 = synced, otherwise last init/host error code */
