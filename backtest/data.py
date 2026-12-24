"""Load the school meters that ship with this repository."""
import os
import numpy as np, pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
SKYLINE_SQFT = 263300


def imperfect_forecast(temp, seed=7):
    """A weather forecast with realistic day-ahead error (about 1.5 C), so ACEN never sees the true future."""
    r = np.random.default_rng(seed); a = np.zeros(len(temp))
    for i in range(1, len(a)):
        a[i] = .95 * a[i-1] + r.normal(0, 1.5 * np.sqrt(1 - .95**2))
    return temp + a


def calendar(ix):
    """School day flag from weekdays and federal holidays. Real district calendars are better."""
    hol = USFederalHolidayCalendar().holidays(ix[0], ix[-1])
    return dict(hour=ix.hour.values, month=ix.month.values, bill=(ix.year * 12 + ix.month).values,
                school=((ix.dayofweek < 5) & ~ix.normalize().isin(hol)).astype(np.uint8), index=ix)


def load():
    e = pd.read_csv(os.path.join(DIR, "schools.csv.gz"), index_col=0, parse_dates=True)
    meta = pd.read_csv(os.path.join(DIR, "schools_meta.csv"), index_col=0)
    D = calendar(e.index); D["temp"] = e.pop("temp_c").values; e.pop("cloud")
    D["temp_fc"] = imperfect_forecast(D["temp"])
    eui = e.loc["2017"].sum() / meta.sqft                    # a real school uses more than 2 kWh/sq ft
    e = e[[c for c in e if not eui[c] < 2]]
    return e, meta, D
