#include "acen_core.h"
#include <math.h>
#include <string.h>
#define MAXF(a,b) ((a)>(b)?(a):(b))
#define MINF(a,b) ((a)<(b)?(a):(b))

/* ===== forecaster ===== */
void acen_model_init(acen_model *m, float typical_kw) {
  memset(m, 0, sizeof *m);
  m->scale = typical_kw > 0 ? typical_kw : 1.f;
  for (int h = 0; h < 24; h++)
    for (int i = 0; i < ACEN_NF; i++) {
      m->A[h][i][i] = 0.3f;                      /* ridge, pulled toward the prior below */
      float prior = i == 1 ? 0.4f : i == 2 ? 0.6f : 0.f;
      m->b[h][i] = 0.3f * prior; m->w[h][i] = prior;
    }
}
static float coolf(float t) { return MAXF(0.f, t - 18.f) / 10.f; }
static float heatf(float t) { return MAXF(0.f, 12.f - t) / 10.f; }
void acen_features(float *x, const float *load, const float *temp, const uint8_t *sd,
                   int now, int j, float scale) {
  int d = j - 24; while (d >= now) d -= 24;            /* latest day with this hour known... */
  int same = d; for (int k = 0; k < 6 && sd[same] != sd[j]; k++) same -= 24;   /* ...of the same kind */
  int wk = j - 168; while (wk >= now) wk -= 168;
  float an = 0; for (int k = 1; k <= 3; k++) an += load[now - k] - load[now - k - 168];
  float fade = 1.f; for (int k = now; k < j; k++) fade *= 0.85f;
  float c = coolf(temp[j]), h = heatf(temp[j]); int s = sd[j] ? 1 : 0;
  x[0] = 1.f; x[1] = load[same] / scale; x[2] = load[wk] / scale; x[3] = an / 3.f / scale * fade;
  x[4] = c; x[5] = h; x[6] = (float)s; x[7] = s ? c : 0.f; x[8] = s ? h : 0.f;
  /* the building itself stores heat: what the last day was like, and was it switched off? */
  float past = 0; for (int k = 1; k <= 24; k++) past += temp[j - k]; past /= 24.f;
  int d24 = j - 24;
  x[12] = coolf(past); x[13] = heatf(past);
  x[14] = (s && !sd[d24]) ? 1.f : 0.f; x[15] = x[14] * h;
  x[9] = c - coolf(temp[same]); x[10] = c - coolf(temp[wk]); x[11] = h - heatf(temp[same]);
}
void acen_learn(acen_model *m, int h, const float *x, float load, float forget) {
  float y = load / m->scale, p = 0;
  for (int i = 0; i < ACEN_NF; i++) p += m->w[h][i] * x[i];
  m->err[h] = m->n[h] ? 0.97f * m->err[h] + 0.03f * fabsf(p - y) * m->scale : 0.1f * m->scale;
  for (int i = 0; i < ACEN_NF; i++) {
    m->b[h][i] = forget * m->b[h][i] + x[i] * y;
    for (int j = 0; j < ACEN_NF; j++) m->A[h][i][j] = forget * m->A[h][i][j] + x[i] * x[j];
    m->A[h][i][i] += (1.f - forget) * 0.3f;
  }
  m->n[h]++;
}
void acen_solve(acen_model *m, int h) {         /* Cholesky */
  float L[ACEN_NF][ACEN_NF] = {{0}}, z[ACEN_NF];
  for (int i = 0; i < ACEN_NF; i++)
    for (int j = 0; j <= i; j++) {
      float s = m->A[h][i][j] + (i == j ? 1e-3f : 0.f);
      for (int k = 0; k < j; k++) s -= L[i][k] * L[j][k];
      if (i == j) { if (s <= 1e-7f) return; L[i][i] = sqrtf(s); } else L[i][j] = s / L[j][j];
    }
  for (int i = 0; i < ACEN_NF; i++) {
    float s = m->b[h][i]; for (int k = 0; k < i; k++) s -= L[i][k] * z[k]; z[i] = s / L[i][i]; }
  for (int i = ACEN_NF - 1; i >= 0; i--) {
    float s = z[i]; for (int k = i + 1; k < ACEN_NF; k++) s -= L[k][i] * m->w[h][k]; m->w[h][i] = s / L[i][i]; }
}
float acen_predict(const acen_model *m, int h, const float *x, float fallback) {
  if (m->n[h] < 14) return fallback;
  float y = 0; for (int i = 0; i < ACEN_NF; i++) y += m->w[h][i] * x[i];
  y *= m->scale;
  return (y >= 0.f && y < 5.f * m->scale) ? y : fallback;  /* reject nonsense */
}

