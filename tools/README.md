# ofw_console: echo-verified Open Firmware console

Sends Forth lines to the G5's Open Firmware over telnet and makes sure every character arrived before Enter is pressed. Built for scripting hex values without typos.

Results of the sessions so far: [`../FINDINGS.md`](../FINDINGS.md).

Python 3 standard library only. Tested against a simulated firmware (`test_ofw_console.py`). **Not yet tested on the real G5**: the first session must run `%probe`.

## How it protects the input

| Risk | Protection |
|---|---|
| Wrong or missing character | Each line is typed **without** Enter. Open Firmware's line editor redraws its input buffer (CR, `ESC[nC`, `ESC[K`, as captured on this G5); the client renders that like a terminal and presses Enter only when the input line shows exactly `0 > <intended text>` with the cursor at the end. On a mismatch, unknown terminal codes or a timeout the line is erased with Ctrl-U (the erase is checked on screen too) and the client stops. **Enter is never sent for a line that isn't shown exactly.** |
| Unintended Enter | Enter is sent only by the verify step above. The pager is answered with a space, which is harmless if misdetected. |
| Typos in the script itself | Scripts are files you review, plus `lint`: printable ASCII only (no tabs, no "smart" quotes), max 70 characters per line, balanced `:` … `;` |
| Running a write by accident | Lines that execute `!`, `l!`, `w!`, `c!`, `fill`, `move`, `setenv`, `set-default(s)`, `reset-nvram`, `nvstore`, `$call-method`, `boot`, `mac-boot`, `reset-all`, `io` and similar need a `#! confirm <reason>` line, and at run time you must type `yes`. Words defined with such a body count as dangerous too |
| Line ran but failed | This firmware prints `ok` **even after errors** (seen: `ofwc-no-such-word, unknown word` then ` ok`). A clean line keeps its output on the input row (`0 > 1 2 + . 3  ok`); an error message gets rows of its own. So a reply must be one row ending in `ok` with an empty stack (or as declared). Lines with legitimately multi-row output (`.properties`, `dump`) need `#! multiline` and are checked against error texts (`unknown word`, `DEFAULT CATCH`, `underflow`; add more with `%error-pattern`). Optional `#! expect` / `#! reject` on the output. Anything else stops the script |
| Unknown firmware behaviour | `%probe` records on the real firmware how echo, Ctrl-U, errors and colon definitions look. Scripts and manual lines are refused without that calibration |

Everything sent and received is logged with timestamps in `logs/` (git-ignored). A readable transcript, as the G5 screen would show it, goes to `logs/ofw-<time>.screen.txt`: follow it with `tail -f` while a session runs.

## Use

1. **G5:** boot into Open Firmware (Cmd-Option-O-F) and type once, checking it on screen before Enter:

       " enet:telnet,192.168.1.50" io

   Use the G5's own address (for example the one Mac OS X got by DHCP); `192.168.1.50` is a placeholder. A typo here is harmless: an error or no connection, nothing is written. On a German keyboard Open Firmware most likely uses US positions: `"` is Shift+Ä, `:` is Shift+Ö. Afterwards the monitor freezes and goes black: input and output are now on telnet only (Open Firmware has no built-in mirroring). Use the live transcript instead.
2. **Mac**, two terminals:

       python3 tools/ofw_console.py hold --host 192.168.1.50
       python3 tools/ofw_console.py session --via

   **Open Firmware accepts one telnet connection per `io`:** after a client disconnects it no longer answers, and the keyboard doesn't reach the console either (seen on this G5, 2026-12-30). `hold` owns that one connection and stays running; sessions attach and detach freely (one at a time) and start from the replayed screen state. If `hold` ends, restart the G5 (hold the power button), enter Open Firmware again and retype the `io` line. `session --host …` connects directly, without `hold`.
3. First time: `%probe` (harmless lines only: `1 2 + .`, an unknown word, a test word defined in RAM). It writes `ofw-calibration.json`.
4. `%run tools/scripts/01-read-clock-state.of`. Read-only first run: CPU and clock-chip properties end up in the log.

When done, restart the G5, or send `" keyboard" input " screen" output` as the last line: the console returns to the monitor, so no `ok` comes back over telnet.

Commands in the session: `%probe`, `%lint FILE`, `%run FILE`, `%sync`, `%error-pattern REGEX`, `%help`, `%quit`. Other lines are sent to Open Firmware with the same echo check (calibration required).

