/* ACEN wall reader: everything you may need to change. */
#pragma once

/* ---- pins, ESP32-S3-DevKitC-1 numbering ---- */
#define PIN_SDA 8
#define PIN_SCL 9
#define PIN_PROBE 1       /* 10k NTC probe to ground, 10k resistor to 3V3 */
#define EPD_CS 10
#define EPD_DC 14
#define EPD_RST 15
#define EPD_BUSY 16       /* display SCK = 12, MOSI = 11 */

/* ---- when is the school open? ---- */
#define OPEN_HOUR 7
#define CLOSE_HOUR 16
/* Days off as {month, day}. Weekends are always closed. EXAMPLES: replace with your district's calendar. */
static const uint8_t DAYS_OFF[][2] = {{1, 1}, {7, 4}, {12, 24}, {12, 25}, {12, 31}};

/* ---- what counts as "on"? Measure your own room, then adjust. ---- */
#define LUX_ON 80.f       /* room lights on. Daylight can fool this, so trust it most after dark */
#define LUX_OFF 50.f
#define AIR_ON_C 3.0f     /* vent air this much warmer or cooler than the room = heating or cooling */
#define AIR_OFF_C 1.5f    /* a fan moving room-temperature air cannot be seen this way */
