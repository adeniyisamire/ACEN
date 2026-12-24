"""Draws the README charts from the files in results/. Run run_backtest.py first."""
import json, os
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import acen, data, savings as S
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results") + "/"
INK, SOFT, GRID, BLUE, ORANGE, MUTE = "#191919", "#666666", "#e6e6e6", "#257de0", "#f47230", "#b9bec4"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": INK,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False, "axes.edgecolor": GRID, "axes.axisbelow": True})
s = json.load(open(R + "summary.json"))

def title(ax, t, sub): ax.set_title(t + "\n", loc="left", fontsize=14, fontweight="bold"); ax.text(0, 1.03, sub, transform=ax.transAxes, color=SOFT, fontsize=10)

# savings by school
d = pd.read_csv(R + "skyline_sized_schools.csv", index_col=0).sort_values("total_max"); fig, ax = plt.subplots(figsize=(9, 4.6)); y = np.arange(len(d))
ax.barh(y, d.peak_shaving, .55, color=BLUE, label="Lower monthly peaks"); ax.barh(y, d.demand_response_max, .55, left=d.peak_shaving, color=ORANGE, edgecolor="white", linewidth=1.5, label="PSE demand response, at its published maximum")
for i, v in enumerate(d.total_max): ax.text(v + 180, i, f"${v:,.0f}", va="center", fontweight="bold")
ax.plot([5000, 5000], [-.5, len(d) - .55], color=INK, lw=1.2, ls=(0, (4, 3))); ax.text(5000, len(d) - .5, "$5,000 goal", ha="center", va="bottom", fontsize=9.5)
ax.set_yticks(y, [f"{n}  ({q/1000:,.0f}k sq ft)" for n, q in zip(d.index, d.sqft)]); ax.tick_params(length=0); ax.xaxis.grid(True, color=GRID); ax.xaxis.set_major_formatter(lambda v, _: f"${v:,.0f}")
ax.set_xlim(0, d.total_max.max() * 1.13); ax.set_ylim(-.5, len(d) - .1)
title(ax, "Simulated yearly savings at six schools the size of Skyline", f"{s['design_kwh']} kWh battery, real 2017 meter data from Washington DC, PSE rates of October 2026"); ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(.42, -.09), ncol=2, fontsize=10)
fig.savefig(R + "savings_by_school.png", dpi=150, bbox_inches="tight", facecolor="white")

# does the AI help
m = s["methods_mean"]; k = ["timer", "setpoint", "naive", "acen", "perfect"]; n = ["Fixed timer", "Fixed limit, no forecast", "“Same as last week” forecast", "ACEN learned forecast", "Perfect knowledge (impossible)"]
fig, ax = plt.subplots(figsize=(9, 3.6)); y = np.arange(5)[::-1]; ax.barh(y, [m[a] for a in k], .55, color=[MUTE, MUTE, MUTE, BLUE, "#e3e6ea"])
for i, a in zip(y, k): ax.text(m[a] + 60, i, f"${m[a]:,.0f}", va="center", fontweight="bold" if a == "acen" else "normal")
ax.set_yticks(y, n); ax.tick_params(length=0); ax.set_xticks([]); ax.spines["bottom"].set_visible(False); ax.set_xlim(0, m["perfect"] * 1.1)
title(ax, "What the prediction is worth", f"Mean yearly peak savings, same battery, {s['schools']['unseen'] + s['schools']['comparable']} schools ACEN was never tuned on")
fig.savefig(R + "does_prediction_help.png", dpi=150, bbox_inches="tight", facecolor="white")

# one real week
e, meta, D = data.load(); start = int(np.argmax(D["index"] >= "2017-01-01")); x = e["Lee"].values; g = acen.run(acen.batt(*S.DESIGN), D, x, "acen", start)["grid"]; ix = D["index"][start:]
w = (ix >= "2017-01-09") & (ix < "2017-01-14"); fig, ax = plt.subplots(figsize=(9, 3.8)); ax.plot(ix[w], x[start:][w], color=MUTE, lw=2); ax.plot(ix[w], g[w], color=BLUE, lw=2)
a, b = x[start:][w].max(), g[w].max(); ax.yaxis.grid(True, color=GRID); ax.set_ylabel("kW"); ax.tick_params(length=0)
i = np.where(w)[0][x[start:][w].argmax()]; ax.annotate(f"Without ACEN: {a:.0f} kW", (ix[i], a), xytext=(-6, 9), textcoords="offset points", color=SOFT); j = np.where(w)[0][g[w].argmax()]
ax.set_ylim(0, a * 1.15); ax.text(ix[w][-1], b * 1.02, f"With ACEN: {b:.0f} kW peak", ha="right", va="bottom", color=INK, fontweight="bold"); ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%a %d %b")); ax.xaxis.set_major_locator(matplotlib.dates.DayLocator())
title(ax, "ACEN flattening a real school’s peak", "School “Lee”, 283,000 sq ft, first full week of January 2017, simulated battery"); fig.savefig(R + "one_week.png", dpi=150, bbox_inches="tight", facecolor="white")
