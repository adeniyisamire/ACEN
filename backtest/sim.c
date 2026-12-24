/* Hour-by-hour replay of a real building through the ACEN core.
 * The controller only ever sees the past plus a weather FORECAST. */
#include "../core/acen_core.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>
#define MX(a,b) ((a)>(b)?(a):(b))
#define MN(a,b) ((a)<(b)?(a):(b))

enum { M_NONE, M_TIMER, M_SETPOINT, M_ACEN, M_NAIVE, M_PERFECT };
/* M_TIMER    discharge on a fixed morning-to-afternoon schedule on weekdays
 * M_SETPOINT hold last year's level, raise it only when it breaks (no forecast)
 * M_ACEN     learned forecast          M_NAIVE  "same as last week" forecast
 * M_PERFECT  told the true future: the best any controller could do
 * fine[] is optional: `sub` readings per hour (4 for a 15-minute meter). Planning stays
 * hourly on load[]; the battery then follows, and is billed on, every fine reading.
 * err[4] = {sum|ACEN error|, sum|last-week error|, sum load, count}, 24 h ahead */
void run(const acen_batt *b, const float *load, const float *sol, const float *sol_fc,
         const float *temp, const float *temp_fc, const uint8_t *hr, const int *mi,
         const uint8_t *sd, const float *promise, int n, int start, int mode,
         float floor_factor, float margin, float forget,
         const float *fine, int sub, float *grid, float *batt, float *fc24, double *err) {
  static acen_model m; float mean = 0, x[ACEN_NF];
  for (int i = 0; i < start; i++) mean += load[i];
  acen_model_init(&m, mean / start); if (err) memset(err, 0, 4 * sizeof *err);
  float *t = malloc(sizeof(float) * n), *tmp = malloc(sizeof(float) * 800); memcpy(t, temp, sizeof(float) * n);
  float soc = 0.5f * b->kwh, flr = 0, billed = 0, safe = 0;
  for (int i = 192; i < n; i++) {
    float F[ACEN_H];                                      /* load forecast issued this hour */
    if (mode >= M_ACEN && i >= start) {
      for (int k = 0; k < ACEN_H && i + k < n; k++) t[i+k] = temp_fc[i+k];
      for (int k = 0; k < ACEN_H; k++) {
        int j = i + k < n ? i + k : n - 1; F[k] = load[j-168];
        if (mode == M_ACEN) { acen_features(x, load, t, sd, i, j, m.scale); F[k] = acen_predict(&m, hr[j], x, F[k]); }
        if (err && k < 24) { err[0] += fabsf(F[k] - load[j]); err[1] += fabsf(load[j-168] - load[j]); err[2] += load[j]; err[3] += 1; }
      }
      if (fc24 && i + 23 < n) fc24[i+23-start] = F[23];         /* forecast made a day before */
    }
    if (i >= start) {
      if (i == start || mi[i] != mi[i-1]) {               /* a new bill starts */
        billed = 0;
        int len = 0; while (i + len < n && mi[i+len] == mi[i]) len++;
        if (mode == M_PERFECT) {
          for (int k = 0; k < len; k++) tmp[k] = load[i+k] - sol[i+k];
          safe = flr = acen_hold_level(b, tmp, promise ? promise + i : 0, len, soc);
        } else {                                          /* same weeks last year, scaled to recent use */
          if (i >= 8736 + 672) {
            int a = i - 8736; double r1 = 0, r0 = 0;
            for (int k = 1; k <= 672; k++) { r1 += load[i-k]; r0 += load[a-k]; }
            float r = r0 > 0 ? (float)(r1 / r0) : 1.f; r = MN(1.25f, MX(0.8f, r));
            for (int k = 0; k < len; k++) tmp[k] = load[a+k] * r - sol[a+k];
          } else {                                        /* first year: use the last four weeks */
            len = MN(672, i); for (int k = 0; k < len; k++) tmp[k] = load[i-len+k] - sol[i-len+k];
          }
          safe = acen_hold_level(b, tmp, 0, len, 0.5f * b->kwh);
          flr = floor_factor * safe; safe *= mode == M_SETPOINT ? floor_factor : 0.8f;
        }
      }
      float level = flr;
      if (mode >= M_ACEN) {
        float net[ACEN_H], pr[ACEN_H];
        for (int k = 0; k < ACEN_H; k++) {
          int j = i + k < n ? i + k : n - 1;
          net[k] = mode == M_PERFECT ? load[j] - sol[j] : F[k] + margin * m.err[hr[j]] - sol_fc[j];
          pr[k] = promise ? promise[j] : 0.f;
          if (mi[j] != mi[i]) net[k] = MN(net[k], flr);   /* next month's bill is a separate problem */
        }
        level = acen_level(b, net, pr, ACEN_H, soc, flr);
      }
      for (int q = 0; q < sub; q++) {
        float L = fine ? fine[i*sub+q] : load[i], S = sol[i], p = 0, dt = 1.f / sub;
        if (mode == M_TIMER) {
          float use = b->kwh * (b->soc_max - b->soc_min);
          if (sd[i] && hr[i] >= 8 && hr[i] < 16) p = -MN(MN(b->kw, use * b->eta_d / 8.f), MX(0.f, L - S));
          else if (hr[i] < 6) p = MN(b->kw, use / b->eta_c / 6.f);
          float room = (b->soc_max * b->kwh - soc) / b->eta_c / dt, have = (soc - b->soc_min * b->kwh) * b->eta_d / dt;
          p = MX(-MX(0.f, have), MN(MX(0.f, room), p));
        } else if (mode != M_NONE) {
          float lv = MX(level, billed);
          if (promise && promise[i] > 0.f) lv = MN(lv, L - S - promise[i]);
          p = acen_battery_power(b, lv, MX(billed, safe), L, S, soc, dt);
        }
        soc = acen_step_soc(b, soc, p, dt);
        grid[(i-start)*sub+q] = L - S + p; if (batt) batt[(i-start)*sub+q] = p;
        billed = MX(billed, L - S + p); flr = MX(flr, billed); /* already billed: no point staying below */
      }
    }
    t[i] = temp[i]; acen_features(x, load, t, sd, i, i, m.scale);
    acen_learn(&m, hr[i], x, load[i], forget); acen_solve(&m, hr[i]);
  }
  free(t); free(tmp);
}
