# ACEN: AI Community Energy Network

ACEN is a small, low-power controller that predicts how much electricity a school is about to use, then runs a battery so the school's monthly peak stays low. It keeps an energy ledger that counts its own power use, so its benefit can be measured instead of claimed.

Built for Skyline High School (Sammamish, WA) by Samuel Adeniyi for Samsung Solve for Tomorrow.

![Simulated yearly savings](results/savings_by_school.png)

## Can it save a school more than $5,000 a year?

**In simulation, yes, with a building-sized battery. The classroom pilot cannot.** Both halves of that matter.

| | Classroom pilot | Building version |
|---|---|---|
| Battery | 0.09 kWh, 12 V | 200 kWh / 100 kW, installed by licensed professionals |
| Purpose | Prove the forecast, the control and the ledger on real hardware | Save money |
| Yearly saving | A few dollars at the very most | **$10,192** median, $6,334 lowest, of six Skyline-sized schools |
| Status | Firmware compiles for the ESP32-S3. Not yet built. | Simulated on real meter data. Not yet built. |

Those building figures assume PSE pays its published *maximum* for demand response. Here is the same battery with less generous assumptions:

| Demand response pays | Median saving | Lowest school | Schools above $5,000 |
|---|---|---|---|
| Full published maximum, $130/kW-year | $10,192 | $6,334 | 6 of 6 |
| Half of it | $7,156 | $3,309 | 5 of 6 |
| Nothing (lower peaks only) | $4,358 | $1,428 | 2 of 6 |

The battery itself might cost about $56,000 to $116,000 ([$280 to $580 per kWh](https://mgrid.org/?p=4939), trade press, before any grant or tax credit). At the median that is **5.5 to 11.4 years to pay back** at the full rate and **7.8 to 16.2 years** at half. Get real quotes before anyone relies on this.

## Where the money comes from

Skyline is served by Puget Sound Energy (PSE). PSE's large-school rates charge the **same price per kWh at every hour**, so "charge when power is cheap" saves nothing here. ACEN goes after what PSE does charge for:

1. **Lower monthly peaks.** Schedule 26 bills the highest demand of each month at $17.47 per kW from October to March and $10.26 from April to September. One bad hour sets the whole month.
2. **Demand response.** [PSE Flex C&I](https://www.pse.com/en/business-incentives/energy-management-programs/flex-c-i) pays schools up to $130 per kW a year to cut use during short grid events. ACEN reserves battery for the event and still protects the monthly peak.
3. **Forgotten schedules (needs no battery).** `schedule_audit.py` finds equipment that switches on and off by timer while the building is closed. Check this first: it can be worth more than the battery, and fixing it is a settings change.
4. **After-hours waste (needs no battery).** ACEN flags nights and days off that run 15% above both its forecast and the usual level. In the six schools these alerts were worth $1,610 to $5,900 a year *if someone acted on every one*. That is not included in any total above.

Rates: [PSE Electric Summary, 1 October 2026](https://www.pse.com/-/media/Project/PSE/Portal/Rate-documents/summ_elec_prices_2026_10_01.pdf).

## Does it save energy, or only money?

**The battery alone saves money but uses more energy**, about 2,900 kWh a year more, lost as heat and standby power. The after-hours alerts are what can make ACEN net positive: they flagged a median of 19,100 kWh a year, and acting on about a quarter of that covers the battery's losses at all six schools. The ledger counts both sides.

## Does the prediction actually help?

![What the prediction is worth](results/does_prediction_help.png)

Yes, moderately. On 38 schools it was never tuned on, ACEN saved 21% more than the same battery with a fixed limit, and 6% more than simply assuming "same as last week". It reaches 56% of what perfect knowledge of the future would. Its day-ahead forecast is off by 11.9% on average, against 18.2% for last week's value.

![One week](results/one_week.png)

## How it works

```
meter + sensors -> forecast the next 36 h -> lowest level the battery can hold -> battery / outlets -> ledger
                   24 small regressions,     exact search, checked against an
                   re-trained every hour     independent optimizer in the tests
```

The controller in `core/` is under 250 lines of plain C. The same file is compiled into the board and into the backtest, so the tested code is the code that runs. It uses about 28 kB of memory for its model and needs no cloud.

| Folder | What is in it |
|---|---|
| `core/` | Forecaster, peak controller, ledger |
| `firmware/` | Classroom node for the ESP32-S3 |
| `hardware/` | [Build guide and wiring](hardware/BUILD.md), [parts list](hardware/parts.csv), print files |
| `backtest/` | Replays real school meters through the core |
| `data/` | Hourly meters of 72 Washington DC schools, 2016 and 2017 |
| `results/` | Every number and chart on this page |
| `tests/` | Ten checks, including that the controller never sees future data |

## Run it

```
pip install -r requirements.txt        # also needs a C compiler (gcc or clang)
python tests/test_acen.py
python backtest/run_backtest.py        # reproduces every number above
python backtest/charts.py
```

**With your own school's meter.** Both tools read PSE's interval workbook or a CSV, at 15, 30 or 60 minutes:

```
python backtest/schedule_audit.py intervals.xlsx --meter P123 --closed 2025-12-22:2026-01-02
python backtest/my_school.py intervals.xlsx --meter P123 --schedule 26 --kwh 100
```

The second needs at least 90 days. Ask district Facilities for 12 months of interval data and the rate schedule of each meter. Get permission before you publish a school's data.

## What is not proven yet

- **No Skyline data is used on this page.** The six schools are 235,000 to 325,000 sq ft (Skyline is [about 263,300](https://activeprojects.issaquahwa.gov/AAS20-00012/AAS20-00012_2R_Project-Narrative_2021-02-24.pdf)), but they are in Washington DC, with hotter summers and different buildings, and the data is from 2017.
- **This data is hourly.** Utilities usually bill demand over shorter intervals, so real peaks are sharper than these. `my_school.py` handles 15-minute data.
- **Skyline's rate schedule is assumed** from its size.
- **Demand response is modeled, not contracted.** PSE's page does not say whether batteries qualify, so ask FlexCI@pse.com. It also does not publish how many events it calls. This assumes 10 three-hour events each winter and summer, on the most extreme school days.
- **Assumed:** 88% round-trip battery efficiency, 0.2 kW of constant standby use, a weather forecast about 1.5 °C off, and federal holidays in place of the district calendar.
- **Solar is left out of the savings.** Panels would cut the bill with or without ACEN, so counting them would flatter it.

## Safety

The classroom node is 12 V only and never connects to building wiring. A battery on the school's electrical system needs the district, a licensed electrician, permits, the fire code and PSE's approval. It is not a student installation. See [BUILD.md](hardware/BUILD.md).

## Data credit

Miller, C. et al. (2020), "The Building Data Genome Project 2", *Scientific Data* 7, 368, [doi:10.1038/s41597-020-00712-x](https://doi.org/10.1038/s41597-020-00712-x). `data/make_subset.py` shows exactly how the subset was made.
