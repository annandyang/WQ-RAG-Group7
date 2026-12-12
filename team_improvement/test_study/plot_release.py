"""Draw a static figure of automatic gate outcomes, separate from human ratings."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    available = json.loads(args.input.read_text(encoding="utf-8"))["sealed_runs"]
    rows = {row["kind"]: row for row in available if row["split"] == "test"}
    if set(rows) != {"real", "controlled"}:
        raise ValueError("Both held-out runs are required")
    groups = ("real", "controlled")
    fig, ax = plt.subplots(figsize=(7.8, 4.4), layout="constrained")
    fig.set_facecolor("#f8fafc")
    ax.set_facecolor("#f8fafc")
    for dx, arm, label, color in [(-0.18, "check", "Check only", "#006a73"),
                                  (0.18, "repair", "Check + one repair", "#bd5d2c")]:
        ns = [rows[k]["n"] for k in groups]
        counts = [rows[k]["automatic_release_by_arm"][arm] for k in groups]
        bars = ax.bar([i+dx for i in range(2)], [100*x/n for x,n in zip(counts,ns)],
                      width=.32, color=color, label=label)
        ax.bar_label(bars, [f"{x}/{n}" for x,n in zip(counts,ns)], padding=5, fontsize=11)
    ax.set_xticks([0,1],["Real holdout groups","Controlled inputs"])
    ax.set_ylim(0, 100)
    ax.set_ylabel("Automatically released (%)")
    ax.set_title("Automatic release on the held-out inputs", loc="left", fontweight="bold", fontsize=15)
    ax.set_axisbelow(True)
    ax.grid(axis="y", alpha=.22)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="upper right")
    ax.text(0.0, -0.18, "Automatic status only; independent human ratings pending.",
            transform=ax.transAxes, fontsize=9)
    fig.savefig(args.out, dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    main()
