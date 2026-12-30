#!/usr/bin/env python3
"""Detokenize Forth definitions from an Apple G5 Boot ROM FCode image (read-only analysis).

    fcode_detok.py main.bin WORD [WORD ...]     print these definitions
    fcode_detok.py main.bin --grep PATTERN      list definitions whose body uses PATTERN

Format notes (this ROM): `f4 hi lo` is a 16-bit token reference; named-token (b6)
and external-token (ca) are followed by `len name f4 hi lo`; branches use 8-bit
offsets. Standard IEEE 1275 FCodes are named from the table below; unknown ones
are printed as fc:0xNNN.
"""
import re
import struct
import sys

STD = {
    0x00: "end0", 0x10: "b(lit)", 0x11: "b(')", 0x12: 'b(")', 0x13: "bbranch", 0x14: "b?branch",
    0x15: "b(loop)", 0x16: "b(+loop)", 0x17: "b(do)", 0x18: "b(?do)", 0x19: "i", 0x1a: "j",
    0x1b: "b(leave)", 0x1c: "b(of)", 0x1d: "execute", 0x1e: "+", 0x1f: "-", 0x20: "*", 0x21: "/",
    0x22: "mod", 0x23: "and", 0x24: "or", 0x25: "xor", 0x26: "invert", 0x27: "lshift",
    0x28: "rshift", 0x29: ">>a", 0x2a: "/mod", 0x2b: "u/mod", 0x2c: "negate", 0x2d: "abs",
    0x2e: "min", 0x2f: "max", 0x30: ">r", 0x31: "r>", 0x32: "r@", 0x33: "exit", 0x34: "0=",
    0x35: "0<>", 0x36: "0<", 0x37: "0<=", 0x38: "0>", 0x39: "0>=", 0x3a: "<", 0x3b: ">",
    0x3c: "=", 0x3d: "<>", 0x3e: "u>", 0x3f: "u<=", 0x40: "u<", 0x41: "u>=", 0x42: ">=",
    0x43: "<=", 0x44: "between", 0x45: "within", 0x46: "drop", 0x47: "dup", 0x48: "over",
    0x49: "swap", 0x4a: "rot", 0x4b: "-rot", 0x4c: "tuck", 0x4d: "nip", 0x4e: "pick",
    0x4f: "roll", 0x50: "?dup", 0x51: "depth", 0x52: "2drop", 0x53: "2dup", 0x54: "2over",
    0x55: "2swap", 0x56: "2rot", 0x57: "2/", 0x58: "u2/", 0x59: "2*", 0x5a: "/c", 0x5b: "/w",
    0x5c: "/l", 0x5d: "/n", 0x5e: "ca+", 0x5f: "wa+", 0x60: "la+", 0x61: "na+", 0x62: "char+",
    0x63: "wa1+", 0x64: "la1+", 0x65: "cell+", 0x66: "chars", 0x67: "/w*", 0x68: "/l*",
    0x69: "cells", 0x6a: "on", 0x6b: "off", 0x6c: "+!", 0x6d: "@", 0x6e: "l@", 0x6f: "w@",
    0x70: "<w@", 0x71: "c@", 0x72: "!", 0x73: "l!", 0x74: "w!", 0x75: "c!", 0x76: "2@",
    0x77: "2!", 0x78: "move", 0x79: "fill", 0x7a: "comp", 0x7b: "noop", 0x7c: "lwsplit",
    0x7d: "wljoin", 0x7e: "lbsplit", 0x7f: "bljoin", 0x80: "wbflip", 0x81: "upc", 0x82: "lcc",
    0x83: "pack", 0x84: "count", 0x85: "body>", 0x86: ">body", 0x87: "fcode-revision",
    0x88: "span", 0x89: "unloop", 0x8a: "expect", 0x8b: "alloc-mem", 0x8c: "free-mem",
    0x8d: "key?", 0x8e: "key", 0x8f: "emit", 0x90: "type", 0x91: "(cr", 0x92: "cr",
    0x93: "#out", 0x94: "#line", 0x95: "hold", 0x96: "<#", 0x97: "u#>", 0x98: "sign",
    0x99: "u#", 0x9a: "u#s", 0x9b: "u.", 0x9c: "u.r", 0x9d: ".", 0x9e: ".r", 0x9f: ".s",
    0xa0: "base", 0xa1: "convert", 0xa2: "$number", 0xa3: "digit", 0xa4: "-1", 0xa5: "0",
    0xa6: "1", 0xa7: "2", 0xa8: "3", 0xa9: "bl", 0xaa: "bs", 0xab: "bell", 0xac: "bounds",
    0xad: "here", 0xae: "aligned", 0xaf: "wbsplit", 0xb0: "bwjoin", 0xb1: "b(<mark)",
    0xb2: "b(>resolve)", 0xb3: "set-token-table", 0xb4: "set-table", 0xb5: "new-token",
    0xb6: "named-token", 0xb7: "b(:)", 0xb8: "b(value)", 0xb9: "b(variable)",
    0xba: "b(constant)", 0xbb: "b(create)", 0xbc: "b(defer)", 0xbd: "b(buffer:)",
    0xbe: "b(field)", 0xbf: "b(code)", 0xc0: "instance", 0xc2: "b(;)", 0xc3: "b(to)",
    0xc4: "b(case)", 0xc5: "b(endcase)", 0xc6: "b(endof)", 0xc7: "#", 0xc8: "#s", 0xc9: "#>",
    0xca: "external-token", 0xcb: "$find", 0xcc: "offset16", 0xcd: "evaluate", 0xd0: "c,",
    0xd1: "w,", 0xd2: "l,", 0xd3: ",", 0xd4: "um*", 0xd5: "um/mod", 0xd8: "d+", 0xd9: "d-",
    0xda: "get-token", 0xdb: "set-token", 0xdc: "state", 0xdd: "compile,", 0xde: "behavior",
    0xf0: "start0", 0xf1: "start1", 0xf2: "start2", 0xf3: "start4", 0xfc: "ferror",
    0xfd: "version1", 0xff: "end1",
    0x102: "my-address", 0x103: "my-space", 0x104: "memmap", 0x105: "free-virtual",
    0x106: ">physical", 0x10f: "my-params", 0x110: "property", 0x111: "encode-int",
    0x112: "encode+", 0x113: "encode-phys", 0x114: "encode-string", 0x115: "encode-bytes",
    0x116: "reg", 0x117: "intr", 0x118: "driver", 0x119: "model", 0x11a: "device-type",
    0x11b: "parse-2int", 0x11f: "new-device", 0x125: "get-msecs", 0x126: "ms",
    0x127: "finish-device", 0x128: "decode-phys", 0x201: "device-name", 0x202: "my-args",
    0x203: "my-self", 0x204: "find-package", 0x205: "open-package", 0x206: "close-package",
    0x207: "find-method", 0x208: "call-package", 0x209: "$call-parent", 0x20a: "my-parent",
    0x20b: "ihandle>phandle", 0x20d: "my-unit", 0x20e: "$call-method", 0x20f: "$open-package",
    0x216: "abort", 0x217: "catch", 0x218: "throw", 0x21a: "get-my-property",
    0x21b: "decode-int", 0x21c: "decode-string", 0x21d: "get-inherited-property",
    0x21e: "delete-property", 0x21f: "get-package-property", 0x220: "cpeek", 0x221: "wpeek",
    0x222: "lpeek", 0x223: "cpoke", 0x224: "wpoke", 0x225: "lpoke", 0x226: "lwflip",
    0x227: "lbflip", 0x228: "lbflips", 0x230: "rb@", 0x231: "rb!", 0x232: "rw@", 0x233: "rw!",
    0x234: "rl@", 0x235: "rl!", 0x236: "wbflips", 0x237: "lwflips", 0x23b: "child",
    0x23c: "peer", 0x23d: "next-property", 0x240: "left-parse-string",
}
OFFSET_OPS = {0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x1c, 0xc6}
DEFINERS = {0xb7, 0xb8, 0xb9, 0xba, 0xbb, 0xbc, 0xbd, 0xbe}
NAMED = {0xb6, 0xca}


