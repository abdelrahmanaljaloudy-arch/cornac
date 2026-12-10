"""Lab 9 (R1a): does random vs chronological splitting change which recommender wins?

Replication/extension of Meng et al. (RecSys 2020), "Exploring Data Splitting
Strategies for the Evaluation of Recommendation Models", on our Cornac fork.

Reuses the Lab 8 protocol (MovieLens 100K, MostPop vs BPR with Cornac README
settings, relevant = test rating >= 4, Recall@10 / NDCG@10, Cornac ranking_eval)
and changes ONE factor: how the 80/20 train/test split is made.

  * random        : cornac RatioSplit (exactly as in Lab 8), seeds 123/456/789
  * chronological : all 100,000 ratings ordered by timestamp (stable sort);
                    the oldest 80,000 are training data, the newest 20,000 test
                    data (a global temporal split, one fixed split). BPR is
                    trained with seeds 123/456/789.

In both conditions test ratings of users/items unseen in training are excluded
(exclude_unknowns=True) and only users with >= 1 relevant test item are evaluated.

    python -m lab9.split_sensitivity --outdir lab9/results
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np

import cornac
from cornac.eval_methods import BaseMethod, RatioSplit
from cornac.eval_methods.base_method import ranking_eval
from cornac.metrics import NDCG, Recall

from lab8.evaluate_recommenders import (
    K, RATING_THRESHOLD, SEEDS, TEST_SIZE, _plain, candidate_items, data_fingerprint,
    git_sha, make_models, own_metrics,
)

CONDITIONS = ("random", "chronological")
MODELS = ("MostPop", "BPR")


def load_uirt(path=None):
    if path:  # local dry runs only
        rows = []
        with open(path) as f:
            for line in f:
                u, i, r, t = line.split("\t")[:4]
                rows.append((u, i, float(r), int(t)))
        return rows
    return cornac.datasets.movielens.load_feedback(fmt="UIRT", variant="100K")


def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def chronological_split(uirt):
    """Global temporal split: oldest (1 - TEST_SIZE) share -> train, newest -> test."""
    ordered = sorted(uirt, key=lambda x: x[3])  # stable: ties keep file order
    cut = int(round(len(ordered) * (1 - TEST_SIZE)))
    train, test = ordered[:cut], ordered[cut:]
    boundary_ts = test[0][3]
    info = {
        "cut_index": cut,
        "train_period": [iso(train[0][3]), iso(train[-1][3])],
        "test_period": [iso(test[0][3]), iso(test[-1][3])],
        "ratings_sharing_boundary_timestamp": sum(1 for x in ordered if x[3] == boundary_ts),
    }
    return [x[:3] for x in train], [x[:3] for x in test], info


def build_split(condition, uir, chrono_parts, seed):
    if condition == "random":
        return RatioSplit(data=uir, test_size=TEST_SIZE, rating_threshold=RATING_THRESHOLD,
                          exclude_unknowns=True, seed=seed, verbose=False)
    train, test, _ = chrono_parts
    return BaseMethod.from_splits(train_data=train, test_data=test, fmt="UIR",
                                  rating_threshold=RATING_THRESHOLD, exclude_unknowns=True,
                                  seed=seed, verbose=False)


def split_counts(split, test_raw):
    test_users_raw = {u for u, _, _ in test_raw}
    train_users = set(split.train_set.uid_map)
    return {
        "train_ratings": len(split.train_set.uir_tuple[0]),
        "test_ratings_before_exclusion": len(test_raw),
        "test_ratings_evaluable": len(split.test_set.uir_tuple[0]),
        "test_users": len(test_users_raw),
        "test_users_unseen_in_train": len(test_users_raw - train_users),
        "train_items": split.train_set.num_items,
    }


def evaluate(model, split):
    train_set, test_set = split.train_set, split.test_set
    model.fit(train_set)
    avg, (recall_u, ndcg_u) = ranking_eval(
        model=model, metrics=[Recall(k=K), NDCG(k=K)], train_set=train_set, test_set=test_set,
        rating_threshold=RATING_THRESHOLD, exclude_unknowns=True)
    rows, recommended, max_diff = [], set(), 0.0
    for uidx in recall_u:
        items, relevant = candidate_items(train_set, test_set, uidx)
        top_k = list(model.rank(user_idx=uidx, item_indices=items, k=K)[0][:K])
        recommended.update(top_k)
        r, n = own_metrics(top_k, relevant)  # independent re-computation (Lab 8 check)
        max_diff = max(max_diff, abs(r - recall_u[uidx]), abs(n - ndcg_u[uidx]))
        rows.append({"user": train_set.user_ids[uidx], "n_relevant": len(relevant),
                     "recall@10": recall_u[uidx], "ndcg@10": ndcg_u[uidx]})
    summary = {"users": len(recall_u), "recall@10": avg[0], "ndcg@10": avg[1],
               "hit_users": sum(r["recall@10"] > 0 for r in rows),
               "coverage@10": len(recommended) / train_set.num_items,
               "distinct_items_recommended": len(recommended),
               "crosscheck_max_abs_diff": max_diff}
    return summary, rows


def paired_stats(a_rows, b_rows, metric, rng):
    """BPR - MostPop per user (same users): mean, bootstrap 95% CI, Wilcoxon p, wins."""
    a = {r["user"]: r[metric] for r in a_rows}
    b = {r["user"]: r[metric] for r in b_rows}
    users = sorted(set(a) & set(b))
    d = np.array([b[u] - a[u] for u in users])
    boots = rng.choice(d, size=(10000, len(d)), replace=True).mean(axis=1)
    from scipy.stats import wilcoxon
    nonzero = d[d != 0]
    p = float(wilcoxon(nonzero).pvalue) if len(nonzero) else 1.0
    return {"paired_users": len(users), "mean_diff_BPR_minus_MostPop": float(d.mean()),
            "ci95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))],
            "wilcoxon_p": p, "BPR_better": int((d > 0).sum()),
            "MostPop_better": int((d < 0).sum()), "tie": int((d == 0).sum())}


def plot(summary_rows, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    colors = {"MostPop": "#8a8f98", "BPR": "#1f5fd1"}
    for ax, metric in zip(axes, ("ndcg@10", "recall@10")):
        for j, model in enumerate(MODELS):
            means, lo, hi = [], [], []
            for cond in CONDITIONS:
                vals = [r[metric] for r in summary_rows if r["condition"] == cond and r["model"] == model]
                means.append(np.mean(vals)); lo.append(max(0.0, np.mean(vals) - min(vals))); hi.append(max(0.0, max(vals) - np.mean(vals)))
            x = np.arange(len(CONDITIONS)) + (j - 0.5) * 0.36
            bars = ax.bar(x, means, 0.36, yerr=[lo, hi], capsize=4, color=colors[model], label=model)
            ax.bar_label(bars, fmt="%.3f", padding=3, fontsize=8)
        users = {c: next(r["users"] for r in summary_rows if r["condition"] == c and r["seed"] == SEEDS[0])
                 for c in CONDITIONS}
        ax.set_xticks(range(len(CONDITIONS)), [f"{c.capitalize()}\n(n = {users[c]} users)" for c in CONDITIONS])
        ax.set_ylabel("Mean over evaluated users")
        ax.set_title(metric.upper().replace("RECALL", "Recall"))
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_ylim(0, max(r[metric] for r in summary_rows) * 1.3)
    axes[0].legend(frameon=False)
    fig.suptitle("MovieLens 100K, 80/20 split, mean of 3 seeds (error bars: min-max)", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=150)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="lab9/results")
    ap.add_argument("--data", help="local tab-separated user/item/rating/timestamp file (dry runs only)")
    args = ap.parse_args(argv)
    os.makedirs(args.outdir, exist_ok=True)

    uirt = load_uirt(args.data)
    uir = [x[:3] for x in uirt]
    chrono_parts = chronological_split(uirt)

    report = {"commit_sha": git_sha(), "python": sys.version.split()[0], "numpy": np.__version__,
              "cornac_version": cornac.__version__, "cornac_loaded_from": os.path.dirname(cornac.__file__),
              "dataset": "MovieLens 100K" if not args.data else args.data,
              "ratings": len(uir), "users": len({x[0] for x in uir}), "items": len({x[1] for x in uir}),
              "ratings_sha256": data_fingerprint(uir),
              "protocol": {"test_size": TEST_SIZE, "rating_threshold": RATING_THRESHOLD, "k": K,
                           "seeds": list(SEEDS), "exclude_unknowns": True},
              "chronological_split": chrono_parts[2], "runs": [], "paired_stats_seed_123": {}}

    summary_rows, per_user, rows_123 = [], [], {}
    for cond in CONDITIONS:
        for seed in SEEDS:
            split = build_split(cond, uir, chrono_parts, seed)
            if cond == "chronological":
                counts = split_counts(split, chrono_parts[1])
            else:  # RatioSplit does not keep the raw test part; record what it evaluates
                counts = {"train_ratings": len(split.train_set.uir_tuple[0]),
                          "test_ratings_before_exclusion": len(uir) - len(split.train_set.uir_tuple[0]),
                          "test_ratings_evaluable": len(split.test_set.uir_tuple[0]),
                          "test_users": None, "test_users_unseen_in_train": None,
                          "train_items": split.train_set.num_items}
            run = {"condition": cond, "seed": seed, "counts": counts, "models": {}}
            for name, model in make_models(seed).items():
                s, rows = evaluate(model, split)
                run["models"][name] = s
                summary_rows.append({"condition": cond, "seed": seed, "model": name,
                                     **{k: s[k] for k in ("users", "recall@10", "ndcg@10", "hit_users",
                                                          "coverage@10", "distinct_items_recommended")}})
                per_user += [{"condition": cond, "seed": seed, "model": name, **r} for r in rows]
                if seed == SEEDS[0]:
                    rows_123[(cond, name)] = rows
            report["runs"].append(run)

    rng = np.random.default_rng(0)
    for cond in CONDITIONS:
        report["paired_stats_seed_123"][cond] = {
            m: paired_stats(rows_123[(cond, "MostPop")], rows_123[(cond, "BPR")], m, rng)
            for m in ("ndcg@10", "recall@10")}

    with open(os.path.join(args.outdir, "summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=summary_rows[0].keys()); w.writeheader(); w.writerows(summary_rows)
    with open(os.path.join(args.outdir, "per_user.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=per_user[0].keys()); w.writeheader(); w.writerows(per_user)
    with open(os.path.join(args.outdir, "report.json"), "w") as f:
        json.dump(report, f, indent=2, default=_plain)
    plot(summary_rows, os.path.join(args.outdir, "split_comparison.png"))

    print(json.dumps(report, indent=2, default=_plain))
    print("\nCondition     | Seed | Model   | Users | Recall@10 | NDCG@10 | Coverage@10 | Hit users")
    for r in summary_rows:
        print(f"{r['condition']:<13} | {r['seed']:>4} | {r['model']:<7} | {r['users']:>5} | {r['recall@10']:.4f}    | "
              f"{r['ndcg@10']:.4f}  | {r['coverage@10']:.4f}      | {r['hit_users']:>9}")
    print("\nWinner per condition and seed (NDCG@10 / Recall@10):")
    for cond in CONDITIONS:
        for seed in SEEDS:
            g = {r["model"]: r for r in summary_rows if r["condition"] == cond and r["seed"] == seed}
            wn = max(MODELS, key=lambda m: g[m]["ndcg@10"]); wr = max(MODELS, key=lambda m: g[m]["recall@10"])
            print(f"  {cond:<13} seed {seed}: NDCG -> {wn:<7} Recall -> {wr}")
    for cond, st in report["paired_stats_seed_123"].items():
        for m, s in st.items():
            print(f"Paired {cond:<13} {m:<9} BPR-MostPop {s['mean_diff_BPR_minus_MostPop']:+.4f} "
                  f"95% CI [{s['ci95'][0]:+.4f}, {s['ci95'][1]:+.4f}] Wilcoxon p={s['wilcoxon_p']:.3g} "
                  f"wins {s['BPR_better']}/{s['MostPop_better']}/{s['tie']} (n={s['paired_users']})")
    worst = max(m["crosscheck_max_abs_diff"] for r in report["runs"] for m in r["models"].values())
    assert worst < 1e-9, f"own metric re-computation disagrees with Cornac ({worst})"
    print(f"Cross-check OK: own Recall/NDCG equal Cornac's per-user values (max diff {worst:.1e})")
    print(f"Saved summary.csv, per_user.csv, report.json, split_comparison.png in {args.outdir}")


if __name__ == "__main__":
    main()
