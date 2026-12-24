"""Rebuild schools.csv.gz from the full Building Data Genome 2 files.
Usage: python make_subset.py DIR   (DIR holds elec.csv = electricity.csv, weather.csv, meta.csv = metadata.csv)"""
import sys, numpy as np, pandas as pd
D = sys.argv[1].rstrip("/") + "/"
m = pd.read_csv(D + "meta.csv"); m = m[(m.site_id == "Rat") & (m.sub_primaryspaceusage == "K-12 School")]
ids = set(m.building_id)
e = pd.read_csv(D + "elec.csv", index_col=0, parse_dates=True, usecols=lambda c: c == "timestamp" or c in ids)
ix = pd.date_range(e.index[0], e.index[-1], freq="h"); e = e.reindex(ix)
def ok(s):
    jump = s.max() / max(s.quantile(.999), 1e-9)
    return s.isna().mean() < .02 and (s <= 0).mean() < .005 and s.quantile(.999) >= 60 and jump < 1.6
keep = [c for c in e if ok(e[c])]
print(len(ids), "school meters,", len(keep), "kept after quality checks")
e = e[keep].interpolate(limit=6)
for c in keep: e[c] = e[c].fillna(e[c].shift(168)).bfill().ffill()
w = pd.read_csv(D + "weather.csv", parse_dates=["timestamp"]); w = w[w.site_id == "Rat"].set_index("timestamp").reindex(ix)
e.insert(0, "temp_c", w.airTemperature.interpolate().bfill()); e.insert(1, "cloud", (w.cloudCoverage.clip(0, 8).interpolate().bfill() / 8).round(3))
e.columns = [c.replace("Rat_education_", "") for c in e]; e.index.name = "timestamp"
e.round(2).to_csv("schools.csv.gz", compression=dict(method="gzip", mtime=0))
q = m.set_index("building_id").loc[keep, ["sqft", "yearbuilt"]]; q.index = [i.replace("Rat_education_", "") for i in q.index]; q.index.name = "school"
q.to_csv("schools_meta.csv")
