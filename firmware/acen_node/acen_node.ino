/* ACEN classroom node. 12 V only; never connect any of this to building wiring.
 *
 * Every second:  measure -> check safety -> hold the grid level -> write the ledger
 * Every hour:    learn from the hour that ended -> forecast 36 h -> choose the level
 *
 * If the board loses power, crashes or loses a sensor, every relay drops out:
 * outlets fall back to the 12 V adapter and the charger disconnects. */
#include <Arduino.h>
#include <GxEPD2_BW.h>
#include <Fonts/FreeSansBold9pt7b.h>
#include <LittleFS.h>
#include <Wire.h>
#include <esp_task_wdt.h>
#include <acen_core.h>
#include "config.h"

GxEPD2_BW<GxEPD2_290_T94_V2, GxEPD2_290_T94_V2::HEIGHT> epd(GxEPD2_290_T94_V2(EPD_CS, EPD_DC, EPD_RST, EPD_BUSY));

static const acen_batt BATT = {BATT_WH, BATT_W, .94f, .94f, .05f, .95f};
static const int BACK = 24 * 14, KEEP = BACK + 24, HN = KEEP + ACEN_H + 1;

/* saved to flash every hour, restored after a power cut */
struct State {
  uint32_t magic;
  acen_model model;
  float load[HN], solar[HN], temp[HN];
  uint8_t school[HN];
  int now;                 /* index of the current hour in the arrays */
  int hours;               /* hours of history collected              */
  uint32_t hour_id;        /* hours since 2000, to notice a power cut */
  float soc, billed, soc_start;
  int bill_month;
  acen_ledger led;
};
static State st;
static const uint32_t MAGIC = 0xACE00003;

struct Clock { int year, month, day, hour, minute, dow; bool ok; };
static Clock clk;
static float outlet[3], batt_w, batt_v, solar_w, self_w, batt_c, grid_w, load_w;
static float level = 1e9f, fc_next = 0;
static unsigned on_batt = 0; static bool charging = false;
static double hour_load = 0, hour_solar = 0, q_grid = 0; static uint32_t hour_s = 0, q_s = 0;
static int last_hour = -1, last_quarter = -1;
static int dr_from = -1, dr_to = -1; static float dr_w = 0;
static const char *fault = nullptr;

/* ---------- sensors ---------- */
static bool rd16(uint8_t a, uint8_t reg, int16_t &v) {
  Wire.beginTransmission(a); Wire.write(reg);
  if (Wire.endTransmission(false) || Wire.requestFrom(a, (uint8_t)2) != 2) return false;
  uint8_t hi = Wire.read(), lo = Wire.read(); v = (int16_t)(hi << 8 | lo); return true;
}
static bool ina_begin(uint8_t a) {                      /* average 64 samples, 1.1 ms each */
  Wire.beginTransmission(a); Wire.write(0x00); Wire.write(0x47); Wire.write(0x27);
  return Wire.endTransmission() == 0;
}
static bool ina(uint8_t a, float &volts, float &watts) {
  int16_t s, b; if (!rd16(a, 0x01, s) || !rd16(a, 0x02, b)) return false;
  volts = (uint16_t)b * 1.25e-3f; watts = volts * (s * 2.5e-6f / SHUNT_OHM); return true;
}
static float ntc_c() {                                   /* beta 3950; open or shorted wire reads out of range */
  float r = analogReadMilliVolts(PIN_NTC) / 3300.f; if (r < .02f || r > .98f) return 999.f;
  float ohm = 10000.f * r / (1.f - r); return 1.f / (1.f / 298.15f + logf(ohm / 10000.f) / 3950.f) - 273.15f;
}
static int bcd(int v) { return (v >> 4) * 10 + (v & 15); }
static int tobcd(int v) { return v / 10 << 4 | v % 10; }
static Clock rtc_read() {                                /* DS3231 */
  Clock c = {}; Wire.beginTransmission(0x68); Wire.write(0);
  if (Wire.endTransmission(false) || Wire.requestFrom((uint8_t)0x68, (uint8_t)7) != 7) return c;
  int b[7]; for (int &x : b) x = Wire.read();
  c.minute = bcd(b[1]); c.hour = bcd(b[2] & 0x3f); c.day = bcd(b[4]); c.month = bcd(b[5] & 0x1f); c.year = 2000 + bcd(b[6]);
  c.ok = c.year >= 2026 && c.month >= 1 && c.month <= 12 && c.day >= 1 && c.hour < 24; return c;
}
static uint32_t days2000(int y, int m, int d) {
  static const int cum[] = {0,31,59,90,120,151,181,212,243,273,304,334}; y -= 2000;
  return y * 365 + (y + 3) / 4 + cum[m-1] + (m > 2 && y % 4 == 0) + d - 1;
}
static bool is_school(uint32_t day) { return (day + 5) % 7 < 5; }  /* 1 Jan 2000 was a Saturday. Add holidays here. */

