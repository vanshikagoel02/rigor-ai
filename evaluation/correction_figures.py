"""Regenerate publication figures from saved predictions, timings and evidence traces."""

import argparse
import csv
import json
from pathlib import Path

from src.correction.report import history, oriented

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["svg.hashsalt"] = "RIGOR-AI-phase3"
import matplotlib.pyplot as plt  # noqa: E402

BLUE = "#17538a"
GREEN = "#16776b"
RED = "#b4403f"


def figures(out):
    folder = out / "figures"
    folder.mkdir(exist_ok=True)

    def save(fig, name, caption):
        fig.text(0.02, 0.015, caption, fontsize=8, color="#46515b")
        fig.tight_layout(rect=[0, 0.08, 1, 1])
        for ext in ("svg", "png", "pdf"):
            fig.savefig(
                folder / f"{name}.{ext}",
                dpi=300,
                bbox_inches="tight",
                metadata=(
                    {"Date": None}
                    if ext == "svg"
                    else {"CreationDate": None}
                    if ext == "pdf"
                    else {}
                ),
            )
        svg = folder / f"{name}.svg"
        svg.write_text(
            "\n".join(
                line.rstrip() for line in svg.read_text(encoding="utf8").splitlines()
            )
            + "\n",
            encoding="utf8",
        )
        plt.close(fig)

    comparisons = list(
        csv.DictReader((out / "baseline_comparison.csv").open(encoding="utf8"))
    )
    split = "test" if any(r["split"] == "test" for r in comparisons) else "dev"
    rows = [r for r in comparisons if r["split"] == split]
    fig, ax = plt.subplots(figsize=(7.5, 4.0))
    bars = ax.barh(
        [r["method"] for r in rows],
        [100 * float(r["complete"]) for r in rows],
        color=[GREEN if r["method"] == "Full" else BLUE for r in rows],
    )
    ax.set_xlim(0, 110)
    ax.bar_label(bars, fmt="%.0f%%")
    ax.set_xlabel("Queries with all required source evidence (%)")
    ax.set_title("Complete evidence recovery")
    save(
        fig,
        "complete-evidence",
        f"Controlled {split} split · {rows[0]['answerable']} answerable cases · source-annotated evidence",
    )
    for case in ("scholarship-multi-gap", "academic-rollback"):
        path = out / "demo_traces" / f"{case}.json"
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf8"))
        h = history(data)
        fig, axs = plt.subplots(1, 2, figsize=(10, 4))
        ax = axs[0]
        ax.plot(
            [v["iteration"] for v in h],
            [v["selected"] for v in h],
            color=BLUE,
            marker="o",
            label="Retained state",
        )
        for v in h[1:]:
            ax.scatter(
                v["iteration"],
                v["proposal"],
                marker="x" if v["status"] == "Rejected" else "D",
                color=RED if v["status"] == "Rejected" else GREEN,
                label=v["status"],
                zorder=5,
            )
        ax.set_xticks([v["iteration"] for v in h])
        ax.set_ylim(0, 105)
        ax.set_xlabel("Correction attempt (0 = initial)")
        ax.set_ylabel("RIS (0–100)")
        ax.legend(fontsize=8)
        ax.set_title("Proposal and retained score")
        before, after = [oriented(data[k]["metrics"]) for k in ("initial", "final")]
        y = list(range(5))
        axs[1].barh(
            [i - 0.18 for i in y],
            [v if v is not None else float("nan") for v in before.values()],
            0.36,
            label="Initial",
            color=BLUE,
        )
        axs[1].barh(
            [i + 0.18 for i in y],
            [v if v is not None else float("nan") for v in after.values()],
            0.36,
            label="Retained",
            color=GREEN,
        )
        axs[1].set_yticks(y, list(before))
        axs[1].set_xlim(0, 1.04)
        axs[1].legend(fontsize=8)
        axs[1].set_title("Audit components")
        save(
            fig,
            case,
            f"Single controlled demonstration · {case} · both panels use recorded audit outputs.",
        )
    return folder


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, default=Path("evaluation/results/phase3"))
    figures(p.parse_args().input)
