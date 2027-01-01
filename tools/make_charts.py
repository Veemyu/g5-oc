#!/usr/bin/env python3
"""Draws the README charts into docs/images/, a light and a dark version of each.

    python3 tools/make_charts.py [--preview DIR]

Every number is from FINDINGS.md (section given next to it). --preview also writes PNGs.
"""
import argparse
import pathlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "images"

THEMES = {
    "light": dict(fg="#1f2328", muted="#59636e", grid="#d1d9e0", blue="#0969da",
                  green="#1a7f37", orange="#bc4c00", red="#cf222e", box="#f6f8fa"),
    "dark": dict(fg="#f0f6fc", muted="#9198a1", grid="#3d444d", blue="#4493f8",
                 green="#3fb950", orange="#f0883e", red="#f85149", box="#151b23"),
}


def cpu_ghz(n, m):
    """CPU clock for clock-chip N/M at ÷3: VCO = 384.057 MHz × N/M, CPU = VCO / 3 × 8 (§5)."""
    return 384.057 * n / m / 3 * 8 / 1000


# (N, M, measured GHz): timing loop in Open Firmware (§6 stock, §17 ladder, §21 skip test).
EXACT = [(0x58, 0x32, 1.803), (0x59, 0x30, 1.899), (0x5a, 0x30, 1.920), (0x5b, 0x30, 1.942),
         (0x5c, 0x30, 1.963), (0x5d, 0x30, 1.984), (0x5e, 0x30, 2.006), (0x60, 0x30, 2.049)]
CEILING = 2.058
STALLED = [(0x62, 0x30), (0x54, 0x28), (0x65, 0x30), (0x6c, 0x30)]


def style(t):
    plt.rcParams.update({
        "font.family": ["Lucida Grande", "Helvetica Neue", "DejaVu Sans"],
        "font.size": 11, "svg.fonttype": "path",
        "text.color": t["fg"], "axes.labelcolor": t["fg"], "axes.edgecolor": t["grid"],
        "xtick.color": t["muted"], "ytick.color": t["muted"],
        "axes.facecolor": "none", "figure.facecolor": "none", "savefig.facecolor": "none",
    })