/* ---------- outputs ---------- */
static void outputs(unsigned mask, bool charge) {
  for (int i = 0; i < 3; i++) digitalWrite(PIN_OUTLET[i], (mask >> i & 1) ? RELAY_ON : !RELAY_ON);
  digitalWrite(PIN_CHARGER, charge ? RELAY_ON : !RELAY_ON); on_batt = mask; charging = charge;
}

/* ---------- every hour ---------- */
static void save() {
  File f = LittleFS.open("/state.tmp", "w"); if (!f) return;
  bool ok = f.write((uint8_t *)&st, sizeof st) == sizeof st; f.close();
  if (ok) LittleFS.rename("/state.tmp", "/state.bin");
}
static void fill_calendar(uint32_t hour_id) {
  for (int i = 0; i < HN; i++) st.school[i] = is_school((hour_id - st.now + i) / 24);
}
static void plan() {
  float net[ACEN_H], pr[ACEN_H], x[ACEN_NF]; int n = st.now;
  for (int k = 0; k < ACEN_H; k++) {
    int j = n + k, h = (clk.hour + k) % 24; float sun = 0;
    for (int d = 1; d <= 3; d++) sun += st.solar[j - 24 * (d + (k >= 24))] / 3.f;       /* sun: mean of the last 3 days */
    float f = st.load[j - 168]; acen_features(x, st.load, st.temp, st.school, n, j, st.model.scale);
    f = acen_predict(&st.model, h, x, f); if (k == 0) fc_next = f;
    net[k] = f + MARGIN * st.model.err[h] - sun;
    pr[k] = dr_from >= 0 && h >= dr_from && h < dr_to && k < 24 ? dr_w : 0.f;
  }
  float hist[BACK]; for (int i = 0; i < BACK; i++) hist[i] = st.load[n - BACK + i] - st.solar[n - BACK + i];
  float usual = acen_hold_level(&BATT, hist, nullptr, BACK, BATT_WH / 2);
  level = acen_level(&BATT, net, pr, ACEN_H, st.soc, fmaxf(st.billed, FLOOR_FACTOR * usual));
}
static void new_hour() {
  uint32_t id = days2000(clk.year, clk.month, clk.day) * 24 + clk.hour;
  if (id == st.hour_id) { if (st.hours >= 24 * 9) plan(); return; }   /* restarted within the same hour */
  if (hour_s >= 1800) {                                  /* a full enough hour: learn from it */
    float x[ACEN_NF]; int h = (clk.hour + 23) % 24, n = st.now;
    st.load[n] = hour_load / hour_s; st.solar[n] = hour_solar / hour_s;
    if (st.hours >= 24 * 9) {
      acen_features(x, st.load, st.temp, st.school, n, n, st.model.scale);
      acen_learn(&st.model, h, x, st.load[n], FORGET); acen_solve(&st.model, h);
    } else if (st.hours == 24 * 8) {
      float m = 0; for (int i = n - 191; i <= n; i++) m += st.load[i] / 192; acen_model_init(&st.model, m);
    }
    st.hours++;
  } else st.load[st.now] = st.load[st.now - 24];
  uint32_t step = st.hour_id && id > st.hour_id ? id - st.hour_id : 1;
  for (uint32_t s = 0; s < step && s < (uint32_t)KEEP; s++) {
    if (++st.now >= KEEP) {
      memmove(st.load, st.load + 24, (HN - 24) * 4); memmove(st.solar, st.solar + 24, (HN - 24) * 4);
      memmove(st.temp, st.temp + 24, (HN - 24) * 4); st.now -= 24;
    }
    if (s) { st.load[st.now - 1] = st.load[st.now - 25]; st.solar[st.now - 1] = st.solar[st.now - 25]; }
  }
  st.hour_id = id; fill_calendar(id); hour_load = hour_solar = 0; hour_s = 0;
  if (clk.month != st.bill_month) { st.billed = 0; st.bill_month = clk.month; }
  if (st.hours >= 24 * 9) plan(); else level = 1e9f;     /* first 9 days: only watch and learn */
  File f = LittleFS.open("/ledger.csv", "a");
  if (f) {
    if (f.size() == 0) f.println("time,load_wh,solar_wh,grid_wh,charged_wh,discharged_wh,self_wh,stored_wh,net_wh,month_peak_w,level_w");
    f.printf("%04d-%02d-%02d %02d:00,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f\n", clk.year, clk.month, clk.day, clk.hour,
             st.led.load, st.led.solar, st.led.grid, st.led.charged, st.led.discharged, st.led.self_use, st.soc,
             acen_ledger_net(&st.led, st.soc - st.soc_start), st.billed, level > 1e8f ? 0.f : level); f.close();
  }
  save();
}

