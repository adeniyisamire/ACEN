/* ACEN wall reader. Sticks to a classroom wall and records whether the lights are on and
 * whether the air vent is heating or cooling. Powered by a USB charger. It does not
 * measure electricity and never touches building wiring. No camera, no microphone, no Wi-Fi. */
#include <Arduino.h>
#include <GxEPD2_BW.h>
#include <Fonts/FreeSansBold12pt7b.h>
#include <Fonts/FreeSansBold9pt7b.h>
#include <LittleFS.h>
#include <Wire.h>
#include "config.h"

GxEPD2_BW<GxEPD2_290_T94_V2, GxEPD2_290_T94_V2::HEIGHT> epd(GxEPD2_290_T94_V2(EPD_CS, EPD_DC, EPD_RST, EPD_BUSY));

struct Clock { int year, month, day, hour, minute, dow; bool ok; };
static Clock now_;
static float room_c = NAN, humidity = NAN, lux = NAN, vent_c = NAN;
static bool lights = false, air = false, closed_ = false;
static int air_since = -1, light_since = -1;                      /* minute of the day, -1 = off */
static int day_ = -1, air_min = 0, light_min = 0, air_shut = 0, light_shut = 0;   /* minutes today; *_shut = while closed */

/* ---------- sensors ---------- */
static bool send(uint8_t a, uint8_t c) { Wire.beginTransmission(a); Wire.write(c); return Wire.endTransmission() == 0; }
static uint8_t crc8(const uint8_t *p) {
  uint8_t c = 0xFF; for (int i = 0; i < 2; i++) { c ^= p[i]; for (int b = 0; b < 8; b++) c = c & 0x80 ? c << 1 ^ 0x31 : c << 1; } return c;
}
static void read_air() {                                          /* SHT40 */
  room_c = humidity = NAN; if (!send(0x44, 0xFD)) return; delay(12);
  if (Wire.requestFrom((uint8_t)0x44, (uint8_t)6) != 6) return;
  uint8_t b[6]; for (uint8_t &v : b) v = Wire.read();
  if (crc8(b) != b[2] || crc8(b + 3) != b[5]) return;
  room_c = -45.f + 175.f * (b[0] << 8 | b[1]) / 65535.f; humidity = constrain(-6.f + 125.f * (b[3] << 8 | b[4]) / 65535.f, 0.f, 100.f);
}
static void read_light() {                                        /* BH1750, one high-resolution reading */
  lux = NAN; if (!send(0x23, 0x20)) return; delay(180);
  if (Wire.requestFrom((uint8_t)0x23, (uint8_t)2) != 2) return;
  int hi = Wire.read(), lo = Wire.read(); lux = (hi << 8 | lo) / 1.2f;
}
static void read_probe() {
  float mv = 0; for (int i = 0; i < 16; i++) mv += analogReadMilliVolts(PIN_PROBE) / 16.f;
  float r = mv / 3300.f; if (r < .03f || r > .97f) { vent_c = NAN; return; }                 /* unplugged or shorted */
  vent_c = 1.f / (1.f / 298.15f + logf(r / (1.f - r)) / 3950.f) - 273.15f;
}
static int bcd(int v) { return (v >> 4) * 10 + (v & 15); }
static int tobcd(int v) { return v / 10 << 4 | v % 10; }
static int weekday(int y, int m, int d) { static const int t[] = {0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4}; if (m < 3) y--; return (y + y / 4 - y / 100 + y / 400 + t[m - 1] + d) % 7; }
static Clock rtc_read() {                                         /* DS3231 */
  Clock c = {}; Wire.beginTransmission(0x68); Wire.write(0);
  if (Wire.endTransmission(false) || Wire.requestFrom((uint8_t)0x68, (uint8_t)7) != 7) return c;
  int b[7]; for (int &x : b) x = Wire.read();
  c.minute = bcd(b[1]); c.hour = bcd(b[2] & 0x3f); c.day = bcd(b[4]); c.month = bcd(b[5] & 0x1f); c.year = 2000 + bcd(b[6]);
  c.ok = c.year >= 2026 && c.month >= 1 && c.month <= 12 && c.day >= 1 && c.day <= 31 && c.hour < 24 && c.minute < 60;
  if (c.ok) c.dow = weekday(c.year, c.month, c.day); return c;
}
static bool day_off(const Clock &c) {
  if (c.dow == 0 || c.dow == 6) return true;
  for (auto &d : DAYS_OFF) if (d[0] == c.month && d[1] == c.day) return true;
  return false;
}

