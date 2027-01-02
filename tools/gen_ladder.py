#!/usr/bin/env python3
"""Generate the Open Firmware scripts for the clock ladder above 1.9 GHz (/3 only).

    python3 tools/gen_ladder.py        writes tools/scripts/50-*.of, 51-55, 61-65 (to 2.2 GHz),
                                       60-boot-2.0.of

Each step raises the full-speed N in the RAM slot by one (M stays 0x30), slews there
with Apple's slew-high, checks the chip and runs 60 timing loops (~1 minute).
"""
import os

XTAL = 14.31818 * 26.823
K_MS_GHZ = 1907.5            # timing loop: ms x GHz, from 1004.5 ms at 1.899 GHz
LOOPS = 60
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts")
CHIP = '" /u3@0,f8000000/i2c@f8001000/i2c-hwclock@d2"'


def ghz(n):
    return XTAL * n / 0x30 / 3 * 8 / 1000


def timing(label, n, count):
    ms = K_MS_GHZ / ghz(n)
    out = []
    for i in range(1, count + 1):
        out += [f"#! note {label} loop {i}/{count}, expect about {ms:.0f} ms",
                "#! timeout 30",
                f"#! range {round(ms * 0.98)} {round(ms * 1.02)}",
                "decimal oct1 . hex"]
    return out


def regs(n, why):
    return [f"#! confirm read the clock-chip registers ({why})", "#! multiline",
            f"#! expect ff {n:02x} 30 56 f1 30 f0 c0 30", f'" .clk-data" obc $call-method']


def setup():
    return [
        "\\ Ladder above 1.9 GHz, part 1: stock check, timing words, 1.899 GHz.",
        "\\ /3 only (no divider change); RAM and chip only: the power button",
        "\\ undoes everything. Run only after approval.",
        "hex",
        "#! confirm opens the clock-chip node (handle 'obc')",
        f"{CHIP} open-dev value obc",
        "#! expect ^[1-9a-f][0-9a-f]+$", "obc .",
        "#! confirm read: must be stock", "#! multiline",
        "#! expect ff 40 32 56 f1 30 f0 c0 30", '" .clk-data" obc $call-method',
        "#! expect ^ff95d4b4$", "ff95d728 l@ .",
        "#! expect ^deadbeef$", "ff95d4bc l@ .",
        "#! note timing words: 10^8 loop passes; a wrong count adds 10000 ms",
        # Open Firmware compiles to PowerPC code; on the 970 the loop costs one
        # cycle more per pass unless oct0's body sits at 0x18 mod 32 (FINDINGS §31).
        "here negate 1f and allot",
        ": oct0 0 5f5e100 0 do 1+ loop 5f5e100 <> 2710 and ;",
        ": oct1 get-msecs oct0 get-msecs rot - + ;",
        "#! expect ^18$", "' oct0 >body 1f and .",
        "#! note expect about 1457 ms (stock Reduced, 1.311 GHz)",
        "#! timeout 30", "#! range 1413 1501", "decimal oct1 . hex",
        "#! confirm Apple's slew-init (before re-pointing; it recomputes n-m-adr)",
        '" slew-init" obc $call-method',
        "#! confirm RAM: entry 59 30 40 32 (1.899 GHz) into slot ff95d4bc",
        "59304032 ff95d4bc l!",
        "#! expect ^59304032$", "ff95d4bc l@ .",
        "#! confirm RAM: point n-m-adr (ff95d728) at ff95d4bc",
        "ff95d4bc ff95d728 l!",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
        "#! confirm Apple's slew-high to 59 30 (1.899 GHz)",
        '" slew-high" obc $call-method',
    ] + regs(0x59, "1.899 GHz") + timing("1.899 GHz", 0x59, 5)


def step(k, n, prev=None, total=5):
    prev = n - 1 if prev is None else prev
    f, vco = ghz(n), XTAL * n / 0x30
    head = [
        f"\\ Ladder step {k}/{total}: N {n:02x} (M 30) = {f:.3f} GHz, VCO {vco:.0f} MHz"
        f" (+{(vco / 675 - 1) * 100:.1f} %),",
        f"\\ bus {f * 500:.0f} MHz. Then {LOOPS} timing loops (~1 minute). Needs",
        "\\ 50-ladder-1-setup.of in this Open Firmware session.",
        "hex",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
        f"#! expect ^{prev:02x}304032$", "ff95d4bc l@ .",
        f"#! confirm RAM: full-speed N in slot ff95d4bc {prev:02x} -> {n:02x}",
        f"{n:02x} ff95d4bc c!",
        f"#! expect ^{n:02x}304032$", "ff95d4bc l@ .",
        f"#! confirm Apple's slew-high to {n:02x} 30 ({f:.3f} GHz)",
        '" slew-high" obc $call-method',
    ]
    return (head + regs(n, f"{f:.3f} GHz") + timing(f"step {k} ({f:.3f} GHz)", n, LOOPS)
            + regs(n, "after the minute"))


