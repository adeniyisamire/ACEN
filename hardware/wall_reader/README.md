# ACEN wall reader

![Wall reader](model.png)

A small house-shaped unit that hangs on a classroom wall and records two things: whether the **lights** are on, and whether the **air vent** is heating or cooling. It shows them on its screen and saves a reading every minute.

**It does not measure electricity.** Nothing stuck to a wall can. The building's kW come from the utility's meter data. This reader helps explain that data: if the meter jumps at 5 am, does the vent start blowing at 5 am too?

No camera, no microphone, no Wi-Fi. It never connects to building wiring.

**Nobody has built one yet.** The firmware compiles for the ESP32-S3 but has not run on a board. The fits have been checked on the model only. Have someone qualified check it before use.

## Parts

| Part | Notes |
|---|---|
| ESP32-S3 development board | Buy one **without a microphone**, or the words on the front are not true |
| 2.9 inch e-paper module, SSD1680, 296 x 128 | Measure it before printing |
| SHT40, BH1750 and DS3231 boards | Room air, light, clock |
| 10k NTC temperature probe (B3950) on about 3 m of wire, and a 10k resistor | Goes on the air vent |
| 5 V USB adapter (UL listed) and cable, cord clips | |
| 2 M3 heat-set inserts, 2 M3 x 12 and 4 M3 x 6 screws | |
| Removable adhesive strips, foam tape, small cable ties | Strips rated for well over the reader's weight |
| About 150 g of PETG | Two plates in `print/`, no supports expected |

## Wiring (3.3 V only)

| Part | ESP32-S3 pins |
|---|---|
| SHT40, BH1750, DS3231 | SDA 8, SCL 9 |
| Screen | DIN 11, CLK 12, CS 10, DC 14, RST 15, BUSY 16 |
| Probe | One wire to ground, the other to pin 1. 10k resistor from pin 1 to 3.3 V |

## Hang it

1. Get permission from the teacher and Facilities for the spot and for adhesive strips. If strips are not allowed, Facilities can use the two screw holes.
2. Choose a dry wall near an outlet and a vent. Never cover a thermostat, alarm, exit sign or electrical panel.
3. Stick the back plate up. Tilt the bottom of the reader toward you, hook its peak over the plate, swing it in, and turn in the two screws from below.
4. Clip the probe to a vent blade, with a cable tie as a second hold. If the vent is high, an adult or Facilities does this from a proper ladder.
5. Clip the cables flat to the wall. Check the strips after a day, then monthly.

## Software

Open `firmware/acen_wall_reader/acen_wall_reader.ino` in the Arduino IDE with the *esp32* boards and the *GxEPD2* library, choose *ESP32S3 Dev Module* and upload. Put your school's hours and days off in `config.h`. In the serial monitor (115200): `time 2027-01-04 09:30` sets the clock, `status` shows readings, `dump` prints the log.

Compare it with the meter:

```
python backtest/reader_match.py reader.csv intervals.xlsx --meter P123
```

## What it can miss

- A fan blowing room-temperature air looks "off", because the reader sees only air at least 3 °C warmer or cooler than the room.
- Sunlight can look like room lights. Trust the light reading most after dark.
- One classroom is not the whole building. Matching times are evidence, not proof. Facilities can confirm.
