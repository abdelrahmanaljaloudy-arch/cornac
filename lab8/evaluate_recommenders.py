"""Lab 8: offline top-10 quality evaluation of two Cornac recommenders.

Compares MostPop (the non-personalised model used in Lab 7) with BPR
(a personalised matrix-factorisation model) on the same held-out MovieLens 100K
interactions, using the fork's own data split, models and ranking evaluation.

    python -m lab8.evaluate_recommenders --out lab8-report.json

Protocol (identical for both models):
  * data: MovieLens 100K (943 users, 1,682 movies, 100,000 explicit 1-5 ratings),
    downloaded by cornac.datasets.movielens.load_feedback(variant="100K")
  * split: cornac RatioSplit, 80 % train / 20 % test, random, exclude_unknowns=True,
    repeated for three seeds (123 = Cornac README seed, 456, 789)
  * relevant item: a held-out (test) rating >= 4.0
  * candidates per user: all training items except the user's own training
    positives (Cornac's ranking_eval protocol)
  * metrics per evaluated user (users with >= 1 relevant test item), then averaged:
      Recall@10 = relevant items in top-10 / all relevant test items of the user
      NDCG@10   = DCG of top-10 / ideal DCG (binary gain, log2 discount)
  * complementary: catalogue coverage@10 = distinct items in all top-10 lists /
    items in the training set; hit users = users with >= 1 relevant item in top-10
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

import numpy as np

import cornac
from cornac.eval_methods import RatioSplit
from cornac.eval_methods.base_method import ranking_eval
from cornac.metrics import NDCG, Recall
from cornac.models import BPR, MostPop

K = 10
RATING_THRESHOLD = 4.0
TEST_SIZE = 0.2
SEEDS = (123, 456, 789)


def make_models(seed):
    """The two configurations compared. BPR uses the Cornac README settings."""
    return {
        "MostPop": MostPop(),
        "BPR": BPR(k=10, max_iter=200, learning_rate=0.001, lambda_reg=0.01, seed=seed),
    }


def load_data(path=None):
    if path:  # local dry runs only; CI always uses the official loader
        with open(path) as f:
            return [tuple(line.split("\t")[:2]) + (float(line.split("\t")[2]),) for line in f if line.strip()]
    return cornac.datasets.movielens.load_feedback(variant="100K")


def data_fingerprint(data):
    h = hashlib.sha256()
    for u, i, r in sorted(data):
        h.update(f"{u}\t{i}\t{r}\n".encode())
    return h.hexdigest()


def candidate_items(train_set, test_set, user_idx):
    """Re-implements the candidate/relevance rule of Cornac's ranking_eval."""
    def pos(row):
        return [i for i, r in zip(row.indices, row.data) if r >= RATING_THRESHOLD]

    test_pos = pos(test_set.csr_matrix.getrow(user_idx))
    train_pos = pos(train_set.csr_matrix.getrow(user_idx)) if user_idx < train_set.csr_matrix.shape[0] else []
    gt_pos = np.zeros(test_set.num_items, dtype=int)
    gt_pos[test_pos] = 1
    gt_neg = np.ones(test_set.num_items, dtype=int)
    gt_neg[test_pos + train_pos] = 0
    gt_pos, gt_neg = gt_pos[: train_set.num_items], gt_neg[: train_set.num_items]
    return np.nonzero(gt_pos + gt_neg)[0], set(np.nonzero(gt_pos)[0])


def own_metrics(top_k, relevant):
    """Independent Recall@K / NDCG@K, used to cross-check Cornac's numbers."""
    hits = [1.0 if item in relevant else 0.0 for item in top_k[:K]]
    recall = sum(hits) / len(relevant)
    dcg = sum(h / np.log2(pos + 2) for pos, h in enumerate(hits))
    idcg = sum(1.0 / np.log2(pos + 2) for pos in range(min(len(relevant), K)))
    return recall, dcg / idcg