def token(d, i):
    b = d[i]
    if b == 0xf4:
        return (d[i + 1] << 8) | d[i + 2], i + 3
    if 0x01 <= b <= 0x0f:
        return (b << 8) | d[i + 1], i + 2
    return b, i + 1


def kernel_names(d):
    """Native kernel headers: link(4) flags(1) type(1) token(2) len(1) name."""
    names = {}
    for m in re.finditer(rb"[\x80-\x9f][\xb0-\xbf]([\x10-\x1f].)([\x01-\x1f])", d[:0xc000]):
        n = m.group(2)[0]
        name = d[m.end():m.end() + n]
        if all(32 < b < 127 for b in name):
            names.setdefault((m.group(1)[0] << 8) | m.group(1)[1], name.decode())
    return names


def build_names(d):
    """Definitions by name, and one token map per segment (tokens restart between programs)."""
    found = []
    for m in re.finditer(rb"[\xb6\xca]([\x01-\x1f])", d):
        n = m.group(1)[0]
        s = m.end()
        name = d[s:s + n]
        if all(32 < b < 127 for b in name) and s + n + 3 <= len(d) and d[s + n] == 0xf4:
            found.append((m.start(), (d[s + n + 1] << 8) | d[s + n + 2], name.decode()))
    segments, current = [], {}
    for k, (off, tok, name) in enumerate(found):
        if k and tok < found[k - 1][1] - 0x10:
            segments.append((found[k - 1][0], current))
            current = {}
        current.setdefault(tok, name)
    segments.append((len(d), current))
    defs = {}
    for off, tok, name in found:
        defs.setdefault(name, []).append(off)
    return segments, defs


