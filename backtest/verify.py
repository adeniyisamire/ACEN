"""Measures what a real test saved, with an error margin.

    python backtest/verify.py intervals.xlsx --meter P123 --test 2027-01-16:2027-01-17 --hours 5 19 --closed ...

Compares each test day with the 8 nearest untouched days of the same kind (closed,
school, or closed with an event), adjusted for how much power the building used in the hours just before.
The margin comes from predicting ordinary days the same way and seeing how wrong that is.
A saving counts as VERIFIED only if it is larger than that 95% margin."""
import argparse
import numpy as np, pandas as pd
import meter


def check(s, hours, test, window, shut, near=8):
    n = round(24 / hours); m = s.values.reshape(-1, n); d = s.index[::n]; kind = shut.reindex(d).values; a, b = [round(v / hours) for v in window]
    use = m[:, a:b].sum(1) * hours; pre = m[:, max(0, a - round(3 / hours)):a - 1].mean(1); isin = d.isin(test)
    def predict(i, skip):
        ok = np.where((kind == kind[i]) & ~isin & ~np.isin(np.arange(len(d)), skip))[0]; j = ok[np.argsort(abs(ok - i), kind="stable")[:near]]
        return use[j].mean() + (b - a) * hours * slope * (pre[i] - pre[j].mean())
    slope = 0.; k = np.where(~isin)[0]; err0 = lambda: np.array([use[i] - predict(i, [i]) for i in k if kind[i] == kind[np.where(isin)[0][0]]])
    best = []
    for v in (0., .5, 1.): slope = v; best.append((err0().std(), v))
    slope = min(best)[1]; e = err0(); t = np.where(isin)[0]; saved = np.array([predict(i, [i]) - use[i] for i in t]); L = len(t)
    blocks = np.array([e[i:i + L].mean() for i in range(len(e) - L + 1)])          # neighbours share weather, so keep them together
    margin = float(np.quantile(abs(blocks), .95)); return dict(kwh=float(saved.sum()), margin=margin * L, days=L, verified=bool(saved.mean() > margin), usual=float(use[kind == kind[t[0]]].mean()))


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("file"); a.add_argument("--meter"); a.add_argument("--time"); a.add_argument("--use"); a.add_argument("--unit", choices=["kwh", "kw"], default="kwh")
    a.add_argument("--test", required=True, help="DATE or FROM:TO"); a.add_argument("--hours", type=float, nargs=2, default=[5, 19]); a.add_argument("--closed", nargs="*", default=[]); a.add_argument("--events", nargs="*", default=[]); a.add_argument("--rate", type=float, default=.121947)
    o = a.parse_args(); s, h, _ = meter.read(o.file, o.meter, o.time, o.use, o.unit); f, _, t = o.test.partition(":"); days = pd.date_range(f, t or f)
    if not days.isin(s.index.normalize()).all(): raise SystemExit("The test days are not in this file.")
    kind = meter.day_kinds(s.index, o.closed, o.events)
    if kind.reindex(days).nunique() > 1: raise SystemExit("Test days must all be the same kind: school, closed, or event.")
    if (kind == kind[days[0]]).sum() - len(days) < 8: raise SystemExit("Fewer than 8 ordinary days of this kind to compare with.")
    r = check(s, h, days, o.hours, kind)
    print(f"{r['days']} test day(s): {r['kwh']:,.0f} kWh saved, give or take {r['margin']:,.0f} (95%). Worth ${r['kwh']*o.rate:,.0f}.")
    print("VERIFIED: larger than ordinary day-to-day variation." if r["verified"] else "NOT VERIFIED: this could be ordinary variation. Test longer.")
