"""Reproduces every savings number in the README. Takes about a minute.
    python backtest/run_backtest.py"""
import json, os
import numpy as np, pandas as pd
import acen, data, savings as S

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results"); os.makedirs(OUT, exist_ok=True)
e, meta, D = data.load(); start = int(np.argmax(D["index"] >= "2017-01-01"))
lo, hi = .75 * data.SKYLINE_SQFT, 1.25 * data.SKYLINE_SQFT
comp = sorted(c for c in e if lo <= meta.sqft.get(c, 0) <= hi)
rest = [c for c in sorted(e) if c not in comp]; tuned, unseen = rest[::2], rest[1::2]
print(len(e.columns), "schools:", len(tuned), "used for tuning,", len(unseen), "never tuned on,", len(comp), "Skyline-sized (also never tuned on)")

# 1. Does the prediction help? Same battery (1.2 hours of average load), five ways to run it, unseen schools only.
rows = []
for c in unseen + comp:
    x = e[c].values; mean = x[:start].mean(); r = dict(school=c)
    for m in ("timer", "setpoint", "naive", "acen", "perfect"):
        q = S.battery(x, D, start, 1.2 * mean, .6 * mean, m, **(dict(floor_factor=.8) if m == "setpoint" else {}))
        r[m] = q["shave"]
        if m == "acen": r["err_acen"], r["err_lastweek"] = q["run"]["err"][:2] / q["run"]["err"][2]
    rows.append(r)
m = pd.DataFrame(rows).set_index("school"); m.round(4).to_csv(f"{OUT}/methods_unseen_schools.csv")
methods = m[["timer", "setpoint", "naive", "acen", "perfect"]].mean()
print("\nMean yearly bill saving, unseen schools ($)\n", methods.round(0).to_string())
print("forecast error: ACEN %.1f%%, last-week rule %.1f%%" % (100 * m.err_acen.mean(), 100 * m.err_lastweek.mean()))

# 2. How big a battery? Skyline-sized schools.
size = []
for kwh in (50, 100, 150, 200, 250, 300, 400):
    for c in comp:
        a = S.battery(e[c].values, D, start, kwh, kwh / 2); q = S.battery(e[c].values, D, start, kwh, kwh / 2, dr=True)
        size.append(dict(kwh=kwh, school=c, shave_only=a["shave"], shave_with_dr=q["shave"], event_kw=q["event_kw"], dr_max=q["dr_max"],
                         total_max=q["shave"] + q["dr_max"], total_half=q["shave"] + q["dr_max"] / 2))
size = pd.DataFrame(size); size.round(1).to_csv(f"{OUT}/battery_size.csv", index=False)
print("\nMedian of the Skyline-sized schools, $/year\n", size.groupby("kwh")[["shave_only", "shave_with_dr", "dr_max", "total_half", "total_max"]].median().round(0).to_string())
print("Lowest school, $/year\n", size.groupby("kwh")[["shave_only", "total_half", "total_max"]].min().round(0).to_string())

# 3. The recommended design, school by school.
kwh, kw = S.DESIGN; rows = []
for c in comp:
    x = e[c].values; q = S.battery(x, D, start, kwh, kw, dr=True); a = S.battery(x, D, start, kwh, kw); w, n = S.after_hours(x, D, start)
    rows.append(dict(school=c, sqft=meta.sqft[c], schedule=q["schedule"], peak_kw=x[start:].max(), bill_before=q["before"]["total"],
                     peak_shaving_only=a["shave"], peak_shaving=q["shave"], event_kw=q["event_kw"], demand_response_max=q["dr_max"],
                     total_max=q["shave"] + q["dr_max"], total_half=q["shave"] + q["dr_max"] / 2,
                     extra_kwh=float((q["run"]["grid"] - x[start:]).sum() + S.STANDBY_KW * (len(x) - start)), after_hours_kwh=w, after_hours_alerts=n, after_hours_value=w * acen.RATES[q["schedule"]]["e2"]))
d = pd.DataFrame(rows).set_index("school"); d.round(1).to_csv(f"{OUT}/skyline_sized_schools.csv"); print("\n", d.round(0).T.to_string())
med = d.select_dtypes("number").median()
need = float((5000 - med.peak_shaving) / med.event_kw)
json.dump(dict(design_kwh=kwh, design_kw=kw, schools=dict(tuned=len(tuned), unseen=len(unseen), comparable=len(comp)),
               methods_mean={k: round(v) for k, v in methods.items()}, forecast_error=dict(acen=round(m.err_acen.mean(), 4), last_week=round(m.err_lastweek.mean(), 4)),
               median={k: round(v) for k, v in med.items()}, lowest_total_max=round(d.total_max.min()), lowest_total_half=round(d.total_half.min()),
               dr_rate_needed_for_5000_median=round(need, 1), schools_over_5000=dict(peak_only=int((d.peak_shaving_only > 5000).sum()), half=int((d.total_half > 5000).sum()), max=int((d.total_max > 5000).sum()))),
          open(f"{OUT}/summary.json", "w"), indent=1)
print("\nDemand response rate needed for a $5,000 median: $%.0f per kW-year" % need)