def evaluate(model, split):
    train_set, test_set = split.train_set, split.test_set
    t0 = time.perf_counter()
    model.fit(train_set)
    train_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    avg, per_user = ranking_eval(
        model=model, metrics=[Recall(k=K), NDCG(k=K)], train_set=train_set, test_set=test_set,
        rating_threshold=RATING_THRESHOLD, exclude_unknowns=True,
    )
    eval_s = time.perf_counter() - t0

    recall_u, ndcg_u = per_user
    recommended, hit_users, max_diff = set(), 0, 0.0
    for user_idx in recall_u:
        items, relevant = candidate_items(train_set, test_set, user_idx)
        top_k, _ = model.rank(user_idx=user_idx, item_indices=items, k=K)
        top_k = list(top_k[:K])
        recommended.update(top_k)
        r, n = own_metrics(top_k, relevant)
        hit_users += r > 0
        max_diff = max(max_diff, abs(r - recall_u[user_idx]), abs(n - ndcg_u[user_idx]))

    return {
        "recall@10": avg[0],
        "ndcg@10": avg[1],
        "evaluated_users": len(recall_u),
        "hit_users": int(hit_users),
        "coverage@10": len(recommended) / train_set.num_items,
        "distinct_items_recommended": len(recommended),
        "train_seconds": round(train_s, 2),
        "eval_seconds": round(eval_s, 2),
        "crosscheck_max_abs_diff": max_diff,
        "_per_user_ndcg": ndcg_u,
    }


def _plain(o):
    """Make numpy scalars JSON-serialisable."""
    return o.item() if hasattr(o, "item") else str(o)


def git_sha():
    return os.environ.get("GITHUB_SHA") or subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() or "unknown"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="lab8-report.json")
    ap.add_argument("--data", help="local tab-separated user/item/rating file (dry runs only)")
    args = ap.parse_args(argv)

    data = load_data(args.data)
    report = {
        "commit_sha": git_sha(),
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "cornac_version": cornac.__version__,
        "cornac_loaded_from": os.path.dirname(cornac.__file__),
        "dataset": "MovieLens 100K" if not args.data else args.data,
        "ratings": len(data),
        "users": len({u for u, _, _ in data}),
        "items": len({i for _, i, _ in data}),
        "ratings_sha256": data_fingerprint(data),
        "protocol": {"split": "RatioSplit", "test_size": TEST_SIZE, "rating_threshold": RATING_THRESHOLD,
                     "exclude_unknowns": True, "k": K, "seeds": list(SEEDS)},
        "runs": [],
    }

    for seed in SEEDS:
        split = RatioSplit(data=data, test_size=TEST_SIZE, rating_threshold=RATING_THRESHOLD,
                           exclude_unknowns=True, seed=seed, verbose=False)
        run = {"seed": seed, "train_ratings": len(split.train_set.uir_tuple[0]),
               "test_ratings": len(split.test_set.uir_tuple[0]),
               "train_items": split.train_set.num_items, "models": {}}
        for name, model in make_models(seed).items():
            run["models"][name] = evaluate(model, split)
        a = run["models"]["MostPop"].pop("_per_user_ndcg")
        b = run["models"]["BPR"].pop("_per_user_ndcg")
        run["paired_ndcg@10_per_user"] = {
            "BPR_better": int(sum(b[u] > a[u] for u in a)),
            "MostPop_better": int(sum(a[u] > b[u] for u in a)),
            "tie": int(sum(a[u] == b[u] for u in a)),
        }
        report["runs"].append(run)

    summary = {}
    for name in ("MostPop", "BPR"):
        rows = [r["models"][name] for r in report["runs"]]
        summary[name] = {m: {"mean": float(np.mean([x[m] for x in rows])), "min": float(min(x[m] for x in rows)),
                             "max": float(max(x[m] for x in rows))}
                         for m in ("recall@10", "ndcg@10", "coverage@10")}
    report["summary"] = summary

    print(json.dumps(report, indent=2, default=_plain))
    print("\nSeed | Model   | Users | Recall@10 | NDCG@10 | Coverage@10 | Hit users | Train s")
    for r in report["runs"]:
        for name, m in r["models"].items():
            print(f"{r['seed']:>4} | {name:<7} | {m['evaluated_users']:>5} | {m['recall@10']:.4f}    | "
                  f"{m['ndcg@10']:.4f}  | {m['coverage@10']:.4f}      | {m['hit_users']:>9} | {m['train_seconds']}")
        print(f"     | paired NDCG@10 per user: {r['paired_ndcg@10_per_user']}")
    for name, s in summary.items():
        print(f"MEAN {name:<7} Recall@10 {s['recall@10']['mean']:.4f} NDCG@10 {s['ndcg@10']['mean']:.4f} "
              f"Coverage@10 {s['coverage@10']['mean']:.4f}")

    worst = max(m["crosscheck_max_abs_diff"] for r in report["runs"] for m in r["models"].values())
    assert worst < 1e-9, f"own metric re-computation disagrees with Cornac ({worst})"
    print(f"Cross-check OK: own Recall/NDCG equal Cornac's per-user values (max diff {worst:.1e})")

    with open(args.out, "w") as f:
        json.dump(report, f, indent=2, default=_plain)
    return report


if __name__ == "__main__":
    main()
