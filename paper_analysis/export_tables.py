import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path("results/paper-analysis")

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "pdf.fonttype": 42,
    "svg.fonttype": "none",
})

files = sorted(ROOT.glob("table_*.csv"))

if not files:
    raise FileNotFoundError("No CSV tables found.")

for path in files:

    with path.open(
        encoding="utf-8-sig", newline=""
    ) as f:
        rows = list(csv.reader(f))

    if len(rows) < 2:
        continue

    headers = rows[0]
    data = rows[1:]

    lengths = [
        max(len(str(row[i])) for row in rows)
        for i in range(len(headers))
    ]

    widths = [max(8, n + 4) for n in lengths]
    total = sum(widths)
    col_widths = [w / total for w in widths]

    fig_width = max(7, total * 0.12)
    fig_height = max(1.5, len(rows) * 0.45)

    fig, ax = plt.subplots(
        figsize=(fig_width, fig_height)
    )

    fig.patch.set_facecolor("white")
    ax.axis("off")

    table = ax.table(
        cellText=data,
        colLabels=headers,
        colWidths=col_widths,
        cellLoc="center",
        colLoc="center",
        bbox=[0, 0, 1, 1],
    )

    table.auto_set_font_size(False)
    table.set_fontsize(11)

    for (r, c), cell in table.get_celld().items():

        cell.set_edgecolor("#D5DCE3")
        cell.set_linewidth(0.6)
        cell.PAD = 0.06

        if r == 0:
            cell.set_facecolor("#DFE8F1")
            cell.set_text_props(
                weight="bold",
                color="#243447"
            )

        else:
            cell.set_facecolor(
                "#F4F7FA" if r % 2 == 0 else "#FFFFFF"
            )

            if c == 0:
                cell.set_text_props(ha="left")

            if "proposed" in data[r - 1][0].lower():
                cell.set_facecolor("#E1F0E6")
                cell.set_text_props(weight="bold")

    for ext in ["png", "pdf", "svg"]:

        output = path.with_suffix("." + ext)

        fig.savefig(
            output,
            dpi=600,
            bbox_inches="tight",
            pad_inches=0.08,
            facecolor="white"
        )

        print("Saved:", output)

    plt.close(fig)

print("\nAll tables exported successfully.")
