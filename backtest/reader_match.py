"""Does the wall reader agree with the school's meter?

    python backtest/reader_match.py reader.csv intervals.xlsx --meter P123

Compares the power in the hour after and before each time the reader saw the vent air
start or stop. If the timer theory is right, the meter should jump the same way.
One classroom cannot prove what the whole building does, and matching times are
evidence, not proof."""
import argparse
import numpy as np, pandas as pd
import meter


def match(reader, s, hours):
    """reader: air_on (0/1) indexed by minute. -> table of events with the meter's change in kW"""
    a = reader.astype(float).resample(pd.Timedelta(hours=hours)).mean().round().dropna(); ch = a.diff(); k = max(1, round(1 / hours)); out = []
    for t in ch.index[ch != 0].dropna():
        if t not in s.index or pd.isna(ch[t]): continue
        i = s.index.get_loc(t)
        if i < k + 1 or i + k + 1 > len(s): continue
        out.append(dict(time=t, air="starts" if ch[t] > 0 else "stops", meter_kw=float(s.iloc[i + 1:i + 1 + k].mean() - s.iloc[i - k:i].mean())))
    return pd.DataFrame(out, columns=["time", "air", "meter_kw"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reader"); p.add_argument("file"); p.add_argument("--meter")
    o = p.parse_args(); r = pd.read_csv(o.reader); r = r[r.time != "time"]; r.index = pd.to_datetime(r.time); s, h, _ = meter.read(o.file, o.meter)
    t = match(pd.to_numeric(r.air_on), s, h)
    if t.empty: raise SystemExit("No air starts or stops fall inside the meter's dates.")
    print(t.round(0).to_string(index=False)); up, dn = t[t.air == "starts"].meter_kw, t[t.air == "stops"].meter_kw
    ok = int((up > 0).sum() + (dn < 0).sum()); print(f"\nMeter moved the same way in {ok} of {len(t)} events. Middle change: {up.median():+.0f} kW at starts, {dn.median():+.0f} kW at stops.")
    if len(t) < 10: print("Fewer than 10 events: too few to say much. Leave the reader up longer.")