def ceiling_chart(t):
    fig, ax = plt.subplots(figsize=(8.6, 5.4))
    lo, hi = 1.76, 2.34
    ax.plot([lo, hi], [lo, hi], ls=(0, (4, 4)), lw=1, color=t["muted"], zorder=1)
    ax.text(2.215, 2.262, "measured = programmed", color=t["muted"], fontsize=9,
            rotation=33, rotation_mode="anchor", ha="center", va="bottom")
    ax.axhline(CEILING, color=t["red"], lw=1, ls=(0, (1, 2)), zorder=1)
    ax.text(hi - 0.005, CEILING + 0.014, "ceiling 2.06 GHz  (VCO ≈ 772 MHz)", color=t["red"],
            fontsize=9, ha="right", va="bottom")

    xs = [cpu_ghz(n, m) for n, m, _ in EXACT]
    ax.plot(xs, [g for *_, g in EXACT], "o", ms=7, color=t["blue"], zorder=3,
            label="follows the programming")
    sx = [cpu_ghz(n, m) for n, m in STALLED]
    ax.plot(sx, [CEILING] * len(sx), "X", ms=9, color=t["red"], zorder=3,
            label="stalls at the ceiling")

    def ring(x, y, color):
        ax.plot(x, y, "o", ms=16, mfc="none", mec=color, mew=2, zorder=4)

    ring(cpu_ghz(0x5e, 0x30), 2.006, t["green"])
    ax.annotate("2.0 GHz: stable,\n0 of 20,038 results wrong", (cpu_ghz(0x5e, 0x30), 2.006),
                xytext=(1.90, 2.10), color=t["green"], fontsize=10, ha="center",
                arrowprops=dict(arrowstyle="-", color=t["green"], lw=1))
    ring(cpu_ghz(0x60, 0x30), 2.049, t["orange"])
    ax.annotate("2.05 GHz: highest exact step,\nbut 5 of 554 results wrong",
                (cpu_ghz(0x60, 0x30), 2.049), xytext=(1.97, 2.20), color=t["orange"],
                fontsize=10, ha="center",
                arrowprops=dict(arrowstyle="-", color=t["orange"], lw=1))
    ax.annotate("stock 1.8 GHz", (xs[0], 1.803), xytext=(1.815, 1.79), color=t["muted"],
                fontsize=9, va="top")
    ax.annotate("asked for 2.09 to 2.30 GHz:\nalways 2.06 GHz", (2.2, CEILING),
                xytext=(2.2, 1.93), color=t["red"], fontsize=10, ha="center",
                arrowprops=dict(arrowstyle="-", color=t["red"], lw=1))

    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_xlabel("Programmed CPU clock (GHz)")
    ax.set_ylabel("Measured CPU clock (GHz)")
    ax.grid(color=t["grid"], lw=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    top = ax.secondary_xaxis("top", functions=(lambda g: g * 375, lambda v: v / 375))
    top.set_xlabel("Clock-chip VCO (MHz), spec ≤ 675", color=t["muted"], fontsize=10)
    top.spines["top"].set_visible(False)
    ax.legend(loc="lower right", frameon=False, labelcolor=t["fg"], fontsize=10)
    fig.suptitle("The clock chip runs out at 2.06 GHz", x=0.02, ha="left",
                 fontsize=14, fontweight="bold")
    fig.text(0.02, 0.918, "Timing loop in Open Firmware, one dot per step. Power Mac G5 dual 1.8 GHz",
             color=t["muted"], fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    return fig


def bit_row(ax, x, y, value, flip, t, label):
    bits = format(value, "08b")
    for i, b in enumerate(bits):
        hit = flip and i == 7
        color = t["red"] if hit else t["fg"]
        ax.add_patch(FancyBboxPatch((x + i * 0.105, y), 0.09, 0.16,
                                    boxstyle="round,pad=0,rounding_size=0.015",
                                    fc=t["box"], ec=t["red"] if hit else t["grid"],
                                    lw=2 if hit else 1))
        ax.text(x + i * 0.105 + 0.045, y + 0.08, b, ha="center", va="center",
                fontfamily="Menlo", fontsize=15, color=color,
                fontweight="bold" if hit else "normal")
    ax.text(x - 0.03, y + 0.08, label, ha="right", va="center", fontfamily="Menlo",
            fontsize=12, color=t["red"] if flip else t["fg"])


def errors_chart(t):
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(9.2, 3.9), width_ratios=(1.15, 1))
    # §24.3, §24.4 (2.05 GHz) and §24.2, §24.5, §24.6 (2.0 GHz): translations, wrong.
    rows = [("2.0 GHz", 20038, 0, "≈ 12 hours", t["green"]),
            ("2.05 GHz", 554, 5, "20 minutes", t["orange"])]
    for i, (name, n, wrong, time, color) in enumerate(rows):
        rate = wrong / n * 1000
        ax.barh(i, rate, height=0.55, color=color)
        ax.text(max(rate, 0) + 0.3, i, f"{wrong} of {n:,} wrong  ({time})", va="center",
                color=color, fontsize=10.5)
    ax.set_yticks([0, 1], [r[0] for r in rows], fontsize=12)
    ax.tick_params(axis="y", colors=t["fg"], length=0)
    ax.set_ylim(1.6, -0.6)
    ax.set_xlim(0, 24)
    ax.set_xlabel("Wrong results per 1,000")
    ax.grid(axis="x", color=t["grid"], lw=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.set_title("Same program, output compared byte for byte", loc="left",
                 fontsize=11, color=t["muted"])

    bx.set_xlim(-0.22, 1)
    bx.set_ylim(0, 1)
    bx.axis("off")
    bx.set_title("What went wrong: one bit", loc="left", fontsize=11, color=t["muted"])
    bit_row(bx, 0.1, 0.62, 0x70, False, t, "0x70 'p'")
    bit_row(bx, 0.1, 0.30, 0x71, True, t, "0x71 'q'")
    bx.text(-0.22, 0.02, "Where checked, the only wrong byte in 11 to 15 MB of output,\n"
            "its lowest bit set: 0x70 → 0x71 and 0x74 → 0x75.", color=t["muted"], fontsize=9.5)
    fig.suptitle("2.05 GHz passes the stress tests, but flips bits", x=0.02, ha="left",
                 fontsize=14, fontweight="bold")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    return fig


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", type=pathlib.Path)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for theme, t in THEMES.items():
        for name, draw in (("ceiling", ceiling_chart), ("errors", errors_chart)):
            style(t)
            fig = draw(t)
            fig.savefig(OUT / f"{name}-{theme}.svg", metadata={"Date": None})
            if args.preview:
                args.preview.mkdir(parents=True, exist_ok=True)
                bg = "#ffffff" if theme == "light" else "#0d1117"
                fig.savefig(args.preview / f"{name}-{theme}.png", dpi=110, facecolor=bg)
            plt.close(fig)
    print("written:", *sorted(p.name for p in OUT.glob("*.svg")))


if __name__ == "__main__":
    main()
