/* Everything you may need to change is in this file. */
#pragma once

/* ---- pins (ESP32-S3-DevKitC-1) ---- */
#define PIN_SDA 8
#define PIN_SCL 9
static const uint8_t PIN_OUTLET[3] = {4, 5, 6};   /* relay per outlet: homes, library, school */
#define PIN_CHARGER 7                             /* relay: mains charger -> battery          */
#define PIN_NTC 1                                 /* 10k NTC taped to the battery, 10k to 3V3 */
#define EPD_CS 10
#define EPD_DC 14
#define EPD_RST 15
#define EPD_BUSY 16                               /* display SCK = 12, MOSI = 11              */
#define RELAY_ON LOW                              /* most opto relay boards switch on LOW     */

/* ---- INA226 power sensors, 0.01 ohm shunt ---- */
#define SHUNT_OHM 0.01f
#define A_HOMES   0x40
#define A_LIBRARY 0x41
#define A_SCHOOL  0x44
#define A_BATTERY 0x45   /* + = charging */
#define A_SOLAR   0x42
#define A_SELF    0x43   /* feeds ACEN itself, so its own use is measured, not guessed */

/* ---- battery: 12.8 V 7 Ah LiFePO4 with built-in protection board ---- */
#define BATT_WH 89.6f
#define BATT_W  40.0f    /* most the outlets may draw from it */
#define V_FULL  14.2f
#define V_EMPTY 12.0f    /* stop using the battery below this */
#define V_MAX   14.8f    /* stop charging above this          */
#define T_CHARGE_MIN 2.0f
#define T_MAX 45.0f

/* ---- controller: same values as the backtest ---- */
#define FLOOR_FACTOR 0.6f
#define MARGIN 0.75f
#define FORGET 0.99f