Check scripts offline: `python3 tools/ofw_console.py lint SCRIPT...`
Run the tests: `cd tools && python3 -m unittest test_ofw_console`

## Script format

- One Forth line per line, max 70 characters. Leading and trailing spaces are dropped.
- Lines starting with `\ ` are comments and are not sent.
- Directives start with `#!` and apply to the **next** Forth line. They are not sent:

| Directive | Meaning |
|---|---|
| `#! expect REGEX` | Output must match (Python regex search) |
| `#! reject REGEX` | Output must not match, e.g. `#! reject oc skip` |
| `#! depth N` | Stack depth after the line (default 0) |
| `#! timeout SECONDS` | Response timeout (default 10) |
| `#! multiline` | Output may span several rows; error texts are still checked |
| `#! range LO HI` | Output must be one whole number from LO to HI (e.g. a timing loop in ms) |
| `#! confirm REASON` | Required before lines that write or reboot; asks for `yes` at run time |
| `#! note TEXT` | Printed and logged |

## Not covered

- Human typos in a script you approve: review and diff scripts before running.
- Serial transport (e.g. the K2 serial lines at the modem connector through a 3.3 V USB-UART such as the Flipper's USB-UART bridge): not implemented; the console only needs `send`/`recv`, so a serial transport can be added.

## Boot ROM analysis tools (offline, read-only)

Results: [`../FINDINGS.md`](../FINDINGS.md) §15.

    python3 tools/romx.py BootROMFirmware OUTDIR
    python3 tools/fcode_detok.py OUTDIR/main.bin slew-init get-n-m
    python3 tools/fcode_detok.py OUTDIR/main.bin --grep "write-clk-bytes"

- `romx.py` takes the `BootROMFirmware` file from an Apple G5 firmware updater and rebuilds the 1 MB ROM as the updater's Forth script would (`rom.bin`, system-config variants `sys-*.bin`). It also LZSS-decodes the main image (`main.bin`: native Forth kernel plus the FCode of all drivers).
- `fcode_detok.py` prints Forth definitions from `main.bin`. Token numbers restart between driver groups, so names are looked up per group. Kernel tokens are named from the native headers; unknown ones print as `fc:0xNNN`.

## Stress tests for Mac OS X (run on the G5)

Each one is self-checking and writes `/tmp/oc-<name>-<n>.count` and `.log`; the header of each `.sh` shows how to copy and start it. Results: [`../FINDINGS.md`](../FINDINGS.md) §14, §18, §19, §20.

| Tool | Load |
|---|---|
| `g5-load-test.sh` | Two MD5 loops over a 64 MB file |
| `g5-vburn.c` / `.sh` | vecLib DGEMM (FPU) and SGEMM (AltiVec) |
| `g5-pburn.c` / `.sh` + `g5-pburn-loop.h` | Power virus v3: both FPUs, AltiVec float and permute, integer, L1 loads and stores |
| `g5-mburn.c` / `.sh` | RAM, processor bus and L2: patterns, moving inversion, random lines |
| `g5-repeat.sh` | Real programs (gcc, gzip, bzip2 or your own) over and over on every CPU, their output compared with that at the stock clock |

`gen_vtest.py` generates the instruction-mix loops as fixed-register assembly: `g5-vtest.c` (the benchmark used to pick v3's mix; `g5-vtest NAME SECONDS ID`) and, with `--burn PATTERN`, `g5-pburn-loop.h`.

## nvramrc (2.0 or 2.05 GHz on every boot)

`nvramrc/g5-oc-2.0.nvramrc` and `g5-oc-2.05.nvramrc` define `oc-2.0` and `oc-2.05`, which `boot-command` runs before `mac-boot`; every write is guarded by the stock value. `nvramrc/install.sh 2.0|2.05` and `uninstall.sh` run on the G5 (Terminal; `sudo` asks for the password). `scripts/95-test-nvramrc.of` types the 2.05 GHz definitions in Open Firmware to test them first. Details: [`../FINDINGS.md`](../FINDINGS.md) §23, §24.1. 2.0 GHz is stable, 2.05 GHz gets results wrong: §24.7.


## Charts

`make_charts.py` draws the README charts into `../docs/images/` (a light and a dark SVG each, picked by GitHub's theme), with the numbers from `FINDINGS.md`: `python3 tools/make_charts.py` (needs matplotlib; `--preview DIR` also writes PNGs).