def back(n, prev):
    f = ghz(n)
    return [
        f"\\ Slew back down from N {prev:02x} to the tested N {n:02x} ({f:.3f} GHz).",
        "hex",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
        f"#! expect ^{prev:02x}304032$", "ff95d4bc l@ .",
        f"#! confirm RAM: full-speed N in slot ff95d4bc {prev:02x} -> {n:02x}",
        f"{n:02x} ff95d4bc c!",
        f"#! expect ^{n:02x}304032$", "ff95d4bc l@ .",
        f"#! confirm Apple's slew-high down to {n:02x} 30 ({f:.3f} GHz)",
        '" slew-high" obc $call-method',
    ] + regs(n, f"{f:.3f} GHz") + timing(f"back at {f:.3f} GHz", n, 5)


def patch(label, prop, pkg, var, old, new, width="l"):
    get = "drop" if width == "l" else "+ 2 -"
    return ["#! depth 3", f'" {prop}" {pkg} get-package-property',
            "#! depth 2", "#! expect ^0$", ".", f"{get} value {var}",
            f"#! expect ^{old}$", f"{var} {width}@ .",
            f"#! confirm patch {label} {old} -> {new}", f"{new} {var} {width}!",
            f"#! expect ^{new}$", f"{var} {width}@ ."]


def boot(n, cpu=2000000000, bus=1000000000, head=None):
    f = ghz(n)
    out = head or [
        f"\\ Boot Mac OS X at {f:.3f} GHz (entry {n:02x} 30 40 32), after step 5 passed.",
        "\\ Reported as 2.0 GHz / 1.0 GHz bus, like Apple's dual 2.0 (real speed",
        f"\\ {f:.4f} GHz). RAM patches only; a restart or the power button undoes it.",
        "hex",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
        f"#! expect ^{n:02x}304032$", "ff95d4bc l@ .",
    ]
    out = out + regs(n, "before the patches") + [
        "#! depth 2", f"{CHIP} find-package",
        "#! depth 1", "#! expect ^(-1|ffffffff)$", ".", "value oc-hwp",
    ]
    out += patch("Mac OS X's full-speed clock bytes", "platform-do-set-frequency-high",
                 "oc-hwp", "oc-fhi", "5832", f"{n:02x}30", "w")
    out += patch("the full-speed compare value", "platform-do-get-frequency",
                 "oc-hwp", "oc-fgf", "5832", f"{n:02x}30", "w")
    for c in (0, 1):
        out += ["#! depth 2", f'" /cpus/@{c}" find-package',
                "#! depth 1", "#! expect ^(-1|ffffffff)$", ".", f"value oc-c{c}"]
        out += patch(f"/cpus/@{c} clock-frequency", "clock-frequency", f"oc-c{c}",
                     f"oc-c{c}cf", "6b49d200", f"{cpu:x}")
        out += patch(f"/cpus/@{c} bus-frequency", "bus-frequency", f"oc-c{c}",
                     f"oc-c{c}bf", "35a4e900", f"{bus:x}")
        out += patch(f"/cpus/@{c} config-bus-frequency", "config-bus-frequency",
                     f"oc-c{c}", f"oc-c{c}cb", "35a4e900", f"{bus:x}")
    out += timing(f"{f:.3f} GHz before boot", n, 1) + [
        "obc close-dev",
        "#! note mac-boot never answers 'ok': the client's timeout STOP here is expected",
        "#! timeout 20",
        f"#! confirm BOOT Mac OS X (mac-boot) at {f:.3f} GHz",
        "mac-boot",
    ]
    return out


