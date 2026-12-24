"""Is it better to ease heating and cooling for an hour, or to buy a battery? Skyline-sized DC schools.
    python backtest/flex_vs_battery.py"""
import os
import numpy as np, pandas as pd
import acen, data, savings as S
from opportunities import FLEX, BATTERY

e, meta, D = data.load(); st = int(np.argmax(D["index"] >= "2017-01-01")); mo = D["month"][st:]; rows = []
for c in sorted(c for c in e if .75 * data.SKYLINE_SQFT <= meta.sqft.get(c, 0) <= 1.25 * data.SKYLINE_SQFT):
    x = e[c].values; sc = acen.schedule_for(x[st:].max()); cost = lambda g: acen.bill(sc, g, mo)["total"]
    flex, bat = acen.Batt(FLEX[0] * FLEX[1], FLEX[0], .9, .95, 0, 1), acen.batt(BATTERY, BATTERY / 2)
    q = acen.run(flex, D, x, "acen", st); y = x.copy(); y[st:] = q["grid"]; b = acen.run(bat, D, x, "acen", st)["grid"] + .1; both = acen.run(bat, D, y, "acen", st)["grid"] + .1
    rows.append(dict(school=c, flex=cost(x[st:]) - cost(y[st:]), battery=cost(x[st:]) - cost(b), battery_after_flex=cost(y[st:]) - cost(both),
                     flex_days=int(pd.Series(q["batt"] < -1).groupby(np.arange(len(mo)) // 24).any().sum())))
t = pd.DataFrame(rows).set_index("school"); t.round(0).to_csv(os.path.join(data.DIR, "..", "results", "flex_vs_battery.csv")); print(t.round().astype(int).to_string()); print("median\n", t.median().round().to_string())
