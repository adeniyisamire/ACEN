"""How much of the overnight load follows cold weather, and how much is there on mild nights too?

    python backtest/overnight.py intervals.xlsx weather.csv --meter P123 --temp-unit F

weather.csv holds local clock time in its first column and outdoor temperature in its
second. Extra lines above the readings are skipped.

Many buildings heat at night only when it gets cold, to protect pipes. That cannot explain
load that is just as high when it is 55 to 65 F outside. The mild-night level is therefore
load that needs another explanation. Load above it on colder nights is an UPPER limit on
cold protection, because ordinary heating follows the cold as well."""
import argparse, csv, re
import numpy as np, pandas as pd
import meter

MILD = (55, 65)          # F. Warm enough that cold protection should be idle, cool enough that cooling should be too.


def weather(path, unit="F"):
    rows = [(r[0], r[1]) for r in csv.reader(open(path, encoding="utf-8-sig")) if len(r) > 1 and re.match(r"\d{1,4}[-/]\d", r[0]) and re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", r[1])]
    if not rows: raise SystemExit("No readings found in the weather file.")
    t = pd.Series([float(v) for _, v in rows], pd.to_datetime([d for d, _ in rows])).groupby(level=0).mean()
    return t if unit == "F" else t * 1.8 + 32


def split(s, temp, window=(1, 4), least=10):
    """-> one row per night, and a summary. s in kW, temp in F, both on local time."""
    pick = lambda x: x[(x.index.hour >= window[0]) & (x.index.hour < window[1])]
    a, b = pick(s), pick(temp); d = pd.DataFrame(dict(kw=a.groupby(a.index.normalize()).mean(), f=b.groupby(b.index.normalize()).mean())).dropna()
    mild = d[(d.f >= MILD[0]) & (d.f < MILD[1])]; cold = d[d.f < 40]
    if len(mild) < least or len(cold) < least: raise SystemExit(f"Needs {least} mild and {least} cold nights. Found {len(mild)} and {len(cold)}.")
    base, spread = float(mild.kw.median()), float(mild.kw.quantile(.75) - mild.kw.quantile(.25)); c = float(cold.kw.median())
    return d, dict(nights=len(d), mild=len(mild), cold=len(cold), mild_kw=base, mild_spread=spread, cold_kw=c, follows_cold=max(0., c - base), always=min(1., base / c))


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("file"); a.add_argument("weather"); a.add_argument("--meter"); a.add_argument("--time"); a.add_argument("--use"); a.add_argument("--unit", choices=["kwh", "kw"], default="kwh")
    a.add_argument("--temp-unit", choices=["F", "C"], required=True); a.add_argument("--window", type=int, nargs=2, default=[1, 4], help="clock hours, default 1 to 4 am")
    o = a.parse_args(); s, h, _ = meter.read(o.file, o.meter, o.time, o.use, o.unit); d, r = split(s, weather(o.weather, o.temp_unit), o.window)
    print(f"{r['nights']} nights with both readings")
    print(f"Mild nights ({MILD[0]} to {MILD[1]} F, {r['mild']} of them): {r['mild_kw']:.0f} kW, middle half within {r['mild_spread']:.0f} kW")
    print(f"Cold nights (below 40 F, {r['cold']} of them): {r['cold_kw']:.0f} kW")
    print(f"About {r['always']:.0%} of the cold-night load is also there on mild nights, so cold protection does not explain it.")
    print(f"At most {r['follows_cold']:.0f} kW follows the cold. That includes ordinary heating.")
    if r["follows_cold"] <= r["mild_spread"]: print("That difference is no bigger than normal night-to-night variation.")
    print("This does not say what the equipment is or whether it is needed. Ask the people who run the building.")
