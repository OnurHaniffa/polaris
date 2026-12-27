"""Planned vs completed points per sprint, read from docs/process/velocity.md.
Run:  uv run --with matplotlib python docs/process/scripts/velocity_chart.py"""

import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[3]
rows = []
for line in (ROOT / "docs/process/velocity.md").read_text().splitlines():
    cells = [c.strip() for c in line.split("|")[1:-1]]
    if len(cells) >= 4 and cells[0].isdigit():
        planned = re.search(r"\d+", cells[2])
        done = re.search(r"\d+", cells[3])
        rows.append((f"S{cells[0]}", int(planned[0]) if planned else 0, int(done[0]) if done else 0))

fig, ax = plt.subplots(figsize=(7, 3.6), dpi=200)
x = range(len(rows))
ax.bar([i - 0.2 for i in x], [r[1] for r in rows], 0.4, label="Planned (where recorded)", color="#9aa8c7")
ax.bar([i + 0.2 for i in x], [r[2] for r in rows], 0.4, label="Completed", color="#1f3a93")
ax.set_xticks(list(x), [r[0] for r in rows], fontsize=11)
ax.set_ylabel("Story points", fontsize=11)
ax.spines[["top", "right"]].set_visible(False)
ax.legend(frameon=False, fontsize=10)
fig.tight_layout()
fig.savefig(ROOT / "docs/reports/cse311/figures/s2-velocity.png")