/* ---------- display ---------- */
static void show() {
  double net = acen_ledger_net(&st.led, st.soc - st.soc_start);
  epd.setRotation(1); epd.setFont(&FreeSansBold9pt7b); epd.setTextColor(GxEPD_BLACK); epd.setFullWindow(); epd.firstPage();
  do {
    epd.fillScreen(GxEPD_WHITE); epd.setCursor(6, 20);
    if (fault) epd.printf("STOPPED: %s", fault); else if (level > 1e8f) epd.printf("Learning: day %d of 9", st.hours / 24 + 1);
    else epd.printf("Holding grid at %.1f W", level);
    epd.setCursor(6, 46); epd.printf("Grid %.1f W   Load %.1f W", grid_w, load_w);
    epd.setCursor(6, 72); epd.printf("Sun %.1f W   Battery %d%%", solar_w, (int)(100 * st.soc / BATT_WH));
    epd.setCursor(6, 98); epd.printf("Ledger: %+.1f Wh", net);
    epd.setCursor(6, 122); epd.printf("ACEN itself used %.1f Wh", st.led.self_use);
  } while (epd.nextPage());
  epd.hibernate();
}

/* ---------- serial commands: status | dump | time 2026-12-24 09:30 | event 16 19 10 | noevent | clear ---------- */
static void command(String s) {
  int y, mo, d, h, mi; float w; s.trim();
  if (sscanf(s.c_str(), "time %d-%d-%d %d:%d", &y, &mo, &d, &h, &mi) == 5 && y >= 2026 && y < 2100 && mo >= 1 && mo <= 12 && d >= 1 && d <= 31 && h >= 0 && h < 24 && mi >= 0 && mi < 60) {
    Wire.beginTransmission(0x68); Wire.write(0); for (int v : {0, mi, h, 1, d, mo, y - 2000}) Wire.write(tobcd(v));
    Serial.println(Wire.endTransmission() ? "clock not found" : "clock set");
  } else if (sscanf(s.c_str(), "event %d %d %f", &h, &mi, &w) == 3 && h >= 0 && mi > h && mi <= 24 && w > 0) {
    dr_from = h; dr_to = mi; dr_w = fminf(w, BATT_W); if (st.hours >= 24 * 9) plan(); Serial.println("practice utility event set");
  } else if (s == "noevent") { dr_from = -1; if (st.hours >= 24 * 9) plan(); }
  else if (s == "dump") { File f = LittleFS.open("/ledger.csv"); while (f && f.available()) Serial.write(f.read()); }
  else if (s == "clear") { LittleFS.remove("/ledger.csv"); st.led = {}; st.soc_start = st.soc; Serial.println("ledger cleared"); }
  else Serial.printf("grid %.2f W, load %.2f W, sun %.2f W, battery %.2f W %.2f V %.0f C %d%%, self %.2f W, level %.1f W, next hour %.1f W, history %d h, %s\n",
                     grid_w, load_w, solar_w, batt_w, batt_v, batt_c, (int)(100 * st.soc / BATT_WH), self_w, level > 1e8f ? 0.f : level, fc_next, st.hours, fault ? fault : "ok");
}

