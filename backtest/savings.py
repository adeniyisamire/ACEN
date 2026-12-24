"""Turns a year of hourly meter data into ACEN's yearly savings, stream by stream."""
import numpy as np, pandas as pd
import acen

DR_MAX = 130.       # $/kW-year: the MOST PSE says Flex C&I pays (capacity + performance)
DR_EVENTS = 10      # assumed events per season; PSE does not publish a count
STANDBY_KW = .2     # assumed: battery inverter, cooling and ACEN itself, all year
ALERT_AFTER = 3     # hours of unusual after-hours use before ACEN raises an alert
DESIGN = (200, 100) # kWh, kW


def events(D):
    """ASSUMED event days: the 10 coldest winter school days (7-10 am) and 10 hottest summer ones (4-7 pm)."""
    ix = D["index"]; p = np.zeros(len(ix), np.float32)
    day = pd.DataFrame(dict(t=D["temp"], s=D["school"]), index=ix).resample("D").agg(dict(t="mean", s="max"))
    for y in sorted(set(ix.year)):
        d = day[(day.index.year == y) & (day.s == 1)]
        for t in d[d.index.month.isin([12, 1, 2])].t.nsmallest(DR_EVENTS).index: p[(ix >= t + pd.Timedelta(hours=7)) & (ix < t + pd.Timedelta(hours=10))] = 1
        for t in d[d.index.month.isin([7, 8, 9])].t.nlargest(DR_EVENTS).index: p[(ix >= t + pd.Timedelta(hours=16)) & (ix < t + pd.Timedelta(hours=19))] = 1
    return p


def commitment(kwh, kw):
    """kW promised for a 3-hour event, with 15% held back."""
    return min(kw, .85 * .9 * .94 * kwh / 3)


def battery(x, D, start, kwh, kw, mode="acen", dr=False, sched=None, **k):
    month = D["month"][start:]; sched = sched or acen.schedule_for(x[start:].max())
    ev = events(D) if dr else None; c = commitment(kwh, kw) if dr else 0
    r = acen.run(acen.batt(kwh, kw), D, x, mode, start, promise=ev * c if dr else None, **k)
    a = acen.bill(sched, x[start:], month); b = acen.bill(sched, r["grid"] + STANDBY_KW, month)
    kw_ev = float(np.clip(-r["batt"][ev[start:] > 0], 0, c).mean()) if dr else 0.
    return dict(schedule=sched, before=a, after=b, shave=a["total"] - b["total"], event_kw=kw_ev, dr_max=kw_ev * DR_MAX, run=r)


def after_hours(x, D, start):
    """Energy above BOTH the day-ahead forecast and the usual level by 15%+, nights and days off.
    Counts only what happens after the alert fires. Someone still has to switch it off."""
    hr, sd = D["hour"], D["school"]; y = x[start:]
    fc = acen.run(acen.batt(1, 1), D, x, "acen", start)["fc24"]
    idle = (sd[start:] == 0) | (hr[start:] < 5) | (hr[start:] >= 22); kwh = n = run = 0
    for i in np.arange(len(y)):
        t = start + i
        if not idle[i]: run = 0; continue
        past = [x[t - 24*k] for k in range(1, 29) if t - 24*k >= 0 and sd[t - 24*k] == sd[t]]
        ref = max(fc[i], np.median(past) if past else y[i])
        if y[i] > 1.15 * ref:
            run += 1; n += run == ALERT_AFTER
            if run > ALERT_AFTER: kwh += y[i] - ref
        else: run = 0
    return float(kwh), int(n)