def names_at(off, segments, kernel):
    for end, table in segments:
        if off <= end:
            merged = dict(kernel)
            merged.update(table)
            return merged
    return dict(kernel)


def name_of(t, names):
    if t in names:
        return names[t]
    if t in STD:
        return STD[t]
    return f"fc:{t:#x}"


def detok(d, start, names, limit=4000):
    """Detokenize one definition starting at its named-token; returns (text, end)."""
    out, i = [], start
    t, i = token(d, i)
    n = d[i]
    name = d[i + 1:i + 1 + n].decode("latin1")
    i += 1 + n
    tok, i = token(d, i)
    kind, i = token(d, i)
    out.append(f"\\ {name} (token {tok:#x}) {STD.get(kind, hex(kind))}")
    words = []
    while i < len(d) and len(words) < limit:
        b = d[i]
        if b in NAMED or b == 0xb5:
            break
        t, j = token(d, i)
        if t == 0x10:
            words.append(f"{struct.unpack('>I', d[j:j + 4])[0]:#x}")
            j += 4
        elif t == 0x12:
            ln = d[j]
            words.append('" ' + d[j + 1:j + 1 + ln].decode("latin1") + '"')
            j += 1 + ln
        elif t in (0x11, 0xc3):
            r, j = token(d, j)
            words.append(f"{STD[t]} {name_of(r, names)}")
        elif t in OFFSET_OPS:
            off = struct.unpack(">b", d[j:j + 1])[0]
            words.append(f"{STD[t]}[{off:+d}]")
            j += 1
        else:
            words.append(name_of(t, names))
        i = j
        if t == 0xc2 and kind == 0xb7:
            break
    out.append(" ".join(words))
    return "\n".join(out), i


def main():
    d = open(sys.argv[1], "rb").read()
    segments, defs = build_names(d)
    kernel = kernel_names(d)
    if sys.argv[2] == "--grep":
        pat = sys.argv[3]
        for nm, offs in sorted(defs.items()):
            for o in offs:
                text, _ = detok(d, o, names_at(o, segments, kernel))
                body = text.split("\n", 1)[1]
                if re.search(pat, body):
                    print(f"{o:#07x} {text}\n")
        return
    for w in sys.argv[2:]:
        for o in defs.get(w, []):
            text, _ = detok(d, o, names_at(o, segments, kernel))
            print(f"{o:#07x} {text}\n")
        if w not in defs:
            print(f"{w}: not found\n")


if __name__ == "__main__":
    main()
