#!/usr/bin/env python3
"""Unpack an Apple G5 "BootROMFirmware" updater file (read-only analysis).

Rebuilds the 1 MB ROM the way the updater's Forth script does (header, sections,
per-product system config) and unpacks the main image's directory entries
(HWINIT, OF, drivers), LZSS-decoding the compressed ones.

    romx.py BootROMFirmware OUTDIR
"""
import os
import struct
import sys

SECTION_NAMES = ["bb", "rec", "boot", "sys", "tst", "nv", "drv"]
SF_CHECKSUM, SF_MULTIPLE, SF_COPY_ORIGINAL, SF_EXISTS = 1, 2, 4, 0x80
DIR_FIELDS = (["inst0", "inst1", "filler0", "filler1", "Version", "HWINIT", "HWINIT-size",
               "OF", "OF-size"] +
              [f"Driver{i}{s}" for i in range(1, 16) for s in ("", "-size")] +
              ["BOOT-BEEP", "BOOT-BEEP-size"])


def lzss_decode(src):
    """Okumura LZSS as in the updater's (lzss-decode): N=4096, F=18, r=0xFEE, spaces."""
    ring = bytearray(b" " * 4096)
    r, out, i, flags = 0xFEE, bytearray(), 0, 0
    while i < len(src):
        flags >>= 1
        if not flags & 0x100:
            flags = src[i] | 0xFF00
            i += 1
            if i >= len(src):
                break
        if flags & 1:
            c = src[i]
            i += 1
            out.append(c)
            ring[r] = c
            r = (r + 1) & 0xFFF
        else:
            if i + 1 >= len(src):
                break
            pos = src[i] | ((src[i + 1] & 0xF0) << 4)
            length = (src[i + 1] & 0x0F) + 3
            i += 2
            for k in range(length):
                c = ring[(pos + k) & 0xFFF]
                out.append(c)
                ring[r] = c
                r = (r + 1) & 0xFFF
    return bytes(out)


def text_end(data):
    i = 0
    while i < len(data) and (32 <= data[i] < 127 or data[i] in (9, 10, 13)):
        i += 1
    return i


def main(path, outdir):
    data = open(path, "rb").read()
    os.makedirs(outdir, exist_ok=True)
    h = text_end(data)
    fsize, romsz, hsz, bver, bdate, model, fill, nsec = struct.unpack(">IHHIIHBB", data[h:h + 20])
    print(f"build {bver:#x} date {bdate:#x} rom {romsz << 16:#x} fill {fill:#x} sections {nsec}")
    rom = bytearray([fill]) * (romsz << 16)
    sections = []
    for k in range(nsec):
        t, fl, _, pos, off, size, act, ck = struct.unpack(">BBHIIIII", data[h + 20 + 24 * k:h + 44 + 24 * k])
        sections.append((SECTION_NAMES[k], fl, pos, off, size, act))
    for name, fl, pos, off, size, act in sections[:-1]:
        if fl & SF_EXISTS and not fl & SF_MULTIPLE:
            rom[off:off + act] = data[pos:pos + act]
        elif fl & SF_MULTIPLE:
            # Variants: <next-offset> <28-byte name> <data>, chained until offset 0.
            p, n = pos, 0
            while True:
                nxt = struct.unpack(">I", data[p:p + 4])[0]
                if not nxt:
                    break
                body = data[p + 32:p + nxt]
                name28 = data[p + 4:p + 32].split(b"\0")[0].decode("latin1")
                prod = struct.unpack(">H", body[2:4])[0]
                idx = struct.unpack(">H", body[6:8])[0]
                print(f"  {name} variant {n}: '{name28}' prod-id {prod:#06x} prod-idx {idx:#x} "
                      f"sys-rev {body[0x13]:#x} len {len(body):#x}")
                open(os.path.join(outdir, f"sys-{n}.bin"), "wb").write(body)
                p += nxt
                n += 1
        print(f"  section {name:4} flags {fl:#04x} -> rom {off:#07x} size {size:#x} actual {act:#x}")
    open(os.path.join(outdir, "rom.bin"), "wb").write(rom)

    boot = rom[0x80000:0x100000]
    fields = struct.unpack(">" + "I" * len(DIR_FIELDS), boot[:4 * len(DIR_FIELDS)])
    dirent = dict(zip(DIR_FIELDS, fields))
    print(f"  boot dir Version {dirent['Version']:#x}")
    for key in ["HWINIT", "OF"] + [f"Driver{i}" for i in range(1, 16)] + ["BOOT-BEEP"]:
        off, size = dirent[key], dirent[key + "-size"]
        if not off:
            continue
        if off & 1:
            src = off & ~0x1F
            blob = lzss_decode(boot[src:src + size])
            kind = f"lzss {size:#x} -> {len(blob):#x}"
        else:
            blob = bytes(boot[off:off + size])
            kind = f"raw {size:#x}"
        print(f"  {key:10} at boot+{off & ~1:#07x} (rom {0xfff80000 + (off & ~0x1F):#x}) {kind}")
        open(os.path.join(outdir, f"{key}.bin"), "wb").write(blob)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
