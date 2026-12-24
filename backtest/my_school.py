"""Run ACEN on YOUR school's meter.

    python backtest/my_school.py meter.csv --schedule 26 --kwh 200

meter.csv needs a date-time column and a usage column (hourly, half-hourly or
15-minute). A PSE interval export works. Say --unit kwh if each row is energy
used in that interval (most utility exports), or --unit kw if it is power.
Optional: a temperature column in Celsius, named with --temp. At least 90 days."""
import argparse
import numpy as np, pandas as pd
import acen, data, savings as S

a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument("csv"); a.add_argument("--time", help="date-time column (default: first)"); a.add_argument("--use", help="usage column (default: second)")
a.add_argument("--temp"); a.add_argument("--unit", choices=["kwh", "kw"], default="kwh"); a.add_argument("--schedule", choices=["25", "26"])
a.add_argument("--kwh", type=float, default=S.DESIGN[0]); a.add_argument("--kw", type=float); a.add_argument("--cost-per-kwh", type=float, nargs=2, default=[280, 580])
o = a.parse_args(); kw = o.kw or o.kwh / 2
d = pd.read_csv(o.csv); t = o.time or d.columns[0]; u = o.use or d.columns[1]
s = pd.to_numeric(d[u].astype(str).str.replace(",", ""), errors="coerce"); s.index = pd.to_datetime(d[t]); s = s[~s.index.duplicated()].sort_index()
h = s.resample("h").sum(min_count=1) if o.unit == "kwh" else s.resample("h").mean()
gap = h.isna().mean(); h = h.interpolate(limit=6); h = h.fillna(h.shift(168)).ffill().bfill(); days = len(h) / 24
if days < 90: raise SystemExit(f"Only {days:.0f} days of data. ACEN needs at least 90 to learn and then be scored fairly.")
T = pd.Series(d[o.temp].values, pd.to_datetime(d[t])).groupby(level=0).first().resample("h").mean().reindex(h.index).interpolate().bfill().ffill().values if o.temp else np.full(len(h), 15.)
D = data.calendar(h.index); D["temp"] = T; D["temp_fc"] = data.imperfect_forecast(T) if o.temp else T
start = 24 * 365 if days >= 700 else 24 * 35
start += int(np.argmax(h.index[start:].is_month_start & (h.index[start:].hour == 0))) if (h.index[start:].is_month_start).any() else 0
x = h.values; scored = (len(h) - start) / 24; q = S.battery(x, D, start, o.kwh, kw, sched=o.schedule); yr = 365 / scored
print(f"{days:.0f} days read ({gap:.1%} missing), first {start//24} used only for learning, {scored:.0f} scored.")
print(f"Schedule {q['schedule']}, highest hour {x[start:].max():.0f} kW, bill about ${q['before']['total']*yr:,.0f} a year")
print(f"{o.kwh:.0f} kWh / {kw:.0f} kW battery: peak shaving saves about ${q['shave']*yr:,.0f} a year" + ("" if scored > 330 else "  (scaled up from part of a year, so rough)"))
c = S.commitment(o.kwh, kw)
print(f"PSE Flex C&I: up to ${c*S.DR_MAX:,.0f} a year for {c:.0f} kW (${S.DR_MAX:.0f}/kW is PSE's published maximum, not a promise)")
w, n = S.after_hours(x, D, start); print(f"After-hours alerts: {n}, worth up to ${w*yr*acen.RATES[q['schedule']]['e2']:,.0f} a year if every one is acted on")
lo, hi = [k * o.kwh for k in o.cost_per_kwh]; top, half = q["shave"]*yr + c*S.DR_MAX, q["shave"]*yr + c*S.DR_MAX/2
if half > 0: print(f"Battery cost ${lo:,.0f} to ${hi:,.0f}: pays back in {lo/top:.0f} to {hi/half:.0f} years")
