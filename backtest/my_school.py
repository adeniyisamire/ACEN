"""Run ACEN's battery controller on YOUR school's meter.

    python backtest/my_school.py intervals.xlsx --meter P123 --schedule 26 --kwh 200

Reads PSE's interval workbook or a CSV with a date-time and a usage column (15, 30
or 60 minutes, at least 90 days). Demand is billed on the single highest reading of each month.
Optional: a CSV temperature column in Celsius, named with --temp."""
import argparse
import numpy as np, pandas as pd
import acen, data, meter, savings as S

a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument("file"); a.add_argument("--meter"); a.add_argument("--time"); a.add_argument("--use"); a.add_argument("--temp")
a.add_argument("--unit", choices=["kwh", "kw"], default="kwh"); a.add_argument("--schedule", choices=["25", "26"]); a.add_argument("--closed", nargs="*", default=[], help="extra closed dates, DATE or FROM:TO")
a.add_argument("--kwh", type=float, default=S.DESIGN[0]); a.add_argument("--kw", type=float); a.add_argument("--cost-per-kwh", type=float, nargs=2, default=[280, 580])
o = a.parse_args(); kw = o.kw or o.kwh / 2
s, hours, gap = meter.read(o.file, o.meter, o.time, o.use, o.unit); sub = round(1 / hours); h = s.resample("h").max(); ix = h.index; days = len(h) / 24
if days < 90: raise SystemExit(f"Only {days:.0f} days of data. ACEN needs at least 90 to learn and then be scored fairly.")
D = data.calendar(ix); D["school"] = (~meter.closed_days(ix, o.closed).reindex(ix.normalize()).values).astype(np.uint8)
T = np.full(len(h), 15.)
if o.temp:
    d = pd.read_csv(o.file); T = pd.Series(d[o.temp].values, pd.to_datetime(d[o.time or d.columns[0]])).groupby(level=0).first().resample("h").mean().reindex(ix).interpolate().bfill().ffill().values
D["temp"] = T; D["temp_fc"] = data.imperfect_forecast(T) if o.temp else T
start = 24 * 365 if days >= 700 else 24 * 34; first = (ix[start:].day == 1) & (ix[start:].hour == 0); start += int(np.argmax(first))
raw = s.values[start * sub:]; month = np.repeat(D["month"][start:], sub); n = len(raw) * hours / 24; yr = 365 / n; sched = o.schedule or acen.schedule_for(raw.max())
def saved(mode, **k):
    r = acen.run(acen.batt(o.kwh, kw), D, h.values, mode, start, fine=s.values, **k)
    return acen.bill(sched, raw, month, hours)["total"] - acen.bill(sched, r["grid"] + S.STANDBY_KW, month, hours)["total"]
bill = acen.bill(sched, raw, month, hours); v = {m: saved(m, **(dict(floor_factor=.8) if m == "setpoint" else {})) for m in ("setpoint", "naive", "acen", "perfect")}
print(f"{days:.0f} days read, first {start//24} only for learning, {n:.0f} scored ({ix[start].date()} to {ix[-1].date()}).")
print(f"Schedule {sched}, highest demand {raw.max():.0f} kW, bill about ${bill['total']*yr:,.0f} a year, of which ${bill['demand']*yr:,.0f} is demand")
print(f"{o.kwh:.0f} kWh / {kw:.0f} kW battery, saved in the {n:.0f} scored days: ACEN ${v['acen']:,.0f}  |  fixed limit ${v['setpoint']:,.0f}  |  last-week forecast ${v['naive']:,.0f}  |  perfect ${v['perfect']:,.0f}")
c = S.commitment(o.kwh, kw); year = v["acen"] * yr; lo, hi = [k * o.kwh for k in o.cost_per_kwh]
print(f"ACEN scaled to a year: about ${year:,.0f} from lower peaks. PSE Flex C&I could add up to ${c*S.DR_MAX:,.0f} for {c:.0f} kW (published maximum, not a promise)")
if year > 0: print(f"Battery cost ${lo:,.0f} to ${hi:,.0f}: pays back in {lo/year:.0f} to {hi/year:.0f} years from lower peaks alone")
