"""Plot the two oscilloscope display readings with their acquisition settings."""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]


def main():
    with (ROOT / "results/external-measurements.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "svg.hashsalt": "exp000"})
    fig, ax = plt.subplots(figsize=(8, 3.4), layout="constrained")
    expected = 6.75
    ax.axhline(expected, color="#64748b", linestyle="--", linewidth=1.4)
    ax.text(0.02, expected + 0.006, "Nominal PWM 6.750 kHz", color="#475569",
            transform=ax.get_yaxis_transform(), va="bottom", fontsize=10)
    for i, row in enumerate(rows):
        khz = float(row["measured_hz"]) / 1000
        ax.scatter(i, khz, s=90, color=("#0f766e", "#c26124")[i], zorder=3)
        error = (khz / expected - 1) * 100
        ax.annotate(f"{khz:.3f} kHz\n{error:+.2f}%", (i, khz),
                    xytext=(0, 12), textcoords="offset points", ha="center",
                    fontsize=11, fontweight="normal")
    ax.set_xticks(range(len(rows)), [f"Photo {r['observation_id']}  ·  {r['coupling']} / X{r['probe_ratio']}"
                                    for r in rows])
    ax.set(xlim=(-0.5, 1.5), ylim=(6.70, 7.025), ylabel="Displayed frequency (kHz)")
    ax.grid(axis="y", color="#e2e8f0", linewidth=0.7)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("216 MHz profile · TIM2 fixed dividers", x=0.04, ha="left",
                 fontsize=14, fontweight="bold")
    fig.supxlabel("Different settings · fixed probe attenuation and timebase accuracy unconfirmed", fontsize=9)
    for suffix in ("png", "svg"):
        destination = ROOT / "results/figures" / ("pwm-observations." + suffix)
        metadata = {"Date": None} if suffix == "svg" else {"Software": "Matplotlib"}
        fig.savefig(destination, dpi=180, metadata=metadata)
        if suffix == "svg":
            text = destination.read_text(encoding="utf-8")
            destination.write_text("\n".join(line.rstrip() for line in text.splitlines()) + "\n",
                                   encoding="utf-8")
    plt.close(fig)


if __name__ == "__main__":
    main()
