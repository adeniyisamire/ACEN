"""python -m pytest tests   (or: python tests/test_acen.py)"""
import ctypes as C, os, sys
import numpy as np
from scipy.optimize import linprog
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backtest"))
import acen, data, savings

f = C.c_float
fp = lambda a: np.ascontiguousarray(a, np.float32).ctypes.data_as(C.c_void_p)
acen.L.acen_hold_level.restype = f
acen.L.acen_pick_outlets.restype = C.c_uint
E, META, D = data.load()
START = int(np.argmax(D["index"] >= "2017-01-01"))
NAME = "Lee"; X = E[NAME].values


def lp_level(b, net, soc):
    """Independent check: lowest possible grid peak as a linear program."""
    n = len(net); c = np.zeros(3*n + 1); c[-1] = 1          # charge, discharge, soc, level
    I = np.eye(n); low = np.tril(np.ones((n, n)), -1) - np.tril(np.ones((n, n)), -2)
    Aeq = np.hstack([-b.eta_c*I, I/b.eta_d, I - low, np.zeros((n, 1))]); beq = np.zeros(n); beq[0] = soc
    Aub = np.hstack([I, -I, np.zeros((n, n)), -np.ones((n, 1))])
    r = linprog(c, A_ub=Aub, b_ub=-net, A_eq=Aeq, b_eq=beq, bounds=[(0, b.kw)]*n + [(0, b.kw)]*n + [(b.soc_min*b.kwh, b.soc_max*b.kwh)]*n + [(0, None)])
    return r.fun


def test_hold_level_is_optimal():
    r = np.random.default_rng(1)
    for _ in range(40):
        net = r.uniform(50, 400, 24); b = acen.batt(r.uniform(50, 600), r.uniform(20, 200)); soc = r.uniform(.05, .95) * b.kwh
        got = acen.L.acen_hold_level(C.byref(b), fp(net), None, 24, f(soc))
        assert abs(got - lp_level(b, net, soc)) < .3


def test_never_sees_the_future():
    cut = START + 24*40 + 11; Y = X.copy(); Y[cut:] = np.random.default_rng(0).uniform(10, 900, len(Y) - cut)
    a, b = (acen.run(acen.batt(200, 100), D, v, "acen", START)["grid"][:cut - START] for v in (X, Y))
    assert np.array_equal(a, b)


def test_battery_limits_and_no_export():
    for mode in ("timer", "setpoint", "naive", "acen", "perfect"):
        b = acen.batt(200, 60); r = acen.run(b, D, X, mode, START); p = r["batt"].astype(float)
        soc = 100 + np.cumsum(np.where(p > 0, p*b.eta_c, p/b.eta_d))
        assert np.abs(p).max() <= 60.01 and soc.min() >= .05*200 - .1 and soc.max() <= .95*200 + .1, mode
        assert r["grid"].min() >= 0, mode


def test_recharging_never_sets_the_monthly_peak():
    """Regression: an early version refilled the battery mid-peak and made the bill worse."""
    mo = D["month"][START:]
    for c in ("Theo", "Lee", "Nona"):
        r = acen.run(acen.batt(200, 100), D, E[c].values, "acen", START); raw = E[c].values[START:]
        for m in range(1, 13):
            i = mo == m; assert r["grid"][i].max() <= raw[i].max() + .1, (c, m)


def test_bill_by_hand():
    g = np.full(1000, 100.)                                  # 100,000 kWh at a steady 100 kW
    w, s = acen.bill("26", g, np.full(1000, 1)), acen.bill("25", g, np.full(1000, 7))
    assert abs(w["total"] - (12194.70 + 1747.00 + 436.32)) < .01
    assert abs(s["total"] - (20000*.166215 + 80000*.149144 + 50*11.00 - 50*.41 + 91.18)) < .01


def test_event_delivers_what_was_promised():
    q = savings.battery(X, D, START, 200, 100, dr=True)
    assert q["event_kw"] > .95 * savings.commitment(200, 100)


def test_pick_outlets():
    w = fp([5, 9, 14]); pick = lambda level, cap=40: acen.L.acen_pick_outlets(w, 3, f(1), f(level), f(cap))
    # total is 29 W: to get under 12 W, 5+14 = 19 W is enough, so it must not take 9+14 = 23 W
    assert pick(30) == 0 and pick(25) == 0b001 and pick(20) == 0b010 and pick(12) == 0b101 and pick(0) == 0b111
    assert pick(0, 20) == 0b101


def test_ledger_balances():
    class Ledger(C.Structure): _fields_ = [(k, C.c_double) for k in "load solar grid charged discharged self_use hours".split()]
    acen.L.acen_ledger_net.restype = C.c_double; l = Ledger(); r = np.random.default_rng(3); soc = s0 = 50.; b = acen.batt(100, 20)
    for _ in range(5000):
        p = r.uniform(-20, 20); p = min(p, (95 - soc)/.94) if p > 0 else max(p, -(soc - 5)*.94)
        acen.L.acen_ledger_add(C.byref(l), f(30), f(8), f(p), f(.5), f(1)); soc += p*.94 if p > 0 else p/.94
    net = acen.L.acen_ledger_net(C.byref(l), C.c_double(soc - s0))
    assert abs((l.load - l.grid) + (soc - s0) - net) < .5     # grid energy avoided, plus what is still stored
    assert l.charged - l.discharged - (soc - s0) > 0          # a battery always loses some


