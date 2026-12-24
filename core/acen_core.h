/* ACEN core: forecaster, peak controller and energy ledger.
 *
 * Plain C99, 32-bit floats, no heap, no operating-system calls. The SAME file is
 * compiled into the ESP32 firmware and into the desktop backtest, so the code
 * that was tested is the code that runs on the board.
 *
 * Units: power in kW, energy in kWh, money in dollars. The classroom pilot uses
 * the same code with W and Wh, because the maths does not care about the scale. */
#ifndef ACEN_CORE_H
#define ACEN_CORE_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

#define ACEN_H   36   /* hours looked ahead   */
#define ACEN_NF  16   /* features per forecast */

/* ---------- battery ---------- */
typedef struct {
  float kwh, kw;            /* rated energy and power                    */
  float eta_c, eta_d;       /* charge and discharge efficiency (0..1)    */
  float soc_min, soc_max;   /* fraction of kwh the controller may use    */
} acen_batt;

/* ---------- forecaster: 24 small regressions, one per hour of the day ---------- */
typedef struct {
  float A[24][ACEN_NF][ACEN_NF], b[24][ACEN_NF], w[24][ACEN_NF];
  float err[24];            /* running average error, same unit as load  */
  float scale;
  uint32_t n[24];
} acen_model;

void  acen_model_init(acen_model *m, float typical_load);
/* Features for hour j as seen from hour `now` (j >= now). load[] is only read
 * before `now`. temp[j] may be a weather forecast. Needs 8 days before `now`. */
void  acen_features(float *x, const float *load, const float *temp,
                    const uint8_t *schoolday, int now, int j, float scale);
void  acen_learn(acen_model *m, int hour, const float *x, float load, float forget);
void  acen_solve(acen_model *m, int hour);
float acen_predict(const acen_model *m, int hour, const float *x, float fallback);

/* ---------- peak controller ---------- */
/* Lowest grid level the battery can hold for the next n hours of net load,
 * starting from `soc` (kWh). This is exact when the net load is known.
 * promised[i] is battery power already committed for hour i, for example to a
 * utility demand-response event; pass 0 (NULL) if there is none. */
float acen_hold_level(const acen_batt *b, const float *net, const float *promised,
                      int n, float soc);

/* Level to hold right now: what the battery can really deliver over the forecast,
 * but never below month_floor (the peak already on this month's bill, or a level the
 * month is sure to reach), because staying below that saves nothing. */
float acen_level(const acen_batt *b, const float *net_forecast, const float *promised,
                 int n, float soc, float month_floor);

/* Called every second with MEASURED values. Returns battery power at the AC side:
 * + charges, - discharges. Never exports battery energy to the grid.
 * Discharges to hold the grid at `level`. Charges only while the grid stays under
 * `charge_level`, so that refilling the battery can never set a new monthly peak. */
float acen_battery_power(const acen_batt *b, float level, float charge_level, float load,
                         float solar, float soc, float dt_h);
float acen_step_soc(const acen_batt *b, float soc, float p_ac, float dt_h);

/* For hardware that switches whole outlets between grid and battery (the classroom
 * node): the smallest set of outlets that brings the grid down to `level`. Returns a
 * bit mask of outlets to run from the battery; if none is enough, all that fit max_w. */
unsigned acen_pick_outlets(const float *outlet_w, int n, float other_grid_w, float level, float max_w);

/* ---------- energy ledger ---------- */
typedef struct {
  double load, solar, grid, charged, discharged;   /* kWh */
  double self_use;                                 /* kWh ACEN itself has used */
  double hours;
} acen_ledger;
void   acen_ledger_add(acen_ledger *l, float load, float solar, float p_batt,
                       float self_kw, float dt_h);
/* kWh lost inside the battery and its converter, given the change in stored energy */
double acen_ledger_losses(const acen_ledger *l, double soc_change);
/* Energy ACEN is accountable for: solar used on site minus battery losses minus its own use.
 * Negative means ACEN used more energy than it saved, and the display says so. */
double acen_ledger_net(const acen_ledger *l, double soc_change);
#ifdef __cplusplus
}
#endif
#endif
