# Power Mac G5 (PowerMac7,2, dual 1.8 GHz): clock findings

Findings from the Open Firmware sessions on 2026-12-30, gathered with the screen-verified telnet console in `tools/` (see `tools/README.md`).

Markers: *verified* (read or measured on this machine, or in a cited document), *reported* (someone else's result), *inference* (our reasoning, untested).

Raw evidence: `tools/logs/ofw-<time>.log` (every byte) and `ofw-<time>.screen.txt` (readable transcript). Both are git-ignored.

---

## 1. Summary

| Question | Answer |
|---|---|
| Does PowerPC74's 1.6 GHz method apply? | Yes, same mechanism and same table row, but **different addresses**: this Boot ROM (5.1.5f0) has a different layout (§4) |
| Clock-chip divider today | **÷3** (byte 4 bit 6 = 1), *verified* by reading the chip |
| Can ÷2 be switched while running? | **No.** The G5 froze immediately when the divider switched at 1.198 → 1.797 GHz (§7). The datasheet says to change it only "before system operation" |
| Lowest safe speed while running | Between 0.908 GHz (froze) and 1.198 GHz (stable) |
| Realistic overclock path | ÷3 with Apple's `slew-high` and a custom table entry. 1.9 GHz (VCO 712 MHz): stable in Open Firmware, Mac OS X and a 10-minute dual-CPU load test (§9, §14). **Ladder: exact up to 2.048 GHz in Open Firmware, saturates at ~2.06 GHz (§17). Mac OS X boots at 2.006 GHz and passed the same 10-minute dual-CPU load test** with 0 errors, CPU A max 63.3 °C (§18; all *verified*) |
| How could ÷2 be reached? | Only while no CPU runs, and **the Boot ROM never does it**: its start-up code has an I²C driver but only reads on the clock chip's bus, and no Forth code or sleep/wake function clears the divider bit (§15, §25). No pin can strap it. Full sleep cuts the main supply and a frozen G5 can only be powered off, so ÷2 most likely needs hardware. A dual 2.0 GHz probably has a clock chip that powers up at ÷2 (*inference*, §25.5) |
| Which speed is stable? | **2.0 GHz** (2.006 GHz): all stress tests and about 12 hours of a real program, 0 of 20 038 results wrong. **2.05 GHz is not:** it passes the stress tests, but 5 of 554 results of the same program had a flipped bit (§24.7, fans held at 1 500 rpm) |
| Recovery from a freeze | Hold the power button ~10 s. A full off/on restores the chip's defaults (*verified*, §5.4) |

---

## 2. Machine

All *verified* (`.properties`, `ioreg`, `system_profiler`):

| Item | Value |
|---|---|
| Model | PowerMac7,2, dual 1.8 GHz (November 2003), A1047 |
| CPUs | 2 × PowerPC 970, `cpu-version` `00390202` (rev 2.2) |
| Boot ROM | 5.1.5f0; `openprom` model "OpenFirmware 4" |
| `clock-frequency` (`/cpus/@0`, `/cpus/@1`) | `6b49d200` = 1 800 000 000 |
| `bus-frequency`, `config-bus-frequency` | `35a4e900` = 900 000 000 |
| `timebase-frequency` | `01fca055` = 33 333 333; independent of the CPU clock (timing results in §6) |
| CPU 1 in Open Firmware | `state stopped`; only CPU 0 runs |
| Voltage control | `i2c-cpu-voltage@30` and `@32`, one per CPU; `set-voltage` always switches both (§3) |
| Internal modem | Fitted (`/dev/cu.modem`); the ESCC serial port is used by it |
| Memory | 1.5 GB: J11/J12 2 × 256 MB, J13/J14 2 × 512 MB, PC3200U-30330; J41–J44 empty. `hw.optional.64bitops` 1 |
| Memory rules (Developer Note, *verified*) | 8 slots, max 8 GB (8 × 1 GB); unbuffered, non-ECC PC3200, 2.5 V, ≤ 2 inch high; pairs of the same size, filled from J11/J12 upward. Devices of 64–512 Mbit only, so a 1 GB DIMM must be 16 chips of 512 Mbit (two banks); 1 GB DIMMs made of 1 Gbit chips are outside the spec |
| PRAM battery | Probably weak or dead (log dates "Jan 1"); replacement on order. It doesn't affect the clock-chip results (§5.4) |

---

## 3. Console access to Open Firmware

- **Telnet** (*verified*): type `" enet:telnet,<G5-IP>" io` at the `ok` prompt.
  - The quote–space is Forth string syntax. `enet` is the alias for `/ht/pci@6/ethernet`.
  - The monitor freezes and later goes black; the keyboard no longer reaches Open Firmware.
  - **One telnet connection per `io`**: after a client disconnects, the G5 no longer answers until it is restarted and `io` is typed again. That's why `tools/ofw_console.py hold` keeps the connection open.
- German keyboard: Open Firmware most likely uses US key positions (`"` = Shift+Ä, `:` = Shift+Ö) (*reported* / *inference*).
- Line editor (*verified*): it redraws its input line with `CR`, `ESC[nC` and `ESC[K`. The client renders this and presses Enter only when the line reads exactly `0 > <text>`.
- **`ok` comes even after errors** (*verified*): `ofwc-no-such-word, unknown word` on a row of its own, then ` ok`. A clean line keeps its output on the input row (`0 > 1 2 + . 3  ok`).
- Compile prompt: `0 ] ` (*verified*).
- `(see)` on a non-word address prints "I don't know what kind of word this is!!" (harmless).
- Serial alternative: aliases `scca`/`sccb` → `/ht/pci@3/mac-io/escc/ch-a|b` exist, but the lines go to the internal modem slot; no documented pinout. Not pursued.

---

## 4. Firmware: clock table and the words that use it

Package `/u3@0,f8000000/i2c@f8001000/i2c-hwclock@d2` (`compatible cy28508`, `hwctrl-location "CPU CLOCK"`).

### 4.1 Addresses in this ROM (*verified*, memory dumps and `see`)

| Item | Address | Contents |
|---|---|---|
| `mn-table` (name at `ff95d498`) | data **`ff95d4b0`**, 16-byte rows | see 4.2 |
| `n-m-adr` (name at `ff95d718`) | value cell **`ff95d728`** | `ff95d4b4` = row 0, column 1 (the entry in use) |
| Free slot (row 0, column 3) | **`ff95d4bc`** | `de ad be ef` |
| `n-m-error` (`^ff95.d502`) | cell `ff95d510` | `0` |
| `get-n-m` (`^ff95.d740`) | code `ff95d740` | `false to n-m-error  get-mul-div-index 10 *  <column> 4 *  +` |
| `get-mul-div-index` (`^ff95.d532`) | code `ff95d538` | Byte `0d` read via `^ff95.d2d0`, most likely from the CPU module's EEPROM (`eeprom-i2c` = `a0`, *inference*): `82` → row 0, `63` → 1, `84` → 2, otherwise error |
| Column word (`^ff95.d5dc`) | | Speed from the same source (value at `10` ÷ 1000 × high nibble of byte `0d`): 2.0 / 1.8 / 1.6 GHz → 0 / 1 / 2; also a column from `product-code`; result = **`max`** of both |
| `dev-addr` (`^ff95.cfa9`) | cell `ff95cfb8` | `d2` (I²C address of the chip) |
| `read-bufr` / `write-bufr` | `ff95d068` / `ff95d098` | Last I²C read / write |

PowerPC74's addresses (table `ff95cce8`, cell `ff95cf60`) hold unrelated code and data in this ROM. **His script must not be used here.**

`^ff95.xxxx` in decompiled output is the address right after a word's name. The code starts at the next 8-byte boundary.

### 4.2 Table contents (*verified*) and meaning

```
ff95d4b0: 45 35 2d 35 | 58 32 40 32 | 4b 30 3d 30 | de ad be ef   row 0 (this machine)
ff95d4c0: 55 31 2b 31 | 4c 31 34 31 | 44 31 33 31 | de ad be ef   row 1
ff95d4d0: 40 31 2b 31 | 56 31 37 31 | 4d 31 37 31 | de ad be ef   row 2
ff95d4e0: de ad be ef … (unused)
```

- Each entry: `N M N-reduced M-reduced`. Columns 0 / 1 / 2 = 2.0 / 1.8 / 1.6 GHz modules (*verified*, column word).
- Row 0 is identical to PowerPC74's row 0. He used column 2 (1.6 GHz); this machine uses column 1 (`58 32 40 32`).
- The column is `max(EEPROM column, product-code column)`, so a modified module EEPROM wouldn't make the firmware pick 2.0 GHz on this model (*verified* logic).
- **Divider rule** (*inference*, fits every entry):
  - Column 0 (`45 35`) gives exactly 2.000 GHz only at ÷2; its Reduced `2d 35` then gives 1.304 GHz, like every other Reduced setting (~1.30 GHz).
  - Row 1 (`63` = ×6 modules) needs ÷2 in every column.
  - So Apple uses ÷2 whenever the CPU reference clock exceeds 225 MHz, where ÷3 would push the VCO above 675 MHz.
  - No Forth word writes the divider. On ÷2 machines it must be set by start-up code that runs before Forth.

### 4.3 Decompiled words (*verified*, `see`)

| Word | Behaviour |
|---|---|
| `words` | `spd spd-cnt slew-low slew-high set-frequency set-voltage slew-init slew-wait d.d voltage-ih-1 voltage-ih-0 slewing-done my-clock-data create-clkgen-property .clk-data write-clk-data read-clk-data write-clk-bytes write-clk-byte read-clk-byte close open do-clockspreading-property create-slewing-properties do-get-values do-get-frequency do-set-values do-set-frequency-low do-set-frequency-high` (`n-m-adr`, `get-n-m`, `mn-table` have names but aren't listed) |
| `open` | `: open true ;` |
| `slew-init` | `n-m-adr = get-n-m + mn-table`; finds GPIO `mac-io/gpio/slewing-done`; opens `ui2c/i2c-cpu-voltage@30` and `@32` |
| `slew-high` | `1 set-voltage slew-wait 1 set-frequency slew-wait`: voltage up first |
| `slew-low` | `0 set-frequency slew-wait 0 set-voltage slew-wait`: clock down first |
| `set-frequency` | High: entry bytes 0–1; low: bytes 2–3; both via `2 1 write-clk-bytes` (chip register set 0) |
| `set-voltage` | `set-voltage-high` / `-low` on **both** voltage chips |
| `slew-wait` | Waits for the `slewing-done` GPIO (bit 1) to fall, then rise; 0.5 s timeout each |
| `write-clk-bytes` / `write-clk-byte` / `read-clk-*` | Build a buffer (command `80 or <register>`, data) and call the parent's `write-i2c` / `read-i2c` / `read-i2c-at`. **The write result is discarded** |
| `.clk-data` | `read-clk-data count dump`: the chip's 9 registers |
| `do-set-frequency-high` | Builds `platform-do-set-frequency-high` for Mac OS X from the 2 bytes at `n-m-adr` |
| `do-clockspreading-property` | Builds `platform-do-clockspreading` (a property for Mac OS X only) |
| `spd` | Counts loop passes during 1000 µs and prints the count |
| `my-clock-data` | 9-byte placeholder `de ad be ef de ad be ef de` |

Properties Mac OS X uses (*verified*):
- `platform-do-set-frequency-high` … `80c05832` and `-low` … `80c04032`: read-modify-write on command `0x81` (register set 0) with masks `80 c0`.
- `platform-do-get-frequency` … `7f3f5832`.
- `platform-do-set-values` … `80c080c0`.

---

## 5. Clock chip CY28508

### 5.1 Formula (*verified*: datasheet, Developer Note, measurements)

- VCO = 14.31818 MHz × 26.823 × N / M = **384.057 MHz × N / M**. Allowed range **333–675 MHz**.
- Output = VCO ÷ 3 or ÷ 2. **CPU = 8 × output** (Developer Note: "multiplies the reference clock by … 6 or 8"). Bus = CPU / 2.
- Timing loop (100 million passes): **t ≈ 1910 ms·GHz / f**, matching every measurement to ±1 ms (§6).

### 5.2 Registers today (*verified*, `.clk-data`, identical after every restart)

| Byte | Value | Meaning (datasheet) |
|---|---|---|
| 0 | `ff` | Locked; spread spectrum **on**, 0.5 % linear; all outputs on |
| 1 | `40` | Set 0, N0 = 64 |
| 2 | `32` | Set 0, M0 = 50; bit 6 = 0 → **set 0 in use** (FSEL status) |
| 3 | `56` | Set 1, N1 = 86 (power-on default) |
| 4 | `f1` | Set 1, M1 = 49; **bit 6 = 1 → divider ÷3** (power-on default) |
| 5 | `30` | Slew pulse width (default) |
| 6 | `f0` | Bit 7 = 1 → set selection by the FSEL pin (hardware) |
| 7 | `c0` | Slew step time (default) |
| 8 | `30` | ICP tracking off (default `b0`) |

- **Set 0 is what Apple uses:** Reduced `40 32` (1.311 GHz) and full speed `58 32` (1.803 GHz). Changes slew smoothly ("Smooth-Track").
- Set 1 stays at its power-on default `56 31` (1.797 GHz at ÷3, **2.70 GHz at ÷2**). FSEL has an internal pull-up, so the chip probably starts on set 1 at power-on (*inference*).
- Bytes 0, 1–2 and 8 are written by the start-up code: same values after power-button restarts and after a 1-minute unplug (*verified*). Spread spectrum is **not** set by Mac OS X, which corrects an earlier inference.
- **Correction (2027-01-02, §25.1):** only bytes 1–2 are written, by Open Firmware (`slew-low`). No code in the ROM images writes bytes 0 or 8, and they differ from the datasheet's power-up values (`1f`, `9f` with LOCK; `b0`). Who sets them is open.
- **Update (§29.4):** register 0 *is* written at reset or start-up: after `reset-all` a `bf` was back to `ff`, while a marker in register 3 survived. The writer wasn't found in the ROM analysis.

### 5.3 Write paths (*verified*)

| Path | Result |
|---|---|
| `write-clk-bytes` (command + **2** data bytes), e.g. `f2 55 2 3 " write-clk-bytes" hwc $call-method` | Works; registers 3–4 became `55 f2` |
| `write-clk-byte` (command + 1 data byte), e.g. `55 3 …` | **No effect**, although the buffer held `83 55`; the write result is discarded |

Stack order: `<byte k+1> <byte k> 2 <k> write-clk-bytes`.

### 5.4 Reset behaviour (*verified*)

- Marker `55 f2` in bytes 3–4, then the power button held until off, then on: the chip read `56 f1` again. **A full off/on restores bytes 3–4 including the divider bit.**
- Not tested: a warm reset (`reset-all`, Ctrl-Cmd-Power). Rule: never warm-reset while non-stock values are in the chip.

### 5.5 Second clock chip (*verified*)

`i2c-hwclock@ca`: `compatible cy2213`, `clock-frequency` = 499 834 647 Hz, `platform-do-clockspeed`. Independent of the CPU clock. Most likely it clocks the U3's `u3-vsp` block, which has the same `clock-frequency` (*inference*, §15.5).

---

## 6. Measurements (timing loop `decimal get-msecs 0 100000000 0 do 1+ loop drop get-msecs swap - . hex`)

| Set 0 | Divider | CPU | Bus | Expected | Measured | Log |
|---|---|---|---|---|---|---|
| `40 32` (stock Reduced) | ÷3 | 1.311 GHz | 655 MHz | — | **1457 ms** (every run: 17:40, 18:08, 19:43, 20:10, 20:18) | `ofw-20261230-173934.log` etc. |
| `3d 32` | ÷3 | 1.249 GHz | 625 MHz | 1529 ms | **1529 ms** | `ofw-20261230-201720.log` |
| `3e 35` | ÷3 | 1.198 GHz | 599 MHz | 1594 ms | **1594 ms** | `ofw-20261230-201720.log` |
| `58 32` (stock full speed, via `slew-high`) | ÷3 | 1.803 GHz | 901 MHz | 1060 ms | **1058 ms** | `ofw-20261230-202956.log` |
| `59 30` (custom entry, via `slew-high`) | ÷3 | 1.899 GHz | 950 MHz | 1006 ms | **1004–1005 ms** (11 runs) | `ofw-20261230-202956.log` |

- Open Firmware runs at the Reduced setting (1.311 GHz). Its voltage level at that point wasn't measured; following Apple's `slew-low` order it's presumably the low level (*inference*).
- `spd` at 1.311 GHz: 3828.
- PowerPC74 measured 1469 ms at his Reduced setting and 1193 ms at 1.6 GHz (*reported*), consistent with the same constant.

---

## 7. The ÷2 attempt (2.0 GHz with the chip in spec)

Goal: Apple's 2.0 GHz entry `45 35` at ÷2 (VCO 500 MHz, within spec). All writes RAM/chip only.

| Step | Result |
|---|---|
| High voltage (`slew-init`, `1 set-voltage`), set 1 made safe (`2f f5`) | ✅ (`ofw-20261230-201004.log`, `…201720.log`) |
| **Run 1:** set 0 → `2f 35` = 0.908 GHz at ÷3 (bus 454 MHz) | ❌ **Froze** right after the write's `ok` (20:12:27, `ofw-20261230-201004.log`); the divider was never touched |
| **Run 2:** `3d 32` (1.249 GHz), `3e 35` (1.198 GHz) | ✅ stable, timing exactly as predicted |
| **Run 2:** divider ÷3 → ÷2 at 1.198 GHz (byte 4 = `b5`; lands at 1.797 GHz = stock full speed) | ❌ **Froze immediately**: output stopped within 1 ms of Enter, mid-redraw (20:20:54, `ofw-20261230-201720.log`) |

After the first freeze there was no fan ramp (observed at the machine). Holding the power button ~10 s recovered it; the next session confirmed stock registers and 1457 ms. After the second freeze the stock check is still pending.

Conclusions:
- **The divider can't be changed while the CPUs run**, even at high voltage and landing on a known-good speed (*verified* on this machine). This matches the datasheet warning.
- Apple's 2.0 GHz machines must select ÷2 before the CPUs start (*inference*). The routes to do that here are weighed in §7.1.
- The lower limit while running lies between 0.908 and 1.198 GHz. The earlier idea "the chip starts at ~0.9 GHz, so 0.9 GHz is safe" was wrong (see §5.2: power-on probably uses set 1).

### 7.1 Who can set ÷2, and when (analysis, 2026-12-30)

Facts:
- **No strap.** Byte 4 bit 6 (`SWODSEL`, 0 = ÷2, 1 = ÷3) is a plain register bit with power-up value 1. The only pin-strapped function is FSEL (pin 6), which picks set 0 or set 1. So no resistor mod can make the chip start at ÷2 (*verified*, datasheet p. 5).
- **Datasheet warning:** "Changing the output divider causes large instantaneous changes in the CPU pulse width and should only be changed before system operation is to occur." (*verified*, p. 5). Our two freezes match it.
- **Only a CPU can reach the chip.** The CY28508 (`i2c-hwclock@d2`) sits on the U3's I²C bus (`u3@0,f8000000/i2c@f8001000`), next to the CPU voltage chips `@30`/`@32`. The PMU has its own bus (`pmu-i2c`) (*verified*, `ioreg -p IODeviceTree`).
- **The ROM is built for ÷2 machines too.** The dual 2.0 GHz Power Mac G5 (M9032LL/A) is the same PowerMac7,2 (A1047, EMC 1969) as this one (*verified*, `research/everymac-2.0_dp.txt`). Its column 0 entry and the whole ×6 row only work at ÷2 (§4.2). The guess that native start-up code sets ÷2 there turned out wrong: no code in the ROM does (§15).

Routes:

| Route | What it takes | Risk | Status |
|---|---|---|---|
| At runtime (Open Firmware, `nvramrc`, Mac OS X) | — | Freeze | Ruled out (§7) |
| Hardware strap | — | — | Ruled out: no such pin |
| Trigger the ROM's own ÷2 path | — | — | **Ruled out:** the ROM has no such path (§15) |
| Warm-reset carry-over | The chip keeps ÷2 through a reset that doesn't cut its power | Every boot fights the ROM: it writes the 1.8 GHz Reduced value `40 32` to set 0, which is 1.966 GHz at ÷2, at the low voltage | Depends on §10 Q1 (untested); not pursued |
| Modified (flashed) boot ROM | Patch the start-up code | Can brick the board; recovery needs an intact boot block or an external flash programmer (not checked for this model) | Last resort |

What ÷2 would gain: the VCO back in spec (2.0 GHz = VCO 500 MHz, 2.2 GHz = 550 MHz). The limits would then be the 1.8 GHz-binned CPUs at their voltage, the 1 GHz+ bus and U3, and the 100 W thermal profile, none of which ÷2 changes.

---

## 8. Corrected assumptions

| Earlier assumption | Correction |
|---|---|
| PowerPC74's addresses apply | No; this ROM differs (§4.1) |
| Mac OS X's masks `80 c0` protect the divider bit | They protect bits in bytes 1–2; the divider is in byte 4, which neither Open Firmware nor Mac OS X writes at all. The conclusion ("the OS never changes the divider") holds |
| The chip keeps its registers on standby power | No evidence; bytes 0/8 are written by start-up code (§5.2). A full off/on restores the defaults (§5.4) |
| 0.9 GHz is a safe switch point | Froze (§7) |
| ÷2 can be entered at runtime | Froze (§7) |

---

## 9. 1.9 GHz at ÷3: stable in Open Firmware

PowerPC74's method on this ROM, run 2026-12-30 20:30–20:34 (`ofw-20261230-202956.log`). Scripts in `tools/scripts/`:

| Script | Content | Result (*verified*) |
|---|---|---|
| `30-div3-1-stock-full.of` | Check stock and the RAM cells (`ff95d728` = `ff95d4b4`, entry `58324032`, slot `deadbeef`); `slew-init`; Apple's `slew-high` → 1.803 GHz | ✅ All checks matched (this also confirmed stock after the second freeze); `ff 58 32 56 f1 …`, 1058 ms |
| `31-div3-2-to-1.9.of` | `59303d30 ff95d4bc l!`, `ff95d4bc ff95d728 l!` (both read back), `slew-high` → 1.899 GHz (VCO 712 MHz, +5.6 % over spec) | ✅ `ff 59 30 56 f1 …`, 1004 ms |
| `32-div3-3-stable.of` | 10 timing loops at 1.899 GHz, then a register read | ✅ 1004–1005 ms every run; registers unchanged |
| `39-div3-return.of` | Pointer back to `ff95d4b4`, `slew-low` → stock, slot back to `deadbeef` | ✅ Stock again: `ff 40 32 56 f1 …`, 1457 ms, pointer and slot restored (20:35) |

Limits of this result:
- Open Firmware runs only CPU 0, so CPU 1 was clocked at 1.9 GHz but idle.
- About 1 minute of load from the timing loops.
- No temperature readings (Open Firmware has none to show here).
- Stability under Mac OS X and with both CPUs loaded is still open.

Next phase: Mac OS X at 1.9 GHz, see §13. 2.0 GHz at ÷3 would need VCO 750 MHz (+11 %); it froze on PowerPC74's machine (*reported*).

---

## 10. Open questions

1. Does a warm reset (`reset-all`) restore the chip? (untested; avoid)
2. Is the RAM clock coupled to the CPU bus? DDR400 runs on both the 900 MHz-bus (1.8 DP) and the 1 GHz-bus (2.0 DP) models of this board.
3. What does the CY2213 (~500 MHz) clock? Most likely the U3's `u3-vsp` block: its `clock-frequency` is the same 499 834 647 Hz (*inference*, §15.5).
4. Why does a single-byte I²C write have no effect (protocol or a NAK hidden by the discarded result)?
5. ~~Is 1.9 GHz stable under Mac OS X with both CPUs loaded, and how warm do they get?~~ Answered: yes for 10 minutes of MD5 load, CPU A max 62.2 °C (§14.5). Longer runs and FPU/AltiVec load are still open.
6. ~~Which native start-up code writes the divider on ÷2 machines, and what decides it?~~ Answered: none does (§15). Still open: how a dual 2.0 GHz 2003 board reaches 2.0 GHz (its `.clk-data` would tell).
7. Can this board's U3 run a 1 GHz bus? The thermal profile has a separate config "Dual 2Gz U3 Heavy" (§14.3); which U3 variant this machine has is unknown.
8. Stock baseline: the same load test at 1.8 GHz for a power and temperature comparison.

---

## 11. Safety rules learned

- Stay above ~1.2 GHz while running. **Never change the divider while running.**
- Before any warm reset, return the chip to stock (`39-div3-return.of`), or hold the power button until off.
- A frozen G5 doesn't respond to the keyboard or telnet: hold the power button ~10 s.
- Use `write-clk-bytes` (2 data bytes), never `write-clk-byte`; always read the registers back.

---

## 12. Script status (`tools/scripts/`)

| Scripts | Status |
|---|---|
| `01`–`07`, `09`–`12` | Read-only; all run |
| `08-retention-marker.of` | Run; the single-byte write had no effect |
| `13-write-test-set1.of` | Run; marker written (later cleared by the power-button restart) |
| `20-div2-1-prepare.of` | Run twice; fine |
| `21-div2-2-down-and-switch.of`, `22`, `23`, `29` | **Obsolete** (÷2 at runtime freezes); kept as a record |
| `30`–`32` | Run; 1.9 GHz stable in Open Firmware |
| `39-div3-return.of` | Run; back to stock |
| `40-boot-1.9.of` | Run 20:40–20:43; all 9 patches guarded and read back; Mac OS X booted at 1.9 GHz |
| `50-ladder-1-setup.of`, `51`–`55`, `61`, `62` | Run 21:27–21:49 (§17); generated by `tools/gen_ladder.py`; 1.92–2.048 GHz exact, `62` (2.091 GHz programmed) saturated at ~2.06 GHz |
| `63`–`65` (2.133–2.197 GHz) | **Not run**: no gain above the saturation point |
| `66-back-to-5e.of` | Run 21:50; back to 2.006 GHz |
| `60-boot-2.0.of` | Run 21:50–21:52; all 8 patches guarded and read back; Mac OS X booted at 2.006 GHz (§18) |
| `70-boot-2.05.of` | Run 23:40–23:43 (§20.3); from stock straight to `60 30` (2.048 GHz), 10 loops, 8 patches, `mac-boot` |
| `80-skip-test.of` | Run 00:00–00:04 (§21.1): 2.058 GHz ceiling for every jump |
| `82-try-2.3.of` | Run 00:05–00:06 (§21.3): 2.3 GHz requested, 2.06 GHz reached |
| `90-ss-icp.of` | Run 00:15–00:19 (§22.1): no effect on the ceiling |
| `95-test-nvramrc.of` | Run 00:21–00:24 (§23.1): the nvramrc words work; booted at 2.05 GHz |
| `81-boot-2.05-from-60.of` | Generated (§21) |


## 13. Plan: Mac OS X at 1.9 GHz

Status: 13.1 run 2026-12-30 20:40–20:43, result in §14; 13.2 step 1 done, load test pending. Everything is RAM-only; holding the power button undoes it.

### 13.1 Open Firmware part: `tools/scripts/40-boot-1.9.of`

74 Forth lines, 16 `yes` prompts. Every patch is: guard (old value must match) → write → read back.

| Step | Action | Guard / expected |
|---|---|---|
| 1 | Open the clock-chip node (`obc`), check stock | `ff 40 32 56 f1 30 f0 c0 30`, ~1457 ms, `ff95d728` = `ff95d4b4`, `ff95d4bc` = `deadbeef` |
| 2 | `slew-init` **before** re-pointing (it recomputes `n-m-adr`) | |
| 3 | `59304032 ff95d4bc l!`, then `ff95d4bc ff95d728 l!` | Read-backs `59304032`, `ff95d4bc`. Reduced bytes are now stock `40 32` (the earlier test used PowerPC74's `3d 30`) |
| 4 | `platform-do-set-frequency-high`, last 2 bytes | `5832` → `5930` |
| 5 | `platform-do-get-frequency`, last 2 bytes (expected value Mac OS X compares against) | `5832` → `5930` |
| 6 | `/cpus/@0` and `/cpus/@1`: `clock-frequency` | `6b49d200` → `713fb300` (1.9 GHz) |
| 7 | Both CPUs: `bus-frequency`, `config-bus-frequency` | `35a4e900` → `389fd980` (950 MHz) |
| 8 | `slew-high`: high voltage, entry `59 30` | `ff 59 30 56 f1 …`, ~1004 ms |
| 9 | `obc close-dev`, then `mac-boot` | No `ok` follows; the client's timeout stop is expected. The telnet link ends when Mac OS X takes over the network |

Patching the property values via `get-package-property` and `w!` / `l!` is PowerPC74's method; Leopard read the patched values on his machine (*reported*). `platform-do-set-frequency-low` stays at stock `40 32`.

### 13.2 Mac OS X part (over SSH, each step only with approval)

1. Read-only: `sysctl hw.cpufrequency hw.busfrequency hw.ncpu`, `system_profiler SPHardwareDataType`, and temperatures via `ioreg -r -c IOHWSensor` (CPU sensors; `current-value` ÷ 65536 = °C; superseded by §14.2: that is raw ADC, use `IOHWSensors` or the g5-sensors app). Expect 1 900 000 000 / 950 000 000 / 2 CPUs.
2. Load test (a test on the G5): two CPU-bound processes, one per CPU, for 10 minutes. Read temperatures every 30 s.
   - Stop the load at once if a CPU sensor reaches **65 °C** (the module EEPROM's `tmax`; `ttarget` 63 °C), on any error or hang, or on a kernel message.
3. Then a normal shutdown, or simply a restart: the RAM patches vanish and the machine is back to stock.

### 13.3 Recovery

- Freeze during boot or later: hold the power button ~10 s (stock, §5.4).
- Kernel panic: same.
- Persistence (`nvramrc`) is a separate later step, only after 13.2 passes.

### 13.4 Risks

- Both CPUs loaded at 1.9 GHz on the stock high voltage. Only CPU 0 has been tested at 1.9 GHz, and only in Open Firmware.
- VCO 712 MHz, 5.6 % above the chip's spec (stable in Open Firmware here and *reported* stable by PowerPC74).
- Bus 950 MHz: Apple's dual 2.0 GHz version of this board runs 1 GHz (*verified*, EveryMac). Whether the RAM clock follows the bus is open.
- Mac OS X's own clock switching between `59 30` and `40 32` works as in stock, now from patched properties (*inference*, as on PowerPC74's machine).

---

## 14. Result: Mac OS X 10.4.11 at 1.9 GHz (2026-12-30)

### 14.1 Open Firmware part (`40-boot-1.9.of`, `ofw-20261230-202956.log`)

All guards matched the stock values and every patch read back correctly:

| Patch | Old → new (*verified*) |
|---|---|
| Free slot `ff95d4bc`, pointer `ff95d728` | `deadbeef` → `59304032`; `ff95d4b4` → `ff95d4bc` |
| `platform-do-set-frequency-high`, `platform-do-get-frequency` (last 2 bytes) | `5832` → `5930` (each) |
| `/cpus/@0`, `/cpus/@1` `clock-frequency` | `6b49d200` → `713fb300` (each) |
| `/cpus/@0`, `/cpus/@1` `bus-frequency`, `config-bus-frequency` | `35a4e900` → `389fd980` (each) |
| `slew-high` | `ff 59 30 56 f1 …`, 1004 ms |

`mac-boot` at 20:43:14; SSH answered at 20:43:53.

### 14.2 Mac OS X, idle right after boot (*verified*, read-only over SSH)

| Item | Value |
|---|---|
| `sysctl` | `hw.cpufrequency` 1 900 000 000, `hw.busfrequency` 950 000 000, `hw.ncpu` 2, `hw.tbfrequency` 33 333 105 |
| System Profiler | CPU Speed 1.9 GHz, Bus Speed 950 MHz, 2 CPUs, Boot ROM 5.1.5f0 |
| `pmset` | `reduce 0`, `dps 1`: Mac OS X switches between full speed (now `59 30`) and Reduced (`40 32`) |
| CPU diode temperature | A 43.3 °C, B 40.4 °C |
| CPU core voltage × current | A 1.426 V × 42.5 A = 60.6 W; B 1.431 V × 33.2 A = 47.5 W |
| CPU fans | ~300 rpm each (corrected, see below) |
| Other | U3 heatsink 42.9 °C, rear 34.4 °C, drive bay 25.0 °C |

No stock-speed comparison values were taken yet. The idle power figures can't be judged until there's a stock baseline (open).

Where to read them: the `IOHWSensors` array on the `PowerMac7,2` node (converted values, ÷ 65536), not `ioreg -c IOHWSensor` (raw ADC).

Correction: the fan speeds first noted here (1450/1500 rpm) were the `current-value` in `IOHWControls`, which is the speed at startup and never updates. The real speed has to be measured by the fan controller's driver. The g5-sensors app (`../g5-sensors`, `docs/readings.md`) does this and showed ~300 rpm at idle. From now on the app's `--print` is the monitoring tool; the quick reader `tools/g5_sensors.py` was removed. The high idle power right after boot (60.6 / 47.5 W) was probably start-up activity; later idle readings at 1.90 GHz were A 39.7 °C / 25.5 W, B 36.6 °C / 17.9 W.

### 14.3 Thermal profile Mac OS X uses for these modules (*verified*, `IOPlatformThermalProfile`)

- Processor bin `26F` "Normal (1.8 GHz 100W)", source "MPU EEPROM".
- CPU fan control `input-target` 63.0 °C, `input-max` 65.0 °C, `power-max` 100 W.
- The profile also contains datasets for 1.6 GHz (`18F`) and 2.0 GHz (`34C`/`34B`/`34A`) modules, and a config "Dual 2Gz U3 Heavy".
- **U3 chipset:** one fan only, the "U3/Backside Fan" (control `18688`, PWM; G5 Sensors calls it "Back of the logic board"). Its loop (`ctrlloop-id` 4, `PowerMac7_2_PIDCtrlLoop`) reads sensor 7 "U3 HEATSINK" and aims at **65.0 °C**, output 20–100 %, every 5 s. No other loop reads sensor 7; the CPU fans follow only their own CPU's temperature and power. Below the target the fan stays at its 20 % floor: at a U3 of 52.9 °C (§24.3) G5 Sensors showed "asked for 20 %". The config "Dual 2Gz U3 Heavy" would use another loop instead (`U3TwinsPIDCtrlLoop`, id 7: 75.0 °C, 20–80 %, every second); this Mac runs loop 4 (*verified*, `ioreg` 2026-12-31 at 2.05 GHz).

### 14.4 Load test plan (refines 13.2 step 2; needs approval)

1. Create a 64 MB random file in `/tmp` once and record its MD5 (reference).
2. Run two loops, one per CPU, that repeatedly compute the file's MD5 and compare it with the reference. A mismatch means a computation or memory error. Each loop logs pass count and mismatches to `/tmp/oc-load-*.log`.
3. Every 30 s, read over SSH: CPU A/B diode temperatures, power, fan rpm, `hw.cpufrequency`, and both loop logs.
4. Run 10 minutes.
5. Stop at once on any mismatch, a CPU diode ≥ **65 °C** (`input-max`), a hang or missing SSH answer, or a kernel message.
6. Afterwards stop the loops and delete the files in `/tmp`.

### 14.5 Load test result (*verified*, 20:47:33–20:57:33, `tools/logs/load-test-1.9-20261230-2047.log`)

- Load: `tools/g5-load-test.sh 600`, two loops (one per CPU) hashing a 64 MB random file with MD5 and comparing against the reference.
- Monitoring every 30 s with `G5 Sensors --print` on the G5. It also times the real CPU speed: 1.90 GHz throughout, bus 950 MHz, clock chip 237 MHz, ×8.
- **501 + 500 passes, 0 mismatches.** No hang, and SSH answered every time.

| | CPU A | CPU B |
|---|---|---|
| Diode, highest | 62.2 °C (4 min in) | 57.9 °C |
| Diode, last 5 minutes | 59.7–60.5 °C | 55.1–56.5 °C |
| Power under load | 69.3–71.7 W | 58.5–59.5 W |
| Fans intake / exhaust, highest | 1105 / 1140 rpm | 1043 / 1075 rpm |

- Fan control kept CPU A just under its 63 °C target, so the 65 °C limit was never reached. Power stayed well below the profile's 100 W.
- The U3 heatsink rose from 46.6 to 53.6 °C. Air intake was 24 °C.
- When the load ended, Mac OS X slewed to Reduced (timed 1.31 GHz) and back to 1.90 GHz, so slewing works with the patched entry.
- Limits of this result: 10 minutes only; integer/memory load (MD5), not FPU/AltiVec; no stock run of the same test for comparison yet (§10 Q8).

---

## 15. Boot ROM analysis: is there a ÷2 path? (2026-12-30, read-only)

Material (*verified*):

| Image | Source | SHA-256 of `BootROMFirmware` |
|---|---|---|
| 5.1.4f0, 2003-11-21 | Apple "Power Mac G5 Firmware Update 5.1.4", `061-0869…/G5FirmwareUpdate.dmg` | `40433469…6ed081f9` |
| 5.1.5f2, 2004-09-21 | Apple "Power Mac G5 Uniprocessor Firmware Update", `061-1469…/PMG5UniFWU5.1.5f2.dmg` | `51c0c3d0…dbbe0d` |

This machine runs 5.1.5f0, which Apple never published as an update. The clock words decoded below match what `see` showed on this machine (§4.3), so the images are representative but not byte-identical (*inference*).

Tools: `tools/romx.py` rebuilds the 1 MB ROM the way the updater's own Forth script does and LZSS-decodes the main image. `tools/fcode_detok.py` detokenizes Apple's FCode (16-bit tokens as `f4 hi lo`, 8-bit branch offsets, token numbers scoped per driver group). Output goes to `research/rom/` (git-ignored).

### 15.1 ROM layout (*verified*, updater header)

| ROM offset (base `fff00000`) | Content |
|---|---|
| `00000` | Boot block, 0x3e60 bytes (reset vector at `fff00100`) |
| `03f00` | System config, 0x80 bytes: one of 8 product variants (§15.2) |
| `03f80`, `04000` | Test area, NVRAM (kept from the old ROM when flashing) |
| `08000` | Recovery image |
| `80000` | Main image: raw start-up code (`HWINIT`, `fff80030`–`fff84d30`), then an LZSS stream (0x78689 bytes decoded) with the native Forth kernel and the FCode of all drivers |

### 15.2 Product variants in the system config (*verified* data; model mapping *inference*)

| Name | Product ID / rev | Bus | Model |
|---|---|---|---|
| `Q37high` | `21c2` / 0 | 1 GHz | 2.0 GHz |
| `Q37med` | `21c2` / 1 | 900 MHz | 1.8 GHz |
| `Q37low` | `21c2` / 2 | 800 MHz | 1.6 GHz |
| `Q37A` | `21c2` / 3 | 900 MHz | 1.8 GHz, later revision |
| `Q45p`, `Q45xa/b/c` | `0201`, `020f` | 1 GHz | other products |

The flasher keeps the variant that matches the old ROM's product ID; the NVRAM variable `override-prod-id` makes it take another.

### 15.3 How the clock table entry is chosen (*verified*, detokenized)

```
get-mul-div-index   row = CPU EEPROM byte 0d: 82 → 0, 63 → 1, 84 → 2 (else error)
get-cpu-speed-index col = max( EEPROM long at 10 / 1000 × (byte 0d >> 4):
                                2 000 000 → 0, 1 800 000 → 1, 1 600 000 → 2 (else error),
                               product code → 0 / 1 / 2 / 1 )
get-n-m             row × 16 + col × 4;  slew-init: n-m-adr = mn-table + get-n-m
```

- Reading of the EEPROM bytes (*inference* from the arithmetic, not read on this machine): byte `0d` high nibble = core multiplier (8 or 6), low nibble = core-to-bus divider (2, 3, 4); the long at `10` = reference clock in Hz.
- On an error (`n-m-error`) `slew-init` exits early, so there is no slewing.

### 15.4 Who writes the divider bit: nobody (*verified*, bounded)

**Correction (2027-01-02, §25.1):** the first row below is wrong about the I²C controller. The start-up code does have an I²C driver for it; the search missed it because the address is built as `f8001003`. On the U3 bus every call of it is a read (its 3 writes go to the K2 bus), so the conclusion stands. The `f8001090`/`f80010a0` writes set the driver's bit timing from the U3/memory clock, not from the bus speed.

| Code | Result |
|---|---|
| Native start-up code (boot block, `HWINIT`, recovery copy) and the native Forth kernel | No access to the U3 I²C controller (`f8001000`–`f8001070`): no loads or stores at those offsets, no `0xd2`/`0x69` immediates. The only nearby U3 stores are table-driven writes to `f8001090`/`f80010a0` (bus-speed dependent setup). Search covered every instruction's immediate/displacement; address building through data tables is not excluded |
| CY28508 driver (FCode) | Writes the chip only in `set-frequency`: registers 1–2 (N0/M0). `write-clk-data` exists but nothing calls it |
| Platform functions for Mac OS X | Read-modify-write with masks `80 c0 80 c0`: bits 6–7 of the M bytes, including the divider, are kept (same on this machine, §4.3) |
| `platform-do-clockspreading` (would write `cy28508-defaults`, divider ÷3) | Not present on this machine (live device tree) |
| CY28512 driver (the ROM's other CPU clock chip, frequency select by GPIO) | Its init data has the divider at ÷3 as well (`56 f1`) |

Conclusions:
- **This ROM has no ÷2 path to trigger.** Nothing clears the divider bit, so the chip stays at its power-on ÷3.
- The entries that need ÷2 (row 0 column 0 "2.0 GHz", rows 1 and 2) can't reach their speed on a CY28508 board with this ROM. Either 2.0 GHz boards differ in hardware, or those entries are never used; which one is unknown.
- For §7.1 this means: ÷2 on this board needs new start-up code in a flashed ROM, plus a way to switch "before system operation" (for example: set ÷2, then a reset that keeps the chip powered; §10 Q1). High risk; not recommended.
- Everything after the start-up code would cope with ÷2, because every later write keeps the divider bit (*inference* from the masks).

### 15.5 Side finding

The CY2213 (`i2c-hwclock@ca`, 499 834 647 Hz) has the same `clock-frequency` as the U3's `u3-vsp` node, so it most likely clocks that block (*inference*, live device tree).

---

## 16. Plan: step above 1.9 GHz in Open Firmware, then Mac OS X at 2.0 (2026-12-30)

Goal: raise the clock above 1.9 GHz in Open Firmware in small steps, about 1 minute of load per step; if 2.0 GHz holds, boot Mac OS X there. Scripts generated by `tools/gen_ladder.py`; all lint clean.

| Script | Content | Pass condition |
|---|---|---|
| `50-ladder-1-setup.of` | Stock check (registers, pointer, slot); timing words `oct0`/`oct1` (10⁸ loop passes, a wrong count adds 10 000 ms); `slew-init`; slot `59304032`, pointer → slot; `slew-high` | Chip `ff 59 30 …`, 5 loops at ~1004 ms |
| `51`–`55-ladder-step-5a…5e.of` | Slot byte 0 (full-speed N) +1 → `slew-high` → registers → **60 timing loops (~1 min)** → registers again | Every loop within ±2 % of the expected time; registers unchanged |
| `60-boot-2.0.of` | Only after step 5 passed: guards; `platform-do-set-frequency-high` and `-get-frequency` `5832` → `5e30`; both CPUs `clock-frequency` → 2 000 000 000, `bus-frequency` and `config-bus-frequency` → 1 000 000 000 (Apple's dual 2.0 values); one timing loop; `mac-boot` | Mac OS X boots |

| Step | N/M | CPU | VCO (spec ≤ 675) | Bus | Expected loop |
|---|---|---|---|---|---|
| 1 | `5a 30` | 1.920 GHz | 720 MHz (+6.7 %) | 960 MHz | 993 ms |
| 2 | `5b 30` | 1.942 GHz | 728 MHz (+7.9 %) | 971 MHz | 982 ms |
| 3 | `5c 30` | 1.963 GHz | 736 MHz (+9.1 %) | 981 MHz | 972 ms |
| 4 | `5d 30` | 1.984 GHz | 744 MHz (+10.2 %) | 992 MHz | 961 ms |
| 5 | `5e 30` | 2.006 GHz | 752 MHz (+11.4 %) | 1003 MHz | 951 ms |

- M stays `30` (as at 1.9 GHz) so the chip slews smoothly between steps; only N changes, by one (~21 MHz).
- Stop at the first failure: freeze, timeout, a loop outside its range, or a register mismatch. Then hold the power button ~10 s; a full off/on restores the chip (§5.4). The last passed step is the ceiling for now.
- Limits: Open Firmware runs CPU 0 only and the loop is integer-only, so this tests clock stability, not heat. CPU 1 runs at the same clock but idles. Mac OS X's load test (§14.5) is the real stress test.
- PowerPC74 reported a freeze at 2.0 GHz on his 1.6 GHz machine (*reported*); these are 1.8 GHz-rated chips.

Extension, decided during step 5: if 2.006 GHz passes cleanly, continue to 2.2 GHz in another five steps. Same checks, scripts `61`–`65`:

| Step | N/M | CPU | VCO | Bus | Expected loop |
|---|---|---|---|---|---|
| 6 | `60 30` | 2.048 GHz | 768 MHz (+13.8 %) | 1024 MHz | 931 ms |
| 7 | `62 30` | 2.091 GHz | 784 MHz (+16.2 %) | 1045 MHz | 912 ms |
| 8 | `64 30` | 2.133 GHz | 800 MHz (+18.5 %) | 1067 MHz | 894 ms |
| 9 | `66 30` | 2.176 GHz | 816 MHz (+20.9 %) | 1088 MHz | 877 ms |
| 10 | `67 30` | 2.197 GHz | 824 MHz (+22.1 %) | 1099 MHz | 868 ms |

## 17. Result: the ladder in Open Firmware (2026-12-30 21:27–21:50, *verified*)

Log `tools/logs/ofw-20261230-212555.log`. The chip read stock `ff 40 32 56 f1 30 f0 c0 30` and 1457 ms at the start (after a restart from Mac OS X at 1.9 GHz).

| Step | Programmed | Expected | Measured (60 loops) | Implied speed | Chip after the minute |
|---|---|---|---|---|---|
| setup | `59 30` 1.899 GHz | 1004 ms | 1004–1005 (5 loops) | 1.899 GHz | `ff 59 30 …` |
| 1 | `5a 30` 1.920 GHz | 993 | 993–994 | 1.920 | `ff 5a 30 …` |
| 2 | `5b 30` 1.942 GHz | 982 | 982–983 | 1.942 | `ff 5b 30 …` |
| 3 | `5c 30` 1.963 GHz | 972 | 971–973 | 1.963 | `ff 5c 30 …` |
| 4 | `5d 30` 1.984 GHz | 961 | 961–962 | 1.984 | `ff 5d 30 …` |
| 5 | `5e 30` 2.006 GHz | 951 | 950–952 | 2.006 | `ff 5e 30 …` |
| 6 | `60 30` 2.048 GHz | 931 | 930–932 | 2.049 | `ff 60 30 …` |
| 7 | `62 30` 2.091 GHz | 912 | **926–928** | **2.056–2.060** | `ff 62 30 …` |

- Steps 1–6: every loop matched the prediction to ±1 ms. No count error, no freeze.
- **Step 7: the clock no longer follows the programming.** +43 MHz programmed gave about +10 MHz, and the spread widened to 3 ms. Something saturates at about 2.06 GHz: either the CY28508's VCO (implied 771–772 MHz) or the CPU's own PLL. The chip's lock bit (byte 0 bit 7) still read 1 (*verified*), which points to the CPU side, but it isn't proof (*inference*).
- Steps 8–10 were **not run**: programming higher would only push further past the point where the clock follows, with no gain.
- Slewed back down to `5e 30` with `66-back-to-5e.of`: 951 ms ×5, chip `ff 5e 30 …` (21:50).
- Ceiling with ÷3 on this machine: **2.048 GHz exact, ~2.06 GHz saturated**. 2.006 GHz keeps ~2.5 % distance from the saturation point; 2.048 GHz only ~0.5 %.
- Next (per the plan): `60-boot-2.0.of`, Mac OS X at 2.006 GHz (reported as 2.0 GHz / 1.0 GHz bus).

## 18. Result: Mac OS X 10.4.11 at 2.006 GHz (2026-12-30, *verified*)

- `60-boot-2.0.of` 21:50–21:52: chip `ff 5e 30 …`; all 8 property patches guarded against stock (`5832` ×2, `6b49d200` ×2, `35a4e900` ×4) and read back (`5e30` ×2, `77359400` ×2, `3b9aca00` ×4); one loop 951 ms; `mac-boot` at 21:52:33. SSH answered at 21:53:01.
- `sysctl`: `hw.cpufrequency` 2 000 000 000, `hw.busfrequency` 1 000 000 000.
- G5 Sensors (timed): cores **2.01 GHz** (rated 2.00), bus 1.00 GHz, clock chip 251 MHz, ×8.
- Idle 30 s after boot: CPU A 43.0 °C / 46.9 W, CPU B 40.4 °C / 37.1 W.
- The optical drive's tray opened during this boot. Cause in the ROM (*verified*, detokenized): `(mac-boot)` starts with `init-eject-key eject-key? mouse-button? or if` … `$eject` of the `cd`, `zip`, `cd1` aliases. That is the classic "hold the mouse button at startup to eject". So Open Firmware saw the eject key or the mouse button as pressed at that moment. Nothing in the system log; the drive reports normally (`drutil status`: no media). Not related to the clock (*inference*).
- Load test at 2.0 GHz: see 18.1.

### 18.1 Load test at 2.006 GHz (*verified*, 21:54:39–22:04:39, `tools/logs/load-test-2.0-20261230-2154.log`)

Same test as §14.5 (two MD5 loops over a 64 MB file, G5 Sensors every 30 s, user-approved).

| | 1.9 GHz (§14.5) | **2.006 GHz** |
|---|---|---|
| Passes, mismatches | 501 + 500, 0 | **527 + 527, 0** |
| CPU A diode, highest | 62.2 °C | 63.3 °C (3.5 min in) |
| CPU B diode, highest | 57.9 °C | 58.7 °C |
| CPU A diode, last 5 minutes | 59.7–60.5 °C | 60.5–61.4 °C |
| Power under load A / B | 69.3–71.7 / 58.5–59.5 W | 71.6–74.2 / 60.9–61.8 W |
| Fans intake/exhaust, highest A / B | 1105/1140, 1043/1075 rpm | 1139/1175, 1068/1101 rpm |
| U3 heatsink | 46.6 → 53.6 °C | 46.0 → 54.5 °C |

- 5.3 % more MD5 passes for 5.6 % more clock. Timed speed 2.01 GHz throughout. No hang, and SSH answered every time.
- Fan control held CPU A near its 63 °C target (one reading at 63.3 °C). The 65 °C limit was never reached, and power stayed far below the profile's 100 W.
- Limits as in §14.5: 10 minutes, integer/memory load only.

## 19. Plan: FPU and AltiVec stress test at 2.006 GHz (2026-12-30)

Why: MD5 (§14.5, §18.1) only loads the integer units and memory. Cinebench R10 runs on PowerPC (a dual 2.0 GHz PowerMac7,2 scores 1516 single / 2730 multi, socamx.com, *reported*), but it is a short renderer run that doesn't check its results, and its AltiVec use is undocumented. It fits better as a performance comparison afterwards.

Tool: `tools/g5-vburn.c` + `tools/g5-vburn.sh`, the Power Mac equivalent of Linpack/IntelBurnTest, built on the G5 with Xcode 2.5 (`/tmp/oc-vburn`, compiled without warnings):
- Alternates vecLib's `cblas_dgemm` (double precision: both FPUs, fused multiply-add) and `cblas_sgemm` (single precision: AltiVec) on fixed 768 × 768 matrices.
- Every result is hashed and must equal the first one bit for bit. The first pass's hashes are logged as the reference, and both processes should log the same ones.
- One single-threaded process per CPU (`VECLIB_MAXIMUM_THREADS=1`); GFLOPS per pass are recorded too.
- 15 minutes; monitoring every 30 s with G5 Sensors (temperatures, power, fans, timed speed) plus the counts.
- Stop at once on any MISMATCH, a CPU diode ≥ 65 °C, or a lost SSH answer.
- Expect more power than with MD5. If a CPU nears the profile's 100 W, Mac OS X's own control may slew down; the timed speed would show that.

### 19.1 Result (*verified*, 22:12:40–22:27:40, `tools/logs/vburn-2.0-20261230-2212.log`)

- **2 561 DGEMM + 2 561 SGEMM passes per CPU, 0 mismatches.** Both processes logged the same reference hashes (DGEMM `950448c8`, SGEMM `7e15eb53`), so the test is deterministic across CPUs.
- Timed speed 2.01 GHz throughout; vecLib reached about 2.3–4.1 GFLOPS (double) and 2.9–9.3 GFLOPS (single) per CPU and pass.
- With Apple's fan control: CPU A peaked at **64.8 °C** (22:16), CPU B at 60.6 °C. Power was A 73–78 W, B 62–66 W, only slightly above the MD5 test.
- From 22:19 the CPU fans were held at about 3 000 rpm (minimum speed set in G5 Sensors), later 1 500 rpm. The CPUs settled at about 44 °C.
- **CPU A vs B:** at the same voltage (1.43/1.44 V) A drew 54.3 A and B 45.7 A (22:15). The 12 V input currents agree (8.7 / 7.0 A). The gap was about the same at idle (42.5 vs 33.2 A, §14.2), so it is static: leakage that differs from chip to chip. Cooling by ~20 °C lowered A by 4.3 W but B by only 1.8 W, so A has more of that temperature-dependent leakage (*inference*).

### 19.2 Power virus v1 (`tools/g5-pburn.c` as of commit `1202813`)

A register/L1-only loop that keeps every unit busy each cycle: 24 `fnmsub` chains (both FPUs), 12 `vnmsubfp` chains (AltiVec float), 2 `vperm` on L1 loads, an xorshift chain with L1 loads. Each chain runs x → 2 − x², so one wrong bit spreads; every pass restarts from the same seeds and must end in the same hash. The compiled loop is 57 instructions with no spills: about 14 cycles at 4 dispatched instructions per cycle, so the FPUs and the AltiVec float unit are ~86 % busy. Only to be run with the CPU fans raised first.

Run plan (approved 22:38): 5 minutes on both CPUs at 2.006 GHz, CPU fans held at 1 500 rpm by G5 Sensors (idle before: A 32.2 °C / 29.6 W, B 31.3 °C / 22.7 W). Monitoring every 10 s. Stop at once on any MISMATCH, a CPU diode ≥ 65 °C, a CPU at ≥ 100 W (the profile's `power-max`), or a lost SSH answer.

### 19.3 Result of the power virus (*verified*, 22:38:44–22:43:44, `tools/logs/pburn-2.0-20261230-2238.log`)

- **1 651 + 1 654 passes, 0 mismatches**; both CPUs logged the same reference hash. Timed speed 2.01 GHz throughout.
- Power: A 77.2–79.8 W (55–56 A), B 68.2–70.3 W (48–49 A), at 1.43/1.44 V. That is 1–2 W (A) and 4 W (B) more than the vecLib burn (§19.1) although the CPUs ran ~15 °C cooler (A max 49.3 °C, B 48.0 °C, fans 1 500 rpm).
- Throughput: an undisturbed pass reached 16.9 GFLOPS per CPU, i.e. **17.1 cycles per loop body**. The per-pass values in the log are lower because the monitor's own sampling (G5 Sensors times the CPU) interrupts one pass each time.
- Why it isn't more (analysis):
  - The 970 dispatches at most 4 instructions per cycle (plus a branch). The ideal is 2 FPU + 1 AltiVec float + 1 permute op every cycle: **12 cycles** for this loop's 24 `fnmsub` and 12 `vnmsubfp`. 17.1 cycles means the heavy units sit idle ~30 % of the time; the compiler's instruction order and the integer/load work take the slots.
  - **16 of 72 chains got stuck** at −2: under rounding, x → 2 − x² can hit 0 → 2 → −2, and −2 maps to itself. Those chains still execute, but with constant operands (less switching, less power). A constant slightly below 2 (e.g. 1.99) has no such absorbing value. Stuck chains still catch a flipped bit (it knocks them off −2).

---


### 19.4 Plan: power virus v2 and a RAM/bus test (run 22:56–23:17, results in 19.5 and 19.6)

**Power virus v2** (`tools/g5-pburn.c`, v1 is in git history):
- Fixes both findings of 19.3. The loop body is 12 dispatch groups of exactly `fnmsub`, `fnmsub`, `vnmsubfp`, `vperm`, written as inline assembly so the compiler can't reorder it. The compiled loop is verified to be those 48 instructions plus `bdnz`, with no spills.
- The constant is 1.99 instead of 2, so no chain can get stuck. The log now counts chains at a fixed point (expected 0).
- Target 12 cycles per body, about 24 GFLOPS per CPU (v1: 17.1 cycles, 16.9 GFLOPS).
- Run: 5 minutes on both CPUs, fans at 1 500 rpm, monitoring every 10 s. Stop on a mismatch, ≥ 65 °C, ≥ 100 W per CPU, or a lost SSH answer.

**RAM/bus test** (`tools/g5-mburn.c`, `tools/g5-mburn.sh`):
- Why: at 2.006 GHz the processor bus and the U3's CPU side run 11 % above stock. CPU power can't show this. Only the MD5 test moved much data over the bus, reading the same 64 MB file again and again; nothing has written and checked patterns across a large part of the RAM yet.
- Per pass on a buffer far larger than the 512 KB L2: write an address-dependent pattern, check it and write its complement (moving inversion), check the complement at random 128-byte lines (no prefetching; every access misses the L2 and opens a new DRAM row), check it again sequentially. The pattern changes every pass. All accesses are 16-byte AltiVec loads and stores.
- Run: 2 processes × 448 MB (free memory: 1.28 GB, page-outs 0), 15 minutes, monitoring every 30 s: errors, GB/s, CPU and U3 temperatures, page-outs. Stop on any error, ≥ 65 °C, lost SSH, or rising page-outs (the test would then measure the disk).
- A user-space test only covers the pages the system gives it; it checks the memory path at the overclock, it isn't a full DIMM test. For that, Memtest OS X in single-user mode.
- If either test reports errors, the next step is the same run at stock 1.8 GHz, to tell a test bug from an overclock error.

### 19.5 Result: power virus v2 (*verified*, 22:56:32–23:01:32, `tools/logs/pburn2-2.0-20261230-2256.log`)

- **1 799 + 1 800 passes, 0 mismatches**, same reference hash on both CPUs, 2.01 GHz throughout. Fans 1 500 rpm; CPU A max 47.4 °C, B 46.0 °C.
- **Less power than v1:** A 75.2–76.3 W, B 66.1–66.6 W (v1: 79.8 / 70.3 W).
- **Barely faster:** an undisturbed pass reached 18.0 GFLOPS, i.e. **16.0 cycles per body** instead of the targeted 12 (v1: 17.1). The FPUs do about 1.5 instead of 2 `fnmsub` per cycle.
- **15 of 72 chains still end at a fixed point.**
- Interpretation (*inference*, untested):
  - Power: v1 also kept both integer units and both load/store units (L1) busy. Dropping them cost more power than the slightly higher FPU rate added. For watts, keeping every kind of unit busy matters more than saturating the FPUs.
  - Speed: the 970 routes each dispatch slot to a fixed issue queue. If both `fnmsub` of a group land in the same FPU queue, only one FPU works per cycle. The slot-to-queue mapping hasn't been checked; a short single-CPU benchmark of a few orderings would show it.
  - Fixed points: single precision has only ~2²⁵ values in the range, so every chain ends in a cycle within a few thousand steps; some of those cycles have length 1. Changing 2 to 1.99 removed the −2 trap but not this. The double chains have enough states and don't settle within a pass.

### 19.6 Result: RAM/bus test (*verified*, 23:02:24–23:17:24, `tools/logs/mburn-2.0-20261230-2302.log`)

- **256 + 256 passes, 0 errors**, 2 × 448 MB (about 58 % of the RAM per pass), 0 page-outs, 364 MB stayed free.
- Each process checked about 560 GB of traffic (5 × 448 MB per pass: write, read + write, random lines, read) at 0.66–0.69 GB/s. The random-line phase dominates: every access misses the TLB and the L2.
- 2.01 GHz throughout. CPU A 74.7–75.6 W, B 64.8–66.2 W (the AltiVec pattern code keeps the CPUs busy between misses), CPU A max 49.3 °C at 1 500 rpm. U3 heatsink 49.2 → 52.4 °C.
- So the memory path at the overclock (processor buses at 1.0 GHz, U3, DDR400) showed no errors. Limits: user-space pages only, 15 minutes, the RAM as it is now (1.5 GB). Worth repeating after the upgrade to 8 × 1 GB.

---

## 20. Plan: power virus v3, then Mac OS X at 2.05 GHz (2026-12-30 23:20)

1. **Instruction-mix benchmark** (`tools/gen_vtest.py` → `tools/g5-vtest.c`): short loops of 12 dispatch groups in fixed orders, run on both CPUs for 12 s each while G5 Sensors reads the power. Round 1 finds which slots feed both FPUs (`FFVP`, `FVFP`, `FVPF`, `VFFP`, `FFFF`). Round 2 adds integer, load and store work to the best order and compares the watts.
2. **v3** = the mix with the most watts, with the self-check of v2 (same seeds, same hash every pass). 5 minutes at 2.006 GHz, abort rules as in 19.4.
3. **2.05 GHz:** restart into Open Firmware; `70-boot-2.05.of` checks stock, slews to `60 30` (2.048 GHz, bus 1.024 GHz, VCO 768 MHz), runs 10 timing loops (expected 931 ms), patches the same 8 properties to `6030`, 2 048 000 000 (`7a120000`) and 1 024 000 000 (`3d090000`), then `mac-boot`. In the ladder (§17) this step was exact; the clock stopped following only above ~2.06 GHz, so the margin is ~0.5 %.
4. **v3 for 10 minutes at 2.048 GHz**, same abort rules.

### 20.1 Result: instruction-mix benchmark (*verified*, 23:25–23:30, both CPUs, 2.006 GHz, fans 1 500 rpm)

Each loop is one assembly block with fixed registers (`tools/gen_vtest.py`), 12 dispatch groups per body, run 12 s per mix on both CPUs; power read after 9 s. Letters: F `fnmsub`, V `vnmsubfp`, P `vperm`, I `add`, L `lvx` (L1), S `stvx` (L1). Cycles per group from `hw.cpufrequency` (2.0 GHz).

| Mix (repeated) | Cycles/group | CPU A / B W | Note |
|---|---|---|---|
| `FFFF` | 2.10 | 70.0 / 60.4 | 1.9 `fnmsub` per cycle: both FPUs work |
| `FFVP` (v2), `FVFP` | 1.52 | 75.1 / 65.7 | |
| `FVPF`, `VFFP` | 2.12 | 72.7 / 63.2 | FPU ops in slots 0+3 or 1+2 are slower |
| `VVVV` / `PPPP` / `VPVP` | 4.33 / 4.79 / 2.45 | 73.3 / 67.5 / 74.3 | AltiVec float and permute each ~0.8–0.9 per cycle |
| `FFVI` | 1.15 | 76.0 / 66.2 | |
| `FFVL` / `FFLI` / `FVLI` | 1.41 / 1.32 / 1.42 | 76.1 / 74.7 / 77.5 | |
| `IILL` (no FP) | 1.41 | 76.7 / 66.9 | |
| `FFVS` / `FFLS` | 2.53 / 2.56 | 77.5 / 75.8 | Stores are slow but costly in power |
| `FFVP FFLI` | 1.16 | 80.5–80.9 / 71.0–71.5 | |
| `FFVI FFPL`, `FFVP FFLI FFVI`, `FFVL FFPI FFVI` | 1.15 | 79.1–80.0 / 69.0–69.9 | |
| **`FFVP FFLI FFVS`** | 1.34 | **85.1 / 74.9–75.4** | Highest: **v3** |
| `FFVS FFLI` / `FFVP FFLS` / 4-group mixes with a store | 1.35–1.58 | 82.6–84.7 / 72.6–74.9 | More stores don't add more |

- Temperatures rose from ~44 to ~50 °C over the rounds; at ~0.2 W/°C (§19.1) that explains at most ~1 W of the differences.
- `vnmsubfp` and `vperm` in the same group slow the group to ~1.5 cycles; spread over different groups they don't. The slot-to-queue details remain an inference.
- v3 (`tools/g5-pburn.c` + generated `tools/g5-pburn-loop.h`): pattern `FFVPFFLIFFVS`; the compiled loop is exactly those 48 instructions plus `bdnz`.

### 20.2 Result: power virus v3 at 2.006 GHz (*verified*, 23:32:04–23:37:04, `tools/logs/pburn3-2.0-20261230-2332.log`)

- **1 850 + 1 855 passes, 0 mismatches**, same reference hash on both CPUs, 2.01 GHz throughout. 11 of 72 chains end at a fixed point (v2: 15).
- **Power: CPU A 84.4–85.4 W (59–60 A), CPU B 74.3–75.7 W** at 1.43 V; v1 had 79.8 / 70.3 W. Fans 1 500 rpm, CPU A max 51.8 °C, B 50.4 °C.
- An undisturbed pass reached 14.2–15.1 GFLOPS (15.7 cycles per body of 48 instructions).

### 20.3 Result: Mac OS X 10.4.11 at 2.048 GHz (*verified*, `tools/logs/ofw-20261230-234007.log`)

- `70-boot-2.05.of` 23:40–23:43, straight from stock (`ff 40 32 …`, 1456 ms): slot `60304032`, pointer, `slew-high` → chip `ff 60 30 56 f1 30 f0 c0 30`; **10 loops at exactly 931 ms**; all 8 patches guarded against stock and read back (`6030` ×2, `7a120000` ×2, `3d090000` ×4); `mac-boot` 23:43:07, SSH answered 23:43:31.
- `sysctl`: `hw.cpufrequency` 2 048 000 000, `hw.busfrequency` 1 024 000 000. G5 Sensors (timed): cores **2.05 GHz**, bus 1.03 GHz, clock chip 256 MHz, ×8 and ×2.
- Idle 40 s after boot: CPU A 39.1 °C / 31.8 W, B 37.1 °C / 24.5 W.

### 20.4 Result: power virus v3 for 10 minutes at 2.048 GHz (*verified*, 23:44:34–23:54:34, `tools/logs/pburn3-2.05-20261230-2344.log`)

- **3 853 + 3 860 passes, 0 mismatches.** Both CPUs logged the same reference hash as at 2.006 GHz (`665823d96a8367d6`), so the results at 2.048 GHz are bit-identical to those at the lower clock.
- Timed speed 2.05 GHz throughout. **CPU A 84.2–87.3 W (61 A)**, max 53.0 °C; **CPU B 75–77 W**, max 51.6 °C; fans 1 500 rpm.
- Preliminary result with a real program at this clock: §24.

---

## 21. Plan: skip test, is ~2.06 GHz a real ceiling? (2026-12-30 23:55)

In the ladder (§17) the clock followed exactly up to `60 30` and stalled at ~2.06 GHz for `62 30`, reached one step at a time. What could cause that:

| Hypothesis | What the test shows |
|---|---|
| Register/bit problem | Already ruled out: the chip read back `62 30`; N has 7 bits and M 6, so nothing is truncated (byte 1 bit 7, PLL bypass, stays 0 for N < 0x80) |
| Slew not finished when timed | With a 10 s settle, `62 30` would reach 912 ms |
| CY28508 VCO tops out (~770 MHz) | ~2.06 GHz again for any encoding of a higher target; byte 0 bit 7 (LOCK) may read 0 |
| CPU PLL tops out | ~2.06 GHz again, while the chip still reports LOCK |
| No real ceiling | 2.15 GHz reached (~885 ms), or a freeze |

`80-skip-test.of` (RAM and chip only; the power button undoes everything):
1. Stock checks, timing words, `slew-init`.
2. From stock **straight to `65 30`** (2.155 GHz programmed, VCO 808 MHz), 3 s settle, registers incl. LOCK, 10 loops (range 850–1000 ms: accepts both outcomes).
3. **Same target as `54 28`** (2.151 GHz, VCO 806 MHz): a different N/M encoding.
4. **`62 30` with a 10 s settle**, 10 loops.
5. Back to `60 30` (2.048 GHz), 5 loops at 931 ms.

Then `81-boot-2.05-from-60.of` (patches, `mac-boot`) if Mac OS X at 2.05 GHz is wanted again.

### 21.1 Result: skip test (*verified*, 2026-12-31 00:00–00:04, `tools/logs/ofw-20261231-000038.log`)

| Step | Programmed | Chip read back | Loops (ms) | Real speed |
|---|---|---|---|---|
| stock | `40 32` | `ff 40 32 56 f1 …` | 1457 | 1.31 GHz |
| straight from stock | `65 30`, 2.155 GHz (VCO 808) | `ff 65 30 …`, LOCK 1 | 926–927 ×10 | **2.058 GHz** |
| other encoding | `54 28`, 2.151 GHz (VCO 806) | `ff 54 28 …`, LOCK 1 | 926–927 ×10 | **2.058 GHz** |
| 10 s settle | `62 30`, 2.091 GHz (VCO 784) | `ff 62 30 …`, LOCK 1 | 926–927 ×10 | **2.058 GHz** |
| back | `60 30`, 2.048 GHz | `ff 60 30 …` | 930–931 ×5 | 2.048 GHz |

- **The ceiling is real and the same every time: 2.058 GHz** (reference ~257 MHz, VCO ~772 MHz), whether reached step by step (§17) or in one jump, from 2.091 or 2.155 GHz programmed, with M `30` or `28`, after 3 s or 10 s.
- Not a register, rounding or slew-timing issue: the chip holds the written N/M exactly, and different N/M pairs for the same frequency stall at the same point.
- The chip reports LOCK in every case. With Smooth-Track this bit most likely means "the stepping reached the final N/M", not that the VCO is on frequency (*inference*). The whole system (CPU, processor bus, U3, telnet over Ethernet) kept working at the ceiling, which fits a clock chip whose VCO tops out near 772 MHz (14 % above its 675 MHz spec) better than a CPU PLL that has lost lock (*inference*).
- Running at the ceiling isn't useful: the chip would be at its VCO limit rather than regulated, so the speed would depend on temperature and voltage. `60 30` (2.048 GHz) stays the highest exact step.

### 21.2 Plan: request 2.3 GHz (2026-12-31 00:05)

`82-try-2.3.of` (from the chip at `60 30`): `6c 30` = 2.304 GHz programmed (VCO 864 MHz; N 0x6c keeps the bypass bit 0), 3 s settle, registers, 10 loops (range 780–1000 ms: 828 ms if real, ~926 at the ceiling), then back to `60 30`. Expected: the same ceiling. A freeze is possible; the power button returns everything to stock.

### 21.3 Result: 2.3 GHz requested (*verified*, 00:05–00:06, same log)

- `6c 30` (2.304 GHz programmed, VCO 864 MHz): chip read back `ff 6c 30 56 f1 30 f0 c0 30` (LOCK 1); **10 loops at exactly 926 ms = 2.06 GHz**. No freeze.
- Back to `60 30`: 931 ms ×5, chip `ff 60 30 …`.
- So every request from 2.09 to 2.30 GHz lands on the same ~2.06 GHz. On this board, with the chip at ÷3, that's the hard ceiling; only ÷2 (§7.1, §15) would bring the VCO back into a range where higher speeds are possible.

---

## 22. Plan: spread spectrum and charge pump (2026-12-31 00:15)

`90-ss-icp.of`, from the chip at `60 30` (2.048 GHz), RAM and chip only:
1. Baseline: registers `ff 60 30 56 f1 30 f0 c0 30`, 3 loops (931 ms).
2. **Spread spectrum off:** registers 0–1 = `bf 60` (§5.3 write path). `bf` clears only bit 6 (SS_ENABLE); bits 0–3 (REF and the three CPU clock outputs) stay on, bit 7 is the read-only LOCK. The datasheet calls enabling and disabling glitch-free. Then 10 loops. Expected: the same 931 ms (center spread keeps the average), but the VCO no longer swings ±0.25 % (to ~770 MHz, close to the ~772 MHz ceiling).
3. **Ceiling without spread spectrum:** `62 30`, 10 loops. Shows whether the ~2.058 GHz ceiling moves without the modulation.
4. **ICP tracking on** (register 8 = `b0`, the chip's power-up default; Apple sets `30`), 10 loops at `62 30`.
5. **2× charge pump** (register 2 bit 7: `62 b0` into registers 1–2, same N/M), 10 loops. The datasheet ties both options to the PLL's bandwidth and slew rate, not to the VCO's range, so no change in the ceiling is expected. Unlike spread spectrum, they aren't documented as glitch-free.
6. Restore: register 8 = `30`; back to `60 30` with `slew-high` (rewrites registers 1–2 as `60 30`); registers 0–1 = `ff 60` (spread spectrum on, as Apple sets it); 5 loops.

Stops on any unexpected register value or loop time; a freeze means the power button (full off/on restores the chip, §5.4).

### 22.1 Result (*verified*, 2026-12-31 00:15–00:19, `tools/logs/ofw-20261231-000038.log`)

| Step | Registers read back | Loops (ms) |
|---|---|---|
| baseline `60 30` | `ff 60 30 56 f1 30 f0 c0 30` | 930–931 ×3 |
| spread spectrum off | `bf 60 30 …` (LOCK 1, SS 0) | 930–931 ×10 |
| ceiling `62 30`, no SS | `bf 62 30 …` | 926–927 ×10 |
| + ICP tracking on | `bf 62 30 56 f1 30 f0 c0 b0` | 926–928 ×10 |
| + 2× charge pump | `bf 62 b0 56 f1 30 f0 c0 b0` | 926–927 ×10 |
| back to `60 30`, register 8 `30` | `bf 60 30 …` | 930–931 ×5 |
| spread spectrum on again | `ff 60 30 56 f1 30 f0 c0 30` | 930–931 ×10 |

- All writes landed exactly as intended, without a glitch or freeze.
- **None of them moves the ceiling:** 926–927 ms (2.058 GHz) with and without spread spectrum and with both charge-pump options. They change how the clock chip's PLL regulates, not how fast its VCO can go, which fits the clock chip's VCO maximum as the limit (*inference*).
- Spread spectrum off doesn't change the average speed at `60 30` (931 ms either way); it only removes the ±0.25 % swing. Kept on, as Apple sets it, since both ways were stable.

---

## 23. Plan: 2.05 GHz on every boot with nvramrc (installed 2026-12-31, §23.2)

Draft: `tools/nvramrc/g5-oc-2.05.nvramrc`, adapted from PowerPC74's `g5-oc-1.9.nvramrc`:
- Defines `oc-2.05`; `boot-command` = `oc-2.05 mac-boot` runs it before every boot, after the device tree exists.
- Patches the table entry **in place** (`ff95d4b4`: `58324032` → `60304032`), so `slew-init` points at it without moving the pointer. Then the same properties as `70-boot-2.05.of`: the full-speed bytes and the compare value (`5832` → `6030`), and clock/bus/config-bus frequency for **both** CPUs. Finally `slew-init` and `slew-high`.
- Every write checks the stock value first and is skipped with `oc skip` otherwise (another ROM, or already patched).

Steps (each only with approval):
1. **Test in Open Firmware:** type the definitions through the console, run `oc-2.05`, check: no `oc skip`, registers `ff 60 30 …`, loops 931 ms, the patched properties. Then `mac-boot` and check Mac OS X (`sysctl`, G5 Sensors).
2. **Install from Mac OS X** (Terminal on the G5; `sudo` asks for the admin password there): `nvram -p > ~/nvram-backup.txt`, then `sudo nvram nvramrc="$(cat g5-oc-2.05.nvramrc)"`, `sudo nvram "use-nvramrc?=true"`, `sudo nvram boot-command="oc-2.05 mac-boot"`.
3. **Verify after a restart:** 2 048 000 000 / 1 024 000 000 in `sysctl`, 2.05 GHz in G5 Sensors, then a v3 run.

Recovery: `sudo nvram "use-nvramrc?=false"` and `sudo nvram boot-command=mac-boot`; or at the `ok` prompt `setenv use-nvramrc? false`, `set-default boot-command`, `reset-all`; or Cmd-Option-P-R at the startup chime (also resets the startup disk choice).

Caveats: the PRAM battery is weak (§2); if NVRAM is lost, the Mac simply boots at stock. With `nvramrc` active, every boot runs at 2.05 GHz, also when the Mac is cold or the fans are at their defaults; the tests so far ran at 1 500 rpm minimum fan speed (§20.4).

### 23.1 Result: the nvramrc words tested in Open Firmware (*verified*, 00:21–00:24, `tools/logs/ofw-20261231-000038.log`)

`tools/scripts/95-test-nvramrc.of` typed the definitions of `g5-oc-2.05.nvramrc` (without comments) and ran `oc-2.05` from the chip at `60 30` via the slot:
- All definitions compiled (`0 ]`/`1 ]` compile prompts, back to `0 >` after `;`).
- Before: pointer `ff95d4bc`, table entry stock `58324032`. `oc-2.05` answered a clean `ok` (no `oc skip`).
- After: pointer `ff95d4b4` (recomputed by `slew-init`), table entry `60304032`, chip `ff 60 30 56 f1 30 f0 c0 30`; `platform-do-set-frequency-high` and `-get-frequency` end in `6030`; both CPUs `7a120000` / `3d090000` / `3d090000`; loops 930–931 ms.
- `mac-boot` 00:23:36, SSH 00:24:00: `sysctl` 2 048 000 000 / 1 024 000 000, G5 Sensors 2.05 GHz / 1.02 GHz / 256 MHz.
- NVRAM untouched: `use-nvramrc?` false, `boot-command` `mac-boot`. Installing is step 2 of §23.
- Install helpers: `tools/nvramrc/install.sh` (backs up `nvram -p`, stores the script without comment lines and indentation, sets `use-nvramrc?` and `boot-command`) and `uninstall.sh`. The stored text is identical to the tested definitions, 1 195 bytes (PowerPC74's 1 226 bytes fit on his G5); NVRAM holds ~910 bytes of settings now. Both run on the G5 in Terminal, where `sudo` asks for the admin password.

### 23.2 Result: installed, active after restart (*verified*, 2026-12-31 00:27–00:29)

- The user ran `install.sh` on the G5 (backup `~/nvram-backup-20261231-002717.txt`) and restarted. Mac OS X came up at **2.048 GHz** without the console: `sysctl` 2 048 000 000 / 1 024 000 000, `use-nvramrc?` true, `boot-command` `oc-2.05 mac-boot`. G5 Sensors showed 1.31 GHz at that moment: Mac OS X had slewed to Reduced while idle (`dps 1`); rated 2.05 GHz.
- **NVRAM use:** `nvramrc` is 1 195 bytes of text (1 204 with its name), plus ~50 bytes for the two settings. All Open Firmware settings together (`nvram -p`) went from 910 to 2 112 bytes.
- **NVRAM size:** the device node `nvram@0,fff04000` has `#bytes` `0x2000`: an **8 KB** image, kept in the Boot ROM flash at `fff04000` in a 16 KB region (the ROM's `nv` section, §15.1; most likely two 8 KB banks the flash driver alternates, *inference*).
- How the space is managed (detokenized ROM, *verified*): Open Firmware stores each setting as `name=value` plus a 0 byte in its partition (`add2part`); when the partition is full it grows into the free-space partition (`find-part-space`, `expand-part`) and otherwise reports "Insufficient free-space in nvram". The sizes of the other partitions (Classic PRAM, system data, free space) aren't visible from Mac OS X without root; reading the partition headers in Open Firmware (`fff04000` onwards, read-only) would give the exact free space.

---

## 24. Preliminary result: a real program at 2.05 GHz (2026-12-31)

**Preliminary:** one program, one day. Every speed will be tested again, one by one.

A code generator that always writes the same files for the same input (it unpacks a zip archive of 1.0 or 1.4 MB and writes 330,000 or 450,000 lines of C, 11 or 15 MB) was run again and again on the G5, in Mac OS X. The MD5 of all its files was compared with that from another machine. Same program, same input files, checked by MD5.

| `hw.cpufrequency` | Load | Runs | Wrong |
|---|---|---|---|
| 2 048 000 000 | both CPUs | 10 | **5** |
| 2 048 000 000 | one CPU | 12 | **2** |
| 1 800 000 000, after a restart at stock | both CPUs | 20 | **0** |

- 7 of 22 runs wrong at 2.05 GHz, none of 20 at stock (*verified*). The right runs at 2.05 GHz matched the other machine byte for byte.
- Nothing crashed. It showed because a compiler stumbled over a misspelled name in a generated file.
- What the errors look like: one wrong byte in 11 MB, `0x71` instead of `0x70`; in the file that didn't compile `0x75` instead of `0x74`. Both are the lowest bit of a byte. In the other four wrong runs of the first row all files were right and only their MD5 had been calculated wrong. The two of the second row weren't looked at.
- MD5 of one file in memory, 60 times with nothing else running: 0 wrong.
- The power virus had passed at the same clock (§20.4: 10 minutes, 0 mismatches).
- Limits: one program, and no temperatures were logged.

`tools/g5-repeat.sh` does this kind of test with programs that every Mac with Xcode has: gcc, gzip and bzip2. So far it has run at stock only, with 0 errors.

**Open:** the same test at every speed, 1.9 and 2.0 GHz included.

### 24.1 2.0 GHz nvramrc for the retest (2026-12-31 13:40)

- The user ran `uninstall.sh` and restarted: Mac OS X at stock (`sysctl` 1 800 000 000 / 900 000 000, `use-nvramrc?` false, `boot-command` `mac-boot`).
- New `tools/nvramrc/g5-oc-2.0.nvramrc` with the word `oc-2.0`: the same code as the 2.05 GHz script, with the values of the 2.0 GHz boot (`60-boot-2.0.of`, §18): table entry `5e 30 40 32`, Mac OS X's clock bytes `5e30`, `clock-frequency` `77359400`, `bus-frequency`/`config-bus-frequency` `3b9aca00` (reported 2.0/1.0 GHz; the chip gives 2.006/1.003 GHz). Stored without comments it is 1 194 bytes; checked with Tiger's `grep`/`sed` on the G5.
- `install.sh` now takes the speed: `sh install.sh 2.0` or `sh install.sh 2.05`.
- This script itself wasn't typed in Open Firmware first (unlike §23.1). It only changes the values, and 2.0 GHz booted from those values before (§18). If it doesn't boot: Cmd-Option-P-R.

### 24.2 Result: the real program at 2.0 GHz, 0 wrong (*verified*, 2026-12-31 13:54–14:19)

The user ran `install.sh 2.0` and restarted: `sysctl` 2 000 000 000 / 1 000 000 000, `boot-command` `oc-2.0 mac-boot`; G5 Sensors timed 2.01 GHz under load. Both tests below use `g5-repeat.sh` with the same program as in §24, on the G5, with the right results taken at stock; one job per CPU. Logs: `~/oc-logs/` on the G5, G5 Sensors every 30 s; fans at the 1 500 rpm minimum.

| Test (`g5-repeat.sh check …`) | Time | Results | Wrong | CPU A max | CPU B max |
|---|---|---|---|---|---|
| `work 600`: both translations (330,000 and 450,000 lines of C) and a floating-point program of the same project, two versions | 10 min | 47 (23 translations, 24 floating point) | **0** | 52.5 °C, 73.8 W | 48.9 °C, 63.6 W |
| `translate 600`: only the translations, the step that went wrong at 2.05 GHz (§24) | 10 min | 260 (130 per jar) | **0** | 47.9 °C, 74.0 W | 46.6 °C, 63.9 W |

- 283 translations at 2.0 GHz, all byte for byte right. At 2.05 GHz, 7 of 22 runs had been wrong (§24, without temperatures).
- U3 heatsink at most 52.8 °C.
- Monitoring note: Tiger's `ps -p PID` returns 0 even when the process is gone, so a loop "while the test runs" has to look for the PID in its output.
- **Next:** the same `translate 600` at 2.05 GHz, as a sanity check of §24 (with temperatures this time).

### 24.3 Result: the same test at 2.05 GHz, 4 wrong, always the same byte (*verified*, 2026-12-31 15:22–15:32)

The user ran `install.sh 2.05` and restarted: `sysctl` 2 048 000 000 / 1 024 000 000, G5 Sensors timed 2.05 GHz. Then `g5-repeat.sh check translate 600`, as in §24.2:

| `hw.cpufrequency` | Results | Wrong | CPU A max | CPU B max |
|---|---|---|---|---|
| 2 000 000 000 (§24.2) | 260 | **0** | 47.9 °C, 74.0 W | 46.6 °C, 63.9 W |
| 2 048 000 000 | 277 | **4** | 52.7 °C, 75.8 W | 50.2 °C, 65.4 W |

- The four wrong results, at 21, 57, 83 and 247 s: twice the 11 MB file at byte 7 392 039 (line 266 310), twice the 15 MB file at byte 10 010 874 (line 361 977). Nothing in the last six minutes.
- **Always the same place.** In both files the right byte there is `0x70` (`p`), the first letter of the same struct name in a cast (`sa0 = ((struct s_p…`), but in two different functions: one spot in each file. The `0x71` instead of `0x70` of §24 was at exactly this byte of the 11 MB file (*verified* afterwards by its position). What the byte had become in this run isn't known: `g5-repeat.sh` overwrote the wrong outputs then. It keeps them now, so the next one will show whether it is the same bit.
- So it doesn't look like random noise in memory: 5 of the 6 wrong bytes found so far (§24 and here) came from these two spots. But they aren't the only ones that go wrong at 2.05 GHz: the sixth, `0x75` instead of `0x74` in §24, was in another file, and at least four MD5 sums were wrong there as well. Both flips that are known set the lowest bit of a byte. Whether anything after the first wrong byte was wrong as well in these four outputs isn't known: only the first difference was looked for.
- Heat isn't ruled out. CPU A was warmest at the beginning (44.0 °C at the start, 52.7 °C after 30 s) and then cooled down to 48.8 °C. The errors came in the first four minutes, two of them at about 52 °C, and none in the cooler last six.
- 4 of 277 (1.4 %) is less than §24's 7 of 22; those runs did more (unpacking, MD5 of the files), and some of their errors were in the MD5 itself.
- 2.0 GHz: 0 of 283 translations so far. At 2.05 GHz's rate, about 4 would have been expected; 0 happens by chance with about 2 % probability (Poisson). That makes 2.0 GHz clearly better, not proven free of errors. With the second run it is less clear: §24.4.
- **Next:** back to 2.0 GHz and the longer run (`check translate 3600`).

### 24.4 Result: the same run again at 2.05 GHz with the wrong output kept, 1 wrong (*verified*, 2026-12-31 15:42–15:52)

`g5-repeat.sh check translate 600` as in §24.3, with the version that keeps wrong outputs:

| `hw.cpufrequency` 2 048 000 000 | Results | Wrong | CPU A | CPU B |
|---|---|---|---|---|
| §24.3 | 277 | **4** | 48.8–52.7 °C after 30 s | 47.2–50.2 °C |
| this run | 277 | **1** | 42.6–47.9 °C after 30 s | 41.2–47.0 °C |

- The wrong one, at 487 s: the 15 MB file, again at byte 10 010 874. The byte is `0x71` instead of `0x70`, so `s_q…` instead of `s_p…`. Compared with the right file on another machine, **it is the only wrong byte of 14 593 202, and one bit of it**.
- So the second spot shows the same flip that §24 had at the first one. All three flips that are known set the lowest bit: `0x70` → `0x71` twice, `0x74` → `0x75` once.
- All three wrong letters belong to names, which the translator writes letter by letter, each with a `vsnprintf` of its own. About a third of these files is written like that, so three out of three is a hint (about 3 % by chance), not more.
- Its buffers begin at the same addresses in every run (printed by a copy of it on the G5). The two spots are 47 and 95 bytes behind the beginning of a 4 KB page, but the third, of §24, is 3 372 behind. So the beginning of a page doesn't explain all of them.
- Heat: 1 error in this cooler run and 4 in the warmer one. That fits heat having a part in it, but five errors are too few to tell.
- Both runs together: 5 of 554 (0.9 %). At that rate 2.6 errors would have been expected in the 283 translations at 2.0 GHz, and none happens by chance with about 8 %. So these runs alone don't show that 2.0 GHz is better. An hour there makes about 1 560: at the rates of these two runs 6 to 22 errors would be expected.

### 24.5 Result: an hour at 2.0 GHz, 0 of 1 608 wrong (*verified*, 2026-12-31 16:08–17:08)

The user ran `install.sh 2.0` and restarted: `sysctl` 2 000 000 000 / 1 000 000 000, G5 Sensors timed 2.01 GHz in all 120 readings. Then `g5-repeat.sh check translate 3600`:

| `hw.cpufrequency` | Translations | Wrong | CPU A | CPU B max |
|---|---|---|---|---|
| 2 000 000 000, this run | 1 608 (804 per jar) | **0** | 45.4–48.6 °C after 2 min, 74.2 W | 47.2 °C, 64.1 W |
| 2 000 000 000, with §24.2 | 1 891 | **0** | | |
| 2 048 000 000 (§24.3, §24.4) | 554 | **5** | up to 52.7 °C | up to 50.2 °C |

- At the rate of 2.05 GHz, 14 or 15 wrong ones would have been expected in this hour. If both speeds were equally good, all five errors would have come in the 554 at 2.05 GHz by chance with about 0.06 %. So for this program 2.0 GHz is better than 2.05 GHz.
- Not proven free of errors: up to about 1 wrong in 630 translations would still fit 0 of 1 891 (95 %).
- **Temperature:** four of the five errors at 2.05 GHz came in a run of up to 52.7 °C, and this one stayed below 49 °C. Against the cooler run at 2.05 GHz alone (1 of 277, up to 47.9 °C) the difference could be chance (13 %). At 2.0 GHz and above 50 °C there are only the 23 translations of §24.2.
- U3 heatsink at most 52.0 °C, CPU A intake fan 1 325–1 502 rpm.
- The same test went on from 17:08 without an end, until it was stopped: §24.6.

### 24.6 Result: 11 hours at 2.0 GHz, 0 of 18 147 wrong (*verified*, 2026-12-31 to 2027-01-01)

The same test straight after §24.5, without a restart, as `g5-repeat.sh check translate 2592000`. It ran from 17:08:12 to 04:28:53 and was then stopped by hand; the last result came after 40 838 s (11 h 20 min 38 s):

| `hw.cpufrequency` | Translations | Wrong | CPU A | CPU B |
|---|---|---|---|---|
| 2 000 000 000, this run | 18 147 (9 074 and 9 073 per jar) | **0** | 46.7–50.0 °C after 2 min, 74.3 W | 45.3–48.3 °C after 2 min, 64.4 W |
| 2 000 000 000, with §24.2 and §24.5 | 20 038 | **0** | | |
| 2 048 000 000 (§24.3, §24.4) | 554 | **5** | up to 52.7 °C | up to 50.2 °C |

- At the rate of 2.05 GHz, about 164 wrong ones would have been expected in this run.
- Not proven free of errors: up to about 1 wrong in 6 700 translations would still fit 0 of 20 038 (95 %).
- **Temperature:** against the cooler run at 2.05 GHz alone (1 of 277, up to 47.9 °C) the difference would now be chance with about 1.4 % (13 % in §24.5), and this run was the warmer one of the two. So heat alone hardly explains it. Above 50 °C there are still only the 23 translations of §24.2 at 2.0 GHz.
- U3 heatsink at most 52.9 °C, CPU fans 1 283–1 505 rpm.
- **One odd reading:** G5 Sensors timed 2.01 GHz in 1 351 of 1 352 readings and 1.23 GHz in one, at 20:02:58. Power, voltages and translations per minute were the same before and after it. The program times about half a millisecond of work, and an interruption makes that look slower; most likely that was it, not proven.

### 24.7 Conclusion: 2.0 GHz is stable, 2.05 GHz is not (2027-01-01)

**2.0 GHz (2.006 GHz, bus 1.003 GHz) is the setting to use on this machine.** Everything below is *verified* on it:

| | 2.0 GHz | 2.05 GHz |
|---|---|---|
| Synthetic tests: MD5 load, FPU/AltiVec, power virus, RAM/bus (§18–§20) | 0 errors | 0 errors (power virus, §20.4) |
| The real program, translations checked byte for byte (§24–§24.6) | **0 of 20 038** in about 12 hours | **5 of 554** in 20 minutes, plus 7 of 22 runs in §24 |
| The real program, floating-point part (§24.2) | 0 of 24 | not run |

- The synthetic loops didn't find what the translator found: at 2.05 GHz single bits flip now and then (`0x70` → `0x71`, `0x74` → `0x75`), while the loops pass. A speed counts as stable here only after a long run of real programs.
- How sure: 0 of 20 038 still fits up to about 1 wrong in 6 700 (95 %). At the rate of 2.05 GHz about 180 would have been expected.
- **Conditions:** the CPU fans were held at 1 500 rpm by G5 Sensors (at the default curve they run slower), the CPUs stayed below 50.0 °C, the U3 below 53 °C. With Apple's fan curve the CPUs get warmer (its target is 63 °C, §14.3); 2.0 GHz ran the 10-minute MD5 load test up to 63.3 °C (§18), but not yet the long real-program test at that temperature. So: keep the fan minimum raised, or test that too.
- 1.9 GHz wasn't run with the real program; it is below 2.0 GHz, which passed (*inference*: at least as stable).
- One machine, one pair of 1.8 GHz CPUs. Others may need a lower speed.
- The G5 stays at 2.0 GHz (`install.sh 2.0`, `boot-command` `oc-2.0 mac-boot`).

## 25. Research: ÷2 through sleep, a reset, or hardware? (2027-01-02, read-only; audited, §25.7)

The question: can sleep (or anything else) switch the clock chip to ÷2 while no CPU runs, or does it need a hardware mod? And was §15's "the Boot ROM never sets it" complete? ROM images as in §15 (5.1.4 and 5.1.5f2); this machine's 5.1.5f0 isn't one of them.

### 25.1 The start-up code has an I²C driver; on the clock chip's bus it only reads (*verified*)

- `HWINIT`, its recovery copy (ROM offset `0x08000`) and the boot block each contain a driver for the Keywest-type I²C controllers. It addresses their byte lane through `r19`: `lis r19,0xf800; ori r19,r19,0x1003` for the U3 bus (the clock chip's bus), `0x80018000` for the K2 bus; registers at +0x00 mode, +0x10 control, +0x20 status, +0x30 interrupt, +0x50 address, +0x60 subaddress, +0x70 data. Entry points (5.1.5f2): U3 read `fff82c14` / `fff82e30`, U3 write `fff82c20`; boot block `fff03780` / `fff0399c` / `fff0378c`. The `f8001090`/`f80010a0` writes of §15.4 set its bit timing from the U3/memory clock (a 133–250 MHz table, or a fixed 200 MHz), not from the processor bus speed.
- Every branch into it, counted over the whole ROM (same in 5.1.4 and 5.1.5f2):

| Path | Calls | What they do |
|---|---|---|
| U3 bus, write | **0** (start-up code, its recovery copy, boot block) | — |
| U3 bus, read | 22 + 6 in the start-up code (the same in its recovery copy), 5 in the boot block | CPU card EEPROM `0xa0`: byte `0` (checked for `6f`), the reference clock (bytes `10–13`), multiplier and bus divider (byte `0d`); the memory modules' SPD (`0xa0 + 2 × slot`, port 1) |
| K2 bus, write | 3 in the start-up code (the same in its recovery copy) | Device `0x6a` (`deq@6a`, the audio equalizer) and a table; not the clock chip's bus |

- The earlier search (§15.4) looked for `0x1000`–`0x1070` and missed `0x1003`. The four `bctr` in the boot block and start-up code are return stubs (`mflr`/`mtctr`/`bctr`); there is no `bctrl` and no pointer to the write entries.
- In Forth, generic methods can write any register (§7 and §21 did so by hand). The CY28508 driver's own `write-clk-bytes` is called only by `set-frequency` (registers 1–2). No automatic path clears the divider.
- **Open question:** no code in these images writes registers 0 or 8, yet they read `ff` and `30` after every power-up, where the datasheet says `1f` (`9f` with LOCK) and `b0` (§5.2). Either this machine's 5.1.5f0 differs, another bus master writes them, or Apple's CY28508 has its own power-up values (*inference*). The last would make a version that powers up at ÷2 plausible.

### 25.2 The model variants differ only in the bus speed (*verified*)

The 2.0 GHz system config (`Q37high`, product `21c2` rev 0) and this machine's (`Q37med`, rev 1) differ in 7 bytes: the revision, the bus-speed word (1 000 000 000 vs 900 000 000 Hz) and the checksum. No clock-chip data.

### 25.3 Apple's sleep and wake functions for the clock chip (*verified*, detokenized)

| Function (device-tree property) | Flags | Chips | What it writes |
|---|---|---|---|
| `platform-do-clockspreading` | `0x90000000` = at init and at wake | CY28512 (two versions) | Read-modify-write of all 9 registers, `(old & mask) \| value`: spread spectrum and the CY28512's N/M pairs (bytes 5–8); register 4 mask `ff`, value `00`, so **the divider passes through unchanged** |
| `platform-do-initclock-pre-sleep` | `0x20000000` = before sleep | CY28512 | The same with other values; register 4 unchanged |
| `platform-do-clockspreading` | `0x90000000` | CY28508 | An 11-byte I²C write of `cy28508-defaults`: block header `00 09`, then `df 24 e9 48 e9 31 f0 50 30`. Byte 4 `e9` = **÷3**, set 0 at 0.90 GHz if selected. Not created on PowerMac7,2 (§15.4) |

- `finish-clock-generation` connects GPIO frequency select (`mac-io/gpio/frequency-gpio`, switching between two preset register sets) only for product IDs `3142`, `3143`, `1182`, `1183` and `1181` rev 2, other models that share this ROM code. PowerMac7,2 (`21c2`) always uses the CY28508's I²C slewing.
- So Apple's sleep and wake handling keeps the divider or forces ÷3. None of it sets ÷2.

### 25.4 Outside the ROM

- **Full sleep cuts the main supply.** Apple's Developer Note: "Full sleep: The main power supply is shut down. A trickle supply provides auxiliary power to the PCI slots and keeps the DRAM state preserved … All processors are powered off … All non-essential clocks in the system are suspended." So the clock chip most likely starts from its defaults at wake (*inference*; its supply isn't traced on a schematic).
- **Wake skips the start-up code** (*verified*): right after reset the boot block checks the U3's sleep flag (`f8000070` bit 0, at `fff00c0c`) and jumps to the wake vector at `0x80` before the start-up code and Forth run. Mac OS X put `0x100` there and called `ml_ppc_sleep()` ([xnu `cpu.c`](https://github.com/apple-oss-distributions/xnu/blob/xnu-792.25.20/osfmk/ppc/cpu.c#L408-L466), [`MacRISC4CPU.cpp`](https://github.com/apple-oss-distributions/AppleMacRISC4PE/blob/AppleMacRISC4PE-160.0.9/MacRISC4CPU.cpp#L528-L578), [`U3.cpp`](https://github.com/apple-oss-distributions/AppleMacRISC4PE/blob/AppleMacRISC4PE-160.0.9/U3.cpp#L377-L382)). After wake the slew loop sends its target again ([`PowerMac7_2_SlewCtrlLoop.cpp`](https://github.com/apple-oss-distributions/AppleMacRISC4PE/blob/AppleMacRISC4PE-160.0.9/IOPlatformPlugins/PowerMac7_2_PlatformPlugin/PowerMac7_2_SlewCtrlLoop.cpp#L127-L177)). Linux doesn't support sleep on this model.
- **No hardware reset:** "Control-Command-Eject: restart immediately (reset) … The key combinations are decoded in software and may not be available under some crashed conditions" (Developer Note). In Open Firmware the key combination runs the same `reset-all` (*reported* by the audit, §25.7). A frozen G5 can only be powered off.
- Mac OS X's CPU driver matches `cy28508` (PowerMac7,2) or a Pulsar (`pulsar-legacy-slewing` at `d2`, `pulsar` at `d4`; PowerMac7,3 and RackMac3,1 per Apple's comments) to synchronise the CPUs' timebases ([`MacRISC4CPU.cpp`](https://github.com/apple-oss-distributions/AppleMacRISC4PE/blob/AppleMacRISC4PE-160.0.9/MacRISC4CPU.cpp#L201-L228)). These ROM images know no Pulsar, and they include the 2.0 GHz variant (`Q37high`, §25.2).
- Platform-function flags: init `0x80000000`, terminate `0x40000000`, sleep `0x20000000`, wake `0x10000000`, on demand `0x08000000` ([`IOPlatformFunction.h`](https://github.com/apple-oss-distributions/AppleMacRISC4PE/blob/AppleMacRISC4PE-160.0.9/IOPlatformFunction.h#L74-L91)).
- CY28508: registers take their defaults at power-up; `CPU_STOP#` stops the CPU outputs while the rest of the chip runs.
- The later 970FX has a ×8/×12 PLL multiplier pin; the Developer Note gives 6 or 8 for this 970. No public dump of a 2003 dual 2.0 GHz board's clock node was found.

### 25.5 What this means

- **A 2003 dual 2.0 GHz can't get ÷2 from these Boot ROMs**, yet its table entry needs it. Most likely its clock chip differs: a CY28508 that powers up at ÷2 fits best, and this board's own non-datasheet power-up values (§25.1) make Apple-specific versions plausible (*inference*). Other possibilities: an earlier factory ROM, another bus master, or the entry never being used. Its `.clk-data` and the chip's marking would tell.
- **Sleep doesn't help.** In full sleep the main supply is off, so the chip most likely wakes with its defaults. Functions that run at sleep or wake run on a running CPU, and switching the divider under a running CPU steps its clock by 50 % at once, which froze this G5 (§7, run 2).
- **Freeze, then reset, isn't available.** A frozen G5 can only be powered off, which resets the chip. It would need a watchdog that resets without cutting power; whether K2's does is unverified. Even then, after a reset at ÷2 the CPUs would start on the set the chip selects, set 1 (`56 31`) = 2.70 GHz, and Open Firmware's `slew-low` writes `40 32` = 1.97 GHz at the low voltage. Both would have to be made safe first.
- **So ÷2 most likely needs hardware:** an I²C master of its own that writes register 4 before the CPUs start, or a clock chip that powers up at ÷2.
- **What ÷2 might show:** at 2.05 GHz the VCO runs at 768 MHz, 14 % above its spec and 0.5 % below the ~772 MHz where it stopped following (§21). If the bit flips there (§24.7) come from the clock chip rather than the CPUs, ÷2 (VCO 512 MHz) might remove them (*inference*). A cheaper check first: 2.05 GHz with spread spectrum off (`bf`, stable in §22.1), which removes the VCO's ±0.25 % swing.

### 25.6 Plan: does the chip keep its registers through `reset-all`? (needs approval)

Still useful: on the real 5.1.5f0 it shows whether anything at start-up writes registers 0 or 8 (§25.1), and whether a soft reset keeps the chip's registers.

- **Setup:** Open Firmware with the overclock off for the test (`auto-boot?` false), so nothing reprograms the chip after the reset.
- **Markers:** byte 3 `56` → `55` (set 1 at VCO 666 MHz, in spec: 1.78 GHz if ever selected), written with byte 4 unchanged (`f1 55 2 3 " write-clk-bytes"`); byte 0 `ff` → `bf` (spread spectrum off; glitch-free, tested in §22).
- **Fresh reads:** `.clk-data` dumps a buffer and ignores a failed read, so clear that buffer before each read; a failed read then shows zeros instead of old values.
- **Steps:** markers, fresh read, `reset-all`, stop in Open Firmware, fresh read. Afterwards power off (defaults) or write `56` and `ff` back, and restore `auto-boot?`.
- **Reading it:** `55` and `bf` → registers survive `reset-all`, and nothing at start-up writes byte 0 (so `ff` is the chip's own power-up value). `56` and `ff` → the chip was reset or lost power.
- **Not planned:** a sleep test. The chip can't be read after wake without a reboot or a Mac OS X I²C tool, and the Developer Note says the main supply is off.
- **Read-only extra:** dump the live 5.1.5f0 start-up code (`fff80030`–`fff84d30`) in Open Firmware and compare it with 5.1.5f2.

### 25.7 Audit (2027-01-02)

Two independent AI audits (GPT-6.3 Astra and Gemini 4 Neon), read-only against the same ROM images, tools and sources, checked this section.
- **Confirmed:** the driver, its entry points and the call counts on the U3 bus, the system-config difference, the sleep/wake functions and their masks, `cy28508-defaults`.
- **Corrected here:** the recovery copy mirrors the start-up code, not the boot block; the K2 writes; the bit-timing source; the CY28508/CY28512 details; the Pulsar citation (PowerMac7,3, timebase sync; no evidence for 2.0 GHz boards); "froze twice" (one of the two freezes in §7 was the divider); the reset idea (no hardware reset); sleep (main supply off); the marker (`57` would have put set 1 above the VCO spec); the test design; and the new open question about registers 0 and 8.
- Rechecked afterwards: the datasheet's power-up values, `deq@6a`, the wake check at `fff00c0c`, the Developer Note quotes.

### 25.8 Reported: how the Boot ROM is flashed (joevt, MacRumors, 2027-01-01)

In a reply to the MacRumors post, joevt (who has worked on Mac ROMs for 20+ years) wrote (*reported*):
- Flash only the main ROM image. The recovery ROM image stays as it is: it runs when the button is pressed for a ROM flash, so the main image can always be reflashed.
- The start part `fff00000`–`fff03f00` and the config block `fff03f00`–`fff04000` exist only once. If a patch there causes a problem, it takes an external flasher.
- `HwInit` is in both the recovery and the main image, so patching the main image's `HwInit` leaves the recovery image's alone. There is a separate NVRAM image for each.
- Tools: his OpenBIOSStuff repository (a detokenizer and `DumpMacRom.sh`); `openbios/fcode-utils` recently added `dump-mac-rom`. He asked for a 5.1.5f0 dump; he has 5.1.5f2.

For §25.5 this means a ROM route to ÷2 would patch the main image's start-up code only, with the recovery image as the way back.

## 26. The DDR memory controller: set by software, at start-up (2027-01-02, read-only)

The question: can the U3's DDR memory controller be controlled by software (memory clock, timings)? Sources: the start-up code of 5.1.5f2 (disassembled, as in §25), the Developer Note, Apple's `U3.cpp`/`U3.h`, Linux `uninorth.h`. Register names are ours; neither Apple's published sources nor Linux name these registers.

### 26.1 What the start-up code does (*verified*, 5.1.5f2)

| U3 register | What the start-up code writes | When |
|---|---|---|
| `f8000f60`: memory clock | Bits 12–15 pick the DDR clock from a table: 8 = 133.3, 9 = 150, 10 = 166.7, 11 = 183.3, **12 = 200**, 13 = 216.7, 14 = 233.3, 15 = 250 MHz (DDR266 to DDR500). If the clock isn't 200 MHz yet, the model allows DDR400 (system config byte `11` bit 3: set in `58` for the 1.8/2.0 GHz, clear in `50` for the 1.6) and every module's SPD cycle time is at most 5.0 ns, it sets a bit in `f8000f00` and writes `c100c13c` (200 MHz) (`fff83f04`–`fff83f94`) | Once, after reading the SPD and before the timings are set |
| `f8002050`: memory timings | tRCD (bits 0–2), tRP (3–5), tRAS (6–8), tRFC (10–13) in clock cycles, each from the slower module of a pair (SPD bytes 29, 27, 30, 42) divided by the clock period (`fff841f0`–`fff842f0`) | Once |
| `f80020f0`, `f8002600`–`f80027f0`, `f8002080`, `f80020e0`, `f8002190`, `f8002520` | `0x6a`, per-rank settings and others; meanings unknown | Once |

- The SPD bytes it reads include memory type (2), rows/columns/banks (3, 4, 5, 17), cycle time (9), refresh (12, expects `82`) and the four timings above. The CAS-latency byte (18) isn't read, so CAS latency is probably fixed by the ROM (*inference*).
- The Developer Note lists the same U3 with a 333 MHz (PC2700, 1.6 GHz model) or 400 MHz (PC3200) memory bus: the speed is a firmware choice, not different hardware.
- Mac OS X's `AppleU3` driver handles ECC reporting (U3 Heavy only), the HyperTransport link's speed and width, the DART and sleep. It has no function for memory clock or timings (*verified*, `U3.cpp`/`U3.h`).

### 26.2 What this means

- **Yes, but at start-up.** The memory clock and the timings are chosen by the Boot ROM's start-up code from the DIMMs' SPD and a per-model flag, then left alone.
- **Memory clock later: most likely not.** It's switched before memory is in use, like the CPU clock chip's divider before the CPUs start; changing it under running memory would need the DDR interface to resynchronise (*inference*). A different memory clock (e.g. 216.7 MHz) would need modified start-up code, i.e. a flashed ROM.
- **Timings later: unknown.** Some memory controllers accept new timings while running; whether the U3 does isn't known. Looser values would be low-risk, tighter ones could corrupt data.
- **The safe software route is the SPD:** the start-up code takes the slower module's values, so modules with faster SPD values get faster timings automatically.
- The memory clock has its own setting in the U3 (a table of absolute frequencies), so it most likely doesn't follow the CPU clock chip or the overclock (*inference*; not measured).

### 26.3 Read-only check (with the next Open Firmware session)

`f8000f60 l@ .`, `f8000f00 l@ .`, `f8002050 l@ .`, `f80020f0 l@ .`: the memory clock and timings as set on this machine, with the stock 1.5 GB. Reads only.

## 27. More than 8 GB on DDR1? (2027-01-02, read-only)

The question: DDR2 G5s have been run with far more memory than Apple's maximum; is that possible on this DDR1 PowerMac7,2?

### 27.1 What was done on DDR2 (*reported*, MacRumors thread, Nov 2022)

On a Power Mac G5 Quad (Late 2005, DDR2, 16 GB official), pc297 and sasho648 used 4 GB modules (2 GB official). The start-up code detected them, but Open Firmware's `/memory` description (`reg`, later `bank-sizes`, with 32-bit sizes) had to be rewritten by hand in Open Firmware, e.g. `" <hex>" encode-bytes " reg" property`; each 4 GB module was entered as `f0000000`. Result: 18 GB, then **26.5 GB**, running Linux and an R job of 16–20 GB. 8 GB modules (registered or parity) never worked: the G5 beeps at start-up.

### 27.2 This DDR1 board

- **Apple:** 8 GB maximum (8 × 1 GB). The Developer Note says the controller supports 64–512 Mbit chips, at most 16 chips per module, and "A[0–12] … make up a 13-bit multiplexed address bus". It contradicts itself: its Table 4-2 gives 512 Mbit chips a 14-bit row address, and it calls the largest module "2 GB using 512 Mbit devices", which would take 32 chips.
- **The start-up code** (*verified*, 5.1.5f2 `fff84788`, table at `fff847fc`) looks up SPD bytes 3, 4 and 17 (rows, columns, banks) in this table:

| Rows × columns, 4 banks | Rank size | Chips |
|---|---|---|
| 12×9, 12×10, 13×8, 13×9 | 64–128 MB | 128/256 Mbit |
| 13×10 | 256 MB | 256 Mbit ×8 |
| 13×11, 14×10 | 512 MB | 512 Mbit (the official 1 GB modules) |
| **14×11** | **1 GB** | **1 Gbit ×8** |

- So the start-up code **would accept a 2 GB module**: two ranks of eight 1 Gbit ×8 chips (16 chips, 14 rows, 11 columns). That allows **16 GB** in 8 slots at most (*inference*); nothing bigger is in the table, so 32 GB isn't possible on this board.
- **Unknown:** whether address line A13 reaches the slots (the Developer Note's "13-bit" sentence says no, its 14-row entries say yes); whether the U3's rank decoding and the rest of the start-up code handle 1 GB ranks and more than 8 GB; whether Open Firmware's `/memory` needs the same hand edit as on DDR2. No report of 2 GB DDR1 modules in a PowerMac7,2 or 7,3 was found.
- **A test would need:** one matched pair of PC3200 unbuffered non-ECC modules, 2 GB each, dual rank, 16 chips of 1 Gbit (128M × 8), SPD 14 rows / 11 columns / 4 banks. Modules with 32 chips (512 Mbit ×4 or stacked) exceed the 16-chip limit. If the G5 beeps at start-up, it refused them (*inference*: no harm). `dev /memory .properties` in Open Firmware shows what it detected.

## 28. Plan: what to read and test next on the G5 (2027-01-02)

Now: Mac OS X at 2.0 GHz through the nvramrc (`boot-command` `oc-2.0 mac-boot`, `auto-boot?` true). Each write needs approval as before; reads are listed so they can be done in one go.

### Session A: Open Firmware, reads, then the retention test (about 1 hour, at the machine)

Start: hold the power button until the Mac is off (the clock chip starts from its power-up values), switch on with Command-Option-O-F held, type the telnet line at `0 >`.

| # | What | Kind | Answers |
|---|---|---|---|
| A1 | Clock chip, fresh read (buffer cleared first) | read | Registers 0 and 8 straight after a cold start (§25.1) |
| A2 | U3: `f8000f00`, `f8000f60`, `f8002050`, `f80020f0`, `f8002080`, `f80020e0`, `f8002190`, `f8002520`, `f8002600`–`f80027f0` | read | Memory clock and timings (§26.3) |
| A3 | `dev /memory .properties`; the CPU card EEPROM node (`cpuid@a0`) | read | How memory is described (§27); the CPU's reference clock and multiplier bytes (§15.3) |
| A4 | Checksums of the live ROM's parts (boot block, start-up code, Open Firmware image), compared with 5.1.4 and 5.1.5f2; dump of the start-up code `fff80030`–`fff84d30` | read | Whether 5.1.5f0 differs where it matters (§25) |
| A5 | Dump of the whole 1 MB ROM | read | joevt's request (§25.8). What's shared leaves out the NVRAM (`fff04000`–`fff07fff`) and is checked for the serial number |
| A6 | Retention test (§25.6): `setenv auto-boot? false`; markers byte 3 → `55`, byte 0 → `bf`; fresh read; `reset-all`; telnet line again; fresh read; restore and `setenv auto-boot? true` | write (markers within spec) | Do the registers survive `reset-all`; does anything at start-up write register 0 |

End: power off (chip back to its defaults) and start normally, at 2.0 GHz through the nvramrc; or go on with session C.

A5 is about 65 000 lines of hex over telnet. The alternative is `/dev/mem` in Mac OS X (it exists, readable by root only, so it needs your password; whether it maps the ROM is untested).

### Session B: dropped

A long run at Apple's own fan curve was dropped (decision 2027-01-02): the 11-hour run (§24.6) stands, and §24.7's condition (fans held at 1 500 rpm) stays as stated. A test started at 14:34 was stopped after about a minute.

### Session C: 2.05 GHz with spread spectrum off (about 1.5 hours)

C1: from Open Firmware, the 2.05 GHz boot (`70-boot-2.05.of`) plus register 0 = `bf` before `mac-boot`; then `check translate 1800`. At the earlier rate (5 of 554) about 7 or 8 wrong results are expected in 30 minutes (about 830 translations), and none at all would happen by chance with about 0.06 %; none would point to the VCO's ±0.25 % swing as the cause (§25.5). No real work on the G5 meanwhile; a normal restart returns to 2.0 GHz. Can follow session A directly.

### Later (needs hardware or a decision)

- RAM: 8 × 1 GB, then `g5-mburn` and `dev /memory`; 2 GB DDR1 modules (§27.2) need buying.
- ÷2: the hardware route or a ROM patch (§25.5, §25.8), each a plan of its own.
- G5 Sensors: build `b8b6220` on the G5.
- Reply to joevt with the dump (A5).

### Prepared beforehand, without the G5

Open Firmware scripts for A1–A4 and A6 (`96-read-state.of`, `97-retention.of`) with a checksum word and a buffer-clearing read; the same checksums computed locally for 5.1.4 and 5.1.5f2; `71-boot-2.05-ss-off.of` for C1.

## 29. Result: session A, Open Firmware reads and the retention test (2027-01-02, *verified*)

Cold start (Shut Down, then Command-Option-O-F), 1.8 GHz, the 2.0 GHz nvramrc installed but not run. Scripts `96-read-state.of`, `97a-retention-markers.of`, `97b-retention-read.of`, `98-dump-rom.of`; logs `tools/logs/ofw-20270102-*` and `ofw-hold-20270102-*`.

### 29.1 Clock chip and U3 (A1, A2)

- Clock chip after a cold start, fresh read: `ff 40 32 56 f1 30 f0 c0 30`. `.clk-data` dumps a buffer at `ff95d069` and ignores a failed read; it was cleared first (`00 … 00`), so this is a real read. (`my-clock-data`, `ff95e4d0`, is a different buffer.)
- U3 (§26): memory clock `f8000f60` = `2100c13c`, i.e. 200 MHz (DDR400). Timings `f8002050` = `4a6b2000`: tRCD 3, tRP 3, tRAS 8, tRFC 14 clocks (15/15/40/70 ns). Others: `f8000000` = `b3`, `f8000f00` = `1203ad`, `f80020f0` = `3a`, `f8002080` = `0`, `f80020e0` = `80000000`, `f8002190` = `a8000000`, `f8002520` = `08c2308c`; the 32 registers at `f8002600`–`f80027f0` alternate `3b8ee0e0` with per-rank values.

### 29.2 Memory and CPU cards (A3)

- `/memory@0,0`: three 512 MB ranks (1.5 GB), `bank-sizes` `20000000 0 20000000 20000000`, all modules `PC3200U-30330`; `dimm-info` holds each module's SPD.
- `cpuid@a0`/`@a2` (CPU card EEPROMs): byte `0d` = `82` (×8, bus ÷2) and bytes `10–13` = `0d693a40` = 225 000 000 Hz, the reference clock, as the start-up code reads them (§15.3, §25.1). They also hold the cards' serial numbers (not copied here).

### 29.3 The live Boot ROM, 5.1.5f0 (A4, A5)

- Open Firmware doesn't map the Boot ROM for ordinary reads: `fff00000 l@` and `fef00000 l@` give "Invalid memory access" (harmless). The root node's `map-in` (one address cell) maps it 1:1: `fff00000 100000 " map-in" <root> $call-method`.
- `/rom@0,ff800000/boot-rom@fff00000`: "Apple PowerMac7,2 5.1.5f0 BootROM built on 02/16/04 at 13:01:10". Its `info` property lists each part with a checksum that is also the part's last four bytes (recovery `89bce0ea`, main `e2a0d097`, config `e037303f`, start part `1009880e`).
- Full dump over telnet, without the NVRAM (`fff04000`–`fff07fff`): about 35 minutes of `dump` text. Every part matches the 32-bit word sum Open Firmware computed itself on the ROM (start `2da25880`, config `8bb36746`, recovery `014888b2`, main `69e9522b`); no byte missing, no duplicate disagreeing. Once the output stalled: Open Firmware's pager ("More [<space>,<cr>,q,a]") held its prompt back until the next key; answering `a` turns paging off.
- **5.1.5f0's start-up code is 5.1.4's** except for 33 bytes in a data table at `fff846b8` (memory settings; `f80020f0` = `3a` comes from it); the boot block differs only in version bytes. The I²C driver and its calls are the same: **0 writes on the clock chip's bus**, 22 + 6 + 5 reads, 3 K2 writes (§25.1 holds for this machine).
- The test area (`fff03fc0`) holds a serial number; a copy for sharing has it and the NVRAM blanked (kept locally, `research/`).

### 29.4 Retention through `reset-all` (A6, §25.6)

| | Register 0 | Register 3 | Register 4 |
|---|---|---|---|
| Before (cold start) | `ff` | `56` | `f1` |
| Markers written | `bf` (spread spectrum off) | `55` | `f1` |
| After `reset-all` | **`ff`** | **`55`** | `f1` |

- **The clock chip keeps its registers through `reset-all`**: the marker in register 3 survived, so the chip was neither reset nor without power.
- **Register 0 is written at reset or start-up:** spread spectrum was switched on again. So the original statement of §5.2 was right; no writer was found in the ROM analysis (§25.1, §25.7), so the path is still unknown.
- Before the reset Open Firmware wrote its NVRAM (`auto-boot?` false) to the flash: "erasing fff06000 of AMD part / flashing fff06000 of AMD part".
- Restored afterwards: registers back to `ff 40 32 56 f1 30 f0 c0 30`, `auto-boot?` true.

### 29.5 Registers 4 and 8, and how `reset-all` resets (*verified*)

- `see reset-all`: `: (reset-all) ff98e4d0 ^ff85.e9a0 sync-nvram ^ff86.0db4 begin _pmu-ihandle if " restart" _pmu-ihandle $call-method then 1f4 ms again ;`. It writes NVRAM, runs two native words (one with a device-node argument, one that calls `disable-alarms`; both are machine code, `see` can't show them), then asks the **PMU** to restart, every 500 ms until it does. The reset comes from the PMU, not the CPU.
- Second test (`97c-marker-reg4.of`, `97d-marker-reg4-read.of`): register 4 `f1` → `f2` (only set 1's M, within spec; the divider bit unchanged) and register 8 `30` → `b0`, then `reset-all`. Afterwards: **`f1` and `30`**, both rewritten.
- So at reset or start-up registers **0, 4 and 8** are written back (`ff`, `f1`, `30`), register 3 is not (§29.4). None of the native code does it: the start-up code's only write of 5 bytes from register 4 goes to `0x6a`, the audio equalizer (`fff83d7c`). The writer is in Open Firmware's start-up or in the native words before the reset; not found yet.
- `my-clock-data` (`ff95e4d0`) holds only `de ad be ef …`: not the source.

### 29.6 What it means for ÷2


The reset itself would allow it: it comes from the PMU and keeps most of the chip's registers. The idea was to send the PMU its restart first and switch the divider afterwards, so the frozen CPU gets reset anyway. But **register 4, with the divider, is written back to `f1` (÷3) at reset or start-up**, so ÷2 wouldn't survive, and the write back might even hit a CPU already running at ÷2. Unless that writer is found and can be avoided, the reset route is closed; ÷2 then needs hardware or a ROM patch (§25.5). **The writer is found: §30.**

## 30. The writer: the SPU microcontroller picks the clock preset (2027-01-02, read-only)

Analysis by GPT-6.3 Astra (xhigh) on the updater files, offline; the points marked *verified* were re-derived here with `tools/romx.py` (LZSS) and `research/div2-analysis/spu_img.py` (FCode literals → image, git-ignored).

- **A separate microcontroller sets the clock chip, before the PowerPC runs.** Both updaters carry an FCode driver `SPU.1.1.1f0` (5.1.4, offset `e5a14`) / `SPU.1.1.1f1` (5.1.5f2, `e5b4c`): LZSS, FCode checksums `82f7` / `adb2` (*verified*). It is the SPU flasher ("Current system has SPU version", "TO BE FLASHED!", `flash-spu-too`); its payload is 130 × 252 bytes of literals plus an 8-byte tail, exactly 32 KiB of MSP430 code for `8000–ffff`, reset vector `fffe` → `80d0` (*verified*). The driver is not in the live ROM (*verified*): the SPU keeps its own firmware.
- **The writer** (SPU Forth, direct-threaded, *verified*): `CLKSET ( N M R4 )` at `a9ee` = `d2 84 i2c!  swap d2 81 i2c!  d2 82 i2c!  30 d2 88 i2c!  delay`, so register 4, then N, M, then register 8 = `30`. A separate word writes register 0 (`0f` OR'd with a constant, per the analysis `70` → `7f`, read back `ff` with LOCK). **Register 3 is never written.** That is exactly what §29.4/§29.5 measured: 0, 4, 8 rewritten, 3 kept.
- **The presets** (*verified*, CPU = 8 × output): ÷3 `f1`: `37 31`, `29 23`, `43 31`, `4a 31`, `4b 30` (1.6 GHz), **`58 32` (1.8 GHz)**; ÷2 `b1`: **`45 35` (2.000 GHz)**, `4c 31`, `52 31`, `55 31`.
- **The choice** is a case on a 16-bit frequency value (× 65536 Hz): `beb` (200 MHz) → 1.6 GHz, **`d69` (225 MHz) → `58 32 f1`**, **`ee6` (250 MHz) → `45 35 b1`, ÷2**, `11e1`/`1312`/`13d9` → the other ÷2 presets (*verified*). The value comes from the **CPU card's EEPROM bytes `10:11`** (ours: 225 MHz, §29.2) (*verified*) and is combined with the **board config in the ROM at `fff03f14`** (read there, *verified*); that the board value caps it is the analysis's reading (*inferred*, the arithmetic is not fully decoded).
- **The board configs** in the updater (*verified*): PowerMac7,2 ("Q37") has four, selected by the `sys-rev` byte at `fff03f13`:

  | Config | sys-rev | Bus at `fff03f14` |
  |---|---|---|
  | Q37high | 0 | `3b9aca00` = 1.0 GHz (dual 2.0) |
  | **Q37med (ours)** | **1** | **`35a4e900` = 900 MHz** |
  | Q37low | 2 | `2faf0800` = 800 MHz |
  | Q37A | 3 | `35a4e900` = 900 MHz |

  Our live ROM matches Q37med except build bytes.

**What it means:** Apple's dual 2.0 gets ÷2 because its board config says 1.0 GHz bus and its CPU EEPROMs say 250 MHz; the SPU then programs `45 35 b1` before the processors start. No patch of the main ROM image can change that first choice (the SPU reads the config area and the EEPROMs itself). A clean ÷2 at power-on would need **both** the board config (the ROM's config area, not the main image) **and** both CPU EEPROMs changed; the SPU also reads EEPROM `38:39` and sets the CPU voltage from it (per the analysis). **Not tested, not recommended** without a way to reprogram the ROM externally: a wrong config or EEPROM can leave the machine unable to start.

Still open: the cap arithmetic; whether Open Firmware's slew tables (main image) need the 2.0 row for ÷2.

**Installed SPU (*verified* on the G5, 2027-01-02):** `dev /spu .properties` shows `version 000111f0`, `adler32 26a74264`. The decoded 1.1.1f0 image stores exactly these at `fe00` (`0001 11f0`) and `ff00` (`26a7 4264`): the G5 runs the SPU firmware analysed above.

## 31. The "5 % slower CPU" that wasn't: code alignment in Open Firmware on the 970 (2027-01-02, *verified*)

**Summary.** Script 71 stopped at its first check because Open Firmware's timing loop took 5.3 % longer than in every earlier session. The CPU clock was fine. Apple's Open Firmware compiles Forth into PowerPC machine code. The same three-instruction loop costs **exactly one more CPU cycle per pass** unless the compiled word lands at a particular address modulo 32 bytes. On 2026-12-30/31 the timing word happened to land on a fast address; on 2027-01-02 it landed on a slow one. The scripts now place it on a fast address every time.

### 31.1 Symptom

Script 71 (§28 session C) times `oct1` (10⁸ passes of `do 1+ loop`) at stock. The chip read `ff 40 32 56 f1 30 f0 c0 30`, Open Firmware's reduced 1.311 GHz. The loop took **1534 ms**, against 1456–1457 ms in all sessions of 2026-12-30/31, so the script stopped before writing anything. The only hardware change since 2026-12-31 was a new PRAM battery, fitted on 2027-01-02, after all 2.0/2.05 GHz runs of §24.

### 31.2 Investigation, in order

| # | Hypothesis | Test (all read-only unless noted) | Result |
|---|---|---|---|
| 1 | One-off | Repeat 3× | 1533–1534 ms every time |
| 2 | Cache-line alignment of the loop | Same loop compiled at 4 positions 32 bytes apart (`body & 7f` = 10, 40, 70, 20) | 1533–1534 ms at each. *Misleading:* all four were at 0x00/0x10 mod 32 (see 31.4) |
| 3 | Clock chip not at stock, or stale read buffer | `ff95d069 9 erase`, then `.clk-data` | Stock; byte 2 bit 6 = 0: set 0 (`40 32`) drives the CPU |
| 4 | Timebase (`get-msecs`) wrong | 8,000 ms wait by `get-msecs`, timed by the Mac's clock | 8.0 s (8.20 s Enter→reply, ~0.2 s round trip): timebase right |
| 5 | The nvramrc changes start-up | `use-nvramrc?` false, `shut-down` (saves NVRAM), cold start, same loop (NVRAM write, approved) | 1533–1534 ms: not the nvramrc |
| 6 | Interrupt load (timer-driven OF drivers) | MSR `200b030` (EE on); loop with EE off: `hex msr@ dup 8000 invert and msr! oct1 swap msr!` | 1525 ms (−0.5 %); at 1.8 GHz 1110 vs 1114. Interrupts cost ~0.4 %, not 5 % |
| 7 | CPU clock really 5 % low | Dec-30 data: 1529 ms at `3d 32` (1.249 GHz), 1457 at `40 32`; today's 1534 "looks like" 1.25 GHz | Interim conclusion "CPU ~5 % slow": **wrong**, see 8 |
| 8 | Is it the loop or the clock? | Apple's `slew-init` + `slew-high` to stock `58 32` (1.802 GHz), then both loop forms (chip write, approved) | **Inline loop (typed at the prompt): 1059, 1058, 1058 ms**, the same as Dec 30 (1058). **Compiled `oct1`: 1114 ms.** After `slew-low` to `40 32`: inline 1457, `oct1` 1533. The clock is right; the compiled copy is slow |

### 31.3 Open Firmware compiles to PowerPC code (*verified*)

`' oy4 >body 40 dump` of `: oy4 get-msecs 0 5f5e100 0 do 1+ loop drop get-msecs swap - ;` (body `ff9f63b8`):

```
+00  4be63809  bl  ff859bc0   get-msecs
+04  4be52a65  bl  ff848e20   0
+08  4be501a1  bl  ff846560   (lit)
+0c  05f5e100               the literal, inline after the call
+10  4be52a59  bl  ff848e20   0
+14  4be50c4d  bl  ff847018   (do)
+18  48000010  b   +10        exit address of the loop, read by (do) (*inference*)
+1c  4be52bfd  bl  ff848fd0   1+          <- loop
+20  4be50ce1  bl  ff8470b8   (loop)
+24  4bfffff8  b   -8         back to +1c
+28  4be52671  bl  ff848a50   drop
+2c  4be637dd  bl  ff859bc0   get-msecs
+30  4be52749  bl  ff848b30   swap
+34  4be52e9d  bl  ff849288   -
+38  4be50070  b   ff846460   ; (tail jump to the exit routine)
```

`' get-msecs . ' 0 . ' 1+ . ' drop . ' swap . ' - .` printed exactly these targets: **an execution token is the word's machine-code address**, and a colon definition is a list of `bl`s (*subroutine threading*). Literals follow `bl (lit)` inline; `;` becomes a `b` to the exit routine. So a Forth loop's position in the dictionary is its position in the CPU's instruction stream.

### 31.4 The rule: body address modulo 32 (*measured*)

Same loop, compiled again and again, moving `here` between definitions (chip at `58 32`, 1.802 GHz):

| Word | Body address | Body mod 32 | Time |
|---|---|---|---|
| `oy` (loop at body+1c) | `ff9f5fb0`, `6510`, `6a70`, `6fd0` | 0x10 | 1113–1114 ms |
| | `ff9f6108`, `6668`, `6bc8`, `7128` | 0x08 | 1113–1115 ms |
| | `ff9f6260`, `67c0`, `6d20`, `7280` | 0x00 | 1113–1114 ms |
| | **`ff9f63b8`, `6918`, `6e78`, `73d8`** | **0x18** | **1058–1059 ms** |

And the scripts' own `oct0` (loop at body+18) after `here negate 1f and allot` plus 0–1c bytes (chip at `40 32`):

| Extra bytes | Body | mod 32 | `oct1` |
|---|---|---|---|
| 0 | `ff9f7438` | **0x18** | **1456 ms** |
| 4, 8 | `ff9f74e0`, `7580` | 0x00 | 1533 ms |
| c, 10 | `ff9f7628`, `76c8` | 0x08 | 1533 ms |
| 14, 18 | `ff9f7770`, `7830` | 0x10 | 1533–1534 ms |
| 1c | `ff9f78f8` | **0x18** | **1456 ms** |

- Bodies are 8-byte aligned, so there are four positions per 32 bytes; only 0x18 is fast, for both words. The same 32-byte period holds across 0x80 and 0x100 steps.
- **The penalty is one cycle per pass at both speeds:** 1058 → 1114 ms at 1.802 GHz (19.07 → 20.07 cycles per pass); 1457 → 1534 ms at 1.311 GHz (19.1 → 20.1). So it scales with the clock, as a cycle count must.
- Why the 970 charges that cycle is **not determined**. Known background: the 970 fetches 32-byte aligned blocks and forms dispatch groups around taken branches; each pass here has three taken branches plus two `blr`s into the kernel's `1+` and `(loop)`. The fast position is the same body offset for both words although their loops start 4 bytes apart, so a simple "loop crosses a 32-byte boundary" rule does not fit. Performance counters (PMCs) could show which stall it is.
- 2026-12-30/31 were fast by chance (1 in 4). Where `oct0` lands depends on everything compiled before it in that boot: nvramrc words, the script's `value`s, hand-typed lines. The inline form (compiled by the interpreter into its own buffer) was fast in both sessions.

### 31.5 Consequences and fix

- **The clock and all earlier results are fine:** at 1.8 GHz the inline loop gives 1058 ms as on Dec 30, and the Dec-30 `oct1` values equal the inline values. The ladder (§20–22) and the 2.0/2.05 GHz boots used fast-aligned timing. The PRAM battery has nothing to do with it.
- **Fix (`tools/gen_ladder.py`, scripts 50, 70, 71, 80):** `here negate 1f and allot` before `: oct0` aligns the header to 32 bytes; a four-letter name then always puts the body at 0x18. A new check `' oct0 >body 1f and .` must print `18`. Tested live after a deliberate `13 allot`: `18`, then 1456, 1456 ms.
- **Lesson for the timing method:** on the 970, a compiled Forth loop is a cycle-exact meter only at a fixed code alignment. Compare speeds with the same word at the same alignment, or with the inline form.
- Side result: interrupts in Open Firmware (EE on) cost ~0.4 % of the CPU during the loop.
- Restored afterwards: chip `40 32` (Apple's `slew-low`), `use-nvramrc?` true (saved with `sync-nvram`), `boot-command` `oc-2.0 mac-boot`.

## 32. Result: session C, 2.05 GHz without spread spectrum (2027-01-02, *measured*)

**Setup.** Script 71 from a cold start: stock check 1457 ms (with the §31 fix), Apple's `slew-high` to `60 30`, 10 loops at 931 ms, the 8 property patches, then register 0 = `bf`. Read-back `bf 60 30 56 f1 30 f0 c0 30` (LOCK, spread spectrum off), 3 loops at 931 ms, `mac-boot`. Tiger: `hw.cpufrequency` 2048000000, `hw.busfrequency` 1024000000. G5 Sensors running (CPU fans 1500 rpm minimum, as in §24), `sh ~/oc-logs/start.sh translate 1800 2.05-ssoff` with a guard that stopped only at 65 °C. Core voltage 1.43/1.44 V under load, 74/64 W.

**Result: 819 results, 3 wrong**, the first after 27.5 min:

| Time | Output | Byte | Wrong | Right |
|---|---|---|---|---|
| 1650 s | translate-b1.7.3 | 10010874 | `0x71` | `0x70` (bit 0, the same byte as in §24) |
| 1655 s | translate-a1.2.6 | 10189243 | `0x77` | `0x73` (bit 2, new) |
| 1781 s | translate-b1.7.3 | 10010874 | `0x71` | `0x70` (g5-repeat's second worker) |

Wrong outputs kept on the G5 in `~/Desktop/g5-kit/stability/translate/wrong/20270102-183504`.

**Spread spectrum off vs on.** Overall 3/819 (0.37 %, 95 % CI 0.08–1.07 %) vs 5/554 (0.90 %, 0.29–2.09 %); Fisher's exact test p = 0.18 one-sided. No significant difference. The datasheet setting was ±0.25 % (center spread, 0.5 % total, linear, ~31 kHz at M = 48); the mean clock is the same either way (931 ms with and without).

**The errors follow temperature** (monitor log every ~30 s; *measured*, threshold chosen after the fact):

| Run | Time with CPU A ≥ 47.5 °C and U3 ≥ 50.9 °C | Errors then | Errors below |
|---|---|---|---|
| 2026-12-31 15:22, SS on (started warm, CPU A 52.7 °C) | 574 of 605 s, ~264 results | 4 | 0 |
| 2026-12-31 15:42, SS on | last 91 s, ~42 results | 1 | 0 |
| 2027-01-02 18:35, SS off (cold start) | last 241 s, ~110 results | 3 | 0 of ~709 |

- All 8 wrong results came in the hot ~30 % of the results; if errors didn't depend on temperature, that would happen by chance with p ≈ 7·10⁻⁵. Because the threshold was picked from this data, that number overstates the certainty; a planned test must confirm it.
- In the hot phase the rate is similar with and without spread spectrum (3 of ~110 vs 5 of ~306), so spread spectrum off gave no visible margin. Today's lower overall rate comes from 25 cool minutes after a cold start.
- CPU and U3 temperatures rise together here, so which one matters (the CPU cores, or the U3 and the 1.024 GHz processor bus) is open. The same bit of the same byte fails repeatedly, in both workers: a data/instruction-pattern-dependent timing path, not random noise (*inference*).
- **At 2.0 GHz the same temperatures are harmless:** its 11 h run (§24, fans at 1500 rpm as here) spent ~100 % of its monitor samples above the threshold (CPU A up to 50.0 °C, U3 up to 52.9 °C) with 0 of 18,147 wrong; the 1 h run 83 % (up to 48.6 / 52.0 °C), 0 of 1,608.

**Next (proposals, not done):** (1) 2.05 GHz with higher fan minimums so CPU A stays < 47 °C and U3 < 50 °C for 30 min: 0 errors expected if the threshold is real. (2) Separate CPU and U3: keep the CPU fans high and the backside (U3) fan low, then the reverse.

Afterwards the G5 stays at 2.048 GHz with spread spectrum off until the next restart; the nvramrc then boots 2.0 GHz again.

## 33. Result: hot CPUs with a cool U3, the CPUs are the culprit (2027-01-02, *measured*)

**Setup (the user's split test).** Same boot as §32 (2.048 GHz, spread spectrum off). G5 Sensors: the four CPU fans at Apple's default (300 rpm, Apple's loop raises them only near its target), the backside fan ("Back of the logic board", cools the U3) at 100 % = 3213 rpm. The card-slot fan reads 0 rpm because it is not connected (*verified with the user*). `start.sh translate 1800 2.05-cpuhot` plus the 65 °C guard; **stopped by hand at 267 s** (`stop.sh`) because about half of the results were wrong and the kernel runs on the same CPUs.

**Result: 116 results, 27 wrong.** Temperatures from the monitor (every ~30 s):

| From | CPU A / B | U3 | Power A / B | Core V A / B | Wrong in the next ~30 s |
|---|---|---|---|---|---|
| 0–150 s | 35 → 52 / 34 → 49 °C | 41 → 39.5 °C | 74 / 64 W | 1.43 / 1.44 | 0 |
| 151 s | 54.4 / 51.1 °C | 39.5 °C | 76 / 65 W | 1.43 / 1.44 | 4 |
| 181 s | 55.6 / 52.3 °C | 39.2 °C | 73 / 63 W | 1.43 / 1.44 | 4 |
| 211 s | 58.1 / 54.1 °C | 39.4 °C | 77 / 65 W | 1.43 / 1.44 | 10 |
| 242 s | 59.8 / 55.5 °C | 39.4 °C | 76 / 65 W | 1.43 / 1.44 | 9 |

- **The CPUs are the culprit:** with the U3 at 39 °C (12 °C cooler than during the §32 errors) the errors come anyway and grow steeply with CPU temperature, to about half of all results at CPU A 58–60 °C. A hot U3 is not needed.
- **Onset:** here the first error came at CPU A 54.4 °C; in §32 errors came from 47.6 °C, with the U3 at ≥ 50.9 °C. Whether the U3/bus shifts the onset, or the sensor reads differently with the backside fan at 100 %, is open: at the old rate only ~1 error was expected in this run's 48–54 °C window, so its 0 says little.
- **Signature:** all 37 wrong bytes (27 results) are single-bit flips **0 → 1**: bit 0 ×34, bit 2 ×2, bit 1 ×1, never 1 → 0. Text bytes `p`→`q`, `t`→`u`, `s`→`w`, `n`→`o`, `f`→`g`, `)`→`+`. The same positions recur (10010874, 7392039, 9542965, 8511870, 6930072, 10189243), and both g5-repeat workers produce them (5 kept outputs each). A repeatable, data-dependent timing path that starts failing as the CPU warms (*inference*), not random upsets.
- **CPU A** runs hotter and draws more power than CPU B (74–77 vs 63–65 W) at the same voltage.
- Wrong outputs kept on the G5 in `~/Desktop/g5-kit/stability/translate/wrong/20270102-191153`.

**What it means for 2.0 GHz (open):** 2.0 GHz was error-free up to CPU A 50.0 °C (§32, fans at 1500 rpm). Above that it is **untested**; with Apple's default fan curve the CPUs run toward ~60 °C, where 2.05 GHz fails heavily. A short, guarded ramp like this one at 2.0 GHz would show whether its margin reaches 60 °C. Until then: keep the G5 Sensors minimums (1500 rpm) when running at 2.0 GHz.

## Sources

The `research/` copies are kept locally and not published (third-party copyrighted material); links are given where available.

- Apple Boot ROM updaters (links from the MacRumors list [PowerPC Mac Firmware / Boot ROM Updates](https://forums.macrumors.com/threads/powerpc-mac-firmware-boot-rom-updates.2285855/), started by AphoticD): `https://download.info.apple.com/Mac_OS_X/061-0869.20031215.5g5G3/G5FirmwareUpdate.dmg`, `https://download.info.apple.com/Mac_OS_X/061-1469.20040927.MG5fW2/PMG5UniFWU5.1.5f2.dmg`; copies and extracted images in `research/rom/`
- CY28508 datasheet (Cypress 38-07534 Rev. \*F): `research/cy28508.pdf`
- Apple Power Mac G5 Developer Note, November 2003: `research/devnote-nov03.pdf`
- PowerPC74 (James Lyons), MacRumors [Overclocking the G5 CPU](https://forums.macrumors.com/threads/overclocking-the-g5-cpu.2363051/), page 12, post #284: write-up "Overclocking a Power Mac G5 1.6 GHz to 1.9 GHz" and `g5-oc-1.9.nvramrc` (the method this project ports): `research/writeup.txt`, `research/nvramrc/`
- Same thread: NethercraftMC5608 (Linux cpufreq driver slews the `i2c-hwclock` on PowerMac7,2/7,3; PS3 reference-clock precedent by Nascar1243 and Sage), Nullcaller (G5 clock, PLL and bus-slewing analysis), DearthnVader (bus clock sets the CPU speed; slewing), simie (thread starter, datasheet research), doscore (resistor-mod attempt): `research/posts.json`, `research/mr-p*.txt`
- Linux `pmac64-cpufreq.c` (Benjamin Herrenschmidt, Markus Demleitner): `research/linux-pmac64-cpufreq.c`
- EveryMac: Power Mac G5 1.8 DP and 2.0 DP (PCI-X): `research/everymac-*.txt`
