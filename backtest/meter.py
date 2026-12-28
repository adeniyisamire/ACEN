"""Reads a utility meter export into even kW readings.

Understands Puget Sound Energy's "Load Profile Intervals" workbook (one sheet per
meter, with energy and reactive power mixed in one column) and plain CSV files."""
import os
import numpy as np, pandas as pd


def _even(s, hours):
    """Clock-change hours: the repeated autumn hour is averaged, the missing spring hour filled in."""
    s = s.groupby(level=0).mean(); full = pd.date_range(s.index[0], s.index[-1], freq=pd.Timedelta(hours=hours))
    s = s.reindex(full); gap = float(s.isna().mean()); week = round(168 / hours)
    s = s.interpolate(limit=round(6 / hours)); s = s.fillna(s.shift(week)).ffill().bfill()
    s = s[s.index >= s.index[0].ceil("D")]; per = round(24 / hours); s = s[:len(s) // per * per]
    return s, gap


def read(path, meter=None, time=None, use=None, unit="kwh", channel="KWH"):
    if path.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        names = [w.title for w in wb]; pick = [n for n in names if meter and meter in n] or ([] if meter else names)
        if len(pick) != 1: raise SystemExit("Choose one meter with --meter: " + ", ".join(names))
        rows = [r for r in wb[pick[0]].iter_rows(min_row=3, values_only=True) if r[1] is not None and str(r[4]).upper() == channel]
        if not rows: raise SystemExit(f"No {channel} readings in {pick[0]}")
        s = pd.Series([float(r[3]) for r in rows], pd.DatetimeIndex([r[1] for r in rows])).sort_index(); unit = "kwh"
    else:
        d = pd.read_csv(path); t = time or d.columns[0]; u = use or d.columns[1]
        s = pd.Series(pd.to_numeric(d[u].astype(str).str.replace(",", ""), errors="coerce").values, pd.to_datetime(d[t])).sort_index()
    hours = pd.Series(s.index).diff().median() / pd.Timedelta(hours=1)
    if hours not in (.25, .5, 1): raise SystemExit(f"Readings are {hours} h apart. Need 15, 30 or 60 minutes.")
    s, gap = _even(s / hours if unit == "kwh" else s, hours)
    return s, hours, gap


def date_args(items):
    """Dates typed as DATE or FROM:TO, or the name of a text file with one of those per line (# starts a comment)."""
    out = []
    for e in items:
        out += [w for w in (l.split("#")[0].strip() for l in open(e)) if w] if os.path.isfile(e) else [e]
    return out


def in_dates(day, items):
    hit = np.zeros(len(day), bool)
    for e in date_args(items):
        a, _, b = e.partition(":"); hit |= np.asarray((day >= a) & (day <= (b or a)))
    return hit


def closed_days(index, extra=(), events=()):
    """Weekends, federal holidays and any extra dates or FROM:TO ranges, minus days with an event in the building."""
    from pandas.tseries.holiday import USFederalHolidayCalendar
    day = index.normalize().unique(); shut = (day.dayofweek >= 5) | day.isin(USFederalHolidayCalendar().holidays(day[0], day[-1]))
    return pd.Series((np.asarray(shut) | in_dates(day, extra)) & ~in_dates(day, events), day)


def day_kinds(index, extra=(), events=()):
    """0 school day, 1 closed, 2 closed to classes but in use for an event. Event days are only ever compared with each other."""
    k = closed_days(index, extra, events).astype(int); k[in_dates(k.index, events)] = 2; return k
