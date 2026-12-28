"""Searches one meter for savings, stacks them so nothing is counted twice, and ranks them.

    python backtest/opportunities.py intervals.xlsx --meter P123 --schedule 26 \\
        --closed 2025-12-22:2026-01-02 --staffed 2026-06-17:2026-08-26

--closed   nobody in the building (weekends and federal holidays are added for you)
--events   closed days when the building was in use anyway (games, rentals): dates or a text file of them.
           No timer saving is counted on these days.
--staffed  weekdays with no classes but staff at work, such as summer

Every opportunity is applied to the load left over by the ones above it, and the
whole bill is recalculated each time. Evidence levels:
  MODELED   calculated only
  FEASIBLE  the meter shows this equipment already switching off at other times
  VERIFIED  measured in a real test with verify.py. Nothing starts here."""
import argparse
import numpy as np, pandas as pd
import acen, data, meter, savings as S
from schedule_audit import audit

FLEX = (40, 1.)          # kW of heating and cooling eased off, for up to this many hours
BATTERY = 100            # kWh
SHARE = .5               # planning value: half of the ceiling, because some of any finding is usually needed


def motor_nights(s, kvar, hours, r):
    """Reactive power is a fingerprint of running motors. Finds nights when a motor group that normally
    runs was off, and nights when daytime motors stayed on. -> (kW that can stop, nights seen, normal mask, extra kW)"""
    t = s.index; hr = t.hour + t.minute / 60; on, off = (r["on"], r["off"]) if r else (5, 19)
    night = (hr >= off + .5) | (hr < on - .25); lab = (t - pd.Timedelta(hours=on)).normalize()
    deep = (hr < on - 1) if on > 1 else hr < 4; a = pd.DataFrame(dict(kw=s[deep], q=kvar[deep], d=lab[deep])).groupby("d").median()
    ref = a.rolling(29, center=True, min_periods=10).median(); low = a.q < .6 * ref.q
    q0 = ref.q.reindex(lab).values; kw0 = ref.kw.reindex(lab).values; extra = night & (kvar.values > 1.35 * q0)
    drop = float((ref.kw - a.kw)[low].median()) if low.sum() >= 3 else 0.
    normal = night & ~extra & (kvar.values >= .6 * q0)
    return max(drop, 0.), int(low.sum()), normal, np.where(extra, np.clip(s.values - kw0, 0, None), 0.)


