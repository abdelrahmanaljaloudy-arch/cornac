"""Lab 9 analysis: paired BPR - MostPop differences per split condition and seed.

Reads the per-user scores written by lab9/split_sensitivity.py (GitHub Actions
artifact `lab9-results`) and writes:
  * lab9/results/paired_stats.csv        - mean difference, bootstrap 95% CI,
                                           Wilcoxon signed-rank p, per-user wins
  * lab9/results/paired_difference.png   - difference plot (one point per seed)

    python lab9/analyze_results.py lab9/results
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import wilcoxon

res = Path(sys.argv[1] if len(sys.argv) > 1 else "lab9/results")
per_user = pd.read_csv(res / "per_user.csv")
rng = np.random.default_rng(0)

rows = []
for (cond, seed), g in per_user.groupby(["condition", "seed"], sort=False):
    wide = g.pivot(index="user", columns="model", values=["ndcg@10", "recall@10"])
    for metric in ("ndcg@10", "recall@10"):
        d = (wide[(metric, "BPR")] - wide[(metric, "MostPop")]).to_numpy()
        boots = rng.choice(d, size=(10000, len(d)), replace=True).mean(axis=1)
        nonzero = d[d != 0]
        rows.append({
            "condition": cond, "seed": seed, "metric": metric, "paired_users": len(d),
            "mean_BPR": wide[(metric, "BPR")].mean(), "mean_MostPop": wide[(metric, "MostPop")].mean(),
            "diff_BPR_minus_MostPop": d.mean(),
            "ci95_low": np.percentile(boots, 2.5), "ci95_high": np.percentile(boots, 97.5),
            "wilcoxon_p": wilcoxon(nonzero).pvalue if len(nonzero) else 1.0,
            "BPR_better": int((d > 0).sum()), "MostPop_better": int((d < 0).sum()), "tie": int((d == 0).sum()),
            "preferred": "BPR" if d.mean() > 0 else "MostPop",
        })
stats = pd.DataFrame(rows)
stats.to_csv(res / "paired_stats.csv", index=False)

fig, axes = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
labels, ypos = [], []
for ax, metric in zip(axes, ("ndcg@10", "recall@10")):
    s = stats[stats.metric == metric].reset_index(drop=True)
    for i, r in s.iterrows():
        y = len(s) - 1 - i
        colour = "#1f5fd1" if r.condition == "random" else "#b4410e"
        ax.errorbar(r.diff_BPR_minus_MostPop, y,
                    xerr=[[r.diff_BPR_minus_MostPop - r.ci95_low], [r.ci95_high - r.diff_BPR_minus_MostPop]],
                    fmt="o", color=colour, capsize=4)
        if metric == "ndcg@10":
            labels.append(f"{r.condition.capitalize()}, seed {r.seed} (n={r.paired_users})"); ypos.append(y)
    ax.axvline(0, color="#5b6b80", lw=1, ls="--")
    ax.set_title(f"{metric.upper().replace('RECALL', 'Recall')}: BPR minus MostPop")
    ax.set_xlabel("Mean per-user difference (95% bootstrap CI)")
    ax.xaxis.set_major_locator(plt.MaxNLocator(5))
    ax.spines[["top", "right"]].set_visible(False)
axes[0].set_yticks(ypos, labels)
fig.tight_layout()
fig.savefig(res / "paired_difference.png", dpi=150)

pd.set_option("display.width", 200)
print(stats.round(4).to_string(index=False))