/* ---------- screen ---------- */
static void ampm(char *s, size_t n, int m) { int h = m / 60; snprintf(s, n, "%d:%02d %s", h % 12 ? h % 12 : 12, m % 60, h < 12 ? "am" : "pm"); }
static void row(int y, const char *name, bool known, bool on, int since) {
  char t[12]; epd.setCursor(8, y);
  if (!known) epd.printf("%s: no sensor", name);
  else if (on && since >= 0) { ampm(t, sizeof t, since); epd.printf("%s ON since %s", name, t); }
  else epd.printf("%s off", name);
}
static void show() {
  epd.setRotation(1); epd.setTextColor(GxEPD_BLACK); epd.setFullWindow(); epd.firstPage();
  do {
    epd.fillScreen(GxEPD_WHITE); epd.setFont(&FreeSansBold12pt7b);
    if (!now_.ok) { epd.setCursor(8, 50); epd.print("Set the clock"); epd.setFont(&FreeSansBold9pt7b); epd.setCursor(8, 80); epd.print("Send: time 2027-01-04 09:30"); continue; }
    row(26, "Air", !isnan(vent_c) && !isnan(room_c), air, air_since); row(54, "Lights", !isnan(lux), lights, light_since);
    epd.setFont(&FreeSansBold9pt7b); epd.setCursor(8, 82);
    if (isnan(room_c)) epd.print("Room: no sensor"); else epd.printf("Room %.0f F   %.0f%% humidity", room_c * 1.8f + 32.f, humidity);
    epd.setCursor(8, 104); epd.printf("%s: air %d.%d h, lights %d.%d h", closed_ ? "While closed" : "Today", (closed_ ? air_shut : air_min) / 60, (closed_ ? air_shut : air_min) % 60 / 6,
                                      (closed_ ? light_shut : light_min) / 60, (closed_ ? light_shut : light_min) % 60 / 6);
    epd.setCursor(8, 124); epd.print(day_off(now_) ? "School closed today" : closed_ ? "After hours" : "School is open");
  } while (epd.nextPage());
  epd.hibernate();
}

/* ---------- once a minute ---------- */
static void minute() {
  int m = now_.hour * 60 + now_.minute, id = now_.month * 100 + now_.day;
  if (id != day_) { day_ = id; air_min = light_min = air_shut = light_shut = 0; if (air) air_since = 0; if (lights) light_since = 0; }
  closed_ = day_off(now_) || now_.hour < OPEN_HOUR || now_.hour >= CLOSE_HOUR;
  if (isnan(vent_c) || isnan(room_c)) air = false; else { float d = fabsf(vent_c - room_c); air = air ? d > AIR_OFF_C : d > AIR_ON_C; }
  if (isnan(lux)) lights = false; else lights = lights ? lux > LUX_OFF : lux > LUX_ON;
  if (air && air_since < 0) air_since = m; if (!air) air_since = -1;
  if (lights && light_since < 0) light_since = m; if (!lights) light_since = -1;
  air_min += air; light_min += lights; if (closed_) { air_shut += air; light_shut += lights; }

  if (LittleFS.totalBytes() - LittleFS.usedBytes() < 60000) { LittleFS.remove("/old.csv"); LittleFS.rename("/log.csv", "/old.csv"); }   /* keep the newest */
  File f = LittleFS.open("/log.csv", "a"); if (!f) return;
  if (f.size() == 0) f.println("time,room_c,humidity,lux,vent_c,air_on,lights_on");
  f.printf("%04d-%02d-%02d %02d:%02d,%.1f,%.0f,%.0f,%.1f,%d,%d\n", now_.year, now_.month, now_.day, now_.hour, now_.minute, room_c, humidity, lux, vent_c, air, lights); f.close();
}

/* ---------- serial: status | dump | time 2027-01-04 09:30 | clear ---------- */
static void command(String s) {
  int y, mo, d, h, mi; s.trim();
  if (sscanf(s.c_str(), "time %d-%d-%d %d:%d", &y, &mo, &d, &h, &mi) == 5 && y >= 2026 && y < 2100 && mo >= 1 && mo <= 12 && d >= 1 && d <= 31 && h >= 0 && h < 24 && mi >= 0 && mi < 60) {
    Wire.beginTransmission(0x68); Wire.write(0); for (int v : {0, mi, h, 1, d, mo, y - 2000}) Wire.write(tobcd(v));
    Serial.println(Wire.endTransmission() ? "clock not found" : "clock set");
  } else if (s == "dump") { for (const char *p : {"/old.csv", "/log.csv"}) if (LittleFS.exists(p)) { File f = LittleFS.open(p); while (f.available()) Serial.write(f.read()); } }
  else if (s == "clear") { LittleFS.remove("/old.csv"); LittleFS.remove("/log.csv"); Serial.println("log cleared"); }
  else Serial.printf("room %.1f C, vent %.1f C, %.0f%%, %.0f lux, air %s, lights %s, clock %s\n", room_c, vent_c, humidity, lux, air ? "ON" : "off", lights ? "ON" : "off", now_.ok ? "ok" : "not set");
}

void setup() {
  Serial.begin(115200); Wire.begin(PIN_SDA, PIN_SCL); LittleFS.begin(true); epd.init(0); send(0x23, 0x01);
}
void loop() {
  static String line; static uint32_t next = 0; static int last = -1; static bool drawn = false, was_air = false, was_light = false;
  while (Serial.available()) { char c = Serial.read(); if (c == '\n') { command(line); line = ""; } else if (line.length() < 60) line += c; }
  if ((int32_t)(millis() - next) < 0) { delay(10); return; }
  next = millis() + 5000; read_air(); read_light(); read_probe(); now_ = rtc_read();
  if (!now_.ok) { if (!drawn) show(); drawn = true; last = -1; return; }
  if (now_.minute == last) return;
  bool first = last < 0; last = now_.minute; minute();
  if (first || air != was_air || lights != was_light || now_.minute % 15 == 0) show();       /* e-paper wears, so redraw only when it matters */
  was_air = air; was_light = lights; drawn = true;
}