def find(s, hours, sched, closed=(), staffed=(), kvar=None, share=SHARE, events=()):
    day = s.index.normalize(); hr = s.index.hour + s.index.minute / 60; month = s.index.month.values
    shut = meter.closed_days(s.index, closed, events); allshut = meter.closed_days(s.index, list(closed) + list(staffed), events); r = audit(s, hours, shut)
    is_shut, is_all = shut.reindex(day).values, allshut.reindex(day).values; busy = meter.in_dates(day, events)
    bill = lambda x: acen.bill(sched, x, month, hours)["total"]; x = s.values.copy(); out = []
    def cut(name, kw, why, level, frac):
        nonlocal x
        kw = np.minimum(np.nan_to_num(kw), x); full = bill(x) - bill(x - kw); y = x - kw * frac; got = bill(x) - bill(y)
        out.append(dict(name=name, evidence=level, ceiling=full, plan=got, kwh=float(kw.sum() * hours * frac), why=why)); x = y
    if r:
        step = r["kwh"].reindex(day).values / (r["off"] - r["on"]); win = (hr >= r["on"]) & (hr < r["off"]); off_h = 24 - (r["off"] - r["on"])
        ev = f"this equipment is off {off_h:.0f} h every night"
        cut("Stop the timer on closed days", step * win * is_shut, ev, "FEASIBLE", share)
        cut("Same timer, staffed days without classes", step * win * (is_all & ~is_shut), ev, "FEASIBLE", share)
        edge = ((hr >= r["on"]) & (hr < r["on"] + 1)) | ((hr >= r["off"] - 1) & (hr < r["off"]))
        cut("School days: start 1 h later, stop 1 h earlier", step * edge * ~is_all * ~busy, ev, "FEASIBLE", share)
    if kvar is not None:
        drop, n, normal, extra = motor_nights(s, kvar, hours, r)
        if n >= 3: cut("Overnight motors that can stop", drop * normal, f"{drop:.0f} kW was off on {n} nights", "FEASIBLE", share)
        cut("Nights when daytime motors stayed on", extra, "above the usual night, with a motor fingerprint", "FEASIBLE", share)
    # peak measures run on what is left, using only past data. They are scored after a learning period, then scaled to a year.
    sub = round(1 / hours); load = pd.Series(x, s.index); ix = s.index[::sub]; D = data.calendar(ix)
    D["school"] = (~allshut.reindex(ix.normalize()).values).astype(np.uint8); D["temp"] = D["temp_fc"] = np.full(len(ix), 15.)
    st = 24 * 34; st += int(np.argmax((ix[st:].day == 1) & (ix[st:].hour == 0))); m = np.repeat(D["month"][st:], sub); yr = 8760 / (len(ix) - st)
    b2 = lambda v: acen.bill(sched, v, m, hours)["total"]
    def shave(v, b, stand):
        q = acen.run(b, D, v.resample("h").max().values, "acen", st, fine=v.values); g = v.values.copy(); g[st * sub:] = q["grid"] + stand
        d = pd.Series(q["batt"] < -1).groupby(np.arange(len(q["batt"])) // (24 * sub)).any().sum(); return pd.Series(g, v.index), int(d)
    for name, b, stand, why in (("Ease HVAC at the peak", acen.Batt(FLEX[0] * FLEX[1], FLEX[0], .9, .95, 0, 1), 0., "{} days a year"),
                                (f"{BATTERY} kWh battery", acen.batt(BATTERY, BATTERY / 2), .1, "after everything above")):
        y, d = shave(load, b, stand); v = (b2(load.values[st * sub:]) - b2(y.values[st * sub:])) * yr
        out.append(dict(name=name, evidence="MODELED", ceiling=v, plan=v, kwh=float((load - y)[st * sub:].sum() * hours * yr), why=why.format(round(d * yr)))); load = y
    return pd.DataFrame(out), dict(bill=bill(s.values), kwh=float(s.sum() * hours), audit=r)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("file"); a.add_argument("--meter"); a.add_argument("--schedule", choices=["25", "26"], required=True); a.add_argument("--time"); a.add_argument("--use"); a.add_argument("--unit", choices=["kwh", "kw"], default="kwh")
    a.add_argument("--closed", nargs="*", default=[]); a.add_argument("--events", nargs="*", default=[]); a.add_argument("--staffed", nargs="*", default=[]); a.add_argument("--share", type=float, default=SHARE, help="part of each ceiling to plan on"); a.add_argument("--csv")
    o = a.parse_args(); s, h, _ = meter.read(o.file, o.meter, o.time, o.use, o.unit)
    if len(s) * h / 24 < 330: raise SystemExit("Needs about a year of data.")
    kv = meter.read(o.file, o.meter, channel="KVAR")[0].reindex(s.index).interpolate() if o.file.lower().endswith("x") else None
    t, i = find(s, h, o.schedule, o.closed, o.staffed, kv, o.share, o.events); print(f"Bill today ${i['bill']:,.0f}, {i['kwh']:,.0f} kWh\n")
    t["pay_up_to"] = 5 * t.plan                             # most you could spend and still be paid back in 5 years
    print(t.assign(**{c: t[c].map("{:,.0f}".format) for c in ("ceiling", "plan", "kwh", "pay_up_to")}).to_string(index=False))
    print(f"\nPlanning total ${t.plan.sum():,.0f} a year ({t.plan.sum()/i['bill']:.1%} of the bill), {t.kwh.sum():,.0f} kWh. Verified so far: $0 until verify.py has measured a real test.")
    print("Each ceiling is measured after the rows above it have been applied at their planning value.")
    if not o.events: print("No --events given, so every weekend and holiday was treated as empty. Get the building's event calendar before quoting this.")
    if o.csv: t.to_csv(o.csv, index=False)