def boot_direct(n, cpu, bus):
    """From stock in one go: checks, slot, slew-high, 10 loops, patches, mac-boot."""
    f = ghz(n)
    head = [l for l in setup() if not l.startswith("\\")]
    cut = head.index("59304032 ff95d4bc l!") - 1
    head = [
        f"\\ Boot Mac OS X at {f:.3f} GHz (entry {n:02x} 30 40 32) straight from stock:",
        f"\\ stock checks, slew-high to {n:02x} 30, 10 timing loops, the 8 property",
        f"\\ patches ({cpu} / {bus} Hz), mac-boot. RAM patches only.",
    ] + head[:cut] + [
        f"#! confirm RAM: entry {n:02x} 30 40 32 ({f:.3f} GHz) into slot ff95d4bc",
        f"{n:02x}304032 ff95d4bc l!",
        f"#! expect ^{n:02x}304032$", "ff95d4bc l@ .",
        "#! confirm RAM: point n-m-adr (ff95d728) at ff95d4bc",
        "ff95d4bc ff95d728 l!",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
        f"#! confirm Apple's slew-high to {n:02x} 30 ({f:.3f} GHz)",
        '" slew-high" obc $call-method',
    ] + regs(n, f"{f:.3f} GHz") + timing(f"{f:.3f} GHz", n, 10)
    return boot(n, cpu, bus, head)


def jump(entry, label, settle_ms, lo, hi, loops, chip, first=False):
    """Write a 4-byte entry into the slot, slew, wait, read the chip, time it."""
    point = [
        "#! confirm RAM: point n-m-adr (ff95d728) at ff95d4bc",
        "ff95d4bc ff95d728 l!",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
    ] if first else []
    return [
        f"#! confirm RAM: slot ff95d4bc = {entry} ({label})",
        f"{entry} ff95d4bc l!",
        f"#! expect ^{entry}$", "ff95d4bc l@ .",
    ] + point + [
        f"#! confirm Apple's slew-high to {entry[:2]} {entry[2:4]} ({label})",
        '" slew-high" obc $call-method',
        f"#! note settle {settle_ms} ms after the slew",
        "#! timeout 30",
        f"decimal {settle_ms} ms hex",
        "#! confirm read the clock-chip registers (byte 0 bit 7 = LOCK)",
        "#! multiline",
        f"#! expect {chip}",
        '" .clk-data" obc $call-method',
    ] + sum(([f"#! note {label} loop {i}/{loops}", "#! timeout 30", f"#! range {lo} {hi}",
              "decimal oct1 . hex"] for i in range(1, loops + 1)), []) + [
        "#! confirm read the clock-chip registers again",
        "#! multiline",
        f"#! expect {chip}",
        '" .clk-data" obc $call-method',
    ]


def skip_test():
    head = [l for l in setup() if not l.startswith("\\")]
    cut = head.index("59304032 ff95d4bc l!") - 1
    out = [
        "\\ Skip test: from stock straight to 65 30 (2.155 GHz programmed), then the",
        "\\ same target as 54 28, then 62 30 with a 10 s settle, then back to 60 30",
        "\\ (2.048 GHz). Wide timing ranges: the point is to see where the clock lands.",
    ] + head[:cut]
    out += jump("65304032", "N 65 M 30, 2.155 GHz programmed", 3000, 850, 1000, 10,
                "[7f]f 65 30 56 f1 30 f0 c0 30", first=True)
    out += jump("54284032", "N 54 M 28, 2.151 GHz programmed", 3000, 850, 1000, 10,
                "[7f]f 54 28 56 f1 30 f0 c0 30")
    out += jump("62304032", "N 62 M 30, 2.091 GHz programmed, long settle", 10000, 880, 960, 10,
                "[7f]f 62 30 56 f1 30 f0 c0 30")
    out += jump("60304032", "N 60 M 30, 2.048 GHz, back to the tested step", 3000, 913, 950, 5,
                "ff 60 30 56 f1 30 f0 c0 30")
    return out


def chip_write(bytes_, start, why, expect, lo, hi, loops, label):
    """Two-byte write at register `start` (bytes_ = (byte start, byte start+1)), check, time."""
    b0, b1 = bytes_
    return [
        f"#! confirm clock chip: registers {start}-{start + 1} = {b0} {b1} ({why})",
        f'{b1} {b0} 2 {start} " write-clk-bytes" obc $call-method',
        "#! confirm read the clock-chip registers",
        "#! multiline",
        f"#! expect {expect}",
        '" .clk-data" obc $call-method',
    ] + sum(([f"#! note {label} loop {i}/{loops}", "#! timeout 30", f"#! range {lo} {hi}",
              "decimal oct1 . hex"] for i in range(1, loops + 1)), [])