void setup() {
  for (int p : PIN_OUTLET) { digitalWrite(p, !RELAY_ON); pinMode(p, OUTPUT); }
  digitalWrite(PIN_CHARGER, !RELAY_ON); pinMode(PIN_CHARGER, OUTPUT);
  Serial.begin(115200); Wire.begin(PIN_SDA, PIN_SCL, 400000); LittleFS.begin(true); epd.init(0);
  for (uint8_t a : {A_HOMES, A_LIBRARY, A_SCHOOL, A_BATTERY, A_SOLAR, A_SELF}) ina_begin(a);
  File f = LittleFS.open("/state.bin"); bool ok = f && f.read((uint8_t *)&st, sizeof st) == (int)sizeof st && st.magic == MAGIC; if (f) f.close();
  if (!ok) {
    memset(&st, 0, sizeof st); st.magic = MAGIC; st.now = BACK; st.soc = st.soc_start = BATT_WH / 2; acen_model_init(&st.model, 5.f);
    for (float &t : st.temp) t = 15.f;                   /* no outdoor sensor in the classroom: weather is held constant */
  }
  esp_task_wdt_add(NULL);                                /* a hang resets the board, and a reset drops the relays */
}

void loop() {
  static uint32_t next = 0, tick = 0; static String line;
  while (Serial.available()) { char c = Serial.read(); if (c == '\n') { command(line); line = ""; } else if (line.length() < 60) line += c; }
  if ((int32_t)(millis() - next) < 0) { delay(5); return; }
  next = millis() + 1000; tick++; esp_task_wdt_reset();

  /* measure */
  float v; bool ok = ina(A_HOMES, v, outlet[0]) & ina(A_LIBRARY, v, outlet[1]) & ina(A_SCHOOL, v, outlet[2]) &
                     ina(A_SOLAR, v, solar_w) & ina(A_SELF, v, self_w) & ina(A_BATTERY, batt_v, batt_w);
  batt_c = ntc_c(); clk = rtc_read();
  load_w = 0; float from_batt = 0;
  for (int i = 0; i < 3; i++) { outlet[i] = fmaxf(0, outlet[i]); load_w += outlet[i]; if (on_batt >> i & 1) from_batt += outlet[i]; }
  float charger_w = charging ? fmaxf(0, batt_w + from_batt - solar_w) : 0;
  grid_w = load_w - from_batt + charger_w / .88f + self_w;           /* the charger brick wastes about 12% */

  /* safety first */
  fault = !ok ? "sensor" : !clk.ok ? "set clock" : batt_c > T_MAX ? "battery temp" : batt_v > V_MAX ? "battery high" : batt_v < 9.f ? "no battery" : nullptr;
  st.soc = constrain(st.soc + (batt_w > 0 ? batt_w * BATT.eta_c : batt_w / BATT.eta_d) / 3600.f, 0.f, BATT_WH);
  if (batt_v > V_FULL && batt_w >= 0 && batt_w < 3.f) st.soc = BATT.soc_max * BATT_WH;
  static uint32_t low_s = 0; low_s = batt_v < V_EMPTY ? low_s + 1 : 0;
  if (low_s > 10) st.soc = fminf(st.soc, BATT.soc_min * BATT_WH);

  if (fault) { outputs(0, false); if (tick % 60 == 1) { show(); Serial.printf("STOPPED: %s\n", fault); } return; }

  /* act */
  float lv = level, base = load_w + self_w;
  if (dr_from >= 0 && clk.hour >= dr_from && clk.hour < dr_to) lv = fminf(lv, base - dr_w);
  bool can_give = st.soc > BATT.soc_min * BATT_WH && low_s <= 10;
  bool can_take = st.soc < BATT.soc_max * BATT_WH && batt_v < V_FULL && batt_c > T_CHARGE_MIN;
  static uint32_t hold = 0; if (hold) hold--;
  if (!hold || !can_give) {                                          /* at most one switch every 20 s, to spare the relays */
    unsigned want = level < 1e8f && can_give ? acen_pick_outlets(outlet, 3, self_w, lv, BATT_W) : 0;
    const float CHARGE_W = 20.f;                                     /* the charger is on or off, so ask for room first */
    bool charge = level < 1e8f && !want && can_take && base + CHARGE_W <= fminf(lv, fmaxf(st.billed, .8f * lv));
    if (want != on_batt || charge != charging) { outputs(want, charge); hold = 20; }
  }

  /* remember */
  acen_ledger_add(&st.led, load_w, solar_w, batt_w, self_w, 1.f / 3600.f);
  hour_load += load_w; hour_solar += solar_w; hour_s++; q_grid += grid_w; q_s++;
  int quarter = clk.minute / 15;
  if (quarter != last_quarter) { if (q_s > 600) st.billed = fmaxf(st.billed, q_grid / q_s); q_grid = 0; q_s = 0; last_quarter = quarter; }
  if (clk.hour != last_hour) { new_hour(); last_hour = clk.hour; show(); }
  else if (tick % 300 == 0) show();
}
