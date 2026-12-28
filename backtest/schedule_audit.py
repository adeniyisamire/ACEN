"""Finds equipment that runs on a timer while the building is closed. Needs no battery.

    python backtest/schedule_audit.py meter.xlsx --meter P123 --rate 0.121947 --closed 2025-12-22:2026-01-02

It looks for power that jumps up and later drops at the same clock times on most
closed days. Each day's saving is the SMALLER of the two jumps times the hours
between them, so ordinary daytime use on top is not counted.
It cannot tell what the equipment is or whether it is needed. A person has to."""
import argparse
import numpy as np, pandas as pd
import meter


def audit(s, hours, shut):
    """-> dict with the clock times, or None if there is no repeating step."""
    n = round(24 / hours); m = s.values.reshape(-1, n); shut = shut.reindex(s.index[::n]).values
    if shut.sum() < 8: return None
    k = max(1, round(1 / hours)); c = np.cumsum(np.c_[np.zeros(len(m)), m], axis=1); jump = np.full(m.shape, np.nan)
    for i in range(k + 1, n - k):                            # mean of the hour after minus the hour before (skipping one reading)
        jump[:, i] = (c[:, i + k] - c[:, i]) / k - (c[:, i - 1] - c[:, i - 1 - k]) / k
    now = np.diff(m, axis=1, prepend=np.nan); usual = np.nanmedian(now[shut][:, 1:], axis=0)
    up = 1 + int(np.argmax(usual)); down = 1 + int(np.argmin(usual))
    if down <= up: return None
    step = np.minimum(jump[:, up], -jump[:, down]).clip(0); floor = .05 * s.mean()
    seen = float((step[shut] > floor).mean())
    if seen < .5: return None
    kwh = pd.Series(step * (down - up) * hours, s.index[::n])
    return dict(on=up * hours, off=down * hours, kw=float(np.median(step[shut])), seen=seen, closed_days=int(shut.sum()), kwh=kwh, closed_kwh=float(kwh[shut].sum()))


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("file"); a.add_argument("--meter"); a.add_argument("--time"); a.add_argument("--use"); a.add_argument("--unit", choices=["kwh", "kw"], default="kwh")
    a.add_argument("--rate", type=float, default=.121947, help="$ per kWh, all charges"); a.add_argument("--closed", nargs="*", default=[], help="extra closed dates, DATE or FROM:TO")
    a.add_argument("--events", nargs="*", default=[], help="days the building was in use although closed to classes: DATE, FROM:TO, or a text file of them")
    o = a.parse_args(); s, h, gap = meter.read(o.file, o.meter, o.time, o.use, o.unit); shut = meter.closed_days(s.index, o.closed, o.events); r = audit(s, h, shut)
    print(f"{len(s)*h/24:.0f} days, {gap:.2%} filled in, {shut.sum()} closed days")
    night = s[(s.index.hour >= 1) & (s.index.hour < 3)].mean(); print(f"Always-on load at 1-3 am: {night:.0f} kW, {night/s.mean():.0%} of all energy used")
    if r is None: print("No repeating closed-day schedule found.")
    else:
        t = lambda x: f"{int(x):02d}:{round(x % 1 * 60):02d}"
        print(f"On closed days about {r['kw']:.0f} kW switches on at {t(r['on'])} and off at {t(r['off'])}, on {r['seen']:.0%} of them.")
        print(f"That is {r['closed_kwh']:,.0f} kWh, or ${r['closed_kwh']*o.rate:,.0f}, over this period if none of it is needed. Ask facilities what it is.")
        if not o.events: print("No --events given, so every weekend and holiday was treated as empty. Get the building's event calendar before quoting this.")
