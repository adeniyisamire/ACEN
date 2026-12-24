"""Python wrapper around the C core, plus the Puget Sound Energy bill."""
import ctypes as C, os, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "libacen.so")
SRC = [os.path.join(HERE, "sim.c"), os.path.join(HERE, "..", "core", "acen_core.c")]
if not os.path.exists(LIB) or os.path.getmtime(LIB) < max(map(os.path.getmtime, SRC)):
    subprocess.check_call(["cc", "-O3", "-std=c99", "-shared", "-fPIC", "-Wall", "-o", LIB, *SRC, "-lm"])
L = C.CDLL(LIB)
f = C.c_float
MODES = dict(none=0, timer=1, setpoint=2, acen=3, naive=4, perfect=5)


class Batt(C.Structure):
    _fields_ = [(k, f) for k in "kwh kw eta_c eta_d soc_min soc_max".split()]


def batt(kwh, kw):
    """Lithium iron phosphate: ~88% round trip, 5% to 95% of rating used."""
    return Batt(kwh, kw, .94, .94, .05, .95)


# Puget Sound Energy, totals including riders, from "Electric Summary" S-9 and S-10, 1 Oct 2026.
# Demand is billed on the highest demand of the month. Winter = Oct-Mar. No time-of-use price.
SOURCE = "https://www.pse.com/-/media/Project/PSE/Portal/Rate-documents/summ_elec_prices_2026_10_01.pdf"
RATES = {
    "25": dict(basic=91.18, d_win=16.69, d_sum=11.00, d_first50=-.41,
               e1_win=.175161, e1_sum=.166215, e2=.149144, tier=20000),
    "26": dict(basic=436.32, d_win=17.47, d_sum=10.26, d_first50=None,
               e1_win=.121947, e1_sum=.121947, e2=.121947, tier=0),
}


def schedule_for(peak_kw):
    return "26" if peak_kw > 350 else "25"


def winter(month):
    return month >= 10 or month <= 3


def bill(sched, grid, month, hours=1.):
    """Bill -> dict(energy, demand, basic, total). grid: kW per reading; month: 1..12 per reading; hours: length of a reading."""
    r = RATES[sched]; e = d = 0.
    for m in np.unique(month):
        g = np.maximum(grid[month == m], 0); k = g.sum() * hours; pk = g.max(); w = winter(m)
        t1 = min(k, r["tier"]) if r["tier"] else k
        e += t1 * (r["e1_win"] if w else r["e1_sum"]) + (k - t1) * r["e2"]
        rate = r["d_win"] if w else r["d_sum"]
        d += pk * rate if r["d_first50"] is None else min(pk, 50) * r["d_first50"] + max(pk - 50, 0) * rate
    b = r["basic"] * len(np.unique(month))
    return dict(energy=e, demand=d, basic=b, total=e + d + b)


def _p(a, t):
    return None if a is None else np.ascontiguousarray(a, t).ctypes.data_as(C.c_void_p)


def run(b, D, load, mode, start, fine=None, solar=None, solar_fc=None, promise=None,
        floor_factor=.6, margin=.75, forget=.99):
    n = len(load); sub = len(fine) // n if fine is not None else 1; z = np.zeros(n, np.float32)
    g, p, f1 = np.zeros((n - start) * sub, np.float32), np.zeros((n - start) * sub, np.float32), np.zeros(n - start, np.float32)
    e = (C.c_double * 4)()
    keep = [np.ascontiguousarray(a, np.float32) for a in
            (load, z if solar is None else solar, z if solar_fc is None else solar_fc, D["temp"], D["temp_fc"])]
    pr = None if promise is None else np.ascontiguousarray(promise, np.float32)
    fi = None if fine is None else np.ascontiguousarray(fine, np.float32)
    hr, mi, sd = np.ascontiguousarray(D["hour"], np.uint8), np.ascontiguousarray(D["bill"], np.int32), np.ascontiguousarray(D["school"], np.uint8)
    v = lambda a: None if a is None else a.ctypes.data_as(C.c_void_p)
    L.run(C.byref(b), *map(v, keep), v(hr), v(mi), v(sd), v(pr), n, start, MODES[mode],
          f(floor_factor), f(margin), f(forget), v(fi), sub, v(g), v(p), v(f1), e)
    return dict(grid=g, batt=p, fc24=f1, err=np.array(e))