/* ===== peak controller ===== */
/* Can the battery keep the grid at or below L for all n hours? */
static int feasible(const acen_batt *b, const float *net, const float *promised, int n,
                    float soc, float L) {
  float lo = b->soc_min * b->kwh, hi = b->soc_max * b->kwh;
  for (int i = 0; i < n; i++) {
    float gap = net[i] - L;
    if (promised && promised[i] > 0.f && promised[i] > gap) gap = MINF(promised[i], MAXF(0.f, net[i]));
    if (gap > 0.f) {                                   /* must discharge */
      if (gap > b->kw) return 0;
      soc -= gap / b->eta_d;
      if (soc < lo - 1e-4f * b->kwh) return 0;
    } else {                                           /* free to recharge */
      soc = MINF(hi, soc + MINF(b->kw, -gap) * b->eta_c);
    }
  }
  return 1;
}
float acen_hold_level(const acen_batt *b, const float *net, const float *promised, int n, float soc) {
  float top = 0.f;
  for (int i = 0; i < n; i++) top = MAXF(top, net[i]);
  float lo = MAXF(0.f, top - b->kw), hi = top;         /* top = no peak shaving at all */
  if (feasible(b, net, promised, n, soc, lo)) return lo;
  for (int k = 0; k < 18; k++) {
    float mid = 0.5f * (lo + hi);
    if (feasible(b, net, promised, n, soc, mid)) hi = mid; else lo = mid;
  }
  return hi;
}
float acen_level(const acen_batt *b, const float *net, const float *promised, int n, float soc,
                 float month_floor) {
  return MAXF(acen_hold_level(b, net, promised, n, soc), month_floor);
}
float acen_battery_power(const acen_batt *b, float level, float charge_level, float load,
                         float solar, float soc, float dt) {
  float net = load - solar, p = level - net;           /* room below the level, or shortfall */
  if (p > 0.f) p = MAXF(0.f, MINF(level, charge_level) - net);
  if (p < 0.f && net < -p) p = -MAXF(0.f, net);        /* never export the battery */
  p = MAXF(-b->kw, MINF(b->kw, p));
  float room = MAXF(0.f, b->soc_max * b->kwh - soc) / b->eta_c / dt;
  float have = MAXF(0.f, soc - b->soc_min * b->kwh) * b->eta_d / dt;
  return MAXF(-have, MINF(room, p));
}
float acen_step_soc(const acen_batt *b, float soc, float p, float dt) {
  return soc + (p >= 0.f ? p * b->eta_c : p / b->eta_d) * dt;
}

unsigned acen_pick_outlets(const float *w, int n, float other, float level, float max_w) {
  float total = other; unsigned best = 0, most = 0; float best_w = 1e12f, most_w = 0.f;
  for (int i = 0; i < n; i++) total += w[i];
  if (total <= level) return 0;
  for (unsigned s = 1; s < (1u << n); s++) {
    float x = 0.f; for (int i = 0; i < n; i++) if (s >> i & 1u) x += w[i];
    if (x > max_w) continue;
    if (total - x <= level && x < best_w) { best_w = x; best = s; }
    if (x > most_w) { most_w = x; most = s; }
  }
  return best ? best : most;
}

/* ===== ledger ===== */
void acen_ledger_add(acen_ledger *l, float load, float solar, float p, float self_kw, float dt) {
  l->load += load * dt; l->solar += solar * dt; l->self_use += self_kw * dt; l->hours += dt;
  l->grid += (load - solar + p + self_kw) * dt;
  if (p > 0.f) l->charged += p * dt; else l->discharged -= p * dt;
}
double acen_ledger_losses(const acen_ledger *l, double soc_change) {
  return l->charged - l->discharged - soc_change;
}
double acen_ledger_net(const acen_ledger *l, double soc_change) {
  return l->solar - acen_ledger_losses(l, soc_change) - l->self_use;
}