def ss_icp():
    out = [
        "\\ Spread spectrum off, then the ceiling without it, then the two",
        "\\ charge-pump options, then back to 60 30 with Apple's settings.",
        "\\ Needs the chip at 60 30 (after 80/82). Register 0 bf keeps the",
        "\\ REF and CPU outputs on (bits 0-3) and clears only spread spectrum.",
        "hex",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
        "#! expect ^60304032$", "ff95d4bc l@ .",
        "#! confirm read the clock-chip registers (baseline)",
        "#! multiline",
        "#! expect ff 60 30 56 f1 30 f0 c0 30",
        '" .clk-data" obc $call-method',
    ] + timing("60 30 baseline", 0x60, 3)
    out += chip_write(("bf", "60"), 0, "spread spectrum off", "[3b]f 60 30 56 f1 30 f0 c0 30",
                      913, 950, 10, "60 30 without spread spectrum")
    out += jump("62304032", "N 62 M 30, ceiling without spread spectrum", 3000, 880, 960, 10,
                "[3b]f 62 30 56 f1 30 f0 c0 30")
    out += chip_write(("c0", "b0"), 7, "ICP tracking on", "[3b]f 62 30 56 f1 30 f0 c0 b0",
                      880, 960, 10, "62 30 with ICP tracking")
    out += chip_write(("62", "b0"), 1, "charge pump 2x", "[3b]f 62 b0 56 f1 30 f0 c0 b0",
                      880, 960, 10, "62 30 with 2x charge pump")
    out += [
        "#! confirm clock chip: registers 7-8 = c0 30 (ICP tracking off, as Apple sets it)",
        '30 c0 2 7 " write-clk-bytes" obc $call-method',
    ]
    out += jump("60304032", "N 60 M 30, back; slew-high rewrites 1-2 as 60 30", 3000, 913, 950, 5,
                "[3b]f 60 30 56 f1 30 f0 c0 30")
    out += chip_write(("ff", "60"), 0, "spread spectrum on, as Apple sets it",
                      "ff 60 30 56 f1 30 f0 c0 30", 913, 950, 5, "60 30 back to Apple's settings")
    return out


def write(name, lines):
    with open(os.path.join(HERE, name), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("wrote", name, len(lines), "lines")


if __name__ == "__main__":
    write("50-ladder-1-setup.of", setup())
    for k, n in enumerate(range(0x5a, 0x5f), 1):
        write(f"5{k}-ladder-step-{n:02x}.of", step(k, n))
    write("60-boot-2.0.of", boot(0x5e))
    # Second ladder, 2.006 -> 2.2 GHz in five steps (user request).
    prev = 0x5e
    for k, n in enumerate([0x60, 0x62, 0x64, 0x66, 0x67], 6):
        write(f"{55 + k}-ladder-step-{n:02x}.of", step(k, n, prev, 10))
        prev = n
    write("66-back-to-5e.of", back(0x5e, 0x62))
    write("70-boot-2.05.of", boot_direct(0x60, 2048000000, 1024000000))
    ss_off = boot_direct(0x60, 2048000000, 1024000000)
    ss_off[0:3] = [
        "\\ Boot Mac OS X at 2.048 GHz (entry 60 30 40 32) straight from stock, with",
        "\\ spread spectrum off (register 0 = bf, as in 90-ss-icp.of): like 70, plus",
        "\\ the register write and three timing loops before mac-boot. RAM/chip only.",
    ]
    i = ss_off.index("obc close-dev")
    ss_off[i:i] = chip_write(("bf", "60"), 0, "spread spectrum off for Mac OS X",
                             "[3b]f 60 30 56 f1 30 f0 c0 30", 913, 950, 3,
                             "2.048 GHz without spread spectrum")
    write("71-boot-2.05-ss-off.of", ss_off)
    write("80-skip-test.of", skip_test())
    write("82-try-2.3.of", [
        "\\ After 80-skip-test.of (chip at 60 30): request 6c 30 (2.304 GHz,",
        "\\ VCO 864 MHz), 10 loops, then back to 60 30 (2.048 GHz).",
        "hex",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
        "#! expect ^60304032$", "ff95d4bc l@ .",
    ] + jump("6c304032", "N 6c M 30, 2.304 GHz programmed", 3000, 780, 1000, 10,
             "[7f]f 6c 30 56 f1 30 f0 c0 30")
      + jump("60304032", "N 60 M 30, 2.048 GHz, back to the tested step", 3000, 913, 950, 5,
             "ff 60 30 56 f1 30 f0 c0 30"))
    write("90-ss-icp.of", ss_icp())
    write("81-boot-2.05-from-60.of", boot(0x60, 2048000000, 1024000000, [
        "\\ After 80-skip-test.of (chip at 60 30): the 8 property patches",
        "\\ for 2.048 GHz / 1.024 GHz bus, one loop, mac-boot. RAM only.",
        "hex",
        "#! expect ^ff95d4bc$", "ff95d728 l@ .",
        "#! expect ^60304032$", "ff95d4bc l@ .",
    ]))
