# Build the classroom node

![Model](model.png)

**Nobody has built this yet.** Have a teacher or engineer who knows electronics check the wiring before it is powered. Prices in `parts.csv` are estimates that add up to about $260.

## Rules

- 12 V only. Never connect it to a wall circuit, a breaker panel or anything fixed to the building. The two wall adapters stay sealed and UL listed.
- Use a LiFePO4 battery with a built-in protection board, and a charger made for LiFePO4. Any other pairing can start a fire.
- Fuse the battery within 10 cm of its positive terminal. Connect it last and disconnect it first.
- An adult is present whenever it charges. Do not leave it charging overnight.
- Stop using the battery if it is swollen, hot, dented or smells.
- Print the base in PETG, not PLA. Keep the vents clear.

## Wiring

All negatives join at one point. `INA` is an INA226: current enters at VIN+ and leaves at VIN-.

| From | Through | To |
|---|---|---|
| 12 V adapter + | 5 A fuse | "grid" rail |
| Battery + | 7.5 A fuse, main switch, INA `0x45` (VIN- on the battery side) | "battery" rail |
| Solar panel | charge controller, INA `0x42` | battery rail |
| 14.6 V charger + | relay 4 (COM and **NO**) | battery rail |
| grid rail | relays 1, 2, 3 (**NC**) | |
| battery rail | relays 1, 2, 3 (**NO**) | |
| relays 1, 2, 3 (COM) | INA `0x40`, `0x41`, `0x44`, then a 2 A fuse each | HOMES, LIBRARY, SCHOOL outlets |
| grid rail | INA `0x43` | 5 V converter, then ESP32 and relay board |

With no power or a crashed board, every relay rests on NC: outlets run from the adapter and the charger is off.

| ESP32-S3 pin | Goes to |
|---|---|
| 8, 9 | SDA, SCL of all six INA226 boards and the DS3231 (3.3 V) |
| 4, 5, 6, 7 | Relay inputs 1 to 4. Relay VCC to 3.3 V, JD-VCC to 5 V, jumper removed |
| 1 | Middle of 3.3 V, 10k resistor, NTC, ground |
| 11, 12, 10, 14, 15, 16 | Display DIN, CLK, CS, DC, RST, BUSY |

Addresses are set with solder pads A1/A0: `0x40` GND/GND, `0x41` GND/VS, `0x42` GND/SDA, `0x43` GND/SCL, `0x44` VS/GND, `0x45` VS/VS.

## Load the software

**PlatformIO:** `cd firmware`, then `pio run -t upload`.

**Arduino IDE:** install the *esp32* boards and the *GxEPD2* library, zip `core/` and add it with *Sketch > Include Library > Add .ZIP Library*, open `firmware/acen_node/acen_node.ino`, choose *ESP32S3 Dev Module* and upload.

## First power-up

1. **Battery disconnected.** Power the adapter only. Open the serial monitor at 115200. It should say `STOPPED: sensor`, `set clock` or `no battery`, and no relay should click.
2. Send `time 2027-01-04 09:30` with the real time.
3. Check polarity with a multimeter, then connect the battery through its fuse. `status` should read about 13 V.
4. Plug a known load into each outlet and compare `status` with a USB or DC power meter. Write the difference down: that is your measurement error.
5. Pull one sensor wire. The display must show `STOPPED: sensor` and the outlets must stay on. Do not go on until this works.
6. Leave it for 9 days. It only watches and learns. Then it starts holding a level, using last week's pattern until each hour has 14 days of its own.

## The experiment

Run two weeks with ACEN controlling and two weeks with it only watching, with the same things plugged in. `dump` prints the ledger as CSV. Compare `month_peak_w` and `net_wh`. A negative `net_wh` means ACEN used more energy than it saved. On cloudy days expect that, and report it.

`event 16 19 10` rehearses a utility event: give 10 W from 4 to 7 pm.

Limits: ACEN is powered by the adapter, so it cannot carry the outlets through a power cut. It has no outdoor temperature sensor, so the pilot forecast does not use weather.

## Printing

`print/` has eight plates for a 256 mm bed: six in PETG and two in PLA. The fits have not been test printed, so print one post and one saddle first. The panel tilts from 10 to 50 degrees. More than that would touch the clock tower.
