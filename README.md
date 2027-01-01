# g5-oc

**Overclocking a dual 1.8 GHz Power Mac G5 from Open Firmware, to 2.0 GHz.**
The CPU clock chip is reprogrammed in RAM through Apple's own slewing code,
then Mac OS X boots at the new speed. Nothing is flashed.

> [!WARNING]
> This runs the CPUs and the bus above their rating, and the clock chip's VCO
> about 11 % above its spec. It worked on one machine; yours may freeze or
> behave differently. Use at your own risk.

> [!NOTE]
> Every change lives in RAM and in the clock chip. Hold the power button until
> the Mac is off, and it starts at stock speed again.

## Results

My test machine is a PowerMac7,2 with two 1.8 GHz PowerPC 970 (130 nm),
Boot ROM 5.1.5f0 and Mac OS X 10.4.11.

| CPU | Bus | Open Firmware | Mac OS X | Stress tests (0 errors unless noted) |
| --- | --- | --- | --- | --- |
| 1.8 GHz | 900 MHz | stock | stock | |
| 1.9 GHz | 950 MHz | stable | boots | 10 min MD5, CPU max 62 °C |
| **2.0 GHz** | **1.0 GHz** | stable | boots | 10 min MD5, 15 min FPU/AltiVec, 15 min RAM/bus, power virus; the real program of §24: 0 of 307 runs wrong in 20 min ([details](FINDINGS.md#242-result-the-real-program-at-20-ghz-0-wrong-verified-2026-12-31-13541419)), then 0 of 1,608 in an hour ([details](FINDINGS.md#245-result-an-hour-at-20-ghz-0-of-1-608-wrong-verified-2026-12-31-16081708)) and 0 of 18,147 in 11 hours ([details](FINDINGS.md#246-result-11-hours-at-20-ghz-0-of-18-147-wrong-verified-2026-12-31-to-2027-01-01)) |
| **2.05 GHz** | **1.02 GHz** | stable | boots | 10 min power virus, CPU A 87 W, max 53 °C (fans at 1,500 rpm). Preliminary: 7 of 22 runs of a real program wrong, at stock 0 of 20 ([details](FINDINGS.md#24-preliminary-result-a-real-program-at-205-ghz-2026-12-31)). Retests: 5 of 554 wrong, always at the same byte of each file; at 2.0 GHz 0 of 260 ([details](FINDINGS.md#243-result-the-same-test-at-205-ghz-4-wrong-always-the-same-byte-verified-2026-12-31-15221532)) |

> [!NOTE]
> **Preliminary.** Every speed will be tested again, one by one, with real programs
> ([`tools/g5-repeat.sh`](tools/g5-repeat.sh)). Until then this table and the steps below
> stay as they are.

**2.06 GHz is the ceiling.** Asking the clock chip for anything from 2.09 to
2.3 GHz, step by step or in one jump, always lands on the same 2.06 GHz, most
likely because the chip's VCO tops out about 14 % above its spec. The chip's ÷2 divider would keep
the VCO in range, but it can't be used on this board: switching it while running
freezes the Mac, and the Boot ROM never sets it
([details](FINDINGS.md#15-boot-rom-analysis-is-there-a-2-path-2026-12-30-read-only)).

## How it works

- The CY28508 clock chip drives the CPUs: CPU = 8 × chip output, bus = CPU / 2.
- Open Firmware keeps a table of the chip's N/M values for full speed and for
  Reduced, and slews smoothly between them.
- The scripts point that table at a new entry in RAM, call Apple's
  `slew-high`, patch the speeds Mac OS X reads, and run `mac-boot`.

## Quick start

On the G5, enter Open Firmware (Cmd-Option-O-F) and type:

```
" enet:telnet,192.168.1.50" io
```

Use the G5's own IP address. Then, on another Mac, in two terminals:

```sh
python3 tools/ofw_console.py hold --host 192.168.1.50
python3 tools/ofw_console.py session --via
```

In the session: `%probe` once, then `%run tools/scripts/70-boot-2.05.of` (2.05 GHz),
or `50`, `51` to `55` and `60-boot-2.0.of` for 2.0 GHz in steps.
All speeds are preliminary, see [Results](#results).

To start at 2.0 or 2.05 GHz on every boot, install the `nvramrc` from Mac OS X with
[`tools/nvramrc/install.sh`](tools/nvramrc/) (`sh install.sh 2.0` or `sh install.sh 2.05`; `uninstall.sh` or Cmd-Option-P-R undoes it). In Open Firmware every write asks for `yes`. The scripts check the stock values first and stop
if anything differs; the addresses are for Boot ROM 5.1.5f0.

## Documentation

| Document | Contents |
| --- | --- |
| [FINDINGS.md](FINDINGS.md) | Everything measured: clock chip, Boot ROM, tests, open questions |
| [tools/README.md](tools/README.md) | The echo-checked Open Firmware console and the Boot ROM tools |
| [tools/scripts/](tools/scripts/) | Open Firmware scripts, numbered in the order they were used |
| [tools/](tools/) | Stress tests for Mac OS X: `g5-load-test.sh` (MD5), `g5-vburn` (FPU/AltiVec), `g5-pburn` (power virus), `g5-mburn` (RAM and processor bus), `g5-repeat.sh` (real programs, results compared) |

Temperatures, power and the real clock speed were read with
[G5 Sensors](https://github.com/Veemyu/G5-sensors).

## Thanks

This project stands on the MacRumors thread
[Overclocking the G5 CPU](https://forums.macrumors.com/threads/overclocking-the-g5-cpu.2363051/).
Kudos to:

- **PowerPC74** (James Lyons) for the first software overclock of a G5 in the
  thread: a 1.6 GHz PowerMac7,2 at 1.9 GHz by patching Open Firmware's clock
  table and device tree in RAM, over Open Firmware's telnet console. He found
  the CY28508 clock chip and shared a write-up and an `nvramrc` script
  ([page 12, post #284](https://forums.macrumors.com/threads/overclocking-the-g5-cpu.2363051/page-12)).
  This project ports his method to Boot ROM 5.1.5f0 and a dual 1.8.
- **NethercraftMC5608** for pointing to the Linux cpufreq driver, which changes
  the speed of the PowerMac7,2 by slewing its I²C clock chip, and to the PS3
  precedent of raising the reference clock (by Nascar1243 and Sage).
- **Nullcaller** for the deep dive into how the G5's clocks, PLLs and bus slewing
  work, which got the thread going again in 2025.
- **DearthnVader** for spotting early on that the bus clock sets the CPU speed,
  and that slewing switches between Reduced and full speed.
- **simie** for starting the thread in 2022 and digging through datasheets for
  over a year, and **doscore** for trying the resistor mod on a real board, which
  showed how risky the hardware route is.
- **AphoticD** and everyone keeping the MacRumors list
  [PowerPC Mac Firmware / Boot ROM Updates](https://forums.macrumors.com/threads/powerpc-mac-firmware-boot-rom-updates.2285855/),
  whose links led to Apple's Boot ROM images.
- Benjamin Herrenschmidt and Markus Demleitner for the Linux `pmac64-cpufreq`
  driver, a reference for how Apple slews the clock.

## License

MIT, see [LICENSE](LICENSE).