def test_audit_finds_a_hidden_schedule():
    import meter, pandas as pd, schedule_audit
    ix = pd.date_range("2026-01-01", periods=96*120, freq="15min"); r = np.random.default_rng(5); h = ix.hour + ix.minute/60
    load = 200 + 40*np.sin((h - 8)/24*2*np.pi) + r.normal(0, 6, len(ix)); shut = meter.closed_days(ix)
    assert schedule_audit.audit(pd.Series(load, ix), .25, shut) is None
    a = schedule_audit.audit(pd.Series(load + 80.*((h >= 5) & (h < 19)), ix), .25, shut)
    assert a["on"] == 5 and a["off"] == 19 and 65 < a["kw"] < 90


def test_15_minute_run_agrees_with_hourly():
    b = acen.batt(200, 100); a = acen.run(b, D, X, "acen", START)["grid"]
    assert np.array_equal(a, acen.run(b, D, X, "acen", START, fine=X)["grid"])
    q = acen.run(b, D, X, "acen", START, fine=np.repeat(X, 4))["grid"]; mo = D["month"][START:]     # a battery can now run out mid-hour
    u, v = acen.bill("26", a, mo)["total"], acen.bill("26", q, np.repeat(mo, 4), .25)["total"]
    assert abs(u - v) < .005 * u


def _pretend_school():
    import pandas as pd
    ix = pd.date_range("2025-10-01", periods=96*365, freq="15min"); r = np.random.default_rng(8); h = ix.hour + ix.minute/60
    import meter
    shut = meter.closed_days(ix); is_shut = shut.reindex(ix.normalize()).values
    x = 150 + 80.*((h >= 5) & (h < 19)) + 120*np.exp(-((h - 11)/3.)**2)*~is_shut*np.repeat(r.uniform(.8, 1.25, 365), 96) + r.normal(0, 5, len(ix))
    return pd.Series(x, ix), shut


def test_stacked_savings_never_double_count():
    import opportunities as O
    s, _ = _pretend_school(); t, i = O.find(s, .25, "26", share=1.); t = t.set_index("name")
    timers = t[t.evidence == "FEASIBLE"]
    assert abs(timers.loc["Stop the timer on closed days"].kwh / (80*14*i["audit"]["closed_days"]) - 1) < .08
    assert timers.kwh.sum() <= 80*14*365*1.02 and t.plan.sum() < i["bill"]
    assert not (t.evidence == "VERIFIED").any()


def test_verifier_finds_real_savings_and_ignores_noise():
    import pandas as pd, verify
    s, shut = _pretend_school(); test = pd.date_range("2026-03-07", "2026-03-08"); h = s.index.hour
    assert not verify.check(s, .25, test, (5, 19), shut)["verified"]
    cut = s - 80.*((h >= 5) & (h < 19) & s.index.normalize().isin(test)); r = verify.check(cut, .25, test, (5, 19), shut)
    assert r["verified"] and abs(r["kwh"] - 80*14*2) < r["margin"] + 1


def test_event_days_are_never_counted_as_savings():
    import meter, opportunities as O, pandas as pd, tempfile
    s, shut = _pretend_school(); sat = [str(d.date()) for d in shut.index if d.dayofweek == 5][:20]
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as g: g.write("# games\n" + "\n".join(sat[:-1]) + f"\n{sat[-1]}  # last one\n")
    assert meter.date_args([g.name]) == sat; os.remove(g.name)
    k = meter.day_kinds(s.index, events=sat); assert (k == 2).sum() == 20 and (k == 1).sum() == shut.sum() - 20 and (k[k == 2].index.dayofweek == 5).all()
    kwh = lambda ev: O.find(s, .25, "26", share=1., events=ev)[0].set_index("name").kwh; a, b = kwh(()), kwh(sat); n = "Stop the timer on closed days"
    assert abs((a[n] - b[n]) / (80*14*20) - 1) < .08                                   # exactly the event days are gone
    n = "School days: start 1 h later, stop 1 h earlier"; assert abs(a[n] - b[n]) < .02 * a[n]      # and they did not become school days


def test_overnight_separates_cold_protection_from_constant_load():
    import overnight, pandas as pd, tempfile
    ix = pd.date_range("2025-10-01", periods=96*365, freq="15min"); r = np.random.default_rng(4)
    f = pd.Series(52 + 18*np.sin((ix.dayofyear - 110)/365*2*np.pi) + np.repeat(r.normal(0, 5, 365), 96), ix); noise = r.normal(0, 4, len(ix))
    flat = overnight.split(pd.Series(100 + noise, ix), f)[1]; frost = overnight.split(pd.Series(60 + 40.*(f < 40) + noise, ix), f)[1]
    assert flat["always"] > .97 and flat["follows_cold"] < 2
    assert abs(frost["follows_cold"] - 40) < 2 and abs(frost["always"] - .6) < .03
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as g: g.write("latitude,longitude\n47.6,-122.0\n\ntime,temperature_2m (C)\n2026-01-01T00:00,0\n2026-01-01T01:00,10\n2026-01-01T02:00,\n")
    w = overnight.weather(g.name, "C"); os.remove(g.name); assert list(w) == [32, 50]


def test_reader_match_sees_the_timer():
    import pandas as pd, reader_match
    s, _ = _pretend_school(); s = s["2026-02-02":"2026-02-15"]; m = pd.date_range(s.index[0], s.index[-1], freq="min")
    t = reader_match.match(pd.Series(((m.hour >= 5) & (m.hour < 19)).astype(int), m), s, .25); up, dn = t[t.air == "starts"].meter_kw, t[t.air == "stops"].meter_kw
    assert len(t) >= 26 and (up > 0).all() and (dn < 0).all() and 65 < up.median() < 95


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"): v(); print("ok  ", k)
